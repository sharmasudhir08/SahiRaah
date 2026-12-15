# Paper 1 — Methods (final draft for the manuscript)

**Working title:** Predicting critical outcomes from pre-hospital information for ambulance triage: development on US emergency visits with temporal, international and Indian external validation
**Version:** 2026-11-27 · **Status:** methods fixed before any result is seen (objectives in `paper/paper-plan.md` §0; decisions D-01 to D-77 in `validation/DECISIONS.md`; frozen in `paper/protocol/Paper1_protocol_freeze_2026-11-27.md`). Every count below was computed from the files on disk on 2026-11-27. **No model-performance result is reported here**; the Phase-1 and Phase-2 runs and the locked test have not been run.
**Reporting guideline:** TRIPOD+AI.

---

## 2.1 Study design and setting

This is a prognostic-model development and validation study using routinely collected, de-identified emergency-department (ED) data. The model is built for the **SahiRaah** mobile app, the final outcome of this research programme, where it supports the ambulance (ALS or BLS) and destination-capability decisions before hospital arrival. The app itself is described in a separate paper (Paper 3).

The models use **only information available before hospital arrival**, in two tiers: at the **emergency call** (age, sex, presenting complaint) and **on scene** (plus five vital signs). The study has four parts:
1. **Development** on US ED visits from the 2011–2018 survey years.
2. **Temporal validation** on the 2019–2022 survey years, opened once, after all modelling choices were frozen.
3. **International external validation** in Korean ED patients (KTAS dataset).
4. **Indian external validation and model updating** in an Indian trauma cohort (TITCO-I).

## 2.2 Data sources

**Table 1. Datasets used in Paper 1**

| Dataset | Country, setting, period | Unit and size (verified) | Role in this study | Access and licence | Reference |
|---|---|---|---|---|---|
| **NHAMCS ED public-use files** | USA; nationally representative sample of hospital EDs; survey years 2011–2022 | ED visit; 253,259 visit records, 186,209 with a triage level 1–5 | **Development (2011–2018)** and **locked temporal test (2019–2022)** | Public use; statistical use only, no linkage or re-identification | [D1] |
| **KTAS dataset** | South Korea; 2 EDs; Oct 2016 – Sep 2017 | Adult ED patient; 1,267 | **International external validation** (severity / high-acuity endpoint) | Open access (supplement S1 of the source article, CC BY) | [D2] |
| **TITCO-I** (Towards Improved Trauma Care Outcomes in India) v1.0.0 | India; 4 public university hospitals; 2013–2015 | Trauma patient; 16,000 × 193 variables | **Indian external validation** (O1.8) and **model updating** (O1.9) | CC BY 4.0 plus the TITCO data-sharing policy | [D3], [D4] |

