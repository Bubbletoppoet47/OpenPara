"""Visualize: Roll in Camera details (VIS-8).
The maths (render_scene.py: camera_frame, camera_roll, set_camera_roll, path_cameras with roll): 0 is a level horizon for every up direction and for a straight-down view, + turns the
camera clockwise, a roll written is the roll read back, a stored up vector that is not square to the line of sight still reads right, the video path turns the roll the short way.
Then the window: the Roll row sits between Looks at and Field of view, a typed roll goes into the camera (position and aim untouched), the box shows the camera's roll when it is
selected, a camera moved by its boxes or dragged keeps its roll (a roll with more decimals than the box is not rounded by it), the roll of a camera that is looked through reaches the
3D view, the setting is saved and opened again, and the video path cache sees a roll."""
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
import pm_model as pm, sk_tools as sk, render_studio as st, render_scene as rs


def ok(cond, what):
    assert cond, what
    print("ok  ", what)


def close(a, b, tol=1e-6):
    return abs(a - b) < tol


# ---------------------------------------------------------------- the maths, with no window
lo, hi = np.array([0.0, 0.0, 0.0]), np.array([60.0, 20.0, 40.0])
for up in ("+Z", "-Z", "+Y", "-Y", "+X", "-X"):
    for nm, dr in rs.PRESET_VIEWS.items():
        c = rs.view_camera(lo, hi, dr, name=nm, up=up)
        ok(abs(rs.camera_roll(c, up)) < 1e-6, f"up {up}, the {nm} view: roll 0 (level)")
        for deg in (30.0, -75.5, 145.0):
            rs.set_camera_roll(c, deg, up)
            ok(close(rs.camera_roll(c, up), deg, 1e-6), f"up {up}, {nm}: roll {deg} written is read back")
            if deg == 30.0:
                f, u, r = rs.camera_frame(c["origin"], c["target"], up)
                cu = np.array(c["up"], float)
                ok(close(float(cu @ f), 0.0, 1e-9) and close(float(np.linalg.norm(cu)), 1.0, 1e-9), "its up vector is a unit vector square to the line of sight")

# the sign: looking along +Y with Z up, the right of the picture is +X; + turns the camera clockwise, so its up leans to the right
c = {"origin": [0.0, -100.0, 0.0], "target": [0.0, 0.0, 0.0], "up": [0, 0, 1], "fov": 35.0}
rs.set_camera_roll(c, 30.0)
ok(c["up"][0] > 0.49 and c["up"][2] > 0.86, f"+30 degrees leans the up vector to the right (+X): {np.round(c['up'], 3)}")
rs.set_camera_roll(c, -30.0)
ok(c["up"][0] < -0.49, "-30 degrees leans it to the left")
rs.set_camera_roll(c, 180.0)
ok(c["up"][2] < -0.99 and close(abs(rs.camera_roll(c)), 180.0, 1e-6), "180 degrees is upside down")

# an up vector that is not square to the line of sight (what a dragged camera keeps) reads the same as its square part
c = {"origin": [0.0, -100.0, 50.0], "target": [0.0, 0.0, 0.0], "up": [0, 0, 1], "fov": 35.0}
ok(close(rs.camera_roll(c), 0.0, 1e-9), "an up of (0, 0, 1) looking down at an angle: roll 0")
c["up"] = [0.3, 0.2, 1.0]
r1 = rs.camera_roll(c)
c["up"] = [0.3 * 7, 0.2 * 7, 1.0 * 7]
ok(close(r1, rs.camera_roll(c), 1e-9) and abs(r1) > 5.0, f"the length of the up vector does not matter ({r1:.2f} degrees)")

# straight down there is no horizon: the picture is drawn with +Y up, as the Top view is
c = {"origin": [0.0, 0.0, 100.0], "target": [0.0, 0.0, 0.0], "up": [0, 0, 1], "fov": 35.0}
rs.set_camera_roll(c, 0.0)
ok(close(c["up"][1], 1.0, 1e-9), "looking straight down, roll 0 has +Y up in the picture")
rs.set_camera_roll(c, 40.0)
ok(close(rs.camera_roll(c), 40.0, 1e-9), "and a roll of 40 reads back")
c = {"origin": [5.0, 5.0, 5.0], "target": [5.0, 5.0, 5.0], "up": [0, 0, 1], "fov": 35.0}
ok(rs.camera_roll(c) == 0.0 and rs.set_camera_roll(c, 30.0) is None and c["up"] == [0, 0, 1], "a camera that looks at its own position has no roll, and is left alone")

