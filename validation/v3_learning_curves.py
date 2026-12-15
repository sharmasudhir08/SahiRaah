# SUPERSEDED by D-66 (2026-11-27): learning curves are now computed inside v3_phase1_benchmark.py on the tuning partition only. Kept for the record; do not run.
"""
v3 LEARNING-CURVE DIAGNOSTIC for the 5 Phase-1 classifiers (PI instruction 2026-11-27:
"check learning curve of 5 classifiers and decide the training parameters").

DEVELOPMENT YEARS 2011-2018 ONLY (same loader as Phase 1: v3_phase1_benchmark.load_dev). TEST LOCK kept: 2019-2022 never read.
Purpose: choose training parameters (tuning subsample size, boosting rounds / learning-rate ranges, early stopping,
RF tree count, LR regularisation range) BEFORE the Phase-1 run. This is a diagnostic; it is NOT used to pick the winner.

  A. Training-size curves : 5 classifiers, fixed reference settings, 7 training sizes, 3-fold stratified CV, 1 seed
  B. Boosting-round curves: XGBoost / LightGBM / CatBoost, full fold-train, up to 3000 rounds, learning rates 0.02/0.05/0.1
  C. Random-forest trees  : validation AUROC / log-loss vs number of trees (25 -> 1000)
  D. Logistic regression  : validation curve over C (1e-4 -> 10) and spline knots (3 -> 7); convergence check

Models are saved permanently (PI rule, D-36) to models/registry/v3_learning_curves_<stamp>/ and set read-only.
RUN:  .\\.venv\\Scripts\\python.exe validation\\v3_learning_curves.py
"""
import os, sys, json, time, hashlib, platform, stat, subprocess, warnings
import numpy as np, pandas as pd, joblib
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.metrics import roc_auc_score, average_precision_score, log_loss
from sklearn.ensemble import RandomForestClassifier

sys.path.insert(0, os.path.abspath("validation"))
import v3_phase1_benchmark as p1            # identical cohort, features, imputation and model builders
import xgboost as xgb, lightgbm as lgb, catboost as cb
warnings.filterwarnings("ignore")

SEED = p1.SEED; K = 3
FRACS = [0.05, 0.10, 0.20, 0.40, 0.60, 0.80, 1.00]
LRS = [0.02, 0.05, 0.10]; MAX_ROUNDS = 3000
RF_TREES = [25, 50, 100, 200, 300, 400, 500, 750, 1000]
LR_C = [1e-4, 3e-4, 1e-3, 3e-3, 6e-3, 1e-2, 3e-2, 0.1, 0.3, 1, 3, 10]; LR_KNOTS = [3, 4, 5, 6, 7]
STAMP = time.strftime("%Y%m%d-%H%M%S")
REG = f"models/registry/v3_learning_curves_{STAMP}"; RES = "results/v3_learning_curves"

# Reference settings (mid-range of the Phase-1 search spaces, unweighted so log-loss is interpretable).
# LR reference = best of the 30 LR tuning trials already completed on 2026-11-27 12:15 (validation/results/v3_phase1/tuning_logreg.csv).
REF = {
    "logreg": dict(C=0.005768, class_weight=None, n_knots=6),
    "random_forest": dict(n_estimators=500, max_depth=12, min_samples_leaf=20, max_features=0.4, class_weight=None),
    "xgboost": dict(n_estimators=600, learning_rate=0.05, max_depth=5, min_child_weight=5, subsample=0.8, colsample_bytree=0.8, reg_lambda=1.0, weighted=False),
    "lightgbm": dict(n_estimators=600, learning_rate=0.05, num_leaves=31, min_child_samples=50, subsample=0.8, colsample_bytree=0.8, reg_lambda=1.0, is_unbalance=False),
    "catboost": dict(iterations=600, learning_rate=0.05, depth=6, l2_leaf_reg=3.0, auto_class_weights="None"),
}

def scores(y, p):
    p = np.clip(p, 1e-7, 1 - 1e-7)
    return dict(auroc=roc_auc_score(y, p), auprc=average_precision_score(y, p), logloss=log_loss(y, p))

