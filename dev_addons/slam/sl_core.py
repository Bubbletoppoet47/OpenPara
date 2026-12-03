"""sl_core.py - builds a map from the LiDAR points of a recording: where the rig went, and what it saw (numpy and scipy only: no Qt, no PyTorch).

The points of a recording arrive in order of time.  Every `scan_s` seconds of them make one SCAN.  The first scan is the start of the map.  Each next scan is moved (turned and
shifted) until its points lie on the map of the scans before it; that move says where the rig is now.  The scan is then added to the map, and the next one is placed on it.

    Params                    the settings (scan length, how fine the map is, how far to look, which part of the recording)
    scans_of(rec, params)     the scans of a recording opened with the Annotator's bf_session.Recording (its points, the time of each point inside its scan)
    build_map(scans, params)  the whole run -> MapResult: the pose of the rig at every scan, the map as points, and what could not be placed

What it does NOT do (this is the first, simple version): it does not use the IMU, it does not close loops (coming back to a place it has seen), and it does not tell moving things
from still ones, so a map made over a long walk drifts a little and a person who walked by leaves a smear.  The map is in the frame of the LiDAR as it was in the first scan:
which way is up is for the viewer to say (see up_rotation).

How a scan is placed (the idea of KISS-ICP, with the match made along the surface): the rig is taken to keep the speed it had (so the first guess is "as far again as last
time"); the points of the scan are first straightened for that motion (the scan takes 0.1 s, and the rig moves meanwhile); then each point is matched to its nearest map point and
the gap is measured ACROSS the surface there (the way it faces is worked out from the map points around; a point on a bend or an edge is left out), so that sliding along a wall
costs nothing and the points that are far off count less; the best turn and shift of that match is found; this is repeated until it stops changing.  How far a match may reach
follows how wrong the first guess has been so far.
"""
import math
import time
from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import cKDTree

_OFF = 1 << 20                      # voxel numbers are packed into one integer, 21 bits each: a map may reach 1 million voxels from the start in any direction
MAX_WEIGHT = 20.0                   # a map point is the mean of up to this many measurements (older ones fade, so a new measurement is never ignored)
MIN_PAIRS = 40                      # fewer matched points than this and the scan is "lost"
THRESHOLD_MIN, THRESHOLD_MAX = 0.25, 1.5     # how far (m) a point may be from its map point and still be matched
TREE_EVERY = 4                      # the nearest-point search tree is rebuilt at least every this many scans
NEIGHBOURS = 10                     # map points looked at to work out which way the surface faces at a point
FLAT_RATIO = 0.1                    # a surface is flat enough where its thinnest direction holds less than this share of the spread of the next one (variances)
MIN_SPREAD = 0.03                   # ... and the points around must be spread by at least this much (m) in two directions: points along one line say nothing about which way a surface faces
MAP_CHUNK = 65536
_EDGE = 1e-7                          # seconds: rounding of the times must not move a packet from one scan to the next


@dataclass
class Params:
    scan_s: float = 0.2             # seconds of the recording in one scan (0.1 left too little of the made-up recording's view in one scan to be placed steadily)
    voxel: float = 0.10             # the map keeps one point per cube of this size (m)
    max_range: float = 40.0         # points farther than this (m) are left out
    min_range: float = 0.6          # points nearer than this (m) are left out (the rig itself, the person holding it)
    match_voxel: float = 0.30       # the points used to place a scan are thinned to one per cube of this size (m)
    iterations: int = 25            # at most this many rounds of matching for one scan
    start_s: float = 0.0            # use the recording from this second ...
    end_s: float = 0.0              # ... to this one (0 = to the end)
    deskew: bool = True             # straighten the points of a scan for the motion during it

    def checked(self):
        """The same settings with every number held to what the maths can take."""
        p = Params(**self.__dict__)
        p.scan_s = float(min(max(p.scan_s, 0.02), 1.0))
        p.voxel = float(min(max(p.voxel, 0.02), 2.0))
        p.max_range = float(min(max(p.max_range, 2.0), 300.0))
        p.min_range = float(min(max(p.min_range, 0.0), p.max_range / 2))
        p.match_voxel = float(min(max(p.match_voxel, p.voxel), 5.0))
        p.iterations = int(min(max(p.iterations, 1), 200))
        p.start_s = float(max(p.start_s, 0.0))
        p.end_s = float(max(p.end_s, 0.0))
        return p


