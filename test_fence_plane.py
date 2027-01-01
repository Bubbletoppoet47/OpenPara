"""The Fencing Generator's Plane step is the assembly's reference plane tool (asm_refs.py): the plane is made from up to three picks (a face, an edge, a corner, a plane, an axis or
the origin) and a type (Offset distance, At angle, Parallel at point, Perpendicular, Mid plane, Through 3 points, Coincident), with a distance or an angle and Flip.  Here: every type
against refgeo, the older picks (a base plane, a reference plane or a face, with an offset) giving the same plane, the plane in each configuration of the input, the project file; the
panel (boxes of the type, the radio list that follows the picks, the fields, OK and Cancel, the red line); the view (corners, the origin and an axis picked by pixel, the picks lit and
the new plane drawn).  python test_fence_plane.py"""
import os as _o, sys as _s
_s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "addons_src", "fence"))
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("OPARA_NO_UPDATE", "1")
import json, tempfile
import numpy as np
from PyQt6.QtWidgets import QApplication, QCheckBox, QLabel, QLineEdit, QPushButton, QRadioButton
app = QApplication([])
import ext, fence_ext, fence_core as fc, fence_tab as ft, viewpick
import asm_model as am
import cfg_model
import exchange
import pm_model as pm
import refgeo
import sk_tools as sk
from build123d import Box
fence_ext.register(ext)


def ok(c, m):
    print(("  ok   " if c else "  FAIL ") + m)
    assert c, m


def part_text(solid, name):
    d = pm.Document()
    d.add(pm.new_feature("imported", brep=exchange.pack(solid), source=name + ".step"))
    return d.to_json()


def settle():
    for _ in range(3):
        app.processEvents()


def close(a, b, tol=1e-6):
    return float(np.max(np.abs(np.asarray(a, float) - np.asarray(b, float)))) < tol


def parallel(a, b):
    return abs(abs(float(np.asarray(a, float) @ np.asarray(b, float))) - 1.0) < 1e-6


def face_of(body, key):
    """The face of the body whose middle is the highest / lowest ... by key (a function of the face's middle)."""
    return max(body.solid.faces(), key=lambda f: key(f.center()))


def vertex_at(body, xyz):
    """A vertex reference of the body at the world point xyz."""
    sol = body.solid
    for v in sol.vertices():
        w = body.R @ np.array([v.center().X, v.center().Y, v.center().Z]) + body.t
        if np.linalg.norm(w - np.asarray(xyz, float)) < 1e-6:
            return {"k": "vertex", "c": body.id, "r": am.vertex_ref(v, sol)}
    raise AssertionError(("no vertex", xyz))


def edge_where(body, direction, at):
    """An edge reference of the body running along `direction` (a unit vector) whose middle is at the world point `at`."""
    for e in body.solid.edges():
        m = body.R @ np.array([e.position_at(0.5).X, e.position_at(0.5).Y, e.position_at(0.5).Z]) + body.t
        t = body.R @ np.array([e.tangent_at(0.5).X, e.tangent_at(0.5).Y, e.tangent_at(0.5).Z])
        if np.linalg.norm(m - np.asarray(at, float)) < 1e-6 and parallel(t, direction):
            return fc.edge_pick(body, e)
    raise AssertionError(("no edge", direction, at))


def ref(k, c, r=None):
    return {"c": c, "k": k, "r": r}


def spec(refs, t=None, d="0", ang="45", flip=False):
    return {"k": "ref", "refs": refs, "t": t, "d": d, "ang": ang, "flip": flip}


# =============================================================================================== the maths: every type of the tool, in the Fence's scene
a = am.Assembly()
for nm, solid, pos in (("Post1", Box(40, 40, 200), (20, 20, 100)), ("Post2", Box(40, 40, 200), (320, 20, 100)), ("Plate", Box(600, 400, 10), (300, 200, -5))):
    a.add_component(a.embed_part(nm, "part", json.loads(part_text(solid, nm))), nm, pos=pos, fixed=True)
