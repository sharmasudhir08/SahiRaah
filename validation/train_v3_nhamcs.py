"""
v3 TRIAGE MODELS trained on REAL US emergency-department data (NHAMCS 2011-2018), with a temporal test (NHAMCS 2019-2022)
and an external test (KTAS, Korea). Approved by the PI on 2026-11-27. Decisions D-25..D-33 are in validation/DECISIONS.md.

  v3_vitals    : age + HR, SBP, RR, SpO2, temperature
  v3_complaint : the same + complaint group (validation/complaint_groups.py, one-hot)
Primary target  : 4-level severity from NHAMCS triage level (1 critical, 2 high, 3 medium, 4-5 low)
Secondary target: CRITICAL OUTCOME = ICU (ADMIT==1) or death in ED (NHAMCS only), scored with P(high)+P(critical)
                  and compared with the nurses' own triage level, NEWS2 and MEWS.

FULL RUN (PowerShell, from the project folder):
    .\\.venv\\Scripts\\python.exe validation\\train_v3_nhamcs.py
SMOKE TEST (tiny settings, output to a scratch folder, results NOT scientific):
    $env:SMOKE_DIR="C:\\temp\\v3_smoke"; .\\.venv\\Scripts\\python.exe validation\\train_v3_nhamcs.py; Remove-Item Env:SMOKE_DIR
Outputs: models/registry/v3_nhamcs_<timestamp>/ (all checkpoints and weights) and validation/results/v3/ (metrics, figures).
"""
import json, os, sys, time, glob, re, platform, hashlib, warnings, itertools
import numpy as np, pandas as pd, joblib, xgboost as xgb
from sklearn.model_selection import StratifiedKFold
from sklearn.experimental import enable_iterative_imputer  # noqa: F401
from sklearn.impute import IterativeImputer
from sklearn.metrics import log_loss, roc_curve

sys.path.insert(0, os.path.abspath(".")); sys.path.insert(0, os.path.abspath("validation"))
import ml_backend as mb
import ktas_external_validation as kv
import complaint_groups as cg
warnings.filterwarnings("ignore")

SEED = 20261127; N_CFG, INNER_K, TUNE_N, B, B_SUB = 20, 3, 60000, 2000, 500
DEV_YEARS, TEST_YEARS = range(2011, 2019), range(2019, 2023)
STAMP = time.strftime("%Y%m%d-%H%M%S"); REG = f"models/registry/v3_nhamcs_{STAMP}"; RES = "validation/results/v3"
SMOKE = bool(os.environ.get("SMOKE_DIR"))
if SMOKE:
    N_CFG, INNER_K, TUNE_N, B, B_SUB = 2, 2, 3000, 50, 20
    REG = os.path.join(os.environ["SMOKE_DIR"], "registry"); RES = os.path.join(os.environ["SMOKE_DIR"], "results")
VITALS = ["age", "hr", "sbp", "rr", "spo2", "temp_c"]
LIMITS = {"age": (0, 120), "hr": (20, 250), "sbp": (40, 300), "rr": (4, 80), "spo2": (50, 100), "temp_c": (30, 44)}   # outside -> missing
GRID = list(itertools.product([3, 4, 6], [200, 400, 800], [.03, .05, .1], [1, 5, 20]))
CFGS = [dict(zip(["max_depth", "n_estimators", "learning_rate", "min_child_weight"], GRID[i]))
        for i in np.random.default_rng(SEED).choice(len(GRID), N_CFG, replace=False)]
if SMOKE: CFGS = [dict(max_depth=3, n_estimators=60, learning_rate=.1, min_child_weight=5), dict(max_depth=2, n_estimators=40, learning_rate=.1, min_child_weight=1)]
def pick_device():
    """2026-11-27 (PI request): train on the NVIDIA GPU (RTX 3050, 4 GB) when available. Override with $env:SANJEEVANI_DEVICE = "cpu" | "cuda"."""
    want = os.environ.get("SANJEEVANI_DEVICE", "auto").lower()
    if want == "cpu": return "cpu"
    try:
        xgb.XGBClassifier(n_estimators=2, tree_method="hist", device="cuda").fit(np.random.rand(64, 3), np.arange(64) % 2); return "cuda"
    except Exception as e:
        if want == "cuda": raise RuntimeError(f"GPU requested but not usable: {e}")
        print(f"(GPU not usable -> CPU: {str(e)[:120]})"); return "cpu"
