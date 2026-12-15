"""Paper 1: matched-rate figures at EXACT flagging rates (saved test predictions; no refit).
als_matched_rate.py and p1_locked_extra.py cut on the recalibrated score, whose ties made them flag more visits than stated.
Here visits are ranked by the recalibrated score with ties broken by the unrecalibrated score."""
import numpy as np, pandas as pd, json
d = pd.read_csv("results/v3_locked/test_predictions.csv.gz"); y = d.crit.values == 1; n = len(y)
def order_rank(score, tie=None):
    o = np.lexsort((-np.asarray(tie), -np.asarray(score))) if tie is not None else np.argsort(-np.asarray(score), kind="stable")
    r = np.empty(len(o), int); r[o] = np.arange(len(o)); return r
def flag(rank, k): return rank < k
def capture(score, share, tie=None):
    """Share of events in the top `share`; tied scores without a tie-breaker are counted fractionally."""
    s = np.asarray(score, float)
    if tie is not None: return float(flag(order_rank(s, tie), round(share * n))[y].sum() / y.sum())
    u, inv, c = np.unique(-s, return_inverse=True, return_counts=True); before = np.r_[0, np.cumsum(c)[:-1]]
    return float(np.clip((share * n - before) / c, 0, 1)[inv][y].sum() / y.sum())
p, raw = d.p_model.values, d.p_model_raw.values
rank = order_rank(p, raw); nurse = d.nurse_triage.values <= 2; news = d.news2.values >= 5
rng = np.random.default_rng(1); out = {"n": n, "events": int(y.sum()), "distinct_recalibrated_scores": int(len(np.unique(p)))}
# inverse rank in an array lets a bootstrap resample keep the same ordering
for nm, comp in [("news2_ge5", news), ("nurse_1_2", nurse), ("als_rule", None)]:
    if comp is None:
        R = json.load(open("results/v3_locked/results_v3_locked.json")); share = R["als"]["sanjeevani_rule"]["als_rate"]; t95 = R["thresholds"]["t95"]["threshold"]
        comp = (p >= t95) | (d[[f"p_sev{i}" for i in range(4)]].values.argmax(1) >= 2)
    k = int(comp.sum()); m = flag(rank, k)
    bm, bd = np.zeros(2000), np.zeros(2000)
    for i in range(2000):
        ix = rng.integers(0, n, n); yy = y[ix]; kk = int(comp[ix].sum())
        thr = np.partition(rank[ix], kk - 1)[kk - 1]; mm = (~(rank[ix] <= thr))[yy].mean()
        bm[i] = mm; bd[i] = mm - (~comp[ix])[yy].mean()
    out[nm] = {"flagged_visits": k, "share": k / n, "rule_missed": float((~comp)[y].mean()), "model_missed": float((~m)[y].mean()),
               "model_missed_ci95": list(np.percentile(bm, [2.5, 97.5])), "difference": float((~m)[y].mean() - (~comp)[y].mean()),
               "difference_ci95": list(np.percentile(bd, [2.5, 97.5])), "events_model_only": int((m & ~comp & y).sum()),
               "events_rule_only": int((~m & comp & y).sum()), "nonevents_model_only": int((m & ~comp & ~y).sum()), "nonevents_rule_only": int((~m & comp & ~y).sum())}
out["top_share_capture"] = {str(s): {"model": capture(p, s, raw), "news2": capture(d.news2.values, s), "nurse_triage": capture(-d.nurse_triage.values, s),
                            "mews": capture(d.mews.values, s), "vitals_only": capture(d.p_vitals_only.values, s)} for s in (0.05, 0.10, 0.20, 0.30, 0.50, 0.70)}
out["missed_at_share"] = {str(s): 1 - capture(p, s, raw) for s in (0.10, 0.167, 0.25, 0.30, 0.40, 0.50)}
json.dump(out, open("results/paper1_extra/review/matched_rate_exact.json", "w"), indent=1); print(json.dumps(out, indent=1))
