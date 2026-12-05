"""
test_documents_link.py - tables and pictures of a document that FOLLOW a Sheets block of the Workbench (dev_addons/documents/dc_link.py, the From Sheets buttons of dc_tab.py, the link
that dc_qt.py and dc_model.py keep).  The Documents add-on needs no Sheets code: the items here are plain data made by hand, in the shape sh_share.py makes.  Needs PyQt6; runs offscreen.

  putting in:   a table from a named range (header row bold, text, alignment, fill, colour, italic) and a picture from a chart (resource media/sheet_<sig>.png, shrunk to the page);
                both carry a link (block id, kind, key, sig, title) that is kept through saving, loading and the model; the buttons work only for a block with a Sheets source
  writing again: only what changed (by its sig) is written again, ALL of it as ONE undo step; a document that is up to date is not touched (no undo step, version does not move); a
                table grows, shrinks and loses merged cells; a picture is replaced and the old one is not saved; typed text in a linked table is replaced when its source changes
  not found:    a name or chart that is gone, or a Sheets block that is not wired any more, is left exactly as it is and named in the report
  closed file:  sync_file does the same for an .opdoc that is not open (saved only when something changed; the PDF it came from is kept)
python test_documents_link.py
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_dlink_ud_")
sys.path[:0] = [os.path.join(HERE, "dev_addons", "documents"), os.path.join(HERE, "shared"), HERE]

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice
from PyQt6.QtGui import QColor, QImage, QTextCursor
from PyQt6.QtWidgets import QApplication

import dc_file as F
import dc_link as L
import dc_model as M
import dc_qt as Q
import dc_tab as DT

app = QApplication.instance() or QApplication([])
FAILS = []
RED, GREEN, BLUE, TEAL = "#d6453d", "#2e8b57", "#cfe3fb", "#0e9488"


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def png(color, w=60, h=40):
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor(color))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def cell(text, align="left", fill=None, b=False, i=False, color=None):
    return {"text": text, "align": align, "fill": fill, "b": b, "i": i, "color": color}


def table(key, rows, sig):
    """A Sheets table: rows is [[text or cell dict]]."""
    cells = [[c if isinstance(c, dict) else cell(c) for c in r] for r in rows]
    cells[0] = [dict(c, b=True) for c in cells[0]]
    return {"key": key, "name": key, "title": f"{key} (Sheet1!A1)", "rows": len(cells), "cols": len(cells[0]), "cells": cells, "sig": sig, "sheet": "Sheet1", "ref": "Sheet1!A1"}


def chart(key, color, sig, w=300.0, h=200.0):
    return {"key": key, "title": f"{key} chart", "w": w, "h": h, "png": png(color), "sig": sig}


class Source:
    """Stands in for the Workbench's SheetsSource."""

    def __init__(self, sources):
        self.sources = sources
        self.calls = 0

    def fetch(self):
        self.calls += 1
        return self.sources


def block(title, tables=(), charts=(), notes=(), skipped_tables=(), skipped_charts=()):
    return {"title": title, "tables": {t["key"]: t for t in tables}, "charts": {c["key"]: c for c in charts}, "notes": list(notes), "skipped_tables": list(skipped_tables),
            "skipped_charts": list(skipped_charts)}


def new_tab():
    t = DT.make_tab()
    t.problem = lambda a, b: None
    t.show()
    return t


def blocks(t, kind=None):
    doc, media = t.current_model()
    return [b for b in doc["blocks"] if kind is None or b["kind"] == kind], media


def table_texts(b):
    grid = {(c["r"], c["c"]): M.runs_text(c.get("runs")) for c in b["cells"]}
    return [[grid.get((r, c), "") for c in range(b["cols"])] for r in range(b["rows"])]


def norm(model_blocks):
    """The blocks without the ids of plain paragraphs (a paragraph that has none gets a new one each time the model is made; tables and pictures keep theirs)."""
    return [{k: v for k, v in b.items() if not (k == "id" and b["kind"] == "paragraph")} for b in model_blocks]


def undo_steps(t):
    """How many undo commands the document holds (a count that only says whether something was written; one STEP is checked by undoing once)."""
    return t.qdoc.availableUndoSteps()


