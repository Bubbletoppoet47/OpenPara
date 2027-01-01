"""The Fencing Generator window (ICN-5: three steps): the ribbon (Plane, Boundary, Pattern; the offset is a fold-out of Pattern) and the panel of each step, the empty page while there is
no input, the input in the 3D view as the Part / Assembly windows show it (view cube, F fits, no view buttons), clicks (by pixel, as a mouse would) that pick the plane and the boundary
(a face, edges, the tubes of a frame, a plane square of the assembly or one of its reference planes) with the boxes and the red line for a click that cannot be used, the hover, an offset
of its own for each edge, the width and the height of one opening, several panels (listed by name), the marks on the ribbon, the output (always the input and the panels), the project
folder saved and opened again (old projects too)."""
import os as _o, sys as _s
_s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "addons_src", "fence"))
import faulthandler; faulthandler.dump_traceback_later(170, exit=True)
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("OPARA_NO_UPDATE", "1")
import json, tempfile
import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QFormLayout, QLabel, QLineEdit, QPushButton, QToolButton
app = QApplication([])
import ext, fence_ext, fence_core as fc, fence_icons, fence_tab as ft, viewpick, addons
from mate_slots import PromptBar
import asm_model as am
import exchange
import pm_model as pm
import ui_kit as K
K._panel_state = {}                                                  # the folds are remembered in this run only (not in the user's panels.json)
K._remember_panel = lambda key, value: K._panels().__setitem__(key, bool(value))
fence_ext.register(ext)
HERE = _o.path.dirname(_o.path.abspath(__file__))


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


def go(t, step):
    t.set_step(step)
    settle()


def seg_click(tab, label, value):
    for b in tab.box.findChildren(QPushButton):
        if b.property("value") == value:
            b.click()
            settle()
            return
    raise AssertionError((label, value))


def edit(tab, key, text):
    for e in tab.box.findChildren(QLineEdit):
        if e.property("key") == key:
            e.setText(text)
            e.editingFinished.emit()
            settle()
            return
    raise AssertionError(key)


def edit_edge(tab, i, text):
    for e in tab.box.findChildren(QLineEdit):
        if e.property("edge") == i:
            e.setText(text)
            e.editingFinished.emit()
            settle()
            return
    raise AssertionError(("edge", i))


def fields(tab):
    return {e.property("key"): e.text() for e in tab.box.findChildren(QLineEdit) if e.property("key")}


def texts(tab):
    return " | ".join(l.text() for l in tab.box.findChildren(QLabel))


def show(t, w=1300, h=800):
    t.resize(w, h)
    t.show()
    settle()
    pl = t.view.plotter
    pl.render_window.SetSize(pl.width(), pl.height())              # (no GL context offscreen: a pick needs a size)
    return t


def px(t, pt):
    pl = t.view.plotter
    pl.render_window.SetSize(pl.width(), pl.height())              # (the view has its size once the input is in and the page of the view shows)
    q = viewpick.project_display(pl, [pt])[0]
    return float(q[0]), float(q[1])


def click(t, pt):
    """A mouse click on the pixel where the 3D point is on the screen."""
    x, y = px(t, pt)
    t.view.on_click(x, y)
    settle()
    return x, y


def hover(t, pt):
    x, y = px(t, pt)
    t.view.on_move(x, y)
    settle()


def area(t, pn):
    return t.built[pn["id"]]["mesh"]["stats"]["area"]


def pieces(t, pn):
    return t.built[pn["id"]]["mesh"]["stats"]["pieces"]


from build123d import Box

# ======================================================================================================================================== the name and the ribbon
ok(addons.CATALOG["fence"]["name"] == "Fencing Generator", "the add-on is called Fencing Generator in the add-on list")
aj = json.load(open(os.path.join(HERE, "addons_src", "fence", "addon.json")))
ok(aj["name"] == "Fencing Generator" and aj["tabs"][0]["label"] == "Fencing Generator" and aj["id"] == "fence" and aj["tabs"][0]["kind"] == "fence" and aj["tabs"][0]["file_types"] == [".fence"],
   "its tab is called Fencing Generator; the id, the kind and .fence folders are as before (old projects open)")
t = ft.FenceTab()
show(t)
ok(t.ribbon.keys() == ["plane", "bnd", "pattern"], f"the ribbon has the three steps in the order they are done: {t.ribbon.keys()}")       # was: Input, Plane, Boundary, Offset, Pattern, Output
ok(set(t.pages) == {"plane", "bnd", "pattern"} and t.step == "plane" and t.ribbon.current() == "plane", "there are no Input, Offset or Output pages; a new window is on the Plane step")
ok(not any(hasattr(t, n) for n in ("btn_input", "btn_new", "btn_save", "lbl_input", "build_input", "build_output", "save_assembly", "import_linked", "new_project")),
   "no Input..., Import, New project... or Save assembly... button or method: the input is the Workbench's")
