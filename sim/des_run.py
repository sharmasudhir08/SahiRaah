"""
Paper 2 discrete-event simulation (SimPy) of Delhi emergency dispatch: policies B1 / B2 / B3 face IDENTICAL call streams
(common random numbers). Decisions D-49 to D-55, D-65, D-68, D-73, D-75, D-78. Reporting: STRESS-DES.

Two-stage dispatch (D-78 / M1, N1): at the CALL the dispatcher knows only age, sex and complaint (Tier-1 model) and chooses the
ambulance and a provisional hospital; ON SCENE the crew's vital signs (Tier-2 models) let B2/B3 re-choose the hospital.
Demand x1.0 = CATS FY 2021-22 calls incl. non-transport missions (M18); fleet = 318-vehicle statement with 74 ALS drawn per
replication (M18); trauma pool = TITCO direct admissions, death = critical (M3, M19); medical pool scored out-of-fold (M2).

Experiments:
  main        3 policies x demand x0.5/1.0/1.5 x REPS
  factors     triage regime oracle/call-category (O2.9) | information live/120/static (B2) | call-only vs two-stage (N1) |
              IFT share 0.25 (M18) | fleet 380 listed (M18)                                         (demand x1.0, REPS)
  refusal     private-hospital refusal 10/30% x pre-alert yes/no (B8)
  ALS sweep   share of calls sent ALS 10/20/30/40% by call-time risk (N4)
  Pareto      B3 weights (B4), B3 only;   PSA: Latin-hypercube probabilistic sensitivity analysis, B1 and B3 (N5)
  sensitivity congestion, capability, occupancy, weights, trauma share/pool, ICU-need definition, timings, timing source

RUN (PI, after build_inputs.py):  .\\.venv\\Scripts\\python.exe sim\\des_run.py
SMOKE:  $env:SIM_SMOKE_DIR="<folder used for build_inputs smoke>"; .\\.venv\\Scripts\\python.exe sim\\des_run.py
"""
import os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"): os.environ.setdefault(_v, "1")   # D-98: one thread per worker; many workers x many BLAS threads oversubscribed the CPU
import sys, json, time, itertools, numpy as np, pandas as pd, simpy
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C, dispatch as dp

POLICIES = ("B1", "B2", "B3")
BASE = {"demand": 1.0, "congestion": C.CONGESTION, "fleet": "statement318", "cap": "base", "occupancy": C.ICU_BASE_OCCUPANCY,
        "update_min": C.STATUS_UPDATE_MIN, "lam_cap": C.LAMBDA_CAP, "lam_load": C.LAMBDA_LOAD, "lam_ret": 0.1, "lam_als": 10.0,
        "trauma_share": C.TRAUMA_SHARE, "time_mult": 1.0, "timing": "jana2023", "triage": "model", "info": "two_stage",
        "refusal": 0.0, "prealert": True, "ift_share": 0.0, "als_share": 0.0, "trauma_pool": "direct", "icu_def": "base"}
FACTORS = {"triage": ["oracle", "call"], "update_min": [0, 120, -1], "info": ["call_only"], "ift_share": [0.25], "fleet": ["listed380"]}
REFUSAL = [(r, pa) for r in (0.1, 0.3) for pa in (True, False)]
ALS_SWEEP = [0.10, 0.20, 0.30, 0.40]
PARETO = {"lam_cap": [60.0, 120.0, 240.0], "lam_load": [0.0, 10.0, 30.0], "lam_ret": [0.0, 0.1, 0.25]}
SENS = {"congestion": [1.0, 2.0], "cap": ["pess", "opt"], "occupancy": [0.6, 0.95], "lam_load": [0.0, 30.0], "lam_ret": [0.0, 0.25],
        "trauma_share": [0.20, 0.45], "time_mult": [0.67, 1.5], "timing": ["assumed"], "trauma_pool": ["all"], "icu_def": ["composite"],
        "fleet": ["statement318_listedALS"]}
PSA = {"congestion": (1.0, 2.0), "occupancy": (0.6, 0.95), "refusal": (0.0, 0.3), "trauma_share": (0.2, 0.45), "ift_share": (0.0, 0.4),
       "time_mult": (0.67, 1.5), "update_min": (1, 120)}
SENS_REPS, PARETO_REPS, PSA_N, PSA_REPS = 10, 5, 60, 3
# MIDs and non-inferiority margins, pre-specified (D-78 / M21)
MID = {"tdc_crit_median": 5.0, "first_capable_crit": 0.02}; NI = {"tdc_crit_median": 5.0, "ed_load_gini": 0.02}
# Call-category regime (no ML): ALS and ICU need from the complaint category alone, trauma included. Author-defined rule:
# no published Indian call-taker protocol was available (D-78 / M23).
CALL_HIGH = {"trauma", "burns", "chest_cardiac", "neuro_deficit", "altered_consciousness", "seizure", "respiratory", "gi_bleeding", "other_bleeding", "poisoning"}


def lognorm(rng, med, p90, n, mult=1.0):
    s = np.log(p90 / med) / 1.2816; return rng.lognormal(np.log(med * mult), s, n)


