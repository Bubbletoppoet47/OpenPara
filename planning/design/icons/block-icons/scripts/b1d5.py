import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from b1d4 import ibeam1d, icon_kit, QImage, QPainter, QColor, QFont, QRect, Qt
OPT = [("A as before", 2.2, 1.2), ("thinner 1", 1.8, 1.0), ("thinner 2", 1.4, 0.75), ("thinner 3", 1.1, 0.5)]
icon_kit.register({"d5%d" % i: (ibeam1d(9.2, 12, 14.8, 2.6, 21.4, 1.0, o=o, i=n), "ana") for i, (t, o, n) in enumerate(OPT)})
cw = 230
img = QImage(cw * 4, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (t, o, n) in enumerate(OPT):
    key = "d5%d" % i; x = i * cw
    p.drawPixmap(x + 15, 5, 200, 200, icon_kit.pixmap(key, 200, 2))
    p.drawPixmap(x + 60, 215, 24, 24, icon_kit.pixmap(key, 24, 2)); p.drawPixmap(x + 100, 223, 16, 16, icon_kit.pixmap(key, 16, 2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 262, cw, 40), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, "%s  (line %.1f / fill %.2f)" % (t, o, n))
p.end(); img.save("/tmp/wear_rec/icons/b7_beam1d_e.png"); print("ok")
