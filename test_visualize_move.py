"""Visualize: moving cameras and the spot light in the Previs view with the mouse (VIS-5).
The maths (vis_move.py: rays, axes, planes, hit tests, Grab), then the window: handles and glyphs under the mouse, a drag along an axis / in a plane / free, X Y Z held while
dragging, Esc, the target lock (a camera that swings round its target, one that moves with its aim), selection by a click, the fields of the left panel following, the
setting kept in the project, and the real mouse hook driven by mouse and key events."""
import os, tempfile, math
_ud = os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()
open(os.path.join(_ud, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation"]}')
import addons
addons.NOT_RELEASED = ()
addons.startup()
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import numpy as np
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QKeyEvent, QMouseEvent
from PyQt6.QtWidgets import QApplication, QMessageBox
app = QApplication([])
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
import pm_model as pm, sk_tools as sk, render_studio as st, vis_glyphs as vg, vis_move as vm


def close(a, b, tol=1e-6):
    return np.allclose(np.asarray(a, float), np.asarray(b, float), atol=tol)


# ---------------------------------------------------------------- the maths, with no window
o, a = np.array([0.0, 0.0, 0.0]), np.array([1.0, 0.0, 0.0])
assert abs(vm.along_axis(o, a, np.array([5.0, 3.0, 9.0]), np.array([0.0, 0.0, -1.0])) - 5.0) < 1e-9, "the point of the X axis nearest to a ray straight down at x = 5"
assert vm.along_axis(o, a, np.array([0.0, 3.0, 9.0]), np.array([1.0, 0.0, 0.0])) == 0.0, "a ray along the axis says nothing"
assert close(vm.on_plane(np.array([1.0, 2.0, 9.0]), np.array([0.0, 0.0, -1.0]), np.array([0.0, 0.0, 4.0]), np.array([0.0, 0.0, 1.0])), [1.0, 2.0, 4.0])
assert vm.on_plane(np.array([0.0, 0.0, 9.0]), np.array([1.0, 0.0, 0.0]), np.zeros(3), np.array([0.0, 0.0, 1.0])) is None, "a ray along the plane never meets it"
assert abs(vm.seg_dist((0, 5), (-10, 0), (10, 0)) - 5.0) < 1e-9 and abs(vm.seg_dist((20, 0), (-10, 0), (10, 0)) - 10.0) < 1e-9 and vm.seg_dist((3, 0), (3, 0), (3, 0)) == 0.0
sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
assert vm.in_quad((5, 5), sq) and vm.in_quad((5, 5), sq[::-1]) and not vm.in_quad((15, 5), sq)

# ---------------------------------------------------------------- the window
tmp = tempfile.mkdtemp()
d = pm.Document(); sk0 = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m_ = d.models[sk0["id"]]
sk.add_rect_corner(m_, (0, 0), (60, 20)); sk.solve_model(m_); d.store_sketch(sk0["id"])
d.add(pm.new_feature("extrude", sketch=sk0["id"], depth="40")); d.rebuild()
pa = os.path.join(tmp, "plate.gpd"); open(pa, "w").write(d.to_json())
w = st.RenderStudio(); w.resize(1300, 850); w.open_any(pa); w.show()
for _ in range(6):
    app.processEvents()
P = w.proj
P["sun"]["on"] = True; P["spot"]["on"] = True
P["spot"]["pos"] = [-150.0, 95.0, 215.0]; P["spot"]["target"] = [30.0, 10.0, 20.0]
P["cameras"][:] = [dict(name="Iso", origin=[269.85, -241.82, 212.88], target=[30.0, 10.0, 20.0], up=[0, 0, 1], fov=35.0),
                   dict(name="Front", origin=[30.0, -300.0, 20.0], target=[30.0, 10.0, 20.0], up=[0, 0, 1], fov=35.0, lock=False)]
w.fill_cameras(); w.cur_cam = 0; w.cam_selected(0); w.sel = ("cam", 0)
w.mode_clicked("previs"); w.show_step("cameras")
w.pl.camera_position = [(-330.0, -660.0, 440.0), (105.0, -50.0, 95.0), (0, 0, 1)]
w.pl.camera.view_angle = 34.0
w.draw_scene()
ed = w.ed
cams = P["cameras"]


def scr(Pt):
    return tuple(float(v) for v in ed.to_screen(Pt)[0])


def basis():
    return vg.Basis.of(w.pl)


def gl_now():
    return vg.handle_size(basis(), w.pl.camera.view_angle)


def part_pos(part, k=0.6):
    """a pixel on a part of the handles at the selected thing"""
    o = w.sel_pos()
    gl = gl_now()
    E = np.eye(3)
    if part == "free":
        return scr(o)
    if isinstance(part, int):
        return scr(o + E[part] * k * gl)
    i = part[1]
    j, k_ = [(1, 2), (2, 0), (0, 1)][i]
    return scr(o + (E[j] + E[k_]) * 0.3 * gl)


# ---- the hit test of the handles
O = w.sel_pos()
assert close(O, cams[0]["origin"])
for part in ("free", 0, 1, 2, ("p", 0), ("p", 1), ("p", 2)):
    assert vm.hit_handles(ed, O, gl_now(), basis(), *part_pos(part)) == part, part
x, y = part_pos(0)
assert vm.hit_handles(ed, O, gl_now(), basis(), x + 200, y + 200) is None, "away from the handles: nothing"
assert w.handles_pos() is not None
assert vm.hit_handles(ed, O, gl_now() * 2, basis(), *part_pos(0, 1.0)) is not None
# the handles keep their size on the screen whatever the zoom
pos0 = np.array(w.pl.camera_position[0], float); foc0 = np.array(w.pl.camera_position[1], float)
g1 = gl_now()
w.pl.camera_position = [tuple(foc0 + (pos0 - foc0) * 0.5), tuple(foc0), (0, 0, 1)]
assert abs(gl_now() / g1 - 0.5) < 1e-6
w.pl.camera_position = [tuple(pos0), tuple(foc0), (0, 0, 1)]

# ---- picking a glyph
groups = w.pick_groups()
keys = [k for k, _s, _p in groups]
assert ("cam", 0) in keys and ("cam", 1) in keys and ("tgt", 0) in keys and ("tgt", 1) not in keys and ("spot",) in keys and ("sun",) in keys and ("spt",) not in keys
diag = w.scene_info["diag"]
asp = P["render"]["width"] / P["render"]["height"]
fseg = vg.camera_segments(cams[1], asp, diag)[4]
mid = (np.array(fseg[0]) + np.array(fseg[1])) / 2
assert vm.pick_glyph(ed, groups, *scr(mid)) == ("cam", 1), "a click on a camera's line takes that camera"
assert vm.pick_glyph(ed, groups, *scr(cams[0]["target"])) == ("tgt", 0), "the target cross"
assert vm.pick_glyph(ed, groups, *scr(P["spot"]["pos"])) == ("spot",), "the spot light's icon"
assert vm.pick_glyph(ed, groups, scr(mid)[0] + 300, scr(mid)[1] + 250) is None

# ---- Grab: free (in the view plane), along an axis, in a plane; changing the mode carries on from where the point is
b = basis()
g = vm.Grab(ed, b.fw, O, *scr(O))
p1 = g.move(scr(O)[0] + 30, scr(O)[1])
assert np.linalg.norm(p1 - O) > 1.0 and abs(float((p1 - O) @ b.fw)) < 1e-6, "free: it stays in the plane across the view"
assert close(vm.Grab(ed, b.fw, O, *scr(O)).move(*scr(O)), O), "no move, no jump"
g = vm.Grab(ed, b.fw, O, *part_pos(0), mode=0)
p2 = g.move(part_pos(0)[0] + 40, part_pos(0)[1] - 25)
assert close(p2[1:], O[1:]) and abs(p2[0] - O[0]) > 1.0, "along X: only x changes"
g.set_mode(1, part_pos(0)[0] + 40, part_pos(0)[1] - 25)
assert close(g.pos, p2), "a key goes down: nothing jumps"
p3 = g.move(part_pos(0)[0] + 40, part_pos(0)[1] - 25)
assert close(p3, p2), "the mouse has not moved: the point has not either"
g = vm.Grab(ed, b.fw, O, *part_pos(("p", 2)), mode=("p", 2))
p4 = g.move(part_pos(("p", 2))[0] + 30, part_pos(("p", 2))[1] + 20)
assert abs(p4[2] - O[2]) < 1e-6 and np.linalg.norm(p4 - O) > 1.0, "in the plane across Z: z stays"

# ---- a drag with the handles, through the window's own methods: a camera with a target lock swings round its target (the target stays), the fields follow
T0 = np.array(cams[0]["target"], float)
x0, y0 = part_pos(0)
stt = w.move_begin(x0, y0, None)
assert stt is not None and stt["key"] == ("cam", 0) and stt["mode0"] == 0
w.move_drag(stt, x0 + 40, y0 - 10, None)
c0 = cams[0]
assert close(c0["origin"][1:], O[1:]) and abs(c0["origin"][0] - O[0]) > 1.0 and close(c0["target"], T0), "an X handle: only x changes, the target stays"
assert abs(w.cam_o[0].value() - c0["origin"][0]) < 1e-6, "the position box of the left panel follows"
assert w.axis_note == (0, "Move along X") and w.hot == 0
w.move_drag(stt, x0 + 40, y0 - 10, 2)                                         # Z held: carries on from here, along Z
assert w.axis_note == (2, "Move along Z")
zz = list(c0["origin"])
w.move_drag(stt, x0 + 40, y0 - 60, 2)
assert close(c0["origin"][:2], zz[:2]) and abs(c0["origin"][2] - zz[2]) > 1.0, "Z held: only z changes, wherever the mouse goes"
w.move_drag(stt, x0 + 40, y0 - 60, None)                                       # key let go: back to the handle's own axis (X)
assert w.axis_note == (0, "Move along X")
w.move_end(stt)
assert w.dirty and w.axis_note is None and w.hot is None and close(c0["target"], T0)
# the camera still looks at its target: its glyph has a direction
assert vg.camera_glyph(c0, asp, diag, True)

# ---- Esc: everything goes back
before = [list(c0["origin"]), list(c0["target"]), list(P["spot"]["pos"])]
x0, y0 = part_pos("free")
stt = w.move_begin(x0, y0, None)
assert stt["mode0"] is None and stt["key"] == ("cam", 0), "the centre circle moves freely"
w.move_drag(stt, x0 + 80, y0 + 40, None)
assert not close(cams[0]["origin"], before[0])
w.move_cancel(stt)
assert close(cams[0]["origin"], before[0]) and close(cams[0]["target"], before[1]) and abs(w.cam_o[0].value() - before[0][0]) < 1e-6 and w.axis_note is None

# ---- a camera without a target lock: camera and aim move together (the same way, the same distance)
w.set_sel(("cam", 1))
assert w.cur_cam == 1 and w.steps.current_key() == "cameras" and not w.cam_lock.isChecked() and not w.tool_lock.isChecked()
c1 = cams[1]
O1, T1 = np.array(c1["origin"], float), np.array(c1["target"], float)
x0, y0 = part_pos(1)
stt = w.move_begin(x0, y0, None)
w.move_drag(stt, x0 + 35, y0 + 15, None)
dO, dT = np.array(c1["origin"]) - O1, np.array(c1["target"]) - T1
assert np.linalg.norm(dO) > 1.0 and close(dO, dT) and abs(dO[0]) < 1e-6 and abs(dO[2]) < 1e-6, "an unlocked camera moves with its aim"
w.move_end(stt)
assert w.sel_pos() is not None and close(w.sel_pos(), c1["origin"])
# lock it again: the target is where the aim point is now, and the camera swings round it from now on
w.tool_lock.setChecked(True)
assert c1.get("lock") is True and w.cam_lock.isChecked(), "the switch in the view and the box in the panel are one setting"
w.cam_lock.setChecked(False)
assert c1.get("lock") is False and not w.tool_lock.isChecked()
w.cam_lock.setChecked(True)

# ---- dragging the target: the camera stays, its direction follows
w.set_sel(("cam", 0))
w.set_sel(("tgt", 0))
assert w.sel == ("tgt", 0) and close(w.sel_pos(), cams[0]["target"])
O0 = list(cams[0]["origin"]); T0 = np.array(cams[0]["target"], float)
x0, y0 = part_pos(2)
stt = w.move_begin(x0, y0, None)
assert stt["key"] == ("tgt", 0)
w.move_drag(stt, x0 + 10, y0 - 45, None)
assert close(cams[0]["origin"], O0) and abs(cams[0]["target"][2] - T0[2]) > 1.0 and close(np.array(cams[0]["target"])[:2], T0[:2]), "the target moves along Z, the camera does not"
assert abs(w.cam_t[2].value() - cams[0]["target"][2]) < 1e-6
w.move_cancel(stt)
assert close(cams[0]["target"], T0)
# a camera with the lock off has no target to take
cams[1]["lock"] = False; w.draw_scene()
assert ("tgt", 1) not in [k for k, _s, _p in w.pick_groups()]
cams[1]["lock"] = True
w.set_sel(("cam", 0))

# ---- the spot light: moved by its glyph or its handles, its aim point likewise
w.set_sel(("spot",))
assert w.steps.current_key() == "spot" and w.sel_pos() is not None and close(w.sel_pos(), P["spot"]["pos"]) and not w.tool_lock.isEnabled()
S0, ST0 = list(P["spot"]["pos"]), list(P["spot"]["target"])
x0, y0 = part_pos(0)
stt = w.move_begin(x0, y0, None)
w.move_drag(stt, x0 + 30, y0, None)
assert close(P["spot"]["target"], ST0) and abs(P["spot"]["pos"][0] - S0[0]) > 1.0 and close(P["spot"]["pos"][1:], S0[1:]), "the spot light's lamp moves, what it aims at stays"
assert abs(w.sp_pos[0].value() - P["spot"]["pos"][0]) < 1e-6
w.move_end(stt)
w.set_sel(("spt",))
assert w.sel == ("spt",) and close(w.sel_pos(), P["spot"]["target"])
x0, y0 = part_pos(1)
stt = w.move_begin(x0, y0, None)
w.move_drag(stt, x0 - 30, y0 + 5, None)
assert close(P["spot"]["pos"], [P["spot"]["pos"][0], S0[1], S0[2]], 1e3) and not close(P["spot"]["target"], ST0)
w.move_end(stt)
P["spot"]["on"] = False; w.draw_scene()
assert w.handles_pos() is None, "a spot light that is off has no handles"
P["spot"]["on"] = True; w.draw_scene()

# ---- the sun is selected by a click but cannot be moved (its place comes from the date, time and place)
w.set_sel(("sun",))
assert w.steps.current_key() == "sun" and w.handles_pos() is None
sx, sy = scr(vg.sun_position(w.scene_info["cen"], w.scene_info["sun_v"], diag))
assert w.move_begin(sx, sy, None) is None and w.sel == ("sun",)
w.set_sel(("cam", 0))
assert w.steps.current_key() == "cameras"

# ---- a click on a glyph selects it (and shows its page); a click on nothing changes nothing
fseg = vg.camera_segments(cams[1], asp, diag)[4]
mx, my = scr((np.array(fseg[0]) + np.array(fseg[1])) / 2)
w.move_click(mx, my)
assert w.sel == ("cam", 1) and w.cur_cam == 1 and w.cam_list.currentRow() == 1
w.move_click(5, 5)
assert w.sel == ("cam", 1)
w.set_sel(("cam", 0))
# a step of the ribbon says what is selected; the selected camera follows the list
w.show_step("spot"); assert w.sel == ("spot",)
w.show_step("cameras"); assert w.sel == ("cam", 0)
w.cam_list.setCurrentRow(1); assert w.sel == ("cam", 1) and w.cur_cam == 1
w.cam_list.setCurrentRow(0)

# ---- no handles and no moves while looking through a camera, with Move off, or in Preview
assert w.move_active()
w.tool_move.setChecked(False); assert not w.move_active() and w.handles_pos() is None and "Move is off" in w.hint_text()
w.tool_move.setChecked(True)
w.view_cam = 0; assert not w.move_active(); w.view_cam = -1
w.set_mode("preview"); assert not w.move_active(); w.set_mode("previs"); assert w.move_active()

# ---- the real mouse hook: mouse and key events
iw = w.pl.interactor if hasattr(w.pl, "interactor") else w.pl
H = iw.height()


def qpt(px, py):
    r = iw.devicePixelRatioF()
    return QPointF(px / r, H - 1 - py / r)


def mouse(kind, px, py, button=Qt.MouseButton.LeftButton, down=True):
    buttons = button if down else Qt.MouseButton.NoButton
    ev = QMouseEvent(kind, qpt(px, py), qpt(px, py), button if kind != QEvent.Type.MouseMove else Qt.MouseButton.NoButton, buttons, Qt.KeyboardModifier.NoModifier)
    return w.mover.eventFilter(iw, ev)


def key(k, press=True):
    ev = QKeyEvent(QEvent.Type.KeyPress if press else QEvent.Type.KeyRelease, k, Qt.KeyboardModifier.NoModifier)
    return w.mover.eventFilter(iw, ev)


O = np.array(cams[0]["origin"], float)
x0, y0 = part_pos(0)
mouse(QEvent.Type.MouseButtonPress, x0, y0)
mouse(QEvent.Type.MouseMove, x0 + 2, y0)                                       # not yet a drag (4 pixels)
assert w.mover.state is None and close(cams[0]["origin"], O)
mouse(QEvent.Type.MouseMove, x0 + 40, y0 - 12)
assert w.mover.state is not None and abs(cams[0]["origin"][0] - O[0]) > 1.0 and close(cams[0]["origin"][1:], O[1:])
key(Qt.Key.Key_Z)                                                              # hold Z
mouse(QEvent.Type.MouseMove, x0 + 40, y0 - 70)
assert w.axis_note[0] == 2 and abs(cams[0]["origin"][2] - O[2]) > 1.0
key(Qt.Key.Key_Z, False)
mouse(QEvent.Type.MouseButtonRelease, x0 + 40, y0 - 70)
assert w.mover.state is None and w.dirty and w.axis_note is None
O2 = list(cams[0]["origin"])
# Esc during a drag
x0, y0 = part_pos(2)
mouse(QEvent.Type.MouseButtonPress, x0, y0)
mouse(QEvent.Type.MouseMove, x0 + 30, y0 - 50)
assert w.mover.state is not None and not close(cams[0]["origin"], O2)
key(Qt.Key.Key_Escape)
assert w.mover.state is None and close(cams[0]["origin"], O2)
mouse(QEvent.Type.MouseButtonRelease, x0 + 30, y0 - 50)
assert close(cams[0]["origin"], O2), "the release after Esc changes nothing"
# a drag that starts on nothing moves nothing (the view's own mouse is the middle button)
mouse(QEvent.Type.MouseButtonPress, 20, 20)
mouse(QEvent.Type.MouseMove, 120, 90)
assert w.mover.state is None and close(cams[0]["origin"], O2)
mouse(QEvent.Type.MouseButtonRelease, 120, 90)
# a click on a camera selects it
mx, my = scr((np.array(fseg[0]) + np.array(fseg[1])) / 2)
mouse(QEvent.Type.MouseButtonPress, mx, my); mouse(QEvent.Type.MouseButtonRelease, mx, my)
assert w.sel == ("cam", 1)
# with Move off the hook does nothing
w.set_sel(("cam", 0)); w.tool_move.setChecked(False)
x0, y0 = part_pos(0) if False else (mx, my)
mouse(QEvent.Type.MouseButtonPress, mx, my); mouse(QEvent.Type.MouseMove, mx + 60, my + 60); mouse(QEvent.Type.MouseButtonRelease, mx + 60, my + 60)
assert w.sel == ("cam", 0) and w.mover.state is None
w.tool_move.setChecked(True)
# the hover lights the part under the mouse
w.set_sel(("cam", 0))
xh, yh = part_pos(1)
mouse(QEvent.Type.MouseMove, xh, yh, down=False)
assert w.hot == 1
mouse(QEvent.Type.MouseMove, xh + 300, yh + 250, down=False)
assert w.hot is None
# the view's own middle button and wheel are never taken
assert mouse(QEvent.Type.MouseButtonPress, xh, yh, Qt.MouseButton.MiddleButton) is False

# ---- the target lock is kept in the project (and a project without it still opens, locked)
P["cameras"][1]["lock"] = False
fd = os.path.join(tmp, "m.gpv")
st.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (fd, ""))
assert w.save_project()
os.remove(pa)
w2 = st.RenderStudio(); w2.open_any(fd)
assert [c.get("lock", True) for c in w2.proj["cameras"]][:2] == [True, False]
w2.cam_selected(1); assert not w2.cam_lock.isChecked() and not w2.tool_lock.isChecked()
w2.cam_selected(0); assert w2.cam_lock.isChecked()
old = dict(P["cameras"][0]); old.pop("lock", None)
w2.proj["cameras"][0] = old; w2.cam_selected(0); assert w2.cam_lock.isChecked() and w2.draw_scene() is None, "a camera saved before the lock existed is locked"
w.shutdown(); w2.shutdown()
print("visualize move OK")