sc = fc.Scene(a.to_json())
P1, P2, PL = (next(b for b in sc.bodies if b.name == n) for n in ("Post1", "Post2", "Plate"))
top1 = fc.face_pick(P1, face_of(P1, lambda c: c.Z))
right1 = fc.face_pick(P1, face_of(P1, lambda c: c.X))
left2 = fc.face_pick(P2, face_of(P2, lambda c: -c.X))
top2 = fc.face_pick(P2, face_of(P2, lambda c: c.Z))
Z, X, Y = np.array([0, 0, 1.0]), np.array([1.0, 0, 0]), np.array([0, 1.0, 0])
T = {"c": "@", "k": "plane", "r": {"n": "Top"}}
O = {"c": "@", "k": "origin", "r": None}

fr = fc.plane_of(sc, spec([top1], d="12"))
ok(close(fr.o[2], 212.0) and parallel(fr.n, Z), f"Offset distance: 12 mm from the top of Post 1 (z = 200): z = {fr.o[2]:.3f}")
ok(close(fc.plane_of(sc, spec([top1], d="12", flip=True)).o[2], 188.0), "Flip turns the distance round")
ok(close(fc.plane_of(sc, spec([top1], d="-12")).o[2], 188.0), "(and so does a negative distance)")
ok(close(fc.plane_of(sc, spec([T], d="7")).o[2], 7.0), "a plane of the assembly, 7 mm off: z = 7")
ok(fc.ref_type(sc, spec([top1])) == "offset" and fc.ref_type(sc, spec([top1], t="angle")) == "angle", "with no type chosen the type follows the picks; a type chosen stays")
fr = fc.plane_of(sc, spec([right1, left2]))
ok(fc.ref_type(sc, spec([right1, left2])) == "mid" and close(fr.o[0], 170.0) and parallel(fr.n, X), f"Mid plane: half way between the two posts' faces (x = 40 and 300): x = {fr.o[0]:.3f}")
hinge = edge_where(P1, Y, (40, 20, 200))
fr = fc.plane_of(sc, spec([top1, hinge]))
ok(fc.ref_type(sc, spec([top1, hinge])) == "angle", "(a face and an edge: At angle)")
fr = fc.plane_of(sc, spec([top1, hinge], ang="90"))
ok(parallel(fr.n, X) and close(fr.o, [40, 20, 200]), f"At angle: the top face turned 90 degrees about its edge stands up there: n = {np.round(fr.n, 3)}, o = {np.round(fr.o, 3)}")
foot = vertex_at(P2, (300, 0, 0))
fr = fc.plane_of(sc, spec([top1, foot]))
ok(fc.ref_type(sc, spec([top1, foot])) == "parallel" and close(fr.o[2], 0.0) and parallel(fr.n, Z), f"Parallel at point: parallel to the top of Post 1, through Post 2's foot: z = {fr.o[2]:.3f}")
fr = fc.plane_of(sc, spec([hinge, foot]))
ok(fc.ref_type(sc, spec([hinge, foot])) == "perp" and parallel(fr.n, Y) and close(fr.o, [300, 0, 0]), f"Perpendicular: square to an edge, through the corner: n = {np.round(fr.n, 3)}, o = {np.round(fr.o, 3)}")
c1, c2, c3 = (vertex_at(PL, p) for p in ((0, 0, 0), (600, 0, 0), (0, 400, 0)))
fr = fc.plane_of(sc, spec([c1, c2, c3]))
ok(fc.ref_type(sc, spec([c1, c2, c3])) == "three" and parallel(fr.n, Z) and close(fr.o[2], 0.0), "Through 3 points: three corners of the plate: z = 0")
fr = fc.plane_of(sc, spec([O, c2, c3]))
ok(close(fr.o, [0, 0, 0]) and parallel(fr.n, Z), "(the origin of the assembly is a point too)")
fr = fc.plane_of(sc, spec([hinge, foot], t="coincident"))
ok(close(float((np.array([40, 20, 200]) - fr.o) @ fr.n), 0.0) and close(float((np.array([300, 0, 0]) - fr.o) @ fr.n), 0.0), "Coincident: through an edge and a corner - both lie in the plane")
fr = fc.plane_of(sc, spec([right1], t="coincident"))
ok(close(fr.o[0], 40.0) and parallel(fr.n, X), "Coincident: on a face")
# an axis of the assembly
a.refs.append({"id": "R9", "name": "Axis 1", "kind": "refaxis", "ptype": "points", "refs": [O, vertex_at(P2, (300, 0, 200))], "show": True})
sc = fc.Scene(a.to_json())
P1, P2, PL = (next(b for b in sc.bodies if b.name == n) for n in ("Post1", "Post2", "Plate"))
AX = {"c": "@", "k": "axis", "r": {"id": "R9"}}
d_ax = np.array([300, 0, 200.0]) / np.linalg.norm([300, 0, 200.0])
fr = fc.plane_of(sc, spec([AX]))
ok(fc.ref_type(sc, spec([AX])) == "perp" and parallel(fr.n, d_ax) and close(fr.o, [0, 0, 0]), "Perpendicular to an axis of the assembly, through its point")
ok(fc.ref_entity(sc, ref("origin", "@"))["t"] == "point" and fc.ref_entity(sc, T)["t"] == "plane" and fc.ref_entity(sc, AX)["t"] == "axis", "the references of the assembly itself: origin, plane, axis")