ok(t.scene is None and t.outer.currentWidget() is t.empty and not t.ribbon.isVisibleTo(t) and not t.btn_add.isEnabled(), "a new window shows the guidance page (no ribbon, no panels) while there is no input")
ok(t.empty.title.text() == "No input yet" and "Source cell" in t.empty.text.text(), f"and says where the input comes from: '{t.empty.text.text()[:80]}'")
ok(t.view.mode is None and t.pick_at((0, 0, 5)) is False, "a click does nothing without an input")
ok(not t.ribbon.button("plane").isEnabled() and not t.ribbon.button("bnd").isEnabled(), "the Plane and Boundary steps wait for an input")
# ---- the input
t.set_source_text(part_text(Box(600, 400, 10), "plate"), "plate", "part")
ok(t.scene is not None and len(t.scene.bodies) == 1 and t.outer.currentWidget() is t.split and t.ribbon.isVisibleTo(t) and t.btn_add.isEnabled(), "the input is loaded: the ribbon and the working view show")
ok(not t.p["panels"], "(choosing an input by the API makes no panel)")
t.after_input()
pn = t.panel()
ok(pn is not None and t.lst.count() == 1 and t.step == "plane" and t.slot == "plane" and t.view.mode == "plane", "the input chosen in the window: a first panel waits on the Plane step")
ok([t.ribbon.button(k).mark for k in ("plane", "bnd", "pattern")] == [None, None, None], "a new panel has no mark on any step")
ok([t.lst.item(i).text() for i in range(t.lst.count())] == ["Panel 1"], "the list shows the panel's name and nothing else, also while it waits for its picks")
ok(not t.box.findChildren(PromptBar) and not t.msg.isVisibleTo(t) and not t.lbl_cfg.isVisibleTo(t), "no prompt banner, no message line and no configuration box on the Plane step of a one-configuration input")
ok(t.slot_widgets[0].active and "click a plane or a flat face" in t.slot_widgets[0].hint, "the Plane box is lit and says what to click")
ok(not [l.text() for l in t.box.findChildren(QLabel) if l.text().startswith(("The plane the mesh", "The type follows", "The plane is drawn", "Input:", "Input is in"))], "none of the grey lines the step had (what it is for, the type, the drawing of the plane, the input) is there")
ok(t.view.plotter is not None and t.last_view_error is None, "the 3D view started and drew: " + str(t.last_view_error))
ok(t.ribbon.button("plane").isEnabled() and t.ribbon.button("bnd").isEnabled(), "the Plane and Boundary steps are open now")

# ======================================================================================================================================== the view: the input as a part shows it
v = t.view
ok(len(v.groups) >= 1 and v.size > 0, "the input is drawn as surfaces")
ok(set(v.show_checks) == {"planes", "fade"}, "the Show menu has Planes and Fade the input (and nothing else)")
v.show_checks["planes"].setChecked(True)
v.show_checks["fade"].setChecked(False)
settle()
ok(v.vis["planes"] and not v.vis["fade"] and {g["label"] for g in v.geo} == {"Front plane", "Top plane", "Right plane", "Origin"}, "Planes drawn: Front, Top and Right, and the origin")
op0 = [a.prop.opacity for a, _m in v.groups]
v.fade.setChecked(True)
settle()
ok(all(a.prop.opacity < 1.0 for a, _m in v.groups) and all(o == 1.0 for o in op0), "Fade the input makes the input see-through")
v.fade.setChecked(False)
settle()
v.show_checks["planes"].setChecked(False)
settle()
ok(len(v.geo) == 0, "Planes off: no plane squares")
v.show_checks["planes"].setChecked(True)
settle()
ok(len(v.geo) == 4, "and on again")

# ======================================================================================================================================== picking by pixel: the plane
ok(t.step == "plane" and t.slot == "plane" and "Pick the plane" not in texts(t), "the Plane step waits for the plane with no banner over it")
hit = v.item_at(*px(t, (0, 0, 5)))
ok(hit is not None and hit["kind"] == "face" and hit["face"].geom_type.name == "PLANE", "a pixel on the top face would take that face")
hover(t, (0, 0, 5))
ok(v.hover.actor is not None and "plate" in v.hint.text() and "flat face" in v.hint.text(), f"the hover outlines it and says what it is: '{v.hint.text()}'")
hover(t, (0, 0, 800))
ok(v.hover.actor is None and v.hint.text() == "", "away from the input the hover goes out")
click(t, (0, 0, 5))
pl_ = pn["pick"]["plane"]
ok(pl_ and pl_["k"] == "ref" and [r["k"] for r in pl_["refs"]] == ["face"] and t.step == "plane" and t.slot == "plane", "a click on the top face is the plane (the tool's pick); the Plane step stays for more picks")
ok(t.ribbon.button("plane").mark == "check", "the Plane step is ticked")
ok(abs(fc.plane_of(t.scene, pl_).o[2] - 5.0) < 1e-6 and "plate" in t.slot_widgets[0].text, f"the plane lies in the face (z = 5), and the box says what it is: '{t.slot_widgets[0].text}'")
t.plane_ok()
settle()
ok(t.step == "bnd" and t.slot == "bnd" and not t.msg.isVisibleTo(t), "OK goes on to the Boundary step (nothing is said about it)")

# ======================================================================================================================================== the boundary: prompt, boxes, refusals
ok(t.slot_widgets[1].active and not t.slot_widgets[0].active and not t.box.findChildren(PromptBar), "the Boundary step has its box lit and no banner")
ok(not [l.text() for l in t.box.findChildren(QLabel) if l.text().startswith(("Picked (click", "Esc stops"))], "and none of the grey lines under the boxes")
ok("plate" in t.slot_widgets[0].text, f"the Plane box shows what was picked: '{t.slot_widgets[0].text}'")
hover(t, (299.5, 0, 5))
ok(v.hover.actor is not None and "edge" in v.hint.text(), f"near an edge the hover is the edge: '{v.hint.text()}'")
for pt in ((299.5, 0, 5), (-299.5, 0, 5), (0, 199.5, 5)):
    click(t, pt)
