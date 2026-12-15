// Part B: for each of the app's 15 conditions, where the model raises the rule-based severity to "high" (p >= 0.0149), over ages 0-99 and female 0/1.
// Run: node results/paper3_threshold_check/app_conditions.js
const fs = require("fs"), path = require("path"), root = path.join(__dirname, "..", "..");
const { MODEL3, yeshuaP } = require(path.join(root, "triage_model_v3.js"));
const h = fs.readFileSync(path.join(root, "index.html"), "utf8");
const C = eval(h.slice(h.indexOf("const C=[") + 8, h.indexOf("];", h.indexOf("const C=[")) + 1));
const A2G = eval(h.slice(h.indexOf("const A2G=") + 10, h.indexOf("]", h.indexOf("const A2G=")) + 1));
const risk = (k, age, sexes) => sexes.reduce((s, f) => { const x = new Array(MODEL3.feats.length).fill(0); x[0] = age; x[1] = f; x[MODEL3.feats.indexOf("cc_" + A2G[k])] = 1; return s + yeshuaP(x); }, 0) / sexes.length;
const rows = C.map((c, k) => {
  const ages = []; for (let a = 0; a <= 99; a++) if (risk(k, a, [0]) >= 0.0149 || risk(k, a, [1]) >= 0.0149) ages.push(a);
  return { condition: c[0], rule: c[3], group: A2G[k], p_default: +risk(k, 40, [0, 1]).toFixed(4), ages_flagged: ages.length, min_age: ages[0] ?? null, child_ages_flagged: ages.filter(a => a <= 10).length,
           can_change: ["low", "medium"].includes(c[3]) && ages.length > 0 };
});
fs.writeFileSync(path.join(__dirname, "app_conditions_recomputed.json"), JSON.stringify(rows, null, 1));
for (const r of rows) console.log(r.condition.padEnd(26), r.rule.padEnd(8), r.group.padEnd(20), r.p_default, "ages>=5%:", r.ages_flagged, "from", r.min_age, "child", r.child_ages_flagged, r.can_change ? "CHANGES" : "");
