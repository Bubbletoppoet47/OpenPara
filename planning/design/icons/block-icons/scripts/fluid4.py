import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from fluid2 import *


def waves_b(x0, x1, ys, amp, wl, sw, border, c0=BLUE, c1=INK, n=90):
    g = (f'<defs><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="{x0}" y1="0" x2="{x1}" y2="0">'
         f'<stop offset="0" stop-color="{c0}"/><stop offset="1" stop-color="{c1}"/></linearGradient></defs>')
    paths = []
    for y in ys:
        pts = [(x0 + (x1 - x0) * i / n, y + amp * math.sin(2 * math.pi * ((x1 - x0) * i / n) / wl)) for i in range(n + 1)]
        paths.append("M" + "L".join(f"{x:.3f} {yy:.3f}" for x, yy in pts))
    out = g
    for d in paths:
        out += f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="{sw + 2 * border}" stroke-linecap="round" stroke-linejoin="round"/>'
    for d in paths:
        out += f'<path d="{d}" fill="none" stroke="url(#g)" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"/>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">{out}</svg>'


# option c (x 10.6-22, thickness 1.15, amplitude 0.8, wavelength 5.7, line spacing 3.3) at 0.75 of its size
S = 0.75
SW, AMP, WL, GAP, SPAN = 1.15 * S, 0.8 * S, 5.7 * S, 3.3 * S, 11.4 * S
BORDER = 0.45
X1 = 21.7; X0 = X1 - SPAN
YL = 20.93 - BORDER - SW / 2 - AMP
YS = (YL - 2 * GAP, YL - GAP, YL)
SVG = waves_b(X0, X1, YS, AMP, WL, SW, BORDER)
icon_kit.register({"f4_beam": (BEAM, "ana")})
if __name__ == "__main__":
    print("x %.2f-%.2f  ys %s  sw %.3f amp %.2f wl %.2f" % (X0, X1, [round(y, 2) for y in YS], SW, AMP, WL))
    img = QImage(760, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    p.drawPixmap(20, 10, 300, 300, compw("f4", SVG, 300, 2))
    x = 360
    for sz in (96, 64, 40, 24, 16):
        p.drawPixmap(x, 250 - sz, sz, sz, compw("f4", SVG, sz, 2)); x += sz + 18
    p.setPen(QColor("#10204d")); p.drawText(QRect(0, 312, 760, 24), Qt.AlignmentFlag.AlignHCenter, "3D Fluid Flow: waves (option c) at 0.75, black border")
    p.end(); img.save("/tmp/wear_rec/icons/b3_fluid3d_d.png"); print("ok")
