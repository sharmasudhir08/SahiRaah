// Emulator retest of the priority 1 app fixes (D-122). Drives the packaged app's WebView through the devtools port (adb forward tcp:9222 ...)
// against a local test backend (port 8791, temporary database, console SMS). Hospital actions are sent by script. Run: node native/e2e/emulator_retest.js
const { execSync } = require("child_process"), sqlite = process.env.E2E_DB;
const B = "http://127.0.0.1:8791", out = [];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const rec = (name, ok, note = "") => { out.push({ name, ok, note }); console.log((ok ? "PASS " : "FAIL ") + name + (note ? "  | " + note : "")); };
let ws, id = 0; const pend = {};
async function connect() {
  const j = await (await fetch("http://localhost:9222/json")).json(); ws = new WebSocket(j[0].webSocketDebuggerUrl);
  await new Promise(r => ws.onopen = r); ws.onmessage = e => { const m = JSON.parse(e.data); if (pend[m.id]) { pend[m.id](m); delete pend[m.id] } };
}
const ev = async (expr) => { const i = ++id; const p = new Promise(r => pend[i] = r); ws.send(JSON.stringify({ id: i, method: "Runtime.evaluate", params: { expression: expr, awaitPromise: true, returnByValue: true } })); const m = await p; if (m.result.exceptionDetails) throw new Error(JSON.stringify(m.result.exceptionDetails).slice(0, 300)); return m.result.result.value };
const api = async (path, opt = {}, tok) => { const r = await fetch(B + path, { ...opt, headers: { "Content-Type": "application/json", ...(tok ? { Authorization: "Bearer " + tok } : {}), ...(opt.headers || {}) }, body: opt.body ? JSON.stringify(opt.body) : undefined }); let j = null; try { j = await r.json() } catch (e) { } return { s: r.status, j } };
const TOK = {}; async function login(phone) { if (TOK[phone]) return TOK[phone]; const a = await api("/v1/auth/otp/request", { method: "POST", body: { phone } }); const b = await api("/v1/auth/otp/verify", { method: "POST", body: { phone, code: a.j.dev_code } }); return TOK[phone] = b.j.token }
async function staff(phone, role, extra) { const adm = await login("+919999000001"); await api("/v1/admin/users", { method: "POST", body: { phone, role, ...extra } }, adm); delete TOK[phone]; return login(phone) }
const sql = q => execSync(`"${process.env.PY}" -I -c "import sqlite3,sys;c=sqlite3.connect(r'${sqlite}');print(c.execute(sys.argv[1]).fetchall());c.commit()" "${q}"`).toString().trim();
const text = () => ev(`document.getElementById("track").innerText`);
const geoFix = () => execSync(`adb emu geo fix 77.2090 28.6139`);

