# Paper 2 — Methods (final draft for the manuscript)

**Working title:** Capability-aware joint ambulance-and-hospital dispatch for emergency care in India: the SahiRaah dispatch framework and a Delhi NCR simulation study *(wording to be confirmed by the PI)*
**Version:** 2026-11-27 · **Status:** methods fixed before the simulation is run (plan `paper/paper2-plan.md`; decisions D-37 to D-55 and D-65). **No simulation result is reported here.**
**Reporting guideline:** STRESS-DES (Strengthening the Reporting of Empirical Simulation Studies — Discrete-Event Simulation).
**Relation to other papers:** this paper cites Paper 1, whose frozen triage model supplies each simulated patient's predicted needs. The dispatch module evaluated here is the module the **SahiRaah** mobile app runs; the app itself is described in Paper 3.

---

## 2.1 Study design

A discrete-event simulation (SimPy) of emergency ambulance dispatch in Delhi NCR compares three dispatch policies:
- **B1:** current proximity-based practice;
- **B2:** sequential, capability-aware dispatch;
- **B3:** the proposed joint ambulance-and-hospital dispatch.

All three policies face **identical call streams** (common random numbers), so differences between policies are paired. The model is built only from public data and real patient records; **no synthetic patient data are used**.

## 2.2 Study area

- **Simulation area:** Delhi NCR, in the box longitude 76.80–77.65 °E, latitude 28.25–28.95 °N.
- **Call origins:** calls arise only inside the **National Capital Territory of Delhi**, which is the jurisdiction of the Centralized Accident and Trauma Services (CATS).
- **Hospitals:** may lie anywhere in the box.
- **Demand grid:** 1 km cells.

## 2.3 Data sources

**Table 1. Datasets used in Paper 2**

| Input | Dataset | Content used (verified) | Licence / access | Reference |
|---|---|---|---|---|
| Road network, travel times | OpenStreetMap via Geofabrik, India Northern + Central Zone, snapshot 2026-11-26 | Drivable road classes; MD5-verified files | ODbL | [D10], [D11] |
| Call locations | WorldPop Global 2, R2025A v1, constrained 100 m, India 2025 | Population per cell, aggregated to 1 km inside Delhi NCT | CC BY 4.0 | [D12] |
| Total demand | CATS official statistics | Calls attended in 2019: 277,612; FY 2021-22: 559,731 calls and 397,067 patients transported (ratio 0.709); official average response time 15–16 min | Public web page | [D5] |
| Fleet size and type mix | CATS fleet statement, 1 Jul 2026 | 318 ambulances: 74 ALS, 236 BLS, 8 PTA | Government document | [D6] |
| Standby locations | CATS ambulance location points | 380 vehicles in 4 tables, text locations (geocoded offline) | Public web page | [D7] |
| Trauma share of calls | CATS evaluation study, 2001 | Road-accident share 30.6% of beneficiaries (sensitivity 20–45%) | Public report | [D8] |
| Hospital ICU capacity and locations | Delhi Government hospital bed portal, archived | Reference snapshot 18 Dec 2023: 165 hospitals with coordinates, 142 with ICU, 4,699 ICU beds, 964 ventilator beds (sensitivity snapshot Apr 2022) | Official portal via Internet Archive | [D9] |
| Hospital names and locations outside Delhi NCT | HOT OSM health facilities of India (export 11 Oct 2026) | 1,063 hospitals in the study box | ODbL | [D13] |
| Hospital specialties | Author-compiled Delhi NCR capability table | 25 hospitals; specialties, beds, ICU | Project data | — |
| Trauma patients | TITCO-I v1.0.0 | Real Indian trauma patients: vital signs, mechanism, outcomes | CC BY 4.0 + TITCO policy | [D3], [D4] |
| Medical patients | NHAMCS ED 2011–2018, ambulance arrivals | Real US ED visits arriving by ambulance (22,197 in 2011–2018) | Public use | [D1] |
| Patient triage | Paper 1 frozen model | Predicted critical-outcome probability, severity and capability needs | — | Paper 1 |

*Not used:* the "108" sample file, which is dummy data and so cannot supply timings; and call-level CATS dispatch logs, which are not public (a request under the Right to Information Act was considered and dropped, D-44).

## 2.4 Model components

**Demand.**
- Annual ambulance transports at demand ×1.0 = CATS calls in 2019 × the FY 2021-22 transport ratio ≈ 196,800 per year. Demand ×2.0 approximates the FY 2021-22 level.
- Calls arrive as a Poisson process. Each call's origin is drawn in proportion to the WorldPop population of each 1 km cell inside Delhi NCT.
- Each call is trauma with the trauma share above, otherwise medical.

