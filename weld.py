"""weld.py - a weld bead along the joint between two faces (Part > Tools > Weld).  Qt-free: the part window (part_weld.py) and the model (pm_model.run_weld) call it.

WHAT IT MAKES.  For the edge (or the chain of edges) you pick, the two faces that meet at it give, at every station of the edge, a local frame:
    U1 the direction along face 1 away from the edge, U2 the same on face 2, E2 = the outward normal of face 1 (the air side), and phi the angle between the two faces
    measured through the air (T-joint 90 degrees, a box's outside corner 270).
The section of the bead (profile_pts) is placed at every station with its two legs on the two faces (a on face 1, b on face 2), a ripple is added to its free surface (the
waveform, its pitch and depth), and the stations are joined into a B-spline surface that is closed by the two legs and two end caps into a solid.  A chain that comes back to
where it began (a ring round a post) has no caps.  Where a chain turns a corner (the rails of a square tube on a plate) each side is a run of its own, extended past the corner
and cut by the mitre plane, so the beads meet like the corner of a picture frame (the ripple fades out towards the corner).  A split where the bead goes on smooth is not a
break in the solid: the ripple dips there as it does at the end of a run (the taper ticks).
Past 180 degrees (an outside corner) a weld is a round: the kernel's own fillet of the edge, radius from the two sizes (no ripple - the "walking the cup" / ripple of a round is not built).

ALL LENGTHS ARE mm.  NOTHING HERE POINTS AT A FACE BY POSITION: the faces come from the solid's own topology (naming.edge_faces), the part model keeps the references.
"""
import math

import numpy as np
from build123d import Align, Box, Compound, Edge, Face, Location, Plane, Shape, Shell, Solid, Vector, Wire
from build123d import PositionMode
from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.collections import Array2_gp_Pnt as TColgp_Array2OfPnt
from OCP.GeomAPI import GeomAPI_PointsToBSplineSurface, GeomAPI_ProjectPointOnSurf
from OCP.BRep import BRep_Tool
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.gp import gp_Pnt, gp_Pnt2d
from OCP.ShapeFix import ShapeFix_Solid
from OCP.TopAbs import TopAbs_IN, TopAbs_ON
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace

import naming as nmg


class WeldError(Exception):
    pass


# ------------------------------------------------------------------------------------------------------------------ waveforms
def _norm_wave(fn):
    u = np.linspace(0, 1, 2000, endpoint=False)
    g = fn(u)
    m, s = g.mean(), np.abs(g - g.mean()).max()
    return lambda x: (fn(x) - m) / s


_RAW = {
    "Sine":     lambda u: np.sin(2 * np.pi * u),
    "Rounded":  lambda u: np.tanh(1.8 * np.sin(2 * np.pi * u)) / np.tanh(1.8),
    "Triangle": lambda u: 2 / np.pi * np.arcsin(np.sin(2 * np.pi * u)),
    "Sawtooth": lambda u: np.where((u % 1) < 0.82, -1 + 2 * (u % 1) / 0.82, 1 - 2 * ((u % 1) - 0.82) / 0.18),
    "Staccato": lambda u: np.where(np.abs((u % 1) - 0.5) < 0.16, np.cos(np.pi * ((u % 1) - 0.5) / 0.32) ** 2, 0.0),
    "Stepped":  lambda u: np.tanh(5 * np.sin(2 * np.pi * u)) / np.tanh(5),
}
WAVES = {k: _norm_wave(v) for k, v in _RAW.items()}
WAVE_NAMES = list(WAVES)
PROFILES = ["Concave fillet", "Flat", "Convex"]           # the nominal section (before the ripple); a corner past 180 degrees is always a round


def wave(name, u, sharp=0.0, skew=0.0):
    """The waveform `name` at u (in pitches; one period per 1): -1 .. 1.  sharp (%) squeezes the flanks so that only the crests stay tall (0 = as drawn);
    skew (%, -90 .. 90) moves the crest later (positive) or earlier (negative) inside the period and stretches the other flank to make room."""
    if name not in WAVES:
        raise WeldError(f"unknown waveform '{name}' (use one of {', '.join(WAVE_NAMES)})")
    u = np.asarray(u, float)
    k = max(-0.9, min(0.9, float(skew) / 100.0))
    if k:
        v = u % 1.0
        u = np.floor(u) + v - k * np.sin(2 * np.pi * v) / (2 * np.pi)
    g = WAVES[name](u)
    if sharp:
        g = np.sign(g) * np.abs(g) ** (1.0 + float(sharp) / 25.0)
    return g


# ------------------------------------------------------------------------------------------------------------------ the section
def _u(deg):
    a = math.radians(deg)
    return np.array([math.cos(a), math.sin(a)])


def profile_pts(phi, a, b, kind, conv=0.14, n=40, tmin=(3.0, 3.0)):
    """The section of the bead in the plane across the edge: the root (0, 0) first, then toe 1 (a along face 1) over the free surface to toe 2 (b along face 2, at angle phi).
    kind: Flat | Convex | Concave fillet.  An arc never leaves a toe lower than tmin degrees above its face (a concave bead in a wide joint turns flat instead of cutting into the face)."""
    O = np.zeros(2)
    P1, P2 = a * _u(0), b * _u(phi)
    M = (P1 + P2) / 2
    chord = float(np.linalg.norm(P2 - P1))
    if kind == "Flat" or chord < 1e-9:
        return [O] + [P1 + (P2 - P1) * k / n for k in range(n + 1)]
    nrm = M / np.linalg.norm(M)
    conc = kind != "Convex"
    h = conv * chord
    if conc:                                                            # the arc's tangent at a toe stays 3 degrees above the face
        d1, d2 = P2 - P1, P1 - P2
        b1 = math.degrees(math.acos(max(-1, min(1, float(d1 @ -P1) / (chord * a)))))
        b2 = math.degrees(math.acos(max(-1, min(1, float(d2 @ -P2) / (chord * b)))))
        room = min(b1 - tmin[0], b2 - tmin[1])
        if room <= 0.5:
            return [O] + [P1 + (P2 - P1) * k / n for k in range(n + 1)]
        h = min(h, 0.5 * chord * math.tan(math.radians(room) / 2))
    mid = M + nrm * h * (-1 if conc else 1)
    ax, ay = P1
    bx, by = mid
    cx, cy = P2
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    ux = ((ax ** 2 + ay ** 2) * (by - cy) + (bx ** 2 + by ** 2) * (cy - ay) + (cx ** 2 + cy ** 2) * (ay - by)) / d
    uy = ((ax ** 2 + ay ** 2) * (cx - bx) + (bx ** 2 + by ** 2) * (ax - cx) + (cx ** 2 + cy ** 2) * (bx - ax)) / d
    C = np.array([ux, uy])
    r = float(np.linalg.norm(P1 - C))
    a0, a1, am = (math.atan2(*(q - C)[::-1]) for q in (P1, P2, mid))
    wrap = lambda x: (x + math.pi) % (2 * math.pi) - math.pi
    d1_, dm = wrap(a1 - a0), wrap(am - a0)
    if not (0 < dm / d1_ < 1):
        d1_ -= math.copysign(2 * math.pi, d1_)
    return [O] + [C + r * np.array([math.cos(a0 + d1_ * k / n), math.sin(a0 + d1_ * k / n)]) for k in range(n + 1)]


