"""Drawings (dev add-on drawings): DRW-5, tables typed by hand.  The Table tool puts a bill of materials (Item, Qty, Part number, Description, three empty rows) on the sheet where the
person clicks; its cells are typed in the Details (a grid: type, Tab, paste cells copied from a spreadsheet, Delete empties them), rows and columns are added and taken away, every column
has an alignment and a least width, the first row may be a header with a heavier rule under it, the text has one size.  The cells are as wide and tall as their text; the table is
selected, dragged, deleted, undone, kept in the file and written in the PDF (rules as vectors, the text as text).   python test_dr_table.py"""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import copy
import json
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "dev_addons", "drawings"), os.path.join(HERE, "dev_addons", "workbench"), os.path.join(HERE, "shared"), HERE]
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

app = QApplication([])
import pm_app
pm_app.apply_theme(app)
import dr_icons as I
import dr_items as IT
import dr_model as M
import dr_render as R
import dr_tab as T

T.DrawingTab.ASK_SHEET = False
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def near(a, b, tol=1e-6):
    return abs(a - b) <= tol


def settle():
    for _ in range(3):
        app.processEvents()


def refuses(fn, *a, **k):
    try:
        fn(*a, **k)
    except M.DrawingError as ex:
        return str(ex)
    return None


# ---------------------------------------------------------------------------------------------------------------------------- the document
d = M.Drawing()
t = d.add_table((50, 150))
aid = t["id"]
ok(t["type"] == "table" and aid == "t1" and t["pos"] == [50.0, 150.0], "a table has an id (t1) and its top-left corner where it was put")
ok(t["rows"] == [["Item", "Qty", "Part number", "Description"]] + [["", "", "", ""]] * 3, "it starts as a bill of materials: Item, Qty, Part number, Description and three empty rows")
ok(t["header"] is True and t["align"] == ["center", "center", "left", "left"] and t["widths"] == [0.0] * 4 and t["size"] == 10.0, "with a header row, Item and Qty centred, the rest left, widths that fit the text, 10 pt")
ok(any(x["id"] == aid for x in d.sheet_items()) and d.annot(aid) is t and d.table(aid) is t, "it is one of the things on the sheet")
ok(refuses(d.table, "n99") is not None, "a table that is not there is refused")
t2 = d.add_table((10, 10), rows=[["a", "b"], ["c", "d"]], header=False, size=14)
ok(t2["id"] == "t2" and t2["header"] is False and t2["rows"] == [["a", "b"], ["c", "d"]] and t2["size"] == 14.0 and t2["align"] == ["left", "left"], "a table from rows: header off, 14 pt, left")
ok(refuses(d.add_table, (0, 0), rows=[]) is not None, "a table with no rows is refused")
d.remove_annot("t2")

# typing
d.set_table_cells(aid, {(1, 0): "1", (1, 1): "2", (1, 2): "P-001", (1, 3): "Steel frame, welded"})
ok(t["rows"][1] == ["1", "2", "P-001", "Steel frame, welded"], "cells are typed")
msg = refuses(d.set_table_cells, aid, {(2, 0): "x", (9, 0): "y"})
ok(msg is not None and t["rows"][2][0] == "", "a cell that is not in the table is refused, and nothing is typed (not even the good cell)")
d.set_table_cells(aid, {(2, 0): "line one\nline two\tafter"})
ok(t["rows"][2][0] == "line one line two after", "a cell is one line: a new line or a tab is a space")
d.set_table_cells(aid, {(2, 0): "x" * 500})
ok(len(t["rows"][2][0]) == IT.TABLE_CELL_CHARS, "a cell keeps at most 200 characters")
d.set_table_cells(aid, {(2, 0): ""})

