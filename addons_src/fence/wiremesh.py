"""wiremesh.py - the geometry of a wire mesh (chicken wire, welded mesh, chain link) laid in a plane inside a boundary.

No Qt and no shapely: numpy and scipy only (the offset of the boundary asks build123d for a 2D offset).  Nothing here models a single wire as a solid.  A mesh
is kept as a list of straight pieces of wire - each with its two ends in the plane, and for chicken wire the length of side it was cut from - so that a
panel of a few hundred wires is a few thousand numbers.  The picture of it (tube_mesh) and the read-outs (stats) are made from those pieces.

The boundary is NOT finished with a border wire.  The lattice is laid over the area and every wire is cut where the boundary crosses it, so that - as
with a real panel cut to size - the edge is raw: loose cut ends (the sticks of a welded mesh, the cut twists of chicken wire) that have to be tacked on.

Terms: "uv" are coordinates in the plane (Frame), a "ring" is a closed outline as an (N, 2) array (not repeating the first point), a "region" is a list of
(outer ring, [hole rings]).
"""
import math

import numpy as np

S3 = math.sqrt(3.0)
MAX_PIECES = 250000                    # more wires than this is refused: the mesh size is far too small for the area
PATTERNS = ("chicken", "welded", "chain")


class MeshError(ValueError):
    """A problem with the inputs of a mesh, in words for the person who typed them."""


# ------------------------------------------------------------------------------------------- the plane
class Frame:
    """A plane in space: origin o, normal n, in-plane axes ex and ey (ex x ey = n)."""

    def __init__(self, o, n, x=None):
        n = np.asarray(n, float)
        n = n / np.linalg.norm(n)
        cands = ([np.asarray(x, float)] if x is not None else []) + [np.array([1.0, 0, 0]), np.array([0, 1.0, 0])]
        ex = None
        for c in cands:
            v = c - float(c @ n) * n
            if float(np.linalg.norm(v)) > 1e-6:
                ex = v / np.linalg.norm(v)
                break
        if ex is None:
            ex = np.cross(n, [0, 0, 1.0])
            ex /= np.linalg.norm(ex)
        self.o, self.n, self.ex = np.asarray(o, float), n, ex
        self.ey = np.cross(n, ex)

    def uv(self, pts):
        d = np.asarray(pts, float).reshape(-1, 3) - self.o
        return np.stack([d @ self.ex, d @ self.ey], 1)

    def xyz(self, uv, w=0.0):
        uv = np.asarray(uv, float).reshape(-1, 2)
        w = np.asarray(w, float).reshape(-1, 1) if np.ndim(w) else float(w)
        return self.o + uv[:, :1] * self.ex + uv[:, 1:2] * self.ey + w * self.n

    def key(self):
        return tuple(np.round(np.concatenate([self.o, self.n, self.ex]), 5))


# ------------------------------------------------------------------------------------------- small 2D tools
def area(ring):
    """Signed area (positive when the ring runs counter-clockwise)."""
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def inside(pts, ring):
    """Even-odd test: which of the points (K, 2) are inside the ring."""
    pts = np.asarray(pts, float).reshape(-1, 2)
    x0, y0 = ring[:, 0], ring[:, 1]
    x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
    out = np.zeros(len(pts), bool)
    for a in range(0, len(pts), 4096):
        p = pts[a:a + 4096]
        px, py = p[:, 0:1], p[:, 1:2]
        cross = ((y0 <= py) & (y1 > py)) | ((y1 <= py) & (y0 > py))
        with np.errstate(divide="ignore", invalid="ignore"):
            xi = x0 + (py - y0) * (x1 - x0) / (y1 - y0)
        out[a:a + 4096] = (np.sum(cross & (px < xi), axis=1) % 2) == 1
    return out


def inside_rings(pts, rings):
    """Even-odd over several rings (outer rings and holes together)."""
    odd = np.zeros(len(pts), bool)
    for r in rings:
        odd ^= inside(pts, r)
    return odd


def interior_point(ring):
    """A point that lies inside the ring (the middle of the widest stretch of a horizontal line through it)."""
    ys = ring[:, 1]
    lo, hi = float(ys.min()), float(ys.max())
    x0, y0 = ring[:, 0], ring[:, 1]
    x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
    best = None
    for f in (0.5, 0.37, 0.63, 0.27, 0.73, 0.15, 0.85, 0.05, 0.95):
        y = lo + (hi - lo) * f
        cross = ((y0 <= y) & (y1 > y)) | ((y1 <= y) & (y0 > y))
        if not cross.any():
            continue
        xi = np.sort(x0[cross] + (y - y0[cross]) * (x1[cross] - x0[cross]) / (y1[cross] - y0[cross]))
        for a, b in zip(xi[0::2], xi[1::2]):
            if best is None or b - a > best[0]:
                best = (b - a, (0.5 * (a + b), y))
        if best is not None and best[0] > 1e-9 * max(1.0, hi - lo):
            break
    if best is None:
        return ring.mean(axis=0)
    return np.array(best[1])


