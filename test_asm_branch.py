"""The experimental drag solver (Settings > Assembly > Assembly drag solver; asm_branch.py): the setting, and that the solver does what it says.

  * the setting exists, is "current" by default, keeps what is chosen, holds an unknown value at "current" and has a page in the Settings window;
  * on a free slide it moves only the dragged part (no neighbour is touched) and costs the same in a small and in a big stack;
  * a rigid group (lock mates) and a hub with branches follow the dragged part exactly, every mate holding, the dragged part ON the mouse;
  * a push that the chain cannot follow (a stack on a fixed floor) is handed to the current solver for that move and ends exactly where the current
    solver ends; after repeated failures it rests (2, 4, ... moves) instead of failing every move;
  * a Python error inside it, or a part that cannot be placed, is the same: the poses are put back and the current solver does the move;
  * the real Test Assembly (a square tube butted on another) is dragged in 7 directions in both modes: every step on the mates, no failure;
  * in the window: the setting is read when the drag starts, the end of the drag is the current solver's full solve, the status line says what happened,
    and with the setting on "current" nothing of this is used.
"""
import faulthandler; faulthandler.dump_traceback_later(170, exit=True)
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from build123d import Box
import settings, asm_model as am, asm_branch as ab, pm_model as pm

# ------------------------------------------------------------------------------------------------------------- the setting
d, lo, hi, label = settings.SPEC["drag_solver"]
assert d == "current" and set(hi) == {"current", "branch"} and "solver" in label.lower(), settings.SPEC["drag_solver"]
assert settings.clamp("drag_solver", "no such solver") == "current" and settings.clamp("drag_solver", 5) == "current"
assert settings.get("drag_solver") == "current"
settings.set_many({"drag_solver": "branch"}); assert settings.get("drag_solver") == "branch"
settings.load(); assert settings.get("drag_solver") == "branch", "kept in settings.json"
settings.reset(); settings.load(); assert settings.get("drag_solver") == "current", "reset puts it back"

from PyQt6.QtWidgets import QApplication
app = QApplication([])
import settings_dialog
dlg = settings_dialog.SettingsDialog()
names = [dlg.sections.item(i).text() for i in range(dlg.sections.count())]
assert "Assembly" in names, names
f = dlg.fields["drag_solver"]
assert f.kind == "choice" and [f.combo.itemData(i) for i in range(f.combo.count())] == ["current", "branch"]
assert dlg.values()["drag_solver"] == "current"
f.combo.setCurrentIndex(1); assert dlg.values()["drag_solver"] == "branch"
dlg.reset_defaults(); assert dlg.values()["drag_solver"] == "current" and f.combo.currentData() == "current"
f.combo.setCurrentIndex(1); dlg.apply(); assert settings.get("drag_solver") == "branch"
settings.reset(); assert settings.get("drag_solver") == "current"
print("setting ok")

# ------------------------------------------------------------------------------------------------------------- the models
BOX = Box(100, 100, 20)
TOP = [f for f in BOX.faces() if abs(f.normal_at().Z - 1) < 1e-6][0]
BOT = [f for f in BOX.faces() if abs(f.normal_at().Z + 1) < 1e-6][0]
RF = lambda c, f: {"c": c["id"], "k": "face", "r": am.face_ref(f)}


def stack(n, locked=0, loose_base=False):
    """n boxes on top of each other (the first fixed unless loose_base), each on the one below by a plane-on-plane mate; the top `locked` boxes are
    locked to each other instead (a rigid group)."""
    A = am.Assembly(); A.solid_fn = lambda c: BOX
    comps = [A.add_component("B", pos=(0, 0, 30 * i), fixed=(i == 0 and not loose_base)) for i in range(n)]
    for i in range(1, n):
        if locked >= 2 and i >= n - locked + 1:
            m = A.add_mate("lock", [{"c": comps[i - 1]["id"]}, {"c": comps[i]["id"]}])
        else:
            m = A.add_mate("coincident", [RF(comps[i - 1], TOP), RF(comps[i], BOT)])
        A.prepare(m)
    assert A.solve()
    return A, comps