# =============================================================================================== the older picks give the same plane
a.refs.append({"id": "R1", "name": "Plane 1", "kind": "refplane", "ptype": "offset", "refs": [top1], "d": 30, "show": True})
sc = fc.Scene(a.to_json())
P1 = next(b for b in sc.bodies if b.name == "Post1")
top1 = fc.face_pick(P1, face_of(P1, lambda c: c.Z))
for old in ({"k": "base", "n": "Right"}, {"k": "base", "n": "Right", "off": "4"}, {"k": "aref", "id": "R1"}, {"k": "aref", "id": "R1", "off": "-3"}, dict(top1), dict(top1, off="9")):
    f_old, f_new = fc.plane_of(sc, old), fc.plane_of(sc, fc.as_ref_plane(old))
    ok(close(f_old.o, f_new.o) and close(f_old.n, f_new.n) and close(f_old.ex, f_new.ex), f"{old['k']} {old.get('n') or old.get('id') or ''} {old.get('off', '')}: the plane of the tool made from it is the same")
keep = {"k": "base", "n": "Right", "off": "4"}
fc.as_ref_plane(keep)
ok(keep == {"k": "base", "n": "Right", "off": "4"}, "(turning an older pick into the tool's does not change it)")

# =============================================================================================== what cannot be made, and what is waiting
for bad, why in ((spec([top1, right1]), "not parallel"), (spec([c1, c2], t="three"), "three points"), (spec([top1], t="angle"), "edge or axis"),
                 (spec([c1, c2, c1], t="three"), "one line"), (spec([foot], t="offset"), "plane")):
    try:
        fc.plane_of(sc, bad)
        ok(False, f"{bad['t']} {why}")
    except fc.FenceError as ex:
        ok(why in str(ex), f"{[r['k'] for r in bad['refs']]}: '{ex}'")
try:
    fc.plane_of(sc, spec([fc.face_pick(P1, face_of(P1, lambda c: c.Z)) | {"c": "no-such-part"}]))
    ok(False, "a part that is gone")
except fc.FenceError as ex:
    ok("no longer in the assembly" in str(ex), f"a pick of a part that is gone is an error with a reason: '{ex}'")
pj = fc.new_project("Pl")
pn0 = fc.add_panel(pj)
ok(fc.waiting(pn0) and not fc.plane_picked(None) and not fc.plane_picked(fc.new_ref_plane()) and fc.plane_picked(spec([top1])) and fc.plane_picked({"k": "base", "n": "Top"}),
   "a plane with nothing picked is waiting, whatever its type")

# =============================================================================================== the project file
tmp = tempfile.mkdtemp()
pj["source"] = fc.source_from_text(a.to_json(), "frame", "assembly")
pn0["pick"]["plane"] = spec([top1, hinge], t="angle", d="3", ang="30", flip=True)
pn0["pick"]["bnd"] = [fc.face_pick(PL, face_of(PL, lambda c: c.Z))]
folder = os.path.join(tmp, "Pl.fence")
fc.save(pj, folder)
back = fc.load(folder)
ok(back["panels"][0]["pick"]["plane"] == pn0["pick"]["plane"], f"the plane's picks, type, distance, angle and flip are kept in the project: {back['panels'][0]['pick']['plane']['t']}")

# =============================================================================================== the plane in each configuration of the input
def block_part():
    d = pm.Document()
    d.params = {"L": "20"}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    sk.add_rect_corner(m, (0, 0), (20, 20))
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="L"))
    d.rebuild()
    d.cfg_add_col("g:L")
    for n, v in (("Short", 10), ("Long", 40)):
        d.cfg_add(n)
        d.cfg_set_cell(n, "g:L", str(v))
    d.cfg_apply("Default")
    d.rebuild()
    return json.loads(d.to_json())