# ------------------------------------------------------------------------------------------- outlines from pieces
def _union_find_labels(points, tol):
    """Label the points so that points closer than tol share a label."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    n = len(points)
    if n == 0:
        return np.zeros(0, int), 0
    pairs = cKDTree(points).query_pairs(tol, output_type="ndarray")
    if len(pairs) == 0:
        return np.arange(n), n
    g = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(n, n))
    k, lab = connected_components(g, directed=False)
    return lab, k


def split_segments(segs, tol):
    """Cut every segment (N, 2, 2) at the points where another segment crosses it or touches it (an end of another within tol of it), so that segments
    only meet at their ends.  Returns the pieces as (M, 2, 2)."""
    segs = np.asarray(segs, float).reshape(-1, 2, 2)
    n = len(segs)
    if n == 0:
        return segs
    A, B = segs[:, 0], segs[:, 1]
    D = B - A
    L2 = np.maximum(np.einsum("ij,ij->i", D, D), 1e-30)
    cuts = [[] for _ in range(n)]
    ends = segs.reshape(-1, 2)
    for a in range(0, n, 256):
        sl = slice(a, min(n, a + 256))
        Ai, Di, L2i = A[sl][:, None, :], D[sl][:, None, :], L2[sl][:, None]
        # ends of the others lying on this segment
        rel = ends[None, :, :] - Ai
        t = np.einsum("ijk,ijk->ij", rel, Di) / L2i
        foot = Ai + t[:, :, None] * Di
        dist = np.linalg.norm(ends[None, :, :] - foot, axis=2)
        near = (dist < tol) & (t > 1e-9) & (t < 1 - 1e-9)
        for ii, jj in zip(*np.nonzero(near)):
            cuts[a + ii].append(float(t[ii, jj]))
        # proper crossings
        Bj, Dj = A[None, :, :], D[None, :, :]
        den = Di[:, :, 0] * Dj[:, :, 1] - Di[:, :, 1] * Dj[:, :, 0]
        with np.errstate(divide="ignore", invalid="ignore"):
            rx, ry = Bj[:, :, 0] - Ai[:, :, 0], Bj[:, :, 1] - Ai[:, :, 1]
            ti = (rx * Dj[:, :, 1] - ry * Dj[:, :, 0]) / den
            tj = (rx * Di[:, :, 1] - ry * Di[:, :, 0]) / den
        ok = (np.abs(den) > 1e-12) & (ti > 1e-9) & (ti < 1 - 1e-9) & (tj > -1e-9) & (tj < 1 + 1e-9)
        for ii, jj in zip(*np.nonzero(ok)):
            cuts[a + ii].append(float(ti[ii, jj]))
    out = []
    for i in range(n):
        ts = [0.0] + sorted(cuts[i]) + [1.0]
        for t0, t1 in zip(ts[:-1], ts[1:]):
            if t1 - t0 > 1e-9:
                out.append([A[i] + D[i] * t0, A[i] + D[i] * t1])
    return np.array(out).reshape(-1, 2, 2)


def cells(segs, tol=1e-4):
    """The bounded areas enclosed by a set of segments: a list of rings (counter-clockwise).  Segments that do not close anything (loose tails, such as
    the part of an extended line that sticks out past a corner) are dropped."""
    pieces = split_segments(segs, tol)
    if len(pieces) == 0:
        return []
    pts = pieces.reshape(-1, 2)
    lab, k = _union_find_labels(pts, tol)
    xy = np.zeros((k, 2))
    cnt = np.zeros(k)
    np.add.at(xy, lab, pts)
    np.add.at(cnt, lab, 1)
    xy /= cnt[:, None]
    e = lab.reshape(-1, 2)
    e = e[e[:, 0] != e[:, 1]]
    e = np.unique(np.sort(e, axis=1), axis=0)
    while True:                                                    # drop dangling ends until none is left
        deg = np.bincount(e.ravel(), minlength=k)
        keep = (deg[e[:, 0]] > 1) & (deg[e[:, 1]] > 1)
        if keep.all():
            break
        e = e[keep]
        if len(e) == 0:
            return []
    nbr = {}
    for u, v in e:
        nbr.setdefault(int(u), []).append(int(v))
        nbr.setdefault(int(v), []).append(int(u))
    order = {}
    for v, ns in nbr.items():
        ns.sort(key=lambda w: math.atan2(xy[w, 1] - xy[v, 1], xy[w, 0] - xy[v, 0]))
        order[v] = ns
    seen, rings = set(), []
    for u, v in e:
        for h in ((int(u), int(v)), (int(v), int(u))):
            if h in seen:
                continue
            loop, cur = [], h
            while cur not in seen:
                seen.add(cur)
                loop.append(cur[0])
                a, b = cur
                ns = order[b]
                i = ns.index(a)
                cur = (b, ns[(i - 1) % len(ns)])
            ring = xy[loop]
            if area(ring) > tol * tol * 10:
                rings.append(ring)
    return rings


def nest(rings):
    """Rings -> region: a ring inside an odd number of others is a hole of the smallest one around it."""
    rings = [r for r in rings if len(r) >= 3 and abs(area(r)) > 1e-12]
    n = len(rings)
    if n == 0:
        return []
    reps = [interior_point(r) for r in rings]
    areas = [abs(area(r)) for r in rings]
    holder = [[j for j in range(n) if j != i and areas[j] > areas[i] and bool(inside(reps[i][None, :], rings[j])[0])] for i in range(n)]
    out = {i: (rings[i], []) for i in range(n) if len(holder[i]) % 2 == 0}
    for i in range(n):
        if len(holder[i]) % 2 == 1:
            parent = min(holder[i], key=lambda j: areas[j])
            if parent in out:
                out[parent][1].append(rings[i])
    return [out[i] for i in sorted(out)]


def region_from_polylines(polys, tol=1e-4):
    """The area enclosed by a set of outlines (each an (K, 2) polyline: an edge, or the edges of a face): they must close up."""
    segs = []
    for p in polys:
        p = np.asarray(p, float).reshape(-1, 2)
        for a, b in zip(p[:-1], p[1:]):
            if np.linalg.norm(b - a) > tol:
                segs.append((a, b))
    if not segs:
        raise MeshError("the picked boundary has no length")
    reg = nest(cells(np.array(segs), tol))
    if not reg:
        raise MeshError("the picked edges do not close up around an area: pick every edge of the outline")
    return reg


# ------------------------------------------------------------------------------------------- tubes: the middle line of a tube
def min_rectangle(pts):
    """The smallest rectangle (any direction) round the points: (centre, unit long axis, length, width)."""
    from scipy.spatial import ConvexHull
    pts = np.asarray(pts, float).reshape(-1, 2)
    h = pts[ConvexHull(pts).vertices]
    best = None
    for a, b in zip(h, np.roll(h, -1, axis=0)):
        e = b - a
        ln = np.linalg.norm(e)
        if ln < 1e-12:
            continue
        ux = e / ln
        uy = np.array([-ux[1], ux[0]])
        px, py = h @ ux, h @ uy
        w, hgt = px.max() - px.min(), py.max() - py.min()
        if best is None or w * hgt < best[0]:
            best = (w * hgt, ux, uy, px.min(), px.max(), py.min(), py.max())
    _a, ux, uy, x0, x1, y0, y1 = best
    centre = ux * 0.5 * (x0 + x1) + uy * 0.5 * (y0 + y1)
    if x1 - x0 >= y1 - y0:
        return centre, ux, x1 - x0, y1 - y0
    return centre, uy, y1 - y0, x1 - x0


def face_centreline(poly):
    """The middle line of a flat face of a tube seen from the plane's side: (a, b, width) in uv - the line along the long way through the middle."""
    c, u, length, width = min_rectangle(poly)
    return c - u * 0.5 * length, c + u * 0.5 * length, width


