"""chain_solver.py - settles a chain of round-wire links the way it would hang in steady state.  No window in it (numpy and scipy only).

THE MODEL.  A link is a stadium of round wire (a long loop: two straight sides, two half circles).  The chain is a list of N link CENTRES (particles) that are pulled down by gravity and
held by rules that are solved over and over until nothing moves any more (position based dynamics, red-black Gauss-Seidel):

    pin       a PIN holds one end of a link: the centre of the curve at that end stays at the pin point and the link swings about it (an optional peg direction turns its flat side square to it)
    lock      a LOCK holds a whole link: its centre stays at the point, its axis along the given direction (the chain runs that way through it) and its flat side towards the given direction
    pitch     two neighbours are  0.75 Li  to  Li cos(bend)  apart (a link cannot be pulled further than its opening, and cannot be pushed into its neighbour)
    turn      the links do not have to alternate exactly 90 degrees: where a held link says which way its flat side faces, the turn is spread over the links between two held links
              (the least that does it), and the wires of two neighbours say how far from 90 degrees a pair can be
    bend      how far a joint may bend is not a setting: it is the angle at which the wires of two linked links touch, found from the shape of the link (PairModel), and it depends on how the
              two are turned against each other and on which way the joint bends
    self      links that are not neighbours stay apart (a centre distance, so that the wires of the loops do not cross)
    contact   a link stays out of the obstacles: a plane (floor, wall), a bar (a capsule) or the triangles of a body of the input assembly.  How close the CENTRE may come depends on
              how the link lies: its support function  h(n) = (s/2)|n.a| + r |n in the plane of the link| + d/2  along the direction n away from the surface (a link lying flat on a
              floor is d/2 above it, a link standing on its edge r + d/2).  A surface rubs: part of the speed along it is taken away each step.

Everything inside is in wire diameters (d = 1); the callers give and get millimetres (settle() scales).  The link frames are the ones the output uses: the axis along the chain (from the chords),
the width turned 90 degrees from link to link, the normal (the peg direction).

HONEST LIMITS.  The turn between links is a spread of twist between held links, not a solved rigid body for every link.  The links are points with a support function, not rigid bodies: two wires can still cross where the rules do not see it (a tight loop in a heap).  verify() therefore measures the
real wire distance of every pair of links, the pins, the bend, the pitch and the contacts of the result and says what holds; clean_up() moves the links apart where wires cross and is kept only
when it makes the numbers better.  The result is `ok` only when all of it holds."""
import math
import time

import numpy as np

# name -> (label, inner length / d, inner width / d, bend limit in degrees between neighbours, stud)
STYLES = {"short": ("Short link", 2.6, 1.35, 10.0, False), "standard": ("Standard link", 3.5, 1.5, 20.0, False), "long": ("Long link", 5.0, 1.6, 20.0, False),
          "stud": ("Stud link", 6.0, 3.4, 55.0, True)}
PEG = 0.55                                   # the radius of a pin's peg plus what it needs to move (in d): the centre of a held link is at most Li/2 - PEG from the pin
OK_CLEAR = 0.94                              # wires closer than this (in d, 1 = touching) count as crossing
OK_PEN = 0.12                                # a link may be this far into an obstacle (in d) and still count as touching it
OK_PIN = 0.35                                # a pin's peg may be this far from where it should be (in d)


class ChainError(ValueError):
    """A problem with the chain, in words for the person who sees it."""


def unit(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(n < 1e-12, 1.0, n)


class Geometry:
    """The link in wire diameters: li, wi are the inner length and width, r the half width of the centreline (and the radius of its ends), s the length of the straight part."""

    def __init__(self, li, wi, bend=20.0, stud=False):
        self.li, self.wi, self.bend, self.stud = float(li), float(wi), float(bend), bool(stud)
        self.r = (self.wi + 1.0) / 2
        self.s = self.li - 2 * self.r + 1.0
        if self.s < -1e-9:
            raise ChainError("the inner length of a link must be at least its inner width plus a wire diameter (the loop is a long stadium, not a round ring)")
        self.s = max(self.s, 0.0)
        self.off = self.li / 2 - PEG
        self.reach = self.li / 2 + 2.0

    def support(self, n, a, z):
        """h(n): how far from its centre a link reaches along the unit direction n (n, a, z: (k, 3); a the axis of the link, z its normal)."""
        nz = np.clip((n * z).sum(1), -1, 1)
        return 0.5 * self.s * np.abs((n * a).sum(1)) + self.r * np.sqrt(np.maximum(0.0, 1.0 - nz * nz)) + 0.5


# ------------------------------------------------------------------------------------------------------------------------------------ obstacles
class Plane:
    """A half-space: the free side is where  n . x > n . point.  A floor or a wall."""

    def __init__(self, point, normal, mu=0.5, name="plane"):
        self.n = unit(normal)
        self.p = np.asarray(point, float)
        self.mu, self.name = mu, name

    def scaled(self, k):
        return Plane(self.p * k, self.n, self.mu, self.name)

    def near(self, X, reach):
        return (X - self.p) @ self.n < reach

    def query(self, X):
        d = (X - self.p) @ self.n
        return d, np.tile(self.n, (len(X), 1)), X - d[:, None] * self.n


class Bar:
    """A round bar (a capsule): the segment a-b with radius R; links stay outside it.  A bar longer than the scene is simply a long segment."""

    def __init__(self, a, b, radius, mu=0.4, name="bar"):
        self.a, self.b, self.R, self.mu, self.name = np.asarray(a, float), np.asarray(b, float), float(radius), mu, name
        self.ab = self.b - self.a
        self.l2 = max(float(self.ab @ self.ab), 1e-12)

    def scaled(self, k):
        return Bar(self.a * k, self.b * k, self.R * k, self.mu, self.name)

    def near(self, X, reach):
        t = np.clip(((X - self.a) @ self.ab) / self.l2, 0.0, 1.0)
        return np.linalg.norm(X - (self.a + t[:, None] * self.ab), axis=1) < self.R + reach

    def query(self, X):
        t = np.clip(((X - self.a) @ self.ab) / self.l2, 0.0, 1.0)
        c = self.a + t[:, None] * self.ab
        v = X - c
        dist = np.linalg.norm(v, axis=1)
        n = np.where(dist[:, None] > 1e-9, v / np.maximum(dist, 1e-9)[:, None], np.array([0.0, 0.0, 1.0]))
        return dist - self.R, n, c + n * self.R


def _closest_on_triangles(P, A, B, C):
    """The point of each triangle (A[i], B[i], C[i]) that is closest to P[i] (Ericson, Real-Time Collision Detection 5.1.5), all arrays (k, 3)."""
    ab, ac, ap = B - A, C - A, P - A
    d1, d2 = (ab * ap).sum(1), (ac * ap).sum(1)
    bp = P - B
    d3, d4 = (ab * bp).sum(1), (ac * bp).sum(1)
    cp = P - C
    d5, d6 = (ab * cp).sum(1), (ac * cp).sum(1)
    vc, vb, va = d1 * d4 - d3 * d2, d5 * d2 - d1 * d6, d3 * d6 - d5 * d4
    out = np.empty_like(P)
    done = np.zeros(len(P), bool)

    def put(mask, pts):
        m = mask & ~done
        out[m] = pts[m]
        done[m] = True
    put((d1 <= 0) & (d2 <= 0), A)                                                       # vertex A
    put((d3 >= 0) & (d4 <= d3), B)                                                      # vertex B
    put((d6 >= 0) & (d5 <= d6), C)                                                      # vertex C
    with np.errstate(divide="ignore", invalid="ignore"):
        v = d1 / (d1 - d3)
        put((vc <= 0) & (d1 >= 0) & (d3 <= 0), A + v[:, None] * ab)                     # edge AB
        w = d2 / (d2 - d6)
        put((vb <= 0) & (d2 >= 0) & (d6 <= 0), A + w[:, None] * ac)                     # edge AC
        u = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        put((va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0), B + u[:, None] * (C - B))  # edge BC
        den = 1.0 / (va + vb + vc)
        vv, ww = vb * den, vc * den
    put(np.ones(len(P), bool), A + ab * vv[:, None] + ac * ww[:, None])                 # inside the face
    return out


def seg_tri(P0, P1, A, B, C):
    """The segments P0[i] -> P1[i] against the triangles (A[i], B[i], C[i]), all arrays (k, 3) (Moller-Trumbore, from both sides).  Returns (hit (k,), t (k,) the place along the
    segment from 0 to 1, n (k, 3) the unit normal of each triangle)."""
    e1, e2 = B - A, C - A
    d = P1 - P0
    h = np.cross(d, e2)
    a = (e1 * h).sum(1)
    with np.errstate(divide="ignore", invalid="ignore"):
        f = 1.0 / a
        sv = P0 - A
        u = f * (sv * h).sum(1)
        q = np.cross(sv, e1)
        v = f * (d * q).sum(1)
        t = f * (e2 * q).sum(1)
        hit = (np.abs(a) > 1e-12) & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t >= 0.0) & (t <= 1.0)
    return hit, np.where(hit, t, 1.0), unit(np.cross(e1, e2))


