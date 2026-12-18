"""The Chain Generator's collision with THIN parts that have holes (a plate, a wall, a bracket): addons_src/chain: chain_solver.py (Mesh, seg_tri, through_pairs, settle, verify),
chain_scenes.py (thin_wall, thin_plate, thin_case, thin_problems, THIN).  No window.

A chain is link centres joined by straight pieces, and a link reaches a little way from its centre.  A thin part can lie BETWEEN two neighbouring centres, both of them a link's reach
away from it on opposite sides, and nothing the solver looked at (each centre on its own) saw it.  So:

  1. the geometry: a segment against a triangle, against a plate with a hole (through the hole it is free, through the metal it is not), and the thin-part test of the checks
  2. verify() names a chain whose joint goes through a body, and does not blame one that goes through the hole
  3. the solver: 8 chains threaded through the hole of a thin wall and 6 chains dropped on a thin plate with holes; none may cross the wall outside its hole or end below the plate

  python test_chain_thin.py              everything (about 2-3 minutes on 2 cores)
  python test_chain_thin.py --no-suite   only 1 and 2 (a few seconds)"""
import faulthandler
import os
import sys
import time

faulthandler.dump_traceback_later(1200, exit=True)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "chain"))
os.environ.setdefault("OPARA_NO_UPDATE", "1")

import numpy as np

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def part1_geometry():
    import chain_solver as cs
    import chain_scenes as sc
    print("\n--- 1. the geometry", flush=True)
    A, B, C = np.array([[0.0, 0, 0]]), np.array([[10.0, 0, 0]]), np.array([[0.0, 10, 0]])
    hit, t, n = cs.seg_tri(np.array([[2.0, 2, -3]]), np.array([[2.0, 2, 5]]), A, B, C)
    ok(bool(hit[0]) and abs(t[0] - 3 / 8) < 1e-9 and abs(abs(n[0, 2]) - 1) < 1e-9, f"a segment through a triangle: hit at t = {t[0]:.3f} (3/8), normal {np.round(n[0], 2)}")
    hit, _t, _n = cs.seg_tri(np.array([[8.0, 8, -3]]), np.array([[8.0, 8, 5]]), A, B, C)
    ok(not hit[0], "a segment beside the triangle (outside its edge) does not hit it")
    hit, _t, _n = cs.seg_tri(np.array([[2.0, 2, 1]]), np.array([[2.0, 2, 5]]), A, B, C)
    ok(not hit[0], "a segment that stops short of the triangle does not hit it")
    cs.seg_tri(np.array([[2.0, 2, 0.0]]), np.array([[2.0, 2, 5]]), A, B, C)                  # a segment that starts exactly on the triangle: an answer, no error
    # a plate 2 mm thick with a hole of radius 10 at the origin, the top at z = 0
    plate = sc.thin_plate(2.0, [(0.0, 0.0, 10.0)], 200.0, 200.0)
    P0 = np.array([[40.0, 40, 6], [0.0, 0, 6], [9.0, 0, 6], [12.0, 0, 6], [-30.0, 20, 4]])
    P1 = np.array([[40.0, 40, -6], [0.0, 0, -6], [9.0, 0, -6], [12.0, 0, -6], [-30.0, 20, -4]])
    hit, tt, nn, _tri = plate.first_hits(P0, P1)
    ok(bool(hit[0]) and abs(tt[0] - 0.5) < 0.2, f"through the metal of the plate: a hit (t = {tt[0]:.2f})")
    ok(not hit[1], "through the middle of the hole: no hit")
    ok(not hit[2], "through the hole 1 mm inside its rim: no hit")
    ok(bool(hit[3]), "through the metal 2 mm outside the rim: a hit")
    ok(bool(hit[4]), "another place of the plate: a hit")
    ok(float(nn[0] @ np.array([0, 0, 1.0])) ** 2 > 0.99, "the normal of the hit is the plate's (up or down)")
    # the plate is a body with a grid: a long way from it nothing is found and nothing is slow
    far = np.array([[1000.0, 1000, 5]])
    hit, _t, _n, _tri = plate.first_hits(far, far + [[0, 0, -10.0]])
    ok(not hit[0], "far from the plate: no hit")


