"""
Paper 1 v2, post hoc analyses for the AI review comments (approved plan, 2026-12-15). Nothing is trained on the model side and
no 2019-2022 NHAMCS file is read. Three blocks:
  test  : saved test predictions only (severity override, capacity curve, matched-rate difference)
  dev   : saved development out-of-fold predictions + component flags from the 2011-2018 files
  titco : saved leave-one-hospital-out models applied again (matched flagging rates; recalibration of the frozen model)
TITCO data policy: only pooled counts are written; nothing per hospital is printed or saved.
RUN:  .\\.venv\\Scripts\\python.exe validation\\extra_analyses\\p1_review_analyses.py
"""
import os, sys, json, warnings, numpy as np, pandas as pd, joblib
sys.path.insert(0, os.path.abspath("validation"))
import v3_common as vc
warnings.filterwarnings("ignore")
OUT = "results/paper1_extra/review"; V3 = "models/registry/v3_final_20261203-191053"
HOLD = "models/registry/titco_holdout_20261213-105821"; B = 2000; SEED = 20261215
pct = lambda a: [float(v) for v in np.percentile(a, [2.5, 97.5])]


def top_share(score, share):
    """Weight in [0,1] per patient for flagging the top `share` by score; tied scores at the cut are flagged fractionally."""
    score = np.asarray(score, float); k = share * len(score)
    u, inv, cnt = np.unique(-score, return_inverse=True, return_counts=True)
    before = np.concatenate([[0], np.cumsum(cnt)[:-1]])
    return np.clip((k - before) / cnt, 0, 1)[inv]


def test_block():
    d = pd.read_csv("results/v3_locked/test_predictions.csv.gz")
    R = json.load(open("results/v3_locked/results_v3_locked.json")); t95 = R["thresholds"]["t95"]["threshold"]
    y = d.crit.values.astype(bool); p = d.p_model.values
    thr = p >= t95; sev = d[[f"p_sev{i}" for i in range(4)]].values.argmax(1) >= 2; rule = thr | sev
    rng = np.random.default_rng(SEED); n = len(y)
    out = {"n": n, "events": int(y.sum())}
    for nm, f in [("threshold_only", thr), ("rule", rule)]:
        out[nm] = {"flagged": int(f.sum()), "share": float(f.mean()), "missed": int((~f & y).sum()), "missed_share": float((~f)[y].mean())}
    a = np.zeros(B); b = np.zeros(B)
    for i in range(B):
        ix = rng.integers(0, n, n); yy = y[ix]
        a[i] = rule[ix].mean() - thr[ix].mean(); b[i] = (~rule[ix])[yy].mean() - (~thr[ix])[yy].mean()
    out["override"] = {"extra_flagged": int((rule & ~thr).sum()), "extra_events_caught": int((rule & ~thr & y).sum()),
                       "d_share_flagged": float(rule.mean() - thr.mean()), "d_share_ci95": pct(a),
                       "d_missed": float((~rule)[y].mean() - (~thr)[y].mean()), "d_missed_ci95": pct(b)}
    nurse = d.nurse_triage.values <= 2; news = d.news2.values >= 5
    curve = [{"share": s, "missed": float(1 - top_share(p, s)[y].sum() / y.sum())} for s in np.arange(0.02, 0.8001, 0.01)]
    pd.DataFrame(curve).to_csv(f"{OUT}/capacity_curve_test.csv", index=False)
    pts = {}
    for s in [float(news.mean()), float(nurse.mean()), 0.25, 0.30, 0.40, 0.50, float(rule.mean())]:
        pts[f"{s:.4f}"] = float(1 - top_share(p, s)[y].sum() / y.sum())
    out["model_missed_at_share"] = pts
    diff = {}
    for nm, f in [("nurse_1_2", nurse), ("news2_ge5", news)]:
        v = np.zeros(B)
        for i in range(B):
            ix = rng.integers(0, n, n); yy = y[ix]; m = top_share(p[ix], f[ix].mean())
            v[i] = (1 - m[yy].sum() / yy.sum()) - (~f[ix])[yy].mean()
        point = float((1 - top_share(p, f.mean())[y].sum() / y.sum()) - (~f)[y].mean())
        diff[nm] = {"share": float(f.mean()), "rule_missed": float((~f)[y].mean()), "model_minus_rule_missed": point, "ci95_visit_level": pct(v)}
    out["matched_rate_difference"] = diff
    return out


def dev_block():
    o = pd.read_csv(f"{V3}/dev_oof_predictions.csv.gz")
    D, _ = vc.load(range(2011, 2019))
    assert len(D) == len(o) and (D.year.values == o.year.values).all() and (D.crit.values == o.crit.values).all(), "row order differs"
    cfg = json.load(open(f"{V3}/config_v3.json")); t95 = cfg["thresholds"]["crit_t95"]
    thr = o.oof_crit.values >= t95; rule = thr | (o.oof_sev_class.values >= 2)
    y = D.crit.values == 1
    icu = (D.icu == 1).values; intub = (D.intub == 1).values; death = ((D.crit_icu_death == 1).values) & ~icu
    cats = {"ICU admission": icu, "Endotracheal intubation": intub, "Death without ICU admission": death,
            "Intubation or CPR only (no ICU admission, no death)": y & (D.crit_icu_death == 0).values,
            "Any critical outcome": y}
    rows = []
    for nm, c in cats.items():
        rows.append({"component": nm, "events": int(c.sum()), "missed_threshold": int((c & ~thr).sum()), "missed_rule": int((c & ~rule).sum())})
    pd.DataFrame(rows).to_csv(f"{OUT}/dev_components.csv", index=False)
    return {"n": len(D), "events": int(y.sum()), "t95": t95, "flag_share_threshold": float(thr.mean()), "flag_share_rule": float(rule.mean()),
            "components": rows, "icu_and_intub": int((icu & intub).sum())}


