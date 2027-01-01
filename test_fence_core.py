"""Fencing Generator engine (addons_src/fence/fence_core.py): an input assembly (a part, or an assembly of tubes), the picks that give a plane and a boundary, the wire mesh laid in it,
the panel as a part (wires as six-sided prisms, the mass of the mesh) and the output assembly (the input as it is plus the panels, or the panels alone)."""
import os as _o, sys as _s
_s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "addons_src", "fence"))
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import json, tempfile
import numpy as np
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import ext, fence_ext
import asm_model as am
import exchange
import fence_core as fc
import pm_model as pm
import wiremesh as W
fence_ext.register(ext)


def ok(c, m):
    print(("  ok   " if c else "  FAIL ") + m)
    assert c, m


def part_text(solid, name):
    d = pm.Document()
    f = d.add(pm.new_feature("imported", brep=exchange.pack(solid), source=name + ".step"))
    return d.to_json()


def box(x, y, z):
    from build123d import Box
    return Box(x, y, z)


def top_face(body):
    return max(body.solid.faces(), key=lambda f: f.center().Z)


# =============================================================================================== a plate as the input (a Part)
plate = box(600, 400, 10)
src = fc.source_from_text(part_text(plate, "plate"), "plate", "part")
ok(src["origin"] == "part" and len(am.Assembly.from_json(src["asm"]).components) == 1, "a part as the input is an assembly of one component")
sc = fc.Scene(src["asm"])
ok(len(sc.bodies) == 1 and not sc.errors and abs(sc.size() - np.linalg.norm([600, 400, 10])) < 1e-6, f"the scene has the plate: size {sc.size():.1f}")
b = sc.bodies[0]
tf = top_face(b)
pj = fc.new_project("Test")
pj["source"] = src
pn = fc.add_panel(pj, {"pattern": "welded", "mesh": "25", "wire": "2.5"})
ok(pn["id"] == "F1" and pn["name"] == "Panel 1" and fc.waiting(pn) and fc.build_panel(sc, pn) is None, "a new panel waits for its picks")
pn["pick"]["plane"] = fc.face_pick(b, tf)
pn["pick"]["bnd"] = [fc.edge_pick(b, e) for e in tf.edges()[:3]]
try:
    fc.build_panel(sc, pn)
    ok(False, "three edges of four do not close an area")
except fc.FenceError as ex:
    ok("close" in str(ex), "three edges of four do not close an area: " + str(ex))
pn["pick"]["bnd"] = [fc.edge_pick(b, e) for e in tf.edges()]
bl = fc.build_panel(sc, pn)
st = bl["mesh"]["stats"]
ok(abs(st["area"] - 240000) < 1e-3 and st["pieces"] > 0, f"four edges: mesh area 600 x 400 = {st['area']:.0f}, {st['pieces']} wires")
ok(abs(bl["frame"].n[2] - 1) < 1e-9 and abs(bl["frame"].o[2] - 5) < 1e-9, "the mesh lies in the top face (z = 5)")
pn["pick"]["bnd"] = [fc.face_pick(b, tf)]
ok(abs(fc.build_panel(sc, pn)["mesh"]["stats"]["area"] - 240000) < 1e-3, "or the flat face itself is the boundary")
pn["params"]["offset"] = "20"
ok(abs(fc.build_panel(sc, pn)["mesh"]["stats"]["area"] - 560 * 360) < 1e-3, "an offset of 20 inward: 560 x 360")
pn["params"]["side"] = "out"
ok(abs(fc.build_panel(sc, pn)["mesh"]["stats"]["area"] - 640 * 440) < 1e-3, "outward: 640 x 440")
pn["params"].update(offset="0", side="in")
pn["pick"]["plane"] = {"k": "base", "n": "Top"}
ok(abs(fc.build_panel(sc, pn)["frame"].o[2]) < 1e-9, "the plane can be a plane of the assembly's own frame (Top, through the origin)")
side = [f for f in b.solid.faces() if abs(f.normal_at().X) > 0.9][0]
keep = pn["pick"]["bnd"]
pn["pick"]["plane"], pn["pick"]["bnd"] = fc.face_pick(b, side), [fc.face_pick(b, side)]
bl = fc.build_panel(sc, pn)
ok(abs(abs(bl["frame"].n[0]) - 1) < 1e-9 and abs(bl["mesh"]["stats"]["area"] - 4000) < 1e-3, "the plane can be a side face: the mesh stands up (400 x 10)")
pn["pick"]["bnd"] = keep
pn["pick"]["plane"] = fc.face_pick(b, tf)
pn["pick"]["plane"]["c"] = "C99"
try:
    fc.build_panel(sc, pn)
    ok(False, "a pick on a component that is gone is refused")
