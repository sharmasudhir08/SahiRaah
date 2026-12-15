"""
Paper 2 input builder (run once; outputs cached in sim/build/ or the smoke folder).
  1 roads + gazetteer + Delhi boundary from the OSM PBFs (D-37)     4 ambulances: CATS tables, offline geocoding, ALS scenarios
  2 demand cells: WorldPop 2025 aggregated to 1 km, inside Delhi     5 travel-time matrices (backend: osrm if running, else road graph)
  3 hospitals: Delhi bed portal + author table; capability scenarios 6 real-patient pools: TITCO trauma + NHAMCS ambulance arrivals,
                                                                       triaged by the frozen Paper-1 models
RUN (PI):   .\\.venv\\Scripts\\python.exe sim\\build_inputs.py --paper1-registry models\\registry\\v3_final_<stamp> [--backend osrm]
SMOKE:      $env:SIM_SMOKE_DIR="<folder>"; .\\.venv\\Scripts\\python.exe sim\\build_inputs.py --paper1-registry <smoke registry>
"""
import os, sys, re, json, time, math, argparse, difflib, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "validation"))
import config as C

DRIVE = set(C.SPEED)
GAZ_KEYS = {"amenity": {"hospital", "clinic", "police", "fire_station", "bus_station", "school", "college", "community_centre", "marketplace", "townhall"},
            "railway": {"station"}, "place": {"suburb", "neighbourhood", "quarter", "village", "locality", "town"}, "public_transport": {"station"}}


def inside(lon, lat, b=None, m=0.02):
    b = b or C.BBOX; return b[0] - m <= lon <= b[2] + m and b[1] - m <= lat <= b[3] + m


# ------------------------------------------------------------------ 1. roads, gazetteer, boundary
def read_osm():
    import osmium
    nodes, edges, gaz = {}, [], []
    for pbf in C.PBF:
        t = time.time(); fp = osmium.FileProcessor(pbf).with_locations().with_filter(osmium.filter.KeyFilter("highway", "name"))
        for o in fp:
            if o.is_node():
                if "name" in o.tags and any(o.tags.get(k) in v for k, v in GAZ_KEYS.items()) and o.location.valid() and inside(o.location.lon, o.location.lat):
                    gaz.append((o.tags["name"], o.location.lon, o.location.lat))
            elif o.is_way():
                hw = o.tags.get("highway")
                try: pts = [(n.ref, n.lon, n.lat) for n in o.nodes]
                except osmium.InvalidLocationError: continue
                if not pts or not any(inside(x, y) for _, x, y in pts): continue
                if "name" in o.tags and any(o.tags.get(k) in v for k, v in GAZ_KEYS.items()):
                    gaz.append((o.tags["name"], float(np.mean([p[1] for p in pts])), float(np.mean([p[2] for p in pts]))))
                if hw in DRIVE:
                    sp = C.SPEED[hw]
                    for (a, ax, ay), (b, bx, by) in zip(pts[:-1], pts[1:]):
                        nodes[a] = (ax, ay); nodes[b] = (bx, by); edges.append((a, b, hav(ax, ay, bx, by) / sp * 60.0))
        print(f"  {os.path.basename(pbf)}: {len(nodes):,} road nodes, {len(edges):,} segments, {len(gaz):,} named places ({time.time() - t:.0f} s)", flush=True)
    return nodes, edges, gaz


def delhi_boundary():
    """Delhi NCT polygon from OSM (admin_level 4). Falls back to the study box if not found."""
    import osmium, shapely.wkb
    from shapely.geometry import box
    wkb = osmium.geom.WKBFactory()
    try:
        fp = osmium.FileProcessor(C.PBF[0]).with_areas(osmium.filter.TagFilter(("boundary", "administrative")))
        for o in fp:
            if o.is_area() and o.tags.get("admin_level") == "4" and o.tags.get("name", "") in ("Delhi", "National Capital Territory of Delhi"):
                return shapely.wkb.loads(wkb.create_multipolygon(o), hex=True), "OSM admin_level=4"
    except Exception as e: print("  boundary extraction failed:", e)
    return box(*C.BBOX), "study box (fallback)"


