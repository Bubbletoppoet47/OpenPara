import sys, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons", "/home/claude/openpara", "/home/claude/openpara/dev_addons/workbench"]
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
import icon_kit, icon_set, wb_kit; wb_kit.ready()
from PyQt6.QtGui import QImage, QPainter, QColor
img = QImage(560, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img)
for i, key in enumerate(["wb_annotator", "tab_annotator"]):
    try:
        pm = icon_kit.pixmap(key, 260, 1); p.drawPixmap(10 + i * 280, 10, 260, 260, pm)
        p.drawPixmap(100 + i * 280, 285, 24, 24, icon_kit.pixmap(key, 24, 1)); p.drawPixmap(140 + i * 280, 292, 16, 16, icon_kit.pixmap(key, 16, 1)); print(key, "ok")
    except Exception as e: print(key, "ERR", e)
p.end(); img.save("/tmp/wear_rec/icons/b21_annotator_now.png")