def tree(arms, length, stack_n=3):
    """A loose box (the hub) with `arms` arms of `length` boxes, each locked to the one before it, and a short loose stack under it."""
    A = am.Assembly(); A.solid_fn = lambda c: BOX
    base = A.add_component("B", pos=(0, 0, -30 * stack_n), fixed=True)
    below = [base]
    for i in range(stack_n):
        c = A.add_component("B", pos=(0, 0, -30 * (stack_n - 1 - i)), fixed=False)
        A.prepare(A.add_mate("coincident", [RF(below[-1], TOP), RF(c, BOT)])); below.append(c)
    hub = below[-1]
    A.prepare(A.add_mate("coincident", [RF(below[-1], TOP), RF(hub, BOT)])) if False else None
    arm_ids = []
    for a in range(arms):
        prev, ids = hub, []
        for j in range(length):
            c = A.add_component("B", pos=(130 * (a + 1) + 110 * j, 40 * a, 0), fixed=False)
            A.prepare(A.add_mate("lock", [{"c": prev["id"]}, {"c": c["id"]}])); prev = c; ids.append(c["id"])
        arm_ids.append(ids)
    assert A.solve()
    return A, hub, arm_ids


def worst_res(A):
    w = 0.0
    for m in A.active_mates():
        r = np.asarray(A.mate_residual(m), float)
        if r.size:
            w = max(w, float(np.max(np.abs(r))))
    return w


def poses(A):
    return {c["id"]: (np.array(c["pos"], float), np.array(c["rv"], float)) for c in A.components}


def start(A, comp):
    cid = comp["id"]
    cl = A.cluster(cid); A.drag_reset()
    for k in cl:
        A._comp_scale(A.comp(k))
    return cid, cl, A.pose(comp)


def drag(A, comp, targets, mode, grab=(0, 0, 0)):
    """The same mouse moves with either solver; returns the BranchDrag (or None) and the time of each move in ms."""
    cid, cl, (R0, t0) = start(A, comp)
    g = np.array(grab, float)
    bd = ab.BranchDrag(A, cid, cl, g) if mode == "branch" else None
    ms = []
    for dv in targets:
        T0 = time.perf_counter()
        if bd is not None:
            bd.step(R0, t0 + np.array(dv, float))
        else:
            A.solve(drag={cid: (R0, t0 + np.array(dv, float))}, limit=cl, grab={cid: g})
        ms.append(1000 * (time.perf_counter() - T0))
    return bd, ms


# ------------------------------------------------------------------------------------------------------------- a free slide
SLIDE = [(i * 1.0, i * 0.5, 0.0) for i in range(1, 9)]
for n in (6, 24):
    before = {}
    A, comps = stack(n); top = comps[-1]; before = poses(A)
    bd, ms = drag(A, top, SLIDE, "branch")
    R, t = A.pose(top)
    assert np.allclose(t, before[top["id"]][0] + np.array(SLIDE[-1]), atol=1e-6), (n, t)
    assert worst_res(A) < 1e-6 and bd.stats["branch"] == 8 and bd.stats["fallback"] == 0, (n, bd.stats)
    for c in comps[:-1]:                                         # nothing else was touched
        assert np.allclose(poses(A)[c["id"]][0], before[c["id"]][0], atol=1e-9) and np.allclose(poses(A)[c["id"]][1], before[c["id"]][1], atol=1e-9)
    assert bd.stats["placed"] == 0, "the part below keeps its mate, so nothing is solved for it"
    assert A._skip_mates == frozenset() and not any(m.get("suppressed") for m in A.mates), "nothing is left switched off"
    print(f"free slide, stack of {n}: median {np.median(ms):.2f} ms, {bd.stats}")
A, comps = stack(24); bd, ms = drag(A, comps[-1], SLIDE[:3], "branch"); A2, c2 = stack(24); _, ms2 = drag(A2, c2[-1], SLIDE[:3], "current")
tb, tc = float(np.median(ms)), float(np.median(ms2))
assert tb < 100 and tb * 5 < tc, f"free slide in a stack of 24: branch {tb:.1f} ms, current {tc:.1f} ms"
assert np.allclose(A.pose(comps[-1])[1], A2.pose(c2[-1])[1], atol=1e-3), "both end where the mouse is"

