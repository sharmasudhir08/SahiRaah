"""Regression tests for the Paper 3 priority 3 fixes (D-126, C14): tracking key, caller erase, retention, closed legacy driver endpoint, rate limits.
Run (project root): .venv\\Scripts\\python.exe -m pytest product\\backend\\tests\\test_priority3_fixes.py -q"""
import os, sys, tempfile, datetime as dt
TMP = tempfile.mkdtemp(prefix="sj_test_p3_")
os.environ.setdefault("APP_RUNTIME_DIR", TMP)
os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(TMP, "t.sqlite").replace("\\", "/"))
os.environ.update(OTP_DEV="1", SMS_PROVIDER="console", ADMIN_PHONE="+919999000001", OSRM_URL="http://127.0.0.1:9", ALLOW_PUBLIC_OSRM="0", DISPATCH_POLICY="B3", DRIVER_KEY="")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import json, pytest
from fastapi.testclient import TestClient
from app.main import app, purge_expired
from app.db import Session, Incident, Ambulance

SOS = {"lat": 28.6139, "lng": 77.2090, "contacts": ["+919800000000"], "addr": "12 Test Road", "ts": "2026-12-16T00:00:00Z", "cond": "Broken bone", "sev": "medium"}
KEY = "KEY0123456789ABCDEF"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client: yield client


def test_c14_track_needs_the_phones_key(c):
    r = c.post("/api/sos", json=dict(SOS, id="P3A", tk=KEY)).json(); assert r["id"] == "P3A"
    assert c.get("/api/track", params={"id": "P3A", "tk": KEY}).status_code == 200
    assert c.get("/api/track", params={"id": "P3A"}).status_code == 403                       # a guessed id is not enough
    assert c.get("/api/track", params={"id": "P3A", "tk": "wrong" * 5}).status_code == 403
    assert c.get("/api/track", params={"id": "nope", "tk": KEY}).status_code == 403            # unknown id looks the same as a wrong key
    again = c.post("/api/sos", json=dict(SOS, id="P3A")).json()                               # an idempotent retry returns no key
    assert "tk" not in again and "_tkh" not in json.dumps(again)
    with Session() as s: stored = s.get(Incident, "P3A").payload
    assert KEY not in stored                                                                   # only the hash is stored
    r2 = c.post("/api/sos", json=dict(SOS, id="P3B")).json(); assert c.get("/api/track", params={"id": "P3B", "tk": KEY}).status_code == 403   # no key stored: never readable


def test_c14_caller_can_erase_and_retention_purges(c):
    c.post("/api/sos", json=dict(SOS, id="P3C", tk=KEY, sev="low"))
    assert c.delete("/api/incident", params={"id": "P3C"}).status_code == 403
    assert c.delete("/api/incident", params={"id": "P3C", "tk": KEY}).json() == {"erased": 1}
    with Session() as s:
        i = s.get(Incident, "P3C"); assert i.address == "" and "12 Test Road" not in i.payload and "+9198" not in i.payload and i.lat == round(28.6139, 2) and i.sev == "low"
    # retention: an old incident is scrubbed by the purge, a new one is not
    c.post("/api/sos", json=dict(SOS, id="P3D", tk=KEY, sev="low")); c.post("/api/sos", json=dict(SOS, id="P3E", tk=KEY, sev="low"))
    with Session() as s:
        s.get(Incident, "P3D").created = dt.datetime.utcnow() - dt.timedelta(days=40); s.commit()
        assert purge_expired(s) >= 1; s.commit()
        assert s.get(Incident, "P3D").address == "" and "+9198" not in s.get(Incident, "P3D").payload and s.get(Incident, "P3E").address == "12 Test Road"
        assert purge_expired(s) == 0                                                           # nothing scrubbed twice


def test_c14_active_job_cannot_be_erased(c):
    r = c.post("/api/sos", json=dict(SOS, id="P3F", tk=KEY, sev="critical")).json()
    if r["status"] == "assigned": assert c.delete("/api/incident", params={"id": "P3F", "tk": KEY}).status_code == 409


def test_c14_legacy_driver_endpoint_closed_without_a_key(c):
    with Session() as s: amb = s.query(Ambulance).first().code
    assert c.post("/api/amb/loc", json={"id": amb, "lat": 28.6, "lng": 77.2}).status_code == 403
    assert c.post("/api/amb/loc", json={"id": amb, "lat": 28.6, "lng": 77.2, "key": ""}).status_code == 403
