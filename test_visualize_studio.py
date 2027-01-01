"""Visualize (Render Studio): panel layout, Previs <-> Preview, camera view sync, video scrub bar, Preview lights, render-mode mapping."""
import os, tempfile
_ud = os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()     # a fresh copy of the add-on from addons_src (the others are left out: no downloads)
open(os.path.join(_ud, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation"]}')
import addons
addons.NOT_RELEASED = ()          # this test is about an add-on that is not in a normal OpenPara yet (see addons.NOT_RELEASED)
addons.startup()   # the render module lives in an add-on
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, tempfile, json
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtWidgets import QApplication, QMessageBox, QPushButton
app = QApplication([])
MSGS = []
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
import pm_model as pm, sk_tools as sk, gpd_app, render_studio as st
tmp = tempfile.mkdtemp()
d = pm.Document(); s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
sk.add_rect_corner(m, (0, 0), (60, 20)); sk.solve_model(m); d.store_sketch(s["id"])
d.add(pm.new_feature("extrude", sketch=s["id"], depth="40")); d.rebuild()
pa = os.path.join(tmp, "plate.gpd"); open(pa, "w").write(d.to_json())
w = st.RenderStudio(); w.open_any(pa)
assert w.proj and len(w.bodies) == 1 and w.pl is not None
# ---- the ribbon: five steps (the floor is a fold of Scene), then the two ways of looking (Previs, Preview), then Render; no numbers, no arrows; each step opens only its own panel
steps = ["scene", "appearance", "sun", "spot", "cameras", "render"]
assert w.ribbon.keys() == steps, w.ribbon.keys()
assert list(w.ribbon.modes) == ["previs", "preview"] and not w.ribbon.arrows and not w.ribbon.arrows_on
assert [w.ribbon.button(k).number for k in steps] == [None] * 6, "no numbers"
pages = [w.s_scene, w.s_app, w.s_sun, w.s_spot, w.s_cam, w.s_out]
heads = [p_.head.text() for p_ in pages]
assert heads == ["Scene", "Appearance", "Environment", "Spot light", "Cameras", "Render"], heads      # (the approved wording: "Sun and sky" is Environment)
assert w.s_prev.head.text() == "Preview"
from PyQt6.QtWidgets import QLabel
for p_ in pages + [w.s_prev]:                                          # the ribbon button says what the step is: no line of explanation under the heading
    first = p_.lay.itemAt(1).widget()
    assert first is not None and not isinstance(first, QLabel), (p_.head.text(), "a line under the heading", first)
assert [b.text() for b in (w.b_previs, w.b_preview, w.b_render)] == ["Previs", "Preview", "Render"]
assert w.b_previs is w.ribbon.modes["previs"] and w.b_preview is w.ribbon.modes["preview"]
assert w.steps.current_key() == "scene" and w.ribbon.current() == "scene"
for k, pg in zip(steps, pages):
    w.ribbon.button(k).click()
    assert w.steps.currentWidget() is pg and w.ribbon.current() == k and w.ribbon.button(k).isChecked()
    assert sum(1 for kk in steps if w.ribbon.button(kk).isChecked()) == 1, "exactly one step is lit"
    assert w.mode == "previs", "a step does not change the way of looking"
w.show_step("scene")
assert w.o_pics.text() == "Pictures" and w.o_vid.text() == "Video" and w.o_pics.isChecked() and not w.o_vid.isChecked()
assert w.b_stop.parent() is not None and w.run_btns == [w.b_render]
# the Render page: the big Render button is at the bottom, under the settings; the progress, the last picture and the log are under it
fo = w.s_out.form
rows = [fo.itemAt(i, fo.ItemRole.FieldRole) or fo.itemAt(i, fo.ItemRole.SpanningRole) for i in range(fo.rowCount())]
ws_ = [it.widget() for it in rows if it is not None and it.widget() is not None]
assert ws_.index(w.o_items) < ws_.index(w.b_render) and ws_.index(w.b_render) < ws_.index(w.run_row) < ws_.index(w.res_box) < ws_.index(w.log_btn), "the Render button is below the settings"
lab = fo.labelForField(w.o_items)
assert lab is not None and lab.text() == "Render items"
# ---- Previs <-> Preview toggling: two buttons of the ribbon, one always lit; Preview shows its settings, Previs leaves the panel where it is
assert w.mode == "previs" and w.b_previs.isChecked() and not w.b_preview.isChecked()
w.show_step("cameras")
w.b_previs.click(); assert w.mode == "previs" and w.b_previs.isChecked() and w.steps.current_key() == "cameras" and w.ribbon.current() == "cameras"
w.b_preview.click(); assert w.mode == "preview" and w.b_preview.isChecked() and not w.b_previs.isChecked()
assert w.steps.current_key() == "preview" and w.steps.currentWidget() is w.s_prev and w.ribbon.current() is None and not any(w.ribbon.button(k).isChecked() for k in steps)
w.b_preview.click(); assert w.b_preview.isChecked() and w.mode == "preview", "clicking the current way keeps it"
w.ribbon.button("sun").click(); assert w.mode == "preview" and w.b_preview.isChecked() and w.steps.currentWidget() is w.s_sun, "a step: the way of looking stays"
w.b_preview.click(); assert w.steps.currentWidget() is w.s_prev
w.b_previs.click(); assert w.mode == "previs" and w.b_previs.isChecked() and not w.b_preview.isChecked()
assert w.steps.current_key() == "sun" and w.ribbon.current() == "sun", "back from Preview's settings: the step that was open"
w.b_previs.click(); assert w.b_previs.isChecked(), "clicking the current mode keeps it"
w.show_step("preview"); assert w.mode == "preview" and w.steps.currentWidget() is w.s_prev
w.set_mode("previs"); assert w.b_previs.isChecked() and not w.b_preview.isChecked()
w.show_step("scene")
# ---- the Cameras page: the list (as tall as its cameras), under it the row of Look through, Set from current view and the five small buttons; the rest folded away
w.show(); w.show_step("cameras"); app.processEvents()
assert not w.fold_det.is_open() and not w.fold_vid.is_open(), "Camera details and Video path are folded to begin with"
assert w.cam_o[0].isHidden() and w.an_sec.isHidden() or not w.cam_o[0].isVisible() and not w.an_sec.isVisible()
w.fold_det.set_open(True); w.fold_vid.set_open(True); app.processEvents()
assert w.cam_o[0].isVisibleTo(w) and w.cam_fov.isVisibleTo(w) and w.an_sec.isVisibleTo(w) and w.an_curve.isVisibleTo(w)
w.fold_det.set_open(False); w.fold_vid.set_open(False)
# the five list buttons: kit icons, no text, one size, in the row of Look through / Set from current view (right-aligned), the list above them the whole width
from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import QPushButton
lbtns = (w.cam_add_btn, w.cam_del_btn, w.cam_up_btn, w.cam_dn_btn, w.cam_more_btn)
assert [b.text() for b in lbtns] == [""] * 5 and all(not b.icon().isNull() for b in lbtns), "icons, not glyph letters"
assert all(b.minimumSize() == b.maximumSize() == QSize(26, 26) for b in lbtns), "all five the same size"
look = next(b for b in w.s_cam.findChildren(QPushButton) if b.text() == "Look through")
assert all(b.parentWidget() is look.parentWidget() for b in lbtns), "they share the row of Look through / Set from current view"
assert all(b.x() > look.x() + look.width() for b in lbtns) and len({b.y() for b in lbtns}) == 1 and lbtns[-1].geometry().right() > look.parentWidget().width() - 40, "right-aligned, side by side"
from PyQt6.QtCore import QPoint
top_of = lambda x_: x_.mapTo(w.s_cam, QPoint(0, 0)).y()
assert top_of(w.cam_list) + w.cam_list.height() <= top_of(look) and w.cam_list.width() >= w.s_cam.width() - 60, "the list is above the row and as wide as the page"
acts = [a.text() for a in w.cam_add_btn.menu().actions() if not a.isSeparator()]
assert acts[0] == "From the current view" and acts[1:] == [n_ + " view" for n_ in st.rs.PRESET_VIEWS], acts
assert [a.text() for a in w.cam_more_btn.menu().actions()] == ["Export cameras...", "Import cameras..."]
n0 = len(w.proj["cameras"])
front = next(a for a in w.cam_add_btn.menu().actions() if a.text() == "Top view"); front.trigger()
assert len(w.proj["cameras"]) == n0 + 1 and w.proj["cameras"][-1]["name"].startswith("Top") and w.cur_cam == n0, "a standard view from the + menu"
w.cam_list.setCurrentRow(n0)
w.cam_up_btn.click(); assert w.proj["cameras"][n0 - 1]["name"].startswith("Top") and w.cur_cam == n0 - 1
w.cam_dn_btn.click(); assert w.proj["cameras"][n0]["name"].startswith("Top")
w.cam_del_btn.click(); assert len(w.proj["cameras"]) == n0 and not any(c_["name"].startswith("Top") for c_ in w.proj["cameras"])
w.cam_add_preset("Front"); assert w.proj["cameras"][-1]["name"].startswith("Front"); w.cam_delete()
assert len(w.proj["cameras"]) == n0
# ---- camera view: panel combo and view-bar combo are one thing
w.cam_add_preset(); w.cam_add_preset()
n = len(w.proj["cameras"]); assert n >= 3 and w.vw_cam.count() == n + 1 and w.pv_cam.count() == n
assert w.view_cam == -1 and w.vw_cam.currentIndex() == 0 and w.rb_env.isChecked()
for mode in ("previs", "preview"):
    w.set_mode(mode)
    w.vw_cam.setCurrentIndex(2); w.vw_cam.activated.emit(2)            # second camera, from the view bar
    assert w.view_cam == 1 and w.pv_cam.currentIndex() == 1 and w.rb_cam.isChecked() and w.cur_cam == 1, (mode, w.view_cam)
    w.pv_cam.setCurrentIndex(0); w.pv_cam.activated.emit(0)            # first camera, from the panel
    assert w.view_cam == 0 and w.vw_cam.currentIndex() == 1
    pos = [round(x, 3) for x in w.pl.camera.position]
    assert pos == [round(x, 3) for x in w.proj["cameras"][0]["origin"]], pos
    w.rb_env.setChecked(True); assert w.view_cam == -1 and w.vw_cam.currentIndex() == 0
# ---- picture frame shown only when looking through a camera
w.set_view(0); w.pv_frame.setChecked(True); assert w.overlay.isVisibleTo(w.overlay.parent())
w.pv_frame.setChecked(False); assert not w.overlay.isVisibleTo(w.overlay.parent())
w.pv_frame.setChecked(True); w.set_view(-1); assert not w.overlay.isVisibleTo(w.overlay.parent())
# ---- scrub bar: hidden with fewer than 2 ticked cameras
w.show()
assert not w.has_track() and not w.scrub_bar.isVisibleTo(w)
for i in range(3):
    w.proj["cameras"][i]["anim"] = True
w.fill_cameras(); w.mark(); w.update_scrub_info()
assert w.has_track() and w.scrub_bar.isVisibleTo(w)
w.an_sec.setValue(8); w.an_fps.setValue(25)
w.sc_slider.setValue(500); assert w.pv_slider.value() == 500 and w.sc_time.text() == "4.0 s / 8.0 s" == w.pv_time.text(), w.sc_time.text()
mid = [round(x, 2) for x in w.pl.camera.position]
w.pv_slider.setValue(0); assert w.sc_slider.value() == 0
p0 = [round(x, 2) for x in w.pl.camera.position]
assert p0 != mid and p0 == [round(x, 2) for x in w.proj["cameras"][0]["origin"]], (p0, mid)
w.pv_slider.setValue(1000)
assert [round(x, 2) for x in w.pl.camera.position] == [round(x, 2) for x in w.proj["cameras"][2]["origin"]]
w.set_mode("preview"); w.pv_slider.setValue(300); assert w.view_cam == -2 and w.mode == "preview"
w.play_toggle(); assert w.play_timer.isActive(); w.play_toggle(); assert not w.play_timer.isActive()
# keyframe markers: first and last camera at the ends, in order; step and jump
ks = w.sc_slider.marks; assert len(ks) == 3 and ks[0] == 0.0 and ks[-1] == 1.0 and ks == sorted(ks), ks
w.scrub_to(0.0); w.step_key(1); assert abs(w.scrub_t - ks[1]) < 1e-9
w.step_key(1); assert abs(w.scrub_t - 1.0) < 1e-9; w.step_key(-1); assert abs(w.scrub_t - ks[1]) < 1e-9
w.sc_slider.jumped(2); assert w.scrub_t == 1.0
w.scrub_to(0.5); w.play_toggle(-1); assert w.play_timer.isActive() and w.play_dir == -1; w.play_step(); assert w.scrub_t < 0.5
w.play_toggle(-1); assert not w.play_timer.isActive()
# ---- layout: panel on the left, nothing at the bottom
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDockWidget
docks = w.findChildren(QDockWidget); assert len(docks) == 1 and w.dockWidgetArea(docks[0]) == Qt.DockWidgetArea.LeftDockWidgetArea, docks
assert not w.log.isVisibleTo(w) and w.b_stop.parent() is not None and w.bar.parent() is not None
w.show_step("render"); w.log_btn.setChecked(True); assert w.log.isVisibleTo(w); w.log_btn.setChecked(False)
# ---- Preview draws (lit, helpers hidden) at all qualities; Previs keeps its helpers
w.set_view(-1); w.fl_on.setChecked(True); w.sun_shadows.setChecked(True)
def actors(): return len(w.pl.renderer.actors)
w.set_mode("previs"); na = actors()
for q in range(3):
    w.pv_qual.setCurrentIndex(q); w.set_mode("preview"); w.draw_scene()
    assert actors() < na, (q, actors(), na)       # no camera glyphs / labels / path / sun arrow
    assert len(w.pl.renderer.lights) >= 3, len(w.pl.renderer.lights)
w.set_mode("previs"); assert actors() == na
# ---- Render items: pictures of the ticked cameras, then the video (VIS-6); the quick previews are their own buttons
calls = []
def stub(mode, names=None): calls.append((mode, names))
w.start_render = stub
cn = [c["name"] for c in w.proj["cameras"]]
assert [w.r_cams.item(i).text() for i in range(w.r_cams.count())] == cn
assert [w.r_cams.item(i).checkState() == st.Qt.CheckState.Checked for i in range(len(cn))][:2] == [True, False], "Iso is ticked, Front is not"
w.pic_all(False); w.b_render.click(); assert calls == [], "no camera ticked: nothing is rendered"
w.r_cams.item(0).setCheckState(st.Qt.CheckState.Checked); w.r_cams.item(2).setCheckState(st.Qt.CheckState.Checked)
assert [c["pic"] for c in w.proj["cameras"]][:3] == [True, False, True] and "2 of" in w.r_note.text() and "2 pictures" in w.r_note.text(), w.r_note.text()
w.b_render.click(); assert calls == [("pictures", [cn[0], cn[2]])], calls
w.pic_all(True); calls.clear(); w.b_render.click(); assert calls == [("pictures", cn)], calls
w.pic_all(False); calls.clear(); w.o_pics.setChecked(False); w.b_render.click(); assert calls == [], "nothing ticked at all"
w.o_vid.setChecked(True); w.b_render.click(); assert calls == [("video", None)], calls         # the keyframes ticked on the Cameras page are the video's
w.o_vid.setChecked(False); w.o_pics.setChecked(True); calls.clear()
assert w.o_vfmt.isHidden() and fo.labelForField(w.o_vfmt).isHidden(), "the video file is asked only when Video is ticked"
w.o_vid.setChecked(True); assert not w.o_vfmt.isHidden() and not fo.labelForField(w.o_vfmt).isHidden(); w.o_vid.setChecked(False)
w.b_qstill.click(); w.b_qvid.click(); assert calls == [("preview", None), ("video_preview", None)] or [c[0] for c in calls] == ["preview", "video_preview"], calls
assert w.b_qstill in w.run_btns_extra and w.b_qvid in w.run_btns_extra
# ---- saved as a project folder with its own copy; reopened keeps the camera ticks and the video path
del w.start_render
fd = os.path.join(tmp, "t.gpv")
st.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (fd, ""))
assert w.save_project() and os.path.isfile(os.path.join(fd, "visualize.json")) and os.path.isfile(os.path.join(fd, "source", "plate.gpd"))
os.remove(pa)
w2 = st.RenderStudio(); w2.open_any(fd)
assert [c.get("anim") for c in w2.proj["cameras"]][:3] == [True] * 3 and w2.proj["anim"]["seconds"] == 8 and len(w2.bodies) == 1
w.shutdown(); w2.shutdown()
print("visualize studio OK")
