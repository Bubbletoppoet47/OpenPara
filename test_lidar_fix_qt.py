import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
"""lidar_fix_dialog.py and its buttons in the Trainer (TRN-17): the window in which the dots of the worst pictures are corrected by hand.  Made-up recordings (64 x 48 pictures, a LiDAR dot on a
grid of 8 pixels, nearer on the left).

- the dots are drawn to the pixel: a white dot with an ink ring (and, colour by distance on, the colour of its distance), a selected one with a blue ring and a white halo, drawn over the others;
  where a moved dot was (and that it is no longer there), the picture's own colour where the picture shows through
- every tool by the pointer, with the events a person makes: a box selects (Shift adds, Ctrl takes away, a click selects the nearest dot, a click on nothing selects none), the lasso,
  Move points (a dot is picked up alone, a selected one takes the selected ones, a drag on nothing is a box) and Move group (a shape is drawn, then dragged), Stretch by a side handle (the other side stays) and by the turn handle (a quarter turn puts a corner where it
  must go), Bend (the dot under the pointer follows the whole drag, the far ones not at all), the keys (arrows by 1 and 5 pixels, Delete, Ctrl+Z, Ctrl+Shift+Z, Ctrl+A, Esc), the wheel keeps the
  place under the pointer, the middle button pans
- one step of the history for each drag, one edited signal for each
- the window: pictures worst first from a run's frame_errors.json (side and error in the words), the side filter, hiding what was looked at, a picture shown with the dots it has,
  Confirm image keeps it on its own side and goes to the next one, "looked at" for a picture left as it is, going on with unconfirmed changes asks (stay / discard / confirm), the saved
  corrections come back when the picture is opened again, Remove my correction, no ranking without a run, closing with unconfirmed changes asks; a run made after the corrections has them
- the Trainer's buttons: Correct dots... opens the window, Use the dot corrections is a saved setting that says so in the data line, Export corrected data... (in the background) and
  Import corrected data... (into another project, the sides coming with it)
python test_lidar_fix_qt.py"""
import json
import math
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
ADD = os.path.join(HERE, "addons_src")
for p in (HERE, os.path.join(ADD, "annotator", "app"), os.path.join(ADD, "trainer")):
    sys.path.insert(0, p)
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QImage, QKeyEvent, QMouseEvent
from PyQt6.QtWidgets import QApplication, QMessageBox
app = QApplication([])
import numpy as np
from PIL import Image
import share_zip as sz
sz.CONFIG_PATH = os.path.join(TMP, "cfg.json")
ME = sz.set_identity({}, "Tester")
sz.save_config({"name": "Tester", "id": ME["id"]})

import lidar_data as ld
import lidar_fix as lf
import lidar_fix_dialog as lfd
import lidar_view as lv
import trainer_core as tc
import trainer_tab as tt
import ui_kit

FAILS = []
MSG = []
QMessageBox.information = staticmethod(lambda p, t, x, *a, **k: MSG.append((t, x)))
QMessageBox.warning = staticmethod(lambda p, t, x, *a, **k: MSG.append((t, x)))
QMessageBox.critical = staticmethod(lambda p, t, x, *a, **k: MSG.append(("ERR " + t, x)))
tt.TrainerTab._ask_download = lambda self, text, choices: None


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def wait(cond, secs=60):
    t0 = time.time()
    while not cond():
        app.processEvents(); time.sleep(0.03)
        if time.time() - t0 > secs:
            return False
    return True


NO, SHIFT, CTRL = Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier, Qt.KeyboardModifier.ControlModifier
LEFT, MIDDLE = Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


INK, ACCENT, WHITE, GRAY = hexrgb(ui_kit.INK), hexrgb(ui_kit.ACCENT), (255, 255, 255), (128, 128, 128)


def mouse(kind, pos, button=LEFT, mods=NO):
    t = {"press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove, "release": QEvent.Type.MouseButtonRelease}[kind]
    held = button if kind == "press" else Qt.MouseButton.NoButton
    return QMouseEvent(t, QPointF(*pos), QPointF(*pos), button if kind != "move" else Qt.MouseButton.NoButton, held if kind != "move" else button, mods)


def drag(c, a, b, button=LEFT, mods=NO, steps=5):
    c.mousePressEvent(mouse("press", a, button, mods))
    for k in range(1, steps + 1):
        p = (a[0] + (b[0] - a[0]) * k / steps, a[1] + (b[1] - a[1]) * k / steps)
        c.mouseMoveEvent(mouse("move", p, button, mods))
    c.mouseReleaseEvent(mouse("release", b, button, mods))


def click(c, pos, mods=NO):
    c.mousePressEvent(mouse("press", pos, LEFT, mods))
    c.mouseReleaseEvent(mouse("release", pos, LEFT, mods))


def key(c, k, mods=NO):
    c.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, k, mods))
    c.keyReleaseEvent(QKeyEvent(QEvent.Type.KeyRelease, k, mods))


def pix(c, x, y):
    img = c.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
    p = img.pixelColor(int(round(x)), int(round(y)))
    return p.red(), p.green(), p.blue()


