"""Visualize: what the Previs 3D view draws besides the model, in Blender's look (VIS-5): the ground grid, the cameras with their targets, the sun, the spot light.
The builders (vis_glyphs.py: what each is made of, how big, where it points, never a dot) and the view that draws them (colours, never pickable, hidden in Preview, off when off)."""
import os, tempfile, math
_ud = os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()
open(os.path.join(_ud, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation"]}')
import addons
addons.NOT_RELEASED = ()
addons.startup()
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import numpy as np
from PyQt6.QtWidgets import QApplication, QMessageBox
app = QApplication([])
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
import pm_model as pm, sk_tools as sk, render_studio as st, vis_glyphs as vg

DIAG = 124.0
ORANGE, BLACK, DARK = vg.SEL_COL, vg.CAM_COL, vg.LIGHT_COL


def hexrgb(h):
    return tuple(round(int(h[i:i + 2], 16) / 255, 2) for i in (1, 3, 5))


def rgb(c):
    return tuple(round(float(x), 2) for x in (hexrgb(c) if isinstance(c, str) else c))


def pts_of(items):
    return np.vstack([np.asarray(m.points, float) for m, _ in items])


def no_dots(items, what):
    """no mesh of a helper has a vertex cell: a vertex is drawn as a point, and a ring made from bare points was the 'ton of dots' of the old spot light cone"""
    for m, kw in items:
        assert m.n_verts == 0, (what, "a mesh with vertex cells (it would be drawn as dots)", m.n_verts, m.n_points)


# ---------------------------------------------------------------- Blender's colours
assert vg.AXIS_RGB[0][0] > 0.9 and vg.AXIS_RGB[1][1] > 0.8 and vg.AXIS_RGB[2][2] > 0.5, "X red, Y green, Z blue"
assert vg.SEL_COL.lower() == "#ffaa40" and vg.CAM_COL.lower() == "#101010"

# ---------------------------------------------------------------- the camera
cam = {"name": "A", "origin": [-130.0, -155.0, 165.0], "target": [0.0, 0.0, 18.0], "up": [0, 0, 1], "fov": 30.0}
o = np.array(cam["origin"]); fw = np.array(cam["target"]) - o; L = np.linalg.norm(fw); fw /= L
rt = np.cross(fw, [0, 0, 1.0]); rt /= np.linalg.norm(rt); up = np.cross(rt, fw)
for sel in (False, True):
    g = vg.camera_glyph(cam, 16 / 9, DIAG, sel)
    no_dots(g, "camera")
    assert all(kw["color"] == (ORANGE if sel else BLACK) for _, kw in g), [kw["color"] for _, kw in g]
    filled = [m for m, _ in g if len(m.faces) > 0]
    assert len(filled) == (1 if sel else 0), "the little triangle is filled for the selected camera and open for the others"
    assert max(kw["line_width"] for m, kw in g if m.n_lines) == (2.3 if sel else vg.LINE)
    assert all("pickable" not in kw for _, kw in g)                              # the view adds them with pickable=False
g = vg.camera_glyph(cam, 16 / 9, DIAG, False)
P = np.asarray(g[0][0].points, float)
depth = min(3.0 * vg.CAM_SIZE * DIAG, 0.8 * L)
fr = vg.camera_frame(cam, 16 / 9, DIAG)
assert np.allclose(fr[0], o) and abs(fr[6] - depth) < 1e-9
corners = np.array(fr[5])
assert np.allclose((corners - o) @ fw, depth, atol=1e-6), "the picture frame is flat, at the pyramid's depth"
assert abs(np.abs((corners - o) @ up).max() - depth * math.tan(math.radians(15))) < 1e-6, "the field of view"
assert abs(np.abs((corners - o) @ rt).max() / np.abs((corners - o) @ up).max() - 16 / 9) < 1e-6, "the picture's shape"
assert depth <= 0.34 * DIAG
tri = np.array(vg.camera_triangle(cam, 16 / 9, DIAG))
assert ((tri - o) @ up).min() > np.abs((corners - o) @ up).max(), "the little triangle sits above the frame"
assert ((tri - o) @ fw).max() <= depth + 1e-6 and ((tri - o) @ fw).min() >= depth - 1e-6
near = dict(cam, target=list(o + fw * 20.0))
assert vg.camera_frame(near, 1.0, DIAG)[6] <= 0.8 * 20.0 + 1e-9, "a short way to the target: the pyramid never goes past it"
assert vg.camera_glyph(dict(cam, target=cam["origin"]), 1.0, DIAG, False) == []                        # no direction: nothing to draw
assert vg.camera_glyph(dict(cam, origin=[0, 0, 0], target=[0, 0, 50], up=[0, 0, 1]), 1.0, DIAG, False) == []
assert len(vg.camera_segments(cam, 16 / 9, DIAG)) == 4 + 4 + 3
lab = vg.camera_label(cam, DIAG)
assert np.linalg.norm(lab[0] - o) < 0.2 * DIAG and lab[1] == "A", "the name sits next to the camera"
assert vg.camera_label(dict(cam, lock=False), DIAG)[1] == "A  (free)", "a camera without a target lock says so"

# ---------------------------------------------------------------- the target
T = np.array(cam["target"])
tg = vg.target_glyph(o, T, DIAG, True)
no_dots(tg, "target")
cross = tg[0][0]
assert cross.n_lines == 3 and np.allclose(np.asarray(cross.points).mean(axis=0), T), "three short lines crossing at the target (Blender's plain axes)"
assert abs(np.linalg.norm(np.asarray(cross.points)[0] - T) - 0.05 * DIAG) < 1e-9
dash = np.asarray(tg[1][0].points, float)
assert np.allclose(dash[0], o) and np.linalg.norm(dash[-1] - o) <= np.linalg.norm(T - o) + 1e-6, "a dashed line from the camera towards its target"
assert tg[0][1]["color"] == ORANGE and vg.target_glyph(o, T, DIAG, False)[0][1]["color"] == BLACK
assert vg.target_glyph(o, o, DIAG, False)[1:] == [], "no dashes when the target is the camera"

# ---------------------------------------------------------------- the spot light
pos, tgt = np.array([150.0, -95.0, 115.0]), np.array([0.0, 0.0, 20.0])
aim = (tgt - pos) / np.linalg.norm(tgt - pos)
dist = np.linalg.norm(tgt - pos)
for cone in (10, 20, 45, 60, 80):
    clen, tc = vg.spot_beam_length(cone, DIAG, dist)
    assert abs(tc - math.tan(math.radians(cone))) < 1e-9, "the angle is always the real one"
    assert clen <= vg.SPOT_CONE * DIAG + 1e-9 and clen <= 0.9 * dist
    if cone <= 45:
        assert clen * tc <= 0.2 * DIAG + 1e-6, (cone, clen * tc)          # a wide angle is drawn shorter so it stays small
assert vg.spot_beam_length(80, DIAG, dist)[0] < vg.spot_beam_length(20, DIAG, dist)[0]
assert vg.spot_beam_length(20, DIAG, 5.0)[0] <= 4.5 + 1e-9, "never past the target"
view = vg.Basis((-300.0, -400.0, 250.0), (0.0, 0.0, 30.0))
sp = {"pos": list(pos), "target": list(tgt), "cone": 20.0}
spot = vg.spot_glyph(sp, DIAG, view, False, 2, 0.0)
no_dots(spot, "spot")
assert all(kw["color"] != ORANGE for _, kw in spot) and vg.spot_glyph(sp, DIAG, view, True, 2, 0.0)[0][1]["color"] == ORANGE
clen, tc = vg.spot_beam_length(20, DIAG, dist)
ring_end = [m for m, kw in spot if m.n_lines and m.n_points == 73 and abs(kw.get("line_width", 0) - vg.LINE) < 1e-9][0]
Pr = np.asarray(ring_end.points, float)
assert np.allclose(((Pr - pos) @ aim), clen, atol=1e-6), "the cone's end is a circle across the axis at the cone's length"
assert abs(np.linalg.norm((Pr - pos) - np.outer((Pr - pos) @ aim, aim), axis=1).max() / clen - tc) < 1e-6, "half-angle 20 degrees"
soft = [m for m, kw in spot if m.n_lines and m.n_points == 73 and m is not ring_end][0]
assert abs(np.linalg.norm((np.asarray(soft.points) - pos) - np.outer((np.asarray(soft.points) - pos) @ aim, aim), axis=1).max() / clen / tc - 0.85) < 1e-6, "the soft-edge ring"
sides = [m for m, kw in spot if m.n_lines == 2 and m.n_points == 4]
assert len(sides) == 1, "two silhouette lines of the cone as seen from here"
gl_pts = np.vstack([np.asarray(m.points) for m, kw in spot if m.n_lines and m.n_verts == 0])
assert abs(gl_pts[:, 2].min()) < 1e-6, "a line down to the ground (and a ring on it)"
assert vg.spot_glyph(dict(sp, target=sp["pos"]), DIAG, view, False) == []
assert len(vg.spot_segments(sp, DIAG)) > 20

# ---------------------------------------------------------------- the sun
cen = np.array([0.0, 0.0, 25.0]); v = np.array([-0.6, -0.5, 0.62]); v /= np.linalg.norm(v)
sun = vg.sun_glyph(cen, v, DIAG, view, 2, 0.0)
no_dots(sun, "sun")
S = vg.sun_position(cen, v, DIAG)
assert np.allclose(S, cen + v * 1.2 * DIAG)
rays = [m for m, kw in sun if m.n_lines == 12]
assert len(rays) == 1, "twelve rays"
dirline = [m for m, kw in sun if m.n_lines == 1 and m.n_points == 2 and abs(kw["line_width"] - vg.LINE) < 1e-9][0]
dp = np.asarray(dirline.points, float)
assert np.allclose(dp[0], S) and abs(np.linalg.norm(dp[1] - S) - 0.26 * DIAG) < 1e-9 and ((dp[1] - S) @ v) < 0, "a line in the direction the light travels"
assert all(kw["color"] in (DARK,) or isinstance(kw["color"], tuple) for _, kw in sun)

# ---------------------------------------------------------------- the move handles
b = vg.Basis((300.0, -400.0, 250.0), (0.0, 0.0, 30.0))
hd = vg.handles_glyph(np.array([10.0, 20.0, 30.0]), 40.0, b)
no_dots(hd, "handles")
cones = [m for m, kw in hd if m.n_points > 30 and m.n_lines == 0 and len(m.faces) > 4]
assert len(cones) == 3
arrow_cols = {tuple(round(c, 2) for c in kw["color"]) for m, kw in hd if m.n_lines == 1 and m.n_points == 2}
assert arrow_cols == {tuple(round(c, 2) for c in col) for col in vg.AXIS_RGB}, "arrows in the axes' own colours"
hot = vg.handles_glyph(np.array([10.0, 20.0, 30.0]), 40.0, b, active=1)
lighter = [kw["color"] for m, kw in hot if m.n_lines == 1 and m.n_points == 2 and kw["line_width"] > 3.0]
assert len(lighter) == 1 and lighter[0][0] > vg.AXIS_RGB[1][0], "the part under the mouse is lighter"
assert vg.handle_size(b, 30) > 0 and abs(vg.handle_size(vg.Basis((0, -200, 0), (0, 0, 0)), 30) / vg.handle_size(vg.Basis((0, -400, 0), (0, 0, 0)), 30) - 0.5) < 1e-9, "the same on screen at any zoom"

# ---------------------------------------------------------------- the ground grid
for d in (2.0, 17.0, 124.0, 900.0, 25000.0):
    s_ = vg.grid_step(d)
    assert abs(math.log10(s_) - round(math.log10(s_))) < 1e-9 or abs(math.log10(s_ / 2) - round(math.log10(s_ / 2))) < 1e-9 or abs(math.log10(s_ / 5) - round(math.log10(s_ / 5))) < 1e-9, (d, s_)
    assert 0.4 < s_ / (d / 8.0) < 2.6
gi, step = vg.grid_items(np.array([10.0, 20.0, 30.0]), DIAG, 2, 5.0)
no_dots(gi, "grid")
allp = pts_of(gi)
assert np.allclose(allp[:, 2], 5.0, atol=0.01 * DIAG), "the grid lies on the ground (across Z at its height)"
assert len(gi) == 4 + 2, "four bands that fade away, and the two axes"
axes = [kw["color"] for m, kw in gi[-2:]]
assert axes[0][0] > axes[0][1] and axes[1][1] > axes[1][0], "X red, Y green"
gy, _ = vg.grid_items(np.array([0.0, 0.0, 0.0]), DIAG, 1, -3.0, -1.0)
yp = pts_of(gy)
assert np.abs(yp[:, 1] + 3.0).max() < 0.01 * DIAG, "with Y up the grid lies across Y"
gy_axes = [kw["color"] for m, kw in gy[-2:]]
assert gy_axes[0][0] > gy_axes[0][2] and gy_axes[1][2] > gy_axes[1][0], "with Y up the axes on the ground are X (red) and Z (blue)"

# ---------------------------------------------------------------- the view that draws them
tmp = tempfile.mkdtemp()
d = pm.Document(); sk0 = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m_ = d.models[sk0["id"]]
sk.add_rect_corner(m_, (0, 0), (60, 20)); sk.solve_model(m_); d.store_sketch(sk0["id"])
d.add(pm.new_feature("extrude", sketch=sk0["id"], depth="40")); d.rebuild()
pa = os.path.join(tmp, "plate.gpd"); open(pa, "w").write(d.to_json())
w = st.RenderStudio(); w.open_any(pa)
w.cam_add_preset(); w.cam_add_preset(); w.cam_add_preset()
assert len(w.proj["cameras"]) >= 3
w.set_mode("previs")


def actors():
    return list(w.pl.renderer.actors.values())


def of_color(items, col):
    return sum(1 for m, kw in items if rgb(kw["color"]) == rgb(col) and kw.get("lighting") is False)


w.proj["sun"]["on"] = True; w.proj["spot"]["on"] = True
w.proj["spot"]["pos"] = [60.0, -40.0, 70.0]; w.proj["spot"]["target"] = [30.0, 10.0, 20.0]
w.sel = ("cam", 1); w.cur_cam = 1; w.draw_scene()
n = len(w.proj["cameras"])
items, labels = w.helper_items()
no_dots(items, "the view's helpers")
assert of_color(items, ORANGE) == 4, "the selected camera: pyramid and frame, the filled triangle, its outline, and its target cross: " + str(of_color(items, ORANGE))
assert [t for _p, t, c in labels].count("Sun") == 1 and [t for _p, t, c in labels].count("Spot light") == 1 and sum(1 for _p, t, c in labels if t in {c_["name"] for c_ in w.proj["cameras"]}) == n
sel_label = [c for _p, t, c in labels if t == w.proj["cameras"][1]["name"]][0]
assert sel_label == vg.SEL_TEXT, "the selected camera's name is orange"
named = [k for k in w.pl.renderer.actors if k.startswith("vh") or k.startswith("vl")]
assert len(named) == len(items) + len(labels) and len(w.helper_names) == len(named), "every helper is a named actor"
# nothing but the model is pickable: a click or the turn-about-the-model never lands on a marker
pick = [a for a in actors() if hasattr(a, "GetPickable") and a.GetPickable()]
assert len(pick) == len(w.bodies), (len(pick), len(w.bodies))
# the handles are on their own layer above the model
assert len(w.top.actors) > 0 and w.top.ren.GetLayer() == 1 and w.pl.render_window.GetNumberOfLayers() >= 2
w.cur_cam = 0; w.sel = ("cam", 0); w.draw_scene(); items, labels = w.helper_items(); assert of_color(items, ORANGE) == 4
# the selected spot light is orange, with its aim; off is off
w.sel = ("spot",); w.draw_scene(); items, labels = w.helper_items()
assert of_color(items, ORANGE) == 5 and of_color(items, BLACK) >= 3 * n, "the spot light selected: orange, with its aim point; the cameras black"
w.proj["sun"]["on"] = False; w.proj["spot"]["on"] = False; w.sel = ("cam", 0); w.draw_scene(); items, labels = w.helper_items()
assert not any(t in ("Sun", "Spot light") for _p, t, c in labels) and not any(rgb(kw["color"]) == rgb(DARK) and m.n_points == 73 for m, kw in items)
# a spot light whose aim is its position, a camera with no direction: the view still draws
w.proj["spot"]["on"] = True; w.proj["spot"]["target"] = list(w.proj["spot"]["pos"])
w.proj["cameras"][2]["target"] = list(w.proj["cameras"][2]["origin"])
w.draw_scene(); items, labels = w.helper_items()
assert "Spot light" in [t for _p, t, c in labels] and w.proj["cameras"][2]["name"] not in [t for _p, t, c in labels]
# a camera without a target lock draws no target, and says so
w.proj["cameras"][1]["lock"] = False; w.draw_scene(); items, labels = w.helper_items()
assert w.proj["cameras"][1]["name"] + "  (free)" in [t for _p, t, c in labels]
w.proj["cameras"][1]["lock"] = True
# a wide cone is drawn; Preview shows no helpers at all (and no handles)
w.proj["spot"]["target"] = [30.0, 10.0, 20.0]; w.proj["spot"]["cone"] = 80.0; w.proj["sun"]["on"] = True
w.draw_scene(); items, labels = w.helper_items(); assert any("Spot light" == t for _p, t, c in labels) and "Sun" in [t for _p, t, c in labels]
na = len(actors())
w.set_mode("preview"); w.draw_scene()
assert len(actors()) < na and w.helper_items() == ([], []) and not w.top.actors and not [k for k in w.pl.renderer.actors if k.startswith("vh")]
assert w.view_overlay.isHidden(), "the overlay (the axis a drag is locked to) is only there in Previs"
w.set_mode("previs"); w.draw_scene(); assert len(actors()) == na
assert not w.view_overlay.isHidden()
# the ground follows the up direction and the floor
w.proj["up"] = "+Z"; w.proj["floor"]["on"] = False; w.draw_scene()
lo, hi = w.model_bounds()
assert w.scene_info["ground"] == (2, 1.0, float(lo[2]))
assert w.proj["floor"]["auto"] is True, "a new project starts with the floor on Auto"
w.proj["floor"]["on"] = True; w.proj["floor"]["z"] = -7.5; w.draw_scene()
assert w.scene_info["ground"] == (2, 1.0, float(lo[2])) and w.proj["floor"]["z"] == float(lo[2]), "Auto: the floor is at the bottom of the model, whatever height was in the project"
w.proj["floor"]["auto"] = False; w.proj["floor"]["z"] = -7.5; w.draw_scene()
assert w.scene_info["ground"] == (2, 1.0, -7.5), "Auto off: the height is the person's"
w.proj["up"] = "-Y"; w.draw_scene()
assert w.scene_info["ground"][0] == 1 and w.scene_info["ground"][1] == -1.0
w.proj["up"] = "+Z"; w.proj["floor"]["on"] = False
w.shutdown()
print("visualize markers OK")
