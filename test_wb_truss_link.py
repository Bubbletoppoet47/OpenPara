"""The Truss Generator in the Workbench with an input and an output (wb_tools.py, wb_project.py, wb_parts.py, truss_core.py, truss_tab.py): a Part block is wired into its Sketch cell
(one wire; the cell is optional, the importer of the window still works), Refresh takes the part's sketch (and again when the part changed: the members stay), the truss is wired into
an assembly's Parts cell and inserted as a LINKED sub-assembly that follows the truss, and exporting from the window asks for a folder and writes there, never into the project.
python test_wb_truss_link.py"""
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
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
shutil.copytree(os.path.join(HERE, "dev_addons", "workbench"), os.path.join(DEV, "workbench"), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
MSGS = []
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
import addons
import ext
addons.startup()
addons.register_extensions(ext)

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


import asm_links as al
import asm_model as am
import assembly
import gpd_app
import pm_model as pm
import sk_tools as sk
import truss_core as tc
import wb_nodes
import wb_parts
import wb_project as wp
import wb_tab
import wb_tools
import PyQt6.QtWidgets as qw
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
T = tempfile.mkdtemp(prefix="opara_wbtl_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)


def build_doc(span=3000):
    """A part with one sketch of three lines (a triangle) and two configurations (Default and Wide) of its Span."""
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
    d.cfg_add_col("g:Span")
    d.cfg_add("Wide")
    d.cfg_set_cell("Wide", "g:Span", str(span + 1000))
    d.cfg_apply("Default")
    return d


def doc_json(d):
    return json.loads(d.to_json())


def comp_x(w, c):
    return w.solid_of(c).bounding_box().size.X


# ------------------------------------------------------------------------------------------------------------------------------------ the cells and the wires
sp = wp.spec_of("truss")
ok([c.key for c in sp.cells] == ["sketch", "document"], "a Truss Generator block has a Sketch cell and the Truss Generator cell")
ok(sp.cell("sketch").role == "import" and sp.cell("sketch").optional and not sp.cell("sketch").many and sp.cell("document").provides == ("truss",), "the Sketch cell takes one wire and may stay empty; the truss cell gives one thing")
d0 = build_doc()
nP = W.add_block("part", 60, 60, title="Frame sketch", data={"doc": doc_json(d0)})
nP2 = W.add_block("part", 60, 260, title="Other", data={"doc": doc_json(build_doc(2000))})
nT = W.add_block("truss", 360, 60, title="Roof truss")
nA = W.add_block("assembly", 700, 60, title="Hall")
ok(P.status(nT.id, "sketch") == wp.OK, f"with nothing wired the Sketch cell is ok ({P.status(nT.id, 'sketch')})")
ok(P.status(nT.id, "document") == wp.INCOMPLETE, "and the truss itself is incomplete (nothing in it)")
k = W.scene.make_link(nP.id, "geometry", nT.id, "sketch")
ok(k is not None and [x.a for x in P.incoming_all(nT.id, "sketch")] == [nP.id], "a Part block wires into the Sketch cell")
ok(W.scene.make_link(nP2.id, "geometry", nT.id, "sketch") is None, "only one (a second part is refused: single input)")
ok(W.scene.make_link(nP.id, "geometry", nT.id, "document") is None, "the truss cell takes nothing in")
ok(P.status(nT.id, "sketch") == wp.REFRESH, f"a wired part says refresh ({P.status(nT.id, 'sketch')})")
ok(W.scene.make_link(nT.id, "document", nA.id, "parts") is not None, "the truss wires into the Parts cell of an assembly")
ok(W.scene.make_link(nT.id, "document", nA.id, "geometry") is None, "(and not into the assembly's own cell)")
nT2 = W.add_block("truss", 360, 260, title="Second")
ok(W.scene.make_link(nT.id, "document", nT2.id, "sketch") is None, "a truss does not wire into another truss's sketch")
ok(W.scene.make_link(nT2.id, "document", nA.id, "parts") is not None, "(a second truss may go into the same assembly: the assembly takes any number)")
W.scene.remove_nodes([nT2.id])

# ------------------------------------------------------------------------------------------------------------------------------------ Refresh takes the sketch of the part (the truss is closed)
done, failed = W.refresh_project()
ok(not failed and P.status(nT.id, "sketch") == wp.OK, f"Refresh Project takes the sketch ({P.status(nT.id, 'sketch')}, {failed})")
files = nT.data.get("files")
ok(files and {"project.json", "sketch.gpd"} <= set(files), f"the block holds the truss folder with the sketch ({sorted(files or {})})")
ok(P.status(nT.id, "document") == wp.OK, "the truss has something in it now")
tf = os.path.join(T, "peek.truss")
wp.unpack_folder(files, tf)
pj = tc.load(tf)
ok(pj["sketch"]["name"] and tc.SketchSource(pj["sketch"]["doc"], pj["sketch"]["sid"]).configs() == ["Default", "Wide"], "its sketch is the part's (both configurations)")
ok(len(pj["members"]) == 3 and all(m["profile"] is None for m in pj["members"]), "every line of it is a member already, none with a profile yet")
ok(wb_tools.truss_assembly(W, nT) is None, "a truss whose members have no profile gives nothing to an assembly")

# ------------------------------------------------------------------------------------------------------------------------------------ the window: the wired part is offered; members are made
tw = W.open_cell(nT.id, "document")
ok(tw is not None and tw.wb is not None, "the truss window of the block has the Workbench hook")
ch = tw.sketch_choices()
ok(ch and ch[0][0].startswith("Wired Part: Frame sketch"), f"Import source lists the wired part first ({[c[0] for c in ch][:2]})")
ok(len(tw.lines()) == 3 and tw.p["sketch"]["name"], "the window shows the part's three lines")
ok(len(tw.p["members"]) == 3 and tw.sel_member == tw.p["members"][0]["id"], "the window has the three members loaded (the first is selected)")
tw.new_profile()                                          # press a new profile, then click each line: the members get it and are built
for lid in list(tw.lines()):
    tw.line_picked(lid)
ok(all(m["profile"] == tw.brush for m in tw.p["members"]) and len(tw.built.members) == 3, "a profile on each of the three members")
ch = W.sync_editors()
ok(ch == [nT.id], f"the project takes the truss ({ch})")
ok(P.status(nA.id, "parts") == wp.REFRESH or P.status(nA.id, "parts") == wp.OK, "(the assembly's Parts cell is looking at it)")

# ------------------------------------------------------------------------------------------------------------------------------------ the output: a sub-assembly
asm1 = wb_tools.truss_assembly(W, nT)
ok(asm1 is not None and len(asm1["components"]) == 3 and len(asm1["parts"]) == 3 and all(v["kind"] == "part" for v in asm1["parts"].values()), "the truss gives ONE assembly with its three members as parts inside it")
ok(all(am.is_embedded(c["path"]) for c in asm1["components"]), "the members are copies inside it (no file)")
ok(asm1["cfg"]["names"] == ["Default", "Wide"], "with the configurations of the sketch")
wb_tools.truss_assembly(W, nT)
W.node_state[nT.id].pop("asm_cache")
asm2 = wb_tools.truss_assembly(W, nT)
ok(asm1 == asm2, "built again from the same truss it is the same (a reopened project does not look changed)")

# ------------------------------------------------------------------------------------------------------------------------------------ Insert Component: the wired truss is linked
sw = W.open_cell(nA.id, "geometry")
ASKED = []
sw.ask_rebuild = lambda names: (ASKED.append(list(names)), True)[1]
items = wb_parts.project_sources(W, exclude=nA.id)
ok([(i["name"], i["linked"], i["what"]) for i in items if i["what"] == "truss"] == [("Roof truss", True, "truss")], f"the chooser offers the wired truss, linked ({[(i['name'], i['linked'], i['what']) for i in items]})")
wb_parts.choose_sources = lambda tab, its, parent=None: ("project", [i for i in its if i["what"] == "truss"])
sw.insert_dialog()
ok(len(sw.asm.components) == 1, "the truss was inserted as ONE component")
c = sw.asm.components[0]
ent = sw.asm.parts[am.embed_key(c["path"])]
ok(ent["kind"] == "assembly" and ent.get("link") == nT.id, f"a sub-assembly that follows the truss block ({ent['kind']}, {ent.get('link')})")
X0 = comp_x(sw, c)
ok(sw.solid_of(c) is not None and X0 > 2900, f"it builds (the truss is {X0:.0f} long)")
ok(W.sync_editors() == [nA.id] and P.status(nA.id, "geometry") == wp.OK and P.status(nA.id, "parts") == wp.OK, "the project takes the assembly; nothing waits to be refreshed")
sw.refresh_tree()
txt = []
root = sw.tree.topLevelItem(0)
for i in range(root.childCount()):
    if root.child(i).text(0).startswith("Components"):
        txt = [root.child(i).child(j).text(0) for j in range(root.child(i).childCount())]
ok(any(t.endswith("(linked)") for t in txt), f"the tree says (linked) ({txt})")

# ------------------------------------------------------------------------------------------------------------------------------------ the part changes: the sketch, the truss and the assembly follow
pe = W.open_cell(nP.id, "geometry")
pe.doc.cfg_set_cell("Default", "g:Span", "3600")
pe.doc.cfg_apply("Default")
pe.update_all()
ok(W.sync_editors() == [nP.id], "(the part was edited: the span of the first configuration is 3600)")
ok(P.status(nT.id, "sketch") == wp.REFRESH and P.status(nA.id, "parts") == wp.OK, "the truss says refresh; the assembly does not know yet")
done, failed = W.refresh_project()
ok(not failed, f"Refresh Project ({done} steps)")
ok(P.status(nT.id, "sketch") == wp.OK and P.status(nA.id, "parts") == wp.OK and P.status(nA.id, "geometry") == wp.OK, "the sketch is taken and the assembly is up to date")
ok(len(tw.p["members"]) == 3, "the members stayed")
ok(abs(comp_x(sw, sw.asm.components[0]) - (X0 + 600)) < 100, f"the truss in the assembly follows (now {comp_x(sw, sw.asm.components[0]):.0f} long, was {X0:.0f})")
ok(len(sw.undo) >= 1, "(an undo step was made)")

# the truss window closed: Refresh works on the block's data
shell.close_tab(shell.tabs.indexOf(tw))
ok(W.editor_of(nT.id) is None, "(the truss window is closed)")
pe.doc.cfg_set_cell("Default", "g:Span", "3200")
pe.doc.cfg_apply("Default")
pe.update_all()
W.sync_editors()
done, failed = W.refresh_project()
ok(not failed and P.status(nA.id, "parts") == wp.OK, "Refresh Project with the truss closed")
ok(abs(comp_x(sw, sw.asm.components[0]) - (X0 + 200)) < 100, f"and the assembly follows ({comp_x(sw, sw.asm.components[0]):.0f})")
wp.unpack_folder(nT.data["files"], os.path.join(T, "peek2.truss"))
ok(len(tc.load(os.path.join(T, "peek2.truss"))["members"]) == 3, "the closed truss kept its members")

# Edit Component on the linked truss opens the truss itself
sw.sel_comp = sw.asm.components[0]["id"]
nm = len(sw.embed_edit)
r = sw.edit_component()
ok(r is not None and r is W.editor_of(nT.id) and len(sw.embed_edit) == nm, "Edit Component on the linked truss opens the Truss Generator block's own window")
tw = r

# ------------------------------------------------------------------------------------------------------------------------------------ exporting: ask for a folder, write there, add nothing to the project
dest = os.path.join(T, "out")
os.makedirs(dest)
CHOSEN = {"path": dest}
QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: CHOSEN["path"])
n_nodes = len(P.nodes)
ws_before = sorted(os.listdir(W.workspace))
tw.export_dialog()
ex = os.path.join(dest, "exports")
names = sorted(os.listdir(ex)) if os.path.isdir(ex) else []
ok(any(n.endswith(".gpa") for n in names) and "cut_list.csv" in names and sum(n.endswith(".gpd") for n in names) == 3, f"the export is in the folder that was chosen ({names})")
ok(any(os.path.isdir(os.path.join(ex, n)) for n in names), "with the STEP / STL of each configuration")
gpa = json.load(open(os.path.join(ex, next(n for n in names if n.endswith(".gpa")))))
ok(all(c_["path"].endswith(".gpd") and not am.is_embedded(c_["path"]) for c_ in gpa["components"]) and not gpa.get("parts"), "the exported assembly names its part files, as it always did")
ok(len(P.nodes) == n_nodes and sorted(os.listdir(W.workspace)) == ws_before, "and nothing was added to the project: no new block, nothing in its folder")
CHOSEN["path"] = ""
shutil.rmtree(ex)
tw.export_dialog()
ok(not os.path.exists(ex), "Cancel exports nothing")
ok(len(P.nodes) == n_nodes, "(and the project is as it was)")

# a truss that is not in the Workbench exports where its own folder is, as before
tw2 = shell.new_addon_tab("truss", None)
ok(tw2.wb is None, "(a truss window of its own has no hook)")

# ------------------------------------------------------------------------------------------------------------------------------------ the file; links lost and found
f1 = os.path.join(T, "hall.opara")
qw.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (f1, ""))
ok(W.save(True), "the project is saved")
raw = json.load(open(f1))
tn = next(n for n in raw["nodes"] if n["kind"] == "truss")
ok(any(l["from"] == nP.id and l["to"] == tn["id"] and l["to_cell"] == "sketch" for l in raw["links"]) and any(l["from"] == tn["id"] and l["to_cell"] == "parts" for l in raw["links"]), "the wires are in the file")
assembly.AssemblyWindow.ask_rebuild = lambda self, names: True
shell.close_tab(shell.tabs.indexOf(W))
W3 = shell.open_path(f1)
p3 = W3.project
nA3 = next(n for n in p3.nodes.values() if n.kind == "assembly")
nT3 = next(n for n in p3.nodes.values() if n.kind == "truss")
ok(p3.status(nA3.id, "parts") == wp.OK and p3.status(nT3.id, "sketch") == wp.OK, "the reopened project says nothing is waiting")
sw3 = W3.open_cell(nA3.id, "geometry")
ok(al.linked(sw3.asm.parts) == {k_: nT3.id for k_ in al.linked(sw3.asm.parts)} and al.linked(sw3.asm.parts), "the component still follows the truss")
ok(W3.sync_editors() == [], "and opening it is not a change (the truss built again is the same)")
lk = p3.incoming_all(nA3.id, "parts")[0]
W3.scene.remove_link(lk)
sw3.refresh_tree()
txt = []
root = sw3.tree.topLevelItem(0)
for i in range(root.childCount()):
    if root.child(i).text(0).startswith("Components"):
        txt = [root.child(i).child(j).text(0) for j in range(root.child(i).childCount())]
ok(any("(link lost)" in t for t in txt) and comp_x(sw3, sw3.asm.components[0]) > 3000, f"unwired: (link lost), and the last copy stays ({txt})")

# a project from before the Sketch cell
old = json.load(open(f1))
for n in old["nodes"]:
    if n["kind"] == "truss":
        n["cells"].pop("sketch", None)
old["links"] = [l for l in old["links"] if l["to_cell"] != "sketch"]
fo = os.path.join(T, "old.opara")
json.dump(old, open(fo, "w"))
W5 = shell.open_path(fo)
nT5 = next(n for n in W5.project.nodes.values() if n.kind == "truss")
ok(W5.project.status(nT5.id, "sketch") == wp.OK and W5.project.status(nT5.id, "document") == wp.OK, "a project saved before the Sketch cell opens with both cells ok")

print("FAILED: " + "; ".join(FAILS) if FAILS else "Truss Generator in the Workbench: all passed")
sys.exit(1 if FAILS else 0)
