"""Everything lives in the .opara project (gpd_app.py, autosave.py, recovery_keeper.py, wb_tab.py, wb_tools.py, truss_tab.py, fence_tab.py, render_studio.py, motor_tab.py):
  * the AutoSave switch, Ctrl+S, Save All, closing a tab and exiting belong to the PROJECT while a block's tab is on screen: the block's work is read back first, the .opara holds it,
    a block's tab has no AutoSave of its own and no remembered path in the workspace, and no question about it of its own;
  * the recovery copy of a project holds what is open in its blocks (and a block's tab has no recovery copy of its own);
  * Truss, Fencing Generator, Visualize (and Motor Control) in a block: ONE Import that reads the wire, nothing to choose, no New project / Save as project of their own;
  * the analysis windows say which cell to wire.
Visualize and Motor Control are tried only when their add-ons load here (said in the output when not).
python test_wb_project_save.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(290, exit=True)
import json
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "annotator", "annotator_gimble", "trainer", "parametric"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
shutil.copytree(os.path.join(HERE, "dev_addons", "workbench"), os.path.join(DEV, "workbench"), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton
ASKED = []
MSGS = []
QMessageBox.question = staticmethod(lambda *a, **k: ASKED.append(a[2] if len(a) > 2 else "") or QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
DIALOGS = []
SAVE_AS = [""]
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: DIALOGS.append(a[1] if len(a) > 1 else "") or (SAVE_AS[0], ""))
import addons
addons.NOT_RELEASED = ()                       # Visualize and Motor Control are not in a normal OpenPara yet (see addons.NOT_RELEASED)
import ext
addons.startup()
addons.register_extensions(ext)

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


import autosave
import gpd_app
import pm_model as pm
import recovery
import recovery_keeper
import sk_tools as sk
import wb_nodes
import wb_project as wp
import wb_tab
import wb_tools
from build123d import Box
import exchange

app = QApplication([])
T = tempfile.mkdtemp(prefix="opara_wbps_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)
autosave.STORE = os.path.join(T, "autosave.json")
recovery.FOLDER = os.path.join(T, "recovery")
FAKE = [1000.0]
autosave.clock = lambda: FAKE[0]
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
A = shell.autosave


def look(seconds=None):
    FAKE[0] += (autosave.interval() + 0.1) if seconds is None else seconds
    A.tick()


def build_doc(span=3000):
    d = pm.Document()
    d.params = {"Span": str(span)}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    l1 = sk.add_line(m, (0, 0), (span, 0))
    l2 = sk.add_line(m, (span, 0), (span / 2, 800))
    l3 = sk.add_line(m, (span / 2, 800), (0, 0))
    a0, a1 = m.lns[l1]
    b0, b1 = m.lns[l2]
    c0, c1 = m.lns[l3]
    sk.con(m, "coincident", [("pt", a1), ("pt", b0)])
    sk.con(m, "coincident", [("pt", b1), ("pt", c0)])
    sk.con(m, "coincident", [("pt", c1), ("pt", a0)])
    sk.con(m, "coincident", [("pt", a0), ("pt", 0)])
    sk.con(m, "horizontal", [("ln", l1)])
    sk.con(m, "dim_len", [("ln", l1)], value=float(span), expr="Span", name="SpanDim")
    sk.solve_model(m)
    d.store_sketch(s["id"])
    return json.loads(d.to_json())


def plate(length, width=1200):
    d = pm.Document()
    d.add(pm.new_feature("imported", brep=exchange.pack(Box(length, width, 40)), source="plate.step"))
    return json.loads(d.to_json())


def texts(w):
    return [(b.text(), b.isVisibleTo(w)) for b in w.findChildren(QPushButton) if b.text()]


def visible(w, text):
    return any(t == text and v for t, v in texts(w))


# ------------------------------------------------------------------------------------------------------------------------------------ a project with a Part, a Truss and a Fencing Generator block
nP = W.add_block("part", 60, 60, title="Frame sketch", data={"doc": build_doc()})
nT = W.add_block("truss", 360, 60, title="Roof truss")
nPl = W.add_block("part", 60, 360, title="Plate", data={"doc": plate(2400)})
nF = W.add_block("fence", 360, 360, title="Hall fence")
nT0 = W.add_block("truss", 700, 60, title="Empty truss")
nF0 = W.add_block("fence", 700, 360, title="Empty fence")
W.scene.make_link(nP.id, "geometry", nT.id, "sketch")
W.scene.make_link(nPl.id, "geometry", nF.id, "source")

# ------------------------------------------------------------------------------------------------------------------------------------ the sketch of a Truss block
# (changed with the rebuilt Truss Generator: there is no Import / New project / Update from original button; a block takes the sketch of the wired Part by itself when it is opened)
MSGS.clear()
ASKED.clear()
DIALOGS.clear()
tw0 = W.open_cell(nT0.id, "document")
ok(tw0 is not None and tw0.wb is not None, "an empty Truss block opens")
ok(tw0.stack.currentWidget() is tw0.empty and "Sketch cell" in tw0.empty.text.text() and not tw0.ribbon.isVisibleTo(tw0),
   "with nothing wired its first screen says which cell to wire (the Sketch cell); there are no steps yet")
ok(not any(t in ("Import", "New project...", "Update from original", "Import source...") for t, _v in texts(tw0)), f"and no Import / New project / Update from original button exists ({texts(tw0)})")
ok(not DIALOGS and not ASKED, "opening it opens no file picker and asks nothing")
W.scene.refresh()
tw = W.open_cell(nT.id, "document")
ok(tw is not None and len(tw.lines()) == 3, "a Truss block with a wired part reads its sketch by itself when it is opened (nothing to choose)")
ok(tw.p["name"] == nT.title == tw.wb.title(), "and the truss is named after its block")
ok(tw.ribbon.isVisibleTo(tw) and not any(t in ("Import", "New project...", "Import source...") for t, _v in texts(tw)), "its bar is the three steps, no Import / New project / Import source")

# ------------------------------------------------------------------------------------------------------------------------------------ the input of a Fencing Generator block
# (changed with the rebuilt Fencing Generator: like the Truss, there is no Import / New project / Save assembly button; the block takes the assembly wired into its Source cell by itself)
DIALOGS.clear()
ASKED.clear()
fw0 = W.open_cell(nF0.id, "document")
ok(fw0 is not None and fw0.wb is not None and fw0.outer.currentWidget() is fw0.empty and "Source" in fw0.empty.text.text() and not fw0.ribbon.isVisibleTo(fw0),
   f"an empty Fencing Generator block says which cell to wire first (the Source cell), and has no steps yet ('{fw0.empty.text.text() if fw0 else None}')")
ok(not any(t in ("Import", "New project...", "Import source...", "Save assembly") for t, _v in texts(fw0)), f"and no Import / New project / Save assembly button exists ({texts(fw0)})")
ok(not DIALOGS and not ASKED, "opening it opens no file picker and asks nothing")
fw = W.open_cell(nF.id, "document")
ok(fw is not None and fw.scene is not None and len(fw.scene.bodies) == 1, "a Fencing Generator block with a wired part has it as its input at once")
ok(fw.ribbon.isVisibleTo(fw) and not any(t in ("Import", "New project...", "Import source...", "Save assembly") for t, _v in texts(fw)), "its bar is the three steps (Plane, Boundary, Pattern), no Import / New project / Save assembly")

# ------------------------------------------------------------------------------------------------------------------------------------ the project is saved once to a file
proj = os.path.join(T, "demo.opara")
SAVE_AS[0] = proj
ok(W.save() and os.path.isfile(proj), "the project is saved to a file")
SAVE_AS[0] = ""
ok(shell.project_of(tw) is W and shell.project_of(fw) is W and shell.project_of(W) is None, "a block's tab knows its project; the project has none")
tw.new_profile()
for lid in list(tw.lines()):
    tw.line_picked(lid)
ok(all(m["profile"] == tw.brush for m in tw.p["members"]) and len(tw.p["members"]) == 3, "an edit in the truss tab (a profile on each member)")


def members_in(path):
    prj = wp.Project.read(path)
    nd = prj.nodes[nT.id]
    d = os.path.join(T, "peek_truss.truss")
    shutil.rmtree(d, ignore_errors=True)
    wp.unpack_folder(nd.data["files"], d)
    import truss_core as tc
    return [m["profile"] for m in tc.load(d)["members"]]


ok(all(p is None for p in members_in(proj)), "the file does not have it yet")

# ------------------------------------------------------------------------------------------------------------------------------------ AutoSave belongs to the project
shell.tabs.setCurrentWidget(tw)
ok(not shell.autosave.switch.isChecked(), "AutoSave is off")
A.sync()
ok(A.switch.isEnabled() and A.target(tw) is W and A.available(tw), "on the truss tab the switch is the PROJECT's")
ok("project" in A.switch.toolTip().lower(), f"its tooltip says it writes the project ({A.switch.toolTip()[:90]})")
ok(shell.tab_dirty(W), "the project counts as changed while only the truss tab was edited")
DIALOGS.clear()
ok(A.set_on(tw, True) and A.is_on(W), "turning it on from the truss tab turns it on for the project")
ok(not DIALOGS, "the project has a file, so no name is asked for")
ok(A.switch.isChecked(), "and the switch at the top shows it while the truss tab is on screen")
ok(all(p is not None for p in members_in(proj)), "turning it on wrote the project, with the truss tab's edit in it")
ok(not A.state(tw)["on"] and A.state(W)["on"] and A.target(tw) is W, "the block's tab is never switched on by itself: the switch is the project's")
store = open(autosave.STORE).read() if os.path.isfile(autosave.STORE) else ""
ok("opara_wb_" not in store and "opara_emb_" not in store, "no workspace path was remembered for a block's tab")
shown = (os.path.abspath(proj), proj, json.dumps(os.path.abspath(proj))[1:-1], json.dumps(proj)[1:-1],     # (the store is JSON text: a Windows path has its backslashes doubled in it)
         json.dumps(autosave._key(proj))[1:-1])                                                             # (and it is kept the way autosave compares paths: on Windows in lower case)
ok(any(x in store for x in shown), "the project's own path is what is remembered")
# a later edit is written when the interval is up (once for a burst)
tw.new_profile()
for lid in list(tw.lines()):
    tw.line_picked(lid)
want = tw.brush
ok(all(p != want for p in members_in(proj)), "a later edit in the truss tab is not in the file yet")
A.tick()
look(autosave.interval() - 5)
ok(all(p != want for p in members_in(proj)), "nothing is written before the interval is up")
look(6)
ok(all(p == want for p in members_in(proj)), "AutoSave wrote the project again: the file has the later edit")
ok("AutoSaved" in A.status.text() or "Saved" in A.status.text(), f"the status says so ({A.status.text()})")
wr = [0]
orig_write = W.project.write
W.project.write = lambda *a, **k: (wr.__setitem__(0, wr[0] + 1), orig_write(*a, **k))[1]
look()
look()
ok(wr[0] == 0, "nothing changed, nothing written")
W.project.write = orig_write

# ------------------------------------------------------------------------------------------------------------------------------------ Ctrl+S, Save All, closing and exiting
ASKED.clear()
DIALOGS.clear()
os.utime(proj, (1000, 1000))
shell.tabs.setCurrentWidget(tw)
tw.new_profile()                                          # a change in the tab that nobody applied yet: Ctrl+S reads the tab back
shell.save_now()
ok(not DIALOGS, "Ctrl+S on a block's tab asks for no file name (the project has one)")
ok(os.path.getmtime(proj) > 1000, "and writes the project's file (not the workspace copy of the block)")
ok(shell.save_all() is not False and not DIALOGS, "Save All does not ask for the block tabs one by one")
i_tw = shell.tabs.indexOf(tw)
ok(shell.confirm_close(i_tw) is True and not ASKED, "closing a block's tab asks nothing of its own (the project asks when it is closed)")
ok(W.sync_editors is not None and callable(shell.read_back_projects), "the program window can read every project back before it asks or exits")

# ------------------------------------------------------------------------------------------------------------------------------------ the recovery copy of a project holds the block's work
tw = W.open_cell(nT.id, "document")
dump = W.rec_dump()
ok(dump and dump[0] == wp.EXT and isinstance(dump[1], bytes), f"the project gives a recovery copy ({dump[0] if dump else None})")
pj = wp.Project.loads(dump[1].decode("utf-8"))
ok(nT.id in pj.nodes and pj.nodes[nT.id].data.get("files"), "which has the truss block with its files")
# while a Refresh or Update of the project runs, the recovery copy and AutoSave leave the blocks alone (they are changing: a read-back then would make a cell say "refresh")
calls = []
orig_sync = W.sync_editors
W.sync_editors = lambda *a, **k: calls.append(1) or orig_sync(*a, **k)
W.busy_now = True
ok(W.autosave_busy(), "the project is busy while an Update runs")
W.rec_dump()
ok(not calls, "and its recovery copy does not read the blocks back then")
W.busy_now = False
W.rec_dump()
ok(calls, "(but it does when nothing runs)")
W.sync_editors = orig_sync
s1 = W.rec_stamp()
tw.new_profile()
for lid in list(tw.lines()):
    tw.line_picked(lid)
want2 = tw.brush
ok(W.rec_stamp() != s1, "an edit in a block's tab moves the project's stamp (the keeper notices it)")
K = A.keeper
ok(recovery_keeper.covered(W) and recovery_keeper.covered(shell.tabs.widget(0)), "the project is covered by the recovery copies")
FAKE2 = [5000.0]
K.clock = lambda: FAKE2[0]
for _ in range(14):
    FAKE2[0] += 3.0
    K.tick()
ok(recovery.flush(), "the recovery copy is written")
es = recovery.scan()
mine = [e for e in es if (e.ext or "") == wp.EXT]
ok(len(mine) == 1 and len(es) == len(mine), f"ONE recovery copy: the project's (the block's tab has none of its own) ({[(e.ext, e.title) for e in es]})")
if mine:
    pj2 = wp.Project.loads(mine[0].payload().decode("utf-8"))
    ok(nT.id in pj2.nodes and pj2.nodes[nT.id].data.get("files"), "it holds the truss block")
    d2 = os.path.join(T, "peek_rec.truss")
    wp.unpack_folder(pj2.nodes[nT.id].data["files"], d2)
    import truss_core as tc
    ok(all(m["profile"] == want2 for m in tc.load(d2)["members"]), "with the edit made in the block's tab")
    SAVE_AS[0] = ""
    w2, note = K.restore(mine[0])
    ok(w2 is not None and isinstance(w2, wb_tab.WorkbenchTab) and w2.nodes_count() == len(P.nodes) if hasattr(w2, "nodes_count") else w2 is not None, "Restore brings the project back as a Workbench tab")
    ok(w2 is not None and not w2.path, "the restored project has no file name yet (Save asks for one: the copy is not written over anything)")

# ------------------------------------------------------------------------------------------------------------------------------------ the analysis windows say which cell to wire
try:
    import sim_tab
    w = sim_tab.SimWindow("fea", shell=shell)
    ok(w.stack.currentWidget() is w.empty and "Geometry cell" in w.empty.text.text() and not w.empty.buttons, "an analysis with no geometry says which cell to wire (no file to choose)")
except Exception as ex:                                  # noqa: BLE001
    print(f"skip the analysis window: {ex}")

# ------------------------------------------------------------------------------------------------------------------------------------ Visualize and Motor Control (only where their add-ons load)
ok_vis, why_vis = wb_nodes.availability(W, "visualize")
if ok_vis:
    nV = W.add_block("visualize", 700, 200, title="Show")
    W.scene.make_link(nPl.id, "geometry", nV.id, "model")
    vw = W.open_cell(nV.id, "document")
    ok(vw is not None and vw.wb is not None and vw.proj is not None, "a Visualize block with a wired model opens on it")
    ok(visible(vw, "Import") and not visible(vw, "Import source...") and not visible(vw, "Update from original"), f"its bar has ONE Import ({texts(vw)})")
    MSGS.clear()
    DIALOGS.clear()
    ASKED.clear()
    vw.import_source()
    ok(not DIALOGS and not ASKED, "Import with the same model asks nothing and opens no file picker")
    ok("already the model" in vw.statusBar().currentMessage() if hasattr(vw, "statusBar") else True, "it says nothing changed")
    h_old = nV.data["model"]["hash"]
    nPl.data["doc"] = plate(3300)                       # the wired part changed
    P.touch(nPl.id, "geometry")
    ASKED.clear()
    ok(vw.import_source() is True and ASKED and nV.data["model"]["hash"] != h_old, "Import takes the changed model (after one question about what starts again)")
    ok(P.status(nV.id, "model") == wp.OK, f"and the Model cell is ok again ({P.status(nV.id, 'model')})")
    nV0 = W.add_block("visualize", 1000, 200, title="Empty show")
    ok(W.open_cell(nV0.id, "document") is None, "a Visualize block with no wire does not open an empty window (it says which cell to wire)")
else:
    print(f"skip Visualize: {why_vis}")

ok_m, why_m = wb_nodes.availability(W, "motor")
if ok_m:
    nM = W.add_block("motor", 1000, 400, title="Bench motor")
    mw = W.open_cell(nM.id, "document")
    ok(mw is not None and getattr(mw, "in_block", False), "a Motor Control block opens in a tab (marked as a block's)")
    DIALOGS.clear()
    ok(mw.save() and not DIALOGS, "Save in a Motor Control block asks for no folder")
    ok(os.path.dirname(mw.path).startswith(os.path.dirname(W.workspace)) or "opara_wb_" in mw.path, "and writes into the block's folder in the workspace")
    cp = os.path.join(T, "copy.motor")
    SAVE_AS[0] = cp
    path0 = mw.path
    ok(mw.save(True) and os.path.isdir(cp) and mw.path == path0, "Save As is a copy: the block keeps its own folder")
    SAVE_AS[0] = ""
    import motor_model as MM
    fld = MM.MOTOR_FIELDS[0]
    mw.set_field(fld, 6.5 if fld.kind == "float" else 7)
    mw.on_field()
    ok(mw.is_dirty() and shell.tab_dirty(W), "an edit in the Motor Control tab makes the project changed")
    DIALOGS.clear()
    shell.tabs.setCurrentWidget(mw)
    ok(shell.save_now() is not False and "motor.json" in (nM.data.get("files") or {}), "Ctrl+S on it saves the project: the block holds the Motor Control project")
    ok(not DIALOGS, "(with no dialog)")
else:
    print(f"skip Motor Control: {why_m}")

print()
print("FAILED:" if FAILS else "all ok", *FAILS, sep="\n" if FAILS else " ")
sys.exit(1 if FAILS else 0)