class Scan:
    """The points of one stretch of the recording: pts (N,3) in the LiDAR's own axes, `s` (N,) where in the scan each was measured (0 = start, 1 = end),
    `inten` (N,) uint8, `t` the time of the middle of the scan (seconds from the start of the recording)."""

    def __init__(self, pts, s, inten, t):
        self.pts = np.asarray(pts, np.float32).reshape(-1, 3)
        self.s = np.asarray(s, np.float32).reshape(-1)
        self.inten = np.asarray(inten, np.uint8).reshape(-1)
        self.t = float(t)


@dataclass
class MapResult:
    times: np.ndarray               # (K,) seconds from the start of the recording, the middle of each scan
    poses: np.ndarray               # (K,4,4) the rig in the map: a point of the rig's own axes times this is the point in the map
    lost: np.ndarray                # (K,) True where the scan could not be placed (its pose is the guess; its points are not in the map)
    points: np.ndarray              # (M,3) float32, the map
    intensity: np.ndarray           # (M,) uint8
    seconds: float = 0.0            # how long the run took
    params: Params = field(default_factory=Params)
    scans_used: int = 0
    cancelled: bool = False

    def path_length(self):
        """How far the rig went (m), along the path of the placed scans."""
        p = self.positions()
        return float(np.sum(np.linalg.norm(np.diff(p, axis=0), axis=1))) if len(p) > 1 else 0.0

    def positions(self):
        return self.poses[:, :3, 3] if len(self.poses) else np.zeros((0, 3))

    def lost_count(self):
        return int(np.sum(self.lost))

    def extent(self):
        """(min, max) corners of the map, or None when it is empty."""
        if not len(self.points):
            return None
        return self.points.min(axis=0), self.points.max(axis=0)

    def summary(self):
        ex = self.extent()
        size = "" if ex is None else "  Size %.1f x %.1f x %.1f m." % tuple(ex[1] - ex[0])
        lost = f"  {self.lost_count()} could not be placed." if self.lost_count() else ""
        return (f"{len(self.points):,} map points from {self.scans_used} scans; the rig went {self.path_length():.1f} m.{size}{lost}  Took {self.seconds:.1f} s."
                + ("  Stopped early." if self.cancelled else ""))


# ------------------------------------------------------------------------------------------------------------------------------ turns
def skew(w):
    return np.array([[0.0, -w[2], w[1]], [w[2], 0.0, -w[0]], [-w[1], w[0], 0.0]])


def rot_exp(w):
    """Rotation vector (axis x angle, radians) -> 3x3 matrix."""
    w = np.asarray(w, float)
    a = float(np.linalg.norm(w))
    if a < 1e-12:
        return np.eye(3) + skew(w)
    K = skew(w / a)
    return np.eye(3) + math.sin(a) * K + (1.0 - math.cos(a)) * (K @ K)


def rot_log(R):
    """3x3 turn matrix -> rotation vector (axis x angle)."""
    c = (np.trace(R) - 1.0) / 2.0
    a = math.acos(min(1.0, max(-1.0, c)))
    if a < 1e-9:
        return np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]]) / 2.0
    if math.pi - a < 1e-5:                                                  # half a turn: the axis is where R has its largest diagonal
        B = (R + np.eye(3)) / 2.0
        k = int(np.argmax(np.diag(B)))
        v = B[:, k] / math.sqrt(max(B[k, k], 1e-12))
        return v / np.linalg.norm(v) * a
    return a / (2.0 * math.sin(a)) * np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])


def rot_angle(R):
    """The angle (radians) a turn matrix turns by."""
    return math.acos(min(1.0, max(-1.0, (np.trace(R) - 1.0) / 2.0)))


def pose(R, t):
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = t
    return T


def orthonormal(T):
    """T with its turn made exact again.  A turn that is a hair off, multiplied by the last move again and again (each scan is placed from the one before), grows by a
    little every time and ends up wildly wrong, so every pose is cleaned as it is made."""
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


def deskew(pts, s, delta):
    """Straightens the points of a scan for the motion during it.  `delta` is how the rig moved between the middle of the last scan and the middle of this one; the rig is taken to keep
    that speed.  A point measured at fraction `s` of the scan (0 to 1) was measured by a rig that was (s - 0.5) of a scan from where it is at the middle; it is moved to where the
    middle position would have seen it."""
    w = rot_log(delta[:3, :3])
    ang = float(np.linalg.norm(w))
    f = (np.asarray(s, np.float64) - 0.5)[:, None]
    p = np.asarray(pts, np.float64)
    if ang > 1e-9:
        a = w / ang
        phi = f * ang
        c, sn = np.cos(phi), np.sin(phi)
        p = p * c + np.cross(a, p) * sn + a * (p @ a)[:, None] * (1.0 - c)
    return (p + f * delta[:3, 3]).astype(np.float32)


