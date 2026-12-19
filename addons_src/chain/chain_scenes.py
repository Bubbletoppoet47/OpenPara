"""chain_scenes.py - the named scenes and the random cases the chain solver is tested with, and the built-in example of the Chain Generator.  No window in it.

A scene is a dict: {"name", "text" (what it shows), "d", "li", "wi", "bend", "count", "path" (k, 3) mm, "pins" [(link, point, peg or None)], "obstacles" [Plane / Bar in mm], "floor" z or None,
"steps"}.  run(scene) settles it and gives chain_solver.hang's answer.  random_case(kind, seed) makes one of the 40 cases of the robustness suite (5 kinds of 8): the tests run them on all cores
and count how many come out `ok` (settled, no wires crossing, the pins reached, the bend within the limit, nothing inside an obstacle)."""
import math

import numpy as np
from scipy.interpolate import splprep, splev

import chain_solver as cs

D = 5.0                                          # the wire diameter of the scenes (mm); all other lengths are given in wire diameters and scaled by it


def spline(ctrl, n=600):
    """A smooth 3D curve through the control points (chord-length parametrised cubic spline)."""
    c = np.asarray(ctrl, float)
    tck, _ = splprep(c.T, k=min(3, len(c) - 1), s=0)
    return np.array(splev(np.linspace(0, 1, n), tck)).T


def line(a, b, n=50):
    a, b = np.asarray(a, float), np.asarray(b, float)
    t = np.linspace(0, 1, n)[:, None]
    return a + (b - a) * t


def base(name, text, path, pins, count, obstacles=(), steps=6000, style="standard", **kw):
    _lbl, li, wi, bend, stud = cs.STYLES[style]
    s = {"name": name, "text": text, "d": D, "li": li * D, "wi": wi * D, "bend": bend, "stud": stud, "count": count, "path": np.asarray(path, float), "pins": pins,
         "obstacles": list(obstacles), "steps": steps}
    s.update(kw)
    return s


def floor_plane(z=0.0, size=None):
    return cs.Plane((0, 0, z), (0, 0, 1), 0.5, "floor")


def scene_level():
    L = 84.0 * D
    return base("level", "Two pins at the same height: the chain hangs as a catenary.", line((-L / 2, 0, 0), (L / 2, 0, 0)), [(0, (-L / 2, 0, 0), None), (-1, (L / 2, 0, 0), None)], 29)


def scene_bar():
    L = 84.0 * D
    bar = cs.Bar((0, -60 * D, -6 * D), (0, 60 * D, -6 * D), 11 * D, 0.4, "bar")
    path = np.array([(-L / 2, 0, 0), (-21 * D, 0, 5 * D), (0, 0, (-6 + 11 + 1.6) * D), (21 * D, 0, 5 * D), (L / 2, 0, 0)])
    return base("bar", "Two pins and a bar between them: the chain lies over the bar.", spline(path, 400), [(0, (-L / 2, 0, 0), None), (-1, (L / 2, 0, 0), None)], 29, [bar], 8000)


def scene_floor_wall():
    wall = cs.Plane((0, 3.4 * D, 0), (0, -1, 0), 0.5, "wall")
    pts = [(0, 0, 62 * D), (0, 0, 4 * D)] + [(x * D, 8 * D * math.sin(x / 9.0) - 8 * D, 2 * D) for x in np.linspace(3, 70, 30)]
    return base("floor_wall", "Hung from one pin, lying on the floor against a wall.", spline(pts, 500), [(0, (0, 0, 62 * D), None)], 40, [floor_plane(0.0), wall], 9000)


def scene_rough(variant=2):
    a, b = np.array([-40 * D, 0, 10 * D]), np.array([40 * D, 0, 0.0])
    t = np.linspace(0, 1, 400)
    dense = np.outer(1 - t, a) + np.outer(t, b)
    if variant == 1:
        dense = dense + np.c_[np.zeros(400), np.zeros(400), 22 * D * np.sin(math.pi * t)]
    elif variant == 2:
        dense = dense + np.c_[np.zeros(400), np.zeros(400), 12 * D * np.sin(5 * math.pi * t) * np.sin(math.pi * t) ** 0.5]
    return base(f"rough{variant}", "The same two pins; three different rough paths must settle into the same hang.", dense, [(0, a, None), (-1, b, None)], 29, steps=8000)


