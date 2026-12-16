"""The outlines in a flat (parallel) view that the program switched by a direct VTK call - the Part window's sketch does that (sketch_edit.normal_to: cam.ParallelProjectionOn()).
pyvista's Camera keeps its own remembered `parallel_projection` flag, which a direct VTK call never updates, so the hidden picture of the outline layer was taken in
PERSPECTIVE (the part about 77% of its size) while the layer judged by the real camera that the picture fitted and laid it over the part: a smaller ghost of the part's
outline inside the real one, in the second sketch of a part (GHOST-1).   python test_outline_sketch_view.py"""
import faulthandler
faulthandler.dump_traceback_later(170, exit=True)
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pyvista as pv
from build123d import Box

import outlines as O

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def mesh_of(solid, tol=0.05):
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


W, H = 840, 696
PART = (60.0, 40.0, 15.0)                           # x, y, z of the part (the Part window's plate in the sketch view looks along y at its 60 x 15 face)
SCALE = 45.0                                        # the sketch view's parallel scale (half the height of the view, in mm)
mesh, ids, faces = mesh_of(Box(*PART))
keys, sharp = O.face_pairs(faces)


def sketch_camera():
    """A window whose camera is made flat the way the sketch does it: direct VTK calls (the plotter's remembered flag stays False)."""
    pl = pv.Plotter(off_screen=True, window_size=(W, H))
    pl.add_mesh(mesh)
    cam = pl.camera
    cam.SetFocalPoint(0, 0, 0)
    cam.SetPosition(0, -240, 0)
    cam.SetViewUp(0, 0, 1)
    cam.ParallelProjectionOn()
    cam.SetParallelScale(SCALE)
    pl.renderer.ResetCameraClippingRange()
    return pl


def extent(F):
    ys, xs = np.nonzero(F >= 0)
    return int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)


want_w, want_h = PART[0] / (2 * SCALE) * H, PART[2] / (2 * SCALE) * H           # a flat view: 464 x 116 px

# ------------------------------------------------------------------------------------------------------------ the hidden picture
pl = sketch_camera()
ok(bool(pl.camera.GetParallelProjection()), "the window's camera is flat (made by a direct VTK call, as the sketch does)")
pic = O.IdPicture()
pic.set_scene([(mesh, ids, None)])
F, zb, clip = pic.capture(pl.renderer.GetActiveCamera(), W, H)
w1, h1 = extent(F)
ok(abs(w1 - want_w) <= 3 and abs(h1 - want_h) <= 3, "the hidden picture of a flat view shows the part %d x %d px, as the view does (%.0f x %.0f); in perspective it would be about 77%% of that" % (w1, h1, want_w, want_h))
pic.close()

# ------------------------------------------------------------------------------------------------------------ the layer a window owns
layer = O.OutlineLayer(pl, qt=False)
layer.set_scene([(mesh, ids, None)], (keys, sharp), [])
layer.refresh(wait=True)
ok(layer.sig is not None and layer.sig == O._signature(pl) and layer.last is not None, "the layer made a picture of the flat view and shows it")
if layer.last is not None:
    F2, s = layer.last[0], layer.stats.get("scale", 1.0)
    w2, h2 = extent(F2)
    ok(abs(w2 / s - want_w) <= 3 and abs(h2 / s - want_h) <= 3, "the picture the layer shows has the part at the size of the view: %.0f x %.0f px (the view: %.0f x %.0f)" % (w2 / s, h2 / s, want_w, want_h))
layer.close()

# ------------------------------------------------------------------------------------------------------------------ and the view that did not change
pl2 = pv.Plotter(off_screen=True, window_size=(W, H))
pl2.add_mesh(mesh)
pl2.camera_position = [(0, -240, 0), (0, 0, 0), (0, 0, 1)]
pl2.camera.view_angle = 30.0
pic2 = O.IdPicture()
pic2.set_scene([(mesh, ids, None)])
F3, _zb, _clip = pic2.capture(pl2.renderer.GetActiveCamera(), W, H)
w3, h3 = extent(F3)
want3 = PART[0] / (2 * (240 - PART[1] / 2) * np.tan(np.radians(15))) * H          # the front face is 20 mm nearer than the middle
ok(abs(w3 - want3) <= 3, "a perspective view still gives its own (smaller) picture: %d px wide (%.0f expected)" % (w3, want3))
pic2.close()

print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS"))
sys.stdout.flush()
os._exit(1 if FAILS else 0)
