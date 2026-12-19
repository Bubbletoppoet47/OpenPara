"""The Chain Generator window (addons_src/chain/chain_tab.py, chain_view.py): the ribbon (Input, Chain, Solve, Output) and the panel of each step; the Chain step as one page - the link and
what it says about the chain, the path as a table of points (and clicks in the view) with the number of links, the held links (pins and locks) - and the links picked, moved and turned in the
view; the input and what the chain touches, solving on a thread of its own with a progress bar and Cancel, locking and the lock going out of date, the output assembly saved as a file,
the project folder saved and opened again, the units, and the hook of a Workbench block.
The 3D view cannot be drawn without OpenGL (offscreen), so a click in it is made by calling view_picked(); set OPARA_SHOTS=<folder> to have a picture of every step written there.
python test_chain_tab.py"""
import faulthandler
import json
import os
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

import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QFileDialog, QLineEdit, QMessageBox, QPushButton, QTableWidgetItem

app = QApplication([])
MSGS = []
ASK = {"answer": QMessageBox.StandardButton.Yes}
QMessageBox.question = staticmethod(lambda *a, **k: ASK["answer"])
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
import asm_model as am
import chain_core as cc
import chain_tab as ct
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


def wait_job(tab, limit=120):
    t = time.time()
    while tab.job is not None and time.time() - t < limit:
        app.processEvents()
        time.sleep(0.02)
    settle()
    return tab.job is None


