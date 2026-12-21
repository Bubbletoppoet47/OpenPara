import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from cp2 import *


def build_cc(gap, key):
    width = OUTW + gap + 2 * Rb
    wl = 12.0 - width / 2
    cxt = wl + OUTW + gap + Rb
    beam = light2.lit2(KEY4, fit=t3.BEAM_FIT, center=(12.0, 11.9))[0]
    th, box = t3.thermometer(cxt, TOP_T, S)
    icon_kit.register({key + "_beam": (beam, "ana"), key + "_th": (th, "cut")})
    return waves_at(wl, 20.93), dict(wl=wl, cxt=cxt, box=box, overlap=(12.0 + t3.BEAM_HALF) - (cxt - Rb))


if __name__ == "__main__":
    OPT = [(0.0, "gap 0, pair centred"), (0.5, "gap 0.5, pair centred")]
    cw = 300
    img = QImage(cw * 2, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (g, t) in enumerate(OPT):
        key = "cr%d" % i
        wav, info = build_cc(g, key); x = i * cw
        print(t, {k: (round(v, 2) if isinstance(v, float) else v) for k, v in info.items() if k != "box"}, "pair x %.2f-%.2f" % (info["wl"], info["box"][1]))
        p.drawImage(x + 20, 10, comp_k(key, wav, 260, 1))
        p.drawImage(x + 90, 276, comp_k(key, wav, 24, 1)); p.drawImage(x + 130, 284, comp_k(key, wav, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b8_coupled_c.png"); print("ok")
