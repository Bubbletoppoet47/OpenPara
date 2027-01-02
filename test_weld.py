"""Weld: a rippled bead along a joint (weld.py, the 'weld' feature in pm_model.py).  Volumes are worked out with the adaptive integrator (weld.volume): the default
volume of a solid trimmed out of B-spline surfaces can be off by half.  A flat bead is checked against a hand calculation (a triangle of a x b along the edge); a rippled
one against the flat one (the ripple moves material about, it does not make much); every result has to be one valid solid.  The split kinds (point, plane, equal parts)
give the bead of the unsplit edge; a pattern and a mirror carry the weld; the feature survives save and load; what cannot be welded is refused with the reason."""
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import math
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np
from build123d import Axis, Box, Cylinder, Pos

import exchange as ex
import pm_model as pm
import weld


def check(cond, what):
    assert cond, what
    print("  ok", what)


def near(a, b, rel, what):
    check(abs(a - b) <= rel * abs(b), f"{what}: {a:.1f} (expected {b:.1f} within {rel * 100:g} %)")


def tjoint():
    """A plate 120 x 120 x 10 (top at z = 0) with a post 10 x 60 x 50 standing on it: the joint along y at x = +5 is 60 long, 90 degrees."""
    return Pos(0, 0, -5) * Box(120, 120, 10) + Pos(0, 0, 25) * Box(10, 60, 50)


def edge_at(solid, x, length=50):
    return next(e for e in solid.edges() if abs(e.center().Z) < 1e-6 and e.length > length and abs(e.center().X - x) < 1e-6)


def build(s, edges, **spec):
    tools, mode, info = weld.make(s, edges, dict(weld.DEFAULTS, **spec), False)
    out = s
    for t in tools:
        out = out + t if mode == "add" else out - t
    return out, tools, mode, info


S = tjoint()
E = edge_at(S, 5)
V0 = weld.volume(S)

print("a flat bead: a triangle of 5 x 5 along 60 mm, and the same with the ripple")
out, tools, mode, info = build(S, [E], profile="Flat", a=5, b=5, depth=0)
check(mode == "add" and out.is_valid and len(out.solids()) == 1, "a bead is added, one valid solid")
near(weld.volume(out) - V0, 0.5 * 5 * 5 * 60, 0.01, "flat bead volume")
check(abs(info["phi"][0] - 90) < 0.5 and abs(info["phi"][1] - 90) < 0.5, f"the angle between the faces is 90 degrees {info['phi']}")
flat_c = weld.volume(build(S, [E], profile="Concave fillet", a=5, b=5, depth=0)[0]) - V0
rip, _t, _m, _i = build(S, [E], profile="Concave fillet", a=5, b=5, depth=0.5, pitch=2.0)
check(rip.is_valid and len(rip.solids()) == 1, "the rippled bead is one valid solid")
near(weld.volume(rip) - V0, flat_c, 0.03, "the ripple keeps the volume of the smooth bead")
check(weld.check_join(S, rip, _t, "add") is None, "check_join accepts it")
check(weld.check_join(S, S, _t, "add") is not None, "check_join refuses a join that added nothing")

print("every waveform gives a valid bead")
for name in weld.WAVE_NAMES:
    o = build(S, [E], wave=name, a=4, b=4, depth=0.4, pitch=2.5, sharp=20 if name != "Sine" else 0, skew=25 if name != "Sine" else 0)[0]
    check(o.is_valid and len(o.solids()) == 1 and weld.volume(o) > V0, f"{name}")

print("the three profiles, and the width and height are read on their own faces")
vols = {p: weld.volume(build(S, [E], profile=p, a=5, b=5, depth=0)[0]) - V0 for p in weld.PROFILES}
check(vols["Convex"] > vols["Flat"] > vols["Concave fillet"], f"convex > flat > concave {[round(v) for v in vols.values()]}")
wide = weld.volume(build(S, [E], profile="Flat", a=8, b=4, depth=0)[0]) - V0
near(wide, 0.5 * 8 * 4 * 60, 0.01, "a = 8 on face 1, b = 4 on face 2")

