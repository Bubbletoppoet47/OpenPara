import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
"""lidar_view_dialog.py: the Trainer's heat-map viewer.  Made-up recording (64 x 48 pictures, a LiDAR dot every 4 pixels at 10 m except 5 m inside the one box that has a confirmed
distance).  The frames and their sides, the map plain interpolation makes of a frame (and its colours), the three ways of showing it, the words under the pointer, where the pointer is
in the picture, the dots and the box drawn, a network's map made by a stand-in program in the training Python's place (asked once for each frame, the failure of the program shown in words,
a closed window left alone), and the real program run without PyTorch giving its one line.   python test_lidar_view_qt.py"""
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
ADD = os.path.join(HERE, "addons_src")
for p in (HERE, os.path.join(ADD, "annotator", "app"), os.path.join(ADD, "trainer")):
    sys.path.insert(0, p)
from PyQt6.QtCore import QPointF
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import numpy as np
from PIL import Image

import lidar_model as lm
import lidar_view as lv
import lidar_view_dialog as lvd
import trainer_core as tc

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def wait(cond, secs=30):
    t0 = time.time()
    while not cond():
        app.processEvents(); time.sleep(0.03)
        if time.time() - t0 > secs:
            return False
    return True


try:
    import torch  # noqa: F401
    HAVE_TORCH = True
except ImportError:
    HAVE_TORCH = False

W, H, N = 64, 48, 60
folder = os.path.join(TMP, "raw", "ra")
os.makedirs(os.path.join(folder, "images"))
os.makedirs(os.path.join(folder, "depth"))
lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
for k in range(N):
    Image.fromarray(np.full((H, W, 3), 80 + k, np.uint8)).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=95)
    depth = np.zeros((H, W), np.uint16)
    depth[0:H:4, 0:W:4] = 10000
    inside = np.zeros((H, W), bool)
    inside[12:37, 24:41] = True
    depth[(depth > 0) & inside] = 5000
    Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
    lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,100,100,1.0")
open(os.path.join(folder, "index.csv"), "w").write("\n".join(lines) + "\n")
json.dump({"image_size": [W, H], "camera_matrix": [[60.0, 0, W / 2], [0, 60.0, H / 2], [0, 0, 1]], "distortion": [0, 0, 0, 0, 0]}, open(os.path.join(folder, "meta.json"), "w"))

tp = tc.TrainingProject(os.path.join(TMP, "V.training"))
tp.data.add_class("person")
tp.data.import_gimble_session(folder)
tp.set_settings({"model": {"type": "lidar_net", "size": "baseline", "params": {"holdout": "blocks", "block": 10, "gap": 2, "share": 20, "seed": 0}}})
plan = tp.lidar_plan()
val_ids = [f.id for f in plan["frames"] if plan["assign"][f.id] == "val"]
gap_ids = [f.id for f in plan["frames"] if plan["assign"][f.id] not in ("val", "train")]
ok(len(plan["frames"]) == N and 0 < len(val_ids) < N and gap_ids, f"the made-up project: {N} frames, {len(val_ids)} held out, {len(gap_ids)} left out between")
first_val = next(f for f in plan["frames"] if f.id in val_ids)
tp.data.set_boxes(first_val.id, [(0, 0.5, 0.5, 0.25, 0.5)], distances=[{"distance_m": 5.0, "u": 32, "v": 24}])
plan = tp.lidar_plan()
first_val = next(f for f in plan["frames"] if plan["assign"][f.id] == "val")

net = lm.write(os.path.join(tp.distance_dir(), "net_test.oplm"), lm.make_header("s", (64, 48), (W, H), 40.0, 0.3, params=1234, scores={"dist_median_err": 0.1}), b"w")
stub = os.path.join(TMP, "stub_predict.py")
open(stub, "w").write('''import json, os, sys, time
import numpy as np
mode = os.environ.get("STUB_MODE", "good")
open(os.environ["STUB_CALLS"], "a").write(sys.argv[3] + "\\n")
if mode == "fail":
    print("The network file could not be used: ValueError: boom")
    raise SystemExit(1)
if mode == "slow":
    time.sleep(1.5)
out = sys.argv[2]
os.makedirs(out, exist_ok=True)
np.save(os.path.join(out, "0.npy"), np.full((12, 16), 7.0, np.float32))
print(json.dumps({"picture": sys.argv[3], "map": os.path.join(out, "0.npy"), "w": 16, "h": 12, "range_m": 40.0}))
''')
os.environ["STUB_CALLS"] = os.path.join(TMP, "calls.txt")
open(os.environ["STUB_CALLS"], "w").close()

dlg = lvd.LidarViewDialog(None, tp, python=sys.executable, range_m=30.0, script=stub)
dlg.show(); app.processEvents()

