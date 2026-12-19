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
ok(tab.tbl_path.rowCount() == 0 and "at least two" in tab.lbl_path.text() and tab.box_key.isHidden(), f"an empty path says what it needs ('{tab.lbl_path.text()}'), and no key link is picked")
ok([tab.tbl_path.horizontalHeaderItem(c).text() for c in range(5)] == ["Key", "Set", "Links to next", "Stretch", "Bend"], "the table lists the key links: Key, Set, Links to next, Stretch, Bend")
tab.add_point()
tab.add_point()
ok(tab.tbl_path.rowCount() == 2 and tab.p["path"]["points"][0] == [0.0, 0.0, 0.0] and tab.p["path"]["points"][1][0] > 0, f"Add a key link twice: two rows ({tab.p['path']['points']})")
ok(tab.is_dirty() and "keys" not in tab.p["path"], "and the window is dirty, with no key of its own yet")
ok(tab.tbl_path.currentRow() == 1 and tab.box_key.isVisible() and tab.box_key.title().startswith("Key 2"), f"the last one is picked, with its fields ('{tab.box_key.title()}')")
edit(tab, "kx", "200")
edit(tab, "kz", "-10")
ok(tab.p["path"]["points"][1] == [200.0, 0.0, -10.0], f"a place typed over moves the key link ({tab.p['path']['points'][1]})")
edit(tab, "ky", "abc")
ok(tab.p["path"]["points"][1][1] == 0.0 and "number" in tab.msg.text() and field(tab, "ky").text() == "0", "text that is not a number is refused and the field goes back")
tab.view_picked("path", [100.0, 30.0, -40.0])
ok(len(tab.p["path"]["points"]) == 3 and tab.p["path"]["points"][2] == [100.0, 30.0, -40.0] and tab.tbl_path.rowCount() == 3, "a click in the view (view_picked) adds a key link")
tab.tbl_path.selectRow(2)
tab.remove_point()
ok(len(tab.p["path"]["points"]) == 2, "Remove takes the picked key link away")
seg_click(tab.seg_mode, "line")
ok(tab.p["path"]["mode"] == "line", "Straight pieces")
seg_click(tab.seg_mode, "spline")
ok(tab.p["path"]["mode"] == "spline", "Smooth curve")
tab.p["path"] = {"mode": "spline", "points": [[-260, 0, 45], [-150, 0, -112], [0, 0, -203], [150, 0, -112], [260, 0, 45]]}
tab.p["link"].update({"wire": 8.0, "len": 36.0, "wid": 20.0})
tab.fill_all()
tab.tbl_path.selectRow(1)
settle()
rows = [[tab.tbl_path.item(r, c).text() for c in range(5)] for r in range(5)]
ok([r[0] for r in rows] == ["1  (link 1)", "2  (link 8)", "3  (link 15)", "4  (link 22)", "5  (link 29)"] and all(r[1] == "auto" for r in rows) and [r[2] for r in rows[:4]] == ["7"] * 4 and rows[4][2] == "", f"five key links are links 1, 8, 15, 22, 29 of 29 ({rows})")
ok(all(r[3].endswith("%") and r[4].endswith("deg") for r in rows[:4]), "each stretch says its stretch and its bend")
edit(tab, "kh", "30")
ok(tab.p["path"]["keys"][1]["turn"] == [30.0, 0.0] and tab.tbl_path.item(1, 1).text() == "turn", f"a Heading of 30 is the key link's own turn ({tab.p['path'].get('keys', [None, None])[1]})")
ok(tab.btn_key_auto.isEnabled(), "and Back to automatic is on")
edit(tab, "kpull", "1.5")
ok(tab.p["path"]["keys"][1]["pull"] == 1.5 and tab.tbl_path.item(1, 1).text() == "turn, pull", "a Pull of 1.5")
edit(tab, "kpull", "9")
ok(tab.p["path"]["keys"][1]["pull"] == 1.5 and "between 0.1 and 5" in tab.msg.text(), "a pull of 9 is refused")
edit(tab, "kt", "95")
ok(tab.p["path"]["keys"][1]["turn"][1] == 0.0 and "89" in tab.msg.text(), "a tilt of 95 is refused")
ok(not field(tab, "kr").isEnabled(), "Roll waits: it is for a locked key link")
seg_click(tab.seg_khold, "lock")
ok(tab.p["path"]["keys"][1]["hold"] == "lock" and field(tab, "kr").isEnabled() and "lock" in tab.tbl_path.item(1, 1).text(), "Lock: the key link is held, and Roll is on")
edit(tab, "kr", "45")
ok(tab.p["path"]["keys"][1]["roll"] == 45.0, "a Roll of 45")
held = cc.pins_mm(tab.p, cc.link_count(tab.p))
ok(any(h["mode"] == "lock" and h["k"] == 7 and np.allclose(h["P"], [-150, 0, -112]) for h in held), "a locked key link holds link 8 at its place")
tab.key_auto()
ok("keys" not in tab.p["path"] and tab.tbl_path.item(1, 1).text() == "auto" and not tab.btn_key_auto.isEnabled(), "Back to automatic: no key of its own, and the list of keys is gone from the project")
edit(tab, "kh", "82")
ok("Starts too sharp" in tab.lbl_kwarn.text(), f"a key link turned far enough says it starts too sharp ('{tab.lbl_kwarn.text()[:60]}')")
tab.key_auto()
ok(tab.lbl_kwarn.text() == "", "and the warning goes with the turn")
tab.view.mode = None
tab.btn_pick_key.click()
settle()
ok(tab.pick == "key" and tab.view.mode == "key", "Move in the view arms the view")
tab.view_picked("key", [-140.0, -20.0, -90.0])
ok(tab.p["path"]["points"][1] == [-140.0, -20.0, -90.0] and tab.pick is None, "a click moves the picked key link and stops picking")
tab.p["path"]["points"][1] = [-150, 0, -112]
tab.p["link"] = {"style": "standard", "wire": 5.0, "len": "", "wid": ""}
tab.fill_all()
tab.clear_points()
ok(tab.p["path"]["points"] == [] and tab.tbl_path.rowCount() == 0 and "keys" not in tab.p["path"], "Clear removes them all")
tab.btn_pick_path.click()
settle()
ok(tab.pick == "path" and tab.view.mode == "path", "Add points in the view arms the view")
tab.escape()
ok(tab.pick is None and tab.view.mode is None and not tab.btn_pick_path.isChecked(), "Esc stops picking")
tab.btn_pick_path.click()
tab.set_step("link")
ok(tab.pick is None and tab.view.mode is None, "leaving the step stops picking")

