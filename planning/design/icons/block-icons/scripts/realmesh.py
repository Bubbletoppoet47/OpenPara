import sys, math
sys.path[:0] = ["/tmp/wear_rec/icons"]
import numpy as np
from scipy.spatial import Delaunay
from shapely.geometry import Polygon, Point, LineString
from s2d2 import OUTLINE, OD, PUR, INK, px, svg, QImage, QPainter, QColor, QFont, QRect, Qt

POLY = Polygon(OUTLINE)
CORNERS = [OUTLINE[3], OUTLINE[4], OUTLINE[9], OUTLINE[10]]      # the four flange-to-web junctions (re-entrant)


def hfun(p, hmin, hmax, R):
    d = min(math.hypot(p[0] - c[0], p[1] - c[1]) for c in CORNERS)
    t = min(1.0, d / R)
    return hmin + (hmax - hmin) * t * t * (3 - 2 * t)


def make(hmin, hmax, R=4.0, seed=3, smooth=25):
    rng = np.random.default_rng(seed)
    nodes = []
    n_b = 0
    pts = OUTLINE + [OUTLINE[0]]
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        L = math.hypot(x1 - x0, y1 - y0)
        h = hfun(((x0 + x1) / 2, (y0 + y1) / 2), hmin, hmax, R)
        n = max(1, round(L / h))
        for k in range(n):
            nodes.append((x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n))
    n_b = len(nodes)
    bnd = POLY.exterior
    xmin, ymin, xmax, ymax = POLY.bounds
    cand = np.column_stack([rng.uniform(xmin, xmax, 60000), rng.uniform(ymin, ymax, 60000)])
    for c in cand:
        p = Point(c)
        if not POLY.contains(p): continue
        h = hfun(c, hmin, hmax, R)
        if bnd.distance(p) < 0.62 * h: continue
        arr = np.array(nodes)
        if np.min(np.hypot(arr[:, 0] - c[0], arr[:, 1] - c[1])) < 0.85 * h: continue
        nodes.append((c[0], c[1]))
    P = np.array(nodes)
    tri = Delaunay(P)
    keep = []
    for s in tri.simplices:
        a, b, c = P[s]
        area = 0.5 * abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1]))
        if area < 1e-4: continue
        ok = POLY.buffer(1e-6).contains(Point((a + b + c) / 3))
        for u, v in ((a, b), (b, c), (c, a)):
            if not POLY.buffer(1e-6).contains(Point((u + v) / 2)): ok = False
        if ok: keep.append(tuple(s))
    # light smoothing of the interior nodes
    nbr = {i: set() for i in range(len(P))}
    for s in keep:
        for i in s:
            for j in s:
                if i != j: nbr[i].add(j)
    for _ in range(smooth):
        Q = P.copy()
        for i in range(n_b, len(P)):
            if nbr[i]:
                Q[i] = 0.5 * P[i] + 0.5 * np.mean([P[j] for j in nbr[i]], axis=0)
        P = Q
    edges = set()
    for s in keep:
        for i, j in ((s[0], s[1]), (s[1], s[2]), (s[2], s[0])):
            edges.add((min(i, j), max(i, j)))
    d = "".join(f"M{P[i][0]:.3f} {P[i][1]:.3f}L{P[j][0]:.3f} {P[j][1]:.3f}" for i, j in sorted(edges))
    # quality: smallest angle of every element
    angs = []
    for s in keep:
        a, b, c = P[list(s)]
        for (u, v, w) in ((a, b, c), (b, c, a), (c, a, b)):
            e1, e2 = v - u, w - u
            angs.append(math.degrees(math.acos(max(-1, min(1, np.dot(e1, e2) / (np.linalg.norm(e1) * np.linalg.norm(e2)))))))
    m = np.array(angs).reshape(-1, 3).min(axis=1)
    return d, dict(elements=len(keep), nodes=len(P), min_angle=float(m.min()), below20=float((m < 20).mean()))


def svg4(fill, md, mw=0.16):
    out = f'<path d="{OD}" fill="{fill}" stroke="none"/>'
    out += f'<path d="{md}" fill="none" stroke="{INK}" stroke-width="{mw}" stroke-linecap="round"/>'
    out += f'<path d="{OD}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">{out}</svg>'


if __name__ == "__main__":
    V = [("R1  even size 0.80", (0.80, 0.80)), ("R2  finer at the junctions", (0.45, 1.0)), ("R3  finer overall 0.55", (0.55, 0.55))]
    res = []
    for t, (hmn, hmx) in V:
        d, q = make(hmn, hmx)
        print(t, q)
        res.append((t, svg4(PUR, d)))
    cw = 300
    img = QImage(cw * 3, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (t, s) in enumerate(res):
        x = i * cw
        p.drawImage(x + 25, 0, px(s, 250, 1))
        p.drawImage(x + 100, 252, px(s, 24, 1)); p.drawImage(x + 140, 260, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 304, cw, 30), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, t)
    p.end(); img.save("/tmp/wear_rec/icons/b4_static2d_g.png"); print("ok")