def delhi_districts():
    """D-78 / M22: Delhi district polygons (OSM boundary=administrative, admin_level 5) inside the study box. Empty list if not found."""
    import osmium, shapely.wkb
    from shapely.geometry import box
    wkb = osmium.geom.WKBFactory(); out = []; bb = box(*C.BBOX)
    try:
        fp = osmium.FileProcessor(C.PBF[0]).with_areas(osmium.filter.TagFilter(("boundary", "administrative")))
        for o in fp:
            if o.is_area() and o.tags.get("admin_level") == "5":
                g = shapely.wkb.loads(wkb.create_multipolygon(o), hex=True)
                if g.intersects(bb): out.append((o.tags.get("name:en", o.tags.get("name", "?")), g))
    except Exception as e: print("  district extraction failed:", e)
    return out


def hav(x1, y1, x2, y2):
    r = math.radians; dlat, dlon = r(y2 - y1), r(x2 - x1)
    return 2 * 6371 * math.asin(math.sqrt(math.sin(dlat / 2) ** 2 + math.cos(r(y1)) * math.cos(r(y2)) * math.sin(dlon / 2) ** 2))


def build_graph(nodes, edges):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    ids = np.fromiter(nodes.keys(), dtype=np.int64); idx = {k: i for i, k in enumerate(ids)}; xy = np.array([nodes[k] for k in ids])
    u = np.array([idx[a] for a, _, _ in edges]); v = np.array([idx[b] for _, b, _ in edges]); w = np.array([t for _, _, t in edges]) + 1e-6
    G = coo_matrix((np.r_[w, w], (np.r_[u, v], np.r_[v, u])), shape=(len(ids), len(ids))).tocsr()   # undirected (D-50)
    n, lab = connected_components(G, directed=False); big = np.bincount(lab).argmax(); keep = lab == big
    return G[keep][:, keep], xy[keep]


