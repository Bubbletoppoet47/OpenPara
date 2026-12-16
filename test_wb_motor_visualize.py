"""Motor Control and Visualize as blocks of the Workbench, in the real program window.

Motor Control: no wires; the block's document is a FOLDER (a .motor project: motor.json and the last recording); double-click opens the Motor Control tab on it, opening is not a change, an edit
is read back into the project, the .opara file holds the folder, it comes back after saving and opening, Export gives the folder.
Visualize: ONE Part or Assembly wired into the Model cell; without a wire (or with a part that cannot be shown) the block says so and opens nothing; with one, the tab opens on a project of its
own (a .gpv folder with its own copy of the model, see vis_project.py); the tab cannot import another model (the wire says what the model is); a change in the project is read back; the
pictures and videos in output/ are never packed into the project file and are not a change; a change in the wired block says 'refresh' on the Model cell and Refresh takes it (an open tab
changes in place and keeps the sun and the picture settings; a closed project takes it when it is opened next); opening alone never changes the model; Export gives the folder with the renders.
It also prints how long opening, reading back and exporting take.                                                                   python test_wb_motor_visualize.py"""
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
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "truss", "controls", "circuits"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
shutil.copytree(os.path.join(HERE, "dev_addons", "workbench"), os.path.join(DEV, "workbench"), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

from PyQt6.QtCore import QTime
from PyQt6.QtWidgets import QApplication, QMessageBox
MSGS = []
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
import addons
addons.NOT_RELEASED = ()                       # Visualize and Motor Control are not in a normal OpenPara yet (see addons.NOT_RELEASED)
import ext
addons.startup()
addons.register_extensions(ext)

FAILS = []
TIMES = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def timed(label, fn):
    t0 = time.perf_counter()
    out = fn()
    TIMES.append((label, time.perf_counter() - t0))
    return out


import gpd_app
import recent
import wb_example as ex
import wb_nodes
import wb_project as wp
import wb_tab
import wb_tools
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
T = tempfile.mkdtemp(prefix="opara_wbmv_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)
P = W.project
import motor_model as MM
import render_scene as rs


def stamp(nid, key="document"):
    return P.cell(nid, key)["stamp"]


bar, _s1 = ex.part_doc(100, 20, 10)
bar2, _s2 = ex.part_doc(150, 20, 10)
frame = ex.frame_asm(100, 20, 20)


def extent_x(w):
    lo, hi = rs.bounds_of(w.meshes)
    return float(hi[0] - lo[0])


def folder_files(node):
    return set((node.data.get("files") or {}).keys())


# ================================================================================================================================== Motor Control
print("--- Motor Control")
sp = wp.spec_of("motor")
ok(sp is not None and sp.group == "Component Tools" and sp.standalone == "folder" and [c.key for c in sp.cells] == ["document"], "Motor Control is a Component Tool with one document cell, saved on its own as a folder")
ad = wb_nodes.adapter_for("motor")
ok(ad is not None and ad.folder and "motor" not in wb_nodes.check_kinds() and wb_nodes.availability(W, "motor")[0], "it has an adapter, is not 'not wired', and the toolbox offers it")
m = W.add_block("motor", 60, 60, title="Drive")
ok(not m.data.get("files") and P.status(m.id, "document") == wp.INCOMPLETE, "a new block holds nothing and says incomplete")
s0 = stamp(m.id)
w = timed("Motor: first open (a new project)", lambda: W.open_cell(m.id, "document"))
ok(w is not None and shell.tabs.indexOf(w) >= 0 and getattr(w, "kind", "") == "motor", "double-click opens the Motor Control tab")
f = W.node_state[m.id]["file"]
ok(f.startswith(W.workspace) and os.path.basename(f) == "Drive.motor" and os.path.isfile(os.path.join(f, "motor.json")), f"its project is a folder in the workspace, named after the block ({os.path.basename(f)})")
ok(not any(os.path.abspath(i["path"]) == os.path.abspath(f) for i in recent.items()), "it is not in the recent list")
ok(W.open_cell(m.id, "document") is w, "a second double-click shows the same tab")
ok(W.sync_editors() == [] and stamp(m.id) == s0 and not w.is_dirty(), "opening is not a change")
cur = [x for x in MM.MOTOR_FIELDS if x.path.endswith("current_lim")][0] if any(x.path.endswith("current_lim") for x in MM.MOTOR_FIELDS) else MM.MOTOR_FIELDS[0]
val = 6.5 if cur.kind == "float" else 7
w.set_field(cur, val)
w.on_field()
ok(w.is_dirty(), "after an edit the tab is unsaved")
ch = timed("Motor: read an edit back into the project", lambda: W.sync_editors())
ok(ch == [m.id] and "motor.json" in folder_files(m) and P.status(m.id, "document") == wp.OK, f"the project reads it back and the cell is ok ({ch}, {sorted(folder_files(m))})")
ok(W.sync_editors() == [], "the same state again is not a change")

fp = os.path.join(T, "mv.opara")
import PyQt6.QtWidgets as qw
qw.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (fp, ""))
ok(W.save(True) and os.path.isfile(fp), "Save writes the project")
raw = json.load(open(fp))
mn = [n for n in raw["nodes"] if n["kind"] == "motor"][0]
ok("motor.json" in (mn["data"].get("files") or {}), "the .opara file holds the Motor Control project inside it")
ok(shell.close_tab(shell.tabs.indexOf(w)) and W.editor_of(m.id) is None, "closing the tab")
shell.tabs.setCurrentWidget(W)
W.load(fp)
P = W.project
m = [n for n in P.nodes.values() if n.kind == "motor"][0]
ok(P.status(m.id, "document") == wp.OK and not P.is_dirty(), "after opening the file the block is ok and nothing is changed")
w = timed("Motor: open a saved project", lambda: W.open_cell(m.id, "document"))
ok(w is not None and abs(float(w.field_value(cur)) - float(val)) < 1e-9, f"the setting comes back as it was ({w.field_value(cur) if w is not None else None})")
ok(W.sync_editors() == [] and not w.is_dirty(), "and opening it is still not a change")
out = os.path.join(T, "out")
os.makedirs(out)
p1 = timed("Motor: export", lambda: ad.export(W, m, out))
p2 = ad.export(W, m, out)
ok(p1 != p2 and p1.endswith(".motor") and os.path.isfile(os.path.join(p1, "motor.json")), f"Export writes a .motor folder, never over another ({os.path.basename(p1)}, {os.path.basename(p2)})")
w2 = shell.new_addon_tab("motor", p1)
ok(w2 is not None and abs(float(w2.field_value(cur)) - float(val)) < 1e-9, "and it opens in Motor Control by itself")
if w2 is not None:
    shell.close_tab(shell.tabs.indexOf(w2))
shell.close_tab(shell.tabs.indexOf(w))

# the add-on switched off
real = addons.tab_kinds
addons.tab_kinds = lambda: {k: v for k, v in real().items() if k != "motor"}
okk, why = wb_nodes.availability(W, "motor")
ok(not okk and "Motor Control" in why, f"with the add-on switched off the block says why ({why[:70]})")
addons.tab_kinds = real

# ================================================================================================================================== Visualize
print("--- Visualize")
sp = wp.spec_of("visualize")
mc = sp.cell("model") if sp is not None else None
ok(sp is not None and sp.group == "Component Tools" and sp.standalone == "folder" and [c.key for c in sp.cells] == ["model", "document"], "Visualize has a Model cell above its document")
ok(mc is not None and mc.role == "import" and mc.accepts == ("geometry", "chain") and mc.needs_link and not mc.many and not mc.optional, "the Model cell takes geometry (and a locked Chain Generator), ONE wire, and is incomplete without it")
ad = wb_nodes.adapter_for("visualize")
ok(ad is not None and ad.folder and "visualize" not in wb_nodes.check_kinds() and wb_nodes.availability(W, "visualize")[0], "it has an adapter, is not 'not wired', and the toolbox offers it")

PART = W.add_block("part", 60, 60, title="Bar", data={"doc": bar})
PART2 = W.add_block("part", 60, 300, title="Other bar", data={"doc": bar2})
ASM = W.add_block("assembly", 60, 540, title="Frame", data={"asm": frame})
BAD = W.add_block("part", 60, 780, title="Broken", data={"doc": {"bad": "part"}})
EMPTY = W.add_block("part", 60, 1000, title="Empty part")
V = W.add_block("visualize", 500, 60, title="Bar pictures")
V2 = W.add_block("visualize", 500, 540, title="Frame pictures")
V3 = W.add_block("visualize", 500, 780, title="Broken pictures")
ok(P.status(V.id, "model") == wp.INCOMPLETE and P.status(V.id, "document") == wp.INCOMPLETE, "with no wire both cells say incomplete")
ok(P.why_not_link(PART.id, "geometry", V.id, "model") is None and P.why_not_link(ASM.id, "geometry", V.id, "model") is None, "a part and an assembly can be wired into the Model cell")
ok(P.why_not_link(PART.id, "geometry", V.id, "document") is not None, "the document cell takes no wire")

# no wire: nothing opens
n_tabs = shell.tabs.count()
ok(W.open_cell(V.id, "document") is None and shell.tabs.count() == n_tabs and "Model cell" in W.line.text(), f"a block with no wire opens nothing and says so ({W.line.text()[:80]})")
ok(not V.data.get("files"), "and keeps nothing")

# a part that has nothing in it
P.link(EMPTY.id, "geometry", V3.id, "model")
ok(W.open_cell(V3.id, "document") is None and not V3.data.get("files"), "a wired block with nothing in it opens nothing")
for k in list(P.incoming_all(V3.id, "model")):
    P.unlink(k)

# a part that cannot be shown
P.link(BAD.id, "geometry", V3.id, "model")
n_tabs = shell.tabs.count()
MSGS.clear()
ok(W.open_cell(V3.id, "document") is None and shell.tabs.count() == n_tabs and "could not show" in W.line.text(), f"a part that cannot be shown: no tab is left, and it says why ({W.line.text()[:90]})")
ok(not V3.data.get("files") and W.editor_of(V3.id) is None, "and the block keeps nothing")

# ------------------------------------------------------------------------------------------------------ a part
P.link(PART.id, "geometry", V.id, "model")
ok(P.status(V.id, "model") in (wp.REFRESH, wp.OK), f"wired: the Model cell is no longer incomplete ({P.status(V.id, 'model')})")
s0 = stamp(V.id)
w = timed("Visualize: first open (a part)", lambda: W.open_cell(V.id, "document"))
ok(w is not None and getattr(w, "kind", "") == "visualize" and shell.tabs.indexOf(w) >= 0, "double-click opens the Visualize tab")
ok(w.proj is not None and w.block_model and w.src_name == "Bar" and len(w.bodies) == 1, f"on the wired part ({w.src_name}, {len(w.bodies)} body)")
fv = W.node_state[V.id]["file"]
ok(fv.startswith(W.workspace) and os.path.basename(fv) == "Bar pictures.gpv" and os.path.isfile(os.path.join(fv, "visualize.json")), f"its project is a .gpv folder in the workspace, named after the block ({os.path.basename(fv)})")
srcs = [x for x in os.listdir(os.path.join(fv, "source"))]
ok(srcs == ["Bar.gpd"], f"with its own copy of the part ({srcs})")
pj = json.load(open(os.path.join(fv, "visualize.json")))
ok(pj.get("orig") == "" and pj["source"] == "source/Bar.gpd", f"that has no original to read from ({pj.get('orig')!r}, {pj['source']})")
ok(not any(os.path.abspath(i["path"]) == os.path.abspath(fv) for i in recent.items()), "it is not in the recent list")
ok(W.open_cell(V.id, "document") is w, "a second double-click shows the same tab")
ok({"visualize.json", "source/Bar.gpd"} <= folder_files(V) and P.status(V.id, "document") == wp.OK and stamp(V.id) == s0 + 1,
   f"the block already holds the project (the model's copy is the content): the cell is ok ({P.status(V.id, 'document')}, {sorted(folder_files(V))})")
ok(V.data["model"]["src"] == PART.id and V.data["model"]["hash"] == ad.hash_of(bar), "and which part (and which version of it) the copy is of")
ok(W.sync_editors() == [] and not w.is_dirty(), "reading it back again is not a change")
n_files = len(folder_files(V))

# the tab cannot take another model: Import reads the wire (nothing to choose); with the same model it changes nothing
MSGS.clear()
ok(w.import_source() is False and "already the model" in w.statusBar().currentMessage() and not MSGS and w.src_name == "Bar", "Import in the tab reads the wire: the same model, nothing changed, nothing asked")
ok("Model cell" in w.bar_buttons["update"].toolTip(), "and Update from original says where the model comes from")
ok("NOT kept in the project file" in w.o_folder.text(), "the output folder line says the renders are not kept in the project file")

# a change in the project is read back; pictures are not packed
before = V.data["files"]["visualize.json"]
w.sun_time.setTime(QTime(9, 30))
w.mark()
os.makedirs(os.path.join(fv, "output"), exist_ok=True)
open(os.path.join(fv, "output", "pic.png"), "wb").write(os.urandom(4096))
ch = timed("Visualize: read a change back", lambda: W.sync_editors())
ok(ch == [V.id] and V.data["files"]["visualize.json"] != before and json.loads(V.data["files"]["visualize.json"]["text"])["sun"]["time"] == "09:30", f"a change of the sun is read back ({ch})")
ok(not any(k.startswith("output") for k in folder_files(V)) and len(folder_files(V)) == n_files, "and the picture in output/ is not in the project")
open(os.path.join(fv, "output", "pic2.png"), "wb").write(os.urandom(4096))
ok(W.sync_editors() == [], "a new picture is not a change")

# the project file has no pictures
fp = os.path.join(T, "mv2.opara")
qw.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (fp, ""))
ok(W.save(True) and os.path.isfile(fp), "Save writes the project")
raw_v = [n for n in json.load(open(fp))["nodes"] if n["title"] == "Bar pictures"][0]
ok("visualize.json" in raw_v["data"]["files"] and not any(k.startswith("output") for k in raw_v["data"]["files"]) and raw_v["data"]["model"]["hash"] == ad.hash_of(bar), "the .opara file holds the project and the model's record, and no pictures")

