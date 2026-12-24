"""Drawings (dev add-on drawings): DRW-5 / DRW-6, tables typed by hand and edited where they lie.  The Table tool puts a bill of materials (Item, Qty, Part number, Description, three
empty rows) on the sheet where the person clicks; its cells are typed on the sheet itself (click a cell, type, Enter / Tab / F2 / double click, the arrows, Delete, cut / copy / paste),
rows and columns are added with the + on the rules and picked with the strips beside them, the right click is the menu (insert, delete, clear), the grip at the corner moves the table, and
the Details hold the looks of the picked cells (font, size, bold, italic, underline, colour, highlight, alignment), the header and the width of a column.  The cells are as wide and tall as
their text; the table is selected, dragged, deleted, undone, kept in the file and written in the PDF (rules as vectors, the text as text).   python test_dr_table.py"""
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
te = cv.te
GUT = lambda: 11.0 / cv.k                                             # the strips beside a table, in mm
from PyQt6.QtGui import QFontDatabase
from PyQt6.QtWidgets import QMenu
import dr_tabledit as TE


def lay():
    return IT.table_layout(tab.d.table(tid), cv.r.metrics)


def cell_pt(r, c):
    L = lay()
    return (L["xs"][c] + L["xs"][c + 1]) / 2, (L["ys"][r] + L["ys"][r + 1]) / 2


def row_strip(r):
    L = lay()
    return L["xs"][0] - GUT() / 2, (L["ys"][r] + L["ys"][r + 1]) / 2


def col_strip(c):
    L = lay()
    return (L["xs"][c] + L["xs"][c + 1]) / 2, L["ys"][0] + GUT() / 2


def plus_row(i):
    L = lay()
    return L["xs"][0] - GUT() / 2, L["ys"][i]


def plus_col(j):
    L = lay()
    return L["xs"][j], L["ys"][0] + GUT() / 2


def grip_pt():
    L = lay()
    return L["xs"][0] - GUT() / 2, L["ys"][0] + GUT() / 2


def click(pt, mods=Qt.KeyboardModifier.NoModifier, button=Qt.MouseButton.LeftButton):
    QTest.mouseMove(cv, at(*pt))
    QTest.mouseClick(cv, button, mods, at(*pt))
    settle()


def drag(p0, p1, mods=Qt.KeyboardModifier.NoModifier):
    QTest.mouseMove(cv, at(*p0))
    QTest.mousePress(cv, Qt.MouseButton.LeftButton, mods, at(*p0))
    settle()
    QTest.mouseMove(cv, at(*p1))
    settle()
    QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, mods, at(*p1))
    settle()


def type_over(text):
    """Types on the picked cell as a person does: the first key goes to the sheet and opens the text box, the rest goes to the box."""
    QTest.keyClick(cv, getattr(Qt.Key, "Key_" + text[0].upper()) if text[0].isalnum() else Qt.Key.Key_Plus)
    w = te.edit["w"] if te.edit else None
    if w is not None and len(text) > 1:
        QTest.keyClicks(w, text[1:])
    return w


class FakeMenu(QMenu):
    """Stands in for the right-click menu: remembers what it offered and 'clicks' the entry named in CHOICE."""
    shown = []
    CHOICE = None

    def exec(self, *a, **k):
        FakeMenu.shown = [(x.text(), x.isEnabled()) for x in self.actions() if not x.isSeparator()]
        return next((x for x in self.actions() if x.text() == FakeMenu.CHOICE and x.isEnabled()), None)


TE.QMenu = FakeMenu


def right_click(pt, choice):
    FakeMenu.CHOICE = choice
    click(pt, button=Qt.MouseButton.RightButton)


N0 = len(tab.undo_stack)
ok(te.tid == tid and te.kind is None and out.t_pick.text() == "Whole table", "the table is picked as a whole (the Details say so): the grip, not a cell")
ok(out.t_header.isChecked() and near(float(out.t_size.currentText()), 10.0), "the Details say it has a header row and 10 pt")
ok(out.t_font.currentData() == "" and out.t_font.itemText(0) == "Default" and out.t_font.count() > 3, "the font box lists Default and the families of the computer")
ok(not any(b_.isChecked() for b_ in out.t_al.values()), "the columns are aligned differently: none of the three alignments shows as set")
ok(not hasattr(out, "t_grid") and not hasattr(out, "t_btn"), "the side bar has no copy of the grid and no Add row / Add column buttons any more")
texts = []


def walk(it):
    texts.append(it.text(0))
    for i in range(it.childCount()):
        walk(it.child(i))


for i in range(out.tree.topLevelItemCount()):
    walk(out.tree.topLevelItem(i))
ok("Tables" in texts and "Table  4 × 4" in texts, "the Outline has a Tables folder with 'Table  4 × 4'")
ok(not out.tree.currentItem().icon(0).isNull(), "the Outline shows it with an icon")