A = am.Assembly()
cA = A.add_component(A.embed_part("Block", "part", block_part()), "Block A", pos=(0, 0, 0), fixed=True)
A.cfg_add_col(f"c:{cA['id']}")
for nm, pc in (("Tiny", "Short"), ("Huge", "Long")):
    A.cfg_add(nm)
    A.cfg_set_cell(nm, f"c:{cA['id']}", pc)
A.cfg_apply("Default")
TEXT = A.to_json()
huge = cfg_model.spec_of(A, "Huge")
scH = fc.Scene(TEXT, huge)
bH = scH.body(cA["id"])
tfH = max(bH.solid.faces(), key=lambda f: f.center().Z)
pjc = fc.new_project("Cfg")
pjc["source"] = {"name": "frame", "origin": "assembly", "asm": TEXT, "config": huge}
pnc = fc.add_panel(pjc, {"pattern": "welded", "mesh": "5", "wire": "1"})
pnc["pick"]["plane"] = spec([fc.face_pick(bH, tfH)], d="5")
pnc["pick"]["bnd"] = [fc.edge_pick(bH, e) for e in tfH.edges()]
names, shown, res = fc.build_each(pjc, scH)
zs = [round(res["Panel 1"][n]["frame"].o[2], 3) for n in names] if all(isinstance(res["Panel 1"][n], dict) for n in names) else res["Panel 1"]
ok(names == ["Default", "Tiny", "Huge"] and zs == [25.0, 15.0, 45.0], f"the plane 5 mm over the top face lies at z = 25, 15 and 45 in the three configurations: {zs}")
pnc["pick"]["plane"] = spec([fc.face_pick(bH, tfH), {"c": "@", "k": "plane", "r": {"n": "Top"}}])
names, shown, res = fc.build_each(pjc, scH)
zs = [round(res["Panel 1"][n]["frame"].o[2], 3) for n in names] if all(isinstance(res["Panel 1"][n], dict) for n in names) else res["Panel 1"]
ok(zs == [10.0, 5.0, 20.0], f"a Mid plane between the top face and the Top plane of the assembly is half the block's height in each configuration: {zs}")
pnc["pick"]["plane"] = spec([fc.face_pick(bH, tfH), {"c": "@", "k": "plane", "r": {"n": "Right"}}])
names, shown, res = fc.build_each(pjc, scH)
ok(all(not isinstance(res["Panel 1"][n], dict) for n in names) or all("parallel" in str(res["Panel 1"][n]) for n in names if not isinstance(res["Panel 1"][n], dict)),
   f"a plane that cannot be made says so in each configuration instead of stopping the others: {res['Panel 1']}")

# =============================================================================================== the window: the Plane step
a2 = am.Assembly()
plate = a2.add_component(a2.embed_part("Plate", "part", json.loads(part_text(Box(600, 400, 10), "Plate"))), "Plate", pos=(400, 300, 5), fixed=True)
a2.add_component(a2.embed_part("Post", "part", json.loads(part_text(Box(40, 40, 100), "Post"))), "Post", pos=(200, 200, 60), fixed=True)
sc2 = fc.Scene(a2.to_json())
bp = next(b for b in sc2.bodies if b.name == "Plate")
a2.refs.append({"id": "R1", "name": "Axis 1", "kind": "refaxis", "ptype": "points", "refs": [O, vertex_at(bp, (100, 100, 10))], "show": True})
TXT2 = a2.to_json()


def show(t, w=1500, h=900):
    t.resize(w, h)
    t.show()
    settle()
    pl = t.view.plotter
    pl.render_window.SetSize(pl.width(), pl.height())
    return t


def px(t, pt):
    pl = t.view.plotter
    pl.render_window.SetSize(pl.width(), pl.height())              # (the view has its size once the input is in and the page of the view shows)
    q = viewpick.project_display(pl, [pt])[0]
    return float(q[0]), float(q[1])


def click(t, pt):
    x, y = px(t, pt)
    t.view.on_click(x, y)
    settle()


def hover(t, pt):
    x, y = px(t, pt)
    t.view.on_move(x, y)
    settle()


