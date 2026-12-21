import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from thermal4 import *
opts = [(1.5, "o15", "overlap 1.5  (as sent)"), (2.5, "o25", "overlap 2.5"), (3.5, "o35", "overlap 3.5")]
for ov, key, t in opts:
    box = build(0.60, key, overlap=ov)
cw = 300
img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (ov, key, t) in enumerate(opts):
    x = i * cw
    p.drawPixmap(x + 20, 10, 260, 260, comp2(key, 260, 2))
    p.drawPixmap(x + 90, 276, 24, 24, comp2(key, 24, 2)); p.drawPixmap(x + 130, 284, 16, 16, comp2(key, 16, 2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b2_thermal3d_e.png"); print("ok")
