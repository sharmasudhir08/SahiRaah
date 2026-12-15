import { useCallback, useEffect, useState } from "react";
import { api, live, ago, SEV_COLOR, PreAlert } from "./api";

interface Mine { id: number; name: string; icu_free: number; icu_total: number; vent_free: number; beds_free: number; accepting: boolean;
  cap_trauma: boolean; cap_cardiology: boolean; cap_neurology: boolean; cap_gynecology: boolean; updated: string | null }
const CAPS: [keyof Mine, string][] = [["cap_trauma", "Trauma · ट्रॉमा"], ["cap_cardiology", "Cardiology / cath lab · कार्डियोलॉजी"], ["cap_neurology", "Stroke / neurology · न्यूरोलॉजी"], ["cap_gynecology", "Obstetrics · प्रसूति"]];

/** Hospital desk: update live ICU/bed/ventilator status and specialties on duty; accept or decline incoming pre-alerts. */
export default function HospitalConsole() {
  const [me, setMe] = useState<Mine | null>(null), [form, setForm] = useState<Mine | null>(null), [pa, setPa] = useState<PreAlert[]>([]), [msg, setMsg] = useState("");
  const load = useCallback(async () => { const [m, p] = await Promise.all([api<Mine>("/v1/hospital/me"), api<PreAlert[]>("/v1/hospital/prealerts")]); setMe(m); setPa(p); setForm((f) => f ?? m); }, []);
  useEffect(() => { load().catch((e) => setMsg(e.message)); const stop = live(() => load().catch(() => {})); const iv = setInterval(() => load().catch(() => {}), 20000); return () => { stop(); clearInterval(iv); }; }, [load]);
  const save = async () => {
    if (!form) return; setMsg("");
    try { await api("/v1/hospital/status", { method: "PUT", body: { icu_free: form.icu_free, vent_free: form.vent_free, beds_free: form.beds_free, accepting: form.accepting,
      ...Object.fromEntries(CAPS.map(([k]) => [k, form[k]])) } }); setMsg("Status saved · स्थिति सहेजी गई"); await load(); }
    catch (e) { setMsg((e as Error).message); }
  };
  const respond = async (id: number, accept: boolean) => {
    const reason = accept ? "" : (prompt("Reason for declining (e.g. no ICU bed, CT down) · मना करने का कारण") || "");
    try { await api(`/v1/prealerts/${id}/respond`, { body: { accept, reason } }); await load(); } catch (e) { setMsg((e as Error).message); }
  };
  const num = (k: "icu_free" | "vent_free" | "beds_free", label: string) => form && (
    <label>{label}<input type="number" min={0} value={form[k]} onChange={(e) => setForm({ ...form, [k]: Math.max(0, Number(e.target.value)) })} /></label>);
  if (!me || !form) return <main className="card">{msg || "Loading…"}</main>;
  const pending = pa.filter((p) => p.status === "pending");
  return (
    <div className="grid2">
      <section className="card">
        <h2>{me.name}</h2><p className="mute">Last update: {ago(me.updated)} · अंतिम अपडेट</p>
        <div className="form">
          {num("icu_free", "ICU beds free · खाली ICU बेड")}{num("vent_free", "Ventilators free · खाली वेंटिलेटर")}{num("beds_free", "Emergency beds free · खाली बेड")}
          <label className="check"><input type="checkbox" checked={form.accepting} onChange={(e) => setForm({ ...form, accepting: e.target.checked })} /> Accepting emergency patients · मरीज़ ले रहे हैं</label>
          <fieldset><legend>Specialties on duty now · अभी उपलब्ध विशेषज्ञ</legend>
            {CAPS.map(([k, l]) => <label key={k} className="check"><input type="checkbox" checked={Boolean(form[k])} onChange={(e) => setForm({ ...form, [k]: e.target.checked })} /> {l}</label>)}
          </fieldset>
          <button onClick={save}>Save status · सहेजें</button>
        </div>
        {msg && <p className="note" role="status">{msg}</p>}
      </section>
      <section className="card">
        <h2>Incoming patients · आने वाले मरीज़ <span className="badge">{pending.length}</span></h2>
        <ul className="list">
          {pa.map((p) => (
            <li key={p.prealert_id} className={p.status === "pending" ? "alert" : ""}>
              <span className="dot" style={{ background: SEV_COLOR[p.sev] || SEV_COLOR.unknown }} />
              <div><b>{p.cond}</b> ({p.sev}){p.need_icu && <b className="error"> · ICU needed</b>}<br />
                <small className="mute">Ambulance {p.ambulance || "—"} · ETA {p.eta_min ?? "—"} min · {ago(p.created)} · {p.status}</small>
                {p.emergency && <><br /><b className="error">EMERGENCY · caller could not give details</b></>}
                {p.crew ? <><br /><small>Crew: AVPU {p.crew.avpu ?? "—"} · GCS {p.crew.gcs ?? "—"}{Object.entries(p.crew.vitals || {}).map(([k, v]) => ` · ${k.toUpperCase()} ${v}`).join("")}
                  {p.crew.flags?.length ? <b className="error"> · {p.crew.flags.join("; ")}</b> : null}</small></> : p.emergency ? <><br /><small className="mute">Awaiting crew assessment…</small></> : null}
                {p.status === "pending" && <div className="actions"><button onClick={() => respond(p.prealert_id, true)}>Accept · स्वीकार</button>
                  <button className="danger" onClick={() => respond(p.prealert_id, false)}>Decline · मना करें</button></div>}
              </div>
            </li>))}
          {!pa.length && <li className="mute">No pre-alerts yet</li>}
        </ul>
      </section>
    </div>
  );
}
