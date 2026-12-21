import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from sheets2 import *
from asm2 import BODY, LIGHT
OPT = [("left column grey-blue", BODY), ("left column logo light blue", LIGHT), ("left column family blue", "#7fa2e6")]
cw = 300
img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
res = []
for i, (t, col) in enumerate(OPT):
    s = svg(grid(GREEN, first_col_fill=col, wash=wash)); res.append((t, col, s)); x = i * cw
    p.drawImage(x + 20, 10, px(s, 260, 1))
    p.drawImage(x + 90, 276, px(s, 24, 1)); p.drawImage(x + 130, 284, px(s, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b12_sheets_c.png"); print("ok")
import pickle; pickle.dump(res, open("/tmp/wear_rec/icons/sheets_c_res.pkl", "wb"))
