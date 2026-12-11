"""The assembly view's outlines (planning/design/viewport, VW-10 phase 2): every part is a surface mesh with a colour per cell and, apart from it, its
outline lines (shown while the view moves); the outlines of a still view are found in a hidden picture of all the parts (outlines.py).  Here: what the
layer is given (one item per solid part, its own range of face numbers, the pairs of faces that meet, the matrices), that moving a part hides the picture,
that a see-through part keeps its lines, the colours and picks, and the Shading and lighting setting.   python test_asm_outlines.py"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import pm_model as pm, sk_tools as sk, gpd_app, settings, assembly, view3d, outlines
tmp = tempfile.mkdtemp()
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def make_part(name, rect, depth):
    d = pm.Document(); s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    sk.add_rect_corner(m, rect[0], rect[1]); sk.solve_model(m); d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth=str(depth))); d.rebuild()
    p = os.path.join(tmp, name); open(p, "w").write(d.to_json()); return p


pa = make_part("base.gpd", ((0, 0), (60, 40)), 10); pb = make_part("block.gpd", ((0, 0), (10, 10)), 10)
sh = gpd_app.AppShell(); w = sh.new_assembly(); w.insert_files([pa, pb])
base, blk = w.asm.components
blk["fixed"] = False; blk["pos"] = [20.0, 10.0, 10.0]
w.rebuild_scene(fit=True)
ol = w.outlines

# 1. what a part is: a surface mesh with a colour per cell, and its own lines apart from it
for cid, e in w.entries.items():
    mt, m = e["tint"], e["mesh"]
    ok(mt.n_cells == m.n_cells and np.asarray(mt.cell_data["rgb"]).shape == (m.n_cells, 3), "a part's surface has a colour per cell (%d cells)" % m.n_cells)
    ok(e["edges"] is not None and e["actor"] is not None and "baked" not in e and "pick" not in e, "its lines are a separate actor; there is no hidden copy to pick on")
    ok(not e["edges"].GetPickable() and e["actor"].GetPickable(), "a click lands on the surface, never on a line")
ok(not hasattr(w, "pick_ren") and not hasattr(w, "baked_mesh") and not hasattr(settings, "OUTLINE_MODES"), "the baked / classic switch is gone")
ok("outline_mode" not in settings.SPEC, "and so is its setting")
w.sel_comp = blk["id"]; w.set_selected_color()
rgb = np.asarray(w.entries[blk["id"]]["tint"].cell_data["rgb"])
ok((rgb == w.rgb255(view3d.select_rgb())).all(), "selecting a part recolours all its cells")
w.sel_comp = None; w.set_selected_color()
ok(not (np.asarray(w.entries[blk["id"]]["tint"].cell_data["rgb"]) == w.rgb255(view3d.select_rgb())).all(), "and deselecting gives its colour back")
shared = w.entries[base["id"]]["mesh"]
ok("rgb" not in shared.cell_data, "the colours are the part's own: the cached mesh (shared by copies of a part) has none")

# 2. what the outline layer is given
ok(ol is not None and ol.active, "the assembly window has an outline layer")
ok(len(ol.items) == 2 and len(w.outline_cids) == 2, "one item for each solid part (%d)" % len(ol.items))
ids0, ids1 = ol.items[0][1], ol.items[1][1]
n0 = len(w.solid_of(w.asm.comp(w.outline_cids[0])).faces())
ok(set(np.unique(ids0)) == set(range(n0)) and set(np.unique(ids1)) == set(range(n0, n0 + len(np.unique(ids1)))), "each part has its own range of face numbers (%d + %d faces)" % (n0, len(np.unique(ids1))))
keys, sharp = ol.pairs
lo, hi = keys >> outlines.KEY_SHIFT, keys & ((1 << outlines.KEY_SHIFT) - 1)
ok(len(keys) == 24 and sharp.all() and np.all(np.diff(keys) > 0), "the pairs of faces that meet: 12 + 12 boxes' edges, all sharp, sorted (%d)" % len(keys))
ok(np.all((hi < n0) | (lo >= n0)), "no pair joins faces of two different parts")
ok(len(ol.motion) == 2 and all(a is w.entries[c]["edges"] for a, c in zip(ol.motion, w.outline_cids)), "the lines of those parts are what shows while the view moves")
ok(np.allclose(ol.items[1][2], w.asm.T4(w.asm.comp(blk["id"]))), "the matrix of an item is where its component sits")

# 3. the picture of the parts: both are in it, and it follows a part that is moved
cam = w.plotter.camera
F0, zb0, clip0 = ol.picture.capture(cam, 400, 300)
seen0 = set(np.unique(F0[F0 >= 0]).tolist())
ok(any(i < n0 for i in seen0) and any(i >= n0 for i in seen0), "the hidden picture shows faces of both parts (%d face numbers)" % len(seen0))
ol.sig = ("pretend", "a picture is showing")
w.asm.comp(blk["id"])["pos"] = [45.0, 25.0, 10.0]
w.update_poses(render=False)
ok(ol.sig is None and np.allclose(ol.items[1][2], w.asm.T4(w.asm.comp(blk["id"]))), "a part that moved: the picture is dropped and the item has the new matrix")
F1, zb1, clip1 = ol.picture.capture(cam, 400, 300)
ok(not np.array_equal(F0, F1), "and the next picture is of the part where it is now")
ol.sig = ("pretend", "again")
w.update_poses(render=False)
ok(ol.sig == ("pretend", "again"), "nothing moved: the picture stays")
w.asm.comp(blk["id"])["pos"] = [20.0, 10.0, 10.0]
w.update_poses(render=False)

# 4. a see-through part keeps its drawn lines (the picture of the model has no see-through)
blk["opacity"] = 0.5
w.rebuild_scene()
ok(len(ol.items) == 1 and len(ol.motion) == 1 and w.outline_cids == [base["id"]], "a part at 50 % opacity is left out of the layer")
ok(w.entries[blk["id"]]["edges"].GetVisibility() and w.entries[blk["id"]]["edges"] not in ol.motion, "and its lines are always drawn")
blk["opacity"] = 1.0
w.rebuild_scene()
ok(len(ol.items) == 2, "back to solid: it is in again")
blk["hidden"] = True
w.rebuild_scene()
ok(len(ol.items) == 1, "a hidden part is not outlined")
blk["hidden"] = False
w.rebuild_scene()

# 5. picks still land on the surface of the right part
try:
    pl = w.plotter; pl.window_size = [400, 300]; app.processEvents(); pl.render()
    W, H = pl.window_size
    hits = {}
    for x in range(5, W, 9):
        for y in range(5, H, 9):
            h = w.surface_hit(x, y)
            if h is not None:
                hits[(x, y)] = h[1]
    ok(len(hits) > 20 and set(hits.values()) <= {base["id"], blk["id"]}, "surface picks find the parts (%d hits)" % len(hits))
except Exception as ex:                       # no usable GL window here: the picking is not checked in this run
    print("picking grid skipped:", type(ex).__name__, ex)
w.mate_sel = [{"cid": base["id"], "kind": "face", "idx": 0, "label": "Face", "ref": None}]
w.draw_highlights(render=False)
ok(bool(w.hi_actors), "a picked face still gets its highlight")
w.mate_sel = []
w.draw_highlights(render=False)

# 5b. picks from the picture of the view (pixelpick.py, VW-11): the part, corner, edge or face the eye sees at the cursor
import pixelpick, viewpick
w.rebuild_scene(fit=True)
ol = w.outlines
ok(len(w.outline_bases) == len(w.outline_cids) == 2 and w.outline_bases[0] == 0 and w.outline_bases[1] == n0, "each item has the first face number of its part (%s)" % w.outline_bases)
ok(w.pixel_view() is None, "no picture yet: picks are rays")


def fresh_picture(size=(800, 600)):
    F, zb, clip = ol.picture.capture(w.plotter.renderer.GetActiveCamera(), size[0], size[1])
    ol.last = (F, zb, clip, size)
    ol.sig = outlines._signature(w.plotter)


fresh_picture()
pvw = w.pixel_view()
ok(pvw is not None, "the picture is current: picks come from it")
ok([w.face_owner(g) for g in (0, n0 - 1, n0, n0 + 2)] == [(0, 0), (0, n0 - 1), (1, 0), (1, 2)], "a face number of the picture names the part and the face in it")


def where(cid, local):
    """Pixel of a point in space of a part, and the solid, matrix: helpers for the checks below."""
    e = w.entries[cid]; c = w.asm.comp(cid)
    return w.solid_of(c), w.asm.T4(c), e


def top_face_middle(cid):
    solid, M, e = where(cid, 0)
    fs = solid.faces()
    fi = max(range(len(fs)), key=lambda i: fs[i].center().Z)
    c = np.array(tuple(fs[fi].center()))
    return fi, (M[:3, :3] @ c) + M[:3, 3]


fi_blk, P_blk = top_face_middle(blk["id"])
(bx, by), = pvw.project(P_blk[None])[0]
h = w.surface_hit(bx, by)
ok(h is not None and h[1] == blk["id"] and int(w.entries[blk["id"]]["mesh"].cell_data["face"][h[2]]) == fi_blk, "surface_hit: the top of the block at its middle is the block's top face")
ok(abs(h[0][2] - P_blk[2]) < 0.8, "with the point on it (z = %.2f, the face is at %.2f)" % (h[0][2], P_blk[2]))
it = w.pick_item(bx, by)
ok(it is not None and it["kind"] == "face" and it["cid"] == blk["id"] and it["idx"] == fi_blk, "pick_item: the face under the cursor, of the right part")
fi_base, P_base = top_face_middle(base["id"])
best_px, best_d = None, -1.0                                          # the spot on the base's top that is farthest from every line on the screen
segs = []
for cid in w.outline_cids:
    for p in w.entries[cid]["polys"]:
        Sp = pvw.project(w.nav_world(cid, np.asarray(p, float)))[0]
        segs.append((Sp[:-1], Sp[1:]))
for gx in np.linspace(3.0, 57.0, 10):
    for gy in np.linspace(3.0, 37.0, 8):
        (px_, py_), = pvw.project(np.array([[gx, gy, P_base[2]]]))[0]
        dmin = min(float(viewpick.seg_distance_px(np.array([px_, py_]), a_, b_).min()) for a_, b_ in segs)
        if dmin > best_d and pvw.face_at(px_, py_) >= 0:
            best_px, best_d = (px_, py_), dmin
sx_, sy_ = best_px
it = w.pick_item(sx_, sy_)
ok(it is not None and it["cid"] == base["id"] and it["kind"] == "face", "a point on the base away from the block is a face of the base (%s)" % (None if it is None else it["kind"]))
ok(w.nav_face_at(bx, by) == (blk["id"], fi_blk) and w.nav_surface(bx, by) is not None, "the middle button: the face drawn there and the point the zoom goes toward")
ex_, ey_ = pvw.win[0] - 3.0, pvw.win[1] - 3.0
ok(w.surface_hit(ex_, ey_) is None and w.pick_item(ex_, ey_) is None, "a pixel with no part in it picks nothing")
nf = w.nav_face(ex_, ey_, 4000.0)
ok(nf is not None and nf[1] in (base["id"], blk["id"]) and nf[0] > 10, "nav_face: the nearest face drawn from an empty corner (%.0f px away)" % nf[0])

# corners and edges of both parts, against what can be seen
checked = {"vis": 0, "hid": 0, "bad": 0, "edge": 0, "edge_bad": 0, "leak": 0}
w.selector.set_kind("general") if w.selector is not None else None
for cid in w.outline_cids:
    d = w.nav_data(cid)
    Wv = w.nav_world(cid, d["verts"])
    S, _z, _w = pvw.project(Wv)
    vis = pvw.visible(Wv)
    for i in range(len(Wv)):
        it = w.pick_item(S[i][0] + 1.0, S[i][1] - 1.0)
        if vis[i]:
            checked["vis"] += 1
            checked["bad"] += not (it is not None and it["kind"] == "vertex" and it["cid"] == cid and it["idx"] == i) and not (it is not None and it["kind"] == "vertex")
        else:
            checked["hid"] += 1
            checked["leak"] += bool(it is not None and it["kind"] == "vertex" and it["cid"] == cid and it["idx"] == i)
ok(checked["vis"] >= 8 and checked["bad"] == 0, "pick_item: a corner that can be seen is picked as a corner (%d tried)" % checked["vis"])
ok(checked["hid"] >= 2 and checked["leak"] == 0, "and one behind a part is never (%d tried)" % checked["hid"])
n_edges = n_ok = leaks = 0
for cid in w.outline_cids:
    e = w.entries[cid]; d = w.nav_data(cid)
    for k, p in enumerate(e["polys"]):
        Wp = w.nav_world(cid, np.asarray(p, float))
        mid = (Wp[0] + Wp[-1]) / 2 if len(Wp) == 2 else Wp[len(Wp) // 2]
        (mx, my), = pvw.project(mid[None])[0]
        near_corner = False
        for c2 in w.outline_cids:
            Wc = w.nav_world(c2, w.nav_data(c2)["verts"])
            Sc = pvw.project(Wc)[0]
            near_corner |= bool(np.any((np.hypot(Sc[:, 0] - mx, Sc[:, 1] - my) < 12.0) & pvw.visible(Wc)))
        it = w.pick_item(mx + 1.0, my + 1.0)
        if pvw.visible(mid[None])[0]:
            if near_corner:
                continue
            n_edges += 1
            n_ok += bool(it is not None and it["kind"] == "edge")
        else:
            leaks += bool(it is not None and it["kind"] == "edge" and it["cid"] == cid and it["idx"] == k)
ok(n_edges >= 4 and n_ok == n_edges, "an edge that can be seen is picked by a click beside its middle (%d of %d)" % (n_ok, n_edges))
ok(leaks == 0, "and an edge hidden behind a part is not (%d leaks)" % leaks)

# a part drawn behind another can still give an edge that sticks out beside the one under the cursor (the old pick only looked at the part it hit)
w.selector.set_kind("edge") if w.selector is not None else None
it = w.pick_item(bx, by)
ok(it is None or it["kind"] == "edge", "with the selector on Edge a click in the middle of a face picks no face")
w.selector.set_kind("general") if w.selector is not None else None

# the old picks answer when the picture does not fit
real_ps = viewpick.pick_surface
calls = []
viewpick.pick_surface = lambda pl, x, y, tolerance=0.0005, **k: calls.append((x, y)) or ((1.0, 2.0, 3.0), w.entries[blk["id"]]["actor"], 0)
try:
    w.plotter.camera.azimuth = 10.0
    ok(w.pixel_view() is None, "the view moved: no picture")
    h = w.surface_hit(bx, by)
    ok(h is not None and h[1] == blk["id"] and calls == [(bx, by)], "so surface_hit is the ray pick again")
    fresh_picture()
    ok(w.pixel_view() is not None, "a new picture: picks from it again")
    blk["opacity"] = 0.5
    w.rebuild_scene()
    fresh_picture()
    ok(w.pixel_view() is None, "a see-through part is not in the picture: its scene is picked with rays, picture or no picture")
    blk["opacity"] = 1.0
    w.rebuild_scene()
    fresh_picture()
    ok(w.pixel_view() is not None, "solid again: picks from the picture")
    w.asm.comp(blk["id"])["pos"] = [30.0, 10.0, 10.0]
    w.update_poses(render=False)
    ok(w.pixel_view() is None, "a part moved: no picture until the next one is made")
finally:
    viewpick.pick_surface = real_ps
w.asm.comp(blk["id"])["pos"] = [20.0, 10.0, 10.0]
w.update_poses(render=False)

# 6. Shading and lighting
settings.reset()
ok(w.lighting is not None and w.lighting.mode is False and "Normals" not in w.entries[base["id"]]["mesh"].point_data, "shading off: the flat look, no normals made")
settings.set_many({"shading": True}); w.settings_changed(["shading"])
e = w.entries[base["id"]]
ok(w.lighting.mode is True and len(list(w.plotter.renderer.lights)) == 3, "shading on: three lights that follow the camera")
w.rebuild_scene()
ok(len(list(w.plotter.renderer.lights)) == 3, "and they stay when the scene is drawn again")
e = w.entries[base["id"]]
ok("Normals" in e["mesh"].point_data and abs(e["actor"].prop.ambient - view3d.SHADING_ON["ambient"]) < 1e-6 and "phong" in str(e["actor"].prop.interpolation).lower(),
   "the parts get smooth normals and the shaded material")
ok(w.scene_diag() > 60, "the size the soft darkening is scaled to is the box round all the parts (%.0f mm)" % w.scene_diag())
settings.set_many({"shading": False}); w.settings_changed(["shading"])
ok(w.lighting.mode is False and abs(w.entries[base["id"]]["actor"].prop.ambient - view3d.SHADING["ambient"]) < 1e-6, "shading off gives the flat look back")
settings.reset()

print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")); sys.stdout.flush(); os._exit(1 if FAILS else 0)
