"""The scan map's engine and its files (no Qt): sl_core places scans of a made-up room along a path whose true poses are known, straightens a moving scan, marks a scan it cannot
place, stops when asked, tells which way is up, and sl_export writes and reads back .ply, .xyz and the path.
What this cannot show: a real recording of the Gimble's L2 (its real scan pattern, glass, people, drift over minutes)."""
import math
import os
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "dev_addons", "slam"))
import sl_core as sc  # noqa: E402
import sl_export as ex  # noqa: E402

rng = np.random.default_rng(7)


# ---------------------------------------------------------------------------------------------------------------- a made-up room
def box_faces(lo, hi, n, rng):
    """n points on the six faces of the box lo..hi (as many on a face as it is big)."""
    lo, hi = np.array(lo, float), np.array(hi, float)
    d = hi - lo
    areas = np.array([d[1] * d[2], d[1] * d[2], d[0] * d[2], d[0] * d[2], d[0] * d[1], d[0] * d[1]])
    k = rng.multinomial(n, areas / areas.sum())
    out = []
    for face, m in enumerate(k):
        p = lo + rng.random((m, 3)) * d
        p[:, face // 2] = lo[face // 2] if face % 2 == 0 else hi[face // 2]
        out.append(p)
    return np.concatenate(out)


def make_room(rng):
    """A 14 x 10 x 3 m room (walls, floor, ceiling), four pillars, two boxes, a sloped board and a ball: points on their surfaces."""
    parts = [box_faces((-7, -5, 0), (7, 5, 3), 90000, rng)]
    for x, y in ((-3, -2), (3, -2), (-3, 2.5), (3, 2.5)):
        parts.append(box_faces((x - 0.3, y - 0.3, 0), (x + 0.3, y + 0.3, 3), 4000, rng))
    parts.append(box_faces((0.5, -4.5, 0), (2.5, -3, 1.0), 5000, rng))
    parts.append(box_faces((-6, 1, 0), (-4.5, 3.5, 0.6), 4000, rng))
    u, v = rng.random(6000), rng.random(6000)                               # a board leaning on the far wall
    parts.append(np.stack([5.0 + 1.5 * u, -2.0 + 3.0 * v, 0.2 + 1.4 * u], axis=1))
    g = rng.normal(size=(5000, 3))
    parts.append(np.array([-1.0, 3.5, 1.0]) + 0.5 * g / np.linalg.norm(g, axis=1, keepdims=True))
    return np.concatenate(parts)


def Rz(a):
    return np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])


def Ry(a):
    return np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])


def Rx(a):
    return np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])


def truth_pose(t):
    """Where the rig really is at time t (s): it walks a loop-like path with its speed changing, turning as it goes."""
    p = np.array([3.5 * math.sin(0.30 * t), 2.2 * math.sin(0.15 * t) - 0.3 * t * 0.2, 1.3 + 0.10 * math.sin(0.9 * t)])
    R = Rz(0.30 * t) @ Ry(0.08 * math.sin(0.7 * t)) @ Rx(0.05 * math.sin(0.5 * t))
    return sc.pose(R, p)


WORLD = make_room(rng)
from scipy.spatial import cKDTree  # noqa: E402
WORLD_TREE = cKDTree(WORLD)


def make_scans(seconds=10.0, scan_s=0.1, per_scan=4000, within=False, noise=0.01, rng=rng):
    """The scans a rig on truth_pose would give: a different handful of the room's points each time, in the rig's own axes.
    within=True measures every point at its own moment inside the scan (the rig moves meanwhile); False measures the whole scan at its middle."""
    out, poses = [], []
    n = int(round(seconds / scan_s))
    for k in range(n):
        t_mid = (k + 0.5) * scan_s
        Tm = truth_pose(t_mid)
        near = np.array(WORLD_TREE.query_ball_point(Tm[:3, 3], 11.0))
        pick = WORLD[rng.choice(near, size=min(per_scan, len(near)), replace=False)]
        s = rng.random(len(pick)) if within else np.full(len(pick), 0.5)
        pts = np.empty_like(pick)
        for j in range(len(pick)):                                      # (slow but plain) each point as the rig at its moment saw it
            T = truth_pose((k + s[j]) * scan_s) if within else Tm
            pts[j] = (pick[j] - T[:3, 3]) @ T[:3, :3]
        pts = pts + rng.normal(0, noise, pts.shape)
        out.append(sc.Scan(pts, s, rng.integers(10, 250, len(pts)), t_mid))
        poses.append(Tm)
    return out, poses


