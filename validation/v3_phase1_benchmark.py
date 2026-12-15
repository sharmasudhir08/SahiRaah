"""
v3 PHASE 1: empirical comparison of 5 classifiers x 5 seeds on NHAMCS DEVELOPMENT years only (2011-2018).
Plan: validation/V3_PLAN.md section 6 (PI instruction 2026-11-27). Only the WINNER goes to Phase 2.

  Classifiers : logistic regression (L2, spline vitals) | random forest | XGBoost (GPU) | LightGBM | CatBoost (GPU)
  Outcome     : CRITICAL OUTCOME = ICU admission (ADMIT=1) or death in ED or in-hospital death (HDSTAT=2, D-46) or intubation or CPR
  Inputs      : age, sex, HR, SBP, RR, SpO2, temperature + 21 complaint groups (pre-hospital information only)
  Partition   : (D-66) development visits split ONCE, stratified on the outcome: 30% TUNING partition (tuning + learning curves only)
                and 70% COMPARISON partition (5x5 CV, winner, significance tests only). No visit is used for both.
  Protocol    : (1) Optuna tuning per classifier on the tuning partition (40 trials, 3-fold CV, maximise AUROC); boosted models
                    choose their number of rounds by early stopping on the validation fold's AUROC (max 5000, patience 200);
                    random forest uses 500 trees (D-66)
                (2) learning curves of the tuned classifiers on the tuning partition (training size; boosting rounds)
                (3) 5 seeds x 5-fold stratified CV on the comparison partition -> out-of-fold AUROC/AUPRC/Brier + threshold metrics
  Winner rule : highest mean OOF AUROC over seeds; if top-2 within 0.005 -> higher AUPRC; if also within 0.005 -> (D-35)
                simpler/faster (LR > LightGBM > XGBoost > CatBoost > RF). Pairwise Nadeau-Bengio corrected t-test, Holm.
  TEST LOCK   : files for 2019-2022 are NEVER opened by this script.

FULL RUN (PowerShell, project folder):
    $env:PYTHONIOENCODING="utf-8"; .\\.venv\\Scripts\\python.exe validation\\v3_phase1_benchmark.py
SMOKE TEST:  $env:SMOKE_DIR="C:\\temp\\p1_smoke"; .\\.venv\\Scripts\\python.exe validation\\v3_phase1_benchmark.py; Remove-Item Env:SMOKE_DIR
"""
import os, sys, re, glob, json, time, hashlib, platform, warnings, subprocess
import numpy as np, pandas as pd, joblib
from scipy import stats
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss
from sklearn.experimental import enable_iterative_imputer  # noqa: F401
from sklearn.impute import IterativeImputer
from sklearn.pipeline import make_pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import SplineTransformer, StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
import xgboost as xgb, lightgbm as lgb, catboost as cb, optuna

sys.path.insert(0, os.path.abspath("validation")); import complaint_groups as cg
warnings.filterwarnings("ignore"); optuna.logging.set_verbosity(optuna.logging.WARNING)

SEED = 20261127; SEEDS = [SEED + i for i in range(5)]; K = 5; N_TRIALS = 40; TUNE_FRAC = 0.30; TUNE_K = 3   # D-66
MAX_ROUNDS, PATIENCE, RF_TREES = 5000, 200, 500                                                          # D-66
LC_FRACS = [0.1, 0.2, 0.4, 0.6, 0.8, 1.0]                                                                 # learning curves (D-66)
DEV_YEARS = set(range(2011, 2019))
STAMP = time.strftime("%Y%m%d-%H%M%S"); REG = f"models/registry/v3_phase1_{STAMP}"; RES = "results/v3_phase1"
SMOKE = bool(os.environ.get("SMOKE_DIR"))
if SMOKE:
    SEEDS, K, N_TRIALS, LC_FRACS = SEEDS[:1], 2, 1, [0.5, 1.0]   # PI 2026-11-27: one seed, minimal training is enough for a pipeline check
    REG = os.path.join(os.environ["SMOKE_DIR"], "registry"); RES = os.path.join(os.environ["SMOKE_DIR"], "results")
NUM = ["age", "hr", "sbp", "rr", "spo2", "temp_c"]; FEATS = NUM + ["female"] + [f"cc_{g}" for g in cg.GROUPS]
LIMITS = {"age": (0, 120), "hr": (20, 250), "sbp": (40, 300), "rr": (4, 80), "spo2": (50, 100), "temp_c": (30, 44)}
ALGOS = ["logreg", "random_forest", "xgboost", "lightgbm", "catboost"]
SIMPLICITY = ["logreg", "lightgbm", "xgboost", "catboost", "random_forest"]
NCPU = max(1, (os.cpu_count() or 4) - 2)