DEVICE = pick_device()
FIXED = dict(subsample=.8, colsample_bytree=.9, reg_lambda=2.0, tree_method="hist", device=DEVICE, n_jobs=max(1, (os.cpu_count() or 4) - 2), eval_metric="mlogloss")
SEV_W = mb.SEV_W
TRI2SEV = {1: 3, 2: 2, 3: 1, 4: 0, 5: 0}

# ------------------------------------------------------------------ data
def clean(d):
    for c, (lo, hi) in LIMITS.items(): d[c] = d[c].where(d[c].between(lo, hi))
    return d

def rfv_labels():
    lab = {}
    for f in glob.glob("data/NHAMCS-ED/extracted/*.dta"):
        r = pd.io.stata.StataReader(f); vl = r.value_labels(); fmt = dict(zip(r._varlist, r._lbllist))
        if fmt.get("RFV1") in vl: [lab.setdefault(int(k), t) for k, t in vl[fmt["RFV1"]].items() if int(k) > 0]
    return lab

def load_nhamcs():
    lab = rfv_labels(); out = []
    for f in glob.glob("data/NHAMCS-ED/extracted/*.dta"):
        yr = int(re.search(r"20\d\d", f).group())
        d = pd.read_stata(f, columns=["AGE", "IMMEDR", "TEMPF", "PULSE", "RESPR", "BPSYS", "POPCT", "RFV1", "ADMIT", "DIEDED", "PATWT"], convert_categoricals=False)
        d = d[d.IMMEDR.between(1, 5)].copy(); d["year"] = yr
        neg = lambda s: s.where(s >= 0)
        e = pd.DataFrame({"year": yr, "age": neg(d.AGE).astype(float), "hr": neg(d.PULSE).where(d.PULSE != 998).astype(float),
                          "sbp": neg(d.BPSYS).astype(float), "rr": neg(d.RESPR).astype(float), "spo2": neg(d.POPCT).astype(float),
                          "temp_c": (neg(d.TEMPF).astype(float) / 10 - 32) * 5 / 9,
                          "triage": d.IMMEDR.astype(int), "crit": ((d.ADMIT == 1) | (d.DIEDED == 1)).astype(int), "patwt": d.PATWT.astype(float),
                          "group": d.RFV1.map(lambda c: cg.group_of(lab.get(int(c), "")) if c > 0 else "other")})
        out.append(e)
    D = clean(pd.concat(out, ignore_index=True)); D["y4"] = D.triage.map(TRI2SEV); D["y_hi"] = (D.triage <= 2).astype(int)
    return D

def load_ktas():
    d = kv.load()
    e = pd.DataFrame({"age": d.Age.astype(float), "hr": d.HR, "sbp": d.SBP, "rr": d.RR, "spo2": d.Saturation, "temp_c": d.BT, "cs": d.cs,
                      "y4": d.y4, "y_hi": d.y_hi, "y_rn4": d.y_rn4, "group": d.Chief_complain.astype(str).map(cg.group_of)})
    return clean(e)

def design(df, use_complaint):
    X = df[VITALS].astype(float).values
    if use_complaint: X = np.hstack([X, np.column_stack([(df.group == g).astype(float).values for g in cg.GROUPS])])
    return X

def feat_names(use_complaint): return VITALS + ([f"cc_{g}" for g in cg.GROUPS] if use_complaint else [])

# ------------------------------------------------------------------ model
import v3_pipe
def Pipe(cfg, seed, callbacks=None):   # importable class (validation/v3_pipe.py) so saved pipelines reload anywhere
    return v3_pipe.Pipe(cfg, seed, FIXED, SEV_W, len(VITALS), callbacks)

def tune(X, y, name):
    rng = np.random.default_rng(SEED); idx = rng.choice(len(y), min(TUNE_N, len(y)), replace=False); Xs, ys = X[idx], y[idx]
    sk = StratifiedKFold(INNER_K, shuffle=True, random_state=SEED); rows, d = [], f"{REG}/{name}/tuning_folds"; os.makedirs(d, exist_ok=True)
    for i, cfg in enumerate(CFGS):
        ll = []
        for f, (tr, va) in enumerate(sk.split(Xs, ys)):
            p = Pipe(cfg, SEED).fit(Xs[tr], ys[tr]); ll.append(log_loss(ys[va], p.proba(Xs[va]), labels=range(4)))
            p.m.get_booster().save_model(f"{d}/cfg{i:02d}_fold{f}.ubj")
        rows.append(dict(cfg_id=i, **cfg, logloss_mean=float(np.mean(ll)), logloss_sd=float(np.std(ll))))
        print(f"  [{name}] tuning cfg {i + 1}/{len(CFGS)} {cfg} -> logloss {np.mean(ll):.4f}", flush=True)
    T = pd.DataFrame(rows).sort_values("logloss_mean"); T.to_csv(f"{d}/tuning_results.csv", index=False)
    return {k: (int(v) if k != "learning_rate" else float(v)) for k, v in T.iloc[0][["max_depth", "n_estimators", "learning_rate", "min_child_weight"]].items()}