# a change in the wired part
PART.data["doc"] = bar2
P.touch(PART.id, "geometry")
ok(P.status(V.id, "model") == wp.REFRESH, f"the part changed: the Model cell says refresh ({P.status(V.id, 'model')})")
ok(abs(extent_x(w) - 100.0) < 1e-6, "(the tab still shows the old model: nothing took the change by itself)")
d_, f_ = timed("Visualize: Refresh Project with the tab open", lambda: W.refresh_project())
ok(not f_ and P.status(V.id, "model") == wp.OK, f"Refresh Project takes it ({P.status(V.id, 'model')}, failed {f_})")
ok(abs(extent_x(w) - 150.0) < 1e-6 and w.proj["sun"]["time"] == "09:30", f"the open tab shows the new part (150 mm) and keeps the sun ({extent_x(w):.1f}, {w.proj['sun']['time']})")
W.sync_editors()
ok(V.data["model"]["hash"] == ad.hash_of(bar2) and "visualize.json" in folder_files(V) and not w.is_dirty(), "and the block holds the new copy, saved")
src_after = json.loads(open(os.path.join(fv, "source", "Bar.gpd")).read())
ok(src_after.get("params", {}).get("H") == bar2.get("params", {}).get("H") and os.path.isfile(os.path.join(fv, "output", "pic.png")), "the project's copy is the new part, and the pictures are still there")