# ------------------------------------------------------------------ cohort (development years only)
def year_of(f): return int(re.search(r"20\d\d", os.path.basename(f)).group())

def load_dev():
    files = [f for f in glob.glob("data/NHAMCS-ED/extracted/*.dta") if year_of(f) in DEV_YEARS]   # TEST LOCK
    lab, out, flow = {}, [], {"triaged_1_5": 0, "excluded_left_unseen_or_AMA": 0}
    for f in sorted(files, key=year_of):
        r = pd.io.stata.StataReader(f); vl = r.value_labels(); fmt = dict(zip(r._varlist, r._lbllist)); have = set(r.variable_labels())
        if fmt.get("RFV1") in vl: [lab.setdefault(int(k), t) for k, t in vl[fmt["RFV1"]].items() if int(k) > 0]
        left = [c for c in ["LEFTBTRI", "LEFTATRI", "LWBS", "LBTC", "LEFTAMA"] if c in have]
        d = pd.read_stata(f, columns=["AGE", "SEX", "IMMEDR", "TEMPF", "PULSE", "RESPR", "BPSYS", "POPCT", "RFV1", "ADMIT", "DIEDED", "ENDOINT", "CPR", "HDSTAT"] + left, convert_categoricals=False)
        d = d[d.IMMEDR.between(1, 5)]; flow["triaged_1_5"] += len(d)
        gone = d[left].eq(1).any(axis=1) if left else pd.Series(False, index=d.index); flow["excluded_left_unseen_or_AMA"] += int(gone.sum()); d = d[~gone]
        neg = lambda s: s.where(s >= 0).astype(float)
        e = pd.DataFrame({"year": year_of(f), "age": neg(d.AGE), "female": (d.SEX == 1).astype(float), "hr": neg(d.PULSE).where(d.PULSE != 998),
                          "sbp": neg(d.BPSYS), "rr": neg(d.RESPR), "spo2": neg(d.POPCT), "temp_c": (neg(d.TEMPF) / 10 - 32) * 5 / 9,
                          "rfv1": d.RFV1.astype(int),
                          "crit": ((d.ADMIT == 1) | (d.DIEDED == 1) | (d.HDSTAT == 2) | (d.ENDOINT == 1) | (d.CPR == 1)).astype(int)})   # D-46: + in-hospital death
        out.append(e)
    D = pd.concat(out, ignore_index=True)
    for c, (lo, hi) in LIMITS.items(): D[c] = D[c].where(D[c].between(lo, hi))
    D["group"] = D.rfv1.map(lambda c: cg.group_of(lab.get(c, "")) if c > 0 else "other")
    for g in cg.GROUPS: D[f"cc_{g}"] = (D.group == g).astype(float)
    flow["analysed"] = len(D); flow["critical_events"] = int(D.crit.sum())
    assert D.year.max() <= 2018, "TEST LOCK VIOLATED"
    return D, flow

# ------------------------------------------------------------------ classifiers
def spaces(trial, a):
    if a == "logreg": return dict(C=trial.suggest_float("C", 1e-4, 10, log=True), class_weight=trial.suggest_categorical("class_weight", [None, "balanced"]), n_knots=trial.suggest_int("n_knots", 3, 7))
    if a == "random_forest": return dict(max_depth=trial.suggest_int("max_depth", 6, 20),
                                        min_samples_leaf=trial.suggest_int("min_samples_leaf", 5, 200, log=True), max_features=trial.suggest_float("max_features", .2, .7),
                                        class_weight=trial.suggest_categorical("class_weight", [None, "balanced_subsample"]))
    if a == "xgboost": return dict(learning_rate=trial.suggest_float("learning_rate", .01, .2, log=True),
                                  max_depth=trial.suggest_int("max_depth", 3, 8), min_child_weight=trial.suggest_float("min_child_weight", 1, 50, log=True),
                                  subsample=trial.suggest_float("subsample", .6, 1), colsample_bytree=trial.suggest_float("colsample_bytree", .5, 1),
                                  reg_lambda=trial.suggest_float("reg_lambda", .1, 10, log=True), weighted=trial.suggest_categorical("weighted", [False, True]))
    if a == "lightgbm": return dict(learning_rate=trial.suggest_float("learning_rate", .01, .2, log=True),
                                   num_leaves=trial.suggest_int("num_leaves", 15, 127, log=True), min_child_samples=trial.suggest_int("min_child_samples", 10, 300, log=True),
                                   subsample=trial.suggest_float("subsample", .6, 1), colsample_bytree=trial.suggest_float("colsample_bytree", .5, 1),
                                   reg_lambda=trial.suggest_float("reg_lambda", .1, 10, log=True), is_unbalance=trial.suggest_categorical("is_unbalance", [False, True]))
    if a == "catboost": return dict(learning_rate=trial.suggest_float("learning_rate", .01, .2, log=True),
                                   depth=trial.suggest_int("depth", 4, 8), l2_leaf_reg=trial.suggest_float("l2_leaf_reg", 1, 10, log=True),
                                   auto_class_weights=trial.suggest_categorical("auto_class_weights", ["None", "Balanced"]))

