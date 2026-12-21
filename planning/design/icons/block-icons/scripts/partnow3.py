import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
import partnow2 as pn
import thermal3 as t3
from thermal3 import light2, KEY4
icon_kit = pn.icon_kit
icon_kit.register({"st3d": (light2.lit2(KEY4, fit=16.5, center=(12.0, 11.9))[0], "ana")})
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect
OPT = [("Part cube, no shadow, thin lines", "pc2"), ("3D Static Structural (for line weight)", "st3d")]
cw = 330
img = QImage(cw * 2, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (t, key) in enumerate(OPT):
    x = i * cw
    p.drawPixmap(x + 30, 10, 260, 260, icon_kit.pixmap(key, 260, 2))
    p.drawPixmap(x + 110, 276, 24, 24, icon_kit.pixmap(key, 24, 2)); p.drawPixmap(x + 150, 284, 16, 16, icon_kit.pixmap(key, 16, 2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b9_part_c.png"); print("ok")