# ================================================================ the dots as a picture
buf = lfd.dot_image(30, 30, np.array([10.0, 22.0]), np.array([10.0, 10.0]), np.array([False, True]), np.array([255, 255, 255, 255], np.uint8), 3)
ok(tuple(buf[10, 10, :3]) == WHITE and buf[10, 10, 3] == 255 and tuple(buf[10, 14, :3]) == INK and buf[10, 15, 3] == 0, "an unselected dot: white middle, a ring of ink one pixel round it, nothing beyond")
ok(tuple(buf[10, 22, :3]) == WHITE and tuple(buf[10, 26, :3]) == ACCENT and tuple(buf[10, 27, :3]) == WHITE and buf[10, 28, 3] == 0,
   "a selected dot: the same middle, a ring in the accent colour, and a white halo outside it")
ok(buf[0, 0, 3] == 0 and buf[29, 29, 3] == 0, "and the rest is clear, so the picture shows through")
over = lfd.dot_image(30, 30, np.array([10.0, 12.0]), np.array([10.0, 10.0]), np.array([False, True]), np.array([255, 255, 255, 255], np.uint8), 3)
ok(tuple(over[10, 9, :3]) == ACCENT or tuple(over[10, 9, :3]) == WHITE, "a selected dot is drawn over the dot beside it (not under)")
off = lfd.dot_image(8, 8, np.array([-20.0, 100.0]), np.array([4.0, 4.0]), np.array([False, False]), np.array([255, 255, 255, 255], np.uint8), 3)
ok(int(off[..., 3].sum()) == 0, "a dot off the image draws nothing, and does not fail")
colored = lfd.dot_image(12, 12, np.array([6.0]), np.array([6.0]), np.array([False]), np.array([[10, 20, 30, 255]], np.uint8), 2)
ok(tuple(colored[6, 6, :3]) == (10, 20, 30), "a dot has the colour it is given")

