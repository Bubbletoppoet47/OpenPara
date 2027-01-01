"""The ribbon of steps and the column of the analysis windows (stage 3 of the side-panel work): every window of an analysis (1D, 2D and 3D FEA, 2D and 3D thermal, 2D and 3D CFD, the Coupled
Physics window and its Viz tab, the Study tab through test_study_soft, the Voxel FEA tab) has a ribbon of its steps left to right in the order of the work along the top of its view; a click on a
button opens that step's page in the column on the left; the rows of what the step holds (supports, loads, conditions with their lettered colour tags) are at the top of its page; the marks (a
check, a bolt, a question mark) are on the buttons; a hosted analysis takes its ribbon into the Coupled window with its panel and its view.
python test_sim_steps.py"""
import faulthandler
faulthandler.dump_traceback_later(560, exit=True)
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
HERE = os.path.dirname(os.path.abspath(__file__))
SIM = next(p for p in (os.path.join(HERE, "addons_src", "simulation"), os.path.join(HERE, "dev_addons", "simulation")) if os.path.isdir(p))
sys.path[:0] = [HERE, SIM, os.path.join(HERE, "dev_addons", "solid_fea"), os.path.join(HERE, "dev_addons", "thermal2d"), os.path.join(HERE, "dev_addons", "thermal3d"),
                os.path.join(HERE, "dev_addons", "cfd3d"), os.path.join(HERE, "dev_addons", "coupled"), os.path.join(HERE, "dev_addons", "fea3d"), os.path.join(HERE, "dev_addons", "mesh"),
                os.path.join(HERE, "addons_src", "parametric"), os.path.join(HERE, "shared")]
import numpy as np
from PyQt6.QtCore import QPoint, QSize, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox, QSplitter

app = QApplication([])
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)

import cfd3d_tab as c3
import cfd_tab
import beam_tab
import coupled_tab as ctab
import physics_tab
import sim_outline
import sim_step_icons
import sim_tab
import sim_tags
import sim_ui
import sketcher_core as sc
import solid_tab
import thermal3d_tab as t3
import thermal_tab as tt
import ui_kit

BAD = []


