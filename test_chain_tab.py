"""The Chain Generator window (addons_src/chain/chain_tab.py, chain_view.py): the ribbon (Scene, Chain, Output) and the panel of each step; the Chain step as one page - the link and what it
says about the chain, the path as a table of points (and clicks in the view) with the number of links, the Simulation (Float or Run, gravity, damping, Settle now, Lock this position,
Unlock) and the held links (pins and locks) - and the links picked, moved and turned in the view as components are in the assembly; the live chain (the physics of chain_sim.py steps it:
the test steps it by hand), locking at any moment, settled or not, and the lock going out of date; the scene (the floor, the friction, what the chain touches and hangs from); the chain exported on its own as a file; the project
folder saved and opened again; the units; and the hook of a Workbench block.
Where there is no OpenGL (a plain offscreen window) the 3D view is a stand-in: a widget with the mouse hook on it that draws with an offscreen pyvista plotter, so the same events, the same
drawing code and the same pictures are tried; with OpenGL the real view is used.  Set OPARA_SHOTS=<folder> to have a picture of every step written there.
python test_chain_tab.py"""
import faulthandler
import json
import os
import re
import shutil
import sys
import tempfile
import time

faulthandler.dump_traceback_later(280, exit=True)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "chain"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("OPARA_NO_UPDATE", "1")
os.environ["OPARA_CHAIN_NO_TIMER"] = "1"                 # the simulation is stepped by hand here (tab.sim_step), so the test does not depend on the clock

import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication, QFileDialog, QLineEdit, QMessageBox, QPushButton, QTableWidgetItem, QWidget

app = QApplication([])
MSGS = []
ASK = {"answer": QMessageBox.StandardButton.Yes, "asked": 0}


def _ask(*a, **k):
    ASK["asked"] += 1
    return ASK["answer"]


QMessageBox.question = staticmethod(_ask)
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
import asm_model as am
import chain_core as cc
import chain_physics as cp
import chain_sim as sm
import chain_tab as ct
import pose_math as pm
import unitctl

FAILS = []
T = tempfile.mkdtemp(prefix="opara_chaintab_")
SHOTS = os.environ.get("OPARA_SHOTS")


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def settle(n=3):
    for _ in range(n):
        app.processEvents()


def edit(tab, key, text):
    for e in tab.findChildren(QLineEdit):
        if e.property("key") == key:
            e.setText(text)
            e.editingFinished.emit()
            settle()
            return e
    raise AssertionError(key)


def field(tab, key):
    return next(e for e in tab.findChildren(QLineEdit) if e.property("key") == key)


def seg_click(box, value):
    for b in box.findChildren(QPushButton):
        if b.property("value") == value:
            b.click()
            settle()
            return
    raise AssertionError(value)


class FakePlotter(QWidget):
    """The 3D view where there is no OpenGL: a widget (the mouse hook goes on it, it has a size) that draws with an offscreen pyvista plotter.  Everything the view asks of a plotter is the
    pyvista plotter's; the widget's own render() is not (drawing happens only for a picture)."""

    def __init__(self):
        import pyvista as pv
        super().__init__()
        object.__setattr__(self, "pl", pv.Plotter(off_screen=True, window_size=(900, 640)))
        self.resize(900, 640)

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "pl"), name)

    def __setattr__(self, name, value):
        pl = object.__getattribute__(self, "pl") if "pl" in self.__dict__ else None
        if pl is not None and name in ("camera_position", "camera"):
            setattr(pl, name, value)
        else:
            super().__setattr__(name, value)

    def render(self, *a, **k):
        pass

    def picture(self, path):
        self.pl.screenshot(path)


def stand_in_view(tab):
    """A view the test can use where the real one could not start (no OpenGL): see FakePlotter.  Returns True when it had to."""
    import chain_view as cvv
    import ui_kit as K
    import view3d
    view = tab.view
    if view.plotter is not None:
        return False
    import navview
    import viewpick
    fp = FakePlotter()
    K.view_background(fp)
    view.plotter, view.shadow, view.lighting = fp, view3d.Shadow(fp), view3d.Lighting(fp)
    view.hook = viewpick.ClickHook(fp, view.on_click)
    view.navview = navview.attach(fp, cube=True)
    view.nav = view.navview.hook
    view.drag_hook = cvv.KeyDragHook(view)
    return True


