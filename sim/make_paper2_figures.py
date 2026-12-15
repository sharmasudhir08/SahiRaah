"""Paper 2 figures from the saved Delhi simulation results (results/paper2_sim). Writes Paper2_Springer/figures/*.png (600 dpi) and *.pdf.
Run from the project root: .\\.venv\\Scripts\\python.exe sim\\make_paper2_figures.py"""
import os, numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
RES = "results/paper2_sim"; OUT = "Paper2_Springer/figures"; os.makedirs(OUT, exist_ok=True)
COL = {"B1": "#6b6b6b", "B2": "#d95f02", "B3": "#1b6ca8"}; NAME = {"B1": "B1 nearest", "B2": "B2 sequential", "B3": "B3 joint"}
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 10, "axes.titleweight": "bold"})


def save(fig, name):
    fig.savefig(f"{OUT}/{name}.png", dpi=600, bbox_inches="tight"); fig.savefig(f"{OUT}/{name}.pdf", bbox_inches="tight"); plt.close(fig)


# Fig 1: time to definitive care (replication 0, call level) and warm-up check
fig, ax = plt.subplots(1, 2, figsize=(7.2, 3.1), gridspec_kw={"width_ratios": [1.25, 1]})
for p in ("B1", "B2", "B3"):
    c = pd.read_csv(f"{RES}/calls_main_rep0_{p}.csv.gz"); c = c[(c.true_crit == 1) & (c.ift == 0) & (c.no_capable_reached == 0)].tdc.dropna().sort_values().values
    ax[0].plot(c, np.arange(1, len(c) + 1) / len(c), color=COL[p], lw=1.6, label=f"{NAME[p]} (median {np.median(c):.0f} min)")
ax[0].axvline(60, color="k", lw=0.7, ls=":"); ax[0].set_xlim(0, 150); ax[0].set_xlabel("Time from call to a capable hospital (min)"); ax[0].set_ylabel("Cumulative share of critically ill patients")
ax[0].set_title("A  Time to definitive care"); ax[0].legend(frameon=False, fontsize=8, loc="lower right")
o = pd.read_csv(f"{RES}/icu_occupancy_rep0.csv"); ax[1].plot(o.day, o.icu_occupancy * 100, color=COL["B3"], lw=1.6); ax[1].axvline(14, color="k", lw=0.7, ls="--")
ax[1].text(14.6, o.icu_occupancy.min() * 100 + 0.5, "end of warm-up", fontsize=8); ax[1].set_xlabel("Simulated day"); ax[1].set_ylabel("ICU occupancy, B3 (%)"); ax[1].set_title("B  Warm-up check")
fig.tight_layout(); save(fig, "fig_p2_main")

# Fig 2: explanation of B3 decisions (replication 0)
c = pd.read_csv(f"{RES}/calls_main_rep0_B3.csv.gz"); c = c[c.ift == 0]
terms = {"Travel time": c.x_total_cost.sum() - c[["x_pen_capability", "x_pen_icu_load", "x_pen_als_mismatch", "x_pen_return_to_base"]].sum().sum(),
         "ICU load": c.x_pen_icu_load.sum(), "ALS mismatch": c.x_pen_als_mismatch.sum(), "Return to base": c.x_pen_return_to_base.sum(), "Capability": c.x_pen_capability.sum()}
tot = sum(terms.values()); fig, ax = plt.subplots(1, 2, figsize=(7.2, 3.0))
ax[0].barh(list(terms)[::-1], [100 * v / tot for v in list(terms.values())[::-1]], color=COL["B3"]); ax[0].set_xlabel("Share of total B3 cost (%)"); ax[0].set_title("A  Cost terms")
m = c.x_margin_to_next_best.clip(upper=10); ax[1].hist(m, bins=40, color=COL["B3"]); ax[1].axvline(c.x_margin_to_next_best.median(), color="k", ls="--", lw=0.8)
ax[1].set_xlabel("Margin to next-best pair (min, capped at 10)"); ax[1].set_ylabel("Calls"); ax[1].set_title("B  Decision margin")
fig.tight_layout(); save(fig, "fig_p2_xai")

# Fig 3: probabilistic sensitivity analysis (tornado)
s = pd.read_csv(f"{RES}/psa_src.csv"); s = s.reindex(s.standardised_regression_coefficient.abs().sort_values().index)
lab = {"time_mult": "Service-time multiplier", "occupancy": "Baseline ICU occupancy", "refusal": "Hospital refusal rate", "congestion": "Congestion factor",
       "ift_share": "Inter-facility transfer share", "update_min": "Hospital data refresh interval", "trauma_share": "Trauma share of calls"}
fig, ax = plt.subplots(figsize=(4.6, 2.9)); ax.barh([lab[p] for p in s.parameter], s.standardised_regression_coefficient, color=COL["B3"]); ax.axvline(0, color="k", lw=0.7)
ax.set_xlabel("Standardized regression coefficient (B3 minus B1 median time)"); fig.tight_layout(); save(fig, "fig_p2_psa")

# Fig 4: Pareto front over penalty weights
P = pd.read_csv(f"{RES}/pareto_weights.csv"); fig, ax = plt.subplots(figsize=(4.6, 3.0))
ax.scatter(P.ed_load_gini, P.tdc_crit_median, s=26, color="#bdbdbd", label="Weight set"); q = P[P.pareto_optimal]
ax.scatter(q.ed_load_gini, q.tdc_crit_median, s=30, color=COL["B3"], label="Pareto optimal")
b = P[(P.lam_cap == 120) & (P.lam_load == 10) & (P.lam_ret == 0.1)]; ax.scatter(b.ed_load_gini, b.tdc_crit_median, s=60, marker="D", facecolor="none", edgecolor="k", label="Base weights")
ax.set_xlabel("ED-load Gini (lower is more even)"); ax.set_ylabel("Median time to definitive care (min)"); ax.legend(frameon=False, fontsize=8); fig.tight_layout(); save(fig, "fig_p2_pareto")
print("figures written to", OUT)