def header_bold(t):
    """True when every cell of the first row of the linked table is bold as Qt shows it."""
    tbl = [fr for k, fr, _l in L.linked_units(t.qdoc) if k == "table"][0]
    return all(tbl.cellAt(0, c).firstCursorPosition().block().text() == "" or QTextCursor(tbl.cellAt(0, c).firstCursorPosition()).charFormat().fontWeight() >= 700 or
               tbl.cellAt(0, c).lastCursorPosition().block().charFormat().fontWeight() >= 700 for c in range(tbl.columns()))


# ------------------------------------------------------------------------------------------------------------------------------------------------ the buttons
t = new_tab()
btns = (t.b_sheet_table, t.b_sheet_chart, t.b_links)
ok(not any(b.isEnabled() for b in btns) and t.sheets_source is None, "the From Sheets buttons are off for a document that is not a Document block with Sheets wired")
ok(t.ribbon.tabText(1) == "Insert" and all(b.objectName() in ("btn_sheet_table", "btn_sheet_chart", "btn_links") for b in btns), "they are on the Insert page")
ok(t.insert_from_sheets("n1", "table", "Prices") is False and "not in the wired Sheets block" in t.status.text(), "putting something in without a source says so and does nothing")
ok(t.update_links() is None and "not a Document block" in t.status.text(), "Update links says what is missing")
ok(t.insert_from_sheets_dialog("table") is False and "not a Document block" in t.status.text(), "so does the dialog")

src = Source({"n1": block("Sheets 1", [table("Prices", [["Part", "Qty", "Price"], ["Bolt", cell("10", "right"), cell("0.25", "right", fill=BLUE, i=True, color=RED)], ["Nut", cell("20", "right"), cell("0.1", "right")]], "t1")],
                         [chart("Sheet1!chart1", GREEN, "c1")], skipped_tables=[("One", "it is one cell (a table needs two or more)")], notes=["matplotlib is not installed"])})
t.attach_sheets_source(src)
ok(all(b.isEnabled() for b in btns), "they work once a Sheets source is attached")
ch, why = t.sheet_choices("table")
ok(ch == [("n1", "Prices", "Sheets 1: Prices (Sheet1!A1)")] and any("One" in w and "one cell" in w for w in why), f"the choices say block and name; what was left out says why ({ch}, {why})")
ch, why = t.sheet_choices("chart")
ok(ch == [("n1", "Sheet1!chart1", "Sheets 1: Sheet1!chart1 chart")] and any("matplotlib" in w for w in why), "the same for charts")

# ------------------------------------------------------------------------------------------------------------------------------------------------ putting in
ok(t.insert_from_sheets("n1", "table", "Prices") is True and "Put in Prices (Sheet1!A1) from Sheets 1" in t.status.text(), "a named range is put in as a table at the cursor")
bl, media = blocks(t, "table")
tb = bl[0]
ok(len(bl) == 1 and tb["rows"] == 3 and tb["cols"] == 3 and tb["header"] is True, f"{tb['rows']} x {tb['cols']} table with a header row")
ok(table_texts(tb) == [["Part", "Qty", "Price"], ["Bolt", "10", "0.25"], ["Nut", "20", "0.1"]], f"its cells say what the sheet shows ({table_texts(tb)[1]})")
ok(tb["link"] == {"from": "n1", "kind": "table", "key": "Prices", "sig": "t1", "title": "Prices (Sheet1!A1)"}, f"it carries its link ({tb['link']})")
c = {(x["r"], x["c"]): x for x in tb["cells"]}
ok(c[(1, 1)]["align"] == "right" and c[(1, 0)]["align"] == "left" and c[(1, 2)]["fill"] == BLUE and c[(0, 0)]["fill"] is None, "alignment and fill come with the cells")
r = c[(1, 2)]["runs"][0]
ok(r.get("i") is True and r.get("color") == RED and not r.get("b"), f"italic and colour come with the text ({r})")
ok(tb["header"] is True and header_bold(t), "the first row is the header row, shown bold")
doc_ok = True
try:
    M.validate(t.current_model()[0])
