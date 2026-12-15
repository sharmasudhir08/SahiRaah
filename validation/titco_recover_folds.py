r"""Recover the fold scores of the interrupted model-updating run (registry titco_update_20261212-124930) from its saved models.

The interrupted run saved, for seed 0 folds 0-2, the imputer, the recalibrator and the two refitted LightGBM models, but its scores were held
in memory and lost. The folds are deterministic (StratifiedKFold with the seed), so the scores are recomputed here without any retraining.
Output: results/titco_update/fold_cache/seed0_fold{1,2}.json (used by validation/titco_updating_cv.py on restart) and, for fold 0, a
comparison copy in results/titco_update/recovered_check/ (the live run recomputes fold 0 itself; the two must agree). Run from the project root:
    .\.venv\Scripts\python.exe validation\titco_recover_folds.py --model <final_model.joblib> --winner <config_v3.json>
"""
import os, sys, json, re, argparse, warnings, numpy as np, joblib, lightgbm as lgb
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss
sys.path.insert(0, os.path.abspath("validation"))
import titco as tc, v3_final  # noqa: F401
import titco_updating_cv as U
warnings.filterwarnings("ignore")
OLD = "models/registry/titco_update_20261212-124930/folds"; RES = "results/titco_update"
ap = argparse.ArgumentParser(); ap.add_argument("--model", required=True); ap.add_argument("--winner", required=True); a = ap.parse_args()
model = joblib.load(a.model); algo = json.load(open(a.winner))["winner"]; assert algo == "lightgbm"
e, flow = tc.load(); y = e.died.values; strat = e.died.astype(str) + "_" + e.hos.astype(str)
si, seed = 0, U.SEEDS[0]; lg = lambda p: np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6))).reshape(-1, 1)


def booster_params(path):
    t = open(path, encoding="utf-8").read(); par = {k: v for k, v in re.findall(r"\[([a-z_]+): ([^\]]*)\]", t.split("parameters:")[-1])}
    par["n_trees_saved"] = t.count("\nTree="); return {"lgb_" + k: v for k, v in par.items()}


for fi, (tr, te) in enumerate(StratifiedKFold(U.K, shuffle=True, random_state=seed).split(e, strat)):
    if fi > 2: break
    fd = f"{OLD}/seed{si}_fold{fi}"
    if not os.path.exists(f"{fd}/C2_refit_plus_gcs_mechanism.txt"): print("fold", fi, "incomplete, skipped"); continue
    E_tr, E_te = e.iloc[tr].reset_index(drop=True), e.iloc[te].reset_index(drop=True)
    imp = joblib.load(f"{fd}/imputer.joblib"); Z_tr, Z_te = tc.apply_imputer(imp, E_tr), tc.apply_imputer(imp, E_te)
    P = {}; pA_tr, pA_te = model.proba(tc.to_v3(E_tr)), model.proba(tc.to_v3(E_te)); P["A_unchanged"] = pA_te
    rc = joblib.load(f"{fd}/B_recalibrator.joblib"); P["B_recalibrated"] = rc.predict_proba(lg(pA_te))[:, 1]
    params = []
    for nm, cols in [("C1_refit_same_inputs", U.C1), ("C2_refit_plus_gcs_mechanism", U.C2)]:
        bst = lgb.Booster(model_file=f"{fd}/{nm}.txt"); P[nm] = bst.predict(Z_te[cols].values.astype(float))
        params.append(dict(seed=si, fold=fi, model=nm, recovered_from_model_file=True, **booster_params(f"{fd}/{nm}.txt")))
    for nm, f in tc.SCORES.items(): P[nm] = np.asarray(f(Z_te), float)
    rows = []
    for nm, p in P.items():
        r = dict(seed=si, fold=fi, model=nm, auroc=float(roc_auc_score(y[te], p)), auprc=float(average_precision_score(y[te], p)))
        if nm[0] in "ABC": r["brier"] = float(brier_score_loss(y[te], p))
        rows.append(r)
    d = f"{RES}/recovered_check" if fi == 0 else f"{RES}/fold_cache"; os.makedirs(d, exist_ok=True)
    json.dump({"rows": rows, "params": params}, open(f"{d}/seed{si}_fold{fi}.json", "w"), default=float)
    print(f"fold {fi}: " + ", ".join(f"{r['model']}={r['auroc']:.4f}" for r in rows if r['model'][0] in "ABC"), "->", d, flush=True)
