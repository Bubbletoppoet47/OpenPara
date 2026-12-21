import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from th2d3 import *
from fluid4 import waves_b, BORDER, BLUE as FBLUE, INK as FINK
S = 0.6
SW, AMP, WL, GAP, SPAN = 1.15 * S, 0.8 * S, 5.7 * S, 3.3 * S, 11.4 * S
OUTW = SPAN + SW + 2 * BORDER


def build_f(overlap, bottom):
    total = WSEC + OUTW - overlap
    left = 12.0 - total / 2
    dx = (left + WSEC / 2) - 12.0
    sec = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24"><g transform="translate({dx:.3f} 0)">{inner}</g></svg>'
    x0 = left + WSEC - overlap + SW / 2 + BORDER
    yl = bottom - BORDER - SW / 2 - AMP
    ys = (yl - 2 * GAP, yl - GAP, yl)
    wav = waves_b(x0, x0 + SPAN, ys, AMP, WL, SW, BORDER)
    return sec, wav


def comp_f(sec, wav, size, ratio):
    a = px(sec, size, ratio); b = px(wav, size, ratio)
    out = QImage(a); p = QPainter(out); p.drawImage(0, 0, b); p.end(); return out


if __name__ == "__main__":
    BT = [23.3, 21.0, 18.0, 14.5]
    OV = [1.75, 3.0]
    cw, ch = 210, 270
    img = QImage(cw * 4, ch * 2 + 10, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
    for r, ov in enumerate(OV):
        for c, bt in enumerate(BT):
            sec, wav = build_f(ov, bt)
            x, y = c * cw, r * ch
            p.drawImage(x + 5, y, comp_f(sec, wav, 200, 1))
            p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 205, cw, 34), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, "overlap %.2f, bottom %.1f%s" % (ov, bt, "  (as the thermometer)" if c == 0 else ""))
            p.drawImage(x + 70, y + 240, comp_f(sec, wav, 24, 1)); p.drawImage(x + 110, y + 248, comp_f(sec, wav, 16, 1))
    p.end(); img.save("/tmp/wear_rec/icons/b6_fluid2d_a.png"); print("ok  outer width %.2f" % OUTW)
