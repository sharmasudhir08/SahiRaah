"""
v3 PHASE 2 (Paper 1): the Phase-1 WINNER only, development years 2011-2018 only (test years never read).
Plan: paper/paper1-plan.md section 6; decisions D-46, D-47 in validation/DECISIONS.md.

  Outcomes   crit (primary; Phase-1 tuned params) | crit_vitals (ablation, no complaint; same params) |
             sev (4-level severity, cost weights 1:1:1.5:2; tuned) | admit (tuned) |
             icu, or_, cath, intub (capability needs for Paper 2; exploratory; crit params)
  Per binary outcome: 5-fold OOF (seed 0) -> isotonic recalibration; final = mean of 5 seed models refit on all
             development visits; one development imputer shared by all models.
  crit       thresholds at 90% / 95% sensitivity on recalibrated OOF; ALS rule = P(crit) >= t95 OR severity in {high, critical}
  Freeze     config_v3.json with SHA-256 of every model; boosting checkpoints every 50 rounds (crit); registry read-only (D-36)

FULL RUN (PI, after Phase 1 finished):
    $env:PYTHONIOENCODING="utf-8"; .\\.venv\\Scripts\\python.exe validation\\v3_phase2_fit.py
SMOKE TEST: $env:SMOKE_DIR="<scratch>"; .\\.venv\\Scripts\\python.exe validation\\v3_phase2_fit.py --phase1 <scratch phase-1 results>
"""
import os, sys, json, time, stat, argparse, hashlib, warnings, platform, numpy as np, pandas as pd, joblib, optuna
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import roc_auc_score, log_loss, brier_score_loss, average_precision_score
from sklearn.isotonic import IsotonicRegression
from sklearn.experimental import enable_iterative_imputer  # noqa: F401
from sklearn.impute import IterativeImputer
sys.path.insert(0, os.path.abspath("validation"))
import v3_common as vc, v3_final
import v3_phase1_benchmark as p1
warnings.filterwarnings("ignore"); optuna.logging.set_verbosity(optuna.logging.WARNING)

SEED = 20261127; SEEDS = [SEED + i for i in range(5)]; K = 5; N_TRIALS = 40; TUNE_K = 3; CKPT = 50   # D-66: tuning on Phase 1's tuning partition
SEV_W = np.array([1.0, 1.0, 1.5, 2.0])
SMOKE = os.environ.get("SMOKE_DIR"); STAMP = time.strftime("%Y%m%d-%H%M%S")
REG = os.path.join(SMOKE, "registry_phase2") if SMOKE else f"models/registry/v3_final_{STAMP}"
RES = os.path.join(SMOKE, "results_phase2") if SMOKE else "results/v3_phase2"
if SMOKE: SEEDS, K, N_TRIALS = SEEDS[:1], 2, 1   # one seed, minimal training (PI)

OUT = {  # name: (target column, kind, features, tuned here?, params source)
    "crit": ("crit", "bin", vc.FEATS, False, "phase1"),
    "crit_vitals": ("crit", "bin", vc.FEATS_VITALS, False, "crit"),
    "crit_call": ("crit", "bin", vc.FEATS_CALL, False, "crit"),          # D-77 / M1: Tier-1 dispatch-time model (age, sex, complaint)
    "sev": ("sev", "multi", vc.FEATS, True, None),
    "admit": ("admit", "bin", vc.FEATS, True, None),
    "icu": ("icu", "bin", vc.FEATS, False, "crit"), "or_": ("or_", "bin", vc.FEATS, False, "crit"),
    "cath": ("cath", "bin", vc.FEATS, False, "crit"), "intub": ("intub", "bin", vc.FEATS, False, "crit")}


def neutral(algo, p):
    """Multiclass: drop binary class-balancing options; cost weights are passed as sample weights instead."""
    p = dict(p); key = {"logreg": "class_weight", "random_forest": "class_weight", "xgboost": "weighted",
                        "lightgbm": "is_unbalance", "catboost": "auto_class_weights"}[algo]
    if key in p: p[key] = {"xgboost": False, "lightgbm": False, "catboost": "None"}.get(algo, None)
    return p


def make(algo, p, seed, pw, multi):
    m = p1.build(algo, neutral(algo, p) if multi else p, seed, pw)
    if multi and algo == "xgboost": m.set_params(eval_metric="mlogloss")
    if multi and algo == "catboost": m.set_params(loss_function="MultiClass")
    return m


