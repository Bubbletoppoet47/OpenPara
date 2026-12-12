"""lidar_view_dialog.py - the heat-map viewer of the Trainer's LiDAR network: a frame of the project, and over or beside it the depth map, from the plain interpolation of the frame's own
LiDAR dots or from a trained network (.oplm), with the dots and the boxes that have a confirmed distance, and the distance under the pointer.

The picture-making is lidar_view.py (numpy only, tested without Qt).  A network's map is made by the training Python (trainer_core.lidar_predict runs lidar_predict.py there), because the
Python that shows this window may not have PyTorch; it runs in a thread and the map is shown when it arrives, and kept for the frame so that going back to it is instant.
"""
import os
import sys
import threading

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QSizePolicy, QSlider, QSplitter, QVBoxLayout, QWidget)

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import lidar_data as ld  # noqa: E402
import lidar_eval as le  # noqa: E402
import lidar_model as lm  # noqa: E402
import lidar_view as lv  # noqa: E402
import trainer_core as tc  # noqa: E402
import ui_kit  # noqa: E402

SIDE_TEXT = {"val": "held out", "train": "training", "gap": "left out between them", None: "left out between them"}
MAX_DOTS_DRAWN = 6000


def qimage_of(rgb):
    """A QImage (it owns its pixels) from an (h, w, 3) uint8 array."""
    a = np.ascontiguousarray(rgb, np.uint8)
    h, w = a.shape[:2]
    return QImage(a.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


class LidarCanvas(QWidget):
    """The picture (or the heat map) fitted into the widget, with the LiDAR dots and the boxes over it; says where the pointer is in the pixels of the picture."""
    hovered = pyqtSignal(float, float)                                   # (-1, -1) when the pointer is not over the picture

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumSize(400, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.image, self.W, self.H, self.dots, self.boxes = None, 0, 0, None, []
        self.show_dots = self.show_boxes = False

    def set_content(self, image, W, H, dots=None, boxes=()):
        self.image, self.W, self.H, self.dots, self.boxes = image, int(W), int(H), dots, list(boxes)
        self.update()

    def target(self):
        """The rectangle of the widget the picture is drawn in (it keeps its shape)."""
        if not self.W or not self.H:
            return QRectF()
        s = min(self.width() / self.W, self.height() / self.H)
        w, h = self.W * s, self.H * s
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def to_picture(self, pos):
        r = self.target()
        if r.isEmpty() or not r.contains(QPointF(pos)):
            return None
        return (pos.x() - r.x()) * self.W / r.width(), (pos.y() - r.y()) * self.H / r.height()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(ui_kit.BG))
        if self.image is None:
            p.setPen(QColor(ui_kit.MUTED))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Choose a frame on the left.")
            return
        r = self.target()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.drawImage(r, self.image)
        sx, sy = r.width() / self.W, r.height() / self.H
        if self.show_dots and self.dots is not None and len(self.dots[2]):
            u, v, _z = self.dots
            step = max(1, len(u) // MAX_DOTS_DRAWN)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(QPen(QColor(ui_kit.INK), 1))
            p.setBrush(Qt.GlobalColor.white)
            for x, y in zip(u[::step], v[::step]):
                p.drawEllipse(QPointF(r.x() + (float(x) + 0.5) * sx, r.y() + (float(y) + 0.5) * sy), 2.0, 2.0)
        if self.show_boxes:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            for x0, y0, x1, y1, truth, cls in self.boxes:
                box = QRectF(r.x() + x0 * sx, r.y() + y0 * sy, (x1 - x0) * sx, (y1 - y0) * sy)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(Qt.GlobalColor.white, 3))
                p.drawRect(box)
                p.setPen(QPen(QColor(ui_kit.INK), 1.5))
                p.drawRect(box)
                label = f"{cls} {truth:.1f} m"
                tw = p.fontMetrics().horizontalAdvance(label) + 8
                tag = QRectF(box.x(), max(r.y(), box.y() - 18), tw, 17)
                p.fillRect(tag, QColor(ui_kit.INK))
                p.setPen(Qt.GlobalColor.white)
                p.drawText(tag, Qt.AlignmentFlag.AlignCenter, label)

    def mouseMoveEvent(self, e):
        at = self.to_picture(e.position())
        self.hovered.emit(*(at if at else (-1.0, -1.0)))

    def leaveEvent(self, _e):
        self.hovered.emit(-1.0, -1.0)


class LegendBar(QWidget):
    """The colour bar: near on the left, the range on the right, with the marks of lidar_view.ticks."""
    def __init__(self):
        super().__init__()
        self.range_m = 30.0
        self.blank = False
        self.setFixedHeight(40)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_range(self, range_m, blank=False):
        """blank: the map has cells the network left blank, so the legend names the black."""
        self.range_m = float(range_m)
        self.blank = bool(blank)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        left, right = 8, self.width() - 8
        w = max(1, right - left)
        p.drawImage(QRectF(left, 2, w, 12), qimage_of(lv.legend_strip(self.range_m, 256)))
        p.setPen(QColor(ui_kit.INK))
        for t, label in lv.ticks(self.range_m):
            x = left + t * w
            p.drawLine(QPointF(x, 14), QPointF(x, 18))
            tw = p.fontMetrics().horizontalAdvance(label)
            p.drawText(QPointF(min(max(left, x - tw / 2), self.width() - tw - 2), 32), label)
        if self.blank:                                                      # black = the network says "insufficient LiDAR support" there
            tw = p.fontMetrics().horizontalAdvance(lv.BLANK_TEXT)
            x = max(left + 14, self.width() - 8 - tw - 14)
            p.setBrush(QColor(lv.BLANK))
            p.setPen(QColor(ui_kit.INK))
            p.drawRect(QRectF(x - 14, 20, 10, 10))
            p.drawText(QPointF(x, 30), lv.BLANK_TEXT)


class LidarViewDialog(QDialog):
    """Frames on the left; on the right the picture or the heat map or both, the legend, and the words for the place under the pointer."""
    ready = pyqtSignal(object)                                           # (key, map or None, message) from the thread that runs a network

    def __init__(self, parent, tp, python=None, range_m=None, model_path=None, script=None, reader=ld.read_depth_mm):
        super().__init__(parent)
        self.setWindowTitle("LiDAR heat map")
        self.resize(1000, 640)
        self.tp, self.python, self.script, self.reader = tp, python, script, reader
        self.range_m = float(range_m) if range_m else 30.0
        self.plan = tp.lidar_plan()
        self.frames = {f.id: f for f in self.plan["frames"]}
        self.models = [v for v in tp.list_distance_models() if v.get("family") == lm.FAMILY]
        self._cache, self._pending, self._frame_cache = {}, set(), (None, None, None)
        self.heat, self.heat_range, self.heat_label, self.dots, self.picture = None, self.range_m, "map", None, None
        self._closed = False
        self.ready.connect(self._on_ready)

        side = QVBoxLayout()
        self.only_val = QCheckBox("Held-out frames only")
        self.only_val.setToolTip("The frames the network was not trained on (and the frames of a run you have not made yet, as the settings of the Model page split them).")
        self.only_val.setChecked(any(s == "val" for s in self.plan["assign"].values()))
        self.only_val.toggled.connect(lambda _c: self._fill_frames())
        self.frame_list = QListWidget()
        self.frame_list.currentItemChanged.connect(lambda *_a: self._refresh())
        side.addWidget(self.only_val)
        side.addWidget(self.frame_list, 1)
        left = QWidget()
        left.setLayout(side)

        self.source = QComboBox()
        self.source.addItem("Plain interpolation of the LiDAR dots (no network)", None)
        for v in self.models:
            self.source.addItem(f"Network: {v['file']}  ({lm.SIZE_NAMES.get(v.get('size'), v.get('size'))}, up to {(v.get('info') or {}).get('range_m', 0):g} m)", v["path"])
        i = self.source.findData(model_path) if model_path else -1
        self.source.setCurrentIndex(max(0, i))
        self.source.currentIndexChanged.connect(lambda _i: self._refresh())
        self.show_mode = QComboBox()
        for text, data in (("Heat map over the picture", "over"), ("Heat map", "heat"), ("Picture", "picture")):
            self.show_mode.addItem(text, data)
        self.show_mode.currentIndexChanged.connect(lambda _i: self._refresh())
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(10, 100)
        self.opacity.setValue(60)
        self.opacity.setFixedWidth(110)
        self.opacity.setToolTip("How much of the heat map shows over the picture.")
        self.opacity.valueChanged.connect(lambda _v: self._refresh())
        self.dots_box = QCheckBox("LiDAR dots")
        self.boxes_box = QCheckBox("Boxes with a distance")
        self.boxes_box.setToolTip("The boxes you gave a distance in the Annotator, with that distance.")
        self.dots_box.toggled.connect(lambda _c: self._refresh())
        self.boxes_box.toggled.connect(lambda _c: self._refresh())
        bar = QHBoxLayout()
        for w in (QLabel("Map from"), self.source, QLabel("Show"), self.show_mode, self.opacity, self.dots_box, self.boxes_box):
            bar.addWidget(w)
        bar.addStretch(1)

        self.canvas = LidarCanvas()
        self.canvas.hovered.connect(self._hover)
        self.legend = LegendBar()
        self.readout = QLabel("")
        self.readout.setMinimumHeight(20)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color: {ui_kit.MUTED};")
        right = QVBoxLayout()
        right.addLayout(bar)
        right.addWidget(self.canvas, 1)
        right.addWidget(self.legend)
        right.addWidget(self.readout)
        right.addWidget(self.status)
        right_w = QWidget()
        right_w.setLayout(right)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right_w)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 740])
        lay = QVBoxLayout(self)
        lay.addWidget(split)
        self._fill_frames()

    # ------------------------------------------------------------------ the frames
    def _fill_frames(self):
        self.frame_list.blockSignals(True)
        self.frame_list.clear()
        for f in self.plan["frames"]:
            side = self.plan["assign"].get(f.id)
            if self.only_val.isChecked() and side != "val":
                continue
            it = QListWidgetItem(f"{f.session}  #{f.index}   {SIDE_TEXT.get(side, side)}" + ("   annotated" if f.annotated else ""))
            it.setData(Qt.ItemDataRole.UserRole, f.id)
            self.frame_list.addItem(it)
        self.frame_list.blockSignals(False)
        if self.frame_list.count():
            self.frame_list.setCurrentRow(0)
        else:
            self._refresh()

    def current_frame(self):
        it = self.frame_list.currentItem()
        return self.frames.get(it.data(Qt.ItemDataRole.UserRole)) if it else None

    def _load(self, f):
        """The picture (H, W, 3) uint8, its dots and its boxes with a confirmed distance, kept for the frame that is shown."""
        if self._frame_cache[0] != f.id:
            from PIL import Image
            with Image.open(f.image) as im:
                pic = np.asarray(im.convert("RGB"))
            boxes = []
            H, W = pic.shape[:2]
            for r in le.box_rows(self.tp.lidar_data_project(), [f], {f.id: "val"}):
                x0, y0, x1, y1 = le.xyxy_of(r, W, H)
                boxes.append((x0, y0, x1, y1, r["truth"], r["cls"]))
            self._frame_cache = (f.id, pic, (lv.frame_dots(f, self.reader), boxes))
        _id, pic, (dots, boxes) = self._frame_cache
        return pic, dots, boxes

    # ------------------------------------------------------------------ what is shown
    def _refresh(self):
        f = self.current_frame()
        self.heat, self.dots, self.picture = None, None, None
        if f is None:
            self.canvas.set_content(None, 0, 0)
            self.status.setText("No frame to show." if not self.plan["frames"] else "No held-out frame: untick 'Held-out frames only' to see the others.")
            return
        try:
            pic, dots, boxes = self._load(f)
        except Exception as e:  # noqa: BLE001
            self.canvas.set_content(None, 0, 0)
            self.status.setText(f"This frame could not be read: {type(e).__name__}: {e}")
            return
        H, W = pic.shape[:2]
        self.dots, self.picture = dots, pic
        src = self.source.currentData()
        note = ""
        if src is None:
            w, h = ld.net_size(W, H, 320)
            self.heat = lv.interpolated_map(dots, W, H, w, h, self.range_m)
            self.heat_range, self.heat_label = self.range_m, "interpolation"
            note = "Plain interpolation of this frame's own LiDAR dots." if self.heat is not None else "This frame has no LiDAR dots, so there is no map."
        else:
            key = (src, os.path.getmtime(src) if os.path.exists(src) else 0, f.id)
            hit = self._cache.get(key)
            self.heat_label = "network"
            self.heat_range = float((lm.read_header(src) or {}).get("range_m") or self.range_m)
            if hit is None:
                self._start_predict(key, f, src)
                note = "Running the network on this picture ..."
            elif hit[0] is None:
                note = hit[1]
            else:
                self.heat, note = hit[0], "The network's map for this picture (it saw the picture only)."
        mode = self.show_mode.currentData()
        if self.heat is None or mode == "picture":
            img = pic
        elif mode == "heat":
            img = lv.colorize(self.heat, self.heat_range, blank=True)
        else:
            img = lv.blend(pic, lv.colorize(self.heat, self.heat_range, blank=True), self.opacity.value() / 100.0)
        self.canvas.show_dots, self.canvas.show_boxes = self.dots_box.isChecked(), self.boxes_box.isChecked()
        self.canvas.set_content(qimage_of(img), W, H, dots, boxes)
        self.legend.set_range(self.heat_range, lv.has_blank(self.heat))
        self.status.setText(note)
        self.readout.setText("")

    def _hover(self, x, y):
        f = self.current_frame()
        if f is None or self.picture is None or x < 0:
            self.readout.setText("")
            return
        H, W = self.picture.shape[:2]
        self.readout.setText(lv.readout(self.heat, self.dots, x, y, W, H, self.heat_range, self.heat_label))

    # ------------------------------------------------------------------ the network, in the training Python
    def _start_predict(self, key, f, model):
        if key in self._pending:
            return
        self._pending.add(key)
        python = self.python or tc.train_python()

        def run():
            try:
                m, msg = tc.lidar_predict(python, model, f.image, script=self.script)
            except Exception as e:  # noqa: BLE001
                m, msg = None, f"{type(e).__name__}: {e}"
            try:
                self.ready.emit((key, m, msg))
            except RuntimeError:                                        # (the window was closed meanwhile)
                pass
        threading.Thread(target=run, daemon=True).start()

    def _on_ready(self, res):
        key, m, msg = res
        self._pending.discard(key)
        self._cache[key] = (m, "" if m is not None else (msg or "The network gave no map."))
        f = self.current_frame()
        if not self._closed and f is not None and key[2] == f.id and self.source.currentData() == key[0]:
            self._refresh()

    def closeEvent(self, e):
        self._closed = True
        super().closeEvent(e)
