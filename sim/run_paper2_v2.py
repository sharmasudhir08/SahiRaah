r"""Paper 2 revision run (D-114): one command for the night. Old inputs and results are not touched.
    .\.venv\Scripts\python.exe sim\run_paper2_v2.py            full run
    .\.venv\Scripts\python.exe sim\run_paper2_v2.py --smoke DIR    short pipeline test in DIR (not results)
Stages: inputs -> check (old code path reproduces the published replication 0) -> main suite -> extra experiments.
Finished jobs are cached; after an interruption run the same command again.
"""
import os, sys, json, time, hashlib, argparse, itertools, subprocess
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); SIM = os.path.join(ROOT, "sim")
sys.path.insert(0, SIM); sys.path.insert(0, os.path.join(ROOT, "validation"))
import numpy as np, pandas as pd

FIX = dict(recheck=True, als_exact=True)          # corrections applied to every new run
POL3, POL4 = ("B1", "B2", "B3"), ("B1", "B2", "B2V", "B3")
STRICT = 1.0e4                                    # ALS penalty large enough to give strict ALS priority


# ------------------------------------------------------------------ stages run in child processes
def stage_check():
    """Old inputs, old settings: the changed simulator must reproduce the published replication 0."""
    import des_run as dr, config as C
    D = dr.load_inputs(); sc = dict(dr.BASE, tag="main"); S = dr.calls(D, sc, 0)
    ref = pd.read_csv(os.path.join(ROOT, "results", "paper2_sim", "runs.csv")); ref = ref[(ref.tag == "main") & (ref.demand == 1.0) & (ref.rep == 0)]
    for pol in POL3:
        R, busy, is_als, _ = dr.simulate(D, sc, pol, S); row = dr.summarise(R, busy, is_als, D, sc, pol, 0)
        for o in ("tdc_crit_median", "tdc_crit_p90", "first_capable_crit", "response_mean", "als_unmet"):
            want = float(ref[ref.policy == pol][o].iloc[0]); assert abs(row[o] - want) < 1e-9, (pol, o, row[o], want)
    print("check passed: unchanged settings reproduce the published replication 0", flush=True)


def stage_main():
    import des_run as dr
    dr.BASE.update(FIX); dr.main()


def extra_jobs(reps, sens_reps):
    import des_run as dr
    base = dict(dr.BASE, **FIX); J = []

    def add(tag, n, policies, demand=1.0, explain=False, **kw):
        for r in range(n): J.append((dict(base, demand=demand, policies=policies, tag=tag, explain=explain, **kw), r))
    for dm in (0.5, 1.0, 1.5):
        add("static_main", reps, POL4, demand=dm)                       # main comparison with B2V, no turnover
        add("turnover_main", reps, POL4, demand=dm, bg_turnover=True)   # 2.2
    for u, o, bg in itertools.product((-1, 120, 30, 0), (0.6, 0.8, 0.95), (False, True)):
        add(f"grid_refresh={u}_occ={o}_bg={int(bg)}", sens_reps, POL4, update_min=u, occupancy=o, bg_turnover=bg)
    for bg in (False, True):                                            # 2.3 ablation (B3 only, same call streams)
        for name, kw in (("base", {}), ("no_return", {"lam_ret": 0.0}), ("strict_als", {"lam_als": STRICT}),
                         ("no_return_strict_als", {"lam_ret": 0.0, "lam_als": STRICT}), ("no_return_strict_als_no_load", {"lam_ret": 0.0, "lam_als": STRICT, "lam_load": 0.0})):
            add(f"abl_{name}_bg={int(bg)}", reps, ("B3",), explain=True, bg_turnover=bg, **kw)
    for v in ("icu", "public"): add(f"b1_{v}", reps, ("B1",), b1_hosp=v)          # 2.4
    for m in (10.0, 60.0): add(f"stab_{int(m)}", reps, POL3, stab_med=m)
    for v in ("category", "matched"): add(f"als_{v}", reps, ("B2", "B3"), als_rule=v)   # 2.5
    for s in (0.1, 0.3, 0.5, 0.7): add(f"icu_share_{s}", reps, ("B3",), icu_share=s)
    for dm in (1.0, 1.5): add("priority", reps, POL3, demand=dm, priority=True)
    for v in (0.0, 3.0, 30.0, 100.0): add(f"lam_als_{v}", sens_reps, ("B3",), lam_als=v)
    return J