except fc.FenceError as ex:
    ok("no longer" in str(ex), "a pick on a component that is gone is refused: " + str(ex))
pn["pick"]["plane"] = fc.face_pick(b, tf)

# ---- the panel as a part: wires are six-sided prisms of the same area as the round wire, so the mass is the mesh's mass
pn["params"].update(pattern="chicken", mesh="40", wire="1.5")
bl = fc.build_panel(sc, pn)
st = bl["mesh"]["stats"]
part = fc.panel_part(bl, pn)
ok(part["features"][0]["kind"] == "fencemesh" and part["features"][0]["recipe"]["region"], "a panel's part has one fencemesh feature with the recipe")
d = pm.Document.from_json(json.dumps(part))
d.rebuild()
fid = d.features[0]["id"]
ok(d.status[fid] == "ok" and d.solid is not None, f"it builds in the Part window's model: {d.status[fid]}")
ok(len(d.solid.solids()) == st["pieces"], f"one solid for each wire: {len(d.solid.solids())}")
mass = d.solid.volume * 7850e-9
ok(abs(mass - st["mass"]) / st["mass"] < 0.01, f"the mass of the solids {mass:.4f} kg is the mesh's {st['mass']:.4f} kg")
bb = d.solid.bounding_box()
ok(abs(bb.max.X - bb.min.X - 600) < 8 and abs(bb.max.Y - bb.min.Y - 400) < 8 and bb.max.Z - bb.min.Z < 6, "it covers 600 x 400 and is a few mm thick")
ok(d.ext_out[fid]["mesh"]["stats"]["pieces"] == st["pieces"], "the mesh is kept in ext_out for the read-outs")
pn["params"].update(pattern="welded", mesh="50", wire="3")
d2 = pm.Document.from_json(json.dumps(fc.panel_part(fc.build_panel(sc, pn), pn)))
d2.rebuild()
s2 = d2.ext_out[d2.features[0]["id"]]["mesh"]["stats"]
ok(abs(d2.solid.volume * 7850e-9 - s2["mass"]) / s2["mass"] < 0.01, "welded mesh: the mass of the solids is the mesh's mass too")
bb = d2.solid.bounding_box()
ok(abs((bb.max.Z - bb.min.Z) - 2 * 3 * 0.9524) < 0.3, f"the two families of a welded mesh lie one on the other ({bb.max.Z - bb.min.Z:.2f} mm thick)")
# without the add-on the part keeps its data and says what it needs
fn = ext.FEATURES.pop("fencemesh")
d3 = pm.Document.from_json(json.dumps(part)); d3.rebuild()
ok(d3.status["F1"].startswith("error") and "Fencing Generator" in d3.status["F1"] and "add-on" in d3.status["F1"], "without the add-on: " + d3.status["F1"])
ok(d3.features[0]["recipe"] == part["features"][0]["recipe"] and "fencemesh" in d3.to_json(), "and the recipe stays in the file")
ext.FEATURES["fencemesh"] = fn

# ---- the output: the input as it is plus a component for each panel
pn["params"].update(pattern="chicken", mesh="40", wire="1.5")
out, errs = fc.make_output(pj, sc)
oa = am.Assembly.from_json(json.dumps(out))
ok(not errs and len(oa.components) == 2 and oa.components[0]["name"] == "plate" and oa.components[1]["name"] == "Panel 1", f"output: the plate and Panel 1: {[c['name'] for c in oa.components]}")
ok(len(oa.parts) == 2 and all(am.is_embedded(c["path"]) for c in oa.components), "everything is inside the assembly (no files)")
so = fc.Scene(json.dumps(out))
ok(len(so.bodies) == 2 and so.bodies[1].solid is not None and len(so.bodies[1].solid.solids()) == st["pieces"], "the output builds again, wires and all")
ok("output" not in pj, "a new project has no output choice (the output is always the input and the panels)")
pj["output"] = {"fence_only": True}                                   # a project saved before ICN-5 says "fence only": it is ignored
out2, _e = fc.make_output(pj, sc)
ok([c["name"] for c in out2["components"]] == ["plate", "Panel 1"], "an old 'fence only' choice is ignored: the plate and the panel")
del pj["output"]
p2 = fc.add_panel(pj)
out3, errs = fc.make_output(pj, sc)
ok(len(out3["components"]) == 2 and "Panel 2" in errs and "picked" in errs["Panel 2"], f"a panel that is not ready is left out and named: {errs}")
fc.remove_panel(pj, p2["id"])
pn["params"].update(pattern="chicken", mesh="3", wire="0.5")
pn["pick"]["bnd"] = [fc.face_pick(b, tf)]
out4, errs = fc.make_output(pj, sc)
ok(len(out4["components"]) == 1 and "wires" in errs["Panel 1"] and "most" in errs["Panel 1"], "too many wires for solids: the panel is left out and says why")
pn["params"].update(mesh="40", wire="1.5")

