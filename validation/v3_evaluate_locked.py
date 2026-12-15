"""
v3 LOCKED EVALUATION (Paper 1). Opens NHAMCS 2019-2022 ONCE, after Phase 2 froze config_v3.json. Also KTAS external.
Plan: paper/paper1-plan.md sections 6-9; decisions D-46 to D-48.

  Primary (RQ1.2)  critical outcome AUROC: model vs NEWS2, MEWS, shock index, nurse triage (non-inferiority margin 0.03), Holm
  RQ1.3            vitals-only ablation: dAUROC, continuous NRI, IDI
  RQ1.4            ALS rule (P >= t95 OR severity high/critical): under-/over-triage vs nurse (level 1-2) and NEWS2 >= 5; decision curves
  RQ1.5            calibration before/after isotonic; subgroups + equal-opportunity difference
  RQ1.6            KTAS (Korea): high-acuity AUROC (crit model and severity model) vs NEWS2/MEWS; severity metrics vs expert KTAS
  Other            severity 4-level metrics; admission + capability-need AUROCs (exploratory); Table 1; SHAP; 25-case clinician sheet (D-63)

RUN ONCE (PI):  .\\.venv\\Scripts\\python.exe validation\\v3_evaluate_locked.py --registry models\\registry\\v3_final_<stamp>
SMOKE TEST (uses development year 2018 as a stand-in test set; the real test years are NOT read; metrics not printed):
    $env:SMOKE_DIR="<scratch>"; .\\.venv\\Scripts\\python.exe validation\\v3_evaluate_locked.py --registry <smoke registry>
"""
import os, sys, json, time, argparse, hashlib, warnings, numpy as np, pandas as pd, joblib
from scipy import stats
from sklearn.metrics import roc_curve, average_precision_score, brier_score_loss
from sklearn.experimental import enable_iterative_imputer  # noqa: F401
from sklearn.impute import IterativeImputer
sys.path.insert(0, os.path.abspath(".")); sys.path.insert(0, os.path.abspath("validation"))
import v3_common as vc, v3_final, titco as tc, complaint_groups as cg  # noqa: F401
warnings.filterwarnings("ignore")

SEED = 20261127; B = 2000; M = 20; N_SHAP = 1000; MARGIN = 0.03
SMOKE = os.environ.get("SMOKE_DIR")
RES = os.path.join(SMOKE, "results_locked") if SMOKE else "results/v3_locked"
if SMOKE: B, M, N_SHAP = 20, 1, 20
RACE = {1: "NH White", 2: "NH Black", 3: "Hispanic", 4: "NH Other"}


def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()


_STATE = {"R": None, "lock": None}


def ckpt(R):   # M4 (D-75): partial results saved after each block, so a crash never loses finished work
    json.dump(R, open(f"{RES}/results_partial.json", "w"), indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else (o.item() if hasattr(o, "item") else str(o)))


def _crash_hook(et, ev, tb):   # M4 (D-75): on a crash, keep the partial results and record the error in the lock file
    import traceback
    msg = "".join(traceback.format_exception(et, ev, tb))
    try:
        if _STATE["R"] is not None: ckpt(_STATE["R"])
        if _STATE["lock"] and os.path.exists(_STATE["lock"]):
            L = json.load(open(_STATE["lock"])); L["crashed"] = msg[-4000:]; L["crashed_at"] = time.strftime("%Y-%m-%d %H:%M:%S"); json.dump(L, open(_STATE["lock"], "w"), indent=1)
    finally:
        sys.__excepthook__(et, ev, tb)


sys.excepthook = _crash_hook


def wilson(k, n):
    if n == 0: return [float("nan")] * 3
    p = k / n; z = 1.96; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d; h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [float(p), float(c - h), float(c + h)]


def auc_table(y, S):
    names = list(S); auc, cov = tc.fast_delong(y, np.vstack([S[k] for k in names])); out = {}
    for i, k in enumerate(names):
        se = np.sqrt(cov[i, i]); out[k] = {"auroc": float(auc[i]), "ci95": [float(auc[i] - 1.96 * se), float(auc[i] + 1.96 * se)]}
    return out, auc, cov, names


def boot_auprc(y, S, rng):
    idx = [rng.integers(0, len(y), len(y)) for _ in range(B)]; out = {}
    for k, s in S.items():
        bs = [average_precision_score(y[i], s[i]) for i in idx if y[i].sum() > 0]
        out[k] = {"auprc": float(average_precision_score(y, s)), "ci95": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]}
    return out


def net_benefit(y, treat, pt): n = len(y); tp = (treat & (y == 1)).sum(); fp = (treat & (y == 0)).sum(); return tp / n - fp / n * pt / (1 - pt)


def nri_idi(y, p_new, p_old):
    e, ne = y == 1, y == 0; up, down = p_new > p_old, p_new < p_old
    nri = (up[e].mean() - down[e].mean()) + (down[ne].mean() - up[ne].mean())
    idi = (p_new[e].mean() - p_old[e].mean()) - (p_new[ne].mean() - p_old[ne].mean()); return float(nri), float(idi)


