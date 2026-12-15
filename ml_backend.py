"""
SANJEEVANI - REAL ML FILE (XGBoost, learns from the measurements in data/patient_records.csv)

WHY THIS VERSION: in the CSV, severity_level follows 100% from chief_complaint, so a model that sees the complaint just
memorises a lookup table (100% score, nothing learned). Here the models see ONLY the patient's measurements
(age, consciousness, heart rate, blood pressure, SpO2, temperature, respiratory rate) - never the complaint or any label column.
They predict: severity, needs_icu, needs_ventilator, ambulance_type (ALS/BLS). Scores are therefore real, with real mistakes.

  pip3 install xgboost scikit-learn pandas joblib matplotlib
  python3 ml_backend.py train      # train + evaluate + charts in reports/ + phone export   (default)
  python3 ml_backend.py predict    # demo predictions
server.py does `import ml_backend` and calls predict(); importing this file never trains anything.
"""
import csv, json, os, sys, functools, statistics as st
import numpy as np, pandas as pd, joblib

NAMES=["Heart Attack","Stroke","Severe Road Accident","Major Burns","Severe Breathing Difficulty","Poisoning","Seizure with High Fever","Deep Cut Heavy Bleeding","Pregnancy Complication","Compound Fracture","Moderate Breathing Difficulty","Diabetic Emergency","Minor Accident Sprain","Fever Flu","Minor Cuts Bruises"]  # same order as C[] in the app
LV=["low","medium","high","critical"]; CS={"Alert":0,"Verbal":1,"Pain":2,"Unresponsive":3}
VIT=["age","heart_rate","systolic_bp","spo2","temperature_c","respiratory_rate"]
FEATURES=["age","cs","heart_rate","systolic_bp","spo2","temperature_c","respiratory_rate"]    # the ONLY inputs (no complaint, no labels)
SEV_W=np.array([1,1,1.5,2])          # a missed critical patient costs more than an over-warning
DATA,MODEL_FILE,PHONE_FILE,OUT="data/patient_records.csv","triage_models.joblib","triage_model.js","reports"

# ------------------------------------------------------------ 1. DATA
def load_data():
    D=pd.read_csv(DATA); D["cs"]=D.consciousness_level.map(CS); return D
def targets(D):
    """name -> (encoded labels, class names). All come straight from your CSV columns."""
    amb=sorted(D.ambulance_type_required.unique())
    return {"severity":(D.severity_level.map({l:i for i,l in enumerate(LV)}).values,LV),
            "needs_icu":(D.needs_icu.values,["no","yes"]),"needs_ventilator":(D.needs_ventilator.values,["no","yes"]),
            "ambulance_type":(D.ambulance_type_required.map({a:i for i,a in enumerate(amb)}).values,amb)}

# ------------------------------------------------------------ 2. MODEL
def make_model(k):
    try: import xgboost as xgb
    except ImportError:
        if not getattr(make_model,"warned",0): print("\n!! xgboost is not installed -> using scikit-learn gradient boosting for this run (pip3 install xgboost)\n"); make_model.warned=1
        from sklearn.ensemble import GradientBoostingClassifier
        return GradientBoostingClassifier(n_estimators=100,learning_rate=0.1,max_depth=3,subsample=0.8,random_state=1)
    return xgb.XGBClassifier(eval_metric="mlogloss" if k>2 else "logloss",n_estimators=200,learning_rate=0.05,max_depth=3,min_child_weight=3,
                             subsample=0.8,colsample_bytree=0.9,reg_lambda=2.0,random_state=1,n_jobs=-1)   # objective is chosen automatically
def is_xgb(m): return type(m).__name__=="XGBClassifier"
def weights(name,y):
    from sklearn.utils.class_weight import compute_sample_weight
    return SEV_W[y] if name=="severity" else compute_sample_weight("balanced",y)
def fit(m,name,X,y,Xev=None,yev=None):
    if is_xgb(m) and Xev is not None: m.fit(X,y,sample_weight=weights(name,y),eval_set=[(X,y),(Xev,yev)],verbose=False)   # eval_set -> learning curve
    else: m.fit(X,y,sample_weight=weights(name,y))
    return m

