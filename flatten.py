"""
flatten.py - the Flat Pattern feature: lays a sheet-metal part flat.

unfold(solid, fixed_face, k) -> Unfolded      the part is a bent sheet of one thickness; the fixed face stays where it is and everything else is unrolled
                                              about the bends into the plane of that face (the flat plate hangs from that plane into the material)
How it works (all from the shape; nothing is stored about the part):
  * the fixed face is one side of the sheet.  Walking from it over the faces that meet it TANGENTLY (a flat flange meets its bend, a bend meets the next flange)
    gives that whole side of the sheet as flat faces and cylinders - the other side and the rims are never walked.
  * the thickness is found from the part (a ray from the fixed face through the material); every face of the walked side must give the same value, and the
    volume of the part must equal that of the walked side given its thickness, else the part is not a plain sheet and the faces that are wrong are marked.
  * a flat face keeps its shape (a rigid move into the plane: round holes stay round); a bend of angle a and inner radius r becomes a strip a * (r + K t) long
    (the bend allowance, K = the K-factor: where the neutral line lies, counted from the inner face), as wide as the bend, its outline unrolled with it.
  * the faces are fused into one face and pushed back into the material by the thickness.
Limits (said in the error): flat faces joined by cylinder bends only (no sharp bends, cones or free-form faces), one thickness, a sheet that does not close on
itself (a box needs a seam).  Raises FlattenError with a sentence for the status line; .marks lists the faces to show.
"""
import math
from dataclasses import dataclass, field

import numpy as np
from build123d import Shape, Vector
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_Transform
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.BRepTools import BRepTools_WireExplorer
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Line, GeomAbs_Plane
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp
try:                                                      # OCP 8 names the kernel's collections like this ...
    from OCP.collections import IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher as _AncMap
    from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as _ShapeMap
    from OCP.collections import List_TopoDS_Shape
except ImportError:                                       # ... and OCP 7 like this
    from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape as _AncMap
    from OCP.TopTools import TopTools_IndexedMapOfShape as _ShapeMap
    from OCP.TopTools import TopTools_ListOfShape as List_TopoDS_Shape
from OCP.gp import gp_Ax3, gp_Dir, gp_Lin, gp_Pnt, gp_Trsf, gp_Vec

K_DEFAULT = 0.44
TANGENT = 1e-5            # 1 - cos(angle) below which two faces count as tangent (about 0.26 degrees)


class FlattenError(Exception):
    """A part that cannot be laid flat; the text is for the status line.  marks: faces of the part to show in the view."""

    def __init__(self, msg, marks=()):
        super().__init__(msg)
        self.marks = list(marks)


@dataclass
class Bend:
    angle: float                  # radians
    r_in: float                   # inner radius, mm
    length: float                 # developed length of the bend (the bend allowance), mm
    width: float                  # along the bend line, mm
    line: tuple                   # the bend line (middle of the strip) in the flat pattern: two points (x, y, z) in space


@dataclass
class Unfolded:
    solid: object
    thickness: float
    k: float
    bends: list = field(default_factory=list)
    size: tuple = (0.0, 0.0)      # the smallest rectangle round the flat pattern: long side, short side, mm
    area: float = 0.0             # one face of the flat pattern, mm2


def _list(shapes):
    """A kernel list as a Python list."""
    out = []
    rest = List_TopoDS_Shape()
    rest.Assign(shapes)
    while not rest.IsEmpty():
        out.append(rest.First())
        rest.RemoveFirst()
    return out


def _v(p):
    """A build123d Vector or an OCP gp_Pnt / gp_Dir as an array."""
    if callable(p.X):
        return np.array([p.X(), p.Y(), p.Z()], float)
    return np.array([p.X, p.Y, p.Z], float)


def _unit(v):
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


def _fmt(x):
    return f"{round(x, 4):g}"


# ------------------------------------------------------------------------------------------- the faces and what touches what
def _kind(face):
    t = BRepAdaptor_Surface(face.wrapped).GetType()
    return "plane" if t == GeomAbs_Plane else "cyl" if t == GeomAbs_Cylinder else "other"


