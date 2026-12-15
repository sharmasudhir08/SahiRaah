"""
Paper 1 v2, C1 + C2 (PI approved 2026-12-15): ONE further, post hoc read of NHAMCS 2019-2022.
  C1  join age, ambulance, hospital and component columns to the saved predictions (frozen models, no refit)
  C2  logistic regression with the same inputs, fitted on development data by the same procedure as the final model,
      then applied to the same test visits
The joined columns are saved, so no later analysis needs the raw test files. Refuses to run twice.
SMOKE (development years stand in for the test set; no test file is opened):
  $env:SMOKE_DIR="<scratch>"; .\\.venv\\Scripts\\python.exe validation\\extra_analyses\\p1_test_read2.py
"""
import os, sys, json, time, stat, hashlib, warnings, numpy as np, pandas as pd, joblib
sys.path.insert(0, os.path.abspath("validation"))
import v3_common as vc, v3_final  # noqa: F401
import v3_phase1_benchmark as p1
from sklearn.isotonic import IsotonicRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss
warnings.filterwarnings("ignore")

SMOKE = os.environ.get("SMOKE_DIR")
V3 = "models/registry/v3_final_20261203-191053"
RES = os.path.join(SMOKE, "read2") if SMOKE else "results/paper1_extra/review"
REG = os.path.join(SMOKE, "registry_logreg") if SMOKE else f"models/registry/v3_logreg_review_{time.strftime('%Y%m%d-%H%M%S')}"
B = 200 if SMOKE else 2000
SEEDS = [20261127 + i for i in range(5)]
pct = lambda a: [float(v) for v in np.percentile(a, [2.5, 97.5])]


def rank_order(score, tie):
    o = np.lexsort((-tie, -score)); r = np.empty(len(o), int); r[o] = np.arange(len(o)); return r


def top_k(rank, ix, k):
    """Flag the k best-ranked visits of the (possibly resampled) index set."""
    r = rank[ix]
    if k <= 0: return np.zeros(len(ix), bool)
    return r <= np.partition(r, k - 1)[k - 1]


def fit_logreg(cfg):
    """Same steps as v3_phase2_fit: seed-averaged cross-fitted scores -> isotonic -> threshold; 5 seed models on all development data."""
    D, _ = vc.load({2017, 2018} if SMOKE else vc.DEV_YEARS)
    X = D[vc.FEATS].values.astype(float); y = D.crit.values
    params = json.load(open("results/v3_phase1/best_params.json"))["logreg"]
    oofs = []
    for sd in SEEDS:
        oo = np.zeros(len(y))
        for tr, va in StratifiedKFold(5, shuffle=True, random_state=sd).split(X, y):
            Xa, Xb = p1.impute_pair(X[tr], X[va], sd)[:2]
            m = p1.build("logreg", dict(params), sd, 1.0); m.fit(Xa, y[tr]); oo[va] = m.predict_proba(Xb)[:, 1]
        oofs.append(oo); print(f"[logreg] out-of-fold seed {sd} done", flush=True)
    oof = np.mean(oofs, axis=0)
    imp = joblib.load(f"{V3}/dev_imputer.joblib"); Z = X.copy(); Z[:, :len(vc.NUM)] = imp.transform(X[:, :len(vc.NUM)])
    os.makedirs(REG, exist_ok=True); models = []
    for i, sd in enumerate(SEEDS):
        m = p1.build("logreg", dict(params), sd, 1.0); m.fit(Z, y); models.append(m); p1.save_model(m, "logreg", f"{REG}/seed{i}")
    cal = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(oof, y); pc = cal.predict(oof)
    s = np.sort(pc[y == 1]); t95 = float(s[int(np.floor(0.05 * len(s)))])   # threshold at 95% development sensitivity
    joblib.dump({"calibrator": cal, "t95": t95, "params": params, "features": vc.FEATS, "seeds": SEEDS}, f"{REG}/calibrator.joblib", compress=3)
    files = {f: hashlib.sha256(open(f"{REG}/{f}", "rb").read()).hexdigest() for f in os.listdir(REG)}
    json.dump({"version": "v3-logreg-review", "sha256": files}, open(f"{REG}/MANIFEST.json", "w"), indent=1)
    for f in os.listdir(REG): os.chmod(f"{REG}/{f}", stat.S_IREAD)
    info = {"dev_oof_auroc": float(roc_auc_score(y, oof)), "t95": t95, "dev_sensitivity": float((pc[y == 1] >= t95).mean()),
            "dev_flag_share": float((pc >= t95).mean()), "registry": REG}
    def predict(T):
        Xt = T[vc.FEATS].values.astype(float).copy(); Xt[:, :len(vc.NUM)] = imp.transform(Xt[:, :len(vc.NUM)])
        raw = np.mean([m.predict_proba(Xt)[:, 1] for m in models], axis=0); return cal.predict(raw), raw
    return predict, info


