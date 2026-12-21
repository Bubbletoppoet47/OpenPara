import os, sys, runpy
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/home/claude/openpara", "/tmp/wear_rec/icons"]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit
runpy.run_path("/tmp/wear_rec/icons/ibeam.py")          # registers x_ibeam (3/4 view like the reference)
import oblique as ob
icon_kit.register({"x_ob_purple": (ob.oblique(web="a"), "ana")})
items = [("now: tab_solid", "tab_solid"), ("A: 3/4 view, like your picture", "x_ibeam"), ("B: front-on, I facing you", "x_ob_purple")]
cw, ch = 330, 215
img = QImage(cw * 3, ch, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
for i, (label, key) in enumerate(items):
    x = i * cw
    p.drawPixmap(x + 14, 14, 140, 140, icon_kit.pixmap(key, 140, ratio=2))
    p.drawPixmap(x + 176, 18, 64, 64, icon_kit.pixmap(key, 64, ratio=2))
    p.drawPixmap(x + 176, 100, 40, 40, icon_kit.pixmap(key, 40, ratio=2))
    p.drawPixmap(x + 226, 100, 24, 24, icon_kit.pixmap(key, 24, ratio=2))
    p.drawPixmap(x + 262, 100, 16, 16, icon_kit.pixmap(key, 16, ratio=2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x + 4, 172, cw - 8, 20), Qt.AlignmentFlag.AlignHCenter, label)
p.end(); img.save("/tmp/wear_rec/icons/b1_ibeam_options.png"); print("ok")
