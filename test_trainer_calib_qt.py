import faulthandler; faulthandler.dump_traceback_later(290, exit=True)
"""The calibration row of the Trainer window's Model page (LiDAR network): it shows for this type only, with a hint; it says that no calibration is chosen; a file is chosen with the
Choose button, checked, copied into the project and shown by name, lens and id; it is kept with the project's settings (a new window shows it again); a file that is not a calibration is
refused with its sentence and changes nothing; Clear gives the depth images back as recorded; the Data page says what a chosen calibration will do; a plain-interpolation run with it
makes new depth images in its own folder and logs what it did, and a calibration file that has gone stops the run with a message before anything is made.
Data made up (recordings seen through the Gimble's first lens, one made with the new calibration) and imported the way the Annotator imports a Gimble session."""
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
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
app = QApplication([])
import numpy as np
from PIL import Image
import share_zip as sz
sz.CONFIG_PATH = os.path.join(TMP, "cfg.json")
ME = sz.set_identity({}, "Tester")
sz.save_config({"name": "Tester", "id": ME["id"]})
import lidar_calib as lc
import trainer_core as tc
import trainer_tab as tt

MSG = []
tt.TrainerTab._ask_download = lambda self, text, choices: None
QMessageBox.information = staticmethod(lambda p, t, x, *a, **k: MSG.append((t, x)))
QMessageBox.warning = staticmethod(lambda p, t, x, *a, **k: MSG.append((t, x)))
QMessageBox.critical = staticmethod(lambda p, t, x, *a, **k: MSG.append(("ERR " + t, x)))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
CHOSEN = []
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (CHOSEN[-1] if CHOSEN else "", ""))


def ok(msg):
    print("ok:", msg, flush=True)


def wait(cond, secs=120):
    t0 = time.time()
    while not cond():
        app.processEvents(); time.sleep(0.05)
        assert time.time() - t0 < secs, "timed out"


W, H = 640, 480
K_OLD = [[239.80, 0, 295.94], [0, 240.08, 216.56], [0, 0, 1]]
D_OLD = [-0.017558, 0.017964, 0.000245, 0.000558, -0.016090]
R0 = np.array([[0, -1, 0], [0, 0, -1], [1, 0, 0]], float)
T0 = np.array([0.02, -0.06, -0.03])
OLD = lc.Calibration(lc.Radtan(K_OLD, D_OLD, (W, H)), R0, T0)
NEW = lc.Calibration(lc.Fisheye([[236.0, 0, 318.0], [0, 236.0, 238.0], [0, 0, 1]], [0.025, -0.006, 0.002, -0.0004], (W, H)), R0, T0 + np.array([0.011, -0.007, 0.004]), note="made for the test")
RANGE = (0.3, 40.0)


def scene(seed):
    g = np.random.default_rng(seed)
    n = 2000
    th = np.radians(g.uniform(0, 100, n))
    ph = g.uniform(0, 2 * np.pi, n)
    r = g.uniform(0.8, 9.0, n)
    d = np.column_stack([np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph), np.cos(th)]) * r[:, None]
    return np.column_stack([d[:, 2], -d[:, 0], -d[:, 1], g.uniform(0, 255, n)]).astype(np.float32)


def make_session(name, cal, n, seed, points=True):
    folder = os.path.join(TMP, "raw", name)
    for sub in ("images", "depth", "lidar"):
        os.makedirs(os.path.join(folder, sub))
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(n):
        pts = scene(seed * 100 + k)
        depth, _c = lc.depth_from_points(pts, cal, (W, H), RANGE)
        Image.fromarray(np.full((H, W, 3), 70 + k, np.uint8)).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=90)
        Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lid = ""
        if points:
            lid = f"lidar/{k:06d}.npz"
            np.savez(os.path.join(folder, lid), points=pts)
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,{lid},{len(pts)},{int((depth > 0).sum())},1.0")
    open(os.path.join(folder, "index.csv"), "w").write("\n".join(lines) + "\n")
    meta = {"image_size": [W, H], "camera_matrix": cal.lens.K.tolist(), "distortion": cal.lens.D.tolist(), "R_camera_from_lidar": cal.R.tolist(), "t_camera_from_lidar_m": cal.t.tolist(),
            "depth_range_m": list(RANGE)}
    if cal.lens.model == "fisheye":
        meta["calibration"] = {"format": lc.FORMAT, "id": cal.id, "note": cal.note, "lens": cal.lens.to_json(), "R_camera_from_lidar": cal.R.tolist(), "t_camera_from_lidar_m": cal.t.tolist()}
        meta["camera_matrix"], meta["distortion"] = K_OLD, D_OLD
    json.dump(meta, open(os.path.join(folder, "meta.json"), "w"))
    return folder


