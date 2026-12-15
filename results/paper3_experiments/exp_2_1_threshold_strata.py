"""Experiment 2.1 (D-124): stratified check of the app threshold on the 2011 to 2018 out-of-fold scores of the call-time model.
Reads development years only (v3_common.load with the test lock on). No training. Output: results/paper3_experiments/exp_2_1_strata.csv
Run from the project root: .venv\\Scripts\\python.exe -I -X utf8 results\\paper3_experiments\\exp_2_1_threshold_strata.py"""
import os, sys, numpy as np, pandas as pd
sys.path.insert(0, os.path.abspath("validation")); import v3_common as V
D, flow = V.load(V.DEV_YEARS)                                   # test lock stays on (allow_test=False)
assert D.year.max() <= 2018
O = pd.read_csv("models/registry/v3_final_20261203-191053/dev_oof_predictions.csv.gz")
assert len(D) == len(O) and (D.year.to_numpy() == O.year.to_numpy()).all() and (D.crit.to_numpy() == O.crit.to_numpy()).all(), "rows do not line up"
q = O.oof_crit_call.to_numpy(); y = D.crit.to_numpy() == 1
APP = {"chest_cardiac", "neuro_deficit", "trauma_injury", "burns", "respiratory", "poisoning", "seizure", "obstetric_gyn", "diabetes_metabolic", "fever_infection"}
age = D.age.to_numpy()
strata = {"all visits": np.ones(len(D), bool),
          "age 0 to 10": age <= 10, "age 11 to 17": (age >= 11) & (age <= 17), "age 18 to 64": (age >= 18) & (age <= 64), "age 65 or older": age >= 65,
          "female": D.female.to_numpy() == 1, "male": D.female.to_numpy() == 0,
          "arrived by ambulance": D.ambulance.to_numpy() == True, "did not arrive by ambulance": D.ambulance.to_numpy() == False,
          "complaint group the app can express": D.group.isin(APP).to_numpy(), "complaint group the app cannot express": (~D.group.isin(APP)).to_numpy(),
          "trauma complaint": D.trauma.to_numpy(), "non-trauma complaint": ~D.trauma.to_numpy()}
for g in sorted(APP): strata[f"group {g}"] = (D.group == g).to_numpy()
def wilson(k, n, z=1.96):
    if n == 0: return (np.nan, np.nan)
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); r = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)); return ((c - r) / d, (c + r) / d)
rows = []
for th, lab in ((0.0515, "earlier app threshold (5%)"), (0.0149, "chosen app threshold (0.0149)"), (0.0051, "95% sensitivity point")):
    for name, m in strata.items():
        f = q[m] >= th; yy = y[m]; ev = int(yy.sum()); tp = int((f & yy).sum()); lo, hi = wilson(tp, ev)
        rows.append(dict(threshold=th, label=lab, stratum=name, visits=int(m.sum()), events=ev, flagged_pct=100 * f.mean(), sensitivity_pct=100 * tp / ev if ev else np.nan, sens_lo=100 * lo, sens_hi=100 * hi,
                         specificity_pct=100 * (~f[~yy]).mean(), ppv_pct=100 * yy[f].mean() if f.any() else np.nan))
R = pd.DataFrame(rows); R.to_csv("results/paper3_experiments/exp_2_1_strata.csv", index=False)
pd.set_option("display.width", 220); print(R[R.threshold == 0.0149].drop(columns=["label", "threshold"]).round(1).to_string(index=False))
print("\n0.0515"); print(R[R.threshold == 0.0515][["stratum", "events", "flagged_pct", "sensitivity_pct"]].round(1).to_string(index=False))
