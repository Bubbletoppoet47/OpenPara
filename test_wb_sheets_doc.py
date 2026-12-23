"""Sheets -> Document in the Workbench (dev add-ons workbench + sheets + documents) in the real program window: the Document cell of a Sheets block gives "sheet_data", the Document block
has a Sheets data input cell (any number of wires, optional), only a Sheets block wired into it can be taken from, the window of the Document block puts a named range in as a table and
a chart in as a picture that FOLLOW the sheet, the cell says refresh when the sheet changed, and Update Project writes them again - in the open window as ONE undo step, in a document
that is closed in the file - and only what changed.  A name that is gone is left and said; the links survive saving and opening the project; a project from before the cell existed
still opens; a Document tab of its own is as it was.   python test_wb_sheets_doc.py"""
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
for n in ("workbench", "sheets", "documents"):
    shutil.copytree(os.path.join(HERE, "dev_addons", n), os.path.join(DEV, n), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtTest import QTest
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


import dc_file as F
import dc_model as M
import gpd_app
import sh_book
import sh_chart
import sh_deps
import sh_presets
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
T = tempfile.mkdtemp(prefix="opara_wbsd_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)
EXEC = []
QDialog.exec = lambda self: EXEC.append(self) or 0
P = W.project
HAVE_CHARTS = sh_deps.matplotlib() is not None
KEEP = []                                                              # (a window that is dropped while it is shown aborts at the end: they are kept and the process ends with os._exit)


def item(n):
    return W.scene.items_by_id[n.id]


def make_book(path, qty=10, rows=3, name="Prices", chart=True):
    """A workbook: a table of `rows` rows (the numbers move with qty), a named range `name` round it, a chart of the two number columns."""
    wb = sh_book.Workbook()
    data = [["Part", "Qty", "Price"]] + [[f"P{i}", qty + i, round(0.25 - 0.01 * i, 2)] for i in range(rows)]
    for i, row in enumerate(data, 1):
        for j, v in enumerate(row, 1):
            wb.set_input("Sheet1", i, j, str(v))
    wb.set_style("Sheet1", (1, 1, 1, 3), bold=True, bg="#cfe3fb")
    if name:
        wb.set_name(name, f"=Sheet1!$A$1:$C${rows + 1}")
    if chart and HAVE_CHARTS:
        s = wb.get_sheet("Sheet1")
        ch = sh_chart.from_rects(wb, "Sheet1", [(1, 2, rows + 1, 3)], s.charts, sh_presets.get(sh_presets.default_name()))
        ch["title"] = "Qty and price"
        s.charts.append(ch)
    wb.save(path)


def put_sheet(node, **kw):
    """The block `node` keeps a workbook (as it would after its window was used)."""
    f = os.path.join(T, f"book_{node.id}.opsheet")
    make_book(f, **kw)
    node.data["file"] = wp.pack_file(f)
    P.set_ready(node.id, "document", True)
    P.touch(node.id, "document")


def doc_of(node):
    """The document that the Document block holds, read from the bytes in the project."""
    d = os.path.join(T, "peek_" + node.id)
    shutil.rmtree(d, ignore_errors=True)
    wp.unpack_file(node.data["file"], d, "peek.opdoc")
    return F.load(os.path.join(d, "peek.opdoc"))


def tables(op):
    return [b for b in op.doc["blocks"] if b["kind"] == "table"]


def figures(op):
    return [b for b in op.doc["blocks"] if b["kind"] == "figure"]


def cell_text(b, r, c):
    for x in b["cells"]:
        if x["r"] == r and x["c"] == c:
            return M.runs_text(x.get("runs"))
    return None


def norm(blocks):
    return [{k: v for k, v in b.items() if not (k == "id" and b["kind"] == "paragraph")} for b in blocks]


def status(n, key):
    return P.status(n.id, key)


# ------------------------------------------------------------------------------------------------------------------------------ the kinds
sd = wp.spec_of("document")
ok([c.key for c in sd.cells] == ["sheets", "document"], f"a Document block has the Sheets data cell above its document ({[c.key for c in sd.cells]})")
c = sd.cell("sheets")
ok(c.role == "import" and c.accepts == ("sheet_data",) and c.many and c.optional and not c.needs_link, "the cell takes the kind 'sheet_data', any number of wires, and none are needed")
ok(wp.spec_of("sheets").cell("document").provides == ("sheet_data", "part_table", "assembly_table") and wp.spec_of("sheets").cell("studies").provides == (), "the Document cell of a Sheets block gives 'sheet_data', 'part_table' and 'assembly_table' (its Study Results cell gives nothing)")
ok(sd.standalone == ".opdoc" and wp.KINDS["document"].group == "Component Tools", "a Document block is still saved as an .opdoc and is a Component Tool")
ok(isinstance(wb_nodes.adapter_for("document"), wb_tools.DocumentAdapter), "its adapter is the Document adapter")

# ------------------------------------------------------------------------------------------------------------------------------ blocks and wires
SHT = W.add_block("sheets", 60, 60, title="Parts sheet")
SH2 = W.add_block("sheets", 60, 400, title="Costs sheet")
DOC = W.add_block("document", 500, 60, title="Report")
DOC0 = W.add_block("document", 500, 400, title="Plain notes")
W.view.fit_all()
ok(status(DOC, "sheets") == wp.OK and status(DOC0, "sheets") == wp.OK, "with no Sheets block wired the input cell is fine: a document needs none")


def why(a, ac, b, bc):
    return P.why_not_link(a.id, ac, b.id, bc)


ok(why(SHT, "document", DOC, "sheets") is None, "a Sheets block can be wired into the Sheets data cell of a Document block")
ok("does not take" in (why(SHT, "document", DOC, "document") or ""), f"not into the document cell of a Document block, which takes nothing ({why(SHT, 'document', DOC, 'document')})")
ok(why(DOC, "document", SHT, "document") is not None, f"and a Document block cannot be wired into a Sheets block ({why(DOC, 'document', SHT, 'document')})")
ok(why(SHT, "studies", DOC, "sheets") is not None, "the Study Results cell of a Sheets block gives nothing to wire")
# with the mouse: drag from the output dot of the Document cell of the Sheets block to the Sheets data cell of the Document block
W.view.fit_all()
app.processEvents()


def drag(p0, p1, steps=6):
    vp = W.view.viewport()
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p0)
    for i in range(1, steps + 1):
        QTest.mouseMove(vp, QPoint(int(p0.x() + (p1.x() - p0.x()) * i / steps), int(p0.y() + (p1.y() - p0.y()) * i / steps)))
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p1)
    app.processEvents()