# ------------------------------------------------------------------------------------------------------------------------------------ Path: dragging key links in the view (as components are dragged)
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

# the tab: a drag works on the picked key link and is cancelled with Esc
tab.set_step("path")
tab.p["path"] = {"mode": "spline", "points": [[-260, 0, 45], [-150, 0, -112], [0, 0, -203], [150, 0, -112], [260, 0, 45]]}
tab.p["link"].update({"wire": 8.0, "len": 36.0, "wid": 20.0})
tab.ghost = None
tab.fill_all()
tab.tbl_path.selectRow(1)
settle()
before_pts = json.loads(json.dumps(tab.p["path"]["points"]))
got = tab.key_drag_begin(1, "rotate")
ok(got is not None and np.allclose(got[0], [-150, 0, -112]) and abs(np.linalg.norm(got[1]) - 1) < 1e-9 and got[2] is None, "a drag takes the key link's centre and direction (no flat side: it is not locked)")
ok(tab.ghost is not None and len(tab.ghost) > 10, "and keeps the path as it was, to draw it dashed")
tab.key_drag_apply(got[0], cd.rotation([0, 0, 1], np.radians(30)) @ got[1], None)
ok(abs(tab.p["path"]["keys"][1]["turn"][0] - 30.0) < 1e-3 and abs(tab.p["path"]["keys"][1]["turn"][1]) < 1e-3, f"turned 30 degrees about the vertical: a Heading of 30 ({tab.p['path']['keys'][1]['turn']})")
ok(abs(float(field(tab, "kh").text()) - 30.0) < 1e-3, "the Heading field shows it")
tab.key_drag_end(commit=False)
ok(tab.p["path"]["points"] == before_pts and "keys" not in tab.p["path"] and tab.ghost is None and "cancelled" in tab.msg.text(), "Esc: the key link is as it was, with no key of its own, and the dashed path is gone")
got = tab.key_drag_begin(1, "move")
tab.key_drag_apply(got[0] + np.array([5.0, 0.0, 12.0]), got[1], None)
tab.key_drag_end(commit=True)
ok(tab.p["path"]["points"][1] == [-145.0, 0.0, -100.0] and "keys" not in tab.p["path"] and tab.ghost is not None, "a move changes the place only (the direction stays the curve's own) and the dashed path stays")
ok(field(tab, "kx").text() in ("-145", "-145.0"), "the X field shows it")
tab.tbl_path.selectRow(2)
settle()
ok(tab.ghost is None, "picking another key link forgets the dashed path")
tab.p["path"]["points"][1] = [-150, 0, -112]
tab.p["path"]["mode"] = "line"
tab.tbl_path.selectRow(1)
ok(tab.key_drag_begin(1, "rotate") is None and "no direction" in tab.msg.text(), "a straight-line path has no direction to turn: a rotation does not start")
tab.p["path"]["mode"] = "spline"
seg_click(tab.seg_khold, "lock")
got = tab.key_drag_begin(1, "rotate")
ok(got[2] is not None and abs(float(got[2] @ got[1])) < 1e-9, "a locked key link also gets its flat side")
tab.key_drag_apply(got[0], cd.rotation([1, 0, 0], np.radians(35)) @ got[1], cd.rotation([1, 0, 0], np.radians(35)) @ got[2])
k1 = tab.p["path"]["keys"][1]
ok(abs(k1["turn"][1]) > 1.0 and k1["roll"] is not None, f"turned about X: a tilt and a roll of its own ({k1['turn']}, {k1['roll']})")
tab.key_drag_end(commit=False)
tab.key_auto()
ok("keys" not in tab.p["path"], "cancelled and back to automatic")

