"""lidar_fix_dialog.py - the window in which the LiDAR dots of a picture are corrected by hand (TRN-17).

The pictures a trained network was furthest off on, on the training side and on the held-out side, are listed worst first (from the run's frame_errors.json; without a run, every picture in
order).  A picture is shown with its dots exactly as the Trainer takes them (done again with the chosen calibration where the settings say so, never anything else), and a group of them can be
selected (box or lasso), moved, stretched, turned, bent around a point, or deleted, with undo and redo.  Only the places of the dots and their deletion are edited: a dot keeps the distance the
LiDAR measured.  Confirm image keeps the picture's corrections in the project (lidar_fix.FixStore): the run's own copy of the frames gets them, on the side the picture is on, and the
Annotator's files are never touched.  Nothing here knows about a model: the dots are judged by the photo.

The dots are drawn by stamping them into an image with numpy (a picture can have tens of thousands, and a drag redraws them all), so the picture of them is exact to the pixel and can be tested.
"""
import math
import os
import sys

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSizePolicy, QSpinBox, QVBoxLayout, QWidget,
                             QButtonGroup, QSplitter)

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import lidar_data as ld  # noqa: E402
import lidar_fix as lf  # noqa: E402
import lidar_view as lv  # noqa: E402
import ui_kit  # noqa: E402
from lidar_view_dialog import LegendBar, SIDE_TEXT, qimage_of  # noqa: E402

TOOLS = (("select", "Select", "Drag a box over the dots to select them. Shift adds to the selection, Ctrl takes from it. A click selects the nearest dot; a click on nothing selects none."),
         ("lasso", "Lasso", "Draw round the dots to select them, as a free shape. Shift adds to the selection, Ctrl takes from it."),
         ("point", "Move points", "Move one dot, or the few you picked: drag a dot to move it (a dot that is not selected is picked up alone; a selected one takes every selected dot with it). "
                                  "A drag that starts on nothing draws a box that selects the dots in it, so you can pick a few and then drag one. The arrow keys move the selected dots one pixel (Shift: five)."),
         ("group", "Move group", "Move many dots at once with a free-form shape: draw round them (the dots inside are selected and the shape stays on the picture), then drag from inside the shape to move them all "
                                 "together. Drawing again outside the shape starts a new group; Shift adds to it."),
         ("stretch", "Stretch", "A box with handles is drawn round the selected dots: drag a corner or a side to stretch them, the round handle above to turn them, the inside to move them. "
                                "Shift on a corner keeps the shape."),
         ("bend", "Bend", "Drag from a point: the dots near it follow the drag, the nearer the more, none beyond the reach. With dots selected only they bend; with none selected every dot can."))
HINTS = {"select": "Drag a box round the dots to select them (Shift adds, Ctrl takes away).", "lasso": "Draw round the dots to select them (Shift adds, Ctrl takes away).",
         "point": "Drag a dot to move it, or any selected dot to move all the selected ones; drag on nothing to select by a box.",
         "group": "Draw a free shape round many dots, then drag from inside it to move them all together.",
         "stretch": "Drag a handle of the box to stretch the selected dots, the round one to turn them.",
         "bend": "Drag from a point to pull the dots around it."}
HIT_PX = 8.0                                                           # how near (screen pixels) the pointer must be to a dot to take it
HANDLE = 4.0                                                           # half the size of a handle of the stretch box, in screen pixels
PAD = 6.0                                                              # the stretch box lies this far outside the dots
MIN_ZOOM, MAX_ZOOM = 1.0, 40.0
MAX_ROWS = 20000


# ---------------------------------------------------------------- the dots as a picture (numpy only)
def _disk(r):
    k = int(math.ceil(r))
    yy, xx = np.mgrid[-k:k + 1, -k:k + 1]
    m = xx * xx + yy * yy <= r * r + 0.01
    return yy[m], xx[m]


def stamp(buf, px, py, rgba, r):
    """Puts a round dot of radius r (screen pixels) at each (px, py) of buf ((h, w, 4) uint8).  rgba = one colour (4,) or one for each dot (n, 4)."""
    h, w = buf.shape[:2]
    rgba = np.asarray(rgba, np.uint8)
    for dy, dx in zip(*_disk(r)):
        x, y = px + dx, py + dy
        ok = (x >= 0) & (x < w) & (y >= 0) & (y < h)
        buf[y[ok], x[ok]] = rgba[ok] if rgba.ndim == 2 else rgba


def hex_rgba(h, a=255):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)] + [a], np.uint8)


def dot_image(w, h, x, y, selected, fill, radius, ring=None, halo=None, ink=None):
    """The dots as an RGBA image (premultiplied: they are opaque) of w x h screen pixels.  x, y = their places on the screen, selected = which are selected, fill = the colour of each ((n, 4))
    or of all, radius = of the coloured middle.  Every dot has a ring of ink round it; a selected one a ring of the accent colour and a white halo, and is drawn over the others."""
    buf = np.zeros((int(h), int(w), 4), np.uint8)
    ring = hex_rgba(ui_kit.ACCENT) if ring is None else ring
    ink = hex_rgba(ui_kit.INK) if ink is None else ink
    halo = np.array([255, 255, 255, 255], np.uint8) if halo is None else halo
    px, py = np.rint(x).astype(np.int64), np.rint(y).astype(np.int64)
    fill = np.asarray(fill, np.uint8)
    for sel in (False, True):
        m = selected == sel
        if not m.any():
            continue
        ax, ay = px[m], py[m]
        f = fill[m] if fill.ndim == 2 else fill
        if sel:
            stamp(buf, ax, ay, halo, radius + 2)
            stamp(buf, ax, ay, ring, radius + 1)
        else:
            stamp(buf, ax, ay, ink, radius + 1)
        stamp(buf, ax, ay, f, radius)
    return buf