*Not used:* the full MIMIC-IV-ED database (no PhysioNet credential) and an author-generated synthetic dataset (excluded from all papers by the principal investigator's rule).

### NHAMCS
- **Source:** the ED component of the National Hospital Ambulatory Medical Care Survey, run by the US National Center for Health Statistics (NCHS) [D1]. Stata files for 2011–2022 were downloaded from the NCHS server, and the SHA-256 checksum of every archive is stored with the data.
- **Unit:** the ED visit. There is no patient identifier, so repeat visits cannot be linked.
- **Survey weights:** used only for the weighted descriptive Table 1, not for model training.

**Table 2. NHAMCS records by survey year (verified counts)**

| Years | Visit records | Triage level 1–5 | Use |
|---|---|---|---|
| 2011–2018 | 186,686 | 142,288 | Development |
| 2019–2022 | 66,573 | 43,921 | Locked temporal test (2020–2021 also reported separately as COVID years) |
| **Total** | **253,259** | **186,209** | |

### KTAS
The dataset accompanying Moon et al. [D2] contains 1,267 adult ED patients from two Korean hospitals. It includes vital signs, mental status, pain, chief complaint (free text), the triage nurse's KTAS level and an **expert panel's reference KTAS level**. Expert levels are: 1 = 26, 2 = 220, 3 = 487, 4 = 459, 5 = 75, so **246 patients are high acuity** (levels 1–2). The outcome codes in the dataset could not be verified against a codebook, so only the severity endpoints are used.

### TITCO-I
TITCO-I v1.0.0 [D3, D4] contains 16,000 trauma patients admitted to four Indian public university hospitals in 2013–2015. Key facts:
- 67% arrived by ambulance, and 70.9% were transferred in from another facility.
- In-hospital mortality was 22.7%.
- Dates are scrambled for anonymity, so a temporal split is not possible.
- Outcome recording differs widely between hospitals (ICU stay recorded in 4%–98% of patients). **In-hospital death is therefore the TITCO outcome.**
- The analysis follows the TITCO data-sharing policy: the consortium is acknowledged, no re-identification is attempted, and no hospital-level results are reported.

## 2.3 Participants

**NHAMCS.** Visits with a triage level of 1–5 were eligible (all ages). Visits that left without being seen, before treatment was complete or against medical advice were excluded, because their outcome cannot be observed.

**Table 3. Development cohort (NHAMCS 2011–2018)**

| Step | n |
|---|---|
| Visits with triage level 1–5 | 142,288 |
| Excluded: left without being seen, before treatment complete, or against medical advice | 3,410 |
| **Analysed** | **138,878** |
| Critical outcome (primary) | **2,458 (1.77%)** |
| Arrived by ambulance | 22,197 (16.0%) |
| Children (< 18 years) | 30,972 (22.3%) |
| Aged ≥ 65 years | 22,005 (15.8%) |
| Female | 75,924 (54.7%) |
| Median age (years) | 35 |

The temporal-test cohort is built with identical rules. Only its row count (43,921 triaged visits before exclusions) is known before the single locked evaluation.

**Partition of the development data.** The 138,878 development visits were split **once**, stratified on the critical outcome (seed 20261127), into two partitions. No visit belongs to both (D-66).

| Partition | Visits | Critical outcomes | Used for |
|---|---|---|---|
| Tuning partition (30%) | 41,663 | 737 | Hyperparameter tuning and learning curves only |
| Comparison partition (70%) | 97,215 | 1,721 | Algorithm comparison, winner selection and significance tests only |

**TITCO-I.** All patients are eligible. In the primary analysis, 486 patients intubated before arrival are excluded, because their airway status is not pre-hospital information that the model can use; a sensitivity analysis includes them. This leaves 15,513 patients and 3,327 in-hospital deaths. **KTAS:** all 1,267 patients.

## 2.4 Outcomes

**Table 4. Outcomes**

| Role | Outcome | Definition (NHAMCS variables) | Events in development data |
|---|---|---|---|
| **Primary** | **Critical outcome** | ICU admission (`ADMIT` = 1) **or** death in the ED (`DIEDED`) **or** in-hospital death (`HDSTAT` = 2) **or** endotracheal intubation (`ENDOINT`) **or** CPR | 2,458 (1.77%) |
| Key secondary | Severity, 4 levels | Triage level 1 → critical, 2 → high, 3 → medium, 4–5 → low | 1,487 / 15,354 / 63,926 / 58,111 |
| Secondary | Hospital admission | `ADMITHOS` = 1 | 14,916 |
| Exploratory (capability needs) | ICU / operating room / cardiac catheterisation laboratory / intubation | `ADMIT` = 1 / `ADMIT` = 3 / `ADMIT` = 5 / `ENDOINT` = 1 | 2,014 / 878 / 254 / 329 |
| External: TITCO-I | In-hospital death | Recorded discharge status | 3,327 of 15,513 |
| External: KTAS | High acuity | Expert KTAS level 1–2 | 246 of 1,267 |

**Ambulance type** is not a modelled outcome. It is derived by pre-specified rules:
- **at the call:** ALS if the call-time model's calibrated probability is at or above its 95%-sensitivity threshold;
- **on scene:** ALS if the on-scene model's probability is at or above its 95%-sensitivity threshold, or the predicted severity is high or critical;
- otherwise **BLS**.

## 2.5 Predictors

**Inputs (28 features), all available before hospital arrival:**
- age and sex;
- heart rate, systolic blood pressure, respiratory rate, SpO₂ and temperature (converted from °F to °C);
- **21 complaint groups**, mapped from the first reason for visit by a fixed rule set (`validation/complaint_groups.py`). The same rules map the app's conditions and the KTAS free text.

**Plausibility limits:** values outside these ranges are set to missing: age 0–120; HR 20–250; SBP 40–300; RR 4–80; SpO₂ 50–100; temperature 30–44 °C.

**Missingness in development data:** HR 4.4%, SBP 10.0%, RR 3.2%, SpO₂ 6.9%, temperature 4.0%, age 0%. Missing vital signs are imputed with an iterative imputer (10 iterations), fitted **only on the training part of each fold**.

**Never used as inputs:** ED triage level (in-ED nurse judgement; used only as a comparator), diagnoses, procedures, tests, disposition, length of stay, payment, survey year, and race/ethnicity (used only for the fairness audit).

**No consciousness input:** NHAMCS records GCS only in 2011 and has no AVPU. This is a stated limitation.

**Two information tiers (D-77/M1).** Two models are built:
- **Tier 1, dispatch time:** age, sex and complaint group, the information a call-taker has. It drives the ambulance (ALS/BLS) decision at the call.
- **Tier 2, on scene:** Tier 1 plus the five vital signs. It refines the destination and capability needs once the crew has measured vitals.

Paper 1 reports both, plus the information gain from vital signs (O1.12).

## 2.6 Model development

**Phase 1: algorithm comparison** (development years only; test years never read).
- **Candidates:** five classifiers:
  - logistic regression (L2 penalty, cubic splines for the six numeric inputs);
  - random forest;
  - XGBoost (GPU);
  - LightGBM;
  - CatBoost (GPU).
- **Tuning (tuning partition only):**
  - Optuna, TPE sampler, 40 trials per classifier, 3-fold stratified cross-validation, objective AUROC.
  - Boosted models choose their number of rounds by **early stopping** on the validation fold's AUROC (maximum 5,000 rounds, patience 200). The final round count is the mean stopping round of the best trial's folds.
  - Random forest uses 500 trees.
  - Class weighting (on or off) is a tuned option for every classifier.

**Table 5. Hyperparameter search spaces**

| Classifier | Tuned (range) | Fixed |
|---|---|---|
| Logistic regression | C 10⁻⁴–10 (log); class weight none or balanced; spline knots 3–7 | L2; cubic splines; standard scaling; max 3,000 iterations |
| Random forest | max depth 6–20; min samples per leaf 5–200 (log); max features 0.2–0.7; class weight none or balanced-subsample | 500 trees |
| XGBoost | learning rate 0.01–0.2 (log); max depth 3–8; min child weight 1–50 (log); subsample 0.6–1.0; column subsample 0.5–1.0; L2 (λ) 0.1–10 (log); class weighting on or off | hist method on the GPU; rounds by early stopping |
| LightGBM | learning rate 0.01–0.2 (log); leaves 15–127 (log); min child samples 10–300 (log); subsample 0.6–1.0; column subsample 0.5–1.0; L2 0.1–10 (log); unbalanced mode on or off | bagging every iteration; rounds by early stopping |
| CatBoost | learning rate 0.01–0.2 (log); depth 4–8; L2 leaf regularisation 1–10 (log); class weights none or balanced | GPU; rounds by early stopping |

- **Learning curves (tuning partition):** validation and training AUROC at 10%–100% of the training data, and validation AUROC per boosting round up to twice the tuned round count. They are reported in the supplement.
- **Comparison (comparison partition only):** 5 seeds × 5-fold stratified cross-validation, so each classifier is fitted 25 times. The seed changes both the folds and the model's randomness.
- **Pre-specified winner rule:** the highest mean out-of-fold AUROC across seeds wins.
  - If the top two are within 0.005, the higher AUPRC wins.
  - If the AUPRCs are also within 0.005, the simpler model wins, in the order LR > LightGBM > XGBoost > CatBoost > RF.

**Phase 2: winner only** (development years only).
- The winning algorithm is fitted for every outcome in Table 4. Severity and admission are tuned on the tuning partition; severity uses cost weights 1 : 1 : 1.5 : 2 as sample weights.
- A vitals-only ablation (no complaint) is also fitted.
- **Final model:** 5 seed models, each refitted on all development visits; their predictions are averaged.
- **Isotonic recalibration** is fitted on development out-of-fold predictions.
- **Operating thresholds** are fixed on the development data at 90% and 95% sensitivity.
- The configuration is then **frozen** (`config_v3.json` with SHA-256 hashes of every model). Boosting checkpoints are saved every 50 rounds, and all models are kept permanently in a read-only registry.

**Phase 2 additions (D-77):**
- **Tier-1 model:** the call-time model (`crit_call`) is fitted with the winner's settings.
- **Calibration and thresholds (M13):** isotonic recalibration and all operating thresholds are fitted on **cross-fitted out-of-fold scores averaged over the 5 seeds**, the same type of score as the deployed seed-averaged model.
- **Thresholds**, all fixed on development data:
  - critical outcome at 90%, 95% and 96.2% sensitivity (the last matches the AIIMS Triage Protocol's published sensitivity);
  - call-time model at 90% and 95%;
  - ICU-need and cath-lab-need models at 90% (capability needs for Paper 2).
- **Out-of-fold export:** development out-of-fold predictions are saved, so that no simulated patient in Paper 2 is scored by a model trained on that patient (M2).

## 2.7 Validation

1. **Locked temporal test (2019–2022):** opened once, by a script that refuses a second run, after the configuration was frozen.
2. **KTAS:** the frozen model, applied unchanged.
3. **TITCO-I, external validation (O1.8):** the frozen model, applied unchanged. A large shift in calibration is expected: 22.7% mortality versus 1.8% critical outcomes in NHAMCS.
4. **TITCO-I, model updating (O1.9):** 5 × 5 repeated cross-validation within TITCO, with all tuning nested inside the training folds. It compares the unchanged model, a recalibrated model and the winning algorithm refitted on TITCO data. Folds are stratified by death and hospital; hospital is never a predictor. Only pooled results are reported (TITCO policy).

5. **Regional internal–external validation (O1.13, N3):** within the development years, each of the four US census regions is held out in turn. Results are summarised with a DerSimonian–Laird random-effects model on logit(AUROC): pooled AUROC, τ², I² and a 95% prediction interval.
6. **TITCO-I populations (M12):** direct (non-transferred) admissions are a **co-primary** population, being the closest to the pre-hospital setting. AUROC is pooled across multiple imputations on the logit scale.

**Comparators (not trained):**
- **NEWS2 (physiological components only)** [M1] and **MEWS without AVPU** [M2]. NHAMCS records no consciousness level or supplemental oxygen, so these are partial scores and are labelled as such (D-77/M8). Full NEWS2 is computed in KTAS, which records AVPU;
- the shock index;
- **ED nurse triage**, as a reference ceiling, because nurses see more information than is available before arrival;
- in TITCO, the trauma scores RTS, MGAP and GAP.

## 2.8 Statistical analysis

- **Discrimination:** AUROC (primary; DeLong 95% CIs [M3] and cluster-bootstrap CIs) and AUPRC (2,000-resample bootstrap CIs). Paired comparisons use DeLong's test with Holm correction within families.
  - Primary hypothesis: AUROC higher than NEWS2 (physiological components). The difference from nurse triage is estimated with its 95% CI (no non-inferiority claim; D-77/M7).
- **Primary inference (D-77/M7, M9):**
  - Holm correction within pre-defined families: primary {NEWS2, nurse triage}; secondary {MEWS, shock index}; ablations {vitals-only, call-time model}.
  - The difference from nurse triage is reported with its 95% CI, **without a non-inferiority claim**.
  - 95% CIs come from DeLong and, because NHAMCS is a clustered sample, from a **cluster bootstrap resampling hospitals within survey year** (2,000 resamples).
  - **Ambulance arrivals are a co-primary population.**
  - **Incorporation-bias sensitivity:** ESI level 1 is defined by immediate life-saving interventions, so the analysis is repeated with the outcome ICU admission or death, without intubation and CPR.
- **ALS rule (RQ1.4, D-77/M6):** for the on-scene rule and the call-time rule we report:
  - the share of critical-outcome patients missed, with Wilson 95% CI; the pre-specified criterion is an **upper CI ≤ 10%** for both rules (confirmed 2026-11-27, D-80);
  - the false-positive rate;
  - the share of ALS dispatches without a critical outcome.

  No ALS-need label exists. The ACS ≤ 5% trauma-centre under-triage target is cited only as context.
- **Classifier comparison (Phase 1):**
  - all 10 pairs are tested with the Nadeau–Bengio corrected resampled t-test [M4] on the 25 paired seed-fold values, Holm-corrected within each metric;
  - AUROC is primary; AUPRC, Brier score, F1, accuracy, and precision and specificity at 95% sensitivity are secondary;
  - a classifier is called "significantly better than the others" only if it beats every other classifier after correction.
- **Threshold metrics:** reported at the fixed thresholds, with 95% CIs (Wilson for proportions, bootstrap for F1):
  - accuracy, precision (PPV), recall (sensitivity), specificity, NPV, F1 and the confusion matrix.

  In Phase 1, each fold's thresholds are cross-fitted on the other folds' predictions. Because the event rate is 1.8%, accuracy is dominated by negatives (a model that calls everyone "not critical" is about 98% accurate). Accuracy and F1 are therefore reported but never used to rank models.
- **Calibration:** intercept, slope, Brier score and reliability plots, before and after recalibration.
- **Clinical utility:**
  - missed critical outcomes, false-positive rate and ALS-without-critical-outcome share of the ALS rules (call and on scene), compared with nurse triage (level 1–2 → ALS) and NEWS2 ≥ 5;
  - decision curves at threshold probabilities of 2%–30%;
  - continuous NRI and IDI for adding the complaint (ablation).
- **Subgroups and fairness:** ambulance arrivals, children, adults, ≥ 65 years, sex, race/ethnicity, trauma vs medical, and COVID years. For each: AUROC, calibration and the equal-opportunity difference at the 95%-sensitivity threshold.
- **Sample size:** about 1,700 critical events in the comparison partition and 2,458 in all development data, for at most 28 predictors. This exceeds the Riley criteria many times over.

## 2.9 Explainable AI (objective O1.10)

- **Explanation method:** SHAP [M5]. Tree-based winners use exact TreeSHAP averaged over the 5 seed models; logistic regression uses permutation SHAP on the predicted probability.
- **Outputs:** global importance (bar and beeswarm), dependence plots for age and the five vital signs, importance by group (vital signs vs complaint vs demographics), and the raw SHAP values for 1,000 test patients.
- **Pre-specified plausibility criteria:**
  - **direction:** the Spearman correlation between input value and SHAP value has the clinically expected sign for SpO₂ (−), respiratory rate (+), heart rate (+), age (+) and systolic BP ≤ 120 mmHg (−). Temperature is U-shaped and not tested.
  - **stability:** mean Spearman correlation of feature importance across the 5 seed models ≥ 0.80 (tree winner).
  - **clinical review:** a medical doctor (MBBS or higher) with at least 1 year of clinical experience (changed 2026-12-13, D-106) reviews **25 test patients**, without seeing their outcomes:
    - case mix: 7 correctly flagged critical, 6 missed critical, 5 false alarms and 7 correct non-critical;
    - questions: agree with the ALS/BLS decision? Are the top-3 SHAP reasons clinically sensible?
    - target: reasons judged sensible in ≥ 80% of cases, with a 95% CI. With 25 cases the CI is wide, so the review is presented as a qualitative plausibility check.

## 2.9a Calibrated uncertainty, robustness and Indian benchmark (O1.11; D-72)
- **Conformal review flag:** split conformal prediction, class-conditional (Mondrian), α = 0.05. Calibration uses **cross-fitted out-of-fold raw scores averaged over 5 seeds** (the same score type as the final model; D-77/M5); test data are never used. Coverage is approximate because 2019–22 differs in time from the calibration years. The pre-specified target is per-class coverage within ±2% of 1 − α. We also report a review-share vs α curve (α = 0.01–0.10) and a **conformal false-negative-rate control** threshold (N2). Each patient is labelled "critical", "non-critical" or "**review**" (both or neither class retained). We report:
  - coverage per class with Wilson 95% CIs;
  - the share and event rate of each label;
  - results in ambulance arrivals.

  The calibration scores come from 5-fold models while the test scores come from the final 5-seed model, so exchangeability is approximate; this is stated as a limitation.
- **Robustness to missing field vital signs:** test AUROC is recomputed (a) with each vital sign entirely missing, and (b) with the missingness pattern observed in TITCO-I (SpO₂ 60.2%, RR 41.5%, SBP 20.3%, HR 11.3%, temperature absent; seeded random masking). The frozen development imputer fills the gaps; there is no retraining.
- **Indian triage benchmark:** the AIIMS Triage Protocol (Singh SK 2022). Its red criteria have 96.2% sensitivity and 56.8% specificity for 24-h death (adult non-trauma ED, New Delhi). We report our model's specificity at the same sensitivity, using a threshold **fixed on development data** (D-77/M11), on the locked test and in TITCO-I. This is a descriptive benchmark (different population and outcome), not a head-to-head comparison. A head-to-head comparison is added if the protocol's criteria table is obtained.

## 2.10 Software and reproducibility

- **Software:** Python 3.12.4; scikit-learn, XGBoost, LightGBM, CatBoost, Optuna, SHAP, pandas and NumPy (exact versions recorded in each run's metadata and in `requirements-lock-full-2026-11-27.txt`).
- **Hardware:** Intel i7-12700H and NVIDIA RTX 3050 Laptop GPU (4 GB).
- **Seeds:** 20261127–20261131.
- **What is kept permanently:** every tuning trial, fold model, final model, checkpoint and data hash.
- **Logs:** each run writes a log to the project `logs/` folder and its results to `results/`.

## 2.11 Ethics and data availability

- **Ethics:** all three datasets are public, de-identified releases; no new data were collected and no attempt at re-identification was made.
- **Clinician review:** the reviewer is a member of the study team and sees only de-identified public-data cases.
- **Data availability:** NHAMCS is available from NCHS [D1], KTAS from the source article's supplement [D2], and TITCO-I from GitHub/Zenodo [D3, D4]. The code will be released with the paper.

---

## Dataset references (verified 2026-11-27)

- **[D1]** National Center for Health Statistics. *National Hospital Ambulatory Medical Care Survey: Emergency Department public-use data files and documentation, 2011–2022.* Hyattsville, MD: NCHS. https://www.cdc.gov/nchs/nhamcs/documentation/ (2022 documentation: https://ftp.cdc.gov/pub/HEALTH_STATISTICS/NCHS/Dataset_Documentation/NHAMCS/doc22-ed-508.pdf). *NCHS publishes no formal citation string; this follows the agency's usual format.*
- **[D2]** Moon SH, Shim JL, Park KS, Park CS. Triage accuracy and causes of mistriage using the Korean Triage and Acuity Scale. *PLoS ONE.* 2019;14(9):e0216972. doi:10.1371/journal.pone.0216972 (dataset: supporting information S1).
- **[D3]** TITCO collaborators. *TITCO dataset version 1* (2017). Available from https://github.com/titco/titco-I (citation as given in the dataset README).
- **[D4]** TITCO-I v1.0.0, Zenodo archive. doi:10.5281/zenodo.7832819 (MD5 of the downloaded archive matches the Zenodo record).

## Method references (verified on Crossref 2026-11-27 unless marked)

- [M1] Royal College of Physicians. *National Early Warning Score (NEWS) 2: Standardising the assessment of acute-illness severity in the NHS.* London: RCP; 2017. *(report; no DOI)*
- [M2] Subbe CP, Kruger M, Rutherford P, Gemmel L. Validation of a modified Early Warning Score in medical admissions. *QJM.* 2001;94:521–526. doi:10.1093/qjmed/94.10.521 *(pre-2020 exception: original score definition)*
- [M3] DeLong ER, DeLong DM, Clarke-Pearson DL. Comparing the areas under two or more correlated receiver operating characteristic curves: a nonparametric approach. *Biometrics.* 1988;44:837–845. doi:10.2307/2531595 *(method exception)*
- [M4] Nadeau C, Bengio Y. Inference for the generalization error. *Machine Learning.* 2003;52:239–281. doi:10.1023/A:1024068626366 *(method exception)*
- [M5] Lundberg SM, Erion G, Chen H, et al. From local explanations to global understanding with explainable AI for trees. *Nat Mach Intell.* 2020;2:56–67. doi:10.1038/s42256-019-0138-9
- [M6] Collins GS, Moons KGM, Dhiman P, et al. TRIPOD+AI statement. *BMJ.* 2024;385:e078378. doi:10.1136/bmj-2023-078378
- [M7] Riley RD, Ensor J, Snell KIE, et al. Calculating the sample size required for developing a clinical prediction model. *BMJ.* 2020;368:m441. doi:10.1136/bmj.m441
- [M8] Akiba T, Sano S, Yanase T, Ohta T, Koyama M. Optuna: a next-generation hyperparameter optimization framework. *KDD* 2019:2623–2631. doi:10.1145/3292500.3330701 *(software exception)*
- Still to add: conformal prediction and conformal risk control references; DerSimonian–Laird; KTAS, RTS, MGAP and GAP definitions (all to be verified before citing).