tp0 = tc.TrainingProject(os.path.join(TMP, "Cal.training"))
tp0.data.add_class("person")
for nm, cal, seed, pts in (("ra", OLD, 1, True), ("rb", OLD, 2, False), ("rc", NEW, 3, True), ("rd", OLD, 4, True)):
    tp0.data.import_gimble_session(make_session(nm, cal, 6, seed, pts))
tp0.data.save_manifest()
tp0.save()
root = tp0.root
CAL_FILE = os.path.join(TMP, "gimble_calibration.json")
json.dump({"format": lc.FORMAT, "id": NEW.id, "note": NEW.note, "lens": NEW.lens.to_json(), "R_camera_from_lidar": NEW.R.tolist(), "t_camera_from_lidar_m": NEW.t.tolist()}, open(CAL_FILE, "w"))

w = tt.make_tab(root)
w.show(); app.processEvents()
wait(lambda: w.env is not None)
w._kind_buttons["lidar_net"].click(); app.processEvents()

# ---- the row
BOX = w.lid_cal_choose.parentWidget()
assert w._kind() == "lidar" and not BOX.isHidden(), "the calibration row shows for the LiDAR network"
assert tt.HINTS.get("lid_calibration") and "gimble_calibration.json" in tt.HINTS["lid_calibration"] and "never touched" in tt.HINTS["lid_calibration"], "with a hint that says what it does and that the project is not touched"
assert w.lid_cal_label.text().startswith("none:") and not w.lid_cal_clear.isEnabled() and w._params()["calibration"] == "", (w.lid_cal_label.text(), w._params())
w.type_box.setCurrentIndex(w.type_box.findData("yolo")); app.processEvents()
assert BOX.isHidden(), "and not for a detector"
w.type_box.setCurrentIndex(w.type_box.findData("lidar_net")); app.processEvents()
assert not BOX.isHidden()
ok("the Calibration row shows for the LiDAR network only, with a hint, and says that none is chosen")

# ---- a file that is not a calibration is refused and changes nothing
junk = os.path.join(TMP, "other.json")
json.dump({"hello": 1}, open(junk, "w"))
CHOSEN.append(junk); MSG.clear()
w.lid_cal_choose.click(); app.processEvents()
assert MSG and MSG[-1][0] == "Calibration" and "not a Gimble calibration" in MSG[-1][1] and w._cal_path == "" and w.lid_cal_label.text().startswith("none:"), (MSG, w._cal_path)
ok("a file that is not a calibration is refused with its sentence and nothing changes")

# ---- a calibration is chosen
CHOSEN.append(CAL_FILE); MSG.clear()
w.lid_cal_choose.click(); app.processEvents()
kept = os.path.join(root, "calibration", NEW.id, "gimble_calibration.json")
assert not MSG and w._cal_path == kept and os.path.isfile(kept), (MSG, w._cal_path)
assert w.lid_cal_label.text().startswith(f"gimble_calibration.json: fisheye lens, 640x480, id {NEW.id}") and "made for the test" in w.lid_cal_label.text() and w.lid_cal_clear.isEnabled(), w.lid_cal_label.text()
assert w._params()["calibration"] == kept and w.tp.settings["model"]["params"]["calibration"] == kept, "it is a setting of the run, kept with the project's settings"
ok("Choose checks the file, copies it into the project and shows it by name, lens and id")

# ---- the Data page says what it will do
w.size_box.setCurrentIndex(w.size_box.findData("baseline")); app.processEvents()
w.count_data()
wait(lambda: not getattr(w, "_lid_busy", False) and getattr(w, "_lid_stats", None) is not None)
text = w.lid_info.text()
assert "Calibration gimble_calibration.json: fisheye lens, 640x480" in text and "will be done again with it" in text and "made with it already" in text and "did not keep the raw LiDAR points" in text, text
ok("the data text says which recordings will be done again, which already match, and which kept no raw points: " + text.split("\n")[1][:120])

