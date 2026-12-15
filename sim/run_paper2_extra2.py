r"""Paper 2 extra analyses (D-110). Results go to results/paper2_extra2; earlier results are not touched.
  X3  Severity-priority queue (highest call-time risk first) against first come, first served: B1, B2, B3 at demand x1.0 and x1.5 (30 replications).
  X4  ALS-mismatch penalty of B3 at 0, 3, 30 and 100 minutes against the base value of 10 (demand x1.0, 10 replications).
Run from the project root:  .\.venv\Scripts\python.exe sim\run_paper2_extra2.py
"""
import os, sys, json, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["SIM_RES_DIR"] = os.path.join(ROOT, "results", "paper2_extra2")
sys.path.insert(0, os.path.join(ROOT, "sim")); sys.path.insert(0, os.path.join(ROOT, "validation"))
import pandas as pd
import des_run as dr, run_paper2_extra as x
from multiprocessing import Pool
RES = os.path.join(ROOT, "results", "paper2_extra2"); CD = os.path.join(RES, "job_cache")
OUT = ("tdc_crit_median", "tdc_crit_p90", "crit_within_60", "first_capable_crit", "als_unmet", "response_mean", "response_p90")


def jobs():
    J = [("x3", dict(dr.BASE, demand=dm, priority=True, policies=("B1", "B2", "B3"), tag="x3_priority"), r) for dm in (1.0, 1.5) for r in range(30)]
    J += [("x4", dict(dr.BASE, lam_als=v, policies=("B3",), tag=f"x4_lam_als={v}"), r) for v in (0.0, 3.0, 30.0, 100.0) for r in range(10)]
    return J


def main():
    os.makedirs(CD, exist_ok=True); t0 = time.time(); D = dr.load_inputs(); rows, todo = [], []
    main_runs = pd.read_csv(os.path.join(ROOT, "results", "paper2_sim", "runs.csv")); main_runs = main_runs[main_runs.tag == "main"]
    # check: with the default queue the changed simulator must reproduce the published run
    x.init(D); _, chk = x.task(("chk", dict(dr.BASE, policies=("B1", "B2", "B3"), tag="chk"), 0))
    for row in chk:
        ref = main_runs[(main_runs.demand == 1.0) & (main_runs.policy == row["policy"]) & (main_runs.rep == 0)].iloc[0]
        for o in OUT: assert abs(row[o] - ref[o]) < 1e-9, (row["policy"], o, row[o], ref[o])
    print("check passed: default simulator reproduces the published replication 0", flush=True)
    for j in jobs():
        f = os.path.join(CD, x.jid(j) + ".json")
        if os.path.exists(f): rows += json.load(open(f))
        else: todo.append(j)
    if todo:
        with Pool(max(1, (os.cpu_count() or 4) - 2), initializer=x.init, initargs=(D,)) as pool:
            for k, (jb, res) in enumerate(pool.imap_unordered(x.task, todo), 1):
                json.dump(res, open(os.path.join(CD, x.jid(jb) + ".json"), "w"), default=str); rows += res
                if k % 20 == 0: print(f"[progress] {k}/{len(todo)} after {(time.time() - t0) / 60:.1f} min", flush=True)
    R = pd.DataFrame(rows); R.to_csv(os.path.join(RES, "runs.csv"), index=False); out = []

    def compare(name, dm, new, old, comparison):
        for o in OUT:
            d = (new.set_index("rep")[o] - old.set_index("rep")[o]).dropna().values; lo, hi = x.ci(d)
            out.append(dict(analysis=name, demand=dm, comparison=comparison, outcome=o, mean_new=float(new[o].mean()), mean_ref=float(old[o].mean()), mean_diff=float(d.mean()), ci_lo=lo, ci_hi=hi, n=len(d)))

    P = R[R.tag == "x3_priority"]
    for dm in (1.0, 1.5):
        for pol in ("B1", "B2", "B3"):
            compare("X3 priority minus FCFS", dm, P[(P.demand == dm) & (P.policy == pol)], main_runs[(main_runs.demand == dm) & (main_runs.policy == pol)], pol)
        for a in ("B1", "B2"): compare("X3 policy contrast under priority", dm, P[(P.demand == dm) & (P.policy == "B3")], P[(P.demand == dm) & (P.policy == a)], f"B3 - {a}")
    base = main_runs[(main_runs.demand == 1.0) & (main_runs.policy == "B3") & (main_runs.rep < 10)]
    for v in (0.0, 3.0, 30.0, 100.0): compare("X4 ALS penalty minus base", 1.0, R[R.tag == f"x4_lam_als={v}"], base, f"lam_als={v}")
    S = pd.DataFrame(out); S.to_csv(os.path.join(RES, "statistics.csv"), index=False)
    print(S[S.outcome.isin(["tdc_crit_median", "tdc_crit_p90", "als_unmet", "crit_within_60"])].round(3).to_string(index=False))
    print(f"finished in {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__": main()
