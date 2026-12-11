"""sl_graph.py - the second half of the scan map: closes loops and keeps the map level with gravity (numpy and scipy only: no Qt).

sl_core places every scan on the map of the scans before it.  Each step is a little wrong, and the errors add up: a path that comes back to where it began ends a little way from the
start, and a map that was level turns slowly into a tilted one.  This file looks at the whole run afterwards:

    loops      the rig is back near a place it was before: the scan is placed on the map of that earlier place, and that gives a second, independent answer to "where am I, compared
               with then".  The two answers differ by the drift in between (the GAP).
    gravity    the accelerometer of the IMU says which way is up in every scan; a placed path whose scans disagree about up has tilted.
    the graph  all of these are measurements about how the poses lie to each other; the poses are moved as little as the measurements allow so that all of them hold (least squares,
               each pose joined to the next by the step the LiDAR measured, and to far-away poses by the loops).  Where nothing was wrong nothing moves.

Everything here is checked before it is used, and what was and was not used is said in plain words (GraphResult.notes): a loop needs a good, repeated match; the IMU is used only when
its turns agree with the LiDAR's turns; a mounting that cannot be found leaves the gravity out.  The scan map is never made worse by an IMU that is wrong: it is simply left out.
"""
import math
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import least_squares
from scipy.sparse import coo_matrix
from scipy.spatial.transform import Rotation

import sl_core as core

MAX_NODES = 1500                    # the graph has at most this many poses of its own (the others lie between them and follow)
MIN_TURN_DEG = 20.0                 # the rig must have turned this much in all for the mounting of the IMU to be found
MIN_TURN_PAIRS = 30
AXIS_RATIO = 0.05                   # the turns must have gone about more than one axis: second / first singular value
SCALE_RANGE = (0.85, 1.15)          # the IMU's turns against the LiDAR's: the size of the one must be the size of the other
RESIDUAL_MAX = 0.35                 # ... and what is left over may be this much of the size of the turns
GRAVITY_AGREE = 0.95                # the readings of gravity, once turned into the map, must point the same way on the whole (length of their mean: 0.95 is within about 18 degrees)
SIGMA_GRAVITY = 0.05                # how far (radians) a reading of up may be off
SIGMA_HELD = 1e-4                   # what is held fixed at the first pose (m, radians): position, and turn about up
SIGMA_FREE = 1.0                    # what is left free there when gravity is used: the first scan may tilt with the rest (the whole map is levelled, not anchored to its first scan)
LOOP_FIT = 0.2                      # a loop match: this share of the scan's points must lie on a flat piece of the earlier map
LOOP_MEAN_GAP = 0.06                # ... and be this close (m) to it on average
SIGMA_LOOP_T, SIGMA_LOOP_R = 0.03, math.radians(0.3)
LOOP_REJECT = 6.0                   # a loop that is still this many sigmas out once the others are held (they cannot all be right) is left out and the path adjusted again
SIGMA_STEP_T, SIGMA_STEP_R = 0.004, math.radians(0.15)       # a step between neighbouring scans: these plus a share of the step (below)
STEP_SHARE_T, STEP_SHARE_R = 0.01, 0.01
GUESSED_FACTOR = 20.0               # a step across a scan that could not be placed is a guess: it may be this much further out


@dataclass
class Mounting:
    R: object = None                # (3,3) a vector in the IMU's axes, times this matrix, is the same vector in the LiDAR's axes
    scale: float = 1.0              # size of the IMU's turns against the LiDAR's
    resid_deg: float = 0.0          # what is left of the turns after the best mounting
    turned_deg: float = 0.0         # how far the rig turned in all
    ok: bool = False
    note: str = ""


@dataclass
class Loop:
    i: int                          # the earlier scan
    j: int                          # the later scan
    Z: object = None                # (4,4) where scan j lies from scan i, as the match said
    fit: float = 0.0
    mean_gap: float = 0.0
    gap_m: float = 0.0              # how far the odometry was out between the two (translation)
    gap_deg: float = 0.0            # ... and in rotation
    after_m: float = 0.0            # how far it is out after the graph was solved
    after_deg: float = 0.0
    used: bool = True               # False: it disagreed with the others and was left out


