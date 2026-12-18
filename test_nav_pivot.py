"""Turning and zooming the 3D views about what is under the cursor (navpivot.py, nav.py, the part window and the assembly).   python test_nav_pivot.py

  - the maths: rotate_about is the old Azimuth / Elevation when the pivot is the focal point, keeps the pivot where it is on the screen otherwise;
    zoom_plan keeps the point under the cursor, never shrinks to a crawl, stops before the surface
  - the part window: which feature the view turns about (under the cursor, else the nearest one on the screen with hidden ones left out; every selector),
    nothing in view / a sketch open -> the old centre; drawn green while the middle button is down; the General outline can be switched off
  - the assembly: the same, with components; General outlines the corner / edge / face under the cursor
Pixels are checked against a separate calculation (boxes, rays) so the test does not use what it tests."""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import math
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QMouseEvent, QWheelEvent
from PyQt6.QtWidgets import QApplication
app = QApplication([])
from vtkmodules.vtkRenderingCore import vtkCamera

import gpd_app
import nav
import navpivot as NP
import pm_app
import pm_model as pm
import settings
import sk_tools as sk
import suggest
import view3d
import viewpick
suggest.attach = lambda *a, **k: None

FAILS = []


def ok(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


def stops_at(dist, size):
    """The camera stopped where the zoom stops: NEAR_STOP of the model size from the surface, within 0.01 % of it.  The size is read from what is drawn, and the outlines are
    pulled towards the viewer by an amount that follows the camera distance, so the size (and the stop with it) moves by a few thousandths of a mm while zooming in (AUD scene)."""
    stop = NP.NEAR_STOP * size
    return abs(dist - stop) <= 1e-4 * stop + 1e-9


M_ = Qt.MouseButton.MiddleButton
NOMOD = Qt.KeyboardModifier.NoModifier
rng = np.random.default_rng(7)


def project(plotter, pts):
    return viewpick.project_display(plotter, pts)


def refit(win):
    """Fit the view and settle the camera's clipping range (what the mouse code does after every move; the test moves the camera by hand)."""
    win.update_all(fit=True)
    win.plotter.renderer.ResetCameraClippingRange()
    win.plotter.render()


# ------------------------------------------------------------------------------------------------------------ 1. the maths
def make_cam(pos, fp, up=(0, 0, 1)):
    c = vtkCamera()
    c.SetPosition(*pos)
    c.SetFocalPoint(*fp)
    c.SetViewUp(*up)
    c.OrthogonalizeViewUp()
    return c


def cam_state(c):
    return np.array(c.GetPosition()), np.array(c.GetFocalPoint()), np.array(c.GetViewUp())


worst = 0.0
for k in range(25):
    pos = rng.uniform(-50, 50, 3)
    fp = rng.uniform(-10, 10, 3)
    dx, dy = rng.uniform(-80, 80, 2)
    a, b = make_cam(pos, fp), make_cam(pos, fp)
    a.Azimuth(-dx * 0.35)
    a.Elevation(-dy * 0.35)
    a.OrthogonalizeViewUp()
    NP.rotate_about(b, fp, dx, dy)
    for u, v in zip(cam_state(a), cam_state(b)):
        worst = max(worst, float(np.abs(u - v).max()))
ok(worst < 1e-9, f"turning about the focal point is the old Azimuth / Elevation exactly (worst difference {worst:.1e})")


def screen_of(cam, P, size=(800.0, 600.0)):
    mat = cam.GetCompositeProjectionTransformMatrix(size[0] / size[1], -1, 1)
    M = np.array([[mat.GetElement(i, j) for j in range(4)] for i in range(4)])
    h = M @ np.array([*P, 1.0])
    return np.array([(h[0] / h[3] + 1) * 0.5 * size[0], (h[1] / h[3] + 1) * 0.5 * size[1]])


worst = 0.0
for k in range(25):
    pos = rng.uniform(-50, 50, 3)
    fp = rng.uniform(-10, 10, 3)
    P = fp + rng.uniform(-8, 8, 3)                       # a pivot that is not the focal point
    cam = make_cam(pos, fp)
    s0 = screen_of(cam, P)
    for i in range(12):
        NP.rotate_about(cam, P, rng.uniform(-30, 30), rng.uniform(-20, 20))
    worst = max(worst, float(np.abs(screen_of(cam, P) - s0).max()))
ok(worst < 1e-6, f"turning about another point keeps that point where it is on the screen (worst move {worst:.1e} px)")
cam = make_cam((100, 0, 0), (0, 0, 0))
NP.rotate_about(cam, (10, 0, 0), 90.0 / 0.35, 0)
p, f, u = cam_state(cam)
ok(np.allclose(np.linalg.norm(p - np.array([10, 0, 0])), 90.0) and abs(np.linalg.norm(f - p) - 100.0) < 1e-9, "a turn keeps the camera's distance to the pivot and its own focal distance")

# zoom_plan
size = 1000.0
pos, fp = np.array([0.0, -2000.0, 0.0]), np.array([0.0, 0.0, 0.0])
ray = np.array([0.1, 1.0, 0.05])
ray /= np.linalg.norm(ray)
hit = pos + ray * 1500.0
p2, f2 = NP.zoom_plan(pos, fp, 1.08, ray, hit, size)
ok(np.allclose(np.cross(unit := (hit - p2) / np.linalg.norm(hit - p2), ray), 0, atol=1e-12), "the camera moves along the ray through the cursor (the point under the cursor stays under it)")
ok(np.linalg.norm(hit - p2) < 1500.0 and abs((hit - p2) @ ray - np.linalg.norm(hit - p2)) < 1e-9, "a zoom in comes closer to the surface")
ok(abs(((hit - p2) @ ((f2 - p2) / np.linalg.norm(f2 - p2))) - np.linalg.norm(f2 - p2)) < 1e-6, "and the focal plane goes through the surface point")
# 200 notches in at a surface: the step does not shrink to nothing, and the camera stops in front of it
steps, p_, f_ = [], pos.copy(), fp.copy()
for i in range(200):
    q, g = NP.zoom_plan(p_, f_, 1.08, ray, hit, size)
    steps.append(float(np.linalg.norm(q - p_)))
    p_, f_ = q, g
d_end = float(np.linalg.norm(hit - p_))
floor_step = (1 - 1 / 1.08) * NP.ZOOM_FLOOR * size
ok(abs(d_end - NP.NEAR_STOP * size) < 1e-6, f"the camera ends {NP.NEAR_STOP:.3f} of the model's size from the surface ({d_end:.3f} for a model of {size:.0f})")
moving = [s for s in steps if s > 1e-9]
ok(min(moving[:-1]) >= floor_step - 1e-9, f"no notch before the stop is smaller than the floor ({min(moving[:-1]):.3f} >= {floor_step:.3f}); the old zoom's step fell to {2000 * 0.08 / 1.08 ** 200:.1e}")
ok(steps[-1] < 1e-9 or steps[-1] <= floor_step * 1.001, "then it stops (nothing flies through the surface)")
# zoom out from the stop: it gets away again and is not stuck
for i in range(60):
    p_, f_ = NP.zoom_plan(p_, f_, 1 / 1.08, ray, hit, size)
ok(np.linalg.norm(hit - p_) > 10 * NP.NEAR_STOP * size, "zooming out from the stop gets away from the surface")
# empty space: no surface, the camera travels forward and is never blocked
p_, f_ = pos.copy(), fp.copy()
for i in range(400):
    p_, f_ = NP.zoom_plan(p_, f_, 1.08, ray, None, size)
ok(np.linalg.norm(p_ - pos) > 400 * floor_step * 0.99 and np.isfinite(p_).all() and abs(np.linalg.norm(f_ - p_) - 2000.0) < 1e-6,
   "in empty space 400 notches travel on, steadily (the focal distance is kept)")

# choose
A, B, C = (10.0, "edge", "e"), (11.5, "point", "p"), (30.0, "face", "f")
ok(NP.choose([A, B, C])[2] == "p", "within 2 pixels of each other a corner beats an edge")
ok(NP.choose([(10.0, "edge", "e"), (14.0, "point", "p")])[2] == "e", "further apart the nearer one wins")
ok(NP.choose([(9.0, "face", "f"), (10.5, "edge", "e")])[2] == "e", "an edge beats a face when they are about as near")
ok(NP.choose([]) is None and NP.choose([None]) is None, "nothing to choose from is None")
# ring_probe
disk = lambda x, y: "hit" if math.hypot(x - 300, y - 200) <= 30 else None
r = NP.ring_probe(100, 200, 600, disk, size=(800, 600))
ok(r is not None and 150 <= r[0] <= 215, f"ring_probe finds a disc 170 px away at about that distance ({None if r is None else round(r[0])})")
ok(NP.ring_probe(100, 200, 600, lambda x, y: None, size=(800, 600)) is None, "ring_probe gives up on an empty view")
ok(NP.ring_probe(300, 200, 600, disk, size=(800, 600))[0] == 0.0, "the cursor on it is distance 0")
# centres
sq = np.array([[0, 0, 0], [4, 0, 0], [0, 4, 0], [4, 4, 0.0]])
ok(np.allclose(NP.area_centroid(sq, [[0, 1, 2], [1, 3, 2]]), [2, 2, 0]), "area centroid of a square")
L = np.array([[0, 0, 0], [2, 0, 0], [2, 1, 0], [0, 1, 0], [1, 2, 0.0], [0, 2, 0], [1, 1, 0]])
c = NP.area_centroid(L, [[0, 1, 2], [0, 2, 3], [3, 2, 6], [3, 6, 4], [3, 4, 5]])
ok(c[0] < 1.0 and c[1] < 1.0, f"an L-shaped face's centroid leans to its heavy side ({np.round(c, 3).tolist()})")
ok(np.allclose(NP.bbox_centre([[0, 0, 0], [10, 0, 0]]), [5, 0, 0]) and np.allclose(NP.bbox_centre([[1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0]]), 0), "an edge's centre: the middle of a line, the middle of a circle")


# ------------------------------------------------------------------------------------------------------------ the windows
def press(win, x, y, mods=NOMOD):
    pl = win.plotter
    ev = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(x, pl.height() - 1 - y), QPointF(pl.mapToGlobal(QPoint(int(x), int(pl.height() - 1 - y)))), M_, M_, mods)
    return win.nav.eventFilter(pl, ev)