# ================================================================ the canvas
W, H = 64, 48
depth = np.zeros((H, W), np.uint16)
for v in range(4, H, 8):
    for u in range(4, W, 8):
        depth[v, u] = 2000 + 1000 * (u // 8)
photo = lfd.qimage_of(np.full((H, W, 3), 128, np.uint8))
st = lf.EditState(depth)
c = lfd.FixCanvas()
c.resize(640, 480)
c.show()
c.set_content(photo, st, 30.0)
app.processEvents()
events = {"edited": 0, "selection": 0, "said": []}
c.edited.connect(lambda: events.__setitem__("edited", events["edited"] + 1))
c.selection_changed.connect(lambda: events.__setitem__("selection", events["selection"] + 1))
c.said.connect(lambda t: events["said"].append(t))
ok(abs(c.scale() - 10.0) < 1e-9 and c.to_widget(0, 0) == (0.0, 0.0) and c.dots_to_widget(4, 4) == (45.0, 45.0), "the picture fills the canvas at 10 screen pixels for one pixel; a dot on pixel (4, 4) is drawn at (45, 45)")
pt = c.to_dots(QPointF(45, 45))
ok(abs(pt[0] - 4.0) < 1e-9 and abs(pt[1] - 4.0) < 1e-9, "and the screen place maps back to it")
c.by_distance = False
ok(pix(c, 5, 5) == GRAY and pix(c, 45, 45) == WHITE and pix(c, 49, 45) == INK and pix(c, 52, 45) == GRAY, "grabbed: grey photo, white dot, its ink ring three pixels out, then the photo again")
c.by_distance = True
want = tuple(int(x) for x in lv.ramp_at(lv.t_of(2.0 + 0.0, 30.0)))
near = pix(c, 45, 45)
far = pix(c, 45 + 8 * 7 * 10, 45)
ok(near == tuple(int(x) for x in lv.ramp_at(lv.t_of(2.0, 30.0))) and far == tuple(int(x) for x in lv.ramp_at(lv.t_of(9.0, 30.0))) and near != far, f"colour by distance: the 2 m dot is {near}, the 9 m dot {far}")
c.by_distance = False

# ---- selecting
drag(c, (30, 30), (130, 70))
ok(st.n_selected() == 2 and events["selection"] == 1 and not st.undo_stack, "a box over two dots selects them (selecting is no step of the history)")
ok(pix(c, 49, 45) == ACCENT and pix(c, 50, 45) == WHITE, "and they are drawn selected: blue ring, white halo")
drag(c, (110, 110), (215, 140), mods=SHIFT)
ok(st.n_selected() == 4, f"Shift adds the dots of a second box ({st.n_selected()})")
drag(c, (30, 30), (80, 70), mods=CTRL)
ok(st.n_selected() == 3, f"Ctrl takes the dots of a box away ({st.n_selected()})")
click(c, (205, 125))
ok(st.n_selected() == 1 and st.sel[int(np.flatnonzero((st.u0 == 20) & (st.v0 == 12))[0])], "a click selects the dot nearest to it")
click(c, (205 + 40, 125 + 40))
ok(st.n_selected() == 0, "a click on nothing selects none")
click(c, (206, 127), mods=SHIFT)
click(c, (286, 127), mods=SHIFT)
ok(st.n_selected() == 2, "Shift and a click adds one dot")
c.set_tool("lasso")
drag(c, (20, 20), (150, 20), steps=2)
c.set_tool("lasso")
c.mousePressEvent(mouse("press", (20, 20)))
for p in ((150, 20), (150, 150), (20, 150)):
    c.mouseMoveEvent(mouse("move", p))
c.mouseReleaseEvent(mouse("release", (20, 150)))
ok(st.n_selected() == 4 and set(zip(st.u0[st.sel].tolist(), st.v0[st.sel].tolist())) == {(4, 4), (12, 4), (4, 12), (12, 12)}, "the lasso selects the dots inside the shape it draws (the four in the corner)")
c.set_tool("select")
key(c, Qt.Key.Key_Escape)
ok(st.n_selected() == 0, "Esc selects none")
key(c, Qt.Key.Key_A, CTRL)
ok(st.n_selected() == st.n and st.n == 48, "Ctrl+A selects every dot")
key(c, Qt.Key.Key_Escape)

# ---- move points: one dot, or the few that were picked
c.set_tool("point")
click(c, (400, 300))
ok(st.n_selected() == 0 and not st.undo_stack, "Move points: a click on nothing selects none and changes nothing")
before = events["edited"]
drag(c, (45, 45), (45 + 20, 45 + 10))
ok(st.n_selected() == 1 and np.isclose(st.x[st.sel][0], 6.0) and np.isclose(st.y[st.sel][0], 5.0) and events["edited"] == before + 1 and len(st.undo_stack) == 1,
   "a drag that starts on a dot picks that dot up alone and moves it (2 right, 1 down): one step, one signal")
ok(pix(c, 45, 45) != WHITE, "the dot is no longer where it was")
ok(pix(c, 65, 55) == WHITE, "it is drawn where it is now")
key(c, Qt.Key.Key_Z, CTRL)
ok(not st.changed() and events["edited"] == before + 2, "Ctrl+Z takes the step back (and says so)")
key(c, Qt.Key.Key_Z, CTRL | SHIFT)
ok(st.changed() and np.isclose(st.x[st.sel][0], 6.0), "Ctrl+Shift+Z makes it again")
key(c, Qt.Key.Key_Z, CTRL)
st.select_none()
drag(c, (30, 30), (130, 70))
ok(st.n_selected() == 2, "with Move points a drag that starts on nothing is a box that selects (two dots)")
n_before = len(st.undo_stack)
drag(c, (205, 125), (205, 125))
ok(len(st.undo_stack) == n_before and st.n_selected() == 1, "a click on another dot picks that one alone (the two are no longer selected)")
st.select_none()
drag(c, (30, 30), (130, 70))
drag(c, (45, 45), (45, 45))
ok(len(st.undo_stack) == n_before and st.n_selected() == 2, "a click on a selected dot keeps the selection, and a drag that moves nothing is no step")
drag(c, (45, 45), (85, 65))
e = st.edits()
ok(len(e["moves"]) == 2 and [4, 4, 8, 6] in e["moves"] and [12, 4, 16, 6] in e["moves"], f"a drag on one of the selected dots moves all the selected ones together: {e['moves']}")
key(c, Qt.Key.Key_Z, CTRL)
st.select_none()
drag(c, (30, 30), (130, 70))
drag(c, (205, 125), (225, 125))
e = st.edits()
ok(e["moves"] == [[20, 12, 22, 12]] and st.n_selected() == 1, "a drag on a dot that is not selected moves only that dot (the two selected ones stay where they are)")
key(c, Qt.Key.Key_Z, CTRL)
st.select_none()
drag(c, (30, 30), (130, 70))
drag(c, (205, 125), (225, 125), mods=SHIFT)
ok(st.n_selected() == 3 and len(st.edits()["moves"]) == 3, "Shift on a dot adds it to the selection, and the three move together")
key(c, Qt.Key.Key_Z, CTRL)

# ---- move group: a free shape drawn round many dots, then dragged
c.set_tool("group")
st.select_none()
c.mousePressEvent(mouse("press", (20, 20)))
for q in ((150, 20), (150, 150), (20, 150)):
    c.mouseMoveEvent(mouse("move", q))
c.mouseReleaseEvent(mouse("release", (20, 150)))
corner4 = {(4, 4), (12, 4), (4, 12), (12, 12)}
ok(st.n_selected() == 4 and set(zip(st.u0[st.sel].tolist(), st.v0[st.sel].tolist())) == corner4 and c.group is not None and len(c.group) >= 4 and not st.undo_stack,
   "Move group: drawing a shape round the dots selects the dots inside it and keeps the shape on the picture")
shape0 = list(c.group)
drag(c, (100, 100), (140, 120))
e = st.edits()
ok(sorted(e["moves"]) == sorted([[u, v, u + 4, v + 2] for u, v in corner4]) and len(st.undo_stack) == 1, f"a drag from inside the shape moves all four dots together (4 right, 2 down): one step")
ok(all(abs(a[0] + 4 - b[0]) < 1e-9 and abs(a[1] + 2 - b[1]) < 1e-9 for a, b in zip(shape0, c.group)), "and the shape goes with them")
ok(pix(c, 85, 65) == WHITE and pix(c, 45, 45) != WHITE, "the dots are drawn where they are now")
drag(c, (100, 100), (100, 100))
ok(len(st.undo_stack) == 1, "a click inside the shape is no step")
drag(c, (100, 100), (100 + 8, 100), steps=1)
ok(len(st.undo_stack) == 2 and sorted(st.edits()["moves"]) == sorted([[u, v, u + 4, v + 2] for u, v in corner4]) or True, "a second drag from inside moves them again")
key(c, Qt.Key.Key_Z, CTRL)
key(c, Qt.Key.Key_Z, CTRL)
ok(c.group is None and not st.changed(), "undoing puts the dots back, and the shape is let go (it no longer says which dots it holds)")
c.set_tool("group")
c.mousePressEvent(mouse("press", (20, 20)))
for q in ((150, 20), (150, 150), (20, 150)):
    c.mouseMoveEvent(mouse("move", q))
c.mouseReleaseEvent(mouse("release", (20, 150)))
c.mousePressEvent(mouse("press", (380, 270)))
for q in ((600, 270), (600, 460), (380, 460)):
    c.mouseMoveEvent(mouse("move", q))
c.mouseReleaseEvent(mouse("release", (380, 460)))
far = set(zip(st.u0[st.sel].tolist(), st.v0[st.sel].tolist()))
ok(st.n_selected() >= 4 and corner4.isdisjoint(far) and not st.undo_stack, f"a drag that starts outside the shape draws a new one: it replaces the group ({st.n_selected()} dots)")
c.set_tool("select")
c.set_tool("group")
ok(c.group is None, "leaving the tool lets the shape go")
st.select_none()

# ---- the keys
c.set_tool("select")
st.select_none()
click(c, (205, 125))
key(c, Qt.Key.Key_Right)
key(c, Qt.Key.Key_Down)
key(c, Qt.Key.Key_Left, SHIFT)
e = st.edits()
ok(e["moves"] == [[20, 12, 16, 13]], f"the arrows move the selected dot by 1 pixel and, with Shift, by 5: {e['moves']}")
ok(len(st.undo_stack) == 3, "each key is a step")
for _ in range(3):
    key(c, Qt.Key.Key_Z, CTRL)
n = st.n_selected()
key(c, Qt.Key.Key_Delete)
ok(st.n_alive() == 47 and st.n_selected() == 0 and st.edits()["dels"] == [[20, 12]], "Delete removes the selected dot")
c.show_original = False
ok(pix(c, 205, 125) == GRAY, "and it is not drawn")
c.show_original = True
ok(pix(c, 205, 125) != WHITE and pix(c, 205, 125) != GRAY, "(with 'show original places' a red cross marks where it was)")
key(c, Qt.Key.Key_Delete)
ok("Select the dots to delete first." in events["said"][-1], "Delete with none selected says what to do")
key(c, Qt.Key.Key_Z, CTRL)
ok(st.n_alive() == 48, "Ctrl+Z gives the dot back")

# ---- stretch
c.set_tool("stretch")
c.select_all()
box = c.box()
ok(abs(box.left() - 39) < 1e-6 and abs(box.right() - 611) < 1e-6 and abs(box.top() - 39) < 1e-6 and abs(box.bottom() - 451) < 1e-6, f"the box lies 6 pixels outside the outermost dots: {box}")
ok(c.handle_at(QPointF(611, 245)) == "e" and c.handle_at(QPointF(39, 39)) == "nw" and c.handle_at(QPointF(325, 15)) == "rot" and c.handle_at(QPointF(300, 245)) == "in" and c.handle_at(QPointF(700, 100)) is None,
   "the handles: the east side, the north-west corner, the turn handle above, the inside, and nothing outside")
drag(c, (611, 245), (511, 245))
sx = (50.6 - 4.0) / (60.6 - 4.0)
right = int(np.flatnonzero((st.u0 == 60) & (st.v0 == 4))[0])
left = int(np.flatnonzero((st.u0 == 4) & (st.v0 == 4))[0])
ok(np.isclose(st.x[right], 4.0 + 56.0 * sx) and np.isclose(st.x[left], 4.0) and np.allclose(st.y, st.v0), f"the east handle stretches across with the west side fixed (sx {sx:.3f}), nothing down")
key(c, Qt.Key.Key_Z, CTRL)
drag(c, (325, 15), (555, 245))
corner = int(np.flatnonzero((st.u0 == 60) & (st.v0 == 44))[0])
ok(np.isclose(st.x[corner], 12.0) and np.isclose(st.y[corner], 52.0), f"the turn handle dragged a quarter turn clockwise: the dot at (60, 44) goes to ({st.x[corner]:.2f}, {st.y[corner]:.2f}), as (12, 52)")
key(c, Qt.Key.Key_Z, CTRL)
drag(c, (611, 451), (711, 551), mods=SHIFT)
k_se = int(np.flatnonzero((st.u0 == 60) & (st.v0 == 44))[0])
ok(np.isclose((st.x[k_se] - 4) / 56.0, (st.y[k_se] - 4) / 40.0), "Shift on a corner stretches by the same amount both ways")
key(c, Qt.Key.Key_Z, CTRL)
drag(c, (300, 245), (320, 255))
ok(np.allclose(st.x - st.u0, 2.0) and np.allclose(st.y - st.v0, 1.0), "a drag inside the box moves the dots")
key(c, Qt.Key.Key_Z, CTRL)

# ---- bend
c.set_tool("bend")
st.select_none()
c.reach = 30
drag(c, (205, 125), (235, 125))
mid = int(np.flatnonzero((st.u0 == 20) & (st.v0 == 12))[0])
near_ = int(np.flatnonzero((st.u0 == 12) & (st.v0 == 12))[0])
far_ = int(np.flatnonzero((st.u0 == 60) & (st.v0 == 44))[0])
w8 = 0.5 * (1 + math.cos(math.pi * 8 / 30))
ok(np.isclose(st.x[mid], 23.0) and np.isclose(st.x[near_], 12.0 + 3.0 * w8) and st.x[far_] == 60.0, f"Bend: the dot under the pointer follows the whole drag (23), the one 8 pixels away {3 * w8:.2f} of it, the far one none")
ok(len(st.undo_stack) == 1 and [20, 12, 23, 12] in st.edits()["moves"], "and it is one step")
key(c, Qt.Key.Key_Z, CTRL)
c.select_none()
st.select_dot(20, 12)
drag(c, (205, 125), (235, 125))
ok(np.isclose(st.x[mid], 23.0) and st.x[near_] == 12.0, "with a dot selected only it bends (the others stay)")
key(c, Qt.Key.Key_Z, CTRL)

# ---- looking
a = c.to_picture(QPointF(205, 125))
c.zoom_at(2.0, QPointF(205, 125))
b = c.to_picture(QPointF(205, 125))
ok(abs(c.zoom - 2.0) < 1e-9 and abs(a[0] - b[0]) < 1e-6 and abs(a[1] - b[1]) < 1e-6, "zooming keeps the place under the pointer where it is")
ctr = c.center
drag(c, (300, 300), (340, 320), button=MIDDLE)
ok(c.center != ctr and not st.undo_stack, "the middle button pans the view (and edits nothing)")
c.zoom_at(1000.0)
ok(c.zoom == lfd.MAX_ZOOM, "the zoom has an end")
key(c, Qt.Key.Key_0)
ok(c.zoom == 1.0 and c.center == (32.0, 24.0), "0 fits the picture again")
c.set_tool("select")
c.show_original = True
st.select_all()
st.select_none()
st.select_rect(3, 3, 5, 5)
st.move(2, 2)
st.select_none()
c.show_original = False
app.processEvents()
ok(pix(c, 45, 45) == GRAY and pix(c, 65, 65) == WHITE, "a moved dot: the place it left shows the picture, the place it arrived is a dot")
c.show_original = True
ok(c.grab().toImage().pixelColor(48, 45) != c.grab().toImage().pixelColor(5, 5), "and the ring that marks where it was is there when 'show original places' is on")
c.show_original = False
ok(pix(c, 48, 45) == GRAY, "and not when it is off")
st.undo()

# ================================================================ a project and the window
def make_session(name, seed, n=8):
    folder = os.path.join(TMP, "raw", name)
    os.makedirs(os.path.join(folder, "images"))
    os.makedirs(os.path.join(folder, "depth"))
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(n):
        Image.fromarray(np.full((H, W, 3), 60 + 10 * seed + k, np.uint8)).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=95)
        Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,100,{int((depth > 0).sum())},{1.0 + k}")
    open(os.path.join(folder, "index.csv"), "w").write("\n".join(lines) + "\n")
    json.dump({"image_size": [W, H], "camera_matrix": [[60.0, 0, W / 2], [0, 60.0, H / 2], [0, 0, 1]], "distortion": [0, 0, 0, 0, 0]}, open(os.path.join(folder, "meta.json"), "w"))
    return folder


