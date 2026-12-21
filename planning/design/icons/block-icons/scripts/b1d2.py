import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from b1d1 import *
LW = 'stroke-width="0.8" stroke-linejoin="round" stroke-linecap="round"'


def members(d):
    return (f'<path class="l" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" fill="none" d="{d}"/>'
            f'<path class="n" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round" fill="none" d="{d}"/>')


def node(x, y, r=1.15):
    return f'<circle class="a" style="stroke:none" cx="{x}" cy="{y}" r="{r}"/><circle class="l" {LW} cx="{x}" cy="{y}" r="{r}"/>'


def arrow(x, y0, y1):
    return (f'<path class="l" stroke-width="1.0" stroke-linecap="round" d="M{x} {y0}V{y1 - 1.4}"/>'
            f'<path class="k" style="stroke:none" d="M{x} {y1}l-1.5-2.6h3z"/>')


def pin(x, y, w=2.2, h=3.6):
    t = f"M{x} {y}l{-w} {h}h{2 * w}z"
    return (f'<path class="b" style="stroke:none" d="{t}"/><path class="l" {LW} d="{t}"/>'
            f'<path class="l" {LW} d="M{x - w - 1.0} {y + h + 0.7}h{2 * w + 2.0}"/>')


def box(d):
    return f'<path class="b" style="stroke:none" d="{d}"/><path class="l" {LW} d="{d}"/>'


A = (members("M3.5 11H20.5") + pin(3.5, 12.4) + pin(20.5, 12.4) + arrow(12, 3.0, 9.4) + "".join(node(x, 11) for x in (3.5, 7.75, 12, 16.25, 20.5)))
B = (members("M3.5 16H20.5M7.75 8.5H16.25M3.5 16L7.75 8.5L12 16L16.25 8.5L20.5 16") + pin(3.5, 17.2, 2.1, 3.4) + pin(20.5, 17.2, 2.1, 3.4) + "".join(node(x, y) for x, y in Bn))
wall = box("M2 4h2.6v15H2z") + f'<path class="l" stroke-width="0.7" stroke-linecap="round" d="M4.6 7L2 9.6M4.6 11L2 13.6M4.6 15L2 17.6"/>'
C = (wall + members("M4.6 11.5H20") + arrow(20, 3.5, 9.6) + "".join(node(x, 11.5) for x in (9.4, 14.7, 20)))
OPT2 = [("A  simply supported beam", A), ("B  truss", B), ("C  cantilever", C)]
icon_kit._SHAPES.pop("d2A", None)
icon_kit.register({"d2" + k[0]: (v, "ana") for k, v in OPT2})
cw = 300
img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (t, _) in enumerate(OPT2):
    key = "d2" + t[0]; x = i * cw
    p.drawPixmap(x + 20, 10, 260, 260, icon_kit.pixmap(key, 260, 2))
    p.drawPixmap(x + 90, 276, 24, 24, icon_kit.pixmap(key, 24, 2)); p.drawPixmap(x + 130, 284, 16, 16, icon_kit.pixmap(key, 16, 2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b7_beam1d_b.png"); print("ok")
