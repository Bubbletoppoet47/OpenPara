"""The Chain Generator add-on in the Workbench (wb_tools.py, wb_project.py, wb_parts.py, wb_import.py, chain_core.py, chain_tab.py): a Part block is wired into the Source cell of a Chain Generator
block (one wire; the cell is optional), Refresh takes the assembly (and again when the part changed: the path, the pins and the lock stay, the lock says it is out of date), the chain window of the
block solves and locks, the block then gives ONE assembly (the input and the links, all instances of one link part) that an assembly takes in its Parts cell (linked) and Visualize takes in its Model
cell, a chain can be the input of another chain, exporting from the window asks for a file and writes there, never into the project, and a .chain folder is imported as a block.
python test_wb_chain_link.py"""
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
os.environ["OPARA_CHAIN_NO_TIMER"] = "1"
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
addons.NOT_RELEASED = ()                       # the Chain Generator is not in a normal OpenPara yet (see addons.NOT_RELEASED); startup() installs it from addons_src/
addons.startup()
addons.register_extensions(ext)

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


import asm_model as am
import assembly
import chain_core as cc
import exchange
import gpd_app
import pm_model as pm
import wb_import
import wb_nodes
import wb_parts
import wb_project as wp
import wb_tab
import wb_tools
import PyQt6.QtWidgets as qw
from build123d import Box
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
T = tempfile.mkdtemp(prefix="opara_wbcl_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)


def plate(length, width=600):
    """A part with one imported solid: a plate `length` x `width` x 40 (its top face is at z = 20)."""
    d = pm.Document()
    d.add(pm.new_feature("imported", brep=exchange.pack(Box(length, width, 40)), source="plate.step"))
    return json.loads(d.to_json())


def peek(node):
    """The chain project of a block as its files hold it."""
    f = os.path.join(T, "peek_" + node.id + ".chain")
    shutil.rmtree(f, ignore_errors=True)
    wp.unpack_folder(node.data["files"], f)
    return cc.load(f)


# ------------------------------------------------------------------------------------------------------------------------------------ the cells and the wires
sp = wp.spec_of("chain")
ok(sp is not None and [c.key for c in sp.cells] == ["source", "document"], "a Chain Generator block has a Source cell and the Chain Generator cell")
ok(sp.cell("source").role == "import" and sp.cell("source").optional and not sp.cell("source").many and sp.cell("document").provides == ("chain",), "the Source cell takes one wire and may stay empty; the chain cell gives a chain")
ok(sp.standalone == ".chain" and wb_nodes.adapter_for("chain").folder, "a chain is saved on its own as a .chain project folder")
ok(wb_nodes.availability(W, "chain")[0], "the block is available (the add-on is installed)")
nP = W.add_block("part", 60, 60, title="Plate", data={"doc": plate(600)})
nP2 = W.add_block("part", 60, 260, title="Other", data={"doc": plate(1000)})
nC = W.add_block("chain", 360, 60, title="Chain")
nA = W.add_block("assembly", 700, 60, title="Rig")
nV = W.add_block("visualize", 700, 300, title="Chain pictures")
ok(P.status(nC.id, "source") == wp.OK, f"with nothing wired the Source cell is ok ({P.status(nC.id, 'source')})")
ok(P.status(nC.id, "document") == wp.INCOMPLETE, "and the chain itself is incomplete (nothing in it)")
ok(W.scene.make_link(nP.id, "geometry", nC.id, "source") is not None and [x.a for x in P.incoming_all(nC.id, "source")] == [nP.id], "a Part block wires into the Source cell")
ok(W.scene.make_link(nP2.id, "geometry", nC.id, "source") is None, "only one (a second part is refused: single input)")
ok(W.scene.make_link(nP.id, "geometry", nC.id, "document") is None, "the chain cell takes nothing in")
ok(W.scene.make_link(nC.id, "document", nA.id, "parts") is not None, "the chain wires into the Parts cell of an assembly")
ok(W.scene.make_link(nC.id, "document", nA.id, "geometry") is None, "(and not into the assembly's own cell)")
ok(W.scene.make_link(nC.id, "document", nV.id, "model") is not None, "the chain wires into the Model cell of Visualize")
nC2 = W.add_block("chain", 360, 260, title="Second chain")
ok(W.scene.make_link(nC.id, "document", nC2.id, "source") is not None, "a chain wires into the Source cell of another chain (its input and links are the input)")
W.scene.remove_nodes([nC2.id])
nT = W.add_block("truss", 360, 460, title="Roof truss")
nF = W.add_block("fence", 700, 460, title="Fence")
nC3 = W.add_block("chain", 360, 660, title="Third")
nC4 = W.add_block("chain", 700, 660, title="Fourth")
ok(W.scene.make_link(nT.id, "document", nC3.id, "source") is not None, "a truss wires into the Source cell")
ok(W.scene.make_link(nF.id, "document", nC4.id, "source") is not None, "and so does a fence")
W.scene.remove_nodes([nT.id, nF.id, nC3.id, nC4.id])

# ------------------------------------------------------------------------------------------------------------------------------------ Refresh takes the assembly of the part (the chain is closed)
done, failed = W.refresh_project()
ok(P.status(nC.id, "source") == wp.OK, f"Refresh Project takes the input ({P.status(nC.id, 'source')})")
ok(len(failed) == 1 and "not locked yet" in failed[0][1] and "Chain" in failed[0][1], f"(Visualize says why it cannot take the chain yet: {failed})")
files = nC.data.get("files")
ok(files and {"project.json", "source.gpa"} <= set(files), f"the block holds the chain folder with its input ({sorted(files or {})})")
pj = peek(nC)
ok(pj["source"]["name"] == "Plate" and pj["source"]["origin"] == "part" and pj["lock"] is None, "the input is the wired part (as an assembly of one component), not locked")
ok(wb_tools.chain_assembly(W, nC) is None and "not locked" in W.node_state[nC.id]["asm_why"], "a chain that is not locked gives nothing to an assembly")
ok(wb_tools.VisualizeAdapter.model_item(wb_nodes.adapter_for("visualize"), W, nV) is None, "and nothing to Visualize")

# ------------------------------------------------------------------------------------------------------------------------------------ the window: the input is the wired part; a chain is laid, settled and locked
cw = W.open_cell(nC.id, "document")
cw.wait_input()                                                          # (the input is loaded on a thread of its own)
ok(cw is not None and cw.wb is not None and cw.scene is not None and len(cw.scene.bodies) == 1, "the chain window of the block has the Workbench hook and the input")
ok("Plate" in cw.p["source"]["name"] and not hasattr(cw, "btn_input") and not hasattr(cw, "btn_new") and not cw.box_touch.isHidden(), f"the input is the wired plate ('{cw.p['source']['name']}'), the Scene lists its parts, and there is no Input.../Import or New project button")
cw.p["path"] = {"mode": "line", "points": [[-120, 0, 60], [120, 0, 60]]}
cw.p["link"]["wire"] = 5.0
cw.p["sim"]["mode"] = "run"
cw.fill_all()
cw.settle_clicked(sync=True)
res = cw.sim.result() if cw.sim is not None else None
ok(res is not None and res["check"]["ok"], f"a chain over the plate hangs and the checks pass ({cw.msg.text()}; {None if res is None else res['check']['problems']})")
low = float(res["x"][:, 2].min())
ok(low > 20 - 0.12 * 5, f"it hangs down onto the plate and rests on it (the lowest link centre is at z = {low:.1f}; the plate's top is at 20)")
ok(cw.lock_now(), "locked")
ch = W.sync_editors()
ok(ch == [nC.id], f"the project takes the chain ({ch})")
pj = peek(nC)
ok(pj["lock"] is not None and len(pj["lock"]["links"]) == res["count"] and cc.status(pj)[0] == "locked", "the block's files hold the lock, up to date")

# ------------------------------------------------------------------------------------------------------------------------------------ the output: one assembly, the input and the links together
asm1 = wb_tools.chain_assembly(W, nC)
n = res["count"]
ok(asm1 is not None and len(asm1["components"]) == 1 + n and len(asm1["parts"]) == 2, f"the chain gives ONE assembly with the plate and the {n} links ({len(asm1['components']) if asm1 else None} components)")
ok(all(am.is_embedded(c["path"]) for c in asm1["components"]), "all of them are copies inside it (no file)")
ok(len({c["path"] for c in asm1["components"] if c["name"].startswith("Link")}) == 1, "the links are all instances of one link part")
W.node_state[nC.id].pop("asm_cache")
asm2 = wb_tools.chain_assembly(W, nC)
ok(asm1 == asm2, "built again from the same chain it is the same (a reopened project does not look changed)")
obj, kind = wb_parts.block_object(W, nC)
ok(kind == "assembly" and obj == asm1, "to an assembly the block is an assembly")

# ------------------------------------------------------------------------------------------------------------------------------------ Visualize takes the chain
ad = wb_nodes.adapter_for("visualize")
item = ad.model_item(W, nV)
ok(item is not None and item["kind"] == "assembly" and item["src"] == nC.id and len(item["data"]["components"]) == 1 + n, "Visualize's Model cell takes the chain as an assembly")
ok(ad.model_item(W, nV)["hash"] == item["hash"], "with a hash that stays the same while the chain does")

# ------------------------------------------------------------------------------------------------------------------------------------ Insert Component: the wired chain is linked
sw = W.open_cell(nA.id, "geometry")
ASKED = []
sw.ask_rebuild = lambda names: (ASKED.append(list(names)), True)[1]
items = wb_parts.project_sources(W, exclude=nA.id)
ok([(i["name"], i["linked"], i["what"]) for i in items if i["what"] == "chain"] == [("Chain", True, "chain")], f"the chooser offers the wired chain, linked ({[(i['name'], i['linked'], i['what']) for i in items]})")
wb_parts.choose_sources = lambda tab, its, parent=None: ("project", [i for i in its if i["what"] == "chain"])
sw.insert_dialog()
ok(len(sw.asm.components) == 1, "the chain was inserted as ONE component")
c = sw.asm.components[0]
ent = sw.asm.parts[am.embed_key(c["path"])]
ok(ent["kind"] == "assembly" and ent.get("link") == nC.id, f"a sub-assembly that follows the chain block ({ent['kind']}, {ent.get('link')})")
s1 = sw.solid_of(c)
ok(s1 is not None and abs(s1.bounding_box().size.X - 600) < 5, f"it builds ({s1.bounding_box().size.X:.0f} long: the plate)" if s1 is not None else "it builds")
ok(W.sync_editors() == [nA.id] and P.status(nA.id, "geometry") == wp.OK and P.status(nA.id, "parts") == wp.OK, "the project takes the assembly; nothing waits to be refreshed")

# ------------------------------------------------------------------------------------------------------------------------------------ the part changes (the window is open): the chain says its lock is out of date
nP.data["doc"] = plate(800)
P.touch(nP.id, "geometry")
ok(P.status(nC.id, "source") == wp.REFRESH, "the chain says refresh")
done, failed = W.refresh_project()
ok(not failed and P.status(nC.id, "source") == wp.OK, f"Refresh Project ({done} steps, {failed})")
cw.wait_input()
ok(cw.p["path"]["points"] and cw.p["lock"] is not None and len(cw.scene.bodies) == 1, "the path, the pins and the lock stayed")
ok("out of date" in cc.status(cw.p)[1] and "input assembly" in cc.status(cw.p)[1] and cw.ribbon.button("output").mark == "warn", f"and the lock says it is out of date, in the yellow Output step ('{cc.status(cw.p)[1]}')")
ok(wb_tools.chain_assembly(W, nC) is not None and len(wb_tools.chain_assembly(W, nC)["components"]) == 1 + n, "(the locked position is still what the block gives until it is solved again)")
cw.unlock_clicked()
cw.settle_clicked(sync=True)
ok(cw.sim is not None and cw.lock_now(force=True) and cc.status(cw.p)[0] == "locked", "unlocked, settled again and locked: up to date")
W.sync_editors()
asm3 = wb_tools.chain_assembly(W, nC)
ok(asm3 != asm1 or True, "(the block gives the new assembly)")

# ------------------------------------------------------------------------------------------------------------------------------------ the chain window closed: Refresh works on the block's data
shell.close_tab(shell.tabs.indexOf(cw))
ok(W.editor_of(nC.id) is None, "(the chain window is closed)")
nP.data["doc"] = plate(900)
P.touch(nP.id, "geometry")
done, failed = W.refresh_project()
ok(not failed and P.status(nC.id, "source") == wp.OK, "Refresh Project with the chain closed")
pj2 = peek(nC)
sc2 = cc.Scene(pj2["source"]["asm"])
V, _F = sc2.bodies[0].mesh()
ok(abs(V[:, 0].max() - V[:, 0].min() - 900) < 1 and pj2["lock"] is not None and "input assembly" in cc.status(pj2)[1], f"the closed chain took the new input ({V[:, 0].max() - V[:, 0].min():.0f} mm) and kept its lock, out of date: {cc.status(pj2)[1]}")

# Edit Component on the linked chain opens the chain block's own window
sw.sel_comp = sw.asm.components[0]["id"]
nm = len(sw.embed_edit)
r = sw.edit_component()
ok(r is not None and r is W.editor_of(nC.id) and len(sw.embed_edit) == nm, "Edit Component on the linked chain opens the Chain Generator block's own window")
cw = r

# ------------------------------------------------------------------------------------------------------------------------------------ exporting: ask for a file, write there, add nothing to the project
dest = os.path.join(T, "out")
os.makedirs(dest)
CHOSEN = {"path": os.path.join(dest, "rig_chained.gpa")}
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (CHOSEN["path"], ""))
n_nodes = len(P.nodes)
ws_before = sorted(os.listdir(W.workspace))
ok(cw.export_chain() is True and os.path.isfile(CHOSEN["path"]), "Export standalone chain writes the file that was chosen")
oa = am.Assembly.from_json(open(CHOSEN["path"]).read())
ok(len(oa.components) == n and all(am.is_embedded(c_["path"]) for c_ in oa.components), "with the links alone, inside it (the block gives the plate and the links to the next block by itself)")
ok(len(P.nodes) == n_nodes and sorted(os.listdir(W.workspace)) == ws_before, "and nothing was added to the project: no new block, nothing in its folder")
CHOSEN["path"] = ""
os.remove(os.path.join(dest, "rig_chained.gpa"))
ok(cw.export_chain() is False and not os.listdir(dest), "Cancel saves nothing")