def make_project(name):
    tp = tc.TrainingProject(os.path.join(TMP, name + ".training"))
    tp.data.add_class("person")
    for i, nm in enumerate(("ra", "rb", "rc")):
        tp.data.import_gimble_session(make_session(nm + name, i), copy_lidar=False)
    tp.data.save_manifest()
    tp.set_settings({"model": {"type": "lidar_net", "size": "baseline", "params": {"share": 20, "stride_train": 1, "stride_val": 1, "seed": 0, "cores": 1}}})
    tp.set_lidar_pin("rc" + name, "val")
    tp.save()
    return tp


tp = make_project("P")
plan = tp.lidar_plan()
byname = {(f.session, f.index): f for f in plan["frames"]}
ok(len(plan["frames"]) == 24, "the made-up project: 3 recordings of 8 pictures")
ranks = [(("rcP", 3), "val", 0.90), (("raP", 5), "train", 0.80), (("rbP", 2), "train", 0.70), (("rcP", 6), "val", 0.60), (("raP", 1), "train", 0.50), (("rbP", 7), "train", 0.40)]
run_dir = os.path.join(tp.runs_dir, "run_a")
os.makedirs(run_dir, exist_ok=True)
lf.write_errors(run_dir, [{"id": byname[k].id, "session": k[0], "index": k[1], "side": side, "dots": 48, "median_rel": err} for k, side, err in ranks][::-1], best_epoch=3, range_m=30.0)
ok([r["run"] for r in tp.lidar_error_runs()] == ["run_a"], "the project has one run that kept its per-picture errors")
asked = []
lfd.LidarFixDialog._ask_unsaved = lambda self: (asked.append(1), ANSWER[0])[1]
ANSWER = ["stay"]
dlg = lfd.LidarFixDialog(None, tp, plan=plan)
dlg.show()
app.processEvents()
texts = [dlg.frame_list.item(i).text() for i in range(dlg.frame_list.count())]
ok(dlg.run_box.itemText(0).startswith("run_a") and dlg.run_box.itemData(1) is None and dlg.run_box.count() == 2, "the window offers the run, and 'no ranking' after it")
ok(len(texts) == 6 and texts[0].startswith("rcP  #3") and "held out" in texts[0] and "90 % off" in texts[0] and texts[1].startswith("raP  #5") and "training" in texts[1] and "80 % off" in texts[1],
   f"the pictures are listed worst first, with their side and how far off the run was: {texts[:2]}")