def shot(tab, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        tab.resize(1280, 800)
        settle()
        tab.grab().save(os.path.join(SHOTS, name + ".png"))


def small_chain(tab):
    """A free chain: a straight path of 180 mm with a 4 mm wire, pinned at both ends (14 links)."""
    tab.p = cc.new_project("Small")
    tab.reset_state()
    tab.p["path"] = {"mode": "line", "points": [[-90, 0, 0], [90, 0, 0]]}
    tab.p["link"]["wire"] = 4.0
    tab.load_scene()
    tab.refresh_all(fit=True)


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
ok(tab.ribbon.keys() == ["input", "chain", "solve", "output"], f"the ribbon has the four steps in order ({tab.ribbon.keys()})")
ok(tab.step == "input" and tab.stack.current_key() == "input" and tab.ribbon.current() == "input", "it opens on Input")
ok(tab.view.plotter is not None, "the 3D view started")
ok("No input assembly" in tab.lbl_input.text() and "Not locked" in tab.lbl_lock.text(), f"it says there is no input and no lock ('{tab.lbl_input.text()[:40]}', '{tab.lbl_lock.text()}')")
ok(not tab.btn_lock.isEnabled() and not tab.btn_unlock.isEnabled() and not tab.btn_save_asm.isEnabled(), "Lock, Unlock and Save assembly wait for a solved chain")
ok(tab.title() == "Chain" and not tab.is_dirty(), "a new window is titled Chain and is not dirty")
for k in tab.ribbon.keys():
    tab.set_step(k)
    settle()
    ok(tab.stack.current_key() == k and tab.pages[k].isVisible(), f"the {k} step shows its panel")
    shot(tab, "00_" + k)
tab.set_step("input")

# ------------------------------------------------------------------------------------------------------------------------------------ the Chain step: one page with the link, the path and the held links
tab.set_step("chain")
ok([f.btn.text() for f in (tab.fold_link, tab.fold_path, tab.fold_held)] == ["Link", "Path", "Held links"] and all(f.is_open() for f in (tab.fold_link, tab.fold_path, tab.fold_held)),
   "the page has three parts, Link, Path and Held links, all open")
ok(not any(hasattr(tab, a) for a in ("btn_tool_move", "btn_tool_rotate", "btn_key_auto", "btn_pick_key", "btn_pick_pin", "btn_pick_dir", "seg_khold", "ed_k", "box_key", "btn_clear_pt")),
   "and none of the old controls: no Drag to move or rotate, no heading, tilt, roll or pull of a path point, no Back to automatic, no picking of a pin or a direction")
ok(tab.tbl_path.rowCount() == 0 and "at least two" in tab.lbl_path.text(), f"an empty path says what it needs ('{tab.lbl_path.text()}')")
ok([tab.tbl_path.horizontalHeaderItem(c).text() for c in range(4)] == ["Point", "X (mm)", "Y (mm)", "Z (mm)"], "the path is a table of points: Point, X, Y, Z")
ok(tab.box_sel.isHidden() and "Click a link" in tab.lbl_sel.text(), f"no link is picked ('{tab.lbl_sel.text()}')")
tab.add_point()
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
seg_click(tab.seg_mode, "line")
ok(tab.p["path"]["mode"] == "line", "Straight pieces")
seg_click(tab.seg_mode, "spline")
ok(tab.p["path"]["mode"] == "spline", "Smooth curve")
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
tab.set_step("solve")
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
ok("Taut spacing 17.5 mm" in tab.lbl_link.text() and "bend up to 27 degrees" in tab.lbl_link.text(), f"the link says its taut spacing and how far two links bend ('{tab.lbl_link.text()}')")
ok(tab.ed_len.text() == "" and tab.ed_wid.text() == "" and tab.ed_len.placeholderText() == "22.5 mm" and tab.ed_wid.placeholderText() == "12.5 mm", f"Length and Width wait empty with the style's own numbers shown ({tab.ed_len.placeholderText()}, {tab.ed_wid.placeholderText()})")
ok(not any(e.property("key") in ("inner_len", "inner_wid", "radius", "bend") for e in tab.findChildren(QLineEdit)) and "bend" not in tab.p["link"], "no field for the opening, the radius or a bend limit: they come from the shape of the link")
ok(tab.preview.lk is not None and abs(tab.preview.lk["li"] - 17.5) < 1e-9, "the picture of the link has this link")
img = tab.preview.grab().toImage()
inked = sum(1 for x in range(0, img.width(), 3) for y in range(0, img.height(), 3) if img.pixelColor(x, y).red() < 200)
ok(inked > 60, f"and it draws three links ({inked} marked points)")
n0 = cc.link_count(tab.p)
tab.cmb_style.setCurrentIndex(tab.cmb_style.findData("long"))
ok(tab.p["link"]["style"] == "long" and cc.link_count(tab.p) < n0, f"a long link: fewer links along the same path ({n0} -> {cc.link_count(tab.p)})")
tab.cmb_style.setCurrentIndex(tab.cmb_style.findData("standard"))
edit(tab, "wire", "4")
ok(tab.p["link"]["wire"] == 4.0 and "Taut spacing 14 mm" in tab.lbl_link.text() and tab.ed_len.placeholderText() == "18 mm", f"the wire is 4 mm: taut spacing 14, Length 18 ({tab.lbl_link.text()})")
edit(tab, "wire", "-3")
ok(tab.p["link"]["wire"] == 4.0 and "usable" in tab.msg.text() and field(tab, "wire").text() == "4", "a negative wire is refused and the field goes back")
ok(tab.cmb_style.currentText() == "Standard link", "no number of its own: the style is just the style")
edit(tab, "len", "24")
ok(tab.p["link"]["len"] == 24.0 and "Taut spacing 20 mm" in tab.lbl_link.text(), f"a Length of its own: the spacing follows ({tab.lbl_link.text()})")
ok(tab.cmb_style.currentText() == "Custom (from Standard link)", f"and the style says Custom ('{tab.cmb_style.currentText()}')")
edit(tab, "wire", "5")
ok(tab.p["link"]["len"] == 24.0 and "Taut spacing 19 mm" in tab.lbl_link.text(), f"a new wire keeps the Length of the centre wire ({tab.lbl_link.text()})")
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
seg_click(tab.seg_count, "fixed")
ok(tab.p["count"] == {"mode": "fixed", "n": n_fit} and field(tab, "n").isEnabled(), "A number: it starts at the number of links the chain has, so nothing changes")
edit(tab, "n", "21")
ok(tab.p["count"]["n"] == 21 and tab.n_links() == 21 and tab.lbl_spacing.text().startswith("21 links,"), f"21 links ({tab.lbl_spacing.text()})")
edit(tab, "n", "5")
ok(tab.p["count"]["n"] == lo and "fewest" in tab.msg.text() and field(tab, "n").text() == str(lo), f"fewer than reach would leave gaps: it goes to the fewest, {lo} ('{tab.msg.text()}')")
edit(tab, "n", "100")
ok(tab.p["count"]["n"] == hi and "most" in tab.msg.text(), f"more than fit would crowd the links: it goes to the most, {hi} ('{tab.msg.text()}')")
edit(tab, "n", "2")
ok(tab.p["count"]["n"] == hi and "whole number" in tab.msg.text(), "2 is not a number of links")
edit(tab, "n", "14")
tab.tbl_path.item(1, 1).setText("130")
lo2, hi2 = cc.count_bounds(tab.p)
ok(lo2 > 14 and tab.p["count"]["n"] == lo2 and "fewest" in tab.msg.text(), f"a longer path: the number goes up to the fewest that reach ({lo2})")
tab.tbl_path.item(1, 1).setText("90")
seg_click(tab.seg_count, "fit")
ok(tab.p["count"]["mode"] == "fit" and not field(tab, "n").isEnabled(), "As many as fit again")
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
ok(tab.sel_link == 10 and not tab.box_sel.isHidden() and tab.lbl_sel.text() == "Link 11 of 29", f"picking a link: its box ('{tab.lbl_sel.text()}')")
ok(tab.seg_hold.group.checkedButton().property("value") == "free" and not any(e.isEnabled() for e in tab.ed_pl) and tab.row_turn.isHidden(), "it is Free: its place is shown, and not to be typed; no direction")
seg_click(tab.seg_hold, "pin")
r = tab.pin_at(10)
q = tab.p["pins"][r]
c10 = cc.path_layout(tab.p)["x0"][10]
hs = tab.half_straight()
ok(q["link"] == 10 and q.get("hold") is None and q["side"] == "start" and np.allclose(q["centre"], c10, atol=1e-2) and abs(np.linalg.norm(np.array(q["point"]) - c10) - hs) < 0.05, f"Pin: link 11 is held by the end toward the start, half a straight part from its centre ({q})")
ok(t.rowCount() == 3 and [t.item(i, 0).text() for i in range(3)] == ["1", "11", "29"] and t.item(1, 1).text() == "Pin" and t.currentRow() == 1, "it is in the table, in order, and picked there")
ok(tab.lbl_end.text().startswith("Pinned end: toward the start.") and "other end" in tab.lbl_end.text() and tab.row_turn.isHidden(), f"the box says which end ('{tab.lbl_end.text()[:60]}')")
tab.set_pin_side(r, 1)
q = tab.p["pins"][r]
ok(q["side"] == "end" and abs(np.linalg.norm(np.array(q["point"]) - c10) - hs) < 0.05 and np.dot(np.array(q["point"]) - c10, tab.frame_of(10)[1]) > 0 and "toward the end" in tab.lbl_end.text(), "the other end: the pin goes to the loop on the other side of the link")
seg_click(tab.seg_hold, "lock")
q = tab.p["pins"][tab.pin_at(10)]
ok(q["hold"] == "lock" and np.allclose(q["point"], q["centre"]) and np.allclose(q["point"], c10, atol=1e-2) and abs(np.linalg.norm(q["dir"]) - 1) < 1e-4 and abs(float(np.dot(q["dir"], q["axis"]))) < 1e-4,
   f"Lock: the link where it is, with its direction and its flat side ({q['point']})")
ok(not tab.row_turn.isHidden() and field(tab, "turn_r").text() != "", "a lock shows Heading, Tilt and Roll")
hd0, tl0 = cc.dir_to_ht(q["dir"])
ok(abs(float(field(tab, "turn_h").text()) - hd0) < 0.05 and abs(float(field(tab, "turn_t").text()) - tl0) < 0.05, f"filled from its direction ({hd0:.1f}, {tl0:.1f})")
edit(tab, "turn_h", "30")
edit(tab, "turn_t", "10")
q = tab.p["pins"][tab.pin_at(10)]
hd, tl = cc.dir_to_ht(q["dir"])
ok(abs(hd - 30) < 1e-3 and abs(tl - 10) < 1e-3 and abs(float(np.dot(q["dir"], q["axis"]))) < 1e-4 and float(np.dot(q["dir"], tab.frame_of(10)[1])) > 0, f"a Heading of 30 and a Tilt of 10 turn the lock (the flat side stays square to it; it still runs along the chain) ({hd:.1f}, {tl:.1f})")
edit(tab, "turn_r", "45")
q = tab.p["pins"][tab.pin_at(10)]
fd = cc.ht_to_dir(*cc.dir_to_ht(q["dir"]))
ok(abs(cc.roll_for(fd, q["axis"]) - 45) < 1e-3, "a Roll of 45")
edit(tab, "turn_t", "95")
ok("between -89 and 89" in tab.msg.text() and abs(cc.dir_to_ht(tab.p["pins"][tab.pin_at(10)]["dir"])[1] - 10) < 1e-3, "a tilt of 95 is refused")
ok(cc.held_links(tab.p, 29) == {0: "pin", 10: "lock", 28: "pin"}, f"the links the chain holds: {cc.held_links(tab.p, 29)}")
# a place typed over: the link goes there and the path goes through it
npts = len(tab.p["path"]["points"])
want = np.array(q["point"], float) + np.array([0.0, 12.0, 15.0])
edit(tab, "pl_y", f"{want[1]:.3f}")
edit(tab, "pl_z", f"{want[2]:.3f}")
q = tab.p["pins"][tab.pin_at(10)]
lay2 = cc.path_layout(tab.p)
ok(np.allclose(q["point"], want, atol=1e-3) and len(tab.p["path"]["points"]) == npts + 1 and np.allclose(lay2["x0"][10], want, atol=1e-2),
   f"the lock goes to the new place and the path gets a point there, so the chain is laid through it ({np.round(lay2['x0'][10], 2)})")
ok(tab.ghost is not None, "and the path before stays dashed")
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


# ------------------------------------------------------------------------------------------------------------------------------------ the Chain step: dragging links in the view (as components are dragged)
# the tab: a drag works on the picked link and is cancelled with Esc
tab.set_step("chain")
tab.p["path"] = {"mode": "spline", "points": [[-260, 0, 45], [-150, 0, -112], [0, 0, -203], [150, 0, -112], [260, 0, 45]]}
tab.p["link"] = {"style": "standard", "wire": 8.0, "len": 36.0, "wid": 20.0}
tab.p["pins"] = [{"link": "start", "point": None, "axis": None}, {"link": "end", "point": None, "axis": None}]
tab.p["count"] = {"mode": "fit", "n": 30}
tab.ghost = None
tab.sel_link = None
tab.fill_all()
before_pts = json.loads(json.dumps(tab.p["path"]["points"]))
got = tab.link_drag_begin(10, "move")
ok(got is not None and np.allclose(got[0], cc.path_layout(tab.p)["x0"][10]) and abs(np.linalg.norm(got[1]) - 1) < 1e-9 and got[2] is None and tab.sel_link == 10, "a drag takes the link's centre and its direction (no flat side: it is not locked), and picks it")
ok(tab.ghost is not None and len(tab.ghost) > 10, "and keeps the path as it was, to draw it dashed")
tab.link_drag_apply(got[0] + np.array([5.0, 0.0, 12.0]), got[1], None)
ok(len(tab.p["path"]["points"]) == 6 and tab.p["path"]["points"][2] == [round(float(v), 3) for v in got[0] + np.array([5.0, 0.0, 12.0])],
   f"a free link taken somewhere: the path gets a point there, between the points before and after it ({tab.p['path']['points'][2]})")
tab.link_drag_apply(got[0] + np.array([8.0, 0.0, 20.0]), got[1], None)
ok(len(tab.p["path"]["points"]) == 6 and tab.p["path"]["points"][2] == [round(float(v), 3) for v in got[0] + np.array([8.0, 0.0, 20.0])], "taken on further: the same point goes with it, no more are made")
tab.link_drag_end(commit=False)
ok(tab.p["path"]["points"] == before_pts and tab.ghost is None and "cancelled" in tab.msg.text() and tab.sel_link == 10, "Esc: the path is as it was, and the dashed path is gone")
got = tab.link_drag_begin(7, "move")
tab.link_drag_apply(got[0] + np.array([5.0, 0.0, 12.0]), got[1], None)
tab.link_drag_end(commit=True)
ok(len(tab.p["path"]["points"]) == 5 and tab.p["path"]["points"][1] == [-145.0, 0.0, -100.0] and tab.ghost is not None, "a link that is on a path point takes that point with it, and the dashed path stays")
ok(tab.tbl_path.item(1, 1).text() in ("-145", "-145.0"), "the table shows it")
tab.pick_link(3)
ok(tab.ghost is None, "picking another link forgets the dashed path")
tab.p["path"]["points"][1] = [-150, 0, -112]
pins_before = json.loads(json.dumps(tab.p["pins"]))
got = tab.link_drag_begin(3, "rotate")
r3 = tab.pin_at(3)
ok(got is not None and got[2] is not None and r3 >= 0 and tab.p["pins"][r3].get("hold") == "lock" and tab.drag0["made_lock"], "a free link turns too: it becomes a lock where it is, and gets its flat side")
d3 = np.array(tab.p["pins"][r3]["dir"], float)
R40 = cd.rotation([0, 0, 1], np.radians(40))
tab.link_drag_apply(got[0], R40 @ got[1], R40 @ got[2])
fr3 = tab.frame_of(3)
ok(np.allclose(tab.p["pins"][r3]["dir"], R40 @ d3, atol=1e-4) and abs(float(np.dot(tab.p["pins"][r3]["dir"], d3))) < 0.999, "turned 40 degrees about the vertical: the lock's direction turns with it")
ok(abs(float(np.dot(fr3[1], tab.p["pins"][r3]["dir"])) - 1.0) < 1e-4 and abs(float(np.dot(fr3[1], fr3[2]))) < 1e-9, f"and the link in the layout, as the view draws it, faces that way (dot {float(np.dot(fr3[1], tab.p['pins'][r3]['dir'])):.5f})")
ok(tab.tbl_pins.rowCount() == len(pins_before) + 1, "and the held links table shows the new lock")
tab.link_drag_end(commit=False)
ok(tab.p["pins"] == pins_before and tab.drag0 is None, "Esc: the link is free again, as it was")
tab.pick_link(14)
seg_click(tab.seg_hold, "pin")
pins_pin = json.loads(json.dumps(tab.p["pins"]))
got = tab.link_drag_begin(14, "rotate")
rp = tab.pin_at(14)
ok(got is not None and tab.p["pins"][rp].get("hold") != "lock" and not tab.drag0["made_lock"] and tab.drag0["pin_turn"], "a pinned link turns without becoming a lock: it stays a pin")
Rp = cd.rotation([0, 0, 1], np.radians(50))
ax0 = tab.p["pins"][rp].get("axis")
tab.link_drag_apply(got[0], Rp @ got[1], Rp @ got[2])
axn = np.array(tab.p["pins"][rp]["axis"], float)
ok(abs(np.linalg.norm(axn) - 1) < 1e-4 and abs(float(axn @ got[1])) < 1e-3 and "dir" not in tab.p["pins"][rp] and tab.p["pins"][rp].get("hold") != "lock", "its peg is aimed square to the way the link runs, and the pin holds no direction")
ok(abs(float(np.dot(tab.frame_of(14)[2], axn)) - 1.0) < 1e-3, "and the link in the layout faces its flat side that way")
tab.link_drag_end(commit=True)
ok(tab.p["pins"][rp].get("hold") != "lock", "released: still a pin")
tab.p["pins"] = json.loads(json.dumps(pins_pin))
tab.refill()
got = tab.link_drag_begin(14, "rotate")
tab.link_drag_apply(got[0], Rp @ got[1], Rp @ got[2])
tab.link_drag_end(commit=False)
ok(tab.p["pins"] == pins_pin and tab.drag0 is None, "Esc in the middle of a turn: it is the pin it was")
seg_click(tab.seg_hold, "lock")
got = tab.link_drag_begin(14, "rotate")
ok(got[2] is not None and abs(float(got[2] @ got[1])) < 1e-9, "a locked link also gets its flat side")
q = tab.p["pins"][tab.pin_at(14)]
d0 = np.array(q["dir"], float)
tab.link_drag_apply(got[0], cd.rotation([0, 0, 1], np.radians(35)) @ got[1], cd.rotation([0, 0, 1], np.radians(35)) @ got[2])
ok(abs(float(np.dot(q["dir"], d0)) - np.cos(np.radians(35))) < 1e-3 and abs(float(np.dot(q["dir"], q["axis"]))) < 1e-4, "turned 35 degrees about the vertical: the lock's direction and flat side turn with it")
ok(abs(cc.dir_to_ht(q["dir"])[0] - cc.dir_to_ht(d0)[0]) > 30, f"and its Heading shows it ({field(tab, 'turn_h').text()})")
tab.link_drag_end(commit=False)
ok(np.allclose(tab.p["pins"][tab.pin_at(14)]["dir"], d0), "cancelled: back as it was")
# a pin or a lock that is moved takes the path with it: the layout puts the link where it was put
got = tab.link_drag_begin(14, "move")
tab.link_drag_apply(got[0] + np.array([0.0, 20.0, 10.0]), got[1], None)
tab.link_drag_end(commit=True)
q = tab.p["pins"][tab.pin_at(14)]
ok(np.allclose(q["point"], got[0] + np.array([0.0, 20.0, 10.0]), atol=1e-2) and np.allclose(cc.path_layout(tab.p)["x0"][14], q["point"], atol=1e-2), "a locked link that is moved: its place, and the chain through it, are where it was put")
# a pin on a link that is between two path points: it is moved, a point is made there, and the layout keeps the link on it
tab.pick_link(20)
seg_click(tab.seg_hold, "pin")
npt = len(tab.p["path"]["points"])
got = tab.link_drag_begin(20, "move")
tab.link_drag_apply(got[0] + np.array([0.0, -25.0, 5.0]), got[1], None)
tab.link_drag_end(commit=True)
r20 = tab.pin_at(tab.sel_link)
q = tab.p["pins"][r20]
ok(len(tab.p["path"]["points"]) == npt + 1 and tab.sel_link == 20 and np.allclose(cc.path_layout(tab.p)["x0"][20], q["centre"], atol=1e-2), f"a pin that is moved: a point is made where it went, and link 21 stays on it ({q['centre']})")
ok(abs(np.linalg.norm(np.array(q["point"]) - q["centre"]) - tab.half_straight()) < 0.05, "the pin is still at the end of the link")
tab.pick_link(0)
seg_click(tab.seg_hold, "free")
tab.pick_link(0)
seg_click(tab.seg_hold, "pin")

# the number of links is fixed: the chain stops at full reach
tab.p["path"] = {"mode": "line", "points": [[-90, 0, 0], [90, 0, 0]]}
tab.p["link"] = {"style": "standard", "wire": 4.0, "len": "", "wid": ""}
tab.p["pins"] = [{"link": "start", "point": None, "axis": None}, {"link": "end", "point": None, "axis": None}]
tab.p["count"] = {"mode": "fit", "n": 30}
tab.fill_all()
seg_click(tab.seg_count, "fixed")
edit(tab, "n", "18")
nf = tab.p["count"]["n"]
lo, hi = cc.count_bounds(tab.p)
ok(nf == 18 and lo < nf < hi, f"(a chain of {nf} links on a path that takes from {lo} to {hi})")
tab.pick_link(nf - 1)
before_pts = json.loads(json.dumps(tab.p["path"]["points"]))
got = tab.link_drag_begin(nf - 1, "move")
tab.link_drag_apply(got[0] + np.array([4.0, 0.0, 0.0]), got[1], None)
ok(tab.lbl_reach.text() == "" and tab.p["path"]["points"][-1][0] == got[0][0] + 4.0, f"a little further is allowed ({tab.p['path']['points'][-1]})")
tab.link_drag_apply(got[0] + np.array([400.0, 0.0, 0.0]), got[1], None)
ok("full reach" in tab.lbl_reach.text() and f"{nf} links" in tab.lbl_reach.text() and tab.p["path"]["points"][-1][0] == got[0][0] + 4.0, f"far beyond it the chain stops: '{tab.lbl_reach.text()}'")
tab.link_drag_apply(got[0] + np.array([6.0, 0.0, 0.0]), got[1], None)
ok(tab.lbl_reach.text() == "" and tab.p["path"]["points"][-1][0] == got[0][0] + 6.0, "and the stop goes when the mouse comes back within reach")
tab.link_drag_end(commit=False)
ok(tab.p["path"]["points"] == before_pts and tab.lbl_reach.text() == "", "cancelled")
seg_click(tab.seg_count, "fit")


# the view: the link under the pixel, and the real mouse hook
tab.p["path"] = {"mode": "spline", "points": [[-260, 0, 45], [-150, 0, -112], [0, 0, -203], [150, 0, -112], [260, 0, 45]]}
tab.p["link"] = {"style": "standard", "wire": 8.0, "len": 36.0, "wid": 20.0}
tab.p["pins"] = [{"link": "start", "point": None, "axis": None}, {"link": "end", "point": None, "axis": None}]
tab.p["count"] = {"mode": "fit", "n": 30}
tab.ghost = None
tab.sel_link = None
tab.set_step("chain")
tab.fill_all()
view = tab.view
ed = view.ed()
ok(ed is not None, "the view has what turns pixels into rays")
view.plotter.camera.position = (300.0, -700.0, 400.0)
view.plotter.camera.focal_point = (0.0, 0.0, -80.0)
view.plotter.camera.up = (0.0, 0.0, 1.0)
tab.refresh_view()
settle()
xs = tab.link_centres()
scr = ed.to_screen(xs)
ok(view.link_at(*scr[10]) == 10 and view.link_at(*(scr[10] + [3, -4])) == 10 and view.link_at(*scr[0]) == 0, "link_at finds the link whose centre is under the pixel (or a few pixels off), whichever link it is")
ok(view.link_at(scr[10][0] + 400, scr[10][1] + 400) is None, "and none far from any")
view.mode = "path"
ok(not view.can_drag(), "a drag waits while a click is being waited for")
view.mode = None
tab.set_step("input")
ok(not view.can_drag(), "and outside the Chain step")
tab.set_step("chain")
ok(view.can_drag(), "on the Chain step with nothing armed it drags")


def mouse(kind, wx, wy, btn, buttons):
    return QMouseEvent(kind, QPointF(wx, wy), Qt.MouseButton(btn) if btn else Qt.MouseButton.NoButton, buttons, Qt.KeyboardModifier.NoModifier)


def to_widget(obj, px, py):
    r = obj.devicePixelRatioF()
    return px / r, obj.height() - 1 - py / r


hook, pw = view.drag_hook, view.plotter
L, R = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
kx0, ky0 = scr[10]
n_before = len(tab.p["path"]["points"])
wx, wy = to_widget(pw, kx0, ky0)
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, wx, wy, L, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 2, wy, 0, L))
ok(view.drag is None, "a press that has not moved far is not a drag yet")
took = hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 30, wy - 20, 0, L))
ok(view.drag is not None and view.drag.kind == "move" and took is True and "Move freely" in tab.msg.text(), f"a left-drag on a link starts a move and takes the mouse ('{tab.msg.text()}')")
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 60, wy - 40, 0, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, wx + 60, wy - 40, L, Qt.MouseButton.NoButton))
pts_now = tab.p["path"]["points"]
ok(view.drag is None and len(pts_now) == n_before + 1 and np.allclose(ed.to_screen(pts_now[2])[0], [kx0 + 60, ky0 + 40], atol=3.0), f"let go: the path goes through where the mouse took the link ({pts_now[2]})")
ok(tab.ghost is not None and tab.drag0 is None and tab.sel_link is not None and np.linalg.norm(tab.link_centres()[tab.sel_link] - np.array(pts_now[2])) < 1e-6, "the path before stays dashed, the drag is over, and the link at the new place is the picked one")
j = tab.sel_link
hook.eventFilter(pw, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_X, Qt.KeyboardModifier.NoModifier))
p_after = list(tab.p["path"]["points"][2])
kx1, ky1 = ed.to_screen(p_after)[0]
wx, wy = to_widget(pw, kx1, ky1)
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, wx, wy, L, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 40, wy, 0, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 80, wy - 10, 0, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, wx + 80, wy - 10, L, Qt.MouseButton.NoButton))
p_x = tab.p["path"]["points"][2]
ok(len(tab.p["path"]["points"]) == n_before + 1 and p_x[1] == p_after[1] and p_x[2] == p_after[2] and p_x[0] != p_after[0], f"with X held the move slides along X only, and the same point goes ({p_after} -> {p_x})")
hook.eventFilter(pw, QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_X, Qt.KeyboardModifier.NoModifier))
ok(hook.held == [], "and the lock goes when the key does")
kx2, ky2 = ed.to_screen(p_x)[0]
wx, wy = to_widget(pw, kx2, ky2)
pins_free = json.loads(json.dumps(tab.p["pins"]))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, wx, wy, R, R))
took = hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 30, wy, 0, R))
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 60, wy + 20, 0, R))
ok(view.drag is not None and view.drag.kind == "rotate" and "now a lock" in tab.msg.text(), "a right-drag on a free link turns it and says it is now a lock")
hook.eventFilter(pw, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, wx + 60, wy + 20, R, Qt.MouseButton.NoButton))
ok(view.drag is None and tab.p["pins"] == pins_free, "Esc: it is free again")
seg_click(tab.seg_hold, "lock")
pin14 = tab.p["pins"][tab.pin_at(tab.sel_link)]
d_before = list(pin14["dir"])
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, wx, wy, R, R))
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 30, wy, 0, R))
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 70, wy + 25, 0, R))
ok(view.drag is not None and view.drag.kind == "rotate" and "Rotate freely" in tab.msg.text(), "a right-drag on a locked link rotates it")
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, wx + 70, wy + 25, R, Qt.MouseButton.NoButton))
ok(view.drag is None and not np.allclose(pin14["dir"], d_before, atol=1e-3), f"and the lock gets a direction of its own ({np.round(pin14['dir'], 3)})")
before_cancel = json.loads(json.dumps([tab.p["path"], tab.p["pins"]]))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, wx, wy, L, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 40, wy + 10, 0, L))
hook.eventFilter(pw, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, wx + 40, wy + 10, L, Qt.MouseButton.NoButton))
ok(view.drag is None and json.loads(json.dumps([tab.p["path"], tab.p["pins"]])) == before_cancel, "Esc during a drag puts everything back")
far = to_widget(pw, scr[10][0] + 300, scr[10][1] + 300)
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, far[0], far[1], L, L))
took = hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, far[0] + 30, far[1], 0, L))
ok(view.drag is None and took is False, "a drag that starts away from every link is left to the view")
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, far[0] + 30, far[1], L, Qt.MouseButton.NoButton))
scr = ed.to_screen(tab.link_centres())
wx, wy = to_widget(pw, *scr[3])
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, wx, wy, L, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, wx, wy, L, Qt.MouseButton.NoButton))
ok(tab.sel_link == 3 and tab.ghost is None, "a plain click on a link picks it")
# a pin: the click near the loop at the other end pins that end
tab.pick_link(24)
seg_click(tab.seg_hold, "pin")
r24 = tab.pin_at(24)
ok(tab.p["pins"][r24]["side"] == "end", "(a pin on link 25, in the second half of the chain, goes by the end toward the end)")
c24, d24 = tab.link_frame(24)
spot = ed.to_screen(c24 - d24 * 0.3 * 36.0)[0]
wx, wy = to_widget(pw, *spot)
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, wx, wy, L, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, wx, wy, L, Qt.MouseButton.NoButton))
q = tab.p["pins"][tab.pin_at(24)]
ok(q["side"] == "start" and np.dot(np.array(q["point"]) - c24, d24) < 0 and "toward the start" in tab.lbl_end.text(), f"a click near the loop at the other end of the picked pin: the pin goes there ('{tab.lbl_end.text()[:40]}')")
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, wx, wy, L, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, wx, wy, L, Qt.MouseButton.NoButton))
ok(tab.p["pins"][tab.pin_at(24)]["side"] == "start", "and a click on the loop that is pinned leaves it")
ok(hook.kind_for(L) == "move" and hook.kind_for(R) == "rotate", "as in the assembly: left moves, right turns")