# ---------------------------------------------------------------- the frames
ok(dlg.only_val.isChecked() and dlg.frame_list.count() == len(val_ids), "the held-out frames are listed (they are what a network is judged on)")
ok(dlg.frame_list.item(0).text() == f"ra  #{first_val.index}   held out   annotated" and dlg.current_frame().id == first_val.id, "the first one is chosen: " + dlg.frame_list.item(0).text())
dlg.only_val.setChecked(False); app.processEvents()
texts = [dlg.frame_list.item(i).text() for i in range(dlg.frame_list.count())]
ok(len(texts) == N and sum("held out" in t for t in texts) == len(val_ids) and sum("left out between them" in t for t in texts) == len(gap_ids) and sum("training" in t for t in texts) == N - len(val_ids) - len(gap_ids),
   "unticked: every frame, each with its side (held out, training, or left out between them)")
dlg.only_val.setChecked(True); app.processEvents()

# ---------------------------------------------------------------- the map of plain interpolation
c = dlg.canvas
ok((c.W, c.H) == (W, H) and c.image is not None and c.image.width() == W and c.image.height() == H, "'Heat map over the picture' is drawn at the picture's size")
ok(dlg.heat.shape == (240, 320) and dlg.heat.dtype == np.float32 and dlg.heat_range == 30.0 and dlg.heat_label == "interpolation", f"the map is at the network's size (320 x 240) and its range is the one given: {dlg.heat.shape}")
ok(dlg.status.text() == "Plain interpolation of this frame's own LiDAR dots." and dlg.legend.range_m == 30.0, "the status says what the map is, the legend has the range")
ok(float(dlg.heat[0, 0]) == 10.0 and float(dlg.heat[120, 160]) < 10.0, "10 m in the corner (dots there are at 10 m); nearer in the middle, where the 5 m dots of the box pull it down")
dlg.show_mode.setCurrentIndex(dlg.show_mode.findData("heat")); app.processEvents()
px = c.image.pixelColor(0, 0).getRgb()[:3]
ok(c.image.width() == 320 and c.image.height() == 240 and px == tuple(int(x) for x in lv.colorize(dlg.heat, 30)[0, 0]), f"'Heat map' is the map itself in the ramp's colours: the corner is {px}")
dlg.show_mode.setCurrentIndex(dlg.show_mode.findData("picture")); app.processEvents()
px = c.image.pixelColor(5, 5).getRgb()[:3]
ok(c.image.width() == W and all(abs(x - (80 + first_val.index)) <= 2 for x in px), f"'Picture' is the picture (grey {80 + first_val.index}): {px}")
dlg.show_mode.setCurrentIndex(dlg.show_mode.findData("over")); app.processEvents()
over = c.image.pixelColor(0, 0).getRgb()[:3]
dlg.opacity.setValue(100); app.processEvents()
full = c.image.pixelColor(0, 0).getRgb()[:3]
dlg.opacity.setValue(10); app.processEvents()
faint = c.image.pixelColor(0, 0).getRgb()[:3]
heat0 = tuple(int(x) for x in lv.colorize(dlg.heat, 30)[0, 0])
ok(all(abs(a - b) <= 1 for a, b in zip(full, heat0)) and over != full and faint != full and all(abs(f - (80 + first_val.index)) < abs(o - (80 + first_val.index)) + 1 for f, o in zip(faint, over)), f"the opacity slider mixes the two: faint {faint}, 60 % {over}, all of it {full} = the map's {heat0}")
dlg.opacity.setValue(60); app.processEvents()

# ---------------------------------------------------------------- the words under the pointer, and where the pointer is
u, v, z = dlg.dots
i = int(np.argmax(z < 6.0))
dlg._hover(float(u[i]) + 0.2, float(v[i]) + 0.2)
ok(dlg.readout.text().startswith(f"x {int(u[i])}, y {int(v[i])}   interpolation: ") and dlg.readout.text().endswith(f"LiDAR dot: {z[i]:.2f} m (0 px away)"), dlg.readout.text())
dlg._hover(-1.0, -1.0)
ok(dlg.readout.text() == "", "the pointer off the picture clears the words")
c.resize(640, 480)
r = c.target()
ok((r.x(), r.y(), r.width(), r.height()) == (0.0, 0.0, 640.0, 480.0) and c.to_picture(QPointF(320, 240)) == (32.0, 24.0) and c.to_picture(QPointF(-5, 10)) is None, "the picture fills a 640 x 480 canvas: the middle is (32, 24), outside is nothing")
c.resize(800, 480)
r = c.target()
ok((r.x(), r.y(), r.width(), r.height()) == (80.0, 0.0, 640.0, 480.0) and c.to_picture(QPointF(400, 240)) == (32.0, 24.0), "in a wider canvas it keeps its shape and sits in the middle")

# ---------------------------------------------------------------- the dots and the box
ok(len(c.boxes) == 1 and c.boxes[0] == (24.0, 12.0, 40.0, 36.0, 5.0, "person") and not c.show_dots and not c.show_boxes, "the box with a confirmed distance is there, drawn only when asked: " + str(c.boxes))
app.processEvents()
before = c.grab().toImage()
dlg.dots_box.setChecked(True); dlg.boxes_box.setChecked(True); app.processEvents()
after = c.grab().toImage()
ok(c.show_dots and c.show_boxes and before.size() == after.size() and before != after, "ticking 'LiDAR dots' and 'Boxes with a distance' draws them")
dlg.dots_box.setChecked(False); dlg.boxes_box.setChecked(False); app.processEvents()
ok(c.grab().toImage() == before, "and unticking takes them away again")
other = next(i for i in range(dlg.frame_list.count()) if dlg.frame_list.item(i).data(0x100) != first_val.id)
dlg.frame_list.setCurrentRow(other); app.processEvents()
ok(c.boxes == [], "a frame with no confirmed distance has no boxes")
dlg.frame_list.setCurrentRow(0); app.processEvents()

