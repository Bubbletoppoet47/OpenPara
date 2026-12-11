"""Turning and zooming in the other 3D viewers (navview.py): the part window's mouse, with the features read off meshes.   python test_nav_view.py

  - the shape of a mesh: points joined, smooth patches, sharp-edge chains and corners (a cube, a cylinder, a grid of cells, a mesh of loose triangles)
  - a plain pyvista view with navview.attach: which feature the view turns about (under the cursor, else the nearest one on the screen, hidden ones left
    out), the middle button down draws it in the pivot colour, the pivot stays put on the screen, nothing in view = the old turn about the centre
  - lines drawn on their own (a truss) are edges, their ends points
  - Ctrl / Shift with the middle button, the wheel zooms to the cursor, a left drag moves nothing
Pixels are checked against a separate calculation (the cube's corners and edges projected by hand) so the test does not use what it tests."""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import math
import os
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QMouseEvent, QWheelEvent
from PyQt6.QtWidgets import QApplication, QMainWindow
app = QApplication([])
import pyvista as pv
from pyvistaqt import QtInteractor
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleUser

import nav
import navpivot as NP
import navview as NV
import settings
import view3d
import viewpick

FAILS = []


def ok(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


M_ = Qt.MouseButton.MiddleButton
NOMOD = Qt.KeyboardModifier.NoModifier
rng = np.random.default_rng(11)

# ------------------------------------------------------------------------------------------------------------ 1. the shape of a mesh
cube = pv.Box(bounds=(-10, 10, -10, 10, -10, 10)).triangulate()
P, T = np.asarray(cube.points), cube.faces.reshape(-1, 4)[:, 1:]
lab, segs = NV.smooth_patches(P, T)
ok(len(set(lab)) == 6, f"a cube is 6 smooth patches ({len(set(lab))})")
ch, corners = NV.chains_of(segs, P)
ok(len(ch) == 12 and len(corners) == 8, f"and 12 edges between 8 corners ({len(ch)}, {len(corners)})")
ok(all(len(c) == 2 for c in ch), "each edge of the cube is one straight chain")

cyl = pv.Cylinder(center=(0, 0, 0), direction=(0, 0, 1), radius=5, height=10, resolution=48, capping=True).triangulate()     # its rim points are twice (side and cap)
wp, wt = NV.weld(np.asarray(cyl.points), cyl.faces.reshape(-1, 4)[:, 1:])
ok(len(wp) < cyl.n_points, f"coincident points are joined ({cyl.n_points} -> {len(wp)})")
lab, segs = NV.smooth_patches(wp, wt)
ch, corners = NV.chains_of(segs, wp)
ok(len(set(lab)) == 3, f"a cylinder is the side and two caps ({len(set(lab))} patches)")
ok(len(ch) == 2 and len(corners) == 0, f"with two closed rims and no corner ({len(ch)} chains, {len(corners)} corners)")
ok(all(np.array_equal(c[:1], c[-1:]) for c in ch), "the rims are closed loops")
ctr = [NP.bbox_centre(wp[c]) for c in ch]
ok(sorted(round(float(c[2]), 6) for c in ctr) == [-5.0, 5.0] and all(abs(c[0]) < 1e-9 and abs(c[1]) < 1e-9 for c in ctr), "the middle of a rim is the centre of its circle")

# a sphere has one patch and nothing sharp
sph = pv.Sphere(radius=5, theta_resolution=40, phi_resolution=40).triangulate()
lab, segs = NV.smooth_patches(np.asarray(sph.points), sph.faces.reshape(-1, 4)[:, 1:])
ok(len(set(lab)) == 1 and len(segs) == 0, "a smooth sphere is one patch with no sharp edge")

# an open sheet: its border is a sharp loop
sheet = pv.Plane(i_size=10, j_size=10, i_resolution=6, j_resolution=6).triangulate()
lab, segs = NV.smooth_patches(np.asarray(sheet.points), sheet.faces.reshape(-1, 4)[:, 1:])
ch, corners = NV.chains_of(segs, np.asarray(sheet.points))
ok(len(set(lab)) == 1 and len(ch) == 4 and len(corners) == 4, f"an open flat sheet: one patch, its border cut into four edges at its corners ({len(ch)}, {len(corners)})")

# ------------------------------------------------------------------------------------------------------------ 2. a plain view
win = QMainWindow()
pl = QtInteractor(win)
win.setCentralWidget(pl)
win.resize(900, 700)
win.show()
app.processEvents()
pl.render_window.SetSize(pl.width(), pl.height())
box = pv.Box(bounds=(-10, 10, -10, 10, -10, 10))
a_box = pl.add_mesh(box, color="#999999")
cylm = pv.Cylinder(center=(40, 0, 0), direction=(0, 0, 1), radius=5, height=10, resolution=40, capping=True)
a_cyl = pl.add_mesh(cylm, color="#999999")
a_tr = pl.add_mesh(pv.Line((-30, -40, 0), (-10, -40, 0)), color="black", line_width=3)
CAM0 = [(60, -90, 50), (10, -10, 0), (0, 0, 1)]
msgs = []


def reset_cam():
    pl.camera_position = CAM0
    pl.renderer.ResetCameraClippingRange()
    pl.render()


reset_cam()
nv = NV.attach(pl, say=msgs.append)
ok(isinstance(pl.iren.interactor.GetInteractorStyle(), vtkInteractorStyleUser), "the part window's empty mouse style is on: a left drag moves nothing")
ok(nv.hook.cube is None and nv.hook.lock is False, "no view cube and no Lock view here")
ok(nv.hook.owns_right is False, "the right button stays with the viewer")


def press(x, y, mods=NOMOD):
    ev = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(x, pl.height() - 1 - y), QPointF(pl.mapToGlobal(QPoint(int(x), int(pl.height() - 1 - y)))), M_, M_, mods)
    return nv.hook.eventFilter(pl, ev)


