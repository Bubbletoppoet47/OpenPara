"""Flat Pattern: lay a sheet-metal part flat (flatten.py, the 'flatten' feature, its panel, the 'Flat Pattern' configuration, the Tools menu).
The flat length of every bent sheet is checked against a hand calculation (the straight runs plus, for each bend, angle x (inner radius + K x thickness)),
from either side of the sheet; what cannot be flattened is refused with the faces that are the reason."""
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import math
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np
from build123d import Align, Axis, Box, Cylinder, Pos, Sphere, fillet

import exchange as ex
import flatten
import flatten_cases as fc
import naming as nmg
import pm_model as pm

T0 = 2.0


def check(cond, what):
    assert cond, what
    print("  ok", what)


def side(solid, nz, pick=max):
    """The biggest flat face of the sheet that looks up (nz = 1) or down (nz = -1)."""
    return pick([f for f in solid.faces() if f.geom_type.name == "PLANE" and abs(f.normal_at(f.center()).Z - nz) < 1e-6], key=lambda f: f.area)


def refused(solid, face, k=0.44):
    try:
        flatten.unfold(solid, face, k)
    except flatten.FlattenError as ex_:
        return ex_
    return None


# ------------------------------------------------------------------------------------------------------- the flat length against the hand calculation
print("flat length = straight runs + angle x (inner radius + K x thickness)")
W = 60.0
for name in ("HAT", "L_BRACKET", "U_CHANNEL", "Z_BRACKET", "ANGLED", "OBTUSE", "HAIRPIN"):
    pts = getattr(fc, name)
    body = fc.sheet(pts, t=T0, r_in=2.0, w=W)
    nb = len(pts) - 2
    want = fc.hand_length(pts, T0, 2.0, 0.44)
    for nz in (1.0, -1.0):
        u = flatten.unfold(body, side(body, nz), 0.44)
        got = max(u.size)
        check(abs(got - max(want, W)) < 1e-6 and abs(min(u.size) - min(want, W)) < 1e-6, f"{name}, fixed face looks {'up' if nz > 0 else 'down'}: {got:.4f} mm (by hand {want:.4f})")
        check(len(u.bends) == nb and abs(u.thickness - T0) < 1e-6, f"{name}: {nb} bends, thickness {u.thickness:.4f}")
        check(abs(u.area - want * W) < 1e-6 and abs(u.solid.volume - want * W * T0) < 1e-5, f"{name}: the plate is {want:.3f} x {W:.0f} x {T0:.0f}")
        check(len(u.solid.solids()) == 1 and u.solid.is_valid, f"{name}: one valid solid")
        check(len(u.solid.faces()) <= 8, f"{name}: the plate is a plain slab ({len(u.solid.faces())} faces)")

print("other thicknesses, radii and K-factors (hat channel)")
for t, r, k in ((1.0, 1.0, 0.33), (3.5, 5.0, 0.5), (0.8, 0.8, 0.0), (2.0, 0.5, 1.0), (6.0, 6.0, 0.44)):
    body = fc.sheet(fc.HAT, t=t, r_in=r, w=W)
    u = flatten.unfold(body, side(body, 1.0), k)
    want = fc.hand_length(fc.HAT, t, r, k)
    check(abs(max(u.size) - want) < 1e-6 and abs(u.thickness - t) < 1e-6, f"t {t}, inner radius {r}, K {k}: {max(u.size):.4f} mm (by hand {want:.4f})")

print("K = 0.5 keeps the material: the flat plate has the volume of the folded part; a bigger K makes the pattern longer")
body = fc.sheet(fc.HAT)
check(abs(flatten.unfold(body, side(body, 1.0), 0.5).solid.volume - body.volume) < 1e-6, "volume at K 0.5 = volume of the bent part")
lens = [max(flatten.unfold(body, side(body, 1.0), k).size) for k in (0.0, 0.25, 0.44, 0.5, 1.0)]
check(all(a < b for a, b in zip(lens, lens[1:])), f"longer with K: {[round(x, 3) for x in lens]}")

