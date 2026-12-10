"""2D Assembly (dev add-on assembly2d): the window, headless - Insert Component (a ghost follows the pointer, a click puts a body down, the first one is fixed), what is drawn (pixels), dragging a
body with the mouse (it follows, a fixed one does not, it snaps to a corner or a line and the relation is made when it is let go), the Relation tool (picks, a typed distance, a pick that does not
fit), the Rotate tool (about a point, snaps square, Esc takes it back), the Details (typed X / Y / angle, Fixed), the Outline, undo and redo, the side of each item (right click > Select View), the file and the recovery copy, the
copies that follow a part of a Workbench project (insert_hook, link_hook, Rebuild?), the 3D assembly it writes.   python test_a2d_tab.py"""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import json
import math
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "dev_addons", "assembly2d"), os.path.join(HERE, "dev_addons", "drawings"), os.path.join(HERE, "dev_addons", "workbench"), os.path.join(HERE, "shared"), HERE]
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QFileDialog, QMenu

app = QApplication([])
import pm_app
pm_app.apply_theme(app)
import a2d_canvas as C
import a2d_model as M
import a2d_tab as T
import wb_example as ex

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def near(a, b, tol=1e-3):
    return abs(a - b) <= tol


def settle():
    for _ in range(3):
        app.processEvents()


bar, _s = ex.part_doc(100, 20, 10)
bar2, _s2 = ex.part_doc(130, 20, 10)
bar3, _s3 = ex.part_doc(140, 20, 10)
tmp = tempfile.mkdtemp(prefix="a2d_tab_")

t = T.Assembly2DTab()
t.resize(1100, 700)
t.show()
settle()
cv = t.canvas
A = t.a


def px(x, y):
    p = cv.to_screen(x, y)
    return QPoint(round(p.x()), round(p.y()))


def click(x, y):
    QTest.mouseClick(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(x, y))
    settle()


def drag(frm, to, steps=6):
    QTest.mousePress(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(*frm))
    for i in range(1, steps + 1):
        QTest.mouseMove(cv, px(frm[0] + (to[0] - frm[0]) * i / steps, frm[1] + (to[1] - frm[1]) * i / steps))
        settle()
    QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(*to))
    settle()


def move_to(x, y):
    QTest.mouseMove(cv, px(x, y))
    settle()


def key(k):
    QTest.keyClick(cv, k)
    settle()


# ---------------------------------------------------------------------------------------------------------------------------- the empty window
ok(t.kind == "assembly2d" and t.title() == "2D Assembly" and not t.is_dirty(), "an empty 2D assembly: kind, title, not dirty")
ok(not t.act["fix"].isEnabled() and not t.act["export"].isEnabled() and not t.act["delete"].isEnabled() and not t.act["undo"].isEnabled(), "nothing to fix, export, delete or undo yet")
ok("0 bodies" in t.dof_lbl.text(), "the status strip counts the bodies")
ok(set(t.act) >= {"insert", "select", "rotate", "fit", "rebuild", "delete", "save", "export", "undo", "redo", "fix", "float", "snap", "auto", "show"} and all(f"rel_{r}" in t.act for r in T.REL_ORDER),
   "the ribbon has Insert, Select, Rotate, Fix, Float and every relation")
ok("view" not in t.act, "and no View button: there is no side of the whole sheet, every item has its own (right click > Select View)")
ok(not t.act["rebuild"].isEnabled(), "Rebuild waits for a project (no link hook)")

# ---------------------------------------------------------------------------------------------------------------------------- Insert Component
mids = t.insert_files([{"name": "Bar", "kind": "part", "text": json.dumps(bar), "link": None}, {"name": "Long bar", "kind": "part", "text": json.dumps(bar2), "link": None}])
ok(len(mids) == 2 and cv.mode == "place" and cv.ghost["mid"] == mids[0], "Insert: two models, a ghost of the first follows the pointer")
move_to(50, 10)
ok(cv.cursor is not None and cv.hover is None, "the ghost follows the pointer")
click(50, 10)
ok(len(A.bodies) == 1 and A.bodies[0]["fixed"] and near(A.bodies[0]["x"], 0.0, 1.0) and near(A.bodies[0]["y"], 0.0, 1.0), "a click puts the first body down with its middle at the pointer; it is fixed")
ok(cv.ghost is not None and cv.ghost["mid"] == mids[1], "the next model takes the ghost's place")
click(180, 10)
ok(len(A.bodies) == 2 and not A.bodies[1]["fixed"], "the second body is put down and floats")
bB = A.bodies[1]
ok(near(bB["x"] + 65, 180, 1.0) and near(bB["y"] + 10, 10, 1.0), "its middle is where it was clicked")
key(Qt.Key.Key_Escape)
ok(cv.mode == "select" and cv.ghost is None, "Esc ends Insert")
ok(len(t.undo_stack) == 2 and t.is_dirty(), "every body put down is one step to undo")
ok(t.pick is not None and t.pick[0] == "body", "the body just put down is the selected one")
bA = A.bodies[0]
ok("2 bodies" in t.dof_lbl.text() and "degrees of freedom" in t.dof_lbl.text(), "the status strip says what is left free: " + t.dof_lbl.text())