drag(W.view.mapFromScene(item(SHT).port_pos("document", "out")), W.view.mapFromScene(item(DOC).port_pos("sheets", "in") + QPointF(40, 0)))
ks = P.incoming_all(DOC.id, "sheets")
ok(len(ks) == 1 and ks[0].a == SHT.id and ks[0].a_cell == "document" and P.link_type(ks[0]) == "sheet_data", f"drawing the wire with the mouse makes the link ({len(ks)} wire)")
ok(len(W.scene.link_items) == 1, "and the canvas shows it")
before = len(P.links)
W.scene.make_link(DOC.id, "document", SHT.id, "document")
ok(len(P.links) == before and "does not" in W.line.text(), f"a wire that does not fit is not made, and the line says why ({W.line.text()[:80]})")
ok("already" in (why(SHT, "document", DOC, "sheets") or ""), f"the same wire twice is refused ({why(SHT, 'document', DOC, 'sheets')})")
ok(why(SH2, "document", DOC, "sheets") is None, "a second Sheets block may be wired in too (the cell takes any number)")
P.link(SH2.id, "document", DOC.id, "sheets")
ok(len(P.incoming_all(DOC.id, "sheets")) == 2, "two wires")
P.unlink(P.incoming_all(DOC.id, "sheets")[1])
ok(len(P.incoming_all(DOC.id, "sheets")) == 1, "(and the second one is taken away again)")
ok(P.link_type(P.incoming_all(DOC.id, "sheets")[0]) == "sheet_data", "the wire carries sheet_data")

# ------------------------------------------------------------------------------------------------------------------------------ status
ok(status(DOC, "sheets") == wp.INCOMPLETE and "not ready" in P.why_incomplete(DOC.id, "sheets"), f"a wired Sheets block that has nothing in it makes the cell incomplete ({status(DOC, 'sheets')})")
put_sheet(SHT)
ok(status(SHT, "document") == wp.OK, "(the Sheets block has a document now)")
ok(status(DOC, "sheets") == wp.REFRESH, f"the cell says refresh: it has not taken the sheet yet ({status(DOC, 'sheets')})")
d, f = W.update_project(only={DOC.id})
ok(not f and status(DOC, "sheets") == wp.OK, f"Update Project takes it ({d} done, {f})")
ok(not DOC.data.get("file") and not W.notes, "(the Document block was never opened: nothing is linked yet, so nothing was written and nothing is said)")
d, f = W.update_project(only={DOC.id})
ok(d == 0 and not f, "and again there is nothing to do")

