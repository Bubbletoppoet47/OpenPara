"""The Chain Generator's engine (addons_src/chain: chain_solver.py, chain_scenes.py, chain_core.py).  No window.

  1. the solver on the named scenes (a level hang, a hang over a bar, rough starting paths, a stud link ...): it must come to rest with the wires clear of each other, the pins reached, the
     joints within their bend limit, nothing inside an obstacle; the level hang must match the catenary
  2. the project: new / save / load, the path as a polyline (spline through its points, straight pieces), the number of links, the link's numbers, the pins
  3. the input assembly: loaded without a window, the bodies' triangles turned outwards, the obstacles, the ignore list
  4. solve -> lock -> out of date when something it depends on changes -> make_output: ONE link part used by every link, the input kept, "chain only"
  5. the link part itself: one valid solid whose volume is the wire's
  6. the built-in example (two posts, a bar, a spline path pinned to the posts) end to end
  7. the robustness suite: 40 mixed cases (5 kinds of 8: level / sagging / bar / rough / mixed with floor and bar), run on all the cores; a number of them must come out clean, and the table
     of every case is printed (so that a run on another computer can be compared)

  python test_chain_core.py              everything (about 3-4 minutes on 2 cores)
  python test_chain_core.py --no-suite   without the 40-case suite (about 1 minute)
  python test_chain_core.py --suite-only"""
import faulthandler
import json
import math
import os
import shutil
import sys
import tempfile
import time

faulthandler.dump_traceback_later(1500, exit=True)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "chain"))
os.environ.setdefault("OPARA_NO_UPDATE", "1")

import numpy as np

FAILS = []
SUITE_FLOOR = 24                                     # of 40 (27 on the machine it was written on; the cases that fail are the ones the checks name)
CLEAN_NAMED = ("level", "bar", "rough0", "rough1", "rough2", "stud")
INFO_NAMED = ("floor_wall", "helix", "heap")         # hard scenes: reported, not required


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def named(args):
    """For the pool: one named scene -> (name, seconds, summary)."""
    import chain_scenes as sc
    n = args
    t = time.time()
    r = sc.run(sc.NAMED[n]())
    return n, time.time() - t, sc.summary(r)


def part1_named(pool):
    import chain_scenes as sc
    print("\n--- 1. the named scenes", flush=True)
    for n, secs, m in pool.map(named, list(sc.NAMED), chunksize=1):
        tag = f"{n:10s} {secs:5.1f} s  ok={m['ok']} settled={m['settled']} steps={m['steps']} clearance={m['clearance']} bend={m['bend']} pin_miss={m['pin_miss']} pen={m['penetration']} cleaned={m['cleaned']}"
        if n in CLEAN_NAMED:
            ok(m["ok"], tag + ("" if m["ok"] else "  " + "; ".join(m["problems"])))
        else:
            print(("info " if m["ok"] else "info (not clean) ") + tag + ("" if m["ok"] else "  " + "; ".join(m["problems"])), flush=True)
    # the level hang against the analytic catenary: N links of pitch Li hung from two pins at the same height
    s = sc.NAMED["level"]()
    r = sc.run(s)
    x = r["x"]
    d = s["d"]
    span = np.linalg.norm(x[-1] - x[0]) / d
    n = len(x)
    # catenary of a chain of n-1 pieces of length 1.0 (in link lengths Li / d) between the two pins
    L = (n - 1) * s["li"] / d
    lo, hi = 1e-6, 50.0
    for _ in range(100):                                      # solve  L = 2 a sinh(span / 2a)  for a
        a = (lo + hi) / 2
        (lo, hi) = (a, hi) if 2 * a * math.sinh(span / (2 * a)) > L else (lo, a)
    sag = a * (math.cosh(span / (2 * a)) - 1)
    got = (x[0, 2] + x[-1, 2]) / 2 / d - x[:, 2].min() / d
    ok(abs(got - sag) < 0.04 * sag + 0.6, f"the level hang sags like the catenary (solver {got:.2f}, analytic {sag:.2f} wire diameters)")
    ok(abs(x[0, 2] - x[-1, 2]) < 0.05 * d and np.ptp(x[:, 1]) < 0.05 * d, "and it hangs in a plane, with both ends at the same height")