**Patients.**
- Each call draws a **real patient record**: a TITCO-I patient for trauma, or an NHAMCS ambulance arrival for medical calls.
- The frozen Paper 1 model triages the patient from pre-hospital information only.
  - **Predicted ALS need:** P(critical) ≥ t95, or severity high or critical.
  - **Predicted ICU need:** P(critical) ≥ t95.
  - **Required specialty:** from the complaint group (cardiac → cardiology, neurological deficit → neurology, obstetric → gynaecology, trauma or burns → trauma).
- Each patient's **true** needs come from their recorded outcome, so triage errors carry through to the results.

**Fleet.**
- All 380 CATS vehicles are placed at their geocoded standby points; PTA vehicles are treated as BLS.
- **ALS scenarios:** in the base case, the fleet statement's 74 ALS (65 table-1 vehicles upgraded at random, fixed seed); in a sensitivity analysis, ALS as listed in the location tables (9).
- Ambulances are dispatchable only at their base and return there after handover.

**Hospitals.**
- **Inside Delhi NCT:** bed-portal hospitals, with their ICU capacity.
- **Outside Delhi NCT:** author-table hospitals.
- **Capability scenarios:**
  - **base:** the author table where known, otherwise tertiary if the hospital has ≥ 20 ICU beds;
  - **pessimistic** and **optimistic** variants.
- **ICU occupancy:** background occupancy 0.80 (sensitivity 0.60 / 0.95).
- **Dispatcher's view of ICU beds:** in B3 it is refreshed every 30 min (sensitivity: live, 120 min).

**Travel times.** Shortest-time paths on the OSM road graph.
- Free-flow speeds by road class, multiplied by a congestion factor of 1.5 (sensitivity 1.0 / 2.0).
- Off-network access at 20 km/h.
- A local OSRM server is used instead when available. The backend actually used is recorded with every run.

**Timings (D-68).** Preparation, on-scene and handover times follow the means reported for Indian 108 emergencies (Jana et al. 2023; Maharashtra, n = 16,197): 3.53, 12.12 and 10.85 min. Each is modelled as a lognormal with that mean (median / 90th percentile: 2.73 / 6.84, 10.47 / 20.94, 9.37 / 18.75 min). The earlier assumptions (2 / 5, 15 / 30, 15 / 30 min) are a sensitivity analysis. Other timings (assumptions, tested in sensitivity analysis):
- stabilisation before onward transfer 30 / 60 min;
- ICU length of stay 3 / 10 days;
- all timings are scaled together by ×0.67 and ×1.5 in sensitivity analysis.

**Secondary transfer.** A patient who reaches a hospital that cannot treat them is stabilised there, then taken by the same crew to the nearest hospital that can.

## 2.5 Dispatch policies

| Policy | Ambulance | Hospital | Represents |
|---|---|---|---|
| **B1** | Nearest free ambulance (straight-line distance) | Nearest hospital | Current practice |
| **B2** | Nearest free admissible ambulance by road time (ALS first if needed and available; otherwise BLS) | Nearest hospital with the required specialty and, if ICU is predicted, ICU beds (static capability) | Sequential, capability-aware practice |
| **B3** | Chosen **jointly** with the hospital | Chosen jointly, minimising the cost below | Proposed (SahiRaah) |

