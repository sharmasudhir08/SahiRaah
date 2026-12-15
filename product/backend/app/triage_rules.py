"""v4: crew (paramedic/EMT) assessment rules: AVPU, GCS and measured vitals -> severity floor.

These are deterministic SAFETY RULES layered on top of the triage model. The v3 model is trained on NHAMCS, which has no AVPU and GCS only in 2011,
so consciousness cannot be a model input (V3_PLAN section 4). Instead it can only RAISE severity, never lower it.

PROVISIONAL: thresholds below follow common field-triage conventions (AVPU P/U and GCS <= 8 = critical; GCS 9-12 or V = at least high; vitals red flags = at least high).
A clinician must confirm them before any real use (project rule: research prototype, not for clinical use)."""

SEV = ("low", "medium", "high", "critical")
AVPU = ("A", "V", "P", "U")
RANGES = {"hr": (20, 300), "sbp": (40, 300), "rr": (4, 100), "spo2": (50, 100), "temp": (30.0, 45.0), "age": (0, 120)}   # plausibility only
CONSCIOUSNESS_LABEL = {"A": "Alert", "V": "Responds to voice", "P": "Responds to pain only", "U": "Unresponsive"}


class AssessmentError(ValueError):
    pass


def _num(body, key, lo, hi):
    v = body.get(key)
    if v in (None, ""): return None
    try: x = float(v)
    except (TypeError, ValueError): raise AssessmentError(f"{key} must be a number")
    if not lo <= x <= hi: raise AssessmentError(f"{key} must be between {lo} and {hi}")
    return x


def worse(a, b):
    """The more severe of two severity labels (unknown labels count as the other one)."""
    ia = SEV.index(a) if a in SEV else -1; ib = SEV.index(b) if b in SEV else -1
    return SEV[max(ia, ib)] if max(ia, ib) >= 0 else None


def parse_gcs(body):
    """GCS from the total, or from the E (1-4) + V (1-5) + M (1-6) components (components win when all three are given)."""
    e, v, m = (_num(body, k, lo, hi) for k, lo, hi in (("gcs_e", 1, 4), ("gcs_v", 1, 5), ("gcs_m", 1, 6)))
    if None not in (e, v, m): return int(e + v + m), {"e": int(e), "v": int(v), "m": int(m)}
    g = _num(body, "gcs", 3, 15)
    return (int(g) if g is not None else None), None


def parse_avpu(body):
    a = str(body.get("avpu") or "").strip().upper()[:1]
    if not a: return None
    if a not in AVPU: raise AssessmentError("avpu must be A, V, P or U")
    return a


def consciousness_floor(avpu, gcs):
    """Minimum severity implied by consciousness; the stricter of AVPU and GCS wins."""
    f = None
    if avpu in ("P", "U"): f = worse(f, "critical")
    elif avpu == "V": f = worse(f, "high")
    if gcs is not None:
        if gcs <= 8: f = worse(f, "critical")
        elif gcs <= 12: f = worse(f, "high")
    return f


# Child limits (D-130): 1st and 99th centiles of heart rate and respiratory rate of children attending a tertiary paediatric emergency department (triage category 5, no fever),
# O'Leary F, Hayen A, Lockie F, Peat J. Arch Dis Child 2015;100(8):733-737, doi 10.1136/archdischild-2014-307401, Table 1 (111,696 observations, ages 0 to under 16).
# Rows: (age from in years, RR 1st, RR 99th, HR 1st, HR 99th). The paper prints the 9-12 month band as "10-<12 months"; it is used from 9 months. These are limits of low-urgency
# afebrile ED children, so a flag means "check" and the crew can lower the result. Fleming 2011 (healthy resting children) gives narrower limits and is only a comparison.
CHILD_BANDS = [(0.0, 20, 60, 109, 181), (0.25, 20, 55, 100, 174), (0.5, 20, 51, 100, 172), (0.75, 20, 46, 98, 174), (1.0, 20, 42, 94, 176), (1.5, 19, 40, 90, 172),
               (2.0, 18, 38, 85, 162), (3.0, 18, 34, 80, 152), (4.0, 18, 32, 74, 146), (6.0, 17, 31, 69, 141), (8.0, 16, 29, 64, 135), (12.0, 14, 28, 59, 127), (15.0, 13, 28, 56, 122)]
CHILD_MAX_AGE = 16   # from 16 years the adult limits below apply


def child_band(age):
    row = CHILD_BANDS[0]
    for r in CHILD_BANDS:
        if age >= r[0]: row = r
    return row