def check_project(T):
    import asm_model as am
    import chain_core as cc
    print("\n--- 2. the project", flush=True)
    p = cc.new_project("Test chain")
    ok(p["format"] == cc.FORMAT and p["lock"] is None and [q["link"] for q in p["pins"]] == ["start", "end"], "a new project has two pins (start, end) and no lock")
    p["path"]["points"] = [[-100, 0, 0], [-30, 0, -40], [40, 20, -60], [100, 0, 0]]
    p["link"]["wire"] = 4.0
    folder = os.path.join(T, "a.chain")
    cc.save(p, folder)
    ok(os.path.isfile(os.path.join(folder, "project.json")), "save writes project.json")
    q = cc.load(folder)
    ok(q["path"]["points"] == p["path"]["points"] and q["link"]["wire"] == 4.0 and q["name"] == "Test chain", "load gives it back")
    ok(cc.signature(p) == cc.signature(q), "and the same signature (what the lock is compared with)")
    old = cc.from_json(json.dumps({"format": cc.FORMAT, "version": 1, "name": "Old"}))
    ok(old["contacts"]["floor"]["on"] is False and old["pins"], "a project file with fields missing is filled with the defaults")
    try:
        cc.from_json(json.dumps({"format": "something-else"}))
        ok(False, "a file of another format is refused")
    except cc.ChainError:
        ok(True, "a file of another format is refused")
    # the path
    poly = cc.path_polyline(p)
    P = np.array(p["path"]["points"], float)
    dmin = [np.min(np.linalg.norm(poly - pt, axis=1)) for pt in P]
    ok(len(poly) == 500 and max(dmin) < 0.5, f"the spline goes through its points (largest miss {max(dmin):.3f} mm)")
    p["path"]["mode"] = "line"
    ok(np.allclose(cc.path_polyline(p), P), "straight pieces: the points themselves")
    p["path"]["mode"] = "spline"
    p["path"]["points"] = [[0, 0, 0]]
    try:
        cc.path_polyline(p)
        ok(False, "one point is not a path")
    except cc.ChainError as ex:
        ok("at least two" in str(ex), f"one point is not a path ({ex})")
    p["path"]["points"] = [[0, 0, 0], [0, 0, 0]]
    try:
        cc.path_polyline(p)
        ok(False, "two equal points are not a path")
    except cc.ChainError:
        ok(True, "two equal points are not a path")
    p["path"]["points"] = [[-100, 0, 0], [100, 0, 0]]
    # the link
    lk = cc.link_params(p)
    ok(abs(lk["li"] - 3.5 * 4.0) < 1e-9 and abs(lk["wi"] - 1.5 * 4.0) < 1e-9 and "bend" not in lk, f"the standard link: opening 3.5 x 1.5 wire diameters, and no bend limit of its own ({lk})")
    p["link"].update({"style": "long", "len": "34"})
    lk = cc.link_params(p)
    ok(lk["li"] == 30.0 and lk["wi"] == 1.6 * 4.0 and lk["len"] == 34.0 and lk["wid"] == 2.6 * 4.0 and lk["custom"], "a Length that is filled in replaces the style's own number: the opening is a wire less")
    ok(not cc.link_params(cc.new_project())["custom"] and cc.link_params(cc.new_project())["len"] == 4.5 * 5.0 and cc.link_params(cc.new_project())["wid"] == 2.5 * 5.0, "the style's own Length and Width are the opening plus a wire diameter")
    p["link"].update({"len": "", "wid": 20.0, "wire": 8.0})
    lk = cc.link_params(p)
    ok(lk["wid"] == 20.0 and lk["wi"] == 12.0 and lk["len"] == 6.0 * 8.0, f"a Width of 20 with a wire of 8: the opening is 12 wide ({lk['wi']})")
    p["link"].update({"len": "", "wid": "", "wire": 4.0})
    p["link"]["bend"] = "35"
    ok("bend" not in cc.link_params(p), "a bend limit in an old project file is read and not used")
    p["link"].pop("bend")
    p["link"]["len"] = "9"
    try:
        cc.link_params(p)
        ok(False, "a Length shorter than the Width plus a wire is refused")
    except cc.ChainError as ex:
        ok("Length" in str(ex) and "Width" in str(ex), f"a Length shorter than the Width plus a wire is refused ({ex})")
    p["link"].update({"len": "", "wid": "7"})
    try:
        cc.link_params(p)
        ok(False, "a Width under two wires is refused")
    except cc.ChainError as ex:
        ok("two wire diameters" in str(ex), f"a Width under two wire diameters is refused ({ex})")
    old = cc.from_json(json.dumps({"format": cc.FORMAT, "link": {"style": "long", "wire": 4, "inner_len": "30", "inner_wid": ""}}))
    ok(old["link"].get("len") == 34.0 and old["link"].get("wid") == "" and "inner_len" not in old["link"] and cc.link_params(old)["li"] == 30.0, f"an older file with the opening is turned into Length and Width ({old['link']})")
    legacy = cc.new_project()
    legacy["link"].update({"style": "long", "inner_len": "30"})
    ok(cc.link_params(legacy)["li"] == 30.0, "and a project dict made by hand with the opening still works")
    p["link"].update({"style": "standard", "len": "", "wid": ""})
    p["link"]["style"] = "nonsense"
    try:
        cc.link_params(p)
        ok(False, "an unknown style is refused")
    except cc.ChainError:
        ok(True, "an unknown style is refused")
    p["link"]["style"] = "standard"
    n = cc.link_count(p)
    ok(n == int(round(200 / (0.93 * 14.0))) + 1, f"links as many as fit the path: {n}")
    p["count"] = {"mode": "fixed", "n": 2}
    try:
        cc.link_count(p)
        ok(False, "fewer than 3 links is refused")
    except cc.ChainError:
        ok(True, "fewer than 3 links is refused")
    p["count"] = {"mode": "fixed", "n": 900}
    try:
        cc.link_count(p)
        ok(False, "more than 800 links is refused")
    except cc.ChainError:
        ok(True, "more than 800 links is refused")
    p["count"] = {"mode": "fixed", "n": 20}
    ok(cc.link_count(p) == 20, "a fixed number is taken as it is")
    pins = cc.pins_mm(p, 20)
    ok([h["k"] for h in pins] == [0, -1] and np.allclose(pins[0]["P"], [-100, 0, 0]) and np.allclose(pins[1]["P"], [100, 0, 0]), "a pin with no point is held at the start / end of the path")
    ok([h["mode"] for h in pins] == ["pin", "pin"] and [h["side"] for h in pins] == [-1, 1], "an old pin (no hold, no side) is a pin at the outer end of the first and the last link")
    p["pins"].append({"link": 25, "point": [0, 0, 0], "axis": None})
    try:
        cc.pins_mm(p, 20)
        ok(False, "a pin on a link the chain does not have is refused")
    except cc.ChainError as ex:
        ok("holds link" in str(ex), f"a pin on a link the chain does not have is refused ({ex})")
    p["pins"].pop()
    ok(cc.problems_of(p) == [], "no problems with a usable path and link")
    p["path"]["points"] = []
    ok(len(cc.problems_of(p)) == 1, "an empty path is a problem")
    ok(cc.status(p)[0] == "none", "a chain that was not locked says so")
    return cc