**B3 cost** for ambulance *a* and hospital *h*:

  cost(a, h) = T(a → patient) + T(patient → h) + λ_cap·[h not capable in the dispatcher's view] + λ_load·ICU occupancy(h) + λ_ALS·[ALS needed and a is BLS] + λ_ret·T(h → base of a)

- **Weights:** λ_cap = 120, λ_load = 10 (sensitivity 0 / 30), λ_ALS = 10 and λ_ret = 0.1 (sensitivity 0 / 0.25), in minute-equivalents.
- **Why the return term matters:** without it the problem separates into two independent choices, which a unit test proves. The return-to-base term couples them by valuing how quickly the ambulance is back in its coverage area (D-54).
- **Same code in the app:** all three policies are a single, unit-tested Python module (`sim/dispatch.py`) that both the simulator and the SahiRaah server use.

## 2.6 Explainable dispatch (objective O2.8)

Every B3 decision is decomposed exactly into its cost terms by `b3_explain` (D-65). It never changes a decision: a unit test checks that it reproduces B3's choice and total cost exactly. For each decision it records:
- the minutes contributed by each term (to the patient, to the hospital, capability, ICU-load, ALS-mismatch and return-to-base penalties);
- the **margin** to the next-best ambulance–hospital pair;
- **counterfactuals:** whether the ambulance or the hospital would change if each penalty term were switched off.

Explanations are recorded for every call of the main scenario (demand ×1.0, replication 0). The paper reports:
- the share of each component;
- how often each penalty changed B3's choice relative to a choice without it;
- the distribution of decision margins (decision robustness).

## 2.7 Outcomes

| Role | Outcome | Definition |
|---|---|---|
| **Primary** | Time to definitive care, critically ill patients | Call → arrival at a hospital that can truly treat the patient (median and 90th percentile) |
| Secondary | First-attempt capable-hospital rate | Share of patients whose first hospital can treat them |
| Secondary | Secondary transfers | Share needing onward transfer |
| Secondary | Response time | Call → ambulance at scene |
| Secondary | Golden-hour share | Share of critically ill patients reaching definitive care within 60 min |
| Side effects | ALS and BLS utilisation; ED-load Gini across hospitals | — |

## 2.8 Experiments (D-73, D-78)

| Experiment | Factor levels | Replications | Purpose |
|---|---|---|---|
| Main | 3 policies × demand ×0.5 / ×1.0 / ×1.5 (×1.0 = CATS FY 2021-22: 559,731 calls/year incl. 29.1% non-transport missions) | 30 | RQ2.1–RQ2.4 |
| Value of triage accuracy (O2.9) | Dispatcher's beliefs: **oracle** / **SahiRaah models** (base) / **call category only** (author-defined complaint rule incl. trauma; no published Indian call-taker protocol available) | 30 | Share of the oracle benefit delivered by the models |
| Value of on-scene information (O2.11, N1) | **Two-stage** (base: ambulance + provisional hospital at the call from Tier 1; hospital re-chosen on scene from Tier 2) vs **call-only** | 30 | Benefit of re-choosing the destination with vital signs |
| Hospital information (B2) | ICU status live / 30 min (base) / 120 min / static ("B3 with static information") | 30 | Value of live information |
| Refusal and pre-alert (B8) | Private hospitals refuse 10% / 30%; refusal found at the door (+10 min) vs at dispatch via the SahiRaah pre-alert. **Primary contrast: within B3**, pre-alert vs none | 30 | Value of the pre-alert (links to Paper 3) |
| Inter-facility transfers (M18) | 0% (base) vs 25% of calls; the origin hospital is never a destination | 30 | Capacity effect of transfer demand |
| Fleet (M18) | 318 vehicles with 74 ALS, drawn per replication (base) vs all 380 listed; ALS only as listed (sensitivity) | 30 / 10 | Fleet uncertainty |
| ALS capacity threshold (N4) | ALS sent to the top 10/20/30/40% of calls by call-time risk | 10 | Resource-aware ALS operating point |
| Weights (B4) | λ_cap 60/120/240 × λ_load 0/10/30 × λ_ret 0/0.1/0.25 (B3) | 5 | Pareto front |
| Probabilistic sensitivity analysis (N5) | 60 Latin-hypercube points over congestion, ICU occupancy, refusal, trauma share, IFT share, timing multiplier, status refresh (B1 and B3) | 3 | Standardised regression coefficients of the B3 − B1 difference |
| One-way sensitivity | congestion 1.0/2.0; capability pessimistic/optimistic; occupancy 0.6/0.95; λ_load; λ_ret; trauma share 0.20/0.45; timings ×0.67/×1.5; assumed timings; **all TITCO trauma (not only direct)**; **ICU need = TITCO composite** | 10 | Robustness |

**Patient pools (D-78).**
- **Medical calls:** NHAMCS ambulance arrivals, scored with **development out-of-fold predictions**, so no simulated patient is predicted by a model trained on them (M2).
- **Trauma calls:** TITCO-I ambulance arrivals, **direct admissions only** in the base case, with pre-arrival intubation excluded (M19).
  - "Critically ill" = in-hospital death.
  - ICU need = death (proxy) in the base case; the TITCO composite is a sensitivity analysis, because ICU recording varies by hospital (M3).
- **Capability needs on scene:** from the ICU and cath-lab models (M23).
- **Warm-up:** 14 days (≥ 3 × the mean ICU stay); daily ICU occupancy is plotted to check the warm-up (M17).

## 2.9 Validation of the simulation
1. **Demand:** simulated call volumes match the CATS FY 2021-22 input.
2. **Response time:** B1's simulated mean response time at ×1.0 is compared with CATS's official FY 2021-22 average of 15–16 min. The congestion factor (1.5) is **fixed in advance and not tuned**, so this is a validation, not a calibration (M18).
3. **Face validity:** reviewed by an EMS expert.

TITCO's 70.9% transferred-in share describes how tertiary admissions arrived and is **not** used as a validation target (M20). Call-level calibration to Delhi data is not possible without CATS logs; this is a limitation.

## 2.10 Statistical analysis (D-78 / M21)
- **Primary inference:** the mean paired difference between policies across replications (common random numbers), with a **bootstrap 95% CI**. The paired Wilcoxon test with Holm correction is secondary.
- **Pre-specified minimal important differences:** 5 min for median time to definitive care, and 2 percentage points for first-attempt capable rate.
- **Non-inferiority margins** for the "≤" and "not worse" hypotheses:
  - B3 vs B2 time to definitive care: upper CI < +5 min;
  - ED-load Gini: upper CI < +0.02.
- **Replications:** the CI half-width is reported, so the adequacy of 30 replications can be judged.
- **"Degrades gracefully"** (RQ2.3) means B3 keeps at least 50% of its ×1.0 benefit at ×1.5 demand and with 120-min-old hospital data.
- **Failures:** patients for whom no capable hospital could be reached are reported as a rate. They are excluded from the primary time-to-definitive-care distribution and included in a sensitivity analysis (M15).
- **Equity:**
  - **between Delhi districts** (OSM admin level 5): Gini and range of district median response times;
  - **by population-density tertile.**

## 2.11 Software, reproducibility and ethics

- **Software:** Python 3.12, SimPy, NumPy, pandas and osmium; optionally OSRM v5.27.1 in Docker.
- **Inputs:** built once by `sim/build_inputs.py` and cached with checksums.
- **Outputs:** each run writes its log to `logs/`, results to `results/paper2_sim/`, and per-call records for the main scenario.
- **Ethics:** all data are public, de-identified releases; no human participants are involved.

---

## Dataset references (verified 2026-11-27; status in `paper/references/datasets_bibliography.md`)

- **[D1]** National Center for Health Statistics. *National Hospital Ambulatory Medical Care Survey: Emergency Department public-use data files and documentation, 2011–2022.* Hyattsville, MD: NCHS. https://www.cdc.gov/nchs/nhamcs/documentation/
- **[D3]** TITCO collaborators. *TITCO dataset version 1* (2017). https://github.com/titco/titco-I
- **[D4]** TITCO-I v1.0.0, Zenodo. doi:10.5281/zenodo.7832819
- **[D5]** Centralized Accident and Trauma Services (CATS), Government of NCT of Delhi. *Achievements.* https://cats.delhi.gov.in/cats/achievements (accessed 27 Nov 2026).
- **[D6]** CATS, Government of NCT of Delhi. *Details of ambulances as on 1 July 2026* (document supplied by the PI; original URL to be confirmed).
- **[D7]** CATS, Government of NCT of Delhi. *Location points of ambulances.* https://cats.delhi.gov.in/cats/location-points-ambulance (accessed 27 Nov 2026).
- **[D8]** Planning Department, Government of NCT of Delhi. *Evaluation study on Centralized Accident & Trauma Services (CATS).* Feb 2001. https://delhiplanning.delhi.gov.in/sites/default/files/evaluation_study_on_centralized_accident_trauma_services_cats.pdf
- **[D9]** Government of NCT of Delhi. *Hospital bed availability portal* (coronabeds.jantasamvad.org), archived versions June 2020 – December 2023, Internet Archive Wayback Machine (retrieved 27 Nov 2026).
- **[D10]** Geofabrik GmbH. *OpenStreetMap data extracts: India — Northern Zone and Central Zone* (snapshot 26 Nov 2026). https://download.geofabrik.de/asia/india.html
- **[D11]** OpenStreetMap contributors. *OpenStreetMap.* https://www.openstreetmap.org (ODbL 1.0).
- **[D12]** WorldPop. *Global 2 population counts, R2025A v1, constrained, 100 m.* University of Southampton; 2025. doi:10.5258/SOTON/WP00839 (CC BY 4.0).
- **[D13]** Humanitarian OpenStreetMap Team. *India health facilities (OpenStreetMap export)*, 11 Oct 2026. https://production-raw-data-api.s3.amazonaws.com/ISO3/IND/health_facilities (ODbL).
- Context only (not a simulation input): the Delhi HMIS district indicators (https://dataful.in/datasets/14272, probable source of the project file), the National Hospital Directory (data.gov.in) and the Delhi Statistical Hand Book 2025 (OpenCity).

## Method references (to be verified, with DOI, before submission)
- STRESS guidelines (Monks et al., *Journal of Simulation*, 2019); SimPy; OSRM (Luxen and Vetter, 2011). Parameter sources already verified in `knowledge-base.md`: Sarkar et al. 2024 (doi:10.1080/23288604.2024.2380251) and Singh et al. 2016 (doi:10.1186/s12884-016-1113-7).