# what the view draws: the dashed path before, the red links, the teal held links, the halo of the picked link
dp = cv.dashed_poly(np.array([[0, 0, 0], [100, 0, 0]], float), 10.0, 5.0)
ok(dp is not None and dp.n_cells >= 6 and abs(float(np.ptp(dp.points[:, 0])) - 100.0) < 11.0, f"the dashed line is cut into dashes ({dp.n_cells} of them)")
ok(cv.dashed_poly(np.zeros((2, 3)), 10, 5) is None, "and a path with no length has none")
tab.p["path"] = {"mode": "spline", "points": [[-260, 0, 45], [-150, 0, -112], [0, 0, -203], [150, 0, -112], [260, 0, 45]]}
tab.p["pins"] = [{"link": "start", "point": None, "axis": None}, {"link": "end", "point": None, "axis": None}]
tab.ghost = None
tab.fill_all()
lay = cc.path_layout(tab.p)
hi = cc.bend_limits(cc.link_params(tab.p))[1]
ok(not (cc.joint_bends(lay["x0"]) > hi).any(), "an automatic path bends no link too much")
cc.set_key(tab.p, 1, turn=[82.0, 0.0])
lay = cc.path_layout(tab.p)
bad_links = np.nonzero(cc.joint_bends(lay["x0"]) > hi)[0]
ok(len(bad_links) >= 1, f"a path point turned 82 degrees makes links that bend more than any two can ({list(bad_links)}), and the view draws those red")
tab.fill_all()
ok("start" in tab.lbl_path.text() and "bent more" in tab.lbl_path.text(), f"and one line says so ('{tab.lbl_path.text()[:70]}')")
tab.ghost = np.array(cc.path_polyline(tab.p))
tab.sel_link = 10
tab.fill_all()
tab.refresh_view()
settle()
ok(tab.last_view_error is None, f"the view draws the dashed path, the red links, the held links and the halo ({str(tab.last_view_error)[-200:]})")
cc.reset_key(tab.p, 1)
tab.ghost = None
tab.sel_link = None
tab.p["link"] = {"style": "standard", "wire": 5.0, "len": "", "wid": ""}
tab.fill_all()
tab.p["path"] = {"mode": "line", "points": [[-90, 0, 0], [90, 0, 0]]}
tab.p["link"]["wire"] = 4.0
tab.fill_all()


