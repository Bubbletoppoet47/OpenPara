"""Choosing a configuration (CFG-4 / CFG-5): cfg_model.py (a part or assembly in a configuration, found by its id), Visualize's Configuration box (the choice is kept in the project by id and
followed through a rename, a configuration that is gone falls back to the model as it is and says so, Update from original keeps the choice, the model's own window is never touched) and
Render every configuration (one picture each, named <name>_<configuration>_<camera>, the model goes back to where it was).  python test_cfg_pick.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(290, exit=True)
import copy
import json
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation", "motor"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import addons
addons.NOT_RELEASED = ()
addons.startup()

from PyQt6.QtCore import QEvent, QCoreApplication, QProcess, QTime
from PyQt6.QtWidgets import QApplication, QMessageBox
app = QApplication([])
MSGS = []
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard)
try:                                                          # offscreen VTK now and then fails to draw: the drawing is not what is tested here
    import pyvista, pyvistaqt
    pyvista.plotting.plotter.BasePlotter.render = lambda self, *a, **k: None
    pyvistaqt.rwi.QVTKRenderWindowInteractor.paintEvent = lambda self, ev: None
except Exception:
    pass

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


import asm_model as am
import cfg_model
import gpd_app
import pm_model as pm
import render_scene as rs
import render_studio as st
import sk_tools as sk
import vis_project as vp
T = tempfile.mkdtemp(prefix="opara_pick_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, T, True)
vol = lambda b: round(sum(s.volume for _n, s, _m in b))


def settle():
    for _ in range(4):
        app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def part_doc(names=(("Short", 10), ("Long", 40))):
    """A 20 x 20 mm block L long (volume 400 L): Default (L = 20), Short (10), Long (40)."""
    d = pm.Document()
    d.params = {"L": "20"}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    sk.add_rect_corner(m, (0, 0), (20, 20))
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="L"))
    d.rebuild()
    d.cfg_add_col("g:L")
    for n, v in names:
        d.cfg_add(n)
        d.cfg_set_cell(n, "g:L", str(v))
    d.cfg_apply("Default")
    d.rebuild()
    return d


# ------------------------------------------------------------------------------------------------------------------------------------ cfg_model, no windows
d = part_doc()
cs, active = cfg_model.configs(d)
ok([n for _i, n in cs] == ["Default", "Short", "Long"] and active == "Default" and all(isinstance(i, str) and i for i, _n in cs), f"configs: names, ids and the active one ({cs})")
sp = cfg_model.spec_of(d, "Long")
ok(sp["name"] == "Long" and sp["id"] == dict((n, i) for i, n in cs)["Long"], "spec_of: the id and the name")
ok(cfg_model.resolve(d, sp) == "Long" and cfg_model.resolve(d, None) is None and cfg_model.resolve(d, {}) is None, "resolve: a spec finds its configuration; nothing asked, nothing found")
ok(cfg_model.resolve(d, {"id": "nope", "name": "Short"}) == "Short", "an id that is not there falls back to the name")
ok(cfg_model.resolve(d, {"id": "nope", "name": "Gone"}) is None and cfg_model.resolve(d, {"id": sp["id"], "name": "Old name"}) == "Long", "a configuration that is gone is not found; the id wins over a stale name")
d2 = pm.Document.from_json(d.to_json())
d2.cfg_rename("Long", "Longer")
ok(cfg_model.resolve(d2, sp) == "Longer", "a rename in the part keeps the id: the same spec finds it under its new name")
before = d.to_json()
pl = cfg_model.part_in(d, "Long")
ok(abs(pl.solid.volume - 16000) < 1e-3 and d.to_json() == before and d.cfg["active"] == "Default" and abs(d.solid.volume - 8000) < 1e-3, "part_in: a built copy in the configuration; the part itself is as it was")
ok(cfg_model.clean_name("a/b") == "a_b", "clean_name is there for the file names")

# ------------------------------------------------------------------------------------------------------------------------------------ Visualize, a part tab
sh = gpd_app.AppShell([])
pp = os.path.join(T, "rod.gpd")
open(pp, "w").write(part_doc().to_json())
sh.open_path(pp)
pw = sh.cur()
sp = cfg_model.spec_of(pw.doc, "Long")                                    # (the file was written from another part_doc(): its ids are its own)
v = st.RenderStudio(shell=sh)
sh.add_tab(v)
settle()
ok(v.import_tab(pw) is True and v.proj is not None, "the part comes into Visualize")
ok([n for _i, n in v.cfgs] == ["Default", "Short", "Long"] and v.proj["config"] is None and vol(v.bodies) == 8000, f"it shows the part as it is (Default, 8000 mm3); configurations: {[n for _i, n in v.cfgs]}")
ok(v.cfg_combo.count() == 3 and v.cfg_combo.currentText() == "Default" and not v.cfg_combo.isHidden(), "the Configuration box lists the three and shows Default")
body = v.bodies[0][0]
rs.set_override(v.proj, body, "color", [1.0, 0.0, 0.0])
v.sun_time.setTime(QTime(9, 30))
v.pull_from_controls()
cams = copy.deepcopy(v.proj["cameras"])
pj0 = pw.doc.to_json()
ok(v.set_config("Long") is True, "choosing Long")
ok(vol(v.bodies) == 16000 and v.proj["config"] == {"id": sp["id"], "name": "Long"} and v.cfg_combo.currentText() == "Long", f"the bodies are Long (16000 mm3) and the project keeps the choice with its id ({v.proj['config']})")
ok(v.proj["cameras"] == cams and v.proj["sun"]["time"] == "09:30" and rs.overridden(v.proj, body) == ["color"], "the cameras, the sun and the look set here stay")
ok(pw.doc.to_json() == pj0 and pw.doc.cfg["active"] == "Default" and not pw.is_dirty(), "the part's own window is as it was (still Default, not changed)")
ok(v.dirty, "the project counts as changed")
ok(v.set_config("Nonsense") is False and vol(v.bodies) == 16000, "a name the model does not have is refused")
# save the project (beside the part), open it again in another tab
saved = v.save_project()
ok(saved and os.path.isfile(os.path.join(v.proj_path, vp.MARKER)) and v.proj_path.endswith("_visual.gpv"), f"the project is saved beside the part ({v.proj_path})")
pj = vp.read(v.proj_path)
ok(pj.get("config") == {"id": sp["id"], "name": "Long"}, f"visualize.json holds the choice by id ({pj.get('config')})")
copy_text = open(vp.source_file(v.proj_path, pj), encoding="utf-8").read()
ok(pm.Document.from_json(copy_text).cfg["names"] == ["Default", "Short", "Long"], "the project's own copy of the part holds all its configurations (the choice is not baked in)")
v2 = st.RenderStudio(shell=sh)
sh.add_tab(v2)
settle()
v2.open_folder(v.proj_path)
settle()
ok(vol(v2.bodies) == 16000 and v2.proj["config"]["name"] == "Long" and v2.cfg_combo.currentText() == "Long", "opened again from the folder, it shows Long")
sh.close_tab(sh.tabs.indexOf(v2))
settle()
# a rename in the part: the id is followed by Update from original
pw.doc.cfg_rename("Long", "Longer")
v.refresh_model()
ok(v.proj["config"] == {"id": sp["id"], "name": "Longer"} and vol(v.bodies) == 16000 and v.cfg_combo.currentText() == "Longer", f"the part renamed Long to Longer: Update from original follows it by id ({v.proj['config']})")
# Short is chosen, then the part changes: the choice stays
v.set_config("Short")
ok(vol(v.bodies) == 4000, "Short shows 4000 mm3")
pw.doc.params["L"] = "25"
pw.doc.cfg_capture()
v.refresh_model()
ok(v.proj["config"]["name"] == "Short" and vol(v.bodies) == 4000, "Update from original keeps the choice (Short) when something else in the part changed")
# the configuration is deleted in the part: the model as it is, and it says so
v.set_config("Longer")
pw.doc.cfg_delete("Longer")
MSGS.clear()
v.refresh_model()
msg = v.statusBar().currentMessage()
ok(v.proj["config"] is None and v.cfg_gone and "Longer" in msg and "no longer in the model" in msg, f"the configuration is gone: the model as it is, and the status line says so ({msg!r})")
ok(v.cfg_combo.count() == 2 and v.cfg_combo.currentText() == pw.doc.cfg["active"], "the box lists what is left and shows the model's own")
# a model with one configuration: no box
single = os.path.join(T, "single.gpd")
d1 = part_doc(names=())
open(single, "w").write(d1.to_json())
v.confirm_replace = lambda: True
v.import_file(single)
ok(v.cfg_combo.isHidden() and not v.a_cfgs.isEnabled() and v.proj["config"] is None, "a part with one configuration: no Configuration box, no 'every configuration' command")

# ------------------------------------------------------------------------------------------------------------------------------------ Visualize, an assembly tab
ap1 = os.path.join(T, "pa.gpd")
open(ap1, "w").write(part_doc().to_json())
aw = sh.new_assembly()
aw.embed = True
aw.insert_files([ap1, ap1])
A = aw.asm
c0, c1 = A.components[:2]
for c in (c0, c1):
    A.cfg_add_col(f"c:{c['id']}")
for nm, part_cfg in (("Tiny", "Short"), ("Huge", "Long")):
    A.cfg_add(nm)
    A.cfg_set_cell(nm, f"c:{c0['id']}", part_cfg)
    A.cfg_set_cell(nm, f"c:{c1['id']}", part_cfg)
aw.config_changed()
av = st.RenderStudio(shell=sh)
sh.add_tab(av)
settle()
ok(av.import_tab(aw) is True and vol(av.bodies) == 16000 and {"Default", "Tiny", "Huge"} <= {n for _i, n in av.cfgs}, f"the assembly comes in as it is (2 x 8000 mm3; {[n for _i, n in av.cfgs]})")
asm_before = aw.asm.to_json()
av.set_config("Huge")
ok(vol(av.bodies) == 32000 and av.proj["config"]["name"] == "Huge", "Huge: both blocks Long (32000 mm3)")
av.set_config("Tiny")
ok(vol(av.bodies) == 8000, "Tiny: both blocks Short (8000 mm3)")
ok(aw.asm.to_json() == asm_before and aw.asm.cfg["active"] == "Default", "the assembly's own window is as it was")

# ------------------------------------------------------------------------------------------------------------------------------------ Render every configuration
av.set_config("Huge")
av.proj["output"]["name"] = "Hall"
out = os.path.join(T, "pics")
av.proj["output"]["folder"] = out
av.o_prefix.setEditText("Hall")
st.mitsuba_ok = lambda: True
STARTED = []
orig_start = QProcess.start


def fake_start(self, *a):
    args = self.arguments()
    sc = json.load(open(args[2], encoding="utf-8"))                    # ["-u", render_core.py, scene.json, folder, [camera names]]
    av.results_new.append(f"{sc['prefix']}cam.png")                    # (what the renderer says when it saved a picture)
    STARTED.append({"prefix": sc["prefix"], "cams": json.loads(args[4]) if len(args) > 4 else None, "shown": av.cfg_shown, "vol": vol(av.bodies), "folder": args[3]})


QProcess.start = fake_start
av.cur_cam = 0
av.cam_list.setCurrentRow(0)
av.render_every_config()
for _ in range(12):                                                    # each fake render "finishes": the next configuration starts
    if not av.busy:
        break
    av.n_done = 1
    av.proc_finished(0, None)
    settle()
QProcess.start = orig_start
names_in_order = [n for _i, n in av.cfgs]
ok(len(STARTED) == len(names_in_order), f"one render for each of the {len(names_in_order)} configurations ({len(STARTED)})")
ok([s["shown"] for s in STARTED] == names_in_order, f"each in its own configuration, in the table's order ({[s['shown'] for s in STARTED]})")
ok(all(s["prefix"] == f"Hall_{cfg_model.clean_name(n)}_" for s, n in zip(STARTED, names_in_order)), f"the pictures are named <name>_<configuration>_<camera> ({[s['prefix'] for s in STARTED]})")
vols = {s["shown"]: s["vol"] for s in STARTED}
ok(vols.get("Tiny") == 8000 and vols.get("Huge") == 32000 and vols.get("Default") == 16000, f"and the model that was rendered is that configuration's ({vols})")
ok(all(len(s["cams"]) == 1 for s in STARTED) and all(s["folder"] == out for s in STARTED), "from the one selected camera, into the output folder")
ok(not av.busy and av.cfg_batch is None and av.cfg_prefix == "" and av.queue == [], "the batch is over: nothing is queued, the file names lose the configuration")
ok(av.proj["config"]["name"] == "Huge" and vol(av.bodies) == 32000 and av.cfg_shown == "Huge", "the model is back in the configuration it was in (Huge)")
ok(av.statusBar().currentMessage().startswith(f"Done: {len(names_in_order)} pictures"), f"the status line says how many pictures ({av.statusBar().currentMessage()!r})")
# a project with no choice goes back to 'the model as it is'
av2 = st.RenderStudio(shell=sh)
sh.add_tab(av2)
settle()
av2.import_tab(aw)
av2.proj["output"]["folder"] = out
av2.cam_list.setCurrentRow(0)
STARTED.clear()
QProcess.start = lambda self, *a: STARTED.append(av2.cfg_shown)
av2.render_every_config()
for _ in range(12):
    if not av2.busy:
        break
    av2.n_done = 1
    av2.proc_finished(0, None)
    settle()
QProcess.start = orig_start
ok(av2.proj["config"] is None and av2.cfg_shown == "Default" and vol(av2.bodies) == 16000 and len(STARTED) == len(av2.cfgs), "a project that had made no choice is back to the model as it is, not pinned to one")
# stopped half way: the model still goes back
av2.set_config("Tiny")
av2.set_config(None)
STARTED.clear()
QProcess.start = lambda self, *a: STARTED.append(av2.cfg_shown)
av2.render_every_config()
av2.n_done = 1
av2.stop_asked = True
av2.proc_finished(1, None)
settle()
QProcess.start = orig_start
ok(len(STARTED) == 1 and av2.cfg_batch is None and av2.cfg_prefix == "" and av2.queue == [] and av2.proj["config"] is None and av2.cfg_shown == "Default", "stopped after the first picture: nothing more is rendered and the model goes back")

print()
print("FAILED:" if FAILS else "all passed", *FAILS, sep="\n" if FAILS else " ")
os._exit(1 if FAILS else 0)
