"""Truss Generator window layout (new with the rebuilt Truss Generator, ICN-5): the steps on top, the page of the step on the left in a scroll area, the sketch over the 3D view on the
right with a divider that moves and keeps its place, the view cube and axes in the 3D view, Zoom to Fit on F for the sketch or the 3D view by where the mouse is, a double click on empty
space fits the sketch, no view buttons and no display checkboxes, a joint that waits stops waiting when the steps change, and the ribbon marks follow the truss.

Offscreen: the 3D view cannot draw here, so the look of the cube is checked on the real window by a screenshot (see the record); this test checks that it is attached and what the code does.
python test_truss_layout.py"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "truss"))
import faulthandler
faulthandler.dump_traceback_later(200, exit=True)
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QCheckBox, QPushButton, QScrollArea, QSplitter

app = QApplication([])
import pm_model as pm
import sk_tools as sk
import truss_core as tc
import truss_tab as tt
import ui_kit


def ok(cond, what):
    assert cond, what
    print("ok  ", what)


def settle():
    for _ in range(3):
        app.processEvents()


def doc():
    d = pm.Document(); d.params = {"Span": "3000"}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    l1 = sk.add_line(m, (0, 0), (3000, 0)); l2 = sk.add_line(m, (3000, 0), (1500, 800)); l3 = sk.add_line(m, (1500, 800), (0, 0)); l4 = sk.add_line(m, (1500, 0), (1500, 800))
    a0, a1 = m.lns[l1]; b0, b1 = m.lns[l2]; c0, c1 = m.lns[l3]
    sk.con(m, "coincident", [("pt", a1), ("pt", b0)]); sk.con(m, "coincident", [("pt", b1), ("pt", c0)]); sk.con(m, "coincident", [("pt", c1), ("pt", a0)])
    sk.con(m, "coincident", [("pt", a0), ("pt", 0)]); sk.con(m, "horizontal", [("ln", l1)]); sk.con(m, "dim_len", [("ln", l1)], value=3000.0, expr="Span", name="SpanDim")
    sk.solve_model(m); d.store_sketch(s["id"])
    return d.to_json()


t = tt.TrussTab()
t.resize(1300, 780)
t.show()
settle()
ok(t.stack.currentWidget() is t.empty and not t.ribbon.isVisibleTo(t), "with no sketch: the guidance, no steps")
t.refresh_from_wired(doc())
settle()
ok(t.stack.currentWidget() is t.body and t.ribbon.isVisibleTo(t), "with a sketch: the steps and the working view")

# ------------------------------------------------------------------------------------------------------------------------------------ the layout
bar = t.layout().itemAt(0).layout()
chip = bar.itemAt(0).widget()
ok(chip.text() == "Truss", "the top bar starts with the blue Truss chip")
ok(t.layout().itemAt(1).widget() is t.ribbon, "the steps are under it")
ok([k for k, _n, _t in tt.STEPS] == ["profiles", "members", "joints"] and [t.ribbon.button(k).text() for k in ("profiles", "members", "joints")] == ["Profiles", "Members", "Joints"], "Profiles, Members, Joints")
ok(all(not t.ribbon.button(k).icon().isNull() for k in ("profiles", "members", "joints")), "each with its own icon")
left = t.body.widget(0)
ok(isinstance(left, QScrollArea) and left.widget() is t.pages, "the page of the step is on the left, in a scroll area")
ok(left.minimumWidth() >= 340 and t.body.sizes()[0] >= 340, f"about 410 px wide at the start ({t.body.sizes()[0]})")
ok(t.body.orientation() == Qt.Orientation.Horizontal and t.view_split.orientation() == Qt.Orientation.Vertical, "beside it: the sketch over the 3D view")
ok(t.view_split.indexOf(t.canvas) == 0 and t.view_split.indexOf(t.view_m) == 1, "the sketch above, the 3D view below")
ok(not t.view_split.childrenCollapsible() and t.canvas.minimumHeight() >= 80 and t.view_m.minimumHeight() >= 80, "neither can be dragged away (80 px at least)")
ok(not any(b.text() in ("Front", "Back", "Left", "Right", "Top", "Bottom", "Iso", "Isometric", "Fit") for b in t.findChildren(QPushButton)), "there are no view buttons and no Fit button")
boxes = [c.text() for c in t.findChildren(QCheckBox)]
ok(not any("only the selected" in b.lower() or "sketch lines" in b.lower() for b in boxes), f"and no display checkboxes ({boxes})")

# the divider moves and keeps its place (sizes are given to fill what the splitter has)
TOT = sum(t.view_split.sizes())
t.view_split.setSizes([150, TOT - 150])
settle()
s0 = t.view_split.sizes()
ok(abs(s0[0] - 150) <= 2, f"the divider moves ({s0})")
t.view_split.setSizes([5, TOT - 5])
settle()
ok(t.view_split.sizes()[0] >= 80, f"and stops at 80 px ({t.view_split.sizes()[0]})")
t.view_split.setSizes([150, TOT - 150])
settle()
for key in ("members", "joints", "profiles"):
    t.ribbon.select(key)
    settle()
t.select_member(t.p["members"][1]["id"])
t.new_profile()
t.line_picked(t.p["members"][0]["line"])
t.refresh_all()
settle()
ok(abs(t.view_split.sizes()[0] - 150) <= 2, f"it keeps its place through steps, selections and changes ({t.view_split.sizes()})")
ok(t.pages.current_key() == "profiles", "(and the page of the last step chosen is the one shown)")

# ------------------------------------------------------------------------------------------------------------------------------------ the 3D view and Zoom to Fit
v = t.view_m
ok(t.plotter is v.plotter and t.nav is v.nav, "the window hands its 3D view to the program's Zoom to Fit and to Flip zoom")
if v.plotter is not None:
    ok(v.navview is not None and v.nav is not None, "the view cube and the mouse hook are attached to the 3D view")
CALLS = []
t.canvas.fit = lambda: CALLS.append("sketch")
v.zoom_fit = lambda: CALLS.append("3d")
t.zoom_fit(t.canvas.mapToGlobal(QPoint(t.canvas.width() // 2, t.canvas.height() // 2)))
t.zoom_fit(v.mapToGlobal(QPoint(v.width() // 2, v.height() // 2)))
t.zoom_fit(t.pages.mapToGlobal(QPoint(20, 20)))
ok(CALLS == ["sketch", "3d", "3d"], f"F fits the sketch when the mouse is over it and the 3D view anywhere else ({CALLS})")
del t.canvas.fit
del v.zoom_fit
t.canvas.zoom, t.canvas.pan = 3.0, QPointF(40, 40)
pt = QPoint(3, 3)                                                  # the corner of the picture: no line there
QTest.mouseDClick(t.canvas, Qt.MouseButton.LeftButton, pos=pt)
ok(t.canvas.zoom == 1.0 and t.canvas.pan == QPointF(0, 0), "a double click on empty space fits the sketch")

# ------------------------------------------------------------------------------------------------------------------------------------ a joint that waits stops waiting when the step changes
t.ribbon.select("joints")
settle()
t.select_member(t.p["members"][0]["id"])
se = t.end_ed["start"]
se.kind.setCurrentIndex(se.kind.findData("butt"))
settle()
ok(t.armed == "start" and not t.banner.isHidden(), "Butt Connect waits for a click on a member (the banner shows)")
t.ribbon.select("members")
settle()
ok(t.armed is None and t.banner.isHidden() and t.p["members"][0]["ends"]["start"] == {"kind": "auto"}, "choosing another step stops waiting and leaves the joint as it was")

# ------------------------------------------------------------------------------------------------------------------------------------ the marks follow the truss
ok(t.step_marks()["members"] == "warn", "(the Members step is yellow: it is waiting for profiles)")
for m in t.p["members"]:
    t.line_picked(m["line"])
settle()
ok(t.step_marks() == {"profiles": "check", "members": "check", "joints": "check"}, f"with a profile on every member every step is done ({t.step_marks()})")
ok(ui_kit.SHOW_BOLT is False, "the lightning bolt is computed but not drawn (SHOW_BOLT is off)")
t.p["members"][0]["profile"] = None
t.refresh_all()
ok(t.step_marks()["members"] == "warn" and "1 of 4 members have no profile" in t.ribbon.button("members").toolTip(), "a member that loses its profile puts the Members step back to yellow")

print("OK truss layout")
os._exit(0)