def errors(res, truth):
    """(translation errors in m, rotation errors in degrees) of the poses against the truth, both taken from the first scan."""
    T0i = sc.inverse(truth[0])
    te, re = [], []
    for T, Tt in zip(res.poses, truth):
        rel = T0i @ Tt
        te.append(float(np.linalg.norm(T[:3, 3] - rel[:3, 3])))
        re.append(math.degrees(sc.rot_angle(T[:3, :3].T @ rel[:3, :3])))
    return np.array(te), np.array(re)


# ---------------------------------------------------------------------------------------------------------------- turns and small parts
for w in ([0.3, -0.2, 0.5], [1e-3, 0, 0], [0, 0, 0], [0, 3.0, 0], [2.0, 1.0, -1.0]):
    w = np.array(w, float)
    back = sc.rot_log(sc.rot_exp(w))
    assert np.allclose(back, w, atol=1e-6), (w, back)
assert abs(sc.rot_angle(sc.rot_exp([0, 0, 0.5])) - 0.5) < 1e-9
assert np.allclose(sc.rot_exp([0, 0, 1.0]), Rz(1.0))
half = sc.rot_exp([0, 0, math.pi])                                       # half a turn: the axis is still found
assert np.allclose(np.abs(sc.rot_log(half)), [0, 0, math.pi], atol=1e-6)
T = sc.pose(Rz(0.4), [1, 2, 3])
assert np.allclose(sc.inverse(T) @ T, np.eye(4), atol=1e-12)
pts = rng.normal(size=(20, 3))
assert np.allclose(sc.transform(sc.inverse(T), sc.transform(T, pts)), pts, atol=1e-9)

p = sc.Params(scan_s=0, voxel=-1, max_range=1e9, min_range=99, match_voxel=0.0, iterations=0, start_s=-5, end_s=-1).checked()
assert 0.02 <= p.scan_s <= 1.0 and p.voxel >= 0.02 and p.max_range <= 300 and p.min_range <= p.max_range / 2 and p.match_voxel >= p.voxel
assert p.iterations >= 1 and p.start_s == 0.0 and p.end_s == 0.0
assert sc.Params().checked() == sc.Params(), "sensible settings are left as they are"

# straightening: the rig keeps its speed over the scan, so a point measured at the start / end of it is moved half a step back / forward
delta = sc.pose(np.eye(3), [0.10, 0.0, 0.0])
q = np.array([[5.0, 0, 0]] * 3)
out = sc.deskew(q, [0.0, 0.5, 1.0], delta)
assert np.allclose(out[:, 0], [5.0 - 0.05, 5.0, 5.0 + 0.05], atol=1e-6) and np.allclose(out[:, 1:], 0, atol=1e-9), out
assert np.allclose(sc.deskew(q, [0.0, 0.5, 1.0], np.eye(4)), q, atol=1e-6), "no motion, no change"
turn = sc.pose(Rz(0.2), [0, 0, 0])                                         # a turn of 0.2 rad over the scan: a point at the end is turned 0.1 rad back about z
o2 = sc.deskew(np.array([[1.0, 0, 0]]), [1.0], turn)
assert np.allclose(o2[0], [math.cos(0.1), math.sin(0.1), 0], atol=1e-6), o2

k, i, c = sc.voxel_thin(np.array([[0.01, 0.01, 0.01], [0.03, 0.03, 0.03], [0.51, 0.0, 0.0]]), 0.1, np.array([10, 30, 200]))
assert len(k) == 2 and sorted(c.tolist()) == [1, 2] and sorted(i.tolist()) == [20, 200], (k, i, c)
assert np.allclose(sorted(k[:, 0].tolist()), [0.02, 0.51], atol=1e-6)
e0, _, e1 = sc.voxel_thin(np.zeros((0, 3)), 0.1, np.zeros(0))
assert len(e0) == 0 and len(e1) == 0

vm = sc.VoxelMap(0.1)
vm.add(np.array([[0.01, 0.01, 0.01], [0.05, 0.05, 0.05]]), np.array([100, 100]))
assert len(vm) == 1 and np.allclose(vm.points()[0], [0.03, 0.03, 0.03], atol=1e-6)
vm.add(np.array([[0.03, 0.03, 0.03]]), np.array([200]))
assert len(vm) == 1 and vm.weight[0] == 3 and 120 <= vm.intensity()[0] <= 140, "a cube holds the mean of what was measured in it (here three points)"
for _ in range(30):
    vm.add(np.array([[0.03, 0.03, 0.03]]), np.array([0]))
