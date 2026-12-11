"""Picking from the picture of the view (VW-10 phase 3, VW-11).

The outline layer (outlines.py) already draws the model off-screen with one flat colour per face and keeps the depth, so for a view that stands
still it knows, for every pixel, which face is drawn there and how far away it is.  A PickView answers the questions a click or a hover asks from
that picture instead of from hit boxes and rays:

    face_at / face_near   the face drawn at the pixel (near: the nearest one within a few pixels, for a click just beside a thin part)
    point_at              the point of that face in space (the pixel and its depth, unprojected)
    visible(points)       which points of space can be seen (are not behind something drawn in front of them)
    nearest_point         the nearest corner to the cursor on the screen that can be seen
    nearest_edge          the nearest edge to the cursor on the screen: the nearest point of it that can be seen, in pixels

Everything is in window pixels, origin at the bottom left, the same numbers a click gives.  The picture is at most a few times larger than the window
(outlines.hi_scale); the maths below goes through both sizes.  No Qt or VTK is needed to use one (the camera matrix is given), so it is easy to test.
"""
import math

import numpy as np

import outlines

FACE_REACH_PX = 3.0        # a click this close to a face (but not on it) still takes it: the edge of a thin part is not a needle to hit
SEE_TOL_PX = 2.5           # a point this many pixels' worth of depth behind the picture's surface still counts as on it (the picture has a depth bias)
SEE_RADIUS_PX = 1.0        # a point can be seen when something around it (this many window pixels) is not in front of it: a silhouette is not a wall
MAX_SAMPLES = 96           # samples along one segment of an edge when the nearest visible point of it is looked for
CAND_CAP = 16              # at most this many edges are looked into per pick


class EdgeSet:
    """The polylines of a part's edges in one array, so that one pick looks at all of them at once.
    EdgeSet(polys): .pts (all points), .seg_a / .seg_b (indices of the two ends of each segment), .owner (the edge each segment belongs to)."""

    def __init__(self, polys):
        pts, a, b, own, off = [], [], [], [], 0
        for k, p in enumerate(polys):
            p = np.asarray(p, float).reshape(-1, 3)
            pts.append(p)
            n = len(p)
            if n >= 2:
                a.append(np.arange(off, off + n - 1))
                b.append(np.arange(off + 1, off + n))
                own.append(np.full(n - 1, k))
            off += n
        self.n = len(polys)
        self.pts = np.vstack(pts) if pts else np.zeros((0, 3))
        self.seg_a = np.concatenate(a) if a else np.zeros(0, int)
        self.seg_b = np.concatenate(b) if b else np.zeros(0, int)
        self.owner = np.concatenate(own) if own else np.zeros(0, int)


