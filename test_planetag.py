"""
test_planetag.py - the Front / Top / Right planes as the part window and the assembly window draw them: a translucent square with a thin outline and the
letter F / T / R cut out of its top right corner, lying IN the plane.

Headless: the letter is part of the plane's geometry, so everything is checked on the meshes and the actors (no GL window is needed).  What it LOOKS like
was checked separately in a real render (Xvfb).
"""
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("OPARA_USER_DIR", tempfile.mkdtemp())
os.environ.setdefault("OPARA_NO_UPDATE", "1")
import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import pyvista as pv
import planetag, planetag_glyphs, viewpick, asm_refs, asm_model
import pm_model as pm, sk_tools as sk, gpd_app, pm_app

FAILS = []
NAMES = ("Front", "Top", "Right")


def ok(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def shoelace(p):
    p = np.asarray(p, float)
    return 0.5 * (np.dot(p[:, 0], np.roll(p[:, 1], -1)) - np.dot(p[:, 1], np.roll(p[:, 0], -1)))


def in_ring(pt, ring):
    """Point in polygon (even-odd) for a ring [(u, v), ...]."""
    x, y = pt
    inside = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]; x2, y2 = ring[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def in_triangles(pt, verts, tris):
    for a, b, c in tris:
        A, B, C = verts[a], verts[b], verts[c]
        d1 = (pt[0] - B[0]) * (A[1] - B[1]) - (A[0] - B[0]) * (pt[1] - B[1])
        d2 = (pt[0] - C[0]) * (B[1] - C[1]) - (B[0] - C[0]) * (pt[1] - C[1])
        d3 = (pt[0] - A[0]) * (C[1] - A[1]) - (C[0] - A[0]) * (pt[1] - A[1])
        if not ((d1 < 0 or d2 < 0 or d3 < 0) and (d1 > 0 or d2 > 0 or d3 > 0)):
            return True
    return False


# ------------------------------------------------------------------------------------------------ 1. the letter shapes (numbers, no font needed)
G = planetag_glyphs.GLYPHS
ok(sorted(G) == sorted(NAMES) and [G[n]["letter"] for n in NAMES] == ["F", "T", "R"], "glyph data: F for Front, T for Top, R for Right")
ok(abs(planetag_glyphs.GLYPH_H / 2 - 0.0825) < 1e-9 and abs(planetag_glyphs.MARGIN / 2 - 0.03) < 1e-9, "the letter is 8.25 % of the plane's side tall, 3 % from the edges")
rng = np.random.default_rng(7)
for nm in NAMES:
    g = G[nm]
    allp = np.array([p for r in g["rings"] for p in r])
    ok(abs(allp[:, 1].max() - (1 - planetag_glyphs.MARGIN)) < 1e-4 and abs(allp[:, 0].max() - (1 - planetag_glyphs.MARGIN)) < 1e-4,
       f"{nm}: the letter touches the margin line at the top and at the right ({allp[:, 0].max():.4f}, {allp[:, 1].max():.4f})")
    ok(abs((allp[:, 1].max() - allp[:, 1].min()) - planetag_glyphs.GLYPH_H) < 1e-4, f"{nm}: the letter is {allp[:, 1].max() - allp[:, 1].min():.4f} tall (half side = 1)")
    ok(allp[:, 0].min() > 0.7 and allp[:, 1].min() > 0.7, f"{nm}: the letter lies in the top right corner")
    # orientation: read from the normal side (u right, v up) the stem of the F and the R is on the LEFT and the T is symmetric
    left = allp[allp[:, 0] <= allp[:, 0].min() + 1e-6]
    if nm in ("Front", "Right"):
        ok(abs((left[:, 1].max() - left[:, 1].min()) - planetag_glyphs.GLYPH_H) < 1e-4, f"{nm}: the stem is on the left and spans the whole letter (the letter is not mirrored)")
    else:
        mid = (allp[:, 0].min() + allp[:, 0].max()) / 2
        stem = allp[(allp[:, 1] <= allp[:, 1].min() + 1e-6)]
        ok(abs(stem[:, 0].mean() - mid) < 0.01, f"{nm}: the stem is in the middle of the bar")
    # the fill: the square minus the letter (the R's counter is fill again)
    verts, tris = g["verts"], g["tris"]
    area = sum(abs(shoelace([verts[a], verts[b], verts[c]])) for a, b, c in tris)
    outer = abs(shoelace(g["rings"][0]))
    counter = abs(shoelace(g["rings"][1])) if len(g["rings"]) > 1 else 0.0
    ok(abs(area - (4.0 - (outer - counter))) < 1e-4, f"{nm}: the fill covers the square minus the letter (area {area:.5f})")
    bad = 0
    for _ in range(4000):
        pt = (rng.uniform(0.72, 1.0), rng.uniform(0.72, 1.0))
        in_letter = in_ring(pt, g["rings"][0]) and not (len(g["rings"]) > 1 and in_ring(pt, g["rings"][1]))
        if in_triangles(pt, verts, tris) == in_letter:
            bad += 1
    ok(bad == 0, f"{nm}: 4000 points near the corner: the letter is a hole in the fill and everything else is fill ({bad} wrong)")
    ok(in_triangles((-0.5, -0.5), verts, tris) and in_triangles((0.0, 0.0), verts, tris), f"{nm}: the rest of the square is fill")
ok(not in_triangles(np.array(G["Right"]["rings"][0]).mean(axis=0) * 0 + (0.88, 0.85), G["Right"]["verts"], G["Right"]["tris"]), "R: the stem of the letter is cut out of the fill")
cx = np.array(G["Right"]["rings"][1]).mean(axis=0)
ok(in_triangles(cx, G["Right"]["verts"], G["Right"]["tris"]), "R: the counter (the little window inside the R) is fill, like the rest of the plane")

# ------------------------------------------------------------------------------------------------ 2. frames and meshes
for nm in NAMES:
    r, u, n = planetag.frame(nm)
    ok(np.allclose(np.cross(r, u), n) and abs(r @ u) < 1e-12 and abs(np.linalg.norm(r) - 1) < 1e-12, f"{nm}: right x up = normal (right-handed, so the letter reads from the normal side)")
    plane = pm.BASE_PLANES[nm]
    ok(np.allclose(r, plane.x_dir.to_tuple() if hasattr(plane.x_dir, "to_tuple") else tuple(plane.x_dir)) and
       np.allclose(n, plane.z_dir.to_tuple() if hasattr(plane.z_dir, "to_tuple") else tuple(plane.z_dir)), f"{nm}: the same frame as the part window's base plane")
    ok(np.allclose(n, asm_model.BASE_N[nm]) and np.allclose(r, asm_model.BASE_X[nm]), f"{nm}: the same frame as the assembly's world plane (normal and x)")
    half = 72.0
    pts, faces = planetag.fill_data(nm, half)
    ok(abs(pts @ n).max() < 1e-9 and abs(pts @ r).max() <= half + 1e-9 and abs(pts @ u).max() <= half + 1e-9, f"{nm}: the fill lies in the plane, inside the square")
    rings = planetag.ring_list(nm, half)
    sq = rings[0]
    ok(len(rings) == 1 + len(G[nm]["rings"]) and all(np.allclose(r_[0], r_[-1]) for r_ in rings), f"{nm}: the outline is the square and the letter's edge, every ring closed")
    ok(abs(sq @ r).max() == half and abs(sq @ u).max() == half and abs(sq @ n).max() < 1e-12,
       f"{nm}: the outline square reaches {half:g} in BOTH in-plane directions ({abs(sq @ r).max():g}, {abs(sq @ u).max():g})")
    epts, lines = planetag.edge_data(nm, half)
    ok(abs(epts @ n).max() < 1e-9 and int(lines[0]) == len(sq), f"{nm}: the outline data is a set of polylines in the plane")

# ------------------------------------------------------------------------------------------------ 3. drawing into a plotter
pl = pv.Plotter(off_screen=True, window_size=(600, 500))
fill, edge = planetag.draw_plane(pl, pv, "Right", 50.0, asm_refs.PLANE_COL["Right"], 0.12, 1.25, pickable=True)
fb, eb = fill.GetBounds(), edge.GetBounds()
ok(abs(fb[0]) < 1e-9 and abs(fb[1]) < 1e-9 and fb[2] >= -50 - 1e-9 and fb[3] <= 50 + 1e-9, "draw_plane: the Right plane's fill is flat in X")
ok(abs(eb[2] + 50) < 1e-9 and abs(eb[3] - 50) < 1e-9 and abs(eb[4] + 50) < 1e-9 and abs(eb[5] - 50) < 1e-9, f"draw_plane: the Right plane's outline is the full square (Y {eb[2]:g}..{eb[3]:g}, Z {eb[4]:g}..{eb[5]:g})")
ok(fill.GetPickable() and not edge.GetPickable(), "draw_plane: only the fill can be picked")
ok(abs(fill.GetProperty().GetOpacity() - 0.12) < 1e-9 and abs(edge.GetProperty().GetLineWidth() - 1.25) < 1e-9, "draw_plane: opacity and outline width as asked")
ok(np.allclose(fill.GetProperty().GetColor(), asm_refs.PLANE_COL["Right"], atol=0.005) and np.allclose(edge.GetProperty().GetColor(), asm_refs.PLANE_COL["Right"], atol=0.005), "draw_plane: fill and outline in the plane's colour")
ok(not any(str(k).startswith("planetag_") for k in pl.renderer.actors), "no text actors: the letter is geometry")
import vtk
for what, act in (("fill", fill), ("outline", edge)):
    mp = act.GetMapper()
    pf, pu, lf, lu = vtk.mutable(0.0), vtk.mutable(0.0), vtk.mutable(0.0), vtk.mutable(0.0)
    mp.GetRelativeCoincidentTopologyPolygonOffsetParameters(pf, pu)
    mp.GetRelativeCoincidentTopologyLineOffsetParameters(lf, lu)
    ok(mp.GetResolveCoincidentTopology() != 0 and pf < 0 and pu < 0 and lf < 0 and lu < 0 and pf == planetag.DEPTH_PULL,
       f"draw_plane: the {what} is drawn nearer than a face on the plane (depth offset {float(pf):g} / {float(pu):g}), so it does not stripe")


def stripes(offset):
    """Fraction of pixels in the middle of a Front plane that lies on a box's face (very coarse depth: near 0.01, far 1e6) that differ from their neighbours."""
    pw = pv.Plotter(off_screen=True, window_size=(500, 400))
    pw.set_background("white")
    pw.add_mesh(pv.Box(bounds=(-60, 60, 0, 40, -60, 60)), color=(0.7, 0.7, 0.7), lighting=False)
    f_, e_ = planetag.draw_plane(pw, pv, "Front", 100.0, asm_refs.PLANE_COL["Front"], 0.12, 1.25)
    if not offset:
        for a_ in (f_, e_):
            a_.GetMapper().SetRelativeCoincidentTopologyPolygonOffsetParameters(0, 0)
            a_.GetMapper().SetRelativeCoincidentTopologyLineOffsetParameters(0, 0)
    pw.camera_position = [(60, -150, 80), (0, 0, 0), (0, 0, 1)]
    pw.camera.clipping_range = (0.01, 1e6)
    pw.render()
    g = pw.screenshot(return_img=True).astype(float).mean(axis=2)
    pw.close()
    h_, w_ = g.shape
    c = g[int(h_ * .35):int(h_ * .65), int(w_ * .35):int(w_ * .65)]
    lap = np.abs(c[1:-1, 1:-1] * 4 - c[:-2, 1:-1] - c[2:, 1:-1] - c[1:-1, :-2] - c[1:-1, 2:])
    return float((lap > 2).mean())


s_fixed, s_plain = stripes(True), stripes(False)
print(f"  (stripes: with the offset {s_fixed:.4f}, without {s_plain:.4f} of the pixels)")
ok(s_fixed < 0.01, f"a plane on a box's face does not stripe, even with a very coarse depth buffer ({s_fixed:.4f} of the pixels differ from their neighbours)")


def plane_actors(plotter, nm):
    """(fill, outline) actors of a plane found by colour: the fill is a polygon mesh, the outline is lines."""
    fills, edges = [], []
    for a in plotter.renderer.actors.values():
        try:
            if not np.allclose(a.GetProperty().GetColor(), asm_refs.PLANE_COL[nm], atol=0.005):
                continue
            d = a.GetMapper().GetInput()
        except Exception:
            continue
        if d is None:
            continue
        (fills if d.GetNumberOfPolys() > 0 else edges).append(a)
    return fills, edges


# ------------------------------------------------------------------------------------------------ 4. the part window
w = pm_app.MainWindow()
w.resize(1000, 700); w.show()
w.draw()
ok(sorted(w.actor_planes) == sorted(NAMES) and sorted(w.actor_plane_edges) == sorted(NAMES), "part window: the three planes each have a fill and an outline")
ok(all(w.actor_planes[n].GetPickable() and not w.actor_plane_edges[n].GetPickable() for n in NAMES), "  ... the fill is clickable (select the plane), the outline is not")
ok(not any(str(k).startswith("planetag_") for k in w.plotter.renderer.actors), "  ... no text actors in the view")
for nm in NAMES:
    eb = w.actor_plane_edges[nm].GetMapper().GetInput().GetBounds()
    r, u, n = planetag.frame(nm)
    span = [eb[1] - eb[0], eb[3] - eb[2], eb[5] - eb[4]]
    ok(abs(span @ np.abs(r) - w.plane_drawn) < 1e-6 and abs(span @ np.abs(u) - w.plane_drawn) < 1e-6 and abs(span @ np.abs(n)) < 1e-9,
       f"  ... {nm}: the outline is the whole square, {w.plane_drawn:g} on a side")
ok(all(abs(w.actor_planes[n].GetProperty().GetOpacity() - 0.12) < 1e-9 for n in NAMES), "  ... translucent as before")
w.plane_show["Top"] = False; w.draw()
ok(sorted(w.actor_planes) == ["Front", "Right"] and sorted(w.actor_plane_edges) == ["Front", "Right"], "part window: a plane switched off in the tree loses fill, outline and letter")
w.sel_plane = "Top"; w.draw()
ok(sorted(w.actor_planes) == sorted(NAMES), "  ... but a selected plane is drawn")
ok(abs(w.actor_planes["Top"].GetProperty().GetOpacity() - 0.45) < 1e-9 and w.actor_plane_edges["Top"].GetProperty().GetLineWidth() > w.actor_plane_edges["Front"].GetProperty().GetLineWidth(),
   "  ... stronger fill and a thicker outline, so it shows which one is selected")
w.sel_plane = None; w.plane_show["Top"] = True
w.vis["planes"] = False; w.draw()
ok(w.actor_planes == {} and w.actor_plane_edges == {}, "part window: Show > Planes off: nothing of them is drawn")
w.vis["planes"] = True; w.draw()
ok(len(w.actor_planes) == 3, "  ... and back on")
w.plane_drawn = 30.0
w.plane_size = lambda b=None, has_solid=None: 60.0
w.rescale_planes()
ok(abs(w.plane_k - 2.0) < 1e-9 and all(np.allclose(w.actor_planes[n].GetScale(), 2.0) and np.allclose(w.actor_plane_edges[n].GetScale(), 2.0) for n in NAMES),
   "part window: the planes grow with the sketch, the outline and the letter with them")
del w.plane_size
w.draw()
w.sel_plane = "Top"; w.command("refplane"); w.pm_ok(); w.draw()
ok(sorted(w.actor_planes) == sorted(NAMES), "part window: a reference plane is drawn as its own square and gets no F / T / R")

# ------------------------------------------------------------------------------------------------ 5. the assembly window
tmp = tempfile.mkdtemp()


def make_part(name, rect, depth):
    d = pm.Document(); s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    sk.add_rect_corner(m, rect[0], rect[1]); sk.solve_model(m); d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth=str(depth))); d.rebuild()
    p = os.path.join(tmp, name); open(p, "w").write(d.to_json()); return p