# ------------------------------------------------------------------------------------------------------------- a rigid group
A, comps = stack(12, locked=4); top = comps[-1]
b0 = poses(A)
bd, ms = drag(A, top, SLIDE, "branch")
assert bd.stats["fallback"] == 0 and bd.stats["branch"] == 8, bd.stats
assert worst_res(A) < 1e-6, worst_res(A)
for c in comps[-4:]:                                             # the four locked boxes moved together by exactly the mouse move
    assert np.allclose(A.pose(c)[1], b0[c["id"]][0] + np.array(SLIDE[-1]), atol=1e-5), (c["name"], A.pose(c)[1])
for c in comps[:-4]:
    assert np.allclose(poses(A)[c["id"]][0], b0[c["id"]][0], atol=1e-9), "the boxes below stay"
A2, c2 = stack(12, locked=4); drag(A2, c2[-1], SLIDE, "current")
assert worst_res(A2) < 1e-6
print("rigid group ok:", bd.stats)

# ------------------------------------------------------------------------------------------------------------- a hub with branches
A, hub, arms = tree(3, 4)
b0 = poses(A)
MOVE = [(i * 2.0, i * 1.0, 0.0) for i in range(1, 7)]
bd, ms = drag(A, hub, MOVE, "branch")
assert bd.stats["fallback"] == 0 and bd.stats["branch"] == 6, bd.stats
assert worst_res(A) < 1e-6, worst_res(A)
assert np.allclose(A.pose(hub)[1], b0[hub["id"]][0] + np.array(MOVE[-1]), atol=1e-6), "the hub is on the mouse"
for ids in arms:
    for cid in ids:
        assert np.allclose(A.pose(A.comp(cid))[1], b0[cid][0] + np.array(MOVE[-1]), atol=1e-5), "every arm follows"
print(f"hub with 3 arms of 4 ok: median {np.median(ms):.1f} ms, placed {bd.stats['placed']}")
A2, h2, _ = tree(3, 4); _, ms2 = drag(A2, h2, MOVE, "current")
print(f"   (the current solver: median {np.median(ms2):.1f} ms, hub ends {np.linalg.norm(A2.pose(h2)[1] - (b0[hub['id']][0] + np.array(MOVE[-1]))):.2f} mm from the mouse)")

# a loop: three boxes locked to each other in a triangle (a part with two parents) - every mate must hold
A = am.Assembly(); A.solid_fn = lambda c: BOX
a1, a2, a3 = (A.add_component("B", pos=(120 * i, 0, 0), fixed=False) for i in range(3))
for p, q in ((a1, a2), (a2, a3), (a1, a3)):
    A.prepare(A.add_mate("lock", [{"c": p["id"]}, {"c": q["id"]}]))
assert A.solve()
bd, ms = drag(A, a1, MOVE, "branch")
assert worst_res(A) < 1e-6 and np.allclose(A.pose(a3)[1], np.array([240, 0, 0]) + np.array(MOVE[-1]), atol=1e-5), "a loop of locks follows the hub"
print("loop ok:", bd.stats)

# ------------------------------------------------------------------------------------------------------------- what it cannot follow: the current solver does it
PUSH = [(0.0, 0.0, -1.0 * i) for i in range(1, 13)]
A, comps = stack(8); bd, ms = drag(A, comps[-1], PUSH, "branch")
A2, c2 = stack(8); drag(A2, c2[-1], PUSH, "current")
assert bd.stats["fallback"] >= 2 and bd.stats["branch"] == 0, bd.stats
assert bd.stats["rest"] >= 4, f"after repeated failures it rests: {bd.stats}"
assert bd.stats["fallback"] + bd.stats["rest"] == 12
assert worst_res(A) < 1e-6
for c, k in zip(comps, c2):                                      # the fallback IS the current solver: the same poses, move by move
    assert np.allclose(A.pose(c)[1], A2.pose(k)[1], atol=1e-6) and np.allclose(A.pose(c)[0], A2.pose(k)[0], atol=1e-6)
