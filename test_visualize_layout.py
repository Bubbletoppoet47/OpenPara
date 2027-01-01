"""Visualize, the layout round of Jan 2027 (VIS-12): the ribbon icons, the part window's view cube and compass in place of the axis gizmo, no corner buttons or hint
line in the view, the floor as a fold of Scene (Auto), typed numbers instead of sliders, no gray text, the Cameras page (list as tall as its cameras, the five
buttons in the row of Look through / Set from current view, Move and Target lock in Camera details), and the plainer wording."""
import os, tempfile
_ud = os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()     # a fresh copy of the add-on from addons_src (the others are left out: no downloads)
open(os.path.join(_ud, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation"]}')
import addons
addons.NOT_RELEASED = ()
addons.startup()
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import numpy as np
from PyQt6.QtCore import QEvent, QPoint, QPointF, QSize, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QDoubleSpinBox, QLabel, QMessageBox, QPushButton, QSlider, QToolButton
app = QApplication([])
MSGS = []
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.No)     # "re-aim the cameras?": no
import pm_model as pm, sk_tools as sk, gpd_app, icon_kit, render_studio as st, vis_icons

N = [0]


def ok(c, msg=""):
    N[0] += 1
    assert c, msg


def pump(n=6):
    for _ in range(n):
        app.processEvents()


def gray(root):
    """the labels under `root` that are the gray note style and say something"""
    return [l_.text() for l_ in root.findChildren(QLabel) if "53647c" in l_.styleSheet() and l_.text().strip()]


tmp = tempfile.mkdtemp()


def make_part(name, rect, depth, material=None):
    d = pm.Document()
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    sk.add_rect_corner(m, rect[0], rect[1]); sk.solve_model(m); d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth=str(depth))); d.rebuild()
    if material:
        d.material = {"name": material, "density": 7800}
    p = os.path.join(tmp, name); open(p, "w").write(d.to_json()); return p


plate = make_part("plate.gpd", ((0, 0), (60, 20)), 40)
w = st.RenderStudio(); w.resize(1300, 850); w.open_any(plate); w.show(); pump()
P = w.proj
ok(P and len(w.bodies) == 1 and w.pl is not None)

# ================================================================ 1. the icons of the ribbon and of the list buttons
vis_icons.register()
want = ["scene", "appearance", "sun", "spot", "cameras", "previs", "preview", "render"]
ok([k for _s, k in vis_icons.STEPS] == [f"vz_{s}" for s in want], "the floor has no step and no icon")
ok(not icon_kit.has("vz_floor"), "(the old floor icon is gone)")
for key in ("cl_add", "cl_del", "cl_up", "cl_dn", "cl_more"):
    ok(icon_kit.has("vz_" + key) and not vis_icons.icon(key, 22).isNull(), key)
ok(w.ribbon.keys() == ["scene", "appearance", "sun", "spot", "cameras", "render"] and w.ribbon.button("sun").text().replace("\n", " ") == "Environment", "the ribbon: Environment, no Floor")
ok(all(not w.ribbon.button(k).icon().isNull() for k in w.ribbon.keys()), "every step has its icon")

# ================================================================ 2. the view: the part window's cube (top right) and compass (bottom left), no gizmo, no corner buttons, no hint line
ok(w.nav is not None and w.nav.cube is not None, "the view cube of the Part window")
w.draw_scene(); pump()
def compasses():
    return [a for k, a in w.pl.renderer.actors.items() if k.startswith("vtkActor2D(")]      # (the unnamed 2D actor of add_axes; the helpers are named vh_ / vl_)