def move(win, x, y):
    pl = win.plotter
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(x, pl.height() - 1 - y), QPointF(pl.mapToGlobal(QPoint(int(x), int(pl.height() - 1 - y)))), Qt.MouseButton.NoButton, M_, NOMOD)
    return win.nav.eventFilter(pl, ev)


def release(win, x, y):
    pl = win.plotter
    ev = QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(x, pl.height() - 1 - y), QPointF(pl.mapToGlobal(QPoint(int(x), int(pl.height() - 1 - y)))), M_, Qt.MouseButton.NoButton, NOMOD)
    return win.nav.eventFilter(pl, ev)


def wheel(win, delta, x, y):
    pl = win.plotter
    ev = QWheelEvent(QPointF(x, pl.height() - 1 - y), QPointF(x, pl.height() - 1 - y), QPoint(0, 0), QPoint(0, delta), Qt.MouseButton.NoButton, NOMOD,
                     Qt.ScrollPhase.NoScrollPhase, False)
    return win.nav.eventFilter(pl, ev)


class Boxes:
    """The oracle: boxes (local bounds + the matrix that puts them in the world).  Which of their corners / edge points can the camera see?"""

    def __init__(self, items):
        self.items = []
        for M, lo, hi in items:
            self.items.append((np.array(M, float), np.linalg.inv(np.array(M, float)), np.array(lo, float), np.array(hi, float)))

    def blocked(self, C, Q):
        for M, Mi, lo, hi in self.items:
            o = Mi[:3, :3] @ C + Mi[:3, 3]
            d = Mi[:3, :3] @ (Q - C)
            t0, t1 = 0.0, 1.0
            for a in range(3):
                if abs(d[a]) < 1e-12:
                    if o[a] < lo[a] - 1e-9 or o[a] > hi[a] + 1e-9:
                        t0, t1 = 1.0, 0.0
                        break
                else:
                    ta, tb = (lo[a] - o[a]) / d[a], (hi[a] - o[a]) / d[a]
                    t0, t1 = max(t0, min(ta, tb)), min(t1, max(ta, tb))
            if t0 <= t1 and t0 < 1.0 - 1e-4:
                return True
        return False

    def corners(self):
        out = []
        for bi, (M, Mi, lo, hi) in enumerate(self.items):
            for sx in (lo[0], hi[0]):
                for sy in (lo[1], hi[1]):
                    for sz in (lo[2], hi[2]):
                        out.append((bi, M[:3, :3] @ np.array([sx, sy, sz]) + M[:3, 3]))
        return out

    def edge_samples(self, n=160):
        out = []
        for bi, (M, Mi, lo, hi) in enumerate(self.items):
            cs = [(np.array([sx, sy, sz]), (sx, sy, sz)) for sx in (lo[0], hi[0]) for sy in (lo[1], hi[1]) for sz in (lo[2], hi[2])]
            for i, (a, ia) in enumerate(cs):
                for j, (b, ib) in enumerate(cs):
                    if i < j and sum(x != y for x, y in zip(ia, ib)) == 1:
                        for t in np.linspace(0, 1, n):
                            out.append((bi, M[:3, :3] @ (a + (b - a) * t) + M[:3, 3]))
        return out

    def visible(self, C, pts):
        return [(bi, q) for bi, q in pts if not self.blocked(C, q)]