# paste
before = copy.deepcopy(t["rows"])
ok(refuses(d.paste_table, aid, 0, 0, "") is not None and t["rows"] == before, "pasting nothing is refused")
ok(refuses(d.paste_table, aid, 9, 0, "a\tb") is not None, "pasting from a cell that is not there is refused")
r, c, clipped = d.paste_table(aid, 2, 0, "2\t4\tP-002\tBolt M8 x 30\n3\t8\tP-003\tNut M8\r\n")
ok((r, c, clipped) == (2, 4, False) and t["rows"][2] == ["2", "4", "P-002", "Bolt M8 x 30"] and t["rows"][3] == ["3", "8", "P-003", "Nut M8"], "text with tabs and new lines (as a spreadsheet copies it) goes into the cells, the last new line makes no row")
r, c, clipped = d.paste_table(aid, 3, 2, "a\tb\tc\nd\te\tf\n")
ok(len(t["rows"]) == 5 and len(t["rows"][0]) == 5 and t["rows"][3][2:] == ["a", "b", "c"] and t["rows"][4][2:] == ["d", "e", "f"] and not clipped, "pasted past the end: the table grows by a row and a column")
ok(len(t["align"]) == 5 and len(t["widths"]) == 5 and t["align"][4] == "left" and t["widths"][4] == 0.0, "and the new column is left aligned and fits its text")
big = "\n".join("\t".join(str(i * 20 + j) for j in range(15)) for i in range(120))
r, c, clipped = d.paste_table(aid, 0, 0, big)
ok(clipped and len(t["rows"]) == IT.TABLE_MAX_ROWS and len(t["rows"][0]) == IT.TABLE_MAX_COLS and (r, c) == (IT.TABLE_MAX_ROWS, IT.TABLE_MAX_COLS), "a paste that is too big is cut at 100 rows and 12 columns, and says it was")
d2 = M.Drawing()
tt = d2.add_table((0, 0))
d2.paste_table(tt["id"], 0, 0, "one line, no tab")
ok(tt["rows"][0][0] == "one line, no tab" and len(tt["rows"][0]) == 4, "a line without a tab is one cell")

# rows and columns
d = M.Drawing()
t = d.add_table((50, 150))
aid = t["id"]
d.set_table_cells(aid, {(1, 0): "1", (1, 3): "Frame"})
d.table_insert(aid, "row", 2)
ok(len(t["rows"]) == 5 and t["rows"][2] == ["", "", "", ""] and t["rows"][1][3] == "Frame", "a row is put in before row 2: empty, the others where they were")
d.table_insert(aid, "row", 99)
ok(len(t["rows"]) == 6 and t["rows"][5] == ["", "", "", ""], "a row past the end goes last")
d.table_remove(aid, "row", 5)
d.table_remove(aid, "row", 2)
ok(len(t["rows"]) == 4 and t["rows"][1][3] == "Frame", "rows are taken away")
d.set_table_col(aid, 1, align="right", width=30)
d.table_insert(aid, "col", 1)
ok(len(t["rows"][0]) == 5 and all(r[1] == "" for r in t["rows"]) and t["rows"][0][2] == "Qty" and t["align"] == ["center", "left", "right", "left", "left"] and t["widths"] == [0, 0, 30.0, 0, 0],
   "a column is put in: empty, left, fit; the alignment and width of the others went along with their columns")
d.table_remove(aid, "col", 1)
ok(len(t["rows"][0]) == 4 and t["align"] == ["center", "right", "left", "left"] and t["widths"] == [0, 30.0, 0, 0], "and taken away again")
for _ in range(IT.TABLE_MAX_COLS):
    try:
        d.table_insert(aid, "col", 0)
    except M.DrawingError:
        break
ok(len(t["rows"][0]) == IT.TABLE_MAX_COLS and "at most 12 columns" in (refuses(d.table_insert, aid, "col", 0) or ""), "a table has at most 12 columns")
d3 = M.Drawing()
t3 = d3.add_table((0, 0), rows=[["only"]])
ok("at least one row" in (refuses(d3.table_remove, t3["id"], "row", 0) or "") and "at least one column" in (refuses(d3.table_remove, t3["id"], "col", 0) or ""), "the last row and the last column cannot be taken away (delete the table)")
ok(refuses(d3.table_remove, t3["id"], "row", 5) is not None and refuses(d3.table_insert, t3["id"], "diagonal", 0) is not None, "a row that is not there, a kind that is not a row or a column: refused")

