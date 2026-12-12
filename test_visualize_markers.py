"""Visualize: the cameras, the sun and the spot light of the Previs 3D view (small, solid, simple; VIS-3).
The builders (what each is made of, how big, where it points) and the view that draws them (colours, never pickable, hidden in Preview, off when off)."""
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
import pm_model as pm, sk_tools as sk, render_studio as st

DIAG = 124.0
ORANGE, BLUE, YELLOW, AMBER = st.CAM_SEL_COL, st.CAM_COL, st.SUN_COL, st.SPOT_COL


def pts_of(parts):
    return np.vstack([np.asarray(m.points, float) for m, _ in parts])


def hexrgb(h):
    return tuple(round(int(h[i:i + 2], 16) / 255, 2) for i in (1, 3, 5))


# ---------------------------------------------------------------- the camera
cam = {"name": "A", "origin": [-130.0, -155.0, 165.0], "target": [0.0, 0.0, 18.0], "up": [0, 0, 1], "fov": 30.0}
fw = (np.array(cam["target"]) - np.array(cam["origin"])); L = np.linalg.norm(fw); fw /= L
for sel in (False, True):
    parts = st.marker_camera(cam, 16 / 9, DIAG, sel)
    assert len(parts) == 5, len(parts)
    cols = [kw["color"] for _, kw in parts]
    assert cols[0] == cols[1] == cols[2] == (ORANGE if sel else BLUE), cols
    assert all("pickable" not in kw for _, kw in parts)                       # the view adds them with pickable=False
pyr = st.marker_camera(cam, 16 / 9, DIAG, False)[0][0]
o = np.array(cam["origin"])
P = np.asarray(pyr.points, float)
assert np.allclose(P[0], o), "the pyramid starts at the lens"
s = st.CAM_SIZE * DIAG
depth = 3.2 * s
along = (P[1:] - o) @ fw
assert np.allclose(along, depth, atol=1e-6), (along, depth)                   # the picture frame is flat, at the pyramid's depth
assert depth <= 0.36 * DIAG, depth                                            # about half of the first design (0.84 of the diagonal)
rt = np.cross(fw, [0, 0, 1.0]); rt /= np.linalg.norm(rt); up = np.cross(rt, fw)
half_w = np.abs((P[1:] - o) @ rt).max(); half_h = np.abs((P[1:] - o) @ up).max()
assert abs(half_h - depth * math.tan(math.radians(15))) < 1e-6 and abs(half_w / half_h - 16 / 9) < 1e-6, (half_w, half_h)   # the field of view and the picture's shape
allp = pts_of(st.marker_camera(cam, 16 / 9, DIAG, True))
ext = (allp - o) @ fw
assert ext.min() >= -1.01 * s and ext.max() <= depth + 1e-6, (ext.min(), ext.max())     # the body is behind the lens, the pyramid in front: it looks forward
assert ext.max() - ext.min() <= 0.5 * DIAG
# a short way to the target: the pyramid never goes past it
near = dict(cam, target=list(np.array(cam["origin"]) + fw * 20.0))
Pn = np.asarray(st.marker_camera(near, 1.0, DIAG, False)[0][0].points, float)
assert ((Pn[1:] - o) @ fw).max() <= 0.85 * 20.0 + 1e-6
# no direction -> nothing to draw (the view skips it, with its label)
assert st.marker_camera(dict(cam, target=cam["origin"]), 1.0, DIAG, False) == []
assert st.marker_camera(dict(cam, origin=[0, 0, 0], target=[0, 0, 50], up=[0, 0, 1]), 1.0, DIAG, False) == []
lab = st.marker_camera_label(cam, DIAG)
assert np.linalg.norm(lab - o) < 1.5 * s, "the name sits next to the camera"

# ---------------------------------------------------------------- the sun
cen = np.array([0.0, 0.0, 25.0]); v = np.array([-0.6, -0.5, 0.62]); v /= np.linalg.norm(v)
sun = st.marker_sun(cen, v, DIAG)
assert [kw["color"] for _, kw in sun] == [YELLOW] * 3
S = cen + v * 1.3 * DIAG
ball = sun[0][0]
assert np.allclose(np.asarray(ball.center), S, atol=1e-6) and abs(ball.bounds[1] - ball.bounds[0] - 2 * st.SUN_RADIUS * DIAG) < 0.5
arrow = np.asarray(sun[2][0].points, float)
assert ((arrow.mean(axis=0) - S) @ v) < 0, "the arrow goes from the sun toward the model"
assert np.linalg.norm(arrow - S, axis=1).max() <= (1.5 * st.SUN_RADIUS + st.SUN_ARROW + 0.02) * DIAG, "about half the old 0.5 x diagonal arrow, plus the disc"
along = (arrow - S) @ (-v)
assert along.max() - along.min() <= (st.SUN_ARROW + 0.01) * DIAG
assert sun[1][1]["opacity"] < 0.3, "the glow is faint"

