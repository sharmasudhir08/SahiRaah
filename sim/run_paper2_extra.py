r"""Paper 2 extra analyses requested by the reviewer (D-103). Results go to results/paper2_extra (the main run in results/paper2_sim is not touched).
  X1  B2V (B2 with the same refreshed ICU bed view as B3) next to B1, B2 and B3 at demand x0.5, x1.0, x1.5 (30 replications).
  X2  Hospital data refresh (static, 120 min, 30 min, live) x baseline ICU occupancy (0.6, 0.8, 0.95) x background ICU turnover (off, on),
      policies B1, B2, B2V, B3, demand x1.0 (10 replications). Operating occupancy (mean ICU occupancy after warm-up) is recorded for every run.
Every finished job is saved in results/paper2_extra/job_cache and skipped on restart. Run from the project root:
    .\.venv\Scripts\python.exe sim\run_paper2_extra.py        (add --smoke for a 3-day test in a temporary folder)
"""
import os, sys, json, time, hashlib, argparse, itertools
ap = argparse.ArgumentParser(); ap.add_argument("--smoke", action="store_true"); ARGS = ap.parse_args()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["SIM_RES_DIR"] = os.path.join(ROOT, "results", "paper2_extra_smoke" if ARGS.smoke else "paper2_extra")
if ARGS.smoke: os.environ["SIM_DAYS"] = "3"; os.environ["SIM_WARMUP_DAYS"] = "2"
sys.path.insert(0, os.path.join(ROOT, "sim")); sys.path.insert(0, os.path.join(ROOT, "validation"))
import numpy as np, pandas as pd
import des_run as dr, config as C
from multiprocessing import Pool
POL4 = ("B1", "B2", "B2V", "B3")
RES = C.RES; CD = os.path.join(RES, "job_cache"); os.makedirs(CD, exist_ok=True)


def jobs():
    J = []
    for dm in (0.5, 1.0, 1.5):
        for r in range(30): J.append(("x1_main", dict(dr.BASE, demand=dm, policies=POL4, tag="x1_main"), r))
    for u, o, bg in itertools.product((-1, 120, 30, 0), (0.6, 0.8, 0.95), (False, True)):
        tag = f"x2_refresh={u}_occ={o}_bg={int(bg)}"
        for r in range(10): J.append(("x2", dict(dr.BASE, update_min=u, occupancy=o, bg_turnover=bg, policies=POL4, tag=tag), r))
    return J[:2] if ARGS.smoke else J


def jid(j): return hashlib.md5(json.dumps([j[1], j[2]], sort_keys=True, default=str).encode()).hexdigest()[:16]


def init(D):
    import no_throttle; no_throttle.disable(); task.D = D


def task(j):
    _, sc, rep = j; D = task.D; S = dr.calls(D, sc, rep); rows = []
    for pol in sc["policies"]:
        R, busy, is_als, occ = dr.simulate(D, sc, pol, S, explain=False, track_icu=True); row = dr.summarise(R, busy, is_als, D, sc, pol, rep)
        o = occ[occ.day >= C.WARMUP_DAYS].icu_occupancy if len(occ) else pd.Series([float("nan")])
        row["icu_occ_mean"] = float(o.mean()); row["icu_occ_last"] = float(occ.icu_occupancy.iloc[-1]) if len(occ) else float("nan"); row.pop("policies", None); rows.append(row)
    return j, rows


def ci(x, seed=0):
    x = np.asarray(x, float); x = x[~np.isnan(x)]
    if len(x) < 2: return [float("nan")] * 2
    r = np.random.default_rng(seed); m = [r.choice(x, len(x)).mean() for _ in range(2000)]; return [float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))]


def main():
    import runlog; runlog.start(os.path.join(RES, "run.log")); t0 = time.time(); D = dr.load_inputs(); J = jobs(); rows = []; todo = []
    for j in J:
        f = os.path.join(CD, jid(j) + ".json")
        if os.path.exists(f): rows += json.load(open(f))
        else: todo.append(j)
    print(f"{len(J)} jobs; {len(J) - len(todo)} already saved; {len(todo)} to run", flush=True); tp = time.time()
    if todo:
        with Pool(max(1, min(len(todo), (os.cpu_count() or 4) - 2)), initializer=init, initargs=(D,)) as pool:
            for k, (jb, res) in enumerate(pool.imap_unordered(task, todo), 1):
                json.dump(res, open(os.path.join(CD, jid(jb) + ".json"), "w"), default=str); rows += res; el = time.time() - tp
                print(f"[progress] {len(J) - len(todo) + k}/{len(J)} jobs done; elapsed {el / 60:.0f} min; estimated remaining {el / k * (len(todo) - k) / 60:.0f} min", flush=True)
    Rr = pd.DataFrame(rows); Rr.to_csv(os.path.join(RES, "runs_extra.csv"), index=False); out = []
    for (tag, dm), g in Rr.groupby(["tag", "demand"]):
        for o in ("tdc_crit_median", "first_capable_crit", "crit_within_60", "als_unmet", "response_mean"):
            w = g.pivot_table(index="rep", columns="policy", values=o)
            for a, z in (("B3", "B1"), ("B3", "B2"), ("B3", "B2V"), ("B2V", "B2"), ("B2V", "B1")):
                if a in w and z in w:
                    d = (w[a] - w[z]).dropna().values; l, h = ci(d); out.append(dict(tag=tag, demand=dm, outcome=o, comparison=f"{a} - {z}", mean_diff=float(d.mean()), ci_lo=l, ci_hi=h, n=len(d),
                                                                                   mean_a=float(w[a].mean()), mean_z=float(w[z].mean())))
    pd.DataFrame(out).to_csv(os.path.join(RES, "extra_statistics.csv"), index=False)
    Rr.groupby(["tag", "demand", "policy"])[["tdc_crit_median", "first_capable_crit", "crit_within_60", "icu_occ_mean", "icu_occ_last", "als_unmet", "util_als"]].mean().reset_index().to_csv(os.path.join(RES, "extra_means.csv"), index=False)
    print(f"finished in {(time.time() - t0) / 60:.1f} min; files in {RES}", flush=True)


if __name__ == "__main__": main()