class Mesh:
    """The triangles of a body (a closed surface with the triangles turned outwards, or a shell: the side a link comes from is its free side).  V (n, 3), F (m, 3).
    A grid of cells keeps the triangles near a point, so a big floor slab costs no more than a small bracket."""

    def __init__(self, V, F, mu=0.5, name="body"):
        self.V = np.asarray(V, float)
        self.F = np.asarray(F, np.int64)
        self.mu, self.name = mu, name
        A, B, C = self.V[self.F[:, 0]], self.V[self.F[:, 1]], self.V[self.F[:, 2]]
        self.A, self.B, self.C = A, B, C
        nn = np.cross(B - A, C - A)
        self.N = unit(nn)
        self.lo, self.hi = np.minimum(np.minimum(A, B), C), np.maximum(np.maximum(A, B), C)
        self.grid = None
        self.cell = None

    def scaled(self, k):
        return Mesh(self.V * k, self.F, self.mu, self.name)

    def bounds(self):
        return (self.lo.min(0), self.hi.max(0)) if len(self.F) else (np.zeros(3), np.zeros(3))

    def build_grid(self, reach):
        lo, hi = self.bounds()
        cell = max(3.0 * reach, float(np.max(hi - lo)) / 48.0, 1e-6)
        self.cell, self.o = cell, lo - reach
        g = {}
        i0 = np.floor((self.lo - self.o) / cell).astype(int)
        i1 = np.floor((self.hi - self.o) / cell).astype(int)
        for t in range(len(self.F)):
            for x in range(i0[t, 0], i1[t, 0] + 1):
                for y in range(i0[t, 1], i1[t, 1] + 1):
                    for z in range(i0[t, 2], i1[t, 2] + 1):
                        g.setdefault((x, y, z), []).append(t)
        self.grid = {k: np.array(v, np.int64) for k, v in g.items()}
        self.reach = reach
        dims = np.maximum(np.floor((hi + reach - self.o) / cell).astype(int) + 2, 1)
        occ = np.zeros(tuple(dims), bool)                                                 # the cells that have a triangle in them or next to them: a point elsewhere is far from the body
        for (x, y, z) in g:
            occ[max(x - 1, 0):x + 2, max(y - 1, 0):y + 2, max(z - 1, 0):z + 2] = True
        self.occ = occ

    def candidates(self, p, reach):
        if self.grid is None or reach > self.reach + 1e-9:
            self.build_grid(max(reach, getattr(self, "reach", 0.0)))
        a = np.floor((p - reach - self.o) / self.cell).astype(int)
        b = np.floor((p + reach - self.o) / self.cell).astype(int)
        got = []
        for x in range(a[0], b[0] + 1):
            for y in range(a[1], b[1] + 1):
                for z in range(a[2], b[2] + 1):
                    t = self.grid.get((x, y, z))
                    if t is not None:
                        got.append(t)
        return np.concatenate(got) if got else None

    def near(self, X, reach):
        if self.grid is None or reach > self.reach + 1e-9:
            self.build_grid(max(reach, getattr(self, "reach", 0.0)))
        i = np.floor((X - self.o) / self.cell).astype(int)
        ok = np.all((i >= 0) & (i < np.array(self.occ.shape)), axis=1)
        out = np.zeros(len(X), bool)
        j = i[ok]
        out[ok] = self.occ[j[:, 0], j[:, 1], j[:, 2]]
        return out

    def query(self, X, reach=3.0):
        k = len(X)
        delta, n, foot = np.full(k, 1e9), np.tile([0.0, 0.0, 1.0], (k, 1)), X.copy()
        lists, owner = [], []
        for i in range(k):
            t = self.candidates(X[i], reach)
            if t is not None:
                lists.append(t)
                owner.append(np.full(len(t), i))
        if not lists:
            return delta, n, foot
        T, own = np.concatenate(lists), np.concatenate(owner)
        P = X[own]
        q = _closest_on_triangles(P, self.A[T], self.B[T], self.C[T])                      # every (point, triangle) pair of the pass in one go
        dist = np.linalg.norm(P - q, axis=1)
        order = np.lexsort((dist, own))
        first = order[np.r_[True, own[order][1:] != own[order][:-1]]]
        i = own[first]
        v = X[i] - q[first]
        dd = dist[first]
        sgn = np.where((v * self.N[T[first]]).sum(1) >= -1e-12, 1.0, -1.0)
        delta[i] = sgn * dd
        n[i] = np.where((dd > 1e-9)[:, None], sgn[:, None] * v / np.maximum(dd, 1e-9)[:, None], self.N[T[first]])
        foot[i] = q[first]
        return delta, n, foot

    def first_hits(self, P0, P1):
        """For each segment P0[i] -> P1[i] (m, 3) the first triangle of this body it goes through.  Returns (hit (m,), t (m,) 0..1 along the segment, n (m, 3) the triangle's unit
        normal, tri (m,) the triangle's index, -1 where there is none).  A segment through a hole in the body hits nothing."""
        P0, P1 = np.asarray(P0, float).reshape(-1, 3), np.asarray(P1, float).reshape(-1, 3)
        m = len(P0)
        hit, tt, nn, tri = np.zeros(m, bool), np.ones(m), np.zeros((m, 3)), np.full(m, -1, np.int64)
        if not m or not len(self.F):
            return hit, tt, nn, tri
        mid = (P0 + P1) / 2
        half = np.abs(P1 - P0).max(1) / 2 + 0.05
        lists, owner = [], []
        for i in range(m):
            c = self.candidates(mid[i], float(half[i]))
            if c is not None:
                lists.append(c)
                owner.append(np.full(len(c), i))
        if not lists:
            return hit, tt, nn, tri
        T, own = np.concatenate(lists), np.concatenate(owner)
        h, t, _n = seg_tri(P0[own], P1[own], self.A[T], self.B[T], self.C[T])
        if not h.any():
            return hit, tt, nn, tri
        T, own, t = T[h], own[h], t[h]
        order = np.lexsort((t, own))
        first = order[np.r_[True, own[order][1:] != own[order][:-1]]]
        i = own[first]
        hit[i], tt[i], tri[i], nn[i] = True, t[first], T[first], self.N[T[first]]
        return hit, tt, nn, tri


# ------------------------------------------------------------------------------------------------------------------------------------ frames
def centres_axes(x, pins=()):
    """The axes of the links from the chords (the neighbours on each side), and for a link held by a pin at an end the direction from the pin."""
    A = np.zeros_like(x)
    A[1:-1] = x[2:] - x[:-2]
    A[0] = x[1] - x[0]
    A[-1] = x[-1] - x[-2]
    return unit(A)


def width_ref(x, up=(0.0, 0.0, 1.0)):
    """The direction link 0's width is measured from, fixed once for the whole job: `up`, unless the first link points along it (then the world axis that is most across it).  Taking it
    from the start keeps the frames steady while the chain moves (a link that hangs straight down has no width of its own to follow `up`)."""
    a = unit(x[1] - x[0]) if len(x) > 1 else np.array([1.0, 0.0, 0.0])
    u = np.asarray(up, float)
    if abs(float(unit(u) @ a)) > 0.8:
        u = np.eye(3)[int(np.argmin(np.abs(a)))]
    return unit(u)


