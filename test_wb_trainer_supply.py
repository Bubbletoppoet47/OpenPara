"""A Trainer block of the Workbench opens with NO pictures and takes what a model needs when Start training is pressed.  Opening copies nothing; the LiDAR network reads every
picture with a depth image where the Annotator keeps it (annotated or not: most of a Gimble recording is not annotated), shows the count before any copy, and its run copies
(links) what it uses into its own folder; a model with boxes takes the annotated pictures at Start, once (a second Start does not take them again); Cancel and an error end the start
cleanly.  Made-up recordings (a pinhole camera over a flat ground) imported the way the Annotator imports a Gimble session.
python test_wb_trainer_supply.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import json
import os
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor"]}')      # (the add-ons are not installed: that would download their packages; their tab kinds are put in below, from their own manifests)
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
for n in ("workbench",):
    shutil.copytree(os.path.join(HERE, "dev_addons", n), os.path.join(DEV, n), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)
ANN = os.path.join(HERE, "addons_src", "annotator", "app")
TRN = os.path.join(HERE, "addons_src", "trainer")
sys.path.insert(0, ANN)
sys.path.insert(0, os.path.dirname(ANN))
sys.path.insert(0, TRN)

T = tempfile.mkdtemp(prefix="opara_wbtr_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
MSGS = []
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
SAVE = {"path": ""}
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (SAVE["path"], ""))
import numpy as np
import cv2
import qtk
import share_zip as sz
sz.CONFIG_PATH = os.path.join(T, "annotator_cfg.json")
json.dump({"models_prompt_done": True, "name": "Tester", "id": "tester1"}, open(sz.CONFIG_PATH, "w"))
for _n in ("info", "warn", "error"):
    setattr(qtk, _n, lambda parent, title, text, _n=_n: None)
qtk.yesno = lambda *a, **k: True
qtk.ask_string = lambda *a, **k: "Tester"
import addons
import ext
addons.startup()
addons.register_extensions(ext)
_ANN_SPEC = dict(json.load(open(os.path.join(HERE, "addons_src", "annotator", "addon.json")))["tabs"][0], aid="annotator")
_TR_SPEC = dict(json.load(open(os.path.join(TRN, "addon.json")))["tabs"][0], aid="trainer")
_tab_kinds = addons.tab_kinds
addons.tab_kinds = lambda: {**_tab_kinds(), "annotator": _ANN_SPEC, "trainer": _TR_SPEC}

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


import annotator_core as ac
import model_library as ml
FAKE = os.path.join(T, "fake_train.py")
open(FAKE, "w").write(f'''import os, sys, time
sys.path.insert(0, {TRN!r})
import job_common as jc
job = jc.load_job()
print("fake training", job["classes"], job["counts"], flush=True)
for e in range(2):
    print("epoch", e, flush=True); time.sleep(0.1)
best = os.path.join(job["run_dir"], "best.pt"); open(best, "wb").write(b"weights" * 40)
sys.exit(jc.finish(job, best, {{"epoch": 1, "total_epochs": 2, "map50": 0.6, "map50_95": 0.4}}))
''')
ext.add_model_trainer("fake", label="Fake model", script=FAKE, sizes=("n", "s"), default_size="n")
import gpd_app
import trainer_core as tc
import trainer_tab as tt
import wb_nodes
import wb_project as wp
import wb_tab
import wb_tools  # noqa: F401 (registers the adapters)
import wb_models
import wb_trainer
tt.TrainerTab.check_env = lambda self: None                  # (looking for Pythons runs programs: not here)
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project


def pump(n=10, dt=0.03):
    for _ in range(n):
        app.processEvents()
        time.sleep(dt)


def stamp(nid, key="document"):
    return P.cell(nid, key)["stamp"]


def st(nid, key):
    return P.status(nid, key)


def video(name, shift=0):
    p = os.path.join(T, name)
    vw = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 120))
    for i in range(12):
        fr = np.full((120, 160, 3), 30 + i * 5 + shift, np.uint8)
        cv2.rectangle(fr, (30 + i * 3, 30), (90 + i * 3, 90), (0, 200, 0), -1)
        vw.write(fr)
    vw.release()
    return p


def make_dataset(folder, n_boxed=4, with_distance=True):
    """An annotator project folder with annotated pictures; the first ones have a LiDAR distance on their box."""
    pr = ac.Project(folder, default_classes=["cup", "bottle"])
    pr.editor_id = "tester1"
    pr.import_video(video(os.path.basename(folder) + ".mp4"), stride=3, session_name="setA")
    ids = sorted(pr.manifest["images"])
    for k, i in enumerate(ids[:n_boxed]):
        pr.set_boxes(i, [(k % 2, 0.5, 0.5, 0.3, 0.3)], distances=[{"distance_m": 2.0 + k, "u": 80, "v": 60}] if with_distance and k < 2 else None)
    pr.save_manifest()
    return pr



W_, H_, HORIZON, KDEPTH = 64, 48, 20, 40.0


def make_session(name, n, seed):
    folder = os.path.join(T, "raw", name)
    os.makedirs(os.path.join(folder, "images"))
    os.makedirs(os.path.join(folder, "depth"))
    g = np.random.default_rng(seed)
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(n):
        rows = np.arange(H_)[:, None] * np.ones((1, W_))
        img = np.stack([np.clip(rows * 255.0 / H_ + g.normal(0, 6, (H_, W_)), 0, 255)] * 3, 2).astype(np.uint8)
        depth = np.zeros((H_, W_), np.uint16)
        v, u = np.nonzero(g.random((H_, W_)) < 0.12)
        keep = v > HORIZON
        v, u = v[keep], u[keep]
        z = KDEPTH / (v - HORIZON) * np.exp(g.normal(0, 0.02, len(v)))
        depth[v, u] = np.round(z * 1000).astype(np.uint16)
        cv2.imwrite(os.path.join(folder, "images", f"{k:06d}.jpg"), img)
        cv2.imwrite(os.path.join(folder, "depth", f"{k:06d}.png"), depth)
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,{len(z)},{len(z)},1.0")
    with open(os.path.join(folder, "index.csv"), "w") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(folder, "meta.json"), "w") as f:
        json.dump({"image_size": [W_, H_], "camera_matrix": [[60.0, 0, W_ / 2], [0, 60.0, H_ / 2], [0, 0, 1]], "distortion": [0, 0, 0, 0, 0]}, f)
    return folder


def wait(cond, secs=120):
    t0 = time.time()
    while not cond():
        app.processEvents()
        time.sleep(0.05)
        assert time.time() - t0 < secs, "timed out"


def picture_files(folder):
    return [f for _r, _d, fs in os.walk(folder) for f in fs if f.lower().endswith((".jpg", ".png"))]


def same_path(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


BASE_ENV = {"python": sys.executable, "numpy_version": "x", "torch": None, "ultralytics": None, "cuda": False, "gpu": None, "cuda_build": None, "ok": True, "problems": [], "warnings": [], "started": True}
FAKE_ENV = {"python": sys.executable, "torch": "x", "ultralytics": "x", "cuda": False, "gpu": None, "cuda_build": None, "ok": True, "problems": [], "warnings": []}
adt = wb_nodes.adapter_for("trainer")

# ============================================================================================================================ an Annotator with recordings, most pictures not annotated
print("--- an Annotator whose pictures are mostly not annotated")
proj = os.path.join(T, "Gimble.annotator")
pr = ac.Project(proj, default_classes=["person"])
pr.editor_id = "tester1"
for nm, n, seed in (("ra", 30, 1), ("rb", 30, 2), ("rc", 30, 3)):
    pr.import_gimble_session(make_session(nm, n, seed))
pr.save_manifest()
by_set = {s: sorted(i for i in pr.manifest["images"] if pr.manifest["images"][i].get("session_id") == s) for s in ("ra", "rb", "rc")}
for s in ("ra", "rb", "rc"):
    for i in by_set[s][::3]:                                           # every third picture of each recording: a box with a confirmed distance of 8 m
        pr.set_boxes(i, [(0, 0.5, 0.5, 0.25, 0.5)], distances=[{"distance_m": 8.0, "u": 32, "v": 24}])
pr.save_manifest()
ok(len(pr.manifest["images"]) == 90 and sum(1 for i in pr.manifest["images"] if pr.is_annotated(i)) == 30 and all(pr.has_depth(i) for i in pr.manifest["images"]),
   "90 pictures with depth in the Annotator, 30 of them annotated")

nA = W.add_block("annotator", 60, 60, title="Gimble")
nT = W.add_block("trainer", 400, 60, title="Depth trainer")
P.link(nA.id, "dataset", nT.id, "dataset")
P.link(nA.id, "distances", nT.id, "distances")
nA.data["link"] = wp.rel_link(proj, None)
W.sync_editors()
ftr = os.path.join(wb_nodes.workspace_of(W, nT), "Trainer.training")

# ============================================================================================================================ opening copies nothing
print("--- opening the Trainer")
w = W.open_cell(nT.id, "training")
imgs = lambda: len(w.tp.data.manifest["images"])  # noqa: E731
ok(isinstance(w, tt.TrainerTab) and imgs() == 0, "the Trainer opens with no pictures")
ok(not picture_files(os.path.join(ftr, "data")), "and no picture file was copied into the block's training project")
ok(W.sync_editors() == [], "opening it is not a change")
ok(f"{nA.label} Gimble" in w.data_info.text() and "Start training" in w.data_info.text(), f"its Data page says where they will come from ({w.data_info.text()})")
ok(callable(w.workbench_block.get("supply")) and callable(w.workbench_block.get("lidar_source")), "the block gave the window what it takes at Start and where the LiDAR frames are")

# ============================================================================================================================ the LiDAR network: every picture with depth, read where it is
print("--- the LiDAR network")
w._kind_buttons["lidar_net"].click()
ok("90 frames with LiDAR in 3 recordings (30 annotated" in w.lid_info.text() and "press Count" in w.lid_info.text() and w._lid_stats is None, f"the LiDAR page shows the Annotator's frame count at once and reads nothing more until Count ({w.lid_info.text().splitlines()[0]})")
w.count_data()
wait(lambda: not getattr(w, "_lid_busy", False) and getattr(w, "_lid_stats", None) is not None)
ok("90 frames with LiDAR in 3 recordings (30 annotated" in w.lid_info.text(), f"the LiDAR page counts the Annotator's frames before any copy ({w.lid_info.text().splitlines()[0]})")
plan = w.tp.lidar_plan()
ok(len(plan["frames"]) == 90 and sum(1 for f in plan["frames"] if f.annotated) == 30 and all(same_path(os.path.dirname(os.path.dirname(os.path.dirname(f.image))), proj) or f.image.startswith(proj) for f in plan["frames"]),
   "the plan has all 90 frames, annotated or not, and they are the Annotator's own files")
ok(imgs() == 0 and not picture_files(os.path.join(ftr, "data")), "reading them copied nothing into the Trainer")
w.env = dict(BASE_ENV)
w._update_env_view()
w.size_box.setCurrentIndex(w.size_box.findData("baseline"))
w.lid_range.setValue(30)
# the Data page lists the recordings the run reads: the wired Annotator's own (the Trainer's project has no pictures), and a mark by hand is kept
names = [w.sets_table.item(r, 0).text() for r in range(w.sets_table.rowCount())]
ok(len(names) == 3 and not w.sets_table.isColumnHidden(4) and imgs() == 0 and not w.tp.data.manifest["images"],
   f"the table lists the Annotator's 3 recordings with their pictures ({names}; {[w.sets_table.item(r, 1).text() for r in range(3)]}) while the Trainer's own project holds none")
ok(sum(int(w.sets_table.item(r, 1).text()) for r in range(3)) == 90 and all(w.sets_table.cellWidget(r, 3).currentData() == "auto" for r in range(3)), "90 pictures between them, all left to the share")
w.sets_table.cellWidget(1, 3).setCurrentIndex(2)                                                 # the second recording is Validation, by hand
ok(w.tp.lidar_pins() == {names[1]: "val"} and "Validation" in w.sets_table.item(1, 4).text(), f"marked by name: {w.tp.lidar_pins()}, now '{w.sets_table.item(1, 4).text()}'")
wait(lambda: not getattr(w, "_lid_busy", False))
MSGS.clear()
w.btn_train.click()
wait(lambda: w.job is not None or (w._prep is None and "did not start" in w.run_label.text()))
ok(w.job is not None, f"Start training starts the LiDAR run ({w.run_label.text()}; {MSGS[-1:] })")
wait(lambda: w.job is None and not w.btn_stop.isEnabled(), 150)
log = w.log.toPlainText()
runs = sorted(os.listdir(w.tp.runs_dir))
ok(len(runs) == 1 and runs[0].endswith("_lidar_net_baseline") and "Traceback" not in log, f"it ran ({runs})")
run = os.path.join(w.tp.runs_dir, runs[0])
fr = json.load(open(os.path.join(run, "lidar", "frames.json"), encoding="utf-8"))
rows = fr["train"] + fr["val"]
ok(fr["split"]["val_sessions"] == [names[1]] and {r["session"] for r in fr["val"]} == {names[1]} and not {r["session"] for r in fr["train"]} & {names[1]}, "the recording marked Validation is the held-out side of the run, whole")
ok(len(rows) + fr["split"].get("gap", 0) == 90, f"the run used all of the frames: {len(fr['train'])} train, {len(fr['val'])} held out, {fr['split'].get('gap', 0)} left out between ({len(rows)} copied)")
ok(len([r for r in rows if not r["annotated"]]) >= 50, f"most of them were not annotated ({len([r for r in rows if not r['annotated']])} of {len(rows)}): the network needs no boxes")
ok(all(os.path.isfile(r["image"]) and os.path.isfile(r["depth"]) and r["image"].startswith(run) for r in rows), "and the run holds its own copy of each picture and depth image")
ok(len(fr["boxes"]) > 0 and all(b["frame"] in {r["id"] for r in fr["val"]} and b["truth"] == 8.0 for b in fr["boxes"]), f"the boxes judged are those of the held-out frames, read from the Annotator ({len(fr['boxes'])})")
ok(imgs() == 0 and not picture_files(os.path.join(ftr, "data")), "the LiDAR run copied nothing into the Trainer's training project")
ok(fr["camera"]["camera_matrix"] and fr["camera"]["image_size"] == [W_, H_], "the camera of the recordings was read from the Annotator's sessions")
ok(not [m for m in MSGS if "did not start" in str(m)], f"no complaint ({MSGS})")

# a recording imported into the Annotator afterwards is in the next count with no copying
pr = ac.Project(proj)
pr.editor_id = "tester1"
pr.import_gimble_session(make_session("rd", 10, 4))
pr.save_manifest()
ok(len(w.tp.lidar_plan()["frames"]) == 100 and imgs() == 0, "a recording imported into the Annotator later is in the frames at once (100), still nothing copied")
src1 = adt.annotator_project(W, nT)
ok(src1 is adt.annotator_project(W, nT), "the Annotator's project is opened once and kept while its manifest does not change")

# ============================================================================================================================ a model with boxes takes the annotated pictures at Start, once
print("--- a model with boxes")
calls = []
dz = tc.libs()[1]
_orig = dz.export_zip
dz.export_zip = lambda *a, **k: (calls.append(1), _orig(*a, **k))[1]
w.env = dict(FAKE_ENV)
w._update_env_view()
w.type_box.setCurrentIndex(w.type_box.findData("fake"))
MSGS.clear()
w.btn_train.click()
wait(lambda: not w.preparing() and (w.job is not None or "did not start" in w.run_label.text()))
ok(calls == [1] and imgs() == 30, f"pressing Start training took the 30 annotated pictures from the Annotator ({imgs()} pictures, {len(calls)} reading)")
ok(w.sets_table.rowCount() == 3 and st(nT.id, "dataset") == wp.OK, f"the Data page has them and the cells say so ({w.sets_table.rowCount()} sets; {st(nT.id, 'dataset')})")
ok(w.job is None and any("no validation pictures" in str(m) for m in MSGS), f"with no validation set yet the start says so, after the pictures were taken ({[str(m)[:60] for m in MSGS]})")
ok(w.btn_train.isEnabled() and not w.preparing() and not w.prep_bar.isVisible(), "and the window is as it was before Start")
w.sets_table.cellWidget(1, 3).setCurrentIndex(1)
ok(w.tp.data.session_role("rb") == "val", "(the second recording is the validation set)")
n0 = len(nT.data.get("models") or [])
MSGS.clear()
w.btn_train.click()
wait(lambda: w.running())
wait(lambda: w.job is None)
pump(6)
ok(calls == [1], f"the second Start took nothing again: the Annotator had not changed ({len(calls)} readings in all)")
ok("in this project" in w.run_label.text() and len(nT.data.get("models") or []) == n0 + 1, f"the run finished and its model is in the block ({w.run_label.text()})")
dz.export_zip = _orig

# ============================================================================================================================ Cancel and errors
print("--- Cancel and errors")
real = w.workbench_block["supply"]


def slow(kind, note):
    note("reading", 10, 100)
    w._prep["stop"] = True                                             # (Cancel was pressed)
    note("reading", 20, 100)
    return None


w.workbench_block["supply"] = slow
MSGS.clear()
w.btn_train.click()
pump(6)
ok(w.job is None and not w.preparing() and w.run_label.text().startswith("Cancelled before training started. The pictures taken from the Annotator so far are kept"), f"Cancel while the pictures are taken ends the start ({w.run_label.text()})")
ok(w.btn_train.isEnabled() and not MSGS, "the window is usable again, with no complaint")
w.workbench_block["supply"] = lambda kind, note: "The Annotator 'Gimble' has no saved project folder yet: test text."
MSGS.clear()
w.btn_train.click()
pump(6)
ok(w.job is None and not w.preparing() and w.run_label.text() == "Training did not start." and any("test text" in str(m) for m in MSGS), f"an error from the block is shown and nothing starts ({MSGS})")
w.workbench_block["supply"] = real
ok(w.btn_train.isEnabled(), "and Start can be pressed again")

# ============================================================================================================================ other Annotators and no Annotator
print("--- an Annotator with no depth, and a Trainer with none wired")
proj2 = os.path.join(T, "Plain.annotator")
make_dataset(proj2)
nA2 = W.add_block("annotator", 60, 300, title="Plain")
nT2 = W.add_block("trainer", 400, 300, title="Plain trainer")
nA2.data["link"] = wp.rel_link(proj2, None)
P.link(nA2.id, "dataset", nT2.id, "dataset")
W.sync_editors()
w2 = W.open_cell(nT2.id, "training")
ok(len(w2.tp.data.manifest["images"]) == 0, "a second Trainer opens with no pictures too")
w2.env = dict(BASE_ENV)
w2._update_env_view()
w2._kind_buttons["lidar_net"].click()
w2.size_box.setCurrentIndex(w2.size_box.findData("baseline"))
wait(lambda: not getattr(w2, "_lid_busy", False) and "LiDAR depth image" in w2.lid_info.text())
ok("No picture in the Annotator has a LiDAR depth image" in w2.lid_info.text(), f"the LiDAR page says the Annotator has no depth pictures ({w2.lid_info.text()[:90]})")
MSGS.clear()
w2.btn_train.click()
wait(lambda: not w2.preparing())
ok(w2.job is None and any("None of the pictures in the Annotator has a LiDAR depth image" in str(m) for m in MSGS), f"and a run is refused with words about the Annotator ({[str(m)[:70] for m in MSGS]})")
nT3 = W.add_block("trainer", 400, 500, title="Alone")
ok(adt.supply(W, nT3, "boxes") is None and adt.supply(W, nT3, "lidar") is None and adt.annotator_project(W, nT3) is None, "a Trainer with no Annotator wired takes nothing and has no Annotator's project: its own pictures are used")

print()
print("FAILED:" if FAILS else "all passed", FAILS or "")
sys.exit(1 if FAILS else 0)
