"""sl_view.py - the widget that shows a map: drag to turn it round (3D) or to slide it (top view), the wheel to come closer.  The picture itself is sl_render's (numpy)."""
import math

import numpy as np
from PyQt6.QtCore import QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

import sl_core
import sl_render as R

MAX_DRAWN = 300000                       # at most this many points are drawn (every n-th of the map when it is bigger)
MAX_MOVING = 60000                       # ... and this many while the map is being dragged
NICE = (0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500)


def qimage_of(rgb):
    """A QImage (it owns its pixels) from an (h, w, 3) uint8 array."""
    a = np.ascontiguousarray(rgb, np.uint8)
    h, w = a.shape[:2]
    return QImage(a.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


class CloudView(QWidget):
    """The map as a picture.  set_cloud gives it the points; set_top / set_colour_mode / set_up / reset_view change how it is drawn."""
    viewChanged = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(420, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._src = np.zeros((0, 3), np.float32)           # the map as it is (the LiDAR's axes at the start)
        self._src_i = np.zeros(0, np.uint8)
        self._src_path = np.zeros((0, 3))
        self.up = np.array([0.0, 0.0, 1.0])
        self._pts = np.zeros((0, 3))                       # the map stood the right way up (z is up)
        self._path = np.zeros((0, 3))
        self._rgb = np.zeros((0, 3), np.uint8)
        self.colour_mode = "height"
        self.view = R.View()
        self._drag = None
        self._cache = None                                 # (key, QImage)
        self._version = 0
        self.note = "Open a recording and press Build map."

    # ------------------------------------------------------------------ what is shown
    def set_cloud(self, points, intensity=None, path=None, up=None):
        """Shows `points` (N,3) with their intensity, and the path of the rig (K,3).  `up` is the direction that is up in the map's axes (None: guessed from the shape)."""
        self._src = np.asarray(points, np.float32).reshape(-1, 3)
        self._src_i = np.zeros(len(self._src), np.uint8) if intensity is None else np.asarray(intensity, np.uint8).reshape(-1)
        self._src_path = np.zeros((0, 3)) if path is None else np.asarray(path, float).reshape(-1, 3)
        if up is None:
            up = sl_core.up_from_shape(self._src, self._src_path)
        self.set_up(up, refit=True)

    def clear(self):
        self.set_cloud(np.zeros((0, 3)), None, None, up=(0, 0, 1))

    def set_up(self, up, refit=False):
        self.up = np.asarray(up, float) / np.linalg.norm(up)
        Rm = sl_core.up_rotation(self.up)
        self._pts = self._src.astype(np.float64) @ Rm.T
        self._path = self._src_path @ Rm.T if len(self._src_path) else np.zeros((0, 3))
        self._recolour()
        if refit or not len(self._pts):
            self.reset_view()
        self._touch()

    def up_matrix(self):
        return sl_core.up_rotation(self.up)

    def _recolour(self):
        self._rgb = R.colours_of(self._pts, self._src_i, self.colour_mode)

    def set_colour_mode(self, mode):
        self.colour_mode = mode if mode in ("height", "intensity", "flat") else "height"
        self._recolour()
        self._touch()

    def set_top(self, top):
        was = self.view
        self.view = R.fit(self._pts, self.width(), self.height(), top=bool(top))
        if not top:
            self.view.yaw, self.view.pitch = was.yaw, was.pitch
        self._touch()

    def is_top(self):
        return self.view.top

    def reset_view(self):
        self.view = R.fit(self._pts, self.width(), self.height(), top=self.view.top)
        self._touch()

    def point_count(self):
        return len(self._pts)

    def _touch(self):
        self._version += 1
        self.update()
        self.viewChanged.emit()

    # ------------------------------------------------------------------ drawing
    def picture(self, w, h, moving=False, full=False):
        """The picture of the map at w x h pixels as an (h, w, 3) array."""
        n = len(self._pts)
        cap = MAX_MOVING if moving else MAX_DRAWN
        step = 1 if (full or n <= cap) else int(math.ceil(n / cap))
        return R.render(self._pts[::step], self._rgb[::step], self.view, w, h, path=self._path if len(self._path) else None)

    def paintEvent(self, _e):
        p = QPainter(self)
        w, h = self.width(), self.height()
        moving = self._drag is not None
        v = self.view
        key = (w, h, self._version, moving, v.yaw, v.pitch, v.dist, v.scale, tuple(np.round(v.centre, 4)), v.top)
        if self._cache is None or self._cache[0] != key:
            self._cache = (key, qimage_of(self.picture(w, h, moving)))
        p.drawImage(0, 0, self._cache[1])
        font = QFont(self.font())
        font.setPointSize(max(font.pointSize(), 9))
        p.setFont(font)
        p.setPen(QColor(R.END))
        if not len(self._pts):
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.note)
        elif v.top:
            self._scale_bar(p, w, h)
        p.end()

    def _scale_bar(self, p, w, h):
        target = 110.0 / max(self.view.scale, 1e-9)                      # metres that fit in about 110 pixels
        m = max((n for n in NICE if n <= target), default=NICE[0])
        px = m * self.view.scale
        y = h - 18
        p.setPen(QPen(QColor(R.END), 2))
        p.drawLine(QPointF(14, y), QPointF(14 + px, y))
        p.drawLine(QPointF(14, y - 4), QPointF(14, y + 4))
        p.drawLine(QPointF(14 + px, y - 4), QPointF(14 + px, y + 4))
        p.drawText(QPointF(14, y - 8), f"{m:g} m")

    # ------------------------------------------------------------------ the mouse
    def mousePressEvent(self, e):
        self._drag = (e.position(), e.button())
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        last, btn = self._drag
        pos = e.position()
        dx, dy = pos.x() - last.x(), pos.y() - last.y()
        self._drag = (pos, btn)
        self.drag_by(dx, dy, pan=(btn != Qt.MouseButton.LeftButton) or self.view.top)

    def mouseReleaseEvent(self, _e):
        self._drag = None
        self.unsetCursor()
        self._touch()

    def mouseDoubleClickEvent(self, _e):
        self.reset_view()

    def wheelEvent(self, e):
        self.zoom_by(e.angleDelta().y() / 120.0)

    def drag_by(self, dx, dy, pan):
        """Moves the view by a drag of (dx, dy) pixels: turns it round the map, or slides the map."""
        v = self.view
        if pan:
            if v.top:
                v.centre = v.centre + np.array([-dx / v.scale, dy / v.scale, 0.0])
            else:
                _eye, _f, r, u = R._camera(v)
                k = v.dist / ((self.height() / 2) / math.tan(math.radians(R.FOV_DEG) / 2))
                v.centre = v.centre + (-dx * r + dy * u) * k
        else:
            v.yaw -= dx * 0.008
            v.pitch = float(min(max(v.pitch + dy * 0.008, -1.5), 1.5))
        self._version += 1
        self.update()

    def zoom_by(self, steps):
        """Comes closer (steps > 0) or goes away."""
        v = self.view
        v.scale = float(min(max(v.scale * (1.15 ** steps), 0.02), 2000.0))
        v.dist = float(min(max(v.dist * (0.88 ** steps), 0.5), 5000.0))
        self._touch()

    # ------------------------------------------------------------------ pictures out
    def save_picture(self, path, w=1600, h=1200):
        """Writes the top view of the whole map as a .png of w x h pixels (whatever the window shows now is left alone).  Returns True when written."""
        v = R.fit(self._pts, w, h, top=True)
        img = R.render(self._pts, self._rgb, v, w, h, path=self._path if len(self._path) else None, point_px=2)
        return qimage_of(img).save(path, "PNG")