# ---- save and load of the project folder
tmp = tempfile.mkdtemp()
fc.save(pj, tmp)
ok(os.path.isfile(os.path.join(tmp, "project.json")) and os.path.isfile(os.path.join(tmp, "source.gpa")), "project.json and source.gpa")
pl = fc.load(tmp)
ok(pl["panels"][0]["pick"] == pn["pick"] and pl["source"]["asm"] == src["asm"] and pl["panels"][0]["params"]["mesh"] == "40", "the project comes back as it was")
try:
    fc.from_json('{"format": "other"}')
    ok(False, "a file of another kind is refused")
except fc.FenceError:
    ok(True, "a file of another kind is refused")

# =============================================================================================== an assembly of four tubes (a frame), one of them moved
tubes = [("T1", box(600, 40, 40), (300, 20, 20)), ("T2", box(600, 40, 40), (300, 380, 20)), ("T3", box(40, 320, 40), (20, 200, 20)), ("T4", box(40, 320, 40), (580, 200, 20))]
a = am.Assembly()
for nm, s_, pos in tubes:
    pth = a.embed_part(nm, "part", json.loads(part_text(s_, nm)))
    a.add_component(pth, nm, pos=(pos[0] + 1000, pos[1], pos[2]), fixed=True)              # the whole frame stands 1000 mm along X
src2 = fc.source_from_text(a.to_json(), "frame", "assembly")
sc2 = fc.Scene(src2["asm"])
ok(len(sc2.bodies) == 4 and abs(sc2.bodies[0].t[0] - 1300) < 1e-9, "four tubes, placed by the assembly")
pj2 = fc.new_project("Frame")
pj2["source"] = src2
pn2 = fc.add_panel(pj2, {"src": "centre", "pattern": "welded", "mesh": "25", "wire": "2"})
b0 = sc2.bodies[0]
pn2["pick"]["plane"] = fc.face_pick(b0, top_face(b0))
pn2["pick"]["bnd"] = [fc.face_pick(bb_, top_face(bb_)) for bb_ in sc2.bodies]
bl2 = fc.build_panel(sc2, pn2)
ok(abs(bl2["mesh"]["stats"]["area"] - 560 * 360) < 1.0, f"tube centre: the area between the middle lines of the four tubes {bl2['mesh']['stats']['area']:.0f} = 560 x 360")
ok(abs(bl2["frame"].o[0] - 1300) < 1.0 or abs(bl2["frame"].o[0] - 1000) < 700, "the frame is where the assembly puts the tube (X about 1300)")
ru = np.concatenate([bl2["region"][0][0]])
wx = bl2["frame"].xyz(ru)[:, 0]
ok(wx.min() > 1000 and abs((wx.max() - wx.min()) - 560) < 1.0, f"in world X the panel runs {wx.min():.0f}..{wx.max():.0f}: inside the frame that stands 1000 mm along")
out5, errs = fc.make_output(pj2, sc2)
so5 = fc.Scene(json.dumps(out5))
ok(not errs and len(so5.bodies) == 5, "output: four tubes and the panel")
pb = so5.bodies[4].world().bounding_box()
ok(pb.min.X > 1000 and pb.max.X < 1600 and pb.min.Z < 41 and pb.max.Z > 39, f"the fence is in the frame's coordinates: X {pb.min.X:.0f}..{pb.max.X:.0f}")
# round tube face and the top ring of a welded frame (a ring face)
ring = box(600, 400, 40) - box(520, 320, 40)
srcr = fc.source_from_text(part_text(ring, "ring"), "ring", "part")
scr = fc.Scene(srcr["asm"])
br = scr.bodies[0]
pj3 = fc.new_project("Ring"); pj3["source"] = srcr
pn3 = fc.add_panel(pj3, {"src": "centre", "pattern": "welded", "mesh": "25", "wire": "2"})
pn3["pick"]["plane"] = fc.face_pick(br, top_face(br))
pn3["pick"]["bnd"] = [fc.face_pick(br, top_face(br))]
ok(abs(fc.build_panel(scr, pn3)["mesh"]["stats"]["area"] - 560 * 360) < 1.0, "the top of a welded frame (a ring face): the area inside its middle line")
from build123d import Cylinder
cyl = fc.Scene(fc.source_from_text(part_text(Cylinder(10, 600), "rod"), "rod", "part")["asm"])
ok(len(cyl.bodies) == 1, "a round tube loads")

