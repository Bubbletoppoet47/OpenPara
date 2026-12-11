"""The part window's mouse in the other 3D viewers, one section each (the engine is tested by test_nav_view.py).   python test_nav_viewers.py

  1. the Mesh viewer (dev_addons/mesh/viewer.py): middle drag turns about a feature of the mesh, only the mesh counts (not the zone sphere), the zone pick
     and the facet selection (click and box) still work with a plain left click / drag, a left drag moves nothing
  2. the Voxel FEA tab (dev_addons/fea3d/tabs.py): the same on the voxel surface, the nodes drawn over it do not count, the box that selects nodes works
  3. the Truss Generator's 3D view (addons_src/truss/truss_tab.py): the same on the members, the outlines and the dotted sketch lines do not count, the click that picks a point on a
     member (enable_pick) still works with the empty style, the tabbed window's Flip zoom reaches the view through the tab
  4. the 3D FEA window (dev_addons/solid_fea/solid_view.py), and the 3D Thermal and 3D Fluid windows that use the same view: the same on the part (and the slice of a flow), a flow line does
     not count, a left click (no drag) still picks a face with the geometry selector, Flip zoom reaches the view through the window
  5. Render Studio (addons_src/render/render_studio.py): the same on the bodies of the model, in Previs and in Preview (the floor, the lights and the camera marks do not count)
  6. the Part Generator's preview and its Gear systems preview (addons_src/partgen): the same on the generated gear, the edge lines do not count
  7. the Simulation add-on's slice dialog (addons_src/simulation/sim_slice.py): the same on the model in its small view (the planes and the cut do not count), a left click still picks
Real Qt events are sent to the widgets, the same way the mouse reaches them."""
import faulthandler
faulthandler.dump_traceback_later(600, exit=True)
import math
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "tests_support"), os.path.join(HERE, "dev_addons", "mesh"), os.path.join(HERE, "dev_addons", "fea3d"), os.path.join(HERE, "addons_src", "truss"), os.path.join(HERE, "addons_src", "render"), os.path.join(HERE, "addons_src", "partgen"), os.path.join(HERE, "addons_src", "simulation"), os.path.join(HERE, "dev_addons", "thermal2d"), os.path.join(HERE, "dev_addons", "thermal3d"),
                os.path.join(HERE, "dev_addons", "cfd3d"), os.path.join(HERE, "addons_src", "parametric"), next(p_ for p_ in (os.path.join(HERE, "addons_src", "simulation"), os.path.join(HERE, "dev_addons", "simulation")) if os.path.isdir(p_)),
                os.path.join(HERE, "dev_addons", "solid_fea"), os.path.join(HERE, "shared")]
import numpy as np
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QMouseEvent, QWheelEvent
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication([])
import pyvista as pv
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleUser

import navpivot as NP
import view3d
import viewpick

FAILS = []


