"""A trained LiDAR network (.oplm) in the Workbench, in the real program window.

The Trainer block takes the network its window trained into its block (it was only looking for .opdm and .pt files, so a LiDAR network never reached the Trained models block wired to it),
the Trained models list shows it as a distance-only model, it is exported and imported as the file it is (.oplm, byte for byte), a file that is not one is refused in words, and Model
testing lists it with the other models (it is run on a session there: test_wb_testing_lidar_window.py).
python test_wb_models_lidar.py"""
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
from PyQt6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox
MSGS = []
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
SAVE = {"path": ""}
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (SAVE["path"], ""))
ASK = {"name": ("", False)}
QInputDialog.getText = staticmethod(lambda *a, **k: ASK["name"])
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
import wb_models_block
import wb_models_tab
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




def model_file(name, size=3000):
    p = os.path.join(T, name)
    open(p, "wb").write(os.urandom(size))
    return p


def names(w, mode="all"):
    """The model names the window's list shows for a filter."""
    w.filter_box.setCurrentIndex([k for k, _t, _tip in wb_models_tab.FILTERS].index(mode))
    pump(2)
    return [w.table.item(i, 0).text() for i in range(w.table.rowCount())]


def pick(w, name):
    for i in range(w.table.rowCount()):
        if w.table.item(i, 0).text() == name:
            w.table.selectRow(i)
            pump(1)
            return True
    return False


import lidar_model as lm
SC = {"dist_median_err": 0.123, "dist_within_20": 0.71, "dist_mae_m": 1.9}


def lidar_file(folder, name, size="s", nbytes=4000):
    h = lm.make_header(size, (320, 240), (1280, 960), 20.0, 0.3, params=2794513, scores=SC, trained={"trainer": "Tester", "epochs": 10}, created=time.time())
    return lm.write(os.path.join(folder, name), h, os.urandom(nbytes))


SAID = []


def size_column(w):
    c = [w.table.horizontalHeaderItem(i).text() for i in range(w.table.columnCount())].index("Size")
    return [w.table.item(i, c).text() for i in range(w.table.rowCount())]


# ============================================================================================================================ the Trainer block takes it
print("--- a LiDAR network trained in a Trainer block")
nT = W.add_block("trainer", 60, 60, title="Lidar trainer")
nC = W.add_block("trained_models", 420, 60, title="All models")
nC2 = W.add_block("trained_models", 420, 300, title="Imported")
w1 = W.open_cell(nT.id, "training")
dist_dir = os.path.join(w1.tp.models_dir, "Distance")
f1 = lidar_file(dist_dir, "Lidar_Distance_Test1.oplm")
ad = wb_nodes.adapter_for("trainer")
ok("Lidar_Distance_Test1.oplm" in ad.fingerprint(w1.tp.models_dir), "the Trainer block sees a .oplm file in the Distance folder of its training project")
ok(nT.id in W.sync_editors() and [m["file"] for m in nT.data.get("models", [])] == ["Lidar_Distance_Test1.oplm"], f"and takes it into its block ({[m['file'] for m in nT.data.get('models', [])]})")
m = nT.data["models"][0]
ok(m["key"] == "distance" and m["stored"] == "inside" and "LiDAR network" in m["info"]["size"] and "Small" in m["info"]["size"] and m["info"]["scores"] == SC and m["info"]["trainer"] == "Tester",
   f"it is a distance-only model, inside the project, whose information says what it is ({m['key']}, {m['stored']}, {m['info'].get('size')})")
ok(st(nT.id, "training") == wp.OK, f"the Trainer's Training cell is ready now ({st(nT.id, 'training')})")
ok(W.sync_editors() == [], "and that is not a change the second time")
ok(st(nT.id, "models") == wp.OK, f"and so is its Models cell, the one that is wired on ({st(nT.id, 'models')})")

# ============================================================================================================================ the Trained models block lists it
print("--- the Trained models block")
P.link(nT.id, "models", nC.id, "trainers")
W.sync_editors()
rows = wb_models.models_of(W, nC.id, shared=False)
ok(len(rows) == 1 and rows[0]["name"] == "Lidar_Distance_Test1" and rows[0]["key"] == "distance" and rows[0]["kind"] == "Distance only" and rows[0]["origin"] == "wired", f"it lists the network ({[(r['name'], r['kind'], r['origin']) for r in rows]})")
ok("LiDAR network" in rows[0]["size_text"], f"with what it is in the Size column ({rows[0]['size_text']})")
ok(W.refresh_project()[1] == [] and st(nC.id, "trainers") == wp.OK and st(nC.id, "models") == wp.OK, f"Refresh Project takes it ({st(nC.id, 'trainers')}, {st(nC.id, 'models')})")
w = W.open_cell(nC.id, "library")
ok(names(w) == ["Lidar_Distance_Test1"] and any("LiDAR network" in t for t in size_column(w)), f"the window shows it ({names(w)}, {size_column(w)})")

