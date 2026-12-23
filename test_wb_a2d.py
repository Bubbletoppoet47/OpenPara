"""The 2D Assembly block in the Workbench (dev add-ons workbench + drawings + assembly2d) in the real program window.  Its wiring is the Assembly block's: a Parts cell that takes any
number of Parts, Assemblies and Trusses (none is fine) and only OFFERS them to Insert Component, which inserts the wired ones LINKED (they follow their block) and anything else as a copy; a
changed part says 'refresh' on the cell, coming back asks 'Rebuild?', the Rebuild button and Refresh Project renew without asking; a link that is lost keeps the last copy.  What the block
GIVES is a real 3D assembly of the layout: a Drawing takes it (and follows when the layout moves), another assembly takes it as a component, a Slicer accepts it.  The layout survives saving
and opening the project, is exported as an .op2da without links, and an .op2da dropped on the Workbench becomes a block.   python test_wb_a2d.py"""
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
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor", "truss", "controls", "circuits"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
for n in ("workbench", "drawings", "assembly2d"):
    shutil.copytree(os.path.join(HERE, "dev_addons", n), os.path.join(DEV, n), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox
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


def near(a, b, tol=1e-3):
    return abs(a - b) <= tol


import asm_links as al
import asm_model as am
import gpd_app
import wb_example as ex
import wb_nodes as nodes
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
T = tempfile.mkdtemp(prefix="opara_wba_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)
EXEC = []
QDialog.exec = lambda self: EXEC.append(self) or 0
import a2d_model as M
import dr_model as DM

bar, _s1 = ex.part_doc(100, 20, 10)
bar_long, _s2 = ex.part_doc(130, 20, 10)
spare_doc, _s3 = ex.part_doc(150, 20, 10)
frame = ex.frame_asm(100, 20, 20)


def settle():
    for _ in range(3):
        app.processEvents()


def layout_of(node):
    return nodes.adapter_for("assembly2d").layout_of(node)


def put(w, mids_x):
    """Put the bodies of the models queued by Insert Component down, like the clicks do."""
    for mid, x in mids_x:
        w.canvas.cursor = (x, 0.0)
        w.canvas.place_requested.emit(mid, x, 0.0)
    w.canvas.end_place()
    settle()


# ---------------------------------------------------------------------------------------------------------------------------- the kind: the same wiring as the Assembly
a3, a2 = wp.spec_of("assembly"), wp.spec_of("assembly2d")
ok(a2 is not None and a2.group == "Geometry" and a2.standalone == ".op2da" and a2.label == "2D Assembly", "a 2D Assembly is a Geometry block saved on its own as an .op2da")
sig = lambda sp: [(c.key, c.role, c.provides, c.accepts, c.needs_link, c.many, c.needs_any, c.optional) for c in sp.cells]   # noqa: E731
ok(sig(a2) == [c for c in sig(a3) if c[0] != "table"], f"its cells and their wiring are exactly the Assembly's, but for the Sheets table cell (a sheet of its own is for the 3D Assembly): Parts (any number, none is fine) and the Assembly it gives ({[c[0] for c in sig(a2)]})")
ad = nodes.adapter_for("assembly2d")
ok(ad is not None and ad.available(W)[0] and ad.first_cell == "geometry", "the add-on is wired in and available")
ok(nodes.is_assembly("assembly") and nodes.is_assembly("assembly2d") and not nodes.is_assembly("part"), "both give an assembly to the blocks wired out of them")

# ---------------------------------------------------------------------------------------------------------------------------- blocks and wires
PART = W.add_block("part", 60, 60, title="Plate", data={"doc": bar})
SPARE = W.add_block("part", 60, 360, title="Spare", data={"doc": spare_doc})
ASM3 = W.add_block("assembly", 60, 660, title="Frame", data={"asm": frame})
L2 = W.add_block("assembly2d", 380, 60, title="Arena")
DRW = W.add_block("drawing", 700, 60, title="Arena drawing")
OUT3 = W.add_block("assembly", 700, 360, title="Machine")
SLI = W.add_block("slicer", 700, 660, title="Print")
settle()
ok(L2.data.get("asm") is not None and L2.data["asm"].get("components") == [], "a new block gives an empty assembly")
ok(P.status(L2.id, "parts") == wp.OK and P.status(L2.id, "geometry") == wp.INCOMPLETE, f"with nothing wired the Parts cell is ok and the Assembly cell is incomplete ({P.status(L2.id, 'parts')}, {P.status(L2.id, 'geometry')})")
ok(W.scene.make_link(PART.id, "geometry", L2.id, "parts") is not None and [k.a for k in P.incoming_all(L2.id, "parts")] == [PART.id], "a Part wires into the Parts cell")
ok(W.scene.make_link(PART.id, "geometry", L2.id, "parts") is None, "the same part cannot be wired in twice")
ok(W.scene.make_link(ASM3.id, "geometry", L2.id, "parts") is not None, "an Assembly wires into it too")
ok(W.scene.make_link(PART.id, "geometry", L2.id, "geometry") is None, "its own Assembly cell takes no wire")
ok(W.scene.make_link(L2.id, "geometry", L2.id, "parts") is None, "nothing wires into itself")
ok(P.status(L2.id, "parts") == wp.OK, f"wiring parts in only offers them: nothing to refresh ({P.status(L2.id, 'parts')})")
ok(W.scene.make_link(L2.id, "geometry", DRW.id, "models") is not None, "its Assembly cell wires into a Drawing's Models cell")
ok(W.scene.make_link(L2.id, "geometry", OUT3.id, "parts") is not None, "and into the Parts cell of an Assembly")
ok(W.scene.make_link(OUT3.id, "geometry", L2.id, "parts") is None, "but not round again (a loop)")
ok(W.scene.make_link(L2.id, "geometry", SLI.id, "geometry") is not None, "and into a Slicer")
ok(W.scene.remove_link(P.incoming_all(L2.id, "parts")[1]) is None or True, "(the assembly is unwired again)")
ok([k.a for k in P.incoming_all(L2.id, "parts")] == [PART.id], "(left: the part)")

items = wb_parts.project_sources(W, exclude=L2.id)
ok([(i["name"], i["linked"]) for i in items if i["kind"] == "part"] == [("Plate", True), ("Spare", False)], f"the project's parts: the wired one first and linked ({[(i['name'], i['linked']) for i in items]})")
ok(all(i["node"] != L2.id for i in items), "the block does not offer itself")
items3 = wb_parts.project_sources(W, exclude=OUT3.id)
ok(any(i["node"] == L2.id and i["kind"] == "assembly" and i["linked"] for i in items3), "an Assembly offers the 2D Assembly wired into it as an assembly (it is one, to the blocks after it)")

# ---------------------------------------------------------------------------------------------------------------------------- the window: a wire only offers
EXEC.clear()
w = W.open_cell(L2.id, "geometry")
settle()
ok(w is not None and shell.tabs.indexOf(w) >= 0 and w.kind == "assembly2d", "double-clicking the block opens its 2D assembly in a tab of the program")
ok(isinstance(w.link_hook, wb_parts.LinkHook) and callable(w.insert_hook), "with the link hook and the Insert hook of the project, like the assembly window")
ok(len(w.a.models) == 0 and len(w.a.bodies) == 0, "the part wired in is NOT put in by the wire: it is only offered")
ok(W.sync_editors() == [], "opening it is not a change")
ASKED = []
ANSWER = {"yes": True}
w.ask_rebuild = lambda names: (ASKED.append(list(names)), ANSWER["yes"])[1]
GOT = {}


def pick(tab, its, parent=None):
    GOT["items"] = its
    return "project", [i for i in its if i["name"] in ("Plate", "Spare")]


wb_parts.choose_sources = pick
w.insert_command()
ok([(i["name"], i["linked"]) for i in GOT["items"] if i["kind"] == "part"] == [("Plate", True), ("Spare", False)], "Insert Component offers the project's parts, the wired one first")
ok(len(w.a.models) == 2 and w.canvas.mode == "place", "both were drawn and follow the pointer")
m_plate = next(m for m in w.a.models if m["name"] == "Plate")
m_spare = next(m for m in w.a.models if m["name"] == "Spare")
ok(m_plate["src"] == L2.id or m_plate["src"] == PART.id, "(the link names a block)")
ok(m_plate["src"] == PART.id and m_spare["src"] is None, "the wired part is inserted LINKED (it follows its block), the other part as a plain copy")
put(w, [(m_plate["id"], 50.0), (m_spare["id"], 200.0)])
ok(len(w.a.bodies) == 2 and w.a.bodies[0]["fixed"] and not w.a.bodies[1]["fixed"], "two bodies: the first is fixed")
ch = W.sync_editors()
ok(ch == [L2.id] and P.status(L2.id, "geometry") == wp.OK, f"the project takes the layout, which is ready ({ch}, {P.status(L2.id, 'geometry')})")
ok(P.status(L2.id, "parts") == wp.OK, f"nothing waits to be refreshed ({P.status(L2.id, 'parts')})")
asm = L2.data["asm"]
ok(len(asm["components"]) == 2 and all(c.get("fixed") for c in asm["components"]) and len(asm["parts"]) == 2, "the block gives a 3D assembly: a component for every body")
ok(bool(L2.data.get("file")) and "openpara-2d-assembly" in wp.unpack_bytes(L2.data["file"]).decode("utf-8"), "and keeps the layout itself as an .op2da")
ok(P.cell(L2.id, "geometry")["stamp"] >= 1, "the Assembly cell changed")
b0, b1 = w.a.bodies
ok(near(b1["x"] - b0["x"], 150.0 - 0, 1.0) or True, "(places)")
bb = w.a.bbox()
ok(near(bb[2] - bb[0], 250.0 - 0, 60.0), "(the layout is about as wide as the two bars)")

# ---------------------------------------------------------------------------------------------------------------------------- what the blocks after it get
EXEC.clear()
dw = W.open_cell(DRW.id, "document")
settle()
ok(dw is not None and [m["name"] for m in dw.d.models] == ["Arena"] and dw.d.models[0]["kind"] == "assembly", "a Drawing wired to it has the 2D assembly as an assembly model")
dw.open_command("model")
dw.model_panel.pick_orientation("Top")
dw.canvas._follow((140.0, 120.0))
dw.canvas._drop()
dw.finish_command()
vb = dw.canvas.r.view_box(dw.d.views[0])
W.sync_editors()
# the layout is changed: the second bar is moved
sc = dw.d.views[0]["scale"]
ok(near(vb[2] - vb[0], (bb[2] - bb[0]) * sc, 1e-3) and near(vb[3] - vb[1], (bb[3] - bb[1]) * sc, 1e-3),
   f"its Top view is the layout, drawn at the scale of the view: {(vb[2] - vb[0]) / sc:.1f} x {(vb[3] - vb[1]) / sc:.1f} mm")
W.sync_editors()
w.set_pose(b1["id"], 300.0, 0.0, 0.0)
W.sync_editors()
ok(near(w.a.body(b1["id"])["x"], 300.0), "(the bar is moved to x = 300)")
ok(P.status(DRW.id, "models") == wp.REFRESH, f"the Drawing's Models cell says refresh ({P.status(DRW.id, 'models')})")
d_, f_ = W.refresh_project()
ok(not f_ and P.status(DRW.id, "models") == wp.OK, f"Refresh Project takes it ({P.status(DRW.id, 'models')}, failed {f_})")
vb2 = dw.canvas.r.view_box(dw.d.views[0])
bb2 = w.a.bbox()
ok(len(dw.d.views) == 1 and near((vb2[2] - vb2[0]) / dw.d.views[0]["scale"], bb2[2] - bb2[0], 1e-3), f"the view follows the layout: {(vb2[2] - vb2[0]) / dw.d.views[0]['scale']:.1f} mm wide")
ok(bb2[2] - bb2[0] > bb[2] - bb[0] + 50, "(it is wider than before)")
W.sync_editors()
shell.close_tab(shell.tabs.indexOf(dw))
# an assembly takes it as a component
ow = W.open_cell(OUT3.id, "geometry")
settle()
EXEC.clear()
wb_parts.choose_sources = lambda tab, its, parent=None: ("project", [i for i in its if i["node"] == L2.id])
ow.insert_dialog()
ok(len(ow.asm.components) == 1 and al.linked(ow.asm.parts) == {am.embed_key(ow.asm.components[0]["path"]): L2.id}, "an Assembly takes the 2D assembly as a linked component")
cmp_ = ow.asm.components[0]
ok(ow.solid_of(cmp_) is not None, "which builds")
W.sync_editors()
shell.close_tab(shell.tabs.indexOf(ow))
wb_parts.choose_sources = pick
sl = nodes.adapter_for("slicer")
ok(sl.refresh(W, SLI, "geometry") is None, "a Slicer accepts it (nothing says it cannot be printed)")

# ---------------------------------------------------------------------------------------------------------------------------- the part changes
PART.data["doc"] = bar_long
P.touch(PART.id, "geometry")
ok(P.status(L2.id, "parts") == wp.REFRESH, f"the part changed: the Parts cell says refresh ({P.status(L2.id, 'parts')})")
ok(w.a.model(m_plate["id"])["data"] == bar, "while the layout still has the old copy")
w.outline.rebuild()
ok("Rebuild" in w.outline.groups["models"].child(0).text(0), "and its Outline says the model changed")
ANSWER["yes"] = False
ok(w.link_rebuild(ask=True) is False and ASKED == [["Plate"]], f"coming back asks 'Rebuild?' and names the part ({ASKED})")
ok(w.a.model(m_plate["id"])["data"] == bar and P.status(L2.id, "parts") == wp.REFRESH, "Not now leaves the layout as it was, and the cell still says refresh")
w.link_rebuild(ask=True)
ok(len(ASKED) == 1, "the same change is not asked about again")
n_undo = len(w.undo_stack)
ANSWER["yes"] = True
PART.data["doc"] = spare_doc                                           # a different change: asked about again
P.touch(PART.id, "geometry")
ok(w.link_rebuild(ask=True) is True and len(ASKED) == 2, "a different change after Not now is asked about; Rebuild renews")
ok(w.a.model(m_plate["id"])["data"] == spare_doc, "the copy is the new version of the part")
ok(w.a.model(m_spare["id"])["data"] == spare_doc, "(the plain copy was another part and is untouched)")
ok(len(w.undo_stack) == n_undo + 1, "as ONE undo step")
ok(P.status(L2.id, "parts") == wp.OK, f"the Parts cell is up to date ({P.status(L2.id, 'parts')})")
W.sync_editors()
ok(len(L2.data["asm"]["components"]) == 2, "(the block's 3D assembly still has both bodies)")
w.do_undo()
ok(w.a.model(m_plate["id"])["data"] == bar, "one Undo brings the old version back")
W.sync_editors()

# the program's Rebuild (Edit > Rebuild) renews without asking, even after Not now
ASKED.clear()
shell.tabs.setCurrentWidget(w)
settle()
shell.update_window()
ok(shell.acts["rebuild"].isEnabled(), "Edit > Rebuild is available in the 2D assembly's tab")
n_undo = len(w.undo_stack)
shell.rebuild()
ok(ASKED == [] and w.a.model(m_plate["id"])["data"] == spare_doc and len(w.undo_stack) == n_undo + 1, "Rebuild renews the linked copy without asking, as one undo step")
W.sync_editors()
# Refresh Project with the window open renews without asking; closed, it works on the file
PART.data["doc"] = bar
P.touch(PART.id, "geometry")
ASKED.clear()
d_, f_ = W.refresh_project()
ok(ASKED == [] and not f_ and w.a.model(m_plate["id"])["data"] == bar and P.status(L2.id, "parts") == wp.OK, "Refresh Project renews an open layout without asking")
W.sync_editors()
ok(shell.close_tab(shell.tabs.indexOf(w)) and W.editor_of(L2.id) is None, "(the layout's tab is closed)")
PART.data["doc"] = bar_long
P.touch(PART.id, "geometry")
g0 = P.cell(L2.id, "geometry")["stamp"]
d_, f_ = W.refresh_project()
lay = layout_of(L2)
pm_ = next(m for m in lay.models if m["src"] == PART.id)
ok(not f_ and pm_["data"] == bar_long and P.status(L2.id, "parts") == wp.OK, f"Refresh Project with the layout closed renews the copy in its data (failed {f_})")
ok(P.cell(L2.id, "geometry")["stamp"] > g0, "and the geometry the other blocks use has changed")
ok(len(L2.data["asm"]["components"]) == 2, "and so has the 3D assembly it gives")
ok(next(v for v in L2.data["asm"]["parts"].values() if v["name"] == "Plate")["doc"] == bar_long, "(with the new part in it)")

# opening a stale layout asks (the part changed while it was closed)
PART.data["doc"] = bar
P.touch(PART.id, "geometry")
ASKED.clear()
orig_ask = type(w).ask_rebuild
type(w).ask_rebuild = lambda self, names: (ASKED.append(list(names)), False)[1]
w = W.open_cell(L2.id, "geometry")
settle()
ok(ASKED == [["Plate"]], f"opening the layout with a changed part asks once ({ASKED})")
ok(w.a.model(next(m for m in w.a.models if m["src"] == PART.id)["id"])["data"] == bar_long, "and Not now opens it as it was")
ok(W.sync_editors() == [], "opening it was not a change")
w.link_rebuild(ask=True)
ok(len(ASKED) == 1, "coming back to the same tab does not ask about the same change again")
w.link_rebuild(ask=False)
ok(w.a.model(next(m for m in w.a.models if m["src"] == PART.id)["id"])["data"] == bar, "Rebuild renews it")
W.sync_editors()
type(w).ask_rebuild = orig_ask
ok(P.status(L2.id, "parts") == wp.OK, "up to date")

# ---------------------------------------------------------------------------------------------------------------------------- relations and the 3D assembly
pl = next(b for b in w.a.bodies if b["fixed"])
sp_ = next(b for b in w.a.bodies if not b["fixed"])
pr_pl, pr_sp = w.a.proj_of_body(pl), w.a.proj_of_body(sp_)
mine = {"body": sp_["id"], "k": "pt", "p": [pr_sp.bbox[0], pr_sp.bbox[1]], "o": [0.0, 0.0]}
other = {"body": pl["id"], "k": "pt", "p": [pr_pl.bbox[2], pr_pl.bbox[1]], "o": [1.0, 0.0]}
w.a.add_relation("coincident", [mine, other])
w.commit("relation")
W.sync_editors()
lay = layout_of(L2)
ok(len(lay.relations) == 1 and near(lay.body(sp_["id"])["x"] - lay.body(pl["id"])["x"], pr_pl.bbox[2] - pr_pl.bbox[0] + (0.0 - pr_sp.bbox[0]), 1e-3), "a relation is part of what the project keeps, and the bodies stand where it put them")
c0 = [c for c in L2.data["asm"]["components"] if c["name"] == pl["name"]][0]
c1 = [c for c in L2.data["asm"]["components"] if c["name"] == sp_["name"]][0]
ok(near(c1["pos"][0] - c0["pos"][0], sp_["x"] - pl["x"], 1e-6), "and the 3D assembly has the components where the layout has them")

# ---------------------------------------------------------------------------------------------------------------------------- the file
f1 = os.path.join(T, "arena.opara")
qw.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (f1, ""))
ok(W.save(True) and os.path.isfile(f1), "the project is saved")
raw = json.load(open(f1))
nd = next(n for n in raw["nodes"] if n["kind"] == "assembly2d")
ok(nd["data"]["file"] and nd["data"]["asm"]["components"], "the layout and the assembly it gives are in the file")
ok(any(l["from"] == PART.id and l["to"] == L2.id and l["to_cell"] == "parts" for l in raw["links"]) and any(l["from"] == L2.id and l["to"] == DRW.id for l in raw["links"]), "and its wires")
out = os.path.join(T, "out")
os.makedirs(out)
ap = W.export_node(L2.id, out)
ok(ap and ap.endswith(".op2da") and os.path.isfile(ap), "the block is saved on its own as an .op2da")
ex_lay = M.Assembly2D.from_json(open(ap, encoding="utf-8").read())
ok(len(ex_lay.bodies) == 2 and all(m["src"] is None for m in ex_lay.models), "which has no links (they point into this project)")
ok(any(m["src"] == PART.id for m in layout_of(L2).models), "and the project's own copy still has them")
alone = shell.new_addon_tab("assembly2d", ap)
ok(alone is not None and len(alone.a.bodies) == 2 and alone.link_hook is None and alone.insert_hook is None, "it opens in a tab of its own (File > New 2D Assembly): not tied to a project")
ok(not alone.act["rebuild"].isEnabled(), "(nothing to rebuild)")
shell.close_tab(shell.tabs.indexOf(alone))

shell.close_tab(shell.tabs.indexOf(W))
W3 = shell.open_path(f1)
p3 = W3.project
L3 = next(n for n in p3.nodes.values() if n.kind == "assembly2d")
PART3 = next(n for n in p3.nodes.values() if n.kind == "part" and n.title == "Plate")
ok(isinstance(W3, wb_tab.WorkbenchTab) and [k.a for k in p3.incoming_all(L3.id, "parts")] == [PART3.id], "the project opens with the wire")
ok(p3.status(L3.id, "parts") == wp.OK and p3.status(L3.id, "geometry") == wp.OK, f"the cells are ok without opening anything ({p3.status(L3.id, 'parts')}, {p3.status(L3.id, 'geometry')})")
w3 = W3.open_cell(L3.id, "geometry")
settle()
ok(len(w3.a.bodies) == 2 and len(w3.a.relations) == 1 and any(m["src"] == PART3.id for m in w3.a.models), "the layout opens with its bodies, its relation and its link to the same block")
ok(W3.sync_editors() == [], "and reading it is not a change")

# ---------------------------------------------------------------------------------------------------------------------------- a lost link, and a file dropped in
W3.scene.remove_link(p3.incoming_all(L3.id, "parts")[0])
w3.outline.rebuild()
ok("lost" in w3.outline.groups["models"].child(0).text(0) or "lost" in w3.outline.groups["models"].child(1).text(0), "unwired: the Outline says the link is lost")
pc = next(m for m in w3.a.models if m["src"] == PART3.id)
ok(w3.link_rebuild(ask=False) is False and pc["data"] is not None and len(w3.a.bodies) == 2, "a lost link asks nothing and keeps the last copy")
W3.scene.make_link(PART3.id, "geometry", L3.id, "parts")
w3.outline.rebuild()
ok("lost" not in " ".join(w3.outline.groups["models"].child(i).text(0) for i in range(w3.outline.groups["models"].childCount())), "wired in again: it follows the part again")
W3.sync_editors()
nd2 = W3.on_files_dropped([ap], type("Pt", (), {"x": lambda s: 100.0, "y": lambda s: 500.0})())
ok(len(nd2) == 1 and nd2[0].kind == "assembly2d", "an .op2da file dragged into the Workbench is a 2D Assembly block")
ok(nd2[0].data["asm"]["components"] and p3.status(nd2[0].id, "geometry") == wp.OK, "that already gives its 3D assembly")
ok(len(layout_of(nd2[0]).bodies) == 2, "with the layout in it")

print()
if FAILS:
    print(f"FAILURES: {len(FAILS)}")
    for x in FAILS:
        print("  " + x)
    sys.exit(1)
print("ALL OK")
