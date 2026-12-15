"""End-to-end API tests (isolated temporary database; console SMS; no external calls). Run:
    product\\.venv\\Scripts\\python.exe -m pytest product\\backend\\tests -q"""
import os, sys, tempfile, json
TMP = tempfile.mkdtemp(prefix="sj_test_")
os.environ.update(APP_RUNTIME_DIR=TMP, DATABASE_URL="sqlite:///" + os.path.join(TMP, "t.sqlite").replace("\\", "/"), OTP_DEV="1", SMS_PROVIDER="console",
                  ADMIN_PHONE="+919999000001", OSRM_URL="http://127.0.0.1:9", ALLOW_PUBLIC_OSRM="0", DISPATCH_POLICY="B3", DRIVER_KEY="")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client: yield client


def login(c, phone):
    code = c.post("/v1/auth/otp/request", json={"phone": phone}).json()["dev_code"]
    r = c.post("/v1/auth/otp/verify", json={"phone": phone, "code": code}).json(); return {"Authorization": "Bearer " + r["token"]}, r["role"]


SOS = {"lat": 28.6139, "lng": 77.2090, "contacts": [], "addr": "test", "ts": "2026-11-27T00:00:00Z"}


def test_health_and_seed(c):
    h = c.get("/health").json(); assert h["ok"] and h["ambulances"] > 0 and h["hospitals"] > 0 and h["policy"] == "B3"


def test_sos_assigns_capable_hospital_and_is_idempotent(c):
    r = c.post("/api/sos", json=dict(SOS, id="T1", tk="T1KEY0123456789AB", cond="Heart Attack", sev="critical", hosp="phone")).json()
    assert r["status"] == "assigned" and r["ambulance"] and r["hosp"] != "phone" and r["hosp_client"] == "phone"
    caps = {h["name"]: h["capabilities"] for h in c.get("/v1/hospitals").json()}
    assert "cardiology" in caps[r["hosp"]]                                   # heart attack -> cardiology-capable destination
    assert c.post("/api/sos", json=dict(SOS, id="T1", cond="Heart Attack", sev="critical")).json()["ambulance"] == r["ambulance"]
    assert c.get("/api/track", params={"id": "T1", "tk": "T1KEY0123456789AB"}).json()["hospital"]["prealert"] == "pending"


def test_bad_requests(c):
    assert c.post("/api/sos", content=b"{bad").status_code == 400
    assert c.post("/api/sos", json={"id": "X", "lat": 999, "lng": 0}).status_code == 400
    assert c.get("/api/track", params={"id": "nope"}).status_code == 403
    assert c.get("/.env").status_code == 404 and c.get("/server.py").status_code == 404   # only whitelisted static files


def test_roles_and_otp(c):
    hc, role = login(c, "+919999000002"); assert role == "citizen"
    assert c.get("/v1/incidents", headers=hc).status_code == 403
    assert c.get("/v1/incidents").status_code == 401
    assert c.post("/v1/auth/otp/verify", json={"phone": "+919999000002", "code": "000000"}).status_code == 401


def test_full_flow_decline_accept_driver_lifecycle(c):
    adm, role = login(c, "+919999000001"); assert role == "admin"
    inc = c.post("/api/sos", json=dict(SOS, id="T2", tk="T2KEY0123456789AB", cond="Stroke", sev="critical", lat=28.65, lng=77.23)).json()
    hosp = {h["name"]: h for h in c.get("/v1/hospitals").json()}; h1 = hosp[inc["hosp"]]
    c.post("/v1/admin/users", headers=adm, json={"phone": "+919999000010", "role": "hospital", "hospital_id": h1["id"]})
    c.post("/v1/admin/users", headers=adm, json={"phone": "+919999000011", "role": "driver", "ambulance_code": inc["ambulance"]})
    c.post("/v1/admin/users", headers=adm, json={"phone": "+919999000012", "role": "dispatcher"})
    hh, _ = login(c, "+919999000010"); dh, _ = login(c, "+919999000011"); ph, _ = login(c, "+919999000012")
    pa = next(x for x in c.get("/v1/hospital/prealerts", headers=hh).json() if x["incident"] == "T2" and x["status"] == "pending")
    after = c.post(f"/v1/prealerts/{pa['prealert_id']}/respond", headers=hh, json={"accept": False, "reason": "CT down"}).json()
    assert after["hosp"] != inc["hosp"]                                     # decline -> re-optimised destination
    h2 = hosp[after["hosp"]]; c.post("/v1/admin/users", headers=adm, json={"phone": "+919999000013", "role": "hospital", "hospital_id": h2["id"]})
    hh2, _ = login(c, "+919999000013"); free0 = h2["icu_free"]
    pa2 = next(x for x in c.get("/v1/hospital/prealerts", headers=hh2).json() if x["incident"] == "T2" and x["status"] == "pending")
    c.post(f"/v1/prealerts/{pa2['prealert_id']}/respond", headers=hh2, json={"accept": True})
    assert {h["name"]: h for h in c.get("/v1/hospitals").json()}[after["hosp"]]["icu_free"] == max(0, free0 - 1)   # bed held
    job = c.get("/v1/driver/job", headers=dh).json(); assert job["id"] == "T2" and "en_route" in job["next"]
    assert c.post("/v1/driver/location", headers=dh, json={"lat": 28.64, "lon": 77.22}).json()["ok"]
    assert c.get("/api/track", params={"id": "T2", "tk": "T2KEY0123456789AB"}).json()["ambulance"]["src"] == "live"
    assert c.post("/v1/incidents/T2/status", headers=dh, json={"status": "closed"}).status_code == 409   # illegal jump
    for st in ("en_route", "on_scene", "transporting", "at_hospital", "closed"):
        assert c.post("/v1/incidents/T2/status", headers=dh, json={"status": st}).json()["status"] == st
    amb = {a["code"]: a for a in c.get("/v1/ambulances", headers=ph).json()}; assert amb[inc["ambulance"]]["status"] == "available"
    assert any(a["action"] == "prealert_declined" for a in c.get("/v1/audit", headers=adm).json())