def scene_helix():
    t = np.linspace(0, 1, 300)
    a = np.array([-30 * D, 0, 40 * D])
    path = np.c_[18 * D * np.cos(2 * np.pi * 2.0 * t) - 30 * D * 0.0, 18 * D * np.sin(2 * np.pi * 2.0 * t), 40 * D - 55 * D * t]
    return base("helix", "A 3D curve (a helix): the chain is held at the top and the bottom.", path, [(0, path[0], None), (-1, path[-1], None)], 36)


def scene_heap():
    ctrl = [(-45 * D, -12 * D, 22 * D), (-15 * D, 10 * D, 12 * D), (15 * D, -8 * D, 8 * D), (45 * D, 8 * D, 6 * D)]
    return base("heap", "A free chain dropped on the floor along a curve in 3D.", spline(ctrl), [], 30, [floor_plane(0.0)], 8000)


def scene_stud():
    L = 64.0 * D                                # (the pins hold the outer ends of the end links: 11 links apart are 66 d, and the two end links reach 2.6 d beyond that)
    return base("stud", "Stud link chain between two pins.", line((-L / 2, 0, 0), (L / 2, 0, 0)), [(0, (-L / 2, 0, 0), None), (-1, (L / 2, 0, 0), None)], 12, style="stud")


NAMED = {"level": scene_level, "bar": scene_bar, "floor_wall": scene_floor_wall, "rough0": lambda: scene_rough(0), "rough1": lambda: scene_rough(1), "rough2": lambda: scene_rough(2),
         "helix": scene_helix, "heap": scene_heap, "stud": scene_stud}


def random_case(kind, seed):
    """One case of the robustness suite.  kind: "A" two pins at random 3D points, random 3D spline; "B" one pin, the chain falls to the floor and wanders in 3D; "C" two pins and a bar;
    "D" a free chain dropped on the floor; "E" two pins, a floor under them and a bar between."""
    r = np.random.default_rng(1000 * ord(kind) + seed)
    li = 3.5 * D
    N = int(r.choice([29, 36, 40]))
    Lc = (N - 1) * li
    obstacles, pins = [], []
    k = D
    if kind == "A":
        while True:
            a = r.uniform([-45, -12, -10], [45, 12, 25]) * k
            b = r.uniform([-45, -12, -10], [45, 12, 25]) * k
            if 25 * k < np.linalg.norm(a - b) < 0.8 * Lc:
                break
        mids = [r.uniform([-50, -20, -20], [50, 20, 35]) * k for _ in range(r.integers(2, 5))]
        pins = [(0, a, None), (-1, b, None)]
        ctrl = [a] + mids + [b]
    elif kind == "B":
        a = np.array([r.uniform(-20, 20), r.uniform(-10, 10), r.uniform(25, 0.75 * Lc / k)]) * k
        mids = [np.array([a[0], a[1], 4 * k])] + [np.array([r.uniform(-60, 60), r.uniform(-30, 30), r.uniform(2, 6)]) * k for _ in range(r.integers(2, 5))]
        pins = [(0, a, None)]
        obstacles = [floor_plane(0.0)]
        ctrl = [a] + mids
    elif kind == "C":
        a = np.array([-40, r.uniform(-5, 5), r.uniform(0, 8)]) * k
        b = np.array([40, r.uniform(-5, 5), r.uniform(0, 8)]) * k
        bx, by, bz = r.uniform(-20, 20), r.uniform(-15, -4), r.uniform(6, 12)
        obstacles = [cs.Bar((bx * k, -60 * k, by * k), (bx * k, 60 * k, by * k), bz * k, 0.4, "bar")]
        pins = [(0, a, None), (-1, b, None)]
        mids = [np.array([r.uniform(-25, 25), r.uniform(-8, 8), by + bz + r.uniform(1, 8)]) * k for _ in range(3)]
        mids.sort(key=lambda p: p[0])
        ctrl = [a] + mids + [b]
    elif kind == "D":
        obstacles = [floor_plane(0.0)]
        ctrl = [r.uniform([-40, -20, 8], [40, 20, 40]) * k for _ in range(r.integers(3, 6))]
    else:
        a, b = np.array([-35, r.uniform(-5, 5), 14.0]) * k, np.array([35, r.uniform(-5, 5), 14.0]) * k
        pins = [(0, a, None), (-1, b, None)]
        bx, by, bz = r.uniform(-12, 12), r.uniform(4, 8), r.uniform(5, 8)
        obstacles = [floor_plane(0.0), cs.Bar((bx * k, -60 * k, by * k), (bx * k, 60 * k, by * k), bz * k, 0.4, "bar")]
        ctrl = [a, np.array([-15, r.uniform(-8, 8), 18]) * k, np.array([bx, r.uniform(-8, 8), by + bz + 3]) * k, np.array([15, r.uniform(-8, 8), 18]) * k, b]
    return base(f"{kind}{seed}", f"random case {kind}{seed}", spline(ctrl), pins, N, obstacles, 9000)