except M.DocError:
    doc_ok = False
ok(doc_ok, "the document with the linked table is valid")

ok(t.insert_from_sheets("n1", "chart", "Sheet1!chart1") is True, "a chart is put in as a picture")
fg, media = blocks(t, "figure")
fg = fg[0]
ok(fg["image"] == "media/sheet_c1.png" and fg["image"] in media and media[fg["image"]][:4] == b"\x89PNG", f"it is the picture of the chart, kept in the document ({fg['image']})")
ok((fg["w"], fg["h"]) == (300.0, 200.0) and fg["alt"] == "Sheet1!chart1 chart" and fg["link"] == {"from": "n1", "kind": "chart", "key": "Sheet1!chart1", "sig": "c1", "title": "Sheet1!chart1 chart"},
   f"its size in points, its alt text and its link ({fg['w']} x {fg['h']}, {fg['link']})")
big = Source({"n1": block("Sheets 1", charts=[chart("Sheet1!wide", TEAL, "c9", 1000.0, 500.0)])})
t.attach_sheets_source(big)
ok(t.insert_from_sheets("n1", "chart", "Sheet1!wide"), "a wide chart is put in too")
wide = [b for b in blocks(t, "figure")[0] if b["image"] == "media/sheet_c9.png"][0]
ok(wide["w"] == 468.0 and wide["h"] == 234.0, f"and shrunk to the width of the page (letter, 72 pt margins: {wide['w']} x {wide['h']})")
t.attach_sheets_source(src)
ok(t.insert_from_sheets("n1", "chart", "Nothing") is False and "not in the wired Sheets block" in t.status.text(), "something the Sheets block does not have is refused")
ok(t.insert_from_sheets("n9", "table", "Prices") is False, "so is a block that is not wired")

# the dialog: the person picks one
picked = []
t.ask_sheet_item = lambda kind, choices: (picked.append((kind, list(choices))), 0)[1]
n_tables = len(blocks(t, "table")[0])
ok(t.insert_from_sheets_dialog("table") is True and picked == [("table", ["Sheets 1: Prices (Sheet1!A1)"])] and len(blocks(t, "table")[0]) == n_tables + 1, "the dialog lists the choices and puts in the one picked")
t.ask_sheet_item = lambda kind, choices: None
ok(t.insert_from_sheets_dialog("chart") is False, "cancelling the dialog puts nothing in")
t.attach_sheets_source(Source({"n1": block("Sheets 1")}))
ok(t.insert_from_sheets_dialog("table") is False and "no named range" in t.status.text(), f"a Sheets block with nothing to give says so ({t.status.text()[:70]!r})")
t.attach_sheets_source(Source({}))
ok(t.insert_from_sheets_dialog("chart") is False and "No Sheets block is wired into this block" in t.status.text(), "and a block with no Sheets block wired in says to wire one")
t.attach_sheets_source(src)

# ------------------------------------------------------------------------------------------------------------------------------------------------ through saving, loading, editing
d = tempfile.mkdtemp(prefix="opara_dlink_")
p = os.path.join(d, "linked.opdoc")
t.path = p
ok(t.save(), "the document is saved")
op = F.load(p)
lk = [b["link"] for b in op.doc["blocks"] if b.get("link")]
ok(len(lk) == 4 and {x["kind"] for x in lk} == {"table", "chart"}, f"the links are in the file ({len(lk)})")
t2 = new_tab()
t2.open_path(p)
doc2, media2 = t2.current_model()
ok([b.get("link") for b in doc2["blocks"] if b.get("link")] == lk, "and come back when the file is opened")
ok(set(M.media_used(doc2)) <= set(media2) and "media/sheet_c1.png" in media2, "with their pictures")
t2.shutdown()
# typing around a linked table keeps its link; its rows can be added with the buttons; splitting a block next to it does not copy the link
tb_obj = [fr for k, fr, _l in L.linked_units(t.qdoc) if k == "table"][0]
cur = QTextCursor(tb_obj.cellAt(1, 0).firstCursorPosition())
t.edit.setTextCursor(cur)
t.table_op("row_below")
bl, _m = blocks(t, "table")
ok(bl[0]["rows"] == 4 and bl[0]["link"]["key"] == "Prices", "a row added to a linked table leaves the link on the table")
t.qdoc.undo()
cur = QTextCursor(t.qdoc)
cur.movePosition(QTextCursor.MoveOperation.Start)
cur.insertText("A heading line")
cur.insertBlock()
ok(len([b for b in blocks(t)[0] if b.get("link")]) == 4, "typing in the paragraphs around them does not copy or lose a link")

