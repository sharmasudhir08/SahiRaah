"""Staged runner for the Delhi dispatch simulation (D-90). Wraps sim/des_run.py WITHOUT changing it, so the PI can run a
cheap pilot before the multi-hour full run. All stages use the same inputs (sim/build/) and the same code path.

  --stage pilot  main comparison only (B1/B2/B3, demand x1.0), default 3 replications x 7 days after a 14-day warm-up
                 -> results\\paper2_sim_pilot\\   (a feasibility check; NOT a reportable result)
  --stage main   main comparison only (B1/B2/B3 x demand 0.5/1.0/1.5), config REPS x DAYS (30 x 30) -> results\\paper2_sim_main\\
  --stage full   everything in des_run.py (factors, refusal, ALS sweep, Pareto, PSA, sensitivity) -> results\\paper2_sim\\

Options: --reps N, --days N, --warmup N override the stage defaults; --out <folder> overrides the output folder (must not be
models\\registry). Smoke mode (SIM_SMOKE_DIR set) keeps its own tiny settings and only filters the jobs.
RUN (PI):  .\\.venv\\Scripts\\python.exe sim\\run_delhi.py --stage pilot
"""
import os, sys, argparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser(); ap.add_argument("--stage", choices=["pilot", "main", "full"], default="pilot")
ap.add_argument("--reps", type=int); ap.add_argument("--days", type=int); ap.add_argument("--warmup", type=int); ap.add_argument("--out")
ARGS = ap.parse_args()
DEF = {"pilot": dict(reps=3, days=7, warmup=14, out=os.path.join(ROOT, "results", "paper2_sim_pilot")),
       "main": dict(reps=None, days=None, warmup=None, out=os.path.join(ROOT, "results", "paper2_sim_main")),
       "full": dict(reps=None, days=None, warmup=None, out=None)}[ARGS.stage]
for k, env in (("reps", "SIM_REPS"), ("days", "SIM_DAYS"), ("warmup", "SIM_WARMUP_DAYS"), ("out", "SIM_RES_DIR")):   # env must be set BEFORE config is imported (workers re-import it)
    v = getattr(ARGS, k) if getattr(ARGS, k) is not None else DEF[k]
    if v is not None: os.environ[env] = str(v)
if "registry" in os.environ.get("SIM_RES_DIR", "").lower(): sys.exit("refusing to write results into models\\registry")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    import des_run as dr, config as C
    if ARGS.stage != "full":
        full = dr.jobs_list; dr.jobs_list = lambda: [j for j in full() if j[0].get("tag") == "main" and (ARGS.stage == "main" or j[0]["demand"] == 1.0)]   # parent-side filter only; workers just execute the jobs they get
    print(f"stage={ARGS.stage} reps={C.REPS} days={C.DAYS} warmup={C.WARMUP_DAYS} results={C.RES} smoke={bool(C.SMOKE)}", flush=True)
    dr.main()


if __name__ == "__main__":
    main()
