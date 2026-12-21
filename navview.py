"""
navview.py - the part window's mouse navigation in the other 3D viewers (Mesh viewer, FEA 3D, Solid FEA, Render Studio, Truss, Part generator, Simulation
slice): a pyvista view of meshes and lines, with no CAD points, edges and faces of its own.

    attach(plotter, say=None, ignore=None, user_style=True)  ->  NavView

  Middle drag turns, Ctrl + middle drag pans, Shift + middle drag zooms, the wheel zooms toward the cursor (nav.NavHook, as in the part window).  Their own
  left-click picking is left alone.  What the view turns about is the feature nearest the cursor on the screen (navpivot.py has the rule), where the
  features of a mesh are read off its shape:

    face    a smooth patch of the surface (its triangles are joined while the angle between neighbours stays under FEATURE_ANGLE): its area centroid
    edge    a chain of sharp or open edges between two corners (or a closed loop): the middle of its box (the middle of a line, the centre of a circle)
    point   a corner where sharp edges meet or end, the end of a line, a lone point

  Lines drawn on their own (truss members) count as edges, and their ends as points.  Nothing visible: the view turns about its centre, as before.
  The chosen feature is drawn in the rotation colour while the middle button is down.
"""
import math
from collections import defaultdict

import numpy as np

import diag
import nav
import navpivot
import view3d
import viewpick

try:
    import pyvista as pv
    from vtkmodules.vtkFiltersCore import vtkTriangleFilter
    from vtkmodules.vtkCommonDataModel import vtkStaticCellLocator, vtkGenericCell
    from vtkmodules.vtkCommonCore import mutable
except Exception:                                    # no VTK: nothing here is used
    pv = None

FEATURE_ANGLE = 30.0             # degrees between neighbouring triangles above which the edge between them is sharp (an edge of the shape)
TURN_ANGLE = 40.0                # an edge that turns by more than this many degrees at a point is two edges meeting at a corner (a rim of 9-degree steps is one)
MAX_TRIS = 800000                # more triangles than this in one actor: its faces are the point under the cursor, and it has no edges or corners
MAX_SEGS = 300000                # more sharp edge segments than this: no chains are made (each segment counts as an edge)
TRIES = 40                       # how many of the nearest candidates are tested for being hidden behind a surface


class ViewEd:
    """What nav.NavHook asks of a window's `ed`: the size of the view in device pixels and the ray through a pixel."""

    def __init__(self, plotter):
        self.pl = plotter

    def size_fn(self):
        r = self.pl.devicePixelRatioF()
        return max(1.0, self.pl.width() * r), max(1.0, self.pl.height() * r)

    def matrix(self):
        W, H = self.size_fn()
        m = self.pl.camera.GetCompositeProjectionTransformMatrix(W / H, -1, 1)
        return np.array([[m.GetElement(i, j) for j in range(4)] for i in range(4)]), W, H

    def to_screen(self, P):
        M, W, H = self.matrix()
        P = np.atleast_2d(np.asarray(P, float))
        h = np.hstack([P, np.ones((len(P), 1))]) @ M.T
        return np.column_stack([(h[:, 0] / h[:, 3] + 1) / 2 * W, (h[:, 1] / h[:, 3] + 1) / 2 * H])

    def ray(self, px, py):
        M, W, H = self.matrix()
        inv = np.linalg.inv(M)
        pts = []
        for z in (-1.0, 1.0):
            v = inv @ np.array([2 * px / W - 1, 2 * py / H - 1, z, 1.0])
            pts.append(v[:3] / v[3])
        return pts[0], pts[1] - pts[0]


# ------------------------------------------------------------------------------------------------------------ the shape of a mesh
def _cells(arr):
    """The cells of a VTK cell array (n, i0 .. in-1, n, ...) as a list of index arrays."""
    a = np.asarray(arr, np.int64)
    out, i = [], 0
    while i < len(a):
        n = int(a[i])
        out.append(a[i + 1:i + 1 + n])
        i += n + 1
    return out


