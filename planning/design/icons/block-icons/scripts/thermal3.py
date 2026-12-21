import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
R = "/home/claude/openpara"
sys.path[:0] = [R, "/tmp/wear_rec/icons", os.path.join(R, "dev_addons/workbench")]
import numpy as np
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont, QPixmap
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit, light2

KEY4 = (-0.25, -0.80, 0.55)
LW = 'stroke-width="0.8" stroke-linejoin="round" stroke-linecap="round"'


def thermometer(cx, top, k=0.75, s=0.27):
    """The thermometer drawn before (tube 3.6 wide, bulb 6.2 across, 19.1 tall) at a share k of that size; fluid level and highlight scale with it."""
    a, R_, H0 = 1.8 * k, 3.1 * k, 16.0 * k                  # tube half width, bulb radius, top of tube to bulb centre
    bulb_cy = top + H0
    cy_top = top + a
    yj = bulb_cy - np.sqrt(R_ ** 2 - a ** 2)
    outer = (f"M{cx - a:.2f} {yj:.2f}V{cy_top:.2f}A{a:.3f} {a:.3f} 0 0 1 {cx + a:.2f} {cy_top:.2f}V{yj:.2f}"
             f"A{R_:.3f} {R_:.3f} 0 1 1 {cx - a:.2f} {yj:.2f}z")
    a2, R2 = a - s, R_ - s
    yj2 = bulb_cy - np.sqrt(R2 ** 2 - a2 ** 2)
    level = top + (6.9 - 2.3) * k
    fluid = (f"M{cx - a2:.2f} {yj2:.2f}V{level + a2:.2f}A{a2:.3f} {a2:.3f} 0 0 1 {cx + a2:.2f} {level + a2:.2f}V{yj2:.2f}"
             f"A{R2:.3f} {R2:.3f} 0 1 1 {cx - a2:.2f} {yj2:.2f}z")
    hx, hy = cx - 1.0 * k, bulb_cy - 0.5 * k
    return (f'<path class="b" style="stroke:none" d="{outer}"/>'
            f'<path class="a" style="stroke:none" d="{fluid}"/>'
            f'<ellipse class="p" style="stroke:none;opacity:0.55" cx="{hx:.2f}" cy="{hy:.2f}" rx="{0.85 * k:.2f}" ry="{0.65 * k:.2f}" transform="rotate(-35 {hx:.2f} {hy:.2f})"/>'
            f'<path class="l" {LW} d="{outer}"/>'), (cx - R_, cx + R_, top, bulb_cy + R_)


OVERLAP = 1.5
BEAM_FIT, BEAM_HALF = 16.5, 5.6
k = 0.75
Rb = 3.1 * k
bx = 12.0 - (BEAM_HALF + (BEAM_HALF * 0 + 2 * Rb) - OVERLAP) / 2 + 0.0 - 0.0            # centre the pair
tot = BEAM_HALF + (2 * BEAM_HALF - 0) * 0                                               # (placeholder, replaced below)
left = 12.0 - ((2 * BEAM_HALF) + 2 * Rb - OVERLAP) / 2
bx = left + BEAM_HALF
cx = left + 2 * BEAM_HALF - OVERLAP + Rb
TOP = 6.6
th, box = thermometer(cx, TOP, k)
beam = light2.lit2(KEY4, fit=BEAM_FIT, center=(bx, 11.9))[0]
icon_kit.register({"t3_beam": (beam, "ana"), "t3_th": (th, "cut")})


def comp(size, ratio):
    a = icon_kit.image("t3_beam", size, ratio); b = icon_kit.image("t3_th", size, ratio)
    out = QImage(a); p = QPainter(out); p.drawImage(0, 0, b); p.end()
    px = QPixmap.fromImage(out); px.setDevicePixelRatio(ratio); return px


if __name__ == "__main__":
    print("beam centre x %.2f, thermometer centre x %.2f, thermometer box" % (bx, cx), [round(v, 2) for v in box])
    img = QImage(760, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    p.drawPixmap(20, 10, 300, 300, comp(300, 2))
    x = 360
    for sz in (96, 64, 40, 24, 16):
        p.drawPixmap(x, 250 - sz, sz, sz, comp(sz, 2)); x += sz + 18
    p.setPen(QColor("#10204d")); p.drawText(QRect(0, 312, 760, 24), Qt.AlignmentFlag.AlignHCenter, "3D Thermal: I-beam + thermometer at 0.75, red fluid, overlapping")
    p.end(); img.save("/tmp/wear_rec/icons/b2_thermal3d_c.png"); print("ok")