def metrics(R, D):
    """Measures the earlier runs did not save: failures counted, tail delays and failures by density tertile, ALS by acuity."""
    E = R[R.ift == 0]; cr = E[E.true_crit == 1]; ok60 = (cr.tdc <= 60) & (cr.no_capable_reached == 0); t = D["tertile"][cr.cell.values]
    m = {"crit_within_60_all": float(ok60.mean()), "als_flag_rate": float(E.pred_als.mean()), "als_sent_crit": float(cr.als_sent.mean()),
         "als_sent_noncrit": float(E[E.true_crit == 0].als_sent.mean()), "retransfer_rate": float((E.retransfer > 0).mean())}
    for k in range(3):
        g = cr[t == k]; r = g[g.no_capable_reached == 0]
        m.update({f"tdc_crit_p90_t{k}": float(np.percentile(r.tdc, 90)) if len(r) else np.nan, f"within60_all_t{k}": float(ok60[t == k].mean()),
                  f"never_t{k}": float(g.no_capable_reached.mean())})
    for c, n in (("x_cf_no_ret_changes_ambulance", "return_term_changes_ambulance"), ("x_cf_no_ret_changes_hospital", "return_term_changes_hospital")):
        if c in R: m[n] = float(R[c].dropna().astype(bool).mean())
    return m


def init(D):
    import no_throttle; no_throttle.disable(); task.D = D


def task(j):
    import des_run as dr, config as C
    sc, rep = j; D = task.D; S = dr.calls(D, sc, rep); rows = []
    for pol in sc["policies"]:
        R, busy, is_als, occ = dr.simulate(D, sc, pol, S, explain=bool(sc.get("explain")) and pol == "B3", track_icu=True)
        row = dr.summarise(R, busy, is_als, D, sc, pol, rep); row.update(metrics(R, D))
        o = occ[occ.day >= C.WARMUP_DAYS].icu_occupancy if len(occ) else pd.Series([np.nan]); row["icu_occ_mean"] = float(o.mean())
        row.pop("policies", None); rows.append(row)
    return j, rows


def jid(j): return hashlib.md5(json.dumps([j[0], j[1]], sort_keys=True, default=str).encode()).hexdigest()[:16]


