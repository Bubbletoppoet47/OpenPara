"""2D Assembly follows File > Units: the X and Y of a body, the value of a distance, the relation rows, the pointer, the grid and the prompt for a distance say inches when the program
is in inches, and reading them back does not move anything (160 mm shows as 6.29921 in; that text, read back, is 159.99993 mm).   python test_a2d_units.py"""
import faulthandler
faulthandler.dump_traceback_later(250, exit=True)
import json
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UDIR = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_USER_DIR"] = UDIR
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "dev_addons", "assembly2d"), os.path.join(HERE, "dev_addons", "drawings"), os.path.join(HERE, "dev_addons", "workbench"), HERE, os.path.join(HERE, "shared")]
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QInputDialog

app = QApplication([])
import pm_app
pm_app.apply_theme(app)
import a2d_model as M
import a2d_tab as T
import unitctl
import wb_example as ex

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def settle():
    for _ in range(3):
        app.processEvents()


METRIC, US = "Metric (mm, kg, N, s, MPa)", "US (in, lbf, psi)"
unitctl.set_units(METRIC, notify=False, persist=False)
bar, _s = ex.part_doc(100, 20, 10)
t = T.Assembly2DTab()
t.resize(1100, 700)
t.show()
settle()
cv, A = t.canvas, t.a
t.insert_files([{"name": "Bar", "kind": "part", "text": json.dumps(bar), "link": None}])
mid = A.models[0]["id"]
for x, y in ((0.0, 0.0), (160.0, 80.0)):
    cv.place_requested.emit(mid, x, y)
cv.end_place()
settle()
bA, bB = A.bodies[0], A.bodies[1]
ok(len(A.bodies) == 2 and bB["x"] == 160.0 and bB["y"] == 80.0, "two bodies, the second at 160, 80 mm")


def px(x, y):
    p = cv.to_screen(x, y)
    return QPoint(round(p.x()), round(p.y()))


def click(x, y):
    QTest.mouseClick(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px(x, y))
    settle()


t.act["rel_distance"].click()
cv.ask_value = lambda tp, d: 55.0
click(bA["x"] + 30, bA["y"] + 20)
click(bB["x"] + 30, bB["y"])
rel = A.relations[-1]
ok(rel["type"] == "distance" and rel["value"] == 55.0, f"a distance of 55 mm: {rel['type']} {rel['value']}")
cv.tool = None
t.act["select"].click()
t.on_outline_pick(("body", bB["id"]))
settle()
d = t.details
X0, Y0 = bB["x"], bB["y"]                                   # (the distance of 55 mm has put the second body at its place)

# ---------------------------------------------------------------------------------------------------------------- in mm (the way it was)
ok(d.x.suffix() == " mm" and abs(d.x.value() - 160.0) < 1e-9, f"in mm the X box says {d.x.value()}{d.x.suffix()}")
ok(" mm" in A.label(rel) and "55" in A.label(rel), f"the relation row says: {A.label(rel)}")
t.show_coords(25.4, 50.8)
ok(t.coord_lbl.text() == "x 25.4   y 50.8 mm", f"the pointer: {t.coord_lbl.text()}")
st, su = cv.grid_step()
ok(st == su and st > 0, f"the grid step is in mm ({st})")

# ---------------------------------------------------------------------------------------------------------------- in inches
unitctl.set_units(US, notify=False, persist=False)
t.units_changed()
settle()
ok(d.x.suffix() == " in" and abs(d.x.value() - X0 / 25.4) < 1e-5 and abs(d.y.value() - Y0 / 25.4) < 1e-5, f"in inches X says {d.x.value()}{d.x.suffix()} and Y {d.y.value()}{d.y.suffix()}")
ok(" in" in A.label(rel) and "mm" not in A.label(rel) and "2.165" in A.label(rel), f"the relation row says: {A.label(rel)}")
rows = []
for g in t.outline.groups.values():
    rows += [g.child(i).text(0) for i in range(g.childCount())]
ok(not any("mm" in r for r in rows) and any(" in" in r for r in rows), f"the Outline says inches: {rows}")
t.show_coords(25.4, 50.8)
ok(t.coord_lbl.text() == "x 1.000   y 2.000 in", f"the pointer: {t.coord_lbl.text()}")
st, su = cv.grid_step()
ok(abs(st - su * 25.4) < 1e-9 and su in (0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0) or abs(su - round(su, 6)) < 1e-9, f"the grid step is a round number of inches: {su} in = {st} mm")
for k in (0.5, 1.0, 2.0, 5.0, 10.0):
    cv.k = k
    st, su = cv.grid_step()
    m = su / 10 ** __import__("math").floor(__import__("math").log10(su))
    ok(abs(m - round(m)) < 1e-9 and round(m) in (1, 2, 5) and st * k >= 18.0 - 1e-9, f"at {k} px/mm the grid is {su:g} in ({st * k:.1f} px)")
cv.k = 2.0

# reading the boxes back must not move the body
d.x.editingFinished.emit()
d.y.editingFinished.emit()
settle()
ok(abs(bB["x"] - X0) < 1e-7 and abs(bB["y"] - Y0) < 1e-7, f"the numbers read back leave the body where it was: {bB['x']!r}, {bB['y']!r} (was {X0!r}, {Y0!r})")
d.x.setValue(7.0)
d.x.editingFinished.emit()
settle()
ok(abs(bB["x"] - 177.8) < 1e-9 and abs(bB["y"] - Y0) < 1e-9, f"7 in typed is 177.8 mm: {bB['x']!r}")

# the relation
t.on_outline_pick(("rel", rel["id"]))
settle()
ok(d.r_value.suffix() == " in" and abs(d.r_value.value() - 55.0 / 25.4) < 1e-5, f"the distance box says {d.r_value.value()}{d.r_value.suffix()}")
d.r_value.editingFinished.emit()
settle()
ok(A.relations[-1]["value"] == 55.0, f"read back unchanged: {A.relations[-1]['value']!r}")
d.r_value.setValue(3.0)
d.r_value.editingFinished.emit()
settle()
ok(abs(A.relations[-1]["value"] - 76.2) < 1e-9, f"3 in typed is 76.2 mm: {A.relations[-1]['value']!r}")

# the prompt of the Distance tool
del cv.ask_value
GOT = {}
QInputDialog.getDouble = staticmethod(lambda parent, title, label, value, mn, mx, dec: (GOT.update(label=label, value=value), (3.0, True))[1])
v = cv.ask_value("distance", 50.8)
ok("(in)" in GOT["label"] and abs(GOT["value"] - 2.0) < 1e-9 and abs(v - 76.2) < 1e-9, f"the prompt says {GOT['label']!r}, offers {GOT['value']} and gives {v!r} mm")
v = cv.ask_value("angle", 30.0)
ok("degrees" in GOT["label"] and GOT["value"] == 30.0, "an angle is still in degrees")

# ---------------------------------------------------------------------------------------------------------------- back to mm
unitctl.set_units(METRIC, notify=False, persist=False)
t.units_changed()
settle()
t.on_outline_pick(("body", bB["id"]))
settle()
ok(d.x.suffix() == " mm" and abs(d.x.value() - 177.8) < 1e-9, f"back in mm: {d.x.value()}{d.x.suffix()}")
print(f"\n{len(FAILS)} failed")
sys.exit(1 if FAILS else 0)
