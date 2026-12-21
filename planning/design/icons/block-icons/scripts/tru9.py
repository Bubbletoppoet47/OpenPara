import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from tru7 import *
from shapely.geometry import LineString as LS2, Point as Pt2

def unit(a, b):
    L = math.dist(a, b); return ((b[0] - a[0]) / L, (b[1] - a[1]) / L), L
def at(a, u, s): return (a[0] + u[0] * s, a[1] + u[1] * s)

def side_dashes(a, b, kdash, gap, lw):
    """Dashes of equal length and equal gaps, the first and the last starting exactly at the corners."""
    u, L = unit(a, b); d = (L - (kdash - 1) * gap) / kdash
    return u, L, d, [(i * (d + gap), i * (d + gap) + d) for i in range(kdash)]

def warren_dashed2(gap=1.1, kh=6, kv=5, lw=0.5, outline=0.2, tc=1.6, tw=1.15, x0=3.0, x1=21.0, y0=5.0, y1=19.0, n=3, clear=0.3, ddiag=1.65):
    outer = Pg2([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    frm = frame(outer, tc)
    ci = outer.buffer(-tc / 2, join_style=2); xa, ya, xb, yb = ci.bounds
    xs = [xa + (xb - xa) * i / n for i in range(n + 1)]
    diag = [((xs[i], yb), (xs[i + 1], ya)) if i % 2 == 0 else ((xs[i], ya), (xs[i + 1], yb)) for i in range(n)]
    wb = [bar(a, b, tw).intersection(outer) for a, b in diag]
    out = hollow([frm] + wb, outline=outline)
    C = [(xa, ya), (xb, ya), (xb, yb), (xa, yb)]                       # corners, clockwise from top-left
    sides = [(C[0], C[1], kh), (C[1], C[2], kv), (C[2], C[3], kh), (C[3], C[0], kv)]
    sd = [side_dashes(a, b, k, gap, lw) for a, b, k in sides]
    stroke = f'fill="none" stroke="{FEAT}" stroke-width="{lw}" stroke-linecap="round" stroke-linejoin="round"'
    other = []                                                          # dash geometries for the clearance tests
    paths = []
    # interior dashes of each side
    for (a, b, k), (u, L, d, ds) in zip(sides, sd):
        for (s0, s1) in ds[1:-1]:
            p0, p1 = at(a, u, s0 + lw / 2), at(a, u, s1 - lw / 2); paths.append(f"M{p0[0]:.2f} {p0[1]:.2f}L{p1[0]:.2f} {p1[1]:.2f}"); other.append(LS2([p0, p1]))
    # corner dashes: one L-shaped dash at each corner, made of the end of one side and the start of the next
    for i in range(4):
        a, b, k = sides[i]; u, L, d, ds = sd[i]
        a2, b2, k2 = sides[(i + 1) % 4]; u2, L2, d2, ds2 = sd[(i + 1) % 4]
        pA = at(b, (-u[0], -u[1]), d - lw / 2); pB = at(a2, u2, d2 - lw / 2)
        paths.append(f"M{pA[0]:.2f} {pA[1]:.2f}L{b[0]:.2f} {b[1]:.2f}L{pB[0]:.2f} {pB[1]:.2f}"); other += [LS2([pA, b]), LS2([b, pB])]
    # diagonals: first dash starts as close to the node as the neighbours allow
    def pick_inset(node, direction, others_lines, start=0.0):
        s = start
        while s < 3.0:
            p0 = at(node, direction, s); p1 = at(node, direction, s + 0.9)
            probe = LS2([p0, p1])
            if all(probe.distance(g) >= lw + clear for g in others_lines): return s
            s += 0.05
        return s
    diag_lines = [LS2(list(d_)) for d_ in diag]
    info = []
    for j, (a, b) in enumerate(diag):
        u, L = unit(a, b)
        oth_lines = other + [g for q, g in enumerate(diag_lines) if q != j]
        ia = pick_inset(a, u, oth_lines); ib = pick_inset(b, (-u[0], -u[1]), oth_lines)
        avail = L - ia - ib; k = max(1, round((avail + gap) / (ddiag + gap))); d = (avail - (k - 1) * gap) / k
        for i in range(k):
            s0 = ia + i * (d + gap); p0, p1 = at(a, u, s0 + lw / 2), at(a, u, s0 + d - lw / 2)
            paths.append(f"M{p0[0]:.2f} {p0[1]:.2f}L{p1[0]:.2f} {p1[1]:.2f}")
        info.append((round(ia, 2), round(ib, 2), k, round(d, 2)))
    print("sides: dash h/v =", round(sd[0][2], 2), round(sd[1][2], 2), " gap", gap, "| diagonals (inset a, inset b, dashes, length):", info)
    for pth in paths: out += f'<path d="{pth}" {stroke}/>'
    return svg(out)

A = warren_dashed2()
B = warren_dashed2(gap=0.9, kh=7, kv=6, ddiag=1.3, clear=0.25)
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 2, 400, 400
    img = QImage(cw * cols, rh, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, (t, s) in enumerate([("A  longer dashes", A), ("B  shorter dashes", B)]):
        x = k * cw
        open(f"/tmp/wear_rec/icons/truss_dash2_{'AB'[k]}.svg", "w").write(s)
        p.drawImage(x + 20, 5, px(s, 360, 1)); p.drawImage(x + 140, 350, px(s, 24, 1)); p.drawImage(x + 190, 358, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 372, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b18_truss_n.png"); print("ok")