# the tab is closed and opened again: the pictures are kept
ok(shell.close_tab(shell.tabs.indexOf(w)) and W.editor_of(V.id) is None, "the tab closes")
w = timed("Visualize: open a saved project", lambda: W.open_cell(V.id, "document"))
ok(w is not None and w.block_model and abs(extent_x(w) - 150.0) < 1e-6 and w.proj["sun"]["time"] == "09:30", "opened again, the project is as it was (the new part, the sun)")
ok(os.path.isfile(os.path.join(W.node_state[V.id]["file"], "output", "pic.png")), "and the pictures from before are still in its working folder")
ok(W.sync_editors() == [] and not w.is_dirty(), "opening is not a change")

# renamed: the pictures follow the name
shell.close_tab(shell.tabs.indexOf(w))
P.rename_node(V.id, "Bar renders")
w = W.open_cell(V.id, "document")
ok(w is not None and os.path.basename(W.node_state[V.id]["file"]) == "Bar renders.gpv" and os.path.isfile(os.path.join(W.node_state[V.id]["file"], "output", "pic.png")), "after a rename the project and its pictures follow the name")
ok(W.sync_editors() == [] and not os.path.exists(fv), "(and nothing is left under the old name)")
fv = W.node_state[V.id]["file"]

# a change while the tab is closed: Refresh is kept for the next open
ok(shell.close_tab(shell.tabs.indexOf(w)), "(closed again)")
PART.data["doc"] = bar
P.touch(PART.id, "geometry")
d_, f_ = W.refresh_project()
ok(not f_ and V.data["model"].get("pending") and V.data["model"]["hash"] == ad.hash_of(bar2), f"Refresh with the tab closed notes it for the next open ({V.data['model']})")
W.notes = []
w = W.open_cell(V.id, "document")
ok(abs(extent_x(w) - 100.0) < 1e-6 and w.proj["sun"]["time"] == "09:30", f"opening takes it: 100 mm, the sun kept ({extent_x(w):.1f})")
W.sync_editors()
ok(V.data["model"]["hash"] == ad.hash_of(bar) and not V.data["model"].get("pending") and not w.is_dirty(), "and the record is up to date and saved")