# ------------------------------------------------------------------------------------------------------------------------------ voxels
def voxel_keys(p, size):
    ij = np.floor(np.asarray(p, np.float64) / size).astype(np.int64) + _OFF
    ij = np.clip(ij, 0, 2 * _OFF - 1)
    return (ij[:, 0] << 42) | (ij[:, 1] << 21) | ij[:, 2]


def voxel_thin(p, size, inten=None):
    """One point per cube of `size`: the mean of the points in it.  Returns (points float32, intensity uint8 or None, how many points each stands for)."""
    p = np.asarray(p, np.float32).reshape(-1, 3)
    if not len(p):
        return p, (None if inten is None else np.zeros(0, np.uint8)), np.zeros(0, np.int64)
    key = voxel_keys(p, size)
    uniq, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
    inv = inv.reshape(-1)
    out = np.stack([np.bincount(inv, weights=p[:, k], minlength=len(uniq)) for k in range(3)], axis=1) / cnt[:, None]
    mi = None if inten is None else (np.bincount(inv, weights=np.asarray(inten, np.float64), minlength=len(uniq)) / cnt).round().astype(np.uint8)
    return out.astype(np.float32), mi, cnt


class VoxelMap:
    """The map: one point per cube, the mean of what was measured in it.  Points are kept in arrays that grow; a dictionary says which row a cube has."""

    def __init__(self, voxel):
        self.voxel = float(voxel)
        self.index = {}
        self.n = 0
        self.pos = np.zeros((MAP_CHUNK, 3), np.float64)
        self.inten = np.zeros(MAP_CHUNK, np.float32)
        self.weight = np.zeros(MAP_CHUNK, np.float32)

    def _room(self, extra):
        need = self.n + extra
        if need <= len(self.pos):
            return
        cap = max(need, len(self.pos) * 2)
        for name in ("pos", "inten", "weight"):
            old = getattr(self, name)
            new = np.zeros((cap,) + old.shape[1:], old.dtype)
            new[:len(old)] = old
            setattr(self, name, new)

    def add(self, pts, inten):
        """Puts points (in map axes) into the map."""
        p = np.asarray(pts, np.float64).reshape(-1, 3)
        if not len(p):
            return
        key = voxel_keys(p, self.voxel)
        uniq, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
        inv = inv.reshape(-1)
        mean = np.stack([np.bincount(inv, weights=p[:, k], minlength=len(uniq)) for k in range(3)], axis=1) / cnt[:, None]
        mi = np.bincount(inv, weights=np.asarray(inten, np.float64), minlength=len(uniq)) / cnt
        get = self.index.get
        rows = np.fromiter((get(k, -1) for k in uniq.tolist()), np.int64, len(uniq))
        new = rows < 0
        k_new = int(new.sum())
        if k_new:
            self._room(k_new)
            rows[new] = np.arange(self.n, self.n + k_new)
            self.index.update(zip(uniq[new].tolist(), rows[new].tolist()))
            self.n += k_new
        w0 = self.weight[rows].astype(np.float64)
        w1 = w0 + cnt
        self.pos[rows] = (self.pos[rows] * w0[:, None] + mean * cnt[:, None]) / w1[:, None]
        self.inten[rows] = ((self.inten[rows] * w0 + mi * cnt) / w1).astype(np.float32)
        self.weight[rows] = np.minimum(w1, MAX_WEIGHT)

    def points(self):
        return self.pos[:self.n].astype(np.float32)

    def intensity(self):
        return np.clip(np.rint(self.inten[:self.n]), 0, 255).astype(np.uint8)

    def __len__(self):
        return self.n


class Target:
    """Map points in a search tree, and for each point (worked out when it is first wanted) which way the surface faces there and whether it is flat enough to go by."""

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
        """Works out the surface direction at the points `idx` that have none yet."""
        need = np.unique(idx[~self.known[idx]])
        if not len(need):
            return
        k = min(NEIGHBOURS, len(self.pts))
        _d, nb = self.tree.query(self.pts[need], k=k)
        P = self.pts[np.asarray(nb).reshape(len(need), k)]
        c = P - P.mean(axis=1, keepdims=True)
        C = np.einsum("mki,mkj->mij", c, c) / k
        w, v = np.linalg.eigh(C)                                           # ascending: the first direction is the one the points are flattest in
        self.normal[need] = v[:, :, 0]
        self.flat[need] = (w[:, 0] < FLAT_RATIO * w[:, 1]) & (w[:, 1] > MIN_SPREAD ** 2)
        self.known[need] = True