def fit(m, algo, X, y, w=None):
    if w is None: return m.fit(X, y)
    return m.fit(X, y, logisticregression__sample_weight=w) if algo == "logreg" else m.fit(X, y, sample_weight=w)


def prob(m, X, multi): P = m.predict_proba(X); return P if multi else P[:, 1]


def tune(algo, X, y, multi, seed, tune_idx):
    """D-66: tuned on Phase 1's TUNING partition only, with the shared Phase-1 tuner (early stopping for boosted models)."""
    Xs, ys = X[tune_idx], y[tune_idx]
    folds = [p1.impute_pair(Xs[a], Xs[b], seed)[:2] + (ys[a], ys[b]) for a, b in StratifiedKFold(TUNE_K, shuffle=True, random_state=seed).split(Xs, ys)]
    pw = float((ys == 0).sum() / max(1, ys.sum())) if not multi else 1.0
    bp, st = p1.tune(algo, folds, seed, pw, N_TRIALS, multi=multi, make=lambda p, sd: make(algo, p, sd, pw, multi),
                     weight=(lambda yy: SEV_W[yy]) if multi else None)
    return bp, st.trials_dataframe()


def threshold_for_sensitivity(pos_scores, s):
    v = np.sort(np.asarray(pos_scores)); i = int(np.floor((1 - s) * len(v))); t = v[min(i, len(v) - 1)]
    assert (v >= t).mean() >= s - 1e-9; return float(t)


def export_checkpoints(m, algo, path, n_rounds):
    """Explicit boosting checkpoints every CKPT rounds (D-36). Non-boosting winners store the full model only."""
    os.makedirs(path, exist_ok=True); done = []
    for k in range(CKPT, n_rounds + 1, CKPT):
        if algo == "xgboost": m.get_booster()[0:k].save_model(f"{path}/round_{k:04d}.ubj")
        elif algo == "lightgbm": m.booster_.save_model(f"{path}/round_{k:04d}.txt", num_iteration=k)
        elif algo == "catboost":
            c = m.copy(); c.shrink(ntree_end=k); c.save_model(f"{path}/round_{k:04d}.cbm")
        else: break
        done.append(k)
    return done