print("splits: the same bead, in runs (the ripple dips where it is split)")
whole = weld.volume(rip) - V0
for label, split, n in (("one point", {"points": [(5.0, 0.0, 0.0)]}, 2), ("a plane", {"planes": [((0, 12.0, 0), (0, 1, 0))]}, 2), ("equal parts (3)", {"equal": 3}, 3)):
    tl, md, inf = weld.make(S, [E], dict(weld.DEFAULTS, a=5, b=5, depth=0.5, pitch=2.0), False, None, None, split)
    o = S
    for t in tl:
        o = o + t
    check(o.is_valid and len(o.solids()) == 1, f"{label}: one valid solid")
    near(weld.volume(o) - V0, whole, 0.03, f"{label}: the volume is the unsplit bead's")
    check(len(inf["runs"]) in (1, n), f"{label}: {len(inf['runs'])} run(s)")

print("a closed loop of four edges is followed round, each corner mitred")
lt, lm, li = weld.make(S, [E], dict(weld.DEFAULTS, profile="Flat", a=4, b=4, depth=0), True)
lo = S
for t in lt:
    lo = lo + t
check(lm == "add" and len(li["runs"]) == 4 and lo.is_valid and len(lo.solids()) == 1, "four runs, one valid solid")
near(weld.volume(lo) - V0, 0.5 * 4 * 4 * (140 + 8 * 4 / 3), 0.01, "the loop round the post: the triangle's area x the path of its centre (Pappus), 1/3 of a outside the post")

print("a ring (the joint of a post and a plate) is one bead with no end")
post = Pos(0, 0, 25) * Cylinder(10, 50) + Pos(0, 0, -5) * Box(100, 100, 10)
ring = next(e for e in post.edges() if e.geom_type.name == "CIRCLE" and abs(e.center().Z) < 1e-6)
rt, rm, ri = weld.make(post, [ring], dict(weld.DEFAULTS, a=4, b=4, depth=0.4, pitch=2.0), True)
ro = post
for t in rt:
    ro = ro + t
check(rm == "add" and ro.is_valid and len(ro.solids()) == 1, "a ring: valid, one solid")
check(weld.check_join(post, ro, rt, "add") is None, "a ring: the join adds its bead")

print("a pipe on a pipe (the saddle): curved faces on both sides")
pipe = Cylinder(25, 120).rotate(Axis.Y, 90) + Pos(0, 0, 40) * Cylinder(12, 80)
sad = next(e for e in pipe.edges() if e.geom_type.name == "BSPLINE")
st, sm, si = weld.make(pipe, [sad], dict(weld.DEFAULTS, a=3, b=3, depth=0.3, pitch=2.0), True)
so = pipe
for t in st:
    so = so + t
check(sm == "add" and so.is_valid and len(so.solids()) == 1 and weld.check_join(pipe, so, st, "add") is None, f"saddle: valid, one solid, angle {si['phi'][0]:.0f} to {si['phi'][1]:.0f}")

print("past 180 degrees the weld is a round: the corner's material goes")
blk = Box(60, 60, 40)
oe = next(e for e in blk.edges() if abs(e.center().X - 30) < 1e-6 and abs(e.center().Y - 30) < 1e-6)
ot, om, oi = weld.make(blk, [oe], dict(weld.DEFAULTS, a=6, b=6), False)
oo = blk
for t in ot:
    oo = oo - t
check(om == "cut" and oi["kind"] == "round" and weld.volume(oo) < weld.volume(blk) and oo.is_valid, f"an outside corner is rounded ({oi['phi'][0]:.0f} degrees)")

print("what cannot be welded is refused, and says why")
def refused(s, edges, **spec):
    try:
        weld.make(s, edges, dict(weld.DEFAULTS, **spec), False)
    except weld.WeldError as ex_:
        return str(ex_)
    return None
check("greater than 0" in (refused(S, [E], a=0) or ""), "a width of 0")
check("greater than 0" in (refused(S, [E], pitch=0) or ""), "a pitch of 0")
check("negative" in (refused(S, [E], depth=-1) or ""), "a negative depth")
check("unknown waveform" in (refused(S, [E], wave="Zigzag") or ""), "an unknown waveform")
check(refused(S, []) is not None, "no edge")

