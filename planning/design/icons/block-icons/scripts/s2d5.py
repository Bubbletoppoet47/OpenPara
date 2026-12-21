import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from s2d3 import *
s = svg(PUR, M1)
img = QImage(520, 440, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
p.drawImage(10, 0, px(s, 400, 1))
y = 20
for sz in (96, 64, 40, 24, 16):
    p.drawImage(300, y, px(s, sz, 1)); y += sz + 16
p.setPen(QColor("#10204d")); p.drawText(QRect(0, 410, 520, 24), Qt.AlignmentFlag.AlignHCenter, "2D Static Structural: purple, M1 triangles, black lines")
p.end(); img.save("/tmp/wear_rec/icons/b4_static2d_e.png"); print("ok")