comp = compasses()
ok(len(comp) == 1 and not comp[0].GetPickable(), "one compass, and nothing can pick it")
w.draw_scene(); w.draw_scene()
ok(len(compasses()) == 1, "redrawing the scene does not pile up compasses")
ok(not any(hasattr(w, n) for n in ("tool_move", "tool_lock", "hint_text", "drag_text")), "no corner buttons, no hint line")
ok(not w.pl.interactor.findChildren(QPushButton), "no buttons on the view")
w.axis_note = (0, "Move along X"); w.view_overlay.update(); img = w.view_overlay.grab().toImage()
ok(not img.isNull(), "the overlay still draws the axis a drag is locked to")
H_, W_ = img.height(), img.width()
painted = sum(1 for yy in range(0, H_, 2) for xx in range(0, W_, 2) if img.pixelColor(xx, yy).alpha() > 0)
ok(painted > 0, "the note at the top is there")
w.axis_note = None; w.view_overlay.update(); img = w.view_overlay.grab().toImage()
ok(all(img.pixelColor(xx, yy).alpha() == 0 for yy in range(0, img.height(), 3) for xx in range(0, img.width(), 3)), "nothing else is drawn on it (no gizmo, no hint text)")

# a real left click on the view cube, through the event filters in their real order (the move hook is the last one installed, so it sees the mouse first)
w.mode_clicked("previs"); w.show_step("cameras"); pump()
iw = w.pl.interactor
cube = w.nav.cube
cam = w.pl.camera
cam.SetPosition(-330.0, -660.0, 440.0); cam.SetFocalPoint(105.0, -50.0, 95.0); cam.SetViewUp(0, 0, 1); w.pl.render(); pump()
r = iw.devicePixelRatioF()
b0 = cube.box
target = None
for py in range(int(b0[1]), int(b0[3]), 3):
    for px in range(int(b0[0]), int(b0[2]), 3):
        if cube.hit(px, py) == ("face", "Top"):
            target = (px, py); break
    if target:
        break
ok(target is not None, "the Top face of the cube can be found on the screen")
pt = QPointF(target[0] / r, iw.height() - 1 - target[1] / r)