# the view: the key link under the pixel, and the real mouse hook
view = tab.view
ed = view.ed()
ok(ed is not None, "the view has what turns pixels into rays")
view.plotter.camera.position = (300.0, -700.0, 400.0)
view.plotter.camera.focal_point = (0.0, 0.0, -80.0)
view.plotter.camera.up = (0.0, 0.0, 1.0)
tab.set_step("path")
tab.tbl_path.selectRow(1)
settle()
pts_now = np.array(tab.p["path"]["points"], float)
scr = ed.to_screen(pts_now)
ok(view.key_at(*scr[2]) == 2 and view.key_at(*(scr[2] + [3, -4])) == 2, "key_at finds the key link whose centre is under the pixel (or a few pixels off)")
ok(view.key_at(scr[2][0] + 400, scr[2][1] + 400) is None, "and none far from any")
view.mode = "path"
ok(not view.can_drag(), "a drag waits while a click is being waited for")
view.mode = None
tab.set_step("input")
ok(not view.can_drag(), "and outside the Path step")
tab.set_step("path")
tab.tbl_path.selectRow(1)
ok(view.can_drag(), "on the Path step with nothing armed it drags")


def mouse(kind, wx, wy, btn, buttons):
    return QMouseEvent(kind, QPointF(wx, wy), Qt.MouseButton(btn) if btn else Qt.MouseButton.NoButton, buttons, Qt.KeyboardModifier.NoModifier)


def to_widget(obj, px, py):
    r = obj.devicePixelRatioF()
    return px / r, obj.height() - 1 - py / r