# ------------------------------------------------------------------------------------------------------------------------------------ nothing changed: not dirty
tab.dirty = False
edit(tab, "wire", "4")
edit(tab, "friction", "0.5")
ok(not tab.is_dirty(), "a field that was visited and left as it was does not make the window dirty")
edit(tab, "wire", "4.5")
ok(tab.is_dirty(), "and one that changed does")
edit(tab, "wire", "4")

# ------------------------------------------------------------------------------------------------------------------------------------ Solve on its own thread
small_chain(tab)
tab.set_step("solve")
ok("Not solved" in tab.lbl_result.text() and tab.btn_solve.isEnabled() and not tab.btn_cancel.isEnabled(), "before the first solve: 'Not solved yet', Solve is on, Cancel is off")
tab.start_solve()
ok(tab.job is not None and not tab.btn_solve.isEnabled() and tab.btn_cancel.isEnabled(), "Solve starts the job: Solve is off, Cancel is on")
ok(wait_job(tab), "it finishes")
ok(tab.fresh_result() is not None and tab.fresh_result()["check"]["ok"] and "checks pass" in tab.lbl_result.text(), f"the result is in and the checks pass ({tab.msg.text()})")
ok(tab.btn_lock.isEnabled() and tab.btn_solve.isEnabled() and not tab.btn_cancel.isEnabled() and tab.bar.value() == 100, "Lock is on, the bar is full")
ok(len(tab.shown_links()) == 14 and not tab.shown_locked(), "the view has the 14 links, not as a lock")
ok(tab.view.plotter is not None and tab.last_view_error is None, f"the view drew them ({(tab.last_view_error or '')[-120:]})")
shot(tab, "03_solved")
# the free orientation (experimental): a choice in the Solve step, with its smoothing
ok(tab.seg_orient.group.checkedButton().property("value") == "alt" and not tab.ed_alpha.isEnabled() and "free" not in tab.p["solve"], "the links alternate by default and the smoothing waits")
sig_alt = cc.signature(tab.p)
tab.seg_orient.group.buttons()[1].click()
settle()
ok(tab.p["solve"].get("free") is True and tab.ed_alpha.isEnabled() and cc.signature(tab.p) != sig_alt and tab.is_dirty(), "Free (experimental): it is in the project, the smoothing is on, and a lock would go out of date")
edit(tab, "alpha", "0.001")
ok(abs(tab.p["solve"]["alpha"] - 0.02) < 1e-9, f"a smoothing of 0.001 is held at the least, 0.02 ({tab.p['solve']['alpha']})")
edit(tab, "alpha", "5")
ok(abs(tab.p["solve"]["alpha"] - 1.0) < 1e-9, "and at the most, 1")
edit(tab, "alpha", "0.4")
ok(abs(tab.p["solve"]["alpha"] - 0.4) < 1e-9 and cc.prepare(tab.p)["S"].get("free") is True, "a smoothing of 0.4 goes to the job")
tab.start_solve()
ok(wait_job(tab) and tab.fresh_result() is not None, f"it solves with the free orientation ({tab.lbl_result.text()[:90]})")
tab.seg_orient.group.buttons()[0].click()
settle()
ok("free" not in tab.p["solve"] and cc.signature(tab.p) == sig_alt and tab.fresh_result() is None, "back to Alternating: the free result is not used for it")
tab.start_solve()
ok(wait_job(tab) and tab.fresh_result() is not None and tab.fresh_result()["check"]["ok"], "and it solves as before")
# Lock
tab.lock_clicked()
ok(tab.p["lock"] is not None and "Locked" in tab.lbl_lock.text() and tab.shown_locked() and len(tab.shown_links()) == 14, f"Lock keeps the position ({tab.lbl_lock.text()})")
ok(tab.fresh_result() is None and not tab.btn_lock.isEnabled() and tab.btn_unlock.isEnabled(), "the result is shown as the lock now; Unlock is on")
# the lock goes out of date
tab.set_step("chain")
tab.tbl_path.item(0, 1).setText("-95")
ok("out of date" in tab.lbl_lock.text() and "path" in tab.lbl_lock.text(), f"a change of the path: '{tab.lbl_lock.text()}'")
ok(tab.shown_locked(), "the old position is still shown (as a lock)")
out, errs = tab.output_assembly()
ok(out is not None, "and the output still has it")
tab.tbl_path.item(0, 1).setText("-90")
ok("out of date" not in tab.lbl_lock.text(), "the change undone: up to date again")
# a result that is out of date is not used
r = tab.solve_now()
ok(r is not None and tab.fresh_result() is r, "solve_now (the synchronous one the tests use) gives the result")
tab.p["link"]["wire"] = 4.2
tab.update_readouts()
ok(tab.fresh_result() is None and "out of date" in tab.lbl_result.text() and not tab.btn_lock.isEnabled(), "a change after Solve: the result is out of date and cannot be locked")
tab.p["link"]["wire"] = 4.0
tab.update_readouts()
ok(tab.fresh_result() is r, "back as it was, it is the result again")
tab.unlock_clicked()
ok(tab.p["lock"] is None and "Not locked" in tab.lbl_lock.text() and tab.shown_links() == r["links"], "Unlock forgets the position (the last result is shown again)")
# changed while it is solving
tab.start_solve()
tab.p["link"]["wire"] = 4.3
wait_job(tab)
ok(tab.fresh_result() is None and "changed while it was solving" in tab.msg.text(), f"a change while it solves: the result is not used ('{tab.msg.text()}')")
tab.p["link"]["wire"] = 4.0
# a chain with problems
tab.result, tab.result_sig = None, None
ok(tab.lock_now() is False and "Solve the chain first" in tab.msg.text(), "Lock with no result says to solve first")
tab.p["path"]["points"] = [[0, 0, 0]]
ok(tab.start_solve() is None and tab.job is None and "Not ready" in tab.msg.text(), f"Solve with a path of one point says what is missing ('{tab.msg.text()[:60]}')")
tab.p["path"] = {"mode": "line", "points": [[-90, 0, 0], [90, 0, 0]]}
# a result with problems asks before it is locked
tab.p["count"] = {"mode": "fixed", "n": 15}
tab.p["pins"] = [{"link": "start", "point": [-90, 0, 0], "axis": None}, {"link": "end", "point": [-30, 0, 0], "axis": None}]      # the chain cannot reach: 15 links over a short span... it folds up
tab.fill_all()
r = tab.solve_now()
bad = r is not None and not r["check"]["ok"]
if bad:
    ASK["answer"] = QMessageBox.StandardButton.No
    tab.lock_clicked()
    ok(tab.p["lock"] is None, "a result with problems is not locked when the answer to the question is No")
    ASK["answer"] = QMessageBox.StandardButton.Yes
    tab.lock_clicked()
    ok(tab.p["lock"] is not None, "and is locked when the answer is Yes (lock anyway)")
    tab.unlock_clicked()
