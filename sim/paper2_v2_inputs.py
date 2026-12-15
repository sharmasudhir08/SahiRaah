"""D-114: corrected Paper 2 inputs in sim/build_v2. Only the hospital list and the travel times change; demand cells,
ambulances and patient pools are copied from sim/build (no patient data are read again).
    python sim/paper2_v2_inputs.py                 full build with the road graph (10-40 min)
    python sim/paper2_v2_inputs.py --approx DIR    smoke tests only: reuses old travel times; NEVER for results
"""
import os, sys, json, time, shutil, argparse, numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(os.path.dirname(HERE), "validation"))
import config as C, build_inputs as b

OLD = os.path.join(C.ROOT, "sim", "build")


def hospitals():
    B = pd.read_csv(C.BEDS); S = pd.read_csv(C.S6); Mp = pd.read_csv(os.path.join(HERE, "paper2_hospital_map_v2.csv"))
    assert sorted(Mp.table_name) == sorted(S["name"]), "mapping table and author table differ"
    Mp = Mp.set_index("table_name").loc[S["name"]].reset_index()
    H = pd.DataFrame({"name": B.hospital, "type": B["type"], "lon": B.longitude.astype(float), "lat": B.latitude.astype(float), "icu_beds": B.icu_total.astype(int),
                      "vent_beds": B.ventilator_beds.astype(int), "source": "Delhi bed portal 2023-12-18"})
    for s in b.SPEC: H[f"s6_{s}"] = np.nan
    for (_, r), (_, m) in zip(S.iterrows(), Mp.iterrows()):
        if m.portal_name == "NEW":
            H = pd.concat([H, pd.DataFrame([{"name": r["name"], "type": m.ownership, "lon": r.longitude, "lat": r.latitude, "icu_beds": int(r.total_icu),
                                              "vent_beds": int(r.ventilators_total), "source": "author table S6"}])], ignore_index=True); i = len(H) - 1
        else:
            hit = np.flatnonzero((H.name == m.portal_name).values); assert len(hit) == 1, (m.portal_name, len(hit)); i = int(hit[0])
        for s in b.SPEC: H.loc[i, f"s6_{s}"] = int(r[s])
    H = H[[b.inside(x, y, m=0.05) for x, y in zip(H.lon, H.lat)]].reset_index(drop=True)
    known = H.s6_trauma.notna(); big = H.icu_beds >= 20; anyicu = H.icu_beds > 0
    for s in b.SPEC:
        H[f"cap_{s}_base"] = np.where(known, H[f"s6_{s}"].fillna(0), big).astype(int)
        H[f"cap_{s}_pess"] = np.where(known, H[f"s6_{s}"].fillna(0), 0).astype(int)
        H[f"cap_{s}_opt"] = np.where(known, H[f"s6_{s}"].fillna(0), anyicu).astype(int)
    return H


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--approx"); a = ap.parse_args()
    out = a.approx or os.path.join(C.ROOT, "sim", "build_v2"); t0 = time.time()
    if os.path.exists(os.path.join(out, "build_meta.json")): print("corrected inputs already built:", out); return
    os.makedirs(out, exist_ok=True); os.chdir(C.ROOT)
    H = hospitals(); cells = pd.read_csv(f"{OLD}/cells.csv"); A = pd.read_csv(f"{OLD}/ambulances.csv"); Mold = dict(np.load(f"{OLD}/travel_minutes.npz"))
    old = pd.read_csv(f"{OLD}/hospitals.csv")
    print(f"hospitals: {len(old)} before, {len(H)} now; ICU beds {old.icu_beds.sum()} before, {H.icu_beds.sum()} now", flush=True)
    if a.approx:   # smoke only: take each hospital's travel times from the nearest hospital of the old build
        j = [int(np.argmin([b.hav(x, y, u, v) for u, v in zip(old.lon, old.lat)])) for x, y in zip(H.lon, H.lat)]
        Mx = {"amb_cell": Mold["amb_cell"], "hosp_cell": Mold["hosp_cell"][j], "hosp_hosp": Mold["hosp_hosp"][np.ix_(j, j)], "hosp_amb": Mold["hosp_amb"][j]}
    else:
        nodes, edges, _ = b.read_osm(); G, xy = b.build_graph(nodes, edges)
        pts = {"cell": cells[["lon", "lat"]].values, "hosp": H[["lon", "lat"]].values, "amb": A[["lon", "lat"]].values}
        Mx = b.matrices_graph(G, xy, pts)
        gap = float(np.nanmax(np.abs(Mx["amb_cell"] - Mold["amb_cell"])))
        assert gap < 0.05, f"ambulance travel times differ from the old build by {gap:.3f} min: road data or code changed"
    H.to_csv(f"{out}/hospitals.csv", index=False); np.savez_compressed(f"{out}/travel_minutes.npz", **Mx)
    for f in ("cells.csv", "ambulances.csv", "patient_pool.csv.gz"): shutil.copy2(f"{OLD}/{f}", f"{out}/{f}")
    meta = json.load(open(f"{OLD}/build_meta.json")); meta.update(n_hosp=len(H), built=time.strftime("%Y-%m-%d %H:%M:%S"), minutes=round((time.time() - t0) / 60, 1),
                                                                  version="v2 (D-114)", approximate_travel_times=bool(a.approx))
    json.dump(meta, open(f"{out}/build_meta.json", "w"), indent=1); print(f"done in {(time.time() - t0) / 60:.1f} min -> {out}")


if __name__ == "__main__":
    main()
