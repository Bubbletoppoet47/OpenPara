import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from fluid4 import *          # BEAM, CX, BX, waves_b, BORDER, thermal pieces, comp helpers
from fluid2 import layer
import thermal3 as t3
S = 0.6
SW, AMP, WL, GAP, SPAN = 1.15 * S, 0.8 * S, 5.7 * S, 3.3 * S, 11.4 * S
OUTW = SPAN + SW + 2 * BORDER
TOP_T = 20.93 - 19.1 * S
TH, TBOX = t3.thermometer(CX, TOP_T, S)
icon_kit.register({"cp_beam": (BEAM, "ana"), "cp_th": (TH, "cut")})
print("thermometer box", [round(v, 2) for v in TBOX])


def waves_at(outer_left, bottom):
    x0 = outer_left + SW / 2 + BORDER
    yl = bottom - BORDER - SW / 2 - AMP
    return waves_b(x0, x0 + SPAN, (yl - 2 * GAP, yl - GAP, yl), AMP, WL, SW, BORDER)


def comp_c(wav, size, ratio):
    out = QImage(icon_kit.image("cp_beam", size, ratio))
    p = QPainter(out); p.drawImage(0, 0, layer(wav, size, ratio)); p.drawImage(0, 0, icon_kit.image("cp_th", size, ratio)); p.end()
    return out


if __name__ == "__main__":
    OPT = [("A  waves low", 7.3, 21.0), ("B  waves in the middle", 7.3, 16.0), ("C  waves high", 7.3, 11.5)]
    cw = 300
    img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (t, ol, bt) in enumerate(OPT):
        wav = waves_at(ol, bt); x = i * cw
        p.drawImage(x + 20, 10, comp_c(wav, 260, 1))
        p.drawImage(x + 90, 276, comp_c(wav, 24, 1)); p.drawImage(x + 130, 284, comp_c(wav, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b8_coupled_a.png"); print("ok")
