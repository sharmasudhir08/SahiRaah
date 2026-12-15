import { useCallback, useEffect, useMemo, useState } from "react";
import { api, live, ago, SEV_COLOR, Ambulance, Hospital, HospitalOption, Incident } from "./api";
import MapView, { MapPoint, MapLine } from "./MapView";

const ACTIVE_LABEL: Record<string, string> = { assigned: "Assigned", en_route: "En route", on_scene: "On scene", transporting: "Transporting", at_hospital: "At hospital", no_ambulance: "NO AMBULANCE" };

/** Control room: live map, incident queue, recommendation + manual override, fleet and hospital status. */
export default function Dispatcher() {
  const [inc, setInc] = useState<Incident[]>([]), [amb, setAmb] = useState<Ambulance[]>([]), [hosp, setHosp] = useState<Hospital[]>([]);
  const [sel, setSel] = useState<string | null>(null), [opts, setOpts] = useState<HospitalOption[]>([]), [msg, setMsg] = useState("");
  const load = useCallback(async () => {
    const [i, a, h] = await Promise.all([api<Incident[]>("/v1/incidents"), api<Ambulance[]>("/v1/ambulances"), api<Hospital[]>("/v1/hospitals")]);
    setInc(i); setAmb(a); setHosp(h);
  }, []);
  useEffect(() => { load().catch((e) => setMsg(e.message)); let t: number | undefined;
    const stop = live(() => { clearTimeout(t); t = window.setTimeout(() => load().catch(() => {}), 300); });
    const iv = setInterval(() => load().catch(() => {}), 30000); return () => { stop(); clearInterval(iv); }; }, [load]);
  const cur = inc.find((x) => x.id === sel) || null;
  useEffect(() => { setOpts([]); if (sel) api<{ hospital_options: HospitalOption[] }>(`/v1/incidents/${encodeURIComponent(sel)}/recommendation`).then((r) => setOpts(r.hospital_options)).catch(() => {}); }, [sel]);
  const act = async (path: string, body: unknown, ok: string) => { setMsg(""); try { await api(path, { body }); setMsg(ok); await load(); } catch (e) { setMsg((e as Error).message); } };

  const points = useMemo<MapPoint[]>(() => [
    ...hosp.map((h) => ({ id: "h" + h.id, lat: h.lat, lon: h.lon, color: h.accepting ? (h.icu_free > 0 ? "#1565c0" : "#7b8794") : "#444", radius: 5, filled: h.icu_free > 0,
      label: `${h.name} · ICU free ${h.icu_free}/${h.icu_total}${h.accepting ? "" : " · NOT ACCEPTING"}` })),
    ...amb.map((a) => ({ id: "a" + a.id, lat: a.lat, lon: a.lon, color: a.status === "available" ? "#2e7d32" : "#6a1b9a", radius: a.type === "ALS" ? 6 : 4,
      label: `${a.code} ${a.type} · ${a.status}${a.live ? " · live GPS" : ""}` })),
    ...inc.map((i) => ({ id: "i" + i.id, lat: i.lat, lon: i.lng, color: SEV_COLOR[i.sev] || SEV_COLOR.unknown, radius: 9, label: `${i.cond} (${i.sev}) · ${ACTIVE_LABEL[i.status] || i.status}` })),
  ], [inc, amb, hosp]);
  const lines = useMemo<MapLine[]>(() => cur && cur.hlat != null && cur.hlng != null ? [{ id: "l", points: [[cur.lat, cur.lng], [cur.hlat, cur.hlng]], color: "#1565c0", dashed: true }] : [], [cur]);
  const free = amb.filter((a) => a.status === "available"), als = free.filter((a) => a.type === "ALS").length;

  const upg = inc.filter((i) => i.als_upgrade_needed);
  useEffect(() => { document.title = (upg.length ? `(${upg.length}) ALS needed · ` : "") + "SahiRaah dispatcher"; }, [upg.length]);
  return (
    <>
    {upg.length > 0 && <div className="card" role="alert" style={{ borderColor: "#b00020", background: "#fdecea", marginBottom: 8 }}>
      <b className="error">ALS needed, BLS vehicle assigned:</b>{" "}
      {upg.map((i) => <span key={i.id} style={{ marginRight: 12 }}>{i.cond} · {i.ambulance || "—"} ({i.ambulance_type || "?"}) <button className="small" onClick={() => setSel(i.id)}>Open</button>{" "}
        <button className="small" onClick={() => act(`/v1/incidents/${encodeURIComponent(i.id)}/als_ack`, { note: "seen" }, "ALS need acknowledged")}>Seen</button></span>)}
    </div>}
    <div className="grid3">
      <section className="card">
        <h2>Incidents <span className="badge">{inc.length}</span></h2>
        <p className="mute">Free ambulances: {free.length} ({als} ALS) · Hospitals accepting: {hosp.filter((h) => h.accepting).length}/{hosp.length}</p>
        <ul className="list">
          {inc.map((i) => (
            <li key={i.id} className={i.id === sel ? "on" : ""}>
              <button className="row" onClick={() => setSel(i.id)}>
                <span className="dot" style={{ background: SEV_COLOR[i.sev] || SEV_COLOR.unknown }} />
                <span><b>{i.cond}</b> <small>{i.sev}</small><br /><small className={i.status === "no_ambulance" ? "error" : "mute"}>
                  {ACTIVE_LABEL[i.status] || i.status} · {i.ambulance || "—"} → {i.hosp || "—"} · {ago(i.created)}</small>{(i.prealert === "expired" || i.prealert === "declined") && <small className="error"><br />Hospital {i.prealert === "expired" ? "has not replied: phone it" : "declined: choose another"}</small>}</span>
              </button>
            </li>))}
          {!inc.length && <li className="mute">No active incidents</li>}
        </ul>
      </section>
      <section className="card mapcard"><MapView points={points} lines={lines} onSelect={(id) => id.startsWith("i") && setSel(id.slice(1))} /></section>
      <section className="card">
        {!cur ? <p className="mute">Select an incident to see the recommendation and override options.</p> : <>
          <h2>{cur.cond} <small>({cur.sev})</small></h2>
          <dl className="kv">
            <dt>Status</dt><dd>{ACTIVE_LABEL[cur.status] || cur.status}</dd>
            <dt>Needs</dt><dd>{cur.need_spec}{cur.need_icu ? " · ICU" : ""}{cur.need_als ? " · ALS" : ""}</dd>
            <dt>Ambulance</dt><dd>{cur.ambulance || "none"} {cur.ambulance_type ? `(${cur.ambulance_type})` : ""} · ETA {cur.eta_min ?? "—"} min</dd>
            <dt>Hospital</dt><dd>{cur.hosp || "—"}</dd><dt>Pre-alert</dt><dd>{cur.prealert || "—"}</dd><dt>Policy</dt><dd>{cur.policy || "—"}</dd>
          </dl>
          <h3>Destination options</h3>
          <table className="tbl"><thead><tr><th>Hospital</th><th>Min</th><th>ICU</th><th></th></tr></thead><tbody>
            {opts.map((o) => <tr key={o.hospital_id}><td>{o.hospital}{!o.capable && <small className="error"> not capable</small>}</td><td>{o.minutes_to_hospital}</td><td>{o.icu_free}</td>
              <td>{o.hospital !== cur.hosp && <button className="small" onClick={() => act(`/v1/incidents/${encodeURIComponent(cur.id)}/override`, { hospital_id: o.hospital_id }, "Destination changed; pre-alert sent")}>Send here</button>}</td></tr>)}
          </tbody></table>
          <h3>Reassign ambulance</h3>
          <select aria-label="Free ambulance" onChange={(e) => e.target.value && act(`/v1/incidents/${encodeURIComponent(cur.id)}/override`, { ambulance_code: e.target.value }, "Ambulance reassigned")} value="">
            <option value="">Choose a free ambulance…</option>
            {free.slice(0, 50).map((a) => <option key={a.id} value={a.code}>{a.code} {a.type} {a.district}</option>)}
          </select>
          <div className="actions">
            <button className="danger" onClick={() => confirm("Cancel this incident?") && act(`/v1/incidents/${encodeURIComponent(cur.id)}/status`, { status: "cancelled" }, "Incident cancelled")}>Cancel incident</button>
          </div>
        </>}
        {msg && <p className="note" role="status">{msg}</p>}
      </section>
    </div>
    </>
  );
}
