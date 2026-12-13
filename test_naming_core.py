"""Persistent names for faces, edges and points (naming.py, naming_tool.py): what a name is made of, how it is carried through Booleans, fillets, patterns and mirrors, how a reference
is made and found again (by name, by an alias, by shape) and what it says when it cannot be."""
import faulthandler; faulthandler.dump_traceback_later(170, exit=True)
import copy
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from build123d import Box, Cylinder, Pos

import naming as nmg
import naming_cases as nc
import pm_model as pm


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    assert cond, msg


def names_of(d):
    nm = nmg.names_of(d.solid)
    return {f: list(nm.of(f)) for f in d.solid.faces()}


def face_named(d, name):
    nm = nmg.names_of(d.solid)
    hit = nm.inverse().get(name)
    assert hit and len(hit) == 1, (name, hit)
    return hit[0]


# ---------------------------------------------------------------------------------------------------------- the names of a plain extrude
d = nc.build("plate")
nm = nmg.names_of(d.solid)
allnames = sorted(n for ns in names_of(d).values() for n in ns)
check(allnames == ["F2/cap0", "F2/cap1", "F2/side/ln5", "F2/side/ln6", "F2/side/ln7", "F2/side/ln8"], f"a plate: every face is named by its feature and the sketch line that made it {allnames}")
check(nmg.names_of(d.solid) is not None and all(len(ns) == 1 for ns in names_of(d).values()), "one name per face, none weak")
top = face_named(d, "F2/cap1")
check(abs(top.center().Z - 10.0) < 1e-9, "the far end of the extrude is cap1 (the top)")
check(abs(face_named(d, "F2/cap0").center().Z) < 1e-9, "the start of the extrude is cap0 (the sketch plane)")
# a name does not change when the feature's size changes
d2 = nc.build("plate", T=25.0, W=71.0)
check(sorted(n for ns in names_of(d2).values() for n in ns) == allnames, "the same names after a thicker, wider plate")
check(abs(face_named(d2, "F2/cap1").center().Z - 25.0) < 1e-9, "the top is still cap1 (now at 25)")

# ---------------------------------------------------------------------------------------------------------- a boss on a face: faces that merge keep every name
d = nc.build("plate_block")
n = names_of(d)
check(sum(1 for ns in n.values() if ns) == len(n), "every face of plate + block is named")
check("F2/cap1" in [x for ns in n.values() for x in ns], "the plate's top keeps its name with the block on it")
check(len({x for ns in n.values() for x in ns if x.startswith("F4/")}) == 5, "the block's four sides and top carry the block's name (its bottom face is gone)")
# two coplanar faces merged by the Boolean carry both names: a plate and a second plate of the same thickness side by side
d = pm.Document()
nc.boss(d, nc.mk(d, {"base": "Top"}, nc.rect(30, 30, -15, 0)), 10)
nc.boss(d, nc.mk(d, {"base": "Top"}, nc.rect(30, 30, 15, 0)), 10)
tops = [ns for ns in names_of(d).values() if any(x.endswith("/cap1") for x in ns)]
check(len(tops) == 1 and sorted(tops[0]) == ["F2/cap1", "F4/cap1"], f"two plates fused: the one top face has both names {tops}")
# the top face is found by either name
t_ref = nmg.face_ref(d.solid, face_named(d, "F2/cap1"))
check(set(t_ref["name"]) == {"F2/cap1", "F4/cap1"}, "a reference to it keeps both names")
r = nmg.resolve_face({**t_ref, "name": ["F4/cap1"]}, d.solid)
check(r.found and r.how == "name", "it is found by the second name alone")