def reference_frames(x, up=(0.0, 0.0, 1.0)):
    """(A, W0, Z0): the axis, the width and the normal of every link when the links alternate exactly 90 degrees: the width is carried along the chain and turned 90 degrees from link to link,
    link 0 has the width `up` (a fixed direction, see width_ref)."""
    A = centres_axes(x)
    N = len(x)
    Wd = np.zeros_like(A)
    u = np.asarray(up, float)
    for i in range(N):
        a = A[i]
        u = u - (u @ a) * a
        nu = np.linalg.norm(u)
        if nu < 1e-6:
            u = np.cross(a, [1.0, 0.0, 0.3])
            nu = np.linalg.norm(u)
        u = u / nu
        Wd[i] = u if i % 2 == 0 else np.cross(a, u)
    Z = unit(np.cross(A, Wd))
    return A, Wd, Z


def _wrap_half(v):
    """v turned into (-pi/2, pi/2]: a link looks the same turned half a revolution about its axis."""
    return (v + math.pi / 2) % math.pi - math.pi / 2


def roll_offsets(A, W0, Z0, anchors):
    """How far each link is turned about its axis from the alternating-90 frames.  `anchors` [(link, direction its flat side must face)]: the links that are held and have a direction.  A held
    link takes the turn that puts its normal along the direction (either way: the link is the same turned over); between two held links the twist is spread evenly over the links between
    them (the shortest way round), outside them the turn stays what the nearest held link has."""
    N = len(A)
    rho = np.zeros(N)
    pts = {}
    for k, F in anchors:
        f = np.asarray(F, float)
        f = f - (f @ A[k]) * A[k]
        n = float(np.linalg.norm(f))
        if n < 1e-6 or k in pts:
            continue
        f = f / n
        pts[k] = _wrap_half(math.atan2(-float(f @ W0[k]), float(f @ Z0[k])))
    if not pts:
        return rho
    ks = sorted(pts)
    val = [pts[ks[0]]]
    for a, b in zip(ks[:-1], ks[1:]):
        val.append(val[-1] + _wrap_half(pts[b] - pts[a]))
    rho[:] = np.interp(np.arange(N), ks, val)
    return rho


def frames(x, up=(0.0, 0.0, 1.0), held=None, rho=None):
    """(A, W, Z): the axis, the width and the normal of every link.  Without held links the width is carried along the chain and turned 90 degrees from link to link (link 0 has the width
    `up`, a fixed direction, see width_ref).  Held links that give a direction for their flat side (a pin's peg, a lock's flat) turn their links to it, and the twist this takes is spread
    over the links between them (roll_offsets).  With `rho` (N, radians: how far each link is turned about its axis from those frames: the free orientation of settle) every link has its own
    turn; the held links that give a direction still turn their links to it."""
    A, W0, Z0 = reference_frames(x, up)
    anchors = [(h["k"], h["axis"]) for h in (held or ()) if h.get("axis") is not None]
    if rho is None:
        if not anchors:
            return A, W0, Z0
        rho = roll_offsets(A, W0, Z0, anchors)
    elif anchors:
        ra = roll_offsets(A, W0, Z0, anchors)
        rho = np.array(rho, float)
        for k, _f in anchors:
            rho[k] = ra[k]
    c, s_ = np.cos(rho)[:, None], np.sin(rho)[:, None]
    W = c * W0 + s_ * Z0
    Z = c * Z0 - s_ * W0
    return A, W, Z


def rotation(a, w, z):
    """(k, 3, 3) rotation matrices with the columns a, w, z."""
    return np.stack([a, w, z], axis=2)


# ------------------------------------------------------------------------------------------------------------------------------------ how far a joint can bend
BETA_STEP, PSI_STEP, PHI_STEP, BEND_MAX, BEND_MIN = 4.0, 22.5, 10.0, 80.0, 1.0   # degrees: the grid of the table (bend, direction of the bend, turn of the two links against each other), the
                                                                                 # most it looks for, the least a joint is ever held to
BEND_USE = 0.85                                                                  # a joint is held to this part of the angle at which the wires of its two links touch (at their best pitch)
PAIR_CLEAR = 1.0                                                                 # two linked links clear each other when their wires are this far apart (in d; 1 is touching)
P_GRID = np.linspace(0.70, 1.0, 13)                                              # the pitches (in link lengths) the table looks at
P_GRID_FREE = np.linspace(0.30, 1.0, 15)                                         # ... and for the free orientation: links may sit much further into each other
_TABLES = {}


def _rot(v, axis, ang):
    axis = axis / np.linalg.norm(axis)
    return v * math.cos(ang) + np.cross(axis, v) * math.sin(ang) + axis * (axis @ v) * (1 - math.cos(ang))


def _pair_scan(geo, beta, psi, phi, ps):
    """The smallest wire distance (in d) of two linked links, link A at the origin and B hooked on it, B at each of the distances ps along the chord: the two axes are the chord turned half
    the bend each way towards the direction psi (measured from A's width), and B is turned by phi about its axis from where A's width is carried to."""
    c = np.array([1.0, 0.0, 0.0])
    t = np.array([0.0, 1.0, 0.0])
    aA = math.cos(beta / 2) * c - math.sin(beta / 2) * t
    aB = math.cos(beta / 2) * c + math.sin(beta / 2) * t
    eA = t - (t @ aA) * aA
    eA = eA / np.linalg.norm(eA)
    wA = _rot(eA, aA, -psi)
    zA = np.cross(aA, wA)
    wB0 = wA - (wA @ aB) * aB
    wB0 = wB0 / np.linalg.norm(wB0)
    wB = _rot(wB0, aB, phi)
    zB = np.cross(aB, wB)
    pts = centreline(geo, 16, 6)
    WA = pts @ np.stack([aA, wA, zA], 1).T
    WB = pts @ np.stack([aB, wB, zB], 1).T
    WBs = WB[None, :, :] + (np.asarray(ps)[:, None] * c)[:, None, :]                       # (pitches, points, 3)
    D = WA[None, :, None, :] - WBs[:, None, :, :]
    return np.sqrt((D * D).sum(3)).min(axis=(1, 2))


