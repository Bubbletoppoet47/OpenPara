"""Fencing Generator and the sizes of a Truss (FNC-10): a panel is made for every size of the input, whichever way its picks are made.

What went wrong: the Truss Generator gives each member one stored shape for each size (feature F1 for the first size, F2 for the next, only the one of the size on).  A pick made in one size
remembered its faces by name ("F1/face/2") and by where they were, so in the next size the names were not there (they are "F2/face/2") and a rail that is shorter has its middle
somewhere else: "the face it refers to no longer exists".  The panel was then left out of that size (suppressed there) with the reason in a list nobody sees, so at 57 Inch the Assembly
showed the frame and no wire mesh.
Engine: a pick is also remembered by what it is in its member - the round wall of this radius along this axis (a tube), a flat face that faces this way at this place in the member, an edge
that runs this way there - read in the size the picks were made in every time the panels are built, and found again in every other size (fence_core.pick_face / pick_edge).  python test_fence_sizes.py"""
import os as _o, sys as _s
_s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "addons_src", "fence"))
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import json
import numpy as np
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import ext, fence_ext
import asm_model as am
import cfg_model
import exchange as ex
import fence_core as fc
import naming as nmg
import pm_model as pm
from build123d import Box, Cylinder, Pos, Rot
fence_ext.register(ext)


def ok(c, m):
    print(("  ok   " if c else "  FAIL ") + m)
    assert c, m


SIZES = ("Long", "Short")


def tube(x0, y0, z0, axis, length, r=10.0, bore=8.0):
    """A round tube with a bore, from the point (x0, y0, z0) along 'x' or 'z', in the member's (= the assembly's) coordinates."""
    t = Cylinder(r, length) - Cylinder(bore, length + 2)
    t = Pos(0, 0, length / 2) * t                                           # from z = 0 up
    if axis == "x":
        t = Rot(0, 90, 0) * t
    return Pos(x0, y0, z0) * t


def member_part(shapes):
    """The part of one member the way the Truss Generator makes it: an imported shape for each size, the one of the size the part is in switched on ({size: shape})."""
    d = pm.Document()
    fids = {}
    for c, shp in shapes.items():
        f = d.add(pm.new_feature("imported", brep=ex.pack(shp), source="test", name=f"M ({c})"))
        fids[c] = f["id"]
    d.rebuild()
    names = list(shapes)
    d.cfg["names"], d.cfg["active"], d.cfg["cells"] = [names[0]], names[0], {names[0]: {}}
    d.cfg.pop("ids", None)
    for c in names[1:]:
        d.cfg_add(c)
    d.cfg["cols"] = [f"s:{fid}" for fid in fids.values()]
    for c in names:
        d.cfg["cells"][c] = {f"s:{fids[k]}": (k != c) for k in names}
    for c0, fid in fids.items():
        d.feature(fid)["suppressed"] = c0 != names[0]
    d.cfg["active"] = names[0]
    d.rebuild()
    return json.loads(d.to_json())


def truss_like(members, absent=()):
    """An assembly of members, each with one stored shape per size, in the rows Long and Short: ({member name: {size: shape}}) -> (assembly, {name: component}).
    absent: (member name, size): the member is not in that size (suppressed there)."""
    a = am.Assembly()
    comps = {}
    for nm, shapes in members.items():
        path = a.embed_part(nm, "part", member_part(shapes))
        comps[nm] = a.add_component(path, nm, pos=(0, 0, 0), fixed=True)
    a.cfg_rename(a.cfg["active"], SIZES[0])
    a.cfg_add(SIZES[1])
    for nm, c in comps.items():
        a.cfg_add_col(f"c:{c['id']}")
        a.cfg_add_col(f"x:{c['id']}")
        for s in SIZES:
            a.cfg_set_cell(s, f"c:{c['id']}", s)
            a.cfg_set_cell(s, f"x:{c['id']}", (nm, s) in absent)
    a.cfg_apply(SIZES[0])
    return a, comps


def scene_of(text, size):
    return fc.Scene(text, cfg_model.spec_of(am.Assembly.from_json(text), size))


def wall_of(body, radius):
    """The biggest round wall of a member with the given radius."""
    fs = [f for f in body.solid.faces() if f.geom_type.name == "CYLINDER" and abs(am.face_entity(f)["r"] - radius) < 1e-6]
    return max(fs, key=lambda f: f.area)