@dataclass
class GraphResult:
    poses: object = None
    loops: list = field(default_factory=list)
    mounting: object = None
    up_map: object = None           # (3,) which way is up in the map (unit), from the accelerometer; None when it was not used
    gravity_scans: int = 0
    changed: bool = False
    notes: list = field(default_factory=list)
    seconds: float = 0.0

    def gap_before(self):
        """(m, deg): the biggest gap a loop showed."""
        return (max((l.gap_m for l in self.loops), default=0.0), max((l.gap_deg for l in self.loops), default=0.0))

    def gap_after(self):
        """(m, deg): the biggest gap left in the loops that were used."""
        used = [l for l in self.loops if l.used]
        return (max((l.after_m for l in used), default=0.0), max((l.after_deg for l in used), default=0.0))


# ------------------------------------------------------------------------------------------------------------------------------ small helpers
def _rv(R):
    return Rotation.from_matrix(np.asarray(R, float).reshape(-1, 3, 3)).as_rotvec()


def _angle(R):
    return float(np.linalg.norm(_rv(R)[0]))


def _unit(v):
    n = float(np.linalg.norm(v))
    return np.asarray(v, float) / n if n > 0 else np.asarray(v, float)


def gap_of(Z, rel):
    """(translation m, rotation deg) between what a loop measured (Z) and what the path says (rel): both the pose of one scan seen from the other."""
    E = core.inverse(Z) @ rel
    return float(np.linalg.norm(E[:3, 3])), math.degrees(_angle(E[:3, :3]))


# ------------------------------------------------------------------------------------------------------------------------------ the IMU's mounting
def estimate_mounting(poses, lost, dRs):
    """How the IMU is mounted on the LiDAR, from how both turned between the same pairs of scans.
    poses (K,4,4) as the LiDAR placed them; dRs[k] the turn of the IMU from scan k-1 to scan k (3x3, in the IMU's axes) or None.  The turn the LiDAR found (in its own axes) and the
    turn the IMU measured are the same turn seen in two sets of axes, so  a_k = X b_k  for their rotation vectors; X is the best fit (Kabsch).  -> Mounting (ok=False and a reason when
    the turns do not allow it, or do not agree)."""
    K = len(poses)
    a, b = [], []
    for k in range(1, K):
        if lost[k] or lost[k - 1] or dRs[k] is None:
            continue
        a.append(_rv(poses[k - 1][:3, :3].T @ poses[k][:3, :3])[0])
        b.append(_rv(dRs[k])[0])
    m = Mounting()
    if len(a) < MIN_TURN_PAIRS:
        m.note = "the IMU could not be compared with the LiDAR: too few scans with both"
        return m
    a, b = np.array(a), np.array(b)
    m.turned_deg = float(np.degrees(np.linalg.norm(a, axis=1).sum()))
    if m.turned_deg < MIN_TURN_DEG:
        m.note = f"the rig turned only {m.turned_deg:.0f} degrees in all: not enough to find how the IMU is mounted"
        return m
    use = (np.linalg.norm(a, axis=1) > math.radians(0.2)) & (np.linalg.norm(b, axis=1) > math.radians(0.2) * 0.3)
    if int(use.sum()) < MIN_TURN_PAIRS:
        m.note = "the rig turned too little between scans to find how the IMU is mounted"
        return m
    a, b = a[use], b[use]
    w = np.linalg.norm(a, axis=1)
    X = None
    for _round in range(2):                                           # the second round leaves out what the first did not fit (a scan placed wrongly, a bump)
        H = (b * w[:, None]).T @ a
        U, S, Vt = np.linalg.svd(H)
        if S[1] < AXIS_RATIO * S[0]:
            m.note = "the rig turned about one axis only: not enough to find how the IMU is mounted"
            return m
        D = np.diag([1.0, 1.0, float(np.sign(np.linalg.det(Vt.T @ U.T)))])
        X = Vt.T @ D @ U.T
        res = np.linalg.norm(a - b @ X.T, axis=1)
        if _round == 0:
            keep = res <= max(3.0 * float(np.median(res)), math.radians(0.3))
            if int(keep.sum()) < MIN_TURN_PAIRS:
                m.note = "the turns of the IMU and of the LiDAR do not agree"
                return m
            a, b, w = a[keep], b[keep], w[keep]
    Xb = b @ X.T
    m.scale = float((w * np.einsum("ij,ij->i", a, Xb)).sum() / max(float((w * np.einsum("ij,ij->i", Xb, Xb)).sum()), 1e-12))
    res = np.linalg.norm(a - m.scale * Xb, axis=1)
    m.resid_deg = float(np.degrees(math.sqrt(float((w * res * res).sum() / w.sum()))))
    size_deg = float(np.degrees(math.sqrt(float((w * np.einsum("ij,ij->i", a, a)).sum() / w.sum()))))
    m.R = X
    if not (SCALE_RANGE[0] <= m.scale <= SCALE_RANGE[1]):
        m.note = f"the IMU turns {m.scale:.2f} times as far as the LiDAR: its units are not what was assumed, so it is left out"
    elif m.resid_deg > RESIDUAL_MAX * size_deg:
        m.note = f"the turns of the IMU and the LiDAR differ by {m.resid_deg:.1f} degrees ({size_deg:.1f} typical): the IMU is left out"
    else:
        m.ok = True
        m.note = f"IMU mounting found from {len(a)} turns ({m.turned_deg:.0f} degrees in all, {m.resid_deg:.2f} degrees apart)"
    return m