def _inside_point(face):
    """A point well inside a face (the middle of its largest triangle)."""
    verts, tris = face.tessellate(0.05, 0.2)
    best, bp = -1.0, None
    for i, j, k in tris:
        a, b, c = _v(verts[i]), _v(verts[j]), _v(verts[k])
        ar = float(np.linalg.norm(np.cross(b - a, c - a)))
        if ar > best:
            best, bp = ar, (a + b + c) / 3
    return bp


def _inside_points(face, n=3):
    verts, tris = face.tessellate(0.05, 0.2)
    sc = []
    for i, j, k in tris:
        a, b, c = _v(verts[i]), _v(verts[j]), _v(verts[k])
        sc.append((float(np.linalg.norm(np.cross(b - a, c - a))), (a + b + c) / 3))
    sc.sort(key=lambda s: -s[0])
    return [p for _a, p in sc[:n]]


def _clear_points(face, n=3):
    """Up to n points inside a face, farthest from its edges first: [(point, distance to the edges)]."""
    from OCP.TopoDS import TopoDS_Compound
    from OCP.BRep import BRep_Builder
    verts, tris = face.tessellate(0.05, 0.2)
    cand = []
    for i, j, k in tris:
        a, b, c = _v(verts[i]), _v(verts[j]), _v(verts[k])
        cand.append((float(np.linalg.norm(np.cross(b - a, c - a))), (a + b + c) / 3))
    cand.sort(key=lambda s: -s[0])
    comp, bld = TopoDS_Compound(), BRep_Builder()
    bld.MakeCompound(comp)
    for w in [face.outer_wire()] + list(face.inner_wires()):
        bld.Add(comp, w.wrapped)
    out = []
    for _a, p in cand[:14]:
        d = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*[float(x) for x in p])).Vertex(), comp)
        out.append((p, float(d.Value()) if d.IsDone() else 0.0))
    out.sort(key=lambda s: -s[1])
    return out[:n]


def _normal(face, p):
    n = face.normal_at(Vector(*[float(x) for x in p]))
    return _unit(_v(n))


def _wire_points(wire, defl=0.02):
    """The points of a wire in order (a closed ring, the first point not repeated)."""
    pts = []
    ex = BRepTools_WireExplorer(wire.wrapped)
    while ex.More():
        e = ex.Current()
        ad = BRepAdaptor_Curve(e)
        u0, u1 = ad.FirstParameter(), ad.LastParameter()
        if ad.GetType() == GeomAbs_Line:
            ps = [ad.Value(u0), ad.Value(u1)]
        else:
            qd = GCPnts_QuasiUniformDeflection(ad, defl, u0, u1)
            ps = [qd.Value(i) for i in range(1, qd.NbPoints() + 1)] if qd.IsDone() else [ad.Value(u0), ad.Value(u1)]
        if e.Orientation() == TopAbs_REVERSED:
            ps.reverse()
        pts.extend(_v(p) for p in ps[:-1])
        ex.Next()
    return pts


class _Sheet:
    def __init__(self, solid):
        self.solid = solid
        fm = _ShapeMap()
        TopExp.MapShapes_s(solid.wrapped, TopAbs_FACE, fm)
        self.fmap = fm
        self.faces = [Shape.cast(fm.FindKey(i)) for i in range(1, fm.Extent() + 1)]
        self.kinds = [_kind(f) for f in self.faces]
        em = _AncMap()
        TopExp.MapShapesAndAncestors_s(solid.wrapped, TopAbs_EDGE, TopAbs_FACE, em)
        shared = {}
        for k in range(1, em.Extent() + 1):
            idx = sorted({fm.FindIndex(x) - 1 for x in _list(em.FindFromIndex(k))})
            if len(idx) == 2:
                shared.setdefault((idx[0], idx[1]), []).append(Shape.cast(em.FindKey(k)))
        self.tangent = {i: {} for i in range(len(self.faces))}        # face -> {neighbour face: [shared edges]} where the two meet tangentially
        for (i, j), edges in shared.items():
            e = max(edges, key=lambda x: x.length)
            p = _v(e.center())
            if float(_normal(self.faces[i], p) @ _normal(self.faces[j], p)) > 1 - TANGENT:
                self.tangent[i][j] = edges
                self.tangent[j][i] = edges

    def index(self, face):
        i = self.fmap.FindIndex(face.wrapped) - 1
        if i < 0:
            raise FlattenError("the picked face is not a face of the part (pick it again)")
        return i


