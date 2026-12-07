"""st_core.py - the maths of SLAM testing (numpy and scipy only: no Qt).

The pictures of a dataset come with LiDAR dots that have already been corrected with the IMU (the backfill) and drawn into the picture: every dot is a pixel of the depth image with a
distance.  There is no IMU and there are no raw points left, so everything here works from those dots alone.

    1. DOTS TO 3D      every dot is a pixel; the lens (from the calibration file) says which way that pixel looks, the distance says how far: a point in the camera's own axes.
    2. TRACK           the pictures of one recording are placed one after the other: the points of a picture are moved (turned and shifted) until they lie on the surfaces of the
                       last few pictures (point to plane, ICP, the way the Scan map add-on does it, with the rig taken to keep the speed it had).  That gives where the camera was
                       at every picture, and how well each picture was matched.
    3. FUSE            with the places known, the points of all the pictures are put into one map of small cubes (voxels): for each cube how many points, where they are on
                       average, how far apart they are, the colour of the pictures there, and when it was first and last seen.
    4. LOOK            from any picture's place the map is drawn back into that picture: each map cube is a dot with a distance, hidden when a nearer cube is in front of it.  Those
                       dots are interpolated the way the Trainer interpolates a picture's own dots, which gives the heat map "from more SLAM data", and each carries a confidence.

What this is not: there is no IMU, no loop closing (coming back to a place does not tidy the path), and moving things (a person walking by) are not told from still ones except by
being seen only once.  The map is in the axes of the first picture.
"""
import json
import math
import os
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, asdict

import numpy as np
from scipy.spatial import cKDTree

import lidar_calib as lc

_OFF = 1 << 20                      # voxel numbers are packed into one integer, 21 bits each
MIN_PAIRS = 40                      # fewer matched points than this and a picture is "lost"
MIN_SHARE = 0.08                    # ... and so are fewer than this share of its thinned points
THRESHOLD_MIN, THRESHOLD_MAX = 0.20, 1.5     # how far (m) a point may be from the map and still be matched
NEIGHBOURS = 10                     # map points looked at to work out which way the surface faces at a point
FLAT_RATIO = 0.1                    # a surface is flat enough where its thinnest direction holds less than this share of the spread of the next one (variances)
MIN_SPREAD = 0.03                   # ... and the points around must be spread by at least this much (m) in two directions
MERGE_EVERY = 120                   # pictures between merges of the map's buffer
MATCH_MIN_INLIERS = 15              # patches that must agree before the matched move is tried as a starting point
SCHEMA = 2
ENGINE = 3                         # changes when the way pictures are placed changes: a saved run made by another engine is not reused
FREE = 3                           # changes when the way cubes are counted as "seen through" changes: a saved map made with another one is made again (the placed pictures are kept)
FREE_RAYS = 400                    # dots of a picture whose rays are followed through the map (spread evenly over the picture)
FREE_STEP = 0.9                    # a ray is looked at every this many cubes along its length
FREE_MARGIN = 2.0                  # a ray stops this many cubes (or 5 % of its length, if that is more) before its dot, so the dot's own cube and its neighbours are not "seen through"
FREE_GUARD = 2.0                   # a look through a cube counts as "later" (or "earlier") only when it is at least this many LiDAR windows (window_s) after the last (before the first) picture that touched it
FREE_TOL = 2.0                     # a ray is trusted where it cannot be off by more than this many cubes: the dots of a picture were measured over a second or so, from places the rig has since left
MOVING_MIN = 3.0                   # a cube is called moving only when at least this many pictures saw through it, before it first appeared or after it was last seen ...
MOVING_RATIO = 0.5                 # ... and the pictures that saw through it were at least this share of the pictures that touched it


# =====================================================================================================================  settings
@dataclass
class Params:
    step: int = 2                   # one picture in this many is used to place the camera (pictures between are placed by interpolation)
    start: int = 0                  # the first picture of the recording to use (0 = the first)
    end: int = 0                    # one past the last (0 = to the end)
    min_range: float = 0.4          # dots nearer than this (m) are left out (the rig, the person holding it)
    max_range: float = 10.0         # dots farther than this (m) are left out
    match_voxel: float = 0.12       # the points used to place a picture are thinned to one per cube of this size (m)
    local_frames: int = 24          # a picture is placed on the last this many pictures used
    local_voxel: float = 0.10       # ... thinned to one point per cube of this size
    iterations: int = 25            # at most this many rounds of matching for one picture
    use_images: bool = True         # also place pictures by what they look like (needed on flat ground: the dots alone cannot tell how far the camera walked)
    photo_points: int = 3000        # dots compared between two pictures
    geo_weight: float = 0.3         # how much the dot clouds count beside the pictures' brightness (0 = pictures only)
    map_voxel: float = 0.08         # the fused map keeps one cube of this size (m)
    window_s: float = 1.0           # seconds of LiDAR in one picture: two sightings closer than this in time are the same LiDAR points, not two looks
    ray_slack_s: float = -1.0       # seconds of LiDAR whose rig motion the see-through check allows for: -1 = window_s; 0 = the dots of a picture were all measured at the picture's own instant

    def checked(self):
        p = Params(**{k: v for k, v in self.__dict__.items() if k in Params.__dataclass_fields__})
        p.step = int(min(max(p.step, 1), 64))
        p.start = int(max(p.start, 0))
        p.end = int(max(p.end, 0))
        p.max_range = float(min(max(p.max_range, 1.0), 100.0))
        p.min_range = float(min(max(p.min_range, 0.02), p.max_range / 2))
        p.match_voxel = float(min(max(p.match_voxel, 0.02), 2.0))
        p.local_frames = int(min(max(p.local_frames, 2), 400))
        p.local_voxel = float(min(max(p.local_voxel, 0.02), 2.0))
        p.iterations = int(min(max(p.iterations, 1), 200))
        p.use_images = bool(p.use_images)
        p.photo_points = int(min(max(p.photo_points, 200), 20000))
        p.geo_weight = float(min(max(p.geo_weight, 0.0), 10.0))
        p.map_voxel = float(min(max(p.map_voxel, 0.02), 1.0))
        p.window_s = float(min(max(p.window_s, 0.05), 10.0))
        p.ray_slack_s = float(min(max(p.ray_slack_s, -1.0), 10.0))
        return p

    def track_key(self):
        p = self.checked()
        d = {k: getattr(p, k) for k in ("step", "start", "end", "min_range", "max_range", "match_voxel", "local_frames", "local_voxel", "iterations",
                                        "use_images", "photo_points", "geo_weight")}
        d["engine"] = ENGINE
        return d

    def map_key(self):
        p = self.checked()
        d = p.track_key()
        d.update({"map_voxel": p.map_voxel, "window_s": p.window_s, "ray_slack_s": p.ray_slack_s, "free": FREE})
        return d


# =====================================================================================================================  the lens
def lens_id(lens):
    return lc.lens_id(lens)


def load_lens(path):
    """(lens, words) from a calibration file of the Gimble: gimble_calibration.json, a lens file (camera_lens.json) or the older camera_intrinsics.json.  ValueError with a sentence."""
    path = os.fspath(path)
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except OSError:
        raise ValueError(f"The file is not there: {path}") from None
    except ValueError:
        raise ValueError(f"{os.path.basename(path)} is not a calibration file (it is not text of the Gimble's kind)") from None
    if not isinstance(d, dict):
        raise ValueError(f"{os.path.basename(path)} is not a calibration file")
    if d.get("format") == lc.FORMAT or isinstance(d.get("lens"), dict):
        cal = lc.load_file(path) if d.get("format") == lc.FORMAT else lc.parse(d, os.path.basename(path))
        lens = cal.lens
        what = "calibration " + (cal.note or cal.id or os.path.basename(path))
    elif "camera_matrix" in d and ("distortion_coefficients" in d or "distortion" in d):
        dd = dict(d)
        if "resolution" not in dd and "image_size" not in dd:
            dd["image_size"] = [640, 480]
        lens = lc.lens_from_json(dd)
        what = "lens " + os.path.basename(path)
    else:
        raise ValueError(f"{os.path.basename(path)} has no lens in it: choose gimble_calibration.json from the Gimble's settings folder")
    sw, sh = lens.size
    return lens, f"{lens.model} lens, {sw}x{sh}, focal length {lens.K[0, 0]:.0f} px ({what})"


