"""Drawings (dev add-on drawings): DRW-12, merging the cells of a table by hand.  Nothing is merged unless a person does it (a new table is the same bill of materials as before); pick two cells or
more (drag, or Shift-click) and Merge cells (the right click, or the Details) joins them into one: the text and look of the first cell over all of it, no rule inside, one fill, the text aligned
across it.  A click on any part of it picks all of it; typing, pasting, Delete, copy work on it like on any cell; inserting or deleting a row or column through it stretches or shrinks it;
Unmerge cells takes it apart.  It is saved with the drawing and is the same in the picture of the sheet and in the PDF.   python test_dr_merge.py"""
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
from PyQt6.QtWidgets import QApplication, QMenu

app = QApplication([])
import pm_app
pm_app.apply_theme(app)
import dr_items as IT
import dr_model as M
import dr_render as R
import dr_tab as T
import dr_tabledit as TE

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


def grid(n_r, n_c):
    return [[f"r{i}c{j}" for j in range(n_c)] for i in range(n_r)]


# ---------------------------------------------------------------------------------------------------------------------------- nothing is merged by itself
d = M.Drawing()
t = d.add_table((50, 150))
aid = t["id"]
ok("merges" not in t and "merges" not in IT.new_table((0, 0)), "a new table (the bill of materials) has no merge, and no 'merges' at all")
ok(IT.table_merges(t) == [] and IT.merge_map(t) == {} and IT.merge_at(t, 0, 0) is None and len(IT.visible_cells(t)) == 16, "no merged cell: every cell is its own, all 16 are seen")
L0 = IT.table_layout(t)
S0 = IT.table_shape(t)
ok(len(S0["segs"]) == 1 + 2 + 3 and len(S0["heavy"]) == 1 and len(S0["cells"]) == 4, "its rules and its text are what they were (the outline, 2 rows' rules, 3 columns', the heavy one, 4 headings)")
ok(refuses(d.merge_cells, aid, 0, 0, 0, 0) is not None and "two cells" in refuses(d.merge_cells, aid, 0, 0, 0, 0), "one cell cannot be merged: 'Pick two cells or more'")
ok(refuses(d.merge_cells, aid, 0, 0, 9, 9) is not None and refuses(d.merge_cells, aid, -1, 0, 1, 1) is not None, "cells that are not in the table are refused")
ok(refuses(d.unmerge_cells, aid, 0, 0, 3, 3) is not None and "no merged cell" in refuses(d.unmerge_cells, aid, 0, 0, 3, 3).lower(), "there is nothing to take apart where nothing is merged")
ok("merges" not in t, "(and a refusal changes nothing)")

# ---------------------------------------------------------------------------------------------------------------------------- a title row
d.table_insert(aid, "row", 0)
d.set_table_cells(aid, {(0, 0): "BOM"})
t = d.table(aid)
before = copy.deepcopy(t)
box, dropped = d.merge_cells(aid, 0, 0, 0, 3)
ok(box == (0, 0, 0, 3) and dropped == 0 and t["merges"] == [[0, 0, 0, 3]], "the first row merged: one merged cell over the 4 columns, nothing lost")
ok(t["rows"][0] == ["BOM", "", "", ""] and t["rows"][1] == ["Item", "Qty", "Part number", "Description"], "the title is kept, the headings under it are as they were")
ok(IT.merge_at(t, 0, 2) == (0, 0, 0, 3) and IT.merge_at(t, 1, 2) is None and len(IT.visible_cells(t)) == 20 - 3, "a cell of it knows its merge; 17 cells are seen (the 3 under the title are not)")
ok(refuses(d.merge_cells, aid, 0, 0, 0, 3) is not None and "already" in refuses(d.merge_cells, aid, 0, 0, 0, 3), "the same cells again: 'merged already'")
L = IT.table_layout(t)
nom = copy.deepcopy(t)
nom.pop("merges")
ok(L["colw"] == IT.table_layout(nom)["colw"] and L["rowhs"] == IT.table_layout(nom)["rowhs"], "a short title does not widen a column (the columns are what the headings need)")
S = IT.table_shape(t)
xs, ys = L["xs"], L["ys"]
verts = [sg for sg in S["segs"] if len(sg) == 2 and near(sg[0][0], sg[1][0]) and xs[0] + 1e-9 < sg[0][0] < xs[-1] - 1e-9]
ok(len(verts) == 3 and all(near(max(p[1] for p in sg), ys[1]) and near(min(p[1] for p in sg), ys[-1]) for sg in verts), "the 3 rules between the columns start under the title: none runs through the merged cell")
ok(len(S["heavy"]) == 1 and near(S["heavy"][0][0][0], xs[0]) and near(S["heavy"][0][1][0], xs[-1]) and near(S["heavy"][0][0][1], ys[1]), "the heavy rule is under the first row, all across")
ok(len(S["segs"]) == 1 + 3 + 3, "the other rules: the outline, 3 rows' rules, 3 columns' (each one piece)")
c0 = [c for c in S["cells"] if (c["r"], c["c"]) == (0, 0)][0]
ok(near(c0["pos"][0] + c0["w"] / 2.0, (xs[0] + xs[-1]) / 2.0, 1e-6), "the title is centred across the whole table (the first column is centred)")
ok(len(S["cells"]) == 1 + 4 and not any((c["r"], c["c"]) in ((0, 1), (0, 2), (0, 3)) for c in S["cells"]), "only the first cell of it writes")
d.set_table_format(aid, [(0, 0)], align="left")
c0 = [c for c in IT.table_shape(t)["cells"] if (c["r"], c["c"]) == (0, 0)][0]
ok(near(c0["pos"][0], xs[0] + 0.6 * L["m"].em), "left aligned: the title starts at the left of the whole table")
d.set_table_format(aid, [(0, 0)], align="right")
c0 = [c for c in IT.table_shape(t)["cells"] if (c["r"], c["c"]) == (0, 0)][0]
ok(near(c0["pos"][0] + c0["w"], xs[-1] - 0.6 * L["m"].em), "right aligned: it ends at the right of the whole table")
d.set_table_format(aid, [(0, 0)], align=None, fill="#ffee00")
d.set_table_format(aid, [(0, 2)], fill="#00ff00")
fl = IT.table_shape(t)["fills"]
ok(len(fl) == 1 and fl[0][4] == "#ffee00" and near(fl[0][0], xs[0]) and near(fl[0][2], xs[-1]) and near(fl[0][3], ys[0]) and near(fl[0][1], ys[1]), "one fill over the whole merged cell (a style on a cell under it is not shown)")
d.set_table_format(aid, [(0, 2)], reset=True)

