# Data: what is used, where it comes from, what is not in this repository

**No raw patient data and no third-party dataset is copied into this repository.** The datasets are public or restricted-access sources. Each one is listed with its access terms in `docs/data-summary.md` (verified counts) and `docs/datasets_bibliography.md` (citations and verification status). Download each one from its source and place it under `data/` as the scripts expect (paths are set in `sim/config.py` and `validation/v3_common.py`).

| Dataset | Used in | Access, as recorded in `docs/data-summary.md` | In this repository |
|---|---|---|---|
| NHAMCS emergency department public-use files 2011 to 2022 (CDC, NCHS) | Papers 1 and 2 | public-use; statistical use only, no linkage or re-identification | no |
| KTAS triage dataset (Moon et al., PLoS ONE 2019) | Paper 1 external validation | CC BY | no |
| MIMIC-IV-ED demo v2.2 (PhysioNet) | preliminary check only, not in the papers' results | open demo | no |
| TITCO-I Indian trauma cohort | Papers 1 and 2 | CC BY 4.0 **and the TITCO data-sharing policy**: obtain it from the source and follow the policy | no |
| Delhi CATS fleet, call statistics and ambulance locations; Delhi hospital bed portal archive; Delhi HMIS indicators; National Hospital Directory; Delhi Statistical Handbook | Paper 2 | official or open government sources, see the table | derived simulation inputs only, in `deposit/` (layer 3) |
| HOT OSM health facilities, OpenStreetMap (Geofabrik), WorldPop | Paper 2 | ODbL (OpenStreetMap, HOT OSM) and as recorded for WorldPop | no |
| `data/ambulances.csv`, `data/hospitals.csv`, `data/condition_severity_mapping.csv` | Paper 3 app and backend | author-made demonstration tables, with assumed hospital capabilities | **yes** (small, author-made) |

Checksums of the downloaded archives are recorded in the data-summary document. The model weights, the saved out-of-fold predictions and the large simulation inputs are listed with SHA-256 hashes in `deposit/DEPOSIT_MANIFEST.csv`.

**Synthetic data.** The 3,000-record synthetic set and the v1 model that was trained on it are used for software tests only and appear in no paper.

**The 25-case clinician review.** The guideline and the final results are described in the manuscript. The answer key is not published, so that the review stays blind.