def chains_of(segs, P=None, turn=TURN_ANGLE):
    """Join segments (S, 2) of point numbers into chains between corners: a corner is a point where a number of segments other than two meet or, when the
    points P are given, where two meet at a turn of more than `turn` degrees.  Returns a list of point-number arrays (a closed loop has its first point
    again at the end) and the corner point numbers."""
    adj = defaultdict(list)
    for i, (u, v) in enumerate(segs):
        adj[int(u)].append((int(v), i))
        adj[int(v)].append((int(u), i))
    used = np.zeros(len(segs), bool)
    corner = {n for n, a in adj.items() if len(a) != 2}
    if P is not None:
        c = math.cos(math.radians(turn))
        for n, a in adj.items():
            if len(a) == 2 and n not in corner:
                d1, d2 = P[n] - P[a[0][0]], P[a[1][0]] - P[n]
                l1, l2 = float(np.linalg.norm(d1)), float(np.linalg.norm(d2))
                if l1 > 1e-18 and l2 > 1e-18 and float(d1 @ d2) / (l1 * l2) < c:
                    corner.add(n)
    out = []

    def walk(start, first):
        path, here, seg = [start], start, first
        while True:
            used[seg] = True
            nxt = next(v for v, s in adj[here] if s == seg)
            path.append(nxt)
            here = nxt
            if here in corner:
                break
            more = [s for v, s in adj[here] if not used[s]]
            if not more:
                break
            seg = more[0]
        return np.array(path, np.int64)

    for c in sorted(corner):
        for v, s in adj[c]:
            if not used[s]:
                out.append(walk(c, s))
    for i in range(len(segs)):                      # what is left is closed loops with no corner
        if not used[i]:
            out.append(walk(int(segs[i][0]), i))
    return out, np.array(sorted(corner), np.int64)