def shot(tab, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        tab.resize(1280, 800)
        settle()
        tab.grab().save(os.path.join(SHOTS, name + ".png"))
        pl = tab.view.plotter
        if isinstance(pl, FakePlotter):
            pl.picture(os.path.join(SHOTS, name + "_view.png"))


def lock_text(t):
    """What the lock says about itself (the window shows it as the tooltip of the Output step and its outline)."""
    return cc.status(t.p)[1]


def mark_of(t, key):
    return t.ribbon.button(key).mark


def small_chain(tab, sag=False):
    """A free chain: a straight path of 180 mm with a 4 mm wire, pinned at both ends (14 links).  sag: the path dips 45 mm in the middle, so the chain is longer than the span (slack)."""
    tab.p = cc.new_project("Small")
    tab.reset_state()
    tab.p["path"] = {"mode": "spline", "points": [[-90, 0, 0], [0, 0, -45], [90, 0, 0]]} if sag else {"mode": "line", "points": [[-90, 0, 0], [90, 0, 0]]}
    tab.p["link"]["wire"] = 4.0
    tab.load_scene()
    tab.refresh_all(fit=True)


def steps(tab, frames):
    for _ in range(max(1, frames // 60)):
        tab.sim_step(60)


# ------------------------------------------------------------------------------------------------------------------------------------ the add-on file
ad = json.load(open(os.path.join(HERE, "addons_src", "chain", "addon.json")))
tb = ad["tabs"][0]
ok(ad["id"] == "chain" and ad["name"] == "Chain Generator" and tb["kind"] == "chain" and tb["module"] == "chain_tab" and tb["file_types"] == [".chain"]
   and tb["project_folder"] == {"marker": "project.json", "format": "openpara-chain"}, "addon.json: a Chain Generator add-on (id chain) with a tab of kind chain for .chain project folders")

# ------------------------------------------------------------------------------------------------------------------------------------ the window
tab = ct.make_tab()
tab.resize(1280, 800)
tab.show()
settle()
fake = stand_in_view(tab)
ok(tab.view.plotter is not None, f"the 3D view is there ({'a stand-in without OpenGL' if fake else 'the real one'})")
ok(tab.ribbon.keys() == ["scene", "chain", "output"] and [tab.ribbon.button(k).text() for k in tab.ribbon.keys()] == ["Scene", "Chain", "Output"], f"the ribbon has the three steps in order ({tab.ribbon.keys()}): Scene, Chain, Output, no Solve step")
ok(tab.step == "scene" and tab.stack.current_key() == "scene" and tab.ribbon.current() == "scene", "it opens on Scene")
import chain_icons as ci
import icon_kit
ok(ci.KEYS == {"scene": "cn_scene", "chain": "tab_chain", "output": "c_save"}, f"the pictures of the steps: the view's compass for Scene, the Chain Generator's own icon for Chain, the save icon (the floppy disk) for Output ({ci.KEYS})")
ok(all(ci.icon(k) is not None and not ci.icon(k).isNull() for k in ci.KEYS) and all(not tab.ribbon.button(k).icon().isNull() for k in tab.ribbon.keys()), "every step has a picture, in its button")
def _img(ic):
    return ic.pixmap(36, 36).toImage()
ok(_img(ci.icon("chain")) == _img(icon_kit.qicon("tab_chain", 36)) and _img(ci.icon("output")) == _img(icon_kit.qicon("c_save", 36)), "Chain is the same picture as the Workbench chain block, and Output the same as the save icon used elsewhere")
cimg = _img(ci.icon("scene"))
cols = {QColor(cimg.pixel(x, y)).name() for x in range(0, 36) for y in range(0, 36) if QColor(cimg.pixel(x, y)).alpha() > 200}
ok(len(cols) >= 3 and _img(ci.icon("scene")) != _img(ci.icon("chain")), f"the Scene picture is drawn: the compass has its own colours for the three axes ({len(cols)} colours)")
ok(tab.p.get("source") is None and tab.box_touch.isHidden() and cc.status(tab.p)[0] == "none" and all(mark_of(tab, k) is None for k in tab.ribbon.keys()),
   "no input and no lock: the part lists of the Scene are not there, and no step has an outline (nothing is laid)")
ok(not any(hasattr(tab, a) for a in ("lbl_input", "lbl_lock", "btn_input", "btn_new", "btn_example", "chk_only", "btn_save_asm", "lbl_output", "lbl_link", "preview", "lbl_end", "seg_mode")),
   "and none of the old lines and buttons: no Input.../New project.../Load example, no input or lock line, no picture of the link, no Smooth/Straight, no 'chain alone' box, no Save assembly")
ok(not tab.btn_lock.isEnabled() and not tab.btn_unlock.isEnabled() and not tab.btn_export.isEnabled() and not tab.btn_settle.isEnabled(), "Lock, Unlock, Settle now and Export standalone chain wait for a chain")
ok(tab.title() == "Chain" and not tab.is_dirty(), "a new window is titled Chain and is not dirty")
ok(tab.sim is None and "Add points" in tab.lbl_sim_status.text(), f"no path: no live chain, and the status says what to do ('{tab.lbl_sim_status.text()}')")
for k in tab.ribbon.keys():
    tab.set_step(k)
    settle()
    ok(tab.stack.current_key() == k and tab.pages[k].isVisible(), f"the {k} step shows its panel")
    shot(tab, "00_" + k)
tab.set_step("scene")
ok(not any(b.text() in ("Iso", "Top", "Front", "Side", "Fit") for b in tab.view.findChildren(QPushButton)), "the view has no row of Iso, Top, Front, Side and Fit buttons: the view cube and F do that")
ok(tab.plotter is tab.view.plotter and callable(tab.zoom_fit), "the window has a plotter and zoom_fit(): the main window's Zoom to Fit (F) works on it")

# ------------------------------------------------------------------------------------------------------------------------------------ the Chain step: one page with the link, the path and the held links
tab.set_step("chain")
ok([f.btn.text() for f in (tab.fold_link, tab.fold_path, tab.fold_sim, tab.fold_held)] == ["Link", "Path", "Simulation", "Held links"] and all(f.is_open() for f in (tab.fold_link, tab.fold_path, tab.fold_sim, tab.fold_held)),
   "the page has four parts, Link, Path, Simulation and Held links, all open")
ok(not any(hasattr(tab, a) for a in ("btn_tool_move", "btn_tool_rotate", "btn_key_auto", "btn_pick_key", "btn_pick_pin", "btn_pick_dir", "seg_khold", "ed_k", "box_key", "btn_clear_pt",
                                      "btn_solve", "btn_cancel", "seg_orient", "ed_alpha", "chk_polish", "ed_seconds", "ed_steps", "cmb_gravity", "bar")),
   "and none of the old controls: nothing of Solve (Solve, Cancel, orientation, smoothing, polish, limits, gravity direction, progress bar), no Drag to move or rotate, no pull of a path point")
ok(tab.tbl_path.rowCount() == 0 and tab.lbl_path.text() == "" and tab.lbl_path.isHidden(), "an empty path says nothing: nothing is laid, so there is nothing wrong")
ok([tab.tbl_path.horizontalHeaderItem(c).text() for c in range(4)] == ["Point", "X (mm)", "Y (mm)", "Z (mm)"], "the path is a table of points: Point, X, Y, Z")
ok(tab.box_sel.isHidden() and "Click a link" in tab.lbl_sel.text(), f"no link is picked ('{tab.lbl_sel.text()}')")
tab.add_point()
ok("at least two" in tab.lbl_path.text() and mark_of(tab, "chain") == "warn", f"one point: the path says it needs two, and the Chain step is yellow (started, not complete) ('{tab.lbl_path.text()}')")
tab.add_point()
ok(tab.tbl_path.rowCount() == 2 and tab.p["path"]["points"][0] == [0.0, 0.0, 0.0] and tab.p["path"]["points"][1][0] > 0, f"Add twice: two points ({tab.p['path']['points']})")
ok(tab.is_dirty() and "keys" not in tab.p["path"], "and the window is dirty, with no key of its own")
ok(tab.tbl_path.currentRow() == 1, "the last one is picked")
tab.tbl_path.item(1, 1).setText("200")
tab.tbl_path.item(1, 3).setText("-10")
ok(tab.p["path"]["points"][1] == [200.0, 0.0, -10.0], f"a place typed over moves the point ({tab.p['path']['points'][1]})")
tab.tbl_path.item(1, 2).setText("abc")
ok(tab.p["path"]["points"][1][1] == 0.0 and "usable" in tab.msg.text() and tab.tbl_path.item(1, 2).text() == "0", "text that is not a number is refused and the cell goes back")
tab.view_picked("path", [100.0, 30.0, -40.0])
ok(len(tab.p["path"]["points"]) == 3 and tab.p["path"]["points"][2] == [100.0, 30.0, -40.0] and tab.tbl_path.rowCount() == 3, "a click in the view (view_picked) adds a point")
tab.tbl_path.selectRow(2)
tab.remove_point()
ok(len(tab.p["path"]["points"]) == 2, "Remove takes the picked point away")
ok(tab.p["path"]["mode"] == "spline", "there is no choice of Smooth curve or Straight pieces: the path is a smooth curve")
tab.fold_path.set_open(False)
settle()
ok(tab.fold_path.btn.text().startswith("Path") and "2 points" in tab.fold_path.btn.text(), f"a part that is closed says in one line what is in it ('{tab.fold_path.btn.text()}')")
tab.fold_path.set_open(True)
ok(tab.fold_path.btn.text() == "Path", "and just its name when it is open")
tab.btn_pick_path.click()
settle()
ok(tab.pick == "path" and tab.view.mode == "path", "Add in the view arms the view")
tab.escape()
ok(tab.pick is None and tab.view.mode is None and not tab.btn_pick_path.isChecked(), "Esc stops picking")
tab.btn_pick_path.click()
tab.set_step("output")
ok(tab.pick is None and tab.view.mode is None, "leaving the step stops picking")
tab.set_step("chain")

# the five-point path: the links are shared out over it, each point is a link
tab.p["path"] = {"mode": "spline", "points": [[-260, 0, 45], [-150, 0, -112], [0, 0, -203], [150, 0, -112], [260, 0, 45]]}
tab.p["link"].update({"wire": 8.0, "len": 36.0, "wid": 20.0})
tab.fill_all()
lay = cc.path_layout(tab.p)
ok(tab.n_links() == 29 and list(lay["kn"]) == [0, 7, 14, 21, 28], f"29 links, and the five points are links 1, 8, 15, 22, 29 ({list(lay['kn'])})")
ok(tab.lbl_spacing.text().startswith("29 links, ") and "apart (taut: " in tab.lbl_spacing.text(), f"one line says how many links and how far apart ({tab.lbl_spacing.text()})")
ok(not field(tab, "n").isEnabled() and field(tab, "n").text() == "29", "the number of links shows what fits and waits")
ok(tab.lbl_path.text() == "", "an ordinary path has nothing wrong with it")

# taking a point away: the spline goes through the points beside it; an end point shortens the chain
tab.p["path"] = {"mode": "spline", "points": [[-260, 0, 45], [-140, 0, -50], [-50, -20, -175], [50, -20, -175], [140, 0, -50], [260, 0, 45]]}
tab.p["link"] = {"style": "standard", "wire": 5.0, "len": "", "wid": ""}
tab.p["pins"] = [{"link": "start", "point": [-260, 0, 45], "axis": None}, {"link": "end", "point": [260, 0, 45], "axis": None}]
tab.fill_all()
n6 = tab.n_links()
tab.tbl_path.selectRow(2)
tab.remove_point()
n5 = tab.n_links()
ok(len(tab.p["path"]["points"]) == 5 and tab.tbl_path.rowCount() == 5 and n5 < n6, f"a middle point removed: five points, fewer links ({n6} -> {n5})")
ok(f"{n5} links" in tab.lbl_spacing.text(), f"and the line follows ({tab.lbl_spacing.text()})")
tab.tbl_path.selectRow(4)
tab.remove_point()
n4 = tab.n_links()
ok(len(tab.p["path"]["points"]) == 4 and n4 < n5, f"the last point removed: the chain is shorter ({n5} -> {n4})")
ok(tab.p["pins"][1]["point"] == tab.p["path"]["points"][-1] and tab.p["pins"][0]["point"] == [-260, 0, 45], f"the pin on the end goes to the new end ({tab.p['pins'][1]['point']})")
tab.tbl_path.selectRow(0)
tab.remove_point()
ok(tab.p["pins"][0]["point"] == tab.p["path"]["points"][0], f"and the same at the start ({tab.p['pins'][0]['point']})")
tab.add_point()
ok(tab.p["pins"][1]["point"] == tab.p["path"]["points"][-1], "a point added after the last: the end pin goes with the end")


# ------------------------------------------------------------------------------------------------------------------------------------ the Chain step: the link
tab.p["path"] = {"mode": "line", "points": [[-90, 0, 0], [90, 0, 0]]}
tab.p["pins"] = [{"link": "start", "point": None, "axis": None}, {"link": "end", "point": None, "axis": None}]
tab.p["count"] = {"mode": "fit", "n": 30}
tab.fill_all()
tab.set_step("chain")
lk_ = cc.link_params(tab.p)
ok(abs(lk_["li"] - 17.5) < 1e-9 and round(cc.bend_limits(lk_)[1]) == 27 and "taut: 17.5 mm" in tab.lbl_spacing.text(), f"the link's taut spacing is 17.5 mm and two links bend up to 27 degrees; the Path says the taut spacing ('{tab.lbl_spacing.text()}')")
ok(tab.ed_len.text() == "" and tab.ed_wid.text() == "" and tab.ed_len.placeholderText() == "22.5 mm" and tab.ed_wid.placeholderText() == "12.5 mm", f"Length and Width wait empty with the style's own numbers shown ({tab.ed_len.placeholderText()}, {tab.ed_wid.placeholderText()})")
ok(not any(e.property("key") in ("inner_len", "inner_wid", "radius", "bend") for e in tab.findChildren(QLineEdit)) and "bend" not in tab.p["link"], "no field for the opening, the radius or a bend limit: they come from the shape of the link")
n0 = cc.link_count(tab.p)
tab.cmb_style.setCurrentIndex(tab.cmb_style.findData("long"))
ok(tab.p["link"]["style"] == "long" and cc.link_count(tab.p) < n0, f"a long link: fewer links along the same path ({n0} -> {cc.link_count(tab.p)})")
tab.cmb_style.setCurrentIndex(tab.cmb_style.findData("standard"))
edit(tab, "wire", "4")
ok(tab.p["link"]["wire"] == 4.0 and abs(cc.link_params(tab.p)["li"] - 14) < 1e-9 and "taut: 14 mm" in tab.lbl_spacing.text() and tab.ed_len.placeholderText() == "18 mm", f"the wire is 4 mm: taut spacing 14, Length 18 ({tab.lbl_spacing.text()})")
edit(tab, "wire", "-3")
ok(tab.p["link"]["wire"] == 4.0 and "usable" in tab.msg.text() and field(tab, "wire").text() == "4", "a negative wire is refused and the field goes back")
ok(tab.cmb_style.currentText() == "Standard link", "no number of its own: the style is just the style")
edit(tab, "len", "24")
ok(tab.p["link"]["len"] == 24.0 and abs(cc.link_params(tab.p)["li"] - 20) < 1e-9 and "taut: 20 mm" in tab.lbl_spacing.text(), f"a Length of its own: the spacing follows ({tab.lbl_spacing.text()})")
ok(tab.cmb_style.currentText() == "Custom (from Standard link)", f"and the style says Custom ('{tab.cmb_style.currentText()}')")
edit(tab, "wire", "5")
ok(tab.p["link"]["len"] == 24.0 and abs(cc.link_params(tab.p)["li"] - 19) < 1e-9 and "taut: 19 mm" in tab.lbl_spacing.text(), f"a new wire keeps the Length of the centre wire ({tab.lbl_spacing.text()})")
edit(tab, "wire", "4")
edit(tab, "len", "")
ok(tab.p["link"]["len"] == "" and tab.cmb_style.currentText() == "Standard link", "empty: the style's own again")
edit(tab, "wid", "16")
ok("Length" in tab.err_link.text() and "Width" in tab.err_link.text(), f"a Length too short for its Width says so ('{tab.err_link.text()[:80]}')")
edit(tab, "wid", "6")
ok("Width" in tab.err_link.text() and "two wire diameters" in tab.err_link.text(), f"a Width too narrow for the next wire says so ('{tab.err_link.text()[:80]}')")
edit(tab, "wid", "")
ok(tab.err_link.text() == "", "and it clears when it is right again")
tab.cmb_style.setCurrentIndex(tab.cmb_style.findData("long"))
edit(tab, "len", "40")
tab.cmb_style.setCurrentIndex(tab.cmb_style.findData("standard"))
ok(tab.p["link"]["len"] == 40.0, "a Length of your own stays when another style is picked (it is the link's own number)")
edit(tab, "len", "")
tab.fold_link.set_open(False)
settle()
ok("Standard link" in tab.fold_link.btn.text() and "wire 4 mm" in tab.fold_link.btn.text(), f"the closed Link part says what the link is ('{tab.fold_link.btn.text()}')")
tab.fold_link.set_open(True)

# ------------------------------------------------------------------------------------------------------------------------------------ the Chain step: how many links
n_fit = cc.link_count(tab.p)
lo, hi = cc.count_bounds(tab.p)
ok(tab.p["count"]["mode"] == "fit" and (lo, hi) == (14, 23) and lo <= n_fit <= hi, f"as many as fit: {n_fit} links, and from {lo} to {hi} could be had on this path")
ok([b.text() for b in tab.seg_count.group.buttons()] == ["Fit", "Number"], "the count control is Fit | Number")
seg_click(tab.seg_count, "fixed")
ok(tab.p["count"] == {"mode": "fixed", "n": n_fit} and field(tab, "n").isEnabled(), "A number: it starts at the number of links the chain has, so nothing changes")
edit(tab, "n", "21")
ok(tab.p["count"]["n"] == 21 and tab.n_links() == 21 and tab.lbl_spacing.text().startswith("21 links,"), f"21 links ({tab.lbl_spacing.text()})")
edit(tab, "n", "5")
ok(tab.p["count"]["n"] == lo and "fewest" in tab.said and field(tab, "n").text() == str(lo), f"fewer than reach would leave gaps: it goes to the fewest, {lo} ('{tab.said}')")
edit(tab, "n", "100")
ok(tab.p["count"]["n"] == hi and "most" in tab.said, f"more than fit would crowd the links: it goes to the most, {hi} ('{tab.said}')")
edit(tab, "n", "2")
ok(tab.p["count"]["n"] == hi and "whole number" in tab.msg.text(), "2 is not a number of links")
edit(tab, "n", "14")
tab.tbl_path.item(1, 1).setText("130")
lo2, hi2 = cc.count_bounds(tab.p)
ok(lo2 > 14 and tab.p["count"]["n"] == lo2 and "fewest" in tab.said, f"a longer path: the number goes up to the fewest that reach ({lo2})")
tab.tbl_path.item(1, 1).setText("90")
seg_click(tab.seg_count, "fit")
ok(tab.p["count"]["mode"] == "fit" and not field(tab, "n").isEnabled(), "Fit again")
shot(tab, "01_chain")


# ------------------------------------------------------------------------------------------------------------------------------------ the Chain step: held links (pins and locks)
tab.p["path"] = {"mode": "spline", "points": [[-260, 0, 45], [-150, 0, -112], [0, 0, -203], [150, 0, -112], [260, 0, 45]]}
tab.p["link"] = {"style": "standard", "wire": 8.0, "len": 36.0, "wid": 20.0}
tab.p["pins"] = [{"link": "start", "point": None, "axis": None}, {"link": "end", "point": None, "axis": None}]
tab.p["count"] = {"mode": "fit", "n": 30}
tab.sel_link = None
tab.fill_all()
t = tab.tbl_pins
ok(t.rowCount() == 2 and t.columnCount() == 5 and [t.horizontalHeaderItem(c).text() for c in range(5)] == ["Link", "Hold", "X (mm)", "Y (mm)", "Z (mm)"], "the held links are a table: Link, Hold, X, Y, Z")
ok([t.item(r, 0).text() for r in (0, 1)] == ["1", "29"] and [t.item(r, 1).text() for r in (0, 1)] == ["Pin", "Pin"], "two pins: the first and the last link, counted from 1")
ok([float(t.item(0, c).text()) for c in (2, 3, 4)] == [-260.0, 0.0, 45.0], "each with its place (the end of the path when it has none of its own)")
tab.pick_link(10)
c10 = tab.frame_of(10)[0].copy()
ok(tab.sel_link == 10 and not tab.box_sel.isHidden() and tab.lbl_sel.text() == "Link 11 of 29", f"picking a link: its box ('{tab.lbl_sel.text()}')")
ok(tab.seg_hold.group.checkedButton().property("value") == "free" and not any(e.isEnabled() for e in tab.ed_pl) and tab.row_turn.isHidden(), "it is Free: its place is shown, and not to be typed; no direction")
seg_click(tab.seg_hold, "pin")
r = tab.pin_at(10)
q = tab.p["pins"][r]
hs = tab.half_straight()
ok(q["link"] == 10 and q.get("hold") is None and q["side"] == "start" and np.allclose(q["centre"], c10, atol=1e-2) and abs(np.linalg.norm(np.array(q["point"]) - c10) - hs) < 0.05, f"Pin: link 11 is held by the end toward the start, half a straight part from its centre ({q})")
ok(t.rowCount() == 3 and [t.item(i, 0).text() for i in range(3)] == ["1", "11", "29"] and t.item(1, 1).text() == "Pin" and t.currentRow() == 1, "it is in the table, in order, and picked there")
ok(tab.box_sel.toolTip().startswith("Pinned end: toward the start.") and "other end" in tab.box_sel.toolTip() and tab.row_turn.isHidden(), f"the box's tooltip says which end ('{tab.box_sel.toolTip()[:60]}')")
tab.set_pin_side(r, 1)
q = tab.p["pins"][r]
ok(q["side"] == "end" and abs(np.linalg.norm(np.array(q["point"]) - c10) - hs) < 0.05 and np.dot(np.array(q["point"]) - c10, tab.frame_of(10)[1]) > 0 and "toward the end" in tab.box_sel.toolTip(), "the other end: the pin goes to the loop on the other side of the link")
seg_click(tab.seg_hold, "lock")
q = tab.p["pins"][tab.pin_at(10)]
ok(q["hold"] == "lock" and np.allclose(q["point"], q["centre"]) and np.allclose(q["point"], c10, atol=1e-2) and abs(np.linalg.norm(q["dir"]) - 1) < 1e-4 and abs(float(np.dot(q["dir"], q["axis"]))) < 1e-4,
   f"Lock: the link where it is, with its direction and its flat side ({q['point']})")
ok(not tab.row_turn.isHidden() and all(e.text() != "" for e in tab.ed_turn), "a lock shows Turn X, Y and Z")
R0 = sm.quats_of(*[np.array([v]) for v in (np.array(q["dir"]), np.cross(q["axis"], q["dir"]), np.array(q["axis"]))])
eul0 = pm.matrix_euler(cp.matrix_from_quat(R0[0]))
ok(all(abs(float(e.text()) - v) < 0.05 for e, v in zip(tab.ed_turn, eul0)), f"filled from its orientation, as the assembly gives a component's turn ({[e.text() for e in tab.ed_turn]})")
ok(not any(e.property("key") in ("turn_h", "turn_t", "turn_r") for e in tab.findChildren(QLineEdit)), "Heading, Tilt and Roll are gone")
edit(tab, "turn_z", "30")
edit(tab, "turn_y", "10")
q = tab.p["pins"][tab.pin_at(10)]
Rw = pm.euler_matrix(float(tab.ed_turn[0].text()), 10.0, 30.0)
ok(np.allclose(q["dir"], Rw[:, 0], atol=1e-4) and np.allclose(q["axis"], Rw[:, 2], atol=1e-4), "a Turn of Y 10 and Z 30 sets the lock's direction and flat side (R = Rz Ry Rx, as the assembly's pose)")
ok(abs(tab.sim.world.lock_quat[10] @ sm.quat_of_turn(float(tab.ed_turn[0].text()), 10.0, 30.0)) > 1 - 1e-6, "and the live chain's lock is turned the same way")
edit(tab, "turn_x", "abc")
ok("three numbers" in tab.msg.text() and np.allclose(tab.p["pins"][tab.pin_at(10)]["dir"], Rw[:, 0], atol=1e-4), "a turn that is not numbers is refused")
ok(cc.held_links(tab.p, 29) == {0: "pin", 10: "lock", 28: "pin"}, f"the links the chain holds: {cc.held_links(tab.p, 29)}")
# a place typed over: the lock goes there (the path is only where the chain started)
npts = len(tab.p["path"]["points"])
q = tab.p["pins"][tab.pin_at(10)]
want = np.array(q["point"], float) + np.array([0.0, 12.0, 15.0])
edit(tab, "pl_y", f"{want[1]:.3f}")
edit(tab, "pl_z", f"{want[2]:.3f}")
q = tab.p["pins"][tab.pin_at(10)]
ok(np.allclose(q["point"], want, atol=1e-3) and len(tab.p["path"]["points"]) == npts and np.allclose(tab.sim.world.lock_pos[10], want, atol=1e-3),
   f"the lock goes to the new place, in the project and in the live chain, and no path point is made ({np.round(q['point'], 2)})")
edit(tab, "pl_x", "abc")
ok("three numbers" in tab.msg.text() and np.allclose(tab.p["pins"][tab.pin_at(10)]["point"], want, atol=1e-3), "a place that is not numbers is refused")
seg_click(tab.seg_hold, "free")
ok(tab.pin_at(10) == -1 and t.rowCount() == 2 and cc.held_links(tab.p, tab.n_links()) == {0: "pin", tab.n_links() - 1: "pin"}, "Free: the link hangs with the chain again, and is not in the table")
tab.pick_link(0)
seg_click(tab.seg_hold, "free")
ok(t.rowCount() == 1 and tab.p["pins"][0]["link"] == "end", "the first link made Free: that end of the chain is free")
seg_click(tab.seg_hold, "pin")
ok(tab.p["pins"][0]["link"] == "start" and tab.p["pins"][0]["side"] == "start" and t.rowCount() == 2, "and Pin holds it again, by the outer end")
tab.sel_link = 99
tab.fill_sel()
ok(tab.sel_link is None and tab.box_sel.isHidden(), "a picked link that is not there any more is let go")
t.selectRow(1)
settle()
ok(tab.sel_link == tab.n_links() - 1 and "Link 29 of 29" == tab.lbl_sel.text(), "a row of the table picks its link")
tab.fold_held.set_open(False)
settle()
ok("2 held" in tab.fold_held.btn.text(), f"the closed Held links part counts them ('{tab.fold_held.btn.text()}')")
tab.fold_held.set_open(True)
shot(tab, "02_held")
# ------------------------------------------------------------------------------------------------------------------------------------ dragging a link in the view: the maths (as components are dragged)
import chain_drag as cd
import chain_view as cv
from PyQt6.QtCore import QEvent, QPointF
from PyQt6.QtGui import QKeyEvent, QMouseEvent

# the maths of a drag, with a camera of its own (no window): the assembly's moves and turns for a centre, a direction and a flat side
cam_pos = np.array([300.0, -700.0, 400.0])
cam_d = cd.unit(np.array([0.0, 0.0, 0.0]) - cam_pos)
cam_right = cd.unit(np.cross(cam_d, [0.0, 0.0, 1.0]))
cam_up = np.cross(cam_right, cam_d)
FOCAL = 900.0


def to_screen(P):
    P = np.atleast_2d(np.asarray(P, float)) - cam_pos
    z = P @ cam_d
    return np.column_stack([500 + FOCAL * (P @ cam_right) / z, 400 + FOCAL * (P @ cam_up) / z])


def ray(x, y):
    d = cd.unit(cam_d * FOCAL + cam_right * (x - 500) + cam_up * (y - 400))
    return cam_pos.copy(), d


pt0, v0, f0 = np.array([-150.0, 0.0, -112.0]), cd.unit(np.array([1.0, 0.0, -0.3])), None
sx, sy = to_screen(pt0)[0]
kd = cd.KeyDrag("move", pt0, v0, f0, sx, sy, (cam_d, cam_right, cam_up), ray, to_screen)
pt1, v1, _f1 = kd.step(sx + 40, sy - 25, None)
ok(np.allclose(to_screen(pt1)[0], [sx + 40, sy - 25], atol=1e-6) and abs(float((pt1 - pt0) @ cam_d)) < 1e-6 and np.allclose(v1, v0), "a free move slides in the plane across the view and the key link follows the mouse on the screen")
pt2, _v2, _f2 = kd.step(sx + 40, sy - 25, 0)
ok(np.allclose(pt2, pt1), "pressing X does not move it: the lock starts where the mouse is")
pt3, _v3, _f3 = kd.step(sx + 75, sy - 25, 0)
ok(np.allclose(pt3[1:], pt1[1:]) and abs(pt3[0] - pt1[0]) > 1.0, f"holding X: the move then slides along X only ({np.round(pt3 - pt1, 3)})")
want = cd.along_axis(pt1, np.eye(3)[0], *ray(sx + 75, sy - 25)) - cd.along_axis(pt1, np.eye(3)[0], *ray(sx + 40, sy - 25))
ok(abs((pt3[0] - pt1[0]) - want) < 1e-6, "by the amount the assembly's own along_axis gives")
pt4, _v4, _f4 = kd.step(sx + 75, sy - 25, None)
ok(np.allclose(pt4, pt3), "letting go of X: the drag is free again from where it is, without a jump")
kr = cd.KeyDrag("rotate", pt0, v0, np.array([0.0, 1.0, 0.0]), sx + 80, sy, (cam_d, cam_right, cam_up), ray, to_screen)
_p, vz0, _fz0 = kr.step(sx + 80, sy + 60, 2)
ok(np.allclose(vz0, v0), "pressing Z does not turn it")
_p, vz, fz = kr.step(sx + 20, sy + 60, 2)
c0 = to_screen(pt0)[0]
s0, s1 = np.array([sx + 80, sy + 60]) - c0, np.array([sx + 20, sy + 60]) - c0
want = np.degrees(np.arctan2(s0[0] * s1[1] - s0[1] * s1[0], s0 @ s1))
yaw = np.degrees(np.arctan2(vz[1], vz[0]) - np.arctan2(v0[1], v0[0]))
yaw = (yaw + 180) % 360 - 180
ok(abs(vz[2] - v0[2]) < 1e-9 and abs(yaw - want) < 1e-6 and abs(want) > 5, f"holding Z: a rotation turns the direction about the vertical by the angle the mouse goes round the key link on the screen ({yaw:.1f} deg, want {want:.1f}), keeping its slope")
ok(abs(float(fz @ vz)) < 1e-9 and abs(float(fz[2])) < 1e-9, "and the flat side turns with it")
_p, vf0, _ff0 = kr.step(sx + 100, sy + 30, None)
_p, vf, _ff = kr.step(sx + 130, sy + 10, None)
ok(abs(float(np.linalg.norm(vf)) - 1.0) < 1e-9 and np.allclose(vf0, vz) and not np.allclose(vf, vz), "a free rotation turns it by the mouse movement, from where it is")
ok(kd.say().startswith("Move ") and kr.say().startswith("Rotate "), f"the status text is the assembly's ('{kd.say()}', '{kr.say()}')")


# ------------------------------------------------------------------------------------------------------------------------------------ the Simulation fold: the live chain
small_chain(tab, sag=True)
tab.set_step("chain")
n = tab.n_links()
ok(tab.sim is not None and tab.sim.n == n and tab.sim_error == "" and n >= 12, f"a path makes a live chain ({n} links)")
ok(tab.seg_sim.group.checkedButton().property("value") == "float" and tab.ed_g.text() == "1" and tab.ed_damp.text() == "1.5", "it opens in Float, with a gravity of 1 g and a damping of 1.5")
ok(re.fullmatch(r"[\d.]+ mm/s", tab.lbl_sim_status.text()) and tab.btn_lock.isEnabled() and tab.btn_settle.isEnabled() and not tab.btn_unlock.isEnabled(), f"the status is the speed, and Lock and Settle now are on ('{tab.lbl_sim_status.text()}')")
z_start = float(tab.sim.poses()[0][:, 2].min())
steps(tab, 240)
z_float = float(tab.sim.poses()[0][:, 2].min())
ok(tab.sim.settled and re.fullmatch(r"[\d.]+ mm/s", tab.lbl_sim_status.text()) and float(tab.lbl_sim_status.text().split()[0]) < 2.0 and abs(z_float - z_start) < 3.0, f"Float: no gravity and heavy damping, so the chain keeps its shape and comes to rest ({z_start:.1f} -> {z_float:.1f} mm, status '{tab.lbl_sim_status.text()}')")
ok("checks pass" in tab.lbl_result.text(), f"at rest the checks are made and pass ('{tab.lbl_result.text()[:50]}')")
seg_click(tab.seg_sim, "run")
ok(tab.p["sim"]["mode"] == "run" and tab.sim.mode == "run" and not tab.sim.settled and tab.is_dirty(), "Run: gravity is on, the chain wakes up, and the project keeps the mode")
steps(tab, 60)
ok(tab.sim.speed > 2.0 and re.fullmatch(r"[\d.]+ mm/s", tab.lbl_sim_status.text()) and float(tab.lbl_sim_status.text().split()[0]) > 2.0, f"the status is how fast it is still moving ('{tab.lbl_sim_status.text()}')")
ok(tab.lbl_result.text() == "" and tab.lbl_result.isHidden(), "and the checks wait until it is at rest: no line about them, no grey line saying they wait")
sim_before = tab.sim
t0 = time.time()
ok(tab.settle_clicked(sync=True) and tab.sim.settled and tab.sim is sim_before, f"Settle now runs it at full speed until it stops ({tab.sim.frames_run} steps, {time.time() - t0:.1f} s)")
z_run = float(tab.sim.poses()[0][:, 2].min())
ok(z_run < z_float - 4.0 and tab.sim.settled, f"hanging under gravity it is lower than in Float ({z_float:.1f} -> {z_run:.1f} mm)")
ok(tab.sim.check()["ok"], "and every joint is still hooked, with the checks passing")
shot(tab, "03_live_run")
# gravity and damping
edit(tab, "g", "0")
ok(tab.p["sim"]["g"] == 0.0 and tab.sim.user_g == 0.0, "a gravity of 0 in Run: no pull")
edit(tab, "g", "-1")
ok(tab.p["sim"]["g"] == 0.0 and "0 or more" in tab.msg.text() and tab.ed_g.text() == "0", "a negative gravity is refused and the field goes back")
edit(tab, "damping", "abc")
ok(tab.p["sim"]["damping"] == 1.5 and "0 or more" in tab.msg.text(), "damping that is not a number is refused")
edit(tab, "damping", "3")
ok(tab.p["sim"]["damping"] == 3.0 and tab.sim.damping == 3.0, "damping 3")
edit(tab, "damping", "1.5")
edit(tab, "g", "1")
# Float again: the speed is taken out of it
seg_click(tab.seg_sim, "run")
tab.sim.world.V[:] = 5.0
seg_click(tab.seg_sim, "float")
ok(tab.sim.mode == "float" and not np.any(tab.sim.world.V), "back to Float: the links are stopped")
# gravity can point another way (an older project may have one): the live chain takes it
seg_click(tab.seg_sim, "run")
zc = float(tab.sim.poses()[0][:, 2].mean())
tab.p["gravity"] = [0.0, 0.0, 1.0]
tab.changed(view=False)
steps(tab, 240)
ok(float(tab.sim.poses()[0][:, 2].mean()) > zc + 3.0, f"a project that says gravity is up: the chain is pulled up ({zc:.1f} -> {float(tab.sim.poses()[0][:, 2].mean()):.1f} mm)")
tab.p["gravity"] = [0.0, 0.0, -1.0]
tab.changed(view=False)
seg_click(tab.seg_sim, "float")

# the contacts reach the live chain at once
tab.set_step("scene")
tab.set_step("chain")
seg_click(tab.seg_sim, "run")
sim_same = tab.sim
tab.set_step("scene")
tab.chk_floor.setChecked(True)
edit(tab, "floor_z", "-20")
ok(tab.sim is sim_same, "a floor is given to the chain that is there (it does not start again)")
tab.set_step("chain")
tab.settle_clicked(sync=True)
zmin = float(tab.sim.poses()[0][:, 2].min())
ok(zmin >= -20.0 - 3.0 and zmin < -15.0, f"it rests on the floor at z = -20 (lowest link at {zmin:.1f} mm, the wire is 4 mm)")
tab.set_step("scene")
tab.chk_floor.setChecked(False)
tab.set_step("chain")
# a path edit starts the chain again, from the path
seg_click(tab.seg_sim, "float")
tab.tbl_path.item(1, 3).setText("-60")
ok(tab.sim is not sim_same and tab.sim.mode == "float" and tab.sim.n == tab.n_links(), "a change of the path starts the live chain again, from the new path")
tab.tbl_path.item(1, 3).setText("-45")

# ---- lock at any time
seg_click(tab.seg_sim, "run")
steps(tab, 40)
X_at, speed_at = tab.sim.poses()[0].copy(), tab.sim.speed
v_ok = tab.sim.check()["ok"]
ASK["asked"], ASK["answer"] = 0, QMessageBox.StandardButton.Yes
ok(not tab.sim.settled and speed_at > 2.0, f"(the chain is still moving: {speed_at:.1f} mm/s)")
tab.btn_lock.click()
settle()
lk = tab.p["lock"]
ok(lk is not None and lk["settled"] is False and abs(lk["speed"] - speed_at) < 0.1 and len(lk["links"]) == n, "Lock this position locks the chain while it is still moving: it takes the position it is in")
ok(ASK["asked"] == (0 if v_ok else 1), f"and it does not ask about the chain not being settled (asked {ASK['asked']} times; the checks were {'fine' if v_ok else 'not fine'})")
ok(np.allclose([k["pos"] for k in lk["links"]], X_at, atol=1e-3), "the links are where they were the moment the button was pressed")
ok(lock_text(tab).startswith("Locked while still moving (") and f"{lk['speed']:.1f} mm/s" in lock_text(tab) and mark_of(tab, "output") == "check" and "Locked while still moving" in tab.ribbon.button("output").toolTip(), f"the lock says so, in the tooltip of the green Output step ('{lock_text(tab)}')")
ok(tab.sim is None and tab.shown_locked() and tab.poses()[2] == "locked" and tab.lbl_sim_status.text() == "Locked" and not tab.drag_ok(), "the simulation stops: the locked links are shown, and cannot be dragged")
ok(not any(w.isEnabled() for w in (tab.seg_sim, tab.ed_g, tab.ed_damp, tab.btn_settle, tab.btn_lock)) and tab.btn_unlock.isEnabled(), "Mode, Gravity, Damping, Settle now and Lock go grey; Unlock is on")
ok(tab.lock_now() is False and "Unlock" in tab.msg.text(), "Lock again says to Unlock first")
# the lock goes out of date
tab.tbl_path.item(0, 1).setText("-95")
ok("out of date" in lock_text(tab) and "path" in lock_text(tab) and "since it was locked" in lock_text(tab) and mark_of(tab, "output") == "warn" and "out of date" in tab.ribbon.button("output").toolTip(), f"a change of the path: the Output step is yellow and says '{lock_text(tab)}'")
ok(tab.shown_locked() and tab.output_assembly()[0] is not None, "the old position is still shown, and the output still has it")
tab.tbl_path.item(0, 1).setText("-90")
ok("out of date" not in lock_text(tab) and mark_of(tab, "output") == "check", "the change undone: up to date again, green")
tab.unlock_clicked()
ok(tab.p["lock"] is None and lock_text(tab) == "Not locked: lock it when it looks right." and mark_of(tab, "output") is None and tab.sim is not None and all(w.isEnabled() for w in (tab.seg_sim, tab.ed_g, tab.ed_damp, tab.btn_settle, tab.btn_lock)) and not tab.btn_unlock.isEnabled(),
   "Unlock: the chain moves again and the controls come back")
ok(float(np.abs(tab.sim.poses()[0] - X_at).max()) < 1.5, f"from the position it was locked in ({float(np.abs(tab.sim.poses()[0] - X_at).max()):.2f} mm off)")
# at rest: a plain lock
tab.settle_clicked(sync=True)
ok(tab.lock_now() and tab.p["lock"]["settled"] is True and lock_text(tab) == f"Locked: {n} links in place.", f"locked at rest: '{lock_text(tab)}'")
tab.unlock_clicked()
# a chain with problems asks before it is locked
tab.p["pins"][1]["point"] = [400.0, 0.0, 0.0]
tab.changed(view=False)
steps(tab, 240)
bad = tab.sim.check()
ok(not bad["ok"] and bad["problems"], f"a pin the chain cannot reach: the checks find it ({bad['problems'][:1]})")
ASK["asked"], ASK["answer"] = 0, QMessageBox.StandardButton.No
tab.lock_clicked()
ok(ASK["asked"] == 1 and tab.p["lock"] is None, "Lock asks, and 'No' keeps the chain unlocked")
ASK["answer"] = QMessageBox.StandardButton.Yes
tab.lock_clicked()
ok(tab.p["lock"] is not None and not tab.p["lock"]["check"]["ok"], "'Yes' locks it anyway")
tab.unlock_clicked()
tab.p["pins"][1]["point"] = None
tab.changed(view=False)
ok(tab.lock_now(force=True) and tab.unlock_clicked() is None, "(lock and unlock by script)")

# ------------------------------------------------------------------------------------------------------------------------------------ dragging links: what the tab does with a drag
small_chain(tab, sag=True)
tab.set_step("chain")
steps(tab, 180)
n = tab.n_links()
mid = n // 2
ok(tab.drag_ok(), "a live chain on the Chain step can be dragged")
pins0 = json.loads(json.dumps(tab.p["pins"]))
# a free link: taken, the chain follows
got = tab.link_drag_begin(mid, "move")
c0 = got[0].copy()
ok(got is not None and got[2] is None and abs(np.linalg.norm(got[1]) - 1) < 1e-9 and tab.sel_link == mid and tab.sim.dragging and tab.drag0["hold"] == "free" and tab.drag0["grab"],
   "a free link is taken by its centre (a move has no flat side), picked, and held by the world")
tab.link_drag_apply(c0 + np.array([0.0, 0.0, 30.0]), got[1], None)
steps(tab, 90)
c1 = tab.sim.poses()[0][mid].copy()
ok(c1[2] > c0[2] + 12.0 and not tab.sim.settled, f"the chain follows the mouse: the link goes up with it ({c0[2]:.1f} -> {c1[2]:.1f} mm) and the chain is not at rest")
ok(tab.sim.check()["apart"] == 0 if "apart" in tab.sim.check() else True, "and no joint comes apart")
tab.link_drag_end(commit=True)
ok(tab.drag0 is None and not tab.sim.dragging and tab.p["pins"] == pins0 and tab.sel_link == mid, "let go: the link is free again, nothing was held, and it stays the picked one")
steps(tab, 120)
ok(float(tab.sim.poses()[0][mid][2]) < c1[2] - 3.0 or tab.sim.settled, "and the chain falls back (or is at rest)")
tab.link_drag_end(commit=True)

# a pin: its point goes with the mouse
tab.pick_link(0)
P0 = np.array(cc.pins_mm(tab.p, n)[0]["P"], float)
got = tab.link_drag_begin(0, "move")
ok(tab.drag0["hold"] == "pin" and not tab.drag0["grab"], "a pinned link: the pin is what moves")
d = np.array([0.0, 14.0, 9.0])
tab.link_drag_apply(got[0] + d, got[1], None)
P1 = np.array(cc.pins_mm(tab.p, n)[0]["P"], float)
ok(np.allclose(P1 - P0, d, atol=1e-2), f"the point the pin holds moves by what the mouse moved ({np.round(P1 - P0, 3)})")
tab.link_drag_end(commit=False)
ok(tab.p["pins"] == pins0 and np.allclose(cc.pins_mm(tab.p, n)[0]["P"], P0), "Esc: the pin is back where it was")
ok("cancelled" in tab.said, f"and it says so ('{tab.said}')")
got = tab.link_drag_begin(0, "move")
tab.link_drag_apply(got[0] + d, got[1], None)
tab.link_drag_end(commit=True)
ok(np.allclose(np.array(cc.pins_mm(tab.p, n)[0]["P"]) - P0, d, atol=1e-2) and tab.is_dirty(), "let go: it stays there, and the project has changed")
steps(tab, 60)
tab.p["pins"] = json.loads(json.dumps(pins0))
tab.changed(view=False)

# a pin turned: the link turns about the pin, nothing is kept
tab.pick_link(0)
got = tab.link_drag_begin(0, "rotate")
ok(tab.drag0["pin_turn"] and got[2] is not None and not tab.drag0["made_lock"] and 0 not in tab.sim._temp, "turning a pinned link: it turns about its pin while the button is down")
Rz = cd.rotation([0, 0, 1], np.radians(35))
tab.link_drag_apply(got[0], Rz @ got[1], Rz @ got[2])
ok(0 in tab.sim._temp and tab.sim.world.is_lock[0] and tab.p["pins"] == pins0, "it is held in the new direction for as long as the button is down, and the pin is as it was")
tab.link_drag_end(commit=True)
ok(0 not in tab.sim._temp and not tab.sim.world.is_lock[0] and tab.p["pins"] == pins0, "let go: the pin lets it go (the pin never became a lock)")

# a free link turned: it becomes a lock where it is; Esc gives it back
tab.pick_link(mid)
got = tab.link_drag_begin(mid, "rotate")
r = tab.pin_at(mid)
ok(r >= 0 and tab.p["pins"][r]["hold"] == "lock" and tab.drag0["made_lock"] and got[2] is not None and tab.tbl_pins.rowCount() == 3, "a free link turned becomes a lock where it is, and is in the table")
d0 = np.array(tab.p["pins"][r]["dir"], float)
tab.link_drag_apply(got[0], Rz @ got[1], Rz @ got[2])
ok(np.allclose(tab.p["pins"][r]["dir"], Rz @ d0, atol=1e-4) and abs(float(np.dot(tab.p["pins"][r]["dir"], tab.p["pins"][r]["axis"]))) < 1e-4, "turned 35 degrees about the vertical: the lock's direction and flat side turn with it")
Rl = np.column_stack([tab.p["pins"][r]["dir"], np.cross(tab.p["pins"][r]["axis"], tab.p["pins"][r]["dir"]), tab.p["pins"][r]["axis"]])
ok(np.allclose([float(e.text()) for e in tab.ed_turn], pm.matrix_euler(Rl), atol=0.01), f"and the Turn fields show it ({[e.text() for e in tab.ed_turn]})")
steps(tab, 30)
q_live = tab.sim.world.lock_quat[mid].copy()
ok(abs(abs(float(q_live @ sm.quat_from_dir_axis(tab.p["pins"][r]["dir"], tab.p["pins"][r]["axis"]))) - 1.0) < 1e-4, "the live chain's lock turned with it")
tab.link_drag_end(commit=False)
ok(tab.p["pins"] == pins0 and tab.pin_at(mid) == -1 and not tab.sim.world.is_lock[mid], "Esc: it is free again, as it was")
got = tab.link_drag_begin(mid, "rotate")
tab.link_drag_apply(got[0], Rz @ got[1], Rz @ got[2])
tab.link_drag_end(commit=True)
r = tab.pin_at(mid)
ok(r >= 0 and tab.p["pins"][r]["hold"] == "lock" and tab.sim.world.is_lock[mid], "let go: it stays a lock (to give it back: Free in the Held links)")

# a lock moved and turned
c_l = tab.frame_of(mid)[0].copy()
got = tab.link_drag_begin(mid, "move")
ok(tab.drag0["hold"] == "lock" and not tab.drag0["grab"], "a locked link is moved by its lock")
tab.link_drag_apply(got[0] + np.array([5.0, 3.0, 20.0]), got[1], None)
q = tab.p["pins"][tab.pin_at(mid)]
ok(np.allclose(q["point"], got[0] + [5, 3, 20], atol=1e-2) and np.allclose(tab.sim.world.lock_pos[mid], q["point"], atol=1e-2) and tab.ed_pl[2].text() != "", "the lock goes where the mouse takes it, in the project and in the live chain, and the Place fields follow")
tab.link_drag_end(commit=False)
ok(np.allclose(tab.p["pins"][tab.pin_at(mid)]["point"], c_l, atol=1e-2), "Esc puts it back")
tab.link_drag_end(commit=False)
ok(tab.drag0 is None, "(an end with no drag does nothing)")

# the lock stays movable when the chain is stretched tight (the chain pulled to its full reach does not seize up)
small_chain(tab)
tab.set_step("chain")
steps(tab, 60)
n = tab.n_links()
for j, sgn in ((2, -1), (n - 3, 1)):
    tab.pick_link(j)
    seg_click(tab.seg_hold, "lock")
steps(tab, 60)
ok(tab.sim.world.is_lock[2] and tab.sim.world.is_lock[n - 3], "two locks on a straight chain")
tab.pick_link(2)
got = tab.link_drag_begin(2, "move")
tab.link_drag_apply(got[0] + np.array([-400.0, 0.0, 0.0]), got[1], None)
steps(tab, 90)
tab.link_drag_end(commit=True)
p_far = np.array(tab.p["pins"][tab.pin_at(2)]["point"], float)
ok(np.linalg.norm(p_far - tab.sim.poses()[0][2]) < 3.0 and p_far[0] > -250 and tab.sim.check().get("apart", 0) == 0, f"a lock pulled far out of reach stays where the chain stopped it, not where the mouse went ({np.round(p_far, 1)})")
x_at = tab.sim.poses()[0].copy()
tab.pick_link(n - 3)
got = tab.link_drag_begin(n - 3, "move")
tab.link_drag_apply(got[0] + np.array([0.0, 0.0, 25.0]), got[1], None)
steps(tab, 30)
tab.link_drag_end(commit=True)
q2 = tab.p["pins"][tab.pin_at(n - 3)]
ok(q2["point"][2] > got[0][2] + 10.0 and np.allclose(tab.sim.world.lock_pos[n - 3], q2["point"], atol=3.0), f"and the other lock can still be moved when the chain is at its tightest ({q2['point'][2] - got[0][2]:.1f} of 25 mm)")

# ------------------------------------------------------------------------------------------------------------------------------------ the view: the link under the pixel, and the real mouse hook
import chain_view as cv
small_chain(tab, sag=True)
tab.set_step("chain")
steps(tab, 240)
tab.refresh_view(fit=True)
settle()
view = tab.view
ed = view.ed()
ok(ed is not None and view.nav is not None and getattr(view.nav, "cube", None) is not None, "the view has what turns pixels into rays, the part window's navigation and its view cube")
pl_cam = view.plotter.camera
pl_cam.position = (0.0, -420.0, 160.0)
pl_cam.focal_point = (0.0, 0.0, -25.0)
pl_cam.up = (0.0, 0.0, 1.0)
tab.refresh_view()
settle()
xs = tab.link_centres()
scr = ed.to_screen(xs)
mid = tab.n_links() // 2
ok(view.link_at(*scr[mid]) == mid and view.link_at(*(scr[mid] + [2, -3])) == mid and view.link_at(*scr[1]) == 1, "link_at finds the link whose centre is under the pixel (or a few pixels off), whichever link it is")
ok(view.link_at(scr[mid][0] + 400, scr[mid][1] + 400) is None, "and none far from any")
view.mode = "path"
ok(not view.can_drag(), "a drag waits while a click is being waited for")
view.mode = None
tab.set_step("scene")
ok(not view.can_drag(), "and outside the Chain step")
tab.set_step("chain")
ok(view.can_drag(), "on the Chain step with nothing armed it drags")


def mouse(kind, wx, wy, btn, buttons):
    return QMouseEvent(kind, QPointF(wx, wy), Qt.MouseButton(btn) if btn else Qt.MouseButton.NoButton, buttons, Qt.KeyboardModifier.NoModifier)


def to_widget(obj, px, py):
    r = obj.devicePixelRatioF()
    return px / r, obj.height() - 1 - py / r


def key(kind, k):
    return QKeyEvent(kind, k, Qt.KeyboardModifier.NoModifier)


hook, pw = view.drag_hook, view.plotter
L, R = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
PR, MV, RL = QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease
NO = Qt.MouseButton.NoButton
kx0, ky0 = scr[mid]
pins_free = json.loads(json.dumps(tab.p["pins"]))
wx, wy = to_widget(pw, kx0, ky0)
hook.eventFilter(pw, mouse(PR, wx, wy, L, L))
hook.eventFilter(pw, mouse(MV, wx + 2, wy, 0, L))
ok(view.drag is None, "a press that has not moved far is not a drag yet")
took = hook.eventFilter(pw, mouse(MV, wx + 30, wy - 20, 0, L))
ok(view.drag is not None and view.drag.kind == "move" and took is True and "Move freely" in tab.said and "hold X, Y or Z to lock to an axis" in tab.said, f"a left-drag on a link starts a move and takes the mouse ('{tab.said}')")
ok(tab.sel_link == mid and tab.drag0 is not None and tab.drag0["grab"], "the link is the picked one and the world holds it")
hook.eventFilter(pw, mouse(MV, wx + 60, wy - 40, 0, L))
steps(tab, 30)
hook.eventFilter(pw, mouse(RL, wx + 60, wy - 40, L, NO))
ok(view.drag is None and tab.drag0 is None and not tab.sim.dragging and tab.p["pins"] == pins_free, "let go: the drag is over, the link is free again")
ok(tab.said == tab.IDLE_HINT, f"and the status text is the idle hint ('{tab.said}')")
# with X held
j = mid
kx1, ky1 = ed.to_screen(tab.link_centres()[j])[0]
wx, wy = to_widget(pw, kx1, ky1)
hook.eventFilter(pw, key(QEvent.Type.KeyPress, Qt.Key.Key_X))
hook.eventFilter(pw, mouse(PR, wx, wy, L, L))
hook.eventFilter(pw, mouse(MV, wx + 20, wy, 0, L))
ok(view.drag is not None and view.drag.lock == 0 and "Move along X" in tab.said, f"with X held before the drag the move keeps to X ('{tab.said}')")
hook.eventFilter(pw, mouse(MV, wx + 60, wy - 15, 0, L))
hook.eventFilter(pw, key(QEvent.Type.KeyRelease, Qt.Key.Key_X))
ok(hook.held == [] and ("Move freely" in tab.said), "the lock goes when the key does, and the text goes back")
hook.eventFilter(pw, key(QEvent.Type.KeyPress, Qt.Key.Key_Escape))
hook.eventFilter(pw, mouse(RL, wx + 60, wy - 15, L, NO))
ok(view.drag is None and tab.drag0 is None and "cancelled" in tab.said, "Esc during a drag stops it")
# right-drag on a free link
scr = ed.to_screen(tab.link_centres())
wx, wy = to_widget(pw, *scr[mid])
hook.eventFilter(pw, mouse(PR, wx, wy, R, R))
hook.eventFilter(pw, mouse(MV, wx + 30, wy, 0, R))
hook.eventFilter(pw, mouse(MV, wx + 60, wy + 20, 0, R))
ok(view.drag is not None and view.drag.kind == "rotate" and "Rotate freely" in tab.said and "now a lock" in tab.said and tab.pin_at(mid) >= 0, f"a right-drag on a free link turns it and says it is now a lock ('{tab.said}')")
hook.eventFilter(pw, key(QEvent.Type.KeyPress, Qt.Key.Key_Escape))
hook.eventFilter(pw, mouse(RL, wx + 60, wy + 20, R, NO))
ok(view.drag is None and tab.p["pins"] == pins_free and tab.pin_at(mid) == -1, "Esc: it is free again")
# with Y held: a rotation about Y
d_pre = np.array(tab.frame_of(mid)[1], float)
hook.eventFilter(pw, key(QEvent.Type.KeyPress, Qt.Key.Key_Y))
hook.eventFilter(pw, mouse(PR, wx, wy, R, R))
hook.eventFilter(pw, mouse(MV, wx + 30, wy, 0, R))
hook.eventFilter(pw, mouse(MV, wx + 60, wy + 25, 0, R))
ok(view.drag is not None and "Rotate about Y" in tab.said, f"holding Y: the turn is about Y ('{tab.said}')")
hook.eventFilter(pw, mouse(RL, wx + 60, wy + 25, R, NO))
hook.eventFilter(pw, key(QEvent.Type.KeyRelease, Qt.Key.Key_Y))
r = tab.pin_at(mid)
ok(r >= 0 and tab.p["pins"][r]["hold"] == "lock" and tab.sim.world.is_lock[mid], "let go: the link is a lock")
dd = np.array(tab.p["pins"][r]["dir"], float)
ok(abs(dd[1] - d_pre[1]) < 1e-3 and not np.allclose(dd, d_pre, atol=1e-2), f"a turn about Y keeps the direction's Y component and turns the rest ({np.round(d_pre, 3)} -> {np.round(dd, 3)})")
# right-drag on a lock rotates it freely
d_before = list(tab.p["pins"][r]["dir"])
scr = ed.to_screen(tab.link_centres())
wx, wy = to_widget(pw, *scr[mid])
hook.eventFilter(pw, mouse(PR, wx, wy, R, R))
hook.eventFilter(pw, mouse(MV, wx + 30, wy, 0, R))
hook.eventFilter(pw, mouse(MV, wx + 70, wy + 25, 0, R))
ok(view.drag is not None and view.drag.kind == "rotate" and "Rotate freely" in tab.said and "now a lock" not in tab.said, "a right-drag on a locked link rotates it")
hook.eventFilter(pw, mouse(RL, wx + 70, wy + 25, R, NO))
ok(view.drag is None and not np.allclose(tab.p["pins"][tab.pin_at(mid)]["dir"], d_before, atol=1e-3), "and the lock gets a direction of its own")
# Esc after a left-drag of the lock
before_cancel = json.loads(json.dumps(tab.p["pins"]))
scr = ed.to_screen(tab.link_centres())
wx, wy = to_widget(pw, *scr[mid])
hook.eventFilter(pw, mouse(PR, wx, wy, L, L))
hook.eventFilter(pw, mouse(MV, wx + 40, wy + 10, 0, L))
ok(view.drag is not None and tab.drag0["hold"] == "lock", "a left-drag on a lock moves the lock")
hook.eventFilter(pw, key(QEvent.Type.KeyPress, Qt.Key.Key_Escape))
hook.eventFilter(pw, mouse(RL, wx + 40, wy + 10, L, NO))
ok(view.drag is None and tab.p["pins"] == before_cancel, "Esc during the drag puts the lock back")
# a drag away from every link is the view's
far = to_widget(pw, scr[mid][0] + 330, scr[mid][1] + 200)
hook.eventFilter(pw, mouse(PR, far[0], far[1], L, L))
took = hook.eventFilter(pw, mouse(MV, far[0] + 30, far[1], 0, L))
ok(view.drag is None and took is False, "a drag that starts away from every link is left to the view")
hook.eventFilter(pw, mouse(RL, far[0] + 30, far[1], L, NO))
# a plain click picks
scr = ed.to_screen(tab.link_centres())
wx, wy = to_widget(pw, *scr[3])
hook.eventFilter(pw, mouse(PR, wx, wy, L, L))
hook.eventFilter(pw, mouse(RL, wx, wy, L, NO))
ok(tab.sel_link == 3 and view.drag is None and not tab.box_sel.isHidden(), "a plain click on a link picks it")
# the cube: a press on it is the cube's, not a drag
cube = view.nav.cube
cx, cy = (cube.box[0] + cube.box[2]) / 2, (cube.box[1] + cube.box[3]) / 2
wx, wy = to_widget(pw, cx, cy)
ok(cube.hit(cx, cy) is not None, "(the view cube is at the top right: its centre is a hit)")
sel_before = tab.sel_link
took = hook.eventFilter(pw, mouse(PR, wx, wy, L, L))
took2 = hook.eventFilter(pw, mouse(MV, wx + 40, wy, 0, L))
ok(took is False and took2 is False and view.drag is None and hook.press is None, "a press on the view cube does not start a drag")
hook.eventFilter(pw, mouse(RL, wx + 40, wy, L, NO))
ok(hook.kind_for(L) == "move" and hook.kind_for(R) == "rotate", "as in the assembly: left moves, right turns")
# a drag when the chain is locked does nothing
tab.settle_clicked(sync=True)
tab.lock_now(force=True)
scr = ed.to_screen(tab.link_centres())
wx, wy = to_widget(pw, *scr[mid])
hook.eventFilter(pw, mouse(PR, wx, wy, L, L))
took = hook.eventFilter(pw, mouse(MV, wx + 40, wy, 0, L))
ok(not view.can_drag() and took is False and view.drag is None, "a locked chain cannot be dragged")
hook.eventFilter(pw, mouse(RL, wx + 40, wy, L, NO))
tab.unlock_clicked()
ok(view.can_drag(), "and Unlock lets it be dragged again")

# ------------------------------------------------------------------------------------------------------------------------------------ what the view draws
dp = cv.dashed_poly(np.array([[0, 0, 0], [100, 0, 0]], float), 10.0, 5.0)
ok(dp is not None and dp.n_cells >= 6 and abs(float(np.ptp(dp.points[:, 0])) - 100.0) < 11.0, f"the dashed line is cut into dashes ({dp.n_cells} of them)")
ok(cv.dashed_poly(np.zeros((2, 3)), 10, 5) is None, "and a path with no length has none")
Qr = np.array([[0.0, 0.0, 0.0, 1.0], [0.0, 0.0, np.sin(0.4), np.cos(0.4)]])
M = cv.mats_of(Qr)
ok(all(np.allclose(M[i], cp.matrix_from_quat(Qr[i])) for i in range(2)), "mats_of makes the turn matrices of all the links at once, as the physics does one by one")
tab.sel_link = 4
tab.refresh_view()
settle()
ok(tab.last_view_error is None and view.live is not None, f"the view draws the live links, the held links (teal), the red pin dots and the halo of the picked link ({str(tab.last_view_error)[-160:]})")
t0 = time.time()
for _ in range(10):
    tab.after_step(force=True)
ok(tab.last_view_error is None and (time.time() - t0) / 10 < 1.0, f"moving the live links in the picture does not redraw it ({(time.time() - t0) * 100:.0f} ms each)")
shot(tab, "07_view")

# ------------------------------------------------------------------------------------------------------------------------------------ nothing changed: not dirty
small_chain(tab)
tab.dirty = False
edit(tab, "wire", "4")
edit(tab, "friction", "0.5")
ok(not tab.is_dirty(), "a field that was visited and left as it was does not make the window dirty")
edit(tab, "wire", "4.5")
ok(tab.is_dirty(), "and one that changed does")
edit(tab, "wire", "4")
tab.dirty = False
seg_click(tab.seg_sim, "run")
ok(tab.is_dirty(), "the mode of the simulation is part of the project")
seg_click(tab.seg_sim, "float")

# ------------------------------------------------------------------------------------------------------------------------------------ the example: input, contacts, output
tab.load_example(confirm=False)
tab.wait_input()                                                         # (the input is loaded on a thread of its own)
settle()
ok(tab.scene is not None and len(tab.scene.bodies) == 3 and tab.p["source"]["name"] == "Posts and bar" and not tab.box_touch.isHidden(), f"the example has its input ('{tab.p['source']['name']}'), and the Scene lists what it touches and hangs from")
ok(tab.step == "chain" and tab.sim is not None and tab.sim.n == 31 and tab.n_links() == 31, f"and a live chain of 31 links, on the Chain step ({tab.step})")
ok(tab.lst_bodies.count() == 3 and all(tab.lst_bodies.item(i).checkState() == Qt.CheckState.Checked for i in range(3)), "the three parts are listed, all ticked")
# the input is drawn as the assembly window draws it: the part's colour at full opacity, with its edge lines; the "Fade the input" option is off until it is ticked
import view3d as _v3
view.vis["fade"] = False
tab.refresh_view()
settle()
bodies = tab.scene.bodies
look = lambda a: (tuple(round(float(c), 3) for c in a.prop.color.float_rgb), round(float(a.prop.opacity), 3))
ok(len(view.groups) == 3 and all(look(a) == (tuple(round(float(c), 3) for c in _v3.part_rgb()), 1.0) for a, _m in view.groups), f"the input is drawn in the program's part colour at full opacity ({[look(a) for a, _m in view.groups]})")
n_full = len(view.plotter.renderer.actors)
bodies[0].color, bodies[1].opacity = (0.8, 0.1, 0.1), 0.5
tab.refresh_view()
settle()
ok(all(abs(x - y) < 0.01 for x, y in zip(look(view.groups[0][0])[0], (0.8, 0.1, 0.1))) and look(view.groups[0][0])[1] == 1.0 and look(view.groups[1][0])[1] == 0.5, f"a part's own colour and opacity are used ({look(view.groups[0][0])}, {look(view.groups[1][0])})")
view.vis["fade"] = True
tab.refresh_view()
settle()
n_fade = len(view.plotter.renderer.actors)
ok(look(view.groups[0][0])[1] == cv.FADE and abs(look(view.groups[1][0])[1] - 0.5 * cv.FADE) < 1e-3 and n_fade == n_full - 3, f"'Fade the input' draws it faded, without its lines ({look(view.groups[0][0])[1]}, {look(view.groups[1][0])[1]}; {n_full - n_fade} actors fewer)")
view.vis["fade"] = False
tab.p["contacts"]["ignore"] = [bodies[2].id]
tab.refresh_view()
settle()
ok(look(view.groups[2][0])[1] == 0.12, f"a part the chain does not feel is drawn very faint ({look(view.groups[2][0])[1]})")
tab.p["contacts"]["ignore"] = []
bodies[0].color, bodies[1].opacity = None, 1.0
tab.refresh_view()
settle()
ok(not dict((k, d) for k, _l, d, _t in cv.SETTINGS_KEYS)["fade"] == "1", "the fade option is off by default")
tab.set_step("scene")
sim_ex = tab.sim
tab.lst_bodies.item(2).setCheckState(Qt.CheckState.Unchecked)
ok(tab.p["contacts"]["ignore"] == [tab.scene.bodies[2].id] and tab.sim is sim_ex, "unticking the bar puts it on the ignore list (the live chain goes on: it only stops feeling the bar)")
tab.lst_bodies.item(2).setCheckState(Qt.CheckState.Checked)
ok(tab.p["contacts"]["ignore"] == [], "ticking it takes it off")
tab.chk_contact.setChecked(False)
ok(tab.p["contacts"]["assembly"] is False and not tab.lst_bodies.isEnabled(), "'touches the assembly' off: the list is off")
tab.chk_contact.setChecked(True)
tab.chk_floor.setChecked(True)
ok(tab.p["contacts"]["floor"]["on"] and field(tab, "floor_z").isEnabled(), "a floor")
edit(tab, "floor_z", "-300")
ok(tab.p["contacts"]["floor"]["z"] == -300.0, "at z = -300")
edit(tab, "friction", "3")
ok(tab.p["contacts"]["friction"] == 0.5 and "0 to 2" in tab.msg.text(), "a friction outside 0..2 is refused")
edit(tab, "friction", "0.3")
ok(abs(tab.p["contacts"]["friction"] - 0.3) < 1e-9, "friction 0.3")
edit(tab, "friction", "0.5")
tab.chk_floor.setChecked(False)
shot(tab, "04_scene")
tab.set_step("chain")
seg_click(tab.seg_sim, "run")
t = time.time()
ok(tab.settle_clicked(sync=True) and tab.sim.settled, f"the example settles under gravity ({tab.sim.frames_run} steps, {time.time() - t:.1f} s)")
ck = tab.sim.check()
ok(ck["ok"], f"and the checks pass ({ck['problems']})")
ok(float(tab.sim.poses()[0][:, 2].min()) < -150.0, f"it hangs between the posts, below the bar (lowest link at z = {float(tab.sim.poses()[0][:, 2].min()):.0f} mm)")
shot(tab, "05_example_settled")
ok(tab.lock_now(), "locked")
tab.set_step("output")
ok(tab.btn_export.isEnabled() and tab.btn_export.text() == "Export standalone chain..." and mark_of(tab, "output") == "check", "the Output step has one button, Export standalone chain..., on and green once the chain is locked")
dest = os.path.join(T, "ex.gpa")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (dest, ""))
ok(tab.export_chain() is True and os.path.isfile(dest), "Export writes the file that was chosen")
a = am.Assembly.from_json(open(dest).read())
ok(len(a.components) == 31 and all(c["name"].startswith("Link") for c in a.components), f"with the 31 links alone, nothing of the input ({len(a.components)} components)")
Xl = np.array([k["pos"] for k in tab.p["lock"]["links"]])
ok(np.allclose([c["pos"] for c in a.components], Xl, atol=1e-3), "the links are where the lock has them")
# the output the block gives on is made by itself: the input and the locked links
full = am.Assembly.from_json(json.dumps(tab.output_assembly()[0]))
ok(len(full.components) == 34 and len([c for c in full.components if c["name"].startswith("Link")]) == 31 and np.allclose([c["pos"] for c in full.components if c["name"].startswith("Link")], Xl, atol=1e-3),
   f"and the output of the block is the 3 parts of the input and the 31 links ({len(full.components)} components)")
# ---- the reference part (CFG-16): the Hangs from box on the Scene lists the parts of the input and the output holds the links as one chain locked to the one picked
ok(tab.cmb_ref.isEnabled() and tab.cmb_ref.count() == 4 and tab.cmb_ref.currentData() is None and not tab.box_touch.isHidden(), f"the Scene has a Hangs from box: nothing, then the 3 parts of the input ({[tab.cmb_ref.itemText(i) for i in range(tab.cmb_ref.count())]})")
post_i = next(i for i in range(tab.cmb_ref.count()) if tab.cmb_ref.itemText(i) == "Post 1")
tab.cmb_ref.setCurrentIndex(post_i)
tab.cmb_ref.activated.emit(post_i)
ok(tab.p["ref"] and tab.p["ref"]["name"] == "Post 1" and tab.p["ref"]["c"] == tab.cmb_ref.currentData() and tab.is_dirty(), f"picking Post 1 sets the reference in the project: {tab.p['ref']}")
ar = am.Assembly.from_json(json.dumps(tab.output_assembly()[0]))
ok([c["name"] for c in ar.components] == ["Post 1", "Post 2", "Bar", "Chain"] and len([m for m in ar.mates if m["type"] == "lock"]) == 1, f"the block's output has the 31 links as one Chain component with one Lock mate: {[c['name'] for c in ar.components]}")
os.remove(dest)
ok(tab.export_chain() is True and len(am.Assembly.from_json(open(dest).read()).components) == 31, "the standalone export has the 31 links alone whatever the part it hangs from")
tab.cmb_ref.setCurrentIndex(0)
tab.cmb_ref.activated.emit(0)
ok(tab.p["ref"] is None, "Nothing takes the reference away")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
ok(tab.export_chain() is False, "Cancel saves nothing")
shot(tab, "06_output")

# ------------------------------------------------------------------------------------------------------------------------------------ the project folder: saved and opened again
folder = os.path.join(T, "Example one.chain")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (folder, ""))
ok(tab.is_dirty() and tab.save(True) and os.path.isfile(os.path.join(folder, "project.json")) and not tab.is_dirty(), "Save writes the .chain folder and the window is clean")
ok(tab.title() == "Example one", f"the window is titled after the folder ({tab.title()})")
saved = json.load(open(os.path.join(folder, "project.json")))
ok(saved["sim"] == {"mode": "run", "g": 1.0, "damping": 1.5} and saved["lock"]["settled"] is True and "speed" in saved["lock"] and "solve" in saved, "the file has the simulation settings and how settled the lock was")
tab2 = ct.make_tab(None, folder)
tab2.wait_input()
settle()
ok(tab2.p["lock"] is not None and cc.status(tab2.p)[0] == "locked" and tab2.scene is not None and len(tab2.scene.bodies) == 3, "opened again it is locked, with its input")
ok(tab2.poses()[2] == "locked" and np.allclose(tab2.poses()[0], tab.poses()[0], atol=1e-6) and tab2.shown_locked(), "with the same links")
ok(tab2.step == "chain" and tab2.p["sim"]["mode"] == "run", f"and opens on the Chain step, in the mode it was in ({tab2.step})")
ok(tab2.output_assembly()[0] == tab.output_assembly()[0], "and gives the same output")
tab2.unlock_clicked()
ok(tab2.sim is not None and tab2.sim.mode == "run" and float(np.abs(tab2.sim.poses()[0] - tab.poses()[0]).max()) < 1.5, "Unlock on the opened project starts the chain again from the locked position")
ok(ct.make_tab(None, os.path.join(T, "nothing_here")).path is None, "a path that is not a chain project opens an empty window")
# an older project (made before the simulation): it has none of the new keys, and opens with their defaults
old = dict(saved)
for k in ("sim",):
    old.pop(k)
old["lock"] = {kk: vv for kk, vv in saved["lock"].items() if kk not in ("settled", "speed")}
old["path"] = {**old["path"], "mode": "line"}
old["output"] = {"chain_only": True}
older = os.path.join(T, "Older.chain")
shutil.copytree(folder, older)
json.dump(old, open(os.path.join(older, "project.json"), "w"))
tab4 = ct.make_tab(None, older)
tab4.wait_input()
ok(tab4.p["sim"] == {"mode": "float", "g": 1.0, "damping": 1.5} and cc.status(tab4.p)[1].startswith("Locked") and "still moving" not in cc.status(tab4.p)[1], f"an older project gets Float, 1 g and a damping of 1.5, and its lock is a plain lock ('{cc.status(tab4.p)[1]}')")
ok(tab4.p["path"]["mode"] == "spline" and tab4.p["output"]["chain_only"] is False, "an older project with straight pieces opens as a smooth curve, and its block output is the input and the chain")
tab4.shutdown()

# ------------------------------------------------------------------------------------------------------------------------------------ units
ok(unitctl.set_units("US (in, lbf, psi)", persist=False), "(units: inches)")
settle()
tab2.set_step("chain")
ok(abs(float(field(tab2, "wire").text()) - tab2.p["link"]["wire"] / 25.4) < 1e-4 and tab2.lbl_wire_unit.text() == "in", f"the wire is shown in inches ({field(tab2, 'wire').text()} {tab2.lbl_wire_unit.text()})")
w0 = tab2.p["link"]["wire"]
edit(tab2, "wire", "0.5")
ok(abs(tab2.p["link"]["wire"] - 12.7) < 1e-6, f"0.5 in is 12.7 mm inside ({tab2.p['link']['wire']})")
edit(tab2, "wire", repr(w0 / 25.4))
ok(abs(tab2.p["link"]["wire"] - w0) < 1e-4, "and back")
tab2.p["link"]["wire"] = w0
tab2.fill_all()
settle()
p0x = tab2.p["path"]["points"][0][0]
ok(abs(float(tab2.tbl_path.item(0, 1).text()) - p0x / 25.4) < 1e-3 and tab2.tbl_path.horizontalHeaderItem(1).text() == "X (in)", "the points' places are in inches too")
tab2.pick_link(5)
seg_click(tab2.seg_hold, "lock")
ok(abs(float(tab2.ed_pl[0].text()) - tab2.p["pins"][tab2.pin_at(5)]["point"][0] / 25.4) < 1e-3, "and so is the place of a held link")
seg_click(tab2.seg_hold, "free")
ok(unitctl.set_units("Metric (mm, kg, N, s, MPa)", persist=False), "(units: mm again)")
settle()
settle()
ok(abs(float(tab2.tbl_path.item(0, 1).text()) - p0x) < 1e-6, "and back to mm")

# ------------------------------------------------------------------------------------------------------------------------------------ the hook of a Workbench block
class Hook:
    def __init__(self):
        self.got = None
        self.exports = []
        self.dest = os.path.join(T, "hooked.gpa")

    def source(self):
        return self.got

    def export_file(self, start):
        self.exports.append(start)
        return self.dest


tab3 = ct.make_tab()
tab3.resize(1100, 700)
tab3.p["path"] = {"mode": "line", "points": [[-90, 0, 0], [90, 0, 0]]}
tab3.p["link"]["wire"] = 4.0
hk = Hook()
tab3.attach_workbench(hk)
ok(tab3.wb is hk and not hasattr(tab3, "btn_input") and not hasattr(tab3, "btn_new"), "attached to a block: there is no Input... or New project button: the input is what is wired in")
ok(tab3.p["source"] is None and not tab3.refresh_from_wired(), "nothing wired: nothing to read")
hk.got = (cc.example_assembly(), "Posts and bar", "assembly")
got3 = tab3.refresh_from_wired()
tab3.wait_input()
ok(got3 and tab3.scene is not None and len(tab3.scene.bodies) == 3, "a wired assembly is read: the scene has its three bodies")
ok(not tab3.refresh_from_wired(), "read again it is the same: nothing changes")
tab3.sync_sim()
ok(tab3.sim is not None and tab3.settle_clicked(sync=True), "a chain over the wired input settles")
tab3.lock_now(force=True)
hk.got = (cc.example_assembly().replace('"Post 1"', '"Post one"'), "Posts and bar", "assembly")
ok(tab3.refresh_from_wired() and "input assembly" in lock_text(tab3) and "out of date" in lock_text(tab3) and mark_of(tab3, "output") == "warn", f"the wired assembly changed: the lock is out of date, and the Output step is yellow ('{lock_text(tab3)}')")
ok(tab3.export_chain() is True and hk.exports and os.path.isfile(hk.dest), "Export asks the block for the file and writes there")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
ok(tab3.save(True) is False and tab3.path is None, "Save As in a block asks where to put a copy (cancelled here): the block's own chain is untouched")
# ------------------------------------------------------------------------------------------------------------------------------------ the outlines of the steps
small_chain(tab)
tab.set_step("chain")
ok(mark_of(tab, "chain") == "check" and mark_of(tab, "scene") is None, f"a path that is laid with nothing to look at: the Chain step is green, and Scene never has an outline ({mark_of(tab, 'chain')})")
ok(tab.ribbon.button("chain").toolTip().endswith("done: the path is laid"), "and its tooltip says why")
tab.p["path"] = {"mode": "spline", "points": [[0, 0, 0], [30, 0, 0], [30, 30, 0], [0, 30, 0]]}
tab.refresh_all(fit=True)
ok(mark_of(tab, "chain") == "warn" and "start bent" in tab.ribbon.button("chain").toolTip() and "start bent" not in tab.lbl_path.text(), f"links that start bent too far: the Chain step is yellow and its tooltip says so, no orange line in the page ({mark_of(tab, 'chain')})")
small_chain(tab)
tab.p["count"] = {"mode": "fixed", "n": 5}
tab.refresh_all(fit=True)
tab.sync_sim()
tab.settle_clicked(sync=True)
ok(mark_of(tab, "chain") == "warn" and "The checks found a problem" in tab.ribbon.button("chain").toolTip(), f"the checks of the chain found a problem (too few links to reach the pin): yellow, and the tooltip says which ({mark_of(tab, 'chain')})")
small_chain(tab)
ok(mark_of(tab, "chain") == "check", "a chain that is right is green again")
edit(tab, "wid", "16")
ok(mark_of(tab, "chain") == "ask" and "Width" in tab.ribbon.button("chain").toolTip(), f"a link that cannot be made is a real error: red, and the tooltip says why ({mark_of(tab, 'chain')})")
edit(tab, "wid", "")
ok(mark_of(tab, "chain") == "check", "and green when it is right again")
tab.p["path"] = {"mode": "spline", "points": [[0, 0, 0], [12, 0, 0], [12, 6, 0], [0, 6, 0], [0, 0, 0]]}
ok(tab.chain_mark()[0] == "ask" and "key links" in tab.chain_mark()[1], f"a path that cannot be laid with this chain (more points than links) is red, too ({tab.chain_mark()[1][:60]})")
tab.p["path"]["points"] = []
tab.refresh_all()
ok(mark_of(tab, "chain") is None and mark_of(tab, "scene") is None and mark_of(tab, "output") is None, "nothing laid: no outline on any step, and none red")

for t_ in (tab, tab2, tab3):
    t_.shutdown()
    t_.deleteLater()
settle()
shutil.rmtree(T, ignore_errors=True)
print("\nFAILED: " + str(len(FAILS)) + "\n  " + "\n  ".join(FAILS) if FAILS else "\nall ok")
print("OK chain tab" if not FAILS else "FAIL chain tab")
sys.exit(1 if FAILS else 0)