# =============================================================================================== a reference plane of the assembly as the plane
asm_r = am.Assembly()
asm_r.add_component(asm_r.embed_part("Plate", "part", json.loads(part_text(box(600, 400, 10), "Plate"))), "Plate", pos=(300, 200, 5), fixed=True)
cr = asm_r.components[0]
asm_r.refs.append({"id": "R1", "name": "Mid plane", "kind": "refplane", "ptype": "offset", "show": True, "d": 60,
                   "refs": [{"c": cr["id"], "k": "face", "r": {"c": [0, 0, 5], "g": "PLANE", "n": [0, 0, 1]}}]})
scR = fc.Scene(asm_r.to_json())
frR = fc.plane_of(scR, {"k": "aref", "id": "R1"})
ok(abs(frR.o[2] - 70.0) < 1e-6 and abs(abs(frR.n[2]) - 1.0) < 1e-9, f"a reference plane of the assembly is a plane: z = {frR.o[2]:.1f}, normal {np.round(frR.n, 3)}")
try:
    fc.plane_of(scR, {"k": "aref", "id": "R9"})
    ok(False, "a reference plane that is gone")
except fc.FenceError as ex:
    ok("reference plane" in str(ex) or "deleted" in str(ex), "a reference plane that is gone says so: " + str(ex))
asm_r.refs[0]["suppressed"] = True
try:
    fc.plane_of(fc.Scene(asm_r.to_json()), {"k": "aref", "id": "R1"})
    ok(False, "a suppressed reference plane")
except fc.FenceError as ex:
    ok(True, "a suppressed reference plane cannot be the plane: " + str(ex))
# a mesh in that plane, bounded by the edges of the plate lifted into it is not possible; a face of the plate gives the boundary instead
bR = scR.bodies[0]
pjR = fc.new_project("RefPlane")
pjR["source"] = fc.source_from_text(asm_r.to_json(), "plated", "assembly")
asm_r.refs[0].pop("suppressed")
pjR["source"] = fc.source_from_text(asm_r.to_json(), "plated", "assembly")
scR = fc.Scene(pjR["source"]["asm"])
pR = fc.add_panel(pjR, {"pattern": "welded", "mesh": "50", "wire": "2"})
pR["pick"]["plane"] = {"k": "aref", "id": "R1"}
pR["pick"]["bnd"] = [fc.face_pick(scR.bodies[0], top_face(scR.bodies[0]))]
bR2 = fc.build_panel(scR, pR)
ok(abs(bR2["mesh"]["stats"]["area"] - 240000) < 1e-3 and abs(bR2["frame"].o[2] - 70.0) < 1e-6, "a fence in the reference plane, 60 mm above the plate, over the outline of the plate's top face")

# =============================================================================================== an offset of its own for each edge
plate = box(600, 400, 10)
srcP = fc.source_from_text(part_text(plate, "plate"), "plate", "part")
scP = fc.Scene(srcP["asm"])
bP = scP.bodies[0]
tfP = top_face(bP)
pjP = fc.new_project("Edges")
pjP["source"] = srcP
pP = fc.add_panel(pjP, {"pattern": "welded", "mesh": "50", "wire": "2"})
pP["pick"]["plane"] = fc.face_pick(bP, tfP)
edges = {}
for e in tfP.edges():
    c = e.center()
    key = "x+" if c.X > 100 else "x-" if c.X < -100 else "y+" if c.Y > 100 else "y-"
    edges[key] = e
order = ["x+", "x-", "y+", "y-"]
pP["pick"]["bnd"] = [fc.edge_pick(bP, edges[k]) for k in order]