def vital_flags(v, age=None):
    """Red-flag vitals (each is at least HIGH). Returns [(label, floor)]. Under 16 years heart rate and respiratory rate use the child limits; SpO2, systolic BP and shock index stay adult limits."""
    out = []
    child = age is not None and age < CHILD_MAX_AGE
    if v.get("spo2") is not None and v["spo2"] < 90: out.append(("SpO2 < 90%", "high"))
    if v.get("sbp") is not None and v["sbp"] < 90: out.append(("systolic BP < 90", "high"))
    if child:
        _, rlo, rhi, hlo, hhi = child_band(age)
        if v.get("rr") is not None and (v["rr"] < rlo or v["rr"] > rhi): out.append((f"respiratory rate outside the child range {rlo}-{rhi}", "high"))
        if v.get("hr") is not None and (v["hr"] < hlo or v["hr"] > hhi): out.append((f"heart rate outside the child range {hlo}-{hhi}", "high"))
    else:
        if v.get("rr") is not None and (v["rr"] < 8 or v["rr"] > 30): out.append(("respiratory rate < 8 or > 30", "high"))
        if v.get("hr") is not None and (v["hr"] < 40 or v["hr"] > 140): out.append(("heart rate < 40 or > 140", "high"))
    if v.get("hr") is not None and v.get("sbp") is not None and v["hr"] / v["sbp"] >= 1.0: out.append(("shock index >= 1.0", "high"))
    return out


def assess(body, current_sev=None, emergency=False):
    """Validate a crew assessment and return the final severity.
    Severity = worse of (crew's own severity, or the incident's current severity when the crew gives none) and all safety floors.
    The crew may lower the starting severity only by stating one explicitly; the floors still apply."""
    avpu, (gcs, parts) = parse_avpu(body), parse_gcs(body)
    if avpu is None and gcs is None: raise AssessmentError("enter AVPU or GCS (consciousness is required)")
    vit = {k: _num(body, k, *RANGES[k]) for k in ("hr", "sbp", "rr", "spo2", "temp")}
    age = _num(body, "age", *RANGES["age"])
    crew_sev = str(body.get("sev") or "").lower() or None
    if crew_sev is not None and crew_sev not in SEV: raise AssessmentError("sev must be low, medium, high or critical")
    flags, floors = [], []
    cf = consciousness_floor(avpu, gcs)
    if cf: floors.append(cf); flags.append(f"consciousness ({'AVPU ' + avpu if avpu else ''}{' ' if avpu and gcs is not None else ''}{'GCS ' + str(gcs) if gcs is not None else ''}) -> at least {cf}")
    for label, f in vital_flags(vit, age): floors.append(f); flags.append(label + f" -> at least {f}")
    if age is not None and age < 16 and any(v is not None for v in vit.values()):   # D-125/D-129: say which limits were used for a child
        flags.append("under 16: child limits (O'Leary 2015, emergency department) used for heart and respiratory rate; blood pressure and shock-index limits are adult limits, judge them by age")
    inconsistent = bool(avpu and gcs is not None and ((avpu == "A" and gcs <= 12) or (avpu == "U" and gcs >= 13) or (avpu == "P" and gcs >= 13)))
    if inconsistent: flags.append("AVPU and GCS disagree - the stricter one is used; re-check the patient")
    sev = crew_sev or current_sev or "high"
    for f in floors: sev = worse(sev, f)
    lowered = bool(current_sev in SEV and SEV.index(sev) < SEV.index(current_sev))   # judged on the final severity, after the safety floors
    if lowered:   # C9 (D-125, provisional until a clinician confirms): one step at a time, a written reason, and never below HIGH for an SOS / emergency case
        if len(str(body.get("notes") or "").strip()) < 3: raise AssessmentError("to lower the severity, write the reason in notes")
        if SEV.index(sev) < SEV.index(current_sev) - 1: raise AssessmentError("severity can be lowered by one step at a time")
        if emergency and SEV.index(sev) < SEV.index("high"): raise AssessmentError("an SOS / emergency case cannot be lowered below high by the crew")
    return {"avpu": avpu, "avpu_label": CONSCIOUSNESS_LABEL.get(avpu), "gcs": gcs, "gcs_parts": parts, "vitals": {k: v for k, v in vit.items() if v is not None},
            "age": age, "sex": str(body.get("sex") or "")[:10], "notes": str(body.get("notes") or "")[:300], "flags": flags, "inconsistent": inconsistent,
            "crew_sev": crew_sev, "lowered": lowered, "floor": max(floors, key=SEV.index) if floors else None, "sev": sev}


def needs_after_assessment(cond, sev, cond_table, base_needs):
    """(specialty, needs_icu, needs_als). A named condition uses the project condition table; otherwise it is general care sized by severity
    (not the D-13 generic critical profile, which is only for an assessment-free SOS)."""
    if str(cond or "").lower() in cond_table: return base_needs(cond, sev)
    return "general", sev == "critical", sev in ("high", "critical")
