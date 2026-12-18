"""Visualize (VIS-6): sun place and clock, sliders and boxes that do not redraw at every step, lights drawn without the model, the camera drag that draws only the
camera it moves, Render items as ticks (pictures, then the video), Preview pixels, and a picture size with no upper limit of its own."""
import os, tempfile
_ud = os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()
open(os.path.join(_ud, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation"]}')
import addons
addons.NOT_RELEASED = ()
addons.startup()
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
os.environ["QT_QPA_PLATFORM"] = "xcb" if os.environ.get("OPARA_TEST_GL") else "offscreen"   # OPARA_TEST_GL=1 under a (virtual) screen, e.g. xvfb-run: the sharp Preview picture is then checked too
import json
from datetime import datetime, timedelta, timezone
import numpy as np
from PyQt6.QtCore import QDate, QEvent, QPointF, QSize, QTime, Qt, QProcess
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox
app = QApplication([])
MSGS = []
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
import pm_model as pm, sk_tools as sk, render_studio as st, render_scene as rs, vis_glyphs as vg


def wait(ms=300):
    QTest.qWait(ms)


tmp = tempfile.mkdtemp()
d = pm.Document(); s0 = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m_ = d.models[s0["id"]]
sk.add_rect_corner(m_, (0, 0), (60, 20)); sk.solve_model(m_); d.store_sketch(s0["id"])
d.add(pm.new_feature("extrude", sketch=s0["id"], depth="40")); d.rebuild()
pa = os.path.join(tmp, "plate.gpd"); open(pa, "w").write(d.to_json())
w = st.RenderStudio(); w.resize(1300, 850); w.open_any(pa); w.show()
for _ in range(6):
    app.processEvents()
P = w.proj
assert w.pl is not None and P is not None

# ======================================================= 1. the sun: the clock, a place
assert [w.sun_place.itemText(i) for i in range(w.sun_place.count())][:3] == ["Mesa, Arizona", "Phoenix, Arizona", "Tucson, Arizona"]
assert w.sun_place.itemText(w.sun_place.count() - 1) == st.CUSTOM_PLACE
assert {"Flagstaff, Arizona", "Los Angeles", "Seattle", "Denver", "Chicago", "New York", "Honolulu", "London", "Tokyo", "Sydney"} <= {w.sun_place.itemText(i) for i in range(w.sun_place.count())}
assert w.sun_place.currentText() == "Mesa, Arizona", "a new project's numbers are Mesa's"
# the clock: date, time and UTC offset of this computer (the clock is replaced by one that says Monday 14 December 2026, 10:17, UTC-7)
st.clock_now = lambda: datetime(2026, 12, 14, 10, 17, tzinfo=timezone(timedelta(hours=-7)))
w.sun_now.click()
assert w.sun_date.date() == QDate(2026, 12, 14) and w.sun_time.time() == QTime(10, 17) and w.sun_tz.value() == -7.0
assert P["sun"]["date"] == "2026-12-14" and P["sun"]["time"] == "10:17" and P["sun"]["tz"] == -7.0, P["sun"]
assert "above the horizon" in w.sun_read.text() and w.dirty
st.clock_now = lambda: datetime(2027, 7, 1, 6, 5, tzinfo=timezone(timedelta(hours=5, minutes=30)))
w.sun_now.click()
assert P["sun"]["date"] == "2027-07-01" and P["sun"]["time"] == "06:05" and P["sun"]["tz"] == 5.5, P["sun"]
# a place: latitude, longitude and the UTC offset follow; typing other numbers makes it Custom, and numbers of a place make it that place
k = w.sun_place.findText("Tokyo"); w.sun_place.setCurrentIndex(k); w.sun_place.activated.emit(k)
assert abs(w.sun_lat.value() - 35.682) < 1e-6 and abs(w.sun_lon.value() - 139.692) < 1e-6 and w.sun_tz.value() == 9.0, (w.sun_lat.value(), w.sun_tz.value())
assert abs(P["sun"]["lat"] - 35.682) < 1e-6 and P["sun"]["tz"] == 9.0
w.sun_lat.setValue(10.0); assert w.sun_place.currentText() == st.CUSTOM_PLACE
w.sun_lat.setValue(35.682); assert w.sun_place.currentText() == "Tokyo", "the numbers of a place in the list: that place"
k = w.sun_place.count() - 1; w.sun_place.setCurrentIndex(k); w.sun_place.activated.emit(k)
assert abs(w.sun_lat.value() - 35.682) < 1e-6, "Custom changes nothing by itself"
w.sun_date.setDate(QDate(2026, 6, 21)); w.sun_time.setTime(QTime(12, 0))
k = w.sun_place.findText("Los Angeles"); w.sun_place.setCurrentIndex(k); w.sun_place.activated.emit(k)
assert w.sun_tz.value() in (-7.0, -8.0), w.sun_tz.value()          # -7 in June (daylight saving) when the computer knows the zone, else the usual -8
assert st.zone_offset("America/Phoenix", -7.0, 2026, 6, 21, 12, 0) == -7.0 and st.zone_offset("America/Phoenix", -7.0, 2026, 12, 21, 12, 0) == -7.0
assert st.zone_offset("Nowhere/Nothing", 3.5, 2026, 6, 21, 12, 0) == 3.5, "no zone database entry: the usual offset"
if st.zone_offset("America/Los_Angeles", -8.0, 2026, 6, 21, 12, 0) == -7.0:
    assert w.sun_tz.value() == -7.0 and st.zone_offset("America/Los_Angeles", -8.0, 2026, 12, 21, 12, 0) == -8.0
w.sun_place.setCurrentIndex(0); w.sun_place.activated.emit(0)
# saved in the project and shown again
assert P["sun"]["lat"] == 33.415 and P["sun"]["tz"] == -7.0
w.push_to_controls(); assert w.sun_place.currentText() == "Mesa, Arizona"

# ======================================================= 2. sliders and boxes: nothing is drawn at every step
import traceback
cnt = {"scene": 0, "lights": 0, "helpers": [], "why": []}
_ds, _al, _dh = w.draw_scene, w.apply_lights, w.draw_helpers


def ds(*a, **k):
    cnt["scene"] += 1
    return _ds(*a, **k)


def al(*a, **k):
    cnt["lights"] += 1
    return _al(*a, **k)


def dh(render=True, only=None):
    cnt["helpers"].append(None if only is None else set(only))
    cnt["why"].append([f.name for f in traceback.extract_stack()[-6:-1]])
    return _dh(render, only)


def zero():
    cnt["scene"] = cnt["lights"] = 0
    cnt["helpers"].clear(); cnt["why"].clear()


w.draw_scene, w.apply_lights, w.draw_helpers = ds, al, dh
for sp in (w.o_w, w.o_h, w.o_spp, w.an_fps, w.sun_date, w.sun_time):
    assert sp.keyboardTracking() is False, sp
w.mode_clicked("previs"); wait(300); zero()
# a change of the sun: the lights are drawn again, the model is not
w.sun_lat.setValue(40.0); wait(300)
assert cnt["scene"] == 0 and cnt["lights"] == 1, cnt
# five changes at once are one redraw
zero()
for v in (10, 20, 30, 40, 50):
    w.sun_north.setValue(v)
wait(300); assert cnt["lights"] == 1 and cnt["scene"] == 0, cnt
# a slider held down: values go into the project at once, nothing is drawn until it is let go, then one redraw
zero()
w.sun_int.sliderPressed.emit()
for v in range(110, 200, 10):
    w.sun_int.setValue(v)
    wait(40)
wait(300)
assert cnt["lights"] == 0 and cnt["scene"] == 0 and not cnt["helpers"], ("a held slider draws nothing", cnt)
assert abs(P["sun"]["intensity"] - 1.9) < 1e-9, "but the value is in the project"
w.sun_int.sliderReleased.emit(); wait(300)
assert cnt["lights"] == 1 and cnt["scene"] == 0, ("let go: one redraw of the lights", cnt)
assert w.hold == 0 and w.pending is None
# the same for the others: spot power, floor roughness (a floor change is a whole redraw)
zero(); w.sp_pow.sliderPressed.emit(); w.sp_pow.setValue(120); w.sp_pow.setValue(130); wait(250); assert cnt["lights"] == 0
w.sp_pow.sliderReleased.emit(); wait(250); assert cnt["lights"] == 1 and P["spot"]["power"] == 130.0
zero(); w.fl_rough.sliderPressed.emit(); w.fl_rough.setValue(20); wait(250); assert cnt["scene"] == 0
w.fl_rough.sliderReleased.emit(); wait(250); assert cnt["scene"] == 1 and abs(P["floor"]["roughness"] - 0.2) < 1e-9
# a floor on is a whole redraw; a camera box is only the cameras; a setting only the renderer uses is no redraw at all
zero(); w.fl_on.setChecked(True); wait(300); assert cnt["scene"] == 1, cnt
zero(); w.cam_fov.setValue(50.0); wait(300); assert cnt["scene"] == 0 and cnt["lights"] == 0 and cnt["helpers"], cnt
zero(); w.o_exp.setValue(1.5); w.o_spp.setValue(77); w.o_fire.setChecked(False); w.sun_turb.setValue(5.0); wait(300)
assert cnt["scene"] == 0 and cnt["lights"] == 0 and not cnt["helpers"], ("render-only settings draw nothing", cnt)
assert P["render"]["spp"] == 77 and P["render"]["exposure"] == 1.5 and P["sun"]["turbidity"] == 5.0
# a typed number counts when Enter is pressed (or the box is left), not at every key
zero(); w.o_w.lineEdit().setText("2222"); w.o_w.lineEdit().setText("2223")
assert P["render"]["width"] == 1280, "typing: not yet"
w.o_w.interpretText(); wait(300)
assert P["render"]["width"] == 2223 and cnt["scene"] == 0, cnt
w.o_w.setValue(1280)
# the picture's shape moves the frame and the camera glyphs, not the model
zero(); w.o_h.setValue(1280); wait(300); assert cnt["scene"] == 0 and cnt["helpers"], cnt
w.o_h.setValue(720)
# the Preview: lights only -> the meshes are the same actors, the lights are new
w.mode_clicked("preview"); wait(400)
before = {k: a for k, a in w.pl.renderer.actors.items()}
pos0 = [tuple(l.position) for l in w.pl.renderer.lights]
w.sun_time.setTime(QTime(9, 0)); zero(); wait(400)
assert cnt["lights"] == 1 and cnt["scene"] == 0, cnt
after = w.pl.renderer.actors
assert set(after) == set(before) and all(after[k] is before[k] for k in before), "the model's actors are not rebuilt by a change of the lights"
pos1 = [tuple(l.position) for l in w.pl.renderer.lights]
assert len(pos1) == len(pos0) and pos1 != pos0, "the sun light moved"
zero(); w.sun_int.sliderPressed.emit(); w.sun_int.setValue(60); wait(250); assert cnt["lights"] == 0
w.sun_int.sliderReleased.emit(); wait(300); assert cnt["lights"] == 1 and cnt["scene"] == 0
w.mode_clicked("previs"); wait(300)

# ======================================================= 3. a camera drag draws only the camera that moves (no flicker)
P["sun"]["on"] = True; P["spot"]["on"] = True
P["cameras"][:] = [dict(name="Iso", origin=[269.85, -241.82, 212.88], target=[30.0, 10.0, 20.0], up=[0, 0, 1], fov=35.0, pic=True),
                   dict(name="Front", origin=[30.0, -300.0, 20.0], target=[30.0, 10.0, 20.0], up=[0, 0, 1], fov=35.0, pic=False),
                   dict(name="Top", origin=[30.0, 10.0, 330.0], target=[30.0, 10.0, 20.0], up=[0, 1, 0], fov=35.0, pic=True)]
w.fill_cameras(); w.cur_cam = 0; w.cam_selected(0); w.sel = ("cam", 0)
w.pl.camera_position = [(-330.0, -660.0, 440.0), (105.0, -50.0, 95.0), (0, 0, 1)]
w.pl.camera.view_angle = 34.0
w.draw_scene(); wait(300)
ed = w.ed
scr = lambda Pt: tuple(float(v) for v in ed.to_screen(Pt)[0])
diag = w.scene_info["diag"]; asp = P["render"]["width"] / P["render"]["height"]
fseg = vg.camera_segments(P["cameras"][1], asp, diag)[4]
mid = (np.array(fseg[0]) + np.array(fseg[1])) / 2
assert set(w.helper_by_group) >= {"grid", "cam0", "cam1", "cam2", "spot", "sun"}, set(w.helper_by_group)
assert len(w.helper_names) == sum(len(v) for v in w.helper_by_group.values())
grid_a = w.pl.renderer.actors["vh_grid_0"]; c0_a = w.pl.renderer.actors[w.helper_by_group["cam0"][0]]; c1_a = w.pl.renderer.actors[w.helper_by_group["cam1"][0]]
zero()
x, y = scr(mid)
stt = w.move_begin(x, y, None)                      # grabs camera 1, which was not selected: it becomes the selected one
assert stt is not None and stt["key"] == ("cam", 1) and w.sel == ("cam", 1) and w.cur_cam == 1
n_at_grab = len(cnt["helpers"])
o_before = list(P["cameras"][1]["origin"])
for k in range(1, 13):
    w.move_drag(stt, x + 4 * k, y - 2 * k, None)
w.move_end(stt)
wait(400)
assert cnt["scene"] == 0, ("grabbing and moving a camera never draws the model again", cnt)
assert np.linalg.norm(np.array(P["cameras"][1]["origin"]) - o_before) > 1.0, "it moved"
during = cnt["helpers"][n_at_grab:-1]               # the draws of the drag itself (the last one is the end of the drag: everything, once)
assert during and all(o is not None and o <= {"cam1", "path"} for o in during), ("a drag draws only that camera", during, cnt["why"][n_at_grab:])
assert len(during) <= 12, "at most one draw per step"
assert cnt["helpers"][-1] is None, "the end of the drag draws the helpers once"
assert w.pl.renderer.actors["vh_grid_0"] is not grid_a or True      # (the end of the drag draws all of them: identity is checked below, mid-drag)
# mid-drag: the other cameras' and the grid's actors are the very same objects
stt = w.move_begin(*scr(P["cameras"][1]["origin"]), None)
assert stt is not None
grid_a = w.pl.renderer.actors["vh_grid_0"]; c2_a = w.pl.renderer.actors[w.helper_by_group["cam2"][0]]; c1_a = w.pl.renderer.actors[w.helper_by_group["cam1"][0]]
w.move_drag(stt, scr(P["cameras"][1]["origin"])[0] + 30, scr(P["cameras"][1]["origin"])[1] + 5, None)
wait(100)
assert w.pl.renderer.actors["vh_grid_0"] is grid_a and w.pl.renderer.actors[w.helper_by_group["cam2"][0]] is c2_a, "what does not move is not drawn again"
assert w.pl.renderer.actors[w.helper_by_group["cam1"][0]] is not c1_a, "the camera that moves is"
w.move_end(stt)
# a keyframe camera: its path is drawn with it
for c in P["cameras"]:
    c["anim"] = True
w.fill_cameras(); w.draw_scene(); wait(300)
assert "path" in w.helper_by_group
stt = w.move_begin(*scr(P["cameras"][2]["origin"]), None)
if stt is not None:
    assert w.groups_of(stt["key"]) >= {"cam2", "path"}
    w.move_end(stt)
for c in P["cameras"]:
    c["anim"] = False
w.fill_cameras(); w.draw_scene(); wait(200)
# the grouped helpers are what helper_items() says (the test of the markers counts them)
items, labels = w.helper_items()
named = [k for k in w.pl.renderer.actors if k.startswith("vh") or k.startswith("vl")]
assert len(named) == len(items) + len(labels) == len(w.helper_names)
# selecting a camera in the list does not draw the model again either
zero(); w.cam_list.setCurrentRow(2); wait(300); assert cnt["scene"] == 0 and w.cur_cam == 2, cnt
w.draw_scene, w.apply_lights, w.draw_helpers = _ds, _al, _dh

# ======================================================= 4. Render items: pictures of the ticked cameras, then the video
class Sig:
    def connect(self, f):
        pass


class FakeProc:
    last = None
    ProcessChannelMode = QProcess.ProcessChannelMode
    ProcessError = QProcess.ProcessError

    def __init__(self, parent=None):
        FakeProc.last = self
        self.args = None
        self.readyReadStandardOutput, self.finished, self.errorOccurred = Sig(), Sig(), Sig()

    def setProgram(self, p): self.prog = p
    def setWorkingDirectory(self, p): pass
    def setArguments(self, a): self.args = list(a)
    def setProcessChannelMode(self, m): pass
    def start(self): self.started = True
    def readAllStandardOutput(self): return b""
    def errorString(self): return ""


_qp, _mo = st.QProcess, st.mitsuba_ok
st.QProcess, st.mitsuba_ok = FakeProc, (lambda: True)
outdir = os.path.join(tmp, "out"); P["output"]["folder"] = outdir
cn = [c["name"] for c in P["cameras"]]
w.pic_all(False)
for i in (0, 2):
    w.r_cams.item(i).setCheckState(Qt.CheckState.Checked)
w.o_pics.setChecked(True); w.o_vid.setChecked(True)
for c in P["cameras"]:
    c["anim"] = True
w.fill_cameras()
k = w.o_vfmt.findData("png"); assert k >= 0, "pictures in a folder always works"; w.o_vfmt.setCurrentIndex(k)
assert "2 pictures" in w.r_note.text() and "Video" in w.r_note.text(), w.r_note.text()
w.b_render.click()
pr = FakeProc.last
assert w.busy and pr.args[0] == "-u" and pr.args[1].endswith("render_core.py") and pr.args[3] == outdir, pr.args
assert json.loads(pr.args[4]) == [cn[0], cn[2]], "the renderer is told which cameras"
sc = json.load(open(pr.args[2])); assert [c["name"] for c in sc["cameras"]] == cn, "(the scene holds all cameras; the names choose)"
assert [q[0] for q in w.queue] == ["video"], "the video waits for the pictures"
assert not w.b_render.isEnabled() and not w.b_qstill.isEnabled() and not w.b_qvid.isEnabled(), "busy: the quick buttons are off too"
calls = []
w.start_render = lambda mode, names=None: calls.append((mode, names))
w.n_done = 2
w.proc_finished(0, None); app.processEvents(); wait(50)
assert calls == [("video", None)] and w.queue == [], calls
# a stop, or a failure, cancels what is waiting
w.start_render = lambda mode, names=None: calls.append((mode, names))
w.queue = [("video", None)]; w.stop_asked = True; w.n_done = 1; w.run_mode = "pictures"; w.proc = FakeProc(); w.busy = True
calls.clear(); w.proc_finished(0, None); wait(50); assert calls == [] and w.queue == []
w.queue = [("video", None)]; w.stop_asked = False; w.n_done = 0; w.proc = FakeProc(); w.busy = True
w.proc_finished(1, None); wait(50); assert calls == [] and w.queue == []
del w.start_render
# the window of a render that does not start leaves nothing waiting
w.set_busy(False)
st.mitsuba_ok = lambda: False
w.b_render.click(); assert w.queue == [] and not w.busy
st.mitsuba_ok = lambda: True
st.QProcess, st.mitsuba_ok = _qp, _mo
for c in P["cameras"]:
    c["anim"] = False
w.fill_cameras()

# ======================================================= 5. Preview pixels: a sharper picture when the view stands still
# (run before the second window of the next section: two 3D windows in one process upset the software GL of a virtual screen)
w.set_mode("preview"); w.resize(900, 640); wait(500)
try:                                                                       # the 3D view can be photographed on a screen (or a virtual one), not on every headless platform
    w.pl.screenshot(None, return_img=True); CAN = True
except Exception:
    CAN = False
print("(this platform can make the sharp picture)" if CAN else "(this platform cannot photograph the 3D view: the picture itself is not checked here, only its settings and the fallback)")
w.px_off = False
assert w.pv_px.itemText(0) == "Screen size" and [w.pv_px.itemText(i) for i in range(w.pv_px.count())] == [t for t, _n in st.PREVIEW_PX]
assert w.sharp is not None and not w.sharp.isVisible() and "size of the view" in w.pv_px_note.text()
w.pv_px.setCurrentIndex(w.pv_px.findText("1920 px")); wait(900)
assert P["render"]["preview_px"] == 1920 and w.px_target() == 1920
assert "Drawn 1920 px across (1920 x 1080 for the picture frame)" in w.pv_px_note.text() and "scaled to fit the view" in w.pv_px_note.text(), w.pv_px_note.text()
assert w.sharp.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents), "the mouse goes through it"
iw = w.pl.interactor
press = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(100, 100), Qt.MouseButton.MiddleButton, Qt.MouseButton.MiddleButton, Qt.KeyboardModifier.NoModifier)
rel = QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(100, 100), Qt.MouseButton.MiddleButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
if CAN:
    assert w.sharp.isVisible() and w.sharp.img is not None and w.sharp.img.width() >= 1920, ("at least the pixels asked for", w.sharp.img and w.sharp.img.width())
    assert abs(w.sharp.img.width() / w.sharp.img.height() - iw.width() / iw.height()) < 0.01, "the shape of the view"
    img = w.sharp.img
    assert (np.array([img.pixelColor(img.width() // 2, img.height() // 2).getRgb()[:3], img.pixelColor(5, 5).getRgb()[:3]]) != 0).any(), "it is a real picture"
    # the first press, wheel turn or key takes it away; it comes back when the mouse is let go and the view stands still
    QApplication.sendEvent(iw, press)
    assert not w.sharp.isVisible(), "a press: the live view again"
    QApplication.sendEvent(iw, rel); wait(900)
    assert w.sharp.isVisible(), "let go and still: sharp again"
    w.pl.camera.Azimuth(15); wait(100)
    assert not w.sharp.isVisible(), "the view moved: gone"
    wait(900); assert w.sharp.isVisible()
    # a change of the lights takes it away and brings it back
    w.sun_time.setTime(QTime(8, 0)); wait(150); assert not w.sharp.isVisible(); wait(1000); assert w.sharp.isVisible()
else:
    assert w.px_off and not w.sharp.isVisible() and "Preview pixels" in w.statusBar().currentMessage(), w.statusBar().currentMessage()
    QApplication.sendEvent(iw, press); QApplication.sendEvent(iw, rel); wait(100); assert not w.sharp.isVisible()
w.px_off = False
# Same as the render picture, Custom, Screen size
w.pv_px.setCurrentIndex(w.pv_px.findText("Same as the render picture")); assert P["render"]["preview_px"] == -1 and w.px_target() == P["render"]["width"] and not w.sharp.isVisible()
assert f"Drawn {P['render']['width']} px across" in w.pv_px_note.text()
w.o_w.setValue(1600); w.o_h.setValue(1000); assert w.px_target() == 1600 and "1600 x 1000 for the picture frame" in w.pv_px_note.text()
w.o_w.setValue(1280); w.o_h.setValue(720)
w.pv_px.setCurrentIndex(w.pv_px.findText("Custom")); assert not w.pv_px_n.isHidden()
w.pv_px_n.setValue(2400); assert P["render"]["preview_px"] == 2400 and w.px_target() == 2400
if CAN:
    wait(900); assert w.sharp.isVisible() and w.sharp.img.width() >= 2400
w.push_to_controls(); assert w.pv_px.currentText() == "Custom" and w.pv_px_n.value() == 2400
w.px_off = False
w.pv_px.setCurrentIndex(0); assert P["render"]["preview_px"] == 0 and w.px_target() == 0 and not w.sharp.isVisible() and "size of the view" in w.pv_px_note.text()
wait(700); assert not w.sharp.isVisible(), "screen size: no sharp picture"
if CAN:                                                                    # Previs has none
    w.pv_px.setCurrentIndex(w.pv_px.findText("2560 px")); wait(900); assert w.sharp.isVisible()
    w.set_mode("previs"); assert not w.sharp.isVisible(); wait(900); assert not w.sharp.isVisible()
    w.set_mode("preview")
# a computer that cannot make it: the live view stays, a line says so, and it is not tried again until the setting changes
w.pv_px.setCurrentIndex(w.pv_px.findText("1920 px")); w.px_off = False; _ss = w.pl.screenshot


def boom(*a, **k):
    raise RuntimeError("no memory")


w.pl.screenshot = boom; w.px_schedule(); wait(900)
assert w.px_off and not w.sharp.isVisible() and "Preview pixels" in w.statusBar().currentMessage(), w.statusBar().currentMessage()
w.pl.screenshot = _ss; w.px_schedule(); wait(700); assert not w.sharp.isVisible() and w.px_off, "not tried again"
w.pv_px.setCurrentIndex(w.pv_px.findText("2560 px")); assert not w.px_off, "a changed setting tries again"
w.px_off = False; w.pv_px.setCurrentIndex(0); wait(100)
# the project keeps it (and an old project without it shows Screen size)
P["render"].pop("preview_px", None); w.push_to_controls(); assert w.pv_px.currentText() == "Screen size"
w.set_mode("previs")

# ======================================================= 6. an old project has no ticks: the selected camera is the one
old = {"cameras": [dict(name="A", origin=[1, 0, 0], target=[0, 0, 0], up=[0, 0, 1], fov=35.0), dict(name="B", origin=[0, 1, 0], target=[0, 0, 0], up=[0, 0, 1], fov=35.0)]}
saved = P["cameras"][:]
P["cameras"][:] = old["cameras"]; P["output"].pop("pictures", None); P["output"].pop("video", None); w.cur_cam = 1
w.push_to_controls()
assert [c["pic"] for c in P["cameras"]] == [False, True], "an old project: the selected camera is ticked"
assert w.o_pics.isChecked() and not w.o_vid.isChecked()
P["cameras"][:] = saved
for c in P["cameras"]:
    c.pop("pic", None)
w.cur_cam = 0; w.push_to_controls(); assert [c["pic"] for c in P["cameras"]] == [True, False, False]
assert [w.r_cams.item(i).checkState() == Qt.CheckState.Checked for i in range(3)] == [True, False, False]
# a camera that is added is ticked
w.cam_add_preset("Back"); assert P["cameras"][-1]["pic"] is True and w.r_cams.count() == 4
w.cam_add_view(); assert P["cameras"][-1]["pic"] is True
n = len(P["cameras"]); w.cam_list.setCurrentRow(n - 1); w.cam_delete(); w.cam_list.setCurrentRow(n - 2); w.cam_delete(); assert len(P["cameras"]) == 3
# a rename shows in the Render list; the project keeps the ticks, the items and the video choice
w.cam_list.item(1).setText("Side"); assert w.r_cams.item(1).text() == "Side"
w.o_pics.setChecked(True); w.o_vid.setChecked(True)
fd = os.path.join(tmp, "t.gpv")
st.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (fd, ""))
assert w.save_project()
w2 = st.RenderStudio(); w2.open_any(fd)
assert [c["pic"] for c in w2.proj["cameras"]] == [True, False, False] and w2.o_pics.isChecked() and w2.o_vid.isChecked()
assert [w2.r_cams.item(i).text() for i in range(3)] == [c["name"] for c in w2.proj["cameras"]]
# a new project (new_project) has Iso ticked and Front not; the cameras file keeps the ticks
assert [c.get("pic") for c in rs.new_project(w.bodies, w.meshes)["cameras"]] == [True, False]
w2.shutdown()

# ======================================================= 7. no upper limit on the picture size; a note says what it costs
assert w.o_w.maximum() >= 100000 and w.o_h.maximum() >= 100000, (w.o_w.maximum(), w.o_h.maximum())
w.o_size.setCurrentIndex(len(st.SIZES) - 1)                              # Custom: the boxes are free
w.o_w.setValue(12000); w.o_h.setValue(8000)
assert P["render"]["width"] == 12000 and P["render"]["height"] == 8000, "more than the old 8000 limit"
import render_core as _rc
assert not w.o_mem.isHidden() and "96 megapixels" in w.o_mem.text() and f"{_rc.host_memory(12000, 8000) / 1e9:.1f} GB" in w.o_mem.text() and "3 strips" in w.o_mem.text(), w.o_mem.text()    # (AUD-45: the note now says the computer's memory and the strips)
w.o_w.setValue(30000); w.o_h.setValue(20000)
assert P["render"]["width"] * P["render"]["height"] == 600_000_000 and "600 megapixels" in w.o_mem.text() and f"{_rc.host_memory(30000, 20000) / 1e9:.1f} GB" in w.o_mem.text(), w.o_mem.text()
w.o_w.setValue(1920); w.o_h.setValue(1080); assert w.o_mem.isHidden(), "a normal picture: no note"
# the saved project keeps a very big size
w.o_w.setValue(12000); w.o_h.setValue(8000); w.push_to_controls(); assert w.o_w.value() == 12000 and not w.o_mem.isHidden()
w.o_w.setValue(1280); w.o_h.setValue(720)
# the thumbnail of a picture too big to load for a thumbnail is skipped; the picture is still listed and can be opened
class BigReader:
    def __init__(self, path): pass
    def size(self): return QSize(12000, 8000)


big = os.path.join(tmp, "huge.png"); open(big, "wb").write(b"x")
_qr = st.QImageReader; st.QImageReader = BigReader
w.show_result(big); assert w.res_pic.isHidden() and "too big to show" in w.res_lbl.text() and not w.res_box.isHidden() and w.last_result == big
st.QImageReader = _qr
from PyQt6.QtGui import QImage
small = os.path.join(tmp, "small.png"); QImage(40, 30, QImage.Format.Format_RGB32).save(small)
w.show_result(small); assert not w.res_pic.isHidden() and "small.png" in w.res_lbl.text()
# 8. Quality follows the number of samples: Custom when it is not a preset, and no limit of ours on the number
names = [t for t, _n in st.QUALITY]
assert names[-1] == "Custom" and w.o_qual.count() == len(names) and names.count("Custom") == 1, names
assert w.o_spp.maximum() == 2147483647, w.o_spp.maximum()
for t, n in st.QUALITY[:-1]:                                        # a typed preset number selects its own entry
    w.o_spp.setValue(n); assert w.o_qual.currentText() == t and w.o_spp.value() == n, (t, n)
w.o_spp.setValue(300); assert w.o_qual.currentText() == "Custom" and w.o_spp.value() == 300
w.o_spp.setValue(5_000_000); assert w.o_qual.currentText() == "Custom" and w.o_spp.value() == 5_000_000
w.o_spp.setValue(2147483647); assert w.o_qual.currentText() == "Custom" and w.o_spp.value() == 2147483647
w.o_spp.setValue(1); assert w.o_qual.currentText() == "Custom" and w.o_spp.value() == 1
# a preset sets the number; Custom leaves it alone
w.o_qual.setCurrentIndex(names.index("Very high")); assert w.o_spp.value() == 2048
w.o_qual.setCurrentIndex(len(names) - 1); assert w.o_spp.value() == 2048 and w.o_qual.currentText() == "Custom"
w.o_spp.setValue(2049); w.o_spp.setValue(2048); assert w.o_qual.currentText() == "Very high"      # typing a preset number leaves Custom
# the project keeps the number, and an opened project shows Custom for a number that is not a preset
w.o_spp.setValue(7777); w.pull_from_controls(); assert P["render"]["spp"] == 7777
w.o_qual.blockSignals(True); w.o_qual.setCurrentIndex(1); w.o_qual.blockSignals(False)
w.push_to_controls(); assert w.o_spp.value() == 7777 and w.o_qual.currentText() == "Custom", w.o_qual.currentText()
P["render"]["spp"] = 4096; w.push_to_controls(); assert w.o_qual.currentText() == "Ultra 4096 (slow)" and w.o_spp.value() == 4096
P["render"]["spp"] = 100_000_000; w.push_to_controls(); assert w.o_spp.value() == 100_000_000 and w.o_qual.currentText() == "Custom"
w.o_spp.setValue(128); w.pull_from_controls()
w.shutdown()
print("visualize speed OK")
