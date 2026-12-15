"""TITCO-I (Indian trauma cohort) — cohort, clinical scores, imputation and statistics for O1.8 / O1.9.
Decisions D-38, D-39, D-41 in validation/DECISIONS.md. Pre-specified 2026-11-27, before any TITCO performance was computed.
"""
import os, sys, numpy as np, pandas as pd
from scipy import stats
from sklearn.experimental import enable_iterative_imputer  # noqa: F401
from sklearn.impute import IterativeImputer
from sklearn.linear_model import LogisticRegression

SRC = "data/TITCO-I/extracted/titco-titco-I-7075426/titco-I-full-dataset-v1.csv"
LIMITS = {"age": (0, 120), "hr": (20, 250), "sbp": (40, 300), "rr": (4, 80), "spo2": (50, 100), "gcs": (3, 15)}   # same as v3; 0 -> missing
MOI = ["fall", "rti", "assault", "railway", "burn", "other"]
IMP_COLS = ["age", "female", "hr", "sbp", "rr", "spo2", "gcs", "on_o2", "blunt"] + [f"moi_{m}" for m in MOI]   # no outcome, no hospital (D-41)


def moi_group(s):
    s = str(s).lower()
    return ("rti" if "road traffic" in s else "fall" if s.startswith("fall") else "assault" if "assault" in s else
            "railway" if "railway" in s else "burn" if "burn" in s else "other")


def load(include_preintubated=False):
    d = pd.read_csv(SRC, low_memory=False, encoding="latin-1")                     # file is latin-1, not UTF-8
    n = lambda c: pd.to_numeric(d[c], errors="coerce")
    e = pd.DataFrame({"hos": d.hos, "age": n("age"), "female": (d.sex == "Female").astype(float),
                      "hr": n("hr_1"), "sbp": n("sbp_1"), "rr": n("rr_1"), "spo2": n("spo2_1"), "gcs": n("gcs_t_1"),
                      "on_o2": d.spo2_o2_1.eq("Yes").astype(float), "blunt": d.ti.eq("Blunt").astype(float),
                      "moi": d.moi.map(moi_group), "ambulance": d.mot.eq("Ambulance"), "direct": d.tran.eq("No"),
                      "preintubated": d.intub_1.eq("Before arrival"),
                      "died": d.died.eq("Yes").astype(int),
                      "composite": ((n("licu") > 0) | d.died.eq("Yes") | d.intub_1.eq("Yes") | d.intub_1_24.eq("Yes") | (n("lov") > 0)).astype(int)})
    for c, (lo, hi) in LIMITS.items(): e[c] = e[c].where(e[c].between(lo, hi))
    for m in MOI: e[f"moi_{m}"] = (e.moi == m).astype(float)
    flow = {"titco_total": len(e), "excluded_preintubated": int(e.preintubated.sum()), "excluded_missing_outcome": int(d.died.isna().sum())}
    keep = d.died.notna() & (include_preintubated | ~e.preintubated)
    e = e[keep].reset_index(drop=True); flow["analysed"] = len(e); flow["deaths"] = int(e.died.sum())
    return e, flow


def to_v3(e):
    """Map TITCO columns to the v3 NHAMCS feature names. Temperature is not recorded (left absent -> model's imputer)."""
    import complaint_groups as cg
    x = pd.DataFrame({"age": e.age, "hr": e.hr, "sbp": e.sbp, "rr": e.rr, "spo2": e.spo2, "female": e.female})
    for g in cg.GROUPS: x[f"cc_{g}"] = float(0)
    x["cc_burns"] = (e.moi == "burn").astype(float); x["cc_trauma_injury"] = (e.moi != "burn").astype(float)
    return x


# ------------------------------------------------------------------ clinical scores (risk-oriented: higher = sicker)
def avpu_from_gcs(g):   # D-41: 15 A, 13-14 V, 9-12 P, <=8 U
    return np.select([g >= 15, g >= 13, g >= 9], [0, 1, 2], 3)


def rts(e):   # Champion et al. 1989; returned as -RTS so that higher = sicker
    g = np.select([e.gcs >= 13, e.gcs >= 9, e.gcs >= 6, e.gcs >= 4], [4, 3, 2, 1], 0)
    s = np.select([e.sbp > 89, e.sbp >= 76, e.sbp >= 50, e.sbp >= 1], [4, 3, 2, 1], 0)
    r = np.select([(e.rr >= 10) & (e.rr <= 29), e.rr > 29, e.rr >= 6, e.rr >= 1], [4, 3, 2, 1], 0)
    return -(0.9368 * g + 0.7326 * s + 0.2908 * r)


def mgap(e):  # Sartorius et al. 2010: GCS + blunt 4 + age<60 5 + SBP (>120 5, 60-120 3, <60 0); returned negated
    return -(e.gcs + 4 * e.blunt + 5 * (e.age < 60) + np.select([e.sbp > 120, e.sbp >= 60], [5, 3], 0))


def gap(e):   # Kondo et al. 2011: GCS + age<60 3 + SBP (>120 6, 60-120 4, <60 0); returned negated
    return -(e.gcs + 3 * (e.age < 60) + np.select([e.sbp > 120, e.sbp >= 60], [6, 4], 0))


