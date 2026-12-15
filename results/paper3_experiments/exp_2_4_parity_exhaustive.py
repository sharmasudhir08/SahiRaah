"""Experiment 2.4 (D-124): exhaustive parity of the phone model. Inputs: every age 0 to 99 x sex x each of the 21 complaint groups (4,200) plus 200 seeded random
multi-complaint inputs (4,400 in all). Python probabilities come from the frozen registry model (crit_call, read-only); JavaScript probabilities from triage_model_v3.js.
Run from the project root: .venv\\Scripts\\python.exe -I -X utf8 results\\paper3_experiments\\exp_2_4_parity_exhaustive.py   (needs node)"""
import os, sys, json, subprocess, joblib, numpy as np, pandas as pd
sys.path.insert(0, os.path.abspath("validation"))
m = joblib.load("models/registry/v3_final_20261203-191053/crit_call/final_model.joblib")
rows = [[a, s] + [1 if j == k else 0 for j in range(21)] for a in range(100) for s in (0, 1) for k in range(21)]
rng = np.random.default_rng(4400)
for _ in range(200):
    v = rng.integers(0, 2, 21); rows.append([int(rng.integers(0, 100)), int(rng.integers(0, 2))] + [int(x) for x in v])
X = np.array(rows, float); assert X.shape == (4400, len(m.feats))
p = m.proba(pd.DataFrame(X, columns=m.feats))
out = "results/paper3_experiments/exp_2_4_parity_inputs.json"; json.dump({"feats": m.feats, "X": X.tolist(), "p": [float(v) for v in p]}, open(out, "w"))
js = subprocess.run(["node", "-e", f"const fs=require('fs'),{{yeshuaP}}=require('./triage_model_v3.js'),P=JSON.parse(fs.readFileSync('{out}','utf8'));console.log(JSON.stringify(P.X.map(yeshuaP)))"], capture_output=True, text=True, check=True).stdout
js = np.array(json.loads(js)); d = np.abs(js - p)
res = dict(cases=int(len(p)), max_abs_difference=float(d.max()), cases_above_1e_9=int((d > 1e-9).sum()), min_prob=float(p.min()), max_prob=float(p.max()))
json.dump(res, open("results/paper3_experiments/exp_2_4_parity_result.json", "w"), indent=1); print(res)
