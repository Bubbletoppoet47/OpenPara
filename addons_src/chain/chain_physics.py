"""chain_physics.py - the Python side of the chain physics (native/chain_phys.c via ctypes).

The chain is a set of rigid links with wire collision, solved with position-based dynamics in small substeps (hard contacts, friction, a hook guard that keeps
two linked links linked).  The C library does all of the stepping; this module owns the memory view of it: link positions X (n, 3) mm, orientations Q (n, 4) as
quaternions (x, y, z, w), the pins, the locked links (kinematic bodies that glide to a target pose) and the obstacles (planes, bars, triangles of the input assembly).

`available()` is False when the library of this platform is missing or will not load; the Chain tab then says so (there is no slow stand-in: the physics runs live)."""
import ctypes
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = 1
_lib = None
_tried = False
_error = ""

PARAMS = {"g": 0, "dt": 1, "nsub": 2, "iters": 3, "cLin": 4, "cAng": 5, "mu": 6, "maxPush": 7, "vmax": 8, "lockStep": 9, "lockTurn": 10, "jointMax": 11,
          "blockDepth": 12, "hardDepth": 13, "lkDepth": 14, "guard": 15, "gx": 16, "gy": 17, "gz": 18}
STAT_NAMES = ("speed", "spin", "rms", "deepest", "holdErr", "contacts", "touching", "reverted", "blocked", "glide", "limited", "snapped", "badPair", "close", "time", "steps")
GRAVITY_MM_S2 = 9810.0


def library_path():
    name = "chain_phys.dll" if sys.platform.startswith("win") else "chain_phys.dylib" if sys.platform == "darwin" else "chain_phys.so"
    return os.path.join(HERE, "native", name)


def _load():
    global _lib, _tried, _error
    if _tried:
        return _lib
    _tried = True
    if os.environ.get("OPENPARA_NO_NATIVE"):
        _error = "native code is switched off (OPENPARA_NO_NATIVE)"
        return None
    path = library_path()
    try:
        lib = ctypes.CDLL(path)
        lib.cw_version.restype = ctypes.c_int
        if lib.cw_version() != VERSION:
            _error = "the physics library is of another version"
            return None
        c_d, c_i, c_u8, c_i32 = ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_uint8), ctypes.POINTER(ctypes.c_int32)
        vp = ctypes.c_void_p
        lib.cw_new.restype = vp
        lib.cw_new.argtypes = [ctypes.c_int, ctypes.c_double, ctypes.c_double, ctypes.c_double]
        lib.cw_free.argtypes = [vp]
        lib.cw_array.restype = c_d
        lib.cw_array.argtypes = [vp, ctypes.c_int]
        lib.cw_flags.restype = c_u8
        lib.cw_flags.argtypes = [vp, ctypes.c_int]
        lib.cw_get.restype = ctypes.c_double
        lib.cw_get.argtypes = [vp, ctypes.c_int]
        lib.cw_param.argtypes = [vp, ctypes.c_int, ctypes.c_double]
        lib.cw_set_pins.argtypes = [vp, ctypes.c_int, c_i, c_d, c_d]
        lib.cw_set_grab.argtypes = [vp, ctypes.c_int, c_d, c_d]
        lib.cw_grab_target.argtypes = [vp, c_d]
        lib.cw_seat_locks.argtypes = [vp, ctypes.c_int]
        lib.cw_clear_obstacles.argtypes = [vp]
        lib.cw_set_planes.argtypes = [vp, ctypes.c_int, c_d]
        lib.cw_set_bars.argtypes = [vp, ctypes.c_int, c_d]
        lib.cw_set_mesh.argtypes = [vp, ctypes.c_int, c_d, ctypes.c_int, c_i32]
        lib.cw_step.argtypes = [vp, ctypes.c_int]
        lib.cw_relax.argtypes = [vp, ctypes.c_int]
        lib.cw_mark_hooked.argtypes = [vp]
        lib.cw_reset_guard.argtypes = [vp]
        lib.cw_check.argtypes = [vp, c_d]
        lib.cw_linking.restype = ctypes.c_double
        lib.cw_linking.argtypes = [vp, ctypes.c_int, ctypes.c_int]
        _lib = lib
    except Exception as e:                                   # noqa: BLE001  (missing file, wrong platform, ...)
        _error = f"the physics library could not be loaded ({e})"
        _lib = None
    return _lib


