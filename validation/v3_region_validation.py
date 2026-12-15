"""
Paper 1, N3 (D-77; PI approval 2026-11-27): internal-external validation by US census region within the DEVELOPMENT years
(NHAMCS 2011-2018; the 2019-2022 test years are never read). For each region: fit the Phase-2 winner (critical outcome,
frozen Phase-2 hyperparameters) on the other three regions, predict the held-out region; report AUROC (DeLong 95% CI),
calibration intercept/slope; summarise heterogeneity with a DerSimonian-Laird random-effects model on logit(AUROC)
(pooled estimate, tau^2, I^2, 95% prediction interval). Models are saved permanently (D-36).

RUN (PI, after Phase 2):  .\\.venv\\Scripts\\python.exe validation\\v3_region_validation.py --registry models\\registry\\v3_final_<stamp>
SMOKE: $env:SMOKE_DIR="<scratch>"; (same command with a smoke registry)
"""
import os, sys, json, time, stat, argparse, hashlib, numpy as np, pandas as pd
from scipy import stats
sys.path.insert(0, os.path.abspath("validation"))
import v3_common as vc, v3_phase1_benchmark as p1, titco as tc

SEED = 20261127; SEEDS = [SEED + i for i in range(5)]
SMOKE = os.environ.get("SMOKE_DIR"); STAMP = time.strftime("%Y%m%d-%H%M%S")
REG = os.path.join(SMOKE, "registry_region") if SMOKE else f"models/registry/v3_region_{STAMP}"
RES = os.path.join(SMOKE, "results_region") if SMOKE else "results/v3_region"
if SMOKE: SEEDS = SEEDS[:1]
REGIONS = {1: "Northeast", 2: "Midwest", 3: "South", 4: "West"}


def dersimonian_laird(est, var):
    est, var = np.asarray(est, float), np.asarray(var, float); w = 1 / var; fe = (w * est).sum() / w.sum()
    Q = (w * (est - fe) ** 2).sum(); k = len(est); C = w.sum() - (w ** 2).sum() / w.sum(); tau2 = max(0.0, (Q - (k - 1)) / C) if C > 0 else 0.0
    ws = 1 / (var + tau2); mu = (ws * est).sum() / ws.sum(); se = np.sqrt(1 / ws.sum()); I2 = max(0.0, (Q - (k - 1)) / Q) if Q > 0 else 0.0
    t = stats.t.ppf(0.975, max(1, k - 2)); pi = [mu - t * np.sqrt(tau2 + se ** 2), mu + t * np.sqrt(tau2 + se ** 2)]
    ex = lambda z: float(1 / (1 + np.exp(-z)))
    return {"pooled_auroc": ex(mu), "ci95": [ex(mu - 1.96 * se), ex(mu + 1.96 * se)], "tau2_logit": float(tau2), "I2": float(I2), "prediction_interval_95": [ex(pi[0]), ex(pi[1])], "k": k}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--registry", required=True); a = ap.parse_args()
    t0 = time.time(); os.makedirs(REG, exist_ok=True); os.makedirs(RES, exist_ok=True)
    import runlog; runlog.start(os.path.join(RES, "run.log"))
    cfg = json.load(open(f"{a.registry}/config_v3.json")); assert cfg.get("frozen"), "config not frozen"
    algo, params = cfg["winner"], cfg["params"]["crit"]
    D, _ = vc.load(vc.DEV_YEARS)                                   # development years only (test lock)
    if SMOKE: D = D.sample(12000, random_state=SEED).reset_index(drop=True)
    X, y, reg = D[vc.FEATS].values.astype(float), D.crit.values, D.region.values
    rows, est, var = [], [], []
    for r_, name in REGIONS.items():
        te = reg == r_; tr = ~te
        if te.sum() < 50 or y[te].sum() < 5 or y[tr].sum() < 5: rows.append({"region": name, "note": "too few events (skipped)"}); continue
        Xa, Xb, imp = p1.impute_pair(X[tr], X[te], SEED); pw = float((y[tr] == 0).sum() / max(1, y[tr].sum())); ps = []
        for si, sd in enumerate(SEEDS):
            m = p1.build(algo, params, sd, pw).fit(Xa, y[tr]); ps.append(m.predict_proba(Xb)[:, 1]); p1.save_model(m, algo, f"{REG}/{name}_seed{si}")
        p = np.mean(ps, axis=0); auc, cov = tc.fast_delong(y[te], p[None, :]); se = float(np.sqrt(cov[0, 0]))
        cal = tc.calibration(y[te], p); a_ = float(np.clip(auc[0], 1e-6, 1 - 1e-6))
        est.append(np.log(a_ / (1 - a_))); var.append((se / (a_ * (1 - a_))) ** 2)
        rows.append({"region": name, "n": int(te.sum()), "events": int(y[te].sum()), "auroc": float(auc[0]), "ci95": [float(auc[0] - 1.96 * se), float(auc[0] + 1.96 * se)], **{f"cal_{k}": v for k, v in cal.items()}})
        print(f"[region] held out {name}: n={int(te.sum())} ({(time.time() - t0) / 60:.1f} min)", flush=True)
    out = {"winner": algo, "per_region": rows, "random_effects": dersimonian_laird(est, var) if len(est) >= 2 else None, "seeds": SEEDS,
           "data": "NHAMCS 2011-2018 (development only)", "registry_source": a.registry, "smoke_test": bool(SMOKE), "runtime_min": round((time.time() - t0) / 60, 2)}
    json.dump(out, open(f"{RES}/region_validation.json", "w"), indent=1, default=str)
    files = {os.path.relpath(os.path.join(dp, f), REG).replace("\\", "/"): hashlib.sha256(open(os.path.join(dp, f), "rb").read()).hexdigest() for dp, _, fs in os.walk(REG) for f in fs}
    json.dump({"version": "v3-region", "sha256": files}, open(f"{REG}/MANIFEST.json", "w"), indent=1)
    for dp, _, fs in os.walk(REG):
        for f in fs: os.chmod(os.path.join(dp, f), stat.S_IREAD)
    print(f"SMOKE OK: {len(rows)} regions written to {RES} (metrics not printed)" if SMOKE else json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