def move(x, y):
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(x, pl.height() - 1 - y), QPointF(pl.mapToGlobal(QPoint(int(x), int(pl.height() - 1 - y)))), Qt.MouseButton.NoButton, M_, NOMOD)
    return nv.hook.eventFilter(pl, ev)


def release(x, y):
    ev = QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(x, pl.height() - 1 - y), QPointF(pl.mapToGlobal(QPoint(int(x), int(pl.height() - 1 - y)))), M_, Qt.MouseButton.NoButton, NOMOD)
    return nv.hook.eventFilter(pl, ev)


def wheel(delta, x, y):
    ev = QWheelEvent(QPointF(x, pl.height() - 1 - y), QPointF(x, pl.height() - 1 - y), QPoint(0, 0), QPoint(0, delta), Qt.MouseButton.NoButton, NOMOD,
                     Qt.ScrollPhase.NoScrollPhase, False)
    return nv.hook.eventFilter(pl, ev)


def scr(P_):
    return viewpick.project_display(pl, np.atleast_2d(P_))


def ms_summary():
    return [(len(m.tris), len(m.chains), len(m.corners), len(m.lines)) for a, m in nv.models()]


ok(sorted(ms_summary()) == sorted([(12, 12, 8, 0), (156, 2, 0, 0), (0, 0, 0, 1)]), f"the three drawn things are read as a cube, a cylinder and a line: {ms_summary()}")

# the oracle: which cube corners / edges can be seen from here
cam = np.array(CAM0[0], float)
CUBE_C = np.array([[x, y, z] for x in (-10, 10) for y in (-10, 10) for z in (-10, 10)], float)
FACES = [((1, 0, 0), 10), ((-1, 0, 0), 10), ((0, 1, 0), 10), ((0, -1, 0), 10), ((0, 0, 1), 10), ((0, 0, -1), 10)]
front = [i for i, (n, d) in enumerate(FACES) if np.dot(n, cam) - d > 0]                     # faces whose outside the camera is on
ok(len(front) == 3, "three faces of the cube face the camera")
vis_corner = [c for c in CUBE_C if any(abs(np.dot(FACES[i][0], c) - FACES[i][1]) < 1e-9 for i in front)]
hid_corner = [c for c in CUBE_C if not any(abs(np.dot(FACES[i][0], c) - FACES[i][1]) < 1e-9 for i in front)]
EDGES = [(a, b) for i, a in enumerate(CUBE_C) for b in CUBE_C[i + 1:] if int(np.sum(np.abs(a - b) > 0)) == 1]
vis_edge = [(a, b) for a, b in EDGES if sum(1 for i in front if all(abs(np.dot(FACES[i][0], q) - FACES[i][1]) < 1e-9 for q in (a, b))) >= 1]
ok(len(vis_corner) == 7 and len(vis_edge) == 9, f"seven corners and nine edges can be seen ({len(vis_corner)}, {len(vis_edge)})")