def table1(D, label):
    w = D.patwt.values; r = {"cohort": label, "n": len(D)}
    def wp(mask): m = np.asarray(mask, bool); return round(100 * m.mean(), 1), round(100 * (w * m).sum() / w.sum(), 1)
    q = lambda c: f"{D[c].median():.1f} ({D[c].quantile(.25):.1f}-{D[c].quantile(.75):.1f})"
    r["age_median_iqr"] = q("age"); r["female_%_unw_w"] = wp(D.female == 1); r["ambulance_%_unw_w"] = wp(D.ambulance)
    r["children_%_unw_w"] = wp(D.age < 18)
    for c in ["hr", "sbp", "rr", "spo2", "temp_c"]: r[f"{c}_median_iqr"] = q(c); r[f"{c}_missing_%"] = round(100 * D[c].isna().mean(), 1)
    for k in range(1, 6): r[f"triage{k}_%_unw_w"] = wp(D.triage == k)
    for o in ["crit", "admit", "icu", "or_", "cath", "intub"]: r[f"{o}_%_unw_w"] = wp(D[o] == 1)
    r["trauma_%_unw_w"] = wp(D.trauma); return r


def ktas_frame():
    import ktas_external_validation as kv
    d = kv.load()
    e = pd.DataFrame({"age": d.Age.astype(float), "female": (d.Sex == 1).astype(float), "hr": d.HR, "sbp": d.SBP, "rr": d.RR, "spo2": d.Saturation,
                      "temp_c": d.BT, "cs": d.cs.astype(float), "arr": d["Arrival mode"].astype(float), "inj": (d.Injury == 2).astype(float),
                      "y4": d.y4, "y_hi": d.y_hi, "y_rn4": d.y_rn4, "group": d.Chief_complain.astype(str).map(cg.group_of)})
    for c, (lo, hi) in vc.LIMITS.items(): e[c] = e[c].where(e[c].between(lo, hi))
    for g in cg.GROUPS: e[f"cc_{g}"] = (e.group == g).astype(float)
    return e, kv


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--registry", required=True); ap.add_argument("--force-reopen", action="store_true"); a = ap.parse_args()
    t0 = time.time(); os.makedirs(RES, exist_ok=True); rng = np.random.default_rng(SEED)
    import runlog; runlog.start(os.path.join(RES, 'run.log'))   # self-logging: run with a plain command, no pipe
    cfg = json.load(open(f"{a.registry}/config_v3.json")); assert cfg.get("frozen"), "config not frozen"
    if not SMOKE and cfg.get("smoke_test"): sys.exit("REFUSED: this registry is a smoke-test registry.")
    for k, v in cfg["final_models"].items():   # frozen models must be byte-identical to what Phase 2 hashed
        assert sha(f"{a.registry}/{v['file']}") == v["sha256"], f"model {k} changed after freezing"
    # M4 (D-75): header-only schema and value-label check of the test years BEFORE the lock (no data rows read)
    sch_t = vc.schema_report({2018} if SMOKE else vc.TEST_YEARS); sch_d = vc.schema_report(vc.DEV_YEARS)
    probs = vc.schema_differences(sch_t, sch_d)
    json.dump({"test": sch_t, "dev_reference_year": max(sch_d), "problems": probs}, open(f"{RES}/schema_check.json", "w"), indent=1)
    if any("missing" in p_ for p_ in probs): sys.exit(f"REFUSED before opening the test set: required variables missing: {probs}")
    if probs: print(f"WARNING (schema_check.json): value-label differences to review: {probs}", flush=True)
    lock = f"{RES}/OPENED.json"; _STATE["lock"] = lock
    if not SMOKE:
        if os.path.exists(lock) and not a.force_reopen: sys.exit(f"REFUSED: test set already opened ({lock}). Use --force-reopen only with PI approval.")
        json.dump({"opened_at": time.strftime("%Y-%m-%d %H:%M:%S"), "config_sha256": sha(f"{a.registry}/config_v3.json"), "registry": a.registry}, open(lock, "w"), indent=1)
    Mdl = {k: joblib.load(f"{a.registry}/{v['file']}") for k, v in cfg["final_models"].items()}
    T, flow = (vc.load({2018}) if SMOKE else vc.load(vc.TEST_YEARS, allow_test=True))
    Dv, dflow = vc.load(vc.DEV_YEARS)
    if SMOKE: T = T.sample(5000, random_state=SEED).reset_index(drop=True); Dv = Dv.sample(5000, random_state=SEED)
    y = T.crit.values; t90, t95 = cfg["thresholds"]["crit_t90"], cfg["thresholds"]["crit_t95"]
    R = _STATE["R"] = {"smoke_test": bool(SMOKE), "registry": a.registry, "winner": cfg["winner"], "test_flow": flow, "n_test": int(len(T)), "events": int(y.sum())}

    # ---------------- predictions and comparators (comparator vitals imputed with the frozen development imputer)
    p_raw, p = Mdl["crit"].proba_raw(T), Mdl["crit"].proba(T); pv = Mdl["crit_vitals"].proba(T)
    p_call = Mdl["crit_call"].proba(T) if "crit_call" in Mdl else None          # D-77 / M1: Tier-1 dispatch-time model
    Ps = Mdl["sev"].proba_matrix(T); sev_pred = Ps.argmax(1)
    Z = Mdl["crit"].impute(Mdl["crit"].design(T)); E = pd.DataFrame(Z[:, :len(vc.NUM)], columns=vc.NUM)
    S = {"model": p, "model_vitals_only": pv, "NEWS2": vc.news2(E), "MEWS": vc.mews(E), "shock_index": vc.shock_index(E).values,
         "nurse_triage": (6 - T.triage).values.astype(float)}
    if p_call is not None: S["model_call"] = p_call
    R["comparator_definitions"] = {"NEWS2": "NEWS2 physiological components only (no consciousness, no supplemental-oxygen term; not recorded in NHAMCS)",
                                   "MEWS": "MEWS without AVPU", "nurse_triage": "ED nurse triage level (in-ED reference; incorporation bias for intubation/CPR, see D-77)",
                                   "model_call": "Tier-1 dispatch-time model: age, sex, complaint (D-77 / M1)"}   # M8
    R["table1"] = [table1(Dv, "development 2011-2018"), table1(T, "test (smoke stand-in)" if SMOKE else "test 2019-2022")]

    # ---------------- RQ1.2 discrimination
    at, auc, cov, names = auc_table(y, S); R["auroc"] = at; R["auprc"] = boot_auprc(y, S, rng)
    comp = [n for n in names if n != "model"]; diffs = {}
    for n in comp:
        i = names.index(n); d = auc[0] - auc[i]; se = np.sqrt(cov[0, 0] + cov[i, i] - 2 * cov[0, i])
        diffs[n] = {"diff": float(d), "ci95": [float(d - 1.96 * se), float(d + 1.96 * se)], "p": float(2 * stats.norm.sf(abs(d / se))) if se > 0 else float("nan")}
    FAM = {"primary": ["NEWS2", "nurse_triage"], "secondary": ["MEWS", "shock_index"], "ablation": ["model_vitals_only", "model_call"]}   # D-77 / M7
    for fam, members in FAM.items():
        mm = [n for n in members if n in diffs]
        for n, ph in zip(mm, tc.holm([diffs[n]["p"] for n in mm])): diffs[n]["p_holm"] = float(ph); diffs[n]["holm_family"] = fam
    diffs["nurse_triage"]["note"] = "difference with 95% CI reported; no non-inferiority claim (margin not justified; audit M7, D-77)"
    R["model_minus"] = diffs
    # D-77 / M9: cluster bootstrap (hospitals within survey year) for AUROC and primary differences
    from sklearn.metrics import roc_auc_score as _auc
    cl = T.cluster.values; ucl = np.unique(cl); idx_by = {c_: np.flatnonzero(cl == c_) for c_ in ucl}; rb = np.random.default_rng(SEED + 3); bc = {k_: [] for k_ in ("model", "NEWS2", "nurse_triage", "d_NEWS2", "d_nurse_triage")}
    for _ in range(B):
        ii = np.concatenate([idx_by[c_] for c_ in rb.choice(ucl, len(ucl), replace=True)]); yy = y[ii]
        if yy.min() == yy.max(): continue
        a_m, a_n, a_t = _auc(yy, S["model"][ii]), _auc(yy, S["NEWS2"][ii]), _auc(yy, S["nurse_triage"][ii])
        for k_, v_ in (("model", a_m), ("NEWS2", a_n), ("nurse_triage", a_t), ("d_NEWS2", a_m - a_n), ("d_nurse_triage", a_m - a_t)): bc[k_].append(v_)
    R["cluster_bootstrap"] = {"unit": "hospital within survey year (HOSPCODE)", "n_clusters": int(len(ucl)), "B": B,
                              **{k_: [float(np.mean(v_)), float(np.percentile(v_, 2.5)), float(np.percentile(v_, 97.5))] for k_, v_ in bc.items() if v_}}
    amb_m = T.ambulance.values.astype(bool)
    if amb_m.sum() > 20 and y[amb_m].sum() > 5:   # D-77 / M9: ambulance arrivals = co-primary population
        Sa = {k_: np.asarray(v_)[amb_m] for k_, v_ in S.items()}; at_a, auc_a, cov_a, nm_a = auc_table(y[amb_m], Sa); da = {}
        for n in FAM["primary"]:
            i = nm_a.index(n); d = auc_a[0] - auc_a[i]; se = np.sqrt(cov_a[0, 0] + cov_a[i, i] - 2 * cov_a[0, i])
            da[n] = {"diff": float(d), "ci95": [float(d - 1.96 * se), float(d + 1.96 * se)], "p": float(2 * stats.norm.sf(abs(d / se))) if se > 0 else float("nan")}
        for n, ph in zip(FAM["primary"], tc.holm([da[n]["p"] for n in FAM["primary"]])): da[n]["p_holm"] = float(ph)
        R["ambulance_coprimary"] = {"n": int(amb_m.sum()), "events": int(y[amb_m].sum()), "auroc": at_a, "model_minus": da}
    # D-77 / M7: sensitivity outcome without intubation/CPR (ICU or death), removes incorporation bias against nurse triage
    y2 = T.crit_icu_death.values
    if 0 < y2.sum() < len(y2):
        at2, auc2, cov2, nm2 = auc_table(y2, {k_: S[k_] for k_ in ("model", "NEWS2", "nurse_triage")}); R["sensitivity_icu_or_death"] = {"events": int(y2.sum()), "auroc": at2}
    ckpt(R)

    # ---------------- RQ1.3 complaint value; RQ1.5 calibration
    nri, idi = nri_idi(y, p, pv); bs = [nri_idi(y[i], p[i], pv[i]) for i in (rng.integers(0, len(y), len(y)) for _ in range(min(B, 500)))]
    R["complaint_value"] = {"delta_auroc": diffs["model_vitals_only"], "nri": nri, "nri_ci95": list(np.percentile([b[0] for b in bs], [2.5, 97.5])),
                            "idi": idi, "idi_ci95": list(np.percentile([b[1] for b in bs], [2.5, 97.5]))}
    R["calibration"] = {"before_recalibration": tc.calibration(y, p_raw), "after_recalibration": tc.calibration(y, p)}

    # ---------------- RQ1.4 thresholds, ALS rule, decision curves
    thr = {}
    for nm, t in [("t90", t90), ("t95", t95)]:
        pos = p >= t; tp, fn, fp, tn = (pos & (y == 1)).sum(), (~pos & (y == 1)).sum(), (pos & (y == 0)).sum(), (~pos & (y == 0)).sum()
        thr[nm] = {"threshold": t, "sensitivity": wilson(tp, tp + fn), "specificity": wilson(tn, tn + fp), "ppv": wilson(tp, tp + fp), "npv": wilson(tn, tn + fn)}
        # D-61 (PI 2026-11-27): accuracy, precision (= PPV), recall (= sensitivity) and F1 also reported; F1 CI by percentile bootstrap
        f1 = lambda yy, pp: (2 * (pp & (yy == 1)).sum()) / max(1, 2 * (pp & (yy == 1)).sum() + (pp & (yy == 0)).sum() + (~pp & (yy == 1)).sum())
        br = np.random.default_rng(SEED); bs_f1 = [f1(y[ix], pos[ix]) for ix in (br.integers(0, len(y), len(y)) for _ in range(B))]
        thr[nm].update({"accuracy": wilson(tp + tn, len(y)), "precision": thr[nm]["ppv"], "recall": thr[nm]["sensitivity"],
                        "f1": [float(f1(y, pos))] + [float(v) for v in np.percentile(bs_f1, [2.5, 97.5])], "confusion": {"tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn)}})
    R["thresholds"] = thr
    ckpt(R)

    # ---------------- D-72 / O1.11 (A1): split-conformal "review" flag, class-conditional (Mondrian), alpha = 0.05.
    # Calibration = Phase-2 development out-of-fold RAW scores (never test data). Nonconformity: 1 - p for class 1, p for class 0.
    ALPHA = 0.05
    oof_raw = np.load(f"{a.registry}/crit/oof_seed0.npy"); y_dev = np.load(f"{a.registry}/crit/y_dev.npy")
    def cq(s):
        n_ = len(s); k_ = int(np.ceil((n_ + 1) * (1 - ALPHA))); return float(np.sort(s)[min(k_, n_) - 1])
    q1, q0 = cq(1 - oof_raw[y_dev == 1]), cq(oof_raw[y_dev == 0])
    in1, in0 = (1 - p_raw) <= q1, p_raw <= q0
    lab = np.where(in1 & ~in0, "critical", np.where(in0 & ~in1, "non-critical", "review"))
    amb = T.ambulance.values.astype(bool)
    curve = {}
    for al in (0.01, 0.025, 0.05, 0.10):   # D-77 / M5: review share vs alpha (no single alpha is assumed acceptable)
        k1 = int(np.ceil((int((y_dev == 1).sum()) + 1) * (1 - al))); k0 = int(np.ceil((int((y_dev == 0).sum()) + 1) * (1 - al)))
        a1 = float(np.sort(1 - oof_raw[y_dev == 1])[min(k1, int((y_dev == 1).sum())) - 1]); a0 = float(np.sort(oof_raw[y_dev == 0])[min(k0, int((y_dev == 0).sum())) - 1])
        j1, j0 = (1 - p_raw) <= a1, p_raw <= a0
        curve[str(al)] = {"coverage_critical": float(j1[y == 1].mean()), "coverage_noncritical": float(j0[y == 0].mean()), "share_review": float((j1 == j0).mean())}
    pos_cal = np.sort(oof_raw[y_dev == 1]); n1 = len(pos_cal)   # D-77 / N2: conformal false-negative-rate control (alpha = 0.05) on positives
    lam = float(pos_cal[max(0, int(np.floor((n1 + 1) * ALPHA)) - 1)]) if n1 else float("nan")
    R["conformal_fnr_control"] = {"alpha": ALPHA, "lambda": lam, "test_fnr": wilson(int((p_raw[y == 1] < lam).sum()), int((y == 1).sum())), "share_flagged": float((p_raw >= lam).mean()),
                                  "note": "finite-sample conformal risk control of the false-negative rate; exchangeability approximate under temporal shift (D-77)"}
    R["conformal"] = {"alpha": ALPHA, "alpha_curve": curve, "target": "per-class coverage 1 - alpha within +/- 0.02 (pre-specified, D-77)",
                      "method": "split conformal, class-conditional (Mondrian); calibration = Phase-2 development cross-fitted 5-seed-averaged out-of-fold raw scores (same score type as the final model; D-77/M5); approximate under temporal shift",
                      "n_calibration": int(len(y_dev)), "q_class1": q1, "q_class0": q0,
                      "coverage_critical": wilson(int(in1[y == 1].sum()), int((y == 1).sum())), "coverage_noncritical": wilson(int(in0[y == 0].sum()), int((y == 0).sum())),
                      "share": {k: float((lab == k).mean()) for k in ("critical", "non-critical", "review")},
                      "critical_rate_by_label": {k: (float(y[lab == k].mean()) if (lab == k).any() else None) for k in ("critical", "non-critical", "review")},
                      "ambulance_arrivals": {"coverage_critical": wilson(int(in1[(y == 1) & amb].sum()), int(((y == 1) & amb).sum())),
                                             "share_review": float((lab[amb] == "review").mean()) if amb.any() else None}}

    # ---------------- D-72 (A2): robustness to vital signs missing in the field (no retraining; the frozen development imputer fills them)
    from sklearn.metrics import roc_auc_score
    rob = {"none_missing": float(roc_auc_score(y, p))}
    for c_ in ["hr", "sbp", "rr", "spo2", "temp_c"]:
        Tm = T.copy(); Tm[c_] = np.nan; rob[f"{c_}_all_missing"] = float(roc_auc_score(y, Mdl["crit"].proba(Tm)))
    r3 = np.random.default_rng(SEED + 11); Tm = T.copy()
    for c_, fr in {"spo2": 0.602, "rr": 0.415, "sbp": 0.203, "hr": 0.113}.items(): Tm.loc[r3.random(len(Tm)) < fr, c_] = np.nan
    Tm["temp_c"] = np.nan; rob["titco_like_pattern"] = float(roc_auc_score(y, Mdl["crit"].proba(Tm)))
    R["missing_vitals_robustness"] = {"auroc": rob, "pattern": "TITCO-I missingness: SpO2 60.2%, RR 41.5%, SBP 20.3%, HR 11.3%, temperature absent (seeded random masking)"}

    # ---------------- D-72 (A6): AIIMS Triage Protocol benchmark. Published ATP red: sensitivity 96.2%, specificity 56.8% for 24-h death,
    # adult non-trauma ED, New Delhi (Singh SK 2022). Here: our model's specificity at the same sensitivity. Different population and outcome,
    # and the operating point is chosen on the test data (descriptive only, not a head-to-head comparison).
    t_dev962 = cfg["thresholds"].get("crit_t962")   # D-77 / M11: operating point fixed on DEVELOPMENT data (primary); test-derived kept as secondary
    v_ = np.sort(p[y == 1]); t_atp = float(v_[int(np.floor((1 - 0.962) * len(v_)))]) if t_dev962 is None else float(t_dev962); pos_ = p >= t_atp
    R["atp_benchmark"] = {"threshold_source": "development (crit_t962)" if t_dev962 is not None else "test (fallback)", "threshold_at_sens_0.962": t_atp, "sensitivity": wilson(int((pos_ & (y == 1)).sum()), int((y == 1).sum())),
                          "specificity": wilson(int((~pos_ & (y == 0)).sum()), int((y == 0).sum())), "share_flagged": float(pos_.mean()),
                          "published_ATP_red": {"sensitivity_24h_death": 0.962, "specificity_24h_death": 0.568, "sensitivity_24h_ICU": 0.985, "specificity_24h_ICU": 0.596,
                                                "population": "AIIMS New Delhi ED, adults >= 14 y, non-trauma, n = 13,754", "source": "singhsk2022"},
                          "note": "different population and outcome; descriptive benchmark, not head-to-head (D-71, D-72)"}
    als = {"sanjeevani_rule": (p >= t95) | (sev_pred >= 2), "nurse_level_1_2": (T.triage <= 2).values, "NEWS2_ge_5": S["NEWS2"] >= 5}
    if p_call is not None and "crit_call_t95" in cfg["thresholds"]: als["sanjeevani_call_rule"] = p_call >= cfg["thresholds"]["crit_call_t95"]   # D-77 / M1
    UT_MAX = 0.10   # D-77 / M6, D-80: upper 95% CI of missed critical outcomes <= 10% (confirmed by the PI 2026-11-27)
    R["als"] = {k: {"als_rate": float(v.mean()), "missed_critical_outcome": wilson(int((~v & (y == 1)).sum()), int(y.sum())),
                    "criterion_upper_ci_le_0.10": bool(wilson(int((~v & (y == 1)).sum()), int(y.sum()))[2] <= UT_MAX),
                    "false_positive_rate": wilson(int((v & (y == 0)).sum()), int((y == 0).sum())),
                    "als_without_critical_outcome": wilson(int((v & (y == 0)).sum()), int(v.sum()))} for k, v in als.items()}
    R["als_note"] = "critical-outcome sensitivity of the ALS rule; no ALS-need label exists; ACS undertriage <= 5% is contextual only (trauma-centre benchmark) (D-77/M6)"
    pts = np.round(np.arange(0.02, 0.301, 0.01), 2)
    R["decision_curve"] = {"threshold": pts.tolist(), "model": [net_benefit(y, p >= t, t) for t in pts], "model_vitals_only": [net_benefit(y, pv >= t, t) for t in pts],
                           "treat_all": [net_benefit(y, np.ones_like(y, bool), t) for t in pts],
                           **{k: [net_benefit(y, v, t) for t in pts] for k, v in als.items()}}

    # ---------------- severity (key secondary) and other outcomes
    import ktas_external_validation as kv
    R["severity"] = kv.metrics4(T.sev.values, sev_pred)
    R["other_outcomes_auroc"] = {}
    for o in ["admit", "icu", "or_", "cath", "intub"]:
        if o in Mdl and T[o].sum() >= 10:
            a_, c_ = tc.fast_delong(T[o].values, Mdl[o].proba(T)); se = np.sqrt(c_[0, 0])
            R["other_outcomes_auroc"][o] = {"auroc": float(a_[0]), "ci95": [float(a_[0] - 1.96 * se), float(a_[0] + 1.96 * se)], "events": int(T[o].sum())}

    # ---------------- subgroups and fairness
    groups = {"ambulance arrivals": T.ambulance, "children <18": T.age < 18, "adults >=18": T.age >= 18, "age >=65": T.age >= 65,
              "female": T.female == 1, "male": T.female == 0, "trauma complaints": T.trauma, "medical complaints": ~T.trauma,
              "COVID years 2020-21": T.year.isin([2020, 2021]), "non-COVID years": ~T.year.isin([2020, 2021]),
              "excluding transfers-in": T.transfer_in != True, **{f"race: {v}": T.race == k for k, v in RACE.items()}}  # noqa: E712
    sub = {}
    for g, m in groups.items():
        m = np.asarray(m.fillna(False) if hasattr(m, "fillna") else m, bool); yy = y[m]
        if m.sum() < 50 or yy.sum() < 10 or yy.sum() == m.sum(): sub[g] = {"n": int(m.sum()), "events": int(yy.sum()), "note": "too few events"}; continue
        at_g, *_ = auc_table(yy, {"model": p[m], "NEWS2": S["NEWS2"][m], "nurse_triage": S["nurse_triage"][m]})
        sub[g] = {"n": int(m.sum()), "events": int(yy.sum()), **{f"auroc_{k}": v for k, v in at_g.items()},
                  "observed_to_expected": float(yy.mean() / p[m].mean()), "sensitivity_t95": float((p[m][yy == 1] >= t95).mean())}
    eo = {}
    for attr, keys in {"sex": ["female", "male"], "age": ["children <18", "adults >=18"], "race": [f"race: {v}" for v in RACE.values()]}.items():
        s_ = [sub[k]["sensitivity_t95"] for k in keys if "sensitivity_t95" in sub.get(k, {})]
        eo[attr] = float(max(s_) - min(s_)) if len(s_) > 1 else None
    R["subgroups"] = sub; R["equal_opportunity_difference_t95"] = eo

    # ---------------- RQ1.6 KTAS external (multiple imputation, labels excluded; Rubin pooling)
    K, kvm = ktas_frame(); per = []; sevm = []
    impcols = ["age", "female", "hr", "sbp", "rr", "spo2", "temp_c", "cs", "arr", "inj"]
    for i in range(M):
        Ki = K.copy(); Ki[impcols] = IterativeImputer(max_iter=15, sample_posterior=True, random_state=SEED + i).fit_transform(K[impcols])
        for c, (lo, hi) in vc.LIMITS.items(): Ki[c] = Ki[c].clip(lo, hi)
        Pk = Mdl["sev"].proba_matrix(Ki); Sk = {"crit_model": Mdl["crit"].proba(Ki), "severity_model_P(high+critical)": Pk[:, 2] + Pk[:, 3],
                                                "NEWS2": vc.news2(Ki, cs=Ki.cs.round()), "MEWS": vc.mews(Ki, cs=Ki.cs.round())}
        a_, c_ = tc.fast_delong(K.y_hi.values, np.vstack(list(Sk.values()))); per.append((list(Sk), a_, c_)); sevm.append(kvm.metrics4(K.y4.values, Pk.argmax(1)))
    nm = per[0][0]
    R["ktas"] = {"n": int(len(K)), "high_acuity_events": int(K.y_hi.sum()), "imputations": M,
                 "auroc_high_acuity": {n: tc.rubin([x[1][j] for x in per], [x[2][j, j] for x in per]) for j, n in enumerate(nm)},
                 "severity_vs_expert_mean_over_imputations": {k: float(np.mean([s[k] for s in sevm])) for k in sevm[0] if isinstance(sevm[0][k], (int, float))},
                 "nurse_KTAS_RN_vs_expert": kvm.metrics4(K.y4.values, K.y_rn4.values)}

    # ---------------- SHAP (raw probability of the averaged seed models, on imputed inputs) + clinician review sheet
    import shap
    feats = Mdl["crit"].feats; Zc = Mdl["crit"].impute(Mdl["crit"].design(T))
    f = lambda X: np.mean([m.predict_proba(X)[:, 1] for m in Mdl["crit"].models], axis=0)
    bg = Zc[rng.choice(len(Zc), min(100, len(Zc)), replace=False)]
    if cfg["winner"] in ("random_forest", "xgboost", "lightgbm", "catboost"):   # D-48: exact, fast TreeSHAP averaged over seed models
        tex = [shap.TreeExplainer(m) for m in Mdl["crit"].models]
        def explain(X):
            vs = []
            for t_ in tex:
                v_ = np.asarray(t_.shap_values(X)); v_ = v_[1] if (v_.ndim == 3 and v_.shape[0] == 2) else (v_[..., 1] if v_.ndim == 3 else v_); vs.append(v_)
            return np.mean(vs, axis=0)
        R["shap_scale"] = "TreeSHAP, native output scale (log-odds for boosted trees, probability for random forest)"
    else:
        pex = shap.Explainer(f, shap.maskers.Independent(bg), algorithm="permutation", seed=SEED)
        explain = lambda X: pex(X).values; R["shap_scale"] = "permutation SHAP on predicted probability"
    si = rng.choice(len(Zc), min(N_SHAP, len(Zc)), replace=False); sv = explain(Zc[si])
    R["shap_mean_abs"] = dict(sorted({k: float(v) for k, v in zip(feats, np.abs(sv).mean(0))}.items(), key=lambda kv_: -kv_[1]))
    # D-62 explainability outputs promised in V3_PLAN section 7 / paper1-plan section 8 (a separate RNG, so the clinician-case draw is unchanged)
    pd.DataFrame(np.hstack([Zc[si], sv]), columns=[f"x_{k}" for k in feats] + [f"shap_{k}" for k in feats]).to_csv(f"{RES}/shap_values_sample.csv.gz", index=False)
    grp_ = lambda k: "complaint group" if k.startswith("cc_") else ("sex" if k == "female" else ("age" if k == "age" else "vital signs"))
    gi = {}
    for j, k in enumerate(feats): gi[grp_(k)] = gi.get(grp_(k), 0.0) + float(np.abs(sv[:, j]).mean())
    R["shap_grouped_mean_abs"] = gi   # sum of mean |SHAP| over the features of each group
    if cfg["winner"] in ("random_forest", "xgboost", "lightgbm", "catboost") and len(tex) > 1:   # stability of the explanation across the seed models
        r2 = np.random.default_rng(SEED + 7); sj = r2.choice(len(Zc), min(300, len(Zc)), replace=False); per = []
        for t_ in tex:
            v_ = np.asarray(t_.shap_values(Zc[sj])); v_ = v_[1] if (v_.ndim == 3 and v_.shape[0] == 2) else (v_[..., 1] if v_.ndim == 3 else v_); per.append(np.abs(v_).mean(0))
        rho = [stats.spearmanr(per[i], per[j]).correlation for i in range(len(per)) for j in range(i + 1, len(per))]
        R["shap_seed_stability_spearman"] = {"mean": float(np.mean(rho)), "min": float(np.min(rho)), "n_pairs": len(rho), "n_rows": int(len(sj))}
    else:
        R["shap_seed_stability_spearman"] = "not computed (single model or permutation SHAP)"
    # D-65 / O1.10 pre-specified clinical direction check: Spearman(input value, SHAP value) must have the clinically expected sign.
    # SBP is checked only in the hypotension range (<= 120 mmHg), because risk is U-shaped above it; temperature is U-shaped and not checked.
    expect = {"spo2": (-1, None), "rr": (1, None), "hr": (1, None), "age": (1, None), "sbp": (-1, 120.0)}; dcheck = {}
    for k, (sg, cap_) in expect.items():
        if k not in feats: continue
        j = feats.index(k); xv, svj = Zc[si][:, j], sv[:, j]; m_ = xv <= cap_ if cap_ is not None else np.ones(len(xv), bool)
        r_ = stats.spearmanr(xv[m_], svj[m_]).correlation if m_.sum() > 10 else float("nan")
        dcheck[k] = {"expected_sign": sg, "range": f"<= {cap_}" if cap_ else "all", "spearman_value_vs_shap": float(r_), "agrees": bool(np.sign(r_) == sg), "n": int(m_.sum())}
    R["shap_clinical_direction_check"] = dcheck
    strata = {"TP": (p >= t95) & (y == 1), "FN": (p < t95) & (y == 1), "FP": (p >= t95) & (y == 0), "TN": (p < t95) & (y == 0)}
    want = {"TP": 7, "FN": 6, "FP": 5, "TN": 7}; pick = []   # D-63: 25 cases (PI 2026-11-27); missed critical patients kept relatively frequent
    for s, k in want.items():
        ids = np.flatnonzero(strata[s]); pick += [(s, i) for i in rng.choice(ids, min(k, len(ids)), replace=False)] if len(ids) else []
    rng.shuffle(pick); ids = np.array([i for _, i in pick]); svc = explain(Zc[ids])
    rows, key = [], []
    for c, ((s, i), v) in enumerate(zip(pick, svc), 1):
        top = np.argsort(-np.abs(v))[:3]
        rows.append({"case": c, "age": T.age[i], "sex": "F" if T.female[i] == 1 else "M", "HR": T.hr[i], "SBP": T.sbp[i], "RR": T.rr[i], "SpO2": T.spo2[i],
                     "Temp_C": round(T.temp_c[i], 1) if pd.notna(T.temp_c[i]) else None, "complaint_group": T.group[i], "reason_for_visit": T.rfv1_text[i],
                     "model_risk_%": round(100 * p[i], 1), "ambulance_decision": "ALS" if ((p[i] >= t95) or (sev_pred[i] >= 2)) else "BLS",
                     **{f"reason_{j + 1}": f"{feats[t]} ({'raises' if v[t] > 0 else 'lowers'} risk)" for j, t in enumerate(top)},
                     "Q1_agree_with_decision(Y/N)": "", "Q2_reasons_clinically_sensible(Y/N)": "", "Q3_comments": ""})
        key.append({"case": c, "stratum": s, "critical_outcome": int(y[i])})
    pd.DataFrame(rows).to_csv(f"{RES}/clinician_review_sheet.csv", index=False); pd.DataFrame(key).to_csv(f"{RES}/clinician_review_KEY_do_not_share.csv", index=False)

    # ---------------- figures
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    plt.figure(figsize=(5.6, 4.8))
    for k, s in S.items(): fp_, tp_, _ = roc_curve(y, s); plt.plot(fp_, tp_, label=f"{k} ({R['auroc'][k]['auroc']:.3f})")
    plt.plot([0, 1], [0, 1], "k--", lw=.7); plt.xlabel("1 - specificity"); plt.ylabel("Sensitivity"); plt.legend(fontsize=7); plt.title("Critical outcome, locked test", fontsize=9)
    plt.tight_layout(); plt.savefig(f"{RES}/fig_roc.png", dpi=200); plt.close()
    plt.figure(figsize=(4.8, 4.6)); plt.plot([0, .5], [0, .5], "k--", lw=.7)
    for lab, q in [("before recalibration", p_raw), ("after recalibration", p)]:
        g = pd.DataFrame({"p": q, "y": y}); g["b"] = pd.qcut(g.p.rank(method="first"), 10, labels=False); g = g.groupby("b").mean(); plt.plot(g.p, g.y, "o-", label=lab)
    plt.xlabel("Predicted risk"); plt.ylabel("Observed rate"); plt.legend(fontsize=8); plt.title("Calibration (deciles)", fontsize=9); plt.tight_layout(); plt.savefig(f"{RES}/fig_calibration.png", dpi=200); plt.close()
    plt.figure(figsize=(5.6, 4.4))
    for k in ["model", "model_vitals_only", "treat_all", "sanjeevani_rule", "nurse_level_1_2", "NEWS2_ge_5"]: plt.plot(pts, R["decision_curve"][k], label=k)
    plt.axhline(0, color="k", lw=.7); plt.ylim(-0.01, max(0.02, y.mean() * 1.2)); plt.xlabel("Threshold probability"); plt.ylabel("Net benefit"); plt.legend(fontsize=7)
    plt.tight_layout(); plt.savefig(f"{RES}/fig_decision_curve.png", dpi=200); plt.close()
    sg = [(g, v["auroc_model"]) for g, v in sub.items() if "auroc_model" in v]
    plt.figure(figsize=(5.6, 0.35 * len(sg) + 1))
    for j, (g, v) in enumerate(sg): plt.errorbar(v["auroc"], j, xerr=[[v["auroc"] - v["ci95"][0]], [v["ci95"][1] - v["auroc"]]], fmt="o", color="#0b6b62")
    plt.yticks(range(len(sg)), [g for g, _ in sg], fontsize=7); plt.axvline(R["auroc"]["model"]["auroc"], ls="--", color="grey"); plt.xlabel("AUROC (95% CI)")
    plt.tight_layout(); plt.savefig(f"{RES}/fig_subgroups.png", dpi=200); plt.close()
    top = list(R["shap_mean_abs"].items())[:15]
    plt.figure(figsize=(5.2, 4.4)); plt.barh([k for k, _ in top][::-1], [v for _, v in top][::-1], color="#0b6b62"); plt.xlabel("mean |SHAP|")
    plt.tight_layout(); plt.savefig(f"{RES}/fig_shap.png", dpi=200); plt.close()
    shap.summary_plot(sv, Zc[si], feature_names=feats, max_display=15, show=False)   # D-62 beeswarm: direction and size of each effect
    plt.gcf().set_size_inches(6.4, 5.2); plt.tight_layout(); plt.savefig(f"{RES}/fig_shap_beeswarm.png", dpi=200); plt.close()
    vit = [k for k in ["age", "hr", "sbp", "rr", "spo2", "temp_c"] if k in feats]
    fig, ax = plt.subplots(2, 3, figsize=(10, 6))   # D-62 dependence plots: SHAP value vs input value (imputed), one per vital sign
    for a_, k in zip(ax.ravel(), vit):
        j = feats.index(k); a_.scatter(Zc[si][:, j], sv[:, j], s=4, alpha=.4, color="#0b6b62"); a_.axhline(0, color="k", lw=.5); a_.set_xlabel(k); a_.set_ylabel("SHAP")
    plt.suptitle(f"SHAP dependence, critical outcome ({R['shap_scale']})", fontsize=8); plt.tight_layout(); plt.savefig(f"{RES}/fig_shap_dependence.png", dpi=200); plt.close()

    # ---------------- save
    pd.DataFrame({"crit": y, "p_model": p, "p_model_raw": p_raw, "p_vitals_only": pv, **{f"p_sev{k}": Ps[:, k] for k in range(4)},
                  "news2": S["NEWS2"], "mews": S["MEWS"], "nurse_triage": T.triage.values, "year": T.year.values}).to_csv(f"{RES}/test_predictions.csv.gz", index=False)
    pd.DataFrame(R["table1"]).T.to_csv(f"{RES}/table1.csv", header=False)
    R["runtime_min"] = round((time.time() - t0) / 60, 2); R["config_sha256"] = sha(f"{a.registry}/config_v3.json")
    json.dump(R, open(f"{RES}/results_v3_locked.json", "w"), indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else (o.item() if hasattr(o, "item") else str(o)))
    if SMOKE: print(f"SMOKE OK: results, 5 figures, clinician sheet written to {RES} in {R['runtime_min']} min (metrics deliberately not printed)")
    else:
        print(json.dumps({"auroc": R["auroc"], "model_minus": R["model_minus"], "als": R["als"], "ktas": R["ktas"]["auroc_high_acuity"]}, indent=1, default=str))


if __name__ == "__main__":
    main()
