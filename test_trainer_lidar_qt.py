import faulthandler; faulthandler.dump_traceback_later(290, exit=True)
"""The Trainer window with the LiDAR network type: it is offered (a ribbon button and the type list), its rows and its own right-hand page (the histogram of the dots' distances) show
only for it, the data line counts the frames and says how they are split, the suggested maximum range is one click away, the hold-out settings are kept in the project, a run with the
plain-interpolation size trains nothing, needs no torch and ends with a message that says so, a network size without torch is refused with a message about torch, and the models list shows
.oplm files and exports, imports and removes them.  Data made up (three recordings seen by a pinhole camera over a flat ground) and imported the way the Annotator imports a Gimble session."""
import json
import os
import sys
import tempfile
import time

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
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
app = QApplication([])
import numpy as np
from PIL import Image
import share_zip as sz
sz.CONFIG_PATH = os.path.join(TMP, "cfg.json")
ME = sz.set_identity({}, "Tester")
sz.save_config({"name": "Tester", "id": ME["id"]})
import trainer_core as tc, trainer_tab as tt
import lidar_model as lm

MSG = []
tt.TrainerTab._ask_download = lambda self, text, choices: None
QMessageBox.information = staticmethod(lambda p, t, x, *a, **k: MSG.append((t, x)))
QMessageBox.warning = staticmethod(lambda p, t, x, *a, **k: MSG.append((t, x)))
QMessageBox.critical = staticmethod(lambda p, t, x, *a, **k: MSG.append(("ERR " + t, x)))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
try:
    import torch  # noqa: F401
    HAVE_TORCH = True
except ImportError:
    HAVE_TORCH = False


def ok(msg):
    print("ok:", msg, flush=True)


def wait(cond, secs=120):
    t0 = time.time()
    while not cond():
        app.processEvents(); time.sleep(0.05)
        assert time.time() - t0 < secs, "timed out"


# ---------------------------------------------------------------- made-up recordings of a flat ground
W, H, HORIZON, KDEPTH = 64, 48, 20, 40.0


def make_session(name, n, seed):
    folder = os.path.join(TMP, "raw", name)
    os.makedirs(os.path.join(folder, "images"))
    os.makedirs(os.path.join(folder, "depth"))
    g = np.random.default_rng(seed)
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(n):
        rows = np.arange(H)[:, None] * np.ones((1, W))
        img = np.stack([np.clip(rows * 255.0 / H + g.normal(0, 6, (H, W)), 0, 255)] * 3, 2).astype(np.uint8)
        depth = np.zeros((H, W), np.uint16)
        v, u = np.nonzero(g.random((H, W)) < 0.12)
        keep = v > HORIZON
        v, u = v[keep], u[keep]
        z = KDEPTH / (v - HORIZON) * np.exp(g.normal(0, 0.02, len(v)))
        depth[v, u] = np.round(z * 1000).astype(np.uint16)
        Image.fromarray(img).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=92)
        Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,{len(z)},{len(z)},1.0")
    with open(os.path.join(folder, "index.csv"), "w") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(folder, "meta.json"), "w") as f:
        json.dump({"image_size": [W, H], "camera_matrix": [[60.0, 0, W / 2], [0, 60.0, H / 2], [0, 0, 1]], "distortion": [0, 0, 0, 0, 0]}, f)
    return folder


def project(name, sessions):
    tp = tc.TrainingProject(os.path.join(TMP, name + ".training"))
    tp.data.add_class("person")
    for nm, n, seed in sessions:
        tp.data.import_gimble_session(make_session(nm, n, seed))
    tp.data.save_manifest()
    tp.save()
    return tp


tp0 = project("Lid", [("ra", 30, 1), ("rb", 30, 2), ("rc", 30, 3)])
root = tp0.root
w = tt.make_tab(root)
w.show(); app.processEvents()
wait(lambda: w.env is not None)

# ---- it is offered
labels = [w.type_box.itemText(i) for i in range(w.type_box.count())]
assert labels[-1] == "Distance: LiDAR network (the picture only)" and w.type_box.itemData(w.type_box.count() - 1) == "lidar_net", labels
b = w._kind_buttons["lidar_net"]
assert b.text() == "Distance:\nLiDAR" and b.isCheckable() and "LiDAR dots" in b.toolTip(), (b.text(), b.toolTip())
spec = tc.model_types()["lidar_net"]
assert spec["lidar"] and spec["torch_only"] and not spec["numpy_only"] and not spec["distance"] and spec["sizes"] == ("baseline", "k", "t", "n", "s", "m", "l") and spec["default_size"] == "s", spec
b.click(); app.processEvents()
assert w.type_box.currentData() == "lidar_net" and b.isChecked() and w._kind() == "lidar" and w.tp.settings["model"]["type"] == "lidar_net"
assert w.kind_stack.currentIndex() == 2 and w.learn_head.text() == "LIDAR NETWORK" and "No boxes." in w.about_label.text()
assert [w.size_box.itemText(i) for i in range(w.size_box.count())] == ["Plain interpolation only (no network)", "Speck (4 channels)", "Tiny (8)", "Nano (16 channels)", "Small (24)", "Medium (32)", "Large (48)"]
assert w.size_box.currentData() == "s", w.size_box.currentData()
ok("the LiDAR network is the fifth type, with its own ribbon button, its own right-hand page, and seven sizes (plain interpolation, then Speck, Tiny, Nano, Small, Medium, Large; Small chosen)")

