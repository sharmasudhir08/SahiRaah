"""
Paper 1, post hoc sensitivity analysis: do missing-value indicators change the critical-outcome model?

DEVELOPMENT DATA ONLY (NHAMCS 2011-2018, the 70% comparison partition of D-66). The 2019-2022 test files are never read,
and the frozen model is not changed. The frozen LightGBM settings (tuned on the separate 30% partition) are reused.

Three ways of handling missing vital signs, compared by 5 seeds x 5-fold stratified CV on identical folds:
  imputed            : iterative imputation fitted on the training fold (as in the paper)
  imputed_indicator  : the same, plus one "was missing" column per vital sign
  native             : no imputation; LightGBM handles the missing values itself

Outputs : results/paper1_extra/missing_indicator/  (per_fold_scores.csv, summary.csv, paired_tests.csv, run_metadata.json, run.log)
Models  : models/registry/v3_missind_<stamp>/      (kept permanently, read-only, with SHA-256 MANIFEST.json)

RUN (PI, from the project folder, plain command, no pipe):
    .\\.venv\\Scripts\\python.exe validation\\extra_analyses\\p1_missing_indicator.py
SMOKE TEST (1 seed, 2 folds, at most 50 trees; its numbers are not results):
    $env:SMOKE_DIR="<scratch folder>"; (same command); Remove-Item Env:SMOKE_DIR
"""
import os, sys, json, time, stat, hashlib
import numpy as np, pandas as pd, joblib
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss

sys.path.insert(0, os.path.abspath("validation"))
import v3_common as vc, v3_phase1_benchmark as p1, titco as tc

SEED = 20261127
SEEDS = [SEED + i for i in range(5)]
K = 5
SMOKE = os.environ.get("SMOKE_DIR")
STAMP = time.strftime("%Y%m%d-%H%M%S")
REG = os.path.join(SMOKE, "registry_missind") if SMOKE else f"models/registry/v3_missind_{STAMP}"
RES = os.path.join(SMOKE, "results_missind") if SMOKE else "results/paper1_extra/missing_indicator"
if SMOKE:
    SEEDS, K = SEEDS[:1], 2