print("push into the floor ok:", bd.stats)
# the rest ends: a push that turns into a slide is taken by the branch walk again
A, comps = stack(8); cid, cl, (R0, t0) = start(A, comps[-1]); bd = ab.BranchDrag(A, cid, cl, np.zeros(3))
for dv in PUSH[:6]:
    bd.step(R0, t0 + np.array(dv))
assert bd.fails >= 2
bd.cool = 0
for k in range(1, 6):
    bd.step(R0, t0 + np.array([float(k), 0.0, -1.0]))             # still pushing into the box below, so it fails again - but sliding sideways is free:
A, comps = stack(8); cid, cl, (R0, t0) = start(A, comps[-1]); bd = ab.BranchDrag(A, cid, cl, np.zeros(3))
bd.fails, bd.cool = 3, 0
bd.step(R0, t0 + np.array([3.0, 1.0, 0.0])); assert bd.mode == "branch" and bd.fails == 0, (bd.mode, bd.fails)

# a Python error inside the walk, and a part that cannot be placed: the poses go back and the current solver does the move
for what in ("error", "no fit"):
    A, comps = stack(12, locked=3); top = comps[-1]; b0 = poses(A)
    real = A.fit_component
    A.fit_component = (lambda *a, **k: 1 / 0) if what == "error" else (lambda *a, **k: False)
    bd, ms = drag(A, top, SLIDE, "branch")
    A.fit_component = real
    assert bd.stats["fallback"] >= 1 and bd.stats["branch"] == 0, (what, bd.stats)
    assert worst_res(A) < 1e-6 and A._skip_mates == frozenset(), what
    A2, c2 = stack(12, locked=3); drag(A2, c2[-1], SLIDE, "current")
    assert np.allclose(A.pose(top)[1], A2.pose(c2[-1])[1], atol=1e-6), what
print("fallbacks ok")

# a dragged part with nothing tied to it: the same as the current solver, and it says so
A = am.Assembly(); A.solid_fn = lambda c: BOX
solo = A.add_component("B", pos=(0, 0, 0), fixed=False); fx = A.add_component("B", pos=(300, 0, 0), fixed=True)
bd, ms = drag(A, solo, SLIDE, "branch")
assert bd.mode == "alone" and np.allclose(A.pose(solo)[1], np.array(SLIDE[-1]), atol=1e-6) and "nothing else" in bd.summary()

# ------------------------------------------------------------------------------------------------------------- the real Test Assembly
TA = os.path.join(HERE, "test_data", "ta")
text = open(os.path.join(TA, "Assembly", "Test Assembly.gpa")).read()
docs = {}


def solid_fn(c):
    p = os.path.normpath(os.path.join(TA, "Assembly", c["path"].replace("\\", "/")))
    if p not in docs:
        dd = pm.Document.from_json(open(p).read()); dd.rebuild(); docs[p] = dd
    return docs[p].solid


GRAB = np.array([19.05, 0, -12.7])
ends = {}
for mode in ("current", "branch"):
    for name, dv in (("along", (0, 1, 0)), ("back", (0, -1, 0)), ("into", (-1, 0, 0)), ("away", (1, 0, 0)), ("up", (0, 0, 1)), ("down", (0, 0, -1)),
                     ("diagonal", (0.7, 0.7, 0.3))):
        A = am.Assembly.from_json(text); A.solid_fn = solid_fn; assert A.solve()
        c = A.components[1]
        bd, ms = drag(A, c, [np.array(dv, float) * 8.0 * k for k in range(1, 41)], mode, grab=GRAB)
        res = worst_res(A)
        assert res < 1e-4, (mode, name, res)
        ends[(mode, name)] = A.pose(c)[1]
        if bd is not None:
            assert bd.stats["fallback"] + bd.stats["branch"] + bd.stats["rest"] + (bd.stats["moves"] if bd.mode == "alone" else 0) >= 40, bd.stats
for name in ("along", "back", "into", "away", "up", "down", "diagonal"):
    gap = float(np.linalg.norm(ends[("current", name)] - ends[("branch", name)]))
    print(f"Test Assembly, {name:8s}: the two solvers end {gap:.3f} mm apart")
    assert gap < 1.0, (name, gap)
