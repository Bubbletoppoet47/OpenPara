"""The MASTER of a Sheets block (CFG-12), in the real program window: a Sheets block at the head of a chain holds a sheet called "Master" of configuration NAMES only; "Read the chain" makes
a tab of its own (the part table of a Part, the assembly table of an Assembly) for the START and for EVERY Assembly of the chain downstream of it (the middle ones too, CFG-18: what is suppressed in a middle assembly is part of its configurations), wires the block's Sheets table cell and chooses the section,
and every name of the Master is a row in every tab; the part configuration cells of an assembly's tab name the same-named configuration of the parts that follow the Master; a name typed in the
Master (or added by "Add configuration name") reaches every tab and every block at the next Update Project, a renamed name is renamed everywhere, a block that is renamed keeps its tab; a block that
takes its table from another sheet keeps it unless it is told to take over; what is typed in a tab is never overwritten.
python test_wb_master.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import copy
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
for n in ("workbench", "sheets", "documents"):
    shutil.copytree(os.path.join(HERE, "dev_addons", n), os.path.join(DEV, n), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

from PyQt6.QtWidgets import QApplication, QDialog, QMenu, QMessageBox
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
import gpd_app
import pm_model as pm
import sh_partlink as pl
import sk_tools as sk
import wb_master as wm
import wb_nodes
import wb_partsheet as ps
import wb_project as wp
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
T = tempfile.mkdtemp(prefix="opara_wbmaster_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)
QDialog.exec = lambda self: 0


def part_json(depth, cfgs):
    """A 10 x 10 block extruded by H; one configuration for every entry of cfgs ({name: H}) besides the Default."""
    d = pm.Document()
    d.params = {"H": str(depth)}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    sk.add_rect_corner(m, (0, 0), (10, 10))
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    d.cfg_add_col("g:H")
    for n, h in cfgs.items():
        d.cfg_add(n)
        d.cfg_set_cell(n, "g:H", str(h))
    return json.loads(d.to_json())


def asm_with(parts):
    """An assembly whose components are [(name, kind, object, link id or None)]; -> its JSON."""
    a = am.Assembly()
    for nm, kind, obj, link in parts:
        path = a.embed_part(nm, kind, obj, link=link)
        a.add_component(path, name=nm)
    return json.loads(a.to_json())


def doc_of(node):
    return pm.Document.from_json(json.dumps(node.data["doc"]))


def asm_of(node):
    return am.Assembly.from_json(json.dumps(node.data["asm"]))


def height_of(node, cfg):
    d = doc_of(node)
    d.cfg_apply(cfg)
    d.rebuild()
    bb = d.solid.bounding_box()
    return round(bb.max.Z - bb.min.Z, 3)


def comp_id(node, start):
    return next(c["id"] for c in asm_of(node).components if c["name"].startswith(start))


def edit_sheet(node, fn):
    with ps._book(W, node, make=True) as bk:
        r = fn(bk.wb)
        ps._store(W, node, bk)
        return r


def read_wb(node, fn):
    with ps._book(W, node) as bk:
        return fn(bk.wb)


def names_of(node):
    return read_wb(node, lambda wb: [(m["name"], m["sent"]) for m in wm.read_names(wb) or []])


def rows_of(node, dn):
    def f(wb):
        sec = pl.read_section(wb, dn)
        return {r["name"]: r["values"] for r in sec["rows"]} if sec else None
    return read_wb(node, f)


def put(node, dn, row, key, value):
    def f(wb):
        b = pl.find_sections(wb)[dn]
        head, first = pl._layout(wb, b)
        col = pl._col_of(wb, b, head, key)
        r = next((r for r in range(first, b.r2 + 1) if pl._text(wb, b.sheet, r, b.c1 + 1) == row), None)
        wb.set_input(b.sheet, r, col, value)
    edit_sheet(node, f)


def type_name(node, name):
    """Types a name under the last one in the Master, as a person does."""
    def f(wb):
        sh = wm._master_sheet(wb)
        mr, _mc = wb.extent(sh)
        wb.set_input(sh, mr + 1, 1, name)
    edit_sheet(node, f)


def update(only=None):
    return W.update_project(only=only) if only else W.update_project()


def settled():
    """Every cell of every block of the chain is up to date: one Update Project is enough (a table that adds configurations to a block makes the Parts cell of the next one stale)."""
    return all(P.status(n.id, c.key) == wp.OK for n in P.nodes.values() for c in n.spec.cells)


# ---------------------------------------------------------------------------------------------------------------------------- the chain: Study -> Post -> Frame -> Machine
nL = W.add_block("sheets", 40, 60, title="Study")
nA = W.add_block("part", 300, 60, title="Post", data={"doc": part_json(10, {"Large": 30})})
bolt = part_json(8, {"M10": 12})
nC = W.add_block("assembly", 560, 60, title="Frame", data={"asm": asm_with([("Post", "part", nA.data["doc"], nA.id), ("Bolt", "part", bolt, None)])})
nK = W.add_block("assembly", 820, 60, title="Machine", data={"asm": asm_with([("Frame", "assembly", None, nC.id)])})
nK.data["asm"] = asm_with([("Frame", "assembly", nC.data["asm"], nC.id)])
ok(W.scene.make_link(nA.id, "geometry", nC.id, "parts") is not None and W.scene.make_link(nC.id, "geometry", nK.id, "parts") is not None, "Post goes into Frame, Frame into Machine")
ok(wm.chain_blocks(W, nL) == [] and wm.chain_roles(W, nL) == {}, "no block is wired after the Sheets block yet")
good, text = wm.read_chain(W, nL)
ok(not good and "wire its Sheets cell" in text, f"reading the chain of a sheet with nothing after it says what to do first: {text}")
ok(W.scene.make_link(nL.id, "document", nA.id, "table") is not None, "the Sheets block is wired into the Sheets table cell of the part, as before")
ok([n.title for n in wm.chain_blocks(W, nL)] == ["Post", "Frame", "Machine"], f"the blocks after it, upstream first ({[n.title for n in wm.chain_blocks(W, nL)]})")
ok(not P.incoming_all(nC.id, "table") and not P.incoming_all(nK.id, "table"), "the assembly blocks have no sheet of their own wired")
ok(wm.chain_roles(W, nL) == {nA.id: "start", nC.id: "middle", nK.id: "end"}, f"Post starts the chain, Frame is in the middle, Machine ends it ({wm.chain_roles(W, nL)})")

# ---------------------------------------------------------------------------------------------------------------------------- read the chain
good, text = wm.read_chain(W, nL)
ok(good and "tabs made for Post, Frame, Machine" in text and "Update Project" in text, f"read the chain: the start and every assembly get a tab: {text}")
ok("start Post, middle Frame, final Machine" in text, f"and it says which block is which ({text})")
ok(names_of(nL) == [("Default", "Default"), ("Large", "Large")], f"the Master holds the names the blocks had, and says they were sent ({names_of(nL)})")
sheets = read_wb(nL, lambda wb: wb.sheet_names())
ok(sheets == ["Master", "Post", "Frame", "Machine"], f"the workbook has the Master and a tab for the start and for each assembly ({sheets})")
dn = read_wb(nL, lambda wb: sorted(pl.find_sections(wb)))
ok(dn == ["AssemblyTable_Frame", "AssemblyTable_Machine", "PartTable_Post"], f"each tab holds the table of its kind ({dn})")
ok(read_wb(nL, lambda wb: {k: b.sheet for k, b in pl.find_sections(wb).items()}) == {"PartTable_Post": "Post", "AssemblyTable_Frame": "Frame", "AssemblyTable_Machine": "Machine"}, "on its own tab")
ok(read_wb(nL, lambda wb: [wb.names.get(wm.DEFINED), wb.value("Master", 1, 1), wb.value("Master", 2, 2)]) == ["='Master'!$A$1:$B$4", "Master", "Sent as"], "the Master is a named block of names")
ok(all([k.a for k in P.incoming_all(n.id, "table")] == [nL.id] for n in (nA, nC, nK)), "the sheet is wired into the start, the middle and the end")
ok(nA.data["table"] == {"section": "Post"} and nK.data["table"] == {"section": "Machine"} and nC.data["table"] == {"section": "Frame"}, "and each of them chose the table of its own tab")
KP, KB, KF = f"c:{comp_id(nC, 'Post')}", f"c:{comp_id(nC, 'Bolt')}", f"c:{comp_id(nK, 'Frame')}"
fr = rows_of(nL, "AssemblyTable_Frame")
ok(set(fr) == {"Default", "Large"} and fr["Large"].get(KP) == "Large" and fr["Large"].get(KB) == "Default", f"Frame's tab picks Post's Large; the Bolt has no Large, so its pick stays Default ({fr})")
ok(fr["Large"].get(f"x:{comp_id(nC, 'Post')}") is False and fr["Large"].get(f"x:{comp_id(nC, 'Bolt')}") is False, f"and a yes / no column for each component (nothing suppressed) is there ({fr['Large']})")
ma = rows_of(nL, "AssemblyTable_Machine")
ok(set(ma) == {"Default", "Large"} and ma["Large"].get(KF) == "Large", f"Machine's tab picks the configuration of the same name of Frame, which passes the name on ({ma})")
ok(set(rows_of(nL, "PartTable_Post")) == {"Default", "Large"}, "Post's tab keeps its two configurations")
good2, text2 = wm.read_chain(W, nL)
ok(good2 and "already up to date" in text2 and len(P.incoming_all(nK.id, "table")) == 1 and len(P.incoming_all(nC.id, "table")) == 1, f"reading the chain again changes nothing ({text2})")

# ---------------------------------------------------------------------------------------------------------------------------- Update Project: the names are configurations all the way down
W.notes = []
done, failed = update()
ok(not failed, f"Update Project takes every table ({done} done, {failed})")
ok(settled(), f"every cell of every block is ok after ONE Update Project ({[P.status(n.id, 'table') for n in (nA, nK)]})")
noid = read_wb(nL, lambda wb: [(dn, r["name"]) for dn in ("PartTable_Post", "AssemblyTable_Frame", "AssemblyTable_Machine") for r in pl.read_section(wb, dn)["rows"] if not r.get("id")])
ok(not noid, f"every row of every tab has the id of its configuration now ({noid})")
ok(doc_of(nA).cfg["names"] == ["Default", "Large"], "Post: Default, Large")
a = asm_of(nC)
ok(a.cfg["names"] == ["Default", "Large"] and a.cfg["cells"]["Large"][KP] == "Large" and a.cfg["cells"]["Large"][KB] == "Default", f"Frame (its own tab; the Bolt has no Large): the configuration Large uses Post's Large and the Bolt's Default ({a.cfg['names']}, {a.cfg['cells']})")
a = asm_of(nK)
ok(a.cfg["names"] == ["Default", "Large"] and a.cfg["cells"]["Large"][KF] == "Large" and a.cfg["cells"]["Default"][KF] == "Default", f"Machine: Large picks Frame's Large ({a.cfg['cells']})")
ok(not any("refused" in t.lower() for t in W.notes), f"nothing was refused ({W.notes[:2]})")

# ---------------------------------------------------------------------------------------------------------------------------- a name added at the head reaches every block
good, text = wm.add_name(W, nL, "Tall")
ok(good and "Tall" in text and "3 tab" in text, f"Add configuration name: {text}")
for dnm, who in (("PartTable_Post", "Post"), ("AssemblyTable_Frame", "Frame"), ("AssemblyTable_Machine", "Machine")):
    ok("Tall" in (rows_of(nL, dnm) or {}), f"{who}'s tab has a row called Tall")
ok(rows_of(nL, "AssemblyTable_Machine")["Tall"].get(KF) == "Tall", "in Machine, Frame's Tall")
ok(rows_of(nL, "PartTable_Post")["Tall"].get("g:H") in (30, 30.0, "30"), f"the row of Post starts as a copy of the row above ({rows_of(nL, 'PartTable_Post')['Tall']})")
put(nL, "PartTable_Post", "Tall", "g:H", "50")
ok(all(P.status(n.id, "table") == wp.REFRESH for n in (nA, nC, nK)), f"the three table cells say refresh ({[P.status(n.id, 'table') for n in (nA, nC, nK)]})")
done, failed = update()
ok(not failed and settled(), f"Update Project ({done} done, {failed})")
ok(doc_of(nA).cfg["names"] == ["Default", "Large", "Tall"], "Post has the configuration Tall")
ok(abs(height_of(nA, "Tall") - 50) < 1e-6 and abs(height_of(nA, "Large") - 30) < 1e-6, "with the height typed in its tab (50) and Large untouched (30)")
a = asm_of(nC)
ok(a.cfg["names"] == ["Default", "Large", "Tall"] and a.cfg["cells"]["Tall"][KP] == "Tall", "Frame has Tall and its Post is Post's Tall")
a = asm_of(nK)
ok(a.cfg["names"] == ["Default", "Large", "Tall"] and a.cfg["cells"]["Tall"][KF] == "Tall", "Machine has Tall and picks Frame's Tall")
ok(not any("refused" in t.lower() for t in W.notes), "nothing was refused")

# ---------------------------------------------------------------------------------------------------------------------------- a name typed in the Master sheet itself
type_name(nL, "Short")
ok(names_of(nL)[-1] == ("Short", ""), f"typed in the Master, not sent yet ({names_of(nL)[-1]})")
ok(P.status(nA.id, "table") == wp.REFRESH, "the cell of the blocks say refresh")
done, failed = update()
ok(not failed, f"Update Project ({failed})")
ok(names_of(nL)[-1] == ("Short", "Short"), "the name was sent (the grey column says so)")
ok(all("Short" in (rows_of(nL, d) or {}) for d in ("PartTable_Post", "AssemblyTable_Frame", "AssemblyTable_Machine")), "every tab has a row called Short")
ok(asm_of(nK).cfg["names"] == ["Default", "Large", "Tall", "Short"] and asm_of(nK).cfg["cells"]["Short"][KF] == "Short", "and Machine picks Frame's Short")
ok(settled(), "all ok again")

# ---------------------------------------------------------------------------------------------------------------------------- a renamed name
idA = doc_of(nA).cfg["ids"]["Short"]


def rename(wb):
    sh = wm._master_sheet(wb)
    row = next(m["row"] for m in wm.read_names(wb) if m["name"] == "Short")
    wb.set_input(sh, row, 1, "Low")


edit_sheet(nL, rename)
done, failed = update()
ok(not failed, f"Update Project ({failed})")
ok(names_of(nL)[-1] == ("Low", "Low"), "the Master says Low was sent")
ok("Low" in rows_of(nL, "PartTable_Post") and "Short" not in rows_of(nL, "PartTable_Post") and "Low" in rows_of(nL, "AssemblyTable_Machine") and "Low" in rows_of(nL, "AssemblyTable_Frame"), "the rows of every tab were renamed")
ok(rows_of(nL, "AssemblyTable_Machine")["Low"].get(KF) == "Low", "and so are the cells that picked that name")
ok(asm_of(nC).cfg["names"][-1] == "Low" and asm_of(nC).cfg["cells"]["Low"][KP] == "Low", "Frame got the name (its tab, and its Post's Low)")
ok(doc_of(nA).cfg["names"] == ["Default", "Large", "Tall", "Low"] and doc_of(nA).cfg["ids"]["Low"] == idA, "Post: the same configuration (same id) with the new name")
ok(asm_of(nK).cfg["names"][-1] == "Low" and asm_of(nK).cfg["cells"]["Low"][KF] == "Low", "Machine: Low picks Frame's Low")

# ---------------------------------------------------------------------------------------------------------------------------- what is typed in a tab stays
put(nL, "PartTable_Post", "Large", "g:H", "35")
put(nL, "AssemblyTable_Machine", "Large", KF, "Default")
good, text = wm.read_chain(W, nL)
ok(good and "already up to date" in text, f"reading the chain again: {text}")
ok(rows_of(nL, "PartTable_Post")["Large"]["g:H"] in (35, 35.0, "35") and rows_of(nL, "AssemblyTable_Machine")["Large"][KF] == "Default", "typed values are still there")
done, failed = update()
ok(not failed and abs(height_of(nA, "Large") - 35) < 1e-6 and asm_of(nK).cfg["cells"]["Large"][KF] == "Default", "and the blocks took them")
put(nL, "AssemblyTable_Machine", "Large", KF, "Large")
done, failed = update()
ok(not failed and asm_of(nK).cfg["cells"]["Large"][KF] == "Large", "(put back)")

# ---------------------------------------------------------------------------------------------------------------------------- a block that is renamed keeps its tab
import PyQt6.QtWidgets as qtw
qtw.QInputDialog.getText = staticmethod(lambda *a, **k: ("Column", True))
W.rename(nA.id)
ok(P.status(nA.id, "table") == wp.REFRESH, "renaming the block: the cell says refresh (the sheet changed)")
done, failed = update()
ok(not failed, f"Update Project after the rename ({failed})")
ok(read_wb(nL, lambda wb: wb.sheet_names()) == ["Master", "Column", "Frame", "Machine"], f"the tab is called Column now ({read_wb(nL, lambda wb: wb.sheet_names())})")
ok(read_wb(nL, lambda wb: sorted(pl.find_sections(wb))) == ["AssemblyTable_Frame", "AssemblyTable_Machine", "PartTable_Column"], "and so is its table")
ok(nA.data["table"] == {"section": "Column"} and P.status(nA.id, "table") == wp.OK, "the block chose it again and takes it")
ok(abs(height_of(nA, "Large") - 35) < 1e-6, "(and still has what it had)")

# ---------------------------------------------------------------------------------------------------------------------------- a block that takes another sheet's table keeps it
nM = W.add_block("sheets", 40, 360, title="Own sheet")
nD = W.add_block("assembly", 820, 360, title="Other", data={"asm": asm_with([("Post", "part", nA.data["doc"], nA.id)])})
ok(W.scene.make_link(nA.id, "geometry", nD.id, "parts") is not None, "(another assembly takes the same part)")
ok(ps.populate(W, nM, nD, name="Mine")[0] and W.scene.make_link(nM.id, "document", nD.id, "table") is not None, "it has a sheet of its own wired into its table cell")
good, text = wm.read_chain(W, nL)
ok(good and "Other: takes its table from Own sheet; left as it was" in text, f"the chain is read, that block is left as it was: {text}")
ok([k.a for k in P.incoming_all(nD.id, "table")] == [nM.id] and nD.data["table"] == {"section": "Mine"}, "its wire and its table are as they were")
ok("Other" not in read_wb(nL, lambda wb: wb.sheet_names()), "and the Master has no tab for it")
good, text = wm.read_chain(W, nL, take_over=(nD.id,))
ok(good and "Other" in text and [k.a for k in P.incoming_all(nD.id, "table")] == [nL.id] and nD.data["table"] == {"section": "Other"}, f"told to take over, it does: {text}")
ok("Other" in read_wb(nL, lambda wb: wb.sheet_names()) and set(rows_of(nL, "AssemblyTable_Other")) == {"Default", "Large", "Tall", "Low"}, "it has a tab with every name of the Master")
ok(ps.sections_of(W, nM, "assembly").get("Mine") is not None, "the other sheet is untouched")
done, failed = update()
ok(not failed and asm_of(nD).cfg["names"] == ["Default", "Large", "Tall", "Low"], f"Update Project: Other has every name ({asm_of(nD).cfg['names']}, {failed})")

# ---------------------------------------------------------------------------------------------------------------------------- the truss follows the part; the menu; the project keeps it
nT = W.add_block("truss", 300, 260, title="Frame truss")
ok(W.scene.make_link(nA.id, "geometry", nT.id, "sketch") is not None, "(a Truss Generator takes the sketch of the part)")
ok(wm._follows(W, nT, {nA.id}) and not wm._follows(W, nT, {nC.id}), "a truss follows the Master through the part it takes its sketch from")
m = QMenu()
wm.menu(W, m, nL)
acts = [a.text() for a in m.actions() if a.text()]
# (CFG-19, approved 26 Dec 2026: the menu keeps only Analyze network; Add name moved to the Sheets window, Data > Master)
ok(acts == ["Analyze network"], f"the Sheets block's menu has the one command, Analyze network ({acts})")
m2 = QMenu()
wm.menu(W, m2, nA)
ok(not [a for a in m2.actions() if a.text()], "other blocks' menus are as they were")
path = P.write(os.path.join(T, "p"))
P2 = wp.Project.read(path)
ok(P2.nodes[nL.id].data["master"]["blocks"][nA.id]["sheet"] == "Column", "the project keeps which tab belongs to which block")

shutil.rmtree(UD, True)
print()
print("FAILED" if FAILS else "ALL OK", len(FAILS))
for f in FAILS:
    print(" -", f)
sys.exit(1 if FAILS else 0)