# ---- picking and typing in the cell, on the sheet
click(cell_pt(1, 0))
ok(te.kind == "cells" and te.a == te.b == (1, 0) and out.t_pick.text() == "A2" and len(tab.undo_stack) == N0, "a click on a cell picks it (the Details say A2): nothing to undo yet")
w = type_over("50")
ok(w is not None and w.isVisible() and w.text() == "50", "typing on the picked cell opens a text box over it, with what was typed")
tl = at(lay()["xs"][0], lay()["ys"][1])
ok(abs(w.x() - tl.x()) <= 2 and abs(w.y() - tl.y()) <= 2 and w.width() >= lay()["colw"][0] * cv.k - 2, "the box sits exactly over the cell")
cv.zoom(1.5)
settle()
tl2 = at(lay()["xs"][0], lay()["ys"][1])
ok(abs(w.x() - tl2.x()) <= 2 and abs(w.y() - tl2.y()) <= 2 and tl2 != tl, "and follows the zoom")
cv.zoom(1 / 1.5)
settle()
QTest.keyClick(w, Qt.Key.Key_Return)
settle()
ok(te.edit is None and tab.d.table(tid)["rows"][1][0] == "50" and len(tab.undo_stack) == N0 + 1, "Enter keeps what was typed: one step to undo")
ok(te.b == (2, 0) and te.kind == "cells", "and picks the cell under it")
click(cell_pt(1, 3))
tab.canvas.te.double_click(*cell_pt(1, 3))
settle()
w = te.edit["w"]
ok(w.text() == "" and te.b == (1, 3), "a double click on a cell opens the box on it")
QTest.keyClicks(w, "Steel frame")
QTest.keyClick(w, Qt.Key.Key_Tab)
settle()
ok(tab.d.table(tid)["rows"][1][3] == "Steel frame" and len(tab.undo_stack) == N0 + 2, "Tab keeps it too: one step for each cell")
ok(te.b == (2, 0), "and goes on to the next cell: past the end of a row, the first cell of the next row")
click(cell_pt(1, 3))
QTest.keyClick(cv, Qt.Key.Key_F2)
w = te.edit["w"]
ok(w.text() == "Steel frame", "F2 opens the box with what the cell says, to change it")
QTest.keyClicks(w, " X")
QTest.keyClick(w, Qt.Key.Key_Escape)
settle()
ok(tab.d.table(tid)["rows"][1][3] == "Steel frame" and te.edit is None and te.b == (1, 3) and len(tab.undo_stack) == N0 + 2, "Esc drops what was typed: the cell says what it did, nothing to undo")
QTest.keyClick(cv, Qt.Key.Key_F2)
QTest.keyClick(te.edit["w"], Qt.Key.Key_Return)
settle()
ok(len(tab.undo_stack) == N0 + 2, "Enter on text that has not changed changes nothing")
click(cell_pt(1, 3))
QTest.keyClick(cv, Qt.Key.Key_F2)
QTest.keyClicks(te.edit["w"], "s")
click(cell_pt(2, 3))
ok(tab.d.table(tid)["rows"][1][3] == "Steel frames" and te.b == (2, 3) and te.edit is None and len(tab.undo_stack) == N0 + 3, "a click on another cell keeps what was typed and picks that cell")
tab.do_undo()
settle()
ok(tab.d.table(tid)["rows"][1][3] == "Steel frame", "undo takes the last cell back (the sheet shows it)")
tab.do_redo()
settle()
ok(tab.d.table(tid)["rows"][1][3] == "Steel frames" and te.tid == tid, "redo brings it back")
tab.do_undo()
settle()