# ------------------------------------------------------------------------------------------------------------------ the faces of an edge
def _v3(v):
    return np.array([v.X, v.Y, v.Z], float)


def _unit(v):
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-15 else v


def _uv_on(face, p):
    """(surface point, u, v) of the point of the face's surface nearest to p."""
    srf = BRep_Tool.Surface_s(face.wrapped)
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), srf)
    if pr.NbPoints() < 1:
        return None
    u, v = pr.LowerDistanceParameters()
    q = pr.NearestPoint()
    return np.array([q.X(), q.Y(), q.Z()]), u, v


def _on_face(face, p):
    """True when the point of the face's surface nearest to p lies on the face (not outside its outline)."""
    r = _uv_on(face, p)
    if r is None:
        return False
    cl = BRepClass_FaceClassifier()
    cl.Perform(face.wrapped, gp_Pnt2d(r[1], r[2]), 1e-7)
    return cl.State() in (TopAbs_IN, TopAbs_ON)


def _normal(face, p):
    return _unit(_v3(face.normal_at(Vector(*[float(x) for x in p]))))


def _project(face, p):
    r = _uv_on(face, p)
    return r[0] if r is not None else np.asarray(p, float)


def edge_points(edge, n):
    """n points along the edge (by length), its natural direction."""
    L = edge.length
    return np.array([_v3(edge.position_at(L * k / (n - 1), position_mode=PositionMode.LENGTH)) for k in range(n)])


def edge_dirs(edge, n):
    L = edge.length
    return np.array([_v3(edge.tangent_at(L * k / (n - 1), position_mode=PositionMode.LENGTH)) for k in range(n)])


def _ends(edge):
    return _v3(edge.position_at(0)), _v3(edge.position_at(1))


# ------------------------------------------------------------------------------------------------------------------ chains of edges
class Chain:
    """Edges in travel order: items = [(edge, reversed)], closed when the last one ends where the first begins."""
    def __init__(self, items, closed):
        self.items, self.closed = items, closed

    @property
    def length(self):
        return sum(e.length for e, _r in self.items)


def _pt_key(p):
    return (round(float(p[0]), 4), round(float(p[1]), 4), round(float(p[2]), 4))


def _joint_class(edge, fa, fb):
    """+1 when the faces of the edge meet at less than 180 degrees (a fillet-type joint), -1 for more (an outside corner), 0 when unsure."""
    try:
        P = _v3(edge.position_at(0.5))
        t = _unit(_v3(edge.tangent_at(0.5)))
        phi = _frame_at(P, t, fa, fb, None, None)[2]
        return 1 if phi < 178 else (-1 if phi > 182 else 0)
    except Exception:                                                            # noqa: BLE001
        return 0


def find_chains(solid, edges, auto=True):
    """The edges you picked as chains.  With `auto`, each is followed through the vertices where exactly ONE other edge goes on - it borders one of the same faces and is the same
    kind of joint - until it comes back to where it began (a closed loop) or reaches a vertex with other edges (it stops there: a loop closes 'unless the vertex has other edges')."""
    ef = nmg.edge_faces(solid)
    lookup = {k.__hash__(): (k, v) for k, v in ef.items()}
    faces_of = lambda e: lookup[e.__hash__()][1]
    by_end = {}
    for e, _fs in ef.items():
        a, b = _ends(e)
        by_end.setdefault(_pt_key(a), []).append((e, 0))
        by_end.setdefault(_pt_key(b), []).append((e, 1))
    picked = []
    for e in edges:
        if e.__hash__() not in lookup:
            raise WeldError("an edge it refers to is not an edge of the part")
        if all(e.__hash__() != p.__hash__() for p in picked):
            picked.append(e)
    chains, used = [], set()
    for e0 in picked:
        if e0.__hash__() in used:
            continue
        items = [(e0, False)]
        closed = False
        fl = faces_of(e0)
        if len(fl) != 2 or fl[0].__hash__() == fl[1].__hash__():
            raise WeldError("a weld goes along an edge between two different faces; this edge is " + ("the seam of one face" if len(fl) == 2 else f"on {len(fl)} face(s)"))
        if auto:
            cls0 = _joint_class(e0, fl[0], fl[1])

            def grow(at_end):
                while True:
                    e, rev = items[-1] if at_end else items[0]
                    a, b = _ends(e)
                    p = (a if rev else b) if at_end else (b if rev else a)
                    mine = {f.__hash__() for f in faces_of(e)}
                    ok = []
                    for x, w in by_end.get(_pt_key(p), []):
                        if x.__hash__() == e.__hash__():
                            continue
                        fx = faces_of(x)
                        if len(fx) != 2 or fx[0].__hash__() == fx[1].__hash__() or not ({f.__hash__() for f in fx} & mine):
                            continue                                                # (the seam of a round face has the same face on both sides)
                        if cls0 != 0 and _joint_class(x, fx[0], fx[1]) != cls0:
                            continue
                        ok.append((x, w))
                    if len(ok) != 1:
                        return False
                    x, w = ok[0]
                    if at_end and x.__hash__() == items[0][0].__hash__():
                        return True
                    if (not at_end) and x.__hash__() == items[-1][0].__hash__():
                        return True
                    if any(x.__hash__() == q[0].__hash__() for q in items):
                        return False
                    # w = 0: the edge starts at this vertex, so travelling on follows its natural direction at the end of the chain (and against it at the front)
                    if at_end:
                        items.append((x, w == 1))
                    else:
                        items.insert(0, (x, w == 0))
            closed = grow(True)
            if not closed:
                grow(False)
        for x, _r in items:
            used.add(x.__hash__())
        if len(items) == 1:
            a, b = _ends(e0)
            closed = closed or float(np.linalg.norm(a - b)) < 1e-6           # one edge that closes on itself (a circle)
        chains.append(Chain(items, closed))
    return chains


