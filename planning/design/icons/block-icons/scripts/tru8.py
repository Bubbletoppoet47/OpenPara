import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from tru7 import *

def dashes(a, b, dash, gap, inset, lw):
    """Evenly spaced dashes along a->b: ends inset (a pair of values), every dash the same length, every gap the same."""
    ia, ib = inset
    L = math.dist(a, b); avail = L - ia - ib
    k = max(1, round((avail + gap) / (dash + gap)))
    d = (avail - (k - 1) * gap) / k                    # visible dash length (including the round caps)
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    out = []
    for i in range(k):
        s0 = ia + i * (d + gap); s1 = s0 + d
        p0 = (a[0] + ux * (s0 + lw / 2), a[1] + uy * (s0 + lw / 2)); p1 = (a[0] + ux * (s1 - lw / 2), a[1] + uy * (s1 - lw / 2))
        out.append((p0, p1))
    return out, k, d

def warren_dashed(dash=1.6, gap=1.0, inset=0.75, lw=0.5, outline=0.2, tc=1.6, tw=1.15, x0=3.0, x1=21.0, y0=5.0, y1=19.0, n=3):
    outer = Pg2([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    frm = frame(outer, tc)
    ci = outer.buffer(-tc / 2, join_style=2); xa, ya, xb, yb = ci.bounds
    xs = [xa + (xb - xa) * i / n for i in range(n + 1)]
    diag = [((xs[i], yb), (xs[i + 1], ya)) if i % 2 == 0 else ((xs[i], ya), (xs[i + 1], yb)) for i in range(n)]
    wb = [bar(a, b, tw).intersection(outer) for a, b in diag]
    s = hollow([frm] + wb, outline=outline)
    segs = [((xa, ya), (xb, ya)), ((xb, ya), (xb, yb)), ((xb, yb), (xa, yb)), ((xa, yb), (xa, ya))] + diag
    info = []
    def node_inset(node, seg_idx):
        # keep the first dashes of segments that meet at a node apart: separation at the dash starts >= lw + 0.55
        dirs = []
        for j, (p, q) in enumerate(segs):
            for end, other in ((p, q), (q, p)):
                if math.dist(end, node) < 1e-6:
                    v = (other[0] - node[0], other[1] - node[1]); l = math.hypot(*v); dirs.append((j, math.atan2(v[1], v[0])))
        mine = [t for j, t in dirs if j == seg_idx][0]
        best = inset
        for j, t in dirs:
            if j == seg_idx: continue
            th = abs((t - mine + math.pi) % (2 * math.pi) - math.pi)
            if th > 1e-6: best = max(best, min(2.4, (lw + 0.55) / (2 * math.sin(th / 2))))
        return best
    for idx, (a, b) in enumerate(segs):
        ds, k, d = dashes(a, b, dash, gap, (node_inset(a, idx), node_inset(b, idx)), lw); info.append((k, round(d, 2)))
        for p0, p1 in ds:
            s += f'<path d="M{p0[0]:.2f} {p0[1]:.2f}L{p1[0]:.2f} {p1[1]:.2f}" fill="none" stroke="{FEAT}" stroke-width="{lw}" stroke-linecap="round"/>'
    print("dashes per segment (count, visible length):", info)
    return svg(s)

A = warren_dashed(dash=1.7, gap=1.0, inset=0.8)
B = warren_dashed(dash=1.2, gap=0.8, inset=0.7, lw=0.45)
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 2, 400, 400
    img = QImage(cw * cols, rh, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, (t, s) in enumerate([("A  longer dashes", A), ("B  shorter dashes", B)]):
        x = k * cw
        open(f"/tmp/wear_rec/icons/truss_dash_{'AB'[k]}.svg", "w").write(s)
        p.drawImage(x + 20, 5, px(s, 360, 1)); p.drawImage(x + 140, 350, px(s, 24, 1)); p.drawImage(x + 190, 358, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 372, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b18_truss_m.png"); print("ok")
