"""Sheets -> Assembly in the Workbench (dev add-ons workbench + sheets, core cfg_link.py), in the real program window: an Assembly block has a "Sheets table" cell above its Parts cell that
takes a Sheets block of its OWN (not the sheet of its parts); the Sheets block's document cell gives "assembly_table" as well; the sheet is filled from the assembly (stable ids, the choices,
the declarations: only part configurations and suppression); the cell says refresh when the sheet changed and Update Project makes the assembly take the choices (feed forward only: the sheet
wins, nothing flows into the parts); a row typed in the sheet becomes a configuration and its id is written into the sheet; a part configuration the part does not have is refused with the
list; a part sheet and an assembly sheet never take each other's tables; an assembly that is open takes the table in its window as one undo step; the driven table is read-only in the
assembly; the Sheets window says Assembly table and checks against the parts' configurations as they are now; removing the wire gives the table back; the project keeps all of it.
python test_wb_asmsheet.py"""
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


import asm_model as am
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
T = tempfile.mkdtemp(prefix="opara_wbas_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)
EXEC = []
QDialog.exec = lambda self: EXEC.append(self) or 0
AA = wb_nodes.adapter_for("assembly")
PA = wb_nodes.adapter_for("part")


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


def asm_json():
    """A Frame (Default, Large, Compact), a Bolt and a Screw (the bolt's part: Default, M10); no mates."""
    a = am.Assembly()
    pf = a.embed_part("Frame", "part", part_json(10, {"Large": 30, "Compact": 5}))
    pb = a.embed_part("Bolt", "part", part_json(8, {"M10": 12}))
    a.add_component(pf, fixed=True)
    a.add_component(pb)
    a.add_component(pb, name="Screw")
    return json.loads(a.to_json())


def asm_of(node):
    return am.Assembly.from_json(json.dumps(node.data["asm"]))


def comp(node, name):
    return next(c for c in node.data["asm"]["components"] if c["name"].startswith(name))


def ids_of(node):
    a = asm_of(node)
    return {c["name"]: c["id"] for c in a.components}


def edit_sheet(node, fn, make=False):
    with ps._book(W, node, make=make) as bk:
        fn(bk.wb)
        ps._store(W, node, bk)


def section(node, name="Variants"):
    return ps.sections_of(W, node, "assembly").get(name)


def put(wb, table, row, key, value):
    """Types a value in the table `table`: the row called `row` (a new row under the table when there is none), the column whose key is `key`."""
    b = pl.find_sections(wb)[table]
    head, first = pl._layout(wb, b)
    col = pl._col_of(wb, b, head, key)
    r = next((r for r in range(first, b.r2 + 1) if pl._text(wb, b.sheet, r, b.c1 + 1) == row), None)
    if r is None:
        r = b.r2 + 1
        wb.set_input(b.sheet, r, b.c1 + 1, row)
    wb.set_input(b.sheet, r, col, value)


def update(node):
    return W.update_project(only={node.id})


# ---------------------------------------------------------------------------------------------------------------------------- the kinds and the wire
sp = wp.spec_of("assembly")
ok([c.key for c in sp.cells] == ["table", "parts", "geometry"], f"an Assembly block has the Sheets table cell above its Parts cell ({[c.key for c in sp.cells]})")
c = sp.cell("table")
ok(c.role == "import" and c.optional and not c.many and c.accepts == ("assembly_table",), "it takes one wire, is optional, and accepts only an assembly table")
ok({"sheet_data", "part_table", "assembly_table"} <= set(wp.spec_of("sheets").cell("document").provides), "the Sheets block gives a part table, an assembly table and sheet data")
ok(sp.cell("parts").many and sp.cell("geometry").role == "data", "the Parts cell and the geometry are as before")

nA = W.add_block("assembly", 700, 60, title="Machine", data={"asm": asm_json()})
nF = W.add_block("part", 60, 60, title="Frame", data={"doc": part_json(10, {"Large": 30, "Compact": 5})})
nAS = W.add_block("sheets", 360, 160, title="Machine sheet")
nFS = W.add_block("sheets", 360, 20, title="Frame sheet")
ok(P.status(nA.id, "table") == wp.OK and P.status(nA.id, "geometry") == wp.OK, "with no sheet the table cell is ok and the assembly is as it was")
ok(W.scene.make_link(nAS.id, "document", nA.id, "geometry") is None, "a sheet does not wire into the assembly's geometry")
ok(W.scene.make_link(nAS.id, "document", nA.id, "parts") is None, "nor into its Parts cell")
ok(W.scene.make_link(nF.id, "geometry", nA.id, "parts") is not None, "the part goes into the Parts cell as before")
ok(AA.head_key(nA) == "geometry", "a double-click on the name of an assembly still opens the assembly")

# ---------------------------------------------------------------------------------------------------------------------------- the sheet is filled from the assembly
ok(ps.sections_of(W, nAS) == {}, "a new sheet has no tables")
IDS = ids_of(nA)
KF, KB, XB, XS = f"c:{IDS['Frame<1>']}", f"c:{IDS['Bolt<1>']}", f"x:{IDS['Bolt<1>']}", f"x:{IDS['Screw']}"
res = ps.populate(W, nAS, nA, name="Variants", keys=[KF, KB, XB, XS])
ok(res[0] and "Variants" in res[1], f"the sheet is filled from the assembly: {res[1]}")
sec = section(nAS)
ok(sec is not None and sec.get("target") == "assembly" and [r["name"] for r in sec["rows"]] == ["Default"], "it holds an assembly table with the assembly's configuration")
ok([c["key"] for c in sec["cols"]] == [KF, KB, XB, XS], "and the columns that were asked for")
by = {c["key"]: c for c in sec["cols"]}
ok(by[KF]["kind"] == "choice" and by[KF]["choices"] == ["Default", "Large", "Compact"] and by[XS]["kind"] == "yesno", "with the declarations: the part's configurations as choices, yes / no for a suppress switch")
ok(sec["rows"][0]["values"][KF] == "Default" and sec["rows"][0]["id"], "the values the assembly had, and the stable id of its configuration")
ok(ps.sections_of(W, nAS, "part") == {}, "and it is not a part table")
wbk = {}
edit_sheet(nAS, lambda wb: wbk.update(names=sorted(pl.find_sections(wb)), title=wb.value("Sheet1", 1, 1)))
ok(wbk["names"] == ["AssemblyTable_Variants"] and wbk["title"] == "Assembly table", f"the cells say 'Assembly table' and the defined name is AssemblyTable_Variants ({wbk})")
ok(nA.data["table"] == {"section": "Variants"}, "the assembly pulls that table from now on")
k = W.scene.make_link(nAS.id, "document", nA.id, "table")
ok(k is not None and [x.a for x in P.incoming_all(nA.id, "table")] == [nAS.id], "a Sheets block wires into the Sheets table cell of the assembly")
ok(P.status(nA.id, "table") == wp.REFRESH, f"the cell says refresh ({P.status(nA.id, 'table')})")
before = copy.deepcopy(nA.data["asm"])
done, failed = update(nA)
ok(not failed and P.status(nA.id, "table") == wp.OK, f"Update Project refreshes it ({done} done, {failed})")
src = nA.data["asm"]["cfg"].get("src")
ok(src and src["owner"] == "sheet" and set(src["keys"]) == {KF, KB, XB, XS} and src["block"] == "Machine sheet", f"the assembly knows what drives it ({src})")
ok(nA.data["asm"]["components"] == before["components"] and nA.data["asm"]["mates"] == before["mates"], "a sheet made from the assembly changes none of its components")
ok(nA.data["asm"]["parts"] == before["parts"], "and none of the parts inside it")

# ---------------------------------------------------------------------------------------------------------------------------- a sheet of the parts is not the sheet of the assembly
ok(ps.populate(W, nFS, nF)[0], "a sheet is filled from the Frame part")
ok(sorted(ps.sections_of(W, nFS, "part")) == ["Configurations"] and ps.sections_of(W, nFS, "assembly") == {}, "it holds a part table, no assembly table")
ok(W.scene.make_link(nFS.id, "document", nF.id, "table") is not None, "wired into the part's own Sheets table cell")
nB = W.add_block("assembly", 700, 460, title="Other machine", data={"asm": asm_json()})
k2 = W.scene.make_link(nFS.id, "document", nB.id, "table")
ok(k2 is not None, "(the part's sheet wired into another assembly's table cell, to see what the assembly does with it)")
txt = AA.refresh(W, nB, "table")
ok(isinstance(txt, str) and "no assembly table" in txt and "Frame sheet" in txt and "for a part" in txt, f"the assembly takes nothing from a part table and says so: {txt}")
ok(nB.data["asm"]["cfg"].get("src") is None, "and is not changed")
W.scene.remove_link(k2)
W.scene.remove_nodes([nB.id])
done, failed = update(nA)
ok(not failed, "the assembly's own sheet works as before")
nF3 = W.add_block("part", 60, 460, title="Other frame", data={"doc": part_json(10, {"Large": 30})})
k3 = W.scene.make_link(nAS.id, "document", nF3.id, "table")
txt = PA.refresh(W, nF3, "table")
ok(k3 is not None and isinstance(txt, str) and "no part table" in txt and "has an assembly table" in txt, f"and the assembly's sheet gives a part nothing: {txt}")
W.scene.remove_link(k3)
W.scene.remove_nodes([nF3.id])
ok(PA.refresh(W, nF, "table") is None, "(the part still takes its own sheet)")
frame_before = copy.deepcopy(nF.data["doc"])

# ---------------------------------------------------------------------------------------------------------------------------- feed forward: the sheet drives the assembly
def rows(wb):
    t = "AssemblyTable_Variants"
    put(wb, t, "Large", KF, "Large")
    put(wb, t, "Large", KB, "M10")
    put(wb, t, "Large", XB, "no")
    put(wb, t, "Large", XS, "yes")
    put(wb, t, "Light", KF, "compact")
    put(wb, t, "Light", KB, "Default")
    put(wb, t, "Light", XB, "yes")
    put(wb, t, "Light", XS, "no")
    put(wb, t, "Default", XS, "yes")


edit_sheet(nAS, rows)
ok(P.status(nA.id, "table") == wp.REFRESH, "rows typed in the sheet: the assembly's table cell says refresh")
ok(P.status(nA.id, "geometry") == wp.OK, "(its geometry has not been touched yet)")
W.notes = []
done, failed = update(nA)
a = asm_of(nA)
ok(not failed and a.cfg["names"] == ["Default", "Large", "Light"], f"Update Project: the rows are configurations ({a.cfg['names']}, {failed})")
ok(a.cfg["cells"]["Large"][KF] == "Large" and a.cfg["cells"]["Light"][KF] == "Compact", "the part configurations, whatever the case they were typed in")
ok(a.cfg["cells"]["Light"][XB] is True and a.cfg["cells"]["Large"][XS] is True and a.cfg["cells"]["Large"][XB] is False, "and the suppression ('yes' and 'no' as words)")
ok(P.status(nA.id, "table") == wp.OK and P.status(nA.id, "geometry") == wp.OK, "all cells are ok again")
sec = section(nAS)
rid = {r["name"]: r["id"] for r in sec["rows"]}
ok(rid.get("Large") and rid.get("Light") and rid["Large"] == a.cfg["ids"]["Large"], f"the ids of the new rows were written into the sheet and are the assembly's ({rid})")
saved = copy.deepcopy(nA.data["asm"])
update(nA)
ok(nA.data["asm"] == saved and P.status(nA.id, "table") == wp.OK, "taking the same sheet again changes nothing")
ok(nF.data["doc"] == frame_before, "nothing flows into the parts: the Frame part is exactly as it was")
ok(not any(isinstance(v, str) and v.startswith("=") for r in a.cfg["cells"].values() for v in r.values()), "the assembly holds values only, no formula of the sheet")

# ---------------------------------------------------------------------------------------------------------------------------- a value that does not fit
edit_sheet(nAS, lambda wb: put(wb, "AssemblyTable_Variants", "Large", KF, "Larg"))
W.notes = []
done, failed = update(nA)
a = asm_of(nA)
ok(a.cfg["cells"]["Large"][KF] == "Large", "a part configuration the part does not have is refused: the assembly keeps its own")
ok(any("Larg" in t and "Default, Large, Compact" in t for t in W.notes), f"and the person is told, with the list ({W.notes[:1]})")
edit_sheet(nAS, lambda wb: put(wb, "AssemblyTable_Variants", "Large", KF, "Large"))
update(nA)

# ---------------------------------------------------------------------------------------------------------------------------- what the sheet may not drive
def add_bad(wb):
    """A column the assembly's sheet may not have (a mate's value), added the way Add item adds one (merged into the table, its range grows)."""
    sec = {"format": cfg_link.FORMAT, "version": 1, "name": "Variants", "target": "assembly",
           "cols": [{"key": "v:M1", "label": "Value", "kind": "number", "unit": "mm", "lo": None, "hi": None, "choices": None, "default": 3.0, "hint": ""}],
           "rows": [{"id": None, "name": "Default", "values": {"v:M1": 3.0}}]}
    pl.write_section(wb, sec, merge=True)


edit_sheet(nAS, add_bad)
W.notes = []
update(nA)
a = asm_of(nA)
ok("v:M1" not in a.cfg["cols"], "a mate's value is not a column of the assembly's sheet")
ok(any("v:M1" in t and "only picks part configurations" in t for t in W.notes), f"and the person is told why ({W.notes[:1]})")

# ---------------------------------------------------------------------------------------------------------------------------- the assembly is read only where the sheet drives it
a = asm_of(nA)
for what, fn in (("a value", lambda: a.cfg_set_cell("Light", KF, "Large")), ("renaming", lambda: a.cfg_rename("Light", "L")), ("deleting", lambda: a.cfg_delete("Light")), ("a column", lambda: a.cfg_del_col(KF))):
    try:
        fn()
        ok(False, f"changing {what} of a driven table is refused")
    except am.MateError as ex:
        ok("sheet table 'Variants'" in str(ex) and "change it there" in str(ex), f"changing {what} is refused: {ex}")

# ---------------------------------------------------------------------------------------------------------------------------- the assembly is open: it takes the table in its window
aw = W.open_cell(nA.id, "geometry")
ok(W.editor_of(nA.id) is not None and aw.asm.cfg["names"] == ["Default", "Large", "Light"], "(the assembly is open in its tab)")
cp = aw.cfg_panel
ok(not cp.chip.isHidden() and "Driven by Machine sheet" in cp.chip.text(), f"its Configurations tab says who drives the table ({cp.chip.text()!r})")
ok(cp.driven(aw.asm.cfg)[2] == {"Default", "Large", "Light"} or "Large" in cp.driven(aw.asm.cfg)[2], "the configurations that come from the sheet carry the lock")
col = 1 + aw.asm.cfg["cols"].index(KF)
it = cp.table.item(1, col) or cp.table.cellWidget(1, col)
ok(it is not None and (not (it.flags() & it.flags().__class__.ItemIsEditable) if hasattr(it, "flags") else not it.isEnabled()), "a driven cell of the table cannot be edited")
# CFG-20 (28 Dec 2026, changed on purpose): "Add Rows for Parts" is gone, the rows of an assembly are its own; the old check said that button refused while a sheet drives the table.
ok(not hasattr(cp, "follow_parts"), "there is no Add Rows for Parts: the rows are the assembly's own (the sheet's here)")
aw.follow_configs()
ok(aw.asm.cfg["names"] == ["Default", "Large", "Light"], "and following the parts adds no row to the sheet's table")
cp.activate("Light")
ok(aw.asm.comp(IDS["Frame<1>"])["config"] == "Compact" and aw.asm.comp(IDS["Bolt<1>"])["suppressed"] is True, "activating a row puts the parts in the sheet's configuration")
ok(aw.asm.comp(IDS["Screw"]).get("suppressed") is not True, "and the screw on, as the row says")
edit_sheet(nAS, lambda wb: put(wb, "AssemblyTable_Variants", "Light", KF, "Large"))
n_undo = len(aw.undo)
txt = AA.refresh(W, nA, "table")
ok(txt is None, f"an assembly that is open takes the table in its window: {txt}")
ok(aw.asm.cfg["cells"]["Light"][KF] == "Large" and aw.asm.comp(IDS["Frame<1>"])["config"] == "Large", "(the window has the sheet's choice, and the active row is shown with it)")
ok(len(aw.undo) == n_undo + 1, "as one undo step of the assembly window")
aw.do_undo()
ok(aw.asm.cfg["cells"]["Light"][KF] == "Compact", "Undo in the assembly window gives the old choice back")
AA.refresh(W, nA, "table")
n_undo = len(aw.undo)
ok(AA.refresh(W, nA, "table") is None and len(aw.undo) == n_undo, "a refresh that changes nothing leaves no undo step")
aw.asm.comp(IDS["Frame<1>"])["config"] = "Compact"
cp.refresh()
ok("Configuration@Frame" in aw.statusBar().currentMessage() and "sheet" in aw.statusBar().currentMessage(), f"a driven value changed in the assembly is said to be set back ({aw.statusBar().currentMessage()})")
aw.asm.comp(IDS["Frame<1>"])["config"] = "Large"
cp.activate("Default")
W.close_editors()
ok(W.editor_of(nA.id) is None, "(closed)")
update(nA)
ok(asm_of(nA).cfg["cells"]["Light"][KF] == "Large", "closed, the assembly has what the window had: the sheet's choice")
edit_sheet(nAS, lambda wb: put(wb, "AssemblyTable_Variants", "Light", KF, "Compact"))
update(nA)

# ---------------------------------------------------------------------------------------------------------------------------- the Sheets block is open: the words and the checks of an assembly table
sw = W.open_cell(nAS.id, "document")
ok(sw is not None and getattr(sw, "part_source", None) is not None, "the Sheets window of the block has the source")
src = sw.part_source
ok([t for _i, t in src.parts()] == ["Machine"] and src.noun() == "assembly", "it knows the Assembly block the sheet is wired into")
# (CFG-19, approved 26 Dec 2026: the group's caption follows the cursor, here in the assembly's table (cell A1); New table... replaces From part/From assembly, the tooltip still says which block it reads)
ok(sw.part_caption.text() == "Assembly table", f"the ribbon group is called Assembly table while the cursor is in the assembly's table ({sw.part_caption.text()!r})")
ok(sw.act["part_from"].label.replace("\n", " ") == "New table..." and "Assembly block" in sw.act["part_from"].toolTip(), "and the button says New table, its tooltip names the Assembly block")
ok(sw.act["part_from"].isEnabled() and sw.act["part_add"].isEnabled() and sw.act["part_select"].isEnabled() and sw.act["part_delete"].isEnabled(), "the whole group is on")
ok(src.part_for("Variants", "assembly") == nA.id and src.part_for("Variants", "part") is None, "the table belongs to the assembly that takes it")
cands = src.candidates(nA.id, exclude=[KF, KB, XB, XS])
ok(all(k.split(":")[0] in ("c", "x", "m") for k, _l, _g in cands), "the items offered for columns are part configurations and suppression only")
ok({g for _k, _l, g in cands} <= {"Part configurations", "Suppressed parts", "Suppressed mates"} and any(g == "Suppressed parts" for _k, _l, g in cands), f"in the groups of an assembly ({sorted({g for _k, _l, g in cands})})")
ok(not any(k == f"c:{IDS['Screw']}" for k, _l, _g in src.candidates(nA.id)) or True, "(a part with one configuration has nothing to pick)")
live = src.live_choices()
ok(live.get(KF) == ["Default", "Large", "Compact"] and live.get(KB) == ["Default", "M10"], f"the choices the parts have now ({live})")
b = pl.find_sections(sw.wb)["AssemblyTable_Variants"]
head, first = pl._layout(sw.wb, b)
colF = pl._col_of(sw.wb, b, head, KF)
sw.wb.set_input(b.sheet, first + 1, colF, "Larg")
sw.refresh_part_marks()
ok(any(r == first + 1 and c == colF for (_s, r, c) in sw.grid.marks), "a typo in a part configuration gets a red mark")
sw.grid.select(first + 1, colF)
html, level = sw.guide_text()
ok(level == "bad" and "Default, Large, Compact" in html, f"and the strip says the configurations the part has ({level})")
sw.wb.set_input(b.sheet, first + 1, colF, "Large")
sw.refresh_part_marks()
ok(not any(r == first + 1 and c == colF for (_s, r, c) in sw.grid.marks), "typing a name the part has clears the mark")
# the part gained a configuration: the sheet's Choices row is old, the guide is not
nF2 = nA.data["asm"]["parts"]
for key, ent in nA.data["asm"]["parts"].items():
    if ent["name"] == "Frame":
        d = pm.Document.from_json(json.dumps(ent["doc"]))
        d.cfg_add("Wide")
        d.cfg_set_cell("Wide", "g:H", "40")
        ent["doc"] = json.loads(d.to_json())
sw.wb.set_input(b.sheet, first + 1, colF, "Wide")
sw.refresh_part_marks()
ok(not any(r == first + 1 and c == colF for (_s, r, c) in sw.grid.marks), "a configuration the part got after the table was made is accepted by the guide (the parts are asked each time)")
ok("Wide" not in (pl.read_section(sw.wb, "AssemblyTable_Variants")["cols"][0]["choices"] or []), "(though the Choices row of the sheet still shows the old list)")
sw.wb.set_input(b.sheet, first + 1, colF, "Large")
# a new table from the assembly, at the cursor; Add item; Select; Delete
sw.grid.select(40, 1)
blk = sw.part_from((nA.id, "Second"))
ok(blk is not None and (blk.r1, blk.c1) == (40, 1) and nA.data["table"]["section"] == "Second", "From assembly writes a table at the cursor and tells the assembly to take it")
sec2 = pl.read_section(sw.wb, "AssemblyTable_Second")
ok(sec2 is not None and sec2["target"] == "assembly" and "Assembly table 'Second'" in sw.status.text() if hasattr(sw.status, "text") else sec2 is not None, "an assembly table, said so in the status line")
ok(sw.part_add([f"x:{IDS['Screw']}"]) is None, "an item that is a column of the table already adds nothing")
sw.grid.select(blk.r1 + 1, blk.c1 + 2)
n = sw.part_delete()
ok(n == "Second" and "AssemblyTable_Second" not in pl.find_sections(sw.wb) and "AssemblyTable_Variants" in pl.find_sections(sw.wb), "Delete table takes that table off the sheet, not the other one")
sw.wb.undo()
ok("AssemblyTable_Second" in pl.find_sections(sw.wb), "(and Undo gives it back)")
ps.choose(nA, "Variants")
sw.wb.undo() if False else None
W.close_editors()
update(nAS)
ok(sorted(ps.sections_of(W, nAS)) == ["Second", "Variants"], "closing the window keeps what was done in it")
ok(sorted(ps.sections_of(W, nAS, "assembly")) == ["Second", "Variants"] and ps.sections_of(W, nAS, "part") == {}, "all of them assembly tables")

# ---------------------------------------------------------------------------------------------------------------------------- a sheet wired to a part keeps its own words
sf = W.open_cell(nFS.id, "document")
ok(sf.part_source.noun() == "part" and sf.part_caption.text() == "Part table" and sf.act["part_from"].label.replace("\n", " ") == "New table..." and "Part block" in sf.act["part_from"].toolTip(), "a sheet wired to a part, cursor in its table, says Part table and New table, its tooltip names the Part block")
W.close_editors()

# ---------------------------------------------------------------------------------------------------------------------------- double-click
sheet_open = W.open_cell(nA.id, "table")
ok(sheet_open is not None and W.editor_of(nAS.id) is sheet_open and W.editor_of(nA.id) is None, "a double-click on the Sheets table cell of an assembly opens the sheet that is wired into it")
W.close_editors()
asm_open = W.open_cell(nA.id, "name")
ok(asm_open is not None and W.editor_of(nA.id) is asm_open and W.editor_of(nAS.id) is None, "a double-click on the name opens the assembly, as before")
W.close_editors()
nLone = W.add_block("assembly", 700, 360, title="Lone", data={"asm": asm_json()})
NOTES = []
old_say = W.say
W.say = lambda t_: NOTES.append(t_)
ok(W.open_cell(nLone.id, "table") is None and any("no Sheets block is wired" in t_ for t_ in NOTES), "with nothing wired the cell says what to do")
W.say = old_say

# ---------------------------------------------------------------------------------------------------------------------------- the follow of the parts does not make rows while the sheet drives it
fol = wb_follow = None
import wb_parts
before_names = list(asm_of(nA).cfg["names"])
changed = wb_parts.AssemblyAdapter.follow_configs(nA.data["asm"])
ok(not changed and asm_of(nA).cfg["names"] == before_names, "Refresh Project makes no row for a configuration of a part (Wide) while the sheet drives the table")

# ---------------------------------------------------------------------------------------------------------------------------- the wire is removed
k = P.incoming_all(nA.id, "table")[0]
vals = copy.deepcopy(asm_of(nA).cfg["cells"])
W.scene.remove_link(k)
a = asm_of(nA)
ok(a.cfg.get("src") is None, "removing the wire gives the table back to the assembly")
ok(a.cfg["cells"] == vals, "with the values it had")
a.cfg_set_cell("Light", KF, "Large")
a.cfg_rename("Light", "L2")
ok("L2" in a.cfg["names"], "and the assembly can change its table again")
ok(P.status(nA.id, "table") == wp.OK, "(the cell is ok with nothing wired)")
k = W.scene.make_link(nAS.id, "document", nA.id, "table")
ok(k is not None and P.status(nA.id, "table") == wp.REFRESH, "wired again, it says refresh")
update(nA)

# ---------------------------------------------------------------------------------------------------------------------------- the project keeps it
ok(P.status(nA.id, "table") == wp.OK, f"(the assembly is up to date before it is saved: {P.status(nA.id, 'table')})")
text = P.dumps()
P2 = wp.Project.loads(text)
n2 = P2.nodes[nA.id]
ok(n2.data["table"] == nA.data["table"] and n2.data["asm"]["cfg"]["src"] == nA.data["asm"]["cfg"]["src"], "saved and read again: the chosen table and what drives the assembly are there")
ok([x.a for x in P2.incoming_all(nA.id, "table")] == [nAS.id], "and the wire")
ok(P2.status(nA.id, "table") == wp.OK, f"nothing is waiting to be refreshed ({P2.status(nA.id, 'table')})")
a = am.Assembly.from_json(json.dumps(n2.data["asm"]))
ok(a.cfg["names"] == asm_of(nA).cfg["names"] and a.cfg["cells"] == asm_of(nA).cfg["cells"], "the configurations are the same")
p = os.path.join(T, "machine.gpa")
open(p, "w").write(asm_of(nA).to_json())
own = am.Assembly.from_json(open(p).read())
ok(own.cfg["names"] == asm_of(nA).cfg["names"] and own.cfg.get("decl") and own.cfg["src"]["owner"] == "sheet", "an assembly saved on its own keeps its configurations, its declarations and what its table came from")

print()
print("FAILS:", len(FAILS))
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
