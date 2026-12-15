"""Post hoc check for Paper 3 (D-108): what the app's 5% threshold does.
Part A: sensitivity/specificity of the call-time model alone on the saved 2011-2018 out-of-fold predictions (test years are not read).
Run from the project folder."""
import json, pandas as pd
d = pd.read_csv("models/registry/v3_final_20261203-191053/dev_oof_predictions.csv.gz")
assert d.year.max() <= 2018, "locked test years must not be read"
y = d.crit.to_numpy() == 1; p = d.oof_crit_call.to_numpy()
rows = []
for t in (0.0051, 0.01, 0.02, 0.05):
    f = p >= t
    rows.append(dict(threshold=t, flagged=f.mean(), sensitivity=f[y].mean(), specificity=(~f[~y]).mean(), ppv=y[f].mean()))
out = dict(n=int(len(d)), events=int(y.sum()), years=[int(d.year.min()), int(d.year.max())], column="oof_crit_call", rows=rows)
json.dump(out, open("results/paper3_threshold_check/threshold_check.json", "w"), indent=1)
print(json.dumps(out, indent=1))