class PairModel:
    """What the wires of two linked links allow, from the shape of the link: for a bend beta of the pair, towards psi (0..180 degrees from the width of the first), with the two turned phi
    against each other (0..180: 90 is the usual alternating turn): `dmax` the best wire distance over all pitches, `lo` / `hi` the pitches (in link lengths) between which the wires clear
    each other, around the best one.  `limit` [psi, phi] is the bend (radians) at which dmax falls to PAIR_CLEAR (-1: the two cannot be linked at that turn even straight)."""

    def __init__(self, geo, pgrid=None):
        self.pgrid = P_GRID if pgrid is None else np.asarray(pgrid, float)
        self.betas = np.arange(0.0, BEND_MAX + 1e-9, BETA_STEP)
        self.psis = np.arange(0.0, 180.0, PSI_STEP)
        self.phis = np.arange(0.0, 180.0, PHI_STEP)
        nb, nps, nph = len(self.betas), len(self.psis), len(self.phis)
        self.dmax = np.zeros((nb, nps, nph))
        self.lo = np.zeros((nb, nps, nph))
        self.hi = np.zeros((nb, nps, nph))
        PG = self.pgrid
        ps = PG * geo.li
        for a, be in enumerate(self.betas):
            for b, psi in enumerate(self.psis):
                for c, phi in enumerate(self.phis):
                    d = _pair_scan(geo, math.radians(be), math.radians(psi), math.radians(phi), ps)
                    k = int(d.argmax())
                    self.dmax[a, b, c] = d[k]
                    if d[k] < PAIR_CLEAR:
                        self.lo[a, b, c] = self.hi[a, b, c] = PG[k]
                        continue
                    ok = d >= PAIR_CLEAR
                    l_, h_ = k, k
                    while l_ > 0 and ok[l_ - 1]:
                        l_ -= 1
                    while h_ < len(ok) - 1 and ok[h_ + 1]:
                        h_ += 1
                    lo_, hi_ = PG[l_], PG[h_]
                    if h_ < len(ok) - 1:                                                    # where the distance crosses PAIR_CLEAR between two grid pitches (so the edge moves smoothly with the bend)
                        hi_ += (PG[h_ + 1] - PG[h_]) * (d[h_] - PAIR_CLEAR) / max(d[h_] - d[h_ + 1], 1e-9)
                    if l_ > 0:
                        lo_ -= (PG[l_] - PG[l_ - 1]) * (d[l_] - PAIR_CLEAR) / max(d[l_] - d[l_ - 1], 1e-9)
                    self.lo[a, b, c], self.hi[a, b, c] = lo_, hi_
        self.limit = np.full((nps, nph), -1.0)
        for b in range(nps):
            for c in range(nph):
                col = self.dmax[:, b, c]
                if col[0] < PAIR_CLEAR:
                    continue
                bad = np.nonzero(col < PAIR_CLEAR)[0]
                if not len(bad):
                    self.limit[b, c] = math.radians(BEND_MAX)
                    continue
                k = int(bad[0])
                f = (col[k - 1] - PAIR_CLEAR) / max(col[k - 1] - col[k], 1e-9)
                self.limit[b, c] = math.radians(self.betas[k - 1] + f * BETA_STEP)

    def _cell(self, psi, phi):
        nps, nph = len(self.psis), len(self.phis)
        u = (np.degrees(psi) / PSI_STEP) % nps
        v = (np.degrees(phi) / PHI_STEP) % nph
        i0, j0 = np.floor(u).astype(int) % nps, np.floor(v).astype(int) % nph
        return i0, (i0 + 1) % nps, j0, (j0 + 1) % nph, u - np.floor(u), v - np.floor(v)

    def limits(self, psi, phi):
        """The bend limit (radians) at each (psi, phi)."""
        i0, i1, j0, j1, fu, fv = self._cell(psi, phi)
        T = self.limit
        return T[i0, j0] * (1 - fu) * (1 - fv) + T[i1, j0] * fu * (1 - fv) + T[i0, j1] * (1 - fu) * fv + T[i1, j1] * fu * fv

    def windows(self, beta, psi, phi):
        """(lo, hi, dmax) at each (beta, psi, phi): the window of pitches (in link lengths) and the best wire distance, interpolated."""
        i0, i1, j0, j1, fu, fv = self._cell(psi, phi)
        w = np.clip(np.degrees(beta) / BETA_STEP, 0.0, len(self.betas) - 1.001)
        a0 = np.floor(w).astype(int)
        fb = w - a0
        out = []
        for T in (self.lo, self.hi, self.dmax):
            def at(a):
                return T[a, i0, j0] * (1 - fu) * (1 - fv) + T[a, i1, j0] * fu * (1 - fv) + T[a, i0, j1] * (1 - fu) * fv + T[a, i1, j1] * fu * fv
            out.append(at(a0) * (1 - fb) + at(a0 + 1) * fb)
        return tuple(out)

    def phi_range(self, beta, psi):
        """(lo, hi, ok): for the bend beta towards psi (radians, arrays (n,)) the turns phi (degrees, 0..180, 90 the usual one) at which the wires of two linked links still clear each other with
        the bend the solver holds a joint to (BEND_USE of the angle at which the wires touch): the run of the table that holds 90 degrees.  ok is False where even 90 degrees does not do."""
        nps, nph = len(self.psis), len(self.phis)
        u = (np.degrees(psi) / PSI_STEP) % nps
        i0 = np.floor(u).astype(int) % nps
        i1 = (i0 + 1) % nps
        fu = (u - np.floor(u))[:, None]
        T0, T1 = self.limit[i0, :], self.limit[i1, :]
        L = np.where((T0 < 0) | (T1 < 0), -1.0, T0 * (1 - fu) + T1 * fu) * BEND_USE         # (n, nph): the bend allowed at each turn
        c = int(np.argmin(np.abs(self.phis - 90.0)))
        n = len(L)
        lo, hi, ok = np.full(n, 90.0), np.full(n, 90.0), np.zeros(n, bool)
        for r in range(n):
            d = L[r] - beta[r]                                                              # >= 0: this turn is allowed at this bend
            if d[c] < 0:
                continue
            ok[r] = True
            l_, h_ = c, c
            while l_ > 0 and d[l_ - 1] >= 0:
                l_ -= 1
            while h_ < nph - 1 and d[h_ + 1] >= 0:
                h_ += 1
            lo[r] = self.phis[l_] - (PHI_STEP * d[l_] / max(d[l_] - d[l_ - 1], 1e-9) if l_ > 0 else 0.0)
            hi[r] = self.phis[h_] + (PHI_STEP * d[h_] / max(d[h_] - d[h_ + 1], 1e-9) if h_ < nph - 1 else 180.0 - self.phis[h_])
        return lo, hi, ok


def pair_model(geo, free=False):
    """The PairModel of this shape of link: made on first use (a second or two) and kept.  `free`: the one with the longer range of pitches (for the free orientation)."""
    key = (round(geo.s, 6), round(geo.r, 6), round(geo.li, 6), bool(free))
    hit = _TABLES.get(key)
    if hit is None:
        hit = _TABLES[key] = PairModel(geo, P_GRID_FREE if free else None)
    return hit


def pair_features(fr):
    """For each pair of neighbours (i, i+1): the bend between their axes, the direction it bends towards (measured from the width of link i, as in PairModel) and how far link i+1 is turned
    from link i about the axis (as in PairModel).  Three arrays of length N - 1, radians."""
    A, W, Z = fr
    aA, aB = A[:-1], A[1:]
    beta = np.arccos(np.clip((aA * aB).sum(1), -1, 1))
    d = aB - aA
    psi = np.arctan2((d * Z[:-1]).sum(1), (d * W[:-1]).sum(1))
    w0 = unit(W[:-1] - (W[:-1] * aB).sum(1)[:, None] * aB)
    phi = np.arctan2((np.cross(w0, W[1:]) * aB).sum(1), (w0 * W[1:]).sum(1))
    return beta, psi, phi


def pair_rules(geo, fr, lo0, hi0, free=False):
    """What the shape of the link says about the joints of this chain: (lim, lo, hi, over).  lim (N,): the largest bend (radians) the chord triple at each link may have; lo, hi (N-1,): the
    pitch each pair of neighbours may have (inside the usual lo0 .. hi0 (array) of the opening); over (N-1,): the pairs that are bent further than their wires allow at any pitch."""
    N = len(fr[0])
    lim = np.full(N, math.radians(BEND_MAX))
    lo = np.full(max(N - 1, 0), float(lo0))
    hi = np.array(hi0, float).copy()
    over = np.zeros(max(N - 1, 0), bool)
    if N < 2:
        return lim, lo, hi, over
    M = pair_model(geo, free)
    beta, psi, phi = pair_features(fr)
    wl, wh, dm = M.windows(beta, psi, phi)
    over = dm < PAIR_CLEAR
    lo = np.maximum(lo, wl * geo.li)
    hi = np.maximum(np.minimum(hi, wh * geo.li), lo)
    if N >= 3:
        B = np.maximum(BEND_USE * M.limits(psi, phi), math.radians(BEND_MIN))
        lim[1:-1] = np.minimum(B[:-1], B[1:])
    return lim, lo, hi, over


ROLL_OMEGA = 0.5                                                                 # how much of what a pair is out by is turned away in one step
ROLL_FIRST = 0.3                                                                 # the most a link is turned about its axis in one step of the free orientation (radians)


