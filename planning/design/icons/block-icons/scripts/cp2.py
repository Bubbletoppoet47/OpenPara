import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from cp1 import *
import thermal3 as t3
BEAM_RIGHT = BX + t3.BEAM_HALF
THERMO_L, THERMO_R = CX - Rb, CX + Rb


def build_cp(gap, key):
    wl = THERMO_L - gap - OUTW
    left, right = min(wl, BX - t3.BEAM_HALF), max(BEAM_RIGHT, THERMO_R)
    s = 12.0 - (left + right) / 2
    beam = light2.lit2(KEY4, fit=t3.BEAM_FIT, center=(BX + s, 11.9))[0]
    th, box = t3.thermometer(CX + s, TOP_T, S)
    icon_kit.register({key + "_beam": (beam, "ana"), key + "_th": (th, "cut")})
    wav = waves_at(wl + s, 20.93)
    return wav, s, box


def comp_k(key, wav, size, ratio):
    out = QImage(icon_kit.image(key + "_beam", size, ratio))
    p = QPainter(out); p.drawImage(0, 0, layer(wav, size, ratio)); p.drawImage(0, 0, icon_kit.image(key + "_th", size, ratio)); p.end()
    return out


if __name__ == "__main__":
    OPT = [(0.0, "gap 0 (touching)"), (0.5, "gap 0.5"), (1.0, "gap 1.0")]
    cw = 300
    img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (g, t) in enumerate(OPT):
        key = "cq%d" % i
        wav, s, box = build_cp(g, key); x = i * cw
        print(t, "shift %.2f" % s)
        p.drawImage(x + 20, 10, comp_k(key, wav, 260, 1))
        p.drawImage(x + 90, 276, comp_k(key, wav, 24, 1)); p.drawImage(x + 130, 284, comp_k(key, wav, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b8_coupled_b.png"); print("ok")
