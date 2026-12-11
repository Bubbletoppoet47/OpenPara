"""The lines shown while the view moves (planning/design/viewport, VW-10 phase 5): they are made to look like the lines of the picture - sharp edges dark,
tangent (smooth) edges lighter, a seam not a sharp line - in the part and in the assembly window.  What they do NOT do (hide edges behind a wall) is not
tested because it is not done.   python test_motionlines.py"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from PyQt6.QtWidgets import QApplication
app = QApplication([])
from build123d import Box, Cylinder, Sphere, fillet, Axis
import pm_model as pm, sk_tools as sk, gpd_app, pm_app, settings, motionlines, outlines
tmp = tempfile.mkdtemp()
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


SHARP, SOFT = list(outlines.LINE_RGB), list(outlines.LINE_SOFT_RGB)

# 1. which edges are sharp
fl = motionlines.edge_sharpness(Box(10, 10, 10))
ok(len(fl) == 12 and fl.all(), "a box: 12 edges, all sharp")
fl = motionlines.edge_sharpness(fillet(Box(10, 10, 10).edges().filter_by(Axis.Z), 2))
ok(len(fl) == 24 and int(fl.sum()) == 16, "a box with its four upright edges rounded: 24 edges, 16 sharp, 8 tangent (%d sharp)" % int(fl.sum()))
fl = motionlines.edge_sharpness(Cylinder(10, 20))
ok(fl.tolist() == [True, False, True], "a cylinder: both rims sharp, the seam (a round face meeting itself) not a sharp line (%s)" % fl.tolist())
ok(motionlines.edge_sharpness(Sphere(5)).tolist() == [False], "a sphere: its one edge is a seam")

# 2. the lines of a part
polys = [np.array([[0, 0, 0], [1, 0, 0]], float), np.array([[0, 0, 0], [0, 1, 0], [0, 1, 1]], float), np.array([[5, 5, 5]], float), np.array([[2, 0, 0], [3, 0, 0]], float)]
pd = motionlines.build(polys, [True, False, True, False])
rgb = np.asarray(pd.cell_data["rgb"]).tolist()
ok(pd.n_cells == 3 and pd.n_points == 7, "one line cell for each polyline of two or more points (a single point is left out)")
ok(rgb == [SHARP, SOFT, SOFT], "a colour for each line: sharp dark, tangent lighter, in the order of the lines left in (%s)" % rgb)
ok(pd.active_scalars_name == "rgb", "the colour is the one the actor draws with")
pd = motionlines.build(polys)
ok(np.asarray(pd.cell_data["rgb"]).tolist() == [SHARP] * 3, "with no sharpness given, every line is dark")
pd = motionlines.build(polys, [True, False])
ok(np.asarray(pd.cell_data["rgb"]).tolist() == [SHARP] * 3, "a list of the wrong length is ignored, not applied to the wrong lines")
ok(motionlines.build([]) is None and motionlines.build([np.array([[0, 0, 0]], float)]) is None, "no line gives None")
ok(list(outlines.LINE_RGB) == [33, 38, 51] and list(outlines.LINE_SOFT_RGB) == [115, 128, 153], "the colours are those of the picture (outlines.py)")


def part_with(depth, circle):
    d = pm.Document(); s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    if circle:
        sk.add_circle(m, (0, 0), (10, 0))
    else:
        sk.add_rect_corner(m, (0, 0), (20, 20))
    sk.solve_model(m); d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth=str(depth))); d.rebuild()
    p = os.path.join(tmp, "p%d_%d.gpd" % (depth, int(circle))); open(p, "w").write(d.to_json()); return p


# 3. the part window draws them
sh = gpd_app.AppShell(); sh.resize(1100, 800); sh.show()
wp = sh.new_part(); app.processEvents()
d = wp.doc
d.features.clear(); d.rebuild(); wp.update_all()
m = sk.new_model(); sk.add_circle(m, (0, 0), (10, 0))
sf = d.add(pm.new_feature("sketch", plane={"base": "Front"}, model=m.to_json())); d.rebuild()
wp.sel = sf["id"]; wp.update_all(); wp.command("extrude")
wp.doc.features[-1]["depth"] = "30"; wp.pm_ok(); d.rebuild(); wp.sel = None; wp.update_all(fit=True); app.processEvents()
ol = wp.outlines
ok(ol is not None and len(ol.motion) == 1, "the part window gives the layer one line actor to show while the view moves")
a = ol.motion[0]
pdm = a.mapper.dataset
ok(pdm.n_cells == 3 and a.mapper.GetColorMode() in (0, 1, 2) and pdm.active_scalars_name == "rgb", "the actor of a cylinder has its 3 edges, drawn in their own colours")
cols = np.asarray(pdm.cell_data["rgb"]).tolist()
ok(sorted(map(tuple, cols)) == sorted([tuple(SHARP), tuple(SHARP), tuple(SOFT)]), "two sharp rims and a lighter seam (%s)" % cols)
want = outlines.WIDTH_PER_LINE_PX * settings.get("line_px")
ok(abs(a.GetProperty().GetLineWidth() - want) < 1e-6, "as thin as the lines of the picture (%.2f px)" % want)
ok(len(wp.edge_polys) == len(wp.sharp_flags(wp.shown_solid())), "one sharpness flag for each edge line of the part")
sol0 = wp.shown_solid()
ok(wp.sharp_flags(sol0) is wp.sharp_flags(sol0), "kept for the solid, not worked out again")

# 4. the assembly window draws them
pa, pb = part_with(10, False), part_with(12, True)
wa = sh.new_assembly(); app.processEvents()
wa.insert_files([pa, pb])
base, cyl = wa.asm.components
cyl["fixed"] = False; cyl["pos"] = [40.0, 0.0, 0.0]
wa.rebuild_scene(fit=True); app.processEvents()
ea = wa.entries[base["id"]]["edges"]; ec = wa.entries[cyl["id"]]["edges"]
ok(ea is not None and ec is not None and ea.mapper.dataset.active_scalars_name == "rgb", "each part's line actor has a colour for each line")
ok(np.asarray(ea.mapper.dataset.cell_data["rgb"]).tolist() == [SHARP] * 12, "a box part: 12 dark lines")
cc = np.asarray(ec.mapper.dataset.cell_data["rgb"]).tolist()
ok(sorted(map(tuple, cc)) == sorted([tuple(SHARP), tuple(SHARP), tuple(SOFT)]), "a round part: two dark rims and a lighter seam (%s)" % cc)
ok(abs(ea.GetProperty().GetLineWidth() - want) < 1e-6, "as thin as the lines of the picture")
ok(not ea.GetPickable() and not ec.GetPickable(), "a click still lands on the surface, never on a line")
ok(len(wa.outlines.motion) == 2, "both are what shows while the view moves")
n_before = len(wa.sharp_cache)
wa.rebuild_scene(); app.processEvents()
ok(len(wa.sharp_cache) == n_before, "the sharpness of a shape is worked out once, not at every redraw (%d)" % len(wa.sharp_cache))
ok(not hasattr(wa.outlines, "on_picture") and not hasattr(wa, "keep_visible_lines"), "no lines are hidden while the view moves (not done)")

print("\n%d failures" % len(FAILS))
for f in FAILS:
    print("  FAIL:", f)
os._exit(1 if FAILS else 0)
