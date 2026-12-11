"""The outlines of the 3D views, found in a hidden picture of the model (planning/design/viewport, VW-10): the face-number picture, the detector, the
B-rep pairs, and the layer a window owns.   python test_outlines.py"""
import faulthandler
faulthandler.dump_traceback_later(250, exit=True)
import os
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pyvista as pv
from build123d import Box, Cylinder, Pos, Torus, fillet

import outlines as O
import settings

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def mesh_of(solid, tol=0.05):
    """(PolyData, face number per cell, faces) of a build123d solid: every face meshed on its own, as the part window does."""
    verts, cells, fid, off, faces = [], [], [], 0, solid.faces()
    for i, f in enumerate(faces):
        v, t = f.tessellate(tol, 0.2)
        v = np.array([[p.X, p.Y, p.Z] for p in v])
        t = np.array(t, dtype=np.int64)
        verts.append(v)
        cells.append(np.hstack([np.full((len(t), 1), 3), t + off]).ravel())
        fid += [i] * len(t)
        off += len(v)
    return pv.PolyData(np.vstack(verts), np.concatenate(cells)), np.array(fid), faces


def camera_of(mesh, w, h, parallel=False, elev=(1, -1.2, 0.9), dist=2.6):
    pl = pv.Plotter(off_screen=True, window_size=(w, h))
    pl.add_mesh(mesh)
    pl.camera_position = [tuple(np.array(mesh.center) + np.array(elev) / np.linalg.norm(elev) * mesh.length * dist), mesh.center, (0, 0, 1)]
    pl.camera.parallel_projection = parallel
    if parallel:
        pl.camera.parallel_scale = mesh.length * 0.6
    return pl, pl.renderer.GetActiveCamera()


# ------------------------------------------------------------------------------------------------------------ face number <-> colour
ids = np.array([0, 1, 255, 256, 70000, 16000000])
ok(np.array_equal(O.decode_ids(np.concatenate([O.encode_ids(ids), np.full((len(ids), 1), 255, np.uint8)], axis=1).reshape(1, -1, 4)).ravel(), ids),
   "a face number survives being a colour (up to 16 million faces)")
ok(int(O.decode_ids(np.zeros((1, 1, 4), np.uint8))[0, 0]) == -1, "black = no face here")
ok(O.encode_ids([0]).tolist() == [[1, 0, 0]], "face 0 is not black (black is 'nothing')")

# ------------------------------------------------------------------------------------------------------------ B-rep pairs
box = Box(20, 20, 20)
keys, sharp = O.face_pairs(box.faces())
ok(len(keys) == 12 and sharp.all(), "a box: 12 pairs of faces, all sharp (%d, %d sharp)" % (len(keys), int(sharp.sum())))
ok(np.all(np.diff(keys) > 0), "the keys are sorted (so they can be searched)")
lo, hi = keys >> O.KEY_SHIFT, keys & ((1 << O.KEY_SHIFT) - 1)
ok(np.all(lo < hi), "every key is low < high")
k2, s2 = O.face_pairs(box.faces(), base=100)
ok(np.array_equal(k2 >> O.KEY_SHIFT, lo + 100), "base shifts the face numbers (an assembly gives every part its own range)")
mk, ms = O.merge_pairs([(keys, sharp), (k2, s2), None, (np.zeros(0, np.int64), np.zeros(0, bool))])
ok(len(mk) == 24 and np.all(np.diff(mk) > 0), "merge_pairs joins the parts into one sorted table")

rounded = fillet(Box(30, 30, 30).edges().filter_by(lambda e: abs(e.center().Z) > 14 and abs(e.center().X) > 14), radius=4)
rk, rs = O.face_pairs(rounded.faces())
ok(int((~rs).sum()) >= 2 and int(rs.sum()) >= 6, "a rounded box: the fillet meets its neighbours smoothly (%d tangent, %d sharp pairs)" % (int((~rs).sum()), int(rs.sum())))
cyl = Cylinder(10, 30)
ck, cs = O.face_pairs(cyl.faces())
ok(len(ck) == 2 and cs.all(), "a cylinder: the seam is not a pair, the two rims are sharp (%d pairs)" % len(ck))
none_k, none_s = O.face_pairs([])
ok(len(none_k) == 0 and len(none_s) == 0, "no faces, no pairs")