def check_input(T, cc):
    import asm_model as am
    print("\n--- 3. the input assembly", flush=True)
    text = cc.example_assembly()
    sc = cc.Scene(text)
    ok(len(sc.bodies) == 3 and not sc.errors, f"the example input loads without a window: {[b.name for b in sc.bodies]}")
    vols = []
    for b in sc.bodies:
        V, F = b.mesh()
        a, bb, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
        vols.append(float(np.einsum("ij,ij->i", a, np.cross(bb, c)).sum() / 6.0))
    ok(abs(vols[0] - 40 * 40 * 600) < 0.02 * 40 * 40 * 600 and abs(vols[2] - math.pi * 25 ** 2 * 260) < 0.03 * math.pi * 25 ** 2 * 260,
       f"the triangles of each body are turned outwards (volumes by the divergence theorem: post {vols[0]:.0f}, bar {vols[2]:.0f} mm3)")
    lo, hi = sc.bounds()
    ok(abs(lo[0] + 280) < 1 and abs(hi[0] - 280) < 1 and abs(hi[2]) < 1, f"the posts stand at x = +-260 with their tops at z = 0 (bounds {np.round(lo)}, {np.round(hi)})")
    p = cc.example_project()
    obs = cc.obstacles(p, sc)
    ok(len(obs) == 3 and all(type(o).__name__ == "Mesh" for o in obs), "every body is an obstacle")
    p["contacts"]["ignore"] = [sc.bodies[1].id]
    ok(len(cc.obstacles(p, sc)) == 2, "a body on the ignore list is not")
    p["contacts"]["floor"] = {"on": True, "z": -400.0}
    obs = cc.obstacles(p, sc)
    ok(type(obs[0]).__name__ == "Plane" and abs(obs[0].p[2] + 400) < 1e-9 and len(obs) == 3, "a floor is a plane in front of the bodies")
    p["contacts"]["assembly"] = False
    ok(len(cc.obstacles(p, sc)) == 1, "with 'touches the assembly' off only the floor is left")
    # saving a project keeps the one copy of the input
    p = cc.example_project()
    folder = os.path.join(T, "ex.chain")
    cc.save(p, folder)
    ok({"project.json", "source.gpa"} <= set(os.listdir(folder)), "the project folder holds project.json and the input as source.gpa")
    raw = json.load(open(os.path.join(folder, "project.json")))
    ok("asm" not in raw["source"] and raw["source"]["file"] == "source.gpa", "the input is not inside project.json too")
    q = cc.load(folder)
    ok(q["source"]["asm"] == p["source"]["asm"] and q["source"]["from"] == p["source"]["from"], "and it is read back as it was")
    os.remove(os.path.join(folder, "source.gpa"))
    try:
        cc.load(folder)
        ok(False, "a project whose input file is gone says so")
    except cc.ChainError as ex:
        ok("missing" in str(ex), f"a project whose input file is gone says so ({ex})")
    # a part as the input
    import exchange
    import pm_model as pm
    from build123d import Box
    d = pm.Document()
    d.add(pm.new_feature("imported", brep=exchange.pack(Box(50, 50, 50)), source="b.step"))
    src = cc.source_from_text(d.to_json(), "Cube", "part")
    s2 = cc.Scene(src["asm"])
    ok(len(s2.bodies) == 1 and src["origin"] == "part", "a part file becomes an assembly of one component")
    try:
        cc.source_from_text("this is not json", "Bad", "part")
        ok(False, "text that is not a part is refused")
    except cc.ChainError:
        ok(True, "text that is not a part is refused")


def check_lock_output(T, cc):
    import asm_model as am
    print("\n--- 4. solve, lock, out of date, output", flush=True)
    p = cc.new_project("Free")
    p["path"] = {"mode": "line", "points": [[-90, 0, 0], [90, 0, 0]]}
    p["link"]["wire"] = 4.0
    p["count"] = {"mode": "fit", "n": 30}
    t = time.time()
    res = cc.solve(p)
    n = res["count"]
    ok(res["check"]["ok"] and len(res["links"]) == n, f"a free chain pinned at the two ends of a straight path hangs and the checks pass ({n} links, {time.time() - t:.1f} s; {res['check']['problems']})")
    x = res["x"]
    ok(x[:, 2].min() < -20 and np.linalg.norm(x[0] - [-90, 0, 0]) < 14 / 2 and np.linalg.norm(x[-1] - [90, 0, 0]) < 14 / 2, f"it sags below its pins and both ends are within half a link of them (lowest {x[:, 2].min():.1f} mm)")
    A, W, Z = res["frames"]
    R = np.stack([A, W, Z], axis=2)
    ok(np.allclose(np.einsum("nij,nik->njk", R, R), np.eye(3), atol=1e-6) and np.allclose(np.linalg.det(R), 1.0, atol=1e-6), "every link has a proper frame (axis, width, normal: orthonormal, right-handed)")
    for a, b in zip(res["links"][:-1], res["links"][1:]):
        if np.linalg.norm(np.array(a["pos"]) - b["pos"]) > 1.02 * 14.0:
            ok(False, "two neighbours are further apart than a link is long")
            break
    else:
        ok(True, "neighbours are never further apart than the length of a link")
    try:
        cc.lock(p, {"check": {"ok": False, "problems": ["a made-up problem"]}, "links": res["links"]})
        ok(False, "a result with problems is not locked")
    except cc.ChainError as ex:
        ok("made-up" in str(ex), "a result with problems is not locked (unless forced)")
    cc.lock(p, res)
    ok(cc.status(p)[0] == "locked" and p["lock"]["count"] == n, f"locked: {cc.status(p)[1]}")
    # what the lock depends on
    for label, change, word in (("the path", lambda q: q["path"]["points"].__setitem__(0, [-91, 0, 0]), "the path"),
                                ("the wire", lambda q: q["link"].__setitem__("wire", 4.5), "the link"),
                                ("the pins", lambda q: q["pins"][0].__setitem__("point", [-90, 1, 0]), "the pins"),
                                ("the floor", lambda q: q["contacts"]["floor"].__setitem__("on", True), "the contacts"),
                                ("gravity", lambda q: q.__setitem__("gravity", [0, 0, 1]), "gravity"),
                                ("the input", lambda q: q.__setitem__("source", cc.source_from_text(cc.example_assembly(), "Posts", "assembly")), "the input assembly")):
        q = json.loads(json.dumps(p))
        change(q)
        st, text = cc.status(q)
        ok(st == "stale" and word in text, f"changing {label} makes the lock out of date: '{text}'")
    q = json.loads(json.dumps(p))
    q["path"]["points"] = [[float(v) for v in pt] for pt in q["path"]["points"]]
    q["link"]["wire"] = int(q["link"]["wire"])
    ok(cc.status(q)[0] == "locked", "a number typed as 90 and the same one stored as 90.0 are the same chain (the lock does not go out of date)")
    q = json.loads(json.dumps(p))
    q["solve"]["steps"] = 100
    q["output"]["chain_only"] = True
    q["name"] = "Another name"
    ok(cc.status(q)[0] == "locked", "the solver's limits, the output choice and the name do not")
    # the output
    out, errs = cc.make_output(p)
    ok(out is not None and not errs and len(out["components"]) == n, f"the output has the {n} links")
    ok(len(out["parts"]) == 1 and all(c["path"] == out["components"][0]["path"] for c in out["components"]), "all of them are instances of ONE link part")
    a = am.Assembly.from_json(json.dumps(out))
    ok(len(a.components) == n and all(am.is_embedded(c["path"]) for c in a.components), "it loads as an assembly with the part inside it (no file)")
    c0 = out["components"][0]
    ok(np.allclose(c0["pos"], res["links"][0]["pos"], atol=1e-3) and np.allclose(c0["rv"], res["links"][0]["rv"], atol=1e-6) and c0.get("fixed"), "the links are at the locked positions, fixed")
    ok(cc.output_name(p) == "Free", "the output is named after the project")
    # with an input
    pe = cc.example_project()
    pe["lock"] = {"links": res["links"], "count": n, "inputs": {}, "sig": "", "check": {}}
    out2, _ = cc.make_output(pe)
    ok(len(out2["components"]) == 3 + n and len(out2["parts"]) == 4, f"with an input assembly the output keeps it ({len(out2['components'])} components, {len(out2['parts'])} parts)")
    pe["output"]["chain_only"] = True
    out3, _ = cc.make_output(pe)
    ok(len(out3["components"]) == n and len(out3["parts"]) == 1, "'chain only' leaves the input out")
    cc.unlock(p)
    out4, errs4 = cc.make_output(p)
    ok(out4 is None and "chain" in errs4, f"an unlocked chain gives no output ({errs4})")
    return res