def _thickness_at(shape_int, p, n):
    """How far the material goes from point p of one side of the sheet, against the outward normal n (None when the ray finds nothing)."""
    shape_int.PerformNearest(gp_Lin(gp_Pnt(*[float(x) for x in p]), gp_Dir(*[float(-x) for x in n])), 1e-4, 1e6)
    return float(shape_int.WParameter(1)) if shape_int.NbPnt() > 0 else None


def _cyl(face):
    c = BRepAdaptor_Surface(face.wrapped).Cylinder()
    loc, ax = c.Location(), c.Axis().Direction()
    return _v(loc), _unit(np.array([ax.X(), ax.Y(), ax.Z()], float)), float(c.Radius())


def _on_cyl(face, p):
    """Point p moved onto the cylinder of a bend face (radially)."""
    c0, ax, r = _cyl(face)
    d = p - c0
    z = float(d @ ax)
    rho = d - z * ax
    return c0 + z * ax + r * _unit(rho)


# ------------------------------------------------------------------------------------------- the maps from the part into the flat
class _Map:
    """An isometry from a plane of the part into the flat: x -> o2 + ((x - o3) . a3) a2 + ((x - o3) . t3) t2."""

    def __init__(self, o3, a3, t3, o2, a2, t2):
        self.o3, self.a3, self.t3, self.o2, self.a2, self.t2 = o3, a3, t3, o2, a2, t2

    def pt(self, p):
        d = p - self.o3
        return self.o2 + (d @ self.a3) * self.a2 + (d @ self.t3) * self.t2

    def vec(self, v):
        return (v @ self.a3) * self.a2 + (v @ self.t3) * self.t2


@dataclass
class _Entry:
    """The line along which the walk enters a face: a point and direction along the bend line, the way the sheet runs on, the outward normal; and the same in the flat."""
    q3: np.ndarray
    a3: np.ndarray
    t3: np.ndarray
    n3: np.ndarray
    q2: np.ndarray
    a2: np.ndarray
    t2: np.ndarray


class _Root:
    """The flat's place in space: the plane of the fixed face."""

    def __init__(self, o, e1, e2):
        self.o, self.e1, self.e2 = o, e1, e2
        self.n = _unit(np.cross(e1, e2))

    def world(self, p2):
        return self.o + p2[0] * self.e1 + p2[1] * self.e2

    def dir(self, v2):
        return v2[0] * self.e1 + v2[1] * self.e2


def _trsf(mp, n3, root):
    """The rigid move that takes a flat face of the part to its place in the flat."""
    src = gp_Ax3(gp_Pnt(*[float(x) for x in mp.o3]), gp_Dir(*[float(x) for x in n3]), gp_Dir(*[float(x) for x in mp.a3]))
    dst = gp_Ax3(gp_Pnt(*[float(x) for x in root.world(mp.o2)]), gp_Dir(*[float(x) for x in root.n]), gp_Dir(*[float(x) for x in root.dir(mp.a2)]))
    t = gp_Trsf()
    t.SetDisplacement(src, dst)
    return t


def _poly_face(rings):
    """A flat face from rings of 3D points: the first ring is the outline (anticlockwise seen from the normal), the others holes (clockwise)."""
    def wire(pts):
        mk = BRepBuilderAPI_MakePolygon()
        for p in pts:
            mk.Add(gp_Pnt(*[float(x) for x in p]))
        mk.Close()
        return mk.Wire()
    mf = BRepBuilderAPI_MakeFace(wire(rings[0]), True)
    for r in rings[1:]:
        mf.Add(wire(r))
    if not mf.IsDone():
        raise FlattenError("cannot flatten: a bend of the sheet has an outline that cannot be unrolled")
    return mf.Face()


def _simplify(pts2, tol=1e-9):
    """Drop repeated points and points on a straight run from a ring of 2D points."""
    out = []
    for p in pts2:
        if not out or float(np.linalg.norm(p - out[-1])) > tol:
            out.append(p)
    if len(out) > 1 and float(np.linalg.norm(out[0] - out[-1])) <= tol:
        out.pop()
    changed = True
    while changed and len(out) > 3:
        changed = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            ab, bc = b - a, c - b
            if abs(float(ab[0] * bc[1] - ab[1] * bc[0])) <= tol * max(1.0, float(np.linalg.norm(ab) * np.linalg.norm(bc))):
                out.pop(i)
                changed = True
                break
    return out


