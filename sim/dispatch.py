"""Dispatch policies B1, B2, B3 (Paper 2, manuscript section 3.4). Pure functions, so the same code can serve the simulator
and the app server. Decisions D-54 (joint formulation) and D-52 (ALS fallback).

B1  current practice: nearest free ambulance by straight-line distance (type ignored) -> nearest hospital by straight line.
B2  sequential, capability-aware: nearest free admissible ambulance by road (ALS first if ALS needed and one is free) ->
    nearest hospital (by road) with the required specialty and, if ICU is predicted, any ICU beds (static capability).
B3  joint (Sanjeevani): choose (ambulance a, hospital h) together, minimising
        T(a->patient) + T(patient->h)                                  patient time to definitive care
      + LAMBDA_CAP  * [h not capable given the dispatcher's (possibly stale) ICU view]
      + LAMBDA_LOAD * ICU occupancy share of h
      + LAMBDA_ALS  * [ALS needed and a is BLS]
      + LAMBDA_RET  * T(h -> base of a)                                 coverage: time until a is back in its zone
    Without the return term the problem separates into two independent choices (ambulance, hospital). The return term
    couples them (D-54); LAMBDA_RET = 0 is tested as a sensitivity case.
"""
import numpy as np

SPECS = ("trauma", "cardiology", "neurology", "gynecology")


def capable(hosp, need_spec, need_icu, icu_free_view, scenario="base"):
    """Boolean per hospital: has the specialty (general needs: any hospital) and, if ICU is needed, a free ICU bed in the dispatcher's view."""
    ok = np.ones(len(hosp["icu_beds"]), bool) if need_spec == "general" else hosp[f"cap_{need_spec}_{scenario}"].astype(bool)
    if need_icu: ok = ok & (icu_free_view > 0)
    return ok


def b1(free, d_amb_km, d_hosp_km):
    a = np.flatnonzero(free)
    if len(a) == 0: return None, None
    return int(a[np.argmin(d_amb_km[a])]), int(np.argmin(d_hosp_km))


def _candidates(free, is_als, need_als):
    a = np.flatnonzero(free)
    if need_als and (free & is_als).any(): a = np.flatnonzero(free & is_als)   # ALS first; fallback to BLS if none free (D-52)
    return a


def b2(free, is_als, need_als, t_amb, t_hosp, hosp, need_spec, need_icu, scenario="base"):
    a = _candidates(free, is_als, need_als)
    if len(a) == 0: return None, None
    cap = capable(hosp, need_spec, need_icu, hosp["icu_beds"], scenario)          # static: ICU beds exist (not live status)
    h = np.flatnonzero(cap) if cap.any() else np.arange(len(t_hosp))
    return int(a[np.argmin(t_amb[a])]), int(h[np.argmin(t_hosp[h])])


def b3(free, is_als, need_als, t_amb, t_hosp, t_hosp_base, hosp, need_spec, need_icu, icu_free_view, icu_occ_view, lam, scenario="base"):
    """lam: dict with cap, load, als, ret. t_hosp_base[h, a] = return time from hospital h to the base of ambulance a."""
    a = np.flatnonzero(free)
    if len(a) == 0: return None, None
    cap = capable(hosp, need_spec, need_icu, icu_free_view, scenario)
    hc = t_hosp + lam["cap"] * (~cap) + lam["load"] * icu_occ_view                  # per hospital
    ac = t_amb[a] + lam["als"] * (need_als & ~is_als[a])                            # per candidate ambulance
    cost = ac[:, None] + hc[None, :] + lam["ret"] * t_hosp_base[:, a].T             # (candidates x hospitals): joint through the return term
    i, h = np.unravel_index(np.argmin(cost), cost.shape)
    return int(a[i]), int(h)


