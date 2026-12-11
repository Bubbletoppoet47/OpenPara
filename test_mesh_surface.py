"""Scan to surface (dev_addons/mesh/surface.py and the Mesh viewer's "Scan to surface" section), on made-up rooms only.

A box room 6 x 4 x 2.5 m with a pillar in the middle, walked round with a LiDAR that looks every way (tests_support/scan_sim.lidar_cloud: rays that end at the first surface, noise,
the Scan map's own voxel map with the time each cube was last seen).  The room's volume is known (59.375 m3), so the surface can be checked against it, and every vertex
against the true walls.  Nothing here is a real recording: it shows that the maths finds the room it was not told, not how a real L2 will do.

Part 1 (no Qt): files, where the rig was, the surface, rays that must be given up, a point in the air, no times, a path that is wrong.
Part 2 (offscreen Qt): the viewer opens the scan, finds the path next to it, builds the surface in millimetres, undo, a cloud file given to open_file.
"""
import math
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
os.environ.setdefault("OPARA_NO_UPDATE", "1")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "tests_support"), os.path.join(HERE, "dev_addons", "slam"), os.path.join(HERE, "dev_addons", "mesh"), os.path.join(HERE, "shared")]
import faulthandler

faulthandler.dump_traceback_later(500, exit=True)
import numpy as np
import pyvista as pv

import repair as R
import scan_sim as ss
import sl_export as ex
import surface as SF

TMP = tempfile.mkdtemp(prefix="mesh_surface_")
OFF = np.array([0.013, 0.027, 0.021])                      # the walls are not on the edges of the cubes of the map (a real wall is not)
ROOM = (tuple(OFF), tuple(OFF + [6.0, 4.0, 2.5]))
PILLAR = (tuple(OFF + [2.75, 1.75, 0.0]), tuple(OFF + [3.25, 2.25, 2.5]))
TRUE_VOLUME = 6 * 4 * 2.5 - 0.5 * 0.5 * 2.5
checks = 0


def check(cond, msg=""):
    global checks
    checks += 1
    assert cond, msg


def walk(t):
    t = np.asarray(t, float)
    ph = 2 * math.pi * t / 30.0
    p = np.stack([3.0 + 1.3 * np.cos(ph), 2.0 + 1.3 * np.sin(ph), 1.2 + 0.2 * np.sin(2 * ph)], axis=1) + OFF
    return np.repeat(np.eye(3)[None], len(t), 0), p


def true_dist(X):
    """Distance of points to the nearest true surface of the room (walls inside, pillar outside)."""
    lo, hi = np.array(ROOM[0]), np.array(ROOM[1])
    dr = np.abs(np.minimum(X - lo, hi - X).min(1))
    plo, phi = np.array(PILLAR[0]), np.array(PILLAR[1])
    out = np.linalg.norm(np.maximum(np.maximum(plo - X, X - phi), 0), axis=1)
    inside = ((X > plo) & (X < phi)).all(1)
    dp = np.where(inside, np.minimum(X - plo, phi - X).min(1), out)
    return np.minimum(dr, dp)


def closed_volume(mesh):
    """Fill what holes there are (the viewer's Repair does) and say the volume of the closed result, or None."""
    m = R.to_mesh(*R.arrays(mesh))
    fixed, _rep = R.repair(m)
    d = R.diagnose(fixed)
    return d.get("volume"), d


rng = np.random.default_rng(4)
pts, seen, pt, pp = ss.lidar_cloud(ROOM, [PILLAR], walk, 30.0, per_second=40000, voxel=0.05, noise=0.004, rng=np.random.default_rng(11))
check(len(pts) > 30000 and np.isfinite(seen).all() and len(pt) > 100, "the made-up scan has points, each with the time it was seen")