# a title wider than the table makes the columns it covers wider, all the same
d.set_table_cells(aid, {(0, 0): "A long title: this one is wider than the four columns of the table"})
L2 = IT.table_layout(t)
m_ = L2["m"]
need = m_.width(t["rows"][0][0]) + 1.2 * m_.em
ok(sum(L["colw"]) < need and near(sum(L2["colw"]), need, 1e-6), f"a title wider than the table makes the table as wide as it needs ({sum(L['colw']):.1f} -> {sum(L2['colw']):.1f} mm)")
grow = [a - b for a, b in zip(L2["colw"], L["colw"])]
ok(max(grow) - min(grow) < 1e-9 and grow[0] > 0, "every column it covers grows by the same")
d.set_table_cells(aid, {(0, 0): "BOM"})
d.set_table_format(aid, [(0, 0)], reset=True)

# ---------------------------------------------------------------------------------------------------------------------------- text of the other cells, unmerge
d2 = M.Drawing()
g = d2.add_table((0, 100), rows=grid(4, 4), header=False)
gid = g["id"]
box, dropped = d2.merge_cells(gid, 1, 1, 2, 2)
ok(box == (1, 1, 2, 2) and dropped == 3 and g["rows"][1][1] == "r1c1" and g["rows"][1][2] == g["rows"][2][1] == g["rows"][2][2] == "", "a block of 2 x 2: the first cell's text stays, the other three lose theirs (3 dropped)")
Lg = IT.table_layout(g)
Sg = IT.table_shape(g)
hor = [sg for sg in Sg["segs"] if len(sg) == 2 and near(sg[0][1], sg[1][1]) and Lg["ys"][0] > sg[0][1] > Lg["ys"][-1]]
ok(not any(near(sg[0][1], Lg["ys"][2]) and sg[0][0] < Lg["xs"][3] - 1e-9 and sg[1][0] > Lg["xs"][1] + 1e-9 and min(sg[0][0], sg[1][0]) < Lg["xs"][3] - 1e-9 and max(sg[0][0], sg[1][0]) > Lg["xs"][1] + 1e-9
              and min(sg[0][0], sg[1][0]) >= Lg["xs"][1] - 1e-9 and max(sg[0][0], sg[1][0]) <= Lg["xs"][3] + 1e-9 for sg in hor),
   "no rule runs through the middle of it, across or down")
