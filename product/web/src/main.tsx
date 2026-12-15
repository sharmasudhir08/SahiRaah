import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, token, Me, ApiError } from "./api";
import Login from "./Login";
import Dispatcher from "./Dispatcher";
import HospitalConsole from "./HospitalConsole";
import Driver from "./Driver";
import "./styles.css";

function App() {
  const [me, setMe] = useState<Me | null>(null), [checked, setChecked] = useState(false);
  const refresh = () => {
    if (!token.get()) { setMe(null); setChecked(true); return; }
    api<Me>("/v1/me").then(setMe).catch((e) => { if (e instanceof ApiError && e.status === 401) token.clear(); setMe(null); }).finally(() => setChecked(true));
  };
  useEffect(refresh, []);
  if (!checked) return null;
  if (!me) return <Login onDone={refresh} />;
  const logout = () => { token.clear(); setMe(null); };
  const view = me.role === "dispatcher" || me.role === "admin" ? <Dispatcher /> : me.role === "hospital" ? <HospitalConsole /> : me.role === "driver" ? <Driver />
    : <main className="card"><h2>This console is for staff.</h2><p>Your account role is "{me.role}". Ask the administrator to assign a staff role, or use the caller app at <a href="/">/</a>.</p></main>;
  return (
    <>
      <header className="top">
        <b>SahiRaah</b><span className="mute">{me.role}{me.hospital ? ` · ${me.hospital}` : ""}{me.ambulance ? ` · ${me.ambulance}` : ""}</span>
        <button className="link" onClick={logout}>Log out</button>
      </header>
      {view}
    </>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