def relax_rolls(geo, M, x, fr, rho, fixed, touch, nrm, gain_c=0.01, gain_t=0.15, alpha=1.0):
    """One step of the free orientation: how each link turns about its own axis (rho, radians, changed in place).  Three things act on it:
    a link that lies on something turns towards the side that puts its centre lowest (a link flat on a floor is lower than one on its edge),
    a pair of neighbours that is pulled tight turns back towards the usual 90 degrees (the pull of the one link on the other squares them), and
    a pair is kept inside the turns at which the wires of the two clear each other (PairModel.phi_range): they are never made to cross.
    fixed: the links whose turn is given (a pin's peg, a lock's flat side); they do not turn."""
    A, W, Z = fr
    N = len(x)
    d = np.zeros(N)
    idx = np.nonzero(touch)[0]
    if len(idx):
        n, a, w, z = nrm[idx], A[idx], W[idx], Z[idx]
        n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)

        def h(dl):
            zz = math.cos(dl) * z - math.sin(dl) * w
            nz = np.clip((n * zz).sum(1), -1.0, 1.0)
            return geo.r * np.sqrt(np.maximum(0.0, 1.0 - nz * nz))
        dh = h(0.1) - h(-0.1)
        d[idx] -= alpha * gain_c * np.clip(dh / (0.2 * geo.r), -1.0, 1.0)             # what drives the turn is smoothed (alpha); what keeps the wires apart is not
    if N > 1:
        beta, psi, phi = pair_features(fr)
        ph = np.degrees(phi) % 180.0
        lo, hi, ok = M.phi_range(beta, psi)
        p = np.linalg.norm(np.diff(x, axis=0), axis=1) / geo.li
        tau = np.clip((p - 0.9) / 0.1, 0.0, 1.0)
        want = -alpha * gain_t * tau * (ph - 90.0)
        move = np.where(ok, np.clip(ph + want, lo, hi) - ph, want)
        # (the part of the contact step that a pair does not allow is taken back by the pair: a link flat on the floor holds its neighbour at the smallest turn that clears)
        dphi = np.radians(move)
        wi_ = np.where(fixed[:-1], 0.0, 1.0)
        wj_ = np.where(fixed[1:], 0.0, 1.0)
        tot = np.maximum(wi_ + wj_, 1e-9)
        np.add.at(d, np.arange(N - 1), -ROLL_OMEGA * dphi * wi_ / tot)             # (a pair turns by omega of what it is out by; a link is in two pairs: under-relaxed so that it does not ring)
        np.add.at(d, np.arange(1, N), ROLL_OMEGA * dphi * wj_ / tot)
    d[fixed] = 0.0
    rho += np.clip(d, -ROLL_FIRST, ROLL_FIRST)
    return rho


# ------------------------------------------------------------------------------------------------------------------------------------ the solver
class Settings:
    """What the solver is told besides the geometry: the held links (norm_held: dicts, or plain tuples (link index, point (3,), peg direction or None) for a pin at the outer end), obstacles, gravity,
    how long to try."""

    def __init__(self, pins=(), obstacles=(), gravity=(0.0, 0.0, -1.0), up=(0.0, 0.0, 1.0), steps=6000, seconds=60.0, g=0.012, damp=0.975, tol=3e-4, hold=60, every=3, wires=True, rounds=12, free=False, alpha=0.3, alpha_end=0.05):
        self.pins, self.obstacles = list(pins), list(obstacles)
        self.gravity, self.up = unit(gravity), np.asarray(up, float)
        self.steps, self.seconds, self.g, self.damp, self.tol, self.hold, self.every, self.wires, self.rounds = steps, seconds, g, damp, tol, hold, every, wires, rounds
        self.alpha, self.alpha_end = float(alpha), float(alpha_end)                     # free orientation: smoothing of the turns (1 = none, small = heavy); it falls from alpha to alpha_end over the steps
        self.free, self.rho = bool(free), None             # free: every link turns about its own axis as the wires and the contacts allow (settle sets rho)


def resample(poly, n):
    """n points spaced evenly along the arc length of the polyline."""
    poly = np.asarray(poly, float)
    d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(poly, axis=0), axis=1))]
    if d[-1] < 1e-12:
        return np.tile(poly[0], (n, 1))
    s = np.linspace(0.0, d[-1], n)
    return np.stack([np.interp(s, d, poly[:, k]) for k in range(3)], axis=1)


def path_length(poly):
    return float(np.linalg.norm(np.diff(np.asarray(poly, float), axis=0), axis=1).sum())


def norm_held(pins, N):
    """The held links of a job as dicts {"k", "mode": "pin" | "lock", "side" (a pin: -1 the end towards the start of the chain, +1 the end towards its finish), "P" (3,), "axis" (3,) or None
    (a pin's peg / a lock's flat side), "dir" (3,) or None (a lock's direction along the chain)}.  Lengths are whatever the caller uses.  A plain tuple (link, point, peg or None) is a pin
    at the outer end of the link (the start end of link 0 and of any link inside the chain, the finish end of the last one)."""
    out = []
    for h in pins:
        if isinstance(h, dict):
            d = dict(h)
            k = int(d["k"]) % N
            d.setdefault("mode", "pin")
        else:
            k, p, ax = h
            k = int(k) % N
            d = {"mode": "pin", "P": p, "axis": ax, "dir": None, "side": 1 if k == N - 1 and N > 1 else -1}
        d["k"] = k
        d["P"] = np.asarray(d["P"], float)
        d["side"] = 1 if int(d.get("side", -1)) > 0 else -1
        for key in ("axis", "dir"):
            v = d.get(key)
            d[key] = None if v is None else unit(np.asarray(v, float))
        out.append(d)
    return out


def axis_at(x, k):
    """The axis of link k from the chords of the centres (as centres_axes)."""
    N = len(x)
    v = x[min(k + 1, N - 1)] - x[max(k - 1, 0)]
    return v / (np.linalg.norm(v) + 1e-12)


def hold(x, held, geo):
    """One pass of the held-link rule (x moves): a pin brings the centre of the curve at its end to the pin point; a lock puts the link on its point and turns the chords of its neighbours
    along its direction."""
    N = len(x)
    hs = geo.s / 2
    for h in held:
        k = h["k"]
        if h["mode"] == "pin":
            x[k] += h["P"] - (x[k] + h["side"] * hs * axis_at(x, k))
            continue
        x[k] = h["P"]
        D = h["dir"]
        if D is None or N < 2:
            continue
        if k == 0:
            u = x[1] - x[0]
            x[1] -= u - (u @ D) * D
        elif k == N - 1:
            u = x[k] - x[k - 1]
            x[k - 1] += u - (u @ D) * D
        else:
            v = x[k + 1] - x[k - 1]
            vp = v - (v @ D) * D
            x[k + 1] -= 0.5 * vp
            x[k - 1] += 0.5 * vp


def place_start(x, held, geo):
    """The chain moved so that its held links start where they are held: the move at each held link is spread over the links between (and kept beyond the outer ones)."""
    if not held:
        return x
    A = centres_axes(x)
    ks, ds = [], []
    for h in held:
        if h["k"] in ks:
            continue
        k = h["k"]
        ks.append(k)
        ds.append((h["P"] - h["side"] * geo.s / 2 * A[k] if h["mode"] == "pin" else h["P"]) - x[k])
    o = np.argsort(ks)
    ks, ds = np.array(ks)[o], np.array(ds)[o]
    idx = np.arange(len(x))
    return x + np.stack([np.interp(idx, ks, ds[:, c]) for c in range(3)], axis=1)


def contacts(geo, x, obstacles, fr, mu_out=None, heavy=True):
    """One pass of the contact rule: links pushed out of every obstacle.  Returns the flags of the links that touch something and the normal they touch with (for friction)."""
    touch = np.zeros(len(x), bool)
    nrm = np.zeros_like(x)
    A, _W, Z = fr
    for ob in obstacles:
        if not heavy and isinstance(ob, Mesh):                                           # (a body's triangles cost more: they are looked at on some of the passes only)
            continue
        m = ob.near(x, geo.reach + 1.0)
        idx = np.nonzero(m)[0]
        if not len(idx):
            continue
        delta, n, foot = ob.query(x[idx]) if not isinstance(ob, Mesh) else ob.query(x[idx], geo.reach + 1.0)
        h = geo.support(n, A[idx], Z[idx])
        pen = delta - h
        bad = pen < 0
        if bad.any():
            x[idx[bad]] += n[bad] * (-pen[bad])[:, None]
        on = pen < 0.03
        touch[idx[on]] = True
        nrm[idx[on]] = n[on]
        if mu_out is not None:
            mu_out[idx[on]] = ob.mu
    return touch, nrm


