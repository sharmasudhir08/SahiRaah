// Parity: the phone's JavaScript must reproduce the Python FinalModel.proba (crit_call). Run: node validation/test_phone_parity.js
const {yeshuaP}=require("../triage_model_v3.js"),fs=require("fs");
const P=JSON.parse(fs.readFileSync(__dirname+"/../triage_model_v3_parity.json","utf8"));
let mx=0,bad=0;P.X.forEach((x,i)=>{const d=Math.abs(yeshuaP(x)-P.p[i]);mx=Math.max(mx,d);if(d>1e-9)bad++});
console.log(`cases=${P.X.length} max|JS-Python|=${mx.toExponential(2)} cases>1e-9: ${bad}`);
process.exit(bad?1:0);