ok(len(pn["pick"]["bnd"]) == 3 and all(s["k"] == "edge" for s in pn["pick"]["bnd"]) and t.errors.get(pn["id"]), f"three edges picked: {t.errors.get(pn['id'])}")
ok("3 picked" in t.slot_widgets[1].text, f"the Boundary box counts them: '{t.slot_widgets[1].text}'")
click(t, (0, 199.5, 5))
ok(len(pn["pick"]["bnd"]) == 2 and not t.msg.isVisibleTo(t), "a click on a picked edge again takes it out (said nowhere)")
click(t, (0, 199.5, 5))
click(t, (0, -199.5, 5))
ok(len(pn["pick"]["bnd"]) == 4 and pn["id"] not in t.errors and abs(area(t, pn) - 240000) < 1e-3, "four edges close up: the mesh is made")
ok(t.ribbon.button("bnd").mark == "check" and t.ribbon.button("pattern").mark == "check" and t.lst.item(0).text() == "Panel 1", "the Boundary step is ticked, and so is the Pattern (the panel is laid); the list still says only Panel 1")
# a plane square is not a boundary: the line says so, in red
before = len(pn["pick"]["bnd"])
fake = {"kind": "plane", "spec": {"k": "base", "n": "Top"}, "label": "Top plane"}
ok(t.on_item(fake) and len(pn["pick"]["bnd"]) == before and "not part of the boundary" in t.msg.text() and K.BAD in t.msg.styleSheet(), f"a plane square is refused with a red line: '{t.msg.text()}'")
# Tube centre wants faces of tubes, not edges
edge_it = v.item_at(*px(t, (299.5, 0, 5)))
ok(edge_it is not None and edge_it["kind"] == "edge", "(an edge under the pixel)")
t.change_src("centre")
ok(pn["pick"]["bnd"] == [] and t.slot == "bnd", "Boundary from Tube centre starts the picks again")
v.selector.kind = "general"
edge_it = v.item_at(*px(t, (299.5, 0, 5)))
if edge_it is not None and edge_it["kind"] == "edge":
    ok(t.on_item(edge_it) and not pn["pick"]["bnd"] and "Tubes are picked by a face" in t.msg.text(), f"an edge is refused for a tube: '{t.msg.text()}'")
t.change_src("outline")
# Esc stops picking
ok(t.slot == "bnd", "back to Outline, waiting for a click")
t.escape()
ok(t.slot is None and t.view.mode is None, "Esc stops picking")
ok(t.on_item(edge_it) is False, "and a click then takes nothing")
t.slot_widgets[1].picked.emit(1)
settle()
ok(t.slot == "bnd" and t.view.mode == "bnd", "clicking the Boundary box makes it wait for a click again")
# the selector bar: Face only takes faces
v.selector.kind = "face"
it = v.item_at(*px(t, (299.5, 0, 5)))
ok(it is not None and it["kind"] == "face", "with Face chosen in the selector an edge is not taken: the face is")
v.selector.kind = "edge"
it = v.item_at(*px(t, (0, 0, 5)))
ok(it is None or it["kind"] == "edge", "with Edge chosen a face is not taken")
v.selector.kind = "general"
# ---- the old test hook (a point of the surface)
n0 = len(pn["pick"]["bnd"])
pn["pick"]["bnd"] = []
for pt in ((299.5, 0, 5), (-299.5, 0, 5), (0, 199.5, 5), (0, -199.5, 5)):
    t.pick_at(pt)
ok(len(pn["pick"]["bnd"]) == 4, "pick_at (a point of the surface) still takes the edge under it")
t.pick_at((299.5, 0, 5))
ok(len(pn["pick"]["bnd"]) == 3, "and drops it")
t.pick_at((299.5, 0, 5))
ok(len(pn["pick"]["bnd"]) == 4, "and takes it again")

