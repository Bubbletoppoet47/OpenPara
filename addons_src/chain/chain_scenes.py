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
    L = 70.0 * D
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


SUITE = [(k, s) for k in "ABCDE" for s in range(8)]


def run(scene, polish=True, seconds=120.0, progress=None):
    return cs.hang(scene["path"], scene["d"], scene["li"], scene["wi"], scene["bend"], scene["count"], scene["pins"], scene["obstacles"], steps=scene["steps"], seconds=seconds,
                   polish=polish, progress=progress, stud=scene.get("stud", False))


def summary(res):
    v = res["check"]
    return {"ok": bool(v["ok"]), "settled": bool(v.get("settled")), "steps": int(v.get("steps", 0)), "clearance": round(float(v["clearance"]), 3), "bend": round(float(v["bend"]), 1),
            "pin_miss": round(float(v["pin_miss"]), 3), "penetration": round(float(v["penetration"]), 3), "cleaned": bool(res["cleaned"]), "problems": list(v["problems"])}


def run_case(args):
    """For multiprocessing.Pool: (kind, seed) -> (kind, seed, summary)."""
    kind, seed = args
    return kind, seed, summary(run(random_case(kind, seed)))