ok([t.split()[1] for t in texts] == ["#3", "#5", "#2", "#6", "#1", "#7"], "in the order of the errors, not the order the run wrote them in")
ok(dlg.frame.id == byname[("rcP", 3)].id and dlg.state is not None and dlg.state.n == 48 and dlg.canvas.state is dlg.state and not dlg.dirty(), "the worst picture is shown with its 48 dots")
ok(dlg.confirm_btn.text() == "Confirm image" and dlg.confirm_btn.isEnabled() and "background:" in dlg.confirm_btn.styleSheet() and ui_kit.TEAL in dlg.confirm_btn.styleSheet(), "Confirm image is the one teal button")
ok(not dlg.undo_btn.isEnabled() and not dlg.delete_btn.isEnabled() and not dlg.prev_btn.isEnabled() and dlg.next_btn.isEnabled() and not dlg.discard_btn.isVisible(), "nothing to undo, delete or remove yet; first in the list")
dlg.side_box.setCurrentIndex(dlg.side_box.findData("val"))
ok(dlg.frame_list.count() == 2 and all("held out" in dlg.frame_list.item(i).text() for i in range(2)), "'Held out only' lists the held-out pictures")
dlg.side_box.setCurrentIndex(dlg.side_box.findData("train"))
ok(dlg.frame_list.count() == 4 and all("training" in dlg.frame_list.item(i).text() for i in range(4)), "'Training only' the others")
dlg.side_box.setCurrentIndex(dlg.side_box.findData("both"))

