"""Sheets -> Part in the Workbench (dev add-ons workbench + sheets, core cfg_link.py), in the real program window: a Part block has a "Sheets table" cell above its geometry that takes a Sheets
block; the Sheets block's document cell gives "part_table" as well as "sheet_data"; the sheet is filled from the part (stable ids, values, declarations); the cell says refresh when the sheet
changed and Update Project makes the part take its values (feed forward only: the sheet wins, the part keeps values only and the declarations); a row typed in the sheet becomes a configuration and
its id is written into the sheet; a value that does not fit is refused with the reason and the part keeps its own; a part that is open in its tab, several tables, a table that is not there are
said; the driven configurations and columns are read only in the part; removing the wire gives the table back to the part; the project keeps all of it.   python test_wb_partsheet.py"""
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


import cfg_link
import gpd_app
import pm_model as pm
import sh_book
import sh_partlink as pl
import sk_tools as sk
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
T = tempfile.mkdtemp(prefix="opara_wbps_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)
EXEC = []
QDialog.exec = lambda self: EXEC.append(self) or 0
PA = wb_nodes.adapter_for("part")


def part_json():
    """A 20 x 20 plate, extruded by H; a global H (10) and two configurations: Default (10) and Tall (25)."""
    d = pm.Document()
    d.params = {"H": "10"}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    sk.add_rect_corner(m, (0, 0), (20, 20))
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    d.cfg_add_col("g:H")
    d.cfg_add("Tall")
    d.cfg_set_cell("Tall", "g:H", 25)
    return json.loads(d.to_json())


def doc_of(node):
    d = pm.Document.from_json(json.dumps(node.data["doc"]))
    return d


def cell(node, name, key):
    return doc_of(node).cfg["cells"].get(name, {}).get(key)


def edit_sheet(node, fn, make=False):
    """The Sheets block's workbook is changed the way its window would (read from the block, `fn(workbook)`, written back as a change of the block)."""
    with ps._book(W, node, make=make) as bk:
        fn(bk.wb)
        ps._store(W, node, bk)


def section(node, name="Configurations"):
    return ps.sections_of(W, node).get(name)


def update(node):
    return W.update_project(only={node.id})


def height_in(node, cfg):
    d = doc_of(node)
    d.cfg_apply(cfg)
    d.rebuild()
    return d.solid.bounding_box().size.Z


# ---------------------------------------------------------------------------------------------------------------------------- the kinds and the wire
sp = wp.spec_of("part")
ok([c.key for c in sp.cells] == ["table", "geometry"], f"a Part block has the Sheets table cell above its geometry ({[c.key for c in sp.cells]})")
c = sp.cell("table")
ok(c.role == "import" and c.optional and not c.many and c.accepts == ("part_table",), "it takes one wire, is optional, and accepts only a part table")
ok("part_table" in wp.spec_of("sheets").cell("document").provides and "sheet_data" in wp.spec_of("sheets").cell("document").provides, "the Sheets block gives both a part table and sheet data")
ok(sp.cell("geometry").role == "data", "the Part's geometry is still its data cell")

nP = W.add_block("part", 60, 60, title="Plate", data={"doc": part_json()})
nS = W.add_block("sheets", 360, 60, title="Design")
nD = W.add_block("document", 660, 60, title="Report")
ok(P.status(nP.id, "table") == wp.OK, f"with no sheet the table cell is ok ({P.status(nP.id, 'table')})")
ok(P.status(nP.id, "geometry") == wp.OK, "and the part is as it was")
ok(W.scene.make_link(nS.id, "document", nP.id, "geometry") is None, "a sheet does not wire into the geometry")
ok(W.scene.make_link(nP.id, "geometry", nS.id, "document") is None, "nor does a part into a sheet")
ok(W.scene.make_link(nS.id, "document", nD.id, "sheets") is not None, "a sheet still wires into a Document block")

# ---------------------------------------------------------------------------------------------------------------------------- the sheet is filled from the part
ok(ps.sections_of(W, nS) == {}, "a new sheet has no part table")
res = ps.populate(W, nS, nP)
ok(res[0] and "Configurations" in res[1], f"the sheet is filled from the part: {res[1]}")
sec = section(nS)
ok(sec is not None and [r["name"] for r in sec["rows"]] == ["Default", "Tall"], "it holds one row for every configuration of the part")
ok([r["values"]["g:H"] for r in sec["rows"]] == [10.0, 25.0], "with the values the part had")
ok(sec["rows"][0]["id"] and sec["rows"][1]["id"], "and their stable ids")
ok(nP.data["table"] == {"section": "Configurations"}, "the part pulls that section from now on")
ok(P.status(nS.id, "document") == wp.OK, "the sheet block is ready")
k = W.scene.make_link(nS.id, "document", nP.id, "table")
ok(k is not None and [x.a for x in P.incoming_all(nP.id, "table")] == [nS.id], "a Sheets block wires into the Sheets table cell of the part")
ok(P.status(nP.id, "table") == wp.REFRESH, f"the cell says refresh ({P.status(nP.id, 'table')})")
before = copy.deepcopy(nP.data["doc"])
done, failed = update(nP)
ok(not failed and P.status(nP.id, "table") == wp.OK, f"Update Project refreshes it ({done} done, {failed})")
src = (nP.data["doc"].get("cfg") or {}).get("src")
ok(src and src.get("owner") == "sheet" and src["keys"] == ["g:H"] and src.get("block") == "Design", f"the part knows what drives it ({src})")
ok(cell(nP, "Default", "g:H") == before["cfg"]["cells"]["Default"]["g:H"] and float(cell(nP, "Tall", "g:H")) == 25.0, "a sheet made from the part changes none of its values")
ok(abs(height_in(nP, "Default") - 10) < 1e-6 and abs(height_in(nP, "Tall") - 25) < 1e-6, "(the part builds 10 and 25 high)")

# ---------------------------------------------------------------------------------------------------------------------------- feed forward: the sheet drives the part
edit_sheet(nS, lambda wb: wb.set_input("Sheet1", 12, 3, "40"))
ok(P.status(nP.id, "table") == wp.REFRESH, "a value changed in the sheet: the part's table cell says refresh")
ok(P.status(nP.id, "geometry") == wp.OK, "(the part's geometry has not been touched yet)")
done, failed = update(nP)
ok(not failed and float(cell(nP, "Tall", "g:H")) == 40.0, f"Update Project: the part takes 40 ({failed})")
ok(abs(height_in(nP, "Tall") - 40) < 1e-6 and abs(height_in(nP, "Default") - 10) < 1e-6, "the part builds 40 high in that configuration and 10 in the other")
ok(P.status(nP.id, "table") == wp.OK and P.status(nP.id, "geometry") == wp.OK, "all cells are ok again")
saved = copy.deepcopy(nP.data["doc"])
update(nP)
ok(nP.data["doc"] == saved and P.status(nP.id, "table") == wp.OK, "taking the same sheet again changes nothing")
ok(not any(isinstance(v, str) and v.startswith("=") for r in nP.data["doc"]["cfg"]["cells"].values() for v in r.values()), "the part holds values only, no formula of the sheet")
# an equation of the part's own names is kept as text
edit_sheet(nS, lambda wb: wb.set_input("Sheet1", 12, 3, "H*2"))
update(nP)
ok(cell(nP, "Tall", "g:H") == "H*2", f"(an equation naming the part's own variables is accepted as text: {cell(nP, 'Tall', 'g:H')!r})")
edit_sheet(nS, lambda wb: wb.set_input("Sheet1", 12, 3, "40"))
update(nP)

# a formula IN THE SHEET gives its value to the part
edit_sheet(nS, lambda wb: (wb.set_input("Sheet1", 20, 1, "12"), wb.set_input("Sheet1", 12, 3, "=A20*2")))
update(nP)
ok(float(cell(nP, "Tall", "g:H")) == 24.0, f"a sheet formula (=A20*2) gives the part its value, 24 ({cell(nP, 'Tall', 'g:H')})")
ok(nP.data["doc"]["cfg"]["cells"]["Tall"]["g:H"] == 24.0, "and the part stores the number")
edit_sheet(nS, lambda wb: (wb.set_input("Sheet1", 12, 3, "40"), wb.set_input("Sheet1", 20, 1, "")))
update(nP)

# ---------------------------------------------------------------------------------------------------------------------------- a row typed in the sheet
edit_sheet(nS, lambda wb: (wb.set_input("Sheet1", 13, 2, "Huge"), wb.set_input("Sheet1", 13, 3, "60")))
ok(P.status(nP.id, "table") == wp.REFRESH, "a row typed under the table: refresh")
update(nP)
d = doc_of(nP)
ok("Huge" in d.cfg["names"] and float(cell(nP, "Huge", "g:H")) == 60.0, "it is a configuration of the part")
ok(abs(height_in(nP, "Huge") - 60) < 1e-6, "that builds 60 high")
sec = section(nS)
rid = {r["name"]: r["id"] for r in sec["rows"]}
ok(rid.get("Huge") and rid["Huge"] == d.cfg["ids"]["Huge"], f"its id was written into the sheet and is the part's ({rid.get('Huge')})")
ok(P.status(nS.id, "document") == wp.OK and P.status(nP.id, "table") == wp.OK, "(the sheet changed by that, and the part is still up to date)")
update(nP)
ok(doc_of(nP).cfg["ids"] == d.cfg["ids"] and P.status(nP.id, "table") == wp.OK, "the next refresh gives the same ids")
edit_sheet(nS, lambda wb: wb.set_input("Sheet1", 13, 2, "Gigantic"))
update(nP)
d = doc_of(nP)
ok("Gigantic" in d.cfg["names"] and "Huge" not in d.cfg["names"] and d.cfg["ids"]["Gigantic"] == rid["Huge"], "a row renamed in the sheet renames the configuration (same id, same values)")
ok(float(cell(nP, "Gigantic", "g:H")) == 60.0, "(with its values)")
edit_sheet(nS, lambda wb: wb.set_input("Sheet1", 13, 3, "99"))
update(nP)
ok(float(cell(nP, "Gigantic", "g:H")) == 99.0, "and a later value is taken as well")
# a row taken out of the sheet is not taken out of the part
edit_sheet(nS, lambda wb: wb.clear("Sheet1", (13, 1, 13, 5), True))
update(nP)
ok("Gigantic" in doc_of(nP).cfg["names"], "a row deleted in the sheet leaves the configuration in the part (the part is never emptied behind the person's back)")

# ---------------------------------------------------------------------------------------------------------------------------- a value that does not fit
edit_sheet(nS, lambda wb: (wb.set_input("Sheet1", 7, 3, "30"), wb.set_input("Sheet1", 11, 3, "10")))     # Max 30
edit_sheet(nS, lambda wb: wb.set_input("Sheet1", 12, 3, "35"))
W.notes = []
done, failed = update(nP)
ok(float(cell(nP, "Tall", "g:H")) == 40.0, "35 is over the typed Max of 30: the part keeps its own 40")
ok(any("35" in t and "30" in t or "above" in t for t in W.notes), f"and the person is told ({W.notes[:1]})")
edit_sheet(nS, lambda wb: wb.set_input("Sheet1", 12, 3, "28"))
update(nP)
ok(float(cell(nP, "Tall", "g:H")) == 28.0, "28 fits and is taken")
edit_sheet(nS, lambda wb: (wb.set_input("Sheet1", 7, 3, ""), wb.set_input("Sheet1", 12, 3, "text")))
W.notes = []
update(nP)
ok(float(cell(nP, "Tall", "g:H")) == 28.0 and W.notes, "'text' in a number column is refused too")
edit_sheet(nS, lambda wb: wb.set_input("Sheet1", 12, 3, "40"))
update(nP)

# ---------------------------------------------------------------------------------------------------------------------------- the part is read only where the sheet drives it
d = doc_of(nP)
for what, fn in (("a value", lambda: d.cfg_set_cell("Tall", "g:H", 5)), ("renaming", lambda: d.cfg_rename("Tall", "T")), ("deleting", lambda: d.cfg_delete("Tall")), ("a column", lambda: d.cfg_del_col("g:H"))):
    try:
        fn()
        ok(False, f"changing {what} of a driven table is refused")
    except pm.ModelError as ex:
        ok("sheet table 'Configurations'" in str(ex) and "change it there" in str(ex), f"changing {what} is refused: {ex}")
d.params["H"] = "12"
ok(d.params["H"] == "12", "(the part's own variables are not locked; the sheet overwrites them at the next refresh)")

# ---------------------------------------------------------------------------------------------------------------------------- the part is open: it takes the table in its window
pe = W.open_cell(nP.id, "geometry")
ok(W.editor_of(nP.id) is not None, "(the part is open in its tab)")
edit_sheet(nS, lambda wb: wb.set_input("Sheet1", 12, 3, "41"))
n_undo = len(pe.undo)
txt = PA.refresh(W, nP, "table")
ok(txt is None, f"a part that is open takes the table in its window: {txt}")
ok(float(pe.doc.cfg["cells"]["Tall"]["g:H"]) == 41.0, "(the window's own document has the sheet's value)")
ok(len(pe.undo) == n_undo + 1, "as one undo step of the part window")
ok(not pe.cfg_panel.chip.isHidden() and "Driven by Design" in pe.cfg_panel.chip.text(), "the part window shows who drives its table")
pe.do_undo()
ok(float(pe.doc.cfg["cells"]["Tall"]["g:H"]) == 40.0, "Undo in the part window gives its value back")
PA.refresh(W, nP, "table")
n_undo = len(pe.undo)
ok(PA.refresh(W, nP, "table") is None and len(pe.undo) == n_undo, "a refresh that changes nothing leaves no undo step")
W.close_editors()
ok(W.editor_of(nP.id) is None, "(closed)")
update(nP)
ok(float(cell(nP, "Tall", "g:H")) == 41.0, "closed, the part has what the window had: the sheet's value")

# ---------------------------------------------------------------------------------------------------------------------------- tables: several, none, chosen
ok(ps.populate(W, nS, nP, name="Second", merge=False)[0], "a second part table goes into the same sheet")
ok(sorted(ps.sections_of(W, nS)) == ["Configurations", "Second"], "the sheet holds two")
ok(nP.data["table"]["section"] == "Second", "(populating chooses it)")
ps.choose(nP, None)
txt = PA.refresh(W, nP, "table")
ok(isinstance(txt, str) and "several" in txt and "Configurations" in txt and "Second" in txt, f"with no choice the part says which there are: {txt}")
ps.choose(nP, "Nothing")
txt = PA.refresh(W, nP, "table")
ok(isinstance(txt, str) and "no table called 'Nothing'" in txt, f"a table that is not there: {txt}")
ps.choose(nP, "second")
ok(PA.refresh(W, nP, "table") is None, "a table is found by its name whatever the case")
ps.choose(nP, "Configurations")
ok(PA.refresh(W, nP, "table") is None, "and the first one again")
nE = W.add_block("sheets", 360, 300, title="Empty")
nQ = W.add_block("part", 60, 300, title="Other plate", data={"doc": part_json()})
ok(W.scene.make_link(nE.id, "document", nQ.id, "table") is not None, "a sheet is wired in")
ok(P.status(nQ.id, "table") == wp.INCOMPLETE, f"a sheet block that holds nothing yet gives the part nothing to take ({P.status(nQ.id, 'table')})")
edit_sheet(nE, lambda wb: wb.set_input("Sheet1", 1, 1, "just notes"), make=True)
txt = PA.refresh(W, nQ, "table")
ok(isinstance(txt, str) and "no part table" in txt, f"the part says so: {txt}")
ok(doc_of(nQ).cfg.get("src") is None, "and is not changed")
done, failed = update(nQ)
ok(failed and P.status(nQ.id, "table") == wp.FAILED, "the cell says failed")
ok(ps.populate(W, nE, nQ)[0], "the empty sheet is filled from its part")
ok(P.status(nQ.id, "table") == wp.REFRESH, "and the part's cell says refresh")
done, failed = update(nQ)
ok(not failed and P.status(nQ.id, "table") == wp.OK and doc_of(nQ).cfg["src"]["block"] == "Empty", "which makes it ok again")
res = ps.populate(W, nE, nQ)
ok(res[0], "filling a sheet again merges into its table")
res = ps.populate(W, nP, nS)
ok(not res[0] and "from a Part block into a Sheets block" in res[1], f"the wrong way round is refused: {res[1]}")

# a part with something typed in a table that the sheet has: populate keeps what is typed
def at_value(wb):
    b = next(iter(pl.find_sections(wb).values()))
    wb.set_input(b.sheet, b.r1 + 10, 3, "11")


edit_sheet(nE, at_value)
ok(ps.populate(W, nE, nQ)[0] and section(nE)["rows"][0]["values"]["g:H"] == 11.0, "filling again leaves a value that was typed in the sheet")

# ---------------------------------------------------------------------------------------------------------------------------- the Sheets block is open: the table is written and read in its window
sw = W.open_cell(nS.id, "document")
ok(sw is not None and getattr(sw, "part_source", None) is not None, "the Sheets window of a block has the part source")
src = sw.part_source
ok([t for _i, t in src.parts()] == ["Plate"], "it knows the Part blocks the sheet is wired into")
ok(sw.act["part_from"].isEnabled() and sw.act["part_add"].isEnabled() and sw.act["part_select"].isEnabled() and sw.act["part_delete"].isEnabled(), "so the whole Part table group is on")
ok(src.part_for("Configurations") == nP.id and src.chosen(nP.id) == "Configurations", "the table belongs to the part that takes it")
ok("H" in src.names() and "sqrt" in src.names(), "and an equation in the table may use the part's names")
ok(any(k == "g:H" for k, _l, _g in src.candidates(nP.id)) and all(k != "g:H" for k, _l, _g in src.candidates(nP.id, exclude=["g:H"])), "the items the part offers for columns")
v0 = sw.wb.version
ok(ps.populate(W, nS, nP, name="Live", merge=False)[0], "a table is written into the sheet while its window is open")
ok("PartTable_Live" in pl.find_sections(sw.wb) and sw.wb.version > v0, "in the open workbook itself")
sw.wb.undo()
ok("PartTable_Live" not in pl.find_sections(sw.wb) and "PartTable_Configurations" in pl.find_sections(sw.wb), "as one undo step of the sheet")
ps.choose(nP, "Configurations")
b = pl.find_sections(sw.wb)["PartTable_Configurations"]
lay = pl._layout(sw.wb, b)
cH = pl._col_of(sw.wb, b, lay[0], "g:H")
sw.wb.set_input("Sheet1", lay[1] + 1, cH, "44")                       # typed in the open window, not yet saved anywhere
txt = PA.refresh(W, nP, "table")
ok(txt is None and float(cell(nP, "Tall", "g:H")) == 44.0, "a refresh reads the table from the open window, not from an old copy of the file")
# a row typed under the table in the open window becomes a configuration; its id is written into the open window
sw.wb.set_input("Sheet1", b.r2 + 1, b.c1 + 1, "Wide")
sw.wb.set_input("Sheet1", b.r2 + 1, cH, "15")
txt = PA.refresh(W, nP, "table")
b = pl.find_sections(sw.wb)["PartTable_Configurations"]
idc = sw.wb.value("Sheet1", b.r2, b.c1)
ok(txt is None and "Wide" in doc_of(nP).cfg["names"] and idc not in (None, ""), "a row typed in the open window is a configuration and its id is written into the window")
# the ribbon of the open window
b = pl.find_sections(sw.wb)["PartTable_Configurations"]
sw.grid.select(b.r1 + 1, b.c1 + 2)
n = sw.part_delete()
ok(n == "Configurations" and "PartTable_Configurations" not in pl.find_sections(sw.wb) and "PartTable_Second" in pl.find_sections(sw.wb), "Delete table in the open window takes that table off the sheet, not the other one")
sw.wb.undo()
ok("PartTable_Configurations" in pl.find_sections(sw.wb), "(and Undo gives it back)")
sw.grid.select(40, 1)
blk = sw.part_from((nP.id, "Fresh"))
ok(blk is not None and (blk.r1, blk.c1) == (40, 1) and nP.data["table"]["section"] == "Fresh", "From part writes a table at the cursor and tells the part to take it")
got = sw.part_add(["g:H"])
ok(got is None, "an item that is a column already adds nothing")
sec_fresh = pl.read_section(sw.wb, "PartTable_Fresh")
ok([r["name"] for r in sec_fresh["rows"]] == doc_of(nP).cfg["names"], "(the table has the part's configurations)")
ps.choose(nP, "Configurations")
W.close_editors()
update(nS)
ok(sorted(ps.sections_of(W, nS)) == ["Configurations", "Fresh", "Second"], "closing the window keeps what was done in it")

# ---------------------------------------------------------------------------------------------------------------------------- units: a column in inches is taken in mm
def units_in(wb):
    b = pl.find_sections(wb)["PartTable_Configurations"]
    lay = pl._layout(wb, b)
    cH = pl._col_of(wb, b, lay[0], "g:H")
    wb.set_input("Sheet1", lay[0]["unit"], cH, "in")
    wb.set_input("Sheet1", lay[0]["min"], cH, "0.2")
    wb.set_input("Sheet1", lay[0]["max"], cH, "3")
    wb.set_input("Sheet1", lay[1], cH, "1")
    wb.set_input("Sheet1", lay[1] + 1, cH, "2")


edit_sheet(nS, units_in)
ps.choose(nP, "Configurations")
txt = PA.refresh(W, nP, "table")
ok(txt is None and float(cell(nP, "Default", "g:H")) == 25.4 and float(cell(nP, "Tall", "g:H")) == 50.8, "a column declared in inches gives the part millimetres (1 in = 25.4 mm)")
ok(doc_of(nP).cfg["decl"]["g:H"]["unit"] == "mm" and abs(doc_of(nP).cfg["decl"]["g:H"]["hi"] - 76.2) < 1e-9, "the part keeps its declaration in millimetres")
edit_sheet(nS, lambda wb: wb.set_input("Sheet1", 12, 3, "5"))
txt = PA.refresh(W, nP, "table")
ok(txt is None and float(cell(nP, "Tall", "g:H")) == 50.8, "5 in is above the 3 in limit: refused, the part keeps its value")
edit_sheet(nS, lambda wb: (wb.set_input("Sheet1", 12, 3, "2"), wb.set_input("Sheet1", pl._layout(wb, pl.find_sections(wb)["PartTable_Configurations"])[0]["unit"], 3, "mm")))
PA.refresh(W, nP, "table")

# ---------------------------------------------------------------------------------------------------------------------------- double-click
sheet_open = W.open_cell(nP.id, "table")
ok(sheet_open is not None and W.editor_of(nS.id) is sheet_open and W.editor_of(nP.id) is None, "a double-click on the Sheets table cell of a part opens the sheet that is wired into it")
W.close_editors()
part_open = W.open_cell(nP.id, "name")
ok(part_open is not None and W.editor_of(nP.id) is part_open and W.editor_of(nS.id) is None, "a double-click on the name opens the part, as before")
W.close_editors()
part_open = W.open_cell(nP.id, "head")
ok(part_open is not None and W.editor_of(nP.id) is part_open, "(so does the top row)")
W.close_editors()
nLone = W.add_block("part", 400, 640, title="Lone", data={"doc": part_json()})
NOTES = []
old_say = W.say
W.say = lambda t_: NOTES.append(t_)
ok(W.open_cell(nLone.id, "table") is None and any("no Sheets block is wired" in t_ for t_ in NOTES), "with nothing wired the cell says what to do")
W.say = old_say
W.delete_block(nLone.id) if hasattr(W, "delete_block") else None
sw_name = W.open_cell(nS.id, "name")
ok(sw_name is not None and W.editor_of(nS.id) is not None, "a double-click on the name of a Sheets block opens it, as before")
W.close_editors()

# ---------------------------------------------------------------------------------------------------------------------------- the wire is removed
k = P.incoming_all(nQ.id, "table")[0]
vals = copy.deepcopy(doc_of(nQ).cfg["cells"])
W.scene.remove_link(k)
d = doc_of(nQ)
ok(d.cfg.get("src") is None, "removing the wire gives the table back to the part")
ok(d.cfg["cells"] == vals, "with the values it had")
d.cfg_set_cell("Tall", "g:H", 33)
d.cfg_rename("Tall", "T2")
ok("T2" in d.cfg["names"], "and the part can change its table again")
ok(P.status(nQ.id, "table") == wp.OK, "(the cell is ok with nothing wired)")

# ---------------------------------------------------------------------------------------------------------------------------- the project keeps it
update(nP)
ok(P.status(nP.id, "table") == wp.OK, f"(the part is up to date before it is saved: {P.status(nP.id, 'table')})")
text = P.dumps()
P2 = wp.Project.loads(text)
n2 = P2.nodes[nP.id]
ok(n2.data["table"] == nP.data["table"] and n2.data["doc"]["cfg"]["src"] == nP.data["doc"]["cfg"]["src"], "saved and read again: the chosen table and what drives the part are there")
ok([x.a for x in P2.incoming_all(nP.id, "table")] == [nS.id], "and the wire")
ok(P2.status(nP.id, "table") == wp.OK, f"nothing is waiting to be refreshed ({P2.status(nP.id, 'table')})")
d = pm.Document.from_json(json.dumps(n2.data["doc"]))
ok(d.cfg["names"] == doc_of(nP).cfg["names"] and d.cfg["cells"] == doc_of(nP).cfg["cells"], "the configurations are the same")
# a part saved on its own: configurations, values, declarations - no sheet needed
p = os.path.join(T, "plate.gpd")
open(p, "w").write(doc_of(nP).to_json())
own = pm.Document.from_json(open(p).read())
ok(own.cfg["names"] == doc_of(nP).cfg["names"] and own.cfg.get("decl") and own.cfg["src"]["owner"] == "sheet", "a part saved on its own keeps its configurations, its declarations and what its table came from")
own.cfg_apply("Tall")
own.rebuild()
ok(own.cfg["active"] == "Tall" and abs(own.solid.bounding_box().size.Z - float(own.cfg["cells"]["Tall"]["g:H"])) < 1e-6, "(and opens, and builds)")
nS3 = W.add_block("sheets", 360, 520, title="Again")
ok(ps.populate(W, nS3, nP)[0] and [r["name"] for r in section(nS3)["rows"]] == doc_of(nP).cfg["names"], "put in the workbench with a new sheet, the part fills the sheet's table again, the same configurations")
ok([r["id"] for r in section(nS3)["rows"]] == [doc_of(nP).cfg["ids"].get(n) or r["id"] for n, r in zip(doc_of(nP).cfg["names"], section(nS3)["rows"])], "with the same ids")

# an old project: a part with no table at all is as it was
nO = W.add_block("part", 60, 520, title="Old plate", data={"doc": json.loads(pm.Document().to_json())})
ok(P.status(nO.id, "table") == wp.OK and P.status(nO.id, "geometry") in (wp.OK, wp.INCOMPLETE), "a part without a table is as it always was")

print()
print("FAILS:", len(FAILS))
for f in FAILS:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if FAILS else 0)
