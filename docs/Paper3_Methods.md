# Paper 3 — Methods (draft for the manuscript)

**Working title:** SahiRaah: design, development and technical evaluation of a bilingual mobile app for triage-guided ambulance and hospital coordination in India *(to be refined)*
**Version:** 2026-11-27 · **Status:** methods drafted before any app evaluation is run (plan `paper/paper3-plan.md`). Objective status:
- **approved:** O3.2 (moved from Paper 2, D-64) and O3.6 (explainable AI, D-65);
- **approved by the PI on 2026-11-27 ("I approved all"):** O3.1, O3.3, O3.4, O3.5 and O3.7 (D-74).

**No evaluation result is reported here.**
**Reporting guideline (candidates, to verify):** WHO mERA or iCHECK-DH.
**Relation to other papers:** SahiRaah is the final outcome of the research programme. It runs the triage model of Paper 1 and the dispatch policy of Paper 2, and both papers are cited. The patent draws on the same material.

---

## 2.1 Study design

This is a system-development and technical-evaluation study of the SahiRaah app. It has no human participants, unless the optional usability study (O3.5) is approved and has received institutional ethics approval first.

## 2.2 System description (O3.1)

**Table 1. Components**

| Component | Users | Technology | Key functions |
|---|---|---|---|
| Caller app | Patients and bystanders | Installable progressive web app (PWA), offline-first; Hindi and English | SOS, symptom description (text or voice), on-phone triage, live tracking, SMS fallback when offline |
| Driver app | Ambulance crews | Web app packaged for Android (Capacitor) | Job accept, navigation, background GPS, status updates |
| Dispatcher console | Control room | React + TypeScript web app | Live map, incident queue, B3 recommendation with **cost breakdown**, manual override, fleet status |
| Hospital console | Emergency departments | React + TypeScript web app | ICU, bed and ventilator status updates; pre-alerts with accept or decline (a decline re-routes); ICU bed hold |
| Server | — | FastAPI; SQLite now, PostgreSQL in production; WebSocket live feed | OTP login and roles, incident lifecycle, joint dispatch (`sim/dispatch.py`, identical to Paper 2), audit trail, rate limits, SMS through TRAI-DLT templates |

The triage model is the frozen Paper 1 model. It runs on the phone (exported for in-browser inference) and on the server.

## 2.3 Data used by the app and its evaluation

**Table 2. Datasets**

| Data | Role in Paper 3 | Source | Reference |
|---|---|---|---|
| Paper 1 triage model (trained on NHAMCS ED 2011–2018) | Triage engine in the app | Paper 1 | [D1], Paper 1 |
| Paper 2 dispatch inputs: road network, hospital capacity and locations, CATS fleet and standby points | Dispatch engine and demo configuration | Paper 2 | [D5]–[D13] |
| Bilingual symptom test sets A, B, C (171 author-written sentences in Hindi, Hinglish and English; 66 + 51 + 54) | Interface evaluation (O3.2); indicative only | Project data | [P1] |
| Optional independent test set (about 500 sentences written by people outside the team) | Interface evaluation (O3.2) | To be collected, if the PI approves | — |
| Condition → severity / specialty / ICU / ALS mapping (15 conditions) and the 21 complaint-group rules | Turns app inputs into the Paper 1 model's features | Project data | [P2] |
| Fixed parity test set: de-identified NHAMCS development visits plus dispatch situations taken from the Paper 2 simulation (built from real data) | Parity testing only (O3.3, O3.6); no clinical claims | NHAMCS [D1]; Paper 2 | — |

No real patient is enrolled, and no identifiable personal data are used in this paper's evaluation. Incident data from the live app are personal data and are kept out of research files.

## 2.4 Evaluation

**O3.2: bilingual interface, offline use and low-end phones (approved; moved from Paper 2)**
- **Text understanding:** accuracy and "ask again" rate by language on sets A–C (and the independent set, if approved), with Wilson 95% CIs. Results are described as indicative, because the sets are small and written by the authors.
- **Offline SOS test:** airplane mode → SMS fallback → retry queue → server acknowledgement; success rate over repeated trials.

**O3.3: faithfulness to the research code (proposed)**
- **Triage parity:** phone-side and server-side predictions are compared with the research Python code on the **full locked-test set**. Target: identical decisions (ALS/BLS, triage colour, review flag) and |Δp| ≤ 10⁻⁴, with every near-threshold case listed (D-79/M27; float32 export and re-implemented imputation make 10⁻⁶ unrealistic).
- **Dispatch parity:** the server's B3 choices are compared with `sim/dispatch.py` on dispatch situations recorded from the Paper 2 simulation. No synthetic data are used (PI rule). Target: 100% identical.

**O3.4: technical performance (proposed)**
- on-device triage time on a low-end Android phone (median and 90th percentile over repeated runs);
- app download and installed size;
- end-to-end SOS time (tap → server acknowledgement) on mobile networks;
- server load test (concurrent incidents) and a security review (OWASP).

