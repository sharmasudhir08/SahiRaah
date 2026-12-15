import { useState } from "react";
import { api, token } from "./api";

/** Phone + one-time code login. In development (OTP_DEV=1) the server returns the code so testing needs no SMS. */
export default function Login({ onDone }: { onDone: () => void }) {
  const [phone, setPhone] = useState(""), [code, setCode] = useState(""), [sent, setSent] = useState(false);
  const [err, setErr] = useState(""), [busy, setBusy] = useState(false), [dev, setDev] = useState("");
  const request = async () => {
    setErr(""); setBusy(true);
    try { const r = await api<{ sent: boolean; dev_code?: string }>("/v1/auth/otp/request", { body: { phone } }); setSent(true); setDev(r.dev_code || ""); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const verify = async () => {
    setErr(""); setBusy(true);
    try { const r = await api<{ token: string }>("/v1/auth/otp/verify", { body: { phone, code } }); token.set(r.token); onDone(); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <main className="login card">
      <h1>SahiRaah Console</h1>
      <p role="note" style={{color: "#7a1f1f", fontWeight: 600}}>Research prototype — not for clinical use (D-79). Decisions must be made by trained staff.</p>
      <p className="mute">Staff login · स्टाफ लॉगिन (dispatcher, hospital, ambulance driver)</p>
      <label>Mobile number · मोबाइल नंबर
        <input inputMode="tel" autoComplete="tel" placeholder="+91…" value={phone} onChange={(e) => setPhone(e.target.value)} disabled={sent} />
      </label>
      {!sent ? <button onClick={request} disabled={busy || phone.length < 8}>Send code · कोड भेजें</button> : <>
        <label>One-time code · ओटीपी
          <input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
        </label>
        {dev && <p className="note">Development mode code: <b>{dev}</b></p>}
        <button onClick={verify} disabled={busy || code.length !== 6}>Log in · लॉग इन</button>
        <button className="link" onClick={() => { setSent(false); setCode(""); }}>Change number</button>
      </>}
      {err && <p className="error" role="alert">{err}</p>}
    </main>
  );
}