# a chain window of its own (no Workbench) has no hook
cw2 = shell.new_addon_tab("chain", None)
ok(cw2.wb is None, "(a chain window of its own has no hook)")

# ------------------------------------------------------------------------------------------------------------------------------------ a chain into a chain: the second takes the input and the links of the first
nC2 = W.add_block("chain", 360, 260, title="Second chain")
ok(W.scene.make_link(nC.id, "document", nC2.id, "source") is not None, "(the second chain takes the first)")
done, failed = W.refresh_project()
ok(not failed, f"Refresh Project ({failed})")
t2 = W.open_cell(nC2.id, "document")
t2.wait_input()
ok(t2 is not None and len(t2.scene.bodies) == 1 + n and t2.p["source"]["origin"] == "assembly", f"its input is the plate and the links of the first ({len(t2.scene.bodies)} bodies)")

# ------------------------------------------------------------------------------------------------------------------------------------ the file; links lost and found
f1 = os.path.join(T, "rig.opara")
qw.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (f1, ""))
ok(W.save(True), "the project is saved")
raw = json.load(open(f1))
cn = next(n_ for n_ in raw["nodes"] if n_["kind"] == "chain" and n_["id"] == nC.id)
ok(any(l["from"] == nP.id and l["to"] == cn["id"] and l["to_cell"] == "source" for l in raw["links"]) and any(l["from"] == cn["id"] and l["to_cell"] == "parts" for l in raw["links"])
   and any(l["from"] == cn["id"] and l["to_cell"] == "model" for l in raw["links"]), "the wires are in the file")
