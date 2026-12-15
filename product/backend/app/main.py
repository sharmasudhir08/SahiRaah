"""SahiRaah product backend (FastAPI). Run: product\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --app-dir product\\backend --port 8000
Legacy API (unchanged contract for the current caller PWA): /api/sos /api/track /api/amb/loc /api/incidents /api/geo /api/stt /api/tts
Product API (/v1): OTP login + roles, incident lifecycle, dispatcher override, driver jobs, hospital status + pre-alerts (bed hold), WebSocket live feed, audit."""
from sqlalchemy import case
import os, json, time, hashlib, hmac, secrets, threading, asyncio, datetime as dt, urllib.request, urllib.parse, uuid
from collections import defaultdict, deque
import jwt
from fastapi import FastAPI, HTTPException, Depends, Request, WebSocket, WebSocketDisconnect, Header
from fastapi.responses import FileResponse, JSONResponse, Response, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from . import config
from .db import Session, init, audit, now, User, Otp, Ambulance, Hospital, Incident, PreAlert, Audit
from .seed import seed
from . import services as S
from . import triage_rules as TR
from . import modes as MD

from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app):
    init(); seed(); S.HUB.loop = asyncio.get_running_loop()
    threading.Thread(target=_maintenance, daemon=True).start()
    yield


app = FastAPI(title=f"{config.APP_NAME} API", version="2.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])
ACTIVE = ("assigned", "en_route", "on_scene", "transporting", "at_hospital")
FLOW = {"assigned": {"en_route", "cancelled"}, "en_route": {"on_scene", "cancelled"}, "on_scene": {"transporting", "closed", "cancelled"},
        "transporting": {"at_hospital"}, "at_hospital": {"closed"}, "no_ambulance": {"cancelled"}, "hospital_notified": {"closed", "cancelled"}}


# ---------------- rate limiting (in-memory sliding window; put a reverse proxy limiter in front in production)
_RL = defaultdict(deque)
def limit(key, n, per_s):
    q = _RL[key]; t = time.time()
    while q and t - q[0] > per_s: q.popleft()
    if len(q) >= n: raise HTTPException(429, "too many requests")
    q.append(t)


# ---------------- auth: phone OTP -> JWT with role
def _h(phone, code): return hashlib.sha256(f"{phone}|{code}|{config.JWT_SECRET}".encode()).hexdigest()


@app.post("/v1/auth/otp/request")
def otp_request(body: dict, request: Request):
    phone = str(body.get("phone", "")).strip()
    if not (8 <= len(phone) <= 16): raise HTTPException(400, "invalid phone")
    limit(f"otp:{phone}", 5, 600); limit(f"otpip:{request.client.host}", 20, 600)
    code = f"{secrets.randbelow(10 ** 6):06d}"
    with Session() as s:
        s.query(Otp).filter(Otp.phone == phone).delete(); s.add(Otp(phone=phone, code_hash=_h(phone, code), expires=now() + dt.timedelta(minutes=5))); s.commit()
    S.sms([phone], f"{config.APP_NAME} login code: {code}. Valid 5 minutes. Do not share.", config.DLT_TEMPLATE_OTP)
    return {"sent": True, **({"dev_code": code} if config.OTP_DEV else {})}


@app.post("/v1/auth/otp/verify")
def otp_verify(body: dict):
    phone, code = str(body.get("phone", "")).strip(), str(body.get("code", "")).strip()
    with Session() as s:
        o = s.query(Otp).filter(Otp.phone == phone).first()
        if not o or o.expires < now() or o.attempts >= 5: raise HTTPException(401, "code expired or too many attempts")
        if not secrets.compare_digest(o.code_hash, _h(phone, code)):
            o.attempts += 1; s.commit(); raise HTTPException(401, "wrong code")
        s.delete(o)
        u = s.query(User).filter(User.phone == phone).first()
        if not u:
            u = User(phone=phone, role="admin" if phone == os.environ.get("ADMIN_PHONE") else "citizen"); s.add(u)
        audit(s, phone, "login"); s.commit()
        tok = jwt.encode({"sub": str(u.id), "role": u.role, "exp": dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=config.JWT_HOURS)}, config.JWT_SECRET, "HS256")
        return {"token": tok, "role": u.role, "user_id": u.id}


def user(roles=None):
    def dep(authorization: str = Header(default="")):
        try: c = jwt.decode(authorization.removeprefix("Bearer ").strip(), config.JWT_SECRET, ["HS256"])
        except Exception: raise HTTPException(401, "login required")
        with Session() as s:
            u = s.get(User, int(c["sub"]))
            if not u or not u.active: raise HTTPException(401, "account inactive")
            if roles and u.role not in roles and u.role != "admin": raise HTTPException(403, "not allowed for this role")
            return u
    return dep


@app.post("/v1/admin/users")
def admin_user(body: dict, u: User = Depends(user(["admin"]))):
    """Provision staff: {"phone":..., "role":"driver|dispatcher|hospital|admin", "ambulance_code":..., "hospital_id":...}"""
    with Session() as s:
        x = s.query(User).filter(User.phone == body["phone"]).first() or User(phone=body["phone"]); s.add(x)
        x.role = body["role"]; x.name = body.get("name", x.name)
        if body.get("ambulance_code"): x.ambulance_id = s.query(Ambulance).filter(Ambulance.code == body["ambulance_code"]).one().id
        if body.get("hospital_id"): x.hospital_id = int(body["hospital_id"])
        audit(s, u.phone, "provision_user", x.phone, role=x.role); s.commit(); return {"ok": True, "user_id": x.id}