SMOKE_CAP = bool(os.environ.get("SMOKE_DIR") or os.environ.get("TITCO_SMOKE_DIR"))   # smoke runs: at most 50 trees / boosting rounds

BOOST = ("xgboost", "lightgbm", "catboost"); ROUND_KEY = {"xgboost": "n_estimators", "lightgbm": "n_estimators", "catboost": "iterations"}

def build(a, p, seed, pos_weight):
    p = dict(p)
    if a in BOOST: p.setdefault(ROUND_KEY[a], MAX_ROUNDS)          # tuning: upper bound, early stopping decides (D-66)
    if a == "random_forest": p.setdefault("n_estimators", RF_TREES)
    if SMOKE_CAP: p = {k: (min(v, 50) if k in ("n_estimators", "iterations") else v) for k, v in p.items()}
    if a == "logreg":
        ct = ColumnTransformer([("spl", SplineTransformer(n_knots=p.pop("n_knots"), degree=3), list(range(len(NUM))))], remainder="passthrough")
        return make_pipeline(ct, StandardScaler(), LogisticRegression(max_iter=3000, random_state=seed, **p))
    if a == "random_forest": return RandomForestClassifier(**p, n_jobs=NCPU, random_state=seed)
    if a == "xgboost":
        w = p.pop("weighted"); return xgb.XGBClassifier(**p, scale_pos_weight=pos_weight if w else 1.0, tree_method="hist", device="cuda", eval_metric="logloss", random_state=seed)
    if a == "lightgbm":
        return lgb.LGBMClassifier(**p, subsample_freq=1, n_jobs=NCPU, random_state=seed, verbose=-1)
    if a == "catboost":
        acw = p.pop("auto_class_weights"); return cb.CatBoostClassifier(**p, auto_class_weights=None if acw == "None" else acw, task_type="GPU", devices="0", random_seed=seed, verbose=0)

def fit_es(m, a, Xa, ya, Xb, yb, w=None, metric="auc"):
    """D-66: fit; boosted models stop early on the VALIDATION fold (metric "auc" for binary, "mlogloss" for multiclass,
    patience PATIENCE). Returns (model, rounds used); rounds is None for non-boosted models. Validation data are never trained on."""
    kw = {} if w is None else ({"logisticregression__sample_weight": w} if a == "logreg" else {"sample_weight": w})
    if a == "xgboost":
        m.set_params(early_stopping_rounds=PATIENCE, eval_metric="auc" if metric == "auc" else "mlogloss")
        m.fit(Xa, ya, eval_set=[(Xb, yb)], verbose=False, **kw); return m, int(m.best_iteration) + 1
    if a == "lightgbm":
        m.set_params(metric="auc" if metric == "auc" else "multi_logloss")
        m.fit(Xa, ya, eval_set=[(Xb, yb)], callbacks=[lgb.early_stopping(PATIENCE, verbose=False)], **kw)
        return m, int(m.best_iteration_ or m.n_estimators)
    if a == "catboost":
        m.set_params(eval_metric="AUC" if metric == "auc" else "MultiClass", metric_period=1)
        m.fit(Xa, ya, eval_set=(Xb, yb), early_stopping_rounds=PATIENCE, use_best_model=True, **kw); return m, int(m.get_best_iteration()) + 1
    return m.fit(Xa, ya, **kw), None

