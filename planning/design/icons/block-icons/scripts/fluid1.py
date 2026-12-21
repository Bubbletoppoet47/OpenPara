import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from thermal4 import *
import math

K, OV = 0.60, 4.5
Rb = 3.1 * K
left = 12.0 - ((2 * t3.BEAM_HALF) + 2 * Rb - OV) / 2
BX = left + t3.BEAM_HALF
CX = left + 2 * t3.BEAM_HALF - OV + Rb          # same anchor as the thermometer bulb
BEAM = light2.lit2(KEY4, fit=t3.BEAM_FIT, center=(BX, 11.9))[0]
BOT = 20.93


def drop(cx, bottom, r, h, hl=True):
    """Teardrop: apex up, round bottom of radius r, total height h."""
    cyc = bottom - r
    y0 = bottom - h
    d = cyc - y0
    th = math.asin(r / d); t = math.sqrt(d * d - r * r)
    tx, ty = t * math.sin(th), t * math.cos(th)
    p = (f"M{cx:.2f} {y0:.2f}L{cx + tx:.2f} {y0 + ty:.2f}A{r:.3f} {r:.3f} 0 1 1 {cx - tx:.2f} {y0 + ty:.2f}z")
    s = (f'<path class="a" style="stroke:none" d="{p}"/>')
    if hl:
        hx, hy = cx - 0.45 * r, cyc - 0.05 * r
        s += (f'<ellipse class="p" style="stroke:none;opacity:0.55" cx="{hx:.2f}" cy="{hy:.2f}" rx="{0.30 * r:.2f}" ry="{0.40 * r:.2f}" transform="rotate(20 {hx:.2f} {hy:.2f})"/>')
    s += f'<path class="l" {LW} d="{p}"/>'
    return s


def wave(x0, x1, y, amp, wl, ph=0.0, n=40):
    pts = []
    for i in range(n + 1):
        x = x0 + (x1 - x0) * i / n
        pts.append((x, y + amp * math.sin(2 * math.pi * (x - x0) / wl + ph)))
    return pts


def stream(x0, x1, y, amp=1.0, wl=6.0, ph=0.0, head=1.7):
    pts = wave(x0, x1 - head * 0.6, y, amp, wl, ph)
    d = "M" + "L".join(f"{x:.2f} {yy:.2f}" for x, yy in pts)
    xe, ye = pts[-1]; xp, yp = pts[-3]
    ang = math.atan2(ye - yp, xe - xp)
    tip = (xe + head * math.cos(ang), ye + head * math.sin(ang))
    nx, ny = -math.sin(ang), math.cos(ang)
    b1 = (xe + 0.9 * nx, ye + 0.9 * ny); b2 = (xe - 0.9 * nx, ye - 0.9 * ny)
    ah = f"M{b1[0]:.2f} {b1[1]:.2f}L{tip[0]:.2f} {tip[1]:.2f}L{b2[0]:.2f} {b2[1]:.2f}z"
    return (f'<path class="l" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" fill="none" d="{d}"/>'
            f'<path class="l" stroke-width="1.2" stroke-linejoin="round" d="{ah}"/>'
            f'<path class="n" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" fill="none" d="{d}"/>'
            f'<path class="a" style="stroke:none" d="{ah}"/>')


OPT = {}
OPT["A"] = ("A  one drop", drop(CX, BOT, 2.7, 9.2))
OPT["B"] = ("B  streamlines", "".join(stream(8.2, 21.8, y, 0.9, 6.5, ph) for y, ph in ((8.2, 0.0), (12.4, 1.2), (16.6, 2.4))))
OPT["C"] = ("C  two drops", drop(CX - 0.2, BOT, 2.5, 8.6) + drop(CX + 3.6, BOT - 6.2, 1.45, 4.9))
for k_, (t, svg) in OPT.items():
    icon_kit.register({"f1" + k_ + "_beam": (BEAM, "ana"), "f1" + k_ + "_f": (svg, "feat")})


def comp3(key, size, ratio):
    a = icon_kit.image(key + "_beam", size, ratio); b = icon_kit.image(key + "_f", size, ratio)
    out = QImage(a); p = QPainter(out); p.drawImage(0, 0, b); p.end()
    px = QPixmap.fromImage(out); px.setDevicePixelRatio(ratio); return px


if __name__ == "__main__":
    cw = 300
    img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (k_, (t, svg)) in enumerate(OPT.items()):
        key = "f1" + k_; x = i * cw
        p.drawPixmap(x + 20, 10, 260, 260, comp3(key, 260, 2))
        p.drawPixmap(x + 90, 276, 24, 24, comp3(key, 24, 2)); p.drawPixmap(x + 130, 284, 16, 16, comp3(key, 16, 2))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b3_fluid3d_a.png"); print("ok")