else:
    ok(True, "(the folded chain came out clean here: the question about a result with problems is not asked)")
tab.p["pins"] = [{"link": "start", "point": None, "axis": None}, {"link": "end", "point": None, "axis": None}]
tab.p["count"] = {"mode": "fit", "n": 30}

# Cancel: the example, stopped at once
tab.load_example(confirm=False)
tab.chk_polish.setChecked(False)
tab.set_step("solve")
tab.start_solve()
for _ in range(10):
    app.processEvents()
    time.sleep(0.03)
tab.cancel_solve()
t = time.time()
ok(wait_job(tab, 100), f"Cancel stops the job ({time.time() - t:.1f} s after the click)")
ok(tab.result is not None and "Stopped early" in tab.msg.text(), f"and what it had is the result ('{tab.msg.text()}')")
tab.chk_polish.setChecked(True)

# ------------------------------------------------------------------------------------------------------------------------------------ the example: input, contacts, output
tab.load_example(confirm=False)
tab.wait_input()                                                         # (the input is loaded on a thread of its own)
settle()
ok(tab.scene is not None and len(tab.scene.bodies) == 3 and "Posts and bar" in tab.lbl_input.text(), f"the example has its input ('{tab.lbl_input.text()}')")
ok(tab.lst_bodies.count() == 3 and all(tab.lst_bodies.item(i).checkState() == Qt.CheckState.Checked for i in range(3)), "the three parts are listed, all ticked")
tab.set_step("input")
tab.lst_bodies.item(2).setCheckState(Qt.CheckState.Unchecked)
ok(tab.p["contacts"]["ignore"] == [tab.scene.bodies[2].id], "unticking the bar puts it on the ignore list")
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
shot(tab, "04_input")
tab.set_step("solve")
tab.chk_polish.setChecked(True)
t = time.time()
tab.start_solve()
ok(wait_job(tab, 150) and tab.fresh_result() is not None, f"the example solves on the thread ({time.time() - t:.0f} s)")
ok(tab.fresh_result()["check"]["ok"], f"and the checks pass ({tab.fresh_result()['check']['problems']})")
shot(tab, "05_example_solved")
ok(tab.lock_now(), "locked")
tab.set_step("output")
ok(tab.btn_save_asm.isEnabled() and "input assembly and the chain" in tab.lbl_output.text() and "31 links" in tab.lbl_output.text(), f"the Output step says what it gives ('{tab.lbl_output.text()}')")
dest = os.path.join(T, "ex.gpa")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (dest, ""))
ok(tab.save_assembly() is True and os.path.isfile(dest), "Save assembly writes the file that was chosen")
a = am.Assembly.from_json(open(dest).read())
ok(len(a.components) == 34 and len([c for c in a.components if c["name"].startswith("Link")]) == 31, f"with the 3 parts of the input and the 31 links ({len(a.components)} components)")
tab.chk_only.setChecked(True)
ok("chain alone" in tab.lbl_output.text(), "'the chain alone' changes what it says")
os.remove(dest)
ok(tab.save_assembly() is True and len(am.Assembly.from_json(open(dest).read()).components) == 31, "and what it writes: the 31 links only")
tab.chk_only.setChecked(False)
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
ok(tab.save_assembly() is False, "Cancel saves nothing")
shot(tab, "06_output")

