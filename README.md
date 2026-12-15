# SahiRaah research project

Code, tests and results behind three manuscripts on emergency triage and ambulance coordination in India (Sharda University, Greater Noida):

1. **Paper 1, triage model.** A gradient-boosted model (named Yeshua) that predicts critical outcomes from triage information, developed on US emergency visits, validated across time, regions, Korea and India.
2. **Paper 2, dispatch simulation.** A discrete-event simulation of joint ambulance and hospital dispatch in Delhi, driven by patient-level triage output.
3. **Paper 3, the SahiRaah app.** A bilingual caller app, a product backend and consoles, with a technical verification of the prototype.

> **Research prototype. Not for clinical use.** No patient was treated with it and no real emergency call was handled. The synthetic-data model `ml_backend.py` is kept only because some scripts import its constants; none of its results are used in any paper.

**Status:** private repository for reviewers. Manuscripts are under submission and are not in this repository. Code is under the MIT licence (`LICENSE`); documents, results and author-made tables are under CC BY 4.0 (`LICENSE-DOCS-AND-RESULTS.md`). Third-party datasets keep their own terms (`DATA.md`). Repository: https://github.com/sharmasudhir08/SahiRaah

## How the project is organised: three layers

| Layer | Where | What |
|---|---|---|
| 1. Code and proof of method | this repository | scripts, tests, frozen configurations, model manifests with SHA-256 hashes, small result tables, the decision log |
| 2. Data | **not copied**; see `DATA.md` | public source, access terms, checksums and how to fetch each dataset |
| 3. Large artifacts | Zenodo or OSF deposit (DOI to be added) | model weights, large result files and simulation inputs; the list with SHA-256 hashes is `deposit/DEPOSIT_MANIFEST.csv` |

## Quick checks without any data (about 5 minutes)

```
node validation/test_phone_parity.js             # phone model equals the Python model on 3,000 random inputs
node validation/test_app_ambulance_type.js       # app decision code, conformance and source checks (155 checks on this copy; 461 when native/copy_web.js has generated the two native copies)
python -m pytest product/backend/tests -q        # backend tests (30), needs product/requirements-lock.txt
python sim/test_dispatch.py                      # dispatch policy unit tests
```

Everything else needs the datasets in `DATA.md`. `REVIEWERS_MAP.md` lists, claim by claim, which script produces it and where its result is saved.

## Rules the project followed (see `validation/DECISIONS.md`)
- The 2019 to 2022 test years were opened once, after the configuration was frozen (`models/registry/v3_final_*/config_v3.json`).
- Every trained model is archived in a new registry folder with a hash manifest; none was overwritten.
- Negative and unfavorable results are reported.
- Rows of the decision log that are not method decisions are withheld from this public copy and marked as such.
