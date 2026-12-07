"""st_vo.py - how far the camera moved between two pictures, from what the pictures look like AND where the dots are (numpy and scipy only).

Matching dot clouds alone cannot tell how far a camera walked along a flat floor or sidewalk: every shift along the ground fits the dots equally well.  The pictures can: the dots
of picture A have distances, so each one can be moved to where picture B would see it for a guessed move, and the two pictures must look the same there.  This is a "direct" method:

    * the dots of A that sit on texture (not on a smooth wall or the sky) are picked, a few thousand, spread over the picture;
    * for a guessed move D, each one is carried into B's camera (the lens bends the rays: the fisheye is used as it is) and the brightness of B there is compared with the brightness
      of A at the dot;
    * the move is improved step by step (Gauss-Newton, a coarse picture first so that big moves are found, then finer ones), with weights that let the few things that moved by
      themselves (people walking by) count little;
    * the dot clouds are used at the same time: the dots of B must lie on the surfaces of the recent pictures' map (point to plane), which holds the camera at the right height and
      tilt and keeps the answer sane where a picture has no texture.

The brightness is compared after the picture's slow changes are taken away (a high-pass), so that a cloud passing or the camera's exposure changing does not matter much.
"""
import math

import numpy as np
from scipy import ndimage

import st_core as sc

LEVELS = 4                       # picture sizes used: full, half, quarter, eighth
PHOTO_POINTS = 3000              # dots used for the brightness comparison
CELL_PX = 32                     # dots are picked at most so many per square of this size, so that they are spread over the picture
MAX_THETA_DEG = 58.0             # dots seen farther than this from the camera's axis are not used (the lens is least sure there)
NU = 4.0                         # weights: a residual of k sigmas counts (nu + 1) / (nu + k^2) (heavy tails: a person walking by does not pull)
EPS = 1e-4                       # step used to find how a residual changes with the move
DAMPING = "marquardt"


def _gray(rgb):
    return (rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114).astype(np.float32) / 255.0


def _down(a):
    h, w = a.shape[0] // 2 * 2, a.shape[1] // 2 * 2
    a = a[:h, :w]
    return 0.25 * (a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2])


class Pyramid:
    """One picture as a stack of smaller and smaller copies (brightness with the slow part taken out, and its slopes)."""

    def __init__(self, rgb, levels=LEVELS):
        g = _gray(np.asarray(rgb))
        self.H, self.W = g.shape
        self.levels = []
        cur = g
        for l in range(levels):
            norm = cur - ndimage.gaussian_filter(cur, 6.0, mode="nearest")
            gy, gx = np.gradient(norm)
            self.levels.append((norm.astype(np.float32), gx.astype(np.float32), gy.astype(np.float32)))
            if l + 1 < levels:
                cur = _down(cur)

    def scale(self, level):
        return float(1 << level)


def _bilinear(arrs, uc, vc):
    """Values of the arrays (all the same size) at fractional places (uc = column, vc = row), edges held.  -> list of (N,) arrays, and inside (N,) bool."""
    h, w = arrs[0].shape
    inside = (uc >= 0) & (uc <= w - 1) & (vc >= 0) & (vc <= h - 1)
    u = np.clip(uc, 0, w - 1.001)
    v = np.clip(vc, 0, h - 1.001)
    u0 = u.astype(np.int64)
    v0 = v.astype(np.int64)
    fu = (u - u0).astype(np.float32)
    fv = (v - v0).astype(np.float32)
    i00 = v0 * w + u0
    out = []
    for a in arrs:
        f = a.ravel()
        out.append((f[i00] * (1 - fu) * (1 - fv) + f[i00 + 1] * fu * (1 - fv) + f[i00 + w] * (1 - fu) * fv + f[i00 + w + 1] * fu * fv))
    return out, inside