def A():
    return fc.build_panel(scP, pP)["mesh"]["stats"]["area"]


ok(abs(A() - 240000) < 1e-3, "four edges: 600 x 400")
ok(fc.edge_insets(pP, fc.numbers(pP["params"]), [(np.arange(4), [])]) is None, "no pick with an offset of its own: the panel's one offset is applied the usual way")
pP["params"]["offset"] = "10"
ok(abs(A() - 580 * 380) < 1e-3, "the offset of the panel moves every edge")
pP["pick"]["bnd"][0]["off"] = "30"
ok(abs(A() - (600 - 30 - 10) * 380) < 1e-3, "an own offset on one edge replaces the panel's offset there: 560 x 380")
pP["pick"]["bnd"][3]["off"] = 0
ok(abs(A() - 560 * (400 - 10) ) < 1e-3, "an own offset of 0 puts that edge on the boundary: 560 x 390")
pP["params"]["side"] = "out"
ok(abs(A() - (600 + 10 + 30) * (400 + 10 + 0)) < 1e-3, f"Offset goes Outward: positive values move the edges out (10 all round, 30 on one, 0 on one): {A():.0f} = 640 x 410")
pP["params"]["side"] = "in"
pP["params"]["offset"] = "0"
for p_ in pP["pick"]["bnd"]:
    p_.pop("off", None)
pP["pick"]["bnd"][2]["off"] = "30/2"
ok(abs(A() - 600 * 385) < 1e-3, "(an own offset may be a formula: 30/2 on the top edge takes 15 off the height)")
pP["pick"]["bnd"][2]["off"] = "abc"
try:
    A()
    ok(False, "an own offset that is not a number")
except fc.FenceError as ex:
    ok(True, "an own offset that is not a number is refused: " + str(ex))
pP["pick"]["bnd"][2]["off"] = ""
ok(fc.own_offset(pP["pick"]["bnd"][2]) is None and abs(A() - 240000) < 1e-3, "an empty own offset is none")
for p_ in pP["pick"]["bnd"]:
    p_.pop("off", None)
pP["pick"]["bnd"][0]["off"] = "400"
pP["pick"]["bnd"][1]["off"] = "400"
try:
    A()
    ok(False, "the offsets eat the area")
except fc.FenceError as ex:
    ok("larger than the area" in str(ex), "offsets that eat the area are refused: " + str(ex))
for p_ in pP["pick"]["bnd"]:
    p_.pop("off", None)
# the recipe of the panel keeps the offsets (the area was made with them) and the part builds from it
pP["pick"]["bnd"][0]["off"] = "20"
bb_ = fc.build_panel(scP, pP)
part = fc.panel_part(bb_, pP)
dd = pm.Document.from_json(json.dumps(part))
dd.rebuild()
ok(dd.solid is not None and abs(dd.ext_out[dd.features[0]["id"]]["mesh"]["stats"]["area"] - 580 * 400) < 1e-3, "a panel with an own offset on one edge is a part, built again from its recipe")
# edge_note: how an edge lies in the plane
frP = fc.plane_of(scP, pP["pick"]["plane"])
what, way = fc.edge_note(scP, frP, pP["pick"]["bnd"][0])
ok("edge" in what, f"edge_note on a flat plate: '{what}' / '{way}'")
wall = fc.Scene(fc.source_from_text(part_text(box(600, 10, 400), "wall"), "wall", "part")["asm"])
bw = wall.bodies[0]
fw = min(bw.solid.faces(), key=lambda f: f.center().Y)
frw = fc.plane_of(wall, fc.face_pick(bw, fw))
notes = {}
for e in fw.edges():
    c = e.center()
    notes["v" if abs(c.X) > 100 else "h"] = fc.edge_note(wall, frw, fc.edge_pick(bw, e))
ok(notes["v"] == ("vertical edge", "sideways") and notes["h"] == ("horizontal edge", "up and down"), f"on a wall a vertical edge moves sideways and a horizontal one up and down: {notes}")
sl = fc.edge_note(wall, frw, fc.face_pick(bw, fw))
ok("face" in sl[0], "a face pick has no single direction: " + sl[0])