def main():
    out_file = f"{RES}/test_read2_results.json"
    if not SMOKE and os.path.exists(out_file): raise SystemExit("Already run: results exist. The test files are not read again.")
    os.makedirs(RES, exist_ok=True)
    cfg = json.load(open(f"{V3}/config_v3.json")); t95 = cfg["thresholds"]["crit_t95"]; tcall = cfg["thresholds"]["crit_call_t95"]
    # everything that does not need test data is done first
    predict_lr, lr_info = fit_logreg(cfg)
    M = {k: joblib.load(f"{V3}/{k}/final_model.joblib") for k in ("crit", "crit_call", "sev")}

    T, flow = vc.load({2016}) if SMOKE else vc.load(vc.TEST_YEARS, allow_test=True)   # THE one read
    p, p_raw = M["crit"].proba(T), None
    p_sev = M["sev"].proba(T); p_call = M["crit_call"].proba(T)
    E = pd.DataFrame(M["crit"].impute(M["crit"].design(T))[:, :len(vc.NUM)], columns=vc.NUM)
    news = vc.news2(E)
    if not SMOKE:
        S = pd.read_csv("results/v3_locked/test_predictions.csv.gz")
        assert len(S) == len(T) and (S.year.values == T.year.values).all() and (S.crit.values == T.crit.values).all(), "row order differs"
        assert np.allclose(S.p_model.values, p, atol=1e-9) and np.allclose(S.news2.values, news) and (S.nurse_triage.values == T.triage.values).all(), "predictions not reproduced"
        p_raw = S.p_model_raw.values
    else:
        p_raw = p + 1e-9 * np.random.default_rng(1).random(len(p))
    p_lr, raw_lr = predict_lr(T)
    keep = T[["year", "age", "female", "cluster", "region", "group", "crit", "crit_icu_death", "icu", "intub", "triage"]].copy()
    keep["ambulance"] = T.ambulance.values.astype(int); keep["trauma"] = T.trauma.values.astype(int)
    keep["p_model"], keep["p_model_raw"], keep["p_call"], keep["p_logreg"], keep["p_logreg_raw"] = p, p_raw, p_call, p_lr, raw_lr
    keep["news2"] = news; keep["sev_high"] = (p_sev.argmax(1) >= 2).astype(int)
    keep.to_csv(f"{RES}/test_columns.csv.gz", index=False)

    y = T.crit.values == 1; n = len(y)
    flags = {"rule": (p >= t95) | (p_sev.argmax(1) >= 2), "threshold_only": p >= t95, "call_threshold": p_call >= tcall,
             "nurse_1_2": T.triage.values <= 2, "news2_ge5": news >= 5, "logreg_t95": p_lr >= lr_info["t95"]}
    cl = T.cluster.values; ucl = np.unique(cl); idx = [np.flatnonzero(cl == c) for c in ucl]
    rank, rank_lr = rank_order(p, p_raw), rank_order(p_lr, raw_lr)
    age = T.age.values; amb = T.ambulance.values.astype(bool); tr = T.trauma.values.astype(bool)
    groups = {"all": np.ones(n, bool), "ambulance": amb, "not ambulance": ~amb, "children <18": age < 18, "adults >=18": age >= 18,
              "age >=65": age >= 65, "female": T.female.values == 1, "male": T.female.values == 0, "trauma complaints": tr, "medical complaints": ~tr}

    def stats_on(ix):
        """All cluster-resampled statistics for one index set."""
        yy = y[ix]; r = {}
        for g, mask in groups.items():
            mm = mask[ix]; ev = mm & yy
            if ev.sum() == 0 or mm.sum() == 0: continue
            for f in ("rule", "threshold_only", "call_threshold", "nurse_1_2"):
                fl = flags[f][ix]
                r[f"{g}|{f}|missed"] = 1 - fl[ev].mean(); r[f"{g}|{f}|flagged"] = fl[mm].mean()
            sub = ix[mm]; ys = y[sub]; kn = int(flags["nurse_1_2"][sub].sum())
            if kn:   # matched to the nurse rate inside the group
                r[f"{g}|model_at_nurse_rate|missed"] = 1 - top_k(rank, sub, kn)[ys].mean()
                r[f"{g}|model_minus_nurse|missed"] = r[f"{g}|model_at_nurse_rate|missed"] - (1 - flags["nurse_1_2"][sub][ys].mean())
        r["observed_to_expected|ambulance"] = yy[amb[ix]].mean() / p[ix][amb[ix]].mean() if amb[ix].any() else np.nan
        for nm in ("nurse_1_2", "news2_ge5"):
            k = int(flags[nm][ix].sum()); mm = top_k(rank, ix, k)
            r[f"matched|model_at_{nm}|missed"] = 1 - mm[yy].mean()
            r[f"matched|model_minus_{nm}|missed"] = (1 - mm[yy].mean()) - (1 - flags[nm][ix][yy].mean())
        a_m, a_l = roc_auc_score(yy, p[ix]), roc_auc_score(yy, p_lr[ix])
        r["logreg|auroc"], r["logreg|auroc_model_minus"] = a_l, a_m - a_l
        for nm, f in [("rule_rate", flags["rule"]), ("nurse_rate", flags["nurse_1_2"])]:
            k = int(f[ix].sum()); a, b = top_k(rank, ix, k)[yy].mean(), top_k(rank_lr, ix, k)[yy].mean()
            r[f"logreg|missed_at_{nm}"], r[f"logreg|model_minus_missed_at_{nm}"] = 1 - b, (1 - a) - (1 - b)
        r["logreg_t95|missed"] = 1 - flags["logreg_t95"][ix][yy].mean(); r["logreg_t95|flagged"] = flags["logreg_t95"][ix].mean()
        return r

    point = stats_on(np.arange(n)); rng = np.random.default_rng(20261215); boot = []
    for b in range(B):
        boot.append(stats_on(np.concatenate([idx[i] for i in rng.integers(0, len(ucl), len(ucl))])))
        if (b + 1) % 200 == 0: print(f"[bootstrap] {b + 1}/{B}", flush=True)
    est = {k: {"estimate": float(v), "ci95": pct([x[k] for x in boot if k in x and np.isfinite(x[k])])} for k, v in point.items()}
    counts = {g: {"n": int(m.sum()), "events": int((m & y).sum()), "missed_rule": int((m & y & ~flags["rule"]).sum()),
                  "missed_threshold": int((m & y & ~flags["threshold_only"]).sum())} for g, m in groups.items()}
    icu = T.icu.values == 1; intub = T.intub.values == 1; death = (T.crit_icu_death.values == 1) & ~icu
    comps = {"ICU admission": icu, "Endotracheal intubation": intub, "Death without ICU admission": death,
             "Intubation or CPR only (no ICU admission, no death)": y & (T.crit_icu_death.values == 0), "Any critical outcome": y}
    comp = [{"component": k, "events": int(c.sum()), "missed_threshold": int((c & ~flags["threshold_only"]).sum()), "missed_rule": int((c & ~flags["rule"]).sum())} for k, c in comps.items()]
    out = {"analysis": "post hoc second read of the test years (PI approved 2026-12-15, D-113)", "smoke_test": bool(SMOKE), "n": n, "events": int(y.sum()),
           "clusters": int(len(ucl)), "B": B, "logreg": {**lr_info, "test_auroc": float(roc_auc_score(y, p_lr)), "test_auprc": float(average_precision_score(y, p_lr)),
           "test_brier": float(brier_score_loss(y, p_lr)), "test_observed_to_expected": float(y.mean() / p_lr.mean())}, "counts": counts, "components": comp, "estimates": est}
    json.dump(out, open(out_file, "w"), indent=1)
    if SMOKE: print(f"SMOKE OK: n={n}, {len(est)} statistics")
    else: print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