def feat_at(x, y):
    f = nv.nav_feature(x, y)
    return f


# on a face
top_pt = np.array([3.0, 2.0, 10.0])
sx, sy = scr(top_pt)[0]
f = feat_at(sx, sy)
ok(f is not None and f.kind == "face" and np.allclose(f.centre, [0, 0, 10], atol=1e-9), f"on the top face: the face, its centre ({f})")
front_pt = np.array([2.0, -10.0, 3.0])
sx, sy = scr(front_pt)[0]
f = feat_at(sx, sy)
ok(f is not None and f.kind == "face" and np.allclose(f.centre, [0, -10, 0], atol=1e-9), f"on the front face: the face, its centre ({f})")

# close to an edge (inside the General pick distance): the edge, even though the cursor is over a face
reach = view3d.pick_px("general")
mid = np.array([0.0, -10.0, 10.0])
s0 = scr(mid)[0]
a_, b_ = scr(np.array([-10.0, -10.0, 10.0]))[0], scr(np.array([10.0, -10.0, 10.0]))[0]
dirn = (b_ - a_) / np.linalg.norm(b_ - a_)
perp = np.array([-dirn[1], dirn[0]])
f = feat_at(*(s0 + perp * min(2.0, reach - 1)))
ok(f is not None and f.kind == "edge" and np.allclose(f.centre, mid, atol=1e-9), f"close to the top front edge: that edge, its middle ({f})")

# close to a corner
cor = np.array([10.0, -10.0, 10.0])
f = feat_at(*(scr(cor)[0] + np.array([1.5, -1.0])))
ok(f is not None and f.kind == "point" and np.allclose(f.centre, cor, atol=1e-9), f"close to a corner: the corner ({f})")

# a hidden corner is not taken even when the cursor is exactly over it
hid = hid_corner[0]
for hc in hid_corner:
    s_ = scr(hc)[0]
    f = feat_at(*s_)
    if f is not None and f.kind == "point" and np.allclose(f.centre, hc, atol=1e-6):
        ok(False, f"the hidden corner {hc} was taken")
        break
else:
    ok(True, f"none of the {len(hid_corner)} hidden corners is taken with the cursor on it")

# the cylinder: a rim is an edge whose middle is the circle's centre; its cap is a face
rim_pt = np.array([40.0, -5.0, 5.0])          # on the rim nearest the camera
f = feat_at(*(scr(np.array([40.0, -5.0, 5.0]))[0] + np.array([0.0, 1.5])))
ok(f is not None and f.kind == "edge" and np.allclose(f.centre, [40, 0, 5], atol=1e-6), f"on the cylinder's top rim: the edge, the circle's centre ({f})")
cap_pt = np.array([40.0, 1.0, 5.0])
f = feat_at(*scr(cap_pt)[0])
ok(f is not None and f.kind == "face" and np.allclose(f.centre, [40, 0, 5], atol=1e-6), f"on the cylinder's cap: the face, its centre ({f})")
side_pt = np.array([40.0 - 5 * math.cos(math.radians(55)), -5 * math.sin(math.radians(55)), 0.0])
f = feat_at(*scr(side_pt)[0])
ok(f is not None and f.kind == "face" and np.allclose(f.centre, [40, 0, 0], atol=1e-6), f"on its side: the side's centroid on the axis ({f})")

# a line drawn on its own
f = feat_at(*(scr(np.array([-20.0, -40.0, 0.0]))[0] + np.array([0.0, 2.0])))
ok(f is not None and f.kind == "edge" and np.allclose(f.centre, [-20, -40, 0], atol=1e-6), f"on a line: the line, its middle ({f})")
f = feat_at(*(scr(np.array([-30.0, -40.0, 0.0]))[0] + np.array([1.0, 1.0])))
ok(f is not None and f.kind == "point" and np.allclose(f.centre, [-30, -40, 0], atol=1e-6), f"at the end of a line: the end ({f})")