# =============================================================================================== the width and the height of one opening
pjO = fc.new_project("Opening")
pjO["source"] = srcP
pO = fc.add_panel(pjO, {"pattern": "welded", "mesh": "50", "wire": "2"})
pO["pick"]["plane"] = fc.face_pick(bP, tfP)
pO["pick"]["bnd"] = [fc.face_pick(bP, tfP)]
ok(fc.PARAMS and [k for k, *_r in fc.PARAMS][4:7] == ["mesh", "mesh_w", "mesh_h"], "the width and the height of an opening are parameters after the mesh size")
v0 = fc.numbers(pO["params"])
ok(v0["mesh_w"] is None and v0["mesh_h"] is None and fc.opening(v0) == (None, None), "empty: no opening of its own (the mesh size stands in)")
n0 = fc.build_panel(scP, pO)["mesh"]["stats"]["pieces"]
ok(n0 == 20, f"welded 50 mm over 600 x 400: {n0} wires")
pO["params"].update(mesh_w="60", mesh_h="25")
ok(fc.build_panel(scP, pO)["mesh"]["stats"]["pieces"] == 26, "welded 60 x 25: 10 + 16 wires")
pO["params"].update(mesh_w="60", mesh_h="")
ok(fc.opening(fc.numbers(pO["params"])) == (60.0, 60.0) and fc.build_panel(scP, pO)["mesh"]["stats"]["pieces"] == 17, "a width alone: the height is the width")
pO["params"].update(mesh_w="", mesh_h="25")
ok(fc.opening(fc.numbers(pO["params"])) == (None, 25.0) and fc.build_panel(scP, pO)["mesh"]["stats"]["pieces"] == 12 + 16, "a height alone: the width is the mesh size")
pO["params"].update(pattern="chicken", mesh_w="60", mesh_h="25")
ok(fc.opening(fc.numbers(pO["params"])) is None and fc.build_panel(scP, pO)["mesh"]["stats"]["pieces"] > 100, "chicken wire ignores them")
pO["params"].update(pattern="chain", mesh_w="", mesh_h="")
nc0 = fc.build_panel(scP, pO)["mesh"]["stats"]["pieces"]
pO["params"].update(mesh_w=str(50 * 2 ** 0.5), mesh_h=str(50 * 2 ** 0.5))
ok(fc.build_panel(scP, pO)["mesh"]["stats"]["pieces"] == nc0, f"chain link: empty is the diamond the mesh size made ({nc0} wires)")
pO["params"].update(mesh_w="80", mesh_h="40")
bO = fc.build_panel(scP, pO)
ok(bO["mesh"]["stats"]["pieces"] != nc0 and tuple(bO["mesh"]["opening"]) == (80.0, 40.0), "chain link 80 x 40")
pO["params"].update(mesh_w="abc")
try:
    fc.build_panel(scP, pO)
    ok(False, "an opening that is not a number")
except fc.FenceError as ex:
    ok(True, "an opening that is not a number is refused: " + str(ex))
pO["params"].update(mesh_w="80", mesh_h="40")
partO = fc.panel_part(bO, pO)
ok(float(partO["features"][0]["recipe"]["params"]["mesh_w"]) == 80.0 and float(partO["features"][0]["recipe"]["params"]["mesh_h"]) == 40.0, "the recipe of the part keeps the width and the height")
dO = pm.Document.from_json(json.dumps(partO))
dO.rebuild()
ok(dO.solid is not None and len(dO.solid.solids()) == bO["mesh"]["stats"]["pieces"], "and the part builds the same chain link from it")
# a part made before the width and the height existed (no such keys in its recipe) builds as it did
old_part = json.loads(json.dumps(partO))
rp = old_part["features"][0]["recipe"]["params"]
rp.pop("mesh_w"), rp.pop("mesh_h")
rp["mesh"] = "50"
dold = pm.Document.from_json(json.dumps(old_part))
dold.rebuild()
ok(dold.solid is not None and dold.status[dold.features[0]["id"]] == "ok" and len(dold.solid.solids()) == nc0, f"an old part (no opening in its recipe) is the chain link of the mesh size: {len(dold.solid.solids())} wires")
# a project file from before: no keys, and the file written now keeps them
oldp = json.loads(fc.to_json(pjO))
for q_ in oldp["panels"]:
    q_["params"].pop("mesh_w", None)
    q_["params"].pop("mesh_h", None)
pl_ = fc.from_json(json.dumps(oldp))
ok(pl_["panels"][0]["params"]["mesh_w"] == "" and pl_["panels"][0]["params"]["mesh_h"] == "", "an old project file gets empty openings")
ok(float(fc.recipe_of(bO, pO)["params"]["mesh_w"]) == 80.0 and fc.recipe_of(fc.build_panel(scP, pP), pP)["params"]["mesh_h"] == "", "(a recipe writes an opening left empty as empty)")