vert_mid = [sg for sg in Sg["segs"] if len(sg) == 2 and near(sg[0][0], sg[1][0]) and near(sg[0][0], Lg["xs"][2])]
ok(all(not (min(p[1] for p in sg) < Lg["ys"][2] < max(p[1] for p in sg)) for sg in vert_mid), "(the rule between its two columns is broken at it)")
ct = [c for c in Sg["cells"] if c["text"] == "r1c1"][0]
yc = ct["pos"][1] + 0.5 * (Lg["m"].cap)
ok(near(yc, (Lg["ys"][1] + Lg["ys"][3]) / 2.0, 1e-6) and near(ct["pos"][0], Lg["xs"][1] + 0.6 * Lg["m"].em), "its text is in the middle of its two rows")
ok(not any(c["text"] in ("r1c2", "r2c1", "r2c2") for c in Sg["cells"]) and len(Sg["cells"]) == 16 - 3, "the three cells under it say nothing in the picture")
d2.set_table_format(gid, [(1, 1)], bold=True, fill="#ffee00", color="#0000ff")
n = d2.unmerge_cells(gid, 1, 1, 1, 1)
ok(n == 1 and "merges" not in g, "unmerged: no merge is left (and no 'merges' key)")
ok(g["rows"][1][2] == "" and g["rows"][2][2] == "" and g["rows"][1][1] == "r1c1", "the cells are empty again, the first one has its text")
ok(all(IT.cell_style(g, r, c)["bold"] and IT.cell_style(g, r, c)["fill"] == "#ffee00" and IT.cell_style(g, r, c)["color"] == "#0000ff" for r in (1, 2) for c in (1, 2)), "each of the four cells has the look the merged cell had")
ok(not IT.cell_style(g, 0, 0)["bold"] and not IT.cell_style(g, 3, 3)["bold"], "(the cells around it were not touched)")

# ---------------------------------------------------------------------------------------------------------------------------- mending (what a file holds)
bad = {"id": "t9", "type": "table", "pos": [0, 0], "rows": grid(3, 3), "merges": [[0, 0, 1, 1], [1, 1, 2, 2], [0, 2, 0, 2], [5, 5, 9, 9], [2, 2, 2, 0], "x", [0, 1], None, [1.0, 0, 0, 1]]}
IT.clean_table(bad)
ok(bad["merges"] == [[0, 0, 1, 1], [2, 0, 2, 2]], f"a file's merges are mended: one that is over another, one cell, outside the table, damaged all go {bad['merges']}")
ok(bad["rows"][0] == ["r0c0", "", "r0c2"] and bad["rows"][1] == ["", "", "r1c2"] and bad["rows"][2] == ["r2c0", "", ""], "the cells a merge hides say nothing")
ok(IT.clean_table({"type": "table", "pos": [0, 0], "rows": grid(2, 2), "merges": "all"}).get("merges") is None and IT.clean_table({"type": "table", "pos": [0, 0], "rows": grid(2, 2), "merges": []}).get("merges", 1) == 1,
   "no merges (or nonsense) is no 'merges' key")
sm = IT.clean_table({"type": "table", "pos": [0, 0], "rows": grid(3, 3), "merges": [[3, 3, 0, 0]]})
ok(sm["merges"] == [[0, 0, 2, 2]], "corners in any order are the same rectangle")
js = M.Drawing.from_json(d.to_json())
ok(js.tables == d.tables and js.table(aid)["merges"] == [[0, 0, 0, 3]], "a saved drawing opens with its merges")
old = json.loads(d.to_json())
old["tables"] = [{k: v for k, v in tt.items() if k != "merges"} for tt in old["tables"]]
d_old = M.Drawing.from_json(json.dumps(old))
ok(d_old.table(aid)["rows"] == d.table(aid)["rows"] and "merges" not in d_old.table(aid), "a drawing without merges (every older one) opens as it was")
ok(IT.expand_box(IT.clean_table({"type": "table", "pos": [0, 0], "rows": grid(5, 4), "merges": [[1, 1, 2, 2], [3, 0, 3, 1]]}), (2, 2, 3, 3)) == (1, 0, 3, 3),
   "a box that touches merged cells is grown to hold them whole (and the ones those touch)")

# ---------------------------------------------------------------------------------------------------------------------------- rows and columns through a merge
def merged(r0, c0, r1, c1, nr=5, nc=4):
    dd = M.Drawing()
    tt = dd.add_table((0, 100), rows=grid(nr, nc), header=False)
    dd.merge_cells(tt["id"], r0, c0, r1, c1)
    return dd, tt


for at, want, what in ((0, [2, 1, 3, 2], "above it: it moves down"), (1, [2, 1, 3, 2], "at its first row: it moves down"), (2, [1, 1, 3, 2], "between its rows: it stretches"),
                       (3, [1, 1, 2, 2], "under it: nothing"), (5, [1, 1, 2, 2], "at the end: nothing")):
    dd, tt = merged(1, 1, 2, 2)
    dd.table_insert(tt["id"], "row", at)
    ok(tt["merges"] == [want], f"a row inserted {what} {tt['merges']}")
