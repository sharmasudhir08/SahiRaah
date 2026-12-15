"""
O1.8 / RQ1.7 (PI approved 2026-11-27): external validation of the FROZEN v3 NHAMCS model, applied UNCHANGED, in Indian
trauma patients (TITCO-I). Decisions D-38, D-39, D-41. No fitting of any model on TITCO happens here.

  Primary outcome   : in-hospital death. Secondary (exploratory): composite ICU|death|intubation|ventilation.
  Primary analysis  : multiple imputation (m = 20), patients intubated before arrival excluded.
  Comparators       : NEWS2, MEWS, shock index, RTS, MGAP, GAP (risk-oriented). DeLong (fast, Sun & Xu) per imputation,
                      pooled with Rubin's rules; model-vs-comparator differences Holm-corrected.
  Sensitivity       : complete cases; including pre-arrival intubation.
  Subgroups         : arrived by ambulance; direct (not transferred) admissions. Pooled across hospitals only (TITCO policy).

RUN ONLY ONCE, after Phase 2 has frozen config_v3.json (PI runs it):
    .\\.venv\\Scripts\\python.exe validation\\titco_external_validation.py --model models\\registry\\<v3_final>\\final_model.joblib
SMOKE TEST (stand-in model, 1,500 patients, m = 2, metrics NOT printed):
    $env:TITCO_SMOKE_DIR="<scratch>"; .\\.venv\\Scripts\\python.exe validation\\titco_external_validation.py --model <stand-in.joblib>
"""
import os, sys, json, time, argparse, hashlib, numpy as np, pandas as pd, joblib
from sklearn.metrics import roc_auc_score
sys.path.insert(0, os.path.abspath("validation"))
import titco as tc, v3_final  # noqa: F401  (FinalModel class must be importable for joblib)

SEED = 20261127; M = 20; SMOKE = os.environ.get("TITCO_SMOKE_DIR"); RES = os.path.join(SMOKE, "results") if SMOKE else "results/titco_external"


def analyse(e, model, m, label, outcome="died"):
    y = e[outcome].values; sets = tc.mi_sets(e, m, SEED) if m else [e]
    names = ["model"] + list(tc.SCORES); per = []; spec962 = []
    for z in sets:
        S = np.vstack([model.proba(tc.to_v3(z))] + [np.asarray(f(z), float) for f in tc.SCORES.values()])
        auc, cov = tc.fast_delong(y, S); cal = tc.calibration(y, S[0]); per.append((auc, cov, cal))
        v_ = np.sort(S[0][y == 1]); t_ = v_[int(np.floor((1 - 0.962) * len(v_)))]; spec962.append(float((S[0][y == 0] < t_).mean()))   # D-72 (A6)
    out = {"label": label, "outcome": outcome, "n": int(len(y)), "events": int(y.sum()), "imputations": len(sets), "auroc": {}, "model_minus": {}}
    for i, nm in enumerate(names):
        out["auroc"][nm] = tc.rubin_logit([a[i] for a, _, _ in per], [c[i, i] for _, c, _ in per])   # D-77 / M27: logit-scale pooling
    for i, nm in enumerate(names[1:], 1):
        out["model_minus"][nm] = tc.rubin([a[0] - a[i] for a, _, _ in per], [c[0, 0] + c[i, i] - 2 * c[0, i] for _, c, _ in per])
    ph = tc.holm([out["model_minus"][nm]["p_value"] for nm in names[1:]])
    for nm, p in zip(names[1:], ph): out["model_minus"][nm]["p_holm"] = float(p)
    out["calibration_model"] = {k: float(np.mean([c[k] for _, _, c in per])) for k in per[0][2]}
    out["atp_benchmark_specificity_at_sens_0.962"] = {"mean_over_imputations": float(np.mean(spec962)), "published_ATP_red_specificity": 0.568,
                                                       "note": "AIIMS Triage Protocol (Singh SK 2022): adult non-trauma, 24-h death; descriptive only (D-72)"}
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--model", required=True); ap.add_argument("--force-rerun", action="store_true"); a = ap.parse_args()
    if not SMOKE and not os.path.exists(os.path.join(os.path.dirname(a.model), "..", "config_v3.json")) and not os.path.exists(os.path.join(os.path.dirname(a.model), "config_v3.json")):
        sys.exit("REFUSED: no frozen config_v3.json next to the model. Run Phase 2 first (pre-specification).")
    t0 = time.time(); os.makedirs(RES, exist_ok=True); model = joblib.load(a.model)
    lock = os.path.join(RES, "RUN_ONCE.json")   # D-77 / M27: run-once lock for the final external validation
    if not SMOKE:
        if os.path.exists(lock) and "--force-rerun" not in sys.argv: sys.exit(f"REFUSED: TITCO external validation already run ({lock}). Re-run only with PI approval (--force-rerun).")
        json.dump({"run_at": time.strftime("%Y-%m-%d %H:%M:%S"), "model": a.model}, open(lock, "w"), indent=1)
    import runlog; runlog.start(os.path.join(RES, 'run.log'))   # self-logging: run with a plain command, no pipe
    e, flow = tc.load(); ei, _ = tc.load(include_preintubated=True); m = M
    if SMOKE:
        e = e.sample(1500, random_state=SEED).reset_index(drop=True); ei = ei.sample(1500, random_state=SEED).reset_index(drop=True); m = 2
    cc = e.dropna(subset=["age", "hr", "sbp", "rr", "spo2", "gcs"]).reset_index(drop=True)
    R = {"flow": flow, "model_file": a.model, "model_sha256": hashlib.sha256(open(a.model, "rb").read()).hexdigest(), "smoke_test": bool(SMOKE),
         "primary": analyse(e, model, m, "primary: MI, pre-arrival intubation excluded"),
         "secondary_composite": analyse(e, model, m, "secondary: composite outcome (exploratory; hospital recording differs)", "composite"),
         "sens_complete_case": analyse(cc, model, 0, "sensitivity: complete cases"),
         "sens_include_preintubated": analyse(ei, model, m, "sensitivity: pre-arrival intubation included"),
         "sub_ambulance": analyse(e[e.ambulance].reset_index(drop=True), model, m, "subgroup: arrived by ambulance"),
         "coprimary_direct": analyse(e[e.direct].reset_index(drop=True), model, m, "CO-PRIMARY (D-77/M12): direct admission (not transferred) = closest to the pre-hospital setting")}
    R["runtime_min"] = round((time.time() - t0) / 60, 2)
    json.dump(R, open(f"{RES}/titco_external_results.json", "w"), indent=1)
    rows = [dict(analysis=k, n=v["n"], events=v["events"], **{f"auroc_{nm}": f"{s['estimate']:.3f} ({s['ci95'][0]:.3f}-{s['ci95'][1]:.3f})" for nm, s in v["auroc"].items()})
            for k, v in R.items() if isinstance(v, dict) and "auroc" in v]
    pd.DataFrame(rows).to_csv(f"{RES}/table_titco_external.csv", index=False)
    if SMOKE: print(f"SMOKE OK: {len(rows)} analyses written to {RES} in {R['runtime_min']} min (metrics deliberately not printed)")
    else: print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main()