# ------------------------------------------------------------------ evaluation
def frame_for_scores(Ximp, cs=None):
    e = pd.DataFrame(Ximp[:, :len(VITALS)], columns=VITALS).rename(columns={"hr": "HR", "sbp": "SBP", "rr": "RR", "spo2": "Saturation", "temp_c": "BT"})
    e["cs"] = 0 if cs is None else np.asarray(cs); return e

def evaluate(pipe, X, df, label, rng, cs=None, with_outcome=False):
    P = pipe.proba(X); e = frame_for_scores(pipe.imputed(X), cs)
    sc = dict(pred=P.argmax(1), phi=P[:, 2] + P[:, 3], news2=kv.news2(e), mews=kv.mews(e)); y4, yhi = df.y4.values, df.y_hi.values
    r = {"n": len(df), "class_counts": {mb.LV[k]: int((y4 == k).sum()) for k in range(4)}, "point": kv.point(y4, yhi, sc),
         "ci95": kv.ci(kv.boot_stats(y4, yhi, sc, [rng.integers(0, len(df), len(df)) for _ in range(B)])),
         "confusion_matrix": kv.confusion_matrix(y4, sc["pred"], labels=range(4)).tolist()}
    a1, a2, v = kv.delong(yhi, sc["phi"], sc["news2"]); r["delong_high_acuity_vs_news2"] = dict(auc_model=a1, auc_news2=a2, p=pz(a1, a2, v))
    if with_outcome:   # critical outcome (ICU or death): model vs nurse triage vs NEWS2/MEWS
        yc = df.crit.values; nurse = (6 - df.triage.values).astype(float); o = {"n_events": int(yc.sum()), "prevalence": float(yc.mean())}
        for nm, s in [("model", sc["phi"]), ("nurse_triage", nurse), ("news2", sc["news2"]), ("mews", sc["mews"])]:
            bs = [kv.auc_fast(yc[i], s[i]) for i in (rng.integers(0, len(yc), len(yc)) for _ in range(B_SUB))]
            o[f"auc_{nm}"] = [kv.auc_fast(yc, s), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]
        for nm, s in [("nurse_triage", nurse), ("news2", sc["news2"])]:
            a1, a2, v = kv.delong(yc, sc["phi"], s); o[f"delong_model_vs_{nm}"] = dict(diff=a1 - a2, p=pz(a1, a2, v))
        r["critical_outcome"] = o
    if cs is not None:   # KTAS: nurse comparator against the expert reference
        r["nurse_KTAS_RN"] = kv.metrics4(y4, df.y_rn4.values)
    print(f"  {label}: acc {r['point']['accuracy']:.3f}  macroF1 {r['point']['macro_f1']:.3f}  AUROC(high) model {r['point']['auc_model']:.3f} / NEWS2 {r['point']['auc_news2']:.3f}"
          + (f"  | critical outcome AUROC model {r['critical_outcome']['auc_model'][0]:.3f} vs nurse {r['critical_outcome']['auc_nurse_triage'][0]:.3f}" if with_outcome else ""), flush=True)
    return r, sc

def pz(a1, a2, v):
    from scipy import stats
    return float(2 * stats.norm.sf(abs((a1 - a2) / np.sqrt(v)))) if v > 0 else float("nan")

def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()

