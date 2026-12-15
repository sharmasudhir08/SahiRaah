"""Operating modes, consent version and de-identified research log (same contract as server.py, D-95), for the product backend.
  demo   : default. Demonstration data; no SMS to contacts.
  live   : advice shown and alerts sent. Refused until PUBLIC_RELEASE_APPROVED=1 (the triage model is not validated for Indian patients).
  silent : research mode. Nothing is shown or dispatched; a de-identified record is kept. Needs ethics approval and a partner service."""
import os, re, json, time, hmac
from . import config
from .db import Session, Research

MODES = ("demo", "live", "silent")
CONSENT_V = "2026-12-v1"
OUTCOMES = ("icu", "death_ed", "death_hospital", "intubation", "cpr", "ward", "discharged", "other")
RFIELDS = {"sid": str, "hour": str, "age": (int, float, type(None)), "age_known": bool, "sex": str, "group": str, "cond_idx": int, "flags": list, "avpu": str,
           "gcs": (int, float, type(None)), "p_crit": (int, float, type(None)), "sev_rule": str, "sev_final": str, "sev_shown": bool, "lat2": (int, float), "lng2": (int, float),
           "consent": str, "app": str, "sos": bool}


def _file(): return os.path.join(config.RUNTIME, "mode.json")


def get_mode():
    try:
        with open(_file()) as f: m = json.load(f)["mode"]
    except Exception: m = os.environ.get("APP_MODE", "demo").lower()
    if m == "live" and not config.PUBLIC_RELEASE_APPROVED: m = "demo"
    return m if m in MODES else "demo"


def set_mode(m, who="admin"):
    with open(_file(), "w") as f: json.dump({"mode": m, "t": time.time(), "by": who}, f)


def key_ok(given):
    """Constant-time check of ADMIN_KEY; an unset key never matches."""
    want = os.environ.get("ADMIN_KEY", "")
    return bool(want) and isinstance(given, str) and hmac.compare_digest(given.encode(), want.encode())


def clean(body):
    """Keep only whitelisted, type-checked fields: no names, phone numbers, addresses, free text or contacts are stored."""
    out = {}
    for k, tp in RFIELDS.items():
        v = body.get(k)
        if k not in body or not isinstance(v, tp) or (isinstance(v, bool) and tp not in (bool,)): continue
        out[k] = v[:40] if isinstance(v, str) else ([str(x)[:40] for x in v[:3]] if isinstance(v, list) else v)
    if not re.fullmatch(r"[A-Za-z0-9\-]{8,40}", str(out.get("sid", ""))): raise ValueError("bad sid")
    return out


def save(rec):
    with Session() as s:
        if not s.get(Research, rec["sid"]): s.add(Research(sid=rec["sid"], t=time.time(), data=json.dumps(rec))); s.commit()


def set_outcome(sid, outcome, source):
    with Session() as s:
        r = s.get(Research, sid)
        if not r: return 0
        r.outcome, r.outcome_src, r.outcome_t = outcome, source[:30], time.time(); s.commit(); return 1


def _cell(v):
    v = str(v)
    if v[:1] in ("=", "+", "@"): v = "'" + v          # spreadsheet formula injection
    return '"' + v.replace('"', '""') + '"'


def export_csv():
    cols = list(RFIELDS); out = [",".join(cols + ["t_server", "outcome", "outcome_src", "outcome_t"])]
    with Session() as s:
        for r in s.query(Research).order_by(Research.t):
            d = json.loads(r.data)
            out.append(",".join([_cell(d.get(k, "")) for k in cols] + [f"{r.t:.0f}", r.outcome or "", _cell(r.outcome_src or ""), str(r.outcome_t or "")]))
    return "\n".join(out)