def through_pairs(x, obstacles, reach):
    """How many joints (the piece between two neighbouring link centres) go through the triangles of a body: a thin wall or plate between two links.  Planes and bars are skipped."""
    crossed = np.zeros(max(len(x) - 1, 0), bool)
    for ob in obstacles:
        if not isinstance(ob, Mesh) or len(x) < 2:
            continue
        near = ob.near(x, reach)
        j = np.nonzero(near[:-1] | near[1:])[0]
        if len(j):
            crossed[j[ob.first_hits(x[j], x[j + 1])[0]]] = True
    return int(crossed.sum())


def keep_out(x, xp, obstacles, reach, margin=0.3, rounds=6):
    """A chain may not go through the triangles of a body, and a link only looks at its own distance from them, so a thin part can slip BETWEEN two centres.  x is where the links are
    now, xp where they were a step ago (that state is clean).  (1) A centre that went through a triangle in this step is put on the side it came from and slides along the surface
    (its speed across the surface is kept).  (2) A joint (the piece between two neighbouring centres) that lies through a triangle was clear a moment ago: the time when it started to
    cross is found by halving the step, and the joint is pushed along the surface back to where it crossed then (the rim of a hole pushes it back into the hole), both ends in
    proportion, and the two ends stand still.  Returns how many links moved."""
    moved = 0
    for ob in obstacles:
        if not isinstance(ob, Mesh) or len(x) < 2:
            continue
        near = ob.near(x, reach) | ob.near(xp, reach)
        idx = np.nonzero(near)[0]
        if len(idx):
            hit, _t, n, tri = ob.first_hits(xp[idx], x[idx])
            if hit.any():
                w = np.nonzero(hit)[0]
                k, nk, a0 = idx[w], n[w], ob.A[tri[w]]
                sd = np.sign(((xp[k] - a0) * nk).sum(1))
                sd = np.where(sd == 0, 1.0, sd)
                dist = ((x[k] - a0) * nk).sum(1)
                new = x[k] + nk * (sd * margin - dist)[:, None]
                v = x[k] - xp[k]
                vt = v - (v * nk).sum(1)[:, None] * nk
                x[k], xp[k] = new, new - vt
                moved += len(k)
        for r in range(rounds):
            j = np.nonzero(near[:-1] | near[1:])[0]
            if not len(j):
                break
            hit, t, n, tri = ob.first_hits(x[j], x[j + 1])
            if not hit.any():
                break
            j, t, n, tri = j[hit], t[hit], n[hit], tri[hit]
            clean0 = ~ob.first_hits(xp[j], xp[j + 1])[0]                                  # it can be put back only when it was clear before
            j, t, n, tri = j[clean0], t[clean0], n[clean0], tri[clean0]
            if not len(j):
                break
            lo, hi = np.zeros(len(j)), np.ones(len(j))
            for _ in range(10):
                m = (lo + hi) / 2
                a_ = xp[j] + (x[j] - xp[j]) * m[:, None]
                b_ = xp[j + 1] + (x[j + 1] - xp[j + 1]) * m[:, None]
                h = ob.first_hits(a_, b_)[0]
                hi, lo = np.where(h, m, hi), np.where(h, lo, m)
            a_ = xp[j] + (x[j] - xp[j]) * lo[:, None]
            b_ = xp[j + 1] + (x[j + 1] - xp[j + 1]) * lo[:, None]
            a0 = ob.A[tri]
            den = ((b_ - a_) * n).sum(1)
            ok = np.abs(den) > 1e-9
            sc_ = np.where(ok, ((a0 - a_) * n).sum(1) / np.where(ok, den, 1.0), 0.0)
            c_ok = a_ + (b_ - a_) * np.clip(sc_, 0.0, 1.0)[:, None]                         # where the joint crossed the surface when it was last clear
            c_now = x[j] + (x[j + 1] - x[j]) * t[:, None]
            dlt = c_ok - c_now
            dl = np.linalg.norm(dlt, axis=1)
            dlt = dlt + dlt / np.maximum(dl, 1e-9)[:, None] * (0.1 * (r + 1))                # and a little further into the clear
            w1 = t[:, None]
            w0 = 1.0 - w1
            den2 = w0 * w0 + w1 * w1
            np.add.at(x, j, dlt * w0 / den2)
            np.add.at(x, j + 1, dlt * w1 / den2)
            for e in (j, j + 1):
                xp[e] = x[e]
            moved += 2 * len(j)
    return moved


