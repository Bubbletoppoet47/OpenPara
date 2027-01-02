"""truss_tab.py - the Truss Generator window: a ribbon of three steps (Profiles, Members, Joints) on top; the page of the step on the left; the sketch over the 3D view on the right
(a divider between them that can be moved).  The sketch is the one of the Part wired into the block's Sketch cell (the Workbench hands it over; nothing is imported by hand).
The engine is truss_core.py."""
import json
import math
import os

import numpy as np
from PyQt6.QtCore import QPoint, QPointF, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QKeySequence, QPainter, QPen, QShortcut
from PyQt6.QtWidgets import (QCheckBox, QFrame, QGridLayout, QHeaderView, QListWidget, QListWidgetItem, QScrollArea, QStackedWidget, QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
                             QLabel, QLayout, QLineEdit, QMessageBox, QPushButton, QToolButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import profile_lib as plib
import truss_core as tc
import truss_icons
import ui_kit
import unitctl
import view3d

try:
    import navview                           # the part window's mouse in a plain pyvista view (it is in the program folder, next to ui_kit)
except Exception:                            # noqa: BLE001 - without it the view keeps pyvista's own mouse
    navview = None


def disp(text):
    """A length formula stored in mm -> text in the current unit (File > Units)."""
    return unitctl.expr_to_display(str(text))


def store(text):
    """A length formula typed in the current unit -> mm text for the project."""
    t = str(text).strip()
    try:
        return unitctl.expr_from_display(t) if t else t
    except Exception:
        return t


def udisp(mm):
    """A length in mm as a number for display (current unit)."""
    return unitctl.num(unitctl.to_disp(float(mm)), 6)



def to_poly(shape, tol=0.4):
    import pyvista as pv
    v, t = shape.tessellate(tol, 0.3)
    pts = np.array([(p.X, p.Y, p.Z) for p in v], float)
    if not len(t):
        return pv.PolyData()
    return pv.PolyData(pts, np.hstack([np.full((len(t), 1), 3), np.array(t, np.int64)]).ravel())


def _wheel_step():
    try:
        import settings
        return settings.zoom_factor()
    except Exception:
        return 1.08


class View3D(QWidget):
    """A small 3D view (pyvista); if it cannot start, a label says so and the rest keeps working.
    The mouse is the part window's (navview.py): middle drag turns about the point, edge or face of the truss nearest the cursor, Ctrl + middle drag pans,
    Shift + middle drag zooms, the wheel zooms to the cursor; a left click only picks (enable_pick), a left drag moves nothing.  The view cube (top right, with Home = isometric)
    and the axes compass (bottom left) are the part window's; Zoom to Fit is F (zoom_fit)."""

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.plotter = None
        self.nav = self.navview = None                       # nav: the mouse hook, navview: what it turns about
        try:
            from pyvistaqt import QtInteractor
            self.plotter = QtInteractor(self)
            ui_kit.view_background(self.plotter)             # the same soft gradient as the Part and Assembly views
            lay.addWidget(self.plotter.interactor, 1)
            self.plotter.interactor.setToolTip("Dotted lines are the members' sketch lines: a green dot is the start of a line, a red dot its end.")
            if navview is not None:
                try:
                    self.navview = navview.attach(self.plotter, cube=True)      # the solids are the pickable actors; the outlines, the dotted lines and the joint marks are not
                    self.nav = self.navview.hook
                except Exception:                            # noqa: BLE001
                    self.nav = self.navview = None
            self.plotter.add_axes()
        except Exception as ex:
            lay.addWidget(QLabel(f"The 3D view could not start: {ex}"))

    def zoom_fit(self):
        """The truss fills the view, from the direction it is seen now."""
        if self.plotter is None:
            return
        try:
            self.plotter.reset_camera()
            self.plotter.render()
        except Exception:
            pass

    @staticmethod
    def edge_mesh(shape):
        """The outline of a solid, drawn the way the part and assembly windows draw it (same curve accuracy)."""
        import pm_app
        import settings
        polys = [np.array(settings.edge_points(e, None)) for e in shape.edges()]
        return pm_app.MainWindow.merged_lines(polys)

    @staticmethod
    def dashed(p0, p1, dash, gap):
        """A dotted line from p0 to p1 as short separate segments (pyvista has no line pattern)."""
        import pyvista as pv
        a, b = np.array(p0, float), np.array(p1, float)
        L = float(np.linalg.norm(b - a))
        if L < 1e-9:
            return None
        u = (b - a) / L
        pts, cells, t = [], [], 0.0
        while t < L:
            e = min(t + dash, L)
            cells += [2, len(pts), len(pts) + 1]
            pts += [a + u * t, a + u * e]
            t = e + gap
        pd = pv.PolyData()
        pd.points = np.array(pts)
        pd.lines = np.array(cells)
        return pd

    def enable_pick(self, callback):
        """The next click on a solid calls callback((x, y, z)) with the point on its surface."""
        if self.plotter is None:
            return False
        if self.navview is not None:
            self.navview.pick_click(callback)                # pyvista's own picking needs its own mouse style, which this view no longer uses
            return True
        try:
            self.plotter.enable_surface_point_picking(callback=lambda *a: callback(tuple(float(v) for v in a[0])), show_message=False, show_point=False,
                                                      left_clicking=True, pickable_window=False)
            return True
        except Exception:
            return False

    def disable_pick(self):
        if self.navview is not None:
            self.navview.stop_click()
            return
        if self.plotter is not None:
            try:
                self.plotter.disable_picking()
            except Exception:
                pass

    @view3d.one_draw                                         # drawn once at the end, not after every member (AUD-2)
    def show_shapes(self, items, fit=True, overlays=None):
        """items: [(build123d shape, (r, g, b), opacity)]"""
        if self.plotter is None:
            return
        try:
            self.plotter.clear()
            self.plotter.add_axes()
            cache, keep = getattr(self, "_mesh_cache", {}), {}
            self._mesh_cache = keep
            for it in items:
                shape, color, op = it[:3]
                key = it[3] if len(it) > 3 else None
                hit = cache.get(key) if key is not None else None
                if hit is None:                                  # tessellating is the slow part: a member that did not change keeps its meshes
                    hit = {"shape": shape, "poly": to_poly(shape), "edges": None, "edges_done": False}
                if key is not None:
                    keep[key] = hit
                m = hit["poly"]
                if m.n_points:
                    self.plotter.add_mesh(m, color=color, opacity=op, smooth_shading=False, show_edges=False, pickable=True, reset_camera=False)
                    try:
                        import settings
                        if not hit["edges_done"]:
                            hit["edges"], hit["edges_done"] = self.edge_mesh(shape), True
                        ml = hit["edges"]
                        if ml is not None:
                            self.plotter.add_mesh(ml, color=(0.13, 0.15, 0.20), line_width=settings.get("line_px"), pickable=False, reset_camera=False)
                    except Exception:
                        pass
            import pyvista as pv
            for ov in overlays or []:
                if ov["kind"] == "dash":
                    ml = self.dashed(ov["p0"], ov["p1"], ov["dash"], ov["gap"])
                    if ml is not None:
                        self.plotter.add_mesh(ml, color=ov["color"], line_width=2.5, pickable=False, reset_camera=False)
                elif ov["kind"] == "face":
                    fm = to_poly(ov["shape"])
                    if fm.n_points:
                        self.plotter.add_mesh(fm, color=ov["color"], opacity=0.92, smooth_shading=False, show_edges=False, pickable=False, reset_camera=False)
                else:
                    self.plotter.add_mesh(pv.Sphere(radius=ov["r"], center=ov["pt"]), color=ov["color"], pickable=False, reset_camera=False)
            if fit:
                self.plotter.view_isometric()
                self.plotter.reset_camera()
            self.plotter.render()
        except Exception:
            pass


def _dot2(a, b):
    return a.x() * b.x() + a.y() * b.y()


def _seg_dist(q, a, b):
    """How far the point q is from the segment a-b (screen points)."""
    ab = b - a
    L2 = _dot2(ab, ab) or 1.0
    t = max(0.0, min(1.0, _dot2(q - a, ab) / L2))
    dd = q - (a + ab * t)
    return (dd.x() ** 2 + dd.y() ** 2) ** 0.5


def arrow_spot(a, b, others):
    """Where along a-b (0..1) to put the arrow and the label: the middle of the longest stretch that no other member touches, so they are not drawn on a joint.
    others: [(c, d)] screen segments of the other members."""
    ab = b - a
    L2 = _dot2(ab, ab) or 1.0
    ts = [0.0, 1.0]
    for c, e in others:
        for q in (c, e):
            t = _dot2(q - a, ab) / L2
            if 0.001 < t < 0.999 and _seg_dist(q, a, b) < 2.0:
                ts.append(t)
    ts.sort()
    best = max(zip(ts, ts[1:]), key=lambda s_: (round(s_[1] - s_[0], 3), -abs((s_[0] + s_[1]) / 2 - 0.5)))
    return (best[0] + best[1]) / 2


PROFILE_COLORS = ["#2d60c4", "#1a7c76", "#6a49a7", "#963670", "#317652", "#6aa0e0", "#9c6914", "#5f6b7a"]
NO_PROFILE = "#667085"                                        # a member with no profile yet: grey
SELECTED_COLOR = "#e8590c"


def profile_color(project, pid):
    """The colour of a profile (kept in the project as its colour number); None for no profile."""
    pr = tc.profile_by_id(project, pid)
    return None if pr is None else PROFILE_COLORS[int(pr.get("color", 0)) % len(PROFILE_COLORS)]


def swatch(color, w=12):
    """A small rounded square in a profile's colour; empty (an outline) for no profile."""
    from PyQt6.QtGui import QIcon, QPixmap
    pm_ = QPixmap(w, w)
    pm_.fill(Qt.GlobalColor.transparent)
    q = QPainter(pm_)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    if color:
        q.setBrush(QColor(color))
        q.setPen(Qt.PenStyle.NoPen)
    else:
        q.setBrush(Qt.BrushStyle.NoBrush)
        q.setPen(QPen(QColor(NO_PROFILE), 1.5))
    q.drawRoundedRect(1, 1, w - 2, w - 2, 3, 3)
    q.end()
    return QIcon(pm_)


class SketchCanvas(QWidget):
    """The lines of the sketch in the active configuration.  A member shows an arrow in the middle (it points from the line's start to its end) and its id, in the colour of its
    profile (grey: no profile yet).  A click picks a line; the tab decides what else a click does (give it the pressed profile, or, while a joint is being set, pick the member it meets)."""
    picked = pyqtSignal(object)
    toggled = pyqtSignal(object)
    target = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(120, 80)
        self.lines, self.members, self.selected, self.colors = {}, {}, None, {}
        self.armed, self.brush, self.hover = False, False, None
        self.zoom, self.pan = 1.0, QPointF(0.0, 0.0)            # the view: wheel zooms at the cursor, middle-drag pans; the direction never changes
        self._drag = None
        self.setMouseTracking(True)
        self.setToolTip("Click a line to select its member.  Wheel zooms, middle-drag pans, double-click on empty space (or F) shows the whole sketch.")

    def fit(self):
        """The whole sketch fills the picture (double-clicking empty space and Zoom to Fit, F, do this)."""
        self.zoom, self.pan = 1.0, QPointF(0.0, 0.0)
        self.update()

    def set_data(self, lines, members, selected, colors=None):
        """colors: {line id: colour of that member's profile}; a member that is not in it has no profile."""
        if set(lines) != set(self.lines):                       # another sketch: show all of it; the same lines keep the zoom and the pan
            self.zoom, self.pan = 1.0, QPointF(0.0, 0.0)
        self.lines, self.members, self.selected, self.colors = lines, members, selected, dict(colors or {})
        self.update()

    def set_mode(self, armed=False, brush=False):
        """armed: the next click picks the member a joint meets; brush: a profile is pressed, so a click gives the line that profile."""
        self.armed, self.brush = armed, brush
        if not armed:
            self.hover = None
        self.setCursor(Qt.CursorShape.PointingHandCursor if armed else Qt.CursorShape.CrossCursor if brush else Qt.CursorShape.ArrowCursor)
        self.update()

    def wheelEvent(self, ev):
        if not self.lines:
            return
        f = _wheel_step() ** (ev.angleDelta().y() / 120.0)
        z = min(max(self.zoom * f, 0.2), 200.0)
        f = z / self.zoom
        c = ev.position()
        self.pan = QPointF(f * self.pan.x() + (1 - f) * c.x(), f * self.pan.y() + (1 - f) * c.y())
        self.zoom = z
        self.update()
        ev.accept()

    def mouseMoveEvent(self, ev):
        if self._drag is not None:
            d = ev.position() - self._drag
            self._drag = ev.position()
            self.pan = self.pan + d
            self.update()
        elif self.armed:                                        # the member under the pointer lights up: that is what a click would pick
            lid = self._hit(ev.position())
            lid = lid if lid in self.members and lid != self.selected else None
            if lid != self.hover:
                self.hover = lid
                self.update()

    def _map(self):
        if not self.lines:
            return None
        xs = [v for ln in self.lines.values() for v in (ln["p0"][0], ln["p1"][0])]
        ys = [v for ln in self.lines.values() for v in (ln["p0"][1], ln["p1"][1])]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        w, h = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
        pad = 28
        k = min((self.width() - 2 * pad) / w, (self.height() - 2 * pad) / h)
        ox = (self.width() - k * w) / 2 - k * x0
        oy = (self.height() + k * h) / 2 + k * y0
        z, pan = self.zoom, self.pan
        return lambda p: QPointF(z * (ox + k * p[0]) + pan.x(), z * (oy - k * p[1]) + pan.y())

    def paintEvent(self, ev):
        from PyQt6.QtGui import QPolygonF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#ffffff"))
        f = self._map()
        if f is None:
            p.setPen(QColor("#5f6b7a"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No sketch yet")
            return
        segs = {k: (f(ln["p0"]), f(ln["p1"])) for k, ln in self.lines.items() if k in self.members}
        bold = QFont("Segoe UI", 9)
        bold.setBold(True)
        for lid, ln in self.lines.items():
            mem = self.members.get(lid)
            sel = lid == self.selected
            col = QColor(SELECTED_COLOR) if sel else QColor(self.colors.get(lid, NO_PROFILE)) if mem else QColor("#98a2b3")
            pen = QPen(col, 4 if (sel or mem) else 2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            a, b = f(ln["p0"]), f(ln["p1"])
            p.drawLine(a, b)
            u = b - a
            n_ = (u.x() ** 2 + u.y() ** 2) ** 0.5
            if n_ < 1e-6:
                continue
            u = QPointF(u.x() / n_, u.y() / n_)
            nrm = QPointF(-u.y(), u.x())
            c0 = (a + b) / 2
            if mem:                                              # the arrow points from the start to the end of the line
                c0 = a + (b - a) * arrow_spot(a, b, [sg for k, sg in segs.items() if k != lid])
                p.setPen(QPen(QColor("#ffffff"), 1.2))
                p.setBrush(col)
                p.drawPolygon(QPolygonF([c0 + u * 7, c0 - u * 5 + nrm * 6, c0 - u * 5 - nrm * 6]))
            if mem or sel:
                p.setFont(bold)
                p.setPen(col)
                txt = mem["id"] if mem else "(not a member)"
                side = [c0 + nrm * 15, c0 - nrm * 15]
                far = [min([_seg_dist(q, *sg) for k, sg in segs.items() if k != lid] or [99.0]) for q in side]
                c = side[0] if far[0] >= far[1] else side[1]
                p.drawText(QPointF(c.x() - QFontMetricsF(bold).horizontalAdvance(txt) / 2, c.y() + 4), txt)
        if self.armed and self.hover in self.lines:             # the member a click would pick
            halo = QColor("#2d60c4")
            halo.setAlpha(85)
            pen = QPen(halo, 15)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(f(self.lines[self.hover]["p0"]), f(self.lines[self.hover]["p1"]))

    def _hit(self, pos):
        f = self._map()
        if f is None:
            return None
        best, bd = None, 10.0
        for lid, ln in self.lines.items():
            a, b = f(ln["p0"]), f(ln["p1"])
            ab = b - a
            L2 = ab.x() ** 2 + ab.y() ** 2
            t = 0 if L2 == 0 else max(0, min(1, ((pos.x() - a.x()) * ab.x() + (pos.y() - a.y()) * ab.y()) / L2))
            q = a + ab * t
            d = ((pos.x() - q.x()) ** 2 + (pos.y() - q.y()) ** 2) ** 0.5
            if d < bd:
                best, bd = lid, d
        return best

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.MiddleButton:
            self._drag = ev.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if ev.button() != Qt.MouseButton.LeftButton:
            return
        lid = self._hit(ev.position())
        if lid is None:
            return
        if self.armed:                                          # setting a joint: the click names the member it meets
            self.target.emit(lid)
        else:
            self.picked.emit(lid)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.MouseButton.MiddleButton:
            self._drag = None
            self.set_mode(self.armed, self.brush)

    def mouseDoubleClickEvent(self, ev):
        if ev.button() != Qt.MouseButton.LeftButton or self.armed:
            return
        lid = self._hit(ev.position())
        if lid is not None:
            self.toggled.emit(lid)
        else:
            self.fit()


def _num_text(v):
    """A library number as the text a profile keeps (mm)."""
    return f"{round(float(v), 4):g}"


_THUMBS = {}
_ICON_TURN = {"ibeam": (0, 1, 1, 0), "tee": (0, -1, 1, 0)}      # QTransform(m11, m12, m21, m22): a quarter turn (and, for the tee, the flange on top)


def _rrect_points(cx, cy, w, h, r, per_corner=16):
    """A rounded rectangle as points (the corners as arcs of per_corner pieces)."""
    r = max(min(r, w / 2, h / 2), 0.0)
    pts = []
    for sx, sy, a0 in ((1, 1, 0.0), (-1, 1, 90.0), (-1, -1, 180.0), (1, -1, 270.0)):
        ox, oy = cx + sx * (w / 2 - r), cy + sy * (h / 2 - r)
        for i in range(per_corner + 1):
            a = math.radians(a0 + 90.0 * i / per_corner)
            pts.append((ox + r * math.cos(a), oy + r * math.sin(a)))
    return pts


def section_path(kind, params, flip=True):
    """The drawing of a section (profile_lib.ops) as a Qt path, y up on the screen like the truss plane."""
    from PyQt6.QtCore import QPointF, QRectF
    from PyQt6.QtGui import QPainterPath, QPolygonF
    out = None
    subs = []
    for o in plib.ops(kind, params):
        q = QPainterPath()
        k = o[1]
        if k == "rect":
            q.addRect(QRectF(o[2] - o[4] / 2, o[3] - o[5] / 2, o[4], o[5]))
        elif k == "rrect":                                                  # the boolean operations of a path flatten a curve into a few straight pieces: draw the curves as many
            q.addPolygon(QPolygonF([QPointF(x, y) for x, y in _rrect_points(o[2], o[3], o[4], o[5], o[6])]))
            q.closeSubpath()
        elif k == "circle":
            q.addPolygon(QPolygonF([QPointF(o[2] + o[4] / 2 * math.cos(2 * math.pi * i / 96), o[3] + o[4] / 2 * math.sin(2 * math.pi * i / 96)) for i in range(96)]))
            q.closeSubpath()
        else:
            q.moveTo(*o[2][0])
            for pt in o[2][1:]:
                q.lineTo(*pt)
            q.closeSubpath()
        if o[0] == "add":
            out = q if out is None else out.united(q)
        else:
            subs.append(q)
    for q in subs:
        out = out.subtracted(q)
    if flip:
        from PyQt6.QtGui import QTransform
        out = QTransform().scale(1, -1).map(out)
    return out


def section_pixmap(shape, w, h, selected=False):
    """The picture on a shape card: the shape in its usual size, drawn to fit."""
    key = (shape, w, h, selected)
    if key in _THUMBS:
        return _THUMBS[key]
    from PyQt6.QtGui import QPixmap, QTransform
    dpr = 2
    pm_ = QPixmap(w * dpr, h * dpr)
    pm_.setDevicePixelRatio(dpr)
    pm_.fill(Qt.GlobalColor.transparent)
    kind = plib.SHAPES[shape]["kind"]
    path = section_path(kind, plib.default_params(shape))
    if kind in _ICON_TURN:                                        # drawn upright the way the section is known: an I, a T (in the truss the web lies in the plane)
        path = QTransform(*_ICON_TURN[kind], 0, 0).map(path)
    br = path.boundingRect()
    s = min(w * 0.76 / max(br.width(), 1e-6), h * 0.80 / max(br.height(), 1e-6))
    t = QTransform()
    t.translate(w / 2, h / 2)
    t.scale(s, s)
    t.translate(-br.center().x(), -br.center().y())
    q = QPainter(pm_)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    q.setPen(QPen(QColor(ui_kit.ACCENT_DARK if selected else ui_kit.INK), 1.1))
    q.setBrush(QColor(ui_kit.ACCENT if selected else ui_kit.LINE))
    q.drawPath(t.map(path))
    q.end()
    _THUMBS[key] = pm_
    return pm_


class ShapeCard(QFrame):
    """One shape of the library: its section and its name; a click picks it."""
    clicked = pyqtSignal(str)
    W, H = 100, 84

    def __init__(self, shape):
        super().__init__()
        self.shape = shape
        self.setObjectName("shapecard")
        self.setFixedSize(self.W, self.H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(plib.SHAPES[shape]["tip"])
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 4, 4, 4)
        v.setSpacing(0)
        self.pic = QLabel()
        self.pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pic.setFixedSize(self.W - 12, self.H - 36)
        v.addWidget(self.pic, 0, Qt.AlignmentFlag.AlignHCenter)
        self.text = QLabel(plib.SHAPES[shape]["label"])
        self.text.setWordWrap(True)
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.text)
        self.set_selected(False)

    def set_selected(self, on):
        self.on = on
        self.setStyleSheet(f"QFrame#shapecard{{background:white;border:{'2px solid ' + ui_kit.ACCENT if on else '1px solid ' + ui_kit.LINE};border-radius:7px;}}"
                           f"QFrame#shapecard QLabel{{border:none;background:transparent;color:{ui_kit.ACCENT_DARK if on else ui_kit.INK};font-size:10px;}}")
        self.pic.setPixmap(section_pixmap(self.shape, self.W - 12, self.H - 36, on))

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.shape)


CUSTOM_SIZE = "Custom size..."


class ProfileEditor(QWidget):
    """One profile: its name; a family (Tube & pipe, Solid, Structural, Extrusions); a shape card of that family; a size from the list of that shape (type to search) or a custom one;
    and the numbers of the size in boxes, which can be edited by hand.  value() is {"name", "kind", "params", "lib"}: the kind and the params are what the truss is built from; lib
    is what the picker needs to show the profile again (the shape it came from and the size's name, "" for a size that was typed)."""
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        nrow = QHBoxLayout()
        nrow.addWidget(QLabel("Name"))
        self.name = QLineEdit()
        self.name.editingFinished.connect(self._name)
        nrow.addWidget(self.name, 1)
        v.addLayout(nrow)
        self.fam_box = QWidget()
        fl = FlowLayout(self.fam_box, 5, 4)
        fl.setContentsMargins(0, 0, 0, 0)
        self.fam_btns = {}
        for fam in plib.FAMILIES:
            b = QPushButton(fam.replace("&", "&&"))
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(f"QPushButton{{background:white;color:{ui_kit.INK};border:1px solid {ui_kit.LINE};border-radius:11px;padding:3px 11px;font-size:11px;}}"
                            f"QPushButton:checked{{color:{ui_kit.ACCENT_DARK};border:1px solid {ui_kit.ACCENT};}}")
            b.clicked.connect(lambda _c=False, f=fam: self.show_family(f))
            fl.addWidget(b)
            self.fam_btns[fam] = b
        v.addWidget(self.fam_box)
        self.cards_box = QWidget()
        cl = FlowLayout(self.cards_box, 6, 6)
        cl.setContentsMargins(0, 0, 0, 0)
        self.cards = {}
        for key in plib.SHAPES:
            c = ShapeCard(key)
            c.clicked.connect(self.pick_shape)
            cl.addWidget(c)
            self.cards[key] = c
            c.hide()
        v.addWidget(self.cards_box)
        srow = QHBoxLayout()
        srow.addWidget(QLabel("Size"))
        self.size = QComboBox()
        self.size.setEditable(True)
        self.size.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.size.setMinimumWidth(190)
        self.size.setToolTip("Pick a size of this shape, or type to search the list.  Custom size keeps the numbers below as they are.")
        self.size.activated.connect(self._size_activated)
        self.size.lineEdit().editingFinished.connect(self._size_typed)
        srow.addWidget(self.size, 1)
        v.addLayout(srow)
        self.fields = {}
        self.labels = {}
        self.grid_box = QWidget()
        self.grid = QGridLayout(self.grid_box)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(8)
        self.grid.setVerticalSpacing(5)
        v.addWidget(self.grid_box)
        self.more = QToolButton()
        self.more.setCheckable(True)
        self.more.setStyleSheet(f"QToolButton{{border:none;color:{ui_kit.MUTED};font-size:11px;}}")
        self.more.toggled.connect(self._more)
        v.addWidget(self.more, 0, Qt.AlignmentFlag.AlignLeft)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"color:{ui_kit.MUTED};font-size:11px;")
        v.addWidget(self.note)
        self.busy = False
        self._last_name = ""
        self._cur_size = ""
        self.shape = None
        self.family = None
        self.kind_ = None
        self.show_family(plib.FAMILIES[0])

    # ------------------------------------------------------------------ the pieces
    def _name(self):
        if not self.busy and self.name.text().strip() != self._last_name:
            self._last_name = self.name.text().strip()
            self.changed.emit()

    def show_family(self, fam):
        """Show the shapes of a family (the profile stays as it is until a card is clicked)."""
        self.family = fam
        for f, b in self.fam_btns.items():
            b.setChecked(f == fam)
        for k, c in self.cards.items():
            c.setVisible(plib.SHAPES[k]["family"] == fam)
        self.cards_box.updateGeometry()

    def _mark_cards(self):
        for k, c in self.cards.items():
            c.set_selected(k == self.shape)

    def pick_shape(self, shape):
        """A card was clicked: the profile takes this shape in its usual size."""
        if shape not in plib.SHAPES:
            return
        self._set_shape(shape, plib.SHAPES[shape]["default"], plib.default_params(shape))
        if not self.busy:
            self.changed.emit()

    def _set_shape(self, shape, size, params):
        was = self.busy
        self.busy = True
        try:
            self.shape = shape
            self.kind_ = plib.SHAPES[shape]["kind"]
            self.show_family(plib.SHAPES[shape]["family"])
            self._mark_cards()
            self.size.clear()
            for lb, _p in plib.SHAPES[shape]["sizes"]:
                self.size.addItem(lb)
            self.size.addItem(CUSTOM_SIZE)
            from PyQt6.QtWidgets import QCompleter
            comp = QCompleter([lb for lb, _p in plib.SHAPES[shape]["sizes"]], self.size)
            comp.setFilterMode(Qt.MatchFlag.MatchContains)
            comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            self.size.setCompleter(comp)                 # the combo itself reports a pick from the completer's list like one from its own list
            self._fields(params)
            self._show_size(size)
        finally:
            self.busy = was

    def _show_size(self, label):
        self._cur_size = label
        i = self.size.findText(label) if label else -1
        if i >= 0:
            self.size.setCurrentIndex(i)
        else:
            self.size.setCurrentIndex(-1)
            self.size.setEditText("Custom size")
        self._note()

    def _note(self):
        s = plib.SHAPES.get(self.shape) or {}
        self.note.setText(s.get("note", ""))
        self.note.setVisible(bool(s.get("note")))

    def _fields(self, params):
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
                it.widget().deleteLater()
        self.fields, self.labels = {}, {}
        labels = plib.LABELS.get(self.kind_, {})
        adv = plib.ADVANCED.get(self.kind_, ())
        dflt = tc.PROFILES[self.kind_][1]
        n = 0
        for k in dflt:
            if k in adv:
                continue
            self._add_field(k, labels, params, dflt, n)
            n += 1
        self._adv_fields = []
        for k in adv:
            self._add_field(k, labels, params, dflt, n)
            self._adv_fields.append(k)
            n += 1
        self.more.setVisible(bool(adv))
        self.more.setChecked(False)
        self._more(False)

    def _add_field(self, k, labels, params, dflt, n):
        text, tip = labels.get(k, (k, ""))
        lab = QLabel(text)
        lab.setToolTip(tip)
        e = QLineEdit(disp(params.get(k, dflt[k])))
        e.setFixedWidth(70)
        e.setToolTip((tip + "  " if tip else "") + f"{unitctl.length_unit()}, or a formula of the sketch variables")
        e.editingFinished.connect(self._typed)
        r, c = divmod(n, 2)
        self.grid.addWidget(lab, r, c * 2)
        self.grid.addWidget(e, r, c * 2 + 1)
        self.fields[k] = e
        self.labels[k] = lab

    def _more(self, on):
        for k in getattr(self, "_adv_fields", []):
            self.fields[k].setVisible(on)
            self.labels[k].setVisible(on)
        self.more.setText(("Hide the section detail" if on else "Section detail...") if getattr(self, "_adv_fields", None) else "")

    # ------------------------------------------------------------------ size
    def _size_activated(self, i):
        self._size_text(self.size.itemText(i))

    def _size_typed(self):
        if self.busy:
            return
        t = self.size.currentText().strip()
        if t and t != "Custom size" and self.size.findText(t, Qt.MatchFlag.MatchFixedString) >= 0:    # a size typed out in full is picked like one from the list
            self._size_text(self.size.itemText(self.size.findText(t, Qt.MatchFlag.MatchFixedString)))

    def _size_text(self, label):
        if self.busy or self.shape is None:
            return
        if label != CUSTOM_SIZE and label == self._cur_size:
            return
        if label == CUSTOM_SIZE:
            self._show_size("")
            if self.fields:
                next(iter(self.fields.values())).setFocus()
            self.changed.emit()
            return
        p = plib.size_params(self.shape, label)
        if p is None:
            return
        self.busy = True
        try:
            for k, e in self.fields.items():
                if k in p:
                    e.setText(disp(_num_text(p[k])))
            self._show_size(label)
        finally:
            self.busy = False
        self.changed.emit()

    def _typed(self):
        """A number was typed: the size name follows (a preset's name when the numbers are one, else a custom size)."""
        if self.busy:
            return
        self.busy = True
        try:
            self._show_size(plib.size_of(self.shape, {k: store(e.text()) for k, e in self.fields.items()}) or "")
        finally:
            self.busy = False
        self.changed.emit()

    # ------------------------------------------------------------------ the profile
    def load(self, prof):
        self.busy = True
        try:
            self.name.setText(prof.get("name", ""))
            self._last_name = self.name.text().strip()
            shape = plib.shape_of(prof) or plib.DEFAULT_SHAPE["rect_tube"]
            params = plib.migrate_params(plib.SHAPES[shape]["kind"], prof.get("params", {}))        # a T-slot drawn before the parallel webs opens with the numbers of the new one
            self._set_shape(shape, plib.size_of(shape, params) or "", params)
        finally:
            self.busy = False

    def value(self):
        params = {k: store(e.text()) for k, e in self.fields.items()}
        return {"name": self.name.text().strip(), "kind": self.kind_, "params": params, "lib": {"shape": self.shape, "size": plib.size_of(self.shape, params) or ""}}


JOINTS = [("auto", "Automatic"), ("free", "No Cut"), ("butt", "Butt Connect"), ("miter", "Miter Connect"), ("conform", "Conform Connect")]
NEEDS_MEMBER = ("butt", "miter", "conform")
WAITING_STYLE = "color:#9c6914; font-weight:600;"                  # the words that say a joint waits for a click on a member
FACES = [("auto", "Nearest (automatic)"), ("left", "Left face"), ("right", "Right face"), ("start", "Start end face"), ("end", "End end face")]


class EndEditor(QWidget):
    """The joint at one end of a member.  Automatic works it out from the sketch; No Cut is a square end; Butt Connect, Miter Connect and Conform Connect name the member the end
    meets, and that member is picked by clicking it on the sketch (the editor asks for it with pick_requested).  A butt or a conform also has a face (the nearest one unless changed)
    and a gap, and can Add member: a second member the same end sits on (a vertical under the peak of two chords), picked the same way, with its own face and gap."""
    changed = pyqtSignal()
    pick_requested = pyqtSignal(str)                      # the joint kind that needs a member: the sketch should wait for a click on one
    pick_cancelled = pyqtSignal()
    fix_requested = pyqtSignal()                          # "Square the sections to the corner" was pressed
    LEAD = 44

    def __init__(self, label):
        super().__init__()
        self.label = label
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(5)
        self.kind = QComboBox()
        for k, text in JOINTS:
            self.kind.addItem(text, k)
        self.kind.setFixedWidth(150)
        self.kind.setToolTip("Automatic: worked out from the sketch.   No Cut: a plain square end.   Butt Connect: this member sits on a face of another, with a flat cut.\n"
                             "Miter Connect: both are cut at the bisector.   Conform Connect: this end is shaped to fit the other member's curve.\n"
                             "For the last three, click the member on the sketch.")
        self.tag = QLabel("")
        self.tag.setWordWrap(True)                       # a narrow column wraps the text instead of pushing the column wider
        self.btn = QPushButton("Change")
        self.btn.clicked.connect(self._button)
        self.face = QComboBox()
        for k, text in FACES:
            self.face.addItem(text, k)
        self.face.setToolTip("Which face of the other member this end sits on: the nearest long side unless you choose one")
        self.gap = QLineEdit("0")
        self.gap.setFixedWidth(60)
        self.gap.setToolTip(f"Root gap left at the joint, {unitctl.length_unit()} (weld clearance)")
        self.unit = QLabel(unitctl.length_unit())
        self.unit.setStyleSheet(f"color:{ui_kit.MUTED};")
        self.result = QLabel("")
        self.result.setWordWrap(True)
        self.result.setStyleSheet(f"color:{ui_kit.MUTED};")
        lead = QLabel(label)
        lead.setFixedWidth(self.LEAD)
        r0 = self._row(self.kind, (self.tag, 1), self.btn, lead=lead)
        fl, gl = QLabel("Face"), QLabel("Gap")
        fl.setFixedWidth(150)
        gl.setFixedWidth(150)
        self.r_face = self._row(fl, (self.face, 1))
        self.r_gap = self._row(gl, self.gap, (self.unit, 1))
        # Add member: a second member this end sits on (butt and conform only), with its own face and gap
        self.chk = QCheckBox("Add member")
        self.chk.setFixedWidth(150)
        self.chk.setToolTip("Also sit on a second member: for a member that arrives where two members meet (a vertical under the peak of two chords).\n"
                            "Tick it, then click the second member on the sketch. The end is then cut by both.")
        self.tag2 = QLabel("")
        self.tag2.setWordWrap(True)
        self.btn2 = QPushButton("Change")
        self.btn2.clicked.connect(self._button2)
        self.face2 = QComboBox()
        for k, text in FACES:
            self.face2.addItem(text, k)
        self.face2.setToolTip("Which face of the added member this end sits on: the nearest long side unless you choose one")
        self.gap2 = QLineEdit("0")
        self.gap2.setFixedWidth(60)
        self.gap2.setToolTip(f"Root gap left at the added member, {unitctl.length_unit()} (weld clearance)")
        self.unit2 = QLabel(unitctl.length_unit())
        self.unit2.setStyleSheet(f"color:{ui_kit.MUTED};")
        fl2, gl2 = QLabel("Face"), QLabel("Gap")
        fl2.setFixedWidth(150)
        gl2.setFixedWidth(150)
        self.r_add = self._row(self.chk, (self.tag2, 1), self.btn2)
        self.r_face2 = self._row(fl2, (self.face2, 1))
        self.r_gap2 = self._row(gl2, self.gap2, (self.unit2, 1))
        self.r_res = self._row((self.result, 1))
        # Miter Connect: the other members of the same corner. The first is picked as the joint is chosen; Add member picks one more each time, as many as the corner has.
        self.grp_box = QWidget()
        self.grp_lay = QVBoxLayout(self.grp_box)
        self.grp_lay.setContentsMargins(0, 0, 0, 0)
        self.grp_lay.setSpacing(3)
        self.r_grp = self._row((self.grp_box, 1))
        self.btn_addm = QPushButton("Add member")
        self.btn_addm.setFixedWidth(150)
        self.btn_addm.setToolTip("A corner where three or more members meet: add the next member of the corner. Each one is cut by a plane between it and every other member of the corner,\n"
                                 "so they fit together like a cube corner. Pick it on the sketch, in the member list or in the 3D view. Add as many as the corner has.")
        self.btn_addm.clicked.connect(self._add_member_clicked)
        self.tag3 = QLabel("")
        self.tag3.setWordWrap(True)
        self.r_madd = self._row(self.btn_addm, (self.tag3, 1))
        self.btn_fix = QPushButton("Square the sections to the corner")
        self.btn_fix.setToolTip("Turn the sections of the members of this corner about their own axes so that each sits square to the corner: then the cut faces fit each other.")
        self.btn_fix.clicked.connect(lambda _=False: self.fix_requested.emit())
        self.r_fix = self._row(self.btn_fix)
        for w_ in (r0, self.r_face, self.r_gap, self.r_add, self.r_face2, self.r_gap2, self.r_grp, self.r_madd, self.r_fix, self.r_res):
            v.addWidget(w_)
        self.busy = False
        self.armed = False
        self.armed2 = False                                # waiting for a click on the second member (Add member)
        self.armed3 = False                                # waiting for a click on one more member of a miter
        self.others = []                                   # the other members of a miter (after the first, self.target)
        self.can_fix = False                               # the sections of this corner can be squared to it
        self._grp_key = None
        self.target = None
        self.target2 = None
        self.stored = {"kind": "auto"}
        self.brief = ""
        self.kind.currentIndexChanged.connect(self._kind_changed)
        self.face.currentIndexChanged.connect(self._edit)
        self.gap.editingFinished.connect(self._edit)
        self.chk.toggled.connect(self._add_toggled)
        self.face2.currentIndexChanged.connect(self._edit)
        self.gap2.editingFinished.connect(self._edit)
        self._show()

    def _row(self, *items, lead=None):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        if lead is None:
            lead = QLabel("")
            lead.setFixedWidth(self.LEAD)
        h.addWidget(lead)
        for it in items:
            if isinstance(it, tuple):
                h.addWidget(it[0], it[1])
            else:
                h.addWidget(it)
        return w

    def _show(self):
        k = self.kind.currentData()
        needs = k in NEEDS_MEMBER
        placed = needs and self.target is not None and not self.armed
        if self.armed:
            self.tag.setText("Click a member on the sketch")
            self.tag.setStyleSheet(WAITING_STYLE)
            self.btn.setText("Cancel")
        elif placed:
            self.tag.setText(f"<b>{self.target}</b>")
            self.tag.setStyleSheet("")
            self.btn.setText("Change")
        else:
            self.tag.setText(self.brief if k in ("auto", "free") else "")
            self.tag.setStyleSheet(f"color:{ui_kit.MUTED};")
        self.btn.setVisible(self.armed or placed)
        both = placed and k in ("butt", "conform")
        self.r_face.setVisible(both)
        self.r_gap.setVisible(both)
        self.r_add.setVisible(both)
        if self.armed2:
            self.tag2.setText("Click a member on the sketch")
            self.tag2.setStyleSheet(WAITING_STYLE)
            self.btn2.setText("Cancel")
        elif self.chk.isChecked() and self.target2 is not None:
            self.tag2.setText(f"<b>{self.target2}</b>")
            self.tag2.setStyleSheet("")
            self.btn2.setText("Change")
        else:
            self.tag2.setText("")
        self.btn2.setVisible(self.armed2 or (self.chk.isChecked() and self.target2 is not None))
        two = both and self.chk.isChecked() and self.target2 is not None and not self.armed2
        self.r_face2.setVisible(two)
        self.r_gap2.setVisible(two)
        mit = placed and k == "miter"
        self._fill_group(mit)
        self.r_grp.setVisible(mit and bool(self.others))
        self.r_madd.setVisible(mit)
        if self.armed3:
            self.tag3.setText("Click a member on the sketch, in the list or in the 3D view")
            self.tag3.setStyleSheet(WAITING_STYLE)
            self.btn_addm.setText("Cancel")
        else:
            self.tag3.setText("")
            self.btn_addm.setText("Add member")
        self.r_fix.setVisible(mit and self.can_fix)
        self.r_res.setVisible(bool(self.result.text()) and (placed or (not self.armed and k in ("auto", "free"))))

    def _fill_group(self, on):
        """One row for each member added to the miter (its name and Remove), made again only when the list changes."""
        key = (on, tuple(self.others))
        if key == self._grp_key:
            return
        self._grp_key = key
        while self.grp_lay.count():
            it = self.grp_lay.takeAt(0)
            w_ = it.widget()
            if w_ is not None:
                w_.setParent(None)
                w_.deleteLater()
        if not on:
            return
        for oid in self.others:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            lab = QLabel(f"also <b>{oid}</b>")
            lab.setFixedWidth(150)
            btn = QPushButton("Remove")
            btn.clicked.connect(lambda _=False, oid=oid: self._remove_other(oid))
            h.addWidget(lab)
            h.addWidget(btn)
            h.addStretch(1)
            self.grp_lay.addWidget(row)

    def _remove_other(self, oid):
        if oid in self.others:
            self.others.remove(oid)
            self._show()
            self.changed.emit()

    def _add_member_clicked(self):
        if self.armed3:                                            # Cancel
            self.armed3 = False
            self._show()
            self.pick_cancelled.emit()
            return
        if self.armed or self.armed2:
            self.cancel_pick()
        self.armed3 = True
        self._show()
        self.pick_requested.emit("other")

    def set_fix(self, on):
        """Show the button that squares the sections to the corner (for a miter whose faces do not fit)."""
        if on != self.can_fix:
            self.can_fix = on
            self._show()

    def _edit(self, *a):
        if not self.busy:
            self.changed.emit()

    def _kind_changed(self, *a):
        if self.busy:
            return
        k = self.kind.currentData()
        if k != "miter":                                              # only a miter has more members of its corner
            was3, self.armed3 = self.armed3, False
            self.others = []
            if was3:
                self.pick_cancelled.emit()
        if k not in ("butt", "conform"):                              # only these two can sit on a second member
            was2, self.armed2 = self.armed2, False
            self.target2 = None
            self._set_chk(False)
            if was2:
                self.pick_cancelled.emit()
        if k in NEEDS_MEMBER and self.target is None:             # nothing is stored until a member is chosen on the sketch
            self.armed = True
            self._show()
            self.pick_requested.emit(k)
            return
        if k not in NEEDS_MEMBER:
            was, self.armed = self.armed, False
            if was:
                self.pick_cancelled.emit()
        self._show()
        self.changed.emit()

    def _set_chk(self, on):
        """Tick or untick Add member without it counting as an edit."""
        was = self.chk.blockSignals(True)
        self.chk.setChecked(on)
        self.chk.blockSignals(was)

    def _button(self):
        if self.armed:                                             # Cancel: back to the joint that is stored
            self.cancel_pick()
            self.pick_cancelled.emit()
        else:                                                      # Change: pick the member again
            if self.armed2:                                        # one click at a time: the second pick is put down first
                self.cancel_pick()
            self.armed = True
            self._show()
            self.pick_requested.emit(self.kind.currentData())

    def _add_toggled(self, on):
        """Add member ticked: the sketch waits for the second member.  Unticked: the second member goes."""
        if self.busy:
            return
        if on:
            if self.target2 is None:
                self.armed2 = True
                self._show()
                self.pick_requested.emit("also")
            else:
                self._show()
                self.changed.emit()
            return
        was, self.armed2 = self.armed2, False
        had, self.target2 = self.target2 is not None, None
        self._show()
        if was:
            self.pick_cancelled.emit()
        if had:
            self.changed.emit()

    def _button2(self):
        if self.armed2:                                            # Cancel the second pick
            self.cancel_pick()
            self.pick_cancelled.emit()
        else:                                                      # Change: pick the second member again
            self.armed2 = True
            self._show()
            self.pick_requested.emit("also")

    def picking(self):
        """True while this end waits for a click on a member (the first or the second)."""
        return self.armed or self.armed2 or self.armed3

    def cancel_pick(self):
        """Stop waiting for a click: the combo shows the stored joint again."""
        if self.armed3:
            self.armed3 = False
            self._show()
            return
        if self.armed2:
            self.armed2 = False
            if self.target2 is None:                               # nothing was chosen: Add member is off again
                self._set_chk(False)
            self._show()
            return
        if not self.armed:
            return
        self.armed = False
        self.load(self.stored, self.brief, self.result.text(), "")

    def set_target(self, mid):
        """The member was picked on the sketch."""
        if self.armed3:                                            # one more member of the miter
            self.armed3 = False
            if mid != self.target and mid not in self.others:
                self.others.append(mid)
            self._show()
            self.changed.emit()
            return
        if self.armed2:
            self.target2 = mid
            self.armed2 = False
            self._show()
            self.changed.emit()
            return
        self.target = mid
        self.armed = False
        self._show()
        self.changed.emit()

    def load(self, joint, brief="", result="", warn=""):
        """joint: the stored joint dict; brief: what Automatic / No Cut came to, in a few words; result: the sentence for the joint; warn: a warning to show."""
        self.busy = True
        try:
            j = joint or {"kind": "auto"}
            self.stored = dict(j)
            self.armed = False
            self.target = j.get("to") or j.get("with")
            self.brief = brief
            self.kind.setCurrentIndex(max(0, self.kind.findData(j["kind"])))
            self.gap.setText(disp(j.get("gap", "0")))
            self.unit.setText(unitctl.length_unit())
            self.face.setCurrentIndex(max(0, self.face.findData(j.get("face") or "auto")))
            a = j.get("also") if j["kind"] in ("butt", "conform") else None
            self.armed2 = False
            self.armed3 = False
            self.others = list(j.get("others") or []) if j["kind"] == "miter" else []
            self.target2 = a.get("to") if a else None
            self._set_chk(self.target2 is not None)
            self.gap2.setText(disp(a.get("gap", "0")) if a else "0")
            self.unit2.setText(unitctl.length_unit())
            self.face2.setCurrentIndex(max(0, self.face2.findData((a or {}).get("face") or "auto")))
            self.result.setText(result + (("\n" if result else "") + "Warning: " + warn if warn else ""))
            self._show()
        finally:
            self.busy = False

    def value(self):
        k = self.kind.currentData()
        if k in NEEDS_MEMBER and self.target is None:
            return {"kind": "auto"}
        if k in ("butt", "conform"):
            f_ = self.face.currentData()
            d = {"kind": k, "to": self.target, "face": None if f_ == "auto" else f_, "gap": store(self.gap.text()) or "0"}
            if self.chk.isChecked() and self.target2 is not None and self.target2 != self.target:         # Add member: the second member of this end
                f2 = self.face2.currentData()
                d["also"] = {"to": self.target2, "face": None if f2 == "auto" else f2, "gap": store(self.gap2.text()) or "0"}
            return d
        if k == "miter":
            d = {"kind": "miter", "with": self.target}
            others = [x for x in dict.fromkeys(self.others) if x != self.target]
            if others:
                d["others"] = others
            return d
        return {"kind": k}


class FlowLayout(QLayout):
    """Widgets side by side that wrap onto the next line when the row is full (the shape cards and families of the profile editor)."""

    def __init__(self, parent=None, hspace=6, vspace=6):
        super().__init__(parent)
        self._items = []
        self.hs, self.vs = hspace, vspace

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._lay(QRect(0, 0, w, 0), True)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._lay(r, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return s + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _lay(self, rect, test):
        m = self.contentsMargins()
        x, y = rect.x() + m.left(), rect.y() + m.top()
        right = rect.right() - m.right()
        lh = 0
        for it in self._items:
            if it.isEmpty():                                    # a hidden widget takes no room
                continue
            sz = it.sizeHint()
            if x + sz.width() > right + 1 and lh > 0:
                x, y, lh = rect.x() + m.left(), y + lh + self.vs, 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), sz))
            x += sz.width() + self.hs
            lh = max(lh, sz.height())
        return y + lh - rect.y() + m.bottom()