CONFIG = "results/v3_phase2/config_v3_copy.json"
PARTITION = "results/v3_phase1/partition.npz"
VARIANTS = ["imputed", "imputed_indicator", "native"]


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    t0 = time.time()
    os.makedirs(REG, exist_ok=False)
    os.makedirs(RES, exist_ok=True)
    import runlog
    runlog.start(os.path.join(RES, "run.log"))

    with open(CONFIG) as f:
        cfg = json.load(f)
    assert cfg.get("frozen"), "config not frozen"
    algo, params = cfg["winner"], cfg["params"]["crit"]
    assert algo == "lightgbm", "the 'native' variant assumes a model that accepts missing values"

    D, flow = vc.load(vc.DEV_YEARS)  # development years only (test lock)
    part = np.load(PARTITION)
    assert len(D) == len(part["y_all"]) and np.array_equal(D.crit.values, part["y_all"]), "cohort differs from Phase 1"
    D = D.iloc[part["comp_idx"]].reset_index(drop=True)
    if SMOKE:
        D = D.sample(12000, random_state=SEED).reset_index(drop=True)
    X, y = D[vc.FEATS].values.astype(float), D.crit.values

    n_num = len(vc.NUM)
    # indicators only for inputs that are ever missing (age is complete in this cohort)
    miss_cols = [j for j in range(n_num) if np.isnan(X[:, j]).any()]
    names = [vc.NUM[j] for j in miss_cols]
    print(f"comparison partition: n={len(y)} events={int(y.sum())} | indicators for: {names}", flush=True)

    rows = []
    for si, seed in enumerate(SEEDS):
        folds = StratifiedKFold(K, shuffle=True, random_state=seed).split(X, y)
        for fi, (tr, va) in enumerate(folds):
            Xa, Xb, imp = p1.impute_pair(X[tr], X[va], seed)
            flag = np.isnan(X[:, miss_cols]).astype(float)
            data = {
                "imputed": (Xa, Xb),
                "imputed_indicator": (np.hstack([Xa, flag[tr]]), np.hstack([Xb, flag[va]])),
                "native": (X[tr], X[va]),
            }
            fold_dir = f"{REG}/seed{si}_fold{fi}"
            os.makedirs(fold_dir)
            joblib.dump(imp, f"{fold_dir}/imputer.joblib", compress=3)
            pw = float((y[tr] == 0).sum() / max(1, y[tr].sum()))
            for name in VARIANTS:
                A, B = data[name]
                m = p1.build(algo, params, seed, pw).fit(A, y[tr])
                p = m.predict_proba(B)[:, 1]
                p1.save_model(m, algo, f"{fold_dir}/{name}")
                rows.append(dict(seed=si, fold=fi, variant=name, auroc=roc_auc_score(y[va], p),
                                 auprc=average_precision_score(y[va], p), brier=brier_score_loss(y[va], p)))
            print(f"seed {si + 1}/{len(SEEDS)} fold {fi + 1}/{K} done ({(time.time() - t0) / 60:.1f} min)", flush=True)

    F = pd.DataFrame(rows)
    F.to_csv(f"{RES}/per_fold_scores.csv", index=False)
    S = F.groupby("variant")[["auroc", "auprc", "brier"]].agg(["mean", "std"])
    S.columns = [f"{m}_{s}" for m, s in S.columns]
    S.to_csv(f"{RES}/summary.csv")

    # paired Nadeau-Bengio corrected t-tests against the paper's approach, Holm within each metric
    n_te = len(y) / K
    n_tr = len(y) - n_te
    tests = []
    for metric in ["auroc", "auprc", "brier"]:
        base = F[F.variant == "imputed"].sort_values(["seed", "fold"])[metric].values
        part_rows = []
        for name in VARIANTS[1:]:
            d = F[F.variant == name].sort_values(["seed", "fold"])[metric].values - base
            t, pv = p1.nb_corrected_t(d, n_tr, n_te)
            part_rows.append(dict(metric=metric, variant=name, versus="imputed",
                                  mean_diff=float(d.mean()), t=t, p_raw=pv))
        for row, adj in zip(part_rows, tc.holm([r["p_raw"] for r in part_rows])):
            row["p_holm"] = float(adj)
        tests += part_rows
    pd.DataFrame(tests).to_csv(f"{RES}/paired_tests.csv", index=False)

    meta = {"script": "validation/extra_analyses/p1_missing_indicator.py", "post_hoc": True,
            "data": "NHAMCS 2011-2018, comparison partition only", "n": int(len(y)), "events": int(y.sum()),
            "indicators": names, "seeds": SEEDS, "folds": K, "params": params, "config_sha256": sha(CONFIG),
            "registry": REG, "smoke_test": bool(SMOKE), "runtime_min": round((time.time() - t0) / 60, 2)}
    with open(f"{RES}/run_metadata.json", "w") as f:
        json.dump(meta, f, indent=1)

    files = {os.path.relpath(os.path.join(dp, n), REG).replace("\\", "/"): sha(os.path.join(dp, n))
             for dp, _, fs in os.walk(REG) for n in fs}
    with open(f"{REG}/MANIFEST.json", "w") as f:
        json.dump({"version": "v3-missing-indicator", **meta, "sha256": files}, f, indent=1)
    for dp, _, fs in os.walk(REG):
        for n in fs:
            os.chmod(os.path.join(dp, n), stat.S_IREAD)

    if SMOKE:
        print(f"SMOKE OK: files written to {RES} (metrics not printed)")
    else:
        print(S.round(4).to_string())
        print(pd.DataFrame(tests).round(4).to_string(index=False))


if __name__ == "__main__":
    main()
