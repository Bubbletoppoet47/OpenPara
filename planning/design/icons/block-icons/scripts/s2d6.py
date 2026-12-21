import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from s2d3 import *


def svg3(fill, md, mw):
    out = f'<path d="{OD}" fill="{fill}" stroke="none"/>'
    out += f'<path d="{md}" fill="none" stroke="{INK}" stroke-width="{mw}" stroke-linecap="round"/>'
    out += f'<path d="{OD}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">{out}</svg>'


OPT = [(w, svg3(PUR, M1, w)) for w in (0.3, 0.22, 0.16, 0.11)]
labels = ["inner lines 0.30 (same width, now fully black)", "inner lines 0.22", "inner lines 0.16", "inner lines 0.11"]
cw = 230
img = QImage(cw * 4, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
for i, ((w, s), t) in enumerate(zip(OPT, labels)):
    x = i * cw
    p.drawImage(x + 10, 0, px(s, 250, 1))
    p.drawImage(x + 80, 252, px(s, 24, 1)); p.drawImage(x + 120, 260, px(s, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x + 8, 304, cw - 16, 30), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, t)
p.end(); img.save("/tmp/wear_rec/icons/b4_static2d_f.png"); print("ok")