print("holes and notches")
u_ch = fc.holes(fc.sheet(fc.U_CHANNEL), (20, 0, 6), (0, 15, 6, "x"))             # one in the base, one in a leg
u = flatten.unfold(u_ch, side(u_ch, 1.0), 0.44)
want = fc.hand_length(fc.U_CHANNEL, T0, 2.0, 0.44) * W - 2 * math.pi * 9
check(abs(u.area - want) < 1e-6, f"two round holes stay round: area {u.area:.3f} (by hand {want:.3f})")
full = fc.hand_length(fc.L_BRACKET, T0, 2.0, 0.44) * W
bend_hole = fc.sheet(fc.L_BRACKET) - Pos(2.0, 0, 2.0) * Cylinder(3, 30).rotate(Axis.Y, 45)     # an oblique hole through the bend
for nz in (1.0, -1.0):
    u = flatten.unfold(bend_hole, side(bend_hole, nz), 0.44)
    check(u.solid.is_valid and 0.95 * full < u.area < full and len(u.bends) == 1, f"a hole across the bend, fixed face {'up' if nz > 0 else 'down'}: valid, area {u.area:.1f} of {full:.1f}")
notch = fc.sheet(fc.L_BRACKET) - Pos(0, 0, 0) * Box(6, 20, 6)
u = flatten.unfold(notch, side(notch, 1.0), 0.44)
check(u.solid.is_valid and u.area < full and abs(max(u.size) - fc.hand_length(fc.L_BRACKET, T0, 2.0, 0.44)) < 1e-6, "a notch across the bend is cut out of the flat pattern")

print("a flat plate and the fixed face on either side")
plate = Box(80, 40, 2)
u = flatten.unfold(plate, side(plate, 1.0), 0.44)
check(u.bends == [] and abs(u.size[0] - 80) < 1e-9 and abs(u.size[1] - 40) < 1e-9, "a plain plate: no bends, 80 x 40")

# ------------------------------------------------------------------------------------------------------- what cannot be flattened
print("refusals say why and mark the faces")
base = fc.sheet(fc.U_CHANNEL)
thick = fc.sheet(fc.L_BRACKET) + Pos(35, 0, -1.75) * Box(50, 60, 1.5)
e = refused(thick, side(thick, 1.0))
check(e is not None and "not the same thickness everywhere" in str(e) and "2 and 3.5 mm" in str(e) and e.marks, f"a thicker flange: {e}")
post = base + Pos(20, 0, 8) * Cylinder(3, 14)
for nz in (1.0, -1.0):
    e = refused(post, side(post, nz))
    check(e is not None and "not a plain sheet" in str(e) and e.marks, f"a post on the sheet, fixed face {'up' if nz > 0 else 'down'}: {len(e.marks)} faces marked")
MIN = (Align.MIN, Align.MIN, Align.MIN)
sharp = Box(60, 40, 2, align=MIN) + Box(2, 40, 30, align=MIN)
e = refused(sharp, side(sharp, 1.0))
check(e is not None and "not a plain sheet" in str(e) and e.marks, "a sharp fold (no bend radius) is refused")
outer = fillet(Box(60, 40, 50).edges().filter_by(Axis.Z), 4)
inner = fillet(Box(56, 36, 60).edges().filter_by(Axis.Z), 2)
tube = outer - inner
f = max([g for g in tube.faces() if g.geom_type.name == "PLANE" and abs(g.normal_at(g.center()).Y - 1) < 1e-6], key=lambda g: g.area)
e = refused(tube, f)
check(e is not None and "closes on itself" in str(e) and "open a seam" in str(e), f"a closed tube: {e}")
cyl = next(g for g in base.faces() if g.geom_type.name == "CYLINDER")
e = refused(base, cyl)
check(e is not None and "must be flat" in str(e), f"the fixed face is a bend: {e}")
shell = Sphere(20) - Sphere(18)
e = refused(shell, shell.faces()[0])
check(e is not None, "a ball shell cannot be flattened")
e = refused(base, side(base, 1.0), k=1.5)
check(e is not None and "between 0 and 1" in str(e), f"K out of range: {e}")
e = refused(base, side(base, 1.0), k=-0.1)
check(e is not None, "a negative K is refused")