def available():
    return _load() is not None


def error():
    _load()
    return _error


def _p(a, ct):
    return a.ctypes.data_as(ctypes.POINTER(ct))


def _f8(a, shape=None):
    a = np.ascontiguousarray(a, dtype=np.float64)
    return a.reshape(shape) if shape is not None else a


def quat_from_matrix(m):
    """Unit quaternion (x, y, z, w) of a rotation matrix whose columns are the image of x, y, z."""
    m = np.asarray(m, float)
    xx, yx, zx = m[0]
    xy, yy, zy = m[1]
    xz, yz, zz = m[2]
    tr = xx + yy + zz
    if tr > 0:
        s = np.sqrt(tr + 1) * 2
        q = [(yz - zy) / s, (zx - xz) / s, (xy - yx) / s, 0.25 * s]
    elif xx > yy and xx > zz:
        s = np.sqrt(1 + xx - yy - zz) * 2
        q = [0.25 * s, (yx + xy) / s, (zx + xz) / s, (yz - zy) / s]
    elif yy > zz:
        s = np.sqrt(1 + yy - xx - zz) * 2
        q = [(yx + xy) / s, 0.25 * s, (zy + yz) / s, (zx - xz) / s]
    else:
        s = np.sqrt(1 + zz - xx - yy) * 2
        q = [(zx + xz) / s, (zy + yz) / s, 0.25 * s, (xy - yx) / s]
    q = np.array(q, float)
    return q / np.linalg.norm(q)


def matrix_from_quat(q):
    x, y, z, w = (float(v) for v in q)
    n = x * x + y * y + z * z + w * w
    s = 2.0 / n if n else 0.0
    return np.array([[1 - s * (y * y + z * z), s * (x * y - z * w), s * (x * z + y * w)],
                     [s * (x * y + z * w), 1 - s * (x * x + z * z), s * (y * z - x * w)],
                     [s * (x * z - y * w), s * (y * z + x * w), 1 - s * (x * x + y * y)]])