# ---------------------------------------------------------------------------------------------------------- a cut that splits a face
d = nc.plate(60, 40, 10)
nc.cut(d, nc.mk(d, {"base": "Top"}, nc.rect(8, 60)))
n = sorted(x for ns in names_of(d).values() for x in ns)
check(n.count("F2/cap1#0") == 1 and n.count("F2/cap1#1") == 1, f"a slot across the plate cuts its top in two: #0 and #1 {[x for x in n if 'cap1' in x]}")
check(all(len(set(ns)) == len(ns) for ns in names_of(d).values()) and len(n) == len(set(n)), "no name is on two faces")
# which piece is #0 does not depend on the order the kernel lists them in
d_b = nc.plate(60, 40, 10)
nc.cut(d_b, nc.mk(d_b, {"base": "Top"}, nc.rect(8, 60)))
a = {x: round(f.center().X, 6) for f, ns in names_of(d).items() for x in ns}
b = {x: round(f.center().X, 6) for f, ns in names_of(d_b).items() for x in ns}
check(a == b, "the same piece gets the same name every time")

# ---------------------------------------------------------------------------------------------------------- holes, fillets, chamfers
d = nc.build("plate_holes")
inv = nmg.names_of(d.solid).inverse()
check(sum(1 for k in inv if k.startswith("F4/side/ci")) == 4 and sum(1 for k in inv if k.startswith("F6/side/ci")) == 4, "each of the four holes and each counterbore wall has its own name")
d = nc.build("rounded_box")
inv = nmg.names_of(d.solid).inverse()
rounds = [k for k in inv if k.startswith("F3/round/")]
check(len(rounds) == 4, f"four rounded corners are named by the edges they replaced {rounds}")
check(sum(1 for k in inv if k.startswith("F4/bevel/")) == 8, "the eight chamfer faces (four flats, four round corners) are named by their edges (bevel)")
check(all(len(v) == 1 for v in inv.values()), "no two faces share a name")

# ---------------------------------------------------------------------------------------------------------- patterns and mirror
d = nc.build("patterned")
inv = nmg.names_of(d.solid).inverse()
copies = sorted(k for k in inv if "/copy" in k)
check(any(k.startswith("F5/copy1/") for k in copies) and any(k.startswith("F5/copy3/") for k in copies), f"pattern copies are named by the pattern and the number of the copy {copies[:4]}")
check(any("/mirror/" in k for k in inv), "the mirror image of a boss is named by the mirror")
d5 = nc.build("patterned", N=6)
inv5 = nmg.names_of(d5.solid).inverse()
check({k for k in inv if "/copy1/" in k} <= set(inv5), "two more copies: the names of the first copies stay")

# ---------------------------------------------------------------------------------------------------------- edges and points are named by the faces round them
d = nc.build("plate")
sol = d.solid
e = next(x for x in sol.edges() if abs(x.center().Z - 10.0) < 1e-9 and x.center().X > 29)
check(nmg.edge_names(sol, e) == ["F2/cap1+F2/side/ln6"], f"an edge is named by the two faces it joins {nmg.edge_names(sol, e)}")
v = next(x for x in sol.vertices() if x.center().Z > 9 and x.center().X > 29 and x.center().Y > 19)
check(len(nmg.vertex_names(sol, v)) == 1 and nmg.vertex_names(sol, v)[0].count("+") == 2, f"a point is named by the three faces round it {nmg.vertex_names(sol, v)}")
# edges that join the same two faces are told apart (#k) by what is at their ends
d = nc.build("plate_holes")
sol = d.solid
cyl_edges = [x for x in sol.edges() if x.geom_type.name == "CIRCLE"]
en = [nmg.edge_names(sol, x)[0] for x in cyl_edges]
check(len(cyl_edges) >= 16 and len(set(en)) == len(en), f"the circles of the holes all have different names ({len(en)} circles)")

