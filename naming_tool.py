"""
naming_tool.py - the names of the faces of the TOOL of a feature (the solid an extrude, cut, revolve, sweep or loft adds or removes), made from the sketch pieces
that made them.  naming.py then carries these names through the Boolean that joins the tool to the part.

A tool face is named by what made it, never by where it is:

    <feature>/side/<piece>      the face a piece (line "ln", arc "ar", circle "ci", spline "sp"; ids are permanent) of the profile made; found as the face that
                                contains the piece's middle point (the profile is where the tool starts)
    <feature>/cap0, /cap1       the two ends (with several closed regions in the sketch: cap0/<region>, a region is called by its first piece)
    <feature>/side/<piece>/s<k> a later face of the same strip (a sweep along a path of several pieces, a ruled loft of several sections)
    <feature>/wall/<piece>/<o>  a thin-wall extrude: the wall at offset o (0, +1, -1, +h, -h times the wall thickness) from the piece
    <feature>/join/<a>+<b>      a face that joins two named ones (the round corner of a thin wall), named by them
    <feature>/~n                weak: nothing better is known (counted by a shape key)
"""
import numpy as np
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.gp import gp_Pnt

import naming as nmg

EPS = 1e-5


def _dist(face, bb, p, tol):
    """Distance from point p to the face (inf when clearly far)."""
    if (p[0] < bb[0] - tol or p[0] > bb[3] + tol or p[1] < bb[1] - tol or p[1] > bb[4] + tol or p[2] < bb[2] - tol or p[2] > bb[5] + tol):
        return float("inf")
    d = BRepExtrema_DistShapeShape(face.wrapped, BRepBuilderAPI_MakeVertex(gp_Pnt(float(p[0]), float(p[1]), float(p[2]))).Vertex())
    return float(d.Value()) if d.IsDone() else float("inf")


def _bbox(face):
    b = face.bounding_box()
    return (b.min.X, b.min.Y, b.min.Z, b.max.X, b.max.Y, b.max.Z)


def _is_plane(f):
    return f.geom_type.name == "PLANE"


def _normal(f):
    n = f.normal_at()
    return np.array([n.X, n.Y, n.Z])


def _coplanar(f, origin, normal, tol):
    if not _is_plane(f):
        return False
    n = _normal(f)
    if abs(float(n @ normal)) < 1 - 1e-7:
        return False
    c = f.center()
    return abs(float((np.array([c.X, c.Y, c.Z]) - origin) @ normal)) < tol


def _tol(tool):
    try:
        b = tool.bounding_box()
        return max(1e-5, 1e-7 * float(np.linalg.norm([b.size.X, b.size.Y, b.size.Z])))
    except Exception:                                    # noqa: BLE001
        return 1e-5


class _Work:
    def __init__(self, tool, fid, regions):
        self.tool, self.fid, self.regions = tool, fid, regions
        self.faces = list(tool.faces())
        self.bb = {f: _bbox(f) for f in self.faces}
        self.tol = _tol(tool)
        self.names = {}                                   # Face -> [names]
        self.region_of = {}                               # Face -> {region key}

    def free(self):
        return [f for f in self.faces if f not in self.names]

    def add(self, f, name, region=None):
        self.names.setdefault(f, [])
        if name not in self.names[f]:
            self.names[f].append(name)
        if region is not None:
            self.region_of.setdefault(f, set()).add(region)

    def probe(self, p, among, maxd=None):
        """The face of `among` that contains the point p (the nearest, when within the tolerance or within maxd); None when none does."""
        best, bd = None, float("inf")
        lim = 10 * self.tol if maxd is None else maxd
        for f in among:
            d = _dist(f, self.bb[f], p, lim)
            if d < bd:
                best, bd = f, d
        return best if bd <= lim else None


def _neighbours(w):
    return nmg.face_neighbours(w.tool)


