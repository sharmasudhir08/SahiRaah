"""Regression tests for the Paper 3 priority 1 fixes (D-122): C3 capable hospital when no ambulance is free, C5 the server decides the ambulance request,
C7 atomic and released bed holds, C8 a decline keeps the crew. Run (project root): .venv\\Scripts\\python.exe -m pytest product\\backend\\tests -q"""
import os, sys, tempfile, threading
TMP = tempfile.mkdtemp(prefix="sj_test_p1_")
os.environ.setdefault("APP_RUNTIME_DIR", TMP)
os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(TMP, "t.sqlite").replace("\\", "/"))
os.environ.update(OTP_DEV="1", SMS_PROVIDER="console", ADMIN_PHONE="+919999000001", OSRM_URL="http://127.0.0.1:9", ALLOW_PUBLIC_OSRM="0", DISPATCH_POLICY="B3", DRIVER_KEY="")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import Session, Ambulance, Hospital, PreAlert

SOS = {"lat": 28.6139, "lng": 77.2090, "contacts": [], "addr": "test", "ts": "2026-12-15T00:00:00Z"}


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client: yield client


_TOK = {}
def login(c, phone):
    if phone in _TOK: return _TOK[phone]                                               # the login endpoint is rate limited; tokens last hours
    code = c.post("/v1/auth/otp/request", json={"phone": phone}).json()["dev_code"]
    r = c.post("/v1/auth/otp/verify", json={"phone": phone, "code": code}).json(); _TOK[phone] = {"Authorization": "Bearer " + r["token"]}; return _TOK[phone]


def staff(c, phone, role, **kw):
    adm = login(c, "+919999000001"); c.post("/v1/admin/users", headers=adm, json=dict(phone=phone, role=role, **kw)); _TOK.pop(phone, None); return login(c, phone)


@pytest.fixture()
def fleet():
    """Remember every ambulance status and restore it after the test."""
    with Session() as s: saved = {a.id: a.status for a in s.query(Ambulance)}
    yield
    with Session() as s:
        for a in s.query(Ambulance): a.status = saved.get(a.id, a.status)
        s.commit()


def set_all_ambulances(status, keep=()):
    with Session() as s:
        for a in s.query(Ambulance):
            if a.id not in keep: a.status = status
        s.commit()


# ---------------- C5: the server decides
def test_c5_server_decides_ambulance_request(c, fleet):
    low = c.post("/api/sos", json=dict(SOS, id="P1L", cond="Small cut or bruise", sev="low", amb=True)).json()
    assert low["ambulance"] is None and low["status"] == "hospital_notified"            # the phone flag cannot force an ambulance for low severity
    crit = c.post("/api/sos", json=dict(SOS, id="P1C", cond="Heart attack", sev="critical", amb=False)).json()
    assert crit["ambulance"] and crit["ambulance_type"] == "ALS"                      # the phone flag cannot suppress one for critical (S10)
    med = c.post("/api/sos", json=dict(SOS, id="P1M", cond="Broken bone", sev="medium", amb=False)).json()
    assert med["ambulance"] and med["status"] == "assigned"                           # medium requests an ambulance (BLS preferred, D-117)


# ---------------- C3: capable hospital when no ambulance is free
@pytest.mark.parametrize("cond,spec", [("Heart attack", "cardiology"), ("Stroke", "neurology"), ("Serious accident", "trauma"), ("Pregnancy problem", "gynecology")])
def test_c3_no_ambulance_still_picks_capable_hospital(c, fleet, cond, spec):
    set_all_ambulances("busy"); bad = 0
    hosp = {h["name"]: h for h in c.get("/v1/hospitals").json()}
    for k, (lat, lng) in enumerate([(28.45, 77.03), (28.70, 77.10), (28.60, 77.35), (28.55, 77.20), (28.80, 77.20), (28.40, 77.30)]):
        r = c.post("/api/sos", json=dict(SOS, id=f"P3-{spec}-{k}", cond=cond, sev="critical", lat=lat, lng=lng)).json()
        assert r["status"] == "no_ambulance" and r["ambulance"] is None
        h = hosp[r["hosp"]]; bad += (spec not in h["capabilities"]) or h["icu_free"] <= 0
    assert bad == 0                                                                    # before the fix, 20 of 30 destinations lacked the specialty


