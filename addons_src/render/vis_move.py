"""
vis_move.py - moving cameras and lights in the Previs view with the mouse (VIS-5).

  * the maths, without Qt (so it can be tested): the ray through a pixel, how far along an axis or where in a plane the mouse is, the hit test of the move handles
    and of the camera, target and spot light glyphs on the screen, and Grab - one drag of a point (free in the view plane, along X, Y or Z, or in a plane);
  * TopLayer: a second layer of the view the handles are drawn on, so they are never hidden behind the model;
  * MoveHook: the mouse and the keys.  A left drag on a handle moves along that axis (or in that plane, or freely from the centre circle); a left drag on a camera,
    a target or the spot light takes it by the glyph and moves it freely in the view plane.  Hold X, Y or Z while dragging to lock the move to that world axis (it lasts as
    long as the key is held, as in the assembly); Esc puts everything back.  A click on a glyph selects it.  The middle button still turns the view (navview.py).
    The window it works for answers move_active / move_hover / move_begin / move_drag / move_end / move_cancel / move_click.
"""
import math

import numpy as np
from PyQt6.QtCore import QEvent, QObject, Qt
from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper, vtkRenderer

import pyvista as pv

import vis_glyphs as vg

THRESH = 4.0            # pixels the mouse has to move before a press is a drag
GRAB = 10.0             # how near (pixels) a glyph's line or a handle's arrow has to be to be taken


class ViewEd:
    """The 3D view's geometry in device pixels (x to the right, y upwards): a world point on the screen, and the ray through a pixel."""

    def __init__(self, plotter):
        self.pl = plotter

    def size(self):
        r = self.pl.devicePixelRatioF()
        return max(1.0, self.pl.width() * r), max(1.0, self.pl.height() * r)

    def matrix(self):
        W, H = self.size()
        m = self.pl.camera.GetCompositeProjectionTransformMatrix(W / H, -1, 1)
        return np.array([[m.GetElement(i, j) for j in range(4)] for i in range(4)]), W, H

    def to_screen(self, P):
        M, W, H = self.matrix()
        P = np.atleast_2d(np.asarray(P, float))
        h = np.hstack([P, np.ones((len(P), 1))]) @ M.T
        return np.column_stack([(h[:, 0] / h[:, 3] + 1) / 2 * W, (h[:, 1] / h[:, 3] + 1) / 2 * H])

    def ray(self, px, py):
        M, W, H = self.matrix()
        inv = np.linalg.inv(M)
        pts = []
        for z in (-1.0, 1.0):
            v = inv @ np.array([2 * px / W - 1, 2 * py / H - 1, z, 1.0])
            pts.append(v[:3] / v[3])
        return pts[0], pts[1] - pts[0]


# ---------------------------------------------------------------------------------------------------------------- the maths
def along_axis(origin, a, ray_o, ray_d):
    """How far along the line origin + s*a the mouse ray comes closest (a, ray_d unit vectors)."""
    w0 = np.asarray(origin, float) - ray_o
    b, dd, e = float(a @ ray_d), float(a @ w0), float(ray_d @ w0)
    den = 1.0 - b * b
    if den < 1e-6:
        return 0.0
    return (b * e - dd) / den


def on_plane(ray_o, ray_d, p0, n):
    """Where the ray meets the plane through p0 with normal n; None when it runs along it."""
    den = float(ray_d @ n)
    if abs(den) < 1e-9:
        return None
    return ray_o + ray_d * (float((np.asarray(p0, float) - ray_o) @ n) / den)


def seg_dist(p, a, b):
    """Distance from the 2D point p to the segment a-b."""
    p, a, b = np.asarray(p, float), np.asarray(a, float), np.asarray(b, float)
    ab = b - a
    L2 = float(ab @ ab)
    t = 0.0 if L2 < 1e-12 else min(1.0, max(0.0, float((p - a) @ ab) / L2))
    return float(np.linalg.norm(p - (a + ab * t)))


def in_quad(p, q):
    """Is the 2D point p inside the (convex) quadrilateral q?"""
    s = []
    for i in range(4):
        a, b = q[i], q[(i + 1) % 4]
        s.append((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]))
    return all(v >= 0 for v in s) or all(v <= 0 for v in s)


