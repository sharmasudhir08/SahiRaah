# Paper 2 extra experiments: first check (2026-12-15, 1120/1120 jobs finished, 150 min)
Source: results/paper2_v2/extra/extra_means.csv (mean of 30 replications). Median time to definitive care (critical patients), minutes, demand x1.0 unless stated. bg=1 means bed turnover on; base case bg=0 is the static-bed setting.

1. Joint (return-to-base) term: B3 35.4 vs B3 without it 35.6 (bg=0); 32.1 vs 32.4 (bg=1). Effect about 0.2 to 0.3 min. The gain is not from the joint term.
2. ALS rule is the main driver: B3 with strict ALS (only ALS-needed calls) 45.5 (bg=0) and 41.0 (bg=1). B3 without return and strict ALS 45.7 vs B2V 46.0. So under strict ALS, B3 is about the same as B2V. Report this honestly.
3. ALS penalty (lam_als): 0 -> 32.6, 3 -> 33.0, 10 (base) -> 35.4, 30 -> 41.1, 100 -> 44.7. ALS unmet falls 0.65 -> 0.04 as penalty rises.
4. Bed information with turnover on: B2 44.5, B2V 41.3, B3 32.1 (static: B2 61.4, B2V 46.0, B3 35.4). The value of recent bed information shrinks from 15 to 3 min with turnover. B3 still 12 min faster than B2.
5. Refresh grid (occupancy 0.8, bg=0): B2 60.5; B2V 44.6 (0 s), 45.1 (30 s), 46.8 (120 s), no refresh (-1) 60.6. Occupancy 0.95 bg=0: about 51% of critical patients find no capable bed in all policies (failures counted).
6. ICU share (B3): 0.1 -> 43.6, 0.3 -> 40.4, 0.5 -> 38.2, 0.7 -> 36.0.
7. Priority queue (demand x1.5): B3 46.2, B2 83.2, B1 75.2 (without priority queue main run same numbers; see priority tag).
8. Stabilisation time: 10 min B3 35.3, B2 51.0, B1 42.9; 60 min B3 35.4, B2 73.4, B1 84.8.
9. ALS category vs matched: B3 minus B2 -18.8 min (category), -17.7 (matched).
10. B1 variants: ICU-only 58.8, public-only 62.2 (vs B1 main 60.2).
11. Demand x0.5/x1.5 static: B3 31.7 / 46.2; B2 36.7 / 83.2.
Not yet checked: ALS share sweep (als_share column is 0 in extra; sweep is in main/als_threshold_sweep.csv), refusal oddity, extra_statistics CIs (copied).

## Main-suite checks (2026-12-15, later)
- ALS share sweep (main/als_threshold_sweep.csv) now behaves as expected after the tie fix: B3 median 32.9 / 33.3 / 33.4 / 33.6 at shares 0.1 / 0.2 / 0.3 / 0.4; B2 48.9 to 49.8; B1 59.9. ALS unmet for B3 rises 0.6% to 5.0%; B2 0 (it never needs ALS rule penalty). The old "sweep is flat or off" problem is fixed.
- Pre-alert (value_of_prealert.csv): with refusal 10%, pre-alert saves 0.9 min (CI -0.96 to -0.83); with refusal 30%, 2.9 min (CI -3.01 to -2.81). Refusal rate falls from 7.3% / 22.5% to 0.
- Triage value (value_of_triage_and_information.csv): B1 unaffected by information regime; B2 oracle 50.8 vs model two-stage 61.3 (-10.4 min), call_category 53.0 (-8.1).
