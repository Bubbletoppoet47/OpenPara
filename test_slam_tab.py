"""The Scan map as a development add-on: found from its folder (manifest only, no core file knows it), opens in the program window as a tab, reads a MADE-UP raw recording (bf_sim of
the Annotator writes the files the Pi recorder writes), builds the map in the background, shows it in 3D and from above, takes its colour and "up" choices, and saves the point
cloud (.ply, .xyz), the path and the top view.  A folder that is not a recording, and saving with nothing built, say so and leave the tab alone.
What this cannot show: a real recording from the Gimble's L2 (its real scan pattern, its real clocks, how long a long one takes), or the look beside the rest of the program."""
import json
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "dev_addons", "slam")
DEV = tempfile.mkdtemp(prefix="opara_dev_")
shutil.copytree(SRC, os.path.join(DEV, "slam"), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "partgen"))
ANN = os.path.join(HERE, "addons_src", "annotator", "app")
import addons
import ext

addons.startup()
addons.register_extensions(ext)
assert addons.is_dev("slam") and addons.is_active("slam") and "slam" in addons.known(), "the folder is found as a development add-on"
assert not addons.load_errors().get("slam"), addons.load_errors()
spec = addons.tab_kinds()["slam"]
assert (spec["label"], spec["short"], spec["module"], spec["factory"]) == ("Scan map", "Map", "sl_tab", "make_tab"), spec
assert spec["args"] == ["path"] and spec["set_host"] is True and addons.status("slam") == "installed"
man = json.load(open(os.path.join(SRC, "addon.json")))
assert man["status"] == "workshopping" and man["name"] == "Scan map"

core_hits = []                                                                   # nothing outside the add-on folder was needed: the add-on stays removable
for fn in os.listdir(HERE):
    if fn.endswith(".py") and not fn.startswith("test_"):
        text = open(os.path.join(HERE, fn), encoding="utf-8", errors="ignore").read()
        if "sl_tab" in text or "dev_addons/slam" in text or "sl_core" in text:
            core_hits.append(fn)
assert core_hits == [], core_hits

import numpy as np
import gpd_app
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox

app = QApplication([])
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
shell = type("Shell", (*ext.SHELL_MIXINS, gpd_app.AppShell), {})()
shell.show()
app.processEvents()

w = shell.new_addon_tab("slam")
assert w is not None and w.kind == "slam" and w.host is shell and w.path is None
assert shell.tabs.tabText(shell.tabs.count() - 1) == "Scan map"
assert not w.build_btn.isEnabled() and not w.stop_btn.isEnabled() and not w.save_cloud_btn.isEnabled() and not w.save_path_btn.isEnabled() and not w.save_top_btn.isEnabled()
assert w.save_cloud(os.path.join(UD, "nothing.ply")) is None and not os.path.exists(os.path.join(UD, "nothing.ply")), "nothing built: nothing saved"
w.build_map()
assert "Open a recording first" in w.status.text()
w.stop()                                                                          # nothing is running: no harm

# a folder that is not a recording
empty = os.path.join(UD, "empty")
os.makedirs(empty)
w.open_recording(empty)
assert "not a raw recording" in w.status.text() and w.rec is None and w.job is None

# a made-up recording: the rig walks 0.6 m/s forward in a closed room for 4 s
sys.path.insert(0, ANN)
import bf_sim as sim
REC = os.path.join(UD, "rd_dataset", "sim_walk")
sim.make_recording(REC, sim.SimConfig(seconds=4.0, kind="walk", velocity=(0.0, 0.0, 0.6), make_images=False, seed=3))
assert os.path.isfile(os.path.join(REC, "udp.bin")) and os.path.isfile(os.path.join(REC, "meta.json"))

QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: REC)
w.choose_recording()
assert w.job is not None
w.wait()
assert w.rec is not None and w.path == REC and w.build_btn.isEnabled() and not w.stop_btn.isEnabled(), w.status.text()
assert "Read the recording in" in w.status.text() and "sim_walk" in w.rec_label.text() and w.title() == "sim_walk"
shell.refresh_titles()
assert shell.tabs.tabText(shell.tabs.count() - 1) == "sim_walk"
assert w.to_s.maximum() >= 3.5, "the 'to' box reaches the end of the recording"

# build it
assert abs(w.scan_s.value() - 0.2) < 1e-9, "the first choice of scan length"
w.scan_s.setValue(0.2)
w.voxel.setValue(0.1)
w.build_map()
assert w.stop_btn.isEnabled() is True or w.job.isFinished()
w.wait()
res = w.result
assert res is not None and res.scans_used >= 18 and len(res.points) > 1000 and len(res.poses) == len(res.times), w.status.text()
assert "map points" in w.status.text() and w.view.point_count() == len(res.points)
assert w.save_cloud_btn.isEnabled() and w.save_path_btn.isEnabled() and w.save_top_btn.isEnabled() and not w.stop_btn.isEnabled()
print("sim walk: %s" % res.summary(), flush=True)
run = float(np.linalg.norm(res.poses[-1][:3, 3] - res.poses[0][:3, 3]))
assert 1.6 < run < 3.2, "the rig is found to have moved about the way it did (0.6 m/s for 4 s = 2.4 m): %.2f" % run
assert res.lost_count() == 0 and res.path_length() < 4.0, "and it did not jump about on the way: %s" % res.summary()

