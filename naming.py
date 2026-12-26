"""
naming.py - permanent names for the faces, edges and points of a part, and the one door through which a reference to one of them is made or found.

WHY.  A mate (or a sketch on a face, an "up to a face" extrude, a fillet's edge list ...) has to point at a face, edge or point of a part so that the pointer
survives every parametric edit of that part.  Pointing by POSITION ("the face whose centre was at x, y, z") breaks as soon as the part is resized.  So every
face gets a NAME made only of permanent things (see names_of), derived while the part is rebuilt:

    F3/side/ln7        the side face that the sketch line 7 of feature F3 made          (feature id + role + permanent sketch entity id)
    F3/cap1            the far end of the extrude F3
    F8/round/<edge>    the face a fillet F8 made on the edge <edge>
    F9/copy2/F3/cap1   the same face on the 2nd copy of a pattern F9
    A+B                an edge: the two faces it joins      A+B+C   a point: the faces around it

A face that is merged with another one (two coplanar faces joined into one) has several names (aliases); a face that is split in two gets "#k" after
its name.  The kernel (OpenCascade) says which face became which in every Boolean, fillet and clean-up (build123d keeps it as `shape._history`), and
that is all the names are built from.  Nothing here uses a position except tier 2 below.

THREE TIERS of finding what a reference points at (resolve):
    1  the name (any of the names the reference keeps)
    2  the shape: same kind, same direction, nearest to where it was last seen, accepted only when clearly the best (the position is kept up to date by
       reanchor, so small edits never add up)
    3  lost / ambiguous: said, with the reason and the candidates.  Never a guess.

A reference is a plain dict (so every file that stores one keeps working):  the OLD fields (face: "c" centre, "g" type, "n" normal; edge: "m" middle, "g",
"d"; point: "p") and the NEW ones: "v": 1, "name": [names], "dir": [x, y, z] (the direction when it was made: an axis or a line that the kernel turns round
is turned back).  An older program ignores the new fields; a reference with no "name" (every file made before this) is found by tier 2 and gets its names
the first time it is re-anchored.

This module is the only one that turns such a reference into geometry or makes one (tests: test_naming_ban.py).
"""
import re

import numpy as np
from build123d import Edge, Face, Shape, Vertex
try:                                                      # OCP 8 names the kernel's collections like this ...
    from OCP.collections import IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher as _AncMap
    from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as _ShapeMap
    from OCP.collections import List_TopoDS_Shape
except ImportError:                                       # ... and OCP 7 like this
    from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape as _AncMap
    from OCP.TopTools import TopTools_IndexedMapOfShape as _ShapeMap
    from OCP.TopTools import TopTools_ListOfShape as List_TopoDS_Shape
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
from OCP.TopExp import TopExp

VERSION = 1
TOL_FACE, TOL_EDGE, TOL_POINT = 2.0, 2.0, 1.0            # mm: tier 2 takes the nearest thing within this of where the reference last saw it, without further questions


# =================================================================================================================== the container of names
class Names:
    """The names of the faces of one shape: {Face: (name, ...)}, the first name of a face is its primary one.  Attached to the shape (attach) and carried through
    every operation of the part (see after_op)."""
    __slots__ = ("m", "_inv", "_ix", "_cf", "_fid")

    def __init__(self, m=None):
        self.m = m if m is not None else {}
        self._inv = None
        self._ix = {}
        self._cf = None
        self._fid = None

    def __deepcopy__(self, memo):                        # a deep copy of a shape has new faces: the names of the old ones mean nothing there
        return Names()

    def __len__(self):
        return len(self.m)

    def of(self, face):
        return self.m.get(face, ())

    def primary(self, face):
        n = self.m.get(face)
        return n[0] if n else None

    def inverse(self):
        """{name: [faces that carry it]}"""
        if self._inv is None:
            inv = {}
            for f, ns in self.m.items():
                for n in ns:
                    inv.setdefault(n, []).append(f)
            self._inv = inv
        return self._inv

    def put(self, face, names):
        self.m[face] = tuple(names)
        self._inv = None
        self._ix = {}
        self._cf = None
        self._fid = None


def attach(shape, names):
    """Make `names` the names of the faces of `shape`; -> shape."""
    if shape is not None and names is not None:
        try:
            shape._names = names
        except Exception:                                # noqa: BLE001  (an object that takes no attribute: it simply has no names)
            pass
    return shape


def names_of(shape):
    return getattr(shape, "_names", None) if shape is not None else None


def carry(src, dst):
    """dst (a part of src, or src taken out of its wrapper) has the names of src."""
    n = names_of(src)
    if n is not None and dst is not None and names_of(dst) is None:
        attach(dst, n)
    return dst


def has_names(shape):
    n = names_of(shape)
    return n is not None and len(n) > 0


# =================================================================================================================== kernel helpers
def _list(shapes):
    """A kernel list as a Python list (popping from the front is far faster than iterating the Python protocol)."""
    out = []
    rest = List_TopoDS_Shape()
    rest.Assign(shapes)
    while not rest.IsEmpty():
        out.append(rest.First())
        rest.RemoveFirst()
    return out


def faces_of(shape):
    return list(shape.faces()) if shape is not None else []


def _ancestors(shape, child, parent):
    """{child shape: [parent shapes]} for every child (edge or vertex) of `shape`, as build123d objects (one object for each parent, however often it comes up)."""
    m = _AncMap()
    TopExp.MapShapesAndAncestors_s(shape.wrapped, child, parent, m)
    pmap = _ShapeMap()
    TopExp.MapShapes_s(shape.wrapped, parent, pmap)
    made = {}
    out = {}
    for i in range(1, m.Extent() + 1):
        k = Shape.cast(m.FindKey(i))
        ps = []
        for x in _list(m.FindFromIndex(i)):
            j = pmap.FindIndex(x)
            p = made.get(j)
            if p is None:
                p = made[j] = Shape.cast(x)
            ps.append(p)
        out[k] = ps
    return out


