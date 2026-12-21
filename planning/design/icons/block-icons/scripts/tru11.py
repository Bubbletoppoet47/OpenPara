import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from tru10 import *

def make_seq(style):
    """Return (elements(k) -> [(offset, visible length)], length(k), first element length, cap)."""
    kind, a, b, g, cap = style          # kind: 'dash' | 'alt'  a = main dash, b = second element (alt only), g = gap
    def elements(k):
        out = []; pos = 0.0
        if kind == "dash":
            for i in range(k): out.append((pos, a)); pos += a + g
        else:                           # main dash, gap, second element, gap, main dash ... ends with a main dash
            for i in range(k):
                out.append((pos, a)); pos += a + g
                if i < k - 1: out.append((pos, b)); pos += b + g
        return out
    def length(k):
        return (k * a + (k - 1) * g) if kind == "dash" else (k * a + (k - 1) * b + (2 * k - 2) * g)
    return elements, length, a, cap

def dashed_style(style, Hfix=None, Wt=15.6, Ht=13.2, lw=0.5, outline=0.2, tc=1.6, tw=1.15, n=3, clear=0.2, ctr=(12.0, 12.0), label=""):
    elements, length, first, cap = make_seq(style); g = style[3]
    kh = min(range(2, 14), key=lambda k: abs(length(k) + g - Wt)); kv = min(range(2, 14), key=lambda k: abs(length(k) + g - Ht))
    W, H = length(kh) + g, (Hfix if Hfix else length(kv) + g)
    xa, xb = ctr[0] - W / 2, ctr[0] + W / 2; ya, yb = ctr[1] - H / 2, ctr[1] + H / 2
    outer = Pg2([(xa - tc / 2, ya - tc / 2), (xb + tc / 2, ya - tc / 2), (xb + tc / 2, yb + tc / 2), (xa - tc / 2, yb + tc / 2)])
    frm = frame(outer, tc)
    xs = [xa + W * i / n for i in range(n + 1)]
    diag = [((xs[i], yb), (xs[i + 1], ya)) if i % 2 == 0 else ((xs[i], ya), (xs[i + 1], yb)) for i in range(n)]
    wb = [bar(a_, b_, tw).intersection(outer) for a_, b_ in diag]
    out = hollow([frm] + wb, outline=outline)
    paths, geos = [], []
    def emit(a_, u, s0, ln):
        inset = lw / 2 if cap == "round" else 0.0
        l2 = max(ln - 2 * inset, 0.01)
        p0 = at(a_, u, s0 + inset); p1 = at(a_, u, s0 + inset + l2)
        paths.append((f"M{p0[0]:.2f} {p0[1]:.2f}L{p1[0]:.2f} {p1[1]:.2f}")); geos.append(LS2([p0, p1])); return geos[-1]
    sides = [((xa, ya), (xb, ya), kh), ((xb, ya), (xb, yb), kv), ((xb, yb), (xa, yb), kh), ((xa, yb), (xa, ya), kv)]
    groups = []; side_geo = []
    for a_, b_, k in sides:
        u, L = unit(a_, b_); mg = (L - length(k)) / 2
        gr = [emit(a_, u, mg + o, ln) for o, ln in elements(k)]; groups.append(gr); side_geo += gr
    dl = [LS2(list(x)) for x in diag]
    def first_ok(node, direction, lines):
        s = 0.0
        while s < 4.5:
            probe = LS2([at(node, direction, s), at(node, direction, s + max(first, 0.4))])
            if all(probe.distance(q) >= lw + clear for q in lines): return s
            s += 0.02
        return s
    info = []
    for j, (a_, b_) in enumerate(diag):
        u, L = unit(a_, b_); ub = (-u[0], -u[1])
        lines = side_geo + [q for t, q in enumerate(dl) if t != j]
        ia, ib = first_ok(a_, u, lines), first_ok(b_, ub, lines)
        k = max(kk for kk in range(1, 15) if length(kk) <= L - ia - ib)
        slack = L - ia - ib - length(k); ia += slack / 2
        groups.append([emit(a_, u, ia + o, ln) for o, ln in elements(k)]); info.append(k)
    md = min(x.distance(y) for i in range(len(groups)) for j in range(i + 1, len(groups)) for x in groups[i] for y in groups[j])
    print(f"{label:28s} box {W:.1f}x{H:.1f}  side dashes {kh}/{kv}  diagonal dashes {info}  closest different-line pair {md:.2f}")
    capattr = "round" if cap == "round" else "butt"
    for q in paths: out += f'<path d="{q}" fill="none" stroke="{FEAT}" stroke-width="{lw}" stroke-linecap="{capattr}"/>'
    return svg(out)

STY = [("1  long dashes (round ends)", ("dash", 1.6, 0, 1.0, "round")),
       ("2  long dashes (square ends)", ("dash", 1.6, 0, 1.0, "butt")),
       ("3  dash and dot (centre line)", ("alt", 1.6, 0.5, 0.7, "round")),
       ("4  long and short dashes", ("alt", 1.6, 0.6, 0.6, "round")),
       ("5  dots", ("dash", 0.5, 0, 0.9, "round")),
       ("6  short dashes", ("dash", 1.0, 0, 0.7, "round"))]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 3, 330, 380
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, (t, st) in enumerate(STY):
        s = dashed_style(st, Hfix=(13.2 if k < 2 else None), label=t); open(f"/tmp/wear_rec/icons/truss_style_{k+1}.svg", "w").write(s)
        x = (k % cols) * cw; y = (k // cols) * rh
        p.drawImage(x + 15, y + 5, px(s, 300, 1)); p.drawImage(x + 115, y + 315, px(s, 24, 1)); p.drawImage(x + 160, y + 323, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 350, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b18_truss_r.png"); print("ok")
