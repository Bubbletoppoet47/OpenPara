"""scan_sim.py - made-up rooms and made-up walks for the scan map's tests (and for the surface mesher's): the true poses are known, so what the program finds can be checked.

    pillar_room(rng)      a 14 x 10 x 3 m room with four pillars, two boxes, a leaning board and a ball
    circle_path(t)        a walk once and a bit round a circle in it, speed changing, the rig turning with the path and swaying
    scans_on(...)         the scans such a walk gives, with the IMU's reading of up and its turn for every scan (the IMU mounted as `mount` says)
    box_room(...)         an empty box room of known size: a closed shape whose volume is known (for the mesher)

Not real data: it shows that the maths finds a path and a surface it was not told, and nothing about a real L2.
"""
import math

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

import sl_core as sc


def box_faces(lo, hi, n, rng, faces=(0, 1, 2, 3, 4, 5)):
    """n points on the faces of the box lo..hi (as many on a face as it is big); `faces` leaves some out (0/1 = -x/+x, 2/3 = -y/+y, 4/5 = -z/+z)."""
    lo, hi = np.array(lo, float), np.array(hi, float)
    d = hi - lo
    areas = np.array([d[1] * d[2], d[1] * d[2], d[0] * d[2], d[0] * d[2], d[0] * d[1], d[0] * d[1]])
    sel = np.array([f in faces for f in range(6)], float)
    k = rng.multinomial(n, areas * sel / (areas * sel).sum())
    out = []
    for face, m in enumerate(k):
        if not m:
            continue
        p = lo + rng.random((m, 3)) * d
        p[:, face // 2] = lo[face // 2] if face % 2 == 0 else hi[face // 2]
        out.append(p)
    return np.concatenate(out)


def pillar_room(rng):
    """A 14 x 10 x 3 m room (walls, floor, ceiling), four pillars, two boxes, a sloped board and a ball: points on their surfaces."""
    parts = [box_faces((-7, -5, 0), (7, 5, 3), 90000, rng)]
    for x, y in ((-3, -2), (3, -2), (-3, 2.5), (3, 2.5)):
        parts.append(box_faces((x - 0.3, y - 0.3, 0), (x + 0.3, y + 0.3, 3), 4000, rng))
    parts.append(box_faces((0.5, -4.5, 0), (2.5, -3, 1.0), 5000, rng))
    parts.append(box_faces((-6, 1, 0), (-4.5, 3.5, 0.6), 4000, rng))
    u, v = rng.random(6000), rng.random(6000)
    parts.append(np.stack([5.0 + 1.5 * u, -2.0 + 3.0 * v, 0.2 + 1.4 * u], axis=1))
    g = rng.normal(size=(5000, 3))
    parts.append(np.array([-1.0, 3.5, 1.0]) + 0.5 * g / np.linalg.norm(g, axis=1, keepdims=True))
    return np.concatenate(parts)


def _rot(yaw, pitch, roll):
    """Turns about z, then y, then x (arrays of the same length): (n,3,3)."""
    cy, sy, cp, sp, cr, sr = np.cos(yaw), np.sin(yaw), np.cos(pitch), np.sin(pitch), np.cos(roll), np.sin(roll)
    n = len(yaw)
    Rz = np.zeros((n, 3, 3)); Rz[:, 0, 0] = cy; Rz[:, 0, 1] = -sy; Rz[:, 1, 0] = sy; Rz[:, 1, 1] = cy; Rz[:, 2, 2] = 1
    Ry = np.zeros((n, 3, 3)); Ry[:, 0, 0] = cp; Ry[:, 0, 2] = sp; Ry[:, 1, 1] = 1; Ry[:, 2, 0] = -sp; Ry[:, 2, 2] = cp
    Rx = np.zeros((n, 3, 3)); Rx[:, 0, 0] = 1; Rx[:, 1, 1] = cr; Rx[:, 1, 2] = -sr; Rx[:, 2, 1] = sr; Rx[:, 2, 2] = cr
    return Rz @ Ry @ Rx


def circle_path(t, seconds=36.0, laps=1.2, radius=2.5, sway=1.0):
    """The rig at times t (array, s): (R (n,3,3) sensor -> world, p (n,3)).  Round a circle of `radius` m about the middle of the room `laps` times in `seconds`, the speed changing
    by about a fifth each way, the yaw following the path, the pitch and the roll swaying (a hand-held rig)."""
    t = np.asarray(t, float)
    f = 2.0 * math.pi * laps / seconds
    ph = f * t + 0.10 * np.sin(2.0 * f * t)
    x, y = radius * np.cos(ph), radius * np.sin(ph)
    yaw = ph + math.pi / 2 + 0.25 * np.sin(0.7 * t)
    pitch = 0.10 * sway * np.sin(0.9 * t)
    roll = 0.08 * sway * np.sin(1.3 * t + 0.4)
    z = 1.3 + 0.06 * sway * np.sin(1.9 * t)
    return _rot(yaw, pitch, roll), np.stack([x, y, z], axis=1)


def scans_on(world, path, seconds, scan_s=0.25, per_scan=2200, view=11.0, noise=0.01, rng=None, mount=None, up_noise=0.02, within=True):
    """The scans of a walk (`path(t)` -> R, p) through `world` (points on surfaces): a handful of the world's points within `view` m of the rig in each, seen from where the rig is
    at the moment of each point.  Every scan also carries the IMU's reading: `up` (which way up is, in the IMU's axes, with a little noise) and `dR` (how the IMU turned since the scan
    before); the IMU is mounted on the LiDAR the way `mount` says (a rotation matrix: a vector in the IMU's axes times it is the same vector in the LiDAR's axes; None = no IMU).
    -> (scans, truth poses (K,4,4), times)."""
    rng = rng or np.random.default_rng(3)
    tree = cKDTree(world)
    n = int(round(seconds / scan_s))
    scans, truth = [], []
    t_mid = (np.arange(n) + 0.5) * scan_s
    Rm, pm = path(t_mid)
    prev = None
    for k in range(n):
        near = np.array(tree.query_ball_point(pm[k], view))
        if len(near) == 0:
            continue
        pick = world[rng.choice(near, size=min(per_scan, len(near)), replace=False)]
        s = rng.random(len(pick)) if within else np.full(len(pick), 0.5)
        if within:
            Rp, pp = path((k + s) * scan_s)
        else:
            Rp, pp = np.repeat(Rm[k][None], len(pick), 0), np.repeat(pm[k][None], len(pick), 0)
        pts = np.einsum("nji,nj->ni", Rp, pick - pp) + rng.normal(0, noise, (len(pick), 3))
        up = dR = None
        if mount is not None:
            g = Rm[k].T @ np.array([0.0, 0.0, 1.0])                                                   # up in the LiDAR's axes
            u = g + rng.normal(0, up_noise, 3)
            up = mount.T @ (u / np.linalg.norm(u)) * 9.81                                             # in the IMU's axes, as an accelerometer at rest reads it
            if prev is not None:
                dR = mount.T @ (Rm[prev].T @ Rm[k]) @ mount
        scans.append(sc.Scan(pts, s, rng.integers(10, 250, len(pts)), t_mid[k], up=up, up_w=0.0 if up is None else 1.0, dR=dR))
        truth.append(sc.pose(Rm[k], pm[k]))
        prev = k
    return scans, np.array(truth), t_mid


def errors(poses, truth):
    """(translation m, rotation degrees) of each pose against the truth, both seen from the first scan (the map's frame is the first scan's)."""
    T0i = sc.inverse(truth[0])
    te, re = [], []
    for T, Tt in zip(poses, truth):
        rel = T0i @ Tt
        te.append(float(np.linalg.norm(T[:3, 3] - rel[:3, 3])))
        re.append(math.degrees(sc.rot_angle(T[:3, :3].T @ rel[:3, :3])))
    return np.array(te), np.array(re)


def mount_example():
    """A way the IMU could be mounted that is not just the identity (turned about all three axes)."""
    return Rotation.from_euler("xyz", [12.0, -25.0, 40.0], degrees=True).as_matrix()


# ------------------------------------------------------------------------------------------------------------------------------ a closed room of known size
def box_room(size=(6.0, 4.0, 2.5), n=120000, rng=None, pillar=None):
    """An empty room: the six faces of a box from (0,0,0) to `size`, with points all over them (and a pillar when asked: (x, y, size) standing on the floor to the ceiling)."""
    rng = rng or np.random.default_rng(5)
    parts = [box_faces((0, 0, 0), size, n, rng)]
    if pillar is not None:
        x, y, s = pillar
        parts.append(box_faces((x - s / 2, y - s / 2, 0.0), (x + s / 2, y + s / 2, size[2]), n // 20, rng))
    return np.concatenate(parts)


# ------------------------------------------------------------------------------------------------------------------------------ rays through a room (for the surface builder)
def _slab(o, d, lo, hi):
    """Distances along rays o + t d (d unit) where they enter and leave the box lo..hi (arrays (n,)); entry > exit where a ray misses."""
    with np.errstate(divide="ignore", invalid="ignore"):
        inv = 1.0 / d
        t1 = (np.asarray(lo) - o) * inv
        t2 = (np.asarray(hi) - o) * inv
    tmin = np.where(np.isnan(t1), -np.inf, np.minimum(t1, t2)).max(axis=1)
    tmax = np.where(np.isnan(t1), np.inf, np.maximum(t1, t2)).min(axis=1)
    return tmin, tmax


def cast_room(origins, dirs, room, boxes=(), walls=(), max_range=60.0):
    """First hit of rays (origins inside the box `room`=(lo,hi)) with the inside of the room, or with a solid box of `boxes` ((lo,hi) each; seen from outside), or with a thin `walls`
    ((lo,hi) each too: a slab that blocks the ray on whichever side it comes from) -> distance (n,).  Rays that start inside a box of `boxes` are not asked."""
    o = np.asarray(origins, float)
    d = np.asarray(dirs, float)
    d = d / np.linalg.norm(d, axis=1, keepdims=True)
    _t0, t_room = _slab(o, d, *room)
    best = np.minimum(t_room, max_range)
    for lo, hi in tuple(boxes) + tuple(walls):
        tn, tx = _slab(o, d, lo, hi)
        hit = (tn <= tx) & (tn > 0)
        best = np.where(hit & (tn < best), tn, best)
    return best


def lidar_cloud(room, boxes, path, seconds, per_second=60000, noise=0.004, rng=None, walls=(), voxel=0.05, max_range=30.0):
    """A walk (`path(t)` -> R, p; the rig must be inside the room and outside the boxes) with a LiDAR that looks every way: random directions, each ray ends at the first surface.
    The hits are put into the Scan map's voxel map (one point per `voxel` cube, with the time it was last seen) -> (points (M,3), time (M,), path times (K,), path positions (K,3))."""
    rng = rng or np.random.default_rng(11)
    n = int(seconds * per_second)
    t = np.sort(rng.random(n) * seconds)
    R, p = path(t)
    d = rng.normal(size=(n, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    dist = cast_room(p, d, room, boxes, walls, max_range)
    ok = dist < max_range - 1e-6
    hits = p[ok] + d[ok] * (dist[ok] + rng.normal(0, noise, ok.sum()))[:, None]
    vm = sc.VoxelMap(voxel)
    tt = t[ok]
    for a in range(0, len(hits), 50000):                    # in blocks of time, as the scans of the map are
        blk = slice(a, a + 50000)
        vm.add(hits[blk], np.full(len(hits[blk]), 100), float(tt[blk].mean()))
    pt = np.linspace(0, seconds, int(seconds * 4) + 1)
    return vm.points().astype(np.float64), vm.seen(), pt, path(pt)[1]