# ------------------------------------------------------------------------------------------------------------------------------ the Document window of the block
w = W.open_cell(DOC.id, "document")
KEEP.append(w)
ok(w is not None and w.sheets_source is not None and all(b.isEnabled() for b in (w.b_sheet_table, w.b_sheet_chart, w.b_links)), "the window of the block has the From Sheets buttons")
src = w.sheets_source
ok(isinstance(src, wb_tools.SheetsSource) and [n.id for n in src.blocks()] == [SHT.id], "they work from the wired Sheets block only (not the other one)")
ch, why_not = w.sheet_choices("table")
ok(ch == [(SHT.id, "Prices", "Parts sheet: Prices (Sheet1!A1:C4)")], f"the named range of the sheet is offered ({ch})")
chc, _w = w.sheet_choices("chart")
if HAVE_CHARTS:
    ok(chc == [(SHT.id, "Sheet1!chart1", "Parts sheet: Qty and price (Sheet1)")], f"and its chart ({chc})")
put_sheet(SH2, name="Costs")                                          # a sheet that is NOT wired
ch2, _w2 = w.sheet_choices("table")
ok(len(ch2) == 1 and "Costs" not in str(ch2), "a Sheets block that is not wired is not offered")

w0 = W.open_cell(DOC0.id, "document")
KEEP.append(w0)
ok(w0.insert_from_sheets_dialog("table") is False and "No Sheets block is wired into this block" in w0.status.text(), f"a block with no Sheets block wired in says to wire one ({w0.status.text()[:70]})")

w.edit.moveCursor(w.edit.textCursor().MoveOperation.End)
ok(w.insert_from_sheets(SHT.id, "table", "Prices"), "the table is put in")
if HAVE_CHARTS:
    ok(w.insert_from_sheets(SHT.id, "chart", "Sheet1!chart1"), "and the chart")
W.sync_editors()
ok(DOC.data.get("file") and status(DOC, "document") == wp.OK, "the block took what the window holds")
op = doc_of(DOC)
tb = tables(op)[0]
ok(tb["link"]["from"] == SHT.id and tb["link"]["kind"] == "table" and tb["link"]["key"] == "Prices", f"the project's document has the linked table ({tb['link']})")
ok(cell_text(tb, 0, 0) == "Part" and cell_text(tb, 1, 1) == "10" and cell_text(tb, 3, 2) == "0.23" and tb["rows"] == 4 and tb["cols"] == 3, "with the sheet's numbers as the sheet shows them")
c = {(x["r"], x["c"]): x for x in tb["cells"]}
ok(c[(0, 0)]["fill"] == "#cfe3fb" and c[(1, 1)]["align"] == "right", "its fill and alignment come from the sheet")
if HAVE_CHARTS:
    fg = figures(op)[0]
    ok(fg["link"]["from"] == SHT.id and fg["link"]["kind"] == "chart" and fg["image"] in op.media and op.media[fg["image"]][:4] == b"\x89PNG", "and the linked picture of the chart is in the file")
ok(status(DOC, "sheets") == wp.OK, "(putting something in does not make the cell ask for a refresh)")

# ------------------------------------------------------------------------------------------------------------------------------ the sheet changes: Update Project with the window open
put_sheet(SHT, qty=11, rows=4)
ok(status(DOC, "sheets") == wp.REFRESH, f"the sheet changed: the cell says refresh ({status(DOC, 'sheets')})")
st0, v0 = w.qdoc.availableUndoSteps(), w.version
before = w.current_model()[0]["blocks"]
d, f = W.update_project(only={DOC.id})
ok(not f and d == 1 and status(DOC, "sheets") == wp.OK, f"Update Project writes the document again ({d} done, {f})")
ok(any("1 linked table written again" in x for x in W.notes) and (not HAVE_CHARTS or any("1 linked picture written again" in x for x in W.notes)), f"and says what it did ({W.notes})")
ok(w.qdoc.availableUndoSteps() > st0 and w.version > v0, "the open window holds the change")
op = doc_of(DOC)
tb = tables(op)[0]
ok(tb["rows"] == 5 and cell_text(tb, 1, 1) == "11" and cell_text(tb, 4, 0) == "P3", f"the project's document has the new table straight away ({tb['rows']} rows)")
w.qdoc.undo()
ok(norm(w.current_model()[0]["blocks"]) == norm(before), "ONE Ctrl+Z gives the window its table and picture as they were")
w.qdoc.redo()
ok([b for b in w.current_model()[0]["blocks"] if b["kind"] == "table"][0]["rows"] == 5, "(and Ctrl+Y writes them again)")
W.sync_editors()
op = doc_of(DOC)
ok(tables(op)[0]["rows"] == 5, "the block holds the written document after the window is read back")