def _signed_area(pts2):
    a = 0.0
    for i in range(len(pts2)):
        x0, y0 = pts2[i - 1]
        x1, y1 = pts2[i]
        a += x0 * y1 - x1 * y0
    return a / 2


def _min_rect(pts2):
    """The smallest rectangle round a set of 2D points (long side, short side)."""
    pts = sorted({(round(float(x), 9), round(float(y), 9)) for x, y in pts2})
    if len(pts) < 3:
        return (0.0, 0.0)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    hull = np.array(lo[:-1] + up[:-1], float)
    best = None
    for i in range(len(hull)):
        d = hull[(i + 1) % len(hull)] - hull[i]
        n = float(np.linalg.norm(d))
        if n < 1e-12:
            continue
        u = d / n
        w = np.array([-u[1], u[0]])
        pu, pw = hull @ u, hull @ w
        ext = (float(pu.max() - pu.min()), float(pw.max() - pw.min()))
        if best is None or ext[0] * ext[1] < best[0]:
            best = (ext[0] * ext[1], ext)
    return (max(best[1]), min(best[1])) if best else (0.0, 0.0)


# ------------------------------------------------------------------------------------------- the unfolding
def _one_bend_each(sh, found):
    """[(face, Bend)] -> [Bend]: the pieces of one bend that a hole or a notch cut apart (they meet the same two flat faces) are one bend, drawn as one line."""
    groups = {}
    for i, b in found:
        groups.setdefault(frozenset(sh.tangent[i]), []).append(b)
    out = []
    for bs in groups.values():
        if len(bs) == 1:
            out.append(bs[0])
            continue
        p0 = np.array(bs[0].line[0], float)
        u = np.array(bs[0].line[1], float) - p0
        u /= np.linalg.norm(u)
        pts = [np.array(p, float) for b in bs for p in b.line]
        along = [float((p - p0) @ u) for p in pts]
        a, z = min(along), max(along)
        out.append(Bend(bs[0].angle, bs[0].r_in, bs[0].length, z - a, (tuple(p0 + a * u), tuple(p0 + z * u))))
    return out