def gravity_map(poses, ups, upw, mounting):
    """The direction of up in the map's axes, from the accelerometer of every scan, and the readings in the LiDAR's axes: (up_map (3,) or None, u (K,3), w (K,), agreement 0..1).
    The readings are the IMU's, turned into the LiDAR's axes by the mounting, then into the map by the pose of each scan, and averaged by how far each can be trusted."""
    K = len(poses)
    u = np.zeros((K, 3))
    w = np.zeros(K)
    for k in range(K):
        if ups[k] is not None and upw[k] > 0.05:
            u[k] = _unit(mounting.R @ ups[k])
            w[k] = upw[k]
    if float(w.sum()) < 5.0:
        return None, u, w, 0.0
    R = poses[:, :3, :3]
    s = np.einsum("k,kij,kj->i", w, R, u)
    agree = float(np.linalg.norm(s) / w.sum())
    return _unit(s), u, w, agree


# ------------------------------------------------------------------------------------------------------------------------------ loops
def _consistent(C1, C2):
    d = core.inverse(C1) @ C2
    t1 = float(np.linalg.norm(C1[:3, 3]))
    a1 = math.degrees(_angle(C1[:3, :3]))
    return float(np.linalg.norm(d[:3, 3])) <= 0.15 + 0.25 * t1 and math.degrees(_angle(d[:3, :3])) <= 2.0 + 0.25 * a1