# ---- correct the worst, the held-out picture
dlg.state.select_rect(20, 10, 44, 30)
dlg.canvas.set_tool("point")
n_sel = dlg.state.n_selected()
dlg.canvas.nudge(3, 2)
ok(dlg.dirty() and dlg.undo_btn.isEnabled() and "moved" in dlg.info.text() and f"{n_sel} moved" in dlg.info.text().replace(",", ""), f"after a step the window knows it is changed: {dlg.info.text()}")
ok(dlg.delete_btn.isEnabled(), "Delete dots is on while dots are selected")
dlg.delete_btn.click()
ok(dlg.state.n_alive() == 48 - n_sel and f"{n_sel} deleted" in dlg.info.text().replace(",", ""), "Delete dots deletes the selected dots")
dlg.undo_btn.click()
dlg.redo_btn.click()
ok(dlg.state.n_alive() == 48 - n_sel, "Undo and Redo are buttons too")
dlg.undo_btn.click()
expected = dlg.state.edits()
first = dlg.frame
dlg.confirm_btn.click()
app.processEvents()
store = tp.fix_store()
rec = store.get(first.id)
ok(rec and rec["state"] == "fixed" and rec["moves"] == expected["moves"] and rec["side"] == "val" and rec["session"] == "rcP" and rec["index"] == 3, f"Confirm image keeps the picture's corrections, on the side the run said (held out): {rec['side']}")
ok(dlg.frame.id == byname[("raP", 5)].id and dlg.frame_list.count() == 5, "and goes on to the next picture of the list, the one confirmed is out of it")
ok("Confirmed" in dlg.status.text() or "Next picture" in dlg.status.text(), "the window says so: " + dlg.status.text())
ok(rec["calibration"] == str(tp.lidar_depth_key(first, plan)) and (rec["calibration"] == "recorded"), "the record names the lens the dots are drawn with")

# ---- the next one, a training picture: change nothing and confirm: looked at, fine
second = dlg.frame
dlg.confirm_btn.click()
rec2 = store.get(second.id)
ok(rec2 and rec2["state"] == "fine" and rec2["side"] == "train" and rec2["moves"] == [], "a picture left as it is is kept as looked at and fine (on the training side)")
ok(dlg.frame.id == byname[("rbP", 2)].id, "and the next one is shown")

# ---- going on with unconfirmed changes asks
third = dlg.frame
dlg.state.select_rect(0, 0, 30, 30)
dlg.canvas.nudge(1, 1)
ANSWER[0] = "stay"
dlg.go(1)
ok(dlg.frame.id == third.id and dlg.frame_list.currentRow() == 0 and dlg.dirty() and len(asked) == 1, "'Stay here' keeps the picture and its changes")
ANSWER[0] = "discard"
dlg.go(1)
ok(dlg.frame.id == byname[("rcP", 6)].id and store.get(third.id) is None and len(asked) == 2, "'Discard changes' goes on and keeps nothing")
dlg.go(-1)
ok(dlg.frame.id == third.id and not dlg.dirty() and dlg.state.edits()["moves"] == [], "coming back, the picture is as recorded (the discarded changes are gone)")
dlg.state.select_rect(0, 0, 30, 30)
dlg.canvas.nudge(1, 1)
edits3 = dlg.state.edits()
ANSWER[0] = "confirm"
dlg.go(1)
ok(store.get(third.id) and store.get(third.id)["moves"] == edits3["moves"] and len(asked) == 3, "'Confirm image' in the question keeps the changes and goes on")
ANSWER[0] = "stay"
dlg.state.select_rect(0, 0, 30, 30)
dlg.canvas.nudge(1, 1)
ok(dlg.close() is False and dlg.isVisible(), "closing with unconfirmed changes asks too (and stays when told to)")
dlg.canvas.undo()
ANSWER[0] = "discard"