# ------------------------------------------------------------------------------------------------------- the feature in a document
print("the feature in a part")
d = pm.Document()
imp = d.add(pm.new_feature("imported", brep=ex.pack(fc.sheet(fc.HAT)), source="hat.step", name="Hat"))
d.rebuild()
folded = d.solid
V_FOLDED = folded.volume
check(pm.NAMING.get("flatten") == "weak", "the feature's faces get weak names")
fl = d.add(pm.new_feature("flatten", face=None, kfactor="0.44", bends_on=True))
d.rebuild()
st = d.status[fl["id"]]
check(st.startswith("error") and pm.FLAT_WAITING in st and fl["name"] == "Flat-Pattern1", f"no face yet: waits for it ({st})")
check(d.solid is not None and abs(d.solid.volume - V_FOLDED) < 1e-6, "while it waits the folded part stays in the view")
face = side(d.solid, 1.0)
fl["face"] = d.face_ref(face, d.solid)
d.rebuild()
check(d.status[fl["id"]] == "ok", f"with the face it builds ({d.status[fl['id']]})")
res = d.ext_out[fl["id"]]
check(abs(res["thickness"] - 2) < 1e-9 and len(res["bends"]) == 4 and abs(res["size"][0] - fc.hand_length(fc.HAT, T0, 2.0, 0.44)) < 1e-6, "it leaves the thickness, the bends and the size for the panel")
check(abs(d.solid.volume - fc.hand_length(fc.HAT, T0, 2.0, 0.44) * W * T0) < 1e-5 and len(d.solid.faces()) < 12, "the part is the flat plate now")
nm = nmg.names_of(d.solid)
check(nm is not None and all(nm.of(x) for x in d.solid.faces()), "every face of the flat plate has a name")
names = [n for x in d.solid.faces() for n in nm.of(x)]
check(all(n.startswith((fl["id"] + "/~", imp["id"] + "/")) for n in names) and any(n.startswith(fl["id"] + "/~") for n in names),
      f"...the new ones weak (after the feature), the faces it kept by their old names ({names})")
check(nmg.names_of(folded).of(face)[0] in names, "the fixed face keeps the name it had in the folded part")
ref = d.face_ref(d.solid.faces()[0], d.solid)
check("name" in ref, "a face of the flat plate can be pointed at and found again")
check(d.resolve_face(ref, d.solid) is not None, "...and resolved")

d.params["KF"] = "0.5"
fl["kfactor"] = "KF"
d.rebuild()
check(d.status[fl["id"]] == "ok" and abs(d.solid.volume - V_FOLDED) < 1e-6, "the K-factor is a formula: K = KF = 0.5 keeps the volume")
fl["kfactor"] = "0.44"
fl["kfactor"] = "oops"
d.rebuild()
check(d.status[fl["id"]].startswith("error"), "a K-factor that is not a number is an error")
fl["kfactor"] = "0.44"
d.rebuild()
check(d.status[fl["id"]] == "ok", "...which goes when it is typed again")

print("the configurations")
check(("kfactor", "K-factor", "number") in d.feature_fields(fl), "the K-factor can be a column of a configuration")
d.cfg_add_col(f"s:{fl['id']}")
d.cfg_add("Flat Pattern", copy_of="Default")
d.cfg_apply("Flat Pattern")
d.cfg_set_cell("Default", f"s:{fl['id']}", True)
d.rebuild()
check(d.status[fl["id"]] == "ok" and d.cfg["active"] == "Flat Pattern", "Flat Pattern: the feature is on")
flat_vol = d.solid.volume
d.cfg_apply("Default")
d.rebuild()
check(d.status[fl["id"]] == "suppressed" and abs(d.solid.volume - V_FOLDED) < 1e-6, "Default: the feature is off and the part is folded")
d.cfg_apply("Flat Pattern")
d.rebuild()
check(abs(d.solid.volume - flat_vol) < 1e-6, "back in Flat Pattern: flat again")
d2 = pm.Document.from_json(d.to_json())
d2.rebuild()
check(d2.status[fl["id"]] == "ok" and abs(d2.solid.volume - flat_vol) < 1e-6 and d2.cfg["names"] == ["Default", "Flat Pattern"], "saved and opened again: the same")
d2.cfg_rename("Flat Pattern", "Laser file")
d2.rebuild()
check("Laser file" in d2.cfg["names"] and d2.status[fl["id"]] == "ok", "the configuration can be renamed")

print("a part that cannot be flattened keeps the folded part in the view and tells which faces")
d3 = pm.Document()
base_solid = fc.sheet(fc.U_CHANNEL) + Pos(20, 0, 8) * Cylinder(3, 14)
d3.add(pm.new_feature("imported", brep=ex.pack(base_solid), source="x.step", name="U"))
d3.rebuild()
f3 = d3.add(pm.new_feature("flatten", face=d3.face_ref(side(d3.solid, 1.0), d3.solid), kfactor="0.44", bends_on=True))
d3.rebuild()
check(d3.status[f3["id"]].startswith("error") and "not a plain sheet" in d3.status[f3["id"]], d3.status[f3["id"]])
marks = d3.ext_out[f3["id"]].get("marks")
check(marks and all(d3.resolve_face(m, d3.solid) is not None for m in marks), f"{len(marks)} marked faces can be found in the part")
check(abs(d3.solid.volume - base_solid.volume) < 1e-6, "the folded part is still the result")