def chain_x(points):
    return np.array(points, float)


def part2_verify():
    import chain_solver as cs
    import chain_scenes as sc
    print("\n--- 2. verify() and the joints that go through a body", flush=True)
    D = sc.D
    geo = cs.Geometry(3.5, 1.5, 20.0)
    wall = sc.thin_wall(2.0, 15.0, (0.0, 0.0, 60.0)).scaled(1.0 / D)
    cfg = cs.Settings((), [wall])
    through = chain_x([[-9, 0, 30], [-6, 0, 30], [-3, 0, 30], [3, 0, 30], [6, 0, 30]]) * 1.0   # in wire diameters: the joint (-3 -> 3) crosses x = 0 at z = 30 mm... below the hole
    through[:, 2] = 4.0                                                                          # z = 4 D = 20 mm: the hole is at 60 mm = 12 D, radius 3 D: this is outside it
    n = cs.through_pairs(through, [wall], geo.reach)
    ok(n == 1, f"a joint that crosses the wall below the hole is counted ({n})")
    ok(not cs.verify(geo, through, cfg)["ok"], "and verify() says the chain is not ok")
    v = cs.verify(geo, through, cfg)
    ok(any("through" in p for p in v["problems"]), f"and says why: {[p for p in v['problems'] if 'through' in p]}")
    ok(v.get("through", 0) == 1, "and gives the number in its answer")
    hole = through.copy()
    hole[:, 2] = 12.0                                                                            # the hole's axis height (60 mm / 5)
    ok(cs.through_pairs(hole, [wall], geo.reach) == 0, "the same chain through the hole is not counted")
    plane = cs.Plane((0, 0, 0), (0, 0, 1), 0.5, "floor")
    ok(cs.through_pairs(through, [plane], geo.reach) == 0, "a plane or a bar in the list is not a body with triangles and is skipped")


def part3_suite(pool):
    import chain_scenes as sc
    print("\n--- 3. the thin-part cases on all the cores", flush=True)
    t = time.time()
    rows = pool.map(sc.run_thin, sc.THIN, chunksize=1)
    print(f"({time.time() - t:.0f} s)", flush=True)
    for kind, seed, bad, m in rows:
        print(f"  {kind}{seed}  pins reached={m['pin_miss'] < 0.5}  steps={m['steps']:5d}  ok={str(m['ok'])[:1]} settled={str(m['settled'])[:1]}  clearance={m['clearance']:5.2f}  pen={m['penetration']:5.2f}  {'clean' if not bad else '; '.join(bad)}")
        ok(not bad, f"{kind}{seed}: {'nothing went through the thin part' if not bad else '; '.join(bad)}")
        ok(not any('thin part' in p for p in m['problems']), f"{kind}{seed}: and verify() does not report a joint through a body ({[p for p in m['problems'] if 'thin part' in p]})")
    ok(len(rows) == len(sc.THIN), f"{len(sc.THIN)} cases were run")


def main():
    import multiprocessing as mp
    no_suite = "--no-suite" in sys.argv[1:]
    t_all = time.time()
    pool = None
    if not no_suite:                                                                    # the workers are made BEFORE this process loads the CAD kernel (a forked copy of it hangs)
        ncpu = os.cpu_count() or 2
        print(f"{ncpu} cores", flush=True)
        pool = mp.Pool(ncpu)
    try:
        part1_geometry()
        part2_verify()
        if pool is not None:
            part3_suite(pool)
    finally:
        if pool is not None:
            pool.terminate()
    print(f"\n({time.time() - t_all:.0f} s)")
    print("FAILED: " + str(len(FAILS)) + "\n  " + "\n  ".join(FAILS) if FAILS else "all ok")
    print("OK chain thin parts" if not FAILS else "FAIL chain thin parts")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
