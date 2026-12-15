# Sanjeevani triage v3: systematic study plan

**Status:** DRAFT FOR PI APPROVAL · prepared 2026-11-27 · no v3 code beyond the smoke-tested pilot has been run.
**Inputs reviewed:**
[withheld from the public copy: not a method decision]
- `MIMIC-IV-ED_Research_Plan.docx` (23 Oct 2026; a separate paper)
- `paper/Sanjeevani_manuscript.md`
- `validation/DECISIONS.md` (D-01 to D-34) and `validation/DATASET_SUITABILITY.md`
- the KTAS, v2 and NHAMCS evidence gathered so far

---

## 0. What changed and why

The Improvement Plan (§6.1) intended the triage model to be trained on **MIMIC-IV-ED with MIMIC-IV outcomes**, validated on **KTAS**, with **ICU and ventilator need taken from recorded outcomes, not nurse opinion**, and **ambulance type derived by rule** (high or critical = ALS). MIMIC credentials are not available. **NHAMCS (2011–2022, 186,209 triaged real ED visits) fills the same role.** It is verified to contain the outcome variables the Improvement Plan needs:

| Improvement Plan requirement | MIMIC source (planned) | NHAMCS variable (verified) | Events |
|---|---|---|---|
| ICU need | icustays | `ADMIT = 1` critical care unit | 2,880 (1.55%) |
| Ventilator need | procedures | `ENDOINT` endotracheal intubation | 444 (0.24%) |
| Death | admissions | `DIEDED` died in ED | 221 (0.12%) |
| Resuscitation | — | `CPR` | 205 (0.11%) |
| Severity (ESI) | triage.acuity | `IMMEDR` 1–5 | 186,209 |
| Admission | disposition | `ADMITHOS` | 20,323 (10.9%) |
| Hospital capability needed | — | `ADMIT = 3` operating room / `= 5` cardiac cath lab | 1,260 / 356 |
| Pre-hospital population | arrival_transport | `ARREMS = 1` arrived by ambulance | 30,653 (16.5%) |
| Secondary transfer | — | `TRANOTH` transfer to another hospital (2016–2022 only) | 1,499 (1.8%) |

**Clinical framing.** Sanjeevani makes **pre-hospital** decisions: (1) how urgent the call is, (2) **ALS or BLS**, and (3) **which hospital capability** is needed (ICU, surgery/trauma, cath lab). v3 therefore predicts **outcomes tied to those decisions** from **information available before hospital arrival only**. That means no ED triage level, no diagnoses and no tests as inputs. This keeps the work clearly separate from the MIMIC-IV-ED paper, which is in-ED and multi-task with text and history.

## 1. Research questions and pre-specified hypotheses
α = 0.05, Holm-corrected across the primary and key secondary comparisons. All hypotheses are fixed **before** the test years are unlocked.

| RQ | Question | H1 (alternative) | Test |
|---|---|---|---|
| **RQ1 (primary)** | Can pre-hospital information (age, sex, vitals, complaint) identify patients who will have a **critical outcome**? | AUROC on the 2019–2022 test years is **greater than NEWS2** and **non-inferior to ED nurse triage** (lower 95% CI of the difference > −0.03) | DeLong; bootstrap CI of the difference |
| RQ2 | Does the **complaint** add to vital signs? | ΔAUROC ≥ 0.01 and continuous NRI > 0 | DeLong, NRI with bootstrap CI |
| RQ3 | Which algorithm works best? | Gradient boosting ≥ LR + 0.01 AUROC (else prefer LR for transparency) | DeLong |
| RQ4 | Does it hold **over time and in another country**? | Temporal drop ≤ 0.02 AUROC; recalibrated slope 0.9–1.1; KTAS severity AUROC > NEWS2 | DeLong, calibration |
| RQ5 | Is the **ALS dispatch rule safe**? | At the threshold fixed on the development data for 95% sensitivity, **under-triage of critical outcome ≤ 5%** (ACS/CDC field-triage target), with over-triage reported | Proportion with 95% CI |
| RQ6 | Can it predict **hospital capability needs** (ICU, OR, cath lab, intubation)? | Each capability-need AUROC > 0.75 (exploratory, rare events) | Bootstrap CI |
| RQ7 | Is it **fair and valid in the ambulance population**? | AUROC in ambulance arrivals, children, ≥ 65, sex and race groups within 0.05 of overall; equal-opportunity gap reported | Subgroup CI |