class RayGrid:
    """Which way every pixel of a W x H picture looks (unit rays, camera axes: x right, y down, z forward) and whether the lens knows that pixel."""

    def __init__(self, lens, W, H):
        sw, sh = lens.size
        if abs((sw / sh) / (W / H) - 1.0) > lc.ASPECT_TOL:
            raise ValueError(f"the pictures are {W}x{H}, not the shape of the lens in the calibration ({sw}x{sh})")
        self.lens = lens.scaled_to(W, H)
        self.W, self.H = int(W), int(H)
        rays = np.empty((H, W, 3), np.float32)
        ok = np.empty((H, W), bool)
        cols = np.arange(W, dtype=float)
        step = max(1, 200_000 // W)
        for y0 in range(0, H, step):
            rows = np.arange(y0, min(H, y0 + step), dtype=float)
            uu, vv = np.meshgrid(cols, rows)
            r, o = self.lens.unproject(np.column_stack([uu.ravel(), vv.ravel()]))
            rays[y0:y0 + len(rows)] = r.reshape(len(rows), W, 3)
            ok[y0:y0 + len(rows)] = o.reshape(len(rows), W)
        ok &= rays[:, :, 2] > 1e-3
        self.rays, self.ok = rays, ok
        self.focal = float(self.lens.K[0, 0])

    def points(self, depth_mm, min_range, max_range):
        """The dots of a depth image as points of the camera's axes.  -> (points (N,3) float32, u (N,), v (N,), z (N,) metres along the axis).  Dots the lens has no ray for are left out."""
        v, u = np.nonzero(depth_mm)
        if not len(v):
            e = np.zeros(0)
            return np.zeros((0, 3), np.float32), e.astype(np.int64), e.astype(np.int64), e.astype(np.float32)
        ok = self.ok[v, u]
        v, u = v[ok], u[ok]
        z = depth_mm[v, u].astype(np.float32) / 1000.0
        r = self.rays[v, u]
        p = r * (z / r[:, 2])[:, None]
        d = np.linalg.norm(p, axis=1)
        keep = (d >= min_range) & (d <= max_range)
        return p[keep].astype(np.float32), u[keep].astype(np.int64), v[keep].astype(np.int64), z[keep]


# =====================================================================================================================  turns and moves
def skew(w):
    return np.array([[0.0, -w[2], w[1]], [w[2], 0.0, -w[0]], [-w[1], w[0], 0.0]])


def rot_exp(w):
    w = np.asarray(w, float)
    a = float(np.linalg.norm(w))
    if a < 1e-12:
        return np.eye(3) + skew(w)
    K = skew(w / a)
    return np.eye(3) + math.sin(a) * K + (1.0 - math.cos(a)) * (K @ K)


def rot_log(R):
    c = (np.trace(R) - 1.0) / 2.0
    a = math.acos(min(1.0, max(-1.0, c)))
    if a < 1e-9:
        return np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]]) / 2.0
    if math.pi - a < 1e-5:
        B = (R + np.eye(3)) / 2.0
        k = int(np.argmax(np.diag(B)))
        v = B[:, k] / math.sqrt(max(B[k, k], 1e-12))
        return v / np.linalg.norm(v) * a
    return a / (2.0 * math.sin(a)) * np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])


def rot_angle(R):
    return math.acos(min(1.0, max(-1.0, (np.trace(R) - 1.0) / 2.0)))


def pose(R, t):
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = t
    return T


def orthonormal(T):
    U, _s, Vt = np.linalg.svd(T[:3, :3])
    R = U @ Vt
    if np.linalg.det(R) < 0:
        U[:, 2] *= -1.0
        R = U @ Vt
    out = np.array(T, float)
    out[:3, :3] = R
    return out


def inverse(T):
    R = T[:3, :3]
    out = np.eye(4)
    out[:3, :3] = R.T
    out[:3, 3] = -R.T @ T[:3, 3]
    return out


def transform(T, pts):
    return pts @ T[:3, :3].T + T[:3, 3]


def move_part(delta, s):
    """The move `delta` taken `s` times as far (s = 1 is delta): the turn by its rotation vector, the shift in proportion."""
    return pose(rot_exp(rot_log(delta[:3, :3]) * s), delta[:3, 3] * s)


def slerp_pose(Ta, Tb, f):
    """The pose a fraction f of the way from Ta to Tb (a turn along the shortest way, a shift along the straight line)."""
    d = inverse(Ta) @ Tb
    R = Ta[:3, :3] @ rot_exp(rot_log(d[:3, :3]) * f)
    t = Ta[:3, 3] * (1 - f) + Tb[:3, 3] * f
    return pose(R, t)


# =====================================================================================================================  voxels
def voxel_keys(p, size):
    ij = np.floor(np.asarray(p, np.float64) / size).astype(np.int64) + _OFF
    ij = np.clip(ij, 0, 2 * _OFF - 1)
    return (ij[:, 0] << 42) | (ij[:, 1] << 21) | ij[:, 2]


def voxel_thin(p, size):
    """One point per cube of `size`: the mean of the points in it."""
    p = np.asarray(p, np.float32).reshape(-1, 3)
    if not len(p):
        return p
    key = voxel_keys(p, size)
    uniq, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
    inv = inv.reshape(-1)
    out = np.stack([np.bincount(inv, weights=p[:, k], minlength=len(uniq)) for k in range(3)], axis=1) / cnt[:, None]
    return out.astype(np.float32)


def key_centres(keys, size):
    k = np.asarray(keys, np.int64)
    ij = np.stack([(k >> 42) & (2 * _OFF - 1), (k >> 21) & (2 * _OFF - 1), k & (2 * _OFF - 1)], axis=1) - _OFF
    return (ij + 0.5) * size


# =====================================================================================================================  matching
class Target:
    """Map points in a search tree, and for each point (worked out when first wanted) which way the surface faces there and whether it is flat enough to go by."""

    def __init__(self, pts):
        self.pts = np.asarray(pts, np.float64).reshape(-1, 3)
        self.tree = cKDTree(self.pts, balanced_tree=False, compact_nodes=False)
        n = len(self.pts)
        self.normal = np.zeros((n, 3))
        self.flat = np.zeros(n, bool)
        self.known = np.zeros(n, bool)

    def __len__(self):
        return len(self.pts)

    def prepare(self, idx):
        need = np.unique(idx[~self.known[idx]])
        if not len(need):
            return
        k = min(NEIGHBOURS, len(self.pts))
        _d, nb = self.tree.query(self.pts[need], k=k)
        P = self.pts[np.asarray(nb).reshape(len(need), k)]
        c = P - P.mean(axis=1, keepdims=True)
        C = np.einsum("mki,mkj->mij", c, c) / k
        w, v = np.linalg.eigh(C)
        self.normal[need] = v[:, :, 0]
        self.flat[need] = (w[:, 0] < FLAT_RATIO * w[:, 1]) & (w[:, 1] > MIN_SPREAD ** 2)
        self.known[need] = True


class LocalMap:
    """The last few pictures' points in the map's axes, thinned, as a Target (built again for every picture)."""

    def __init__(self, frames, voxel):
        self.clouds = deque(maxlen=int(frames))
        self.voxel = float(voxel)

    def add(self, pts_world):
        self.clouds.append(np.asarray(pts_world, np.float32))

    def target(self):
        if not self.clouds:
            return None
        allp = np.concatenate(list(self.clouds), axis=0)
        thin = voxel_thin(allp, self.voxel)
        if len(thin) < MIN_PAIRS:
            return None
        return Target(thin)