# ---------------------------------------------------------------- a network, made by another program
dlg.close()
dlg = lvd.LidarViewDialog(None, tp, python=sys.executable, range_m=30.0, script=stub)
dlg.show(); app.processEvents()
ok(dlg.source.count() == 2 and dlg.source.itemData(1) == net and dlg.source.itemText(1).startswith("Network: net_test.oplm  (Small, up to 40 m)"), "the project's networks are the other sources: " + dlg.source.itemText(1))
dlg.source.setCurrentIndex(1)
ok(dlg.status.text() == "Running the network on this picture ..." and dlg.heat is None, "the network takes a moment: the picture and a sentence meanwhile")
ok(wait(lambda: dlg.status.text().startswith("The network's map for this picture")), "its map arrives: " + dlg.status.text())
ok(dlg.heat.shape == (12, 16) and bool((dlg.heat == 7.0).all()) and dlg.heat_range == 40.0 and dlg.legend.range_m == 40.0 and dlg.heat_label == "network", "the map is the program's, and the colours use the range the network was made for (40 m)")
dlg._hover(10.0, 10.0)
ok(dlg.readout.text().startswith("x 10, y 10   network: 7.0 m   "), dlg.readout.text())
calls = open(os.environ["STUB_CALLS"]).read().split()
ok(calls == [first_val.image], "the program was run once, for this picture")
nxt = 1 if dlg.frame_list.count() > 1 else 0
dlg.frame_list.setCurrentRow(nxt); app.processEvents()
ok(wait(lambda: len(open(os.environ["STUB_CALLS"]).read().split()) == 2 and dlg.heat is not None), "another frame: run again")
dlg.frame_list.setCurrentRow(0); app.processEvents()
ok(dlg.heat is not None and len(open(os.environ["STUB_CALLS"]).read().split()) == 2, "back to the first: its map was kept, no new run")
dlg.source.setCurrentIndex(0); app.processEvents()
ok(dlg.heat_label == "interpolation" and dlg.heat.shape == (240, 320), "and the plain interpolation is one choice away")

# ---------------------------------------------------------------- a program that fails
os.environ["STUB_MODE"] = "fail"
dlg.source.setCurrentIndex(1)
dlg.frame_list.setCurrentRow(min(2, dlg.frame_list.count() - 1)); app.processEvents()
if dlg.frame_list.count() > 2:
    ok(wait(lambda: dlg.status.text() == "The network file could not be used: ValueError: boom"), "a program that fails: its sentence is the status, and the picture stays: " + dlg.status.text())
    ok(dlg.heat is None and c.image is not None and c.image.width() == W, "no map, the picture is shown")
os.environ["STUB_MODE"] = "good"

# ---------------------------------------------------------------- a window closed while the network runs
os.environ["STUB_MODE"] = "slow"
n_before = len(open(os.environ["STUB_CALLS"]).read().split())
dlg.frame_list.setCurrentRow(min(3, dlg.frame_list.count() - 1)); app.processEvents()
if dlg.frame_list.count() > 3:
    ok(wait(lambda: len(open(os.environ["STUB_CALLS"]).read().split()) > n_before, 10), "a slow run has started")
    dlg.close(); dlg.deleteLater(); app.processEvents()
    t0 = time.time()
    while time.time() - t0 < 2.5:
        app.processEvents(); time.sleep(0.05)
    ok(True, "the window was closed and deleted while the program ran: nothing broke")
os.environ["STUB_MODE"] = "good"

# ---------------------------------------------------------------- the real program, without PyTorch
if not HAVE_TORCH:
    d2 = lvd.LidarViewDialog(None, tp, python=sys.executable, range_m=30.0)
    d2.show(); app.processEvents()
    d2.source.setCurrentIndex(1)
    ok(wait(lambda: d2.status.text().startswith("PyTorch is not installed in this Python")), "without PyTorch the viewer says so in one line and shows the picture: " + d2.status.text()[:70])
    d2.close()
else:
    print("note: PyTorch is installed here, so the line without PyTorch is not tested", flush=True)

# ---------------------------------------------------------------- nothing to show
empty = tc.TrainingProject(os.path.join(TMP, "E.training"))
d3 = lvd.LidarViewDialog(None, empty, python=sys.executable)
d3.show(); app.processEvents()
ok(d3.frame_list.count() == 0 and d3.status.text() == "No frame to show." and d3.canvas.image is None and d3.source.count() == 1, "a project with no LiDAR frames shows nothing, in words")
d3.close()

ok(not FAILS, "all of it" if not FAILS else f"{len(FAILS)} failed: {FAILS}")
print("lidar view qt ok" if not FAILS else "lidar view qt FAILED")
sys.exit(1 if FAILS else 0)