def tune(a, folds, seed, pw, n_trials, storage=None, multi=False, make=None, weight=None, name=None):
    """D-66: Optuna TPE on pre-imputed folds of the TUNING partition. Returns (best params with the number of rounds fixed
    to the mean early-stopping round of the best trial's folds, study). Used by Phase 1, Phase 2 and TITCO updating."""
    make = make or (lambda p, sd: build(a, p, sd, pw))
    def objective(trial):
        p = spaces(trial, a); sc, rounds = [], []
        for Xa, Xb, ya, yb in folds:
            m, r = fit_es(make(p, seed), a, Xa, ya, Xb, yb, None if weight is None else weight(ya), "mlogloss" if multi else "auc")
            P = m.predict_proba(Xb)
            from sklearn.metrics import log_loss
            sc.append(-log_loss(yb, P, labels=range(P.shape[1])) if multi else roc_auc_score(yb, P[:, 1])); rounds.append(r)
        if rounds[0] is not None: trial.set_user_attr("rounds", [int(x) for x in rounds])
        return float(np.mean(sc))
    st = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed), study_name=name or a, storage=storage)
    st.optimize(objective, n_trials=n_trials)
    bp = dict(st.best_params)
    if a in BOOST: bp[ROUND_KEY[a]] = max(1, int(round(np.mean(st.best_trial.user_attrs["rounds"]))))
    if a == "random_forest": bp["n_estimators"] = RF_TREES
    return bp, st

def learning_curves(a, bp, folds, seed, pw, fracs):
    """D-66: tuning partition only. (i) validation/train AUROC vs training size with the tuned settings; (ii) boosted models:
    validation AUROC per round up to 2x the tuned rounds (+200), to show whether the chosen round count is on the plateau."""
    size, rnd = [], []
    for fi, (Xa, Xb, ya, yb) in enumerate(folds):
        for fr in fracs:
            if fr >= 1: idx = np.arange(len(ya))
            else:   # stratified random subsample of the fold's training part
                rng_ = np.random.default_rng(seed + fi); idx = np.sort(np.concatenate([rng_.choice(np.flatnonzero(ya == c), max(1, int(round(fr * (ya == c).sum()))), replace=False) for c in (0, 1)]))
            m = build(a, bp, seed, pw).fit(Xa[idx], ya[idx])
            size.append(dict(algo=a, fold=fi, frac=fr, n_train=int(len(idx)), events_train=int(ya[idx].sum()),
                             train_auroc=roc_auc_score(ya[idx], m.predict_proba(Xa[idx])[:, 1]), val_auroc=roc_auc_score(yb, m.predict_proba(Xb)[:, 1])))
        if a in BOOST:
            n = 2 * bp[ROUND_KEY[a]] + 200; q = dict(bp, **{ROUND_KEY[a]: n}); m = build(a, q, seed, pw)
            if a == "xgboost":
                m.set_params(eval_metric="auc"); m.fit(Xa, ya, eval_set=[(Xb, yb)], verbose=False); v = m.evals_result()["validation_0"]["auc"]
            elif a == "lightgbm":
                m.set_params(metric="auc"); m.fit(Xa, ya, eval_set=[(Xb, yb)]); v = m.evals_result_["valid_0"]["auc"]
            else:
                m.set_params(eval_metric="AUC", metric_period=1, use_best_model=False); m.fit(Xa, ya, eval_set=(Xb, yb)); v = m.get_evals_result()["validation"]["AUC"]
            rnd += [dict(algo=a, fold=fi, round=i + 1, val_auroc=float(x)) for i, x in enumerate(v)]
    return size, rnd

def save_model(m, a, path):
    if a == "xgboost": m.get_booster().save_model(path + ".ubj")
    elif a == "catboost": m.save_model(path + ".cbm")
    elif a == "lightgbm": m.booster_.save_model(path + ".txt")
    else: joblib.dump(m, path + ".joblib", compress=3)
    if a == "logreg":   # D-60: trained weights also exported in plain text (spline knots + scaler stay in the .joblib pipeline)
        lr_ = m[-1]; json.dump({"coef": lr_.coef_.ravel().tolist(), "intercept": float(lr_.intercept_[0]), "C": float(lr_.C),
                                "scaler_mean": m[-2].mean_.tolist(), "scaler_scale": m[-2].scale_.tolist()}, open(path + "_weights.json", "w"))

# ---- threshold metrics (PI 2026-11-27, D-61): accuracy, precision, recall (sensitivity), specificity, F1
def thr_at_sens(yv, pv, sens=0.95):
    s = np.sort(pv[yv == 1]); return float(s[int(np.floor((1 - sens) * len(s)))]) if len(s) else 0.5

def thr_f1(yv, pv):
    from sklearn.metrics import precision_recall_curve
    pr, rc, th = precision_recall_curve(yv, pv); f = 2 * pr[:-1] * rc[:-1] / np.clip(pr[:-1] + rc[:-1], 1e-12, None); return float(th[int(np.nanargmax(f))])