def register(src, target, T0, threshold, iterations):
    """Moves the points `src` (the camera's axes) by T0 and then by the small steps that bring them onto the surfaces of `target`.
    -> (pose or None, {"pairs", "mean_r", "degen"}): pose None when too few points found a flat surface to lie on.  mean_r is the mean gap (m) across the surface of the matched points
    and degen how well the shift is held in its weakest direction (0 = not at all, as in a long smooth corridor, 1 = the same in all directions)."""
    T = np.array(T0, float)
    k2 = (threshold / 3.0) ** 2
    info = {"pairs": 0, "mean_r": float("inf"), "degen": 0.0}
    for _ in range(iterations):
        p = transform(T, src)
        d, idx = target.tree.query(p, k=1, distance_upper_bound=threshold)
        ok = np.isfinite(d)
        if int(ok.sum()) < MIN_PAIRS:
            info["pairs"] = int(ok.sum())
            return None, info
        i = idx[ok]
        target.prepare(i)
        use = target.flat[i]
        pairs = int(use.sum())
        info["pairs"] = pairs
        if pairs < MIN_PAIRS:
            return None, info
        pp = p[ok][use]
        n = target.normal[i[use]]
        r = np.einsum("ij,ij->i", pp - target.pts[i[use]], n)
        w = (k2 / (k2 + r * r)) ** 2
        A = np.concatenate([np.cross(pp, n), n], axis=1)
        Aw = A * w[:, None]
        H = A.T @ Aw
        Ht = H[3:, 3:]
        ev = np.linalg.eigvalsh(Ht)
        info["degen"] = float(max(ev[0], 0.0) / max(ev[-1], 1e-12))
        H[np.diag_indices(6)] += 1e-4 * np.trace(H) / 6.0 + 1e-12
        x = -np.linalg.solve(H, Aw.T @ r)
        T = pose(rot_exp(x[:3]), x[3:]) @ T
        info["mean_r"] = float(np.mean(np.abs(r)))
        if float(np.linalg.norm(x[3:])) < 1e-4 and float(np.linalg.norm(x[:3])) < 1e-4:
            break
    return T, info


# =====================================================================================================================  the track
@dataclass
class Track:
    index: np.ndarray               # (K,) which picture of the recording's list each placed picture is
    t: np.ndarray                   # (K,) seconds from the first picture
    poses: np.ndarray               # (K,4,4) the camera in the map: a point in the camera's axes times this is the point in the map
    lost: np.ndarray                # (K,) True where the picture could not be matched (its pose is a guess; its points are not in the local map)
    pairs: np.ndarray               # (K,) points that found a flat surface to lie on
    share: np.ndarray               # (K,) their share of the points used
    resid: np.ndarray               # (K,) mean gap across the surface of those points (m)
    degen: np.ndarray               # (K,) 0..1: how well the shift was held in its weakest direction
    move: np.ndarray                # (K,) metres since the picture before
    turn: np.ndarray                # (K,) degrees since the picture before
    photo_sigma: np.ndarray = None  # (K,) how well the two pictures look the same after the move (typical brightness difference; smaller is better)
    photo_n: np.ndarray = None      # (K,) dots compared between the pictures
    params: dict = field(default_factory=dict)
    lens_id: str = ""
    seconds: float = 0.0
    cancelled: bool = False
    n_frames: int = 0               # pictures in the recording

    def positions(self):
        return self.poses[:, :3, 3] if len(self.poses) else np.zeros((0, 3))

    def path_length(self):
        p = self.positions()
        return float(np.sum(np.linalg.norm(np.diff(p, axis=0), axis=1))) if len(p) > 1 else 0.0

    def lost_count(self):
        return int(np.sum(self.lost))

    def pose_at(self, i):
        """The camera's pose at picture number i of the recording (between two placed pictures it is interpolated; before the first and after the last it is the nearest)."""
        k = len(self.index)
        if k == 0:
            return np.eye(4)
        j = int(np.searchsorted(self.index, i))
        if j <= 0:
            return self.poses[0]
        if j >= k:
            return self.poses[-1]
        a, b = int(self.index[j - 1]), int(self.index[j])
        if b == i or b == a:
            return self.poses[j]
        return slerp_pose(self.poses[j - 1], self.poses[j], (i - a) / float(b - a))

    def summary(self):
        if not len(self.index):
            return "Nothing was placed."
        good = ~self.lost
        r = self.resid[good]
        return (f"{len(self.index):,} pictures placed (one in {self.params.get('step', 1)}); the camera went {self.path_length():.1f} m; "
                f"{self.lost_count()} could not be matched; typical gap across surfaces {1000 * float(np.nanmedian(r)) if len(r) and np.isfinite(r).any() else 0:.0f} mm; took {self.seconds:.0f} s."
                + ("  Stopped early." if self.cancelled else ""))


def _prefetch(fn, items, workers=2, ahead=6):
    """fn(item) for each item, in order, a few ahead on other threads."""
    if workers <= 1:
        for it in items:
            yield fn(it)
        return
    with ThreadPoolExecutor(max_workers=workers) as ex:
        q = deque()
        it = iter(items)
        for _ in range(ahead):
            try:
                q.append(ex.submit(fn, next(it)))
            except StopIteration:
                break
        while q:
            res = q.popleft()
            try:
                q.append(ex.submit(fn, next(it)))
            except StopIteration:
                pass
            yield res.result()


