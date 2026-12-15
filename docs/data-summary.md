# Sanjeevani — Data Summary

**Prepared:** 2026-11-27 · All counts below were computed from the files on disk on this date, unless marked otherwise.
**Location:** `<project root>\data\` (paths below are relative to it).
**Detailed audit of the Indian public files:** `validation/DATASET_SUITABILITY.md`.

---

## 1. Overview

| ID | Dataset | Type | Size on disk (verified) | Licence / access | Role in the research | Status |
|---|---|---|---|---|---|---|
| T1 | **NHAMCS ED 2011–2022** (CDC/NCHS) | Real, US, patient-visit level | 253,259 visit records; **186,209** with triage level 1–5 | Public-use; statistical use only, no linkage or re-identification | **v3 triage model**: development 2011–18, locked temporal test 2019–22 | In use (v3) |
| T2 | **KTAS dataset** (Moon et al. 2019, PLoS ONE) | Real, Korea, patient level | 1,267 ED patients, 24 columns | CC BY | External validation of v1 and v3; v2 development | Used |
| T3 | **MIMIC-IV-ED demo v2.2** | Real, US, patient level | 222 ED stays, 64 patients | Open demo | Preliminary external check of v2-vitals only | Used (preliminary) |
| T4 | Synthetic patient records | **Synthetic**, author-generated | 3,000 records, 15 complaints | Own | Software tests only — **excluded from all papers (PI rule)** | Excluded |
| T5 | **TITCO-I** (Indian trauma cohort) | Real, India, patient level | 16,000 patients, 193 variables, 4 public hospitals, 2013–15 (verified) | CC BY 4.0 + TITCO data-sharing policy | Indian external validation (Paper 1); transfer patterns (Paper 2) | **Downloaded 2026-11-27, MD5 verified; use as O1.8 awaits PI approval** |
| L1 | Bilingual text test sets A, B, C | Author-written sentences | 66 + 51 + 54 = 171 | Own | Text-classifier evaluation | Used |
| L2 | Condition–severity mapping | Author-defined rules | 15 conditions | Own | App rules; v1 labels; complaint → group table | Used |
| S1 | CATS fleet statement (1 Jul 2026) | Official, Delhi | 318 ambulances (74 ALS, 236 BLS, 8 PTA) | Govt of NCT of Delhi | Simulation fleet size and ALS/BLS mix | For Paper 2 |
| S2 | CATS ambulance location points | Official web page, Delhi | 380 rows (240 + 140 BLS) | Public web page | Standby locations after geocoding | For Paper 2 |
| S3 | Delhi HMIS indicators 2008-09 → 2021-22 | Official, district aggregate | 121,110 rows, 11 districts | data.gov.in (GODL-India) | Simulation demand and case-mix | For Paper 2 |
| S4 | National Hospital Directory | Official | 30,273 facilities | data.gov.in (GODL-India) | Hospital locations, NCR periphery only | For Paper 2 |
| S5 | Delhi Statistical Handbook 2025 | Official, scanned PDF | 447 pages, image-only | Via OpenCity | District population, beds (needs OCR) | For Paper 2 |
| S6 | Delhi NCR hospital capacity table | Author-compiled snapshot | 25 hospitals | Own | App destination list; simulation starting state | Used (app) |
| S7 | App ambulance table | Author demo data | 15 ambulances | Own | App demo only | Demo |
| S9 | **HOT OSM Health Facilities of India** (HDX) | OpenStreetMap export, 2026-10-11 | 139,664 facilities; **1,063 hospitals in the NCR study box** (1,011 named; specialty tagged for 75; no beds) | ODbL | Hospital **locations** for the simulation | Downloaded 2026-11-27 |
| S10 | **CATS official call statistics** (cats.delhi.gov.in/cats/achievements, read 2026-11-27) | Official, Delhi | Calls attended per year 1998–2022 (e.g. 2019: 277,612; 2021: 558,701); 2021-22: 559,731 calls, **397,067 patients transported**, average response **15–16 min** | Public web page | **Total demand calibration; validation target for response time** | Recorded |
| S11 | CATS evaluation study (Delhi Planning Dept, **Feb 2001**) | Official survey | Response time: 26% < 10 min, 45% 10–20, 19% 20–30, 4% > 30 (n = 130); call mix: 31% road accident, 60% medical, 10% discharge-return (n = 144) | Public report | Historical context only (25 years old) | `india_public/literature/` |
| S12 | **WorldPop R2025A v1, India 2025, constrained, 100 m** | Modelled population grid | `WorldPop/ind_pop_2025_CN_100m_R2025A_v1.tif`, 778,106,191 bytes (size matches server; valid BigTIFF); SHA-256 in `WorldPop/CHECKSUMS.txt` | CC BY 4.0; DOI 10.5258/SOTON/WP00839 | Placing simulated calls within districts (D-42) | Downloaded 2026-11-27 |
| S13 | **Delhi Government hospital bed portal (archived)** | Official, hospital level | 293 archived versions 2020–2023; reference 2023-12-18: **165 hospitals with coordinates, 142 with ICU; 4,699 ICU beds; 964 ventilator beds** | Govt of NCT of Delhi public portal, via Internet Archive | **Hospital ICU capacity and locations for the simulation** (D-45) | Downloaded and processed 2026-11-27 |
| S8 | 108-service record sample | **Dummy** data | 50 records, 73 columns | — | Record schema only | Schema only |

---

## 2. Triage-model datasets (real patient data)

### T1 — NHAMCS Emergency Department public-use files, 2011–2022
- **Source:** CDC National Center for Health Statistics, National Hospital Ambulatory Medical Care Survey, ED component. Stata files in `NHAMCS-ED/extracted/`; SHA-256 of every downloaded archive in `NHAMCS-ED/SHA256SUMS.txt`.
- **Unit:** one ED visit (no patient ID; repeat visits cannot be linked). Survey weights (`PATWT`) used for descriptive estimates only (D-32).

| Year | Visit records | Triage level 1–5 | Split |
|---|---|---|---|
| 2011 | 31,084 | 30,243 | Development |
| 2012 | 29,453 | 21,745 | Development |
| 2013 | 24,777 | 17,926 | Development |
| 2014 | 23,844 | 17,054 | Development |
| 2015 | 21,061 | 15,093 | Development |
| 2016 | 19,467 | 13,814 | Development |
| 2017 | 16,709 | 12,210 | Development |
| 2018 | 20,291 | 14,203 | Development |
| **2011–18** | **186,686** | **142,288** | **Development** |
| 2019 | 19,481 | 13,595 | Temporal test (locked) |
| 2020 | 14,860 | 9,624 | Temporal test (COVID) |
| 2021 | 16,207 | 10,495 | Temporal test (COVID) |
| 2022 | 16,025 | 10,207 | Temporal test (locked) |
| **2019–22** | **66,573** | **43,921** | **Temporal test** |
| **Total** | **253,259** | **186,209** | |

- **Development cohort after exclusions (Phase 1):** 142,288 triaged − 3,410 who left without being seen, before treatment was complete, or against medical advice = **138,878 visits, 2,458 critical outcomes (1.77%)** with the current definition including in-hospital death (D-46); the earlier 2,321 (1.67%) excluded it.
- **Test cohort:** row counts only are reported here; outcomes in 2019–22 stay locked until the frozen evaluation. (`V3_PLAN.md` §5 estimated "≈38,000"; the verified triaged count is 43,921 before exclusions — the plan text should be corrected.)
- **Inputs used:** age, sex, heart rate, systolic BP, respiratory rate, SpO₂, temperature (`TEMPF` in tenths of °F → °C), reason for visit (`RFV1`) → 21 complaint groups (`validation/complaint_groups.py`; 89.2% mapped to a specific group).
- **Outcomes available (all years pooled, from `V3_PLAN.md` §0):** ICU admission 2,880 (1.55%); intubation 444 (0.24%); death in ED 221 (0.12%); CPR 205 (0.11%); hospital admission 20,323 (10.9%); OR 1,260; cath lab 356; ambulance arrival 30,653 (16.5%).
- **Not available:** consciousness level (GCS only in 2011; no AVPU) — a stated limitation.
- **Variable availability differs by year:** transfer-in (`AMBTRANSFER`) from 2014; leaving variables are `LEFTBTRI/LEFTATRI` in 2011–15 and `LWBS/LBTC` in 2014–22; `TRANOTH` from 2016.

### T2 — KTAS dataset (Korea)
- **File:** `KTAS triage dataset/pone.0216972.s001.xlsx` (supplement S1 of Moon et al., PLoS ONE 2019;14(9):e0216972).
- **Content:** 1,267 adult ED patients (age 15.5–95.8), 661 male / 606 female; vital signs, mental status (AVPU), pain, arrival mode, injury, chief complaint (free text), **nurse KTAS (`KTAS_RN`)** and **expert KTAS (`KTAS_expert`)**, disposition, ED length of stay, mistriage flag.
- **Expert KTAS distribution:** level 1: 26 · 2: 220 · 3: 487 · 4: 459 · 5: 75.
- **Missingness:** SpO₂ missing in **55%**, not at random (D-04).
- **Mappings:** KTAS 1 → critical, 2 → high, 3 → medium, 4–5 → low (D-02); Mental 1–4 → AVPU 0–3 (D-03).
- **Limitation:** outcome codes (ICU, ventilation) could not be verified against a codebook → only severity/high-acuity endpoints are used.

### T3 — MIMIC-IV-ED demo v2.2
- **Folder:** `MIMIC-IV-ED/` — `edstays` (222 stays, 64 patients), `triage` (222), `vitalsign` (1,038), `diagnosis` (545), `medrecon` (2,764), `pyxis` (1,082).
- **ESI acuity:** 1: 18 · 2: 97 · 3: 90 · 4: 2 · missing: 15 → 207 usable stays.
- **Limitations:** no age or consciousness in the triage table; only 2 low-acuity stays; results are labelled **preliminary**. The full MIMIC-IV-ED requires PhysioNet credentialing, which the team does not have (a CITI report is present in `data/`, but no PhysioNet credential).

### T5 — TITCO-I (Towards Improved Trauma Care Outcomes in India), v1.0.0
- **File:** `TITCO-I/titco-I-v1.0.0.zip` (Zenodo 10.5281/zenodo.7832819). MD5 `3d5b1addf237964aff0997cb1c8d58ce` matches the Zenodo record; checksums in `TITCO-I/CHECKSUMS.txt`. Extracted to `TITCO-I/extracted/`. The CSV is **latin-1 encoded** (not UTF-8).
- **Content (verified):** 16,000 patients × 193 variables; 4 hospitals (codes 7842: 6,887 · 8264: 4,677 · 6273: 2,594 · 7215: 1,842); male 12,372 / female 3,628; median age 30 (0–89, > 89 grouped).
- **Mechanism:** fall 5,206; road traffic (all types) ≈ 6,100; burn 1,244; assault 1,151; railway 915. Blunt 95%.
- **Arrival:** ambulance **10,734 (67%)**; **transferred from another facility 11,336 (70.9%)**.
- **First vitals at arrival — missing:** SBP 20.3%, HR 11.3%, RR 41.5%, SpO₂ 60.2%, GCS 13.3%. All four of SBP/HR/RR/SpO₂ present: 5,915. **No temperature.** Some zeros (SBP/HR/RR = 0) need plausibility limits.
- **Outcomes:** in-hospital death **3,638 (22.7%)**; any ICU stay 5,383; intubation within 24 h 2,364 (plus 486 intubated **before arrival**); any mechanical ventilation 3,259. Composite (ICU or death or intubation or ventilation): **7,510 (46.9%)**.
- **Outcome recording differs by hospital:** ICU stay is recorded in 4%–98% of patients depending on the hospital, and intubation in 3%–30%; in-hospital death ranges 15%–28%. **In-hospital death is therefore the primary TITCO outcome** (D-38).
- **Dates are scrambled** for anonymity (years 2020–2293), so a temporal split is impossible.
- **Key caveat:** a severely injured, **admitted** tertiary-centre cohort, mostly transferred in. Critical outcomes are 47% here vs 1.7% in NHAMCS, so discrimination (AUROC) is transferable but calibration will not be. Vitals are measured at the tertiary hospital, often **after** a first facility.
- **Data-use conditions (POLICY.md):** acknowledge the TITCO consortium and funders; no re-identification; researchers only; send publications to TITCO; hospital-level outcome analyses need that hospital's permission.

### T4 — Synthetic patient records (`patient_records.csv`)
- 3,000 records; 15 chief complaints; age, gender, HR, SBP, DBP, SpO₂, temperature, RR, consciousness; labels: severity (critical 984, high 818, medium 597, low 601), ICU, ventilator, ambulance type, specialty.
- Labels are **deterministic functions of the complaint** (via L2), so the data cannot support clinical claims. Used to train v1; v1 failed external validation on KTAS (AUROC 0.637 vs NEWS2 0.689, D-16). Per the Improvement Plan §6: **software testing only**.

---

## 3. Language datasets

| Set | File | Sentences | Content | Result (app rule, D-11) |
|---|---|---|---|---|
| A | `text_testsets/text_testset.json` | 66 | Hindi (Devanagari), Hinglish, English; 15 conditions + "none/unclear" | Accuracy 0.939, ask rate 18% |
| B | `text_testsets/text_testset_b.json` | 51 | same | 0.961, ask rate 27% |
| C | `text_testsets/text_testset_c.json` | 54 | same | 0.889, ask rate 41% |

All three were written by the authors and not used to build the classifier; they are small, so results are **indicative**. Language labels come from the app's own heuristic (D-12). Results: `validation/results/text/`.

---

## 4. Indian public data for the dispatch simulation (Paper 2)

Files in `india_public/`. Verdicts from `validation/DATASET_SUITABILITY.md`.

| ID | File | Verified content | Use | Caveat |
|---|---|---|---|---|
| S1 | `ambulance_detailsjuly26.docx` | CATS fleet, 1 Jul 2026: 318 ambulances — 74 ALS, 236 BLS, 8 PTA; operators; hiring rates ₹1.95–2.48 lakh/month | Fleet size and type mix | — |
| S2 | `location-points-ambulance.html` | 4 tables, 380 rows; table 1: 240 vehicles, 12 districts (9 ALS / 100 BLS / 131 PTA); standby location as **text, no coordinates** | Standby points (after geocoding) | ALS count contradicts S1 (9 vs 74); snapshot date unknown |
| S3 | `output 2.csv` | Delhi HMIS, 121,110 rows, 11 districts, FY 2008-09 → 2021-22; ED registrations, trauma, burns, obstetric, snake bite, cardiac, CVA, ED deaths | Call rates and case-mix | District-level aggregates only |
| S4 | `hospital_directory.csv` | 30,273 facilities; **no Delhi records**; 992 NCR-periphery rows; specialty/bed fields empty in 96–99.8% | Locations (Haryana/UP parts of NCR) | No usable capability data |
| S5 | `hand-book-final-2025.pdf` | 447 scanned pages | Population, hospital and bed totals | Needs OCR |
| S8 | `Ambulance operations and response times/dummy_ambulance_data…csv` | 50 records, 73 columns, explicitly "dummy"; 108-style timestamps and IFT reasons | Record schema only | **Not real data** — timing parameters must come from published literature; the manuscript's "anonymised Tamil Nadu sample" claim must be removed |

---

## 5. App reference tables (author-made)

| ID | File | Content | Use |
|---|---|---|---|
| L2 | `condition_severity_mapping.csv` | 15 conditions → severity, specialty, ICU, ventilator, ALS/BLS | App rules, v1 labels |
| S6 | `hospitals.csv` | 25 hospitals in Delhi, Noida, Greater Noida, Gurugram, Faridabad; 8 specialties; beds, ICU beds, ventilators (static snapshot) | App destinations; simulation starting state |
| S7 | `ambulances.csv` | 15 demo ambulances with type, position, status | App demo only |
| — | `triage.csv` (data root) | Identical in size (13,366 bytes) to `MIMIC-IV-ED/triage.csv` | Duplicate of T3 |

Literature PDFs placed in `data/` (2026-11-27; sources for simulation parameters, not datasets): `Analyzing the Maharashtra Ambulance Service 108 … .pdf` (Health Systems & Reform 2024) and `12884_2016_Article_1113.pdf` (BMC Pregnancy and Childbirth 2016, 108 obstetric transport, six states).

Other files in `data/`: `citiCompletionReport_…pdf` (a CITI training certificate — personal document, not a dataset; do not distribute).

---

## 6. Datasets considered but not used

| Dataset | Reason |
|---|---|
| Full MIMIC-IV-ED / MIMIC-IV (Improvement Plan T1–T2) | No PhysioNet credential; NHAMCS used instead (D-25) |
| Yale ED admission dataset | Deferred — no licence on file |
| `govthospitalbeds2013jan.csv` | Excluded in the Improvement Plan (2013; superseded) |
| Any Indian patient-level data | Not collected; would require ethics approval |

## 7. Data governance
- No identifiable patient data is held: NHAMCS, KTAS and the MIMIC demo are de-identified public releases.
- NHAMCS terms: statistical use only; no linkage, no attempt to re-identify.
- MIMIC-IV-ED full data, if obtained later, may not be redistributed.
- `.env` and the "api k" screenshots in the project contain secrets and are **not** data; never share them.