def check_link_part(cc):
    import exchange
    print("\n--- 5. the link part", flush=True)
    for style in ("short", "standard", "long", "stud"):
        p = cc.new_project("L")
        p["link"].update({"style": style, "wire": 5.0})
        lk = cc.link_params(p)
        part = cc.link_part(p)
        ok(part["features"] and part["features"][0]["kind"] == "imported", f"{style}: the link part is one imported solid")
        s = cc.link_solid(lk["d"], lk["li"], lk["wi"], lk["stud"])
        r = lk["d"] / 2
        rc = (lk["wi"] + lk["d"]) / 2                                  # the radius of the wire's centreline at the ends
        straight = max(lk["li"] - 2 * rc + lk["d"], 0.0)               # the length of each straight side of the centreline
        vol_expect = math.pi * r * r * (2 * straight + 2 * math.pi * rc)
        ok(s.is_valid and s.volume > 0, f"{style}: the solid is valid, volume {s.volume:.0f} mm3")
        if not lk["stud"]:
            ok(abs(s.volume - vol_expect) < 0.03 * vol_expect, f"{style}: the volume is the wire's (a tube of {lk['d']:g} mm round the stadium): {s.volume:.0f} vs {vol_expect:.0f}")
        bb = s.bounding_box()
        ok(abs(bb.size.X - (lk["li"] + 2 * lk["d"])) < 0.05 * lk["li"] and abs(bb.size.Y - (lk["wi"] + 2 * lk["d"])) < 0.05 * lk["li"],
           f"{style}: the link is {bb.size.X:.1f} x {bb.size.Y:.1f} mm over the wire")


