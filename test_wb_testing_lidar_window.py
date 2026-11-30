"""A LiDAR network in the Model testing window of the Workbench, in the real program window.

The network is listed with the other models and run on a session: by the Python that has PyTorch (a stand-in for the Trainer's lidar_predict.py gives the maps here: PyTorch is not
needed to try everything around it), once per session, whatever is moved afterwards.  The DOT TEST (every LiDAR dot of the session against the map: the share within the tolerance, the error by range,
the worst pictures, the CSV and the PDF report: made on a worker thread, from the runs the window holds, read back from the file) and the BOX TEST (a detector's boxes, the network's answer is its map's median over the middle of the box, judged as every model is, and in the comparison) are
checked against numbers worked out from the made-up session.  The tolerance has tenths and moving it judges again without running the network.  The layers (Camera, Heat map, LiDAR dots,
Error) are checked on the pixels of the picture.  PyTorch missing is said in words and its download is offered, and what the window keeps of all this in the project file is checked after the file is opened.
python test_wb_testing_lidar_window.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(290, exit=True)
import csv
import json
import os
import shutil
import sys
import tempfile
import textwrap
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor"]}')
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

T = tempfile.mkdtemp(prefix="opara_wbtl_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)

from PyQt6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox
MSGS = []
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(("warning", a[2] if len(a) > 2 else "")))
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(("information", a[2] if len(a) > 2 else "")))
SAVE = {"path": ""}
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (SAVE["path"], ""))
QInputDialog.getText = staticmethod(lambda *a, **k: ("", False))
import numpy as np
import qtk
import share_zip as sz
sz.CONFIG_PATH = os.path.join(T, "annotator_cfg.json")
json.dump({"models_prompt_done": True, "name": "Tester", "id": "tester1"}, open(sz.CONFIG_PATH, "w"))
INFO = []
for _n in ("info", "warn", "error"):
    setattr(qtk, _n, lambda parent, title, text, _n=_n: INFO.append((_n, title, text)))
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
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


import gpd_app
import trainer_core as tc
import trainer_tab as tt
import wb_tab
import wb_tools  # noqa: F401 (registers the adapters)
import wb_models
import wb_project as wp
import wb_testing_boxes as tb
import wb_testing_lidar as wtl
import wb_testing_report as wrep
import wb_testing_report_pdf as wpdf
import wb_testing_tab
import annotator_analysis as aa
import annotator_analyse as ana
import lidar_model as lm
tt.TrainerTab.check_env = lambda self: None

REPORTS = []                                                         # (report, pictures) of every PDF the window writes: the numbers it was made from
_write_pdf = wpdf.write_pdf
wpdf.write_pdf = lambda rep, path, pictures=None: (REPORTS.append((rep, pictures)), _write_pdf(rep, path, pictures))[1]

# PyTorch is not in this container: the probe of a Python says what the test says it has, and the "download" is a function of the test
TORCH = {"version": "2.5.0-standin"}
PROBED = []
OWN = tc.own_python()


def fake_check_env(python=None):
    python = python or tc.train_python()
    PROBED.append(python)
    have = TORCH["version"] if (python == OWN or python == sys.executable) else None
    return {"python": python, "torch": have, "ultralytics": None, "cuda": False, "gpu": None, "cuda_build": None, "ok": bool(have), "problems": [] if have else ["torch is not installed"],
            "warnings": [], "started": True}


tc.check_env = fake_check_env
tc.find_pythons = lambda: [sys.executable]
tc.probe_all = lambda paths, progress=None: [fake_check_env(p) for p in paths]
tc.nvidia_gpu = lambda: None
DOWNLOADS = []


def fake_install(kind, need_torch=True, need_ultralytics=True, progress=None, stop=None):
    DOWNLOADS.append((kind, need_torch, need_ultralytics))
    if progress:
        progress("Downloading torch (the CPU version) - this is the big one ...")
    if TORCH.get("fail"):
        raise tc.InstallError(TORCH["fail"])
    TORCH["version"] = "2.5.0-downloaded"


tc.install_packages = fake_install

# the stand-in for lidar_predict.py: what it does is in a JSON file next to it (changed between runs), and every run is a line of a log
STANDIN = os.path.join(T, "standin_predict.py")
CFG = os.path.join(T, "standin_predict.cfg")
LOG = os.path.join(T, "standin.log")
open(STANDIN, "w").write(textwrap.dedent('''
    import json, os, sys, time
    import numpy as np
    cfg = json.load(open(os.path.splitext(__file__)[0] + ".cfg"))
    out = sys.argv[2]
    pics = []
    for a in sys.argv[3:]:
        if a.startswith("@"):
            pics += [ln.rstrip("\\r\\n") for ln in open(a[1:], encoding="utf-8") if ln.strip()]
        else:
            pics.append(a)
    open(cfg["log"], "a").write(str(len(pics)) + " pictures\\n")
    os.makedirs(out, exist_ok=True)
    for k, pic in enumerate(pics):
        time.sleep(cfg.get("sleep", 0))
        m = np.full((24, 32), cfg["values"][k % len(cfg["values"])], np.float32)
        p = os.path.join(out, str(k) + ".npy")
        np.save(p, m)
        print(json.dumps({"picture": pic, "map": p, "w": 32, "h": 24, "range_m": cfg.get("range", 20.0)}), flush=True)
'''))
VALUES = [3.0, 4.0, 6.0, 4.0, 2.0, 9.0]


def standin(**kw):
    json.dump(dict({"values": VALUES, "range": 20.0, "log": LOG}, **kw), open(CFG, "w"))


def runs_of_network():
    return len(open(LOG).read().splitlines()) if os.path.isfile(LOG) else 0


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


def wait_run(w, limit=400):
    for _ in range(limit):
        app.processEvents()
        if not w.analyse.running:
            pump(3)
            return
        time.sleep(0.05)
    raise AssertionError("it did not finish")


def wait_for(cond, limit=200):
    for _ in range(limit):
        app.processEvents()
        if cond():
            return True
        time.sleep(0.05)
    return False


SC = {"dist_median_err": 0.123, "dist_within_20": 0.71, "dist_mae_m": 1.9}


def lidar_file(folder, name, size="s", nbytes=4000):
    os.makedirs(folder, exist_ok=True)
    h = lm.make_header(size, (320, 240), (1280, 960), 20.0, 0.3, params=2794513, scores=SC, trained={"trainer": "Tester", "epochs": 10}, created=time.time())
    return lm.write(os.path.join(folder, name), h, os.urandom(nbytes))


def expected_dots():
    """[(frame, z, relative error)] of every LiDAR dot of the made-up session for the maps VALUES (constant over a picture), worked out from the table the session was made from."""
    out = []
    for k, boxes in aa.DEMO_BOXES.items():
        for _slot, _cls, _conf, _pred, d_obj, d_wall, lidar in boxes:
            if lidar:
                for z, n in ((d_wall, 30), (d_obj, 70)):
                    out += [(k, z, abs(min(max(VALUES[k], .3), 20) - z) / z)] * n
    return out


def box_run_expected(settings):
    """The made-up session analysed with the made-up detector's boxes and the network's distances, by the Analyse tab's own run (the independent way to get the numbers of the box test)."""
    sess = aa.open_session(os.path.join(T, "ref_session"))

    def predict(path):
        k = int(os.path.splitext(os.path.basename(path))[0])
        return [(cls, conf, *aa.DEMO_SLOTS[slot], VALUES[k]) for slot, cls, conf, _p, _o, _w, _l in aa.DEMO_BOXES[k]]
    an = aa.run(sess, predict, model="reference")
    return an, tb.summarise(an, settings)