def oracle_nearest(plotter, boxes, cur, kinds=("point", "edge")):
    """Smallest screen distance (pixels) from the cursor to a corner / an edge the camera can see (sampled for edges), per kind."""
    C = np.array(plotter.camera.GetPosition())
    res = {}
    if "point" in kinds:
        v = boxes.visible(C, boxes.corners())
        S = project(plotter, np.array([q for _, q in v]))
        res["point"] = float(np.nanmin(np.linalg.norm(S - cur, axis=1)))
    if "edge" in kinds:
        v = boxes.visible(C, boxes.edge_samples())
        S = project(plotter, np.array([q for _, q in v]))
        res["edge"] = float(np.nanmin(np.linalg.norm(S - cur, axis=1)))
    return res


def feature_distance(win_plotter, feat_tag, cur, getter):
    return getter(feat_tag, cur)


# ------------------------------------------------------------------------------------------------------------ 2. the part window
w = pm_app.MainWindow()
w.resize(1100, 800)
w.show()
app.processEvents()
w.plotter.render_window.SetSize(w.plotter.width(), w.plotter.height())
w.ed.size_fn = lambda: (float(w.plotter.width()), float(w.plotter.height()))
w.update_all(fit=True)
w.plotter.render()
app.processEvents()
W_, H_ = w.ed.size_fn()
nv = w.nav
ok(abs(w.plotter.renderer.GetNearClippingPlaneTolerance() - NP.NEAR_TOL) < 1e-12, "the renderer's near clipping tolerance is lowered, so close geometry is not cut off")
b = w.view_cells.bounds
box = Boxes([(np.eye(4), [b[0], b[2], b[4]], [b[1], b[3], b[5]])])
solid = w.shown_solid()
ok(solid is not None and len(solid.vertices()) == 8, f"a box is in the part window ({b[1] - b[0]:.0f} x {b[3] - b[2]:.0f} x {b[5] - b[4]:.0f})")
verts = np.array([tuple(v.center()) for v in solid.vertices()])
Sv = project(w.plotter, verts)
ctr = np.array([(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2])

# --- on the part: the feature under the cursor
top_c = np.array([ctr[0], ctr[1], b[5]])
top_pt = np.array([ctr[0] + 20.0, ctr[1] + 10.0, b[5]])      # a spot on the top face away from the reference planes through the middle (they can be picked too)
sx, sy = project(w.plotter, top_c)[0]
f = w.nav_feature(sx, sy)
ok(f is not None and f.kind == "face" and np.allclose(f.centre, top_c, atol=1e-6), f"General, the cursor on the top face: the face, turning about its centroid {np.round(f.centre, 3).tolist() if f else None}")
vis_v = [i for i in range(8) if not box.blocked(np.array(w.plotter.camera.GetPosition()), verts[i])]
i0 = vis_v[0]
f = w.nav_feature(Sv[i0][0] + 1.0, Sv[i0][1] + 1.0)
ok(f is not None and f.kind == "point" and np.allclose(f.centre, verts[i0], atol=1e-6), "General, the cursor at a visible corner: that corner is the point")
# a visible edge: midpoint of a straight edge, away from its ends
found = None
for e_i, e in enumerate(solid.edges()):
    pa, pb = np.array(tuple(e.position_at(0.0))), np.array(tuple(e.position_at(1.0)))
    mid = (pa + pb) / 2
    if not box.blocked(np.array(w.plotter.camera.GetPosition()), mid):
        found = (e_i, pa, pb, mid)
        break
sm = project(w.plotter, found[3])[0]
f = w.nav_feature(sm[0], sm[1] + 1.0)
ok(f is not None and f.kind == "edge" and np.allclose(f.centre, found[3], atol=1e-6), f"General, the cursor on an edge: the edge, turning about its middle")

# --- off the part: the nearest corner or edge on the screen, hidden ones left out
bad = 0
worst_gap = 0.0
n_off = 0
for k in range(40):
    cur = np.array([rng.uniform(5, W_ - 5), rng.uniform(5, H_ - 5)])
    if w.what_is_under(cur[0], cur[1], "general") is not None or viewpick.pick_surface(w.plotter, cur[0], cur[1]) is not None:
        continue
    n_off += 1
    f = w.nav_feature(cur[0], cur[1])
    if f is None or f.kind not in ("point", "edge"):
        bad += 1
        continue
    d_or = oracle_nearest(w.plotter, box, cur)
    best = min(d_or.values())
    d_c = float(np.linalg.norm(project(w.plotter, f.tag["pt"] if f.kind == "point" else f.centre)[0] - cur)) if f.kind == "point" else None
    if f.kind == "point":
        gap = d_c - best
    else:                                                            # an edge: distance from the cursor to that edge's sampled line
        e_i = f.tag["idx"]
        pts = np.array(w.edge_polys[e_i])
        Sp = project(w.plotter, pts)
        gap = float(viewpick.seg_distance_px(cur, Sp[:-1], Sp[1:]).min()) - best
    worst_gap = max(worst_gap, gap)
    if gap > NP.TIE_PX + 1.5 or gap < -1.5:
        bad += 1
ok(n_off >= 10 and bad == 0, f"{n_off} cursors off the part: the nearest visible corner or edge every time (worst gap to the separate calculation {worst_gap:.2f} px)")

# hidden: the corner at the back is never picked while others can be seen
hidden = [i for i in range(8) if box.blocked(np.array(w.plotter.camera.GetPosition()), verts[i])]
ok(len(hidden) >= 1, "(the iso view hides at least one corner)")
hv = w.nav_vertex(Sv[hidden[0]][0], Sv[hidden[0]][1])
ok(hv is not None and hv[1] != hidden[0] and hv[1] in vis_v, "the nearest corner never is one hidden behind the part")

# --- the selectors
kinds_seen = {}
for kind in ("point", "edge", "face", "body"):
    w.selector.set_kind(kind, quiet=True)
    f = w.nav_feature(sx, sy)                                        # the cursor in the middle of the top face
    kinds_seen[kind] = None if f is None else f.kind
ok(kinds_seen == {"point": "point", "edge": "edge", "face": "face", "body": "body"}, f"each selector turns about its own kind of feature even in the middle of a face {kinds_seen}")
w.selector.set_kind("body", quiet=True)
fb = w.nav_feature(sx, sy)
ok(fb is not None and np.allclose(fb.centre, ctr, atol=1e-6), "Body: the middle of the whole body")
w.selector.set_kind("face", quiet=True)
off = np.array([40.0, 40.0])
ok(w.what_is_under(off[0], off[1], "face") is None, "(a pixel off the part)")
f = w.nav_feature(off[0], off[1])
ok(f is not None and f.kind == "face", "Face: off the part the nearest face is chosen")
w.selector.set_kind("point", quiet=True)
f = w.nav_feature(off[0], off[1])
ok(f is not None and f.kind == "point", "Point: off the part the nearest corner")
w.selector.set_kind("edge", quiet=True)
f = w.nav_feature(off[0], off[1])
ok(f is not None and f.kind == "edge", "Edge: off the part the nearest edge")
w.selector.set_kind("general", quiet=True)

# --- turning: drawn in the pivot colour while the middle button is down, the pivot stays put
settings.set_many({"pivot_color": "#112233"})
cam = w.plotter.camera
f0 = w.nav_feature(sx, sy)
s_before = project(w.plotter, f0.centre)[0]
ok(press(w, sx, sy) is True and nv.mode == "rotate" and nv.pivot is not None and nv.pivot.kind == "face", "the middle button down starts a turn about the face under the cursor")
ok(w.pivot_layer.actor is not None, "the face is outlined while the button is down")
try:
    col = tuple(w.pivot_layer.actor.GetProperty().GetColor())
except Exception:
    col = None
ok(col is not None and np.allclose(col, settings.rgb("pivot_color"), atol=1e-3), f"in the pivot colour (not the hover orange) {None if col is None else tuple(round(c, 2) for c in col)}")
ok(w.hover_layer.actor is None, "and the hover outline gives way to it")
pos0 = np.array(cam.GetPosition())
for i in range(1, 13):
    move(w, sx + 6 * i, sy + 2 * i)
s_after = project(w.plotter, nv.pivot.centre)[0]
ok(np.linalg.norm(np.array(cam.GetPosition()) - pos0) > 1.0, "dragging turned the view")
ok(np.linalg.norm(s_after - s_before) < 1e-5, f"the face's centre stayed where it was on the screen ({np.linalg.norm(s_after - s_before):.1e} px)")
ok(w.pivot_layer.actor is not None, "the outline stays while turning")
release(w, sx + 72, sy + 24)
ok(nv.pivot is None and nv.mode is None and w.pivot_layer.actor is None, "letting go takes the green outline away")
w.hover_layer.key = None
w.on_hover(sx, sy - 40)                                              # a little above the middle of the face: the reference plane through the middle of the part ties with the face on the pixel row at the middle, and which wins depends on the view's width in pixels
ok(w.hover_layer.actor is not None, "and the normal hover comes back")
w.hover_layer.clear()

# --- the cursor far from the part, in General: a turn about the nearest corner or edge
refit(w)
f = w.nav_feature(off[0], off[1])
press(w, off[0], off[1])
ok(nv.pivot is not None and nv.pivot.kind in ("point", "edge") and w.pivot_layer.actor is not None, "off the part the nearest corner / edge is drawn green and turned about")
release(w, off[0], off[1])

# --- nothing in view, or a sketch open: the view turns about its own centre, as before
w.update_all(fit=True)
cam = w.plotter.camera
keep = (np.array(cam.GetPosition()), np.array(cam.GetFocalPoint()), np.array(cam.GetViewUp()))
shift = np.array(cam.GetFocalPoint()) - np.array(cam.GetPosition())
cam.SetPosition(*(np.array(cam.GetPosition()) + shift * 0 + np.array([1e5, 0, 0])))
cam.SetFocalPoint(*(np.array(cam.GetFocalPoint()) + np.array([1e5, 0, 0])))
w.plotter.renderer.ResetCameraClippingRange()
w.plotter.render()
ok(not NP.screen_box_overlaps(w.ed.to_screen(NP.box_corners(w.view_cells.bounds)), (W_, H_)), "(the part is far out of view)")
ok(w.nav_feature(W_ / 2, H_ / 2) is None, "nothing in view: no feature")
pos_a, fp_a = np.array(cam.GetPosition()), np.array(cam.GetFocalPoint())
c2 = vtkCamera()
c2.DeepCopy(cam)
c2.Azimuth(-30 * 0.35)
c2.Elevation(-10 * 0.35)
c2.OrthogonalizeViewUp()
press(w, W_ / 2, H_ / 2)
move(w, W_ / 2 + 30, H_ / 2 + 10)
release(w, W_ / 2 + 30, H_ / 2 + 10)
ok(nv.pivot is None and np.allclose(cam.GetPosition(), c2.GetPosition(), atol=1e-6) and np.allclose(cam.GetFocalPoint(), fp_a), "so the view turns about the point it is centred on, exactly as before")
cam.SetPosition(*keep[0]); cam.SetFocalPoint(*keep[1]); cam.SetViewUp(*keep[2])
w.plotter.renderer.ResetCameraClippingRange()
w.plotter.render()
sx, sy = project(w.plotter, top_c)[0]
_cls = type(w.ed)
_active = _cls.active
_cls.active = property(lambda self: True)                       # (a sketch is open, without drawing one)
try:
    ok(w.nav_feature(sx, sy) is None, "inside a sketch the view turns about its own centre")
finally:
    _cls.active = _active

# --- the General outline can be switched off; turning does not care
w.hover_layer.clear()
settings.set_many({"hover_general": False})
w.hover_layer.key = None
w.on_hover(sx, sy)
ok(w.hover_layer.actor is None and w.general_hover_off(), "Settings: General outline off, nothing is outlined")
ok(w.nav_feature(sx, sy) is not None, "...but the view still turns about the feature")
w.selector.set_kind("face", quiet=True)
ok(not w.general_hover_off(), "the other selectors still outline")
w.selector.set_kind("general", quiet=True)
settings.set_many({"hover_general": True})
px_, py_ = project(w.plotter, top_pt)[0]
w.on_hover(px_, py_)
ok(w.hover_layer.actor is not None, "and on again")
w.hover_layer.clear()

# --- zoom with the wheel at a spot on the top face: steady steps, the spot stays under the cursor, the camera stops before the face
refit(w)
cam = w.plotter.camera
sx, sy = project(w.plotter, top_pt)[0]
hit0 = np.array(w.nav_surface(sx, sy))
ok(np.allclose(hit0, top_pt, atol=1e-6), "the zoom's target is the surface point under the cursor")
size_ = nv.model_size()
sp0 = project(w.plotter, hit0)[0]
dists, drift = [], 0.0
for i in range(150):
    nv._hit = None
    wheel(w, -120, sx, sy)
    dists.append(float(np.linalg.norm(np.array(cam.GetPosition()) - hit0)))
    drift = max(drift, float(np.linalg.norm(project(w.plotter, hit0)[0] - sp0)))
steps = -np.diff(dists)
ok(drift < 1e-4, f"150 notches in: the spot stays under the cursor (drift {drift:.1e} px)")
ok(stops_at(dists[-1], size_), f"the camera stops {dists[-1]:.3f} mm from the face (model size {size_:.0f})")
mv = steps[steps > 1e-9]
ok(len(mv) > 20 and mv[:-1].min() >= (1 - 1 / settings.zoom_factor()) * NP.ZOOM_FLOOR * size_ - 1e-9, f"no notch is smaller than the floor on the way in (smallest {mv[:-1].min():.3f} mm, the first {mv[0]:.1f} mm)")
old = size_ * 0.6 * (1 / settings.zoom_factor()) ** 150
ok(np.isfinite(dists).all() and old < dists[-1], f"(the old zoom would have been {old:.1e} mm from its centre by then)")
for i in range(150):
    nv._hit = None
    wheel(w, 120, sx, sy)
ok(np.linalg.norm(np.array(cam.GetPosition()) - hit0) > 0.5 * dists[0], "and the wheel back gets away again")
refit(w)

# ------------------------------------------------------------------------------------------------------------ 3. the assembly
tmp = tempfile.mkdtemp()
paths = []
for nm, size in (("a", 40), ("b", 25), ("c", 30)):
    dd = pm.Document()
    s = dd.add(pm.new_feature("sketch", plane={"base": "Top"}))
    dd.rebuild()
    mm = dd.models[s["id"]]
    sk.add_rect_corner(mm, (0, 0), (size, size))
    sk.solve_model(mm)
    dd.store_sketch(s["id"])
    dd.add(pm.new_feature("extrude", sketch=s["id"], depth="20"))
    dd.rebuild()
    p = os.path.join(tmp, nm + ".gpd")
    open(p, "w").write(dd.to_json())
    paths.append(p)
sh = gpd_app.AppShell()
sh.resize(1300, 900)
sh.show()
sh.new_assembly()
app.processEvents()
aw = sh.tabs.currentWidget()
aw.resize(1100, 800)
app.processEvents()
aw.insert_files(paths)
aw.update_all(fit=True)
app.processEvents()
aw.plotter.render_window.SetSize(aw.plotter.width(), aw.plotter.height())
aw.ed.size_fn = lambda: (float(aw.plotter.width()), float(aw.plotter.height()))
refit(aw)
app.processEvents()
WA, HA = aw.ed.size_fn()
anv = aw.nav
ok(len(aw.entries) == 3 and anv is not None, "three components are in the assembly")
items = []
for cid, e in aw.entries.items():
    bb = e["mesh"].bounds
    items.append((aw.asm.T4(aw.asm.comp(cid)), [bb[0], bb[2], bb[4]], [bb[1], bb[3], bb[5]]))
abox = Boxes(items)

# General outlines the corner / edge / face under the cursor now
c0 = aw.asm.components[0]
e0 = aw.entries[c0["id"]]
cc = aw.nav_world(c0["id"], np.array(e0["mesh"].center))[0]
cx_, cy_ = project(aw.plotter, cc)[0]
aw.clear_hover()
aw.on_hover(int(cx_), int(cy_))
ok(aw.hover_actor is not None, "assembly, General: the corner, edge or face under the cursor is outlined")
settings.set_many({"hover_general": False})
aw.clear_hover()
aw.on_hover(int(cx_), int(cy_))
ok(aw.hover_actor is None, "Settings: General outline off, nothing is outlined in the assembly")
f = aw.nav_feature(int(cx_), int(cy_))
ok(f is not None, "...but the view still turns about a feature")
settings.set_many({"hover_general": True})
aw.clear_hover()
aw.on_click(int(cx_), int(cy_))
ok(aw.sel_comp is not None and aw.pick_sel == [], "a General click still selects the whole component")

# on a component: what pick_item gives; centres
for kind in ("general", "point", "edge", "face", "body"):
    aw.selector.set_kind(kind, quiet=True)
    f = aw.nav_feature(int(cx_), int(cy_))
    exp = {"general": ("face", "vertex", "edge"), "point": ("vertex",), "edge": ("edge",), "face": ("face",), "body": ("body",)}[kind]
    ok(f is not None and f.kind in exp and np.isfinite(f.centre).all(), f"assembly, {kind}: turns about a {f.kind if f else None}")
aw.selector.set_kind("face", quiet=True)
f = aw.nav_feature(int(cx_), int(cy_))
it = f.tag
Mw = aw.asm.T4(aw.asm.comp(it["cid"]))
mesh = aw.entries[it["cid"]]["mesh"]
cs = np.where(np.array(mesh.cell_data["face"]) == it["idx"])[0]
tri = mesh.extract_cells(cs).extract_surface(algorithm="dataset_surface").triangulate()
fc = NP.area_centroid(np.asarray(tri.points), np.asarray(tri.faces).reshape(-1, 4)[:, 1:])
ok(np.allclose(f.centre, Mw[:3, :3] @ fc + Mw[:3, 3], atol=1e-6), "a face's centre is its area centroid, put where its component is")
aw.selector.set_kind("body", quiet=True)
f = aw.nav_feature(int(cx_), int(cy_))
bb = aw.entries[f.tag["cid"]]["mesh"].bounds
Mb = aw.asm.T4(aw.asm.comp(f.tag["cid"]))
ok(np.allclose(f.centre, Mb[:3, :3] @ np.array([(bb[0] + bb[1]) / 2, (bb[2] + bb[3]) / 2, (bb[4] + bb[5]) / 2]) + Mb[:3, 3], atol=1e-6), "a body's centre is the middle of its box, put where the component is")
aw.selector.set_kind("general", quiet=True)

# off every component: the nearest visible corner / edge
bad, worst_gap, n_off = 0, 0.0, 0
for k in range(40):
    cur = np.array([rng.uniform(5, WA - 5), rng.uniform(5, HA - 5)])
    if aw.surface_hit(cur[0], cur[1]) is not None or aw.pick_item(cur[0], cur[1]) is not None:
        continue
    n_off += 1
    f = aw.nav_feature(cur[0], cur[1])
    if f is None or f.kind not in ("vertex", "edge"):
        bad += 1
        continue
    best = min(oracle_nearest(aw.plotter, abox, cur).values())
    it = f.tag
    d = aw.nav_data(it["cid"])
    if f.kind == "vertex":
        gap = float(np.linalg.norm(project(aw.plotter, aw.nav_world(it["cid"], it["pt"]))[0] - cur)) - best
    else:
        Wp = aw.nav_world(it["cid"], np.asarray(aw.entries[it["cid"]]["polys"][it["idx"]]))
        Sp = project(aw.plotter, Wp)
        gap = float(viewpick.seg_distance_px(cur, Sp[:-1], Sp[1:]).min()) - best
    worst_gap = max(worst_gap, gap)
    if gap > NP.TIE_PX + 3.0 or gap < -3.0:
        bad += 1
ok(n_off >= 8 and bad == 0, f"assembly, {n_off} cursors off every component: the nearest visible corner or edge (worst gap to the separate calculation {worst_gap:.2f} px)")
# a corner hidden behind another component is not taken (look at every corner the oracle says is hidden)
C = np.array(aw.plotter.camera.GetPosition())
hid = [q for bi, q in abox.corners() if abox.blocked(C, q)]
mis = 0
for q in hid[:6]:
    sq_ = project(aw.plotter, q)[0]
    r = aw.nav_vertex(sq_[0], sq_[1])
    if r is not None and np.linalg.norm(aw.nav_world(r[1], aw.nav_data(r[1])["verts"][r[2]])[0] - q) < 1e-6:
        mis += 1
ok(len(hid) >= 1 and mis == 0, f"assembly: none of the {min(len(hid), 6)} hidden corners tried is picked as the nearest")

# the green mark in the assembly, and the pivot stays put
settings.set_many({"pivot_color": "#112233"})
aw.selector.set_kind("general", quiet=True)
refit(aw)
cx_, cy_ = project(aw.plotter, cc)[0]
cam = aw.plotter.camera
f0 = aw.nav_feature(cx_, cy_)
s_before = project(aw.plotter, f0.centre)[0]
press(aw, cx_, cy_)
ok(anv.pivot is not None and aw.pivot_actor is not None, "assembly: the middle button down draws the feature")
col = tuple(aw.pivot_actor.GetProperty().GetColor())
ok(np.allclose(col, settings.rgb("pivot_color"), atol=1e-3), "in the pivot colour")
ok(aw.hover_actor is None, "and the hover outline gives way")
p_ = np.array(cam.GetPosition())
for i in range(1, 11):
    move(aw, cx_ + 7 * i, cy_ - 3 * i)
ok(np.linalg.norm(np.array(cam.GetPosition()) - p_) > 1.0 and np.linalg.norm(project(aw.plotter, anv.pivot.centre)[0] - s_before) < 1e-4, "the view turned and the pivot stayed where it was on the screen")
release(aw, cx_ + 70, cy_ - 30)
ok(anv.pivot is None and aw.pivot_actor is None, "letting go takes it away")
# nothing in view: the old turn
aw.update_all(fit=True)
cam = aw.plotter.camera
cam.SetPosition(*(np.array(cam.GetPosition()) + np.array([1e6, 0, 0])))
cam.SetFocalPoint(*(np.array(cam.GetFocalPoint()) + np.array([1e6, 0, 0])))
aw.plotter.renderer.ResetCameraClippingRange()
aw.plotter.render()
ok(aw.nav_feature(WA / 2, HA / 2) is None, "assembly, nothing in view: no feature, the view turns about its centre")
refit(aw)

# zoom in the assembly
cam = aw.plotter.camera
cx_, cy_ = project(aw.plotter, cc)[0]
hit = np.array(aw.nav_surface(cx_, cy_))
size_ = anv.model_size()
sp0 = project(aw.plotter, hit)[0]
drift, d_last = 0.0, None
for i in range(120):
    anv._hit = None
    wheel(aw, -120, cx_, cy_)
    drift = max(drift, float(np.linalg.norm(project(aw.plotter, hit)[0] - sp0)))
    d_last = float(np.linalg.norm(np.array(cam.GetPosition()) - hit))
ok(drift < 1e-3 and stops_at(d_last, size_), f"assembly: 120 notches in, the spot stays under the cursor (drift {drift:.1e}) and the camera stops {d_last:.2f} from it")

# a quick look: the near clipping plane does not cut the surface we stopped at
aw.plotter.render()
near = aw.plotter.renderer.GetActiveCamera().GetClippingRange()[0]
ok(near < d_last, f"the near clipping plane ({near:.3f}) is in front of the surface the camera stopped at ({d_last:.3f})")

print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS"))
sys.stdout.flush()
os._exit(1 if FAILS else 0)
