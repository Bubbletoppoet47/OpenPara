"""Linked components in the Workbench (wb_parts.py, wb_project.py, assembly.py, asm_links.py): a Part block is wired into the Parts cell of an Assembly block; Insert Component then offers
the wired parts first and inserts them LINKED (they follow the part), the other parts of the project as plain copies; a changed part makes the Parts cell say refresh; coming back to the
assembly asks "Rebuild?", the Rebuild button and Refresh Project renew without asking; Edit Component on a linked component opens the part itself; a lost link keeps the last copy and
says so; the links survive saving and reading the project and a file saved on its own has none.   python test_wb_asm_link.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import json
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
shutil.copytree(os.path.join(HERE, "dev_addons", "workbench"), os.path.join(DEV, "workbench"), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

from PyQt6.QtWidgets import QApplication, QMessageBox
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
import pm_app
import pm_model as pm
import sk_tools as sk
import wb_nodes
import wb_parts
import wb_project as wp
import wb_tab
import PyQt6.QtWidgets as qw
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
T = tempfile.mkdtemp(prefix="opara_wbl_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)


def box_json(rect, depth):
    d = pm.Document()
    d.params = {"H": str(depth)}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    sk.add_rect_corner(m, rect[0], rect[1])
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    return json.loads(d.to_json())


def height(w, c):
    return w.solid_of(c).bounding_box().size.Z


def entry_of(win_or_obj, comp):
    parts = win_or_obj.asm.parts if hasattr(win_or_obj, "asm") else win_or_obj["parts"]
    return parts[am.embed_key(comp["path"])]


def comp(w, prefix):
    return next(c for c in w.asm.components if c["name"].startswith(prefix))


def tree_texts(w):
    out = []
    root = w.tree.topLevelItem(0)
    for i in range(root.childCount()):
        ch = root.child(i)
        if ch.text(0).startswith("Components"):
            out = [ch.child(j).text(0) for j in range(ch.childCount())]
    return out


# ------------------------------------------------------------------------------------------------------------------------------------ the wire
nP = W.add_block("part", 60, 60, title="Plate", data={"doc": box_json(((0, 0), (60, 40)), 10)})
nQ = W.add_block("part", 60, 260, title="Spare", data={"doc": box_json(((0, 0), (30, 30)), 5)})
nS = W.add_block("assembly", 360, 60, title="Frame")
nS2 = W.add_block("assembly", 660, 60, title="Machine")
sp = wp.spec_of("assembly")
ok([c.key for c in sp.cells] == ["table", "parts", "geometry"] and sp.cell("parts").role == "import" and sp.cell("parts").many and sp.cell("parts").optional, "an Assembly block has a Parts cell that takes many wires (and may stay empty), under its Sheets table cell")
ok(P.status(nS.id, "parts") == wp.OK, f"with nothing wired the Parts cell is ok ({P.status(nS.id, 'parts')})")
k1 = W.scene.make_link(nP.id, "geometry", nS.id, "parts")
ok(k1 is not None and [k.a for k in P.incoming_all(nS.id, "parts")] == [nP.id], "a Part block wires into the Parts cell of an assembly")
ok(W.scene.make_link(nP.id, "geometry", nS.id, "parts") is None and len(P.incoming_all(nS.id, "parts")) == 1, "the same part cannot be wired in twice")
ok(P.status(nS.id, "parts") == wp.OK, f"wiring a part in only offers it: nothing to refresh ({P.status(nS.id, 'parts')})")
ok(W.scene.make_link(nS.id, "geometry", nS2.id, "parts") is not None, "an assembly wires into another (a sub-assembly)")
ok(W.scene.make_link(nS2.id, "geometry", nS.id, "parts") is None, "but not round again (a loop)")
ok(W.scene.make_link(nP.id, "geometry", nS.id, "geometry") is None, "the Assembly's own geometry cell takes no wire")

# dropping an Assembly block from the toolbox onto a part's geometry cell wires it into the Parts cell
nS5 = W.add_block("assembly", 360, 400, title="Dropped", link_from=(nQ.id, "geometry", ("geometry",)))
ks = P.incoming_all(nS5.id, "parts")
ok(len(ks) == 1 and ks[0].a == nQ.id, "a new Assembly block that is made from a part's cell is wired into its Parts cell")
W.scene.remove_nodes([nS5.id])

# the chooser: the wired part first, marked linked
items = wb_parts.project_sources(W, exclude=nS.id)
ok([(i["name"], i["linked"]) for i in items if i["kind"] == "part"] == [("Plate", True), ("Spare", False)], f"the project's parts: the wired one first and linked ({[(i['name'], i['linked']) for i in items]})")

# ------------------------------------------------------------------------------------------------------------------------------------ inserting
sw = W.open_cell(nS.id, "geometry")
ok(isinstance(sw, assembly.AssemblyWindow) and isinstance(sw.link_hook, wb_parts.LinkHook), "the assembly window in the workbench has the link hook")
ok(W.sync_editors() == [], "opening it is not a change")
ASKED = []
ANSWER = {"yes": True}
sw.ask_rebuild = lambda names: (ASKED.append(list(names)), ANSWER["yes"])[1]
GOT = {}


def pick(tab, its, parent=None):
    GOT["items"] = its
    return "project", [i for i in its if i["name"] in ("Plate", "Spare")]


wb_parts.choose_sources = pick
sw.insert_dialog()
ok(len(sw.asm.components) == 2 and len(sw.asm.parts) == 2, "both parts were inserted")
cp = next(c for c in sw.asm.components if c["name"].startswith("Plate"))
cq = next(c for c in sw.asm.components if c["name"].startswith("Spare"))
ok(entry_of(sw, cp).get("link") == nP.id, f"the wired part is inserted LINKED (the entry follows block {entry_of(sw, cp).get('link')})")
ok("link" not in entry_of(sw, cq), "the other part of the project is a plain copy")
ok(abs(height(sw, cp) - 10) < 1e-6 and abs(height(sw, cq) - 5) < 1e-6, "both build")
ch = W.sync_editors()
ok(ch == [nS.id] and P.status(nS.id, "geometry") == wp.OK, "the project takes the assembly, which is ready")
ok(P.status(nS.id, "parts") == wp.OK, f"and nothing is waiting to be refreshed ({P.status(nS.id, 'parts')})")
ok(al.linked(nS.data["asm"]["parts"]) == {am.embed_key(cp["path"]): nP.id}, "the assembly block's data holds the link")
sw.refresh_tree()
tt = tree_texts(sw)
ok(any("Plate" in t and t.endswith("(linked)") for t in tt) and not any("Spare" in t and "linked" in t for t in tt), f"the tree says (linked) on the part that follows ({tt})")

# ------------------------------------------------------------------------------------------------------------------------------------ the part changes
pe = W.open_cell(nP.id, "geometry")
ok(isinstance(pe, pm_app.MainWindow), "(the part's editor)")
ok(W.sync_editors() == [], "opening the part is not a change")
pe.doc.params["H"] = "25"
pe.update_all()
ok(W.sync_editors() == [nP.id], "the edit is read back into the project")
ok(P.status(nS.id, "parts") == wp.REFRESH, f"at once the Parts cell of the assembly says refresh ({P.status(nS.id, 'parts')})")
ok(abs(height(sw, cp) - 10) < 1e-6, "while the assembly still has the old copy")
sw.refresh_tree()
ok(any("Plate" in t and "(linked, part changed)" in t for t in tree_texts(sw)), "and the tree says the part changed")

# coming back to the assembly asks (the question names the part); Not now leaves it; the same change is not asked twice
ANSWER["yes"] = False
sw.refresh_parts()
ok(ASKED == [["Plate"]], f"coming back to the assembly asks 'Rebuild?' naming the part ({ASKED})")
ok(abs(height(sw, cp) - 10) < 1e-6 and P.status(nS.id, "parts") == wp.REFRESH, "Not now leaves the assembly as it was, and the cell still says refresh")
sw.refresh_parts()
ok(len(ASKED) == 1, "the same change is not asked about again")

# a new change after Not now is asked about again; Yes renews, as one undo step; the plain copy is not touched
pe.doc.params["H"] = "28"
pe.update_all()
W.sync_editors()
ANSWER["yes"] = True
n_undo = len(sw.undo)
sw.refresh_parts()
ok(len(ASKED) == 2 and ASKED[-1] == ["Plate"], "a different change after Not now is asked about")
ok(abs(height(sw, comp(sw, "Plate")) - 28) < 1e-6, "answering Rebuild renews the linked copy (height 28)")
ok(abs(height(sw, comp(sw, "Spare")) - 5) < 1e-6, "and not the plain copy")
ok(len(sw.undo) == n_undo + 1, "as ONE undo step")
ok(P.status(nS.id, "parts") == wp.OK, f"the Parts cell is up to date ({P.status(nS.id, 'parts')})")
W.sync_editors()
ok(nS.data["asm"]["parts"][am.embed_key(comp(sw, "Plate")["path"])]["doc"]["params"]["H"] == "28", "the assembly block holds the new copy")
ok(P.status(nS.id, "geometry") == wp.OK, "and is ready")
sw.do_undo()
ok(abs(height(sw, comp(sw, "Plate")) - 10) < 1e-6, "one Undo brings the old version back (height 10)")
ok(al.linked(sw.asm.parts) != {}, "and the component is still linked")

# the Rebuild button (the program's Rebuild) renews without asking
ANSWER["yes"] = False
shell.tabs.setCurrentWidget(sw)                          # (coming back from the part's tab asks, and the answer is Not now)
ok(ASKED[-1:] == [["Plate"]] and abs(height(sw, comp(sw, "Plate")) - 10) < 1e-6, "(coming back to the assembly tab asked, and Not now left it at height 10)")
ASKED.clear()
n_undo = len(sw.undo)
shell.rebuild()
ok(ASKED == [] and abs(height(sw, comp(sw, "Plate")) - 28) < 1e-6, "Rebuild renews the linked copy without asking, even after Not now (height 28)")
ANSWER["yes"] = True
ok(len(sw.undo) == n_undo + 1, "as one undo step")

# Edit Component on a linked component opens the part's own editor
n_embed = len(sw.embed_edit)
sw.sel_comp = comp(sw, "Plate")["id"]
tabs_before = shell.tabs.count()
r = sw.edit_component()
ok(r is pe and len(sw.embed_edit) == n_embed and shell.tabs.count() == tabs_before, "Edit Component on a linked component shows the part block's own editor (no copy is made)")
sw.sel_comp = comp(sw, "Spare")["id"]
r2 = sw.edit_component()
ok(r2 is not None and r2 is not pe and len(sw.embed_edit) == n_embed + 1, "on the plain copy it edits the copy, as before")

# ------------------------------------------------------------------------------------------------------------------------------------ Refresh Project with the assembly closed
pe.doc.params["H"] = "30"
pe.update_all()
W.sync_editors()
ok(P.status(nS.id, "parts") == wp.REFRESH, "(the part changed again: height 30)")
ok(shell.close_tab(shell.tabs.indexOf(sw)), "(the assembly tab is closed)")
ok(W.editor_of(nS.id) is None, "(no editor for the assembly)")
g0 = P.cell(nS.id, "geometry")["stamp"]
W.refresh_project()
ok(P.status(nS.id, "parts") == wp.OK, "Refresh Project brings the Parts cell up to date")
ok(nS.data["asm"]["parts"][am.embed_key(cp["path"])]["doc"]["params"]["H"] == "30", "in the assembly's data, with no window open")
ok(P.cell(nS.id, "geometry")["stamp"] == g0 + 1, "and the geometry the other blocks use has changed too")
ok("link" not in next(v for k, v in nS.data["asm"]["parts"].items() if v["name"] == "Spare"), "the plain copy still has no link")

# opening a stale assembly asks (the part changed while the assembly was closed)
pe.doc.params["H"] = "35"
pe.update_all()
W.sync_editors()
ASKED2 = []
assembly.AssemblyWindow.ask_rebuild = lambda self, names: (ASKED2.append(list(names)), False)[1]
sw = W.open_cell(nS.id, "geometry")
ok(ASKED2 == [["Plate"]], f"opening the assembly with a changed part asks once ({ASKED2})")
ok(abs(height(sw, comp(sw, "Plate")) - 30) < 1e-6, "and Not now opens it as it was (height 30)")
ok(W.sync_editors() == [], "opening it was not a change")
sw.refresh_parts()
ok(len(ASKED2) == 1, "coming back to the same tab does not ask about the same change again")
sw.refresh_parts(manual=True)
ok(abs(height(sw, comp(sw, "Plate")) - 35) < 1e-6, "Rebuild renews it (height 35)")
W.sync_editors()
ok(P.status(nS.id, "parts") == wp.OK, "up to date")

# ------------------------------------------------------------------------------------------------------------------------------------ the file
f1 = os.path.join(T, "linked.opara")
qw.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (f1, ""))
ok(W.save(True), "the project is saved")
raw = json.load(open(f1))
asm_node = next(n for n in raw["nodes"] if n["kind"] == "assembly" and n["title"] == "Frame")
ok(list(al.linked(asm_node["data"]["asm"]["parts"]).values()) == [nP.id], "the links are in the file")
ok(any(l["from"] == nP.id and l["to"] == nS.id and l["to_cell"] == "parts" for l in raw["links"]), "and the wire")

# an export has no links (they point into this project)
out = os.path.join(T, "out")
os.makedirs(out)
ap = W.export_node(nS.id, out)
ok(ap and os.path.isfile(ap) and al.linked(json.load(open(ap))["parts"]) == {}, "an assembly saved on its own has no links")
ok(al.linked(nS.data["asm"]["parts"]) != {}, "and the project's own copy still has them")
wa = assembly.AssemblyWindow(ap, shell=None)
ok(len(wa.asm.components) == 2 and wa.solid_of(wa.asm.components[0]) is not None, "which opens in the ordinary assembly window")

# reopened from the file (a window that asks 'for real' would wait for a click: every window answers Rebuild here)
assembly.AssemblyWindow.ask_rebuild = lambda self, names: True
shell.close_tab(shell.tabs.indexOf(W))
W3 = shell.open_path(f1)
p3 = W3.project
nS3 = next(n for n in p3.nodes.values() if n.kind == "assembly" and n.title == "Frame")
nP3 = next(n for n in p3.nodes.values() if n.kind == "part" and n.title == "Plate")
ok(isinstance(W3, wb_tab.WorkbenchTab) and [k.a for k in p3.incoming_all(nS3.id, "parts")] == [nP3.id], "the project opens with the wire")
ok(p3.status(nS3.id, "parts") == wp.OK and p3.status(nS3.id, "geometry") == wp.OK, "the cells are ok without opening anything")
sw3 = W3.open_cell(nS3.id, "geometry")
ok(al.linked(sw3.asm.parts) == {k: nP3.id for k in al.linked(sw3.asm.parts)} and al.linked(sw3.asm.parts), "the opened assembly is still linked to the part (the same block id)")
ok(W3.sync_editors() == [], "and reading it is not a change")
pe3 = W3.open_cell(nP3.id, "geometry")
pe3.doc.params["H"] = "50"
pe3.update_all()
ok(W3.sync_editors() == [nP3.id] and p3.status(nS3.id, "parts") == wp.REFRESH, "a part change after reopening is noticed in the same way")
sw3.ask_rebuild = lambda names: True
sw3.refresh_parts()
ok(abs(height(sw3, comp(sw3, "Plate")) - 50) < 1e-6, "and rebuilt")

# ------------------------------------------------------------------------------------------------------------------------------------ the link is lost, and comes back
W3.sync_editors()
lk = p3.incoming_all(nS3.id, "parts")[0]
W3.scene.remove_link(lk)
sw3.refresh_tree()
ok(any("Plate" in t and "(link lost)" in t for t in tree_texts(sw3)), f"unwired: the tree says (link lost) ({tree_texts(sw3)})")
ASK3 = []
sw3.ask_rebuild = lambda names: (ASK3.append(names), True)[1]
pe3.doc.params["H"] = "60"
pe3.update_all()
W3.sync_editors()
sw3.refresh_parts()
ok(ASK3 == [] and abs(height(sw3, comp(sw3, "Plate")) - 50) < 1e-6, "a lost link asks nothing and keeps the last copy (height 50)")
sw3.sel_comp = comp(sw3, "Plate")["id"]
nemb = len(sw3.embed_edit)
sw3.edit_component()
ok(len(sw3.embed_edit) == nemb + 1, "Edit Component then edits the copy")
W3.scene.make_link(nP3.id, "geometry", nS3.id, "parts")
sw3.refresh_tree()
ok(any("Plate" in t and "(linked, part changed)" in t for t in tree_texts(sw3)), "wired in again: it follows the part again (and the part has changed)")
nt = shell.tabs.count()
sw3.refresh_parts(manual=True)
ok(abs(height(sw3, comp(sw3, "Plate")) - 60) < 1e-6, "and Rebuild brings it up to date (height 60)")
ok(shell.tabs.count() == nt - 1 and not sw3.embed_edit, "the copy that was open for editing is replaced (its tab is closed)")

# a deleted part block is a lost link too
W3.scene.clearSelection()
sel = [it for it in W3.scene.items() if hasattr(it, "nid") and it.nid == nP3.id]
sel[0].setSelected(True)
ok(W3.delete_selected() == 1 and nP3.id not in p3.nodes, "(the part block is deleted)")
sw3.refresh_tree()
ok(any("Plate" in t and "(link lost)" in t for t in tree_texts(sw3)) and abs(height(sw3, comp(sw3, "Plate")) - 60) < 1e-6, "its component keeps the last copy and says (link lost)")

# ------------------------------------------------------------------------------------------------------------------------------------ files dragged in, and old projects
pf = os.path.join(T, "bracket.gpd")
open(pf, "w").write(json.dumps(box_json(((0, 0), (20, 20)), 8)))
nb = W3.on_files_dropped([pf], type("Pt", (), {"x": lambda s: 100.0, "y": lambda s: 500.0})())
ok(len(nb) == 1 and nb[0].kind == "part" and nb[0].title.lower().startswith("bracket"), "a file dragged into the Workbench is a Part block")
ok(W3.scene.make_link(nb[0].id, "geometry", nS3.id, "parts") is not None, "which can be wired into the assembly")
its = wb_parts.project_sources(W3, exclude=nS3.id)
ok([i["linked"] for i in its if i["name"].lower().startswith("bracket")] == [True], "and is offered as a linked part")
wb_parts.choose_sources = lambda tab, items, parent=None: ("project", [i for i in items if i["name"].lower().startswith("bracket")])
sw3.insert_dialog()
bk = next(c for c in sw3.asm.components if c["name"].lower().startswith("bracket"))
ok(entry_of(sw3, bk).get("link") == nb[0].id, "inserted linked: a browsed file that was dragged in and wired is a live part")

# a project file from before the Parts cell existed loads, with the cell ok
old = json.load(open(f1))
for n in old["nodes"]:
    if n["kind"] == "assembly":
        n["cells"].pop("parts", None)
        n["data"]["asm"]["parts"] = {k: {kk: vv for kk, vv in v.items() if kk != "link"} for k, v in (n["data"]["asm"].get("parts") or {}).items()}
old["links"] = []
f_old = os.path.join(T, "old.opara")
json.dump(old, open(f_old, "w"))
W5 = shell.open_path(f_old)
n5 = next(n for n in W5.project.nodes.values() if n.kind == "assembly" and n.title == "Frame")
ok(W5.project.status(n5.id, "parts") == wp.OK and W5.project.status(n5.id, "geometry") == wp.OK, "a project saved before the Parts cell opens with the cell ok")
sw5 = W5.open_cell(n5.id, "geometry")
ok(al.linked(sw5.asm.parts) == {} and len(sw5.asm.components) == 2 and W5.sync_editors() == [], "its components are plain copies, as they were")

print("FAILED: " + "; ".join(FAILS) if FAILS else "Workbench linked components: all passed")
sys.exit(1 if FAILS else 0)