aa.make_demo_session(os.path.join(T, "ref_session"))

# ============================================================================================================================ the block
print("--- a LiDAR network in the list")
standin()
nT = W.add_block("trainer", 60, 60, title="Lidar trainer")
nM = W.add_block("model_test", 780, 60, title="Lidar check")
net = lidar_file(os.path.join(T, "nets"), "Net_for_testing.oplm")
w = W.open_cell(nM.id, "models")
ok(not w.lidar.card.isVisible() and not w.lidar.bar.isVisible() and [w.ribbon.tabText(i) for i in range(w.ribbon.count()) if w.ribbon.isTabVisible(i)] == ["Test", "Models"],
   "with no LiDAR network in the list there is no LiDAR card, no layer bar and no LiDAR page")
ok(isinstance(w.analyse.panel.tol_spin, wb_testing_tab.QDoubleSpinBox) and w.analyse.panel.tol_spin.decimals() == 1 and w.analyse.panel.tol_spin.value() == 10.0, "the tolerance takes tenths (± 10.0 %)")
w.lidar.script = STANDIN
w.take_paths([net])
A, p = w.analyse, w.analyse.panel
labels = [p.model_combo.itemText(i) for i in range(p.model_combo.count())]
ok(labels == ["Net_for_testing (LiDAR network)"], f"the network is in the list ({labels})")
ok("1 LiDAR network" in w.bar_lbl.text() and "not tried" not in w.bar_lbl.text(), f"and the bar does not say it is not tried ({w.bar_lbl.text()})")
ok(w.lidar.card.isVisibleTo(w) and w.lidar.bar.isVisibleTo(w) and [w.ribbon.tabText(i) for i in range(w.ribbon.count()) if w.ribbon.isTabVisible(i)] == ["Test", "Models", "LiDAR network"],
   "a LiDAR card, the layer bar and a LiDAR page are there now")