# ======================================================================================================================================== Pattern: the Calculated box, size, wire
go(t, "pattern")
ok("Mesh area" in texts(t) and t.calc is not None, "Pattern shows the Calculated box")
ok("Wires (pieces)" in texts(t) and t.lst.item(0).text() == "Panel 1", "the number of wires is in the Calculated box, not in the list")
edit(t, "mesh", "50")
edit(t, "wire", "3")
seg_click(t, "Pattern", "welded")
ok(pn["params"]["pattern"] == "welded" and pn["params"]["mesh"] == "50", "welded")
ok(pn["params"].get("mesh_w", "") == "" and pn["params"].get("mesh_h", "") == "", "(nothing typed in the opening fields: nothing stored)")
f_ = fields(t)
ok(f_.get("mesh_w") == "50" and f_.get("mesh_h") == "50" and "mesh" not in f_, f"welded mesh shows an opening width and height (50 x 50, from the mesh size): {f_}")
ok(pieces(t, pn) == 20, f"welded 50 mm: {pieces(t, pn)} wires (a 600 x 400 panel)")
edit(t, "mesh_w", "60")
edit(t, "mesh_h", "25")
ok(pn["params"]["mesh_w"] == "60" and pn["params"]["mesh_h"] == "25", "width 60 and height 25 are kept")
ok(pieces(t, pn) == 10 + 16, f"a welded opening of 60 x 25: 10 vertical + 16 horizontal wires = {pieces(t, pn)}")
edit(t, "mesh_h", "")
ok(pieces(t, pn) == 10 + 7 and fields(t).get("mesh_h") == "60", f"an empty height is the width: 60 x 60 = {pieces(t, pn)} wires (10 vertical + 7 horizontal)")
edit(t, "mesh_w", "100")
edit(t, "mesh_h", "20")
ok(pieces(t, pn) == 6 + 20, f"100 wide, 20 high: 6 vertical + 20 horizontal wires = {pieces(t, pn)}")
edit(t, "mesh_w", "")
edit(t, "mesh_h", "")
seg_click(t, "Pattern", "chain")
f_ = fields(t)
ok(abs(float(f_["mesh_w"]) - 50 * 2 ** 0.5) < 0.01 and abs(float(f_["mesh_h"]) - 50 * 2 ** 0.5) < 0.01, f"chain link shows the diamond's width and height (the mesh size 50 stands in for 70.71 corner to corner): {f_}")
n_old = pieces(t, pn)
edit(t, "mesh_w", str(50 * 2 ** 0.5))
edit(t, "mesh_h", str(50 * 2 ** 0.5))
ok(pieces(t, pn) == n_old, f"typing those numbers gives the same chain link as leaving them empty ({n_old} wires)")
edit(t, "mesh_w", "80")
edit(t, "mesh_h", "40")
res = t.built[pn["id"]]["mesh"]
ok(pieces(t, pn) != n_old and tuple(res["opening"]) == (80.0, 40.0), f"a chain link diamond 80 wide and 40 high: {pieces(t, pn)} wires, opening {res['opening']}")
ang = set()
for p_ in res["pieces"][:60]:
    d_ = np.asarray(p_[1]) - np.asarray(p_[0])
    ang.add(round(float(np.degrees(np.arctan2(d_[1], d_[0]))) % 180.0))
ok(ang <= {27, 153} and len(ang) == 2, f"its wires run at about +-26.6 degrees (the diagonals of 80 x 40): {sorted(ang)}")
seg_click(t, "Pattern", "chicken")
f_ = fields(t)
ok("mesh" in f_ and "mesh_w" not in f_, "chicken wire has the one mesh size, as before")
seg_click(t, "Show the twists", "yes")
ok(pn["params"]["detail"] == "yes" and t.last_view_error is None and t.built[pn["id"]] is not None, "Show the twists: the strands are drawn in the view: " + str(t.last_view_error))
seg_click(t, "Show the twists", "no")
ok(pn["params"]["detail"] == "no" and t.last_view_error is None, "and light again")
edit(t, "mesh", "0")
ok(pn["id"] in t.errors and "mesh size" in t.errors[pn["id"]] and t.built[pn["id"]] is None, "a mesh size of 0 is reported: " + t.errors[pn["id"]])
ok(t.err.text() == t.errors[pn["id"]], "and the red line says so")
ok(t.ribbon.button("pattern").mark == "ask" and t.errors[pn["id"]] in t.ribbon.button("pattern").toolTip() and t.ribbon.button("bnd").mark == "check", "the Pattern step is marked red, its tooltip gives the reason, Plane and Boundary stay green")
edit(t, "mesh", "50")
ok(pn["id"] not in t.errors and t.ribbon.button("pattern").mark == "check" and "mesh size" not in t.ribbon.button("pattern").toolTip(), "and put right again: green")
seg_click(t, "Pattern", "welded")
edit(t, "mesh_w", "")
edit(t, "mesh_h", "")

# ======================================================================================================================================== Offset: one for all, one for each edge
go(t, "pattern")
ok(t.slot is None and t.view.mode is None, "the Pattern step does not wait for clicks")
secs = t.pages["pattern"].findChildren(K.Section)
ok([x.title for x in secs] == ["Offset", "Advanced", "Calculated"], f"the Pattern step has the folds Offset, Advanced and Calculated, in that order: {[x.title for x in secs]}")
ok(not secs[0].is_open(), "Offset is closed until an offset is in use")
ok(secs[0].body.itemAt(0).widget().layout().rowWrapPolicy() == QFormLayout.RowWrapPolicy.WrapLongRows, "its rows wrap (a long label sits over its field): no sideways scroll bar")
ok("Offset of each edge" in texts(t) and len([e for e in t.box.findChildren(QLineEdit) if e.property("edge") is not None]) == 4, "the Offset step lists the four picked edges, each with a field of its own")
edit(t, "offset", "10")
ok(abs(area(t, pn) - 580 * 380) < 1e-3, "the offset above moves all four edges")
edit(t, "offset", "0")
i_px = next(i for i, s in enumerate(pn["pick"]["bnd"]) if abs(fc.find_edge(t.scene.bodies[0].solid, s["r"]).center().X - 300) < 1)      # the edge at x = +300
i_ny = next(i for i, s in enumerate(pn["pick"]["bnd"]) if abs(fc.find_edge(t.scene.bodies[0].solid, s["r"]).center().Y + 200) < 1)      # the edge at y = -200
i_nx = next(i for i, s in enumerate(pn["pick"]["bnd"]) if abs(fc.find_edge(t.scene.bodies[0].solid, s["r"]).center().X + 300) < 1)
i_py = next(i for i, s in enumerate(pn["pick"]["bnd"]) if abs(fc.find_edge(t.scene.bodies[0].solid, s["r"]).center().Y - 200) < 1)
edit_edge(t, i_px, "30")
ok(pn["pick"]["bnd"][i_px].get("off") == "30" and abs(area(t, pn) - 570 * 400) < 1e-3, f"an offset of 30 on one edge: the mesh is 570 x 400 ({area(t, pn):.0f})")
ok(t.pages["pattern"].findChildren(K.Section)[0].is_open(), "Offset opens by itself while an offset is in use")
edit_edge(t, i_ny, "50")
ok(abs(area(t, pn) - 570 * 350) < 1e-3, "and 50 on another: 570 x 350")
edit(t, "offset", "5")
ok(abs(area(t, pn) - (600 - 30 - 5) * (400 - 50 - 5)) < 1e-3, "the edges with no offset of their own follow the one above")
edit_edge(t, i_px, "")
ok("off" not in pn["pick"]["bnd"][i_px], "an empty field gives the edge back the offset above")
edit(t, "offset", "0")
edit_edge(t, i_ny, "")
edit_edge(t, i_nx, "-20")
ok(abs(area(t, pn) - 620 * 400) < 1e-3, "a negative own offset goes the other way (outward)")
edit_edge(t, i_nx, "")
edit_edge(t, i_px, "400")
edit_edge(t, i_nx, "400")
ok(pn["id"] in t.errors and "larger than the area" in t.errors[pn["id"]], f"offsets that eat the whole area are reported: {t.errors.get(pn['id'])}")
edit_edge(t, i_px, "")
edit_edge(t, i_nx, "")
ok(pn["id"] not in t.errors, "and put right again")
edit_edge(t, i_py, "12")
ok(fc.recipe_of(t.built[pn["id"]], pn) is not None, "the recipe of a panel with an edge offset is made")
t.view.show_focus(pn["pick"]["bnd"][i_py])
ok(t.view.focus.actor is not None, "the edge of the row being edited is lit in the view")
t.view.show_focus(None)
ok(t.view.focus.actor is None, "and put out")
edit_edge(t, i_py, "")