def test_dispatcher_recommendation_and_override(c):
    _, _ = login(c, "+919999000001")
    ph, _ = login(c, "+919999000012")
    inc = c.post("/api/sos", json=dict(SOS, id="T3", cond="Severe Road Accident / Trauma", sev="critical")).json()
    rec = c.get("/v1/incidents/T3/recommendation", headers=ph).json(); assert rec["hospital_options"]
    other = next(o for o in rec["hospital_options"] if o["hospital"] != inc["hosp"]) if len(rec["hospital_options"]) > 1 else rec["hospital_options"][0]
    out = c.post("/v1/incidents/T3/override", headers=ph, json={"hospital_id": other["hospital_id"]}).json(); assert out["hosp"] == other["hospital"]


def test_no_ambulance_request_and_rate_limit(c):
    r = c.post("/api/sos", json=dict(SOS, id="T4", cond="Minor Cuts / Bruises", sev="low", amb=False)).json()
    assert r["status"] == "hospital_notified" and r["ambulance"] is None and r["hosp"]
    codes = [c.post("/v1/auth/otp/request", json={"phone": "+919999000099"}).status_code for _ in range(6)]; assert codes[-1] == 429


def test_websocket_receives_incident(c):
    ph, _ = login(c, "+919999000012"); tok = ph["Authorization"].split()[1]
    with c.websocket_connect(f"/v1/ws?token={tok}") as w:
        c.post("/api/sos", json=dict(SOS, id="T5", cond="Stroke", sev="high"))
        msg = w.receive_json(); assert msg["type"] in ("incident", "prealert")


def test_me_hospital_me_and_console(c):
    adm, _ = login(c, "+919999000001")
    me = c.get("/v1/me", headers=adm).json(); assert me["role"] == "admin"
    hid = c.get("/v1/hospitals").json()[0]["id"]
    c.post("/v1/admin/users", headers=adm, json={"phone": "+919999000020", "role": "hospital", "hospital_id": hid})
    hh, _ = login(c, "+919999000020"); assert c.get("/v1/hospital/me", headers=hh).json()["id"] == hid
    assert c.put("/v1/hospital/status", headers=hh, json={"icu_free": 3, "accepting": True}).json()["ok"]
    r = c.get("/console/dispatch"); assert r.status_code == 200 and "<div id=\"root\">" in r.text   # SPA route -> index.html
    assert c.get("/console/../.env").status_code == 404


# ---------------- v4: emergency mode + crew assessment (AVPU / GCS / vitals)
def test_v4_emergency_then_crew_assessment_repicks_hospital(c):
    adm, _ = login(c, "+919999000001")
    r = c.post("/api/sos/emergency", json={"lat": 28.65, "lng": 77.23, "trigger": "timeout"}).json()
    assert r["emergency"] and r["status"] == "assigned" and r["ambulance"] and r["hosp"] and r["sev"] == "critical"   # location only -> ambulance + hospital at once
    iid = r["id"]
    c.post("/v1/admin/users", headers=adm, json={"phone": "+919999000021", "role": "driver", "ambulance_code": r["ambulance"]})
    dh, _ = login(c, "+919999000021")
    assert c.post(f"/v1/incidents/{iid}/assessment", headers=dh, json={"avpu": "X"}).status_code == 422          # bad AVPU
    assert c.post(f"/v1/incidents/{iid}/assessment", headers=dh, json={"hr": 80}).status_code == 422             # consciousness required
    assert c.post(f"/v1/incidents/{iid}/assessment", headers=dh, json={"avpu": "A", "spo2": 140}).status_code == 422   # implausible
    # alert, GCS 15, normal vitals: D-125 (C9) an SOS case cannot be lowered below high, needs a written reason, and only one step at a time
    ok = {"avpu": "A", "gcs": 15, "hr": 80, "sbp": 120, "rr": 16, "spo2": 98, "cond": "Heart Attack"}
    assert c.post(f"/v1/incidents/{iid}/assessment", headers=dh, json=dict(ok, sev="low")).status_code == 422
    assert c.post(f"/v1/incidents/{iid}/assessment", headers=dh, json=dict(ok, sev="high")).status_code == 422          # no reason given
    low = c.post(f"/v1/incidents/{iid}/assessment", headers=dh, json=dict(ok, sev="high", notes="alert and talking, normal vitals")).json()
    assert low["incident"]["sev"] == "high" and low["assessment"]["flags"] == []
    # now unresponsive with low oxygen: the floor forces critical even though the crew typed "low"
    hi = c.post(f"/v1/incidents/{iid}/assessment", headers=dh, json={"avpu": "U", "gcs": 5, "spo2": 82, "sev": "low", "cond": "Stroke"}).json()
    assert hi["incident"]["sev"] == "critical" and hi["assessment"]["floor"] == "critical" and any("SpO2" in f for f in hi["assessment"]["flags"])
    caps = {h["name"]: h for h in c.get("/v1/hospitals").json()}
    assert "neurology" in caps[hi["incident"]["hosp"]]["capabilities"] or not any("neurology" in h["capabilities"] for h in caps.values())
    job = c.get("/v1/driver/job", headers=dh).json(); assert job["crew"]["avpu"] == "U" and job["need_icu"]
    cit, role = login(c, "+919999000031"); assert role == "citizen"
    assert c.post(f"/v1/incidents/{iid}/assessment", headers=cit, json={"avpu": "A"}).status_code == 403   # citizens cannot assess