# off everything: the nearest visible corner or edge of the cube (cursors on the far left, away from the cylinder and the line)
bad, n_off = 0, 0
worst = 0.0
VPTS = np.array(vis_corner)
for k in range(60):
    c0 = scr(np.array([-10.0, -10.0, 0.0]))[0] + np.array([rng.uniform(-170, -25), rng.uniform(-90, 90)])
    if not (0 <= c0[0] < pl.width() and 0 <= c0[1] < pl.height()):
        continue
    r = nv.surface(*c0)
    if r is not None:
        continue
    # the truss line and the cylinder are far away, but keep to cursors for which the cube is certainly the nearest thing
    far = [np.hypot(*(scr(q)[0] - c0)) for q in (np.array([-30.0, -40.0, 0.0]), np.array([-10.0, -40.0, 0.0]), np.array([35.0, 0.0, 0.0]))]
    sc = scr(VPTS)
    dc = np.hypot(sc[:, 0] - c0[0], sc[:, 1] - c0[1]).min()
    de = min(float(viewpick.seg_distance_px(c0, scr(a)[0][None, :], scr(b)[0][None, :])[0]) for a, b in vis_edge)
    if min(far) < min(dc, de) + 3:
        continue
    n_off += 1
    f = feat_at(*c0)
    best = min(dc, de)
    if f is None:
        bad += 1
        continue
    if f.kind == "point":
        got = float(np.hypot(*(scr(f.centre)[0] - c0)))
    elif f.kind == "edge":
        got = min(float(viewpick.seg_distance_px(c0, scr(a)[0][None, :], scr(b)[0][None, :])[0]) for a, b in vis_edge if np.allclose(NP.bbox_centre(np.array([a, b])), f.centre, atol=1e-6)) \
            if any(np.allclose(NP.bbox_centre(np.array([a, b])), f.centre, atol=1e-6) for a, b in vis_edge) else 1e9
    else:
        got = 1e9
    worst = max(worst, abs(got - best))
    if got > best + NP.TIE_PX + 1e-6 or got > 1e8:
        bad += 1
ok(n_off >= 20 and bad == 0, f"{n_off} cursors off every surface: the nearest visible corner or edge of the cube each time (worst gap to the separate calculation {worst:.2f} px)")

# ------------------------------------------------------------------------------------------------------------ 3. the middle button
sx, sy = scr(np.array([3.0, 2.0, 10.0]))[0]
before = (np.array(pl.camera.GetPosition()), np.array(pl.camera.GetFocalPoint()))
ok(press(sx, sy) is True, "the middle button press is taken")
ok(nv.hook.pivot is not None and nv.hook.pivot.kind == "face" and np.allclose(nv.hook.pivot.centre, [0, 0, 10]), "it turns about the face under the cursor")
lay = nv.layer.actor
ok(lay is not None, "the feature is drawn as soon as the button is down")
col = np.array(lay.GetProperty().GetColor())
ok(np.allclose(col, view3d.pivot_rgb(), atol=0.01), f"in the pivot colour {np.round(col, 2).tolist()}")
S0 = scr(np.array([0.0, 0.0, 10.0]))[0]
for i in range(8):
    move(sx + 9 * (i + 1), sy - 4 * (i + 1))
S1 = scr(np.array([0.0, 0.0, 10.0]))[0]
ok(float(np.abs(S1 - S0).max()) < 1e-6, f"the view turns and the pivot stays where it is on the screen ({float(np.abs(S1 - S0).max()):.1e} px)")
ok(not np.allclose(pl.camera.GetPosition(), before[0]), "the camera really moved")
ok(release(sx + 72, sy - 32) is True and nv.layer.actor is None, "letting go takes the drawing away")
reset_cam()

# an edge: the circle
rim_px = scr(np.array([40.0, -5.0, 5.0]))[0] + np.array([0.0, 1.5])
press(*rim_px)
ok(nv.hook.pivot is not None and nv.hook.pivot.kind == "edge", "on a rim the view turns about that edge")
S0 = scr(np.array([40.0, 0.0, 5.0]))[0]
for i in range(6):
    move(rim_px[0] + 7 * (i + 1), rim_px[1] + 3 * (i + 1))
S1 = scr(np.array([40.0, 0.0, 5.0]))[0]
ok(float(np.abs(S1 - S0).max()) < 1e-6, f"about the centre of the circle: it stays put ({float(np.abs(S1 - S0).max()):.1e} px)")
release(*rim_px)
reset_cam()