# ------------------------------------------------------------------------------------------------------------------------------ files
f_ply = os.path.join(TMP, "room.ply")
ex.write_ply(f_ply, pts, np.full(len(pts), 100, np.uint8), None, seen)
cl = SF.read_cloud(f_ply)
check(cl.points.shape == pts.shape and np.abs(cl.points - pts).max() < 1e-3 and np.array_equal(cl.time, seen) and cl.intensity is not None, "a .ply from the Scan map reads back, times included")
ex.write_ply(os.path.join(TMP, "notime.ply"), pts, None, None, None)
check(SF.read_cloud(os.path.join(TMP, "notime.ply")).time is None, "a .ply without times says so")
np.savetxt(os.path.join(TMP, "room.xyz"), np.c_[pts[:500], np.zeros(500)], fmt="%.4f")
check(SF.read_cloud(os.path.join(TMP, "room.xyz")).points.shape == (500, 3), "a .xyz text file is read")
open(os.path.join(TMP, "asc.ply"), "w").write("ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\nend_header\n0 0 0\n1 2 3\n4 5 6\n")
check(np.allclose(SF.read_cloud(os.path.join(TMP, "asc.ply")).points, [[0, 0, 0], [1, 2, 3], [4, 5, 6]]), "a text .ply is read")
for bad, what in ((b"not a ply", "not a ply"), (b"ply\nformat binary_little_endian 1.0\nelement vertex 10\nproperty float x\nproperty float y\nproperty float z\nend_header\n" + b"\0" * 12, "short")):
    open(os.path.join(TMP, "bad.ply"), "wb").write(bad)
    try:
        SF.read_cloud(os.path.join(TMP, "bad.ply"))
        check(False, what)
    except SF.SurfaceError:
        check(True)
try:
    SF.read_cloud(os.path.join(TMP, "x.stl"))
    check(False)
except SF.SurfaceError:
    check(True, "an STL is not a cloud")

check(SF.is_cloud(f_ply) and SF.is_cloud(os.path.join(TMP, "room.xyz")), "points without faces are a cloud")
pv.Sphere().save(os.path.join(TMP, "ball.ply"))
check(not SF.is_cloud(os.path.join(TMP, "ball.ply")) and not SF.is_cloud(os.path.join(TMP, "x.stl")), "a mesh .ply and an STL are not a cloud")

f_path = os.path.join(TMP, "room_path.csv")
Tp = np.repeat(np.eye(4)[None], len(pt), 0)
Tp[:, :3, 3] = pp
ex.write_path(f_path, pt, Tp, None)
t_back, p_back = SF.read_path(f_path)
check(np.allclose(t_back, pt, atol=1e-3) and np.allclose(p_back, pp, atol=1e-3), "the path the Scan map writes is read back")
check(SF.find_path_file(f_ply) == f_path, "the path file next to the cloud is found by its name")
os.rename(f_path, os.path.join(TMP, "something.csv"))
check(SF.find_path_file(f_ply) == os.path.join(TMP, "something.csv"), "the one csv in the folder that looks like a path is found")
open(os.path.join(TMP, "table.csv"), "w").write("a,b\n1,2\n")
check(SF.find_path_file(f_ply) == os.path.join(TMP, "something.csv"), "a csv that is not a path does not count")
shutil.copy(os.path.join(TMP, "something.csv"), os.path.join(TMP, "other.csv"))
check(SF.find_path_file(f_ply) is None, "two csv files that could be the path: none is guessed")
os.remove(os.path.join(TMP, "other.csv"))
os.rename(os.path.join(TMP, "something.csv"), f_path)
open(os.path.join(TMP, "short.csv"), "w").write("# t x y z\n0 1 2 3\n")
try:
    SF.read_path(os.path.join(TMP, "short.csv"))
    check(False)
except SF.SurfaceError:
    check(True, "one place is not a path")

# ------------------------------------------------------------------------------------------------------------------------------ where the rig was
t_line = np.linspace(0.0, 10.0, 11)
p_line = np.c_[t_line, np.zeros(11), np.zeros(11)]
O, none = SF.origins_for(np.zeros((3, 3)) + [5, 1, 0], np.array([2.0, np.nan, 20.0]), t_line, p_line)
check(np.allclose(O[0], [2, 0, 0]) and np.allclose(O[2], [10, 0, 0]) and none == 1, "a point's time is looked up on the path (and held at the ends)")
check(np.allclose(O[1], [5, 0, 0]), "a point without a time gets the nearest place of the path")
check(0.03 <= SF.suggest_voxel(pts) <= 0.08, "the suggested cube is about the cube of the map")

