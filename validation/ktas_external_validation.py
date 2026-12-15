"""
External validation of the SAVED Sanjeevani triage model on the KTAS emergency-department dataset.
Plan A, decisions D-01..D-09 in validation/DECISIONS.md.   NO MODEL IS TRAINED OR REFITTED HERE.

Run from the project folder:   .venv\\Scripts\\python validation\\ktas_external_validation.py
Outputs: validation/results/ktas/  (results.json, tables .csv, figures .png, run_metadata.json)
"""
import json, os, sys, time, platform, warnings
import numpy as np, pandas as pd
from scipy import stats
from sklearn.metrics import f1_score, cohen_kappa_score, roc_curve, confusion_matrix
from sklearn.experimental import enable_iterative_imputer  # noqa: F401
from sklearn.impute import IterativeImputer

sys.path.insert(0, os.path.abspath("."))
import ml_backend as mb

warnings.filterwarnings("ignore", category=UserWarning)
SEED = 20261127; M_IMP = 20; B = 2000
SRC = "data/KTAS triage dataset/pone.0216972.s001.xlsx"; OUT = "validation/results/ktas"
LV = mb.LV                                     # ["low","medium","high","critical"]
KTAS2SEV = {1: 3, 2: 2, 3: 1, 4: 0, 5: 0}      # D-02
VIT = ["SBP", "HR", "RR", "BT", "Saturation"]
NORMAL = {"SBP": 120, "HR": 80, "RR": 16, "BT": 36.8, "Saturation": 98}   # D-05 S2

# ------------------------------------------------------------------ data
def load():
    d = pd.read_excel(SRC)
    for c in VIT + ["DBP"]: d[c] = pd.to_numeric(d[c], errors="coerce")   # "측불" (unmeasurable) -> NaN
    d["cs"] = d["Mental"].astype(int) - 1                                  # D-03 AVPU 0..3
    d["y4"] = d["KTAS_expert"].astype(int).map(KTAS2SEV)                   # reference standard
    d["y_rn4"] = d["KTAS_RN"].astype(int).map(KTAS2SEV)                    # nurse comparator
    d["y_hi"] = (d["KTAS_expert"] <= 2).astype(int)                        # secondary endpoint
    return d

def impute_sets(d):
    """D-04: m imputations, outcome/triage labels NOT used as predictors."""
    P = ["Age", "Sex", "cs", "SBP", "DBP", "HR", "RR", "BT", "Saturation", "Arrival mode", "Injury", "Pain"]
    lo = {"SBP": 40, "DBP": 20, "HR": 25, "RR": 6, "BT": 33, "Saturation": 50}; hi = {"SBP": 280, "DBP": 160, "HR": 200, "RR": 50, "BT": 42, "Saturation": 100}
    out = []
    for i in range(M_IMP):
        X = IterativeImputer(sample_posterior=True, max_iter=15, random_state=SEED + i).fit_transform(d[P].astype(float))
        e = d.copy(); e[P] = X
        for c in lo: e[c] = e[c].clip(lo[c], hi[c])
        out.append(e)
    return out

def features(e):   # model input order = mb.FEATURES
    return np.column_stack([e.Age, e.cs, e.HR, e.SBP, e.Saturation, e.BT, e.RR]).astype(float)

# ------------------------------------------------------------------ early-warning baselines (D-07)
def news2(e):
    def band(x, cuts):   # cuts: list of (upper_inclusive, points); last catches all
        for u, p in cuts:
            if x <= u: return p
        return cuts[-1][1]
    s = []
    for r in e.itertuples():
        rr = band(r.RR, [(8, 3), (11, 1), (20, 0), (24, 2), (1e9, 3)])
        sp = band(r.Saturation, [(91, 3), (93, 2), (95, 1), (1e9, 0)])          # SpO2 scale 1, air assumed
        sb = band(r.SBP, [(90, 3), (100, 2), (110, 1), (219, 0), (1e9, 3)])
        hr = band(r.HR, [(40, 3), (50, 1), (90, 0), (110, 1), (130, 2), (1e9, 3)])
        tp = band(r.BT, [(35.0, 3), (36.0, 1), (38.0, 0), (39.0, 1), (1e9, 2)])
        cs = 0 if r.cs == 0 else 3
        s.append(rr + sp + sb + hr + tp + cs)
    return np.array(s, float)