def hit_handles(ed, o, gl, basis, px, py, thr=GRAB - 1.0):
    """The part of the move handles at o (size gl) under pixel (px, py): "free" (the centre circle), 0 / 1 / 2 (an arrow), ("p", i) (a plane square) or None."""
    o = np.asarray(o, float)
    p = np.array([px, py], float)
    c = ed.to_screen(o)[0]
    rr = float(np.linalg.norm(ed.to_screen(o + basis.rt * vg.HANDLE_RING * gl)[0] - c))
    E = np.eye(3)

    def arrow_near(limit):
        best, hit = limit, None
        for i in range(3):
            d = seg_dist(p, ed.to_screen(o + E[i] * vg.HANDLE_ARROW[0] * gl)[0], ed.to_screen(o + E[i] * 1.05 * gl)[0])
            if d < best:
                best, hit = d, i
        return hit

    hit = arrow_near(min(5.0, thr))                          # right on an arrow's line: the arrow
    if hit is not None:
        return hit
    for i in range(3):                                       # inside a plane square (seen at a slant it can lie over the circle: the square wins there)
        j, k = [(1, 2), (2, 0), (0, 1)][i]
        cen = o + (E[j] + E[k]) * vg.HANDLE_PLANE[0] * gl
        h = vg.HANDLE_PLANE[1] * gl / 2
        q = ed.to_screen([cen + (-E[j] - E[k]) * h, cen + (E[j] - E[k]) * h, cen + (E[j] + E[k]) * h, cen + (-E[j] + E[k]) * h])
        if in_quad(p, q):
            return ("p", i)
    if float(np.linalg.norm(p - c)) <= rr + 3.0:             # the circle in the middle
        return "free"
    return arrow_near(thr)                                   # near an arrow: the arrow


def pick_glyph(ed, groups, px, py, thr=GRAB):
    """The key of the glyph nearest to pixel (px, py) and within thr pixels, or None.  groups: [(key, segments, points)]: the glyph's line segments in the model and its round
    parts as (centre, radius in the model, right-hand direction of the view)."""
    p = np.array([px, py], float)
    best, key = thr, None
    for k, segs, pts in groups:
        d = 1e18
        if segs:
            A = ed.to_screen([s[0] for s in segs])
            B = ed.to_screen([s[1] for s in segs])
            d = min(seg_dist(p, a, b) for a, b in zip(A, B))
        for P, r, rt in pts:
            c = ed.to_screen(P)[0]
            rr = float(np.linalg.norm(ed.to_screen(np.asarray(P, float) + rt * r)[0] - c))
            d = min(d, max(0.0, float(np.linalg.norm(p - c)) - rr))
        if d < best:
            best, key = d, k
    return key


class Grab:
    """One drag of a point.  mode: None (free: in the plane across the view through the point), 0 / 1 / 2 (along X, Y or Z) or ("p", i) (in the plane across axis i).
    Changing the mode carries on from where the point is now, so nothing jumps when a key goes down or comes up."""

    def __init__(self, ed, fw, pos, x, y, mode=None):
        self.ed, self.fw = ed, np.asarray(fw, float)
        self.pos = np.array(pos, float)
        self.base, self.mode, self.ref = self.pos.copy(), mode, None
        self.last = (x, y)
        self._aim(x, y)

    def _q(self, x, y):
        ro, rd = self.ed.ray(x, y)
        rd = rd / np.linalg.norm(rd)
        m = self.mode
        if isinstance(m, int):
            return along_axis(self.base, np.eye(3)[m], ro, rd)
        n = self.fw if m is None else np.eye(3)[m[1]]
        return on_plane(ro, rd, self.base, n)

    def _aim(self, x, y):
        self.ref = self._q(x, y)

    def set_mode(self, mode, x=None, y=None):
        if mode == self.mode:
            return
        x, y = (self.last if x is None else (x, y))
        self.base, self.mode = self.pos.copy(), mode
        self._aim(x, y)

    def move(self, x, y):
        """The point's new position for the mouse at (x, y)."""
        self.last = (x, y)
        q = self._q(x, y)
        if q is None or self.ref is None:
            return self.pos
        m = self.mode
        self.pos = self.base + (np.eye(3)[m] * (q - self.ref) if isinstance(m, int) else (q - self.ref))
        return self.pos


