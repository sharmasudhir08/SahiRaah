r"""Paper 2 (D-110): how many calls wait for an ambulance, and does the queue rule matter? Prints only; saves nothing.
Run from the project root:  .\.venv\Scripts\python.exe sim\check_queue.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.abspath("validation"))
import numpy as np, des_run as dr

D = dr.load_inputs()
for dm, reps in ((1.0, 5), (1.5, 5), (2.5, 2), (3.5, 1)):
    for pr in (False, True):
        waits, med = [], []
        for r in range(reps):
            sc = dict(dr.BASE, demand=dm, priority=pr); S = dr.calls(D, sc, r)
            R = dr.simulate(D, sc, "B3", S, track_icu=False)[0]
            waits.append(float((R.t_start - R.t_call > 1e-9).mean())); med.append(float(np.median(R[(R.ift == 0) & (R.true_crit == 1)].tdc)))
        print(f"demand {dm} priority={pr} reps={reps}: calls that waited {np.mean(waits):.1%}, critical median {np.mean(med):.1f} min", flush=True)