def hav(lon1, lat1, lon2, lat2):
    r = np.radians; a = np.sin(r(lat2 - lat1) / 2) ** 2 + np.cos(r(lat1)) * np.cos(r(lat2)) * np.sin(r(lon2 - lon1) / 2) ** 2; return 2 * 6371 * np.arcsin(np.sqrt(a))


def load_inputs():
    D = {"cells": pd.read_csv(f"{C.OUT}/cells.csv"), "hosp": pd.read_csv(f"{C.OUT}/hospitals.csv"), "amb": pd.read_csv(f"{C.OUT}/ambulances.csv"),
         "pool": pd.read_csv(f"{C.OUT}/patient_pool.csv.gz"), "M": dict(np.load(f"{C.OUT}/travel_minutes.npz")), "meta": json.load(open(f"{C.OUT}/build_meta.json"))}
    c, h, a = D["cells"], D["hosp"], D["amb"]
    D["km_amb_cell"] = hav(a.lon.values[:, None], a.lat.values[:, None], c.lon.values[None, :], c.lat.values[None, :])
    D["km_hosp_cell"] = hav(h.lon.values[:, None], h.lat.values[:, None], c.lon.values[None, :], c.lat.values[None, :])
    D["hosp_cell"] = D["km_hosp_cell"].argmin(axis=1)
    D["tertile"] = pd.qcut(c["pop"].rank(method="first"), 3, labels=False).values.astype(int)
    D["district"] = c["district"].fillna("").astype(str).values if "district" in c else np.array([""] * len(c))   # M22
    D["private"] = (h["type"].fillna("").astype(str).str.lower() == "private").values
    P = D["pool"]   # backward compatibility with older pools (smoke builds made before D-78)
    for k, v in {"p_call": P.get("p_crit"), "pred_als_call": P.get("pred_als"), "pred_icu_call": P.get("pred_icu"), "need_spec_scene": P.get("need_spec"),
                 "direct": 1, "true_icu_composite": P.get("true_icu")}.items():
        if k not in P: P[k] = v
    return D


def fleet(D, sc, rep):
    """D-78 / M18: per-replication fleet. statement318 = 318 of the 380 listed vehicles with 74 ALS (listed ALS first);
    listed380 = all 380 with 74 ALS; statement318_listedALS = 318 vehicles, ALS only as listed."""
    A = D["amb"]; rng = np.random.default_rng([C.SEED, rep, 7]); n = len(A)
    listed_als = (A["type_listed"] == "ALS").values if "type_listed" in A else np.zeros(n, bool)
    idx = np.arange(n) if sc["fleet"] == "listed380" or n <= C.FLEET_BASE else np.sort(rng.choice(n, C.FLEET_BASE, replace=False))
    is_als = listed_als[idx].copy()
    if sc["fleet"] != "statement318_listedALS":
        need = max(0, min(len(idx), C.ALS_BASE) - int(is_als.sum()))
        if need: is_als[rng.choice(np.flatnonzero(~is_als), min(need, int((~is_als).sum())), replace=False)] = True
    return idx, is_als


def topk(score, k, rg):
    """D-114: flag exactly k calls with the highest score; ties are broken at random."""
    out = np.zeros(len(score), int); out[np.lexsort((rg.random(len(score)), -np.asarray(score)))[:k]] = 1; return out


def calls(D, sc, rep):
    """Common random numbers: the call stream depends on (demand, trauma share/pool, IFT share, timing source, replication) only."""
    rng = np.random.default_rng([C.SEED, rep, int(sc["demand"] * 100), int(sc["trauma_share"] * 100), int(sc["ift_share"] * 100),
                                 0 if sc["timing"] == "jana2023" else 1, 0 if sc["trauma_pool"] == "direct" else 1])
    pop = D["cells"]["pop"].values; scale = 1.0 if not C.SMOKE else pop.sum() / 2.0e7
    T = (C.WARMUP_DAYS + C.DAYS) * 1440.0; n = rng.poisson(C.ANNUAL_CALLS * sc["demand"] * scale / 365.0 / 1440.0 * T)
    pool = D["pool"]; trm = (pool.kind == "trauma").values & ((pool.direct == 1).values if sc["trauma_pool"] == "direct" else True)
    tr, md = np.flatnonzero(trm), np.flatnonzero((pool.kind == "medical").values)
    trauma = rng.random(n) < sc["trauma_share"]; rec = np.where(trauma, rng.choice(tr, n), rng.choice(md, n))
    cell = rng.choice(len(pop), n, p=pop / pop.sum()); origin = np.full(n, -1)
    ift = rng.random(n) < sc["ift_share"]
    if ift.any():
        hw = (D["hosp"].icu_beds.values + 1).astype(float); o = rng.choice(len(hw), int(ift.sum()), p=hw / hw.sum()); origin[ift] = o; cell[ift] = D["hosp_cell"][o]
    nontr = (rng.random(n) < C.NON_TRANSPORT_SHARE) & ~ift
    tm, tim = sc["time_mult"], C.TIMINGS[sc["timing"]]; fidx, fals = fleet(D, sc, rep)
    return {"t": np.sort(rng.uniform(0, T, n)), "cell": cell, "rec": rec, "ift": ift, "origin": origin, "nontransport": nontr, "rep": rep,
            "fleet_idx": fidx, "fleet_als": fals,
            "chute": lognorm(rng, *tim["chute"], n, tm), "scene": lognorm(rng, *tim["scene"], n, tm), "handover": lognorm(rng, *tim["handover"], n, tm),
            "stab": lognorm(rng, *((sc["stab_med"], 2.0 * sc["stab_med"]) if sc.get("stab_med") else C.STABILISE_BEFORE_TRANSFER), n, tm), "los": lognorm(rng, C.ICU_LOS_DAYS[0] * 1440, C.ICU_LOS_DAYS[1] * 1440, n)}


