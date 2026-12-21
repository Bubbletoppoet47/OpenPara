import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from b1d3 import mem, nd, icon_kit, QImage, QPainter, QColor, QFont, QRect, Qt, node
import b1d2


def memt(d, o=2.4, i=1.35):
    return (f'<path class="l" stroke-width="{o}" stroke-linecap="round" stroke-linejoin="round" fill="none" d="{d}"/>'
            f'<path class="n" stroke-width="{i}" stroke-linecap="round" stroke-linejoin="round" fill="none" d="{d}"/>')


def ibeam1d(xl, xm, xr, yt, yb, r, web_mid=False, o=2.4, i=1.35):
    d = f"M{xl} {yt}H{xr}M{xl} {yb}H{xr}M{xm} {yt}V{yb}"
    nodes = [(xl, yt), (xm, yt), (xr, yt), (xl, yb), (xm, yb), (xr, yb)]
    if web_mid: nodes.append((xm, (yt + yb) / 2))
    return memt(d, o, i) + "".join(node(x, y, r) for x, y in nodes)


OPT = [
 ("A  true section proportions", ibeam1d(9.2, 12, 14.8, 2.6, 21.4, 1.0, o=2.2, i=1.2)),
 ("B  wider", ibeam1d(5.5, 12, 18.5, 3.2, 20.8, 1.5, o=3.0, i=1.8)),
 ("C  wider, web in two elements", ibeam1d(5.5, 12, 18.5, 3.2, 20.8, 1.5, web_mid=True, o=3.0, i=1.8)),
]
icon_kit.register({"d4" + t[0]: (v, "ana") for t, v in OPT})
cw = 300
img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (t, _) in enumerate(OPT):
    key = "d4" + t[0]; x = i * cw
    p.drawPixmap(x + 20, 10, 260, 260, icon_kit.pixmap(key, 260, 2))
    p.drawPixmap(x + 90, 276, 24, 24, icon_kit.pixmap(key, 24, 2)); p.drawPixmap(x + 130, 284, 16, 16, icon_kit.pixmap(key, 16, 2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b7_beam1d_d.png"); print("ok")
