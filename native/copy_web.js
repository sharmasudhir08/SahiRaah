// Copies the web app (unchanged) into native/www and injects the server address, so the packaged app can reach /api/*.
// Usage: set SAHIRAAH_API=https://your-server.example (no trailing slash), then: node copy_web.js
const fs = require("fs"), path = require("path");
const root = path.join(__dirname, ".."), www = path.join(__dirname, "www");
const api = (process.env.SAHIRAAH_API || "").replace(/\/$/, "");
if (!api) console.warn("WARNING: SAHIRAAH_API is not set; the packaged app will run offline/demo only (no server).");
fs.rmSync(www, { recursive: true, force: true }); fs.mkdirSync(www, { recursive: true });
for (const f of ["index.html", "sw.js", "manifest.json", "triage_model.js", "triage_model_v3.js"]) fs.copyFileSync(path.join(root, f), path.join(www, f));
fs.writeFileSync(path.join(www, "native_config.js"), `try{if(${JSON.stringify(api)})localStorage.setItem("api",${JSON.stringify(api)})}catch(e){}\n`);
let h = fs.readFileSync(path.join(www, "index.html"), "utf8");
if (!h.includes("native_config.js")) h = h.replace("<body", '<script src="native_config.js"></script>\n<body');
fs.writeFileSync(path.join(www, "index.html"), h);
console.log("web app copied to", www, "| server:", api || "(none)");