def _dist_to_ring(P, ring):
    """Distance from each point of P (N, 2) to the closed ring (K, 2)."""
    a, b = ring, np.roll(ring, -1, axis=0)
    ab = b - a
    ln2 = np.maximum((ab ** 2).sum(axis=1), 1e-18)
    out = np.empty(len(P))
    for i, q in enumerate(P):
        t = np.clip(((q - a) * ab).sum(axis=1) / ln2, 0.0, 1.0)
        out[i] = np.linalg.norm(a + ab * t[:, None] - q, axis=1).min()
    return out


def ring_midline(outer, hole):
    """The middle line of a flat face that is a ring - the top of a welded frame of tubes, seen from the plane: outer and hole are closed rings (K, 2).
    Every side of the hole is moved out by half the width of the ring there (its distance to the outer outline), so tubes of different sizes
    are each cut through the middle; corners are mitred.  Returns a closed ring (K', 2)."""
    hole = np.asarray(hole, float).reshape(-1, 2)
    if area(hole) < 0:
        hole = hole[::-1]
    keep = [i for i in range(len(hole)) if np.linalg.norm(hole[i] - hole[i - 1]) > 1e-9]
    hole = hole[keep]
    d = np.roll(hole, -1, axis=0) - hole                      # side j runs from hole[j] to hole[j + 1]
    ln = np.maximum(np.linalg.norm(d, axis=1), 1e-12)
    nrm = np.stack([d[:, 1], -d[:, 0]], axis=1) / ln[:, None]      # counter-clockwise: the right of the direction is away from the hole
    h = 0.5 * _dist_to_ring(hole + 0.5 * d, np.asarray(outer, float).reshape(-1, 2))
    out = np.empty_like(hole)
    for i in range(len(hole)):
        n1, n2, h1, h2 = nrm[i - 1], nrm[i], h[i - 1], h[i]
        det = n1[0] * n2[1] - n1[1] * n2[0]
        shift = 0.5 * (n1 * h1 + n2 * h2)
        if abs(det) > 0.1:
            x = np.linalg.solve(np.array([n1, n2]), np.array([n1 @ hole[i] + h1, n2 @ hole[i] + h2]))
            if np.linalg.norm(x - hole[i]) < 4.0 * max(h1, h2):
                shift = x - hole[i]
        out[i] = hole[i] + shift
    return out


def region_from_centrelines(lines, tol=1e-4, loops=()):
    """The area enclosed by the middle lines of tubes.  lines: [(a, b, width)].  Every line is first run on past each end by about one tube width, so that
    a tube that stops at the side of another (not at its middle) still meets it; what then sticks out past a corner is dropped by cells().
    loops: closed middle lines that are already complete (the ring of a frame: ring_midline), used as they are."""
    segs = []
    for lp in loops:
        lp = np.asarray(lp, float).reshape(-1, 2)
        for a, b in zip(lp, np.roll(lp, -1, axis=0)):
            if np.linalg.norm(b - a) > tol:
                segs.append((a, b))
    for a, b, w in lines:
        a, b = np.asarray(a, float), np.asarray(b, float)
        ln = np.linalg.norm(b - a)
        if ln < tol:
            continue
        u = (b - a) / ln
        ext = float(w) + 10 * tol
        segs.append((a - u * ext, b + u * ext))
    if not segs:
        raise MeshError("no usable tube was picked")
    reg = nest(cells(np.array(segs), tol))
    if not reg:
        raise MeshError("the middle lines of the picked tubes do not close up around an area: pick every tube of the outline")
    return reg