def _sides(w, among, label="side", offsets=None, direction=None):
    """Name the face of every sketch piece among `among` (the faces that may be a side).  offsets: for a thin wall, [(offset label, signed distance)].
    direction: the way the tool was made; a piece then has a face on each side of the sketch plane when a draft keeps the two halves apart (mid-plane, both
    directions): the one the tool grows into is <piece>, the one on the other side <piece>/d2."""
    eps = None
    if direction is not None:
        try:
            b = w.tool.bounding_box()
            eps = min(1e-3, 1e-4 * float(np.linalg.norm([b.size.X, b.size.Y, b.size.Z])))
        except Exception:                                    # noqa: BLE001
            eps = 1e-4
    for r in w.regions:
        key = r["key"]
        for piece in r["pieces"]:
            tok, mid = piece[0], piece[1]
            if offsets is None:
                bases = [(None, mid)]
            else:
                nrm = piece[2] if len(piece) > 2 else None
                if nrm is None:
                    continue
                bases = [(lab, mid + nrm * dist) for lab, dist in offsets]
            for lab, base in bases:
                stem = f"{w.fid}/{label}/{tok}" + (f"/{lab}" if lab is not None else "")
                if eps is None:
                    f = w.probe(base, among)
                    if f is not None and (lab is None or f not in w.names):
                        w.add(f, stem, key)
                    continue
                f1 = w.probe(base + direction * eps, among, 0.9 * eps)
                f2 = w.probe(base - direction * eps, among, 0.9 * eps)
                if f1 is None and f2 is None:
                    f1 = w.probe(base, among)
                if f1 is not None and (lab is None or f1 not in w.names):
                    w.add(f1, stem, key)
                if f2 is not None and f2 != f1 and (lab is None or f2 not in w.names):
                    w.add(f2, stem + "/d2", key)


def _cap_end(f, origin, direction):
    """+1 the face lies on the +direction side of the plane through origin, -1 the other side, 0 on it."""
    vs = [np.array([v.X, v.Y, v.Z]) for v in (x.center() for x in f.vertices())]
    if not vs:
        c = f.center()
        vs = [np.array([c.X, c.Y, c.Z])]
    s = [float((v - origin) @ direction) for v in vs]
    if min(s) > 1e-6 * max(1.0, max(abs(x) for x in s)) + 1e-9:
        return 1
    if max(s) < -1e-6 * max(1.0, max(abs(x) for x in s)) - 1e-9:
        return -1
    return 0


def _name_caps(w, caps_and_ends):
    """caps_and_ends: [(face, end 0 or 1)].  One region: fid/cap0, fid/cap1; several: fid/cap<end>/<region> for every region the cap touches."""
    nb = _neighbours(w)
    multi = len({r["key"] for r in w.regions}) > 1
    for f, end in caps_and_ends:
        regs = set()
        for g in nb.get(f, ()):
            regs |= w.region_of.get(g, set())
        if not multi or not regs:
            w.add(f, f"{w.fid}/cap{end}")
        else:
            for k in sorted(regs):
                w.add(f, f"{w.fid}/cap{end}/{k}")


def _leftovers(w, caps):
    """The faces still without a name: those in `caps` are named by the caller; the rest are named after the named faces next to them (one: its strip goes on
    -> <name>/s<k>; two or more: they join them -> join/<a>+<b>), going round until nothing changes; what is left is weak."""
    nb = _neighbours(w)
    for _ in range(64):
        progress = False
        for f in w.free():
            if f in caps:
                continue
            named = sorted({w.names[g][0] for g in nb.get(f, ()) if g in w.names and w.names[g] and "/cap" not in w.names[g][0]})
            if not named:
                continue
            if len(named) == 1:
                base = named[0]
                k = 1
                while f"{base}/s{k}" in {n for ns in w.names.values() for n in ns}:
                    k += 1
                w.add(f, f"{base}/s{k}")
                for r in w.region_of.get(next(g for g in nb[f] if g in w.names and w.names[g] and w.names[g][0] == base), set()):
                    w.region_of.setdefault(f, set()).add(r)
            else:
                w.add(f, f"{w.fid}/join/{'+'.join(n.split('/', 1)[1] if n.startswith(w.fid + '/') else n for n in named[:3])}")
            progress = True
        if not progress:
            break
    miss = sorted(w.free(), key=nmg._shape_key)
    for i, f in enumerate(miss):
        w.add(f, f"{w.fid}/~{i}")


def _finish(w):
    nm = nmg.Names({f: tuple(ns) for f, ns in w.names.items()})
    return nmg.attach(w.tool, nm)


