"""sl_tab.py - the "Scan map" tab: open a raw recording of the Gimble rig, press Build map, look at the map from every side or from above, and save it as a point cloud.

Opening a recording reads its LiDAR packets (this takes a while for a long one, and runs in the background); Build map then places the scans one after the other (sl_core) and
shows the map as it grows no more than when it is done.  Nothing is written next to the recording: the map is only kept when it is saved.
"""
import os
import time

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QProgressBar, QPushButton, QRadioButton, QVBoxLayout,
                             QWidget)

import sl_core
import sl_export
import sl_read
import sl_view

UP_CHOICES = (("Automatic (IMU gravity, else the shape)", None), ("+Z of the LiDAR", (0, 0, 1)), ("-Z of the LiDAR", (0, 0, -1)), ("+Y of the LiDAR", (0, 1, 0)), ("-Y of the LiDAR", (0, -1, 0)),
              ("+X of the LiDAR", (1, 0, 0)), ("-X of the LiDAR", (-1, 0, 0)))
COLOUR_CHOICES = (("Height", "height"), ("How bright the LiDAR saw it", "intensity"), ("One colour", "flat"))
ERROR_COLOUR = "#d6453d"


class Job(QThread):
    """Runs fn(progress, cancelled) in the background: progress(done, total, text) tells how far it is, cancelled() is True once stop() was called."""
    progress = pyqtSignal(int, int, str)
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            out = self.fn(self.progress.emit, lambda: self._stop)
        except Exception as e:                                       # noqa: BLE001 - whatever went wrong is told in words, the tab stays
            self.failed.emit(str(e) or type(e).__name__)
            return
        self.done.emit(out)


def _spin(lo, hi, value, step, decimals, suffix, tip):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setSingleStep(step)
    s.setDecimals(decimals)
    s.setSuffix(suffix)
    s.setValue(value)
    s.setToolTip(tip)
    return s