# ---------------- incident core
def _stamp(inc, status): t = inc.t(); t[status] = now().isoformat(); inc.times = json.dumps(t); inc.status = status


def _legacy(s, inc):
    a = s.get(Ambulance, inc.ambulance_id) if inc.ambulance_id else None; h = s.get(Hospital, inc.hospital_id) if inc.hospital_id else None
    p = inc.p()
    return {**{k: p.get(k) for k in ("cond_hi", "sev_hi", "ts", "acc")}, "id": inc.id, "lat": inc.lat, "lng": inc.lon, "cond": inc.cond, "sev": inc.sev, "status": inc.status,
            "ambulance": a.code if a else None, "ambulance_type": a.type if a else None, "eta_min": round(inc.eta_min) if inc.eta_min is not None else None, "eta_src": inc.eta_src,
            "hosp": h.name if h else p.get("hosp"), "hlat": h.lat if h else p.get("hlat"), "hlng": h.lon if h else p.get("hlng"), "hosp_client": p.get("hosp"),
            "policy": inc.policy, "addr": inc.address, "sms_sent": p.get("_sms_sent", 0),
            "emergency": bool(p.get("emergency")), "crew": p.get("crew"), "als_upgrade_needed": bool(p.get("als_upgrade_needed")), "prealert": _pa_status(s, inc)}


def _pa_status(s, inc):
    if not inc.hospital_id: return None
    q = s.query(PreAlert).filter(PreAlert.incident_id == inc.id, PreAlert.hospital_id == inc.hospital_id).order_by(PreAlert.id.desc()).first()
    return q.status if q else None


def _prealert(s, inc, h):
    for q in s.query(PreAlert).filter(PreAlert.incident_id == inc.id, PreAlert.status == "pending"): q.status = "superseded"
    s.add(PreAlert(incident_id=inc.id, hospital_id=h.id)); S.HUB.emit("prealert", {"incident": inc.id, "hospital_id": h.id}, roles={"hospital", "dispatcher", "admin"})


def _release(s, q):
    """D-122 (C7): give back ONE held ICU bed, once, atomically (the free count never exceeds the total)."""
    if q.bed_hold_until is None: return
    n = s.query(PreAlert).filter(PreAlert.id == q.id, PreAlert.bed_hold_until.isnot(None)).update({PreAlert.bed_hold_until: None}, synchronize_session=False)
    if n:
        s.query(Hospital).filter(Hospital.id == q.hospital_id).update(
            {Hospital.icu_free: case((Hospital.icu_free + 1 > Hospital.icu_total, Hospital.icu_total), else_=Hospital.icu_free + 1)}, synchronize_session=False)
        s.expire(q)


def _take_bed(s, hid):
    """D-122 (C7): take one free ICU bed with a single conditional UPDATE, so simultaneous replies cannot lose or double count a bed."""
    return s.query(Hospital).filter(Hospital.id == hid, Hospital.icu_free > 0).update({Hospital.icu_free: Hospital.icu_free - 1}, synchronize_session=False) == 1


def _tkh(tk): return hashlib.sha256(f"{tk}|{config.JWT_SECRET}".encode()).hexdigest()


def _tk_ok(inc, tk):
    h = inc.p().get("_tkh") if inc else None
    return bool(h and tk and hmac.compare_digest(h, _tkh(str(tk))))


def scrub_incident(inc):
    """Remove personal data but keep what outcome analysis needs: condition, severity, status, times, a position rounded to about 1 km."""
    inc.address = ""; inc.lat, inc.lon = round(inc.lat, 2), round(inc.lon, 2)
    p = inc.p(); inc.payload = json.dumps({"scrubbed": now().isoformat(), "emergency": bool(p.get("emergency")), "hosp": p.get("hosp")})


def create_incident(body, actor="citizen"):
    if MD.get_mode() == "silent": raise HTTPException(403, "silent research mode: no dispatch")
    try:
        iid = str(body["id"])[:64]; lat, lon = float(body["lat"]), float(body["lng"])
        assert -90 <= lat <= 90 and -180 <= lon <= 180
    except Exception as e: raise HTTPException(400, f"bad SOS: {e}")
    with Session() as s:
        old = s.get(Incident, iid)
        if old: return _legacy(s, old)                                              # idempotent retry
        spec, icu, als = S.needs(body.get("cond"), body.get("sev"))
        body = dict(body); body["contacts"] = [str(x) for x in (body.get("contacts") or [])][:5]
        tk = str(body.pop("tk", "") or "")   # D-126 (C14): the phone's random tracking key; only its hash is stored
        if len(tk) >= 16: body["_tkh"] = _tkh(tk)
        inc = Incident(id=iid, lat=lat, lon=lon, address=str(body.get("addr") or "")[:300], cond=str(body.get("cond") or "unknown")[:120], sev=str(body.get("sev") or "unknown")[:20],
                       need_spec=spec, need_icu=icu, need_als=als, payload=json.dumps(body)); s.add(inc); _stamp(inc, "new")
        sevv = str(body.get("sev") or "unknown").lower()
        want = bool(body.get("emergency")) or sevv != "low"   # D-122 (C5): the SERVER decides: low severity requests no ambulance, medium BLS, high and critical ALS (D-117); the phone flag is ignored
        a, h, eta, src, recs = S.choose(s, lat, lon, spec, icu, als) if want else (None, None, None, None, [])
        if a:
            a.status = "assigned"; inc.ambulance_id, inc.hospital_id, inc.eta_min, inc.eta_src, inc.policy = a.id, h.id, eta, src, config.DISPATCH_POLICY; _stamp(inc, "assigned"); _prealert(s, inc, h)
        else:
            h, _ = S.best_hospital(s, lat, lon, spec, icu, None)   # D-122 (C3): no free ambulance: choose the hospital by capability and bed load, not by distance only
            if h is None:   # no accepting hospital at all: nearest one, so the dispatcher still sees a destination
                H = s.query(Hospital).all(); h = min(H, key=lambda x: S.km(lat, lon, x.lat, x.lon)) if H else None
            if h: inc.hospital_id = h.id; _prealert(s, inc, h)
            _stamp(inc, "no_ambulance" if want else "hospital_notified")
        audit(s, actor, "incident_create", iid, status=inc.status, ambulance=a.code if a else None, hospital=h.name if h else None, policy=inc.policy); s.commit()
        out = _legacy(s, inc)
    hosp = out.get("hosp") or "-"
    send = MD.get_mode() == "live" or os.environ.get("DEMO_SMS") == "1"        # demo mode sends no real SMS
    n = 0 if not send else S.sms(body["contacts"], f"SOS {config.APP_NAME}: {out['cond']} ({out['sev']}). Location https://maps.google.com/?q={lat},{lon} Ambulance: {out['ambulance'] or 'pending'}. Hospital: {hosp}", config.DLT_TEMPLATE_SOS)
    with Session() as s:
        inc = s.get(Incident, iid); p = inc.p(); p["_sms_sent"] = n; inc.payload = json.dumps(p); s.commit()
    out["sms_sent"] = n; S.HUB.emit("incident", out, roles={"dispatcher", "admin", "driver"}); return out


