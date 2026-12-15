"""Product settings (all overridable by environment variables; secrets only from the environment or the git-ignored .env)."""
import os, secrets

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))   # project folder
RUNTIME = os.environ.get("APP_RUNTIME_DIR", os.path.join(ROOT, "runtime"))
os.makedirs(RUNTIME, exist_ok=True)


def _load_dotenv():
    p = os.path.join(ROOT, ".env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()
APP_NAME = os.environ.get("APP_NAME", "SahiRaah")
# D-79 / audit M26: no public release before the Paper-1 model swap (A2), parity tests and a clinical-safety/regulatory review.
PUBLIC_RELEASE_APPROVED = os.environ.get("PUBLIC_RELEASE_APPROVED", "0") == "1"
RESEARCH_PROTOTYPE_NOTICE = "Research prototype - not for clinical use"                      # PI 2026-11-27 (D-59); formal IP India trademark search still pending
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///" + os.path.join(RUNTIME, "product.sqlite").replace("\\", "/"))   # Postgres: postgresql+psycopg://...
JWT_SECRET = os.environ.get("JWT_SECRET") or (open(os.path.join(RUNTIME, ".jwt_secret")).read().strip() if os.path.exists(os.path.join(RUNTIME, ".jwt_secret")) else None)
if not JWT_SECRET:
    JWT_SECRET = secrets.token_hex(32); open(os.path.join(RUNTIME, ".jwt_secret"), "w").write(JWT_SECRET)
JWT_HOURS = int(os.environ.get("JWT_HOURS", "12"))
OTP_DEV = os.environ.get("OTP_DEV", "0") == "1"                         # development only: OTP is returned in the API reply instead of SMS
SMS_PROVIDER = os.environ.get("SMS_PROVIDER", "console")               # console | fast2sms | msg91 | twilio
DLT_TEMPLATE_SOS = os.environ.get("DLT_TEMPLATE_SOS", "")              # TRAI DLT template ids (needed for production SMS in India)
DLT_TEMPLATE_OTP = os.environ.get("DLT_TEMPLATE_OTP", "")
OSRM_URL = os.environ.get("OSRM_URL", "http://localhost:5000")
ALLOW_PUBLIC_OSRM = os.environ.get("ALLOW_PUBLIC_OSRM", "0") == "1"
DISPATCH_POLICY = os.environ.get("DISPATCH_POLICY", "B3").upper()
LAMBDA = {"cap": 120.0, "load": 10.0, "als": 10.0, "ret": 0.1}          # same weights as the Paper-2 simulation (D-54)
BED_HOLD_MIN = int(os.environ.get("BED_HOLD_MIN", "30"))
PREALERT_TIMEOUT_MIN = int(os.environ.get("PREALERT_TIMEOUT_MIN", "5"))
RETENTION_DAYS = int(os.environ.get("RETENTION_DAYS", "30"))           # D-126 (C14): after this many days an incident loses its address, contacts, free text and exact position (provisional, needs the legal basis)
DEMO_MOVE = os.environ.get("DEMO_MOVE", "0") == "1"                    # demo only: ambulance moves along the road without a driver phone
DRIVER_KEY = os.environ.get("DRIVER_KEY", "")                          # legacy driver page key
CORS_ORIGINS = [o for o in os.environ.get("CORS_ORIGINS", "*").split(",") if o]
