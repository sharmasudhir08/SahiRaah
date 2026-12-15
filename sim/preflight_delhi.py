"""Read-only readiness check for the Delhi dispatch simulation (D-90). Writes nothing. Prints what is present, which travel-time
backend will be used, input sanity checks, and how many calls each stage will simulate.
RUN:  .\\.venv\\Scripts\\python.exe sim\\preflight_delhi.py [--registry models\\registry\\v3_final_<stamp>]
(With SIM_SMOKE_DIR set it checks the smoke folder instead of sim\\build.)"""
import os, sys, json, glob, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C

ap = argparse.ArgumentParser(); ap.add_argument("--registry"); A = ap.parse_args()
ok = True


def chk(label, cond, note=""):
    global ok; ok &= bool(cond); print(f"[{'OK ' if cond else 'MISSING'}] {label} {note}")


print("== raw inputs")
for p in C.PBF + [C.WORLDPOP, C.BEDS, C.S6, C.OSM_HOSP, C.CATS_HTML, C.TITCO]: chk(os.path.relpath(p, C.ROOT), os.path.exists(p))
print("== Paper-1 registry (read only)")
reg = A.registry or (sorted(glob.glob(os.path.join(C.ROOT, "models", "registry", "v3_final_*")) or [None])[-1])
chk("v3_final registry", reg and os.path.isdir(reg), f"-> {reg}")
if reg and os.path.isdir(reg):
    for f in ("MANIFEST.json", "config_v3.json", "dev_oof_predictions.csv.gz", "crit/final_model.joblib", "crit_call/final_model.joblib", "sev/final_model.joblib", "icu/final_model.joblib", "cath/final_model.joblib"):
        chk(f, os.path.exists(os.path.join(reg, f)))
print("== built inputs", C.OUT)
need = ["cells.csv", "hospitals.csv", "ambulances.csv", "patient_pool.csv.gz", "travel_minutes.npz", "build_meta.json"]
built = all(os.path.exists(os.path.join(C.OUT, f)) for f in need)
chk("sim inputs built", built, "" if built else "-> run: .\\.venv\\Scripts\\python.exe sim\\build_inputs.py --paper1-registry <registry>")
if built:
    import numpy as np, pandas as pd
    m = json.load(open(os.path.join(C.OUT, "build_meta.json"))); print("   meta:", {k: m[k] for k in ("backend", "boundary", "n_cells", "n_hosp", "n_amb", "built")})
    A_ = pd.read_csv(os.path.join(C.OUT, "ambulances.csv")); H = pd.read_csv(os.path.join(C.OUT, "hospitals.csv")); P = pd.read_csv(os.path.join(C.OUT, "patient_pool.csv.gz"))
    gc = A_.geocode.astype(str).str.split(":").str[0].value_counts().to_dict(); print("   ambulance geocode:", gc)
    fb = sum(v for k, v in gc.items() if "fallback" in k) / len(A_); print(f"   share of vehicles on a fallback location: {fb:.0%}" + ("  <- REVIEW ambulances.csv before the full run" if fb > 0.3 else ""))
    print(f"   hospitals {len(H)}, with ICU {(H.icu_beds > 0).sum()}, total ICU beds {int(H.icu_beds.sum())}; ALS in fleet statement scenario {int((A_.type_fleet74 == 'ALS').sum())}, as listed {int((A_.type_listed == 'ALS').sum())}")
    print(f"   patient pool {P.kind.value_counts().to_dict()}; predicted-ALS share at call time {P.pred_als_call.mean():.2f}, at scene {P.pred_als.mean():.2f}")
    if P.pred_als_call.mean() > 0.8: print("   NOTE: the frozen call-time model at its 95%-sensitivity threshold flags almost every call ALS (see D-86); the ALS sweep (N4) and the call-category regime are the informative contrasts.")
    M = np.load(os.path.join(C.OUT, "travel_minutes.npz")); print("   travel matrices:", {k: M[k].shape for k in M.files}, f"| median hospital->cell {np.median(M['hosp_cell']):.1f} min free-flow")
print("== travel-time backend")
try:
    import urllib.request; urllib.request.urlopen("http://localhost:5000/nearest/v1/driving/77.2,28.6", timeout=2); print("   OSRM reachable on localhost:5000 (Docker route; NOT approved by the PI)")
except Exception: print("   OSRM not running: the OSM road-graph backend (D-50) is used. Docker/OSRM is not required.")
print("== workload per stage (policy-calls to simulate)")
import des_run as dr
rate = C.ANNUAL_CALLS / 365.0; hor = C.WARMUP_DAYS + C.DAYS
jobs = dr.jobs_list()
def vol(js): return sum(rate * hor * j[0]["demand"] * len(j[0].get("policies", dr.POLICIES)) for j in js)
print(f"   settings: REPS {C.REPS}, DAYS {C.DAYS}, warm-up {C.WARMUP_DAYS}")
print(f"   main only : {sum(1 for j in jobs if j[0].get('tag') == 'main')} jobs, {vol([j for j in jobs if j[0].get('tag') == 'main']):,.0f} policy-calls")
print(f"   full      : {len(jobs)} jobs, {vol(jobs):,.0f} policy-calls")
print("READY" if ok else "NOT READY (see MISSING lines)")