# no change: nothing is written
st0, v0, sig0 = w.qdoc.availableUndoSteps(), w.version, DOC.data["file"]
W.notes = []
err = W.run_step(DOC.id, "sheets", "refresh")
ok(err is None and not W.notes and w.qdoc.availableUndoSteps() == st0 and w.version == v0 and DOC.data["file"] == sig0, "a refresh with nothing changed writes nothing, makes no undo step and says nothing")

# ------------------------------------------------------------------------------------------------------------------------------ the Sheets window open
ws = W.open_cell(SHT.id, "document")
KEEP.append(ws)
ws.wb.set_input("Sheet1", 2, 2, "99")                                  # typed in the Sheets window, not saved by the person
ok(ws.is_dirty(), "(the Sheets window holds a change)")
ok(status(DOC, "sheets") == wp.OK, "(the project has not seen it yet)")
W.sync_editors()
ok(status(DOC, "sheets") == wp.REFRESH, f"the project reads the window back and the Document cell says refresh ({status(DOC, 'sheets')})")
d, f = W.update_project(only={DOC.id})
tb = tables(doc_of(DOC))[0]
ok(not f and cell_text(tb, 1, 1) == "99", f"Update Project takes what is in the open Sheets window ({cell_text(tb, 1, 1)})")

# ------------------------------------------------------------------------------------------------------------------------------ the document is closed
W.sync_editors()
ok(shell.close_tab(shell.tabs.indexOf(w)) and W.editor_of(DOC.id) is None, "the Document tab is closed")
ok(shell.close_tab(shell.tabs.indexOf(ws)) and W.editor_of(SHT.id) is None, "and the Sheets tab")
put_sheet(SHT, qty=20, rows=2)
before_id = tables(doc_of(DOC))[0]["id"]
stamp0 = P.cell(DOC.id, "document")["stamp"]
d, f = W.update_project(only={DOC.id})
ok(not f and d == 1, f"Update with the document closed ({f})")
op = doc_of(DOC)
tb = tables(op)[0]
ok(tb["rows"] == 3 and cell_text(tb, 1, 1) == "20" and cell_text(tb, 2, 0) == "P1", f"the document in the project has the new table ({tb['rows']} rows, {cell_text(tb, 1, 1)})")
ok(P.cell(DOC.id, "document")["stamp"] > stamp0, "the document cell changed")
ok(tb["link"]["key"] == "Prices" and tb["id"] == before_id, "(its link and its id are kept)")
if HAVE_CHARTS:
    fg = figures(op)[0]
    ok(len([n for n in op.media if n.startswith("media/sheet_")]) == 1, f"only the new picture is kept in the file ({[n for n in op.media]})")
stamp1 = P.cell(DOC.id, "document")["stamp"]
W.notes = []
W.run_step(DOC.id, "sheets", "refresh")
ok(P.cell(DOC.id, "document")["stamp"] == stamp1 and not W.notes, "a closed document that is up to date is not written")

# ------------------------------------------------------------------------------------------------------------------------------ a name that is gone
put_sheet(SHT, qty=20, rows=2, name="")
d, f = W.update_project(only={DOC.id})
op = doc_of(DOC)
ok(not f and tables(op)[0]["rows"] == 3 and cell_text(tables(op)[0], 1, 1) == "20", "the table is left exactly as it was")
ok(any("there is no named range 'Prices' in 'Parts sheet' any more" in x for x in W.notes), f"and the note says which name is gone ({W.notes})")
ok(status(DOC, "sheets") == wp.OK, "(the cell is up to date: there is nothing it can take)")
put_sheet(SHT, qty=30, rows=2, name="Prices")
d, f = W.update_project(only={DOC.id})
ok(not f and cell_text(tables(doc_of(DOC))[0], 1, 1) == "30", "the name comes back: the table follows the sheet again")

