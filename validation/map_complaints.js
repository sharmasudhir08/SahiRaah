// Maps complaint texts (NHAMCS reason-for-visit labels, KTAS chief complaints) to Sanjeevani's 15 conditions
// with the app's OWN deployed text pipeline from index.html (TF-IDF accept/ask rule, then keyword fallback). Decision D-27.
// Run: node validation/map_complaints.js   -> validation/results/v3/complaint_mapping.json
const fs=require("fs"),vm=require("vm"),s=fs.readFileSync("index.html","utf8");
const a=s.indexOf("const CORP="),b=s.indexOf("// ---- end TF-IDF"),k=s.indexOf("const KW=["),ke=s.indexOf("\nlet RT",k),ctx={};vm.createContext(ctx);
vm.runInContext(s.slice(a,b)+"\n"+s.slice(k,ke)+";this.tfidf=tfidf;this.KW=KW",ctx);
const map=q=>{let[k2,c,m]=ctx.tfidf(q),how="tfidf";if(c>=.25&&m>=.04){}else if(c>=.12&&m>=.03)how="tfidf_ask";else{k2=ctx.KW.findIndex(x=>x.test(q));how="keyword"}if(k2<0){k2=15;how="none"}return{k:k2,how,c:Math.round(c*1e3)/1e3}};
const T=JSON.parse(fs.readFileSync("validation/results/v3/_complaint_texts.json","utf8")),out={rfv:{},ktas:{}};
for(const[code,txt]of Object.entries(T.rfv))out.rfv[code]={text:txt,...map(txt)};
for(const txt of T.ktas)out.ktas[txt]=map(txt);
fs.writeFileSync("validation/results/v3/complaint_mapping.json",JSON.stringify(out,null,1));
const cnt=o=>Object.values(o).reduce((m,x)=>(m[x.k]=(m[x.k]||0)+1,m),{});
console.log("RFV codes per condition:",JSON.stringify(cnt(out.rfv)));console.log("KTAS strings per condition:",JSON.stringify(cnt(out.ktas)));
