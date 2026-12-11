"""The part window's mouse in the other 3D viewers, one section each (the engine is tested by test_nav_view.py).   python test_nav_viewers.py

  1. the Mesh viewer (dev_addons/mesh/viewer.py): middle drag turns about a feature of the mesh, only the mesh counts (not the zone sphere), the zone pick
     and the facet selection (click and box) still work with a plain left click / drag, a left drag moves nothing
  2. the Voxel FEA tab (dev_addons/fea3d/tabs.py): the same on the voxel surface, the nodes drawn over it do not count, the box that selects nodes works
  3. the Truss Generator's 3D view (addons_src/truss/truss_tab.py): the same on the members, the outlines and the dotted sketch lines do not count, the click that picks a point on a
     member (enable_pick) still works with the empty style, the tabbed window's Flip zoom reaches the view through the tab
Real Qt events are sent to the widgets, the same way the mouse reaches them."""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import math
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "tests_support"), os.path.join(HERE, "dev_addons", "mesh"), os.path.join(HERE, "dev_addons", "fea3d"), os.path.join(HERE, "addons_src", "truss"),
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

print()
print("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")
sys.exit(1 if FAILS else 0)