def run_track(project, frames, grid, params, progress=None, cancel=None):
    """Places the pictures `frames` (the recording's, in order) one after the other.  -> Track.  progress(done, total, text); cancel() True stops it (what is done is returned).
    A picture is placed from the one before by what the two look like and by the dots (st_vo); with use_images off, by the dots alone (matching them against the last few pictures)."""
    p = params.checked()
    vo = None
    if p.use_images:
        import st_vo as vo
    t_start = time.perf_counter()
    end = len(frames) if p.end <= 0 else min(p.end, len(frames))
    use = list(range(min(p.start, max(0, end - 1)), end, p.step))
    t0 = frames[use[0]].t if use and frames[use[0]].t else 0.0
    local = LocalMap(p.local_frames, p.local_voxel)
    names = ("index", "t", "poses", "lost", "pairs", "share", "resid", "degen", "move", "turn", "photo_sigma", "photo_n")
    rows = {k: [] for k in names}
    T_prev = np.eye(4)
    delta = np.eye(4)
    last_gap = None
    prev_i = None
    prev_pic = None                                              # (pyramid, points, u, v) of the picture before
    n_lost_run = 0                                               # pictures lost in a row just now
    sum_sq, n_dev = 0.0, 0
    threshold = THRESHOLD_MAX
    cancelled = False
    total = len(use)

    def load(i):
        try:
            d = project.read_depth(frames[i])
            r = project.read_picture(frames[i]) if p.use_images else None
            return d, r
        except (OSError, ValueError):
            return None, None

    for n, (depth, rgb) in enumerate(_prefetch(load, use)):
        if cancel is not None and cancel():
            cancelled = True
            break
        i = use[n]
        tt = (frames[i].t - t0) if (frames[i].t and t0) else (i - use[0]) / 8.0
        if depth is not None:
            P, pu, pv, _z = grid.points(depth, p.min_range, p.max_range)
        else:
            P, pu, pv = np.zeros((0, 3), np.float32), np.zeros(0, np.int64), np.zeros(0, np.int64)
        src = voxel_thin(P, p.match_voxel) if len(P) else P
        pyr = vo.Pyramid(rgb) if (vo is not None and rgb is not None and rgb.shape[:2] == (grid.H, grid.W)) else None
        ok, info, T = False, {"pairs": 0, "mean_r": float("nan"), "degen": 0.0, "photo_sigma": float("nan"), "photo_n": 0}, None
        if prev_i is None:
            if len(src) < MIN_PAIRS:
                continue                                            # nothing to start from: wait for a picture with dots
            T, ok = np.eye(4), True
            guess = T
        else:
            gap = i - prev_i
            D0 = move_part(delta, gap / last_gap) if last_gap else delta
            guess = orthonormal(T_prev @ D0)
            tgt = local.target() if len(src) >= MIN_PAIRS else None
            photo = None
            if vo is not None and pyr is not None and prev_pic is not None and prev_pic[0] is not None and len(prev_pic[1]) >= 100:
                photo = vo.Photo(prev_pic[0], pyr, grid.lens, prev_pic[1], prev_pic[2], prev_pic[3])
            if photo is not None:
                geo = vo.Geo(src, tgt, T_prev, threshold) if (tgt is not None and p.geo_weight > 0) else None
                known = last_gap is not None and n_lost_run == 0
                starts = [D0]
                fit = vo.match_motion(prev_pic[0], pyr, grid.lens, prev_pic[1], prev_pic[2], prev_pic[3], prior=D0 if known else None)
                if fit is not None and fit[1] >= MATCH_MIN_INLIERS:        # where patches of the last picture turned up in this one: a start that does not depend on the last move
                    dd = inverse(D0) @ fit[0]
                    if known and float(np.linalg.norm(dd[:3, 3])) < 0.03 and math.degrees(rot_angle(dd[:3, :3])) < 0.7:
                        pass                                                # the same as the guess from the last move: one search is enough
                    else:
                        starts.append(fit[0])
                elif not known:                                            # no move known and none found by matching: try a few forward steps
                    starts += [pose(np.eye(3), [0.0, 0.0, dz]) for dz in (0.12, 0.25, 0.4)]
                D, vinfo = vo.align_multi(starts, photo, geo, p.geo_weight) if len(starts) > 1 else vo.align(D0, photo, geo, p.geo_weight)
                T = orthonormal(T_prev @ D)
                gp = vinfo["geo_pairs"]
                ok = vinfo["photo_n"] >= 100 or gp >= MIN_PAIRS
                info.update(pairs=gp, photo_sigma=vinfo["photo_sigma"], photo_n=vinfo["photo_n"])
                if tgt is not None:
                    r_g, _J, npair = vo.Geo(src, tgt, T_prev, threshold).residuals(inverse(T_prev) @ T)
                    info.update(pairs=int(npair), mean_r=float(np.mean(np.abs(r_g))) if len(r_g) else float("nan"))
            elif tgt is not None:
                T, ginfo = register(src, tgt, guess, threshold, p.iterations)
                ok = T is not None and (ginfo["pairs"] / max(1, len(src))) >= MIN_SHARE
                info.update(pairs=ginfo["pairs"], mean_r=ginfo["mean_r"], degen=ginfo["degen"])
                if ok:
                    T = orthonormal(T)
            if ok:
                dev = inverse(guess) @ T
                err = float(np.linalg.norm(dev[:3, 3])) + 2.0 * 0.3 * p.max_range * math.sin(rot_angle(dev[:3, :3]) / 2.0)
                sum_sq += err * err
                n_dev += 1
                threshold = min(THRESHOLD_MAX, max(THRESHOLD_MIN, 3.0 * math.sqrt(sum_sq / n_dev)))
                delta = inverse(T_prev) @ T
                last_gap = gap
            else:
                T = guess
        mv = float(np.linalg.norm(T[:3, 3] - T_prev[:3, 3])) if prev_i is not None else 0.0
        tn = math.degrees(rot_angle(T_prev[:3, :3].T @ T[:3, :3])) if prev_i is not None else 0.0
        n_lost_run = 0 if ok else n_lost_run + 1
        rows["index"].append(i)
        rows["t"].append(tt)
        rows["poses"].append(T.copy())
        rows["lost"].append(not ok)
        rows["pairs"].append(info["pairs"])
        rows["share"].append(info["pairs"] / max(1, len(src)))
        rows["resid"].append(info["mean_r"] if ok else float("nan"))
        rows["degen"].append(info["degen"])
        rows["move"].append(mv)
        rows["turn"].append(tn)
        rows["photo_sigma"].append(info["photo_sigma"] if ok else float("nan"))
        rows["photo_n"].append(info["photo_n"])
        if ok:
            local.add(transform(T, src))
        if pyr is not None and len(P):
            sel = vo.pick_points(pyr, P, pu, pv, grid.lens, p.photo_points)
            prev_pic = (pyr, P[sel].astype(np.float64), pu[sel], pv[sel])
        else:
            prev_pic = None
        T_prev, prev_i = T, i
        if progress is not None and (n % 5 == 0):
            progress(n + 1, total, f"Placing picture {n + 1:,} of {total:,}")
    if progress is not None:
        progress(len(rows["index"]), total, "Stopped" if cancelled else "Done")
    return Track(index=np.array(rows["index"], np.int64), t=np.array(rows["t"], float), poses=np.array(rows["poses"], float).reshape(-1, 4, 4), lost=np.array(rows["lost"], bool),
                 pairs=np.array(rows["pairs"], np.int64), share=np.array(rows["share"], float), resid=np.array(rows["resid"], float), degen=np.array(rows["degen"], float),
                 move=np.array(rows["move"], float), turn=np.array(rows["turn"], float), photo_sigma=np.array(rows["photo_sigma"], float), photo_n=np.array(rows["photo_n"], np.int64),
                 params=p.track_key(), lens_id=lens_id(grid.lens), seconds=time.perf_counter() - t_start, cancelled=cancelled, n_frames=len(frames))


# =====================================================================================================================  the fused map
@dataclass
class FusedMap:
    voxel: float
    window_s: float
    key: np.ndarray                 # (M,) int64 cube numbers
    n: np.ndarray                   # (M,) float32 points in the cube
    pos: np.ndarray                 # (M,3) float32 mean place
    spread: np.ndarray              # (M,) float32 how far the points are from their mean (RMS, m)
    t0: np.ndarray                  # (M,) float32 first seen (s from the start of the recording)
    t1: np.ndarray                  # (M,) float32 last seen
    rgb: np.ndarray                 # (M,3) uint8 colour of the pictures there
    seconds: float = 0.0
    params: dict = field(default_factory=dict)
    lens_id: str = ""
    npic: object = None             # (M,) float32 pictures with a dot in the cube (None in a map made before the free-space counts)
    thru: object = None             # (M,) float32 pictures that looked THROUGH the cube to a dot farther away
    thru_out: object = None         # (M,) float32 of them, the ones that looked through it well before the first picture that touched it or well after the last (not while it was being seen)
    _tree: object = None
    _looks: object = None
    _conf: object = None
    _static: object = None

    def __len__(self):
        return len(self.key)

    def tree(self):
        if self._tree is None:
            self._tree = cKDTree(self.pos.astype(np.float64), balanced_tree=False, compact_nodes=False)
        return self._tree

    def looks(self):
        """How many separate looks the cube had: 1 + the time between first and last sighting in units of the LiDAR window (the pictures inside one window share the same points)."""
        if self._looks is None:
            self._looks = (1.0 + np.floor((self.t1 - self.t0) / max(self.window_s, 1e-6) + 1e-6)).astype(np.float32)
        return self._looks

    def confidence(self):
        """0..1 per cube: 0 when it was seen in one look only; grows with separate looks, and falls when the points in it are far apart (the places the pictures put them disagree)."""
        if self._conf is None:
            ref = max(0.75 * self.voxel, 1e-6)
            c_look = 1.0 - np.exp(-(self.looks() - 1.0) / 1.5)
            c_tight = np.exp(-(self.spread / ref) ** 2)
            self._conf = (c_look * c_tight).astype(np.float32)
        return self._conf

    def has_free(self):
        return self.npic is not None and self.thru is not None and self.thru_out is not None and len(self.npic) == len(self.key)

    def seen_through_share(self):
        """0..1 per cube: the share of the pictures that touched the cube and of those that looked through it before it appeared or after it was gone that were looks THROUGH (0 = never seen through;
        1 = only ever seen through, a cube that something passed by and left).  Zeros when the map has no free-space counts."""
        if not self.has_free():
            return np.zeros(len(self.key), np.float32)
        a, b = np.asarray(self.npic, np.float64), np.asarray(self.thru_out, np.float64)
        return (b / np.maximum(a + b, 1e-9)).astype(np.float32)

    def moving(self):
        """True where the cube was seen through, well before it first appeared or well after it was last seen, by at least MOVING_MIN pictures and by at least MOVING_RATIO times as many as touched
        it: something was there, and later (or earlier) the LiDAR saw past the place.  A look through a cube while it was still being seen is noise (a ray that grazed it, a place a little off) and does not count."""
        if not self.has_free():
            return np.zeros(len(self.key), bool)
        out = np.asarray(self.thru_out)
        return (out >= MOVING_MIN) & (out >= MOVING_RATIO * np.asarray(self.npic))

    def static_confidence(self):
        """The confidence, times the share of looks that were NOT through the cube: a cube that was seen several times and never seen through keeps its confidence; one that something passed by
        and left loses it.  The same as confidence() for a map without free-space counts."""
        if self._static is None:
            self._static = (self.confidence() * (1.0 - self.seen_through_share())).astype(np.float32)
        return self._static

    def extent(self):
        if not len(self.key):
            return None
        return self.pos.min(axis=0), self.pos.max(axis=0)

    def summary(self):
        if not len(self.key):
            return "The map is empty."
        c = self.confidence()
        mv = f"  {100.0 * float(np.mean(self.moving())):.1f} % of the cubes look like things that moved (seen, then seen through)." if self.has_free() else ""
        return (f"{len(self.key):,} cubes of {self.voxel * 100:.0f} cm; {100.0 * float(np.mean(self.looks() >= 2)):.0f} % seen in two looks or more; "
                f"median confidence {float(np.median(c)):.2f}; took {self.seconds:.0f} s." + mv)


