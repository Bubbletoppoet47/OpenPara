"""wb_testing_view.py - what the Model testing window shows of a LiDAR network.

    LayerBar     over the picture: Camera, Heat map, LiDAR dots, Error (each on or off), how much of the picture the heat map covers, and the colour legend of the heat map
    LayerCanvas  the Analyse tab's picture with those layers: the camera and the heat map are one picture (wb_testing_lidar.compose), the LiDAR dots and the boxes are the Analyse
                 tab's own, and the Error layer ringed over them: each dot teal when the network is within the tolerance there, orange when it is not
    DotPane      the numbers of the dot test: the share of dots within the tolerance, the error by distance range, and the pictures where it did worst (a click goes to the picture)

The layers only change what is seen: the network is run once and its maps are kept (wb_testing_lidar.MapRun), so switching a layer, moving the tolerance or the slider never runs it again.
"""
import numpy as np
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PyQt6.QtWidgets import QHBoxLayout, QHeaderView, QLabel, QPushButton, QSlider, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget

import annotator_analyse as ana
import wb_testing_lidar as wtl

LAYERS = (("camera", "Camera", "The camera picture. Switch it off to see the heat map or the dots on a plain dark ground."),
          ("heat", "Heat map", "The network's depth map over the picture. It is there once a network has been run on this session: press Run dot test, or Run analysis with a network chosen."),
          ("dots", "LiDAR dots", "The LiDAR returns (the Test page's Dots in boxes / All dots say which ones)."),
          ("error", "Error", "Each LiDAR dot coloured by how well the network did there: teal when within the tolerance, orange when not (needs a network that has been run)."))
CHIP = ("QPushButton{padding:3px 11px; border:1px solid #4a5160; border-radius:11px; color:#e6e9ee; background:transparent;}"
        "QPushButton:checked{background:#e6e9ee; color:#1b1f25; font-weight:600;}"
        "QPushButton:disabled{color:#5b6372; border-color:#3a404c;}")
GOOD, BAD = "#0e9488", "#e0702f"                                        # within the tolerance / outside it (the palette's teal, and the Analyse tab's fail colour)