def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--phase1", default="results/v3_phase1"); a = ap.parse_args()
    t0 = time.time(); os.makedirs(REG, exist_ok=True); os.makedirs(RES, exist_ok=True)
    import runlog; runlog.start(os.path.join(RES, 'run.log'))   # self-logging: run with a plain command, no pipe
    W = json.load(open(f"{a.phase1}/winner.json")); best = json.load(open(f"{a.phase1}/best_params.json")); algo = W["winner"]
    if SMOKE and os.environ.get("FORCE_WINNER"):   # smoke-only: exercise every algorithm path
        algo = os.environ["FORCE_WINNER"]; W = dict(W, winner=algo, params=best[algo])
    D, flow = vc.load(vc.DEV_YEARS)
    p1c = json.load(open(f"{a.phase1}/cohort_phase1.json"))["flow"]
    assert (p1c["analysed"], p1c["critical_events"]) == (flow["analysed"], flow["critical_events"]), \
        f"Cohort differs from Phase 1: {p1c} vs {flow} (re-run Phase 1 with the current outcome definition)"
    if SMOKE: D = D.sample(12000, random_state=SEED).reset_index(drop=True)
    part = np.load(f"{a.phase1}/partition.npz")   # D-66: same tuning partition as Phase 1; row order must be identical
    assert np.array_equal(D.crit.values, part["y_all"]), "Development rows differ from Phase 1 (order or content); partition cannot be reused"
    tune_idx = part["tune_idx"]
    print(f"winner: {algo} | development n={len(D)} | critical={int(D.crit.sum())} | cohort check vs Phase 1: OK", flush=True)

    params = {"crit": W["params"]}; tuning = {}
    for name, (tgt, kind, feats, tuned, src) in OUT.items():
        if tuned:
            ts = time.time(); params[name], tdf = tune(algo, D[feats].values.astype(float), D[tgt].values, kind == "multi", SEED, tune_idx)
            tdf.to_csv(f"{RES}/tuning_{name}.csv", index=False); tuning[name] = round(time.time() - ts)
            print(f"[tune] {name}: {params[name]} ({tuning[name]} s)", flush=True)
    for name, (_, _, _, tuned, src) in OUT.items():
        if not tuned: params.setdefault(name, params[src] if src != "phase1" else W["params"])

    X_all = {f: D[f].values.astype(float) for f in set(sum([list(v[2]) for v in OUT.values()], []))}
    imp = IterativeImputer(max_iter=10, random_state=SEED).fit(D[vc.NUM].values.astype(float)); joblib.dump(imp, f"{REG}/dev_imputer.joblib", compress=3)
    finals, thresholds, devsum, dev_oof = {}, {}, {}, {}
    for name, (tgt, kind, feats, _, _) in OUT.items():
        multi = kind == "multi"; X = np.column_stack([X_all[f] for f in feats]); y = D[tgt].values
        if not multi and y.sum() < 10: print(f"[skip] {name}: only {int(y.sum())} events in this sample", flush=True); continue
        pw = float((y == 0).sum() / max(1, y.sum())) if not multi else 1.0
        call = list(feats) == list(vc.FEATS_CALL); avg_seeds = SEEDS if name in ("crit", "crit_call") else SEEDS[:1]   # D-77 / M13
        oofs = []
        for sd in avg_seeds:   # cross-fitted out-of-fold scores; for crit models averaged over the 5 seeds = same score type as the final model
            oo = np.zeros((len(y), 4)) if multi else np.zeros(len(y))
            for tr, va in StratifiedKFold(K, shuffle=True, random_state=sd).split(X, y):
                Xa, Xb = (X[tr], X[va]) if call else p1.impute_pair(X[tr], X[va], sd)[:2]
                m = fit(make(algo, params[name], sd, pw, multi), algo, Xa, y[tr], SEV_W[y[tr]] if multi else None); oo[va] = prob(m, Xb, multi)
            oofs.append(oo)
        oof = np.mean(oofs, axis=0)
        Z = np.array(X, copy=True)
        if not call: Z[:, :len(vc.NUM)] = imp.transform(X[:, :len(vc.NUM)])
        md = f"{REG}/{name}"; os.makedirs(md, exist_ok=True); models = []
        for si, seed in enumerate(SEEDS):
            m = fit(make(algo, params[name], seed, pw, multi), algo, Z, y, SEV_W[y] if multi else None); models.append(m)
            p1.save_model(m, algo, f"{md}/seed{si}")
            if name == "crit" and algo in ("xgboost", "lightgbm", "catboost"):
                n_rounds = (m.get_booster().num_boosted_rounds() if algo == "xgboost" else m.booster_.current_iteration() if algo == "lightgbm"
                            else m.tree_count_)   # rounds actually trained (not the requested number)
                export_checkpoints(m, algo, f"{md}/checkpoints_seed{si}", n_rounds)
            if algo == "xgboost": m.set_params(device="cpu")   # portable prediction (GPU-trained weights unchanged; as D-34)
        cal = None if multi else IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(oof, y)
        fm = v3_final.FinalModel(algo, feats, [] if call else vc.NUM, None if call else imp, models, cal, n_classes=4 if multi else 2,
                                 meta={"outcome": name, "target": tgt, "params": params[name], "seeds": SEEDS, "development": "NHAMCS 2011-2018"})
        joblib.dump(fm, f"{md}/final_model.joblib", compress=3); finals[name] = f"{name}/final_model.joblib"
        np.save(f"{md}/oof_seed0.npy", oof); np.save(f"{md}/y_dev.npy", y)   # D-72/D-77: OOF (5-seed average for crit, crit_call) + outcome
        dev_oof[name] = oof if multi else (cal.predict(oof) if cal is not None else oof)
        if multi:
            pred = oof.argmax(1); devsum[name] = {"oof_accuracy": float((pred == y).mean()), "oof_logloss": float(log_loss(y, oof, labels=range(4)))}
        else:
            pc = cal.predict(oof); devsum[name] = {"oof_auroc": float(roc_auc_score(y, oof)), "oof_auprc": float(average_precision_score(y, oof)),
                                                   "oof_brier_raw": float(brier_score_loss(y, oof)), "oof_brier_recal": float(brier_score_loss(y, pc)), "events": int(y.sum())}
            for s, tag in {"crit": ((0.90, "t90"), (0.95, "t95"), (0.962, "t962")), "crit_call": ((0.90, "t90"), (0.95, "t95")),
                           "icu": ((0.90, "t90"),), "cath": ((0.90, "t90"),)}.get(name, ()):   # D-77: M11 (ATP-matched), M23 (capability), M1 (call model)
                t = threshold_for_sensitivity(pc[y == 1], s); thresholds[f"{name}_{tag}"] = t
                devsum[name][tag] = {"threshold": t, "dev_sensitivity": float((pc[y == 1] >= t).mean()), "dev_specificity": float((pc[y == 0] < t).mean())}
        print(f"[fit] {name}: {len(models)} seed models saved ({(time.time() - t0) / 60:.1f} min)", flush=True)

    import sklearn, xgboost, lightgbm, catboost
    cfg = {"frozen": True, "frozen_at": time.strftime("%Y-%m-%d %H:%M:%S"), "smoke_test": bool(SMOKE), "winner": algo,
           "phase1_winner_rule": W.get("rule_applied"), "params": params, "features": {k: list(v[2]) for k, v in OUT.items()},
           "outcomes": {"crit": "ICU (ADMIT=1) | ED death | in-hospital death (HDSTAT=2) | intubation | CPR (D-46)", "sev": "IMMEDR 1 critical, 2 high, 3 medium, 4-5 low",
                        "admit": "ADMITHOS=1", "icu": "ADMIT=1", "or_": "ADMIT=3", "cath": "ADMIT=5", "intub": "ENDOINT=1"},
           "thresholds": thresholds, "als_rule": "ALS if calibrated P(crit) >= crit_t95 OR argmax severity in {high, critical}; else BLS",
           "recalibration": "isotonic on 5-fold OOF (seed 0) of development data; final model = mean of seed models refit on all development data (D-47)",
           "seeds": SEEDS, "development_flow": flow, "dev_oof_summary": devsum, "tuning_seconds": tuning,
           "final_models": {k: {"file": v, "sha256": sha(f"{REG}/{v}")} for k, v in finals.items()},
           "dev_imputer_sha256": sha(f"{REG}/dev_imputer.joblib"),
           "versions": {"python": sys.version.split()[0], "sklearn": sklearn.__version__, "xgboost": xgboost.__version__, "lightgbm": lightgbm.__version__,
                        "catboost": catboost.__version__, "numpy": np.__version__, "pandas": pd.__version__}, "platform": platform.platform(),
           "data_sha256": {os.path.basename(f): sha(f) for f in sorted(__import__("glob").glob("data/NHAMCS-ED/extracted/*.dta")) if vc.year_of(f) in vc.DEV_YEARS}}
    # D-77 / M2: development out-of-fold predictions (never in-sample) for the Paper-2 patient pool; row order = vc.load(DEV_YEARS)
    oo = pd.DataFrame({"year": D.year.values, "crit": D.crit.values, **{f"oof_{k}": v for k, v in dev_oof.items() if np.ndim(v) == 1}})
    if "sev" in dev_oof: oo["oof_sev_class"] = np.asarray(dev_oof["sev"]).argmax(1)
    oo.to_csv(f"{REG}/dev_oof_predictions.csv.gz", index=False)
    cfg["dev_oof_predictions"] = {"file": "dev_oof_predictions.csv.gz", "sha256": sha(f"{REG}/dev_oof_predictions.csv.gz")}
    json.dump(cfg, open(f"{REG}/config_v3.json", "w"), indent=1); json.dump(cfg, open(f"{RES}/config_v3_copy.json", "w"), indent=1)
    files = {os.path.relpath(os.path.join(dp, f), REG).replace("\\", "/"): sha(os.path.join(dp, f)) for dp, _, fs in os.walk(REG) for f in fs}
    json.dump({"version": "v3-final", "sha256": files}, open(f"{REG}/MANIFEST.json", "w"), indent=1)
    for dp, _, fs in os.walk(REG):
        for f in fs: os.chmod(os.path.join(dp, f), stat.S_IREAD)
    print(f"\nFROZEN config -> {REG}/config_v3.json | {len(files)} files | {(time.time() - t0) / 60:.1f} min")
    if not SMOKE: print(json.dumps({k: devsum[k] for k in devsum}, indent=1))


if __name__ == "__main__":
    main()