(async () => {
  await connect(); await ev(`1`);
  await ev(`window.__fetches=[];const _f=window.fetch;window.fetch=function(u,o){window.__fetches.push(String(u));return _f.apply(this,arguments)};1`);
  await ev(`pos=[28.6139,77.2090];1`);
  // E1 SOS with a position
  await ev(`fl=[0,0,0];advise(0,1);res.cond="SOS emergency";res.cond_hi="SOS";res.sos=1;start(res,5);1`); for (let k = 0; k < 40 && !(await ev(`jr.net`)); k++) await sleep(500);   // the first request to a cold server can take several seconds
  let s = await ev(`JSON.stringify({net:jr.net,s:jr.s,noamb:jr.noamb,noloc:jr.noloc,amb:jr.amb,h:jr.h})`); let j = JSON.parse(s);
  rec("E1 SOS with GPS: alert reaches the server, ambulance assigned, step 1", j.net == 1 && j.s == 1 && !j.noamb && !j.noloc && !!j.amb, s);
  // E2 no position: no alert, call-108 message (C4)
  const before = sql("select count(*) from incidents");
  await ev(`pos=null;fl=[0,0,0];advise(0,1);res.cond="SOS emergency";res.sos=1;start(res,5);1`); await sleep(2500);
  const after = sql("select count(*) from incidents"); const t2 = await text();
  rec("E2 no GPS fix: no alert sent, 'location was not found, call 108' shown, no steps", before == after && /location was not found/i.test(t2) && !(await ev(`!!document.querySelector("#track .steps li")`)), `incidents ${before} -> ${after}`);
  await ev(`pos=[28.6139,77.2090];1`);
  // E3 no ambulance free (C1)
  sql("update ambulances set status='busy'");
  await ev(`fl=[0,0,0];advise(0,1);res.cond="SOS emergency";res.sos=1;start(res,5);1`); await sleep(4000);
  const t3 = await text(); s = await ev(`JSON.stringify({net:jr.net,noamb:jr.noamb,s:jr.s})`);
  rec("E3 no ambulance free: phone says call 108 and shows no 'Ambulance assigned' step", /No ambulance is free/.test(t3) && !/Ambulance assigned/.test(t3) && JSON.parse(s).noamb == 1, s);
  const inc3 = await ev(`jr.d.id`); const st3 = (await api("/api/track?id=" + inc3 + "&tk=" + await ev(`jr.d.tk`))).j; rec("E3b server marked the incident no_ambulance and still chose a hospital", st3.status == "no_ambulance" && !!(st3.hospital && st3.hospital.name), st3.status + " / " + (st3.hospital && st3.hospital.name));
  sql("update ambulances set status='available'");
  // E4 hospital-only alert (low severity): no timer, step follows the hospital reply (C2, C5)
  await ev(`fl=[0,0,0];advise(14,0);start(res,0);1`); await sleep(7000);
  s = await ev(`JSON.stringify({type:jr.type,net:jr.net,s:jr.s,sev:res.sev,amb:jr.amb})`); j = JSON.parse(s);
  const inc4 = await ev(`jr.d.id`); const i4 = (await api("/api/track?id=" + inc4 + "&tk=" + await ev(`jr.d.tk`))).j;
  rec("E4 low severity: server requests no ambulance (hospital notified), phone type 2", i4.status == "hospital_notified" && !i4.ambulance && j.type == 2, s + " | server " + i4.status);
  rec("E4b after 7 s with no hospital reply the step is still 0 (no 4-second timer)", j.s == 0, "step " + j.s);
  const hosp = (await api("/v1/hospitals")).j.find(h => h.name == i4.hospital.name); const ht = await staff("+919999000060", "hospital", { hospital_id: hosp.id });
  const pa = (await api("/v1/hospital/prealerts", {}, ht)).j.find(x => x.incident == inc4 && x.status == "pending");
  await api(`/v1/prealerts/${pa.prealert_id}/respond`, { method: "POST", body: { accept: true } }, ht); await sleep(8000);
  s = await ev(`JSON.stringify({s:jr.s})`); rec("E4c after the hospital accepts, the step moves to 'Hospital is ready'", JSON.parse(s).s == 1, s);
  // E5 medium severity requests a BLS-preferred ambulance (C5) and E6 decline keeps the crew (C8)
  await ev(`fl=[0,0,0];advise(9,0);start(res,5);1`); await sleep(4500);
  const inc5 = await ev(`jr.d.id`); const i5 = (await api("/api/track?id=" + inc5 + "&tk=" + await ev(`jr.d.tk`))).j; s = await ev(`JSON.stringify({type:jr.type,s:jr.s,amb:jr.amb})`);
  rec("E5 medium severity: an ambulance is assigned and the phone shows the ambulance steps", i5.status == "assigned" && !!i5.ambulance && JSON.parse(s).type == 1, s + " | " + i5.ambulance.id);
  const h5 = (await api("/v1/hospitals")).j.find(h => h.name == i5.hospital.name); const ht5 = await staff("+919999000061", "hospital", { hospital_id: h5.id });
  const pa5 = (await api("/v1/hospital/prealerts", {}, ht5)).j.find(x => x.incident == inc5 && x.status == "pending");
  sql("update ambulances set status='busy' where status='available'");   // nobody else free
  await api(`/v1/prealerts/${pa5.prealert_id}/respond`, { method: "POST", body: { accept: false } }, ht5); await sleep(8000);
  const i5b = (await api("/api/track?id=" + inc5 + "&tk=" + await ev(`jr.d.tk`))).j; const t6 = await ev(`document.getElementById("mapinfo")?document.getElementById("mapinfo").innerText:""`);
  rec("E6 decline: same ambulance, new hospital, with no other ambulance free", i5b.ambulance.id == i5.ambulance.id && i5b.hospital.name != i5.hospital.name, `${i5.hospital.name} -> ${i5b.hospital.name}; crew ${i5b.ambulance.id}`);
  const nm = await ev(`jr.h`); rec("E6b the phone shows the new hospital", nm == i5b.hospital.name, nm);
  sql("update ambulances set status='available'");
  // E7 no address lookup after refusal and in silent mode (C6)
  await ev(`window.__fetches=[];DECL=1;GEOP=null;pos=[28.62,77.21];geo();1`); await sleep(1500); const g1 = await ev(`window.__fetches.filter(u=>u.includes("/api/geo")).length`);
  await ev(`DECL=0;MODE="silent";GEOP=null;pos=[28.63,77.22];geo();1`); await sleep(1500); const g2 = await ev(`window.__fetches.filter(u=>u.includes("/api/geo")).length`);
  await ev(`MODE="demo";GEOP=null;pos=[28.64,77.23];geo();1`); await sleep(2500); const g3 = await ev(`window.__fetches.filter(u=>u.includes("/api/geo")).length`);
  rec("E7 no position lookup after refusal or in silent mode; lookup still works in demo mode", g1 == 0 && g2 == 0 && g3 >= 1, `lookups ${g1}, ${g2}, ${g3}`);
  // E8 (D-125, C10) an expired queued alert is dropped, remembered and a warning is shown; it is still there after a reload
  await ev(`localStorage.removeItem("sqd");const o={id:"OLD1",ts:new Date(Date.now()-40*60000).toISOString()};Q.push(o);localStorage.sq=JSON.stringify(Q);post(o);1`); await sleep(1500);
  const w1 = await ev(`JSON.stringify({bar:!!document.getElementById("dropbar"),txt:(document.getElementById("dropbar")||{}).textContent,mem:localStorage.sqd,queued:Q.filter(x=>x.id=="OLD1").length})`); const jw = JSON.parse(w1);
  rec("E8 expired queued alert: removed from the queue, remembered, warning shown", jw.bar && /never sent/.test(jw.txt) && /OLD1/.test(jw.mem) && jw.queued == 0, w1);
  await ev(`document.getElementById("dropbar")&&document.getElementById("dropbar").remove();warnDropped();1`); const w2 = await ev(`!!document.getElementById("dropbar")`);
  rec("E8b the warning comes back from storage (as after reopening the app)", w2 === true);
  await ev(`localStorage.removeItem("sqd");1`);
  // E9 (C9) nothing about one patient carries to the next
  await ev(`AV="U";GC=5;fl=[1,1,1];sel=3;show("track");show("check");1`); const c9 = await ev(`JSON.stringify({AV,GC,fl,sel})`);
  rec("E9 a new case clears AVPU, GCS, red flags and the chosen condition", c9 == JSON.stringify({AV:"",GC:0,fl:[0,0,0],sel:null}), c9);
  // E10 (D-126, C14) tracking needs the phone's key; an id alone is refused; the phone's own polling still works
  const idk = await ev(`jr.d.id`), tkk = await ev(`jr.d.tk`);
  const r10a = await fetch(B + "/api/track?id=" + idk), r10b = await fetch(B + "/api/track?id=" + idk + "&tk=" + tkk);
  rec("E10 tracking: id alone refused (403), id with the phone's key accepted", r10a.status == 403 && r10b.status == 200 && /^[0-9a-f]{16,}$/.test(tkk), `${r10a.status} ${r10b.status} keylen ${tkk.length}`);
  // E11 (D-127) erase button: refused while an ambulance job runs, works once the job is over (here a low-severity alert, no ambulance job)
  await ev(`show("track");1`); const act = await ev(`!!document.getElementById("erase")`);
  await ev(`document.getElementById("erase").click();1`); await sleep(400); await ev(`document.getElementById("erase").click();1`); await sleep(2500);
  const t11a = await text(); rec("E11a erase button during a running ambulance job: asks twice, server refuses, phone explains", act && /still running/.test(t11a), t11a.slice(0, 120).replace(/\n/g, " "));
  await ev(`fl=[0,0,0];advise(14,0);start(res,0);1`); await sleep(6000); await ev(`show("track");1`);
  const id11 = await ev(`jr.d.id`); await ev(`document.getElementById("erase").click();1`); await sleep(400); await ev(`document.getElementById("erase").click();1`); await sleep(2500);
  const t11b = await text(), row = sql(`select address, payload from incidents where id='${id11}'`);
  rec("E11b erase button after a low-severity alert: server record scrubbed, phone confirms, button gone", /deleted from the server/.test(t11b) && !(await ev(`!!document.getElementById("erase")`)) && /scrubbed/.test(row) && !/Delhi|contacts/.test(row), row.slice(0, 140));
  const fails = out.filter(x => !x.ok).length; console.log(`\n${out.length} checks, ${fails} failed`);
  require("fs").writeFileSync(process.env.OUT, JSON.stringify(out, null, 1)); process.exit(fails ? 1 : 0);
})().catch(e => { console.log("ERROR", e.message); process.exit(2) });