ok(A.view.layout().itemAt(0).widget() is w.lidar.bar and type(A.view.canvas).__name__ == "LayerCanvas" and w.lidar.pane.isHidden(), "the layer bar is over the picture, the picture draws the layers, the dot test pane is shut")
ok(w.lidar_buttons["dot_test"].isEnabled() is False and not w.lidar.bar.buttons["heat"].isEnabled() and not w.lidar.bar.buttons["error"].isEnabled(),
   "no session, no maps: no dot test, and no heat map or error layer to switch on")
ok(not w.lidar_buttons["dot_pdf"].isEnabled() and not w.lidar.pane.pdf_btn.isEnabled() and w.lidar.export_pdf() is None and w.status.text().startswith("Nothing to export yet"),
   f"no dot test yet: no report to export, and the window says so ({w.status.text()})")
w.lidar.sync_buttons()
ok(wait_for(lambda: w.lidar.info is not None and "PyTorch" in w.lidar.py_status.text()), f"the card says what the Python has ({w.lidar.py_status.text()})")
ok(w.lidar.python == tc.train_python() and w.lidar.torch_ok() and not w.lidar.dl_btn.isVisibleTo(w), "the Python is the one OpenPara trains with, which has PyTorch (no download offered)")

print("--- the Python of a wired Trainer")
fake_py = os.path.join(T, "my_python.exe")
open(fake_py, "w").write("not a python")
nT.data["settings"] = {"python": fake_py}
k1 = P.link(nT.id, "models", nM.id, "models")
ok(w.lidar.wired_python() == fake_py, "a Trainer wired into the block says which Python trains: that one is the first choice")
for k in list(P.links):
    P.unlink(k)
nT2 = W.add_block("trainer", 60, 400, title="Other trainer")
nC = W.add_block("trained_models", 420, 60, title="All models")
nT2.data["settings"] = {"python": fake_py}
P.link(nT2.id, "models", nC.id, "trainers")
P.link(nC.id, "models", nM.id, "models")
ok(w.lidar.wired_python() == fake_py, "so does one wired through a Trained models block")
nT2.data["settings"] = {"python": os.path.join(T, "does_not_exist.exe")}
ok(w.lidar.wired_python() == "", "(a Python that is not on this computer is not taken)")
for k in list(P.links):
    P.unlink(k)

# ============================================================================================================================ the session, the detector
print("--- the example's session and boxes")
A.example()                                                           # (its made-up detector gives the boxes; the made-up session is the test data)
wait_run(w)
ok(A.session is not None and A.session.name == "example_session" and len(A.session) == 6, "the example's session is open")
w.bf_combo.setCurrentText(ana.DEMO_LABEL)
ok(w._bf == ana.DEMO_LABEL, f"its made-up detector is the one in Boxes from ({w._bf})")
p.model_combo.setCurrentText("Net_for_testing (LiDAR network)")
A.set_model("Net_for_testing (LiDAR network)")
pump(3)
ok("A LiDAR network gives the distance of every point" in w.bf_note.text() and w.bf_combo.isEnabled(), f"a LiDAR network is put on the boxes of a detector, and the card says so ({w.bf_note.text()[:50]})")
ok(w.lidar_buttons["dot_test"].isEnabled(), "a session is open: the dot test can be run")