# Ctrl pans and Shift zooms (middle button)
p0 = np.array(pl.camera.GetFocalPoint())
press(450, 350, Qt.KeyboardModifier.ControlModifier)
ok(nv.hook.mode == "pan" and nv.hook.pivot is None, "Ctrl + middle: pan, nothing is picked")
move(500, 380)
release(500, 380)
ok(not np.allclose(pl.camera.GetFocalPoint(), p0), "the view moved sideways")
reset_cam()
d0 = pl.camera.GetDistance()
press(450, 350, Qt.KeyboardModifier.ShiftModifier)
ok(nv.hook.mode == "zoom", "Shift + middle: zoom")
move(450, 300)
release(450, 300)
ok(abs(pl.camera.GetDistance() - d0) > 1e-3, "the view zoomed")
reset_cam()

# nothing in view: the old turn about the centre
pl.camera_position = [(60, -90, 50), (10, -10, 0), (0, 0, 1)]
pl.camera.SetFocalPoint(2000, 2000, 2000)
pl.camera.SetPosition(2000 + 60, 2000 - 90, 2000 + 50)
pl.renderer.ResetCameraClippingRange()
pl.render()
ok(nv.nav_feature(450, 350) is None, "the model out of view: no feature")
st0 = (np.array(pl.camera.GetPosition()), np.array(pl.camera.GetFocalPoint()), np.array(pl.camera.GetViewUp()))
press(450, 350)
ok(nv.hook.pivot is None, "pressing there gives no pivot")
move(480, 335)
release(480, 335)
from vtkmodules.vtkRenderingCore import vtkCamera
cc = vtkCamera()
cc.SetPosition(*st0[0]); cc.SetFocalPoint(*st0[1]); cc.SetViewUp(*st0[2])
cc.Azimuth(-30 * 0.35); cc.Elevation(15 * 0.35); cc.OrthogonalizeViewUp()
ok(np.allclose(pl.camera.GetPosition(), cc.GetPosition(), atol=1e-6) and np.allclose(pl.camera.GetViewUp(), cc.GetViewUp(), atol=1e-6), "the view turned about its centre exactly as before")
reset_cam()

# ------------------------------------------------------------------------------------------------------------ 4. zoom
tp = np.array([5.0, 3.0, 10.0])
sx, sy = scr(tp)[0]
d_first = None
for i in range(100):
    wheel(-120, sx, sy)
    if i == 0:
        d_first = np.linalg.norm(np.array(pl.camera.GetPosition()) - tp)
drift = float(np.abs(scr(tp)[0] - np.array([sx, sy])).max())
dist = float(np.linalg.norm(np.array(pl.camera.GetPosition()) - tp))
size = nv.hook.model_size()
ok(drift < 1e-3, f"100 notches in: the spot stays under the cursor (drift {drift:.1e} px)")
ok(abs(dist - NP.NEAR_STOP * size) < 0.05 * NP.NEAR_STOP * size + 1e-6, f"the camera stops {dist:.3f} from the surface ({NP.NEAR_STOP * size:.3f} asked)")
ok(pl.camera.GetClippingRange()[0] < dist, "the near clipping plane is in front of that surface")
reset_cam()

# ------------------------------------------------------------------------------------------------------------ 5. other kinds of data
ug = pv.ImageData(dimensions=(5, 5, 5), spacing=(1, 1, 1), origin=(70, 0, 0)).cast_to_unstructured_grid()
a_ug = pl.add_mesh(ug, color="#99aacc", show_edges=False)
m_ug = nv.model(a_ug)
ok(m_ug is not None and len(m_ug.tris) > 0 and int(m_ug.patch.max()) + 1 == 6 and len(m_ug.corners) == 8, "a grid of cells is read through its surface: six patches, eight corners")
ok(np.allclose(sorted(map(tuple, np.round(m_ug.centre, 6))), sorted([(70, 2, 2), (74, 2, 2), (72, 0, 2), (72, 4, 2), (72, 2, 0), (72, 2, 4)])), "with the right face centres")
pl.remove_actor(a_ug)

