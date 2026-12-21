import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
R = "/home/claude/openpara"
sys.path[:0] = [R, os.path.join(R, "dev_addons/workbench")]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit, icon_set, wb_kit
print("ready", wb_kit.ready())
img = QImage(560, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
p.drawPixmap(20, 10, 300, 300, icon_kit.pixmap("wb_circuits", 300, 2))
y = 10
for sz in (96, 64, 40, 24, 16):
    p.drawPixmap(380, y, sz, sz, icon_kit.pixmap("wb_circuits", sz, 2)); y += sz + 8
p.setPen(QColor("#10204d")); p.drawText(QRect(0, 312, 560, 24), Qt.AlignmentFlag.AlignHCenter, "current Circuits icon (wb_circuits)")
p.end(); img.save("/tmp/wear_rec/icons/b15_circuits_now.png"); print("ok")
