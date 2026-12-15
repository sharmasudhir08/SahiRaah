"""
Paper 1, post hoc (D-107, PI approved 2026-12-13): does a model refitted on Indian data work in a hospital it has not seen?
Leave-one-hospital-out in TITCO-I: train on all hospitals but one, test on the one left out, repeat. Every fitted step
(imputer, tuning, model) uses the training hospitals only. Same cohort, inputs, algorithm and tuner as titco_updating_cv.py.

TITCO data policy: centre-specific results need each hospital's permission. So NOTHING per hospital is printed or saved.
Only estimates pooled across the held-out hospitals are written. Model files are numbered by split, not by hospital code.
NHAMCS 2019-2022 is not read. The frozen model is loaded, never changed.

RUN:    .\\.venv\\Scripts\\python.exe validation\\extra_analyses\\p1_titco_hospital_holdout.py
SMOKE:  $env:TITCO_SMOKE_DIR="<scratch>"; (same command)
"""
import os, sys, json, time, stat, hashlib, warnings, numpy as np, pandas as pd, joblib, optuna
from scipy import stats
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import roc_auc_score, brier_score_loss
sys.path.insert(0, os.path.abspath("validation"))
import titco as tc, v3_final  # noqa: F401
import titco_updating_cv as up
import v3_phase1_benchmark as p1
from v3_region_validation import dersimonian_laird
warnings.filterwarnings("ignore"); optuna.logging.set_verbosity(optuna.logging.WARNING)

MODEL = "models/registry/v3_final_20261203-191053/crit/final_model.joblib"
WINNER = "results/v3_phase1/winner.json"
SEEDS, N_TRIALS, SMOKE = up.SEEDS, up.N_TRIALS, up.SMOKE   # up.* already reduced when TITCO_SMOKE_DIR is set
STAMP = time.strftime("%Y%m%d-%H%M%S")
REG = os.path.join(SMOKE, "registry_loho") if SMOKE else f"models/registry/titco_holdout_{STAMP}"
RES = os.path.join(SMOKE, "results_loho") if SMOKE else "results/paper1_extra/titco_hospital_holdout"
NAMES = ["A_frozen_own_imputer", "A_frozen_training_imputer", "C1_refit_same_inputs", "C2_refit_plus_gcs_mechanism"]
PAIRS = [("C1_refit_same_inputs", "A_frozen_training_imputer"), ("C2_refit_plus_gcs_mechanism", "A_frozen_training_imputer"),
         ("C2_refit_plus_gcs_mechanism", "C1_refit_same_inputs"), ("C1_refit_same_inputs", "neg_GAP"),
         ("C2_refit_plus_gcs_mechanism", "neg_GAP")]


def pooled_difference(d, var):
    """DerSimonian-Laird random effects with the Hartung-Knapp interval (few hospitals)."""
    d, var = np.asarray(d, float), np.asarray(var, float); k = len(d); w = 1 / var; fe = (w * d).sum() / w.sum()
    Q = (w * (d - fe) ** 2).sum(); C = w.sum() - (w ** 2).sum() / w.sum(); tau2 = max(0.0, (Q - (k - 1)) / C) if C > 0 else 0.0
    ws = 1 / (var + tau2); mu = (ws * d).sum() / ws.sum()
    se = np.sqrt((ws * (d - mu) ** 2).sum() / ((k - 1) * ws.sum())); t = stats.t.ppf(.975, k - 1)
    return dict(difference=float(mu), ci95=[float(mu - t * se), float(mu + t * se)])


