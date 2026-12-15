// API helper for the consoles: token handling, JSON calls, live WebSocket updates.
export type Role = "citizen" | "driver" | "dispatcher" | "hospital" | "admin";
export interface Me { user_id: number; phone: string; role: Role; name: string; ambulance: string | null; hospital_id: number | null; hospital: string | null }
export interface Incident {
  id: string; lat: number; lng: number; cond: string; sev: string; status: string; ambulance: string | null; ambulance_type?: string | null;
  eta_min: number | null; eta_src?: string; hosp: string | null; hlat: number | null; hlng: number | null; created?: string; need_spec?: string;
  need_icu?: boolean; need_als?: boolean; policy?: string; next?: string[]; emergency?: boolean; crew?: CrewAssessment | null; prealert?: string | null; als_upgrade_needed?: boolean;
}
export interface CrewAssessment {
  avpu: string | null; avpu_label?: string | null; gcs: number | null; vitals: Record<string, number>; flags: string[]; sev: string; floor: string | null; at?: string; cond?: string; notes?: string; inconsistent?: boolean;
}
export interface Ambulance { id: number; code: string; type: string; district: string; lat: number; lon: number; status: string; live: boolean }
export interface Hospital {
  id: number; name: string; lat: number; lon: number; icu_free: number; icu_total: number; vent_free: number; beds_free: number;
  accepting: boolean; capabilities: string[]; updated: string | null;
}
export interface HospitalOption { hospital_id: number; hospital: string; minutes_to_hospital: number; capable: boolean; icu_free: number; score: number }
export interface PreAlert { prealert_id: number; status: string; created: string; incident: string; cond: string; sev: string; need_icu: boolean; ambulance: string | null; eta_min: number | null; incident_status: string; emergency?: boolean; crew?: CrewAssessment | null }

const KEY = "sj_console_token";
export const token = {
  get: (): string => { try { return localStorage.getItem(KEY) || ""; } catch { return ""; } },
  set: (t: string) => { try { localStorage.setItem(KEY, t); } catch { /* private mode: token lives for this page only */ } },
  clear: () => { try { localStorage.removeItem(KEY); } catch { /* ignore */ } },
};

export class ApiError extends Error { constructor(public status: number, msg: string) { super(msg); } }

export async function api<T>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const r = await fetch(path, {
    method: opts.method || (opts.body !== undefined ? "POST" : "GET"),
    headers: { "Content-Type": "application/json", ...(token.get() ? { Authorization: "Bearer " + token.get() } : {}) },
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(r.status, (j as { detail?: string }).detail || r.statusText);
  return j as T;
}

/** Live feed: calls onEvent for every server event; reconnects with back-off. Returns a stop function. */
export function live(onEvent: (type: string, data: unknown) => void): () => void {
  let ws: WebSocket | null = null, stop = false, wait = 1000;
  const open = () => {
    if (stop) return;
    ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/v1/ws?token=${encodeURIComponent(token.get())}`);
    ws.onopen = () => { wait = 1000; };
    ws.onmessage = (m) => { try { const x = JSON.parse(m.data); onEvent(x.type, x.data); } catch { /* ignore malformed */ } };
    ws.onclose = () => { if (!stop) setTimeout(open, (wait = Math.min(wait * 2, 15000))); };
  };
  open();
  const ping = setInterval(() => { if (ws && ws.readyState === 1) ws.send("ping"); }, 25000);
  return () => { stop = true; clearInterval(ping); ws?.close(); };
}

export const SEV_COLOR: Record<string, string> = { critical: "#b3261e", high: "#d9730d", medium: "#b58b00", low: "#2e7d32", unknown: "#5f6b6a" };
export const ago = (iso?: string | null) => {
  if (!iso) return "—"; const s = (Date.now() - Date.parse(iso + (iso.endsWith("Z") ? "" : "Z"))) / 1000;
  return s < 60 ? `${Math.max(0, Math.round(s))} s ago` : s < 3600 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`;
};
