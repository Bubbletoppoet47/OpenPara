import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
import b1d2 as m
from b1d2 import *


def mem(d):
    return (f'<path class="l" stroke-width="3.0" stroke-linecap="round" stroke-linejoin="round" fill="none" d="{d}"/>'
            f'<path class="n" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none" d="{d}"/>')


def nd(x, y, r=1.7):
    return node(x, y, r)


S = {}
S["1"] = ("1  one element", mem("M4 12H20") + nd(4, 12) + nd(20, 12))
S["2"] = ("2  one element, slanted", mem("M5 18.5L19 5.5") + nd(5, 18.5) + nd(19, 5.5))
S["3"] = ("3  three-bar truss", mem("M4 18.5H20L12 5.5z") + nd(4, 18.5) + nd(20, 18.5) + nd(12, 5.5))
S["4"] = ("4  chain of elements", mem("M3.5 15L9.5 9L14.5 13L20.5 7") + "".join(nd(x, y, 1.6) for x, y in ((3.5, 15), (9.5, 9), (14.5, 13), (20.5, 7))))
S["5"] = ("5  two-bar frame with a load", mem("M4 19L12 9.5L20 19") + nd(4, 19) + nd(20, 19) + nd(12, 9.5) + arrow(12, 1.8, 6.6))
S["6"] = ("6  beam, one support, one load", mem("M4.5 12H19.5") + pin(4.5, 13.4, 2.4, 4.0) + nd(4.5, 12) + nd(19.5, 12) + arrow(19.5, 2.6, 8.8))
icon_kit.register({"d3" + k: (v[1], "ana") for k, v in S.items()})
cw = 230
img = QImage(cw * 3, 660, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (k, (t, _)) in enumerate(S.items()):
    key = "d3" + k; x = (i % 3) * cw; y = (i // 3) * 330
    p.drawPixmap(x + 15, y + 5, 200, 200, icon_kit.pixmap(key, 200, 2))
    p.drawPixmap(x + 60, y + 215, 24, 24, icon_kit.pixmap(key, 24, 2)); p.drawPixmap(x + 100, y + 223, 16, 16, icon_kit.pixmap(key, 16, 2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 262, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b7_beam1d_c.png"); print("ok")
