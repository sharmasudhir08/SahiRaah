"""v3 PHASE 1 supplement (Paper 1): calibration of every Phase-1 classifier AFTER cross-fitted isotonic recalibration (D-84).

Why: the Phase-1 table reports raw out-of-fold Brier. Class-weighted models (here XGBoost, scale_pos_weight ~55) output inflated
probabilities, so their raw Brier (~0.147 vs ~0.016) measures the weighting, not the model (D-35). Phase 2 recalibrates the
winner only (isotonic, v3_phase2_fit.py). This script applies the SAME recalibration to all five classifiers so that Brier
and calibration can be compared fairly in the supplement. It is a post-hoc analysis of saved predictions:
  - reads results/v3_phase1/oof_predictions.npz only (comparison partition, development years 2011-2018; test lock respected)
  - trains no classifier, changes no Phase-1 file, does not change the Phase-1 winner (pre-specified rule: AUROC, D-35)
Method: for each algorithm x seed x fold, isotonic regression is fitted on the OOF predictions of the OTHER 4 folds of the same
seed and applied to the held-out fold (cross-fitted: no fold calibrates itself). Fold membership is regenerated exactly with
StratifiedKFold(5, shuffle=True, random_state=seed), which depends on y only; it is verified against per_fold_scores.csv.
Metrics per seed (on the pooled recalibrated OOF): Brier, scaled Brier (1 - Brier/Brier_null), calibration slope and
intercept (logistic recalibration on logit p), mean predicted vs observed risk, ECE (10 equal-frequency bins), AUROC.

RUN:   $env:PYTHONIOENCODING="utf-8"; .\\.venv\\Scripts\\python.exe validation\\v3_phase1_recalibration.py
       (about a minute; writes results/v3_phase1_recalibration/; set $env:OUT_DIR to write elsewhere)
"""
import os, sys, json, time
import numpy as np, pandas as pd
from sklearn.model_selection import StratifiedKFold
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, brier_score_loss

sys.path.insert(0, os.path.abspath("validation")); import runlog

SEED = 20261127; SEEDS = [SEED + i for i in range(5)]; K = 5   # must match v3_phase1_benchmark.py
ALGOS = ["logreg", "random_forest", "xgboost", "lightgbm", "catboost"]
P1 = "results/v3_phase1"; OUT = os.environ.get("OUT_DIR", "results/v3_phase1_recalibration"); EPS = 1e-6


def calib(y, p):
    """Calibration slope/intercept (logistic recalibration), mean risk, ECE (10 equal-frequency bins)."""
    lp = np.log(np.clip(p, EPS, 1 - EPS) / (1 - np.clip(p, EPS, 1 - EPS)))
    lr = LogisticRegression(C=np.inf, max_iter=1000).fit(lp[:, None], y)
    bins = np.array_split(np.argsort(p, kind="stable"), 10)
    ece = sum(len(b) * abs(y[b].mean() - p[b].mean()) for b in bins) / len(y)
    return dict(cal_slope=float(lr.coef_[0, 0]), cal_intercept=float(lr.intercept_[0]), mean_pred=float(p.mean()), ece=float(ece))


def score(y, p, prev):
    b = brier_score_loss(y, p)
    return dict(auroc=roc_auc_score(y, p), brier=b, scaled_brier=1 - b / (prev * (1 - prev)), **calib(y, p))