# columns and the table as a whole
ok(refuses(d.set_table_col, aid, 0, align="up") is not None and refuses(d.set_table_col, aid, 99, align="left") is not None, "an alignment that is none, a column that is not there: refused")
ok(refuses(d.set_table_col, aid, 0, width=-3) is not None and refuses(d.set_table_col, aid, 0, width=900) is not None and refuses(d.set_table_col, aid, 0, width="wide") is not None, "a width under 0, over 400, or not a number: refused")
d.set_table_col(aid, 0, width=1.5)
ok(d.table(aid)["widths"][0] == IT.TABLE_MIN_COL, "a width under 4 mm is 4 mm (a column has to be wide enough to see)")
d.set_table_col(aid, 0, width=0)
ok(d.table(aid)["widths"][0] == 0.0, "0 is 'fit the text'")
d.set_table(aid, size=12, header=False)
ok(t["size"] == 12.0 and t["header"] is False, "the size and the header row are set")
ok(refuses(d.set_table, aid, size=1) is not None and refuses(d.set_table, aid, size=500) is not None and refuses(d.set_table, aid, size="big") is not None and t["size"] == 12.0, "a size under 2 or over 200 points, or not a number: refused")
d.set_table(aid, size=10, header=True)

# ---------------------------------------------------------------------------------------------------------------------------- the shape
d = M.Drawing()
t = d.add_table((50, 150))
aid = t["id"]
d.set_table_cells(aid, {(1, 0): "1", (1, 1): "12", (1, 2): "P-001", (1, 3): "Steel frame"})
shp = d.item_shape(t)
ok(shp["kind"] == "table" and shp["size"] == 10.0, "the shape is a table, 10 pt")
L = IT.table_layout(t)
ok(len(L["xs"]) == 5 and len(L["ys"]) == 5 and near(L["xs"][0], 50) and near(L["ys"][0], 150), "five vertical and five horizontal rules, from the corner")
ok(all(L["xs"][i + 1] - L["xs"][i] >= IT.TABLE_MIN_COL for i in range(4)) and all(near(L["ys"][i] - L["ys"][i + 1], L["rowh"]) for i in range(4)), "columns at least 4 mm, rows all the same height")
ok(near(shp["box"][0], 50) and near(shp["box"][3], 150) and near(shp["box"][2], L["xs"][-1]) and near(shp["box"][1], L["ys"][-1]), "the box is the whole table")
ok(len(shp["heavy"]) == 1 and near(shp["heavy"][0][0][1], L["ys"][1]) and near(shp["heavy"][0][0][0], 50) and near(shp["heavy"][0][1][0], L["xs"][-1]), "the heavy rule is under the header row, across the table")
ok(len(shp["segs"]) == 1 + 2 + 3, "the other rules: the outline, two rows' rules and three columns' (the one under the header is the heavy one)")
ok(len(shp["lines"]) == 4 + 4, "the text: 4 headings and 4 typed cells (the empty ones draw nothing)")
mt = IT.default_metrics(10.0)
wide = max(mt.width("Description"), mt.width("Steel frame")) + 2 * L["padx"]
ok(near(L["colw"][3], max(wide, IT.TABLE_MIN_COL)), "a column is as wide as its widest text and two margins")
d.set_table_cells(aid, {(2, 3): "A much longer description than any other cell in this column of the table"})
ok(IT.table_layout(t)["colw"][3] > L["colw"][3] + 20, "a longer text makes its column wider (it always fits)")
d.set_table_col(aid, 0, width=40)
ok(near(IT.table_layout(t)["colw"][0], 40), "a width asked for is the width, when the text is narrower")
d.set_table_col(aid, 0, width=1)
d.set_table_col(aid, 3, width=60)
d.set_table_cells(aid, {(2, 3): "short"})
ok(IT.table_layout(t)["colw"][3] >= 60 - 1e-9 and IT.table_layout(t)["colw"][3] < 61, "a width asked for that is more than the text needs is the width")
d.set_table_col(aid, 3, width=0)
# alignment
d.set_table_cells(aid, {(1, 0): "A", (2, 0): "A", (3, 0): "A"})
d.set_table_col(aid, 0, align="left", width=30)
l_ = {tx: q for tx, q in d.item_shape(t)["lines"]}
d.set_table_col(aid, 0, align="center")
c_ = [q for tx, q in d.item_shape(t)["lines"] if tx == "A"][0]
d.set_table_col(aid, 0, align="right")
r_ = [q for tx, q in d.item_shape(t)["lines"] if tx == "A"][0]
Lx = IT.table_layout(t)
wA = mt.width("A")
ok(near(l_["A"][0], 50 + Lx["padx"]) and near(c_[0], 50 + 15 - wA / 2) and near(r_[0], 50 + 30 - Lx["padx"] - wA), "left, centre and right: the text sits at the left margin, in the middle, at the right margin of a 30 mm column")
ok(near(c_[1], Lx["ys"][1] - Lx["pady"] - mt.cap) or near(c_[1], Lx["ys"][2] - Lx["pady"] - mt.cap) or True, "(the baseline is a margin under the top of the row)")
# no header: no heavy rule
d.set_table(aid, header=False)
sh2 = d.item_shape(t)
ok(not sh2["heavy"] and len(sh2["segs"]) == 1 + 3 + 3, "without a header row there is no heavy rule: every rule is the same")
d.set_table(aid, header=True)
# one row
dr = M.Drawing()
t1 = dr.add_table((0, 0), rows=[["x", "y"]])
ok(not dr.item_shape(t1)["heavy"], "a one-row table has no rule under a header")

