"""annotator_backfill.py - the Backfill tab of the annotator window: raw Gimble recordings waiting in a saved queue, a look at each with the LiDAR dots
moved to the moment of every picture, and an export straight into the open project.

A raw recording (what the Pi recorder writes: udp.bin, frames.csv, meta.json and the pictures) has LiDAR points arriving all the time and a picture
every so often.  "Today's dots" are the points of the last fraction of a second, stacked as they are; "Backfilled dots" are the points of the second
before the picture, each moved to where it would have been measured if the rig had stood still at the picture's moment (the engine is bf_engine.py,
ported from the Gimble R&D scrubber, and is tested on simulated recordings).  Exporting writes every picture with its backfilled depth (and, if asked,
the moved LiDAR points) in the folder layout Record data writes, and the Annotator's own Import Gimble session takes it from there.

    BackfillTab    the state and the commands; the window gives each ribbon button one of its methods
    Queue panel    the saved list (bf_queue.py): a thumbnail, the name, the pictures and what the finder has done for each
    Picture        today's / backfilled / both, coloured by distance or by how old each point is, with Play and a slider
    Right panel    the wall check (the same points from above, as they are and moved), what is known about this recording, its clock
    Finder         one background thread that finds each recording's settings (camera delay, IMU mounting, turning point, speed) from the recording
                   itself (bf_auto.py); a value it cannot find with confidence is left as it was, and the report says so
    Export         one background job, one recording after another: the pictures are written to a temporary folder and imported into the project

Nothing is set by hand here: there is no settings page.  The settings come from the finder, from the rig's last recording, or are the defaults.
"""
import os
import shutil
import tempfile
import threading
import time

import cv2
import numpy as np
from PyQt6.QtCore import QObject, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QImage, QKeySequence, QPainter, QPixmap, QShortcut
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QGroupBox, QHBoxLayout, QLabel,
                             QListWidget, QListWidgetItem, QMenu, QPlainTextEdit, QPushButton, QSlider, QSplitter, QToolButton, QVBoxLayout, QWidget)

import annotator_ribbon as rib
import bf_auto
import bf_draw as draw
import bf_engine as eng
import bf_export
import bf_queue as bq
import bf_session as ses
import qtk

SPEEDS = (0.1, 0.25, 0.5, 1.0, 2.0, 4.0)       # playback speed as a multiple of real time
PLAY_TICK_MS = 15
REACHES = (2.0, 4.0, 6.0, 10.0)                # how far the wall check looks (m)
BANDS = (0.25, 0.5, 1.0)                       # how thick a slice of height it counts (m)
MODES = (("today", "Today's dots"), ("backfilled", "Backfilled dots"), ("both", "Both"))
COLOURS = (("distance", "distance"), ("age", "age (red = newest)"))
CLOCKS = (("auto", "automatic", "Use the L2's own time stamps when they are good, otherwise the times the packets arrived (smoothed)."),
          ("sensor", "L2 time stamps", "Time the points by the stamps the L2 puts in its packets, lined up with the Pi's clock."),
          ("arrival", "arrival times", "Time the points by when their packets reached the Pi (smoothed). For an L2 whose stamps are no good."))
CLOCK_NAME = {k: t for k, t, _tip in CLOCKS}
# the chips of the queue: (text, text colour, fill, edge)
CHIPS = {bq.FOUND: ("Settings found", "#2a62d4", "#cfe3fb", "#6aa0e0"),
         bq.FINDING: ("Finding settings...", "#5f6b7a", "#ffffff", "#8793ad"),
         bq.WAITING: ("Settings not found yet", "#5f6b7a", "#ffffff", "#8793ad"),
         bq.FAILED: ("Settings not found", "#d6453d", "#ffffff", "#d6453d"),
         "missing": ("Folder not found", "#d6453d", "#ffffff", "#d6453d")}
MUTED = "color:#5f6b7a;"
SMALL = "color:#5f6b7a; font-size:11px;"
FOLDER_QUESTION = "Pick a recording, or a folder with recordings in it (the Gimble's recordings folder)"


def qimage(bgr):
    rgb = np.ascontiguousarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


def fmt_duration(seconds):
    s = int(round(seconds))
    return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"


def fmt_bytes(n):
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


def free_bytes(path):
    p = path
    while p and not os.path.exists(p):
        up = os.path.dirname(p)
        if up == p:
            break
        p = up
    try:
        return shutil.disk_usage(p or ".").free
    except OSError:
        return None


def estimate_export_bytes(rec, ks, p, keep_lidar):
    """About how much room writing these pictures takes: the picture itself, its depth picture and, when asked, the moved LiDAR points (16 bytes a
    point, compressed to about 0.7).  A guess on the high side, to refuse a job that would fill the drive, not to promise a size."""
    w, h = rec.size
    try:
        img = os.path.getsize(rec.image_path(ks[0])) if len(ks) else 0
    except OSError:
        img = 0
    rate = rec.report["lidar_points"] / max(rec.report["seconds"], 1e-6)
    lidar = int(rate * (p.back + p.fwd) * 16 * 0.7) if keep_lidar else 0
    return int(len(ks) * (img + w * h * 2 * 0.1 + lidar) * 1.15)


# ---------------------------------------------------------------------------------------------------------------------------
# Recordings in memory
# ---------------------------------------------------------------------------------------------------------------------------

class Loaded:
    """One recording read into memory, with its engine, its moving pictures and the time of each picture from the first."""

    def __init__(self, rec, clock):
        self.rec, self.clock = rec, clock
        self._derive()

    def _derive(self):
        rec = self.rec
        self.bf = eng.Backfiller(rec)
        self.moving = eng.pick_moving_photos(rec, 4)
        self.t_rel = np.maximum.accumulate(np.asarray(rec.f_t, float) - float(rec.f_t[0])) if rec.n_photos() else np.zeros(0)

    def clock_problem(self, mode):
        """Why this recording cannot be read by `mode`, or "" when it can.  Changes nothing, so it is safe to ask while the finder is using the recording."""
        if mode != "sensor":
            return ""
        ok_p, why = ses.stamps_usable(self.rec.pk_stamp, self.rec.pk_recv)
        return "" if ok_p else "cannot use the L2's time stamps: " + why

    def set_clock(self, mode):
        self.rec.set_clock(mode)             # (raises ValueError, before anything is changed, when the L2's stamps cannot be used)
        self.clock = mode
        self._derive()


class Store:
    """The recordings that are in memory: the one on screen and the one the finder is working on, so a long recording is read once, not twice.
    get() may be called from any thread; one recording is read at a time."""

    def __init__(self):
        self._meta = threading.Lock()
        self._load = threading.Lock()
        self._d = {}
        self._held = {}

    def get(self, path, clock="auto", progress=None):
        key = bq._key(path)
        with self._meta:
            L = self._d.get(key)
        if L is None:
            with self._load:
                with self._meta:
                    L = self._d.get(key)
                if L is None:
                    L = Loaded(ses.Recording.load(path, clock=clock, progress=progress), clock)
                    with self._meta:
                        self._d[key] = L
        if L.clock != clock:
            L.set_clock(clock)
        return L

    def hold(self, role, path):
        """`role` ("view", "find") is now using `path` (None: nothing); a recording nobody holds is let go."""
        with self._meta:
            self._held[role] = None if path is None else bq._key(path)
            keep = set(self._held.values())
            for k in [k for k in self._d if k not in keep]:
                del self._d[k]

    def clear(self):
        with self._meta:
            self._held.clear()
            self._d.clear()


