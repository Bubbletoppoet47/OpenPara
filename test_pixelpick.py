"""Picking from the picture of the view (planning/design/viewport, VW-10 phase 3 / VW-11): what a PickView answers from the face-number picture and its
depth - the face at a pixel, the point of it in space, which corners and edges can be seen, the nearest of them to the cursor - checked against the ray
picks it replaces, on a model with a hidden pocket; and what the outline layer hands out (pick_view) and when it takes it back.   python test_pixelpick.py"""
import faulthandler
faulthandler.dump_traceback_later(250, exit=True)
import math
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pyvista as pv
from build123d import Box, Cylinder, Pos

import outlines as O
import pixelpick as PP
import viewpick

FAILS = []
VIEWS = {}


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


def view_of(mesh, w, h, parallel=False, elev=(1, -1.2, 0.9), dist=1.6):
    pl = pv.Plotter(off_screen=True, window_size=(w, h))
    pl.add_mesh(mesh)
    pl.camera_position = [tuple(np.array(mesh.center) + np.array(elev) / np.linalg.norm(elev) * mesh.length * dist), mesh.center, (0, 0, 1)]
    pl.camera.parallel_projection = parallel
    if parallel:
        pl.camera.parallel_scale = mesh.length * 0.45
    pl.ren_win.Render()
    return pl, pl.renderer.GetActiveCamera()


def polys_of(solid, n=40):
    return [np.array([tuple(e.position_at(t)) for t in np.linspace(0, 1, n)]) for e in solid.edges()]


# a block with a pocket (its far wall hides edges) and a boss: the same kind of model test_outlines uses
solid = Box(70, 50, 30) - Pos(0, 0, -12) * Box(40, 30, 25) + Pos(60, 0, 0) * Cylinder(10, 40)
mesh, fid, faces = mesh_of(solid)
polys = polys_of(solid)
verts = np.array([tuple(v.center()) for v in solid.vertices()])
es = PP.EdgeSet(polys)

# ------------------------------------------------------------------------------------------------------------ EdgeSet
ok(es.n == len(polys) and len(es.pts) == sum(len(p) for p in polys) and len(es.seg_a) == sum(len(p) - 1 for p in polys),
   "an EdgeSet holds every point and every segment of every edge (%d edges)" % es.n)
ok(np.array_equal(es.owner[:39], np.zeros(39, int)) and es.owner[39] == 1, "each segment knows the edge it belongs to")
odd = PP.EdgeSet([np.zeros((1, 3)), np.array([[0, 0, 0], [1, 0, 0.0]]), np.zeros((0, 3))])
ok(odd.n == 3 and len(odd.seg_a) == 1 and odd.owner[0] == 1, "a one-point or empty edge has no segments and does no harm")
ok(PP.EdgeSet([]).n == 0 and len(PP.EdgeSet([]).seg_a) == 0, "no edges: an empty set")