# ============================================================================================================================ the box test
print("--- the box test (Run analysis with the network as the model)")
A.run()
wait_run(w)
ok(not INFO and A.analysis is not None and A.analysis.analysed == 6 and A.analysis.finished, f"Run analysis ran it over the session ({A.analysis.analysed} frames; messages {INFO})")
ok(runs_of_network() == 1, f"the network was run once, on all 6 pictures ({open(LOG).read().strip()})")
an_ref, sum_ref = box_run_expected(A.settings)
sum_win = tb.summarise(A.analysis, A.settings)
ok(sum_win == sum_ref and sum_win["judged"] > 0, f"its answers for the boxes are the network's map at the box ({sum_win['judged']} judged, {sum_win['passed']} passed; the same as worked out: {sum_win == sum_ref})")
dists = [[round(d.pred, 3) if d.pred is not None else None for d in f.dets] for f in A.analysis.frames]
ok(dists == [[3.0, 3.0], [4.0, 4.0], [6.0, 6.0], [], [2.0], [9.0]], f"each box has the distance of its picture's map ({dists})")
ok(("Net_for_testing (LiDAR network)", ana.DEMO_LABEL) in w.kept, "the run is kept for the comparison, under the network and the detector")
w.models_buttons["compare"].setChecked(True)
pump(3)
items = w.compare_items()
ok(len(items) >= 1 and any("Net_for_testing (LiDAR network) (boxes: " in it["name"] for it in items), f"the Compare models table has it ({[it['name'] for it in items]})")
ok(w.lidar.layer_maps() is not None and w.lidar.bar.buttons["heat"].isEnabled() and w.lidar.bar.buttons["heat"].isChecked(), "and the maps are shown: the heat map layer is on")
w.models_buttons["compare"].setChecked(False)

print("--- the network is not run twice")
w.lidar.mid_spin.setValue(30)
ok(abs(w.lidar.share - 0.3) < 1e-9, "the part of the box the network is asked about is a setting of the card (30 %)")
A.run()
wait_run(w)
ok(runs_of_network() == 1, "another part of the box: Run analysis again does not run the network again")
ok(any("[middle 30 %]" in k["name"] for k in w.kept.values()), f"and the comparison says which part of the box a run used ({[k['name'] for k in w.kept.values()]})")
w.lidar.mid_spin.setValue(50)
A.run()
wait_run(w)
ok(runs_of_network() == 1 and not any("[middle" in k["name"] for k in w.kept.values()), "the middle half is the default, and it adds nothing to the name")
p.tol_spin.setValue(33.5)
pump(2)
ok(abs(A.settings.tol - 0.335) < 1e-9 and runs_of_network() == 1, "a tolerance with a tenth (33.5 %) judges again at once")
p.tol_spin.setValue(10.0)

# ============================================================================================================================ the dot test
print("--- the dot test")
w.lidar_buttons["dot_test"].click()
wait_run(w)
dt = w.lidar.dot
ok(dt is not None and dt.summary(0.1)["dots"] == 700 and not INFO, f"Run dot test (the maps are there already) ({dt.summary(0.1)['dots'] if dt else None} dots; {INFO})")
ok(runs_of_network() == 1, "without running the network again")
exp = expected_dots()
want = sum(1 for _k, _z, r in exp if r <= 0.1 + 1e-9) / len(exp)
ok(abs(dt.summary(0.1)["within"] - want) < 1e-9, f"{100 * want:.2f} % of the dots are within 10 %, as worked out")
ok(not w.lidar.pane.isHidden() and w.lidar_buttons["dot_pane"].isChecked() and "24 %" in w.lidar.pane.big.text() and "700 dots" in w.lidar.pane.big.text(), f"the pane shows it ({w.lidar.pane.big.text()[-60:]})")
ok(w.lidar.pane.ranges.rowCount() == 2 and w.lidar.pane.worst.rowCount() == 5, f"the error by range ({w.lidar.pane.ranges.rowCount()} ranges) and the worst pictures ({w.lidar.pane.worst.rowCount()})")
rows = [[w.lidar.pane.worst.item(r, c).text() for c in range(4)] for r in range(5)]
ok(rows[0][0].startswith("2") and "000001.jpg" in rows[0][0], f"the picture where it did worst is first ({rows[0]})")
w.lidar.pane.worst.cellClicked.emit(1, 0)
ok(A.cur == int(rows[1][0].split()[0]) - 1, f"a click on a picture goes to it ({A.cur})")
p.tol_spin.setValue(33.5)
ok(wait_for(lambda: "±33.5 %" in w.lidar.pane.big.text()), f"a tolerance of 33.5 % changes the numbers on the pane at once ({w.lidar.pane.big.text()[-40:]})")
want = sum(1 for _k, _z, r in exp if r <= 0.335 + 1e-9) / len(exp)
ok(f"{100 * want:.0f} %" in w.lidar.pane.big.text() and runs_of_network() == 1, f"to {100 * want:.0f} %, as worked out, with no run of the network")
SAVE["path"] = os.path.join(T, "dot_test.csv")
got = w.lidar.export_csv()
rows = list(csv.reader(open(SAVE["path"], encoding="utf-8")))
ok(got == SAVE["path"] and rows[1][3] == "20.0" and rows[1][2] == "0.335" and any(r and r[0] == "all" and r[1] == "700" for r in rows), "the CSV has the settings (tolerance 0.335) and the numbers")
p.tol_spin.setValue(10.0)
wait_for(lambda: "±10 %" in w.lidar.pane.big.text())

