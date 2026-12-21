import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from tru9 import *

def warren_dashed3(p=2.6, d=1.6, kh=6, kv=5, Hover=None, lw=0.5, outline=0.2, tc=1.6, tw=1.15, n=3, clear=0.3, ctr=(12.0, 12.0)):
    g = p - d
    W, H = kh * p, (Hover if Hover else kv * p)
    xa, xb = ctr[0] - W / 2, ctr[0] + W / 2; ya, yb = ctr[1] - H / 2, ctr[1] + H / 2
    outer = Pg2([(xa - tc / 2, ya - tc / 2), (xb + tc / 2, ya - tc / 2), (xb + tc / 2, yb + tc / 2), (xa - tc / 2, yb + tc / 2)])
    frm = frame(outer, tc)
    xs = [xa + W * i / n for i in range(n + 1)]
    diag = [((xs[i], yb), (xs[i + 1], ya)) if i % 2 == 0 else ((xs[i], ya), (xs[i + 1], yb)) for i in range(n)]
    wb = [bar(a, b, tw).intersection(outer) for a, b in diag]
    out = hollow([frm] + wb, outline=outline)
    sides = [((xa, ya), (xb, ya), kh), ((xb, ya), (xb, yb), kv), ((xb, yb), (xa, yb), kh), ((xa, yb), (xa, ya), kv)]
    groups = []                                  # one list of dash geometries per line
    paths = []
    def emit(a, u, s0, d_):
        p0, p1 = at(a, u, s0 + lw / 2), at(a, u, s0 + d_ - lw / 2)
        paths.append(f"M{p0[0]:.2f} {p0[1]:.2f}L{p1[0]:.2f} {p1[1]:.2f}"); return LS2([p0, p1])
    side_geo = []
    for a, b, k in sides:
        u, L = unit(a, b); gr = []
        mg = (L - (k * d + (k - 1) * g)) / 2
        for i in range(k): gr.append(emit(a, u, mg + i * p, d))          # equal margins at both ends, identical dash and gap
        groups.append(gr); side_geo += gr
    diag_lines = [LS2(list(x)) for x in diag]
    def first_ok(node, direction, lines):
        s = 0.0
        while s < 4.0:
            probe = LS2([at(node, direction, s), at(node, direction, s + d)])
            if all(probe.distance(q) >= lw + clear for q in lines): return s
            s += 0.02
        return s
    info = []
    for j, (a, b) in enumerate(diag):
        u, L = unit(a, b); ub = (-u[0], -u[1])
        lines = side_geo + [q for t, q in enumerate(diag_lines) if t != j]
        ia, ib = first_ok(a, u, lines), first_ok(b, ub, lines)
        k = int((L - ia - ib + g) // p); slack = L - ia - ib - (k * d + (k - 1) * g)
        ia += slack / 2; ib += slack / 2
        gr = [emit(a, u, ia + i * p, d) for i in range(k)]; groups.append(gr)
        info.append((k, round(ia, 2), round(ib, 2)))
    # verification: smallest centre-to-centre distance between dashes that belong to different lines
    md = min(x.distance(y) for i in range(len(groups)) for j in range(i + 1, len(groups)) for x in groups[i] for y in groups[j])
    print(f"p={p} dash={d} gap={g:.2f}  box {W:.1f}x{H:.1f}  side dashes {kh}/{kv}; diagonal (dashes, start margin, end margin) {info}; closest two dashes of different lines: {md:.2f} (line width {lw})")
    for q in paths: out += f'<path d="{q}" fill="none" stroke="{FEAT}" stroke-width="{lw}" stroke-linecap="round"/>'
    return svg(out)

A = warren_dashed3(p=2.6, d=1.6, kh=6, kv=5, Hover=13.2, clear=0.2)
B = warren_dashed3(p=1.95, d=1.2, kh=8, kv=7, Hover=13.9, clear=0.2)
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 2, 400, 400
    img = QImage(cw * cols, rh, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, (t, s) in enumerate([("A  longer dashes", A), ("B  shorter dashes", B)]):
        x = k * cw
        open(f"/tmp/wear_rec/icons/truss_dash3_{'AB'[k]}.svg", "w").write(s)
        p.drawImage(x + 20, 5, px(s, 360, 1)); p.drawImage(x + 140, 350, px(s, 24, 1)); p.drawImage(x + 190, 358, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 372, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b18_truss_p.png"); print("ok")