# ---------------------------------------------------------------------------------------------------------------- the second layer
class TopLayer:
    """A layer on top of the 3D view with its own depth (so what is drawn in it is never hidden by the model) and the view's camera."""

    def __init__(self, plotter):
        self.pl = plotter
        self.ren = vtkRenderer()
        self.ren.SetLayer(1)
        self.ren.InteractiveOff()
        self.ren.SetActiveCamera(plotter.camera)
        rw = plotter.render_window
        rw.SetNumberOfLayers(max(2, rw.GetNumberOfLayers()))
        rw.AddRenderer(self.ren)
        self.actors = []

    def clear(self):
        for a in self.actors:
            self.ren.RemoveActor(a)
        self.actors = []

    def set(self, items):
        """Replace what is on the layer by items [(mesh, {color, line_width, lighting, opacity})]."""
        self.clear()
        for mesh, kw in items:
            if mesh is None or not mesh.n_points:
                continue
            m = vtkPolyDataMapper()
            m.SetInputData(mesh)
            m.SetResolveCoincidentTopologyToPolygonOffset()
            a = vtkActor()
            a.SetMapper(m)
            a.SetPickable(False)
            pr = a.GetProperty()
            pr.SetColor(*pv.Color(kw.get("color", "black")).float_rgb)
            pr.SetLineWidth(float(kw.get("line_width", 1.0)))
            pr.SetLighting(bool(kw.get("lighting", False)))
            pr.SetOpacity(float(kw.get("opacity", 1.0)))
            self.ren.AddActor(a)
            self.actors.append(a)

    def remove(self):
        self.clear()
        try:
            self.pl.render_window.RemoveRenderer(self.ren)
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------------------------------------------- the mouse
class MoveHook(QObject):
    """The left button and the X / Y / Z keys in the Previs view (see the module text).  It never takes an event: the view's own mouse (middle button, wheel) is untouched."""

    AXIS_KEYS = {Qt.Key.Key_X: 0, Qt.Key.Key_Y: 1, Qt.Key.Key_Z: 2}

    def __init__(self, plotter, win):
        super().__init__(plotter)
        self.win, self.pl = win, plotter
        self.state = None                 # what the window returned for the drag that is on
        self.press = None                 # (x, y) of a left press that has not started a drag yet
        self.held = []                    # X / Y / Z keys that are down, in the order pressed
        self.last = (0.0, 0.0)
        self.cancelled = False
        from PyQt6.QtWidgets import QWidget as _W
        for w in [plotter] + list(plotter.findChildren(_W)):
            w.installEventFilter(self)

    @staticmethod
    def xy(obj, ev):
        r = obj.devicePixelRatioF()
        p = ev.position()
        return p.x() * r, (obj.height() - p.y() - 1) * r

    def axis(self):
        return self.held[-1] if self.held else None

    def finish(self, commit=True):
        st, self.state = self.state, None
        if st is not None:
            (self.win.move_end if commit else self.win.move_cancel)(st)
        self.press = None

    def eventFilter(self, obj, ev):
        try:
            t = ev.type()
            if t in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and not ev.isAutoRepeat():
                k = ev.key()
                if k in self.AXIS_KEYS:
                    ax = self.AXIS_KEYS[k]
                    if t == QEvent.Type.KeyPress:
                        if ax in self.held:
                            self.held.remove(ax)
                        self.held.append(ax)
                    elif ax in self.held:
                        self.held.remove(ax)
                    if self.state is not None:                         # the lock comes and goes at once, without moving the mouse
                        self.win.move_drag(self.state, self.last[0], self.last[1], self.axis())
                elif k == Qt.Key.Key_Escape and t == QEvent.Type.KeyPress and self.state is not None:
                    self.cancelled = True
                    self.finish(commit=False)
                return False
            if t == QEvent.Type.FocusOut:
                self.held.clear()
                return False
            if not self.win.move_active():
                return False
            if t == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
                x, y = self.xy(obj, ev)
                self.press, self.state, self.cancelled, self.last = (x, y), None, False, (x, y)
                try:
                    obj.setFocus()                                     # so that X / Y / Z reach this hook
                except Exception:  # noqa: BLE001
                    pass
            elif t == QEvent.Type.MouseMove:
                x, y = self.xy(obj, ev)
                self.last = (x, y)
                if self.press is None or self.cancelled or not (ev.buttons() & Qt.MouseButton.LeftButton):
                    if self.press is None and not (ev.buttons() & Qt.MouseButton.MiddleButton):
                        self.win.move_hover(x, y)
                    return False
                if self.state is None:
                    if math.hypot(x - self.press[0], y - self.press[1]) < THRESH:
                        return False
                    self.state = self.win.move_begin(self.press[0], self.press[1], self.axis())
                    if self.state is None:
                        self.cancelled = True                          # nothing to drag here: leave this press alone
                        return False
                self.win.move_drag(self.state, x, y, self.axis())
            elif t == QEvent.Type.MouseButtonRelease and ev.button() == Qt.MouseButton.LeftButton and self.press is not None:
                if self.state is not None:
                    self.finish(commit=True)
                elif not self.cancelled:
                    self.win.move_click(self.press[0], self.press[1])
                self.press, self.cancelled = None, False
        except Exception:  # noqa: BLE001
            import traceback
            self.state, self.press = None, None
            try:
                self.win.say("Move failed: " + traceback.format_exc(limit=2))
            except Exception:  # noqa: BLE001
                pass
        return False