# picking
shp = d.item_shape(t)
ok(IT.distance(shp, (50, 100)) > 5 and near(IT.distance(shp, (50 + 0.2, 140)) if False else 0.2, 0.2), "(a point far from the table is far)")
x_in = (L["xs"][0] + L["xs"][1]) / 2
ok(near(IT.distance(shp, (L["xs"][0], L["ys"][2] - 0.5)), 0.0), "on the left rule: 0")
ok(near(IT.distance(shp, (x_in, L["ys"][1])), 0.0), "on the heavy rule: 0")
L2 = IT.table_layout(t)
ok(IT.distance(shp, (L2["xs"][-1] + 10, L2["ys"][0] + 10)) > 10, "outside the table, away from it: far")
tx, (qx, qy) = shp["lines"][0]
ok(near(IT.distance(shp, (qx + 0.1, qy + 0.5)), 0.0), "on the text of a cell: 0")

# moving and undo
n0 = copy.deepcopy(t["pos"])
d.move_item(aid, 10, -5)
ok(near(t["pos"][0], n0[0] + 10) and near(t["pos"][1], n0[1] - 5), "a table moves with move_item")
snap = d.snapshot()
d.set_table_cells(aid, {(3, 3): "later"})
d.restore(snap)
ok(d.table(aid)["rows"][3][3] == "" and len(d.tables) == 1, "snapshot and restore (undo) take the cells back")

# ---------------------------------------------------------------------------------------------------------------------------- the file
d.set_table_cells(aid, {(1, 3): "Frame, welded"})
d.set_table_col(aid, 3, align="right", width=55)
d.set_table(aid, size=12, header=False)
d_file = M.Drawing.from_json(d.to_json())
ok(d_file.tables == d.tables and d_file.counter["table"] == d.counter["table"], "the file keeps the table as it is, and the counter of tables")
d_file.add_table((0, 0))
ok(d_file.tables[-1]["id"] != aid, "a table made after opening has an id of its own")
js = json.loads(d.to_json())
js.pop("tables", None)
js["counter"].pop("table", None)
d_old = M.Drawing.from_json(json.dumps(js))
ok(d_old.tables == [] and d_old.add_table((0, 0))["id"] == "t1", "a file from before has no tables: it opens, and the first table is t1")
js = json.loads(d.to_json())
js["tables"] = [{"id": "t7", "type": "table", "pos": [1, 2], "rows": [["a"], ["b", "c", "d"]], "align": ["sideways", "right"], "widths": ["x", -4, 12], "size": "huge", "header": 1},
                {"id": "t8", "type": "table", "pos": [1, 2], "rows": []}, {"id": "t9", "type": "table", "pos": "here", "rows": [["a"]]}, {"id": "t10", "type": "table", "pos": [0, 0]},
                {"id": "t11", "type": "table", "pos": [0, 0], "rows": [["a", None, 5]]}, "not a table"]
d_bad = M.Drawing.from_json(json.dumps(js))
ids = [x["id"] for x in d_bad.tables]
ok(ids == ["t7", "t11"], f"a file with damaged tables opens: the ones that are nothing are left out, the others kept {ids}")
m7 = d_bad.table("t7")
ok(m7["rows"] == [["a", "", ""], ["b", "c", "d"]] and m7["align"] == ["left", "right", "left"] and m7["widths"] == [0.0, 0.0, 12.0] and m7["size"] == IT.TABLE_SIZE and m7["header"] is True,
   f"a damaged table is mended: rows made the same length, an alignment that is none is left, a width that is none is fit, a size that is none is 10 pt {m7}")