# ---------------------------------------------------------------------------------------------------------- references: made, found, aged
d = nc.build("plate_block")
sol = d.solid
refs = nc.make_refs(sol)
check(all(r[2].get("v") == nmg.VERSION and r[2].get("name") for r in refs), "every reference carries its version and its names")
f0 = next(r for r in refs if r[0] == "face" and r[2]["name"] == ["F4/cap1"])
check(f0[2]["dir"] == [0.0, 0.0, 1.0] and abs(f0[2]["a"] - 144.0) < 1e-9 and "c" in f0[2] and "n" in f0[2] and f0[2]["g"] == "PLANE", "a face reference: names, direction, area, and the old centre / normal / type")
for kind, el, ref in refs:
    res = nmg.resolve(ref, sol)
    check(res.found and res.how == "name" and res.require() == el, f"{kind} {ref.get('name')[0]} is found again by its name") if kind != "vertex" else None
    if kind == "vertex":
        assert res.found and res.require() == el, ref
print("  ok   every reference of the part is found again by its first name")

# a bigger block: the same references are found by name, tier 2 would not have to guess
d2 = nc.build("plate_block", T=30.0, BH=40.0, B=20.0)
n_ok = 0
for kind, el, ref in refs:
    res = nmg.resolve(copy.deepcopy(ref), d2.solid)
    n_ok += res.found and res.how in ("name", "alias")
    if not res.found:
        print("   not found:", kind, ref["name"], res.reason)
check(n_ok == len(refs), f"after a 3x thicker plate and a taller, wider block all {len(refs)} references are found by name")
# with the names taken away the old position fields still find the thing, when it moved little (the second tier)
tiny = nc.build("plate_block", BH=10.4)
legacy = copy.deepcopy(f0[2]); [legacy.pop(k) for k in ("v", "name", "dir", "a")]
res = nmg.resolve(legacy, tiny.solid)
check(res.found and res.how == "shape", f"an old reference (no names) is found by shape when the part changed a little ({res})")
# ... when it moved a lot and there is nothing else like it, still found; when two things fit equally well, it refuses
bigmove = nc.build("plate_block", BH=40.0)
res = nmg.resolve(copy.deepcopy(legacy), bigmove.solid)
check(res.found, "an old reference to a top that went 30 mm up is still found (the only flat face facing up that is nearby and clearly best)")
amb = nmg.resolve({"c": [0, 0, 5.0], "g": "PLANE", "n": [0, 0, 1]}, nc.build("plate", T=10).solid)
check(amb.found, "a reference 5 mm below the top of a plate finds the top (the only face that way)")
two = pm.Document()
nc.boss(two, nc.mk(two, {"base": "Top"}, nc.rect(20, 20, -11, 0)), 10)
nc.boss(two, nc.mk(two, {"base": "Top"}, nc.rect(20, 20, 11, 0)), 10)
res = nmg.resolve({"c": [0, 0, 10.0], "g": "PLANE", "n": [0, 0, 1]}, two.solid)
check(res.status == "ambiguous" and "pick it again" in res.reason, f"two tops equally far from where the reference was: ambiguous, never a guess ({res.status}: {res.reason})")
try:
    res.require()
    raise SystemExit("require() should raise")
except nmg.NamingError as ex:
    check("pick it again" in str(ex), "require() raises with the reason")
# a face that is gone
gone = pm.Document()
nc.boss(gone, nc.mk(gone, {"base": "Top"}, nc.rect(60, 40)), 10)
ref_side = nmg.face_ref(sol, face_named(d, "F4/side/ln6"))
res = nmg.resolve(ref_side, gone.solid)
check(res.status == "lost" and "no longer exists" in res.reason and "F4" in res.reason, f"a face whose feature is gone is lost, and says so: {res.reason}")
res = nmg.resolve(ref_side, None)
check(res.status == "lost", "no solid: lost")