# =============================================================================================== a frame of four tubes: rails get shorter, the right post moves
H = 100.0
LEN = {"Long": 400.0, "Short": 250.0}


def frame_members():
    m = {}
    m["Post A"] = {s: tube(0, 0, 0, "z", H) for s in SIZES}
    m["Post B"] = {s: tube(LEN[s], 0, 0, "z", H) for s in SIZES}
    m["Rail low"] = {s: tube(0, 0, 0, "x", LEN[s]) for s in SIZES}
    m["Rail high"] = {s: tube(0, 0, H, "x", LEN[s]) for s in SIZES}
    return m


A, C = truss_like(frame_members())
TEXT = A.to_json()
long_sc, short_sc = scene_of(TEXT, "Long"), scene_of(TEXT, "Short")
ok(long_sc.shown == "Long" and short_sc.shown == "Short", "the input is in two sizes")
fa, fb = nmg.names_of(long_sc.body(C["Rail low"]["id"]).solid), nmg.names_of(short_sc.body(C["Rail low"]["id"]).solid)
ok({n.split("/")[0] for n in fa.inverse()} == {"F1"} and {n.split("/")[0] for n in fb.inverse()} == {"F2"}, "a member's faces are named after its stored shape: F1 in one size, F2 in the other (as the Truss makes them)")
ok(abs(short_sc.body(C["Post B"]["id"]).solid.bounding_box().max.X - (LEN["Short"] + 10)) < 1e-3, "and the right post is where the shorter rails end")

pj = fc.new_project("Sizes")
pj["source"] = {"name": "frame", "origin": "assembly", "asm": TEXT, "config": cfg_model.spec_of(A, "Long")}
pn = fc.add_panel(pj, {"src": "centre", "pattern": "welded", "mesh": "20", "wire": "1"})
pn["pick"]["plane"] = {"k": "base", "n": "Front"}
pn["pick"]["bnd"] = [fc.face_pick(long_sc.body(C[n]["id"]), wall_of(long_sc.body(C[n]["id"]), 10.0)) for n in ("Post A", "Post B", "Rail low", "Rail high")]

# the way it was (FNC-10): the picks of the first size did not find their faces in the second ("no longer exists (F1/face/2)").  Since MATE-1 naming.resolve itself looks the same names up under the
# feature the member has in the size (naming.own_feature_names, tested in test_mate_sizes.py), so a pick of faces that keep their order from size to size is found even without its role: the panel
# is the right one.  The role is what finds the pick when no name does, or when a name finds another kind of face: the checks below ("the role finds the face when no name does").
nofix = fc.build_panel(short_sc, pn)
ok(nofix is not None and abs(nofix["mesh"]["stats"]["area"] - LEN["Short"] * H) < 0.01 * LEN["Short"] * H, f"without the roles the picks are found in the other size by naming's own-feature lookup: the panel is {nofix['mesh']['stats']['area']:.0f} mm2")

# =============================================================================================== tube picks: a panel in every size
names, shown, res = fc.build_each(pj, long_sc)
ok(names == ["Long", "Short"] and shown == "Long", f"built for both sizes, the project is on {shown}")
per = res["Panel 1"]
ok(all(isinstance(per[s], dict) for s in SIZES), f"the panel is made in each size: {[per[s] if isinstance(per[s], str) else 'made' for s in SIZES]}")
for s in SIZES:
    area = per[s]["mesh"]["stats"]["area"]
    want = LEN[s] * H
    ok(abs(area - want) < 0.01 * want, f"{s}: the mesh covers the opening between the tubes' middle lines, {LEN[s]:g} x {H:g} mm = {want:g} ({area:.0f})")

out, errs = fc.make_output(pj, long_sc)
ok(out is not None and not errs, f"the output assembly has the panel in both sizes, nothing left out: {errs}")
oa = am.Assembly.from_json(json.dumps(out))
pc = next(c for c in oa.components if c["name"] == "Panel 1")
ok(not any(oa.cfg["cells"][s].get(f"x:{pc['id']}") for s in SIZES) and not pc.get("suppressed"), "and it is suppressed in neither")
sc2 = fc.Scene(json.dumps(out), cfg_model.spec_of(oa, "Short"))
pb = next(b for b in sc2.bodies if b.comp["name"] == "Panel 1")
bb = pb.solid.bounding_box()
ok(abs(bb.max.X - LEN["Short"]) < 2.0 and abs(bb.min.X) < 2.0, f"in Short the wires reach from x = 0 to {LEN['Short']:g} ({bb.min.X:.1f} .. {bb.max.X:.1f})")

