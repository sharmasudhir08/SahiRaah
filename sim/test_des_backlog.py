"""M16 regression test (D-75): with a tiny fleet (forced backlog) no ambulance may serve two overlapping missions,
and the 'live' information scenario must run. Uses the smoke build given in SIM_SMOKE_DIR (pipeline check only)."""
import os, sys, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C, des_run as dr

def main():
    D = dr.load_inputs(); keep = np.arange(3)                                      # 3 ambulances -> heavy backlog
    D["amb"] = D["amb"].iloc[keep].reset_index(drop=True)
    for k in ("amb_cell",): D["M"][k] = D["M"][k][keep]
    D["M"]["hosp_amb"] = D["M"]["hosp_amb"][:, keep]; D["km_amb_cell"] = D["km_amb_cell"][keep]
    for upd in (30, 0):
        sc = dict(dr.BASE, update_min=upd, tag="test"); S = dr.calls(D, sc, 0)
        for pol in dr.POLICIES:
            R, _, _, _ = dr.simulate(D, sc, pol, S)
            for a, g in R.sort_values("t_start").groupby("amb"):
                assert (g.t_start.values[1:] >= g.t_end.values[:-1] - 1e-9).all(), f"ambulance {a} double-booked ({pol}, update_min={upd})"
    print("PASS test_no_double_assignment_under_backlog (+ live information scenario runs)")

if __name__ == "__main__":
    main()
