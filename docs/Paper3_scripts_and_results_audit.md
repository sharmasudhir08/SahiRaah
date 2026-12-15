# Paper 3: audit of the scripts and saved results

Date: December 15, 2026. Audited by Claude at the PI's request. No manuscript, app, backend, registry or saved result file was changed. New files: this report and `results/paper3_audit/` (three audit scripts and one output).

## 1. Why the app does not use the Paper 1 or Paper 2 ALS rule

The reason is recorded in decision D-86 (December 12, 2026) and has three parts.

1. **The phone has no vital signs at call time.** Paper 1's rule needs the full 28-input model (five vital signs and complaint) or a four-level severity model. The app model must run offline on a phone and take only what a caller can give: age, sex and complaint group. So the app ships the call-time model (23 inputs, 0.63 MB). The full model and the severity model (9.9 MB) stay on the server and are not shipped. The imputer is not exported.
2. **The preregistered call-time threshold would flag almost everyone.** The call-time model at 95% sensitivity (0.0051) cannot tell a sprain from a serious accident, because both fall in the same complaint group with risks of about 0.2 to 2.4%. In the development data it flags 61.6% of visits. Paper 2 uses this threshold, and its simulated calls flag about 85%. D-86 therefore chose a different, provisional rule for the phone: a calibrated risk of 5% or more raises severity to "high". The model can only raise severity. It never lowers it, and the one-tap SOS ignores it.
3. **The 5% threshold was a design choice, not a result.** D-86 states that it is not preregistered, needs clinician review (D-63) and is an app policy, not a Paper 1 result. D-108 confirms the threshold was not changed.

The cost is that three papers use three ALS rules:

| Paper | Rule | Flags (ED or simulated calls) |
|---|---|---|
| Paper 1 | Full model at 0.0042, or severity model high or critical | 61.3% of test visits; 84.4% of ambulance arrivals |
| Paper 2 | Call-time model at 0.0051 for the dispatching decision | about 85% of simulated calls |
| Paper 3 (app) | Call-time model at 5% (raise only), plus condition rules, red flags and floors | 9.5% of development visits by the model alone; the rules add more, and the real share is unknown |

Paper 3 must say which rule the app uses and that the Paper 1 and 2 figures do not describe it. The decision was a deliberate trade-off. It was not an oversight, but the manuscript does not yet explain it, and it leaves the app with a threshold that finds fewer than half of critical outcomes.

## 2. What was audited and how

| Area | Method | Changed anything? |
|---|---|---|
| Phone model against the research model | Ran the saved parity test, then a new test with a different random seed (4,000 inputs, one complaint group each, ages 0 to 99, both sexes) using the registry model and the shipped JavaScript | No. New inputs written to the scratchpad |
| 5% threshold results | Recomputed sensitivity, specificity, PPV and share flagged at four thresholds from the saved 2011 to 2018 out-of-fold file, independently of `threshold_check.py` | No. The original script was not run, because it overwrites its own JSON |
| Condition table (3 of 15 conditions the model can change) | Re-ran `app_conditions.js` from a copy that writes elsewhere | No |
| Registry integrity | Checked the SHA-256 of all 85 files in the manifest | No |
| Dispatch module | Ran `sim/test_dispatch.py` | No |
| Product backend | Ran the 13 backend tests (temporary databases) | No |
| App defects reported earlier (S1, S2, S7) | Read the code in `index.html` | No |
| Fleet and hospital data in Paper 3 | Read `seed.py` and compared with `sim/build` and `sim/build_v2` | No |
| Test record (APK size, cold start) | Read `native/TEST_RESULTS_2026-12-13.md` and the APK file size | No |

Scripts and one output are saved in `results/paper3_audit/`.

## 3. Results

### 3.1 Confirmed (re-run or recomputed)