# ======================================================================================================================================== a wall: a vertical edge moves sideways, a horizontal one up and down
tw = ft.FenceTab()
show(tw)
tw.set_source_text(part_text(Box(600, 10, 400), "wall"), "wall", "part")
tw.after_input()
qw = tw.panel()
front = min(tw.scene.bodies[0].solid.faces(), key=lambda f: f.center().Y)
qw["pick"]["plane"] = fc.face_pick(tw.scene.bodies[0], front)
tw.set_step("bnd")
settle()
for pt in ((-300, -5, 0), (300, -5, 0), (0, -5, 200), (0, -5, -200)):
    click(tw, pt)
ok(len(qw["pick"]["bnd"]) == 4 and qw["id"] not in tw.errors and abs(area(tw, qw) - 240000) < 1e-3, f"four edges of a wall face: {tw.errors.get(qw['id'])}")
go(tw, "pattern")
tx = texts(tw)
ok("vertical edge" in tx and "horizontal edge" in tx and "sideways" in tx and "up and down" in tx, f"a vertical edge says it moves sideways, a horizontal one up and down: {tx[:300]}")
vi = next(i for i, s in enumerate(qw["pick"]["bnd"]) if abs(fc.find_edge(tw.scene.bodies[0].solid, s["r"]).center().X) > 100)
hi = next(i for i, s in enumerate(qw["pick"]["bnd"]) if abs(fc.find_edge(tw.scene.bodies[0].solid, s["r"]).center().Z) > 100)
edit_edge(tw, vi, "25")
ok(abs(area(tw, qw) - 575 * 400) < 1e-3, f"25 on a vertical edge takes 25 off the width: {area(tw, qw):.0f} = 575 x 400")
edit_edge(tw, hi, "40")
ok(abs(area(tw, qw) - 575 * 360) < 1e-3, f"and 40 on a horizontal edge takes 40 off the height: {area(tw, qw):.0f} = 575 x 360")
tw.close()

# ======================================================================================================================================== output (always the input and the panels)
out_a, errs_a = fc.make_output(t.p, t.scene)
ok(len(out_a["components"]) == 2 and not errs_a and "output" not in fc.new_project(), "the output is the input and the panel; the project has no output choice any more (no Fence only)")
t.p["output"] = {"fence_only": True}                            # a project saved before ICN-5 has the old choice: it is ignored
out_b, _e = fc.make_output(t.p, t.scene)
ok(len(out_b["components"]) == 2, "an old project that says Fence only still gives the input and the panel")
del t.p["output"]

# ======================================================================================================================================== a plane of the assembly, a second panel, the list
go(t, "plane")
ok(t.slot == "plane", "back on the Plane step")
top_face = max(t.scene.bodies[0].solid.faces(), key=lambda f: f.center().Z)
t.drop_plane_ref(0)
ok(pn["pick"]["plane"] is None and fc.waiting(pn) and t.ribbon.button("plane").mark != "check", "the box's cross takes the only pick away: no plane")
t.pick_base_plane("Front")
ok(pn["pick"]["plane"]["refs"] == [{"c": "@", "k": "plane", "r": {"n": "Front"}}] and pn["id"] in t.errors,
   "the plane can be a plane of the assembly (the edges no longer lie in it, so the area does not close)")
t.toggle_plane_ref(fc.face_pick(t.scene.bodies[0], top_face))
ok(len(pn["pick"]["plane"]["refs"]) == 2 and fc.ref_type(t.scene, pn["pick"]["plane"]) == "mid" and "not parallel" in t.errors.get(pn["id"], "") and "not parallel" in texts(t),
   f"a second pick changes the type to Mid plane, and the panel says why the two cannot make one: {t.errors.get(pn['id'])}")