print("--- the report (PDF)")
import fitz
import re


def flat(text):
    """Letters and digits only: a PDF's marks may come back from a reader as codes of its font."""
    return re.sub(r"[^A-Za-z0-9]", "", text)


ok(w.lidar_buttons["dot_pdf"].isEnabled() and w.lidar.pane.pdf_btn.isEnabled() and not w.lidar.reporting, "with a dot test the report can be exported (the ribbon's button and the pane's)")
w.lidar.mid_spin.setValue(50)
nrep = len(REPORTS)
SAVE["path"] = os.path.join(T, "dot_report")                          # the window adds ".pdf"
w.lidar_buttons["dot_pdf"].click()
ok(w.lidar.reporting and not w.lidar_buttons["dot_pdf"].isEnabled() and not w.lidar.pane.pdf_btn.isEnabled() and w.status.text() == "Making the report ...", f"the button is shut while it is made ({w.status.text()})")
ok(w.lidar.export_pdf() is None and len(REPORTS) == nrep, "a second request while it is being made does nothing")
ok(wait_for(lambda: not w.lidar.reporting), "the report is made, on a worker thread, and written")
pdf_path = SAVE["path"] + ".pdf"
ok(os.path.isfile(pdf_path) and w.status.text() == "Wrote dot_report.pdf." and w.lidar_buttons["dot_pdf"].isEnabled() and w.lidar.pane.pdf_btn.isEnabled(), f"{w.status.text()} The buttons are open again.")
rep, pictures = REPORTS[-1]
ok(len(REPORTS) == nrep + 1 and rep["session"] == A.session.name and rep["network"] == dt.label and rep["tol"] == 0.1 and rep["pictures"] == 6, f"it is the open session and the network, at the window's tolerance ({rep['session']}, {rep['network']}, {rep['tol']})")
want = sum(1 for _k, _z, r in exp if r <= 0.1 + 1e-9) / len(exp)
ok(rep["dots"] == 700 and abs(rep["overall"]["within"] - want) < 1e-9 and abs(rep["overall"]["within"] - dt.summary(0.1)["within"]) < 1e-9, f"700 dots, {100 * want:.1f} % within 10 %, as worked out and as the pane says")
ok(runs_of_network() == 1, "making the report did not run the network")
ok(rep["model_file"] and rep["model_file"]["name"] == "Net_for_testing.oplm" and len(rep["model_file"]["sha256"]) == 16 and rep["version"], f"it names the network file and the program ({rep['model_file']['name']}, {rep['version']})")
tr = rep["training"]
ok(tr is not None and abs(tr["median_rel"] - SC["dist_median_err"]) < 1e-9 and tr["epochs"] == 10 and abs(tr["within_20"] - SC["dist_within_20"]) < 1e-9, f"and what the file says about its training (read from its header: {tr and tr['median_rel']})")
ok(rep["settings"] == {"conf": A.settings.conf, "tol": A.settings.tol, "method": A.settings.method}, "the box test's settings are the Analyse tab's")
runs_in = {r["name"]: r for r in rep["boxes"]["runs"]}
mine = [k for k in runs_in if k.startswith(dt.label) and "[middle" not in k]
an_ref, sum_ref = box_run_expected(A.settings)
ok(len(mine) == 1 and runs_in[mine[0]]["n"] == sum_ref["judged"] and runs_in[mine[0]]["passed"] == sum_ref["passed"], f"the runs of the window are in it, the network's with the Analyse tab's own counts ({[(k, v['n'], v['passed']) for k, v in runs_in.items()]}; worked out {sum_ref['judged']}, {sum_ref['passed']})")
ok(len(runs_in) == 2 and "Made-up model (example)" in runs_in and rep["boxes"]["network"] == mine[0], f"the detector's own run is there too, and the network's is the one the others are compared with ({rep['boxes']['network']})")
ok(pictures is not None and all(pictures.panels(r["frame"] - 1) is not None for r in rep["worst"][:wpdf.PICS_WORST]), "the pictures it shows were made on the worker")
d = fitz.open(pdf_path)
txt = flat(" ".join(pg.get_text() for pg in d))
ok(len(d) >= 5 and all(flat(x) in txt for x in (dt.label, A.session.name, f"{100 * want:.0f} % of 700 LiDAR dots are within ±10 %", "What to work on next", "What to know before trusting these numbers", "Net_for_testing.oplm")),
   f"the PDF ({len(d)} pages) says what network, what recording and what share, and ends with how to repeat it")
