import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from asm2 import TEAL, BODY, PALE, INK, px, QImage, QPainter, QColor, QFont, QRect, Qt
O = f'stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"'


def sq(x, y, s, fill, rx=0):
    return f'<rect x="{x}" y="{y}" width="{s}" height="{s}" rx="{rx}" fill="{fill}" {O}/>'


def svg(inner):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">{inner}</svg>'


def pin(x, y, r=1.15):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="#ffffff" {O}/>'


S = 8
A = svg(sq(4, 4, S, TEAL) + sq(4, 12, S, BODY) + sq(12, 12, S, PALE))
B = A[:-6] + pin(8, 12) + pin(16, 12) + "</svg>"
# C: two links joined by a pivot, as the current icon, in the new colours
C = svg(f'<g transform="rotate(-35 12 12)"><rect x="1.6" y="9.1" width="11.2" height="5.8" rx="2.9" fill="{BODY}" {O}/><rect x="11.2" y="9.1" width="11.2" height="5.8" rx="2.9" fill="{TEAL}" {O}/></g>' + pin(12, 12, 1.5))
OPT = [("A  the stair of blocks, flat", A), ("B  same, with pin joints", B), ("C  two links on a pivot", C)]
cw = 300
img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (t, s) in enumerate(OPT):
    x = i * cw
    p.drawImage(x + 20, 10, px(s, 260, 1))
    p.drawImage(x + 90, 276, px(s, 24, 1)); p.drawImage(x + 130, 284, px(s, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b11_assembly2d_a.png"); print("ok")
