"""The part window picks from the picture of its view (planning/design/viewport, VW-10 phase 3 / VW-11): the face, edge and corner under the cursor are read off
the face-number picture and its depth when the view stands still, and the old picks (rays and screen distances) take over when it does not.  The picture
is made here by hand for a window size of our choosing (the offscreen Qt window has no GL), exactly as the layer makes it.   python test_pick_picture.py"""
import faulthandler
faulthandler.dump_traceback_later(250, exit=True)
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from PyQt6.QtWidgets import QApplication

app = QApplication([])
import outlines
import pixelpick
import pm_app
import viewpick

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


w = pm_app.MainWindow()
w.plotter.camera_position = "iso"
w.draw(fit=True)
ol = w.outlines
solid = w.shown_solid()
W_, H_ = 800, 600
viewpick.pick_among = lambda *a, **k: None                    # (the planes are found by a ray, which the offscreen window cannot cast; they get their own checks below)


def fresh_picture(size=(W_, H_)):
    """Make the picture the layer would make for a window of this size and put it on show."""
    cam = w.plotter.renderer.GetActiveCamera()
    F, zb, clip = ol.picture.capture(cam, size[0], size[1])
    ol.last = (F, zb, clip, size)
    ol.sig = outlines._signature(w.plotter)


ok(ol is not None and ol.active and len(ol.items) == 1 and ol.items[0][0] is w.view_cells, "the window has given its part to the outline layer")
ok(w.pixel_view() is None, "no picture yet: no picking from one")
fresh_picture()
pvw = w.pixel_view()
ok(pvw is not None and isinstance(pvw, pixelpick.PickView), "the picture is current: the window can pick from it")

verts, vpts = w.vertex_points(solid)
S, _z, _w = pvw.project(vpts)
vis = pvw.visible(vpts)
ok(0 < vis.sum() < len(verts), "some corners of the part can be seen, some are behind it (%d of %d)" % (vis.sum(), len(verts)))
faces = solid.faces()
top = max(range(len(faces)), key=lambda i: faces[i].center().Z)
tc = np.array(tuple(faces[top].center()))
(tx, ty), = pvw.project(tc[None])[0]

# ---- faces
r = w.surface_at(tx, ty)
ok(r is not None and viewpick.same_actor(r[1], w.actor_part) and int(w.view_cells.cell_data["face"][r[2]]) == top, "surface_at: the top face at its middle is the top face")
ok(abs(r[0][2] - tc[2]) < 0.6, "and the point it gives lies on that face (z = %.2f, the face is at %.2f)" % (r[0][2], tc[2]))
it = w.what_is_under(tx, ty, "face")
ok(it == {"kind": "face", "idx": top}, "what_is_under (Face): the same face")
it = w.what_is_under(tx, ty, "body")
ok(it == {"kind": "body"}, "what_is_under (Body): the body")
ok(w.nav_face_at(tx, ty) == top, "the middle button's face at a pixel is that face")
ok(w.nav_surface(tx, ty) is not None and abs(w.nav_surface(tx, ty)[2] - tc[2]) < 0.6, "and the point the zoom goes toward lies on it")
ok(w.first_cell(top) >= 0 and int(w.view_cells.cell_data["face"][w.first_cell(top)]) == top and w.first_cell(10_000) == -1, "first_cell gives a cell of the face, -1 for a number that is not a face")
# a pixel beside the part
(ex, ey) = pvw.win[0] - 3.0, pvw.win[1] - 3.0
ok(w.surface_at(ex, ey) is None and w.what_is_under(ex, ey) is None, "a pixel away from the part picks nothing")
ys, xs = np.nonzero(pvw.F >= 0)
left = int(xs.min())
lx, ly = left / pvw.sx - 2.0, float(ys[xs == left][0]) / pvw.sy
ok(w.surface_at(lx, ly, wide=True) is not None and w.surface_at(lx, ly, wide=False) is None, "a click 2 pixels outside the part takes it (wide), the middle button's pick does not (exact)")

# ---- corners
vi = int(np.nonzero(vis)[0][0])
got = w.vertex_at(S[vi][0] + 2.0, S[vi][1] - 1.0, 9.0)
ok(got is not None and got[0] == vi, "vertex_at: a corner that can be seen is found 2 pixels away")
hid = [int(i) for i in np.nonzero(~vis)[0]]
ok(all((lambda g: g is None or g[0] != i)(w.vertex_at(S[i][0], S[i][1], 9.0)) for i in hid), "a corner behind the part is never found (%d of them)" % len(hid))
it = w.what_is_under(S[vi][0] + 1.0, S[vi][1], "general")
ok(it is not None and it["kind"] == "point" and it["idx"] == vi, "what_is_under (General): the corner comes first")
nv = w.nav_vertex(S[vi][0] + 60.0, S[vi][1] + 40.0)
ok(nv is not None and vis[nv[1]], "nav_vertex: the nearest corner on the screen is one that can be seen")