class _Near:
    """The target for the rig's place: the map points near it, built again when the rig has moved a good way from where it was built, or every few scans (the map has grown)."""

    def __init__(self):
        self.target = None
        self.centre = None
        self.age = 0

    def get(self, vmap, where, radius):
        if self.target is None or self.age >= TREE_EVERY or float(np.linalg.norm(where - self.centre)) > 0.25 * radius:
            allp = vmap.points()
            near = allp[np.sum((allp - where.astype(np.float32)) ** 2, axis=1) < radius * radius]
            if len(near) < MIN_PAIRS:
                return None
            self.target = Target(near)
            self.centre = np.array(where, float)
            self.age = 0
        self.age += 1
        return self.target


# ------------------------------------------------------------------------------------------------------------------------------ matching
def register(src, target, T0, threshold, iterations):
    """Moves the points `src` (the rig's own axes) by T0 and then by the small steps that bring them onto the surfaces of `target`.
    Returns (the pose T found, how many points were matched at the end, the mean gap of those) - T is None when too few points found a flat surface to lie on."""
    T = np.array(T0, float)
    k2 = (threshold / 3.0) ** 2
    pairs, mean_r = 0, float("inf")
    for _ in range(iterations):
        p = transform(T, src)
        d, idx = target.tree.query(p, k=1, distance_upper_bound=threshold)
        ok = np.isfinite(d)
        if int(ok.sum()) < MIN_PAIRS:
            return None, int(ok.sum()), float("inf")
        i = idx[ok]
        target.prepare(i)
        use = target.flat[i]
        pairs = int(use.sum())
        if pairs < MIN_PAIRS:
            return None, pairs, float("inf")
        pp = p[ok][use]
        n = target.normal[i[use]]
        r = np.einsum("ij,ij->i", pp - target.pts[i[use]], n)             # the gap across the surface
        w = (k2 / (k2 + r * r)) ** 2
        A = np.concatenate([np.cross(pp, n), n], axis=1)                  # how the gap changes with a small turn (first three) and a small shift (last three)
        Aw = A * w[:, None]
        H = A.T @ Aw
        H[np.diag_indices(6)] += 1e-4 * np.trace(H) / 6.0 + 1e-12         # a little damping: a direction nothing holds (a long smooth corridor) is left as guessed
        x = -np.linalg.solve(H, Aw.T @ r)
        T = pose(rot_exp(x[:3]), x[3:]) @ T
        mean_r = float(np.mean(np.abs(r)))
        if float(np.linalg.norm(x[3:])) < 1e-4 and float(np.linalg.norm(x[:3])) < 1e-4:
            break
    return T, pairs, mean_r


# ------------------------------------------------------------------------------------------------------------------------------ the run
def _in_range(scan, p):
    r = np.linalg.norm(scan.pts, axis=1)
    return np.isfinite(r) & (r >= p.min_range) & (r <= p.max_range)