def find_loops(poses, lost, thins, p, progress=None, cancel=None):
    """The loops of a placed run: every `loop_every_s` the rig is looked at, and when it is near (by the path as placed, with room for drift) a place it was at least `loop_min_s` and
    `loop_min_arc` m of path ago, its scan is placed on the map of that place.  A loop counts when the match is good (LOOP_FIT, LOOP_MEAN_GAP) and the next look gives the same answer.
    -> list of Loop."""
    K = len(poses)
    pos = poses[:, :3, 3]
    arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pos, axis=0), axis=1))]) if K > 1 else np.zeros(1)
    every = max(1, int(round(p.loop_every_s / p.scan_s)))
    min_gap = int(math.ceil(p.loop_min_s / p.scan_s))
    half = max(2, int(round(1.0 / p.scan_s)))
    loops, accepted, pending = [], set(), None
    looks = list(range(min_gap, K, every))
    for n, k in enumerate(looks):
        if cancel is not None and cancel():
            break
        if progress is not None and n % 10 == 0:
            progress(n, len(looks), f"Looking for loops ({n} of {len(looks)})")
        if lost[k] or len(thins[k]) < core.MIN_PAIRS:
            continue
        past = np.nonzero((arc[k] - arc[:k + 1] >= p.loop_min_arc) & (np.arange(k + 1) <= k - min_gap) & ~np.asarray(lost[:k + 1], bool))[0]
        if not len(past):
            continue
        d = np.linalg.norm(pos[past] - pos[k], axis=1)
        allow = p.loop_radius + 0.03 * arc[k]
        best = int(np.argmin(d))
        if d[best] > allow:
            continue
        j = int(past[best])
        idx = [i for i in range(max(0, j - half), min(K, j + half + 1)) if not lost[i] and len(thins[i])]
        sub = np.concatenate([core.transform(poses[i], thins[i]) for i in idx]) if idx else np.zeros((0, 3))
        if len(sub) < 3 * core.MIN_PAIRS:
            continue
        tgt = core.Target(sub)
        T, _pairs, _md = core.register(thins[k], tgt, poses[k], float(min(2.5, max(0.5, d[best] + 0.4))), 20)
        if T is None:
            pending = None
            continue
        T, pairs, md = core.register(thins[k], tgt, T, 0.4, 15)
        if T is None or pairs < max(3 * core.MIN_PAIRS // 2, LOOP_FIT * len(thins[k])) or md > LOOP_MEAN_GAP:
            pending = None
            continue
        T = core.orthonormal(T)
        C = T @ core.inverse(poses[k])
        cand = (j, k, T, C, pairs / max(len(thins[k]), 1), md)
        if pending is not None and k - pending[1] <= 3 * every and _consistent(pending[3], C):
            for c in (pending, cand):
                if (c[0], c[1]) in accepted:
                    continue
                accepted.add((c[0], c[1]))
                Z = core.inverse(poses[c[0]]) @ c[2]
                gm, gd = gap_of(Z, core.inverse(poses[c[0]]) @ poses[c[1]])
                loops.append(Loop(i=c[0], j=c[1], Z=Z, fit=c[4], mean_gap=c[5], gap_m=gm, gap_deg=gd))
        pending = cand
    return loops


# ------------------------------------------------------------------------------------------------------------------------------ the graph
def solve(poses, lost, loops, u, uw, u_map, p):
    """Moves the poses as little as it takes for the steps, the loops and the readings of gravity to hold together.
    poses (K,4,4); loops (list of Loop); u (K,3) / uw (K,) the readings of up in the LiDAR's axes and their weights, u_map (3,) up in the map (u None: no gravity).
    -> (new poses (K,4,4), the poses it solved for (their scan numbers))."""
    K = len(poses)
    stride = max(1, int(math.ceil(K / MAX_NODES)))
    kf = sorted(set(range(0, K, stride)) | {K - 1} | {l.i for l in loops} | {l.j for l in loops})
    n = len(kf)
    where = {s: m for m, s in enumerate(kf)}
    T0 = poses[kf]
    R0, t0 = T0[:, :3, :3], T0[:, :3, 3]
    ea, eb, ZR, Zt, sr, st = [], [], [], [], [], []
    lost_cum = np.concatenate([[0], np.cumsum(np.asarray(lost, int))])
    for m in range(n - 1):
        a, b = kf[m], kf[m + 1]
        Z = core.inverse(poses[a]) @ poses[b]
        guessed = (lost_cum[b + 1] - lost_cum[a + 1]) > 0
        f = GUESSED_FACTOR if guessed else 1.0
        ea.append(m)
        eb.append(m + 1)
        ZR.append(Z[:3, :3])
        Zt.append(Z[:3, 3])
        st.append(f * (SIGMA_STEP_T + STEP_SHARE_T * float(np.linalg.norm(Z[:3, 3]))))
        sr.append(f * (SIGMA_STEP_R + STEP_SHARE_R * _angle(Z[:3, :3])))
    n_steps = len(ea)
    for l in loops:
        ea.append(where[l.i])
        eb.append(where[l.j])
        ZR.append(l.Z[:3, :3])
        Zt.append(l.Z[:3, 3])
        st.append(SIGMA_LOOP_T)
        sr.append(SIGMA_LOOP_R)
    ea, eb = np.array(ea, int), np.array(eb, int)
    ZR, Zt = np.array(ZR).reshape(-1, 3, 3), np.array(Zt).reshape(-1, 3)
    sr, st = np.array(sr), np.array(st)
    E = len(ea)
    if u is not None:
        gk = [m for m, s in enumerate(kf) if uw[s] > 0.05]
    else:
        gk = []
    gk = np.array(gk, int)
    gu = np.array([u[kf[m]] for m in gk]).reshape(-1, 3)
    gw = np.array([uw[kf[m]] for m in gk])

    # The whole path may be turned and shifted as one (nothing says where the map is), so the first pose is held: its place and its turn about up completely; its tilt too, unless
    # gravity is used, which then decides how the map stands (a map anchored to the tilt of its first scan alone would be tilted by whatever the first reading was off by).
    held_up = _unit(u_map) if (len(gk) and u_map is not None) else None
    sig_tilt = SIGMA_FREE if held_up is not None else SIGMA_HELD
    P_up = np.outer(held_up, held_up) if held_up is not None else np.eye(3)

    def fun(x):
        d = x.reshape(-1, 6)
        om, tau = d[:, :3], d[:, 3:]
        Rc = Rotation.from_rotvec(om).as_matrix()
        R = Rc @ R0
        t = np.einsum("nij,nj->ni", Rc, t0) + tau
        Ra, Rb = R[ea], R[eb]
        Er = np.einsum("eji,ejk->eik", ZR, np.einsum("eji,ejk->eik", Ra, Rb))              # (measured step)^T (step as it lies now)
        r_rot = Rotation.from_matrix(Er).as_rotvec() / sr[:, None]
        r_t = (np.einsum("eji,ej->ei", Ra, t[eb] - t[ea]) - Zt) / st[:, None]
        w0 = om[0]
        r_hold = np.concatenate([(P_up @ w0) / SIGMA_HELD + ((np.eye(3) - P_up) @ w0) / sig_tilt, tau[0] / SIGMA_HELD])
        parts = [r_rot.ravel(), r_t.ravel(), r_hold]
        if len(gk):
            pred = np.einsum("kji,j->ki", R[gk], u_map)
            parts.append(((gu - pred) * (np.sqrt(gw) / SIGMA_GRAVITY)[:, None]).ravel())
        return np.concatenate(parts)

    rows, cols = [], []
    for e in range(E):
        for node in (ea[e], eb[e]):
            for c in range(6):
                for r in list(range(e * 3, e * 3 + 3)) + list(range(E * 3 + e * 3, E * 3 + e * 3 + 3)):
                    rows.append(r)
                    cols.append(node * 6 + c)
    for c in range(6):
        for r in range(6 * E, 6 * E + 6):
            rows.append(r)
            cols.append(c)
    for g, m in enumerate(gk):
        for c in range(6):
            for r in range(6 * E + 6 + g * 3, 6 * E + 6 + g * 3 + 3):
                rows.append(r)
                cols.append(m * 6 + c)
    nres = 6 * E + 6 + 3 * len(gk)
    S = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(nres, 6 * n)).tocsr()
    sol = least_squares(fun, np.zeros(6 * n), jac_sparsity=S, method="trf", x_scale="jac", max_nfev=60, ftol=1e-9, xtol=1e-9)
    d = sol.x.reshape(-1, 6)
    om, tau = d[:, :3], d[:, 3:]
    Rc = Rotation.from_rotvec(om).as_matrix()
    # the correction of every pose of the graph, and of the scans between them (the correction goes smoothly from one to the next)
    C = np.zeros((n, 4, 4))
    C[:, :3, :3] = Rc
    C[:, :3, 3] = tau
    C[:, 3, 3] = 1.0
    if stride == 1 and n == K:
        out = np.einsum("kij,kjl->kil", C, poses)
        return out, kf
    scan = np.arange(K)
    seg = np.clip(np.searchsorted(kf, scan, "right") - 1, 0, n - 2)
    a = np.array(kf)[seg]
    b = np.array(kf)[seg + 1]
    lam = np.clip((scan - a) / np.maximum(b - a, 1), 0.0, 1.0)
    Ra_, Rb_ = Rc[seg], Rc[seg + 1]
    rel = Rotation.from_matrix(np.einsum("kji,kjl->kil", Ra_, Rb_)).as_rotvec()
    Rs = np.einsum("kij,kjl->kil", Ra_, Rotation.from_rotvec(rel * lam[:, None]).as_matrix())
    ts = (1.0 - lam)[:, None] * tau[seg] + lam[:, None] * tau[seg + 1]
    Cs = np.zeros((K, 4, 4))
    Cs[:, :3, :3] = Rs
    Cs[:, :3, 3] = ts
    Cs[:, 3, 3] = 1.0
    return np.einsum("kij,kjl->kil", Cs, poses), kf