# ---- its rows are its own
mine = [w.lid_range, w.lid_share, w.lid_stride_train, w.lid_stride_val, w.lid_epochs, w.lid_patience, w.lid_batch, w.lid_width, w.lid_lr, w.lid_wd, w.lid_head, w.lid_bins, w.lid_soft, w.lid_weights, w.lid_support,
        w.lid_seed, w.lid_cores]
assert not any(x.isHidden() for x in mine), [i for i, x in enumerate(mine) if x.isHidden()]
assert not w.seeds.isEnabled() and not w.lrs_box.isEnabled() and not w.cont_on.isEnabled(), "no seeds-and-rates, no continuing from a model"
assert w.lid_range.value() == 0 and w.lid_range.specialValueText() == "from the dots"
assert (w.lid_stride_train.value(), w.lid_stride_val.value(), w.lid_share.value(), w.lid_epochs.value(), w.lid_batch.value(), w.lid_width.value(), w.lid_seed.value()) == (1, 1, 20, 40, 8, 320, 0)
assert w.lid_stride_train.specialValueText() == "every picture" and w.lid_stride_train.prefix() == "one in ", "1 is every picture, 11 reads 'one in 11'"
assert not hasattr(w, "lid_hold") and not hasattr(w, "lid_block") and not hasattr(w, "lid_gap"), "the Hold out, Block and Gap boxes are gone: the recordings and the strides are the one way"
assert w.lid_patience.value() == 0 and w.lid_patience.specialValueText() == "never", "stopping early is off ('never') until it is asked for"
assert w.lid_weights.isChecked() and w.lid_weights.text() == "Weight cells by how well their dots agree", "the cell weights are on until they are switched off"
assert "held-out score counts every dot once" in w.lid_weights.toolTip() and "fifth" in w.lid_weights.toolTip(), w.lid_weights.toolTip()
assert w.lid_support.isChecked() and "insufficient LiDAR support" in w.lid_support.text() and tc.LIDAR_DEFAULTS["support"] is True, "the network says where it cannot tell until that is switched off"
assert "black" in w.lid_support.toolTip() and "not \"far\"" in w.lid_support.toolTip() and "older Trainer" in w.lid_support.toolTip(), w.lid_support.toolTip()
assert w.lid_head.currentData() == "bins" and [w.lid_head.itemData(i) for i in range(w.lid_head.count())] == ["bins", "number"], "the network answers with distance ranges until it is told otherwise"
assert (w.lid_bins.value(), w.lid_soft.value()) == (64, 10) and w.lid_bins.isEnabled() and w.lid_soft.isEnabled()
assert "older Trainer" in w.lid_head.toolTip() and "median" in w.lid_head.toolTip(), w.lid_head.toolTip()
w.lid_head.setCurrentIndex(w.lid_head.findData("number")); app.processEvents()
assert not w.lid_bins.isEnabled() and not w.lid_soft.isEnabled(), "the number of ranges and the softness mean nothing for a one-number answer"
w.lid_head.setCurrentIndex(w.lid_head.findData("bins")); app.processEvents()
assert w.lid_bins.isEnabled() and w.lid_soft.isEnabled()
for k in ("lid_range", "lid_share", "lid_stride_train", "lid_stride_val", "lid_epochs", "lid_patience", "lid_batch", "lid_width", "lid_lr", "lid_wd", "lid_head", "lid_bins", "lid_soft", "lid_weights", "lid_support", "lid_seed", "lid_cores"):
    assert tt.HINTS.get(k), f"the row {k} has a hint"
# the weight decay: a dropdown of three levels directly under the learning rate, soft (what every run used) until it is changed
assert [(w.lid_wd.itemData(i), w.lid_wd.itemText(i)) for i in range(w.lid_wd.count())] == [("soft", "Soft (1e-4, as before)"), ("moderate", "Moderate (0.01)"), ("aggressive", "Aggressive (0.05)")]
assert w.lid_wd.currentData() == "soft" and tc.LIDAR_DEFAULTS["weight_decay"] == "soft", "a new project trains with soft weight decay, the number every run used before the setting"
assert "1e-4" in w.lid_wd.toolTip() and "Moderate is 0.01" in w.lid_wd.toolTip() and "Aggressive is 0.05" in w.lid_wd.toolTip() and "learning rate times" in w.lid_wd.toolTip(), w.lid_wd.toolTip()
def form_of(widget):
    """The form layout (somewhere in the layouts of its parent) that holds the widget."""
    from PyQt6.QtWidgets import QFormLayout
    stack = [widget.parentWidget().layout()]
    while stack:
        lo = stack.pop()
        if lo is None:
            continue
        if isinstance(lo, QFormLayout) and lo.getWidgetPosition(widget)[0] >= 0:
            return lo
        stack.extend(lo.itemAt(i).layout() for i in range(lo.count()))
    return None