class ChainWorld:
    """n links of centreline length `length` and width `width` (mm) made of wire of diameter `wire`.  Link i has its centre at X[i] and the orientation Q[i]
    (x along the link, z across the stadium plane's normal).  Locked links are kinematic: they glide to lock_pos / lock_quat."""

    def __init__(self, n, length, width, wire):
        lib = _load()
        if lib is None:
            raise RuntimeError(_error)
        self.lib = lib
        self.n = int(n)
        self.length, self.width, self.wire = float(length), float(width), float(wire)
        self.h = lib.cw_new(self.n, self.length, self.width, self.wire)
        if not self.h:
            raise ValueError("a chain needs at least one link")
        arr = lambda k, cols: np.ctypeslib.as_array(lib.cw_array(self.h, k), shape=(self.n, cols))        # noqa: E731
        flg = lambda k: np.ctypeslib.as_array(lib.cw_flags(self.h, k), shape=(self.n,))                   # noqa: E731
        self.X, self.Q, self.V, self.Om = arr(0, 3), arr(1, 4), arr(2, 3), arr(3, 3)
        self.lock_pos, self.lock_quat = arr(4, 3), arr(5, 4)
        self.kin, self.is_lock, self.hooked, self.blocked = flg(0), flg(1), flg(2), flg(3)
        self._stat = np.ctypeslib.as_array(lib.cw_array(self.h, 6), shape=(len(STAT_NAMES),))
        self.ar = lib.cw_get(self.h, 0)
        self.half_straight = lib.cw_get(self.h, 1)
        self.pitch = lib.cw_get(self.h, 3)
        self.scale = lib.cw_get(self.h, 5)                  # lengths of the solver scale with the wire diameter (the 4.826 mm chain it was tuned on = 1)
        self.margin = lib.cw_get(self.h, 6)
        self.pins = []
        self._keep = []

    # ------------------------------------------------------------------------------------------------------------------------------ lifetime
    def close(self):
        if getattr(self, "h", None):
            self.lib.cw_free(self.h)
            self.h = None

    def __del__(self):
        try:
            self.close()
        except Exception:                                    # noqa: BLE001
            pass

    # ------------------------------------------------------------------------------------------------------------------------------ settings
    def set(self, **kw):
        for k, v in kw.items():
            self.lib.cw_param(self.h, PARAMS[k], float(v))

    def set_pins(self, pins):
        """pins: [(link, end (-1 or +1 = the end of the link that is held), (x, y, z))]."""
        self.pins = [(int(i), float(e), tuple(float(c) for c in t)) for i, e, t in pins]
        n = len(self.pins)
        link = np.array([p[0] for p in self.pins] or [0], dtype=np.int32)
        end = np.array([p[1] for p in self.pins] or [0.0])
        tgt = np.array([p[2] for p in self.pins] or [[0.0, 0.0, 0.0]], dtype=float).reshape(-1)
        self.lib.cw_set_pins(self.h, n, _p(link, ctypes.c_int), _p(end, ctypes.c_double), _p(tgt, ctypes.c_double))

    def set_pin_target(self, k, target):
        i, e, _ = self.pins[k]
        self.pins[k] = (i, e, tuple(float(c) for c in target))
        self.set_pins(self.pins)

    def lock(self, i, pos=None, quat=None):
        """Lock link i at a pose (its current one by default); it becomes a kinematic body that glides to the pose."""
        i = int(i)
        self.lock_pos[i] = self.X[i] if pos is None else pos
        self.lock_quat[i] = self.Q[i] if quat is None else quat
        if not self.is_lock[i]:
            self.is_lock[i] = 1
            self.lib.cw_seat_locks(self.h, 0)

    def move_lock(self, i, pos=None, quat=None):
        if pos is not None:
            self.lock_pos[i] = pos
        if quat is not None:
            q = np.asarray(quat, float)
            self.lock_quat[i] = q / np.linalg.norm(q)

    def unlock(self, i):
        self.is_lock[i] = 0
        self.kin[i] = 0

    def unlock_all(self):
        self.is_lock[:] = 0
        self.kin[:] = 0

    def seat_locks(self, jump=True):
        """Put every locked link at its target pose at once (jump) or let it glide there."""
        self.lib.cw_seat_locks(self.h, 1 if jump else 0)

    def grab(self, i, local, target):
        loc, tg = _f8(local, (3,)), _f8(target, (3,))
        self.lib.cw_set_grab(self.h, int(i), _p(loc, ctypes.c_double), _p(tg, ctypes.c_double))

    def grab_to(self, target):
        tg = _f8(target, (3,))
        self.lib.cw_grab_target(self.h, _p(tg, ctypes.c_double))

    def release(self):
        z = np.zeros(3)
        self.lib.cw_set_grab(self.h, -1, _p(z, ctypes.c_double), _p(z, ctypes.c_double))

    # ------------------------------------------------------------------------------------------------------------------------------ obstacles
    def clear_obstacles(self):
        self.lib.cw_clear_obstacles(self.h)

    def set_planes(self, planes):
        """planes: [(point, normal)]: a half-space, free where normal . (x - point) > 0 (a floor, a wall)."""
        a = np.array([list(p) + list(nv) for p, nv in planes] or [[0.0] * 6], dtype=float).reshape(-1)
        self.lib.cw_set_planes(self.h, len(planes), _p(a, ctypes.c_double))

    def set_bars(self, bars):
        """bars: [(a, b, radius)]: capsules."""
        a = np.array([list(p) + list(q) + [r] for p, q, r in bars] or [[0.0] * 7], dtype=float).reshape(-1)
        self.lib.cw_set_bars(self.h, len(bars), _p(a, ctypes.c_double))

    def set_mesh(self, V, F):
        """The triangles of every body of the input assembly: V (m, 3) mm, F (k, 3) indices."""
        V = _f8(V).reshape(-1, 3)
        F = np.ascontiguousarray(F, dtype=np.int32).reshape(-1, 3)
        self.lib.cw_set_mesh(self.h, len(V), _p(V, ctypes.c_double), len(F), _p(F, ctypes.c_int32))

    # ------------------------------------------------------------------------------------------------------------------------------ running
    def step(self, frames=1):
        self.lib.cw_step(self.h, int(frames))

    def relax(self, frames=45):
        self.lib.cw_relax(self.h, int(frames))

    def mark_hooked(self):
        """Remember which neighbouring links are linked now; the guard keeps those linked."""
        self.lib.cw_mark_hooked(self.h)
        return self.hooked[:max(0, self.n - 1)].copy()

    def reset_guard(self):
        self.lib.cw_reset_guard(self.h)

    def linking(self, a, b):
        return self.lib.cw_linking(self.h, int(a), int(b))

    def gravity_direction(self, v):
        v = np.asarray(v, float)
        n = float(np.linalg.norm(v))
        v = v / n if n > 1e-12 else np.array([0.0, 0.0, -1.0])
        self.set(gx=v[0], gy=v[1], gz=v[2])

    def check(self):
        """{"clearance" (least distance between the wires of two links in wire diameters, 1 = touching), "obstacle_depth" (mm), "pin_miss" (mm), "apart" (joints that were
        linked and are not any more), "pitch_max" (longest distance between neighbouring centres, in taut spacings)}."""
        out = np.zeros(8)
        self.lib.cw_check(self.h, _p(out, ctypes.c_double))
        return {"clearance": float(out[0]), "obstacle_depth": float(out[1]), "pin_miss": float(out[2]), "apart": int(out[3]), "pitch_max": float(out[4])}

    def stats(self):
        return dict(zip(STAT_NAMES, (float(v) for v in self._stat)))

    @property
    def rms_speed(self):
        """RMS speed of the free links, mm/s: how far the chain is from rest."""
        return float(self._stat[2])

    # ------------------------------------------------------------------------------------------------------------------------------ poses
    def set_poses(self, X, Q):
        self.X[:] = X
        self.Q[:] = Q
        self.V[:] = 0
        self.Om[:] = 0

    def vertices(self, i):
        """The 22 centreline vertices of link i in the world (the stadium's wire), (22, 3)."""
        loop = _loop(self.half_straight, self.width / 2)
        return self.X[i] + loop @ matrix_from_quat(self.Q[i]).T


