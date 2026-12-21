import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from fluid2 import *
OPT = {
 "a": ("a  thickness 1.7  (as 2)", waves_svg(11.0, 22.0, (12.6, 16.0, 19.4), 0.9, 5.5, 1.7, halo=0.55)),
 "b": ("b  thickness 1.4", waves_svg(10.6, 22.0, (12.9, 16.2, 19.5), 0.85, 5.7, 1.4, halo=0.5)),
 "c": ("c  thickness 1.15", waves_svg(10.6, 22.0, (13.0, 16.3, 19.6), 0.8, 5.7, 1.15, halo=0.45)),
}
for k_ in OPT:
    icon_kit.register({"f3" + k_ + "_beam": (BEAM, "ana")})
cw = 300
img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (k_, (t, svg)) in enumerate(OPT.items()):
    key = "f3" + k_; x = i * cw
    p.drawPixmap(x + 20, 10, 260, 260, compw(key, svg, 260, 2))
    p.drawPixmap(x + 90, 276, 24, 24, compw(key, svg, 24, 2)); p.drawPixmap(x + 130, 284, 16, 16, compw(key, svg, 16, 2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b3_fluid3d_c.png"); print("ok")