# ------------------------------------------------------------------------------------------------------------ the detector on a drawn picture
H, W = 120, 160
F = np.zeros((H, W), np.int32)
F[:, 80:] = 1
zb = np.full((H, W), 0.5, np.float32)
clip = (1.0, 100.0)
cov = O.edge_coverage(F, zb, clip, 30.0, (H, W), 1.0, None, None, width_px=1.0)
col = cov.sum(axis=0)
ok(cov.shape == (H, W) and cov.dtype == np.float32, "coverage has the size of the window")
ok(int(np.argmax(col)) in (79, 80) and col.max() > 0.5 * H, "two faces side by side: a vertical line at the border (peak at x=%d)" % int(np.argmax(col)))
ok(col[:70].sum() == 0 and col[90:].sum() == 0 and cov.max() <= 1.0, "and nothing away from it, never more than 1")
tk = np.array([(0 << O.KEY_SHIFT) | 1], np.int64)
cov_t = O.edge_coverage(F, zb, clip, 30.0, (H, W), 1.0, tk, np.array([False]), width_px=1.0)
cov_s = O.edge_coverage(F, zb, clip, 30.0, (H, W), 1.0, tk, np.array([True]), width_px=1.0)
ok(0.2 * cov_s.sum() < cov_t.sum() < 0.8 * cov_s.sum(), "a tangent edge is drawn lighter than a sharp one (%.0f vs %.0f)" % (cov_t.sum(), cov_s.sum()))
F2 = np.full((H, W), -1, np.int32)
F2[30:90, 40:120] = 0
cov_bg = O.edge_coverage(F2, np.where(F2 >= 0, 0.5, 1.0).astype(np.float32), clip, 30.0, (H, W), 1.0, None, None, width_px=1.0)
ys, xs = np.nonzero(cov_bg > 0.1)
ok(len(ys) > 200 and ys.min() >= 28 and ys.max() <= 91 and xs.min() >= 38 and xs.max() <= 121, "a silhouette against the empty background is outlined around the shape")
ok(cov_bg[40:80, 50:110].max() < 0.05, "and not inside it")
# one face in front of another (same face number is not enough to hide a depth step): a depth jump is a line
F3 = np.zeros((H, W), np.int32)
zb3 = np.full((H, W), 0.9, np.float32)
zb3[:, 80:] = 0.5
cov_j = O.edge_coverage(F3, zb3, clip, 30.0, (H, W), 1.0, None, None, width_px=1.0)
ok(cov_j.sum(axis=0).max() > 0.5 * H, "a step in depth is an outline even when the face number does not change")
# a gentle slope is not a step
zb4 = np.tile(np.linspace(0.5, 0.52, W, dtype=np.float32), (H, 1))
cov_g = O.edge_coverage(F3, zb4, clip, 30.0, (H, W), 1.0, None, None, width_px=1.0)
ok(cov_g.max() < 0.05, "a smooth slope of depth is not an outline")
# a hi-res picture: scale 2 gives the same line at the window's resolution
Fh = np.repeat(np.repeat(F, 2, axis=0), 2, axis=1)
zbh = np.repeat(np.repeat(zb, 2, axis=0), 2, axis=1)
cov_h = O.edge_coverage(Fh, zbh, clip, 30.0, (H, W), 2.0, None, None, width_px=1.0)
ok(abs(cov_h.sum() - cov.sum()) < 0.2 * cov.sum(), "the picture drawn at 2x gives about the same ink as at 1x (%.0f vs %.0f)" % (cov_h.sum(), cov.sum()))
rgba = O.overlay_rgba(cov)
ok(rgba.shape == (H, W, 4) and rgba.dtype == np.uint8 and rgba[..., 3].max() > 100 and tuple(rgba[0, 0, :3]) == O.LINE_RGB, "the overlay is the line colour with the coverage as alpha")
ok(O.hi_scale(640, 480) == 2.0 and 1.0 <= O.hi_scale(3840, 2160) < 2.0 and O.hi_scale(8000, 6000) == 1.0, "the hidden picture is drawn larger than the window where that is cheap")