# =============================================================================================== the role finds the face when no name does
bl = long_sc.body(C["Rail low"]["id"])
wall_l = wall_of(bl, 10.0)
role = fc.role_of_face(bl.solid, wall_l)
ok(role["g"] == "CYLINDER" and abs(role["r"] - 10.0) < 1e-9 and abs(abs(role["d"][0]) - 1.0) < 1e-9, f"the role of a rail's outer wall: radius {role['r']:g}, along {np.round(role['d'], 3).tolist()}")
bs = short_sc.body(C["Rail low"]["id"])
spec = dict(fc.face_pick(bl, wall_l))
spec["r"] = dict(spec["r"], name=["F9/face/99"])                      # a name no size has
found = fc.pick_face(bs, spec, role)
ent = am.face_entity(found)
ok(abs(ent["r"] - 10.0) < 1e-9, f"found by the role alone: the outer wall (radius {ent['r']:g}), not the bore (radius 8)")
ok(found.area > 0.5 * wall_of(bs, 10.0).area, "and the big wall of the tube")
bore_role = fc.role_of_face(bl.solid, wall_of(bl, 8.0))
ok(abs(am.face_entity(fc.pick_face(bs, spec, bore_role))["r"] - 8.0) < 1e-9, "a pick of the bore is found as the bore")
try:
    fc.pick_face(bs, spec, dict(role, r=12.0))
    ok(False, "a wall of a radius the member does not have is refused")
except fc.FenceError as e:
    ok("no round wall of radius 12" in str(e), f"a wall of a radius the member does not have is refused in words: {e}")

# a name that is found but is another thing is not taken: in Short, the name of the low rail's bore wall given to the outer wall's role
other = dict(spec)
other["r"] = dict(spec["r"], name=nmg.face_names(bs.solid, wall_of(bs, 8.0)))
ok(abs(am.face_entity(fc.pick_face(bs, other, role))["r"] - 10.0) < 1e-9, "a name that lands on another face (the bore) is not taken: the role wins")

# =============================================================================================== a member that is not in a size: said in words, nothing built from fewer tubes
A2, C2 = truss_like(frame_members(), absent=[("Rail high", "Short")])
T2 = A2.to_json()
pj2 = json.loads(json.dumps(pj))
pj2["source"] = {"name": "frame", "origin": "assembly", "asm": T2, "config": cfg_model.spec_of(A2, "Long")}
sc2l = scene_of(T2, "Long")
pj2["panels"][0]["pick"]["bnd"] = [fc.face_pick(sc2l.body(C2[n]["id"]), wall_of(sc2l.body(C2[n]["id"]), 10.0)) for n in ("Post A", "Post B", "Rail low", "Rail high")]
names, shown, res = fc.build_each(pj2, sc2l)
ok(isinstance(res["Panel 1"]["Long"], dict) and isinstance(res["Panel 1"]["Short"], str), f"the panel is made in Long and not in Short: {res['Panel 1']['Short']}")
out2, errs2 = fc.make_output(pj2, sc2l)
ok("Panel 1 (Short)" in errs2 and out2 is not None, f"the reason is given for that size: {errs2.get('Panel 1 (Short)')}")
ok("(Rail high)" in errs2["Panel 1 (Short)"] and "no longer in the assembly in this configuration" in errs2["Panel 1 (Short)"], "and it names the member that is missing, not only its number")

# =============================================================================================== outline picks: edges and a flat face of a frame whose opening changes
OPEN = {"Long": (100.0, 40.0), "Short": (70.0, 40.0)}


def ring(s):
    """A plate 5 thick with a rectangular opening; the opening is 100 wide in Long and 70 in Short; the plate is 10 wider than its opening each side."""
    w, h = OPEN[s]
    return Box(w + 20, h + 20, 5, align=(am_min, am_min, am_min)) - Pos(10, 10, -1) * Box(w, h, 7, align=(am_min, am_min, am_min))