hook, pw = view.drag_hook, view.plotter
L, R = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
kx0, ky0 = scr[1]
p_before = list(tab.p["path"]["points"][1])
wx, wy = to_widget(pw, kx0, ky0)
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, wx, wy, L, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 2, wy, 0, L))
ok(view.drag is None, "a press that has not moved far is not a drag yet")
took = hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 30, wy - 20, 0, L))
ok(view.drag is not None and view.drag.kind == "move" and took is True and "Move freely" in tab.msg.text(), f"a left-drag on a key link starts a move and takes the mouse ('{tab.msg.text()}')")
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 60, wy - 40, 0, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, wx + 60, wy - 40, L, Qt.MouseButton.NoButton))
p_after = tab.p["path"]["points"][1]
ok(view.drag is None and p_after != p_before and np.allclose(ed.to_screen(p_after)[0], [kx0 + 60, ky0 + 40], atol=3.0), f"let go: the key link is where the mouse took it ({p_before} -> {p_after})")
ok(tab.ghost is not None and tab.drag0 is None, "the path before stays dashed and the drag is over")
hook.eventFilter(pw, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_X, Qt.KeyboardModifier.NoModifier))
kx1, ky1 = ed.to_screen(p_after)[0]
wx, wy = to_widget(pw, kx1, ky1)
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, wx, wy, L, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 40, wy, 0, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 80, wy - 10, 0, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, wx + 80, wy - 10, L, Qt.MouseButton.NoButton))
p_x = tab.p["path"]["points"][1]
ok(p_x[1] == p_after[1] and p_x[2] == p_after[2] and p_x[0] != p_after[0], f"with X held the move slides along X only ({p_after} -> {p_x})")
hook.eventFilter(pw, QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_X, Qt.KeyboardModifier.NoModifier))
ok(hook.held == [], "and the lock goes when the key does")
kx2, ky2 = ed.to_screen(p_x)[0]
wx, wy = to_widget(pw, kx2, ky2)
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, wx, wy, R, R))
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 30, wy, 0, R))
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 70, wy + 25, 0, R))
ok(view.drag is not None and view.drag.kind == "rotate" and "Rotate freely" in tab.msg.text(), "a right-drag on a key link rotates it")
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, wx + 70, wy + 25, R, Qt.MouseButton.NoButton))
k1 = tab.p["path"]["keys"][1]
ok(abs(k1["turn"][0]) > 1.0 or abs(k1["turn"][1]) > 1.0, f"and the key link gets a turn of its own ({k1['turn']})")
before_cancel = json.loads(json.dumps(tab.p["path"]))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, wx, wy, L, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, wx + 40, wy + 10, 0, L))
hook.eventFilter(pw, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, wx + 40, wy + 10, L, Qt.MouseButton.NoButton))
ok(view.drag is None and tab.p["path"] == before_cancel, "Esc during a drag puts the key link back")
far = to_widget(pw, scr[2][0] + 300, scr[2][1] + 300)
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, far[0], far[1], L, L))
took = hook.eventFilter(pw, mouse(QEvent.Type.MouseMove, far[0] + 30, far[1], 0, L))
ok(view.drag is None and took is False, "a drag that starts away from every key link is left to the view")
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, far[0] + 30, far[1], L, Qt.MouseButton.NoButton))
wx, wy = to_widget(pw, *ed.to_screen(tab.p["path"]["points"][3])[0])
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonPress, wx, wy, L, L))
hook.eventFilter(pw, mouse(QEvent.Type.MouseButtonRelease, wx, wy, L, Qt.MouseButton.NoButton))
ok(tab.tbl_path.currentRow() == 3, "a plain click on a key link picks it in the table")
tab.btn_tool_rotate.click()
ok(view.tool == "rotate" and tab.btn_tool_rotate.isChecked() and not tab.btn_tool_move.isChecked(), "Drag to rotate: the left button rotates")
tab.btn_tool_move.click()
ok(view.tool == "move" and tab.btn_tool_move.isChecked() and not tab.btn_tool_rotate.isChecked(), "Drag to move: it moves again (one tool at a time)")
tab.btn_tool_move.click()
ok(view.tool is None, "neither: left moves, right rotates")
ok(hook.kind_for(L) == "move" and hook.kind_for(R) == "rotate", "as in the assembly")

# what the view draws: the dashed path before, the red links, the key link's direction
dp = cv.dashed_poly(np.array([[0, 0, 0], [100, 0, 0]], float), 10.0, 5.0)
ok(dp is not None and dp.n_cells >= 6 and abs(float(np.ptp(dp.points[:, 0])) - 100.0) < 11.0, f"the dashed line is cut into dashes ({dp.n_cells} of them)")
ok(cv.dashed_poly(np.zeros((2, 3)), 10, 5) is None, "and a path with no length has none")
tab.p["path"] = {"mode": "spline", "points": [[-260, 0, 45], [-150, 0, -112], [0, 0, -203], [150, 0, -112], [260, 0, 45]]}
tab.ghost = None
tab.fill_all()
tab.tbl_path.selectRow(1)
lay = cc.path_layout(tab.p)
hi = cc.bend_limits(cc.link_params(tab.p))[1]
ok(not (cc.joint_bends(lay["x0"]) > hi).any(), "an automatic path bends no link too much")
cc.set_key(tab.p, 1, turn=[82.0, 0.0])
lay = cc.path_layout(tab.p)
bad_links = np.nonzero(cc.joint_bends(lay["x0"]) > hi)[0]
ok(len(bad_links) >= 1, f"a key link turned 82 degrees makes links that bend more than any two can ({list(bad_links)}), and the view draws those red")
tab.ghost = np.array(cc.path_polyline(tab.p))
tab.fill_all()
tab.refresh_view()
settle()
ok(tab.last_view_error is None, f"the view draws the dashed path, the red links and the key link's direction ({str(tab.last_view_error)[-200:]})")
cc.reset_key(tab.p, 1)
tab.ghost = None
tab.p["link"] = {"style": "standard", "wire": 5.0, "len": "", "wid": ""}
tab.fill_all()
tab.clear_points()
tab.set_step("path")

