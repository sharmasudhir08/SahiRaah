"""Write one NCR road extract (data/OSM/ncr_roads.osm.pbf) from the Northern + Central Zone snapshots (D-37), for OSRM.
Roads only (drivable highway classes) clipped to the study box; nodes referenced by kept ways are included.
RUN: .\\.venv\\Scripts\\python.exe sim\\osrm_prepare.py      (then the Docker OSRM commands in RUNBOOK.md)"""
import os, sys, time, osmium
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C
from build_inputs import inside, DRIVE

OUT = os.path.join(C.SMOKE, "ncr_roads.osm.pbf") if C.SMOKE else os.path.join(C.DATA, "OSM", "ncr_roads.osm.pbf")


def main():
    t0 = time.time(); keep_ways, keep_nodes = {}, set()
    for pbf in C.PBF:   # pass 1: drivable ways touching the study box (shared node ids across zones are identical OSM ids)
        for o in osmium.FileProcessor(pbf).with_locations().with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.KeyFilter("highway")):
            if o.tags.get("highway") not in DRIVE or o.id in keep_ways: continue
            try: pts = [(n.ref, n.lon, n.lat) for n in o.nodes]
            except osmium.InvalidLocationError: continue
            if any(inside(x, y) for _, x, y in pts):
                keep_ways[o.id] = (dict(o.tags), [r for r, _, _ in pts], {r: (x, y) for r, x, y in pts}); keep_nodes.update(r for r, _, _ in pts)
        print(f"{os.path.basename(pbf)}: {len(keep_ways):,} ways kept ({time.time() - t0:.0f} s)", flush=True)
    if os.path.exists(OUT): os.remove(OUT)
    w = osmium.SimpleWriter(OUT); coords = {}
    for _, (_, _, loc) in keep_ways.items(): coords.update(loc)
    for nid in sorted(keep_nodes): w.add_node(osmium.osm.mutable.Node(id=nid, location=coords[nid], version=1))
    for wid in sorted(keep_ways):
        tags, refs, _ = keep_ways[wid]; w.add_way(osmium.osm.mutable.Way(id=wid, nodes=refs, tags=tags, version=1))
    w.close(); print(f"wrote {OUT}: {len(keep_nodes):,} nodes, {len(keep_ways):,} ways ({os.path.getsize(OUT) / 1e6:.1f} MB, {time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