def image_of_rgba(buf):
    """A QImage that owns its pixels from the (h, w, 4) array dot_image makes."""
    a = np.ascontiguousarray(buf)
    return QImage(a.data, a.shape[1], a.shape[0], 4 * a.shape[1], QImage.Format.Format_RGBA8888_Premultiplied).copy()


# ---------------------------------------------------------------- the canvas
class FixCanvas(QWidget):
    """The picture with its dots, in a view that zooms and pans, and the tools that act on the selected dots of an EditState."""
    edited = pyqtSignal()                                              # a step of the history was made (a drag ended, a delete, undo, redo, a nudge)
    selection_changed = pyqtSignal()
    hovered = pyqtSignal(float, float)                                 # the place under the pointer in dot coordinates; (-1, -1) when it is off the picture
    said = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(420, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.image, self.W, self.H, self.state = None, 0, 0, None
        self.tool, self.reach = "select", 60
        self.by_distance, self.show_original, self.range_m = True, True, 30.0
        self.zoom, self.center = 1.0, (0.0, 0.0)
        self._drag, self._space = None, False
        self.group = None                                              # the free shape of the Move group tool (dot coordinates), while it holds the selection

    # ---- content
    def set_content(self, image, state, range_m=None):
        self.image = image
        self.state = state
        self.W, self.H = (int(state.W), int(state.H)) if state is not None else (0, 0)
        if image is not None and state is not None and (image.width(), image.height()) != (self.W, self.H):
            self.W, self.H = int(image.width()), int(image.height())          # (the picture is the picture: the dots are in its pixels)
        if range_m:
            self.range_m = float(range_m)
        self._drag = None
        self.group = None
        self.fit()

    def set_tool(self, tool):
        if tool != self.tool:
            self.group = None
        self.tool = tool
        self._drag = None
        self.setCursor(Qt.CursorShape.CrossCursor if tool in ("select", "lasso", "group") else Qt.CursorShape.SizeAllCursor if tool == "point" else Qt.CursorShape.ArrowCursor)
        self.update()

    # ---- the view
    def _fit_scale(self):
        if not self.W or not self.H:
            return 1.0
        return max(1e-6, min(self.width() / self.W, self.height() / self.H))

    def scale(self):
        """Screen pixels for one pixel of the picture."""
        return self._fit_scale() * self.zoom

    def fit(self):
        self.zoom, self.center = 1.0, (self.W / 2.0, self.H / 2.0)
        self.update()

    def to_widget(self, px, py):
        """Screen place of a place in the picture (continuous: the middle of pixel 0 is 0.5)."""
        s = self.scale()
        return (px - self.center[0]) * s + self.width() / 2.0, (py - self.center[1]) * s + self.height() / 2.0

    def to_picture(self, pos):
        s = self.scale()
        return (pos.x() - self.width() / 2.0) / s + self.center[0], (pos.y() - self.height() / 2.0) / s + self.center[1]

    def to_dots(self, pos):
        """Place under a screen position in dot coordinates (a dot on pixel (u, v) is at (u, v); the middle of that pixel is drawn there)."""
        x, y = self.to_picture(pos)
        return x - 0.5, y - 0.5

    def dots_to_widget(self, x, y):
        return self.to_widget(np.asarray(x) + 0.5, np.asarray(y) + 0.5)

    def zoom_at(self, factor, pos=None):
        if not self.W:
            return
        pos = pos if pos is not None else QPointF(self.width() / 2.0, self.height() / 2.0)
        before = self.to_picture(pos)
        self.zoom = min(MAX_ZOOM, max(MIN_ZOOM, self.zoom * factor))
        s = self.scale()
        self.center = (before[0] - (pos.x() - self.width() / 2.0) / s, before[1] - (pos.y() - self.height() / 2.0) / s)
        self._clamp()
        self.update()

    def _clamp(self):
        self.center = (min(max(self.center[0], 0.0), float(self.W)), min(max(self.center[1], 0.0), float(self.H)))

    def picture_rect(self):
        x0, y0 = self.to_widget(0, 0)
        x1, y1 = self.to_widget(self.W, self.H)
        return QRectF(x0, y0, x1 - x0, y1 - y0)

    def dot_radius(self):
        return float(min(6.0, max(2.0, 0.3 * self.scale())))

    # ---- what the dots look like
    def dot_colors(self, idx):
        if not self.by_distance:
            return np.array([255, 255, 255, 255], np.uint8)
        c = lv.ramp_at(lv.t_of(self.state.z[idx].astype(np.float64) / 1000.0, self.range_m))
        return np.concatenate([c, np.full((len(c), 1), 255, np.uint8)], axis=1)

    def dots_image(self):
        st = self.state
        idx = np.flatnonzero(st.alive)
        x, y = self.dots_to_widget(st.x[idx], st.y[idx])
        r = self.dot_radius()
        keep = (x > -r - 3) & (x < self.width() + r + 3) & (y > -r - 3) & (y < self.height() + r + 3)
        idx, x, y = idx[keep], x[keep], y[keep]
        return image_of_rgba(dot_image(self.width(), self.height(), x, y, st.sel[idx], self.dot_colors(idx), r))

    # ---- the box of the selected dots
    def box(self):
        """The screen rectangle of the stretch box (round the selected dots, a little outside them), or None."""
        b = self.state.bounds() if self.state is not None else None
        if b is None:
            return None
        x0, y0 = self.dots_to_widget(b[0], b[1])
        x1, y1 = self.dots_to_widget(b[2], b[3])
        r = QRectF(float(x0) - PAD, float(y0) - PAD, float(x1 - x0) + 2 * PAD, float(y1 - y0) + 2 * PAD)
        return r

    @staticmethod
    def handle_points(r):
        cx, cy = r.center().x(), r.center().y()
        return {"nw": QPointF(r.left(), r.top()), "n": QPointF(cx, r.top()), "ne": QPointF(r.right(), r.top()), "e": QPointF(r.right(), cy), "se": QPointF(r.right(), r.bottom()),
                "s": QPointF(cx, r.bottom()), "sw": QPointF(r.left(), r.bottom()), "w": QPointF(r.left(), cy), "rot": QPointF(cx, r.top() - 24.0)}

    def handle_at(self, pos):
        r = self.box()
        if r is None:
            return None
        for name, pt in self.handle_points(r).items():
            if abs(pos.x() - pt.x()) <= HANDLE + 3 and abs(pos.y() - pt.y()) <= HANDLE + 3:
                return name
        return "in" if r.contains(QPointF(pos)) else None

    # ---- painting
    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(ui_kit.BG))
        if self.image is None or self.state is None:
            p.setPen(QColor(ui_kit.MUTED))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Choose a picture on the left.")
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.scale() < 3)
        p.drawImage(self.picture_rect(), self.image)
        st = self.state
        if self.show_original:
            self._paint_ghosts(p)
        self._paint_group(p)
        p.drawImage(0, 0, self.dots_image())
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._paint_tool(p)

    def _paint_group(self, p):
        """The free shape of the Move group tool (under the dots, so they keep their colours); it follows the dots while they are dragged."""
        if self.tool != "group" or not self.group:
            return
        d = self._drag
        dx, dy = d["delta"] if d and d["kind"] == "move" and d.get("poly") else (0.0, 0.0)
        poly = QPolygonF([QPointF(*self.to_widget(x + dx + 0.5, y + dy + 0.5)) for x, y in self.group])
        fill = QColor(ui_kit.ACCENT)
        fill.setAlpha(28)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(QColor(ui_kit.ACCENT_DARK), 1.4, Qt.PenStyle.DashLine))
        p.setBrush(fill)
        p.drawPolygon(poly)

    def _paint_ghosts(self, p):
        """Where the moved dots were (a small ring and a thin line to where they are) and where the deleted ones were (a cross)."""
        st = self.state
        moved = st.alive & ((np.rint(st.x) != st.u0) | (np.rint(st.y) != st.v0))
        gone = ~st.alive
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if moved.any():
            idx = np.flatnonzero(moved)
            ox, oy = self.dots_to_widget(st.u0[idx].astype(float), st.v0[idx].astype(float))
            nx, ny = self.dots_to_widget(st.x[idx], st.y[idx])
            line = QColor(ui_kit.FAINT)
            p.setPen(QPen(line, 1))
            for a, b, c, d in zip(ox, oy, nx, ny):
                p.drawLine(QPointF(float(a), float(b)), QPointF(float(c), float(d)))
            p.setPen(QPen(QColor(ui_kit.MUTED), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for a, b in zip(ox, oy):
                p.drawEllipse(QPointF(float(a), float(b)), 3.0, 3.0)
        if gone.any():
            idx = np.flatnonzero(gone)
            ox, oy = self.dots_to_widget(st.u0[idx].astype(float), st.v0[idx].astype(float))
            p.setPen(QPen(QColor(ui_kit.BAD), 1.4))
            for a, b in zip(ox, oy):
                a, b = float(a), float(b)
                p.drawLine(QPointF(a - 3, b - 3), QPointF(a + 3, b + 3))
                p.drawLine(QPointF(a - 3, b + 3), QPointF(a + 3, b - 3))

    def _paint_tool(self, p):
        d = self._drag
        accent, dark = QColor(ui_kit.ACCENT), QColor(ui_kit.ACCENT_DARK)
        if d and d["kind"] == "rect":
            r = QRectF(QPointF(d["start"]), QPointF(d["now"])).normalized()
            fill = QColor(ui_kit.ACCENT)
            fill.setAlpha(40)
            p.setPen(QPen(dark, 1, Qt.PenStyle.DashLine))
            p.setBrush(fill)
            p.drawRect(r)
        elif d and d["kind"] == "lasso" and len(d["pts"]) > 1:
            poly = QPolygonF([QPointF(*self.to_widget(x + 0.5, y + 0.5)) for x, y in d["pts"]])
            p.setPen(QPen(dark, 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline(poly)
            p.setPen(QPen(accent, 1, Qt.PenStyle.DashLine))
            p.drawLine(poly.last(), poly.first())
        elif d and d["kind"] == "bend":
            cx, cy = self.dots_to_widget(d["center"][0], d["center"][1])
            rr = self.reach * self.scale()
            p.setPen(QPen(dark, 1.4, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(float(cx), float(cy)), rr, rr)
            p.setPen(QPen(dark, 1.6))
            p.drawLine(QPointF(float(cx), float(cy)), QPointF(d["now"]))
        if self.tool == "stretch":
            r = self.box()
            if r is not None:
                p.setPen(QPen(dark, 1, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(r)
                pts = self.handle_points(r)
                p.setPen(QPen(dark, 1))
                p.drawLine(pts["n"], pts["rot"])
                p.setBrush(Qt.GlobalColor.white)
                for name, pt in pts.items():
                    if name == "rot":
                        p.drawEllipse(pt, HANDLE + 1, HANDLE + 1)
                    else:
                        p.drawRect(QRectF(pt.x() - HANDLE, pt.y() - HANDLE, 2 * HANDLE, 2 * HANDLE))

    # ---- the actions (the buttons and the keys both come here)
    def _stepped(self):
        self.edited.emit()
        self.update()

    def select_all(self):
        if self.state is not None:
            self.group = None
            self.state.select_all()
            self.selection_changed.emit()
            self.update()

    def select_none(self):
        if self.state is not None:
            self.group = None
            self.state.select_none()
            self.selection_changed.emit()
            self.update()

    def delete_selected(self):
        if self.state is None:
            return 0
        n = self.state.delete()
        if n:
            self.group = None
            self.selection_changed.emit()
            self._stepped()
        else:
            self.said.emit("Select the dots to delete first.")
        return n

    def undo(self):
        if self.state is not None and self.state.undo():
            self.group = None
            self.selection_changed.emit()
            self._stepped()

    def redo(self):
        if self.state is not None and self.state.redo():
            self.group = None
            self.selection_changed.emit()
            self._stepped()

    def reset_picture(self):
        if self.state is not None and self.state.reset():
            self.group = None
            self.selection_changed.emit()
            self._stepped()

    def nudge(self, dx, dy):
        st = self.state
        if st is None or not st.n_selected():
            self.said.emit("Select some dots first.")
            return False
        if st.move(dx, dy):
            self._stepped()
            return True
        return False

    # ---- the pointer
    def mousePressEvent(self, e):
        self.setFocus()
        if self.state is None:
            return
        pos = e.position()
        if e.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton) or (e.button() == Qt.MouseButton.LeftButton and self._space):
            self._drag = {"kind": "pan", "start": pos, "center": self.center}
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        st = self.state
        mods = e.modifiers()
        mode = "add" if mods & Qt.KeyboardModifier.ShiftModifier else "remove" if mods & Qt.KeyboardModifier.ControlModifier else "replace"
        at = self.to_dots(pos)
        tool = self.tool
        if tool == "stretch" and st.n_selected():
            h = self.handle_at(pos)
            if h == "in":
                st.begin()
                self._drag = {"kind": "move", "at": at}
                return
            if h:
                b = st.bounds()
                st.begin()
                self._drag = {"kind": "rotate" if h == "rot" else "scale", "handle": h, "at": at, "bounds": b, "shift": bool(mods & Qt.KeyboardModifier.ShiftModifier)}
                return
            tool = "select"
        elif tool == "stretch":
            tool = "select"
        if tool == "select":
            self._drag = {"kind": "rect", "start": pos, "now": pos, "mode": mode}
        elif tool == "lasso":
            self._drag = {"kind": "lasso", "pts": [at], "mode": mode}
        elif tool == "point":
            k = st.nearest(at[0], at[1], HIT_PX / self.scale())
            if k < 0:
                self._drag = {"kind": "rect", "start": pos, "now": pos, "mode": mode}
            else:
                if mode == "add":
                    st.sel[k] = True
                elif not st.sel[k]:
                    st.select_dot(at[0], at[1], "replace", HIT_PX / self.scale())
                self.selection_changed.emit()
                st.begin()
                self._drag = {"kind": "move", "at": at}
        elif tool == "group":
            k = st.nearest(at[0], at[1], HIT_PX / self.scale())
            inside = bool(st.n_selected()) and ((self.group is not None and bool(lf.points_in_polygon([at[0]], [at[1]], self.group)[0])) or (k >= 0 and bool(st.sel[k])))
            if inside:
                st.begin()
                self._drag = {"kind": "move", "at": at, "poly": list(self.group) if self.group else None, "delta": (0.0, 0.0)}
            else:
                self._drag = {"kind": "lasso", "pts": [at], "mode": mode, "group": True}
        elif tool == "bend":
            st.begin()
            self._drag = {"kind": "bend", "center": at, "now": pos}
        self.update()

    def mouseMoveEvent(self, e):
        pos = e.position()
        d = self._drag
        st = self.state
        if st is None:
            return
        if d is None:
            at = self.to_dots(pos)
            inside = 0 <= at[0] + 0.5 <= self.W and 0 <= at[1] + 0.5 <= self.H
            self.hovered.emit(*(at if inside else (-1.0, -1.0)))
            if self.tool == "stretch" and not self._space:
                self.setCursor(self._cursor_of(self.handle_at(pos)))
            return
        kind = d["kind"]
        if kind == "pan":
            s = self.scale()
            self.center = (d["center"][0] - (pos.x() - d["start"].x()) / s, d["center"][1] - (pos.y() - d["start"].y()) / s)
            self._clamp()
        elif kind == "rect":
            d["now"] = pos
        elif kind == "lasso":
            d["pts"].append(self.to_dots(pos))
        elif kind == "move":
            at = self.to_dots(pos)
            st.preview_move(at[0] - d["at"][0], at[1] - d["at"][1])
            d["delta"] = (at[0] - d["at"][0], at[1] - d["at"][1])
        elif kind == "bend":
            at = self.to_dots(pos)
            d["now"] = pos
            st.preview_bend(d["center"][0], d["center"][1], at[0] - d["center"][0], at[1] - d["center"][1], self.reach)
        elif kind == "rotate":
            b = d["bounds"]
            cx, cy = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
            at = self.to_dots(pos)
            st.preview_rotate(math.atan2(at[1] - cy, at[0] - cx) - math.atan2(d["at"][1] - cy, d["at"][0] - cx), cx, cy)
        elif kind == "scale":
            self._preview_scale(d, self.to_dots(pos))
        self.update()

    def _preview_scale(self, d, at):
        b, h = d["bounds"], d["handle"]
        ax = b[2] if "w" in h else b[0] if "e" in h else None
        ay = b[3] if "n" in h else b[1] if "s" in h else None

        def ratio(a, press, now):
            den = press - a
            if abs(den) < 1.0:
                den = 1.0 if den >= 0 else -1.0
            return (now - a) / den

        sx = ratio(ax, d["at"][0], at[0]) if ax is not None else 1.0
        sy = ratio(ay, d["at"][1], at[1]) if ay is not None else 1.0
        if d["shift"] and ax is not None and ay is not None:
            m = max(abs(sx), abs(sy))
            sx, sy = math.copysign(m, sx), math.copysign(m, sy)
        self.state.preview_scale(sx, sy, ax if ax is not None else (b[0] + b[2]) / 2.0, ay if ay is not None else (b[1] + b[3]) / 2.0)

    def mouseReleaseEvent(self, e):
        d, self._drag = self._drag, None
        st = self.state
        if d is None or st is None:
            return
        kind = d["kind"]
        if kind == "pan":
            self.set_tool(self.tool)
            if self._space:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
        elif kind == "rect":
            a, b = d["start"], e.position()
            if abs(a.x() - b.x()) < 4 and abs(a.y() - b.y()) < 4:
                at = self.to_dots(b)
                if st.select_dot(at[0], at[1], d["mode"], 8.0 / self.scale()) == 0 and d["mode"] == "replace":
                    st.select_none()
            else:
                p0, p1 = self.to_dots(a), self.to_dots(b)
                st.select_rect(p0[0], p0[1], p1[0], p1[1], d["mode"])
            self.selection_changed.emit()
        elif kind == "lasso":
            if len(d["pts"]) >= 3:
                st.select_polygon(d["pts"], d["mode"])
            elif d["mode"] == "replace":
                st.select_none()
            if d.get("group"):
                self.group = list(d["pts"]) if len(d["pts"]) >= 3 and d["mode"] == "replace" else None
            self.selection_changed.emit()
        else:
            if st.commit():
                if kind == "move" and d.get("poly"):
                    dx, dy = d["delta"]
                    self.group = [(x + dx, y + dy) for x, y in d["poly"]]
                self._stepped()
        self.update()

    def _cursor_of(self, h):
        return {"n": Qt.CursorShape.SizeVerCursor, "s": Qt.CursorShape.SizeVerCursor, "e": Qt.CursorShape.SizeHorCursor, "w": Qt.CursorShape.SizeHorCursor,
                "nw": Qt.CursorShape.SizeFDiagCursor, "se": Qt.CursorShape.SizeFDiagCursor, "ne": Qt.CursorShape.SizeBDiagCursor, "sw": Qt.CursorShape.SizeBDiagCursor,
                "rot": Qt.CursorShape.CrossCursor, "in": Qt.CursorShape.SizeAllCursor}.get(h, Qt.CursorShape.ArrowCursor)

    def leaveEvent(self, _e):
        self.hovered.emit(-1.0, -1.0)

    def wheelEvent(self, e):
        self.zoom_at(1.2 ** (e.angleDelta().y() / 120.0), e.position())
        e.accept()

    # ---- the keys
    def keyPressEvent(self, e):
        k, mods = e.key(), e.modifiers()
        ctrl, shift = bool(mods & Qt.KeyboardModifier.ControlModifier), bool(mods & Qt.KeyboardModifier.ShiftModifier)
        if k == Qt.Key.Key_Space and not e.isAutoRepeat():
            self._space = True
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        elif ctrl and k == Qt.Key.Key_Z:
            self.redo() if shift else self.undo()
        elif ctrl and k == Qt.Key.Key_Y:
            self.redo()
        elif ctrl and k == Qt.Key.Key_A:
            self.select_all()
        elif k == Qt.Key.Key_Escape:
            self.select_none()
        elif k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selected()
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            n = 5 if shift else 1
            self.nudge({Qt.Key.Key_Left: -n, Qt.Key.Key_Right: n}.get(k, 0), {Qt.Key.Key_Up: -n, Qt.Key.Key_Down: n}.get(k, 0))
        elif k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_at(1.25)
        elif k == Qt.Key.Key_Minus:
            self.zoom_at(0.8)
        elif k == Qt.Key.Key_0:
            self.fit()
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key.Key_Space and not e.isAutoRepeat():
            self._space = False
            self.set_tool(self.tool)
        else:
            super().keyReleaseEvent(e)


# ---------------------------------------------------------------- the window
class LidarFixDialog(QDialog):
    """The pictures worst first on the left; on the right the picture with its dots, the tools, and Confirm image."""

    def __init__(self, parent, tp, plan=None, range_m=None, run=None):
        super().__init__(parent)
        self.setWindowTitle("Correct LiDAR dots")
        self.resize(1180, 740)
        self.tp = tp
        self.plan = plan or tp.lidar_plan()
        self.frames = {f.id: f for f in self.plan["frames"]}
        prm = self.plan["params"]
        self.everything, _info = ld.allocate_frames(self.plan["frames"], float(prm["share"]) / 100.0, int(prm["seed"]), 1, 1, pins=tp.lidar_pins())
        self.store = tp.fix_store()
        self.corr = tp.lidar_corrector(self.plan)
        self.cache = {}
        self.range_m = float(range_m) if range_m else 30.0
        self.state, self.frame, self.key, self.side, self.baseline, self._loading, self._dirty = None, None, "", "", None, False, False
        self.rows = []

        # ---- the list
        self.run_box = QComboBox()
        for r in tp.lidar_error_runs():
            self.run_box.addItem(f"{r['run']}  ({r['pictures']:,} pictures)", r["path"])
        self.run_box.addItem("No ranking: every picture in order", None)
        i = self.run_box.findText(run, Qt.MatchFlag.MatchStartsWith) if run else -1
        self.run_box.setCurrentIndex(max(0, i))
        self.run_box.setToolTip("The pictures are listed worst first by how far off the network of this run was on each (the median of the dots' errors), on the training and the held-out side. "
                                "A run that was trained with this version of the Trainer has them.")
        ui_kit.tame_combo(self.run_box, 26)
        self.side_box = QComboBox()
        for text, data in (("Training and held out", "both"), ("Training only", "train"), ("Held out only", "val")):
            self.side_box.addItem(text, data)
        self.hide_done = QCheckBox("Hide pictures I have looked at")
        self.hide_done.setChecked(True)
        self.frame_list = QListWidget()
        self.frame_list.currentItemChanged.connect(self._on_current)
        for w in (self.run_box, self.side_box):
            w.currentIndexChanged.connect(lambda _i: self._fill())
        self.hide_done.toggled.connect(lambda _c: self._fill())
        self.counts = QLabel("")
        self.counts.setWordWrap(True)
        self.counts.setStyleSheet(f"color: {ui_kit.MUTED};")
        left = QWidget()
        lv_ = QVBoxLayout(left)
        lv_.setContentsMargins(0, 0, 0, 0)
        lv_.addWidget(QLabel("Worst pictures first, from"))
        lv_.addWidget(self.run_box)
        lv_.addWidget(self.side_box)
        lv_.addWidget(self.hide_done)
        lv_.addWidget(self.frame_list, 1)
        lv_.addWidget(self.counts)

        # ---- the tools
        self.canvas = FixCanvas()
        self.canvas.range_m = self.range_m
        self.canvas.edited.connect(self._edited)
        self.canvas.selection_changed.connect(self._refresh_info)
        self.canvas.hovered.connect(self._hover)
        self.canvas.said.connect(self._say)
        self.tool_buttons = {}
        self.tool_group = QButtonGroup(self)
        tools = QHBoxLayout()
        for name, text, tip in TOOLS:
            b = QPushButton(text)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _c=False, n=name: self.set_tool(n))
            self.tool_group.addButton(b)
            self.tool_buttons[name] = b
            tools.addWidget(b)
        self.tool_buttons["select"].setChecked(True)
        self.reach = QSpinBox()
        self.reach.setRange(5, 600)
        self.reach.setValue(self.canvas.reach)
        self.reach.setPrefix("reach ")
        self.reach.setSuffix(" px")
        self.reach.setToolTip("How far from the point where you start the drag the Bend tool reaches, in pixels of the picture.")
        self.reach.valueChanged.connect(self._reach_changed)
        tools.addSpacing(8)
        tools.addWidget(self.reach)
        tools.addStretch(1)

        def tb(text, tip, fn):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _c=False: fn())
            return b
        self.undo_btn = tb("Undo", "Takes back the last step (Ctrl+Z).", self.canvas.undo)
        self.redo_btn = tb("Redo", "Makes the step again (Ctrl+Y).", self.canvas.redo)
        self.all_btn = tb("Select all", "Selects every dot (Ctrl+A). Esc selects none.", self.canvas.select_all)
        self.delete_btn = tb("Delete dots", "Deletes the selected dots (Delete). The picture keeps its other dots with the distances the LiDAR measured.", self.canvas.delete_selected)
        self.reset_btn = tb("Reset picture", "Every dot back where the LiDAR put it (a step: Undo takes it back).", self.canvas.reset_picture)
        self.fit_btn = tb("Fit picture", "Shows the whole picture (the wheel zooms where the pointer is; hold Space, or use the middle button, to move the view).", self.canvas.fit)
        self.dist_box = QCheckBox("Colour by distance")
        self.dist_box.setChecked(True)
        self.dist_box.setToolTip("Near dots warm, far dots cool, the scale below the picture. Off: every dot white.")
        self.dist_box.toggled.connect(self._look_changed)
        self.orig_box = QCheckBox("Show original places")
        self.orig_box.setChecked(True)
        self.orig_box.setToolTip("A ring where a moved dot was, with a line to where it is now, and a cross where a deleted dot was.")
        self.orig_box.toggled.connect(self._look_changed)
        actions = QHBoxLayout()
        for w in (self.undo_btn, self.redo_btn, self.all_btn, self.delete_btn, self.reset_btn, self.fit_btn, self.dist_box, self.orig_box):
            actions.addWidget(w)
        actions.addStretch(1)

        self.hint = ui_kit.note("")
        self.legend = LegendBar()
        self.legend.set_range(self.range_m)
        self.readout = QLabel("")
        self.readout.setMinimumHeight(20)
        self.info = QLabel("")
        self.info.setStyleSheet(f"color: {ui_kit.MUTED};")
        self.status = QLabel("")
        self.status.setWordWrap(True)

        self.prev_btn = QPushButton("Previous")
        self.next_btn = QPushButton("Next")
        self.prev_btn.clicked.connect(lambda _c=False: self.go(-1))
        self.next_btn.clicked.connect(lambda _c=False: self.go(1))
        self.discard_btn = QPushButton("Remove my correction")
        self.discard_btn.setToolTip("Forgets the corrections confirmed for this picture: its dots go back to what the LiDAR recorded.")
        self.discard_btn.clicked.connect(lambda _c=False: self.discard_saved())
        self.confirm_btn = QPushButton("Confirm image")
        ui_kit.primary(self.confirm_btn)
        self.confirm_btn.setToolTip("Keeps this picture's dots as they are now. The next run trains on (or is scored on) the picture with them, on the side it is on; the original files are not changed. "
                                    "A picture you did not change is kept as looked at and fine.")
        self.confirm_btn.clicked.connect(lambda _c=False: self.confirm())
        bottom = QHBoxLayout()
        bottom.addWidget(self.prev_btn)
        bottom.addWidget(self.next_btn)
        bottom.addStretch(1)
        bottom.addWidget(self.discard_btn)
        bottom.addWidget(self.confirm_btn)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.addLayout(tools)
        right.addLayout(actions)
        right.addWidget(self.hint)
        right.addWidget(self.canvas, 1)
        right.addWidget(self.legend)
        right.addWidget(self.readout)
        right.addWidget(self.info)
        right.addWidget(self.status)
        right.addLayout(bottom)
        right_w = QWidget()
        right_w.setLayout(right)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right_w)
        split.setStretchFactor(1, 1)
        split.setSizes([300, 880])
        lay = QVBoxLayout(self)
        lay.addWidget(split)
        self.set_tool("select")
        self._fill()

    # ---------------------------------------------------------------- the list
    def side_of(self, f):
        return self.everything.get(f.id)

    def _rows(self):
        path = self.run_box.currentData()
        want = self.side_box.currentData()
        index = self.store.index()
        rows = []
        if path:
            for r in lf.read_errors(path):
                f = self.frames.get(r["id"])
                if f is None:
                    continue
                side = r.get("side") if r.get("side") in ("train", "val") else self.side_of(f)
                rows.append({"f": f, "side": side, "err": float(r.get("median_rel", 0.0))})
        else:
            for f in self.plan["frames"]:
                rows.append({"f": f, "side": self.side_of(f), "err": None})
        out = []
        for r in rows:
            if r["side"] not in ("train", "val") or (want != "both" and r["side"] != want):
                continue
            r["state"] = (index.get(r["f"].id) or {}).get("state")
            if self.hide_done.isChecked() and r["state"]:
                continue
            out.append(r)
        return out[:MAX_ROWS]

    @staticmethod
    def row_text(r):
        f = r["f"]
        text = f"{f.session}  #{f.index}   {SIDE_TEXT.get(r['side'], r['side'])}"
        if r["err"] is not None:
            text += f"   {r['err'] * 100:.0f} % off"
        if r["state"] == "fixed":
            text += "   corrected"
        elif r["state"] == "fine":
            text += "   looked at"
        return text

    def _fill(self, select=None, row=None):
        """Lists the pictures again (after a filter, or a confirmed picture).  `select` = the id to show, else the row `row` (the first by default)."""
        if not self._loading and not self._leave_ok():
            return
        self._loading = True
        try:
            self.rows = self._rows()
            self.frame_list.blockSignals(True)
            self.frame_list.clear()
            for r in self.rows:
                it = QListWidgetItem(self.row_text(r))
                it.setData(Qt.ItemDataRole.UserRole, r["f"].id)
                if r["state"]:
                    it.setForeground(QColor(ui_kit.MUTED))
                self.frame_list.addItem(it)
            self.frame_list.blockSignals(False)
            row = 0 if row is None else int(row)
            if select is not None:
                for k, r in enumerate(self.rows):
                    if r["f"].id == select:
                        row = k
                        break
            if self.frame_list.count():
                self.frame_list.setCurrentRow(min(row, self.frame_list.count() - 1))
        finally:
            self._loading = False
        self._show_current()
        self._counts()

    def _counts(self):
        c = self.store.counts()
        self.counts.setText(f"{self.frame_list.count():,} pictures in the list.\n" + (lf.plan_text(self.store) or "No picture has been looked at yet."))
        self.discard_btn.setVisible(self.store.state_of(self.frame.id) is not None if self.frame is not None else False)
        return c

    def current_id(self):
        it = self.frame_list.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _on_current(self, cur, prev):
        if self._loading:
            return
        if not self._leave_ok():
            self._loading = True
            self.frame_list.blockSignals(True)
            for k in range(self.frame_list.count()):
                if self.frame_list.item(k).data(Qt.ItemDataRole.UserRole) == (self.frame.id if self.frame else None):
                    self.frame_list.setCurrentRow(k)
            self.frame_list.blockSignals(False)
            self._loading = False
            return
        self._show_current()

    def go(self, delta):
        row = self.frame_list.currentRow() + int(delta)
        if 0 <= row < self.frame_list.count():
            self.frame_list.setCurrentRow(row)

    # ---------------------------------------------------------------- one picture
    def _show_current(self):
        fid = self.current_id()
        f = self.frames.get(fid) if fid else None
        self.frame, self.state, self.baseline, self._dirty = f, None, None, False
        if f is None:
            self.canvas.set_content(None, None)
            self.status.setText("No picture in this list" + (": untick 'Hide pictures I have looked at' to see the ones you have looked at." if self.hide_done.isChecked() else "."))
            self._refresh_info()
            self._buttons()
            return
        try:
            from PIL import Image
            with Image.open(f.image) as im:
                pic = np.asarray(im.convert("RGB"))
            depth = self.tp.lidar_depth_for(f, self.plan, self.corr, cache=self.cache)
            self.key = str(self.tp.lidar_depth_key(f, self.plan, self.cache) or "")
        except Exception as e:  # noqa: BLE001
            self.canvas.set_content(None, None)
            self.status.setText(f"This picture could not be read: {type(e).__name__}: {e}")
            self._refresh_info()
            self._buttons()
            return
        self.side = self.side_of(f) or ""
        st = lf.EditState(depth)
        note = ""
        rec = self.store.get(f.id)
        if rec and rec.get("state") == "fixed":
            if str(rec.get("calibration") or "") == self.key:
                stale = st.load_edits(rec)
                st.undo_stack.clear()
                st.redo_stack.clear()
                note = "Your confirmed correction is shown." + (f" {stale:,} of its dots are no longer in the picture and were left out." if stale else "")
            else:
                note = "This picture was corrected with another calibration: that correction is not used here, and confirming now replaces it."
        elif rec:
            note = "You looked at this picture and left it as it is."
        self.state = st
        self.baseline = st.edits()
        self.canvas.set_content(qimage_of(pic), st, self.range_m)
        self.canvas.set_tool(self.canvas.tool)
        self.status.setText(note)
        self._refresh_info()
        self._buttons()
        self.canvas.setFocus()

    def dirty(self):
        return bool(self.state is not None and self._dirty)

    def _edited(self):
        self._dirty = self.state is not None and self.state.edits() != self.baseline
        self._refresh_info()
        self._buttons()

    def _refresh_info(self):
        st = self.state
        if st is None:
            self.info.setText("")
            self._buttons()
            return
        e = st.edits()
        lost = st.lost_to_overlap()
        text = f"{st.n_alive():,} dots, {st.n_selected():,} selected; {len(e['moves']):,} moved, {len(e['dels']):,} deleted"
        if lost:
            text += f"; {lost:,} would land on a pixel another dot lands on (only one stays)"
        self.info.setText(text)
        self._buttons()

    def _buttons(self):
        st = self.state
        has = st is not None
        self.undo_btn.setEnabled(has and bool(st.undo_stack))
        self.redo_btn.setEnabled(has and bool(st.redo_stack))
        self.all_btn.setEnabled(has)
        self.delete_btn.setEnabled(has and st.n_selected() > 0)
        self.reset_btn.setEnabled(has)
        self.confirm_btn.setEnabled(has)
        self.confirm_btn.setText("Confirm image" if not has or self._dirty or not self.store.state_of(self.frame.id) else "Confirm image again")
        self.prev_btn.setEnabled(self.frame_list.currentRow() > 0)
        self.next_btn.setEnabled(0 <= self.frame_list.currentRow() < self.frame_list.count() - 1)
        self.discard_btn.setVisible(bool(has and self.store.state_of(self.frame.id) is not None))

    def _hover(self, x, y):
        st = self.state
        if st is None or x < 0:
            self.readout.setText("")
            return
        k = st.nearest(x, y, 8.0 / max(1e-6, self.canvas.scale()))
        text = f"pixel {int(round(x))}, {int(round(y))}"
        if k >= 0:
            text += f"   dot {st.z[k] / 1000.0:.2f} m"
        self.readout.setText(text)

    def _say(self, text):
        self.status.setText(text)

    def set_tool(self, name):
        self.canvas.set_tool(name)
        self.tool_buttons[name].setChecked(True)
        self.reach.setEnabled(name == "bend")
        self.hint.setText(HINTS[name])

    def _reach_changed(self, v):
        self.canvas.reach = int(v)
        self.canvas.update()

    def _look_changed(self, _c=False):
        self.canvas.by_distance, self.canvas.show_original = self.dist_box.isChecked(), self.orig_box.isChecked()
        self.legend.setVisible(self.dist_box.isChecked())
        self.canvas.update()

    # ---------------------------------------------------------------- keeping a picture
    def _ask_unsaved(self):
        """What to do with the changes of this picture that are not confirmed: "confirm", "discard" or "stay"."""
        box = QMessageBox(self)
        box.setWindowTitle("Unconfirmed changes")
        box.setText("This picture has changes you have not confirmed.")
        yes = box.addButton("Confirm image", QMessageBox.ButtonRole.AcceptRole)
        no = box.addButton("Discard changes", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Stay here", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return "confirm" if box.clickedButton() is yes else "discard" if box.clickedButton() is no else "stay"

    def _leave_ok(self):
        if not self.dirty():
            return True
        a = self._ask_unsaved()
        if a == "confirm":
            return self.save()
        return a == "discard"

    def save(self):
        """Keeps the picture's corrections (or that it was looked at and is fine).  -> True when it was written."""
        if self.state is None or self.frame is None:
            return False
        e = self.state.edits()
        f = self.frame
        try:
            rec = self.store.put(f.id, "fixed", e, f.session, f.index, self.side, self.key, self.state.W, self.state.H)
        except Exception as ex:  # noqa: BLE001
            self.status.setText(f"Could not keep the corrections: {type(ex).__name__}: {ex}")
            return False
        self.baseline, self._dirty = e, False
        for k, r in enumerate(self.rows):
            if r["f"].id == f.id and k < self.frame_list.count():
                r["state"] = rec["state"]
                self.frame_list.item(k).setText(self.row_text(r))
                self.frame_list.item(k).setForeground(QColor(ui_kit.MUTED))
        self.status.setText((f"Confirmed: {len(e['moves']):,} dots moved, {len(e['dels']):,} deleted." if rec["state"] == "fixed" else "Confirmed as it is: looked at and fine."))
        return True

    def confirm(self):
        """Confirm image: keeps the picture and goes on to the next one."""
        f = self.frame
        if f is None or not self.save():
            return False
        said = self.status.text()
        row = self.frame_list.currentRow()
        nxt = None
        if not self.hide_done.isChecked() and row + 1 < self.frame_list.count():
            nxt = self.frame_list.item(row + 1).data(Qt.ItemDataRole.UserRole)
        self._fill(select=nxt, row=max(0, row))
        if self.frame is not None and self.frame.id != f.id:
            self.status.setText(said + " Next picture.")
        elif self.frame is None:
            self.status.setText(said + " That was the last one in this list.")
        else:
            self.status.setText(said)
        return True

    def discard_saved(self):
        """Forgets the confirmed corrections of the picture (its dots are the recorded ones again)."""
        f = self.frame
        if f is None or not self.store.remove(f.id):
            return False
        self._dirty = False
        self._fill(select=f.id)
        self.status.setText("The corrections of this picture were removed.")
        return True

    def closeEvent(self, e):
        if not self._leave_ok():
            e.ignore()
            return
        super().closeEvent(e)

    def reject(self):
        if not self._leave_ok():
            return
        super().reject()