def test_v4_gcs_components_and_floors():
    from app import triage_rules as TR
    a = TR.assess({"gcs_e": 1, "gcs_v": 2, "gcs_m": 4}); assert a["gcs"] == 7 and a["sev"] == "critical"
    assert TR.assess({"avpu": "V"}, current_sev="low")["sev"] == "high"
    assert TR.assess({"gcs": 11}, current_sev="low")["sev"] == "high"
    assert TR.assess({"avpu": "A", "gcs": 15}, current_sev="medium")["sev"] == "medium"
    assert TR.assess({"avpu": "A", "gcs": 10})["inconsistent"]
    assert TR.assess({"avpu": "A", "hr": 130, "sbp": 85}, current_sev="low")["sev"] == "high"            # shock index + low SBP


# ---------------- D-95 operating modes and research log (run last: they change the server mode and restore it)
def test_modes_research_and_static(c, monkeypatch):
    assert c.get("/triage_model_v3.js").status_code == 200                                      # the caller app needs the phone model
    assert c.get("/api/mode").json()["mode"] == "demo"
    assert c.post("/api/mode", json={"mode": "silent", "key": "anything"}).status_code == 403   # no ADMIN_KEY set -> never
    monkeypatch.setenv("ADMIN_KEY", "k-test"); monkeypatch.delenv("DEMO_SMS", raising=False)
    r = c.post("/api/sos", json=dict(SOS, id="M1", cond="Stroke", sev="high", contacts=["+919999000050"])).json()
    assert r["sms_sent"] == 0 and r["prealert"] == "pending"                                    # demo mode sends no SMS
    assert c.post("/api/mode", json={"mode": "live", "key": "k-test"}).status_code == 409       # locked without approval
    rec = {"sid": "abcdef123456", "age": 50, "sex": "Male", "lat2": 28.61, "lng2": 77.21, "sos": False, "name": "Someone", "phone": "123", "sex_x": 1}
    assert c.post("/api/research", json=rec).status_code == 403                                 # off outside silent mode
    try:
        assert c.post("/api/mode", json={"mode": "silent", "key": "k-test"}).json()["mode"] == "silent"
        assert c.post("/api/sos", json=dict(SOS, id="M2", cond="Stroke", sev="high")).status_code == 403
        assert c.post("/api/sos/emergency", json={"lat": 28.6, "lng": 77.2}).status_code == 403
        assert c.post("/api/research", json=rec).json() == {"ok": 1}
        assert c.post("/api/research", json={"sid": "x"}).status_code == 400
        assert c.post("/api/research/outcome", json={"key": "k-test", "sid": "abcdef123456", "outcome": "icu"}).json()["updated"] == 1
        assert c.get("/api/research/export").status_code == 403
        csv = c.get("/api/research/export", headers={"X-Admin-Key": "k-test"}).text
        assert "abcdef123456" in csv and "icu" in csv and "Someone" not in csv
    finally:
        assert c.post("/api/mode", json={"mode": "demo", "key": "k-test"}).json()["mode"] == "demo"


def test_every_app_condition_maps_to_a_known_row(c):
    import re
    from app import services as S
    html = open(os.path.join(S.config.ROOT, "index.html"), encoding="utf-8").read(); i = html.index("const C=[")
    names = re.findall(r'\["([A-Z][^"]+)"', html[i:html.index("];", i)])
    assert len(names) == 15 and all(S.APP_NAMES.get(n.lower(), n.lower()) in S.COND for n in names)
    assert S.needs("Serious accident", "critical")[0] == "trauma" and S.needs("Pregnancy problem", "high")[0] == "gynecology"
    assert c.get("/api/incidents").status_code == 401