# ------------------------------------------------------------------------------------------------------------------------------ the Sheets add-on is not there
sp_mod = sys.modules.pop("sh_share", None)
sys.modules["sh_share"] = None
W.node_state.get(SHT.id, {}).pop("share", None)
got = wb_tools.SheetsSource(W, DOC).fetch()
ok(got[SHT.id]["tables"] == {} and "not available" in got[SHT.id]["notes"][0], f"without the Sheets add-on nothing can be taken and the note says why ({got[SHT.id]['notes']})")
del sys.modules["sh_share"]
if sp_mod is not None:
    sys.modules["sh_share"] = sp_mod
W.node_state.get(SHT.id, {}).pop("share", None)

# a Sheets block with a file that is not a workbook gives a note, not a crash
bad = W.add_block("sheets", 60, 1000, title="Broken sheet")
bad.data["file"] = wp.pack_file(os.path.join(T, "peek_" + DOC.id, "peek.opdoc"))
P.set_ready(bad.id, "document", True)
got = wb_tools.SheetsSource(W, DOC).items(bad)
ok(got["tables"] == {} and "could not be read" in got["notes"][0], f"a Sheets block whose file cannot be read gives nothing and says why ({got['notes'][0][:70]})")
W.scene.remove_nodes([bad.id])
emp = W.add_block("sheets", 60, 1100, title="Empty sheet")
P.link(emp.id, "document", DOC0.id, "sheets")
got = wb_tools.SheetsSource(W, DOC0).fetch()
ok(got[emp.id]["tables"] == {} and "has nothing in it yet" in got[emp.id]["notes"][0], f"a wired Sheets block with nothing in it gives a note ({got[emp.id]['notes'][0]})")
W.scene.remove_nodes([emp.id])

# ------------------------------------------------------------------------------------------------------------------------------ saving and opening the project
f1 = os.path.join(T, "sheet_doc.opara")
import PyQt6.QtWidgets as qw
qw.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (f1, ""))
ok(W.save(True) and os.path.isfile(f1), "Save writes the project")
raw = json.load(open(f1))
ok(any(l["from"] == SHT.id and l["from_cell"] == "document" and l["to"] == DOC.id and l["to_cell"] == "sheets" for l in raw["links"]), "the wire is in the file")
W.load(f1)
P = W.project
DOC, SHT = P.nodes[DOC.id], P.nodes[SHT.id]
ok(P.incoming_all(DOC.id, "sheets") != [] and status(DOC, "document") == wp.OK, "opened again: the wire is there")
op = doc_of(DOC)
ok(tables(op)[0]["link"]["from"] == SHT.id and tables(op)[0]["link"]["key"] == "Prices", "and the document still has its linked table")
put_sheet(SHT, qty=40, rows=2)
d, f = W.update_project(only={DOC.id})
ok(not f and cell_text(tables(doc_of(DOC))[0], 1, 1) == "40", "it follows the sheet after the project was opened")
w = W.open_cell(DOC.id, "document")
KEEP.append(w)
ok(w.sheets_source is not None and len(w.sheet_choices("table")[0]) == 1, "its window offers the sheet again")

# ------------------------------------------------------------------------------------------------------------------------------ a project from before the cell existed
raw = json.load(open(f1))
for nd in raw["nodes"] if isinstance(raw["nodes"], list) else raw["nodes"].values():
    if nd.get("kind") == "document":
        nd["cells"].pop("sheets", None)
raw["links"] = [l for l in raw["links"] if l["to_cell"] != "sheets"]
f2 = os.path.join(T, "old.opara")
json.dump(raw, open(f2, "w"))
shell.close_tab(shell.tabs.indexOf(w))
W.load(f2)
P = W.project
old = [n for n in P.nodes.values() if n.kind == "document"]
ok(len(old) == 2 and all("sheets" in n.cells for n in old), "an old project opens: its Document blocks get the new cell")
ok(all(P.status(n.id, "sheets") == wp.OK for n in old) and not P.check(), f"and it is fine with no wire ({P.check()})")

# ------------------------------------------------------------------------------------------------------------------------------ a Documents tab of its own
alone = shell.new_addon_tab("documents", None)
KEEP.append(alone)
ok(alone is not None and getattr(alone, "sheets_source", 1) is None, "a Documents tab of its own has no Sheets source")
ok(not any(b.isEnabled() for b in (alone.b_sheet_table, alone.b_sheet_chart, alone.b_links)), "and its From Sheets buttons are off")

print()
if FAILS:
    print(f"FAILURES: {len(FAILS)}")
    for x in FAILS:
        print("  -", x)
else:
    print("all ok")
sys.stdout.flush()
os._exit(1 if FAILS else 0)