def simulate(D, sc, policy, S, explain=False, track_icu=False):
    env = simpy.Environment(); H, P = D["hosp"], D["pool"]; g = sc["congestion"]; fi = S["fleet_idx"]
    Tac, Thc, Thh, Thb = D["M"]["amb_cell"][fi] * g, D["M"]["hosp_cell"] * g, D["M"]["hosp_hosp"] * g, D["M"]["hosp_amb"][:, fi] * g
    km_ac = D["km_amb_cell"][fi]; is_als = S["fleet_als"]; nA, nH = len(fi), len(H)
    beds = H.icu_beds.values.astype(int); free_icu = np.round(beds * (1 - sc["occupancy"])).astype(int); view = free_icu.copy()
    hd = {k: H[k].values for k in H.columns if k.startswith("cap_")}; hd["icu_beds"] = beds
    free = np.ones(nA, bool); busy = np.zeros(nA); waiting = []; out = []; xp = {}; occ_log = []
    lam = {"cap": sc["lam_cap"], "load": sc["lam_load"], "als": sc["lam_als"], "ret": sc["lam_ret"]}
    rec = P.iloc[S["rec"]].reset_index(drop=True)
    r_pcall = rec.p_call.values
    r_spec, r_kind, r_cond, r_crit = rec.need_spec.values, rec.kind.values, rec.condition.values, rec.true_crit.values
    r_icu = (rec.true_icu_composite if sc["icu_def"] == "composite" else rec.true_icu).values.astype(int)        # truth (M3)
    # what the dispatcher believes: call stage (c_) and scene stage (s_)  (O2.9, M1)
    if sc["triage"] == "oracle":
        c_als, c_icu, s_icu, s_spec = rec.true_crit.values.astype(int), r_icu.copy(), r_icu.copy(), r_spec
    elif sc["triage"] == "call":
        hi = np.isin(r_cond, list(CALL_HIGH)).astype(int); c_als, c_icu, s_icu, s_spec = hi, hi, hi, r_spec
    else:
        c_als, c_icu = rec.pred_als_call.values.astype(int), rec.pred_icu_call.values.astype(int)
        s_icu, s_spec = rec.pred_icu.values.astype(int), rec.need_spec_scene.values
    if sc["als_share"] > 0:   # N4: send ALS to the top x% of calls by call-time risk
        if sc.get("als_exact"):   # D-114: exactly x% of the calls, ties at random
            c_als = topk(r_pcall, int(round(sc["als_share"] * len(rec))), np.random.default_rng([C.SEED, S["rep"], 91]))
        else:
            thr = np.quantile(P.p_call.values, 1 - sc["als_share"]); c_als = (rec.p_call.values >= thr).astype(int)
    if sc.get("als_rule"):   # D-114: category rule, or the model flagging the same number of calls as that rule (ALS only)
        hi_ = np.isin(r_cond, list(CALL_HIGH)).astype(int)
        c_als = hi_ if sc["als_rule"] == "category" else topk(r_pcall, int(hi_.sum()), np.random.default_rng([C.SEED, S["rep"], 92]))
    if sc.get("icu_share"):   # D-114: ICU belief flagged at a stated share, separately from the ALS flag
        rg_ = np.random.default_rng([C.SEED, S["rep"], 93]); k_ = int(round(sc["icu_share"] * len(rec)))
        c_icu = topk(r_pcall, k_, rg_); s_icu = topk(rec.p_icu.values, k_, rg_)
    capm = {s: H[f"cap_{s}_{sc['cap']}"].values.astype(bool) for s in dp.SPECS}; capm["general"] = np.ones(nH, bool)
    priv, rr = D["private"], sc["refusal"]; prealert = sc["prealert"] and policy == "B3" and rr > 0
    ref_cache = {}

    def refuses(i):   # B8 / M27: seeded draw per (replication, call, hospital); identical across policies (CRN)
        if rr <= 0: return np.zeros(nH, bool)
        if i not in ref_cache: ref_cache[i] = priv & (np.random.default_rng([C.SEED, S["rep"], int(i), 13]).random(nH) < rr)
        return ref_cache[i]

    def capable_vec(i): return capm[r_spec[i]] & ((not r_icu[i]) | (free_icu > 0))
    def truly_capable(h, i): return bool(capable_vec(i)[h])
    def seen(): return free_icu if sc["update_min"] == 0 else view
    def occ(): v = seen(); return np.where(beds > 0, 1 - v / np.maximum(beds, 1), 1.0)
    def excl(i):
        e = refuses(i) if prealert else np.zeros(nH, bool)
        if S["origin"][i] >= 0: e = e.copy(); e[S["origin"][i]] = True   # M18: an IFT never returns to its origin hospital
        return e

    def status():
        while True:
            yield env.timeout(max(1, sc["update_min"])); view[:] = free_icu

    def icu_logger():   # M17: daily ICU occupancy for the Welch-type warm-up check
        while True:
            occ_log.append({"day": env.now / 1440.0, "icu_occupancy": float(1 - free_icu.sum() / max(1, beds.sum()))}); yield env.timeout(1440)

    def icu_stay(h, los):
        yield env.timeout(los); free_icu[h] += 1

    def mission(i, a, h):
        t0 = S["t"][i]; c = S["cell"][i]; start = env.now; ref = refuses(i); refused = False; no_capable = False; restage = False
        yield env.timeout(S["chute"][i] + Tac[a, c]); t_scene = env.now
        if S["nontransport"][i]:   # no transport: on scene, then back to base (uses capacity only)
            yield env.timeout(S["scene"][i] + Tac[a, c]); free[a] = True; busy[a] += env.now - start; dispatch_waiting(); return
        yield env.timeout(S["scene"][i])
        if sc["info"] == "two_stage" and policy in ("B2", "B2V", "B3"):   # N1: on-scene re-choice of the hospital with Tier-2 information
            e = excl(i)
            h2 = (dp.b2_hospital(Thc[:, c], hd, s_spec[i], bool(s_icu[i]), sc["cap"], exclude=e) if policy == "B2" else
                  dp.b2_hospital_view(Thc[:, c], hd, s_spec[i], bool(s_icu[i]), seen(), sc["cap"], exclude=e) if policy == "B2V" else
                  dp.b3_hospital(Thc[:, c], Thb[:, a], hd, s_spec[i], bool(s_icu[i]), seen(), occ(), lam, sc["cap"], exclude=e))
            restage = h2 != h; h = h2
        yield env.timeout(Thc[h, c]); first = h
        if ref[h]:
            ok = capable_vec(i) & ~ref; ok = ok if ok.any() else ~ref
            h2 = int(np.flatnonzero(ok)[np.argmin(Thh[h, ok])]); yield env.timeout(C.REFUSE_DELAY + Thh[h, h2]); h = h2; refused = True
        capable_first = truly_capable(h, i) and not refused; transfer = False
        if not truly_capable(h, i):
            ok = capable_vec(i) & ~ref; no_capable = not ok.any()
            if ok.any():
                h2 = int(np.flatnonzero(ok)[np.argmin(Thh[h, ok])]); yield env.timeout(S["stab"][i] + Thh[h, h2]); h = h2; transfer = True
        retransfer = 0
        if sc.get("recheck") and transfer:   # D-114: the bed may be gone on arrival after a secondary transfer; move on until capable or none left
            tried = {int(first)}
            while not truly_capable(h, i):
                tried.add(int(h)); ok = capable_vec(i) & ~ref; ok[list(tried)] = False
                if not ok.any(): no_capable = True; break
                h2 = int(np.flatnonzero(ok)[np.argmin(Thh[h, ok])]); yield env.timeout(C.REFUSE_DELAY + Thh[h, h2]); h = h2; retransfer += 1
        t_def = env.now
        if r_icu[i] and free_icu[h] > 0: free_icu[h] -= 1; env.process(icu_stay(h, S["los"][i]))
        yield env.timeout(S["handover"][i] + Thb[h, a]); free[a] = True; busy[a] += env.now - start
        out.append({"i": i, "t_call": t0, "amb": int(a), "t_start": start, "t_end": env.now, "cell": int(c), "ift": int(S["ift"][i]), "kind": r_kind[i],
                    "true_crit": int(r_crit[i]), "pred_als": int(c_als[i]), "als_sent": int(is_als[a]), "response": t_scene - t0, "tdc": t_def - t0,
                    "first_capable": int(capable_first), "transfer": int(transfer), "refused": int(refused), "no_capable_reached": int(no_capable),
                    "restaged": int(restage), "retransfer": retransfer, "hosp_first": first, **{f"x_{k}": v for k, v in xp.get(i, {}).items()}})
        dispatch_waiting()

    def choose(i):   # CALL stage: Tier-1 beliefs
        c, need_als, need_icu, spec = S["cell"][i], bool(c_als[i]), bool(c_icu[i]), r_spec[i]; e = excl(i)
        if policy == "B1":
            fr = np.flatnonzero(free); a = int(fr[np.argmin(km_ac[fr, c])]); kh = D["km_hosp_cell"][:, c] + 1e5 * (np.arange(nH) == S["origin"][i])
            if sc.get("b1_hosp") == "icu": kh = kh + 1e6 * (beds == 0)        # D-114 baseline variant: nearest hospital with ICU beds
            if sc.get("b1_hosp") == "public": kh = kh + 1e6 * priv            # D-114 baseline variant: nearest non-private hospital
            return a, int(np.argmin(kh))
        if policy == "B2":
            a, _ = dp.b2(free, is_als, need_als, Tac[:, c], Thc[:, c], hd, spec, need_icu, sc["cap"])
            return a, dp.b2_hospital(Thc[:, c], hd, spec, need_icu, sc["cap"], exclude=e)
        if policy == "B2V":   # D-103
            a, _ = dp.b2_view(free, is_als, need_als, Tac[:, c], Thc[:, c], hd, spec, need_icu, seen(), sc["cap"])
            return a, dp.b2_hospital_view(Thc[:, c], hd, spec, need_icu, seen(), sc["cap"], exclude=e)
        thc = Thc[:, c] + 1e5 * e
        if explain: xp[i] = dp.b3_explain(free, is_als, need_als, Tac[:, c], thc, Thb, hd, spec, need_icu, seen(), occ(), lam, sc["cap"]) or {}
        return dp.b3(free, is_als, need_als, Tac[:, c], thc, Thb, hd, spec, need_icu, seen(), occ(), lam, sc["cap"])

    def dispatch_waiting():
        while waiting and free.any():
            k = max(range(len(waiting)), key=lambda j: (r_pcall[waiting[j]], -j)) if sc.get("priority") else 0   # D-110: optional priority queue by call-time risk; default is first come, first served
            i = waiting.pop(k); a, h = choose(i); free[a] = False; env.process(mission(i, a, h))   # M16: busy at assignment

    def arrivals():
        for i, t in enumerate(S["t"]):
            yield env.timeout(t - env.now); waiting.append(i); dispatch_waiting()

    def background():   # D-103: optional background ICU turnover (sc["bg_turnover"]) so that occupancy stays near its setting
        mu = np.log(C.ICU_LOS_DAYS[0] * 1440); sg = (np.log(C.ICU_LOS_DAYS[1] * 1440) - mu) / 1.2816; mean_min = float(np.exp(mu + sg * sg / 2))
        rg = np.random.default_rng([C.SEED, S["rep"], 77]); bg = (beds - free_icu).astype(float); lam_in = beds * sc["occupancy"] / mean_min
        while True:
            r_out = bg / mean_min; r_in = np.where(free_icu > 0, lam_in, 0.0); tot = r_out.sum() + r_in.sum()
            if tot <= 0: return
            yield env.timeout(rg.exponential(1.0 / tot)); k = rg.choice(2 * nH, p=np.r_[r_out, r_in] / tot)
            if k < nH: bg[k] -= 1; free_icu[k] += 1
            else: bg[k - nH] += 1; free_icu[k - nH] -= 1

    env.process(arrivals())
    if sc.get("bg_turnover"): env.process(background())
    if sc["update_min"] > 0: env.process(status())
    if track_icu: env.process(icu_logger())
    env.run(until=S["t"][-1] + 24 * 60 if len(S["t"]) else 1)
    R = pd.DataFrame(out)
    if len(R): R = R[R.t_call >= C.WARMUP_DAYS * 1440]
    return R, busy, is_als, pd.DataFrame(occ_log)