t.toggle_plane_ref({"c": "@", "k": "plane", "r": {"n": "Front"}})
ok(len(pn["pick"]["plane"]["refs"]) == 1 and pn["id"] not in t.errors, "a pick clicked again is dropped: the top face alone is the plane again")
# ---- the plane's distance: a field of the Plane step, kept in the pick the tool makes (an older pick is turned into it when it is changed)
pn["pick"]["plane"] = fc.face_pick(t.scene.bodies[0], top_face)
t.changed(structural=True)
go(t, "plane")
ok("plane_d" in fields(t) and fields(t)["plane_d"] == "0", f"the Plane step has a Distance field, 0 to start with: {fields(t).get('plane_d')}")
edit(t, "plane_d", "12")
pl_ = pn["pick"]["plane"]
ok(pl_["k"] == "ref" and pl_["d"] == "12" and pn["id"] not in t.errors and abs(t.built[pn["id"]]["frame"].o[2] - 17.0) < 1e-6, f"a distance of 12 moves the top face (z = 5) to z = 17: {pl_}")
ok("12 mm off" in t.plane_summary(pn["pick"]["plane"]), f"and the plane's name (the Boundary step's Plane box) says it is moved: '{t.plane_summary(pn['pick']['plane'])}'")
edit(t, "plane_d", "")
ok(pl_["d"] == "0" and abs(t.built[pn["id"]]["frame"].o[2] - 5.0) < 1e-6, "emptying the field puts the plane back on the face")
edit(t, "plane_d", "abc")
ok(pn["id"] in t.errors, "text that is not a number is an error on the panel, not a crash")
edit(t, "plane_d", "")
ok(pn["id"] not in t.errors, "and it clears")
p2 = t.add_panel()
ok(t.sel == p2["id"] and t.slot == "plane" and t.step == "plane" and t.lst.count() == 2 and fc.waiting(p2), "a second panel waits for its picks on the Plane step")
ok([t.lst.item(i).text() for i in range(2)] == ["Panel 1", "Panel 2"], "the list has the names Panel 1 and Panel 2")
t.lst.item(1).setText("Gate")
ok(p2["name"] == "Gate" and t.lst.item(1).text() == "Gate", "a name typed in the list renames the panel")
t.lst.item(1).setText("Panel 2")
ok(p2["name"] == "Panel 2", "(and back)")
click(t, (0, 0, 5))
t.plane_ok()
settle()
click(t, (0, 0, 5))
ok(len(p2["pick"]["bnd"]) == 1 and p2["pick"]["bnd"][0]["k"] == "face" and abs(area(t, p2) - 240000) < 1e-3, "a click on the flat face itself is the boundary")
t.lst.setCurrentRow(0)
ok(t.sel == pn["id"], "choosing a panel in the list selects it")
t.remove_panel()
ok(t.sel == p2["id"] and len(t.p["panels"]) == 1 and pn["id"] not in t.built, "a panel can be removed")
tmp = tempfile.mkdtemp()
out_c, _e = fc.make_output(t.p, t.scene)
oa = am.Assembly.from_json(json.dumps(out_c))
ok(len(oa.components) == 2 and all(am.is_embedded(c["path"]) for c in oa.components), f"the output has the plate and the panel, everything inside: {[c['name'] for c in oa.components]}")
# ---- the project folder
proj = os.path.join(tmp, "Test.fence")
t.path = proj
ok(t.save() and os.path.isfile(os.path.join(proj, "project.json")), "the project is saved in its folder")
t2 = ft.FenceTab(None, proj)
ok(t2.scene is not None and len(t2.p["panels"]) == 1 and t2.p["panels"][0]["pick"] == t.p["panels"][0]["pick"] and t2.built, "and opened again with its picks")
ok(t2.step in ("pattern", "plane", "bnd"), f"it opens on the step that is still to do or the pattern ({t2.step})")
ok(ft.make_tab(None, proj).title() == "Test", "the tab is named after the folder")

# ======================================================================================================================================== a frame of tubes: pick the tubes' flat faces (Tube centre)
a = am.Assembly()
for nm, s_, pos in (("T1", Box(600, 40, 40), (300, 20, 20)), ("T2", Box(600, 40, 40), (300, 380, 20)), ("T3", Box(40, 320, 40), (20, 200, 20)), ("T4", Box(40, 320, 40), (580, 200, 20))):
    a.add_component(a.embed_part(nm, "part", json.loads(part_text(s_, nm))), nm, pos=pos, fixed=True)
t3 = ft.FenceTab()
show(t3)
t3.set_source_text(a.to_json(), "frame", "assembly")
t3.after_input()
q = t3.panel()
ok(len(t3.scene.bodies) == 4, "an assembly input: four tubes")
click(t3, (300, 20, 40))
ok(q["pick"]["plane"] and q["pick"]["plane"]["refs"][0]["k"] == "face" and t3.step == "plane", "the top face of a tube is the plane")
t3.plane_ok()
settle()
ok(t3.step == "bnd", "OK goes on to the boundary")
t3.change_src("centre")
for pt in ((300, 20, 40), (300, 380, 40), (20, 200, 40), (580, 200, 40)):
    click(t3, pt)
