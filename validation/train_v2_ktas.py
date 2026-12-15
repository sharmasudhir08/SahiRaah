"""
v2 REAL-DATA TRIAGE MODEL: development on KTAS (nested CV) + preliminary external validation on the MIMIC-IV-ED demo.
Training was approved by the PI on 2026-11-27. Decisions D-17..D-24 are in validation/DECISIONS.md.
Run from the project folder:   .venv\\Scripts\\python validation\\train_v2_ktas.py
Writes:  models/registry/v2_ktas_<timestamp>/  (all fold models, imputers, checkpoints, final models, manifest)
         validation/results/v2/                (metrics, tables, figures, out-of-fold predictions)
v1 (models/registry/v1_*) and the deployed triage_models.joblib are NOT touched.
"""
import json, os, sys, time, platform, hashlib, warnings, itertools
import numpy as np, pandas as pd, joblib, xgboost as xgb
from sklearn.model_selection import StratifiedKFold
from sklearn.experimental import enable_iterative_imputer  # noqa: F401
from sklearn.impute import IterativeImputer
from sklearn.metrics import log_loss, roc_curve

sys.path.insert(0, os.path.abspath(".")); sys.path.insert(0, os.path.abspath("validation"))
import ml_backend as mb
import ktas_external_validation as kv
warnings.filterwarnings("ignore")

SEED = 20261127; OUTER_K, REPEATS, INNER_K, N_CFG, B = 5, 5, 3, 20, 2000
STAMP = time.strftime("%Y%m%d-%H%M%S"); REG = f"models/registry/v2_ktas_{STAMP}"; RES = "validation/results/v2"
if os.environ.get("SMOKE_DIR"):   # smoke test: tiny settings, all output outside the project (results are NOT scientific)
    OUTER_K, REPEATS, INNER_K, N_CFG, B = 2, 1, 2, 2, 50; REG = os.path.join(os.environ["SMOKE_DIR"], "registry"); RES = os.path.join(os.environ["SMOKE_DIR"], "results")
SEV_W = mb.SEV_W
SETS = {"v2_full": ["Age", "cs", "HR", "SBP", "Saturation", "BT", "RR"],          # same order as mb.FEATURES
        "v2_vitals": ["HR", "SBP", "Saturation", "BT", "RR"]}
GRID = list(itertools.product([2, 3, 4], [100, 200, 400], [.03, .05, .1], [1, 3, 5]))
CFGS = [dict(zip(["max_depth", "n_estimators", "learning_rate", "min_child_weight"], GRID[i]))
        for i in np.random.default_rng(SEED).choice(len(GRID), N_CFG, replace=False)]
FIXED = dict(subsample=.8, colsample_bytree=.9, reg_lambda=2.0, tree_method="hist", n_jobs=8, eval_metric="mlogloss")

def make(cfg, seed, callbacks=None):
    return xgb.XGBClassifier(**cfg, **FIXED, random_state=seed, callbacks=callbacks)

def imputer(seed): return IterativeImputer(max_iter=15, random_state=seed)

def fit_pipe(X, y, cfg, seed, callbacks=None):
    imp = imputer(seed).fit(X); m = make(cfg, seed, callbacks).fit(imp.transform(X), y, sample_weight=SEV_W[y]); return imp, m

def inner_select(X, y, seed):
    sk = StratifiedKFold(INNER_K, shuffle=True, random_state=seed); best = (1e9, None)
    for cfg in CFGS:
        ll = []
        for tr, va in sk.split(X, y):
            imp, m = fit_pipe(X[tr], y[tr], cfg, seed); ll.append(log_loss(y[va], m.predict_proba(imp.transform(X[va])), labels=range(4)))
        if np.mean(ll) < best[0]: best = (float(np.mean(ll)), cfg)
    return best[1], best[0]

def baseline_frame(Ximp, cols):
    """NEWS2/MEWS need a frame with the KTAS column names; columns absent from this feature set get neutral defaults."""
    e = pd.DataFrame(Ximp, columns=cols)
    if "cs" not in e: e["cs"] = 0
    return e

def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()