def ok(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        BAD.append(msg)


def host():
    h = sim_tab.SimHost.__new__(sim_tab.SimHost)
    h.doc = None
    h.m = sim_tab._HostModel()
    h._restoring = False
    h.status = lambda t: None
    h.sim = None
    h.sketch_list = lambda: []
    return h


def settle(w=None):
    for _ in range(3):
        app.processEvents()
    if w is not None and getattr(w, "outline", None) is not None:
        w.outline.sync()
        app.processEvents()


MARKS = {"ok": "check", "update": "bolt", "": None}


def ribbon_mark_of(ol, k):
    """What a step's button shows for the window's mark of it: a step that is done is green; one that has something in it but is not finished is yellow; one with nothing in it has no line (never red)."""
    m = ol.marks.get(k, "")
    if m == "incomplete":
        return "warn" if ol.items.get(k) else None
    return MARKS[m]

# =========================================================================================================== the names, the pictures
ok(sim_outline.short_name("Material and analysis") == "Material" and sim_outline.short_name("Test and diagnostics") == "Tests" and sim_outline.short_name("Something else") == "Something else",
   "the short names on the buttons: 'Material and analysis' is 'Material', a title that has none keeps its own")
ok(all(sim_step_icons.icon(k) is not None and not sim_step_icons.icon(k).isNull() for k in sim_step_icons.KEYS), f"every step the windows have a picture for has one ({len(sim_step_icons.KEYS)})")
ok(all(k in sim_step_icons.KEYS for k in sim_outline.ORDER), "and every step of the usual order of a model")
ok(sim_step_icons.icon("no such step") is None, "a step with no picture gets none (its button shows the name only)")
pm = sim_step_icons.icon("Supports").pixmap(QSize(36, 36))
ok(pm.width() >= 36 and pm.toImage().pixelColor(18, 18).alpha() > 0 or any(pm.toImage().pixelColor(x, y).alpha() > 0 for x in range(0, 36, 3) for y in range(0, 36, 3)), "a picture is drawn")

# =========================================================================================================== every window has its ribbon above its view
WINS = {"2D FEA": physics_tab.PhysicsTab(host()), "1D FEA": beam_tab.BeamTab(host()), "2D CFD": cfd_tab.CFDTab(host()), "2D Thermal": tt.ThermalTab(host()),
        "3D FEA": solid_tab.SolidWindow(threaded=False), "3D Thermal": t3.ThermalWindow(threaded=False), "3D Fluid": c3.FluidWindow(threaded=False)}
for name, w in WINS.items():
    w.resize(1300, 900)
    w.show()
    settle(w)
    ol = w.outline
    rb = ol.ribbon
    keys = ol.keys()
    ok(isinstance(rb, ui_kit.StepRibbon) and rb.keys() == keys and len(keys) >= 5, f"{name}: a ribbon with one button for each of its {len(keys)} steps ({keys})")
    ok(rb.isVisible() and rb.parentWidget() is w, f"{name}: it is in the window, shown")
    spl = [s_ for s_ in w.findChildren(QSplitter) if s_.orientation() == Qt.Orientation.Horizontal and s_.count() == 2]
    ok(bool(spl) and rb.mapTo(w, QPoint(0, 0)).y() + rb.height() <= spl[0].mapTo(w, QPoint(0, 0)).y() + 1, f"{name}: along the top, above the column and the view")
    ok(rb.width() >= w.width() - 12, f"{name}: and across the whole window ({rb.width()} of {w.width()})")
    order = [sim_outline.rank(ol.nodes[k]["section"]) for k in keys]
    ok(order == sorted(order), f"{name}: the steps are in the order of the work")
    ok(all(rb.button(k).number == i for i, k in enumerate(keys, 1)), f"{name}: numbered 1 to {len(keys)}")
    ok(all(not rb.button(k).icon().isNull() for k in keys), f"{name}: every button has its picture")
    ok(sorted(rb.button(k).text() for k in keys) == sorted(sim_outline.short_name(k) for k in keys), f"{name}: named by the short names")
    for k in keys:
        rb.button(k).click()
        settle()
        ok(ol.current == (k, None) and [x.title for x in w.sections if x.isVisibleTo(w)] == [k] and rb.current() == k, f"{name}: a click on '{k}' opens its page, and only its page")
    # the marks of the window are the marks on the buttons
    settle(w)
    ok(all(rb.button(k).mark == ribbon_mark_of(ol, k) for k in keys), f"{name}: the marks on the buttons are the marks of the window ({[(k, rb.button(k).mark) for k in keys][:3]} ...)")
    ok(all(rb.button(k).mark != "ask" for k in keys), f"{name}: and none of them is red: the steps know no error of a row, only what is missing")
    ok(all(rb.button(k).toolTip().startswith(k) for k in keys), f"{name}: the tool tip says the whole name of the step and how it stands")
    # the column holds the name of the step, the rows, the page; no tree
    from PyQt6.QtWidgets import QTreeWidget
    ok(not ol.findChildren(QTreeWidget) or all(not ol.isAncestorOf(t) for t in ol.findChildren(QTreeWidget) if t.objectName() == "simoutline"), f"{name}: no tree of the steps in the column")
    ol.select(keys[0])
    ol.select(keys[-1])
    ok(ol.head.text() == keys[-1], f"{name}: the name of the step is over its page ({ol.head.text()})")
    w.hide()

# a window with no column (a study's scratch window) has no ribbon and nothing breaks
with sim_ui.plain_panels():
    scratch = beam_tab.BeamTab(host())
ok(getattr(scratch, "outline", None) is None and scratch.findChildren(ui_kit.StepRibbon) == [], "a scratch window made for a study has no ribbon")

# =========================================================================================================== the rows at the top of the step's page
fea = WINS["2D FEA"]
fea.resize(1200, 800)
fea.show()
m = sc.Model()
p = [m.add_point(*c) for c in ((0, 0), (100, 0), (100, 20), (0, 20))]
ls = [m.add_line(p[i], p[(i + 1) % 4]) for i in range(4)]
fea.set_model(m, "bar")
fea.supports = [{"mode": "fixed", "targets": [("ln", ls[3])]}]
fea.loads = [{"kind": "force", "fx": 0.0, "fy": -500.0, "targets": [("pt", p[1])]}, {"kind": "pressure", "p": 0.5, "targets": [("ln", ls[2])]}]
fea.after_conditions()
settle(fea)
ol = fea.outline
rb = ol.ribbon
ol.select("Geometry")
settle(fea)
ok(not ol.rows.isVisibleTo(fea), "Geometry has no rows: the list is not there")
rb.button("Supports").click()
settle(fea)
ok(ol.rows.isVisibleTo(fea) and ol.rows.count() == 1 and ol.rows.item(0).text() == "Fixed 1", f"Supports: one row, 'Fixed 1' ({[ol.rows.item(i).text() for i in range(ol.rows.count())]})")
ok(ol.rows.geometry().bottom() <= ol.scroll.geometry().top() + 1 and ol.rows.geometry().top() >= ol.head.geometry().bottom() - 1, "the row is at the top of the step's page, under its name and over its fields")
ok(ol.rows.currentRow() == -1 and ol.current == ("Supports", None), "no row is chosen until one is clicked: the view shows all the supports")
ico = ol.rows.item(0).icon().pixmap(14, 14).toImage()
want = sim_tags.colour_of("support")
c = ico.pixelColor(2, 2)
ok(abs(c.red() - int(want[1:3], 16)) < 8 and abs(c.green() - int(want[3:5], 16)) < 8 and abs(c.blue() - int(want[5:7], 16)) < 8, f"its icon is the colour of its tag on the model ({want})")
rb.button("Loads").click()
settle(fea)
ok(ol.rows.count() == 2 and [ol.rows.item(i).text() for i in range(2)] == ["Force 1", "Pressure 1"], "Loads: the two loads, in the order of the table")
r1 = ol.rows.visualItemRect(ol.rows.item(1)).center()
QTest.mouseClick(ol.rows.viewport(), Qt.MouseButton.LeftButton, pos=r1)
settle(fea)
cur = ol.current
ok(cur[0] == "Loads" and cur[1] is not None and cur[1]["name"] == "Pressure 1" and ol.rows.currentRow() == 1, "a click on a row chooses it")
ok(fea.canvas.focus == "loads" and fea.canvas.focus_item is cur[1]["item"] and [t["letter"] for t in fea.canvas.tag_list] == ["C"], "and the view shows that load alone, with its letter")
ok(fea.cond_table.currentRow() == cur[1]["row"], "its row of the table is the chosen row")
ok([x.title for x in fea.sections if x.isVisibleTo(fea)] == ["Loads"], "the page of the step stays the page")
rb.button("Loads").click()
settle(fea)
ok(ol.current == ("Loads", None) and ol.rows.currentRow() == -1 and fea.canvas.focus_item is None and [t["letter"] for t in fea.canvas.tag_list] == ["B", "C"], "a click on the lit button of the step chooses no row again: all its loads show")
ol.select("Loads", ol.items["Loads"][0][1])
settle(fea)
ok(ol.rows.currentRow() == 0 and ol.current[1]["name"] == "Force 1", "select(step, tag) chooses the row too")
fea.loads = fea.loads[1:]                                                  # the chosen load is removed
fea.after_conditions()
settle(fea)
ok(ol.current == ("Loads", None) and ol.rows.count() == 1 and ol.rows.currentRow() == -1, "the chosen row is removed: its step is chosen and the list is made again")
fea.loads = []
fea.after_conditions()
settle(fea)
ok(not ol.rows.isVisibleTo(fea), "no loads: no list")
fea.loads = [{"kind": "force", "fx": 0.0, "fy": -float(i + 1), "targets": [("pt", p[1])]} for i in range(11)]
fea.after_conditions()
settle(fea)
ok(ol.rows.count() == 11 and ol.rows.height() <= sim_outline.ROWS_MAX * sim_outline.ROW_H + 4 and ol.rows.verticalScrollBar().maximum() > 0, f"eleven loads: the list is {ol.rows.height()} px high and scrolls")
ok(ol.rows.isVisibleTo(fea) and ol.scroll.height() > 150, "the page below it keeps its room")

# =========================================================================================================== marks follow the window
fea.supports, fea.loads = [], []
fea.after_conditions()
settle(fea)
ok(rb.button("Supports").mark is None and rb.button("Loads").mark is None and rb.button("Geometry").mark == "check" and rb.button("Mesh").mark == "bolt",
   f"no support, no load: no line at all (nothing in them yet, and never red); a part: a check; it can be meshed: a bolt ({[rb.button(k).mark for k in ol.keys()]})")
fea.supports = [{"mode": "fixed", "targets": [("ln", ls[3])]}]
fea.loads = [{"kind": "force", "fx": 0.0, "fy": -500.0, "targets": [("pt", p[1])]}]
fea.after_conditions()
settle(fea)
ok(rb.button("Supports").mark == "check" and rb.button("Loads").mark == "check" and rb.button("Results").mark == "bolt", "with both: checks, and the solution can be made")
ok("can be done now" in rb.button("Results").toolTip() and "as it should be" in rb.button("Loads").toolTip(), "the tool tips say what the marks mean")

# =========================================================================================================== the Coupled Physics window: the ribbon of the tab shown
wc = ctab.make_coupled(None)
wc.resize(1300, 900)
wc.show()
settle()
th = tt.ThermalTab(host())
fe = physics_tab.PhysicsTab(host())
wc.members_source = lambda: {"windows": {"thermal": th, "fea": fe}, "labels": {"thermal": "Bar heating (2D)", "structural": "Bar growth (2D)"}, "show": {}, "problem": None, "note": ""}
wc.refresh()
settle()
ok(wc.role == "coupled" and wc.ribbons.isVisibleTo(wc) and wc.ribbons.currentWidget() is wc.outline.ribbon and wc.outline.ribbon.keys() == list(ctab.CoupledWindow.ORDER),
   f"the Coupled tab shows its ribbon ({wc.outline.ribbon.keys()})")
ok(wc.layout().indexOf(wc.ribbons) < wc.layout().indexOf(wc.split), "the ribbon is above the column and the view")
wc.show_role("viz")
settle()
ok(wc.ribbons.currentWidget() is wc.viz.outline.ribbon and wc.viz.outline.ribbon.keys() == ["Layers", "Tracers", "Animation and export"] and wc.ribbons.isVisibleTo(wc), "the Viz tab shows the ribbon of its own steps")
wc.show_role("structural")
settle()
ok(not wc.ribbons.isVisibleTo(wc), "a role whose analysis is not shown in this window (a placeholder page) has no ribbon")
wc.host_member("thermal", th)
rt = th.outline.ribbon
ok(wc.hosted["thermal"].ribbon is rt and wc.ribbons.indexOf(rt) >= 0 and th.layout().indexOf(rt) == -1, "a hosted analysis takes its ribbon into the Coupled window with its panel and its view")
wc.show_role("thermal")
settle()
ok(wc.ribbons.currentWidget() is rt and wc.ribbons.isVisibleTo(wc) and rt.isVisible() and rt.keys() == th.outline.keys(), "and its tab shows it")
rt.button(th.outline.keys()[-1]).click()
settle()
ok(th.outline.current[0] == th.outline.keys()[-1] and [x.title for x in th.sections if x.isVisibleTo(wc)] == [th.outline.keys()[-1]], "a click on it opens that step in the column of the Coupled window")
wc.show_role("coupled")
settle()
ok(wc.ribbons.currentWidget() is wc.outline.ribbon, "back on the Coupled tab: its own ribbon")
win = wc.unhost_member("thermal")
settle()
ok(win is th and wc.ribbons.indexOf(rt) == -1, "taking the analysis out takes its ribbon out of the window")

# =========================================================================================================== the Voxel FEA tab
import tabs as vx
vt = vx.VoxelTab(quiet=True)
vt.resize(1300, 900)
vt.show()
settle()
rb = vt.ribbon
ok(rb.keys() == ["geometry", "voxels", "material", "supports and loads", "solve", "results", "verification"], f"Voxel FEA: the ribbon has the steps in the order of the work ({rb.keys()})")
ok([rb.button(k).text() for k in rb.keys()] == ["Geometry", "Voxels", "Material", "Supports + loads", "Solve", "Results", "Verify"] and all(not rb.button(k).icon().isNull() for k in rb.keys()), "Voxel FEA: named, with a picture each")
ok(vt.step_bar.isVisible() and vt.step_bar.geometry().top() >= vt.top_bar.geometry().bottom(), "Voxel FEA: in a row of its own under the bar on top")
for k in rb.keys():
    rb.button(k).click()
    settle()
    ok(vt.steps.current_key() == k and vt.steps.currentWidget().isVisibleTo(vt), f"Voxel FEA: a click on '{k}' opens its page")
ok(all(vt.steps.pages[k].head.text().endswith(vt.steps.pages[k].title) for k in vt.steps.pages), "Voxel FEA: the page says the whole name of its step")
ok(rb.button("geometry").mark is None and rb.button("voxels").mark is None and rb.button("results").mark is None, "Voxel FEA with nothing loaded: no line on any of them, none red")
vt.set_source_voxels(np.ones((4, 4, 4), bool), 1.0, (0, 0, 0), "a block")
vt.update_marks()
ok(rb.button("geometry").mark == "check" and rb.button("voxels").mark == "bolt", f"Voxel FEA with a shape: its geometry is done, the voxels can be made now ({rb.button('geometry').mark}, {rb.button('voxels').mark})")
vt.cleanup()

print("\nFAILED: %d" % len(BAD) if BAD else "\nall passed")
sys.exit(1 if BAD else 0)