# ------------------------------------------------------------------------------------------------------------ the hidden picture of a real model
solid = Box(70, 50, 30) - Pos(0, 0, -12) * Box(40, 30, 25) + Pos(60, 0, 0) * Cylinder(10, 40)
mesh, fid, faces = mesh_of(solid)
pk, ps = O.face_pairs(faces)
pic = O.IdPicture()
pic.set_scene([(mesh, fid, None)])
plw, cam = camera_of(mesh, 640, 480)
F, zb, clip = pic.capture(cam, 640, 480)
seen = np.unique(F[F >= 0])
ok(F.shape == (480, 640) and zb.shape == (480, 640) and F.dtype == np.int32, "the picture and the depth have the size asked for")
ok(len(seen) >= 3 and (F < 0).mean() > 0.2, "the faces of the model are in the picture (%d seen), and the background is empty" % len(seen))
ok(0.0 < clip[0] < clip[1], "the clipping range comes back (%.1f ... %.1f)" % clip)
ok(set(seen.tolist()) <= set(range(len(faces))), "every number in it is a face of the model")
t = time.perf_counter()
cov = O.edge_coverage(F, zb, clip, cam.GetViewAngle(), (480, 640), 1.0, pk, ps, width_px=0.75)
dt = (time.perf_counter() - t) * 1000
ok(cov.max() > 0.5 and 300 < (cov > 0.1).sum() < 20000, "the outline of the model: %d pixels carry a line" % int((cov > 0.1).sum()))
ok(dt < 1500, "the detector takes %.0f ms at 640x480 (loose bound: 1500 ms)" % dt)
# the same model moved by a matrix (an assembly places its parts so)
pic.set_scene([(mesh, fid, np.array([[1, 0, 0, 200], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], float))])
F_moved, _, _ = pic.capture(cam, 640, 480)
ok((F_moved >= 0).sum() < (F >= 0).sum(), "a part placed with a matrix is drawn where the matrix puts it (here: out of the view)")
pic.set_scene([(mesh, fid, None)])

# ------------------------------------------------------------------------------------------------------------ hidden lines stay hidden at any distance
roofed = Box(40, 40, 10) - Pos(0, 0, -1.0) * Box(30, 30, 6)        # a pocket under a 2 mm roof: its walls are behind the top face
rm, rf, rfaces = mesh_of(roofed)
rk2, rs2 = O.face_pairs(rfaces)
rpic = O.IdPicture()
rpic.set_scene([(rm, rf, None)])
leaks = []
for far in (2.6, 8.0, 25.0):
    plr, cr = camera_of(rm, 600, 450, dist=far, elev=(0.3, -1.0, 1.4))
    Fr, zr, clr = rpic.capture(cr, 1200, 900)
    # the pocket's faces are those that are not the roof, the floor of the box or its outer walls: find them as the faces the roof hides - none may show
    top = int(np.bincount(Fr[Fr >= 0]).argmax())
    cov_r = O.edge_coverage(Fr, zr, clr, cr.GetViewAngle(), (450, 600), 2.0, rk2, rs2, width_px=0.75)
    visible = set(np.unique(Fr[Fr >= 0]).tolist())
    # the inner faces of the pocket have their centres inside the box: any of them in the picture is a leak
    inner = [i for i, f in enumerate(rfaces) if abs(f.center().X) < 16 and abs(f.center().Y) < 16 and i != top and abs(f.center().Z) < 4.9 and f.area < 1700 and f.area > 100 and abs(f.center().Z + 1.0) < 3.1]
    leaks.append((far, len(visible & set(inner)), int((cov_r > 0.1).sum())))
    n_inner = len(inner)
ok(all(n == 0 for _, n, _ in leaks), "no face of the pocket shows through the roof at distances 2.6 / 8 / 25 (leaks: %s)" % ", ".join(str(n) for _, n, _ in leaks))
ok(n_inner >= 4, "the pocket has its own faces to look for (%d of them)" % n_inner)
ok(all(px > 0 for _, _, px in leaks), "and there are still lines at every distance (%s px)" % ", ".join(str(px) for _, _, px in leaks))
rpic.close()