def qimage_rgb(arr):
    """An (H, W, 3) uint8 array as a QImage that owns its pixels."""
    arr = np.ascontiguousarray(arr, np.uint8)
    h, w = arr.shape[:2]
    return QImage(arr.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


def rgb_of(qimg):
    """A QImage as an (H, W, 3) uint8 array."""
    q = qimg.convertToFormat(QImage.Format.Format_RGB888)
    w, h, bpl = q.width(), q.height(), q.bytesPerLine()
    ptr = q.constBits()
    ptr.setsize(h * bpl)
    return np.frombuffer(ptr, np.uint8).reshape(h, bpl)[:, :w * 3].reshape(h, w, 3).copy()


class LegendStrip(QWidget):
    """The colours of the heat map, near on the left, with the distances they mean."""

    def __init__(self):
        super().__init__()
        self.range_m = 30.0
        self.setFixedHeight(30)
        self.setMinimumWidth(190)

    def set_range(self, range_m):
        if range_m and abs(float(range_m) - self.range_m) > 1e-9:
            self.range_m = float(range_m)
            self.update()

    def paintEvent(self, _e):
        import lidar_view as lv
        p = QPainter(self)
        w = max(self.width() - 2, 10)
        strip = lv.legend_strip(self.range_m, w)
        p.drawImage(QRectF(1, 2, w, 10), qimage_rgb(strip))
        f = QFont(p.font())
        f.setPixelSize(9)
        p.setFont(f)
        p.setPen(QColor("#aeb6c4"))
        for t, label in lv.ticks(self.range_m):
            x = 1 + t * w
            p.drawLine(int(x), 12, int(x), 15)
            text = label if t < 1.0 else f"{self.range_m:g}+"
            tw = p.fontMetrics().horizontalAdvance(text)
            p.drawText(int(min(max(x - tw / 2, 0), self.width() - tw)), 27, text)
        p.end()


class LayerBar(QWidget):
    """Over the picture of the Analyse tab."""

    def __init__(self, on_change):
        super().__init__()
        self.on_change = on_change
        self.setStyleSheet("LayerBar{background:#1b1f25;} QLabel{color:#aeb6c4;}")
        self.setAutoFillBackground(True)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 6, 12, 6)
        row.setSpacing(8)
        lab = QLabel("Show")
        row.addWidget(lab)
        self.buttons = {}
        for key, text, tip in LAYERS:
            b = QPushButton(text)
            b.setCheckable(True)
            b.setChecked(key in ("camera", "dots"))
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setStyleSheet(CHIP)
            b.setToolTip(tip)
            b.toggled.connect(lambda _on, self=self: self.on_change())
            row.addWidget(b)
            self.buttons[key] = b
        row.addSpacing(10)
        self.cover_label = QLabel("Heat map covers")
        row.addWidget(self.cover_label)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(10, 100)
        self.slider.setValue(60)
        self.slider.setFixedWidth(90)
        self.slider.setToolTip("How much of the camera picture the heat map covers (all of it is shown when the camera is off).")
        self.slider.valueChanged.connect(lambda _v, self=self: self.on_change())
        row.addWidget(self.slider)
        self.legend = LegendStrip()
        row.addWidget(self.legend)
        self.note = QLabel("")
        row.addWidget(self.note, 1)

    def checked(self, key):
        return self.buttons[key].isChecked()

    def alpha(self):
        return self.slider.value() / 100.0

    def set_maps(self, available, range_m=None, text=""):
        """The Heat map and Error layers need maps: they are there or not."""
        for k in ("heat", "error"):
            self.buttons[k].setEnabled(bool(available))
        self.slider.setEnabled(bool(available))
        self.legend.setVisible(bool(available))
        if available and range_m:
            self.legend.set_range(range_m)
        self.note.setText(text)


