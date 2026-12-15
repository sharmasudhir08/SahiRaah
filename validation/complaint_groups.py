"""
Complaint grouping for v3 (decision D-27). ONE rule set applied identically to:
  - NHAMCS reason-for-visit labels (RFV1 text from the Stata value labels)
  - KTAS free-text chief complaints (English clinical shorthand)
  - the 15 Sanjeevani app conditions (fixed table APP2GROUP), so a v3 model can run in the app later.
Rules are ordered; the first match wins. Run this file to print the coverage audit.
"""
import re

GROUPS = ["poisoning", "burns", "trauma_injury", "seizure", "altered_consciousness", "neuro_deficit", "chest_cardiac",
          "respiratory", "gi_bleeding", "obstetric_gyn", "other_bleeding", "headache_dizziness", "abdominal_gi",
          "diabetes_metabolic", "psychiatric", "fever_infection", "urinary_renal", "skin_allergy", "eye_ent_dental",
          "musculoskeletal", "other"]

RULES = [
    ("poisoning", r"poison|overdose|intoxicat|ingest|toxic|alcohol|drug (abuse|use|dependence)|substance|envenom|snake ?bite"),
    ("burns", r"\bburns?\b(?! ?sensation)|\bburned\b|scald"),
    ("trauma_injury", r"injur|trauma|accident|fracture|\bfx\b|lacerat|\blac\b|lac\.|wound|\bcuts?\b|\bbites?\b|\bfall|contusion|bruis|sprain|strain|dislocat|abrasion|motor vehicle|\bmva\b|\bta\b|assault|violence|gunshot|stab|foreign body|crush|amputat"),
    ("seizure", r"seiz|sezure|convuls|epilep|\bfits?\b"),
    ("altered_consciousness", r"unconscious|mental (change|status)|altered|mentality|confus|disorient|loss of consciousness|\bloc\b|syncope|faint|\bcoma\b|letharg|unrespons|stupor|amnesia|drows"),
    ("neuro_deficit", r"paraly|hemipleg|hemipare|dysarthria|aphasia|speech|facial palsy|palsy|numbness|tingling|motor weakness|side weakness|weakness \(neurolog|stroke|cva\b|tia\b|ataxia|gait|cerebrovascular|motor function|involuntary movement"),
    ("chest_cardiac", r"chest|angina|palpitat|heart|cardiac|arrhythm|tachycard|bradycard|cardiac arrest|\bcpr\b|blood pressure|hypotens|hypertens"),
    ("respiratory", r"dyspnea|dyspnoea|short(ness)? of breath|\bsob\b|breath|wheez|asthma|respirat|hyperventil|apnea|choking|stridor|sputum"),
    ("gi_bleeding", r"hematemesis|haematemesis|melena|melaena|hematochezia|rectal bleed|blood in (stool|vomit)|vomiting blood|gastrointestinal (bleed|hemorr)|\bgi bleed"),
    ("obstetric_gyn", r"pregnan|labou?r\b|vaginal|antenatal|prenatal|postpartum|miscarr|abortion|gyn|menstru|pelvic|ovar|uter"),
    ("other_bleeding", r"bleed|hemorrhag|haemorrhag|epistaxis|nosebleed|hemoptysis"),
    ("headache_dizziness", r"headache|\bh-?headache|\bha\b|migraine|dizz|\bdz\b|vertigo|lightheaded|light-headed"),
    ("abdominal_gi", r"\babd\b|abd\.|abdom|stomach|epigastr|flank|\bruq\b|\brlq\b|\bluq\b|\bllq\b|nausea|vomit|diarrh|constipat|gastro|distension|bowel|\banal\b|rectal|hernia|jaundice|ascites|periumbil|구토|설사"),
    ("diabetes_metabolic", r"diabet|glucose|sugar|hypoglyc|hyperglyc|dehydrat|electrolyte"),
    ("psychiatric", r"anxi|depress|suicid|psych|hallucin|agitat|behavio|insomnia|panic|homicid|mental (health|disorder|illness)"),
    ("fever_infection", r"fever|febrile|chill|infect|sepsis|\bflu\b|influenza|\bcold\b|cough|sore ?throat|throat|\buri\b|sinus|covid|viral|f/c"),
    ("urinary_renal", r"urin|dysuria|hematuria|voiding|kidney|renal|bladder|testic|scrot|penile|prostat"),
    ("skin_allergy", r"rash|urticar|itch|allerg|\bskin\b|hives|lesion|피부|abscess|cellulitis|swelling|edema|oedema"),
    ("eye_ent_dental", r"\beyes?\b|ocular|vision|visual|\bears?\b|earache|otalgia|hearing|\bnose\b|nasal|dental|tooth|teeth|\bgum|mouth|jaw|tongue"),
    ("musculoskeletal", r"back pain|backache|low back|\brib\b|neck pain|\blbp\b|\bleg\b|\barm\b|joint|knee|shoulder|\bhip\b|ankle|wrist|elbow|\bfoot\b|\bhand\b|finger|myalgia|muscle|cramp|spasm|limb|extremit"),
]
_C = [(g, re.compile(p, re.I)) for g, p in RULES]