class RowCombo(QComboBox):
    """The profile drop-down of a row of the members list: the wheel does not change it while the list scrolls, and a press says which row it is in."""
    pressed = pyqtSignal()

    def wheelEvent(self, ev):
        ev.ignore()

    def mousePressEvent(self, ev):
        self.pressed.emit()
        super().mousePressEvent(ev)


STEPS = [("profiles", "Profiles", "Press a profile, then click lines on the sketch to give them that profile."),
         ("members", "Members", "Click a line on the sketch or a row here: each member has a profile, a position on its line and a turn."),
         ("joints", "Joints", "How each end of the selected member meets the others. Butt, Miter and Conform Connect ask you to click the member it meets.")]

SHORT_SHAPE = {"rect_tube": "Rect tube", "rounded_tube": "Rounded tube", "round_tube": "Round tube", "pipe": "Pipe", "round_bar": "Round bar", "rect_bar": "Rect bar", "flat_bar": "Flat bar",
               "angle": "Angle", "channel": "Channel", "ibeam": "I-beam", "tee": "Tee", "tslot_m": "T-slot", "tslot_i": "T-slot"}


def profile_text(pr):
    """A profile in one line of the list: its name, then its shape and size (the numbers in the current unit: 'Chord / Rect tube 50.8 x 50.8 x 3')."""
    shape = plib.shape_of(pr)
    what = SHORT_SHAPE.get(shape, plib.SHAPES[shape]["label"] if shape in plib.SHAPES else pr.get("kind", ""))
    params = pr.get("params") or {}
    nums = []
    for v in params.values():
        try:
            nums.append(udisp(tc.num(v)))
        except Exception:                                    # noqa: BLE001 - a formula that needs the sketch's names: shown as typed
            nums.append(disp(v))
    lib_size = (pr.get("lib") or {}).get("size")
    if 0 < len(nums) <= 3 or (0 < len(nums) <= 4 and not lib_size):
        size = " \u00d7 ".join(nums)
    else:
        size = lib_size or "custom size"
    return f"{pr['name']}  /  {what} {size}".rstrip()