# ------------------------------------------------------------------------------------------------------------------------------------ thin parts with holes
# A thin wall (a plate standing between the two ends of the chain) with a hole the chain passes through, and a thin plate with holes the chain is dropped on.  The chain may cross the
# wall only inside the hole, and may not end below the plate (inside its footprint) unless it hangs in one of its holes.  These are not part of the 40 cases of SUITE: THIN has its own.
def _tessellate(solid):
    """(V, F) of a build123d solid, the triangles turned outwards (as chain_core.Body.mesh does it)."""
    from build123d import Vector
    V, F, off = [], [], 0
    for f in solid.faces():
        v, t = f.tessellate(0.05, 0.35)
        if not v or not t:
            continue
        P = np.array([[q.X, q.Y, q.Z] for q in v])
        T = np.array(t, dtype=np.int64)
        n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
        c = P[T].mean(1)
        k = int(np.argmax(np.linalg.norm(n, axis=1)))
        want = f.normal_at(Vector(*c[k]))
        if float(np.dot(n[k], [want.X, want.Y, want.Z])) < 0:
            T = T[:, ::-1]
        V.append(P)
        F.append(T + off)
        off += len(P)
    return np.vstack(V), np.vstack(F)


def thin_wall(t, R, hc, size=2000.0, mu=0.5):
    """A wall t mm thick standing in the plane x = 0 (size x size mm, centred on the hole) with a round hole of radius R at hc = (0, y, z): a Mesh in mm."""
    from build123d import Box, Cylinder, Pos, Rot
    s = Pos(0, hc[1], hc[2]) * Box(t, size, size)
    s = s - Pos(0, hc[1], hc[2]) * Rot(0, 90, 0) * Cylinder(R, 4 * t)
    return cs.Mesh(*_tessellate(s), mu, "wall")


def thin_plate(t, holes, L=300.0, W=200.0, mu=0.5):
    """A plate t mm thick, its top at z = 0, L x W mm, with round holes [(x, y, radius)] (all in mm): a Mesh."""
    from build123d import Box, Cylinder, Pos
    s = Pos(0, 0, -t / 2) * Box(L, W, t)
    for (x, y, r) in holes:
        s = s - Pos(x, y, 0) * Cylinder(r, 4 * t)
    return cs.Mesh(*_tessellate(s), mu, "plate")


def thin_case(kind, seed):
    """kind "F": two pins on the two sides of a thin wall, the chain goes through the hole in it (and hangs slack).  "G": a free chain dropped on a thin plate with holes.
    Returns (scene, info) where info is what thin_problems needs."""
    r = np.random.default_rng(7000 + 100 * ord(kind) + seed)
    if kind == "F":
        t, R = float(r.uniform(1.0, 4.0)), float(r.choice([12.0, 15.0, 18.0, 22.0]))
        hc = (0.0, 0.0, 60.0)
        off = r.uniform(-1, 1, 2) * max(R - 9.0, 0.0) * 0.6                      # the straight line between the pins goes through the hole here
        a = np.array([-110.0, r.uniform(-30, 30), 60 + r.uniform(-25, 25)])
        b = np.array([110.0, r.uniform(-30, 30), 60 + r.uniform(-25, 25)])
        mid = np.array([0.0, off[0], hc[2] + off[1]])
        path = np.vstack([line(a, mid, 30), line(mid, b, 30)[1:]])
        sc_ = base(f"F{seed}", "a chain through the hole of a thin wall", path, [(0, a, None), (-1, b, None)], 29, [thin_wall(t, R, hc)], 6000)
        return sc_, {"kind": "F", "hc": hc, "R": R, "t": t}
    t, hr = float(r.uniform(1.0, 3.0)), float(r.choice([4.0, 7.0]))
    holes = [(float(r.uniform(-120, 120)), float(r.uniform(-70, 70)), hr) for _ in range(6)]
    ctrl = [r.uniform([-80, -40, 25], [80, 40, 70]) for _ in range(4)]
    sc_ = base(f"G{seed}", "a free chain dropped on a thin plate with holes", spline(ctrl), [], 29, [thin_plate(t, holes)], 6000)
    return sc_, {"kind": "G", "holes": holes, "t": t, "L": 300.0, "W": 200.0}