_LOOP_CACHE = {}


def _loop(hl, rho, karc=10):
    key = (round(hl, 9), round(rho, 9))
    if key not in _LOOP_CACHE:
        pts = []
        for k in range(karc + 1):
            f = -np.pi / 2 + np.pi * k / karc
            pts.append((hl + rho * np.cos(f), rho * np.sin(f), 0.0))
        for k in range(karc + 1):
            f = np.pi / 2 - np.pi * k / karc
            pts.append((-hl - rho * np.cos(f), rho * np.sin(f), 0.0))
        _LOOP_CACHE[key] = np.array(pts)
    return _LOOP_CACHE[key]


# ---------------------------------------------------------------------------------------------------------------------------------- starting poses
def smooth_path(pts, per=24):
    """Catmull-Rom curve through the control points (an (m, 3) array)."""
    pts = np.asarray(pts, float)
    n = len(pts)
    out = []
    for i in range(n - 1):
        p0, p1, p2, p3 = pts[max(0, i - 1)], pts[i], pts[i + 1], pts[min(n - 1, i + 2)]
        for k in range(per):
            t = k / per
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(pts[-1].copy())
    return np.array(out)


def lay_path(world, pts, spacing=None, s0=0.0):
    """Put the links along a polyline, one every `spacing` mm (a little more than the taut spacing by default), alternating 90 degrees about the path, just touching."""
    pts = np.asarray(pts, float)
    n = world.n
    sp = spacing or world.pitch * 1.002
    cum = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    total = cum[-1]
    pos = []
    for i in range(n):
        s = s0 + i * sp
        if s >= total:
            a, b = pts[-2], pts[-1]
            ln = np.linalg.norm(b - a) or 1.0
            t = 1 + (s - total) / ln
        else:
            k = int(np.searchsorted(cum, s))
            k = max(k, 1)
            a, b = pts[k - 1], pts[k]
            t = (s - cum[k - 1]) / ((cum[k] - cum[k - 1]) or 1.0)
        pos.append(a + t * (b - a))
    pos = np.array(pos)
    bvec = None
    for i in range(n):
        p0, p1 = pos[max(0, i - 1)], pos[min(n - 1, i + 1)]
        tv = p1 - p0
        tv = tv / (np.linalg.norm(tv) or 1.0)
        if bvec is None:
            bvec = np.array([0.0, 0.0, 1.0]) if abs(tv[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        b = bvec - np.dot(bvec, tv) * tv
        b = b / (np.linalg.norm(b) or 1.0)
        bvec = b
        z = b if i % 2 == 0 else np.cross(tv, b)
        y = np.cross(z, tv)
        world.X[i] = pos[i]
        world.Q[i] = quat_from_matrix(np.column_stack([tv, y, z]))
    world.V[:] = 0
    world.Om[:] = 0