class SlamTab(QWidget):
    kind = "slam"

    def __init__(self, path=None):
        super().__init__()
        self.host = None
        self.path = None                                   # the recording's folder, once it is read
        self.rec = None
        self.result = None
        self.built = 0                                     # how many maps were built in this tab (a Workbench block reads it to see that there is a new one)
        self.job = None
        self._t0 = 0.0
        self._build_ui()
        self._set_state()
        if path and os.path.isdir(path):
            self.open_recording(path)

    def set_host(self, host):
        self.host = host

    def title(self):
        return os.path.basename(self.path.rstrip("/\\")) if self.path else "Scan map"

    def can_close(self):
        self.stop()
        return True

    # ------------------------------------------------------------------ the screen
    def _build_ui(self):
        left = QWidget()
        left.setFixedWidth(340)
        col = QVBoxLayout(left)
        col.setContentsMargins(10, 10, 10, 10)
        head = QLabel("Scan map")
        f = head.font()
        f.setPointSize(f.pointSize() + 4)
        f.setBold(True)
        head.setFont(f)
        col.addWidget(head)
        info = QLabel("Builds a 3D map from a raw recording of the Gimble rig (Record raw data): where the rig went and what it saw.")
        info.setWordWrap(True)
        col.addWidget(info)

        self.open_btn = QPushButton("Open recording...")
        self.open_btn.setToolTip("Choose a folder of a raw recording: the one with meta.json and udp.bin in it (rd_dataset on the Gimble's drive).")
        self.open_btn.clicked.connect(self.choose_recording)
        col.addWidget(self.open_btn)
        self.rec_label = QLabel("No recording yet.")
        self.rec_label.setWordWrap(True)
        col.addWidget(self.rec_label)

        g = QGroupBox("Settings")
        form = QFormLayout(g)
        self.scan_s = _spin(0.02, 1.0, 0.20, 0.01, 2, " s", "How much of the recording is placed at one time.  Shorter follows quick turns better; longer is faster.")
        self.voxel = _spin(0.02, 2.0, 0.10, 0.01, 2, " m", "The map keeps one point for every cube of this size.  Smaller is finer, and slower and bigger.")
        self.max_range = _spin(2.0, 300.0, 40.0, 5.0, 0, " m", "Points farther than this are left out (far points are the least exact).")
        self.min_range = _spin(0.0, 20.0, 0.6, 0.1, 1, " m", "Points nearer than this are left out (the rig itself, the person holding it).")
        self.from_s = _spin(0.0, 86400.0, 0.0, 1.0, 1, " s", "Use the recording from this second ...")
        self.to_s = _spin(0.0, 86400.0, 0.0, 1.0, 1, " s", "... to this second.  The end of the recording when this is at its lowest.")
        self.to_s.setSpecialValueText("the end")
        self.deskew = QCheckBox("Straighten each scan for the motion")
        self.deskew.setChecked(True)
        self.deskew.setToolTip("A scan takes a moment, and the rig moves meanwhile.  This moves each point to where it would be had the rig kept still.")
        self.use_imu = QCheckBox("Level the map with the IMU's gravity")
        self.use_imu.setChecked(True)
        self.use_imu.setToolTip("When the recording has an IMU, its accelerometer says which way is up in every scan, and that keeps a long run from tilting.  It is used only when the IMU's turns "
                                "agree with the LiDAR's; the line under the map says whether it was.  The rig must have been turned about more than one axis.")
        self.close_loops = QCheckBox("Close loops when the rig comes back")
        self.close_loops.setChecked(True)
        self.close_loops.setToolTip("When the rig comes back to a place it has seen, its scan is placed on the earlier map there and the whole path is adjusted so that both agree.  "
                                    "The gap that was found is shown under the map.  Needs a walk of at least 10 s that comes back.")
        for label, w in (("Scan length", self.scan_s), ("Map detail", self.voxel), ("Furthest point", self.max_range), ("Nearest point", self.min_range), ("From", self.from_s),
                         ("To", self.to_s)):
            form.addRow(label, w)
        form.addRow(self.deskew)
        form.addRow(self.use_imu)
        form.addRow(self.close_loops)
        col.addWidget(g)

        row = QHBoxLayout()
        self.build_btn = QPushButton("Build map")
        self.build_btn.clicked.connect(self.build_map)
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.clicked.connect(self.stop)
        row.addWidget(self.build_btn)
        row.addWidget(self.stop_btn)
        col.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        col.addWidget(self.bar)

        v = QGroupBox("View")
        vl = QVBoxLayout(v)
        r = QHBoxLayout()
        self.r3d = QRadioButton("3D")
        self.rtop = QRadioButton("Top")
        self.r3d.setChecked(True)
        self.r3d.setToolTip("Drag to turn the map round, right-drag to slide it, the wheel to come closer, double-click to see all of it.")
        self.rtop.setToolTip("Seen from straight above.  Drag to slide, the wheel to zoom.")
        self.r3d.toggled.connect(lambda on: self.view.set_top(not on))
        r.addWidget(self.r3d)
        r.addWidget(self.rtop)
        vl.addLayout(r)
        self.colour = QComboBox()
        for label, key in COLOUR_CHOICES:
            self.colour.addItem(label, key)
        self.colour.currentIndexChanged.connect(lambda _i: self.view.set_colour_mode(self.colour.currentData()))
        self.up = QComboBox()
        for label, vec in UP_CHOICES:
            self.up.addItem(label, vec)
        self.up.setToolTip("Which way is up.  The map starts in the LiDAR's own axes; a guess from the shape works for rooms and streets, and you can say it here.")
        self.up.currentIndexChanged.connect(self._up_changed)
        fl = QFormLayout()
        fl.addRow("Colour by", self.colour)
        fl.addRow("Up is", self.up)
        vl.addLayout(fl)
        self.reset_btn = QPushButton("See all of it")
        self.reset_btn.clicked.connect(lambda: self.view.reset_view())
        vl.addWidget(self.reset_btn)
        col.addWidget(v)

        s = QGroupBox("Save")
        sl = QVBoxLayout(s)
        self.save_cloud_btn = QPushButton("Point cloud (.ply or .xyz)...")
        self.save_cloud_btn.clicked.connect(lambda: self.save_cloud())
        self.save_path_btn = QPushButton("Path of the rig (.csv)...")
        self.save_path_btn.clicked.connect(lambda: self.save_path())
        self.save_top_btn = QPushButton("Top view (.png)...")
        self.save_top_btn.clicked.connect(lambda: self.save_top())
        for b in (self.save_cloud_btn, self.save_path_btn, self.save_top_btn):
            sl.addWidget(b)
        col.addWidget(s)
        col.addStretch(1)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.view = sl_view.CloudView()
        rl.addWidget(self.view, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setContentsMargins(8, 4, 8, 4)
        rl.addWidget(self.status)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(left)
        lay.addWidget(right, 1)

    def _say(self, text, bad=False):
        self.status.setStyleSheet(f"color: {ERROR_COLOUR};" if bad else "")
        self.status.setText(text)

    def _set_state(self):
        busy = self.job is not None and self.job.isRunning()
        has_rec = self.rec is not None
        has_map = self.result is not None and len(self.result.points) > 0
        self.open_btn.setEnabled(not busy)
        self.build_btn.setEnabled(has_rec and not busy)
        self.stop_btn.setEnabled(busy)
        for b in (self.save_cloud_btn, self.save_top_btn):
            b.setEnabled(has_map and not busy)
        self.save_path_btn.setEnabled(self.result is not None and len(self.result.poses) > 0 and not busy)
        if not busy:
            self.bar.setRange(0, 1)
            self.bar.setValue(0)

    # ------------------------------------------------------------------ a job in the background
    def _start(self, fn, on_done, what):
        self.job = Job(fn)
        self.job.progress.connect(self._progress)
        self.job.done.connect(lambda out: self._finished(on_done, out))
        self.job.failed.connect(self._failed)
        self._t0 = time.perf_counter()
        self.bar.setRange(0, 0)
        self._say(what)
        self.job.start()
        self._set_state()

    def _progress(self, done, total, text):
        if total:
            self.bar.setRange(0, total)
            self.bar.setValue(min(done, total))
        self._say(text)

    def _finished(self, on_done, out):
        self.job.wait()
        on_done(out)
        self._set_state()

    def _failed(self, text):
        self.job.wait()
        self._say(text, bad=True)
        self._set_state()

    def wait(self, ms=600000):
        """Waits until the job in the background has finished (the tests use it) and lets its result be handled."""
        from PyQt6.QtWidgets import QApplication
        t = time.perf_counter()
        while self.job is not None and (self.job.isRunning() or not self.job.isFinished()) and (time.perf_counter() - t) * 1000 < ms:
            QApplication.processEvents()
            self.job.wait(20)
        QApplication.processEvents()

    def stop(self):
        if self.job is not None and self.job.isRunning():
            self.job.stop()
            self.job.wait(5000)

    def closeEvent(self, e):
        self.stop()
        super().closeEvent(e)

    # ------------------------------------------------------------------ the recording
    def choose_recording(self):
        start = os.path.dirname(self.path) if self.path else os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(self, "Open a raw recording", start)
        if folder:
            self.open_recording(folder)

    def open_recording(self, folder):
        """Reads the recording in `folder` in the background.  Says in words what is wrong when it cannot."""
        if not sl_read.looks_like_recording(folder):
            self._say("This folder is not a raw recording: it needs a meta.json and a udp.bin (the recordings of Record raw data are in rd_dataset on the Gimble's drive).", bad=True)
            return
        self.result = None
        self.view.clear()
        self._start(lambda progress, cancelled: sl_read.open_recording(folder, progress=lambda a, b, t: progress(0, 0, t)), lambda rec: self._opened(rec, folder),
                    "Reading the recording...")

    def _opened(self, rec, folder):
        self.rec, self.path = rec, folder
        self.rec_label.setText(os.path.basename(folder.rstrip("/\\")))
        self.rec_label.setToolTip(folder)
        seconds = float(rec.report.get("seconds", 0.0))
        self.to_s.setMaximum(max(seconds, 1.0))
        info = "\n".join(rec.summary_lines()[:4])
        self.rec_label.setText(os.path.basename(folder.rstrip("/\\")) + "\n" + info)
        self._say(f"Read the recording in {time.perf_counter() - self._t0:.1f} s.  Press Build map.")
        self.view.note = "Press Build map."
        self.view.update()

    # ------------------------------------------------------------------ the map
    def params(self):
        return sl_core.Params(scan_s=self.scan_s.value(), voxel=self.voxel.value(), max_range=self.max_range.value(), min_range=self.min_range.value(),
                              start_s=self.from_s.value(), end_s=self.to_s.value(), deskew=self.deskew.isChecked(), use_imu=self.use_imu.isChecked(),
                              close_loops=self.close_loops.isChecked()).checked()

    def build_map(self):
        if self.rec is None:
            self._say("Open a recording first.", bad=True)
            return
        p = self.params()
        rec = self.rec
        self._start(lambda progress, cancelled: sl_core.build_from_recording(rec, p, progress=progress, cancel=cancelled), self._built, "Placing the scans...")

    def _built(self, res):
        self.result = res
        self.built += 1
        up = self.up.currentData()
        if up is None and res.up is not None:                                    # automatic: the IMU's gravity when it was used (else the viewer guesses from the shape)
            up = res.up
        self.view.set_cloud(res.points, res.intensity, res.positions(), up=up)
        if not len(res.points):
            self._say("Nothing could be placed: the recording has too few LiDAR points in the part chosen (nearest and furthest point, from and to).", bad=True)
        else:
            self._say(res.summary())

    def _up_changed(self, _i):
        if self.result is None or not len(self.result.points):
            return
        vec = self.up.currentData()
        if vec is None:
            vec = self.result.up if self.result.up is not None else sl_core.up_from_shape(self.result.points, self.result.positions())
        self.view.set_up(vec, refit=True)

    # ------------------------------------------------------------------ saving
    def _ask(self, title, filters, default):
        start = os.path.join(os.path.dirname(self.path) if self.path else os.path.expanduser("~"), default)
        path, chosen = QFileDialog.getSaveFileName(self, title, start, filters)
        return path, chosen

    def save_cloud(self, path=None):
        """Writes the map as a .ply (the default) or a .xyz text file, stood the right way up.  Returns the file written, or None."""
        if self.result is None or not len(self.result.points):
            return None
        if not path:
            path, _c = self._ask("Save the point cloud", "PLY point cloud (*.ply);;Text, one point per line (*.xyz)", "map.ply")
        if not path:
            return None
        Rm = self.view.up_matrix()
        res = self.result
        try:
            n = sl_export.write_xyz(path, res.points, res.intensity, Rm) if path.lower().endswith(".xyz") else sl_export.write_ply(path, res.points, res.intensity, Rm, getattr(res, "seen", None))
        except OSError as e:
            self._say(f"The point cloud could not be saved: {e}", bad=True)
            return None
        self._say(f"Saved {n:,} points to {os.path.basename(path)}.")
        return path

    def save_path(self, path=None):
        """Writes the path of the rig as a .csv (time, position, turn).  Returns the file written, or None."""
        if self.result is None or not len(self.result.poses):
            return None
        if not path:
            path, _c = self._ask("Save the path of the rig", "Path (*.csv)", "path.csv")
        if not path:
            return None
        try:
            n = sl_export.write_path(path, self.result.times, self.result.poses, self.view.up_matrix())
        except OSError as e:
            self._say(f"The path could not be saved: {e}", bad=True)
            return None
        self._say(f"Saved {n} positions to {os.path.basename(path)}.")
        return path

    def save_top(self, path=None):
        """Writes the whole map seen from above as a .png.  Returns the file written, or None."""
        if self.result is None or not len(self.result.points):
            return None
        if not path:
            path, _c = self._ask("Save the top view", "Picture (*.png)", "top view.png")
        if not path:
            return None
        if not self.view.save_picture(path):
            self._say("The picture could not be saved.", bad=True)
            return None
        self._say(f"Saved the top view to {os.path.basename(path)}.")
        return path


def make_tab(path=None):
    return SlamTab(path)