# the video path turns the roll
A = rs.view_camera(lo, hi, rs.PRESET_VIEWS["Iso"], name="A")
B = rs.view_camera(lo, hi, rs.PRESET_VIEWS["Front"], name="B")
fr = rs.path_cameras([A, B], 11, curved=False)
ok(all(abs(rs.camera_roll(f_)) < 1e-6 for f_ in fr), "two level cameras: every frame of the video is level")
rs.set_camera_roll(B, 30.0)
fr = rs.path_cameras([A, B], 11, curved=False)
rolls = [rs.camera_roll(f_) for f_ in fr]
ok(close(rolls[0], 0.0, 1e-6) and close(rolls[-1], 30.0, 1e-6) and close(rolls[5], 15.0, 1e-6), f"0 -> 30: the video's roll goes 0, 15 half way, 30: {rolls[0]:.1f} {rolls[5]:.1f} {rolls[-1]:.1f}")
ok(all(rolls[i] <= rolls[i + 1] + 1e-9 for i in range(10)), "and never goes back")
rs.set_camera_roll(A, 170.0)
rs.set_camera_roll(B, -170.0)
fr = rs.path_cameras([A, B], 11, curved=False)
ok(all(abs(rs.camera_roll(f_)) > 169.0 for f_ in fr), "170 -> -170 turns through 180 (20 degrees), not back through 0")
C = rs.view_camera(lo, hi, rs.PRESET_VIEWS["Right"], name="C")
rs.set_camera_roll(A, 10.0); rs.set_camera_roll(B, 20.0); rs.set_camera_roll(C, 30.0)
fr = rs.path_cameras([A, B, C], 401, curved=True)
mid = min(fr, key=lambda f_: np.linalg.norm(np.array(f_["origin"]) - np.array(B["origin"])))          # the frame at the middle camera (the speed is constant along the path, not in the parameter)
ok(close(rs.camera_roll(fr[0]), 10.0, 1e-6) and close(rs.camera_roll(mid), 20.0, 0.7) and close(rs.camera_roll(fr[-1]), 30.0, 1e-6), f"a curved path through three cameras passes their rolls: 10, {rs.camera_roll(mid):.2f} at the middle one, 30")

# ---------------------------------------------------------------- the window
tmp = tempfile.mkdtemp()
d = pm.Document(); s0 = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m_ = d.models[s0["id"]]
sk.add_rect_corner(m_, (0, 0), (60, 20)); sk.solve_model(m_); d.store_sketch(s0["id"])
d.add(pm.new_feature("extrude", sketch=s0["id"], depth="40")); d.rebuild()
pa = os.path.join(tmp, "plate.gpd"); open(pa, "w").write(d.to_json())
w = st.RenderStudio(); w.resize(1300, 850); w.open_any(pa); w.show()
for _ in range(8): app.processEvents()
P = w.proj
w.show_step("cameras"); w.fold_det.set_open(True); app.processEvents()
form = w.fold_det.form
labels = [form.itemAt(i, form.ItemRole.LabelRole).widget().text() for i in range(form.rowCount()) if form.itemAt(i, form.ItemRole.LabelRole) is not None
          and hasattr(form.itemAt(i, form.ItemRole.LabelRole).widget(), "text")]
ok(labels.index("Roll (deg)") == labels.index("Field of view (deg)") - 1 and any(t.startswith("Looks at") for t in labels[:labels.index("Roll (deg)")]), f"the Roll row is between Looks at and Field of view: {labels}")
ok(w.cam_roll.minimum() == -180 and w.cam_roll.maximum() == 180 and w.cam_roll.decimals() == 1 and w.cam_roll.width() == w.cam_fov.width(), "a -180..180 box with one decimal, as wide as the field of view")
ok("level" in w.cam_roll.toolTip(), "with a tooltip that says what 0 means")

w.cam_list.setCurrentRow(0); w.cam_selected(0)
c0, c1 = P["cameras"][0], P["cameras"][1]
ok(w.cam_roll.value() == 0.0, "a new camera shows roll 0")
o0, t0 = list(c0["origin"]), list(c0["target"])
w.cam_roll.setValue(15.0)
ok(close(rs.camera_roll(c0, P["up"]), 15.0, 1e-6), f"15 typed: the camera's roll is {rs.camera_roll(c0, P['up']):.4f}")
ok(np.allclose(c0["origin"], o0, atol=0.0051) and np.allclose(c0["target"], t0, atol=0.0051), "and its position and aim did not move (the boxes hold two decimals, as before)")
ok(close(rs.camera_roll(c1, P["up"]), 0.0, 1e-9), "the other camera is not touched")
w.cam_selected(1); ok(w.cam_roll.value() == 0.0, "selecting the other camera shows its roll, 0")
w.cam_selected(0); ok(w.cam_roll.value() == 15.0, "and back: 15")
w.cam_fov.setValue(40.0)
ok(close(rs.camera_roll(c0, P["up"]), 15.0, 1e-6), "a change of another box leaves the roll as it is")

# moved by its boxes or dragged: the roll stays
w.cam_o[0].setValue(c0["origin"][0] + 30.0)
ok(close(rs.camera_roll(c0, P["up"]), 15.0, 1e-6) and w.cam_roll.value() == 15.0, "the position typed: the roll stays 15")
w.cam_t[2].setValue(c0["target"][2] + 12.0)
ok(close(rs.camera_roll(c0, P["up"]), 15.0, 1e-6), "the aim typed: the roll stays 15")
for k, pos in ((("cam", 0), [150.0, -80.0, 60.0]), (("tgt", 0), [20.0, 5.0, 10.0])):
    w.apply_move(k, pos)
    ok(close(rs.camera_roll(c0, P["up"]), 15.0, 1e-6), f"the {'camera' if k[0] == 'cam' else 'target'} dragged: the roll stays 15")