def ok(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


NOMOD = Qt.KeyboardModifier.NoModifier
M_, L_, R_ = Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
NOB = Qt.MouseButton.NoButton
BOXES = []
for nme in ("information", "warning", "critical"):
    setattr(QMessageBox, nme, staticmethod(lambda *a, **k: BOXES.append(a[2] if len(a) > 2 else "")))


class Drive:
    """Mouse events for one view (pixels with the origin at the bottom left, as the picks give them)."""

    def __init__(self, plotter, hook):
        self.pl, self.hook = plotter, hook

    def qpos(self, x, y):
        return QPointF(x, self.pl.height() - 1 - y)

    def ev(self, t, x, y, btn, btns, mods=NOMOD):
        q = self.qpos(x, y)
        return QMouseEvent(t, q, QPointF(self.pl.mapToGlobal(QPoint(int(q.x()), int(q.y())))), btn, btns, mods)

    def send(self, t, x, y, btn, btns, mods=NOMOD):
        """Through Qt's own dispatch: the filters of the viewer and of the navigation see it as they would a real one."""
        QApplication.sendEvent(self.pl.interactor, self.ev(t, x, y, btn, btns, mods))

    def press(self, x, y, btn=M_, mods=NOMOD):
        self.send(QEvent.Type.MouseButtonPress, x, y, btn, btn, mods)

    def move(self, x, y, held=M_, mods=NOMOD):
        self.send(QEvent.Type.MouseMove, x, y, NOB, held, mods)

    def release(self, x, y, btn=M_, mods=NOMOD):
        self.send(QEvent.Type.MouseButtonRelease, x, y, btn, NOB, mods)

    def drag(self, x, y, dx, dy, btn=M_, n=6, mods=NOMOD):
        self.press(x, y, btn, mods)
        for i in range(n):
            self.move(x + dx * (i + 1) / n, y + dy * (i + 1) / n, btn, mods)
        self.release(x + dx, y + dy, btn, mods)

    def wheel(self, delta, x, y):
        ev = QWheelEvent(self.qpos(x, y), self.qpos(x, y), QPoint(0, 0), QPoint(0, delta), NOB, NOMOD, Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(self.pl.interactor, ev)


def screen(pl, P):
    return viewpick.project_display(pl, np.atleast_2d(P))


def style_name(pl):
    return type(pl.iren.interactor.GetInteractorStyle()).__name__


# ------------------------------------------------------------------------------------------------------------ 1. the Mesh viewer
import viewer as VW

w = VW.Viewer(quiet=True, threaded=False)
w.resize(1100, 760)
w.show()
w.tabs.setCurrentIndex(0)
app.processEvents()
pl = w.p3
pl.render_window.SetSize(pl.width(), pl.height())
w.load_shape("bone")
w.show_mesh(reset=True)
pl.renderer.ResetCameraClippingRange()
app.processEvents()
ok(w.nav is not None and w.navview is not None and w.nav is w.navview.hook, "the Mesh viewer has the navigation (nav is the hook, as the tabbed window's Flip zoom expects)")
ok(style_name(pl) == "vtkInteractorStyleUser", "the part window's empty mouse style is on")
d = Drive(pl, w.nav)
ok(hasattr(w.nav, "wheel_sign") and hasattr(w.nav, "flip_zoom"), "it has what the tabbed window's Flip zoom needs")
b = w.mesh.bounds
diag = float(np.linalg.norm([b[1] - b[0], b[3] - b[2], b[5] - b[4]]))
ms = w.navview.models()
ok(len(ms) == 1 and len(ms[0][1].tris) == w.mesh.n_cells, f"the mesh is the one thing the view turns about ({len(ms)}, {len(ms[0][1].tris):,} triangles)")

# a cursor on the mesh: its face (the surface point under the cursor, a patch of the mesh)
hit = None
for gx in np.linspace(pl.width() * 0.3, pl.width() * 0.7, 9):
    for gy in np.linspace(pl.height() * 0.3, pl.height() * 0.7, 9):
        r = viewpick.pick_surface(pl, gx, gy, wide=False)
        if r is not None:
            hit = (gx, gy, np.array(r[0]))
            break
    if hit:
        break
ok(hit is not None, "the mesh is on the screen")
gx, gy, hp = hit
cam0 = np.array(pl.camera.GetPosition())
d.press(gx, gy)
ok(w.nav.mode == "rotate" and w.nav.pivot is not None, f"middle press: it turns about {w.nav.pivot}")
ok(w.navview.layer.actor is not None and np.allclose(w.navview.layer.actor.GetProperty().GetColor(), view3d.pivot_rgb(), atol=0.01), "drawn in the pivot colour")
piv = np.array(w.nav.pivot.centre)
s0 = screen(pl, piv)[0]
for i in range(6):
    d.move(gx + 8 * (i + 1), gy - 3 * (i + 1))
s1 = screen(pl, piv)[0]
ok(float(np.abs(s1 - s0).max()) < 1e-6, f"it stays put on the screen while the view turns ({float(np.abs(s1 - s0).max()):.1e} px)")
ok(not np.allclose(pl.camera.GetPosition(), cam0), "and the camera moved")
d.release(gx + 48, gy - 18)
ok(w.navview.layer.actor is None and w.nav.pivot is None, "letting go takes the drawing away")

# a left drag moves nothing
cam0 = np.array(pl.camera.GetPosition())
d.drag(gx, gy, 60, 25, btn=L_)
ok(np.allclose(pl.camera.GetPosition(), cam0), "a left drag moves nothing")
# Ctrl pans, the wheel zooms to the cursor
f0 = np.array(pl.camera.GetFocalPoint())
d.drag(gx, gy, 40, 10, btn=M_, mods=Qt.KeyboardModifier.ControlModifier)
ok(not np.allclose(pl.camera.GetFocalPoint(), f0), "Ctrl + middle drag pans")
w.show_mesh(reset=True)
pl.renderer.ResetCameraClippingRange()
r = viewpick.pick_surface(pl, gx, gy, wide=False)
tp = np.array(r[0])
sx, sy = screen(pl, tp)[0]
for i in range(30):
    d.wheel(-120, sx, sy)
drift = float(np.abs(screen(pl, tp)[0] - np.array([sx, sy])).max())
ok(drift < 1e-3, f"30 notches in: the spot stays under the cursor (drift {drift:.1e} px)")
dist = float(np.linalg.norm(np.array(pl.camera.GetPosition()) - tp))
ok(0.5 * NP.NEAR_STOP * diag < dist < 0.6 * diag, f"the camera is {dist:.3f} from it, no closer than the stop ({NP.NEAR_STOP * w.nav.model_size():.3f})")
w.show_mesh(reset=True)
pl.renderer.ResetCameraClippingRange()

# the zone circle and the section's line are not what the view turns about
hit = None
for gx2 in np.linspace(pl.width() * 0.3, pl.width() * 0.7, 9):                  # the camera was reset: look for a spot on the mesh again
    for gy2 in np.linspace(pl.height() * 0.3, pl.height() * 0.7, 9):
        r = viewpick.pick_surface(pl, gx2, gy2, wide=False)
        if r is not None:
            hit = (gx2, gy2, np.array(r[0]))
            break
    if hit:
        break
gx, gy, hp = hit
w.set_zone(hp)
w.show_mesh(reset=False)
ok(len(w.navview.models()) == 1, "the zone sphere is drawn but only the mesh counts")

# picking the zone centre: a plain left click on the surface, not pyvista's own picking
w.zone_center = None
w.start_pick()
ok(w.picking and w.navview.click_pick is not None, "Pick zone centre: the next left click is waited for")
cam0 = np.array(pl.camera.GetPosition())
d.drag(gx, gy, 50, 20, btn=L_)
ok(w.picking and np.allclose(pl.camera.GetPosition(), cam0), "a left drag is not a pick and does not move the view")
d.press(gx, gy, L_)
d.release(gx, gy, L_)
ok((not w.picking) and w.zone_center is not None and np.allclose(w.zone_center, hp, atol=1e-6 * diag + 1e-6), f"a left click sets the zone centre on the surface ({w.zone_center})")
ok(w.navview.click_pick is None, "and the viewer stops waiting")

# selecting facets: left click and left box, as before
w.show_mesh(reset=True)
pl.renderer.ResetCameraClippingRange()
w.sel_btn.setChecked(True)
ok(w.select_mode, "select mode is on")
d.press(gx, gy, L_)
d.release(gx, gy, L_)
ok(int(w.sel.sum()) == 1, f"a left click selects one facet ({int(w.sel.sum())})")
d.drag(pl.width() * 0.2, pl.height() * 0.2, pl.width() * 0.6, pl.height() * 0.6, btn=L_, n=4)
app.processEvents()
ok(int(w.sel.sum()) > 5, f"a left drag draws a box and selects the facets in it ({int(w.sel.sum())})")
cam0 = np.array(pl.camera.GetPosition())
d.drag(gx, gy, 30, 10, btn=M_)
ok(not np.allclose(pl.camera.GetPosition(), cam0), "the middle button still turns the view in select mode")
w.sel_btn.setChecked(False)
ok(style_name(pl) == "vtkInteractorStyleUser", "leaving select mode leaves the empty style")


# ------------------------------------------------------------------------------------------------------------ 2. the Voxel FEA tab
def first_hit(pl, lo=0.3, hi=0.7, n=9):
    for gx_ in np.linspace(pl.width() * lo, pl.width() * hi, n):
        for gy_ in np.linspace(pl.height() * lo, pl.height() * hi, n):
            r_ = viewpick.pick_surface(pl, gx_, gy_, wide=False)
            if r_ is not None:
                return gx_, gy_, np.array(r_[0])
    return None


import tabs as FT

w2 = FT.VoxelTab(quiet=True, threaded=False)
w2.resize(1200, 780)
w2.show()
app.processEvents()
pl2 = w2.plotter
pl2.render_window.SetSize(pl2.width(), pl2.height())
w2.model_combo.setCurrentText("Cubic frame of bars")
w2.load_test_model()
pl2.renderer.ResetCameraClippingRange()
app.processEvents()
ok(w2.nav is not None and style_name(pl2) == "vtkInteractorStyleUser", "the Voxel FEA tab has the navigation and the empty mouse style")
d2 = Drive(pl2, w2.nav)
w2.show_all.setChecked(True)
w2.refresh_overlays()
names = sorted(w2.actors)
ms2 = w2.navview.models()
ok(len(ms2) == 1 and any(n.startswith("ov_") for n in names), f"the nodes are drawn over the shape ({names}) but only the shape counts ({len(ms2)} model)")
ok(all(len(m.tris) > 0 for a, m in ms2), f"read through its surface: {len(ms2[0][1].tris):,} triangles, {len(ms2[0][1].chains):,} sharp edges, {len(ms2[0][1].corners):,} corners")
h2 = first_hit(pl2)
ok(h2 is not None, "the shape is on the screen")
gx2, gy2, hp2 = h2
cam0 = np.array(pl2.camera.GetPosition())
d2.press(gx2, gy2)
f2 = w2.nav.pivot
ok(f2 is not None, f"middle press: it turns about {f2}")
piv2 = np.array(f2.centre)
s0 = screen(pl2, piv2)[0]
for i in range(6):
    d2.move(gx2 + 8 * (i + 1), gy2 - 3 * (i + 1))
s1 = screen(pl2, piv2)[0]
ok(float(np.abs(s1 - s0).max()) < 1e-6 and not np.allclose(pl2.camera.GetPosition(), cam0), f"it stays put on the screen while the view turns ({float(np.abs(s1 - s0).max()):.1e} px)")
d2.release(gx2 + 48, gy2 - 18)
ok(w2.navview.layer.actor is None, "letting go takes the drawing away")
cam0 = np.array(pl2.camera.GetPosition())
d2.drag(gx2, gy2, 60, 25, btn=L_)
ok(np.allclose(pl2.camera.GetPosition(), cam0), "a left drag moves nothing")
w2.sel_btn.setChecked(True)
ok(w2.select_mode, "Select is on")
w2.set_view(2)
pl2.renderer.ResetCameraClippingRange()
n_sel0 = int(w2.selection_mask().sum()) if w2.nodes is not None else 0
d2.drag(pl2.width() * 0.2, pl2.height() * 0.2, pl2.width() * 0.6, pl2.height() * 0.6, btn=L_, n=4)
app.processEvents()
n_sel = int(w2.selection_mask().sum()) if w2.nodes is not None else 0
ok(n_sel > n_sel0, f"a left drag draws the box and selects nodes ({n_sel0} -> {n_sel})")
cam0 = np.array(pl2.camera.GetPosition())
d2.drag(pl2.width() * 0.5, pl2.height() * 0.5, 30, 10, btn=M_)
ok(not np.allclose(pl2.camera.GetPosition(), cam0), "the middle button still turns the view while Select is on")
w2.sel_btn.setChecked(False)
ok(style_name(pl2) == "vtkInteractorStyleUser", "leaving Select leaves the empty style")

# ------------------------------------------------------------------------------------------------------------ 3. the Truss Generator's 3D view
import truss_core as tc
import truss_tab as tt
import pm_model as pm
import sk_tools as sk

doc3 = pm.Document()
sid3 = doc3.add(pm.new_feature("sketch", plane={"base": "Top"}))["id"]
doc3.rebuild()
m3 = doc3.models[sid3]
sk.add_line(m3, (0, 0), (3000, 0))
sk.add_line(m3, (3000, 0), (1500, 800))
sk.add_line(m3, (1500, 800), (0, 0))
sk.solve_model(m3)
doc3.store_sketch(sid3)
proj = tc.new_project("Nav")
proj["sketch"] = {"doc": doc3.to_json(), "sid": sid3, "name": "Sketch"}
tc.sync_members(proj, tc.SketchSource(doc3.to_json(), sid3))
prof = tc.add_profile(proj, "round_tube")
for mem in proj["members"]:
    mem["profile"] = prof["id"]
folder3 = os.path.join(UD, "Nav.truss")
tc.save(proj, folder3)

t3 = tt.TrussTab(None, folder3)
t3.resize(1300, 800)
t3.show()
for _ in range(3):
    app.processEvents()
v3 = t3.view_m
pl3 = v3.plotter
pl3.render_window.SetSize(pl3.width(), pl3.height())
pl3.renderer.ResetCameraClippingRange()
app.processEvents()
ok(len(t3.built.members) == 3 and not t3.built.errors, "the truss is built: three members")
ok(v3.nav is not None and v3.nav is v3.navview.hook and style_name(pl3) == "vtkInteractorStyleUser", "the 3D view has the navigation and the empty mouse style")
ok(t3.nav is v3.nav, "the tab hands its mouse hook to the tabbed window (Flip zoom)")
d3 = Drive(pl3, v3.nav)
ms3 = v3.navview.models()
n_lines = len(v3.navview.actors())
ok(len(ms3) == 3, f"the three members are what the view turns about; the outlines and the dotted sketch lines are not ({len(ms3)} models, {n_lines} actors counted)")
ok(all(len(m.tris) > 0 and len(m.corners) > 0 for a, m in ms3), f"read off their surfaces: {sum(len(m.tris) for a, m in ms3):,} triangles, {sum(len(m.corners) for a, m in ms3):,} corners")
h3 = first_hit(pl3)
ok(h3 is not None, "a member is on the screen")
gx3, gy3, hp3 = h3
cam0 = np.array(pl3.camera.GetPosition())
d3.press(gx3, gy3)
f3 = v3.nav.pivot
ok(f3 is not None, f"middle press: it turns about {f3}")
piv3 = np.array(f3.centre)
s0 = screen(pl3, piv3)[0]
for i in range(6):
    d3.move(gx3 + 8 * (i + 1), gy3 - 3 * (i + 1))
s1 = screen(pl3, piv3)[0]
ok(float(np.abs(s1 - s0).max()) < 1e-6 and not np.allclose(pl3.camera.GetPosition(), cam0), f"it stays put on the screen while the view turns ({float(np.abs(s1 - s0).max()):.1e} px)")
d3.release(gx3 + 48, gy3 - 18)
ok(v3.navview.layer.actor is None, "letting go takes the drawing away")
cam0 = np.array(pl3.camera.GetPosition())
d3.drag(gx3, gy3, 60, 25, btn=L_)
ok(np.allclose(pl3.camera.GetPosition(), cam0), "a left drag moves nothing")
# the wheel zooms to the surface point under the cursor
pl3.renderer.ResetCameraClippingRange()
h3 = first_hit(pl3)
gx3, gy3, hp3 = h3
before = screen(pl3, hp3)[0]
dist0 = float(np.linalg.norm(np.array(pl3.camera.GetPosition()) - hp3))
for _ in range(3):
    d3.wheel(-120, gx3, gy3)
after = screen(pl3, hp3)[0]
dist1 = float(np.linalg.norm(np.array(pl3.camera.GetPosition()) - hp3))
ok(dist1 < dist0 * 0.95 and float(np.abs(after - before).max()) < 1.5, f"the wheel zooms in on the point under the cursor ({dist0:.0f} -> {dist1:.0f}, it moved {float(np.abs(after - before).max()):.2f} px)")
# Flip zoom reaches the view through the tab
w0 = t3.nav.wheel_sign
t3.nav.flip_zoom(w0 == 1)
ok(t3.nav.wheel_sign == -w0, "Flip zoom turns the wheel the other way")
before = float(np.linalg.norm(np.array(pl3.camera.GetPosition()) - hp3))
d3.wheel(-120, gx3, gy3)
ok(float(np.linalg.norm(np.array(pl3.camera.GetPosition()) - hp3)) > before, "and a roll that zoomed in now zooms out")
t3.nav.flip_zoom(w0 == -1)
ok(t3.nav.wheel_sign == w0, "put back")
# a click that picks a point on a member
pl3.view_isometric()
pl3.reset_camera()
pl3.renderer.ResetCameraClippingRange()
app.processEvents()
h3 = first_hit(pl3)
gx3, gy3, hp3 = h3
GOT = []
ok(v3.enable_pick(GOT.append), "enable_pick is accepted")
d3.press(gx3, gy3, L_)
d3.release(gx3, gy3, L_)
ok(len(GOT) == 1 and float(np.linalg.norm(np.array(GOT[0]) - hp3)) < 1e-3 * max(1.0, float(np.linalg.norm(hp3))), f"a left click calls back with the point on the member ({GOT[:1]})")
d3.drag(gx3, gy3, 40, 0, btn=L_)
ok(len(GOT) == 1, "a left drag does not pick")
v3.disable_pick()
d3.press(gx3, gy3, L_)
d3.release(gx3, gy3, L_)
ok(len(GOT) == 1, "after disable_pick a click picks nothing")
ok(style_name(pl3) == "vtkInteractorStyleUser", "the empty style is still on")
# the member drawn again (a change in the sketch) is read again
t3.refresh_all()
for _ in range(3):
    app.processEvents()
ok(len(v3.navview.models()) == 3, "after the truss is drawn again the three members are still what counts")

# ------------------------------------------------------------------------------------------------------------ 4. the 3D FEA window (and the Thermal and Fluid windows on the same view)
import shutil
import solid_tab

T4 = tempfile.mkdtemp(prefix="opara_nav4_")
doc4 = pm.Document()
doc4.params = {"T": "10"}
sid4 = doc4.add(pm.new_feature("sketch", plane={"base": "Top"}))["id"]
doc4.rebuild()
m4 = doc4.models[sid4]
r4 = sk.add_rect_corner(m4, (0, 0), (100, 10))
m4.add_con("dim_h", [("ln", r4["lns"][0])], value=100.0)
m4.add_con("dim_v", [("ln", r4["lns"][1])], value=10.0)
sk.solve_model(m4)
doc4.store_sketch(sid4)
doc4.add(pm.new_feature("extrude", sketch=sid4, depth="T"))
doc4.rebuild()
part4 = os.path.join(T4, "bar.gpd")
open(part4, "w").write(doc4.to_json())

w4 = solid_tab.SolidWindow(threaded=False)
w4.resize(1300, 800)
w4.show()
ok(w4.create_project(os.path.join(T4, "bar_nav")) and w4.import_file(part4), "a 3D FEA project with a bar")
for _ in range(3):
    app.processEvents()
v4 = w4.view
pl4 = v4.plotter
pl4.render_window.SetSize(pl4.width(), pl4.height())
pl4.renderer.ResetCameraClippingRange()
app.processEvents()
ok(v4.nav is not None and v4.nav is v4.navview.hook and style_name(pl4) == "vtkInteractorStyleUser", "the 3D view has the navigation and the empty mouse style")
ok(w4.nav is v4.nav, "the window hands its mouse hook to the tabbed window (Flip zoom)")
d4 = Drive(pl4, v4.nav)
ms4 = v4.navview.models()
ok(len(ms4) == 1 and len(ms4[0][1].tris) >= 12, f"the bar is what the view turns about ({len(ms4)} model, {len(ms4[0][1].tris) if ms4 else 0} triangles)")
ok(len(ms4[0][1].corners) == 8, f"read off the surface: the bar has {len(ms4[0][1].corners)} corners")
h4 = first_hit(pl4)
ok(h4 is not None, "the bar is on the screen")
gx4, gy4, hp4 = h4
cam0 = np.array(pl4.camera.GetPosition())
d4.press(gx4, gy4)
f4 = v4.nav.pivot
ok(f4 is not None, f"middle press: it turns about {f4}")
piv4 = np.array(f4.centre)
s0 = screen(pl4, piv4)[0]
for i in range(6):
    d4.move(gx4 + 8 * (i + 1), gy4 - 3 * (i + 1))
s1 = screen(pl4, piv4)[0]
ok(float(np.abs(s1 - s0).max()) < 1e-6 and not np.allclose(pl4.camera.GetPosition(), cam0), f"it stays put on the screen while the view turns ({float(np.abs(s1 - s0).max()):.1e} px)")
d4.release(gx4 + 48, gy4 - 18)
ok(v4.navview.layer.actor is None, "letting go takes the drawing away")
cam0 = np.array(pl4.camera.GetPosition())
d4.drag(gx4, gy4, 60, 25, btn=L_)
ok(np.allclose(pl4.camera.GetPosition(), cam0), "a left drag moves nothing")
# a left click still picks a face (the viewer's own observers), with the General selector
pl4.view_isometric()
pl4.reset_camera()
pl4.renderer.ResetCameraClippingRange()
app.processEvents()
h4 = first_hit(pl4)
gx4, gy4, hp4 = h4
PICKED = []
v4.on_pick = lambda fid, pt: PICKED.append((fid, pt))
v4.set_kind("face")
d4.press(gx4, gy4, L_)
d4.release(gx4, gy4, L_)
ok(len(PICKED) == 1, f"a left click still picks a face ({PICKED[:1] and PICKED[0][0]})")
d4.drag(gx4, gy4, 40, 0, btn=L_)
ok(len(PICKED) == 1, "a left drag does not pick")
before = screen(pl4, hp4)[0]
dist0 = float(np.linalg.norm(np.array(pl4.camera.GetPosition()) - hp4))
d4.wheel(-120, gx4, gy4)
d4.wheel(-120, gx4, gy4)
after = screen(pl4, hp4)[0]
dist1 = float(np.linalg.norm(np.array(pl4.camera.GetPosition()) - hp4))
ok(dist1 < dist0 * 0.97 and float(np.abs(after - before).max()) < 1.5, f"the wheel zooms in on the point under the cursor ({dist0:.0f} -> {dist1:.0f}, it moved {float(np.abs(after - before).max()):.2f} px)")
w0 = w4.nav.wheel_sign
w4.nav.flip_zoom(w0 == 1)
before_d = float(np.linalg.norm(np.array(pl4.camera.GetPosition()) - hp4))
d4.wheel(-120, gx4, gy4)
ok(float(np.linalg.norm(np.array(pl4.camera.GetPosition()) - hp4)) > before_d, "Flip zoom turns the wheel the other way")
w4.nav.flip_zoom(w0 == -1)
# the mesh drawn over the part (Mesh focus) and the result: the visible surface is what counts
n_before = len(v4.navview.models())
ok(n_before == 1, "only the part counts while it is the only surface on show")
w4.close()
w4.deleteLater()

# the 3D Thermal and 3D Fluid windows are built on the same view
import thermal3d_tab as tt3
import cfd3d_tab as ft3
w5 = tt3.ThermalWindow(threaded=False)
w5.resize(1100, 720)
w5.show()
app.processEvents()
ok(w5.nav is not None and w5.nav is w5.view.navview.hook, "the 3D Thermal window has the navigation and hands it to Flip zoom")
w5.close()
w6 = ft3.FluidWindow(threaded=False)
w6.resize(1100, 720)
w6.show()
app.processEvents()
ok(w6.nav is not None and w6.nav is w6.view.navview.hook, "the 3D Fluid window has the navigation and hands it to Flip zoom")
pl6 = w6.view.plotter
actors_before = len(w6.view.navview.actors())
ln = pl6.add_mesh(pv.Line((0, 0, 0), (1, 1, 1)), pickable=True)
w6.view.scene["lines"] = ln
ok(w6.view.nav_ignore(ln) and not w6.view.nav_ignore(pl6.add_mesh(pv.Cube(), pickable=True)), "a flow line does not count, a surface does")
w6.close()
shutil.rmtree(T4, ignore_errors=True)

# ------------------------------------------------------------------------------------------------------------ 5. Render Studio
import render_studio as rst

part5 = os.path.join(UD, "plate5.gpd")
doc5 = pm.Document()
sid5 = doc5.add(pm.new_feature("sketch", plane={"base": "Top"}))["id"]
doc5.rebuild()
m5 = doc5.models[sid5]
sk.add_rect_corner(m5, (0, 0), (60, 20))
sk.solve_model(m5)
doc5.store_sketch(sid5)
doc5.add(pm.new_feature("extrude", sketch=sid5, depth="40"))
doc5.rebuild()
open(part5, "w").write(doc5.to_json())

w7 = rst.RenderStudio()
w7.resize(1300, 800)
w7.show()
w7.open_any(part5)
for _ in range(3):
    app.processEvents()
pl7 = w7.pl
ok(pl7 is not None and w7.nav is not None and w7.nav is w7.navview.hook and style_name(pl7) == "vtkInteractorStyleUser", "Render Studio has the navigation and the empty mouse style")
d7 = Drive(pl7, w7.nav)
for mode in ("previs", "preview"):
    w7.set_mode(mode)
    for _ in range(3):
        app.processEvents()
    pl7.render_window.SetSize(pl7.width(), pl7.height())
    pl7.reset_camera()
    pl7.renderer.ResetCameraClippingRange()
    ms7 = w7.navview.models()
    ok(len(ms7) == 1 and len(ms7[0][1].corners) == 8, f"{mode}: the plate is what the view turns about ({len(ms7)} model, {len(ms7[0][1].corners) if ms7 else 0} corners); the floor, the lights and the cameras are not")
    h7 = first_hit(pl7)
    ok(h7 is not None, f"{mode}: the plate is on the screen")
    gx7, gy7, hp7 = h7
    cam0 = np.array(pl7.camera.GetPosition())
    d7.press(gx7, gy7)
    f7 = w7.nav.pivot
    ok(f7 is not None, f"{mode}: middle press: it turns about {f7}")
    piv7 = np.array(f7.centre)
    s0 = screen(pl7, piv7)[0]
    for i in range(6):
        d7.move(gx7 + 8 * (i + 1), gy7 - 3 * (i + 1))
    s1 = screen(pl7, piv7)[0]
    ok(float(np.abs(s1 - s0).max()) < 1e-6 and not np.allclose(pl7.camera.GetPosition(), cam0), f"{mode}: it stays put on the screen while the view turns ({float(np.abs(s1 - s0).max()):.1e} px)")
    d7.release(gx7 + 48, gy7 - 18)
    cam0 = np.array(pl7.camera.GetPosition())
    d7.drag(gx7, gy7, 60, 25, btn=L_)
    ok(np.allclose(pl7.camera.GetPosition(), cam0), f"{mode}: a left drag moves nothing")
    h7 = first_hit(pl7)
    gx7, gy7, hp7 = h7
    before = screen(pl7, hp7)[0]
    dist0 = float(np.linalg.norm(np.array(pl7.camera.GetPosition()) - hp7))
    d7.wheel(-120, gx7, gy7)
    d7.wheel(-120, gx7, gy7)
    after = screen(pl7, hp7)[0]
    dist1 = float(np.linalg.norm(np.array(pl7.camera.GetPosition()) - hp7))
    ok(dist1 < dist0 * 0.97 and float(np.abs(after - before).max()) < 1.5, f"{mode}: the wheel zooms in on the point under the cursor ({dist0:.0f} -> {dist1:.0f}, it moved {float(np.abs(after - before).max()):.2f} px)")
w7.close()

# ------------------------------------------------------------------------------------------------------------ 6. the Part Generator and its Gear systems preview
import partgen_dialog as pgd

doc8 = pm.Document()
dlg = pgd.PartGenDialog(doc8, None, None)
dlg.resize(1100, 660)
dlg.show()
dlg.set_kind("Spur gear")
dlg.refresh()
for _ in range(3):
    app.processEvents()
pl8 = dlg.plotter
ok(pl8 is not None and dlg.nav is not None and dlg.nav is dlg.navview.hook and style_name(pl8) == "vtkInteractorStyleUser", "the Part Generator preview has the navigation and the empty mouse style")
d8 = Drive(pl8, dlg.nav)
pl8.render_window.SetSize(pl8.width(), pl8.height())
pl8.reset_camera()
pl8.renderer.ResetCameraClippingRange()
ms8 = dlg.navview.models()
ok(len(ms8) == 1 and len(ms8[0][1].tris) > 100, f"the gear is what the preview turns about ({len(ms8)} model, {len(ms8[0][1].tris) if ms8 else 0} triangles); its edge lines are not")
h8 = first_hit(pl8)
ok(h8 is not None, "the gear is on the screen")
gx8, gy8, hp8 = h8
cam0 = np.array(pl8.camera.GetPosition())
d8.press(gx8, gy8)
f8 = dlg.nav.pivot
ok(f8 is not None, f"middle press: it turns about {f8}")
piv8 = np.array(f8.centre)
s0 = screen(pl8, piv8)[0]
for i in range(6):
    d8.move(gx8 + 8 * (i + 1), gy8 - 3 * (i + 1))
s1 = screen(pl8, piv8)[0]
ok(float(np.abs(s1 - s0).max()) < 1e-6 and not np.allclose(pl8.camera.GetPosition(), cam0), f"it stays put on the screen while the view turns ({float(np.abs(s1 - s0).max()):.1e} px)")
d8.release(gx8 + 48, gy8 - 18)
cam0 = np.array(pl8.camera.GetPosition())
d8.drag(gx8, gy8, 60, 25, btn=L_)
ok(np.allclose(pl8.camera.GetPosition(), cam0), "a left drag moves nothing")
h8 = first_hit(pl8)
gx8, gy8, hp8 = h8
before = screen(pl8, hp8)[0]
dist0 = float(np.linalg.norm(np.array(pl8.camera.GetPosition()) - hp8))
d8.wheel(-120, gx8, gy8)
d8.wheel(-120, gx8, gy8)
after = screen(pl8, hp8)[0]
dist1 = float(np.linalg.norm(np.array(pl8.camera.GetPosition()) - hp8))
ok(dist1 < dist0 * 0.97 and float(np.abs(after - before).max()) < 1.5, f"the wheel zooms in on the point under the cursor ({dist0:.0f} -> {dist1:.0f}, it moved {float(np.abs(after - before).max()):.2f} px)")
dlg.edits["teeth"].setText("24")
dlg.edits["teeth"].textEdited.emit("24")
dlg.refresh()
ok(len(dlg.navview.models()) == 1, "the gear drawn again (another tooth count) is the one thing it turns about")

# the Gear systems tab
pg = dlg.systems
pg.solve_now()
ok(pg.result is not None, "a gear train is solved")
pg.preview()
for _ in range(3):
    app.processEvents()
ok(pg.plotter is not None and pg.nav is not None and pg.nav is pg.navview.hook and style_name(pg.plotter) == "vtkInteractorStyleUser", "the Gear systems preview has the navigation and the empty mouse style")
ms9 = pg.navview.models()
ok(len(ms9) >= 2, f"the gears are what it turns about ({len(ms9)} models)")
pl9 = pg.plotter
pl9.render_window.SetSize(pl9.width(), pl9.height())
pl9.reset_camera()
pl9.renderer.ResetCameraClippingRange()
h9 = first_hit(pl9)
ok(h9 is not None, "a gear is on the screen")
if h9 is not None:
    d9 = Drive(pl9, pg.nav)
    gx9, gy9, hp9 = h9
    cam0 = np.array(pl9.camera.GetPosition())
    d9.press(gx9, gy9)
    f9 = pg.nav.pivot
    ok(f9 is not None, f"middle press: it turns about {f9}")
    for i in range(4):
        d9.move(gx9 + 8 * (i + 1), gy9 - 3 * (i + 1))
    d9.release(gx9 + 32, gy9 - 12)
    ok(not np.allclose(pl9.camera.GetPosition(), cam0), "the view turned")
dlg.close()

# ------------------------------------------------------------------------------------------------------------ 7. the Simulation slice dialog
import sim_slice as ss

doc10 = pm.Document()
sid10 = doc10.add(pm.new_feature("sketch", plane={"base": "Top"}))["id"]
doc10.rebuild()
m10 = doc10.models[sid10]
sk.add_rect_corner(m10, (0, 0), (60, 20))
sk.solve_model(m10)
doc10.store_sketch(sid10)
doc10.add(pm.new_feature("extrude", sketch=sid10, depth="40"))
doc10.rebuild()
import slice3d
planes10 = [(nm_, slice3d.base_spec(nm_)) for nm_ in ("Front", "Top", "Right")]
bodies10 = [("plate", doc10.solid, doc10.material)]
dlg10 = ss.SliceDialog(None, planes10, bodies10, None)
dlg10.resize(1000, 640)
dlg10.show()
for _ in range(3):
    app.processEvents()
pl10 = dlg10.pl
ok(pl10 is not None and dlg10.nav is not None and dlg10.nav is dlg10.navview.hook and style_name(pl10) == "vtkInteractorStyleUser", "the slice dialog's small view has the navigation and the empty mouse style")
d10 = Drive(pl10, dlg10.nav)
pl10.render_window.SetSize(pl10.width(), pl10.height())
pl10.reset_camera()
pl10.renderer.ResetCameraClippingRange()
dlg10.update_preview()
ms10 = dlg10.navview.models()
ok(len(ms10) == 1 and len(ms10[0][1].corners) == 8, f"the plate is what the view turns about ({len(ms10)} model, {len(ms10[0][1].corners) if ms10 else 0} corners); the planes and the cut are not")
h10 = first_hit(pl10)
ok(h10 is not None, "the plate is on the screen")
gx10, gy10, hp10 = h10
cam0 = np.array(pl10.camera.GetPosition())
d10.press(gx10, gy10)
f10 = dlg10.nav.pivot
ok(f10 is not None, f"middle press: it turns about {f10}")
piv10 = np.array(f10.centre)
s0 = screen(pl10, piv10)[0]
for i in range(6):
    d10.move(gx10 + 8 * (i + 1), gy10 - 3 * (i + 1))
s1 = screen(pl10, piv10)[0]
ok(float(np.abs(s1 - s0).max()) < 1e-6 and not np.allclose(pl10.camera.GetPosition(), cam0), f"it stays put on the screen while the view turns ({float(np.abs(s1 - s0).max()):.1e} px)")
d10.release(gx10 + 48, gy10 - 18)
cam0 = np.array(pl10.camera.GetPosition())
d10.drag(gx10, gy10, 60, 25, btn=L_)
ok(np.allclose(pl10.camera.GetPosition(), cam0), "a left drag moves nothing")
# a left click on a flat face of the model still chooses it
pl10.view_isometric()
pl10.reset_camera()
pl10.renderer.ResetCameraClippingRange()
app.processEvents()
h10 = first_hit(pl10)
gx10, gy10, hp10 = h10
CHOSEN = []
dlg10.choose = lambda hit: CHOSEN.append(hit)
d10.press(gx10, gy10, L_)
d10.release(gx10, gy10, L_)
ok(len(CHOSEN) == 1, f"a left click still chooses what is under it ({CHOSEN[:1] and CHOSEN[0][0]})")
before = screen(pl10, hp10)[0]
dist0 = float(np.linalg.norm(np.array(pl10.camera.GetPosition()) - hp10))
d10.wheel(-120, gx10, gy10)
d10.wheel(-120, gx10, gy10)
after = screen(pl10, hp10)[0]
dist1 = float(np.linalg.norm(np.array(pl10.camera.GetPosition()) - hp10))
ok(dist1 < dist0 * 0.97 and float(np.abs(after - before).max()) < 1.5, f"the wheel zooms in on the point under the cursor ({dist0:.0f} -> {dist1:.0f}, it moved {float(np.abs(after - before).max()):.2f} px)")
dlg10.close()

print()
print("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")
sys.exit(1 if FAILS else 0)