# ------------------------------------------------------------------------------------------- offset
def _ring_of_wire(wire, tol=1e-6):
    pairs = []
    for e in wire.edges():
        a, b = e.position_at(0.0), e.position_at(1.0)
        pairs.append((np.array([a.X, a.Y]), np.array([b.X, b.Y])))
    if not pairs:
        return None
    pts = [pairs[0][0], pairs[0][1]]
    rest = pairs[1:]
    scale = max(1.0, max(float(np.abs(p).max()) for pr in pairs for p in pr))
    eps = tol * scale * 10
    while rest:
        cur = pts[-1]
        for i, (a, b) in enumerate(rest):
            if np.linalg.norm(a - cur) < eps:
                pts.append(b)
                rest.pop(i)
                break
            if np.linalg.norm(b - cur) < eps:
                pts.append(a)
                rest.pop(i)
                break
        else:
            return None
    ring = np.array(pts[:-1] if np.linalg.norm(pts[0] - pts[-1]) < eps else pts)
    return ring if len(ring) >= 3 else None


def _offset_one(ring, d):
    """Rings of the outline offset by d, mitred corners.  d > 0 makes the ring bigger, d < 0 smaller; [] when it vanishes."""
    from build123d import Kind, Vector, Wire
    ring = np.asarray(ring, float)
    w = Wire.make_polygon([Vector(float(x), float(y), 0.0) for x, y in ring], close=True)
    a0 = abs(area(ring))
    tries = []
    for sgn in (d, -d):
        try:
            r = w.offset_2d(sgn, kind=Kind.INTERSECTION)
        except Exception:
            continue
        wires = [r] if hasattr(r, "edges") and not hasattr(r, "wires") else (list(r.wires()) if hasattr(r, "wires") else list(r))
        rings = [x for x in (_ring_of_wire(q) for q in wires) if x is not None and abs(area(x)) > 1e-9]
        tries.append((sum(abs(area(x)) for x in rings), rings))
    if not tries:
        return []
    bigger = max(tries, key=lambda t: t[0])
    smaller = min(tries, key=lambda t: t[0])
    if len(tries) == 1:
        return tries[0][1] if (tries[0][0] > a0) == (d > 0) else []
    return bigger[1] if d > 0 else (smaller[1] if smaller[0] < a0 else [])


def offset_region(region, dist, outward):
    """The region moved in (outward False) or out (True) by dist at every edge, corners mitred, holes moving the other way.  A region that is eaten
    up raises MeshError."""
    if dist <= 1e-9:
        return region
    out = []
    for outer, holes in region:
        o = _offset_one(outer, dist if outward else -dist)
        if not o:
            continue
        hs = []
        for h in holes:
            hs += _offset_one(h, -dist if outward else dist)
        out += [(r, hs if len(o) == 1 else [h for h in hs if inside(interior_point(h)[None, :], r)[0]]) for r in o]
    if not out:
        raise MeshError("the offset is larger than the area: nothing is left to cover")
    return out


def segment_owners(region, polys, owners, tol=0.01):
    """For every edge of every ring of a region, which of the picked outlines it lies on: [(outer owners (K,), [hole owners]), ...] with -1 where none is
    near.  polys are the picked outlines in uv, owners the number each carries (the pick it came from).  When two lie on the same edge the later one wins."""
    segs, own = [], []
    for p, o in zip(polys, owners):
        p = np.asarray(p, float).reshape(-1, 2)
        for a, b in zip(p[:-1], p[1:]):
            segs.append((a, b))
            own.append(o)
    if not segs:
        return [(np.full(len(r), -1, int), [np.full(len(h), -1, int) for h in hs]) for r, hs in region]
    S = np.array(segs)
    own = np.array(own, int)
    A, D = S[:, 0], S[:, 1] - S[:, 0]
    L2 = np.maximum((D ** 2).sum(axis=1), 1e-18)

    def of_ring(ring):
        mid = 0.5 * (ring + np.roll(ring, -1, axis=0))
        out = np.full(len(mid), -1, int)
        for a in range(0, len(mid), 512):
            q = mid[a:a + 512][:, None, :]
            t = np.clip(((q - A[None]) * D[None]).sum(axis=2) / L2[None], 0.0, 1.0)
            dist = np.linalg.norm(A[None] + D[None] * t[:, :, None] - q, axis=2)
            best = dist.min(axis=1)
            near = dist <= best[:, None] + 1e-6
            pick = np.where(near, own[None, :], -1).max(axis=1)
            out[a:a + 512] = np.where(best <= tol, pick, -1)
        return out
    return [(of_ring(r), [of_ring(h) for h in hs]) for r, hs in region]