# ============================================================================================================================ export and import
print("--- export and import")
ok(pick(w, "Lidar_Distance_Test1"), "(chosen)")
SAVE["path"] = os.path.join(T, "out", "my_net")
w.export_model()
exp = os.path.join(T, "out", "my_net.oplm")
ok(os.path.isfile(exp) and open(exp, "rb").read() == open(f1, "rb").read() and lm.read_header(exp) is not None, "Export writes the file as a .oplm, byte for byte, and not as an .opdm")
ex = W.export_node(nC.id, os.path.join(T, "blockout"))
ok(sorted(os.listdir(ex)) == ["Lidar_Distance_Test1.oplm"], f"saved on its own, the block is a folder with the network as it is ({sorted(os.listdir(ex))})")
ok(wb_models_tab.model_files([ex]) == [os.path.join(ex, "Lidar_Distance_Test1.oplm")], "a folder import finds it")
w2 = W.open_cell(nC2.id, "library")
w2.say = lambda text, _say=w2.say: (SAID.append(text), _say(text))[1]
ok(w2.import_paths([exp]) == 1 and len(nC2.data["models"]) == 1 and nC2.data["models"][0]["key"] == "distance" and nC2.data["models"][0]["file"] == "my_net.oplm", "a .oplm file is imported into a Trained models block")
ok(names(w2) == ["my_net"] and any("LiDAR network" in t for t in size_column(w2)), f"and listed as what it is ({names(w2)})")
bad = os.path.join(T, "bad.oplm")
open(bad, "w").write("not a network")
MSGS.clear()
ok(w2.import_paths([bad]) == 0 and len(nC2.data["models"]) == 1, "a file that only has the name is refused and nothing is added")
ok("bad.oplm" in SAID[-1] and "not an OpenPara LiDAR network" in SAID[-1], f"and the window says which file it was and why ({SAID[-1] if SAID else ''})")

# ============================================================================================================================ saved, the program closed, opened again
print("--- saved, the program closed (an update), the file opened again")
net_bytes = open(f1, "rb").read()
fp = os.path.join(T, "lidar_project.opara")
SAVE["path"] = fp
ok(W.save(True) and os.path.isfile(fp), "Save writes the project")
raw = json.load(open(fp))
dn = next(n for n in raw["nodes"] if n["title"] == "Lidar trainer")["data"]
ok(len(dn.get("models", [])) == 1 and dn["models"][0]["file"] == "Lidar_Distance_Test1.oplm" and "b64" in dn["models"][0]["blob"], f"the .opara holds the network inside it ({[(m['file'], m['stored']) for m in dn.get('models', [])]})")
shell.close_tab(shell.tabs.indexOf(w1))
old_ws = W.workspace
W.drop_workspace()                                            # (what closing the program does to the temporary folder)
ok(not os.path.exists(old_ws), "the temporary workspace is deleted, as it is when the program closes")
os.makedirs(W.workspace, exist_ok=True)                       # (the next start makes a new one)
shell.tabs.setCurrentWidget(W)
W.load(fp)
P = W.project
nT = next(x for x in P.nodes.values() if x.kind == "trainer" and x.title == "Lidar trainer")
nC = next(x for x in P.nodes.values() if x.title == "All models")
nC2 = next(x for x in P.nodes.values() if x.title == "Imported")
ok([m["file"] for m in nT.data.get("models", [])] == ["Lidar_Distance_Test1.oplm"], "opened again, the Trainer block still has the network")
rows = wb_models.models_of(W, nC.id, shared=False)
ok(len(rows) == 1 and rows[0]["name"] == "Lidar_Distance_Test1" and "LiDAR network" in rows[0]["size_text"], f"and the Trained models block lists it ({[(r['name'], r['size_text']) for r in rows]})")
w1 = W.open_cell(nT.id, "training")
f1 = os.path.join(w1.tp.models_dir, "Distance", "Lidar_Distance_Test1.oplm")
ok(os.path.isfile(f1) and open(f1, "rb").read() == net_bytes, "the Trainer window has it back in its Distance folder, byte for byte")
ok([v["file"] for v in tc.list_distance_versions(w1.tp.models_dir)] == ["Lidar_Distance_Test1.oplm"], "where the Trainer lists it")
ok(W.sync_editors() == [], "and that is not a change")

# ============================================================================================================================ a Trainer that opens the project again
print("--- the project opened again")
tmp_models = os.path.join(T, "rebuilt", "models")
os.makedirs(tmp_models, exist_ok=True)
pt = ad.put_model(W, nT, tmp_models, nT.data["models"][0])
ok(pt and os.path.dirname(pt).endswith("Distance") and open(pt, "rb").read() == open(f1, "rb").read(), "the Trainer puts the network back in the Distance folder of its training project")
ok([v["file"] for v in tc.list_distance_versions(tmp_models)] == ["Lidar_Distance_Test1.oplm"], "where the Trainer lists it")
os.remove(f1)
ok(nT.id in W.sync_editors() and not nT.data.get("models"), "a network removed in the Trainer's window is gone from the block")

# ============================================================================================================================ Model testing
print("--- Model testing")
f2 = lidar_file(os.path.join(T, "keep"), "Net_for_testing.oplm")
nM = W.add_block("model_test", 780, 60, title="Check")
wt = W.open_cell(nM.id, "models")
det = model_file("Detector.pt", 2500)
wt.take_paths([det, f2])
labels = [wt.analyse.panel.model_combo.itemText(i) for i in range(wt.analyse.panel.model_combo.count())]
ok(labels == ["Detector", "Net_for_testing (LiDAR network)"], f"the models it can try are the detector and the network ({labels})")
ok("1 LiDAR network" in wt.bar_lbl.text() and "not tried" not in wt.bar_lbl.text(), f"and the bar counts the network ({wt.bar_lbl.text()})")
ok(wt.lidar.card.isVisibleTo(wt) and "Net_for_testing (LiDAR network)" in wt.lidar.rows, "with its own card in the window")
ok(len(nM.data.get("models", [])) == 2, "the network is kept in the block all the same")

print()
print("all passed" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