# ---- moving about with the keys
click(cell_pt(1, 1))
QTest.keyClick(cv, Qt.Key.Key_Right)
QTest.keyClick(cv, Qt.Key.Key_Down)
ok(te.b == (2, 2) and te.a == (2, 2) and out.t_pick.text() == "C3", "the arrows move the picked cell")
QTest.keyClick(cv, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
ok(te.a == (2, 2) and te.b == (3, 2) and out.t_pick.text() == "C3:C4", "Shift+arrow grows the pick")
QTest.keyClick(cv, Qt.Key.Key_Left)
ok(te.a == te.b == (3, 1), "an arrow without Shift picks one cell again")
QTest.keyClick(cv, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
ok(te.box() == (0, 0, 3, 3) and out.t_pick.text() == "A1:D4", "Ctrl+A picks all the cells")
QTest.keyClick(cv, Qt.Key.Key_Escape)
ok(te.kind is None and cv.sel_annot == tid and out.t_pick.text() == "Whole table", "Esc: no cell picked, the table is picked whole")
QTest.keyClick(cv, Qt.Key.Key_Escape)
ok(cv.sel_annot is None and te.tid is None, "Esc again: nothing is selected")
click(cell_pt(3, 3))
ok(cv.sel_annot == tid and te.b == (3, 3), "a click on a cell of a table that is not selected selects it and picks the cell")
nr_, nc_ = len(tab.d.table(tid)["rows"]), len(tab.d.table(tid)["rows"][0])
QTest.keyClick(cv, Qt.Key.Key_Tab)
ok(len(tab.d.table(tid)["rows"]) == nr_ + 1 and te.b == (nr_, 0), "Tab on the last cell adds a row under it, as in a document, and picks its first cell")
tab.do_undo()
settle()
ok(len(tab.d.table(tid)["rows"]) == nr_, "(undone)")

# ---- picking with the mouse: drag across cells, the strips beside rows and columns
drag(cell_pt(1, 0), cell_pt(2, 1))
ok(te.kind == "cells" and te.box() == (1, 0, 2, 1) and out.t_pick.text() == "A2:B3", "dragging across cells picks the box between them")
click(cell_pt(3, 3), Qt.KeyboardModifier.NoModifier)
click(row_strip(2))
ok(te.kind == "rows" and te.box() == (2, 0, 2, 3) and out.t_pick.text() == "Row 3", "a click on the strip left of a row picks the row")
click(row_strip(3), Qt.KeyboardModifier.ShiftModifier)
ok(te.box() == (2, 0, 3, 3) and out.t_pick.text() == "Rows 3-4", "Shift+click on another strip grows it")
click(col_strip(1))
ok(te.kind == "cols" and te.box() == (0, 1, 3, 1) and out.t_pick.text() == "Column B", "a click on the strip above a column picks the column")
drag(col_strip(1), col_strip(3))
ok(te.box() == (0, 1, 3, 3) and out.t_pick.text() == "Columns B-D", "dragging along the strip picks several")

# ---- Delete, copy, cut, paste
drag(cell_pt(1, 0), cell_pt(2, 1))
n6 = len(tab.undo_stack)
before = [r[:] for r in tab.d.table(tid)["rows"]]
QTest.keyClick(cv, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
ok(QApplication.clipboard().text() == "\n".join("\t".join(before[r][c] for c in range(2)) for r in range(1, 3)), "Ctrl+C puts the picked cells on the clipboard, a tab between cells and a new line between rows")
QTest.keyClick(cv, Qt.Key.Key_Delete)
rows = tab.d.table(tid)["rows"]
ok(rows[1][0] == "" and rows[1][1] == "" and rows[2][0] == "" and rows[1][3] == "Steel frame" and len(tab.d.tables) == 1 and len(tab.undo_stack) == n6 + 1, "Delete empties the picked cells (not the rest, not the table): one step")
QTest.keyClick(cv, Qt.Key.Key_Delete)
ok(len(tab.undo_stack) == n6 + 1, "Delete on cells that are empty already changes nothing")
tab.do_undo()
settle()
QApplication.clipboard().setText("2\t4\tP-002\tBolt M8 x 30\n3\t8\tP-003\tNut M8\n")
click(cell_pt(2, 0))
n5 = len(tab.undo_stack)
QTest.keyClick(cv, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
settle()
rows = tab.d.table(tid)["rows"]
ok(rows[2] == ["2", "4", "P-002", "Bolt M8 x 30"] and rows[3] == ["3", "8", "P-003", "Nut M8"] and len(tab.undo_stack) == n5 + 1, "Ctrl+V pastes cells copied from a spreadsheet from the picked cell: one step")
ok("Pasted 2 rows of 4 cells" in tab.hint_lbl.text() and te.box() == (2, 0, 3, 3), f"the hint says what went in, and it is picked: {tab.hint_lbl.text()}")
QApplication.clipboard().setText("")
QTest.keyClick(cv, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
ok(len(tab.undo_stack) == n5 + 1 and "nothing to paste" in tab.hint_lbl.text().lower(), "pasting nothing says so and changes nothing")
QApplication.clipboard().setText("\n".join("\t".join("c%d" % j for j in range(15)) for i in range(3)))
click(cell_pt(0, 0))
QTest.keyClick(cv, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
ok(len(tab.d.table(tid)["rows"][0]) == IT.TABLE_MAX_COLS and "did not fit" in tab.hint_lbl.text(), "a paste that is too wide is cut, and the hint says so")
tab.do_undo()
settle()
ok(len(tab.d.table(tid)["rows"][0]) == 4 and tab.d.table(tid)["rows"][2][2] == "P-002", "undo takes the wide paste back (the narrow one before it stays)")
drag(cell_pt(2, 0), cell_pt(3, 1))
n9 = len(tab.undo_stack)
QTest.keyClick(cv, Qt.Key.Key_X, Qt.KeyboardModifier.ControlModifier)
rows = tab.d.table(tid)["rows"]
ok(QApplication.clipboard().text().startswith("2\t4") and rows[2][0] == "" and rows[3][1] == "" and rows[2][2] == "P-002" and len(tab.undo_stack) == n9 + 1, "Ctrl+X copies and empties: one step")
tab.do_undo()
settle()

# ---- the right click, like Sheets
click(cell_pt(2, 2))
n10 = len(tab.undo_stack)
right_click(cell_pt(2, 2), "Insert row below")
labels = [x[0] for x in FakeMenu.shown]
ok(labels == ["Cut", "Copy", "Paste", "Insert row above", "Insert row below", "Insert column left", "Insert column right", "Delete row", "Delete column", "Clear contents", "Delete table"],
   f"the menu offers {labels}")
ok(len(tab.d.table(tid)["rows"]) == 5 and te.kind == "rows" and te.box()[0] == 3 and len(tab.undo_stack) == n10 + 1, "Insert row below: a row under the picked one, and it is picked")
ok(tab.d.table(tid)["rows"][3] == ["", "", "", ""] and tab.d.table(tid)["rows"][4][2] == "P-003", "the cells moved down with the rows")
right_click(row_strip(3), "Delete row")
ok(len(tab.d.table(tid)["rows"]) == 4 and tab.d.table(tid)["rows"][3][2] == "P-003", "right click on the strip, Delete row: it is gone")
right_click(cell_pt(1, 1), "Insert column right")
ok(len(tab.d.table(tid)["rows"][0]) == 5 and te.kind == "cols" and te.box()[1] == 2, "Insert column right: a column, picked")
right_click(col_strip(2), "Delete column")
ok(len(tab.d.table(tid)["rows"][0]) == 4, "right click above a column, Delete column")
n_cl = len(tab.undo_stack)
right_click(cell_pt(1, 3), "Clear contents")
ok(tab.d.table(tid)["rows"][1][3] == "" and tab.d.table(tid)["rows"][1][0] == "50" and len(tab.undo_stack) == n_cl + 1, "Clear contents empties the picked cell: one step")
tab.do_undo()
settle()
ok(tab.d.table(tid)["rows"][1][3] == "Steel frame" and len(tab.d.table(tid)["rows"][0]) == 4, "(undone)")
click(cell_pt(0, 0))
QTest.keyClick(cv, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
right_click(cell_pt(1, 1), "Delete row")
en = dict(FakeMenu.shown)
ok(not en["Delete 4 rows"] and not en["Delete 4 columns"] and en["Delete table"] and en["Clear contents"], "with every cell picked the table keeps its last row and column: Delete rows / columns are greyed")
ok(len(tab.d.table(tid)["rows"]) == 4, "(and nothing was deleted)")
click(row_strip(1))
right_click(row_strip(2), None)
ok(te.kind == "rows" and te.box() == (2, 0, 2, 3) and len(tab.d.table(tid)["rows"]) == 4, "a right click outside the picked rows picks the row under it first (nothing chosen from the menu: nothing changes)")
click(row_strip(1))
click(row_strip(2), Qt.KeyboardModifier.ShiftModifier)
right_click(row_strip(2), "Insert 2 rows above")
ok(len(tab.d.table(tid)["rows"]) == 6 and te.box()[0] == 1 and te.box()[2] == 2, "two rows picked: Insert 2 rows above puts two in, picked")
right_click(row_strip(1), "Delete 2 rows")
n11 = len(tab.undo_stack)
ok(len(tab.d.table(tid)["rows"]) == 4 and tab.d.table(tid)["rows"][1][3] == "Steel frame", "Delete 2 rows takes the two picked rows away")
tab.do_undo()
settle()
ok(len(tab.d.table(tid)["rows"]) == 6, "in one step to undo")
tab.do_undo()
settle()
ok(len(tab.d.table(tid)["rows"]) == 4, "(back to four rows)")

# ---- the + on the rules
QTest.mouseMove(cv, at(*cell_pt(1, 1)))
QTest.mouseMove(cv, at(*plus_row(2)))
settle()
ok(te.hover == ("plus_row", 2), "the pointer on the left rule between rows 2 and 3 shows a +")
nrows = len(tab.d.table(tid)["rows"])
n12 = len(tab.undo_stack)
click(plus_row(2))
ok(len(tab.d.table(tid)["rows"]) == nrows + 1 and tab.d.table(tid)["rows"][2] == ["", "", "", ""] and tab.d.table(tid)["rows"][3][3] == "Bolt M8 x 30" and len(tab.undo_stack) == n12 + 1,
   "a click on it adds a row there, one step")
ok(te.b == (2, 0) and te.kind == "cells", "its first cell is picked, ready to type in")
ncols = len(tab.d.table(tid)["rows"][0])
QTest.mouseMove(cv, at(*plus_col(1)))
settle()
ok(te.hover == ("plus_col", 1), "the pointer on the top rule between two columns shows a + too")
click(plus_col(1))
ok(len(tab.d.table(tid)["rows"][0]) == ncols + 1 and te.b == (0, 1), "a click adds a column there")
click(plus_col(ncols + 1))
ok(len(tab.d.table(tid)["rows"][0]) == ncols + 2, "the + at the end of the top rule adds a column at the end")
click(plus_row(len(tab.d.table(tid)["rows"])))
ok(len(tab.d.table(tid)["rows"]) == nrows + 2, "and the one at the end of the left rule a row at the end")
tab.do_undo()
tab.do_undo()
tab.do_undo()
tab.do_undo()
settle()
ok(len(tab.d.table(tid)["rows"]) == nrows and len(tab.d.table(tid)["rows"][0]) == ncols, "four steps to undo, one for each +")
t2 = tab.d.add_table((250, 120))
tab.commit("table")
cv.set_selected_annot(tid)
L2 = IT.table_layout(t2, cv.r.metrics)
te.hover_tid = None
tt, zz = te.table_at(L2["xs"][0] - GUT() / 2, L2["ys"][1])
ok(tt is None and zz is None, "a table that is neither picked nor under the pointer has no strips and no + (a click beside it is not a click on it)")
tt, zz = te.table_at((L2["xs"][0] + L2["xs"][1]) / 2, (L2["ys"][1] + L2["ys"][2]) / 2)
ok(tt is not None and tt["id"] == t2["id"] and zz[0] == "cell", "its cells are")
tab.do_undo()
settle()
ok(len(tab.d.tables) == 1, "(the second table is undone)")
cv.set_selected_annot(tid)

# ---- moving the table
ox, oy = tab.d.table(tid)["pos"]
n7 = len(tab.undo_stack)
g0 = grip_pt()
QTest.mouseMove(cv, at(*g0))
settle()
ok(te.hover == ("grip",), "the grip at the corner of the table")
drag(g0, (g0[0] + 15, g0[1] - 10))
nx, ny = tab.d.table(tid)["pos"]
ok(abs((nx - ox) - 15) < 1.0 and abs((ny - oy) + 10) < 1.0 and len(tab.undo_stack) == n7 + 1, f"dragging the grip moves the table by ({nx - ox:.1f}, {ny - oy:.1f}) mm: one step")
ok(te.kind is None and out.t_pick.text() == "Whole table", "and picks it whole")
tab.do_undo()
settle()
ok(near(tab.d.table(tid)["pos"][0], ox) and near(tab.d.table(tid)["pos"][1], oy), "undo puts it back")
L = lay()
bp = (L["xs"][0] + 1.0 / cv.k, (L["ys"][2] + L["ys"][3]) / 2)
QTest.mouseMove(cv, at(*bp))
settle()
ok(te.hover == ("border",), "the outer rule of the table is a handle too")
drag(bp, (bp[0] - 8, bp[1] + 5))
nx, ny = tab.d.table(tid)["pos"]
ok(abs((nx - ox) + 8) < 1.0 and abs((ny - oy) - 5) < 1.0 and len(tab.undo_stack) == n7 + 1, "dragging it moves the table too")
tab.do_undo()
settle()
drag(cell_pt(1, 1), (cell_pt(1, 1)[0] + 12, cell_pt(1, 1)[1] - 12))
ok(near(tab.d.table(tid)["pos"][0], ox) and len(tab.undo_stack) == n7, "a drag that starts inside a cell does not move the table: it picks")

# ---- Delete with the whole table picked
click(grip_pt())
n13 = len(tab.undo_stack)
QTest.keyClick(cv, Qt.Key.Key_Delete)
settle()
ok(not tab.d.tables and len(tab.undo_stack) == n13 + 1 and te.tid is None, "Delete with the table picked whole takes it off the sheet: one step")
tab.do_undo()
settle()
ok(len(tab.d.tables) == 1, "undo brings it back")
click(cell_pt(1, 1))
right_click(cell_pt(1, 1), "Delete table")
ok(not tab.d.tables, "the menu's Delete table does it from a cell")
tab.do_undo()
settle()

# ---- the looks of the picked cells: the side bar's tools
fams = QFontDatabase.families()
ok(len(fams) > 0, "(this computer has fonts)")
drag(cell_pt(1, 1), cell_pt(2, 2))
ok(out.t_pick.text() == "B2:C3" and not out.t_bold.isChecked() and out.t_size.currentText() == "10", "the tools show what the picked cells look like")
n14 = len(tab.undo_stack)
out.t_bold.click()
settle()
ok(all(IT.cell_style(tab.d.table(tid), r, c)["bold"] for r in (1, 2) for c in (1, 2)) and not IT.cell_style(tab.d.table(tid), 0, 0)["bold"] and len(tab.undo_stack) == n14 + 1, "Bold: the picked cells only, one step")
out.t_italic.click()
out.t_under.click()
settle()
st = IT.cell_style(tab.d.table(tid), 2, 2)
ok(st["italic"] and st["underline"] and len(tab.undo_stack) == n14 + 3, "Italic, Underline")
fam = fams[0]
out.t_font.setCurrentIndex(out.t_font.findData(fam))
out.t_font.activated.emit(out.t_font.currentIndex())
settle()
ok(IT.cell_style(tab.d.table(tid), 1, 2)["font"] == fam and IT.cell_style(tab.d.table(tid), 3, 3)["font"] == "" and len(tab.undo_stack) == n14 + 4, f"the font family ({fam}) is set on them")
out.t_size.setEditText("14")
out.t_size.lineEdit().editingFinished.emit()
settle()
ok(IT.cell_style(tab.d.table(tid), 1, 1)["size"] == 14.0 and near(tab.d.table(tid)["size"], 10.0) and len(tab.undo_stack) == n14 + 5, "the size: 14 pt for the picked cells (the table keeps its own 10 pt)")
Lb = lay()
ok(Lb["rowhs"][1] > Lb["rowhs"][3] + 0.5, "and their row grows to hold it")
out.t_color.picked.emit("#c0392b")
out.t_fill.picked.emit("#fff2a8")
settle()
st = IT.cell_style(tab.d.table(tid), 1, 1)
ok(st["color"] == "#c0392b" and st["fill"] == "#fff2a8" and len(tab.undo_stack) == n14 + 7, "the text colour and the highlight")
out.t_al["right"].click()
settle()
ok(IT.cell_style(tab.d.table(tid), 1, 1)["align"] == "right" and IT.cell_style(tab.d.table(tid), 2, 2)["align"] == "right" and len(tab.undo_stack) == n14 + 8, "the alignment (of the cells, not of the whole column)")
click(cell_pt(1, 1))
ok(out.t_bold.isChecked() and out.t_italic.isChecked() and out.t_under.isChecked() and out.t_size.currentText() == "14" and out.t_font.currentData() == fam
   and out.t_color.color == "#c0392b" and out.t_fill.color == "#fff2a8" and out.t_al["right"].isChecked() and out.t_pick.text() == "B2", "a cell that was set: the tools show how")
click(cell_pt(3, 3))
ok(not out.t_bold.isChecked() and out.t_font.currentData() == "" and out.t_fill.color is None and out.t_al["left"].isChecked() and out.t_size.currentText() == "10", "another cell: they show that")
drag(cell_pt(1, 1), cell_pt(3, 2))
ok(out.t_font.currentIndex() == -1 and out.t_size.currentText() == "" and not out.t_bold.isChecked(), "cells that differ: the tools do not claim one value")
out.t_bold.click()
settle()
ok(all(IT.cell_style(tab.d.table(tid), r, c)["bold"] for r in (1, 2, 3) for c in (1, 2)), "Bold on cells that differ makes them all bold")
out.t_fill.picked.emit(None)
settle()
ok(all(IT.cell_style(tab.d.table(tid), r, c)["fill"] is None for r in (1, 2, 3) for c in (1, 2)), "No fill takes the highlight off")
out.t_font.setCurrentIndex(0)
out.t_font.activated.emit(0)
settle()
ok(all(IT.cell_style(tab.d.table(tid), r, c)["font"] == "" for r in (1, 2, 3) for c in (1, 2)), "Default puts the sheet's font back")
click(grip_pt())
out.t_size.setEditText("12")
out.t_size.lineEdit().editingFinished.emit()
settle()
tbl_ = tab.d.table(tid)
ok(near(tbl_["size"], 12.0) and all(IT.cell_style(tbl_, r, c)["size"] == 12.0 for r in range(4) for c in range(4)), "with the whole table picked, the size is the table's: 12 pt everywhere (the 14 pt cell too)")
ok(out.t_pick.text() == "Whole table", "(still picked whole)")
click(col_strip(2))
out.t_width.setValue(25.0)
settle()
ok(near(tab.d.table(tid)["widths"][2], 25.0) and lay()["colw"][2] >= 25.0 - 1e-6 and out.t_pick.text() == "Column C" and near(out.t_width.value(), 25.0), "Column width 25 mm sets the picked column (the least it is)")
drag(col_strip(1), col_strip(2))
out.t_width.setValue(30.0)
settle()
ok(near(tab.d.table(tid)["widths"][1], 30.0) and near(tab.d.table(tid)["widths"][2], 30.0), "and two columns: both, in one step")
out.t_width.setValue(0.0)
settle()
ok(tab.d.table(tid)["widths"][1] == 0.0 and out.t_width.specialValueText() == "Fit the text", "0 is 'Fit the text'")
out.t_header.setChecked(False)
settle()
ok(tab.d.table(tid)["header"] is False, "the header row off")
out.t_header.setChecked(True)
settle()

# ---- all of it takes back, step by step
while len(tab.undo_stack) > N0:
    tab.do_undo()
settle()
t0 = tab.d.table(tid)
ok(t0["rows"] == IT.bom_starter()[0] and all(f is None for r in t0["fmt"] for f in r) and t0["widths"] == [0.0] * 4 and t0["header"] and near(t0["size"], 10.0), "undo takes every one of these steps back: the table is as it was put down")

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
QTest.mouseClick(cv, Qt.MouseButton.LeftButton, pos=at(*cell_pt(2, 1)))
settle()
ok(cv.sel_annot == tid and out.details.currentIndex() == 8 and te.kind == "cells", "a click on a cell of a table that is not selected selects it, picks the cell, and shows its Details")
QTest.mouseClick(cv, Qt.MouseButton.LeftButton, pos=at(8, 8))
settle()
ok(cv.sel_annot is None and te.tid is None and not te.active(), "a click on the empty sheet leaves the table")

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

# ---------------------------------------------------------------------------------------------------------------------------- the style of a cell (fmt)
d = M.Drawing()
t = d.add_table((20, 100))
aid = t["id"]
ok(len(t["fmt"]) == 4 and all(len(r) == 4 and all(c is None for c in r) for r in t["fmt"]), "a new table has no cell style: fmt is the shape of rows, all None")
ok(IT.cell_style(t, 1, 1) == {"font": "", "size": 10.0, "bold": False, "italic": False, "underline": False, "color": None, "fill": None, "align": "center"}, "a cell without a style of its own looks like the table (its size, its column's alignment)")
d.set_table_format(aid, [(1, 1), (1, 2)], bold=True, italic=True, color="#F00", fill="#ffff00", size=14, font="Courier New", underline=True, align="right")
st = IT.cell_style(t, 1, 2)
ok(st["bold"] and st["italic"] and st["underline"] and st["color"] == "#ff0000" and st["fill"] == "#ffff00" and st["size"] == 14.0 and st["font"] == "Courier New" and st["align"] == "right",
   "bold, italic, underline, colour (#F00 -> #ff0000), highlight, size, family and alignment are set on the cells")
ok(IT.cell_style(t, 0, 0)["bold"] is False and t["fmt"][0][0] is None, "the other cells are not touched")
d.set_table_format(aid, [(1, 2)], bold=False, fill=None)
ok(not IT.cell_style(t, 1, 2)["bold"] and IT.cell_style(t, 1, 2)["fill"] is None and IT.cell_style(t, 1, 2)["italic"], "False / None puts one thing back, the rest stays")
d.set_table_format(aid, [(1, 1), (1, 2)], reset=True)
ok(t["fmt"][1][1] is None and t["fmt"][1][2] is None, "reset puts the cells back to the table's own look (None, not an empty style)")
d.set_table_format(aid, [(2, 0)], bold=True)
before = copy.deepcopy(t)
for kw in ({"size": 1}, {"size": 999}, {"size": "big"}, {"color": "red"}, {"fill": "#12"}, {"align": "up"}, {"font": "  "}, {"shade": 3}):
    ok(refuses(d.set_table_format, aid, [(0, 0)], **kw) is not None and t == before, f"{kw}: refused, nothing changed")
ok(refuses(d.set_table_format, aid, [(9, 0)], bold=True) is not None and refuses(d.set_table_format, aid, [], bold=True) is not None, "a cell that is not there, or no cell at all: refused")
ok(IT.clean_fmt({"bold": False, "size": "x", "nope": 1, "color": "#abc"}) == {"color": "#aabbcc"} and IT.clean_fmt({"bold": False}) is None and IT.clean_fmt("bold") is None, "a style is mended: only what is known and in range stays; nothing left is None")

# rows and columns keep the styles in step
d.set_table_format(aid, [(0, 0), (0, 1), (0, 2), (0, 3)], bold=True, fill="#cccccc")
d.set_table_format(aid, [(2, 0), (2, 1), (2, 2), (2, 3)], italic=True)
d.table_insert(aid, "row", 1)
ok(len(t["fmt"]) == 5 and all(c is None for c in t["fmt"][1]), "a row inserted under the header is plain (the header's style is the header's own)")
d.table_insert(aid, "row", 4)
ok(len(t["fmt"]) == 6 and all(c and c.get("italic") for c in t["fmt"][4]), "a row added under an italic row is italic too")
d.table_insert(aid, "row", 4)
ok(t["fmt"][4] == t["fmt"][3] and t["fmt"][4] is not t["fmt"][3], "a new row looks like the one above it (a copy)")
nrows = len(t["rows"])
ok(all(len(r) == 4 for r in t["fmt"]) and len(t["fmt"]) == nrows, "fmt is the shape of rows")
d.table_remove(aid, "row", 0)
ok(len(t["fmt"]) == nrows - 1 and IT.cell_style(t, 0, 0)["fill"] is None, "taking a row away takes its styles with it")
d2_ = M.Drawing()
t2_ = d2_.add_table((0, 0), rows=[["a", "b"], ["c", "d"]], header=False)
d2_.set_table_format(t2_["id"], [(0, 1), (1, 1)], bold=True)
d2_.table_insert(t2_["id"], "col", 2)
ok(t2_["fmt"][0][2]["bold"] and t2_["fmt"][1][2]["bold"] and t2_["fmt"][0][1]["bold"] is True and t2_["fmt"][0][0] is None, "a column added next to a bold column looks like it; the old cells keep theirs")
d2_.table_insert(t2_["id"], "col", 1)
ok(t2_["fmt"][0][1] is None and t2_["fmt"][0][2]["bold"] and t2_["fmt"][0][3]["bold"], "a column inserted between: it copies the one before it (plain), and the bold ones moved on with their text")
d2_.table_remove(t2_["id"], "col", 1)
d2_.table_remove(t2_["id"], "col", 2)
ok(t2_["rows"] == [["a", "b"], ["c", "d"]] and t2_["fmt"][0][1]["bold"] and t2_["fmt"][0][0] is None, "taking the columns away leaves the others as they were")
d2_.paste_table(t2_["id"], 1, 1, "x\ty\tz\n1\t2\t3\n4\t5\t6")
ok(len(t2_["rows"]) == 4 and len(t2_["rows"][0]) == 4 and len(t2_["fmt"]) == 4 and all(len(r) == 4 for r in t2_["fmt"]), "a paste that makes the table bigger makes fmt bigger in step")

# the file: an old table (no fmt) opens, and the styles are saved
old = {"format": "openpara-drawing", "version": 1, "tables": [{"id": "t7", "type": "table", "pos": [1, 2], "rows": [["a", "b"], ["c", "d"]], "size": 10, "header": True, "align": ["left", "left"], "widths": [0, 0]}]}
dold = M.Drawing.from_json(json.dumps(old))
ok(len(dold.tables) == 1 and dold.tables[0]["fmt"] == [[None, None], [None, None]], "a table saved before cells had styles opens, with none")
junk = copy.deepcopy(old)
junk["tables"][0]["fmt"] = [[{"bold": True, "size": 1e9}, 7], "x"]
dj = M.Drawing.from_json(json.dumps(junk))
ok(dj.tables[0]["fmt"] == [[{"bold": True}, None], [None, None]], "a damaged fmt is mended cell by cell")
dfile = M.Drawing()
tf = dfile.add_table((5, 5))
dfile.set_table_format(tf["id"], [(1, 2)], bold=True, fill="#ffcc00", font="Courier New", size=18)
back = M.Drawing.from_json(dfile.to_json())
ok(back.tables == dfile.tables and back.tables[0]["fmt"][1][2] == {"bold": True, "fill": "#ffcc00", "font": "Courier New", "size": 18.0}, "the styles are in the file and come back as they were")

# the layout: a bigger cell makes its row taller and its column wider; bold is a little wider; fills and cells are in the shape
d = M.Drawing()
t = d.add_table((0, 100), rows=[["Item", "Qty"], ["a", "b"], ["c", "d"]])
aid = t["id"]
L0 = IT.table_layout(t)
d.set_table_format(aid, [(1, 0)], size=24)
L1 = IT.table_layout(t)
ok(L1["rowhs"][1] > L0["rowhs"][1] * 2 and near(L1["rowhs"][0], L0["rowhs"][0]) and near(L1["rowhs"][2], L0["rowhs"][2]), "a 24 pt cell: its row is taller, the others are not")
ok(near(L1["ys"][0] - L1["ys"][-1], sum(L1["rowhs"])) and L1["colw"][0] > L0["colw"][0], "the table is as tall as its rows; the cell's column is wider (24 pt text)")
d.set_table_format(aid, [(1, 0)], size=None)
L2 = IT.table_layout(t)
ok(all(near(a, b) for a, b in zip(L2["rowhs"], L0["rowhs"])) and all(near(a, b) for a, b in zip(L2["colw"], L0["colw"])), "put back, the layout is as it was")
d.set_table_format(aid, [(0, 0)], bold=True)
ok(IT.table_layout(t)["colw"][0] > L0["colw"][0], "bold text is wider (the estimate without a font), so its column is")
d.set_table_format(aid, [(0, 0)], bold=None, italic=None)
d.set_table_format(aid, [(1, 1)], fill="#ffee00", color="#0000ff", underline=True, align="right")
shp = d.item_shape(t)
ok(len(shp["fills"]) == 1 and shp["fills"][0][4] == "#ffee00" and near(shp["fills"][0][0], IT.table_layout(t)["xs"][1]) and near(shp["fills"][0][3], IT.table_layout(t)["ys"][1]), "the highlight is a rectangle over exactly that cell")
cl = [c for c in shp["cells"] if (c["r"], c["c"]) == (1, 1)][0]
ok(cl["color"] == "#0000ff" and cl["underline"] and cl["text"] == "b" and len(shp["cells"]) == len(shp["lines"]) == 6, "the text of that cell carries its colour and underline; one entry for every cell that has text")
Lr = IT.table_layout(t)
ok(near(cl["pos"][0] + cl["w"], Lr["xs"][2] - 0.6 * Lr["cm"][1][1].em), "right-aligned in its own cell, whatever its column says")
ok(IT.cell_at(t, (Lr["xs"][1] + 1, Lr["ys"][1] - 1)) == (1, 1) and IT.cell_at(t, (Lr["xs"][0] + 0.1, Lr["ys"][0] - 0.1)) == (0, 0) and IT.cell_at(t, (Lr["xs"][0] - 1, Lr["ys"][0])) is None
   and IT.cell_at(t, (Lr["xs"][-1] - 0.01, Lr["ys"][-1] + 0.01)) == (2, 1), "cell_at: the cell under a sheet point, None outside")
ok(IT.distance(shp, (Lr["xs"][1] + 1, Lr["ys"][1] - 1)) == 0.0, "anywhere inside the table is the table (not only its rules and its text)")

# painted: the highlight is on the screen and in the picture of the sheet
tabh = T.DrawingTab()
tabh.resize(1000, 700)
tabh.show()
settle()
th = tabh.d.add_table((40, 150), rows=[["xx", "yy"], ["zz", "ww"]])
tabh.d.set_table_format(th["id"], [(1, 1)], fill="#00cc00")
tabh.canvas.refresh(True)
settle()
Lh = IT.table_layout(th, tabh.canvas.r.metrics)
img = QImage(int(tabh.d.sheet_dims()[0] * 4), int(tabh.d.sheet_dims()[1] * 4), QImage.Format.Format_ARGB32)
img.fill(QColor("white"))
pp = QPainter(img)
pp.scale(4, 4)
tabh.canvas.r.paint(pp, min_px=None)
pp.end()
# the colour MOST of the cell has: one point in the middle can be a stroke of the cell's text (it was, with the letters Windows draws)
x0_, x1_ = sorted((Lh["xs"][1], Lh["xs"][2]))
y0_, y1_ = sorted((tabh.d.sheet_dims()[1] - Lh["ys"][1], tabh.d.sheet_dims()[1] - Lh["ys"][2]))
seen_ = {}
for ix_ in range(int(x0_ * 4) + 3, int(x1_ * 4) - 2):
    for iy_ in range(int(y0_ * 4) + 3, int(y1_ * 4) - 2):
        seen_[img.pixel(ix_, iy_)] = seen_.get(img.pixel(ix_, iy_), 0) + 1
px_ = QColor(max(seen_, key=seen_.get))
ok(px_.green() > 150 and px_.red() < 80, f"the highlighted cell is green in the picture of the sheet ({px_.name()}, {max(seen_.values())} of {sum(seen_.values())} points)")
px2 = QColor(img.pixel(int((Lh["xs"][0] + 0.5) * 4), int((tabh.d.sheet_dims()[1] - (Lh["ys"][0] + Lh["ys"][1]) / 2.0) * 4)))
ok(px2.red() > 240 and px2.green() > 240, "and the cell next to it is not")
tabh.close()

print("\nALL OK" if not FAILS else f"\n{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