def settle(x0, geo, cfg, progress=None):
    """Lets the link centres x0 (N, 3), in wire diameters, hang until they rest.  Returns {"x", "steps", "settled", "residual", "seconds", "note"}."""
    t0 = time.time()
    x = np.array(x0, float)
    N = len(x)
    xp = x.copy()
    held = norm_held(cfg.pins, N)
    x = place_start(x, held, geo)
    xp = x.copy()
    free = bool(getattr(cfg, "free", False))
    pmax_f, pmin = 0.995, (float(P_GRID_FREE[0]) if free else 0.75) * geo.li
    gv = cfg.gravity * cfg.g
    I, J = np.triu_indices(N, 2)
    far = (J - I) >= 3
    mind = np.where(far, 0.97 * geo.li, 0.6 * geo.li)
    lat = max(0.0, (geo.wi - 1.0) / 2) * 1.0                                                      # how far across its opening a neighbour's wire can be from the centre of a link
    obs = cfg.obstacles
    bodies = any(isinstance(o, Mesh) for o in obs)
    ev, od = np.arange(0, N - 1, 2), np.arange(1, N - 1, 2)
    colour = [np.arange(c, N - 1, 3) for c in (1, 2, 3)]                                        # bend triplets (i-1, i, i+1) that do not share a link
    cfg.up = width_ref(x, cfg.up)
    rho, fixed, Mfree = None, np.zeros(N, bool), None
    if free:                                                                                  # every link has its own turn about its axis; the held links that say which way they face keep it
        A0, W00, Z00 = reference_frames(x, cfg.up)
        anchors = [(h["k"], h["axis"]) for h in held if h.get("axis") is not None]
        rho = roll_offsets(A0, W00, Z00, anchors) if anchors else np.zeros(N)
        for k, _f in anchors:
            fixed[k] = True
        Mfree = pair_model(geo, True)
    touch, nrm = np.zeros(N, bool), np.zeros_like(x)

    def refresh(x):
        """The frames, and what follows from them for the next steps: the bend limit at every link (cb: cosine of half of it) and the pitch window of every pair of neighbours (plo, pm)."""
        fr = frames(x, cfg.up, held, rho)
        ang = np.arccos(np.clip((fr[0][1:] * fr[0][:-1]).sum(1), -1, 1))
        lim, plo, pm, over = pair_rules(geo, fr, pmin, geo.li * np.cos(np.minimum(ang, math.radians(35))) * pmax_f, free)
        if over.any() and N > 2:                                                     # a pair bent further than its wires allow at any pitch: the joints round it must bend less
            ch = unit(np.diff(x, axis=0))
            th = np.arccos(np.clip((ch[1:] * ch[:-1]).sum(1), -1, 1))                  # the bend at links 1 .. N-2
            for i in np.nonzero(over)[0]:
                for t in (i, i + 1):
                    if 1 <= t <= N - 2:
                        lim[t] = min(lim[t], 0.85 * th[t - 1])
        return fr, np.cos(0.5 * lim), plo, pm

    fr, cb, plo, pm = refresh(x)
    calm, used, res, hist, creep, rounds = 0, cfg.steps, 1.0, [], False, 0
    for it in range(cfg.steps):
        v = (x - xp) * cfg.damp
        xp = x.copy()
        x = x + v + gv
        if it % cfg.every == 0:
            if free:
                a_it = cfg.alpha * (cfg.alpha_end / cfg.alpha) ** (it / max(cfg.steps - 1, 1)) if cfg.alpha > 0 and cfg.alpha_end > 0 else cfg.alpha     # falls geometrically: the motion dies out
                relax_rolls(geo, Mfree, x, fr, rho, fixed, touch, nrm, alpha=a_it)
            fr, cb, plo, pm = refresh(x)
        for _ in range(10):
            hold(x, held, geo)
            for e in (ev, od):
                if not len(e):
                    continue
                d = x[e + 1] - x[e]
                dl = np.linalg.norm(d, axis=1) + 1e-12
                cor = np.where(dl > pm[e], dl - pm[e], np.where(dl < plo[e], dl - plo[e], 0.0))
                c = (cor / dl * 0.5)[:, None] * d
                x[e] += c
                x[e + 1] -= c
            if lat > 0 and N > 1:
                Ax, Wd = fr[0], fr[1]
                for e in (ev, od):
                    if not len(e):
                        continue
                    hook = 0.5 * geo.li * (Ax[e] + Ax[e + 1])                                      # where the two end wires meet: the tips of the links
                    for w in (Wd[e], Wd[e + 1]):                                                   # the end wire of one link lies in the opening of the other: across it the tips differ by at most half the room
                        d = x[e + 1] - x[e] - hook
                        off_ = (d * w).sum(1)
                        ex = np.sign(off_) * np.maximum(np.abs(off_) - lat, 0.0)
                        c = (ex * 0.5)[:, None] * w
                        x[e] += c
                        x[e + 1] -= c
            for ic in colour:
                ic = ic[(ic >= 1) & (ic <= N - 2)]
                if not len(ic):
                    continue
                a, b = x[ic] - x[ic - 1], x[ic + 1] - x[ic]
                need = cb[ic] * (np.linalg.norm(a, axis=1) + np.linalg.norm(b, axis=1))
                d = x[ic + 1] - x[ic - 1]
                dl = np.linalg.norm(d, axis=1) + 1e-12
                cor = np.maximum(need - dl, 0.0)
                c = (cor / dl * 0.5)[:, None] * d
                np.add.at(x, ic - 1, -c)
                np.add.at(x, ic + 1, c)
            if len(I):
                D = x[I] - x[J]
                dl = np.linalg.norm(D, axis=1) + 1e-12
                bad = dl < mind
                if bad.any():
                    c = ((mind - dl)[bad] / dl[bad] * 0.25)[:, None] * D[bad]
                    np.add.at(x, I[bad], c)
                    np.add.at(x, J[bad], -c)
            if obs:
                contacts(geo, x, obs, fr, None, _ % 4 == 3)
        if held:
            hold(x, held, geo)
            for h in held:
                if h["mode"] == "lock":
                    xp[h["k"]] = x[h["k"]]
        if bodies:
            keep_out(x, xp, obs, geo.reach + 1.0)                                                # a thin part between two centres, or a centre that jumped through one
        if obs:                                                                                  # rubbing: part of the speed along the surface is lost
            mu = np.zeros(N)
            touch, nrm = contacts(geo, x, obs, fr, mu)
            if touch.any():
                vel = x - xp
                vn = (vel * nrm).sum(1)[:, None] * nrm
                vt = vel - vn
                xp[touch] = (x - (vn + (1.0 - mu[:, None]) * vt))[touch]
        res = float(np.abs(x - xp).max())
        calm = calm + 1 if res < cfg.tol else 0
        if calm >= cfg.hold:
            if cfg.wires and rounds < cfg.rounds:                                       # at rest: where wires cross they are pushed apart, and it settles again (the rules carry the rest of the chain along)
                fr = frames(x, cfg.up, held, rho)
                corr, n = wire_corrections(geo, x, fr, 0.975, 0.6)
                if n:
                    rounds += 1
                    x += corr
                    xp = x.copy()
                    calm = 0
                    continue
            used = it
            break
        if it % 200 == 0:
            if progress is not None and progress(it, cfg.steps) is False:
                used = it
                break
            if time.time() - t0 > cfg.seconds:
                used = it
                break
            hist.append(res)
            if len(hist) > 6 and res < 3e-3 and res > 0.7 * hist[-6]:                          # it moves less than 3/1000 of a wire per step and has stopped getting calmer: it creeps, it will not rest
                used, creep = it, True
                break
    cfg.rho = rho
    return {"x": x, "steps": used, "settled": calm >= cfg.hold, "residual": res, "seconds": time.time() - t0, "creep": creep, "rounds": rounds}


# ------------------------------------------------------------------------------------------------------------------------------------ checks
_CL = {}


def centreline(geo, n_arc=40, n_str=16):
    """Points on the centreline of one link in its own frame (x along the chain, y the width, z the normal)."""
    key = (round(geo.s, 6), round(geo.r, 6), n_arc, n_str)
    hit = _CL.get(key)
    if hit is None:
        s, r = geo.s, geo.r
        pts = []
        for t in np.linspace(-np.pi / 2, np.pi / 2, n_arc, endpoint=False):
            pts.append((s / 2 + r * np.cos(t), r * np.sin(t)))
        for xx in np.linspace(s / 2, -s / 2, n_str, endpoint=False):
            pts.append((xx, r))
        for t in np.linspace(np.pi / 2, 3 * np.pi / 2, n_arc, endpoint=False):
            pts.append((-s / 2 + r * np.cos(t), r * np.sin(t)))
        for xx in np.linspace(-s / 2, s / 2, n_str, endpoint=False):
            pts.append((xx, -r))
        hit = _CL[key] = np.c_[np.array(pts), np.zeros(len(pts))]
    return hit


def wire_points(geo, x, fr, n_arc=40, n_str=16):
    R = rotation(*fr)
    return np.einsum("kij,pj->kpi", R, centreline(geo, n_arc, n_str)) + x[:, None, :]


def near_pairs(x, cutoff):
    """The pairs (i, j), i < j, whose centres are closer than cutoff."""
    from scipy.spatial import cKDTree
    pr = cKDTree(x).query_pairs(cutoff, output_type="ndarray")
    if not len(pr):
        return pr.reshape(0, 2)
    pr.sort(axis=1)
    return pr[np.lexsort((pr[:, 1], pr[:, 0]))]


def wire_clearance(geo, x, fr, cutoff=None, W=None):
    """(smallest centreline distance between two links, in wire diameters, (i, j), how many pairs are below OK_CLEAR, {(i, j): distance of the pairs below OK_CLEAR})."""
    from scipy.spatial.distance import cdist
    cutoff = cutoff or (2.6 * geo.li + 1.0)
    W = wire_points(geo, x, fr) if W is None else W
    best, who, bad, pairs = 1e9, None, 0, {}
    for i, j in near_pairs(x, cutoff):
        m = float(cdist(W[i], W[j]).min())
        if m < OK_CLEAR:
            bad += 1
            pairs[(int(i), int(j))] = m
        if m < best:
            best, who = m, (int(i), int(j))
    return best, who, bad, pairs


def wire_corrections(geo, x, fr, target=0.99, gain=0.35):
    """How the link centres would move to push crossing wires apart: {a displacement for every link, how many pairs are below target}.  Neighbours are drawn apart along the line between their
    centres, other pairs along the line between their closest wire points."""
    from scipy.spatial.distance import cdist
    W = wire_points(geo, x, fr)
    corr = np.zeros_like(x)
    n = 0
    for i, j in near_pairs(x, 2.6 * geo.li + 1.0):
        M = cdist(W[i], W[j])
        k = np.unravel_index(M.argmin(), M.shape)
        m = M[k]
        if m >= target:
            continue
        n += 1
        dv = unit(x[j] - x[i]) if j - i == 1 else unit(W[i][k[0]] - W[j][k[1]])
        c = dv * (target - m) * gain
        corr[i] += c
        corr[j] -= c
    return corr, n


def max_bend(x):
    if len(x) < 3:
        return 0.0
    v = unit(np.diff(x, axis=0))
    return math.degrees(float(np.arccos(np.clip((v[1:] * v[:-1]).sum(1), -1, 1)).max()))