**O3.5: usability (decided, D-74; after institutional ethics approval)**
- **Participants:** 20–30 users across callers (adult volunteers), drivers and paramedics, dispatchers, ED nurses and doctors.
- **Tasks:** scripted emergencies on a test phone (no real patients).
- **Measures:** System Usability Scale (SUS, English or Hindi), think-aloud with problem coding by severity, task completion and time.
- Written informed consent (`paper/ethics/consent_form_EN_HI.md`).

**O3.7: real-world evidence (decided, D-74; after ethics approval and a data-sharing agreement)**
- **Silent-mode (shadow) pilot** at a partner ambulance service or hospital in Delhi NCR for [N] weeks.
  - SahiRaah receives a pseudonymised copy of incoming calls or ED arrivals and computes its triage, ALS/BLS and destination recommendations **without displaying them**.
  - Measures: agreement with actual decisions; under-triage and over-triage against recorded outcomes; estimated time difference to a capable hospital. All with 95% CIs, descriptive.
  - Waiver of individual consent requested (minimal risk, routine data, ICMR 2017).
- **Explanation usefulness:** clinicians and dispatchers rate the triage reasons and dispatch breakdowns (5-point Likert), and complete short decision tasks on de-identified past cases with and without explanations (paired comparison of accuracy and confidence).

**O3.6: explainable app (approved, D-65)**
- **What is shown:** dispatchers see the top-3 SHAP reasons for each triage, and every B3 recommendation comes with its exact cost breakdown, margin and counterfactuals (`b3_explain`, as in Paper 2). Hospitals see the triage summary attached to each pre-alert.
- **Explanation parity:** reasons and breakdowns shown in the app are compared with the research code on the fixed test set. Target: 100% identical.
- **Latency:** time to display the explanations, measured on the low-end phone.
- **Understandability:** assessed only within the optional usability study (O3.5).

**Design and safety additions (D-71, D-74)**
- **Triage display aligned with the AIIMS Triage Protocol colours (C6):** red / yellow / green, familiar to Indian ED staff. The model's ALS rule maps to red, and the conformal "review" label (Paper 1, O1.11) is shown as "needs review".
- **Hospital pre-alert with accept / decline and ICU bed hold:** this feature is the one whose value Paper 2 estimates in simulation (refusal scenario, B8). In Paper 3 it is evaluated technically (latency, re-routing after a decline).
- **Safety case (C4):**
  - hazard analysis covering mis-triage, wrong destination, connectivity loss, GPS error and stale hospital data;
  - risk controls;
  - SaMD risk classification under CDSCO guidance;
  - data protection impact assessment under the DPDP Act 2023.

**N7: vignette-based explanation-usefulness experiment (D-79)**
- **Need:** ethics approval; **no partner service required**.
- **Participants:** 20–30 dispatchers or emergency clinicians.
- **Task:** each participant makes ALS/BLS and destination decisions on case vignettes built from de-identified public records (locked-test and TITCO-I cases).
- **Design:** cases are randomised to **with** or **without** the SahiRaah explanations (SHAP reasons, dispatch cost breakdown, review flag); crossover within participants.
- **Outcomes:** decision accuracy against the recorded outcome, decision time, trust calibration (agreement when the model is right vs wrong) and SUS.
- **Analysis:** mixed-effects models with participant and case as random effects.

**N8: fidelity-and-safety case (D-79)**
- **End-to-end decision parity** for every app decision (triage, ALS, B3 choice, explanation) on the full locked-test set and on recorded Paper-2 simulation traces.
- **FMEA hazard analysis** covering mis-triage, wrong destination, connectivity loss, GPS error, stale hospital data and model drift.
- **Degraded-mode evaluation:**
  - offline operation;
  - stale ICU status;
  - missing vital signs (call-time model as fallback; Paper 1 A2).
- **Release gate:** no public release before the Paper-1 model swap (A2), parity tests and a clinical-safety/regulatory review (CDSCO). The prototype shows a "research prototype — not for clinical use" notice (D-79/M26).

## 2.5 Software, privacy and compliance

- **Code:** caller app (PWA), React consoles, FastAPI backend and Capacitor Android project, built with continuous integration and automated tests (pytest, Playwright).
- **Privacy:** follows India's Digital Personal Data Protection Act 2023 (consent, purpose limitation, data stored in India).
- **SMS:** sent through TRAI-registered DLT templates.
- **Regulation:** guidance from CDSCO on software as a medical device will be sought before any clinical deployment.

## 2.6 Ethics
- **Decision (D-74):** institutional ethics approval will be sought for the usability study, the explanation-usefulness study and the silent-mode pilot (draft application: `paper/ethics/IEC_application_draft.md`). CTRI registration is advisable for the pilot.

- **Technical evaluation:** uses no human participants and no identifiable data.
- **Usability study and pilot:** both require institutional ethics approval first.

---

## Dataset references
- **[D1]–[D13]:** as in the Paper 1 and Paper 2 Methods; full entries in `paper/references/datasets_bibliography.md` and `datasets.bib`.
- **[P1]** SahiRaah bilingual symptom test sets A, B, C (project data; to be released with the code).
- **[P2]** SahiRaah condition mapping and complaint-group rules (`validation/complaint_groups.py`; project data; to be released with the code).