lay = form_of(w.lid_wd)
assert lay is not None and form_of(w.lid_lr) is lay and form_of(w.lid_head) is lay, "the learning rate, the weight decay and the answer are rows of one form"
pos = {name: lay.getWidgetPosition(getattr(w, name))[0] for name in ("lid_lr", "lid_wd", "lid_head")}
assert pos["lid_wd"] == pos["lid_lr"] + 1 and pos["lid_head"] == pos["lid_wd"] + 1, f"Weight decay is the row directly under Learning rate (and above Answer with): {pos}"
assert lay.labelForField(w.lid_wd).text() == "Weight decay"
ok("the Weight decay dropdown: soft, moderate, aggressive, soft by default, with a hint, directly under Learning rate")
w.type_box.setCurrentIndex(w.type_box.findData("yolo")); app.processEvents()
assert all(x.isHidden() for x in mine) and w.kind_stack.currentIndex() == 1, "the rows of the LiDAR network are not shown for a detector"
assert w.size_box.currentData() == "m", "a detector starts at its own size (Medium), not the LiDAR network's"
w.size_box.setCurrentIndex(w.size_box.findData("l")); app.processEvents()
w.type_box.setCurrentIndex(w.type_box.findData("lidar_net")); app.processEvents()
assert not any(x.isHidden() for x in mine)
assert w.size_box.currentData() == "s", "a detector's Large is not carried into the LiDAR network: it starts at Small"
ok("the LiDAR rows (range, held-out share, the two strides, epochs, batch, width, rate, seed) show for this type and for no other, each with a hint")

# ---- the data: frames, the split, the histogram of the dots (the frame count shows at once; the rest is worked out when Count is pressed)
assert "90 frames with LiDAR in 3 recordings" in w.lid_info.text() and "press Count" in w.lid_info.text() and w._lid_stats is None and not w.lid_suggest.isEnabled(), w.lid_info.text()
w.count_data()
wait(lambda: not getattr(w, "_lid_busy", False) and getattr(w, "_lid_stats", None) is not None)
plan = w.tp.lidar_plan(w._params())
assert len(plan["frames"]) == 90 and plan["split"]["train"] + plan["split"]["val"] + plan["split"].get("gap", 0) == 90, plan["split"]
text = w.lid_info.text()
sp = plan["split"]
assert text.startswith("90 frames with LiDAR in 3 recordings (0 annotated; the network needs no boxes). "), text[:140]
assert f"Used: {sp['train']:,} to train on (every picture) and {sp['val']:,} to score on (every picture)" in text and "recordings held out (" in text and "dots in" in text and "maximum range" in text, text
assert w.data_info.text() == text.split("\n")[0], "the data line says the first sentence"
assert w.lid_info.text().count("\n") >= 1
st = w._lid_stats
assert st["dots"] > 1000 and 5 <= st["suggested_range"] <= 200 and st["suggested_range"] % 5 == 0, st["suggested_range"]
assert w.lid_hist.bars()[0] and w.lid_hist.range_m == st["suggested_range"], "the histogram draws the dots, the range line at the suggestion while the range is 'from the dots'"
assert w.lid_suggest.isEnabled()
ok("the data line counts 90 frames in 3 recordings and how they split, the histogram is drawn from the training frames' dots and the range is suggested")

# ---- the suggested range
assert w.lid_range.value() == 0
w.lid_suggest.click(); app.processEvents()
assert w.lid_range.value() == int(round(st["suggested_range"])) and w._lidar_range() == float(w.lid_range.value()), w.lid_range.value()
wait(lambda: not getattr(w, "_lid_busy", False))
assert w.lid_hist.range_m == float(w.lid_range.value())
w.lid_range.setValue(37); app.processEvents()
wait(lambda: not getattr(w, "_lid_busy", False))
assert w.lid_hist.range_m == 37.0 and "maximum range 37 m" in w.lid_info.text(), w.lid_info.text()
assert w.tp.settings["model"]["params"]["range_m"] == 37.0
w.lid_range.setValue(0); app.processEvents()
assert w.tp.settings["model"]["params"]["range_m"] is None, "'from the dots' is saved as nothing: the run takes the suggestion"
ok("one click sets the suggested range, a typed range changes the histogram and the words, and 'from the dots' is kept as no range")