def _simple_ring(ring):
    """False when two sides of the ring cross each other."""
    n = len(ring)
    if n < 4 or n > 3000:
        return True
    a, b = ring, np.roll(ring, -1, axis=0)
    d = b - a
    for i in range(n):
        j = np.arange(i + 2, n)
        j = j[~((i == 0) & (j == n - 1))]
        if len(j) == 0:
            continue
        den = d[i, 0] * d[j, 1] - d[i, 1] * d[j, 0]
        rx, ry = a[j, 0] - a[i, 0], a[j, 1] - a[i, 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            ti = (rx * d[j, 1] - ry * d[j, 0]) / den
            tj = (rx * d[i, 1] - ry * d[i, 0]) / den
        if np.any((np.abs(den) > 1e-12) & (ti > 1e-9) & (ti < 1 - 1e-9) & (tj > 1e-9) & (tj < 1 - 1e-9)):
            return False
    return True


def offset_ring_each(ring, ins, into):
    """The ring with every side moved by its own distance along its normal (ins (K,): positive moves it into the area, negative away), corners mitred;
    sides that are in line but moved by different amounts get a step between them.  into is +1 for the outer ring (the area is on the left of a counter-
    clockwise ring) and -1 for a hole.  Returns the new ring, or None when it has been eaten up."""
    ring = np.asarray(ring, float)
    ins = np.asarray(ins, float)
    K = len(ring)
    d = np.roll(ring, -1, axis=0) - ring
    ln = np.maximum(np.linalg.norm(d, axis=1), 1e-12)
    nrm = into * np.stack([-d[:, 1], d[:, 0]], axis=1) / ln[:, None]
    big = float(np.abs(ins).max())
    pts, side = [], []                              # side: the side of the ring the piece of the new ring that starts at the point runs along (-1: a step or a cut corner)
    for j in range(K):
        i = j - 1                                   # the side that ends at vertex j, and the one that starts there
        n1, n2, s1, s2 = nrm[i], nrm[j], ins[i], ins[j]
        det = n1[0] * n2[1] - n1[1] * n2[0]
        if abs(det) < 1e-6:
            if abs(s1 - s2) < 1e-9:
                pts.append(ring[j] + n1 * s1)
                side.append(j)
            else:
                pts += [ring[j] + n1 * s1, ring[j] + n2 * s2]
                side += [-1, j]
            continue
        x = np.linalg.solve(np.array([n1, n2]), np.array([n1 @ ring[j] + s1, n2 @ ring[j] + s2]))
        if np.linalg.norm(x - ring[j]) > 6.0 * max(big, 1e-9):
            pts += [ring[j] + n1 * s1, ring[j] + n2 * s2]          # a very sharp corner is cut off, not run out to a spike
            side += [-1, j]
        else:
            pts.append(x)
            side.append(j)
    out = np.array(pts)
    side = np.array(side, int)
    keep = [i for i in range(len(out)) if np.linalg.norm(out[i] - out[i - 1]) > 1e-9]
    out, side = out[keep], side[keep]
    if len(out) < 3:
        return None
    if area(out) * area(ring) <= 0 or abs(area(out)) < 1e-9:
        return None
    # every side must still run the way it did: a side moved further than its neighbours allow has turned round (all of them: nothing is left)
    nd = np.roll(out, -1, axis=0) - out
    own = side >= 0
    turned = own & (np.einsum("ij,ij->i", nd, d[np.where(own, side, 0)]) < -1e-9)
    if turned.sum() and turned.sum() >= len(ring) - 1:
        return None
    if turned.any():
        raise MeshError("an edge is moved past the edges next to it: use smaller offsets there (or the same offset on all of them)")
    if not _simple_ring(out):
        raise MeshError("the offsets of neighbouring edges overlap: use smaller offsets (or the same offset) there")
    return out


def offset_region_each(region, ins):
    """offset_region with a distance of its own for every edge: ins = [(outer ins (K,), [hole ins])] as segment_owners() lays them out (positive moves an
    edge into the area, negative out of it).  A region that is eaten up raises MeshError."""
    out = []
    for (outer, holes), (io, ih) in zip(region, ins):
        o = offset_ring_each(outer, io, +1)
        if o is None:
            continue
        hs = [h for h in (offset_ring_each(h, i, -1) for h, i in zip(holes, ih)) if h is not None]
        out.append((o, hs))
    if not out:
        raise MeshError("the offsets are larger than the area: nothing is left to cover")
    return out


# ------------------------------------------------------------------------------------------- the lattice
def _rot(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s], [s, c]])


def openings(pattern, mesh, opening=None):
    """The size of one opening of a welded mesh or a chain link as (width, height) in mm.  Welded mesh: the spacing of the vertical wires and the spacing of
    the horizontal wires.  Chain link: the corner-to-corner size of one diamond, across and up.  opening is (width, height) and either may be None - then
    the mesh size stands in for it (a diamond whose flats are mesh apart for chain link, so the openings of older projects stay as they were)."""
    ow, oh = (opening or (None, None))
    base = float(mesh) if pattern == "welded" else float(mesh) * math.sqrt(2.0)
    return (float(ow) if ow else base), (float(oh) if oh else base)


def flat_width(pattern, wx, wy):
    """The narrowest distance between two neighbouring wires of a family: what a wire must be thinner than."""
    if pattern == "welded":
        return min(wx, wy)
    return wx * wy / math.hypot(wx, wy)


