"""
O1.9 / RQ1.8 (PI approved 2026-11-27): does Indian data improve the model? 5 seeds x 5-fold stratified CV WITHIN TITCO-I,
with every fitted step (imputer, tuning, recalibration, model) fitted on the training folds only. Decisions D-39, D-41.

  A  unchanged NHAMCS model (frozen v3 FinalModel, own development imputer)
  B  A + logistic recalibration (intercept + slope on logit p, fitted on the training folds) -> calibration only (same AUROC)
  C1 Phase-1 WINNING algorithm re-fitted on TITCO, same inputs as the NHAMCS model (age, sex, HR, SBP, RR, SpO2, burn flag)
  C2 C1 + Indian/trauma information a paramedic can collect: GCS, blunt/penetrating, mechanism group
  Scores: NEWS2, MEWS, shock index, RTS, MGAP, GAP on the fold-imputed test data
Outcome: in-hospital death; pre-arrival intubation excluded (D-38). Folds stratified by death x hospital; hospital is never a
predictor and per-hospital results are not reported (TITCO policy). Pairwise: Nadeau-Bengio corrected t-test, Holm.

FULL RUN (PI, after Phase 2 froze the v3 model):
    .\\.venv\\Scripts\\python.exe validation\\titco_updating_cv.py --model <final_model.joblib> --winner validation\\results\\v3_phase1\\winner.json
SMOKE TEST: $env:TITCO_SMOKE_DIR="<scratch>"; (same command with stand-in files)
"""
import os, sys, json, time, stat, argparse, hashlib, warnings, numpy as np, pandas as pd, joblib, optuna
from sklearn.model_selection import StratifiedKFold
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss
sys.path.insert(0, os.path.abspath("validation"))
import titco as tc, v3_final  # noqa: F401
import v3_phase1_benchmark as p1   # same search spaces and estimator builders as Phase 1 (no code duplication)
warnings.filterwarnings("ignore"); optuna.logging.set_verbosity(optuna.logging.WARNING)

SEED = 20261127; SEEDS = [SEED + i for i in range(5)]; K = 5; N_TRIALS = int(os.environ.get("TITCO_TRIALS", 20)); INNER = 3
SMOKE = os.environ.get("TITCO_SMOKE_DIR"); STAMP = time.strftime("%Y%m%d-%H%M%S")
REG = os.path.join(SMOKE, "registry") if SMOKE else f"models/registry/titco_update_{STAMP}"
RES = os.path.join(SMOKE, "results") if SMOKE else "results/titco_update"
if SMOKE: SEEDS, K, N_TRIALS = SEEDS[:1], 2, 1   # one seed, minimal (PI)
C1 = ["age", "female", "hr", "sbp", "rr", "spo2", "moi_burn"]
C2 = C1 + ["gcs", "blunt"] + [f"moi_{m}" for m in tc.MOI if m != "burn"]


