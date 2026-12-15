"""Paper 1 v2: why the ALS rule flags so many visits (saved test columns only; no raw test file is read)."""
import json, numpy as np, pandas as pd
d = pd.read_csv("results/paper1_extra/review/test_columns.csv.gz"); t = json.load(open("models/registry/v3_final_20261203-191053/config_v3.json"))["thresholds"]["crit_t95"]
d["rule"] = (d.p_model >= t) | (d.sev_high == 1); d["nurse"] = d.triage <= 2; d["amb"] = d.ambulance == 1
d["age_band"] = pd.cut(d.age, [-1, 17, 39, 64, 200], labels=["under 18", "18-39", "40-64", "65+"])
def summary(g): return pd.Series({"visits": len(g), "event_pct": 100 * g.crit.mean(), "flagged_pct": 100 * g.rule.mean(), "median_risk_pct": 100 * g.p_model.median(),
                                  "missed_pct": 100 * (~g.rule)[g.crit == 1].mean() if g.crit.sum() else np.nan})
by_age = d.groupby("age_band", observed=True).apply(summary).round(2); by_amb = d.groupby(["amb", "age_band"], observed=True).apply(summary).round(2)
print(by_age.to_string()); print(by_amb.to_string())
def curve(g, shares):
    o = g.sort_values(["p_model", "p_model_raw"], ascending=False); ev = o.crit.values.sum()
    return {s: round(100 * (1 - o.crit.values[:round(s * len(o))].sum() / ev), 1) for s in shares}
shares = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.844]
for nm, g in [("ambulance", d[d.amb]), ("not ambulance", d[~d.amb])]:
    print(nm, "missed % by share flagged:", curve(g, shares))
a = d[d.amb]; print("ambulance: visits", len(a), "events", int(a.crit.sum()), "flagged", int(a.rule.sum()), "flags per event found", round(a.rule.sum() / (a.rule & (a.crit == 1)).sum(), 1))
by_amb.to_csv("results/paper1_extra/review/flag_rate_by_arrival_age.csv")