def texts(t):
    return " | ".join(l.text() for l in t.box.findChildren(QLabel))


def fields(t):
    return {e.property("key"): e.text() for e in t.box.findChildren(QLineEdit) if e.property("key")}


def edit(t, key, text):
    for e in t.box.findChildren(QLineEdit):
        if e.property("key") == key:
            e.setText(text)
            e.editingFinished.emit()
            settle()
            return
    raise AssertionError(key)


def button(t, text):
    return next((b for b in t.box.findChildren(QPushButton) if text in b.text()), None)


def radios(t):
    return {r.text(): r for r in t.box.findChildren(QRadioButton)}


def checked(t):
    return [n for n, r in radios(t).items() if r.isChecked()]


t = ft.FenceTab()
show(t)
t.set_source_text(TXT2, "frame", "assembly")
t.after_input()
settle()
pn = t.panel()
v = t.view
ok(t.step == "plane" and t.slot == "plane" and v.mode == "plane", "a new panel waits on the Plane step")
ok([w.label for w in t.slot_widgets] == [refgeo.SLOTS["offset"][0][0]] and "Boundary" not in texts(t), f"its boxes are the picks of the type (not the Boundary): {[w.label for w in t.slot_widgets]}")
ok(set(radios(t)) == {n for _t, n, _nd, _tp in refgeo.PLANE_TYPES} and checked(t) == ["Offset distance"], f"the seven types of the assembly's tool are listed: {checked(t)}")
ok(button(t, "OK") is not None and button(t, "Cancel") is not None, "OK and Cancel are there while the view waits for a pick")
ok("Pick the plane" not in texts(t) and "Click a box" not in texts(t) and not t.msg.text(), "no line on top (the boxes and the view's hint say what to pick)")
ok("Distance (mm)" in " ".join(l.text() for l in t.box.findChildren(QLabel)) and fields(t).get("plane_d") == "0" and "plane_ang" not in fields(t), "Offset distance has a Distance field, 0 to start with")
ok(set(v.selector.allowed) >= {"general", "point", "edge", "face"} and "body" not in v.selector.allowed, f"the selector has General, Point, Edge and Face: {sorted(v.selector.allowed)}")

# ---- picks by pixel: a face, a second face (the type follows), a corner, the origin, an axis
hover(t, (500, 400, 10))
ok(v.hover.actor is not None and "Plate: flat face" in v.hint.text(), f"the hover lights a face: '{v.hint.text()}'")
click(t, (500, 400, 10))
pl_ = pn["pick"]["plane"]
ok(pl_["k"] == "ref" and [r["k"] for r in pl_["refs"]] == ["face"] and abs(fc.plane_of(t.scene, pl_).o[2] - 10.0) < 1e-6, "a click on the plate's top face: the plane lies in it (z = 10)")
ok("The type follows" not in texts(t) and t.slot_widgets[0].text == "Plate: face", "no grey note about the type; the first box names the pick")
click(t, (200, 200, 110))
ok(len(pl_["refs"]) == 2 and checked(t) == ["Mid plane"] and abs(fc.plane_of(t.scene, pl_).o[2] - 60.0) < 1e-6, f"a second face: the type becomes Mid plane, half way (z = 60): {checked(t)}")
ok([w.label for w in t.slot_widgets] == ["Plane or face", "Parallel plane or face"] and t.plane_summary(pl_) == "Half way between Plate: face and Post: face", f"two boxes, and the plane is named (for the Boundary step's box): {[w.label for w in t.slot_widgets]}")
click(t, (200, 200, 110))
ok(len(pl_["refs"]) == 1 and not t.msg.text() and checked(t) == ["Offset distance"], "a pick clicked again is dropped (and the type follows)")
hover(t, (100, 100, 10))
ok(v.hover.actor is not None and "Plate: point" in v.hint.text(), f"near a corner the hover is the corner: '{v.hint.text()}'")
click(t, (100, 100, 10))
ok([r["k"] for r in pl_["refs"]] == ["face", "vertex"] and checked(t) == ["Parallel at point"] and abs(fc.plane_of(t.scene, pl_).o[2] - 10.0) < 1e-6, f"a corner: Parallel at point ({checked(t)})")
click(t, (700, 100, 10))
ok(len(pl_["refs"]) == 3 and [w.label for w in t.slot_widgets][-1] == "Not used by this type", f"a third pick that the type does not use gets a box that says so: {[w.label for w in t.slot_widgets]}")
click(t, (700, 500, 10))
ok(len(pl_["refs"]) == 3 and [r["k"] for r in pl_["refs"]] == ["vertex"] * 3 and checked(t) == ["Through 3 points"], f"at most three picks are kept, the newest: {[r['k'] for r in pl_['refs']]} {checked(t)}")
ok(abs(fc.plane_of(t.scene, pl_).o[2] - 10.0) < 1e-6 and t.plane_summary(pl_) == "Through Plate: point, Plate: point and Plate: point", "three corners of the plate make the plane z = 10")
# the type chosen by the person stays
radios(t)["At angle"].setChecked(True)
settle()
ok(pl_["t"] == "angle" and "Angle (deg)" in " ".join(l.text() for l in t.box.findChildren(QLabel)) and "plane_ang" in fields(t) and "plane_d" not in fields(t), "choosing a type fixes it: At angle has an Angle field and no Distance")
ok("edge or axis" in texts(t) and "The type follows what you pick" not in texts(t), f"a type the picks cannot make says why, in red: '{[l.text() for l in t.box.findChildren(QLabel) if 'edge or axis' in l.text()][:1]}'")
for i in (2, 1, 0):
    t.drop_plane_ref(i)