## 2. Cohort
- **Source:** NHAMCS ED public-use files 2011–2022 (CDC/NCHS), hashes in `data/NHAMCS-ED/SHA256SUMS.txt`.
- **Include:** visits with triage level 1–5 (all ages; the PI confirmed that children are included).
- **Exclude:** left without being seen, left before triage, and left against medical advice, because their outcome cannot be observed (variables present in the relevant years). The flow diagram reports every exclusion.
- **Sensitivity:** exclude inter-facility transfers in (`AMBTRANSFER`, 2014+).
- **Unit of analysis:** the visit. NHAMCS has no patient ID, so repeat visits cannot be linked; this is a stated limitation (repeats are rare in a probability sample).
- **Survey weights (`PATWT`)** are used only for weighted descriptive Table 1 estimates, not for training (D-32).

## 3. Outcomes
| Role | Outcome | Definition |
|---|---|---|
| **Primary** | **Critical outcome** | ICU admission (`ADMIT = 1`) **or** death in ED **or** intubation **or** CPR (3,309 events, 1.78%; 6.5% among ambulance arrivals) |
| Key secondary | 4-level severity | `IMMEDR` 1 → critical, 2 → high, 3 → medium, 4–5 → low (continuity with v1/v2; the only endpoint available in KTAS) |
| Secondary | Hospital admission | `ADMITHOS = 1` |
| Exploratory (capability needs) | ICU / OR / cath lab / intubation | `ADMIT = 1` / `ADMIT = 3` / `ADMIT = 5` / `ENDOINT = 1` |
| Exploratory (descriptive) | Transfer to another hospital | `TRANOTH` (2016–2022): which complaints and vitals precede secondary transfer, which motivates capability-aware routing |

**Ambulance type is not modelled.** It is **derived by rule**, as the Improvement Plan specifies: **ALS if P(critical outcome) ≥ the 95%-sensitivity threshold, or predicted severity is high or critical**; otherwise BLS.

## 4. Predictors and leakage rules
- **Inputs (all available before hospital arrival):** age, sex, heart rate, systolic BP, respiratory rate, SpO₂, temperature, and the **complaint group** (21 groups, `validation/complaint_groups.py`, mapped identically from app conditions, NHAMCS reason for visit and KTAS text).
- **Never inputs:** ED triage level (`IMMEDR`, an in-ED nurse judgement and a comparator only), diagnoses, procedures, tests, disposition, ED length of stay, payment, year, and race/ethnicity (used only for the fairness audit).
- **No consciousness input:** GCS exists only in 2011 and AVPU is absent. This is a stated limitation. The app's existing safety rule keeps "not responding" at ≥ high (D-14).
- **All preprocessing** (plausibility limits → missing, imputation, scaling) is **fitted on the development data only**. A unit test asserts that no excluded variable enters the feature matrix.

## 5. Data splits
| Split | Years | n (triaged) | Use |
|---|---|---|---|
| Development | 2011–2018 | ≈148,000 | Tuning (5-fold CV), internal out-of-fold estimates, threshold and recalibration fitting |
| **Temporal test (locked)** | 2019–2022 | ≈38,000 | Opened **once**, after all choices are frozen; COVID years 2020–21 reported separately |
| External | KTAS (Korea) | 1,267 | Severity endpoint only (KTAS outcome codes not verified) |
| Preliminary external | MIMIC-IV-ED demo | 207 | v2-style vitals-only check |

## 6. Two-phase design (PI instruction, 2026-11-27)