def click(kind, button=Qt.MouseButton.LeftButton, down=True):
    ev = QMouseEvent(kind, pt, pt, button, button if down else Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(iw, ev)


sel0 = w.sel
click(QEvent.Type.MouseButtonPress); click(QEvent.Type.MouseButtonRelease, down=False); pump()
d = np.array(cam.GetPosition()) - np.array(cam.GetFocalPoint())
d /= np.linalg.norm(d)
ok(d[2] > 0.99, f"a click on the Top face of the cube looks from above now ({d})")
ok(w.mover.state is None and w.sel == sel0, "the press on the cube did not take or select a camera behind it")

# ================================================================ 3. the Scene page: Vertical orientation, the Floor fold with Auto
ok(w.s_scene.form.labelForField(w.up_combo).text() == "Vertical orientation", "was: Up direction of the model")
fl = w.fold_floor
ok(fl.btn.text() == "Floor" and fl.is_open(), "the Floor fold on the Scene page, open")
ok(w.fl_on.text() == "On" and w.fl_auto.text() == "Auto", "")
labels = [fl.form.itemAt(i, fl.form.ItemRole.LabelRole).widget().text() for i in range(fl.form.rowCount()) if fl.form.itemAt(i, fl.form.ItemRole.LabelRole) is not None]
ok(labels[-2:] == ["Roughness", "Colour"] and labels[0].startswith("Height"), f"Height, Roughness, Colour last: {labels}")
ok(isinstance(w.fl_rough, QDoubleSpinBox) and w.fl_rough.decimals() == 2 and w.fl_rough.minimum() == 0.0 and w.fl_rough.maximum() == 1.0, "Roughness is a typed number from 0 to 1")
lo, hi = w.model_bounds()
ok(P["floor"]["auto"] is True and w.fl_auto.isChecked() and not w.fl_z.isEnabled(), "a new project starts with Auto ticked and the height greyed")
ok(abs(w.fl_z.value() - float(lo[2])) < 1e-9, "…at the bottom of the model")
w.fl_on.setChecked(True); pump()
ok(P["floor"]["on"] is True and abs(P["floor"]["z"] - float(lo[2])) < 1e-9)
w.up_combo.setCurrentText("+Y"); pump()
ok(P["up"] == "+Y" and abs(P["floor"]["z"] - float(lo[1])) < 1e-9 and abs(w.fl_z.value() - float(lo[1])) < 1e-9, "a new vertical orientation: the floor follows the bottom")
w.up_combo.setCurrentText("+Z"); pump()
w.fl_auto.setChecked(False); pump()
ok(P["floor"]["auto"] is False and w.fl_z.isEnabled(), "Auto off: the height box is the person's")
w.fl_z.setValue(5.0); pump()
ok(abs(P["floor"]["z"] - 5.0) < 1e-9, "a typed height")
w.draw_scene()
ok(abs(P["floor"]["z"] - 5.0) < 1e-9 and w.scene_info["ground"] == (2, 1.0, 5.0), "a redraw keeps it")
w.fl_auto.setChecked(True); pump()
ok(P["floor"]["auto"] is True and not w.fl_z.isEnabled() and abs(P["floor"]["z"] - float(lo[2])) < 1e-9, "Auto on again: back at the bottom")
# the model changes under an Auto floor (another part, another height): the floor follows at the next draw, whatever made the model change
w.meshes = [(v + np.array([0.0, 0.0, 12.0]), n, f) for v, n, f in w.meshes]
w.draw_scene()
ok(abs(P["floor"]["z"] - (float(lo[2]) + 12.0)) < 1e-9 and abs(w.fl_z.value() - P["floor"]["z"]) < 1e-9, "Auto follows a model that moved")
w.meshes = [(v - np.array([0.0, 0.0, 12.0]), n, f) for v, n, f in w.meshes]
w.draw_scene()
# a project saved before Auto existed: Auto is off and its height stays
P["floor"].pop("auto"); P["floor"]["z"] = 3.25
w.push_to_controls(); w.draw_scene()
ok(not w.fl_auto.isChecked() and w.fl_z.isEnabled() and abs(P["floor"]["z"] - 3.25) < 1e-9 and abs(w.fl_z.value() - 3.25) < 1e-9, "no \"auto\" key: Auto off, the saved height is kept")
w.fl_auto.setChecked(True); pump(); w.fl_on.setChecked(False); pump()

# ================================================================ 4. typed numbers instead of sliders (Environment, Spot light, Floor roughness)
ok(not w.s_sun.findChildren(QSlider) and not w.s_spot.findChildren(QSlider) and not w.s_scene.findChildren(QSlider), "no sliders left on these pages")
ok(all(isinstance(b_, QDoubleSpinBox) and b_.keyboardTracking() is False for b_ in (w.sun_int, w.sun_amb, w.sp_pow, w.fl_rough)), "typed boxes that count at Enter")
ok([b_.decimals() for b_ in (w.sun_int, w.sun_amb, w.sp_pow)] == [0, 0, 0], "whole numbers")
ok((w.sun_int.minimum(), w.sun_int.maximum(), w.sun_amb.minimum(), w.sun_amb.maximum(), w.sp_pow.minimum(), w.sp_pow.maximum()) == (5, 400, 0, 100, 1, 300))
ok(w.s_sun.form.labelForField(w.sun_int).text() == "Brightness (%)" and w.s_sun.form.labelForField(w.sun_amb).text() == "Even light (%)")
w.sun_int.setValue(150); w.sun_amb.setValue(35); w.sp_pow.setValue(77); w.fl_rough.setValue(0.25); pump()
ok(abs(P["sun"]["intensity"] - 1.5) < 1e-9 and abs(P["ambient"] - 0.35) < 1e-9 and P["spot"]["power"] == 77.0 and abs(P["floor"]["roughness"] - 0.25) < 1e-9, "the numbers are in the project")
P["sun"]["intensity"], P["ambient"], P["spot"]["power"], P["floor"]["roughness"] = 0.85, 0.2, 120.0, 0.6
w.push_to_controls()
ok(w.sun_int.value() == 85 and w.sun_amb.value() == 20 and w.sp_pow.value() == 120 and abs(w.fl_rough.value() - 0.6) < 1e-9, "…and come back when the project is opened")
P["sun"]["intensity"] = 0.0625                                    # a project saved from a slider: whole per cent
w.push_to_controls(); ok(w.sun_int.value() == 6)
P["sun"]["intensity"] = 1.0; P["ambient"] = 0.0; P["spot"]["power"] = 50.0; P["floor"]["roughness"] = 0.8
w.push_to_controls()

# ================================================================ 5. the Environment and Appearance wording, no gray text
ok(w.s_sun.head.text() == "Environment", "")
ok(w.sun_shadows.text() == "Sun shadows" and w.sun_now.text() == "Computer date and time" and w.sun_on.text() == "Sun and sky light", "")
ok(w.sun_shadows.toolTip() and w.sun_now.toolTip(), "the explanations are tooltips")
sh = gpd_app.AppShell([])
rail = make_part("rail.gpd", ((0, 0), (80, 10)), 10, "Steel")
post = make_part("post.gpd", ((0, 0), (10, 10)), 60, "Steel")
aw = sh.new_assembly(); aw.insert_files([rail, rail, post])
w2 = st.RenderStudio(shell=sh, src_widget=aw); sh.add_tab(w2); pump()
names = [b[0] for b in w2.bodies]
w2.show_step("appearance"); pump()
ok(len(w2.app_ctrl) == 3 and w2.app_ctrl[names[0]] is w2.app_ctrl[names[1]], "a group box and a body box")
ok(gray(w2.s_app) == [], f"no gray text on Appearance (top note, material, source, group members): {gray(w2.s_app)}")
ok(w2.app_find.placeholderText() == "Search", "")
ok("Restore original" == w2.app_ctrl[names[2]]["reset"].text() and "All from the part" in w2.app_ctrl[names[2]]["reset"].toolTip(), "what the source note said is on the button's tip")
gbox = next(iter(w2.app_boxes.values()))
ok(all(n_ in gbox.findChildren(st.QLineEdit)[0].toolTip() for n_ in names[:2]), "the group's members are in the tip of its name")
w2.shutdown()

# ================================================================ 6. the Cameras page
w.show_step("cameras"); pump()
ok(gray(w.s_cam) == [], f"no gray text on Cameras: {gray(w.s_cam)}")
ok(w.cam_lock.text() == "Target lock" and w.move_box.text() == "Move in the view", "")
ok(w.move_box.isChecked() and w.move_on is True, "")
ok(w.fold_det.form.indexOf(w.move_box) >= 0 and w.fold_det.form.indexOf(w.cam_lock) > w.fold_det.form.indexOf(w.move_box), "both in Camera details, Move above Target lock")
ok("Hold X, Y or Z" in w.move_box.toolTip() and "target" in w.cam_lock.toolTip().lower(), "")
w.move_box.setChecked(False); ok(w.move_on is False and not w.move_active(), "the box is the old Move switch")
w.move_box.setChecked(True); ok(w.move_on is True)
ok([w.an_curve.itemText(i) for i in range(w.an_curve.count())] == ["Curved", "Straight"], "Curved / Straight")
ok([w.an_ease.itemText(i) for i in range(w.an_ease.count())] == ["Constant speed", "Ease in / out"], "")
ok(w.an_curve.toolTip() and w.an_ease.toolTip(), "the explanations are tooltips")
P["anim"]["curved"], P["anim"]["ease"] = False, True; w.push_to_controls()
ok(w.an_curve.currentIndex() == 1 and w.an_ease.currentIndex() == 1, "saved projects read the same (the choices are stored by position)")
w.an_curve.setCurrentIndex(0); w.an_ease.setCurrentIndex(0); pump()
ok(P["anim"]["curved"] is True and P["anim"]["ease"] is False)
# the video path line: nothing until two cameras are ticked, then the numbers
for c_ in P["cameras"]:
    c_["anim"] = False
w.update_anim_info()
ok(w.an_info.text() == "" and not w.an_info.isVisibleTo(w.fold_vid.body), "no video path yet: nothing is said")
for c_ in P["cameras"][:2]:
    c_["anim"] = True
w.update_anim_info()
ok("frames from 2 cameras" in w.an_info.text() and w.an_info.isVisibleTo(w.fold_vid.body), w.an_info.text())
for c_ in P["cameras"]:
    c_["anim"] = False
w.update_anim_info()

# the five buttons: one size, one ink, one row
btns = (w.cam_add_btn, w.cam_del_btn, w.cam_up_btn, w.cam_dn_btn, w.cam_more_btn)
ok(all(b_.minimumSize() == b_.maximumSize() == QSize(26, 26) and b_.text() == "" and not b_.icon().isNull() and b_.iconSize() == QSize(18, 18) for b_ in btns), "26 x 26, icon only, the same icon size")
look = next(b_ for b_ in w.s_cam.findChildren(QPushButton) if b_.text() == "Look through")
upd = next(b_ for b_ in w.s_cam.findChildren(QPushButton) if b_.text() == "Set from current view")
row_w = look.parentWidget()
ok(all(b_.parentWidget() is row_w for b_ in btns) and upd.parentWidget() is row_w, "in the row of Look through / Set from current view")
xs = [b_.x() for b_ in btns]
ok(xs == sorted(xs) and xs[0] > upd.x() + upd.width() and len({b_.y() for b_ in btns}) == 1, "+ \u2715 \u25b2 \u25bc \u22ef from left to right, after the two text buttons")
ok(btns[-1].geometry().right() >= row_w.width() - 8, "right-aligned")
ok(row_w.width() >= look.width() + upd.width() + 5 * 26 + 6 * 4, "the page is wide enough for all of them")
ok(w.cam_list.isVisibleTo(w) and w.cam_list.width() >= row_w.width() - 2, "the list has the whole width")
tips = [b_.toolTip() for b_ in btns]
ok(all(tips) and "video path" in tips[2] and "video path" in tips[3], "up and down are the order of the video path")

# the list is as tall as its cameras: one row at least, eight at most, then it scrolls
while len(P["cameras"]) > 1:
    w.cur_cam = len(P["cameras"]) - 1; w.cam_list.setCurrentRow(w.cur_cam); w.cam_delete(); pump(2)
rh = w.cam_list.sizeHintForRow(0)
fw = 2 * w.cam_list.frameWidth() + 2
ok(len(P["cameras"]) == 1 and w.cam_list.height() == rh + fw, f"one camera, one row ({w.cam_list.height()} vs {rh + fw})")
heights = [w.cam_list.height()]
for i in range(11):
    w.cam_add_preset(); pump(2)
    heights.append(w.cam_list.height())
ok(len(P["cameras"]) == 12, len(P["cameras"]))
ok(heights[:8] == [k * rh + fw for k in range(1, 9)], f"it grows by a row for each camera: {heights}")
ok(len(set(heights[7:])) == 1 and heights[7] == 8 * rh + fw, "…to eight rows and no further")
ok(w.cam_list.verticalScrollBar().maximum() > 0, "then it scrolls")
w.cam_list.setCurrentRow(0)
for _ in range(11):
    w.cur_cam = len(P["cameras"]) - 1; w.cam_list.setCurrentRow(w.cur_cam); w.cam_delete(); pump(2)
ok(w.cam_list.height() == rh + fw and len(P["cameras"]) == 1, "and shrinks again")
w.cam_add_preset(); pump(2)
ok(w.cam_list.height() == 2 * rh + fw)
# a rename does not change the height; up and down still reorder
w.cam_list.setCurrentRow(1); w.cam_up_btn.click(); ok(w.cur_cam == 0)
w.cam_dn_btn.click(); ok(w.cur_cam == 1)

w.shutdown()
print(f"visualize layout OK: {N[0]} checks")
