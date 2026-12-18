"""The Chain Generator's HELD LINKS and the way the links turn and bend: addons_src/chain: chain_solver.py (PairModel, pair_rules, frames, roll_offsets, hold, norm_held, settle, verify),
chain_core.py (pins_mm, suggest_lock, the project format).  No window (the window part is in test_chain_tab.py).

A chain is held in two ways.  A PIN holds one end of a link (the centre of the curve at that end is the pin's point, the link swings about it); a LOCK holds a whole link (its centre, the
direction the chain runs through it and the way its flat side faces).  The links do not have to alternate exactly 90 degrees: a held link that says which way its flat side faces turns its
link, and the twist this takes is spread over the links between two held links.  How far two links bend is not a setting: it comes from where their wires touch.

  1. the shape of two linked links: what the wires allow (the table the solver uses)
  2. held links in the solver: a lock where the link already is, a twist between two held links, a pin on a link inside the chain with a peg, the end of a pin
  3. the project: the pins of an old file, a lock needs its point, two holds on one link are refused, a lock that suggests itself
  4. a project of the old format (bend limit in the link, pins without hold) still solves

  python test_chain_held.py"""
import faulthandler
import math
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
D = 5.0                                                          # the wire diameter of the scenes (mm)


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def part1_pair_model():
    import chain_solver as cs
    print("\n--- 1. what the wires of two linked links allow", flush=True)
    lim = {}
    for name, (_lbl, li, wi, bend, stud) in cs.STYLES.items():
        geo = cs.Geometry(li, wi, bend, stud)
        t = time.time()
        M = cs.pair_model(geo)
        L = np.degrees(M.limit)
        i90 = int(np.argmin(np.abs(M.phis - 90.0)))
        lim[name] = (L[0, i90], L[2, i90])
        print(f"   {name:9s} {time.time() - t:4.1f} s   limit at 90 deg: {L[0, i90]:.1f} (bending in the plane of a link) / {L[2, i90]:.1f} (half way between)", flush=True)
        straight = [float(M.phis[j]) for j in range(len(M.phis)) if M.dmax[0, 0, j] >= cs.PAIR_CLEAR]
        ok(min(straight) < 90 < max(straight) and max(straight) - min(straight) >= 40, f"{name}: two links lie together straight at 90 degrees and a good way either side ({min(straight):.0f} to {max(straight):.0f})")
        ok(L[0, i90] >= L[0, i90 - 2] and L[0, i90] >= L[0, i90 + 2], f"{name}: turned away from 90 degrees they bend no further than at 90")
        lo, hi, dm = M.windows(np.radians([0.0]), np.radians([0.0]), np.radians([90.0]))
        ok(lo[0] <= 0.75 and hi[0] >= 0.99 and dm[0] >= 1.0, f"{name}: straight, the pitch may be anything from 0.75 to 0.99 of the opening ({lo[0]:.2f} to {hi[0]:.2f})")
        lo, hi, dm = M.windows(np.radians([0.8 * L[0, i90]]), np.radians([0.0]), np.radians([90.0]))
        ok(hi[0] < 0.995 and hi[0] - lo[0] < 0.35, f"{name}: bent to 80% of its limit the pitch has a narrower window ({lo[0]:.2f} to {hi[0]:.2f} of the opening)")
    ok(lim["short"][0] < lim["standard"][0] < lim["long"][0] < lim["stud"][0], f"a longer link bends further before its wires touch ({', '.join(f'{k} {v[0]:.0f}' for k, v in lim.items())} degrees)")
    ok(15 < lim["standard"][0] < 30, "the standard link: between 15 and 30 degrees (the old setting was 20)")
    ok(lim["stud"][0] > 45, "a stud link (wide opening) bends much further")
    geo = cs.Geometry(3.5, 1.5)
    N = 6
    x = np.c_[np.arange(N) * 3.0, np.zeros(N), np.zeros(N)]
    fr = cs.frames(x, (0, 0, 1))
    beta, psi, phi = cs.pair_features(fr)
    ok(np.allclose(beta, 0, atol=1e-9) and np.allclose(np.abs(np.degrees(phi)) % 180, 90, atol=1e-6), "a straight chain: no bend, every link turned 90 degrees from the next")