# ------------------------------------------------------------------------------------------------------------------------------ the surface
O, _n = SF.origins_for(pts, seen, pt, pp)
calls = []
res = SF.build_surface(pts, O, 0.05, progress=lambda s, f: calls.append((s, f)))
check(res.mesh.n_cells > 30000 and res.mesh.is_all_triangles and abs(res.voxel - 0.05) < 1e-12 and res.rays > 30000, res.summary())
check(calls and all(f is None or 0 <= f <= 1 for _s, f in calls) and [f for _s, f in calls if f is not None] == sorted(f for _s, f in calls if f is not None), "progress goes forward")
V = np.asarray(res.mesh.points)
td = true_dist(V)
print("5 cm: vertices %.1f mm median, %.1f mm at 95%%, worst %.0f mm; %s" % (np.median(td) * 1000, np.percentile(td, 95) * 1000, td.max() * 1000, res.summary()[:100]))
check(np.median(td) < 0.01 and np.mean(td < 0.03) > 0.88, "the surface lies on the walls and the pillar: median %.4f, within 3 cm: %.3f" % (np.median(td), np.mean(td < 0.03)))
check(td.max() < 0.2, "only corners are rounded off, by less than 4 cubes: %.3f" % td.max())
vol, d = closed_volume(res.mesh)
check(vol is not None and d["closed"] and abs(vol - TRUE_VOLUME) / TRUE_VOLUME < 0.01, f"the room's volume is {vol}, true {TRUE_VOLUME}")
# the triangles face the empty space
T = res.mesh.faces.reshape(-1, 4)[:, 1:]
a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
nrm = np.cross(b - a, c - a)
nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
cen = (a + b + c) / 3
probe = cen + 0.03 * nrm
lo_, hi_ = np.array(ROOM[0]), np.array(ROOM[1])
in_air = ((probe > lo_) & (probe < hi_)).all(1) & ~((probe > np.array(PILLAR[0])) & (probe < np.array(PILLAR[1]))).all(1)
check(np.mean(in_air) > 0.97, "the triangles face the empty space: %.3f" % np.mean(in_air))

# a coarser cube is still right, and a cube too large for the memory is made larger and says so
r10 = SF.build_surface(pts, O, 0.10)
v10, d10 = closed_volume(r10.mesh)
check(v10 is not None and abs(v10 - TRUE_VOLUME) / TRUE_VOLUME < 0.015, f"10 cm: {v10}")
small = SF.build_surface(pts, O, 0.05, max_cells=400000)
check(small.voxel > 0.05 and any("cube was made" in n for n in small.notes) and small.mesh.n_cells > 1000, small.notes)
few = SF.build_surface(pts, O, 0.05, max_rays=20000)
check(few.rays <= 20000 and any("every" in n for n in few.notes) and few.mesh.n_cells > 1000, few.notes)
whole = SF.build_surface(pts, O, 0.05, keep_near=None)
check(whole.mesh.n_cells >= res.mesh.n_cells, "keeping the edge of the empty space gives at least as many triangles")

# no times: each point is seen from the nearest place of the path
r_nt = SF.build_surface(pts, SF.origins_for(pts, None, pt, pp)[0], 0.05)
td2 = true_dist(np.asarray(r_nt.mesh.points))
check(np.median(td2) < 0.01 and np.mean(td2 < 0.03) > 0.88, "without times: %.4f %.3f" % (np.median(td2), np.mean(td2 < 0.03)))

# every ray from the same wrong place: the rays that run through a wall are given up, the walls stay
r_one = SF.build_surface(pts, np.tile([0.5, 0.5, 1.0], (len(pts), 1)), 0.05)
td3 = true_dist(np.asarray(r_one.mesh.points))
check(r_one.blocked > 0.1 * r_one.rays and np.median(td3) < 0.012, "a wrong origin does not carve the walls away: blocked %d of %d, median %.4f" % (r_one.blocked, r_one.rays, np.median(td3)))

