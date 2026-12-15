"""Experiment 2.2 (D-124): B1, B2, B2V and B3 on the 12 app conditions that request an ambulance, with stale ICU bed views and travel-time error.
Snapshot design (not the discrete-event simulation): one call per snapshot, corrected Paper 2 inputs (sim/build_v2: 177 hospitals, 380 vehicles),
needs taken from the app's condition mapping. Outputs are written to results/paper3_experiments/. No patient data are read.
Run from the project root: .venv\\Scripts\\python.exe -I -X utf8 results\\paper3_experiments\\exp_2_2_dispatch_app_inputs.py"""
import os, sys, csv, json, numpy as np, pandas as pd
ROOT = os.getcwd(); sys.path.insert(0, os.path.join(ROOT, "sim")); import dispatch as DP, config as C
V = os.path.join(ROOT, "sim", "build_v2"); H = pd.read_csv(f"{V}/hospitals.csv"); A = pd.read_csv(f"{V}/ambulances.csv"); cells = pd.read_csv(f"{V}/cells.csv"); T = np.load(f"{V}/travel_minutes.npz")
nH, nA = len(H), len(A); is_als = (A.type_fleet74 == "ALS").to_numpy()
hd = {f"cap_{s}_base": H[f"cap_{s}_base"].to_numpy() for s in DP.SPECS}; hd["icu_beds"] = H.icu_beds.to_numpy()
LAM = dict(cap=C.LAMBDA_CAP, load=C.LAMBDA_LOAD, als=getattr(C, "LAMBDA_ALS", 10.0), ret=getattr(C, "LAMBDA_RET", 0.1))
# app conditions: name, base severity, specialty and ICU need (the product backend's mapping)
SPEC_OF = {"Cardiac": "cardiology", "Neurology": "neurology", "Trauma": "trauma", "Gynecology": "gynecology"}
M = {r["condition"].lower(): (SPEC_OF.get(r["required_specialty"].split("/")[0].strip(), "general"), r["needs_icu"] == "1") for r in csv.DictReader(open("data/condition_severity_mapping.csv", encoding="utf-8"))}
APP = {"heart attack": "heart attack", "serious accident": "severe road accident / trauma", "severe breathing trouble": "severe breathing difficulty", "poisoning": "poisoning / overdose",
       "high fever with fits": "high fever with seizures", "deep cut, heavy bleeding": "deep cuts with heavy bleeding", "pregnancy problem": "pregnancy complication", "broken bone": "fractures (compound)",
       "some breathing trouble": "moderate breathing difficulty", "sugar emergency": "diabetic emergency", "stroke": "stroke", "major burns": "major burns"}
SEV = {"heart attack": "critical", "stroke": "critical", "serious accident": "critical", "major burns": "critical", "severe breathing trouble": "critical", "poisoning": "high", "high fever with fits": "high",
       "deep cut, heavy bleeding": "high", "pregnancy problem": "high", "broken bone": "medium", "some breathing trouble": "medium", "sugar emergency": "medium"}
conds = []
for k, v in APP.items():
    spec, icu = M.get(v, M.get(k, ("general", SEV[k] == "critical")))
    conds.append((k, spec, bool(icu), SEV[k] in ("high", "critical")))
def km(lon1, lat1, lon2, lat2):
    p = np.radians; a = np.sin(p(lat2 - lat1) / 2) ** 2 + np.cos(p(lat1)) * np.cos(p(lat2)) * np.sin(p(lon2 - lon1) / 2) ** 2; return 12742 * np.arcsin(np.sqrt(a))
KMAC = km(A.lon.values[:, None], A.lat.values[:, None], cells.lon.values[None, :], cells.lat.values[None, :]); KMHC = km(H.lon.values[:, None], H.lat.values[:, None], cells.lon.values[None, :], cells.lat.values[None, :])
N = int(os.environ.get("N", 1500)); P_FREE = 0.7; SIGMA = 0.25; w = cells["pop"].to_numpy() / cells["pop"].sum()
rows = []
for occ in (0.7, 0.9):
    for view in ("fresh", "stale"):
        for noise in (0.0, SIGMA):
            rng = np.random.default_rng(20261215)
            acc = {p: {"first": [], "min": [], "als_met": [], "als_need": []} for p in ("B1", "B2", "B2V", "B3")}
            for n in range(N):
                c = rng.choice(len(w), p=w); name, spec, icu, als = conds[rng.integers(len(conds))]
                free = rng.random(nA) < P_FREE
                if not free.any(): free[rng.integers(nA)] = True
                true_free = rng.binomial(hd["icu_beds"], 1 - occ); seen = true_free if view == "fresh" else rng.binomial(hd["icu_beds"], 1 - occ)
                ta, th = T["amb_cell"][:, c], T["hosp_cell"][:, c]; thb = T["hosp_amb"]
                eps = lambda size: np.exp(rng.normal(0, noise, size)) if noise else np.ones(size)
                ta_s, th_s = ta * eps(nA), th * eps(nH)
                occ_view = np.where(hd["icu_beds"] > 0, 1 - seen / np.maximum(hd["icu_beds"], 1), 1.0)
                pick = {"B1": DP.b1(free, KMAC[:, c], KMHC[:, c]), "B2": DP.b2(free, is_als, als, ta_s, th_s, hd, spec, icu), "B2V": DP.b2_view(free, is_als, als, ta_s, th_s, hd, spec, icu, seen),
                        "B3": DP.b3(free, is_als, als, ta_s, th_s, thb, hd, spec, icu, seen, occ_view, LAM)}
                cap_true = DP.capable(hd, spec, icu, true_free)
                for p, (a, h) in pick.items():
                    acc[p]["first"].append(bool(cap_true[h])); acc[p]["min"].append(float(ta[a] + th[h]))
                    if als: acc[p]["als_need"].append(1); acc[p]["als_met"].append(bool(is_als[a]))
            for p, d in acc.items():
                rows.append(dict(occupancy=occ, bed_view=view, travel_error_sd=noise, policy=p, n=N, capable_first_pct=100 * np.mean(d["first"]), median_minutes=float(np.median(d["min"])),
                                 als_met_pct=100 * np.mean(d["als_met"]) if d["als_met"] else np.nan))
            print(occ, view, noise, flush=True)
R = pd.DataFrame(rows); R.to_csv("results/paper3_experiments/exp_2_2_results.csv", index=False)
print(R.round(1).to_string())