def check_keys(cc):
    import copy
    from scipy.interpolate import splprep, splev
    print("\n--- 5b. key links on the path", flush=True)
    pts = [[-260, 0, 45], [-150, 0, -112], [0, 0, -203], [150, 0, -112], [260, 0, 45]]
    p = cc.new_project("K")
    p["path"] = {"mode": "spline", "points": [list(q) for q in pts]}
    p["link"].update({"wire": 8.0, "len": 36.0, "wid": 20.0})
    ks = cc.keys_of(p)
    ok(len(ks) == 5 and all(not cc.key_is_set(k) for k in ks) and "keys" not in p["path"], "a path of five points has five automatic key links and keeps no list of its own")
    q = np.array(pts, float)
    d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
    tck, _u = splprep(q.T, u=d / d[-1], k=3, s=0)
    old = np.array(splev(np.linspace(0, 1, 500), tck)).T
    ok(np.allclose(cc.path_polyline(p), old, atol=1e-9), "with no key of its own the path is the same smooth curve as before")
    h0 = cc.to_json(p)
    ok("keys" not in json.loads(h0)["path"], "and the saved project has no list of keys")
    sig0 = cc.inputs_of(p)
    cc.set_key(p, 2, hold="free")
    ok("keys" not in p["path"] and cc.inputs_of(p) == sig0, "setting a key to what it already is changes nothing (no list of keys, same inputs)")
    dir0 = cc.key_directions(p).copy()
    cc.set_key(p, 2, turn=[40.0, 0.0])
    ok("keys" in p["path"] and cc.inputs_of(p) != sig0, "a turn is a key of its own, and it changes the inputs (a lock would go out of date)")
    dir1 = cc.key_directions(p)
    ang = math.degrees(math.acos(float(np.clip(np.dot(dir0[2], dir1[2]), -1, 1))))
    ok(abs(ang - 40.0) < 0.5 and np.allclose(dir0[[0, 1, 3, 4]], dir1[[0, 1, 3, 4]], atol=1e-9), f"a heading of 40 turns the direction at that key by {ang:.1f} deg and no other")
    poly = cc.path_polyline(p)
    j = int(np.argmin(np.linalg.norm(poly - np.array(pts[2], float), axis=1)))
    ok(np.linalg.norm(poly[j] - np.array(pts[2], float)) < 2.0 and np.linalg.norm(poly[0] - q[0]) < 1e-6 and np.linalg.norm(poly[-1] - q[-1]) < 1e-6, "the curve with a turned key still goes through every point")
    cc.set_key(p, 2, turn=[0.0, 0.0], pull=1.5)
    ok(cc.key_is_set(cc.keys_of(p)[2]), "a pull of its own is a key of its own")
    cc.reset_key(p, 2)
    ok("keys" not in p["path"] and np.allclose(cc.path_polyline(p), old, atol=1e-9), "Back to automatic: no list of keys and the old curve again")
    cc.set_key(p, 1, turn=[10.0, 0.0])
    cc.add_point(p, [10.0, 20.0, -150.0], index=2)
    ks = cc.keys_of(p)
    ok(len(ks) == 6 and ks[1]["turn"] == [10.0, 0.0] and not cc.key_is_set(ks[2]) and len(p["path"]["keys"]) == 6, "a point added between two keeps the keys with their points")
    cc.remove_point(p, 2)
    ok(len(cc.keys_of(p)) == 5 and cc.keys_of(p)[1]["turn"] == [10.0, 0.0] and len(p["path"]["keys"]) == 5, "and taken away again")
    cc.remove_point(p, 1)
    ok(len(p["path"]["points"]) == 4 and "keys" not in p["path"], "the key that had the turn goes with its point, and with nothing left set the list goes too")
    cc.clear_points(p)
    ok(p["path"]["points"] == [] and "keys" not in p["path"], "Clear takes all of them")
    # layout
    p = cc.new_project("K")
    p["path"] = {"mode": "spline", "points": [list(q_) for q_ in pts]}
    p["link"].update({"wire": 8.0, "len": 36.0, "wid": 20.0})
    lk = cc.link_params(p)
    lay = cc.path_layout(p)
    n = lay["n"]
    ok(n == cc.link_count(p) and len(lay["x0"]) == n and int(lay["counts"].sum()) == n - 1 and (lay["counts"] >= 1).all(), f"the layout has {n} links, the counts between the keys add up to {n - 1} ({list(map(int, lay['counts']))})")
    ok(lay["kn"][0] == 0 and lay["kn"][-1] == n - 1 and all(np.allclose(lay["x0"][lay["kn"][i]], pts[i]) for i in range(5)), "the key links are links, and each lies on its point")
    ok(len(lay["stretch"]) == 4 and len(lay["bend"]) == 4 and (lay["bend"] >= 0).all(), "a stretch and a bend are given for each stretch of chain")
    lo, hi = cc.bend_limits(lk)
    ok(8.0 < lo < hi < 60.0, f"the bend the wires allow: {lo:.1f} to {hi:.1f} deg")
    pp = copy.deepcopy(p)
    pp["path"]["points"] = [[0, 0, 0], [30, 0, 0], [60, 0, 0], [90, 0, 0], [120, 0, 0], [150, 0, 0]]
    try:
        cc.path_layout(pp, n=4)
        ok(False, "more key links than links is refused")
    except cc.ChainError as ex:
        ok("key link" in str(ex), f"more key links than links is refused ('{str(ex)[:70]}')")
    # a locked key link is a held link
    p["path"]["keys"] = [dict(hold="free"), dict(hold="free"), dict(hold="lock", turn=[0.0, 0.0], roll=None), dict(hold="free"), dict(hold="free")]
    held = cc.pins_mm(p, n)
    lock = [h for h in held if h["mode"] == "lock"]
    ok(len(lock) == 1 and lock[0]["k"] == int(lay["kn"][2]) and np.allclose(lock[0]["P"], pts[2]) and lock[0]["dir"] is not None, "a locked key link holds its link at its point, with the direction of the path")
    p["path"]["keys"][2]["roll"] = 30.0
    lk2 = [h for h in cc.pins_mm(p, n) if h["mode"] == "lock"][0]
    ok(lk2["axis"] is not None and abs(np.linalg.norm(lk2["axis"]) - 1.0) < 1e-6, "a roll gives the held link the way it faces")
    # the project file keeps the keys
    p["path"]["keys"][1] = dict(turn=[12.0, -5.0], pull=1.3, hold="free")
    q2 = cc.from_json(cc.to_json(p))
    ok(cc.keys_of(q2) == cc.keys_of(p), "saved and read back the keys are the same")
    # the solver starts where the layout puts the links
    p3 = cc.new_project("S")
    p3["path"] = {"mode": "spline", "points": [[-90, 0, 0], [0, 0, -30], [90, 0, 0]]}
    p3["link"]["wire"] = 4.0
    p3["path"]["keys"] = [dict(hold="free"), dict(hold="lock"), dict(hold="free")]
    p3["pins"] = [{"link": "start", "hold": "pin"}, {"link": "end", "hold": "pin"}]
    job = cc.prepare(p3)
    ok(len(job["x0"]) == job["n"] and any(h["mode"] == "lock" for h in job["pins"]), f"a job starts from the layout ({job['n']} links) and holds the locked key link")
    try:
        cc.cs.hang(job["poly"], job["lk"]["d"], job["lk"]["li"], job["lk"]["wi"], 0.0, job["n"], job["pins"], [], start=job["x0"][:-1])
        ok(False, "a start with the wrong number of links is refused")
    except cc.cs.ChainError as ex:
        ok("start positions" in str(ex), f"a start with the wrong number of links is refused ('{str(ex)[:60]}')")
    res = cc.run_job(job)
    kn = int(cc.path_layout(p3)["kn"][1])
    ok(res["check"]["ok"] and np.linalg.norm(res["x"][kn] - [0, 0, -30]) < 3.0, f"the chain comes to rest with the key link where it was locked (off by {np.linalg.norm(res['x'][kn] - [0, 0, -30]):.2f} mm; {res['check']['problems']})")
    # what a drag of a key link in the view needs (chain_drag.py): the turn that gives a direction, the roll that gives a flat side, the bend of each link
    pk = cc.new_project("D")
    pk["path"] = {"mode": "spline", "points": [[-90, 0, 0], [-30, 20, -30], [30, -10, -40], [90, 0, 0]]}
    rng = np.random.default_rng(3)
    worst = 0.0
    for i in range(4):
        for _ in range(60):
            h, t = rng.uniform(-80, 80), rng.uniform(-45, 45)
            cc.set_key(pk, i, turn=[h, t])
            h2, t2 = cc.turn_for(pk, i, cc.key_directions(pk)[i])
            worst = max(worst, abs((h2 - h + 180.0) % 360.0 - 180.0), abs(t2 - t))
        cc.reset_key(pk, i)
    ok(worst < 0.01, f"turn_for is the inverse of the turn of key_directions: a direction gives back its Heading and Tilt (worst {worst:.4f} deg over 240 turns)")
    ok(all(np.allclose(cc.auto_direction(pk, i), cc.key_directions(pk)[i]) for i in range(4)), "auto_direction is the direction with no turn of its own")
    pl = cc.new_project("L")
    pl["path"] = {"mode": "line", "points": [[0, 0, 0], [100, 0, 0], [100, 50, 0]]}
    ok(cc.auto_direction(pl, 1) is None and cc.turn_for(pl, 1, [1, 0, 0]) is None, "a straight-line path has no direction to turn")
    dr = cc._heading_tilt(np.array([1.0, 0.2, 0.1]) / np.linalg.norm([1.0, 0.2, 0.1]), 25.0, -10.0)
    ok(all(abs(cc.roll_for(dr, cc.flat_axis(dr, r)) - r) < 1e-6 and abs(float(cc.flat_axis(dr, r) @ dr)) < 1e-9 for r in (0.0, 30.0, -120.0, 170.0)), "roll_for is the inverse of flat_axis, and the flat side is across the direction")
    pq = copy.deepcopy(pk)
    cc.set_key(pq, 1, hold="lock", roll=45.0)
    lock0 = [h for h in cc.pins_mm(pq, cc.link_count(pq)) if h["mode"] == "lock"][0]
    ok(np.allclose(lock0["axis"], cc.flat_axis(cc.key_directions(pq)[1], 45.0)), "flat_axis is what a locked key link's roll means (the flat side pins_mm holds)")
    bb = cc.joint_bends(np.array([[0, 0, 0], [1, 0, 0], [2, 1, 0], [2, 2, 0.0]]))
    ok(np.allclose(bb, [0, 45, 45, 0]), f"joint_bends: the angle between the chord into a link and the one out of it, 0 at the ends ({bb})")
    lay_k = cc.path_layout(pk)
    ok(abs(float(cc.joint_bends(lay_k["x0"]).max()) - float(lay_k["bend"].max())) < 1e-9, "and it is what the Bend column takes its largest value from")
    # what the one Chain page needs: a held link on a path point is where the layout puts it; how far apart the links start; how many links a path takes; heading and tilt
    pa = cc.new_project("A")
    pa["path"] = {"mode": "spline", "points": [[-260, 0, 45], [-150, 0, -112], [0, 0, -203], [150, 0, -112], [260, 0, 45]]}
    pa["link"].update({"wire": 8.0, "len": 36.0, "wid": 20.0})
    cpt = [-90.0, 5.0, -140.0]
    pa["path"]["points"].insert(2, list(cpt))
    pin_s, pin_e = {"link": "start", "point": None, "axis": None}, {"link": "end", "point": None, "axis": None}
    pin_c = {"link": 10, "point": list(cpt), "axis": None, "centre": list(cpt)}
    P1, P3 = [-150.0, 0.0, -112.0], [0.0, 0.0, -203.0]
    pa["pins"] = [pin_s, pin_e]
    la0 = cc.path_layout(pa)
    pa["pins"] = [pin_s, pin_c, pin_e]
    la1 = cc.path_layout(pa)
    ok(int(la1["kn"][2]) == 10 and np.allclose(la1["x0"][10], cpt, atol=1e-6) and int(la1["counts"].sum()) == la1["n"] - 1 and (la1["counts"] >= 1).all(),
       f"a held link whose centre is on a path point is laid on it (the point is link 11 of {la1['n']}; without the pin it is link {int(la0['kn'][2]) + 1})")
    ok(int(la1["kn"][2]) != int(la0["kn"][2]), "(the pin is what moved it)")
    pa["pins"] = [pin_s, dict(pin_c, centre=[cpt[0] + 1.0, cpt[1], cpt[2]]), pin_e]
    ok(int(cc.path_layout(pa)["kn"][2]) == int(la0["kn"][2]), "a centre that is not on a path point does nothing")
    pa["pins"] = [pin_s, {"link": 3, "point": P1, "axis": None, "centre": P1}, {"link": 4, "point": P3, "axis": None, "centre": P3}, pin_e]
    try:
        cc.path_layout(pa)
        ok(False, "two held links too close for the points between them are refused")
    except cc.ChainError as ex:
        ok("too close" in str(ex), f"a held link too close to the next for the points between them is refused ('{str(ex)[:70]}')")
    pa["pins"] = [pin_s, pin_c, {"link": 25, "point": P1, "axis": None, "centre": P1}, pin_e]
    la2 = cc.path_layout(pa)
    ok(int(la2["kn"][1]) == 25 and int(la2["kn"][2]) > 25, f"held links that do not rise along the path are left out (the first along the path counts: point 2 is link {int(la2['kn'][1]) + 1})")
    pa["pins"] = [pin_s, pin_c, pin_e]
    ok(cc.held_links(pa, la1["n"]) == {0: "pin", 10: "pin", la1["n"] - 1: "pin"}, f"held_links: the links the chain holds ({cc.held_links(pa, la1['n'])})")
    pa["pins"] = [pin_s, dict(pin_c, hold="lock", dir=[1.0, 0.0, 0.0]), pin_e]
    ok(cc.held_links(pa, la1["n"])[10] == "lock", "a lock is a lock")
    pa["pins"] = [pin_s, pin_e]
    sp = cc.spacing_stats(pa)
    lka = cc.link_params(pa)
    ok(sp["n"] == cc.link_count(pa) and sp["taut"] == lka["li"] and sp["min"] <= sp["mean"] <= sp["max"] and sp["closest"] == 2 * lka["d"], f"spacing_stats: n, mean, min, max, taut, closest ({sp['mean']:.2f} mm apart; taut {sp['taut']:.1f})")
    lo_a, hi_a = cc.count_bounds(pa)
    Lpath = cc.cs.path_length(cc.path_polyline(pa))
    ok(lo_a == int(np.ceil(Lpath / lka["li"])) + 1 and hi_a == int(Lpath // (2 * lka["d"])) + 1 and lo_a <= sp["n"] <= hi_a, f"count_bounds: the fewest that reach and the most the wire allows ({lo_a}..{hi_a} for {Lpath:.0f} mm)")
    pa["count"] = {"mode": "fixed", "n": lo_a}
    ok(cc.spacing_stats(pa)["mean"] <= lka["li"] + 1e-9, "the fewest links reach (no gap)")
    pa["count"] = {"mode": "fixed", "n": lo_a - 1}
    ok(cc.spacing_stats(pa)["mean"] > lka["li"], "one fewer leaves gaps: the links start further apart than taut")
    rng2 = np.random.default_rng(5)
    worst2 = 0.0
    for _ in range(200):
        h, t = rng2.uniform(-89, 89), rng2.uniform(-85, 85)
        v = cc.ht_to_dir(h, t)
        h2, t2 = cc.dir_to_ht(v)
        v2 = cc.ht_to_dir(h2, t2)
        worst2 = max(worst2, float(np.linalg.norm(np.cross(v, v2))))
    ok(worst2 < 1e-9 and abs(np.linalg.norm(cc.ht_to_dir(30, 10)) - 1) < 1e-12, f"heading and tilt give a direction and back (the same line; worst {worst2:.1e})")
    ok(cc.dir_to_ht([-1.0, 0.0, 0.0]) == (0.0, 0.0) or np.allclose(cc.dir_to_ht([-1.0, 0.0, 0.0]), (0.0, 0.0)), "a direction and its opposite are one line: the heading is folded into -90..90")
    ok(np.allclose(cc.dir_to_ht([0.0, 0.0, 1.0]), (0.0, 90.0)) and np.allclose(cc.dir_to_ht([0.0, 0.0, -1.0]), (0.0, -90.0)), "straight up and down have a tilt of 90 and -90")
    # held_frames: a lock is drawn the way it says, the other links as the path gives them
    pf = json.loads(json.dumps(pa))
    pf["count"] = {"mode": "fit"}
    lay_f = cc.path_layout(pf)
    x0f = lay_f["x0"]
    fr0 = cc.cs.frames(x0f, cc.cs.width_ref(x0f))
    kf = 5
    dtarget = np.array([0.3, 0.8, 0.5]) / np.linalg.norm([0.3, 0.8, 0.5])
    pf["pins"] = [{"link": kf, "hold": "lock", "point": [float(v) for v in x0f[kf]], "dir": [float(v) for v in dtarget], "axis": [0.0, 0.0, 1.0], "centre": [float(v) for v in x0f[kf]]}]
    frh = cc.held_frames(pf, x0f, fr0)
    ok(np.allclose(frh[0][kf], dtarget, atol=1e-9) and abs(float(frh[0][kf] @ frh[2][kf])) < 1e-9 and np.allclose(np.cross(frh[0][kf], frh[1][kf]), frh[2][kf], atol=1e-9), "held_frames: a lock takes its direction, its flat side is square to it, and the frame stays right-handed")
    others = [i for i in range(len(x0f)) if i != kf]
    ok(all(np.allclose(frh[j][others], fr0[j][others]) for j in range(3)), "and every other link keeps the frame the path gives it")
    pf["pins"] = [{"link": kf, "point": [float(v) for v in x0f[kf]], "axis": None, "side": "start"}]
    ok(all(np.allclose(a_, b_) for a_, b_ in zip(cc.held_frames(pf, x0f, fr0), fr0)), "a pin does not turn its link")


def check_free(cc):
    import chain_scenes as sc
    cs = cc.cs
    print("\n--- 5c. the free orientation (experimental)", flush=True)
    x = np.c_[np.linspace(0, 100, 8), np.zeros(8), np.zeros(8)]
    A, W0, Z0 = cs.frames(x)
    A1, W1, Z1 = cs.frames(x, rho=np.zeros(8))
    ok(np.allclose(W0, W1) and np.allclose(Z0, Z1), "frames with no extra turn are the alternating frames")
    A2, W2, Z2 = cs.frames(x, rho=np.full(8, 0.3))
    ok(np.allclose((W2 * W0).sum(1), math.cos(0.3)) and np.allclose((W2 * Z2).sum(1), 0) and np.allclose(np.cross(A2, W2), Z2), "a turn of 0.3 rad about the axis keeps the frames square and turns the width by 0.3")
    geo = cs.Geometry(3.5, 1.5, 20.0)
    M = cs.pair_model(geo, True)
    lo, hi, okp = M.phi_range(np.array([0.0, math.radians(10), math.radians(60)]), np.zeros(3))
    ok(okp[0] and okp[1] and not okp[2] and 20 < lo[0] < 90 < hi[0] < 160 and (hi[1] - lo[1]) < (hi[0] - lo[0]), f"turns that clear: {lo[0]:.0f} to {hi[0]:.0f} deg straight, fewer at 10 deg of bend ({lo[1]:.0f} to {hi[1]:.0f}), none at 60")
    ok(M.pgrid[0] < 0.5 and cs.pair_model(geo).pgrid[0] == cs.P_GRID[0], "the free table reaches further in than the usual one, which is unchanged")
    lv = sc.run(sc.scene_level(), free=True)
    lb = sc.run(sc.scene_level(), free=False)
    ok(np.allclose(lv["x"], lb["x"], atol=1e-6) and lv["check"]["ok"], "a taut chain between two pins comes out the same with the free orientation")
    br = sc.run(sc.scene_bar(), free=True)
    ok(br["check"]["ok"], f"a chain over a bar is clean ({br['check']['problems']})")
    hp = sc.run(sc.scene_heap(), free=True)
    v = hp["check"]
    ok(hp["settle"]["settled"] or hp["settle"]["residual"] < 3e-3, f"a dropped chain comes to rest ({hp['settle']['steps']} steps, residual {hp['settle']['residual']:.1e})")
    ok(v["pitch_min"] < 0.75 and 0.0 < v["clearance"] < 1.5, f"and uses the freedom to sit part-way in: pitch {v['pitch_min']:.2f} to {v['pitch_max']:.2f} of a link length (the current solver keeps to 0.75; turns {v['turn_min']:.0f} to {v['turn_max']:.0f} deg)")
    ok(v["clearance"] > 0.7, f"with its wires at least 0.7 wire diameters apart ({v['clearance']:.2f}; the checks say '{(v['problems'] or ['all hold'])[0][:60]}': reported, not required, as for the heap of the usual solver)")


def check_example(T, cc):
    import asm_model as am
    print("\n--- 6. the built-in example", flush=True)
    p = cc.example_project()
    sc = cc.Scene(p["source"]["asm"])
    t = time.time()
    res = cc.solve(p, sc)
    v = res["check"]
    ok(v["ok"], f"the example comes to rest with the checks passing ({time.time() - t:.1f} s, {res['count']} links; {v['problems']})")
    ok(v["clearance"] >= cc.cs.OK_CLEAR and v["pin_miss"] < cc.cs.OK_PIN and v["penetration"] < cc.cs.OK_PEN and v["bend"] < 40, f"clearance {v['clearance']:.2f}, pins {v['pin_miss']:.2f}, penetration {v['penetration']:.2f}, bend {v['bend']:.1f}")
    x = res["x"]
    mid = x[np.argmin(np.abs(x[:, 0]))]
    ok(-250 < mid[2] < -200, f"in the middle the chain rests on the bar (a link at z = {mid[2]:.0f}; the bar's top is at -225)")
    ok(np.linalg.norm(x[0] - [-260, 0, 45]) < 12 and np.linalg.norm(x[-1] - [260, 0, 45]) < 12, "both ends hang from the pins over the posts")
    cc.lock(p, res)
    out, errs = cc.make_output(p)
    ok(out is not None and len(out["components"]) == 3 + res["count"] and not errs, f"the output: the 3 parts of the input and the {res['count']} links")
    folder = os.path.join(T, "example.chain")
    cc.save(p, folder)
    q = cc.load(folder)
    ok(cc.status(q)[0] == "locked" and q["lock"]["links"] == p["lock"]["links"], "saved and read back it is still locked, with the same links")
    out_b, _ = cc.make_output(q)
    ok(out_b == out, "and gives the same output")


def part7_suite(pool):
    import chain_scenes as sc
    print("\n--- 7. the robustness suite: 40 mixed cases on all the cores", flush=True)
    t = time.time()
    rows = pool.map(sc.run_case, sc.SUITE, chunksize=1)
    print(f"({time.time() - t:.0f} s)", flush=True)
    print("kind seed  ok  settled steps  clearance  bend  pin_miss  pen   problems")
    clean = {}
    for kind, seed, m in rows:
        clean.setdefault(kind, []).append(bool(m["ok"]))
        print(f"  {kind}  {seed:3d}  {'yes' if m['ok'] else ' NO'}   {str(m['settled'])[:1]}   {m['steps']:6d}   {m['clearance']:6.3f}  {m['bend']:5.1f}   {m['pin_miss']:5.2f}  {m['penetration']:5.2f}  {'; '.join(m['problems'])[:70]}")
    total = sum(sum(v) for v in clean.values())
    print("clean by kind: " + ", ".join(f"{k} {sum(v)}/{len(v)}" for k, v in sorted(clean.items())), flush=True)
    ok(len(rows) == 40, "40 cases were run")
    ok(total >= SUITE_FLOOR, f"{total} of 40 mixed cases come out clean (the floor is {SUITE_FLOOR}; the ones that do not are named above with what the checks found)")
    ok(all(m["clearance"] > 0.3 for _k, _s, m in rows), "and none of them is a tangle (every case has its wires at least 0.3 of a diameter apart)")
    return total


def main():
    import multiprocessing as mp
    args = sys.argv[1:]
    suite_only = "--suite-only" in args
    no_suite = "--no-suite" in args
    T = tempfile.mkdtemp(prefix="opara_chain_")
    t_all = time.time()
    try:
        ncpu = os.cpu_count() or 2
        print(f"{ncpu} cores", flush=True)
        with mp.Pool(ncpu) as pool:
            if not suite_only:
                part1_named(pool)
        if not suite_only:
            cc = check_project(T)
            check_input(T, cc)
            check_lock_output(T, cc)
            check_link_part(cc)
            check_keys(cc)
            check_free(cc)
            check_example(T, cc)
        if not no_suite:
            with mp.Pool(ncpu) as pool:
                part7_suite(pool)
    finally:
        shutil.rmtree(T, ignore_errors=True)
    print(f"\n({time.time() - t_all:.0f} s)")
    print("FAILED: " + str(len(FAILS)) + "\n  " + "\n  ".join(FAILS) if FAILS else "all ok")
    print("OK chain core" if not FAILS else "FAIL chain core")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
