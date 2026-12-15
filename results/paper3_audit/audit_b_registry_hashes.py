import json, hashlib, os
REG="models/registry/v3_final_20261203-191053"
mf=json.load(open(f"{REG}/MANIFEST.json"))["sha256"]; bad=[]; miss=[]
for k,v in mf.items():
    p=f"{REG}/{k}"
    if not os.path.exists(p): miss.append(k); continue
    h=hashlib.sha256(open(p,"rb").read()).hexdigest()
    if h!=v: bad.append(k)
print("registry files",len(mf),"missing",miss,"hash mismatches",bad)
# model file served to the phone: hash of triage_model_v3.js vs a re-export is not possible without writing; report size
print("triage_model_v3.js MB", round(os.path.getsize("triage_model_v3.js")/1e6,2))