class Finder:
    """The background thread that finds each queued recording's settings, one recording at a time, in the order they were asked for."""

    def __init__(self, tab):
        self.tab = tab
        self._cv = threading.Condition()
        self._jobs = []
        self._cur = None                    # (path, cancel event) of the job running
        self._paused = False
        self._closed = False
        self._thread = None

    def submit(self, path):
        with self._cv:
            if self._closed or self._has(path):
                return False
            self._jobs.append(path)
            if self._thread is None:
                self._thread = threading.Thread(target=self._loop, daemon=True)
                self._thread.start()
            self._cv.notify_all()
            return True

    def _has(self, path):
        """On the list, or running and not told to stop (one that was cancelled is only finishing its step and may be asked for again)."""
        k = bq._key(path)
        return any(bq._key(p) == k for p in self._jobs) or (self._cur is not None and bq._key(self._cur[0]) == k and not self._cur[1].is_set())

    def has(self, path):
        with self._cv:
            return self._has(path)

    def running(self):
        with self._cv:
            return None if self._cur is None else self._cur[0]

    def count(self):
        with self._cv:
            return len(self._jobs) + (1 if self._cur is not None else 0)

    def cancel(self, path):
        """Takes `path` off the list; if it is the one running it stops after its present step and its answer is thrown away."""
        k = bq._key(path)
        with self._cv:
            self._jobs = [p for p in self._jobs if bq._key(p) != k]
            if self._cur is not None and bq._key(self._cur[0]) == k:
                self._cur[1].set()

    def pause(self, on):
        with self._cv:
            self._paused = bool(on)
            self._cv.notify_all()

    def close(self):
        with self._cv:
            self._closed = True
            self._jobs = []
            if self._cur is not None:
                self._cur[1].set()
            self._cv.notify_all()

    def _loop(self):
        while True:
            with self._cv:
                while not self._closed and (self._paused or not self._jobs):
                    if not self._jobs and not self._paused:
                        self._thread = None
                        return
                    self._cv.wait(0.3)
                if self._closed:
                    self._thread = None
                    return
                path = self._jobs.pop(0)
                ev = threading.Event()
                self._cur = (path, ev)
            try:
                self._work(path, ev)
            finally:
                with self._cv:
                    self._cur = None

    def _work(self, path, ev):
        tab = self.tab
        tab._post(lambda: tab._finder_started(path))
        last = [0.0]

        def prog(a, b, text):
            now = time.monotonic()
            if now - last[0] < 0.4:
                return
            last[0] = now
            tab._post(lambda: tab._finder_progress(path, a / max(b, 1), text))
        try:
            item = tab.queue.get(path)
            if item is None:
                return
            clock = item["clock"]
            base = tab.queue.params_for(path)
            L = tab.store.get(path, clock, progress=lambda a, b, t: prog(0, 1000, f"Reading the recording: {t.lower()}"))
            tab.store.hold("find", path)
            res = bf_auto.auto_setup(L.bf, base, photos=L.moving or None, progress=prog, cancelled=lambda: ev.is_set() or self._closed)
            tab._post(lambda: tab._finder_done(path, ev, res, None))
        except bf_auto.Cancelled:
            tab._post(lambda: tab._finder_done(path, ev, None, "cancelled"))
        except Exception as e:      # noqa: BLE001  (a recording that cannot be read says so; it must not close the program)
            msg = f"{type(e).__name__}: {e}"
            tab._post(lambda: tab._finder_done(path, ev, None, msg))
        finally:
            tab.store.hold("find", None)


# ---------------------------------------------------------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------------------------------------------------------

def chip_style(kind):
    text, fg, bg, edge = CHIPS[kind]
    return text, f"QLabel{{color:{fg}; background:{bg}; border:1px solid {edge}; border-radius:9px; padding:1px 8px; font-size:11px;}}"