# lone points in the air (dust, a person passing) do not make surfaces of their own
air = np.column_stack([rng.uniform(0.8, 5.2, 60), rng.uniform(0.8, 3.2, 60), rng.uniform(0.5, 2.0, 60)])
air = air[~((air > np.array(PILLAR[0]) - 0.3) & (air < np.array(PILLAR[1]) + 0.3)).all(1)]
ptsf = np.vstack([pts, air])
r_air = SF.build_surface(ptsf, SF.origins_for(ptsf, np.concatenate([seen, np.full(len(air), 15.0)]), pt, pp)[0], 0.05)
tdf = true_dist(np.asarray(r_air.mesh.points))
extra = int((tdf > 0.10).sum()) - int((td > 0.10).sum())
print("lone points: %d in the air, %d vertices more than 10 cm from the walls than without them (of %d)" % (len(air), extra, len(tdf)))
check(extra < 0.005 * len(tdf), "lone points: %d more vertices far from the walls (of %d)" % (extra, len(tdf)))

# what the person can fix is said in words
for args, what in (((pts[:50], O[:50], 0.05), "too few"), ((pts, O[:10], 0.05), "one place per point"), ((pts, O, 0.0), "cube")):
    try:
        SF.build_surface(*args)
        check(False, what)
    except SF.SurfaceError as e:
        check(len(str(e)) > 10, what)
try:                                                    # the points are where the rig is: no ray is longer than a cube
    SF.build_surface(pts, pts, 0.05)
    check(False)
except SF.SurfaceError as e:
    check("path file" in str(e), e)


def stop(text, frac=None):
    if frac is not None and frac > 0.3:
        raise SF.Cancelled()


try:
    SF.build_surface(pts, O, 0.05, progress=stop)
    check(False)
except SF.Cancelled:
    check(True, "cancel stops the work")

# a small object seen from outside: a ball of 0.5 m radius on a floor, the rig walking round it (the free space is outside, the surface is its skin)
def ball_walk(t):
    t = np.asarray(t, float)
    a = 2 * math.pi * t / 20.0
    return np.repeat(np.eye(3)[None], len(t), 0), np.c_[3.0 + 1.6 * np.cos(a), 2.0 + 1.6 * np.sin(a), 1.0 + 0.0 * a]


# the made-up world has no ball in it, so the hits are worked out here: ray against sphere, or the room
nr = 400000
tt_ = np.sort(rng.random(nr) * 20.0)
_Rm, po = ball_walk(tt_)
dd = rng.normal(size=(nr, 3))
dd /= np.linalg.norm(dd, axis=1, keepdims=True)
dist = ss.cast_room(po, dd, ROOM)
oc = po - np.array([3.0, 2.0, 0.5])
bq = np.einsum("ij,ij->i", oc, dd)
disc = bq ** 2 - (np.einsum("ij,ij->i", oc, oc) - 0.25)
t_ball = np.where(disc > 0, -bq - np.sqrt(np.maximum(disc, 0)), np.inf)
hit_ball = (t_ball > 0) & (t_ball < dist)
dist = np.where(hit_ball, t_ball, dist)
hits = po + dd * (dist + rng.normal(0, 0.004, nr))[:, None]
vm = ss.sc.VoxelMap(0.03)
for i0 in range(0, nr, 40000):
    vm.add(hits[i0:i0 + 40000], np.full(len(hits[i0:i0 + 40000]), 100), float(tt_[i0:i0 + 40000].mean()))
bp, bs = vm.points().astype(float), vm.seen()
tp = np.linspace(0, 20, 81)
r_ball = SF.build_surface(bp, SF.origins_for(bp, bs, tp, ball_walk(tp)[1])[0], 0.03, keep_near=2.0)
# the skin of the ball: the vertices that are within 1 m of its centre
Vb = np.asarray(r_ball.mesh.points)
near_ball = (np.linalg.norm(Vb - [3.0, 2.0, 0.5], axis=1) < 0.62) & (Vb[:, 2] > 0.25)                    # the skin of the ball, not the floor round its foot
rad = np.linalg.norm(Vb[near_ball] - [3.0, 2.0, 0.5], axis=1)
print("ball: %d vertices, median radius %.1f mm (true 500), 95%% within %.1f mm" % (near_ball.sum(), np.median(rad) * 1000, np.percentile(np.abs(rad - 0.5), 95) * 1000))
check(near_ball.sum() > 500 and abs(np.median(rad) - 0.5) < 0.01 and np.percentile(np.abs(rad - 0.5), 95) < 0.05,
      "the ball's skin lies at 0.5 m: median %.4f" % (np.median(rad) if len(rad) else -1))

