"""Regression tests for the Paper 3 priority 2 fixes (D-125): C9 what a crew may lower and the dispatcher alert on an ALS upgrade.
Run (project root): .venv\\Scripts\\python.exe -m pytest product\\backend\\tests\\test_priority2_fixes.py -q"""
import os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="sj_test_p2_")
os.environ.setdefault("APP_RUNTIME_DIR", TMP)
os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(TMP, "t.sqlite").replace("\\", "/"))
os.environ.update(OTP_DEV="1", SMS_PROVIDER="console", ADMIN_PHONE="+919999000001", OSRM_URL="http://127.0.0.1:9", ALLOW_PUBLIC_OSRM="0", DISPATCH_POLICY="B3", DRIVER_KEY="")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from fastapi.testclient import TestClient
from app import triage_rules as TR
from app.main import app
from app.db import Session, Ambulance

OKV = {"avpu": "A", "gcs": 15, "hr": 80, "sbp": 120, "rr": 16, "spo2": 98}


def test_c9_lowering_rules_unit():
    with pytest.raises(TR.AssessmentError): TR.assess(dict(OKV, sev="high"), current_sev="critical")                       # no reason
    with pytest.raises(TR.AssessmentError): TR.assess(dict(OKV, sev="medium", notes="stable"), current_sev="critical")     # two steps
    with pytest.raises(TR.AssessmentError): TR.assess(dict(OKV, sev="medium", notes="stable"), current_sev="high", emergency=True)   # SOS below high
    assert TR.assess(dict(OKV, sev="high", notes="stable"), current_sev="critical", emergency=True)["sev"] == "high"
    assert TR.assess(dict(OKV, sev="medium", notes="stable"), current_sev="high")["sev"] == "medium"                        # an ordinary case may go to medium
    assert TR.assess(dict(OKV), current_sev="critical")["sev"] == "critical"                                                  # silent assessment keeps the severity
    r = TR.assess(dict(OKV, avpu="U", gcs=4, sev="low"), current_sev="high"); assert r["sev"] == "critical" and not r["lowered"]   # floors override; not a lowering
    assert TR.assess(dict(OKV, sev="critical"), current_sev="low")["sev"] == "critical"                                       # raising is always allowed


def test_adult_limits_warning_for_children():
    kid = TR.assess(dict(OKV, age=6), current_sev="high"); assert any("under 16" in f for f in kid["flags"])
    adult = TR.assess(dict(OKV, age=40), current_sev="high"); assert not any("under 16" in f for f in adult["flags"])
    assert not any("under 16" in f for f in TR.assess({"avpu": "A", "age": 6}, current_sev="high")["flags"])                  # no vitals, nothing to warn about


def test_child_limits_from_oleary_2015():
    def flags(age, **v): return [f for f in TR.assess(dict({"avpu": "A", "gcs": 15}, age=age, **v), current_sev="low")["flags"] if "child range" in f]
    assert flags(5, hr=150) and not flags(5, hr=140)                       # 4-<6 y: 74 to 146
    assert flags(5, hr=70) and not flags(5, hr=80)
    assert flags(7, hr=145) and not flags(7, hr=135)                       # 6-<8 y: 69 to 141
    assert flags(0.5, hr=175) and not flags(0.5, hr=165)                   # 6-<9 m: 100 to 172
    assert flags(0.1, hr=185) and flags(0.1, hr=105) and not flags(0.1, hr=150)   # 0-<3 m: 109 to 181
    assert flags(5, rr=35) and not flags(5, rr=30)                         # 4-<6 y: RR 18 to 32
    assert flags(0.1, rr=65) and not flags(0.1, rr=55)                     # 0-<3 m: 20 to 60
    assert flags(15.5, hr=125) and not flags(15.5, hr=115)                 # 15-<16 y: 56 to 122, still under 16
    assert not flags(16, hr=130) and not flags(40, hr=130)                 # from 16 the adult limits apply (adult flag only above 140)
    r = TR.assess({"avpu": "A", "gcs": 15, "age": 5, "hr": 150}, current_sev="low"); assert r["sev"] == "high"   # a flag raises to at least high
    assert TR.assess({"avpu": "A", "gcs": 15, "age": 5, "hr": 100, "rr": 22}, current_sev="low")["sev"] == "low"
    assert any("O'Leary" in f for f in TR.assess({"avpu": "A", "gcs": 15, "age": 5, "hr": 100}, current_sev="low")["flags"])


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client: yield client


_TOK = {}
def login(c, phone):
    if phone not in _TOK:
        code = c.post("/v1/auth/otp/request", json={"phone": phone}).json()["dev_code"]
        _TOK[phone] = {"Authorization": "Bearer " + c.post("/v1/auth/otp/verify", json={"phone": phone, "code": code}).json()["token"]}
    return _TOK[phone]


def test_c9_als_upgrade_alerts_dispatcher_and_stays_on_incident(c):
    with Session() as s: saved = {a.id: a.status for a in s.query(Ambulance)}
    try:
        with Session() as s:
            for a in s.query(Ambulance): a.status = "available" if a.type == "BLS" else "busy"
            s.commit()
        r = c.post("/api/sos", json={"lat": 28.6139, "lng": 77.2090, "contacts": [], "addr": "t", "ts": "2026-12-16T00:00:00Z", "id": "P2A", "tk": "P2AKEY0123456789A", "cond": "Broken bone", "sev": "medium"}).json()
        assert r["ambulance"] and r["ambulance_type"] == "BLS"
        adm = login(c, "+919999000001"); c.post("/v1/admin/users", headers=adm, json={"phone": "+919999000041", "role": "driver", "ambulance_code": r["ambulance"]})
        dh = login(c, "+919999000041")
        res = c.post("/v1/incidents/P2A/assessment", headers=dh, json={"avpu": "U", "gcs": 4, "spo2": 80, "cond": "Heart Attack"}).json()
        assert res["als_upgrade_needed"] and res["incident"]["sev"] == "critical"
        assert res["incident"]["als_upgrade_needed"]                                                                           # the flag stays on the incident for the dispatcher screen
        c.post("/v1/admin/users", headers=adm, json={"phone": "+919999000042", "role": "dispatcher"}); dp = login(c, "+919999000042")
        assert [i["id"] for i in c.get("/v1/incidents", headers=dp).json() if i.get("als_upgrade_needed")] == ["P2A"]           # the dispatcher list shows the flag
        assert c.post("/v1/incidents/P2A/als_ack", headers=dh, json={}).status_code == 403                                      # the crew cannot acknowledge it for the dispatcher
        assert c.post("/v1/incidents/P2A/als_ack", headers=dp, json={"note": "seen"}).json()["was_flagged"] is True
        assert not [i for i in c.get("/v1/incidents", headers=dp).json() if i.get("als_upgrade_needed")]
        assert c.post("/v1/incidents/P2A/als_ack", headers=dp, json={}).json()["was_flagged"] is False
        assert c.get("/api/track?id=P2A&tk=P2AKEY0123456789A").json().get("status")                                                                 # incident still readable
    finally:
        with Session() as s:
            for a in s.query(Ambulance): a.status = saved.get(a.id, a.status)
            s.commit()
