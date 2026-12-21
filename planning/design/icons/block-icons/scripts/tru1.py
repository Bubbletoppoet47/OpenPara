import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from vis5 import *
from shapely.geometry import LineString, Point
from shapely.ops import unary_union
FEAT = icon_kit._tone("feat")["acc"]          # #3369d3
print("feat", FEAT)

def bar(p0, p1, t, cap=2):
    return LineString([p0, p1]).buffer(t / 2, cap_style=cap, join_style=2)

def truss_svg(members, joints=(), jr=0.0, outline=0.53, inner=0.3):
    """members: list of (p0, p1, thickness, colour). All bars are filled, then the outline of their union is drawn once, so crossings stay clean."""
    s = ""
    polys = []
    for p0, p1, t, col in members:
        g = bar(p0, p1, t); polys.append(g)
        s += f'<path d="{path_of(g)}" fill="{col}" stroke="none"/>'
    u = unary_union(polys)
    geoms = u.geoms if u.geom_type == "MultiPolygon" else [u]
    for g in geoms:
        s += f'<path d="{path_of(g)}" fill="none" stroke="{INK}" stroke-width="{outline}" stroke-linejoin="round"/>'
        for h in g.interiors:
            s += f'<path d="{P2(list(h.coords))}" fill="none" stroke="{INK}" stroke-width="{outline}" stroke-linejoin="round"/>'
    for (x, y) in joints:
        s += f'<circle cx="{x}" cy="{y}" r="{jr}" fill="#ffffff" stroke="{INK}" stroke-width="0.4"/>'
    return s

CH, WB = BODY, FEAT
# A  a Warren truss, parallel chords
xs = [2.5 + 3.8 * i for i in range(6)]
pts = [(xs[i], 17.2 if i % 2 == 0 else 6.8) for i in range(6)]
memA = [((2.5, 6.8), (21.5, 6.8), 2.0, CH), ((2.5, 17.2), (21.5, 17.2), 2.0, CH)] + [(pts[i], pts[i + 1], 1.5, WB) for i in range(5)]
A_ = svg(truss_svg(memA))
# B  a roof (Fink) truss
ap, el, er = (12, 4.8), (2.5, 17.5), (21.5, 17.5)
b1, b2, rl, rr = (8.8, 17.5), (15.2, 17.5), (7.25, 11.15), (16.75, 11.15)
memB = [(el, er, 2.0, CH), (el, ap, 2.0, CH), (er, ap, 2.0, CH), (ap, b1, 1.4, WB), (ap, b2, 1.4, WB), (rl, b1, 1.4, WB), (rr, b2, 1.4, WB)]
B_ = svg(truss_svg(memB))
# C  the original shape (a flat-topped trapezoid with a W) in the new style
memC = [((3, 18), (21, 18), 2.0, CH), ((7.6, 7.2), (16.4, 7.2), 2.0, CH), ((3, 18), (7.6, 7.2), 2.0, CH), ((21, 18), (16.4, 7.2), 2.0, CH),
        ((7.6, 7.2), (12, 18), 1.5, WB), ((12, 18), (16.4, 7.2), 1.5, WB)]
C_ = svg(truss_svg(memC))
# D  a 3-D truss in the family's isometric view: two Warren trusses joined by cross bars
Lw, Hh, Dd, n = 6.0, 2.0, 1.8, 4
cam = None
world = [(u, v, z) for u in (0, Lw) for v in (0, Dd) for z in (0, Hh)]
cD = cam_for(world, 20.0, (12.2, 12.0))
def bars3(v, col_c, col_w, tc=1.15, tw=0.9):
    out = []
    out.append(((0, v, Hh), (Lw, v, Hh), tc, col_c)); out.append(((0, v, 0), (Lw, v, 0), tc, col_c))
    xs3 = [Lw * i / n for i in range(n + 1)]
    for i in range(n):
        a = (xs3[i], v, 0 if i % 2 == 0 else Hh); b = (xs3[i + 1], v, Hh if i % 2 == 0 else 0)
        out.append((a, b, tw, col_w))
    return out
def to2(m): return [(cD(*p0), cD(*p1), t, c) for p0, p1, t, c in m]
back = to2(bars3(Dd, lighten(BODY, 0.35), lighten(FEAT, 0.45)))
cross = to2([((Lw * i / n, 0, Hh), (Lw * i / n, Dd, Hh), 0.9, lighten(BODY, 0.2)) for i in range(0, n + 1, 2)] + [((Lw * i / n, 0, 0), (Lw * i / n, Dd, 0), 0.9, lighten(BODY, 0.2)) for i in range(0, n + 1, 2)])
front = to2(bars3(0, BODY, FEAT))
D_ = svg(truss_svg(back, outline=0.4) + truss_svg(cross, outline=0.4) + truss_svg(front))
# E  one member with its angled cuts and its length
barE = Pg([(3.0, 6.0), (20.0, 6.0), (17.2, 14.0), (5.8, 14.0)])          # a flat bar cut at an angle at both ends (a trapezoid)
E_ = svg(f'<path d="{P2(list(barE.exterior.coords))}" fill="{BODY}" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
         + f'<path d="M3.0 6.0L5.8 14.0" fill="none" stroke="{FEAT}" stroke-width="1.0" stroke-linecap="round"/><path d="M20.0 6.0L17.2 14.0" fill="none" stroke="{FEAT}" stroke-width="1.0" stroke-linecap="round"/>'
         + line("M3 18H20.0M3 16.6V19.4M20.0 16.6V19.4", 0.5) )
OPT = [("original", None), ("A  Warren truss", A_), ("B  roof (Fink) truss", B_), ("C  the original shape, redrawn", C_), ("D  a 3-D truss", D_), ("E  one member with its cuts", E_)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import wb_kit; wb_kit.ready()
    cols, cw, rh = 3, 300, 340
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i, (t, s) in enumerate(OPT):
        x = (i % cols) * cw; y = (i // cols) * rh
        if s is None:
            p.drawPixmap(x + 20, y + 10, 260, 260, icon_kit.pixmap("wb_truss", 260, 1))
            p.drawPixmap(x + 90, y + 280, 24, 24, icon_kit.pixmap("wb_truss", 24, 1)); p.drawPixmap(x + 130, y + 288, 16, 16, icon_kit.pixmap("wb_truss", 16, 1))
        else:
            p.drawImage(x + 20, y + 10, px(s, 260, 1)); p.drawImage(x + 90, y + 280, px(s, 24, 1)); p.drawImage(x + 130, y + 288, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 312, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b18_truss_a.png"); print("ok")
