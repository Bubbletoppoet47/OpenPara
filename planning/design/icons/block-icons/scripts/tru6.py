import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from tru4 import *      # pof, build helpers, bar, frame, Pg2, UU, INK, svg, px, cam_for ...

def hollow(groups, outline=0.53, fill="none", fillop=None):
    """groups: list of geometries (members). One outline round the union; interior hollow."""
    u = UU(groups)
    geoms = u.geoms if u.geom_type == "MultiPolygon" else [u]
    s = ""
    for g in geoms:
        extra = f' fill="{fill}"' if fillop is None else f' fill="{fill}" fill-opacity="{fillop}"'
        s += f'<path d="{pof(g)}"{extra} fill-rule="evenodd" stroke="{INK}" stroke-width="{outline}" stroke-linejoin="round"/>'
    return s

# ---------- 2-D box trusses ----------
def box2d(kind, x0=3.0, x1=21.0, y0=5.0, y1=19.0, tc=1.5, tw=1.0, n=3):
    outer = Pg2([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    frm = frame(outer, tc)
    ci = outer.buffer(-tc / 2, join_style=2)               # centre-line rectangle
    xa, ya, xb, yb = ci.bounds
    xs = [xa + (xb - xa) * i / n for i in range(n + 1)]
    mem = []
    if kind == "pratt":
        for i in range(1, n): mem.append(((xs[i], ya), (xs[i], yb)))
        for i in range(n):
            mem.append(((xs[i], ya), (xs[i + 1], yb)) if i < n / 2 else ((xs[i + 1], ya), (xs[i], yb)))
    elif kind == "warren":
        for i in range(n): mem.append(((xs[i], yb), (xs[i + 1], ya)) if i % 2 == 0 else ((xs[i], ya), (xs[i + 1], yb)))
    elif kind == "x":
        for i in range(n): mem += [((xs[i], ya), (xs[i + 1], yb)), ((xs[i], yb), (xs[i + 1], ya))]
        for i in range(1, n): mem.append(((xs[i], ya), (xs[i], yb)))
    wb = [bar(a, b, tw).intersection(outer) for a, b in mem]
    return svg(hollow([frm] + wb))

# ---------- 3-D box trusses (isometric, only the three visible faces) ----------
def box3d(L, D, H, n, front="pratt", top="cross", end="x", tc=1.25, tw=0.95, fit=20.5, ctr=(12.0, 12.3)):
    world = [(u, v, z) for u in (0, L) for v in (0, D) for z in (0, H)]
    c = cam_for(world, fit, ctr)
    us = [L * i / n for i in range(n + 1)]
    chords, webs = [], []
    def seg(p, q, lst, t): lst.append(bar(c(*p), c(*q), t, cap=3))
    # chords: visible edges of the box
    for (v, z) in [(0, H), (0, 0), (D, H)]: seg((0, v, z), (L, v, z), chords, tc)       # long edges along u
    for (u, v) in [(0, 0), (L, 0), (L, D)]: seg((u, v, 0), (u, v, H), chords, tc)       # vertical edges
    seg((L, 0, H), (L, D, H), chords, tc); seg((L, 0, 0), (L, D, 0), chords, tc); seg((0, 0, H), (0, D, H), chords, tc)         # end-face edges along v
    # front face (v = 0)
    for i in range(1, n): seg((us[i], 0, 0), (us[i], 0, H), webs, tw)
    for i in range(n):
        a, b = (us[i], us[i + 1])
        if front == "pratt": seg((a, 0, H), (b, 0, 0), webs, tw) if i < n / 2 else seg((b, 0, H), (a, 0, 0), webs, tw)
        elif front == "warren": seg((a, 0, 0), (b, 0, H), webs, tw) if i % 2 == 0 else seg((a, 0, H), (b, 0, 0), webs, tw)
        elif front == "x": seg((a, 0, 0), (b, 0, H), webs, tw); seg((a, 0, H), (b, 0, 0), webs, tw)
    # top face (z = H)
    if top == "cross":
        for i in range(1, n): seg((us[i], 0, H), (us[i], D, H), webs, tw)
    elif top == "warren":
        for i in range(n):
            a, b = us[i], us[i + 1]
            seg((a, 0, H), (b, D, H), webs, tw) if i % 2 == 0 else seg((a, D, H), (b, 0, H), webs, tw)
    elif top == "x":
        for i in range(n): seg((us[i], 0, H), (us[i + 1], D, H), webs, tw); seg((us[i], D, H), (us[i + 1], 0, H), webs, tw)
    # end face (u = L)
    if end == "x": seg((L, 0, 0), (L, D, H), webs, tw); seg((L, D, 0), (L, 0, H), webs, tw)
    elif end == "diag": seg((L, 0, 0), (L, D, H), webs, tw)
    return svg(hollow(chords + webs))

S2 = [("1  2-D box: Pratt", box2d("pratt")), ("2  2-D box: Warren", box2d("warren")), ("3  2-D box: X-braced", box2d("x"))]
S3 = [("4  3-D box: cube, braced faces", box3d(1, 1, 1, 1, front="x", top="x", end="x", fit=17.5)),
      ("5  3-D box: 3 bays, Pratt side", box3d(3, 1, 1, 3, front="pratt", top="cross", end="x")),
      ("6  3-D box: 3 bays, Warren side", box3d(3, 1, 1, 3, front="warren", top="warren", end="diag"))]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 3, 300, 330
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, (t, s) in enumerate(S2 + S3):
        x = (k % cols) * cw; y = (k // cols) * rh
        open(f"/tmp/wear_rec/icons/truss_box_{k+1}.svg", "w").write(s)
        p.drawImage(x + 20, y + 5, px(s, 260, 1)); p.drawImage(x + 90, y + 270, px(s, 24, 1)); p.drawImage(x + 130, y + 278, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 300, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b18_truss_i.png"); print("ok")