def build_map(scans, params=None, progress=None, cancel=None, total=None):
    """Places every scan (an iterable of Scan, in order of time) and returns a MapResult.
    progress(done, total, text) is called now and then; cancel() returning True stops the run (what is done so far is returned)."""
    p = (params or Params()).checked()
    t_start = time.perf_counter()
    vmap = VoxelMap(p.voxel)
    near = _Near()
    times, poses, lost = [], [], []
    T_prev = np.eye(4)
    delta = np.eye(4)                       # how the rig moved between the last two scans: the guess for the next
    sum_sq, n_dev = 0.0, 0
    threshold = THRESHOLD_MAX
    cancelled = False
    used = 0
    for k, scan in enumerate(scans):
        if cancel is not None and cancel():
            cancelled = True
            break
        keep = _in_range(scan, p)
        pts, inten, s = scan.pts[keep], scan.inten[keep], scan.s[keep]
        if len(pts) < MIN_PAIRS:
            if poses:                                                            # nothing to place this scan with: it stays where the guess puts it
                T_prev = orthonormal(T_prev @ delta)
                times.append(scan.t)
                poses.append(T_prev.copy())
                lost.append(True)
            continue
        flat = deskew(pts, s, delta) if (p.deskew and poses) else pts
        if not poses:                                                            # the first scan is the start of the map
            T = np.eye(4)
            ok = True
        else:
            guess = orthonormal(T_prev @ delta)
            src, _i, _c = voxel_thin(flat, p.match_voxel)
            tgt = near.get(vmap, guess[:3, 3], p.max_range + 5.0)
            T, ok = None, False
            if tgt is not None:
                T, _pairs, _md = register(src, tgt, guess, threshold, p.iterations)
                ok = T is not None
            if ok:
                T = orthonormal(T)
                dev = inverse(guess) @ T                                         # how far the guess was from what was found
                err = float(np.linalg.norm(dev[:3, 3])) + 2.0 * p.max_range * 0.25 * math.sin(rot_angle(dev[:3, :3]) / 2.0)
                sum_sq += err * err
                n_dev += 1
                threshold = min(THRESHOLD_MAX, max(THRESHOLD_MIN, 3.0 * math.sqrt(sum_sq / n_dev)))
                delta = inverse(T_prev) @ T
            else:
                T = guess
        times.append(scan.t)
        poses.append(T.copy())
        lost.append(not ok)
        if ok:
            vmap.add(transform(T, flat), inten)
            used += 1
        T_prev = T
        if progress is not None and (k % 5 == 0):
            progress(k + 1, total or 0, f"Scan {k + 1}" + (f" of {total}" if total else ""))
    if progress is not None:
        progress(len(poses), total or len(poses), "Done" if not cancelled else "Stopped")
    return MapResult(times=np.array(times, float), poses=np.array(poses, float).reshape(-1, 4, 4), lost=np.array(lost, bool), points=vmap.points(), intensity=vmap.intensity(),
                     seconds=time.perf_counter() - t_start, params=p, scans_used=used, cancelled=cancelled)


# ------------------------------------------------------------------------------------------------------------------------------ from a recording
def scans_of(rec, params=None):
    """The scans of a recording opened with bf_session.Recording: a generator of Scan.  Time is in the recording's own seconds (internal time)."""
    p = (params or Params()).checked()
    t = rec.pk_t
    off = rec.pk_off
    t0 = float(t[0]) + p.start_s
    t_end = float(t[-1]) if p.end_s <= 0 else min(float(t[-1]), float(t[0]) + p.end_s)
    n = max(0, int(math.ceil((t_end - t0) / p.scan_s - 1e-6)))                  # (a stretch of exactly three scans is three, whatever the rounding says)
    for i in range(n):
        ts = t0 + i * p.scan_s
        a = int(np.searchsorted(t, ts - _EDGE, "left"))                  # a packet exactly on the edge belongs to the scan that starts there
        b = int(np.searchsorted(t, ts + p.scan_s - _EDGE, "left"))
        if b <= a:
            continue
        lo, hi = int(off[a]), int(off[b])
        if hi <= lo:
            continue
        which = np.repeat(np.arange(a, b), np.diff(off[a:b + 1]))
        tp = t[which] + rec.pt_dt[lo:hi]
        s = np.clip((tp - ts) / p.scan_s, 0.0, 1.0)
        yield Scan(rec.pts[lo:hi], s, rec.pts_i[lo:hi], ts + 0.5 * p.scan_s - float(t[0]))


def scan_count(rec, params=None):
    p = (params or Params()).checked()
    t = rec.pk_t
    t_end = float(t[-1]) if p.end_s <= 0 else min(float(t[-1]), float(t[0]) + p.end_s)
    return max(0, int(math.ceil((t_end - (float(t[0]) + p.start_s)) / p.scan_s - 1e-6)))


def build_from_recording(rec, params=None, progress=None, cancel=None):
    p = (params or Params()).checked()
    return build_map(scans_of(rec, p), p, progress=progress, cancel=cancel, total=scan_count(rec, p))


# ------------------------------------------------------------------------------------------------------------------------------ which way is up
AXES = {"+X": (1, 0, 0), "-X": (-1, 0, 0), "+Y": (0, 1, 0), "-Y": (0, -1, 0), "+Z": (0, 0, 1), "-Z": (0, 0, -1)}


def up_from_shape(points, positions=None):
    """A guess at which way is up in the map's axes (a unit vector): the direction the map is thinnest in (rooms and streets are wider than they are high), turned so that the
    ground (most of the map) lies below the path of the rig.  A guess: a long corridor is as thin one way as the other, so the viewer lets the person choose."""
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
    """The turn that takes the direction `up` onto +Z (so a map turned by it stands the right way up)."""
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
