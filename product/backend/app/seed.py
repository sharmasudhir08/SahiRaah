"""First-run data: real CATS fleet and Delhi bed-portal hospitals when the Paper-2 build exists (sim/build), else the demo tables."""
import csv, os
from . import config
from .db import Session, Ambulance, Hospital


def _rows(path): return list(csv.DictReader(open(path, encoding="utf-8")))


def seed(force=False):
    with Session() as s:
        if s.query(Ambulance).count() and not force: return
        s.query(Ambulance).delete(); s.query(Hospital).delete()
        sim = os.path.join(config.ROOT, "sim", "build")
        if os.path.exists(os.path.join(sim, "ambulances.csv")):
            for i, a in enumerate(_rows(os.path.join(sim, "ambulances.csv"))):
                s.add(Ambulance(code=f"C{i + 1:03d}", type=a.get("type_fleet74") or "BLS", district=a.get("district", ""), base_lat=float(a["lat"]), base_lon=float(a["lon"]),
                                lat=float(a["lat"]), lon=float(a["lon"])))
            for h in _rows(os.path.join(sim, "hospitals.csv")):
                icu = int(float(h["icu_beds"] or 0))
                s.add(Hospital(name=h["name"], type=h.get("type", ""), lat=float(h["lat"]), lon=float(h["lon"]), icu_total=icu, icu_free=round(icu * 0.2),
                               vent_free=round(int(float(h.get("vent_beds") or 0)) * 0.2), **{f"cap_{k}": bool(int(float(h[f"cap_{k}_base"]))) for k in ("trauma", "cardiology", "neurology", "gynecology")},
                               source=h.get("source", "Delhi bed portal")))
        else:
            for a in _rows(os.path.join(config.ROOT, "data", "ambulances.csv")):
                la, lo = float(a["current_latitude"]), float(a["current_longitude"])
                s.add(Ambulance(code=a["ambulance_id"], type=a["type"], district=a.get("base_city", ""), base_lat=la, base_lon=lo, lat=la, lon=lo))
            for h in _rows(os.path.join(config.ROOT, "data", "hospitals.csv")):
                s.add(Hospital(name=h["name"], lat=float(h["latitude"]), lon=float(h["longitude"]), icu_total=int(h["total_icu"]), icu_free=int(h["available_icu"]),
                               vent_free=int(h["ventilators_available"]), beds_free=int(h["available_beds"]),
                               **{f"cap_{k}": bool(int(h[k])) for k in ("trauma", "cardiology", "neurology", "gynecology")}, source="author table (demo)"))
        s.commit()
