import os, sys, json, joblib, numpy as np, pandas as pd, hashlib
sys.path.insert(0, os.path.abspath("validation"))
import os; S = os.path.dirname(os.path.abspath(__file__))
REG = "models/registry/v3_final_20261203-191053"
m = joblib.load(f"{REG}/crit_call/final_model.joblib")
print("feats", len(m.feats), m.feats[:4], "n_classes", m.n_classes, "imputer", m.imputer, "calibrator", type(m.calibrator).__name__)
# A. fresh parity cases with a new seed, including realistic app inputs (single complaint) and age 0..99
rng = np.random.default_rng(777)
n = 4000; X = np.zeros((n, len(m.feats)))
X[:, 0] = rng.integers(0, 100, n); X[:, 1] = rng.integers(0, 2, n)
for i in range(n):
    k = rng.integers(0, 22)
    if k < 21: X[i, 2 + k] = 1
p = m.proba(pd.DataFrame(X, columns=m.feats))
json.dump({"feats": m.feats, "X": X.tolist(), "p": [float(v) for v in p]}, open(f"{S}/parity_fresh.json", "w"))
# B. threshold table recomputed independently
d = pd.read_csv(f"{REG}/dev_oof_predictions.csv.gz")
y = d.crit.to_numpy() == 1; q = d.oof_crit_call.to_numpy()
print("years", d.year.min(), d.year.max(), "n", len(d), "events", int(y.sum()), "prev", round(y.mean()*100, 2))
print("unique oof_crit_call values:", len(np.unique(q)), "(isotonic would give few steps)")
saved = json.load(open("results/paper3_threshold_check/threshold_check.json"))
ok = True
for r in saved["rows"]:
    f = q >= r["threshold"]
    mine = dict(flagged=f.mean(), sensitivity=f[y].mean(), specificity=(~f[~y]).mean(), ppv=y[f].mean())
    same = all(abs(mine[k] - r[k]) < 1e-12 for k in mine); ok &= same
    print(r["threshold"], {k: round(v, 4) for k, v in mine.items()}, "matches saved:", same)
print("all rows match:", ok)
# C. calibration of the dev OOF call-time score (is 'p>=5%' really a 5% risk?)
for lo, hi in [(0, .0051), (.0051, .01), (.01, .02), (.02, .05), (.05, 1.01)]:
    s = (q >= lo) & (q < hi); print(f"band {lo:.4f}-{hi:.4f}: n={s.sum():6d} observed {y[s].mean()*100:5.2f}% mean predicted {q[s].mean()*100:5.2f}%")
# D. is the saved OOF the calibrated model score or raw? compare to model on a few training rows is not possible (no features); report AUROC
from sklearn.metrics import roc_auc_score
print("AUROC call-time OOF", round(roc_auc_score(y, q), 4))
# E. sub-group sensitivity can't be done (no age in OOF file); check columns
print("columns", list(d.columns))
# F. file integrity
mf = json.load(open(f"{REG}/MANIFEST.json")) if os.path.exists(f"{REG}/MANIFEST.json") else None
if mf:
    files = mf.get("files", mf)
    bad = 0; chk = 0
    for k, v in (files.items() if isinstance(files, dict) else []):
        pth = f"{REG}/{k}"
        if os.path.exists(pth):
            h = hashlib.sha256(open(pth, "rb").read()).hexdigest(); chk += 1
            if h != (v if isinstance(v, str) else v.get("sha256")): bad += 1
    print("manifest files checked", chk, "mismatches", bad)