# loose triangles (every triangle has its own three points): still a cube
loose = pv.PolyData(np.vstack([cube.points[t] for t in T]), np.hstack([np.full((len(T), 1), 3), np.arange(len(T) * 3).reshape(-1, 3)]).ravel())
a_lo = pl.add_mesh(loose, color="#aaaaaa")
a_lo.SetPosition(0, 90, 0)
m_lo = nv.model(a_lo)
ok(m_lo is not None and int(m_lo.patch.max()) + 1 == 6 and len(m_lo.chains) == 12, "a mesh of loose triangles is joined first: six faces, twelve edges")
cs = sorted(map(tuple, np.round(m_lo.centre, 6)))
ok(np.allclose(cs, sorted([(-10, 90, 0), (10, 90, 0), (0, 80, 0), (0, 100, 0), (0, 90, -10), (0, 90, 10)])), "and the actor's own placement (a matrix) is applied")
pl.remove_actor(a_lo)

# a big mesh is read once, then asked quickly
big = pv.Sphere(radius=30, theta_resolution=300, phi_resolution=300).triangulate()
a_big = pl.add_mesh(big, color="#bbbbbb")
t0 = time.monotonic()
mb = nv.model(a_big)
t_read = time.monotonic() - t0
t0 = time.monotonic()
mb2 = nv.model(a_big)
ok(mb is mb2 and time.monotonic() - t0 < 0.01, f"a {len(mb.tris):,}-triangle mesh is read once ({t_read:.2f} s) and kept")
pl.camera_position = [(0, -120, 40), (0, 0, 0), (0, 0, 1)]
pl.renderer.ResetCameraClippingRange()
pl.render()
t0 = time.monotonic()
f = nv.nav_feature(450, 350)
t_feat = time.monotonic() - t0
ok(f is not None and f.kind == "face" and time.monotonic() - t0 < 2.0, f"the feature under the cursor on it takes {t_feat * 1000:.0f} ms ({f})")
t0 = time.monotonic()
f = nv.nav_feature(30, 30)
ok(f is not None and time.monotonic() - t0 < 2.0, f"and from a corner of the empty view {1000 * (time.monotonic() - t0):.0f} ms ({f})")
pl.remove_actor(a_big)
nv.models()

# a viewer that wants its own mouse style keeps it
win2 = QMainWindow()
pl2 = QtInteractor(win2)
win2.setCentralWidget(pl2)
win2.resize(300, 300)
win2.show()
st = type(pl2.iren.interactor.GetInteractorStyle()).__name__
nv2 = NV.attach(pl2, user_style=False)
ok(type(pl2.iren.interactor.GetInteractorStyle()).__name__ == st, f"user_style=False leaves the viewer's own style alone ({st})")


# ------------------------------------------------------------------------------------------------------------ 6. left clicks through real Qt events
def qsend(t, x, y, btn, btns, mods=NOMOD):
    tgt = pl.interactor
    ev = QMouseEvent(t, QPointF(x, y), QPointF(tgt.mapToGlobal(QPoint(int(x), int(y)))), btn, btns, mods)
    QApplication.sendEvent(tgt, ev)


reset_cam()
got = []
nv.pick_click(got.append)
sx, sy = scr(np.array([3.0, 2.0, 10.0]))[0]
qx, qy = sx, pl.height() - 1 - sy                                   # Qt's y runs down
cam_before = np.array(pl.camera.GetPosition())
qsend(QEvent.Type.MouseButtonPress, qx, qy, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
qsend(QEvent.Type.MouseButtonRelease, qx, qy, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
ok(len(got) == 1 and np.allclose(got[0], [3, 2, 10], atol=0.05), f"a left click on the cube calls back with the point on it ({got})")
qsend(QEvent.Type.MouseButtonPress, qx, qy, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
for i in range(6):
    qsend(QEvent.Type.MouseMove, qx + 9 * (i + 1), qy + 4 * (i + 1), Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
qsend(QEvent.Type.MouseButtonRelease, qx + 54, qy + 24, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
ok(len(got) == 1, "a left drag is not a click")
ok(np.allclose(pl.camera.GetPosition(), cam_before), "and a left drag does not move the view")
qsend(QEvent.Type.MouseButtonPress, 3, 3, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
qsend(QEvent.Type.MouseButtonRelease, 3, 3, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
ok(len(got) == 1, "a click on nothing calls nothing")
nv.stop_click()
qsend(QEvent.Type.MouseButtonPress, qx, qy, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
qsend(QEvent.Type.MouseButtonRelease, qx, qy, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
ok(len(got) == 1, "after stop_click a click calls nothing")

print()
print("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")
sys.exit(1 if FAILS else 0)