# ------------------------------------------------------------------ 2. demand cells
def demand_cells(poly):
    import rasterio
    from rasterio.windows import from_bounds
    from shapely.geometry import Point
    with rasterio.open(C.WORLDPOP) as r:
        w = from_bounds(*C.BBOX, transform=r.transform); A = r.read(1, window=w, boundless=True, fill_value=0).astype(float); tr = r.window_transform(w)
    A[A < 0] = 0; f = max(1, int(round(C.CELL_KM * 1000 / 100)))   # 100 m pixels -> cells
    H, W = (A.shape[0] // f) * f, (A.shape[1] // f) * f; P = A[:H, :W].reshape(H // f, f, W // f, f).sum((1, 3))
    rows = []
    for i in range(P.shape[0]):
        for j in range(P.shape[1]):
            if P[i, j] <= 0: continue
            lon, lat = tr * ((j + 0.5) * f, (i + 0.5) * f)
            if poly.contains(Point(lon, lat)): rows.append((lon, lat, P[i, j]))
    return pd.DataFrame(rows, columns=["lon", "lat", "pop"])


# ------------------------------------------------------------------ 3. hospitals and capability scenarios (D-51)
SPEC = ["trauma", "cardiology", "neurology", "gynecology"]


def norm(s):
    s = str(s).lower().replace("&", " and ")
    for a, b in [(r"\bhosp\.?\b|\bhsopital\b|\bhospita\b", "hospital"), (r"\bps\b", "police station"), (r"\bdr\.?\b", ""), (r"\bgovt\.?\b", "government")]: s = re.sub(a, b, s)
    return re.sub(r"[^a-z0-9 ]", " ", s).split()


def sim(a, b): return difflib.SequenceMatcher(None, " ".join(sorted(set(norm(a)))), " ".join(sorted(set(norm(b))))).ratio()


def hospitals():
    B = pd.read_csv(C.BEDS); S = pd.read_csv(C.S6)
    H = pd.DataFrame({"name": B.hospital, "type": B["type"], "lon": B.longitude.astype(float), "lat": B.latitude.astype(float), "icu_beds": B.icu_total.astype(int),
                      "vent_beds": B.ventilator_beds.astype(int), "source": "Delhi bed portal 2023-12-18"})
    for s in SPEC: H[f"s6_{s}"] = np.nan
    for _, r in S.iterrows():   # attach author-table specialties to the closest-matching portal hospital within 2 km, else add it
        d = np.array([hav(r.longitude, r.latitude, x, y) for x, y in zip(H.lon, H.lat)]); sc = np.array([sim(r["name"], n) for n in H.name])
        cand = np.flatnonzero((d < 2.0) & (sc > 0.5))
        if len(cand): i = cand[np.argmax(sc[cand])]
        else:
            H = pd.concat([H, pd.DataFrame([{"name": r["name"], "type": "", "lon": r.longitude, "lat": r.latitude, "icu_beds": int(r.total_icu),
                                              "vent_beds": int(r.ventilators_total), "source": "author table S6"}])], ignore_index=True); i = len(H) - 1
        for s in SPEC: H.loc[i, f"s6_{s}"] = int(r[s])
    H = H[[inside(x, y, m=0.05) for x, y in zip(H.lon, H.lat)]].reset_index(drop=True)
    known = H.s6_trauma.notna(); big = H.icu_beds >= 20; anyicu = H.icu_beds > 0
    for s in SPEC:
        H[f"cap_{s}_base"] = np.where(known, H[f"s6_{s}"].fillna(0), big).astype(int)            # base: S6 where known; else tertiary if >= 20 ICU beds
        H[f"cap_{s}_pess"] = np.where(known, H[f"s6_{s}"].fillna(0), 0).astype(int)              # pessimistic: only S6-verified
        H[f"cap_{s}_opt"] = np.where(known, H[f"s6_{s}"].fillna(0), anyicu).astype(int)          # optimistic: any ICU hospital
    return H


# ------------------------------------------------------------------ 4. ambulances (CATS) and offline geocoding (D-52)
ABBR = {"lnjp": "lok nayak", "gtb": "guru teg bahadur", "rml": "ram manohar lohia", "ddu": "deen dayal upadhyay", "lbs": "lal bahadur shastri",
        "bsa": "baba saheb ambedkar", "sgm": "sanjay gandhi memorial", "aiims": "all india institute of medical sciences aiims", "dgd": "delhi government dispensary",
        "mch": "maternity child hospital", "ihbas": "institute of human behaviour and allied sciences", "cm": "chief minister"}


def ambulances(H, gaz, rng):
    T = pd.read_html(C.CATS_HTML); rows = []
    for k, t in enumerate(T):
        t.columns = [str(c).upper() for c in t.columns]
        loc = next(c for c in t.columns if "LOCATION" in c); dist = next(c for c in t.columns if c in ("DISTRICT", "ZONE"))
        for _, r in t.iterrows(): rows.append({"table": k + 1, "district": str(r[dist]).upper().replace("-", " ").strip(), "type": str(r["TYPE"]).upper().strip(), "place": str(r[loc])})
    A = pd.DataFrame(rows)
    hosp_names = [(n, x, y) for n, x, y in zip(H.name, H.lon, H.lat)]
    try:
        import json as _j
        for f in _j.load(open(C.OSM_HOSP, encoding="utf-8"))["features"]:
            p, g = f["properties"], f["geometry"]
            if p.get("name") and g and g["type"] == "Point" and inside(*g["coordinates"]): hosp_names.append((p["name"], *g["coordinates"]))
    except Exception as e: print("  OSM hospital names not used:", e)
    cands = hosp_names + list(gaz)
    cn = [" ".join(sorted(set(norm(n)))) for n, _, _ in cands]
    def geocode(text):
        q = " ".join(ABBR.get(w, w) for w in norm(re.sub(r"gate\s*no\.?\s*\d+", "", text, flags=re.I)))
        qq = " ".join(sorted(set(q.split()))); best = difflib.get_close_matches(qq, cn, n=1, cutoff=0.6)
        if best: i = cn.index(best[0]); return cands[i][1], cands[i][2], f"matched: {cands[i][0]}"
        return None, None, "unmatched"
    g = [geocode(t) for t in A.place]; A["lon"], A["lat"], A["geocode"] = [x[0] for x in g], [x[1] for x in g], [x[2] for x in g]
    for d, grp in A.groupby("district"):   # fallback: mean of geocoded vehicles in the same district, then study centre
        m = grp.lon.notna(); fx, fy = (grp.lon[m].mean(), grp.lat[m].mean()) if m.any() else ((C.BBOX[0] + C.BBOX[2]) / 2, (C.BBOX[1] + C.BBOX[3]) / 2)
        A.loc[grp.index[~m], ["lon", "lat"]] = fx, fy; A.loc[grp.index[~m], "geocode"] = "district fallback" if m.any() else "centre fallback"
    A["type_listed"] = A["type"].where(A["type"].isin(["ALS", "BLS"]), "BLS")           # PTA treated as BLS (D-52)
    up = A.index[(A.table == 1) & (A.type_listed != "ALS")]                               # fleet statement: 74 ALS (CATS, 1 Jul 2026)
    A["type_fleet74"] = A.type_listed; A.loc[rng.choice(up, min(74 - int((A.type_listed == "ALS").sum()), len(up)), replace=False), "type_fleet74"] = "ALS"
    if C.SMOKE: A = A[[inside(x, y, m=0.03) for x, y in zip(A.lon, A.lat)]].reset_index(drop=True)
    return A


# ------------------------------------------------------------------ 5. travel-time matrices (free-flow minutes)
def matrices_graph(G, xy, pts):
    from scipy.spatial import cKDTree
    from scipy.sparse.csgraph import dijkstra
    lat0 = np.radians(np.mean(xy[:, 1])); proj = lambda p: np.c_[p[:, 0] * 111.32 * np.cos(lat0), p[:, 1] * 110.57]
    tree = cKDTree(proj(xy)); out = {}
    snap = {k: tree.query(proj(v)) for k, v in pts.items()}            # (km to network, node index)
    access = {k: d / 20.0 * 60.0 for k, (d, _) in snap.items()}        # off-network access at 20 km/h
    srcs = np.unique(np.r_[snap["hosp"][1], snap["amb"][1]]); tgt = np.unique(np.r_[snap["cell"][1], snap["hosp"][1], snap["amb"][1]]); t = time.time()
    col = {n: i for i, n in enumerate(tgt)}; D = np.empty((len(srcs), len(tgt)), np.float32)
    for k in range(0, len(srcs), 16):   # batches: never hold a (sources x all-nodes) matrix in memory (full NCR graph has millions of nodes)
        D[k:k + 16] = dijkstra(G, directed=False, indices=srcs[k:k + 16])[:, tgt]
    print(f"  dijkstra from {len(srcs)} sources to {len(tgt)} targets: {time.time() - t:.0f} s", flush=True)
    row = {s: i for i, s in enumerate(srcs)}
    def M(a, b): return D[[row[s] for s in snap[a][1]]][:, [col[n] for n in snap[b][1]]] + access[a][:, None] + access[b][None, :]
    out["amb_cell"], out["hosp_cell"], out["hosp_hosp"], out["hosp_amb"] = M("amb", "cell"), M("hosp", "cell"), M("hosp", "hosp"), M("hosp", "amb")
    return out


def matrices_osrm(pts, url="http://localhost:5000"):
    import urllib.request
    def table(src, dst):
        out = np.zeros((len(src), len(dst)))
        for i in range(0, len(src), 100):
            for j in range(0, len(dst), 100):
                s, d = src[i:i + 100], dst[j:j + 100]; co = ";".join(f"{x:.6f},{y:.6f}" for x, y in np.r_[s, d])
                q = f"{url}/table/v1/driving/{co}?sources={';'.join(map(str, range(len(s))))}&destinations={';'.join(map(str, range(len(s), len(s) + len(d))))}"
                out[i:i + len(s), j:j + len(d)] = np.array(json.load(urllib.request.urlopen(q, timeout=120))["durations"], float) / 60.0
        return out
    return {"amb_cell": table(pts["amb"], pts["cell"]), "hosp_cell": table(pts["hosp"], pts["cell"]),
            "hosp_hosp": table(pts["hosp"], pts["hosp"]), "hosp_amb": table(pts["hosp"], pts["amb"])}


# ------------------------------------------------------------------ 6. real-patient pools (D-53)
def patient_pools(registry):
    import joblib, titco as tc, v3_common as vc
    M = {k: joblib.load(f"{registry}/{k}/final_model.joblib") for k in ("crit", "crit_call", "sev", "icu", "cath")}
    cfg = json.load(open(f"{registry}/config_v3.json")); T_ = cfg["thresholds"]; t95 = T_["crit_t95"]
    # Trauma pool: TITCO-I is never used for training, so model predictions are out-of-sample. D-78 / M3, M19:
    # pre-arrival intubation excluded; true_crit = in-hospital death (uniformly recorded); ICU need base = death proxy,
    # sensitivity = the TITCO composite (hospital-dependent recording, D-38); 'direct' flags non-transferred admissions.
    e, _ = tc.load(include_preintubated=False); e = e[e.ambulance].reset_index(drop=True); x = tc.to_v3(e); x["group"] = "trauma_injury"
    for g in vc.cg.GROUPS: x[f"cc_{g}"] = float(g == "trauma_injury")
    tr = pd.DataFrame({"kind": "trauma", "condition": np.where(e.moi == "burn", "burns", "trauma"), "need_spec": "trauma", "direct": e.direct.values.astype(int),
                       "true_crit": e.died.values, "true_icu": e.died.values, "true_icu_composite": e.composite.values,
                       "p_crit": M["crit"].proba(x), "p_call": M["crit_call"].proba(x), "p_icu": M["icu"].proba(x), "p_cath": np.zeros(len(e)),
                       "sev": M["sev"].proba_matrix(x).argmax(1), "source": "TITCO-I (out-of-sample)"})
    # Medical pool: NHAMCS 2011-2018 ambulance arrivals scored with DEVELOPMENT OUT-OF-FOLD predictions (never in-sample; D-78 / M2)
    D, _ = vc.load(vc.DEV_YEARS); oo = pd.read_csv(f"{registry}/{cfg['dev_oof_predictions']['file']}")
    if cfg.get("smoke_test"): D = D.sample(12000, random_state=20261127).reset_index(drop=True)   # smoke registries were fitted on this sample
    assert len(oo) == len(D) and np.array_equal(oo.crit.values, D.crit.values), "OOF rows do not match the development cohort"
    keep = (D.ambulance & ~D.trauma).values; D, oo = D[keep].reset_index(drop=True), oo[keep].reset_index(drop=True)
    spec = {"chest_cardiac": "cardiology", "neuro_deficit": "neurology", "obstetric_gyn": "gynecology"}
    md = pd.DataFrame({"kind": "medical", "condition": D.group.values, "need_spec": D.group.map(spec).fillna("general").values, "direct": 1,
                       "true_icu": D.icu.values, "true_icu_composite": D.icu.values, "true_crit": D.crit.values,
                       "p_crit": oo.oof_crit.values, "p_call": oo.oof_crit_call.values, "p_icu": oo.oof_icu.values, "p_cath": oo.oof_cath.values,
                       "sev": oo.oof_sev_class.values, "source": "NHAMCS 2011-2018 (development out-of-fold)"})
    P = pd.concat([tr, md], ignore_index=True)
    # Tier 1 (call) and Tier 2 (scene) dispatcher beliefs (D-78 / M1, M23)
    P["pred_als_call"] = (P.p_call >= T_["crit_call_t95"]).astype(int); P["pred_icu_call"] = P.pred_als_call
    P["pred_als"] = ((P.p_crit >= t95) | (P.sev >= 2)).astype(int); P["pred_icu"] = ((P.p_icu >= T_["icu_t90"]) | (P.p_crit >= t95)).astype(int)
    P["need_spec_scene"] = np.where((P.kind == "medical") & (P.p_cath >= T_["cath_t90"]), "cardiology", P.need_spec)
    return P, t95


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--paper1-registry", required=True); ap.add_argument("--backend", default="auto", choices=["auto", "osrm", "graph"])
    a = ap.parse_args(); t0 = time.time(); os.makedirs(C.OUT, exist_ok=True); rng = np.random.default_rng(C.SEED)
    sys.path.insert(0, os.path.join(C.ROOT, "validation")); import runlog; runlog.start(os.path.join(C.OUT, "build_inputs.log"))
    os.chdir(C.ROOT)
    print("[1] OSM roads, places, Delhi boundary", flush=True); nodes, edges, gaz = read_osm(); poly, poly_src = delhi_boundary(); print("  boundary:", poly_src, flush=True)
    print("[2] demand cells (WorldPop 2025)", flush=True); cells = demand_cells(poly); print(f"  {len(cells)} cells, population {cells['pop'].sum():,.0f}", flush=True)
    from shapely.geometry import Point
    dist = delhi_districts(); cells["district"] = [next((n for n, g in dist if g.contains(Point(x, y))), "") for x, y in zip(cells.lon, cells.lat)]   # D-78 / M22
    print(f"  districts: {len(dist)} polygons; cells assigned {int((cells.district != '').sum())}/{len(cells)}", flush=True)
    print("[3] hospitals", flush=True); H = hospitals(); print(f"  {len(H)} hospitals; with ICU: {(H.icu_beds > 0).sum()}", flush=True)
    print("[4] ambulances", flush=True); A = ambulances(H, gaz, rng); print(f"  {len(A)} vehicles; geocode: {A.geocode.str.split(':').str[0].value_counts().to_dict()}", flush=True)
    pts = {"cell": cells[["lon", "lat"]].values, "hosp": H[["lon", "lat"]].values, "amb": A[["lon", "lat"]].values}
    backend = a.backend
    if backend == "auto":
        try: import urllib.request; urllib.request.urlopen("http://localhost:5000/nearest/v1/driving/77.2,28.6", timeout=3); backend = "osrm"
        except Exception: backend = "graph"
    print(f"[5] travel-time matrices (backend: {backend})", flush=True)
    if backend == "osrm": Mx = matrices_osrm(pts)
    else: G, xy = build_graph(nodes, edges); print(f"  road graph: {G.shape[0]:,} nodes", flush=True); Mx = matrices_graph(G, xy, pts)
    print("[6] real-patient pools + Paper-1 triage", flush=True); P, t95 = patient_pools(a.paper1_registry)
    print(f"  pool: {P.kind.value_counts().to_dict()} | predicted ALS share {P.pred_als.mean():.2f}", flush=True)
    cells.to_csv(f"{C.OUT}/cells.csv", index=False); H.to_csv(f"{C.OUT}/hospitals.csv", index=False); A.to_csv(f"{C.OUT}/ambulances.csv", index=False)
    P.to_csv(f"{C.OUT}/patient_pool.csv.gz", index=False); np.savez_compressed(f"{C.OUT}/travel_minutes.npz", **Mx)
    json.dump({"backend": backend, "boundary": poly_src, "bbox": C.BBOX, "n_cells": len(cells), "n_hosp": len(H), "n_amb": len(A), "t95": t95,
               "paper1_registry": a.paper1_registry, "built": time.strftime("%Y-%m-%d %H:%M:%S"), "minutes": round((time.time() - t0) / 60, 1),
               "geocode_summary": A.geocode.str.split(":").str[0].value_counts().to_dict()}, open(f"{C.OUT}/build_meta.json", "w"), indent=1)
    print(f"done in {(time.time() - t0) / 60:.1f} min -> {C.OUT}")


if __name__ == "__main__":
    main()