# ------------------------------------------------------------------------------------------------------------------------------------------------ writing again
# a clean document: one table, one picture
t = new_tab()
t.attach_sheets_source(src)
t.insert_from_sheets("n1", "table", "Prices")
t.insert_from_sheets("n1", "chart", "Sheet1!chart1")
t.qdoc.setModified(False)
steps0, v0 = undo_steps(t), t.version
rep = t.update_links()
ok(isinstance(rep, L.Report) and not rep.changed and rep.same == 2 and "no linked table or picture needed a change" in rep.text(), f"nothing changed: nothing is written ({rep.text()})")
ok(undo_steps(t) == steps0 and t.version == v0 and not t.qdoc.isModified(), "no undo step, the version does not move, the document is not 'changed'")

# the sheet changes: the table grows by a row and a column, a cell changes, the chart changes
new = Source({"n1": block("Sheets 1", [table("Prices", [["Part", "Qty", "Price", "Total"], ["Bolt", cell("11", "right"), cell("0.25", "right", fill=GREEN), cell("2.75", "right")],
                                                       ["Nut", cell("20", "right"), cell("0.1", "right"), cell("2", "right")], ["Washer", cell("40", "right"), cell("0.05", "right"), cell("2", "right")]], "t2")],
                          [chart("Sheet1!chart1", TEAL, "c2", 320.0, 180.0)])})
t.attach_sheets_source(new)
steps0, v0 = undo_steps(t), t.version
before = t.current_model()
rep = t.update_links()
ok(rep.changed and len(rep.tables) == 1 and len(rep.charts) == 1 and rep.missing == [] and "1 linked table written again" in rep.text() and "1 linked picture written again" in rep.text(), f"a changed table and chart are written again ({rep.text()})")
tbs, media = blocks(t, "table")
tb = tbs[0]
ok(tb["rows"] == 4 and tb["cols"] == 4 and table_texts(tb)[1] == ["Bolt", "11", "0.25", "2.75"] and table_texts(tb)[3] == ["Washer", "40", "0.05", "2"], f"the table is as the sheet now is ({table_texts(tb)[1]})")
c = {(x["r"], x["c"]): x for x in tb["cells"]}
ok(c[(1, 2)]["fill"] == GREEN and c[(1, 2)]["runs"][0].get("i") is not True and c[(1, 2)]["runs"][0].get("color") is None and c[(1, 3)]["align"] == "right" and c[(1, 0)]["align"] == "left", "its fills, looks and alignment are the sheet's now")
ok(tb["header"] is True and header_bold(t) and tb["link"]["sig"] == "t2", "the header row is bold and the link has the new signature")
fg = [b for b in blocks(t, "figure")[0] if b["link"]["key"] == "Sheet1!chart1"][0]
ok(fg["image"] == "media/sheet_c2.png" and (fg["w"], fg["h"]) == (320.0, 180.0) and fg["link"]["sig"] == "c2" and fg["id"] == [b for b in before[0]["blocks"] if b["kind"] == "figure"][0]["id"],
   f"the picture is the new one, in the same block ({fg['image']}, {fg['w']} x {fg['h']})")
ok("media/sheet_c1.png" not in media and "media/sheet_c2.png" in media, "the old picture is not saved any more")
ok(undo_steps(t) > steps0 and t.version > v0, "the document holds the change and the version moved")
t.qdoc.undo()                                                                       # ONE Ctrl+Z gives back the table and the picture
after_undo = t.current_model()
ok(norm(after_undo[0]["blocks"]) == norm(before[0]["blocks"]) and "media/sheet_c1.png" in after_undo[1] and [b for b in after_undo[0]["blocks"] if b["kind"] == "figure"][0]["image"] == "media/sheet_c1.png",
   "ONE Ctrl+Z gives the table and the picture back exactly as they were (all of it is one undo step)")