# ------------------------------------------------------------------------------------------------------------------ the local frame
def _frame_at(P, t, f1, f2, prev, probe_step):
    """(U1, E2, phi in degrees, n1, n2) at the point P of an edge with the unit tangent t between the faces f1 and f2.  prev = the previous (U1, U2) for continuity."""
    n1, n2 = _normal(f1, P), _normal(f2, P)
    c1, c2 = _unit(np.cross(n1, t)), _unit(np.cross(n2, t))
    if prev is None:
        s = probe_step if probe_step else 0.05
        u1 = c1 if _on_face(f1, P + c1 * s) else -c1
        u2 = c2 if _on_face(f2, P + c2 * s) else -c2
    else:
        u1 = c1 if float(c1 @ prev[0]) >= 0 else -c1
        u2 = c2 if float(c2 @ prev[1]) >= 0 else -c2
    e2 = n1
    phi = math.degrees(math.atan2(float(u2 @ e2), float(u2 @ u1))) % 360.0
    return u1, e2, phi, n1, n2, u2


# ------------------------------------------------------------------------------------------------------------------ pairing the faces of a chain
def face_pairs(chain, ef_lookup, face1=None, face2=None):
    """[(face 1, face 2)] for every edge of the chain.  A face you picked is face 1 (or 2) on the edges that border it; otherwise face 2 is the face most of the chain's edges share
    (the plate under a tube) and face 1 the other one, and the order only changes where the chain's own faces do."""
    pairs = [list(ef_lookup(e)) for e, _r in chain.items]
    count = {}
    for pr in pairs:
        for f in pr:
            count[f.__hash__()] = count.get(f.__hash__(), 0) + 1
    out, prev = [], None
    for pr in pairs:
        fa, fb = pr
        h = {fa.__hash__(): fa, fb.__hash__(): fb}
        if face1 is not None and face1.__hash__() in h:
            f1 = face1
            f2 = fb if fa.__hash__() == face1.__hash__() else fa
        elif face2 is not None and face2.__hash__() in h:
            f2 = face2
            f1 = fb if fa.__hash__() == face2.__hash__() else fa
        else:
            ca, cb = count[fa.__hash__()], count[fb.__hash__()]
            if ca != cb:
                f2, f1 = (fa, fb) if ca > cb else (fb, fa)
            elif prev is not None:                                              # the order that keeps the normals of the last edge's faces
                n1p = prev[2]
                e = chain.items[len(out)][0]
                P = _v3(e.position_at(0.5))
                f1 = fa if float(_normal(fa, P) @ n1p) >= float(_normal(fb, P) @ n1p) else fb
                f2 = fb if f1 is fa else fa
            else:
                f1, f2 = fa, fb
        e = chain.items[len(out)][0]
        P = _v3(e.position_at(0.5))
        prev = (f1, f2, _normal(f1, P))
        out.append((f1, f2))
    return out


# ------------------------------------------------------------------------------------------------------------------ settings
DEFAULTS = {"profile": "Concave fillet", "a": 4.0, "b": 4.0, "wave": "Sine", "pitch": 2.0, "depth": 0.5, "sharp": 0.0, "skew": 0.0, "bow": 0.6,
            "taper0": True, "taper1": True, "taper_len": 3.0}
NCOL = 22                              # points across the section of the bead
TOE_EXT = 0.25                         # mm: the free surface goes on at least this far past each toe
DEEP = 0.05                            # mm: and until it is this far inside the part
SKIRT_K = 0.1                          # the bead reaches into the parts by this fraction of its size (between 0.1 mm and SKIRT_MAX) plus 1.5 times the toe correction
SKIRT_MAX = 0.5
RIPPLE_EDGE = 1.5                        # the ripple dies away towards the toes as sin(tau*pi) to this power (the toe then meets its face at the angle of the section)
PER_PITCH = 8.0                        # rows of the grid in one pitch of the ripple (12 for the waveforms with sharp flanks)
PER_PITCH_SHARP = 12.0
MITRE_OVERLAP = 0.0                    # mm: how far the run after a corner is cut into the run before it (0: the two cuts lie exactly on each other)
SPLIT_OVERLAP = 0.0                    # mm: the same where a smooth bead is split (the two runs have the same surface there, so they must not overlap)
MAX_TURN = 150.0                       # degrees: a chain that turns more than this at a vertex cannot be mitred
CORNER_TOL = 10.0                      # degrees: a turn (or a change of the faces' normals) smaller than this is followed as one smooth bead


def smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


class Path:
    """A chain as one curve: position, tangent and the index of the edge at every distance s from its start."""
    def __init__(self, chain):
        self.chain = chain
        self.lens = np.array([e.length for e, _r in chain.items], float)
        self.cum = np.r_[0.0, np.cumsum(self.lens)]
        self.L = float(self.cum[-1])

    def at(self, s):
        s = (s % self.L) if self.chain.closed else min(max(s, 0.0), self.L)
        k = int(np.searchsorted(self.cum, s, side="right") - 1)
        k = min(max(k, 0), len(self.lens) - 1)
        e, rev = self.chain.items[k]
        d = s - self.cum[k]
        d = self.lens[k] - d if rev else d
        d = min(max(d, 0.0), self.lens[k])
        p = _v3(e.position_at(d, position_mode=PositionMode.LENGTH))
        t = _unit(_v3(e.tangent_at(d, position_mode=PositionMode.LENGTH)))
        return p, (-t if rev else t), k


