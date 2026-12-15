# RUNBOOK — final runs (PI)

All scripts were smoke-tested on 2026-11-27 (`validation/smoke_tests/`). Run these yourself, **in order**, in **PowerShell**, from
`<project root>\`.

**Run every command exactly as shown: plain, with no `| Tee-Object` and no `2>&1`.** Each script writes its own `run.log` in its results folder, and a copy of every run log goes to the project-level `logs\` folder (D-60). Results go to `results\`, trained models, weights and checkpoints to `models\registry\`. (A PowerShell pipe froze a smoke run; the same step finished in 12 s without it.)

**Before each long run:**
- keep the laptop plugged in, in "Best performance" power mode;
- set sleep to "Never";
- close GPU-heavy programs, and quit Docker Desktop for the Paper-1 steps;
- leave the window open.

---

## Paper 1 — triage model

| Step | Command | Time (estimate) | Output |
|---|---|---|---|
| **1. Phase 1** (5 classifiers × 5 seeds; GPU for XGBoost and CatBoost) | `.\.venv\Scripts\python.exe validation\v3_phase1_benchmark.py` | 2–4 h | `results\v3_phase1\` (`winner.json`, `run.log`); `models\registry\v3_phase1_<date-time>\` |
| **1a. Phase-1 calibration supplement** (all 5 classifiers, cross-fitted isotonic; reads saved OOF predictions only, D-84) | `.\.venv\Scripts\python.exe validation3_phase1_recalibration.py` | ~1 min | `results3_phase1_recalibration\` (`calibration_summary.csv`, `fig_reliability.png`) |
| **2. Phase 2** (winner only: all outcomes, recalibration, thresholds; **freezes** `config_v3.json`) | `.\.venv\Scripts\python.exe validation\v3_phase2_fit.py` | 1–2 h | `models\registry\v3_final_<date-time>\` ← **note this folder name** |
| **3. Locked evaluation** — opens 2019–2022 **once**; refuses a second run | `.\.venv\Scripts\python.exe validation\v3_evaluate_locked.py --registry models\registry\v3_final_<date-time>` | 15–40 min | `results\v3_locked\` (tables, figures, `clinician_review_sheet.csv`) |
| **3a. Regional validation (O1.13, N3)**, development years only | `.\.venv\Scripts\python.exe validation\v3_region_validation.py --registry models\registry\v3_final_<date-time>` | 10–40 min | `results\v3_region\`; `models\registry\v3_region_<date-time>\` |
| **4. India external validation (O1.8)** | `.\.venv\Scripts\python.exe validation\titco_external_validation.py --model models\registry\v3_final_<date-time>\crit\final_model.joblib` | 5–15 min | `results\titco_external\` |
| **5. India model updating (O1.9)** | `.\.venv\Scripts\python.exe validation\titco_updating_cv.py --model models\registry\v3_final_<date-time>\crit\final_model.joblib --winner models\registry\v3_final_<date-time>\config_v3.json` | 0.5–3 h (depends on winner) | `results\titco_update\`; `models\registry\titco_update_<date-time>\` |

**Before step 3:** confirm the ALS criterion (missed critical outcomes, upper 95% CI ≤ 10%) with the clinician reviewer and register the frozen protocol (`paper/protocol/`) on OSF. Send me the **clinician review sheet** (step 3) for the 25-case review. Keep `clinician_review_KEY_do_not_share.csv` away from the clinician.

---

## Paper 2 — Delhi dispatch simulation (needs Paper-1 step 2 first)

**Optional but preferred: OSRM road travel times** (needs Docker Desktop installed and running):
1. `.\.venv\Scripts\python.exe sim\osrm_prepare.py` → writes `data\OSM\ncr_roads.osm.pbf` (about 5–15 min).
2. Build the OSRM files and start the local routing server. These commands run fully offline after the first image download:
   ```powershell
   docker run --rm -t -v "${PWD}\data\OSM:/data" ghcr.io/project-osrm/osrm-backend:v5.27.1 osrm-extract -p /opt/car.lua /data/ncr_roads.osm.pbf
   docker run --rm -t -v "${PWD}\data\OSM:/data" ghcr.io/project-osrm/osrm-backend:v5.27.1 osrm-partition /data/ncr_roads.osrm
   docker run --rm -t -v "${PWD}\data\OSM:/data" ghcr.io/project-osrm/osrm-backend:v5.27.1 osrm-customize /data/ncr_roads.osrm
   docker run --rm -d --name sanjeevani-osrm -p 5000:5000 -v "${PWD}\data\OSM:/data" ghcr.io/project-osrm/osrm-backend:v5.27.1 osrm-routed --algorithm mld --max-table-size 10000 /data/ncr_roads.osrm
   ```
   These Docker steps were **not** smoke-tested, because Docker is not installed yet. If any step fails, skip OSRM: the next step falls back automatically to the road-graph method (D-50), which was smoke-tested.

| Step | Command | Time (estimate) | Output |
|---|---|---|---|
| **6. Build simulation inputs** | `.\.venv\Scripts\python.exe sim\build_inputs.py --paper1-registry models\registry\v3_final_<date-time>` | 10–40 min | `sim\build\` (cells, hospitals, ambulances, travel times, patient pools) |
| **6a. Review** | Open `sim\build\ambulances.csv`; check the `geocode` column (matched place names) and correct any obvious mismatch before step 7 | 15 min | — |
| **7. Unit tests** | `.\.venv\Scripts\python.exe sim\test_dispatch.py` | seconds | 4 × PASS |
| **8. Simulation** (D-78: main, factors, refusal, ALS sweep, Pareto, PSA, sensitivity; 14-day warm-up) | `.\.venv\Scripts\python.exe sim\des_run.py` | several hours (overnight) | `results\paper2_sim\` (`runs.csv`, `statistics.csv`, `validation_and_meta.json`, figure) |

When a step finishes, tell me which one. I will check its `run.log` and results before you start the next step.

## Paper 2 revision run (D-114; overnight, PI starts it)

    .\.venv\Scripts\python.exe sim\run_paper2_v2.py

Run from the project root, without a pipe. It builds `sim\build_v2`, checks that the old result is reproduced, then runs all experiments into `results\paper2_v2`. If it stops, run the same command again: finished jobs are skipped.

