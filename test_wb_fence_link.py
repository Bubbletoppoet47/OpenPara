"""The Fencing Generator add-on in the Workbench (wb_tools.py, wb_project.py, wb_parts.py, wb_import.py, fence_core.py, fence_tab.py): a Part block is wired into the Source cell of a Fencing Generator block
(one wire; the cell is optional, the window can still open a file), Refresh takes the assembly (and again when the part changed: the panels and picks stay), the fence is wired into an
assembly's Parts cell and inserted as a LINKED sub-assembly that follows the fence, a fence can be the input of another fence, and exporting from the window asks for a file and writes
there, never into the project.
python test_wb_fence_link.py"""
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


import asm_model as am
import assembly
import exchange
import fence_core as fc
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
T = tempfile.mkdtemp(prefix="opara_wbfl_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)


def plate(length, width=1200):
    """A part with one imported solid: a plate `length` x `width` x 40 (its top face is at z = 20)."""
    d = pm.Document()
    d.add(pm.new_feature("imported", brep=exchange.pack(Box(length, width, 40)), source="plate.step"))
    return json.loads(d.to_json())


def panel_area(node):
    """The area of the first panel of a Fencing Generator block as its files hold it."""
    f = os.path.join(T, "peek_" + node.id + ".fence")
    shutil.rmtree(f, ignore_errors=True)
    wp.unpack_folder(node.data["files"], f)
    pj = fc.load(f)
    sc = fc.Scene(pj["source"]["asm"])
    return fc.build_panel(sc, pj["panels"][0])["mesh"]["stats"]["area"], pj


# ------------------------------------------------------------------------------------------------------------------------------------ the cells and the wires
sp = wp.spec_of("fence")
ok(sp is not None and [c.key for c in sp.cells] == ["source", "document"], "a Fencing Generator block has a Source cell and the Fencing Generator cell")
ok(sp.cell("source").role == "import" and sp.cell("source").optional and not sp.cell("source").many and sp.cell("document").provides == ("fence",), "the Source cell takes one wire and may stay empty; the Fencing Generator cell gives one thing")
ok(sp.standalone == ".fence" and wb_nodes.adapter_for("fence").folder, "a fence is saved on its own as a .fence project folder")
ok(wb_nodes.availability(W, "fence")[0], "the block is available (the add-on is installed)")
nP = W.add_block("part", 60, 60, title="Plate", data={"doc": plate(2400)})
nP2 = W.add_block("part", 60, 260, title="Other", data={"doc": plate(1000)})
nF = W.add_block("fence", 360, 60, title="Hall fence")
nA = W.add_block("assembly", 700, 60, title="Hall")
ok(P.status(nF.id, "source") == wp.OK, f"with nothing wired the Source cell is ok ({P.status(nF.id, 'source')})")
ok(P.status(nF.id, "document") == wp.INCOMPLETE, "and the fence itself is incomplete (nothing in it)")
ok(W.scene.make_link(nP.id, "geometry", nF.id, "source") is not None and [x.a for x in P.incoming_all(nF.id, "source")] == [nP.id], "a Part block wires into the Source cell")
ok(W.scene.make_link(nP2.id, "geometry", nF.id, "source") is None, "only one (a second part is refused: single input)")
ok(W.scene.make_link(nP.id, "geometry", nF.id, "document") is None, "the fence cell takes nothing in")
ok(P.status(nF.id, "source") == wp.REFRESH, f"a wired part says refresh ({P.status(nF.id, 'source')})")
ok(W.scene.make_link(nF.id, "document", nA.id, "parts") is not None, "the fence wires into the Parts cell of an assembly")
ok(W.scene.make_link(nF.id, "document", nA.id, "geometry") is None, "(and not into the assembly's own cell)")
nF2 = W.add_block("fence", 360, 260, title="Second fence")
ok(W.scene.make_link(nF.id, "document", nF2.id, "source") is not None, "a fence wires into the Source cell of another fence (its frame and fence are the input)")
W.scene.remove_nodes([nF2.id])
nT = W.add_block("truss", 360, 460, title="Roof truss")
nA2 = W.add_block("assembly", 60, 460, title="Other hall")
ok(W.scene.make_link(nA2.id, "geometry", nF.id, "source") is None, "(the one input of the first fence is taken)")
nF3 = W.add_block("fence", 700, 460, title="Third")
ok(W.scene.make_link(nT.id, "document", nF3.id, "source") is not None and W.scene.make_link(nA2.id, "geometry", nF3.id, "source") is None, "a truss wires into the Source cell too, and still only one")
W.scene.remove_nodes([nF3.id, nT.id, nA2.id])

# ------------------------------------------------------------------------------------------------------------------------------------ Refresh takes the assembly of the part (the fence is closed)
done, failed = W.refresh_project()
ok(not failed and P.status(nF.id, "source") == wp.OK, f"Refresh Project takes the input ({P.status(nF.id, 'source')}, {failed})")
files = nF.data.get("files")
ok(files and {"project.json", "source.gpa"} <= set(files), f"the block holds the fence folder with its input ({sorted(files or {})})")
fp = os.path.join(T, "peek.fence")
wp.unpack_folder(files, fp)
pj = fc.load(fp)
ok(pj["source"]["name"] == "Plate" and pj["source"]["origin"] == "part" and not pj["panels"], "the input is the wired part (as an assembly of one component), no panel yet")
ok(wb_tools.fence_assembly(W, nF) is None and "no panel" in W.node_state[nF.id]["asm_why"], "a fence with no panel gives nothing to an assembly")

# ------------------------------------------------------------------------------------------------------------------------------------ the window: the input is the wired part; a panel is made
fw = W.open_cell(nF.id, "document")
ok(fw is not None and fw.wb is not None and fw.scene is not None and len(fw.scene.bodies) == 1, "the fence window of the block has the Workbench hook and the input")
ok([b.name for b in fw.scene.bodies] == ["Plate"] and fw.outer.currentWidget() is fw.split and not hasattr(fw, "lbl_input"), f"the input is the wired plate, and the window shows it (no Input line, no Input button): {[b.name for b in fw.scene.bodies]}")
ok([fw.lst.item(i).text() for i in range(fw.lst.count())] == ["Panel 1"], "the first panel is made as soon as the input is in")
pn = fw.panel()
fw.pick_at((0, 0, 20))
fw.plane_ok()
fw.pick_at((0, 0, 20))
pn["params"]["pattern"] = "welded"
pn["params"]["mesh"] = "100"
fw.changed(structural=True)
ok(not fc.waiting(pn) and pn["id"] not in fw.errors and abs(fw.built[pn["id"]]["mesh"]["stats"]["area"] - 2400 * 1200) < 1e-3, f"a panel over the top face of the plate: {fw.errors.get(pn['id'])}")
ch = W.sync_editors()
ok(ch == [nF.id], f"the project takes the fence ({ch})")
ok(P.status(nA.id, "parts") in (wp.REFRESH, wp.OK), "(the assembly's Parts cell is looking at it)")

# ------------------------------------------------------------------------------------------------------------------------------------ the output: one assembly, the frame and the fence together
asm1 = wb_tools.fence_assembly(W, nF)
n_wires = fw.built[pn["id"]]["mesh"]["stats"]["pieces"]
ok(asm1 is not None and len(asm1["components"]) == 2 and len(asm1["parts"]) == 2, f"the fence gives ONE assembly with the plate and the panel ({[c['name'] for c in (asm1 or {}).get('components', [])]})")
ok(all(am.is_embedded(c["path"]) for c in asm1["components"]), "both are copies inside it (no file)")
wb_tools.fence_assembly(W, nF)
W.node_state[nF.id].pop("asm_cache")
asm2 = wb_tools.fence_assembly(W, nF)
ok(asm1 == asm2, "built again from the same fence it is the same (a reopened project does not look changed)")
obj, kind = wb_parts.block_object(W, nF)
ok(kind == "assembly" and obj == asm1, "to an assembly the block is an assembly")

# ------------------------------------------------------------------------------------------------------------------------------------ Insert Component: the wired fence is linked
sw = W.open_cell(nA.id, "geometry")
ASKED = []
sw.ask_rebuild = lambda names: (ASKED.append(list(names)), True)[1]
items = wb_parts.project_sources(W, exclude=nA.id)
ok([(i["name"], i["linked"], i["what"]) for i in items if i["what"] == "fence"] == [("Hall fence", True, "fence")], f"the chooser offers the wired fence, linked ({[(i['name'], i['linked'], i['what']) for i in items]})")
wb_parts.choose_sources = lambda tab, its, parent=None: ("project", [i for i in its if i["what"] == "fence"])
sw.insert_dialog()
ok(len(sw.asm.components) == 1, "the fence was inserted as ONE component")
c = sw.asm.components[0]
ent = sw.asm.parts[am.embed_key(c["path"])]
ok(ent["kind"] == "assembly" and ent.get("link") == nF.id, f"a sub-assembly that follows the fence block ({ent['kind']}, {ent.get('link')})")
s1 = sw.solid_of(c)
ok(s1 is not None and abs(s1.bounding_box().size.X - 2400) < 5, f"it builds ({s1.bounding_box().size.X:.0f} long)" if s1 is not None else "it builds")
ok(W.sync_editors() == [nA.id] and P.status(nA.id, "geometry") == wp.OK and P.status(nA.id, "parts") == wp.OK, "the project takes the assembly; nothing waits to be refreshed")

# ------------------------------------------------------------------------------------------------------------------------------------ the part changes (the window is open): the fence and the assembly follow
nP.data["doc"] = plate(3000)
P.touch(nP.id, "geometry")
ok(P.status(nF.id, "source") == wp.REFRESH, "the fence says refresh")
done, failed = W.refresh_project()
ok(not failed and P.status(nF.id, "source") == wp.OK and P.status(nA.id, "parts") == wp.OK, f"Refresh Project ({done} steps, {failed})")
ok(len(fw.p["panels"]) == 1 and fw.p["panels"][0]["pick"]["plane"] and not fc.waiting(fw.p["panels"][0]), "the panel and its picks stayed")
ok(abs(fw.built[pn["id"]]["mesh"]["stats"]["area"] - 3000 * 1200) < 1e-3, f"the panel follows the plate ({fw.built[pn['id']]['mesh']['stats']['area']:.0f} mm2)")
ok(abs(sw.solid_of(sw.asm.components[0]).bounding_box().size.X - 3000) < 5, "and the fence in the assembly follows")

# ------------------------------------------------------------------------------------------------------------------------------------ the fence window closed: Refresh works on the block's data
shell.close_tab(shell.tabs.indexOf(fw))
ok(W.editor_of(nF.id) is None, "(the fence window is closed)")
nP.data["doc"] = plate(3400)
P.touch(nP.id, "geometry")
done, failed = W.refresh_project()
ok(not failed and P.status(nF.id, "source") == wp.OK and P.status(nA.id, "parts") == wp.OK, "Refresh Project with the fence closed")
area, pj2 = panel_area(nF)
ok(abs(area - 3400 * 1200) < 1e-3 and len(pj2["panels"]) == 1, f"the closed fence took the new input and kept its panel ({area:.0f} mm2)")
ok(abs(sw.solid_of(sw.asm.components[0]).bounding_box().size.X - 3400) < 5, "and the assembly follows")

# Edit Component on the linked fence opens the fence block's own window
sw.sel_comp = sw.asm.components[0]["id"]
nm = len(sw.embed_edit)
r = sw.edit_component()
ok(r is not None and r is W.editor_of(nF.id) and len(sw.embed_edit) == nm, "Edit Component on the linked fence opens the Fencing Generator block's own window")
fw = r

# ------------------------------------------------------------------------------------------------------------------------------------ no Save assembly in the window: the output is the block's (the input and the panels)
n_nodes = len(P.nodes)
ws_before = sorted(os.listdir(W.workspace))
ok(not hasattr(fw, "save_assembly") and not hasattr(fw, "import_linked") and not hasattr(fw, "btn_save"), "the window has no Save assembly, Input or Import button")
oa = am.Assembly.from_json(json.dumps(wb_tools.fence_assembly(W, nF)))
ok(len(oa.components) == 2 and all(am.is_embedded(c_["path"]) for c_ in oa.components), "what the block gives is the plate and the panel, inside one assembly")
ok(len(P.nodes) == n_nodes and sorted(os.listdir(W.workspace)) == ws_before, "and nothing was added to the project: no new block, nothing in its folder")

# a fence window of its own (no Workbench) has no hook
fw2 = shell.new_addon_tab("fence", None)
ok(fw2.wb is None, "(a fence window of its own has no hook)")

# ------------------------------------------------------------------------------------------------------------------------------------ a fence into a fence: the second takes the frame and the fence of the first
nF2 = W.add_block("fence", 360, 260, title="Second fence")
ok(W.scene.make_link(nF.id, "document", nF2.id, "source") is not None, "(the second fence takes the first)")
done, failed = W.refresh_project()
ok(not failed, f"Refresh Project ({failed})")
t2 = W.open_cell(nF2.id, "document")
ok(t2 is not None and len(t2.scene.bodies) == 2 and t2.p["source"]["origin"] == "assembly", f"its input is the plate and the panel of the first ({[b.name for b in t2.scene.bodies]})")

# ------------------------------------------------------------------------------------------------------------------------------------ the file; links lost and found
f1 = os.path.join(T, "hall.opara")
qw.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (f1, ""))
ok(W.save(True), "the project is saved")
raw = json.load(open(f1))
fn = next(n for n in raw["nodes"] if n["kind"] == "fence" and n["id"] == nF.id)
ok(any(l["from"] == nP.id and l["to"] == fn["id"] and l["to_cell"] == "source" for l in raw["links"]) and any(l["from"] == fn["id"] and l["to_cell"] == "parts" for l in raw["links"]), "the wires are in the file")
assembly.AssemblyWindow.ask_rebuild = lambda self, names: True
shell.close_tab(shell.tabs.indexOf(W))
W3 = shell.open_path(f1)
p3 = W3.project
nF3 = p3.nodes[nF.id]
ok(nF3.kind == "fence" and {"project.json", "source.gpa"} <= set(nF3.data["files"]), "the project opens again with the fence in it")
ok(wb_tools.fence_assembly(W3, nF3) is not None and len(wb_tools.fence_assembly(W3, nF3)["components"]) == 2, "and it still gives its assembly")
ok(p3.status(nF.id, "source") == wp.OK and p3.status(next(n.id for n in p3.nodes.values() if n.kind == "assembly"), "parts") == wp.OK, "nothing waits to be refreshed")

# ------------------------------------------------------------------------------------------------------------------------------------ a .fence folder is imported as a block
fdir = os.path.join(T, "Garden.fence")
wp.unpack_folder(nF3.data["files"], fdir)
ok(wb_import.what_is(fdir) == ("tool", "fence"), "a .fence folder is a Fencing Generator block")
nn = wb_import.import_path(W3, fdir)
ok(nn is not None and nn.kind == "fence" and nn.title == "Garden" and "project.json" in nn.data["files"], "and it is imported with its files")
os.makedirs(os.path.join(T, "Empty.fence"))
try:
    wb_import.what_is(os.path.join(T, "Empty.fence"))
    ok(False, "a .fence folder without project.json is refused")
except wb_import.ImportProblem as ex:
    ok("is a folder, but not" in str(ex), f"a .fence folder without project.json is refused ({str(ex)[:50]})")

print("\nFAILED: " + str(len(FAILS)) if FAILS else "\nall ok")
print("OK wb fence link" if not FAILS else "FAIL wb fence link")
sys.exit(1 if FAILS else 0)
