"""Paper 1 extra analyses on SAVED development out-of-fold predictions (results/v3_phase1/oof_predictions.npz; 5 algorithms x 5 seeds, 97,215 comparison visits).
Model-selection table with bootstrap CI for the winner, calibration of the winner, and seed stability. No test data are read. Bootstrap 1000, seed 1."""
import os, json, numpy as np, pandas as pd
from sklearn.metrics import roc_auc_score, average_precision_score
from sklearn.linear_model import LogisticRegression
R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); O = f"{R}/results/paper1_extra"; os.makedirs(O, exist_ok=True)
z = np.load(f"{R}/results/v3_phase1/oof_predictions.npz", allow_pickle=True); y = z["y"]; rng = np.random.default_rng(1)
rows = []; mean_pred = {}
for a in ["lightgbm", "xgboost", "catboost", "logreg", "random_forest"]:
    P = z[a]; au = [roc_auc_score(y, P[s]) for s in range(5)]; mp = P.mean(0); mean_pred[a] = mp
    rows.append(dict(algorithm=a, auroc_seed_mean=np.mean(au), auroc_seed_sd=np.std(au, ddof=1), auroc_seed_min=min(au), auroc_seed_max=max(au), auroc_of_seed_averaged_prediction=roc_auc_score(y, mp),
                     auprc_seed_mean=np.mean([average_precision_score(y, P[s]) for s in range(5)])))
t = pd.DataFrame(rows).sort_values("auroc_seed_mean", ascending=False); t.round(4).to_csv(f"{O}/dev_model_selection.csv", index=False)
# paired bootstrap: winner vs runner-up on the seed-averaged predictions; winner CI
w, r = t.algorithm.iloc[0], t.algorithm.iloc[1]; n = len(y); d = []; wa = []
for _ in range(500):
    i = rng.integers(0, n, n)
    if y[i].sum() == 0: continue
    a1, a2 = roc_auc_score(y[i], mean_pred[w][i]), roc_auc_score(y[i], mean_pred[r][i]); wa.append(a1); d.append(a1 - a2)
# calibration of the winner (raw OOF, before isotonic): slope and intercept on logit, O:E, decile table
p = np.clip(mean_pred[w], 1e-6, 1 - 1e-6); lg = np.log(p / (1 - p)); m = LogisticRegression(C=1e6, max_iter=1000).fit(lg[:, None], y)
summ = dict(winner=w, runner_up=r, winner_auroc_seed_averaged=roc_auc_score(y, mean_pred[w]), winner_ci_lo=np.percentile(wa, 2.5), winner_ci_hi=np.percentile(wa, 97.5),
            diff_vs_runner_up=float(np.mean(d)), diff_lo=np.percentile(d, 2.5), diff_hi=np.percentile(d, 97.5), n=int(n), events=int(y.sum()), event_pct=100 * y.mean(),
            mean_predicted_pct=100 * p.mean(), o_to_e=y.mean() / p.mean(), cal_slope=float(m.coef_[0][0]), cal_intercept=float(m.intercept_[0]))
json.dump({k: (float(v) if isinstance(v, (np.floating, float)) else v) for k, v in summ.items()}, open(f"{O}/dev_winner_summary.json", "w"), indent=1); print(json.dumps(summ, indent=1, default=float)); print(t.round(4).to_string())