def level(N=29, pins=(), seconds=60.0):
    import chain_scenes as sc
    import chain_solver as cs
    sce = sc.NAMED["level"]()
    return cs.hang(sce["path"], sce["d"], sce["li"], sce["wi"], 0.0, N, list(sce["pins"]) + list(pins), sce["obstacles"], steps=9000, seconds=seconds, polish=True)


def angle_deg(a, b, flip=True):
    c = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
    c = abs(c) if flip else c
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def part2_held():
    import chain_solver as cs
    print("\n--- 2. held links in the solver", flush=True)
    base = level()
    v = base["check"]
    ok(v["ok"] and v["turn_min"] > 89 and v["turn_max"] < 91, f"the free hang: checks pass, every link turned 90 degrees from the next ({v['problems']})")
    x0 = base["x"]
    A0, W0, Z0 = base["frames"]
    geo = base["geo"]
    hs = geo.s / 2 * D
    # a lock where the link already is: nothing moves
    t = time.time()
    r = level(pins=[{"k": 14, "mode": "lock", "P": x0[14], "dir": A0[14], "axis": Z0[14]}])
    ok(r["check"]["ok"] and np.abs(r["x"] - x0).max() / D < 0.1, f"a lock on the middle link, where it is, with its own direction and flat side: the chain stays ({np.abs(r['x'] - x0).max() / D:.3f} wire diameters, {time.time() - t:.1f} s)")
    ok(r["check"]["pin_miss"] < 0.02 and angle_deg(r["frames"][0][14], A0[14], False) < 1.0, f"and the lock holds: place off {r['check']['pin_miss']:.3f}, direction off {angle_deg(r['frames'][0][14], A0[14], False):.2f} degrees")
    # a lock with its flat side turned a quarter turn, and a pin on another link: the twist is spread between them
    fl = np.cross(A0[10], Z0[10])
    t = time.time()
    r = level(pins=[{"k": 10, "mode": "lock", "P": x0[10], "dir": A0[10], "axis": fl}, {"k": 20, "mode": "pin", "side": -1, "P": x0[20] - hs * A0[20], "axis": Z0[20]}])
    v = r["check"]
    A, W, Z = r["frames"]
    ok(v["ok"], f"a lock turned a quarter turn from where the link lies, and a pin with its peg as it was, ten links on: the checks pass ({time.time() - t:.1f} s; {v['problems']})")
    ok(angle_deg(Z[10], fl) < 1.0 and angle_deg(Z[20], Z0[20]) < 1.0, f"the two held links face as they were told ({angle_deg(Z[10], fl):.2f} and {angle_deg(Z[20], Z0[20]):.2f} degrees off)")
    tw = [angle_deg(Z[i], Z0[i]) for i in range(0, 29)]
    ok(all(abs(t_ - 90) < 1 for t_ in tw[:11]) and all(t_ < 1 for t_ in tw[20:]), "before the first held link the links keep its turn, after the last they keep its turn")
    step = [tw[i] - tw[i + 1] for i in range(10, 20)]
    ok(all(abs(s_ - 9.0) < 1.0 for s_ in step), f"between them the quarter turn is spread evenly: {', '.join(f'{s_:.0f}' for s_ in step)} degrees at each link")
    ok(v["turn_min"] > 78 and v["turn_max"] < 102, f"so neighbours are turned {v['turn_min']:.0f} to {v['turn_max']:.0f} degrees from each other, not 90 exactly")
    ok(v["clearance"] >= cs.OK_CLEAR, f"and their wires still clear each other ({v['clearance']:.2f})")
    # a single flat direction turns the whole chain, nothing else changes
    fl14 = np.cross(A0[14], Z0[14])
    r = level(pins=[{"k": 14, "mode": "lock", "P": x0[14], "dir": A0[14], "axis": fl14}])
    ok(r["check"]["ok"] and angle_deg(r["frames"][2][14], fl14) < 1.0 and r["check"]["turn_min"] > 89 and np.abs(r["x"] - x0).max() / D < 0.2, "a lock with its flat side a quarter turn the other way, alone, turns every link the same way: the chain lies as before, turned about its axis")
    # a pin on a link inside the chain (the end towards the start), with a peg
    r = level(pins=[{"k": 20, "mode": "pin", "side": -1, "P": x0[20] - hs * A0[20], "axis": Z0[20]}])
    c = r["x"][20] - hs * cs.axis_at(r["x"], 20)
    ok(r["check"]["ok"] and np.linalg.norm(c - (x0[20] - hs * A0[20])) / D < 0.05, f"a pin on link 21, at the centre of the curve of its end towards the start: held within {np.linalg.norm(c - (x0[20] - hs * A0[20])) / D:.3f} wire diameters")
    ok(angle_deg(r["frames"][2][20], Z0[20]) < 1.0, "and the link lies square on its peg")
    # the end links: a pin goes through the outer end
    c0 = base["x"][0] - hs * cs.axis_at(base["x"], 0)
    ok(np.linalg.norm(c0 - np.array([-1, 0, 0]) * 0 - base["cfg"].pins[0][1] * D) / D < 0.05, "the pin at the start holds the centre of the curve of the outer end of link 1")
    # a lock lifted above where the chain hangs, with a direction of its own
    t = time.time()
    r = level(pins=[{"k": 14, "mode": "lock", "P": x0[14] + np.array([0.0, 0.0, 4 * D]), "dir": cs.unit(A0[14] + np.array([0.0, 0.0, 0.2])), "axis": Z0[14]}])
    v = r["check"]
    ok(v["pin_miss"] < 0.1, f"a lock 4 wire diameters above the hang, tilted 11 degrees: held within {v['pin_miss']:.3f} ({time.time() - t:.1f} s)")
    ok(v["clearance"] >= cs.OK_CLEAR and v["bend"] < 45, f"the chain bends to meet it ({v['bend']:.0f} degrees at the sharpest joint) without crossing wires ({v['clearance']:.2f}); problems: {v['problems']}")
    # a lock the chain cannot reach: it says so
    r = level(pins=[{"k": 14, "mode": "lock", "P": x0[14] + np.array([0.0, 0.0, 60 * D]), "dir": A0[14], "axis": Z0[14]}], seconds=30)
    ok(not r["check"]["ok"], "a lock far above anything the chain can reach is not ok")


