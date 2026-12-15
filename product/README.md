# SahiRaah product (app name chosen by the PI on 2026-11-27; formal trademark search pending)

Backend (FastAPI) and consoles of the research prototype. It is the reference server for the caller app. `server.py` is the earlier single-file prototype. Not approved for clinical use.

## Run (development)
```powershell
cd <project root>
$env:OTP_DEV="1"; $env:ADMIN_PHONE="+91XXXXXXXXXX"      # development only: OTP shown in the API reply; first admin's phone
.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir product\backend --host 0.0.0.0 --port 8000
```
- Caller app (existing PWA): http://localhost:8000/
- API documentation: http://localhost:8000/docs
- Health check: http://localhost:8000/health

## Test
`.venv\Scripts\python.exe -m pytest product\backend\tests -q` (isolated temporary database; no SMS or external calls)

## Configuration (environment variables; secrets only in the git-ignored `.env`)
| Variable | Purpose |
|---|---|
| `DATABASE_URL` | default SQLite in `runtime/`; PostgreSQL: `postgresql+psycopg://...` |
| `JWT_SECRET` | generated and stored in `runtime/` if not set |
| `OTP_DEV`, `ADMIN_PHONE` | development OTP; bootstrap admin |
| `SMS_PROVIDER` | `console` \| `fast2sms` \| `msg91` \| `twilio` |
| `DLT_TEMPLATE_SOS`, `DLT_TEMPLATE_OTP` | TRAI DLT template ids |
| `OSRM_URL`, `ALLOW_PUBLIC_OSRM` | local routing server; public demo off by default |
| `DISPATCH_POLICY` | `B3` (joint, default), `B2`, `B1` |
| `BED_HOLD_MIN`, `PREALERT_TIMEOUT_MIN` | 30 and 5 |
| `DEMO_MOVE` | demo-only simulated ambulance movement |
| `APP_MODE`, `ADMIN_KEY` | `demo` (default) or `silent`; key for mode change (kill switch = `demo`), outcomes and export |
| `PUBLIC_RELEASE_APPROVED` | `live` mode is refused unless `1`. Set only after clinical and regulatory approval |
| `DEMO_SMS` | `1` lets demo mode send real SMS (test numbers only) |

Seed data: the real CATS fleet and Delhi bed-portal hospitals once `sim/build/` exists (RUNBOOK step 6); otherwise the demo tables. Hospitals start at 20% free ICU (80% occupancy) until they update their status live.