def _merge(acc, buf):
    """Adds the buffer's lists of (key, n, sum xyz, sum |p|^2, sum rgb, t0, t1) into the accumulated arrays by cube."""
    if not buf["key"]:
        return acc
    cat = {k: np.concatenate(([acc[k]] if acc is not None else []) + buf[k]) for k in buf}
    key = cat["key"]
    order = np.argsort(key, kind="stable")
    ks = key[order]
    first = np.concatenate([[True], ks[1:] != ks[:-1]])
    st = np.flatnonzero(first)
    out = {"key": ks[st]}
    for name in ("n", "s2", "npic"):
        out[name] = np.add.reduceat(cat[name][order], st)
    for name in ("sxyz", "srgb"):
        out[name] = np.add.reduceat(cat[name][order], st, axis=0)
    out["t0"] = np.minimum.reduceat(cat["t0"][order], st)
    out["t1"] = np.maximum.reduceat(cat["t1"][order], st)
    return out


def ray_cube_keys(origin, W, voxel, min_range, rays=FREE_RAYS, slack=0.0):
    """The cubes the rays from `origin` to the points W (N,3) pass through before they reach their points (each cube once): the LiDAR saw through these places to something farther.
    At most `rays` of the points are followed (spread evenly over the list); a ray stops FREE_MARGIN cubes (or 5 % of its length) short of its point.
    `slack` (m) is how far the LiDAR may have been from `origin` when it measured a point (the dots of a picture come from about a second of LiDAR while the rig moved): a ray from the wrong
    place is off by that much at the origin and by nothing at its point, so only the part of a ray where it cannot be off by more than FREE_TOL cubes is followed."""
    W = np.asarray(W, np.float64)
    if len(W) == 0:
        return np.zeros(0, np.int64)
    if len(W) > rays:
        W = W[np.linspace(0, len(W) - 1, rays).astype(np.int64)]
    d = W - np.asarray(origin, np.float64)
    dist = np.linalg.norm(d, axis=1)
    length = dist - np.maximum(FREE_MARGIN * voxel, 0.05 * dist)
    if slack > 1e-9:
        start = np.maximum(min_range, dist - FREE_TOL * voxel * dist / slack)
    else:
        start = np.full(len(dist), float(min_range))
    ok = (length > start) & (dist > 1e-6)
    if not ok.any():
        return np.zeros(0, np.int64)
    d, dist, length, start = d[ok], dist[ok], length[ok], start[ok]
    step = FREE_STEP * voxel
    nmax = int(np.ceil(float((length - start).max()) / step)) + 1
    s = start[:, None] + np.arange(nmax)[None, :] * step
    keep = s < length[:, None]
    pts = np.asarray(origin, np.float64) + (d / dist[:, None])[:, None, :] * s[:, :, None]
    return np.unique(voxel_keys(pts[keep], voxel))


def _merge_events(acc, buf):
    """acc = (keys, buckets, counts), sorted, or None; buf = list of (keys, bucket) -> the same with the buffer's looks added up by (cube, time bucket)."""
    if not buf:
        return acc
    ks = np.concatenate(([acc[0]] if acc is not None else []) + [b[0] for b in buf])
    bs = np.concatenate(([acc[1]] if acc is not None else []) + [b[1] for b in buf])
    cs = np.concatenate(([acc[2]] if acc is not None else []) + [np.ones(len(b[0])) for b in buf])
    if not len(ks):
        return acc
    order = np.lexsort((bs, ks))
    ks, bs, cs = ks[order], bs[order], cs[order]
    first = np.concatenate([[True], (ks[1:] != ks[:-1]) | (bs[1:] != bs[:-1])])
    st = np.flatnonzero(first)
    return ks[st], bs[st], np.add.reduceat(cs, st)


def _merge_counts(acc, arrays):
    """acc = (sorted keys, counts) or None; arrays = lists of keys, each key once: adds one to the count of every key in every array."""
    if not arrays:
        return acc
    keys = np.concatenate(([acc[0]] if acc is not None else []) + list(arrays))
    cnt = np.concatenate(([acc[1]] if acc is not None else []) + [np.ones(len(a)) for a in arrays])
    order = np.argsort(keys, kind="stable")
    ks = keys[order]
    first = np.concatenate([[True], ks[1:] != ks[:-1]])
    st = np.flatnonzero(first)
    return ks[st], np.add.reduceat(cnt[order], st)


def rig_slack(track, use, window_s):
    """For each placed picture of `use`: the farthest (m) the rig was from its place in that picture while the LiDAR of that picture was being measured (the pictures within `window_s`).  Zeros for 0."""
    if window_s <= 0:
        return np.zeros(len(use))
    t = np.asarray([float(track.t[k]) for k in use], np.float64)
    o = np.asarray([track.poses[k][:3, 3] for k in use], np.float64)
    out = np.zeros(len(use))
    for i in range(len(use)):
        a, b = np.searchsorted(t, [t[i] - window_s, t[i] + window_s + 1e-9])
        if b - a > 1:
            out[i] = float(np.linalg.norm(o[a:b] - o[i], axis=1).max())
    return out