class PickView:
    """What the picture of one still view can answer.  PickView(F, zb, clip, win, matrix, ...) - F (H, W) face number per picture pixel (-1 = none), zb the
    window depth (0 near .. 1 far), clip the (near, far) the picture was taken with, win the (w, h) of the window, matrix the 4x4 that took points of space to
    the picture (the camera's composite projection with that clip).  PickView.make(camera, last) builds one from a VTK camera and OutlineLayer.last."""

    def __init__(self, F, zb, clip, win, matrix, fovy=30.0, parallel=False, parallel_scale=1.0, eye=None, forward=None):
        self.F, self.zb = F, zb
        self.H, self.W = F.shape
        self.win = (float(win[0]), float(win[1]))
        self.sx, self.sy = self.W / self.win[0], self.H / self.win[1]
        self.M = np.asarray(matrix, float)
        self.Minv = np.linalg.inv(self.M)
        self.eye = None if eye is None else np.asarray(eye, float)
        self.fwd = None if forward is None else np.asarray(forward, float)
        self.fovy, self.parallel, self.pscale = float(fovy), bool(parallel), float(parallel_scale)
        self._thr = outlines._thresholds(clip, fovy, parallel_scale, parallel, self.H, 1.0)       # depth per picture pixel of tilt, see outlines.py

    @classmethod
    def make(cls, camera, last):
        from vtkmodules.vtkRenderingCore import vtkCamera
        F, zb, clip, win = last
        c = vtkCamera()
        c.DeepCopy(camera)
        c.SetClippingRange(float(clip[0]), float(clip[1]))
        H, W = F.shape
        m = c.GetCompositeProjectionTransformMatrix(W / float(H), -1, 1)
        M = np.array([[m.GetElement(i, j) for j in range(4)] for i in range(4)])
        pos, foc = np.array(c.GetPosition()), np.array(c.GetFocalPoint())
        fwd = foc - pos
        fwd = fwd / max(1e-12, float(np.linalg.norm(fwd)))
        return cls(F, zb, clip, win, M, c.GetViewAngle(), bool(c.GetParallelProjection()), c.GetParallelScale(), pos, fwd)

    # ---- the picture
    def _cell(self, u, v):
        c = int(math.floor(float(u) * self.sx))
        r = int(math.floor(float(v) * self.sy))
        return min(max(r, 0), self.H - 1), min(max(c, 0), self.W - 1)

    def inside(self, x, y):
        return 0.0 <= x < self.win[0] and 0.0 <= y < self.win[1]

    def face_at(self, x, y):
        """Number of the face drawn at the pixel, or -1."""
        if not self.inside(x, y):
            return -1
        r, c = self._cell(x, y)
        return int(self.F[r, c])

    def depth_at(self, x, y):
        r, c = self._cell(x, y)
        return float(self.zb[r, c])

    def _nearest(self, x, y, cx, cy, half):
        """The picture pixel with a face that is nearest the point (x, y), looked for in the square of half-size `half` (window pixels) around (cx, cy):
        (distance in window pixels, face, u, v of the pixel's middle) or None."""
        R = int(math.ceil(half * max(self.sx, self.sy))) + 1
        r0, c0 = self._cell(cx, cy)
        r_lo, c_lo = max(0, r0 - R), max(0, c0 - R)
        sub = self.F[r_lo:r0 + R + 1, c_lo:c0 + R + 1]
        ys, xs = np.nonzero(sub >= 0)
        if not len(ys):
            return None
        uc = (xs + c_lo + 0.5) / self.sx
        vc = (ys + r_lo + 0.5) / self.sy
        d = np.hypot(uc - x, vc - y)
        i = int(np.argmin(d))
        return float(d[i]), int(sub[ys[i], xs[i]]), float(uc[i]), float(vc[i])

    def face_near(self, x, y, reach=FACE_REACH_PX):
        """(face, distance in pixels, u, v) of the face at the pixel, else of the nearest face within `reach` pixels of it; None when there is none."""
        f = self.face_at(x, y)
        if f >= 0:
            return f, 0.0, float(x), float(y)
        if reach <= 0:
            return None
        got = self._nearest(x, y, x, y, reach)
        if got is None or got[0] > reach:
            return None
        return got[1], got[0], got[2], got[3]

    def faces_within(self, x, y, reach):
        """The numbers of the faces drawn within `reach` pixels of (x, y)."""
        R = int(math.ceil(reach * max(self.sx, self.sy))) + 1
        r0, c0 = self._cell(x, y)
        r_lo, c_lo = max(0, r0 - R), max(0, c0 - R)
        sub = self.F[r_lo:r0 + R + 1, c_lo:c0 + R + 1]
        ys, xs = np.nonzero(sub >= 0)
        if not len(ys):
            return set()
        d = np.hypot((xs + c_lo + 0.5) / self.sx - x, (ys + r_lo + 0.5) / self.sy - y)
        return set(int(v) for v in np.unique(sub[ys[d <= reach], xs[d <= reach]]))

    def face_nearest(self, x, y, rmax):
        """(distance in pixels, face, u, v) of the face drawn nearest the cursor out to `rmax` pixels (the middle button's 'nearest thing on the screen');
        a close search first, then a coarse one over the whole picture that is refined where it found something."""
        near = min(float(rmax), 24.0)
        got = self._nearest(x, y, x, y, near)
        if got is not None and got[0] <= near:
            return got
        if rmax <= near:
            return None
        k = max(2, int(round(self.sx * 6)))
        coarse = self.F[k // 2::k, k // 2::k]
        ys, xs = np.nonzero(coarse >= 0)
        if not len(ys):
            return None
        uc = (xs * k + k // 2 + 0.5) / self.sx
        vc = (ys * k + k // 2 + 0.5) / self.sy
        d = np.hypot(uc - x, vc - y)
        i = int(np.argmin(d))
        got = self._nearest(x, y, float(uc[i]), float(vc[i]), 2.0 * k / self.sx)
        if got is None or got[0] > rmax:
            return None
        return got

    # ---- space <-> picture
    def project(self, P):
        """(window pixels (N, 2), window depth (N,), clip w (N,)) of points of space; NaN for a point behind the camera."""
        P = np.asarray(P, float).reshape(-1, 3)
        hom = np.hstack([P, np.ones((len(P), 1))]) @ self.M.T
        w = hom[:, 3]
        with np.errstate(divide="ignore", invalid="ignore"):
            x, y, z = hom[:, 0] / w, hom[:, 1] / w, hom[:, 2] / w
        S = np.stack([(x + 1) * 0.5 * self.win[0], (y + 1) * 0.5 * self.win[1]], axis=1)
        zw = (z + 1) * 0.5
        bad = ~(w > 1e-12)
        S[bad] = np.nan
        zw[bad] = np.nan
        return S, zw, w

    def unproject(self, u, v, z):
        """The point of space at window pixel (u, v) and window depth z."""
        p = self.Minv @ np.array([2.0 * u / self.win[0] - 1.0, 2.0 * v / self.win[1] - 1.0, 2.0 * z - 1.0, 1.0])
        return p[:3] / p[3]

    def point_at(self, x, y):
        """The point of space on the surface drawn at the pixel, or None where nothing is drawn."""
        if self.face_at(x, y) < 0:
            return None
        return self.unproject(x, y, self.depth_at(x, y))

    def depth_of(self, P):
        """How far in front of the eye (along the view direction) the point is."""
        return float((np.asarray(P, float) - self.eye) @ self.fwd)

    def world_per_pixel(self, P):
        """How much of space one window pixel covers at the depth of the point."""
        if self.parallel or self.eye is None:
            return 2.0 * self.pscale / self.win[1]
        return 2.0 * max(self.depth_of(P), 1e-9) * math.tan(math.radians(self.fovy) / 2.0) / self.win[1]

    def nearer(self, A, B, margin_px=SEE_TOL_PX):
        """Is point A closer to the viewer than point B by more than margin_px pixels' worth (measured along the view direction)?  The picture's depth is
        biased a little so that lines show over faces (the point_at of a face lies a few pixels' worth behind it), so a plane through a face is not nearer."""
        if self.eye is None:
            return False
        return self.depth_of(A) < self.depth_of(B) - margin_px * self.world_per_pixel(B)

    def visible(self, P, tol_px=SEE_TOL_PX, radius_px=SEE_RADIUS_PX):
        """Which of the points (N, 3) can be seen: they are in the window and something drawn around them (within radius_px) is not in front of them
        by more than tol_px pixels' worth of depth.  A point behind the body it belongs to is hidden; one on a silhouette or on a face is not."""
        P = np.asarray(P, float).reshape(-1, 3)
        S, z, _w = self.project(P)
        ok = np.isfinite(z) & (S[:, 0] >= 0) & (S[:, 0] < self.win[0]) & (S[:, 1] >= 0) & (S[:, 1] < self.win[1])
        out = np.zeros(len(P), bool)
        if not ok.any():
            return out
        idx = np.nonzero(ok)[0]
        c0 = np.floor(S[idx, 0] * self.sx).astype(int)
        r0 = np.floor(S[idx, 1] * self.sy).astype(int)
        R = int(math.ceil(radius_px * max(self.sx, self.sy)))
        zmax = np.full(len(idx), -np.inf)
        for dy in range(-R, R + 1):
            rr = np.clip(r0 + dy, 0, self.H - 1)
            for dx in range(-R, R + 1):
                cc = np.clip(c0 + dx, 0, self.W - 1)
                zz = np.where(self.F[rr, cc] >= 0, self.zb[rr, cc], 1.0)
                zmax = np.maximum(zmax, zz)
        tol = tol_px * self.sy * self._thr(z[idx])
        out[idx] = z[idx] - tol <= zmax
        return out

    # ---- corners and edges
    def nearest_point(self, P, x, y, reach, cap=8):
        """(index, distance in pixels) of the nearest of the points (N, 3) to the cursor on the screen, within `reach` pixels, that can be seen; None
        when there is none."""
        P = np.asarray(P, float).reshape(-1, 3)
        if not len(P):
            return None
        S, _z, _w = self.project(P)
        d = np.hypot(S[:, 0] - x, S[:, 1] - y)
        d[~np.isfinite(d)] = np.inf
        idx = np.nonzero(d <= reach)[0]
        if not len(idx):
            return None
        idx = idx[np.argsort(d[idx], kind="stable")][:cap]
        vis = self.visible(P[idx])
        for k in range(len(idx)):
            if vis[k]:
                return int(idx[k]), float(d[idx[k]])
        return None

    def nearest_visible_point(self, P, x, y):
        """Like nearest_point with no limit: (index, distance in pixels) of the nearest point on the screen that can be seen."""
        P = np.asarray(P, float).reshape(-1, 3)
        if not len(P):
            return None
        S, _z, _w = self.project(P)
        d = np.hypot(S[:, 0] - x, S[:, 1] - y)
        d[~np.isfinite(d)] = np.inf
        d[~self.visible(P)] = np.inf
        i = int(np.argmin(d))
        return None if not np.isfinite(d[i]) else (i, float(d[i]))

    def _segment(self, P, es, si, S, wcl, c, reach):
        """(distance in pixels, point of space) of the nearest point to the cursor c, on segment si of the set, that can be seen and is within reach."""
        a, b = S[es.seg_a[si]], S[es.seg_b[si]]
        d = b - a
        A = float(d @ d)
        if A < 1e-12:
            return None
        f = a - c
        s0 = min(1.0, max(0.0, -float(f @ d) / A))
        if math.isinf(reach):
            s1, s2 = 0.0, 1.0
        else:
            B = 2.0 * float(f @ d)
            disc = B * B - 4.0 * A * (float(f @ f) - reach * reach)
            if disc < 0:
                return None
            r = math.sqrt(disc)
            s1, s2 = max(0.0, (-B - r) / (2.0 * A)), min(1.0, (-B + r) / (2.0 * A))
            if s1 > s2:
                return None
        n = int(min(MAX_SAMPLES, max(3, math.ceil(math.sqrt(A) * (s2 - s1)) + 2)))
        s = np.linspace(s1, s2, n)
        if s1 <= s0 <= s2:
            s = np.unique(np.append(s, s0))
        wa, wb = float(wcl[es.seg_a[si]]), float(wcl[es.seg_b[si]])
        t = s * wa / (wb * (1.0 - s) + s * wa)                     # screen fraction -> fraction along the edge in space (perspective-correct)
        Pa, Pb = P[es.seg_a[si]], P[es.seg_b[si]]
        W3 = Pa + (Pb - Pa) * t[:, None]
        pos = a + d * s[:, None]
        dist = np.hypot(pos[:, 0] - c[0], pos[:, 1] - c[1])
        keep = np.nonzero(dist <= reach)[0]
        if not len(keep):
            return None
        keep = keep[np.argsort(dist[keep], kind="stable")]
        vis = self.visible(W3[keep])
        for k, ok in zip(keep, vis):
            if ok:
                return float(dist[k]), W3[k]
        return None

    def nearest_edge(self, es, x, y, reach, pts=None, cap=CAND_CAP):
        """(edge number, distance in pixels, point of space) of the edge of the EdgeSet nearest the cursor on the screen: the nearest point of it that can be
        seen, within `reach` pixels (math.inf: no limit).  pts: the set's points somewhere else (a part moved in an assembly); None when there is none."""
        if not len(es.seg_a):
            return None
        P = es.pts if pts is None else np.asarray(pts, float)
        S, _z, wcl = self.project(P)
        a, b = S[es.seg_a], S[es.seg_b]
        c = np.array([float(x), float(y)])
        d = b - a
        A = np.einsum("ij,ij->i", d, d)
        s0 = np.clip(-np.einsum("ij,ij->i", a - c, d) / np.maximum(A, 1e-12), 0.0, 1.0)
        q = a + d * s0[:, None]
        dist = np.hypot(q[:, 0] - x, q[:, 1] - y)
        dist[~np.isfinite(dist)] = np.inf
        close = np.nonzero(dist <= reach)[0]
        if not len(close):
            return None
        own = es.owner[close]
        order = np.argsort(dist[close], kind="stable")
        seen, cands = set(), []
        for k in order:
            o = int(own[k])
            if o not in seen:
                seen.add(o)
                cands.append(o)
                if len(cands) >= cap:
                    break
        best = None
        for o in cands:
            segs = close[own == o]
            for si in segs[np.argsort(dist[segs], kind="stable")][:6]:
                got = self._segment(P, es, int(si), S, wcl, c, reach)
                if got is not None and (best is None or got[0] < best[1]):
                    best = (o, got[0], got[1])
        return best