def smooth_patches(P, T, angle=FEATURE_ANGLE):
    """Join the triangles T (M, 3) of the points P (N, 3) into smooth patches.  Returns (patch number per triangle, sharp segments (S, 2) of point numbers:
    the open edges, the edges shared by more than two triangles and the edges between neighbours that meet at more than `angle` degrees)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    n = len(T)
    N = max(1, len(P))
    E = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    owner = np.tile(np.arange(n), 3)
    lo, hi = E.min(axis=1).astype(np.int64), E.max(axis=1).astype(np.int64)
    key = lo * N + hi
    order = np.argsort(key, kind="stable")
    ks, ow = key[order], owner[order]
    start = np.flatnonzero(np.r_[True, ks[1:] != ks[:-1]])
    count = np.diff(np.r_[start, len(ks)])
    a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    nrm = np.cross(b - a, c - a)
    ln = np.linalg.norm(nrm, axis=1)
    nrm = np.where(ln[:, None] > 1e-18, nrm / np.maximum(ln, 1e-18)[:, None], 0.0)
    pair = start[count == 2]
    t1, t2 = ow[pair], ow[pair + 1]
    smooth = (nrm[t1] * nrm[t2]).sum(axis=1) >= math.cos(math.radians(angle))
    g = coo_matrix((np.ones(int(smooth.sum())), (t1[smooth], t2[smooth])), shape=(n, n))
    _, label = connected_components(g, directed=False)
    sharp_keys = np.concatenate([ks[start[count != 2]], ks[pair[~smooth]]])
    segs = np.column_stack([sharp_keys // N, sharp_keys % N]).astype(np.int64)
    return label, segs


def _input_of(actor):
    """The data an actor draws, brought up to date (a mapper fed by a filter has an empty input until the pipeline has run)."""
    mp = actor.GetMapper()
    if mp is None:
        return None
    try:
        mp.Update()
    except Exception:
        pass
    return mp.GetInput()


def weld(P, T):
    """Join the points of P that sit at the same place (to a millionth of the size): returns the joined points and the triangles T in their numbers."""
    size = float(np.linalg.norm(P.max(axis=0) - P.min(axis=0)))
    q = np.round((P - P.min(axis=0)) / max(size * 1e-6, 1e-12)).astype(np.int64)
    with diag.timed("Navigation model: join the points", slow=0.3, detail=f"{len(P):,} points"):
        _, first, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    inv = np.asarray(inv).reshape(-1)
    return P[first], inv[T]


class Model:
    """The shape of one drawn thing (an actor), in world coordinates."""

    def __init__(self, actor):
        ds = _input_of(actor)
        if ds is None or ds.GetNumberOfPoints() == 0:
            raise ValueError("empty")
        self.stamp = (ds.GetMTime(), tuple(np.round(self._matrix(actor), 9).ravel()))
        data = pv.wrap(ds)
        M = self._matrix(actor)
        surf = data if isinstance(data, pv.PolyData) else self._surface(data)
        base = surf if surf is not None else data                # the numbers of points that triangles and lines use are the surface's own
        self.pts = np.asarray(base.points, float) @ M[:3, :3].T + M[:3, 3]
        self.lines = [c for c in _cells(surf.lines) if len(c) >= 2] if surf is not None and len(surf.lines) else []
        self.loose = np.concatenate(_cells(surf.verts)) if surf is not None and len(surf.verts) else np.zeros(0, np.int64)
        self.tris = np.zeros((0, 3), np.int64)
        self.surf = None
        self.patch = np.zeros(0, int)
        self.centre = np.zeros((0, 3))
        self.chains, self.corners = [], np.zeros(0, np.int64)         # point numbers into self.wpts
        self.wpts = self.pts                                         # the points with coincident ones joined (a mesh of loose triangles has its corners twice)
        self.loc = None
        if surf is not None and len(surf.faces):
            tri = surf.triangulate()
            f = np.asarray(tri.faces)
            if len(f) and len(f) % 4 == 0 and np.all(f.reshape(-1, 4)[:, 0] == 3):
                self.tris = f.reshape(-1, 4)[:, 1:].astype(np.int64)
        if len(self.tris):
            self.surf = pv.PolyData(self.pts.copy(), np.hstack([np.full((len(self.tris), 1), 3), self.tris]).ravel())
            if len(self.tris) <= MAX_TRIS:
                self.wpts, wt = weld(self.pts, self.tris)
                self.patch, segs = smooth_patches(self.wpts, wt)
                np_ = int(self.patch.max()) + 1
                self.centre = np.zeros((np_, 3))
                A, B, C = (self.pts[self.tris[:, i]] for i in range(3))
                area = 0.5 * np.linalg.norm(np.cross(B - A, C - A), axis=1)
                cen = (A + B + C) / 3.0
                w = np.bincount(self.patch, weights=area, minlength=np_)
                for k in range(3):
                    s = np.bincount(self.patch, weights=area * cen[:, k], minlength=np_)
                    self.centre[:, k] = np.where(w > 1e-18, s / np.maximum(w, 1e-18), 0.0)
                for p in np.flatnonzero(w <= 1e-18):               # patches of no area: the mean of their triangle centres
                    self.centre[p] = cen[self.patch == p].mean(axis=0)
                if len(segs) <= MAX_SEGS:
                    self.chains, self.corners = chains_of(segs, self.wpts)
                else:
                    self.chains, self.corners = [np.array(s, np.int64) for s in segs], np.zeros(0, np.int64)
            self.loc = vtkStaticCellLocator()
            self.loc.SetDataSet(self.surf)
            self.loc.BuildLocator()

    @staticmethod
    def _matrix(actor):
        m = actor.GetMatrix()
        return np.array([[m.GetElement(i, j) for j in range(4)] for i in range(4)])

    @staticmethod
    def _surface(data):
        try:
            return data.extract_surface(algorithm="dataset_surface")
        except TypeError:
            return data.extract_surface()
        except Exception:
            return None

    def triangle_near(self, p):
        """The number of the triangle of the surface nearest the world point p, or -1."""
        if self.loc is None:
            return -1
        cp = [0.0, 0.0, 0.0]
        cell, sub, d2 = mutable(0), mutable(0), mutable(0.0)
        self.loc.FindClosestPoint([float(p[0]), float(p[1]), float(p[2])], cp, vtkGenericCell(), cell, sub, d2)
        return int(cell)

    def chain_points(self, ci):
        """The points of chain number ci (>= 0, a sharp edge of the surface) or of line number -1 - ci (a line drawn on its own)."""
        return self.wpts[self.chains[ci]] if ci >= 0 else self.pts[self.lines[-1 - ci]]

    def polyline(self, ci):
        pts = self.chain_points(ci)
        return pv.lines_from_points(pts) if len(pts) >= 2 else None


# ------------------------------------------------------------------------------------------------------------ the window the hook talks to
class NavView:
    """Stands in for a window towards nav.NavHook: the view's geometry (ed), the picks (nav_surface) and the choice of the feature to turn about."""

    def __init__(self, plotter, say=None, ignore=None, user_style=True, cube=False):
        self.plotter = plotter
        self.ed = ViewEd(plotter)
        self.ignore = ignore
        self._say = say
        self.layer = view3d.HoverLayer(plotter, view3d.pivot_rgb)
        self._models = {}
        self.click_pick = None                       # a function (x, y) of the pixel of a left click, while the viewer waits for one (pick_click)
        self._click_cb = None
        self.hook = nav.NavHook(plotter, self, cube=cube, lock=False, owns_right=False, user_style=user_style)
        plotter._navview = self

    def say(self, msg):
        if self._say is not None:
            self._say(msg)

    def pick_click(self, callback, ignore_actor=None):
        """The next left clicks on a surface call callback((x, y, z)) with the point on it, until stop_click().  This takes the place of pyvista's
        enable_surface_point_picking, which needs pyvista's own mouse style (the empty one makes it fail)."""
        self._click_cb = callback
        self.click_pick = self._clicked

    def stop_click(self):
        self._click_cb = None
        self.click_pick = None

    def _clicked(self, x, y):
        cb = self._click_cb
        if cb is None:
            return
        r = viewpick.pick_surface(self.plotter, x, y)
        if r is not None:
            cb(tuple(float(v) for v in r[0]))

    def empty_style(self):
        """Put the part window's empty mouse style back (after the viewer has used a style of its own, a picking mode, say)."""
        self.hook.set_user_style()

    # ---- what is drawn
    def actors(self):
        out = []
        try:
            col = self.plotter.renderer.GetActors()
            col.InitTraversal()
            for _ in range(col.GetNumberOfItems()):
                a = col.GetNextActor()
                if a is None or not a.GetVisibility() or not a.GetPickable():
                    continue
                if self.layer.actor is not None and viewpick.same_actor(a, self.layer.actor):
                    continue
                if self.ignore is not None and self.ignore(a):
                    continue
                out.append(a)
        except Exception:
            pass
        return out

    def model(self, actor):
        key = actor.GetAddressAsString("")
        ds = _input_of(actor)
        if ds is None:
            return None
        stamp = (ds.GetMTime(), tuple(np.round(Model._matrix(actor), 9).ravel()))
        m = self._models.get(key)
        if m is not None and m is not False and m.stamp == stamp:
            return m
        if m is False and self._models.get(key + "#") == stamp:
            return None
        try:
            with diag.timed("Navigation model of one object", slow=0.3, detail=lambda: f"{ds.GetNumberOfPoints():,} points, {ds.GetNumberOfCells():,} cells"):
                m = Model(actor)
        except Exception:
            self._models[key], self._models[key + "#"] = False, stamp
            return None
        self._models[key] = m
        return m

    def models(self):
        live = self.actors()
        out = []
        with diag.timed("Navigation models of the view", slow=0.5, detail=f"{len(live)} objects"):
            for a in live:
                m = self.model(a)
                if m is not None:
                    out.append((a, m))
        keep = {a.GetAddressAsString("") for a in live}
        for k in [k for k in self._models if k.rstrip("#") not in keep]:
            self._models.pop(k, None)
        return out

    # ---- picks
    def surface(self, x, y):
        return viewpick.pick_surface(self.plotter, x, y, wide=False)

    def nav_surface(self, x, y):
        r = self.surface(x, y)
        return tuple(r[0]) if r is not None else None

    def hidden(self, scr, world):
        """True when something is drawn in front of the world point `world`, which appears at the pixel `scr`."""
        r = self.surface(scr[0], scr[1])
        return navpivot.hidden_behind(self.plotter.camera, None if r is None else r[0], world, self.ed.size_fn()[1])

    def nearest_points(self, x, y, ms):
        P, who = [], []
        for a, m in ms:
            q = [m.wpts[m.corners]] if len(m.corners) else []
            if len(m.loose):
                q.append(m.pts[m.loose])
            q += [m.pts[[c[0], c[-1]]] for c in m.lines]
            if q:
                P.append(np.vstack(q))
        if not P:
            return None
        P = np.vstack(P)
        scr = viewpick.project_display(self.plotter, P)
        d = np.hypot(scr[:, 0] - x, scr[:, 1] - y)
        d[np.isnan(d)] = np.inf
        for i in np.argsort(d)[:TRIES]:
            if not np.isfinite(d[i]):
                break
            if not self.hidden(scr[i], P[i]):
                return float(d[i]), P[i]
        return None

    def nearest_edge(self, x, y, ms):
        A, B, who = [], [], []
        for a, m in ms:
            for ci, ch in enumerate(m.chains):
                if len(ch) >= 2:
                    A.append(m.wpts[ch[:-1]])
                    B.append(m.wpts[ch[1:]])
                    who += [(m, ci)] * (len(ch) - 1)
            for li, ln in enumerate(m.lines):
                A.append(m.pts[ln[:-1]])
                B.append(m.pts[ln[1:]])
                who += [(m, -1 - li)] * (len(ln) - 1)
        if not A:
            return None
        A, B = np.vstack(A), np.vstack(B)
        sa = viewpick.project_display(self.plotter, A)
        sb = viewpick.project_display(self.plotter, B)
        d = viewpick.seg_distance_px(np.array([x, y]), sa, sb)
        d[np.isnan(d)] = np.inf
        ab = sb - sa
        t = np.clip(np.einsum("ij,ij->i", np.array([x, y]) - sa, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-12), 0, 1)
        seen = set()
        for i in np.argsort(d):
            if not np.isfinite(d[i]) or len(seen) >= TRIES:
                break
            m, ci = who[i]
            if (id(m), ci) in seen:
                continue
            q = A[i] + (B[i] - A[i]) * t[i]
            s = sa[i] + ab[i] * t[i]
            if not self.hidden(s, q):
                return float(d[i]), (m, ci)
            seen.add((id(m), ci))
        return None

    def nearest_face(self, x, y, ms, rmax):
        by = {a.GetAddressAsString(""): m for a, m in ms}

        def probe(px, py):
            r = self.surface(px, py)
            return r

        hit = navpivot.ring_probe(x, y, rmax, probe, size=self.ed.size_fn())
        if hit is None:
            return None
        dist, (pt, actor, _cid) = hit
        m = by.get(actor.GetAddressAsString("")) if actor is not None else None
        if m is None or not len(m.patch):
            return dist, (None, -1, np.asarray(pt, float))
        tri = m.triangle_near(pt)
        if tri < 0:
            return dist, (None, -1, np.asarray(pt, float))
        return dist, (m, int(m.patch[tri]), np.asarray(pt, float))

    def nav_feature(self, x, y):
        ms = self.models()
        if not ms:
            return None
        W, H = self.ed.size_fn()
        pts = np.vstack([m.pts for a, m in ms])
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        if not navpivot.screen_box_overlaps(self.ed.to_screen(navpivot.box_corners([lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]])), (W, H)):
            return None                                           # nothing is in view at all
        diag = math.hypot(W, H)
        cands = []
        p = self.nearest_points(x, y, ms)
        if p is not None:
            cands.append((p[0], "point", navpivot.Feature("point", p[1], ("point", p[1]))))
        e = self.nearest_edge(x, y, ms)
        if e is not None:
            m, ci = e[1]
            cands.append((e[0], "edge", navpivot.Feature("edge", navpivot.bbox_centre(m.chain_points(ci)), ("edge", m, ci))))
        rmax = diag if not cands else min(diag, min(c[0] for c in cands) + navpivot.TIE_PX)
        f = self.nearest_face(x, y, ms, rmax)
        if f is not None:
            m, pid, pt = f[1]
            if m is None:
                cands.append((f[0], "face", navpivot.Feature("face", pt, ("point", pt))))
            else:
                cands.append((f[0], "face", navpivot.Feature("face", m.centre[pid], ("face", m, pid))))
        c = self.pick_by_reach(cands)
        return None if c is None else c[2]

    @staticmethod
    def pick_by_reach(cands):
        """As in the part window with the General selector: a point, else an edge, within the pick distance of the cursor wins even over a face the cursor is
        on; failing that the nearest on the screen (a tie within navpivot.TIE_PX goes to the point, then the edge, then the face)."""
        cands = [c for c in cands if c is not None]
        reach = view3d.pick_px("general")
        for kind in ("point", "edge"):
            near = [c for c in cands if c[1] == kind and c[0] <= reach]
            if near:
                return min(near, key=lambda c: c[0])
        return navpivot.choose(cands)

    # ---- drawing it
    def nav_show(self, feat):
        tag = feat.tag
        if tag is None:
            return
        if tag[0] == "point":
            self.layer.show_point(tag[1])
        elif tag[0] == "edge":
            m, ci = tag[1], tag[2]
            self.layer.show_lines(m.polyline(ci))
        elif tag[0] == "face":
            m, pid = tag[1], tag[2]
            cs = np.flatnonzero(m.patch == pid)
            if len(cs):
                patch = m.surf.extract_cells(cs)
                if not self.layer.show_outline(patch):          # a patch with no border (a closed smooth body): tint the whole of it
                    self.layer.show_fill(patch)

    def nav_hide(self):
        self.layer.clear()


def attach(plotter, say=None, ignore=None, user_style=True, cube=False):
    """Give a pyvista view the part window's mouse navigation (see the module text).  cube: also the part window's view cube (top right, with its arrows and Home).
    Returns the NavView (also kept in plotter._navview)."""
    return NavView(plotter, say=say, ignore=ignore, user_style=user_style, cube=cube)
