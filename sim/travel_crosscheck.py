"""Cross-check of the OSM road-graph travel times against a straight-line-with-circuity model (D-90). Read-only on the built
inputs; writes ONE new file next to them (travel_crosscheck.json) and never touches travel_minutes.npz.
  circuity time (min) = haversine km x CIRCUITY / SPEED_KMH x 60     (ASSUMPTION: 1.35 and 30 km/h free-flow; sensitivity 1.2-1.5 / 25-40)
The road-graph matrices are the base case (D-50). A graph/circuity median ratio far from 1 flags a graph problem (disconnected
components, wrong speeds, bad snapping) before the full run. Straight-line values are NOT a substitute for routing in the paper.
RUN:  .\\.venv\\Scripts\\python.exe sim\\travel_crosscheck.py        (uses sim\\build, or SIM_SMOKE_DIR)"""
import os, sys, json, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C
CIRCUITY, SPEED = 1.35, 30.0


def hav(lon1, lat1, lon2, lat2):
    r = np.radians; a = np.sin(r(lat2 - lat1) / 2) ** 2 + np.cos(r(lat1)) * np.cos(r(lat2)) * np.sin(r(lon2 - lon1) / 2) ** 2; return 2 * 6371 * np.arcsin(np.sqrt(a))


def main():
    cells, H, A = (pd.read_csv(f"{C.OUT}/{f}.csv") for f in ("cells", "hospitals", "ambulances")); M = np.load(f"{C.OUT}/travel_minutes.npz")
    pts = {"cell": cells, "hosp": H, "amb": A}; out = {"assumption": {"circuity": CIRCUITY, "speed_kmh": SPEED}}
    for key, (s, d) in {"amb_cell": ("amb", "cell"), "hosp_cell": ("hosp", "cell"), "hosp_hosp": ("hosp", "hosp"), "hosp_amb": ("hosp", "amb")}.items():
        km = hav(pts[s].lon.values[:, None], pts[s].lat.values[:, None], pts[d].lon.values[None, :], pts[d].lat.values[None, :])
        circ = km * CIRCUITY / SPEED * 60.0; g = M[key]; m = km > 0.5          # ignore near-zero pairs (access-time dominated)
        ratio = g[m] / circ[m]; unreachable = float((~np.isfinite(g)).mean())
        out[key] = {"shape": list(g.shape), "graph_median_min": float(np.median(g[m])), "circuity_median_min": float(np.median(circ[m])),
                    "ratio_graph_over_circuity_p10_p50_p90": [float(x) for x in np.percentile(ratio, [10, 50, 90])], "unreachable_share": unreachable,
                    "implied_graph_circuity_at_30kmh_median": float(np.median(g[m] / 60.0 * SPEED / km[m]))}
        print(key, json.dumps(out[key]))
    json.dump(out, open(f"{C.OUT}/travel_crosscheck.json", "w"), indent=1)
    med = out["amb_cell"]["ratio_graph_over_circuity_p10_p50_p90"][1]
    print("median graph/circuity ratio (amb->cell): %.2f %s" % (med, "OK (0.6-1.6)" if 0.6 <= med <= 1.6 else "<- CHECK the road graph"))


if __name__ == "__main__":
    main()