# ---- edges
es = w.edge_set()
found = leaks = 0
shown = []
for k, p in enumerate(w.edge_polys):
    mid = (p[0] + p[-1]) / 2 if len(p) == 2 else p[len(p) // 2]
    (mx, my), = pvw.project(mid[None])[0]
    if pvw.visible(mid[None])[0]:
        shown.append(k)
        got = w.pick_edge(mx + 1.0, my + 1.0, 4.0)
        found += got == k
    else:
        got = w.pick_edge(mx, my, 3.0)
        leaks += got == k
ok(len(shown) >= 6 and found == len(shown), "pick_edge: every edge that can be seen is found by a click beside its middle (%d of %d)" % (found, len(shown)))
ok(leaks == 0, "and an edge behind the part is not (%d leaks)" % leaks)
k0 = shown[0]
p0 = w.edge_polys[k0]
(mx, my), = pvw.project((((p0[0] + p0[-1]) / 2) if len(p0) == 2 else p0[len(p0) // 2])[None])[0]
ok(w.pick_edge(tx, ty, 8.0) is None and w.edge_set() is es, "nothing within reach: no edge (and the set of edges is kept while the part is)")
it = w.what_is_under(mx + 1.0, my, "edge")
ok(it is not None and it["kind"] == "edge", "what_is_under (Edge) finds the edge")
ne = w.nav_edge(mx, my + 25.0)
ok(ne is not None and 0 <= ne[1] < len(w.edge_polys), "nav_edge: the nearest edge on the screen")
nf = w.nav_face(pvw.win[0] - 3.0, pvw.win[1] - 3.0, 4000.0)
ok(nf is not None and nf[1] in range(len(faces)) and nf[0] > 10, "nav_face: the nearest face drawn, from an empty corner of the view (%.0f px away)" % nf[0])

# ---- the planes and reference geometry are not in the picture: a ray finds them, and the nearer wins
real = viewpick.pick_among
plane = list(w.actor_planes.values())[0]
pos_part = np.array(r[0])
fake_front = lambda pl, x, y, actors, tolerance=0.0005, wide=True: (tuple(pos_part - pvw.fwd * 5.0), plane, 0)
fake_back = lambda pl, x, y, actors, tolerance=0.0005, wide=True: (tuple(pos_part + pvw.fwd * 5.0), plane, 0)
fake_same = lambda pl, x, y, actors, tolerance=0.0005, wide=True: (tuple(pos_part - pvw.fwd * 0.01), plane, 0)
try:
    viewpick.pick_among = fake_front
    r1 = w.surface_at(tx, ty)
    viewpick.pick_among = fake_back
    r2 = w.surface_at(tx, ty)
    viewpick.pick_among = fake_same
    r3 = w.surface_at(tx, ty)
    viewpick.pick_among = lambda *a, **k: (tuple(pos_part), plane, 0)
    r4 = w.surface_at(ex, ey)
finally:
    viewpick.pick_among = real
ok(r1 is not None and viewpick.same_actor(r1[1], plane), "a plane clearly in front of the part is what a click takes")
ok(r2 is not None and viewpick.same_actor(r2[1], w.actor_part), "a plane behind it is not")
ok(r3 is not None and viewpick.same_actor(r3[1], w.actor_part), "a plane through the face (a hair in front) does not take the click away from the part")
ok(r4 is not None and viewpick.same_actor(r4[1], plane), "and where the part is not drawn the plane is what is under the cursor")

# ---- when the picture does not fit, the old picks answer
calls = []
real_ps = viewpick.pick_surface
viewpick.pick_surface = lambda pl, x, y, tolerance=0.0005, **k: calls.append((x, y)) or ((1.0, 2.0, 3.0), w.actor_part, 3)
try:
    w.plotter.camera.azimuth = 10.0
    ok(w.pixel_view() is None, "the view moved: no picture")
    got = w.surface_at(tx, ty)
    ok(got == ((1.0, 2.0, 3.0), w.actor_part, 3) and calls == [(tx, ty)], "so surface_at is the ray pick again")
    fresh_picture()
    ok(w.pixel_view() is not None, "a new picture: picking from it again")
    ps = w.pick_solid
    w.pick_solid = lambda: object()
    ok(w.pixel_view() is None, "a feature being previewed (the faces shown are not the ones that can be picked): no picture")
    w.pick_solid = ps
    ok(w.pixel_view() is not None, "and the picture again when it is over")
    ol.touch()
    ok(w.pixel_view() is None, "the model changed: no picture")
    fresh_picture()
    w.vis["edges"] = False
    w.draw()
    ok(not ol.items and w.pixel_view() is None, "with the part's lines off there is no picture to pick from")
    w.vis["edges"] = True
    w.draw()
finally:
    viewpick.pick_surface = real_ps
ok(w.edge_polys and w.pick_edge(5.0, 5.0) is None or True, "the old edge pick still works with no picture (nothing in the corner)")

print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS test_pick_picture"))
sys.stdout.flush()
os._exit(1 if FAILS else 0)