ok(pn["pick"]["plane"] is None and fc.waiting(pn), "the boxes' crosses take the picks away, one by one: no plane left")
# the origin, an axis, a plane square
click(t, (0, 0, 0))
ok(pn["pick"]["plane"]["refs"] == [O], f"the origin of the assembly is a pick: {pn['pick']['plane']['refs']}")
click(t, (0, 0, 0))
ok(pn["pick"]["plane"] is None, "(clicked again, it goes)")
axu = np.array([100.0, 100.0, 10.0]) / np.linalg.norm([100.0, 100.0, 10.0])
axp = next((tuple(axu * s_) for s_ in range(20, 140, 6) if (lambda it: it is not None and it["kind"] == "axis")(v.item_at(*px(t, tuple(axu * s_))))), None)
ok(axp is not None, "somewhere along the axis the pixel takes the axis (it is a line through space, behind nothing)")
hover(t, axp)
ok(v.hover.actor is not None and "Axis 1" in v.hint.text(), f"an axis of the assembly is lit under the cursor: '{v.hint.text()}'")
click(t, axp)
ok(pn["pick"]["plane"]["refs"] == [{"c": "@", "k": "axis", "r": {"id": "R1"}}] and checked(t) == ["Perpendicular"], f"and picked: the plane is square to it ({checked(t)})")
t.drop_plane_ref(0)
v.selector.kind = "point"
ok(v.item_at(*px(t, (500, 400, 10))) is None and v.item_at(*px(t, (100, 100, 10)))["kind"] == "vertex", "the Point selector takes corners only")
v.selector.kind = "edge"
it = v.item_at(*px(t, (400, 100, 10)))
ok(it is not None and it["kind"] == "edge" and v.item_at(*px(t, (500, 400, 10))) is None, "the Edge selector takes edges only")
v.selector.kind = "face"
ok(v.item_at(*px(t, (100, 100, 10))) is not None and v.item_at(*px(t, (100, 100, 10)))["kind"] != "vertex", "the Face selector takes faces (and planes) only")
v.selector.kind = "general"