def verify(geo, x, cfg, res=None, fr=None):
    """The numbers that say whether the result can be trusted, and a list of what does not hold.  All lengths in wire diameters."""
    N = len(x)
    held = norm_held(cfg.pins, N)
    fr = fr or frames(x, cfg.up, held, cfg.rho)
    out = {"links": N, "problems": [], "warnings": []}
    clear, who, bad, pairs = wire_clearance(geo, x, fr)
    out["clearance"], out["clearance_pair"], out["crossing_pairs"] = clear, who, bad
    out["bend"] = max_bend(x)
    pitch = np.linalg.norm(np.diff(x, axis=0), axis=1) / geo.li
    out["pitch_min"], out["pitch_max"] = float(pitch.min()) if len(pitch) else 1.0, float(pitch.max()) if len(pitch) else 1.0
    miss, misses = 0.0, []
    for n, h in enumerate(held, 1):
        k = h["k"]
        a = axis_at(x, k)
        what = "pin" if h["mode"] == "pin" else "lock"
        if h["mode"] == "pin":
            m = float(np.linalg.norm(x[k] + h["side"] * geo.s / 2 * a - h["P"]))
        else:
            m = float(np.linalg.norm(x[k] - h["P"]))
            if h["dir"] is not None:
                c = float(a @ h["dir"])
                err = math.degrees(math.acos(max(-1.0, min(1.0, c))))
                if err > 10.0:
                    P_ = out["problems"]
                    P_.append(f"the lock on link {k + 1} lies {err:.0f} degrees off the direction it was given: the links beside it cannot follow it (check the direction, or the number of links)")
                elif err > 3.0:
                    out["warnings"].append(f"the lock on link {k + 1} lies {err:.0f} degrees off the direction it was given")
        misses.append(m)
        miss = max(miss, m)
        if h["axis"] is not None:
            c = abs(float(fr[2][k] @ h["axis"]))
            if c < 0.98:
                side = "the peg" if h["mode"] == "pin" else "the way its flat side was given"
                out["warnings"].append(f"the link on {what} {n} does not lie square on {side} ({math.degrees(math.acos(min(1.0, c))):.0f} degrees off): the count of links may need to be one more or less")
    out["pin_miss"], out["pins"] = miss, misses
    if N > 1:
        _b, _p, phi = pair_features(fr)
        t = np.degrees(np.abs(phi))
        t = np.where(t > 90.0, 180.0 - t, t)                     # a link looks the same turned half a revolution: 0 (flat against its neighbour) to 90 (square to it)
        out["turn_min"], out["turn_max"] = float(t.min()), float(t.max())
    else:
        out["turn_min"] = out["turn_max"] = 90.0
    pen = 0.0
    if cfg.obstacles:
        A, _W, Z = fr
        for ob in cfg.obstacles:
            idx = np.nonzero(ob.near(x, geo.reach + 1.0))[0]
            if not len(idx):
                continue
            delta, n, _f = ob.query(x[idx]) if not isinstance(ob, Mesh) else ob.query(x[idx], geo.reach + 1.0)
            pen = max(pen, float((geo.support(n, A[idx], Z[idx]) - delta).max()))
    out["penetration"] = max(pen, 0.0)
    out["through"] = through_pairs(x, cfg.obstacles, geo.reach + 1.0) if cfg.obstacles else 0
    if res is not None:
        out["settled"], out["residual"], out["steps"] = bool(res["settled"]), float(res["residual"]), int(res["steps"])
    P = out["problems"]
    if res is not None and not res["settled"]:
        (P if res["residual"] > 3e-3 else out["warnings"]).append(f"it did not quite come to rest (still creeping {res['residual']:.1e} wire diameters per step after {res['steps']} steps)")
    if clear < OK_CLEAR:
        P.append(f"{bad} pair(s) of links have wires that cross (closest {clear:.2f} wire diameters, 1 is touching)")
    if miss > OK_PIN:
        P.append(f"a pin or lock is missed by {miss:.2f} wire diameters: the chain does not reach it (too few links, or the held links are too far apart)")
    if out["penetration"] > OK_PEN:
        P.append(f"a link is {out['penetration']:.2f} wire diameters into an obstacle")
    if out["through"]:
        P.append(f"{out['through']} joint(s) between two links pass through a thin part or a wall (the chain is on both sides of it where there is no hole)")
    if out["pitch_max"] > 1.02:
        P.append(f"two links are pulled {out['pitch_max']:.2f} link lengths apart: the chain is stretched")
    out["ok"] = not P
    return out


def score(v):
    """One number for comparing two results of the same chain: lower is better."""
    return (len(v["problems"]) * 100.0 + max(0.0, OK_CLEAR - v["clearance"]) * 60.0 + v["pin_miss"] * 20.0 + v["penetration"] * 20.0 + v.get("through", 0) * 30.0)


def clean_up(geo, x, cfg, iters=80, target=0.985):
    """Moves links apart where their wires cross, keeping the pins and the obstacles, and gives back the best positions it saw (never worse than the ones it was given)."""
    best_x = x.copy()
    best_v = verify(geo, best_x, cfg)
    if best_v["clearance"] >= target:
        return best_x, best_v, 0
    held = norm_held(cfg.pins, len(x))
    cur = x.copy()
    used = 0
    for it in range(iters):
        fr = frames(cur, cfg.up, held, cfg.rho)
        corr, n = wire_corrections(geo, cur, fr, target + 0.005, 0.5)
        if not n:
            break
        used = it + 1
        cur = cur + corr
        hold(cur, held, geo)
        if cfg.obstacles:
            contacts(geo, cur, cfg.obstacles, frames(cur, cfg.up, held, cfg.rho))
        v = verify(geo, cur, cfg)
        if score(v) < score(best_v):
            best_x, best_v = cur.copy(), v
        if best_v["clearance"] >= target:
            break
    return best_x, best_v, used


def hang(path_mm, d, li, wi, bend, count, pins_mm, obstacles_mm=(), gravity=(0, 0, -1), up=(0, 0, 1), steps=6000, seconds=60.0, polish=True, progress=None, stud=False, start=None, free=False, alpha=0.3, alpha_end=0.05):
    """The whole job in millimetres: link centres from the rough path (spaced evenly along it), settled, cleaned up when wires cross, and checked.
    path_mm (k, 3) a polyline; d the wire diameter, li / wi the inner length and width of a link (mm); pins_mm [(link index or -1, point, peg direction or None)];
    obstacles_mm [Plane / Bar / Mesh in mm]; start (count, 3) mm: where the link centres begin (default: evenly along the path); free: the free orientation (every link turns about its own axis as its wires and the contacts allow, and may sit part-way into its neighbour).  Returns {"x" (mm), "frames" (A, W, Z), "check", "raw_check", "cleaned", ...}."""
    geo = Geometry(li / d, wi / d, bend, stud)
    obs = [o.scaled(1.0 / d) for o in obstacles_mm]
    pins = []
    for h in pins_mm:
        if isinstance(h, dict):
            g = dict(h)
            g["P"] = np.asarray(g["P"], float) / d
            pins.append(g)
        else:
            k, p, ax = h
            pins.append((k, np.asarray(p, float) / d, None if ax is None else unit(ax)))
    cfg = Settings(pins, obs, gravity, up, steps, seconds, free=free, alpha=alpha, alpha_end=alpha_end)
    x0 = resample(np.asarray(path_mm, float) / d, count) if start is None else np.asarray(start, float) / d       # `start`: where the links begin (mm), instead of evenly along the path
    if len(x0) != count:
        raise ChainError(f"{len(x0)} start positions for {count} links")
    r = settle(x0, geo, cfg, progress)
    x = r["x"]
    v = verify(geo, x, cfg, r)
    out = {"geo": geo, "cfg": cfg, "raw_check": v, "cleaned": False, "settle": r}
    if polish and v["clearance"] < 0.985 and (r["settled"] or r["residual"] < 3e-3):
        x2, v2, used = clean_up(geo, x, cfg)
        v2.update({k: v[k] for k in ("settled", "residual", "steps") if k in v})
        if score(v2) < score(v):
            x, v, out["cleaned"] = x2, v2, True
        else:
            v["warnings"].append("the clean-up of crossing wires made it no better and was dropped")
    fr = frames(x, cfg.up, norm_held(pins, len(x)), cfg.rho)
    out.update({"x": x * d, "frames": fr, "check": v})
    return out
