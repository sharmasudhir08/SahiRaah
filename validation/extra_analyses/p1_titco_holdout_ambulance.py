"""
Paper 1 v2, post hoc (D-109): the saved leave-one-hospital-out models (D-107) in patients who arrived by ambulance.
Nothing is trained. Saved imputers and models are loaded and applied to the hospital each one had not seen.
TITCO data policy: only estimates pooled across hospitals are printed or saved.
NHAMCS 2019-2022 is not read.

RUN: .\\.venv\\Scripts\\python.exe -X utf8 validation\\extra_analyses\\p1_titco_holdout_ambulance.py
"""
import os, sys, glob, json, warnings, numpy as np, joblib, lightgbm as lgb
sys.path.insert(0, os.path.abspath("validation"))
import titco as tc, v3_final  # noqa: F401
import titco_updating_cv as up
from v3_region_validation import dersimonian_laird
sys.path.insert(0, os.path.abspath("validation/extra_analyses"))
from p1_titco_hospital_holdout import pooled_difference, MODEL, SEEDS
warnings.filterwarnings("ignore")

RES = "results/paper1_extra/titco_hospital_holdout"
REG = sorted(glob.glob("models/registry/titco_holdout_*"))[-1]
NAMES = ["A_frozen_training_imputer", "C1_refit_same_inputs", "C2_refit_plus_gcs_mechanism", "neg_GAP", "NEWS2"]
PAIRS = [("C2_refit_plus_gcs_mechanism", "A_frozen_training_imputer"), ("C2_refit_plus_gcs_mechanism", "neg_GAP"),
         ("C2_refit_plus_gcs_mechanism", "NEWS2")]


def main():
    model = joblib.load(MODEL)
    e, _ = tc.load(); y = e.died.values; hospitals = sorted(e.hos.unique())
    groups = {"all": np.ones(len(e), bool), "ambulance": e.ambulance.values.astype(bool)}
    auc = {g: {m: [] for m in NAMES} for g in groups}; var = {g: {m: [] for m in NAMES} for g in groups}
    diff = {g: {p: ([], []) for p in PAIRS} for g in groups}
    pooled_p = np.zeros((len(SEEDS), len(e)))
    for h, hos in enumerate(hospitals):
        te = np.where(e.hos.values == hos)[0]; E_te = e.iloc[te].reset_index(drop=True)
        runs = []
        for si, seed in enumerate(SEEDS):
            fd = f"{REG}/split{h}_seed{si}"; Z = tc.apply_imputer(joblib.load(f"{fd}/imputer.joblib"), E_te)
            P = {"A_frozen_training_imputer": model.proba(tc.to_v3(Z))}
            for nm, cols in [("C1_refit_same_inputs", up.C1), ("C2_refit_plus_gcs_mechanism", up.C2)]:
                P[nm] = lgb.Booster(model_file=f"{fd}/{nm}.txt").predict(Z[cols].values.astype(float))
            for nm in ("neg_GAP", "NEWS2"): P[nm] = np.asarray(tc.SCORES[nm](Z), float)
            pooled_p[si, te] = P["C2_refit_plus_gcs_mechanism"]; runs.append(P)
        for g, mask in groups.items():
            sub = mask[te]; yy = y[te][sub]
            if yy.sum() < 10 or (1 - yy).sum() < 10: continue
            A, V, D, DV = {m: [] for m in NAMES}, {m: [] for m in NAMES}, {p: [] for p in PAIRS}, {p: [] for p in PAIRS}
            for P in runs:
                a, cov = tc.fast_delong(yy, np.vstack([P[m][sub] for m in NAMES])); ix = {m: i for i, m in enumerate(NAMES)}
                for m in NAMES: A[m].append(a[ix[m]]); V[m].append(cov[ix[m], ix[m]])
                for x, z in PAIRS:
                    i, j = ix[x], ix[z]; D[(x, z)].append(a[i] - a[j]); DV[(x, z)].append(cov[i, i] + cov[j, j] - 2 * cov[i, j])
            for m in NAMES: auc[g][m].append(np.mean(A[m])); var[g][m].append(np.mean(V[m]))
            for p in PAIRS: diff[g][p][0].append(np.mean(D[p])); diff[g][p][1].append(np.mean(DV[p]))

    out = {"analysis": "saved leave-one-hospital-out models, ambulance arrivals, post hoc (D-109)", "registry": REG}
    for g, mask in groups.items():
        pooled = {}
        for m in NAMES:
            a, v = np.array(auc[g][m]), np.array(var[g][m])
            pooled[m] = dersimonian_laird(np.log(a / (1 - a)), v / (a * (1 - a)) ** 2)
        cal = [tc.calibration(y[mask], pooled_p[si][mask]) for si in range(len(SEEDS))]
        out[g] = {"n": int(mask.sum()), "deaths": int(y[mask].sum()), "hospitals_pooled": len(auc[g][NAMES[0]]), "pooled_auroc": pooled,
                  "pooled_differences": {f"{x} - {z}": pooled_difference(*diff[g][(x, z)]) for x, z in PAIRS},
                  "C2_calibration": {k: float(np.mean([c[k] for c in cal])) for k in ("brier", "slope", "citl", "mean_pred", "observed")}}
    saved = json.load(open(f"{RES}/pooled_results.json"))["pooled_auroc"]["C2_refit_plus_gcs_mechanism"]["pooled_auroc"]
    gap = abs(out["all"]["pooled_auroc"]["C2_refit_plus_gcs_mechanism"]["pooled_auroc"] - saved)
    assert gap < 1e-3, f"reloaded models do not reproduce the saved result (difference {gap:.4f})"
    out["check_all_patients_vs_saved_abs_difference"] = float(gap)
    json.dump(out, open(f"{RES}/pooled_results_ambulance.json", "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    sys.path.insert(0, os.path.abspath("validation/extra_analyses"))
    main()
