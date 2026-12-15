# Reviewer's map: claim, script, result

How to read it: **Run** is the script or command, **Result** is where the saved output is in this repository (small files) or in `deposit/DEPOSIT_MANIFEST.csv` (large files). Exact commands and run order for the long runs are in `RUNBOOK.md`; every method decision, with its date and the alternatives, is in `validation/DECISIONS.md`. Raw data are not included (`DATA.md`).

## Paper 3: the SahiRaah app (checks that run without any data)
| Claim | Run | Result |
|---|---|---|
| The phone model equals the Python model (3,000 random inputs; maximum difference 0) | `node validation/test_phone_parity.js` | printed on screen; inputs in `triage_model_v3_parity.json` |
| The phone model equals the Python model on 4,400 exhaustive inputs (every age, sex and single complaint plus 200 multi-complaint inputs) | `results/paper3_experiments/exp_2_4_parity_exhaustive.py` (needs the registry model from layer 3) | `exp_2_4_parity_inputs.json`, `exp_2_4_parity_result.json`; the app harness below re-checks the saved answers |
| The app's decision rules (ALS, BLS or no ambulance; the model only raises severity; threshold 0.0149), mapping, defaults, sex averaging, boundaries, red-flag reset, dropped-alert warning, tracking key, erase button | `node validation/test_app_ambulance_type.js` | 155 checks on this copy; 461 when `native/copy_web.js` has generated the two native copies |
| Backend behavior: pre-alert, crew assessment, bed holds, no-ambulance and decline handling, crew-lowering limits, child limits, tracking key, erase, retention | `python -m pytest product/backend/tests -q` | 30 tests; needs `product/requirements-lock.txt` |
| The Android package works end to end on an emulator | `native/e2e/emulator_retest.js` (needs the emulator, a test backend; see `native/TEST_RESULTS_2026-12-15.md`) | `native/e2e/emulator_retest_results.json` (17 checks) |
| The threshold 1.49% finds 82.7% of critical outcomes, flags 34.0% (development years only) | `results/paper3_audit/audit_a_parity_threshold_calibration.py`, `results/paper3_experiments/exp_2_1_threshold_strata.py` | `results/paper3_audit/threshold_tradeoff_dev_oof.csv`, `results/paper3_experiments/exp_2_1_strata.csv` |
| Dispatch policies on the app's own conditions (snapshot, no queueing) | `results/paper3_experiments/exp_2_2_dispatch_app_inputs.py` | `exp_2_2_results.csv`, `exp_2_2_log.txt` |
| Which conditions the model can change at the threshold | `results/paper3_audit/audit_c_app_conditions_recompute_t0149.js` | `results/paper3_audit/app_conditions_threshold_0.0149.txt` |
| Hazards, open defects, reporting checklist | read | `docs/Paper3_hazard_analysis.md`, `docs/Paper3_scripts_and_results_audit.md`, `docs/Paper3_mERA_checklist.docx` |

## Paper 1: the triage model (needs the data in `DATA.md`)
| Claim | Run | Result |
|---|---|---|
| Five classifiers compared on development years 2011 to 2018 | `validation/v3_phase1_benchmark.py` | `results/v3_phase1/` |
| Calibration check of all five | `validation/v3_phase1_recalibration.py` (reads the saved out-of-fold predictions only) | written to `results/v3_phase1_recalibration/` when run; the out-of-fold file is in layer 3 |
| The final model and its configuration were frozen before the test years were opened | `validation/v3_phase2_fit.py` | `models/registry/v3_final_20261203-191053/MANIFEST.json` and `config_v3.json` (hashes, versions); `results/v3_phase2/` |
| The 2019 to 2022 test years were opened once | `validation/v3_evaluate_locked.py` (refuses a second run) | `results/v3_locked/OPENED.json` and tables; the 25-case review sheet and its answer key are not published, so the review stays blind |
| Regional validation | `validation/v3_region_validation.py` | `results/v3_region/` |
| Korean external validation | `validation/ktas_external_validation.py` | written to `validation/results/ktas/` when run (older results are in `validation/results/`) |
| Indian external validation and refit | `validation/titco_external_validation.py`, `validation/titco_updating_cv.py` | `results/titco_external/`, `results/titco_update/` |
| Extra analyses reported in the paper (operating points, calibration, matched rates, missing indicators) | `validation/extra_analyses/` | `results/paper1_extra/` |

## Paper 2: the Delhi dispatch simulation (needs the Paper 1 registry model and the inputs in layer 3)
| Claim | Run | Result |
|---|---|---|
| Simulation inputs (fleet, hospitals, demand, travel times) | `sim/build_inputs.py`, `sim/paper2_v2_inputs.py` | `sim/build_v2/` (small files here, the rest in layer 3) |
| Dispatch policies B1, B2, B3 behave as specified | `python sim/test_dispatch.py`, `python sim/test_des_backlog.py` | printed on screen |
| First simulation results | `sim/des_run.py` | `results/paper2_sim/` |
| Revised experiments (main, factors, extras) | `sim/run_paper2_v2.py` (several hours; finished jobs are skipped on a rerun) | `results/paper2_v2/` |
| Additional analyses | `sim/run_paper2_extra.py`, `sim/run_paper2_extra2.py` | `results/paper2_extra/`, `results/paper2_extra2/` |

## Things this repository does not show
- A real field trial: no patient or caller used the app.
- The answer key and the sheet of the 25-case clinician review (withheld to keep the review blind).
- Rows of the decision log that are not method decisions (marked as withheld).
