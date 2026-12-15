"""Shared v3 (Paper 1) cohort loader, outcome definitions and clinical scores.
Used by Phase 2 (development years) and by the single locked evaluation (test years).
Phase 1 keeps its own smoke-tested loader; this one is a superset with identical inclusion, exclusion,
plausibility and feature rules. Phase 2 checks that the two give the same development counts.
"""
import os, re, glob, numpy as np, pandas as pd
import complaint_groups as cg

NUM = ["age", "hr", "sbp", "rr", "spo2", "temp_c"]
FEATS = NUM + ["female"] + [f"cc_{g}" for g in cg.GROUPS]
FEATS_VITALS = NUM + ["female"]                                      # ablation: no complaint (RQ1.3)
FEATS_CALL = ["age", "female"] + [f"cc_{g}" for g in cg.GROUPS]      # D-77 / M1: Tier 1, information available at the emergency CALL
LIMITS = {"age": (0, 120), "hr": (20, 250), "sbp": (40, 300), "rr": (4, 80), "spo2": (50, 100), "temp_c": (30, 44)}
DEV_YEARS, TEST_YEARS = set(range(2011, 2019)), set(range(2019, 2023))
SEV = {1: 3, 2: 2, 3: 1, 4: 0, 5: 0}                                  # IMMEDR -> 0 low, 1 medium, 2 high, 3 critical
LEVELS = ["low", "medium", "high", "critical"]
TRAUMA_GROUPS = {"trauma_injury", "burns"}


def year_of(f): return int(re.search(r"20\d\d", os.path.basename(f)).group())


def load(years, allow_test=False):
    """Visits with triage level 1-5, excluding those who left unseen / before treatment complete / against advice."""
    years = set(years)
    if (years & TEST_YEARS) and not allow_test:
        raise RuntimeError("TEST LOCK: test years requested without allow_test=True")
    files = sorted([f for f in glob.glob("data/NHAMCS-ED/extracted/*.dta") if year_of(f) in years], key=year_of)
    lab, out, flow = {}, [], {"triaged_1_5": 0, "excluded_left_unseen_or_AMA": 0}
    for f in files:
        with pd.io.stata.StataReader(f) as r:
            vl = r.value_labels(); fmt = dict(zip(r._varlist, r._lbllist)); have = set(r.variable_labels())
        if fmt.get("RFV1") in vl: [lab.setdefault(int(k), t) for k, t in vl[fmt["RFV1"]].items() if int(k) > 0]
        left = [c for c in ["LEFTBTRI", "LEFTATRI", "LWBS", "LBTC", "LEFTAMA"] if c in have]
        opt = [c for c in ["AMBTRANSFER"] if c in have]
        d = pd.read_stata(f, columns=["AGE", "SEX", "IMMEDR", "TEMPF", "PULSE", "RESPR", "BPSYS", "POPCT", "RFV1", "ADMIT", "DIEDED",
                                      "ENDOINT", "CPR", "HDSTAT", "ADMITHOS", "ARREMS", "RACERETH", "PATWT", "HOSPCODE", "CPSUM", "REGION"] + left + opt, convert_categoricals=False)
        d = d[d.IMMEDR.between(1, 5)]; flow["triaged_1_5"] += len(d)
        gone = d[left].eq(1).any(axis=1) if left else pd.Series(False, index=d.index)
        flow["excluded_left_unseen_or_AMA"] += int(gone.sum()); d = d[~gone]
        neg = lambda s: s.where(s >= 0).astype(float)
        e = pd.DataFrame({
            "year": year_of(f), "age": neg(d.AGE), "female": (d.SEX == 1).astype(float), "hr": neg(d.PULSE).where(d.PULSE != 998),
            "sbp": neg(d.BPSYS), "rr": neg(d.RESPR), "spo2": neg(d.POPCT), "temp_c": (neg(d.TEMPF) / 10 - 32) * 5 / 9,
            "rfv1": d.RFV1.astype(int), "triage": d.IMMEDR.astype(int),
            "crit": ((d.ADMIT == 1) | (d.DIEDED == 1) | (d.HDSTAT == 2) | (d.ENDOINT == 1) | (d.CPR == 1)).astype(int),   # D-46
            "crit_icu_death": ((d.ADMIT == 1) | (d.DIEDED == 1) | (d.HDSTAT == 2)).astype(int),   # D-77 / M7: without intubation/CPR (incorporation-bias sensitivity)
            "admit": (d.ADMITHOS == 1).astype(int), "icu": (d.ADMIT == 1).astype(int), "or_": (d.ADMIT == 3).astype(int),
            "cath": (d.ADMIT == 5).astype(int), "intub": (d.ENDOINT == 1).astype(int),
            "ambulance": (d.ARREMS == 1), "race": d.RACERETH.astype(int), "patwt": d.PATWT.astype(float),
            "cluster": str(year_of(f)) + "_" + d.HOSPCODE.astype(int).astype(str), "region": d.REGION.astype(int),   # D-77: M9 cluster bootstrap; N3
            "transfer_in": (d.AMBTRANSFER == 1) if "AMBTRANSFER" in d else pd.Series(np.nan, index=d.index)})
        out.append(e)
    D = pd.concat(out, ignore_index=True)
    for c, (lo, hi) in LIMITS.items(): D[c] = D[c].where(D[c].between(lo, hi))
    D["group"] = D.rfv1.map(lambda c: cg.group_of(lab.get(c, "")) if c > 0 else "other")
    D["rfv1_text"] = D.rfv1.map(lambda c: lab.get(c, ""))
    for g in cg.GROUPS: D[f"cc_{g}"] = (D.group == g).astype(float)
    D["sev"] = D.triage.map(SEV).astype(int)
    D["trauma"] = D.group.isin(TRAUMA_GROUPS)
    flow["analysed"] = len(D); flow["critical_events"] = int(D.crit.sum())
    if not allow_test: assert D.year.max() <= 2018, "TEST LOCK VIOLATED"
    return D, flow