# ------------------------------------------------------------ 5. METRICS
def score(y,p,names,title):
    from sklearn.metrics import precision_recall_fscore_support as prf, confusion_matrix
    L=list(range(len(names))); pr,rc,f1,sp=prf(y,p,labels=L,zero_division=0)
    avg=lambda a:dict(zip(["precision","recall","f1"],[round(float(x),4) for x in prf(y,p,average=a,zero_division=0)[:3]]))
    return dict(title=title,classes=names,accuracy=round(float((y==p).mean()),4),macro=avg("macro"),weighted=avg("weighted"),
        per_class=[dict(label=names[i],precision=round(float(pr[i]),4),recall=round(float(rc[i]),4),f1=round(float(f1[i]),4),support=int(sp[i])) for i in L],
        matrix=confusion_matrix(y,p,labels=L).tolist())
def show(r):
    print("\n"+"="*74+"\n"+r["title"]+"\n"+"="*74)
    print("Accuracy : %.2f%%"%(100*r["accuracy"]))
    for k in("macro","weighted"): print("%-12s: precision %.2f%%  recall %.2f%%  F1 %.2f%%"%(k.title()+" avg",*(100*r[k][m] for m in("precision","recall","f1"))))
    print("\n"+pd.DataFrame(r["per_class"]).set_index("label").to_string(float_format=lambda v:"%.3f"%v))
    print("\nConfusion matrix (rows = actual, columns = predicted)")
    print(pd.DataFrame(r["matrix"],index=["actual "+c for c in r["classes"]],columns=["pred "+c for c in r["classes"]]).to_string())
def triage_errors(M):
    """Clinical view of the severity matrix: under-triage (a sicker patient called less sick) is the dangerous error."""
    M=np.array(M); n=M.sum(); under=np.tril(M,-1).sum(); over=np.triu(M,1).sum()
    return dict(under_triage=round(float(under/n),4),over_triage=round(float(over/n),4),
                serious_missed_as_mild=round(float(M[2:,:2].sum()/M[2:].sum()),4),critical_called_lower=round(float(M[3,:3].sum()/M[3].sum()),4))