def gini(x):
    x = np.sort(np.asarray(x, float)); x = x[~np.isnan(x)]; n = len(x)
    return float((2 * np.arange(1, n + 1) - n - 1).dot(x) / (n * x.sum())) if n and x.sum() > 0 else float("nan")


def summarise(R, busy, is_als, D, sc, policy, rep):
    q = lambda s, p: float(np.percentile(s, p)) if len(s) else float("nan")
    if not len(R): return {**sc, "policy": policy, "rep": rep, "n_calls": 0}
    E = R[R.ift == 0]; cr = E[E.true_crit == 1]; ok = cr[cr.no_capable_reached == 0]; T = (C.DAYS + C.WARMUP_DAYS + 1) * 1440.0
    arr = np.bincount(R.hosp_first, minlength=len(D["hosp"])) / (D["hosp"].icu_beds.values + 1)
    tert = D["tertile"][E.cell.values]; tcr = D["tertile"][cr.cell.values]; dist = D["district"][E.cell.values]
    eq = {f"response_median_t{k}": q(E.response[tert == k], 50) for k in range(3)}; eq.update({f"tdc_crit_median_t{k}": q(cr.tdc[tcr == k], 50) for k in range(3)})
    dmed = pd.Series(E.response.values).groupby(dist).median(); dmed = dmed[dmed.index != ""]
    return {**sc, "policy": policy, "rep": rep, "n_calls": len(E), "n_crit": len(cr), "n_ift": int(R.ift.sum()),
            "tdc_crit_median": q(ok.tdc, 50), "tdc_crit_p90": q(ok.tdc, 90), "tdc_crit_median_incl_failures": q(cr.tdc, 50),   # M15: primary excludes failures
            "no_capable_rate_crit": float(cr.no_capable_reached.mean()) if len(cr) else float("nan"), "no_capable_rate": float(E.no_capable_reached.mean()),
            "tdc_all_median": q(E.tdc, 50), "response_mean": float(E.response.mean()), "response_median": q(E.response, 50), "response_p90": q(E.response, 90),
            "first_capable_all": float(E.first_capable.mean()), "first_capable_crit": float(cr.first_capable.mean()) if len(cr) else float("nan"),
            "transfer_rate": float(E.transfer.mean()), "refused_rate": float(E.refused.mean()), "restaged_rate": float(E.restaged.mean()),
            "crit_within_60": float((ok.tdc <= 60).mean()) if len(ok) else float("nan"), "als_unmet": float(((E.pred_als == 1) & (E.als_sent == 0)).mean()),
            "util_als": float(busy[is_als].sum() / (is_als.sum() * T)) if is_als.any() else float("nan"), "util_bls": float(busy[~is_als].sum() / ((~is_als).sum() * T)),
            "ed_load_gini": gini(arr), **eq, "equity_gap_response": eq["response_median_t0"] - eq["response_median_t2"],
            "equity_gap_tdc_crit": eq["tdc_crit_median_t0"] - eq["tdc_crit_median_t2"],
            "district_response_gini": gini(dmed.values) if len(dmed) > 1 else float("nan"), "district_response_range": float(dmed.max() - dmed.min()) if len(dmed) > 1 else float("nan")}