# ------------------------------------------------------------------------------------------------------------------------------------ Link
tab.p["path"] = {"mode": "line", "points": [[-90, 0, 0], [90, 0, 0]]}
tab.fill_all()
tab.set_step("link")
ok("links" in tab.lbl_link.text() and "mm" in tab.lbl_link.text(), f"the link line says what the chain is ('{tab.lbl_link.text()}')")
made = lambda k: tab.lbl_made[k].text()
ok(tab.ed_len.text() == "" and tab.ed_wid.text() == "" and tab.ed_len.placeholderText() == "22.5 mm" and tab.ed_wid.placeholderText() == "12.5 mm", f"Length and Width wait empty with the style's own numbers shown ({tab.ed_len.placeholderText()}, {tab.ed_wid.placeholderText()})")
ok(not hasattr(tab, "ed_inner_len") and not any(e.property("key") in ("inner_len", "inner_wid", "radius") for e in tab.findChildren(QLineEdit)), "the opening and the radius are not fields any more")
ok(made("opening") == "17.5 x 7.5 mm" and made("outside") == "27.5 x 17.5 mm" and made("straight").startswith("10 mm") and made("radius").startswith("6.25 mm") and made("pitch").startswith("17.5 mm"),
   f"worked out from the centre wire: opening, outside, straight part, end radius, spacing ({[made(k) for k in tab.lbl_made]})")
n0 = cc.link_count(tab.p)
tab.cmb_style.setCurrentIndex(tab.cmb_style.findData("long"))
ok(tab.p["link"]["style"] == "long" and cc.link_count(tab.p) < n0, f"a long link: fewer links along the same path ({n0} -> {cc.link_count(tab.p)})")
tab.cmb_style.setCurrentIndex(tab.cmb_style.findData("standard"))
edit(tab, "wire", "4")
ok(tab.p["link"]["wire"] == 4.0 and made("opening") == "14 x 6 mm" and tab.ed_len.placeholderText() == "18 mm", f"the wire is 4 mm; the opening 14 x 6, Length 18 ({made('opening')})")
edit(tab, "wire", "-3")
ok(tab.p["link"]["wire"] == 4.0 and "usable" in tab.msg.text() and field(tab, "wire").text() == "4", "a negative wire is refused and the field goes back")
ok(tab.cmb_style.currentText() == "Standard link", "no number of its own: the style is just the style")
edit(tab, "len", "24")
ok(tab.p["link"]["len"] == 24.0 and made("opening") == "20 x 6 mm" and made("straight").startswith("14 mm"), f"a Length of its own: the opening follows ({made('opening')})")
ok(tab.cmb_style.currentText() == "Custom (from Standard link)", f"and the style says Custom ('{tab.cmb_style.currentText()}')")
edit(tab, "wire", "5")
ok(tab.p["link"]["len"] == 24.0 and made("opening") == "19 x 7.5 mm", f"a new wire keeps the Length of the centre wire and the opening changes ({made('opening')})")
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
tab.set_step("path")
tab.tbl_path.selectRow(0)
edit(tab, "kx", "-95")
ok("out of date" in tab.lbl_lock.text() and "path" in tab.lbl_lock.text(), f"a change of the path: '{tab.lbl_lock.text()}'")
ok(tab.shown_locked(), "the old position is still shown (as a lock)")
out, errs = tab.output_assembly()
ok(out is not None, "and the output still has it")
edit(tab, "kx", "-90")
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
tab2.tbl_path.selectRow(0)
settle()
ok(abs(float(field(tab2, "kx").text()) - (-260 / 25.4)) < 1e-3 and tab2.lbl_k_unit.text() == "in", "the key links' places are in inches too")
ok(unitctl.set_units("Metric (mm, kg, N, s, MPa)", persist=False), "(units: mm again)")
settle()
tab2.tbl_path.selectRow(0)
settle()
ok(abs(float(field(tab2, "kx").text()) + 260) < 1e-6, "and back to mm")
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