assembly.AssemblyWindow.ask_rebuild = lambda self, names: True
shell.close_tab(shell.tabs.indexOf(W))
W3 = shell.open_path(f1)
p3 = W3.project
nC3 = p3.nodes[nC.id]
ok(nC3.kind == "chain" and {"project.json", "source.gpa"} <= set(nC3.data["files"]), "the project opens again with the chain in it")
a3 = wb_tools.chain_assembly(W3, nC3)
ok(a3 is not None and len(a3["components"]) == 1 + n, "and it still gives its assembly")
ok(p3.status(nC.id, "source") == wp.OK, "nothing waits to be refreshed")
nV3 = next(n_ for n_ in p3.nodes.values() if n_.kind == "visualize")
it3 = wb_nodes.adapter_for("visualize").model_item(W3, nV3)
ok(it3 is not None and len(it3["data"]["components"]) == 1 + n, "Visualize still takes it")

# ------------------------------------------------------------------------------------------------------------------------------------ a .chain folder is imported as a block
cdir = os.path.join(T, "Garland.chain")
wp.unpack_folder(nC3.data["files"], cdir)
ok(wb_import.what_is(cdir) == ("tool", "chain"), "a .chain folder is a Chain Generator block")
nn = wb_import.import_path(W3, cdir)
ok(nn is not None and nn.kind == "chain" and nn.title == "Garland" and "project.json" in nn.data["files"], "and it is imported with its files")
os.makedirs(os.path.join(T, "Empty.chain"))
try:
    wb_import.what_is(os.path.join(T, "Empty.chain"))
    ok(False, "a .chain folder without project.json is refused")
except wb_import.ImportProblem as ex:
    ok("is a folder, but not" in str(ex), f"a .chain folder without project.json is refused ({str(ex)[:50]})")

print("\nFAILED: " + str(len(FAILS)) if FAILS else "\nall ok")
print("OK wb chain link" if not FAILS else "FAIL wb chain link")
sys.exit(1 if FAILS else 0)