# ---------------------------------------------------------------------------------------------------------- direction, re-anchor
dsh = nc.build("shaft")
cyl = next(f for f in dsh.solid.faces() if f.geom_type.name == "CYLINDER")
ref = nmg.face_ref(dsh.solid, cyl)
check(ref.get("dir") is not None and abs(np.linalg.norm(ref["dir"]) - 1) < 1e-9, "a round face remembers the direction of its axis")
check(nmg.turn_to(ref["dir"], ref) == 1.0 and nmg.turn_to([-x for x in ref["dir"]], ref) == -1.0, "turn_to says -1 when the kernel turned the axis round")
check(nmg.turn_to([1, 0, 0], {}) == 1.0, "a reference without a direction is not turned")
# re-anchor: brings the old fields up to date, adds names, keeps the first name and the direction
r2 = copy.deepcopy(f0[2]); r2["future_field"] = {"x": 1}
big = nc.build("plate_block", T=30.0)
el = nmg.resolve(r2, big.solid).require()
changed = nmg.reanchor(r2, big.solid, el)
check(changed and abs(r2["c"][2] - el.center().Z) < 1e-9, "re-anchor moves the remembered place to where the face is now")
check(r2["name"][0] == f0[2]["name"][0] and r2["dir"] == f0[2]["dir"] and r2["future_field"] == {"x": 1}, "...and keeps the first name, the direction and any field it does not know")
check(nmg.reanchor(r2, big.solid, el) is False, "re-anchoring twice changes nothing the second time")
leg = copy.deepcopy(f0[2]); [leg.pop(k) for k in ("v", "name", "dir", "a")]
el = nmg.resolve(leg, d.solid).require()
nmg.reanchor(leg, d.solid, el)
check(leg.get("v") == nmg.VERSION and leg.get("name") == ["F4/cap1"], "an old reference gets its names the first time it is found")

# ---------------------------------------------------------------------------------------------------------- shapes that were copied or moved
box = Box(10, 10, 10)
nmg.attach(box, nmg.Names({f: (f"A/{i}",) for i, f in enumerate(box.faces())}))
mv = box.moved(pm.Location((5, 0, 0)))
nmg.moved(box, mv, "P/copy1")
check(sorted(x for ns in nmg.names_of(mv).m.values() for x in ns) == sorted(f"P/copy1/A/{i}" for i in range(6)), "a moved copy has the names of the original behind a prefix")
mir = box.mirror(pm.Plane.YZ)
nmg.moved(box, mir, "P/mirror")
check(len(nmg.names_of(mir).m) == 6, "a mirrored copy too")
cp = copy.deepcopy(box)
check(nmg.names_of(cp) is None or len(nmg.names_of(cp)) == 0, "a deep copy of a shape has new faces: it has no names rather than wrong ones")

# ---------------------------------------------------------------------------------------------------------- Boolean history from the kernel
a = Box(20, 20, 20)
b = Pos(10, 0, 0) * Box(20, 20, 20)
nmg.attach(a, nmg.Names({f: (f"A/{i}",) for i, f in enumerate(a.faces())}))
nmg.attach(b, nmg.Names({f: (f"B/{i}",) for i, f in enumerate(b.faces())}))
u = a + b
nm = nmg.after_op(u, [a, b], "F9")
allp = [x for ns in nm.m.values() for x in ns]
check(any(len(ns) == 2 for ns in nm.m.values()), "two boxes fused: faces on the same plane that merged have two names")
check(all(nm.m.get(f) for f in u.faces()), "every face of the result has a name")
c = a - Pos(0, 0, 0) * Cylinder(4, 40)
nm2 = nmg.after_op(c, [a], "F9")
check(sum(1 for f in c.faces() if nm2.m.get(f)) == len(c.faces()) - 1, "a box with a hole through it: the six faces of the box keep their names, the wall of the hole (a tool with no names) has none yet")
nmg.fill_weak(c, nm2, "F9")
check(all(nm2.m.get(f) for f in c.faces()) and [x for ns in nm2.m.values() for x in ns if x.startswith("F9/~")] == ["F9/~0"], "...and gets a weak name (F9/~0) when the feature is finished")

print("OK naming core")