print("deleting the feature takes its configuration columns with it")
d.remove(fl["id"])
d.rebuild()
check(d.cfg["cols"] == [] and all(not row for row in d.cfg["cells"].values()), f"no column of a feature that is gone ({d.cfg['cols']})")
check(abs(d.solid.volume - V_FOLDED) < 1e-6, "the part is folded again")
nothing = pm.Document()
nf = nothing.add(pm.new_feature("flatten", face=None, kfactor="0.44", bends_on=True))
nothing.rebuild()
check(nothing.status[nf["id"]].startswith("error") and "nothing to flatten" in nothing.status[nf["id"]], "a flatten with no part before it says so")

# ------------------------------------------------------------------------------------------------------- the window
print("the Part window")
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton, QToolButton
app = QApplication([])
import pm_app
import viewpick
import part_preview as pp

w = pm_app.MainWindow()
w.doc = pm.Document()
w.sel = None
w.update_all()
d = w.doc
check("flatten" in pp.NO_PREVIEW, "the feature is listed with the kinds that draw no preview")

tools = next((b for b in w.ribbon.findChildren(QToolButton) if b.text().strip() == "Tools"), None)
check(tools is not None and tools.menu() is not None, "the Part Features ribbon has a Tools button with a drop-down")
acts = tools.menu().actions()
check([a.text() for a in acts] == ["Part Generator", "Flat Pattern", "Text", "Weld"], f"Tools: {[a.text() for a in acts]}")        # Text joined the drop-down (PRT-11, Ian 13:18: text goes in Tools), Weld after it (PRT-14)
check(all(not a.icon().isNull() for a in acts), "each entry has its icon")
check(not tools.icon().isNull() and "partgen" not in w.act, "the Tools button has an icon; the Part Generator is no longer a button of its own")
labels_of_ribbon = [b.text().replace("\n", " ") for b in w.ribbon.findChildren(QToolButton)]
check("Part Generator" not in labels_of_ribbon, "no separate Part Generator button on the ribbon")

w.command("flatten")
check(d.solid is None and not d.features, "no part yet: Flat Pattern asks for one and adds nothing")
d.add(pm.new_feature("imported", brep=ex.pack(fc.sheet(fc.HAT)), source="hat.step", name="Hat"))
w.update_all(fit=True)
n_undo = len(w.undo)
w.command("flatten")
fl = d.features[-1]
check(fl["kind"] == "flatten" and w.sel == fl["id"] and w.created_new == fl["id"] and w.left.currentIndex() == 1, "Tools > Flat Pattern adds the feature and opens its panel")
check(w.flat_pick_active() and w.face_pick == fl["id"], "it waits for the click on the fixed face")
check(d.cfg["names"] == ["Default", "Flat Pattern"] and d.cfg["active"] == "Flat Pattern", "a 'Flat Pattern' configuration was made and is the one shown")
check(d.cfg["cells"]["Default"].get(f"s:{fl['id']}") is True and d.cfg["cells"]["Flat Pattern"].get(f"s:{fl['id']}") is False, "the feature is off in Default and on in Flat Pattern")
texts = [l.text() for l in w.props.findChildren(QLabel)]
check(any("Click the face that stays in place" in t for t in texts) and not any(t.startswith("error") for t in texts), f"the panel waits and shows no error ({texts})")
check("Stop picking" in [b.text() for b in w.props.findChildren(QPushButton)], "with a Stop picking button")
check("Click the face that stays in place" in w.statusBar().currentMessage(), "and the status line says which face")

folded_solid = w.shown_solid()
target = next(i for i, g in enumerate(folded_solid.faces()) if g == side(folded_solid, 1.0))
w.draw()
cid = int(np.where(np.array(w.view_cells.cell_data["face"]) == target)[0][0])
curved = next(i for i, g in enumerate(folded_solid.faces()) if g.geom_type.name == "CYLINDER")
cid_curved = int(np.where(np.array(w.view_cells.cell_data["face"]) == curved)[0][0])
orig = viewpick.pick_surface
try:
    viewpick.pick_surface = lambda pl, x, y, tolerance=0.0005: None
    w.pick_model(10, 10)
    check(not fl["face"] and w.flat_pick_active(), "a click on nothing changes nothing")
    viewpick.pick_surface = lambda pl, x, y, tolerance=0.0005: ((0, 0, 0), w.actor_part, cid_curved)
    w.pick_model(10, 10)
    check(not fl["face"] and w.flat_pick_active() and "flat face" in w.statusBar().currentMessage(), "a click on a bend is refused with a message")
    viewpick.pick_surface = lambda pl, x, y, tolerance=0.0005: ((0, 0, 0), w.actor_part, cid)
    w.pick_model(10, 10)