def mews(e):
    s = []
    for r in e.itertuples():
        sb = 3 if r.SBP <= 70 else 2 if r.SBP <= 80 else 1 if r.SBP <= 100 else 0 if r.SBP < 200 else 2
        hr = 2 if r.HR <= 40 else 1 if r.HR <= 50 else 0 if r.HR <= 100 else 1 if r.HR <= 110 else 2 if r.HR < 130 else 3
        rr = 2 if r.RR < 9 else 0 if r.RR <= 14 else 1 if r.RR <= 20 else 2 if r.RR <= 29 else 3
        tp = 2 if r.BT < 35 else 0 if r.BT < 38.5 else 2
        s.append(sb + hr + rr + tp + int(r.cs))
    return np.array(s, float)

# ------------------------------------------------------------------ metrics
def triage_errors(y, p):
    M = confusion_matrix(y, p, labels=range(4)); return mb.triage_errors(M.tolist()) if M[3].sum() and M[2:].sum() else None

def metrics4(y, p):
    te = triage_errors(y, p) or {}
    return dict(accuracy=float((y == p).mean()), macro_f1=float(f1_score(y, p, average="macro", labels=range(4), zero_division=0)),
                weighted_kappa=float(cohen_kappa_score(y, p, weights="quadratic", labels=range(4))), **te)

def auc_fast(y, s):
    r = stats.rankdata(s); n1 = y.sum(); n0 = len(y) - n1
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))

def delong(y, s1, s2):
    """Paired DeLong (1988): returns auc1, auc2, var(auc1-auc2)."""
    pos, neg = y == 1, y == 0
    def comp(s):
        X, Y = s[pos], s[neg]
        v10 = np.array([((x > Y).sum() + .5 * (x == Y).sum()) / len(Y) for x in X])
        v01 = np.array([((X > yv).sum() + .5 * (X == yv).sum()) / len(X) for yv in Y])
        return v10.mean(), v10, v01
    a1, x1, y1 = comp(s1); a2, x2, y2 = comp(s2)
    S10 = np.cov(np.vstack([x1, x2])); S01 = np.cov(np.vstack([y1, y2]))
    S = S10 / pos.sum() + S01 / neg.sum(); L = np.array([1, -1])
    return a1, a2, float(L @ S @ L)

def rubin(est, var):
    est, var = np.asarray(est), np.asarray(var); m = len(est); qbar = est.mean(); W = var.mean(); Bv = est.var(ddof=1)
    T = W + (1 + 1 / m) * Bv; dfree = (m - 1) * (1 + W / ((1 + 1 / m) * Bv)) ** 2 if Bv > 0 else 1e9
    t = stats.t.ppf(.975, dfree); z = qbar / np.sqrt(T)
    return dict(estimate=float(qbar), ci95=[float(qbar - t * np.sqrt(T)), float(qbar + t * np.sqrt(T))], p_value=float(2 * stats.t.sf(abs(z), dfree)))

def score_dataset(e):
    X = features(e); P = mb._bundle()["models"]["severity"].predict_proba(X)
    return dict(pred=P.argmax(1), phi=P[:, 2] + P[:, 3], P=P, news2=news2(e), mews=mews(e))

def boot_stats(y4, yhi, sc, idx_sets):
    rows = []
    for ix in idx_sets:
        y, yh, p = y4[ix], yhi[ix], sc["pred"][ix]
        r = metrics4(y, p); r["auc_model"] = auc_fast(yh, sc["phi"][ix]); r["auc_news2"] = auc_fast(yh, sc["news2"][ix]); r["auc_mews"] = auc_fast(yh, sc["mews"][ix])
        r["brier"] = float(((sc["phi"][ix] - yh) ** 2).mean()); rows.append(r)
    return pd.DataFrame(rows)

def point(y4, yhi, sc):
    r = metrics4(y4, sc["pred"]); r.update(auc_model=auc_fast(yhi, sc["phi"]), auc_news2=auc_fast(yhi, sc["news2"]), auc_mews=auc_fast(yhi, sc["mews"]),
                                        brier=float(((sc["phi"] - yhi) ** 2).mean()), mean_pred_high=float(sc["phi"].mean()), obs_high=float(yhi.mean()))
    return r