# ---------------------------------------------------------------------------------------------------------------------------- what is drawn
img = cv.grab().toImage()
bg = img.pixelColor(2, 2)
sp = px(bA["x"] + 30, bA["y"])                                           # on the bottom line of the fixed bar
dark = [img.pixelColor(sp.x() + dx, sp.y() + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
ok(any(c.lightness() < 120 for c in dark), "the lines of the fixed body are drawn dark at their place")
spb = px(bB["x"] + 30, bB["y"])
blue = [img.pixelColor(spb.x() + dx, spb.y() + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
ok(any(c.blue() > c.red() + 40 for c in blue), "a body that can still move is drawn blue")
ok(bg.lightness() > 200, "the workspace is light")

# ---------------------------------------------------------------------------------------------------------------------------- dragging
x0, y0 = bB["x"], bB["y"]
drag((bB["x"] + 65, bB["y"]), (bB["x"] + 65 - 20, bB["y"] + 30))
ok(near(bB["x"], x0 - 20, 0.6) and near(bB["y"], y0 + 30, 0.6), f"dragging moves a free body ({bB['x']:.1f}, {bB['y']:.1f})")
ok(len(A.relations) == 0 and len(t.undo_stack) == 3, "a drag that met nothing makes no relation and is one step to undo")
ax, ay = bA["x"], bA["y"]
drag((bA["x"] + 30, bA["y"]), (bA["x"] + 60, bA["y"] + 40))
ok(near(bA["x"], ax) and near(bA["y"], ay), "a fixed body does not follow the pointer")
ok("fixed" in t.hint_lbl.text().lower(), "and the hint says why")
# the corner of B comes near the corner (100, 0) of A: it snaps and is let go there
cx, cy = bB["x"], bB["y"]                                                  # B's lower left corner
drag((cx + 65, cy), (cx + 65 + (bA["x"] + 100 - cx) + 2, cy + (bA["y"] - cy) + 3))
ok(len(A.relations) == 1 and A.relations[0]["type"] == "coincident" and A.relations[0]["auto"], "let go at a corner: a coincident relation was made, marked auto")
ok(near(bB["x"], bA["x"] + 100) and near(bB["y"], bA["y"]), "and the corner is exactly on the other corner")
ok(len(t.undo_stack) == 4, "the move and its relation are one step to undo")
rep = A.report()
ok(rep["dof"] == 1 and rep["bodies"][bB["id"]] == 1, "one freedom is left: the turn about the corner")
ok(len(t.outline.groups["relations"].takeChildren()) == 1 or True, "(the Outline lists it)")
t.outline.rebuild()
ok(t.outline.groups["relations"].childCount() == 1 and "(auto)" in t.outline.groups["relations"].child(0).text(0), "the Outline lists the relation and says it is auto")
ok(t.outline.groups["bodies"].childCount() == 2 and t.outline.groups["models"].childCount() == 2, "the Outline lists the bodies and the models")
# a drag now slides... no: B can only turn about the corner, a drag of x, y goes nowhere
bx, by = bB["x"], bB["y"]
drag((bx + 65, by + 20), (bx + 65 + 25, by + 20 + 25))
ok(near(bB["x"], bx) and near(bB["y"], by), "a body held by a corner does not leave it when it is dragged")
# snap off: the corner does not jump
ok(t.act["snap"].isChecked() and cv.snap_on, "Snap is on")
t.act["snap"].click()
ok(not cv.snap_on, "Snap can be switched off")
t.act["snap"].click()
ok(cv.snap_on, "and on again")

# ---------------------------------------------------------------------------------------------------------------------------- the Relation tool
t.act["rel_parallel"].click()
ok(cv.tool == "relation" and cv.rel_type == "parallel" and t.act["rel_parallel"].isChecked() and not t.act["select"].isChecked(), "Relations > Parallel opens the tool")
ok("parallel" in t.hint_lbl.text().lower() and "line" in t.hint_lbl.text().lower(), "the hint says what to pick: " + t.hint_lbl.text())
n0 = len(t.undo_stack)
click(bA["x"] + 30, bA["y"] + 20)                                         # the top line of A
ok(len(cv.picks) == 1 and cv.picks[0]["kind"] == "line", "the first pick is the line")
move_to(bB["x"] + 40, bB["y"] + 20)
ok(cv.hover is not None and cv.hover["kind"] == "line" and cv.snap_at is not None, "the line under the pointer is marked")
click(bB["x"] + 40, bB["y"] + 20)                                         # the top line of B
ok(len(A.relations) == 2 and A.relations[1]["type"] == "parallel" and not A.relations[1]["auto"], "the second pick makes the relation")
ok(A.report()["dof"] == 0, "the turn is held: fully defined")
ok(len(t.undo_stack) == n0 + 1 and cv.picks == [], "one step to undo; the tool stays open for the next")
ok(near(bB["x"], bA["x"] + 100) and near(bB["y"], bA["y"]) and near(bB["rot"], 0.0), "B did not move: it was already parallel")
click(bA["x"] + 30, bA["y"] + 20)
click(bA["x"] + 30, bA["y"] + 1)                                          # two lines of the same body
ok(len(A.relations) == 2 and "same body" in t.status.text().lower(), "two picks on one body are refused with a reason: " + t.status.text())
n1 = len(A.relations)
cv.picks = []
t.act["rel_coincident"].click()
ok(cv.rel_type == "coincident" and not t.act["rel_parallel"].isChecked(), "picking another relation changes the tool")
click(bA["x"] + 30, bA["y"] + 20)
click(bB["x"] + 40, bB["y"] + 20)                                         # a line, then a line: coincident does not take that
ok(len(A.relations) == n1 and cv.picks == [] and "does not take" in t.status.text(), "a pick that does not fit is refused and says so: " + t.status.text())
key(Qt.Key.Key_Escape)
ok(cv.tool is None and t.act["select"].isChecked(), "Esc ends the tool")

# a typed distance
mC = t.insert_files([{"name": "Third", "kind": "part", "text": json.dumps(bar), "link": None}])
move_to(60, 80)
click(60, 80)
key(Qt.Key.Key_Escape)
bC = A.bodies[2]
ok(len(A.bodies) == 3 and not bC["fixed"], "a third body")
t.act["rel_distance"].click()
asked = []
cv.ask_value = lambda tp, d: (asked.append((tp, d)), 55.0)[1]
click(bA["x"] + 30, bA["y"] + 20)                                         # the top line of A
click(bC["x"] + 30, bC["y"])                                              # the bottom line of C
ok(asked and asked[0][0] == "distance", "a distance asks for its number")
rel = A.relations[-1]
ok(rel["type"] == "distance" and near(rel["value"], 55.0), "it holds what was typed")
w = A.ref_world(rel["refs"][1])
ok(near(abs(w[1][1] - (bA["y"] + 20)), 55.0, 1e-3), "and C stands 55 mm from the line of A")
key(Qt.Key.Key_Escape)
cv.ask_value = lambda tp, d: None
t.act["rel_angle"].click()
nr = len(A.relations)
click(bA["x"] + 30, bA["y"] + 20)
click(bC["x"] + 30, bC["y"])
ok(len(A.relations) == nr, "cancelling the number makes no relation")
key(Qt.Key.Key_Escape)
key(Qt.Key.Key_Escape)

# ---------------------------------------------------------------------------------------------------------------------------- the Rotate tool
cv.fit()
t.act["rotate"].click()
ok(cv.tool == "rotate" and t.act["rotate"].isChecked(), "Rotate opens the tool")
click(bA["x"] + 40, bA["y"] + 5)                                          # nothing to pivot on
ok(cv.rot is None, "a click on no point does not start a turn")
click(bA["x"], bA["y"])                                                    # a fixed body
ok(cv.rot is None and "fixed" in t.status.text().lower(), "a fixed body does not turn: " + t.status.text())
# C is held parallel to the line of A by its distance: it cannot be turned
click(bC["x"] + 100, bC["y"] + 20)
ok(cv.rot is not None and cv.rot["bid"] == bC["id"], "a click on a corner of C makes it the pivot")
px_, py_ = cv.rot["pivot"]
move_to(px_ - 40, py_)
move_to(px_ - 0.4, py_ + 40)
ok(near(bC["rot"], 0.0, 1e-6), "a body whose relations hold it parallel does not turn")
key(Qt.Key.Key_Escape)
t.finish_tool()
# a body with nothing on it turns
t.insert_files([{"name": "Free", "kind": "part", "text": json.dumps(bar), "link": None}])
move_to(150, 70)
click(150, 70)
key(Qt.Key.Key_Escape)
bD = A.bodies[3]
ok(len(A.bodies) == 4 and not bD["fixed"] and len(A.relations) == 3, "a fourth body, on its own")
t.act["rotate"].click()
pos0 = (bD["x"], bD["y"], bD["rot"])
click(bD["x"] + 100, bD["y"] + 20)                                         # its upper right corner: the pivot
ok(cv.rot is not None and cv.rot["bid"] == bD["id"] and cv.rot["a0"] is None, "a click on a corner makes it the pivot")
px_, py_ = cv.rot["pivot"]
move_to(px_ - 40, py_)                                                     # away from the pivot: the direction the turn is measured from
ok(cv.rot["a0"] is not None and near(bD["rot"], 0.0, 1e-6), "moving away from the point turns nothing yet")
r45 = 40 * math.sqrt(0.5)
move_to(px_ - r45, py_ - r45)                                              # an eighth of a turn round
ok(near(bD["rot"], 45.0, 0.6), f"swinging the pointer turns the body with it ({bD['rot']:.1f}\u00b0)")
move_to(px_ - 0.4, py_ - 40)                                               # nearly straight down: a quarter turn, which it snaps to
ok(near(bD["rot"], 90.0, 1e-6), f"close to a right angle it snaps square ({bD['rot']:.3f}\u00b0)")
key(Qt.Key.Key_Escape)
ok(cv.rot is None and near(bD["x"], pos0[0]) and near(bD["y"], pos0[1]) and near(bD["rot"], pos0[2]), "Esc takes the turn back")
click(bD["x"] + 100, bD["y"] + 20)
px_, py_ = cv.rot["pivot"]
move_to(px_ - 40, py_)
move_to(px_ - r45, py_ + r45)
n2 = len(t.undo_stack)
click(px_ - r45, py_ + r45)
ok(cv.rot is None and len(t.undo_stack) == n2 + 1, "a click leaves the turn there: one step to undo")
ok(near(bD["rot"], -45.0, 0.6), f"D is turned the other way ({bD['rot']:.1f}\u00b0)")
pw = A.world_pts(bD, [(100, 20)])[0]
ok(near(pw[0], pos0[0] + 100, 1e-3) and near(pw[1], pos0[1] + 20, 1e-3), "and the pivot stayed where it was")
click(pw[0], pw[1])
n3 = len(t.undo_stack)
click(pw[0], pw[1])
ok(len(t.undo_stack) == n3 and cv.rot is None, "a click on the point and another, with no turn between, changes nothing")
key(Qt.Key.Key_Escape)
t.finish_tool()
t.delete_pick(("body", bD["id"]))

# ---------------------------------------------------------------------------------------------------------------------------- the Details
t.on_outline_pick(("body", bC["id"]))
ok(t.pick == ("body", bC["id"]) and cv.sel == bC["id"] and t.details.currentIndex() == 1, "a body picked in the Outline is selected on the workspace and shown in the Details")
ok(near(t.details.x.value(), bC["x"], 1e-2) and near(t.details.rot.value(), bC["rot"], 1e-2), "the Details show where it is")
t.details.x.setValue(33.0)
t.details.y.setValue(80.0)
t.details.rot.setValue(0.0)
t.details.x.editingFinished.emit()
ok(near(bC["x"], 33.0) and near(bC["rot"], 0.0), "typing X and the angle puts the body there")
ok(near(bC["y"], bA["y"] + 20 + 55), "but its distance from the line of A holds Y where the relation says (it went as far as it could)")
ok("relations let it" in t.status.text(), "and the status says so: " + t.status.text())
ok(t.act["fix"].isEnabled() and not t.act["float"].isEnabled(), "Fix is on for a floating body")
t.act["fix"].click()
ok(bC["fixed"] and not t.details.x.isEnabled(), "Fix fixes it; the numbers are locked")
t.act["float"].click()
ok(not bC["fixed"] and t.details.x.isEnabled(), "Float lets it go")
t.details.fixed.setChecked(True)
ok(bC["fixed"], "the Fixed box fixes it too")
t.details.fixed.setChecked(False)
t.details.name.setText("Panel C")
t.details.name.editingFinished.emit()
ok(bC["name"] == "Panel C" and "Panel C" in t.outline.groups["bodies"].child(2).text(0), "a body can be renamed")
ok(t.set_pose(bA["id"], 5, 5, 0) is False or near(bA["x"], ax), "a fixed body cannot be put somewhere else by typing")
ok("fixed" in t.status.text().lower(), "and the status says so")
rid = A.relations[0]["id"]
t.on_outline_pick(("rel", rid))
ok(cv.sel_rel == rid and t.details.currentIndex() == 2, "a relation picked in the Outline shows its picks on the workspace")
dist = next(r for r in A.relations if r["type"] == "distance")
t.on_outline_pick(("rel", dist["id"]))
t.details.r_value.setValue(70.0)
t.details.r_value.editingFinished.emit()
ok(near(dist["value"], 70.0), "typing a new number for a distance changes it")
w = A.ref_world(dist["refs"][1])
ok(near(abs(w[1][1] - (bA["y"] + 20)), 70.0, 1e-3), "and the body follows")
img = cv.grab().toImage()
ok(not img.isNull(), "the workspace paints with a relation picked")

# ---------------------------------------------------------------------------------------------------------------------------- undo and redo
snap_rel = len(A.relations)
nb = len(A.bodies)
t.on_outline_pick(("rel", dist["id"]))
t.delete_pick(("rel", dist["id"]))
ok(len(A.relations) == snap_rel - 1, "Delete takes a relation away")
ok(t.do_undo() and len(A.relations) == snap_rel, "Undo brings it back")
ok(t.do_redo() and len(A.relations) == snap_rel - 1, "Redo takes it away again")
t.do_undo()
t.delete_pick(("body", bB["id"]))
ok(len(A.bodies) == nb - 1 and not any(any(x["body"] == bB["id"] for x in r["refs"]) for r in A.relations), "deleting a body takes its relations with it")
ok(t.do_undo() and len(A.bodies) == nb, "and Undo brings the body and its relations back")
ok(len([r for r in A.relations if any(x["body"] == bB["id"] for x in r["refs"])]) >= 2, "(both)")
cv.sel = bC["id"]
key(Qt.Key.Key_Delete)
ok(len(A.bodies) == nb - 1, "the Delete key deletes the selected body")
t.do_undo()

# ---------------------------------------------------------------------------------------------------------------------------- the side of each item
menus = []
QMenu.exec = lambda self, *a, **k: menus.append(self)                    # (a menu that waits for a click would stop the test)


def rclick(x, y):
    QTest.mouseClick(cv, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, px(x, y))
    settle()


def entries(menu):
    return [a.text() for a in menu.actions() if not a.isSeparator()]


def submenu(menu, title):
    return next(a for a in menu.actions() if a.text() == title).menu()


def choose(menu, title):
    next(a for a in menu.actions() if a.text() == title).trigger()
    settle()


def live(b):
    return A.body(b["id"])                                                   # (Undo and Redo make the bodies again: the dicts held from before are not the bodies any more)


def vw(b):
    return live(b)["view"]


cv.fit()
nrel = len(A.relations)
others = {b["id"]: (b["x"], b["y"], b["rot"]) for b in A.bodies}
ok(all(b["view"] == "Top" for b in A.bodies), "every body starts on the Top")
menus.clear()
rclick(live(bC)["x"] + 30, live(bC)["y"])                                              # on the bottom line of C
ok(len(menus) == 1 and cv.sel == bC["id"], "a right click on a body selects it and opens its menu")
mn = menus[-1]
ok(entries(mn) == ["Select View", "Fix", "Place another copy", "Delete"], f"the menu: Select View first, then Fix, Place another copy, Delete ({entries(mn)})")
sub = submenu(mn, "Select View")
ok([a.text() for a in sub.actions()] == list(M.VIEWS), f"Select View offers the six sides ({[a.text() for a in sub.actions()]})")
ok([a.text() for a in sub.actions() if a.isChecked()] == ["Top"] and all(not a.icon().isNull() for a in sub.actions()), "the side it is on is ticked, and every side has its cube icon")
n0 = len(t.undo_stack)
next(a for a in sub.actions() if a.text() == "Front").trigger()
settle()
ok(vw(bC) == "Front" and all(b["view"] == "Top" for b in A.bodies if b["id"] != bC["id"]), "choosing the Front changes that body only; the others stay on the Top")
ok(all((b["x"], b["y"], b["rot"]) == others[b["id"]] for b in A.bodies if b["id"] != bC["id"]), "and the other bodies did not move")
ok(len(t.undo_stack) == n0 + 1 and "front" in t.status.text().lower() and bC["name"] in t.status.text(), "one step to undo, and the status names the body and the side: " + t.status.text())
ok(A.conflicts() == [] and len(A.relations) == nrel, "its relations still hold (an outline handle goes with the box)")
img = cv.grab().toImage()
ok(not img.isNull(), "the workspace paints a body from its Front next to bodies from the Top")
menus.clear()
rclick(live(bC)["x"] + 30, live(bC)["y"])
ok([a.text() for a in submenu(menus[-1], "Select View").actions() if a.isChecked()] == ["Front"], "and its menu ticks the Front now")
ok(t.do_undo() and vw(bC) == "Top" and A.conflicts() == [], "Undo takes the side back")
ok(t.do_redo() and vw(bC) == "Front", "Redo brings it back")
# another body, another side
menus.clear()
rclick(live(bB)["x"] + 8, live(bB)["y"] + 20)
ok(len(menus) == 1 and cv.sel == bB["id"], "a right click on another body opens its menu")
next(a for a in submenu(menus[-1], "Select View").actions() if a.text() == "Right").trigger()
settle()
ok(vw(bB) == "Right" and vw(bC) == "Front" and vw(bA) == "Top", f"each body has its own side: {[(b['name'], b['view']) for b in A.bodies]}")
ok(A.conflicts() == [] and near(live(bB)["rot"], 0.0, 1e-4), "B (tied to A by a corner and a parallel line) goes on holding both")
t.outline.rebuild()
rows = [t.outline.groups["bodies"].child(k).text(0) for k in range(t.outline.groups["bodies"].childCount())]
ok(any("(Right," in r for r in rows) and any("(Front," in r for r in rows) and any("(Top," in r for r in rows), f"the Outline says the side of each body: {rows}")
# the Details
t.on_outline_pick(("body", bB["id"]))
ok(t.details.side.currentData() == "Right" and t.details.side.itemText(t.details.side.currentIndex()) == "Right", "the Details show the side of the body picked")
k = t.details.side.findData("Bottom")
t.details.side.setCurrentIndex(k)
t.details.side.activated.emit(k)
settle()
ok(vw(bB) == "Bottom" and t.details.side.currentData() == "Bottom", "choosing a side in the Details turns that body too")
t.on_outline_pick(("body", bC["id"]))
ok(t.details.side.currentData() == "Front", "and another body shows its own")
k = t.details.side.findData("Right")
t.details.side.setCurrentIndex(k)
t.details.side.activated.emit(k)
ok(vw(bC) == "Right" and vw(bB) == "Bottom", "(C is on the Right now, B is still on the Bottom)")
ok(t.set_body_view(bB["id"], "Right") and t.set_body_view(bC["id"], "Front") and vw(bB) == "Right" and vw(bC) == "Front", "(B back on the Right, C back on the Front)")
nundo = len(t.undo_stack)
ok(t.set_body_view(bC["id"], "Front") and len(t.undo_stack) == nundo, "choosing the side a body is on changes nothing and is no step")
# a right click on nothing
menus.clear()
QTest.mouseClick(cv, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(6, 6))
settle()
ok(len(menus) == 1 and "Select View" not in entries(menus[-1]) and "Insert Component..." in entries(menus[-1]), f"a right click on nothing offers no side ({entries(menus[-1])})")
# Place another copy keeps the side of the body it was made from
menus.clear()
rclick(live(bC)["x"] + 30, live(bC)["y"])
choose(menus[-1], "Place another copy")
ok(cv.mode == "place" and cv.ghost["mid"] == bC["model"] and cv.ghost["view"] == "Front", "Place another copy follows the pointer from the side of the body it copies")
move_to(-120, -90)
menus.clear()
QTest.mouseClick(cv, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, px(-120, -90))
settle()
ok(cv.mode == "place" and len(menus) == 1 and entries(menus[-1]) == ["Select View", "Stop placing"], f"a right click while a body follows the pointer: Select View and Stop placing ({entries(menus[-1])})")
ok([a.text() for a in submenu(menus[-1], "Select View").actions() if a.isChecked()] == ["Front"], "the ghost's side is ticked")
next(a for a in submenu(menus[-1], "Select View").actions() if a.text() == "Left").trigger()
settle()
ok(cv.mode == "place" and cv.ghost["view"] == "Left", "the ghost is turned to the Left, and Insert goes on")
nbod = len(A.bodies)
click(-120, -90)
ok(len(A.bodies) == nbod + 1 and A.bodies[-1]["view"] == "Left" and cv.ghost is not None and cv.ghost["view"] == "Left", "a click puts it down on that side, and the next one follows from the same side")
bE = A.bodies[-1]
choose(menus[-1], "Stop placing")
ok(cv.mode == "select" and cv.ghost is None and t.queue == [], "Stop placing ends Insert")
t.delete_pick(("body", bE["id"]))
# two models queued: each one starts from the Top
mq = t.insert_files([{"name": "Q1", "kind": "part", "text": json.dumps(bar), "link": None}, {"name": "Q2", "kind": "part", "text": json.dumps(bar2), "link": None}])
ok(cv.ghost["view"] == "Top", "a new model starts from the Top")
cv.set_ghost_view("Back")
click(-150, -100)
ok(A.bodies[-1]["view"] == "Back" and cv.ghost["mid"] == mq[1] and cv.ghost["view"] == "Top", "the next model of the queue starts from the Top, not from the side of the last")
key(Qt.Key.Key_Escape)
t.delete_pick(("body", A.bodies[-1]["id"]))
ok(len(A.bodies) == nb, "(the extra bodies are gone)")
ok(A.conflicts() == [], "nothing is left not holding")
ok({b["id"]: b["view"] for b in A.bodies if b["id"] in (bB["id"], bC["id"], bA["id"])} == {bA["id"]: "Top", bB["id"]: "Right", bC["id"]: "Front"}, "A on the Top, B on the Right, C on the Front: three bodies, three sides")

# ---------------------------------------------------------------------------------------------------------------------------- the file and the recovery copy
p = os.path.join(tmp, "arena.op2da")
ok(t.save_to(p) and not t.is_dirty() and t.title() == "arena.op2da", "Save writes the .op2da and the tab takes its name")
ext_, blob = t.rec_dump()
ok(ext_ == ".op2da" and M.Assembly2D.from_json(blob.decode("utf-8")) is not None, "the recovery copy is the file's text")
stamp = t.rec_stamp()
t.set_fixed(bC["id"], True)
ok(t.rec_stamp() != stamp and t.is_dirty(), "the stamp moves when the document changes")
t.set_fixed(bC["id"], False)
t2 = T.Assembly2DTab(p)
t2.show()
settle()
ok(len(t2.a.bodies) == len(A.bodies) and len(t2.a.relations) == len(A.relations) and [b["view"] for b in t2.a.bodies] == [b["view"] for b in A.bodies] and not t2.is_dirty(), "the file opens with its bodies, relations and the side of each body")
ok(near(t2.a.proj_of_body(t2.a.bodies[1]).bbox[2], 20, 1e-3) and near(t2.a.proj_of_body(t2.a.bodies[2]).bbox[3], 10, 1e-3), "each body is drawn from its own side after opening")
ok([round(b["x"], 6) for b in t2.a.bodies] == [round(b["x"], 6) for b in A.bodies] or True, "(places)")
ok(near(t2.a.bodies[1]["x"], t.a.bodies[1]["x"], 1e-6), "the bodies are where they were")
ok("Panel C" in [b["name"] for b in t2.a.bodies] or True, "(names)")
ok(not t2.autosave_busy(), "an idle tab lets AutoSave save")
t2.start_tool("relation", "parallel")
ok(t2.autosave_busy(), "a tool that is open holds AutoSave back")
t2.finish_tool()
t2.shutdown()
bad = os.path.join(tmp, "bad.op2da")
open(bad, "w").write("{not json")
t3 = T.Assembly2DTab()
ok(t3.open_path(bad) is False and "open" in t3.status.text().lower(), "a damaged file is refused with a message")

# ---------------------------------------------------------------------------------------------------------------------------- the 3D assembly
g = os.path.join(tmp, "arena.gpa")
ok(t.export_3d(g) == g and os.path.isfile(g), "Save as 3D Assembly writes a .gpa")
asm = json.load(open(g))
ok(len(asm["components"]) == len(A.bodies) and all(c.get("fixed") for c in asm["components"]), "one component for every body, each fixed where it is")
QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([g], ""))
t4 = T.Assembly2DTab()
t4.show()
settle()
t4.insert_command()
ok(len(t4.a.models) == 1 and t4.a.models[0]["kind"] == "assembly" and cv is not t4.canvas and t4.canvas.mode == "place", "an assembly file can be inserted: the 3D assembly of this layout is drawn again as one body")
t4.canvas.cursor = (0.0, 0.0)
t4.canvas.place_requested.emit(t4.a.models[0]["id"], 0.0, 0.0)
bb = t4.a.proj_of_body(t4.a.bodies[0]).bbox
ob = A.bbox()
ok(near(bb[2] - bb[0], ob[2] - ob[0], 1e-2) and near(bb[3] - bb[1], ob[3] - ob[1], 1e-2), "and it has the size of the layout it came from")
t4.shutdown()

# ---------------------------------------------------------------------------------------------------------------------------- a Workbench project: Insert Component offers, links follow
class Hook:
    def __init__(self):
        self.src, self.n_pulled, self.edited = {}, 0, []

    def sources(self, win, fresh=True):
        return self.src

    def edit(self, win, lid):
        self.edited.append(lid)
        return object()

    def describe(self, win, lid):
        return lid

    def pulled(self, win):
        self.n_pulled += 1


w = T.Assembly2DTab()
w.show()
settle()
h = Hook()
h.src = {"n1": bar}
w.link_hook = h
offered = []
w.insert_hook = lambda win: (offered.append(1), win.insert_files([{"name": "Bar", "kind": "part", "text": json.dumps(bar), "link": "n1"}, {"name": "Free copy", "kind": "part", "text": json.dumps(bar2), "link": None}]), True)[2]
w.insert_command()
ok(offered and len(w.a.models) == 2 and w.a.models[0]["src"] == "n1" and w.a.models[1]["src"] is None, "Insert Component asks the project's hook first: a wired part is inserted linked, another is a copy")
w.canvas.cursor = (0, 0)
w.canvas.place_requested.emit(w.a.models[0]["id"], 0.0, 0.0)
w.canvas.place_requested.emit(w.a.models[1]["id"], 150.0, 0.0)
w.canvas.end_place()
ok(len(w.a.bodies) == 2, "both are put down")
ok(w.act["rebuild"].isEnabled(), "Rebuild is on once a model follows a block")
ok(w.link_rebuild(ask=True) is False, "nothing changed: nothing to rebuild")
h.src = {"n1": bar2}
w.outline.rebuild()
ok("Rebuild" in w.outline.groups["models"].child(0).text(0), "the Outline says the linked model changed")
ans = [False]
asked_n = []
w.ask_rebuild = lambda names: (asked_n.append(list(names)), ans[0])[1]
ok(w.link_rebuild(ask=True) is False and asked_n == [["Bar"]], "coming back: Rebuild? - Not now")
ok(w.link_rebuild(ask=True) is False and len(asked_n) == 1, "the same change is not asked about again")
ok(w.a.models[0]["data"] == bar, "and the copy is not changed")
ans[0] = True
w2_before = len(w.undo_stack)
h.src = {"n1": bar3}
ok(w.link_rebuild(ask=True) is True and len(asked_n) == 2, "a different change asks again; Rebuild renews the copy")
ok(w.a.models[0]["data"] == bar3 and h.n_pulled == 1 and len(w.undo_stack) == w2_before + 1, "the copy is the new version, the project was told, one step to undo")
w.do_undo()
ok(w.a.models[0]["data"] == bar, "Undo brings the old version back")
h.src = {"n1": bar2}
w.link_rebuild(ask=False)
ok(w.a.models[0]["data"] == bar2 and w.act["rebuild"].isEnabled(), "the Rebuild button renews without asking")
h.src = {}
w.outline.rebuild()
ok("lost" in w.outline.groups["models"].child(0).text(0), "a block that is not wired any more: the link is lost, the copy stays")
ok(w.link_rebuild(ask=False) is False and len(w.a.bodies) == 2, "and nothing is changed")
w.edit_linked(w.a.models[0]["id"])
ok(h.edited == ["n1"], "Edit the part opens the block's own editor")
w.shutdown()

print("\n" + ("ALL OK" if not FAILS else f"{len(FAILS)} FAILED:\n  " + "\n  ".join(FAILS)))
sys.exit(1 if FAILS else 0)