class QueueRow(QWidget):
    """One recording in the queue: its thumbnail, name, the pictures and length, and the chip that says what the finder has done."""

    def __init__(self, item, thumb):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 4, 6, 4)
        lay.setSpacing(8)
        self.thumb = QLabel()
        self.thumb.setFixedSize(66, 50)
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb.setStyleSheet("QLabel{background:#cbd3e0;}")
        if thumb is not None:
            self.thumb.setPixmap(QPixmap.fromImage(thumb).scaled(self.thumb.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        lay.addWidget(self.thumb)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.name = QLabel(item["name"])
        self.name.setStyleSheet("font-weight:600;")
        self.name.setToolTip(item["path"])
        self.sub = QLabel(f"{item['pictures']} pictures" + (f", {fmt_duration(item['seconds'])}" if item["seconds"] else ""))
        self.sub.setStyleSheet(SMALL)
        col.addStretch(1)
        col.addWidget(self.name)
        col.addWidget(self.sub)
        col.addStretch(1)
        lay.addLayout(col, 1)
        self.chip = QLabel()
        self.chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignVCenter)
        self.kind = None

    def set_chip(self, kind, text=None, tip=""):
        self.kind = kind
        t, qss = chip_style(kind)
        self.chip.setText(text or t)
        self.chip.setStyleSheet(qss)
        self.chip.setToolTip(tip)


class QueueList(QListWidget):
    """The queue's list; folders dropped on it (from the file manager) are added."""

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.setAcceptDrops(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setStyleSheet("QListWidget::item:selected{background:#cfe3fb; color:#10204d;} QListWidget::item{border-bottom:1px solid #cbd3e0;}")

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            e.acceptProposedAction()
            self.tab.add_recordings(paths, ask=False)


class PictureView(QWidget):
    """The picture (or a sentence in its place), scaled to fit; the keys of the tab work while it has the focus."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 270)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.qimg = None
        self.message = "Add a recording to the queue, then pick it in the list."

    def set_image(self, qimg):
        self.qimg, self.message = qimg, ""
        self.update()

    def set_message(self, text):
        self.qimg, self.message = None, text
        self.update()

    def size_hint_for_render(self):
        return max(self.width(), 1), max(self.height(), 1)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(Qt.GlobalColor.black))
        if self.qimg is not None:
            sc = self.qimg.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            p.drawImage((self.width() - sc.width()) // 2, (self.height() - sc.height()) // 2, sc)
        else:
            p.setPen(QColor(Qt.GlobalColor.lightGray))
            p.drawText(self.rect().adjusted(24, 24, -24, -24), int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap), self.message)
        p.end()


def pick_recordings_dialog(parent, found, already):
    """Several recordings were found in the folder: which of them? Returns the chosen paths (all ticked to start with), or None."""
    dlg = QDialog(parent)
    dlg.setWindowTitle("Add recordings")
    lay = QVBoxLayout(dlg)
    lay.addWidget(QLabel(f"{len(found)} recordings were found in that folder. Which of them go in the queue?"))
    lst = QListWidget()
    for p in found:
        info = bq.peek_recording(p)
        it = QListWidgetItem(os.path.basename(p) + (f"   ({info['pictures']} pictures, {fmt_duration(info['seconds'])})" if info else ""))
        it.setData(Qt.ItemDataRole.UserRole, p)
        left_out = any(bq._key(a) == bq._key(p) for a in already)
        it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        it.setCheckState(Qt.CheckState.Unchecked if left_out else Qt.CheckState.Checked)
        if left_out:
            it.setText(it.text() + "   - already in the queue")
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEnabled)
        lst.addItem(it)
    lay.addWidget(lst, 1)
    row = QHBoxLayout()
    for text, state in (("Select all", Qt.CheckState.Checked), ("Select none", Qt.CheckState.Unchecked)):
        b = QPushButton(text)
        b.clicked.connect(lambda _c=False, s=state: [lst.item(i).setCheckState(s) for i in range(lst.count()) if lst.item(i).flags() & Qt.ItemFlag.ItemIsEnabled])
        row.addWidget(b)
    row.addStretch(1)
    lay.addLayout(row)
    bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    dlg.resize(520, 420)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return None
    return [lst.item(i).data(Qt.ItemDataRole.UserRole) for i in range(lst.count()) if lst.item(i).checkState() == Qt.CheckState.Checked]


# ---------------------------------------------------------------------------------------------------------------------------
# The tab
# ---------------------------------------------------------------------------------------------------------------------------

class BackfillTab(QObject):
    def __init__(self, win, queue_path=None):
        super().__init__(win)
        self.win = win
        self.queue = bq.Queue(queue_path or self.default_queue_path())
        self.store = Store()
        self.finder = Finder(self)
        self.current_path = None
        self.loaded = None               # the Loaded of the recording on screen
        self.params = eng.Params()
        self.cur = 0
        self.exporting = False
        self._export_stop = threading.Event()
        self._token = 0                  # which load is the wanted one (a slower, older one is thrown away)
        self._rows = {}                  # path -> QueueRow
        self._thumbs = {}                # path -> QImage
        self._progress = {}              # path -> (fraction, text) of the finder while it runs
        self._pending = self._rendering = False
        self._range_prev = None
        self._img_cache = {}
        self._play_k = 0
        self._play_t0 = self._play_w0 = 0.0
        self._clock = time.monotonic
        self._problem_said = False
        self._status = ""
        self.last = {}
        o = self.queue.options
        self.mode = o["mode"] if o["mode"] in dict(MODES) else "backfilled"
        self.colour = o["colour"] if o["colour"] in dict(COLOURS) else "distance"
        self._build()
        self.play_timer = QTimer(self)
        self.play_timer.setInterval(PLAY_TICK_MS)
        self.play_timer.timeout.connect(self._play_tick)
        self.refresh()

    @staticmethod
    def default_queue_path():
        import annotator_window as aw       # (the settings folder is the window module's: <user folder>/Annotator)
        return os.path.join(os.path.dirname(aw.models_dir()), bq.FILE_NAME)

    # ------------------------------------------------------------------ building the screen
    def _build(self):
        self.page = QSplitter()
        self.page.setContentsMargins(4, 4, 4, 4)
        self.page.setChildrenCollapsible(False)
        # left: the queue
        left = QGroupBox("Queue")
        self.queue_box = left
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 4, 0, 0)
        self.list = QueueList(self)
        self.list.currentRowChanged.connect(self._row_changed)
        lv.addWidget(self.list, 1)
        self.empty_note = QLabel("The queue is empty.\n\nAdd recordings with the button above, or drop their folders here.")
        self.empty_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_note.setStyleSheet(MUTED)
        self.empty_note.setWordWrap(True)
        lv.addWidget(self.empty_note)
        foot = QLabel("Saved on this computer. Exporting a recording takes it off this list. The original recording folder is never changed.")
        foot.setWordWrap(True)
        foot.setStyleSheet(SMALL)
        foot.setContentsMargins(8, 4, 8, 6)
        lv.addWidget(foot)
        self.page.addWidget(left)
        # middle: the picture
        mid = QWidget()
        mv = QVBoxLayout(mid)
        mv.setContentsMargins(6, 0, 6, 0)
        top = QHBoxLayout()
        self.mode_btns = {}
        for key, text in MODES:
            b = QPushButton(text)
            b.setCheckable(True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _c=False, k=key: self.set_mode(k))
            self.mode_btns[key] = b
            top.addWidget(b)
        top.addSpacing(14)
        top.addWidget(QLabel("Colour by"))
        self.colour_btns = {}
        for key, text in COLOURS:
            b = QPushButton(text)
            b.setCheckable(True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _c=False, k=key: self.set_colour(k))
            self.colour_btns[key] = b
            top.addWidget(b)
        top.addStretch(1)
        mv.addLayout(top)
        self.pic = PictureView()
        mv.addWidget(self.pic, 1)
        bot = QHBoxLayout()
        self.play_btn = QPushButton("Play")
        self.play_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_btn.clicked.connect(self.toggle_play)
        bot.addWidget(self.play_btn)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.slider.valueChanged.connect(self._slider_moved)
        bot.addWidget(self.slider, 1)
        self.speed = QComboBox()
        self.speed.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.speed.addItems([f"{s:g}x" for s in SPEEDS])
        self.speed.setToolTip("How fast Play goes, as a multiple of real time ([ and ] change it).")
        self.speed.setCurrentIndex(SPEEDS.index(self.queue.options["speed"]) if self.queue.options["speed"] in SPEEDS else 3)
        self.speed.currentIndexChanged.connect(self._speed_changed)
        bot.addWidget(self.speed)
        self.count_lbl = QLabel("")
        self.count_lbl.setMinimumWidth(110)
        self.count_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bot.addWidget(self.count_lbl)
        mv.addLayout(bot)
        self.page.addWidget(mid)
        # right: the wall check and what is known about the recording
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        wall = QGroupBox("Wall check (seen from above)")
        wv = QVBoxLayout(wall)
        pair = QHBoxLayout()
        self.wall_raw, self.wall_cor = QLabel(), QLabel()
        for lab, cap in ((self.wall_raw, "as they are"), (self.wall_cor, "moved to the picture's moment")):
            col = QVBoxLayout()
            lab.setFixedSize(150, 150)
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lab.setStyleSheet("QLabel{background:#10204d;}")
            col.addWidget(lab)
            c = QLabel(cap)
            c.setAlignment(Qt.AlignmentFlag.AlignCenter)
            c.setWordWrap(True)
            c.setStyleSheet(SMALL)
            col.addWidget(c)
            pair.addLayout(col)
        wv.addLayout(pair)
        self.sharp_lbl = QLabel("")
        self.sharp_lbl.setWordWrap(True)
        self.sharp_lbl.setStyleSheet(SMALL)
        wv.addWidget(self.sharp_lbl)
        opts = QHBoxLayout()
        opts.addWidget(QLabel("Show up to"))
        self.reach = QComboBox()
        self.reach.addItems([f"{r:g} m" for r in REACHES])
        self.reach.setCurrentIndex(REACHES.index(self.queue.options["reach_m"]) if self.queue.options["reach_m"] in REACHES else 0)
        self.reach.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.reach.setToolTip("How far from the camera the wall check looks.")
        self.reach.currentIndexChanged.connect(self._wall_changed)
        opts.addWidget(self.reach)
        opts.addSpacing(8)
        opts.addWidget(QLabel("height band"))
        self.band = QComboBox()
        self.band.addItems([f"{b:g} m" for b in BANDS])
        self.band.setCurrentIndex(BANDS.index(self.queue.options["band_m"]) if self.queue.options["band_m"] in BANDS else 1)
        self.band.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.band.setToolTip("How thick a slice of height, around the camera's, the wall check counts. A wall seen from above should be a thin line.")
        self.band.currentIndexChanged.connect(self._wall_changed)
        opts.addWidget(self.band)
        opts.addStretch(1)
        wv.addLayout(opts)
        rv.addWidget(wall)
        this = QGroupBox("This recording")
        tv = QVBoxLayout(this)
        self.info = QPlainTextEdit()
        self.info.setReadOnly(True)
        self.info.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.info.setFrameShape(QFrame.Shape.NoFrame)
        tv.addWidget(self.info, 1)
        line = QHBoxLayout()
        self.state_chip = QLabel()
        line.addWidget(self.state_chip, 0, Qt.AlignmentFlag.AlignTop)
        self.found_lbl = QLabel("")
        self.found_lbl.setWordWrap(True)
        self.found_lbl.setStyleSheet(MUTED)
        line.addWidget(self.found_lbl, 1)
        tv.addLayout(line)
        self.clock_menu = QMenu(self.page)
        self.clock_btn = QToolButton()
        self.clock_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.clock_btn.setMenu(self.clock_menu)
        self.clock_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clock_btn.setToolTip("Which clock the points are timed by. Leave it on automatic unless the recording's report says the L2's time stamps are no good.")
        self.clock_actions = {}
        for key, text, tip in CLOCKS:
            a = self.clock_menu.addAction(text[0].upper() + text[1:])
            a.setToolTip(tip)
            a.setCheckable(True)
            a.triggered.connect(lambda _c=False, k=key: self.set_clock(k))
            self.clock_actions[key] = a
        cl = QHBoxLayout()
        cl.addWidget(self.clock_btn)
        cl.addStretch(1)
        tv.addLayout(cl)
        rv.addWidget(this, 1)
        self.page.addWidget(right)
        self.page.setStretchFactor(1, 1)
        self.page.setSizes([320, 700, 340])
        for key, fn in (("Left", lambda: self.step(-1)), ("Right", lambda: self.step(1)), ("Home", lambda: self.step("home")), ("End", lambda: self.step("end")),
                        ("Space", self.toggle_play), ("[", lambda: self.change_speed(-1)), ("]", lambda: self.change_speed(1))):
            sc = QShortcut(QKeySequence(key), self.page)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        self._sync_choice_buttons()

    # ------------------------------------------------------------------ the ribbon page
    def ribbon_items(self):
        B = rib.button
        self.ck_auto = QCheckBox("Find the settings when a recording is added")
        self.ck_auto.setChecked(bool(self.queue.options["auto_find"]))
        self.ck_auto.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.ck_auto.setToolTip("The camera delay, the IMU's mounting, the turning point and the speed are looked for in the recording itself, in the background. "
                                "What it cannot find with confidence it leaves as it was, and says so.")
        self.ck_auto.toggled.connect(self._auto_toggled)
        self.ck_lidar = QCheckBox("Keep the LiDAR points too")
        self.ck_lidar.setChecked(bool(self.queue.options["keep_lidar"]))
        self.ck_lidar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.ck_lidar.setToolTip("Also write each picture's moved LiDAR points (a few hundred kB to a few MB a picture). Without them the project gets the pictures "
                                 "and their depth images, which is all the Annotator's distance pick and the Trainer's distance training use.")
        self.ck_lidar.toggled.connect(lambda on: self.queue.set_option("keep_lidar", bool(on)))
        return [B("bf_add", "ann_bf_add", "Add\nrecordings…", "Put recordings in the queue: pick one, or a folder with several in it.", self.add_recordings),
                B("bf_remove", "ann_bf_remove", "Remove from\nqueue", "Take the selected recording off the list. Its folder is not touched.", self.remove_selected),
                "|",
                B("bf_export", "ann_bf_export", "Export\nthis one", "Write every picture of the selected recording, with its backfilled depth, into the open project. It leaves the queue.",
                  self.export_selected, bold=True),
                B("bf_export_all", "ann_bf_export_all", "Export all\n(0)", "Export every recording in the queue, one after another.", self.export_all),
                B("bf_stop", "ann_an_stop", "Stop", "Stop the export. The recording being written is dropped and stays in the queue; the ones done are in the project.", self.stop_export),
                "|",
                rib.widget("bf_find_opts", self._check_block(self.ck_auto, "Runs in the background", 250)),
                B("bf_find", "ann_bf_find", "Find\nnow", "Look for the selected recording's settings again.", self.find_now),
                "|",
                rib.widget("bf_keep", self._check_block(self.ck_lidar, "Every picture is exported. Thin them in the Annotator.", 250))]

    @staticmethod
    def _check_block(check, caption, width):
        box = QWidget()
        box.setFixedWidth(width)
        v = QVBoxLayout(box)
        v.setContentsMargins(6, 8, 6, 0)
        v.setSpacing(4)
        v.addWidget(check)
        cap = QLabel(caption)
        cap.setWordWrap(True)
        cap.setStyleSheet(SMALL)
        cap.setContentsMargins(20, 0, 0, 0)
        v.addWidget(cap)
        v.addStretch(1)
        return box

    def bind_ribbon(self, made):
        """The window made the page: its buttons (by key) are kept; the two check boxes' blocks are the tab's own."""
        self.rb = {k: v for k, v in made.items() if isinstance(v, QToolButton)}
        self.update_buttons()

    def update_buttons(self):
        rb = getattr(self, "rb", None)
        if not rb:
            return
        it = self.queue.get(self.current_path) if self.current_path else None
        there = it is not None and bq.is_recording(it["path"])
        idle = not self.exporting
        n = len(self.queue.items)
        rb["bf_remove"].setEnabled(it is not None and idle)
        rb["bf_export"].setEnabled(there and idle)
        rb["bf_export_all"].setEnabled(n > 0 and idle)
        rb["bf_export_all"].setText(f"Export all\n({n})")
        rb["bf_stop"].setEnabled(self.exporting)
        rb["bf_find"].setEnabled(there)

    def _auto_toggled(self, on):
        self.queue.set_option("auto_find", bool(on))
        if on:
            self._submit_waiting()
        self._update_status()

    # ------------------------------------------------------------------ the queue
    def activate(self):
        """The tab was brought to the front: say what is wrong with the saved queue (once), and carry on finding the settings of what is waiting."""
        if self.queue.problem and not self._problem_said:
            self._problem_said = True
            qtk.warn(self.win, "The Backfill queue", self.queue.problem)
        self.refresh()
        if self.current_path is None and self.queue.items:
            self.list.setCurrentRow(0)
        self._submit_waiting()
        self.pic.setFocus()

    def _submit_waiting(self):
        if not self.queue.options["auto_find"]:
            return
        for it in self.queue.items:
            if it["state"] == bq.WAITING and bq.is_recording(it["path"]):
                self.finder.submit(it["path"])

    def _thumb(self, path):
        if path not in self._thumbs:
            im = bq.thumbnail(path, 96)
            self._thumbs[path] = qimage(im) if im is not None else None
        return self._thumbs[path]

    def refresh(self):
        """Rebuilds the list from the queue (keeping what is selected) and brings the buttons, the counts and the status line up to date."""
        keep = self.current_path
        self.list.blockSignals(True)
        self.list.clear()
        self._rows = {}
        for it in self.queue.items:
            row = QueueRow(it, self._thumb(it["path"]) if bq.is_recording(it["path"]) else None)
            li = QListWidgetItem()
            li.setData(Qt.ItemDataRole.UserRole, it["path"])
            li.setSizeHint(QSize(100, 62))
            self.list.addItem(li)
            self.list.setItemWidget(li, row)
            self._rows[bq._key(it["path"])] = row
            self._style_row(it)
        n = len(self.queue.items)
        for i in range(n):
            if keep and bq._key(self.list.item(i).data(Qt.ItemDataRole.UserRole)) == bq._key(keep):
                self.list.setCurrentRow(i)
        self.list.blockSignals(False)
        self.queue_box.setTitle(f"Queue · {n} recording{'s' if n != 1 else ''}")
        self.empty_note.setVisible(n == 0)
        self.list.setVisible(n > 0)
        if n == 0 and keep:
            self._show_none()
        self._show_info()
        self.update_buttons()
        self._update_status()

    def _style_row(self, it):
        row = self._rows.get(bq._key(it["path"]))
        if row is None:
            return
        if not bq.is_recording(it["path"]):
            row.set_chip("missing", tip=f"There is no recording at {it['path']} now. Is the drive plugged in?")
            return
        st = it["state"]
        if st == bq.FINDING and bq._key(it["path"]) in self._progress:
            f, text = self._progress[bq._key(it["path"])]
            row.set_chip(bq.FINDING, f"Finding... {int(100 * f)} %", text)
        elif st == bq.FAILED:
            row.set_chip(st, tip=it.get("why") or "")
        elif st == bq.WAITING and self.finder.has(it["path"]):
            row.set_chip(st, "Waiting its turn...", "The settings of the recordings before it are being found first.")
        else:
            row.set_chip(st, tip=("; ".join(it["found"]["lines"]) if it.get("found") else ""))

    def _row_changed(self, i):
        if i < 0 or i >= self.list.count():
            return
        self.select(self.list.item(i).data(Qt.ItemDataRole.UserRole))

    def add_recordings(self, paths=None, ask=True):
        """Puts recordings in the queue: `paths` are recordings or folders with recordings in them (the file dialog's pick when none are given; with
        several found in one folder, the person says which).  Returns what bq.Queue.add returned, or None when nothing was asked for."""
        if paths is None:
            d = QFileDialog.getExistingDirectory(self.win, FOLDER_QUESTION, self.queue.options.get("last_dir") or "")
            if not d:
                return None
            paths = [os.path.normpath(d)]
            self.queue.set_option("last_dir", os.path.dirname(paths[0]) if bq.is_recording(paths[0]) else paths[0])
        found = []
        for p in paths:
            found += [f for f in bq.find_recordings(p) if f not in found]
        if ask and len(found) > 1 and not all(bq.is_recording(p) for p in paths):
            already = [f for f in found if self.queue.get(f) is not None]
            chosen = pick_recordings_dialog(self.win, found, already)
            if chosen is None:
                return None
            paths = chosen
        res = self.queue.add(paths)
        if res["not_recordings"]:
            names = "\n".join(os.path.basename(os.path.normpath(p)) or p for p in res["not_recordings"][:8])
            qtk.warn(self.win, "Not a recording", "These are not Gimble recordings (a recording has meta.json, frames.csv and udp.bin in it), or could not be read:\n\n" + names)
        self.refresh()
        if res["added"]:
            if self.current_path is None:
                self.list.setCurrentRow(0)
            if self.queue.options["auto_find"]:
                for p in res["added"]:
                    self.finder.submit(p)
                self._refresh_rows()
        self._update_status()
        return res

    def remove_selected(self):
        it = self.queue.get(self.current_path) if self.current_path else None
        if it is None or self.exporting:
            return False
        self.finder.cancel(it["path"])
        i = self.queue.index(it["path"])
        self.queue.remove(it["path"])
        self._forget_current()
        self.refresh()
        if self.queue.items:
            self.list.setCurrentRow(min(i, len(self.queue.items) - 1))
        return True

    def _refresh_rows(self):
        for it in self.queue.items:
            self._style_row(it)

    # ------------------------------------------------------------------ the recording on screen
    def _forget_current(self):
        self.play_timer.stop()
        self.play_btn.setText("Play")
        self._token += 1
        self.current_path, self.loaded = None, None
        self._img_cache.clear()
        self.store.hold("view", None)
        self.slider.blockSignals(True)
        self.slider.setRange(0, 0)
        self.slider.blockSignals(False)
        self.count_lbl.setText("")
        self._show_none()

    def _show_none(self):
        self.pic.set_message("Add a recording to the queue, then pick it in the list." if not self.queue.items else "Pick a recording in the list.")
        for lab in (self.wall_raw, self.wall_cor):
            lab.clear()
        self.sharp_lbl.setText("")
        self.info.setPlainText("")
        self.state_chip.hide()
        self.found_lbl.setText("")
        self.clock_btn.setText("clock: automatic")
        self.clock_btn.setEnabled(False)

    def select(self, path):
        """Shows a queue entry: the recording is read in the background (a long one takes a while) and the first moving picture comes up."""
        it = self.queue.get(path)
        if it is None:
            return
        if self.current_path is not None and bq._key(path) == bq._key(self.current_path) and (self.loaded is not None or self._loading):
            return
        self.play_timer.stop()
        self.play_btn.setText("Play")
        self._token += 1
        token = self._token
        self.current_path, self.loaded = it["path"], None
        self._img_cache.clear()
        self._range_prev = None
        self.params = self.queue.params_for(path)
        self._loading = True
        self.slider.blockSignals(True)
        self.slider.setRange(0, 0)
        self.slider.blockSignals(False)
        self.count_lbl.setText("")
        for lab in (self.wall_raw, self.wall_cor):
            lab.clear()
        self.sharp_lbl.setText("")
        self._show_info()
        self.update_buttons()
        self._update_status()
        if not bq.is_recording(it["path"]):
            self._loading = False
            self.store.hold("view", None)
            self.pic.set_message(f"There is no recording at\n{it['path']}\nnow. Is the drive it was on plugged in?")
            return
        self.pic.set_message("Reading the recording...")
        self.store.hold("view", it["path"])
        clock = it["clock"]
        last = [0.0]

        def prog(a, b, text):
            now = time.monotonic()
            if now - last[0] < 0.25:
                return
            last[0] = now
            self._post(lambda: self.pic.set_message(f"Reading the recording...\n{text.lower()}: {a}") if token == self._token and self.loaded is None else None)

        def worker():
            try:
                L = self.store.get(path, clock, progress=prog)
                self._post(lambda: self._loaded(token, path, L, None))
            except Exception as e:      # noqa: BLE001
                msg = f"{type(e).__name__}: {e}"
                self._post(lambda: self._loaded(token, path, None, msg))
        threading.Thread(target=worker, daemon=True).start()

    _loading = False

    def _loaded(self, token, path, L, err):
        if token != self._token:
            return                       # another recording was picked meanwhile
        self._loading = False
        if err or L is None:
            self.loaded = None
            self.pic.set_message(f"This recording could not be read.\n\n{err}")
            if self.queue.get(path) is not None:
                self.queue.set_state(path, bq.FAILED, f"The recording could not be read: {err}")
                self._style_row(self.queue.get(path))
            self._show_info()
            self.update_buttons()
            self._update_status()
            return
        self.loaded = L
        self.params = self.queue.params_for(path)
        n = L.rec.n_photos()
        self.slider.blockSignals(True)
        self.slider.setRange(0, max(n - 1, 0))
        self.cur = L.moving[0] if L.moving else 0
        self.slider.setValue(self.cur)
        self.slider.blockSignals(False)
        self._show_info()
        self.update_buttons()
        self.request_render()

    def _post(self, fn):
        """Hand fn to the window's thread (from a worker); a window closed meanwhile is no error."""
        try:
            self.win.post(fn)
        except RuntimeError:
            pass

    # ------------------------------------------------------------------ choices on the screen
    def _sync_choice_buttons(self):
        for k, b in self.mode_btns.items():
            b.setChecked(k == self.mode)
        for k, b in self.colour_btns.items():
            b.setChecked(k == self.colour)

    def set_mode(self, key):
        self.mode = key
        self.queue.set_option("mode", key)
        self._sync_choice_buttons()
        self.request_render()

    def set_colour(self, key):
        self.colour = key
        self.queue.set_option("colour", key)
        self._sync_choice_buttons()
        self.request_render()

    def _wall_changed(self, _i=None):
        self.queue.set_option("reach_m", REACHES[self.reach.currentIndex()])
        self.queue.set_option("band_m", BANDS[self.band.currentIndex()])
        self.request_render()

    def set_clock(self, mode):
        """Another clock for the points of the recording on screen: it is read again by that clock, and its settings are looked for again."""
        it = self.queue.get(self.current_path) if self.current_path else None
        if it is None or self.loaded is None or mode == it["clock"] or mode not in CLOCK_NAME:
            self._show_info()
            return False
        problem = self.loaded.clock_problem(mode)       # asked before anything is stopped or changed: a refused clock leaves the finder and the recording alone
        if problem:
            qtk.warn(self.win, "Clock", f"{problem}\n\nThe clock stays as it was.")
            self._show_info()
            return False
        queued = self.finder.has(it["path"])
        self.finder.cancel(it["path"])
        self.play_timer.stop()
        self.play_btn.setText("Play")
        try:
            self.store.get(it["path"], mode)
        except ValueError as e:                          # (not expected after the question above; put the finder's job back if it was taken off)
            if queued:
                self.finder.submit(it["path"])
            qtk.warn(self.win, "Clock", f"{e}\n\nThe clock stays as it was.")
            self._show_info()
            return False
        self.queue.set_clock(it["path"], mode)
        self.loaded = self.store.get(it["path"], mode)
        self.queue.set_state(it["path"], bq.WAITING)
        self._range_prev = None
        self._img_cache.clear()
        self._refresh_rows()
        self._show_info()
        self.request_render()
        if self.queue.options["auto_find"]:
            self.finder.submit(it["path"])
            self._refresh_rows()
        self._update_status()
        return True

    # ------------------------------------------------------------------ playing
    def play_speed(self):
        return SPEEDS[self.speed.currentIndex()]

    def change_speed(self, step):
        self.speed.setCurrentIndex(max(0, min(len(SPEEDS) - 1, self.speed.currentIndex() + step)))

    def _speed_changed(self, _i=None):
        self.queue.set_option("speed", self.play_speed())
        if self.play_timer.isActive():
            self._anchor_play()

    def _anchor_play(self):
        k = self.slider.value()
        t = self.loaded.t_rel if self.loaded else []
        self._play_k = k
        self._play_t0 = float(t[k]) if 0 <= k < len(t) else 0.0
        self._play_w0 = self._clock()

    def step(self, s):
        if self.loaded is None:
            return
        v = self.slider.value()
        v = 0 if s == "home" else (self.slider.maximum() if s == "end" else v + s)
        self.slider.setValue(max(0, min(self.slider.maximum(), v)))

    def go_to(self, k):
        if self.loaded is not None:
            self.slider.setValue(max(0, min(self.slider.maximum(), int(k))))

    def toggle_play(self):
        if self.loaded is None:
            return
        if self.play_timer.isActive():
            self.play_timer.stop()
            self.play_btn.setText("Play")
        else:
            if self.slider.value() >= self.slider.maximum():
                self.slider.setValue(0)
            self._anchor_play()
            self.play_timer.start()
            self.play_btn.setText("Pause")

    def _play_tick(self):
        """Shows the picture that was current at this moment of the recording, at the chosen speed.  It goes by the clock, not by one picture per
        tick, so pictures far apart in time stay up as long as they really were; when drawing is slow it skips pictures rather than fall behind."""
        L = self.loaded
        if L is None or len(L.t_rel) == 0:
            self.toggle_play()
            return
        n = len(L.t_rel)
        if self.slider.value() != self._play_k:
            self._anchor_play()                       # the slider was moved by hand: carry on from where it is now
        target = self._play_t0 + (self._clock() - self._play_w0) * self.play_speed()
        k = max(0, min(n - 1, int(np.searchsorted(L.t_rel, target, "right")) - 1))
        if k >= n - 1:
            if self.slider.value() != n - 1:
                self.slider.setValue(n - 1)
            self.toggle_play()
            return
        if k != self.slider.value() and not self._rendering and not self._pending:
            self._play_k = k
            self.slider.setValue(k)

    def _slider_moved(self, v):
        self.cur = int(v)
        self.request_render()

    # ------------------------------------------------------------------ drawing
    def request_render(self):
        if self._pending:
            return
        self._pending = True
        QTimer.singleShot(0, self._do_render)

    def _do_render(self):
        self._pending = False
        if self._rendering:
            self.request_render()
            return
        self._rendering = True
        try:
            self.render()
        finally:
            self._rendering = False

    def _image(self, k):
        L = self.loaded
        if k not in self._img_cache:
            img = cv2.imread(L.rec.image_path(k))
            if img is None:
                img = np.zeros((L.rec.size[1], L.rec.size[0], 3), np.uint8)
                cv2.putText(img, "picture missing", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
            if len(self._img_cache) > 40:
                self._img_cache.pop(next(iter(self._img_cache)))
            self._img_cache[k] = img
        return self._img_cache[k]

    def _distance_range(self, z, near, far, t_rel):
        """(near, far) for colouring dots by distance: from the dots themselves, following the pictures smoothly in time (a close-up uses the whole
        colour scale); the fixed near..far when there are too few dots to say."""
        raw = draw.auto_range(z)
        if raw is None:
            return near, far, False
        lo, hi = draw.blend_range(self._range_prev, raw, t_rel)
        self._range_prev = (t_rel, lo, hi)
        return lo, hi, True

    def render(self):
        L = self.loaded
        if L is None or L.rec.n_photos() == 0:
            return
        rec, bf, p = L.rec, L.bf, self.params
        k = max(0, min(self.cur, rec.n_photos() - 1))
        try:
            img = self._image(k)
            comp_c = bf.compensate(k, p, True)
            comp_r = bf.compensate(k, p, False)
            dots_b = bf.dots(comp_c, p) if self.mode in ("backfilled", "both") else None
            dots_t = bf.today(k, p)[1] if self.mode in ("today", "both") else None
        except Exception as e:      # noqa: BLE001  (one picture that cannot be drawn says so; it must not close the program)
            self.pic.set_message(f"Picture {k + 1} could not be drawn.\n\n{type(e).__name__}: {e}")
            return
        w, h = self.pic.size_hint_for_render()
        scale = max(1.0, min(3.0, min(w / img.shape[1], h / img.shape[0])))
        near, far = max(p.rmin, 0.3), min(p.rmax, 6.0)
        t_rel = float(L.t_rel[k]) if k < len(L.t_rel) else 0.0
        out = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR) if (dots_b is None and dots_t is None) else None
        texts, legend = [], None
        if dots_b is not None:
            if self.colour == "distance":
                lo, hi, auto = self._distance_range(dots_b.z, near, far, t_rel)
                legend = (lo, hi, auto)
                vals = dots_b.z
            else:
                vals, lo, hi = dots_b.age, min(-p.fwd, 0.0), max(p.back, 0.1)
            out = draw.draw_dots(img, dots_b.u, dots_b.v, vals, lo, hi, 1, scale)
            texts.append(f"backfilled: {len(dots_b.u)} dots from {comp_c.packets} packets" + ("" if comp_c.corrected else "  (NO IMU: not corrected)"))
        if dots_t is not None:
            if out is None:
                lo, hi, auto = self._distance_range(dots_t.z, near, far, t_rel)
                legend = (lo, hi, auto)
                out = draw.draw_dots(img, dots_t.u, dots_t.v, dots_t.z, lo, hi, 1, scale)
            else:
                out = self._rings_on(out, dots_t, 1, scale)
            texts.append(f"today: {len(dots_t.u)} dots from the last {p.today_hang:g} s")
        for n, t in enumerate(texts):
            draw.put_text(out, t, (8, 20 + 20 * n), 0.55)
        if legend is not None and self.colour == "distance":
            draw.draw_legend(out, legend[0], legend[1], "distance (auto range)" if legend[2] else "distance")
        self.pic.set_image(qimage(out))
        reach = REACHES[self.reach.currentIndex()]
        xr, zr, cell = (-reach / 2, reach / 2), (0.0, reach), reach / 120.0
        band = BANDS[self.band.currentIndex()]
        Hr = eng.topdown(rec, comp_r.pts, band, xr, zr, cell)
        Hc = eng.topdown(rec, comp_c.pts, band, xr, zr, cell)
        cr, cc = eng.crispness(rec, comp_r.pts), eng.crispness(rec, comp_c.pts)
        for lab, H in ((self.wall_raw, Hr), (self.wall_cor, Hc)):
            im = qimage(draw.topdown_image(H, xr, zr, cell, 2, ""))
            lab.setPixmap(QPixmap.fromImage(im).scaled(lab.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.sharp_lbl.setText((f"Crispness {cr:.1f} → {cc:.1f} ({cc / cr:.2f} times). A wall that lines up is a thin line; a higher number means thinner surfaces."
                                if cr > 0 else "") + ("" if comp_c.corrected else "\nNo IMU in this recording: nothing is corrected."))
        self.count_lbl.setText(f"picture {k + 1} / {rec.n_photos()}")
        self.last = dict(k=k, crisp_raw=cr, crisp_cor=cc, n_back=0 if dots_b is None else len(dots_b.u), n_today=0 if dots_t is None else len(dots_t.u),
                         packets=comp_c.packets, legend=legend, mode=self.mode, colour=self.colour)
        self._update_status()

    @staticmethod
    def _rings_on(out, dots, r, scale):
        """White rings at the positions of today's dots, drawn on an already scaled picture."""
        res = out.copy()
        H, W = res.shape[:2]
        ui = np.clip(np.round(dots.u * scale).astype(int), 0, W - 1)
        vi = np.clip(np.round(dots.v * scale).astype(int), 0, H - 1)
        rr = r + 1
        for dy in range(-rr, rr + 1):
            for dx in range(-rr, rr + 1):
                d2 = dx * dx + dy * dy
                if rr * rr - rr <= d2 <= rr * rr + rr:
                    res[np.clip(vi + dy, 0, H - 1), np.clip(ui + dx, 0, W - 1)] = (255, 255, 255)
        return res

    # ------------------------------------------------------------------ what is known about the recording
    def _show_info(self):
        it = self.queue.get(self.current_path) if self.current_path else None
        if it is None:
            self.state_chip.hide()
            self.clock_btn.setEnabled(False)
            return
        lines = []
        L = self.loaded
        if L is not None:
            lines += list(L.rec.summary_lines())
            if L.rec.n_bad or L.rec.n_other:
                lines.append(f"{L.rec.n_bad} unreadable and {L.rec.n_other} other packets skipped")
        else:
            lines.append(f"{it['pictures']} pictures" + (f", {fmt_duration(it['seconds'])}" if it["seconds"] else ""))
        if it.get("found"):
            lines += ["", *it["found"]["lines"]]
        elif it["state"] == bq.FAILED and it.get("why"):
            lines += ["", it["why"]]
        elif it["state"] in (bq.WAITING, bq.FINDING):
            lines += ["", "The settings have not been found yet: the dots are placed with the settings of the last recording that had some, or with none." if not it.get("settings")
                      else "The settings shown are from before; they are being looked for again."]
        self.info.setPlainText("\n".join(lines))
        kind = it["state"] if bq.is_recording(it["path"]) else "missing"
        text, qss = chip_style(kind)
        self.state_chip.setText(text)
        self.state_chip.setStyleSheet(qss)
        self.state_chip.show()
        kinds = self.queue.kinds_found(it["path"])
        self.found_lbl.setText(", ".join(kinds) if kinds else ("kept what it already had" if it["state"] == bq.FOUND else ""))
        self.clock_btn.setText(f"clock: {CLOCK_NAME[it['clock']]}")
        self.clock_btn.setEnabled(L is not None and not self.exporting)
        for k, a in self.clock_actions.items():
            a.setChecked(k == it["clock"])

    def _update_status(self):
        c = self.queue.counts()
        busy = c[bq.FINDING] + sum(1 for it in self.queue.items if it["state"] == bq.WAITING and self.finder.has(it["path"]))
        parts = []
        it = self.queue.get(self.current_path) if self.current_path else None
        if it is not None and self.loaded is not None and self.loaded.rec.n_photos():
            parts += [f"Picture {min(self.cur, self.loaded.rec.n_photos() - 1) + 1} of {self.loaded.rec.n_photos()}", it["name"]]
        elif it is not None:
            parts.append(it["name"])
        else:
            parts.append(f"{len(self.queue.items)} recording{'s' if len(self.queue.items) != 1 else ''} in the queue")
        if busy:
            parts.append(f"{busy} recording{'s' if busy != 1 else ''} still finding {'its' if busy == 1 else 'their'} settings")
        self._status = " · ".join(parts)
        try:
            self.win.show_backfill_status(self._status)
        except AttributeError:
            pass

    def status_text(self):
        return self._status

    # ------------------------------------------------------------------ the finder
    def find_now(self):
        """Looks for the selected recording's settings again (starting from what it has now)."""
        it = self.queue.get(self.current_path) if self.current_path else None
        if it is None or not bq.is_recording(it["path"]):
            return False
        if self.finder.has(it["path"]):
            return False
        self.queue.set_state(it["path"], bq.WAITING)
        self.finder.submit(it["path"])
        self._refresh_rows()
        self._show_info()
        self._update_status()
        return True

    def _finder_started(self, path):
        it = self.queue.get(path)
        if it is None:
            return
        self.queue.set_state(path, bq.FINDING)
        self._progress[bq._key(path)] = (0.0, "Reading the recording")
        self._style_row(it)
        if self.current_path and bq._key(path) == bq._key(self.current_path):
            self._show_info()
        self._update_status()

    def _finder_progress(self, path, fraction, text):
        it = self.queue.get(path)
        if it is None or it["state"] != bq.FINDING:
            return
        self._progress[bq._key(path)] = (max(0.0, min(1.0, fraction)), text)
        self._style_row(it)

    def _finder_done(self, path, ev, result, err):
        self._progress.pop(bq._key(path), None)
        it = self.queue.get(path)
        if it is None:
            return                                    # it left the queue meanwhile
        if err == "cancelled" or ev.is_set():
            if it["state"] == bq.FINDING:
                self.queue.set_state(path, bq.WAITING)
        elif err:
            self.queue.set_state(path, bq.FAILED, f"The settings could not be found: {err}")
        else:
            self.queue.set_found(path, result.params, result)
            if self.current_path and bq._key(path) == bq._key(self.current_path):
                self.params = result.params
                self._range_prev = None
                self.request_render()
        self._style_row(self.queue.get(path))
        if self.current_path and bq._key(path) == bq._key(self.current_path):
            self._show_info()
        self.update_buttons()
        self._update_status()

    # ------------------------------------------------------------------ export
    def export_selected(self):
        it = self.queue.get(self.current_path) if self.current_path else None
        if it is None:
            qtk.info(self.win, "Nothing to export", "Pick a recording in the queue first.")
            return False
        return self._export([it["path"]])

    def export_all(self):
        if not self.queue.items:
            qtk.info(self.win, "Nothing to export", "The queue is empty.")
            return False
        return self._export(self.queue.paths())

    def stop_export(self):
        self._export_stop.set()

    def _session_name(self, name, source, project):
        """The set's name in the project: the recording's name (made one the Annotator accepts); another recording with the same name that is already in
        the project gets _2, _3 ...  Returns (name, already) - already: this very recording is in the project (nothing to export)."""
        base = os.path.basename(bf_export.session_folder(os.path.join("x", name)))
        n = 1
        while True:
            sid = base if n == 1 else f"{base}_{n}"
            if not project.session_image_ids(sid):
                return sid, False
            if bq._key(project.manifest["sessions_imported"].get(sid, {}).get("path", "")) == bq._key(source):
                return sid, True
            n += 1

    def _export(self, paths):
        win = self.win
        if self.exporting or win._bg_job:
            qtk.info(win, "Busy", "Wait for the current import, export or AI job to finish first.")
            return False
        items = [self.queue.get(p) for p in paths]
        items = [it for it in items if it is not None]
        gone = [it for it in items if not bq.is_recording(it["path"])]
        items = [it for it in items if it not in gone]
        if gone:
            qtk.warn(win, "Folder not found", "These recordings are not where they were (is the drive plugged in?). They stay in the queue and are not exported:\n\n"
                     + "\n".join(it["name"] for it in gone[:8]))
        if not items:
            return False
        if not win.ensure_saved("Exporting puts a copy of the pictures in the project."):
            return False
        project = win.project
        unfound = [it for it in items if it["state"] != bq.FOUND]
        if unfound and not qtk.yesno(win, "Settings not found yet",
                                     f"The settings of {len(unfound)} of these {len(items)} recordings have not been found ({', '.join(it['name'] for it in unfound[:4])}"
                                     f"{', ...' if len(unfound) > 4 else ''}).\n\nThey would be exported with the settings of the last recording that had some, or with none "
                                     "(the points are then stacked without correction).\n\nExport them anyway?", default_no=True):
            return False
        keep = bool(self.ck_lidar.isChecked())
        jobs, already = [], []
        for it in items:
            sid, there = self._session_name(it["name"], it["path"], project)
            if there:
                already.append(it)
                continue
            jobs.append(dict(path=it["path"], name=it["name"], sid=sid, clock=it["clock"], params=self.queue.params_for(it["path"]),
                             lines=list(it["found"]["lines"]) if it.get("found") else [], state=it["state"]))
        if not jobs:
            qtk.info(win, "Already in this project", "\n".join(f"{it['name']} is already in this project." for it in already)
                     + "\n\nIt stays in the queue. To bring it in again with other settings, delete that set first (Data > Sessions...).")
            return False
        self.exporting = True
        self._export_stop.clear()
        self.finder.pause(True)
        win._bg_job = True
        win.set_progress(f"Exporting {jobs[0]['name']}...")
        self.update_buttons()
        self._show_info()
        threading.Thread(target=self._export_worker, args=(jobs, keep, project, already), daemon=True).start()
        return True

    def _export_worker(self, jobs, keep, project, already):
        win = self.win
        done, errors, stopped = [], [], False
        last = [0.0]

        def say(text):
            now = time.monotonic()
            if now - last[0] < 0.3:
                return
            last[0] = now
            self._post(lambda: win.set_progress(text))
        for n, j in enumerate(jobs, 1):
            if self._export_stop.is_set():
                stopped = True
                break
            tmp = None
            tag = f"({n}/{len(jobs)}) " if len(jobs) > 1 else ""
            try:
                self._post(lambda j=j, tag=tag: win.set_progress(f"{tag}Reading {j['name']}..."))
                L = self.store.get(j["path"], j["clock"], progress=lambda a, b, t, j=j, tag=tag: say(f"{tag}Reading {j['name']}: {t.lower()} {a}"))
                rec, bf = L.rec, L.bf
                ks = list(range(rec.n_photos()))
                need = estimate_export_bytes(rec, ks, j["params"], keep)
                tmp = tempfile.mkdtemp(prefix="opara_backfill_")
                self._check_room(tmp, project.root, need)
                r = bf_export.export_samples(bf, j["params"], ks, os.path.join(tmp, j["sid"]),
                                             progress=lambda d, t, j=j, tag=tag: say(f"{tag}Writing {j['name']}: {d}/{t}"),
                                             cancelled=self._export_stop.is_set, note="written by the Annotator's Backfill tab", depth_vis=False, lidar=keep)
                if self._export_stop.is_set():
                    stopped = True
                    break                                  # a half-written recording is dropped, not imported
                if r["written"] == 0:
                    raise RuntimeError("none of its pictures could be read")
                extra = dict(backfill=dict(bf_export.params_dict(j["params"]), clock=rec.report.get("clock"), clock_mode=L.clock, lidar_points_kept=keep,
                                           settings_found=(j["state"] == bq.FOUND), finder_said=j["lines"], source_recording=rec.name))
                res = project.import_gimble_session(r["folder"], stride=1, copy_lidar=keep, source_path=os.path.abspath(rec.folder), extra=extra,
                                                    progress_cb=lambda d, t, j=j, tag=tag: say(f"{tag}Adding {j['name']} to the project: {d}/{t}"))
                done.append(dict(name=j["name"], sid=j["sid"], pictures=len(res["new_ids"]), no_depth=len(res["no_depth"]), unreadable=r["skipped_no_image"]))
                self._post(lambda j=j: self._exported_one(j["path"]))
            except Exception as e:      # noqa: BLE001  (a recording that fails says so and the next one goes on)
                errors.append((j["name"], f"{type(e).__name__}: {e}"))
            finally:
                if tmp:
                    shutil.rmtree(tmp, ignore_errors=True)
        self._post(lambda: self._export_done(done, errors, stopped, already, keep))

    @staticmethod
    def _check_room(tmp, project_root, need):
        """Refuses a job that would fill a drive: the pictures are written in a temporary folder and then copied into the project."""
        a, b = free_bytes(tmp), free_bytes(project_root)
        same = False
        try:
            same = os.stat(tmp).st_dev == os.stat(project_root).st_dev
        except OSError:
            pass
        for where, free, want in ((tmp, a, need * (2 if same else 1)), (project_root, b, need * (0 if same else 1))):
            if free is not None and want and free < want:
                raise OSError(f"not enough room on the drive of {where}: this recording needs about {fmt_bytes(want)} and {fmt_bytes(free)} is free. "
                              "Free some room, or switch off 'Keep the LiDAR points too'.")

    def _exported_one(self, path):
        """One recording is in the project: it leaves the queue."""
        was_current = self.current_path is not None and bq._key(path) == bq._key(self.current_path)
        i = self.queue.index(path)
        self.queue.remove(path)
        if was_current:
            self._forget_current()
        self.refresh()
        if was_current and self.queue.items:
            self.list.setCurrentRow(min(max(i, 0), len(self.queue.items) - 1))

    def _export_done(self, done, errors, stopped, already, keep):
        win = self.win
        self.exporting = False
        win._bg_job = False
        self.finder.pause(False)
        win.set_progress("")
        win._refresh_image_list()
        if win._sessions_refresh:
            win._sessions_refresh()
        win._update_status()
        self.refresh()
        self._show_info()
        lines = []
        if done:
            total = sum(d["pictures"] for d in done)
            lines.append(f"Exported {len(done)} recording{'s' if len(done) != 1 else ''}, {total} pictures, into the project"
                         + (" with their LiDAR points." if keep else " (pictures and depth images; the LiDAR points were not kept)."))
            lines.append("Every picture was exported. To thin them out, use Data > Sessions... in this window.")
            for d in done:
                extra = []
                if d["no_depth"]:
                    extra.append(f"{d['no_depth']} without usable depth")
                if d["unreadable"]:
                    extra.append(f"{d['unreadable']} pictures could not be read and were left out")
                lines.append(f"  {d['sid']}: {d['pictures']} pictures" + (f" ({'; '.join(extra)})" if extra else ""))
        if stopped:
            lines.append("Stopped. The recording that was being written was dropped and is still in the queue" + ("; the ones above are in the project." if done else "."))
        for it in already:
            lines.append(f"{it['name']} is already in this project and was left in the queue. To bring it in again, delete that set first (Data > Sessions...).")
        for name, err in errors:
            lines.append(f"{name} could not be exported and is still in the queue: {err}")
        if not lines:
            lines.append("Nothing was exported.")
        (qtk.warn if (errors or (stopped and not done)) else qtk.info)(win, "Export finished" if not stopped else "Export stopped", "\n".join(lines))
        self._submit_waiting()

    # ------------------------------------------------------------------ closing
    def shutdown(self):
        """The window is closing: the finder and an export stop after their present step (an export's temporary folder is removed by the job itself)."""
        self._export_stop.set()
        self.finder.close()
        self.play_timer.stop()
        self.store.clear()
