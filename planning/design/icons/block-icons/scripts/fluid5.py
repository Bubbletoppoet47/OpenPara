import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from fluid4 import *

def make(S, key):
    sw, amp, wl, gap, span = 1.15 * S, 0.8 * S, 5.7 * S, 3.3 * S, 11.4 * S
    cxm = (X0 + X1) / 2                      # keep the waves centred where the 0.75 version was
    x0, x1 = cxm - span / 2, cxm + span / 2
    yl = 20.93 - BORDER - sw / 2 - amp
    ys = (yl - 2 * gap, yl - gap, yl)
    svg = waves_b(x0, x1, ys, amp, wl, sw, BORDER)
    icon_kit.register({key + "_beam": (BEAM, "ana")})
    return svg

sizes = (0.7, 0.6, 0.5, 0.4)
svgs = {s: make(s, "f5_%d" % round(s * 10)) for s in sizes}
cw = 230
img = QImage(cw * 4, 300, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, s in enumerate(sizes):
    key = "f5_%d" % round(s * 10); x = i * cw
    p.drawPixmap(x + 15, 8, 200, 200, compw(key, svgs[s], 200, 2))
    p.drawPixmap(x + 70, 214, 24, 24, compw(key, svgs[s], 24, 2)); p.drawPixmap(x + 110, 222, 16, 16, compw(key, svgs[s], 16, 2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 258, cw, 24), Qt.AlignmentFlag.AlignHCenter, "waves at %.1f" % s)
p.end(); img.save("/tmp/wear_rec/icons/b3_fluid3d_e.png"); print("ok")
