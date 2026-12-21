import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from s2d3 import *

BLUE = icon_kit._tone("feat")["acc"]
G_TL = grad([(0, TEAL), (1, MESH_LT)])
G_TM = grad([(0, TEAL), (1, "#2a7fa8")])
G_LP = grad([(0, MESH_LT), (1, "#6f8fe0")])
K = dict(mesh_col=INK, mesh_op=0.9)
OPT = [
 ("1  logo teal", svg2(TEAL, M1, INK, 0.9)),
 ("2  logo light blue", svg2(MESH_LT, M1, INK, 0.9)),
 ("3  logo pale", svg2(PALE, M1, INK, 0.9)),
 ("4  gradient teal to light blue", svg2("url(#g)", M1, INK, 0.9, G_TL)),
 ("5  gradient teal to mid blue", svg2("url(#g)", M1, INK, 0.9, G_TM)),
 ("6  family blue", svg2(BLUE, M1, INK, 0.9)),
]
cw = 170
img = QImage(cw * 6, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
for i, (t, s) in enumerate(OPT):
    x = i * cw
    p.drawImage(x + 10, 0, px(s, 250, 1))
    p.drawImage(x + 40, 252, px(s, 24, 1)); p.drawImage(x + 80, 260, px(s, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 304, cw, 30), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, t)
p.end(); img.save("/tmp/wear_rec/icons/b4_static2d_d.png"); print("ok")