ok(sum(len(pg.get_images()) for pg in d) >= 3, "and has the pictures")

print("--- the report is cancelled, or cannot be made, or cannot be written")
nrep = len(REPORTS)
SAVE["path"] = ""
w.lidar.pane.pdf_btn.click()
pump(5)
ok(not w.lidar.reporting and len(REPORTS) == nrep and w.lidar_buttons["dot_pdf"].isEnabled(), "no file name chosen: nothing is made, and the buttons stay open")
_prepare = wpdf.prepare_pictures


def boom(rep, pictures):
    raise RuntimeError("the pictures went wrong")


wpdf.prepare_pictures = boom
SAVE["path"] = os.path.join(T, "never.pdf")
w.lidar.export_pdf()
ok(wait_for(lambda: not w.lidar.reporting) and w.status.text() == "The report could not be made: RuntimeError: the pictures went wrong" and not os.path.exists(SAVE["path"]) and w.lidar_buttons["dot_pdf"].isEnabled(),
   f"a failure on the worker is said in words, leaves no file, and the buttons open again ({w.status.text()})")
wpdf.prepare_pictures = _prepare
SAVE["path"] = os.path.join(T, "no_such_folder", "x.pdf")
w.lidar.export_pdf()
ok(wait_for(lambda: not w.lidar.reporting) and "is not there" in w.status.text() and w.lidar_buttons["dot_pdf"].isEnabled(), f"a folder that is not there is said in words ({w.status.text()})")
SAVE["path"] = os.path.join(T, "again.pdf")
w.lidar.export_pdf()
ok(wait_for(lambda: not w.lidar.reporting) and os.path.isfile(SAVE["path"]) and w.status.text() == "Wrote again.pdf.", "and after that it works again")

print("--- the layers")
shell.tabs.setCurrentWidget(w)
w.resize(1500, 900)
pump(5)
canvas = A.view.canvas
bar = w.lidar.bar
A.goto(0)
for key in ("camera", "heat", "dots", "error"):
    bar.buttons[key].setChecked(key == "camera")
pump(3)


def image():
    pump(2)
    return canvas.grab().toImage()


def at(img, uv):
    """The colour at the picture position uv = (column, row) of the frame that is shown."""
    r = canvas._rect
    q = A.frame_image(A.cur)
    x = int(r.left() + uv[0] * r.width() / q.width())
    y = int(r.top() + uv[1] * r.height() / q.height())
    c = img.pixelColor(x, y)
    return (c.red(), c.green(), c.blue())