# a change that was NOT refreshed: opening says so and takes nothing
ok(shell.close_tab(shell.tabs.indexOf(w)), "(closed again)")
PART.data["doc"] = bar2
P.touch(PART.id, "geometry")
W.notes = []
w = W.open_cell(V.id, "document")
ok(abs(extent_x(w) - 100.0) < 1e-6 and any("Refresh its Model cell" in t for t in W.notes), "opening after a change that was not refreshed keeps the old model and says to Refresh")
ok(W.sync_editors() == [] and P.status(V.id, "model") == wp.REFRESH, "and the cell still says refresh")
shell.close_tab(shell.tabs.indexOf(w))
PART.data["doc"] = bar
P.touch(PART.id, "geometry")
W.refresh_project()

# export gives the folder with the pictures
ok(W.sync_editors() == [], "(nothing waits)")
outv = os.path.join(T, "outv")
os.makedirs(outv)
pe = timed("Visualize: export", lambda: ad.export(W, V, outv))
ok(pe.endswith(".gpv") and os.path.isfile(os.path.join(pe, "visualize.json")) and os.path.isfile(os.path.join(pe, "source", "Bar.gpd")) and os.path.isfile(os.path.join(pe, "output", "pic.png")),
   f"Export writes the .gpv folder, with the pictures ({os.path.basename(pe)})")