def run_fuse(project, frames, track, grid, params, progress=None, cancel=None):
    """Puts the points of the placed pictures into one map.  -> FusedMap (None when nothing was placed)."""
    p = params.checked()
    t_start = time.perf_counter()
    use = [k for k in range(len(track.index)) if not track.lost[k]]
    if not use:
        return None
    acc = None
    buf = {k: [] for k in ("key", "n", "sxyz", "s2", "srgb", "t0", "t1", "npic")}
    ev_acc, ev_buf = None, []
    lidar_s = p.window_s if p.ray_slack_s < 0 else p.ray_slack_s
    slack = rig_slack(track, use, lidar_s)
    guard, tb = FREE_GUARD * lidar_s, max(0.5 * lidar_s, 0.05)
    cancelled = False

    def load(k):
        f = frames[int(track.index[k])]
        try:
            return project.read_depth(f), project.read_picture(f)
        except (OSError, ValueError):
            return None, None

    for n, (depth, rgb) in enumerate(_prefetch(load, use, workers=3, ahead=8)):
        if cancel is not None and n > 0 and cancel():                    # at least one picture is always added, so a stop never leaves an empty map
            cancelled = True
            break
        k = use[n]
        if depth is None:
            continue
        P, u, v, _z = grid.points(depth, p.min_range, p.max_range)
        if not len(P):
            continue
        T = track.poses[k]
        W = transform(T, P.astype(np.float64))
        key = voxel_keys(W, p.map_voxel)
        uniq, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
        inv = inv.reshape(-1)
        m = len(uniq)
        sxyz = np.stack([np.bincount(inv, weights=W[:, a], minlength=m) for a in range(3)], axis=1)
        s2 = np.bincount(inv, weights=np.einsum("ij,ij->i", W, W), minlength=m)
        col = rgb[v, u].astype(np.float64) if rgb is not None and rgb.shape[:2] == depth.shape else np.full((len(P), 3), 128.0)
        srgb = np.stack([np.bincount(inv, weights=col[:, a], minlength=m) for a in range(3)], axis=1)
        t = float(track.t[k])
        buf["key"].append(uniq)
        buf["n"].append(cnt.astype(np.float64))
        buf["sxyz"].append(sxyz)
        buf["s2"].append(s2)
        buf["srgb"].append(srgb)
        buf["t0"].append(np.full(m, t, np.float32))
        buf["t1"].append(np.full(m, t, np.float32))
        buf["npic"].append(np.ones(m))
        look = ray_cube_keys(T[:3, 3], W, p.map_voxel, p.min_range, slack=float(slack[n]))
        ev_buf.append((look, np.full(len(look), int(np.floor(t / tb)), np.int64)))
        if (n + 1) % MERGE_EVERY == 0:
            acc = _merge(acc, buf)
            buf = {kk: [] for kk in buf}
            ev_acc, ev_buf = _merge_events(ev_acc, ev_buf), []
        if progress is not None and n % 5 == 0:
            progress(n + 1, len(use), f"Adding picture {n + 1:,} of {len(use):,} to the map")
    acc = _merge(acc, buf)
    ev_acc = _merge_events(ev_acc, ev_buf)
    if acc is None:
        return None
    m_all = len(acc["key"])
    thru, thru_out = np.zeros(m_all), np.zeros(m_all)
    if ev_acc is not None and len(ev_acc[0]):
        ek, eb, ec = ev_acc
        at = np.minimum(np.searchsorted(acc["key"], ek), m_all - 1)
        found = acc["key"][at] == ek
        at, eb, ec = at[found], eb[found], ec[found]
        outside = ((eb + 1) * tb <= acc["t0"][at] - guard) | (eb * tb >= acc["t1"][at] + guard)
        thru = np.bincount(at, weights=ec, minlength=m_all)
        thru_out = np.bincount(at[outside], weights=ec[outside], minlength=m_all)
    n_ = acc["n"]
    mean = acc["sxyz"] / n_[:, None]
    var = np.maximum(acc["s2"] / n_ - np.einsum("ij,ij->i", mean, mean), 0.0)
    fm = FusedMap(voxel=p.map_voxel, window_s=p.window_s, key=acc["key"], n=n_.astype(np.float32), pos=mean.astype(np.float32), spread=np.sqrt(var).astype(np.float32),
                  t0=acc["t0"].astype(np.float32), t1=acc["t1"].astype(np.float32), rgb=np.clip(np.rint(acc["srgb"] / n_[:, None]), 0, 255).astype(np.uint8),
                  seconds=time.perf_counter() - t_start, params=p.map_key(), lens_id=track.lens_id, npic=acc["npic"].astype(np.float32), thru=thru.astype(np.float32),
                  thru_out=thru_out.astype(np.float32))
    if progress is not None:
        progress(len(use), len(use), "Stopped" if cancelled else "Done")
    return fm


# =====================================================================================================================  looking at the map from a picture
@dataclass
class MapView:
    """The map as one picture's camera would see it: dots (pixel u, v, distance z along the axis) with a confidence, the number of looks and the colour."""
    u: np.ndarray
    v: np.ndarray
    z: np.ndarray
    conf: np.ndarray
    looks: np.ndarray
    rgb: np.ndarray
    cubes_in_reach: int = 0
    p: np.ndarray = None            # (N,3) the same cubes as points in the camera's axes (m)
    idx: np.ndarray = None          # (N,) which cube of the map each dot is
    static: np.ndarray = None       # (N,) the confidence times the share of looks that were not through the cube (see FusedMap.static_confidence)
    moving: np.ndarray = None       # (N,) bool: the cube looks like something that moved

    def subset(self, mask):
        """The dots where `mask` is True, as a MapView of its own."""
        mask = np.asarray(mask, bool)
        pick = lambda a: None if a is None else a[mask]                                      # noqa: E731
        return MapView(self.u[mask], self.v[mask], self.z[mask], self.conf[mask], self.looks[mask], self.rgb[mask], cubes_in_reach=self.cubes_in_reach, p=pick(self.p),
                       idx=pick(self.idx), static=pick(self.static), moving=pick(self.moving))

    def dots(self):
        return self.u, self.v, self.z


SURF_CELL_PX = 4                    # the picture is looked at in squares of this size when the surface seen is chosen
SURF_RATIO = 1.08                   # cubes whose distances are within this ratio of each other are one layer
SURF_MIN_POINTS = 2.0               # a layer holding fewer points than this is a stray return: ignored when the square has anything better
SURF_DUP_RATIO = 2.0                # a layer this much farther than the nearest one (or less) may be the same surface placed a little differently by two pictures ...
SURF_DUP_FACTOR = 2.0               # ... and then wins when it holds this many times the points


