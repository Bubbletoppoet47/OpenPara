"""Names in the add-ons that keep a face, edge or point of a part: Fencing Generator (a pick of a face / edge of a body) and the Constraint Lab (its own mate engine).  The part is changed (every parameter of
naming_cases.plate_holes and rounded_box, several at once), and a pick made on the first version must find the SAME face on every later one - the one the part's roles say - or say that it is gone
(FenceError / MateError); with no names (a pick of an old file) it still finds what the position says.  No Qt."""
import faulthandler; faulthandler.dump_traceback_later(200, exit=True)
import os
import sys
import types

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "shared"), os.path.join(HERE, "addons_src", "fence"), os.path.join(HERE, "dev_addons", "constraint_lab")]
import numpy as np

import fence_core as fc
import lab_engine as le
import naming_cases as nc


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    assert cond, msg


def body_of(doc, cid="C1"):
    return types.SimpleNamespace(id=cid, solid=doc.solid)


def same_el(a, b):
    return a == b


# ----------------------------------------------------------------------------------------------------------------------------- Fencing Generator
EDITS = [{"T": 16.0}, {"T": 30.0}, {"OFF": 6.0}, {"OFF": 14.0}, {"D": 9.0}, {"W": 60.0}, {"W": 120.0, "H": 70.0}, {"CB": 5.0}, {"W": 100.0, "T": 20.0, "OFF": 12.0, "D": 4.0}]
base = nc.build("plate_holes")
body = body_of(base)
roles = {"top": nc.role_top, "bottom": nc.role_bottom, "hole": lambda s: nc.role_holes(s)[-1], "hole0": lambda s: nc.role_holes(s)[0], "side": lambda s: nc.role_side(s, 0, 1)}
picks = {k: fc.face_pick(body, r(base.solid)) for k, r in roles.items()}
check(all(p["r"].get("name") for p in picks.values()), f"a Fencing Generator pick of a face carries its names: {[p['r']['name'][0] for p in picks.values()]}")
n = 0
for ed in EDITS + [{}]:
    d = nc.build("plate_holes", **ed)
    for k, role in roles.items():
        got = fc.find_face(d.solid, picks[k]["r"])
        n += 1
        check(same_el(got, role(d.solid)), f"Fencing Generator {k} {ed}: the same face as the part's roles say")
edge0 = [e for e in base.solid.edges() if e.geom_type.name == "CIRCLE"][-1]
epick = fc.edge_pick(body, edge0)
for ed in EDITS[:6]:
    d = nc.build("plate_holes", **ed)
    got = fc.find_edge(d.solid, epick["r"])
    check(got.geom_type.name == "CIRCLE" and abs(got.radius - [e for e in d.solid.edges() if e.geom_type.name == "CIRCLE" and abs(e.center().Z - got.center().Z) < 1e-6 and (abs(e.center().X - got.center().X) < 1e-6)][0].radius) < 1e-9,
          f"Fencing Generator edge {ed}: found, a circle of radius {got.radius:.2f}")
flat = nc.build("plate", W=80.0, H=50.0, T=12.0)
try:
    fc.find_face(flat.solid, picks["hole"]["r"])
    check(False, "a hole that is gone is reported")
except fc.FenceError as ex:
    check("no longer exists" in str(ex), f"Fencing Generator: a hole that is gone says so ({ex})")
# a pick of an old file (no names): found by where it was
old = {k: {kk: vv for kk, vv in p["r"].items() if kk in ("c", "g", "n")} for k, p in picks.items()}
for k, role in roles.items():
    check(same_el(fc.find_face(base.solid, old[k]), role(base.solid)), f"Fencing Generator {k}: a pick without names (an old file) finds its face by place")
old_round = {"c": list(picks["hole"]["r"]["c"]), "g": "CYLINDER"}                       # (old picks of round faces had n = None, or no n at all)
check(same_el(fc.find_face(base.solid, old_round), roles["hole"](base.solid)), "Fencing Generator: an old pick of a round face (no n) is found")
print(f"{n} Fencing Generator lookups")

# ----------------------------------------------------------------------------------------------------------------------------- the Constraint Lab
lab_roles = {"hole": lambda s: nc.role_holes(s)[-1], "top": nc.role_top, "side": lambda s: nc.role_side(s, 0, 1)}
lrefs = {k: {"k": "face", "c": "C1", "r": le.face_ref(r(base.solid), base.solid)} for k, r in lab_roles.items()}
check(all(r["r"].get("name") for r in lrefs.values()), "a Lab reference made with the part's solid carries names")
plain = {k: {"k": "face", "c": "C1", "r": le.face_ref(r(base.solid))} for k, r in lab_roles.items()}
check(all(not r["r"].get("name") for r in plain.values()), "and one made without it (an old caller) carries none")
for ed in EDITS + [{}]:
    d = nc.build("plate_holes", **ed)
    for k, role in lab_roles.items():
        ent = le.local_entity(lrefs[k], d.solid)
        want = le.face_entity(role(d.solid))
        n += 1
        same = all(np.allclose(ent[f], want[f], atol=1e-6) if isinstance(want[f], np.ndarray) else ent[f] == want[f] for f in want)
        check(same, f"Constraint Lab {k} {ed}: the geometry of the same face ({ent['t']})")
try:
    le.local_entity(lrefs["hole"], flat.solid)
    check(False, "a hole that is gone is refused")
except le.MateError as ex:
    check("no longer exists" in str(ex), f"Constraint Lab: a hole that is gone is refused ({ex})")
for k, role in lab_roles.items():                                                        # old references (no names) still work where nothing moved
    ent = le.local_entity(plain[k], base.solid)
    want = le.face_entity(role(base.solid))
    check(ent["t"] == want["t"], f"Constraint Lab {k}: a reference without names still finds its face where it was")
# the round box: a fillet face, an edge and a point
rb = nc.build("rounded_box")
corner = nc.role_corner_cyl(rb.solid)
rref = {"k": "face", "c": "C1", "r": le.face_ref(corner, rb.solid)}
for ed in ({"R": 2.0}, {"R": 7.0}, {"L": 80.0, "Wd": 60.0}, {"Hh": 40.0, "C": 2.0}):
    d = nc.build("rounded_box", **ed)
    ent, want = le.local_entity(rref, d.solid), le.face_entity(nc.role_corner_cyl(d.solid))
    check(np.allclose(ent["p"], want["p"], atol=1e-6) and np.allclose(ent["d"], want["d"], atol=1e-6) and abs(ent["r"] - want["r"]) < 1e-9, f"Constraint Lab round corner {ed}: the same fillet face (axis through {np.round(ent['p'], 2)}, r {ent['r']:.2f})")
pt = nc.role_corner_point(rb.solid, 1, 1, 1)
pref = {"k": "vertex", "c": "C1", "r": le.vertex_ref(pt, rb.solid)}
for ed in ({"L": 70.0}, {"Hh": 33.0}, {"L": 70.0, "Wd": 40.0, "Hh": 33.0}):
    d = nc.build("rounded_box", **ed)
    ent = le.local_entity(pref, d.solid)
    want = nc.role_corner_point(d.solid, 1, 1, 1).center()
    check(np.allclose(ent["p"], [want.X, want.Y, want.Z], atol=1e-6), f"Constraint Lab point {ed}: the same corner {np.round(ent['p'], 2)}")
print("OK naming addons")