def news2(e):  # RCP 2017; temperature not recorded -> 0 points; supplemental O2 +2 (missing -> air); consciousness from GCS
    rr = np.select([e.rr <= 8, e.rr <= 11, e.rr <= 20, e.rr <= 24], [3, 1, 0, 2], 3)
    sp = np.select([e.spo2 <= 91, e.spo2 <= 93, e.spo2 <= 95], [3, 2, 1], 0)
    sb = np.select([e.sbp <= 90, e.sbp <= 100, e.sbp <= 110, e.sbp <= 219], [3, 2, 1, 0], 3)
    hr = np.select([e.hr <= 40, e.hr <= 50, e.hr <= 90, e.hr <= 110, e.hr <= 130], [3, 1, 0, 1, 2], 3)
    return rr + sp + sb + hr + 2 * e.on_o2 + 3 * (avpu_from_gcs(e.gcs) > 0)


def mews(e):   # Subbe et al. 2001; temperature not recorded -> 0 points; AVPU from GCS
    sb = np.select([e.sbp <= 70, e.sbp <= 80, e.sbp <= 100, e.sbp < 200], [3, 2, 1, 0], 2)
    hr = np.select([e.hr <= 40, e.hr <= 50, e.hr <= 100, e.hr <= 110, e.hr < 130], [2, 1, 0, 1, 2], 3)
    rr = np.select([e.rr < 9, e.rr <= 14, e.rr <= 20, e.rr <= 29], [2, 0, 1, 2], 3)
    return sb + hr + rr + avpu_from_gcs(e.gcs)


def shock_index(e): return e.hr / e.sbp


SCORES = {"neg_RTS": rts, "neg_MGAP": mgap, "neg_GAP": gap, "NEWS2": news2, "MEWS": mews, "shock_index": shock_index}


# ------------------------------------------------------------------ imputation
def fit_imputer(e, seed, posterior):
    return IterativeImputer(max_iter=15, sample_posterior=posterior, random_state=seed).fit(e[IMP_COLS].astype(float))


def apply_imputer(imp, e):
    z = e.copy(); z[IMP_COLS] = imp.transform(e[IMP_COLS].astype(float))
    for c, (lo, hi) in LIMITS.items(): z[c] = z[c].clip(lo, hi)
    z["gcs"] = z.gcs.round()
    return z


def mi_sets(e, m, seed):
    """D-41: m imputations by chained equations, outcomes and hospital excluded from the imputation model."""
    return [apply_imputer(fit_imputer(e, seed + i, True), e) for i in range(m)]


# ------------------------------------------------------------------ statistics
def _midrank(x):
    J = np.argsort(x); Z = x[J]; N = len(x); T = np.zeros(N); i = 0
    while i < N:
        j = i
        while j < N and Z[j] == Z[i]: j += 1
        T[i:j] = 0.5 * (i + j - 1) + 1; i = j
    out = np.empty(N); out[J] = T; return out


def fast_delong(y, S):
    """Sun & Xu (2014) fast DeLong. S: (k scores, n). Returns AUCs (k,) and covariance (k, k)."""
    y = np.asarray(y).astype(bool); S = np.atleast_2d(np.asarray(S, float)); m, n = y.sum(), (~y).sum()
    pos, neg = S[:, y], S[:, ~y]; k = S.shape[0]
    tx = np.array([_midrank(r) for r in pos]); ty = np.array([_midrank(r) for r in neg]); tz = np.array([_midrank(r) for r in np.hstack([pos, neg])])
    auc = tz[:, :m].sum(1) / m / n - (m + 1) / 2 / n
    v01 = (tz[:, :m] - tx) / n; v10 = 1 - (tz[:, m:] - ty) / m
    cov = np.atleast_2d(np.cov(v01)) / m + np.atleast_2d(np.cov(v10)) / n
    return auc, cov


def rubin(est, var):
    est, var = np.asarray(est, float), np.asarray(var, float); m = len(est); q = est.mean(); W = var.mean()
    B = est.var(ddof=1) if m > 1 else 0.0; T = W + (1 + 1 / m) * B
    df = (m - 1) * (1 + W / ((1 + 1 / m) * B)) ** 2 if B > 0 else 1e9; t = stats.t.ppf(.975, df); se = np.sqrt(T)
    return dict(estimate=float(q), ci95=[float(q - t * se), float(q + t * se)], p_value=float(2 * stats.t.sf(abs(q / se), df)) if se > 0 else float("nan"))


def rubin_logit(est, var):
    """D-77 / M27: Rubin's rules for AUROC on the logit scale (delta-method variance), back-transformed."""
    est = np.clip(np.asarray(est, float), 1e-6, 1 - 1e-6); var = np.asarray(var, float)
    r = rubin(np.log(est / (1 - est)), var / (est * (1 - est)) ** 2); ex = lambda z: float(1 / (1 + np.exp(-z)))
    return dict(estimate=ex(r["estimate"]), ci95=[ex(r["ci95"][0]), ex(r["ci95"][1])], p_value=r["p_value"], scale="logit-pooled")


def holm(p):
    p = np.asarray(p, float); o = np.argsort(p); adj = np.empty_like(p); run = 0.0
    for r, i in enumerate(o): run = max(run, min(1.0, (len(p) - r) * p[i])); adj[i] = run
    return adj


def calibration(y, p):
    """Calibration-in-the-large (intercept with logit(p) as offset), slope, Brier, mean predicted vs observed."""
    y = np.asarray(y, float); p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6); o = np.log(p / (1 - p)); a = 0.0
    for _ in range(50):
        mu = 1 / (1 + np.exp(-(a + o))); g = (y - mu).sum(); h = (mu * (1 - mu)).sum(); a += g / h
        if abs(g / h) < 1e-10: break
    slope = float(LogisticRegression(C=np.inf, max_iter=1000).fit(o.reshape(-1, 1), y).coef_[0, 0])
    return dict(citl=float(a), slope=slope, brier=float(((p - y) ** 2).mean()), mean_pred=float(p.mean()), observed=float(y.mean()))
