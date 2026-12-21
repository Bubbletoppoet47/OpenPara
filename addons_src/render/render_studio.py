"""
render_studio.py - Visualize: Previs, Preview and Render of a part or an assembly.

  Previs   the simple fast view: parts, cameras, the sun and spot light.  Cameras, appearances and lights are set up here.
  Preview  a live lit view of the same scene (sky light, sun, soft shadows, ambient occlusion, PBR looks) - orbit and look through the cameras.
  The mouse is the part window's (navview.py): middle drag turns about the point, edge or face of the model nearest the cursor, Ctrl + middle drag pans, Shift + middle drag
  zooms, the wheel zooms to the cursor.  A left drag moves the camera, target or spot light under the cursor, or one of the move handles
  (vis_move.py; Move and Target lock buttons in the corner); a left drag on nothing moves nothing.  The Previs drawing is vis_glyphs.py.
  Render   the Mitsuba 3 path tracer: pictures and videos.
Both Previs and Preview can look through a camera and scrub the video track.

Getting a model in (the user must never have to work out how):
  * the ribbon / Add menu of a part or assembly, or File > New Visualize while one is on screen: it is shown at once, saved or not;
  * a tab with nothing to show opens on a guidance page: Import part or assembly... (the open tabs, or a file), Open Visualize project...,
    or drop a file on it;
  * Import source... in the bar puts another model in the same tab (general settings stay); Update from original reads the same one again.
Visualize works on its own copy: a project is a folder (.gpv, see vis_project.py) saved with File > Save or at the first render.
The renderer runs as a separate program (render_core.py), so a problem there can never close this window; Stop ends it.
"""
import copy
import importlib.util
import json
import math
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime

import numpy as np
from PyQt6.QtCore import QDate, QEvent, QPointF, QProcess, QRectF, QSize, Qt, QTime, QTimer, QUrl
from PyQt6.QtGui import QAction, QColor, QDesktopServices, QFont, QIcon, QImage, QImageReader, QKeySequence, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QDateEdit, QDialog, QDockWidget, QDoubleSpinBox, QFileDialog,
                             QFormLayout, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                             QPlainTextEdit, QProgressBar, QPushButton, QRadioButton, QButtonGroup, QScrollArea, QSizePolicy, QSlider, QSpinBox,
                             QStackedWidget, QTextBrowser, QTimeEdit, QToolBar, QToolButton, QVBoxLayout, QWidget, QDialogButtonBox)

import diag
import render_core as rc
import ui_kit                                              # the program's shared look: the step ribbon and its panels
import vis_icons
import vis_project as vp
import render_scene as rs
import cfg_model
import unitctl

StepPage = ui_kit.StepPage

try:
    import pyvista as pv
    from pyvistaqt import QtInteractor
except Exception:
    pv, QtInteractor = None, None

try:
    import navview                                         # the part window's mouse in a plain pyvista view (it is in the program folder, next to ui_kit)
except Exception:                                          # noqa: BLE001 - without it the view keeps pyvista's own mouse
    navview = None

try:
    import vis_glyphs as vg                                # what the Previs view draws besides the model, and how it is moved with the mouse (VIS-5)
    import vis_move as vm
except Exception:                                          # noqa: BLE001 - without pyvista there is no 3D view at all
    vg = vm = None

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_EXT = (".gpd", ".gpa")
# what a new model keeps from the one it replaces: the settings that do not depend on the size or the bodies of the model
KEPT_ON_IMPORT = ("sun", "ambient", "render", "output", "anim")
# places for the sun: (name, latitude, longitude, IANA time zone, the usual offset from UTC in hours when the zone database is not there)
PLACES = [("Mesa, Arizona", 33.415, -111.832, "America/Phoenix", -7.0), ("Phoenix, Arizona", 33.449, -112.074, "America/Phoenix", -7.0),
          ("Tucson, Arizona", 32.222, -110.975, "America/Phoenix", -7.0), ("Flagstaff, Arizona", 35.198, -111.651, "America/Phoenix", -7.0),
          ("Los Angeles", 34.052, -118.244, "America/Los_Angeles", -8.0), ("Seattle", 47.606, -122.332, "America/Los_Angeles", -8.0),
          ("Denver", 39.739, -104.990, "America/Denver", -7.0), ("Chicago", 41.878, -87.630, "America/Chicago", -6.0),
          ("New York", 40.713, -74.006, "America/New_York", -5.0), ("Honolulu", 21.307, -157.858, "Pacific/Honolulu", -10.0),
          ("London", 51.507, -0.128, "Europe/London", 0.0), ("Paris", 48.857, 2.352, "Europe/Paris", 1.0), ("Berlin", 52.520, 13.405, "Europe/Berlin", 1.0),
          ("Dubai", 25.205, 55.271, "Asia/Dubai", 4.0), ("Mumbai", 19.076, 72.878, "Asia/Kolkata", 5.5), ("Singapore", 1.352, 103.820, "Asia/Singapore", 8.0),
          ("Tokyo", 35.682, 139.692, "Asia/Tokyo", 9.0), ("Sydney", -33.869, 151.209, "Australia/Sydney", 10.0)]
CUSTOM_PLACE = "Custom (typed below)"
PLACE_TOL = 0.02                                           # degrees: typed numbers this close to a place in the list are that place
PREVIEW_PX = [("Screen size", 0), ("1280 px", 1280), ("1920 px", 1920), ("2560 px", 2560), ("3840 px", 3840), ("Same as the render picture", -1), ("Custom", -2)]
BIG_PICTURE_MP = 60.0                                      # a picture with more megapixels than this gets no thumbnail in the panel (it is still saved)
MAX_SIDE = 1000000                                         # the picture-size boxes stop here only because a box needs a top; the computer's memory is the real limit
SIZES = [("1280 x 720", 1280, 720), ("1920 x 1080", 1920, 1080), ("800 x 600", 800, 600), ("1080 x 1080 (square)", 1080, 1080),
         ("3840 x 2160 (4K)", 3840, 2160), ("7680 x 4320 (8K)", 7680, 4320), ("11520 x 6480 (12K)", 11520, 6480), ("13440 x 7560 (14K)", 13440, 7560),
         ("15360 x 8640 (16K)", 15360, 8640), ("19200 x 10800 (20K)", 19200, 10800), ("Custom", 0, 0)]
QUALITY = [("Draft (fast, grainy)", 32), ("Normal", 128), ("High", 512), ("Very high", 2048), ("Ultra 4096 (slow)", 4096), ("Ultra+ 8192 (slower)", 8192), ("Maximum 16384 (very slow)", 16384), ("Custom", None)]      # Custom: any number of samples, typed in the box; it has no number of its own
MAX_SPP = 2147483647                                                    # the largest number a spin box holds: no limit of ours


def mitsuba_ok():
    return importlib.util.find_spec("mitsuba") is not None


def clock_now():
    """This computer's date and time, with its offset from UTC (a function of its own so that a test can set the clock)."""
    return datetime.now().astimezone()


def zone_offset(zone, usual, y, mo, d, hh, mm):
    """Hours from UTC of time zone `zone` at that date and clock time (daylight saving included); `usual` when the computer has no zone database."""
    try:
        from zoneinfo import ZoneInfo
        off = datetime(y, mo, d, hh, mm, tzinfo=ZoneInfo(zone)).utcoffset()
        return off.total_seconds() / 3600.0 if off is not None else usual
    except Exception:  # noqa: BLE001
        return usual


BIG_CSS = ("QPushButton { background:#0e7f86; color:white; font-size:15px; font-weight:bold; border:none; border-radius:8px; margin:4px 2px; }"
           "QPushButton:hover { background:#12949c; } QPushButton:disabled { background:#b9c4cc; color:#eef2f4; }"
           "QPushButton:!checked:checkable { background:white; color:#0e7f86; border:2px solid #0e7f86; }"
           "QPushButton:checked:checkable { background:#0e7f86; color:white; }")


def big_button(text, checkable=False):
    """The full-width teal button of a stage (Previs / Preview / Render) - like Solve in the simulation panels."""
    b = QPushButton(text)
    b.setMinimumHeight(44)
    b.setCheckable(checkable)
    b.setStyleSheet(BIG_CSS)
    return b


def note_label(text):
    n = QLabel(text)
    n.setWordWrap(True)
    n.setStyleSheet("color:#53647c; font-size:11px; padding:0 4px;")
    return n


class ElidedLabel(QLabel):
    """One line of text that is cut with ... when the panel is narrower than it (the whole text is the tooltip).  It never asks for the width of its text,
    so a long part name (one word, nothing to wrap at) cannot make the Properties panel wider."""

    def __init__(self, text="", mode=Qt.TextElideMode.ElideMiddle, bold=False, css=""):
        super().__init__()
        self._full, self._mode = str(text), mode
        self.setToolTip(self._full)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        if bold:
            f = self.font()
            f.setBold(True)
            self.setFont(f)
        if css:
            self.setStyleSheet(css)

    def full_text(self):
        return self._full

    def sizeHint(self):
        return QSize(60, self.fontMetrics().height() + 4)

    def minimumSizeHint(self):
        return QSize(0, self.fontMetrics().height() + 4)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setFont(self.font())
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.fontMetrics().elidedText(self._full, self._mode, self.width()))


def bodies_text(n):
    return f"{n} body" if n == 1 else f"{n} bodies"


def dspin(lo, hi, val, step=1.0, dec=2, w=84):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setValue(val)
    s.setFixedWidth(w)
    s.setKeyboardTracking(False)
    return s


class LenSpin(QDoubleSpinBox):
    """A length box: its value is always in millimetres, but it is shown and typed in the program's unit (File > Units)."""

    def textFromValue(self, v):
        d = unitctl.to_disp(v)
        return unitctl.num(round(d, 2 if abs(d) >= 10 else 3), 9)        # a hundredth is plenty for a camera, a light or a floor

    def valueFromText(self, t):
        try:
            return unitctl.from_disp(float(t.replace(",", ".").split()[0]))
        except (ValueError, IndexError):
            return self.value()

    def refresh_unit(self):
        self.lineEdit().setText(self.textFromValue(self.value()))


def dlen(lo, hi, val, step=10.0, w=92):
    s = LenSpin()
    s.setRange(lo, hi)
    s.setDecimals(6)
    s.setSingleStep(step)
    s.setValue(val)
    s.setFixedWidth(w)
    s.setKeyboardTracking(False)
    return s


def slider(val, lo=0, hi=100):
    s = QSlider(Qt.Orientation.Horizontal)
    s.setRange(lo, hi)
    s.setValue(int(val))
    return s


def color_button(rgb, tip=""):
    """A small colour swatch (it has no text, so its tooltip says what it colours)."""
    b = QPushButton()
    b.setFixedSize(46, 22)
    if tip:
        b.setToolTip(tip)
    set_button_color(b, rgb)
    return b


def set_button_color(b, rgb):
    c = QColor(*[int(round(max(0, min(1, x)) * 255)) for x in rgb])
    b.setStyleSheet(f"background:{c.name()}; border:1px solid #555;")


def pick_color(parent, rgb):
    c = QColorDialog.getColor(QColor(*[int(round(x * 255)) for x in rgb]), parent, "Colour")
    return [c.redF(), c.greenF(), c.blueF()] if c.isValid() else None


def row(*widgets):
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    for x in widgets:
        h.addWidget(x)
    h.addStretch(1)
    return w


# ---- the helpers of the Previs 3D view (cameras, sun, spot light, ground grid, move handles) are drawn the way Blender draws them: vis_glyphs.py builds them,
# vis_move.py moves them with the mouse.


class KeyframeSlider(QSlider):
    """The scrub slider with a diamond for every keyframe (a ticked camera); clicking near a diamond jumps to it."""
    jumped = None

    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.marks = []                                      # positions 0..1
        self.setMinimumHeight(28)

    def x_of(self, u):
        m = 10
        return m + (self.width() - 2 * m) * u

    def paintEvent(self, ev):
        super().paintEvent(ev)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor("#e8590c"))
        p.setPen(QPen(QColor("#ffffff"), 1))
        for u in self.marks:
            x, y = self.x_of(u), 5
            from PyQt6.QtGui import QPolygonF
            from PyQt6.QtCore import QPointF
            p.drawPolygon(QPolygonF([QPointF(x, y - 4), QPointF(x + 4, y), QPointF(x, y + 4), QPointF(x - 4, y)]))

    def mousePressEvent(self, ev):
        for i, u in enumerate(self.marks):
            if abs(ev.position().x() - self.x_of(u)) <= 6 and ev.position().y() < 12 and self.jumped is not None:
                self.jumped(i)
                return
        super().mousePressEvent(ev)


class FrameOverlay(QWidget):
    """Darkens what is outside the picture frame (the shape of the output) on top of the 3D view; mouse clicks pass through."""

    def __init__(self, parent, aspect_fn):
        super().__init__(parent)
        self.aspect_fn = aspect_fn
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        parent.installEventFilter(self)
        self.hide()

    def eventFilter(self, obj, ev):
        if obj is self.parent() and ev.type() == ev.Type.Resize:
            self.setGeometry(0, 0, obj.width(), obj.height())
        return False

    def frame_rect(self):
        W, H = self.width(), self.height()
        a = max(0.05, float(self.aspect_fn()))
        w, h = (W, W / a) if W / a <= H else (H * a, H)
        return (W - w) / 2, (H - h) / 2, w, h

    def paintEvent(self, _ev):
        x, y, w, h = self.frame_rect()
        p = QPainter(self)
        shade = QColor(20, 24, 32, 120)
        W, H = self.width(), self.height()
        p.fillRect(0, 0, W, int(y), shade)
        p.fillRect(0, int(y + h), W, H - int(y + h), shade)
        p.fillRect(0, int(y), int(x), int(h), shade)
        p.fillRect(int(x + w), int(y), W - int(x + w), int(h), shade)
        p.setPen(QPen(QColor("#ffffff"), 1.5))
        p.drawRect(int(x), int(y), int(w), int(h))