# ------------------------------------------------------------ 6. CHARTS (matplotlib only)
def charts(D,models,R,tests,curve):
    try:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    except ImportError: print("\n(pip3 install matplotlib to get the charts)"); return
    from sklearn.metrics import roc_curve, auc
    from sklearn.preprocessing import label_binarize
    os.makedirs(OUT,exist_ok=True); save=lambda n:(plt.tight_layout(),plt.savefig(f"{OUT}/{n}.png",dpi=150),plt.close())
    sev=R["severity"]; col=["#6aa84f","#f1c232","#e69138","#cc0000"]
    # 1 class balance
    plt.figure(figsize=(5,3.6)); c=D.severity_level.value_counts().reindex(LV); plt.bar(LV,c.values,color=col); [plt.text(i,v,str(v),ha="center",va="bottom") for i,v in enumerate(c.values)]
    plt.title("Severity classes in the dataset"); plt.ylabel("patients"); save("1_class_distribution")
    # 2 vitals by severity (the real signal the model learns from)
    fig,ax=plt.subplots(2,3,figsize=(11,6))
    for a,v in zip(ax.flat,VIT):
        b=a.boxplot([D[D.severity_level==l][v] for l in LV],tick_labels=LV,patch_artist=True,showfliers=False)   # 2026-11-27: 'labels' was removed in matplotlib 3.11 (renamed tick_labels in 3.9)
        [p.set_facecolor(cc) for p,cc in zip(b["boxes"],col)]; a.set_title(v)
    fig.suptitle("Vitals by severity level"); save("2_vitals_by_severity")
    # 3 confusion matrices of all four predictions (counts)
    fig,ax=plt.subplots(2,2,figsize=(10,8.4))
    for a,(n,r) in zip(ax.flat,R.items()):
        M=np.array(r["matrix"]); k=len(r["classes"]); a.imshow(M,cmap="Blues"); a.set_title(f'{n}  (accuracy {100*r["accuracy"]:.1f}%)',fontsize=10)
        a.set_xticks(range(k),r["classes"]); a.set_yticks(range(k),r["classes"]); a.set_xlabel("Predicted"); a.set_ylabel("Actual")
        [a.text(q,p,M[p,q],ha="center",va="center",color="white" if M[p,q]>M.max()/2 else "black") for p in range(k) for q in range(k)]
    save("3_confusion_matrices")
    # 4 severity matrix as percentages (= recall per class)
    plt.figure(figsize=(5.6,4.8)); M=np.array(sev["matrix"]); N=M/M.sum(1,keepdims=True); plt.imshow(N,cmap="Blues",vmin=0,vmax=1)
    plt.xticks(range(4),LV); plt.yticks(range(4),LV); plt.xlabel("Predicted"); plt.ylabel("Actual"); plt.title("Severity: confusion matrix (row %)")
    [plt.text(q,p,f"{100*N[p,q]:.0f}%",ha="center",va="center",color="white" if N[p,q]>.5 else "black") for p in range(4) for q in range(4)]; save("4_severity_confusion_percent")
    # 5 precision / recall / F1 per severity class
    plt.figure(figsize=(7,4)); x=np.arange(4)
    for i,k in enumerate(["precision","recall","f1"]): plt.bar(x+(i-1)*.27,[p[k] for p in sev["per_class"]],.27,label=k)
    plt.xticks(x,LV); plt.ylim(0,1.1); plt.legend(loc="lower right"); plt.title("Severity: precision, recall and F1 per class (test set)"); save("5_precision_recall_f1")
    # 6 feature importance
    plt.figure(figsize=(6,3.8)); pd.Series(models["severity"].feature_importances_,index=FEATURES).sort_values().plot.barh(color="#0b6b62"); plt.title("Severity: which measurements matter"); save("6_feature_importance")
    # 7 ROC one-vs-rest
    Xte,yte=tests["severity"]; P=models["severity"].predict_proba(Xte); Yb=label_binarize(yte,classes=range(4)); plt.figure(figsize=(5.4,4.4))
    for i in range(4): f,t,_=roc_curve(Yb[:,i],P[:,i]); plt.plot(f,t,color=col[i],label=f"{LV[i]} (AUC {auc(f,t):.3f})")
    plt.plot([0,1],[0,1],"k--",lw=.8); plt.xlabel("False positive rate"); plt.ylabel("True positive rate"); plt.legend(loc="lower right"); plt.title("Severity: ROC curves (one vs rest)"); save("7_roc_curves")
    # 8 learning curve
    plt.figure(figsize=(5.6,3.8)); plt.plot(curve[0],label="train"); plt.plot(curve[1],label="test"); plt.xlabel("boosting round"); plt.ylabel("log-loss"); plt.legend(); plt.title("Severity: learning curve"); save("8_learning_curve")
    print(f"\nCharts saved in {OUT}/ : "+", ".join(sorted(f for f in os.listdir(OUT) if f.endswith(".png"))))

# ------------------------------------------------------------ 7. PHONE EXPORT (XGBoost severity trees -> JSON, works offline in index.html)
def export_for_phone(m,D):
    import xgboost as xgb
    def flat(n):
        nodes={}
        def walk(x):
            nodes[x["nodeid"]]=x; [walk(c) for c in x.get("children",[])]
        walk(n); N=max(nodes)+1; T={"f":[-2]*N,"t":[0]*N,"l":[-1]*N,"r":[-1]*N,"v":[0]*N}
        for i,x in nodes.items():
            if "leaf" in x: T["v"][i]=round(float(x["leaf"]),5)
            else: T["f"][i]=int(x["split"][1:]); T["t"][i]=float(x["split_condition"]); T["l"][i]=x["yes"]; T["r"][i]=x["no"]
        return T
    b=m.get_booster(); d=[flat(json.loads(t)) for t in b.get_dump(dump_format="json")]; K=4; stages=[d[i:i+K] for i in range(0,len(d),K)]
    def tsum(x):
        s=np.zeros(K)
        for g in stages:
            for c,T in enumerate(g):
                n=0
                while T["l"][n]>=0: n=T["l"][n] if np.float32(x[T["f"][n]])<T["t"][n] else T["r"][n]   # 2026-11-27: XGBoost (and the app, via Math.fround) compare in float32; float64 sent values such as 38.4 down the wrong branch
                s[c]+=T["v"][n]
        return s
    X=D[FEATURES].values.astype(float); init=(b.predict(xgb.DMatrix(X[:1]),output_margin=True)[0]-tsum(X[0])).tolist()
    pred=m.predict(X[:300]); assert all((np.array(init)+tsum(x)).argmax()==p for x,p in zip(X[:300],pred)),"phone export mismatch"
    med=D.groupby("chief_complaint")[VIT].median().reindex(NAMES).round(1).values.tolist()    # typical vitals per complaint (the phone has no sensors)
    open(PHONE_FILE,"w").write("const MODEL="+json.dumps({"nc":1,"med":med,"lr":1,"lt":1,"init":init,"trees":stages},separators=(",",":"))+";"); print("phone model exported ->",PHONE_FILE)