def part3_project():
    import chain_core as cc
    print("\n--- 3. the project", flush=True)
    p = cc.new_project("Held")
    p["path"] = {"mode": "line", "points": [[-100, 0, 0], [100, 0, 0]]}
    p["count"] = {"mode": "fixed", "n": 20}
    h = cc.pins_mm(p, 20)
    ok([x["mode"] for x in h] == ["pin", "pin"] and [x["side"] for x in h] == [-1, 1], "two new pins: at the outer ends of the first and the last link")
    p["pins"].append({"link": 9, "hold": "lock", "point": [0, 0, -20], "dir": [1, 0, 0], "axis": [0, 0, 1]})
    h = cc.pins_mm(p, 20)
    ok(h[2]["mode"] == "lock" and h[2]["k"] == 9 and np.allclose(h[2]["dir"], [1, 0, 0]) and np.allclose(h[2]["axis"], [0, 0, 1]) and np.allclose(h[2]["P"], [0, 0, -20]), "a lock: its link, its centre, the direction along the chain and the flat side")
    p["pins"].append({"link": 12, "side": "end", "point": [10, 0, -20], "axis": None})
    h = cc.pins_mm(p, 20)
    ok(h[3]["mode"] == "pin" and h[3]["side"] == 1, "a pin with an end said: toward the end")
    ok(cc.pin_side({"link": "end"}) == 1 and cc.pin_side({"link": "start"}) == -1 and cc.pin_side({"link": 4}) == -1 and cc.pin_side({"link": 4, "side": "end"}) == 1, "the end a pin goes through: said, or the outer end of the first and the last, or the start end")
    p["pins"][2]["point"] = None
    try:
        cc.pins_mm(p, 20)
        ok(False, "a lock with no point is refused")
    except cc.ChainError as ex:
        ok("no point" in str(ex), f"a lock with no point is refused ({ex})")
    p["pins"][2]["point"] = [0, 0, -20]
    p["pins"].append({"link": 9, "point": [0, 0, 0], "axis": None})
    try:
        cc.pins_mm(p, 20)
        ok(False, "two holds on one link are refused")
    except cc.ChainError as ex:
        ok("twice" in str(ex), f"two holds on one link are refused ({ex})")
    p["pins"].pop()
    p["pins"].pop()
    sig = cc.signature(p)
    p["pins"][2]["hold"] = "pin"
    ok(cc.signature(p) != sig, "changing a lock into a pin makes a locked chain out of date")
    # a lock that suggests itself: from the path, then from a result
    q = cc.new_project("Suggest")
    q["path"] = {"mode": "line", "points": [[-100, 0, 0], [100, 0, 0]]}
    q["count"] = {"mode": "fixed", "n": 21}
    s = cc.suggest_lock(q, 10)
    ok(np.allclose(s["point"], [0, 0, 0], atol=1e-3) and np.allclose(s["dir"], [1, 0, 0], atol=1e-3) and abs(abs(s["axis"][1]) - 1) < 1e-3, f"a lock for the middle link from the path: at the middle, along the path, flat side across ({s})")
    res = cc.solve(q)
    s = cc.suggest_lock(q, 10, res)
    ok(np.allclose(s["point"], res["x"][10], atol=1e-3) and abs(float(np.dot(s["dir"], res["frames"][0][10])) - 1) < 1e-5, "and from a result: where that link lies, the way it points")
    lk = cc.link_params(q)
    r_ = (lk["wi"] + lk["d"]) / 2
    ok(abs(cc.straight_mm(lk) - (lk["li"] - 2 * r_ + lk["d"])) < 1e-9, "the straight length of a link is its opening less the two curves")