# ---- the share, the strides and the training settings are kept in the project
w.lid_share.setValue(33); w.lid_stride_train.setValue(2); w.lid_stride_val.setValue(3)
w.lid_seed.setValue(5); w.lid_epochs.setValue(3); w.lid_batch.setValue(2); w.lid_width.setValue(128)
w.lid_patience.setValue(12)
w.lid_weights.setChecked(False)
w.lid_support.setChecked(False)
w.lid_bins.setValue(48); w.lid_soft.setValue(15)
assert w.lid_cores.value() == 0 and w.lid_cores.specialValueText() == "automatic", "the cores box starts at automatic"
w.lid_cores.setValue(6)
w.lid_lr.setText("0.005"); w.lid_lr.editingFinished.emit(); app.processEvents()               # (typed: the box tells the window only then)
w.lid_wd.setCurrentIndex(w.lid_wd.findData("moderate")); app.processEvents()
wait(lambda: not getattr(w, "_lid_busy", False))
saved = w.tp.settings["model"]["params"]
assert saved == {"range_m": None, "share": 33, "stride_train": 2, "stride_val": 3, "seed": 5, "lr": 0.005, "epochs": 3, "batch": 2, "width": 128, "patience": 12, "weights": False, "support": False,
                 "head": "bins", "bins": 48, "softness": 15, "cores": 6, "calibration": "", "weight_decay": "moderate", "slam": "off", "slam_cutoff": 0.75, "fixes": "on"}, saved
assert w.tp.lidar_params()["weight_decay"] == "moderate"
assert w.tp.lidar_params({"epochs": 5})["weight_decay"] == "soft", "settings saved before the weight decay setting existed train with soft, as they always did"
assert w.tp.lidar_params({"weight_decay": "extreme"})["weight_decay"] == "soft" and w.tp.lidar_params({"weight_decay": "AGGRESSIVE"})["weight_decay"] == "aggressive", "a level that is not one is soft; case is ignored"
assert w.tp.lidar_params()["cores"] == 6 and tc.LIDAR_DEFAULTS["cores"] == 0, "the cores box is saved with the other numbers; a new project says automatic"
assert w.tp.lidar_params()["patience"] == 12 and w.tp.lidar_params()["weights"] is False
assert w.tp.lidar_params({"epochs": 5})["weights"] is True and tc.LIDAR_DEFAULTS["weights"] is True, "settings saved before the tick box existed train with the weights, like a new project"
old = w.tp.lidar_params({"epochs": 5})
assert old["support"] is True and w.tp.lidar_params()["support"] is False, "settings saved before the support answer existed train with it, like a new project; a project that switched it off keeps it off"
assert (old["head"], old["bins"], old["softness"]) == ("bins", 64, 10) and tc.LIDAR_DEFAULTS["head"] == "bins", "settings saved before the distance ranges existed train with them, like a new project"
assert (old["stride_train"], old["stride_val"], old["share"]) == (1, 1, 20), "settings saved before the strides existed use every picture"
assert "holdout" not in old and "block" not in old and "gap" not in old, "the old hold-out settings are not carried"
plan = w.tp.lidar_plan()
sp = plan["split"]
assert sp["mode_used"] == "recordings" and len(sp["val_sessions"]) == 1 and sp["share_got"] == 30 / 90, sp
assert (sp["val"], sp["train"], sp["skip"]) == (10, 30, 50), "one of three recordings (30 pictures) is held out: one in 3 of them scores (10); two recordings of 30, one in 2 of them trains (30); the other 50 are skipped"
txt = w.lid_info.text()
assert "1 of 3 recordings held out (33.3 % of the pictures)." in txt and "Used: 30 to train on (one picture in 2) and 10 to score on (one picture in 3)." in txt, txt
w.tp.save(); w.close(); app.processEvents()
w = tt.make_tab(root)
w.show(); app.processEvents()
wait(lambda: w.env is not None)
assert w.type_box.currentData() == "lidar_net"
assert (w.lid_share.value(), w.lid_stride_train.value(), w.lid_stride_val.value(), w.lid_seed.value(), w.lid_epochs.value(), w.lid_batch.value(), w.lid_width.value()) == (33, 2, 3, 5, 3, 2, 128)
assert w.lid_patience.value() == 12, "the stop-early setting is kept in the project too"
assert not w.lid_weights.isChecked(), "and so is the cell-weights tick box"
assert not w.lid_support.isChecked(), "and so is the \"insufficient LiDAR support\" tick box"
assert w.lid_head.currentData() == "bins" and (w.lid_bins.value(), w.lid_soft.value()) == (48, 15), "and so are the distance ranges and the softness"
assert abs(w.lid_lr.value() - 0.005) < 1e-12 and w.lid_range.value() == 0
assert w.lid_wd.currentData() == "moderate", "and so is the weight decay"
assert "Used: 30 to train on (one picture in 2) and 10 to score on (one picture in 3)." in w.lid_info.text(), "the words are there before Count (from the manifest alone)"
ok("the share, the two strides and the training settings are kept in the project: a window opened on it later has them (one of three recordings held out: 30 train and 10 score)")