finally:
    viewpick.pick_surface = orig
check(fl["face"] and d.status[fl["id"]] == "ok" and w.face_pick is None, "a click on the big flat face flattens the part")
check(len(d.solid.faces()) < 12 and abs(max(d.solid.bounding_box().size.X, d.solid.bounding_box().size.Y) - 136.0956) < 1e-3, "the view shows the flat plate")
texts = [l.text() for l in w.props.findChildren(QLabel)]
for want in ("Fixed face: picked", "2 mm  (found from the part)", "4, inner radius 2 mm", "136.10 x 60.00 mm"):
    check(any(want in t for t in texts), f"the panel shows '{want}'")
btns = [b.text() for b in w.props.findChildren(QPushButton)]
check("Pick another face" in btns, "with a Pick another face button")
check(len(w.undo) > n_undo, "the pick can be undone")

w.draw()
n_on = len(w.plotter.renderer.GetActors())
fl["bends_on"] = False
w.draw()
n_off = len(w.plotter.renderer.GetActors())
fl["bends_on"] = True
check(n_on - n_off == 4, f"the four bend lines are drawn, and the check box takes them away ({n_on} -> {n_off} actors)")

next(b for b in w.props.findChildren(QPushButton) if b.text() == "Pick another face").click()
check(not fl["face"] and w.flat_pick_active(), "Pick another face takes the face back and waits for the click")
check(abs(d.solid.volume - fc.sheet(fc.HAT).volume) < 1e-6, "...and the folded part is in the view to click on")
w.do_undo()
d = w.doc
fl = d.feature(fl["id"])
check(fl is not None and fl["face"] and d.status[fl["id"]] == "ok", "undo puts the face back")

w.pm_ok()
check(w.face_pick is None, "OK ends the picking")

print("the faces that stop it are marked in the view")
w2 = pm_app.MainWindow()
w2.doc = pm.Document()
w2.sel = None
w2.update_all()
d = w2.doc
d.add(pm.new_feature("imported", brep=ex.pack(base_solid), source="x.step", name="U"))
w2.update_all(fit=True)
f4 = d.add(pm.new_feature("flatten", face=d.face_ref(side(d.solid, 1.0), d.solid), kfactor="0.44", bends_on=True))
w2.sel = f4["id"]
w2.left.setCurrentIndex(1)
w2.update_all()
texts = [l.text() for l in w2.props.findChildren(QLabel)]
check(any(t.startswith("error") and "not a plain sheet" in t for t in texts), "the panel shows the error")
n_marks = len(d.ext_out[f4["id"]]["marks"])
a0 = len(w2.plotter.renderer.GetActors())
f4["face"] = None
d.rebuild()
w2.draw()
a1 = len(w2.plotter.renderer.GetActors())
check(n_marks > 0 and a0 - a1 == n_marks, f"each of the {n_marks} marked faces is drawn over the part ({a0 - a1} actors)")
print("Cancel takes the feature and its configuration back")
w3 = pm_app.MainWindow()
w3.doc = pm.Document()
w3.sel = None
w3.update_all()
w3.doc.add(pm.new_feature("imported", brep=ex.pack(fc.sheet(fc.HAT)), source="hat.step", name="Hat"))
w3.update_all(fit=True)
w3.command("flatten")
check(w3.doc.cfg["names"] == ["Default", "Flat Pattern"], "Flat Pattern made its configuration")
w3.pm_cancel()
check([f["kind"] for f in w3.doc.features] == ["imported"] and w3.doc.cfg["names"] == ["Default"] and w3.doc.cfg["cols"] == [] and w3.face_pick is None,
      "Cancel: no feature, no configuration, no column, no picking")
import icons
px = lambda ic: ic.pixmap(20, 20).toImage()
check(all(px(a.icon()) == px(icons.ribbon_icon(a.text(), 20)) for a in acts), "the entries of Tools show the ribbon drawings of Part Generator and Flat Pattern")
print("OK flatten")