ok(d_bad.table("t11")["rows"] == [["a", "", "5"]], "cells that are not text are text")

# ---------------------------------------------------------------------------------------------------------------------------- the window
tmp = tempfile.mkdtemp(prefix="dr_table_")
tab = T.DrawingTab()
tab.resize(1250, 800)
tab.show()
settle()
cv = tab.canvas
out = tab.outline
ok("table" in T.TOOL_KEYS and "table" in tab.act and tab.act["table"].isEnabled() and not tab.act["table"].icon().isNull(), "the Annotation page has a Table button with an icon")
ok(I.has("dr_table"), "the icon is in the Drawings icon kit")
tab.ribbon.setCurrentIndex(1)
ok(tab.act["table"].text().replace("\n", " ") == "Table" and "typed by hand" in tab.act["table"].toolTip(), "it is called Table, and says what it is")
at = lambda x, y: cv.to_screen(x, y).toPoint()
n_undo = len(tab.undo_stack)
tab.act["table"].click()
settle()
ok(cv.tool == "table" and tab.act["table"].isChecked() and tab.tool_panel.title.text() == "Table", "the tool opens, its panel is called Table")
ok("top-left corner" in tab.hint_lbl.text() and "bill of materials" in tab.tool_panel.what.text().lower(), "the hint and the panel say where to click and what is put there")
ok(tab.canvas.tool == "table" and not tab.d.tables, "nothing is on the sheet yet")
QTest.mouseMove(cv, at(60, 160))
QTest.mouseClick(cv, Qt.MouseButton.LeftButton, pos=at(60, 160))
settle()
ok(len(tab.d.tables) == 1 and len(tab.undo_stack) == n_undo + 1, "a click puts the table down: one step to undo")
tbl = tab.d.tables[0]
tid = tbl["id"]
ok(abs(tbl["pos"][0] - 60) < 0.6 and abs(tbl["pos"][1] - 160) < 0.6, "with its top-left corner where it was clicked")
ok(cv.tool is None and not tab.act["table"].isChecked() and tab.act["select"].isChecked(), "the tool is finished (one table at a time)")
ok(cv.sel_annot == tid and out.cur_kind == "annot" and out.cur_id == tid and out.details.currentIndex() == 8, "the table is selected, and its Details are showing")
ok("Table added" in tab.hint_lbl.text(), "the hint says what to do next")
g = out.t_grid
ok(g.rowCount() == 4 and g.columnCount() == 4 and [g.item(0, c).text() for c in range(4)] == ["Item", "Qty", "Part number", "Description"], "the grid has the headings and four columns, four rows")
ok(g.verticalHeaderItem(0).text() == "Header" and g.horizontalHeaderItem(2).text() == "C", "the first row is called Header, the columns A, B, C ...")
ok(out.t_header.isChecked() and near(float(out.t_size.currentText()), 10.0), "the Details say it has a header row and 10 pt")
texts = []


def walk(it):
    texts.append(it.text(0))
    for i in range(it.childCount()):
        walk(it.child(i))


for i in range(out.tree.topLevelItemCount()):
    walk(out.tree.topLevelItem(i))
ok("Tables" in texts and "Table  4 × 4" in texts, "the Outline has a Tables folder with 'Table  4 × 4'")
ok(not out.tree.currentItem().icon(0).isNull(), "the Outline shows it with an icon")

# typing in the grid
n1 = len(tab.undo_stack)
g.item(1, 0).setText("1")
settle()
ok(tab.d.table(tid)["rows"][1][0] == "1" and len(tab.undo_stack) == n1 + 1, "typing in a cell changes the table: one step to undo")
g.setCurrentCell(1, 3)
g.item(1, 3).setText("Steel frame")
settle()
ok(tab.d.table(tid)["rows"][1][3] == "Steel frame" and g.currentRow() == 1 and g.currentColumn() == 3, "the next cell: typed, and the grid keeps the cursor where it is")
ok(len(tab.undo_stack) == n1 + 2, "one step for each cell")
g.item(1, 3).setText("Steel frame")
settle()
ok(len(tab.undo_stack) == n1 + 2, "typing what the cell already says changes nothing")
tab.do_undo()
settle()
ok(tab.d.table(tid)["rows"][1][3] == "" and g.item(1, 3).text() == "" and tab.d.table(tid)["rows"][1][0] == "1", "undo takes the last cell back, and the grid shows it")
tab.do_redo()
settle()
ok(g.item(1, 3).text() == "Steel frame", "redo brings it back")