# ---- the table lists the recordings the run reads; a mark by hand is kept and moves the rest
assert not w.sets_table.isColumnHidden(4) and w.sets_table.rowCount() == 3 and w.sets_table.horizontalHeaderItem(0).text() == "Recording"
names = [w.sets_table.item(r, 0).text() for r in range(3)]
assert names == sorted(names) and [w.sets_table.item(r, 1).text() for r in range(3)] == ["30", "30", "30"]
combo = lambda r: w.sets_table.cellWidget(r, 3)
assert [combo(0).itemText(i) for i in range(combo(0).count())] == ["Automatic", "Training", "Validation"] and all(combo(r).currentData() == "auto" for r in range(3))
held = sp["val_sessions"][0]
now = [w.sets_table.item(r, 4).text() for r in range(3)]
assert now[names.index(held)] == "Validation: 10 used" and sorted(now).count("Training: 15 used") == 2, now
other = next(n for n in names if n != held)
combo(names.index(other)).setCurrentIndex(2); app.processEvents()                                  # Validation, by hand
assert w.tp.lidar_pins() == {other: "val"}, w.tp.lidar_pins()
wait(lambda: not getattr(w, "_lid_busy", False))
sp = w.tp.lidar_plan()["split"]
assert sp["val_sessions"] == [other] and sp["val"] == 10 and sp["train"] == 30, "the recording marked by hand is held out, and it already makes the share: the automatic one goes back to training"
now = [w.sets_table.item(r, 4).text() for r in range(3)]
assert now[names.index(other)] == "Validation: 10 used" and now[names.index(held)] == "Training: 15 used", now
w.tp.save()
assert json.load(open(w.tp.file))["settings"]["lidar_pins"] == {other: "val"}, "kept with the settings (a Workbench block keeps those), by the recording's name"
combo(names.index(other)).setCurrentIndex(1); app.processEvents()                                 # Training, by hand
sp = w.tp.lidar_plan()["split"]
assert other not in sp["val_sessions"] and len(sp["val_sessions"]) == 1 and w.tp.lidar_pins() == {other: "train"}, sp
combo(names.index(other)).setCurrentIndex(0); app.processEvents()                                 # back to Automatic
assert w.tp.lidar_pins() == {}, "Automatic gives the recording back to the share"
wait(lambda: not getattr(w, "_lid_busy", False))
w.count_data()
wait(lambda: not getattr(w, "_lid_busy", False) and getattr(w, "_lid_stats", None) is not None)
assert [w.sets_table.cellWidget(r, 3).currentData() for r in range(3)] == ["auto"] * 3
w.type_box.setCurrentIndex(w.type_box.findData("yolo")); app.processEvents()
assert w.sets_table.isColumnHidden(4) and w.sets_table.horizontalHeaderItem(0).text() == "Set" and w.sets_table.rowCount() == 3, "a detector's table is the project's own sets"
assert [w.sets_table.cellWidget(0, 3).itemText(i) for i in range(3)] == ["Training", "Validation", "Split in blocks"], "with the roles it always had"
w.type_box.setCurrentIndex(w.type_box.findData("lidar_net")); app.processEvents()
assert w.sets_table.rowCount() == 3 and not w.sets_table.isColumnHidden(4), "back to the LiDAR network: the recordings are listed again"
w.lid_stride_train.setValue(1); w.lid_stride_val.setValue(1); w.lid_share.setValue(20); app.processEvents()
wait(lambda: not getattr(w, "_lid_busy", False))
ok("the table lists the 3 recordings with Automatic / Training / Validation and what each comes to; a mark by hand is kept by name with the settings and moves the share; Automatic gives it back")

# ---- a network size without torch is refused, in words about torch
if not HAVE_TORCH:
    w.size_box.setCurrentIndex(w.size_box.findData("s")); app.processEvents()
    assert "torch is not installed" in w.env_label.text() and "Plain interpolation only" in w.env_label.text(), w.env_label.text()
    MSG.clear(); w.start()
    assert MSG and "torch" in MSG[-1][1] and "Plain interpolation only" in MSG[-1][1], MSG
    assert w.job is None and w._prep is None and (not os.path.isdir(w.tp.runs_dir) or not os.listdir(w.tp.runs_dir)), "nothing was prepared"
    ok("a network size with no torch is refused with a message that names torch and the size that needs none")
else:
    print("note: torch is installed here, so the refusal without torch is not tested", flush=True)

# ---- the plain-interpolation size needs no torch and trains nothing
w.size_box.setCurrentIndex(w.size_box.findData("baseline")); app.processEvents()
assert "Training is not possible" not in w.env_label.text() and "torch is not installed" not in w.env_label.text() and "numpy" in w.env_label.text(), w.env_label.text()
assert w.btn_train.isEnabled(), "the plain-interpolation size is allowed without torch"
w.lid_range.setValue(30); w.name_edit.setText("Stride run"); w.lid_stride_train.setValue(2); w.lid_stride_val.setValue(3); app.processEvents()
for i in sorted(w.tp.data.manifest["images"]):                                         # every frame gets a box with a confirmed distance of 8 m (24 pixels high on a 48 pixel picture)
    w.tp.data.set_boxes(i, [(0, 0.5, 0.5, 0.25, 0.5)], distances=[{"distance_m": 8.0, "u": 32, "v": 24}])