def lattice(pattern, mesh, box, twisted_ok=True, opening=None):
    """Straight wires that cover box = (umin, vmin, umax, vmax): (A, B, tw, fam) with A, B (N, 2), tw (N,) true for a side that is twisted, fam (N,) the
    family of the wire (which side of the mesh it is on, for the pieces that cross).  The lattice starts a little inside the lower left corner, so that
    no wire lies right along the edge of a box-shaped area.  opening: see openings()."""
    u0, v0, u1, v1 = box
    w = float(mesh)
    if pattern == "chicken":
        s = w / S3
        ni, nj = int(math.ceil((u1 - u0) / w)) + 4, int(math.ceil((v1 - v0) / (1.5 * s))) + 4
        if ni * nj * 3 > MAX_PIECES:
            raise MeshError(f"{ni * nj * 3} wires: the mesh size is far too small for this area")
        i, j = np.meshgrid(np.arange(-2, ni - 2), np.arange(-2, nj - 2))
        i, j = i.ravel(), j.ravel()
        cx = u0 + 0.25 * w + w * (i + 0.5 * (j & 1))
        cy = v0 + 0.3 * s + 1.5 * s * j
        A = np.concatenate([np.stack([cx + w / 2, cy - s / 2], 1), np.stack([cx - w / 2, cy + s / 2], 1), np.stack([cx, cy + s], 1)])
        B = np.concatenate([np.stack([cx + w / 2, cy + s / 2], 1), np.stack([cx, cy + s], 1), np.stack([cx + w / 2, cy + s / 2], 1)])
        n = len(cx)
        tw = np.concatenate([np.ones(n, bool), np.zeros(n, bool), np.zeros(n, bool)]) & bool(twisted_ok)
        return A, B, tw, np.zeros(3 * n, int)
    wx, wy = openings(pattern, mesh, opening)
    if pattern == "welded":
        # two families, along v (spaced wx apart in u) and along u (spaced wy apart in v)
        d0, n0, sp0 = np.array([0.0, 1.0]), np.array([1.0, 0.0]), wx
        d1, n1, sp1 = np.array([1.0, 0.0]), np.array([0.0, 1.0]), wy
    else:
        # chain link: the two families of a diamond of corner-to-corner size wx by wy run at +-theta; theta = 45 deg for a square diamond
        th = math.atan2(wy, wx)
        sp0 = sp1 = flat_width(pattern, wx, wy)
        d0, n0 = np.array([-math.cos(th), math.sin(th)]), np.array([math.sin(th), math.cos(th)])
        d1, n1 = np.array([math.cos(th), math.sin(th)]), np.array([-math.sin(th), math.cos(th)])
    corners = np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]])
    a = corners @ n0
    b = corners @ n1
    t0, t1 = corners @ d0, corners @ d1
    a0, a1, b0, b1 = a.min(), a.max(), b.min(), b.max()
    pad = max(sp0, sp1)
    na, nb = int(math.ceil((a1 - a0) / sp0)) + 2, int(math.ceil((b1 - b0) / sp1)) + 2
    if (na + nb) > MAX_PIECES:
        raise MeshError(f"{na + nb} wires: the openings are far too small for this area")
    ka = a0 + sp0 * 0.5 + sp0 * np.arange(-1, na)
    kb = b0 + sp1 * 0.5 + sp1 * np.arange(-1, nb)
    A = np.concatenate([ka[:, None] * n0 + (t0.min() - pad) * d0, kb[:, None] * n1 + (t1.min() - pad) * d1])
    B = np.concatenate([ka[:, None] * n0 + (t0.max() + pad) * d0, kb[:, None] * n1 + (t1.max() + pad) * d1])
    fam = np.concatenate([np.zeros(len(ka), int), np.ones(len(kb), int)])
    return A, B, np.zeros(len(A), bool), fam


