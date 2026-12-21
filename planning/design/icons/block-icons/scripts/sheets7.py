import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from sheets6 import *
W1 = sheet2(3.0, 18.0, 4.0, 16.0, 6.0, w1, header=False, flap="#ffffff")
OPT = [("1  fold as before (light green)", O1), ("1  fold in white", W1)]
cw = 330
img = QImage(cw * 2, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (t, s) in enumerate(OPT):
    x = i * cw
    p.drawImage(x + 35, 10, px(s, 260, 1))
    p.drawImage(x + 110, 276, px(s, 24, 1)); p.drawImage(x + 150, 284, px(s, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 306, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b12_sheets_g.png"); print("ok")
open("/tmp/wear_rec/icons/sheets_O1_whitefold.svg", "w").write(W1)
