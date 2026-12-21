import sys, numpy as np
sys.path[:0] = ["/tmp/wear_rec/icons"]
from th2d import *


def thermo_h(cx, bottom, Ht, k=0.6, s=0.27):
    a, R_ = 1.8 * k, 3.1 * k
    top = bottom - Ht
    H0 = Ht - R_
    bulb_cy = top + H0
    cy_top = top + a
    yj = bulb_cy - np.sqrt(R_ ** 2 - a ** 2)
    outer = (f"M{cx - a:.2f} {yj:.2f}V{cy_top:.2f}A{a:.3f} {a:.3f} 0 0 1 {cx + a:.2f} {cy_top:.2f}V{yj:.2f}"
             f"A{R_:.3f} {R_:.3f} 0 1 1 {cx - a:.2f} {yj:.2f}z")
    a2, R2 = a - s, R_ - s
    yj2 = bulb_cy - np.sqrt(R2 ** 2 - a2 ** 2)
    level = top + 0.2875 * H0
    fluid = (f"M{cx - a2:.2f} {yj2:.2f}V{level + a2:.2f}A{a2:.3f} {a2:.3f} 0 0 1 {cx + a2:.2f} {level + a2:.2f}V{yj2:.2f}"
             f"A{R2:.3f} {R2:.3f} 0 1 1 {cx - a2:.2f} {yj2:.2f}z")
    hx, hy = cx - 1.0 * k, bulb_cy - 0.5 * k
    return (f'<path class="b" style="stroke:none" d="{outer}"/>'
            f'<path class="a" style="stroke:none" d="{fluid}"/>'
            f'<ellipse class="p" style="stroke:none;opacity:0.55" cx="{hx:.2f}" cy="{hy:.2f}" rx="{0.85 * k:.2f}" ry="{0.65 * k:.2f}" transform="rotate(-35 {hx:.2f} {hy:.2f})"/>'
            f'<path class="l" {t3.LW} d="{outer}"/>')


def build2(overlap, Ht, key):
    left = 12.0 - (WSEC + 2 * RB - overlap) / 2
    dx = (left + WSEC / 2) - 12.0
    cx = left + WSEC - overlap + RB
    icon_kit.register({key: (thermo_h(cx, BOT, Ht), "cut")})
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24"><g transform="translate({dx:.3f} 0)">{inner}</g></svg>'


if __name__ == "__main__":
    HT = [8.5, 11.46, 14.5, 17.5]
    OV = [1.75, 2.25]
    cw, ch = 210, 270
    img = QImage(cw * 4, ch * 2 + 10, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
    for r, ov in enumerate(OV):
        for c, ht in enumerate(HT):
            key = "t2h_%d_%d" % (r, c)
            sec = build2(ov, ht, key)
            x, y = c * cw, r * ch
            p.drawImage(x + 5, y, comp(key, sec, 200, 1))
            p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 205, cw, 40), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, "overlap %.2f, height %.1f%s" % (ov, ht, "  (as before)" if abs(ht - 11.46) < 0.01 else ""))
            p.drawImage(x + 70, y + 240, comp(key, sec, 24, 1)); p.drawImage(x + 110, y + 248, comp(key, sec, 16, 1))
    p.end(); img.save("/tmp/wear_rec/icons/b5_thermal2d_b.png"); print("ok")