u, v, z = A.frame_points(0)
i3, i8 = int(np.nonzero(abs(z - 3.0) < 1e-3)[0][0]), int(np.nonzero(abs(z - 8.0) < 1e-3)[0][0])
cam_only = image()
ok(at(cam_only, (u[i3], v[i3])) not in ((14, 148, 136), (224, 112, 47)) and max(abs(a - b) for a, b in zip(at(cam_only, (5, 5)), (170, 176, 170))) <= 3, f"Camera only: the photo as it is ({at(cam_only, (5, 5))})")
bar.buttons["heat"].setChecked(True)
heat = image()
ok(at(heat, (5, 5)) != at(cam_only, (5, 5)), f"Camera and Heat map: the photo with the heat map over it ({at(heat, (5, 5))})")
bar.slider.setValue(100)
full = image()
import lidar_view as lv
want = tuple(int(c) for c in lv.colorize(np.full((1, 1), VALUES[0], np.float32), 20.0)[0, 0])
ok(max(abs(a - b) for a, b in zip(at(full, (5, 5)), want)) <= 2, f"covering all of the photo it is the heat map's colour for 3 m ({at(full, (5, 5))}, worked out {want})")
bar.slider.setValue(60)
bar.buttons["camera"].setChecked(False)
only_heat = image()
ok(max(abs(a - b) for a, b in zip(at(only_heat, (5, 5)), want)) <= 2, "Heat map without the camera: the heat map alone")
bar.buttons["heat"].setChecked(False)
dark = image()
ok(at(dark, (5, 5)) == (35, 39, 46), f"neither: a plain dark ground ({at(dark, (5, 5))})")
bar.buttons["dots"].setChecked(True)
A.dots_all = A.dots = "all"
dots = image()
ok(at(dots, (u[i3], v[i3])) != (35, 39, 46), "LiDAR dots on the dark ground")
bar.buttons["dots"].setChecked(False)
bar.buttons["error"].setChecked(True)
err_img = image()
good, bad = (14, 148, 136), (224, 112, 47)
ok(at(err_img, (u[i3], v[i3])) == good and at(err_img, (u[i8], v[i8])) == bad, f"Error: a dot the network got right (3 m) is teal, one it got wrong (8 m) is orange ({at(err_img, (u[i3], v[i3]))}, {at(err_img, (u[i8], v[i8]))})")
p.tol_spin.setValue(70.0)
err70 = image()
ok(at(err70, (u[i8], v[i8])) == good, f"a tolerance of 70 % makes the 8 m dot (error 62.5 %) teal ({at(err70, (u[i8], v[i8]))})")
p.tol_spin.setValue(10.0)
bar.buttons["error"].setChecked(False)
bar.buttons["camera"].setChecked(True)
bar.buttons["dots"].setChecked(True)
ok(runs_of_network() == 1, "none of the layers ran the network again")
A.goto(3)
A.goto(0)
p.model_combo.setCurrentText("Net_for_testing (LiDAR network)")
ok(w.lidar.bar.note.text().startswith("Heat map of Net_for_testing"), f"the bar says whose heat map it is ({w.lidar.bar.note.text()})")

# ============================================================================================================================ stop
print("--- Stop")
standin(sleep=0.4)
os.remove(LOG)
base = runs_of_network()
ok(A.open_session(os.path.join(T, "ref_session")) and A.session.name == "ref_session", f"another session is opened ({A.session.name})")      # (the maps are not these)
ok(w.lidar.layer_maps() is None and not w.lidar.bar.buttons["heat"].isEnabled(), "another session: no heat map until the network is run on it")
ok(w.lidar.dot_valid() is False and w.lidar.pane.worst.rowCount() == 0, "and the dot test of the other session is not shown")
w.lidar_buttons["dot_test"].click()
pump(8)
ok(A.running, "the dot test runs the network on the new session")
A.stop()
wait_run(w, 100)
ok(not A.running and not INFO and w.lidar.dot_valid() is False, f"Stop ends it quietly: nothing shown, no message ({INFO})")
ok(w.status.text() == "" or "Stopped" not in w.status.text(), "and no error in the status line")
standin()