def main():
    os.makedirs(OUT, exist_ok=True); runlog.start(f"{OUT}/run.log"); t0 = time.time()
    d = np.load(f"{P1}/oof_predictions.npz"); y = d["y"]; prev = float(y.mean())
    print(f"comparison partition n={len(y)} events={int(y.sum())} prevalence={prev:.4f}", flush=True)
    F = pd.read_csv(f"{P1}/per_fold_scores.csv")

    rows, fold_rows, recal = [], [], {}
    for a in ALGOS:
        recal[a] = np.zeros_like(d[a])
        for si, seed in enumerate(SEEDS):
            raw = d[a][si]; fid = np.full(len(y), -1)
            for fi, (_, va) in enumerate(StratifiedKFold(K, shuffle=True, random_state=seed).split(np.zeros(len(y)), y)): fid[va] = fi
            for fi in range(K):
                va = fid == fi
                # fold check: regenerated folds must reproduce the stored per-fold AUROC exactly
                stored = F[(F.algo == a) & (F.seed == si) & (F.fold == fi)].auroc.item()
                assert abs(roc_auc_score(y[va], raw[va]) - stored) < 1e-9, f"fold mismatch {a} seed {si} fold {fi}"
                iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(raw[~va], y[~va])
                recal[a][si, va] = iso.predict(raw[va])
                fold_rows.append(dict(algo=a, seed=si, fold=fi, brier_raw=brier_score_loss(y[va], raw[va]),
                                      brier_recal=brier_score_loss(y[va], recal[a][si, va])))
            rows += [dict(algo=a, seed=si, version=v, **score(y, p, prev)) for v, p in (("raw", raw), ("isotonic", recal[a][si]))]
        r = [x for x in rows if x["algo"] == a]
        print(f"{a:14s} Brier raw {np.mean([x['brier'] for x in r if x['version'] == 'raw']):.5f} -> "
              f"recal {np.mean([x['brier'] for x in r if x['version'] == 'isotonic']):.5f} | "
              f"slope {np.mean([x['cal_slope'] for x in r if x['version'] == 'isotonic']):.3f} | folds verified", flush=True)

    S = pd.DataFrame(rows); S.to_csv(f"{OUT}/per_seed_calibration.csv", index=False)
    pd.DataFrame(fold_rows).to_csv(f"{OUT}/per_fold_brier.csv", index=False)
    met = ["auroc", "brier", "scaled_brier", "cal_slope", "cal_intercept", "mean_pred", "ece"]
    summ = S.groupby(["algo", "version"])[met].agg(["mean", "std"]); summ.columns = [f"{m}_{s}" for m, s in summ.columns]
    summ = summ.reset_index().sort_values(["version", "brier_mean"]); summ.to_csv(f"{OUT}/calibration_summary.csv", index=False)
    np.savez_compressed(f"{OUT}/oof_recalibrated.npz", y=y, **recal)

    # reliability diagram, seed 0, raw vs recalibrated (10 equal-frequency bins)
    try:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.8), sharey=True)
        for ax, (title, src) in zip(axes, (("Raw out-of-fold", d), ("After cross-fitted isotonic recalibration", recal))):
            for a in ALGOS:
                p = src[a][0]; bins = np.array_split(np.argsort(p, kind="stable"), 10)
                ax.plot([p[b].mean() for b in bins], [y[b].mean() for b in bins], "o-", ms=3, label=a)
            lim = 0.12; ax.plot([0, lim], [0, lim], "k--", lw=0.8); ax.set_xlim(0, lim); ax.set_ylim(0, lim)
            ax.set_title(title, fontsize=10); ax.set_xlabel("Mean predicted risk (decile)")
        axes[0].set_ylabel("Observed critical rate"); axes[1].legend(fontsize=8, loc="upper left")
        axes[0].text(0.98, 0.02, "XGBoost raw points lie off-scale (predicted risk inflated by class weighting)",
                     transform=axes[0].transAxes, ha="right", fontsize=7)
        fig.tight_layout(); fig.savefig(f"{OUT}/fig_reliability.png", dpi=200); plt.close(fig)
    except ImportError:
        print("matplotlib not available: figure skipped", flush=True)

    json.dump({"script": "validation/v3_phase1_recalibration.py", "decision": "D-84", "input": f"{P1}/oof_predictions.npz",
               "method": "cross-fitted isotonic recalibration (fit on other 4 folds of same seed), as in v3_phase2_fit.py",
               "seeds": SEEDS, "folds": K, "n": int(len(y)), "events": int(y.sum()),
               "finished": time.strftime("%Y-%m-%d %H:%M:%S"), "runtime_s": round(time.time() - t0, 1)},
              open(f"{OUT}/run_metadata.json", "w"), indent=1)
    print("\n" + summ.to_string(index=False, float_format=lambda v: f"{v:.5f}"), flush=True)
    print(f"\nresults -> {OUT}  ({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