class SharpOverlay(QWidget):
    """The sharp Preview (Preview pixels): a picture of the Preview made with more pixels than the view has, shown on top of the live view, scaled to fit.  It lets the
    mouse through and is taken away at the first move, so the live view is always what you work in."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.img = None
        self.hide()

    def show_image(self, img):
        self.img = img
        self.setGeometry(0, 0, self.parent().width(), self.parent().height())
        self.show()
        self.update()

    def clear(self):
        self.img = None
        self.hide()

    def paintEvent(self, _ev):
        if self.img is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.drawImage(self.rect(), self.img)


class ViewOverlay(QWidget):
    """On top of the Previs 3D view, mouse clicks pass through: Blender's axis gizmo (which way the view looks), a line of hints at the bottom, and the name of the axis
    a move is locked to at the top."""

    def __init__(self, parent, win):
        super().__init__(parent)
        self.win = win
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        parent.installEventFilter(self)
        self.hide()

    def eventFilter(self, obj, ev):
        if obj is self.parent() and ev.type() == ev.Type.Resize:
            self.setGeometry(0, 0, obj.width(), obj.height())
        return False

    def paintEvent(self, _ev):
        win = self.win
        if win.pl is None or vg is None:
            return
        W, H = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = QFont(self.font())
        f.setPointSize(9)
        p.setFont(f)
        p.setPen(QColor("#4b5a76"))
        p.drawText(QRectF(14, H - 30, W - 28, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, win.hint_text())
        note = win.axis_note
        if note is not None:
            col = QColor.fromRgbF(*[c * 0.72 for c in vg.AXIS_RGB[note[0]]])
            f.setBold(True)
            f.setPointSize(10)
            p.setFont(f)
            p.setPen(col)
            p.drawText(QRectF(0, 12, W, 24), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, note[1])
        try:
            b = vg.Basis.of(win.pl)
        except Exception:  # noqa: BLE001
            return
        cx, cy, Rr = W - 62.0, 70.0, 34.0
        items = []
        for i in range(3):
            for sgn in (1, -1):
                v = np.eye(3)[i] * sgn
                items.append((-float(v @ b.fw), i, sgn, QPointF(cx + Rr * float(v @ b.rt), cy - Rr * float(v @ b.up))))
        items.sort(key=lambda t: t[0])                                  # the ones behind first
        for _d, i, sgn, pt in items:
            col = QColor.fromRgbF(*vg.AXIS_RGB[i])
            if sgn > 0:
                p.setPen(QPen(col, 2.2))
                p.drawLine(QPointF(cx, cy), pt)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawEllipse(pt, 9.5, 9.5)
                p.setPen(QColor("#111111"))
                g = QFont(self.font())
                g.setPointSize(8)
                g.setBold(True)
                p.setFont(g)
                p.drawText(QRectF(pt.x() - 9, pt.y() - 9, 18, 18), Qt.AlignmentFlag.AlignCenter, vg.AXIS_NAMES[i])
            else:
                p.setPen(QPen(col, 1.4))
                p.setBrush(QColor.fromRgbF(*[min(1.0, c * 0.55 + 0.35) for c in vg.AXIS_RGB[i]]))
                p.drawEllipse(pt, 7, 7)


class RenderStudio(QMainWindow):
    def __init__(self, path=None, shell=None, src_widget=None, gpr=None, folder=None):
        super().__init__()
        self.shell = shell                                  # the modeller's main window when this is one of its tabs
        self.embedded = shell is not None or src_widget is not None or gpr is not None or folder is not None
        self.kind = "render"
        self.src_tab = src_widget
        self.setWindowTitle("Visualize")
        self.resize(1480, 900)
        self.proj = None
        self.bodies, self.meshes = [], []
        self.proj_path = None                                # the project folder (.gpv) once saved
        self.orig_path = None                                # the file the model was read from (only for 'Update from original')
        self.candidate = None                                # the part / assembly that was on screen when this tab was made: Import lists it first
        self.src_name = ""                                   # what the model is called on screen ("bracket.gpd", or the tab's name when unsaved)
        self.snapshot = None                                 # JSON of a model that was never saved, kept so the project can still be saved
        self.repack = False                                  # the model was read again: the project's copy is renewed at the next save
        self.snapshot_ext = None                             # ".gpd" / ".gpa": what the snapshot is (there is no file name to tell by)
        self.block_model = False                             # a Workbench block: the model is the part / assembly wired into the block, not chosen here
        self.wb = None                                       # what the block answers (attach_workbench): model() -> the wired part / assembly, same(item), take(item)
        self._block_loading = False                          # the block itself is putting a model in (its Refresh)
        self.dirty = False
        self.busy = False
        self.proc = None
        self.tmp = tempfile.mkdtemp(prefix="gpd_studio_")
        self.cur_cam = -1
        self.mode = "previs"                                 # previs | preview
        self.view_cam = -1                                   # -1: free view; i: looking through camera i; -2: along the video path
        self.scrub_t = 0.0                                   # 0..1 along the video track
        self.play_dir = 1
        self._path = (None, [])
        self.results = []
        self.play_timer = QTimer(self)
        self.play_timer.setInterval(66)
        self.play_timer.timeout.connect(self.play_step)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self.flush_redraw)
        self.pending = None                                  # what the next redraw has to do: None (a whole scene) | "helpers" | "lights" | "scene"
        self.hold = 0                                        # above 0 while a slider is held: nothing is redrawn until it is let go
        self.queue = []                                      # what the Render button still has to do after the one that runs now
        self.cfgs = []                                       # [(id, name)] of the configurations of the model (cfg_model.py); the box in the Scene step lists them
        self.cfg_shown = None                                # the name of the configuration the bodies on screen are in
        self.cfg_batch = None                                # "Render every configuration" is running: {"orig": the configuration to go back to}
        self.cfg_prefix = ""                                 # while "Render every configuration" runs: the configuration the pictures are of (part of their file names)
        self.cfg_gone = None                                 # the configuration the project chose that the model no longer has (said once when it is opened)
        self.helper_by_group = {}                            # group key -> the names of its actors (see draw_helpers)
        self.drag_keys = set()                               # the helper groups a drag has changed since they were last drawn
        self.drag_last = 0.0
        self.drag_timer = QTimer(self)
        self.drag_timer.setSingleShot(True)
        self.drag_timer.setInterval(16)
        self.drag_timer.timeout.connect(self.drag_flush)
        self.px_timer = QTimer(self)                         # Preview pixels: the sharp picture is made when the view has been still for a moment
        self.px_timer.setSingleShot(True)
        self.px_timer.setInterval(450)
        self.px_timer.timeout.connect(self.sharp_now)
        self.px_label = None
        self.px_off = False                                  # the sharp picture failed once: it stays off until the setting is changed
        self.sel = ("cam", 0)                                # what is selected in the 3D view: ("cam", i) a camera, ("tgt", i) its target, ("spot",) the spot light, ("spt",) its aim, ("sun",)
        self.move_on = True                                  # the Move switch of the view: off, a drag cannot move anything
        self.scene_info = None                               # what the helpers need from the last full draw: the middle and size of the model, the sun's direction, the ground
        self.helper_names = []                               # the helpers (grid, cameras, lights) are named actors, so they can be drawn again alone
        self.hot = None                                      # the part of the move handles under the mouse
        self.axis_note = None                                # (axis, text) while a move is locked to an axis
        self.drag_text = None                                # what a drag in progress says in the hint line
        self.top = self.mover = self.ed = None
        self._view_key = None
        self.helper_timer = QTimer(self)
        self.helper_timer.setSingleShot(True)
        self.helper_timer.setInterval(30)
        self.helper_timer.timeout.connect(self.refresh_helpers)

        self.make_view()
        self.make_menus()
        self.make_bottom()
        self.make_props()
        if folder:
            self.open_folder(folder)
        elif gpr:
            self.open_embedded_gpr(gpr)
        elif src_widget is not None:
            self.load_from_widget(src_widget)
            self.finish_open()
        elif path:
            QTimer.singleShot(0, lambda: self.open_any(path))
        self.show_state()

    # ---- what the modeller's tab bar needs (title, dirty flag, save, path, plotter)
    @property
    def path(self):
        return self.proj_path

    @property
    def plotter(self):
        return self.pl

    def title(self):
        if self.proj_path:                               # a project tab is named after its folder, without the extension (as the simulations are)
            return os.path.splitext(os.path.basename(self.proj_path.rstrip("/\\")))[0]
        if self.proj and self.src_name:
            return "Visualize - " + os.path.splitext(self.src_name)[0]
        return "Visualize"

    def is_dirty(self):
        return bool(self.dirty)

    def save(self, as_new=False):
        return self.save_project(as_new)

    def update_all(self):
        self.draw_scene()

    def set_title(self):
        t = self.title()
        want = ("* " if self.dirty else "") + (t if self.embedded or t.startswith("Visualize") else "Visualize - " + t)
        if want == self.windowTitle():                       # nothing to say again: every letter typed in a box of this window comes here, and the program's answer
            return                                           # (all the tab titles, the recent list, the session file) is for a change of the title only
        self.setWindowTitle(want)
        if self.shell is not None:
            try:
                self.shell.refresh_titles()
            except Exception:
                pass

    def alive(self, w):
        if w is None:
            return False
        try:
            w.title()
            return self.shell is None or self.shell.tabs.indexOf(w) >= 0
        except RuntimeError:
            return False

    def source_widget(self):
        """The part / assembly tab the model was read from, if it is still open (or can be opened); None otherwise.  Only 'read it again'
        uses it: the project works from its own copy."""
        if self.alive(self.src_tab):
            return self.src_tab
        p = self.orig_path
        if self.shell is None or not p or not os.path.exists(p):
            return None
        here = self.shell.tabs.indexOf(self)
        w = self.shell.open_path(p)
        if here >= 0:
            self.shell.tabs.setCurrentIndex(here)
        self.src_tab = w
        return w

    def load_from_widget(self, w, cfg=None):
        """The model of an open part / assembly tab as it is on screen now - saved or not (cfg: the configuration to show, see rs.load_bodies)."""
        bodies = rs.bodies_from_widget(w, cfg)
        path = getattr(w, "path", None) or ""
        name = os.path.basename(path) if path else self.tab_name(w)
        snap = None if path else (w.asm.to_json() if hasattr(w, "asm") else w.doc.to_json())
        self.set_bodies(bodies, path, name)
        self.orig_path = path or None
        self.snapshot = snap

    def tab_name(self, w):
        try:
            t = str(w.title()).strip().rstrip("*").strip()
        except Exception:
            t = ""
        return t or ("Assembly" if hasattr(w, "asm") else "Part")

    def open_folder(self, folder):
        """Opens a project folder: the model is read from the project's own copy."""
        folder = os.path.abspath(folder)
        proj = vp.read(folder)
        src = vp.source_file(folder, proj)
        if not os.path.exists(src):
            raise ValueError(f"the project's copy of the model is missing: {src}")
        self.load_model(src, proj.get("config"))
        self.orig_path = proj.get("orig") or None
        self.src_name = os.path.basename(self.orig_path or src)
        proj["source"] = src
        self.merge_project(proj)
        self.proj["orig"] = proj.get("orig") or ""
        self.proj_path = folder
        self.src_tab = None
        self.finish_open()

    def open_embedded_gpr(self, path):
        proj = rs.load_project(path)
        src = proj.get("source", "")
        if src and not os.path.isabs(src):
            src = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(path)), src))
        if not src or not os.path.exists(src):
            raise ValueError(f"the model of this render project was not found: {src}")
        live = None
        if self.shell is not None:
            i = self.shell.find_tab(src)
            live = self.shell.tabs.widget(i) if i is not None else None
        if live is not None:
            self.load_from_widget(live)
            self.src_tab = live
        else:
            self.load_model(src)
        self.merge_project(proj)
        self.proj_path = path
        self.finish_open()

    def merge_project(self, proj):
        base = self.proj
        for k, v in proj.items():
            if k in ("appearance", "source_look", "look_over", "look_groups", "look_seen", "source", "config"):
                continue                                      # the looks: what the part gives is read again, what was set here is carried (below)
            base[k] = {**base[k], **v} if isinstance(v, dict) and isinstance(base.get(k), dict) else v
        rs.carry_looks(base, proj, self.bodies)

    def original(self):
        """Where 'Update from original' reads from: ("tab", widget) while the part / assembly is open, ("file", path) while its file exists,
        (None, None) when there is nothing to read again (the project still has its own copy)."""
        if self.alive(self.src_tab):
            return "tab", self.src_tab
        p = self.orig_path
        if p and self.shell is not None:
            i = self.shell.find_tab(p)
            if i is not None:
                self.src_tab = self.shell.tabs.widget(i)
                return "tab", self.src_tab
        if p and os.path.isfile(p):
            return "file", p
        return None, None

    def refresh_model(self):
        """Reads the part / assembly again (it may have changed); looks, lights and cameras stay."""
        if self.proj is None:
            return
        how, src = self.original()
        if how is None:
            where = f"\n\n{self.orig_path}" if self.orig_path else ""
            QMessageBox.information(self, "Update from original", "The original part or assembly is not open and its file was not found, so there is "
                                    f"nothing to read again.{where}\n\nThe project keeps working on its own copy. To use another model, press Import source...")
            return
        self.pull_from_controls()
        keep = (copy.deepcopy(self.proj), self.bodies, self.meshes, self.src_name, self.snapshot, self.orig_path)
        try:
            want = keep[0].get("config")                      # the configuration chosen here stays (found by its id: a rename in the part is followed)
            if how == "tab":
                self.load_from_widget(src, want)
            else:
                self.load_model(src, want)
                self.orig_path = src
        except Exception as ex:
            self.proj, self.bodies, self.meshes, self.src_name, self.snapshot, self.orig_path = keep
            self.refresh_source_label()
            QMessageBox.warning(self, "Update from original", f"Could not read the model again: {ex}")
            return
        self.merge_project(keep[0])
        self.repack = True
        self.finish_open(keep_cam=True)
        self.dirty = True
        self.set_title()
        gone = self.cfg_gone
        self.statusBar().showMessage(f"Updated from {self.src_name}: {bodies_text(len(self.bodies))}. The looks, lights and cameras were kept." + (
            f" The configuration {gone.get('name')} is no longer in the model: it is shown as the model is." if gone else ""))

    @classmethod
    def open_file(cls, shell, path):
        return cls(shell=shell, gpr=path)

    def shutdown(self):
        """Called when the tab is closed: stops a running render."""
        try:
            if self.proc is not None:
                self.proc.kill()
        except Exception:
            pass
        try:
            if self.pl is not None:
                self.pl.close()
        except Exception:
            pass

    # ================================================================ window parts
    def make_view(self):
        holder = QWidget()
        lay = QVBoxLayout(holder)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        # top bar: which camera the view looks through
        top = QWidget()
        top.setStyleSheet("background:#eef2f6;")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(8, 3, 8, 3)
        self.mode_lbl = QLabel("Previs")
        self.mode_lbl.setStyleSheet("font-weight:bold; color:#0e7f86;")
        self.vw_cam = QComboBox()
        self.vw_cam.setMinimumWidth(180)
        self.vw_cam.activated.connect(lambda i: self.set_view(i - 1))
        tl.addWidget(self.mode_lbl)
        tl.addStretch(1)
        tl.addWidget(QLabel("View:"))
        tl.addWidget(self.vw_cam)
        lay.addWidget(top)
        self.pl = None
        self.overlay = None
        self.sharp = None
        self.px_busy = False
        self.nav = self.navview = None                           # nav: the mouse hook (the tabbed window's Flip zoom talks to it), navview: what it turns about
        if QtInteractor is None:
            lay.addWidget(QLabel("The 3D view needs the pyvista and pyvistaqt packages, which were not found."))
        else:
            try:
                self.pl = QtInteractor(holder)
                w = self.pl.interactor if hasattr(self.pl, "interactor") else self.pl
                lay.addWidget(w, 1)
                self.pl.set_background(vg.BG_BOTTOM, top=vg.BG_TOP)    # the soft light gradient (Blender's light look)
                if navview is not None:
                    try:                                               # the part window's mouse: middle drag turns about a feature of the model, the wheel zooms to the cursor
                        self.navview = navview.attach(self.pl, say=lambda m: self.statusBar().showMessage(str(m)[:300]))
                        self.nav = self.navview.hook
                    except Exception:                                  # noqa: BLE001
                        self.nav = self.navview = None
                self.overlay = FrameOverlay(w, lambda: self.proj["render"]["width"] / max(1, self.proj["render"]["height"]) if self.proj else 1.5)
                self.sharp = SharpOverlay(w)                           # Preview pixels: under the frame, above the live view
                self.sharp.stackUnder(self.overlay)
                w.installEventFilter(self)
                self.make_move_tools(w)
            except Exception as ex:
                self.pl = None
                lay.addWidget(QLabel(f"The 3D view could not start: {ex}"))
        # bottom bar: the video track
        self.scrub_bar = QWidget()
        self.scrub_bar.setStyleSheet("background:#eef2f6;")
        sl = QHBoxLayout(self.scrub_bar)
        sl.setContentsMargins(8, 3, 8, 3)
        self.sc_prev = QPushButton("⏮")
        self.sc_rev = QPushButton("◀")
        self.sc_play = QPushButton("▶")
        self.sc_next = QPushButton("⏭")
        for b, tip in ((self.sc_prev, "Previous keyframe"), (self.sc_rev, "Play backwards"), (self.sc_play, "Play"), (self.sc_next, "Next keyframe")):
            b.setFixedWidth(36)
            b.setToolTip(tip)
        self.sc_slider = KeyframeSlider()
        self.sc_slider.setRange(0, 1000)
        self.sc_slider.jumped = lambda i: self.goto_key(i)
        self.sc_time = QLabel("0.0 s / 0.0 s")
        self.sc_frame = QLabel("")
        self.sc_prev.clicked.connect(lambda _=False: self.step_key(-1))
        self.sc_next.clicked.connect(lambda _=False: self.step_key(1))
        self.sc_rev.clicked.connect(lambda _=False: self.play_toggle(-1))
        for b in (self.sc_prev, self.sc_rev, self.sc_play, self.sc_next):
            sl.addWidget(b)
        sl.addWidget(self.sc_slider, 1)
        sl.addWidget(self.sc_time)
        sl.addWidget(self.sc_frame)
        lay.addWidget(self.scrub_bar)
        self.scrub_bar.hide()
        self.sc_play.clicked.connect(lambda _=False: self.play_toggle(1))
        self.sc_slider.valueChanged.connect(lambda v: self.scrub_to(v / 1000.0, from_ui="bar"))
        self.view_page, self.empty = holder, None
        self.empty = ui_kit.EmptyState(
            "Show a part or an assembly",
            "Visualize makes lit pictures and videos of a model, with a sun, a floor and cameras. It works on its own copy, "
            "so the original is never changed.\n\nYou can also drop a part (.gpd), an assembly (.gpa) or a Visualize project folder here.",
            [("Import part or assembly...", self.import_source), ("Open Visualize project...", self.open_project_dialog)])
        self.empty.setAcceptDrops(True)
        self.empty.installEventFilter(self)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(holder)
        self.setCentralWidget(self.stack)

    def eventFilter(self, obj, ev):
        """Files dropped on the guidance page are imported here (anywhere else the program opens them as their own tabs)."""
        sh = getattr(self, "sharp", None)
        if sh is not None and obj is sh.parent():                          # the live view: a press, a turn of the wheel, a key or a resize takes the sharp picture away
            t = ev.type()
            if t in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.Wheel, QEvent.Type.KeyPress, QEvent.Type.Resize):
                self.sharp_hide()
            if t in (QEvent.Type.MouseButtonRelease, QEvent.Type.Wheel, QEvent.Type.KeyRelease, QEvent.Type.Resize):
                self.px_schedule()
            return False
        if obj is getattr(self, "empty", None) and ev.type() in (QEvent.Type.DragEnter, QEvent.Type.Drop):
            paths = [u.toLocalFile() for u in ev.mimeData().urls() if u.isLocalFile()] if ev.mimeData().hasUrls() else []
            good = [q for q in paths if self.can_take(q)]
            if good:
                ev.acceptProposedAction()
                if ev.type() == QEvent.Type.Drop:
                    QTimer.singleShot(0, lambda q=good[0]: self.take_path(q))       # after the drop is over (a message may be shown)
                return True
        return super().eventFilter(obj, ev)

    @staticmethod
    def can_take(path):
        return bool(path) and (path.lower().endswith(MODEL_EXT) and os.path.isfile(path)
                               or os.path.isfile(os.path.join(path, vp.MARKER)))

    def take_path(self, path):
        """A part, an assembly or a Visualize project folder, from a drop or a file dialog."""
        if os.path.isdir(path):
            sh = self.shell
            if sh is not None and hasattr(sh, "open_project_folder"):
                i = sh.find_tab(path)
                if i is not None and sh.tabs.widget(i) is not self:
                    sh.tabs.setCurrentIndex(i)                              # it is open already: go to it
                    return True
                if self.proj is not None:
                    return sh.open_project_folder(path) is not None        # this tab is in use: the project gets its own tab
            ok = self.open_any(path)
            if ok and sh is not None and hasattr(sh, "note_recent"):
                sh.note_recent(self)
            return ok
        return self.import_file(path)

    def showEvent(self, ev):
        super().showEvent(ev)
        if getattr(self, "props_dock", None) is not None:    # coming back to the tab: the original may have been closed or opened meanwhile
            self.show_state()

    def show_state(self):
        """The guidance page and nothing else while there is no model; the view, the panel and the bar's commands once there is one."""
        have = self.proj is not None
        if getattr(self, "stack", None) is not None:
            self.stack.setCurrentWidget(self.view_page if have else self.empty)
            self.props_dock.setVisible(have)
            self.step_bar.setVisible(have)
        self.setEnabled_props(have)
        how = self.original()[0] if have else None
        for key, b in getattr(self, "bar_buttons", {}).items():
            if key != "guide":
                b.setVisible(have)                           # one place for each command: the guidance page has Import while it is up
        b = getattr(self, "bar_buttons", {}).get("update")
        if b is not None and self.wb is not None:
            b.setVisible(False)                              # (in a Workbench block Import does this: the wire is the source)
            b = None
        if b is not None:
            b.setEnabled(how is not None)
            b.setToolTip("Reads the part / assembly again as it is now; the looks, lights and cameras stay." if how else
                         "The model of this block comes from the part or assembly wired into its Model cell: press Refresh on that cell in the Workbench." if self.block_model else
                         "The original is not open and its file was not found. The project works on its own copy; Import source... takes another model.")
        self.refresh_bar()

    def make_menus(self):
        def act(menu, text, fn, key=None):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.triggered.connect(lambda _=False: fn())
            menu.addAction(a)
            return a
        fm = self.menuBar().addMenu("File")
        emb = self.embedded
        if not emb:
            act(fm, "Import part or assembly...", self.import_source, "Ctrl+O")
            act(fm, "Open Visualize project...", self.open_project_dialog)
            fm.addSeparator()
        else:
            self.a_reread = act(fm, "Read the part / assembly again", self.refresh_model)
            self.a_sep_reread = fm.addSeparator()
        act(fm, "Export general settings...", self.export_settings)
        act(fm, "Import general settings...", self.import_settings)
        act(fm, "Export cameras...", self.export_cameras)
        act(fm, "Import cameras...", self.import_cameras)
        fm.addSeparator()
        self.a_save = act(fm, "Save Visualize project", self.save_project, None if emb else "Ctrl+S")
        self.a_save_as = act(fm, "Save Visualize project as...", lambda: self.save_project(True), None if emb else "Ctrl+Shift+S")
        if not emb:
            fm.addSeparator()
            act(fm, "Quit", self.close)
        rm = self.menuBar().addMenu("Render")
        self.a_prev = act(rm, "Still preview of the selected camera (fast)", lambda: self.start_render("preview"), "F5")
        self.a_sel = act(rm, "Render the selected camera", lambda: self.start_render("selected"), "F11")
        self.a_all = act(rm, "Render all cameras", lambda: self.start_render("all"), "F12")
        self.a_cfgs = act(rm, "Render every configuration (the selected camera)", self.render_every_config)
        self.a_cfgs.setEnabled(False)
        rm.addSeparator()
        self.a_vprev = act(rm, "Preview video (fast)", lambda: self.start_render("video_preview"))
        self.a_video = act(rm, "Render video", lambda: self.start_render("video"), "Ctrl+F12")
        rm.addSeparator()
        self.a_stop = act(rm, "Stop", self.stop_render, "Esc")
        self.a_stop.setEnabled(False)
        hm = self.menuBar().addMenu("Help")
        act(hm, "Guide", self.show_guide, "F1")
        self.menus = {"file": fm, "render": rm, "help": hm}
        if emb:
            self.make_bar()

    def make_bar(self):
        """As a tab of the program: the menu bar is replaced by one bar, like the bar of the Truss and simulation tabs - what this is and which
        model, then the project and render commands as drop-down buttons.  The same actions (and their shortcuts) stay."""
        bar = QWidget()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(6, 5, 6, 5)
        lay.setSpacing(8)
        lay.addWidget(ui_kit.kind_chip("Visualize", "#7c4dcc"))
        self.bar_lbl = QLabel("")
        self.bar_lbl.setStyleSheet(f"color:{ui_kit.MUTED};")
        lay.addWidget(self.bar_lbl, 1)
        self.bar_buttons = {}
        b = QPushButton("Import source...")
        b.setToolTip("Shows another part or assembly in this tab: one that is open, or a file. The sun, picture and output settings stay.")
        b.clicked.connect(lambda _=False: self.import_source())
        lay.addWidget(b)
        self.bar_buttons["import"] = b
        b = QPushButton("Update from original")
        b.clicked.connect(self.refresh_model)
        lay.addWidget(b)
        self.bar_buttons["update"] = b
        for key, text, tip in (("file", "Project ▾", "Save the Visualize project, export / import its settings and cameras"),
                               ("render", "Render ▾", "Still pictures and videos of the cameras")):
            tb = QToolButton()
            tb.setText(text)
            tb.setToolTip(tip)
            tb.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            tb.setMenu(self.menus[key])
            ui_kit.menu_button(tb)
            lay.addWidget(tb)
            self.bar_buttons[key] = tb
        g = QPushButton("Guide")
        g.setToolTip("How Previs, Preview and Render work (F1)")
        g.clicked.connect(self.show_guide)
        lay.addWidget(g)
        self.bar_buttons["guide"] = g
        for m in self.menus.values():                        # the shortcuts keep working without the menu bar
            self.addActions(m.actions())
        ui_kit.top_bar(self, bar)                             # (the menu bar is hidden, not replaced: its menus are what the buttons show)
        for a in (getattr(self, "a_reread", None), getattr(self, "a_sep_reread", None)):
            if a is not None:
                a.setVisible(False)                           # one place for each command: the bar's "Update from original" does this
        self.refresh_bar()

    def refresh_bar(self):
        lb = getattr(self, "bar_lbl", None)
        if lb is None:
            return
        name = self.src_name if getattr(self, "proj", None) else ""
        if not name:
            lb.setText("No model yet")
        elif getattr(self, "proj_path", None):
            lb.setText(f"of <b>{name}</b> (the copy in the project)")
        elif getattr(self, "snapshot", None):
            lb.setText(f"of <b>{name}</b> (not saved yet)")
        else:
            lb.setText(f"of <b>{name}</b>")

    def make_props(self):
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.steps = ui_kit.StepStack()                       # one panel at a time: the step chosen in the ribbon
        lay.addWidget(self.steps)
        # ---- scene
        self.s_scene = StepPage("Scene")
        self.src_lbl = QLabel("(nothing open)")
        self.src_lbl.setWordWrap(True)
        self.s_scene.form.addRow(self.src_lbl)
        self.cfg_combo = QComboBox()
        self.cfg_combo.setToolTip("Which configuration of the part or assembly is shown and rendered. It is kept in the project by the configuration's id, so a rename in the model is followed.\n"
                                  "Update from original and the project's copy keep this choice.")
        self.cfg_combo.activated.connect(lambda i: self.set_config(self.cfg_combo.itemText(i)))
        self.cfg_lbl = QLabel("Configuration")
        self.s_scene.form.addRow(self.cfg_lbl, self.cfg_combo)
        self.cfg_lbl.hide()
        self.cfg_combo.hide()
        self.up_combo = QComboBox()
        self.up_combo.addItems(["+Z", "-Z", "+Y", "-Y", "+X", "-X"])
        self.up_combo.setToolTip("Which direction of the model is UP.  The floor is flat, perpendicular to it.  Change it to stand the model on "
                                 "another side (a part drawn on the Front plane may need +Y).")
        self.up_combo.currentTextChanged.connect(self.up_changed)
        self.s_scene.form.addRow("Up direction of the model", self.up_combo)
        self.steps.add_page("scene", self.s_scene)
        # ---- appearance
        self.s_app = StepPage("Appearance")
        self.app_host = QWidget()
        self.app_lay = QVBoxLayout(self.app_host)
        self.app_lay.setContentsMargins(0, 0, 0, 0)
        self.s_app.form.addRow(self.app_host)
        self.steps.add_page("appearance", self.s_app)
        # ---- sun
        self.s_sun = StepPage("Sun and sky")
        f = self.s_sun.form
        self.sun_on = QCheckBox("Sun and sky light")
        self.sun_shadows = QCheckBox("Sun shadows (off = soft sky light only)")
        self.sun_now = QPushButton("Use this computer's date and time now")
        self.sun_now.setToolTip("Sets the date, the time and the UTC offset from this computer's clock.")
        self.sun_now.clicked.connect(lambda _=False: self.sun_use_now())
        self.sun_date = QDateEdit()
        self.sun_date.setCalendarPopup(True)
        self.sun_date.setDisplayFormat("yyyy-MM-dd")
        self.sun_date.setKeyboardTracking(False)             # typed digits count when you press Enter or leave the box, not at every key
        self.sun_time = QTimeEdit()
        self.sun_time.setDisplayFormat("HH:mm")
        self.sun_time.setKeyboardTracking(False)
        self.sun_place = QComboBox()
        for nm, *_rest in PLACES:
            self.sun_place.addItem(nm)
        self.sun_place.addItem(CUSTOM_PLACE)
        self.sun_place.setToolTip("Choosing a place sets the latitude, the longitude and the UTC offset (daylight saving where the computer knows it).  "
                                  "Typing other numbers below switches this to Custom.")
        self.sun_place.activated.connect(self.place_picked)
        self.sun_tz = dspin(-12, 14, -7, 1, 1)
        self.sun_tz.setToolTip("Hours from UTC of the clock time you give (Arizona = -7, no daylight saving).")
        self.sun_lat = dspin(-90, 90, 33.415, 0.5, 3)
        self.sun_lon = dspin(-180, 180, -111.832, 0.5, 3)
        self.sun_north = dspin(-360, 360, 0, 5, 1)
        self.sun_north.setToolTip("Where north is, as an angle clockwise from the model's +Y direction seen from above.  0 = the model's +Y is north, "
                                  "+X is east.")
        self.sun_int = slider(100, 5, 400)
        self.sun_turb = dspin(2, 10, 3, 0.5, 1)
        self.sun_turb.setToolTip("Haze of the air: 2 clear, 6+ hazy.")
        self.sun_amb = slider(0, 0, 100)
        self.sun_amb.setToolTip("An extra even white light from everywhere (useful with the sun off).")
        self.sun_read = QLabel()
        f.addRow(self.sun_on)
        f.addRow(self.sun_shadows)
        f.addRow(self.sun_now)
        f.addRow("Date", self.sun_date)
        f.addRow("Time", self.sun_time)
        f.addRow("UTC offset (h)", self.sun_tz)
        f.addRow("Place", self.sun_place)
        f.addRow("Latitude", self.sun_lat)
        f.addRow("Longitude", self.sun_lon)
        f.addRow("North direction (deg)", self.sun_north)
        f.addRow("Brightness", self.sun_int)
        f.addRow("Haze", self.sun_turb)
        f.addRow("Even light", self.sun_amb)
        f.addRow(self.sun_read)
        self.steps.add_page("sun", self.s_sun)
        # ---- spot
        self.s_spot = StepPage("Spot light")
        f = self.s_spot.form
        self.sp_on = QCheckBox("Spot light")
        self.sp_pos = [dlen(-1e6, 1e6, 0) for _ in range(3)]
        self.sp_tgt = [dlen(-1e6, 1e6, 0) for _ in range(3)]
        self.sp_pow = slider(50, 1, 300)
        self.sp_cone = dspin(5, 85, 35, 5, 0)
        self.sp_col = color_button([1, 1, 1], "Colour of the spotlight")
        f.addRow(self.sp_on)
        self.len_labels = []
        for text, ws in (("Position x y z (mm)", self.sp_pos), ("Aims at x y z (mm)", self.sp_tgt)):
            lb = QLabel(unitctl.label(text))
            self.len_labels.append((lb, text))
            f.addRow(lb, row(*ws))
        f.addRow("Power", self.sp_pow)
        f.addRow("Cone angle (deg)", self.sp_cone)
        f.addRow("Colour", self.sp_col)
        self.steps.add_page("spot", self.s_spot)
        # ---- floor
        self.s_floor = StepPage("Floor")
        f = self.s_floor.form
        self.fl_on = QCheckBox("Floor")
        self.fl_z = dlen(-1e6, 1e6, 0, 1.0, 84)
        self.fl_z.setToolTip("Height of the floor along the model's up direction (in the program's length unit, File > Units).")
        b1 = QPushButton("At the bottom of the model")
        b1.clicked.connect(self.floor_bottom)
        self.fl_col = color_button([0.6, 0.6, 0.6], "Colour of the floor")
        self.fl_rough = slider(80)
        f.addRow(self.fl_on)
        lb = QLabel(unitctl.label("Height (mm)"))
        self.len_labels.append((lb, "Height (mm)"))
        f.addRow(lb, row(self.fl_z, b1))
        f.addRow("Colour", self.fl_col)
        f.addRow("Roughness", self.fl_rough)
        self.steps.add_page("floor", self.s_floor)
        # ---- cameras
        self.s_cam = StepPage("Cameras")
        f = self.s_cam.form
        self.cam_list = QListWidget()
        self.cam_list.setMaximumHeight(130)
        self.cam_list.currentRowChanged.connect(self.cam_selected)
        self.cam_list.itemChanged.connect(self.cam_renamed)
        self.cam_list.setToolTip("A ticked camera is a keyframe of the video path; the order of the list is the order of the path. Double-click a name to rename it.")

        def small(text, tip, menu=False):
            b_ = QToolButton()
            b_.setText(text)
            b_.setToolTip(tip)
            b_.setFixedSize(30, 28)
            b_.setStyleSheet("QToolButton { border:1px solid #b9c4cc; border-radius:4px; background:white; font-size:14px; } QToolButton:hover { background:#e6efff; }"
                             "QToolButton::menu-indicator { image:none; }")
            if menu:
                b_.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            return b_
        self.cam_add_btn = small("+", "Add a camera: from the view you are looking at, or a standard view", menu=True)
        m_add = QMenu(self.cam_add_btn)
        m_add.addAction("From the current view").triggered.connect(lambda _=False: self.cam_add_view())
        m_add.addSeparator()
        for nm in rs.PRESET_VIEWS:
            m_add.addAction(nm + " view").triggered.connect(lambda _=False, n=nm: self.cam_add_preset(n))
        self.cam_add_btn.setMenu(m_add)
        self.cam_del_btn = small("\u2715", "Delete the selected camera")
        self.cam_del_btn.clicked.connect(self.cam_delete)
        self.cam_up_btn = small("\u25b2", "Move the selected camera up the list")
        self.cam_up_btn.clicked.connect(lambda: self.cam_move(-1))
        self.cam_dn_btn = small("\u25bc", "Move the selected camera down the list")
        self.cam_dn_btn.clicked.connect(lambda: self.cam_move(1))
        self.cam_more_btn = small("\u22ef", "Export the cameras to a file, or import them from one", menu=True)
        m_more = QMenu(self.cam_more_btn)
        m_more.addAction("Export cameras...").triggered.connect(lambda _=False: self.export_cameras())
        m_more.addAction("Import cameras...").triggered.connect(lambda _=False: self.import_cameras())
        self.cam_more_btn.setMenu(m_more)
        side = QVBoxLayout()
        side.setSpacing(4)
        for b_ in (self.cam_add_btn, self.cam_del_btn, self.cam_up_btn, self.cam_dn_btn, self.cam_more_btn):
            side.addWidget(b_)
        side.addStretch(1)
        lr = QHBoxLayout()
        lr.setContentsMargins(0, 0, 0, 0)
        lr.addWidget(self.cam_list, 1)
        lr.addLayout(side)
        lw = QWidget()
        lw.setLayout(lr)
        f.addRow(lw)
        b_look = QPushButton("Look through")
        b_look.setToolTip("Shows the 3D view from the selected camera.")
        b_look.clicked.connect(self.cam_look)
        b_upd = QPushButton("Set from current view")
        b_upd.setToolTip("Moves the selected camera to where you are looking now.")
        b_upd.clicked.connect(self.cam_update)
        f.addRow(row(b_look, b_upd))
        self.cam_o = [dlen(-1e6, 1e6, 0) for _ in range(3)]
        self.cam_t = [dlen(-1e6, 1e6, 0) for _ in range(3)]
        self.cam_fov = dspin(5, 120, 35, 1, 1)
        self.cam_fov.setToolTip("Vertical field of view in degrees (small = telephoto, large = wide).")
        self.fold_det = ui_kit.Fold("Camera details")
        fd = self.fold_det.form
        for text, ws in (("Position x y z (mm)", self.cam_o), ("Looks at x y z (mm)", self.cam_t)):
            lb = QLabel(unitctl.label(text))
            self.len_labels.append((lb, text))
            fd.addRow(lb, row(*ws))
        self.cam_roll = dspin(-180, 180, 0, 1, 1)
        self.cam_roll.setToolTip("Roll: the tilt of the picture's horizon, in degrees.  0 = the ground is level (the model's up direction points up in the picture).  + turns the camera "
                                 "clockwise, - anticlockwise.  It stays the same when the camera is moved.")
        self._roll_shown = 0.0                                   # the value the box was given last: a different value in it means the person typed one
        fd.addRow("Roll (deg)", self.cam_roll)
        fd.addRow("Field of view (deg)", self.cam_fov)
        self.cam_lock = QCheckBox("Target lock (stays aimed at the target when moved)")
        self.cam_lock.setToolTip("On: moving the camera in the 3D view swings it round its target, which stays where it is.  Off: the camera and its aim move together "
                                 "and it keeps looking the same way.  The target is the \"Looks at\" point above.")
        self.cam_lock.setChecked(True)
        self.cam_lock.toggled.connect(self.lock_toggled)
        fd.addRow(self.cam_lock)
        f.addRow(self.fold_det)
        self.steps.add_page("cameras", self.s_cam)
        # ---- animation
        self.fold_vid = ui_kit.Fold("Video path")
        f = self.fold_vid.form
        self.an_curve = QComboBox()
        self.an_curve.addItems(["Curved (smooth through the cameras)", "Straight (point to point)"])
        self.an_ease = QComboBox()
        self.an_ease.addItems(["Constant speed", "Ease in / out (gentle start and stop)"])
        self.an_sec = dspin(1, 600, 10, 1, 1)
        self.an_fps = QSpinBox()
        self.an_fps.setRange(5, 120)
        self.an_fps.setValue(30)
        self.an_info = QLabel()
        self.an_info.setWordWrap(True)
        self.an_show = QCheckBox("Show the path in the 3D view")
        self.an_show.setChecked(True)
        self.an_show.toggled.connect(lambda _=False: self.want_redraw("helpers"))
        self.run_btns_extra = []
        f.addRow(note_label("Tick two or more cameras above (start, middle, end ...) and put them in order: they are the keyframes."))
        f.addRow("Path", self.an_curve)
        f.addRow("Speed", self.an_ease)
        f.addRow("Length (seconds)", self.an_sec)
        f.addRow("Frames per second", self.an_fps)
        f.addRow(self.an_info)
        f.addRow(self.an_show)
        self.s_cam.form.addRow(self.fold_vid)
        # ---- preview
        self.s_prev = StepPage("Preview")
        f = self.s_prev.form
        self.rb_env = QRadioButton("Environment  (move around freely)")
        self.rb_cam = QRadioButton("Through a camera:")
        self.rb_env.setChecked(True)
        self.pv_cam = QComboBox()
        self.rb_env.toggled.connect(lambda on: self.set_view(-1) if on else None)
        self.rb_cam.toggled.connect(lambda on: self.set_view(max(0, self.pv_cam.currentIndex())) if on else None)
        self.pv_cam.activated.connect(lambda i: self.set_view(i))
        f.addRow(self.rb_env)
        f.addRow(self.rb_cam)
        f.addRow("Camera", self.pv_cam)
        self.pv_frame = QCheckBox("Show the picture frame (the shape of the output)")
        self.pv_frame.setChecked(True)
        self.pv_frame.toggled.connect(lambda _=False: self.update_frame())
        f.addRow(self.pv_frame)
        self.pv_qual = QComboBox()
        self.pv_qual.addItems(["Fast", "Good", "Best"])
        self.pv_qual.setCurrentIndex(1)
        self.pv_qual.setToolTip("Fast: lights only.  Good: adds shadows.  Best: adds shadows and smooth edges (a little slower).")
        self.pv_qual.currentIndexChanged.connect(lambda _=0: self.mode == "preview" and self.want_redraw("scene"))
        f.addRow("Quality", self.pv_qual)
        self.pv_px = QComboBox()
        for t, n in PREVIEW_PX:
            self.pv_px.addItem(t, n)
        self.pv_px.setToolTip("How many pixels the Preview is drawn with.  The view is shown at the size of its window; when you stop moving, a sharper picture made "
                              "with this many pixels across is shown in its place and scaled to fit.  Moving or turning shows the live view again.")
        self.pv_px_n = QSpinBox()
        self.pv_px_n.setRange(320, 8192)
        self.pv_px_n.setValue(2560)
        self.pv_px_n.setSuffix(" px")
        self.pv_px_n.setKeyboardTracking(False)
        self.pv_px_n.hide()
        self.pv_px_note = note_label("")
        pxw = QWidget()
        pxl = QHBoxLayout(pxw)
        pxl.setContentsMargins(0, 0, 0, 0)
        pxl.addWidget(self.pv_px, 1)
        pxl.addWidget(self.pv_px_n)
        f.addRow("Preview pixels", pxw)
        f.addRow(self.pv_px_note)
        self.pv_px.currentIndexChanged.connect(lambda _=0: self.px_changed())
        self.pv_px_n.valueChanged.connect(lambda _=0: self.px_changed())
        vt = QLabel("Video track")
        vt.setStyleSheet("font-weight:700; color:#16324f; padding-top:8px;")
        f.addRow(vt)
        self.pv_play = QPushButton("▶")
        self.pv_play.setFixedWidth(40)
        self.pv_slider = QSlider(Qt.Orientation.Horizontal)
        self.pv_slider.setRange(0, 1000)
        self.pv_time = QLabel("0.0 s / 0.0 s")
        self.pv_play.clicked.connect(lambda _=False: self.play_toggle())
        self.pv_slider.valueChanged.connect(lambda v: self.scrub_to(v / 1000.0, from_ui="panel"))
        f.addRow(row(self.pv_play, self.pv_slider, self.pv_time))
        self.pv_note = note_label("Drag to scrub: the camera moves along the video path (Cameras > Video path), in Previs and in Preview.")
        f.addRow(self.pv_note)
        self.steps.add_page("preview", self.s_prev)
        # ---- render
        self.s_out = StepPage("Render")
        f = self.s_out.form
        self.o_pics = QCheckBox("Pictures")
        self.o_pics.setToolTip("One picture of each camera that is ticked in the list below.")
        self.o_pics.setChecked(True)
        self.o_vid = QCheckBox("Video")
        self.o_vid.setToolTip("One video along the video path: the cameras ticked in the Cameras list, in the order of that list.")
        self.r_cams = QListWidget()
        self.r_cams.setMaximumHeight(110)
        self.r_cams.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.r_cams.setToolTip("Tick the cameras to take a picture of.  (The ticks of the Cameras page are another thing: they choose the keyframes of the video.)")
        self.r_cams.itemChanged.connect(self.pic_toggled)
        b_all = QPushButton("All")
        b_none = QPushButton("None")
        b_all.clicked.connect(lambda _=False: self.pic_all(True))
        b_none.clicked.connect(lambda _=False: self.pic_all(False))
        self.r_note = note_label("")
        self.o_items = QWidget()
        iv = QVBoxLayout(self.o_items)
        iv.setContentsMargins(0, 0, 0, 0)
        iv.setSpacing(3)
        ih = QHBoxLayout()
        ih.addWidget(self.o_pics)
        ih.addWidget(self.o_vid)
        ih.addStretch(1)
        iv.addLayout(ih)
        il = QHBoxLayout()
        il.addWidget(self.r_cams, 1)
        ib = QVBoxLayout()
        ib.addWidget(b_all)
        ib.addWidget(b_none)
        ib.addStretch(1)
        il.addLayout(ib)
        iv.addLayout(il)
        iv.addWidget(self.r_note)
        f.addRow("Render items", self.o_items)
        self.o_pics.toggled.connect(lambda _=False: self.items_changed())
        self.o_vid.toggled.connect(lambda _=False: self.items_changed())
        self.o_vfmt = QComboBox()
        self.o_vfmt.setToolTip("The kind of video file. Only the kinds that keep a transparent background are offered while the background is transparent. "
                               "Pictures in a folder (PNG sequence) always works, whatever is installed.")
        f.addRow("Video file", self.o_vfmt)
        self.o_size = QComboBox()
        for t, _w, _h in SIZES:
            self.o_size.addItem(t)
        self.o_w = QSpinBox()
        self.o_w.setRange(64, MAX_SIDE)
        self.o_h = QSpinBox()
        self.o_h.setRange(64, MAX_SIDE)
        for sp in (self.o_w, self.o_h):
            sp.setKeyboardTracking(False)                    # typed digits count on Enter or when the box is left, not at every key
        self.o_mem = note_label("")
        self.o_qual = QComboBox()
        for t, _n in QUALITY:
            self.o_qual.addItem(t)
        self.o_qual.setToolTip("Samples per pixel: more = smoother picture, slower (time grows in proportion). Custom is chosen by itself when the number below is not one of these.")
        self.o_spp = QSpinBox()
        self.o_spp.setRange(1, MAX_SPP)
        self.o_spp.setKeyboardTracking(False)
        self.o_exp = dspin(-4, 4, 0.5, 0.25, 2)
        self.o_exp.setToolTip("Exposure in stops (EV): + brighter, - darker.")
        self.o_bg = QComboBox()
        self.o_bg.addItems(["Sky", "Solid colour", "Transparent (nothing behind the model)"])
        self.o_bgc = color_button([1, 1, 1], "Colour behind the model (used when the background is Solid colour)")
        self.o_fire = QCheckBox("Remove single bright pixels (fireflies)")
        self.o_den = QCheckBox("Denoise (NVIDIA graphics card)")
        self.o_den.setToolTip("Cleans the grain with the NVIDIA OptiX denoiser (needs an NVIDIA card with a recent driver).\nIf it cannot run, the render goes on without it and the log says so.")
        self.o_folder = QLabel("(asked at the first render)")
        self.o_folder.setWordWrap(True)
        b_fold = QPushButton("Other folder...")
        b_fold.setToolTip("Pictures and videos go into the project's own output folder unless you choose another one here.")
        b_def = QPushButton("Use project folder")
        b_def.clicked.connect(self.use_project_output)
        b_fold2 = b_def
        b_fold.clicked.connect(self.choose_folder)
        b_open = QPushButton("Open folder")
        b_open.clicked.connect(self.open_output_folder)
        self.o_prefix = QComboBox()
        self.o_prefix.setEditable(True)
        self.o_prefix.setToolTip("Put in front of every file name (the camera name follows).")
        f.addRow("Picture size", self.o_size)
        f.addRow("Width x height (px)", row(self.o_w, QLabel("x"), self.o_h))
        f.addRow(self.o_mem)
        f.addRow("Quality", self.o_qual)
        f.addRow("Samples per pixel", self.o_spp)
        f.addRow("Exposure (EV)", self.o_exp)
        f.addRow("Background", row(self.o_bg, self.o_bgc))
        self.bg_note = note_label("")
        f.addRow(self.bg_note)
        f.addRow(self.o_fire)
        f.addRow(self.o_den)
        f.addRow("File name start", self.o_prefix)
        f.addRow("Folder", self.o_folder)
        f.addRow(row(b_fold, b_fold2, b_open))
        self.b_qstill = QPushButton("Quick still")
        self.b_qstill.setToolTip("A small, grainy picture of the selected camera in a few seconds.  It is only shown here; nothing is saved.")
        self.b_qstill.clicked.connect(lambda _=False: self.start_render("preview"))
        self.b_qvid = QPushButton("Quick video")
        self.b_qvid.setToolTip("A small, fast MP4 of the video path, opened when it is ready.  Nothing is kept in the output folder.")
        self.b_qvid.clicked.connect(lambda _=False: self.start_render("video_preview"))
        qw = QWidget()
        ql = QHBoxLayout(qw)
        ql.setContentsMargins(0, 0, 0, 0)
        ql.addWidget(self.b_qstill, 1)
        ql.addWidget(self.b_qvid, 1)
        f.addRow("Quick previews", qw)
        self.run_btns_extra += [self.b_qstill, self.b_qvid]
        self.b_render = big_button("Render")
        self.b_render.clicked.connect(lambda _=False: self.render_clicked())
        self.run_btns.append(self.b_render)
        f.addRow(self.b_render)
        self.run_row = QWidget()
        rl = QHBoxLayout(self.run_row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.bar, 1)
        rl.addWidget(self.b_stop)
        self.run_row.hide()                                  # shown while a render runs
        f.addRow(self.run_row)
        self.res_box = QWidget()                             # the last picture or video: seen here, opened with one click
        vl = QVBoxLayout(self.res_box)
        vl.setContentsMargins(0, 2, 0, 2)
        vl.setSpacing(4)
        self.res_pic = QToolButton()
        self.res_pic.setAutoRaise(True)
        self.res_pic.setCursor(Qt.CursorShape.PointingHandCursor)
        self.res_pic.setToolTip("Open the picture")
        self.res_pic.clicked.connect(lambda _=False: self.open_result())
        self.res_lbl = QLabel("")
        self.res_lbl.setWordWrap(True)
        self.res_open = QPushButton("Open")
        self.res_open.setToolTip("Opens the last picture or video in the program your computer uses for it.")
        self.res_open.clicked.connect(lambda _=False: self.open_result())
        vl.addWidget(self.res_pic, 0, Qt.AlignmentFlag.AlignHCenter)
        hl = QHBoxLayout()
        hl.addWidget(self.res_lbl, 1)
        hl.addWidget(self.res_open)
        vl.addLayout(hl)
        self.res_box.hide()
        f.addRow(self.res_box)
        f.addRow(self.log_btn)
        f.addRow(self.log)
        self.steps.add_page("render", self.s_out)
        lay.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(host)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        dock = QDockWidget("Properties", self)
        dock.setWidget(sc)
        dock.setMinimumWidth(400)
        dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
        self.props_dock, self.props_host = dock, host
        self.make_ribbon()
        ui_kit.fit_dock(self, dock, host, lo=400, hi=640)     # the panel opens as wide as its contents need: nothing cut off, no sideways scroll bar
        self.connect_props()
        self.setEnabled_props(False)

    STEPS = [("scene", "Scene", "The model and which way is up."),
             ("appearance", "Appearance", "Colour, metallic and roughness of each body."),
             ("sun", "Sun and\nsky", "Where the sun is, and the sky that lights the scene."),
             ("spot", "Spot\nlight", "An extra light you aim at the model."),
             ("floor", "Floor", "A plane under the model for shadows and reflections."),
             ("cameras", "Cameras", "Where pictures are taken from, and the path of a video.")]

    def make_ribbon(self):
        """The ribbon, in the order the work is done: the steps (each shows only its own panel on the left), then the two ways of looking at the
        scene - Previs and Preview, buttons that switch the 3D view at once, one of them always lit - then Render.  No numbers, no arrows.  It sits
        under the bar, across the whole window, and is only there while a model is open."""
        self.ribbon = ui_kit.StepRibbon(arrows=False)
        for key, text, tip in self.STEPS:
            self.ribbon.add(key, text, vis_icons.icon(key), tip)
        self.ribbon.add_gap()
        self.b_previs = self.ribbon.add_mode("previs", "Previs", vis_icons.icon("previs"), "The simple, fast view: set up the cameras, looks and lights here.")
        self.b_preview = self.ribbon.add_mode("preview", "Preview", vis_icons.icon("preview"), "A live lit view of the scene (its settings are on the left).")
        self.ribbon.add_gap()
        self.ribbon.add("render", "Render", vis_icons.icon("render"), "The finished picture or video, ray traced.")
        self.ribbon.picked.connect(self.step_picked)
        self.ribbon.moded.connect(self.mode_clicked)
        tb = QToolBar("Steps", self)
        tb.setObjectName("stepbar")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        tb.toggleViewAction().setEnabled(False)
        tb.setStyleSheet("QToolBar#stepbar { border:0; padding:0; spacing:0; background:transparent; }")
        self.ribbon.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        tb.addWidget(self.ribbon)
        self.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
        self.step_bar = tb
        self.last_step = "scene"
        self.ribbon.select("scene")
        self.ribbon.set_mode_lit(self.mode)

    def step_picked(self, key):
        """A step of the ribbon: its panel on the left (the way of looking, Previs or Preview, stays as it is)."""
        self.last_step = key
        self.steps.show_key(key)
        if key == "cameras" and self.sel[0] not in ("cam", "tgt"):          # the step says what is selected in the 3D view (a click on a glyph has chosen it already)
            self.sel = ("cam", max(0, self.cur_cam))
        elif key == "spot" and self.sel[0] not in ("spot", "spt"):
            self.sel = ("spot",)
        elif key == "sun":
            self.sel = ("sun",)
        if self.pl is not None and self.proj is not None:
            self.sync_tools()
            self.helper_timer.start()

    def mode_clicked(self, key):
        """Previs or Preview: the 3D view changes at once.  Preview has its own settings, shown on the left (no step is lit then); Previs has none,
        so coming back from Preview's settings it returns to the step that was open before."""
        self.set_mode(key)
        if key == "preview":
            self.ribbon.clear()
            self.steps.show_key("preview")
        elif self.steps.current_key() == "preview":
            self.ribbon.select(self.last_step)

    def show_step(self, key):
        """Opens the panel of a step (as a click on the ribbon does); "preview" is Preview's settings, as its button shows them (and turns Preview on)."""
        if key == "preview":
            self.mode_clicked("preview")
        else:
            self.ribbon.select(key)

    def make_bottom(self):
        """No bottom area any more: the Stop button, the progress bar and the (folded) log live in the Render section of the panel;
        finished pictures and videos are in the output folder."""
        self.b_stop = QPushButton("Stop")
        self.b_stop.clicked.connect(self.stop_render)
        self.b_stop.setEnabled(False)
        self.run_btns = []                                   # the Render button joins in make_props
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        self.log.setMaximumHeight(150)
        self.log.hide()
        self.log_btn = QPushButton("Show the log")
        self.log_btn.setToolTip("What the renderer said during the last render.")
        self.log_btn.setCheckable(True)
        self.log_btn.toggled.connect(lambda on: (self.log.setVisible(on), self.log_btn.setText("Hide the log" if on else "Show the log")))

    # ================================================================ binding of the controls
    def connect_props(self):
        """Every control tells `changed` what it changed, so that only that is drawn again: "lights" (the sun, the sky, the spot light), "helpers" (the cameras and the
        video path), "scene" (the floor, the looks - the whole scene) or "none" (a setting that only the render uses).  A slider that is held down draws nothing until it is
        let go; a typed number counts when Enter is pressed or the box is left (setKeyboardTracking(False))."""
        ch = self.changed
        for w in (self.sun_on, self.sun_shadows, self.sp_on):
            w.toggled.connect(lambda _=False: ch("lights"))
        self.fl_on.toggled.connect(lambda _=False: ch("scene"))
        for w in (self.o_fire, self.o_den):
            w.toggled.connect(lambda _=False: ch("none"))
        for w in [self.sun_tz, self.sun_north, self.sp_cone] + self.sp_pos + self.sp_tgt:
            w.valueChanged.connect(lambda _=0: ch("lights"))
        for w in (self.sun_lat, self.sun_lon):
            w.valueChanged.connect(lambda _=0: (self.sync_place(), ch("lights")))
        self.sun_turb.valueChanged.connect(lambda _=0: ch("none"))
        self.fl_z.valueChanged.connect(lambda _=0: ch("scene"))
        self.o_exp.valueChanged.connect(lambda _=0: ch("none"))
        for w in [self.cam_fov] + self.cam_o + self.cam_t:
            w.valueChanged.connect(lambda _=0: ch("helpers"))
        self.cam_roll.valueChanged.connect(self.roll_changed)
        for w, kind in ((self.sun_int, "lights"), (self.sun_amb, "lights"), (self.sp_pow, "lights"), (self.fl_rough, "scene")):
            w.valueChanged.connect(lambda _=0, k=kind: ch(k))
            w.sliderPressed.connect(self.hold_on)                # a held slider draws nothing until it is let go
            w.sliderReleased.connect(self.hold_off)
        self.sun_date.dateChanged.connect(lambda _=None: ch("lights"))
        self.sun_time.timeChanged.connect(lambda _=None: ch("lights"))
        self.o_size.currentIndexChanged.connect(self.size_changed)
        self.o_qual.currentIndexChanged.connect(self.quality_changed)
        for w in (self.an_curve, self.an_ease):
            w.currentIndexChanged.connect(lambda _=0: ch("helpers"))
        self.an_sec.valueChanged.connect(lambda _=0: ch("helpers"))
        self.an_fps.valueChanged.connect(lambda _=0: ch("none"))
        self.an_fps.setKeyboardTracking(False)
        self.o_w.valueChanged.connect(lambda _=0: ch("size"))
        self.o_h.valueChanged.connect(lambda _=0: ch("size"))
        self.o_den.toggled.connect(lambda _=False: self.update_mem_note())
        self.o_spp.valueChanged.connect(self.spp_changed)
        self.o_bg.currentIndexChanged.connect(lambda _=0: (self.bg_changed(), ch("none")))
        self.o_vfmt.currentIndexChanged.connect(lambda _=0: ch("none"))
        self.o_prefix.editTextChanged.connect(lambda _="": ch("none"))
        for btn, key in ((self.sp_col, "spot"), (self.fl_col, "floor"), (self.o_bgc, "bg")):
            btn.clicked.connect(lambda _=False, k=key: self.pick(k))

    BG_HINTS = ("The sky is drawn behind the model.",
                "A flat colour behind the model.",
                "Nothing behind the model: a picture is a PNG with transparency, a video keeps it as ProRes 4444, WebM or a PNG sequence.")

    def bg_changed(self, video=True):
        """The background box changed: its colour swatch is there only for a solid colour, a line says what the choice gives, and the video files that
        fit it are offered."""
        i = max(0, self.o_bg.currentIndex())
        self.o_bgc.setVisible(i == 1)
        self.bg_note.setText(self.BG_HINTS[i])
        if video:
            self.refresh_video_formats()

    def ffmpeg_exe(self):
        """The ffmpeg that comes with the Renderer add-on (imageio-ffmpeg), or None."""
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None

    def video_choices(self, background):
        """[(key, text)] of the video files that can be written with this background and with this ffmpeg."""
        exe = self.ffmpeg_exe()
        have = rc.video_support(exe) if exe else {"png": True}
        return [(k, rc.VIDEO_FORMATS[k][0]) for k in rc.video_formats(background) if have.get(k, False)]

    def refresh_video_formats(self, wanted=None):
        """The Video file box offers the formats that fit the background (a transparent one cannot be an MP4); the one in use stays when it still fits."""
        bg = ["sky", "color", "transparent"][max(0, self.o_bg.currentIndex())]
        keep = wanted or (self.o_vfmt.currentData() if self.o_vfmt.count() else None)
        opts = self.video_choices(bg)
        self.o_vfmt.blockSignals(True)
        self.o_vfmt.clear()
        for k, t in opts:
            self.o_vfmt.addItem(t, k)
        i = next((i for i, (k, _t) in enumerate(opts) if k == keep), 0)
        self.o_vfmt.setCurrentIndex(i)
        self.o_vfmt.blockSignals(False)

    def setEnabled_props(self, on):
        self.hold = 0
        for s in (self.s_app, self.s_sun, self.s_spot, self.s_floor, self.s_cam, self.s_prev, self.s_out, self.up_combo, self.b_previs, self.b_preview, self.ribbon):
            s.setEnabled(on)
        for b in self.run_btns + self.run_btns_extra:
            b.setEnabled(on and not self.busy)

    def pick(self, key):
        p = self.proj
        cur = {"spot": p["spot"]["color"], "floor": p["floor"]["color"], "bg": p["render"]["bg_color"]}[key]
        c = pick_color(self, cur)
        if c is None:
            return
        if key == "spot":
            p["spot"]["color"] = c
            set_button_color(self.sp_col, c)
        elif key == "floor":
            p["floor"]["color"] = c
            set_button_color(self.fl_col, c)
        else:
            p["render"]["bg_color"] = c
            set_button_color(self.o_bgc, c)
        self.mark({"spot": "lights", "floor": "scene"}.get(key, "none"))

    def size_changed(self, i):
        _t, w, h = SIZES[i]
        for sp in (self.o_w, self.o_h):
            sp.blockSignals(True)
        if w:
            self.o_w.setValue(w)
            self.o_h.setValue(h)
        for sp in (self.o_w, self.o_h):
            sp.blockSignals(False)
        self.o_w.setEnabled(not w)
        self.o_h.setEnabled(not w)
        self.changed("size")

    @staticmethod
    def quality_of(spp):
        """The Quality entry of a number of samples: its own preset, else Custom (the last entry)."""
        return next((i for i, (_t, n) in enumerate(QUALITY) if n == spp), len(QUALITY) - 1)

    def quality_changed(self, i):
        if QUALITY[i][1] is not None:                              # a preset sets the number; Custom leaves it as it is
            self.o_spp.blockSignals(True)
            self.o_spp.setValue(QUALITY[i][1])
            self.o_spp.blockSignals(False)
        self.changed("none")

    def spp_changed(self, _v=0):
        """A number typed (or stepped) in the box: Quality follows it, to the preset with that number or to Custom."""
        self.o_qual.blockSignals(True)
        self.o_qual.setCurrentIndex(self.quality_of(self.o_spp.value()))
        self.o_qual.blockSignals(False)
        self.changed("none")

    # ---- project <-> controls
    def push_to_controls(self):
        """The project's values into the controls (no change signals)."""
        p = self.proj
        self.loading = True
        try:
            self.up_combo.setCurrentText(p.get("up", "+Z"))
            s = p["sun"]
            self.sun_on.setChecked(s["on"])
            self.sun_shadows.setChecked(s["shadows"])
            y, m, d = (int(x) for x in s["date"].split("-"))
            self.sun_date.setDate(QDate(y, m, d))
            hh, mm = (int(x) for x in s["time"].split(":")[:2])
            self.sun_time.setTime(QTime(hh, mm))
            self.sun_tz.setValue(s["tz"])
            self.sun_lat.setValue(s["lat"])
            self.sun_lon.setValue(s["lon"])
            self.sun_north.setValue(s["north"])
            self.sun_int.setValue(int(round(s["intensity"] * 100)))
            self.sun_turb.setValue(s["turbidity"])
            self.sun_amb.setValue(int(round(p.get("ambient", 0) * 100)))
            sp = p["spot"]
            self.sp_on.setChecked(sp["on"])
            for w, v in zip(self.sp_pos, sp["pos"]):
                w.setValue(v)
            for w, v in zip(self.sp_tgt, sp["target"]):
                w.setValue(v)
            self.sp_pow.setValue(int(sp["power"]))
            self.sp_cone.setValue(sp["cone"])
            set_button_color(self.sp_col, sp["color"])
            fl = p["floor"]
            self.fl_on.setChecked(fl["on"])
            self.fl_z.setValue(fl["z"])
            set_button_color(self.fl_col, fl["color"])
            self.fl_rough.setValue(int(round(fl["roughness"] * 100)))
            r = p["render"]
            k = next((i for i, (_t, w, h) in enumerate(SIZES) if w == r["width"] and h == r["height"]), len(SIZES) - 1)
            self.o_size.setCurrentIndex(k)
            self.o_w.setValue(r["width"])
            self.o_h.setValue(r["height"])
            self.o_w.setEnabled(SIZES[k][1] == 0)
            self.o_h.setEnabled(SIZES[k][1] == 0)
            self.o_spp.setValue(r["spp"])
            self.o_qual.blockSignals(True)
            self.o_qual.setCurrentIndex(self.quality_of(r["spp"]))
            self.o_qual.blockSignals(False)
            self.o_exp.setValue(r["exposure"])
            self.o_bg.setCurrentIndex({"sky": 0, "color": 1, "transparent": 2}.get(r["background"], 0))
            set_button_color(self.o_bgc, r["bg_color"])
            self.refresh_video_formats(r.get("video_format"))
            self.bg_changed(video=False)
            self.o_fire.setChecked(r.get("fireflies", True))
            self.o_den.setChecked(r.get("denoise", False))
            a = p["anim"]
            self.an_curve.setCurrentIndex(0 if a["curved"] else 1)
            self.an_ease.setCurrentIndex(1 if a["ease"] else 0)
            self.an_sec.setValue(a["seconds"])
            self.an_fps.setValue(a["fps"])
            self.o_prefix.setEditText(p["output"].get("name", "render"))
            self.o_pics.setChecked(p["output"].get("pictures", True))
            self.o_vid.setChecked(p["output"].get("video", False))
            self.show_video_row()
            self.push_px(r.get("preview_px", 0))
            self.update_mem_note()
            self.sync_place()
            self.update_output_label()
            self.fill_appearance()
            self.fill_cameras()
        finally:
            self.loading = False
        self.update_anim_info("scene")

    def pull_from_controls(self):
        p = self.proj
        s = p["sun"]
        s["on"], s["shadows"] = self.sun_on.isChecked(), self.sun_shadows.isChecked()
        s["date"] = self.sun_date.date().toString("yyyy-MM-dd")
        s["time"] = self.sun_time.time().toString("HH:mm")
        s["tz"], s["lat"], s["lon"] = self.sun_tz.value(), self.sun_lat.value(), self.sun_lon.value()
        s["north"], s["intensity"], s["turbidity"] = self.sun_north.value(), self.sun_int.value() / 100.0, self.sun_turb.value()
        p["ambient"] = self.sun_amb.value() / 100.0
        sp = p["spot"]
        sp["on"] = self.sp_on.isChecked()
        sp["pos"] = [w.value() for w in self.sp_pos]
        sp["target"] = [w.value() for w in self.sp_tgt]
        sp["power"], sp["cone"] = float(self.sp_pow.value()), self.sp_cone.value()
        fl = p["floor"]
        fl["on"], fl["z"], fl["roughness"] = self.fl_on.isChecked(), self.fl_z.value(), self.fl_rough.value() / 100.0
        r = p["render"]
        r["width"], r["height"], r["spp"], r["exposure"] = self.o_w.value(), self.o_h.value(), self.o_spp.value(), self.o_exp.value()
        r["background"] = ["sky", "color", "transparent"][self.o_bg.currentIndex()]
        if self.o_vfmt.count():
            r["video_format"] = self.o_vfmt.currentData()
        r["fireflies"] = self.o_fire.isChecked()
        r["denoise"] = self.o_den.isChecked()
        r["preview_px"] = self.px_value()
        a = p["anim"]
        a["curved"], a["ease"] = self.an_curve.currentIndex() == 0, self.an_ease.currentIndex() == 1
        a["seconds"], a["fps"] = self.an_sec.value(), self.an_fps.value()
        p["output"]["name"] = self.o_prefix.currentText()
        p["output"]["pictures"], p["output"]["video"] = self.o_pics.isChecked(), self.o_vid.isChecked()
        if 0 <= self.cur_cam < len(p["cameras"]):
            c = p["cameras"][self.cur_cam]
            upn = p.get("up", "+Z")
            r0 = rs.camera_roll(c, upn)                          # the roll before this change
            o, t = [w.value() for w in self.cam_o], [w.value() for w in self.cam_t]
            moved = o != list(c["origin"]) or t != list(c["target"])
            c["origin"], c["target"], c["fov"] = o, t, self.cam_fov.value()
            want = self.cam_roll.value()
            if abs(want - self._roll_shown) > 1e-9:              # a roll was typed
                rs.set_camera_roll(c, want, upn)
                self._roll_shown = want
            elif moved and abs(r0) > 1e-6:                       # the camera was moved: its roll stays
                rs.set_camera_roll(c, r0, upn)

    def changed(self, kind="scene"):
        """A control was changed: put its value into the project, and have what it changes drawn again (see connect_props)."""
        if self.proj is None or getattr(self, "loading", False):
            return
        self.pull_from_controls()
        if kind == "size":                                   # the picture's shape: the frame in the view, the camera glyphs and the memory note follow
            self.update_mem_note()
            self.update_frame()
            self.update_px_note()
            self.sharp_hide()
            self.px_schedule()
            kind = "helpers"
        self.mark(kind)

    def update_anim_info(self, redraw=None):
        if self.proj is None:
            return
        cams = [c["name"] for c in self.proj["cameras"] if c.get("anim")]
        a = self.proj["anim"]
        n = max(2, int(round(a["seconds"] * a["fps"])))
        if len(cams) < 2:
            self.an_info.setText("<span style='color:#53647c'>No video path yet: tick at least two cameras in the list.</span>")
        else:
            self.an_info.setText(f"{n} frames from {len(cams)} cameras: " + " -> ".join(cams))
        self.update_items_note()
        if redraw:
            self.want_redraw(redraw)

    def mark(self, kind="scene"):
        """The project changed.  `kind` is what has to be drawn again: "scene" (all), "lights", "helpers" or "none"."""
        self.dirty = True
        self.update_anim_info()
        self.update_scrub_info()
        self.update_sun_readout()
        self.want_redraw(kind)
        self.set_title()

    # ---- when and what is drawn again
    REDRAW_RANK = {"helpers": 1, "lights": 2, "scene": 3}

    def want_redraw(self, kind="scene"):
        """Ask for a redraw of `kind` ("helpers": cameras, sun and spot light glyphs, the video path; "lights": the lights too; "scene": everything).  The asks of
        the next moments are joined into the biggest one and done once, 120 ms after the last; nothing is done while a slider is held."""
        if kind not in self.REDRAW_RANK:
            return
        if self.pending is None or self.REDRAW_RANK[kind] > self.REDRAW_RANK[self.pending]:
            self.pending = kind
        if self.hold == 0:
            self.timer.start()

    def flush_redraw(self):
        kind, self.pending = self.pending or "scene", None
        if self.pl is None or self.proj is None:
            return
        if kind == "lights":
            self.apply_lights()
        elif kind == "helpers":
            self.refresh_helpers()
        else:
            self.draw_scene()

    def hold_on(self):
        self.hold += 1
        self.timer.stop()

    def hold_off(self):
        self.hold = max(0, self.hold - 1)
        if self.hold == 0 and self.pending is not None:
            self.timer.start(1)                               # one redraw, now that the slider is let go

    def sun_dir(self):
        """Where the sun is, as a direction in the model's coordinates (None: sun off, or the Preview, which makes its own light)."""
        p = self.proj
        if self.mode == "preview" or not p["sun"]["on"]:
            return None
        R = rs.rotation_to_z(p.get("up", "+Z"))
        el, az = rc.sun_position(p["sun"]["lat"], p["sun"]["lon"], p["sun"]["date"], p["sun"]["time"], p["sun"]["tz"])
        return R.T @ rc.sun_vector(max(el, 1.0), az, p["sun"]["north"])

    def apply_lights(self):
        """Only the lights and the sky changed (not the model or the floor): the Preview's lights are set again, the Previs' sun and spot light glyphs are drawn again.
        The model's meshes are not rebuilt, so this is much faster than draw_scene."""
        info = self.scene_info
        if self.pl is None or self.proj is None or info is None:
            return self.draw_scene()
        try:
            if self.mode == "preview":
                self.passes_off()
                self.preview_scene_setup(True, info["cen"], info["diag"])
                self.passes_on()
                self.pl.render()
                self.sharp_hide()
                self.px_schedule()
            else:
                info["sun_v"] = self.sun_dir()
                self.draw_helpers()
        except Exception:  # noqa: BLE001 - whatever went wrong, the whole scene is drawn again
            self.draw_scene()

    def update_sun_readout(self):
        if self.proj is None:
            return
        s = self.proj["sun"]
        try:
            el, az = rc.sun_position(s["lat"], s["lon"], s["date"], s["time"], s["tz"])
            comp = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][int(((az + 22.5) % 360) // 45)]
            self.sun_read.setText(f"Sun: {el:.1f} deg above the horizon, from the {comp} ({az:.0f} deg)" + ("   - BELOW THE HORIZON (night)" if el <= 0 else ""))
        except Exception:
            self.sun_read.setText("")

    # ---- the sun: this computer's clock, and a place
    def sun_use_now(self):
        """Date, time and UTC offset from this computer's clock."""
        if self.proj is None:
            return
        now = clock_now()
        off = now.utcoffset()
        loading = getattr(self, "loading", False)
        self.loading = True
        try:
            self.sun_date.setDate(QDate(now.year, now.month, now.day))
            self.sun_time.setTime(QTime(now.hour, now.minute))
            self.sun_tz.setValue(max(-12.0, min(14.0, round((off.total_seconds() / 3600.0 if off is not None else 0.0) * 2) / 2)))
        finally:
            self.loading = loading
        self.changed("lights")

    def place_picked(self, i):
        """A place of the list: its latitude, longitude and UTC offset (for the date and time in the boxes).  Custom changes nothing."""
        if self.proj is None or not 0 <= i < len(PLACES):
            return
        _nm, lat, lon, zone, usual = PLACES[i]
        d, t = self.sun_date.date(), self.sun_time.time()
        tz = zone_offset(zone, usual, d.year(), d.month(), d.day(), t.hour(), t.minute())
        loading = getattr(self, "loading", False)
        self.loading = True
        try:
            self.sun_lat.setValue(lat)
            self.sun_lon.setValue(lon)
            self.sun_tz.setValue(tz)
        finally:
            self.loading = loading
        self.changed("lights")

    def sync_place(self):
        """The Place box shows the place whose numbers are in the latitude and longitude boxes, or Custom when typed numbers match none."""
        lat, lon = self.sun_lat.value(), self.sun_lon.value()
        k = next((i for i, (_n, a, o, _z, _u) in enumerate(PLACES) if abs(a - lat) <= PLACE_TOL and abs(o - lon) <= PLACE_TOL), len(PLACES))
        self.sun_place.blockSignals(True)
        self.sun_place.setCurrentIndex(k)
        self.sun_place.blockSignals(False)

    # ---- Render items: pictures and / or video, and which cameras
    def ensure_pics(self):
        """Every camera has a "pic" flag (a picture is taken of it).  A project from before has none: the selected camera is ticked, like Render used to do."""
        cams = self.proj["cameras"]
        if cams and not any("pic" in c for c in cams):
            k = self.cur_cam if 0 <= self.cur_cam < len(cams) else 0
            for i, c in enumerate(cams):
                c["pic"] = i == k
        for c in cams:
            c.setdefault("pic", True)

    def fill_render_cams(self):
        if self.proj is None:
            return
        self.ensure_pics()
        self.r_cams.blockSignals(True)
        self.r_cams.clear()
        for c in self.proj["cameras"]:
            it = QListWidgetItem(c["name"])
            it.setFlags((it.flags() | Qt.ItemFlag.ItemIsUserCheckable) & ~Qt.ItemFlag.ItemIsEditable)
            it.setCheckState(Qt.CheckState.Checked if c.get("pic") else Qt.CheckState.Unchecked)
            self.r_cams.addItem(it)
        self.r_cams.blockSignals(False)
        self.update_items_note()

    def pic_toggled(self, item):
        i = self.r_cams.row(item)
        cams = self.proj["cameras"] if self.proj else []
        if 0 <= i < len(cams):
            cams[i]["pic"] = item.checkState() == Qt.CheckState.Checked
            self.update_items_note()
            self.mark("none")

    def pic_all(self, on):
        if self.proj is None:
            return
        for c in self.proj["cameras"]:
            c["pic"] = bool(on)
        self.fill_render_cams()
        self.mark("none")

    def items_changed(self):
        self.show_video_row()
        self.update_items_note()
        self.changed("none")

    def show_video_row(self):
        """The kind of video file is asked only when a video is to be made."""
        on = self.o_vid.isChecked()
        self.o_vfmt.setVisible(on)
        lab = self.s_out.form.labelForField(self.o_vfmt)
        if lab is not None:
            lab.setVisible(on)

    def update_items_note(self):
        if getattr(self, "r_note", None) is None:
            return
        cams = self.proj["cameras"] if self.proj else []
        n = sum(1 for c in cams if c.get("pic"))
        k = sum(1 for c in cams if c.get("anim"))
        lines = []
        if self.o_pics.isChecked():
            lines.append(f"{n} of {len(cams)} cameras ticked: " + (f"{n} picture{'s' if n != 1 else ''}." if n else "no pictures yet, tick a camera."))
        if self.o_vid.isChecked():
            lines.append(f"Video along the {k} cameras ticked on the Cameras page." if k >= 2 else "Video needs two or more cameras ticked on the Cameras page.")
        if not lines:
            lines.append("Tick Pictures or Video.")
        self.r_note.setText("<br>".join(lines))

    def update_mem_note(self):
        """A very big picture is allowed; this says what it costs: the computer's own memory (rc.host_memory) and, above what the renderer draws at once, the strips."""
        w, h = self.o_w.value(), self.o_h.value()
        mp = w * h / 1e6
        self.o_mem.setVisible(mp >= 16)
        den = self.o_den.isChecked()
        need = rc.host_memory(w, h, den)
        n = len(rc.strips(w, h))
        txt = f"{mp:.0f} megapixels: needs about {need / 1e9:.1f} GB of free memory in the computer"
        if n > 1:
            txt += f"; the render is drawn in {n} strips, one after the other, so the graphics card needs no more than for a {rc.WAVEFRONT / 1e6:.0f} megapixel picture"
        txt += "."
        if den:
            txt += " The denoiser works on the whole picture at once and may run out of memory first: the render then goes on without it."
        self.o_mem.setText(txt)

    # ---- Preview pixels: the sharp picture
    def px_value(self):
        n = self.pv_px.currentData()
        return int(self.pv_px_n.value()) if n == -2 else int(n if n is not None else 0)

    def push_px(self, v):
        """The project's value (0 screen size, -1 same as the render picture, else pixels across) into the two boxes."""
        v = int(v)
        k = next((i for i, (_t, n) in enumerate(PREVIEW_PX) if n == v and n != -2), None)
        if k is None:
            k = next(i for i, (_t, n) in enumerate(PREVIEW_PX) if n == -2)
            self.pv_px_n.setValue(max(self.pv_px_n.minimum(), min(self.pv_px_n.maximum(), v)))
        self.pv_px.setCurrentIndex(k)
        self.pv_px_n.setVisible(PREVIEW_PX[k][1] == -2)
        self.update_px_note()

    def px_target(self):
        """Pixels across the sharp Preview picture, 0 = just the live view."""
        if self.proj is None:
            return 0
        v = self.px_value()
        return int(self.proj["render"]["width"]) if v == -1 else max(0, v)

    def update_px_note(self):
        if getattr(self, "pv_px_note", None) is None:
            return
        n = self.px_target()
        if n <= 0:
            self.pv_px_note.setText("Drawn at the size of the view on screen: the fastest.")
        else:
            r = self.proj["render"]
            self.pv_px_note.setText(f"Drawn {n} px across ({n} x {int(round(n * r['height'] / max(1, r['width'])))} for the picture frame), then scaled to fit the view. "
                                    "More pixels are sharper and slower.")

    def px_changed(self):
        self.pv_px_n.setVisible(self.pv_px.currentData() == -2)
        self.px_off = False
        if self.proj is None or getattr(self, "loading", False):
            return
        self.proj["render"]["preview_px"] = self.px_value()
        self.dirty = True
        self.set_title()
        self.update_px_note()
        self.sharp_hide()
        self.px_schedule()

    def sharp_hide(self):
        if self.sharp is not None:
            self.sharp.clear()

    def px_schedule(self):
        """Make the sharp picture when the view has been still for a moment (Preview only, and only when more pixels than the screen's are asked for)."""
        if self.pl is None or self.proj is None or self.mode != "preview" or self.px_off or self.px_target() <= 0:
            self.px_timer.stop()
            self.sharp_hide()
            return
        self.px_timer.start()

    def sharp_now(self):
        if self.pl is None or self.proj is None or self.mode != "preview" or self.px_off:
            return
        n = self.px_target()
        if n <= 0:
            return self.sharp_hide()
        if (self.hold or self.pending is not None or self.timer.isActive() or self.play_timer.isActive() or self.px_busy
                or QApplication.mouseButtons() != Qt.MouseButton.NoButton):
            self.px_timer.start()                               # not still yet: look again in a moment
            return
        try:
            self.px_busy = True
            w_px = max(1, int(self.pl.render_window.GetSize()[0]))
            k = max(1, min(16, int(math.ceil(n / w_px))))
            img = np.ascontiguousarray(self.pl.screenshot(None, return_img=True, scale=k))[..., :3]
            h, w = img.shape[:2]
            qi = QImage(img.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
            self.sharp.show_image(qi)
        except Exception as ex:  # noqa: BLE001 - the live view is still there: say so, and stop trying until the setting is changed
            self.px_off = True
            self.sharp_hide()
            self.say(f"(Preview pixels: the sharp picture could not be made here, the live view is shown instead: {ex})")
        finally:
            self.px_busy = False

    # ================================================================ settings and cameras as text files
    def json_dialog_save(self, title, name, data):
        start = os.path.join(self.start_dir() or "", name)
        path, _ = QFileDialog.getSaveFileName(self, title, start, "Text file (*.json *.txt)")
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".json"
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1)
        self.statusBar().showMessage(f"Saved {path}")

    def json_dialog_open(self, title):
        path, _ = QFileDialog.getOpenFileName(self, title, self.start_dir(), "Text file (*.json *.txt)")
        if not path:
            return None
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception as ex:
            QMessageBox.warning(self, "Open", f"Could not read that file: {ex}")
            return None

    def export_settings(self):
        if self.proj is None:
            return
        self.pull_from_controls()
        self.json_dialog_save("Export general settings", "render_settings.json", rs.export_settings(self.proj))

    def import_settings(self):
        if self.proj is None:
            return
        d = self.json_dialog_open("Import general settings")
        if d is None:
            return
        try:
            rs.import_settings(self.proj, d)
        except Exception as ex:
            QMessageBox.warning(self, "Import", str(ex))
            return
        self.push_to_controls()
        self.cam_selected(self.cur_cam)
        self.mark()
        self.draw_scene()
        self.statusBar().showMessage("Settings imported: sun, spot light, floor, picture, quality and animation.")

    def export_cameras(self):
        if self.proj is None:
            return
        self.pull_from_controls()
        self.json_dialog_save("Export cameras", "render_cameras.json", rs.export_cameras(self.proj))

    def import_cameras(self):
        if self.proj is None:
            return
        d = self.json_dialog_open("Import cameras")
        if d is None:
            return
        try:
            cams = rs.import_cameras(d)
        except Exception as ex:
            QMessageBox.warning(self, "Import", str(ex))
            return
        box = QMessageBox(self)
        box.setWindowTitle("Import cameras")
        box.setText(f"{len(cams)} camera(s) in the file.")
        b_rep = box.addButton("Replace my cameras", QMessageBox.ButtonRole.AcceptRole)
        b_add = box.addButton("Add to my cameras", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() is b_rep:
            self.proj["cameras"] = cams
        elif box.clickedButton() is b_add:
            for c in cams:
                c["name"] = self.unique_name(c["name"])
                self.proj["cameras"].append(c)
        else:
            return
        self.cur_cam = 0
        self.fill_cameras()
        self.mark("helpers")

    # ================================================================ opening / saving
    def open_tabs(self):
        """[(label, tab)] of the parts and assemblies open in the program, the one last looked at first."""
        if self.shell is None:
            return []
        out = []
        for i in range(self.shell.tabs.count()):
            w = self.shell.tabs.widget(i)
            if hasattr(w, "asm") or (getattr(w, "doc", None) is not None and hasattr(w.doc, "features")):
                saved = bool(getattr(w, "path", None))
                out.append((f"{self.tab_name(w)}   ({'assembly' if hasattr(w, 'asm') else 'part'}{'' if saved else ', not saved yet'})", w))
        first = self.src_tab if self.alive(self.src_tab) else getattr(self, "candidate", None)
        out.sort(key=lambda t: t[1] is not first)
        return out

    def browse_model(self, parent=None):
        p, _ = QFileDialog.getOpenFileName(parent or self, "Part or assembly to show", self.start_dir(), "Part or assembly (*.gpd *.gpa)")
        return p

    def open_model_dialog(self):
        if self.block_locked():
            return False
        p = self.browse_model()
        return self.import_file(p) if p else False

    def block_locked(self):
        """In a Workbench block the model is the part or assembly wired into the block: it is changed there (Refresh of the Model cell), not here.  -> True (and says so) when this tab is one."""
        if not self.block_model or self._block_loading:
            return False
        QMessageBox.information(self, "Import source", "The model of this block is the part or assembly wired into its Model cell.\n\n"
                                "To show another one, change the wire in the Workbench and press Refresh on the Model cell.")
        return True

    def attach_workbench(self, hook):
        """The tab of a Visualize block in a Workbench project.  `hook` answers model() -> {"name", "kind", "data", "hash"} of the part / assembly wired into the block's Model cell
        (or None), same(item) -> True when the project already has that model, take(item) -> True when the model was taken in place."""
        self.wb = hook
        self.block_model = True
        bt = getattr(self, "bar_buttons", {}).get("import")
        if bt is not None:
            bt.setText("Import")
            bt.setToolTip("Takes the part or assembly wired into this block's Model cell, or reads it again after it changed. The sun, picture and output settings stay; the cameras, looks, floor and spot light start again.")
        for a in (getattr(self, "a_save", None), getattr(self, "a_save_as", None)):
            if a is not None:
                a.setVisible(False)                          # (the project saves this block: there is no Visualize project of its own to make)
        self.show_state()

    def import_linked(self):
        """Import in a Workbench block: the source is the part / assembly wired into the Model cell, so nothing is asked about where it comes from."""
        try:
            item = self.wb.model()
        except Exception as ex:                              # noqa: BLE001
            self.statusBar().showMessage(f"The wired model could not be read: {ex}")
            return False
        if item is None:
            self.statusBar().showMessage("Nothing to import yet: wire a Part or an Assembly that has something in it into this block's Model cell, then press Import.")
            return False
        if self.proj is not None and self.wb.same(item):
            self.statusBar().showMessage(f"{item['name']} is already the model: nothing changed.")
            return False
        if self.proj is not None:
            r = QMessageBox.question(self, "Import", f"Take the new version of {item['name']}?\n\nThe sun, the picture and video settings and the output folder stay. The cameras, the looks, "
                                     "the floor and the spot light start again, because they depend on the size and the bodies of the model.")
            if r != QMessageBox.StandardButton.Yes:
                return False
        return bool(self.wb.take(item))

    def import_source(self):
        """Choose the model: a part / assembly that is open in the program (as it is on screen, saved or not), or a file."""
        if self.wb is not None:
            return self.import_linked()
        if self.block_locked():
            return False
        tabs = self.open_tabs()
        if not tabs:
            return self.open_model_dialog()
        dlg = QDialog(self)
        dlg.setWindowTitle("Import source")
        dlg.setMinimumWidth(440)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("Show this part or assembly (Visualize works on its own copy):"))
        lst = QListWidget()
        for text, _w in tabs:
            lst.addItem(text)
        lst.setCurrentRow(0)
        lst.setMaximumHeight(max(90, min(260, 24 * len(tabs) + 12)))
        lst.itemDoubleClicked.connect(lambda _i: dlg.accept())
        lay.addWidget(lst)
        pick = {"file": None}
        bb = QDialogButtonBox()
        b_file = bb.addButton("Browse for a file...", QDialogButtonBox.ButtonRole.ActionRole)
        b_ok = bb.addButton("Import", QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(QDialogButtonBox.StandardButton.Cancel)
        b_ok.setDefault(True)
        ui_kit.primary(b_ok)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)

        def browse():
            f = self.browse_model(dlg)
            if f:
                pick["file"] = f
                dlg.accept()
        b_file.clicked.connect(browse)
        if not dlg.exec():
            return False
        if pick["file"]:
            return self.import_file(pick["file"])
        row_ = lst.currentRow()
        return self.import_tab(tabs[row_][1]) if row_ >= 0 else False

    def confirm_replace(self):
        """Asked only when something would be lost: a saved project, or settings changed since the model came in."""
        if self.proj is None or not (self.proj_path or self.dirty):
            return True
        box = QMessageBox(self)
        box.setWindowTitle("Import source")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"Replace {self.src_name} with another model?")
        box.setInformativeText("The sun, the picture and video settings and the output folder stay. The cameras, the looks, the floor and the "
                               "spot light start again, because they depend on the size and the bodies of the model."
                               + ("\n\nThe project's copy is replaced when you save." if self.proj_path else ""))
        yes = box.addButton("Replace the model", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return box.clickedButton() is yes

    def import_tab(self, w):
        return self.import_model(lambda: self.load_from_widget(w), self.tab_name(w), tab=w)

    def import_file(self, path):
        if self.shell is not None:                           # the file is open: what is on screen is what the user means
            i = self.shell.find_tab(path)
            w = self.shell.tabs.widget(i) if i is not None else None
            if w is not None and w is not self and (hasattr(w, "asm") or getattr(w, "doc", None) is not None):
                return self.import_tab(w)
        if not path.lower().endswith(MODEL_EXT):
            QMessageBox.information(self, "Import source", f"{os.path.basename(path)} is not a part (.gpd) or an assembly (.gpa).")
            return False

        def read():
            self.load_model(path)
            self.orig_path = path
        return self.import_model(read, os.path.basename(path))

    def import_model(self, load, name, tab=None):
        """Puts another model in this tab.  A first model simply appears; one that replaces another keeps the general settings (and the
        looks of bodies with the same name).  Nothing changes when it cannot be read."""
        if self.block_locked():
            return False
        had = self.proj is not None
        if had and not self._block_loading and not self.confirm_replace():
            return False
        lose = had and bool(self.dirty or self.proj_path)     # there is work in this tab: the change must be saved
        if had:
            self.pull_from_controls()
        keep = (copy.deepcopy(self.proj), self.bodies, self.meshes, self.src_name, self.snapshot, self.orig_path, self.src_tab)
        try:
            self.src_tab = tab
            with diag.timed("Visualize: load a model into the tab", slow=0.5, detail=str(name)):
                load()
        except Exception as ex:
            self.proj, self.bodies, self.meshes, self.src_name, self.snapshot, self.orig_path, self.src_tab = keep
            self.refresh_source_label()
            QMessageBox.warning(self, "Import source", f"Could not show {name}: {ex}")
            return False
        if had:
            old = keep[0]
            for k in KEPT_ON_IMPORT:
                if k in old:
                    self.proj[k] = old[k]
            rs.carry_looks(self.proj, old, self.bodies)
            self.repack = True
        self.finish_open()
        if lose:
            self.dirty = True
            self.set_title()
        try:
            import recent
            if self.orig_path:
                recent.set_last_folder(self.orig_path)
        except Exception:
            pass
        return True

    def open_project_dialog(self):
        p = QFileDialog.getExistingDirectory(self, "Open Visualize project (a .gpv folder)", self.start_dir())
        if not p:
            return False
        if not os.path.isfile(os.path.join(p, vp.MARKER)):
            QMessageBox.information(self, "Open Visualize project", f"{os.path.basename(p)} is not a Visualize project: it has no {vp.MARKER} in it.\n\n"
                                    "A Visualize project is a folder whose name ends in .gpv. To show a part or an assembly, use Import part or assembly...")
            return False
        return self.take_path(p)

    def start_dir(self):
        """Where a file dialog opens: beside the project or its model, else where the user last opened something."""
        for p in ((self.proj_path, self.orig_path, self.proj.get("source")) if self.proj else ()):
            if p and os.path.isdir(os.path.dirname(os.path.abspath(p))):
                return os.path.dirname(os.path.abspath(p))
        try:
            import recent
            return recent.last_folder()
        except Exception:
            return ""

    def open_any(self, path):
        if not self.ask_save():
            return False
        try:
            if os.path.isdir(path):
                self.open_folder(path)
            elif path.lower().endswith(".gpr"):
                proj = rs.load_project(path)
                src = proj.get("source", "")
                if src and not os.path.isabs(src):
                    src = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(path)), src))
                if not src or not os.path.exists(src):
                    QMessageBox.warning(self, "Visualize", f"The model of this render project was not found:\n{src}")
                    return False
                self.load_model(src)
                self.merge_project(proj)
                self.proj_path = path
            else:
                self.load_model(path)
                self.orig_path = path
                self.proj_path = None
                self.src_tab = None
        except Exception as ex:
            QMessageBox.warning(self, "Visualize", f"Could not open {os.path.basename(path.rstrip('/' + os.sep))}: {ex}")
            return False
        self.finish_open()
        return True

    def finish_open(self, keep_cam=False):
        n = len(self.proj["cameras"])
        self.cur_cam = min(max(self.cur_cam, 0), n - 1) if keep_cam and n else (0 if n else -1)
        self.push_to_controls()
        self.cam_list.setCurrentRow(self.cur_cam)
        self.setEnabled_props(True)
        self.dirty = False
        self.update_sun_readout()
        self.fill_view_combos()
        self.update_scrub_info()
        self.draw_scene(reset=not keep_cam)
        self.set_title()
        gone = self.cfg_gone
        self.statusBar().showMessage(f"{self.src_name}: {bodies_text(len(self.bodies))}." + (
            f" The configuration {gone.get('name')} is no longer in the model: it is shown as the model is." if gone else ""))
        self.show_state()

    def load_model(self, path, cfg=None):
        self.statusBar().showMessage(f"Reading {os.path.basename(path)}...")
        QApplication.processEvents()
        self.set_bodies(rs.load_bodies(path, cfg), path)
        self.snapshot = None

    def load_text_model(self, text, kind, name, cfg=None):
        """The model whose JSON is `text` ("part" or "assembly", every part of an assembly inside it, as a Workbench block keeps it): it has no file and no original, so the project keeps
        the text as the model to copy."""
        ext = ".gpa" if kind == "assembly" else ".gpd"
        tmp = tempfile.mkdtemp(prefix="opara_vis_")
        try:
            p = os.path.join(tmp, "model" + ext)
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
            self.statusBar().showMessage(f"Reading {name}...")
            QApplication.processEvents()
            bodies = rs.load_bodies(p, cfg)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.set_bodies(bodies, "", name)
        self.orig_path = None
        self.proj["orig"] = ""
        self.snapshot, self.snapshot_ext = text, ext

    def set_block(self):
        """This tab is the document of a Workbench block (see wb_tools.VisualizeAdapter): the model comes from the block's wire."""
        self.block_model = True
        self.update_output_label()
        self.show_state()

    def start_block_project(self, folder, text, kind, name):
        """A new tab of a Workbench block becomes the project in `folder`, with its own copy of the model (see load_text_model).  Raises when the model has no solid or the folder cannot be written."""
        self.load_text_model(text, kind, name)
        self.proj_path = folder
        self.repack = True
        self.finish_open()
        self.block_model = True
        if not self.save_project():
            raise ValueError(f"the project could not be written to {folder}")
        self.update_output_label()
        self.show_state()

    def replace_block_model(self, text, kind, name):
        """The block's Refresh: another version of the part / assembly wired into it.  The sun, the picture and video settings and the output folder stay; the cameras, the looks, the floor
        and the spot light start again (they depend on the size and the bodies of the model); the project's copy is renewed at the next save.  -> True when it was taken."""
        self._block_loading = True
        try:
            want = (self.proj or {}).get("config")
            return self.import_model(lambda: self.load_text_model(text, kind, name, want), name)
        finally:
            self._block_loading = False

    def set_bodies(self, bodies, path, name=None):
        """The model to show: a new project (default looks, lights and cameras) around these bodies.  Nothing changes when there is no solid."""
        if not bodies:
            raise ValueError("there is no solid to show yet (a part needs at least one feature such as an extrude; an assembly needs a visible part)")
        with diag.timed("Visualize: mesh the bodies", slow=0.5, detail=f"{len(bodies)} bodies"):
            meshes = [rs.mesh_of(b[1]) for b in bodies]
        self.bodies, self.meshes = bodies, meshes
        self.proj = rs.new_project(bodies, meshes, path or "")
        self.proj["orig"] = path or ""
        self.cfgs = list(getattr(bodies, "configs", []))
        self.cfg_shown = getattr(bodies, "shown", None)
        self.proj["config"] = getattr(bodies, "applied", None)         # the configuration chosen here ({"id", "name"}), None = the model as it is
        self.cfg_gone = getattr(bodies, "gone", None)
        self.src_name = name or os.path.basename(path or "") or "model"
        self.refresh_source_label()

    def refresh_source_label(self):
        self.src_lbl.setText(f"<b>{self.src_name}</b><br>{bodies_text(len(self.bodies))}" if self.proj else "(nothing open)")
        self.refresh_bar()
        self.refresh_cfg_box()

    def refresh_cfg_box(self):
        """The Configuration box of the Scene step: only for a model that has more than one; it shows the one the bodies on screen are in."""
        names = [n for _i, n in self.cfgs]
        many = self.proj is not None and len(names) > 1
        self.cfg_combo.blockSignals(True)
        self.cfg_combo.clear()
        if many:
            self.cfg_combo.addItems(names)
            self.cfg_combo.setCurrentText(self.cfg_shown if self.cfg_shown in names else names[0])
        self.cfg_combo.blockSignals(False)
        self.cfg_lbl.setVisible(many)
        self.cfg_combo.setVisible(many)
        a = getattr(self, "a_cfgs", None)
        if a is not None:
            a.setEnabled(many and not self.busy)

    def read_in_config(self, spec):
        """Reads the model again from where it is shown from (the open tab, the block's text, or the project's own copy), in the configuration `spec` ({"id", "name"}; None = as the model is)."""
        w = self.src_tab if self.alive(self.src_tab) else None
        if w is not None:
            self.load_from_widget(w, spec)
        elif self.snapshot:
            self.load_text_model(self.snapshot, "assembly" if self.snapshot_ext == ".gpa" else "part", self.src_name, spec)
        else:
            self.load_model(self.proj["source"], spec)

    def set_config(self, name, quiet=False):
        """Shows the model in configuration `name` (None = as the model is): the bodies are read again; the looks, lights and cameras stay, like Update from original.  The choice is
        kept in the project by the configuration's id.  -> True when it was taken."""
        if self.proj is None or self.busy:
            return False
        spec = next(({"id": i, "name": n} for i, n in self.cfgs if n == name), None) if name else None
        if name and spec is None:
            return False
        if not quiet and spec is not None and spec == self.proj.get("config") and name == self.cfg_shown:
            return True                                             # already shown, and already the project's choice
        self.pull_from_controls()
        keep = (copy.deepcopy(self.proj), self.bodies, self.meshes, self.src_name, self.snapshot, self.orig_path, self.src_tab, self.cfgs, self.cfg_shown, self.snapshot_ext)
        try:
            self.read_in_config(spec)
        except Exception as ex:                                     # noqa: BLE001 - nothing changes
            (self.proj, self.bodies, self.meshes, self.src_name, self.snapshot, self.orig_path, self.src_tab, self.cfgs, self.cfg_shown, self.snapshot_ext) = keep
            self.refresh_source_label()
            QMessageBox.warning(self, "Configuration", f"Could not show the configuration {name}: {ex}")
            return False
        old = keep[0]
        self.merge_project(old)
        for n, o in (old.get("look_over") or {}).items():           # the looks set for a body that this configuration does not have wait for the one that does
            if o and n not in self.proj.get("look_over", {}):
                self.proj.setdefault("look_over", {})[n] = o
        self.src_name, self.orig_path, self.src_tab = keep[3], keep[5], keep[6]
        self.finish_open(keep_cam=True)
        self.dirty = True
        self.set_title()
        if not quiet:
            self.statusBar().showMessage(f"{self.src_name} in the configuration {self.cfg_shown}: {bodies_text(len(self.bodies))}. The looks, lights and cameras were kept.")
        return True

    def source_text(self):
        """(JSON text, original path) of the model to copy into a project: the open tab as it is now, else the file."""
        w = self.src_tab if self.alive(self.src_tab) else None
        if w is not None:
            return (w.asm.to_json() if hasattr(w, "asm") else w.doc.to_json()), getattr(w, "path", None)
        if self.snapshot:
            return self.snapshot, None
        p = self.proj["source"]
        with open(p, encoding="utf-8") as f:
            return f.read(), (self.proj.get("orig") or p)

    def save_project(self, as_new=False):
        """Saves the project folder: visualize.json + its own copy of the model + the output folder.  Nothing links back to the original."""
        if self.proj is None:
            return False
        if as_new and self.wb is not None:
            return self.save_copy()
        self.pull_from_controls()
        folder = self.proj_path
        fresh = as_new or not folder
        if fresh:
            model = self.proj.get("orig") or (self.proj["source"] if not self.snapshot else "")
            if self.embedded and not as_new and model:
                folder = vp.new_folder_name(model)                      # beside the part / assembly, named after it
            else:
                start = vp.new_folder_name(model or os.path.join(self.start_dir(), os.path.splitext(self.src_name)[0] or "model"))
                folder, _ = QFileDialog.getSaveFileName(self, "Save Visualize project (a folder)", start, "Visualize project (*.gpv)")
                if not folder:
                    return False
                if not folder.lower().endswith(vp.EXT):
                    folder += vp.EXT
        try:
            os.makedirs(folder, exist_ok=True)
            if fresh or self.repack or not os.path.isdir(os.path.join(folder, vp.SOURCE_DIR)):
                text, orig = self.source_text()
                main, missing = vp.pack_source(folder, text, orig, None if orig else (os.path.splitext(self.src_name)[0] or None), None if orig else self.snapshot_ext)
                if missing:
                    self.statusBar().showMessage("Not found, left out of the copy: " + ", ".join(missing))
                self.proj["source"] = os.path.join(folder, main)
                self.proj["orig"] = orig or self.proj.get("orig") or ""
                self.orig_path = self.proj["orig"] or None
                self.snapshot = None                                    # the project has its own copy now
                self.repack = False
            main_rel = os.path.relpath(self.proj["source"], folder).replace(os.sep, "/")
            vp.write(folder, self.proj, main_rel)
        except Exception as ex:
            QMessageBox.warning(self, "Visualize", f"Could not save the project: {ex}")
            return False
        self.proj_path = folder
        self.dirty = False
        self.update_output_label()
        self.set_title()
        self.statusBar().showMessage(f"Saved {folder}")
        self.refresh_bar()
        return True

    def save_copy(self):
        """Save As in a Workbench block: a copy of the project folder (the pictures and videos too) goes where the person says; the block stays as it is."""
        if not self.save_project():
            return False
        start = os.path.join(os.path.dirname(self.proj_path), os.path.basename(self.proj_path))
        folder, _ = QFileDialog.getSaveFileName(self, "Save a copy of the Visualize project (a folder; the block stays as it is)", start, "Visualize project (*.gpv)")
        if not folder:
            return False
        if not folder.lower().endswith(vp.EXT):
            folder += vp.EXT
        try:
            shutil.copytree(self.proj_path, folder, dirs_exist_ok=True)
        except OSError as ex:
            QMessageBox.warning(self, "Visualize", f"Could not save the copy: {ex}")
            return False
        self.statusBar().showMessage(f"A copy was saved to {folder}. The project keeps its own.")
        return True

    def ask_save(self):
        if not self.dirty or self.proj is None or self.embedded:
            return True
        r = QMessageBox.question(self, "Visualize", "Save the changes to the Visualize project first?",
                                 QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
        if r == QMessageBox.StandardButton.Cancel:
            return False
        if r == QMessageBox.StandardButton.Save:
            return self.save_project()
        return True

    def closeEvent(self, ev):
        if not self.ask_save():
            ev.ignore()
            return
        self.stop_render()
        try:
            if self.pl is not None:
                self.pl.close()
        except Exception:
            pass
        super().closeEvent(ev)

    # ================================================================ appearance
    def fill_appearance(self):
        """The Appearance step: the list of bodies (to link several into a look group), then a box for each look group and for each body that is in none."""
        keep_sel = set(self.app_selected()) if getattr(self, "app_list", None) is not None else set()
        try:
            keep_find = self.app_find.text() if getattr(self, "app_find", None) is not None else ""
        except RuntimeError:
            keep_find = ""
        while self.app_lay.count():
            it = self.app_lay.takeAt(0)
            wd = it.widget()
            if wd is not None:
                wd.setParent(None)
                wd.deleteLater()
        self.app_ctrl = {}
        self.app_boxes = {}
        gm = rs.group_map(self.proj)
        names = [n for n, _s, _m in self.bodies]
        mats = {n: m for n, _s, m in self.bodies}
        # ---- link several bodies: pick them in the list, then Link
        self.app_lay.addWidget(note_label("Bodies in a group share colour, metallic, roughness and surface wear: change one and the rest follow. Pick two or more bodies below "
                                          "(Ctrl or Shift click), then Link selected."))
        self.app_find = QLineEdit()
        self.app_find.setPlaceholderText("Find a body by name")
        self.app_find.setClearButtonEnabled(True)
        self.app_find.blockSignals(True)
        self.app_find.setText(keep_find)
        self.app_find.blockSignals(False)
        self.app_find.textChanged.connect(self.app_filter_changed)
        self.app_lay.addWidget(self.app_find)
        self.app_list = QListWidget()
        self.app_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.app_list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.app_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.app_list.setWordWrap(False)
        self.app_list.setUniformItemSizes(True)
        for n in names:
            it = QListWidgetItem(n)
            it.setData(Qt.ItemDataRole.UserRole, n)
            self.app_list.addItem(it)
        rowh = max(18, self.app_list.fontMetrics().height() + 6)
        self.app_list.setFixedHeight(min(max(len(names), 3), 8) * rowh + 8)
        self.app_lay.addWidget(self.app_list)
        for i in range(self.app_list.count()):
            it = self.app_list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) in keep_sel:
                it.setSelected(True)
        self.b_sel_shown = QPushButton("Select shown")
        self.b_sel_shown.setToolTip("Selects every body in the list that the search leaves in it.")
        self.b_link = QPushButton("Link selected")
        self.b_link.setToolTip("Puts the selected bodies in one new group. The group takes the look of the first one selected (in the list's order).")
        self.b_add = QPushButton("Add to group")
        self.b_add.setToolTip("Puts the selected bodies in a group that is already there. They take its look.")
        self.b_out = QPushButton("Take out")
        self.b_out.setToolTip("Takes the selected bodies out of their groups. Each keeps the look it has now.")
        self.b_sel_shown.clicked.connect(self.app_select_shown)
        self.b_link.clicked.connect(self.link_selected)
        self.b_out.clicked.connect(self.take_out_selected)
        grid = QWidget()
        gl = QFormLayout(grid)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.addRow(row(self.b_sel_shown, self.b_link))
        gl.addRow(row(self.b_add, self.b_out))
        self.app_lay.addWidget(grid)
        self.app_list.itemSelectionChanged.connect(self.app_buttons)
        self.app_filter_changed(keep_find)
        self.refresh_app_list()
        # ---- a box for each group
        for g in rs.groups(self.proj):
            present = [m for m in g["members"] if m in self.proj["appearance"]]
            if not present:
                continue                                           # all its members belong to another configuration: it waits
            rep = present[0]
            ap = self.proj["appearance"][rep]
            box = QFrame()
            box.setFrameShape(QFrame.Shape.StyledPanel)
            f = QFormLayout(box)
            f.setContentsMargins(6, 4, 6, 4)
            gname = QLineEdit(g["name"])
            gname.setToolTip("The name of this group (type to rename it).")
            gname.editingFinished.connect(lambda gid=g["id"], w=gname: self.rename_group(gid, w.text()))
            f.addRow("Group", gname)
            shown = ", ".join(present[:3]) + (f" and {len(present) - 3} more" if len(present) > 3 else "")
            f.addRow(ElidedLabel(f"{bodies_text(len(present))}: {shown}", Qt.TextElideMode.ElideRight, css="color:#53647c; font-size:11px; padding:0 4px;"))
            f.itemAt(f.rowCount() - 1, QFormLayout.ItemRole.SpanningRole).widget().setToolTip(", ".join(present))
            ctl = self.look_rows(f, rep, ap, "this group")
            ungroup = QPushButton("Ungroup")
            ungroup.setToolTip("Takes the group apart. Every body keeps the look it has now.")
            ungroup.clicked.connect(lambda _=False, gid=g["id"]: self.ungroup(gid))
            ctl["ungroup"] = ungroup
            f.addRow(ungroup)
            self.app_lay.addWidget(box)
            self.app_boxes[g["id"]] = box
            for m in present:
                self.app_ctrl[m] = ctl
            self.show_source_note(rep)
        # ---- a box for each body that is in no group
        for name in names:
            if name in gm:
                continue
            ap = self.proj["appearance"][name]
            box = QFrame()
            box.setFrameShape(QFrame.Shape.StyledPanel)
            f = QFormLayout(box)
            f.setContentsMargins(6, 4, 6, 4)
            f.addRow(ElidedLabel(name, bold=True))
            f.addRow(note_label(mats.get(name) or "no material"))
            self.app_ctrl[name] = self.look_rows(f, name, ap, "this body")
            self.app_lay.addWidget(box)
            self.show_source_note(name)
        self.app_buttons()
        if getattr(self, "app_focus", None) is not None:
            QTimer.singleShot(0, self.app_scroll_to_group)

    def app_scroll_to_group(self):
        """After Link or Add to group the panel is scrolled to the group's boxes (they are below the list), where its colour is set."""
        gid, self.app_focus = getattr(self, "app_focus", None), None
        box = self.app_boxes.get(gid)
        sc = self.props_dock.widget() if getattr(self, "props_dock", None) is not None else None
        if box is None or not isinstance(sc, QScrollArea):
            return
        try:
            sc.ensureWidgetVisible(box, 0, 12)
        except RuntimeError:                                       # the boxes were made again in the meantime
            pass

    def look_rows(self, f, name, ap, what):
        """Colour, Metallic, Roughness, the note on where the look comes from and Restore original, added to form `f` for body `name` (for a look group:
        its first member, since a change to any member is a change to the group). Returns the controls."""
        cb = color_button(ap["color"])
        cb.setToolTip(f"Colour of {what} (right-click: back to the part's colour)")
        cb.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        cb.customContextMenuRequested.connect(lambda _p, n=name: self.reset_body(n, "color"))
        cb.clicked.connect(lambda _=False, n=name, b=cb: self.pick_body_color(n, b))
        rough = self.look_box(name, "roughness", ap["roughness"], "0 = a mirror, 1 = completely matt.")
        met = self.look_box(name, "metallic", ap["metallic"], "0 = paint or plastic, 1 = bare metal.")
        wear = self.wear_rows(f, name, ap, what)
        reset = QPushButton("Restore original")
        reset.setToolTip(f"Takes away what was set here for {what}: it looks as the part (or the assembly) says again - its Display tab, else its material.")
        reset.clicked.connect(lambda _=False, n=name: self.reset_body(n))
        where = note_label("")
        f.addRow("Colour", cb)
        f.addRow("Metallic", met)
        f.addRow("Roughness", rough)
        f.addRow(where)
        f.addRow(reset)
        return dict({"color": cb, "roughness": rough, "metallic": met, "where": where, "reset": reset}, **wear)

    WEAR_CHOICES = (("none", "None"), ("rust", "Rust"), ("paint", "Painted wear"))

    def wear_rows(self, f, name, ap, what):
        """Surface wear (rust, or paint that chips and shows rusty metal), added to form `f`: the kind, how much, the size of the pattern, its seed and (for
        paint) how much more the edges wear.  It is made when a picture is rendered (Quick still, Quick video, Render), not in the live view.  Returns the controls."""
        w = ap.get("wear") or {}
        kind = QComboBox()
        for key, text in self.WEAR_CHOICES:
            kind.addItem(text, key)
        kind.setCurrentIndex(max(0, kind.findData(w.get("kind", "none"))))
        kind.setToolTip(f"Rust, or paint that chips (the edges first) and shows rusty metal, on {what}. Rust uses the colour, metallic and roughness above as bare metal; "
                        "painted wear uses them as the paint. It shows in the rendered pictures, not in the live view.")
        amt = dspin(0, 100, round(100 * float(w.get("amount", 0.35))), 5, 0, 72)             # a typed number, like Metallic and Roughness
        amt.setSuffix(" %")
        amt.setToolTip("How much of the surface is worn, in per cent: 0 = none, 100 = nearly all of it. Crevices, edges and up-facing faces go first.")
        scale = dspin(0.25, 4.0, float(w.get("scale", 1.0)), 0.25, 2, 72)
        scale.setToolTip("The size of the pattern: 1 = patches of about 10 cm, 0.5 = half that, 2 = twice.")
        seed = QSpinBox()
        seed.setRange(1, 9999)
        seed.setValue(int(w.get("seed", 1)))
        seed.setFixedWidth(72)
        seed.setKeyboardTracking(False)
        seed.setToolTip("Another number, another pattern with the same amount.")
        edge = dspin(0.0, 3.0, float(w.get("edge", 1.0)), 0.25, 2, 72)
        edge.setToolTip("Painted wear: how much sooner the paint wears off at edges. 0 = no more than elsewhere.")
        lab_amt, lab_scale, lab_seed, lab_edge = QLabel("Amount"), QLabel("Pattern size"), QLabel("Seed"), QLabel("Edge wear")
        f.addRow("Surface wear", kind)
        f.addRow(lab_amt, amt)
        f.addRow(lab_scale, scale)
        f.addRow(lab_seed, seed)
        f.addRow(lab_edge, edge)
        ctl = {"wear_kind": kind, "wear_amount": amt, "wear_scale": scale, "wear_seed": seed, "wear_edge": edge,
               "wear_rows": [(lab_amt, amt), (lab_scale, scale), (lab_seed, seed), (lab_edge, edge)]}
        kind.currentIndexChanged.connect(lambda _i, n=name: self.wear_kind_changed(n))
        amt.valueChanged.connect(lambda v, n=name: self.wear_field_changed(n, "amount", v / 100.0))
        scale.valueChanged.connect(lambda v, n=name: self.wear_field_changed(n, "scale", v))
        seed.valueChanged.connect(lambda v, n=name: self.wear_field_changed(n, "seed", v))
        edge.valueChanged.connect(lambda v, n=name: self.wear_field_changed(n, "edge", v))
        self.wear_rows_shown(ctl, w.get("kind", "none"))
        return ctl

    def wear_rows_shown(self, ctl, kind):
        """Amount, Pattern size and Seed show when there is a wear, Edge wear only for painted wear."""
        for k, (lab, wd) in enumerate(ctl["wear_rows"]):
            on = kind != "none" and (k < 3 or kind == "paint")
            lab.setVisible(on)
            wd.setVisible(on)

    def wear_kind_changed(self, name):
        if getattr(self, "loading", False):
            return
        c = self.app_ctrl[name]
        kind = c["wear_kind"].currentData()
        if rs.set_wear_field(self.proj, name, "kind", kind):
            w = rs.wear_of(self.proj, name) or {}
            for key, k, conv in (("wear_amount", "amount", lambda v: round(100 * v)), ("wear_scale", "scale", float), ("wear_seed", "seed", int), ("wear_edge", "edge", float)):
                if k in w:
                    c[key].blockSignals(True)
                    c[key].setValue(conv(w[k]))
                    c[key].blockSignals(False)
        self.wear_rows_shown(c, kind)
        self.show_source_note(name)
        self.mark("none")                                          # wear is made when a picture is rendered: nothing to draw again in the live view

    def wear_field_changed(self, name, field, value):
        if getattr(self, "loading", False):
            return
        if rs.set_wear_field(self.proj, name, field, value):
            self.show_source_note(name)
            self.mark("none")

    # ---- the look groups
    def app_selected(self):
        """The names of the bodies selected (and shown) in the Appearance list, in the list's order."""
        lst = getattr(self, "app_list", None)
        if lst is None:
            return []
        try:
            return [lst.item(i).data(Qt.ItemDataRole.UserRole) for i in range(lst.count()) if lst.item(i).isSelected() and not lst.item(i).isHidden()]
        except RuntimeError:                                       # the list was deleted with the boxes
            return []

    def refresh_app_list(self):
        gm = rs.group_map(self.proj)
        for i in range(self.app_list.count()):
            it = self.app_list.item(i)
            n = it.data(Qt.ItemDataRole.UserRole)
            g = gm.get(n)
            it.setText(f"{n}    [{g['name']}]" if g is not None else n)
            it.setToolTip(n if g is None else f"{n}: in the group {g['name']}")

    def app_filter_changed(self, text):
        t = str(text).strip().lower()
        for i in range(self.app_list.count()):
            it = self.app_list.item(i)
            it.setHidden(bool(t) and t not in str(it.data(Qt.ItemDataRole.UserRole)).lower())
        self.app_buttons()

    def app_select_shown(self):
        for i in range(self.app_list.count()):
            it = self.app_list.item(i)
            it.setSelected(not it.isHidden())

    def app_buttons(self):
        sel = self.app_selected()
        gm = rs.group_map(self.proj)
        self.b_link.setEnabled(len(sel) >= 2)
        self.b_out.setEnabled(any(n in gm for n in sel))
        gs = rs.groups(self.proj)
        self.b_add.setEnabled(bool(sel) and bool(gs))
        menu = QMenu(self.b_add)
        for g in gs:
            act = menu.addAction(g["name"])
            act.triggered.connect(lambda _=False, gid=g["id"]: self.add_selected_to(gid))
        self.b_add.setMenu(menu)

    def app_changed(self):
        """A group was made, changed or taken apart: the boxes are made again and the whole scene is drawn again."""
        self.fill_appearance()
        self.mark()

    def link_selected(self):
        gid = rs.make_group(self.proj, self.app_selected())
        if gid is not None:
            self.app_focus = gid
            self.app_changed()

    def add_selected_to(self, gid):
        if rs.add_to_group(self.proj, gid, self.app_selected()):
            self.app_focus = gid
            self.app_changed()

    def take_out_selected(self):
        if rs.take_out(self.proj, self.app_selected()):
            self.app_changed()

    def ungroup(self, gid):
        if rs.dissolve(self.proj, gid):
            self.app_changed()

    def rename_group(self, gid, text):
        g = rs.group_by_id(self.proj, gid)
        if g is not None and text.strip() and text.strip() != g["name"] and rs.rename_group(self.proj, gid, text):
            self.refresh_app_list()
            self.mark("none")

    def look_box(self, name, key, value, tip):
        """A typed number 0 to 1 (not a slider) for Metallic or Roughness; right-click: back to the part's value."""
        sp = dspin(0.0, 1.0, value, 0.05, 2, 72)
        sp.setToolTip(tip + "  Typed here, it wins over the part's Display tab and its material (right-click: back to the part's value).")
        sp.valueChanged.connect(lambda v, n=name, k=key: self.set_body(n, k, v))
        sp.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        sp.customContextMenuRequested.connect(lambda _p, n=name, k=key: self.reset_body(n, k))
        return sp

    def show_source_note(self, name):
        """Under a body's boxes: where its look comes from."""
        c = self.app_ctrl.get(name)
        if c is None:
            return
        over = rs.overridden(self.proj, name)
        names = {"color": "colour", "metallic": "metallic", "roughness": "roughness", "wear": "surface wear"}
        grp = name in rs.group_map(self.proj)
        c["where"].setText(("Set for the group: " + ", ".join(names[k] for k in over) + ". The rest comes from each part." if over else
                            "All from each part: its Display tab, else its material.") if grp else
                           ("Set here: " + ", ".join(names[k] for k in over) + ". The rest comes from the part." if over else
                            "All from the part: its Display tab, else its material."))
        c["reset"].setEnabled(bool(over))

    def pick_body_color(self, name, btn):
        c = pick_color(self, self.proj["appearance"][name]["color"])
        if c is not None:
            rs.set_override(self.proj, name, "color", c)
            set_button_color(btn, c)
            self.show_source_note(name)
            self.mark()

    def set_body(self, name, key, v):
        if getattr(self, "loading", False):
            return
        if rs.set_override(self.proj, name, key, v):
            self.show_source_note(name)
            self.mark()

    def reset_body(self, name, key=None):
        """Back to the part's look (one key, or all of the body's)."""
        rs.clear_override(self.proj, name, key)
        ap = self.proj["appearance"][name]
        c = self.app_ctrl[name]
        set_button_color(c["color"], ap["color"])
        for k in ("roughness", "metallic"):
            c[k].blockSignals(True)
            c[k].setValue(ap[k])
            c[k].blockSignals(False)
        if key in (None, "wear"):                                   # the wear controls show what the project says now
            w = ap.get("wear") or {}
            c["wear_kind"].blockSignals(True)
            c["wear_kind"].setCurrentIndex(max(0, c["wear_kind"].findData(w.get("kind", "none"))))
            c["wear_kind"].blockSignals(False)
            for ck, k2, conv in (("wear_amount", "amount", lambda v: round(100 * v)), ("wear_scale", "scale", float), ("wear_seed", "seed", int), ("wear_edge", "edge", float)):
                if k2 in w:
                    c[ck].blockSignals(True)
                    c[ck].setValue(conv(w[k2]))
                    c[ck].blockSignals(False)
            self.wear_rows_shown(c, w.get("kind", "none"))
        self.show_source_note(name)
        self.mark()

    # ================================================================ floor / up axis
    def model_bounds(self):
        return rs.bounds_of(self.meshes)

    def units_changed(self, *_a):
        """File > Units changed: length boxes and their labels show the new unit (the values stay in mm)."""
        for lb, text in getattr(self, "len_labels", []):
            lb.setText(unitctl.label(text))
        for w in self.sp_pos + self.sp_tgt + self.cam_o + self.cam_t + [self.fl_z]:
            w.refresh_unit()

    def floor_bottom(self):
        if self.proj is None:
            return
        lo, hi = self.model_bounds()
        up = self.proj.get("up", "+Z")
        ax = rs.UP_AXES[up]
        z = float(lo[ax]) if up[0] == "+" else float(-hi[ax])
        self.fl_z.setValue(z)

    def up_changed(self, text):
        if self.proj is None or getattr(self, "loading", False) or text == self.proj.get("up"):
            return
        self.proj["up"] = text
        self.floor_bottom()
        lo, hi = self.model_bounds()
        r = QMessageBox.question(self, "Up direction", "Re-aim the cameras for the new up direction (replace them by the standard Iso and Front cameras)?")
        if r == QMessageBox.StandardButton.Yes:
            self.proj["cameras"] = [rs.view_camera(lo, hi, rs.PRESET_VIEWS["Iso"], name="Iso", up=text),
                                    rs.view_camera(lo, hi, rs.PRESET_VIEWS["Front"], name="Front", up=text)]
            self.cur_cam = 0
            self.fill_cameras()
        self.mark()
        self.draw_scene(reset=True)

    # ================================================================ cameras
    def fill_cameras(self):
        self.cam_list.blockSignals(True)
        self.cam_list.clear()
        for c in self.proj["cameras"]:
            it = QListWidgetItem(c["name"])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsEditable | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if c.get("anim") else Qt.CheckState.Unchecked)
            self.cam_list.addItem(it)
        self.cam_list.blockSignals(False)
        if 0 <= self.cur_cam < self.cam_list.count():
            self.cam_list.setCurrentRow(self.cur_cam)
        self.cam_selected(self.cur_cam)
        self.fill_view_combos()
        self.fill_render_cams()

    def cam_selected(self, i, redraw=True):
        self.cur_cam = i
        self.sel = ("tgt", i) if self.sel[0] == "tgt" else ("cam", i)
        loading = getattr(self, "loading", False)
        self.loading = True
        try:
            if 0 <= i < len(self.proj["cameras"]):
                c = self.proj["cameras"][i]
                for w, v in zip(self.cam_o, c["origin"]):
                    w.setValue(v)
                for w, v in zip(self.cam_t, c["target"]):
                    w.setValue(v)
                self.cam_fov.setValue(c["fov"])
                self.show_roll(c)
        finally:
            self.loading = loading
        self.sync_tools()
        if redraw:
            self.want_redraw("helpers")                       # only the cameras' look (which one is selected) changes, not the model

    def show_roll(self, c):
        """The Roll box shows camera dict c's roll (no change signal from the caller: it has `loading` set)."""
        self.cam_roll.setValue(rs.camera_roll(c, self.proj.get("up", "+Z")))
        self._roll_shown = self.cam_roll.value()

    def roll_changed(self, _v=0):
        """A roll was typed: the project follows, and the 3D view too when it is looking through this camera."""
        self.changed("helpers")
        if self.proj is not None and not getattr(self, "loading", False) and 0 <= self.view_cam == self.cur_cam < len(self.proj["cameras"]):
            self.apply_camera(self.proj["cameras"][self.view_cam])

    def cam_renamed(self, item):
        i = self.cam_list.row(item)
        if 0 <= i < len(self.proj["cameras"]):
            self.proj["cameras"][i]["anim"] = item.checkState() == Qt.CheckState.Checked
            self.update_anim_info()
            name = item.text().strip() or f"Camera {i + 1}"
            names = [c["name"] for k, c in enumerate(self.proj["cameras"]) if k != i]
            while name in names:
                name += "_2"
            self.proj["cameras"][i]["name"] = name
            if item.text() != name:
                self.cam_list.blockSignals(True)
                item.setText(name)
                self.cam_list.blockSignals(False)
            self.fill_render_cams()
            self.mark("helpers")

    def cam_move(self, d):
        i, L = self.cur_cam, self.proj["cameras"] if self.proj else []
        j = i + d
        if not (0 <= i < len(L) and 0 <= j < len(L)):
            return
        L[i], L[j] = L[j], L[i]
        self.cur_cam = j
        self.fill_cameras()
        self.mark()

    def unique_name(self, base):
        names = {c["name"] for c in self.proj["cameras"]}
        if base not in names:
            return base
        k = 2
        while f"{base} {k}" in names:
            k += 1
        return f"{base} {k}"

    def view_now(self):
        """(position, target, up, vertical fov) of the 3D view."""
        pos, foc, up = self.pl.camera_position
        return [float(x) for x in pos], [float(x) for x in foc], [float(x) for x in up], float(self.pl.camera.view_angle)

    def cam_add_view(self):
        if self.proj is None or self.pl is None:
            return
        o, t, u, fov = self.view_now()
        self.proj["cameras"].append({"name": self.unique_name(f"Camera {len(self.proj['cameras']) + 1}"), "origin": o, "target": t, "up": u, "fov": fov, "pic": True})
        self.cur_cam = len(self.proj["cameras"]) - 1
        self.fill_cameras()
        self.mark()

    def cam_add_preset(self, nm="Iso"):
        """A standard view (Iso, Front, Top ...) as a new camera, framing the whole model."""
        if self.proj is None:
            return
        lo, hi = self.model_bounds()
        c = rs.view_camera(lo, hi, rs.PRESET_VIEWS[nm], name=self.unique_name(nm), up=self.proj.get("up", "+Z"))
        c["pic"] = True                                       # a camera you add is one you want a picture of
        self.proj["cameras"].append(c)
        self.cur_cam = len(self.proj["cameras"]) - 1
        self.fill_cameras()
        self.mark()

    def cam_update(self):
        if self.proj is None or self.pl is None or not (0 <= self.cur_cam < len(self.proj["cameras"])):
            return
        o, t, u, fov = self.view_now()
        c = self.proj["cameras"][self.cur_cam]
        c.update(origin=o, target=t, up=u, fov=fov)
        self.cam_selected(self.cur_cam)
        self.mark()

    def cam_delete(self):
        if self.proj is None or not (0 <= self.cur_cam < len(self.proj["cameras"])):
            return
        if len(self.proj["cameras"]) <= 1:
            QMessageBox.information(self, "Cameras", "Keep at least one camera.")
            return
        del self.proj["cameras"][self.cur_cam]
        self.cur_cam = max(0, self.cur_cam - 1)
        self.fill_cameras()
        self.mark()

    def cam_look(self):
        if self.proj is None or self.pl is None or not (0 <= self.cur_cam < len(self.proj["cameras"])):
            return
        c = self.proj["cameras"][self.cur_cam]
        cam = self.pl.camera
        cam.position, cam.focal_point, cam.up = c["origin"], c["target"], c.get("up", [0, 0, 1])
        cam.view_angle = c["fov"]
        self.pl.reset_camera_clipping_range()
        self.pl.render()

    # ================================================================ Previs / Preview, the camera view and the video track
    def set_mode(self, mode):
        """Previs <-> Preview: the 3D view, and the one of the two ribbon buttons that is lit (each is the way back for the other)."""
        self.mode = mode
        if getattr(self, "ribbon", None) is not None:
            self.ribbon.set_mode_lit(mode)
        self.mode_lbl.setText("Previs" if mode == "previs" else "Preview")
        self.sync_tools()
        self.draw_scene()

    def fill_view_combos(self):
        """The camera lists of the view bar and of the Preview section (one source of truth: view_cam)."""
        if self.proj is None:
            return
        names = [c["name"] for c in self.proj["cameras"]]
        for cb, free in ((self.vw_cam, True), (self.pv_cam, False)):
            cb.blockSignals(True)
            cb.clear()
            if free:
                cb.addItem("Free view")
            cb.addItems(names)
            cb.blockSignals(False)
        self.sync_view_ui()

    def sync_view_ui(self):
        vc = self.view_cam
        self.vw_cam.blockSignals(True)
        self.vw_cam.setCurrentIndex(vc + 1 if vc >= 0 else 0)
        self.vw_cam.blockSignals(False)
        self.pv_cam.blockSignals(True)
        if vc >= 0:
            self.pv_cam.setCurrentIndex(vc)
        self.pv_cam.blockSignals(False)
        for rb, on in ((self.rb_env, vc < 0), (self.rb_cam, vc >= 0)):
            rb.blockSignals(True)
            rb.setChecked(on)
            rb.blockSignals(False)
        self.update_frame()

    def set_view(self, i):
        """-1: the free view; i >= 0: look through camera i (in Previs and in Preview alike)."""
        if self.proj is None or self.pl is None:
            return
        self.view_cam = i if 0 <= i < len(self.proj["cameras"]) else -1
        if self.view_cam >= 0:
            self.cur_cam = self.view_cam
            self.cam_list.blockSignals(True)
            self.cam_list.setCurrentRow(self.cur_cam)
            self.cam_list.blockSignals(False)
            self.cam_selected(self.cur_cam)
            self.apply_camera(self.proj["cameras"][self.view_cam])
        self.sync_view_ui()
        self.want_redraw("helpers")

    def apply_camera(self, c):
        """Put the 3D view where camera dict `c` is.  With the picture frame shown the field of view is matched to the frame's height."""
        pl = self.pl
        cam = pl.camera
        cam.position, cam.focal_point, cam.up = c["origin"], c["target"], c.get("up", [0, 0, 1])
        fov = float(c["fov"])
        try:
            W, H = pl.interactor.width(), pl.interactor.height()
            a = self.proj["render"]["width"] / max(1, self.proj["render"]["height"])
            h = min(H, W / a)
            if self.pv_frame.isChecked() and h > 0:
                fov = math.degrees(2 * math.atan(math.tan(math.radians(fov) / 2) * H / h))
        except Exception:  # noqa: BLE001
            pass
        cam.view_angle = max(1.0, min(170.0, fov))
        pl.reset_camera_clipping_range()
        pl.render()

    def update_frame(self):
        if self.overlay is None:
            return
        on = self.proj is not None and self.view_cam != -1 and self.pv_frame.isChecked()
        self.overlay.setVisible(on)
        if on:
            self.overlay.setGeometry(0, 0, self.overlay.parent().width(), self.overlay.parent().height())
            self.overlay.raise_()
            self.overlay.update()

    def path_list(self):
        """The cameras along the video path (cached; a few hundred samples are enough for scrubbing)."""
        if self.proj is None:
            return []
        p = self.proj
        ac = [c for c in p["cameras"] if c.get("anim")]
        if len(ac) < 2:
            return []
        key = (repr([(c["origin"], c["target"], c["fov"], c.get("up")) for c in ac]), p["anim"]["curved"], p["anim"]["ease"], p.get("up", "+Z"))
        if self._path[0] != key:
            self._path = (key, rs.path_cameras(ac, 300, curved=p["anim"]["curved"], ease=p["anim"]["ease"], up_name=p.get("up", "+Z")))
        return self._path[1]

    def has_track(self):
        return self.proj is not None and sum(1 for c in self.proj["cameras"] if c.get("anim")) >= 2

    def update_scrub_info(self):
        """Show or hide the scrub bar and refresh the time read-out."""
        if self.proj is None:
            return
        ok = self.has_track()
        self.scrub_bar.setVisible(ok)
        for w in (self.pv_play, self.pv_slider):
            w.setEnabled(ok)
        secs = float(self.proj["anim"]["seconds"])
        fps = int(self.proj["anim"]["fps"])
        t = self.scrub_t * secs
        txt = f"{t:.1f} s / {secs:.1f} s"
        self.sc_time.setText(txt)
        self.pv_time.setText(txt)
        self.sc_slider.marks = self.key_positions() if ok else []
        self.sc_slider.update()
        self.sc_frame.setText(f"frame {int(round(self.scrub_t * max(1, int(round(secs * fps)) - 1))) + 1}")
        if not ok:
            self.play_timer.stop()

    def scrub_to(self, u, from_ui=None):
        """Move the view along the video path to u (0..1) - from either slider, or from the play button."""
        self.scrub_t = max(0.0, min(1.0, u))
        for sl, tag in ((self.sc_slider, "bar"), (self.pv_slider, "panel")):
            if tag != from_ui:
                sl.blockSignals(True)
                sl.setValue(int(round(self.scrub_t * 1000)))
                sl.blockSignals(False)
        self.update_scrub_info()
        path = self.path_list()
        if path and self.pl is not None:
            c = path[int(round(self.scrub_t * (len(path) - 1)))]
            self.view_cam = -2
            self.apply_camera(c)
            self.sync_view_ui()

    def key_positions(self):
        """Where each keyframe (ticked camera, in list order) is on the track, 0..1: the point of the video path nearest to that camera."""
        path = self.path_list()
        if not path:
            return []
        ac = [c for c in self.proj["cameras"] if c.get("anim")]
        O = np.array([c["origin"] for c in path], float)
        out, last = [], 0
        for c in ac:
            d = np.linalg.norm(O[last:] - np.array(c["origin"], float), axis=1)
            last += int(np.argmin(d))
            out.append(last / max(1, len(path) - 1))
        if out:
            out[0], out[-1] = 0.0, 1.0
        return out

    def goto_key(self, i):
        ks = self.key_positions()
        if 0 <= i < len(ks):
            self.scrub_to(ks[i])

    def step_key(self, d):
        ks = self.key_positions()
        if not ks:
            return
        eps = 1e-3
        if d > 0:
            nxt = [u for u in ks if u > self.scrub_t + eps]
            self.scrub_to(nxt[0] if nxt else ks[-1])
        else:
            prv = [u for u in ks if u < self.scrub_t - eps]
            self.scrub_to(prv[-1] if prv else ks[0])

    def play_toggle(self, direction=1):
        if not self.has_track():
            return
        if self.play_timer.isActive() and direction == self.play_dir:
            self.play_timer.stop()
        else:
            self.play_dir = direction
            if direction > 0 and self.scrub_t >= 0.999:
                self.scrub_to(0.0)
            if direction < 0 and self.scrub_t <= 0.001:
                self.scrub_to(1.0)
            self.play_timer.start()
        on = self.play_timer.isActive()
        self.sc_play.setText("❚❚" if on and self.play_dir > 0 else "▶")
        self.sc_rev.setText("❚❚" if on and self.play_dir < 0 else "◀")
        self.pv_play.setText("❚❚" if on and self.play_dir > 0 else "▶")

    def play_step(self):
        secs = max(0.5, float(self.proj["anim"]["seconds"])) if self.proj else 1.0
        u = self.scrub_t + self.play_dir * self.play_timer.interval() / 1000.0 / secs
        if u >= 1.0 or u <= 0.0:
            self.scrub_to(min(1.0, max(0.0, u)))
            self.play_toggle(self.play_dir)
        else:
            self.scrub_to(u)

    def run_queue(self):
        """The next job of the queue: a render, or (mode "config") the model in another configuration, or ("done") the end of Render every configuration."""
        while self.queue:
            if self.cfg_batch is not None:                        # (the pictures of the render that just ended are counted before the next one clears them)
                self.cfg_batch["pics"] = self.cfg_batch.get("pics", 0) + len(self.results_new)
                self.results_new = []
            mode, nm = self.queue.pop(0)
            if mode == "config":
                if not self.set_config(nm, quiet=True):
                    self.queue = []
                    self.end_batch()
                    return
                self.cfg_prefix = nm or ""
                continue
            if mode == "done":
                n = (self.cfg_batch or {}).get("pics", 0)
                self.end_batch()
                self.statusBar().showMessage(f"Done: {n} picture{'s' if n != 1 else ''}, one for each configuration, saved in {self.run_folder}")
                return
            self.start_render(mode, nm)
            if not self.busy:                                 # it did not start (a message said why)
                self.queue = []
                self.end_batch()
            return

    def end_batch(self):
        """Render every configuration is over (or stopped): the model goes back to the configuration it was in, and the pictures' names lose the configuration."""
        b, self.cfg_batch, self.cfg_prefix = self.cfg_batch, None, ""
        if b is not None:
            self.set_config(b["orig"], quiet=True)
            self.dirty = b["dirty"]                                 # (looking at every configuration changed nothing in the project)
            self.set_title()

    def render_every_config(self):
        """One picture from the selected camera for each configuration of the model: <name>_<configuration>_<camera>."""
        if self.proj is None or self.busy or len(self.cfgs) < 2:
            return
        self.pull_from_controls()
        if not (0 <= self.cur_cam < len(self.proj["cameras"])):
            QMessageBox.information(self, "Render", "Select a camera in the Cameras list first: every configuration is rendered from it.")
            return
        cur = self.proj.get("config")
        self.cfg_batch = {"orig": cur["name"] if cur and any(n == cur["name"] for _i, n in self.cfgs) else None, "dirty": self.dirty}
        jobs = []
        for _i, n in list(self.cfgs):
            jobs += [("config", n), ("selected", None)]
        self.queue = jobs + [("done", None)]
        self.results_new = []
        self.run_queue()

    def render_clicked(self):
        """The Render button: the pictures of the ticked cameras, then the video, as ticked under Render items."""
        if self.proj is None or self.busy:
            return
        self.pull_from_controls()
        pics, vid = self.o_pics.isChecked(), self.o_vid.isChecked()
        names = [c["name"] for c in self.proj["cameras"] if c.get("pic")]
        if not pics and not vid:
            QMessageBox.information(self, "Render", "Tick Pictures or Video under Render items first.")
            return
        if pics and not names:
            QMessageBox.information(self, "Render", "Tick at least one camera in the Render items list to take pictures of.")
            return
        if vid and sum(1 for c in self.proj["cameras"] if c.get("anim")) < 2:
            QMessageBox.information(self, "Video", "Tick at least two cameras (start, middle, end ...) on the Cameras page first: they are the keyframes of the video.")
            return
        jobs = ([("pictures", names)] if pics else []) + ([("video", None)] if vid else [])
        self.queue = jobs[1:]
        self.start_render(*jobs[0])
        if not self.busy:                                     # it did not start (a message said why): nothing waits for it
            self.queue = []

    # ================================================================ the 3D view
    def draw_scene(self, reset=False):
        pl = self.pl
        if pl is None or self.proj is None:
            return
        p = self.proj
        self.pending = None                                  # a whole redraw does everything a waiting one would
        self.timer.stop()
        self.sharp_hide()
        keep = None if reset else (pl.camera_position, pl.camera.view_angle)
        try:
            self.passes_off()
            pl.suppress_rendering = True                     # no half-drawn frames while the scene is rebuilt
            pl.clear()
            lo, hi = self.model_bounds()
            cen, diag = 0.5 * (lo + hi), float(np.linalg.norm(hi - lo))
            prev = self.mode == "preview"
            self.preview_scene_setup(prev, cen, diag)
            for (name, _s, _m), (v, n, f) in zip(self.bodies, self.meshes):
                if not len(f):
                    continue
                poly = pv.PolyData(v, np.hstack([np.full((len(f), 1), 3), f]).ravel())
                poly.point_data["Normals"] = n
                ap = p["appearance"][name]
                if prev:
                    pl.add_mesh(poly, color=ap["color"], smooth_shading=True, specular=0.15 + 0.7 * ap["metallic"],
                                specular_power=8 + 80 * (1 - ap["roughness"]), diffuse=0.85 - 0.45 * ap["metallic"], ambient=0.12,
                                reset_camera=False, pickable=True)      # the view turns about the model (navview): the bodies are what a pick can take
                    continue
                pl.add_mesh(poly, color=ap["color"], smooth_shading=False, pbr=False, specular=0.2 + 0.6 * ap["metallic"], specular_power=10 + 40 * (1 - ap["roughness"]),
                            reset_camera=False, pickable=True)
            up = rs.up_vector(p.get("up", "+Z"))
            if p["floor"]["on"]:
                ax = rs.UP_AXES[p.get("up", "+Z")]
                sign = 1.0 if p.get("up", "+Z")[0] == "+" else -1.0
                c = cen.copy()
                c[ax] = sign * p["floor"]["z"]
                pl.add_mesh(pv.Plane(center=c, direction=tuple(up), i_size=3.0 * diag, j_size=3.0 * diag), color=p["floor"]["color"],
                            opacity=1.0 if prev else 0.55, reset_camera=False, pickable=False, lighting=prev,
                            specular=0.3 * (1 - p["floor"].get("roughness", 0.5)) if prev else 0.0)
            sun_v = self.sun_dir() if not prev else None
            self.scene_info = dict(cen=cen, diag=diag, sun_v=sun_v, ground=self.ground_info(lo, hi))
            if keep is None:
                pl.camera_position = "iso"
                pl.reset_camera()
                self.view_cam = -1
                self.sync_view_ui()
            else:
                pl.camera_position, pl.camera.view_angle = keep
            self.draw_helpers(render=False)                  # helpers (grid, cameras, sun, spot light, handles, path) stay hidden in Preview
            pl.suppress_rendering = False
            self.passes_on()
            pl.render()
            self.px_schedule()
        except Exception as ex:
            pl.suppress_rendering = False
            self.statusBar().showMessage(f"(3D view: {ex})")

    def ground_info(self, lo, hi):
        """(the up axis 0-2, +1 or -1 for which way it points, the height of the ground along it): the floor when there is one, else the bottom of the model."""
        up = self.proj.get("up", "+Z")
        ax = rs.UP_AXES[up]
        sign = 1.0 if up[0] == "+" else -1.0
        level = sign * float(self.proj["floor"]["z"]) if self.proj["floor"]["on"] else float(lo[ax] if sign > 0 else hi[ax])
        return ax, sign, level

    # ================================================================ the helpers of the Previs view, and moving cameras and lights with the mouse (VIS-5)
    MOVABLE = ("cam", "tgt", "spot", "spt")                  # what the move handles can take; the sun's place comes from the date, time and place

    def say(self, msg):
        self.statusBar().showMessage(str(msg)[:300])

    def make_move_tools(self, w):
        """The layer the handles are drawn on, the mouse hook, the hints and axis gizmo, and the Move and Target lock switches in the corner of the view."""
        self.top = vm.TopLayer(self.pl)
        self.ed = vm.ViewEd(self.pl)
        self.mover = vm.MoveHook(self.pl, self)               # before the switches below, so that a click on them is not taken for a click in the view
        self.view_overlay = ViewOverlay(w, self)
        self.view_overlay.setGeometry(0, 0, w.width(), w.height())
        self.view_overlay.show()
        css = ("QPushButton { background:#ffffff; color:#2d3a52; border:1px solid #c3ccd9; border-radius:11px; padding:3px 14px; font-size:12px; }"
               "QPushButton:hover { border-color:#0e7f86; } QPushButton:checked { background:#0e7f86; color:white; border-color:#0e7f86; }"
               "QPushButton:disabled { color:#9aa6b8; background:#f3f5f8; }")
        self.tool_move = QPushButton("Move", w)
        self.tool_move.setToolTip("Drag cameras and the spot light in the view: grab the arrows, the squares or the circle of the handles, or the camera itself.  Hold X, Y or Z while "
                                  "dragging to lock the move to that axis; Esc puts it back.  Off: the view cannot move anything.")
        self.tool_lock = QPushButton("Target lock", w)
        self.tool_lock.setToolTip("A camera with a target lock stays aimed at its target when you move it (it swings round the target).  Without it, the camera and its aim "
                                  "move together.  This is the setting of the selected camera.")
        for b in (self.tool_move, self.tool_lock):
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(css)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.adjustSize()
        self.tool_move.setChecked(True)
        self.tool_move.move(10, 8)
        self.tool_lock.move(self.tool_move.x() + self.tool_move.width() + 6, 8)
        self.tool_move.toggled.connect(self.move_toggled)
        self.tool_lock.toggled.connect(self.lock_toggled)
        self.pl.camera.AddObserver("ModifiedEvent", self.view_changed)

    def cur_camera(self):
        p = self.proj
        return p["cameras"][self.cur_cam] if p is not None and 0 <= self.cur_cam < len(p["cameras"]) else None

    def sync_tools(self):
        """The switches and the overlay follow the mode (they are only there in Previs) and the selected camera's target lock."""
        if getattr(self, "tool_move", None) is None:
            return
        prev = self.mode == "preview"
        c = self.cur_camera()
        on = bool(c.get("lock", True)) if c is not None else True
        self.tool_move.setVisible(not prev)
        self.tool_lock.setVisible(not prev)
        self.view_overlay.setVisible(not prev)
        self.tool_lock.setEnabled(c is not None and self.sel[0] in ("cam", "tgt"))
        for wdg in (self.tool_lock, getattr(self, "cam_lock", None)):
            if wdg is not None:
                wdg.blockSignals(True)
                wdg.setChecked(on)
                wdg.blockSignals(False)
        self.view_overlay.update()

    def move_toggled(self, on):
        self.move_on = bool(on)
        self.hot, self.axis_note = None, None
        self.draw_helpers()

    def lock_toggled(self, on):
        """The selected camera's target lock: on, it swings round its target when moved; off, camera and aim move together."""
        c = self.cur_camera()
        if c is None or getattr(self, "loading", False):
            return
        c["lock"] = bool(on)
        if not on and self.sel[0] == "tgt":
            self.sel = ("cam", self.cur_cam)
        self.sync_tools()
        self.mark("helpers")

    def hint_text(self):
        k = self.sel[0]
        if not self.move_on:
            return "Move is off  ·  cameras and lights stay where they are"
        c = self.cur_camera()
        what = {"cam": "Drag the camera  ·  " + ("the target stays where it is" if c is None or c.get("lock", True) else "it keeps looking the same way"),
                "tgt": "Drag the target  ·  the camera turns to follow it",
                "spot": "Drag the spot light  ·  it keeps aiming at its target",
                "spt": "Drag the aim point  ·  the spot light turns to follow it",
                "sun": "The sun's place comes from the date, time and place on the Sun and sky page"}.get(k, "")
        return what if k == "sun" else what + "   ·   hold X, Y or Z to lock the drag to that axis"

    def view_changed(self, *_a):
        """The view turned or zoomed: the round parts of the helpers face the viewer, so they are drawn again (a moment later, not at every step of the turn)."""
        try:
            pos, foc, up = self.pl.camera_position
            key = tuple(np.round(np.array([*pos, *foc, *up, self.pl.camera.view_angle], float), 6))
        except Exception:  # noqa: BLE001
            return
        if key == self._view_key:
            return
        self._view_key = key
        if self.px_busy:                                     # the sharp picture itself is being made
            return
        self.sharp_hide()
        self.px_schedule()
        if getattr(self, "view_overlay", None) is not None:
            self.view_overlay.update()
        self.helper_timer.start()

    def refresh_helpers(self):
        if self.pl is not None and self.proj is not None:
            self.draw_helpers()

    def sel_pos(self):
        """Where the selected thing is (the handles sit there), or None when it cannot be moved with them."""
        p, k = self.proj, self.sel[0]
        if p is None or k not in self.MOVABLE:
            return None
        if k in ("cam", "tgt"):
            i = self.sel[1]
            if not 0 <= i < len(p["cameras"]) or i == self.view_cam:
                return None
            c = p["cameras"][i]
            if k == "tgt" and not c.get("lock", True):
                return None
            return np.array(c["origin" if k == "cam" else "target"], float)
        if not p["spot"]["on"]:
            return None
        return np.array(p["spot"]["pos" if k == "spot" else "target"], float)

    def move_active(self):
        """Can the mouse move things now?  In Previs, with Move on, in the free view (not while looking through a camera or along the video path)."""
        return self.move_on and self.mode == "previs" and self.proj is not None and self.view_cam == -1 and self.scene_info is not None and self.pl is not None

    def handles_pos(self):
        return self.sel_pos() if self.move_active() else None

    def helper_keys(self):
        """The groups the helpers are drawn in, in drawing order: "grid", "cam0" "cam1" ... (a camera with its target and name), "spot", "sun", "path"."""
        p, info = self.proj, self.scene_info
        if p is None or info is None or self.mode == "preview" or vg is None:
            return []
        keys = ["grid"] + [f"cam{i}" for i in range(len(p["cameras"]))]
        if p["spot"]["on"]:
            keys.append("spot")
        if info["sun_v"] is not None:
            keys.append("sun")
        if sum(1 for c in p["cameras"] if c.get("anim")) >= 2 and self.an_show.isChecked():
            keys.append("path")
        return keys

    def helper_group(self, key, cx=None):
        """([(mesh, options)], [(position, text, colour)]) of one group of helpers."""
        p, info = self.proj, self.scene_info
        if cx is None:
            ax, sign, level = info["ground"]
            up = np.zeros(3)
            up[ax] = sign
            cx = dict(cen=info["cen"], diag=info["diag"], ax=ax, sign=sign, level=level, up=up, basis=vg.Basis.of(self.pl),
                      aspect=p["render"]["width"] / max(1, p["render"]["height"]))
        diag = cx["diag"]
        items, labels = [], []
        if key == "grid":
            items += vg.grid_items(cx["cen"], diag, cx["ax"], cx["level"], cx["sign"])[0]
        elif key.startswith("cam"):
            i = int(key[3:])
            c = p["cameras"][i]
            sel = self.sel[0] in ("cam", "tgt") and self.sel[1] == i
            g = vg.camera_glyph(c, cx["aspect"], diag, sel)
            if g:                                            # a camera with no direction (its position is its target) has nothing to draw
                items += g
                if c.get("lock", True):
                    items += vg.target_glyph(c["origin"], c["target"], diag, sel)
                pos, text = vg.camera_label(c, diag)
                labels.append((pos, text, vg.SEL_TEXT if sel else vg.TEXT_COL))
        elif key == "spot":
            sp = p["spot"]
            sel = self.sel[0] in ("spot", "spt")
            items += vg.spot_glyph(sp, diag, cx["basis"], sel, cx["ax"], cx["level"])
            if sel:
                items += vg.target_glyph(sp["pos"], sp["target"], diag, True)
            labels.append((np.array(sp["pos"], float) + cx["up"] * 0.11 * diag, "Spot light", vg.SEL_TEXT if sel else vg.TEXT_COL))
        elif key == "sun":
            sel = self.sel[0] == "sun"
            items += vg.sun_glyph(cx["cen"], info["sun_v"], diag, cx["basis"], cx["ax"], cx["level"], sel)
            labels.append((vg.sun_position(cx["cen"], info["sun_v"], diag) + cx["up"] * 0.12 * diag, "Sun", vg.SEL_TEXT if sel else vg.TEXT_COL))
        elif key == "path":
            ac = [c for c in p["cameras"] if c.get("anim")]
            items.append((vg.polyline(rs.path_polyline(ac, p["anim"]["curved"])), dict(color="#2f9e44", line_width=4, lighting=False)))
        return items, labels

    def helper_items(self):
        """What the helpers are made of now: ([(mesh, options)] for the scene, [(position, text, colour)] for the names).  Nothing is drawn here (the tests and the
        mock-up renderer use it as well)."""
        items, labels = [], []
        for k in self.helper_keys():
            it, lb = self.helper_group(k)
            items += it
            labels += lb
        return items, labels

    def top_items(self):
        """The move handles (and the line of a locked axis), which are drawn on the layer above the model."""
        pos = self.handles_pos()
        if pos is None or vg is None:
            return []
        basis = vg.Basis.of(self.pl)
        out = vg.handles_glyph(pos, vg.handle_size(basis, self.pl.camera.view_angle), basis, self.hot)
        if self.axis_note is not None:
            out += vg.lock_line(pos, self.axis_note[0], 1.4 * basis.dist())
        return out

    def draw_helpers(self, render=True, only=None):
        """The ground grid, the cameras with their targets, the sun, the spot light, the video path and the move handles.  Named actors, drawn in groups (helper_keys):
        again alone (not the model) when the view turns or something moves, and, with `only` (a set of group keys), only those groups - a drag redraws the one camera it
        moves, not everything."""
        pl = self.pl
        if pl is None or vg is None:
            return
        keys = self.helper_keys()
        if only is not None and set(keys) != set(self.helper_by_group):
            only = None                                          # not the same helpers as last time: all of them again
        todo = keys if only is None else [k for k in keys if k in only]
        for g in (list(self.helper_by_group) if only is None else todo):
            for nm in self.helper_by_group.pop(g, []):
                try:
                    pl.remove_actor(nm, render=False)
                except Exception:  # noqa: BLE001
                    pass
        for g in todo:
            items, labels = self.helper_group(g)
            names = []
            for k, (m, kw) in enumerate(items):
                nm = f"vh_{g}_{k}"
                pl.add_mesh(m, name=nm, reset_camera=False, pickable=False, render=False, **kw)
                names.append(nm)
            for k, (pos, text, col) in enumerate(labels):
                nm = f"vl_{g}_{k}"
                pl.add_point_labels(np.array([pos], float), [text], font_size=11, text_color=col, shape=None, show_points=False, always_visible=True, reset_camera=False,
                                    name=nm, render=False)
                names.append(nm)
            self.helper_by_group[g] = names
        self.helper_names = [nm for g in keys for nm in self.helper_by_group.get(g, [])]
        self.draw_top(render=False)
        if render:
            pl.render()

    def draw_top(self, render=True):
        if self.top is None:
            return
        self.top.set(self.top_items())
        if render:
            self.pl.render()

    # ---- what is selected
    def set_sel(self, key, show_page=True):
        """Select a camera, a target, the spot light, its aim or the sun (a click in the view): the left panel shows its page."""
        self.sel = key
        k = key[0]
        if k in ("cam", "tgt") and key[1] != self.cur_cam and 0 <= key[1] < len(self.proj["cameras"]):
            self.cam_list.blockSignals(True)
            self.cam_list.setCurrentRow(key[1])
            self.cam_list.blockSignals(False)
            self.cam_selected(key[1], redraw=False)           # the helpers are drawn here, once
            self.sel = key
        if show_page:
            self.show_step({"cam": "cameras", "tgt": "cameras", "spot": "spot", "spt": "spot", "sun": "sun"}[k])
        self.sync_tools()
        self.draw_helpers()
        self.helper_timer.stop()                              # (the step that was shown asked for the same a moment later: it is drawn)

    def pick_groups(self):
        """What a click can take hold of: [(key, line segments, round parts)] of every camera, target, the spot light and the sun."""
        p, info = self.proj, self.scene_info
        diag = info["diag"]
        b = vg.Basis.of(self.pl)
        aspect = p["render"]["width"] / max(1, p["render"]["height"])
        groups = []
        for i, c in enumerate(p["cameras"]):
            segs = vg.camera_segments(c, aspect, diag)
            if not segs or i == self.view_cam:
                continue
            groups.append((("cam", i), segs, []))
            if c.get("lock", True):
                groups.append((("tgt", i), vg.target_segments(c["target"], diag), []))
        sp = p["spot"]
        if sp["on"]:
            groups.append((("spot",), vg.spot_segments(sp, diag), [(np.array(sp["pos"], float), vg.spot_icon_radius(diag), b.rt)]))
            if self.sel[0] in ("spot", "spt"):
                groups.append((("spt",), vg.target_segments(sp["target"], diag), []))
        if info["sun_v"] is not None:
            groups.append((("sun",), [], [(vg.sun_position(info["cen"], info["sun_v"], diag), 0.08 * diag, b.rt)]))
        return groups

    # ---- the mouse (vis_move.MoveHook calls these)
    def move_hover(self, x, y):
        pos = self.handles_pos()
        part = None
        if pos is not None:
            b = vg.Basis.of(self.pl)
            part = vm.hit_handles(self.ed, pos, vg.handle_size(b, self.pl.camera.view_angle), b, x, y)
        if part != self.hot:
            self.hot = part
            self.draw_top()

    def move_click(self, x, y):
        k = vm.pick_glyph(self.ed, self.pick_groups(), x, y)
        if k is not None:
            self.set_sel(k)

    def move_begin(self, x, y, axis=None):
        """A drag starts at pixel (x, y): on a part of the move handles it moves the selected thing that way, on a glyph it takes that thing (selecting it) and moves it
        freely in the view plane.  Returns the drag, or None when there is nothing to take."""
        b = vg.Basis.of(self.pl)
        key = part = None
        pos = self.handles_pos()
        if pos is not None:
            part = vm.hit_handles(self.ed, pos, vg.handle_size(b, self.pl.camera.view_angle), b, x, y)
            if part is not None:
                key = self.sel
        if key is None:
            k = vm.pick_glyph(self.ed, self.pick_groups(), x, y)
            if k is None:
                return None
            self.set_sel(k)
            if k[0] not in self.MOVABLE:
                return None
            key, part = k, "free"
            pos = self.sel_pos()
            if pos is None:
                return None
        mode0 = None if part in (None, "free") else part
        st = {"key": key, "mode0": mode0, "snap": copy.deepcopy({"cameras": self.proj["cameras"], "spot": self.proj["spot"]}),
              "grab": vm.Grab(self.ed, b.fw, pos, x, y, axis if axis is not None else mode0)}
        self.hot = part
        self.move_note(st["grab"])
        return st

    def move_note(self, g):
        """Say which axis the drag is locked to (the line and the name in the view, the status line)."""
        m = g.mode
        self.axis_note = (m, "Move along " + vg.AXIS_NAMES[m]) if isinstance(m, int) else None
        if isinstance(m, int):
            self.say("Move along " + vg.AXIS_NAMES[m])
        elif m is not None:
            self.say("Move in the plane across " + vg.AXIS_NAMES[m[1]])
        else:
            self.say("Move freely  (hold X, Y or Z to lock to an axis)")

    def move_drag(self, st, x, y, axis=None):
        g = st["grab"]
        g.set_mode(axis if axis is not None else st["mode0"], x, y)
        self.apply_move(st["key"], g.move(x, y))
        self.move_note(g)
        self.fill_move_fields()
        self.drag_keys |= self.groups_of(st["key"])
        if not self.drag_timer.isActive():                    # the picture is drawn at most about every 16 ms, and only the helper that moves
            if time.monotonic() - self.drag_last >= 0.016:
                self.drag_flush()
            else:
                self.drag_timer.start()

    def groups_of(self, key):
        """The helper groups that change when `key` (a camera, a target, the spot light or its aim) moves."""
        if key[0] in ("cam", "tgt"):
            g = {f"cam{key[1]}"}
            if 0 <= key[1] < len(self.proj["cameras"]) and self.proj["cameras"][key[1]].get("anim"):
                g.add("path")                                # a keyframe camera is a point of the video path
            return g
        return {"spot"} if key[0] in ("spot", "spt") else set()

    def drag_flush(self):
        keys, self.drag_keys = self.drag_keys, set()
        self.drag_last = time.monotonic()
        if keys:
            self.draw_helpers(only=keys)

    def apply_move(self, key, pos):
        """Put the dragged thing at pos.  A camera with a target lock turns to keep looking at its target; one without moves together with its aim."""
        p, k = self.proj, key[0]
        pos = [float(v) for v in pos]
        if k in ("cam", "tgt"):
            c = p["cameras"][key[1]]
            r0 = rs.camera_roll(c, p.get("up", "+Z"))            # a camera that is moved keeps its roll
            if k == "tgt":
                c["target"] = pos
            elif c.get("lock", True):
                c["origin"] = pos
            else:
                d = np.array(pos) - np.array(c["origin"], float)
                c["origin"] = pos
                c["target"] = [float(v) for v in np.array(c["target"], float) + d]
            if abs(r0) > 1e-6:
                rs.set_camera_roll(c, r0, p.get("up", "+Z"))
        elif k == "spot":
            p["spot"]["pos"] = pos
        elif k == "spt":
            p["spot"]["target"] = pos

    def fill_move_fields(self):
        """The position and aim boxes of the left panel follow a move (no change signals)."""
        loading = getattr(self, "loading", False)
        self.loading = True
        try:
            c = self.cur_camera()
            if c is not None:
                for w, v in zip(self.cam_o, c["origin"]):
                    w.setValue(v)
                for w, v in zip(self.cam_t, c["target"]):
                    w.setValue(v)
                self.show_roll(c)
            sp = self.proj["spot"]
            for w, v in zip(self.sp_pos, sp["pos"]):
                w.setValue(v)
            for w, v in zip(self.sp_tgt, sp["target"]):
                w.setValue(v)
        finally:
            self.loading = loading

    def move_end(self, st):
        self.drag_timer.stop()
        self.drag_keys = set()
        self.hot, self.axis_note = None, None
        self.fill_move_fields()
        self.mark("none")                                     # nothing but the helpers changed, and they are drawn here: the model is not drawn again
        self.draw_helpers()

    def move_cancel(self, st):
        """Esc during a drag: everything goes back where it was."""
        self.drag_timer.stop()
        self.drag_keys = set()
        self.proj["cameras"][:] = st["snap"]["cameras"]                  # in place: whatever holds the list or the dict keeps seeing the project's own
        self.proj["spot"].clear()
        self.proj["spot"].update(st["snap"]["spot"])
        self.hot, self.axis_note = None, None
        self.fill_move_fields()
        self.draw_helpers()
        self.say("Move cancelled.")

    def preview_scene_setup(self, prev, cen, diag):
        """Lights, sky and quality of the Preview (or the plain Previs set-up)."""
        pl, p = self.pl, self.proj
        if not prev:
            pl.set_background(vg.BG_BOTTOM, top=vg.BG_TOP)
            try:
                pl.remove_all_lights()
                pl.enable_lightkit()
            except Exception:  # noqa: BLE001
                pass
            return
        q = self.pv_qual.currentIndex()
        R = rs.rotation_to_z(p.get("up", "+Z"))
        up = np.array(rs.up_vector(p.get("up", "+Z")), float)
        el = 45.0
        sv = up * 0.7 + np.array([0.5, -0.5, 0.0])
        sun = p["sun"]
        try:
            el, az = rc.sun_position(sun["lat"], sun["lon"], sun["date"], sun["time"], sun["tz"])
            sv = R.T @ rc.sun_vector(max(el, 1.0), az, sun["north"])
        except Exception:  # noqa: BLE001
            pass
        day = max(0.0, min(1.0, (el + 4.0) / 20.0))
        top = np.array([0.30, 0.50, 0.82]) * day + np.array([0.02, 0.03, 0.08]) * (1 - day)
        hor = np.array([0.86, 0.91, 0.96]) * day + np.array([0.06, 0.07, 0.12]) * (1 - day)
        pl.set_background(tuple(hor), top=tuple(top))
        pl.remove_all_lights()
        amb = float(p.get("ambient", 0.0))
        if sun["on"] and el > 0:
            L = pv.Light(position=tuple(cen + sv * 3.0 * diag), focal_point=tuple(cen), color=(1.0, 0.96, 0.88), intensity=min(1.5, 0.9 * sun["intensity"]),
                         light_type="scene light")
            pl.add_light(L)
        sky = pv.Light(position=tuple(cen + up * 3.0 * diag), focal_point=tuple(cen), color=tuple(0.7 * hor + 0.3 * top),
                       intensity=0.35 + 0.4 * amb + 0.15 * day, light_type="scene light")
        pl.add_light(sky)
        bounce = pv.Light(position=tuple(cen - up * 3.0 * diag), focal_point=tuple(cen), color=(0.8, 0.78, 0.74), intensity=0.18, light_type="scene light")
        pl.add_light(bounce)
        pl.add_light(pv.Light(light_type="headlight", intensity=0.12))
        if p["spot"]["on"]:
            try:
                sp = p["spot"]
                pl.add_light(pv.Light(position=tuple(sp["pos"]), focal_point=tuple(sp["target"]), cone_angle=float(sp["cone"]),
                                      intensity=min(1.0, float(sp["power"]) / 500.0 + 0.25), light_type="scene light"))
            except Exception:  # noqa: BLE001
                pass

    def passes_off(self):
        """Switch the shadow / smoothing render passes off (before the scene is cleared and redrawn: they must not see half a scene)."""
        for fn in (self.pl.disable_shadows, self.pl.disable_anti_aliasing):
            try:
                fn()
            except Exception:  # noqa: BLE001
                pass

    def passes_on(self):
        if self.mode != "preview":
            return
        q = self.pv_qual.currentIndex()
        for need, fn in ((1, lambda: self.pl.enable_shadows()), (2, lambda: self.pl.enable_anti_aliasing("ssaa"))):
            if q >= need:
                try:
                    fn()
                except Exception:  # noqa: BLE001
                    pass

    # ================================================================ rendering
    def choose_folder(self):
        if self.proj is None:
            return
        start = self.proj["output"].get("folder") or (os.path.join(self.proj_path, vp.OUTPUT_DIR) if self.proj_path else self.start_dir())
        d = QFileDialog.getExistingDirectory(self, "Folder for the pictures", start)
        if d:
            self.proj["output"]["folder"] = d
            self.update_output_label()
            self.mark()

    def open_output_folder(self):
        f = (self.proj["output"].get("folder") or (os.path.join(self.proj_path, vp.OUTPUT_DIR) if self.proj_path else "")) if self.proj else ""
        if f and os.path.isdir(f):
            QDesktopServices.openUrl(QUrl.fromLocalFile(f))

    def use_project_output(self):
        if self.proj is not None:
            self.proj["output"]["folder"] = ""
            self.update_output_label()
            self.mark()

    def update_output_label(self):
        if self.proj is None:
            return
        f = self.proj["output"].get("folder")
        if f:
            self.o_folder.setText(f)
        elif self.proj_path and self.block_model:
            self.o_folder.setText(os.path.join(self.proj_path, vp.OUTPUT_DIR) + "  (the Workbench's working folder: pictures and videos are NOT kept in the project file and go when the "
                                  "Workbench closes - press Folder... to choose where to keep them, or export the block)")
        elif self.proj_path:
            self.o_folder.setText(os.path.join(self.proj_path, vp.OUTPUT_DIR) + "  (inside the project)")
        else:
            self.o_folder.setText("(inside the project: it is saved at the first render)")

    def out_folder(self):
        """The folder for pictures and videos: the one chosen, else <project>/output (the project is saved first if it was not)."""
        f = self.proj["output"].get("folder")
        if not f:
            if not self.proj_path and not self.save_project():
                return None
            f = os.path.join(self.proj_path, vp.OUTPUT_DIR)
        os.makedirs(f, exist_ok=True)
        return f

    def start_render(self, mode, names=None):
        """mode: preview | selected | all | pictures (the cameras called `names`) | video_preview | video"""
        if self.proj is None or self.busy:
            return
        if not mitsuba_ok():
            QMessageBox.warning(self, "Render", "Rendering needs the Mitsuba package, which was not found." + (
                                "\n\nIt comes with the Renderer add-on: open File > Add-ons, uninstall Renderer and install it again." if self.embedded else
                                f"\n\nInstall it with:\n    {sys.executable} -m pip install mitsuba"))
            return
        self.pull_from_controls()
        p = self.proj
        video = mode.startswith("video")
        over, prefix = None, p["output"].get("name", "")
        p_use = p
        if video:
            fmt = "mp4" if mode == "video_preview" else (self.o_vfmt.currentData() or "png")
            if fmt != "png" and importlib.util.find_spec("imageio_ffmpeg") is None:
                QMessageBox.warning(self, "Render", "Videos need the imageio-ffmpeg package, which was not found." + (
                                    "\n\nIt comes with the Renderer add-on: open File > Add-ons, uninstall Renderer and install it again." if self.embedded else
                                    f"\n\nInstall it with:\n    {sys.executable} -m pip install imageio-ffmpeg"))
                return
            ac = [c for c in p["cameras"] if c.get("anim")]
            if len(ac) < 2:
                QMessageBox.information(self, "Video", "Tick at least two cameras (start, middle, end ...) in the Cameras list first.")
                return
            a = p["anim"]
            fps = int(a["fps"])
            secs = float(a["seconds"])
            over = {}
            if mode == "video_preview":
                fps = 10
                w = 480
                h = max(64, int(round(w * p["render"]["height"] / max(1, p["render"]["width"]))))
                over = {"width": w, "height": h, "spp": 16, "denoise": False}
                folder = os.path.join(self.tmp, "videopreview")
            else:
                folder = self.out_folder()
                if not folder:
                    return
            if fmt == "mp4" and p["render"]["background"] == "transparent":
                over["background"] = "color"                       # the quick preview is an MP4, and an MP4 has no transparency
            n = max(2, int(round(secs * fps)))
            frames = rs.path_cameras(ac, n, a["curved"], a["ease"], up_name=p.get("up", "+Z"))
            p_use = dict(p)
            p_use["cameras"] = frames
        elif mode == "all":
            names = None
            folder = self.out_folder()
            if not folder:
                return
        elif mode == "pictures":
            names = [n for n in (names or []) if any(c["name"] == n for c in p["cameras"])]
            if not names:
                return
            folder = self.out_folder()
            if not folder:
                return
        else:
            if not (0 <= self.cur_cam < len(p["cameras"])):
                return
            names = [p["cameras"][self.cur_cam]["name"]]
            if mode == "preview":
                w = 480
                h = max(64, int(round(w * p["render"]["height"] / max(1, p["render"]["width"]))))
                over, folder, prefix = {"width": w, "height": h, "spp": 24, "denoise": False}, os.path.join(self.tmp, "preview"), "preview_"
            else:
                folder = self.out_folder()
                if not folder:
                    return
        if self.cfg_prefix and mode not in ("preview", "video_preview"):        # "Render every configuration": <name>_<configuration>_<camera>
            prefix = (prefix + "_" if prefix else "") + cfg_model.clean_name(self.cfg_prefix)
        sc_dir = os.path.join(self.tmp, "scene")
        sc = rs.scene_for_render(p_use, self.bodies, self.meshes, sc_dir, over)
        sc["prefix"] = (prefix + "_") if prefix and not prefix.endswith("_") else prefix
        if video:
            vname = rc.video_name((p["output"].get("name") or "render") + ("_preview" if mode == "video_preview" else "_video"), fmt)
            sc["video"] = {"frames": sc["cameras"], "fps": fps, "file": vname, "format": fmt}
            sc["cameras"] = []
        self.stop_file = os.path.join(self.tmp, "stop.flag")
        if os.path.exists(self.stop_file):
            os.remove(self.stop_file)
        sc["stop_file"] = self.stop_file
        sc_path = os.path.join(sc_dir, "scene.json")
        with open(sc_path, "w", encoding="utf-8") as fh:
            json.dump(sc, fh)
        self.run_mode, self.run_folder = mode, folder
        self.n_total = len(names) if names else (1 if video else len(p["cameras"]))
        self.n_done = 0
        self.stop_asked = False
        self.results_new = []
        self.video_file = os.path.join(folder, sc["video"]["file"]) if video else None
        self.log.clear()
        self.bar.setValue(0)
        self.set_busy(True)
        proc = QProcess(self)
        proc.setProgram(__import__("paths").python_exe())
        proc.setWorkingDirectory(HERE)
        args = ["-u", os.path.join(HERE, "render_core.py"), sc_path, folder] + ([json.dumps(names)] if names else [])
        proc.setArguments(args)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self.read_proc)
        proc.finished.connect(self.proc_finished)
        proc.errorOccurred.connect(self.proc_error)
        self.proc = proc
        self.statusBar().showMessage("Rendering...")
        proc.start()

    def read_proc(self):
        if self.proc is None:
            return
        txt = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        for line in txt.splitlines():
            if not line.strip():
                continue
            if line.startswith("PROGRESS "):
                try:
                    _w, f, eta = line.split()
                    self.bar.setValue(int(100 * float(f)))
                    e = int(float(eta))
                    self.statusBar().showMessage(f"Rendering... {100 * float(f):.0f} %   about {e // 3600}:{e % 3600 // 60:02d}:{e % 60:02d} left")
                except ValueError:
                    pass
                continue
            self.log.appendPlainText(line)
            if " saved " in line and line.startswith("["):
                path = line.split(" saved ", 1)[1].split("  (stopped")[0].strip()
                self.n_done += 1
                self.results_new.append(path)
                self.add_result(path)
            elif line.startswith("saved "):                  # a video, or a folder of pictures (the pictures say "[k/n] saved")
                path = line[len("saved "):].strip()
                self.n_done += 1
                self.bar.setValue(100)
                self.results_new.append(path)
                self.add_result(path)

    def proc_error(self, err):
        if self.proc is not None and err == QProcess.ProcessError.FailedToStart:
            self.log.appendPlainText("The renderer could not start: " + self.proc.errorString())

    def proc_finished(self, code, _status):
        self.read_proc()
        ok = code == 0 and self.n_done >= 1
        mode = self.run_mode
        self.set_busy(False)
        self.proc = None
        if ok and mode == "video_preview" and self.video_file and os.path.exists(self.video_file):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.video_file))
        what = "video" if mode.startswith("video") else "picture(s)"
        kept = not mode.endswith("preview")                # previews are only shown; nothing goes to the output folder
        self.statusBar().showMessage((f"Done: {self.n_done} {what} saved in {self.run_folder}" if kept else "The preview is ready.") if ok else
                                     ("Stopped." if self.stop_asked else "The render did not finish: the log says why."))
        if not ok and not self.stop_asked:
            self.log.appendPlainText("(the renderer stopped; if the text above does not explain it, please report it together with this log)")
            self.log_btn.setChecked(True)                    # the reason is in the log: show it
        if ok and not self.stop_asked and self.queue:        # the Render button had more to do (pictures, then the video; the next configuration): the next one starts
            QTimer.singleShot(0, self.run_queue)
        else:
            self.queue = []
            self.end_batch()

    def stop_render(self):
        if self.proc is None:
            return
        if self.stop_asked:                                   # second press: stop at once
            self.proc.kill()
            self.log.appendPlainText("Stopped at once.")
            return
        self.stop_asked = True
        try:
            open(self.stop_file, "w").close()
        except OSError:
            self.proc.kill()
            return
        self.log.appendPlainText("Stopping after the current pass (pictures keep what they have; a video keeps its frames and continues next time). "
                                 "Press Stop again to stop at once.")
        proc = self.proc
        QTimer.singleShot(90000, lambda: proc.kill() if self.proc is proc else None)

    def set_busy(self, on):
        self.busy = on
        self.run_row.setVisible(on)
        if on:
            self.bar.setValue(0)
        for b in self.run_btns + self.run_btns_extra:
            b.setEnabled(not on)
        self.b_stop.setEnabled(on)
        self.a_stop.setEnabled(on)
        for a in (self.a_prev, self.a_sel, self.a_all, self.a_vprev, self.a_video):
            a.setEnabled(not on)
        self.a_cfgs.setEnabled(not on and self.proj is not None and len(self.cfgs) > 1)

    def add_result(self, path):
        self.results.append(path)
        self.statusBar().showMessage(f"Saved {path}")
        self.show_result(path)

    def show_result(self, path):
        """The last picture (or video) in the Render section: a small copy of a picture, its name, and Open."""
        self.last_result = path
        preview = os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(os.path.abspath(self.tmp)))
        pm, big = QPixmap(), False
        if os.path.isfile(path) and path.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
            sz = QImageReader(path).size()                   # a very big picture is not read just for a thumbnail (it would need as much memory as the picture)
            big = sz.isValid() and sz.width() * sz.height() > BIG_PICTURE_MP * 1e6
            if not big:
                pm = QPixmap(path)
        if not pm.isNull():
            w = max(200, min(380, self.props_host.width() - 40))
            pm = pm.scaled(QSize(w, int(w * 0.75)), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.res_pic.setIcon(QIcon(pm))
            self.res_pic.setIconSize(pm.size())
        self.res_pic.setVisible(not pm.isNull())
        self.res_lbl.setText(("Preview (not saved)" if preview else f"<b>{os.path.basename(path)}</b>") + ("" if not pm.isNull() or preview else
                             ("<br>too big to show here: Open shows it" if big else "<br>pictures in a folder" if os.path.isdir(path) else "<br>video")))
        self.res_box.show()

    def open_result(self):
        p = getattr(self, "last_result", None)
        if p and os.path.exists(p):
            QDesktopServices.openUrl(QUrl.fromLocalFile(p))

    # ================================================================ guide
    def show_guide(self):
        import vis_guide
        dlg = QDialog(self)
        dlg.setWindowTitle("Visualize - guide")
        dlg.resize(760, 720)
        lay = QVBoxLayout(dlg)
        box = QTextBrowser()
        box.setOpenExternalLinks(True)
        box.setHtml(vis_guide.GUIDE)
        lay.addWidget(box)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        self.guide_dlg = dlg
        dlg.exec()


def make_visualize(host, path=None):
    """The tab factory of the add-on (see addon.json): `path` is a Visualize project folder.  A new tab (File > New Visualize) shows the part
    or assembly that is on screen, if there is one with a solid; otherwise it opens on the guidance page."""
    if path:
        return RenderStudio(shell=host, folder=path)
    w = RenderStudio(shell=host)
    try:
        cur = host.cur()
    except Exception:
        cur = None
    if cur is not None and (hasattr(cur, "asm") or (getattr(cur, "doc", None) is not None and hasattr(cur.doc, "features"))):
        w.candidate = cur
        try:
            if rs.bodies_from_widget(cur):
                w.src_tab = cur
                w.load_from_widget(cur)
                w.finish_open()
        except Exception:
            w.src_tab = None                                # it could not be shown: the guidance page offers the import instead
    return w


def main():
    app = QApplication(sys.argv)
    try:
        import pm_app
        pm_app.apply_theme(app)
    except Exception:
        pass
    try:
        import gpd_app
        gpd_app.install_excepthook()
    except Exception:
        pass
    w = RenderStudio(sys.argv[1] if len(sys.argv) > 1 else None)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