# ------------------------------------------------------------------ main
def main():
    t0 = time.time(); os.makedirs(REG, exist_ok=True); os.makedirs(RES, exist_ok=True)
    print(f"device: {DEVICE}", flush=True); print("loading NHAMCS ...", flush=True); D = load_nhamcs(); K = load_ktas()
    dev, test = D[D.year.isin(DEV_YEARS)].reset_index(drop=True), D[D.year.isin(TEST_YEARS)].reset_index(drop=True)
    if SMOKE:
        dev = dev.sample(6000, random_state=SEED).reset_index(drop=True); test = test.sample(3000, random_state=SEED).reset_index(drop=True)
    out = {"cohort": {"nhamcs_total_triaged": len(D), "development_2011_2018": len(dev), "temporal_test_2019_2022": len(test), "ktas_external": len(K),
                      "dev_class_counts": dev.y4.value_counts().sort_index().to_dict(), "test_class_counts": test.y4.value_counts().sort_index().to_dict(),
                      "dev_critical_outcome": int(dev.crit.sum()), "test_critical_outcome": int(test.crit.sum()),
                      "missing_rate_dev": dev[VITALS].isna().mean().round(4).to_dict(), "complaint_groups_dev": dev.group.value_counts().to_dict(),
                      "complaint_groups_ktas": K.group.value_counts().to_dict(), "smoke_test": SMOKE}, "configs_searched": CFGS}
    print(json.dumps(out["cohort"], default=str)[:600], flush=True)
    for name, use_cc in [("v3_vitals", False), ("v3_complaint", True)]:
        print(f"\n=== {name} ===", flush=True); Xd, yd = design(dev, use_cc), dev.y4.values
        best = tune(Xd, yd, name)
        ck = f"{REG}/{name}/final_checkpoints"; os.makedirs(ck, exist_ok=True)
        pipe = Pipe(best, SEED, callbacks=[xgb.callback.TrainingCheckPoint(directory=ck, name="final", iterations=50)]).fit(Xd, yd)
        fd = f"{REG}/{name}/final"; os.makedirs(fd, exist_ok=True)
        pipe.m.get_booster().save_model(f"{fd}/severity.ubj"); pipe.m.get_booster().save_model(f"{fd}/severity.json")
        pipe.cb = None; pipe.m.set_params(callbacks=None, device="cpu")   # saved pipeline predicts on any machine (CPU); weights are identical
        joblib.dump(dict(pipeline=pipe, features=feat_names(use_cc), classes=mb.LV, cfg=best, groups=cg.GROUPS, app2group=cg.APP2GROUP,
                         target="severity from NHAMCS IMMEDR (1 critical, 2 high, 3 medium, 4-5 low)"), f"{fd}/v3_pipeline.joblib")
        imp = pd.Series(pipe.m.feature_importances_, index=feat_names(use_cc)).sort_values(ascending=False)
        rng = np.random.default_rng(SEED + (1 if use_cc else 0)); res = {"final_cfg": best, "feature_importance_gain_top15": imp.head(15).round(4).to_dict()}
        res["temporal_test"], sct = evaluate(pipe, design(test, use_cc), test, "temporal test 2019-2022", rng, with_outcome=True)
        ad = test.age >= 18; res["temporal_test_adults"], _ = evaluate(pipe, design(test[ad].reset_index(drop=True), use_cc), test[ad].reset_index(drop=True), "  adults only", rng, with_outcome=True)
        cv = test.year.isin([2020, 2021]); tc = test[cv].reset_index(drop=True)
        res["temporal_test_covid_2020_2021"], _ = evaluate(pipe, design(tc, use_cc), tc, "  COVID years", rng, with_outcome=True)
        res["external_ktas"], sck = evaluate(pipe, design(K, use_cc), K, "external KTAS", rng, cs=K.cs.values)
        out[name] = res
        pd.DataFrame({"y4": test.y4, "crit": test.crit, "triage": test.triage, **{f"p{c}": pipe.proba(design(test, use_cc))[:, c] for c in range(4)}}).to_csv(f"{RES}/{name}_temporal_test_predictions.csv", index=False)
        # figures
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        for tag, yv, sco, ttl in [("temporal_high", test.y_hi.values, sct, "high acuity (triage 1-2), NHAMCS 2019-2022"),
                                  ("temporal_critical", test.crit.values, dict(sct, nurse=(6 - test.triage.values).astype(float)), "critical outcome (ICU/death), NHAMCS 2019-2022"),
                                  ("ktas_high", K.y_hi.values, sck, "high acuity (KTAS 1-2), external KTAS")]:
            plt.figure(figsize=(5.4, 4.6))
            for lab_, key, col in [(name, "phi", "#0b6b62"), ("Nurse triage", "nurse", "#555555"), ("NEWS2", "news2", "#b85a00"), ("MEWS", "mews", "#7c6200")]:
                if key in sco: fp, tp, _ = roc_curve(yv, sco[key]); plt.plot(fp, tp, color=col, label=f"{lab_} (AUC {kv.auc_fast(yv, sco[key]):.3f})")
            plt.plot([0, 1], [0, 1], "k--", lw=.8); plt.xlabel("1 - specificity"); plt.ylabel("Sensitivity"); plt.title(ttl, fontsize=9); plt.legend(loc="lower right", fontsize=8)
            plt.tight_layout(); plt.savefig(f"{RES}/fig_{name}_roc_{tag}.png", dpi=200); plt.close()
        g = pd.DataFrame({"p": sct["phi"], "y": test.y_hi.values}); g["q"] = pd.qcut(g.p, 10, duplicates="drop"); g = g.groupby("q", observed=True).mean()
        plt.figure(figsize=(4.8, 4.6)); plt.plot([0, 1], [0, 1], "k--", lw=.8); plt.plot(g.p, g.y, "o-", color="#0b6b62"); plt.xlabel("Predicted P(high or critical)"); plt.ylabel("Observed share triage 1-2")
        plt.title(f"Calibration, {name}, NHAMCS 2019-2022", fontsize=9); plt.tight_layout(); plt.savefig(f"{RES}/fig_{name}_calibration.png", dpi=200); plt.close()

    # summary table
    keys = ["accuracy", "macro_f1", "weighted_kappa", "under_triage", "serious_missed_as_mild", "auc_model", "auc_news2", "auc_mews", "brier"]
    rows = []
    for name in ["v3_vitals", "v3_complaint"]:
        for part in ["temporal_test", "temporal_test_adults", "temporal_test_covid_2020_2021", "external_ktas"]:
            p, c = out[name][part]["point"], out[name][part]["ci95"]; row = {"model": name, "cohort": part, **{k: f"{p[k]:.3f} ({c[k][0]:.3f}-{c[k][1]:.3f})" for k in keys if k in p and k in c}}
            if "critical_outcome" in out[name][part]:
                o = out[name][part]["critical_outcome"]; row.update({f"crit_{m}": f"{o['auc_' + m][0]:.3f} ({o['auc_' + m][1]:.3f}-{o['auc_' + m][2]:.3f})" for m in ["model", "nurse_triage", "news2"]})
            rows.append(row)
    pd.DataFrame(rows).to_csv(f"{RES}/table_v3.csv", index=False)
    json.dump(out, open(f"{RES}/results_v3.json", "w"), indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else (int(o) if isinstance(o, np.integer) else float(o)))
    import sklearn, scipy
    meta = {"script": "validation/train_v3_nhamcs.py", "approved": "PI, 2026-11-27", "registry": REG, "smoke_test": SMOKE,
            "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0)), "finished": time.strftime("%Y-%m-%d %H:%M:%S"), "runtime_s": round(time.time() - t0, 1),
            "seed": SEED, "device": (f"GPU ({__import__('subprocess').run(['nvidia-smi', '--query-gpu=name,memory.total,driver_version', '--format=csv,noheader'], capture_output=True, text=True).stdout.strip()}) xgboost hist device=cuda" if DEVICE == "cuda" else f"CPU xgboost hist n_jobs={FIXED['n_jobs']}"), "python": sys.version, "platform": platform.platform(), "cpu_count": os.cpu_count(),
            "versions": {"xgboost": xgb.__version__, "sklearn": sklearn.__version__, "numpy": np.__version__, "pandas": pd.__version__, "scipy": scipy.__version__},
            "data_sha256": {os.path.basename(f): sha(f) for f in sorted(glob.glob("data/NHAMCS-ED/extracted/*.dta"))} | {"ktas": sha(kv.SRC)},
            "complaint_rules_sha256": sha("validation/complaint_groups.py")}
    json.dump(meta, open(f"{RES}/run_metadata.json", "w"), indent=1)
    files = {os.path.relpath(os.path.join(dp, f), REG).replace("\\", "/"): sha(os.path.join(dp, f)) for dp, _, fs in os.walk(REG) for f in fs}
    json.dump({"version": "v3", "description": "Triage models trained on NHAMCS ED 2011-2018 (real US ED data). Not deployed.", **meta, "sha256": files}, open(f"{REG}/MANIFEST.json", "w"), indent=1)
    print("\n" + pd.DataFrame(rows).to_string(index=False)); print(f"\nregistry -> {REG} ({len(files)} files)\nresults  -> {RES}\ntotal {(time.time() - t0) / 60:.1f} min")

if __name__ == "__main__":
    main()