for at, want, what in ((0, [1, 2, 2, 3], "left of it: it moves right"), (1, [1, 2, 2, 3], "at its first column: it moves right"), (2, [1, 1, 2, 3], "between its columns: it stretches"), (3, [1, 1, 2, 2], "right of it: nothing")):
    dd, tt = merged(1, 1, 2, 2)
    dd.table_insert(tt["id"], "col", at)
    ok(tt["merges"] == [want], f"a column inserted {what} {tt['merges']}")
for at, want, what in ((0, [0, 1, 1, 2], "above it: it moves up"), (1, [1, 1, 1, 2], "its first row: it is one row less"), (2, [1, 1, 1, 2], "its last row: one row less"), (3, [1, 1, 2, 2], "under it: nothing")):
    dd, tt = merged(1, 1, 2, 2)
    dd.table_remove(tt["id"], "row", at)
    ok(tt["merges"] == [want], f"a row deleted {what} {tt['merges']}")
for at, want, what in ((0, [1, 0, 2, 1], "left of it: it moves left"), (1, [1, 1, 2, 1], "its first column: one column less"), (2, [1, 1, 2, 1], "its last column: one column less"), (3, [1, 1, 2, 2], "right of it: nothing")):
    dd, tt = merged(1, 1, 2, 2)
    dd.table_remove(tt["id"], "col", at)
    ok(tt["merges"] == [want], f"a column deleted {what} {tt['merges']}")
dd, tt = merged(1, 1, 1, 2)
dd.table_remove(tt["id"], "row", 1)
ok("merges" not in tt, "a merged cell in one row goes with its row")
dd, tt = merged(1, 1, 1, 2)
dd.table_remove(tt["id"], "col", 1)
ok("merges" not in tt, "a merged cell of two cells that loses a column is a cell: no merge is left")
dd, tt = merged(0, 0, 1, 1)
dd.set_table_cells(tt["id"], {(0, 0): "keep"})
dd.table_remove(tt["id"], "row", 0)
ok(tt["merges"] == [[0, 0, 0, 1]] and tt["rows"][0] == ["", "", "r1c2", "r1c3"], "the row that held the text of a merged cell is gone with its text; the rest of the merged cell is a cell of the next row")
dd, tt = merged(1, 1, 2, 2)
dd.merge_cells(tt["id"], 2, 0, 3, 1)                              # touches the first one: both are taken in whole
ok(tt["merges"] == [[1, 0, 3, 2]], f"merging cells that touch a merged cell takes the whole of it {tt['merges']}")

# ---------------------------------------------------------------------------------------------------------------------------- typing and pasting into a merged cell
dd, tt = merged(0, 0, 0, 3, nr=3)
ti = tt["id"]
dd.set_table_cells(ti, {(0, 2): "typed in a hidden cell"})
ok(tt["rows"][0] == ["typed in a hidden cell", "", "", ""], "text given to a cell that is under a merged cell is the merged cell's")
dd.set_table_cells(ti, {(0, 2): "", (0, 0): "kept"})
ok(tt["rows"][0][0] == "kept", "(and the merged cell's own text wins over it, in whatever order)")
rep = {}
ok(dd.paste_table(ti, 0, 0, "Title", rep) == (1, 1, False) and tt["rows"][0] == ["Title", "", "", ""] and rep == {"skipped": 0}, "a pasted value goes into the merged cell like into any cell")
rep = {}
res = dd.paste_table(ti, 0, 0, "a\tb\tc\nd\te\tf", rep)
ok(res == (2, 3, False) and rep["skipped"] == 2 and tt["rows"][0] == ["a", "", "", ""] and tt["rows"][1][:3] == ["d", "e", "f"], f"a block that runs over it: the merged cell takes the first value, 2 more are left out {res} {rep}")
dd2, tt2 = merged(0, 1, 0, 2, nr=3, nc=4)
rep = {}
dd2.paste_table(tt2["id"], 0, 0, "x\ty\tz\tw", rep)
ok(tt2["rows"][0] == ["x", "y", "", "w"] and rep["skipped"] == 1, f"a row of values that starts before it: the merged cell is one cell in the row {tt2['rows'][0]}")
rep = {}
dd2.paste_table(tt2["id"], 0, 2, "q", rep)
ok(tt2["rows"][0][1] == "q" and tt2["rows"][0][2] == "", "(a value pasted on a part of it that is hidden goes to the merged cell)")
ok(dd.paste_table(ti, 0, 0, "only\tthis") == (1, 2, False) and tt["merges"] == [[0, 0, 0, 3]], "pasting never merges or unmerges anything")