# ---------------------------------------------------------------- the spot light
pos, tgt = np.array([150.0, -95.0, 115.0]), np.array([0.0, 0.0, 20.0])
aim = (tgt - pos) / np.linalg.norm(tgt - pos)
dist = np.linalg.norm(tgt - pos)
for cone in (10, 20, 45, 60, 80):
    clen, tc = st.spot_beam_length(cone, DIAG, dist)
    assert abs(tc - math.tan(math.radians(cone))) < 1e-9, "the angle is always the real one"
    assert clen <= 0.3 * DIAG + 1e-9 and clen <= 0.9 * dist
    if cone <= 45:
        assert clen * tc <= 0.2 * DIAG + 1e-6, (cone, clen * tc)           # a wide angle is drawn shorter so it stays small
assert st.spot_beam_length(80, DIAG, dist)[0] < st.spot_beam_length(20, DIAG, dist)[0]
assert st.spot_beam_length(20, DIAG, 5.0)[0] <= 4.5 + 1e-9, "never past the target"
spot = st.marker_spot(pos, tgt, 20, DIAG)
assert all(kw["color"] in (AMBER, "white") for _, kw in spot)
cone_mesh = [m for m, kw in spot if kw.get("opacity") == 0.16][0]
b = np.asarray(cone_mesh.points, float)
clen, tc = st.spot_beam_length(20, DIAG, dist)
assert np.allclose(np.abs((b - pos) @ aim).max(), clen, atol=1e-6)         # the cone starts at the lamp and points at the target
perp = np.linalg.norm((b - pos) - np.outer((b - pos) @ aim, aim), axis=1)
assert abs(perp.max() / clen - tc) < 1e-3, (perp.max() / clen, tc)          # half-angle 20 degrees
lamp = np.asarray(spot[0][0].points, float)
assert ((lamp.mean(axis=0) - pos) @ aim) < 0, "the lamp sits behind its lens"
assert max(np.linalg.norm(lamp - pos, axis=1)) <= 0.2 * DIAG
assert any(m.n_lines for m, kw in spot if m.n_lines and kw.get("line_width") == 1), "the ring and the line on to the target are thin lines"
assert st.marker_spot(pos, pos, 20, DIAG) == []
short = st.marker_spot(pos, pos + aim * 3.0, 20, DIAG)                      # a target right in front of the lamp: the cone stops short of it
assert short and np.abs((np.asarray(short[3][0].points, float) - pos) @ aim).max() <= 0.9 * 3.0 + 1e-3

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


def rgb_of(a):
    return tuple(round(float(x), 2) for x in a.GetProperty().GetColor())


def actors():
    return list(w.pl.renderer.actors.values())


def count(col):
    return sum(1 for a in actors() if hasattr(a, "GetProperty") and rgb_of(a) == hexrgb(col))


w.proj["sun"]["on"] = True; w.proj["spot"]["on"] = True
w.proj["spot"]["pos"] = [60.0, -40.0, 70.0]; w.proj["spot"]["target"] = [30.0, 10.0, 20.0]
w.cur_cam = 1; w.draw_scene()
n = len(w.proj["cameras"])
assert count(ORANGE) == 3, count(ORANGE)                                    # the selected camera: pyramid, its edges, the body
assert count(BLUE) == 3 * (n - 1), (count(BLUE), n)
assert count(YELLOW) == 3, count(YELLOW)                                    # the sun: disc, glow, arrow
assert count(AMBER) >= 5, count(AMBER)                                      # the spot light
w.cur_cam = 0; w.draw_scene(); assert count(ORANGE) == 3 and count(BLUE) == 3 * (n - 1)
# nothing but the model is pickable: a click or the turn-about-the-model never lands on a marker
pick = [a for a in actors() if hasattr(a, "GetPickable") and a.GetPickable()]
assert len(pick) == len(w.bodies), (len(pick), len(w.bodies))
# off is off
w.proj["sun"]["on"] = False; w.proj["spot"]["on"] = False; w.draw_scene()
assert count(YELLOW) == 0 and count(AMBER) == 0 and count(ORANGE) == 3
# a spot light whose target is its position, a camera with no direction: the view still draws
w.proj["spot"]["on"] = True; w.proj["spot"]["target"] = list(w.proj["spot"]["pos"])
w.proj["cameras"][2]["target"] = list(w.proj["cameras"][2]["origin"])
w.draw_scene(); assert count(AMBER) == 0 and count(BLUE) == 3 * (n - 2), (count(AMBER), count(BLUE))
# a wide cone is drawn (shorter), and Preview shows no markers at all
w.proj["spot"]["target"] = [30.0, 10.0, 20.0]; w.proj["spot"]["cone"] = 80.0; w.proj["sun"]["on"] = True
w.draw_scene(); assert count(AMBER) >= 5 and count(YELLOW) == 3
na = len(actors())
w.set_mode("preview"); w.draw_scene()
assert len(actors()) < na and count(YELLOW) == 0 and count(BLUE) == 0 and count(ORANGE) == 0
w.set_mode("previs"); w.draw_scene(); assert len(actors()) == na
w.shutdown()
print("visualize markers OK")
