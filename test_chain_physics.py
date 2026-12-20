"""The physics of the Chain Generator (addons_src/chain/chain_physics.py, chain_sim.py, native/chain_phys.c): a chain of rigid wire links stepped as a world, with pins, locks that glide
to a pose, a grab for dragging, gravity, a floor, the triangles of an input assembly, and the checks that Lock looks at.  No window: the library is used as the tab uses it.
  - the library loads, and a chain can be made, laid along a path, relaxed and stepped;
  - Float keeps the shape of the chain and comes to rest; Run hangs it under gravity (down, or whichever way the project says);
  - the joints stay hooked under everything: locks turned all the way round, locks pulled out of reach, a link grabbed and thrown about;
  - a lock can still be moved when the chain is pulled tight (the case that used to seize up);
  - a floor and the triangles of a body hold the chain up, with no link more than a little way into them;
  - the pins hold their points, the checks see what is wrong (a pin out of reach), a locked pose is what write_back gives to the project;
  - the speed: the example's 31 links, and 100 links, take a few milliseconds a frame;
  - both finished libraries are in the add-on (the Windows DLL as well, read here as a file, so a Linux check sees a missing or stale one too) and were built from this chain_phys.c.
python test_chain_physics.py"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "chain"))

import hashlib
import re
import struct

import numpy as np

import chain_core as cc
import chain_physics as cp
import chain_sim as sm

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def finish():
    print("\nFAILED: " + str(len(FAILS)) + "\n  " + "\n  ".join(FAILS) if FAILS else "\nall ok")
    print("OK chain physics" if not FAILS else "FAIL chain physics")
    sys.exit(1 if FAILS else 0)


# ------------------------------------------------------------------------------------------------------------------------------------ the finished libraries travel with the add-on
NATIVE = os.path.join(HERE, "addons_src", "chain", "native")


def dll_exports(path):
    """(machine, exported names) of a Windows DLL, read from the file itself."""
    with open(path, "rb") as f:
        b = f.read()
    pe = struct.unpack_from("<I", b, 0x3C)[0]
    assert b[pe:pe + 4] == b"PE\0\0", "not a PE file"
    machine, nsec, _, _, _, optsize, _ = struct.unpack_from("<HHIIIHH", b, pe + 4)
    opt = pe + 24
    assert struct.unpack_from("<H", b, opt)[0] == 0x20B, "not a 64-bit PE file"
    export_rva = struct.unpack_from("<I", b, opt + 112)[0]
    secs = []
    for i in range(nsec):
        o = opt + optsize + 40 * i
        vsize, vaddr, rsize, rptr = struct.unpack_from("<IIII", b, o + 8)
        secs.append((vaddr, max(vsize, rsize), rptr))

    def off(rva):
        for va, size, ptr in secs:
            if va <= rva < va + size:
                return rva - va + ptr
        raise ValueError("rva outside the sections")

    e = off(export_rva)
    n_names, names_rva = struct.unpack_from("<II", b, e + 24)[0], struct.unpack_from("<I", b, e + 32)[0]
    names = []
    for i in range(n_names):
        o = off(struct.unpack_from("<I", b, off(names_rva) + 4 * i)[0])
        names.append(b[o:b.index(b"\0", o)].decode())
    return machine, set(names)


dll_path = os.path.join(NATIVE, "chain_phys.dll")
need = set(re.findall(r"lib\.(cw_\w+)", open(os.path.join(HERE, "addons_src", "chain", "chain_physics.py")).read()))
ok(len(need) >= 20, f"the loader names {len(need)} functions of the library")
ok(os.path.exists(dll_path), "the Windows library chain_phys.dll is in the add-on's native folder")
if os.path.exists(dll_path):
    try:
        machine, names = dll_exports(dll_path)
        ok(machine == 0x8664, f"chain_phys.dll is a 64-bit x86 Windows library (machine {machine:#x})")
        ok(need <= names, f"chain_phys.dll exports every function the loader uses (missing: {sorted(need - names) or 'none'})")
    except Exception as e:                                         # noqa: BLE001
        ok(False, f"chain_phys.dll could be read as a Windows library ({e})")
ok(os.path.exists(os.path.join(NATIVE, "chain_phys.so")), "the Linux library chain_phys.so is in the add-on's native folder")
src_hash = hashlib.sha256(open(os.path.join(NATIVE, "chain_phys.c"), "rb").read()).hexdigest()
stamps = dict(line.split(" ", 1) for line in open(os.path.join(NATIVE, "built_from.txt")).read().split("\n") if line.strip()) if os.path.exists(os.path.join(NATIVE, "built_from.txt")) else {}
for lib in ("chain_phys.so", "chain_phys.dll"):
    ok(stamps.get(lib) == src_hash, f"{lib} was built from this chain_phys.c (run native/build.py linux windows when the C changes)")

ok(cp.available(), f"the physics library is there and loads ({cp.library_path()}; {cp.error() or 'no error'})")
if not cp.available():
    print("     The chain cannot be simulated without it: build it with  python addons_src/chain/native/build.py  (linux or windows).")
    finish()


def project(points, wire=4.0, mode="line", n=None, gravity=None):
    p = cc.new_project("Phys")
    p["path"] = {"mode": mode, "points": [list(map(float, q)) for q in points]}
    p["link"]["wire"] = wire
    if n:
        p["count"] = {"mode": "fixed", "n": n}
    if gravity is not None:
        p["gravity"] = list(gravity)
    return p


def run(s, frames):
    s.step(frames)
    return s


def settle(s, limit=2400):
    left = limit
    while left > 0 and not s.settled:
        s.step(60)
        left -= 60
    return s.settled


# ------------------------------------------------------------------------------------------------------------------------------------ the world
w = cp.ChainWorld(6, 18.0, 10.0, 4.0)
ok(w.X.shape == (6, 3) and w.Q.shape == (6, 4) and w.V.shape == (6, 3) and w.is_lock.shape == (6,), "a world of 6 links has a centre, a quaternion and a velocity for each, and flags")
ok(abs(w.pitch - (18.0 - 4.0)) < 1e-9 and abs(w.half_straight - (18.0 - 10.0) / 2.0) < 1e-9, f"it knows the taut spacing and the straight part of the link ({w.pitch:.2f}, {w.half_straight:.2f} mm)")
q = np.array([0.1, -0.2, 0.3, 0.9])
q /= np.linalg.norm(q)
R = cp.matrix_from_quat(q)
ok(np.allclose(R @ R.T, np.eye(3), atol=1e-12) and np.allclose(cp.quat_from_matrix(R) * np.sign(cp.quat_from_matrix(R)[3]), q * np.sign(q[3]), atol=1e-9), "a quaternion and its matrix go to each other and back")
w.close()
try:
    cp.ChainWorld(0, 18.0, 10.0, 4.0)
    ok(False, "a chain of no links is refused")
except ValueError:
    ok(True, "a chain of no links is refused")

# ------------------------------------------------------------------------------------------------------------------------------------ Float: it keeps its shape and comes to rest
p = project([[-90, 0, 0], [0, 0, -45], [90, 0, 0]], mode="spline")
s = sm.Session(p)
n = s.n
x0 = s.world.X.copy()
ok(n >= 12 and s.mode == "float" and s.world.hooked[:n - 1].all(), f"a path is laid with {n} links, every neighbouring pair hooked")
ok(all(s.hook_state()), "and the exact linking number of every pair says they are linked")
settle(s)
ok(s.settled and s.status_text() == "Settled", f"Float comes to rest ({s.frames_run} frames)")
ok(float(np.abs(s.world.X - x0).max()) < 3.0, f"keeping its shape (the links moved at most {float(np.abs(s.world.X - x0).max()):.2f} mm)")
c = s.check()
ok(c["ok"] and c["pin_miss"] < 0.05 and c["clearance"] >= sm.OK_CLEAR and c["pitch_max"] <= 1.02, f"the checks pass (pin miss {c['pin_miss']:.3f} wire diameters, clearance {c['clearance']:.2f}, pitch {c['pitch_max']:.3f})")
P0 = np.array(cc.pins_mm(p, n)[0]["P"], float)
anchor0 = s.world.X[0] + cp.matrix_from_quat(s.world.Q[0])[:, 0] * (-1.0) * s.world.half_straight
anchor1 = s.world.X[0] + cp.matrix_from_quat(s.world.Q[0])[:, 0] * (+1.0) * s.world.half_straight
ok(min(np.linalg.norm(anchor0 - P0), np.linalg.norm(anchor1 - P0)) < 0.2, "the pin holds its point: one end of the first link is on it")

# ------------------------------------------------------------------------------------------------------------------------------------ Run: gravity
zf = float(s.world.X[:, 2].min())
s.set_mode("run", 1.0, 1.5)
ok(not s.settled and s.mode == "run", "Run wakes the chain")
run(s, 40)
ok(s.speed > 2.0 and "Still moving" in s.status_text(), f"it falls: still moving at {s.speed:.1f} mm/s ('{s.status_text()}')")
settle(s)
zr = float(s.world.X[:, 2].min())
ok(s.settled and zr < zf - 4.0, f"and hangs lower than in Float ({zf:.1f} -> {zr:.1f} mm)")
c = s.check()
ok(c["ok"] and all(s.hook_state()), f"hooked all the way, the checks pass ({c['problems']})")
# the same, in a project where gravity points up
pu = project([[-90, 0, 0], [0, 0, -45], [90, 0, 0]], mode="spline", gravity=(0.0, 0.0, 1.0))
su = sm.Session(pu)
su.set_mode("run")
settle(su)
ok(float(su.world.X[:, 2].mean()) > 10.0 and su.check()["ok"], f"with gravity pointing up the chain hangs from below, upside down (mean z {float(su.world.X[:, 2].mean()):.1f} mm)")
# the user's gravity: 0 means no pull, 2 pulls more
s2 = sm.Session(p)
s2.set_mode("run", 0.0, 1.5)
run(s2, 120)
ok(float(np.abs(s2.world.X - x0).max()) < 3.0, "a gravity of 0 in Run: nothing falls")
s3 = sm.Session(p)
s3.set_mode("run", 2.0, 1.5)
settle(s3)
ok(float(s3.world.X[:, 2].min()) <= zr + 0.01, f"a gravity of 2 hangs it at least as low as 1 ({float(s3.world.X[:, 2].min()):.1f} <= {zr:.1f} mm)")
# settle_now: the fast run the button uses
s4 = sm.Session(p)
s4.settle_now(limit=1800)
pieces = 0
while s4.step_fast(40):
    pieces += 1
ok(s4.settled and pieces >= 2 and s4.fast_left == 0 and s4.mode == "run", f"Settle now runs in pieces until it is at rest ({pieces + 1} pieces, {s4.frames_run} frames)")
ok(np.allclose(s4.world.X, s.world.X, atol=1.5), "and finds the same hanging chain as stepping it by hand")

# ------------------------------------------------------------------------------------------------------------------------------------ nothing random
a, b = sm.Session(p), sm.Session(p)
for q_ in (a, b):
    q_.set_mode("run")
    q_.step(200)
ok(np.array_equal(a.world.X, b.world.X) and np.array_equal(a.world.Q, b.world.Q), "the same project stepped twice gives exactly the same chain")

# ------------------------------------------------------------------------------------------------------------------------------------ locks: turned, pulled, moved
pl = project([[-90, 0, 0], [90, 0, 0]], n=14)
pl["pins"] = [{"link": "start", "point": None, "axis": None}, {"link": "end", "point": None, "axis": None}]
sl = sm.Session(pl)
sl.set_mode("run")
settle(sl)
j = 6
sl.world.lock(j)
sl.step(30)
q0 = sl.world.Q[j].copy()
c0 = sl.world.X[j].copy()
apart = 0
for k in range(24):                                                   # a lock turned a full turn about the vertical, 15 degrees at a time
    ang = np.radians(15.0 * (k + 1))
    qz = np.array([0.0, 0.0, np.sin(ang / 2), np.cos(ang / 2)])
    q1 = np.array([qz[3] * q0[0] + qz[0] * q0[3] + qz[1] * q0[2] - qz[2] * q0[1], qz[3] * q0[1] - qz[0] * q0[2] + qz[1] * q0[3] + qz[2] * q0[0],
                   qz[3] * q0[2] + qz[0] * q0[1] - qz[1] * q0[0] + qz[2] * q0[3], qz[3] * q0[3] - qz[0] * q0[0] - qz[1] * q0[1] - qz[2] * q0[2]])
    sl.world.move_lock(j, quat=q1)
    sl.step(20)
    apart += sl.world.check()["apart"]
ok(apart == 0 and all(sl.hook_state()), "a locked link turned all the way round about the vertical, in steps: no joint ever comes apart, and all are linked at the end")
ok(float(np.linalg.norm(sl.world.X[j] - c0)) < 0.5, "and it stays where it was while it turns")
ok(abs(abs(float(sl.world.Q[j] @ sl.world.lock_quat[j])) - 1.0) < 1e-3, "the locked link is at the pose the lock asks for")
for ang_axis in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)):                   # and about the other axes
    for k in range(12):
        ang = np.radians(15.0 * (k + 1))
        h = np.array(ang_axis) * np.sin(ang / 2)
        qa = np.array([h[0], h[1], h[2], np.cos(ang / 2)])
        qq = np.array([qa[3] * q0[0] + qa[0] * q0[3] + qa[1] * q0[2] - qa[2] * q0[1], qa[3] * q0[1] - qa[0] * q0[2] + qa[1] * q0[3] + qa[2] * q0[0],
                       qa[3] * q0[2] + qa[0] * q0[1] - qa[1] * q0[0] + qa[2] * q0[3], qa[3] * q0[3] - qa[0] * q0[0] - qa[1] * q0[1] - qa[2] * q0[2]])
        sl.world.move_lock(j, quat=qq)
        sl.step(20)
        apart += sl.world.check()["apart"]
ok(apart == 0 and all(sl.hook_state()), "and about X and Y as well: the neighbours stay hooked")

# two locks, one pulled until the chain is tight: the other can still be moved
pt = project([[-90, 0, 0], [90, 0, 0]], n=14)
st = sm.Session(pt)
st.set_mode("float")
settle(st)
a_, b_ = 2, st.n - 3
st.world.lock(a_)
st.world.lock(b_)
st.step(30)
pa0, pb0 = st.world.X[a_].copy(), st.world.X[b_].copy()
for k in range(1, 40):                                                # pulled a long way out, 10 mm a step
    st.world.move_lock(a_, pos=pa0 + np.array([-10.0 * k, 0.0, 0.0]))
    st.step(6)
ok(st.world.check()["apart"] == 0 and all(st.hook_state()), f"a lock pulled far out of reach: the chain follows as far as it can and no joint comes apart (it went {float(np.linalg.norm(st.world.X[a_] - pa0)):.0f} mm)")
ok(st.world.stats()["limited"] == 1.0 and float(np.linalg.norm(st.world.lock_pos[a_] - st.world.X[a_])) > 100.0, "the pull is limited by the chain, and the lock's target is where it was told (far away)")
ok(st.stop_where_it_is(a_) and float(np.linalg.norm(st.world.lock_pos[a_] - st.world.X[a_])) < 1e-9, "stop_where_it_is leaves the lock where the chain stopped it, so the project never holds a place the chain cannot have")
ok(not st.stop_where_it_is(a_), "and a lock that is where it should be is left alone")
pb1 = st.world.X[b_].copy()
for k in range(1, 11):                                                # the other lock, 3 mm up a step
    st.world.move_lock(b_, pos=pb1 + np.array([0.0, 0.0, 3.0 * k]))
    st.step(8)
moved = float(st.world.X[b_][2] - pb1[2])
ok(moved > 15.0, f"the other lock can still be moved with the chain pulled tight: it went {moved:.1f} mm of the 30 asked")
ok(st.world.check()["apart"] == 0 and all(st.hook_state()), "and nothing comes apart")
st.world.unlock(a_)
st.world.unlock(b_)
ok(not st.world.is_lock.any() and not st.world.kin.any(), "unlocked: the links are free")

# a link grabbed and thrown about
sg = sm.Session(p)
sg.set_mode("run")
settle(sg)
mid = sg.n // 2
sg.dragging = True
sg.world.grab(mid, (0.0, 0.0, 0.0), sg.world.X[mid])
bad = 0
for k in range(60):
    sg.world.grab_to(sg.world.X[mid] * 0 + np.array([60.0 * np.sin(k / 4.0), 30.0 * np.cos(k / 3.0), 40.0 * np.sin(k / 7.0)]))
    sg.step(3)
    bad += sg.world.check()["apart"]
sg.world.release()
sg.dragging = False
ok(bad == 0 and all(sg.hook_state()), "a link grabbed and dragged about hard: no joint comes apart")
settle(sg)
ok(sg.check()["ok"], "and let go, the chain settles again with its checks passing")

# ------------------------------------------------------------------------------------------------------------------------------------ obstacles
pf = project([[-90, 0, 40], [90, 0, 40]], n=18)
pf["contacts"]["floor"] = {"on": True, "z": -10.0}
sn0 = sm.Session(project([[-90, 0, 40], [90, 0, 40]], n=18))
sn0.set_mode("run")
settle(sn0)
ok(float(sn0.world.X[:, 2].min()) < -25.0, f"(a slack chain with no floor hangs down to z = {float(sn0.world.X[:, 2].min()):.1f} mm)")
sf = sm.Session(pf)
sf.set_mode("run")
settle(sf)
zmin = float(sf.world.X[:, 2].min())
ok(zmin > -10.0 - 2.0 and zmin < -10.0 + 12.0, f"a floor at z = -10 holds the chain up (lowest link centre {zmin:.1f} mm)")
ok(sf.check()["penetration"] <= sm.OK_PEN and sf.check()["ok"], f"with no link more than a little way into it ({sf.check()['penetration']:.3f} wire diameters)")
# friction: more friction, less sliding
slide = []
for mu in (0.0, 1.5):
    pm_ = project([[-90, 0, 30], [90, 0, 30]], n=14)
    pm_["pins"] = [{"link": "start", "point": [-90, 0, 30], "axis": None}, {"link": "end", "point": [60, 0, 30], "axis": None}]
    pm_["contacts"]["floor"] = {"on": True, "z": 0.0}
    pm_["contacts"]["friction"] = mu
    sm_ = sm.Session(pm_)
    sm_.set_mode("run")
    settle(sm_)
    slide.append(float(np.ptp(sm_.world.X[:, 1])))
ok(all(v < 40.0 for v in slide), f"(a slack chain on a floor settles with either friction: sideways spread {slide[0]:.1f} and {slide[1]:.1f} mm)")
# the triangles of a body: a box under the chain
V = np.array([[-60, -30, -40], [60, -30, -40], [60, 30, -40], [-60, 30, -40], [-60, -30, -80], [60, -30, -80], [60, 30, -80], [-60, 30, -80]], float)
F = np.array([[0, 1, 2], [0, 2, 3], [4, 6, 5], [4, 7, 6], [0, 4, 5], [0, 5, 1], [1, 5, 6], [1, 6, 2], [2, 6, 7], [2, 7, 3], [3, 7, 4], [3, 4, 0]])
pb = project([[-90, 0, 10], [90, 0, 10]], n=18)
pb["pins"] = [{"link": "start", "point": [-90, 0, 10], "axis": None}, {"link": "end", "point": [90, 0, 10], "axis": None}]
sb = sm.Session(pb)
sb.world.set_mesh(V, F)
sb.set_mode("run")
settle(sb)
mid_z = float(sb.world.X[sb.n // 2][2])
ok(mid_z > -40.0 - 1.0 and mid_z < -40.0 + 14.0, f"a chain slung across a box rests on its top face (the middle link is at z = {mid_z:.1f} mm; the top is at -40)")
ok(sb.check()["penetration"] <= sm.OK_PEN, f"with no link more than a little way into the box ({sb.check()['penetration']:.3f} wire diameters)")
# the same slung chain with no box falls lower
sn = sm.Session(pb)
sn.set_mode("run")
settle(sn)
ok(float(sn.world.X[sn.n // 2][2]) < mid_z - 3.0, "and without the box it hangs lower: the box is what holds it")

# ------------------------------------------------------------------------------------------------------------------------------------ what the project and the checks make of it
pk = project([[-90, 0, 0], [0, 0, -45], [90, 0, 0]], mode="spline")
sk = sm.Session(pk)
sk.world.lock(3)
sk.step(10)
sm_pins = [dict(q) for q in pk["pins"]]
pk["pins"].append({"link": 3, "hold": "lock", "point": [round(float(v), 3) for v in sk.world.X[3] + np.array([0.0, 0.0, 12.0])], "dir": [1.0, 0.0, 0.0], "axis": [0.0, 0.0, 1.0], "centre": None})
sk.sync_holds(pk)
sk.step(120)
ok(sk.world.is_lock[3] and abs(float(sk.world.X[3][2]) - float(pk["pins"][-1]["point"][2])) < 1.0, "a lock in the project is given to the world: the link glides to its place")
pk["pins"][-1]["point"] = [0.0, 0.0, 0.0]
changed = sk.write_back(pk)
ok(changed and np.allclose(pk["pins"][-1]["point"], sk.world.lock_pos[3], atol=1e-3), "write_back gives the pose the physics has for the lock back to the project (a move that was stopped is what stays)")
ok(not sk.write_back(pk), "and a second time nothing changes")
pk["pins"] = sm_pins
sk.sync_holds(pk)
ok(not sk.world.is_lock[3], "a lock that is not in the project any more is let go")
sk.world.lock(5)
sk._temp.add(5)
sk.sync_holds(pk)
ok(sk.world.is_lock[5], "(but a link held for a drag is kept)")
sk._temp.discard(5)
sk.sync_holds(pk)
ok(not sk.world.is_lock[5], "and let go when the drag is over")
# a pin out of reach is found by the checks
pr = project([[-90, 0, 0], [90, 0, 0]], n=14)
pr["pins"] = [{"link": "start", "point": None, "axis": None}, {"link": "end", "point": [400.0, 0.0, 0.0], "axis": None}]
sr = sm.Session(pr)
settle(sr)
cr = sr.check()
ok(not cr["ok"] and cr["pin_miss"] > sm.OK_PIN and any("does not reach" in t_ for t_ in cr["problems"]), f"a pin the chain cannot reach is found ({cr['problems'][:1]})")
ok(cr["apart"] == 0 if "apart" in cr else all(sr.hook_state()), "and the chain is not torn apart by it")
# starting from a locked position
res = s.result()
lk = res["links"]
s5 = sm.Session(p, start=lk)
ok(s5.from_lock and float(np.abs(s5.world.X - s.world.X).max()) < 1.0, f"a chain started from the links of a lock begins there ({float(np.abs(s5.world.X - s.world.X).max()):.2f} mm off after relaxing)")
s5.set_mode("float")
s5.step(60)
ok(float(np.abs(s5.world.X - s.world.X).max()) < 2.0 and s5.check()["ok"], "and stays there in Float")

# ------------------------------------------------------------------------------------------------------------------------------------ the example, and the speed
pe = cc.example_project()
import chain_scenes as scn  # noqa: E402,F401  (the example's input is what the tab loads)
se = sm.Session(pe, cc.load_scene(pe["source"]["asm"]))
ok(se.n == 31, f"the example has {se.n} links")
se.set_mode("run")
t0 = time.time()
settle(se)
dt_ms = (time.time() - t0) * 1000.0 / max(1, se.frames_run)
ok(se.settled and se.check()["ok"] and float(se.world.X[:, 2].min()) < -150.0, f"it hangs between the posts and the checks pass (lowest link at z = {float(se.world.X[:, 2].min()):.0f} mm; {se.frames_run} frames)")
ok(dt_ms < 12.0, f"{dt_ms:.2f} ms a frame for 31 links (the window steps up to 3 frames in 16 ms)")
big = project([[-1500, 0, 0], [1500, 0, 0]], n=100)
sbig = sm.Session(big)
sbig.set_mode("run")
t0 = time.time()
sbig.step(60)
dt_big = (time.time() - t0) * 1000.0 / 60
ok(sbig.n == 100 and dt_big < 40.0, f"{dt_big:.2f} ms a frame for 100 links")

# OPENPARA_NO_NATIVE
import subprocess  # noqa: E402
env = dict(os.environ, OPENPARA_NO_NATIVE="1")
out = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r); import chain_physics as cp; print(cp.available(), cp.error())" % os.path.join(HERE, "addons_src", "chain")],
                     env=env, capture_output=True, text=True, timeout=60).stdout.strip()
ok(out.startswith("False") and "switched off" in out, f"OPENPARA_NO_NATIVE switches the library off with a reason ({out})")

finish()
