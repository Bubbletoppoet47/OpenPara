import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from tru1 import *
from shapely.geometry import Polygon as Pg2, LineString as LS
from shapely.ops import unary_union as UU

def frame(outer, t):
    inner = outer.buffer(-t, join_style=2, mitre_limit=10)
    return outer.difference(inner)

def build(layers, outline=0.53):
    """layers: list of (geom, colour) drawn in order; one outline around the union of all."""
    s = ""
    for g, col in layers:
        s += f'<path d="{path_of(g)}" fill="{col}" stroke="none"/>'
    u = UU([g for g, _ in layers])
    geoms = u.geoms if u.geom_type == "MultiPolygon" else [u]
    for g in geoms:
        s += f'<path d="{P2(list(g.exterior.coords))}" fill="none" stroke="{INK}" stroke-width="{outline}" stroke-linejoin="round"/>'
        for h in g.interiors:
            s += f'<path d="{P2(list(h.coords))}" fill="none" stroke="{INK}" stroke-width="{outline}" stroke-linejoin="round"/>'
    return s

def webs(pairs, t, clip):
    return [(bar(a, b, t).intersection(clip), FEAT) for a, b in pairs]

# A  Warren truss: rectangular frame (chords + end posts omitted -> only chords), diagonals clipped to the frame
outerA = Pg2([(2.5, 5.5), (21.5, 5.5), (21.5, 18.5), (2.5, 18.5)])
n = 5; xs = [2.5 + 19.0 * i / n for i in range(n + 1)]
pts = [(xs[i], 17.5 if i % 2 == 0 else 6.5) for i in range(n + 1)]
chA = [(Pg2([(2.5, 5.5), (21.5, 5.5), (21.5, 7.5), (2.5, 7.5)]), BODY), (Pg2([(2.5, 16.5), (21.5, 16.5), (21.5, 18.5), (2.5, 18.5)]), BODY)]
A2 = svg(build(chA + webs([(pts[i], pts[i + 1]) for i in range(n)], 1.5, outerA)))

# B  roof (Fink) truss: mitred triangular frame, web members clipped to it
outerB = Pg2([(2.0, 18.5), (22.0, 18.5), (12.0, 4.5)])
fB = frame(outerB, 2.1)
ap = (12.0, 4.5)
rl, rr = (7.0, 11.5), (17.0, 11.5)       # mid-rafter points
b1, b2 = (8.7, 17.5), (15.3, 17.5)
B2 = svg(build([(fB, BODY)] + webs([(ap, b1), (ap, b2), (rl, b1), (rr, b2)], 1.4, outerB)))

# C  the original trapezoid with a W web, mitred frame
outerC = Pg2([(2.0, 18.5), (22.0, 18.5), (17.0, 5.5), (7.0, 5.5)])
fC = frame(outerC, 2.1)
C2 = svg(build([(fC, BODY)] + webs([((7.6, 6.2), (12.0, 17.6)), ((12.0, 17.6), (16.4, 6.2))], 1.5, outerC)))

# D  a truss in the family's isometric view: front Warren truss lit, back truss behind it in a lighter tone
def iso_truss(depth_v, L, H, n, tc, tw, cc, cw):
    pts3 = [(L * i / n, depth_v, 0 if i % 2 == 0 else H) for i in range(n + 1)]
    items = [((0, depth_v, H), (L, depth_v, H), tc, cc), ((0, depth_v, 0), (L, depth_v, 0), tc, cc)]
    items += [(pts3[i], pts3[i + 1], tw, cw) for i in range(n)]
    return items
Lw, Hh, Dd, nn = 6.2, 2.4, 1.7, 4
world = [(u, v, z) for u in (0, Lw) for v in (0, Dd) for z in (0, Hh)]
cD = cam_for(world, 19.0, (12.2, 12.0))
def to_layers(items):
    out = []
    for p0, p1, t, col in items:
        out.append((bar(cD(*p0), cD(*p1), t), col))
    return out
back = to_layers(iso_truss(Dd, Lw, Hh, nn, 1.1, 0.85, lighten(BODY, 0.45), lighten(FEAT, 0.55)))
front = to_layers(iso_truss(0, Lw, Hh, nn, 1.3, 1.0, BODY, FEAT))
D2 = svg(build(back, outline=0.4) + build(front))
OPT = [("original", None), ("A  Warren truss", A2), ("B  roof (Fink) truss", B2), ("C  the original shape, redrawn", C2), ("D  an isometric truss", D2), ("E  one member with its cuts", E_)]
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
    p.end(); img.save("/tmp/wear_rec/icons/b18_truss_b.png"); print("ok")