assert vm.weight[0] == sc.MAX_WEIGHT, "older measurements fade: the weight is held, so a new one always counts"
big = rng.random((200000, 3)) * 100.0
vm2 = sc.VoxelMap(0.1)
vm2.add(big, np.zeros(len(big), np.uint8))
assert len(vm2) > sc.MAP_CHUNK and len(vm2.points()) == len(vm2), "the map grows past its first room"
assert len(set(map(tuple, np.floor(vm2.points() / 0.1).astype(int).tolist()))) == len(vm2), "one point per cube"

# ---------------------------------------------------------------------------------------------------------------- placing scans on a path with known poses
scans, truth = make_scans(seconds=10.0)
calls = []
res = sc.build_map(scans, sc.Params(), progress=lambda d, t, s: calls.append((d, t, s)), total=len(scans))
te, re = errors(res, truth)
print("plain path: translation error mean %.3f max %.3f m, rotation max %.2f deg, %d points, %.1f s" % (te.mean(), te.max(), re.max(), len(res.points), res.seconds))
assert len(res.poses) == len(scans) == len(res.times) == len(res.lost) and res.lost_count() == 0 and res.scans_used == len(scans)
assert te.max() < 0.15 and te.mean() < 0.06, (te.mean(), te.max())
assert re.max() < 1.5, re.max()
assert len(res.points) > 5000 and res.intensity.shape == (len(res.points),) and res.intensity.dtype == np.uint8
first = [(d, t) for d, t, s in calls if s.startswith("Scan ") or s in ("Done", "Stopped")]            # the placing; the second look (loops, the map built again) reports after it
assert first and first[-1] == (len(scans), len(scans)) and [d for d, _t in first] == sorted(d for d, _t in first), first[-3:]
assert all(0 <= d <= t for d, t, _s in calls if t), "no report is further along than its total"
assert abs(res.path_length() - sum(np.linalg.norm(np.diff(np.array([t[:3, 3] for t in truth]), axis=0), axis=1))) < 0.5, "the path is as long as the true one"
ex_lo, ex_hi = res.extent()
assert 10 < (ex_hi - ex_lo)[0] < 20, "the map is the size of the room (14 m)"
assert "map points" in res.summary() and "could not be placed" not in res.summary()
assert res.seen is not None and res.seen.shape == (len(res.points),) and not np.isnan(res.seen).any(), "every map point says which scan saw it last"
assert res.seen.min() >= res.times.min() - 1e-9 and res.seen.max() <= res.times.max() + 1e-9 and len(np.unique(res.seen)) > 10

# a scan that is not of this place at all: it is marked, its points stay out of the map, and the next scan is placed again
bad = list(scans)
junk = sc.Scan(rng.random((3000, 3)) * 30.0 - 15.0, np.full(3000, 0.5), np.zeros(3000, np.uint8), scans[40].t)
bad[40] = junk
res2 = sc.build_map(bad, sc.Params())
te2, _re2 = errors(res2, truth)
assert res2.lost[40] and res2.lost_count() == 1, res2.lost.nonzero()
assert te2[41:].max() < 0.25, "after the lost scan the rig is found again (%.3f)" % te2[41:].max()
assert res2.scans_used == len(bad) - 1 and "could not be placed" in res2.summary()

# a long stretch that cannot be placed: the guess slows down and stays near where the rig last was seen (it does not fly off at the speed it had)
gap = list(scans)
for k in range(30, 42):
    gap[k] = sc.Scan(np.zeros((5, 3)) + 3.0, np.zeros(5), np.zeros(5, np.uint8), scans[k].t)
res4 = sc.build_map(gap, sc.Params(use_imu=False, close_loops=False))
pos4 = res4.positions()
step4 = float(np.linalg.norm(pos4[29] - pos4[28]))
assert step4 > 0.05 and res4.lost[30:42].all() and not res4.lost[:30].any(), (step4, res4.lost.nonzero())
assert np.linalg.norm(pos4[41] - pos4[29]) < 2.2 * step4, "12 lost scans: the guess went %.2f m from the last placed scan (one step is %.3f m)" % (np.linalg.norm(pos4[41] - pos4[29]), step4)
f = sc.fade(sc.pose(Rz(0.4), [0.2, 0.0, 0.0]), 0.5)
assert np.allclose(f[:3, 3], [0.1, 0, 0]) and abs(sc.rot_angle(f[:3, :3]) - 0.2) < 1e-9, "fade makes a move half as big, shift and turn"
assert np.allclose(sc.fade(sc.pose(np.eye(3), [1.0, 2.0, 3.0]), 0.0), np.eye(4))