def group_of(text):
    t = str(text or "")
    for g, rx in _C:
        if rx.search(t): return g
    return "other"

# the 15 app conditions (ml_backend.NAMES order) -> group
APP2GROUP = {"Heart Attack": "chest_cardiac", "Stroke": "neuro_deficit", "Severe Road Accident": "trauma_injury", "Major Burns": "burns",
             "Severe Breathing Difficulty": "respiratory", "Poisoning": "poisoning", "Seizure with High Fever": "seizure",
             "Deep Cut Heavy Bleeding": "trauma_injury", "Pregnancy Complication": "obstetric_gyn", "Compound Fracture": "trauma_injury",
             "Moderate Breathing Difficulty": "respiratory", "Diabetic Emergency": "diabetes_metabolic", "Minor Accident Sprain": "trauma_injury",
             "Fever Flu": "fever_infection", "Minor Cuts Bruises": "trauma_injury"}

if __name__ == "__main__":   # coverage audit
    import json, collections, glob, os, pandas as pd
    T = json.load(open("validation/results/v3/_complaint_texts.json", encoding="utf-8"))
    rfv = {int(k): v for k, v in T["rfv"].items()}
    cnt = collections.Counter()
    for f in sorted(glob.glob("data/NHAMCS-ED/extracted/*.dta")):
        d = pd.read_stata(f, columns=["RFV1", "IMMEDR"], convert_categoricals=False); d = d[d.IMMEDR.between(1, 5)]
        cnt.update(d.RFV1.astype(int).tolist())
    vis = collections.Counter(); ex = collections.defaultdict(list)
    for code, n in cnt.items():
        g = group_of(rfv.get(code, "")); vis[g] += n
        if len(ex[g]) < 6 and code in rfv: ex[g].append(rfv[code])
    tot = sum(vis.values()); print(f"NHAMCS visits by complaint group (n={tot:,}):")
    for g in GROUPS: print(f"  {g:22s} {vis[g]:7,} ({vis[g] / tot:5.1%})  e.g. {ex[g][:4]}")
    k = pd.read_excel("data/KTAS triage dataset/pone.0216972.s001.xlsx")["Chief_complain"].astype(str)
    kg = k.map(group_of).value_counts(); print(f"\nKTAS visits by group (n={len(k)}):"); print(kg.to_string())
    print("\nKTAS 'other' examples:", k[k.map(group_of) == "other"].str.lower().value_counts().head(25).to_dict())
    print("\nNHAMCS top 'other' RFV texts:", [(rfv.get(c), n) for c, n in cnt.most_common() if group_of(rfv.get(c, "")) == "other"][:25])