def b3_explain(free, is_als, need_als, t_amb, t_hosp, t_hosp_base, hosp, need_spec, need_icu, icu_free_view, icu_occ_view, lam, scenario="base"):
    """Explainable dispatch (D-65, Paper 2 O2.8). Same inputs as b3; it never changes the decision.
    Returns the chosen (ambulance, hospital), the minutes each cost term contributes for that pair, the margin to the
    best alternative pair, and counterfactuals: which pair B3 would pick if one penalty term were switched off."""
    a = np.flatnonzero(free)
    if len(a) == 0: return None
    cap = capable(hosp, need_spec, need_icu, icu_free_view, scenario)

    def solve(L):
        hc = t_hosp + L["cap"] * (~cap) + L["load"] * icu_occ_view
        ac = t_amb[a] + L["als"] * (need_als & ~is_als[a])
        c = ac[:, None] + hc[None, :] + L["ret"] * t_hosp_base[:, a].T
        k = np.unravel_index(np.argmin(c), c.shape); return c, int(a[k[0]]), int(k[1])

    cost, ach, hch = solve(lam)
    srt = np.sort(cost, axis=None)
    parts = {"t_to_patient": float(t_amb[ach]), "t_to_hospital": float(t_hosp[hch]),
             "pen_capability": float(lam["cap"] * (not cap[hch])), "pen_icu_load": float(lam["load"] * icu_occ_view[hch]),
             "pen_als_mismatch": float(lam["als"] * (need_als and not is_als[ach])), "pen_return_to_base": float(lam["ret"] * t_hosp_base[hch, ach])}
    out = {"ambulance": ach, "hospital": hch, "total_cost": float(srt[0]), "margin_to_next_best": float(srt[1] - srt[0]) if srt.size > 1 else float("inf"),
           "hospital_capable": bool(cap[hch]), **parts}
    for term in ("cap", "load", "als", "ret"):   # counterfactual: would the decision change without this term?
        _, a2, h2 = solve(dict(lam, **{term: 0.0})); out[f"cf_no_{term}_changes_ambulance"] = a2 != ach; out[f"cf_no_{term}_changes_hospital"] = h2 != hch
    return out


# ---------------- D-78 / M1, N1: two-stage dispatch. Stage 2 = on scene, the ambulance is fixed and only the hospital is re-chosen
def b2_hospital(t_hosp, hosp, need_spec, need_icu, scenario="base", exclude=None):
    """Sequential capability-aware destination: nearest (road time) hospital with the specialty and ICU beds (static capability)."""
    cap = capable(hosp, need_spec, need_icu, hosp["icu_beds"], scenario)
    if exclude is not None: cap = cap & ~exclude
    h = np.flatnonzero(cap) if cap.any() else np.arange(len(t_hosp)); return int(h[np.argmin(t_hosp[h])])


def b3_hospital(t_hosp, t_hosp_base_a, hosp, need_spec, need_icu, icu_free_view, icu_occ_view, lam, scenario="base", exclude=None):
    """B3 destination for a fixed ambulance: T(patient->h) + capability, ICU-load and return-to-base terms (same cost as b3)."""
    cap = capable(hosp, need_spec, need_icu, icu_free_view, scenario)
    cost = t_hosp + lam["cap"] * (~cap) + lam["load"] * icu_occ_view + lam["ret"] * t_hosp_base_a
    if exclude is not None: cost = cost + 1e5 * exclude
    return int(np.argmin(cost))


# ---------------- D-103: B2V = B2 given the same (refreshed) ICU bed view as B3 (reviewer request; B2 itself is unchanged)
def b2_view(free, is_als, need_als, t_amb, t_hosp, hosp, need_spec, need_icu, icu_free_view, scenario="base"):
    a = _candidates(free, is_als, need_als)
    if len(a) == 0: return None, None
    cap = capable(hosp, need_spec, need_icu, icu_free_view, scenario)
    h = np.flatnonzero(cap) if cap.any() else np.arange(len(t_hosp))
    return int(a[np.argmin(t_amb[a])]), int(h[np.argmin(t_hosp[h])])


def b2_hospital_view(t_hosp, hosp, need_spec, need_icu, icu_free_view, scenario="base", exclude=None):
    cap = capable(hosp, need_spec, need_icu, icu_free_view, scenario)
    if exclude is not None: cap = cap & ~exclude
    h = np.flatnonzero(cap) if cap.any() else np.arange(len(t_hosp)); return int(h[np.argmin(t_hosp[h])])