ok(len(q["pick"]["bnd"]) == 4 and abs(area(t3, q) - 560 * 360) < 1.0, f"Tube centre: four tubes' top faces: {area(t3, q):.0f} = 560 x 360")
ok("4 picked" in t3.slot_widgets[1].text and "Tubes" in t3.slot_widgets[1].label, "the box says Tubes and counts them")
go(t3, "pattern")
ok("Offset of each edge" not in texts(t3), "(no per-edge list for tubes: the offset moves the area between the tubes' middle lines)")
ok(not t3.last_view_error, "the view drew everything: " + str(t3.last_view_error))
rgbs = {tuple(np.round(np.asarray(m.cell_data["rgb"]).reshape(-1, 3)[0], 2)) for _a, m in t3.view.groups if "rgb" in m.cell_data}
ok(len(t3.view.groups) >= 1 and rgbs, "the tubes are drawn as a part is, with a colour for each cell")

# ======================================================================================================================================== planes of the assembly and its reference planes
a2 = am.Assembly()
base = a2.embed_part("Plate", "part", json.loads(part_text(Box(600, 400, 10), "Plate")))
a2.add_component(base, "Plate", pos=(300, 200, 5), fixed=True)
comp = a2.components[0]
a2.refs.append({"id": "R1", "name": "Mid plane", "kind": "refplane", "ptype": "offset",
                "refs": [{"c": comp["id"], "k": "face", "r": {"c": [0, 0, 5], "g": "PLANE", "n": [0, 0, 1]}}], "d": 60, "show": True})
t4 = ft.FenceTab()
show(t4)
t4.set_source_text(a2.to_json(), "plated", "assembly")
t4.after_input()
q4 = t4.panel()
v4 = t4.view
labels = {g["label"] for g in v4.geo}
ok(len(v4.geo) == 5 and any("Mid plane" in lb for lb in labels), f"the reference plane of the assembly is drawn with the three base planes and the origin: {labels}")
ref = next((g for g in v4.geo if g.get("spec", {}).get("k") == "aref"), None)
ok(ref is not None and ref["spec"]["id"] == "R1", "and it can be picked (a pick of kind aref)")
t4.on_item({"kind": "plane", "spec": ref["spec"], "label": ref["label"]})
ok(q4["pick"]["plane"]["refs"] == [{"c": "@", "k": "plane", "r": {"id": "R1"}}] and t4.step == "plane", "picking it makes it the plane")
t4.plane_ok()
settle()
ok(t4.step == "bnd", "OK goes on to the boundary")
fr = fc.plane_of(t4.scene, q4["pick"]["plane"])
o_ = np.asarray(getattr(fr, "o", None) if hasattr(fr, "o") else getattr(fr, "origin", [0, 0, 0]), float)
ok(abs(float(o_[2]) - 70.0) < 1e-6, f"its frame is the offset plane (60 mm above the plate's top face): z = {o_[2]:.3f}")
ok("Mid plane" in t4.slot_widgets[0].text, f"the Plane box names it: '{t4.slot_widgets[0].text}'")
t4.set_step("plane")
settle()
for nm in ("Top", "Right"):
    t4.scene.asm.world_show[nm] = False
t4.refresh_view(fit=False)
settle()
ok("Top plane" not in {g["label"] for g in v4.geo} and "Front plane" in {g["label"] for g in v4.geo}, "a plane switched off in the assembly is not drawn")
# ---- a click on a plane square (by pixel); only the reference plane and one below the plate are drawn
for nm in ("Front",):
    t4.scene.asm.world_show[nm] = False
t4.scene.asm.refs.append({"id": "R2", "name": "Under plane", "kind": "refplane", "ptype": "offset",
                          "refs": [{"c": comp["id"], "k": "face", "r": {"c": [0, 0, 5], "g": "PLANE", "n": [0, 0, 1]}}], "d": -60, "show": True})
t4.refresh_view(fit=False)
settle()
q4["pick"]["plane"] = None
t4.set_step("plane")
settle()
pl4 = t4.view.plotter
pl4.render_window.SetSize(pl4.width(), pl4.height())
it = v4.item_at(*px(t4, (300, 200, 70)))
ok(it is not None and it["kind"] == "plane" and it["spec"] == {"k": "aref", "id": "R1"}, f"a pixel on the reference plane's square (above the plate) takes the plane: {it and it.get('label')}")
hover(t4, (300, 200, 70))
ok(v4.hover.actor is not None and "Mid plane" in v4.hint.text(), f"and the hover lights the square: '{v4.hint.text()}'")
it = v4.item_at(*px(t4, (300, 200, 10)))
ok(it is not None and it["kind"] == "plane" and it["spec"]["id"] == "R1", "a plane square in front of the face (between the plate and the eye) is what a click takes")
t4.scene.asm.refs[0]["show"] = False
t4.refresh_view(fit=False)
settle()
it = v4.item_at(*px(t4, (300, 200, 10)))
ok(it is not None and it["kind"] == "face", "a plane square behind the face (the one below the plate) loses to the face")
t4.scene.asm.refs[0]["show"] = True
v4.vis["planes"] = False
t4.refresh_view(fit=False)
it = v4.item_at(*px(t4, (300, 200, 10)))
ok(it is not None and it["kind"] == "face" and not v4.geo, "with Planes off no plane is drawn or taken: the face under the pixel is")
v4.vis["planes"] = True
t4.refresh_view(fit=False)
t4.close()