def part4_old_project():
    import chain_core as cc
    print("\n--- 4. a project of the old format", flush=True)
    old = {"format": cc.FORMAT, "version": 1, "name": "Old", "source": None, "path": {"mode": "line", "points": [[-90, 0, 0], [90, 0, 0]]},
           "link": {"style": "standard", "wire": 4.0, "inner_len": "", "inner_wid": "", "bend": "30"}, "count": {"mode": "fit", "n": 30},
           "pins": [{"link": "start", "point": None, "axis": None}, {"link": "end", "point": None, "axis": [0, 1, 0]}]}
    import json
    p = cc.from_json(json.dumps(old))
    h = cc.pins_mm(p, 20)
    ok(h[0]["mode"] == "pin" and h[0]["side"] == -1 and h[1]["mode"] == "pin" and h[1]["side"] == 1 and np.allclose(h[1]["axis"], [0, 1, 0]), "its pins are pins at the outer ends, the peg kept")
    t = time.time()
    res = cc.solve(p)
    v = res["check"]
    ok(v["ok"], f"it solves and the checks pass ({time.time() - t:.1f} s; {v['problems']}; {v['warnings']})")
    ok(v["pin_miss"] < 0.05 and "turn_min" in v, "with its pins held, and the turn reported")


def main():
    t0 = time.time()
    part1_pair_model()
    part2_held()
    part3_project()
    part4_old_project()
    print(f"\n({time.time() - t0:.0f} s)")
    print("FAILED: " + str(len(FAILS)) + "\n  " + "\n  ".join(FAILS) if FAILS else "all ok")
    print("OK chain held" if not FAILS else "FAIL chain held")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