w3 = shell.new_addon_tab("visualize", pe)
ok(w3 is not None and w3.proj is not None and abs(extent_x(w3) - 100.0) < 1e-6, "and it opens in Visualize by itself, with the part")
if w3 is not None:
    shell.close_tab(shell.tabs.indexOf(w3))

# ------------------------------------------------------------------------------------------------------ an assembly
P.link(ASM.id, "geometry", V2.id, "model")
w = timed("Visualize: first open (an assembly)", lambda: W.open_cell(V2.id, "document"))
ok(w is not None and w.block_model and w.proj is not None and len(w.bodies) == 1, f"an assembly is a model too ({len(w.bodies) if w is not None else None} body)")
W.sync_editors()
fv2 = W.node_state[V2.id]["file"]
ok(os.listdir(os.path.join(fv2, "source")) == ["Frame.gpa"] and "source/Frame.gpa" in folder_files(V2) and V2.data["model"]["kind"] == "assembly", "with its own copy of the assembly")
shell.close_tab(shell.tabs.indexOf(w))

# ------------------------------------------------------------------------------------------------------ the project file comes back
shell.tabs.setCurrentWidget(W)
W.load(fp)
P = W.project
V = [n for n in P.nodes.values() if n.title == "Bar pictures"][0]
ok(not P.is_dirty() and W.node_state == {}, "a project that was just opened is not changed")
ok(P.status(V.id, "document") == wp.OK, "the Visualize block is ok after opening the file")
w = W.open_cell(V.id, "document")
ok(w is not None and w.block_model and w.proj["sun"]["time"] == "09:30" and abs(extent_x(w) - 100.0) < 1e-6, f"and its project comes back from the file as it was ({w.proj['sun']['time'] if w is not None else None}, {extent_x(w) if w is not None else None})")
ok(W.sync_editors() == [] and not w.is_dirty(), "opening it is not a change")
shell.close_tab(shell.tabs.indexOf(w))

# delete: the tab goes, the working folder is forgotten
w = W.open_cell(V.id, "document")
W.scene.clearSelection()
sel = [it for it in W.scene.items() if hasattr(it, "nid") and it.nid == V.id]
sel[0].setSelected(True)
ok(W.delete_selected() == 1 and V.id not in P.nodes and shell.tabs.indexOf(w) < 0 and V.id not in W.node_state, "Delete removes the block and closes its tab")

# the add-on switched off
real = addons.tab_kinds
addons.tab_kinds = lambda: {k: v for k, v in real().items() if k != "visualize"}
okk, why = wb_nodes.availability(W, "visualize")
ok(not okk and "Renderer" in why, f"with the add-on switched off the block says why ({why[:70]})")
addons.tab_kinds = real

print()
print("--- how long (this machine, no display, one run)")
for label, secs in TIMES:
    print(f"     {secs * 1000:8.0f} ms  {label}")
print(("ALL OK" if not FAILS else f"{len(FAILS)} FAILED:\n  " + "\n  ".join(FAILS)))
sys.exit(1 if FAILS else 0)