def clip(A, B, rings):
    """Cut the segments A->B at the rings and keep what is inside (even-odd): (index of the segment, t0, t1) for every piece, t along A->B."""
    N = len(A)
    D = B - A
    E0 = np.concatenate([r for r in rings])
    E1 = np.concatenate([np.roll(r, -1, axis=0) for r in rings])
    Eg = E1 - E0
    idx, ts = [np.arange(N), np.arange(N)], [np.zeros(N), np.ones(N)]
    step = max(1, int(2.0e6 // max(1, len(E0))))
    for a in range(0, N, step):
        sl = slice(a, min(N, a + step))
        Ai, Di = A[sl][:, None, :], D[sl][:, None, :]
        den = Di[:, :, 0] * Eg[None, :, 1] - Di[:, :, 1] * Eg[None, :, 0]
        rx, ry = E0[None, :, 0] - Ai[:, :, 0], E0[None, :, 1] - Ai[:, :, 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (rx * Eg[None, :, 1] - ry * Eg[None, :, 0]) / den
            s = (rx * Di[:, :, 1] - ry * Di[:, :, 0]) / den
        ok = (np.abs(den) > 1e-12) & (t > 0) & (t < 1) & (s >= 0) & (s < 1)
        ii, jj = np.nonzero(ok)
        idx.append(ii + a)
        ts.append(t[ii, jj])
    idx, ts = np.concatenate(idx), np.concatenate(ts)
    o = np.lexsort((ts, idx))
    idx, ts = idx[o], ts[o]
    same = idx[1:] == idx[:-1]
    seg, t0, t1 = idx[:-1][same], ts[:-1][same], ts[1:][same]
    keep = t1 - t0 > 1e-9
    seg, t0, t1 = seg[keep], t0[keep], t1[keep]
    mid = A[seg] + D[seg] * (0.5 * (t0 + t1))[:, None]
    ins = inside_rings(mid, rings)
    return seg[ins], t0[ins], t1[ins]


# ------------------------------------------------------------------------------------------- the whole mesh
def make(frame, region, pattern, mesh, wire, angle_deg=0.0, twists=1.5, density=7850.0, opening=None):
    """The wires of a mesh inside the region (uv, see Frame) -> a dict:
        "pieces"   straight pieces in the plane (K, 2, 2) in uv, "tw" (K,) twisted, "fam" (K,), "t" (K, 2) where on the lattice side the piece lies
        "rings"    the outline the lattice was cut at (list of uv rings: outers and holes)
        "stats"    area (mm2), length (mm of wire), ends (loose cut ends), solidity, open (fraction), mass (kg), pieces (count)
    opening = (width, height) of one opening of a welded mesh or chain link, see openings() (None: from the mesh size).  All lengths in mm."""
    if pattern not in PATTERNS:
        raise MeshError(f"unknown pattern {pattern!r}")
    if mesh <= 0:
        raise MeshError("the mesh size must be positive")
    if wire <= 0:
        raise MeshError("the wire diameter must be positive")
    if pattern != "chicken":
        wx, wy = openings(pattern, mesh, opening)
        if wx <= 0 or wy <= 0:
            raise MeshError("the opening width and height must be positive")
        if wire >= 0.9 * flat_width(pattern, wx, wy):
            raise MeshError("the wire is as thick as the opening: use a smaller wire diameter or a larger opening")
    if pattern == "chicken" and wire >= 0.5 * mesh:
        raise MeshError("the wire is as thick as the opening: use a smaller wire diameter or a larger mesh size")
    ang = math.radians(angle_deg)
    R = _rot(-ang)                                                  # the area seen from the lattice (turned by the direction)
    rings = [r @ R.T for outer, holes in region for r in [outer] + list(holes)]
    allp = np.concatenate(rings)
    box = (allp[:, 0].min(), allp[:, 1].min(), allp[:, 0].max(), allp[:, 1].max())
    A, B, tw, fam = lattice(pattern, mesh, box, opening=opening)
    seg, t0, t1 = clip(A, B, rings)
    P0 = A[seg] + (B[seg] - A[seg]) * t0[:, None]
    P1 = A[seg] + (B[seg] - A[seg]) * t1[:, None]
    length = np.linalg.norm(P1 - P0, axis=1)
    keep = length > max(0.05 * wire, 1e-6)
    seg, t0, t1, P0, P1, length = seg[keep], t0[keep], t1[keep], P0[keep], P1[keep], length[keep]
    twp = tw[seg]
    Rb = _rot(ang)
    area_total = sum(abs(area(o)) - sum(abs(area(h)) for h in hs) for o, hs in region)
    strands = np.where(twp, 2.0, 1.0)
    side_len = (mesh / S3) if pattern == "chicken" else 1.0
    helix = np.where(twp, np.sqrt(1.0 + (2 * math.pi * (wire / 2) * twists / side_len) ** 2), 1.0)
    total = float((length * strands * helix).sum())
    # loose ends: an end of a piece that no other piece ends at
    ends = np.concatenate([P0, P1])
    w_end = np.concatenate([strands, strands])
    lab, k = _union_find_labels(ends, max(1e-3, 1e-3 * mesh))
    count = np.bincount(lab, minlength=k)
    loose = float(w_end[count[lab] == 1].sum())
    solid = min(1.0, total * wire / area_total) if area_total > 0 else 0.0
    out = {"pieces": np.stack([P0 @ Rb.T, P1 @ Rb.T], axis=1), "tw": twp, "fam": fam[seg], "t": np.stack([t0, t1], axis=1),
           "rings": [r @ Rb.T for r in rings], "pattern": pattern, "mesh": float(mesh), "wire": float(wire), "twists": float(twists),
           "opening": None if pattern == "chicken" else openings(pattern, mesh, opening),
           "stats": {"area": area_total, "length": total, "ends": int(round(loose)), "solidity": solid, "open": 1.0 - solid,
                     "mass": total / 1000.0 * math.pi * (wire / 2000.0) ** 2 * density, "pieces": int(len(seg))}}
    if len(seg) == 0:
        raise MeshError("no wire fits inside this area: use a smaller mesh size")
    return out


# ------------------------------------------------------------------------------------------- the picture
def tube_mesh(P, r, n_ref, sides=8):
    """Tubes along polylines P (M, K, 3) of radius r (a number, (M,) or - changing along the tube - (M, K)): (vertices, triangles).  n_ref: a direction no
    polyline runs along (the plane normal).  Both ends are closed."""
    P = np.asarray(P, float)
    M, K, _ = P.shape
    if M == 0:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    r = np.asarray(r, float)
    r = np.broadcast_to(r, (M, K)) if r.ndim != 1 else np.broadcast_to(r[:, None], (M, K))
    T = np.empty_like(P)
    T[:, 1:-1] = P[:, 2:] - P[:, :-2]
    T[:, 0] = P[:, 1] - P[:, 0]
    T[:, -1] = P[:, -1] - P[:, -2]
    T /= np.maximum(np.linalg.norm(T, axis=2, keepdims=True), 1e-12)
    e1 = np.cross(T, np.asarray(n_ref, float))
    e1 /= np.maximum(np.linalg.norm(e1, axis=2, keepdims=True), 1e-12)
    e2 = np.cross(T, e1)
    phi = 2 * math.pi * (np.arange(sides) + 0.5) / sides
    ring = (np.cos(phi)[None, None, :, None] * e1[:, :, None, :] + np.sin(phi)[None, None, :, None] * e2[:, :, None, :]) * r[:, :, None, None]
    V = (P[:, :, None, :] + ring).reshape(-1, 3)
    m, k, s = np.meshgrid(np.arange(M), np.arange(K - 1), np.arange(sides), indexing="ij")
    def ix(m_, k_, s_):
        return (m_ * K + k_) * sides + (s_ % sides)
    a, b, c, d = ix(m, k, s), ix(m, k, s + 1), ix(m, k + 1, s + 1), ix(m, k + 1, s)
    tris = [np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)]
    mm = np.arange(M)
    for k_, flip in ((0, False), (K - 1, True)):
        for s_ in range(1, sides - 1):
            f = np.stack([ix(mm, k_, 0 * mm), ix(mm, k_, s_ + 1 + 0 * mm), ix(mm, k_, s_ + 0 * mm)], -1)
            tris.append(f[:, ::-1] if flip else f)
    return V, np.concatenate(tris).astype(np.int64)


_SPHERES = {}


def _unit_sphere(level):
    """An icosphere of radius 1 (12 points at level 0, 42 at 1, 162 at 2): (vertices, triangles)."""
    if level in _SPHERES:
        return _SPHERES[level]
    t = (1.0 + math.sqrt(5.0)) / 2.0
    V = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    F = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6),
         (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    V = [np.array(v, float) / math.sqrt(1.0 + t * t) for v in V]
    for _ in range(level):
        cache, F2 = {}, []
        def mid(i, j):
            key = (min(i, j), max(i, j))
            if key not in cache:
                m = V[i] + V[j]
                V.append(m / np.linalg.norm(m))
                cache[key] = len(V) - 1
            return cache[key]
        for a, b, c in F:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            F2 += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        F = F2
    _SPHERES[level] = (np.array(V), np.array(F, np.int64))
    return _SPHERES[level]


def sphere_mesh(centres, r, level=1):
    """A ball of radius r at every centre (K, 3): (vertices, triangles) - the round joint where wires of chicken wire bend."""
    centres = np.asarray(centres, float).reshape(-1, 3)
    if len(centres) == 0:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    uv, uf = _unit_sphere(level)
    V = (centres[:, None, :] + uv[None, :, :] * r).reshape(-1, 3)
    F = (uf[None, :, :] + (np.arange(len(centres)) * len(uv))[:, None, None]).reshape(-1, 3)
    return V, F


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


RAMP = 0.2                  # the part of a twisted side (at each end) where the two wires come together into the wires that run on past it


def twist_profile(t_parent):
    """0 at the ends of a twisted side of chicken wire, 1 along the middle: the two strands leave the joint on the line of the side and spread to lie
    round each other, so the wire runs on smoothly from the plain wire into the twist and out again."""
    t = np.asarray(t_parent, float)
    return _smooth(np.minimum(t, 1.0 - t) / RAMP)


def joints(pc, tol):
    """The points where two or more wires of a mesh end at the same place (K, 2) - the bends of chicken wire."""
    ends = pc.reshape(-1, 2)
    if len(ends) == 0:
        return np.zeros((0, 2))
    lab, k = _union_find_labels(ends, tol)
    cnt = np.bincount(lab, minlength=k)
    sums = np.zeros((k, 2))
    np.add.at(sums, lab, ends)
    keep = cnt >= 2
    return sums[keep] / cnt[keep][:, None]


def picture(out, frame, full=False, helix_points=None):
    """The wires as triangles for the view: (vertices, triangles).  Wires that cross lie one above the other (half a wire either side of the plane).
    Chicken wire is drawn as continuous wire: a ball at every bend rounds the corner, and a twisted side is two strands - or, not full, one thicker tube -
    that leave the bend on the line of the side and spread out, so there is no step between the plain wire and the twist."""
    pc, tw, fam, tt = out["pieces"], out["tw"], out["fam"], out["t"]
    pat, r, twists = out["pattern"], out["wire"] / 2.0, out["twists"]
    n = frame.n
    V, F, off = [], [], 0
    def add(v, f):
        nonlocal off
        if len(v):
            V.append(v)
            F.append(f + off)
            off += len(v)
    lod = 2 if len(pc) <= 3000 else (1 if len(pc) <= 12000 else 0)      # how round to draw: a big panel is a few million triangles otherwise
    sides = (4, 6, 8)[lod]
    if helix_points is None:
        helix_points = (8, 14, 24)[lod]
    plain = ~tw
    if plain.any():
        z = np.where(fam[plain] == 0, r, -r) if pat != "chicken" else np.zeros(int(plain.sum()))
        P = np.stack([frame.xyz(pc[plain][:, 0], z), frame.xyz(pc[plain][:, 1], z)], axis=1)
        add(*tube_mesh(P, r, n, sides))
    if tw.any():
        a, b = frame.xyz(pc[tw][:, 0]), frame.xyz(pc[tw][:, 1])
        ts = np.linspace(0.0, 1.0, helix_points if full else (5, 7, 9)[lod])
        axis = a[:, None, :] + (b - a)[:, None, :] * ts[None, :, None]
        t_parent = tt[tw][:, :1] + (tt[tw][:, 1:2] - tt[tw][:, :1]) * ts[None, :]
        prof = twist_profile(t_parent)
        if not full:
            add(*tube_mesh(axis, r * (1.0 + 0.8 * prof), n, sides))
        else:
            u = (b - a) / np.maximum(np.linalg.norm(b - a, axis=1, keepdims=True), 1e-12)
            side = np.cross(n, u)
            th = 2 * math.pi * twists * t_parent
            for ph in (0.0, math.pi):
                off_v = r * prof[:, :, None] * (np.cos(th + ph)[:, :, None] * side[:, None, :] + np.sin(th + ph)[:, :, None] * n[None, None, :])
                add(*tube_mesh(axis + off_v, r, n, sides))
    if pat == "chicken" and len(pc):
        jp = joints(pc, max(1e-3, 1e-3 * out["mesh"]))
        if len(jp):
            if lod:
                add(*sphere_mesh(frame.xyz(jp), r, lod - 1))
    if not V:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    return np.concatenate(V), np.concatenate(F)