# a match that says the rig flew is not believed (here: a limit far below the speed of the made-up walk)
slow = sc.build_map(scans, sc.Params(use_imu=False, close_loops=False, max_speed=0.1))
assert slow.lost_count() > len(scans) // 2, "with a speed limit far below the real speed most matches are refused (%d lost)" % slow.lost_count()
assert sc.Params(max_speed=-1.0, max_turn=0.0).checked().max_speed == 0.1 and sc.Params(max_turn=0.0).checked().max_turn == 10.0

# stopping
n_seen = []


def stop_after_five():
    n_seen.append(1)
    return len(n_seen) > 5


res3 = sc.build_map(scans, sc.Params(), cancel=stop_after_five)
assert res3.cancelled and len(res3.poses) == 5 and "Stopped early" in res3.summary()

# too little to go on
none = sc.build_map([sc.Scan(np.zeros((5, 3)) + 3.0, np.zeros(5), np.zeros(5, np.uint8), 0.0)], sc.Params())
assert len(none.poses) == 0 and len(none.points) == 0 and none.extent() is None and none.path_length() == 0.0
assert len(sc.build_map([], sc.Params()).poses) == 0

# the rig moves while a scan is taken: straightening it for that motion gives a truer path than not doing so
mscans, mtruth = make_scans(seconds=8.0, within=True, per_scan=2500, noise=0.005, rng=np.random.default_rng(11))
on = sc.build_map(mscans, sc.Params(deskew=True))
off = sc.build_map(mscans, sc.Params(deskew=False))
te_on, _ = errors(on, mtruth)
te_off, _ = errors(off, mtruth)
print("moving scans: error with straightening mean %.3f max %.3f, without mean %.3f max %.3f" % (te_on.mean(), te_on.max(), te_off.mean(), te_off.max()))
assert te_on.mean() < 0.08 and te_on.max() < 0.2, (te_on.mean(), te_on.max())
assert te_on.mean() <= te_off.mean() * 1.05, "straightening must not make it worse"

# ---------------------------------------------------------------------------------------------------------------- scans out of a recording
class Rec:
    """Just what scans_of reads of a bf_session.Recording: 100 packets of 10 points, 0.01 s apart, the points of a packet 0.0001 s apart."""
    def __init__(self):
        n, m = 100, 10
        self.pk_t = 50.0 + np.arange(n) * 0.01
        self.pk_off = np.arange(n + 1) * m
        self.pts = np.arange(n * m * 3, dtype=np.float32).reshape(-1, 3) * 0.001 + 1.0
        self.pts_i = (np.arange(n * m) % 256).astype(np.uint8)
        self.pt_dt = np.tile(np.arange(m) * 1e-4, n).astype(np.float32)


rec = Rec()
sl = list(sc.scans_of(rec, sc.Params(scan_s=0.1)))
assert len(sl) == sc.scan_count(rec, sc.Params(scan_s=0.1)) == 10
assert all(len(s.pts) == 100 for s in sl) and np.allclose([s.t for s in sl], 0.05 + 0.1 * np.arange(10), atol=1e-9), [(len(s.pts), s.t) for s in sl]
assert sum(len(s.pts) for s in sl) == len(rec.pts), "no point is lost or counted twice between scans"
assert all(0.0 <= s.s.min() and s.s.max() <= 1.0 for s in sl) and sl[0].s[0] == 0.0 and 0.85 < sl[0].s[-1] < 1.0, (sl[0].s[0], sl[0].s[-1])
part = list(sc.scans_of(rec, sc.Params(scan_s=0.1, start_s=0.3, end_s=0.6)))
assert len(part) == 3 and abs(part[0].t - 0.35) < 1e-9 and sc.scan_count(rec, sc.Params(scan_s=0.1, start_s=0.3, end_s=0.6)) == 3
assert np.allclose(part[0].pts, rec.pts[300:400])

# ---------------------------------------------------------------------------------------------------------------- which way is up
flat = np.stack([rng.uniform(-10, 10, 20000), rng.uniform(-6, 6, 20000), rng.uniform(0, 0.4, 20000)], axis=1)       # a wide map, a thin one: the floor
path = np.stack([np.linspace(-5, 5, 50), np.zeros(50), np.full(50, 1.4)], axis=1)                                   # the rig walked 1.4 m above it
up = sc.up_from_shape(flat, path)
assert up[2] > 0.99, up
up2 = sc.up_from_shape(flat * np.array([1, 1, -1]), path * np.array([1, 1, -1]))                                    # the same map upside down
assert up2[2] < -0.99, up2
for u in ([0, 0, 1], [0, 0, -1], [1, 0, 0], [0.3, -0.5, 0.8], [0, -1, 0]):
    u = np.array(u, float) / np.linalg.norm(u)
    Rm = sc.up_rotation(u)
    assert np.allclose(Rm @ u, [0, 0, 1], atol=1e-9) and abs(np.linalg.det(Rm) - 1) < 1e-9 and np.allclose(Rm @ Rm.T, np.eye(3), atol=1e-9), u