def ci(x):
    x = np.asarray(x, float); x = x[~np.isnan(x)]
    if len(x) < 2: return np.nan, np.nan
    r = np.random.default_rng(0); m = r.choice(x, (2000, len(x))).mean(1); return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def stage_extra():
    import des_run as dr, config as C, runlog, no_throttle
    from multiprocessing import Pool
    RES = C.RES; cd = os.path.join(RES, "job_cache"); os.makedirs(cd, exist_ok=True); runlog.start(os.path.join(RES, "run.log")); no_throttle.disable()
    D = dr.load_inputs(); J = extra_jobs(C.REPS, min(10, C.REPS)); rows, todo = [], []
    for j in J:
        f = os.path.join(cd, jid(j) + ".json")
        if os.path.exists(f): rows += json.load(open(f))
        else: todo.append(j)
    print(f"{len(J)} jobs; {len(J) - len(todo)} already saved; {len(todo)} to run", flush=True); t0 = time.time()
    if todo:
        with Pool(max(1, min(len(todo), (os.cpu_count() or 4) - 2)), initializer=init, initargs=(D,)) as pool:
            for k, (jb, res) in enumerate(pool.imap_unordered(task, todo), 1):
                json.dump(res, open(os.path.join(cd, jid(jb) + ".json"), "w"), default=str); rows += res; el = time.time() - t0
                if k % 25 == 0 or k == len(todo): print(f"[progress] {k}/{len(todo)}; elapsed {el / 60:.0f} min; remaining about {el / k * (len(todo) - k) / 60:.0f} min", flush=True)
    R = pd.DataFrame(rows).drop(columns=["explain"], errors="ignore"); R.to_csv(os.path.join(RES, "runs_extra.csv"), index=False)
    out = ["tdc_crit_median", "tdc_crit_p90", "first_capable_crit", "crit_within_60", "crit_within_60_all", "no_capable_rate_crit", "response_mean", "als_unmet"]
    R.groupby(["tag", "demand", "policy"])[[c for c in R.columns if c in out or c.startswith(("als_", "within60_", "never_", "tdc_crit_p90_t", "return_term", "retransfer", "util_", "icu_occ"))]].mean(numeric_only=True).reset_index().to_csv(os.path.join(RES, "extra_means.csv"), index=False)
    st = []

    def compare(a, b, label, dm):
        x, y = a.set_index("rep"), b.set_index("rep")
        for o in out:
            d = (x[o] - y[o]).dropna().values
            if len(d): lo, hi = ci(d); st.append(dict(comparison=label, demand=dm, outcome=o, mean_new=float(x[o].mean()), mean_ref=float(y[o].mean()), mean_diff=float(d.mean()), ci_lo=lo, ci_hi=hi, n=len(d)))
    pick = lambda tag, dm, pol: R[(R.tag == tag) & (R.demand == dm) & (R.policy == pol)]
    for (tag, dm), g in R.groupby(["tag", "demand"]):
        for ref in ("B1", "B2", "B2V"):
            a, b = g[g.policy == "B3"], g[g.policy == ref]
            if len(a) and len(b): compare(a, b, f"{tag}: B3 - {ref}", dm)
    for bg in (0, 1):
        ref = pick(f"abl_base_bg={bg}", 1.0, "B3")
        for name in ("no_return", "strict_als", "no_return_strict_als", "no_return_strict_als_no_load"): compare(pick(f"abl_{name}_bg={bg}", 1.0, "B3"), ref, f"ablation {name} - full B3 (turnover {bg})", 1.0)
    for v in ("icu", "public"): compare(pick("static_main", 1.0, "B3"), pick(f"b1_{v}", 1.0, "B1"), f"B3 - B1 nearest {v} hospital", 1.0)
    for pol in ("B2", "B3"):
        compare(pick("als_matched", 1.0, pol), pick("als_category", 1.0, pol), f"{pol}: model at category rate - category rule", 1.0)
    for s in (0.1, 0.3, 0.5, 0.7): compare(pick(f"icu_share_{s}", 1.0, "B3"), pick("static_main", 1.0, "B3"), f"ICU share {s} - base", 1.0)
    for dm in (1.0, 1.5):
        for pol in POL3: compare(pick("priority", dm, pol), pick("static_main", dm, pol), f"priority - first come ({pol})", dm)
    for v in (0.0, 3.0, 30.0, 100.0): compare(pick(f"lam_als_{v}", 1.0, "B3"), pick("static_main", 1.0, "B3"), f"ALS penalty {v} - base", 1.0)
    pd.DataFrame(st).to_csv(os.path.join(RES, "extra_statistics.csv"), index=False)
    print(f"extra experiments finished in {(time.time() - t0) / 60:.0f} min; files in {RES}", flush=True)


def keep_awake():
    if sys.platform == "win32":
        import ctypes; ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)   # no sleep while this process runs


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--stage", choices=["check", "main", "extra"]); ap.add_argument("--smoke"); a = ap.parse_args()
    if a.stage: return {"check": stage_check, "main": stage_main, "extra": stage_extra}[a.stage]()
    keep_awake(); env = dict(os.environ)
    for v in ("SIM_SMOKE_DIR", "SIM_BUILD_DIR", "SIM_RES_DIR", "SIM_REPS", "SIM_DAYS", "SIM_WARMUP_DAYS"): env.pop(v, None)
    res = os.path.join(ROOT, "results", "paper2_v2"); build = os.path.join(ROOT, "sim", "build_v2"); extra = []
    if a.smoke:
        res, build = os.path.join(a.smoke, "results"), os.path.join(a.smoke, "build_v2"); extra = ["--approx", build]
        env.update(SIM_DAYS="2", SIM_WARMUP_DAYS="1", SIM_REPS="1")
    me = os.path.abspath(__file__); t0 = time.time()
    steps = [("inputs", [os.path.join(SIM, "paper2_v2_inputs.py")] + extra, {}),
             ("check", [me, "--stage", "check"], {}),
             ("main suite", [me, "--stage", "main"], {"SIM_BUILD_DIR": build, "SIM_RES_DIR": os.path.join(res, "main")}),
             ("extra experiments", [me, "--stage", "extra"], {"SIM_BUILD_DIR": build, "SIM_RES_DIR": os.path.join(res, "extra")})]
    for name, cmd, more in steps:
        if name == "check" and a.smoke: continue   # the check needs the full 44-day replication
        print(f"\n===== {name} ({time.strftime('%H:%M')}) =====", flush=True)
        subprocess.run([sys.executable, "-X", "utf8"] + cmd, cwd=ROOT, env=dict(env, **more), check=True)
    print(f"\nALL DONE in {(time.time() - t0) / 3600:.1f} hours. Results: {res}")


if __name__ == "__main__":
    main()