| Claim in Paper 3 | Result of the audit |
|---|---|
| JavaScript equals Python, 3,000 of 3,000, maximum difference 0 | Re-run: confirmed. A **new** test with 4,000 fresh inputs and another seed also gave a maximum difference of 0 |
| 23 inputs, 5 seeds, 0.63 MB, isotonic calibration | Confirmed (model has 23 features, isotonic calibrator; file 0.63 MB) |
| Threshold table on 138,878 visits, 2,458 events (1.77%) | Recomputed: all four rows match the saved JSON to 12 decimals. 5%: flagged 9.52%, sensitivity 46.7%, specificity 91.1%, PPV 8.7%. 0.0051: flagged 61.6%, sensitivity 95.0% |
| Only 3 of 15 conditions can be changed by the model; poisoning only at age 40, sex unknown; sugar emergency is the only condition reaching 5% for children aged 10 or younger | Recomputed: the saved `app_conditions.json` is identical to a new calculation. The manuscript's "six" is wrong (see 4) |
| 9 of 15 conditions already start at high or critical | Confirmed (5 critical, 4 high) |
| Registry model unchanged | All 85 files match the manifest hashes |
| Dispatch 6 of 6; backend 13 of 13 | Re-run: both pass (backend 54 seconds) |
| APK 5.5 MB; cold start about 1.0 s | APK file is 5,457,069 bytes. The record states 0.89 to 1.12 s over four starts. Raw logs were not found |
| Simulation figures quoted (34.9 and 48.0 minutes; 90.0% and 51.8%) | Match the Paper 2 manuscript. They come from the old inputs (175 hospitals) and will change after the new run |
| Fleet of 380 vehicles with 74 ALS | The backend takes the ALS type from `type_fleet74`, so the claim holds. The listed fleet itself has only 9 ALS |

### 3.2 Defects from the earlier analysis that I verified in the code

| Item | Code evidence |
|---|---|
| S1: no "no ambulance" step | `index.html` line 596: `STEP` has no entry for it, so the phone shows step 1 |
| S2: timer | `index.html` line 382: a 4,000 ms `setTimeout` still sets the step |
| S7: location sent after refusal | `index.html` `geo()` has no consent or mode check and calls `/api/geo` with the full position |

The other defects (S3 to S6, S8 to S10, N1 to N8) were found by running the app script and the backend in the earlier analysis. I did not repeat those runs here. Treat them as reported, not independently re-verified.

### 3.3 New findings

1. **The calibration evidence is in-sample.** In the 2011 to 2018 out-of-fold file, mean predicted risk equals observed risk exactly in every risk band (for example 8.69% against 8.69% above 5%). That is expected when the isotonic map is fitted on the same scores, so it does not show that the calibration holds in new data. The manuscript should say so (wording W11), and should not present calibration at 5% as validated.
2. **The threshold check is not reproducible without a side effect.** `threshold_check.py` writes its own result file and reads the registry file by a fixed name. Running it again would overwrite the saved JSON. A safe version should take an output path.
3. **The AUROC in the development out-of-fold file for the call-time model is 0.826,** against 0.796 in the 2019 to 2022 test years in Paper 1. The manuscript quotes only the test value, which is correct. The gap is the usual drop from development to test, not an error.
4. **The backend seeds its hospitals from the old simulation inputs (175 hospitals, `sim/build`).** After the Paper 2 correction there are 177 hospitals (`sim/build_v2`). Paper 3 text says 175. If the backend is reseeded from `build_v2`, the app, Paper 2 and Paper 3 will agree. This is a decision for the PI.
5. **The model changes the result for only 3 conditions, not 6.** The manuscript (Section 3.3) says six.

### 3.4 What was not audited

- The Android emulator tests, the web consoles in a browser and the physical phone (no hardware here).
- The external figures in Table 1 (other studies).
- Paper 1 and Paper 2 numbers cited in Paper 3 beyond those in 3.1.
- The concurrency bed-count defect (S8) and the BLS count over 45,000 inputs (S5): earlier runs, not repeated.
- The Hindi text and layout (no native reader).

## 4. Statements in Paper 3 that the audit shows are wrong or unsupported

| Where | Statement | Problem |
|---|---|---|
| Section 3.3 | "the model can change the recommendation for only the other six" | Three (breathing trouble, sugar emergency, fever or cold) |
| Contributions and conclusion | "ALS or BLS selection" | The app requests ALS or no ambulance (S5) |
| Table 5 title | "all corrected" | Open defects remain (S1, S2 for form alerts and others) |
| Section 3.9 | "After a refusal the phone sends nothing" | The position is still sent for address lookup (S7) |
| Section 5 | "3 of 3 trials" for queued alerts | Obtained on the prototype server, before corrections, not the product backend |
| Section 3.1 | 175 hospital records | 177 after the corrected Paper 2 inputs |
| Section 3.4 | Simulation figures from Paper 2 | Will change after the new run |
| Missing | Which ALS rule the app uses, and why | Add W3 and W4 of the earlier analysis |

## 5. Recommendation

1. Do not cite the calibration or the 5% threshold as validated. Report the threshold check with the in-sample calibration caveat.
2. Fix the wording errors in section 4 of this report when Paper 3 is rewritten, and apply the priority 1 code fixes first (`Paper3_improvement_plan.md`).
3. Keep the audit scripts and re-run them after any app or backend change. The parity test should also run in the release build.
4. Decide whether to reseed the backend from `sim/build_v2`.
