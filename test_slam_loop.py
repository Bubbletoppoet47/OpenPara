"""The scan map's second look (no Qt): the IMU (sl_imu), the mounting of the IMU found from the turns, gravity, loop closure and the adjusted path (sl_graph), and build_map using them.
Made-up walks with known true poses (tests_support/scan_sim.py); a drifting path is made by bending the true one a little more at every step.
What this cannot show: a real recording of the Gimble's L2 (its real IMU axes, noise and bumps; glass; people)."""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "dev_addons", "slam"), os.path.join(HERE, "tests_support")]
import scan_sim as ss  # noqa: E402
import sl_core as sc  # noqa: E402
import sl_graph as sg  # noqa: E402
import sl_imu  # noqa: E402

checks = 0


def check(cond, what):
    global checks
    checks += 1
    if not cond:
        print("FAIL:", what)
        sys.exit(1)


def Rz(a):
    return np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])


def Rx(a):
    return np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])


def deg(R):
    return math.degrees(sc.rot_angle(R))


# ---------------------------------------------------------------------------------------------------------------- the IMU of a recording
t = np.arange(0.0, 20.0, 0.004)                                                   # 250 samples a second
w = np.zeros((len(t), 3)); w[:, 2] = 0.5                                          # turning about z at 0.5 rad/s
a = np.tile([0.0, 0.0, 9.81], (len(t), 1))
imu = sl_imu.ImuTrack(t, w, a)
R = imu.rotation_between(2.0, 6.0)
check(R is not None and abs(deg(R) - math.degrees(2.0)) < 0.05 and np.allclose(R, Rz(2.0), atol=1e-3), "a steady turn of 0.5 rad/s for 4 s is a turn of 2 rad about z")
w2 = np.zeros((len(t), 3)); w2[:, 0] = 0.3; w2[len(t) // 2:, 1] = 0.4
imu2 = sl_imu.ImuTrack(t, w2, a)
R2 = imu2.rotation_between(1.0, 9.0)
check(np.allclose(imu2.rotation_between(1.0, 5.0) @ imu2.rotation_between(5.0, 9.0), R2, atol=1e-6), "the turn from a to b is the turn from a to c and then from c to b")
check(imu.rotation_between(-5.0, 1.0) is None and imu.rotation_between(1.0, 40.0) is None, "a time the IMU does not cover has no turn")
u, uw = imu.up_between(3.0, 3.25)
check(np.allclose(u, [0, 0, 1]) and uw > 0.99, "still, the accelerometer says up with full trust")
a_push = a.copy(); a_push[(t >= 3.0) & (t < 3.5), 0] = 9.0                         # for half a second a push as strong as gravity: the reading is 1.4 times the usual size
u2, uw2 = sl_imu.ImuTrack(t, w, a_push).up_between(3.0, 3.25)
check(uw2 < 0.05, "a reading much bigger than gravity is hardly trusted")
check(sl_imu.ImuTrack(t, w, a_push).up_between(4.0, 4.25)[1] > 0.99, "... and the rest of the time it is trusted")
check(imu.up_between(-3.0, -2.0) == (None, 0.0), "no reading outside the time covered")
check(sl_imu.ImuTrack.of(type("Rec", (), {"imu_t": t[:5], "imu_w": w[:5], "imu_a": a[:5]})()) is None, "five samples are no IMU")
check(sl_imu.ImuTrack.of(type("Rec", (), {})()) is None, "a recording with no IMU fields has none")
tt = np.concatenate([t[:100], t[:100], t[100:]])                                    # repeated and unordered stamps do not break it
check(len(sl_imu.ImuTrack(tt, np.zeros((len(tt), 3)), np.tile([0, 0, 9.8], (len(tt), 1))).t) == len(t), "repeated stamps are dropped")

# ---------------------------------------------------------------------------------------------------------------- the mounting from the turns
mount = ss.mount_example()
rng = np.random.default_rng(1)
K = 120
true_R = [np.eye(3)]
for k in range(1, K):
    ax = rng.normal(size=3); ax /= np.linalg.norm(ax)
    true_R.append(true_R[-1] @ sc.rot_exp(ax * math.radians(rng.uniform(1.0, 4.0))))
poses = np.array([sc.pose(Rk, [0.1 * k, 0, 0]) for k, Rk in enumerate(true_R)])
dRs = [None] + [mount.T @ (true_R[k - 1].T @ true_R[k]) @ mount for k in range(1, K)]
m = sg.estimate_mounting(poses, np.zeros(K, bool), dRs)
check(m.ok and deg(m.R @ mount.T) < 0.05 and abs(m.scale - 1) < 1e-6, f"the mounting is found from turns about all axes ({deg(m.R @ mount.T):.3f} deg off): {m.note}")
dRn = [None] + [sc.rot_exp(sc.rot_log(d) + rng.normal(0, 0.001, 3)) for d in dRs[1:]]                  # (0.06 degrees of noise on every turn of 1 to 4 degrees)
m = sg.estimate_mounting(poses, np.zeros(K, bool), dRn)
check(m.ok and deg(m.R @ mount.T) < 0.5, f"... also with noise on the gyro ({deg(m.R @ mount.T):.3f} deg off)")
lost = np.zeros(K, bool); lost[::7] = True
m = sg.estimate_mounting(poses, lost, dRs)
check(m.ok and deg(m.R @ mount.T) < 0.05, "scans that could not be placed are left out of the comparison")
dRbig = [None] + [sc.rot_exp(sc.rot_log(d) * 1.6) for d in dRs[1:]]
m = sg.estimate_mounting(poses, np.zeros(K, bool), dRbig)
check(not m.ok and "times as far" in m.note, f"an IMU that turns 1.6 times as far as the LiDAR is not used: {m.note}")
dRrand = [None] + [sc.rot_exp(rng.normal(size=3) * 0.03) for _ in range(1, K)]
m = sg.estimate_mounting(poses, np.zeros(K, bool), dRrand)
check(not m.ok, f"turns that have nothing to do with the LiDAR's are not used: {m.note}")
one = [np.eye(3)]
for k in range(1, K):
    one.append(one[-1] @ Rz(math.radians(2.0)))
poses1 = np.array([sc.pose(Rk, [0.1 * k, 0, 0]) for k, Rk in enumerate(one)])
m = sg.estimate_mounting(poses1, np.zeros(K, bool), [None] + [mount.T @ (one[k - 1].T @ one[k]) @ mount for k in range(1, K)])
check(not m.ok and "one axis" in m.note, f"a turn about one axis cannot tell the mounting: {m.note}")
still = np.array([sc.pose(np.eye(3), [0, 0, 0]) for _ in range(K)])
m = sg.estimate_mounting(still, np.zeros(K, bool), [None] + [np.eye(3)] * (K - 1))
check(not m.ok and "turned only" in m.note, f"a rig that did not turn gives nothing to go by: {m.note}")
check(not sg.estimate_mounting(poses[:10], np.zeros(10, bool), dRs[:10]).ok, "too few scans")

# ---------------------------------------------------------------------------------------------------------------- gravity
up_true = np.array([0.1, -0.2, 0.97]); up_true /= np.linalg.norm(up_true)
Rm = [sc.rot_exp(rng.normal(size=3) * 0.1) @ Rz(0.05 * k) for k in range(K)]                   # a rig turning about, tilted a little
posesg = np.array([sc.pose(Rk, [0, 0, 0]) for Rk in Rm])
ups = [mount.T @ (Rk.T @ up_true) * 9.81 for Rk in Rm]
mm = sg.Mounting(R=mount, ok=True)
um, ug, wg, agree = sg.gravity_map(posesg, ups, [1.0] * K, mm)
check(um is not None and deg(sc.rot_exp(np.cross(um, up_true))) < 0.01 and agree > 0.9999, f"the direction of up in the map is found ({agree:.4f})")
um2, _u, _w, agree2 = sg.gravity_map(posesg, ups, [1.0] * K, sg.Mounting(R=np.eye(3), ok=True))
check(agree2 < sg.GRAVITY_AGREE, f"with the wrong mounting the readings do not agree ({agree2:.2f})")
check(sg.gravity_map(posesg, [None] * K, [0.0] * K, mm)[0] is None, "no readings, no direction")

# ---------------------------------------------------------------------------------------------------------------- scans of a recording (with an IMU)
class Rec:
    """Just what scans_of reads of a bf_session.Recording: 100 packets of 10 points 0.01 s apart, and an IMU turning about z at 1 rad/s with gravity along its y axis."""
    def __init__(self, imu=True):
        n, m_ = 100, 10
        self.pk_t = 50.0 + np.arange(n) * 0.01
        self.pk_off = np.arange(n + 1) * m_
        self.pts = np.arange(n * m_ * 3, dtype=np.float32).reshape(-1, 3) * 0.001 + 1.0
        self.pts_i = (np.arange(n * m_) % 256).astype(np.uint8)
        self.pt_dt = np.tile(np.arange(m_) * 1e-4, n).astype(np.float32)
        if imu:
            self.imu_t = 49.0 + np.arange(0, 3.0, 0.004)
            self.imu_w = np.tile([0.0, 0.0, 1.0], (len(self.imu_t), 1))
            self.imu_a = np.tile([0.0, 9.81, 0.0], (len(self.imu_t), 1))


rec = Rec()
ss_ = list(sc.scans_of(rec, sc.Params(scan_s=0.1)))
check(len(ss_) == 10 and ss_[0].dR is None and all(s.dR is not None for s in ss_[1:]), "every scan but the first has the turn since the one before")
check(all(abs(deg(s.dR) - math.degrees(0.1)) < 0.05 for s in ss_[1:]), "... 0.1 s at 1 rad/s is 0.1 rad")
check(all(np.allclose(s.up, [0, 1, 0]) and s.up_w > 0.99 for s in ss_), "... and which way is up")
check(all(s.up is None and s.dR is None and s.up_w == 0.0 for s in sc.scans_of(rec, sc.Params(scan_s=0.1, use_imu=False))), "use_imu off: no IMU on the scans")
check(all(s.up is None for s in sc.scans_of(rec, sc.Params(scan_s=0.1), with_imu=False)), "with_imu=False: none either")
check(all(s.up is None and s.dR is None for s in sc.scans_of(Rec(imu=False), sc.Params(scan_s=0.1))), "a recording without an IMU gives scans without")
p = sc.Params(scan_s=-1, loop_radius=0, loop_min_s=0, loop_min_arc=-4, loop_every_s=99999).checked()
check(p.loop_radius >= 0.2 and p.loop_min_s >= 2 and p.loop_min_arc >= 0.5 and p.loop_every_s <= 30 and p.scan_s >= 0.02, "the loop settings are held to what the maths can take")

# ---------------------------------------------------------------------------------------------------------------- a walk round a room, from the scans to the map
rng = np.random.default_rng(3)
world = ss.pillar_room(rng)
scans, truth, _tm = ss.scans_on(world, ss.circle_path, 36.0, scan_s=0.25, per_scan=2200, rng=rng, mount=mount)
P = sc.Params(scan_s=0.25)
plain = sc.build_map(scans, sc.Params(scan_s=0.25, close_loops=False, use_imu=False))
te0, re0 = ss.errors(plain.poses, truth)
check(plain.notes == [] and plain.loops == [] and plain.up is None and plain.poses_before is None, "with both switched off nothing is added to the result")
calls = []
res = sc.build_map(scans, P, progress=lambda d, t_, s: calls.append(s), total=len(scans))
te, re = ss.errors(res.poses, truth)
print("round the room: error before %.3f / %.3f m (mean / max), after %.3f / %.3f; %d loops; %d points; %.1f s" % (te0.mean(), te0.max(), te.mean(), te.max(), len(res.loops), len(res.points), res.seconds))
check(te.max() < 0.08 and te.mean() < 0.03 and re.max() < 1.0, f"the walk is placed right (max {te.max():.3f} m)")
check(te.mean() <= te0.mean() * 1.5 + 0.005, "the second look does not make a good path worse")
check(len(res.loops) >= 3 and all(l.i < l.j and (l.j - l.i) * 0.25 >= P.loop_min_s for l in res.loops), f"loops are found where the rig came back ({len(res.loops)})")
up_t = truth[0][:3, :3].T @ np.array([0.0, 0.0, 1.0])
check(res.up is not None and deg(sc.rot_exp(np.cross(res.up, up_t))) < 1.0, f"up in the map is the true up ({res.up})")
check(any("IMU mounting found" in n for n in res.notes) and any("loop closures" in n for n in res.notes) and any("level" in n for n in res.notes), res.notes)
check(res.poses_before is not None and res.poses_before.shape == res.poses.shape and res.loop_gap() is not None, "the path as first placed is kept, and the gap of the loops can be asked")
check(abs(len(res.points) - len(plain.points)) < 0.05 * len(plain.points), "the map built again is as big as the first one")
check({"Looking for loops", "Adjusting the path"} <= {c.split(" (")[0] for c in calls} and any(c.startswith("Building the map again") for c in calls), "the stages report")
check("loop closures" in res.summary(), "the summary says what was done")
mn = sg.estimate_mounting(res.poses_before, res.lost, [None] + [s.dR for s in scans[1:]])
check(mn.ok and deg(mn.R @ mount.T) < 0.3, f"the mounting of the IMU is found from the walk ({deg(mn.R @ mount.T):.3f} deg off, {mn.note})")

# an IMU that is wrong (turns that mean nothing): left out, and the path is as without it
bad = []
for s in scans:
    bad.append(sc.Scan(s.pts, s.s, s.inten, s.t, up=rng.normal(size=3), up_w=1.0, dR=sc.rot_exp(rng.normal(size=3) * 0.05)))
rb = sc.build_map(bad, sc.Params(scan_s=0.25, close_loops=False))
check(rb.up is None and any("left out" in n or "do not agree" in n or "could not" in n for n in rb.notes) and rb.poses_before is None, f"a wrong IMU is not used: {rb.notes}")
check(np.allclose(rb.poses, plain.poses, atol=1e-9), "... and the path is the one the LiDAR gave")
# no IMU at all
noimu = [sc.Scan(s.pts, s.s, s.inten, s.t) for s in scans]
rn = sc.build_map(noimu, sc.Params(scan_s=0.25, close_loops=False))
check(rn.up is None and any("no IMU" in n for n in rn.notes) and rn.poses_before is None and np.allclose(rn.poses, plain.poses), f"scans without an IMU: the map says so and is not levelled ({rn.notes})")

# a one-shot generator of scans works too (it is kept for the second look)
rg = sc.build_map((s for s in scans), P)
check(len(rg.poses) == len(scans) and len(rg.loops) >= 1 and abs(len(rg.points) - len(res.points)) < 0.02 * len(res.points), "scans from a generator are used twice")

# stopping during the second look leaves the first result
n_calls = [0]


def stop_in_loops():
    n_calls[0] += 1
    return n_calls[0] > len(scans) + 8


rc = sc.build_map(scans, P, cancel=stop_in_loops)
check(len(rc.poses) == len(scans), "stopped in the loop search: the path as placed is returned")

# ---------------------------------------------------------------------------------------------------------------- a path that drifts: loops pull it back
scans0, truth0, _ = ss.scans_on(world, ss.circle_path, 36.0, scan_s=0.25, per_scan=2200, rng=np.random.default_rng(8), mount=mount, within=False)
T0i = sc.inverse(truth0[0])
base = np.array([T0i @ T for T in truth0])                                          # the true path, in the first scan's frame
thins = [sc.voxel_thin(s.pts, P.match_voxel)[0].astype(np.float32) for s in scans0]
lost0 = np.zeros(len(base), bool)
Kb = len(base)
dr = np.array([sc.pose(Rz(math.radians(0.06) * k), [0.0012 * k, -0.0006 * k, 0.0]) for k in range(Kb)])      # a little more turn and shift at every step
drift = np.einsum("kij,kjl->kil", dr, base)
te_d, re_d = ss.errors(drift, truth0)
gr = sg.close(drift, lost0, thins, [None] * Kb, [0.0] * Kb, [None] * Kb, sc.Params(scan_s=0.25, use_imu=False))
te_c = np.array([np.linalg.norm(T[:3, 3] - B[:3, 3]) for T, B in zip(gr.poses, base)])
re_c = np.array([deg(T[:3, :3].T @ B[:3, :3]) for T, B in zip(gr.poses, base)])
print("drifting path: error before mean %.3f max %.3f m (%.1f deg), after mean %.3f max %.3f m (%.1f deg); %d loops, gap %.2f m / %.1f deg -> %.2f m / %.1f deg"
      % (te_d.mean(), te_d.max(), re_d.max(), te_c.mean(), te_c.max(), re_c.max(), len(gr.loops), *gr.gap_before(), *gr.gap_after()))
check(te_d.max() > 0.25 and re_d.max() > 5.0, "the made-up drift is a real one")
check(gr.changed and len(gr.loops) >= 2, f"loops are found on a drifting path ({len(gr.loops)})")
check(gr.gap_before()[0] > 0.2 and gr.gap_before()[1] > 4.0, f"the gap the loops show is the drift ({gr.gap_before()})")
check(gr.gap_after()[0] < 0.05 and gr.gap_after()[1] < 1.0, f"... and it is closed ({gr.gap_after()})")
check(te_c.max() < 0.5 * te_d.max() and te_c.mean() < 0.4 * te_d.mean() and re_c.max() < 0.25 * re_d.max(), f"the whole path is much nearer the truth after ({te_c.max():.3f} against {te_d.max():.3f})")
check(any("loop closures found" in n for n in gr.notes) and any("After adjusting" in n for n in gr.notes), gr.notes)

# the solver on its own: odometry with a steady error in every step, and loops that are exactly right -> the path back near the truth (not on it: how the error is shared among
# the steps follows how much each step is trusted, and the solver does not know that the error was steady)
steps = [sc.inverse(base[k - 1]) @ base[k] for k in range(1, Kb)]
bias = sc.pose(sc.rot_exp([0.0, 0.0, math.radians(0.12)]), [0.004, 0.002, 0.0])
chain = [base[0]]
for st_ in steps:
    chain.append(chain[-1] @ st_ @ bias)
chain = np.array(chain)
te_b = np.array([np.linalg.norm(T[:3, 3] - B[:3, 3]) for T, B in zip(chain, base)])
exact = [sg.Loop(i=i, j=j, Z=sc.inverse(base[i]) @ base[j]) for i, j in ((0, 140), (1, 141), (2, 142), (3, 143))]
solved, kf = sg.solve(chain, lost0, exact, None, None, None, sc.Params(scan_s=0.25))
te_s0 = np.array([np.linalg.norm(T[:3, 3] - B[:3, 3]) for T, B in zip(solved, base)])
print("steady error in the steps: path out by up to %.3f m, after the exact loops %.3f m" % (te_b.max(), te_s0.max()))
check(te_b.max() > 0.3 and te_s0.max() < 0.3 * te_b.max(), f"exact loops bring the path back to the truth, as near as the steps allow ({te_s0.max():.3f} against {te_b.max():.3f})")
check(set(range(0, Kb, 1)) == set(kf) or len(kf) == Kb, "every scan is a pose of the graph when the run is short")
check(np.allclose(solved[0], chain[0]), "the first pose is held")

# the same with the graph held to fewer poses of its own (a long run): the scans between follow
old_max = sg.MAX_NODES
sg.MAX_NODES = 30
try:
    gs = sg.close(drift, lost0, thins, [None] * Kb, [0.0] * Kb, [None] * Kb, sc.Params(scan_s=0.25, use_imu=False))
finally:
    sg.MAX_NODES = old_max
te_s = np.array([np.linalg.norm(T[:3, 3] - B[:3, 3]) for T, B in zip(gs.poses, base)])
check(gs.poses.shape == drift.shape and te_s.max() < 0.35 * te_d.max(), f"with fewer poses in the graph the path is still pulled back ({te_s.max():.3f})")
check(np.all(np.isfinite(gs.poses)) and np.allclose(gs.poses[0], drift[0], atol=1e-9), "the first pose stays where it is")

# a path that does not come back: no loops, nothing moved
short = sg.close(drift[:60], lost0[:60], thins[:60], [None] * 60, [0.0] * 60, [None] * 60, sc.Params(scan_s=0.25, use_imu=False))
check(short.loops == [] and not short.changed and np.allclose(short.poses, drift[:60]) and any("No loop" in n for n in short.notes), "a path that does not return has no loops and is left alone")
off = sg.close(drift, lost0, thins, [None] * Kb, [0.0] * Kb, [None] * Kb, sc.Params(scan_s=0.25, use_imu=False, close_loops=False))
check(off.loops == [] and not off.changed, "loops switched off")

# ---------------------------------------------------------------------------------------------------------------- a path that tilts: gravity pulls it level
tilt = np.array([sc.pose(Rx(math.radians(0.05) * k), [0.0, 0.0, 0.0]) for k in range(Kb)])         # tilting about x a little more at every step (7 degrees in all)
tilted = np.einsum("kij,kjl->kil", tilt, base)
ups0 = [s.up for s in scans0]
gt = sg.close(tilted, lost0, thins, ups0, [1.0] * Kb, [None] + [s.dR for s in scans0[1:]], sc.Params(scan_s=0.25, close_loops=False))
check(gt.mounting is not None and gt.mounting.ok and gt.up_map is not None and gt.changed, f"gravity is used on a tilting path: {gt.notes}")
# up in the map must be the same for the first and the last scan: the tilt between them is gone
rel_true = base[0][:3, :3].T @ base[-1][:3, :3]
rel_after = gt.poses[0][:3, :3].T @ gt.poses[-1][:3, :3]
rel_before = tilted[0][:3, :3].T @ tilted[-1][:3, :3]
print("tilting path: turn between first and last scan: true %.1f deg, drifting %.1f deg off, after %.1f deg off" % (deg(rel_true), deg(rel_true.T @ rel_before), deg(rel_true.T @ rel_after)))
check(deg(rel_true.T @ rel_before) > 5.0 and deg(rel_true.T @ rel_after) < 2.0, "the tilt that had crept in is taken out")
check(np.all(np.isfinite(gt.poses)), "finite")

print(f"OK scan map second look ({checks} checks)")