from build123d import Align
am_min = Align.MIN
A3, C3 = truss_like({"Frame": {s: ring(s) for s in SIZES}})
T3 = A3.to_json()
l3, s3 = scene_of(T3, "Long"), scene_of(T3, "Short")
bf = l3.body(C3["Frame"]["id"])
top = max(bf.solid.faces(), key=lambda f: f.center().Z)
inner = [e for e in top.inner_wires()[0].edges()]
pj3 = fc.new_project("Outline")
pj3["source"] = {"name": "ring", "origin": "assembly", "asm": T3, "config": cfg_model.spec_of(A3, "Long")}
pn3 = fc.add_panel(pj3, {"src": "outline", "pattern": "welded", "mesh": "10", "wire": "1"})
pn3["pick"]["plane"] = {"k": "ref", "refs": [fc.face_pick(bf, top)], "t": None, "d": "0", "ang": "45", "flip": False}
pn3["pick"]["bnd"] = [fc.edge_pick(bf, e) for e in inner]
names, shown, res = fc.build_each(pj3, l3)
per3 = res["Panel 1"]
ok(all(isinstance(per3[s], dict) for s in SIZES), f"edges of the opening and a plane from the top face: the panel is made in both sizes: {[per3[s] if isinstance(per3[s], str) else 'made' for s in SIZES]}")
for s in SIZES:
    want = OPEN[s][0] * OPEN[s][1]
    area = per3[s]["mesh"]["stats"]["area"]
    ok(abs(area - want) < 0.01 * want, f"{s}: the mesh covers the opening, {OPEN[s][0]:g} x {OPEN[s][1]:g} = {want:g} ({area:.0f})")
    ok(abs(per3[s]["frame"].o[2] - 5.0) < 1e-6, f"{s}: on the top face of the plate (z = {per3[s]['frame'].o[2]:g})")

# the role alone, for an edge and for a flat face (names that no size has)
bsf = s3.body(C3["Frame"]["id"])
e0 = inner[0]
er = fc.role_of_edge(bf.solid, e0)
espec = dict(fc.edge_pick(bf, e0))
espec["r"] = dict(espec["r"], name=["F9/face/1|F9/face/2"])
ef = fc.pick_edge(bsf, espec, er)
ok(ef.geom_type.name == e0.geom_type.name and abs(abs(np.dot(fc._unit3(fc._v(ef.tangent_at(0.5))), er["d"])) - 1.0) < 1e-6, "an edge is found by the role: it runs the same way")
tr = fc.role_of_face(bf.solid, top)
tspec = dict(fc.face_pick(bf, top))
tspec["r"] = dict(tspec["r"], name=["F9/face/1"])
tf = fc.pick_face(bsf, tspec, tr)
ok(abs(tf.center().Z - 5.0) < 1e-6 and float(fc._v(tf.normal_at())[2]) > 0.99, "a flat face is found by the role: the top face, facing up")

# one size only: nothing changes (no roles are read, the picks are found as they always were)
pj4 = fc.new_project("One")
a1 = am.Assembly()
pp = a1.embed_part("Plate", "part", member_part({"Long": ring("Long")}))
a1.add_component(pp, "Plate", pos=(0, 0, 0), fixed=True)
T4 = a1.to_json()
s4 = fc.Scene(T4)
b4 = s4.bodies[0]
top4 = max(b4.solid.faces(), key=lambda f: f.center().Z)
pj4["source"] = {"name": "one", "origin": "assembly", "asm": T4, "config": None}
pn4 = fc.add_panel(pj4, {"src": "outline", "pattern": "welded", "mesh": "10", "wire": "1"})
pn4["pick"]["plane"] = {"k": "ref", "refs": [fc.face_pick(b4, top4)], "t": None, "d": "0", "ang": "45", "flip": False}
pn4["pick"]["bnd"] = [fc.edge_pick(b4, e) for e in top4.inner_wires()[0].edges()]
n4, sh4, r4 = fc.build_each(pj4, s4)
ok(len(n4) == 1 and isinstance(r4["Panel 1"][sh4], dict), "an input with one size is made once, as before")
print("all ok")
