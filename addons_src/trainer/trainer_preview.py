"""trainer_preview.py - the sample window beside the Trainer's distortion settings.

It draws a made-up scene (lidar_distort.sample_scene: sky, ground, a brick wall, a tree, a red block, a checker patch, fine lines; never one of your pictures) four ways: as it is, with every
setting at its "from" end, with every setting at its "to" end, and as one random draw from the ranges (the button draws another).  The pictures are made by the same functions training uses
(lidar_distort.apply), so what shows here is what the network is given.  Qt, no PyTorch.
"""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import QGridLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import trainer_core as tc
import ui_kit

SHOWN = (160, 120)                                  # what the thumbnails measure on the screen (the scene itself is the network's 320 x 240, shown at half size)
CAPTIONS = (("original", "As it is"), ("from", "At the \"from\" values"), ("to", "At the \"to\" values"), ("random", "One random draw"))


def to_pixmap(arr):
    """A uint8 (h, w, 3) picture as a QPixmap of the size the window shows it at."""
    h, w, _c = arr.shape
    img = QImage(arr.tobytes(), w, h, 3 * w, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(img).scaled(SHOWN[0], SHOWN[1], Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


class DistortionPreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.cfg = None
        self.seed = 0
        self.lx = tc.lidar_distort()
        self.scene = self.lx.sample_scene(320, 240)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        head = QLabel("Sample")
        head.setStyleSheet(f"color:{ui_kit.INK}; font-weight:600;")
        v.addWidget(head)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.pics, self.caps = {}, {}
        for i, (key, text) in enumerate(CAPTIONS):
            pic = QLabel()
            pic.setFixedSize(SHOWN[0], SHOWN[1])
            pic.setStyleSheet(f"border:1px solid {ui_kit.LINE};")
            cap = ui_kit.note(text)
            cell = QVBoxLayout()
            cell.setSpacing(2)
            cell.addWidget(pic)
            cell.addWidget(cap)
            grid.addLayout(cell, i // 1, 0)
            self.pics[key], self.caps[key] = pic, cap
        v.addLayout(grid)
        self.again = QPushButton("Draw another")
        self.again.clicked.connect(self.draw_another)
        v.addWidget(self.again)
        self.note = ui_kit.note("")
        self.note.setFixedWidth(SHOWN[0] + 4)
        v.addWidget(self.note)
        v.addStretch(1)
        self.setFixedWidth(SHOWN[0] + 8)
        self.render()

    def set_config(self, cfg, note=""):
        """cfg: lidar_distort.clean's answer, or None when distortions are off (all four show the scene as it is).  note: a line under the pictures."""
        self.cfg = cfg
        self.note.setText(note)
        self.render()

    def draw_another(self):
        self.seed += 1
        self.render()

    def render(self):
        for key, _text in CAPTIONS:
            self.pics[key].setPixmap(to_pixmap(self.lx.preview(self.cfg, key, self.scene, self.seed)))
        self.again.setEnabled(self.cfg is not None)
