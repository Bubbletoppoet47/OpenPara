import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from vis3 import *

def lighten(hexc, a): c = hex2rgb(hexc); return rgb2hex(c + (255 - c) * a)
def darken(hexc, a): c = hex2rgb(hexc); return rgb2hex(c + (hex2rgb(INK) - c) * a)
PART_TOP, PART_L, PART_R = "#ffffff", lighten(BODY, 0.499), darken(BODY, 0.26)

def part_cube(rc, cx=12.0, cy=12.0):
    """the chosen Part icon (hexagon of circumradius 9 about 12,12), scaled to circumradius rc and centred on (cx, cy)"""
    k = rc / 9.0; sw = 0.53 / k
    g = (f'<g transform="translate({cx} {cy}) scale({k:.4f}) translate(-12 -12)">'
         f'<path d="M12 3L20 7.5L12 12L4 7.5z" fill="{PART_TOP}"/><path d="M4 7.5L12 12V21L4 16.5z" fill="{PART_L}"/><path d="M12 12L20 7.5V16.5L12 21z" fill="{PART_R}"/>'
         f'<path d="M4 7.5l8 4.5 8-4.5M12 12v9" fill="none" stroke="{INK}" stroke-width="{sw:.3f}" stroke-linejoin="round" stroke-linecap="round"/>'
         f'<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z" fill="none" stroke="{INK}" stroke-width="{sw:.3f}" stroke-linejoin="round" stroke-linecap="round"/></g>')
    return g

def aperture_part(R, RH, rc, open_fill="#ffffff", base="#7352b2"):
    hv, sg, bl, hp = aperture_parts(R, RH)
    s = f'<circle cx="12" cy="12" r="{R}" fill="{base}" stroke="none"/>' + shaded_in(bl, base) + f'<path d="{P2(hv)}" fill="{open_fill}" stroke="none"/>'
    s += line(lines_d(sg), 0.53) + f'<path d="{P2(hv)}" fill="none" {O}/>' + f'<circle cx="12" cy="12" r="{R}" fill="none" {O}/>'
    return svg(s + part_cube(rc))

G0 = aperture_part(10.4, 6.6, 3.6)
H1 = aperture_part(10.6, 7.0, 3.6)
H2 = aperture_part(10.6, 7.6, 3.6)
H3 = aperture_part(10.8, 8.0, 3.8)
H4 = aperture_part(10.8, 8.0, 4.6)
OPT = [("1  gap 2.9", H1), ("2  gap 3.5", H2), ("3  gap 3.6", H3), ("4  gap 2.9, larger cube", H4)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cw = 300
    img = QImage(cw * 5, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i, (t, s) in enumerate([("last time: gap 2.6", G0)] + OPT):
        x = i * cw
        p.drawImage(x + 20, 10, px(s, 260, 1)); p.drawImage(x + 90, 280, px(s, 24, 1)); p.drawImage(x + 130, 288, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 312, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b17_visualize_g.png"); print("ok")
