r"""Paper 1 reviewer item: the frozen model's cross-validated AUROC in the TITCO model-updating analysis (0.678) used the model's own imputer for missing vital
signs, whereas the refitted models used a TITCO imputer fitted on each training fold. Here the frozen model is re-scored on the same 25 test folds after the
SAME imputation as the refitted models (the saved fold imputers). No retraining; nothing in the locked NHAMCS test is touched.
Run from the project root:
    .\.venv\Scripts\python.exe validation\extra_analyses\titco_frozen_matched_imputation.py
Output: results/titco_update/frozen_matched_imputation.csv and frozen_matched_imputation_summary.json"""
import os, sys, json, numpy as np, pandas as pd, joblib, warnings
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import roc_auc_score, average_precision_score
warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.abspath("validation")); sys.path.insert(0, os.path.abspath("validation/extra_analyses"))
import titco as tc, v3_final  # noqa: F401
SEEDS = [20261127 + i for i in range(5)]; K = 5
REGS = ["models/registry/titco_update_20261212-193639", "models/registry/titco_update_20261212-124930"]
model = joblib.load("models/registry/v3_final_20261203-191053/crit/final_model.joblib")
e, flow = tc.load(); y = e.died.values; strat = e.died.astype(str) + "_" + e.hos.astype(str); rows = []
for si, seed in enumerate(SEEDS):
    for fi, (tr, te) in enumerate(StratifiedKFold(K, shuffle=True, random_state=seed).split(e, strat)):
        f = next((f"{r}/folds/seed{si}_fold{fi}/imputer.joblib" for r in REGS if os.path.exists(f"{r}/folds/seed{si}_fold{fi}/imputer.joblib")), None)
        if f is None: print("missing imputer", si, fi); continue
        imp = joblib.load(f); E_te = e.iloc[te].reset_index(drop=True); Z = tc.apply_imputer(imp, E_te)
        p_raw = model.proba(tc.to_v3(E_te)); p_imp = model.proba(tc.to_v3(Z))
        rows.append(dict(seed=si, fold=fi, auroc_frozen_own_imputer=roc_auc_score(y[te], p_raw), auroc_frozen_fold_imputer=roc_auc_score(y[te], p_imp),
                         auprc_frozen_fold_imputer=average_precision_score(y[te], p_imp)))
F = pd.DataFrame(rows); F.to_csv("results/titco_update/frozen_matched_imputation.csv", index=False)
S = {"n_folds": int(len(F)), "frozen_own_imputer_mean": float(F.auroc_frozen_own_imputer.mean()), "frozen_own_imputer_sd": float(F.auroc_frozen_own_imputer.std()),
     "frozen_fold_imputer_mean": float(F.auroc_frozen_fold_imputer.mean()), "frozen_fold_imputer_sd": float(F.auroc_frozen_fold_imputer.std()),
     "frozen_fold_imputer_auprc_mean": float(F.auprc_frozen_fold_imputer.mean())}
json.dump(S, open("results/titco_update/frozen_matched_imputation_summary.json", "w"), indent=1); print(json.dumps(S, indent=1))

# ---- paired comparisons against the matched-imputation frozen baseline (same corrected resampled t test and Holm correction as the main analysis)
import v3_phase1_benchmark as p1
P = pd.read_csv("results/titco_update/per_fold_scores.csv"); n_te = len(e) / K; n_tr = len(e) - n_te; tests = []
base = F.sort_values(["seed", "fold"]).auroc_frozen_fold_imputer.values; g = lambda m: P[P.model == m].sort_values(["seed", "fold"]).auroc.values
for x, z, zv in [("C2_refit_plus_gcs_mechanism", "frozen_matched_imputation", base), ("C1_refit_same_inputs", "frozen_matched_imputation", base),
                 ("neg_GAP", "frozen_matched_imputation", base), ("NEWS2", "frozen_matched_imputation", base)]:
    d = g(x) - zv; t, p = p1.nb_corrected_t(d, n_tr, n_te); tests.append(dict(model=x, versus=z, mean_auroc_diff=float(d.mean()), t=float(t), p_raw=float(p)))
T = pd.DataFrame(tests); T["p_holm"] = tc.holm(T.p_raw.values); T.to_csv("results/titco_update/pairwise_tests_matched.csv", index=False); print(T.to_string(index=False))