def cls_metrics(yv, pv, t):
    pos = pv >= t; tp = int((pos & (yv == 1)).sum()); fp = int((pos & (yv == 0)).sum()); fn = int((~pos & (yv == 1)).sum()); tn = int((~pos & (yv == 0)).sum())
    pr = tp / (tp + fp) if tp + fp else 0.0; rc = tp / (tp + fn) if tp + fn else 0.0
    return dict(accuracy=(tp + tn) / len(yv), precision=pr, recall=rc, specificity=tn / (tn + fp) if tn + fp else 0.0, f1=2 * pr * rc / (pr + rc) if pr + rc else 0.0)

def impute_pair(Xtr, Xva, seed):
    imp = IterativeImputer(max_iter=10, random_state=seed).fit(Xtr[:, :len(NUM)])
    f = lambda X: np.hstack([imp.transform(X[:, :len(NUM)]), X[:, len(NUM):]]); return f(Xtr), f(Xva), imp

def nb_corrected_t(d, n_tr, n_te):
    """Nadeau & Bengio (2003) corrected resampled t-test on paired fold differences."""
    d = np.asarray(d); J = len(d); v = d.var(ddof=1) * (1 / J + n_te / n_tr)
    t = d.mean() / np.sqrt(v) if v > 0 else np.inf; return float(t), float(2 * stats.t.sf(abs(t), J - 1))

def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()

