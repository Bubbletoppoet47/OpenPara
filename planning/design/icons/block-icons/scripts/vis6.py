import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from vis5 import *
from shapely.affinity import translate

def hex_poly(cam):
    return Pg([cam(0, 1, 1), cam(1, 1, 1) if False else cam(1, 0, 1), cam(1, 0, 0), cam(1, 1, 0), cam(0, 1, 0), cam(0, 0, 1)]) if False else None

def cube_outline(cam):
    # the cube's hexagon silhouette (the six outer corners)
    return MP([cam(u, v, z) for u in (0, 1) for v in (0, 1) for z in (0, 1)]).convex_hull

def make(R, RH, rc, mode):
    hv, sg, bl, hp = aperture_parts(R, RH)
    cam0 = world_cam(rc)
    cube0 = cube_outline(cam0); sh0 = shadow_poly(cam0)
    uni = unary_union([cube0, sh0])
    minx, miny, maxx, maxy = uni.bounds
    if mode == "x":   dx, dy = 12 - (minx + maxx) / 2, 0.0
    elif mode == "xy": dx, dy = 12 - (minx + maxx) / 2, 12 - (miny + maxy) / 2
    elif mode == "centroid": c = uni.centroid; dx, dy = 12 - c.x, 12 - c.y
    else: dx, dy = 0.0, 0.0
    cam = CamR(cam0.s, cam0.ox + dx, cam0.oy + dy)
    sh = shadow_poly(cam)
    over = sh.difference(hp).area
    cube_pol = cube_outline(cam)
    clipped = sh.intersection(hp)
    base = "#7352b2"
    s = f'<circle cx="{12}" cy="{12}" r="{R}" fill="{base}" stroke="none"/>' + shaded_in(bl, base) + f'<path d="{P2(hv)}" fill="#ffffff" stroke="none"/>'
    s += f'<path d="{path_of(clipped)}" fill="{INK}" fill-opacity="0.30" stroke="none"/>'
    s += line(lines_d(sg), 0.53) + f'<path d="{P2(hv)}" fill="none" {O}/>' + f'<circle cx="12" cy="12" r="{R}" fill="none" {O}/>'
    # the Part icon, moved with the same shift
    s += part_cube(rc, 12 + dx, 12 + dy)
    u2 = unary_union([cube_pol, clipped]); b = u2.bounds
    print(mode, "shift (%.2f, %.2f)  union bbox x %.2f..%.2f (centre %.2f)  y %.2f..%.2f (centre %.2f)  shadow outside opening: %.3f" % (dx, dy, b[0], b[2], (b[0] + b[2]) / 2, b[1], b[3], (b[1] + b[3]) / 2, over))
    return svg(s)

L0 = make(10.6, 7.6, 3.6, "x")
L1 = make(10.6, 7.6, 3.3, "x")
L2 = make(10.6, 7.6, 3.0, "x")
L3 = make(10.6, 7.6, 2.7, "x")
OPT = [("1  cube as big as before (rc 3.6)", L0), ("2  a little smaller (3.3)", L1), ("3  smaller (3.0)", L2), ("4  smallest (2.7)", L3)]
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
    p.end(); img.save("/tmp/wear_rec/icons/b17_visualize_j.png"); print("ok")
