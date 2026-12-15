# Interim checks (Paper 2 rerun)

2026-12-15, written by Claude while the extra experiments were running.
- main suite finished (985 jobs, 30 reps per policy in the base case); extra experiments in progress.
- base_case_old_vs_new_2026-12-15.csv: means over 30 replications, demand x1.0, tag 'main', old results (results/paper2_sim, 175 hospitals) against new results (results/paper2_v2/main, 177 hospitals, recheck and exact ALS share on).
- Per-job checkpoints: results/paper2_v2/main/job_cache and results/paper2_v2/extra/job_cache (one JSON file per job; a rerun skips finished jobs).
