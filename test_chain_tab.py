"""The Chain Generator window (addons_src/chain/chain_tab.py, chain_view.py): the ribbon (Input, Path, Link, Pins, Solve, Output) and the panel of each step, the path as a table and as
clicks in the view, the link's fields and what they say about the chain, the pins, the input and what the chain touches, solving on a thread of its own with a progress bar and Cancel,
locking and the lock going out of date, the output assembly saved as a file, the project folder saved and opened again, the units, and the hook of a Workbench block.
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
ok(tab.ribbon.keys() == ["input", "path", "link", "pins", "solve", "output"], f"the ribbon has the six steps in order ({tab.ribbon.keys()})")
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

# ------------------------------------------------------------------------------------------------------------------------------------ Path
tab.set_step("path")
ok(tab.tbl_path.rowCount() == 0 and "at least two" in tab.lbl_path.text(), f"an empty path says what it needs ('{tab.lbl_path.text()}')")
tab.add_point()
tab.add_point()
ok(tab.tbl_path.rowCount() == 2 and tab.p["path"]["points"][0] == [0.0, 0.0, 0.0] and tab.p["path"]["points"][1][0] > 0, f"Add a point twice: two rows ({tab.p['path']['points']})")
ok(tab.is_dirty(), "and the window is dirty")
tab.tbl_path.item(1, 0).setText("200")
tab.tbl_path.item(1, 2).setText("-10")
ok(tab.p["path"]["points"][1] == [200.0, 0.0, -10.0], f"a cell typed over changes the point ({tab.p['path']['points'][1]})")
tab.tbl_path.item(1, 1).setText("abc")
ok(tab.p["path"]["points"][1][1] == 0.0 and "number" in tab.msg.text() and tab.tbl_path.item(1, 1).text() == "0", "text that is not a number is refused and the cell goes back")
tab.view_picked("path", [100.0, 30.0, -40.0])
ok(len(tab.p["path"]["points"]) == 3 and tab.p["path"]["points"][2] == [100.0, 30.0, -40.0] and tab.tbl_path.rowCount() == 3, "a click in the view (view_picked) adds a point")
tab.tbl_path.selectRow(2)
tab.remove_point()
ok(len(tab.p["path"]["points"]) == 2, "Remove takes the picked point away")
seg_click(tab.seg_mode, "line")
ok(tab.p["path"]["mode"] == "line", "Straight pieces")
seg_click(tab.seg_mode, "spline")
ok(tab.p["path"]["mode"] == "spline", "Smooth curve")
tab.btn_pick_path.click()
settle()
ok(tab.pick == "path" and tab.view.mode == "path", "Add points in the view arms the view")
tab.escape()
ok(tab.pick is None and tab.view.mode is None and not tab.btn_pick_path.isChecked(), "Esc stops picking")
tab.btn_pick_path.click()
tab.set_step("link")
ok(tab.pick is None and tab.view.mode is None, "leaving the step stops picking")
tab.set_step("path")
tab.clear_points()
ok(tab.p["path"]["points"] == [] and tab.tbl_path.rowCount() == 0, "Clear removes them all")

# ------------------------------------------------------------------------------------------------------------------------------------ Link
tab.p["path"] = {"mode": "line", "points": [[-90, 0, 0], [90, 0, 0]]}
tab.fill_all()
tab.set_step("link")
ok("links" in tab.lbl_link.text() and "mm" in tab.lbl_link.text(), f"the link line says what the chain is ('{tab.lbl_link.text()}')")
n0 = cc.link_count(tab.p)
tab.cmb_style.setCurrentIndex(tab.cmb_style.findData("long"))
ok(tab.p["link"]["style"] == "long" and cc.link_count(tab.p) < n0, f"a long link: fewer links along the same path ({n0} -> {cc.link_count(tab.p)})")
tab.cmb_style.setCurrentIndex(tab.cmb_style.findData("standard"))
edit(tab, "wire", "4")
ok(tab.p["link"]["wire"] == 4.0 and "14" in tab.lbl_link.text() and "6" in tab.lbl_link.text(), f"the wire is 4 mm; the opening 14 x 6 ({tab.lbl_link.text()[:60]})")
edit(tab, "wire", "-3")
ok(tab.p["link"]["wire"] == 4.0 and "usable" in tab.msg.text() and field(tab, "wire").text() == "4", "a negative wire is refused and the field goes back")
edit(tab, "inner_len", "20")
ok(tab.p["link"]["inner_len"] == 20.0 and "20" in tab.lbl_link.text(), "an inner length of its own")
edit(tab, "inner_len", "")
ok(tab.p["link"]["inner_len"] == "", "empty: the style's own again")
edit(tab, "inner_wid", "12")
ok("inner length" in tab.err_link.text(), f"an opening too short for its width says so ('{tab.err_link.text()[:70]}')")
edit(tab, "inner_wid", "")
ok(tab.err_link.text() == "", "and it clears when it is right again")
ok(not any(e.property("key") == "bend" for e in tab.findChildren(QLineEdit)) and "bend" not in tab.p["link"], "there is no bend limit to set: how far two links bend comes from the shape of the link")
ok("bends up to" not in tab.lbl_link.text(), "and the link line does not promise one")
ok(not field(tab, "n").isEnabled(), "the number of links waits while the links fit the path")
seg_click(tab.seg_count, "fixed")
ok(tab.p["count"]["mode"] == "fixed" and field(tab, "n").isEnabled(), "A number: the field is on")
edit(tab, "n", "21")
ok(tab.p["count"]["n"] == 21 and "21 links" in tab.lbl_link.text(), "21 links")
edit(tab, "n", "2")
ok(tab.p["count"]["n"] == 21 and "usable" in tab.msg.text(), "2 links is refused")
seg_click(tab.seg_count, "fit")
shot(tab, "01_link")

# ------------------------------------------------------------------------------------------------------------------------------------ Pins
tab.set_step("pins")
t = tab.tbl_pins
ok(t.rowCount() == 2 and t.columnCount() == 6 and [t.item(r, 0).text() for r in (0, 1)] == ["start", "end"] and [t.item(r, 1).text() for r in (0, 1)] == ["Pin", "Pin"], "two pins: start and end")
ok([t.item(r, 2).text() for r in (0, 1)] == ["outer", "outer"] and t.item(0, 3).text() == "" and t.item(1, 5).text() == "", "both through the outer end of their link, with no point (the ends of the path)")
t.setCurrentCell(-1, -1)
t.clearSelection()
settle()
ok(tab.box_held.isHidden(), "nothing picked: no fields under the table")
t.item(1, 0).setText("7")
ok(tab.p["pins"][1]["link"] == 6 and t.item(1, 2).text() == "start side", "a pin on link 7 (counted from 1) is link 6 inside, through its end towards the start")
t.item(1, 0).setText("end")
t.item(1, 0).setText("zero")
ok(tab.p["pins"][1]["link"] == "end" and "start, end" in tab.msg.text(), "a link that is not start, end or a number is refused")
for c, v in ((3, "90"), (4, "0"), (5, "0")):
    t.item(1, c).setText(v)
ok(tab.p["pins"][1]["point"] == [90.0, 0.0, 0.0], f"a point of three numbers ({tab.p['pins'][1]['point']})")
t.selectRow(1)
settle()
ok(not tab.box_held.isHidden() and "Link end: Pin" in tab.box_held.title() and [float(e.text()) for e in tab.ed_hp] == [90.0, 0.0, 0.0], f"a picked row shows its fields ('{tab.box_held.title()}')")
ok(tab.btn_pick_dir.isHidden() and all(not e.text() for e in tab.ed_hax), "a pin has no direction to pick and no peg yet")
edit(tab, "hax_x", "0")
ok(tab.p["pins"][1]["axis"] is None, "a peg direction that is only started (one zero) is waited for, not refused")
edit(tab, "hax_y", "1")
edit(tab, "hax_z", "0")
ok(tab.p["pins"][1]["axis"] == [0.0, 1.0, 0.0], "a peg direction")
edit(tab, "hax_y", "0")
ok(tab.p["pins"][1]["axis"] == [0.0, 1.0, 0.0] and "not all zero" in tab.msg.text(), "a peg of three zeros is refused")
for k in ("hax_x", "hax_y", "hax_z"):
    edit(tab, k, "")
ok(tab.p["pins"][1]["axis"] is None, "empty: free")
# a pin becomes a lock: the link's place, direction and flat side from the path
seg_click(tab.seg_hold, "lock")
q = tab.p["pins"][1]
ok(q["hold"] == "lock" and q["point"] is not None and q["dir"] is not None and q["axis"] is not None and t.item(1, 1).text() == "Lock" and t.item(1, 2).text() == "both", f"Lock: both ends, with the link's place, direction and flat side taken from where it lies ({q['point']})")
ok(abs(sum(c * c for c in q["dir"]) - 1) < 1e-6 and abs(abs(q["dir"][0]) - 1) < 1e-6, f"the direction runs along the path ({q['dir']})")
ok(not tab.btn_pick_dir.isHidden() and "Link end: Lock" in tab.box_held.title() and [float(e.text()) for e in tab.ed_hdir][0] != 0, "a lock shows its direction and the button to pick it")
tab.btn_pick_dir.click()
ok(tab.pick == "dir" and tab.view.mode == "dir", "Pick the direction in the view arms the view")
p0 = list(q["point"])
tab.view_picked("dir", [p0[0], p0[1] + 30.0, p0[2]])
ok(q["dir"] == [0.0, 1.0, 0.0] and tab.pick is None and tab.view.mode is None, f"a click gives the lock the direction to the picked point ({q['dir']})")
tab.view_picked("dir", p0)
ok("own point" in tab.msg.text() or tab.pick is None, "the lock's own point is not a direction")
seg_click(tab.seg_hold, "pin")
ok(q["hold"] == "pin" and "dir" not in q and t.item(1, 1).text() == "Pin", "Pin again: no direction any more, the end's centre taken from the link's")
tab.reset_pins()
t.selectRow(0)
settle()
tab.btn_pick_pin.click()
ok(tab.pick == "pin" and tab.view.mode == "pin", "Pick the point in the view, with a pin picked, arms the view")
tab.view_picked("pin", [-85.0, 2.0, 3.0])
ok(tab.p["pins"][0]["point"] == [-85.0, 2.0, 3.0] and tab.pick is None and tab.view.mode is None, "a click gives the picked pin its point, and picking stops")
tab.add_pin()
ok(len(tab.p["pins"]) == 3 and t.rowCount() == 3 and t.item(2, 1).text() == "Pin" and t.currentRow() == 2, "Add a pin: a new row, picked")
tab.add_lock()
ok(len(tab.p["pins"]) == 4 and t.item(3, 1).text() == "Lock" and tab.p["pins"][3]["point"] is not None and tab.p["pins"][3]["dir"] is not None, "Add a lock: a new row with the link's own place and direction")
tab.remove_pin()
tab.remove_pin()
ok(len(tab.p["pins"]) == 2, "Remove (twice) takes the picked row away")
t.clearSelection()
t.setCurrentCell(-1, -1)
tab.btn_pick_pin.click()
ok(tab.pick is None and "first" in tab.msg.text(), "with no pin picked it says to pick one")
tab.p["pins"][1].update({"hold": "lock", "point": [90, 0, 0], "dir": [1, 0, 0]})
tab.reset_pins()
ok(all(q["point"] is None and q["axis"] is None and q.get("hold", "pin") == "pin" for q in tab.p["pins"]) and [q["link"] for q in tab.p["pins"]] == ["start", "end"], "Ends of the path puts them back")
shot(tab, "02_pins")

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
# Lock
tab.lock_clicked()
ok(tab.p["lock"] is not None and "Locked" in tab.lbl_lock.text() and tab.shown_locked() and len(tab.shown_links()) == 14, f"Lock keeps the position ({tab.lbl_lock.text()})")
ok(tab.fresh_result() is None and not tab.btn_lock.isEnabled() and tab.btn_unlock.isEnabled(), "the result is shown as the lock now; Unlock is on")
# the lock goes out of date
tab.set_step("path")
tab.tbl_path.item(0, 0).setText("-95")
ok("out of date" in tab.lbl_lock.text() and "path" in tab.lbl_lock.text(), f"a change of the path: '{tab.lbl_lock.text()}'")
ok(tab.shown_locked(), "the old position is still shown (as a lock)")
out, errs = tab.output_assembly()
ok(out is not None, "and the output still has it")
tab.tbl_path.item(0, 0).setText("-90")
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
tab.reset_pins()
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
tab2.set_step("link")
ok(abs(float(field(tab2, "wire").text()) - 8.0 / 25.4) < 1e-4 and tab2.lbl_wire_unit.text() == "in", f"the wire is shown in inches ({field(tab2, 'wire').text()} {tab2.lbl_wire_unit.text()})")
edit(tab2, "wire", "0.5")
ok(abs(tab2.p["link"]["wire"] - 12.7) < 1e-6, f"0.5 in is 12.7 mm inside ({tab2.p['link']['wire']})")
edit(tab2, "wire", "0.31496063")
ok(abs(tab2.p["link"]["wire"] - 8.0) < 1e-4, "and back")
tab2.p["link"]["wire"] = 8.0
tab2.fill_all()
tab2.set_step("path")
ok(abs(float(tab2.tbl_path.item(0, 0).text()) - (-260 / 25.4)) < 1e-3 and "(in)" in tab2.tbl_path.horizontalHeaderItem(0).text(), "the path's points are in inches too")
ok(unitctl.set_units("Metric (mm, kg, N, s, MPa)", persist=False), "(units: mm again)")
settle()
ok(abs(float(tab2.tbl_path.item(0, 0).text()) + 260) < 1e-6, "and back to mm")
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