assert np.allclose(sc.up_from_shape(np.zeros((3, 3))), [0, 0, 1])

# ---------------------------------------------------------------------------------------------------------------- files
tmp = tempfile.mkdtemp(prefix="slam_core_")
pts = (rng.random((5000, 3)) * 20 - 10).astype(np.float32)
it = rng.integers(0, 256, 5000).astype(np.uint8)
f_ply = os.path.join(tmp, "m.ply")
assert ex.write_ply(f_ply, pts, it) == 5000
head = open(f_ply, "rb").read(300)
assert head.startswith(b"ply\nformat binary_little_endian 1.0") and b"element vertex 5000" in head and b"property uchar intensity" in head
back, bi = ex.read_ply(f_ply)
assert np.array_equal(back, pts) and np.array_equal(bi, it)
Rm = sc.up_rotation([1, 0, 0])
ex.write_ply(f_ply, pts, it, Rm)
back, _bi = ex.read_ply(f_ply)
assert np.allclose(back, pts @ Rm.T, atol=1e-5), "points are written turned the way up"
try:
    ex.write_ply(f_ply, pts, it[:10])
    raise AssertionError("one intensity per point is needed")
except ValueError:
    pass
tt = rng.random(5000) * 100
ex.write_ply(f_ply, pts, it, None, tt)                                      # with the time of each point
assert b"property double time" in open(f_ply, "rb").read(300)
back, bi = ex.read_ply(f_ply)
assert np.array_equal(back, pts) and np.array_equal(bi, it), "the time property does not disturb the points"
assert np.array_equal(ex.read_ply_times(f_ply), tt)
ex.write_ply(f_ply, pts, it)
assert ex.read_ply_times(f_ply) is None, "a file without times says so"
try:
    ex.write_ply(f_ply, pts, it, None, tt[:7])
    raise AssertionError("one time per point is needed")
except ValueError:
    pass
open(os.path.join(tmp, "x.ply"), "wb").write(b"not a ply")
try:
    ex.read_ply(os.path.join(tmp, "x.ply"))
    raise AssertionError("a file that is not a .ply is refused")
except ValueError:
    pass
assert ex.write_ply(os.path.join(tmp, "empty.ply"), np.zeros((0, 3))) == 0 and len(ex.read_ply(os.path.join(tmp, "empty.ply"))[0]) == 0

f_xyz = os.path.join(tmp, "m.xyz")
assert ex.write_xyz(f_xyz, pts[:100], it[:100]) == 100
lines = open(f_xyz).read().splitlines()
assert len(lines) == 100 and len(lines[0].split()) == 4 and int(lines[0].split()[3]) == int(it[0]) and abs(float(lines[5].split()[1]) - float(pts[5, 1])) < 1e-3

f_csv = os.path.join(tmp, "p.csv")
times = res.times[:20]
assert ex.write_path(f_csv, times, res.poses[:20]) == 20
rows = [ln.split() for ln in open(f_csv).read().splitlines() if not ln.startswith("#")]
assert len(rows) == 20 and all(len(r) == 8 for r in rows)
for r, T in zip(rows, res.poses[:20]):
    x, y, z, w = (float(v) for v in r[4:8])
    n = math.sqrt(x * x + y * y + z * z + w * w)
    assert abs(n - 1) < 1e-5 and np.allclose([float(v) for v in r[1:4]], T[:3, 3], atol=1e-3)
    Rq = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                   [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                   [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    assert np.allclose(Rq, T[:3, :3], atol=1e-4), "the turn written is the turn of the pose"
half_turn = np.array([sc.pose(Rx(math.pi), [0, 0, 0])])                      # a turn of 180 degrees (the trace is -1): the other branch of the quaternion maths
ex.write_path(f_csv, [0.0], half_turn)
r = [float(v) for v in [ln for ln in open(f_csv).read().splitlines() if not ln.startswith("#")][0].split()[4:8]]
assert abs(abs(r[0]) - 1) < 1e-6 and abs(r[3]) < 1e-6, r

assert ex.free_name(os.path.join(tmp, "nothing.ply")) == os.path.join(tmp, "nothing.ply")
assert ex.free_name(f_ply) == os.path.join(tmp, "m (2).ply")
open(os.path.join(tmp, "m (2).ply"), "wb").close()
assert ex.free_name(f_ply) == os.path.join(tmp, "m (3).ply")

print("OK test_slam_core")
