import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from fen1 import *

R0, CX, CY = 2.7, 12.0, 12.0
clipR = rect_poly(2.0, 3.8, 22.0, 20.2)

def hex_edges(clip, cx=CX, cy=CY, R=R0):
    """Every hexagon edge, tagged with its direction (0 vertical, 1 rising, 2 falling), clipped to the rectangle."""
    edges = []; w = math.sqrt(3) * R; seen = set(); verts = {}
    for r in range(-8, 9):
        for c in range(-8, 9):
            hx = cx + c * w + (r % 2) * w / 2; hy = cy + r * 1.5 * R
            pts = [(hx + R * math.cos(math.radians(90 + 60 * i)), hy + R * math.sin(math.radians(90 + 60 * i))) for i in range(6)]
            for i in range(6):
                a, b = pts[i], pts[(i + 1) % 6]
                key = tuple(sorted(((round(a[0], 2), round(a[1], 2)), (round(b[0], 2), round(b[1], 2)))))
                if key in seen: continue
                seen.add(key)
                ang = round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))) % 180
                d = 0 if abs(ang - 90) < 5 else (1 if ang > 90 else 2)
                l = LS3([a, b]).intersection(clip)
                if not l.is_empty and l.geom_type == "LineString": edges.append((d, l))
            for p_ in pts:
                if clip.contains(Pt2(*p_)): verts[(round(p_[0], 2), round(p_[1], 2))] = p_
    return edges, list(verts.values())
from shapely.geometry import Point as Pt2
EDGES, VERTS = hex_edges(clipR)
LINES = [l for _, l in EDGES]

def wire_group(w, col): return wires(LINES, w, col)
# 1 thinner wires, 2 heavier wires
S1 = svg(wire_group(0.4, WIRE))
S2 = svg(wire_group(0.95, WIRE))
# 3 gradient: light at the top left, deep blue at the bottom right
grad = ('<defs><linearGradient id="gw" gradientUnits="userSpaceOnUse" x1="2" y1="3.8" x2="22" y2="20.2">'
        '<stop offset="0" stop-color="#8fb8f7"/><stop offset="0.5" stop-color="#3369d3"/><stop offset="1" stop-color="#14327a"/></linearGradient></defs>')
S3 = svg(grad + wire_group(0.75, "url(#gw)"))
# 4 hollow wires: each wire is a tube drawn as an outline round the whole mesh
tubes = UU([l.buffer(0.5, cap_style=1, join_style=1) for l in LINES])
geoms = tubes.geoms if tubes.geom_type == "MultiPolygon" else [tubes]
S4 = svg("".join(f'<path d="{pof(g)}" fill="#ffffff" fill-opacity="0.0" fill-rule="evenodd" stroke="{INK}" stroke-width="0.22" stroke-linejoin="round"/>' for g in geoms)
         + wire_group(0.4, WIRE))
# 5 twisted joints: a small ring where the wires twist together
S5 = svg(wire_group(0.55, WIRE) + "".join(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="0.62" fill="#ffffff" stroke="{WIRE}" stroke-width="0.4"/>' for x, y in VERTS))
# 6 three tones by wire direction, lit from the top left like the other icons
tone = {0: "#2c58b5", 1: "#8fb8f7", 2: "#3369d3"}
S6 = svg("".join(wires([l for d_, l in EDGES if d_ == d], 0.8, tone[d]) for d in (0, 2, 1)))
OPT = [("1  thinner wires", S1), ("2  heavier wires", S2), ("3  gradient wires", S3), ("4  hollow wires", S4), ("5  twisted joints", S5), ("6  three tones by direction", S6)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 3, 330, 380
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, (t, s) in enumerate(OPT):
        x = (k % cols) * cw; y = (k // cols) * rh
        open(f"/tmp/wear_rec/icons/fence_style_{k+1}.svg", "w").write(s)
        p.drawImage(x + 15, y + 5, px(s, 300, 1)); p.drawImage(x + 115, y + 315, px(s, 24, 1)); p.drawImage(x + 160, y + 323, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 350, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b19_fence_c.png"); print("ok", len(EDGES), len(VERTS))
