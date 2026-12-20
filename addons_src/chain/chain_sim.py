"""chain_sim.py - the live chain of the Chain Generator: the project's links in the physics world (chain_physics.py), stepped while the window is open.  No window in it.

The path, the link and the count lay the links down (the start); the held links of the project are the pins (one end of a link held at a point) and the locks (a whole link held
at a pose) of the physics; the floor and the triangles of the input assembly are the obstacles.  Float keeps the chain's shape (no gravity, heavy damping) so that it can be
moved about; Run lets gravity pull it down.  A link is locked or pinned at any time, settled or not: the chain's position at that moment is what is kept.

  Session(p, scene)         the world of a project; raises chain_core.ChainError when the project cannot be laid
  s.set_mode("run", g, damping), s.step(frames), s.settled, s.speed (mm/s), s.status_text()
  s.poses() -> X (n, 3) mm, Q (n, 4) quaternions;  s.links() -> [{"pos", "rv"}] as the output assembly takes them
  s.sync_holds(p)           the pins and locks of the project into the world (after the project's held links changed)
  s.sync_obstacles(p, scene), s.write_back(p)   the locks the physics moved (a blocked move) into the project
  s.check()                 the numbers the Lock button looks at: {"ok", "problems", "warnings", ...}"""
import numpy as np

import chain_core as cc
import chain_physics as cp
import chain_solver as cs
import pose_math as pm

MODES = ("float", "run")
SETTLED_SPEED = 2.0                 # mm/s: the fastest link of a chain that is at rest
SETTLED_SPIN = 0.06                 # rad/s
SETTLED_FRAMES = 30                 # frames in a row
FLOAT_DAMPING = 8.0                 # Float damps at least this hard, so the chain keeps its shape
FRICTION_TO_MU = 0.6                # the project's friction (0.5 = ordinary) -> the physics' friction coefficient (0.3)
OK_CLEAR = 0.85                     # wires closer than this (wire diameters, 1 = touching) count as crossing
OK_PEN = 0.30                       # a wire may be this far into an obstacle (wire diameters)
OK_PIN = 0.35                       # a pin may be this far from its point (wire diameters)


# ---------------------------------------------------------------------------------------------------------------------------------- poses
def frames_of(Q):
    """(A, W, Z) (n, 3) each: the direction of a link, its width direction and the normal of its flat side, from quaternions (x, y, z, w)."""
    R = np.array([cp.matrix_from_quat(q) for q in np.asarray(Q, float)]).reshape(-1, 3, 3)
    return R[:, :, 0].copy(), R[:, :, 1].copy(), R[:, :, 2].copy()


def quats_of(A, W, Z):
    return np.array([cp.quat_from_matrix(np.column_stack([a, w, z])) for a, w, z in zip(A, W, Z)])


def quat_from_dir_axis(a, z, fallback=None):
    """Quaternion of a link that runs along a and whose flat side faces z (z is made square to a); fallback is a quaternion whose frame fills in what is missing."""
    fa = fz = None
    if fallback is not None:
        R0 = cp.matrix_from_quat(fallback)
        fa, fz = R0[:, 0], R0[:, 2]
    a = None if a is None else np.asarray(a, float)
    if a is None or float(np.linalg.norm(a)) < 1e-9:
        a = fa if fa is not None else np.array([1.0, 0.0, 0.0])
    a = a / float(np.linalg.norm(a))
    zc = None if z is None else np.asarray(z, float)
    for cand in (zc, fz, np.array([0.0, 0.0, 1.0]), np.array([1.0, 0.0, 0.0])):
        if cand is None:
            continue
        q = cand - float(cand @ a) * a
        if float(np.linalg.norm(q)) > 1e-6:
            z = q / float(np.linalg.norm(q))
            break
    w = np.cross(z, a)
    return cp.quat_from_matrix(np.column_stack([a, w, z]))


def turn_of(q):
    """(rx, ry, rz) degrees of the link's orientation as the assembly shows it (R = Rz Ry Rx)."""
    return pm.matrix_euler(cp.matrix_from_quat(q))