def pick_points(pyr, P, u, v, lens, n=PHOTO_POINTS):
    """The dots that will be compared: those on texture, spread over the picture.  -> indices into P."""
    g = pyr.levels[0][1][v, u] ** 2 + pyr.levels[0][2][v, u] ** 2
    ang = np.degrees(np.arctan2(np.hypot(P[:, 0], P[:, 1]), np.maximum(P[:, 2], 1e-6)))
    ok = (ang <= MAX_THETA_DEG) & (g > 1e-5)
    idx = np.flatnonzero(ok)
    if len(idx) <= n:
        return idx
    cell = (v[idx] // CELL_PX) * ((pyr.W + CELL_PX - 1) // CELL_PX) + (u[idx] // CELL_PX)
    order = np.lexsort((-g[idx], cell))
    cs = cell[order]
    start = np.flatnonzero(np.r_[True, cs[1:] != cs[:-1]])
    count = np.diff(np.r_[start, len(cs)])
    rank = np.arange(len(cs)) - np.repeat(start, count)
    ncell = len(start)
    per = max(1, int(math.ceil(n / ncell)))
    keep = order[rank < per]
    if len(keep) > n:
        keep = keep[np.argsort(-g[idx][keep])[:n]]
    return idx[keep]


class Photo:
    """The brightness comparison of picture B with picture A's dots."""

    def __init__(self, pyr_a, pyr_b, lens, X, u, v):
        self.pa, self.pb, self.lens = pyr_a, pyr_b, lens
        self.X = np.asarray(X, np.float64)
        self.u = np.asarray(u, np.float64)
        self.v = np.asarray(v, np.float64)
        self.ref = []
        for l in range(len(pyr_a.levels)):
            s = pyr_a.scale(l)
            (a,), _ins = _bilinear([pyr_a.levels[l][0]], (self.u + 0.5) / s - 0.5, (self.v + 0.5) / s - 0.5)
            self.ref.append(a.astype(np.float64))

    def _warp(self, D):
        Dinv = sc.inverse(D)
        Y = self.X @ Dinv[:3, :3].T + Dinv[:3, 3]
        uv, ok = self.lens.project(Y)
        ok &= Y[:, 2] > 0.05
        ang = np.degrees(np.arctan2(np.hypot(Y[:, 0], Y[:, 1]), np.maximum(Y[:, 2], 1e-6)))
        ok &= ang <= MAX_THETA_DEG + 4.0
        return uv, ok

    def residuals(self, D, level):
        """-> (r (N,), J (N,6), valid (N,)): brightness of B at the carried dot minus brightness of A at the dot; J = how r changes with a small move (turn, then shift) of B's camera."""
        s = self.pb.scale(level)
        img, gx, gy = self.pb.levels[level]
        uv, ok = self._warp(D)
        uc, vc = (uv[:, 0] + 0.5) / s - 0.5, (uv[:, 1] + 0.5) / s - 0.5
        (I, Gx, Gy), ins = _bilinear([img, gx, gy], uc, vc)
        valid = ok & ins
        r = I.astype(np.float64) - self.ref[level]
        J = np.empty((len(r), 6))
        for j in range(6):
            d = np.zeros(6)
            d[j] = EPS
            Dj = D @ sc.pose(sc.rot_exp(d[:3]), d[3:])
            uvj, _okj = self._warp(Dj)
            J[:, j] = (Gx * (uvj[:, 0] - uv[:, 0]) + Gy * (uvj[:, 1] - uv[:, 1])) / (EPS * s)
        return r, J, valid


class Geo:
    """The dot clouds' term: B's dots (thinned) must lie on the surfaces of the map near the camera."""

    def __init__(self, src, target, T_a, threshold):
        self.src = np.asarray(src, np.float64)
        self.target = target
        self.T_a = T_a
        self.threshold = float(threshold)

    def residuals(self, D):
        Tw = self.T_a @ D
        R = Tw[:3, :3]
        p = self.src @ R.T + Tw[:3, 3]
        d, idx = self.target.tree.query(p, k=1, distance_upper_bound=self.threshold)
        ok = np.isfinite(d)
        if int(ok.sum()) < sc.MIN_PAIRS:
            return np.zeros(0), np.zeros((0, 6)), 0
        i = idx[ok]
        self.target.prepare(i)
        use = self.target.flat[i]
        if int(use.sum()) < sc.MIN_PAIRS:
            return np.zeros(0), np.zeros((0, 6)), 0
        pp = p[ok][use]
        n = self.target.normal[i[use]]
        r = np.einsum("ij,ij->i", pp - self.target.pts[i[use]], n)
        sr = self.src[ok][use]
        nl = n @ R                                                        # R^T n for each: the normal in B's camera axes
        J = np.concatenate([np.cross(sr, nl), nl], axis=1)
        return r, J, int(use.sum())


def _scale(r, floor):
    """The size of a typical residual (robust: from the median |r|, so a few wild ones do not set it)."""
    return max(1.4826 * float(np.median(np.abs(r))), floor) if len(r) else floor


def _weights(r, sigma):
    return (NU + 1.0) / (NU + (r / sigma) ** 2)


def _loss(r, sigma):
    """Mean robust loss (Student-t): the cost that is made smaller; the same sigma must be used when two moves are compared."""
    if len(r) == 0:
        return 0.0
    return float(np.mean(0.5 * (NU + 1.0) * np.log1p((r / sigma) ** 2 / NU)))


SCHEDULE = ((3, 10), (2, 10), (1, 8), (0, 6))        # (picture size level, rounds): coarse first
SIGMA_P_FLOOR, SIGMA_G_FLOOR = 0.012, 0.015           # the smallest scales (brightness units, metres): the first guess of how well things match must not shrink to nothing
SIGMA_P_REF, SIGMA_G_REF = 0.03, 0.04                 # the scales used to compare two different answers


def align(D0, photo, geo, geo_weight=0.3, schedule=SCHEDULE):
    """Improves the move D (camera B in camera A's axes: a point in B's axes times D is the point in A's) from the guess D0.
    -> (D, info {"photo_n", "photo_sigma", "geo_pairs", "geo_sigma", "iters", "cost"}); cost is the answer's robust cost at fixed scales, to compare answers from different guesses."""
    D = np.array(D0, float)
    info = {"photo_n": 0, "photo_sigma": float("nan"), "geo_pairs": 0, "geo_sigma": float("nan"), "iters": 0, "cost": float("inf")}
    empty = (np.zeros(0), np.zeros((0, 6)))
    for level, rounds in schedule:
        damp = 1e-3
        sp = sg = None
        prev_cost, prev_D = None, D.copy()
        for _ in range(rounds):
            if photo is not None:
                r_p, J_p, valid = photo.residuals(D, level)
                r_p, J_p = r_p[valid], J_p[valid]
            else:
                r_p, J_p = empty
            if geo is not None:
                r_g, J_g, pairs = geo.residuals(D)
            else:
                (r_g, J_g), pairs = empty, 0
            if sp is None:
                sp = _scale(r_p, SIGMA_P_FLOOR)
                sg = _scale(r_g, SIGMA_G_FLOOR)
            cost = _loss(r_p, sp) + geo_weight * _loss(r_g, sg)
            if prev_cost is not None and cost > prev_cost:                     # worse than before: go back and take a smaller step
                D = prev_D.copy()
                damp = min(damp * 10.0, 1e4)
                prev_cost = None
                continue
            damp = max(damp / 3.0, 1e-7)
            H = np.zeros((6, 6))
            b = np.zeros(6)
            if len(r_p):
                a = (_weights(r_p, sp) / (sp * sp))[:, None]
                H += J_p.T @ (J_p * a) / len(r_p)
                b += J_p.T @ (a[:, 0] * r_p) / len(r_p)
            if len(r_g):
                a = geo_weight * (_weights(r_g, sg) / (sg * sg))[:, None]
                H += J_g.T @ (J_g * a) / len(r_g)
                b += J_g.T @ (a[:, 0] * r_g) / len(r_g)
            if not (len(r_p) or len(r_g)):
                break
            if DAMPING == "marquardt":                                          # each parameter is damped by its own curvature: the shifts (little curvature) are not frozen by the turns (a lot)
                H[np.diag_indices(6)] += damp * (np.diag(H) + 1e-9 * (np.trace(H) / 6.0 + 1e-9)) + 1e-12
            else:
                H[np.diag_indices(6)] += damp * (np.trace(H) / 6.0 + 1e-9) + 1e-12
            try:
                x = -np.linalg.solve(H, b)
            except np.linalg.LinAlgError:
                break
            prev_cost, prev_D = cost, D.copy()
            D = D @ sc.pose(sc.rot_exp(x[:3]), x[3:])
            info["iters"] += 1
            info.update(photo_n=int(len(r_p)), photo_sigma=float(_scale(r_p, 1e-4)), geo_pairs=int(pairs), geo_sigma=float(_scale(r_g, 1e-4)) if len(r_g) else float("nan"))
            if float(np.linalg.norm(x[3:])) < 1e-4 and float(np.linalg.norm(x[:3])) < 2e-5:
                break
    D = sc.orthonormal(D)
    if photo is not None:
        r_p, _J, valid = photo.residuals(D, 1)
        info["cost"] = _loss(r_p[valid], SIGMA_P_REF)
        if geo is not None:
            r_g, _J, _n = geo.residuals(D)
            info["cost"] += geo_weight * _loss(r_g, SIGMA_G_REF)
    return D, info


def align_multi(starts, photo, geo, geo_weight=0.3, schedule=SCHEDULE):
    """align() from several guesses; the answer with the smallest cost at fixed scales."""
    best = None
    for D0 in starts:
        D, info = align(D0, photo, geo, geo_weight, schedule)
        if best is None or info["cost"] < best[1]["cost"]:
            best = (D, info)
    return best


# =====================================================================================================================  a first guess from matched patches
MATCH_LEVEL = 2                  # the picture size the patches are looked for in (a quarter: 160 x 120)
MATCH_HALF = 4                   # patch is 9 x 9 there
MATCH_SEARCH = 14                # how far (in that size) a patch may have moved: +-14 px, 56 px in the full picture
MATCH_POINTS = 400
MATCH_MIN_NCC = 0.75
MATCH_MARGIN = 0.05              # the best place must beat the next best (4 px away) by this much


def match_motion(pyr_a, pyr_b, lens, X, u, v, prior=None, n=MATCH_POINTS):
    """A first guess of the move from where patches of picture A turn up in picture B: no guess of the move is needed, the patches are searched for in a window around where they were.
    X (N,3) the dots of A in A's camera axes, (u, v) their pixels in A.  The move that carries the dots to where their patches were found is fitted (robustly: patches on people walking
    by, or matched wrongly, are let go).  -> (D, n_inliers, median_error_px) or None when too few patches were found.  prior: a move to try as the other starting point of the fit."""
    from scipy import optimize
    from numpy.lib.stride_tricks import sliding_window_view
    lv = MATCH_LEVEL
    s = pyr_a.scale(lv)
    A, B = pyr_a.levels[lv][0], pyr_b.levels[lv][0]
    h, w = A.shape
    half, search = MATCH_HALF, MATCH_SEARCH
    side, span = 2 * half + 1, 2 * search + 1
    cu = np.rint((np.asarray(u, float) + 0.5) / s - 0.5).astype(np.int64)
    cv = np.rint((np.asarray(v, float) + 0.5) / s - 0.5).astype(np.int64)
    idx = np.flatnonzero((cu >= half) & (cu < w - half) & (cv >= half) & (cv < h - half))
    if len(idx) < 30:
        return None
    if len(idx) > n:
        idx = idx[np.linspace(0, len(idx) - 1, n).astype(np.int64)]
    pad = half + search
    Bp = np.pad(B, pad)
    Bm = ndimage.uniform_filter(Bp, side)
    Bs = np.sqrt(np.maximum(ndimage.uniform_filter(Bp * Bp, side) - Bm * Bm, 1e-9))
    found_i, found_uv = [], []
    for i in idx:
        x0, y0 = int(cu[i]), int(cv[i])
        p = A[y0 - half:y0 + half + 1, x0 - half:x0 + half + 1].astype(np.float64)
        p = p - p.mean()
        pn = float(np.sqrt((p * p).sum()))
        if pn < 0.03:
            continue
        reg = Bp[y0:y0 + span + side - 1, x0:x0 + span + side - 1]
        win = sliding_window_view(reg, (side, side)).reshape(span * span, side * side)
        cc = win @ p.ravel().astype(np.float32)
        sd = Bs[y0 + half:y0 + half + span, x0 + half:x0 + half + span].ravel()
        ncc = (cc / (sd * side * pn)).reshape(span, span)
        k = int(np.argmax(ncc))
        py, px = divmod(k, span)
        peak = float(ncc[py, px])
        if peak < MATCH_MIN_NCC or py in (0, span - 1) or px in (0, span - 1):
            continue
        masked = ncc.copy()
        masked[max(0, py - 2):py + 3, max(0, px - 2):px + 3] = -1.0
        if peak - float(masked.max()) < MATCH_MARGIN:
            continue
        dx = dy = 0.0                                                      # parabola through the peak and its neighbours: a place between pixels
        den = ncc[py, px - 1] - 2 * peak + ncc[py, px + 1]
        if den < -1e-9:
            dx = 0.5 * (ncc[py, px - 1] - ncc[py, px + 1]) / den
        den = ncc[py - 1, px] - 2 * peak + ncc[py + 1, px]
        if den < -1e-9:
            dy = 0.5 * (ncc[py - 1, px] - ncc[py + 1, px]) / den
        bu = x0 + (px - search) + dx
        bv = y0 + (py - search) + dy
        found_i.append(i)
        found_uv.append(((bu + 0.5) * s - 0.5, (bv + 0.5) * s - 0.5))
    if len(found_i) < 20:
        return None
    Xf = np.asarray(X, np.float64)[found_i]
    m = np.asarray(found_uv, np.float64)

    def resid(x):
        Di = sc.inverse(sc.pose(sc.rot_exp(x[:3]), x[3:]))
        Y = Xf @ Di[:3, :3].T + Di[:3, 3]
        uv, ok = lens.project(Y)
        r = uv - m
        r[~ok] = 60.0
        return r.ravel()

    starts = [np.zeros(6)]
    if prior is not None:
        starts.append(np.concatenate([sc.rot_log(prior[:3, :3]), prior[:3, 3]]))
    best = None
    for x0 in starts:
        try:
            sol = optimize.least_squares(resid, x0, loss="soft_l1", f_scale=3.0, max_nfev=60)
            err = np.hypot(*sol.fun.reshape(-1, 2).T)
            keep = err < 5.0
            if int(keep.sum()) >= 20:                                       # the same fit again with only the patches that agree
                Xk, mk = Xf[keep], m[keep]

                def resid2(x, Xk=Xk, mk=mk):
                    Di = sc.inverse(sc.pose(sc.rot_exp(x[:3]), x[3:]))
                    Y = Xk @ Di[:3, :3].T + Di[:3, 3]
                    uv, ok = lens.project(Y)
                    r = uv - mk
                    r[~ok] = 60.0
                    return r.ravel()
                sol = optimize.least_squares(resid2, sol.x, loss="soft_l1", f_scale=1.5, max_nfev=60)
            err = np.hypot(*resid(sol.x).reshape(-1, 2).T)
            inl = int((err < 2.0).sum())
            score = inl - 0.2 * float(np.median(err))
            if best is None or score > best[0]:
                best = (score, sol.x, inl, float(np.median(err)))
        except (ValueError, np.linalg.LinAlgError):
            continue
    if best is None:
        return None
    return sc.pose(sc.rot_exp(best[1][:3]), best[1][3:]), best[2], best[3]
