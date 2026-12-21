import sys, pickle
sys.path[:0] = ["/tmp/wear_rec/icons"]
from realmesh import *
res = pickle.load(open("/tmp/wear_rec/icons/realmesh_res.pkl", "rb"))
cw = 230
img = QImage(cw * 3, 560, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (t, s, sd) in enumerate(res):
    x = i * cw
    p.drawImage(x + 15, 0, px(s, 440, 1).copy(120, 0, 200, 440))
    p.drawImage(x + 60, 450, px(s, 24, 1)); p.drawImage(x + 110, 458, px(s, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x + 6, 500, cw - 12, 56), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, t)
p.end(); img.save("/tmp/wear_rec/icons/b4_static2d_h.png"); print("ok")
