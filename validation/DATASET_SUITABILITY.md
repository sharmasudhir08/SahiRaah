# Suitability of "Original datasets" for Sanjeevani (assessed 2026-11-27)

**Source checked:** the downloaded project archive → `sanjeevani/sanjeevani/Original datasets /`. The folder name in the zip has a trailing space. All 6 files are **byte-identical (SHA-256)** to the original dataset folder.

| ID | File | What it really contains (verified) | Suitable for | Not suitable for | Verdict |
|---|---|---|---|---|---|
| D5 | `ambulance_detailsjuly26.docx` | CATS fleet as of 1 July 2026: **318 ambulances, 74 ALS (39 ALS + 11 neonatal hired; 24 owned), 236 BLS, 8 PTA**. Operators, contract periods and monthly hiring rates (₹1.95–2.48 lakh per ambulance). LOI for 20 geriatric ALS units. | Fleet size and ALS/BLS mix for the simulation; cost per ambulance for a cost analysis | Locations | ✅ **Use** (simulation fleet composition) |
| D4 | `location-points-ambulance.html` | CATS page with **4 tables, 380 rows**: table 1 has 240 vehicles across 12 districts (**9 ALS / 100 BLS / 131 PTA**); tables 2–4 have 140 BLS. Columns: district, vehicle no., call sign, type, base station, **location point as text (no coordinates)**. | Standby-point locations after geocoding the text addresses | Fleet type mix: it contradicts D5 (9 ALS vs 74 ALS), and the snapshot date is unknown | ⚠️ **Use for locations only.** Geocode the standby points; take type proportions from D5 and state the discrepancy |
| D6 | `hospital_directory.csv` | National Hospital Directory, 30,273 facilities. **No record has State = Delhi.** NCR districts (Haryana and UP parts): 992 rows. **Specialties are "0" in 96%, facilities "0" in 98%, beds "0" in 99.8%.** Coordinates are present for a minority. | Locations of NCR facilities outside Delhi | Capability (specialty, ICU, beds) | ⚠️ **Locations only, NCR periphery.** Capability must come from D3 or OSM/ABDM |
| D7 | `output 2.csv` | Delhi HMIS, 121,110 district-level rows, 11 districts, fiscal years 2008-09 to 2021-22. **ED-specific indicators**: ED registrations, emergency trauma, burns, obstetric complications, snake bite, acute cardiac, CVA, ED deaths (275 rows each). | **Demand and case-mix for the simulation** (arrival rates by district and condition) | Patient-level modelling | ✅ **Use** (key simulation input) |
| D8 | `dummy_ambulance_data...csv` | **50 records, 73 columns, explicitly named "dummy".** Tamil Nadu districts, placeholder IDs (AMB-001, HOSP_A), triage colours, timestamps (call → scene → hospital → base), IFT reasons. | **Data schema only** (what a 108 record looks like) | Any numeric parameter (timing distributions) | ❌ **Not suitable as data.** Use for the schema and cite timing from the published literature instead. Remove the "Tamil Nadu 108 anonymised sample" claim from the manuscript |
| D9 | `hand-book-final-2025.pdf` | Delhi Statistical Handbook 2025, **447 pages, scanned images** (no usable text layer) | District population, hospital and bed counts (demand calibration) | Automated extraction without OCR | ⚠️ **Use after OCR** of the relevant tables only |

## Overall
- **Simulation (dispatch study): suitable with corrections.** Fleet from D5, standby locations from D4 (geocoded), demand from D7 (with D9 for population), hospitals from D3 + D6 + OSM.
- **Triage model: none of these files is usable.** None has patient-level vital signs with triage labels. The triage model uses KTAS (v2) and NHAMCS (v3).
- **Manuscript corrections needed** (Table 1):
  - D4: 380 vehicles, with only 9 ALS in the main table.
  - D6: specialty and bed fields are essentially empty.
  - D8: a dummy schema, not real data.
  - D9: image-only.
