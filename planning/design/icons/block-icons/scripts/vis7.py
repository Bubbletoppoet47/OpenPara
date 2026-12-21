import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from vis6 import *

def shadow_scaled(cam, f, key=KEY):
    kx, ky, kz = key
    pts = []
    for (u, v) in [(0, 0), (1, 0), (1, 1), (0, 1)]:
        pts.append(cam(u, v, 0))
        t = f / kz
        pts.append(cam(u - kx * t, v - ky * t, 0))
    return MP(pts).convex_hull

def make2(R, RH, rc, f, op=0.30):
    hv, sg, bl, hp = aperture_parts(R, RH)
    cam = world_cam(rc)
    sh = shadow_scaled(cam, f).intersection(hp)
    base = "#7352b2"
    s = f'<circle cx="12" cy="12" r="{R}" fill="{base}" stroke="none"/>' + shaded_in(bl, base) + f'<path d="{P2(hv)}" fill="#ffffff" stroke="none"/>'
    s += f'<path d="{path_of(sh)}" fill="{INK}" fill-opacity="{op}" stroke="none"/>'
    s += line(lines_d(sg), 0.53) + f'<path d="{P2(hv)}" fill="none" {O}/>' + f'<circle cx="12" cy="12" r="{R}" fill="none" {O}/>'
    s += part_cube(rc)
    b = shadow_scaled(cam, f).bounds
    print("shadow length factor %.2f  shadow right tip x = %.2f  (opening edge %.2f)" % (f, b[2], 12 + 6.58))
    return svg(s)

M0 = make2(10.6, 7.6, 3.6, 1.0)
M1 = make2(10.6, 7.6, 3.6, 0.65)
M2 = make2(10.6, 7.6, 3.6, 0.5)
M3 = make2(10.6, 7.6, 3.6, 0.35)
OPT = [("1  shadow at full length (cut off)", M0), ("2  0.65 of the length", M1), ("3  half the length", M2), ("4  0.35 of the length", M3)]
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
    p.end(); img.save("/tmp/wear_rec/icons/b17_visualize_k.png"); print("ok")
