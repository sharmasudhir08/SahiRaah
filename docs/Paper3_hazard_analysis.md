# SahiRaah: preliminary hazard analysis

Date: December 16, 2026. Item C13 of `Paper3_improvement_plan.md`. Input: S1 to S11 and the open defects of `Paper3_AI_review_analysis.md`, and the open-defects table of `paper3_v2.tex`.

**Status.** Preliminary. Written by the analyst (Claude) from the defects found in the audit, not by a clinician or a safety engineer. Severity and likelihood are qualitative judgements and need clinician review before they are used in a submission or a regulatory file (the project has not decided on a regulatory route; the software is a research prototype, not for clinical use). No live data exist, so likelihood is judged from how easily the situation arises in use, not from observed rates.

Scale. Severity: **S4** delay or wrong care that could cost life; **S3** serious delay; **S2** minor delay or extra work; **S1** nuisance. Likelihood: **L3** arises in ordinary use; **L2** needs an unusual but plausible situation; **L1** needs several things to go wrong together.

## 1. Hazards found and corrected (D-122, D-125)

| ID | Hazard (what goes wrong for the patient) | Source | Before | Control now | Test | Residual |
|---|---|---|---|---|---|---|
| H1 | The caller is told an ambulance is assigned when none is, and waits | S1 | S4 L3 | "No ambulance is free. Call 108 now" card; steps hidden | app harness; emulator retest | S4 L1: the caller must still read and act on the card |
| H2 | "Hospital is ready" shown before the hospital replied | S2 | S3 L3 | step follows the hospital's reply; no timer | app harness; emulator | S2 L1 |
| H3 | No ambulance free: destination chosen by distance, lacks the specialty | S3 | S3 L3 | capable hospital chosen even without an ambulance | backend tests (4 specialties) | S3 L1: capability flags are assumed data |
| H4 | No GPS fix: the alert carries the city centre | S4 | S4 L2 | no alert without a position; "call 108" card | app harness; emulator | S3 L1 |
| H5 | Wrong ambulance type: no BLS request ever; low-severity cases with a red flag got nothing | S5 | S2 L3 | medium requests BLS (ALS fallback); one red flag on low gives medium | 440 app checks | S3 L2: the threshold and the BLS rule await clinician review |
| H6 | Position sent after consent was refused, or in silent mode | S7 | S3 L2 | address lookup stops after refusal and in silent mode | app harness | S2 L1 |
| H7 | Bed counts wrong, so a hospital is chosen that has no bed | S8 | S3 L2 | atomic hold, release once, no add-back after the hospital's own count | backend tests (C7) | S2 L1 |
| H8 | A decline leaves the caller with no hospital and no retry | S9 | S3 L2 | crew kept, new hospital chosen; "dispatcher will choose another; call 108 if not told soon" | backend tests (C8) | S2 L2: if no hospital qualifies, the dispatcher must act |
| H9 | A critical alert requests no ambulance because the phone's demonstration fleet is empty | S10 | S4 L2 | the server decides the request from severity | backend test (C5) | S2 L1 |
| H10 | A crew lowers an SOS case to "low" in one entry | S6 | S4 L2 | lowering needs a written reason, one step at a time, never below high for SOS; floors still apply | backend tests (C9) | S3 L1: a crew can still lower to high, then medium for non-SOS cases |
| H11 | The crew finds ALS is needed but the vehicle is BLS and nobody notices | open | S4 L2 | flag kept on the incident; real-time event to the dispatcher and admin | backend test (C9) | S3 L2: banner and acknowledge button on the dispatcher console, visual only (no sound or escalation); tested by API, not in a browser |
| H12 | The previous patient's AVPU, GCS, red flags or chosen condition carry into a new case | open | S3 L2 | all four are cleared when a new case starts | app harness (C9) | S2 L1; the saved profile (age, sex) deliberately stays, see H17 |
| H13 | A queued alert expires after 30 minutes and the caller does not know | open | S4 L2 | the app remembers the dropped alert and shows a warning until dismissed, also after reopening | app harness (C10) | S3 L2: the warning appears only if the app is opened |
| H22 | Anyone who guessed an incident id could read the caller's position; the legacy driver endpoint moved ambulances without a key; personal data kept without limit | open defect (C14) | S3 L2 | tracking needs a random key from the phone (only its hash is stored); the legacy endpoint is closed unless a key is set; caller erase; 30-day retention purge; per-address limits on address, speech and voice endpoints | backend tests (C14); emulator E10 | S2 L2: the erase button is tested only on an emulator; the 30-day period and the legal basis are unchecked; SOS itself still needs no login, by design |

## 2. Hazards still open

| ID | Hazard | Source | Rating | Why it remains | What would close it |
|---|---|---|---|---|---|
| H14 | The model alone misses most critical outcomes in children aged 11 to 17 (3.3%), obstetric and gynecologic complaints (3.7%), trauma (43.9%) and ages 0 to 10 (39.0%); the rules carry these | S11, exp. 2.1 | S4 L3 | model is trained on adult-dominated data; the app expresses only 15 conditions | clinician-adjudicated scenarios (experiment 2.3); child and obstetric rules reviewed by a clinician |
| H15 | Child heart rate and respiratory rate now use the O'Leary 2015 emergency-department centiles (low-urgency, afebrile children, one Australian hospital); systolic pressure and shock-index limits are still adult | open defect | S3 L2 | no sourced paediatric limits yet; the crew now sees a warning when a child under 16 is assessed with vitals | cited age-banded limits, clinician sign-off |
| H16 | Only four specialties tracked (cardiology, neurology, trauma, gynecology) | open defect | S3 L2 | other needs (burns, paediatric, poisoning) cannot be matched to a hospital | extend the capability table from a real hospital source |
| H17 | The saved profile age or sex belongs to the owner, but the patient may be someone else | analysis | S2 L3 | by design, the profile makes the model usable; the result does not show which age was used | show age and sex on the result card; one-tap "someone else" |
| H19 | Over-triage from the 1.49% threshold raises six conditions, three of low severity; ambulance load and alert fatigue | D-124 | S2 L3 | cost accepted to reach at least 80% sensitivity; sensitivity falls to 78% at 1.5% | clinician review of the threshold; a pilot with real call volumes |
| H20 | Model and rules rest on US emergency-department data; India performance is lower (frozen model AUROC 0.712 on the Indian set) | Paper 1 | S3 L3 | the refit model reaches 0.827 but is not in the app | deploy the India refit after external validation |
| H21 | The app was tested on an emulator, not on a physical phone, and not with live callers | limitation | S3 L2 | not done | physical-phone test; usability study |

## 3. What this analysis does not cover

It does not cover cyber-security (beyond H22), voice-recognition errors, language-translation errors, SMS delivery failures or the ambulance crew's own app. It does not include a clinician's severity ratings or a failure-mode count. These are the next steps once the clinician reviewer is available. The reviewer is a relative of the PI, and that relationship must be stated.

## 4. Use in the paper

Paper 3 may state that a preliminary hazard analysis was made (14 hazards corrected, 7 open) and give the open ones in its limitations table. It must not claim the software is safe, or that the ratings were clinician-assigned.