def unfold(solid, fixed, k=K_DEFAULT):
    """Lay the sheet-metal `solid` flat with the face `fixed` staying in place; k = the K-factor (0 .. 1).  Returns an Unfolded."""
    if not 0.0 <= k <= 1.0:
        raise FlattenError("the K-factor must be between 0 and 1 (0.33 to 0.5 for most sheet metal)")
    sh = _Sheet(solid)
    root_i = sh.index(fixed)
    if sh.kinds[root_i] != "plane":
        raise FlattenError("cannot flatten: the face that stays in place must be flat (a face of the sheet, not a bend)", [fixed])
    inter = IntCurvesFace_ShapeIntersector()
    inter.Load(solid.wrapped, 1e-6)

    # ---- the thickness, from the fixed face (the middle of what the rays through its three clearest points give)
    ts = []
    p0 = None
    for p, _d in _clear_points(sh.faces[root_i]):
        n0 = _normal(sh.faces[root_i], p)
        t = _thickness_at(inter, p, n0)
        if t is not None:
            ts.append(t)
        if p0 is None:
            p0 = p                                               # (the clearest point is the origin of the flat's frame)
    if not ts or sorted(ts)[len(ts) // 2] < 1e-6:
        raise FlattenError("cannot flatten: the picked face is not a face of a sheet (no material under it)", [fixed])
    t0 = sorted(ts)[len(ts) // 2]

    # ---- walk the side of the sheet that holds the fixed face
    parent = {root_i: None}
    order = [root_i]
    links = set()                                                 # pairs of faces that meet tangentially but are not parent and child (a bend cut in two by a hole, or a closed sheet)
    for i in order:
        for j, edges in sh.tangent[i].items():
            if j == parent[i] or parent.get(j) == i:
                continue
            if sh.kinds[j] == "other":
                raise FlattenError("cannot flatten: the sheet has a curved face that is not a plain bend (a cone, a sphere or a free-form face)", [sh.faces[j]])
            if j in parent:
                links.add((min(i, j), max(i, j)))
                continue
            parent[j] = i
            order.append(j)
    side = set(order)

    # ---- one thickness everywhere (a ray that leaves through the lean wall of a cut near the edge of a face is shorter: only points clear of the edges count as too thin)
    bad, found = [], [t0]
    tol = 1e-4 * t0 + 1e-6
    for i in order:
        for p, clear in _clear_points(sh.faces[i]):
            if sh.kinds[i] == "cyl":
                p = _on_cyl(sh.faces[i], p)
            t = _thickness_at(inter, p, _normal(sh.faces[i], p))
            if t is None or abs(t - t0) <= tol or (t < t0 and clear < 1.5 * t0):
                continue
            bad.append(sh.faces[i])
            if all(abs(t - x) > tol for x in found):
                found.append(t)
            break
    if bad:
        vals = sorted(found)
        txt = " and ".join([", ".join(_fmt(v) for v in vals[:-1]), _fmt(vals[-1])]) if len(vals) > 2 else " and ".join(_fmt(v) for v in vals)
        raise FlattenError(f"cannot flatten: the sheet is not the same thickness everywhere ({txt} mm found; the faces are marked in the view)", bad)

    # ---- the walked side must be the whole sheet: every other face is the far side or a rim, no farther from the walked side than the thickness
    odd = _unexplained(sh, side, t0)
    if odd:
        raise FlattenError("cannot flatten: part of the solid is not a plain sheet (a boss, a rib, a sharp fold or a thicker region); the faces that are not are marked in the view", odd)

    # ---- the plane of the fixed face is where the flat lies
    fx = sh.faces[root_i]
    e1 = None
    lines = [e for e in fx.outer_wire().edges() if BRepAdaptor_Curve(e.wrapped).GetType() == GeomAbs_Line]
    if lines:                                                    # the flat's x axis runs along the longest straight edge of the fixed face
        e = max(lines, key=lambda x: x.length)
        e1 = _unit(_v(e @ 1) - _v(e @ 0))
        e1 = _unit(e1 - float(e1 @ n0) * n0)
    if e1 is None or float(np.linalg.norm(e1)) < 0.5:
        e1 = _unit(np.cross(n0, [1.0, 0.0, 0.0] if abs(n0[0]) < 0.9 else [0.0, 1.0, 0.0]))
    e2 = np.cross(n0, e1)
    root = _Root(p0, e1, e2)
    maps, ents, info = {}, {}, {}
    maps[root_i] = _Map(p0, e1, e2, np.zeros(2), np.array([1.0, 0.0]), np.array([0.0, 1.0]))
    n_of = {root_i: n0}

    def exit_of_plane(i, j):
        """The line along which the walk leaves the flat face i towards its neighbour j."""
        mp = maps[i]
        e = max(sh.tangent[i][j], key=lambda x: x.length)
        s, en = _v(e @ 0), _v(e @ 1)
        a = _unit(en - s)
        q = (s + en) / 2
        t = _unit(np.cross(n_of[i], a))
        if float((_v(sh.faces[j].center()) - q) @ t) < 0:
            t = -t
        return _Entry(q, a, t, n_of[i], mp.pt(q), _unit(mp.vec(a)), _unit(mp.vec(t)))

    flats, bends = [], []
    cyl_data = {}                                                 # bend face -> (entry, exit, angle)
    for i in order:
        kind = sh.kinds[i]
        if i != root_i:
            ent = ents[i]
        if kind == "plane":
            if i != root_i:
                maps[i] = _Map(ent.q3, ent.a3, ent.t3, ent.q2, ent.a2, ent.t2)
                n_of[i] = ent.n3
            flats.append(i)
            for j in sh.tangent[i]:
                if parent.get(j) == i:
                    ents[j] = exit_of_plane(i, j)
        else:
            f = sh.faces[i]
            c0, ax, r = _cyl(f)
            if abs(float(ent.a3 @ ax)) < 1 - 1e-6:
                raise FlattenError("cannot flatten: a bend is not tangent along a straight line to the flat face before it", [f])
            q = ent.q3
            rho1 = (q - c0) - float((q - c0) @ ax) * ax
            if abs(float(np.linalg.norm(rho1)) - r) > 1e-5 * max(1.0, r):
                raise FlattenError("cannot flatten: a bend does not meet its flat face along a tangent line", [f])
            rho1 = rho1 / r
            sig = 1.0 if float(ent.n3 @ rho1) > 0 else -1.0
            if abs(float(ent.n3 @ rho1)) < 1 - 1e-6 or abs(float(ent.t3 @ rho1)) > 1e-5:
                raise FlattenError("cannot flatten: a bend does not meet its flat face along a tangent line", [f])
            r_in = r - t0 if sig > 0 else r
            if r_in < -1e-6:
                raise FlattenError(f"cannot flatten: a bend has a radius ({_fmt(r)} mm) smaller than the thickness ({_fmt(t0)} mm)", [f])
            r_in = max(r_in, 0.0)
            rings = []
            phis = []
            for w in [f.outer_wire()] + list(f.inner_wires()):
                pts = _wire_points(w)
                ring = []
                for p in pts:
                    d = p - c0
                    rho = d - float(d @ ax) * ax
                    rho = rho / max(float(np.linalg.norm(rho)), 1e-12)
                    ph = math.atan2(float(rho @ ent.t3), float(rho @ rho1))
                    if ph < -0.2:
                        ph += 2 * math.pi
                    ring.append((ph, float((p - q) @ ent.a3)))
                    phis.append(ph)
                rings.append(ring)
            theta = max(phis)
            if min(phis) < -1e-3 or theta < 1e-6:
                raise FlattenError("cannot flatten: a bend does not start at the tangent line it meets its flat face on", [f])
            ba = theta * (r_in + k * t0)
            dev = []
            for ring in rings:
                dev.append([ent.q2 + (ph / theta) * ba * ent.t2 + z * ent.a2 for ph, z in ring])
            zs = [z for ring in rings for _ph, z in ring]
            mid = ent.q2 + 0.5 * ba * ent.t2
            bends.append((i, Bend(theta, r_in, ba, max(zs) - min(zs),
                                  (tuple(root.world(mid + min(zs) * ent.a2) + 0.02 * root.n), tuple(root.world(mid + max(zs) * ent.a2) + 0.02 * root.n)))))
            info[i] = dev
            rho2 = rho1 * math.cos(theta) + ent.t3 * math.sin(theta)
            t_exit = -rho1 * math.sin(theta) + ent.t3 * math.cos(theta)
            q_exit = q + r * (rho2 - rho1)
            ex = _Entry(q_exit, ent.a3, t_exit, sig * rho2, ent.q2 + ba * ent.t2, ent.a2, ent.t2)
            cyl_data[i] = (ent, ex, theta, r_in, rho1, r, c0, ax)
            for j in sh.tangent[i]:
                if parent.get(j) == i:
                    ents[j] = ex

    # ---- faces that meet tangentially but were reached another way round must land in the same place (else the sheet closes on itself)
    def entry_toward(i, j):
        if sh.kinds[i] == "plane":
            return exit_of_plane(i, j)
        ent, ex, theta, _r_in, rho1, r, c0, ax = cyl_data[i]
        e = max(sh.tangent[i][j], key=lambda x: x.length)
        d = _v(e.center()) - c0
        rho = d - float(d @ ax) * ax
        ph = math.atan2(float(rho @ ent.t3), float(rho @ rho1))
        if ph < -0.2:
            ph += 2 * math.pi
        if ph < theta / 2:
            if sh.kinds[j] != "plane":
                raise FlattenError("cannot flatten: two bends meet on the side a bend was entered from", [sh.faces[i], sh.faces[j]])
            return ent
        return ex

    def image(j, ent):
        f = sh.faces[j]
        p = _inside_point(f)
        if sh.kinds[j] == "plane":
            return _Map(ent.q3, ent.a3, ent.t3, ent.q2, ent.a2, ent.t2).pt(p), p
        c0_, ax_, r_ = _cyl(f)
        p = _on_cyl(f, p)
        rho_ = p - c0_ - float((p - c0_) @ ax_) * ax_
        rho_ = rho_ / r_
        rho1_ = (ent.q3 - c0_) - float((ent.q3 - c0_) @ ax_) * ax_
        rho1_ = rho1_ / r_
        sg = 1.0 if float(ent.n3 @ rho1_) > 0 else -1.0
        ph = math.atan2(float(rho_ @ ent.t3), float(rho_ @ rho1_))
        if ph < -0.2:
            ph += 2 * math.pi
        return ent.q2 + ph * ((r_ - t0 if sg > 0 else r_) + k * t0) * ent.t2 + float((p - ent.q3) @ ent.a3) * ent.a2, p

    for a, b in sorted(links):
        for i, j in ((a, b), (b, a)):
            here, p = image(j, entry_toward(i, j))
            there = maps[j].pt(p) if sh.kinds[j] == "plane" else image(j, ents[j])[0]
            if float(np.linalg.norm(here - there)) > 1e-4 * max(1.0, t0):
                raise FlattenError("cannot flatten: the sheet closes on itself (like a box or a tube); open a seam first", [sh.faces[i], sh.faces[j]])

    # ---- the faces in the flat, fused into one
    faces = []
    for i in flats:
        mp = maps[i]
        tr = BRepBuilderAPI_Transform(sh.faces[i].wrapped, _trsf(mp, n_of[i], root), True)
        faces.append(tr.Shape())
    for i, dev in info.items():
        rings = []
        for n, ring in enumerate(dev):
            ring = _simplify(ring)
            if len(ring) < 3:
                raise FlattenError("cannot flatten: a bend of the sheet has an outline that cannot be unrolled", [sh.faces[i]])
            if (_signed_area(ring) > 0) != (n == 0):
                ring = ring[::-1]
            rings.append([root.world(p) for p in ring])
        faces.append(_poly_face(rings))
    face = _fuse(faces)
    if len(Shape.cast(face).faces()) != 1:
        raise FlattenError("cannot flatten: the flat faces and the bends do not join into one piece")
    flat_face = Shape.cast(face).faces()[0]
    nrm = _normal(flat_face, _inside_point(flat_face))
    if float(nrm @ root.n) < 0:
        flat_face = Shape.cast(flat_face.wrapped.Reversed())
    prism = BRepPrimAPI_MakePrism(flat_face.wrapped, gp_Vec(*[float(x) for x in -root.n * t0]))
    prism.Build()
    flat = Shape.cast(prism.Shape())
    flat = flat.solids()[0] if len(flat.solids()) == 1 else flat
    if not flat.is_valid:
        raise FlattenError("cannot flatten: the flat pattern could not be built from this sheet")
    ring = [np.array([float((p - root.o) @ root.e1), float((p - root.o) @ root.e2)]) for p in _wire_points(flat_face.outer_wire(), 0.01)]
    return Unfolded(flat, t0, k, _one_bend_each(sh, bends), _min_rect(ring), float(flat_face.area))


def _fuse(faces):
    if len(faces) == 1:
        return faces[0]
    op = BRepAlgoAPI_Fuse()
    a, b = List_TopoDS_Shape(), List_TopoDS_Shape()
    a.Append(faces[0])
    for f in faces[1:]:
        b.Append(f)
    op.SetArguments(a)
    op.SetTools(b)
    op.SetFuzzyValue(1e-6)
    op.Build()
    if not op.IsDone():
        raise FlattenError("cannot flatten: the flat faces and the bends could not be joined")
    u = ShapeUpgrade_UnifySameDomain(op.Shape(), True, True, True)
    u.Build()
    return u.Shape()


def _unexplained(sh, side, t0):
    """The faces that are neither the walked side nor its far side nor a rim: those that go farther from the walked side than the thickness allows (1.5 times, for the lean of a cut that is not square to the sheet)."""
    try:
        from OCP.TopoDS import TopoDS_Compound
        from OCP.BRep import BRep_Builder
        comp, bld = TopoDS_Compound(), BRep_Builder()
        bld.MakeCompound(comp)
        for i in side:
            bld.Add(comp, sh.faces[i].wrapped)
        out = []
        others = [i for i in range(len(sh.faces)) if i not in side]
        if len(others) > 400:
            return []
        for i in others:
            f = sh.faces[i]
            pts = [_v(v.center()) for v in f.vertices()] + _inside_points(f, 1)
            far = False
            for p in pts:
                d = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*[float(x) for x in p])).Vertex(), comp)
                if d.IsDone() and d.Value() > 1.5 * t0 + 0.01:
                    far = True
                    break
            if far:
                out.append(f)
        return out
    except Exception:
        return []
