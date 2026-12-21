import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from th2d3 import *
BT = [19.7, 20.3, 20.93, 21.7, 22.5, 23.3]
OV = [1.75, 2.25]
cw, ch = 180, 250
img = QImage(cw * 6, ch * 2 + 10, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
for r, ov in enumerate(OV):
    for c, bt in enumerate(BT):
        key = "t2q_%d_%d" % (r, c)
        sec = build3(ov, bt, key)
        x, y = c * cw, r * ch
        p.drawImage(x + 5, y, comp(key, sec, 170, 1))
        note = "  (as before)" if abs(bt - 20.93) < 0.01 else ("  (level with section end)" if bt == 22.5 else "")
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 175, cw, 34), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, "overlap %.2f, bottom %.1f%s" % (ov, bt, note))
        p.drawImage(x + 60, y + 214, comp(key, sec, 24, 1)); p.drawImage(x + 100, y + 222, comp(key, sec, 16, 1))
p.end(); img.save("/tmp/wear_rec/icons/b5_thermal2d_d.png"); print("ok")
