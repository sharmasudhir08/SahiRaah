"""Enter a patient's data and see whether the case is critical.  Research prototype - NOT for clinical use.

Run (PowerShell, from the project folder):
    .\\.venv\\Scripts\\python.exe product_v4\\check_patient.py                  # asks you question by question (press Enter to skip any)
    .\\.venv\\Scripts\\python.exe product_v4\\check_patient.py --age 63 --avpu U --hr 138 --sbp 88 --spo2 84 --rr 33 --temp 38.9

How the answer is made (two parts, the stricter wins):
  1. Model: the deployed v1 XGBoost (age, consciousness, pulse, BP, SpO2, temperature, breathing rate). It was trained on SYNTHETIC data and fails on real
     external data (D-ledger, CLAUDE.md), so treat it as a demo until the v3 model is trained and swapped in (product plan A2).
  2. Safety rules (v4, D-81): AVPU / GCS / red-flag vitals can only RAISE severity. Thresholds are provisional and need clinician confirmation.
Nothing is trained or saved by this script."""
import os, sys, argparse
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "product", "backend", "app"))
os.chdir(ROOT)
import triage_rules as TR                      # noqa: E402
import ml_backend as ml                        # noqa: E402

AVPU_TO_CS = {"A": "Alert", "V": "Verbal", "P": "Pain", "U": "Unresponsive"}
FIELDS = [("age", "Age (years)", float), ("avpu", "Consciousness AVPU  A=alert V=voice P=pain U=unresponsive", str), ("gcs", "GCS total (3-15)", float),
          ("hr", "Pulse (beats/min)", float), ("sbp", "Systolic BP (mmHg)", float), ("rr", "Breaths per minute", float), ("spo2", "SpO2 (%)", float), ("temp", "Temperature (C)", float)]


def ask(label, cast):
    while True:
        s = input(f"  {label}: ").strip()
        if not s: return None
        try: return cast(s)
        except ValueError: print("    please type a number (or press Enter to skip)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k, _, _ in FIELDS: ap.add_argument(f"--{k}")
    a = vars(ap.parse_args())
    if not any(v is not None for v in a.values()):
        print("Enter what you know (press Enter to skip a question):")
        a = {k: ask(lbl, c) for k, lbl, c in FIELDS}
    body = {k: v for k, v in a.items() if v not in (None, "")}
    try: rule = TR.assess(body, current_sev="low")
    except TR.AssessmentError as e: sys.exit(f"Problem with the data: {e}")
    cs = AVPU_TO_CS.get(rule["avpu"] or "A", "Alert")
    m = ml.predict(age=rule["age"], consciousness=cs, hr=rule["vitals"].get("hr"), sbp=rule["vitals"].get("sbp"), spo2=rule["vitals"].get("spo2"),
                   temp=rule["vitals"].get("temp"), rr=rule["vitals"].get("rr"))
    model_sev = m["severity_level"]; final = TR.worse(model_sev, rule["floor"]) if rule["floor"] else model_sev
    print("\n" + "=" * 60)
    print(f"  RESULT: {'CRITICAL' if final == 'critical' else final.upper()}   ({'critical' if final == 'critical' else 'not critical'})")
    print("=" * 60)
    print(f"  Model severity     : {model_sev}  (confidence {m['severity']['confidence']})")
    print(f"  Safety-rule floor  : {rule['floor'] or 'none'}")
    for f in rule["flags"]: print(f"    - {f}")
    print(f"  Needs ICU          : {m['needs_icu']['prediction']}     Ventilator: {m['needs_ventilator']['prediction']}     Ambulance: {m['ambulance_type']['prediction']}"
          f"{'  (ALS, raised by safety rule)' if rule['floor'] in ('high', 'critical') and m['ambulance_type']['prediction'] != 'ALS' else ''}")
    if m["imputed"]: print(f"  Not entered (typical values assumed): {', '.join(m['imputed'])}")
    print("\n  Research prototype - not for clinical use. In an emergency call 112 / 102 / 108.")


if __name__ == "__main__": main()