# ---------------------------------------------------------------------------------------------------------------------------- the window
tmp = tempfile.mkdtemp(prefix="dr_merge_")
tab = T.DrawingTab()
tab.resize(1250, 800)
tab.show()
settle()
cv = tab.canvas
out = tab.outline
te = cv.te
at = lambda x, y: cv.to_screen(x, y).toPoint()
tab.ribbon.setCurrentIndex(1)
tab.act["table"].click()
settle()
QTest.mouseMove(cv, at(60, 160))
QTest.mouseClick(cv, Qt.MouseButton.LeftButton, pos=at(60, 160))
settle()
tid = tab.d.tables[0]["id"]
ok(len(tab.d.tables) == 1 and cv.sel_annot == tid and te.tid == tid, "a table is on the sheet and picked")
ok(hasattr(out, "t_merge") and hasattr(out, "t_unmerge") and out.t_merge.text() == "Merge cells" and out.t_unmerge.text() == "Unmerge cells", "the Details of a table have Merge cells and Unmerge cells")
ok(not out.t_merge.isEnabled() and not out.t_unmerge.isEnabled(), "with the whole table picked neither is available yet... " + str((out.t_merge.isEnabled(), out.t_unmerge.isEnabled())))
GUT = lambda: 11.0 / cv.k


def lay():
    return IT.table_layout(tab.d.table(tid), cv.r.metrics)


def col_strip(c):
    L = lay()
    return (L["xs"][c] + L["xs"][c + 1]) / 2, L["ys"][0] + GUT() / 2


def cell_pt(r, c):
    L = lay()
    return (L["xs"][c] + L["xs"][c + 1]) / 2, (L["ys"][r] + L["ys"][r + 1]) / 2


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


def labels():
    return [x[0] for x in FakeMenu.shown]


# a title row above the headings (as a person adds one)
tab.table_edit(tab.d.table_insert, tid, "row", 0)
settle()
tab.set_table_cells(tid, {(0, 0): "BOM", (0, 2): "to be dropped"})
settle()
N0 = len(tab.undo_stack)

click(cell_pt(0, 0))
right_click(cell_pt(0, 0), "")
ok("Merge cells" not in labels() and "Unmerge cells" not in labels(), "with one cell picked the menu has no Merge cells (a single cell has nothing to join)")
ok(not out.t_merge.isEnabled() and not out.t_unmerge.isEnabled(), "and neither button is available")
drag(cell_pt(0, 0), cell_pt(0, 3))
ok(te.box() == (0, 0, 0, 3) and out.t_pick.text() == "A1:D1", "dragging across the first row picks A1:D1")
ok(out.t_merge.isEnabled() and not out.t_unmerge.isEnabled(), "Merge cells is available, Unmerge cells is not")
right_click(cell_pt(0, 1), "")
ok("Merge cells" in labels() and "Unmerge cells" not in labels() and dict(FakeMenu.shown)["Merge cells"], f"the menu offers Merge cells {labels()}")
n1 = len(tab.undo_stack)
right_click(cell_pt(0, 1), "Merge cells")
t_ = tab.d.table(tid)
ok(t_["merges"] == [[0, 0, 0, 3]] and len(tab.undo_stack) == n1 + 1, "Merge cells from the menu: one merged cell, one step to undo")
ok(t_["rows"][0] == ["BOM", "", "", ""], "the text of the other cells is dropped, the title is kept")
ok("Cells merged" in tab.hint_lbl.text() and "1 other cell was dropped" in tab.hint_lbl.text() and "Ctrl+Z" in tab.hint_lbl.text(), f"the hint says so: {tab.hint_lbl.text()}")
ok(te.box() == (0, 0, 0, 3) and out.t_pick.text() == "A1:D1" and not out.t_merge.isEnabled() and out.t_unmerge.isEnabled(), "it is picked, as the one cell it is: Unmerge cells is available, Merge cells is not")
tab.do_undo()
settle()
ok("merges" not in tab.d.table(tid) and tab.d.table(tid)["rows"][0] == ["BOM", "", "to be dropped", ""] and len(tab.undo_stack) == N0, "undo takes the merge away and brings the text back")
tab.do_redo() if hasattr(tab, "do_redo") else None
settle()
if not tab.d.table(tid).get("merges"):                               # (no redo here: do it again)
    drag(cell_pt(0, 0), cell_pt(0, 3))
    out.t_merge.click()
    settle()
ok(tab.d.table(tid)["merges"] == [[0, 0, 0, 3]], "(merged again)")