# ---------------- C8: a decline keeps the crew
def test_c8_decline_keeps_crew_even_when_no_other_ambulance_is_free(c, fleet):
    inc = c.post("/api/sos", json=dict(SOS, id="P8", cond="Stroke", sev="critical", lat=28.65, lng=77.23)).json()
    with Session() as s: keep = {s.query(Ambulance).filter(Ambulance.code == inc["ambulance"]).one().id}
    set_all_ambulances("busy", keep=keep)                                              # nobody else is free
    h1 = {h["name"]: h for h in c.get("/v1/hospitals").json()}[inc["hosp"]]
    hh = staff(c, "+919999000050", "hospital", hospital_id=h1["id"])
    pa = next(x for x in c.get("/v1/hospital/prealerts", headers=hh).json() if x["incident"] == "P8" and x["status"] == "pending")
    after = c.post(f"/v1/prealerts/{pa['prealert_id']}/respond", headers=hh, json={"accept": False}).json()
    assert after["ambulance"] == inc["ambulance"]                                      # same crew
    assert after["hosp"] != inc["hosp"] and after["prealert"] == "pending"            # a new destination and a new pre-alert
    ph = staff(c, "+919999000051", "dispatcher")
    rec = c.get("/v1/incidents/P8/recommendation", headers=ph).json()
    assert inc["hosp"] not in [o["hospital"] for o in rec["hospital_options"]]         # the hospital that declined is not offered again


# ---------------- C7: atomic bed holds, released on cancel, not added back after the hospital's own count
def _prepare_incidents(c, n, tag):
    """n critical incidents, all moved to one hospital with plenty of ICU beds; returns (hospital id, incident ids)."""
    ph = staff(c, "+919999000052", "dispatcher"); ids = [f"{tag}{k}" for k in range(n)]
    for k, i in enumerate(ids): c.post("/api/sos", json=dict(SOS, id=i, cond="Heart attack", sev="critical", lat=28.6 + k * 0.01, lng=77.2))
    hid = c.get("/v1/hospitals").json()[0]["id"]
    with Session() as s: h = s.get(Hospital, hid); h.icu_total, h.icu_free, h.accepting = 40, 20, True; s.commit()
    for i in ids: c.post(f"/v1/incidents/{i}/override", headers=ph, json={"hospital_id": hid})
    return hid, ids


def _free(hid):
    with Session() as s: return s.get(Hospital, hid).icu_free


def test_c7_simultaneous_accepts_lose_no_bed(c, fleet):
    hid, ids = _prepare_incidents(c, 8, "P7A"); hh = staff(c, "+919999000053", "hospital", hospital_id=hid)
    pas = [x["prealert_id"] for x in c.get("/v1/hospital/prealerts", headers=hh).json() if x["incident"] in ids and x["status"] == "pending"]
    assert len(pas) == 8; free0 = _free(hid); out = []
    def go(p): out.append(c.post(f"/v1/prealerts/{p}/respond", headers=hh, json={"accept": True}).status_code)
    ts = [threading.Thread(target=go, args=(p,)) for p in pas]; [t.start() for t in ts]; [t.join() for t in ts]
    with Session() as s: holds = s.query(PreAlert).filter(PreAlert.hospital_id == hid, PreAlert.status == "accepted", PreAlert.bed_hold_until.isnot(None)).count()
    assert out.count(200) == 8 and holds == 8 and _free(hid) == free0 - 8              # before the fix: 8 holds but only 1 to 3 beds taken


def test_c7_cancel_releases_the_hold_once(c, fleet):
    hid, ids = _prepare_incidents(c, 2, "P7B"); hh = staff(c, "+919999000053", "hospital", hospital_id=hid); ph = staff(c, "+919999000052", "dispatcher")
    pas = {x["incident"]: x["prealert_id"] for x in c.get("/v1/hospital/prealerts", headers=hh).json() if x["incident"] in ids and x["status"] == "pending"}
    free0 = _free(hid)
    for i in ids: c.post(f"/v1/prealerts/{pas[i]}/respond", headers=hh, json={"accept": True})
    assert _free(hid) == free0 - 2
    assert c.post(f"/v1/incidents/{ids[0]}/status", headers=ph, json={"status": "cancelled"}).status_code == 200
    assert _free(hid) == free0 - 1                                                     # the unused hold came back
    c.post(f"/v1/incidents/{ids[0]}/status", headers=ph, json={"status": "cancelled"}); assert _free(hid) == free0 - 1   # and only once


def test_c7_hold_never_exceeds_total_and_hospital_count_is_not_overwritten(c, fleet):
    hid, ids = _prepare_incidents(c, 1, "P7C"); hh = staff(c, "+919999000053", "hospital", hospital_id=hid)
    pa = next(x for x in c.get("/v1/hospital/prealerts", headers=hh).json() if x["incident"] == ids[0] and x["status"] == "pending")
    c.post(f"/v1/prealerts/{pa['prealert_id']}/respond", headers=hh, json={"accept": True})
    assert c.put("/v1/hospital/status", headers=hh, json={"icu_free": 7}).status_code == 200      # the hospital enters its own count
    with Session() as s: assert s.query(PreAlert).filter(PreAlert.incident_id == ids[0], PreAlert.bed_hold_until.isnot(None)).count() == 0   # the hold is no longer counted
    from app.main import _release
    with Session() as s:
        for q in s.query(PreAlert).filter(PreAlert.incident_id == ids[0]): _release(s, q)
        s.commit()
    assert _free(hid) == 7                                                             # the expiry step finds no hold, so no bed is added back (before the fix one was)