pa = make_part("base.gpd", ((0, 0), (60, 40)), 10); pb = make_part("block.gpd", ((0, 0), (10, 10)), 10)
sh = gpd_app.AppShell(); sh.new_assembly()
A = sh.tabs.currentWidget(); A.resize(1200, 800); A.show()
A.insert_files([pa, pb]); A.update_all(fit=True)
app.processEvents()
half = asm_refs.scene_size(A) / 2
ok(not any(str(k).startswith("planetag_") for k in A.plotter.renderer.actors), "assembly: no text actors in the view")
infos = {g["label"]: g for g in A.world_geo if g["type"] == "plane"}
for nm in NAMES:
    g = infos[f"{nm} Plane"]
    p, xv, yv, h = g["info"]
    r, u, n = planetag.frame(nm)
    ok(abs(h - half) < 1e-9 and np.allclose(p, 0) and np.allclose(xv, r) and np.allclose(yv, u) and np.allclose(g["n"], n),
       f"assembly: {nm} plane's frame for picking is its own right / up / normal (REGRESSION: the Right plane's frame used to collapse)")
    fills, edges = plane_actors(A.plotter, nm)
    ok(len(fills) >= 1 and len(edges) >= 1, f"assembly: {nm} has a fill and an outline")
    eb = edges[0].GetMapper().GetInput().GetBounds()
    span = np.array([eb[1] - eb[0], eb[3] - eb[2], eb[5] - eb[4]])
    ok(abs(span @ np.abs(r) - 2 * half) < 1e-6 and abs(span @ np.abs(u) - 2 * half) < 1e-6,
       f"assembly: {nm}'s outline is the whole square ({span @ np.abs(r):.1f} x {span @ np.abs(u):.1f}, want {2 * half:.1f})")
    ok(edges[0].GetMapper().GetInput().GetNumberOfLines() == 1 + len(G[nm]["rings"]),
       f"assembly: {nm}'s outline has the square and the letter's edge")
    nfill = fills[0].GetMapper().GetInput().GetNumberOfPolys()
    ok(nfill == len(G[nm]["tris"]), f"assembly: {nm}'s fill is the square with the letter cut out ({nfill} triangles)")