# ------------------------------------------------------------------------------------------------------------ the picture against the rays
for parallel in (False, True):
    for scale in (1.0, 2.0):
        w, h = 640, 480
        tag = ("parallel" if parallel else "perspective") + " view, picture %gx" % scale
        pic = O.IdPicture()
        pic.set_scene([(mesh, fid, None)])
        pl, cam = view_of(mesh, w, h, parallel)
        F, zb, clip = pic.capture(cam, int(w * scale), int(h * scale))
        pvw = PP.PickView.make(cam, (F, zb, clip, (w, h)))
        VIEWS[(parallel, scale)] = pvw
        wpp = viewpick.world_per_pixel(pl)
        # faces: away from the borders between faces the picture and the ray name the same face, point for point
        Fw = F[::int(scale), ::int(scale)] if scale > 1 else F
        rng = np.random.default_rng(7)
        same = diff = 0
        worst = 0.0
        tries = 0
        while tries < 700:
            x, y = int(rng.integers(6, w - 6)), int(rng.integers(6, h - 6))
            tries += 1
            patch = Fw[y - 3:y + 4, x - 3:x + 4]
            if patch.min() != patch.max():                      # near a border or a silhouette: either may be right by a pixel
                continue
            r = viewpick.pick_surface(pl, x, y, wide=False)
            f = pvw.face_at(x, y)
            if r is None:
                if f < 0:
                    same += 1
                else:
                    diff += 1
                continue
            if f == int(fid[r[2]]):
                same += 1
                worst = max(worst, float(np.linalg.norm(pvw.point_at(x, y) - np.array(r[0]))) / wpp)
            else:
                diff += 1
        ok(diff == 0 and same > 100, "%s: the face at a pixel is the one the ray finds (%d pixels, %d differ)" % (tag, same + diff, diff))
        ok(worst < 4.0, "%s: the point of the surface at a pixel is where the ray lands, within %.1f pixels' worth (the picture's depth bias)" % (tag, worst))
        # corners that can be seen
        vis = pvw.visible(verts)
        S, z, _w = pvw.project(verts)
        ray = []
        for p, (sx, sy) in zip(verts, S):
            r = viewpick.pick_surface(pl, int(round(sx)), int(round(sy))) if 0 <= sx < w and 0 <= sy < h else None
            ray.append(r is None or np.linalg.norm(np.array(r[0]) - p) <= max(0.5, 6 * wpp))
        ok(0 < vis.sum() < len(verts) and np.array_equal(vis, np.array(ray)), "%s: the corners that can be seen are the ones a ray finds in front (%d of %d)" % (tag, vis.sum(), len(verts)))
        # edges: a visible edge is found next to its middle, a hidden one never is
        found = missed = leaks = 0
        for k, p in enumerate(polys):
            mid = p[len(p) // 2]
            (sx, sy), = pvw.project(mid[None])[0]
            shown = bool(pvw.visible(mid[None])[0])
            got = pvw.nearest_edge(es, sx + 1.0, sy - 1.0, 5.0)
            if shown:
                # another edge may cross this one's middle on the screen: then finding that one (it is at least as near) is right too
                own = float(viewpick.seg_distance_px(np.array([sx + 1.0, sy - 1.0]), pvw.project(p)[0][:-1], pvw.project(p)[0][1:]).min())
                right = got is not None and (got[0] == k or got[1] <= own + 1e-6)
                found += right
                missed += not right
            else:
                leaks += got is not None and got[0] == k
        ok(found >= 6 and missed == 0, "%s: an edge that can be seen is found by a click beside it (%d found, %d missed)" % (tag, found, missed))
        ok(leaks == 0, "%s: an edge hidden behind the part is not found (%d leaks)" % (tag, leaks))
        # the same, the edges moved: pts= places the set somewhere else
        T = np.eye(4)
        T[:3, 3] = (0, 0, 0)
        got0 = pvw.nearest_edge(es, 320.0, 240.0, 400.0)
        got1 = pvw.nearest_edge(es, 320.0, 240.0, 400.0, pts=es.pts @ T[:3, :3].T + T[:3, 3])
        ok(got0 is not None and got1 is not None and got0[0] == got1[0] and abs(got0[1] - got1[1]) < 1e-9, "%s: pts= with the same points gives the same answer" % tag)
        far = pvw.nearest_edge(es, 5.0, 5.0, 4.0)
        ok(far is None, "%s: nothing within reach: no edge" % tag)
        pl.close()
        pic.close()

# ------------------------------------------------------------------------------------------------------------ reach, faces near, and the rest
pvw = VIEWS[(False, 2.0)]
F = pvw.F
ok(pvw.face_at(-5, 10) == -1 and pvw.face_at(10, 10_000) == -1, "a pixel outside the window shows no face")
mid_row = int(np.nonzero((pvw.F >= 0).any(axis=1))[0].mean())              # a picture row through the model
edge_x = float(np.nonzero(pvw.F[mid_row] >= 0)[0].min()) / pvw.sx           # where the model starts on it, in window pixels
row = (mid_row + 0.5) / pvw.sy
near = pvw.face_near(edge_x - 2.0, row, 3.0)
ok(near is not None and 1.0 < near[1] <= 3.0 and near[0] >= 0, "a click 2 pixels outside a face takes it when it is within 3 pixels (%s)" % (None if near is None else "face %d, %.2f px" % (near[0], near[1])))
ok(pvw.face_near(edge_x - 12.0, row, 3.0) is None, "and 12 pixels outside it takes nothing")
ok(pvw.face_near(edge_x - 2.0, row, 0.0) is None, "reach 0: exactly the pixel")
inner = pvw.faces_within(edge_x + 20.0, row, 4.0)
ok(len(inner) >= 1 and all(f >= 0 for f in inner), "the faces within a few pixels of a point are named")
fn = pvw.face_nearest(5.0, 5.0, 2000.0)
ok(fn is not None and fn[0] > 10 and fn[1] >= 0, "the nearest face anywhere on the screen to an empty corner is found (%s px away)" % (None if fn is None else "%.1f" % fn[0]))
ok(pvw.face_nearest(5.0, 5.0, 5.0) is None, "and nothing within 5 pixels of it")
# corners
S, z, _w = pvw.project(verts)
vis = pvw.visible(verts)
i0 = int(np.nonzero(vis)[0][0])
got = pvw.nearest_point(verts, S[i0][0] + 2.0, S[i0][1] + 1.0, 6.0)
ok(got is not None and got[0] == i0 and 1.5 < got[1] < 3.0, "a corner that can be seen is found by a click 2 pixels from it")
hid = np.nonzero(~vis)[0]
leak = 0
for i in hid:
    g = pvw.nearest_point(verts, S[i][0], S[i][1], 3.0)
    leak += g is not None and g[0] == i
ok(len(hid) > 0 and leak == 0, "a corner hidden behind the part is never found (%d hidden corners)" % len(hid))
nv = pvw.nearest_visible_point(verts, S[i0][0] + 40.0, S[i0][1])
ok(nv is not None and vis[nv[0]], "the nearest corner on the screen without a limit is one that can be seen")
ok(pvw.nearest_visible_point(np.zeros((0, 3)), 1.0, 1.0) is None and pvw.nearest_point(np.zeros((0, 3)), 1.0, 1.0, 5.0) is None, "no corners: None")
# a point in space behind the camera
behind = pvw.eye - pvw.fwd * 50.0
ok(not pvw.visible(behind[None])[0] and np.isnan(pvw.project(behind[None])[0]).all(), "a point behind the camera is not on view")
# depth order
A = pvw.eye + pvw.fwd * 100.0
B = pvw.eye + pvw.fwd * 140.0
ok(pvw.nearer(A, B) and not pvw.nearer(B, A) and not pvw.nearer(A, A + pvw.fwd * 0.01), "nearer: a point in front of another, but not one that is only a hair in front (a plane through a face)")
ok(pvw.world_per_pixel(A) > 0, "a pixel covers some length of space at any depth")
# the round trip of the camera
Pt = np.array([5.0, 7.0, 3.0])
(u, v), zz, _w = [a[0] for a in pvw.project(Pt[None])]
ok(np.allclose(pvw.unproject(u, v, zz), Pt, atol=1e-6), "unproject undoes project")

# ------------------------------------------------------------------------------------------------------------ the layer hands the picture out
pl2 = pv.Plotter(off_screen=True, window_size=(640, 480))
pl2.add_mesh(mesh)
pl2.camera_position = [tuple(np.array(mesh.center) + np.array((1, -1.2, 0.9)) / np.linalg.norm((1, -1.2, 0.9)) * mesh.length * 1.6), mesh.center, (0, 0, 1)]
pl2.ren_win.Render()
pk, ps = O.face_pairs(faces)
lay = O.OutlineLayer(pl2, qt=False)
ok(lay.pick_view() is None, "a layer with no model has no picture to pick from")
lay.set_scene([(mesh, fid, None)], (pk, ps), [])
ok(lay.pick_view() is None, "and none before the picture has been made")
ok(lay.refresh(wait=True) and lay.error is None, "the picture is made")
pw = lay.pick_view()
ok(pw is not None and isinstance(pw, PP.PickView) and lay.pick_view() is pw, "then the layer gives out a PickView, the same one while the picture stands")
ok(pw.face_at(320, 240) >= 0 or (pw.face_near(320, 240, 60.0) is not None), "which knows the faces of the model")
pl2.camera.azimuth = 15
ok(lay.pick_view() is None, "the view moved: the picture no longer fits, no PickView")
lay.refresh(wait=True)
ok(lay.pick_view() is not None, "a new picture of the new view: a PickView again")
lay.touch()
ok(lay.pick_view() is None, "the model changed (touch): none until the picture is made again")
lay.refresh(wait=True)
lay.clear()
ok(lay.pick_view() is None, "cleared: none")
lay.set_scene([(mesh, fid, None)], (pk, ps), [])
lay.refresh(wait=True)
lay.active = False
ok(lay.pick_view() is None, "a layer that is off gives nothing to pick from")
lay.close()
pl2.close()

print("\n%d failure(s)" % len(FAILS) if FAILS else "\nPASS test_pixelpick")
sys.exit(1 if FAILS else 0)
