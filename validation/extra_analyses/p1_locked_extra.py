"""Paper 1 extra analyses on SAVED locked-test predictions (results/v3_locked/test_predictions.csv.gz).
No refit of the frozen model and no new look at the raw test files; the locked evaluation is not rerun (PI allowed work on saved artifacts, 2026-12-12).
Outputs: results/paper1_extra/*.csv. Bootstrap: 1000 resamples, seed 1."""
import os, json, numpy as np, pandas as pd
from sklearn.metrics import roc_auc_score
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); O = f"{R}/results/paper1_extra"; os.makedirs(O, exist_ok=True)
d = pd.read_csv(f"{R}/results/v3_locked/test_predictions.csv.gz"); L = json.load(open(f"{R}/results/v3_locked/results_v3_locked.json"))
y = d.crit.values; p = d.p_model.values; rng = np.random.default_rng(1); B = 1000
t95, t90 = L["thresholds"]["t95"]["threshold"], L["thresholds"]["t90"]["threshold"]

def auc_ci(s, yy, idx_sets):
    v = [roc_auc_score(yy[i], s[i]) for i in idx_sets]; return np.percentile(v, [2.5, 97.5])
def boots(n, strat=None, B=B):
    out = []
    for _ in range(B):
        out.append(rng.integers(0, n, n))
    return out

# 1. year-by-year performance (temporal drift, includes the 2020-2021 pandemic years)
rows = []
for yr, g in d.groupby("year"):
    yy, pp = g.crit.values, g.p_model.values; bs = boots(len(g), B=500)
    ci = auc_ci(pp, yy, bs)
    rows.append(dict(year=yr, n=len(g), events=int(yy.sum()), observed_pct=100 * yy.mean(), mean_predicted_pct=100 * pp.mean(), obs_to_expected=yy.mean() / pp.mean(),
                     auroc_model=roc_auc_score(yy, pp), auroc_lo=ci[0], auroc_hi=ci[1], auroc_nurse=roc_auc_score(yy, -g.nurse_triage.values),
                     auroc_news2=roc_auc_score(yy, g.news2.values), sens_t95=(pp[yy == 1] >= t95).mean(), flagged_t95_pct=100 * (pp >= t95).mean()))
pd.DataFrame(rows).round(4).to_csv(f"{O}/by_year.csv", index=False)

# 2. calibration by risk decile
d["dec"] = pd.qcut(d.p_model, 10, labels=False, duplicates="drop")
c = d.groupby("dec").agg(n=("crit", "size"), events=("crit", "sum"), mean_pred=("p_model", "mean"), observed=("crit", "mean")).reset_index(); c["o_to_e"] = c.observed / c.mean_pred
c.round(4).to_csv(f"{O}/calibration_deciles.csv", index=False)

# 3. operating points: flagged share, sensitivity, specificity, PPV, number flagged per critical event found
rows = []
for t in [0.002, 0.0042, 0.006, 0.0084, 0.012, 0.02, 0.03, 0.05, 0.08, 0.12, 0.2]:
    f = p >= t; tp = (f & (y == 1)).sum(); rows.append(dict(threshold=t, flagged_pct=100 * f.mean(), sensitivity=tp / y.sum(), specificity=((~f) & (y == 0)).sum() / (y == 0).sum(),
                      ppv=tp / max(1, f.sum()), npv=((~f) & (y == 0)).sum() / max(1, (~f).sum()), flagged_per_event_found=f.sum() / max(1, tp), missed_events=int(y.sum() - tp)))
pd.DataFrame(rows).round(4).to_csv(f"{O}/operating_points.csv", index=False)

# 4. share of critical events captured by the top k% of patients (model vs nurse triage vs NEWS2; ties share their rank, so the curve is the average over tie order)
def capture(score, k):
    s = pd.Series(score); rk = s.rank(ascending=False, method="average") / len(s)   # fractional rank, ties averaged
    return float((rk[y == 1] <= k).mean())
rows = []
for k in [0.05, 0.10, 0.20, 0.30, 0.50, 0.70]:
    rows.append(dict(top_share=k, model=capture(p, k), vitals_only=capture(d.p_vitals_only.values, k), nurse_triage=capture(-d.nurse_triage.values, k), news2=capture(d.news2.values, k), mews=capture(d.mews.values, k)))
pd.DataFrame(rows).round(4).to_csv(f"{O}/top_k_capture.csv", index=False)