# =============================================================================================== old picks still open
old_pj = fc.new_project("OldPicks")
old_pj["source"] = srcP
po_ = fc.add_panel(old_pj, {"pattern": "welded", "mesh": "50", "wire": "2"})
po_["pick"] = {"plane": {"k": "base", "n": "Top"}, "bnd": [fc.edge_pick(bP, e) for e in tfP.edges()]}
for sp in po_["pick"]["bnd"]:
    sp.pop("off", None)
b_old = fc.build_panel(scP, po_)
ok(b_old is not None and abs(b_old["frame"].o[2]) < 1e-9, "a pick of a base plane and of edges (as an older file has them) builds as it did (a mesh in the Top plane)")
back = fc.from_json(fc.to_json(old_pj))
ok(back["panels"][0]["pick"]["plane"] == {"k": "base", "n": "Top"} and "off" not in back["panels"][0]["pick"]["bnd"][0], "and a project with them is written back without any offsets of its own")

# =============================================================================================== the plane's own offset (CFG-16)
pq = fc.add_panel(pj, {"pattern": "welded", "mesh": "50", "wire": "3"})
pq["pick"]["bnd"] = [fc.face_pick(b, tf)]
pq["pick"]["plane"] = {"k": "base", "n": "Top", "off": "40"}
fq = fc.build_panel(sc, pq)
ok(abs(fq["frame"].o[2] - 40) < 1e-9 and abs(fq["frame"].n[2] - 1) < 1e-9, f"a base plane moved by 40 along its normal: z = {fq['frame'].o[2]:.1f}")
ok(abs(fq["mesh"]["stats"]["area"] - 240000) < 1e-3, "the boundary is taken square onto the moved plane: the same 600 x 400 area")
pq["pick"]["plane"]["off"] = "-25"
ok(abs(fc.build_panel(sc, pq)["frame"].o[2] + 25) < 1e-9, "a negative offset goes the other way")
pq["pick"]["plane"]["off"] = "2*10"
ok(abs(fc.plane_of(sc, pq["pick"]["plane"]).o[2] - 20) < 1e-9, "the offset may be a formula (2*10 = 20)")
for none in ("", "  ", None, "0"):
    pq["pick"]["plane"]["off"] = none
    ok(abs(fc.plane_of(sc, pq["pick"]["plane"]).o[2]) < 1e-9, f"an empty or zero offset ({none!r}) leaves the plane where it is")
pq["pick"]["plane"] = fc.face_pick(b, tf)
pq["pick"]["plane"]["off"] = "-5"
ok(abs(fc.plane_of(sc, pq["pick"]["plane"]).o[2]) < 1e-9, "a face of the input moved by -5 along its outward normal: the top face (z = 5) comes to z = 0")
pq["pick"]["plane"]["off"] = "abc"
try:
    fc.plane_of(sc, pq["pick"]["plane"])
    ok(False, "text that is not a number is not an offset")
except fc.FenceError as ex:
    ok("abc" in str(ex), "text that is not a number is not an offset: " + str(ex))
asm_r.refs[0]["suppressed"] = False
scR2 = fc.Scene(asm_r.to_json())
ok(abs(fc.plane_of(scR2, {"k": "aref", "id": "R1", "off": "10"}).o[2] - 80.0) < 1e-6, "a reference plane of the assembly (z = 70) moved by 10: z = 80 - no assembly in between to hold the offset")
# the part of that panel keeps the moved plane, and so does the output assembly
pq["pick"]["plane"] = {"k": "base", "n": "Top", "off": "40"}
fq = fc.build_panel(sc, pq)
ok(abs(fc.recipe_of(fq, pq)["frame"]["o"][2] - 40) < 1e-9, "the recipe of the panel's part has the moved plane")
back2 = fc.from_json(fc.to_json(pj))
ok(back2["panels"][-1]["pick"]["plane"].get("off") == "40", "the offset is written to the project file and read back")
pj["panels"] = [q for q in pj["panels"] if q is pq]
oq, eq = fc.make_output(pj, sc)
ok(oq is not None and not eq and len(am.Assembly.from_json(json.dumps(oq)).components) == 2, "the output assembly has the plate and the panel on the moved plane")

print("fence core ok")