# ------------------------------------------------------------------------------------------------------------------------------ part 2: the viewer
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication([])
import pyvistaqt

pv.plotting.plotter.BasePlotter.render = lambda self, *a, **k: None                    # offscreen there is no real graphics card behind the 3D view
pyvistaqt.rwi.QVTKRenderWindowInteractor.paintEvent = lambda self, ev: None
BOXES = []
for nme in ("information", "warning", "critical"):
    setattr(QMessageBox, nme, staticmethod(lambda *a, **k: BOXES.append(a[2] if len(a) > 2 else "")))
import viewer as VW

w = VW.Viewer(quiet=True, threaded=False)
check(w.scan is None and not w.scan_view and w.sections[1].title == "Scan to surface", [s.title for s in w.sections])
check(w.sections[0].title == "Mesh" and [s.number for s in w.sections] == list(range(1, len(w.sections) + 1)), "the sections stay numbered")
n_before = w.mesh.n_cells
w.build_btn.click()
check(w.last_error and "Open a scan" in w.last_error, w.last_error)

folder = os.path.join(TMP, "walk")
os.makedirs(folder)
ex.write_ply(os.path.join(folder, "scan.ply"), pts, np.full(len(pts), 100, np.uint8), None, seen)
w.open_file(os.path.join(folder, "scan.ply"))                                         # a cloud given to the ordinary Open goes to Scan to surface
check(w.scan is not None and w.scan["name"] == "scan.ply" and len(w.scan["points"]) == len(pts) and w.scan_view and "scan" in w.actors and w.mesh.n_cells == n_before,
      "the scan is open, its points are drawn, the mesh is as it was")
check(w.scan["path_t"] is None and "No path" in w.scan_note.text(), w.scan_note.text())
w.build_btn.click()
check("path of the rig" in w.last_error, w.last_error)
ex.write_path(os.path.join(folder, "scan_path.csv"), pt, Tp, None)
w.open_scan(os.path.join(folder, "scan.ply"))
check(w.scan["path_t"] is not None and "scan_path.csv" in w.scan_note.text() and abs(w.vox.internal() - 50.0) < 26, (w.scan_note.text(), w.vox.internal()))
check(not w.scan_note.text().count("outside"), "the times fit the path")
w.set_scan_path(os.path.join(folder, "scan_path.csv"))
check(w.scan["path_file"].endswith("scan_path.csv"))
w.vox.set_internal(50.0)
w.build_btn.click()
check(not w.last_error, w.last_error)
check(w.mesh is not None and w.mesh.n_cells > 30000 and not w.scan_view and "triangles from" in w.scan_note.text() and not w.cb_points.isChecked(), w.scan_note.text())
mm = np.asarray(w.mesh.points)
check(mm.max() > 5000 and mm.max() < 7000 and mm.min() > -500, "the surface is in millimetres: the room is 6000 long (%.0f)" % mm.max())
check(len(w.undo) >= 1 and w.undo[-1].n_cells == n_before, "Undo goes back to the mesh from before")
check(w.diagnosis is not None and w.diagnosis["triangles"] == w.mesh.n_cells, "the diagnosis is of the new surface")
w.cb_points.setChecked(True)
check("scan" in w.actors, "the points can be drawn over the surface")
w.cb_points.setChecked(False)
check("scan" not in w.actors)
w.do_undo()
check(w.mesh.n_cells == n_before, "Undo")
# a wrong path (times far away from the points') is said
bad_t = pt + 1000.0
Tb = Tp.copy()
ex.write_path(os.path.join(folder, "late.csv"), bad_t, Tb, None)
w.set_scan_path(os.path.join(folder, "late.csv"))
check("may not belong" in w.scan_note.text(), w.scan_note.text())
# a mesh .ply still opens as a mesh
w.open_file(os.path.join(TMP, "ball.ply"))
check(w.mesh.n_cells > 100 and w.scan is not None, "a mesh file opens as a mesh, the scan stays open")
w.close()

shutil.rmtree(TMP, ignore_errors=True)
shutil.rmtree(UD, ignore_errors=True)
print("OK scan to surface (%d checks)" % checks)