def edge_faces(shape):
    return _ancestors(shape, TopAbs_EDGE, TopAbs_FACE)


def vertex_faces(shape):
    return _ancestors(shape, TopAbs_VERTEX, TopAbs_FACE)


def face_neighbours(shape):
    """{Face: {neighbouring Face}} (faces that share an edge)."""
    fmap = _ShapeMap()
    TopExp.MapShapes_s(shape.wrapped, TopAbs_FACE, fmap)
    m = _AncMap()
    TopExp.MapShapesAndAncestors_s(shape.wrapped, TopAbs_EDGE, TopAbs_FACE, m)
    adj = {}
    for i in range(1, m.Extent() + 1):
        idx = sorted({fmap.FindIndex(x) for x in _list(m.FindFromIndex(i))})
        if len(idx) > 1:
            for a in idx:
                adj.setdefault(a, set()).update(b for b in idx if b != a)
    made = {}

    def face(j):
        f = made.get(j)
        if f is None:
            f = made[j] = Shape.cast(fmap.FindKey(j))
        return f

    return {face(a): {face(b) for b in bs} for a, bs in adj.items()}


def _unit(v):
    v = np.asarray(v, float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-300 else v


def _v(p):
    return np.array([p.X, p.Y, p.Z], float)


def _merge(*lists):
    out, seen = [], set()
    for ls in lists:
        for n in ls:
            if n not in seen:
                seen.add(n)
                out.append(n)
    return out


# =================================================================================================================== names after an operation
_SKIP_ASKING = True                                       # (a switch for the tests: False asks the record about every face, as before)


def _kids(h, f):
    """What the operation's record `h` says about the face `f` of an operand: None = untouched, [] = removed, else the faces it became."""
    if h is None:
        return None
    try:
        kids = [Shape.cast(s) for s in list(h.modified(f.wrapped)) + list(h.generated(f.wrapped))]
        kids = [k for k in kids if isinstance(k, Face)]
        if kids:
            return kids
        return [] if h.is_removed(f.wrapped) else None
    except Exception:                                    # noqa: BLE001  (a record that cannot answer: take the face as untouched)
        return None


def after_op(result, operands, fid, history=None):
    """Names for the faces of `result`, made from the `operands` (shapes with names) by one operation that kept a history (a Boolean, a clean-up, a fillet).
    A face that came out of one face keeps its names; one made of several (merged) has all of them, the oldest operand first; one of several that a face
    was split into gets "#k" behind each name (k ranks the pieces by the names of the faces next to each: no position).  A face with no parent is named
    from the faces it looks like (inherit) and, failing that, gets a weak name.  -> Names (also attached to `result`)."""
    h = history if history is not None else getattr(result, "_history", None)
    rf = faces_of(result)
    present = set(rf)
    got = {}                                              # Face -> [names]
    splits = []                                           # (parent names, [kids])
    for op in operands:
        nm = names_of(op)
        if nm is None:
            continue
        for f, ns in nm.m.items():
            if _SKIP_ASKING and f in present:                 # the very same face is in the result: nothing was done to it (a face that is cut or split comes out as a new one)
                got[f] = _merge(got.get(f, []), ns)
                continue
            kids = _kids(h, f)
            if kids is None:
                if f in present:
                    got[f] = _merge(got.get(f, []), ns)
                continue
            kids = [k for k in kids if k in present]
            if len(kids) == 1:
                got[kids[0]] = _merge(got.get(kids[0], []), ns)
            elif len(kids) > 1:
                splits.append((ns, kids))
    if splits:
        nb = face_neighbours(result)
        base = {f: (ns[0] if ns else None) for f, ns in got.items()}
        for ns, kids in splits:
            group = set(kids)
            key = {}
            for k in kids:
                key[k] = tuple(sorted({base.get(x) or "?" for x in nb.get(k, set()) if x not in group}))
            order = sorted(set(key.values()))
            for k in kids:
                got[k] = _merge(got.get(k, []), [f"{n}#{order.index(key[k])}" for n in ns])
    nm = Names(got)
    inherit(result, [names_of(o) for o in operands], nm, rf)
    attach(result, nm)
    return nm


def after_round(result, operand, fid, edges, tag="round"):
    """after_op for a fillet or chamfer of `edges` (edges of `operand`): the faces it keeps keep their names; the new blend face of an edge is named
    <fid>/round/<name of the edge>, the corner patch at a point <fid>/corner/<name of the point>."""
    nm = after_op(result, [operand], fid)
    h = getattr(result, "_history", None)
    if h is None:
        return nm
    present = set(faces_of(result))
    seen_v = {}
    for e in edges:
        try:
            names = edge_names(operand, e)
            kids = [Shape.cast(x) for x in h.generated(e.wrapped)]
        except Exception:                                # noqa: BLE001
            continue
        kids = [k for k in kids if isinstance(k, Face) and k in present]
        if names:
            for k in kids:
                if not nm.m.get(k):
                    nm.put(k, [f"{fid}/{tag}/{n}" for n in names[:3]])
        try:
            for v in e.vertices():
                seen_v[Shape.cast(v.wrapped)] = v
        except Exception:                                # noqa: BLE001
            pass
    for v in seen_v.values():
        try:
            names = vertex_names(operand, v)
            kids = [Shape.cast(x) for x in h.generated(v.wrapped)]
        except Exception:                                # noqa: BLE001
            continue
        kids = [k for k in kids if isinstance(k, Face) and k in present and not nm.m.get(k)]
        if names:
            for k in kids:
                nm.put(k, [f"{fid}/corner/{names[0]}"])
    return nm


def fill_weak(result, nm, fid):
    """Every face that still has no name gets a weak one, F5/~n (n by a shape key, not a position in a list)."""
    miss = [f for f in faces_of(result) if not nm.m.get(f)]
    if not miss:
        return nm
    miss.sort(key=_shape_key)
    for i, f in enumerate(miss):
        nm.put(f, [f"{fid}/~{i}"])
    return nm


def _shape_key(f):
    c = f.center()
    return (f.geom_type.name, round(float(f.area), 3), round(c.X, 3), round(c.Y, 3), round(c.Z, 3))


def _surface_same(a, b):
    """True when two faces lie on the same surface (same kind of surface, the same place)."""
    ga, gb = a.geom_type.name, b.geom_type.name
    if ga != gb:
        return False
    if ga == "PLANE":
        na, nb = _unit(_v(a.normal_at())), _unit(_v(b.normal_at()))
        if abs(float(na @ nb)) < 1 - 1e-9:
            return False
        return abs(float((_v(a.center()) - _v(b.center())) @ na)) < 1e-6
    if ga in ("CYLINDER", "CONE", "SPHERE", "TORUS"):
        da, db = _surface_data(a), _surface_data(b)
        return da is not None and db is not None and len(da) == len(db) and np.allclose(da, db, atol=1e-6)
    return False


def _surface_data(f):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    s = BRepAdaptor_Surface(f.wrapped)
    g = f.geom_type.name
    try:
        if g == "CYLINDER":
            c = s.Cylinder()
            a = c.Axis()
            d = _unit([a.Direction().X(), a.Direction().Y(), a.Direction().Z()])
            if d[np.argmax(np.abs(d))] < 0:
                d = -d
            p = np.array([a.Location().X(), a.Location().Y(), a.Location().Z()])
            p = p - d * float(p @ d)
            return np.concatenate([d, p, [c.Radius()]])
        if g == "SPHERE":
            c = s.Sphere().Location()
            return np.array([c.X(), c.Y(), c.Z(), s.Sphere().Radius()])
        if g == "CONE":
            c = s.Cone()
            a = c.Axis()
            d = _unit([a.Direction().X(), a.Direction().Y(), a.Direction().Z()])
            return np.array([d[0], d[1], d[2], a.Location().X(), a.Location().Y(), a.Location().Z(), c.RefRadius(), c.SemiAngle()])
        if g == "TORUS":
            c = s.Torus()
            a = c.Axis()
            return np.array([a.Direction().X(), a.Direction().Y(), a.Direction().Z(), a.Location().X(), a.Location().Y(), a.Location().Z(), c.MajorRadius(), c.MinorRadius()])
    except Exception:                                    # noqa: BLE001
        return None
    return None


def _inside(face, p, tol=1e-6):
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN, TopAbs_ON
    try:
        c = BRepClass_FaceClassifier(face.wrapped, gp_Pnt(*[float(x) for x in p]), tol)
        return c.State() in (TopAbs_IN, TopAbs_ON)
    except Exception:                                    # noqa: BLE001
        return False


def _sample(face):
    """A few points that lie on the face (to ask which other face contains it)."""
    pts = []
    try:
        for (u, v) in ((0.5, 0.5), (0.3, 0.3), (0.7, 0.7), (0.3, 0.7), (0.7, 0.3), (0.5, 0.2), (0.5, 0.8), (0.2, 0.5), (0.8, 0.5)):
            p = face.position_at(u, v)
            q = _v(p)
            if _inside(face, q):
                pts.append(q)
                if len(pts) >= 3:
                    break
    except Exception:                                    # noqa: BLE001
        pass
    return pts


def inherit(result, parent_names, nm, rf=None):
    """Fill the faces of `result` that have no name yet from the faces of the operands they are the same as (an operation that kept no history for them):
    the same surface and, for a face that was only trimmed, the operand's face that contains it.  Faces with no match stay without a name."""
    rf = rf if rf is not None else faces_of(result)
    miss = [f for f in rf if not nm.m.get(f)]
    if not miss:
        return
    pf = [(f, ns) for pn in parent_names if pn is not None for f, ns in pn.m.items()]
    if not pf:
        return
    for f in miss:
        samp = None
        hit = []
        for g, ns in pf:
            if not _surface_same(f, g):
                continue
            if samp is None:
                samp = _sample(f)
            if samp and _inside(g, samp[0]):
                hit.append(ns)
        if len(hit) >= 1:
            nm.put(f, _merge(*hit))


def finish(result, operands, fid):
    """The names of `result` after a feature has made it: from the operands' names where the shape can be traced, weak names for the rest."""
    nm = names_of(result)
    if nm is None:
        nm = Names()
        inherit(result, [names_of(o) for o in operands], nm)
        attach(result, nm)
    return fill_weak(result, nm, fid)


def union(shapes, result):
    """The names of a compound that is made of `shapes` (their faces are untouched) -> attached to `result`."""
    m = {}
    for s in shapes:
        n = names_of(s)
        if n is not None:
            m.update(n.m)
    attach(result, Names(m))
    return result


def moved(src, dst, prefix):
    """The names of `dst` (a moved or mirrored copy of `src`, same faces in the same order) are those of `src` with `prefix` in front: F9/copy2/F3/cap1."""
    n = names_of(src)
    if n is None:
        return dst
    a, b = faces_of(src), faces_of(dst)
    if len(a) != len(b):
        return dst
    m = {}
    for x, y in zip(a, b):
        if x.geom_type.name != y.geom_type.name or abs(float(x.area) - float(y.area)) > 1e-6 * max(1.0, float(x.area)):
            return dst
        ns = n.m.get(x)
        if ns:
            m[y] = tuple(f"{prefix}/{s}" for s in ns)
    attach(dst, Names(m))
    return dst


def prefixed(src, dst, prefix):
    """Like moved, for a shape whose faces are the same in the same order but placed elsewhere (a part placed in an assembly)."""
    return moved(src, dst, prefix)


# =================================================================================================================== names of edges and points
def _alias_combos(parts, limit=6):
    """All the ways of picking one name from each list in `parts` (the first of each first), at most `limit`."""
    out = [[]]
    for ns in parts:
        nxt = []
        for base in out:
            for n in ns[:3]:
                nxt.append(base + [n])
                if len(nxt) >= limit:
                    break
            if len(nxt) >= limit:
                break
        out = nxt
    return out


class _Index:
    """The names of all the edges and points of one shape (derived from the names of its faces; cached on the Names)."""

    def __init__(self, shape, nm):
        self.edge_names, self.vertex_names = {}, {}
        self.edge_inv, self.vertex_inv = {}, {}
        self.amb_edges, self.amb_vertices = set(), set()
        ef = edge_faces(shape)
        vf = vertex_faces(shape)

        def prim(f):
            return nm.primary(f) or "?"

        # edges: "A+B" (the primary names of the faces it joins, sorted) + "#k" when several edges join the same faces (ranked by what is at their ends)
        vkey = {v: tuple(sorted({prim(f) for f in fs})) for v, fs in vf.items()}
        ends = {}
        for e in ef:
            try:
                ends[e] = tuple(sorted(vkey.get(Shape.cast(v.wrapped), ()) for v in e.vertices()))
            except Exception:                            # noqa: BLE001
                ends[e] = ()
        groups = {}
        for e, fs in ef.items():
            groups.setdefault("+".join(sorted(prim(f) for f in fs)), []).append(e)
        for base, es in groups.items():
            keys = sorted(set(ends[e] for e in es))
            for e in es:
                k = keys.index(ends[e])
                tail = f"#{k}" if len(keys) > 1 else ""
                if sum(1 for x in es if ends[x] == ends[e]) > 1:
                    self.amb_edges.add(e)
                names = [base + tail]
                if len(keys) == 1 or True:
                    for combo in _alias_combos([list(nm.of(f)) or ["?"] for f in ef[e]])[1:]:
                        names.append("+".join(sorted(combo)) + tail)
                self.edge_names[e] = names
                for n in names:
                    self.edge_inv.setdefault(n, []).append(e)
        # points: the primary names of every face around it, sorted
        gv = {}
        for v, fs in vf.items():
            gv.setdefault("+".join(sorted({prim(f) for f in fs})), []).append(v)
        for base, vs in gv.items():
            for i, v in enumerate(vs):
                tail = f"#{i}" if len(vs) > 1 else ""
                if len(vs) > 1:
                    self.amb_vertices.add(v)
                names = [base + tail]
                # a face that has two names (two faces that became one) lets the point be said in more than one way: it is found again if either one is the one it was made with
                around = {}
                for f in vf[v]:
                    around.setdefault(prim(f), f)
                if any(len(nm.of(f)) > 1 for f in around.values()):
                    for combo in _alias_combos([list(nm.of(f)) or ["?"] for f in around.values()], 16)[1:]:
                        if len(set(combo)) == len(combo):
                            n = "+".join(sorted(combo)) + tail
                            if n not in names:
                                names.append(n)
                self.vertex_names[v] = names[:6]
                for n in names:
                    self.vertex_inv.setdefault(n, []).append(v)


def _canon_face(shape, nm, face):
    """The face as `shape` itself lists it.  The faces kept in the Names are the first objects seen for each face, which can face the other way (the kernel turns the faces of a cutting tool inside
    out): the same face, but its normal points the wrong way.  Whatever resolve hands out must be the one the shape lists."""
    key = hash(shape.wrapped)
    cf = nm._cf
    if cf is None or cf[0] != key:
        cf = (key, {f: f for f in shape.faces()})
        nm._cf = cf
    return cf[1].get(face, face)


def _index(shape, nm):
    key = hash(shape.wrapped)
    ix = nm._ix.get(key)
    if ix is None:
        ix = _Index(shape, nm)
        nm._ix = {key: ix}
    return ix


def edge_names(shape, edge):
    nm = names_of(shape)
    if nm is None or not len(nm):
        return []
    return list(_index(shape, nm).edge_names.get(edge, []))


def vertex_names(shape, vertex):
    nm = names_of(shape)
    if nm is None or not len(nm):
        return []
    return list(_index(shape, nm).vertex_names.get(vertex, []))


def face_names(shape, face):
    nm = names_of(shape)
    return list(nm.of(face)) if nm is not None else []


# =================================================================================================================== references
def _face_dir(face):
    """The direction a flat or cylindrical face is remembered by (the outward normal / the axis), None for the others."""
    g = face.geom_type.name
    try:
        if g == "PLANE":
            return [float(x) for x in _unit(_v(face.normal_at()))]
        if g == "CYLINDER":
            d = _surface_data_dir(face)
            return None if d is None else [float(x) for x in d]
    except Exception:                                    # noqa: BLE001
        return None
    return None


def _surface_data_dir(face):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    a = BRepAdaptor_Surface(face.wrapped).Cylinder().Axis().Direction()
    return _unit([a.X(), a.Y(), a.Z()])


def _edge_dir(edge):
    g = edge.geom_type.name
    try:
        if g == "LINE":
            return [float(x) for x in _unit(_v(edge.tangent_at(0.5)))]
        if g == "CIRCLE":
            return [float(x) for x in _unit(_v(edge.normal()))]
    except Exception:                                    # noqa: BLE001
        return None
    return None


def face_ref(shape, face):
    """A reference to `face` of `shape`: the old fields (c, g, n) and the new ones (v, name, dir, a)."""
    c = face.center()
    g = face.geom_type.name
    ref = {"c": [c.X, c.Y, c.Z], "g": g, "n": [float(x) for x in _unit(_v(face.normal_at(c)))] if g == "PLANE" else None}
    _stamp(ref, shape, face_names(shape, face), _face_dir(face))
    ref["a"] = float(face.area)
    return ref


def edge_ref(shape, edge):
    m = edge.position_at(0.5)
    t = edge.tangent_at(0.5)
    ref = {"m": [m.X, m.Y, m.Z], "g": edge.geom_type.name, "d": [t.X, t.Y, t.Z]}
    _stamp(ref, shape, edge_names(shape, edge), _edge_dir(edge))
    ref["l"] = float(edge.length)
    return ref


def vertex_ref(shape, vertex):
    p = vertex.center()
    ref = {"p": [p.X, p.Y, p.Z]}
    _stamp(ref, shape, vertex_names(shape, vertex), None)
    return ref


def _stamp(ref, shape, names, direction):
    if names:
        ref["v"] = VERSION
        ref["name"] = list(names)
    if direction is not None:
        ref["dir"] = direction


def _close(a, b, tol=1e-7):
    try:
        return bool(np.allclose(np.asarray(a, float), np.asarray(b, float), atol=tol, rtol=0.0))
    except (TypeError, ValueError):
        return a == b


def reanchor(ref, shape, element):
    """After a rebuild that found `element` for `ref`: bring the old fields up to date (tier 2 starts from where the thing is now), add names it has gained,
    never change the primary name.  -> True when anything changed."""
    new = None
    if isinstance(element, Face):
        new = face_ref(shape, element)
    elif isinstance(element, Edge):
        new = edge_ref(shape, element)
    elif isinstance(element, Vertex):
        new = vertex_ref(shape, element)
    if new is None:
        return False
    before = dict(ref)
    for k, v in new.items():
        if k == "name":
            old = list(ref.get("name") or [])
            ref["name"] = _merge(old, v)
        elif k == "dir" and "dir" in ref:
            continue                                     # the direction the mate was made with is kept (it is what keeps an axis from flipping)
        elif k == "d" and ref.get("d") is not None and v is not None and abs(float(np.dot(_unit(np.asarray(ref["d"], float)), _unit(np.asarray(v, float))))) > 1 - 1e-9:
            continue                                     # an edge's tangent has no sign (the kernel turns an edge round when it rebuilds): the same line is the same line
        elif k in ref and _close(ref[k], v):
            continue                                     # nothing moved (so a rebuild does not rewrite the reference, and the file is not "changed" by it)
        else:
            ref[k] = v
    ref["v"] = VERSION if "name" in ref else ref.get("v", 0) or 0
    if not ref.get("v"):
        ref.pop("v", None)
    return ref != before


# =================================================================================================================== resolving
class NamingError(Exception):
    pass


class Resolution:
    """What resolve found: status "found" | "ambiguous" | "lost"; element (a Face, Edge or Vertex when found); how ("name", "alias" or "shape"); reason (text);
    candidates (the things that fit equally well when ambiguous).  It cannot be used as the element: say .require() (which raises with the reason) or look at .status."""
    __slots__ = ("status", "_element", "how", "reason", "candidates")

    def __init__(self, status, element=None, how=None, reason="", candidates=None):
        self.status, self._element, self.how, self.reason, self.candidates = status, element, how, reason, list(candidates or [])

    @property
    def found(self):
        return self.status == "found"

    def require(self, exc=NamingError):
        if self.status != "found":
            raise exc(self.reason)
        return self._element

    def __repr__(self):
        return f"Resolution({self.status}, how={self.how}, {self.reason!r})"


def _diag(shape):
    try:
        bb = shape.bounding_box()
        return max(1.0, float(np.linalg.norm([bb.max.X - bb.min.X, bb.max.Y - bb.min.Y, bb.max.Z - bb.min.Z])))
    except Exception:                                    # noqa: BLE001
        return 100.0


def _pick(cands, tol, shape, noun, strict=False):
    """Tier 2.  cands = [(distance from where the reference last saw it, thing)].  Within `tol` the nearest wins; beyond it the nearest is still taken when it
    is within a quarter of the part and clearly the only one (the next is twice as far); with two about equally likely: ambiguous.
    strict (the reference has names and none of them is in the part): only a thing that is still exactly where the reference saw it counts.  A named thing whose name is gone
    AND that is not where it was is gone (its feature was suppressed or removed): taking the nearest thing of the same kind would be a guess."""
    if not cands:
        return Resolution("lost", reason=f"the {noun} it refers to no longer exists")
    cands = sorted(cands, key=lambda c: c[0])
    d0, best = cands[0]
    if len(cands) > 1 and cands[1][0] - d0 < 1e-6 and d0 <= tol:
        return Resolution("ambiguous", reason=f"more than one {noun} could be the one it refers to - pick it again", candidates=[c[1] for c in cands if c[0] - d0 < 1e-6])
    if d0 <= tol:
        return Resolution("found", best, "shape")
    if strict:
        return Resolution("lost", reason=f"the {noun} it refers to no longer exists")
    if d0 > 0.25 * _diag(shape):
        return Resolution("lost", reason=f"the {noun} it refers to no longer exists")
    if len(cands) > 1 and cands[1][0] < 2 * d0:
        return Resolution("ambiguous", reason=f"the {noun} it refers to has moved and more than one {noun} could be it - pick it again", candidates=[c[1] for c in cands[:3]])
    return Resolution("found", best, "shape")


def _by_name(names, inv, amb, kind_noun):
    """Tier 1: the first name of `names` that has exactly one thing.  -> (thing, how) or (None, Resolution-or-None)."""
    cand = []
    for i, n in enumerate(names):
        hit = inv.get(n, [])
        if len(hit) == 1 and hit[0] not in amb:
            return hit[0], ("name" if i == 0 else "alias"), None
        if len(hit) > 1 or (hit and hit[0] in amb):
            cand += hit
    if cand:
        return None, None, cand
    return None, None, None


def _lost_reason(names, noun):
    n = names[0] if names else ""
    return f"the {noun} it refers to no longer exists" + (f" ({_describe(n)})" if n else "")


# A member that keeps one stored shape for each size of its configurations (the Truss Generator: an imported feature F1 for one size, F2 for the next; only the one of the size it is in is on)
# names its faces F1/face/3 in one size and F2/face/3 in the other: the same face, under the id of the feature that made it ("order" naming: the faces of a body brought in are numbered in the
# stored order, see NAMING in pm_model.py).  A reference made in one size is then looked for under the feature the member has now.  It is only that, and only for that kind of member:
#   the name is of the stored-body form F<n>/face/<i> (inside a sub-assembly the member's own prefix C2/ comes first), and
#   every name the member has in this shape is of that form and of ONE feature (a member with a sketch feature, a fillet, a second stored shape ... keeps the names it has: its feature
#   ids are its own and a feature that is gone is gone, as any part has it).
# What is found that way must also be the same kind of thing (see _disagrees).
SAME_AXIS = 0.999                                          # |cos| of the angle between two axes that are the same axis (a thing found under the member's own feature id must lie along the one it had)
_LEADING_STORED = re.compile(r"(?<![^+])((?:C\d+/)*)(F\d+)(?=/face/\d)")           # the start of a name, or of one of the names an edge or a point is made of (A+B), of a stored body's face
_FEATURE_OF = re.compile(r"^((?:C\d+/)*)(F\d+)/(face/\d)?")


def feature_ids(nm):
    """{member prefix: the feature id of its stored shape} of one shape, for each member whose names are all of the stored-body form and of one feature: "" for a part, "C2/" for
    member C2 of a sub-assembly ..."""
    if nm._fid is None:
        ids, other = {}, set()
        for n in nm.inverse():
            mt = _FEATURE_OF.match(n)
            if mt is None:
                continue
            ids.setdefault(mt.group(1), set()).add(mt.group(2))
            if mt.group(3) is None:
                other.add(mt.group(1))
        nm._fid = {pre: next(iter(f)) for pre, f in ids.items() if len(f) == 1 and pre not in other}
    return nm._fid


def own_feature_names(names, shape):
    """`names` (of a face, an edge or a point, made in another size of its member) with the feature id the member has in `shape` as it is now; None when there is nothing to turn
    (every name is already of the feature that is there, or the member is not one stored shape)."""
    nm = names_of(shape)
    if nm is None or not len(nm) or not names:
        return None
    own = feature_ids(nm)

    def turn(mt):
        fid = own.get(mt.group(1))
        return mt.group(0) if fid is None or fid == mt.group(2) else mt.group(1) + fid

    new = [_LEADING_STORED.sub(turn, n) for n in names]
    return None if new == list(names) else new


def _disagrees(ref, el, kind):
    """Why `el`, found under the member's own feature id, is not what `ref` pointed at ("" when it is the same kind of thing).  Where it lies is not asked (the member may have moved
    with the size): its kind, the way it faces or runs, and for a round edge its size."""
    g = ref.get("g")
    if g and el.geom_type.name != g:
        return f"it is a {el.geom_type.name.lower()} there, not a {g.lower()}"
    try:
        if kind == "face":
            n0 = ref.get("n")
            if n0 is not None and float(_v(el.normal_at()) @ _unit(np.asarray(n0, float))) < 0.98:
                return "it faces another way there"
            d0 = ref.get("dir")
            if g == "CYLINDER" and d0 is not None:
                d1 = _face_dir(el)
                if d1 is None or abs(float(np.dot(_unit(np.asarray(d0, float)), _unit(np.asarray(d1, float))))) < SAME_AXIS:
                    return "its axis runs another way there"
        elif kind == "edge":
            if g == "LINE" and ref.get("d") is not None:
                if abs(float(_unit(_v(el.tangent_at(0.5))) @ _unit(np.asarray(ref["d"], float)))) < 0.99:
                    return "it runs another way there"
            if g == "CIRCLE":
                d0, d1 = ref.get("dir"), _edge_dir(el)
                if d0 is not None and d1 is not None and abs(float(np.dot(_unit(np.asarray(d0, float)), _unit(np.asarray(d1, float))))) < SAME_AXIS:
                    return "it lies in another plane there"
                l0 = ref.get("l")
                if l0 and abs(float(el.length) - float(l0)) > 0.02 * float(l0):
                    return "it is of another size there"
    except Exception:                                    # noqa: BLE001  (what cannot be measured is not a reason to refuse it)
        return ""
    return ""


def _by_own_feature(ref, shape, nm, names, kind, noun, inv, amb):
    """The thing `ref` points at, looked for under the feature ids the shape has now.  -> (Resolution or None, why-not text): None when the names have nothing to turn or the turned
    names find nothing; a "found" Resolution (how "alias"); or (None, the reason) when something was found that is not the same kind of thing."""
    turned = own_feature_names(names, shape)
    if turned is None:
        return None, ""
    el, _how, _cands = _by_name(turned, inv, amb, noun)
    if el is None:
        return None, ""
    if kind == "face":
        el = _canon_face(shape, nm, el)
    why = _disagrees(ref, el, kind)
    if why:
        return None, f"the {noun} it refers to ({_describe(names[0])}) is not the same in this size of its part: {why}"
    return Resolution("found", el, "alias"), ""


def _describe(name):
    """A name in words, for a message: F3/side/ln7 -> 'the side made by line 7 of F3'."""
    try:
        if "+" in name:                                  # an edge or a point: the faces it joins, each said in words
            return " and ".join(_describe(x) for x in name.split("+"))
        parts = name.split("/")
        inside = []
        while len(parts) > 1 and re.fullmatch(r"C\d+", parts[0]):          # a face of a part inside a sub-assembly: <component>/<its name there>
            inside.append(parts.pop(0))
        if inside:
            return _describe("/".join(parts)) + " (in " + " / ".join(inside) + ")"
        fid = parts[0]
        tok = lambda t: {"ln": "line", "ar": "arc", "ci": "circle", "sp": "spline"}.get(t[:2], t[:2]) + " " + t[2:]
        if len(parts) >= 3 and parts[1] == "side":
            return f"{fid}, the side made by sketch {tok(parts[2])}"
        if len(parts) >= 2 and parts[1].startswith("cap"):
            return f"{fid}, the {'start' if parts[1] == 'cap0' else 'far'} end"
        if len(parts) >= 3 and parts[1] == "rev":
            return f"{fid}, the revolved sketch {tok(parts[2])}"
        return name
    except Exception:                                    # noqa: BLE001
        return name


def resolve(ref, shape, kind=None):
    """Find what `ref` points at in `shape` (a part's solid): -> Resolution.  kind: "face" | "edge" | "vertex" (guessed from the reference's fields when not given)."""
    if shape is None:
        return Resolution("lost", reason="its part has no solid")
    if kind is None:
        kind = "face" if "c" in ref else "edge" if "m" in ref else "vertex"
    nm = names_of(shape)
    names = list(ref.get("name") or [])
    noun = {"face": "face", "edge": "edge", "vertex": "point"}[kind]
    amb_cands, not_same = [], ""
    if names and nm is not None and len(nm):
        if kind == "face":
            inv, amb = nm.inverse(), set()
        else:
            ix = _index(shape, nm)
            inv, amb = (ix.edge_inv, ix.amb_edges) if kind == "edge" else (ix.vertex_inv, ix.amb_vertices)
        el, how, amb_cands = _by_name(names, inv, amb, noun)
        if el is not None:
            if kind == "face":
                el = _canon_face(shape, nm, el)
            return Resolution("found", el, how)
        if not amb_cands:                                # tier 1b: the same names under the feature the member has in this size
            hit, not_same = _by_own_feature(ref, shape, nm, names, kind, noun, inv, amb)
            if hit is not None:
                return hit
    # tier 2: the shape
    r = _shape_tier(ref, shape, kind, noun, amb_cands, strict=bool(names) and not amb_cands)
    if r.status == "lost" and names:
        r.reason = not_same or _lost_reason(names, noun)
    return r


def _shape_tier(ref, shape, kind, noun, only=None, strict=False):
    pool = only or None
    if kind == "face":
        c0 = np.array(ref["c"])
        n0 = np.array(ref["n"]) if ref.get("n") is not None else None
        cands = []
        for f in (pool if pool else shape.faces()):
            if ref.get("g") and f.geom_type.name != ref["g"]:
                continue
            if n0 is not None and float(_v(f.normal_at()) @ n0) < 0.98:
                continue
            cands.append((float(np.linalg.norm(_v(f.center()) - c0)), f))
        return _pick(cands, TOL_FACE, shape, noun, strict)
    if kind == "edge":
        m0 = np.array(ref["m"])
        d0 = np.array(ref["d"]) if ref.get("d") is not None else None
        cands = []
        for e in (pool if pool else shape.edges()):
            if ref.get("g") and e.geom_type.name != ref["g"]:
                continue
            if d0 is not None and abs(float(_unit(_v(e.tangent_at(0.5))) @ _unit(d0))) < 0.9:
                continue
            cands.append((float(np.linalg.norm(_v(e.position_at(0.5)) - m0)), e))
        return _pick(cands, TOL_EDGE, shape, noun, strict)
    q = np.array(ref["p"])
    cands = [(float(np.linalg.norm(_v(v.center()) - q)), v) for v in (pool if pool else shape.vertices())]
    return _pick(cands, TOL_POINT, shape, noun, strict)


def resolve_face(ref, shape):
    return resolve(ref, shape, "face")


def resolve_edge(ref, shape):
    return resolve(ref, shape, "edge")


def resolve_vertex(ref, shape):
    return resolve(ref, shape, "vertex")


def turn_to(direction, ref):
    """-1 when the stored direction of `ref` says `direction` (a unit vector the shape gave now) points the opposite way, else 1."""
    d = ref.get("dir")
    if d is None or direction is None:
        return 1.0
    return -1.0 if float(np.dot(np.asarray(direction, float), np.asarray(d, float))) < 0 else 1.0


# ------------------------------------------------------------------------------------------------------- a face or an edge known by what it is in its member (roles)
# A member can have a stored shape for each size of its configurations (the Truss Generator: feature F1 for one size, F2 for the next), so the names of its faces and the place of its
# faces differ from size to size while the member stays the same.  A pick that has to follow the member from size to size is therefore also remembered by what it IS in the member:
# a round wall of this radius along this axis, a flat face that faces this way at this place in the member, an edge that runs this way there.  That is the "role" of the pick (a
# dict that is kept as JSON).  It is read in the size the pick was made in, and it finds the pick again in the other sizes.  Everything is in the member's own coordinates.  This
# is a shape lookup and is kept here, with the other ones, so that it is the one door: the Fencing Generator (FNC-10) asks for it and does not look at faces itself.
ROLE_ACCEPT = 0.1                       # how far (as a fraction of the member's size) a flat face or an edge may lie from where the role says; farther is another face
ROLE_PARALLEL = 0.999                   # |cos| of the angle between two axes that are the same axis
ROLE_FACING = 0.98                      # cos of the angle between the normals of two flat faces that face the same way


def _role_extent(solid):
    """(low corner, size, diagonal) of the box round a member's shape in its own coordinates; the size never reaches zero."""
    bb = solid.bounding_box()
    lo = np.array([bb.min.X, bb.min.Y, bb.min.Z], float)
    hi = np.array([bb.max.X, bb.max.Y, bb.max.Z], float)
    diag = max(float(np.linalg.norm(hi - lo)), 1e-9)
    return lo, np.maximum(hi - lo, 1e-3 * diag), diag


def _role_point(solid, p):
    lo, size, diag = _role_extent(solid)
    return [float(x) for x in p], [float(x) for x in (np.asarray(p, float) - lo) / size], diag


def role_of_face(solid, face):
    """What a picked face is in its member (a dict that is kept as JSON), or None for a kind of face a pick is never made of."""
    import asm_model as am
    g = face.geom_type.name
    if g not in ("PLANE", "CYLINDER"):
        return None
    p, fr, diag = _role_point(solid, _v(face.center()))
    role = {"g": g, "p": p, "fr": fr, "diag": diag}
    if g == "PLANE":
        role["n"] = [float(x) for x in _unit(_v(face.normal_at()))]
    else:
        ent = am.face_entity(face)
        role.update(r=float(ent["r"]), d=[float(x) for x in _unit(ent["d"])], ap=[float(x) for x in ent["p"]])
    return role


def role_of_edge(solid, edge):
    """What a picked edge is in its member: its kind, the way it runs, where its middle is (and its radius for a circle)."""
    p, fr, diag = _role_point(solid, _v(edge.position_at(0.5)))
    role = {"g": edge.geom_type.name, "p": p, "fr": fr, "diag": diag, "d": [float(x) for x in _unit(_v(edge.tangent_at(0.5)))]}
    if role["g"] == "CIRCLE":
        role["r"] = float(edge.radius)
    return role


def _role_score(role, solid, q):
    """How far the point q (in the member's coordinates, in the size it is in now) is from where the role says, as a fraction of the member: the nearer of 'the same place in
    the member' (a face at the far end stays at the far end) and 'the same distance from where the member starts' (a face a hand from the start stays a hand from it)."""
    lo, size, _d = _role_extent(solid)
    near_abs = float(np.linalg.norm(np.asarray(q, float) - np.asarray(role["p"], float))) / max(role["diag"], 1e-9)
    near_rel = float(np.linalg.norm((np.asarray(q, float) - lo) / size - np.asarray(role["fr"], float)))
    return min(near_abs, near_rel)


def _same_radius(a, b):
    return abs(float(a) - float(b)) <= 1e-4 * max(float(a), 1.0)


def role_fits_face(role, solid, face, limit):
    """Is this face what the role says: the same kind, and the same radius round the same axis (a round wall), or facing the same way at about the same place (a flat face)?"""
    import asm_model as am
    if face.geom_type.name != role["g"]:
        return False
    if role["g"] == "CYLINDER":
        ent = am.face_entity(face)
        return _same_radius(ent["r"], role["r"]) and abs(float(_unit(ent["d"]) @ np.asarray(role["d"], float))) >= ROLE_PARALLEL
    if float(_unit(_v(face.normal_at())) @ np.asarray(role["n"], float)) < ROLE_FACING:
        return False
    return _role_score(role, solid, _v(face.center())) <= limit


def role_fits_edge(role, solid, edge, limit):
    if edge.geom_type.name != role["g"]:
        return False
    if abs(float(_unit(_v(edge.tangent_at(0.5))) @ np.asarray(role["d"], float))) < ROLE_FACING:
        return False
    if role["g"] == "CIRCLE" and not _same_radius(edge.radius, role["r"]):
        return False
    return _role_score(role, solid, _v(edge.position_at(0.5))) <= limit


def _role_the_one(cands, what, where, accept=ROLE_ACCEPT):
    """The best of [(score, thing)] that is near enough.  Raises NamingError when there is none, or when the two best are equally good."""
    cands = sorted((c for c in cands if c[0] <= accept), key=lambda c: c[0])
    if not cands:
        raise NamingError(f"{where} has no {what} like the one that was picked")
    if len(cands) > 1 and cands[1][0] - cands[0][0] < 1e-4:
        raise NamingError(f"{where} has more than one {what} like the one that was picked, and nothing says which")
    return cands[0][1]


def _off_axis(p, ap0, d0):
    """How far the point p is from the line through ap0 along d0."""
    v = np.asarray(p, float) - ap0
    return float(np.linalg.norm(v - (v @ d0) * d0))


def role_find_face(solid, where, role):
    """The face of the member `solid` (called `where` in a message) that the role describes, in the size the member is in now.  Raises NamingError."""
    import asm_model as am
    if role["g"] == "CYLINDER":
        ap0, d0, r0 = np.asarray(role["ap"], float), _unit(role["d"]), float(role["r"])
        tol = 1e-3 * max(r0, 1.0)
        lines = []                                                           # [axis point, axis direction, [faces]]: the walls that lie round the same axis line are one tube
        for f in solid.faces():
            if f.geom_type.name != "CYLINDER" or not role_fits_face(role, solid, f, 1.0):
                continue
            ent = am.face_entity(f)
            p = np.asarray(ent["p"], float)
            ln = next((ln for ln in lines if _off_axis(p, ln[0], ln[1]) <= tol), None)
            if ln is None:
                lines.append([p, _unit(ent["d"]), [f]])
            else:
                ln[2].append(f)
        if not lines:
            raise NamingError(f"{where} has no round wall of radius {r0:.4g} along the axis that was picked")
        lines.sort(key=lambda ln: _off_axis(ln[0], ap0, d0))
        if len(lines) > 1 and _off_axis(lines[1][0], ap0, d0) - _off_axis(lines[0][0], ap0, d0) < tol:
            raise NamingError(f"{where} has more than one round tube of radius {r0:.4g}, and nothing says which")
        return max(lines[0][2], key=lambda f: float(f.area))                  # the biggest wall of the tube
    cands = [(_role_score(role, solid, _v(f.center())), f) for f in solid.faces()
             if f.geom_type.name == role["g"] and float(_unit(_v(f.normal_at())) @ np.asarray(role["n"], float)) >= ROLE_FACING]
    return _role_the_one(cands, "flat face that faces the same way near the same place", where)


def role_find_edge(solid, where, role):
    cands = [(_role_score(role, solid, _v(e.position_at(0.5))), e) for e in solid.edges() if role_fits_edge(role, solid, e, 1e9)]
    return _role_the_one(cands, "edge that runs the same way near the same place", where)