# ------------------------------------------------------------------ main
def main():
    t0 = time.time(); os.makedirs(REG, exist_ok=True); os.makedirs(RES, exist_ok=True)
    import runlog; runlog.start(os.path.join(RES, 'run.log'))   # self-logging: run with a plain command, no pipe
    gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip()
    print(f"GPU: {gpu or 'none'} | XGBoost & CatBoost on GPU; LR, RF, LightGBM on CPU ({NCPU} threads)", flush=True)
    D, flow = load_dev()
    if SMOKE: D = D.sample(12000, random_state=SEED).reset_index(drop=True)
    X_all, y_all = D[FEATS].values.astype(float), D.crit.values
    print(f"development 2011-2018: {flow} | used n={len(y_all)} events={int(y_all.sum())} ({y_all.mean():.2%})", flush=True)
    # D-66: one fixed, stratified split of the development data; saved so Phase 2 and TITCO updating reuse it
    from sklearn.model_selection import train_test_split
    tune_idx, comp_idx = train_test_split(np.arange(len(y_all)), train_size=TUNE_FRAC, stratify=y_all, random_state=SEED)
    tune_idx, comp_idx = np.sort(tune_idx), np.sort(comp_idx)
    np.savez_compressed(f"{RES}/partition.npz", tune_idx=tune_idx, comp_idx=comp_idx, y_all=y_all, seed=SEED, tune_frac=TUNE_FRAC)
    X, y = X_all[comp_idx], y_all[comp_idx]; pw = float((y == 0).sum() / max(1, y.sum()))       # COMPARISON partition
    Xt, yt = X_all[tune_idx], y_all[tune_idx]; pwt = float((yt == 0).sum() / max(1, yt.sum()))   # TUNING partition
    print(f"partition (D-66): tuning n={len(yt)} events={int(yt.sum())} | comparison n={len(y)} events={int(y.sum())} | overlap 0", flush=True)
    assert len(np.intersect1d(tune_idx, comp_idx)) == 0
    json.dump({"flow": flow, "n_used": len(y_all), "events": int(y_all.sum()), "partition": {"tuning_n": int(len(yt)), "tuning_events": int(yt.sum()),
               "comparison_n": int(len(y)), "comparison_events": int(y.sum()), "tune_frac": TUNE_FRAC, "seed": SEED}, "complaint_groups": D.group.value_counts().to_dict(),
               "missing_rate": D[NUM].isna().mean().round(4).to_dict()}, open(f"{RES}/cohort_phase1.json", "w"), indent=1)

    # (1) TUNING on the tuning partition only; same imputed folds for every classifier (fair comparison)
    tfolds = [impute_pair(Xt[a], Xt[b], SEED)[:2] + (yt[a], yt[b]) for a, b in StratifiedKFold(TUNE_K, shuffle=True, random_state=SEED).split(Xt, yt)]
    best = {}
    for a in ALGOS:
        ts = time.time()
        best[a], st = tune(a, tfolds, SEED, pwt, N_TRIALS, storage=f"sqlite:///{os.path.abspath(REG)}/optuna_{a}.db".replace("\\", "/"))
        st.trials_dataframe().to_csv(f"{RES}/tuning_{a}.csv", index=False)
        print(f"[tune] {a:14s} best AUROC {st.best_value:.4f}  ({time.time() - ts:.0f}s)  {best[a]}", flush=True)
    json.dump(best, open(f"{RES}/best_params.json", "w"), indent=1)

    # (2) LEARNING CURVES on the tuning partition (D-66; PI requirement) -- diagnostic, reported in the supplement
    LS, LR_ = [], []
    for a in ALGOS:
        ts = time.time(); s_, r_ = learning_curves(a, best[a], tfolds, SEED, pwt, LC_FRACS); LS += s_; LR_ += r_
        print(f"[learning curve] {a:14s} ({time.time() - ts:.0f}s)", flush=True)
    LSd = pd.DataFrame(LS); LSd.to_csv(f"{RES}/learning_curve_size.csv", index=False); LRd = pd.DataFrame(LR_); LRd.to_csv(f"{RES}/learning_curve_rounds.csv.gz", index=False)

    # (2) 5 seeds x K-fold CV on ALL development visits
    rows, oof = [], {a: np.zeros((len(SEEDS), len(y))) for a in ALGOS}; fid = np.full((len(SEEDS), len(y)), -1)
    for si, seed in enumerate(SEEDS):
        for fi, (tr, va) in enumerate(StratifiedKFold(K, shuffle=True, random_state=seed).split(X, y)):
            fid[si, va] = fi; Xa, Xb, imp = impute_pair(X[tr], X[va], seed); fd = f"{REG}/folds/seed{si}_fold{fi}"; os.makedirs(fd, exist_ok=True)
            joblib.dump(imp, f"{fd}/imputer.joblib", compress=3)
            for a in ALGOS:
                ts = time.time(); m = build(a, best[a], seed, pw).fit(Xa, y[tr]); fit_s = time.time() - ts
                p = m.predict_proba(Xb)[:, 1]; oof[a][si, va] = p; save_model(m, a, f"{fd}/{a}")
                rows.append(dict(seed=si, fold=fi, algo=a, auroc=roc_auc_score(y[va], p), auprc=average_precision_score(y[va], p), brier=brier_score_loss(y[va], p), fit_s=fit_s))
            print(f"[cv] seed {si + 1}/{len(SEEDS)} fold {fi + 1}/{K}: " + "  ".join(f"{r['algo']} {r['auroc']:.4f}" for r in rows[-len(ALGOS):]) + f"  ({(time.time() - t0) / 60:.1f} min)", flush=True)
    F = pd.DataFrame(rows)
    # D-61 (PI 2026-11-27): accuracy, precision, recall, specificity, F1 per fold. Thresholds are CROSS-FITTED: fixed on the
    # out-of-fold predictions of the OTHER folds of the same seed, so the fold being scored never chooses its own threshold.
    #   t95   = threshold giving 95% sensitivity (the pre-specified clinical operating point, V3_PLAN section 6a)
    #   f1opt = threshold maximising F1
    extra = []
    for a in ALGOS:
        for si in range(len(SEEDS)):
            for fi in range(K):
                va = fid[si] == fi; ot = ~va
                for nm, t in (("t95", thr_at_sens(y[ot], oof[a][si, ot])), ("f1opt", thr_f1(y[ot], oof[a][si, ot]))):
                    extra.append(dict(seed=si, fold=fi, algo=a, thr=nm, threshold=t, **cls_metrics(y[va], oof[a][si, va], t)))
    E = pd.DataFrame(extra); E.to_csv(f"{RES}/per_fold_threshold_metrics.csv", index=False)
    Ew = E.pivot_table(index=["seed", "fold", "algo"], columns="thr", values=["threshold", "accuracy", "precision", "recall", "specificity", "f1"])
    Ew.columns = [f"{t}_{m}" for m, t in Ew.columns]; F = F.merge(Ew.reset_index(), on=["seed", "fold", "algo"])
    F.to_csv(f"{RES}/per_fold_scores.csv", index=False)
    S = pd.DataFrame([dict(algo=a, seed=si, auroc=roc_auc_score(y, oof[a][si]), auprc=average_precision_score(y, oof[a][si]), brier=brier_score_loss(y, oof[a][si]))
                      for a in ALGOS for si in range(len(SEEDS))]); S.to_csv(f"{RES}/per_seed_oof_scores.csv", index=False)
    np.savez_compressed(f"{RES}/oof_predictions.npz", y=y, comp_idx=comp_idx, **{a: oof[a] for a in ALGOS})
    summ = S.groupby("algo").agg(auroc_mean=("auroc", "mean"), auroc_sd=("auroc", "std"), auprc_mean=("auprc", "mean"), auprc_sd=("auprc", "std"),
                                 brier_mean=("brier", "mean"), brier_sd=("brier", "std")).join(F.groupby("algo").fit_s.mean().rename("mean_fit_seconds"))
    tcols = [c for c in F.columns if c.startswith(("t95_", "f1opt_"))]
    tm = F.groupby("algo")[tcols].agg(["mean", "std"]); tm.columns = [f"{c}_{st}" for c, st in tm.columns]; summ = summ.join(tm)
    summ = summ.sort_values("auroc_mean", ascending=False)

    # winner rule (pre-specified)
    top = list(summ.index); w = top[0]; rule = "highest mean OOF AUROC"
    if len(top) > 1 and summ.auroc_mean.iloc[0] - summ.auroc_mean.iloc[1] < 0.005:
        # D-35: tie-break on AUPRC (Brier is distorted by class weighting; recalibration happens in Phase 2)
        a1, a2 = top[0], top[1]; b1, b2 = summ.loc[a1, "auprc_mean"], summ.loc[a2, "auprc_mean"]
        if abs(b1 - b2) >= 0.005: w = a1 if b1 > b2 else a2; rule = "AUROC within 0.005 -> higher AUPRC (D-35)"
        else: w = min([a1, a2], key=SIMPLICITY.index); rule = "AUROC within 0.005 and AUPRC within 0.005 -> simpler/faster (D-35)"
    # pairwise corrected t-tests vs winner (paired by seed-fold), Holm
    n_te = len(y) / K; n_tr = len(y) - n_te; tests = []
    for a in ALGOS:
        if a == w: continue
        d = (F[F.algo == w].sort_values(["seed", "fold"]).auroc.values - F[F.algo == a].sort_values(["seed", "fold"]).auroc.values)
        t, p = nb_corrected_t(d, n_tr, n_te); tests.append(dict(winner=w, versus=a, mean_auroc_diff=float(d.mean()), t=t, p_raw=p))
    T = pd.DataFrame(tests).sort_values("p_raw"); m_ = len(T); T["p_holm"] = [min(1, max(p * (m_ - i) for i, p in enumerate(T.p_raw.values[:j + 1]))) for j in range(m_)]
    T.to_csv(f"{RES}/pairwise_tests_vs_winner.csv", index=False); summ.to_csv(f"{RES}/phase1_summary.csv")
    # D-61: ALL 10 classifier pairs, Nadeau-Bengio corrected t-test on the 25 paired seed-fold values, Holm within each metric
    from itertools import combinations
    holm = lambda ps: [min(1.0, max(q * (len(ps) - i) for i, q in enumerate(sorted(ps)[:j + 1]))) for j in range(len(ps))]
    allp = []
    for met in ["auroc", "auprc", "brier", "f1opt_f1", "f1opt_accuracy", "t95_precision", "t95_specificity"]:
        part = []
        for a, b in combinations(ALGOS, 2):
            d = F[F.algo == a].sort_values(["seed", "fold"])[met].values - F[F.algo == b].sort_values(["seed", "fold"])[met].values
            t, pv = nb_corrected_t(d, n_tr, n_te); part.append(dict(metric=met, a=a, b=b, mean_diff_a_minus_b=float(d.mean()), t=t, p_raw=pv))
        P = pd.DataFrame(part).sort_values("p_raw").reset_index(drop=True); P["p_holm"] = holm(list(P.p_raw)); allp.append(P)
    AP = pd.concat(allp, ignore_index=True); AP["significant_holm_0.05"] = AP.p_holm < 0.05; AP.to_csv(f"{RES}/pairwise_tests_all_pairs.csv", index=False)
    A_ = AP[AP.metric == "auroc"]; better = {}
    for a in ALGOS:   # classifiers that `a` beats significantly on AUROC (Holm-adjusted p < 0.05, higher mean)
        better[a] = sorted([r.b if r.a == a else r.a for r in A_.itertuples() if r.p_holm < 0.05 and ((r.a == a and r.mean_diff_a_minus_b > 0) or (r.b == a and r.mean_diff_a_minus_b < 0))])
    sig_best = [a for a in ALGOS if len(better[a]) == len(ALGOS) - 1]
    json.dump({"winner": w, "rule_applied": rule, "params": best[w], "outcome": "critical (ICU|ED death|in-hospital death|intubation|CPR) (D-46)", "features": FEATS,
               "selection_data": "NHAMCS 2011-2018, comparison partition (70%) only; tuning on the separate 30% partition (D-66); test years untouched",
               "seeds": SEEDS, "folds": K,
               "significantly_better_on_auroc": better, "significantly_better_than_all_others": sig_best}, open(f"{RES}/winner.json", "w"), indent=1)

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    plt.figure(figsize=(6.4, 4)); order = list(summ.index)
    plt.boxplot([S[S.algo == a].auroc for a in order], tick_labels=order, showmeans=True); plt.ylabel("Out-of-fold AUROC (per seed)")
    plt.title(f"Phase 1: 5 classifiers x {len(SEEDS)} seeds, critical outcome (NHAMCS 2011-2018)\nwinner: {w}", fontsize=9); plt.xticks(rotation=15)
    plt.tight_layout(); plt.savefig(f"{RES}/fig_phase1_auroc_by_seed.png", dpi=200); plt.close()
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for a, g in LSd.groupby("algo"):
        g = g.groupby("frac").agg(n=("n_train", "mean"), tr=("train_auroc", "mean"), va=("val_auroc", "mean"), sd=("val_auroc", "std")).reset_index()
        ax[0].errorbar(g.n, g.va, yerr=g.sd.fillna(0), marker="o", ms=3, capsize=2, label=a); ax[0].plot(g.n, g.tr, ls=":", lw=.8, color=ax[0].lines[-1].get_color())
    ax[0].set(xscale="log", xlabel="training visits (tuning partition)", ylabel="AUROC (solid: validation; dotted: training)", title="Learning curves: training size"); ax[0].legend(fontsize=7)
    if len(LRd):
        for a, g in LRd.groupby("algo"):
            g = g.groupby("round").val_auroc.mean(); ax[1].plot(g.index, g.values, lw=1, label=f"{a} (tuned {best[a][ROUND_KEY[a]]})")
        ax[1].set(xlabel="boosting round", ylabel="validation AUROC", title="Learning curves: boosting rounds"); ax[1].legend(fontsize=7)
    plt.tight_layout(); plt.savefig(f"{RES}/fig_learning_curves.png", dpi=200); plt.close()

    import sklearn
    meta = {"script": "validation/v3_phase1_benchmark.py", "smoke_test": SMOKE, "registry": REG, "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0)),
            "finished": time.strftime("%Y-%m-%d %H:%M:%S"), "runtime_min": round((time.time() - t0) / 60, 1), "gpu": gpu, "cpu_threads": NCPU,
            "devices": {"xgboost": "cuda", "catboost": "GPU", "lightgbm": "cpu (Windows pip build has no GPU learner)", "random_forest": "cpu", "logreg": "cpu"},
            "versions": {"python": sys.version.split()[0], "xgboost": xgb.__version__, "lightgbm": lgb.__version__, "catboost": cb.__version__, "optuna": optuna.__version__,
                         "sklearn": sklearn.__version__, "numpy": np.__version__, "pandas": pd.__version__}, "platform": platform.platform(),
            "seed": SEED, "seeds": SEEDS, "trials": N_TRIALS, "tune_frac": TUNE_FRAC, "max_rounds": MAX_ROUNDS, "patience": PATIENCE, "rf_trees": RF_TREES, "data_sha256": {os.path.basename(f): sha(f) for f in glob.glob("data/NHAMCS-ED/extracted/*.dta") if year_of(f) in DEV_YEARS},
            "complaint_rules_sha256": sha("validation/complaint_groups.py")}
    json.dump(meta, open(f"{RES}/run_metadata.json", "w"), indent=1)
    files = {os.path.relpath(os.path.join(dp, f), REG).replace("\\", "/"): sha(os.path.join(dp, f)) for dp, _, fs in os.walk(REG) for f in fs}
    json.dump({"version": "v3-phase1", **meta, "sha256": files,
               "checkpoint_note": "Each boosted fold model (.ubj/.cbm/.txt) stores ALL boosting rounds; any intermediate checkpoint is recoverable exactly "
                                  "(XGBoost iteration_range, LightGBM num_iteration, CatBoost ntree_end). Files are set read-only after the run (PI requirement: permanent storage)."},
              open(f"{REG}/MANIFEST.json", "w"), indent=1)
    import stat   # PI requirement 2026-11-27: checkpoints, weights and models kept permanently -> write-protect the registry
    for dp, _, fs in os.walk(REG):
        for f in fs: os.chmod(os.path.join(dp, f), stat.S_IREAD)
    print("\n" + summ.round(4).to_string()); print("\n" + T.round(4).to_string(index=False)); print("\n" + AP.round(4).to_string(index=False))
    print(f"\nsignificantly better on AUROC (Holm 0.05): {better}\nsignificantly better than ALL others: {sig_best or 'none'}")
    print(f"\nWINNER: {w}  ({rule})\nregistry -> {REG} ({len(files)} files)\nresults  -> {RES}\ntotal {(time.time() - t0) / 60:.1f} min")

if __name__ == "__main__":
    main()
