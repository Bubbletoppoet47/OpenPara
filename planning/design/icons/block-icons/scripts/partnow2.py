import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
R = "/home/claude/openpara"
sys.path[:0] = [R]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit, icon_set
HEX = "M12 3l8 4.5v9L12 21l-8-4.5v-9z"
INNER = "M4 7.5l8 4.5 8-4.5M12 12v9"


def cube(w):
    return (f'<path class="b" style="stroke:none" d="{HEX}"/>'
            f'<path class="l" stroke-width="{w}" stroke-linejoin="round" stroke-linecap="round" fill="none" d="{INNER}"/>'
            f'<path class="l" stroke-width="{w}" stroke-linejoin="round" fill="none" d="{HEX}"/>')


OPT = [("current", None), ("no shadow, same line weight", cube(1.5)), ("no shadow, thin lines (new style)", cube(0.8))]
icon_kit.register({"pc1": (OPT[1][1], "feat"), "pc2": (OPT[2][1], "feat")})
keys = ["tab_part", "pc1", "pc2"]
cw = 300
img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, ((t, _), key) in enumerate(zip(OPT, keys)):
    x = i * cw
    p.drawPixmap(x + 20, 10, 260, 260, icon_kit.pixmap(key, 260, 2))
    p.drawPixmap(x + 90, 276, 24, 24, icon_kit.pixmap(key, 24, 2)); p.drawPixmap(x + 130, 284, 16, 16, icon_kit.pixmap(key, 16, 2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b9_part_b.png"); print("ok")