# ------------------------------------------------------------------------------------------------------------ a face in front of itself (a torus)
tor = Torus(30, 8)
tm, tf, tfaces = mesh_of(tor)
tk2, ts2 = O.face_pairs(tfaces)
tpic = O.IdPicture()
tpic.set_scene([(tm, tf, None)])
plt, ct = camera_of(tm, 600, 450, elev=(0.2, -1.0, 0.45), dist=2.2)
Ft, zt, clt = tpic.capture(ct, 1200, 900)
cov_on = O.edge_coverage(Ft, zt, clt, ct.GetViewAngle(), (450, 600), 2.0, tk2, ts2, width_px=0.75, self_occlusion=True)
cov_off = O.edge_coverage(Ft, zt, clt, ct.GetViewAngle(), (450, 600), 2.0, tk2, ts2, width_px=0.75, self_occlusion=False)
ok(cov_on.sum() > cov_off.sum() * 1.02, "a torus: where the near side of the ring passes in front of the far side the step in depth is outlined (%.0f vs %.0f)" % (cov_on.sum(), cov_off.sum()))
tpic.close()

# ------------------------------------------------------------------------------------------------------------ the layer a window owns
pl = pv.Plotter(off_screen=True, window_size=(640, 480))
actor = pl.add_mesh(mesh, color="#aaaaaa")
motion = pl.add_mesh(pv.PolyData(np.array([[0, 0, 0], [10, 0, 0]], float), lines=np.array([2, 0, 1])), color="black")
pl.camera_position = "iso"
pl.reset_camera()
layer = O.OutlineLayer(pl, qt=False)
ok(layer.active and layer.overlay is not None, "the layer is on for a window with VTK")
layer.set_scene([(mesh, fid, None)], (pk, ps), [motion])
ok(motion.GetVisibility() and not layer.overlay.shown, "before the first picture the old lines show")
t = time.perf_counter()
okr = layer.refresh(wait=True)
t_layer = (time.perf_counter() - t) * 1000
ok(okr and layer.overlay.shown and layer.sig is not None, "refresh(wait=True): the picture is there and shown (%.0f ms in all)" % t_layer)
ok(not motion.GetVisibility(), "and the old line actor is hidden")
ok(set(layer.stats) >= {"picture_ms", "detect_ms", "show_ms", "size", "scale"} and layer.stats["size"] == (640, 480), "the timings are in .stats %s" % layer.stats)
ok(layer.last is not None and layer.last[0].shape[0] >= 480, "the face numbers and depth of the picture stay for picking (.last)")
img1 = pl.screenshot(return_img=True).astype(int)
layer.overlay.show(False)
pl.render()
img0 = pl.screenshot(return_img=True).astype(int)
layer.overlay.show(True)
pl.render()
ok(np.abs(img1 - img0).sum(axis=-1).astype(bool).sum() > 500, "the window shows the outlines over the model (%d pixels differ)" % int(np.abs(img1 - img0).sum(axis=-1).astype(bool).sum()))
# the view moves: the very next frame shows the old lines again
pl.camera.azimuth = 15
pl.render()
ok(not layer.overlay.shown and motion.GetVisibility() and layer.sig is None, "the view moved: the picture is hidden at once and the old lines are back")
ok(layer.refresh(wait=True) and layer.overlay.shown and not motion.GetVisibility(), "when it is still the picture comes again, from the new view")
# a window resize makes the picture stale too
pl.ren_win.SetSize(500, 400)
pl.render()
ok(not layer.overlay.shown, "a new window size hides the picture")
ok(layer.refresh(wait=True) and layer.stats["size"] == (500, 400), "and the next one has the new size %s" % (layer.stats["size"],))
# a new scene
layer.clear()
ok(not layer.overlay.shown and layer.last is None and layer.sig is None, "clear(): nothing to show")
ok(layer.refresh(wait=True) is False, "and no picture is made without a model")
layer.set_scene([(mesh, fid, None)], (pk, ps), [motion])
ok(layer.refresh(wait=True) and layer.overlay.shown, "a model given again is outlined again")
# the line thickness setting reaches the picture
settings.set_many({"line_px": 3.0})
layer.refresh(wait=True)
thick = layer.overlay.img.GetPointData().GetScalars()
from vtkmodules.util.numpy_support import vtk_to_numpy
ink3 = int(vtk_to_numpy(thick)[:, 3].astype(np.int64).sum())
settings.set_many({"line_px": 1.0})
layer.refresh(wait=True)
ink1 = int(vtk_to_numpy(layer.overlay.img.GetPointData().GetScalars())[:, 3].astype(np.int64).sum())
ok(ink3 > 1.5 * ink1, "Outline thickness 3 draws more ink than 1 (%d vs %d)" % (ink3, ink1))
settings.reset()
# a failure switches the layer off and leaves the old lines
real = layer.picture.capture


