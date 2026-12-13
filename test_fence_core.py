"""Fencing engine (addons_src/fence/fence_core.py): an input assembly (a part, or an assembly of tubes), the picks that give a plane and a boundary, the wire mesh laid in it,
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
ok(d3.status["F1"].startswith("error") and "Fencing" in d3.status["F1"] and "add-on" in d3.status["F1"], "without the add-on: " + d3.status["F1"])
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
pj["output"]["fence_only"] = True
out2, _e = fc.make_output(pj, sc)
ok(len(out2["components"]) == 1 and out2["components"][0]["name"] == "Panel 1", "fence only: just the panel")
pj["output"]["fence_only"] = False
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
print("fence core ok")
