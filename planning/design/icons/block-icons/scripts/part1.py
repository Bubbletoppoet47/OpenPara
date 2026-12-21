import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
import thermal3 as t3
from thermal3 import light2, KEY4, icon_kit, QImage, QPainter, QColor, QFont, QRect, Qt
OPT = [("P1  blue beam, same size as the analysis icons", 16.5), ("P2  blue beam, full size", 21.0)]
for i, (t, fit) in enumerate(OPT):
    icon_kit.register({"pt%d" % i: (light2.lit2(KEY4, fit=fit, center=(12.0, 11.9))[0], "feat")})
cw = 300
img = QImage(cw * 2, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (t, fit) in enumerate(OPT):
    key = "pt%d" % i; x = i * cw
    p.drawPixmap(x + 20, 10, 260, 260, icon_kit.pixmap(key, 260, 2))
    p.drawPixmap(x + 90, 276, 24, 24, icon_kit.pixmap(key, 24, 2)); p.drawPixmap(x + 130, 284, 16, 16, icon_kit.pixmap(key, 16, 2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b9_part_a.png"); print("ok")