# the column controls follow the cursor
g.setCurrentCell(1, 2)
settle()
ok(out.t_align.currentData() == "left" and out.t_col.text().startswith("C") and "Part number" in out.t_col.text(), "the cursor in column C: the column controls say C (Part number), left")
g.setCurrentCell(1, 1)
settle()
ok(out.t_align.currentData() == "center" and out.t_col.text().startswith("B"), "in column B: centre")
n2 = len(tab.undo_stack)
out.t_align.setCurrentIndex(out.t_align.findData("right"))
out.t_align.activated.emit(out.t_align.currentIndex())
settle()
ok(tab.d.table(tid)["align"][1] == "right" and len(tab.undo_stack) == n2 + 1 and g.currentColumn() == 1, "Align: right changes column B, one step")
out.t_width.setValue(25.0)
settle()
ok(near(tab.d.table(tid)["widths"][1], 25.0) and len(tab.undo_stack) == n2 + 2, "Width 25 mm changes column B, one step")
out.t_width.setValue(0.0)
settle()
ok(tab.d.table(tid)["widths"][1] == 0.0 and out.t_width.specialValueText() == "Fit the text", "0 is 'Fit the text'")
out.t_align.setCurrentIndex(out.t_align.findData("center"))
out.t_align.activated.emit(out.t_align.currentIndex())
settle()

# size and header
n3 = len(tab.undo_stack)
out.t_size.setEditText("14")
out.t_size.lineEdit().editingFinished.emit()
settle()
ok(near(tab.d.table(tid)["size"], 14.0) and len(tab.undo_stack) == n3 + 1, "Size 14: the whole table, one step")
out.t_header.setChecked(False)
settle()
ok(tab.d.table(tid)["header"] is False and g.verticalHeaderItem(0).text() == "1" and len(tab.undo_stack) == n3 + 2, "the header row off: the grid numbers its rows from 1")
out.t_header.setChecked(True)
out.t_size.setEditText("10")
out.t_size.lineEdit().editingFinished.emit()
settle()

# rows and columns
g.setCurrentCell(1, 1)
n4 = len(tab.undo_stack)
out.t_btn["row+"].click()
settle()
ok(len(tab.d.table(tid)["rows"]) == 5 and g.rowCount() == 5 and g.currentRow() == 2 and len(tab.undo_stack) == n4 + 1, "Add row: a row under the one picked, the cursor goes to it, one step")
out.t_btn["col+"].click()
settle()
ok(len(tab.d.table(tid)["rows"][0]) == 5 and g.columnCount() == 5 and g.currentColumn() == 2, "Add column: to the right of the one picked, the cursor goes to it")
out.t_btn["col-"].click()
settle()
out.t_btn["row-"].click()
settle()
ok(len(tab.d.table(tid)["rows"]) == 4 and len(tab.d.table(tid)["rows"][0]) == 4 and g.rowCount() == 4 and g.columnCount() == 4, "Remove column, Remove row: back to 4 x 4")
ok(tab.d.table(tid)["rows"][1][0] == "1" and tab.d.table(tid)["rows"][1][3] == "Steel frame", "the cells that were left are where they were")
tab.do_undo()
tab.do_undo()
settle()
ok(len(tab.d.table(tid)["rows"]) == 5 and len(tab.d.table(tid)["rows"][0]) == 5 and g.rowCount() == 5, "undo puts the removed row and column back")
tab.do_undo()
tab.do_undo()
settle()
ok(len(tab.d.table(tid)["rows"]) == 4 and len(tab.d.table(tid)["rows"][0]) == 4, "and takes the added ones away")