print("Test Assembly ok")

# ------------------------------------------------------------------------------------------------------------- in the window
import sk_tools as sk
import gpd_app
tmp = tempfile.mkdtemp()


def make_part(name, rect, depth):
    dd = pm.Document(); sk0 = dd.add(pm.new_feature("sketch", plane={"base": "Top"})); dd.rebuild(); m = dd.models[sk0["id"]]
    sk.add_rect_corner(m, rect[0], rect[1]); sk.solve_model(m); dd.store_sketch(sk0["id"])
    dd.add(pm.new_feature("extrude", sketch=sk0["id"], depth=str(depth))); dd.rebuild()
    p = os.path.join(tmp, name); open(p, "w").write(dd.to_json()); return p


sh = gpd_app.AppShell([]); win = sh.new_assembly()
win.insert_files([make_part("base.gpd", ((0, 0), (60, 40)), 10), make_part("b1.gpd", ((0, 0), (10, 10)), 10), make_part("b2.gpd", ((0, 0), (10, 10)), 10)])
win.update_all(fit=True)
A = win.asm
base, pa, pb = A.components
base["fixed"], pa["fixed"], pb["fixed"] = True, False, False
face = lambda c, z: [f for f in A.solid_fn(c).faces() if abs(f.normal_at().Z - z) < 1e-6][0]
A.prepare(A.add_mate("coincident", [RF(base, face(base, 1)), RF(pa, face(pa, -1))])); assert A.solve()
A.prepare(A.add_mate("lock", [{"c": pa["id"]}, {"c": pb["id"]}])); assert A.solve()
win.update_all()
saved = {c["id"]: (list(c["pos"]), list(c["rv"])) for c in A.components}
D = np.array([0.0, 0.0, -1.0])
win.view_vectors = lambda: (D, np.array([1.0, 0, 0]), np.array([0, 1.0, 0]))
win.ed.ray = lambda x, y: (np.array([0.1 * x, 0.1 * y, 1000.0]), D)
hz = float(A.pose(pa)[1][2])
win.surface_hit = lambda x, y: (np.array([0.0, 0.0, hz]), pa["id"], 0)


def window_drag(choice):
    settings.set_many({"drag_solver": choice}, persist=False)
    for c in A.components:
        c["pos"], c["rv"] = list(saved[c["id"]][0]), list(saved[c["id"]][1])
    assert A.solve()
    st = win.drag_begin(0, 0, "move")
    assert st is not None
    for k in range(1, 11):
        win.drag_move(st, 4 * k, 2 * k)
    win.drag_end(st)
    return st


p0a, p0b = np.array(saved[pa["id"]][0]), np.array(saved[pb["id"]][0])
st = window_drag("branch")
assert st["branch"] is not None and st["branch"].stats["moves"] == 10 and st["branch"].stats["branch"] == 10, st["branch"].stats
pa_now, pb_now = A.pose(pa)[1], A.pose(pb)[1]
assert np.allclose(pa_now, p0a + [4.0, 2.0, 0.0], atol=1e-5) and np.allclose(pb_now, p0b + [4.0, 2.0, 0.0], atol=1e-5), (pa_now, pb_now)
assert worst_res(A) < 1e-6
assert win.statusBar().currentMessage().startswith("Experimental solver: 10 of 10 moves"), win.statusBar().currentMessage()
assert win.last_drag_stats["branch"] == 10
st = window_drag("current")
assert st["branch"] is None
assert np.allclose(A.pose(pb)[1], pb_now, atol=1e-5) and np.allclose(A.pose(pa)[1], pa_now, atol=1e-5), "the current solver ends in the same place"
assert not win.statusBar().currentMessage().startswith("Experimental"), "nothing is said when the setting is Current"
real = ab.BranchDrag
ab.BranchDrag = lambda *a, **k: 1 / 0                              # the experimental solver cannot even start: the drag is the current solver's
st = window_drag("branch"); ab.BranchDrag = real
assert st["branch"] is None and np.allclose(A.pose(pb)[1], pb_now, atol=1e-5)
settings.reset()
print("window ok")
print("PASS"); os._exit(0)