REQUIRED = ["AGE", "SEX", "IMMEDR", "TEMPF", "PULSE", "RESPR", "BPSYS", "POPCT", "RFV1", "ADMIT", "DIEDED", "ENDOINT", "CPR", "HDSTAT",
            "ADMITHOS", "ARREMS", "RACERETH", "PATWT", "HOSPCODE", "CPSUM", "REGION"]
LABELLED = ["ADMIT", "IMMEDR", "HDSTAT", "ARREMS", "DIEDED", "ENDOINT", "CPR", "ADMITHOS", "SEX"]


def schema_report(years):
    """M4 (D-75): variable names and value labels per year, read from the Stata headers ONLY (no data rows are read),
    so it is safe to run on the locked test years before the lock is written."""
    out = {}
    for f in sorted([f for f in glob.glob("data/NHAMCS-ED/extracted/*.dta") if year_of(f) in set(years)], key=year_of):
        with pd.io.stata.StataReader(f) as r:
            have = set(r.variable_labels()); vl = r.value_labels(); fmt = dict(zip(r._varlist, r._lbllist))
        out[year_of(f)] = {"missing_required": [c for c in REQUIRED if c not in have],
                           "labels": {c: {int(k): str(v) for k, v in vl.get(fmt.get(c, ""), {}).items()} for c in LABELLED if c in have}}
    return out


def schema_differences(test, dev):
    """Required variables missing in test years, and value labels that differ from the most recent development year."""
    ref = dev[max(dev)]["labels"]; probs = []
    for y, d in test.items():
        if d["missing_required"]: probs.append(f"{y}: missing {d['missing_required']}")
        for c, lab in d["labels"].items():
            if c in ref and ref[c] and lab and lab != ref[c]: probs.append(f"{y}: value labels of {c} differ from {max(dev)}")
    return probs


# ------------------------------------------------------------------ clinical comparators (vectorised; higher = sicker)
def news2(e, cs=None, on_o2=None):
    """RCP 2017. Temperature scored when present (missing -> 0 points). Consciousness: cs > 0 -> 3 points (unknown -> alert).
    Supplemental O2: +2 when on_o2 == 1 (unknown -> air, SpO2 scale 1)."""
    rr = np.select([e.rr <= 8, e.rr <= 11, e.rr <= 20, e.rr <= 24], [3, 1, 0, 2], 3)
    sp = np.select([e.spo2 <= 91, e.spo2 <= 93, e.spo2 <= 95], [3, 2, 1], 0)
    sb = np.select([e.sbp <= 90, e.sbp <= 100, e.sbp <= 110, e.sbp <= 219], [3, 2, 1, 0], 3)
    hr = np.select([e.hr <= 40, e.hr <= 50, e.hr <= 90, e.hr <= 110, e.hr <= 130], [3, 1, 0, 1, 2], 3)
    t = e.temp_c if "temp_c" in e else pd.Series(np.nan, index=e.index)
    tp = np.where(t.isna(), 0, np.select([t <= 35.0, t <= 36.0, t <= 38.0, t <= 39.0], [3, 1, 0, 1], 2))
    c = 0 if cs is None else 3 * (np.asarray(cs) > 0)
    o = 0 if on_o2 is None else 2 * np.asarray(on_o2)
    return (rr + sp + sb + hr + tp + c + o).astype(float)


def mews(e, cs=None):
    """Subbe et al. 2001; temperature scored when present (missing -> 0); AVPU 0-3 added (unknown -> alert)."""
    sb = np.select([e.sbp <= 70, e.sbp <= 80, e.sbp <= 100, e.sbp < 200], [3, 2, 1, 0], 2)
    hr = np.select([e.hr <= 40, e.hr <= 50, e.hr <= 100, e.hr <= 110, e.hr < 130], [2, 1, 0, 1, 2], 3)
    rr = np.select([e.rr < 9, e.rr <= 14, e.rr <= 20, e.rr <= 29], [2, 0, 1, 2], 3)
    t = e.temp_c if "temp_c" in e else pd.Series(np.nan, index=e.index)
    tp = np.where(t.isna(), 0, np.select([t < 35, t < 38.5], [2, 0], 2))
    return (sb + hr + rr + tp + (0 if cs is None else np.asarray(cs))).astype(float)


def shock_index(e): return (e.hr / e.sbp).astype(float)
