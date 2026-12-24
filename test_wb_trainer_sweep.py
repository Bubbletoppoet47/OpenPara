"""The LiDAR sweep in the Workbench, in the real program window: an Annotator with a recording, a Trainer, and a Parametric Study with the Trainer's Parameters wired in.

What it checks:
  * the Trainer's cell that was called Setup is Parameters (same key), gives 'analysis', and wires into a study's Parameters; nothing else about the Trainer's cells changed
  * a study of a Trainer whose model is not the LiDAR network is refused in words (nothing is changed), a study of the LiDAR network opens; Update Project never runs a sweep
  * the study lists the LiDAR settings as inputs (with what the Trainer holds now), the numbers of a run as outputs; a study with another analysis beside the Trainer says a sweep runs alone
  * Run in the study window runs every row as a normal Trainer run: the Trainer's window is locked meanwhile and free again after, its settings are exactly as they were, the Trainer's runs
    folder has nothing of it, no model went into the project, the results (maps, model, every dot) are in <output>/<sweep>/run_NN_.../, runs.csv and the sheet of maps are there
  * Run again with Resume keeps the finished runs (nothing is trained); Run again without it makes a new sweep folder ("sweep 2"), never writing over the first
python test_wb_trainer_sweep.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(900, exit=True)
import json
import os
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "render", "motor"]}')      # (the Annotator and Trainer are put in below from their manifests: installing them would download packages)
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
for n in ("workbench", "solid_fea"):
    shutil.copytree(os.path.join(HERE, "dev_addons", n), os.path.join(DEV, n), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)
ANN = os.path.join(HERE, "addons_src", "annotator", "app")
TRN = os.path.join(HERE, "addons_src", "trainer")
for p in (ANN, os.path.dirname(ANN), TRN):
    sys.path.insert(0, p)

T = tempfile.mkdtemp(prefix="opara_wbsw_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)

import numpy as np
from PIL import Image
from PyQt6.QtWidgets import QApplication, QMessageBox
MSGS = []
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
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
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


import annotator_core as ac
import gpd_app
import trainer_core as tc
import trainer_study as ts
import trainer_tab as tt
import lidar_sweep as sw
import wb_nodes
import wb_project as wp
import wb_study
import wb_tab
import wb_tools  # noqa: F401 (registers the adapters)
import wb_trainer
tt.TrainerTab.check_env = lambda self: None                  # (looking for Pythons runs programs: the window gets its Python below)
ts.POLL = 0.2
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


def listing(folder):
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


# ============================================================================================================================ the cell
print("--- the cells")
trn = wp.KINDS["trainer"]
ok([c.key for c in trn.cells] == ["dataset", "distances", "setup", "training", "models"], "the Trainer's cells and their keys are as they were")
cell = trn.cell("setup")
ok(cell.label == "Parameters" and cell.provides == ("analysis",) and cell.role == "data", f"its Setup cell is called Parameters, is a data cell and gives 'analysis' ({cell.label}, {cell.provides}, {cell.role})")
ok(wp.KINDS["study"].cell("setup").label == "Parameters" and wp.KINDS["study"].cell("setup").accepts == ("analysis", "dimensions"), "a study's Parameters cell takes it")

# ============================================================================================================================ a recording, an Annotator, a Trainer, a study
W_, H_, HORIZON = 64, 48, 20


def make_session(name, n):
    folder = os.path.join(T, "raw", name)
    os.makedirs(os.path.join(folder, "images"))
    os.makedirs(os.path.join(folder, "depth"))
    rng = np.random.default_rng(sum(map(ord, name)))
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(n):
        img = np.zeros((H_, W_, 3), np.uint8)
        img[:HORIZON] = (120, 160, 220)
        img[HORIZON:] = (90, 110, 80)
        img[HORIZON:, :, 1] += (np.arange(H_ - HORIZON)[:, None] * 2).astype(np.uint8)
        img += rng.integers(0, 6, img.shape, dtype=np.uint8)
        Image.fromarray(img).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=92)
        depth = np.zeros((H_, W_), np.uint16)
        for row in range(HORIZON + 2, H_, 2):
            depth[row, ::3] = int(min(60000.0, 60000.0 / (row - HORIZON + 0.5)))
        Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,100,100,1.0")
    open(os.path.join(folder, "index.csv"), "w").write("\n".join(lines) + "\n")
    json.dump({"image_size": [W_, H_], "camera_matrix": [[40.0, 0, W_ / 2], [0, 40.0, H_ / 2], [0, 0, 1]], "distortion": [0, 0, 0, 0, 0]}, open(os.path.join(folder, "meta.json"), "w"))
    return folder


proj = os.path.join(T, "Gimble.annotator")
pr = ac.Project(proj, default_classes=["person"])
pr.editor_id = "tester1"
for name in ("ra", "rb", "rc", "rd"):
    pr.import_gimble_session(make_session(name, 16))
pr.save_manifest()

nA = W.add_block("annotator", 60, 60, title="Gimble")
nT = W.add_block("trainer", 400, 60, title="Net")
nS = W.add_block("study", 760, 60, title="Sweep")
nA.data["link"] = wp.rel_link(proj, None)
P.link(nA.id, "dataset", nT.id, "dataset")
ok(P.why_not_link(nT.id, "setup", nS.id, "setup") is None, "the Trainer's Parameters wire into the study's Parameters")
ok(P.why_not_link(nT.id, "models", nS.id, "setup") is not None, "its Models do not")
P.link(nT.id, "setup", nS.id, "setup")
W.sync_editors()
ok(wb_study.StudyAdapter().wired(W, nS), "the study counts the Trainer as an analysis wired in")
sad = wb_nodes.adapter_for("study")

# ---- a Trainer set to a detector: the study does not open
print("--- the refusal")
nT.data["settings"] = {"model": {"type": "yolo", "size": "m"}}
SAID = []
_say = W.say
W.say = lambda t, *a, **k: (SAID.append(str(t)), _say(t, *a, **k))[1]
w0 = sad.open_study(W, nS)
said = " ".join(SAID)
ok(w0 is None and W.editor_of(nS.id) is None, "a study of a Trainer that is set to a detector does not open")
ok("Sweep" in said and "Net" in said and "Classes + boxes" in said and sw.SHORT_LABEL in said and "choose it under Model" in said, f"and says why, in words: {said}")
ok(P.incoming(nS.id, "setup") is not None and nT.data["settings"]["model"]["type"] == "yolo", "the wire and the Trainer's settings are as they were")

# ---- the Trainer set to the LiDAR network
print("--- the LiDAR network")
nT.data["settings"] = {"model": {"type": "lidar_net", "size": "n"}}
wt = wb_nodes.adapter_for("trainer").open_cell(W, nT, "setup")
ok(isinstance(wt, tt.TrainerTab) and wt.tp.settings["model"]["type"] == "lidar_net", "the Trainer opens on the LiDAR network")
wt.env = tc.check_env(sys.executable)
ok(not tc.env_problems(wt.env, tc.model_types()["lidar_net"], "n")[0], f"(this test's Python can train it: torch {wt.env.get('torch')})")
wt.lid_epochs.setValue(2)
wt.lid_width.setValue(64)
wt.lid_batch.setValue(4)
wt.lid_share.setValue(25)
wt.lid_weights.setChecked(False)
wt.lid_stride_train.setValue(1)
wt.lid_seed.setValue(7)
wt._model_changed()
settings_before = json.dumps(wt.tp.settings, sort_keys=True, default=str)
member = wt.study_member()
ok(member is wt.study_member() and member.tab.trainer is wt and member.host._restoring is False and member.path == wt.path, "the Trainer window has one stand-in for a study (path, tab, host)")

S = sad.open_study(W, nS)
ok(S is not None and W.editor_of(nS.id) is S and W.editor_of(nT.id) is wt, "the study opens, with the Trainer behind it")
ad = S.adapter
ok(type(ad).__name__ == "MultiAdapter" and ad.sweeping() is not None and ad.ready() is None, f"its adapter has the Trainer as a member that runs alone, and is ready ({ad.ready()})")
by = {d["id"]: d for d in ad.params()}
lab = f"{nT.label}/"
ok({lab + k for k in ("size", "epochs", "stride_train", "stride_val", "seed", "lr", "weight_decay")} <= set(by) and len([k for k in by if k.startswith(lab)]) == len(sw.PARAMS), f"the study offers the {len(sw.PARAMS)} LiDAR settings as inputs")
ok(by[lab + "epochs"]["now"] == "2" and by[lab + "size"]["now"] == "Nano" and by[lab + "seed"]["now"] == "7" and by[lab + "weights"]["kind"] == "bool" and by[lab + "weights"]["now"] == "no", "each with what the Trainer holds now")
ok(all(d["group"].startswith(f"{nT.label} {nT.title}") and d["label"].startswith(f"{nT.label}: ") for d in by.values()), "grouped and labelled by the block, as the analyses are")
outs = {o["id"]: o for o in ad.outputs()}
ok({lab + k for k in ("err_best", "err_last", "within20", "minutes", "folder")} <= set(outs) and outs[lab + "err_best"]["numeric"] and not outs[lab + "folder"]["numeric"], "and the numbers of a run as outputs")
ok(ad.mesh_refinement() is None, "a sweep is not a mesh refinement study")
ok(ad.extension() is None or hasattr(ad.extension(), "key"), "the panel of the sweep is offered when the Trainer's module has one")

# ---- the panel of the sweep, in a new study
pn = S.ext
ok(pn is not None and pn.prefix == lab and S.top_layout.itemAt(0).widget() is pn.box and S.runbar_layout.itemAt(2).widget() is pn.b_resume, "the sweep's panel is at the top of the table, Resume unfinished is under Run")
ok(member.tab.config is S.data.sweep and S.data.sweep["sizes"] == [] and S.data.sweep["out"] == "", "its state is the study's own (the adapter reads the output folder from it)")
ok(S.data.checked == [lab + k for k in ("size", "epochs", "stride_train", "stride_val")] and lab + "seed" in S.desc and lab + "seed" not in S.data.checked,
   f"a new sweep study ticks Size, Epochs, Train on and Score on; Seed is offered and not ticked ({S.data.checked})")
ok(S.data.out_checked == [lab + k for k in sw.OUT_DEFAULT], f"it records the two errors and the time ({S.data.out_checked})")
ok(len(S.data.rows) == 1 and S.data.rows[0][lab + "epochs"] == "2" and S.data.rows[0][lab + "size"] == "Nano" and S.data.rows[0][lab + "stride_train"] == "1", f"and starts with one row: the Trainer as it is ({S.data.rows})")

# ---- update never runs a sweep
S.data.checked =[lab + "size", lab + "epochs", lab + "stride_train", lab + "stride_val"]
S.data.out_checked = [lab + "err_best", lab + "err_last", lab + "minutes"]
S.data.rows = [{lab + "size": "Speck", lab + "epochs": "2", lab + "stride_train": "1", lab + "stride_val": "1"},
               {lab + "size": "Speck", lab + "epochs": "1", lab + "stride_train": "2", lab + "stride_val": "3"}]
why = sad.update(W, nS, "solution")
ok(why and "hours" in why and "Run" in why and not listing(os.path.join(T, "out")), f"Update Project does not run a sweep: '{why}'")

# ---- a sweep runs alone
nF = W.add_block("fea", 400, 300, title="Plate")
P.link(nF.id, "setup", nS.id, "setup")
S.refresh_params()
ready = S.adapter.ready() or ""
ok("runs by itself" in ready and "Net" in ready, f"a study with another analysis beside the Trainer says a sweep runs alone: {ready}")
for k in list(P.links):
    if k.a == nF.id:
        P.links.remove(k)
W.scene.refresh()
S.refresh_params()
ok(S.adapter.ready() is None, "and is ready again when only the Trainer is wired")

# ============================================================================================================================ Run
print("--- Run (two real runs)")
OUT = os.path.join(T, "out")
member.tab.config["out"] = OUT
S.threaded = False
lock = []
orig = ts.TrainerSweepAdapter.prepare


def watch(self, values, ctx, state=None):
    lock.append(wt.isEnabled())
    return orig(self, values, ctx, state)


ts.TrainerSweepAdapter.prepare = watch
t0 = time.time()
started = S.run_all()
ok(started is not False and not S.running(), f"Run all rows ran the table ({time.time() - t0:.0f} s)")
ts.TrainerSweepAdapter.prepare = orig
cases = S.data.cases
ok(len(cases) == 2 and [c["status"] for c in cases] == ["ok", "ok"], f"two cases, both ok: {[(c['label'], c['status'], (c.get('error') or '')[:60]) for c in cases]}")
ok(lock and not any(lock) and wt.isEnabled(), f"the Trainer's window was locked while the rows ran and is free again ({lock})")
c1 = cases[0]["outputs"]
ok(isinstance(c1[lab + "err_best"], float) and isinstance(c1[lab + "err_last"], float) and c1[lab + "minutes"] is not None, f"the table has the numbers: {c1}")
sweep = os.path.join(OUT, "sweep 1")
runs = [n for n in listing(sweep) if n.startswith("run_")]
ok(runs == ["run_01_speck_e2_t1_s1", "run_02_speck_e1_t2_s3"], f"the sweep folder has a folder for each row: {runs}")
need = ["sweep_run.json", "model.oplm", "error_map.png", "maps.npz", "dots_heldout.npz", "history.csv", "log.txt", "job.json", "result.json"]
ok(all(n in listing(os.path.join(sweep, runs[0])) for n in need), "each with its record, model, maps, every dot, history and log")
ok(all(n in listing(sweep) for n in ("sweep.json", "runs.csv", "maps_sheet.png", "README.txt")), f"and the sweep's own files ({[n for n in listing(sweep) if not n.startswith('run_')]})")
sj = json.load(open(os.path.join(sweep, "sweep.json"), encoding="utf-8"))
ok(sj["varied"] == sorted([lab + "size", lab + "epochs", lab + "stride_train", lab + "stride_val"]) or sorted(sj["varied"]) == sorted(["size", "epochs", "stride_train", "stride_val"]), f"sweep.json says what was varied ({sj['varied']})")
ok(sj["settings_in_the_trainer"]["seed"] == 7 and sj["settings_in_the_trainer"]["epochs"] == 2 and sj["fixed_in_every_run"] == {"patience": 0}, "and what the Trainer held (the seed 7, the epochs 2) and that stopping early is off")
rec2 = json.load(open(os.path.join(sweep, runs[1], "sweep_run.json"), encoding="utf-8"))
ok(rec2["params"]["stride_train"] == 2 and rec2["params"]["stride_val"] == 3 and rec2["params"]["seed"] == 7 and rec2["params"]["epochs"] == 1 and rec2["params"]["patience"] == 0, "the second run used its own row on top of the Trainer's settings")
ok(listing(wt.tp.runs_dir) == [], "the Trainer's runs folder has nothing of the sweep")
ok(not [f for dp, _d, fs in os.walk(wt.tp.models_dir) for f in fs if f.endswith(".oplm")], "no model went into the project's models")
ok(json.dumps(wt.tp.settings, sort_keys=True, default=str) == settings_before, "the Trainer's settings are exactly as they were")
ok(wb_study.StudyAdapter().sync(W, nS) in (None, "setup") and W.sync_editors() is not None, "the study block takes the study")

# ---- Resume: nothing is trained again
print("--- Resume and a new sweep")
member.tab.config["resume"] = True
t0 = time.time()
S.run_all()
ok(time.time() - t0 < 20 and [c["status"] for c in S.data.cases] == ["ok", "ok"] and listing(OUT) == ["sweep 1"], f"Resume kept the two finished runs in the same sweep and trained nothing ({time.time() - t0:.1f} s, {listing(OUT)})")
ok(S.data.cases[0]["outputs"][lab + "err_best"] == c1[lab + "err_best"], "with the same numbers")
# a run that is not asked to resume makes a new folder: sweep 2
S.data.rows = S.data.rows[:1]
S.run_all()
ok(listing(OUT) == ["sweep 1", "sweep 2"] and [n for n in listing(os.path.join(OUT, "sweep 2")) if n.startswith("run_")] == ["run_01_speck_e2_t1_s1"], f"a run that is not a resume makes a new sweep and never writes over the first: {listing(OUT)}")
ok(listing(os.path.join(OUT, "sweep 1")) == listing(os.path.join(OUT, "sweep 1")) and len([n for n in listing(sweep) if n.startswith("run_")]) == 2, "the first sweep still has its two runs")

# ---- a row that cannot be used
S.data.rows = [{lab + "size": "Huge", lab + "epochs": "2", lab + "stride_train": "1", lab + "stride_val": "1"}]
S.run_all()
c = S.data.cases[0]
ok(c["status"] == "failed" and "Huge" in (c["error"] or "") and "Speck" in (c["error"] or ""), f"a value that cannot be used fails its case, in words: {c['error']}")
ok(wt.isEnabled(), "and the Trainer is free again")
ok(listing(OUT) == ["sweep 1", "sweep 2"] and member.tab.config["last"] == "sweep 2", f"a table that is refused makes no empty sweep folder and does not lose the last sweep ({listing(OUT)}, {member.tab.config['last']})")
ok(S.show_case(0) is False and "did not finish" in S.case_lbl.text() and "Huge" in S.case_lbl.text() and S.own_state is None, f"a click on a failed row says why: {S.case_lbl.text()}")

# ============================================================================================================================ the panel
print("--- the panel: quick fill")
import types  # noqa: E402
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import QFileDialog, QFrame  # noqa: E402
import trainer_sweep_panel as tsp  # noqa: E402
pn = S.ext
MSGS.clear()
for n in ("Speck", "Tiny"):
    pn.size_btns[n].setChecked(True)
pn.ed["epochs"].setText("1, 2")
pn.ed["train"].setText("1, 10, 50")
pn.ed["score"].setText("2, 22")
bl = pn.blocked()
ok(bl and "Train on has 3 entries" in bl and "Score on has 2" in bl, f"Train on with 3 entries and Score on with 2 cannot be paired: {bl}")
ok(not any(w.isEnabled() for w in (S.b_all, S.b_sel, S.b_cur, pn.b_fill, pn.b_resume)), "Run (all three buttons), Fill table and Resume are off")
ok(pn.lbl_problem.text() == bl and not pn.lbl_problem.isHidden(), "and the panel says why, in red")
rows_before = [dict(r) for r in S.data.rows]
ok(S.run_all() is False and MSGS and MSGS[-1] == bl and S.data.rows == rows_before, "Run, when asked anyway, says why and does nothing")
ok(pn.fill(confirm=False) is False and S.data.rows == rows_before, "and so does Fill table")
pn.ed["score"].setText("2, 22, 80")
ok(pn.blocked() is None and all(w.isEnabled() for w in (S.b_all, S.b_sel, S.b_cur, pn.b_fill)) and pn.lbl_problem.isHidden(), "with a Score on for each Train on, everything is on again")
ok(pn.cnt["epochs"].text() == "2 entries" and pn.cnt["train"].text() == "3 entries" and "= 12 runs" in pn.lbl_makes.text(), f"the panel counts the entries and says how many runs the fill makes ({pn.lbl_makes.text()})")
S.items[lab + "seed"].setCheckState(0, Qt.CheckState.Checked)                      # Seed is ticked by hand: it stays what the table had
ok(pn.fill(confirm=False) is True and len(S.data.rows) == 12, "Fill table makes the 12 rows")
key4 = lambda r: (r[lab + "size"], r[lab + "epochs"], r[lab + "stride_train"], r[lab + "stride_val"])          # noqa: E731
ok([key4(r) for r in S.data.rows[:6]] == [("Speck", "1", "1", "2"), ("Speck", "1", "10", "22"), ("Speck", "1", "50", "80"), ("Speck", "2", "1", "2"), ("Speck", "2", "10", "22"), ("Speck", "2", "50", "80")]
   and [r[lab + "size"] for r in S.data.rows[6:]] == ["Tiny"] * 6, "sizes outside, epochs inside, the pairs innermost: Train on 10 goes with Score on 22 in every row")
ok(all(r[lab + "seed"] == "7" for r in S.data.rows) and S.design.rowCount() == 12 and S.design.columnCount() == 5, "the ticked Seed has its value in every row; the table on screen has five columns")
S.items[lab + "seed"].setCheckState(0, Qt.CheckState.Unchecked)
for n in ("Speck", "Tiny"):
    pn.size_btns[n].setChecked(False)
pn.ed["epochs"].setText("")
ok(pn.fill(confirm=False) is True and [key4(r) for r in S.data.rows] == [("Speck", "1", "1", "2"), ("Speck", "1", "10", "22"), ("Speck", "1", "50", "80")], "with only the two pair lists typed, Size and Epochs stay as the table had them")
pn.ed["score"].setText("")
ok(pn.blocked() is None and S.b_all.isEnabled() and not pn.b_fill.isEnabled() and "Type Score on as well" in pn.lbl_problem.text(), f"Train on without Score on switches Fill table off, not Run ({pn.lbl_problem.text()})")
pn.ed["epochs"].setText("x")
ok("Epochs" in pn.lbl_problem.text() and "whole number" in pn.lbl_problem.text() and pn.blocked() is None, f"an entry that cannot be used is named: {pn.lbl_problem.text()}")
pn.ed["epochs"].setText("1, 2")
pn.ed["score"].setText("2, 22, 80")
pn.size_btns["Tiny"].setChecked(True)

print("--- the panel: the study file, other studies")
pn.ed_out.setText(OUT)
S.mark()
S.save()
d2 = S.load_data(S.data.sub)
ok(d2.sweep["epochs"] == "1, 2" and d2.sweep["train"] == "1, 10, 50" and d2.sweep["score"] == "2, 22, 80" and d2.sweep["sizes"] == ["Tiny"] and d2.sweep["out"] == OUT and d2.sweep["last"] == "sweep 2",
   f"what was typed is in the study file ({d2.sweep})")
S.new_empty("Second")
ok(S.ext is pn and pn.state is S.data.sweep and pn.ed["epochs"].text() == "" and pn.size_btns["Tiny"].isChecked() is False, "a new study has its own empty panel")
ok(S.data.checked == [lab + k for k in ("size", "epochs", "stride_train", "stride_val")] and S.data.out_checked == [lab + k for k in sw.OUT_DEFAULT], "with the usual ticks")
ok(not pn.b_resume.isEnabled() and pn.resume() is False and "No sweep has been run" in MSGS[-1], f"Resume has nothing to resume there: {MSGS[-1]}")
ok(not pn.b_report.isEnabled() and pn.report() is None and "No sweep has been run" in MSGS[-1], f"Copy report has nothing to report there: {MSGS[-1]}")
ok(S.switch_study(0) and pn.ed["epochs"].text() == "1, 2" and pn.state["last"] == "sweep 2" and pn.size_btns["Tiny"].isChecked() and member.tab.config is S.data.sweep, "the first study's panel is back, and the adapter reads its folder settings")
S.copy_study("Copy")
ok(pn.ed["epochs"].text() == "1, 2" and pn.state["last"] == "" and pn.state["out"] == OUT, "a copy of a study keeps the lists and the folder, not the sweep it ran")
S.delete_study()
ok(pn.ed["epochs"].text() == "1, 2" and pn.state["last"] == "sweep 2", "and deleting it brings the first back")

print("--- the panel: folders, Browse, Open folder")
ok(os.path.join(OUT, "sweep 3") in pn.lbl_where.text(), f"it says where the next run goes: {pn.lbl_where.text()}")
pn.ed_name.setText("trial")
ok(os.path.join(OUT, "trial") in pn.lbl_where.text(), "with a name typed, there")
pn.ed_name.setText("sweep 1")
ok(os.path.join(OUT, "sweep 1 2") in pn.lbl_where.text(), "a name that exists becomes 'sweep 1 2', never the folder that is there")
pn.ed_name.setText("")
OUT2 = os.path.join(T, "elsewhere")
os.makedirs(OUT2)
QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: OUT2)
pn.browse()
ok(pn.ed_out.text() == OUT2 and S.data.sweep["out"] == OUT2 and member.tab.config["out"] == OUT2, "Browse sets the output folder")
pn.ed_out.setText(OUT)
OPENED = []
tsp.QDesktopServices = types.SimpleNamespace(openUrl=lambda url: OPENED.append(os.path.normpath(url.toLocalFile())) or True)      # (Qt writes a local file with forward slashes on Windows too)
ok(pn.open_folder() and OPENED == [os.path.join(OUT, "sweep 2")], f"Open folder opens the last sweep's ({OPENED})")

print("--- the panel: Resume unfinished")
S.data.checked = [lab + k for k in ("size", "epochs", "stride_train", "stride_val")]
S.data.rows = [{lab + "size": "Speck", lab + "epochs": "2", lab + "stride_train": "1", lab + "stride_val": "1"}, {lab + "size": "Speck", lab + "epochs": "1", lab + "stride_train": "2", lab + "stride_val": "3"}]
S.refresh_params()
ok(pn.b_resume.isEnabled(), "Resume unfinished is on: the last sweep's folder is there")
t0 = time.time()
r = pn.resume()
ok(r is not False and [c["status"] for c in S.data.cases] == ["ok", "ok"] and listing(OUT) == ["sweep 1", "sweep 2"], f"it ran the table into sweep 2, no new sweep ({listing(OUT)}, {time.time() - t0:.0f} s)")
ok([n for n in listing(os.path.join(OUT, "sweep 2")) if n.startswith("run_")] == ["run_01_speck_e2_t1_s1", "run_02_speck_e1_t2_s3"] and pn.state["resume"] is False and pn.state["last"] == "sweep 2", "the finished run was kept and the second was made")
heads = [S.res_table.horizontalHeaderItem(i).text() for i in range(S.res_table.columnCount())]
ok(heads[0] == "#" and "Status" in heads and any("Train on" in h for h in heads) and any("Score on" in h for h in heads) and any("best epoch" in h for h in heads) and any("last epoch" in h for h in heads)
   and any("Training time" in h for h in heads), f"the table of results has the columns of the mockup ({heads})")
ok(S.show_case(0) is False and os.path.join(OUT, "sweep 2", "run_01") in S.case_lbl.text() and S.own_state is None, f"a click on a row says where its folder is: {S.case_lbl.text()}")

print("--- the panel: Copy report")
import version as _version
base2 = os.path.join(OUT, "sweep 2")
QApplication.clipboard().clear()
ok(pn.b_report.isEnabled(), "Copy report is on: the last sweep's folder is there")
txt = pn.report()
ok(txt and QApplication.clipboard().text() == txt, "the report is on the clipboard")
with open(os.path.join(base2, "report.txt"), encoding="utf-8") as f:
    saved = f.read()
ok(saved == txt, "and the same text is saved as report.txt in the sweep's folder")
addon_v = json.load(open(os.path.join(TRN, "addon.json"), encoding="utf-8"))["version"]
ok(f"OpenPara {_version.__version__}, Trainer add-on {addon_v}" in txt and "sweep:      sweep 2" in txt and "run 01" in txt and "run 02" in txt and "VERDICT:" in txt,
   "it starts with the versions of the program and of the Trainer add-on, and has the sweep, both runs and a verdict")
ok("nothing looks wrong" in txt and "copied: nothing looks wrong" in pn.lbl_report.text() and os.path.join(base2, "report.txt") in pn.lbl_report.text(), f"the sweep is healthy and the panel says so: {pn.lbl_report.text()}")
mdl = os.path.join(base2, "run_02_speck_e1_t2_s3", "model.oplm")
os.replace(mdl, mdl + ".away")
txt2 = pn.report()
ok("MISSING: model.oplm" in txt2 and "1 thing to look at" in pn.lbl_report.text() and "missing files: model.oplm" in txt2.split("VERDICT:")[1], f"a missing file is named in the report and the panel counts it: {pn.lbl_report.text()}")
os.replace(mdl + ".away", mdl)
pn.set_busy(True)
ok(not pn.b_report.isEnabled() and pn.lbl_report.text() == tsp.REPORT_NOTE, "while a study runs Copy report is off and the note of an earlier report is gone")
pn.set_busy(False)
ok(pn.b_report.isEnabled(), "and on again after")

print("--- the panel: a warning, and the wire taken away")
base2 = os.path.join(OUT, "sweep 2")
r1 = sw.read_record(os.path.join(base2, "run_01_speck_e2_t1_s1"))
fake = os.path.join(base2, "run_03_fake")
os.makedirs(fake)
sw.write_record(fake, dict(r1, index=3, pictures=dict(r1["pictures"], digest="other")))
pn.run_finished(False)
ok(not pn.lbl_warn.isHidden() and "different pictures" in pn.lbl_warn.text(), f"runs of one setting on different pictures are warned about: {pn.lbl_warn.text()}")
shutil.rmtree(fake)
pn.run_finished(False)
ok(pn.lbl_warn.isHidden(), "and the warning goes when they are gone")
for k in list(P.links):
    if k.a == nT.id and k.b == nS.id:
        P.links.remove(k)
W.scene.refresh()
S.refresh_params()
pump()
ok(S.ext is None and not S.findChildren(QFrame, "sweeppanel") and S.runbar_layout.count() == 4 and all(w.isEnabled() for w in (S.b_all, S.b_sel, S.b_cur)), "with the Trainer unwired the study has no sweep panel and its Run buttons are as in any study")
ok(S.data.sweep["epochs"] == "1, 2", "the study keeps what was typed")
P.link(nT.id, "setup", nS.id, "setup")
W.sync_editors()
S.refresh_params()
ok(S.ext is not None and S.ext is not pn and S.ext.ed["epochs"].text() == "1, 2" and S.runbar_layout.count() == 5 and S.top_layout.itemAt(0).widget() is S.ext.box, "wired again: the panel is back with what was typed")

# ---- the Trainer's model changes under an open study
wt.tp.set_settings({"model": {"type": "yolo"}})
ok("detector" in (S.adapter.ready() or "").lower() or "Classes + boxes" in (S.adapter.ready() or ""), f"a study that is open when the Trainer's model is changed says so: {S.adapter.ready()}")
wt.tp.set_settings({"model": {"type": "lidar_net"}})

print("\n" + ("ALL OK" if not FAILS else f"{len(FAILS)} FAILED"))
sys.exit(1 if FAILS else 0)
