"""Paper 1 extra analysis on SAVED locked-test predictions (no model refit, locked evaluation not rerun).
At the same ALS dispatch rate as each comparator rule, how many critical patients does the model miss? Bootstrap 2000, seed 1."""
import pandas as pd, numpy as np, json, os
R=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d=pd.read_csv(f"{R}/results/v3_locked/test_predictions.csv.gz"); L=json.load(open(f"{R}/results/v3_locked/results_v3_locked.json"))
y=d.crit.values; p=d.p_model.values; rng=np.random.default_rng(1)
def miss_at_rate(score,rate,idx):
    s=score[idx]; yy=y[idx]; thr=np.quantile(s,1-rate); flag=s>=thr; return 1-flag[yy==1].mean()
rows=[]
for name,key in [("NEWS2 >= 5","NEWS2_ge_5"),("Nurse triage level 1-2","nurse_level_1_2"),("SahiRaah rule (t95)","sanjeevani_rule")]:
    rate=L["als"][key]["als_rate"]; rule=L["als"][key]["missed_critical_outcome"]
    idx=np.arange(len(y)); m=miss_at_rate(p,rate,idx)
    bs=[]
    for _ in range(2000):
        i=rng.integers(0,len(y),len(y)); bs.append(miss_at_rate(p,rate,i))
    rows.append(dict(rule=name,als_rate=round(rate,4),rule_missed=round(rule[0],4),rule_ci_lo=round(rule[1],4),rule_ci_hi=round(rule[2],4),
      model_missed_same_rate=round(m,4),model_ci_lo=round(np.percentile(bs,2.5),4),model_ci_hi=round(np.percentile(bs,97.5),4)))
o=pd.DataFrame(rows); o.to_csv(f"{R}/results/paper1_extra/als_matched_rate.csv",index=False); print(o.to_string())
