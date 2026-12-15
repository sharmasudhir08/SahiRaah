# Dataset bibliography — SahiRaah programme (Papers 1, 2, 3)

**Updated:** 2026-11-27 · BibTeX: `datasets.bib` (same keys) · Search evidence: `web_search_log.md` (S-xx).
**Status codes:** ✅ verified against a primary source · ⚠️ partly verified (open point stated) · 🔒 project-internal (no external citation; described in the Methods).

| Key | Dataset | Used in | Status |
|---|---|---|---|
| `nchs_nhamcs_ed` | NHAMCS ED public-use files 2011–2022 | P1 (development, locked test); P2 (patient profiles) | ✅ (no official citation string exists; S-04) |
| `moon2019ktas` | KTAS dataset (Moon et al. 2019) | P1 (external validation) | ✅ S-01 |
| `titco2017dataset` | TITCO-I dataset v1 (TITCO collaborators) | P1 (Indian validation, updating); P2 (trauma profiles, transfers) | ✅ dataset README |
| `titco_zenodo` | TITCO-I v1.0.0 Zenodo archive | P1, P2 | ⚠️ DOI verified by matching MD5 at download; re-open the record before submission (S-03) |
| `johnson2023mimicivedemo` | MIMIC-IV-ED Demo v2.2 | Preliminary check only (not in the papers' results) | ✅ S-02 |
| `goldberger2000physionet` | PhysioNet platform (required with any PhysioNet dataset) | With the MIMIC demo | ✅ S-05 |
| `pollard2026physionet` | PhysioNet platform paper requested by PhysioNet (2026) | With the MIMIC demo | ⚠️ DOI seen on PhysioNet; full author list not yet checked (S-02) |
| `cats_achievements` | CATS Delhi official call and transport statistics | P2 (demand, validation target) | ✅ S-09 |
| `cats_locations` | CATS ambulance location points (web page) | P2 (standby points) | ✅ URL recorded in the project |
| `cats_fleet2026` | CATS fleet statement, 1 July 2026 | P2 (fleet size, ALS/BLS mix) | ⚠️ supplied by the PI; original URL to be confirmed |
| `cats_eval2001` | CATS evaluation study, Delhi Planning Dept, 2001 | P2 (historical context; trauma share) | ✅ S-09 |
| `hmis_delhi_dataful` | Delhi HMIS district-year indicators 2008-09 to 2021-22 | P2 (case-mix context) | ⚠️ probable source (row count and period match; S-10); original government listing not confirmed |
| `ndhs_hospital_directory` | National Hospital Directory (data.gov.in) | P2 (NCR-periphery locations) | ✅ URL recorded in the project |
| `delhi_handbook2025` | Delhi Statistical Handbook 2025 (via OpenCity) | P2 (population, beds) | ✅ URL recorded in the project |
| `delhi_bedportal_archive` | Delhi Government hospital bed portal, archived 2020–2023 | P2 (ICU capacity, locations) | ✅ dataset README (Wayback Machine retrieval) |
| `hotosm_ind_health` | HOT OSM Health Facilities of India (export 2026-10-11) | P2 (hospital locations, names) | ⚠️ on-disk metadata and download URL; HDX page not confirmed (S-06) |
| `geofabrik_india_2026` | OpenStreetMap via Geofabrik, India Northern + Central Zone, 2026-11-26 | P2 (road network, travel times) | ✅ S-07 |
| `osm_contributors` | OpenStreetMap contributors (ODbL attribution) | P2 | ✅ licence requirement |
| `worldpop_r2025a` | WorldPop Global 2, R2025A v1, constrained 100 m | P2 (placing calls) | ✅ S-08 (WorldPop's own citation text still to copy) |
| `sahiraah_text_ab_c` | SahiRaah bilingual text test sets A–C | P3 (interface evaluation) | 🔒 |
| `sahiraah_condition_map` | SahiRaah condition → severity/specialty mapping | P1 (complaint groups), P3 | 🔒 |
| `sahiraah_hospital_table` | Author-compiled Delhi NCR hospital capability table (25 hospitals) | P2 (specialties), P3 (app demo) | 🔒 |

**Excluded from all papers:** the author-generated synthetic patient records (PI rule) and the "108" sample file (dummy data).

---

## Full entries

### Patient-level clinical data
1. **[nchs_nhamcs_ed]** National Center for Health Statistics. *National Hospital Ambulatory Medical Care Survey: Emergency Department public-use data files and documentation, 2011–2022.* Hyattsville, MD: NCHS. https://www.cdc.gov/nchs/nhamcs/documentation/ — e.g. 2022 documentation https://ftp.cdc.gov/pub/HEALTH_STATISTICS/NCHS/Dataset_Documentation/NHAMCS/doc22-ed-508.pdf. Terms: statistical use only; no linkage or re-identification.
2. **[moon2019ktas]** Moon SH, Shim JL, Park KS, Park CS. Triage accuracy and causes of mistriage using the Korean Triage and Acuity Scale. *PLoS ONE.* 2019;14(9):e0216972. doi:10.1371/journal.pone.0216972. PMCID: PMC6730846. Dataset: supporting information S1 (`pone.0216972.s001.xlsx`). Licence CC BY.
3. **[titco2017dataset]** TITCO collaborators. *TITCO dataset version 1.* 2017. Available from https://github.com/titco/titco-I. Licence CC BY 4.0 plus the TITCO data-sharing policy (acknowledge the consortium; no re-identification; send publications to TITCO; hospital-level analyses need permission).
4. **[titco_zenodo]** TITCO-I v1.0.0 [dataset archive]. Zenodo. doi:10.5281/zenodo.7832819. MD5 3d5b1addf237964aff0997cb1c8d58ce.
5. **[johnson2023mimicivedemo]** Johnson A, Bulgarelli L, Pollard T, Celi LA, Horng S, Mark R. *MIMIC-IV-ED Demo* (version 2.2). PhysioNet; 2023. doi:10.13026/jzz5-vs76. Licence ODbL v1.0.
6. **[goldberger2000physionet]** Goldberger AL, Amaral LAN, Glass L, Hausdorff JM, Ivanov PCh, Mark RG, Mietus JE, Moody GB, Peng CK, Stanley HE. PhysioBank, PhysioToolkit, and PhysioNet: components of a new research resource for complex physiologic signals. *Circulation.* 2000;101(23):e215–e220. doi:10.1161/01.CIR.101.23.e215.
7. **[pollard2026physionet]** Pollard T, et al. [PhysioNet platform paper]. *Nature Health.* 2026. doi:10.1038/s44360-026-00096-z. *(Author list, title and volume to be completed from the publisher.)*

### Delhi emergency-service and health-system data
8. **[cats_achievements]** Centralized Accident and Trauma Services (CATS), Government of NCT of Delhi. *Achievements* [web page; year-wise calls 1998–2022; FY 2021-22 calls and patients transported]. https://cats.delhi.gov.in/cats/achievements (accessed 27 Nov 2026).
9. **[cats_locations]** Centralized Accident and Trauma Services (CATS), Government of NCT of Delhi. *Location points of ambulances* [web page]. https://cats.delhi.gov.in/cats/location-points-ambulance (accessed 27 Nov 2026).
10. **[cats_fleet2026]** Centralized Accident and Trauma Services (CATS), Government of NCT of Delhi. *Details of ambulances as on 1 July 2026* [document `ambulance_detailsjuly26.docx`]. Supplied by the principal investigator; original web location to be confirmed.
11. **[cats_eval2001]** Planning Department, Government of NCT of Delhi. *Evaluation study on Centralized Accident & Trauma Services (CATS).* February 2001. https://delhiplanning.delhi.gov.in/sites/default/files/evaluation_study_on_centralized_accident_trauma_services_cats.pdf
12. **[hmis_delhi_dataful]** Health Management Information System (HMIS), Ministry of Health and Family Welfare. *District and year-wise data related to all health indicators under HMIS for Delhi, 2008-09 to 2021-22* [dataset re-hosted by dataful.in]. https://dataful.in/datasets/14272 (probable source of the project file; 121,110 rows).
13. **[ndhs_hospital_directory]** Government of India. *National Hospital Directory with geo code and additional parameters* [dataset]. Open Government Data Platform India. https://www.data.gov.in/resource/national-hospital-directory-geo-code-and-additional-parameters-updated-till-last-month. Licence GODL-India.
14. **[delhi_handbook2025]** Directorate of Economics and Statistics, Government of NCT of Delhi. *Delhi Statistical Hand Book 2025.* Via OpenCity: https://data.opencity.in/dataset/delhi-statistical-handbooks
15. **[delhi_bedportal_archive]** Government of NCT of Delhi. *Hospital bed availability portal* (coronabeds.jantasamvad.org; files `covid-info.js`, `covid-facilities.js`), 293 archived versions June 2020 – December 2023, retrieved from the Internet Archive Wayback Machine, 27 Nov 2026. Reference snapshot 18 Dec 2023.

### Geographic data
16. **[hotosm_ind_health]** Humanitarian OpenStreetMap Team (HOT). *India health facilities (OpenStreetMap export)*, export dated 11 Oct 2026, collection `hotosm_ind_health_facilities`. https://production-raw-data-api.s3.amazonaws.com/ISO3/IND/health_facilities. Data © OpenStreetMap contributors, ODbL.
17. **[geofabrik_india_2026]** Geofabrik GmbH. *OpenStreetMap data extracts: India — Northern Zone and Central Zone* (snapshot 26 Nov 2026). https://download.geofabrik.de/asia/india.html. Data © OpenStreetMap contributors, ODbL.
18. **[osm_contributors]** OpenStreetMap contributors. *OpenStreetMap.* https://www.openstreetmap.org. Licence ODbL 1.0.
19. **[worldpop_r2025a]** WorldPop. *Global 2 population counts, R2025A v1: constrained estimates 2015–2030, 100 m (3 arc-second), India 2025.* University of Southampton; 2025. doi:10.5258/SOTON/WP00839. Licence CC BY 4.0.

### Project-internal data (described in the Methods; no external citation)
20. **[sahiraah_text_ab_c]** Bilingual (Hindi, Hinglish, English) symptom-description test sets A, B, C: 66 + 51 + 54 = 171 author-written sentences.
21. **[sahiraah_condition_map]** Condition → severity, specialty, ICU, ventilator and ALS/BLS mapping (15 conditions), and the 21-group complaint rules (`validation/complaint_groups.py`).
22. **[sahiraah_hospital_table]** Delhi NCR hospital capability snapshot (25 hospitals; specialties, beds, ICU, ventilators).