def tune_fit(algo, X, y, seed):
    """Nested tuning on the training fold only (inner stratified 3-fold, maximise AUROC), then refit on the whole training fold."""
    pw = float((y == 0).sum() / max(1, y.sum())); inner = list(StratifiedKFold(INNER, shuffle=True, random_state=seed).split(X, y))
    # D-66: shared Phase-1 tuner (early stopping on the inner validation fold for boosted models; rounds fixed for the refit)
    bp, _ = p1.tune(algo, [(X[a], X[b], y[a], y[b]) for a, b in inner], seed, pw, N_TRIALS)
    return p1.build(algo, bp, seed, pw).fit(X, y), bp


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--model", required=True); ap.add_argument("--winner", required=True); a = ap.parse_args()
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'sim')); import no_throttle; no_throttle.disable()
    t0 = time.time(); os.makedirs(REG, exist_ok=True); os.makedirs(RES, exist_ok=True)
    import runlog; runlog.start(os.path.join(RES, 'run.log'))   # self-logging: run with a plain command, no pipe
    model = joblib.load(a.model); algo = json.load(open(a.winner))["winner"]
    e, flow = tc.load()
    if SMOKE: e = e.sample(1500, random_state=SEED).reset_index(drop=True)
    y = e.died.values; strat = e.died.astype(str) + "_" + e.hos.astype(str)
    print(f"TITCO n={len(e)} deaths={int(y.sum())} | winner algorithm: {algo} | {len(SEEDS)} seeds x {K} folds, {N_TRIALS} inner trials", flush=True)
    rows, params = [], []
    for si, seed in enumerate(SEEDS):
        for fi, (tr, te) in enumerate(StratifiedKFold(K, shuffle=True, random_state=seed).split(e, strat)):
            cf = f"{RES}/fold_cache/seed{si}_fold{fi}.json"   # checkpoint (D-96): a finished fold is saved and skipped on restart
            if os.path.exists(cf):
                c = json.load(open(cf)); rows += c["rows"]; params += c["params"]; print(f"[cv] seed {si + 1} fold {fi + 1} loaded from checkpoint", flush=True); continue
            n0, p0 = len(rows), len(params)
            E_tr, E_te = e.iloc[tr].reset_index(drop=True), e.iloc[te].reset_index(drop=True)
            imp = tc.fit_imputer(E_tr, seed, False); Z_tr, Z_te = tc.apply_imputer(imp, E_tr), tc.apply_imputer(imp, E_te)
            fd = f"{REG}/folds/seed{si}_fold{fi}"; os.makedirs(fd, exist_ok=True); joblib.dump(imp, f"{fd}/imputer.joblib", compress=3)
            P = {}
            pA_tr, pA_te = model.proba(tc.to_v3(E_tr)), model.proba(tc.to_v3(E_te)); P["A_unchanged"] = pA_te
            lg = lambda p: np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6))).reshape(-1, 1)
            rc = LogisticRegression(C=np.inf, max_iter=1000).fit(lg(pA_tr), y[tr]); P["B_recalibrated"] = rc.predict_proba(lg(pA_te))[:, 1]
            joblib.dump(rc, f"{fd}/B_recalibrator.joblib")
            for nm, cols in [("C1_refit_same_inputs", C1), ("C2_refit_plus_gcs_mechanism", C2)]:
                m, bp = tune_fit(algo, Z_tr[cols].values.astype(float), y[tr], seed); P[nm] = m.predict_proba(Z_te[cols].values.astype(float))[:, 1]
                p1.save_model(m, algo, f"{fd}/{nm}"); params.append(dict(seed=si, fold=fi, model=nm, **bp))
            for nm, f in tc.SCORES.items(): P[nm] = np.asarray(f(Z_te), float)
            for nm, p in P.items():
                r = dict(seed=si, fold=fi, model=nm, auroc=roc_auc_score(y[te], p), auprc=average_precision_score(y[te], p))
                if nm[0] in "ABC": r["brier"] = brier_score_loss(y[te], p)
                rows.append(r)
            os.makedirs(os.path.dirname(cf), exist_ok=True); json.dump({"rows": rows[n0:], "params": params[p0:]}, open(cf, "w"), default=float)
            print(f"[cv] seed {si + 1}/{len(SEEDS)} fold {fi + 1}/{K} done ({(time.time() - t0) / 60:.1f} min)", flush=True)
    F = pd.DataFrame(rows); F.to_csv(f"{RES}/per_fold_scores.csv", index=False); pd.DataFrame(params).to_csv(f"{RES}/tuned_params_per_fold.csv", index=False)
    S = F.groupby("model")[["auroc", "auprc", "brier"]].agg(["mean", "std"]).sort_values(("auroc", "mean"), ascending=False); S.to_csv(f"{RES}/summary.csv")
    best_score = F[~F.model.str[0].isin(list("ABC"))].groupby("model").auroc.mean().idxmax()
    n_te = len(e) / K; n_tr = len(e) - n_te; tests = []
    for x, z in [("C2_refit_plus_gcs_mechanism", "A_unchanged"), ("C1_refit_same_inputs", "A_unchanged"),
                 ("C2_refit_plus_gcs_mechanism", "C1_refit_same_inputs"), ("C2_refit_plus_gcs_mechanism", best_score)]:
        d = F[F.model == x].sort_values(["seed", "fold"]).auroc.values - F[F.model == z].sort_values(["seed", "fold"]).auroc.values
        t, p = p1.nb_corrected_t(d, n_tr, n_te); tests.append(dict(model=x, versus=z, mean_auroc_diff=float(d.mean()), t=t, p_raw=p))
    T = pd.DataFrame(tests); T["p_holm"] = tc.holm(T.p_raw.values); T.to_csv(f"{RES}/pairwise_tests.csv", index=False)
    meta = {"script": "validation/titco_updating_cv.py", "smoke_test": bool(SMOKE), "winner_algorithm": algo, "flow": flow, "n": int(len(e)), "deaths": int(y.sum()),
            "seeds": SEEDS, "folds": K, "inner_trials": N_TRIALS, "best_score_comparator": best_score, "runtime_min": round((time.time() - t0) / 60, 2),
            "model_file": a.model, "model_sha256": hashlib.sha256(open(a.model, "rb").read()).hexdigest()}
    json.dump(meta, open(f"{RES}/run_metadata.json", "w"), indent=1)
    files = {os.path.relpath(os.path.join(dp, f), REG).replace("\\", "/"): hashlib.sha256(open(os.path.join(dp, f), "rb").read()).hexdigest() for dp, _, fs in os.walk(REG) for f in fs}
    json.dump({**meta, "sha256": files}, open(f"{REG}/MANIFEST.json", "w"), indent=1)
    for dp, _, fs in os.walk(REG):
        for f in fs: os.chmod(os.path.join(dp, f), stat.S_IREAD)   # D-36 permanent storage
    if SMOKE: print(f"SMOKE OK: {len(rows)} fold-model scores, {len(files)} registry files, {meta['runtime_min']} min (metrics deliberately not printed)")
    else: print(S.round(4).to_string()); print(T.round(4).to_string(index=False))


if __name__ == "__main__":
    main()