def _corners(path, pairs):
    """Distances s along the chain where it turns a corner (the tangent or the faces' directions jump), and the turn there."""
    out = []
    n = len(path.lens)
    for k in range(n if path.chain.closed else n - 1):
        s = float(path.cum[k + 1]) if k + 1 < n else path.L
        e = 1e-5
        pa, ta, _ = path.at(s - e)
        pb, tb, _ = path.at(s + e) if (k + 1 < n) else path.at(e)
        ka, kb = k, (k + 1) % n
        turn = math.degrees(math.acos(max(-1.0, min(1.0, float(ta @ tb)))))
        jump = 0.0
        for fi in (0, 1):
            na, nb = _normal(pairs[ka][fi], pa), _normal(pairs[kb][fi], pb)
            jump = max(jump, math.degrees(math.acos(max(-1.0, min(1.0, float(na @ nb))))))
        if turn > CORNER_TOL or jump > CORNER_TOL:
            out.append((s % path.L if path.chain.closed else s, turn))
    return out


def _segments(path, pairs, cuts):
    """[(s0, s1, start_kind, end_kind)] the runs of a chain: between the corners and the cuts the user asked for.  kind = 'corner' (mitred with the run beside it) or 'free'."""
    corners = _corners(path, pairs)
    for _s, turn in corners:
        if turn > MAX_TURN:
            raise WeldError(f"the chain turns {turn:.0f} degrees at a corner - too sharp to mitre the two beads; split it there instead")
    marks = {}
    for s, _t in corners:
        marks[round(s, 6)] = "corner"
    for s in cuts:
        key = round(float(s) % path.L if path.chain.closed else float(s), 6)
        if 1e-6 < key < path.L - 1e-6 or path.chain.closed:
            if not any(abs(key - m) < 1e-4 for m in marks):
                marks[key] = "split"
    pts = sorted(marks)
    if path.chain.closed:
        if not pts:
            return [(0.0, path.L, "ring", "ring")]
        segs = []
        for i, s in enumerate(pts):
            nxt = pts[(i + 1) % len(pts)] + (path.L if i + 1 == len(pts) else 0.0)
            segs.append((s, nxt, marks[s], marks[pts[(i + 1) % len(pts)]]))
        return segs
    bounds = [0.0] + pts + [path.L]
    kinds = ["free"] + [marks[p] for p in pts] + ["free"]           # (free: the end of the chain; corner / split: another run goes on from there)
    return [(bounds[i], bounds[i + 1], kinds[i], kinds[i + 1]) for i in range(len(bounds) - 1) if bounds[i + 1] - bounds[i] > 1e-6]


# ------------------------------------------------------------------------------------------------------------------ the solid of one run
def _bspline_face(G):
    ns, nt, _ = G.shape
    arr = TColgp_Array2OfPnt(1, ns, 1, nt)
    for i in range(ns):
        for j in range(nt):
            arr.SetValue(i + 1, j + 1, gp_Pnt(*[float(v) for v in G[i, j]]))
    fit = GeomAPI_PointsToBSplineSurface()
    fit.Interpolate(arr)                                    # through every point (cubic, C2); the tolerance-driven fit of the same points sometimes ran away to a surface of millions of mm2
    if not fit.IsDone():
        raise WeldError("the bead surface could not be fitted")
    fc = Face(BRepBuilderAPI_MakeFace(fit.Surface(), 1e-6).Face())
    span = float(np.ptp(G.reshape(-1, 3), axis=0).max())
    if not fc.is_valid or fc.area > 4.0 * span * span:
        raise WeldError("the bead surface could not be fitted")
    return fc


def _spline(pts):
    return Edge.make_spline([Vector(*[float(x) for x in p]) for p in pts])


def _line(a, b):
    return Edge.make_line(Vector(*[float(x) for x in a]), Vector(*[float(x) for x in b]))


def _sew_solid(faces, tol=2e-3):
    sew = BRepBuilderAPI_Sewing(tol)
    for f in faces:
        sew.Add(f.wrapped)
    sew.Perform()
    shell = Shape.cast(sew.SewedShape())
    try:
        so = Solid(Shell(shell.faces()))
    except Exception as ex:                                                      # noqa: BLE001
        raise WeldError(f"the bead surfaces do not close into a solid ({ex or type(ex).__name__})")
    fx = ShapeFix_Solid(so.wrapped)
    fx.Perform()
    so = Solid(fx.Solid())
    if so.volume < 0:
        so = Solid(so.wrapped.Reversed())
    if BRepClass3d_SolidClassifier(so.wrapped, gp_Pnt(1e6, 1e6, 1e6), 1e-6).State() == TopAbs_IN:      # inside out: a point far away reads as inside
        so = Solid(so.wrapped.Reversed())
    return so, sew.NbFreeEdges()


def _ring_faces(S):
    """Faces of a closed ring (S = the section grids, see _rows): two halves of every surface, so that no face has to wrap round."""
    n = len(S["free"])
    h = n // 2
    faces = []
    for lo, hi in ((0, h), (h, n)):
        idx = [r % n for r in range(lo, hi + 1)]
        faces += _side_faces({k: v[idx] for k, v in S.items()})
    return faces


def _side_faces(S):
    """The faces along a run: the free surface (a B-spline through the grid) and the four inside faces (the bead reaches into the two parts by the skirt, so that no face of the
    tool lies on a face of the part: a boolean cannot fuse a B-spline that only happens to lie on a plane)."""
    F, X1, R, X2 = S["free"], S["x1"], S["r"], S["x2"]
    return [_bspline_face(F),
            Face.make_surface_from_curves(_spline(F[:, 0]), _spline(X1)),
            Face.make_surface_from_curves(_spline(X1), _spline(R)),
            Face.make_surface_from_curves(_spline(R), _spline(X2)),
            Face.make_surface_from_curves(_spline(X2), _spline(F[:, -1]))]