# ------------------------------------------------------------ TRAIN = the whole standard process
def train():
    from sklearn.model_selection import train_test_split, StratifiedKFold, cross_validate
    D=load_data(); X=D[FEATURES].values.astype(float); T=targets(D)
    print(f"Dataset: {len(D)} patients | inputs: {', '.join(FEATURES)}\n(complaint and all label columns are NOT given to the models)")
    idx_tr,idx_te=train_test_split(np.arange(len(D)),test_size=.2,stratify=T["severity"][0],random_state=1)   # 2. 80/20 stratified split
    models,R,tests,cvs,curve={},{},{},{},None
    for name,(y,cls) in T.items():
        k=len(cls); cv=cross_validate(make_model(k),X[idx_tr],y[idx_tr],cv=StratifiedKFold(5,shuffle=True,random_state=1),    # 3. 5-fold CV on the training part
            scoring=["accuracy","precision_macro","recall_macro","f1_macro"])
        cvs[name]={m:[round(float(cv["test_"+m].mean()),4),round(float(cv["test_"+m].std()),4)] for m in("accuracy","precision_macro","recall_macro","f1_macro")}
        m=fit(make_model(k),name,X[idx_tr],y[idx_tr],X[idx_te],y[idx_te])                                                 # 4. train
        algo="XGBoost" if is_xgb(m) else "Gradient boosting (scikit-learn)"
        R[name]=score(y[idx_te],m.predict(X[idx_te]),cls,f"{name.upper()} | {algo} | {len(idx_te)} unseen patients"); models[name]=m; tests[name]=(X[idx_te],y[idx_te])
        print(f"\n[{name}] 5-fold CV on training part: accuracy %.3f +/- %.3f | macro F1 %.3f +/- %.3f"%(*cvs[name]["accuracy"],*cvs[name]["f1_macro"]))
        if name=="severity":
            if is_xgb(m): e=m.evals_result(); curve=(e["validation_0"]["mlogloss"],e["validation_1"]["mlogloss"])
            else:
                from sklearn.metrics import log_loss
                curve=([log_loss(y[idx_tr],p,labels=range(4)) for p in m.staged_predict_proba(X[idx_tr])],[log_loss(y[idx_te],p,labels=range(4)) for p in m.staged_predict_proba(X[idx_te])])
    [show(r) for r in R.values()]                                                                                          # 5. metrics
    te=triage_errors(R["severity"]["matrix"])
    print("\n"+"="*74+"\nSEVERITY - clinical safety view\n"+"="*74)
    print("Under-triage (patient called LESS sick than reality): %.1f%% | over-triage: %.1f%%"%(100*te["under_triage"],100*te["over_triage"]))
    print("High/critical patients labelled low/medium: %.1f%% | critical patients labelled lower: %.1f%%"%(100*te["serious_missed_as_mild"],100*te["critical_called_lower"]))
    print("\nSUMMARY (test set)\n"+pd.DataFrame({n:{"accuracy":r["accuracy"],"precision":r["macro"]["precision"],"recall":r["macro"]["recall"],"F1":r["macro"]["f1"]} for n,r in R.items()}).T.to_string(float_format=lambda v:"%.3f"%v))
    charts(D,models,R,tests,curve)                                                                                          # 6. charts
    os.makedirs(OUT,exist_ok=True)
    json.dump(dict(algorithm=algo,inputs=FEATURES,n_train=len(idx_tr),n_test=len(idx_te),cross_validation=cvs,severity_safety=te,results=R),open(f"{OUT}/metrics.json","w"),indent=1)
    final={n:fit(make_model(len(c)),n,X,y) for n,(y,c) in T.items()}                                                       # 7. final models on all rows
    joblib.dump(dict(models=final,classes={n:c for n,(y,c) in T.items()},features=FEATURES),MODEL_FILE); print(f"\nfinal models (trained on all rows) saved -> {MODEL_FILE}")
    if is_xgb(final["severity"]): export_for_phone(final["severity"],D)
    else: print("(phone export skipped: it needs XGBoost, so triage_model.js was not changed)")