def task(args):
    sc, rep = args; D = task.D; S = calls(D, sc, rep); rows = []; main0 = rep == 0 and sc.get("tag") == "main" and sc["demand"] == 1.0
    for policy in sc.get("policies", POLICIES):
        R, busy, is_als, occ = simulate(D, sc, policy, S, explain=main0, track_icu=main0 and policy == "B3"); rows.append(summarise(R, busy, is_als, D, sc, policy, rep))
        if main0: R.assign(policy=policy).to_csv(f"{C.RES}/calls_main_rep0_{policy}.csv.gz", index=False)
        if main0 and len(occ): occ.to_csv(f"{C.RES}/icu_occupancy_rep0.csv", index=False)
    return rows


def task2(j): return j, task(j)


def init(D):
    import no_throttle; no_throttle.disable(); task.D = D


def jobs_list():
    reps, srep, prep = C.REPS, min(SENS_REPS, C.REPS), min(PARETO_REPS, C.REPS)
    J = [(dict(BASE, demand=m, tag="main"), r) for m in C.DEMAND for r in range(reps)]
    fac = [(k, v) for k, vs in FACTORS.items() for v in vs]; sens = [(k, v) for k, vs in SENS.items() for v in vs]; par = list(itertools.product(*PARETO.values()))
    from scipy.stats import qmc
    lhs = qmc.scale(qmc.LatinHypercube(d=len(PSA), seed=C.SEED).random(PSA_N), [v[0] for v in PSA.values()], [v[1] for v in PSA.values()])
    psa = [{k: (int(round(x)) if k == "update_min" else float(x)) for k, x in zip(PSA, row)} for row in lhs]; psa_reps = min(PSA_REPS, C.REPS)
    if C.SMOKE: sens, par, psa = sens[-3:], par[:1], psa[:2]
    J += [(dict(BASE, **{k: v}, tag=f"factor:{k}={v}"), r) for k, v in fac for r in range(reps)]
    J += [(dict(BASE, refusal=x, prealert=pa, tag=f"refusal={x}:prealert={pa}"), r) for x, pa in REFUSAL for r in range(reps)]
    J += [(dict(BASE, als_share=s, tag=f"als_share={s}"), r) for s in ALS_SWEEP for r in range(srep)]
    J += [(dict(BASE, **{k: v}, tag=f"sens:{k}={v}"), r) for k, v in sens for r in range(srep)]
    J += [(dict(BASE, lam_cap=a, lam_load=b, lam_ret=c, policies=("B3",), tag=f"pareto:{a}/{b}/{c}"), r) for a, b, c in par for r in range(prep)]
    J += [(dict(BASE, **p, policies=("B1", "B3"), tag=f"psa:{k_}"), r) for k_, p in enumerate(psa) for r in range(psa_reps)]
    return J