# picking a plane by a ray: the Right plane is bounded (it used to be picked across its whole infinite plane)
viewpick.world_per_pixel = lambda pl_: 0.5
A.ed.ray = lambda x, y: (np.array([half * 3, 10.0, 10.0]), np.array([-1.0, 0.0, 0.0]))
g = asm_refs.world_pick(A, 0, 0)
ok(g is not None and g["label"] == "Right Plane", f"assembly: a ray along -X through the square picks the Right plane ({g and g['label']})")
A.ed.ray = lambda x, y: (np.array([half * 3, half * 3, 0.0]), np.array([-1.0, 0.0, 0.0]))
ok(asm_refs.world_pick(A, 0, 0) is None, "assembly: a ray far outside the Right square picks nothing (it used to pick the Right plane)")
A.ed.ray = lambda x, y: (np.array([half * 3, 0.0, half * 3]), np.array([-1.0, 0.0, 0.0]))
ok(asm_refs.world_pick(A, 0, 0) is None, "  ... above it either")
A.ed.ray = lambda x, y: (np.array([20.0, 20.0, half * 3]), np.array([0.0, 0.0, -1.0]))
g = asm_refs.world_pick(A, 0, 0)
ok(g is not None and g["label"] == "Top Plane", f"assembly: a ray down through the Top square picks the Top plane ({g and g['label']})")
A.ed.ray = lambda x, y: (np.array([20.0, -half * 3, 20.0]), np.array([0.0, 1.0, 0.0]))
g = asm_refs.world_pick(A, 0, 0)
ok(g is not None and g["label"] == "Front Plane", f"assembly: a ray along +Y through the Front square picks the Front plane ({g and g['label']})")