# ---- a window opened again shows it
w2 = tt.make_tab(root)
w2.show(); app.processEvents()
wait(lambda: w2.env is not None)
w2._kind_buttons["lidar_net"].click(); app.processEvents()
assert w2._cal_path == kept and w2.lid_cal_label.text().startswith("gimble_calibration.json: fisheye lens"), (w2._cal_path, w2.lid_cal_label.text())
ok("a window opened again on the project shows the same calibration")

# ---- a plain-interpolation run with it
w.lid_range.setValue(30)
for i in sorted(w.tp.data.manifest["images"]):
    w.tp.data.set_boxes(i, [(0, 0.5, 0.5, 0.25, 0.5)], distances=[{"distance_m": 8.0, "u": 320, "v": 240}])
w.tp.data.save_manifest()
os.makedirs(w.tp.distance_dir(), exist_ok=True)
wait(lambda: not getattr(w, "_lid_busy", False))
MSG.clear(); w.start()
wait(lambda: w.job is not None or w._prep is None and "did not start" in w.run_label.text())
assert w.job is not None, (w.run_label.text(), w.log.toPlainText()[-500:], MSG[-2:])
wait(lambda: w.job is None and not w.btn_stop.isEnabled(), 150)
log = w.log.toPlainText()
assert w.run_label.text().startswith("Plain interpolation only"), (w.run_label.text(), log[-1500:])
assert "calibration gimble_calibration.json (fisheye lens, 640x480" in log and "depth images done again" in log and "from the raw points" in log and "from the depth image alone" in log and "Traceback" not in log, log[-2500:]
runs = sorted(os.listdir(w.tp.runs_dir))
run = os.path.join(w.tp.runs_dir, runs[-1])
fr = json.load(open(os.path.join(run, "lidar", "frames.json"), encoding="utf-8"))
rep = fr["calibration"]
sess = rep["sessions"]
assert rep["id"] == NEW.id and sess["rc"]["action"] == "same" and sess["ra"]["action"] == "fix" and sess["rb"]["action"] == "fix", {n: s["action"] for n, s in sess.items()}
assert sess["ra"]["route1"] == 6 and sess["rb"]["route2"] == 6, (sess["ra"], sess["rb"])
rows = {r["id"]: r for r in fr["train"] + fr["val"]}
proj = w.tp.data
from lidar_data import read_depth_mm
for i, r in rows.items():
    same_file = os.path.samefile(proj.depth_path(i), r["depth"])
    assert same_file == (proj.manifest["images"][i]["session_id"] in ("rc",)), (i, same_file)
    if not same_file:
        assert not np.array_equal(read_depth_mm(proj.depth_path(i)), read_depth_mm(r["depth"])), "a corrected depth image differs from the recorded one"
ok("a run with it makes new depth images for the recordings made with another calibration (links the one made with it), and the log says so")

# ---- a bad choice and Clear
CHOSEN.append(junk); MSG.clear()
w.lid_cal_choose.click(); app.processEvents()
assert w._cal_path == kept and MSG, "a refused file leaves the chosen calibration as it was"
w.lid_cal_clear.click(); app.processEvents()
assert w._cal_path == "" and w.lid_cal_label.text().startswith("none:") and not w.lid_cal_clear.isEnabled() and w.tp.settings["model"]["params"]["calibration"] == "", w.tp.settings["model"]["params"]
w.count_data()
wait(lambda: not getattr(w, "_lid_busy", False))
assert "Calibration" not in w.lid_info.text(), w.lid_info.text()
ok("Clear gives the depth images back as recorded and the data text says nothing of a calibration")

# ---- a calibration file that has gone stops the run
CHOSEN.append(CAL_FILE)
w.lid_cal_choose.click(); app.processEvents()
assert w._cal_path == kept
os.remove(kept)
w._cal_show()
assert w.lid_cal_label.text().startswith("Problem: The calibration file is not there"), w.lid_cal_label.text()
before = set(os.listdir(w.tp.runs_dir))
MSG.clear(); w.start()
wait(lambda: w.job is not None or "did not start" in w.run_label.text() or bool(MSG), 60)
app.processEvents()
msg = " ".join(m[1] for m in MSG) + " " + w.run_label.text() + " " + w.log.toPlainText()[-600:]
assert w.job is None and "calibration file is not there" in msg and "Choose the calibration file again" in msg, msg
assert set(os.listdir(w.tp.runs_dir)) == before, "no run folder was made"
ok("a calibration file that has gone stops the run before anything is made, and says what to do")

print("ALL OK", flush=True)