def main():
    sys.path.insert(0, os.path.abspath("sim")); import no_throttle; no_throttle.disable()
    t0 = time.time(); os.makedirs(REG, exist_ok=True); os.makedirs(RES, exist_ok=True)
    model = joblib.load(MODEL); algo = json.load(open(WINNER))["winner"]
    e, flow = tc.load()
    if SMOKE: e = e.sample(1500, random_state=up.SEED).reset_index(drop=True)
    y = e.died.values; hospitals = sorted(e.hos.unique()); K = len(hospitals)
    print(f"TITCO n={len(e)} deaths={int(y.sum())} | hospitals {K} | algorithm {algo} | {len(SEEDS)} seeds, {N_TRIALS} inner trials", flush=True)
    scores = list(tc.SCORES)
    auc = {m: [] for m in NAMES + scores}; var = {m: [] for m in NAMES + scores}; diff = {p: ([], []) for p in PAIRS}
    pooled_p = {m: np.zeros((len(SEEDS), len(e))) for m in NAMES}   # held in memory only
    for h, hos in enumerate(hospitals):
        tr, te = np.where(e.hos.values != hos)[0], np.where(e.hos.values == hos)[0]
        E_tr, E_te = e.iloc[tr].reset_index(drop=True), e.iloc[te].reset_index(drop=True)
        A, V, D = {m: [] for m in auc}, {m: [] for m in auc}, {p: [] for p in PAIRS}
        DV = {p: [] for p in PAIRS}
        for si, seed in enumerate(SEEDS):
            imp = tc.fit_imputer(E_tr, seed, False); Z_tr, Z_te = tc.apply_imputer(imp, E_tr), tc.apply_imputer(imp, E_te)
            fd = f"{REG}/split{h}_seed{si}"; os.makedirs(fd, exist_ok=True); joblib.dump(imp, f"{fd}/imputer.joblib", compress=3)
            P = {"A_frozen_own_imputer": model.proba(tc.to_v3(E_te)), "A_frozen_training_imputer": model.proba(tc.to_v3(Z_te))}
            for nm, cols in [("C1_refit_same_inputs", up.C1), ("C2_refit_plus_gcs_mechanism", up.C2)]:
                m, _ = up.tune_fit(algo, Z_tr[cols].values.astype(float), y[tr], seed)
                P[nm] = m.predict_proba(Z_te[cols].values.astype(float))[:, 1]; p1.save_model(m, algo, f"{fd}/{nm}")
            for nm in NAMES: pooled_p[nm][si, te] = P[nm]
            for nm, f in tc.SCORES.items(): P[nm] = np.asarray(f(Z_te), float)
            names = list(auc)
            a, cov = tc.fast_delong(y[te], np.vstack([P[m] for m in names])); ix = {m: i for i, m in enumerate(names)}
            for m in names: A[m].append(a[ix[m]]); V[m].append(cov[ix[m], ix[m]])
            for x, z in PAIRS:
                i, j = ix[x], ix[z]; D[(x, z)].append(a[i] - a[j]); DV[(x, z)].append(cov[i, i] + cov[j, j] - 2 * cov[i, j])
            print(f"[holdout] split {h + 1}/{K} seed {si + 1}/{len(SEEDS)} done ({(time.time() - t0) / 60:.1f} min)", flush=True)
        for m in auc: auc[m].append(np.mean(A[m])); var[m].append(np.mean(V[m]))
        for p in PAIRS: diff[p][0].append(np.mean(D[p])); diff[p][1].append(np.mean(DV[p]))

    pooled = {}
    for m in auc:   # same method as the regional validation: DL on logit(AUROC), delta-method variance
        a, v = np.array(auc[m]), np.array(var[m])
        pooled[m] = dersimonian_laird(np.log(a / (1 - a)), v / (a * (1 - a)) ** 2)
    overall = {}
    for m in NAMES:   # all held-out predictions together, averaged over seeds
        c = [tc.calibration(y, pooled_p[m][si]) for si in range(len(SEEDS))]
        overall[m] = {k: float(np.mean([x[k] for x in c])) for k in ("brier", "slope", "citl", "mean_pred", "observed")}
    out = {"analysis": "leave-one-hospital-out, post hoc (D-107)", "smoke_test": bool(SMOKE), "n": int(len(e)), "deaths": int(y.sum()),
           "hospitals": K, "seeds": SEEDS, "inner_trials": N_TRIALS, "pooled_auroc": pooled,
           "pooled_differences": {f"{x} - {z}": pooled_difference(*diff[(x, z)]) for x, z in PAIRS},
           "overall_calibration": overall, "runtime_min": round((time.time() - t0) / 60, 2),
           "model_sha256": hashlib.sha256(open(MODEL, "rb").read()).hexdigest()}
    json.dump(out, open(f"{RES}/pooled_results.json", "w"), indent=1)
    files = {os.path.relpath(os.path.join(dp, f), REG).replace("\\", "/"): hashlib.sha256(open(os.path.join(dp, f), "rb").read()).hexdigest() for dp, _, fs in os.walk(REG) for f in fs}
    json.dump({"version": "titco-holdout", "sha256": files}, open(f"{REG}/MANIFEST.json", "w"), indent=1)
    for dp, _, fs in os.walk(REG):
        for f in fs: os.chmod(os.path.join(dp, f), stat.S_IREAD)
    if SMOKE: print(f"SMOKE OK: {len(files)} registry files, {out['runtime_min']} min (metrics not printed)")
    else: print(json.dumps({k: out[k] for k in ("pooled_auroc", "pooled_differences", "overall_calibration")}, indent=1))


if __name__ == "__main__":
    main()