# ------------------------------------------------------------ 8. PREDICT (used by server.py)
@functools.lru_cache(None)
def _ref():
    rows=list(csv.DictReader(open(DATA))); g=lambda f:[f(r) for r in rows]
    allmed=[st.median(float(r[c]) for r in rows) for c in VIT]
    med={n:[st.median(float(r[c]) for r in rows if r["chief_complaint"]==n) for c in VIT] for n in NAMES}
    spec={n:st.mode([r["required_specialty"] for r in rows if r["chief_complaint"]==n]) for n in NAMES}   # specialty follows the complaint in your CSV
    return allmed,med,spec
@functools.lru_cache(None)
def _bundle(): return joblib.load(MODEL_FILE)
def predict(complaint=None,age=None,consciousness="Alert",hr=None,sbp=None,spo2=None,temp=None,rr=None,
            breathing_trouble=False,unresponsive=False,heavy_bleeding=False):
    """Predicts from MEASUREMENTS. Any vital you do not give is filled with typical values (for the complaint if given) and listed in 'imputed'."""
    allmed,med,spec=_ref(); k=None if complaint is None else (complaint if isinstance(complaint,int) else NAMES.index(complaint))
    base=med[NAMES[k]] if k is not None else allmed; names=["age","hr","sbp","spo2","temp","rr"]
    given=[age,hr,sbp,spo2,temp,rr]; v=[a if a is not None else b for a,b in zip(given,base)]; cs=CS.get(consciousness,0)
    if breathing_trouble: v[3]=min(v[3],88); v[5]=max(v[5],28)
    if unresponsive: cs=3
    if heavy_bleeding: v[2]=min(v[2],85); v[1]=max(v[1],120)
    x=np.array([[v[0],cs,v[1],v[2],v[3],v[4],v[5]]]); B=_bundle(); out={"inputs":dict(zip(FEATURES,[float(q) for q in x[0]])),"imputed":[n for n,a in zip(names,given) if a is None]}
    for n,m in B["models"].items():
        p=m.predict_proba(x)[0]; i=int(p.argmax()); c=B["classes"][n]
        out[n]={"prediction":c[i],"confidence":round(float(p[i]),3),"probabilities":{l:round(float(q),3) for l,q in zip(c,p)}}
    out["severity_level"]=out["severity"]["prediction"]; out["required_specialty"]=spec[NAMES[k]] if k is not None else None
    return out

if __name__=="__main__":
    if (sys.argv[1] if len(sys.argv)>1 else "train")=="predict":
        for d in [dict(age=63,hr=138,sbp=88,spo2=84,temp=38.9,rr=33,consciousness="Unresponsive"),dict(age=25,hr=82,sbp=118,spo2=97,temp=37.0,rr=16),dict(complaint="Stroke",age=65,unresponsive=True)]:
            r=predict(**d); print(d,"\n  ->",{k:r[k] if k in("severity_level","required_specialty","imputed") else (r[k]["prediction"],r[k]["confidence"]) for k in("severity_level","needs_icu","needs_ventilator","ambulance_type","required_specialty","imputed")})
    else: train()