w.tp.data.save_manifest()
os.makedirs(w.tp.distance_dir(), exist_ok=True)
pin = os.path.join(w.tp.distance_dir(), "pinhole_test.opdm")                           # a geo model that is exactly right for them: d = k / (10 x 24 pixels), k = 1920
json.dump({"format": "opara-distance-model-v1", "family": "pinhole", "id": "pin", "imgsz": 640, "nc": 1, "names": ["person"], "params": {"k": [1920.0]}}, open(pin, "w"))
lidar_file = lm.write(os.path.join(w.tp.distance_dir(), "other_net.oplm"), lm.make_header("n", (64, 48), (W, H), 30.0, 0.3), b"w")
wait(lambda: not getattr(w, "_lid_busy", False))
MSG.clear(); w.start()
wait(lambda: w.job is not None or w._prep is None and "did not start" in w.run_label.text())
assert w.job is not None, (w.run_label.text(), w.log.toPlainText()[-500:], MSG[-2:])
wait(lambda: w.job is None and not w.btn_stop.isEnabled(), 150)
log = w.log.toPlainText()
assert w.run_label.text().startswith("Plain interpolation only, no network was trained, so no model was made."), (w.run_label.text(), log[-1500:])
assert "training frames," in log and "plain interpolation at" in log and "given 100 % of the other dots" in log and "Traceback" not in log, log[-1500:]
assert not MSG, MSG
runs = sorted(os.listdir(w.tp.runs_dir))
assert len(runs) == 1 and runs[0].endswith("_lidar_net_baseline"), runs
run = os.path.join(w.tp.runs_dir, runs[0])
fr = json.load(open(os.path.join(run, "lidar", "frames.json"), encoding="utf-8"))
sp = w.tp.lidar_plan()["split"]
assert len(fr["train"]) == sp["train"] and len(fr["val"]) == sp["val"] and fr["split"]["mode_used"] == "recordings" and fr["camera"]["image_size"] == [W, H] and fr["camera"]["camera_matrix"], "frames.json is the plan"
assert all(os.path.isfile(r["image"]) and os.path.isfile(r["depth"]) for r in fr["train"] + fr["val"]), "the run has its own copy of the pictures and depth images"
assert not {r["id"] for r in fr["train"]} & {r["id"] for r in fr["val"]}, "no frame is on both sides"
assert os.path.isfile(os.path.join(run, "baseline.json")) and json.load(open(os.path.join(run, "result.json")))["ok"] is True
nval = len(fr["val"])
assert nval > 0 and len(fr["boxes"]) == nval and {b["frame"] for b in fr["boxes"]} == {r["id"] for r in fr["val"]} and all(b["truth"] == 8.0 and b["cls"] == "person" for b in fr["boxes"]), "the boxes frozen are those of the held-out frames"
assert json.load(open(os.path.join(run, "job.json")))["geo_models"] == [pin], "the geo models of the project go to the job, a LiDAR network does not"
jb = json.load(open(os.path.join(run, "job.json")))
assert jb["patience"] == 12 and jb["params"]["patience"] == 12, "the stop-early setting of the window goes to the training job"
assert jb["model_name"] == "Stride run" and jb["trainer"] == "Stride run", "the name typed in Model name goes to the job apart from who trained it"
assert (fr["split"]["train_stride"], fr["split"]["val_stride"], fr["split"]["skip"]) == (2, 3, 50) and len(fr["split"]["val_sessions"]) == 1, "frames.json says what was used"
assert (len(fr["train"]), len(fr["val"])) == (30, 10) and "50 skipped by the strides (one in 2 trains, one in 3 is scored)" in log, "one picture in 2 of the two training recordings, one in 3 of the held-out one, the rest skipped (said in the log)"
assert jb["params"]["weights"] is False, "so does the cell-weights tick box"
assert (jb["params"]["head"], jb["params"]["bins"], jb["params"]["softness"]) == ("bins", 48, 15), "and the distance ranges and the softness"
assert jb["params"]["weight_decay"] == "moderate", "and the weight decay"
bx = json.load(open(os.path.join(run, "result.json")))["boxes"]
assert bx["n_boxes"] == nval and [m["name"] for m in bx["methods"]] == ["dots around the box", "pinhole_test"] and all(m["n"] == nval for m in bx["methods"]), bx
assert abs(bx["methods"][1]["median_rel"]) < 1e-9 and bx["methods"][0]["median_rel"] is not None, "the geo model made for these boxes is exactly right; the dots around the box say something"
assert f"Box by box: {nval} held-out boxes with a confirmed distance" in log and "  pinhole_test" in log, log[-2500:]
os.remove(pin); os.remove(lidar_file); w.refresh_models()
assert w.models_list.count() == 0, "a run that trains nothing makes no model"
assert not os.path.exists(w.tp.distance_dir()) or not [f for f in os.listdir(w.tp.distance_dir()) if f.endswith(".oplm")], "no file in the project's Distance folder"
ok("the plain-interpolation size runs without torch: the frames are frozen (train and held out, no overlap), the baseline is printed first, and no model is made")