### Phase 1: empirical comparison of the 5 best classifiers × 5 seeds, winner only goes forward
- **Classifiers:** logistic regression (L2, spline-expanded vitals), random forest, XGBoost (GPU), LightGBM, CatBoost (GPU). These are the five strongest standard families for tabular clinical data.
- **Data:** **development years 2011–2018 only.** The 2019–2022 test years are never read in Phase 1, so the winner is chosen without touching the test set.
- **Endpoint for selection:** the primary outcome (**critical outcome**), using vitals + complaint.
- **Protocol:**
  0. **Split the development data once (D-66):** 30% tuning partition, 70% comparison partition, stratified on the outcome. No visit is used for both.
  1. Tune each classifier fairly with Optuna (**40 trials**, 3-fold CV on the **tuning partition**, maximising AUROC). Boosted models choose their number of rounds by early stopping (max 5,000, patience 200); random forest uses 500 trees.
  1a. Learning curves (training size; boosting rounds) on the tuning partition.
  2. Evaluate the tuned configuration with **5 seeds × 5-fold stratified CV on the comparison partition** (25 out-of-fold fits per classifier). The seed changes both the fold split and the model's own randomness.
- **Winner rule (pre-specified):** the highest **mean out-of-fold AUROC across the 5 seeds**. *(The Brier tie-break below is SUPERSEDED by D-35: AUPRC within 0.005, then simplicity; the hypotheses in §1 are superseded by `paper/paper-plan.md` §0 — audit M10.)*
  - If the top two differ by < 0.005, the lower mean **Brier score** wins.
  - If that is also within 0.002, the faster and more transparent model wins (LR > LightGBM > XGBoost > CatBoost > RF).
  - Pairwise differences are tested with the **Nadeau–Bengio corrected resampled t-test** (25 paired folds), with Holm correction.
- **Reported:** mean ± SD of AUROC, AUPRC, Brier and fit time per classifier; a box plot over seeds; the test statistics.
- **Stored:** every fold model of every classifier and every Optuna trial.

### Phase 2: winner only
The winning algorithm alone goes to: all outcomes (critical, severity, admission, capability needs), ablations (vitals-only vs + complaint), final 5-seed fits, recalibration, fixed thresholds, then the **single locked test** (2019–2022), KTAS, subgroups, decision curves and SHAP. NEWS2, MEWS, shock index, nurse triage and v1/v2 remain as comparators.

## 6a. Models considered (Phase 1 candidates and comparators)
| Family | Models | Device |
|---|---|---|
| Clinical comparators (not trained) | ED nurse triage (in-ED reference, not available pre-hospital), **NEWS2**, **MEWS**, **shock index** (HR/SBP, used by paramedics) | — |
| Earlier Sanjeevani models | v1 (synthetic), v2-full / v2-vitals (KTAS), applied unchanged | CPU |
| Interpretable | **Logistic regression** (L2; restricted cubic splines for vitals; one-hot complaint) | CPU |
| Ensembles | **Random forest**, **XGBoost**, **LightGBM**, **CatBoost** | XGBoost and CatBoost on GPU (RTX 3050 4 GB); others on CPU |
| Ablations | vitals-only vs vitals + complaint; complaint only; with and without class weighting | — |

**Training protocol:**
- **Tuning (D-66):** Optuna, 40 trials per algorithm per outcome, 3-fold stratified CV on the 30% tuning partition; objective AUROC for binary outcomes and log-loss for severity; early stopping for boosted models.
- **Final fits and seeds:** each final model is refitted on all development data with **5 seeds**, reported as mean ± SD.
- **Class imbalance:** cost weights (severity 1 : 1 : 1.5 : 2; binary outcomes balanced), compared against no weighting.
- **Recalibration:** isotonic recalibration fitted on out-of-fold development predictions, never on test data.
- **Operating thresholds:** fixed on the development data at 90% and 95% sensitivity, then applied unchanged to the test data.

## 7. Evaluation
- **Discrimination:** AUROC (primary) and AUPRC, with 2,000-resample bootstrap 95% CIs; DeLong tests with Holm correction.
- **Calibration:** slope, intercept, Brier score, reliability plots, before and after recalibration.
- **Clinical utility:**
  - sensitivity, specificity, PPV and NPV at the fixed thresholds;
  - **under-triage and over-triage of the ALS rule** (RQ5);
  - **decision-curve net benefit** at 2–30% threshold probability;
  - NRI for adding the complaint (RQ2).
