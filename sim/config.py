"""Paper 2 (Delhi NCR dispatch simulation): paths, study area and parameters. Every number cites its source or is
marked ASSUMPTION (with the sensitivity range tested). Plan: paper/paper2-plan.md; decisions D-49 onwards."""
import os, math

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
SMOKE = os.environ.get("SIM_SMOKE_DIR")                       # smoke test: small central-Delhi box, 1 day, 1 replication
OUT = SMOKE or os.environ.get("SIM_BUILD_DIR") or os.path.join(ROOT, "sim", "build")   # inputs built by build_inputs.py (D-114: override for corrected inputs)
RES = os.path.join(SMOKE, "results") if SMOKE else os.path.join(ROOT, "results", "paper2_sim")

PBF = [os.path.join(DATA, "OSM", "northern-zone-261126.osm.pbf"), os.path.join(DATA, "OSM", "central-zone-261126.osm.pbf")]   # D-37
WORLDPOP = os.path.join(DATA, "WorldPop", "ind_pop_2025_CN_100m_R2025A_v1.tif")                                                  # D-42
BEDS = os.path.join(DATA, "delhi_hospital_beds", "processed", "delhi_hospital_capacity_2023-12-18.csv")                           # D-45
S6 = os.path.join(DATA, "hospitals.csv")                                                                                          # author table (specialties)
OSM_HOSP = os.path.join(DATA, "OSM_health_facilities", "extracted", "health_facilities.geojson")                                  # D-40 (names for geocoding)
CATS_HTML = os.path.join(DATA, "india_public", "location-points-ambulance.html")                                                   # S2
TITCO = os.path.join(DATA, "TITCO-I", "extracted", "titco-titco-I-7075426", "titco-I-full-dataset-v1.csv")

# Study area: NCR box (lon_min, lat_min, lon_max, lat_max); calls originate inside Delhi NCT only (CATS jurisdiction)
BBOX = (76.80, 28.25, 77.65, 28.95)
if SMOKE: BBOX = (77.15, 28.58, 77.27, 28.68)                 # ~12 x 11 km, central Delhi (pipeline check only)
CELL_KM = 1.0                                                 # demand grid (WorldPop 100 m aggregated)

# Road speeds (km/h) by OSM highway class: free-flow values in the spirit of the OSRM car profile. ASSUMPTION, scaled by CONGESTION.
SPEED = {"motorway": 90, "trunk": 80, "primary": 60, "secondary": 50, "tertiary": 40, "unclassified": 30, "residential": 25,
         "living_street": 10, "service": 15, "motorway_link": 45, "trunk_link": 40, "primary_link": 35, "secondary_link": 30, "tertiary_link": 25,
         "road": 25}

# ---------------- demand (D-49)
CATS_CALLS_2019 = 277_612          # CATS official, calls attended in 2019 (cats.delhi.gov.in/cats/achievements)
TRANSPORT_RATIO = 397_067 / 559_731  # CATS FY 2021-22: patients transported / calls (same page) = 0.709
ANNUAL_TRANSPORTS = CATS_CALLS_2019 * TRANSPORT_RATIO           # (superseded by D-78; kept for the record)
ANNUAL_CALLS = 559_731             # D-78 / M18: CATS FY 2021-22 calls attended = demand x1.0 (cats.delhi.gov.in/cats/achievements)
NON_TRANSPORT_SHARE = 1 - TRANSPORT_RATIO   # 0.291: missions ending without transport still occupy the crew (on scene, then back to base)
FLEET_BASE, ALS_BASE = 318, 74     # D-78 / M18: CATS fleet statement (1 Jul 2026) = base; all 380 listed vehicles = sensitivity
TRAUMA_SHARE = 0.3056              # CATS evaluation 2001 (Delhi): road-accident share of beneficiaries; ASSUMPTION for today, sensitivity 0.20-0.45

# ---------------- timings (minutes). ASSUMPTION unless cited; lognormal (median, 90th percentile)
CHUTE = (2.0, 5.0)                 # call to departure; sensitivity x0.5 / x2
ON_SCENE = (15.0, 30.0)            # sensitivity x0.67 / x1.5
HANDOVER = (15.0, 30.0)            # hospital handover; sensitivity x0.67 / x1.5
STABILISE_BEFORE_TRANSFER = (30.0, 60.0)   # at a non-capable first hospital before onward transfer
# D-68: Indian timings (Jana et al. 2023, Sci Rep 13:21239; Maharashtra 108, 16,197 emergencies, MEANS): preparation 3.53, on scene 12.12,
# handover 10.85 min. Each lognormal keeps the p90/median ratio of the earlier assumption and is re-centred so its MEAN equals the published mean.
def _from_mean(mean, ratio):
    s = math.log(ratio) / 1.2816; med = mean / math.exp(s * s / 2); return (round(med, 3), round(med * ratio, 3))
TIMINGS = {"jana2023": {"chute": _from_mean(3.53, CHUTE[1] / CHUTE[0]), "scene": _from_mean(12.12, ON_SCENE[1] / ON_SCENE[0]),
                        "handover": _from_mean(10.85, HANDOVER[1] / HANDOVER[0])},
           "assumed": {"chute": CHUTE, "scene": ON_SCENE, "handover": HANDOVER}}          # base = jana2023; "assumed" = sensitivity
REFUSE_DELAY = 10.0                # minutes lost at a refusing hospital before moving on (ASSUMPTION; B8, D-73)
CONGESTION = 1.5                   # travel time = free-flow x CONGESTION; sensitivity 1.0 / 2.0. Validation: B1 mean response vs CATS 15-16 min
ICU_LOS_DAYS = (3.0, 10.0)         # ICU length of stay; ASSUMPTION pending Indian literature (knowledge-base section 6)
ICU_BASE_OCCUPANCY = 0.80          # background ICU occupancy; sensitivity 0.6 / 0.95
STATUS_UPDATE_MIN = 30             # hospital status refresh seen by the dispatcher (B3); sensitivity 0 / 30 / 120
LAMBDA_CAP = 120.0                 # minutes-equivalent penalty for a non-capable destination (B3)
LAMBDA_LOAD = 10.0                 # minutes-equivalent penalty x ICU occupancy share (B3); sensitivity 0 / 10 / 30

# ---------------- experiments
REPS, DAYS, WARMUP_DAYS = 30, 30, 14          # D-78 / M17: warm-up >= 3 x mean ICU stay (Welch check output: icu_occupancy_rep0.csv)
DEMAND = [0.5, 1.0, 1.5]                       # D-78 / M18: x1.0 = FY 2021-22 CATS calls (same year as the 15-16 min validation target)
if SMOKE: REPS, DAYS, WARMUP_DAYS, DEMAND = 1, 1, 0, [1.0]
SEED = 20261127
# D-90: staging overrides for pilot runs (sim/run_delhi.py sets these before import; ignored in smoke mode, and unset = the values above).
if not SMOKE:
    REPS = int(os.environ.get("SIM_REPS", REPS)); DAYS = int(os.environ.get("SIM_DAYS", DAYS)); WARMUP_DAYS = int(os.environ.get("SIM_WARMUP_DAYS", WARMUP_DAYS))
    RES = os.environ.get("SIM_RES_DIR", RES)