def _surface_mask(cx, cy, z, n, W, H, cell=SURF_CELL_PX, ratio=SURF_RATIO, min_points=SURF_MIN_POINTS, dup_ratio=SURF_DUP_RATIO, dup_factor=SURF_DUP_FACTOR):
    """Which projected cubes belong to the surface a picture would see.  In each small square of the picture the cubes are sorted into layers by distance.  The nearest layer that holds a
    few points is the surface (so a pole in front of a wall hides the wall, however many more pictures saw the wall).  A single stray cube in front hides nothing.  Where two layers lie
    almost on top of each other (a second sheet of floor a few centimetres off because two pictures were placed a little differently), the one with far more points is taken."""
    b = np.floor(np.log(np.maximum(z, 1e-3)) / math.log(ratio)).astype(np.int64)
    cw = (W + cell - 1) // cell
    cid = (cy // cell) * cw + (cx // cell)
    key = cid * 4096 + (b + 1024)
    uk, inv = np.unique(key, return_inverse=True)
    inv = inv.reshape(-1)
    sup = np.bincount(inv, weights=np.asarray(n, np.float64), minlength=len(uk))
    ucid = uk // 4096
    ub = (uk % 4096) - 1024
    top = int(ucid.max()) + 1
    big = 1 << 20
    cmax = np.zeros(top)
    np.maximum.at(cmax, ucid, sup)
    cand = (sup >= min_points) | ((sup >= cmax[ucid]) & (cmax[ucid] < min_points))
    near = np.full(top, big, np.int64)
    np.minimum.at(near, ucid[cand], ub[cand])
    win = int(math.ceil(math.log(dup_ratio) / math.log(ratio)))
    in_win = cand & (ub <= near[ucid] + win)
    sup_near = np.zeros(top)
    is_near = cand & (ub == near[ucid])
    np.maximum.at(sup_near, ucid[is_near], sup[is_near])
    win_max = np.zeros(top)
    np.maximum.at(win_max, ucid[in_win], sup[in_win])
    strong = win_max >= dup_factor * np.maximum(sup_near, 1e-9)
    chosen = np.where(strong, big, near)
    pick = in_win & strong[ucid] & (sup >= win_max[ucid])
    np.minimum.at(chosen, ucid[pick], ub[pick])
    return (b >= chosen[cid] - 1) & (b <= chosen[cid] + 1)


def view_from_map(fmap, T, grid, max_range=None, conf=None, mode="surface"):
    """What the map looks like from the pose T (the camera in the map) through the picture's lens: the cubes in front of the camera, in the lens's field and within range that belong to
    the surface seen.  mode "surface" (the default): the best supported layer of cubes in each small square of the picture (see _surface_mask); mode "nearest": the nearest cube hides what is
    farther by more than a margin (6 % of its distance + 8 cm), each cube drawn as a small square the size it would have in the picture."""
    W, H = grid.W, grid.H
    rng = float(max_range or 1e9)
    e = np.zeros(0)
    empty = MapView(e.astype(np.float32), e.astype(np.float32), e.astype(np.float32), e.astype(np.float32), e.astype(np.float32), np.zeros((0, 3), np.uint8), p=np.zeros((0, 3), np.float32))
    if fmap is None or not len(fmap):
        return empty
    c = np.asarray(T[:3, 3], float)
    R = np.asarray(T[:3, :3], float)
    idx = np.fromiter(fmap.tree().query_ball_point(c, r=rng, return_sorted=False), np.int64)
    if not len(idx):
        return empty
    pc = (fmap.pos[idx].astype(np.float64) - c) @ R
    z = pc[:, 2]
    front = z > 0.05
    idx, pc, z = idx[front], pc[front], z[front]
    if not len(idx):
        return empty
    uv, ok = grid.lens.project(pc)
    ok &= (uv[:, 0] >= 0) & (uv[:, 0] <= W - 1) & (uv[:, 1] >= 0) & (uv[:, 1] <= H - 1)
    idx, pc, z, uv = idx[ok], pc[ok], z[ok], uv[ok]
    if not len(idx):
        return empty
    cx = np.clip(np.rint(uv[:, 0]).astype(np.int64), 0, W - 1)
    cy = np.clip(np.rint(uv[:, 1]).astype(np.int64), 0, H - 1)
    zz = z.astype(np.float32)
    if mode == "nearest":
        rad = np.clip(np.rint(0.5 * fmap.voxel * grid.focal / np.maximum(z, 0.05)).astype(np.int64), 0, 6)
        zb = np.full(W * H, np.inf, np.float32)
        for r in range(0, 7):
            sel = np.flatnonzero(rad == r)
            if not len(sel):
                continue
            off = np.arange(-r, r + 1)
            dx, dy = np.meshgrid(off, off)
            px = cx[sel][:, None] + dx.ravel()[None, :]
            py = cy[sel][:, None] + dy.ravel()[None, :]
            good = (px >= 0) & (px < W) & (py >= 0) & (py < H)
            flat = (py * W + px)[good]
            zs = np.broadcast_to(zz[sel][:, None], px.shape)[good]
            np.minimum.at(zb, flat, zs)
        seen = zz <= zb[cy * W + cx] + (0.06 * zz + 0.08)
    else:
        seen = _surface_mask(cx, cy, z, fmap.n[idx], W, H)
    idx, z, uv, pc = idx[seen], zz[seen], uv[seen], pc[seen]
    cf = (fmap.confidence() if conf is None else conf)[idx]
    return MapView(uv[:, 0].astype(np.float32), uv[:, 1].astype(np.float32), z.astype(np.float32), cf.astype(np.float32), fmap.looks()[idx].astype(np.float32), fmap.rgb[idx],
                   cubes_in_reach=int(len(idx)), p=pc.astype(np.float32), idx=idx, static=fmap.static_confidence()[idx].astype(np.float32), moving=fmap.moving()[idx])


# =====================================================================================================================  heat maps (the Trainer's way of interpolating)
DMIN = 0.3                                                         # the nearest distance the heat map shows (m), as in the Trainer
RAMP = ("#dabe8f", "#0e9488", "#2d60c4", "#10204d")                # near ... far: sand, teal, blue, navy (the Trainer's)
NO_DATA = "#808a9c"


def _hex(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float64)


_STOPS = np.stack([_hex(h) for h in RAMP])
_GREY = _hex(NO_DATA)


def t_of(m, range_m, dmin=DMIN):
    m = np.asarray(m, np.float64)
    lo, hi = math.log(dmin), math.log(max(float(range_m), dmin * 1.0001))
    with np.errstate(invalid="ignore", divide="ignore"):
        t = (np.log(np.clip(m, dmin, range_m)) - lo) / (hi - lo)
    return np.where(np.isfinite(m), np.clip(t, 0.0, 1.0), np.nan)


def ramp_at(t):
    t = np.asarray(t, np.float64)
    pos = np.nan_to_num(np.clip(t, 0.0, 1.0), nan=0.0) * (len(_STOPS) - 1)
    k = np.minimum(pos.astype(int), len(_STOPS) - 2)
    f = (pos - k)[..., None]
    rgb = _STOPS[k] * (1 - f) + _STOPS[k + 1] * f
    rgb = np.where(np.isnan(t)[..., None], _GREY, rgb)
    return np.round(rgb).astype(np.uint8)


def colorize(m, range_m, dmin=DMIN):
    return ramp_at(t_of(m, range_m, dmin))


def blend(picture, heat, alpha=0.6):
    from PIL import Image
    picture = np.asarray(picture, np.uint8)
    H, W = picture.shape[:2]
    big = np.asarray(Image.fromarray(np.asarray(heat, np.uint8)).resize((W, H), Image.BILINEAR), np.float64)
    a = float(min(max(alpha, 0.0), 1.0))
    return np.round(picture.astype(np.float64) * (1 - a) + big * a).astype(np.uint8)


def interpolate_at(ku, kv, kz, qu, qv, k=4, power=2.0, tree=None):
    """The distance at the places (qu, qv) from the known dots (ku, kv, kz): the k nearest dots weighted by 1 / distance^power (pixels), as the Trainer does it.
    -> (values, distance in pixels to the nearest dot).  No dots: NaN."""
    qu, qv = np.asarray(qu, float), np.asarray(qv, float)
    if len(kz) == 0 or len(qu) == 0:
        return np.full(len(qu), np.nan), np.full(len(qu), np.inf)
    kz = np.asarray(kz, float)
    k = int(max(1, min(k, len(kz))))
    pts = np.stack([np.asarray(ku, float), np.asarray(kv, float)], 1)
    t = tree if tree is not None else cKDTree(pts)
    d, idx = t.query(np.stack([qu, qv], 1), k=k)
    d, idx = d.reshape(len(qu), k), idx.reshape(len(qu), k)
    w = 1.0 / np.maximum(d, 0.5) ** power
    return (w * kz[idx]).sum(1) / w.sum(1), d[:, 0]


def cell_centres(W, H, w, h):
    cu, cv = np.meshgrid((np.arange(w) + 0.5) * W / w, (np.arange(h) + 0.5) * H / h)
    return cu.ravel(), cv.ravel()


def heat_map(u, v, z, W, H, w, h, range_m, empty_px=0.0, k=4):
    """The interpolated map (h, w) of metres from dots, as the Trainer's viewer makes it, held between DMIN and the range; cells farther than `empty_px` pixels from any dot are NaN
    (0 = never).  None when there are no dots."""
    if len(z) == 0:
        return None
    qu, qv = cell_centres(W, H, w, h)
    est, dn = interpolate_at(u, v, z, qu, qv, k=k)
    est = np.clip(est, DMIN, range_m)
    if empty_px and empty_px > 0:
        est = np.where(dn > empty_px, np.nan, est)
    return est.reshape(h, w).astype(np.float32)


def value_map(u, v, val, W, H, w, h, empty_px=0.0, k=4):
    """The same interpolation for any number carried by the dots (a confidence): (h, w), NaN where no dot is within empty_px."""
    if len(val) == 0:
        return None
    qu, qv = cell_centres(W, H, w, h)
    est, dn = interpolate_at(u, v, val, qu, qv, k=k)
    if empty_px and empty_px > 0:
        est = np.where(dn > empty_px, np.nan, est)
    return est.reshape(h, w).astype(np.float32)


DIV_LO, DIV_MID, DIV_HI = _hex("#2d60c4"), _hex("#e9ecef"), _hex("#c0392b")
CONF_LO, CONF_HI = _hex("#e6e9ee"), _hex("#0e9488")


def diverging(x, span):
    """x in [-span, span] -> colours: blue (negative) through light grey to red (positive); NaN is the no-data grey."""
    x = np.asarray(x, np.float64)
    t = np.clip(x / max(span, 1e-9), -1.0, 1.0)
    neg = np.clip(-t, 0, 1)[..., None]
    pos = np.clip(t, 0, 1)[..., None]
    rgb = np.where((t < 0)[..., None], DIV_MID * (1 - neg) + DIV_LO * neg, DIV_MID * (1 - pos) + DIV_HI * pos)
    rgb = np.where(np.isnan(x)[..., None], _GREY, rgb)
    return np.round(rgb).astype(np.uint8)


def conf_colors(c):
    c = np.asarray(c, np.float64)
    t = np.clip(np.nan_to_num(c, nan=0.0), 0, 1)[..., None]
    rgb = CONF_LO * (1 - t) + CONF_HI * t
    rgb = np.where(np.isnan(c)[..., None], _GREY, rgb)
    return np.round(rgb).astype(np.uint8)


# =====================================================================================================================  how the picture's own dots agree with the map
def plane_distance(q, ref, k=8, reach=0.6):
    """How far each point of q (N,3) is from the surface the points `ref` (M,3) make near it: a plane through its k nearest reference points (the least-squares plane), measured square
    on to the plane.  This is what matters for a surface seen at a grazing angle (the floor from a camera held low): the same small error moves a dot a long way along its ray but only a
    little away from the surface.  -> (distance (N,) m, NaN where fewer than 4 reference points lie within `reach`)."""
    q = np.asarray(q, np.float64)
    out = np.full(len(q), np.nan)
    ref = np.asarray(ref, np.float64)
    if len(q) == 0 or len(ref) < 4:
        return out
    k = int(min(k, len(ref)))
    d, idx = cKDTree(ref).query(q, k=k, distance_upper_bound=reach)
    d, idx = d.reshape(len(q), k), idx.reshape(len(q), k)
    ok = np.isfinite(d)
    have = ok.sum(1) >= 4
    if not have.any():
        return out
    idx = np.where(ok, idx, 0)[have]
    w = ok[have].astype(np.float64)
    nb = ref[idx]                                                                  # (n, k, 3)
    cnt = w.sum(1)
    c = (nb * w[:, :, None]).sum(1) / cnt[:, None]
    dev = (nb - c[:, None, :]) * w[:, :, None]
    cov = np.einsum("nki,nkj->nij", dev, dev) / cnt[:, None, None]
    _w, vec = np.linalg.eigh(cov)
    n = vec[:, :, 0]
    out[have] = np.abs(np.einsum("ni,ni->n", q[have] - c, n))
    return out


def agreement(own_u, own_v, own_z, view, tol_abs=0.10, tol_rel=0.05, reach_px=15.0, own_p=None, perp_abs=0.05, perp_rel=0.02):
    """For each dot of the picture: what the map says at that place, and whether the two agree.
    along the ray: the map's distance interpolated from its dots near the pixel (map_z), delta = dot - map (m), and the dot agrees when within tol_abs or tol_rel of its distance.
    square on to the surface (when own_p, the dots as camera-axes points, is given): perp = distance of the dot from the plane the map's nearest points make; agrees when within
    perp_abs or perp_rel of its distance.  `agree` is the second when it is given, else the first.
    -> dict: map_z, delta, perp, agree (N,) bool, coverage (share of dots the map speaks for), agree_share (of those), median_abs (m, along the ray), median_perp (m)."""
    n = len(own_z)
    out = {"map_z": np.full(n, np.nan), "delta": np.full(n, np.nan), "perp": np.full(n, np.nan), "agree": np.zeros(n, bool), "coverage": 0.0, "agree_share": float("nan"),
           "median_abs": float("nan"), "median_perp": float("nan")}
    if n == 0 or len(view.z) == 0:
        return out
    est, dn = interpolate_at(view.u, view.v, view.z, own_u, own_v, k=4)
    has = dn <= reach_px
    est = np.where(has, est, np.nan)
    d = np.asarray(own_z, float) - est
    tol = np.maximum(tol_abs, tol_rel * np.asarray(own_z, float))
    ag = has & (np.abs(d) <= tol)
    out.update(map_z=est, delta=d)
    if own_p is not None and view.p is not None and len(view.p):
        perp = plane_distance(own_p, view.p)
        has = np.isfinite(perp)
        ag = has & (perp <= np.maximum(perp_abs, perp_rel * np.asarray(own_z, float)))
        out["perp"] = perp
        if has.any():
            out["median_perp"] = float(np.median(perp[has]))
    out["agree"] = ag
    if has.any():
        out["coverage"] = float(has.mean())
        out["agree_share"] = float(ag[has].mean())
        out["median_abs"] = float(np.nanmedian(np.abs(d[np.isfinite(d)]))) if np.isfinite(d).any() else float("nan")
    return out


# =====================================================================================================================  which way is up
def up_from_cameras(track):
    """The way up from how the camera was held: the camera's y axis points down, so up is minus its average over the recording (a unit vector in the map's axes)."""
    if not len(track.poses):
        return np.array([0.0, -1.0, 0.0])
    d = track.poses[:, :3, 1].mean(axis=0)
    n = float(np.linalg.norm(d))
    return -d / n if n > 1e-6 else np.array([0.0, -1.0, 0.0])


def up_from_shape(points, positions=None):
    pts = np.asarray(points, np.float64)
    if len(pts) < 10:
        return np.array([0.0, 0.0, 1.0])
    c = pts - pts.mean(axis=0)
    w, v = np.linalg.eigh(np.cov(c[:: max(1, len(c) // 50000)].T))
    up = v[:, 0]
    ref = np.mean(positions, axis=0) if positions is not None and len(positions) else pts.mean(axis=0)
    if float(np.median(pts @ up)) > float(ref @ up):
        up = -up
    return up / np.linalg.norm(up)


def up_rotation(up):
    """The turn that takes the direction `up` onto +Z (so the map turned by it stands the right way up)."""
    u = np.asarray(up, float)
    u = u / np.linalg.norm(u)
    z = np.array([0.0, 0.0, 1.0])
    v = np.cross(u, z)
    s = float(np.linalg.norm(v))
    c = float(u @ z)
    if s < 1e-9:
        return np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
    K = skew(v / s)
    ang = math.atan2(s, c)
    return np.eye(3) + math.sin(ang) * K + (1.0 - math.cos(ang)) * (K @ K)


# =====================================================================================================================  saving what a run made (in the program's own cache folder, never in the dataset)
def _jdump(d):
    return np.frombuffer(json.dumps(d, sort_keys=True).encode("utf-8"), np.uint8)


def _jload(a):
    return json.loads(bytes(np.asarray(a, np.uint8)).decode("utf-8"))


def save_track(path, tr):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp.npz"
    np.savez(tmp, schema=SCHEMA, index=tr.index, t=tr.t, poses=tr.poses, lost=tr.lost, pairs=tr.pairs, share=tr.share, resid=tr.resid, degen=tr.degen, move=tr.move, turn=tr.turn,
             photo_sigma=tr.photo_sigma, photo_n=tr.photo_n, meta=_jdump({"params": tr.params, "lens_id": tr.lens_id, "seconds": tr.seconds, "cancelled": tr.cancelled, "n_frames": tr.n_frames, "saved": time.time()}))
    os.replace(tmp, path)


def load_track(path):
    with np.load(path, allow_pickle=False) as z:
        if int(z["schema"]) != SCHEMA:
            raise ValueError("saved by another version")
        m = _jload(z["meta"])
        return Track(index=z["index"], t=z["t"], poses=z["poses"], lost=z["lost"], pairs=z["pairs"], share=z["share"], resid=z["resid"], degen=z["degen"], move=z["move"],
                     turn=z["turn"], photo_sigma=z["photo_sigma"], photo_n=z["photo_n"], params=m["params"], lens_id=m["lens_id"], seconds=m["seconds"], cancelled=m["cancelled"], n_frames=m["n_frames"]), m


def save_map(path, fm):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp.npz"
    extra = {"npic": fm.npic, "thru": fm.thru, "thru_out": fm.thru_out} if fm.has_free() else {}
    np.savez(tmp, schema=SCHEMA, key=fm.key, n=fm.n, pos=fm.pos, spread=fm.spread, t0=fm.t0, t1=fm.t1, rgb=fm.rgb,
             meta=_jdump({"voxel": fm.voxel, "window_s": fm.window_s, "params": fm.params, "lens_id": fm.lens_id, "seconds": fm.seconds, "saved": time.time()}), **extra)
    os.replace(tmp, path)


def load_map(path):
    with np.load(path, allow_pickle=False) as z:
        if int(z["schema"]) != SCHEMA:
            raise ValueError("saved by another version")
        m = _jload(z["meta"])
        have = "npic" in z.files and "thru" in z.files and "thru_out" in z.files
        return FusedMap(voxel=m["voxel"], window_s=m["window_s"], key=z["key"], n=z["n"], pos=z["pos"], spread=z["spread"], t0=z["t0"], t1=z["t1"], rgb=z["rgb"],
                        seconds=m["seconds"], params=m["params"], lens_id=m["lens_id"], npic=z["npic"] if have else None, thru=z["thru"] if have else None,
                        thru_out=z["thru_out"] if have else None), m
