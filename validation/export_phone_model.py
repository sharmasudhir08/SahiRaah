"""A2 (product-plan): export the frozen v3 call-time model ("Yeshua", crit_call) to JavaScript for the phone app.

Reads  models/registry/<registry>/crit_call/final_model.joblib  (23 inputs: age, sex, 21 complaint groups; no vitals, no imputer)
Writes triage_model_v3.js  (const MODEL3 = {...}) and triage_model_v3_parity.json (random test cases + Python probabilities).
The phone computes: mean over the 5 seed models of sigmoid(sum of leaf values) -> isotonic recalibration (linear interpolation
between the fitted thresholds, clipped) = exactly FinalModel.proba. Parity is tested by validation/test_phone_parity.js.

RUN:  .\\.venv\\Scripts\\python.exe validation\\export_phone_model.py [registry_folder]
"""
import os, sys, json, hashlib, joblib, numpy as np

sys.path.insert(0, os.path.abspath("validation"))
REG = sys.argv[1] if len(sys.argv) > 1 else "models/registry/v3_final_20261203-191053"
PATH = f"{REG}/crit_call/final_model.joblib"
m = joblib.load(PATH)
assert m.n_classes == 2 and m.imputer is None and m.calibrator is not None, "call-time model expected"
cfg = json.load(open(f"{REG}/config_v3.json"))


def flat(node, out):
    """Depth-first flatten of a LightGBM tree into parallel arrays. Leaves: f=-2."""
    i = len(out["f"])
    out["f"].append(-2); out["t"].append(0.0); out["l"].append(-1); out["r"].append(-1); out["v"].append(0.0)
    if "leaf_value" in node:
        out["v"][i] = node["leaf_value"]; return i
    assert node["decision_type"] == "<=", node["decision_type"]
    out["f"][i] = node["split_feature"]; out["t"][i] = node["threshold"]
    out["l"][i] = flat(node["left_child"], out); out["r"][i] = flat(node["right_child"], out)
    return i


seeds = []
for lg in m.models:
    d = lg.booster_.dump_model()
    assert d["objective"].startswith("binary") and d["num_tree_per_iteration"] == 1
    trees = []
    for t in d["tree_info"]:
        o = {"f": [], "t": [], "l": [], "r": [], "v": []}; flat(t["tree_structure"], o)
        o["t"] = [round(x, 12) if x != 0 else 0 for x in o["t"]]
        trees.append(o)
    seeds.append(trees)

iso = m.calibrator
MODEL3 = {
    "name": "Yeshua", "version": "v3 call-time (crit_call)", "registry": os.path.basename(REG),
    "model_sha256": hashlib.sha256(open(PATH, "rb").read()).hexdigest(),
    "feats": m.feats, "xs": [float(x) for x in iso.X_thresholds_], "ys": [float(y) for y in iso.y_thresholds_],
    "t95": cfg["thresholds"]["crit_call_t95"], "t90": cfg["thresholds"]["crit_call_t90"],
    "seeds": seeds,
}

JS_FN = r"""
// P(critical) from the Yeshua call-time model: x = [age, female, 21 complaint-group indicators] in MODEL3.feats order.
function yeshuaP(x){let s=0;for(const tr of MODEL3.seeds){let r=0;for(const T of tr){let n=0;while(T.l[n]>=0)n=x[T.f[n]]<=T.t[n]?T.l[n]:T.r[n];r+=T.v[n]}s+=1/(1+Math.exp(-r))}
 const p=s/MODEL3.seeds.length,X=MODEL3.xs,Y=MODEL3.ys;if(p<=X[0])return Y[0];if(p>=X[X.length-1])return Y[Y.length-1];
 let a=0,b=X.length-1;while(b-a>1){const m=(a+b)>>1;if(X[m]<=p)a=m;else b=m}return Y[a]+(Y[b]-Y[a])*(p-X[a])/(X[b]-X[a])}
if(typeof module!="undefined")module.exports={MODEL3,yeshuaP};
"""
js = "const MODEL3=" + json.dumps(MODEL3, separators=(",", ":")) + ";\n" + JS_FN
open("triage_model_v3.js", "w", encoding="utf-8").write(js)
print(f"triage_model_v3.js  {len(js) / 1e6:.2f} MB  seeds={len(seeds)} trees/seed={len(seeds[0])} isotonic knots={len(MODEL3['xs'])}")

# parity cases: random ages, both sexes, one complaint group each (as in the app) plus a few with none/multiple
rng = np.random.default_rng(20261212)
n = 3000; X = np.zeros((n, len(m.feats)))
X[:, 0] = rng.integers(0, 100, n); X[:, 1] = rng.integers(0, 2, n)
for i in range(n):
    k = rng.integers(0, 22)
    if k < 21: X[i, 2 + k] = 1
    if rng.random() < 0.1: X[i, 2 + rng.integers(0, 21)] = 1
import pandas as pd
df = pd.DataFrame(X, columns=m.feats)
p = m.proba(df)
json.dump({"feats": m.feats, "X": X.tolist(), "p": [float(v) for v in p]}, open("triage_model_v3_parity.json", "w"))
print("parity cases:", n, "P(crit) range", float(p.min()), float(p.max()), "mean", float(p.mean()))