# picking
click(cell_pt(1, 1))
ok(te.box() == (1, 1, 1, 1), "a click elsewhere picks that cell")
click(cell_pt(0, 2))
ok(te.box() == (0, 0, 0, 3) and out.t_pick.text() == "A1:D1", "a click on any part of the merged cell picks all of it")
click(cell_pt(0, 3))
ok(te.box() == (0, 0, 0, 3), "also the last part")
click(cell_pt(1, 2))
click(cell_pt(0, 1), Qt.KeyboardModifier.ShiftModifier)
ok(te.box() == (0, 0, 1, 3), f"Shift-click from a cell to a merged one picks the box that holds all of it {te.box()}")
drag(cell_pt(1, 0), cell_pt(0, 1))
ok(te.box() == (0, 0, 1, 3), f"a drag that ends on a merged cell holds all of it {te.box()}")

# typing in it
click(cell_pt(0, 2))
N1 = len(tab.undo_stack)
QTest.mouseDClick(cv, Qt.MouseButton.LeftButton, pos=at(*cell_pt(0, 3)))
settle()
L = lay()
ok(te.edit is not None and (te.edit["r"], te.edit["c"]) == (0, 0), "a double click on a part of it opens the text box of the merged cell (its first cell)")
w = te.edit["w"]
ok(w.width() >= (L["xs"][-1] - L["xs"][0]) * cv.k - 3 and abs(w.x() - at(L["xs"][0], L["ys"][0]).x()) <= 2, f"the text box is as wide as the whole merged cell ({w.width()} px, the table is {(L['xs'][-1] - L['xs'][0]) * cv.k:.0f})")
w.setText("BOM  Frame 7")
QTest.keyClick(w, Qt.Key.Key_Escape)
settle()
ok(tab.d.table(tid)["rows"][0][0] == "BOM" and len(tab.undo_stack) == N1, "Esc drops what was typed")
click(cell_pt(0, 1))
QTest.keyClick(cv, Qt.Key.Key_F2)
settle()
w = te.edit["w"]
w.setText("Frame 7")
QTest.keyClick(w, Qt.Key.Key_Return)
settle()
ok(tab.d.table(tid)["rows"][0] == ["Frame 7", "", "", ""] and len(tab.undo_stack) == N1 + 1, "F2 and Enter keep it in the first cell: one step")
ok(te.box() == (1, 0, 1, 0), f"Enter goes on to the cell under the merged cell {te.box()}")
click(cell_pt(0, 3))
QTest.keyClick(cv, Qt.Key.Key_X)
settle()
ok(te.edit is not None and te.edit["w"].text() == "x" and (te.edit["r"], te.edit["c"]) == (0, 0), "typing on the picked merged cell starts the text of it")
QTest.keyClick(te.edit["w"], Qt.Key.Key_Escape)
settle()