t.qdoc.redo()
ok(table_texts(blocks(t, "table")[0][0])[1] == ["Bolt", "11", "0.25", "2.75"], "and Ctrl+Y writes them again")
rep = t.update_links()
ok(not rep.changed and rep.same == 2, "a second update finds nothing to do")

# smaller again, and text typed into the table is replaced
small = Source({"n1": block("Sheets 1", [table("Prices", [["Part", "Qty"], ["Bolt", cell("11", "right")]], "t3")], [chart("Sheet1!chart1", TEAL, "c2", 320.0, 180.0)])})
t.attach_sheets_source(small)
tb_obj = [fr for k, fr, _l in L.linked_units(t.qdoc) if k == "table"][0]
cc = QTextCursor(tb_obj.cellAt(1, 1).firstCursorPosition())
cc.insertText(" typed by hand")
ok("typed by hand" in table_texts(blocks(t, "table")[0][0])[1][1], "(text is typed into a cell of the linked table)")
rep = t.update_links()
tb = blocks(t, "table")[0][0]
ok(rep.tables and tb["rows"] == 2 and tb["cols"] == 2 and table_texts(tb) == [["Part", "Qty"], ["Bolt", "11"]], f"the table shrinks, and what was typed into it is replaced ({table_texts(tb)})")
ok(len(blocks(t, "figure")[0]) == 1 and rep.same == 1, "the picture that did not change is not touched")

# merged cells are made plain again
tb_obj = [fr for k, fr, _l in L.linked_units(t.qdoc) if k == "table"][0]
tb_obj.mergeCells(0, 0, 1, 2)
ok(blocks(t, "table")[0][0]["cells"][0]["cs"] == 2, "(two cells of the linked table are merged)")
merged = Source({"n1": block("Sheets 1", [table("Prices", [["Part", "Qty"], ["Bolt", cell("12", "right")]], "t4")], [chart("Sheet1!chart1", TEAL, "c2", 320.0, 180.0)])})
t.attach_sheets_source(merged)
rep = t.update_links()
tb = blocks(t, "table")[0][0]
ok(rep.tables and table_texts(tb) == [["Part", "Qty"], ["Bolt", "12"]] and all(x["cs"] == 1 and x["rs"] == 1 for x in tb["cells"]), "a table with merged cells is written again as a plain one")

# ------------------------------------------------------------------------------------------------------------------------------------------------ what cannot be found
gone_key = Source({"n1": block("Sheets 1", [table("Other", [["a", "b"], ["1", "2"]], "x")], [])})
t.attach_sheets_source(gone_key)
v_before, steps0 = t.version, undo_steps(t)
snap = t.current_model()[0]
rep = t.update_links()
ok(not rep.changed and len(rep.missing) == 2, f"a named range and a chart that are gone are named in the report ({rep.missing})")
ok("there is no named range 'Prices' in 'Sheets 1' any more" in rep.text() and "there is no chart 'Sheet1!chart1' in 'Sheets 1' any more" in rep.text(), f"in words ({rep.text()[:150]})")
ok(norm(t.current_model()[0]["blocks"]) == norm(snap["blocks"]) and undo_steps(t) == steps0 and t.version == v_before, "and the document is exactly as it was")
t.attach_sheets_source(Source({}))
rep = t.update_links()
ok(len(rep.missing) == 2 and "not wired into this block any more" in rep.text() and "Linked tables and pictures:" in t.status.text(), "a Sheets block that is not wired any more is said too")

