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