def boot_ci(d, B=2000, seed=0):
    d = np.asarray(d, float); d = d[~np.isnan(d)]
    if len(d) < 2: return [float("nan")] * 2
    r = np.random.default_rng(seed); m = [r.choice(d, len(d)).mean() for _ in range(B)]; return [float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))]


def main():
    sys.path.insert(0, os.path.join(C.ROOT, "validation")); import runlog; os.makedirs(C.RES, exist_ok=True); runlog.start(os.path.join(C.RES, "run.log"))
    import no_throttle; no_throttle.disable()
    t0 = time.time(); D = load_inputs(); print(f"inputs: {D['meta']['n_cells']} cells, {D['meta']['n_hosp']} hospitals, {D['meta']['n_amb']} ambulances, backend {D['meta']['backend']}", flush=True)
    jobs = jobs_list(); print(f"{len(jobs)} jobs; warm-up {C.WARMUP_DAYS} d; demand x1.0 = {C.ANNUAL_CALLS:,} calls/yr", flush=True)
    # Checkpointing (2026-12-12): every finished job is saved to RES/job_cache/<id>.json; a restart skips the jobs already saved.
    import hashlib; cdir = os.path.join(C.RES, "job_cache"); os.makedirs(cdir, exist_ok=True)
    jid = lambda j: hashlib.md5(json.dumps([j[0], j[1]], sort_keys=True, default=str).encode()).hexdigest()[:16]
    rows = []; todo = []
    for j in jobs:
        f = os.path.join(cdir, jid(j) + ".json")
        if os.path.exists(f): rows += json.load(open(f))
        else: todo.append(j)
    print(f"{len(jobs) - len(todo)} jobs already saved; {len(todo)} to run", flush=True)
    tp = time.time(); keyed = {id(j): j for j in todo}
    if todo:
        with Pool(max(1, min(len(todo), (os.cpu_count() or 4) - 2)), initializer=init, initargs=(D,)) as pool:
            for k, (jb, res) in enumerate(pool.imap_unordered(task2, todo), 1):
                json.dump(res, open(os.path.join(cdir, jid(jb) + ".json"), "w"), default=str); rows += res
                el = time.time() - tp; print(f"[progress] {len(jobs) - len(todo) + k}/{len(jobs)} jobs done; elapsed {el/60:.0f} min; estimated remaining {el/k*(len(todo)-k)/60:.0f} min", flush=True)
    Rr = pd.DataFrame(rows).drop(columns=["policies"], errors="ignore"); Rr.to_csv(f"{C.RES}/runs.csv", index=False)
    from scipy.stats import wilcoxon
    import titco as tc
    OUTS = ["tdc_crit_median", "tdc_crit_p90", "first_capable_crit", "transfer_rate", "refused_rate", "no_capable_rate_crit", "crit_within_60",
            "response_mean", "ed_load_gini", "equity_gap_response", "district_response_gini"]

    def paired(a, b):
        d = (a - b).dropna(); p = float(wilcoxon(d).pvalue) if len(d) >= 5 and (d != 0).any() else float("nan"); return d, p
    st = []
    for tag, g in Rr[~Rr.tag.str.startswith(("pareto", "psa"))].groupby("tag"):
        for dm, gg in g.groupby("demand"):
            w = gg.pivot_table(index="rep", columns="policy", values=OUTS)
            for o in OUTS:
                for ref in ("B1", "B2"):
                    if (o, "B3") not in w or (o, ref) not in w: continue
                    d, p = paired(w[(o, "B3")], w[(o, ref)]); ci = boot_ci(d.values, seed=len(st)); half = (ci[1] - ci[0]) / 2 if not np.isnan(ci[0]) else float("nan")
                    st.append({"tag": tag, "demand": dm, "outcome": o, "comparison": f"B3 - {ref}", "median_B3": float(w[(o, "B3")].median()),
                               "median_ref": float(w[(o, ref)].median()), "mean_paired_diff": float(d.mean()) if len(d) else float("nan"), "ci95_bootstrap": ci,
                               "ci_half_width": half, "n_reps": len(d), "p_wilcoxon": p,
                               "exceeds_MID": (bool(abs(d.mean()) >= MID[o]) if o in MID and len(d) else None),
                               "non_inferior": (bool(ci[1] < NI[o]) if o in NI and ref == "B2" and not np.isnan(ci[1]) else None)})
    St = pd.DataFrame(st)
    for (tag, dm), g in St.groupby(["tag", "demand"]):
        m = g.p_wilcoxon.notna()
        if m.any(): St.loc[g.index[m], "p_holm"] = tc.holm(g.p_wilcoxon[m].values)
    St.to_csv(f"{C.RES}/statistics.csv", index=False)
    base = Rr[(Rr.tag == "main") & (Rr.demand == 1.0)]
    vt = []   # O2.9 value of triage accuracy; N1 value of on-scene information
    for pol in POLICIES:
        bm = base[base.policy == pol].set_index("rep")
        for reg, tag in (("oracle", "factor:triage=oracle"), ("call_category", "factor:triage=call"), ("call_only_info", "factor:info=call_only")):
            x = Rr[(Rr.tag == tag) & (Rr.policy == pol)].set_index("rep")
            for o in ("tdc_crit_median", "first_capable_crit", "crit_within_60"):
                if len(x) and len(bm):
                    d, p = paired(x[o], bm[o]); vt.append({"policy": pol, "regime": reg, "outcome": o, "median_regime": float(x[o].median()), "median_model_two_stage": float(bm[o].median()),
                                                           "mean_diff_regime_minus_model": float(d.mean()) if len(d) else float("nan"), "ci95": boot_ci(d.values), "p": p})
    VT = pd.DataFrame(vt); VT.to_csv(f"{C.RES}/value_of_triage_and_information.csv", index=False); share = float("nan")
    if len(VT):
        g = VT[(VT.policy == "B3") & (VT.outcome == "tdc_crit_median")].set_index("regime")
        if {"oracle", "call_category"} <= set(g.index):
            cc, orc, mod = g.loc["call_category", "median_regime"], g.loc["oracle", "median_regime"], g.loc["oracle", "median_model_two_stage"]
            share = float((cc - mod) / (cc - orc)) if cc != orc else float("nan")
    vp = []   # B8: value of the pre-alert (within B3 = primary contrast; M23)
    for x in sorted({r for r, _ in REFUSAL}):
        a = Rr[(Rr.tag == f"refusal={x}:prealert=True") & (Rr.policy == "B3")].set_index("rep"); b = Rr[(Rr.tag == f"refusal={x}:prealert=False") & (Rr.policy == "B3")].set_index("rep")
        for o in ("tdc_crit_median", "refused_rate", "first_capable_crit"):
            if len(a) and len(b):
                d, p = paired(a[o], b[o]); vp.append({"refusal": x, "outcome": o, "median_prealert": float(a[o].median()), "median_no_prealert": float(b[o].median()),
                                                      "mean_diff": float(d.mean()) if len(d) else float("nan"), "ci95": boot_ci(d.values), "p": p})
    pd.DataFrame(vp).to_csv(f"{C.RES}/value_of_prealert.csv", index=False)
    Rr[Rr.tag.str.startswith("als_share")].groupby(["als_share", "policy"])[["tdc_crit_median", "als_unmet", "util_als", "crit_within_60"]].median().reset_index().to_csv(f"{C.RES}/als_threshold_sweep.csv", index=False)   # N4
    Pa = Rr[Rr.tag.str.startswith("pareto")].groupby(["lam_cap", "lam_load", "lam_ret"])[["tdc_crit_median", "ed_load_gini", "response_mean"]].median().reset_index()
    if len(Pa):
        v = Pa[["tdc_crit_median", "ed_load_gini", "response_mean"]].values
        Pa["pareto_optimal"] = [not any((v[j] <= v[i]).all() and (v[j] < v[i]).any() for j in range(len(v)) if j != i) for i in range(len(v))]
    Pa.to_csv(f"{C.RES}/pareto_weights.csv", index=False)
    ps = Rr[Rr.tag.str.startswith("psa")]   # N5: PSA; standardised regression coefficients of the B3 - B1 difference in tdc_crit_median
    if len(ps):
        w = ps.pivot_table(index=["tag", "rep"], columns="policy", values="tdc_crit_median").dropna().reset_index()
        if {"B1", "B3"} <= set(w.columns):
            w["diff"] = w["B3"] - w["B1"]; prm = ps.drop_duplicates(["tag", "rep"]).set_index(["tag", "rep"])[list(PSA)]
            X = prm.loc[list(zip(w.tag, w.rep))].values.astype(float)
            if len(w) > len(PSA) + 2:
                Xs = (X - X.mean(0)) / X.std(0).clip(1e-9); ys = (w["diff"].values - w["diff"].mean()) / max(w["diff"].std(), 1e-9)
                src = np.linalg.lstsq(np.c_[np.ones(len(ys)), Xs], ys, rcond=None)[0][1:]
                pd.DataFrame({"parameter": list(PSA), "standardised_regression_coefficient": src}).to_csv(f"{C.RES}/psa_src.csv", index=False)
            w.to_csv(f"{C.RES}/psa_runs.csv", index=False)
    b1 = base[base.policy == "B1"].response_mean
    val = {"simulated_B1_mean_response_min_x1.0_FY2021-22": float(b1.mean()), "CATS_official_average_response_min": "15-16 (FY 2021-22, cats.delhi.gov.in)",
           "share_of_oracle_benefit_B3": share, "timings": C.TIMINGS, "warmup_days": C.WARMUP_DAYS, "demand_x1.0_calls_per_year": C.ANNUAL_CALLS,
           "fleet_base": f"{C.FLEET_BASE} vehicles, {C.ALS_BASE} ALS (per replication)", "MID": MID, "NI_margins": NI,
           "note": "congestion 1.5 fixed a priori (not tuned): the B1 response time is a validation, not a calibration target (D-78/M18)",
           "inputs": D["meta"], "runtime_min": round((time.time() - t0) / 60, 1), "smoke_test": bool(C.SMOKE), "n_jobs": len(jobs)}
    json.dump(val, open(f"{C.RES}/validation_and_meta.json", "w"), indent=1, default=str)
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    try:
        plt.figure(figsize=(6, 4))
        for p_ in POLICIES:
            c = pd.read_csv(f"{C.RES}/calls_main_rep0_{p_}.csv.gz"); c = c[(c.true_crit == 1) & (c.ift == 0) & (c.no_capable_reached == 0)].tdc
            plt.hist(c, bins=40, histtype="step", density=True, label=f"{p_} (median {c.median():.0f} min)")
        plt.axvline(60, ls="--", color="grey"); plt.xlabel("Time to definitive care, critically ill (min)"); plt.legend(); plt.tight_layout(); plt.savefig(f"{C.RES}/fig_tdc_critical.png", dpi=200); plt.close()
        o = pd.read_csv(f"{C.RES}/icu_occupancy_rep0.csv"); plt.figure(figsize=(6, 3)); plt.plot(o.day, o.icu_occupancy); plt.axvline(C.WARMUP_DAYS, ls="--", color="grey")
        plt.xlabel("day"); plt.ylabel("ICU occupancy"); plt.title("Warm-up check, main scenario rep 0, B3"); plt.tight_layout(); plt.savefig(f"{C.RES}/fig_warmup_icu.png", dpi=200); plt.close()
    except Exception as e: print("figure skipped:", e)
    if C.SMOKE: print(f"SMOKE OK: {len(jobs)} jobs, {len(Rr)} policy-runs; all outputs written to {C.RES} in {val['runtime_min']} min (metrics deliberately not printed)")
    else: print(St[(St.tag == "main")].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