# ------------------------------------------------------------------------------------------------------------------------------ the whole second half
def close(poses, lost, thins, ups, upw, dRs, p, progress=None, cancel=None):
    """Looks at a placed run and, where it can be made better, makes it better.  poses (K,4,4), lost (K,) bool, thins[k] the thinned points of scan k in the rig's axes (what the
    placing matched with), ups/upw/dRs the IMU's reading of up (IMU axes), its weight and the IMU's turn since the scan before, for every scan (None where there is none).
    -> GraphResult with the new poses (the same ones when nothing could be improved)."""
    import time
    t0 = time.perf_counter()
    K = len(poses)
    out = GraphResult(poses=np.array(poses, float))
    lost = np.asarray(lost, bool)
    if K < 20:
        return out
    # the IMU
    u, uw, u_map = None, None, None
    if p.use_imu and any(x is not None for x in ups):
        m = estimate_mounting(poses, lost, dRs)
        out.mounting = m
        out.notes.append(m.note[0].upper() + m.note[1:] + ".")
        if m.ok:
            u_map, uu, ww, agree = gravity_map(poses, ups, upw, m)
            if u_map is None:
                out.notes.append("Too few readings of gravity to level the map.")
            elif agree < GRAVITY_AGREE:
                out.notes.append(f"The readings of gravity do not agree with each other once the scans are placed (agreement {agree:.2f}): gravity is left out.")
                u_map = None
            else:
                u, uw = uu, ww
                out.up_map = u_map
                out.gravity_scans = int((ww > 0.05).sum())
                out.notes.append(f"Gravity from {out.gravity_scans} scans keeps the map level (agreement {agree:.3f}).")
    elif p.use_imu:
        out.notes.append("This recording has no IMU data: the map is not levelled with gravity.")
    # the loops
    if p.close_loops:
        out.loops = find_loops(poses, lost, thins, p, progress=progress, cancel=cancel)
        if out.loops:
            gm, gd = out.gap_before()
            out.notes.append(f"{len(out.loops)} loop closures found; the path was out by up to {gm:.2f} m and {gd:.1f} degrees where it came back.")
        else:
            out.notes.append("No loop was found (the rig did not come back to a place it had seen, or the match was not good enough).")
    if not out.loops and u is None:
        out.seconds = time.perf_counter() - t0
        return out
    if cancel is not None and cancel():
        return out
    if progress is not None:
        progress(0, 0, "Adjusting the path")
    active = list(out.loops)
    new = poses
    for _round in range(4):
        new, _kf = solve(np.asarray(poses, float), lost, active, u, uw, u_map, p)
        for l in out.loops:
            l.after_m, l.after_deg = gap_of(l.Z, core.inverse(new[l.i]) @ new[l.j])
        if len(active) < 2:
            break
        worst = max(active, key=lambda l: math.sqrt(0.5 * ((l.after_m / SIGMA_LOOP_T) ** 2 + (math.radians(l.after_deg) / SIGMA_LOOP_R) ** 2)))
        score = math.sqrt(0.5 * ((worst.after_m / SIGMA_LOOP_T) ** 2 + (math.radians(worst.after_deg) / SIGMA_LOOP_R) ** 2))
        if score <= LOOP_REJECT:
            break
        worst.used = False                                                       # the loops cannot all be right: this is the one that does not fit the rest
        active.remove(worst)
    dropped = [l for l in out.loops if not l.used]
    if out.loops:
        am, ad = out.gap_after()
        out.notes.append(f"After adjusting the path the loops are out by up to {am:.2f} m and {ad:.1f} degrees."
                         + (f"  {len(dropped)} did not fit the others and {'was' if len(dropped) == 1 else 'were'} left out." if dropped else ""))
    out.poses = new
    out.changed = True
    out.seconds = time.perf_counter() - t0
    return out