# ---- the fields, Flip, OK and Cancel
click(t, (500, 400, 10))
edit(t, "plane_d", "12")
pl_ = pn["pick"]["plane"]
ok(pl_["d"] == "12" and abs(fc.plane_of(t.scene, pl_).o[2] - 22.0) < 1e-6 and t.plane_summary(pl_) == "Parallel to Plate: face, 12 mm off", f"a distance of 12 mm: the plane lies at z = 22 and is named so: '{t.plane_summary(pl_)}'")
t.box.findChildren(QCheckBox)[0].setChecked(True)
settle()
ok(pl_["flip"] is True and abs(fc.plane_of(t.scene, pl_).o[2] - (-2.0)) < 1e-6 and "flipped" in t.plane_summary(pl_), "Flip turns the distance round (z = -2)")
t.box.findChildren(QCheckBox)[0].setChecked(False)
settle()
edit(t, "plane_d", "abc")
ok(any("abc" in l.text() and "color" in l.styleSheet() for l in t.box.findChildren(QLabel)), "a distance that is not a number is said in red")
edit(t, "plane_d", "12")
# the drawing: the picked face is lit, the plane drawn with a dashed outline
n_actors = len(v.plotter.renderer.actors)
edit(t, "plane_d", "0")
ok(len(v.plotter.renderer.actors) < n_actors and not t.last_view_error, f"a plane that is not the picked one is drawn: {n_actors} actors against {len(v.plotter.renderer.actors)} when it lies in the face")
edit(t, "plane_d", "12")
ok(v.spec_geometry({"k": "base", "n": "Right", "off": "2"}) is not None, "a plane with an offset of its own is found for lighting (it vanished before)")
for r_, kind in ((O, "point"), (T, "plane"), ({"c": "@", "k": "axis", "r": {"id": "R1"}}, "line"), (fc.face_pick(sc2.body(plate["id"]), face_of(sc2.body(plate["id"]), lambda c: c.Z)), "face"),
                 (vertex_at(sc2.body(plate["id"]), (100, 100, 10)), "point")):
    g = v.ref_geometry(r_)
    ok(g is not None and g[0] == kind, f"{r_['k']}: drawn as a {kind}")
# OK with a plane that is made goes on to the Boundary; Cancel brings the plane back
t.plane_ok()
t.set_step("plane")
settle()
orig = json.loads(json.dumps(pn["pick"]["plane"]))
ok(t.plane_orig is not None and t.plane_orig[1] == orig, "(the step is opened again: what Cancel brings back is this plane)")
click(t, (200, 200, 110))
ok(len(pn["pick"]["plane"]["refs"]) == 2, "(a second pick)")
t.plane_cancel()
settle()
ok(pn["pick"]["plane"] == orig and t.slot is None and v.mode is None and button(t, "OK") is None, "Cancel brings the plane back as it was when the step was opened, and stops picking")
ok(t.plane_summary(pn["pick"]["plane"]) == "Parallel to Plate: face, 12 mm off", "(and the plane is named as it was)")
t.plane_box_clicked(0)
settle()
ok(t.slot == "plane" and button(t, "OK") is not None, "clicking a box makes the view wait for a pick again")
click(t, (200, 200, 110))
t.plane_ok()
settle()
ok(t.step == "bnd" and t.slot == "bnd" and len(pn["pick"]["plane"]["refs"]) == 2 and not t.msg.text(), "OK keeps the plane and goes on to the Boundary step")
ok(t.slot_widgets[0].text.startswith("Half way between") and t.slot_widgets[1].label == "Boundary", f"its Plane box says what the plane is: '{t.slot_widgets[0].text}'")
go = t.set_step
go("plane")
settle()
radios(t)["Through 3 points"].setChecked(True)
settle()
t.plane_ok()
ok(t.step == "plane" and "pick" in t.msg.text() and t.slot == "plane", f"OK is refused for a plane that cannot be made, and says why: '{t.msg.text()}'")
t.plane_cancel()
settle()
ok(pn["pick"]["plane"]["t"] is None and len(pn["pick"]["plane"]["refs"]) == 2, "(Cancel brings the type back too)")

# ---- an older project: the pick shows as the tool's plane and is only changed when the person changes it
t.set_step("plane")
settle()
tb = t.scene.body(plate["id"])
pn["pick"]["plane"] = dict(fc.face_pick(tb, face_of(tb, lambda c: c.Z)), off="12")
t.changed(structural=True)
settle()
ok(pn["pick"]["plane"]["k"] == "face" and fields(t).get("plane_d") == "12" and t.plane_summary(pn["pick"]["plane"]) == "Parallel to Plate: face, 12 mm off", "an older pick (a face with an offset of 12) is shown as an Offset distance of 12 - and is not changed by being shown")
edit(t, "plane_d", "20")
ok(pn["pick"]["plane"]["k"] == "ref" and pn["pick"]["plane"]["d"] == "20" and pn["pick"]["plane"]["refs"][0]["k"] == "face", "changing it makes the pick the tool's own")
ok(not t.last_view_error, "the view drew everything: " + str(t.last_view_error))
t.close()
print("fence plane ok")
