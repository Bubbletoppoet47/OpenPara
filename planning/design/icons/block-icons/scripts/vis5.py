import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from vis4 import *
from shapely.geometry import Polygon as Pg, MultiPoint as MP

KEY = (-0.25, -0.80, 0.55)           # the same light the Part icon is shaded with (toward the light)

def world_cam(rc):
    """cube of side rc (screen units) whose centre (0.5, 0.5, 0.5) sits at (12, 12): its hexagon is the Part icon's"""
    sx, sy = S0(0.5, 0.5, 0.5)
    return CamR(rc, 12 - rc * sx, 12 - rc * sy)

def shadow_poly(cam, key=KEY, side=1.0, ox=0.0, oy=0.0):
    kx, ky, kz = key
    pts = []
    for (u, v) in [(0, 0), (1, 0), (1, 1), (0, 1)]:
        pts.append(cam(u, v, 0))
        t = side / kz                       # a point at height `side` is carried along the ray (-key) down to the ground
        pts.append(cam(u - kx * t, v - ky * t, 0))
    return MP(pts).convex_hull

def aperture_shadow(R, RH, rc, floor=None, open_fill="#ffffff", shadow_op=0.30, tile=False):
    hv, sg, bl, hp = aperture_parts(R, RH)
    base = "#7352b2"
    s = f'<circle cx="12" cy="12" r="{R}" fill="{base}" stroke="none"/>' + shaded_in(bl, base) + f'<path d="{P2(hv)}" fill="{open_fill}" stroke="none"/>'
    cam = world_cam(rc)
    if tile:
        g = Pg([cam(-1.2, -1.2, 0), cam(2.2, -1.2, 0), cam(2.2, 2.2, 0), cam(-1.2, 2.2, 0)]).intersection(hp)
        s += f'<path d="{path_of(g)}" fill="{TINT}" stroke="{INK}" stroke-width="0.3" stroke-linejoin="round"/>'
        clip = g
    else:
        clip = hp
    sh = shadow_poly(cam).intersection(clip)
    s += f'<path d="{path_of(sh)}" fill="{INK}" fill-opacity="{shadow_op}" stroke="none"/>'
    s += line(lines_d(sg), 0.53) + f'<path d="{P2(hv)}" fill="none" {O}/>' + f'<circle cx="12" cy="12" r="{R}" fill="none" {O}/>'
    return svg(s + part_cube(rc))

K1 = aperture_shadow(10.6, 7.6, 3.6)
K2 = aperture_shadow(10.6, 7.6, 3.6, open_fill="#f1ecfb")
K3 = aperture_shadow(10.6, 7.6, 3.6, tile=True)
K0 = aperture_part(10.6, 7.6, 3.6)
OPT = [("no shadow (as chosen)", K0), ("1  shadow on the white opening", K1), ("2  shadow on a pale lilac opening", K2), ("3  shadow on a ground tile", K3)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cw = 330
    img = QImage(cw * 4, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i, (t, s) in enumerate(OPT):
        x = i * cw
        p.drawImage(x + 35, 10, px(s, 260, 1)); p.drawImage(x + 100, 280, px(s, 24, 1)); p.drawImage(x + 140, 288, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 312, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b17_visualize_h.png"); print("ok")