# looking at it
v = w.view
w.rtop.setChecked(True)
assert v.is_top()
img = v.picture(500, 400)
assert img.shape == (400, 500, 3) and (img != np.array([0x10, 0x20, 0x4d])).any(axis=2).sum() > 500, "the map is on the picture"
w.r3d.setChecked(True)
assert not v.is_top()
img3 = v.picture(500, 400)
assert (img3 != np.array([0x10, 0x20, 0x4d])).any(axis=2).sum() > 500
before = (v.view.yaw, v.view.pitch)
v.drag_by(30, -20, pan=False)
assert v.view.yaw != before[0] and v.view.pitch != before[1], "dragging turns it"
c0 = v.view.centre.copy()
v.drag_by(30, 10, pan=True)
assert not np.allclose(v.view.centre, c0), "right-dragging slides it"
d0 = v.view.dist
v.zoom_by(2)
assert v.view.dist < d0, "the wheel comes closer"
v.reset_view()
assert abs(v.view.yaw - before[0]) < 5
cols = {w.colour.itemData(i): i for i in range(w.colour.count())}
a = v.picture(300, 200).copy()
w.colour.setCurrentIndex(cols["intensity"])
assert v.colour_mode == "intensity" and not np.array_equal(a, v.picture(300, 200)), "the colour choice changes the picture"
w.colour.setCurrentIndex(cols["flat"])
assert v.colour_mode == "flat"
ups = {w.up.itemText(i): i for i in range(w.up.count())}
assert "Automatic (IMU gravity, else the shape)" in ups and "+Z of the LiDAR" in ups
R0 = v.up_matrix().copy()
w.up.setCurrentIndex(ups["+X of the LiDAR"])
assert np.allclose(v.up, [1, 0, 0]) and np.allclose(v.up_matrix() @ np.array([1.0, 0, 0]), [0, 0, 1]), "the choice of up stands the map that way up"
w.up.setCurrentIndex(ups["Automatic (IMU gravity, else the shape)"])
assert abs(np.linalg.norm(v.up) - 1) < 1e-9

# saving
f = w.save_cloud(os.path.join(UD, "walk.ply"))
import sl_export as ex
pts, inten = ex.read_ply(f)
assert f and len(pts) == len(res.points) == len(inten) and "Saved" in w.status.text() and "walk.ply" in w.status.text()
assert np.allclose(pts, res.points @ v.up_matrix().T, atol=1e-4), "saved the way up it is shown"
f2 = w.save_cloud(os.path.join(UD, "walk.xyz"))
assert len(open(f2).read().splitlines()) == len(res.points)
f3 = w.save_path(os.path.join(UD, "walk.csv"))
rows = [ln for ln in open(f3).read().splitlines() if not ln.startswith("#")]
assert len(rows) == len(res.poses) and len(rows[0].split()) == 8
f4 = w.save_top(os.path.join(UD, "walk.png"))
assert f4 and os.path.getsize(f4) > 1000
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))             # the dialog is cancelled: nothing is written
assert w.save_cloud() is None and w.save_path() is None and w.save_top() is None
bad = os.path.join(UD, "no_such_dir", "x.ply")
assert w.save_cloud(bad) is None and "could not be saved" in w.status.text(), "a place that cannot be written to is said in words"

# a part of the recording only, and a build that is stopped
w.from_s.setValue(1.0)
w.to_s.setValue(2.0)
p = w.params()
assert p.start_s == 1.0 and p.end_s == 2.0 and abs(p.scan_s - 0.2) < 1e-9
w.build_map()
w.wait()
assert w.result.scans_used <= 6 and w.result.times.min() >= 0.9 and w.result.times.max() <= 2.1, (w.result.times.min(), w.result.times.max())
w.from_s.setValue(0.0)
w.to_s.setValue(0.0)
w.scan_s.setValue(0.02)                                                            # many scans: there is time to stop it
w.build_map()
w.stop()
w.wait()
assert not w.stop_btn.isEnabled() and w.job.isFinished()

# opening another recording, the old map goes; closing the tab stops what runs
w.open_recording(REC)
w.wait()
assert w.result is None and w.view.point_count() == 0 and w.rec is not None
n = shell.tabs.count()
assert shell.close_tab(shell.tabs.indexOf(w)) and shell.tabs.count() == n - 1

# the tab opened with a folder reads it
w2 = shell.new_addon_tab("slam", REC)
w2.wait()
assert w2.rec is not None and w2.path == REC and not w2.stop_btn.isEnabled()
assert shell.close_tab(shell.tabs.indexOf(w2))
print("OK test_slam_tab", flush=True)
os._exit(0)