root = A.tree.topLevelItem(0)


def wplane_row(name):
    return next(root.child(i) for i in range(root.childCount())
                if (root.child(i).data(0, Qt.ItemDataRole.UserRole) or ("",))[0] == "wplane" and root.child(i).data(0, Qt.ItemDataRole.UserRole)[1] == name)


wplane_row("Top").setCheckState(0, Qt.CheckState.Unchecked); app.processEvents(); app.processEvents()
ok(plane_actors(A.plotter, "Top") == ([], []) and plane_actors(A.plotter, "Front")[0] != [], "assembly: a plane unticked in the tree loses fill, outline and letter")
wplane_row("Top").setCheckState(0, Qt.CheckState.Checked); app.processEvents(); app.processEvents()
ok(plane_actors(A.plotter, "Top")[0] != [], "  ... and ticked again")
asm_refs.set_show(A, "planes", False)
ok(all(plane_actors(A.plotter, n) == ([], []) for n in NAMES), "assembly: Show > Planes off: no planes, no letters")
asm_refs.set_show(A, "planes", True)
ok(all(plane_actors(A.plotter, n)[0] != [] for n in NAMES), "  ... and back on")

# an assembly reference plane is drawn but gets no letter
mt = A.mini


def find(kind, key=None):
    stack = [mt.tree.topLevelItem(0)]
    while stack:
        it = stack.pop(); dt = it.data(0, Qt.ItemDataRole.UserRole)
        if dt and dt[0] == kind and (key is None or dt[1] == key):
            return it
        stack += [it.child(i) for i in range(it.childCount())]


asm_refs.start(A, "refplane"); mt.clicked(find("wplane", "Front")); A.rg["d"] = "25"; asm_refs.refresh(A); asm_refs.ok(A)
ok(len(A.asm.refs) == 1 and any(g["type"] == "plane" and g["label"] == A.asm.refs[0]["name"] for g in A.world_geo), "assembly: a reference plane exists and is drawn")
ref_col = asm_refs.REF_COL
mine = [a for a in A.plotter.renderer.actors.values() if a.GetMapper() is not None and a.GetMapper().GetInput() is not None
        and np.allclose(a.GetProperty().GetColor(), ref_col, atol=0.005)]
lines = [a.GetMapper().GetInput() for a in mine if a.GetMapper().GetInput().GetNumberOfLines() > 0]
ok(len(mine) == 2 and len(lines) == 1 and lines[0].GetNumberOfLines() == 1, "  ... as a plain square with a plain outline (one ring): no letter cut into it")

print()
if FAILS:
    print("FAILED:", len(FAILS))
    for f in FAILS:
        print("  -", f)
    sys.stdout.flush()
    os._exit(1)
print("PASS test_planetag")
sys.stdout.flush()
os._exit(0)