# ------------------------------------------------------------------------------------------------------------------------------------ the project folder: saved and opened again
folder = os.path.join(T, "Example one.chain")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (folder, ""))
ok(tab.is_dirty() and tab.save(True) and os.path.isfile(os.path.join(folder, "project.json")) and not tab.is_dirty(), "Save writes the .chain folder and the window is clean")
ok(tab.title() == "Example one", f"the window is titled after the folder ({tab.title()})")
tab2 = ct.make_tab(None, folder)
tab2.wait_input()
settle()
ok(tab2.p["lock"] is not None and "Locked" in tab2.lbl_lock.text() and tab2.scene is not None and len(tab2.scene.bodies) == 3, "opened again it is locked, with its input")
ok(tab2.shown_links() == tab.shown_links() and tab2.shown_locked(), "with the same links")
ok(tab2.step == "solve", f"and opens on the Solve step ({tab2.step})")
ok(tab2.output_assembly()[0] == tab.output_assembly()[0], "and gives the same output")
ok(ct.make_tab(None, os.path.join(T, "nothing_here")).path is None, "a path that is not a chain project opens an empty window")

# ------------------------------------------------------------------------------------------------------------------------------------ units
ok(unitctl.set_units("US (in, lbf, psi)", persist=False), "(units: inches)")
settle()
tab2.set_step("chain")
ok(abs(float(field(tab2, "wire").text()) - 8.0 / 25.4) < 1e-4 and tab2.lbl_wire_unit.text() == "in", f"the wire is shown in inches ({field(tab2, 'wire').text()} {tab2.lbl_wire_unit.text()})")
edit(tab2, "wire", "0.5")
ok(abs(tab2.p["link"]["wire"] - 12.7) < 1e-6, f"0.5 in is 12.7 mm inside ({tab2.p['link']['wire']})")
edit(tab2, "wire", "0.31496063")
ok(abs(tab2.p["link"]["wire"] - 8.0) < 1e-4, "and back")
tab2.p["link"]["wire"] = 8.0
tab2.fill_all()
settle()
ok(abs(float(tab2.tbl_path.item(0, 1).text()) - (-260 / 25.4)) < 1e-3 and tab2.tbl_path.horizontalHeaderItem(1).text() == "X (in)", "the points' places are in inches too")
ok(unitctl.set_units("Metric (mm, kg, N, s, MPa)", persist=False), "(units: mm again)")
settle()
settle()
ok(abs(float(tab2.tbl_path.item(0, 1).text()) + 260) < 1e-6, "and back to mm")
ok(cc.status(tab2.p)[0] == "locked", "(a change of units does not touch the lock)")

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
tab3.p["path"] = {"mode": "line", "points": [[-90, 0, 0], [90, 0, 0]]}
tab3.p["link"]["wire"] = 4.0
hk = Hook()
tab3.attach_workbench(hk)
ok(tab3.wb is hk and tab3.btn_input.text() == "Import" and tab3.btn_new.isHidden(), "attached to a block: Input... is Import and New project is gone")
ok(tab3.p["source"] is None and not tab3.refresh_from_wired(), "nothing wired: nothing to read")
tab3.input_menu()
ok("Nothing to import" in tab3.msg.text(), f"Import with nothing wired says what to wire ('{tab3.msg.text()[:50]}')")
hk.got = (cc.example_assembly(), "Posts and bar", "assembly")
got3 = tab3.refresh_from_wired()
tab3.wait_input()
ok(got3 and tab3.scene is not None and len(tab3.scene.bodies) == 3, "a wired assembly is read: the scene has its three bodies")
ok(not tab3.refresh_from_wired(), "read again it is the same: nothing changes")
tab3.input_menu()
ok("already the input" in tab3.msg.text(), "Import again says it is already the input")
small = tab3.solve_now()
ok(small is not None, "a chain over the wired input solves")
tab3.lock_now(force=True)
sig_locked = cc.signature(tab3.p)
hk.got = (cc.example_assembly().replace('"Post 1"', '"Post one"'), "Posts and bar", "assembly")
ok(tab3.refresh_from_wired() and "input assembly" in tab3.lbl_lock.text() and "out of date" in tab3.lbl_lock.text(), f"the wired assembly changed: the lock is out of date ('{tab3.lbl_lock.text()}')")
ok(tab3.save_assembly() is True and hk.exports and os.path.isfile(hk.dest), "Save assembly asks the block for the file and writes there")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
ok(tab3.save(True) is False and tab3.path is None, "Save As in a block asks where to put a copy (cancelled here): the block's own chain is untouched")
for t_ in (tab, tab2, tab3):
    t_.deleteLater()
settle()
shutil.rmtree(T, ignore_errors=True)
print("\nFAILED: " + str(len(FAILS)) + "\n  " + "\n  ".join(FAILS) if FAILS else "\nall ok")
print("OK chain tab" if not FAILS else "FAIL chain tab")
sys.exit(1 if FAILS else 0)