class LayerCanvas(ana.AnalysisCanvas):
    """The Analyse tab's picture, with the layers of the window (`win`) under and over its dots and boxes."""

    def __init__(self, tab, win):
        super().__init__(tab)
        self.win = win

    def paintEvent(self, _e):
        t, win = self.tab, self.win
        qimg = t.frame_image(t.cur)
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#23272e"))
        if qimg is None:
            p.setPen(QColor("#aeb6c4"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Open a session folder (Open session…) to see its photos here.\nOr try the example.")
            p.end()
            return
        self._rect = self.fit_rect(qimg)
        shown = win.layer_image(t.cur, qimg)
        ana.paint_frame(p, self._rect, shown, t.frame_points(t.cur), ana.kept_boxes(t.analysis, t.cur, t.settings), t.settings, t.region, t.dots if win.layer_on("dots") else None, t.sel)
        win.paint_errors(p, self._rect, shown, t.cur)
        p.end()


class DotPane(QWidget):
    """The dot test in numbers."""

    def __init__(self, on_frame, on_export, on_pdf=None):
        super().__init__()
        self.on_frame = on_frame
        self.setMinimumWidth(300)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)
        head = QLabel("LIDAR DOT TEST")
        head.setStyleSheet(ana.HEADING)
        v.addWidget(head)
        self.what = QLabel("")
        self.what.setWordWrap(True)
        self.what.setStyleSheet(f"color:{ana.MUTED};")
        v.addWidget(self.what)
        self.big = QLabel("")
        self.big.setTextFormat(Qt.TextFormat.RichText)
        self.big.setWordWrap(True)
        v.addWidget(self.big)
        self.small = QLabel("")
        self.small.setWordWrap(True)
        v.addWidget(self.small)
        self.note = QLabel(wtl.SESSION_NOTE)
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"color:{ana.MUTED}; font-size:11px;")
        v.addWidget(self.note)
        h2 = QLabel("BY DISTANCE RANGE")
        h2.setStyleSheet(ana.HEADING)
        v.addWidget(h2)
        self.ranges = self._table(["Range", "Dots", "Within", "Median", "Mean (m)"])
        v.addWidget(self.ranges, 2)
        h3 = QLabel("WORST PICTURES")
        h3.setStyleSheet(ana.HEADING)
        v.addWidget(h3)
        self.worst = self._table(["Picture", "Dots", "Within", "Median"])
        hh = self.worst.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)                     # (the picture's name is the long one)
        for c in (1, 2, 3):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.worst.cellClicked.connect(self._clicked)
        v.addWidget(self.worst, 3)
        self.export_btn = QPushButton("Export dot test (CSV)…")
        self.export_btn.clicked.connect(lambda _c=False: on_export())
        v.addWidget(self.export_btn)
        self.pdf_btn = QPushButton("Export report (PDF)…")
        self.pdf_btn.setToolTip("A report of the dot test: the numbers, charts, the pictures where it did worst and best, what to work on next.")
        if on_pdf is not None:
            self.pdf_btn.clicked.connect(lambda _c=False: on_pdf())
        else:
            self.pdf_btn.hide()
        v.addWidget(self.pdf_btn)
        self._rows = []
        self.clear()

    @staticmethod
    def _table(cols):
        t = QTableWidget(0, len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.verticalHeader().hide()
        t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        t.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        return t

    @staticmethod
    def _pct(v):
        return "-" if v is None else f"{100 * v:.0f} %"

    def clear(self):
        self.what.setText("Not run yet. Choose a LiDAR network in the list on the left, open a session, and press Run dot test (Test page).")
        self.big.setText("")
        self.small.setText("")
        self.ranges.setRowCount(0)
        self.worst.setRowCount(0)
        self._rows = []
        self.export_btn.setEnabled(False)
        self.pdf_btn.setEnabled(False)

    def set_result(self, dt, tol, names=None):
        s = dt.summary(tol)
        self.what.setText(f"{dt.label} on {dt.session_name}")
        if not s["dots"]:
            self.big.setText("<b>No LiDAR dots to compare with.</b>")
            self.small.setText("The session has no depth pictures, or the network gave no maps.")
            self.ranges.setRowCount(0)
            self.worst.setRowCount(0)
            self.export_btn.setEnabled(False)
            self.pdf_btn.setEnabled(False)
            return
        self.big.setText(f"<span style='font-size:26px; font-weight:600;'>{self._pct(s['within'])}</span> of {s['dots']:,} dots are within ±{wtl.tol_text(tol)}")
        self.small.setText(f"Median error {self._pct(s['median_rel'])}   ·   mean error {s['mae_m']:.2f} m   ·   {s['frames']} of {s['pictures']} pictures had dots")
        rows = [b for b in s["bins"] if b["n"]]
        self.ranges.setRowCount(len(rows))
        for r, b in enumerate(rows):
            for c, text in enumerate([b["name"], f"{b['n']:,}", self._pct(b["within"]), self._pct(b["median_rel"]), f"{b['mae_m']:.2f}"]):
                self.ranges.setItem(r, c, QTableWidgetItem(text))
        self._rows = dt.worst(tol, 12, names)
        self.worst.setRowCount(len(self._rows))
        for r, w in enumerate(self._rows):
            for c, text in enumerate([f"{w['frame']}" + (f"  {w['image']}" if w["image"] else ""), f"{w['dots']:,}", self._pct(w["within"]), self._pct(w["median_rel"])]):
                self.worst.setItem(r, c, QTableWidgetItem(text))
        self.export_btn.setEnabled(True)
        self.pdf_btn.setEnabled(True)

    def _clicked(self, row, _col):
        if 0 <= row < len(self._rows):
            self.on_frame(self._rows[row]["frame"] - 1)