c0["lock"] = False
w.apply_move(("cam", 0), [160.0, -90.0, 70.0])
ok(close(rs.camera_roll(c0, P["up"]), 15.0, 1e-6), "a camera without a target lock moved with its aim: the roll stays 15")
c0["lock"] = True
w.fill_move_fields(); ok(w.cam_roll.value() == 15.0, "the box follows a drag")
c1["lock"] = True
r_before = rs.camera_roll(c1, P["up"])
w.apply_move(("cam", 1), [90.0, -90.0, 90.0])
ok(close(r_before, 0.0, 1e-9) and close(rs.camera_roll(c1, P["up"]), 0.0, 1e-6), "a level camera dragged stays level")

# a roll that has more decimals than the box is kept
rs.set_camera_roll(c0, 12.3456, P["up"])
w.cam_selected(0)
ok(w.cam_roll.value() == 12.3, "12.3456 is shown as 12.3")
w.cam_fov.setValue(35.0)
ok(close(rs.camera_roll(c0, P["up"]), 12.3456, 1e-6), "and changing another box does not round it")
w.cam_o[1].setValue(c0["origin"][1] - 20.0)
ok(close(rs.camera_roll(c0, P["up"]), 12.3456, 1e-6), "nor does moving the camera")
w.cam_roll.setValue(12.4)
ok(close(rs.camera_roll(c0, P["up"]), 12.4, 1e-6), "typing 12.4 sets 12.4")

# a camera set from the current view shows the roll of the view
if w.pl is not None:
    w.pl.camera.position = (100.0, -120.0, 80.0); w.pl.camera.focal_point = (30.0, 10.0, 20.0)
    ru = np.array([0.2, 0.0, 1.0]); w.pl.camera.up = tuple(ru)
    w.cam_update()
    exp = rs.camera_roll({"origin": c0["origin"], "target": c0["target"], "up": list(ru)}, P["up"])
    ok(abs(exp) > 5.0 and close(w.cam_roll.value(), round(exp, 1), 0.051), f"Set from current view: the box shows the tilt of the view ({w.cam_roll.value():.1f}, the view's is {exp:.2f})")

    # looking through the camera: a roll typed reaches the 3D view
    w.cam_roll.setValue(0.0)
    w.view_cam = 0; w.cur_cam = 0; w.apply_camera(c0)
    ok(close(float(np.dot(np.array(w.pl.camera.up) / np.linalg.norm(w.pl.camera.up), np.array(c0["up"]))), 1.0, 1e-6), "looking through camera 0: the view's up is the camera's")
    w.cam_roll.setValue(25.0)
    up_view = np.array(w.pl.camera.up, float); up_view /= np.linalg.norm(up_view)
    ok(close(float(up_view @ np.array(c0["up"], float)), 1.0, 1e-6) and close(rs.camera_roll(c0, P["up"]), 25.0, 1e-6), "typing 25 while looking through it turns the view")
    w.view_cam = -1
else:
    print("NOTE no 3D view on this platform: Set from current view and the view following a typed roll were not checked")

# saved and opened again
rs.set_camera_roll(c0, 33.0, P["up"])
w.cam_selected(0)
w.pull_from_controls()
import json
text = json.dumps(P)
P2 = json.loads(text)
ok(close(rs.camera_roll(P2["cameras"][0], P2.get("up", "+Z")), 33.0, 1e-6), "the roll is in the saved project (the camera's up vector), nothing new in the file")
ok(all(set(c_.keys()) <= {"name", "origin", "target", "up", "fov", "pic", "anim", "lock"} for c_ in P2["cameras"]), f"a camera has the same keys as before: {sorted(set().union(*[c_.keys() for c_ in P2['cameras']]))}")

# an old project: a camera with no up at all, and one with a tilted up
P["cameras"][1].pop("up", None)
w.cam_selected(1); ok(w.cam_roll.value() == 0.0, "an old camera with no up shows 0")
P["cameras"][1]["up"] = [0.5, 0.0, 1.0]
w.cam_selected(1); ok(abs(w.cam_roll.value()) > 5.0, f"an old camera with a tilted up shows its tilt: {w.cam_roll.value():.1f}")

# the video path cache sees a roll
for c_ in P["cameras"]:
    c_["anim"] = True
rs.set_camera_roll(P["cameras"][0], 0.0, P["up"]); rs.set_camera_roll(P["cameras"][1], 0.0, P["up"])
fr0 = w.path_list()
ok(len(fr0) == 300 and all(abs(rs.camera_roll(f_, P["up"])) < 1e-6 for f_ in fr0), "the video path of two level cameras is level")
rs.set_camera_roll(P["cameras"][1], 30.0, P["up"])
fr1 = w.path_list()
ok(close(rs.camera_roll(fr1[-1], P["up"]), 30.0, 1e-6), "a roll given to the last camera is in the path at once (the cache sees it)")
w.shutdown()
print("visualize roll OK")
