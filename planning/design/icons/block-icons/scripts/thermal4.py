import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
import thermal3 as t3
from thermal3 import *


def build(k, key, overlap=1.5, bottom=20.93):
    Rb = 3.1 * k
    left = 12.0 - ((2 * t3.BEAM_HALF) + 2 * Rb - overlap) / 2
    bx = left + t3.BEAM_HALF
    cx = left + 2 * t3.BEAM_HALF - overlap + Rb
    top = bottom - 19.1 * k
    th, box = thermometer(cx, top, k)
    beam = light2.lit2(KEY4, fit=t3.BEAM_FIT, center=(bx, 11.9))[0]
    icon_kit.register({key + "_beam": (beam, "ana"), key + "_th": (th, "cut")})
    return box


def comp2(key, size, ratio):
    a = icon_kit.image(key + "_beam", size, ratio); b = icon_kit.image(key + "_th", size, ratio)
    out = QImage(a); p = QPainter(out); p.drawImage(0, 0, b); p.end()
    px = QPixmap.fromImage(out); px.setDevicePixelRatio(ratio); return px


if __name__ == "__main__":
    opts = [(0.75, "k75", "0.75  (as sent)"), (0.60, "k60", "0.60"), (0.50, "k50", "0.50")]
    for k, key, t in opts:
        print(key, [round(v, 2) for v in build(k, key)])
    cw = 300
    img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (k, key, t) in enumerate(opts):
        x = i * cw
        p.drawPixmap(x + 20, 10, 260, 260, comp2(key, 260, 2))
        p.drawPixmap(x + 90, 276, 24, 24, comp2(key, 24, 2)); p.drawPixmap(x + 130, 284, 16, 16, comp2(key, 16, 2))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, "thermometer " + t)
    p.end(); img.save("/tmp/wear_rec/icons/b2_thermal3d_d.png"); print("ok")
