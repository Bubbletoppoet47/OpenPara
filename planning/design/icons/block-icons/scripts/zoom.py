import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/home/claude/openpara", "/tmp/wear_rec/icons"]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor
from PyQt6.QtCore import Qt
app = QApplication([])
import icon_kit
import runpy
ns = runpy.run_path("/tmp/wear_rec/icons/ibeam.py")
keys = ["x_ibeam", "x_ibeam_plain"]
img = QImage(1180, 380, QImage.Format.Format_ARGB32); img.fill(QColor("#ffffff"))
p = QPainter(img)
x = 10
for k in keys:
    p.drawPixmap(x, 10, 360, 360, icon_kit.pixmap(k, 360, ratio=1)); x += 380
    for s in (24, 16):
        im = icon_kit.image(k, s, 1).scaled(s * 8, s * 8, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
        p.drawImage(x, 10 if s == 24 else 214, im)
    x += 200
p.end(); img.save("/tmp/wear_rec/icons/b1_ibeam_zoom.png")