def boom(*a, **k):
    raise RuntimeError("no graphics")


layer.picture.capture = boom
layer.refresh(wait=True)
ok(not layer.active and layer.error and motion.GetVisibility() and not layer.overlay.shown, "if the picture cannot be made the layer switches itself off and the old lines stay (%s)" % layer.error)
layer.picture.capture = real
layer.close()
ok(True, "close() runs")
os.environ["OPARA_OUTLINES"] = "0"
pl2 = pv.Plotter(off_screen=True, window_size=(300, 200))
off = O.OutlineLayer(pl2, qt=False)
ok(not off.active, "OPARA_OUTLINES=0 keeps the layer off")
off.set_scene([(mesh, fid, None)], (pk, ps), [])
ok(off.refresh(wait=True) is False, "and it makes no picture")
del os.environ["OPARA_OUTLINES"]

# ------------------------------------------------------------------------------------------------------------ a window that repaints while nothing moves
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
plq = pv.Plotter(off_screen=True, window_size=(320, 240))
plq.add_mesh(mesh, color="#aaaaaa")
plq.camera_position = "iso"
plq.reset_camera()
layq = O.OutlineLayer(plq, qt=True)
layq.set_scene([(mesh, fid, None)], (pk, ps), [])
t0 = time.perf_counter()
n_frames = 0
while time.perf_counter() - t0 < 0.7:                 # a label over the view repaints it every 30 ms: not a move, the picture must still come
    plq.ren_win.Render()
    n_frames += 1
    app.processEvents()
    time.sleep(0.03)
t0 = time.perf_counter()
while time.perf_counter() - t0 < 3.0 and not layq.overlay.shown:
    app.processEvents()
    time.sleep(0.02)
ok(layq.overlay.shown and layq.sig is not None, "frames of an unchanged view (%d of them) do not keep the picture from coming" % n_frames)
plq.ren_win.Render()
ok(layq.overlay.shown, "and they do not hide it either")
plq.camera.azimuth = 20
plq.ren_win.Render()
ok(not layq.overlay.shown, "a turn of the view hides it at once")
t0 = time.perf_counter()
while time.perf_counter() - t0 < 3.0 and not layq.overlay.shown:
    app.processEvents()
    time.sleep(0.02)
ok(layq.overlay.shown, "and it comes back when the view is still (made in a worker thread)")
layq.close()

# ------------------------------------------------------------------------------------------------------------ the Playground read-out
from PyQt6.QtWidgets import QLabel, QWidget
host = QWidget()
host.resize(400, 300)
pl3 = pv.Plotter(off_screen=True, window_size=(320, 240))
pl3.add_mesh(mesh)
lay3 = O.OutlineLayer(pl3, qt=False)
lay3.set_scene([(mesh, fid, None)], (pk, ps), [])
os.environ["OPARA_CHANNEL"] = "release"
ok(O.attach_readout(lay3, host, "test") is None, "a normal OpenPara has no read-out")
os.environ["OPARA_CHANNEL"] = "playground"
tm3 = O.attach_readout(lay3, host, "test")
ok(tm3 is not None and lay3.readout is not None, "the Playground has one")
ok(lay3.refresh(wait=True), "a picture is made for it")
t0 = time.perf_counter()
while time.perf_counter() - t0 < 1.5:
    app.processEvents()
    time.sleep(0.02)
lab = lay3.readout[0]
ok("picture" in lab.text() and "detect" in lab.text() and "320x240" in lab.text(), "the label shows the timings: %r" % lab.text())
import paths
logtxt = open(os.path.join(paths.user_dir(), "outlines.log"), encoding="utf-8").read()
ok(logtxt.startswith("#") and "test 320x240 scale=" in logtxt and "picture=" in logtxt and "cells=" in logtxt, "and outlines.log in the user folder gets a line per picture: %r" % logtxt.splitlines()[-1][:90])
lay3._fail(RuntimeError("x"))
t0 = time.perf_counter()
while time.perf_counter() - t0 < 1.0:
    app.processEvents()
    time.sleep(0.02)
ok(lab.text().startswith("outlines off"), "when the layer is off the label says so")
tm3.stop()
del os.environ["OPARA_CHANNEL"]

print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS"))
sys.stdout.flush()
os._exit(1 if FAILS else 0)
