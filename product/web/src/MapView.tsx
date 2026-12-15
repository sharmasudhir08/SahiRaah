import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

export interface MapPoint { id: string; lat: number; lon: number; color: string; radius: number; label: string; filled?: boolean }
export interface MapLine { id: string; points: [number, number][]; color: string; dashed?: boolean }

/** Leaflet map with circle markers (no image assets) and optional lines; re-renders layers when props change. */
export default function MapView({ points, lines = [], center = [28.6139, 77.209], zoom = 11, onSelect }:
  { points: MapPoint[]; lines?: MapLine[]; center?: [number, number]; zoom?: number; onSelect?: (id: string) => void }) {
  const box = useRef<HTMLDivElement>(null), map = useRef<L.Map | null>(null), layer = useRef<L.LayerGroup | null>(null);
  useEffect(() => {
    if (!box.current || map.current) return;
    map.current = L.map(box.current, { zoomControl: true }).setView(center, zoom);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap contributors" }).addTo(map.current);
    layer.current = L.layerGroup().addTo(map.current);
    return () => { map.current?.remove(); map.current = null; };
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const g = layer.current; if (!g) return; g.clearLayers();
    lines.forEach((l) => L.polyline(l.points, { color: l.color, weight: 3, dashArray: l.dashed ? "6 6" : undefined, opacity: 0.8 }).addTo(g));
    points.forEach((p) => {
      const m = L.circleMarker([p.lat, p.lon], { radius: p.radius, color: p.color, weight: 2, fillColor: p.color, fillOpacity: p.filled === false ? 0.15 : 0.85 });
      m.bindTooltip(p.label); if (onSelect) m.on("click", () => onSelect(p.id)); m.addTo(g);
    });
  }, [points, lines, onSelect]);
  return <div ref={box} className="map" role="application" aria-label="Map" />;
}