# ---- a project with no LiDAR frames says so, and refuses a run
tpn = tc.TrainingProject(os.path.join(TMP, "None.training"))
tpn.data.add_class("person")
tpn.data.save_manifest(); tpn.set_settings({"model": {"type": "lidar_net", "size": "baseline"}}); tpn.save()
wn = tt.make_tab(tpn.root)
wn.show(); app.processEvents()
wait(lambda: wn.env is not None)
wait(lambda: "No picture has a LiDAR depth image" in wn.lid_info.text())
assert "Import a Gimble recording in the Annotator" in wn.data_info.text() and not wn.lid_suggest.isEnabled() and not wn.lid_view.isEnabled(), wn.data_info.text()
MSG.clear(); wn.start()
wait(lambda: bool(MSG), 60)
assert wn.job is None and len(MSG) == 1 and MSG[0][1].startswith("None of the pictures has a LiDAR depth image.") and "(Data > Import session)" in MSG[0][1], MSG
assert wn.run_label.text() == "Training did not start." and "Training did not start: None of the pictures has a LiDAR depth image." in wn.log.toPlainText(), (wn.run_label.text(), wn.log.toPlainText())
assert not os.path.isdir(wn.tp.runs_dir) or not os.listdir(wn.tp.runs_dir), "no run folder was left behind"
wn.close()
ok("a project with no LiDAR depth images says so in the data line and refuses a run with words about importing a Gimble recording")

# ---- the models list: .oplm files next to the others
dist = w.tp.distance_dir()
os.makedirs(dist, exist_ok=True)
cam = {"image_size": [W, H], "camera_matrix": [[60.0, 0, W / 2], [0, 60.0, H / 2], [0, 0, 1]], "warnings": [], "consistent": True}
hdr = lm.make_header("s", (64, 48), (W, H), 30.0, 0.3, camera=cam, params=98765, scores={"dist_median_err": 0.081, "dist_within_20": 0.8, "dist_mae_m": 1.2}, trained={"trainer": "Tester"})
mine = lm.write(os.path.join(dist, "lidar_s_test.oplm"), hdr, b"not real weights")
open(os.path.join(dist, "junk.oplm"), "w").write("not a model")
w.refresh_models()
assert w.models_list.count() == 1, [w.models_list.item(i).text() for i in range(w.models_list.count())]
item = w.models_list.item(0)
assert item.text().startswith("LiDAR network Small   the picture only   ") and "up to 30 m" in item.text() and "distance error 8%" in item.text(), item.text()
assert item.data(0x100) == mine and "64 x 48 pixels" not in item.toolTip().split("Camera:")[0] and "Camera: 64 x 48 pixels, focal length about 60 pixels" in item.toolTip(), item.toolTip()
assert "lidar_s_test.oplm" in item.toolTip() and "sees up to 30 m" in item.toolTip()
w.models_list.setCurrentRow(0)
out = os.path.join(TMP, "exported", "lidarnet")
asked = []
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (asked.append(a[3] if len(a) > 3 else k.get("filter")), (out, ""))[1])
w.export_model()
assert os.path.isfile(out + ".oplm") and w.status.text() == "Exported lidarnet.oplm." and asked and "oplm" in asked[0], (w.status.text(), asked)
assert lm.read_header(out + ".oplm")["range_m"] == 30.0 and lm.read_weights(out + ".oplm") == b"not real weights", "the exported file is the same file"
w.remove_model()
assert w.models_list.count() == 0 and not os.path.exists(mine) and os.path.exists(os.path.join(dist, "junk.oplm")), "removing takes the model away and touches nothing else"
QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([out + ".oplm"], ""))
MSG.clear(); w.import_model()
assert w.models_list.count() == 1 and w.models_list.item(0).text().startswith("LiDAR network Small") and not MSG, (MSG, w.models_list.count())
assert w.models_list.item(0).data(0x100).endswith(".oplm") and lm.read_header(w.models_list.item(0).data(0x100))["size"] == "s"

# ---- the heat-map viewer: a button next to "Suggest", opens on the project's frames with the chosen network as the source
import lidar_view_dialog as lvd
assert w.lid_view.text() == "View heat map..." and w.lid_view.isEnabled() and w.lid_suggest.isEnabled(), "the button is there and enabled while the project has dots"
w.models_list.setCurrentRow(0)
imported = w.models_list.item(0).data(0x100)
w.lid_view.click(); app.processEvents()
dv = w._view_dialog
assert isinstance(dv, lvd.LidarViewDialog) and dv.isVisible() and dv.frame_list.count() > 0 and dv.only_val.isChecked(), "the viewer opens on the held-out frames"
assert dv.source.currentData() == imported and dv.source.currentText().startswith("Network: lidarnet.oplm"), dv.source.currentText()
wait(lambda: not dv.status.text().startswith("Running the network"), 60)
if not HAVE_TORCH:
    assert dv.status.text().startswith("PyTorch is not installed in this Python"), dv.status.text()