# ============================================================================================================================ PyTorch missing
print("--- PyTorch is not there")
TORCH["version"] = None
w.lidar.python = OWN
w.lidar.known.clear()
w.lidar.info = None
w.lidar.check()
ok(wait_for(lambda: w.lidar.info is not None and not w.lidar.torch_ok()), "the card looks at the Python again: no PyTorch")
ok("does not have it" in w.lidar.py_status.text() or "cannot be loaded" in w.lidar.py_status.text(), f"and says so ({w.lidar.py_status.text()[:90]})")
ok(wait_for(lambda: w.lidar.dl_btn.isVisibleTo(w)), "with a button that downloads it (OpenPara's own Python is the one that can be given it)")
asked = []
w.lidar.ask_download = lambda text, choices: asked.append((text, choices)) or None
INFO.clear()
w.lidar_buttons["dot_test"].click()
wait_run(w)
ok(w.status.text().startswith("PyTorch runs the LiDAR network") and runs_of_network() == base + 1, f"the dot test says why it cannot run, and runs nothing ({w.status.text()[:80]})")
ok(len(asked) == 1 and "PyTorch" in asked[0][0] and asked[0][1] == [("Download", "cpu")] and not DOWNLOADS, f"and offers the download (the CPU version here: no NVIDIA GPU) ({asked[0][1] if asked else None})")
INFO.clear()
A.run()
wait_run(w)
ok(len(INFO) == 1 and INFO[0][1] == "Analysis failed" and "PyTorch runs the LiDAR network" in INFO[0][2], f"Run analysis says it in its own message ({INFO[0][2][:70] if INFO else None})")
ok(len(asked) == 2, "and offers the download after it")
w.lidar.ask_download = lambda text, choices: "cpu"
TORCH["fail"] = "There is no internet connection."
MSGS.clear()
w.lidar.offer_download()
ok(wait_for(lambda: bool(MSGS)), "a download that fails says why")
ok(MSGS and MSGS[-1][0] == "warning" and "no internet" in MSGS[-1][1] and DOWNLOADS[-1] == ("cpu", True, False) and not w.lidar.torch_ok(), f"({MSGS[-1] if MSGS else None}; asked for torch only: {DOWNLOADS[-1:]})")
ok(not w.lidar.dl_row.isVisibleTo(w) and w.lidar.dl_btn.isVisibleTo(w), "the card is as it was, and can try again")
TORCH.pop("fail")
MSGS.clear()
w.lidar.offer_download()
ok(wait_for(lambda: bool(MSGS)), "the download that works ends in a message")
ok(MSGS[-1][0] == "information" and "2.5.0-downloaded" in MSGS[-1][1] and w.lidar.torch_ok() and w.lidar.chosen == OWN, f"it says what is installed, and that Python is used from now on ({MSGS[-1][1][:50]})")
ok(not w.lidar.dl_btn.isVisibleTo(w) and "2.5.0-downloaded" in w.lidar.py_status.text(), f"the card says PyTorch is there ({w.lidar.py_status.text()})")
INFO.clear()
A.open_session(os.path.join(T, "ref_session"))
A.run()
wait_run(w)
ok(not INFO and runs_of_network() == base + 2 and A.analysis.analysed == 6, f"and the network runs ({INFO})")

# ============================================================================================================================ the project file
print("--- the project file")
w.lidar.mid_spin.setValue(40)
p.tol_spin.setValue(2.5)
p.model_combo.setCurrentText("Net_for_testing (LiDAR network)")
W.sync_editors()
s = nM.data["settings"]
ok(s["tol"] == 0.025 and s["middle"] == 0.4 and s["python"] == OWN and s["model"] == "Net_for_testing (LiDAR network)", f"the block keeps the tolerance with its tenth, the part of the box, the Python and the model ({s})")
f1 = os.path.join(T, "lidar_test.opara")
SAVE["path"] = f1
ok(W.save(True) and os.path.isfile(f1), "Save writes the project")
shell.close_tab(shell.tabs.indexOf(w))
ok(w.lidar._work is None or not os.path.isdir(w.lidar._work), "closing the window takes the kept maps away")
shell.tabs.setCurrentWidget(W)
W.load(f1)
P = W.project
nM = next(x for x in P.nodes.values() if x.kind == "model_test")
w = W.open_cell(nM.id, "data")
w.lidar.script = STANDIN
A, p = w.analyse, w.analyse.panel
ok(p.tol_spin.value() == 2.5 and abs(A.settings.tol - 0.025) < 1e-9, f"opened again: the tolerance is 2.5 % ({p.tol_spin.value()})")
ok(w.lidar.mid_spin.value() == 40 and w.lidar.chosen == OWN and w.lidar.python == OWN, "and the part of the box and the Python are as they were")
ok(p.model_combo.currentText() == "Net_for_testing (LiDAR network)" and w.lidar.card.isVisibleTo(w), f"and the network is chosen ({p.model_combo.currentText()})")
ok(A.session is not None and A.analysis is None and w.lidar.layer_maps() is None, "the maps are not kept in the file: nothing is shown until it is run again")

print()
print("all passed" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
