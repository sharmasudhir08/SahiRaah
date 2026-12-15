"""Unit tests for sim/dispatch.py on small hand-made matrices (test fixtures only, not research data).
Run: .\\.venv\\Scripts\\python.exe sim\\test_dispatch.py"""
import itertools, numpy as np
import dispatch as d

H = {"icu_beds": np.array([0, 10, 10]), "cap_trauma_base": np.array([0, 1, 1]), "cap_cardiology_base": np.array([1, 1, 0]),
     "cap_neurology_base": np.array([0, 0, 1]), "cap_gynecology_base": np.array([1, 0, 0])}
LAM = {"cap": 120.0, "load": 10.0, "als": 10.0, "ret": 0.1}


def test_b1_nearest_straight_line():
    a, h = d.b1(np.array([True, True, False]), np.array([5.0, 2.0, 1.0]), np.array([3.0, 1.0, 4.0]))
    assert (a, h) == (1, 1), (a, h)          # ambulance 2 is busy; nearest free = 1; nearest hospital = 1


def test_b2_capability_and_als_first():
    free, als = np.array([True, True, True]), np.array([False, True, False])
    a, h = d.b2(free, als, True, np.array([3.0, 8.0, 1.0]), np.array([1.0, 5.0, 2.0]), H, "trauma", True)
    assert (a, h) == (1, 2), (a, h)          # ALS (amb 1) chosen although farther; hospital 0 lacks trauma -> nearest capable = 2
    a, _ = d.b2(np.array([True, False, True]), als, True, np.array([3.0, 8.0, 1.0]), np.array([1.0, 5.0, 2.0]), H, "trauma", True)
    assert a == 2                            # no ALS free -> fallback to nearest BLS


def test_b3_matches_brute_force():
    rng = np.random.default_rng(0)
    for _ in range(200):
        nA, nH = 6, 3; free = rng.random(nA) > 0.3; free[0] = True; als = rng.random(nA) > 0.5
        ta, th, thb = rng.uniform(1, 30, nA), rng.uniform(1, 30, nH), rng.uniform(1, 30, (nH, nA))
        view, occ = rng.integers(0, 3, nH), rng.random(nH); spec = rng.choice(list(d.SPECS) + ["general"]); need_als, need_icu = bool(rng.random() > .5), bool(rng.random() > .5)
        a, h = d.b3(free, als, need_als, ta, th, thb, H, spec, need_icu, view, occ, LAM)
        cap = d.capable(H, spec, need_icu, view)
        best = min(((ta[i] + LAM["als"] * (need_als and not als[i]) + th[j] + LAM["cap"] * (not cap[j]) + LAM["load"] * occ[j] + LAM["ret"] * thb[j, i], i, j)
                    for i, j in itertools.product(np.flatnonzero(free), range(nH))))
        assert (a, h) == (best[1], best[2]), (a, h, best)


def test_b3_separable_without_return_term():
    lam0 = dict(LAM, ret=0.0); free, als = np.ones(4, bool), np.array([True, False, True, False])
    ta, th, thb = np.array([5.0, 3.0, 9.0, 4.0]), np.array([7.0, 2.0, 6.0]), np.random.default_rng(1).uniform(1, 30, (3, 4))
    a, h = d.b3(free, als, False, ta, th, thb, H, "general", False, np.array([5, 5, 5]), np.zeros(3), lam0)
    assert (a, h) == (int(np.argmin(ta)), int(np.argmin(th)))   # with LAMBDA_RET = 0 the joint choice equals two separate choices


def test_b3_explain_matches_b3():
    """D-65: the explanation reproduces B3's decision and its cost exactly."""
    rng = np.random.default_rng(2)
    for _ in range(200):
        nA, nH = 6, 3; free = rng.random(nA) > 0.3; free[0] = True; als = rng.random(nA) > 0.5
        ta, th, thb = rng.uniform(1, 30, nA), rng.uniform(1, 30, nH), rng.uniform(1, 30, (nH, nA))
        view, occ = rng.integers(0, 3, nH), rng.random(nH); spec = rng.choice(list(d.SPECS) + ["general"]); need_als, need_icu = bool(rng.random() > .5), bool(rng.random() > .5)
        args = (free, als, need_als, ta, th, thb, H, spec, need_icu, view, occ, LAM)
        a, h = d.b3(*args); e = d.b3_explain(*args)
        assert (e["ambulance"], e["hospital"]) == (a, h)
        parts = sum(e[k] for k in ("t_to_patient", "t_to_hospital", "pen_capability", "pen_icu_load", "pen_als_mismatch", "pen_return_to_base"))
        assert abs(parts - e["total_cost"]) < 1e-9 and e["margin_to_next_best"] >= 0


def test_b3_hospital_consistent_with_b3():
    """D-78: with the ambulance fixed to B3's choice, b3_hospital returns B3's hospital."""
    rng = np.random.default_rng(3)
    for _ in range(200):
        nA, nH = 6, 3; free = rng.random(nA) > 0.3; free[0] = True; als = rng.random(nA) > 0.5
        ta, th, thb = rng.uniform(1, 30, nA), rng.uniform(1, 30, nH), rng.uniform(1, 30, (nH, nA))
        view, occ = rng.integers(0, 3, nH), rng.random(nH); spec = rng.choice(list(d.SPECS) + ["general"]); need_als, need_icu = bool(rng.random() > .5), bool(rng.random() > .5)
        a, h = d.b3(free, als, need_als, ta, th, thb, H, spec, need_icu, view, occ, LAM)
        assert d.b3_hospital(th, thb[:, a], H, spec, need_icu, view, occ, LAM) == h


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"): fn(); print("PASS", name)