# 5. value inside nurse triage levels: event rate and model AUROC per level; events the nurse rated 3-5 that the model flags
rows = []
for lv, g in d.groupby("nurse_triage"):
    yy, pp = g.crit.values, g.p_model.values
    rows.append(dict(nurse_level=lv, n=len(g), events=int(yy.sum()), event_pct=100 * yy.mean(), auroc_model_within=roc_auc_score(yy, pp) if 0 < yy.sum() < len(yy) else np.nan,
                     events_flagged_t95=int((pp[yy == 1] >= t95).sum()), pct_events_flagged=100 * (pp[yy == 1] >= t95).mean() if yy.sum() else np.nan, pct_all_flagged=100 * (pp >= t95).mean()))
pd.DataFrame(rows).round(4).to_csv(f"{O}/within_nurse_level.csv", index=False)

# 6. reclassification against nurse levels 1-2 (nurse high) at the model's t95 and at the model rate matched to the nurse dispatch rate
nurse_hi = (d.nurse_triage <= 2).values; thr_m = np.quantile(p, 1 - nurse_hi.mean()); mflag = p >= thr_m
rows = []
for name, mf in [("model_t95", p >= t95), ("model_matched_to_nurse_rate", mflag)]:
    for lab, m in [("critical", y == 1), ("non_critical", y == 0)]:
        rows.append(dict(model=name, group=lab, n=int(m.sum()), both_flag=int((mf & nurse_hi & m).sum()), model_only=int((mf & ~nurse_hi & m).sum()), nurse_only=int((~mf & nurse_hi & m).sum()), neither=int((~mf & ~nurse_hi & m).sum())))
rc = pd.DataFrame(rows)
for nm in rc.model.unique():
    e = rc[(rc.model == nm) & (rc.group == "critical")].iloc[0]; ne = rc[(rc.model == nm) & (rc.group == "non_critical")].iloc[0]
    rc.loc[(rc.model == nm) & (rc.group == "critical"), "nri_component"] = (e.model_only - e.nurse_only) / e.n
    rc.loc[(rc.model == nm) & (rc.group == "non_critical"), "nri_component"] = (ne.nurse_only - ne.model_only) / ne.n
rc.round(4).to_csv(f"{O}/reclassification_vs_nurse.csv", index=False)

# 7. exploratory complementarity: does nurse triage add to the model? 5-fold CV logistic on [logit(model), nurse level] (labels used only for CV scoring; frozen model unchanged)
lg = np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6))); X1 = lg[:, None]; X2 = np.c_[lg, d.nurse_triage.values, d.nurse_triage.values ** 2]
def cvauc(X):
    out = np.zeros(len(y)); skf = StratifiedKFold(5, shuffle=True, random_state=1)
    for a, b in skf.split(X, y): out[b] = LogisticRegression(max_iter=1000).fit(X[a], y[a]).predict_proba(X[b])[:, 1]
    return out
o1, o2 = cvauc(X1), cvauc(X2); bs = boots(len(y), B=300)
dd = [roc_auc_score(y[i], o2[i]) - roc_auc_score(y[i], o1[i]) for i in bs]
pd.DataFrame([dict(model_only_cv_auroc=roc_auc_score(y, o1), model_plus_nurse_cv_auroc=roc_auc_score(y, o2), diff=roc_auc_score(y, o2) - roc_auc_score(y, o1), diff_lo=np.percentile(dd, 2.5), diff_hi=np.percentile(dd, 97.5),
               note="exploratory, nurse triage is an in-ED reference with incorporation bias (D-77); not a dispatch-time input")]).round(4).to_csv(f"{O}/complementarity_nurse.csv", index=False)

# 8. risk strata: event rate by predicted risk band
bands = [0, t95, t90, 0.02, 0.05, 0.10, 1.0001]; names = ["<t95", "t95-t90", "t90-2%", "2-5%", "5-10%", ">=10%"]
d["band"] = pd.cut(d.p_model, bands, labels=names, right=False)
b = d.groupby("band", observed=True).agg(n=("crit", "size"), events=("crit", "sum"), observed_pct=("crit", lambda s: 100 * s.mean())).reset_index(); b["share_pop_pct"] = 100 * b.n / len(d); b["share_events_pct"] = 100 * b.events / y.sum()
b.round(3).to_csv(f"{O}/risk_bands.csv", index=False)
print("done", sorted(os.listdir(O)))
