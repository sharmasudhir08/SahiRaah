import { useCallback, useEffect, useRef, useState } from "react";
import { api, live, Incident, CrewAssessment } from "./api";

const NEXT_LABEL: Record<string, string> = { en_route: "Start · रवाना", on_scene: "At patient · मरीज़ के पास", transporting: "Patient on board · मरीज़ गाड़ी में",
  at_hospital: "At hospital · अस्पताल पहुँचे", closed: "Close case · केस बंद", cancelled: "Cancelled · रद्द" };

const AVPU_OPTS: [string, string][] = [["A", "A · Alert · जागरूक"], ["V", "V · Voice · आवाज़ पर"], ["P", "P · Pain · दर्द पर"], ["U", "U · Unresponsive · बेहोश"]];
const CONDS = ["", "Heart Attack", "Stroke", "Severe Road Accident / Trauma", "Major Burns"];
interface AssessResult { assessment: CrewAssessment; hospital_changed: boolean; als_upgrade_needed: boolean; previous: { hospital: string | null }; incident: Incident }

/** Crew assessment: the person inside the ambulance measures AVPU, GCS and vitals and enters them. The server raises severity from safety floors and re-picks the nearest capable hospital. */
function Assess({ job, onDone }: { job: Incident; onDone: () => void }) {
  const [f, setF] = useState<Record<string, string>>({ avpu: "", gcs: "", hr: "", sbp: "", rr: "", spo2: "", temp: "", age: "", cond: "" }), [res, setRes] = useState<AssessResult | null>(null), [err, setErr] = useState("");
  const set = (k: string) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const submit = async () => {
    setErr(""); const body: Record<string, string | number> = {};
    for (const [k, v] of Object.entries(f)) if (v !== "") body[k] = ["avpu", "cond"].includes(k) ? v : Number(v);
    try { const r = await api<AssessResult>(`/v1/incidents/${encodeURIComponent(job.id)}/assessment`, { body }); setRes(r); onDone(); } catch (e) { setErr((e as Error).message); }
  };
  const num = (k: string, label: string, step = "1") => <label>{label}<input type="number" inputMode="decimal" step={step} value={f[k]} onChange={set(k)} /></label>;
  return (
    <section className="card">
      <h3>Patient assessment · मरीज़ की जाँच</h3>
      {job.emergency && <p className="error">Emergency call: the caller could not give details. Enter what you measure. · कॉल करने वाला जानकारी नहीं दे सका।</p>}
      <label>Consciousness (AVPU) · होश *<select value={f.avpu} onChange={set("avpu")}><option value="">— choose —</option>{AVPU_OPTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
      {num("gcs", "GCS total (3–15) · जीसीएस")}
      {num("hr", "Pulse /min · नाड़ी")}{num("sbp", "Systolic BP · ऊपरी बीपी")}{num("rr", "Breaths /min · साँस")}{num("spo2", "SpO₂ % · ऑक्सीजन")}{num("temp", "Temp °C · तापमान", "0.1")}{num("age", "Age · उम्र")}
      <label>What is it? (optional) · समस्या<select value={f.cond} onChange={set("cond")}>{CONDS.map((c) => <option key={c} value={c}>{c || "Not sure · पता नहीं"}</option>)}</select></label>
      <button onClick={submit} disabled={!f.avpu && !f.gcs}>Send to hospital · अस्पताल को भेजें</button>
      {err && <p className="error" role="alert">{err}</p>}
      {res && <div role="status"><p><b>Severity: {res.incident.sev}</b>{res.assessment.floor ? ` (safety floor: ${res.assessment.floor})` : ""}</p>
        {res.assessment.flags.map((x) => <p key={x} className="error">⚠ {x}</p>)}
        <p>{res.hospital_changed ? <>🏥 Destination changed: {res.previous.hospital} → <b>{res.incident.hosp}</b></> : <>🏥 Destination confirmed: <b>{res.incident.hosp}</b></>}</p>
        {res.als_upgrade_needed && <p className="error">ALS needed but this is a BLS ambulance — dispatcher alerted. · ALS ज़रूरी है</p>}</div>}
    </section>
  );
}

/** Ambulance crew: current job, status buttons, navigation, live GPS sharing. (Background GPS comes with the Android packaging.) */
export default function Driver() {
  const [job, setJob] = useState<(Incident & { next?: string[] }) | null>(null), [gps, setGps] = useState(""), [msg, setMsg] = useState("");
  const watch = useRef<number | null>(null), last = useRef<GeolocationPosition | null>(null);
  const load = useCallback(async () => { const j = await api<Incident & { next?: string[]; job?: null }>("/v1/driver/job"); setJob(j && j.id ? j : null); }, []);
  useEffect(() => { load().catch((e) => setMsg(e.message)); const stop = live(() => load().catch(() => {})); const iv = setInterval(() => load().catch(() => {}), 15000);
    return () => { stop(); clearInterval(iv); }; }, [load]);
  useEffect(() => {
    if (!navigator.geolocation) { setGps("GPS not available on this device"); return; }
    watch.current = navigator.geolocation.watchPosition((p) => { last.current = p; }, (e) => setGps("GPS error: " + e.message), { enableHighAccuracy: true, maximumAge: 3000 });
    const send = setInterval(async () => {
      const p = last.current; if (!p) return;
      try { await api("/v1/driver/location", { body: { lat: p.coords.latitude, lon: p.coords.longitude } }); setGps(`Sharing location · ${new Date().toLocaleTimeString()}`); }
      catch (e) { setGps("Location not sent: " + (e as Error).message); }
    }, 5000);
    return () => { if (watch.current != null) navigator.geolocation.clearWatch(watch.current); clearInterval(send); };
  }, []);
  const go = async (st: string) => { if (!job) return; try { await api(`/v1/incidents/${encodeURIComponent(job.id)}/status`, { body: { status: st } }); await load(); } catch (e) { setMsg((e as Error).message); } };
  const nav = (lat?: number | null, lng?: number | null) => lat != null && lng != null ? `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}` : "#";
  return (
    <main className="card driver">
      <p className="mute" role="status">{gps || "Waiting for GPS…"}</p>
      {!job ? <h2>No active job · कोई केस नहीं</h2> : <>
        <h2>{job.cond} <small>({job.sev})</small></h2>
        <p>{job.need_icu ? "ICU needed · ICU ज़रूरी" : ""} {job.need_als ? "· ALS" : ""}</p>
        <div className="big">
          <a className="btn" href={nav(job.lat, job.lng)} target="_blank" rel="noreferrer">🧭 Patient · मरीज़</a>
          <a className="btn" href={nav(job.hlat, job.hlng)} target="_blank" rel="noreferrer">🏥 {job.hosp}</a>
        </div>
        {["on_scene", "en_route", "transporting"].includes(job.status) && <Assess key={job.id} job={job} onDone={() => load().catch(() => {})} />}
        <div className="big">{(job.next || []).map((s) => <button key={s} className={s === "cancelled" ? "danger" : ""} onClick={() => go(s)}>{NEXT_LABEL[s] || s}</button>)}</div>
      </>}
      {msg && <p className="error" role="alert">{msg}</p>}
    </main>
  );
}
