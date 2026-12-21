import os, sys, math
os.environ["QT_QPA_PLATFORM"] = "offscreen"
R = "/home/claude/openpara"
sys.path[:0] = [R, "/tmp/wear_rec/icons"]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont, QPixmap
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit
LW = 'stroke-width="0.8" stroke-linejoin="round" stroke-linecap="round"'
ML = 'stroke-width="0.35" stroke-linecap="round" style="opacity:0.55"'


def ibeam_poly(cx, cy, W, H, tf, tw):
    x0, x1 = cx - W / 2, cx + W / 2; y0, y1 = cy - H / 2, cy + H / 2
    a, b = cx - tw / 2, cx + tw / 2
    return [(x0, y0), (x1, y0), (x1, y0 + tf), (b, y0 + tf), (b, y1 - tf), (x1, y1 - tf), (x1, y1), (x0, y1), (x0, y1 - tf), (a, y1 - tf), (a, y0 + tf), (x0, y0 + tf)], (x0, x1, y0, y1, a, b)


def grid_mesh(x0, x1, y0, y1, nx, ny):
    """cells with one diagonal each"""
    d = ""
    for i in range(nx + 1):
        x = x0 + (x1 - x0) * i / nx; d += f"M{x:.2f} {y0:.2f}V{y1:.2f}"
    for j in range(ny + 1):
        y = y0 + (y1 - y0) * j / ny; d += f"M{x0:.2f} {y:.2f}H{x1:.2f}"
    for i in range(nx):
        for j in range(ny):
            xa = x0 + (x1 - x0) * i / nx; xb = x0 + (x1 - x0) * (i + 1) / nx
            ya = y0 + (y1 - y0) * j / ny; yb = y0 + (y1 - y0) * (j + 1) / ny
            d += f"M{xa:.2f} {ya:.2f}L{xb:.2f} {yb:.2f}"
    return d


def ibeam_icon(W, H, tf, tw, nxf, nyw):
    pts, (x0, x1, y0, y1, a, b) = ibeam_poly(12, 12, W, H, tf, tw)
    d = "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "z"
    mesh = (grid_mesh(x0, x1, y0, y0 + tf, nxf, 1) + grid_mesh(x0, x1, y1 - tf, y1, nxf, 1) + grid_mesh(a, b, y0 + tf, y1 - tf, 1, nyw))
    return (f'<path class="a" style="stroke:none" d="{d}"/><path class="l" {ML} d="{mesh}"/><path class="l" {LW} d="{d}"/>')


def plate_icon():
    x0, y0, s = 4.5, 4.5, 15.0
    cx, cy, r = 12.0, 12.0, 3.3
    outer = f"M{x0} {y0}h{s}v{s}h-{s}z"
    hole = f"M{cx - r} {cy}a{r} {r} 0 1 0 {2 * r} 0a{r} {r} 0 1 0 {-2 * r} 0z"
    d = outer + hole
    spokes = ""
    for k in range(12):
        th = 2 * math.pi * k / 12
        c, sn = math.cos(th), math.sin(th)
        t = min((s / 2) / abs(c) if abs(c) > 1e-9 else 1e9, (s / 2) / abs(sn) if abs(sn) > 1e-9 else 1e9)
        spokes += f"M{cx + r * c:.2f} {cy + r * sn:.2f}L{cx + t * c:.2f} {cy + t * sn:.2f}"
    ring = ""
    for rr in (r + 2.1, r + 4.3):
        pts = []
        for k in range(48):
            th = 2 * math.pi * k / 48; c, sn = math.cos(th), math.sin(th)
            t = min((s / 2) / abs(c) if abs(c) > 1e-9 else 1e9, (s / 2) / abs(sn) if abs(sn) > 1e-9 else 1e9)
            pts.append((cx + min(rr, t) * c, cy + min(rr, t) * sn))
        ring += "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "z"
    return (f'<path class="a" style="stroke:none;fill-rule:evenodd" fill-rule="evenodd" d="{d}"/><path class="l" {ML} d="{spokes}{ring}"/><path class="l" {LW} fill-rule="evenodd" d="{d}"/>')


OPT = {
 "A": ("A  the 3D beam's own section", ibeam_icon(5.2, 19.0, 1.31, 1.5, 1, 4)),
 "B": ("B  wider I-section", ibeam_icon(13.0, 17.0, 3.0, 3.4, 4, 4)),
 "C": ("C  plate with a hole", plate_icon()),
}
icon_kit.register({"s1" + k: (v[1], "ana") for k, v in OPT.items()})
if __name__ == "__main__":
    cw = 300
    img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (k, (t, _)) in enumerate(OPT.items()):
        key = "s1" + k; x = i * cw
        p.drawPixmap(x + 20, 10, 260, 260, icon_kit.pixmap(key, 260, 2))
        p.drawPixmap(x + 90, 276, 24, 24, icon_kit.pixmap(key, 24, 2)); p.drawPixmap(x + 130, 284, 16, 16, icon_kit.pixmap(key, 16, 2))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b4_static2d_a.png"); print("ok")
