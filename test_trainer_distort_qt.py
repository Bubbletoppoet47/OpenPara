import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
"""The Trainer's Distortions page for the LiDAR network: the same from / to rows as before now act on the network (the type says so in its words), haze and a vertical shift are its own two rows,
a share of the pictures changed replaces the copies per picture, the rows of the other types are as they were, every value is kept in the project, the sample window draws a made-up scene
as it is, at the "from" ends, at the "to" ends and as a random draw (and follows the numbers), the settings that go to the job are what the page shows, and the sample is the same
function training uses.
What this cannot show: a real run's pictures (test_lidar_net_distort.py) or how the page looks (a screenshot).
python test_trainer_distort_qt.py"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(HERE) == "tests":
    HERE = os.path.dirname(HERE)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
CORE = os.path.join(HERE, "core") if os.path.isdir(os.path.join(HERE, "core")) else HERE
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
for p in (CORE, os.path.join(ADD, "annotator", "app"), os.path.join(ADD, "trainer")):
    sys.path.insert(0, p)
from PyQt6.QtWidgets import QApplication, QMessageBox
app = QApplication([])
import numpy as np
import share_zip as sz
sz.CONFIG_PATH = os.path.join(TMP, "cfg.json")
ME = sz.set_identity({}, "Tester")
sz.save_config({"name": "Tester", "id": ME["id"]})
import trainer_core as tc, trainer_tab as tt

QMessageBox.information = staticmethod(lambda p, t, x, *a, **k: None)
QMessageBox.warning = staticmethod(lambda p, t, x, *a, **k: None)
tt.TrainerTab._ask_download = lambda self, text, choices: None
lx = tc.lidar_distort()


def ok(msg):
    print("ok:", msg, flush=True)


def image_of(label):
    return label.pixmap().toImage()


def same(a, b):
    return a.size() == b.size() and a == b


tp0 = tc.TrainingProject(os.path.join(TMP, "D.training"))
tp0.save()
root = tp0.root
w = tt.make_tab(root)
w.show(); app.processEvents()

# ---- defaults
d0 = w.tp.settings["distortions"]
assert d0["enabled"] is False and d0["share"] == lx.DEFAULT_SHARE and d0["types"]["haze"] is False and d0["types"]["shift"] is False and d0["types"]["brightness"] is True, d0
assert tc.DEFAULTS["distortions"]["share"] == lx.DEFAULT_SHARE and set(tc.DEFAULTS["distortions"]["types"]) == {t[0] for t in tc.DISTORTION_TYPES} | {t[0] for t in lx.TYPES}, "the defaults know every type"
ok("by default distortions are off, a share of 0.6, and haze and shift are not ticked (the other types are, as they were)")

# ---- a detector: the page is as it was
w.type_box.setCurrentIndex(w.type_box.findData("yolo")); app.processEvents()
assert w.dist_on.text() == "Train on distorted copies of the training pictures" and not w.dist_count_w.isHidden() and not w.dist_clear.isHidden(), w.dist_on.text()
assert w.dist_rows["haze"].isHidden() and w.dist_rows["shift"].isHidden() and w.dist_share_w.isHidden(), "haze, shift and the share are the LiDAR network's"
assert not w.dist_rows["brightness"].isHidden() and not w.dist_rows["jpeg"].isHidden() and "Copies are made when training starts" in w.dist_foot.text()
ok("with a detector the page is as it was: copies per picture, the six types, no haze, shift or share")

# ---- the LiDAR network
w.type_box.setCurrentIndex(w.type_box.findData("lidar_net")); app.processEvents()
assert w._kind() == "lidar" and w.dist_on.text() == "Distort the training pictures as they are loaded", w.dist_on.text()
assert not w.dist_rows["haze"].isHidden() and not w.dist_rows["shift"].isHidden() and not w.dist_share_w.isHidden() and not w.dist_rows["brightness"].isHidden(), "the LiDAR rows are shown"
assert w.dist_count_w.isHidden() and w.dist_clear.isHidden(), "no copies, so no copies per picture and nothing to delete"
assert "Nothing is stored" in w.dist_intro.text() and "never changed" in w.dist_foot.text() and "made-up scene" in w.dist_foot.text(), (w.dist_intro.text(), w.dist_foot.text())
assert all(k in w.dist_spins and k in w.dist_checks for k in ("brightness", "contrast", "saturation", "blur", "noise", "jpeg", "haze", "shift")), "a from / to pair and a tick for each of the eight"
assert (w.dist_spins["haze"][0].value(), w.dist_spins["haze"][1].value()) == lx.DEFAULT_RANGES["haze"] and (w.dist_spins["shift"][0].value(), w.dist_spins["shift"][1].value()) == lx.DEFAULT_RANGES["shift"]
assert w.dist_spins["shift"][0].minimum() == -0.15 and w.dist_spins["shift"][1].maximum() == 0.15 and w.dist_share.value() == lx.DEFAULT_SHARE
assert "tilted" in w.dist_checks["shift"].toolTip() and "fog" in w.dist_checks["haze"].toolTip() and "tell how far" in w.dist_checks["shift"].toolTip(), "each new row says what it does"
assert "unticked" in w.dist_intro.text().lower() or "Unticked" in w.dist_intro.text()
ok("with the LiDAR network the page changes the pictures as they load: haze and shift rows with from / to, a share changed, no copies; the words say so")

# ---- the sample, with distortions off
assert not w.dist_on.isChecked()
w._dist_preview_now()
pics = [image_of(w.dist_preview.pics[k]) for k in ("original", "from", "to", "random")]
assert all(same(pics[0], p) for p in pics[1:]) and w.dist_preview.cfg is None and "Tick the box" in w.dist_preview.note.text() and not w.dist_preview.again.isEnabled(), "off: four copies of the scene"
ok("the sample window shows the scene four times as it is while distortions are off, and says how to switch them on")

# ---- change the numbers: they are kept, and the sample follows
w.dist_on.setChecked(True); app.processEvents()
assert w.tp.settings["distortions"]["enabled"] is True and w._prev_timer.isActive(), "a change starts the (debounced) redraw"
for k in ("contrast", "saturation", "blur", "noise", "jpeg"):
    w.dist_checks[k].setChecked(False)
w.dist_checks["brightness"].setChecked(True)
w.dist_spins["brightness"][0].setValue(0.5); w.dist_spins["brightness"][1].setValue(1.5)
w.dist_checks["haze"].setChecked(True); w.dist_spins["haze"][0].setValue(0.0); w.dist_spins["haze"][1].setValue(0.6)
w.dist_checks["shift"].setChecked(True); w.dist_spins["shift"][0].setValue(-0.05); w.dist_spins["shift"][1].setValue(0.05)
w.dist_share.setValue(0.8)
app.processEvents()
wait_ms = 0
while w._prev_timer.isActive() and wait_ms < 3000:
    app.processEvents(); __import__("time").sleep(0.05); wait_ms += 50
d1 = w.tp.settings["distortions"]
assert d1["ranges"]["brightness"] == [0.5, 1.5] and d1["ranges"]["haze"] == [0.0, 0.6] and d1["ranges"]["shift"] == [-0.05, 0.05] and d1["share"] == 0.8, d1
assert d1["types"]["haze"] is True and d1["types"]["shift"] is True and d1["types"]["contrast"] is False and d1["types"]["brightness"] is True, d1["types"]
ok("every value and tick of the page is kept in the project's settings")
cfg = w.dist_preview.cfg
assert cfg is not None and cfg["share"] == 0.8 and cfg["ranges"]["brightness"] == (0.5, 1.5) and cfg["ranges"]["haze"] == (0.0, 0.6) and cfg["ranges"]["shift"] == (-0.05, 0.05), cfg
assert cfg["ranges"]["saturation"] == (1.0, 1.0) and cfg["ranges"]["noise_sigma"] == (0.0, 0.0) and cfg["ranges"]["jpeg_quality"] == (100, 100), "a type that is ticked off is at its no-change value"
pics = {k: image_of(w.dist_preview.pics[k]) for k in ("original", "from", "to", "random")}
assert not same(pics["original"], pics["from"]) and not same(pics["from"], pics["to"]) and not same(pics["original"], pics["to"]) and w.dist_preview.again.isEnabled(), "the four pictures are different"
ok("with the page's numbers the sample shows the scene as it is, at the from ends, at the to ends, and a random draw, and the button is on")
w.dist_spins["haze"][1].setValue(0.1); app.processEvents()
while w._prev_timer.isActive():
    app.processEvents(); __import__("time").sleep(0.05)
assert not same(pics["to"], image_of(w.dist_preview.pics["to"])), "changing a number changes the sample"
seed_before = w.dist_preview.seed
r_before = image_of(w.dist_preview.pics["random"])
w.dist_preview.again.click(); app.processEvents()
assert w.dist_preview.seed == seed_before + 1 and not same(r_before, image_of(w.dist_preview.pics["random"])), "Draw another gives another random draw"
ok("changing a number redraws the sample, and Draw another gives another random draw")

# ---- the sample is what training does
c = tc.distortion_preview_config(w.tp.settings["distortions"], True)
expected = lx.preview(c, "to", w.dist_preview.scene)
from PyQt6.QtGui import QImage
shown = w.dist_preview.pics["to"].pixmap().toImage()
ref = tt.tpv.to_pixmap(expected).toImage()
assert same(shown, ref), "the 'to' picture is lidar_distort.preview of the page's settings"
cy = tc.distortion_preview_config(w.tp.settings["distortions"], False)
assert cy["ranges"]["haze"] == (0.0, 0.0) and cy["ranges"]["shift"] == (0.0, 0.0) and cy["ranges"]["brightness"] == (0.5, 1.5), "for another type haze and shift are not part of it"
ok("the 'to' picture is the function training uses on the page's settings; for another type haze and shift are left out")

# ---- what goes to the job
job = tc.lidar_distortions(w.tp.settings["distortions"])
assert job["share"] == 0.8 and job["ranges"]["brightness"] == (0.5, 1.5) and job["haze"] == (0.0, 0.1) and job["shift"] == (-0.05, 0.05) and job["ranges"]["contrast"] == (1.0, 1.0), job
json.dumps(job)
off = dict(w.tp.settings["distortions"], enabled=False)
assert tc.lidar_distortions(off) is None, "switched off: the job gets none"
w.dist_checks["shift"].setChecked(False); app.processEvents()
assert tc.lidar_distortions(w.tp.settings["distortions"])["shift"] == (0.0, 0.0), "a type ticked off goes to the job at its no-change value"
w.dist_checks["shift"].setChecked(True); app.processEvents()
ok("what goes to the job is the page: None when off, a type ticked off at its no-change value, and it can be written as JSON")

# ---- kept: a window opened later has them
w.close()
w2 = tt.make_tab(root)
w2.show(); app.processEvents()
w2.type_box.setCurrentIndex(w2.type_box.findData("lidar_net")); app.processEvents()
assert w2.dist_on.isChecked() and w2.dist_checks["haze"].isChecked() and (w2.dist_spins["haze"][0].value(), w2.dist_spins["haze"][1].value()) == (0.0, 0.1) and w2.dist_share.value() == 0.8
assert (w2.dist_spins["brightness"][0].value(), w2.dist_spins["brightness"][1].value()) == (0.5, 1.5) and not w2.dist_checks["contrast"].isChecked() and w2.dist_checks["shift"].isChecked()
ok("a window opened on the project later has the distortion settings as they were left")

# ---- an older project (no share, haze or shift in its settings) opens with the defaults
old = tc.TrainingProject(os.path.join(TMP, "Old.training"))
old.meta["settings"] = {"distortions": {"enabled": True, "count": 3, "types": {"brightness": True}, "ranges": {}, "blur_chance": 0.5}}
old.save()
w3 = tt.make_tab(old.root)
w3.show(); app.processEvents()
w3.type_box.setCurrentIndex(w3.type_box.findData("lidar_net")); app.processEvents()
assert w3.dist_on.isChecked() and w3.dist_share.value() == lx.DEFAULT_SHARE and not w3.dist_checks["haze"].isChecked() and not w3.dist_checks["shift"].isChecked(), "no haze or shift unless asked for"
assert tc.lidar_distortions(old.settings["distortions"])["haze"] == (0.0, 0.0), "and none go to the job"
ok("a project saved before these settings existed opens with a share of 0.6 and haze and shift off")
print("trainer distortions qt ok")
import threading
for t in threading.enumerate():                      # the tab's Python finder posts back when it ends: let it end while the windows still exist
    if t is not threading.main_thread():
        t.join(10)
app.processEvents()