# =================================================================================================================== the kinds
def extrude(tool, fid, regions, origin, direction, thin_offsets=None):
    """The tool of an extrude / cut.  regions = [{"key", "pieces": [(token, middle point, in-plane outward normal)]}]; origin, direction: the sketch plane's point and
    the unit direction the tool was made along (the far end is on the +direction side)."""
    w = _Work(tool, fid, regions)
    direction = np.asarray(direction, float)
    origin = np.asarray(origin, float)
    caps = [f for f in w.faces if _is_plane(f) and abs(float(_normal(f) @ direction)) > 1 - 1e-6]
    among = [f for f in w.faces if f not in caps]
    _sides(w, among, "wall" if thin_offsets else "side", thin_offsets, direction)
    cands = []
    for f in w.free():
        if _is_plane(f):
            e = _cap_end(f, origin, direction)
            cands.append((f, 1 if e > 0 else 0))
    _name_caps(w, cands)
    _leftovers(w, {f for f, _ in cands})
    return _finish(w)


def revolve(tool, fid, regions, origin, normal, axis_point, axis_dir):
    """The tool of a revolve: caps (of a partial revolve) are the flat faces that contain the axis; the start cap lies in the sketch plane."""
    w = _Work(tool, fid, regions)
    origin, normal = np.asarray(origin, float), np.asarray(normal, float)
    axis_point, axis_dir = np.asarray(axis_point, float), np.asarray(axis_dir, float)
    axis_dir = axis_dir / max(np.linalg.norm(axis_dir), 1e-300)

    def holds_axis(f):
        if not _is_plane(f):
            return False
        n = _normal(f)
        if abs(float(n @ axis_dir)) > 1e-6:
            return False
        c = f.center()
        return abs(float((np.array([c.X, c.Y, c.Z]) - axis_point) @ n)) < max(1e-4, 100 * w.tol)
    caps = [f for f in w.faces if holds_axis(f)]
    among = [f for f in w.faces if f not in caps]
    _sides(w, among, "rev")
    mids = [p[1] for r in regions for p in r["pieces"]]

    def at_start(f):
        # the start cap is the flat face the profile lies on (its pieces' middle points are on its edge): a half turn ends in the same plane, on the other side of the axis
        if not _coplanar(f, origin, normal, 100 * w.tol):
            return False
        return any(_dist(f, w.bb[f], p, 10 * w.tol) <= 10 * w.tol for p in mids)
    cands = [(f, 0 if at_start(f) else 1) for f in caps if f not in w.names]
    _name_caps(w, cands)
    _leftovers(w, {f for f, _ in cands})
    return _finish(w)


def strip(tool, fid, regions, origin, normal, areas, last=None):
    """The tool of a sweep (last=None) or a loft (last=(origin, normal) of the last section): the first face of every piece, the strips that go on, and the caps,
    flat faces with the area of the profile (the sweep carries the profile along unchanged)."""
    w = _Work(tool, fid, regions)
    origin, normal = np.asarray(origin, float), np.asarray(normal, float)
    start_caps = [f for f in w.faces if _coplanar(f, origin, normal, 100 * w.tol)]
    among = [f for f in w.faces if f not in start_caps]
    _sides(w, among, "side")
    cap_list = []
    for f in start_caps:
        if f not in w.names:
            cap_list.append((f, 0))
    for f in w.free():
        if not _is_plane(f) or any(f is g or f == g for g, _ in cap_list):
            continue
        if last is not None and _coplanar(f, np.asarray(last[0], float), np.asarray(last[1], float), 100 * w.tol):
            cap_list.append((f, 1))
        elif last is None and any(abs(float(f.area) - a) <= 1e-6 * max(1.0, a) for a in areas):
            cap_list.append((f, 1))
    _name_caps(w, cap_list)
    _leftovers(w, {f for f, _ in cap_list})
    return _finish(w)


def by_order(tool, fid, label="face"):
    """The faces of a body that was brought in (an imported STEP or mesh): <feature>/face/<n>, n the place in the stored shape (the same text always gives the same order)."""
    nm = nmg.Names({f: (f"{fid}/{label}/{i}",) for i, f in enumerate(tool.faces())})
    return nmg.attach(tool, nm)
