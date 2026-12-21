import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
R = "/home/claude/openpara"
sys.path[:0] = [R, "/tmp/wear_rec/icons"]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit


def members(d):
    return (f'<path class="l" stroke-width="2.9" stroke-linecap="round" stroke-linejoin="round" fill="none" d="{d}"/>'
            f'<path class="n" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" fill="none" d="{d}"/>')


def node(x, y, r=1.25):
    return f'<circle class="a" cx="{x}" cy="{y}" r="{r}"/>'


def arrow(x, y0, y1):
    return (f'<path class="l" stroke-width="1.1" stroke-linecap="round" d="M{x} {y0}V{y1 - 1.2}"/>'
            f'<path class="k" style="stroke:none" d="M{x} {y1}l-1.7-2.8h3.4z"/>')


def pin(x, y, w=2.6, h=4.4):
    return f'<path class="b" d="M{x} {y}l{-w} {h}h{2 * w}z"/><path class="l" stroke-width="1.1" stroke-linecap="round" d="M{x - w - 1.2} {y + h + 0.9}h{2 * w + 2.4}"/>'


# A: simply supported beam, four elements, load at the middle node
A = (members("M3.5 11H20.5") + pin(3.5, 12.4) + pin(20.5, 12.4) + arrow(12, 2.6, 9.4) + "".join(node(x, 11) for x in (3.5, 7.75, 12, 16.25, 20.5)))
# B: Warren truss on two supports
Bn = [(3.5, 16), (12, 16), (20.5, 16), (7.75, 8.5), (16.25, 8.5)]
B = (members("M3.5 16H20.5M7.75 8.5H16.25M3.5 16L7.75 8.5L12 16L16.25 8.5L20.5 16") + pin(3.5, 17.2, 2.4, 3.6) + pin(20.5, 17.2, 2.4, 3.6) + "".join(node(x, y) for x, y in Bn))
# C: cantilever, wall at the left, load at the tip
wall = ('<path class="b" d="M2 3.5h2.6v16H2z"/><path class="l" stroke-width="0.9" stroke-linecap="round" d="M4.6 6.5L2 9.1M4.6 10.5L2 13.1M4.6 14.5L2 17.1"/>')
C = (wall + members("M4.6 11.5H20") + arrow(20, 3, 9.4) + "".join(node(x, 11.5) for x in (9.4, 14.7, 20)))
OPT = [("A  simply supported beam", A), ("B  truss", B), ("C  cantilever", C)]
icon_kit.register({"d1" + k[0]: (v, "ana") for k, v in OPT})
if __name__ == "__main__":
    cw = 300
    img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (t, _) in enumerate(OPT):
        key = "d1" + t[0]; x = i * cw
        p.drawPixmap(x + 20, 10, 260, 260, icon_kit.pixmap(key, 260, 2))
        p.drawPixmap(x + 90, 276, 24, 24, icon_kit.pixmap(key, 24, 2)); p.drawPixmap(x + 130, 284, 16, 16, icon_kit.pixmap(key, 16, 2))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b7_beam1d_a.png"); print("ok")