def main():
    t0 = time.time(); os.makedirs(REG, exist_ok=True); os.makedirs(RES, exist_ok=True)
    import runlog; runlog.start(os.path.join(RES, "run.log"))
    gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip()
    D, flow = p1.load_dev(); assert D.year.max() <= 2018, "TEST LOCK VIOLATED"
    X, y = D[p1.FEATS].values.astype(float), D.crit.values
    print(f"GPU: {gpu} | dev 2011-2018 n={len(y)} events={int(y.sum())} ({y.mean():.2%}) | {K}-fold, seed {SEED}", flush=True)
    folds = list(StratifiedKFold(K, shuffle=True, random_state=SEED).split(X, y))
    size_rows, iter_rows, rf_rows, lr_rows = [], [], [], []

    for fi, (tr, va) in enumerate(folds):
        fd = f"{REG}/fold{fi}"; os.makedirs(fd, exist_ok=True)
        # ---------------- A. training-size curves
        for frac in FRACS:
            sub = tr if frac == 1.0 else train_test_split(tr, train_size=frac, stratify=y[tr], random_state=SEED + fi)[0]
            Xa, Xb, imp = p1.impute_pair(X[sub], X[va], SEED)
            joblib.dump(imp, f"{fd}/size{frac:.2f}_imputer.joblib", compress=3)
            for a in p1.ALGOS:
                ts = time.time(); m = p1.build(a, REF[a], SEED, 1.0).fit(Xa, y[sub]); fit_s = time.time() - ts
                st, sv = scores(y[sub], m.predict_proba(Xa)[:, 1]), scores(y[va], m.predict_proba(Xb)[:, 1])
                p1.save_model(m, a, f"{fd}/size{frac:.2f}_{a}")
                size_rows.append(dict(fold=fi, frac=frac, n_train=len(sub), events_train=int(y[sub].sum()), algo=a, fit_s=round(fit_s, 2),
                                      **{f"train_{k}": v for k, v in st.items()}, **{f"val_{k}": v for k, v in sv.items()}))
            print(f"[size] fold {fi + 1}/{K} n={len(sub):6d}: " + "  ".join(f"{r['algo']} {r['val_auroc']:.4f}" for r in size_rows[-5:])
                  + f"  ({(time.time() - t0) / 60:.1f} min)", flush=True)
        pd.DataFrame(size_rows).to_csv(f"{RES}/size_curves.csv", index=False)

        Xa, Xb, imp = p1.impute_pair(X[tr], X[va], SEED); ya, yb = y[tr], y[va]
        # ---------------- B. boosting-round curves
        for lr in LRS:
            ts = time.time()
            m = xgb.XGBClassifier(**{**{k: v for k, v in REF["xgboost"].items() if k != "weighted"}, "n_estimators": MAX_ROUNDS, "learning_rate": lr},
                                  tree_method="hist", device="cuda", eval_metric=["logloss", "auc"], random_state=SEED)
            m.fit(Xa, ya, eval_set=[(Xa, ya), (Xb, yb)], verbose=False); ev = m.evals_result()
            m.get_booster().save_model(f"{fd}/rounds_xgboost_lr{lr}.ubj")
            iter_rows += [dict(fold=fi, algo="xgboost", lr=lr, round=i + 1, train_logloss=ev["validation_0"]["logloss"][i],
                               val_logloss=ev["validation_1"]["logloss"][i], val_auroc=ev["validation_1"]["auc"][i]) for i in range(MAX_ROUNDS)]
            t_x = time.time() - ts; ts = time.time()
            m = lgb.LGBMClassifier(**{**{k: v for k, v in REF["lightgbm"].items()}, "n_estimators": MAX_ROUNDS, "learning_rate": lr},
                                   subsample_freq=1, n_jobs=p1.NCPU, random_state=SEED, verbose=-1)
            m.fit(Xa, ya, eval_set=[(Xa, ya), (Xb, yb)], eval_metric=["binary_logloss", "auc"]); ev = m.evals_result_
            m.booster_.save_model(f"{fd}/rounds_lightgbm_lr{lr}.txt")
            iter_rows += [dict(fold=fi, algo="lightgbm", lr=lr, round=i + 1, train_logloss=ev["training" if "training" in ev else "valid_0"]["binary_logloss"][i],
                               val_logloss=ev["valid_1"]["binary_logloss"][i], val_auroc=ev["valid_1"]["auc"][i]) for i in range(MAX_ROUNDS)]
            t_l = time.time() - ts; ts = time.time()
            m = cb.CatBoostClassifier(**{**{k: v for k, v in REF["catboost"].items() if k != "auto_class_weights"}, "iterations": MAX_ROUNDS, "learning_rate": lr},
                                      loss_function="Logloss", eval_metric="AUC", custom_metric=["Logloss"], task_type="GPU", devices="0",
                                      random_seed=SEED, verbose=0, use_best_model=False, metric_period=1)
            m.fit(Xa, ya, eval_set=(Xb, yb)); ev = m.get_evals_result()
            m.save_model(f"{fd}/rounds_catboost_lr{lr}.cbm")
            n = len(ev["validation"]["Logloss"])
            iter_rows += [dict(fold=fi, algo="catboost", lr=lr, round=i + 1, train_logloss=ev["learn"]["Logloss"][i],
                               val_logloss=ev["validation"]["Logloss"][i], val_auroc=ev["validation"]["AUC"][i]) for i in range(n)]
            print(f"[rounds] fold {fi + 1}/{K} lr={lr}: xgb {t_x:.0f}s  lgbm {t_l:.0f}s  cat {time.time() - ts:.0f}s  ({(time.time() - t0) / 60:.1f} min)", flush=True)
        pd.DataFrame(iter_rows).to_csv(f"{RES}/round_curves.csv.gz", index=False)

        # ---------------- C. random-forest tree count (warm start: same forest grown step by step)
        rp = {k: v for k, v in REF["random_forest"].items() if k != "n_estimators"}
        rf = RandomForestClassifier(**rp, n_estimators=RF_TREES[0], warm_start=True, n_jobs=p1.NCPU, random_state=SEED)
        for nt in RF_TREES:
            rf.set_params(n_estimators=nt); ts = time.time(); rf.fit(Xa, ya)
            rf_rows.append(dict(fold=fi, n_trees=nt, grow_s=round(time.time() - ts, 2), **{f"val_{k}": v for k, v in scores(yb, rf.predict_proba(Xb)[:, 1]).items()}))
        joblib.dump(rf, f"{fd}/trees_random_forest_{RF_TREES[-1]}.joblib", compress=3)
        print(f"[rf-trees] fold {fi + 1}/{K}: " + "  ".join(f"{r['n_trees']}:{r['val_auroc']:.4f}" for r in rf_rows[-len(RF_TREES):]), flush=True)

        # ---------------- D. logistic regression validation curve (C x knots) + convergence
        for kn in LR_KNOTS:
            for C in LR_C:
                ts = time.time(); m = p1.build("logreg", dict(C=C, class_weight=None, n_knots=kn), SEED, 1.0).fit(Xa, ya)
                lr_rows.append(dict(fold=fi, n_knots=kn, C=C, fit_s=round(time.time() - ts, 2), n_iter=int(m[-1].n_iter_[0]),
                                    **{f"train_{k}": v for k, v in scores(ya, m.predict_proba(Xa)[:, 1]).items()},
                                    **{f"val_{k}": v for k, v in scores(yb, m.predict_proba(Xb)[:, 1]).items()}))
                joblib.dump(m, f"{fd}/logreg_knots{kn}_C{C:g}.joblib", compress=3)
        print(f"[logreg] fold {fi + 1}/{K} done ({(time.time() - t0) / 60:.1f} min)", flush=True)
        pd.DataFrame(rf_rows).to_csv(f"{RES}/rf_tree_curves.csv", index=False); pd.DataFrame(lr_rows).to_csv(f"{RES}/logreg_validation_curve.csv", index=False)

    # ---------------- summaries and figures
    S, R, F, L = pd.DataFrame(size_rows), pd.DataFrame(iter_rows), pd.DataFrame(rf_rows), pd.DataFrame(lr_rows)
    Ss = S.groupby(["algo", "frac"]).agg(n_train=("n_train", "mean"), events_train=("events_train", "mean"), train_auroc=("train_auroc", "mean"),
                                         val_auroc=("val_auroc", "mean"), val_auroc_sd=("val_auroc", "std"), val_auprc=("val_auprc", "mean"),
                                         val_logloss=("val_logloss", "mean"), fit_s=("fit_s", "mean")).reset_index()
    Ss.to_csv(f"{RES}/size_curves_summary.csv", index=False)
    Rm = R.groupby(["algo", "lr", "round"])[["train_logloss", "val_logloss", "val_auroc"]].mean().reset_index()
    best = []
    for (a, lr), g in Rm.groupby(["algo", "lr"]):
        bl, ba = g.loc[g.val_logloss.idxmin()], g.loc[g.val_auroc.idxmax()]
        # rounds needed to come within 0.001 AUROC of the best (plateau point)
        plateau = int(g[g.val_auroc >= ba.val_auroc - 0.001]["round"].min())
        best.append(dict(algo=a, lr=lr, best_round_logloss=int(bl["round"]), min_val_logloss=bl.val_logloss, best_round_auroc=int(ba["round"]),
                         max_val_auroc=ba.val_auroc, plateau_round_auroc_within_0p001=plateau, val_auroc_at_3000=float(g.val_auroc.iloc[-1]),
                         val_logloss_at_3000=float(g.val_logloss.iloc[-1])))
    pd.DataFrame(best).to_csv(f"{RES}/round_curves_best.csv", index=False)
    F.groupby("n_trees")[["val_auroc", "val_auprc", "val_logloss", "grow_s"]].agg(["mean", "std"]).to_csv(f"{RES}/rf_tree_curves_summary.csv")
    L.groupby(["n_knots", "C"])[["train_auroc", "val_auroc", "val_logloss", "n_iter"]].mean().reset_index().to_csv(f"{RES}/logreg_validation_curve_summary.csv", index=False)

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for a, g in Ss.groupby("algo"):
        ax[0].errorbar(g.n_train, g.val_auroc, yerr=g.val_auroc_sd, marker="o", ms=3, capsize=2, label=a)
        ax[1].plot(g.n_train, g.train_auroc - g.val_auroc, marker="o", ms=3, label=a)
    ax[0].axvline(40000, ls=":", c="grey"); ax[0].text(40500, ax[0].get_ylim()[0], " Phase-1 tuning\n train size", fontsize=7, va="bottom")
    ax[0].set(xscale="log", xlabel="training visits", ylabel="validation AUROC (mean ± SD, 3 folds)", title="A. Training-size learning curves")
    ax[1].set(xscale="log", xlabel="training visits", ylabel="train AUROC − validation AUROC", title="Overfitting gap"); ax[0].legend(fontsize=7)
    plt.tight_layout(); plt.savefig(f"{RES}/fig_A_size_curves.png", dpi=200); plt.close()
    fig, ax = plt.subplots(2, 3, figsize=(13, 6.5), sharex=True)
    for j, a in enumerate(["xgboost", "lightgbm", "catboost"]):
        for lr in LRS:
            g = Rm[(Rm.algo == a) & (Rm.lr == lr)]
            ax[0, j].plot(g["round"], g.val_auroc, lw=1, label=f"lr {lr}"); ax[1, j].plot(g["round"], g.val_logloss, lw=1, label=f"val lr {lr}")
            ax[1, j].plot(g["round"], g.train_logloss, lw=.7, ls="--", label=f"train lr {lr}")
        ax[0, j].set_title(a); ax[0, j].set_ylabel("validation AUROC"); ax[1, j].set_ylabel("log-loss"); ax[1, j].set_xlabel("boosting round")
        ax[0, j].legend(fontsize=7); ax[1, j].legend(fontsize=6)
    plt.suptitle("B. Boosting-round curves (mean of 3 folds; full fold-train)"); plt.tight_layout(); plt.savefig(f"{RES}/fig_B_round_curves.png", dpi=200); plt.close()
    fig, ax = plt.subplots(1, 2, figsize=(11, 4)); Fm = F.groupby("n_trees").val_auroc.agg(["mean", "std"])
    ax[0].errorbar(Fm.index, Fm["mean"], yerr=Fm["std"], marker="o", capsize=2); ax[0].set(xlabel="trees", ylabel="validation AUROC", title="C. Random forest: trees")
    Lm = L.groupby(["n_knots", "C"]).val_auroc.mean().reset_index()
    for kn, g in Lm.groupby("n_knots"): ax[1].plot(g.C, g.val_auroc, marker="o", ms=3, label=f"{kn} knots")
    ax[1].set(xscale="log", xlabel="C (inverse L2 strength)", ylabel="validation AUROC", title="D. Logistic regression: C × knots"); ax[1].legend(fontsize=7)
    plt.tight_layout(); plt.savefig(f"{RES}/fig_CD_rf_logreg.png", dpi=200); plt.close()

    import sklearn
    meta = {"script": "validation/v3_learning_curves.py", "purpose": "diagnostic for choosing training parameters (not winner selection)", "registry": REG,
            "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0)), "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
            "runtime_min": round((time.time() - t0) / 60, 1), "gpu": gpu, "cpu_threads": p1.NCPU, "seed": SEED, "folds": K, "fracs": FRACS, "lrs": LRS,
            "max_rounds": MAX_ROUNDS, "rf_trees": RF_TREES, "lr_C": LR_C, "lr_knots": LR_KNOTS, "reference_settings": REF, "cohort_flow": flow,
            "n": int(len(y)), "events": int(y.sum()), "data": "NHAMCS 2011-2018 only (test years untouched)",
            "versions": {"python": sys.version.split()[0], "xgboost": xgb.__version__, "lightgbm": lgb.__version__, "catboost": cb.__version__,
                         "sklearn": sklearn.__version__, "numpy": np.__version__, "pandas": pd.__version__}, "platform": platform.platform()}
    json.dump(meta, open(f"{RES}/run_metadata.json", "w"), indent=1, default=str)
    sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
    files = {os.path.relpath(os.path.join(dp, f), REG).replace("\\", "/"): sha(os.path.join(dp, f)) for dp, _, fs in os.walk(REG) for f in fs}
    json.dump({"version": "v3-learning-curves", **meta, "sha256": files}, open(f"{REG}/MANIFEST.json", "w"), indent=1, default=str)
    for dp, _, fs in os.walk(REG):
        for f in fs: os.chmod(os.path.join(dp, f), stat.S_IREAD)
    print("\n" + Ss.round(4).to_string(index=False)); print("\n" + pd.DataFrame(best).round(4).to_string(index=False))
    print(f"\nregistry -> {REG} ({len(files)} files)\nresults  -> {RES}\ntotal {(time.time() - t0) / 60:.1f} min")

if __name__ == "__main__":
    main()
