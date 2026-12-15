"""Routing, dispatch (sim/dispatch.py, the same code as the Paper-2 simulation), notifications and live events."""
import os, sys, json, math, time, asyncio, re, threading, urllib.request, urllib.parse, base64
import numpy as np
from . import config
from .db import Ambulance, Hospital

sys.path.insert(0, os.path.join(config.ROOT, "sim")); import dispatch as DP   # noqa: E402
SPECS = DP.SPECS
SPEC_OF = {"Cardiac": "cardiology", "Neurology": "neurology", "Trauma": "trauma", "Gynecology": "gynecology"}
COND = {}
for r in __import__("csv").DictReader(open(os.path.join(config.ROOT, "data", "condition_severity_mapping.csv"), encoding="utf-8")):
    COND[r["condition"].lower()] = (SPEC_OF.get(r["required_specialty"].split("/")[0].strip(), "general"), r["needs_icu"] == "1")


def km(a, b, c, d):
    p = math.radians; x = math.sin(p(c - a) / 2) ** 2 + math.cos(p(a)) * math.cos(p(c)) * math.sin(p(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


APP_NAMES={"heart attack":"heart attack","serious accident":"severe road accident / trauma","severe breathing trouble":"severe breathing difficulty",
 "poisoning":"poisoning / overdose","high fever with fits":"high fever with seizures","deep cut, heavy bleeding":"deep cuts with heavy bleeding",
 "pregnancy problem":"pregnancy complication","broken bone":"fractures (compound)","some breathing trouble":"moderate breathing difficulty",
 "sugar emergency":"diabetic emergency","sprain or small injury":"minor accident / sprain","fever or cold":"fever / flu","small cut or bruise":"minor cuts / bruises",
 "sos emergency":"emergency"}   # 2026-12-13: the caller app's labels differ from the mapping table's


def needs(cond, sev):
    c = str(cond or "").lower(); c = APP_NAMES.get(c, c); spec, icu = COND.get(c, ("general", sev == "critical")); als = sev in ("high", "critical")
    if c in ("sos", "emergency", "unknown", ""): spec, icu, als = "general", True, True   # D-13 generic critical profile
    return spec, bool(icu), bool(als)


# ---------------- routing: local OSRM -> (optional) public demo -> straight-line estimate
def table(src, dst):
    try:
        co = ";".join(f"{b:.6f},{a:.6f}" for a, b in list(src) + list(dst))
        q = (f"{config.OSRM_URL}/table/v1/driving/{co}?sources={';'.join(map(str, range(len(src))))}"
             f"&destinations={';'.join(map(str, range(len(src), len(src) + len(dst))))}")
        return np.array(json.load(urllib.request.urlopen(q, timeout=2))["durations"], float) / 60.0, "road (OSRM)"
    except Exception:
        return np.array([[km(a[0], a[1], b[0], b[1]) * 1.3 / 35 * 60 for b in dst] for a in src]), "estimate"


_RC = {}
def route(a, b, ttl=30):
    k = (round(a[0], 3), round(a[1], 3), round(b[0], 3), round(b[1], 3)); c = _RC.get(k)
    if c and time.time() - c[0] < ttl: return c[1]
    urls = [config.OSRM_URL] + (["https://router.project-osrm.org"] if config.ALLOW_PUBLIC_OSRM else []); r = None
    for u in urls:
        try:
            j = json.load(urllib.request.urlopen(urllib.request.Request(f"{u}/route/v1/driving/{a[1]},{a[0]};{b[1]},{b[0]}?overview=full&geometries=geojson",
                                                                        headers={"User-Agent": "sahiraah/2.0"}), timeout=2))["routes"][0]
            r = {"km": j["distance"] / 1000, "min": j["duration"] / 60, "line": [[y, x] for x, y in j["geometry"]["coordinates"]], "src": "road"}; break
        except Exception: pass
    if r is None:
        d = km(a[0], a[1], b[0], b[1]) * 1.3; r = {"km": d, "min": d / 35 * 60, "line": [list(a), list(b)], "src": "estimate"}
    _RC[k] = (time.time(), r); return r


# ---------------- dispatch
def choose(s, lat, lon, spec, icu, als, policy=None, exclude_hosp=(), top=3):
    """Returns (ambulance, hospital, eta_min, eta_src, recommendations[top]). Uses LIVE hospital status (icu_free, accepting)."""
    policy = (policy or config.DISPATCH_POLICY).upper()
    A = s.query(Ambulance).filter(Ambulance.status == "available").all()
    H = [h for h in s.query(Hospital).filter(Hospital.accepting.is_(True)).all() if h.id not in exclude_hosp]
    if not A or not H: return None, None, None, None, []
    p = (lat, lon); aloc = [(a.lat, a.lon) for a in A]; hl = [(h.lat, h.lon) for h in H]
    hd = {f"cap_{k}_base": np.array([getattr(h, f"cap_{k}") for h in H], int) for k in SPECS}; hd["icu_beds"] = np.array([h.icu_total for h in H])
    if policy == "B1":
        ia = int(np.argmin([km(*p, *x) for x in aloc])); ih = int(np.argmin([km(*p, *x) for x in hl]))
        eta, src = km(*p, *aloc[ia]) * 1.3 / 35 * 60, "estimate"; recs = []
    else:
        ta, src = table(aloc, [p]); th, _ = table([p], hl)
        thb = np.array([[km(*x, a.base_lat, a.base_lon) * 1.3 / 35 * 60 for a in A] for x in hl])
        isals = np.array([a.type == "ALS" for a in A]); fr = np.ones(len(A), bool)
        icu_free = np.array([h.icu_free for h in H]); occ = np.where(hd["icu_beds"] > 0, 1 - icu_free / np.maximum(hd["icu_beds"], 1), 1.0)
        if policy == "B2": ia, ih = DP.b2(fr, isals, als, ta[:, 0], th[0], hd, spec, icu)
        else: ia, ih = DP.b3(fr, isals, als, ta[:, 0], th[0], thb, hd, spec, icu, icu_free, occ, config.LAMBDA)
        eta = float(ta[ia, 0])
        cap = DP.capable(hd, spec, icu, icu_free)   # alternatives for the dispatcher: best hospitals for the chosen ambulance
        hc = th[0] + config.LAMBDA["cap"] * (~cap) + config.LAMBDA["load"] * occ + config.LAMBDA["ret"] * thb[:, ia]
        recs = [{"hospital_id": H[j].id, "hospital": H[j].name, "minutes_to_hospital": round(float(th[0][j]), 1), "capable": bool(cap[j]),
                 "icu_free": int(icu_free[j]), "score": round(float(hc[j]), 1)} for j in np.argsort(hc)[:top]]
    return A[ia], H[ih], eta, src, recs


def best_hospital(s, lat, lon, spec, icu, amb=None, exclude_hosp=(), top=3):
    """v4: re-pick only the DESTINATION for an already-assigned ambulance (used after the crew's on-scene assessment).
    Same score as the B3 hospital term: travel time + capability penalty + ICU load + return-to-base term. Returns (hospital, recommendations)."""
    H = [h for h in s.query(Hospital).filter(Hospital.accepting.is_(True)).all() if h.id not in exclude_hosp]
    if not H: return None, []
    th, _ = table([(lat, lon)], [(h.lat, h.lon) for h in H]); th = th[0]
    hd = {f"cap_{k}_base": np.array([getattr(h, f"cap_{k}") for h in H], int) for k in SPECS}; hd["icu_beds"] = np.array([h.icu_total for h in H])
    icu_free = np.array([h.icu_free for h in H]); occ = np.where(hd["icu_beds"] > 0, 1 - icu_free / np.maximum(hd["icu_beds"], 1), 1.0)
    cap = DP.capable(hd, spec, icu, icu_free)
    ret = np.array([km(h.lat, h.lon, amb.base_lat, amb.base_lon) * 1.3 / 35 * 60 for h in H]) if amb else np.zeros(len(H))
    hc = th + config.LAMBDA["cap"] * (~cap) + config.LAMBDA["load"] * occ + config.LAMBDA["ret"] * ret
    recs = [{"hospital_id": H[j].id, "hospital": H[j].name, "minutes_to_hospital": round(float(th[j]), 1), "capable": bool(cap[j]),
             "icu_free": int(icu_free[j]), "score": round(float(hc[j]), 1)} for j in np.argsort(hc)[:top]]
    return H[int(np.argmin(hc))], recs


# ---------------- notifications (SMS): console in development; DLT templates for production in India
def sms(numbers, text, template=""):
    numbers = [n for n in numbers if n][:5]
    if not numbers: return 0
    prov = config.SMS_PROVIDER
    if prov == "console":
        print(f"[SMS console, NOT sent] {len(numbers)} recipient(s): {text[:120]}"); return 0
    try:
        if prov == "fast2sms":
            r = urllib.request.Request("https://www.fast2sms.com/dev/bulkV2", json.dumps({"route": "q", "message": text, "numbers": ",".join(re.sub(r"\D", "", n)[-10:] for n in numbers)}).encode(),
                                       {"authorization": os.environ.get("FAST2SMS_KEY", ""), "Content-Type": "application/json"})
            return len(numbers) if json.load(urllib.request.urlopen(r, timeout=8)).get("return") else 0
        if prov == "msg91":   # DLT-compliant: template id + variables
            r = urllib.request.Request("https://control.msg91.com/api/v5/flow", json.dumps({"template_id": template, "recipients": [{"mobiles": re.sub(r"\D", "", n)[-12:], "msg": text} for n in numbers]}).encode(),
                                       {"authkey": os.environ.get("MSG91_KEY", ""), "Content-Type": "application/json"})
            urllib.request.urlopen(r, timeout=8); return len(numbers)
        if prov == "twilio":
            sid, tok, frm = (os.environ.get(k, "") for k in ("TWILIO_SID", "TWILIO_TOKEN", "TWILIO_FROM")); ok = 0
            for n in numbers:
                r = urllib.request.Request(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", urllib.parse.urlencode({"To": n, "From": frm, "Body": text}).encode())
                r.add_header("Authorization", "Basic " + base64.b64encode(f"{sid}:{tok}".encode()).decode()); urllib.request.urlopen(r, timeout=8); ok += 1
            return ok
    except Exception as e: print("SMS failed:", e)
    return 0


# ---------------- live events (WebSocket fan-out)
class Hub:
    def __init__(self): self.clients = set(); self.loop = None
    async def join(self, ws, role): self.clients.add((ws, role))
    def leave(self, ws, role): self.clients.discard((ws, role))
    async def _send(self, msg, roles):
        for ws, role in list(self.clients):
            if roles is None or role in roles:
                try: await ws.send_json(msg)
                except Exception: self.clients.discard((ws, role))
    def emit(self, kind, data, roles=None):
        if self.loop is None: return
        asyncio.run_coroutine_threadsafe(self._send({"type": kind, "data": data}, roles), self.loop)


HUB = Hub()