def ci(df):
    return {c: [float(np.nanpercentile(df[c], 2.5)), float(np.nanpercentile(df[c], 97.5))] for c in df.columns}

# ------------------------------------------------------------------ main
def main():
    t0 = time.time(); os.makedirs(OUT, exist_ok=True); rng = np.random.default_rng(SEED)
    d = load(); n = len(d); y4, yhi = d.y4.values, d.y_hi.values
    idx = [rng.integers(0, n, n) for _ in range(B)]
    res = {"n": n, "reference": "KTAS_expert mapped 1->critical,2->high,3->medium,4-5->low",
           "class_counts_reference": {LV[k]: int((y4 == k).sum()) for k in range(4)},
           "high_acuity_prevalence": float(yhi.mean()),
           "missing": {c: int(d[c].isna().sum()) for c in VIT}}

    # PRIMARY: multiple imputation
    sets = impute_sets(d); pts, boots, dl_news, dl_mews, phis = [], [], [], [], []
    for e in sets:
        sc = score_dataset(e); pts.append(point(y4, yhi, sc)); boots.append(boot_stats(y4, yhi, sc, idx[: B // M_IMP * 2]))   # 200 resamples x 20 imputations = 4,000 pooled
        a1, a2, v = delong(yhi, sc["phi"], sc["news2"]); dl_news.append((a1 - a2, v))
        a1, a3, v = delong(yhi, sc["phi"], sc["mews"]); dl_mews.append((a1 - a3, v)); phis.append(sc["phi"])
    P = pd.DataFrame(pts); BB = pd.concat(boots)
    res["primary_MI"] = {"m": M_IMP, "point_mean_over_imputations": P.mean().to_dict(), "ci95_pooled_bootstrap": ci(BB),
                         "delong_model_minus_news2": rubin(*zip(*dl_news)), "delong_model_minus_mews": rubin(*zip(*dl_mews))}
    sc0 = score_dataset(sets[0]); res["primary_MI"]["confusion_matrix_imputation1"] = confusion_matrix(y4, sc0["pred"], labels=range(4)).tolist()

    # nurse comparator (no imputation needed)
    rn = d.y_rn4.values; res["nurse_KTAS_RN_vs_expert"] = {"point": metrics4(y4, rn), "ci95": ci(pd.DataFrame([metrics4(y4[i], rn[i]) for i in idx]))}

    # SENSITIVITY S1 complete case, S2 normal values
    cc = d.dropna(subset=VIT).reset_index(drop=True); s1 = score_dataset(cc); r1 = np.random.default_rng(SEED + 1); i1 = [r1.integers(0, len(cc), len(cc)) for _ in range(B)]   # one generator (a fresh generator per draw gave identical resamples)
    res["S1_complete_case"] = {"n": len(cc), "point": point(cc.y4.values, cc.y_hi.values, s1), "ci95": ci(boot_stats(cc.y4.values, cc.y_hi.values, s1, i1))}
    nv = d.copy(); [nv.__setitem__(c, nv[c].fillna(v)) for c, v in NORMAL.items()]; s2 = score_dataset(nv)
    res["S2_missing_as_normal"] = {"n": n, "point": point(y4, yhi, s2), "ci95": ci(boot_stats(y4, yhi, s2, idx))}

    # figures
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    e0 = sets[0]; plt.figure(figsize=(5.4, 4.6))
    for name, s, col in [("Sanjeevani (saved model)", sc0["phi"], "#0b6b62"), ("NEWS2", sc0["news2"], "#b85a00"), ("MEWS", sc0["mews"], "#7c6200")]:
        f, t, _ = roc_curve(yhi, s); plt.plot(f, t, color=col, label=f"{name} (AUC {auc_fast(yhi, s):.3f})")
    plt.plot([0, 1], [0, 1], "k--", lw=.8); plt.xlabel("1 - specificity"); plt.ylabel("Sensitivity"); plt.title("KTAS external validation: high acuity (KTAS 1-2)\n(imputation 1 of 20)", fontsize=10)
    plt.legend(loc="lower right", fontsize=8); plt.tight_layout(); plt.savefig(f"{OUT}/fig_roc_high_acuity.png", dpi=200); plt.close()
    ph = np.mean(phis, 0); q = pd.qcut(ph, 10, duplicates="drop"); g = pd.DataFrame({"p": ph, "y": yhi, "q": q}).groupby("q", observed=True).mean()
    plt.figure(figsize=(4.8, 4.6)); plt.plot([0, 1], [0, 1], "k--", lw=.8); plt.plot(g.p, g.y, "o-", color="#0b6b62")
    plt.xlabel("Predicted P(high or critical)"); plt.ylabel("Observed share KTAS 1-2"); plt.title("Calibration (mean over 20 imputations)", fontsize=10); plt.tight_layout(); plt.savefig(f"{OUT}/fig_calibration.png", dpi=200); plt.close()
    M = np.array(res["primary_MI"]["confusion_matrix_imputation1"]); N = M / M.sum(1, keepdims=True); plt.figure(figsize=(5.2, 4.6)); plt.imshow(N, cmap="Blues", vmin=0, vmax=1)
    plt.xticks(range(4), LV); plt.yticks(range(4), LV); plt.xlabel("Predicted (saved model)"); plt.ylabel("Expert KTAS (mapped)")
    [plt.text(j, i, f"{M[i, j]}\n{100 * N[i, j]:.0f}%", ha="center", va="center", fontsize=8, color="white" if N[i, j] > .5 else "black") for i in range(4) for j in range(4)]
    plt.title("KTAS: severity confusion (imputation 1)", fontsize=10); plt.tight_layout(); plt.savefig(f"{OUT}/fig_confusion.png", dpi=200); plt.close()

    # tables
    rows = []
    for lab, pt, c in [("Primary (MI, m=20)", res["primary_MI"]["point_mean_over_imputations"], res["primary_MI"]["ci95_pooled_bootstrap"]),
                       ("S1 complete case", res["S1_complete_case"]["point"], res["S1_complete_case"]["ci95"]),
                       ("S2 missing = normal", res["S2_missing_as_normal"]["point"], res["S2_missing_as_normal"]["ci95"])]:
        rows.append({"analysis": lab, **{k: f"{pt[k]:.3f} ({c[k][0]:.3f}-{c[k][1]:.3f})" for k in ["accuracy", "macro_f1", "weighted_kappa", "under_triage", "over_triage", "serious_missed_as_mild", "critical_called_lower", "auc_model", "auc_news2", "auc_mews", "brier"] if k in pt and k in c}})
    pn, cn = res["nurse_KTAS_RN_vs_expert"]["point"], res["nurse_KTAS_RN_vs_expert"]["ci95"]
    rows.append({"analysis": "Nurse KTAS_RN (human comparator)", **{k: f"{pn[k]:.3f} ({cn[k][0]:.3f}-{cn[k][1]:.3f})" for k in pn}})
    pd.DataFrame(rows).to_csv(f"{OUT}/table_external_validation.csv", index=False)

    json.dump(res, open(f"{OUT}/results.json", "w"), indent=1, default=float)
    import sklearn, xgboost, scipy
    json.dump({"script": "validation/ktas_external_validation.py", "date": time.strftime("%Y-%m-%d %H:%M:%S"), "runtime_s": round(time.time() - t0, 1),
               "seed": SEED, "imputations": M_IMP, "bootstrap": B, "python": sys.version, "platform": platform.platform(), "cpu_count": os.cpu_count(),
               "versions": {"numpy": np.__version__, "pandas": pd.__version__, "sklearn": sklearn.__version__, "xgboost": xgboost.__version__, "scipy": scipy.__version__},
               "model_file": mb.MODEL_FILE, "model_trained_here": False, "source": SRC}, open(f"{OUT}/run_metadata.json", "w"), indent=1)
    print(pd.DataFrame(rows).to_string(index=False)); print("\nDeLong (MI-pooled) model-NEWS2:", res["primary_MI"]["delong_model_minus_news2"], "\nmodel-MEWS:", res["primary_MI"]["delong_model_minus_mews"])
    print(f"\ndone in {time.time() - t0:.0f}s -> {OUT}/")

if __name__ == "__main__":
    main()