def main():
    t0 = time.time(); os.makedirs(REG, exist_ok=True); os.makedirs(RES, exist_ok=True)
    d = kv.load(); y = d.y4.values; yhi = d.y_hi.values; n = len(d); out = {"n_development": n, "configs_searched": CFGS}
    for name, cols in SETS.items():
        X = d[cols].astype(float).values; folds_dir = f"{REG}/{name}/outer_folds"; os.makedirs(folds_dir, exist_ok=True)
        oof = np.full((REPEATS, n, 4), np.nan); oof_news, oof_mews = np.full((REPEATS, n), np.nan), np.full((REPEATS, n), np.nan); chosen = []
        for r in range(REPEATS):
            sk = StratifiedKFold(OUTER_K, shuffle=True, random_state=SEED + r)
            for f, (tr, te) in enumerate(sk.split(X, y)):
                cfg, ll = inner_select(X[tr], y[tr], SEED + 100 * r + f)
                imp, m = fit_pipe(X[tr], y[tr], cfg, SEED + 100 * r + f)
                Xte = imp.transform(X[te]); oof[r, te] = m.predict_proba(Xte)
                e = baseline_frame(Xte, cols); oof_news[r, te] = kv.news2(e); oof_mews[r, te] = kv.mews(e)
                tag = f"r{r}_f{f}"; m.get_booster().save_model(f"{folds_dir}/{tag}.ubj"); joblib.dump(dict(imputer=imp, model=m, cfg=cfg, test_idx=te, features=cols), f"{folds_dir}/{tag}.joblib")
                chosen.append(dict(repeat=r, fold=f, inner_logloss=ll, **cfg)); print(f"[{name}] repeat {r} fold {f}: {cfg} inner logloss {ll:.4f}  ({time.time() - t0:.0f}s)", flush=True)
        # metrics per repeat (out-of-fold) -> mean, SD; pooled bootstrap CI over repeats
        per, boots = [], []; rng = np.random.default_rng(SEED)
        for r in range(REPEATS):
            sc = dict(pred=oof[r].argmax(1), phi=oof[r][:, 2] + oof[r][:, 3], news2=oof_news[r], mews=oof_mews[r])
            per.append(kv.point(y, yhi, sc)); boots.append(kv.boot_stats(y, yhi, sc, [rng.integers(0, n, n) for _ in range(B // REPEATS)]))
        P = pd.DataFrame(per); dl = [kv.delong(yhi, oof[r][:, 2] + oof[r][:, 3], oof_news[r]) for r in range(REPEATS)]
        dlm = [kv.delong(yhi, oof[r][:, 2] + oof[r][:, 3], oof_mews[r]) for r in range(REPEATS)]
        z = lambda t: float(2 * __import__("scipy").stats.norm.sf(abs((t[0] - t[1]) / np.sqrt(t[2]))))
        out[name] = {"features": cols, "nested_cv": {"outer": f"{OUTER_K}-fold x {REPEATS} repeats", "inner": f"{INNER_K}-fold random search, {N_CFG} configs"},
                     "mean_over_repeats": P.mean().to_dict(), "sd_over_repeats": P.std().to_dict(), "ci95_pooled_bootstrap": kv.ci(pd.concat(boots)),
                     "delong_vs_news2_per_repeat": [dict(auc_model=a, auc_news2=b, diff=a - b, p=z((a, b, v))) for a, b, v in dl],
                     "delong_vs_mews_per_repeat": [dict(auc_model=a, auc_mews=b, diff=a - b, p=z((a, b, v))) for a, b, v in dlm],
                     "confusion_matrix_repeat0": kv.confusion_matrix(y, oof[0].argmax(1), labels=range(4)).tolist(), "chosen_configs": chosen}
        pd.DataFrame({"row": np.arange(n), "y4": y, "y_hi": yhi, **{f"p{c}_r{r}": oof[r][:, c] for r in range(REPEATS) for c in range(4)}}).to_csv(f"{RES}/{name}_oof_predictions.csv", index=False)
        # FINAL model on all KTAS: hyperparameters re-selected by 5-fold CV on the full data; boosting checkpoints every 50 rounds
        sk = StratifiedKFold(5, shuffle=True, random_state=SEED); best = (1e9, None)
        for cfg in CFGS:
            ll = np.mean([log_loss(y[va], (lambda im, mm: mm.predict_proba(im.transform(X[va])))(*fit_pipe(X[tr], y[tr], cfg, SEED)), labels=range(4)) for tr, va in sk.split(X, y)])
            if ll < best[0]: best = (float(ll), cfg)
        ck = f"{REG}/{name}/final_checkpoints"; os.makedirs(ck, exist_ok=True)
        imp, m = fit_pipe(X, y, best[1], SEED, callbacks=[xgb.callback.TrainingCheckPoint(directory=ck, name="final", iterations=50)])
        fd = f"{REG}/{name}/final"; os.makedirs(fd, exist_ok=True)
        m.get_booster().save_model(f"{fd}/severity.ubj"); m.get_booster().save_model(f"{fd}/severity.json")
        joblib.dump(dict(imputer=imp, model=m, features=cols, classes=mb.LV, cfg=best[1], cv_logloss=best[0], target="severity (KTAS_expert mapped)"), f"{fd}/v2_pipeline.joblib")
        out[name]["final_model"] = {"cfg": best[1], "cv_logloss_full_data": best[0]}

        # EXTERNAL (preliminary): MIMIC-IV-ED demo, v2_vitals only
        if name == "v2_vitals":
            t = pd.read_csv("data/MIMIC-IV-ED/triage.csv").dropna(subset=["acuity"]).reset_index(drop=True)
            t["BT"] = np.where(t.temperature > 50, (t.temperature - 32) * 5 / 9, t.temperature)
            t = t.rename(columns={"heartrate": "HR", "sbp": "SBP", "o2sat": "Saturation", "resprate": "RR"})
            ym = t.acuity.astype(int).map({1: 3, 2: 2, 3: 1, 4: 0, 5: 0}).values; yh = (t.acuity <= 2).astype(int).values
            Xm = imp.transform(t[cols].astype(float).values); Pm = m.predict_proba(Xm); e = baseline_frame(Xm, cols)
            sc = dict(pred=Pm.argmax(1), phi=Pm[:, 2] + Pm[:, 3], news2=kv.news2(e), mews=kv.mews(e)); rr = np.random.default_rng(SEED + 7)
            bs = kv.boot_stats(ym, yh, sc, [rr.integers(0, len(t), len(t)) for _ in range(B)])
            a1, a2, v = kv.delong(yh, sc["phi"], sc["news2"])
            out["external_mimic_demo"] = {"model": "v2_vitals", "n": len(t), "missing_any_vital": int(t[cols].isna().any(axis=1).sum()),
                                          "class_counts": {mb.LV[k]: int((ym == k).sum()) for k in range(4)}, "high_acuity_prevalence": float(yh.mean()),
                                          "point": kv.point(ym, yh, sc), "ci95": kv.ci(bs), "delong_vs_news2_vitals_only": dict(auc_model=a1, auc_news2=a2, p=z((a1, a2, v))),
                                          "note": "PRELIMINARY: public demo subset; only 2 low-acuity stays, so the 4-class metrics are not interpretable; NEWS2 scored with consciousness = alert (not recorded)."}
            import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
            plt.figure(figsize=(5.4, 4.6))
            for lab, s, col in [("v2-vitals (trained on KTAS)", sc["phi"], "#0b6b62"), ("NEWS2 (vitals only)", sc["news2"], "#b85a00")]:
                fp, tp, _ = roc_curve(yh, s); plt.plot(fp, tp, color=col, label=f"{lab} (AUC {kv.auc_fast(yh, s):.3f})")
            plt.plot([0, 1], [0, 1], "k--", lw=.8); plt.xlabel("1 - specificity"); plt.ylabel("Sensitivity"); plt.legend(loc="lower right", fontsize=8)
            plt.title(f"External (preliminary): MIMIC-IV-ED demo, n={len(t)}\nhigh acuity = ESI 1-2", fontsize=10); plt.tight_layout(); plt.savefig(f"{RES}/fig_external_mimic_roc.png", dpi=200); plt.close()

    # summary table
    rows = []
    for name in SETS:
        mu, c = out[name]["mean_over_repeats"], out[name]["ci95_pooled_bootstrap"]
        rows.append({"model": f"{name} (nested CV on KTAS)", **{k: f"{mu[k]:.3f} ({c[k][0]:.3f}-{c[k][1]:.3f})" for k in ["accuracy", "macro_f1", "weighted_kappa", "under_triage", "over_triage", "serious_missed_as_mild", "critical_called_lower", "auc_model", "auc_news2", "auc_mews", "brier"] if k in mu and k in c}})
    if "external_mimic_demo" in out:
        p, c = out["external_mimic_demo"]["point"], out["external_mimic_demo"]["ci95"]
        rows.append({"model": "v2_vitals external MIMIC demo (preliminary)", **{k: f"{p[k]:.3f} ({c[k][0]:.3f}-{c[k][1]:.3f})" for k in ["auc_model", "auc_news2", "brier"]}})
    pd.DataFrame(rows).to_csv(f"{RES}/table_v2.csv", index=False)
    json.dump(out, open(f"{RES}/results_v2.json", "w"), indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else float(o))
    import sklearn, scipy
    meta = {"script": "validation/train_v2_ktas.py", "approved": "PI, 2026-11-27", "registry": REG, "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0)),
            "finished": time.strftime("%Y-%m-%d %H:%M:%S"), "runtime_s": round(time.time() - t0, 1), "seed": SEED, "device": "CPU (xgboost hist, n_jobs=8)",
            "python": sys.version, "platform": platform.platform(), "cpu_count": os.cpu_count(),
            "versions": {"xgboost": xgb.__version__, "sklearn": sklearn.__version__, "numpy": np.__version__, "pandas": pd.__version__, "scipy": scipy.__version__},
            "data_sha256": {"ktas": sha(kv.SRC), "mimic_demo_triage": sha("data/MIMIC-IV-ED/triage.csv")}}
    json.dump(meta, open(f"{RES}/run_metadata.json", "w"), indent=1)
    files = {os.path.relpath(os.path.join(dp, f), REG).replace("\\", "/"): sha(os.path.join(dp, f)) for dp, _, fs in os.walk(REG) for f in fs}
    json.dump({"version": "v2", "description": "Real-data triage models trained on KTAS (see validation/DECISIONS.md D-17..D-24). Not deployed.", **meta, "sha256": files}, open(f"{REG}/MANIFEST.json", "w"), indent=1)
    print("\n" + pd.DataFrame(rows).to_string(index=False)); print(f"\nregistry -> {REG}  ({len(files)} files)\nresults  -> {RES}\ntotal {time.time() - t0:.0f}s")

if __name__ == "__main__":
    main()