# ---------------- operating modes, consent and de-identified research log (D-95)
async def _json(request, max_len=4000):
    raw = await request.body()
    try:
        assert len(raw) <= max_len; body = json.loads(raw); assert isinstance(body, dict)
    except Exception: raise HTTPException(400, "bad request body")
    return body


@app.get("/api/mode")
def api_mode(): return {"mode": MD.get_mode(), "consent": MD.CONSENT_V}


@app.post("/api/mode")
async def api_mode_set(request: Request):      # the kill switch is mode=demo
    limit(f"admin:{request.client.host}", 10, 60); b = await _json(request)
    if not MD.key_ok(b.get("key")): raise HTTPException(403, "not allowed")
    if b.get("mode") not in MD.MODES: raise HTTPException(400, "mode must be one of " + ",".join(MD.MODES))
    if b["mode"] == "live" and not config.PUBLIC_RELEASE_APPROVED: raise HTTPException(409, "live mode is locked: set PUBLIC_RELEASE_APPROVED=1 only after clinical and regulatory approval")
    MD.set_mode(b["mode"])
    with Session() as s: audit(s, "admin_key", "mode_change", b["mode"]); s.commit()
    return api_mode()


@app.post("/api/research")
async def api_research(request: Request):
    if MD.get_mode() != "silent": raise HTTPException(403, "research logging is off")
    limit(f"research:{request.client.host}", 60, 60)
    try: MD.save(MD.clean(await _json(request)))
    except ValueError as e: raise HTTPException(400, str(e))
    return {"ok": 1}


@app.post("/api/research/outcome")
async def api_research_outcome(request: Request):
    limit(f"admin:{request.client.host}", 60, 60); b = await _json(request)
    if not MD.key_ok(b.get("key")): raise HTTPException(403, "not allowed")
    if b.get("outcome") not in MD.OUTCOMES: raise HTTPException(400, "unknown outcome")
    n = MD.set_outcome(str(b.get("sid")), b["outcome"], str(b.get("source", "hospital")))
    if not n: raise HTTPException(404, "unknown sid")
    return {"updated": n}


@app.get("/api/research/export")
def api_research_export(request: Request, x_admin_key: str = Header(default="")):   # header only, never the URL
    limit(f"admin:{request.client.host}", 10, 60)
    if not MD.key_ok(x_admin_key): raise HTTPException(403, "not allowed")
    return Response(MD.export_csv(), media_type="text/csv; charset=utf-8")


# ---------------- legacy API (current caller PWA)
@app.post("/api/sos")
async def api_sos(request: Request):
    limit(f"sos:{request.client.host}", 30, 60)
    try: body = json.loads(await request.body())
    except Exception: raise HTTPException(400, "bad SOS: invalid JSON")
    return create_incident(body)


@app.get("/api/incidents")
def api_incidents(u: User = Depends(user(["dispatcher"]))):   # incident locations are not public
    with Session() as s:
        return [{k: v for k, v in _legacy(s, i).items() if k in ("id", "cond", "sev", "status", "ambulance", "lat", "lng", "hosp", "hlat", "hlng")}
                for i in s.query(Incident).filter(Incident.status.in_(ACTIVE)).order_by(Incident.created.desc()).limit(200)]