# ======================================================================================================================================== old projects
old = fc.new_project("Old")
old["source"] = fc.source_from_text(part_text(Box(600, 400, 10), "plate"), "plate", "part")
sc0 = fc.Scene(old["source"]["asm"])
po = fc.add_panel(old, {"pattern": "chain", "mesh": "40", "wire": "2"})
top = max(sc0.bodies[0].solid.faces(), key=lambda f: f.center().Z)
po["pick"] = {"plane": fc.face_pick(sc0.bodies[0], top), "bnd": [fc.face_pick(sc0.bodies[0], top)]}
folder = os.path.join(tmp, "Old.fence")
fc.save(old, folder)
pj = json.load(open(os.path.join(folder, "project.json")))
for k in ("mesh_w", "mesh_h"):
    pj["panels"][0]["params"].pop(k, None)               # a file from before the width and the height of an opening
open(os.path.join(folder, "project.json"), "w").write(json.dumps(pj))
t5 = ft.FenceTab(None, folder)
b5 = t5.built.get(t5.p["panels"][0]["id"])
ok(b5 is not None and not t5.errors, f"a project from before the width and the height opens: {t5.errors}")
n_chain = b5["mesh"]["stats"]["pieces"]
res_old = fc.W.make(b5["frame"], b5["region"], "chain", 40.0, 2.0, 0.0, 1.5)
ok(res_old["stats"]["pieces"] == n_chain, f"and gives the chain link it always did ({n_chain} wires)")
t5.set_step("pattern")
f_ = fields(t5)
ok(abs(float(f_["mesh_w"]) - 40 * 2 ** 0.5) < 0.01, f"with the opening fields showing what the mesh size stood for: {f_}")
t5.close()


# ======================================================================================================================================== an input with several configurations (CFG-16)
import cfg_model
import sk_tools as sk


def block_part_cfg():
    d = pm.Document()
    d.params = {"L": "20"}
    s_ = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m_ = d.models[s_["id"]]
    sk.add_rect_corner(m_, (0, 0), (20, 20))
    sk.solve_model(m_)
    d.store_sketch(s_["id"])
    d.add(pm.new_feature("extrude", sketch=s_["id"], depth="L"))
    d.rebuild()
    d.cfg_add_col("g:L")
    for n_, v_ in (("Short", 10), ("Long", 40)):
        d.cfg_add(n_)
        d.cfg_set_cell(n_, "g:L", str(v_))
    d.cfg_apply("Default")
    d.rebuild()
    return json.loads(d.to_json())


A6 = am.Assembly()
path6 = A6.embed_part("Block", "part", block_part_cfg())
cA6 = A6.add_component(path6, "Block A", pos=(0, 0, 0), fixed=True)
cB6 = A6.add_component(path6, "Block B", pos=(100, 0, 0), fixed=True)
for c_ in (cA6, cB6):
    A6.cfg_add_col(f"c:{c_['id']}")
A6.cfg_add_col(f"x:{cB6['id']}")
for n_, pc_ in (("Tiny", "Short"), ("Huge", "Long")):
    A6.cfg_add(n_)
    for c_ in (cA6, cB6):
        A6.cfg_set_cell(n_, f"c:{c_['id']}", pc_)
for n_ in A6.cfg["names"]:
    A6.cfg_set_cell(n_, f"x:{cB6['id']}", n_ == "Tiny")
A6.cfg_apply("Default")
t6 = ft.FenceTab()
show(t6)
t6.set_source_text(A6.to_json(), "frame", "assembly")
t6.after_input()
q6 = t6.panel()
bA, bB = t6.scene.body(cA6["id"]), t6.scene.body(cB6["id"])
topA, topB = (max(b_.solid.faces(), key=lambda f: f.center().Z) for b_ in (bA, bB))
q6["pick"]["plane"], q6["pick"]["bnd"] = fc.face_pick(bA, topA), [fc.edge_pick(bA, e_) for e_ in topA.edges()]
q6b = t6.add_panel()
q6b["pick"]["plane"], q6b["pick"]["bnd"] = fc.face_pick(bB, topB), [fc.edge_pick(bB, e_) for e_ in topB.edges()]
t6.rebuild(q6)
t6.changed(structural=True)
ok(t6.lbl_cfg.isVisibleTo(t6) and t6.cfg.isVisibleTo(t6) and [t6.cfg.itemText(i) for i in range(t6.cfg.count())] == ["Default", "Tiny", "Huge"] and t6.cfg.currentText() == "Default",
   "an input with three configurations shows the Configuration box at the top (it was on the Input step)")
go(t6, "pattern")
secs6 = {x.title: x for x in t6.pages["pattern"].findChildren(K.Section)}
ok("Configurations" in secs6 and not secs6["Configurations"].is_open() and "The input has 3 configurations" not in texts(t6), "the per-configuration report is a closed fold under the Pattern step (it was on the Output step), and not worked out until it opens")
secs6["Configurations"].toggle.setChecked(True)
settle()
tx = texts(t6)
ok("The input has 3 configurations" in tx, f"opened, it says the input has three configurations: {tx[:120]}")
ok("Panel 1: in all 3" in tx, "a panel that could be made in each says so")
ok("Panel 2: not in Tiny" in tx and "no longer in the assembly" in tx, "a panel that could not be made in Tiny says where and why")
out6, errs6 = fc.make_output(t6.p, t6.scene)
ok(out6 is not None and list(errs6) == ["Panel 2 (Tiny)"], f"the output assembly is made with the same report: {errs6}")
go(t, "pattern")
ok("configurations" not in texts(t) and not t.cfg.isVisibleTo(t), "an input with one configuration shows no such box or list")
t6.close()
ok(not getattr(t, "last_view_error", None) and not getattr(t3, "last_view_error", None), "the view drew everything: " + str(getattr(t, "last_view_error", "")))
print("fence tab ok")