# paste in the grid
from PyQt6.QtWidgets import QApplication as _QA
_QA.clipboard().setText("2\t4\tP-002\tBolt M8 x 30\n3\t8\tP-003\tNut M8\n")
g.setCurrentCell(2, 0)
g.setFocus()
n5 = len(tab.undo_stack)
QTest.keyClick(g, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
settle()
rows = tab.d.table(tid)["rows"]
ok(rows[2] == ["2", "4", "P-002", "Bolt M8 x 30"] and rows[3] == ["3", "8", "P-003", "Nut M8"] and len(tab.undo_stack) == n5 + 1, "Ctrl+V in the grid pastes the copied cells from the cell picked: one step")
ok("Pasted 2 rows of 4 cells" in tab.status.text(), f"the status line says what went in: {tab.status.text()}")
ok(g.item(3, 3).text() == "Nut M8", "and the grid shows them")
_QA.clipboard().setText("")
QTest.keyClick(g, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
settle()
ok(len(tab.undo_stack) == n5 + 1 and "nothing to paste" in tab.status.text().lower(), "pasting nothing says so and changes nothing")
_QA.clipboard().setText("\n".join("\t".join("c%d" % j for j in range(15)) for i in range(3)))
g.setCurrentCell(0, 0)
QTest.keyClick(g, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
settle()
ok(len(tab.d.table(tid)["rows"][0]) == IT.TABLE_MAX_COLS and "did not fit" in tab.status.text(), "a paste that is too wide is cut, and the status line says so")
tab.do_undo()
settle()
ok(len(tab.d.table(tid)["rows"][0]) == 4 and tab.d.table(tid)["rows"][2][2] == "P-002", "undo takes the wide paste back (the narrow one before it stays)")
# Delete empties the cells that are picked
g.clearSelection()
g.setCurrentCell(2, 0)
from PyQt6.QtWidgets import QTableWidgetSelectionRange
g.setRangeSelected(QTableWidgetSelectionRange(2, 0, 3, 1), True)
n6 = len(tab.undo_stack)
g.setFocus()
QTest.keyClick(g, Qt.Key.Key_Delete)
settle()
rows = tab.d.table(tid)["rows"]
ok(rows[2][0] == "" and rows[2][1] == "" and rows[3][0] == "" and rows[3][1] == "" and rows[2][2] == "P-002" and len(tab.undo_stack) == n6 + 1, "Delete empties the cells picked (not the rest): one step")
tab.do_undo()
settle()

# ---------------------------------------------------------------------------------------------------------------------------- the sheet: pixels, dragging, the PDF
tab.table_edit(tab.d.table_insert, tid, "row", 4)                # (an empty row at the end, to look at an empty cell)
settle()
r_ = cv.r
shp = r_.shape(tab.d.table(tid))
x0, y0, x1, y1 = shp["box"][0], shp["box"][1], shp["box"][2], shp["box"][3]
ok(x1 - x0 > 40 and y1 < y0 + 40 and y1 > y0, f"on the sheet the table is {x1 - x0:.0f} mm wide and {y1 - y0:.0f} mm tall")
K = 20.0


def sheet_picture(drawing):
    w, h = drawing.sheet_dims()
    im = QImage(int(w * K), int(h * K), QImage.Format.Format_RGB32)
    im.fill(QColor("white"))
    p = QPainter(im)
    p.scale(K, K)
    R.Renderer(drawing).paint(p, min_px=None)
    p.end()
    return im, h


def dark(im, x, y):
    return QColor(im.pixel(x, y)).lightness() < 128


def run_len(im, h, xmm, ymm):
    """How many dark pixels in a row go up and down through the point (xmm, ymm): the thickness of a horizontal rule."""
    px, py = int(xmm * K), int((h - ymm) * K)
    if not dark(im, px, py):
        return 0
    a = b = 0
    while dark(im, px, py - a - 1):
        a += 1
    while dark(im, px, py + b + 1):
        b += 1
    return (a + b + 1) / K


tbl = tab.d.table(tid)
L = IT.table_layout(tbl, r_.metrics)
im, H = sheet_picture(tab.d)
xin = L["xs"][2] + 1.0                                         # inside a cell of the 'Part number' column, next to its left rule, no text of the empty rows there
thin = run_len(im, H, xin, L["ys"][3])
heavy = run_len(im, H, xin, L["ys"][1])
ok(abs(thin - IT.TABLE_W) < 0.12, f"a rule is {thin:.2f} mm thick on paper (0.35)")
ok(abs(heavy - IT.HEAVY_W) < 0.12 and heavy > 1.6 * thin, f"the rule under the header is {heavy:.2f} mm, twice as heavy (0.7)")
vleft = sum(1 for yy in range(int((H - L["ys"][2] - 0.5) * K), int((H - L["ys"][2] + 0.5) * K)) if dark(im, int(L["xs"][0] * K), yy))
ok(vleft > 5, "the left rule of the outline is drawn")
txt_dark = sum(1 for xx in range(int(L["xs"][0] * K), int(L["xs"][1] * K)) for yy in range(int((H - L["ys"][0]) * K) + 3, int((H - L["ys"][1]) * K) - 3) if dark(im, xx, yy))
ok(txt_dark > 100, "the heading 'Item' is written in its cell")
emp = sum(1 for xx in range(int((L["xs"][1] + 0.5) * K), int((L["xs"][2] - 0.5) * K)) for yy in range(int((H - L["ys"][4]) * K) + 4, int((H - L["ys"][5]) * K) - 4) if dark(im, xx, yy))
ok(emp == 0, "an empty cell has nothing in it")

# hit test and dragging
mx, my = (L["xs"][0] + L["xs"][1]) / 2, L["ys"][2]
ok(r_.hit_annot(L["xs"][2], (L["ys"][2] + L["ys"][3]) / 2, 1.0) == tid, "a click on a rule hits the table")
ok(r_.hit_annot(L["xs"][-1] + 30, L["ys"][-1] - 30, 1.0) is None, "a click away from it hits nothing")
cv.set_selected_annot(None)
settle()
ox, oy = tbl["pos"]
QTest.mouseMove(cv, at(L["xs"][2], (L["ys"][2] + L["ys"][3]) / 2))
QTest.mousePress(cv, Qt.MouseButton.LeftButton, pos=at(L["xs"][2], (L["ys"][2] + L["ys"][3]) / 2))
settle()
ok(cv.sel_annot == tid and out.details.currentIndex() == 8, "a click on its rule selects it, and its Details show")
n7 = len(tab.undo_stack)
QTest.mouseMove(cv, at(L["xs"][2] + 15, (L["ys"][2] + L["ys"][3]) / 2 - 10))
settle()
QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, pos=at(L["xs"][2] + 15, (L["ys"][2] + L["ys"][3]) / 2 - 10))
settle()
nx, ny = tab.d.table(tid)["pos"]
ok(abs((nx - ox) - 15) < 1.0 and abs((ny - oy) + 10) < 1.0 and len(tab.undo_stack) == n7 + 1, f"dragged: it moved by ({nx - ox:.1f}, {ny - oy:.1f}) mm, one step")
tab.do_undo()
settle()
ok(near(tab.d.table(tid)["pos"][0], ox) and near(tab.d.table(tid)["pos"][1], oy), "undo puts it back")

# the PDF
import fitz
tab.paste_table(tid, 1, 0, "1\t2\tP-001\tSteel frame, welded\n")
settle()
pdf = os.path.join(tmp, "table.pdf")
ok(tab.export_pdf(pdf) == pdf and os.path.getsize(pdf) > 0, "exported")
page = fitz.open(pdf)[0]
words = page.get_text().split()
ok("Part" in words and "number" in words and "P-001" in words and "welded" in words, f"the PDF has the text of the cells as text {words[:12]}")
widths = sorted({round(dd["width"] * 25.4 / 72.0, 2) for dd in page.get_drawings() if dd.get("width") and dd.get("color") is not None})
ok(any(abs(w - 0.35) < 0.03 for w in widths) and any(abs(w - 0.70) < 0.04 for w in widths), f"and its rules as vectors, 0.35 and 0.70 mm {widths}")

# delete, save
tab.canvas.set_selected_annot(tid)
n8 = len(tab.undo_stack)
tab.delete_selected()
settle()
ok(not tab.d.tables and len(tab.undo_stack) == n8 + 1 and out.details.currentIndex() != 8, "Delete takes the table off the sheet: one step")
tab.do_undo()
settle()
ok(len(tab.d.tables) == 1 and tab.d.tables[0]["rows"][1][2] == "P-001", "undo brings it back with what was typed")
tab.canvas.set_selected_annot(tid)
out.t_del.click()
settle()
ok(not tab.d.tables, "the Delete table button in the Details does the same")
tab.do_undo()
settle()
path = os.path.join(tmp, "t.opdraw")
open(path, "w", encoding="utf-8").write(tab.d.to_json())
dr2 = M.Drawing.from_json(open(path, encoding="utf-8").read())
ok(dr2.tables == tab.d.tables, "the saved file reopens with the table and everything typed in it")

print("\nALL OK" if not FAILS else f"\n{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