def quat_of_turn(rx, ry, rz):
    return cp.quat_from_matrix(pm.euler_matrix(rx, ry, rz))


def placements(X, Q):
    """[{"pos": mm, "rv": rotation vector}] as the output assembly places the link part (x along the link, y across, z its normal)."""
    import asm_model as am
    out = []
    for x, q in zip(np.asarray(X, float), np.asarray(Q, float)):
        R = cp.matrix_from_quat(q)
        out.append({"pos": [round(float(v), 4) for v in x], "rv": [round(float(v), 7) for v in am.rotvec(R)]})
    return out


def quats_from_rv(links):
    import asm_model as am
    return np.array([cp.quat_from_matrix(am.rodrigues(k["rv"])) for k in links])


# ---------------------------------------------------------------------------------------------------------------------------------- the session
class Session:
    def __init__(self, p, scene=None, start=None):
        """start: [{"pos", "rv"}] (a locked position) to begin from instead of the layout of the path."""
        if not cp.available():
            raise cc.ChainError(cp.error() or "the physics library is missing")
        poly = cc.path_polyline(p)
        self.lk = cc.link_params(p)
        n = cc.link_count(p, poly, self.lk)
        lay = cc.path_layout(p, poly, self.lk, n)
        self.n = len(lay["x0"])
        self.kn = lay["kn"]
        lk = self.lk
        self.world = cp.ChainWorld(self.n, lk["len"], lk["wid"], lk["d"])
        self.mode, self.user_g, self.damping = "float", 1.0, 1.5
        self.settle_n = 0
        self.settled = False
        self.frames_run = 0
        self.fast_left = 0
        self.dragging = False
        self._temp = set()                                        # links held for as long as they are dragged (not in the project)
        self.last_event = ""                                      # what the guard last did, in words ("" when nothing)
        self.hint = ""
        if start is not None and len(start) == self.n:
            X = np.array([k["pos"] for k in start], float)
            Q = quats_from_rv(start)
            self.world.set_poses(X, Q)
            self.from_lock = True
        else:
            x0 = lay["x0"]
            A, W, Z = cc.held_frames(p, x0, cs.frames(x0, cs.width_ref(x0)))
            self.world.set_poses(np.asarray(x0, float), quats_of(A, W, Z))
            self.from_lock = False
        self.world.gravity_direction(p.get("gravity", (0, 0, -1)))
        self.sync_obstacles(p, scene)
        self.sync_holds(p, jump=True)
        self.apply_mode()
        self.world.relax(45)
        self.world.mark_hooked()
        self.world.reset_guard()

    # ------------------------------------------------------------------------------------------------------------------------------ settings
    def apply_mode(self):
        w = self.world
        if self.mode == "run":
            w.set(g=self.user_g * cp.GRAVITY_MM_S2, cLin=self.damping, cAng=2 * self.damping)
        else:
            c = max(self.damping, FLOAT_DAMPING)
            w.set(g=0.0, cLin=c, cAng=2 * c)

    def set_mode(self, mode, g=None, damping=None):
        if mode not in MODES:
            raise ValueError(mode)
        was = self.mode
        self.mode = mode
        if g is not None:
            self.user_g = max(0.0, float(g))
        if damping is not None:
            self.damping = max(0.0, float(damping))
        self.apply_mode()
        self.wake()
        if mode == "float" and was != "float":
            self.world.V[:] = 0
            self.world.Om[:] = 0

    def wake(self):
        self.settled, self.settle_n = False, 0

    def sync_obstacles(self, p, scene=None):
        """The floor and the triangles of the input assembly (the parts that are not on the ignore list) into the physics."""
        C = p["contacts"]
        w = self.world
        w.clear_obstacles()
        w.set(mu=FRICTION_TO_MU * float(C.get("friction", 0.5)))
        fl = C.get("floor", {})
        w.set_planes([((0.0, 0.0, float(fl.get("z", 0.0))), (0.0, 0.0, 1.0))] if fl.get("on") else [])
        Vs, Fs, off = [], [], 0
        if scene is not None and C.get("assembly", True):
            skip = set(C.get("ignore") or [])
            for b in scene.bodies:
                if b.id in skip:
                    continue
                V, F = b.mesh()
                if len(F):
                    Vs.append(np.asarray(V, float))
                    Fs.append(np.asarray(F, np.int64) + off)
                    off += len(V)
        if Vs:
            w.set_mesh(np.vstack(Vs), np.vstack(Fs))

    def sync_holds(self, p, jump=False):
        """The pins and locks of the project into the world.  A lock glides to its pose (jump: at once); a link that is not held any more is free again."""
        w = self.world
        try:
            held = cc.pins_mm(p, self.n)
        except cc.ChainError:
            held = []
        pins, locks = [], {}
        for h in held:
            k = int(h["k"]) % self.n
            if h["mode"] == "pin":
                pins.append((k, h["side"], tuple(float(c) for c in h["P"])))
            else:
                locks[k] = h
        w.set_pins(pins)
        for k in range(self.n):
            if w.is_lock[k] and k not in locks and k not in self.temp_locks():
                w.unlock(k)
        for k, h in locks.items():
            P = np.asarray(h["P"], float)
            if not w.is_lock[k]:
                w.lock(k, P, quat_from_dir_axis(h.get("dir"), h.get("axis"), w.Q[k]))
                continue
            q = quat_from_dir_axis(h.get("dir"), h.get("axis"), w.lock_quat[k])
            if float(np.linalg.norm(w.lock_pos[k] - P)) > 1e-6 or abs(float(w.lock_quat[k] @ q)) < 1 - 1e-9:      # (a lock that is where it should be is left to glide on)
                w.move_lock(k, P, q if float(w.lock_quat[k] @ q) >= 0 else -q)
        if jump:
            w.seat_locks(True)
        self.wake()

    def temp_locks(self):
        return self._temp

    def stop_where_it_is(self, i, tol_mm=2.0, tol_deg=2.0):
        """A lock that the chain would not let reach its target (the chain is pulled tight, the pull is limited) is left where it stopped: its target no longer asks for the impossible, and
        the project then holds the pose the link has.  A lock that is only on its way (the chain is not limited) keeps its target.  True when the target was changed."""
        w = self.world
        if not (0 <= i < self.n) or not w.is_lock[i] or not w.stats()["limited"]:
            return False
        d = float(np.linalg.norm(w.lock_pos[i] - w.X[i]))
        ang = 2.0 * np.degrees(np.arccos(min(1.0, abs(float(w.lock_quat[i] @ w.Q[i])))))
        if d <= tol_mm and ang <= tol_deg:
            return False
        w.lock_pos[i] = w.X[i]
        w.lock_quat[i] = w.Q[i]
        return True

    def write_back(self, p):
        """The poses the physics left the locks at (a blocked move stops where it was) into the project's locks.  True when something changed."""
        w = self.world
        changed = False
        try:
            held = cc.pins_mm(p, self.n)
        except cc.ChainError:
            return False
        for r, pin in enumerate(p.get("pins") or []):
            if pin.get("hold") != "lock":
                continue
            where = pin.get("link", "start")
            k = 0 if where == "start" else self.n - 1 if where == "end" else int(where)
            if not (0 <= k < self.n) or not w.is_lock[k]:
                continue
            pos = [round(float(v), 3) for v in w.lock_pos[k]]
            R = cp.matrix_from_quat(w.lock_quat[k])
            a, z = [round(float(v), 5) for v in R[:, 0]], [round(float(v), 5) for v in R[:, 2]]
            old = pin.get("point")
            if old is None or max(abs(float(o) - n) for o, n in zip(old, pos)) > 5e-4 or pin.get("dir") != a or pin.get("axis") != z:
                pin["point"], pin["dir"], pin["axis"] = pos, a, z
                changed = True
        del held
        return changed

    # ------------------------------------------------------------------------------------------------------------------------------ running
    def step(self, frames=1):
        w = self.world
        for _ in range(int(frames)):
            w.step(1)
            self.frames_run += 1
            s = w.stats()
            if s["reverted"]:
                self.last_event = "Stopped: those links would have pulled apart"
            elif s["snapped"]:
                self.last_event = "Stopped: a neighbouring link is in the way"
            if s["speed"] < SETTLED_SPEED and s["spin"] < SETTLED_SPIN and not s["glide"] > 0.02 and not self.dragging:
                self.settle_n += 1
                if self.settle_n >= SETTLED_FRAMES:
                    self.settled = True
            else:
                self.settle_n, self.settled = 0, False
            if self.fast_left > 0:
                self.fast_left -= 1
                if self.settled:
                    self.fast_left = 0
        return w.stats()

    def settle_now(self, limit=1800):
        """Run (with gravity) as fast as it goes until the chain stops moving: the caller steps it in pieces with step_fast()."""
        self.set_mode("run")
        self.wake()
        self.fast_left = int(limit)

    def step_fast(self, budget_frames=40):
        """A piece of the fast run: returns True while it is still going."""
        if self.fast_left <= 0:
            return False
        self.step(min(budget_frames, self.fast_left))
        return self.fast_left > 0

    @property
    def speed(self):
        """RMS speed of the free links (mm/s)."""
        return self.world.rms_speed

    def status_text(self):
        if self.fast_left > 0:
            return "Settling..."
        if self.settled:
            return "Settled"
        return f"Still moving · {self.speed:.1f} mm/s"

    # ------------------------------------------------------------------------------------------------------------------------------ poses
    def poses(self):
        return self.world.X.copy(), self.world.Q.copy()

    def links(self):
        X, Q = self.poses()
        return placements(X, Q)

    def frames(self):
        return frames_of(self.world.Q)

    def hook_state(self):
        """Which neighbouring links are linked now (n-1 booleans), from the exact linking number."""
        return [abs(self.world.linking(i, i + 1)) > 0.5 for i in range(self.n - 1)]

    # ------------------------------------------------------------------------------------------------------------------------------ the checks
    def check(self):
        """The numbers the Lock button looks at, in the shape chain_core.check_summary keeps: lengths in wire diameters."""
        d = self.lk["d"]
        c = self.world.check()
        X = self.world.X
        ch = np.linalg.norm(np.diff(X, axis=0), axis=1) / self.lk["li"] if self.n > 1 else np.array([1.0])
        v = {"links": self.n, "problems": [], "warnings": [], "clearance": c["clearance"], "crossing_pairs": 0, "bend": float(cc.joint_bends(X).max()) if self.n > 2 else 0.0,
             "pitch_min": float(ch.min()), "pitch_max": float(ch.max()), "pin_miss": c["pin_miss"] / d, "penetration": c["obstacle_depth"] / d, "through": 0,
             "turn_min": 90.0, "turn_max": 90.0, "settled": bool(self.settled), "residual": self.speed, "steps": int(self.frames_run)}
        P = v["problems"]
        if c["apart"]:
            P.append(f"{c['apart']} joint{'s' if c['apart'] != 1 else ''} came apart: links that were hooked together are not any more")
        if c["clearance"] < OK_CLEAR:
            v["crossing_pairs"] = 1
            P.append(f"wires of two links cross (closest {c['clearance']:.2f} wire diameters, 1 is touching)")
        if v["pin_miss"] > OK_PIN:
            P.append(f"a pin is {v['pin_miss']:.2f} wire diameters from its point: the chain does not reach it (too few links, or the held links are too far apart)")
        if v["penetration"] > OK_PEN:
            P.append(f"a link is {v['penetration']:.2f} wire diameters into an obstacle")
        if v["pitch_max"] > 1.02:
            P.append(f"two links are pulled {v['pitch_max']:.2f} link lengths apart: the chain is stretched")
        v["ok"] = not P
        return v

    def result(self):
        """What the window keeps as the current result: positions, frames, placements, checks."""
        X, Q = self.poses()
        return {"x": X, "frames": frames_of(Q), "links": placements(X, Q), "check": self.check(), "count": self.n}
