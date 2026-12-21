import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from fen1 import *

def honeycomb(rows, R=2.6, w=0.65, centre=(12.0, 12.0)):
    """rows: list of hexagon counts per row (odd rows are shifted by half a cell). Whole cells only."""
    wd = math.sqrt(3) * R
    cells = []
    for r, n in enumerate(rows):
        shift = (r % 2) * wd / 2 + (max(rows) - n) * wd / 2 * (0 if (max(rows) - n) == 0 else 0)
        for i in range(n):
            cells.append((i * wd + (wd / 2 if r % 2 else 0), r * 1.5 * R))
    xs = [c[0] for c in cells]; ys = [c[1] for c in cells]
    ox = centre[0] - (min(xs) + max(xs)) / 2; oy = centre[1] - (min(ys) + max(ys)) / 2
    lines = []
    for (x, y) in cells:
        hx, hy = x + ox, y + oy
        pts = [(hx + R * math.cos(math.radians(90 + 60 * i)), hy + R * math.sin(math.radians(90 + 60 * i))) for i in range(7)]
        lines.append(LS3(pts))
    return wires(lines, w), cells, (ox, oy)

hc3, _, _ = honeycomb([4, 3, 4])
hc4, _, _ = honeycomb([4, 3, 4, 3])
clipR = rect_poly(2.0, 3.8, 22.0, 20.2)
rect_plain = wires(hex_lines(clipR, 12, 12.0, 2.7))
frameR = f'<rect x="2.0" y="3.8" width="20" height="16.4" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
O1 = svg(hc3); O2 = svg(hc4); O3 = svg(rect_plain); O4 = svg(rect_plain + frameR)
OPT = [("1  whole cells, 3 rows", O1), ("2  whole cells, 4 rows", O2), ("3  mesh cut to a rectangle", O3), ("4  cut to a rectangle, thin outline", O4)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 2, 400, 400
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, (t, s) in enumerate(OPT):
        x = (k % cols) * cw; y = (k // cols) * rh
        open(f"/tmp/wear_rec/icons/fence_nopost_{k+1}.svg", "w").write(s)
        p.drawImage(x + 20, y + 5, px(s, 330, 1)); p.drawImage(x + 140, y + 350, px(s, 24, 1)); p.drawImage(x + 190, y + 358, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 375, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b19_fence_b.png"); print("ok")