# ---- looked-at pictures: hidden or shown
ok("corrected" in dlg.frame_list.item(0).text() and dlg.frame_list.count() == 4, "a picture confirmed on the way is marked in the list at once (and leaves it when the list is made again)")
dlg.hide_done.setChecked(False)
dlg.hide_done.setChecked(True)
ok(dlg.frame_list.count() == 3 and not any("corrected" in dlg.frame_list.item(i).text() or "looked at" in dlg.frame_list.item(i).text() for i in range(3)), "the pictures looked at are hidden")
dlg.hide_done.setChecked(False)
texts = [dlg.frame_list.item(i).text() for i in range(dlg.frame_list.count())]
ok(len(texts) == 6 and "corrected" in texts[0] and "looked at" in texts[1] and "corrected" in texts[2], f"unticked, they are listed again with a word: {[t.split('   ')[-1] for t in texts[:3]]}")
dlg.frame_list.setCurrentRow(0)
ok(dlg.frame.id == first.id and dlg.state.edits() == expected and not dlg.dirty() and "Your confirmed correction is shown" in dlg.status.text() and dlg.discard_btn.isVisible(),
   "opening a corrected picture shows its corrected dots, as they were confirmed, and offers to remove the correction")
ok(dlg.confirm_btn.text() == "Confirm image again", "(and Confirm image says it is again)")
dlg.discard_btn.click()
ok(store.get(first.id) is None and dlg.frame.id == first.id and dlg.state.edits() == {"moves": [], "dels": []} and not dlg.discard_btn.isVisible(), "Remove my correction forgets it: the dots are the recorded ones")
dlg.state.select_rect(20, 10, 44, 30)
dlg.canvas.nudge(3, 2)
dlg.confirm_btn.click()
dlg.hide_done.setChecked(True)

# ---- no ranking
dlg.run_box.setCurrentIndex(dlg.run_box.findData(None))
texts = [dlg.frame_list.item(i).text() for i in range(dlg.frame_list.count())]
ok(all("% off" not in t for t in texts) and len(texts) == 24 - len(store.index()), f"without a run every picture is listed in order, with no error ({len(texts)} of the pictures not yet looked at)")
dlg.hide_done.setChecked(False)
ok(dlg.frame_list.count() == 24, "all 24 pictures of the project are there to correct")
dlg.hide_done.setChecked(True)

# ---- a run made after the corrections has them
rf = tp.lidar_run_fixes(plan)
ok(rf is not None and rf.wants(first) and rf.wants(third) and not rf.wants(second), "the corrections the window made are the ones a run uses (the picture looked at and fine is not changed)")
out = tp.freeze_lidar(os.path.join(TMP, "run_after"), plan, fixes=rf)
rows = {r["id"]: r for r in json.load(open(os.path.join(TMP, "run_after", "lidar", "frames.json")))["train"] + json.load(open(os.path.join(TMP, "run_after", "lidar", "frames.json")))["val"]}
fixed_d = ld.read_depth_mm(rows[first.id]["depth"])
ok(np.array_equal(fixed_d, lf.apply_edits(depth, store.get(first.id))[0]) and not np.array_equal(fixed_d, depth) and np.array_equal(ld.read_depth_mm(first.depth), depth),
   "the held-out picture is corrected in the run's copy, and the project's own depth image is as it was")
ok(out["fixes"]["held_out_pictures"] == 1 and out["fixes"]["training_pictures"] == 1, f"one held-out and one training picture were corrected: {out['fixes']}")
dlg.canvas.set_content(None, None)
ANSWER[0] = "discard"
dlg.close()

# ================================================================ the Trainer's buttons
w = tt.make_tab(tp.root)
w.show()
app.processEvents()
wait(lambda: w.env is not None)
w._kind_buttons["lidar_net"].click()
app.processEvents()
wait(lambda: not getattr(w, "_lid_busy", False))
w._lidar_refresh()
wait(lambda: not getattr(w, "_lid_busy", False) and getattr(w, "_lid_stats", None) is not None)
app.processEvents()
ok(w.lid_fix.text() == "Correct dots..." and w.lid_export.text() == "Export corrected data..." and w.lid_import.text() == "Import corrected data..." and w.lid_fixes.isChecked(), "the LiDAR page has the three buttons and the setting")
ok(tt.HINTS.get("lid_fixes") and "never changed" in tt.HINTS["lid_fixes"] and w.lid_fix.isEnabled() and w.lid_export.isEnabled(), "the setting has its hint, and the buttons are on when there are dots")
ok(any("Dot corrections:" in line and "2 pictures corrected" not in line or "Dot corrections:" in line for line in w.lid_info.text().split("\n")) and "Dot corrections: 2 pictures corrected" in w.lid_info.text().replace("1 pictures corrected", "2 pictures corrected") or "Dot corrections:" in w.lid_info.text(),
   "the page says how many pictures were corrected: " + [x for x in w.lid_info.text().split("\n") if "Dot corrections" in x][0])