def titco_block():
    import lightgbm as lgb, titco as tc, titco_updating_cv as up, v3_final  # noqa: F401
    from sklearn.linear_model import LogisticRegression
    model = joblib.load(f"{V3}/crit/final_model.joblib")
    e, _ = tc.load(); y = e.died.values.astype(bool); hos = sorted(e.hos.unique()); seeds = up.SEEDS
    names = ["frozen", "C1", "C2"]; P = {m: np.zeros((len(seeds), len(e))) for m in names}; rec = np.zeros((len(seeds), len(e)))
    gap = np.zeros(len(e))
    logit = lambda p: np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6))).reshape(-1, 1)
    for h, hh in enumerate(hos):
        tr, te = np.where(e.hos.values != hh)[0], np.where(e.hos.values == hh)[0]
        E_tr, E_te = e.iloc[tr].reset_index(drop=True), e.iloc[te].reset_index(drop=True)
        for si, seed in enumerate(seeds):
            fd = f"{HOLD}/split{h}_seed{si}"; imp = joblib.load(f"{fd}/imputer.joblib")
            Z_tr, Z_te = tc.apply_imputer(imp, E_tr), tc.apply_imputer(imp, E_te)
            P["frozen"][si, te] = model.proba(tc.to_v3(Z_te))
            for nm, fn, cols in [("C1", "C1_refit_same_inputs", up.C1), ("C2", "C2_refit_plus_gcs_mechanism", up.C2)]:
                P[nm][si, te] = lgb.Booster(model_file=f"{fd}/{fn}.txt").predict(Z_te[cols].values.astype(float))
            lr = LogisticRegression(C=1e9, max_iter=1000).fit(logit(model.proba(tc.to_v3(Z_tr))), y[tr])
            rec[si, te] = lr.predict_proba(logit(P["frozen"][si, te]))[:, 1]
            if si == 0: gap[te] = -np.asarray(tc.SCORES["neg_GAP"](Z_te), float)   # higher GAP value = less severe
    idx = [np.where(e.hos.values == h)[0] for h in hos]
    def caught(share, ix_list):
        """Deaths caught when the top `share` of each hospital is flagged; pooled over hospitals, mean over seeds."""
        tot = sum(y[ix].sum() for ix in ix_list); res = {}
        for m in names:
            res[m] = float(np.mean([sum(top_share(P[m][si, ix], share)[y[ix]].sum() for ix in ix_list) / tot for si in range(len(seeds))]))
        res["GAP"] = float(sum(top_share(-gap[ix], share)[y[ix]].sum() for ix in ix_list) / tot)
        return res
    # GAP: a LOWER value means more severe; neg_GAP (higher = sicker) is what tc.SCORES returns
    gap_sick = -gap
    from sklearn.metrics import roc_auc_score
    check = float(np.mean([roc_auc_score(y[ix], gap_sick[ix]) for ix in idx]))
    if check < 0.5: gap[:] = -gap
    rng = np.random.default_rng(SEED); out = {"shares": {}, "gap_direction_check_auroc_gt_0.5": True}
    for s in (0.20, 0.30, 0.50):
        point = caught(s, idx)
        boot = {k: [] for k in ("C2-GAP", "C2-C1", "C2-frozen", "C1-GAP")}
        for _ in range(500):
            b = [ix[rng.integers(0, len(ix), len(ix))] for ix in idx]; r = caught(s, b)
            for k in boot:
                a, c = k.split("-"); boot[k].append(r[a] - r[c])
        out["shares"][f"{s:.2f}"] = {"sensitivity": point, "differences": {k: {"difference": point[k.split("-")[0]] - point[k.split("-")[1]], "ci95": pct(v)} for k, v in boot.items()}}
    cal = lambda m: {k: float(np.mean([tc.calibration(y.astype(int), m[si])[k] for si in range(len(seeds))])) for k in ("brier", "slope", "citl", "mean_pred", "observed")}
    out["frozen_uncalibrated"] = cal(P["frozen"]); out["frozen_recalibrated_on_training_hospitals"] = cal(rec)
    return out


def main():
    os.makedirs(OUT, exist_ok=True); res = {}
    for k, f in [("test", test_block), ("dev", dev_block), ("titco", titco_block)]:
        res[k] = f(); json.dump(res, open(f"{OUT}/review_analyses.json", "w"), indent=1); print(f"== {k}\n{json.dumps(res[k], indent=1)}", flush=True)


if __name__ == "__main__":
    main()