def thin_problems(x, info):
    """What went wrong with the chain x (mm, (N, 3)) in a thin_case: a list of text (empty = nothing).  The chain may cross the wall only inside its hole; no link may be below the plate
    inside its footprint unless it hangs in a hole."""
    bad = []
    if info["kind"] == "F":
        hc, R = info["hc"], info["R"]
        for k in range(len(x) - 1):
            p, q = x[k], x[k + 1]
            if p[0] * q[0] < 0:
                c = p + (q - p) * (p[0] / (p[0] - q[0]))
                d = float(np.hypot(c[1] - hc[1], c[2] - hc[2]))
                if d > R + 1.0:
                    bad.append(f"links {k} and {k + 1} are on the two sides of the wall and the joint crosses it {d:.0f} mm from the hole's axis (the hole's radius is {R:.0f})")
    else:
        for k, p in enumerate(x):
            if abs(p[0]) < info["L"] / 2 - 12 and abs(p[1]) < info["W"] / 2 - 12 and p[2] < 3.0:
                if not any((p[0] - hx) ** 2 + (p[1] - hy) ** 2 < (hr + 8.0) ** 2 for hx, hy, hr in info["holes"]):
                    bad.append(f"link {k} is below the plate (z = {p[2]:.1f} mm) where there is no hole")
    return bad


def run_thin(args):
    """For multiprocessing.Pool: (kind, seed) -> (kind, seed, problems, summary)."""
    kind, seed = args
    scene, info = thin_case(kind, seed)
    res = run(scene, polish=True, seconds=45.0)
    return kind, seed, thin_problems(res["x"], info), summary(res)


THIN = [("F", s) for s in range(8)] + [("G", s) for s in range(6)]


SUITE = [(k, s) for k in "ABCDE" for s in range(8)]


def run(scene, polish=True, seconds=120.0, progress=None, free=None):
    """free: the free orientation (chain_solver.hang); None takes it from the scene (default off)."""
    return cs.hang(scene["path"], scene["d"], scene["li"], scene["wi"], scene["bend"], scene["count"], scene["pins"], scene["obstacles"], steps=scene["steps"], seconds=seconds,
                   polish=polish, progress=progress, stud=scene.get("stud", False), free=bool(scene.get("free", False) if free is None else free))


def summary(res):
    v = res["check"]
    return {"ok": bool(v["ok"]), "settled": bool(v.get("settled")), "steps": int(v.get("steps", 0)), "clearance": round(float(v["clearance"]), 3), "bend": round(float(v["bend"]), 1),
            "pitch": [round(float(v.get("pitch_min", 1.0)), 2), round(float(v.get("pitch_max", 1.0)), 2)], "turn": [round(float(v.get("turn_min", 90.0)), 0), round(float(v.get("turn_max", 90.0)), 0)],
            "pin_miss": round(float(v["pin_miss"]), 3), "penetration": round(float(v["penetration"]), 3), "cleaned": bool(res["cleaned"]), "problems": list(v["problems"])}


def run_case(args):
    """For multiprocessing.Pool: (kind, seed) or (kind, seed, free) -> (kind, seed, summary)."""
    kind, seed = args[0], args[1]
    return kind, seed, summary(run(random_case(kind, seed), free=bool(args[2]) if len(args) > 2 else None))