def _cap(S, i):
    F, X1, R, X2 = S["free"][i], S["x1"][i], S["r"][i], S["x2"][i]
    w = Wire([_spline(F), _line(F[-1], X2), _line(X2, R), _line(R, X1), _line(X1, F[0])])
    try:
        fc = Face(w)
        if fc.is_valid:
            return fc
    except Exception:                                                            # noqa: BLE001
        pass
    return Face.make_surface(w)


def _lowest(pts, nrm, phi, keep=0.03):
    """How far (negative) every point of the section may be pushed along its normal before it is nearer than `keep` mm to face 1 (the line y = 0) or to face 2."""
    ph = math.radians(phi)
    n2 = np.array([math.sin(ph), -math.cos(ph)])                      # outward normal of face 2 in the section
    lim = np.full(len(pts), -1e9)
    for h0, slope in ((pts[:, 1], nrm[:, 1]), (pts @ n2, nrm @ n2)):
        with np.errstate(divide="ignore", invalid="ignore"):
            lo = np.where(slope > 1e-6, -(h0 - keep) / slope, -1e9)
        lim = np.maximum(lim, np.minimum(lo, 0.0))
    return lim


def _rows(spec, frames, q, fade):
    """The grids of the bead, one row for every station: the free surface from just past toe 1 to just past toe 2 (its ripple is added here), and the three lines of the skirt
    (down from each end of the free surface into the part it lies on, and the root pushed into the corner)."""
    a, b, kind = spec["a"], spec["b"], spec["profile"]
    pitch, amp = spec["pitch"], spec["depth"] / 2.0
    ncol = NCOL
    n = len(q)
    F = np.zeros((n, ncol + 2, 3))
    X1, R, X2 = np.zeros((n, 3)), np.zeros((n, 3)), np.zeros((n, 3))
    E = np.zeros((n, 2))
    for i, fr in enumerate(frames):
        fall1 = max(0.0, -float(fr["c1"] @ fr["nt1"]))                                  # how far a curved face falls away from the toe's straight line: the toe has to meet it at that much more
        fall2 = max(0.0, -float(fr["c2"] @ fr["nt2"]))
        tmin = (3.0 + math.degrees(math.atan2(2 * fall1, a)), 3.0 + math.degrees(math.atan2(2 * fall2, b)))
        pts = np.array(profile_pts(fr["phi"], a, b, kind, n=ncol - 1, tmin=tmin)[1:])
        m = len(pts)
        tang = np.gradient(pts, axis=0)
        tang /= np.maximum(np.linalg.norm(tang, axis=1), 1e-12)[:, None]
        nrm = np.column_stack([tang[:, 1], -tang[:, 0]])
        if np.dot(nrm[m // 2], pts.mean(axis=0)) < 0:
            nrm = -nrm
        arc = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
        xt = arc - arc[-1] / 2
        tau = arc / max(arc[-1], 1e-12)
        wt = np.sin(np.pi * tau) ** RIPPLE_EDGE
        hw = max(arc[-1] / 2, 1e-9)
        p2 = pts
        if amp > 1e-9:
            u = q[i] / pitch - spec["bow"] * (xt / hw) ** 2 / pitch
            d = amp * wt * fade[i] * wave(spec["wave"], u, spec["sharp"], spec["skew"])
            d = np.maximum(d, _lowest(pts, nrm, fr["phi"]))                      # a trough never goes below the face it runs out on (the toe stays a toe)
            p2 = pts + nrm * d[:, None]
        c1, c2 = fr["c1"], fr["c2"]
        P, U1, E2 = fr["P"], fr["U1"], fr["E2"]
        d1 = (pts[0] - pts[1]) / np.linalg.norm(pts[0] - pts[1])                 # the free surface goes on past each toe along its own direction until it is clearly inside the part
        d2 = (pts[-1] - pts[-2]) / np.linalg.norm(pts[-1] - pts[-2])
        U2, n2 = fr["U2"], fr["n2"]
        t1 = d1[0] * U1 + d1[1] * E2
        t2 = d2[0] * U1 + d2[1] * E2
        e1 = min(max(DEEP / max(-float(t1 @ fr["nt1"]), 0.03), TOE_EXT), 2.0)     # (the further the flatter it meets the face)
        e2 = min(max(DEEP / max(-float(t2 @ fr["nt2"]), 0.03), TOE_EXT), 2.0)
        E[i] = e1, e2
        p2 = np.vstack([pts[0] + d1 * e1, p2, pts[-1] + d2 * e2])
        tt = np.r_[0.0, tau, 1.0]
        F[i] = P + np.outer(p2[:, 0], U1) + np.outer(p2[:, 1], E2) + np.outer(1 - tt, c1) + np.outer(tt, c2)
        dl = min(max(SKIRT_K * min(a, b), 0.1), SKIRT_MAX) + 1.5 * max(float(np.linalg.norm(c1)), float(np.linalg.norm(c2)))
        X1[i] = F[i, 0] - dl * fr["nt1"]
        X2[i] = F[i, -1] - dl * fr["nt2"]
        R[i] = P - dl * (E2 + n2)
    return {"free": F, "x1": X1, "r": R, "x2": X2, "ext": E}


def _toe_fix(f1, f2, P, U1, U2, a, b):
    """How far the two toes (a along face 1, b along face 2, in straight lines) have to move to lie on their faces: 0 for a flat face."""
    c1 = c2 = np.zeros(3)
    if f1.geom_type.name != "PLANE":
        t = P + a * U1
        c1 = _project(f1, t) - t
    if f2.geom_type.name != "PLANE":
        t = P + b * U2
        c2 = _project(f2, t) - t
    return c1, c2


def run_solid(path, pairs, seg, fwd, spec, mitre0, mitre1, probe, cuts=()):
    """The solid of one run of a chain.  seg = (s0, s1, kind0, kind1) in the chain's distance; fwd = travel in the direction of the chain; mitre0 / mitre1 = (V, m_cut) of
    the mitre plane at the start / end of the travel (or None).  cuts = distances from s0 (along the chain) where the user split the bead but it goes on smooth: the ripple dips
    there as it does at the end of a run (taper ticks), with no break in the surface."""
    s0, s1, k0, k1 = seg
    L = s1 - s0
    a, b = spec["a"], spec["b"]
    ring = k0 == "ring"
    pitch = spec["pitch"]
    if ring:
        pitch = L / max(1, round(L / pitch))
        spec = dict(spec, pitch=pitch)
    at = (lambda q: path.at(s0 + q)) if fwd else (lambda q: path.at(s1 - q))
    sgn = 1.0 if fwd else -1.0

    def frame(q, prev):
        P, t, k = at(q if ring else min(max(q, 1e-6), L - 1e-6))             # (an end that is a corner belongs to THIS run's edge, not to the next one's)
        t = t * sgn
        f1, f2 = pairs[k]
        U1, E2, phi, n1, n2, U2 = _frame_at(P, t, f1, f2, prev, probe)
        c1, c2 = _toe_fix(f1, f2, P, U1, U2, a, b)
        nt1 = _normal(f1, P + a * U1 + c1) if f1.geom_type.name != "PLANE" else E2                # the faces' outward normals at the toes (the bead goes into the parts along them)
        nt2 = _normal(f2, P + b * U2 + c2) if f2.geom_type.name != "PLANE" else n2
        return {"P": P, "t": t, "U1": U1, "E2": E2, "phi": phi, "U2": U2, "n2": n2, "c1": c1, "c2": c2, "k": k, "nt1": nt1, "nt2": nt2}

    straight = all(e.geom_type.name == "LINE" for e, _r in path.chain.items) and all(pr[0].geom_type.name == "PLANE" and pr[1].geom_type.name == "PLANE" for pr in pairs)
    per = PER_PITCH_SHARP if spec["wave"] in ("Sawtooth", "Staccato", "Stepped") else PER_PITCH
    if spec["depth"] < 1e-9:
        step = 2.0 if straight else 0.5                             # nothing to show but the smooth section: a few rows do
    else:
        step = min(pitch / per, 2.0 if straight else 0.6)
    nmain = int(max(8, math.ceil(L / step)))
    qs = np.linspace(0.0, L, nmain + 1)
    if ring:
        qs = qs[:-1]
    frames = [None] * len(qs)                                   # the side of each face is found in the middle of the run (away from any corner that would make the probe ambiguous) and followed from there
    mid = len(qs) // 2
    frames[mid] = frame(qs[mid], None)
    for order in (range(mid + 1, len(qs)), range(mid - 1, -1, -1)):
        prev = (frames[mid]["U1"], frames[mid]["U2"])
        for i in order:
            frames[i] = frame(qs[i], prev)
            prev = (frames[i]["U1"], frames[i]["U2"])
    ext0, ext1 = [], []
    for end, mit, idx in ((0, mitre0, 0), (1, mitre1, -1)):
        if mit is None:
            continue
        V, m_cut = mit
        fr = frames[idx]
        Te = fr["t"] * (-1.0 if end == 0 else 1.0)
        S1 = _rows(spec, [fr], np.array([0.0]), np.array([0.0]))
        G1 = np.vstack([S1["free"][0], S1["x1"], S1["r"], S1["x2"]])
        need = float(np.max((V - G1) @ m_cut)) / float(Te @ m_cut)
        need = max(need, 0.0) + max(0.5, 0.3 * max(a, b))
        nx = int(max(3, math.ceil(need / step)))                        # the extension has rows as close as the run itself (a B-spline through rows that are far apart in one place and close in another swings)
        for j in range(1, nx + 1):
            d = need * j / nx
            f2 = dict(fr, P=fr["P"] + Te * d)
            (ext0 if end == 0 else ext1).append((d, f2))
    frames = [f for _d, f in reversed(ext0)] + frames + [f for _d, f in ext1]
    q = np.array([-d for d, _f in reversed(ext0)] + list(qs) + [L + d for d, _f in ext1])

    cq = sorted((c if fwd else L - c) for c in cuts)                 # the cuts in the direction of travel
    span = np.diff(np.r_[0.0, cq, L]) if not ring else (np.diff(np.r_[cq, cq[0] + L]) if cq else np.array([L]))
    taper_len = min(spec["taper_len"], float(np.min(span)) / 2.0)
    fade = np.ones(len(q))
    cl = min(pitch, 0.4 * L)
    for i, qi in enumerate(q):
        f = 1.0
        if not ring:
            if k0 == "corner":
                f *= float(smooth(qi / cl))
            elif spec["taper0"] and taper_len > 1e-9:
                f *= float(smooth(qi / taper_len))
            if k1 == "corner":
                f *= float(smooth((L - qi) / cl))
            elif spec["taper1"] and taper_len > 1e-9:
                f *= float(smooth((L - qi) / taper_len))
        for c in cq:
            t = qi - c
            if ring:
                t = (t + L / 2.0) % L - L / 2.0
            if t < 0 and spec["taper1"] and taper_len > 1e-9:
                f *= float(smooth(-t / taper_len))
            elif t >= 0 and spec["taper0"] and taper_len > 1e-9:
                f *= float(smooth(t / taper_len))
        fade[i] = f
    S = _rows(spec, frames, q, fade)
    if ring:
        faces = _ring_faces(S)
    else:
        faces = _side_faces(S) + [_cap(S, 0), _cap(S, -1)]
    so, free = _sew_solid(faces)
    if not so.is_valid or so.volume <= 1e-9:
        raise WeldError("the bead could not be built along this edge (the faces turn too sharply for the size); try a smaller width or height")
    for mit in (mitre0, mitre1):
        if mit is None:
            continue
        V, m_cut = mit
        pl = Plane(origin=tuple(float(x) for x in V), z_dir=tuple(float(x) for x in m_cut))
        bx = Box(1e4, 1e4, 1e4, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(Location(pl))
        so = so - bx
        if not so.solids():
            raise WeldError("a corner removed a whole bead (a run too short for the size)")
        so = so.solids()[0] if len(so.solids()) == 1 else Compound(so.solids())
    info = {"length": L, "rows": len(q), "phi": (min(f["phi"] for f in frames), max(f["phi"] for f in frames)), "free_edges": free}
    return so, info


# ------------------------------------------------------------------------------------------------------------------ cuts, direction, the whole weld
def _merge(segs, fwds, spec, closed):
    """Runs that a split divides but that go on smooth, in the same direction and with the same taper at both sides, are one bead with a dip of the ripple at the split: no mitre,
    no boolean between them.  Returns [(s0, s1, k0, k1, cuts, fwd)]; cuts = distances from s0 (along the chain)."""
    same = lambda a, b: a["k1"] == "split" and b["k0"] == "split" and a["fwd"] == b["fwd"] and (spec["taper0"] == spec["taper1"] or spec["depth"] < 1e-9)
    runs = [dict(s0=a, s1=b, k0=k0, k1=k1, cuts=[], fwd=f) for (a, b, k0, k1), f in zip(segs, fwds)]

    def join(a, r, shift=0.0):
        a["cuts"] += [a["s1"] - a["s0"]] + [c + (r["s0"] + shift - a["s0"]) for c in r["cuts"]]
        a["s1"] = r["s1"] + shift
        a["k1"] = r["k1"]

    out = [runs[0]]
    for r in runs[1:]:
        if same(out[-1], r):
            join(out[-1], r)
        else:
            out.append(r)
    if closed and len(out) > 1 and out[-1]["k1"] == "split" and out[0]["k0"] == "split" and out[-1]["fwd"] == out[0]["fwd"] and (spec["taper0"] == spec["taper1"] or spec["depth"] < 1e-9):
        r = out.pop(0)
        path_len = out[-1]["s1"] - r["s0"]                      # the last run ends where the first one begins (one loop later)
        join(out[-1], r, shift=path_len)
    res = []
    for r in out:
        k0, k1, cuts = r["k0"], r["k1"], r["cuts"]
        if closed and len(out) == 1 and k0 == "split" and k1 == "split":
            k0 = k1 = "ring"
            cuts = cuts + [0.0]
        res.append((r["s0"], r["s1"], k0, k1, cuts, r["fwd"]))
    return res


def _distance_of_point(path, q, n=600):
    ss = np.linspace(0, path.L, n)
    pts = np.array([path.at(s)[0] for s in ss])
    i = int(np.argmin(np.linalg.norm(pts - np.asarray(q, float), axis=1)))
    lo, hi = ss[max(i - 1, 0)], ss[min(i + 1, n - 1)]
    for _ in range(30):                                                         # refine by ternary search
        m1, m2 = lo + (hi - lo) / 3, hi - (hi - lo) / 3
        d1 = np.linalg.norm(path.at(m1)[0] - q)
        d2 = np.linalg.norm(path.at(m2)[0] - q)
        lo, hi = (lo, m2) if d1 < d2 else (m1, hi)
    return 0.5 * (lo + hi)


def _crossings(path, origin, normal, n=600):
    ss = np.linspace(0, path.L, n + 1)
    d = np.array([float((path.at(s)[0] - origin) @ normal) for s in ss])
    out = []
    for i in range(n):
        if d[i] == 0 or d[i] * d[i + 1] < 0:
            lo, hi, dl = ss[i], ss[i + 1], d[i]
            for _ in range(40):
                mid = 0.5 * (lo + hi)
                dm = float((path.at(mid)[0] - origin) @ normal)
                if dl * dm <= 0:
                    hi = mid
                else:
                    lo, dl = mid, dm
            out.append(0.5 * (lo + hi))
    return out


def _angles(path, pairs, probe):
    """phi (degrees) at a few places along every edge of the chain."""
    out = []
    for k, (e, _r) in enumerate(path.chain.items):
        for x in (0.15, 0.5, 0.85):
            s = float(path.cum[k] + x * path.lens[k])
            P, t, kk = path.at(s)
            out.append(_frame_at(P, t, pairs[kk][0], pairs[kk][1], None, probe)[2])
    return out


def make(solid, edges, spec=None, auto=True, face1=None, face2=None, split=None, ref_dir=None, reverse=False):
    """(tool, 'add' | 'cut', info): the weld as a solid to fuse with the part ('add'), or the corner material a round takes away ('cut', for an outside corner).
    edges = edges of `solid`; spec = the settings (DEFAULTS); split = {"points": [xyz], "planes": [(origin, normal)], "equal": n}; ref_dir = the direction the beads travel
    towards (each run is turned so that it ends further that way than it begins), reverse = all the other way."""
    spec = dict(DEFAULTS, **(spec or {}))
    for k in ("a", "b", "pitch"):
        if not spec[k] > 0:
            raise WeldError({"a": "the width on face 1", "b": "the height on face 2", "pitch": "the pitch"}[k] + " must be greater than 0")
    if spec["depth"] < 0:
        raise WeldError("the depth cannot be negative")
    if spec["profile"] not in PROFILES:
        raise WeldError(f"unknown profile '{spec['profile']}'")
    if not edges:
        raise WeldError("pick the edge the weld goes along")
    chains = find_chains(solid, edges, auto)
    ef = nmg.edge_faces(solid)
    lookup = {k.__hash__(): v for k, v in ef.items()}
    probe = 0.02 * min(spec["a"], spec["b"])
    f1, f2 = face1, face2
    paths, phis = [], []
    for ch in chains:
        prs = face_pairs(ch, lambda e: lookup[e.__hash__()], f1, f2)
        p = Path(ch)
        paths.append((p, prs))
        phis += _angles(p, prs, probe)
    lo, hi = min(phis), max(phis)
    if hi < 182 and lo > 15:
        pass
    elif lo > 178:
        return _round(solid, chains, spec, lo, hi)
    elif hi > 182 and lo < 178:
        raise WeldError(f"the angle between the faces goes from {lo:.0f} to {hi:.0f} degrees - across 180 - along these edges: a bead and a round cannot be one weld. Pick them separately")
    else:
        raise WeldError(f"the angle between the faces is {lo:.0f} degrees here - too narrow for a weld bead")
    tools, runs, arrows = [], [], []
    n_seg, total = 0, 0.0
    for path, prs in paths:
        cuts = []
        sp = split or {}
        for q in sp.get("points", []):
            cuts.append(_distance_of_point(path, q))
        for o, nrm in sp.get("planes", []):
            cuts += _crossings(path, np.asarray(o, float), _unit(np.asarray(nrm, float)))
        n_eq = int(sp.get("equal", 0) or 0)
        if n_eq >= 2:
            cuts += [path.L * k / n_eq for k in range(0 if path.chain.closed else 1, n_eq)]
        segs = _segments(path, prs, cuts)
        n_seg += len(segs)
        total += path.L
        D = None if ref_dir is None else _unit(np.asarray(ref_dir, float))
        fwds = []
        for s0, s1, k0, k1 in segs:
            fwd = True
            if D is not None and k0 != "ring":
                d = float((path.at(s1)[0] - path.at(s0)[0]) @ D)
                if abs(d) > 1e-9 and d < 0:
                    fwd = False
            fwds.append(fwd != bool(reverse))
        for s0, s1, k0, k1, cuts_in, fwd in _merge(segs, fwds, spec, path.chain.closed):
            mit = {}
            for s_c, end, kind in ((s0, "s0", k0), (s1, "s1", k1)):
                if kind not in ("corner", "split"):
                    continue
                c = s_c % path.L if path.chain.closed else s_c
                e = 1e-5
                pb, tb, _ = path.at((c - e) % path.L if path.chain.closed else max(c - e, 0))
                pa, ta, _ = path.at((c + e) % path.L if path.chain.closed else min(c + e, path.L))
                V = path.at(c)[0]
                m = _unit(tb + ta)
                ov = MITRE_OVERLAP if kind == "corner" else SPLIT_OVERLAP
                mit[end] = (V, m) if end == "s1" else (V - ov * m, -m)
            m0, m1 = (mit.get("s0"), mit.get("s1")) if fwd else (mit.get("s1"), mit.get("s0"))
            so, info = run_solid(path, prs, (s0, s1, k0, k1), fwd, spec, m0, m1, probe, cuts_in)
            tools.append(so)
            runs.append(info)
            sm = 0.5 * (s0 + s1)
            pm_, tm_, _ = path.at(sm % path.L if path.chain.closed else sm)
            tm_ = _unit(np.asarray(tm_, float)) * (1.0 if fwd else -1.0)
            la = float(min(0.4 * (s1 - s0), max(8.0, 4.0 * spec["a"])))
            arrows.append((tuple(float(v) for v in np.asarray(pm_, float) - tm_ * la / 2), tuple(float(v) for v in tm_), la))
    tools = [t for t in tools if t.solids() and t.volume > 1e-9]
    if not tools:
        raise WeldError("the weld has no volume")
    return tools, "add", {"runs": runs, "phi": (lo, hi), "kind": "bead", "segments": n_seg, "length": total, "arrows": arrows}


def volume(shape, eps=1e-5):
    """The volume of a shape to a stated accuracy.  (shape.volume is not good enough here: on a solid trimmed out of a B-spline surface it can be wrong by half.)"""
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape.wrapped, p, eps)
    return float(p.Mass())


def check_join(before, after, tools, mode):
    """None when `after` (the part with the tools added / cut) is sound, else what is wrong, in words: a boolean on B-spline surfaces can succeed and be wrong."""
    if after is None or not after.solids():
        return "the weld could not be joined to the part here (nothing is left); try another size, pitch or depth"
    if not after.is_valid:
        return "the weld does not join to the part cleanly here; try another size, pitch or depth"
    d = volume(after) - volume(before)
    tv = sum(volume(t) for t in tools)
    if mode == "add" and not (0.15 * tv < d <= 1.002 * tv):
        return "the weld could not be joined to the part here (its volume does not add up); try another size, pitch or depth"
    if mode == "cut" and not (-1.002 * tv <= d < -1e-6):
        return "the round takes no material here"
    return None


def joint_faces(solid, edge):
    """(face 1, face 2, angle between them in degrees measured through the air, or None) of an edge of `solid`: what the panel fills in when an edge is picked.  None when the edge
    has not two faces (a seam, an edge of a sheet)."""
    ef = nmg.edge_faces(solid)
    key = edge.__hash__()
    fs = next((v for k, v in ef.items() if k.__hash__() == key), None)
    if not fs or len(fs) != 2 or fs[0].__hash__() == fs[1].__hash__():
        return None
    f1, f2 = fs
    ch = find_chains(solid, [edge], False)
    path = Path(ch[0])
    prs = face_pairs(ch[0], lambda e: {k.__hash__(): v for k, v in ef.items()}[e.__hash__()], None, None)
    phis = _angles(path, prs, 0.05)
    return prs[0][0], prs[0][1], float(np.mean(phis))


def _round(solid, chains, spec, lo, hi):
    """An outside corner (faces meeting through more than 180 degrees): the edge is rounded, the round taking the corner material (no ripple)."""
    gamma = 360.0 - 0.5 * (lo + hi)
    leg = 0.5 * (spec["a"] + spec["b"])
    r = leg * math.tan(math.radians(gamma) / 2.0)
    es = [e for ch in chains for e, _r in ch.items]
    bodies = solid.solids()
    if len(bodies) != 1:
        raise WeldError("the round needs the edge to be on one body")
    try:
        rounded = bodies[0].fillet(r, es)
    except Exception as ex:                                                      # noqa: BLE001
        raise WeldError(f"the round of radius {r:.2f} mm does not fit along these edges ({ex or type(ex).__name__}); use a smaller width or height")
    if not rounded.solids() or rounded.volume <= 0:
        raise WeldError("the round has no volume")
    tool = bodies[0] - rounded
    if not tool.solids() or tool.volume < 1e-9:
        raise WeldError("the round takes no material")
    return [tool], "cut", {"runs": [], "phi": (lo, hi), "kind": "round", "radius": r, "arrows": [], "segments": len(es), "length": sum(e.length for e in es)}