_SIM = {}
@app.get("/api/track")
def api_track(request: Request, id: str, tk: str = "", lat: float | None = None, lng: float | None = None):
    limit(f"track:{request.client.host}", 120, 60)
    with Session() as s:
        inc = s.get(Incident, id)
        if not _tk_ok(inc, tk): raise HTTPException(403, "not allowed")   # D-126 (C14): the same answer for an unknown id and a wrong key
        if lat is not None and lng is not None: inc.lat, inc.lon = lat, lng; s.commit()
        p = (inc.lat, inc.lon); out = {"id": id, "status": inc.status, "patient": {"lat": p[0], "lng": p[1]}}
        a = s.get(Ambulance, inc.ambulance_id) if inc.ambulance_id else None
        if a:
            live = a.last_gps and (now() - a.last_gps).total_seconds() < 60
            if live: pos, src = (a.lat, a.lon), "live"
            elif config.DEMO_MOVE: pos, src = _demo_pos(inc, a), "demo"
            else: pos, src = (a.lat, a.lon), "last_known"
            r = S.route(pos, p)
            out["ambulance"] = {"id": a.code, "lat": pos[0], "lng": pos[1], "src": src, "type": a.type}
            out["to_patient"] = {"km": round(r["km"], 1), "min": max(0, round(r["min"])), "line": r["line"][:: max(1, len(r["line"]) // 150)], "src": r["src"]}
            out["arrived"] = S.km(*pos, *p) < 0.15
        h = s.get(Hospital, inc.hospital_id) if inc.hospital_id else None
        if h:
            r = S.route(p, (h.lat, h.lon), ttl=300)
            pa = s.query(PreAlert).filter(PreAlert.incident_id == id, PreAlert.hospital_id == h.id).order_by(PreAlert.id.desc()).first()
            out["hospital"] = {"name": h.name, "lat": h.lat, "lng": h.lon, "km": round(r["km"], 1), "min": round(r["min"]), "line": r["line"][:: max(1, len(r["line"]) // 150)],
                               "prealert": pa.status if pa else None}
        return out


def _demo_pos(inc, a):
    import bisect
    st = _SIM.get(inc.id)
    if not st:
        r = S.route((a.base_lat, a.base_lon), (inc.lat, inc.lon), ttl=3600); L = r["line"]; cum = [0.0]
        for u, v in zip(L, L[1:]): cum.append(cum[-1] + S.km(u[0], u[1], v[0], v[1]))
        st = _SIM[inc.id] = {"L": L, "cum": cum, "v": r["km"] / (r["min"] / 60) if r["min"] > 0.2 else 35.0, "t0": time.time()}
    el = (time.time() - st["t0"]) / 3600 * st["v"]
    if el >= st["cum"][-1]: return tuple(st["L"][-1])
    i = bisect.bisect(st["cum"], el) - 1; f = (el - st["cum"][i]) / ((st["cum"][i + 1] - st["cum"][i]) or 1e-9); u, v = st["L"][i], st["L"][i + 1]
    return (u[0] + (v[0] - u[0]) * f, u[1] + (v[1] - u[1]) * f)


@app.delete("/api/incident")
def api_incident_erase(request: Request, id: str, tk: str = ""):
    """D-126 (C14): the caller can erase their own record once no ambulance job is running. Personal data is removed; the outcome row stays."""
    limit(f"erase:{request.client.host}", 20, 60)
    with Session() as s:
        inc = s.get(Incident, id)
        if not _tk_ok(inc, tk): raise HTTPException(403, "not allowed")
        if inc.status in ACTIVE: raise HTTPException(409, "an ambulance job is still running; call 108 if you need help")
        scrub_incident(inc); audit(s, "citizen", "incident_erased", id); s.commit()
    return {"erased": 1}


@app.post("/api/amb/loc")
def api_amb_loc(body: dict):
    with Session() as s:
        a = s.query(Ambulance).filter(Ambulance.code == str(body.get("id"))).first()
        if not a or not config.DRIVER_KEY or not hmac.compare_digest(str(body.get("key") or ""), config.DRIVER_KEY): raise HTTPException(403, "not allowed")   # D-126: no key set = endpoint closed (drivers use /v1/driver/location)
        a.lat, a.lon, a.last_gps = float(body["lat"]), float(body["lng"]), now(); s.commit()
    S.HUB.emit("ambulance", {"code": body["id"], "lat": body["lat"], "lng": body["lng"]}, roles={"dispatcher", "admin"}); return {"ok": 1}


@app.get("/api/geo")
def api_geo(request: Request, lat: float, lng: float, lang: str = "en"):
    limit(f"geoip:{request.client.host}", 20, 60)
    limit("geo", 1, 1.05)   # Nominatim usage policy: max 1 request/second
    q = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode({"format": "jsonv2", "lat": lat, "lon": lng, "zoom": 18, "accept-language": lang})
    try: return {"address": json.load(urllib.request.urlopen(urllib.request.Request(q, headers={"User-Agent": f"{config.APP_NAME}/2.0 ({os.environ.get('GEO_CONTACT', 'contact not set')})"}), timeout=4)).get("display_name", "")}
    except Exception as e: raise HTTPException(503, f"address lookup unavailable: {e}")


@app.post("/api/stt")
async def api_stt(request: Request, lang: str = "hi", yn: int = 0):
    limit(f"stt:{request.client.host}", 20, 60)
    key = os.environ.get("GROQ_API_KEY", "")
    if not key: raise HTTPException(503, "GROQ_API_KEY not set on the server")
    audio = await request.body()
    if not 0 < len(audio) <= 5_000_000: raise HTTPException(400, "bad audio size")
    ctype = request.headers.get("content-type", "audio/webm"); b = uuid.uuid4().hex; ext = {"webm": "webm", "mp4": "mp4", "aac": "m4a", "x-m4a": "m4a", "mpeg": "mp3", "ogg": "ogg", "wav": "wav"}.get(ctype.split(";")[0].split("/")[-1], "webm")
    part = lambda k, v: f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    body = (part("model", os.environ.get("STT_MODEL", "whisper-large-v3-turbo")) + part("language", lang if lang in ("hi", "en") else "hi") + part("temperature", "0")
            + f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.{ext}"\r\nContent-Type: {ctype.split(";")[0]}\r\n\r\n'.encode() + audio + f"\r\n--{b}--\r\n".encode())
    try:
        r = urllib.request.Request("https://api.groq.com/openai/v1/audio/transcriptions", body, {"Authorization": "Bearer " + key, "Content-Type": "multipart/form-data; boundary=" + b})
        text = json.load(urllib.request.urlopen(r, timeout=15)).get("text", "").strip()
    except Exception as e: raise HTTPException(502, f"speech service failed: {e}")
    return {"text": "" if text.lower().strip(" .!।") in {"thank you", "thanks for watching", "धन्यवाद", "you", "bye"} else text}


@app.get("/api/tts")
def api_tts(request: Request, text: str, lang: str = "en"):
    limit(f"tts:{request.client.host}", 30, 60)
    try:
        import edge_tts
        async def go():
            buf = b""
            async for c in edge_tts.Communicate(text[:1500], {"hi": "hi-IN-SwaraNeural"}.get(lang, "en-IN-NeerjaNeural"), rate="-15%").stream():
                if c["type"] == "audio": buf += c["data"]
            return buf
        buf = asyncio.run(go())
        if not buf: raise RuntimeError("no audio")
        return Response(buf, media_type="audio/mpeg")
    except Exception as e: raise HTTPException(503, f"voice unavailable: {e}")


# ---------------- product API
@app.get("/v1/me")
def me(u: User = Depends(user())):
    with Session() as s:
        a = s.get(Ambulance, u.ambulance_id) if u.ambulance_id else None; h = s.get(Hospital, u.hospital_id) if u.hospital_id else None
        return {"user_id": u.id, "phone": u.phone, "role": u.role, "name": u.name, "ambulance": a.code if a else None, "hospital_id": h.id if h else None, "hospital": h.name if h else None}


@app.get("/v1/hospital/me")
def hospital_me(u: User = Depends(user(["hospital"]))):
    with Session() as s:
        h = s.get(Hospital, u.hospital_id) or (_ for _ in ()).throw(HTTPException(400, "no hospital linked to this account"))
        return {"id": h.id, "name": h.name, "icu_free": h.icu_free, "icu_total": h.icu_total, "vent_free": h.vent_free, "beds_free": h.beds_free, "accepting": h.accepting,
                **{f"cap_{k}": getattr(h, f"cap_{k}") for k in S.SPECS}, "updated": h.status_updated.isoformat() if h.status_updated else None}


@app.get("/v1/hospitals")
def hospitals():
    with Session() as s:
        return [{"id": h.id, "name": h.name, "lat": h.lat, "lon": h.lon, "type": h.type, "icu_free": h.icu_free, "icu_total": h.icu_total, "vent_free": h.vent_free,
                 "beds_free": h.beds_free, "accepting": h.accepting, "capabilities": [k for k in S.SPECS if getattr(h, f"cap_{k}")],
                 "updated": h.status_updated.isoformat() if h.status_updated else None} for h in s.query(Hospital).all()]


@app.get("/v1/ambulances")
def ambulances(u: User = Depends(user(["dispatcher"]))):
    with Session() as s:
        return [{"id": a.id, "code": a.code, "type": a.type, "district": a.district, "lat": a.lat, "lon": a.lon, "status": a.status,
                 "live": bool(a.last_gps and (now() - a.last_gps).total_seconds() < 60)} for a in s.query(Ambulance).all()]


@app.get("/v1/incidents")
def incidents(active: bool = True, u: User = Depends(user(["dispatcher"]))):
    with Session() as s:
        q = s.query(Incident); q = q.filter(Incident.status.in_(ACTIVE + ("no_ambulance",))) if active else q
        return [{**_legacy(s, i), "created": i.created.isoformat(), "need_spec": i.need_spec, "need_icu": i.need_icu, "need_als": i.need_als, "times": i.t()}
                for i in q.order_by(Incident.created.desc()).limit(500)]


@app.post("/v1/incidents/{iid}/als_ack")
def als_ack(iid: str, body: dict | None = None, u: User = Depends(user(["dispatcher"]))):
    """D-128: the dispatcher confirms they have seen that the crew needs ALS on a BLS vehicle; the flag clears and the action is audited."""
    with Session() as s:
        i = s.get(Incident, iid) or (_ for _ in ()).throw(HTTPException(404, "unknown incident"))
        p = i.p()
        if not p.get("als_upgrade_needed"): return {"ok": 1, "was_flagged": False}
        p["als_upgrade_needed"] = False; p["als_ack_by"] = u.phone; i.payload = json.dumps(p)
        audit(s, u.phone, "als_upgrade_ack", iid, note=str((body or {}).get("note") or "")[:200]); s.commit()
    return {"ok": 1, "was_flagged": True}


@app.get("/v1/incidents/{iid}/recommendation")
def recommendation(iid: str, u: User = Depends(user(["dispatcher"]))):
    with Session() as s:
        i = s.get(Incident, iid) or (_ for _ in ()).throw(HTTPException(404, "unknown incident"))
        declined = {x.hospital_id for x in s.query(PreAlert).filter(PreAlert.incident_id == i.id, PreAlert.status == "declined")}   # D-122: never offer a hospital that declined
        a, h, eta, src, recs = S.choose(s, i.lat, i.lon, i.need_spec, i.need_icu, i.need_als, exclude_hosp=declined)
        return {"ambulance": a.code if a else None, "hospital": h.name if h else None, "eta_min": eta, "eta_src": src, "hospital_options": recs}


@app.post("/v1/incidents/{iid}/override")
def override(iid: str, body: dict, u: User = Depends(user(["dispatcher"]))):
    with Session() as s:
        i = s.get(Incident, iid) or (_ for _ in ()).throw(HTTPException(404, "unknown incident"))
        if body.get("ambulance_code"):
            new = s.query(Ambulance).filter(Ambulance.code == body["ambulance_code"]).one()
            if new.status != "available": raise HTTPException(409, "ambulance not available")
            if i.ambulance_id: s.get(Ambulance, i.ambulance_id).status = "available"
            new.status, i.ambulance_id = "assigned", new.id
            if i.status in ("no_ambulance", "new"): _stamp(i, "assigned")
        if body.get("hospital_id"):
            h = s.get(Hospital, int(body["hospital_id"]))
            for q in s.query(PreAlert).filter(PreAlert.incident_id == i.id, PreAlert.status == "accepted", PreAlert.bed_hold_until.isnot(None), PreAlert.hospital_id != h.id):
                _release(s, q); q.status = "superseded"   # D-122 (C7): a held bed at the old hospital is given back
            i.hospital_id = h.id; _prealert(s, i, h)
        audit(s, u.phone, "dispatcher_override", iid, **body); s.commit(); out = _legacy(s, i)
    S.HUB.emit("incident", out, roles={"dispatcher", "admin", "driver"}); return out


@app.post("/v1/incidents/{iid}/status")
def set_status(iid: str, body: dict, u: User = Depends(user(["driver", "dispatcher"]))):
    new = body.get("status")
    with Session() as s:
        i = s.get(Incident, iid) or (_ for _ in ()).throw(HTTPException(404, "unknown incident"))
        if u.role == "driver" and i.ambulance_id != u.ambulance_id: raise HTTPException(403, "not your job")
        if new not in FLOW.get(i.status, set()): raise HTTPException(409, f"cannot go from {i.status} to {new}")
        _stamp(i, new)
        h = s.get(Hospital, i.hospital_id) if i.hospital_id else None
        if new == "at_hospital" and h and i.need_icu:
            held = s.query(PreAlert).filter(PreAlert.incident_id == iid, PreAlert.hospital_id == h.id, PreAlert.status == "accepted", PreAlert.bed_hold_until.isnot(None)).first()
            if held: held.bed_hold_until = None                                     # held bed is now used
            else: _take_bed(s, h.id)
        if new in ("closed", "cancelled"):
            for q in s.query(PreAlert).filter(PreAlert.incident_id == iid, PreAlert.status == "accepted", PreAlert.bed_hold_until.isnot(None)): _release(s, q)   # D-122 (C7): unused hold on cancel
        if new in ("closed", "cancelled") and i.ambulance_id:
            a = s.get(Ambulance, i.ambulance_id); a.status = "available"
        audit(s, u.phone, "status", iid, status=new); s.commit(); out = _legacy(s, i)
    S.HUB.emit("incident", out, roles={"dispatcher", "admin", "driver"}); return out


# ---------------- v4: emergency mode (caller cannot enter data) and crew assessment (AVPU, GCS, vitals)
@app.post("/api/sos/emergency")
async def api_sos_emergency(request: Request):
    """One-tap / auto-escalated emergency: location only. Ambulance + nearest capable hospital (generic critical profile, D-13) at once;
    the crew then enters AVPU/GCS/vitals via /v1/incidents/{id}/assessment and the destination is re-picked."""
    limit(f"sos:{request.client.host}", 30, 60)
    try: body = json.loads(await request.body())
    except Exception: raise HTTPException(400, "bad SOS: invalid JSON")
    body = dict(body); body.setdefault("id", "EM" + uuid.uuid4().hex[:10]); body.update(cond="emergency", sev="critical", amb=True, emergency=True)
    body["trigger"] = body.get("trigger") if body.get("trigger") in ("button", "timeout") else "button"
    return create_incident(body)


@app.post("/v1/incidents/{iid}/assessment")
def crew_assessment(iid: str, body: dict, u: User = Depends(user(["driver", "dispatcher"]))):
    """The crew enters what they measured. Severity can only go UP from the AVPU/GCS/vitals safety floors (unless the crew states a lower severity
    explicitly); needs are recomputed, the destination is re-picked for the same ambulance, and the receiving hospital's pre-alert is refreshed."""
    with Session() as s:
        i = s.get(Incident, iid) or (_ for _ in ()).throw(HTTPException(404, "unknown incident"))
        if u.role == "driver" and i.ambulance_id != u.ambulance_id: raise HTTPException(403, "not your job")
        if i.status not in ("assigned", "en_route", "on_scene", "transporting"): raise HTTPException(409, f"cannot assess an incident that is {i.status}")
        try: a = TR.assess(body, current_sev=i.sev, emergency=bool(i.p().get("emergency")))
        except TR.AssessmentError as e: raise HTTPException(422, str(e))
        cond = str(body.get("cond") or "").strip()
        new_cond = cond if S.APP_NAMES.get(cond.lower(), cond.lower()) in S.COND else (i.cond if S.APP_NAMES.get(i.cond.lower(), i.cond.lower()) in S.COND else ("emergency" if i.p().get("emergency") else i.cond))
        spec, icu, als = TR.needs_after_assessment(S.APP_NAMES.get(new_cond.lower(), new_cond), a["sev"], S.COND, S.needs)
        amb = s.get(Ambulance, i.ambulance_id) if i.ambulance_id else None
        old_h = s.get(Hospital, i.hospital_id) if i.hospital_id else None
        declined = {x.hospital_id for x in s.query(PreAlert).filter(PreAlert.incident_id == i.id, PreAlert.status == "declined")}
        h, recs = S.best_hospital(s, i.lat, i.lon, spec, icu, amb, exclude_hosp=declined)
        prev = {"sev": i.sev, "cond": i.cond, "hospital": old_h.name if old_h else None}
        i.cond, i.sev, i.need_spec, i.need_icu, i.need_als = new_cond, a["sev"], spec, icu, als
        a["at"] = now().isoformat(); a["by"] = u.phone; a["cond"] = new_cond
        p = i.p(); p["crew"] = a; p["crew_history"] = (p.get("crew_history") or [])[-19:] + [a]; i.payload = json.dumps(p)
        changed = bool(h and (not old_h or h.id != old_h.id))
        if h and changed:
            for q in s.query(PreAlert).filter(PreAlert.incident_id == i.id, PreAlert.status == "accepted", PreAlert.bed_hold_until.isnot(None)):   # release the old hospital's held ICU bed
                _release(s, q); q.status = "superseded"
            i.hospital_id = h.id; _prealert(s, i, h)
        elif old_h: S.HUB.emit("prealert", {"incident": i.id, "hospital_id": old_h.id}, roles={"hospital", "dispatcher", "admin"})   # same hospital: refresh its view
        als_upgrade = bool(als and amb and amb.type != "ALS")
        if als_upgrade: p = i.p(); p["als_upgrade_needed"] = True; i.payload = json.dumps(p)   # C9: stays on the incident until the dispatcher acts
        audit(s, u.phone, "crew_assessment", iid, avpu=a["avpu"], gcs=a["gcs"], sev=a["sev"], flags=a["flags"], hospital_changed=changed, als_upgrade_needed=als_upgrade, prev=prev)
        s.commit(); out = _legacy(s, i)
    S.HUB.emit("incident", out, roles={"dispatcher", "admin", "driver"})
    if als_upgrade: S.HUB.emit("als_upgrade", {"incident": iid, "ambulance": out.get("ambulance"), "ambulance_type": out.get("ambulance_type")}, roles={"dispatcher", "admin"})
    return {"incident": out, "assessment": a, "previous": prev, "hospital_changed": changed, "als_upgrade_needed": als_upgrade, "hospital_options": recs}


@app.get("/v1/driver/job")
def driver_job(u: User = Depends(user(["driver"]))):
    with Session() as s:
        i = s.query(Incident).filter(Incident.ambulance_id == u.ambulance_id, Incident.status.in_(ACTIVE)).order_by(Incident.created.desc()).first()
        return {**_legacy(s, i), "need_icu": i.need_icu, "need_als": i.need_als, "need_spec": i.need_spec, "next": sorted(FLOW.get(i.status, []))} if i else {"job": None}


@app.post("/v1/driver/location")
def driver_location(body: dict, u: User = Depends(user(["driver"]))):
    with Session() as s:
        a = s.get(Ambulance, u.ambulance_id) or (_ for _ in ()).throw(HTTPException(400, "no ambulance linked to this account"))
        a.lat, a.lon, a.last_gps = float(body["lat"]), float(body["lon"]), now(); s.commit(); code = a.code
    S.HUB.emit("ambulance", {"code": code, "lat": body["lat"], "lng": body["lon"]}, roles={"dispatcher", "admin"}); return {"ok": True}


@app.put("/v1/hospital/status")
def hospital_status(body: dict, u: User = Depends(user(["hospital"]))):
    with Session() as s:
        h = s.get(Hospital, u.hospital_id) or (_ for _ in ()).throw(HTTPException(400, "no hospital linked to this account"))
        for k in ("icu_free", "vent_free", "beds_free"):
            if k in body: setattr(h, k, max(0, int(body[k])))
        for k in ("accepting", *[f"cap_{x}" for x in S.SPECS]):
            if k in body: setattr(h, k, bool(body[k]))
        if "icu_free" in body:   # D-122 (C7): the hospital's own count already reflects its held beds, so they are not added back later
            s.query(PreAlert).filter(PreAlert.hospital_id == h.id, PreAlert.bed_hold_until.isnot(None)).update({PreAlert.bed_hold_until: None}, synchronize_session=False)
        h.status_updated = now(); audit(s, u.phone, "hospital_status", h.id, **body); s.commit(); hid = h.id
    S.HUB.emit("hospital", {"id": hid, **body}, roles={"dispatcher", "admin"}); return {"ok": True}


@app.get("/v1/hospital/prealerts")
def hospital_prealerts(u: User = Depends(user(["hospital"]))):
    with Session() as s:
        out = []
        for q in s.query(PreAlert).filter(PreAlert.hospital_id == u.hospital_id).order_by(PreAlert.id.desc()).limit(50):
            i = s.get(Incident, q.incident_id); L = _legacy(s, i)
            out.append({"prealert_id": q.id, "status": q.status, "created": q.created.isoformat(), "incident": i.id, "cond": i.cond, "sev": i.sev, "need_icu": i.need_icu,
                        "ambulance": L["ambulance"], "eta_min": L["eta_min"], "incident_status": i.status, "emergency": L["emergency"], "crew": L["crew"]})
        return out


@app.post("/v1/prealerts/{pid}/respond")
def prealert_respond(pid: int, body: dict, u: User = Depends(user(["hospital"]))):
    with Session() as s:
        q = s.get(PreAlert, pid) or (_ for _ in ()).throw(HTTPException(404, "unknown pre-alert"))
        if q.hospital_id != u.hospital_id and u.role != "admin": raise HTTPException(403, "not your hospital")
        if q.status != "pending": raise HTTPException(409, f"pre-alert already {q.status}")
        i = s.get(Incident, q.incident_id); h = s.get(Hospital, q.hospital_id); q.responded = now(); q.reason = str(body.get("reason", ""))[:200]
        if body.get("accept"):
            q.status = "accepted"
            if i.need_icu and _take_bed(s, h.id): q.bed_hold_until = now() + dt.timedelta(minutes=config.BED_HOLD_MIN)   # D-122 (C7): atomic
        else:   # decline -> re-optimise the destination for the same ambulance, excluding hospitals that declined
            q.status = "declined"
            declined = {x.hospital_id for x in s.query(PreAlert).filter(PreAlert.incident_id == i.id, PreAlert.status == "declined")}
            amb = s.get(Ambulance, i.ambulance_id) if i.ambulance_id else None
            h2, _ = S.best_hospital(s, i.lat, i.lon, i.need_spec, i.need_icu, amb, exclude_hosp=declined)   # D-122 (C8): the crew stays; only the destination is chosen again
            if h2: i.hospital_id = h2.id; _prealert(s, i, h2)
            else: audit(s, u.phone, "no_alternative_hospital", i.id)
        audit(s, u.phone, "prealert_" + q.status, i.id, hospital=h.name, reason=q.reason); s.commit(); out = _legacy(s, i)
    S.HUB.emit("incident", out, roles={"dispatcher", "admin", "driver"}); return out


@app.get("/v1/audit")
def audit_log(limit_n: int = 200, u: User = Depends(user(["admin"]))):
    with Session() as s:
        return [{"t": a.t.isoformat(), "actor": a.actor, "action": a.action, "entity": a.entity, "detail": json.loads(a.detail)} for a in s.query(Audit).order_by(Audit.id.desc()).limit(limit_n)]


@app.websocket("/v1/ws")
async def ws(websocket: WebSocket, token: str = ""):
    try: role = jwt.decode(token, config.JWT_SECRET, ["HS256"])["role"]
    except Exception: await websocket.close(code=4401); return
    await websocket.accept(); await S.HUB.join(websocket, role)
    try:
        while True: await websocket.receive_text()
    except WebSocketDisconnect: S.HUB.leave(websocket, role)


# ---------------- maintenance: expire bed holds and unanswered pre-alerts
def purge_expired(s):
    """D-126 (C14): retention. Incidents older than RETENTION_DAYS lose their personal data (see scrub_incident)."""
    cut = now() - dt.timedelta(days=config.RETENTION_DAYS); n = 0
    for i in s.query(Incident).filter(Incident.created < cut):
        if "scrubbed" not in i.p(): scrub_incident(i); n += 1
    if n: audit(s, "system", "retention_purge", "-", incidents=n)
    return n


def _maintenance():
    last_purge = 0.0
    while True:
        time.sleep(30)
        try:
            if time.time() - last_purge > 3600:
                last_purge = time.time()
                with Session() as s: purge_expired(s); s.commit()
            with Session() as s:
                for q in s.query(PreAlert).filter(PreAlert.status == "accepted", PreAlert.bed_hold_until.isnot(None), PreAlert.bed_hold_until < now()):
                    h = s.get(Hospital, q.hospital_id); _release(s, q); audit(s, "system", "bed_hold_expired", q.incident_id, hospital=h.name)
                for q in s.query(PreAlert).filter(PreAlert.status == "pending", PreAlert.created < now() - dt.timedelta(minutes=config.PREALERT_TIMEOUT_MIN)):
                    q.status = "expired"; audit(s, "system", "prealert_expired", q.incident_id)
                    S.HUB.emit("prealert", {"incident": q.incident_id, "hospital_id": q.hospital_id, "status": "expired"}, roles={"hospital", "dispatcher", "admin"})
                s.commit()
        except Exception as e: print("maintenance:", e)


# ---------------- static caller PWA (whitelist only) and health
STATIC = {"/": "index.html", "/index.html": "index.html", "/sw.js": "sw.js", "/manifest.json": "manifest.json", "/triage_model.js": "triage_model.js", "/triage_model_v3.js": "triage_model_v3.js"}
CONSOLE = os.path.join(config.ROOT, "product", "web", "dist")   # built consoles (dispatcher, hospital, driver): npm run build


@app.get("/health")
def health():
    with Session() as s: return {"ok": True, "app": config.APP_NAME, "notice": config.RESEARCH_PROTOTYPE_NOTICE, "public_release_approved": config.PUBLIC_RELEASE_APPROVED, "policy": config.DISPATCH_POLICY, "ambulances": s.query(Ambulance).count(), "hospitals": s.query(Hospital).count()}


@app.get("/{path:path}")
def static(path: str):
    if path == "console" or path.startswith("console/"):     # single-page consoles: assets or index.html
        rel = path[len("console"):].lstrip("/"); f = os.path.normpath(os.path.join(CONSOLE, rel))
        if not f.startswith(os.path.normpath(CONSOLE)): raise HTTPException(404, "not found")
        if rel and os.path.isfile(f): return FileResponse(f)
        idx = os.path.join(CONSOLE, "index.html")
        if os.path.isfile(idx): return FileResponse(idx)
        raise HTTPException(404, "console not built (run npm run build in product/web)")
    f = STATIC.get("/" + path)
    if not f: raise HTTPException(404, "not found")
    return FileResponse(os.path.join(config.ROOT, f))