class TrussTab(QWidget):
    KIND = "truss"

    @property
    def nav(self):
        """The mouse hook of the 3D view: the tabbed window's Flip zoom talks to it (None while there is no 3D view)."""
        v = getattr(self, "view_m", None)
        return getattr(v, "nav", None)

    @property
    def plotter(self):
        """The 3D view (the main window's Zoom to Fit, F, is enabled by it)."""
        return getattr(getattr(self, "view_m", None), "plotter", None)

    def zoom_fit(self, pos=None):
        """Zoom to Fit (F): the sketch when the mouse is over it, else the 3D view.  pos: a screen point to use in place of the mouse."""
        from PyQt6.QtGui import QCursor
        g = pos if pos is not None else QCursor.pos()
        if self.canvas.isVisible() and self.canvas.rect().contains(self.canvas.mapFromGlobal(g)):
            self.canvas.fit()
        else:
            self.view_m.zoom_fit()

    def __init__(self, host=None, path=None):
        super().__init__()
        self.host = host
        self.path = None
        self.p = tc.new_project("Truss")
        self.src = None
        self.config = None
        self.dirty = False
        self.sel_line = None
        self.sel_member = None
        self.brush = None                                        # the profile that is pressed: a click on a line gives that line this profile
        self.armed = None                                        # "start" / "end": that joint waits for a click on the member it meets
        self.built = None
        self.busy = False
        self.wb = None                                           # the Workbench block this tab belongs to (attach_workbench), None when the truss is opened on its own
        self.load_error = ""                                     # why a truss that was opened could not be read (it is made again from the wired sketch)
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 4)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.lbl_cfg = QLabel("Configuration")
        self.cfg = QComboBox()
        self.cfg.setToolTip("The sketch configuration that is built and shown")
        self.cfg.setMinimumWidth(110)
        self.cfg.currentIndexChanged.connect(self.config_changed)
        for w_ in (ui_kit.kind_chip("Truss", "#2f6fed"), self.lbl_cfg, self.cfg):
            bar.addWidget(w_)
        bar.addStretch(1)
        root.addLayout(bar)
        self.ribbon = ui_kit.StepRibbon()
        for i, (key, name, tip) in enumerate(STEPS, 1):
            self.ribbon.add(key, name, truss_icons.icon(key), tip, i)
        self.ribbon.picked.connect(self.step_clicked)
        root.addWidget(self.ribbon)
        self.empty = ui_kit.EmptyState("No sketch yet", "")
        self.stack = QStackedWidget()                        # the guidance while there is no sketch, the working view once there is one
        self.stack.addWidget(self.empty)
        root.addWidget(self.stack, 1)
        self.msg = ui_kit.StatusLine("")
        root.addWidget(self.msg)

        # the page of the step | the sketch over the 3D view (the divider between them moves)
        self.body = QSplitter(Qt.Orientation.Horizontal)
        self.pages = ui_kit.StepStack()
        self.pages.add_page("profiles", self.make_profiles_page())
        self.pages.add_page("members", self.make_members_page())
        self.pages.add_page("joints", self.make_joints_page())
        left = QScrollArea()                                     # a short window scrolls the page instead of squeezing it
        left.setWidgetResizable(True)
        left.setFrameShape(QFrame.Shape.NoFrame)
        left.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left.setWidget(self.pages)
        left.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
        left.setMinimumWidth(340)
        self.body.addWidget(left)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(4, 6, 4, 4)
        rl.setSpacing(4)
        self.banner = QLabel("")                                 # while a joint waits for the member it meets
        self.banner.setWordWrap(True)
        self.banner.setStyleSheet("background:#ffffff; border:1px solid #c27a00; border-radius:6px; color:#9c6914; font-weight:600; padding:5px 8px;")
        self.banner.hide()
        rl.addWidget(self.banner)
        self.view_split = QSplitter(Qt.Orientation.Vertical)     # the sketch over the 3D view; the divider keeps its place while the tab is open
        self.canvas = SketchCanvas()
        self.canvas.picked.connect(self.line_picked)
        self.canvas.toggled.connect(self.line_toggled)
        self.canvas.target.connect(self.line_target)
        self.view_m = View3D()
        self.view_split.addWidget(self.canvas)
        self.view_split.addWidget(self.view_m)
        self.view_split.setChildrenCollapsible(False)
        self.canvas.setMinimumHeight(80)
        self.view_m.setMinimumHeight(80)
        self.view_split.setStretchFactor(0, 1)
        self.view_split.setStretchFactor(1, 1)
        self.view_split.setSizes([360, 420])
        rl.addWidget(self.view_split, 1)
        self.body.addWidget(right)
        self.body.setStretchFactor(0, 0)
        self.body.setStretchFactor(1, 1)
        self.body.setSizes([410, 760])
        self.stack.addWidget(self.body)
        self.ribbon.select("profiles", emit=False)
        self.esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)       # puts the brush down / stops waiting for a click; on only while one of them is up
        self.esc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.esc.activated.connect(self.escape)
        self.esc.setEnabled(False)
        unitctl.on_change(self.units_changed)
        self.destroyed.connect(lambda *a: unitctl.off_change(self.units_changed))
        if path:
            self.open_path(path)
        self.refresh_all()
        self.update_empty()

    # ------------------------------------------------------------------ the pages of the steps
    @staticmethod
    def make_page(key, title, intro):
        """A StepPage whose content is added by the caller (add_to) in place of the kit's form."""
        i = [k for k, _n, _t in STEPS].index(key) + 1
        pg = ui_kit.StepPage(title, i, intro)
        pg.lay.removeWidget(pg.body)
        pg.body.deleteLater()
        return pg

    @staticmethod
    def add_to(pg, item):
        """Put a widget or a layout on a page, above its closing stretch."""
        at = pg.lay.count() - 1
        if isinstance(item, QLayout):
            pg.lay.insertLayout(at, item)
        else:
            pg.lay.insertWidget(at, item)

    def make_profiles_page(self):
        pg = self.make_page("profiles", *STEPS[0][1:])
        self.prof_list = QListWidget()                           # one row for each profile; the selected row is the pressed one (the brush)
        self.prof_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.prof_list.setIconSize(QSize(12, 12))
        self.prof_list.setToolTip("Click a profile to press it, then click lines on the sketch to give them this profile. Click it again (or press Esc) to put it down.")
        self.prof_list.itemClicked.connect(self.prof_row_clicked)
        self.add_to(pg, self.prof_list)
        self.btn_newprof = QPushButton("+ New profile")
        self.btn_newprof.setToolTip("Make a new profile and press it")
        self.btn_newprof.clicked.connect(lambda _=False: self.new_profile())
        self.add_to(pg, self.btn_newprof)
        self.prof_box = QWidget()                                # the pressed profile: its name, shape and sizes
        pl = QVBoxLayout(self.prof_box)
        pl.setContentsMargins(0, 8, 0, 6)
        self.prof_head = QLabel("")
        pl.addWidget(self.prof_head)
        self.prof = ProfileEditor()
        self.prof.changed.connect(self.profile_edited)
        pl.addWidget(self.prof)
        self.btn_delprof = QPushButton("Delete profile")
        self.btn_delprof.setToolTip("Remove this profile: the members that have it go back to having no profile")
        self.btn_delprof.clicked.connect(self.delete_profile)
        pl.addWidget(self.btn_delprof, 0, Qt.AlignmentFlag.AlignLeft)
        self.prof_box.hide()
        self.add_to(pg, self.prof_box)
        self.prof_key = None
        return pg

    def make_members_page(self):
        pg = self.make_page("members", *STEPS[1][1:])
        self.lbl_count = QLabel("")
        self.lbl_count.setStyleSheet(f"color:{ui_kit.MUTED}; font-size:11px;")
        self.add_to(pg, self.lbl_count)
        self.mtable = QTableWidget(0, 2)                         # a member and its profile, chosen right in the row
        self.mtable.setHorizontalHeaderLabels(["Member", "Profile"])
        self.mtable.verticalHeader().setVisible(False)
        self.mtable.verticalHeader().setDefaultSectionSize(30)
        self.mtable.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.mtable.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.mtable.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.mtable.horizontalHeader().setStretchLastSection(False)
        self.mtable.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.mtable.setColumnWidth(0, 96)
        self.mtable.setMinimumHeight(110)
        self.mtable.setMaximumHeight(300)
        self.mtable.currentCellChanged.connect(lambda r, c, pr, pc: self.member_row(r))
        self.add_to(pg, self.mtable)
        row = QHBoxLayout()
        self.btn_addm = QPushButton("Add member from line")
        self.btn_addm.clicked.connect(lambda: self.line_toggled(self.sel_line, add_only=True))
        row.addWidget(self.btn_addm)
        self.btn_remm = QPushButton("Remove member")
        self.btn_remm.clicked.connect(self.remove_member)
        row.addWidget(self.btn_remm)
        self.add_to(pg, row)
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color:#cbd3e0;")
        self.add_to(pg, sep)
        self.mem_head = QLabel("")
        self.add_to(pg, self.mem_head)
        self.no_member = ui_kit.note("No member selected. Click a line on the sketch or a row in the list.")
        self.add_to(pg, self.no_member)
        self.mname = QLineEdit()
        self.mname.editingFinished.connect(self.member_edited)
        self.mref = QComboBox()
        self.mref.addItem("Center", "center")
        self.mref.addItem("Right", "right")
        self.mref.addItem("Left", "left")
        self.mref.setToolTip("What the sketch line stands for, looking from the start of the line to its end: the centre of the member, or its right or left face. The member's body is placed from it.")
        self.mref.currentIndexChanged.connect(self.member_edited)
        self.moff = QLineEdit("0")
        self.moff.setToolTip(f"Move the member across its line, {unitctl.length_unit()} (positive = to the left)")
        self.moff.editingFinished.connect(self.member_edited)
        self.mroll = QLineEdit("0")
        self.mroll.setToolTip("Turn the profile about the member's axis, degrees")
        self.mroll.editingFinished.connect(self.member_edited)
        self.mcrimp = QCheckBox("Crimped ends")
        self.mcrimp.setToolTip("Flatten both ends of this round tube or pipe: each end lofts from the round into an oval over the crimp length, and is Conform Connect on the member it sits on (the loft is cut "
                               "where it meets that member, nothing is extruded beyond it). The flat lies across the plane of the sketch; Turn rolls it. Round tube and pipe profiles only.")
        self.mcrimp.toggled.connect(self.member_edited)
        self.crimp_edits = {}
        cf = QFormLayout()
        cf.setContentsMargins(18, 0, 0, 0)
        for k_, label_, tip_ in (("len", "Crimp length", "How long the loft from the round tube to the flat end is"),
                                 ("w", "End width", "Width of the flat end, across the plane of the sketch"),
                                 ("h", "End thickness", "Thickness of the flat end, out of the plane of the sketch")):
            e_ = QLineEdit()
            e_.setToolTip(f"{tip_}, {unitctl.length_unit()}. Empty = automatic (sized from the pipe's outside diameter).")
            e_.editingFinished.connect(self.member_edited)
            self.crimp_edits[k_] = e_
            cf.addRow(label_, e_)
        self.crimp_box = QWidget()
        self.crimp_box.setLayout(cf)
        self.crimp_box.hide()
        self.stock = QLabel("")
        self.stock.setWordWrap(True)
        f = QFormLayout()
        f.addRow("Name", self.mname)
        f.addRow("Line orientation", self.mref)
        f.addRow("Offset", self.moff)
        f.addRow("Turn", self.mroll)
        self.add_to(pg, f)
        self.add_to(pg, self.mcrimp)
        self.add_to(pg, self.crimp_box)
        self.add_to(pg, self.stock)
        return pg

    def make_joints_page(self):
        pg = self.make_page("joints", *STEPS[2][1:])
        self.joint_head = QLabel("")
        self.add_to(pg, self.joint_head)
        self.no_member_j = ui_kit.note("No member selected. Click a line on the sketch, or choose one on the Members step.")
        self.add_to(pg, self.no_member_j)
        self.end_ed = {"start": EndEditor("Start"), "end": EndEditor("End")}
        for e_, w_ in self.end_ed.items():
            w_.changed.connect(lambda e_=e_: self.end_edited(e_))
            w_.pick_requested.connect(lambda kind, e_=e_: self.start_arm(e_, kind))
            w_.pick_cancelled.connect(self.disarm)
            w_.fix_requested.connect(lambda e_=e_: self.fix_corner(e_))
            self.add_to(pg, w_)
        return pg

    def step_clicked(self, key):
        """A step of the ribbon was chosen: its page is shown.  A joint that waits for a click on a member stops waiting (its editor is on the Joints page)."""
        if key != "joints" and self.armed is not None:
            self.end_ed[self.armed].cancel_pick()
            self.disarm()
        self.pages.show_key(key)

    def step_marks(self):
        """{step: "check" (done) | "warn" (started, not finished, or it carries a warning) | "ask" (an error: a member that cannot be built) | None (nothing in it yet)} from the truss as it is now."""
        out = {"profiles": None, "members": None, "joints": None}
        if self.src is None:
            return out
        mems = self.p["members"]
        b = self.built
        out["profiles"] = "check" if self.p["profiles"] else ("warn" if mems else None)
        if mems:
            out["members"] = "warn" if any(tc.member_profile(self.p, m) is None for m in mems) else "check"
        if b is not None and b.members:
            out["joints"] = "ask" if b.errors else ("warn" if b.warnings else ("check" if not b.unprofiled else None))
        elif b is not None and b.errors:
            out["joints"] = "ask"
        return out

    def update_marks(self):
        marks = self.step_marks()
        mems = self.p["members"]
        k = sum(1 for m in mems if tc.member_profile(self.p, m) is not None)
        b = self.built
        said = "; ".join(dict.fromkeys(list((b.errors or {}).values()) + list((b.warnings or {}).values())))[:300] if b is not None else ""
        why = {"profiles": {"check": "done: the truss has profiles", "warn": "no profile has been made yet"},
               "members": {"check": "done: every member has a profile", "warn": f"{len(mems) - k} of {len(mems)} members have no profile"},
               "joints": {"check": "done: every member is built and its joints fit", "ask": said, "warn": said}}
        for key, _name, tip in STEPS:
            self.ribbon.set_mark(key, marks[key])
            txt = why[key].get(marks[key], "") if marks[key] else ""
            self.ribbon.button(key).setToolTip(tip + (f"\n{txt}" if txt else ""))

    def title(self):
        """The tab is named after the block in a Workbench project, else after the project (its folder without the extension), as the simulation and Visualize tabs are."""
        fn = getattr(self.wb, "title", None)
        t = fn() if callable(fn) else ""
        if t:
            return t
        if self.path:
            return os.path.splitext(os.path.basename(self.path.rstrip("/\\")))[0]
        return self.p.get("name") or "Truss"

    # ------------------------------------------------------------------ the file
    def is_dirty(self):
        return self.dirty

    def say(self, text):
        self.msg.setText(text)

    def touch(self):
        self.dirty = True

    def save_copy(self):
        """Save As in a Workbench block: a copy of the truss goes into a .truss folder the person picks; the block keeps its own truss and this tab stays on it."""
        start = os.path.join("", (self.p["name"] or "Truss") + ".truss")
        path, _ = QFileDialog.getSaveFileName(self, "Save a copy of the truss (a folder; the block stays as it is)", start, "Truss project (*.truss)")
        if not path:
            return False
        if not path.lower().endswith(".truss"):
            path += ".truss"
        tc.save(self.p, path)
        self.say(f"A copy of the truss was saved to {path}. The project keeps its own truss.")
        return True

    def save(self, as_new=False):
        if as_new and self.wb is not None:
            return self.save_copy()
        if self.load_error:                                     # the truss that was opened could not be read: the folder is not written over with an empty one
            self.say(f"This truss could not be opened, so nothing was saved over it ({self.load_error}).")
            return False
        path = self.path
        if as_new or not path:
            start = (self.path or self.p["name"] + ".truss")
            path, _ = QFileDialog.getSaveFileName(self, "Save truss project (a folder)", start, "Truss project (*.truss)")
            if not path:
                return False
            if not path.lower().endswith(".truss"):
                path += ".truss"
        tc.save(self.p, path)                                   # project.json and sketch.gpd (the one copy of the sketch)
        self.path = path
        self.dirty = False
        return True

    def open_path(self, path):
        """Open a truss folder.  A truss from an older Truss Generator is refused (tc.from_json says so): the tab stays empty and keeps the reason (load_error)."""
        folder = os.path.dirname(path) if path.lower().endswith("project.json") else path
        self.path = folder
        self.src = None
        self.sel_member = self.sel_line = None
        try:
            self.p = tc.load(folder)
        except (tc.TrussError, OSError, ValueError) as ex:
            self.load_error = str(ex)
            self.p = tc.new_project(os.path.splitext(os.path.basename(folder.rstrip("/\\")))[0] or "Truss")
            self.say(self.load_error)
            self.dirty = False
            return
        self.load_source()
        self.select_first()
        self.dirty = False

    # ------------------------------------------------------------------ the sketch
    def attach_workbench(self, hook):
        """The tab of a Truss Generator block in a Workbench project.  `hook` answers: take_text() -> the wired Part's document (JSON text) or None, title() -> the block's title.
        The truss is named after the block.  A block that has no sketch yet takes the first sketch of the Part wired into its Sketch cell, here, with nothing to press; a truss that
        has one is not read again until the Workbench's Update Project (nothing is re-read silently)."""
        self.wb = hook
        fn = getattr(hook, "title", None)
        t = fn() if callable(fn) else ""
        if t:
            self.p["name"] = t
        if not self.p.get("sketch"):
            try:
                text = hook.take_text()
                if text is not None:
                    self.refresh_from_wired(text)
            except Exception as ex:                              # noqa: BLE001
                self.say(f"The wired part could not be read: {ex}")
        self.update_empty()

    def refresh_from_wired(self, text):
        """The sketch is read from the Part wired into the block (a first sketch is taken when the truss has none): members, joints and profiles stay.  -> the report, or None."""
        try:
            rep = tc.take_sketch(self.p, text)
        except Exception as ex:                                # noqa: BLE001
            self.say(f"The sketch could not be taken from the wired part: {ex}")
            return None
        if self.path:
            tc.save(self.p, self.path)
            self.dirty = False
        else:
            self.touch()
        self.config = None if rep.get("first") else dict(rep.get("renamed_configs") or []).get(self.config, self.config)
        self.load_source()
        if rep.get("first") or not self.current_member():
            self.sel_member = self.sel_line = None
            self.select_first()
        self.refresh_all()
        if rep.get("first"):
            old = f" The truss that was here was made by an older Truss Generator and could not be opened ({self.load_error}); this one is new." if self.load_error else ""
            self.load_error = ""
            self.say(f"Sketch '{rep['name']}' taken from the wired part. Every line is a member: give each a profile and it appears in the 3D view." + old)
        else:
            self.say(self.refresh_report(rep))
        return rep

    @staticmethod
    def refresh_report(rep):
        bits = []
        if rep["new_configs"]:
            bits.append("new configurations: " + ", ".join(rep["new_configs"]))
        if rep.get("renamed_configs"):
            bits.append("renamed in the sketch: " + ", ".join(f"{a} to {b}" for a, b in rep["renamed_configs"]))
        if rep["gone_configs"]:
            bits.append("configurations no longer in the sketch: " + ", ".join(rep["gone_configs"]))
        if rep.get("new_members"):
            bits.append(f"{len(rep['new_members'])} new member{'s' if len(rep['new_members']) != 1 else ''} for new lines (no profile yet)")
        if rep["missing_lines"]:
            bits.append("members whose sketch line is gone (they stay in the list and show red): " + ", ".join(rep["missing_lines"]))
        return "Sketch refreshed" + (" \u2014 " + "; ".join(bits) if bits else " \u2014 nothing changed in its lines or configurations.")

    def load_source(self):
        s = self.p.get("sketch")
        self.src = None
        if s and s.get("doc"):
            try:
                self.src = tc.source_of(self.p)
            except Exception as ex:
                self.say(f"The sketch could not be read: {ex}")
        self.busy = True
        self.cfg.clear()
        if self.src:
            for c in self.src.configs():
                self.cfg.addItem(c)
            i = self.cfg.findText(self.config or self.src.active())
            self.cfg.setCurrentIndex(max(0, i))
            self.config = self.cfg.currentText()
        self.busy = False
        self.update_empty()

    def update_empty(self):
        """The guidance page while the truss has no sketch; the working view once it has one."""
        have = bool(self.p.get("sketch")) or self.src is not None
        self.stack.setCurrentWidget(self.body if have else self.empty)
        self.ribbon.setVisible(have)
        if self.wb is not None:
            self.empty.set_text("No sketch yet", "The sketch comes from the Part wired into this block's Sketch cell. Wire a Part that has a sketch into it, then open this block again (or update the project).")
        else:
            self.empty.set_text("No sketch yet", "A truss takes its sketch from the Part wired into the Sketch cell of a Truss Generator block in the Workbench.")
        for w_ in (self.lbl_cfg, self.cfg):
            w_.setVisible(self.cfg.count() > 1)              # one configuration: nothing to choose, so it is not shown

    def config_changed(self, *a):
        if self.busy or not self.src:
            return
        self.config = self.cfg.currentText()
        self.refresh_all()

    # ------------------------------------------------------------------ building
    def lines(self):
        try:
            return self.src.lines(self.config) if self.src else {}
        except Exception as ex:
            self.say(f"Sketch: {ex}")
            return {}

    def rebuild(self):
        self.built = tc.Built(self.p, self.src, self.config, cache=getattr(self, "_build_cache", None)) if self.src and self.config else None
        self._build_cache = self.built.cache_out if self.built else None
        if self.built and self.built.errors:
            self.say("; ".join(f"{k}: {v}" for k, v in self.built.errors.items()))
        else:
            self.say("")
        m = self.current_member()
        if m:
            was, self.busy = self.busy, True
            try:
                self.show_joints(m)
            finally:
                self.busy = was
        self.mark_errors()
        self.refresh_preview()
        self.update_marks()

    def refresh_all(self):
        self.sync_profiles()
        self.refresh_table()
        self.refresh_canvas()
        self.load_member()
        self.load_profile_panel()
        self.rebuild()

    def refresh_canvas(self):
        shown = self.lines()
        mem = {m["line"]: m for m in self.p["members"] if m["line"] in shown}
        colors = {m["line"]: c for m in mem.values() for c in [profile_color(self.p, m.get("profile"))] if c}
        self.canvas.set_data(shown, mem, self.sel_line if self.sel_line in shown else None, colors)
        self.btn_addm.setEnabled(self.sel_line is not None and self.sel_line not in {m["line"] for m in self.p["members"]})
        self.btn_remm.setEnabled(self.current_member() is not None)

    COMBO_NONE, COMBO_NEW = "Choose profile...", "New profile..."

    def refresh_table(self):
        """The members list: a member and its profile, the rows updated where they stand (a drop-down is not deleted while it is being used)."""
        mems = self.p["members"]
        t = self.mtable
        self.busy = True
        try:
            if t.rowCount() != len(mems) or any(t.item(i, 0) is None or t.item(i, 0).data(Qt.ItemDataRole.UserRole) != m["id"] for i, m in enumerate(mems)):
                t.setRowCount(0)
                for m in mems:
                    r = t.rowCount()
                    t.insertRow(r)
                    it = QTableWidgetItem(m["id"])
                    it.setData(Qt.ItemDataRole.UserRole, m["id"])
                    t.setItem(r, 0, it)
                    cb = RowCombo()
                    cb._key = None
                    cb.pressed.connect(lambda mid=m["id"]: self.select_member(mid) if self.sel_member != mid else None)
                    cb.activated.connect(lambda i, mid=m["id"], cb=cb: self.row_profile(mid, cb.itemData(i)))
                    t.setCellWidget(r, 1, cb)
            for i, m in enumerate(mems):
                it = t.item(i, 0)
                it.setText(m["id"])
                it.setIcon(swatch(profile_color(self.p, m.get("profile"))))
                self._fill_combo(t.cellWidget(i, 1), m)
                if m["id"] == self.sel_member:
                    t.setCurrentCell(i, 0)
            if self.sel_member is None:
                t.clearSelection()
                t.setCurrentCell(-1, -1)
        finally:
            self.busy = False
        self.update_count()

    def _fill_combo(self, cb, m):
        profs = self.p["profiles"]
        key = tuple((pr["id"], pr["name"], pr.get("color", 0)) for pr in profs)
        if cb._key != key:                                   # the profiles changed: the items are made again (never from inside this drop-down's own signal)
            cb.blockSignals(True)
            cb.clear()
            cb.addItem(self.COMBO_NONE, None)
            for pr in profs:
                cb.addItem(swatch(profile_color(self.p, pr["id"])), pr["name"], pr["id"])
            cb.addItem(self.COMBO_NEW, "__new__")
            cb.blockSignals(False)
            cb._key = key
        cb.blockSignals(True)
        cb.setCurrentIndex(max(0, cb.findData(m.get("profile"))) if m.get("profile") else 0)
        cb.blockSignals(False)

    def update_count(self):
        mems = self.p["members"]
        k = sum(1 for m in mems if tc.member_profile(self.p, m) is not None)
        self.lbl_count.setText(f"{k} of {len(mems)} have a profile" if mems and k < len(mems) else "")
        self.lbl_count.setVisible(bool(self.lbl_count.text()))

    def mark_errors(self):
        """Members that could not be built are red in the list (and left out of the view); a warning is orange."""
        from PyQt6.QtGui import QBrush
        bad = self.built.errors if self.built else {}
        for i, m in enumerate(self.p["members"]):
            it = self.mtable.item(i, 0)
            if it is not None:
                warn = self.built.warnings.get(m["id"], "") if self.built else ""
                it.setForeground(QBrush(QColor("#be362e")) if m["id"] in bad else QBrush(QColor("#d9480f")) if warn else QBrush())
                it.setToolTip(bad.get(m["id"], "") or warn)

    def current_member(self):
        return tc.member(self.p, self.sel_member) if self.sel_member else None

    SELECTED, OTHERS = (0.20, 0.45, 0.90), (0.74, 0.78, 0.86)

    def refresh_preview(self):
        """The whole truss of this configuration, each member placed from the sketch; the selected one is highlighted."""
        b = self.built
        if not b or not b.members:
            self.view_m.show_shapes([])
            self._fitkey = None
            return
        sel = self.sel_member
        items = []
        for mid in b.members:
            try:
                items.append((b.placed(mid), self.SELECTED if mid == sel else self.OTHERS, 1.0, b.shape_key(mid)))
            except Exception:
                pass
        key = (self.config, tuple(b.members))
        self.view_m.show_shapes(items, fit=key != getattr(self, "_fitkey", None), overlays=self.sketch_overlays() + self.joint_overlays())          # the camera stays where you put it while you edit
        self._fitkey = key

    def sketch_overlays(self):
        """Dotted lines on the members where their sketch lines are, with a green dot at each start and a red dot at each end."""
        out = []
        if not self.built:
            return out
        for mid, mb in self.built.members.items():
            g = mb.g
            lift = tc._mul(g.up, g.h / 2 + 0.5)               # a little above the member's face that looks out of its sketch
            p0, p1 = (tc._add(q, lift) for q in tc._ends(g.line))
            d = max(g.line["length"] / 70.0, 8.0)
            r = max(g.hy * 0.14, 3.0)
            out.append({"kind": "dash", "p0": p0, "p1": p1, "dash": d, "gap": d * 0.7, "color": (0.80, 0.10, 0.10)})
            out.append({"kind": "dot", "pt": p0, "r": r, "color": (0.18, 0.62, 0.27)})
            out.append({"kind": "dot", "pt": p1, "r": r, "color": (0.80, 0.10, 0.10)})
        return out

    def joint_overlays(self):
        """The faces the selected member's Butt / Conform joints sit on, drawn on the members: orange when they work, red when the joint could not be built."""
        out = []
        if not self.built or not self.sel_member:
            return out
        try:
            for shape, ok in self.built.joint_highlights(self.sel_member):
                out.append({"kind": "face", "shape": shape, "color": (1.0, 0.55, 0.0) if ok else (0.85, 0.10, 0.10)})
        except Exception:
            pass
        return out

    def units_changed(self, *a):
        """File > Units was flipped: what is shown is converted, what is stored (mm) is not."""
        try:
            self.load_member()
            self.load_profile_panel(force=True)
        except RuntimeError:                                  # the window is already gone
            pass

    # ------------------------------------------------------------------ members
    def select_first(self):
        if self.p["members"]:
            m = self.p["members"][0]
            self.sel_member, self.sel_line = m["id"], m["line"]

    def select_member(self, mid):
        m = tc.member(self.p, mid)
        if m is None:
            return
        self.sel_member, self.sel_line = m["id"], m["line"]
        self.refresh_table()
        self.refresh_canvas()
        self.load_member()
        self.refresh_preview()

    def member_of_line(self, lid):
        return next((m for m in self.p["members"] if m["line"] == lid), None)

    def line_picked(self, lid):
        mem = self.member_of_line(lid)
        if self.brush is not None and tc.profile_by_id(self.p, self.brush) is not None:      # a profile is pressed: the line gets it
            if mem is None:
                mem = tc.add_member(self.p, lid)
            if mem.get("profile") != self.brush:
                mem["profile"] = self.brush
                self.touch()
        self.sel_line = lid
        self.sel_member = mem["id"] if mem else None
        self.refresh_all()

    def line_toggled(self, lid, add_only=False):
        if lid is None:
            return
        mem = self.member_of_line(lid)
        if mem is None:
            mem = tc.add_member(self.p, lid)
            self.touch()
        self.sel_member, self.sel_line = mem["id"], lid
        self.refresh_all()

    def line_target(self, lid):
        """While a joint waits for its member: the click on the sketch names it."""
        if self.armed is None:
            return
        mem = self.member_of_line(lid)
        if mem is None:
            return self.say("That line is not a member. Click a member.")
        self.target_member(mem)

    def target_member(self, mem):
        """The member a waiting joint meets: clicked on the sketch, in the member list or in the 3D view."""
        end = self.armed
        if end is None:
            return
        m = self.current_member()
        if m is not None and mem["id"] == m["id"]:
            return self.say("That is this member itself. Click another member.")
        ed = self.end_ed[end]
        if ed.armed2 and mem["id"] == ed.target:                       # the second member has to be another one than the first
            return self.say(f"{mem['id']} is the member this end already sits on. Click a different one to add.")
        if ed.armed and not ed.armed2 and ed.chk.isChecked() and mem["id"] == ed.target2:
            return self.say(f"{mem['id']} is the added member of this end. Click a different one.")
        if ed.armed3 and (mem["id"] == ed.target or mem["id"] in ed.others):
            return self.say(f"{mem['id']} is already in this miter. Click a different member.")
        if ed.armed and not ed.armed3 and ed.kind.currentData() == "miter" and mem["id"] in ed.others:
            return self.say(f"{mem['id']} is already in this miter. Click a different member.")
        ed.set_target(mem["id"])

    def pick_3d(self, pt):
        """A click on the truss in the 3D view while a joint waits for its member: the member whose body the point is nearest to."""
        b = self.built
        if self.armed is None or not b:
            return
        best, bd = None, None
        for mid, mb in b.members.items():
            g = mb.g
            a, c = np.array(g.point(0.0)), np.array(g.point(g.L0))
            q = np.array(pt, float)
            ab = c - a
            tt = 0.0 if float(ab @ ab) < 1e-12 else min(1.0, max(0.0, float((q - a) @ ab) / float(ab @ ab)))
            d = float(np.linalg.norm(q - (a + ab * tt))) - max(g.w, g.h) / 2.0
            if bd is None or d < bd:
                best, bd = mid, d
        mem = tc.member(self.p, best) if best is not None and bd is not None and bd < 12.0 else None
        if mem is None:
            self.say("That click is not on a member. Click a member.")
            self.view_m.enable_pick(self.pick_3d)
            return
        self.target_member(mem)

    def remove_member(self):
        m = self.current_member()
        if m:
            tc.remove_member(self.p, m["id"])
            self.sel_member = None
            self.touch()
            self.refresh_all()

    def member_row(self, row):
        if self.busy or row < 0 or row >= len(self.p["members"]):
            return
        m = self.p["members"][row]
        if self.armed is not None:                           # a joint waits for its member: the row names it
            if m["id"] != self.sel_member or self.end_ed[self.armed].armed3:
                return self.target_member(m)
            return
        if m["id"] != self.sel_member:
            self.select_member(m["id"])

    def row_profile(self, mid, data):
        """The drop-down of a row: that member's profile (or a new one)."""
        m = tc.member(self.p, mid)
        if m is None:
            return
        self.sel_member, self.sel_line = mid, m["line"]
        if data == "__new__":
            pr = tc.add_profile(self.p)
            m["profile"] = pr["id"]
            self.touch()
            self.set_brush(pr["id"])
            QTimer.singleShot(0, self.refresh_all)           # the items of the drop-down are made again, after this signal is done
            return
        m["profile"] = data if data and tc.profile_by_id(self.p, data) else None
        self.touch()
        self.refresh_all()

    def load_member(self):
        m = self.current_member()
        if self.armed is not None:
            self.disarm()
        self.busy = True
        try:
            for w_ in (self.mname, self.mref, self.moff, self.mroll, *self.end_ed.values()):
                w_.setEnabled(m is not None)
            self.no_member.setVisible(m is None)
            self.no_member_j.setVisible(m is None)
            self.mem_head.setVisible(m is not None)
            self.joint_head.setVisible(m is not None)
            if not m:
                self.mname.setText("")
                self.stock.setText("")
                self.load_crimp(None)
                for w_ in self.end_ed.values():
                    w_.load(None)
                return
            self.mem_head.setText(f"<b style='font-size:14px;'>{m['id']}</b>")
            self.joint_head.setText(f"<b style='font-size:14px;'>{m['id']}</b>  {m['name']}")
            self.mname.setText(m["name"])
            self.mref.setCurrentIndex(max(0, self.mref.findData(m.get("ref", "center"))))
            self.moff.setText(disp(m.get("offset", "0")))
            self.mroll.setText(str(m.get("roll", 0)))
            self.load_crimp(m)
            self.show_joints(m)
        finally:
            self.busy = False

    def load_crimp(self, m):
        """The Crimped ends check box and its sizes for member m (None: no member)."""
        c = (m or {}).get("crimp") or {}
        on = bool(c.get("on"))
        auto = None
        if m is not None:
            try:
                auto = tc.crimp_auto(self.p, m, self.src.names(self.config) if self.src else {})
            except Exception:                                    # noqa: BLE001 - a name that is not known (yet): no automatic sizes to show
                auto = None
        was, self.busy = self.busy, True
        try:
            self.mcrimp.setChecked(on)
            self.mcrimp.setEnabled(m is not None and (auto is not None or on))           # round tube and pipe only; a member that has it on can always switch it off
            self.crimp_box.setVisible(on)
            for k, e_ in self.crimp_edits.items():
                e_.setText(disp(c.get(k, "")) if str(c.get(k, "")).strip() else "")
                e_.setPlaceholderText(f"automatic ({udisp(auto[k])})" if auto else "automatic")
        finally:
            self.busy = was

    def joint_texts(self, m, end):
        """(what Automatic / No Cut came to in a few words, the sentence for a joint that names its member, the warning) for this end of member m in the current configuration."""
        b = self.built
        mid = m["id"]
        j = m["ends"].get(end) or {"kind": "auto"}
        simple = j["kind"] in ("auto", "free")
        if b is None or mid in b.unprofiled:
            return ("set once this member has a profile" if simple else ""), "", ""
        r = (b.resolved.get(mid) or {}).get(end)
        if not r:
            return "", "", ""
        wait = (b.waiting.get(mid) or {}).get(end)
        mb = b.members.get(mid)
        info = mb.info[end] if mb else {}
        tgt = r.get("to") or r.get("with")
        warn = b.warnings.get(mid) or ""
        angle = f", cut at {info['angle']}° from the end face" if info.get("angle") and r["kind"] in ("butt", "miter") else ""
        face = f"the {info['face']} face" if info.get("face") else "the nearest face"
        also = info.get("also") or {}
        a_to = (m["ends"].get(end) or {}).get("also", {}).get("to")             # the second member (Add member), if this end has one
        if also and r["kind"] in ("butt", "conform"):
            face2 = f"the {also['face']} face" if also.get("face") else "the nearest face"
            if r["kind"] == "butt":
                a1, a2 = info.get("angle"), also.get("angle")
                cut = f", cut at {a1}° and {a2}° from the end face" if a1 is not None and a2 is not None else ""
                return f"butt on {tgt} + {also['to']}", f"This end butts on {face} of {tgt} and on {face2} of {also['to']} (flat cuts){cut}.", warn
            return f"conform on {tgt} + {also['to']}", f"This end is shaped to fit {face} of {tgt} and {face2} of {also['to']}.", warn
        if r["kind"] == "free":
            brief = f"no cut yet: {wait} has no profile" if wait else "square end"
            result = f"This end is waiting for {wait} to get a profile; it is square until then." if wait and not simple else ""
        elif r["kind"] == "butt":
            brief, result = f"butt on {tgt}", f"This end butts on {face} of {tgt} (flat cut){angle}."
            if wait and a_to:
                result += f"\nIt will also sit on {a_to} once that has a profile."
        elif r["kind"] == "conform":
            brief, result = f"conform on {tgt}", f"This end is shaped to fit {face} of {tgt}."
            if info.get("crimp"):
                brief, result = brief + ", crimped", f"This end is crimped flat and shaped to fit {face} of {tgt}: the loft is cut where it meets {tgt}."
            if wait and a_to:
                result += f"\nIt will also sit on {a_to} once that has a profile."
        elif info.get("group"):
            ids = ", ".join(info["group"])
            degs = " / ".join(f"{a:g}°" for a in info.get("angles") or [])
            bev = (", bevels " + " / ".join(f"{a:g}°" for a in info["bevels"])) if info.get("bevels") else ""
            brief = f"miter with {ids}"
            result = f"This end is mitred with {ids}: it is cut by one plane between it and each of them, at {degs}{bev}. Every member of the corner is cut the same way."
        else:
            bev = f", bevel {info['bevel']:g}°" if info.get("bevel") else ""
            brief, result = f"miter with {tgt}", f"This end and {tgt} are cut at the bisector{angle}{bev}."
        return brief, ("" if simple else result), warn

    def show_joints(self, m):
        for e_, w_ in self.end_ed.items():
            brief, result, warn = self.joint_texts(m, e_)
            w_.load(m["ends"].get(e_), brief, result, warn)
            w_.set_fix(self.can_square(m["id"], e_))
        mb = self.built.members.get(m["id"]) if self.built else None
        err = self.built.errors.get(m["id"], "") if self.built else ""
        self.stock.setStyleSheet(f"color:{'#be362e' if err else ui_kit.MUTED};")
        self.stock.setText(f"Length  {unitctl.length_text(mb.length, 6)}" if mb else err)

    def can_square(self, mid, end):
        """True when this end is a miter whose cut faces do not line up and the sections can be turned to make them (members of one plane)."""
        b = self.built
        if not b or not b.fit or (mid, end) not in b.groups:
            return False
        if not any(v is not None and v < 99.0 for (a, c), v in b.fit.items() if mid in (a, c)):
            return False
        try:
            return b.corner_rolls(mid, end) is not None
        except Exception:                                    # noqa: BLE001
            return False

    def fix_corner(self, end):
        """Square the sections to the corner: turn every member of the miter about its axis so its cut faces fit the others."""
        m = self.current_member()
        if m is None or not self.built:
            return
        rolls = self.built.corner_rolls(m["id"], end)
        if not rolls:
            return self.say("The members of this corner do not lie in one plane, so there is no turn that squares them all.")
        for mid, r in rolls.items():
            tc.member(self.p, mid)["roll"] = r
        self.touch()
        self.refresh_all()
        self.say("Turned " + ", ".join(f"{mid} to {r:g}°" for mid, r in rolls.items()) + " so that the cut faces of the corner fit.")

    def member_edited(self):
        m = self.current_member()
        if not m or self.busy:
            return
        m["name"] = self.mname.text().strip() or m["name"]
        m["ref"] = self.mref.currentData()
        m["offset"] = store(self.moff.text()) or "0"
        try:
            m["roll"] = float(self.mroll.text() or 0)
        except ValueError:
            m["roll"] = 0.0
        sizes = {k: store(e_.text()) for k, e_ in self.crimp_edits.items()}
        if self.mcrimp.isChecked() or any(sizes.values()):               # switched off keeps the sizes that were typed, for when it is switched on again
            m["crimp"] = {"on": self.mcrimp.isChecked(), **sizes}
        else:
            m.pop("crimp", None)
        self.crimp_box.setVisible(self.mcrimp.isChecked())
        self.touch()
        self.refresh_all()

    def end_edited(self, end):
        m = self.current_member()
        if not m or self.busy:
            return
        j = self.end_ed[end].value()
        m["ends"][end] = j
        other = j.get("with")
        if j["kind"] == "miter" and other:                  # a miter is a pair: the other member's end that meets this one miters back
            om = tc.member(self.p, other)
            if om and self.built:
                for oe in ("start", "end"):
                    r = (self.built.resolved.get(other) or {}).get(oe) or {}
                    if r.get("kind") in ("miter", "butt", "conform", "free") and r.get("auto") and (r.get("with") == m["id"] or r.get("to") == m["id"]):
                        om["ends"][oe] = {"kind": "miter", "with": m["id"]}
        self.touch()
        self.refresh_all()

    # ------------------------------------------------------------------ the joint waits for a click on the sketch
    def start_arm(self, end, kind):
        """A joint that names a member was chosen without one: the sketch waits for a click on it (this overrides a pressed profile until it is done)."""
        other = "end" if end == "start" else "start"
        self.end_ed[other].cancel_pick()
        self.armed = end
        name = {"butt": "Butt Connect", "miter": "Miter Connect", "conform": "Conform Connect"}.get(kind, "joint")
        m = self.current_member()
        who = m["id"] if m else "This member"
        if kind == "also":
            self.banner.setText(f"{who}: click the second member this end also sits on (Add member). Esc cancels.")
        elif kind == "other":
            self.banner.setText(f"{who}: click one more member of this corner (Add member). Esc cancels.")
        else:
            self.banner.setText(f"{who}: click the member its {end} end meets ({name}). Esc cancels.")
        self.banner.show()
        self.canvas.set_mode(armed=True, brush=self.brush is not None)
        self.esc.setEnabled(True)
        self.view_m.enable_pick(self.pick_3d)

    def disarm(self):
        self.armed = None
        self.view_m.disable_pick()
        self.banner.hide()
        self.canvas.set_mode(armed=False, brush=self.brush is not None)
        self.esc.setEnabled(self.brush is not None)

    def escape(self):
        """Esc: stop waiting for a click on a member, else put the pressed profile down."""
        if self.armed is not None:
            self.end_ed[self.armed].cancel_pick()
            self.disarm()
        elif self.brush is not None:
            self.set_brush(None)

    # ------------------------------------------------------------------ profiles
    def sync_profiles(self):
        """The list of profiles on the Profiles page: one row for each (its colour, name, shape and size); the selected row is the pressed profile (the brush)."""
        profs = self.p["profiles"]
        key = tuple((pr["id"], pr["name"], pr.get("color", 0), json.dumps(pr.get("params"), sort_keys=True, default=str), json.dumps(pr.get("lib"), sort_keys=True, default=str)) for pr in profs)
        lst = self.prof_list
        lst.blockSignals(True)
        try:
            if key != self.prof_key:
                lst.clear()
                for pr in profs:
                    it = QListWidgetItem(swatch(profile_color(self.p, pr["id"])), profile_text(pr))
                    it.setData(Qt.ItemDataRole.UserRole, pr["id"])
                    lst.addItem(it)
                self.prof_key = key
            lst.clearSelection()
            lst.setCurrentRow(-1)
            for r in range(lst.count()):
                if lst.item(r).data(Qt.ItemDataRole.UserRole) == self.brush:
                    lst.setCurrentRow(r)
                    lst.item(r).setSelected(True)
        finally:
            lst.blockSignals(False)
        lst.setVisible(bool(profs))
        row_h = max(lst.sizeHintForRow(0), 20) if lst.count() else 20                  # as tall as its rows (six at most, then it scrolls)
        lst.setFixedHeight(min(lst.count(), 6) * row_h + 2 * lst.frameWidth() + 4)

    def prof_row_clicked(self, item):
        """A row of the list was clicked: that profile is pressed; the pressed one, clicked again, is put down."""
        pid = item.data(Qt.ItemDataRole.UserRole)
        self.set_brush(None if self.brush == pid else pid)

    def new_profile(self):
        pr = tc.add_profile(self.p)
        self.touch()
        self.set_brush(pr["id"])
        self.refresh_all()
        self.prof.name.setFocus()
        self.prof.name.selectAll()

    def set_brush(self, pid):
        """Press a profile (the brush) or put it down (None)."""
        if pid is not None and tc.profile_by_id(self.p, pid) is None:
            pid = None
        self.brush = pid
        self.canvas.set_mode(armed=self.armed is not None, brush=pid is not None)
        self.sync_profiles()
        self.esc.setEnabled(pid is not None or self.armed is not None)
        self.load_profile_panel()

    def load_profile_panel(self, force=False):
        """The pressed profile's name, shape and sizes under the list (hidden while no profile is pressed)."""
        pr = tc.profile_by_id(self.p, self.brush) if self.brush is not None else None
        if pr is None:
            self.brush = None
            self.prof_box.hide()
            self._loaded_prof = None
            return
        self.prof_head.setText(f"<b style='font-size:14px;'>{pr['name']}</b>")
        if force or getattr(self, "_loaded_prof", None) != pr["id"]:
            self.prof.load(pr)
            self._loaded_prof = pr["id"]
        self.prof_box.show()

    def profile_edited(self):
        """A name, shape or size of the pressed profile changed: the members that have it are built again."""
        if self.busy or self.brush is None:
            return
        pr = tc.profile_by_id(self.p, self.brush)
        if pr is None:
            return
        v = self.prof.value()
        pr["name"] = v["name"] or pr["name"]
        pr["kind"], pr["params"], pr["lib"] = v["kind"], v["params"], v["lib"]
        self.touch()
        self.prof_head.setText(f"<b style='font-size:14px;'>{pr['name']}</b>")
        self.sync_profiles()
        self.refresh_table()
        self.rebuild()

    def delete_profile(self):
        pr = tc.profile_by_id(self.p, self.brush) if self.brush is not None else None
        if pr is None:
            return
        using = [m["id"] for m in self.p["members"] if m.get("profile") == pr["id"]]
        if using and QMessageBox.question(self, "Delete profile", f"{pr['name']} is used by {', '.join(using)}. They go back to having no profile.\n\nDelete it?",
                                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        tc.remove_profile(self.p, pr["id"])
        self.brush = None
        self.touch()
        self.canvas.set_mode(armed=self.armed is not None, brush=False)
        self.esc.setEnabled(self.armed is not None)
        self.refresh_all()


def make_tab(host=None, path=None):
    p = path if path and (path.lower().endswith(".truss") or path.lower().endswith("project.json") or os.path.isfile(os.path.join(path, "project.json"))) else None
    return TrussTab(host, p)