- **Subgroups and fairness (RQ7):** **ambulance arrivals (the key pre-hospital population)**, children (< 18), adults, ≥ 65, sex, race/ethnicity, trauma vs medical complaints, and COVID years. Reports AUROC, calibration and the equal-opportunity difference.
- **Explainability:** SHAP global importance and dependence plots for the final model. A **25-case clinician review** (PI, 2026-11-27, D-63; a medical doctor (MBBS or higher) with at least 1 year of clinical experience (changed 2026-12-13, D-106)) checks that predictions make clinical sense.
- **Sample size:** about 2,500 development critical-outcome events for at most 30 parameters, which meets the Riley et al. criteria many times over.

## 8. Reproducibility and storage (PI requirements)
- **Registry:** `models/registry/v3_*` holds every tuning trial (Optuna database), every CV fold model, the 5-seed final models, boosting checkpoints every 50 rounds, imputers, recalibrators, native weights (`.ubj`/`.json`/`.cbm`/`.txt`), predictions and a SHA-256 manifest.
- **Run metadata:** seeds, library versions, GPU and driver, data hashes, wall-clock time.
- **Test-set lock:** the test-year rows are loaded only by `evaluate_v3.py` after a frozen `config_v3.json` is written. The training script physically cannot read 2019–2022.

## 9. Work packages and compute (laptop: i7-12700H, 15.6 GB RAM, RTX 3050 4 GB)
| WP | Content | Output | Estimated time |
|---|---|---|---|
| WP1 | Cohort build, flow diagram, weighted and unweighted Table 1, missingness, leakage unit tests | `cohort_v3.parquet`, Table 1, flow figure | ~10 min |
| WP2 = **Phase 1** | 5 classifiers: Optuna tuning, then 5 seeds × 5-fold CV on the development data (critical outcome); pick the winner | `v3_phase1_*` registry, comparison table, `winner.json` | **~2–4 h (overnight, GPU)** |
| WP3 = Phase 2a | Winner only: tune for each remaining outcome, final 5-seed fits, recalibration, thresholds, then freeze `config_v3.json` | Registry v3 | ~1 h |
| WP4 | **Locked test**, KTAS, subgroups, decision curves, SHAP | Tables 2–6, figures | ~30–60 min |
| WP5 | Clinician 25-case review (human; D-63); manuscript tables generated from results files | Review sheet, tables | PI team |
| WP6 (separate approval) | Export the chosen model to the app (complaint via APP2GROUP), plus the ALS rule; dispatch simulation uses the capability-need probabilities | App update, simulation inputs | later |

**New packages needed:** `lightgbm`, `catboost`, `optuna`, `shap`, `pyarrow`. All are free; CatBoost and XGBoost use the GPU.

## 10. Risks
| Risk | Mitigation |
|---|---|
| Critical outcome is rare (1.8%) | AUPRC, class weights, a large development set (≈2,500 events); capability needs reported as exploratory |
| No consciousness level | Stated limitation; app safety floor D-14; KTAS (which has AVPU) used as external check |
| US/Korean data, not Indian | Stated clearly; prospective Indian validation (ethics first) as future work |
| Nurse triage is in-ED (more information) | Framed as a reference ceiling, with non-inferiority (not superiority) as the hypothesis |
| COVID shift in 2020–21 | Reported separately |
| Overlap with the MIMIC-IV-ED paper | Different data, setting (pre-hospital), inputs (no ESI, history or text model) and outcomes (capability needs); cross-cite |
[withheld from the public copy: not a method decision]

## 11. What happens to the existing pilot script
`validation/train_v3_nhamcs.py` (smoke-tested) is a **pilot**: severity-primary, XGBoost only, no test lock. Under this plan it is superseded by `build_cohort_v3.py` → `tune_v3.py` → `fit_v3.py` → `evaluate_v3.py`. **Recommendation: do not run the pilot tonight.** Run WP1–WP3 once this plan is approved.

## 12. Decisions requested from the PI
1. Approve this plan: outcome-based primary endpoint, 5-algorithm benchmark, locked temporal test.
2. Approve installing `lightgbm`, `catboost`, `optuna`, `shap`, `pyarrow`.
3. Confirm who on the team does the 25-case clinician review (number set by the PI on 2026-11-27).
[withheld from the public copy: not a method decision]