# pasting
from PyQt6.QtWidgets import QApplication as _A
click(cell_pt(0, 2))
n_p = len(tab.undo_stack)
_A.clipboard().setText("Pasted title")
QTest.keyClick(cv, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
settle()
ok(tab.d.table(tid)["rows"][0] == ["Pasted title", "", "", ""] and len(tab.undo_stack) == n_p + 1, "Ctrl+V on the merged cell puts the text in it: one step")
ok(tab.d.table(tid)["merges"] == [[0, 0, 0, 3]] and te.box() == (0, 0, 0, 3), "the merge is still there, and it is still picked")
ok("Pasted 1 row of 1 cell" in tab.hint_lbl.text(), f"the hint says what went in: {tab.hint_lbl.text()}")
_A.clipboard().setText("a\tb\tc")
QTest.keyClick(cv, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
settle()
ok(tab.d.table(tid)["rows"][0] == ["a", "", "", ""] and "2 more values" in tab.hint_lbl.text() and "merged cell" in tab.hint_lbl.text(), f"a row of three: the merged cell takes the first, the hint says 2 were left out: {tab.hint_lbl.text()}")
tab.do_undo()
tab.do_undo()
settle()
_A.clipboard().setText("x\ty\tz\tw")
click(cell_pt(1, 0))
n_p = len(tab.undo_stack)
QTest.keyClick(cv, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
settle()
ok(tab.d.table(tid)["rows"][1] == ["x", "y", "z", "w"], "pasting under a merged cell is as always")
tab.do_undo()
settle()

# copy and clear
click(cell_pt(0, 1))
QTest.keyClick(cv, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
ok(_A.clipboard().text() == "Frame 7\t\t\t", f"Ctrl+C copies the merged cell as spreadsheets do: its text, then empty cells {_A.clipboard().text()!r}")
n_c = len(tab.undo_stack)
QTest.keyClick(cv, Qt.Key.Key_Delete)
settle()
ok(tab.d.table(tid)["rows"][0] == ["", "", "", ""] and tab.d.table(tid)["merges"] == [[0, 0, 0, 3]] and len(tab.undo_stack) == n_c + 1, "Delete empties the merged cell and keeps it merged: one step")
tab.do_undo()
settle()

# looks
click(cell_pt(0, 2))
n_l = len(tab.undo_stack)
out.t_bold.click()
settle()
t_ = tab.d.table(tid)
ok(IT.cell_style(t_, 0, 0)["bold"] and len(tab.undo_stack) == n_l + 1 and out.t_bold.isChecked(), "Bold on the merged cell is the look of its first cell (one step), and the button shows it")
out.t_al["right"].click()
settle()
ok(IT.cell_style(t_, 0, 0)["align"] == "right", "the alignment buttons set how its text sits across it")
c_ = [c for c in IT.table_shape(t_, cv.r.metrics)["cells"] if (c["r"], c["c"]) == (0, 0)][0]
ok(near(lay()["xs"][-1] - c_["pos"][0] - c_["w"], 0.6 * lay()["m"].em), "(its text ends at the right of the whole table)")
tab.do_undo()
tab.do_undo()
settle()

# keys
click(cell_pt(0, 1))
QTest.keyClick(cv, Qt.Key.Key_Down)
ok(te.box() == (1, 1, 1, 1), f"the arrow down leaves a merged cell for the cell under it {te.box()}")
click(cell_pt(0, 1))
QTest.keyClick(cv, Qt.Key.Key_Tab)
ok(te.box() == (1, 0, 1, 0), f"Tab from a merged row goes to the first cell of the next row {te.box()}")
click(cell_pt(0, 0))
QTest.keyClick(cv, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
ok(te.box() == (0, 0, 1, 3), f"Shift + arrow grows the pick over it whole {te.box()}")
QTest.keyClick(cv, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
ok(te.box() == (0, 0, 4, 3), "Ctrl+A picks everything")

# unmerge: the menu, the Details
click(cell_pt(0, 3))
right_click(cell_pt(0, 3), "")
ok("Unmerge cells" in labels() and "Merge cells" not in labels(), f"on a merged cell the menu has Unmerge cells only {labels()}")
n_u = len(tab.undo_stack)
right_click(cell_pt(0, 3), "Unmerge cells")
ok("merges" not in tab.d.table(tid) and tab.d.table(tid)["rows"][0] == ["Frame 7", "", "", ""] and len(tab.undo_stack) == n_u + 1, "Unmerge cells from the menu: four cells again, the text in the first, one step")
ok(te.box() == (0, 0, 0, 3) and out.t_merge.isEnabled() and not out.t_unmerge.isEnabled(), "the four cells stay picked: Merge cells is available again")
out.t_merge.click()
settle()
ok(tab.d.table(tid)["merges"] == [[0, 0, 0, 3]] and len(tab.undo_stack) == n_u + 2, "the Merge cells button of the Details does it too")
out.t_unmerge.click()
settle()
ok("merges" not in tab.d.table(tid) and len(tab.undo_stack) == n_u + 3, "and the Unmerge cells button takes it apart")
tab.do_undo()
settle()

# rows and columns through it, from the window
click(cell_pt(0, 1))
right_click(cell_pt(0, 1), "Insert row below")
ok(tab.d.table(tid)["merges"] == [[0, 0, 0, 3]] and len(tab.d.table(tid)["rows"]) == 6, "a row inserted under it leaves it as it is")
tab.do_undo()
settle()
click(cell_pt(0, 1))
right_click(cell_pt(0, 1), "")
ok("Insert 4 columns right" in labels(), f"(with the merged cell picked the menu counts the four columns it holds {labels()})")
click(col_strip(1))
ok(te.kind == "cols" and te.box()[1] == 1 and te.box()[3] == 1, "the strip above the second column picks that column")
n_i = len(tab.undo_stack)
right_click(col_strip(1), "Insert column right")
ok(tab.d.table(tid)["merges"] == [[0, 0, 0, 4]] and len(tab.d.table(tid)["rows"][0]) == 5 and len(tab.undo_stack) == n_i + 1, f"a column inserted inside it stretches it {tab.d.table(tid)['merges']}")
click(col_strip(1))
n_i = len(tab.undo_stack)
right_click(col_strip(1), "Delete column")
ok(tab.d.table(tid)["merges"] == [[0, 0, 0, 3]] and len(tab.d.table(tid)["rows"][0]) == 4 and len(tab.undo_stack) == n_i + 1, f"and deleting one of its columns makes it one less {tab.d.table(tid)['merges']}")
tab.do_undo()
tab.do_undo()
settle()
ok(tab.d.table(tid)["merges"] == [[0, 0, 0, 3]] and len(tab.d.table(tid)["rows"][0]) == 4, "(undone)")

# merge two cells that are not a row, with the Shift-click
click(cell_pt(2, 1))
click(cell_pt(3, 2), Qt.KeyboardModifier.ShiftModifier)
ok(te.box() == (2, 1, 3, 2) and out.t_merge.isEnabled(), "a block of 2 x 2 picked with the Shift-click")
out.t_merge.click()
settle()
ok(tab.d.table(tid)["merges"] == [[0, 0, 0, 3], [2, 1, 3, 2]] and te.box() == (2, 1, 3, 2), f"merged: two merged cells in the table {tab.d.table(tid)['merges']}")
ok(not out.t_merge.isEnabled() and out.t_unmerge.isEnabled(), "(the pick is one merged cell)")

# the picture and the PDF
tbl = tab.d.table(tid)
L = lay()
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


def vline_dark(im, h, xmm, y0mm, y1mm):
    """How many pixels of the vertical stretch at x between y0 and y1 (mm, y up) are dark."""
    px = int(round(xmm * K))
    return sum(1 for yy in range(int((h - y0mm) * K), int((h - y1mm) * K)) if dark(im, px, yy))


im, H = sheet_picture(tab.d)
ys_, xs_ = L["ys"], L["xs"]
inside = vline_dark(im, H, xs_[1], ys_[0] - 0.45, ys_[1] + 0.45)
below = vline_dark(im, H, xs_[1], ys_[1] - 0.45, ys_[2] + 0.45)
ok(inside == 0 and below > 20, f"in the picture of the sheet there is no rule inside the merged title ({inside} dark pixels) and there is one under it ({below})")
blk = vline_dark(im, H, xs_[2], ys_[2] - 0.45, ys_[4] + 0.45)
ok(blk == 0, f"nor through the merged block of 2 x 2 ({blk})")
side = vline_dark(im, H, xs_[1], ys_[4] - 0.45, ys_[5] + 0.45)
ok(side > 20, "(the cells beside and under it keep theirs)")
heavy = sum(1 for yy in range(int((H - ys_[1] - 0.5) * K), int((H - ys_[1] + 0.5) * K)) if dark(im, int((xs_[1] + xs_[2]) / 2 * K), yy))
ok(heavy > 10, "the heavy rule is under the title row, in the picture")

import fitz
tab.set_table_cells(tid, {(2, 1): "Block"})
settle()
pdf = os.path.join(tmp, "merge.pdf")
ok(tab.export_pdf(pdf) == pdf and os.path.getsize(pdf) > 0, "exported")
page = fitz.open(pdf)[0]
words = page.get_text().split()
ok("Frame" in words and "Block" in words and "Item" in words and "Description" in words, f"the PDF has the text of the merged cells and of the others {words[:10]}")
pix = page.get_pixmap(dpi=200)
sw, sh = tab.d.sheet_dims()
fx, fy = pix.width / sw, pix.height / sh


def pdark(xmm, ymm):
    x, y = int(round(xmm * fx)), int(round((sh - ymm) * fy))
    return pix.pixel(x, y)[0] < 128 if hasattr(pix, "pixel") else False


ins = sum(1 for k in range(0, 60) if pdark(xs_[1], ys_[1] + 0.45 + (ys_[0] - ys_[1] - 0.9) * k / 60.0))
und = sum(1 for k in range(0, 60) if pdark(xs_[1], ys_[2] + 0.45 + (ys_[1] - ys_[2] - 0.9) * k / 60.0))
# (60 samples along the cell: the two at the ends touch the rules above and below it, and which pixel they fall on depends on the table's place on the sheet, which moves a little with the
# size of the canvas -- the ribbon is taller by its scroll bar in a narrow window, AUD-4; a rule through the cell would give about 60)
ok(ins <= 3 and und > 20, f"in the PDF too: no rule inside the merged title ({ins} dark samples), the rule is there under it ({und})")

# the file
path = os.path.join(tmp, "m.opdraw")
open(path, "w", encoding="utf-8").write(tab.d.to_json())
dr2 = M.Drawing.from_json(open(path, encoding="utf-8").read())
ok(dr2.tables == tab.d.tables and dr2.tables[0]["merges"] == [[0, 0, 0, 3], [2, 1, 3, 2]], "the saved file reopens with both merged cells")

# all of it takes back
while len(tab.undo_stack) > N0:
    tab.do_undo()
settle()
ok("merges" not in tab.d.table(tid), "undo takes every step back: nothing is merged")

print("\nALL OK" if not FAILS else f"\n{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