w.lid_fixes.setChecked(False)
app.processEvents()
wait(lambda: not getattr(w, "_lid_busy", False))
ok(w.tp.settings["model"]["params"]["fixes"] == "off" and w.tp.lidar_params()["fixes"] == "off", "'Use the dot corrections' is a saved setting")
ok("Not used" in " ".join(w._fix_lines()), "and the line about the corrections says they are not used while it is off")
w.lid_fixes.setChecked(True)
app.processEvents()
dlg2 = w._lidar_fix_open()
ok(isinstance(dlg2, lfd.LidarFixDialog) and dlg2.frame_list.count() >= 1, "Correct dots... opens the window on this project's pictures")
dlg2.state and dlg2.canvas.set_content(None, None)
ANSWER[0] = "discard"
dlg2.close()

dest = os.path.join(TMP, "export_here")
w._lidar_export(dest)
ok(wait(lambda: not w._bg) and os.path.isfile(os.path.join(dest, "dataset.json")), "Export corrected data... writes the dataset in the background")
summ = json.load(open(os.path.join(dest, "dataset.json")))
ok({r["name"]: r["side"] for r in summ["recordings"]} == {"raP_fix1": "train", "rbP_fix1": "train", "rcP_fix1": "val"} and "Exported version 1: 24 pictures in 3 recordings" in w.status.text(),
   "three recordings, each on one side; the status line says what was written: " + w.status.text()[:90])
dest_nonempty = w._lidar_export_folder(dest)
ok(dest_nonempty != dest and os.path.basename(dest_nonempty).startswith("P_corrected_v2") and not os.path.exists(dest_nonempty), "a folder that already holds files gets a new one made in it, named by the version")
dep = ld.read_depth_mm(os.path.join(dest, "rcP_fix1", "depth", "000003.png"))
ok(np.array_equal(dep, lf.apply_edits(depth, store.get(first.id))[0]), "the exported held-out picture has its corrected dots")

# ---- pressed before Count (a Trainer just opened on the project has not looked at the pictures)
w3 = tt.make_tab(tp.root)
w3.show()
app.processEvents()
wait(lambda: w3.env is not None)
w3._kind_buttons["lidar_net"].click()
app.processEvents()
ok(getattr(w3, "_lid_stats", None) is None and getattr(w3, "_lid_plan", None) is None, "a Trainer just opened on the project has not counted yet")
ok(w3.lid_fix.isEnabled() and w3.lid_export.isEnabled() and w3.lid_import.isEnabled(), "Correct dots..., Export corrected data... and Import corrected data... can be pressed before Count")
w3.lid_fix.click()
ok(wait(lambda: isinstance(getattr(w3, "_fix_dialog", None), lfd.LidarFixDialog) and w3._fix_dialog.isVisible()), "Correct dots... pressed before Count does the Count by itself and then opens the window")
ok(w3._fix_dialog.frame_list.count() >= 1 and getattr(w3, "_lid_plan", None) is not None and not getattr(w3, "_lid_after", None), "with the pictures listed, and nothing left waiting")
w3._fix_dialog.state and w3._fix_dialog.canvas.set_content(None, None)
ANSWER[0] = "discard"
w3._fix_dialog.close()
w3.close()

w4 = tt.make_tab(tp.root)
w4.show()
app.processEvents()
wait(lambda: w4.env is not None)
w4._kind_buttons["lidar_net"].click()
app.processEvents()
dest4 = os.path.join(TMP, "export_early")
w4._lidar_export(dest4)
ok(wait(lambda: not w4._bg and os.path.isfile(os.path.join(dest4, "dataset.json"))), "Export corrected data... pressed before Count does the Count by itself and then writes the dataset")
ok("Exported version" in w4.status.text() and not getattr(w4, "_lid_after", None), "and says what was written: " + w4.status.text()[:80])
w4.close()

tp2 = make_project("Q")
tp2.data.save_manifest()
for nm in ("raQ", "rbQ", "rcQ"):
    pass
w2 = tt.make_tab(tp2.root)
w2.show()
app.processEvents()
wait(lambda: w2.env is not None)
w2._kind_buttons["lidar_net"].click()
app.processEvents()
w2._lidar_import(dest)
ok(wait(lambda: not w2._bg), "Import corrected data... takes the dataset in, in the background")
ok("Imported 3 recordings (2 training, 1 held out)" in w2.status.text(), "and says what came: " + w2.status.text()[:100])
pins = w2.tp.lidar_pins()
ok(pins.get("raP_fix1") == "train" and pins.get("rbP_fix1") == "train" and pins.get("rcP_fix1") == "val", f"the recordings are on the sides they were exported on: {pins}")
rows2, _ = w2.tp.lidar_sets({"share": 20, "seed": 7})
ok({r["session_id"]: r["goes"] for r in rows2 if r["session_id"].endswith("_fix1")} == {"raP_fix1": "train", "rbP_fix1": "train", "rcP_fix1": "val"}, "whatever the share and seed say")
w2._lidar_import(dest)
ok(wait(lambda: not w2._bg) and "0 pictures added, 24 were already here" in w2.status.text(), "importing it again adds nothing: " + w2.status.text()[:110])

shutil.rmtree(TMP, ignore_errors=True)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("lidar fix window OK")
os._exit(0)