assert dv.canvas.image is not None and dv.canvas.W == W and dv.canvas.H == H, "whatever the network does, the picture is shown"
dv.close(); app.processEvents()
w.models_list.setCurrentRow(-1); w.models_list.setCurrentItem(None); app.processEvents()
w.lid_view.click(); app.processEvents()
dv = w._view_dialog
assert dv.source.currentData() is None and dv.heat_label == "interpolation" and dv.heat is not None and dv.status.text() == "Plain interpolation of this frame's own LiDAR dots.", "with no network chosen the map is the plain interpolation"
dv.close(); app.processEvents()
ok("the heat-map viewer: a button that is on while there are dots, opens on the held-out frames, takes the network chosen in the list as its source (or the plain interpolation), and shows the picture whatever the network does")

# ---- the diagnostic window: a button beside "View heat map...", showing the report the training job kept in the chosen network's file
import lidar_diag_dialog as ldd
assert w.lid_diag.text() == "Diagnostic..." and w.lid_diag.isEnabled(), "the button is there"
row_of = lambda path: next(i for i in range(w.models_list.count()) if w.models_list.item(i).data(0x100) == path)      # noqa: E731
def layout_of(widget, layout):
    for i in range(layout.count()):
        sub = layout.itemAt(i).layout()
        if sub is not None:
            if sub.indexOf(widget) >= 0:
                return sub
            found = layout_of(widget, sub)
            if found is not None:
                return found
    return None
brow = layout_of(w.lid_diag, w.lid_view.parentWidget().layout())
assert brow is not None and brow.indexOf(w.lid_suggest) < brow.indexOf(w.lid_view) < brow.indexOf(w.lid_diag), "the button is in the row with the other two, after them"
w.models_list.setCurrentRow(-1); w.models_list.setCurrentItem(None); app.processEvents()
MSG.clear()
assert w._lidar_diag_open() is None and MSG and MSG[-1][0] == "Diagnostic" and MSG[-1][1].startswith("Choose a LiDAR network (.oplm) in the list of models first."), MSG
w.models_list.setCurrentRow(row_of(imported))
MSG.clear(); w.lid_diag.click(); app.processEvents()
assert MSG and "has no diagnostic report" in MSG[-1][1] and "lidarnet.oplm" in MSG[-1][1] and getattr(w, "_diag_dialog", None) is None, MSG
REPORT = "LiDAR network diagnostic\nmade 2026-12-06 01:00\n\n== key numbers ==\n  held-out median error 16.3 %\n"
dh = lm.make_header("t", (64, 48), (W, H), 30.0, 0.3, camera=cam, params=312168, scores={"dist_median_err": 0.163, "dist_within_20": 0.6, "dist_mae_m": 1.5}, trained={"trainer": "Tester", "diagnostic": REPORT})
with_diag = lm.write(os.path.join(dist, "lidar_t_diag.oplm"), dh, b"not real weights")
w.refresh_models()
w.models_list.setCurrentRow(row_of(with_diag))
MSG.clear(); w.lid_diag.click(); app.processEvents()
dd = w._diag_dialog
assert not MSG and isinstance(dd, ldd.LidarDiagnosticDialog) and dd.isVisible() and dd.view.toPlainText() == REPORT and dd.model_path == with_diag, MSG
assert "lidar_t_diag.oplm" in dd.windowTitle() and dd.view.isReadOnly()
dd.close(); app.processEvents()
assert tc.lidar_diagnostic(with_diag) == REPORT and tc.lidar_diagnostic(imported) is None and tc.lidar_diagnostic(os.path.join(TMP, "missing.oplm")) is None and tc.lidar_diagnostic(None) is None
for odd in ("   \n", 5, None, ["x"]):
    odd_path = lm.write(os.path.join(dist, "odd.oplm"), lm.make_header("t", (64, 48), (W, H), 30.0, 0.3, trained={"diagnostic": odd}), b"w")
    assert tc.lidar_diagnostic(odd_path) is None, f"a diagnostic of {odd!r} is no diagnostic"
os.remove(odd_path)
w.refresh_models()
ok("the diagnostic button: asks for a LiDAR network when none is chosen, says a network trained before the report existed has none, and opens the report kept in the file in a window that cannot be edited")
class Url:
    def __init__(self, p): self.p = p
    def toLocalFile(self): return self.p
class Mime:
    def __init__(self, ps): self.ps = ps
    def urls(self): return [Url(p) for p in self.ps]
class Ev:
    def __init__(self, ps): self.m = Mime(ps); self.ok = False
    def mimeData(self): return self.m
    def acceptProposedAction(self): self.ok = True
ev = Ev([out + ".oplm"]); w.dragEnterEvent(ev)
assert ev.ok, "a dragged .oplm file is accepted"
ok("a LiDAR network is listed with its size, its range and its error (a file that is not one is left out), and it is exported, removed, imported and dragged in like the other distance models")

w.close()
print("trainer lidar qt ok", flush=True)