print("the feature in a part: rebuild, status, the numbers the panel shows")
d = pm.Document()
d.add(pm.new_feature("imported", brep=ex.pack(S), source="t.step", name="T"))
d.rebuild()
s0 = d.solid
e = edge_at(s0, 5)
w = d.add(pm.new_feature("weld", edges=[d.edge_ref(e, s0)], auto=False, a="5", b="5", depth="0.4", pitch="2.5"))
d.rebuild()
check(d.status[w["id"]] == "ok" and w["name"] == "Weld1", f"status ok, named {w['name']}")
res = d.ext_out[w["id"]]
check(res["kind"] == "bead" and res["runs"] == 1 and res["segments"] == 1 and abs(res["length"] - 60) < 1e-6, f"runs, segments, length {res['runs']} {res['segments']} {res['length']}")
check(len(res["arrows"]) == 1 and abs(res["arrows"][0][2]) > 1, "one travel arrow")
dv = weld.volume(d.solid) - weld.volume(s0)
check(d.solid.is_valid and dv > 0, f"the part grew by {dv:.1f}")

print("the edge has to be given; a missing edge says what to do")
w2 = d.add(pm.new_feature("weld", edges=[], a="5", b="5"))
d.rebuild()
check(pm.WELD_WAITING in d.status[w2["id"]], f"waiting text: {d.status[w2['id']]}")
d.features.remove(w2)

print("the values are read as formulas (a Global), and a bad value is reported")
d.params["Leg"] = "6"
w["a"] = "Leg"
d.rebuild()
check(d.status[w["id"]] == "ok", "a = Leg (a Global)")
near(weld.volume(d.solid) - weld.volume(s0), dv * 6 / 5, 0.03, "a wider bead is bigger (a 6 mm leg against a 5 mm one)")
w["a"] = "5"
w["pitch"] = "0"
d.rebuild()
check(d.status[w["id"]].startswith("error"), f"pitch 0: {d.status[w['id']]}")
w["pitch"] = "2.5"
d.rebuild()
check(d.status[w["id"]] == "ok", "and back")

print("a mirror carries the weld to the other side of the part")
m = d.add(pm.new_feature("mirror", plane={"base": "Right"}, features=[w["id"]], source="features"))
d.rebuild()
check(d.status[m["id"]] == "ok", "the mirror builds")
dv2 = weld.volume(d.solid) - weld.volume(s0)
near(dv2, 2 * dv, 0.02, "two beads")
check(d.solid.is_valid and len(d.solid.solids()) == 1, "one valid solid")

print("a linear pattern carries it to the second post, 40 mm along")
d2 = pm.Document()
plate = Pos(0, 0, -5) * Box(200, 60, 10) + Pos(0, 0, 25) * Box(10, 60, 50) + Pos(40, 0, 25) * Box(10, 60, 50)
d2.add(pm.new_feature("imported", brep=ex.pack(plate), source="p.step", name="P"))
d2.rebuild()
p0 = d2.solid
e2 = edge_at(p0, 5, 50)
w3 = d2.add(pm.new_feature("weld", edges=[d2.edge_ref(e2, p0)], auto=False, a="4", b="4", depth="0.3", pitch="2"))
d2.rebuild()
one = weld.volume(d2.solid) - weld.volume(p0)
pt = d2.add(pm.new_feature("pattern", ptype="linear", features=[w3["id"]], source="features", dir1="X", count="2", spacing="40"))
d2.rebuild()
check(d2.status[pt["id"]] == "ok", f"pattern: {d2.status[pt['id']]}")
near(weld.volume(d2.solid) - weld.volume(p0), 2 * one, 0.02, "the second joint is welded like the first")

print("save and load")
js = d.to_json()
d3 = pm.Document.from_json(js)
d3.rebuild()
wl = next(f for f in d3.features if f["kind"] == "weld")
check(d3.status[wl["id"]] == "ok" and abs(weld.volume(d3.solid) - weld.volume(d.solid)) < 1.0, "the loaded part builds the same weld")
check(wl["edges"] and wl["a"] == "5" and wl["pitch"] == "2.5", "the feature's fields came back")

print("suppress: the weld goes, the part is what it was")
d4 = pm.Document()
d4.add(pm.new_feature("imported", brep=ex.pack(S), source="t.step", name="T"))
d4.rebuild()
e4 = edge_at(d4.solid, 5)
w4 = d4.add(pm.new_feature("weld", edges=[d4.edge_ref(e4, d4.solid)], auto=False, a="5", b="5", depth="0"))
d4.rebuild()
check(weld.volume(d4.solid) > V0 + 100, "built")
w4["suppressed"] = True
d4.rebuild()
check(abs(weld.volume(d4.solid) - V0) < 1.0, "suppressed: the part is what it was")

print("\nall weld checks passed")