# two Sheets blocks with the same name for a table keep apart
two = Source({"n1": block("Sheets 1", [table("Prices", [["a", "b"], ["1", "2"]], "p1")]), "n2": block("Sheets 2", [table("Prices", [["c", "d"], ["3", "4"]], "p2")])})
t = new_tab()
t.attach_sheets_source(two)
ok(t.insert_from_sheets("n1", "table", "Prices") and t.insert_from_sheets("n2", "table", "Prices"), "the same name of two Sheets blocks can be put in twice")
two.sources = {"n1": block("Sheets 1", [table("Prices", [["a", "b"], ["1", "9"]], "p3")]), "n2": block("Sheets 2", [table("Prices", [["c", "d"], ["3", "4"]], "p2")])}
rep = t.update_links()
texts = [table_texts(b) for b in blocks(t, "table")[0]]
ok(rep.same == 1 and len(rep.tables) == 1 and texts == [[["a", "b"], ["1", "9"]], [["c", "d"], ["3", "4"]]], f"and each follows its own block ({texts})")

# ------------------------------------------------------------------------------------------------------------------------------------------------ a document that is not open
t = new_tab()
t.attach_sheets_source(src)
t.insert_from_sheets("n1", "table", "Prices")
t.insert_from_sheets("n1", "chart", "Sheet1!chart1")
p = os.path.join(d, "closed.opdoc")
t.path = p
t.save()
orig_doc = F.load(p)
F.save(p, orig_doc.doc, orig_doc.media, b"%PDF-1.4 fake original")                 # a document that was read from a PDF keeps it
size0, mtime0 = os.path.getsize(p), os.stat(p).st_mtime_ns
rep = L.sync_file(p, src.sources)
ok(not rep.changed and rep.same == 2 and os.stat(p).st_mtime_ns == mtime0, "a closed file that is up to date is not written")
rep = L.sync_file(p, new.sources)
op = F.load(p)
tbl = [b for b in op.doc["blocks"] if b["kind"] == "table"][0]
fig = [b for b in op.doc["blocks"] if b["kind"] == "figure"][0]
ok(rep.changed and table_texts(tbl)[1] == ["Bolt", "11", "0.25", "2.75"] and tbl["link"]["sig"] == "t2" and fig["image"] == "media/sheet_c2.png" and fig["image"] in op.media and "media/sheet_c1.png" not in op.media,
   f"a closed file is written again where its sources changed ({rep.text()[:80]})")
ok(op.original == b"%PDF-1.4 fake original" and op.doc["title"] == orig_doc.doc["title"] and op.doc["page"] == orig_doc.doc["page"] and len(op.doc["blocks"]) == len(orig_doc.doc["blocks"]),
   "with its title, page, the PDF it came from and the same blocks")
ok([b["id"] for b in op.doc["blocks"]] == [b["id"] for b in orig_doc.doc["blocks"]], "and the same block ids")
rep = L.sync_file(p, {})
ok(not rep.changed and len(rep.missing) == 2, "a closed file whose Sheets block is gone is left alone")

# ------------------------------------------------------------------------------------------------------------------------------------------------ the model
doc = M.new_document("x")
doc["blocks"] = [M.new_block(doc, "paragraph", "hello")]
tb = M.new_block(doc, "table", rows=1, cols=1)
tb["link"] = {"from": "n1", "kind": "table", "key": "Prices", "sig": "s", "title": "Prices"}
doc["blocks"].append(tb)
M.validate(doc)
ok(True, "a table with a link is valid")
for bad in ({"kind": "table", "key": "k"}, {"from": "", "kind": "table", "key": "k"}, {"from": "n1", "kind": "table"}, "no", {"from": "n1", "kind": "table", "key": "k", "sig": 5}):
    doc["blocks"][1]["link"] = bad
    try:
        M.validate(doc)
        ok(False, f"a link {bad!r} is refused")
    except M.DocError as ex:
        ok("link" in str(ex), f"a link {bad!r} is refused ({str(ex)[:60]})")
doc["blocks"][1]["link"] = {"from": "n1", "kind": "chart", "key": "k"}
M.validate(doc)
ok(True, "a link without a signature is valid (it is written again at the next update)")
doc["blocks"][1].pop("link")
M.validate(doc)
ok(True, "a table without a link is as valid as before")

print("\n%d failed" % len(FAILS) if FAILS else "\nall ok")
sys.stdout.flush()
os._exit(1 if FAILS else 0)
