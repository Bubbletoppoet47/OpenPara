import faulthandler; faulthandler.dump_traceback_later(290, exit=True)
"""The SLAM row of the Trainer window's Model page (LiDAR network, TRN-15): the row "SLAM map dots" sits right under the Calibration row, shows for this type only and has a hint; it
starts off with the cutoff greyed out; choosing "Add the map's sure dots" wakes the cutoff and both are settings of the run, kept with the project (a new window shows them again);
the Data page says what the option will do (and nothing when it is off); the preparation bar has words for the SLAM stage; a plain-interpolation run with the option on finishes even
where the maps cannot be made (made-up recordings with flat pictures: the engine cannot place them), says so in the log and changes nothing in the project.
(What the option adds to the frames, and that the project is never written to, is in test_trainer_slam.py.)
Data made up (the recordings of test_trainer_calib_qt.py's kind) and imported the way the Annotator imports a Gimble session.
python test_trainer_slam_qt.py"""
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = os.environ.get("OPARA_TEST_SLAM_TMP") or tempfile.mkdtemp()                                  # (the helper processes load this file again: they use the same folder)
os.environ["OPARA_TEST_SLAM_TMP"] = TMP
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


def main():
    """(In a function, and run only as the main program: the engine's several-at-a-time work starts new processes, which load this file again.)"""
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
    w = tt.make_tab(root)
    w.show(); app.processEvents()
    wait(lambda: w.env is not None)
    w._kind_buttons["lidar_net"].click(); app.processEvents()
    BOX = w.lid_slam.parentWidget()
    assert w._kind() == "lidar" and not BOX.isHidden(), "the SLAM row shows for the LiDAR network"
    assert tt.HINTS.get("lid_slam") and "never moved or removed" in tt.HINTS["lid_slam"] and "held-out frames stay as recorded" in tt.HINTS["lid_slam"], "with a hint that says what it does"
    assert w.lid_slam.currentData() == "off" and not w.lid_slam_cut.isEnabled() and w.lid_slam_cut.value() == 0.75, (w.lid_slam.currentData(), w.lid_slam_cut.isEnabled())
    assert w._params()["slam"] == "off" and w._params()["slam_cutoff"] == 0.75, w._params()
    # the row is right under the Calibration row
    fields = [r[2] for r in w._rows]
    ic, isl = fields.index(w.lid_cal_choose.parentWidget()), fields.index(w.lid_slam.parentWidget())
    assert isl == ic + 1 and w._rows[isl][1].text() == "SLAM map dots", (ic, isl, w._rows[isl][1].text())
    w.type_box.setCurrentIndex(w.type_box.findData("yolo")); app.processEvents()
    assert BOX.isHidden(), "and not for a detector"
    w.type_box.setCurrentIndex(w.type_box.findData("lidar_net")); app.processEvents()
    assert not BOX.isHidden()
    ok("the SLAM row shows for the LiDAR network only, with a hint, off, with the cutoff greyed out")

    # ---- choosing it
    w.lid_slam.setCurrentIndex(w.lid_slam.findData("add")); app.processEvents()
    assert w.lid_slam_cut.isEnabled(), "the cutoff wakes"
    w.lid_slam_cut.setValue(0.6); app.processEvents()
    pr = w._params()
    assert pr["slam"] == "add" and abs(pr["slam_cutoff"] - 0.6) < 1e-9, pr
    st = w.tp.settings["model"]["params"]
    assert st["slam"] == "add" and abs(st["slam_cutoff"] - 0.6) < 1e-9, st
    w2 = tt.make_tab(root)
    w2.show(); app.processEvents()
    wait(lambda: w2.env is not None)
    w2._kind_buttons["lidar_net"].click(); app.processEvents()
    assert w2.lid_slam.currentData() == "add" and abs(w2.lid_slam_cut.value() - 0.6) < 1e-9 and w2.lid_slam_cut.isEnabled(), (w2.lid_slam.currentData(), w2.lid_slam_cut.value())
    ok("choosing it wakes the cutoff, both are settings of the run kept with the project, and a window opened again shows them")

    # ---- the Data page and the preparation bar
    w.size_box.setCurrentIndex(w.size_box.findData("baseline")); app.processEvents()
    w.count_data()
    wait(lambda: not getattr(w, "_lid_busy", False) and getattr(w, "_lid_stats", None) is not None)
    text = w.lid_info.text()
    assert "SLAM map dots:" in text and "0.60" in text and "held-out frames stay as recorded" in text, text
    w.lid_slam.setCurrentIndex(w.lid_slam.findData("off")); app.processEvents()
    w.count_data()
    wait(lambda: not getattr(w, "_lid_busy", False))
    assert "SLAM" not in w.lid_info.text(), w.lid_info.text()
    w.lid_slam.setCurrentIndex(w.lid_slam.findData("add")); app.processEvents()
    p = {"stage": "slam", "done": 1, "total": 3, "count": 0, "first": 0, "stage_t0": time.time()}
    assert "Placing the recordings in the SLAM map: 1 of 3 recordings" in w._prep_text(p)[0] and w._prep_text(p)[1:] == (1, 3), w._prep_text(p)
    assert w._prep_text(dict(p, done=0, total=0))[0].startswith("Looking for the SLAM maps"), w._prep_text(dict(p, done=0, total=0))
    ok("the Data page says what the option will do (and nothing when it is off), and the bar has words for the SLAM stage")

    # ---- a plain-interpolation run with it on, where the maps cannot be made
    w.lid_range.setValue(30)
    for i in sorted(w.tp.data.manifest["images"]):
        w.tp.data.set_boxes(i, [(0, 0.5, 0.5, 0.25, 0.5)], distances=[{"distance_m": 8.0, "u": 320, "v": 240}])
    w.tp.data.save_manifest()
    os.makedirs(w.tp.distance_dir(), exist_ok=True)
    wait(lambda: not getattr(w, "_lid_busy", False))
    before_files = sorted(os.listdir(os.path.join(root, "images"))) if os.path.isdir(os.path.join(root, "images")) else []
    MSG.clear(); w.start()
    wait(lambda: w.job is not None or w._prep is None and "did not start" in w.run_label.text() or bool(MSG), 200)
    assert w.job is not None, (w.run_label.text(), w.log.toPlainText()[-800:], MSG[-2:])
    wait(lambda: w.job is None and not w.btn_stop.isEnabled(), 300)
    log = w.log.toPlainText()
    assert w.run_label.text().startswith("Plain interpolation only"), (w.run_label.text(), log[-1500:])
    assert "Traceback" not in log, log[-2500:]
    assert "SLAM maps are ready" in log, log[-1500:]
    runs = sorted(os.listdir(w.tp.runs_dir))
    fr = json.load(open(os.path.join(w.tp.runs_dir, runs[-1], "lidar", "frames.json"), encoding="utf-8"))
    assert fr.get("slam") is not None and fr["slam"]["cutoff"] == 0.6, fr.get("slam")
    ok("a run with the option on finishes where the maps cannot be made, and says what the maps did: " + json.dumps({k: v for k, v in fr["slam"].items() if k != "recordings"})[:160])

    print("ALL OK", flush=True)


if __name__ == "__main__":
    main()
