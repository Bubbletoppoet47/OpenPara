import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from th2d2 import *


def build3(overlap, bottom, key, Ht=11.46):
    left = 12.0 - (WSEC + 2 * RB - overlap) / 2
    dx = (left + WSEC / 2) - 12.0
    cx = left + WSEC - overlap + RB
    icon_kit.register({key: (thermo_h(cx, bottom, Ht), "cut")})
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24"><g transform="translate({dx:.3f} 0)">{inner}</g></svg>'


if __name__ == "__main__":
    BT = [20.93, 18.5, 16.0, 13.5]
    OV = [1.75, 2.25]
    cw, ch = 210, 270
    img = QImage(cw * 4, ch * 2 + 10, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
    for r, ov in enumerate(OV):
        for c, bt in enumerate(BT):
            key = "t2p_%d_%d" % (r, c)
            sec = build3(ov, bt, key)
            x, y = c * cw, r * ch
            p.drawImage(x + 5, y, comp(key, sec, 200, 1))
            p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 205, cw, 40), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, "overlap %.2f, bottom at %.1f%s" % (ov, bt, "  (as before)" if c == 0 else ""))
            p.drawImage(x + 70, y + 240, comp(key, sec, 24, 1)); p.drawImage(x + 110, y + 248, comp(key, sec, 16, 1))
    p.end(); img.save("/tmp/wear_rec/icons/b5_thermal2d_c.png"); print("ok")
