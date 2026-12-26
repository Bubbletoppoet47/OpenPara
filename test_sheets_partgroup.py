"""Sheets window, Data > Part table (dev_addons/sheets/sh_tab.py, sh_partlink.py, sh_dialogs.py): the ribbon group (From part, Add item, Select table, Delete table: which are on, when),
the table written at the cursor (or under the sheet) as one undo step, the guide strip under the ribbon for the cell the cursor is on (label, unit, range, hint, and what is wrong with the value
in red), the red outline in the grid on a value the declaration refuses, Add item keeping what is typed, Select and Delete, several tables, and a sheet that is not in a Workbench block.
A stand-in for the Workbench's PartSource gives the parts (the real one is tested in test_wb_partsheet.py).   python test_sheets_partgroup.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(250, exit=True)
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
os.environ["OPARA_NO_UPDATE"] = "1"
atexit.register(shutil.rmtree, UD, True)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "dev_addons", "sheets"), os.path.join(HERE, "shared"), HERE]

from PyQt6.QtWidgets import QApplication

app = QApplication([])
import cfg_link as cl
import pm_model as pm
import unitctl
import sh_dialogs as D
import sh_partlink as pl
import sh_tab

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def part():
    d = pm.Document()
    d.params = {"Span": "4000", "Depth": "200", "A": "30"}
    d.param_kinds = {"A": "angle"}
    for k in ("g:Span", "g:Depth"):
        d.cfg_add_col(k)
    d.cfg_add("Large")
    d.cfg_set_cell("Large", "g:Span", 6000)
    return d


class Source:
    """What the Workbench's PartSource gives the window (parts, section, candidates, part_for, choose, chosen)."""

    def __init__(self, wired=True):
        self.doc, self.wired, self.picked = part(), wired, {}

    def parts(self):
        return [("P1", "Frame")] if self.wired else []

    def nothing_wired(self):
        return "No Part block is wired to this sheet."

    def chosen(self, pid):
        return self.picked.get(pid)

    def choose(self, pid, name):
        self.picked[pid] = name

    def part_for(self, name):
        return "P1" if self.wired else None

    def section(self, pid, name, keys=None):
        return cl.make_section(self.doc, name, keys, unit=unitctl.length_unit())      # (what the Workbench's source does: the table is in the length unit of File > Units)

    def names(self):
        return cl.known_names(self.doc)

    def candidates(self, pid, exclude=()):
        return [(k, lab, "Globals") for k, lab, _v in self.doc.cfg_candidates() if k not in exclude]


def fresh(wired=True):
    t = sh_tab.SheetsTab()
    src = Source(wired)
    if wired:
        t.attach_part_source(src)
    return t, src


def say(t):
    return t.status.text()


def help_of(t):
    return t.help.text()


# ---------------------------------------------------------------------------------------------------------------------------- the group
t, src = fresh(wired=False)
data = [i for i in range(t.ribbon.count()) if t.ribbon.tabText(i) == "Data"]
ok(bool(data), "the ribbon has a Data page")
for k in ("part_from", "part_add", "part_convert", "part_select", "part_delete"):
    ok(k in t.act, f"the Data page has the button {k}")
ok(not t.act["part_from"].isEnabled() and not t.act["part_add"].isEnabled() and not t.act["part_convert"].isEnabled() and not t.act["part_select"].isEnabled() and not t.act["part_delete"].isEnabled(),
   "in a sheet of its own (no Part block wired) all five are off")
ok("wired" in t.act["part_from"].toolTip(), "(From part says why)")
t.part_from()
ok("not wired" in say(t) or "needs a Workbench block" in say(t), f"From part on a sheet that is not in a block says so: {say(t)}")
ok(t.part_select() is None and "no table" in say(t), f"Select table with no table says so: {say(t)}")
t, src = fresh()
ok(t.act["part_from"].isEnabled() and not t.act["part_add"].isEnabled() and not t.act["part_select"].isEnabled(), "with a part wired: From part is on, the others wait for a table")

# ---------------------------------------------------------------------------------------------------------------------------- From part
t.grid.select(3, 2)
v0 = t.wb.version
blk = t.part_from(("P1", "Frame"))
ok(blk is not None and (blk.r1, blk.c1) == (3, 2), "the table is written at the cursor")
ok(t.grid.sel() == (blk.r1, blk.c1, blk.r2, blk.c2), "and selected")
ok(src.picked.get("P1") == "Frame", "the part is told which table it takes")
ok("Part table 'Frame': 2 configuration(s)" in say(t), f"the status line says what was written: {say(t)}")
ok(t.act["part_add"].isEnabled() and t.act["part_select"].isEnabled() and t.act["part_delete"].isEnabled(), "the other three buttons are on now")
sec = pl.read_section(t.wb, blk.defined)
ok([c["key"] for c in sec["cols"]] == ["g:Span", "g:Depth"] and [r["name"] for r in sec["rows"]] == ["Default", "Large"], "it holds the part's configurations and columns")
t.wb.undo()
ok(not pl.find_sections(t.wb) and t.wb.cell("Sheet1", 3, 2) is None, "one Undo takes the whole table back")
t.wb.redo()
ok(len(pl.find_sections(t.wb)) == 1, "(and Redo gives it again)")
# where there is no room: under what is on the sheet
t2, src2 = fresh()
t2.wb.set_input("Sheet1", 1, 1, "x")
t2.grid.select(1, 1)
b2 = t2.part_from(("P1", "Frame"))
ok(b2 is not None and b2.r1 > 1 and b2.c1 == 1, "with no room at the cursor the table goes under what is on the sheet")
ok(t2.wb.value("Sheet1", 1, 1) == "x", "(what was there is untouched)")

# ---------------------------------------------------------------------------------------------------------------------------- the guide and the red outline
sp = [c for c in sec["cols"] if c["key"] == "g:Span"][0]
b = pl.find_sections(t.wb)["PartTable_Frame"]
lay = pl._layout(t.wb, b)
first = lay[1]
cspan = pl._col_of(t.wb, b, lay[0], "g:Span")
b = pl.find_sections(t.wb)["PartTable_Frame"]
lay = pl._layout(t.wb, b)
first = lay[1]
head = lay[0]
t.wb.set_input("Sheet1", head["min"], cspan, "1000")
t.wb.set_input("Sheet1", head["max"], cspan, "5000")
t.wb.set_input("Sheet1", head["hint"], cspan, "Overall length")
t.grid.select(first, cspan)
t.on_selection()
h = help_of(t)
ok("Span" in h and "(mm)" in h and "1000 to 5000" in h and "Overall length" in h, f"the strip tells the person the label, unit, range and hint: {h}")
ok("color:#b00020" not in h, "(and no problem while the value is fine)")
ok(list(t.grid.marks) == [("Sheet1", first + 1, cspan)], "the part's own 6000 in Large is above the 5000 that was just declared: only that cell is marked")
t.grid.select(first + 1, cspan)
t.on_selection()
h = help_of(t)
ok("6000 is above the largest allowed value (5000)" in h and "color:#b00020" in h, f"a value above the limit is said in red: {h}")
ok(list(t.grid.marks) == [("Sheet1", first + 1, cspan)] and "above" in t.grid.marks[("Sheet1", first + 1, cspan)], "the cell has the red outline")
t.grid.select(first, cspan)
t.on_selection()
ok("color:#b00020" not in help_of(t), "the cell next to it is fine: no red in the strip")
t.wb.set_input("Sheet1", first + 1, cspan, "4500")
ok(not t.grid.marks, "typing a value that fits takes the outline off")
t.wb.set_input("Sheet1", first + 1, cspan, "Nothing*2")
ok(list(t.grid.marks) == [("Sheet1", first + 1, cspan)] and "not a name the part knows" in t.grid.marks[("Sheet1", first + 1, cspan)], "an equation with a name the part does not know is marked, with the reason")
t.wb.set_input("Sheet1", first + 1, cspan, "Depth*20")
ok(not t.grid.marks, "an equation made of the part's own names is fine")
t.wb.set_input("Sheet1", first + 1, cspan, "12 mm")
ok(list(t.grid.marks) == [("Sheet1", first + 1, cspan)] and "cannot be read" in t.grid.marks[("Sheet1", first + 1, cspan)], "text that is no equation is marked too")
t.wb.undo()
ok(not t.grid.marks, "Undo takes the outline off with the value")
t.grid.select(first, b.c1 + 1)
t.on_selection()
ok("name of the configuration" in help_of(t).lower(), f"the name column has its own words: {help_of(t)}")
t.grid.select(1, 1)
t.on_selection()
ok(help_of(t) == "", "outside a table the strip is empty")
t.grid.select(first, cspan)
t.on_selection()
ok(t.show_part_guide() and "Span" in help_of(t), "show_part_guide shows it (the strip also does this while the cell is being edited)")
words = pl.guide_words({"where": "value", "label": "Cuts", "kind": "whole", "unit": "", "lo": 1, "hi": None, "choices": None, "hint": "", "problem": ""})
ok(words == ("Cuts", "whole number, at least 1", ""), f"guide_words: a whole number with only a minimum: {words}")
words = pl.guide_words({"where": "value", "label": "Cut", "kind": "yesno", "unit": "", "lo": None, "hi": None, "choices": None, "hint": "Leave out the hole", "problem": "needs yes or no (TRUE or FALSE)"})
ok(words == ("Cut", "yes or no - Leave out the hole", "needs yes or no (TRUE or FALSE)"), f"guide_words: yes or no with a hint and a problem: {words}")
words = pl.guide_words({"where": "value", "label": "Grade", "kind": "choice", "unit": "", "lo": None, "hi": None, "choices": ["A", "B"], "hint": "", "problem": ""})
ok(words[1] == "one of A, B", f"guide_words: a choice lists them: {words}")

# a saved workbook opened in another tab (no part wired there): the red cells are there, and the guide works
import sh_book as B
t.wb.set_input("Sheet1", first + 1, cspan, "9000")
fpath = os.path.join(UD, "kept.opsheet")
t.wb.save(fpath)
t4 = sh_tab.SheetsTab()
t4.load_workbook(B.Workbook.load(fpath), fpath, None)
ok(len(t4.grid.marks) == 1 and "above the largest" in list(t4.grid.marks.values())[0], "a workbook that is opened shows its red cells at once, with no part wired")
ok(not t4.act["part_from"].isEnabled() and t4.act["part_select"].isEnabled(), "(From part needs a wired part; Select table does not)")

# ---------------------------------------------------------------------------------------------------------------------------- Add item
t, src = fresh()
t.grid.select(2, 2)
blk = t.part_from(("P1", "Frame"))
b = pl.find_sections(t.wb)["PartTable_Frame"]
lay = pl._layout(t.wb, b)
cspan = pl._col_of(t.wb, b, lay[0], "g:Span")
t.wb.set_input("Sheet1", lay[1] + 1, cspan, "7777")                 # typed in the sheet: it must survive
v0 = len(t.wb._undo) if hasattr(t.wb, "_undo") else None
src.doc.params["Weight"] = "12"
got = t.part_add(["g:A"])
ok(got == ["g:A"], "Add item returns what it added")
sec = pl.read_section(t.wb, "PartTable_Frame")
ok([c["key"] for c in sec["cols"]] == ["g:Span", "g:Depth", "g:A"], "the table has a new column")
ok([c for c in sec["cols"] if c["key"] == "g:A"][0]["unit"] == "deg", "with the declaration the part has for it (an angle: degrees)")
ok(float(sec["rows"][1]["values"]["g:Span"]) == 7777.0, "what was typed in the sheet stays")
ok(sec["rows"][0]["values"].get("g:A") is not None, "the new column has the part's value in every row")
t.wb.undo()
ok([c["key"] for c in pl.read_section(t.wb, "PartTable_Frame")["cols"]] == ["g:Span", "g:Depth"], "one Undo takes the column back")
ok(t.part_add(["g:Span"]) is None, "an item that is a column already adds nothing")
t.part_add(["g:A"])
ok(src.candidates("P1", exclude=["g:Span", "g:Depth", "g:A"]) and all(k != "g:A" for k, _l, _g in src.candidates("P1", exclude=["g:Span", "g:Depth", "g:A"])), "(the window offers only what is not in the table)")

# ---------------------------------------------------------------------------------------------------------------------------- To current units
t.wb.undo()
t.wb.redo()
t.grid.select(1, 1)
blk = pl.find_sections(t.wb)["PartTable_Frame"]
t.grid.select(blk.r1 + 1, blk.c1 + 2)
ok(t.act["part_convert"].isEnabled(), "To current units is on when there is a table")
ok(t.part_convert() == ([], []) and "in mm already" in say(t), f"a table in the unit of File > Units says so and changes nothing: {say(t)}")
unitctl.set_units("US (in, lbf, psi)", persist=False)
try:
    v1 = t.wb.version
    res = t.part_convert()
    ok(res is not None and res[0] and not res[1] and "in (Undo" in say(t), f"in a US system the table is written in inches: {say(t)}")
    sec = pl.read_section(t.wb, blk.defined)
    ok(sec["cols"][0]["unit"] == "in" and abs(sec["rows"][0]["values"]["g:Span"] - 4000 / 25.4) < 1e-9, "its Unit row says in and 4000 mm is 157.48 in")
    t.wb.undo()
    ok(pl.read_section(t.wb, blk.defined)["cols"][0]["unit"] == "mm", "one Undo gives the mm table back")
    t.wb.redo()
    # Add item to a table in mm: the new column follows the unit setting, the old ones keep theirs
    t.wb.undo()
    t.part_add(["g:A"])
    sec = pl.read_section(t.wb, blk.defined)
    ok(sec["cols"][0]["unit"] == "mm" and [c["unit"] for c in sec["cols"] if c["key"] == "g:A"] == ["deg"], "Add item next to columns in mm: they stay in mm (an angle is in degrees)")
    t.wb.undo()
finally:
    unitctl.set_units("Metric (mm, kg, N, s, MPa)", persist=False)
bt = pl.find_sections(t.wb)["PartTable_Frame"]
t.grid.select(bt.r1 + 1, bt.c1 + 2)
# the Table group follows the cursor (CFG-19, approved 26 Dec 2026: before it, the sheet's wiring decided; now the table under the cursor does)
t.update_part_buttons()
cap = lambda: t.part_caption.text()
lab = lambda k: t.act[k].label.replace("\n", " ")
ok(t.act["part_convert"].isEnabled() and cap() == "Part table" and lab("part_add") == "Add column...", f"the cursor in a part table: caption {cap()!r}, Add column, To current units on")
asec = cl.make_section(part(), "Asm", None, unit=unitctl.length_unit())
asec["target"] = "assembly"
ab = pl.write_section(t.wb, asec, at=(90, 1))
t.grid.select(ab.r1 + 1, ab.c1 + 1)
t.update_part_buttons()
ok(not t.act["part_convert"].isEnabled() and cap() == "Assembly table" and lab("part_add") == "Add mate..." and "no lengths" in t.act["part_convert"].toolTip(),
   f"the cursor in an assembly table: caption {cap()!r}, Add mate, To current units off and says why")
t.grid.select(70, 1)
t.update_part_buttons()
ok(cap() == "Table" and lab("part_add") == "Add column..." and t.act["part_convert"].isEnabled() and lab("part_from") == "New table...", f"the cursor in no table: caption {cap()!r}, a part table exists so To current units stays on")
pl.delete_section(t.wb, ab.defined)
t.grid.select(bt.r1 + 1, bt.c1 + 2)
t.update_part_buttons()

# ---------------------------------------------------------------------------------------------------------------------------- Select and Delete
t.grid.select(1, 1)
sel = t.part_select()
b = pl.find_sections(t.wb)["PartTable_Frame"]
ok(sel is not None and t.grid.sel() == (b.r1, b.c1, b.r2, b.c2), "Select table selects every cell of the only table, wherever the cursor is")
n = t.part_delete()
ok(n == "Frame" and not pl.find_sections(t.wb) and t.wb.cell("Sheet1", b.r1, b.c1) is None, "Delete table takes the cells and the name off the sheet")
ok("deleted" in say(t) and "keeps its last values" in say(t), f"and says what happens to the part: {say(t)}")
ok(not t.act["part_select"].isEnabled() and not t.act["part_delete"].isEnabled() and not t.grid.marks, "the buttons that need a table are off, no outline is left")
t.wb.undo()
ok(len(pl.find_sections(t.wb)) == 1 and not t.grid.marks and t.act["part_delete"].isEnabled(), "Undo brings the table back")

# ---------------------------------------------------------------------------------------------------------------------------- several tables
t, src = fresh()
t.grid.select(1, 1)
t.part_from(("P1", "Frame"))
t.grid.select(30, 1)
t.part_from(("P1", "Second"))
ok(sorted(pl.find_sections(t.wb)) == ["PartTable_Frame", "PartTable_Second"], "two tables in one workbook")
t.grid.select(60, 1)
# (CFG-19, approved 26 Dec 2026: with the cursor in no table, an action for 'the' table asks WHICH one in a list; it used to say "put the cursor in one")
asked = []
t.pick_table = lambda blocks, verb: (asked.append((sorted(blocks), verb)), None)[1]
ok(t.part_select() is None and asked == [(["PartTable_Frame", "PartTable_Second"], "select")], f"with the cursor in neither, Select table asks which one (both tables are offered): {asked}")
ok(t.part_delete() is None and sorted(pl.find_sections(t.wb)) == ["PartTable_Frame", "PartTable_Second"] and asked[-1][1] == "delete", "cancelling that list changes nothing (Delete table asked too, deleted nothing)")
t.pick_table = lambda blocks, verb: blocks["PartTable_Second"]
got = t.part_select()
ok(got is not None and got.defined == "PartTable_Second", "picking one in the list selects that table")
del t.pick_table                                                # (the real list: the window is built from the two tables of the workbook)
seen = {}
_orig_exec = D.TablePickDialog.exec
def _exec_cancel(self):
    seen["labels"] = [self.list.item(i).text() for i in range(self.list.count())]
    seen["title"] = self.windowTitle()
    return 0
def _exec_second(self):
    self.list.setCurrentRow(1)
    return 1
D.TablePickDialog.exec = _exec_cancel
t.grid.select(60, 1)
ok(t.part_delete() is None and sorted(pl.find_sections(t.wb)) == ["PartTable_Frame", "PartTable_Second"], "the real list, closed with Cancel, deletes nothing")
ok(seen.get("title") == "Delete table" and len(seen.get("labels", [])) == 2 and all(x.startswith("Part table: ") for x in seen["labels"]), f"the list is titled for the command and shows both tables: {seen}")
D.TablePickDialog.exec = _exec_second
t.grid.select(60, 1)
pk = t.part_select()
ok(pk is not None and pk.defined in ("PartTable_Frame", "PartTable_Second") and (pk.r1, pk.c1) == (t.grid.r, t.grid.c), f"picking the second row in the real list selects that table: {pk}")
D.TablePickDialog.exec = _orig_exec
bs = pl.find_sections(t.wb)["PartTable_Second"]
t.grid.select(bs.r1 + 1, bs.c1 + 2)
ok(t.part_delete() == "Second" and list(pl.find_sections(t.wb)) == ["PartTable_Frame"], "with the cursor in one, that one is the table: Delete takes it")

# ---------------------------------------------------------------------------------------------------------------------------- the windows
dlg = D.PartTableDialog([("P1", "Frame"), ("P2", "Bracket")], "Configurations", chosen="P2")
ok(dlg.result_choice() == ("P2", "Configurations"), "the table dialog starts on the chosen part with the default name")
dlg.name.setText("  ")
dlg.ok()
ok(dlg.result() != dlg.DialogCode.Accepted and "name" in dlg.msg.text(), "an empty name is not accepted")
dlg = D.PartItemsDialog([("g:A", "A", "Globals"), ("d:f1:1", "D1@Sketch1", "Sketch dimensions"), ("s:f2", "$SUPPRESS@Cut", "Suppress switches")])
ok(dlg.result_keys() == [], "the items window starts with nothing ticked")
dlg.tree.topLevelItem(0).child(0).setCheckState(0, dlg.tree.topLevelItem(0).child(0).checkState(0).__class__.Checked)
ok(dlg.result_keys() == ["g:A"], "a ticked item is returned by its key")
dlg.find.setText("cut")
ok(not dlg.tree.topLevelItem(2).isHidden() and dlg.tree.topLevelItem(0).isHidden(), "the search box hides what does not match, and the group with it")
empty = D.PartItemsDialog([])
ok(empty.msg.text().startswith("Everything"), "with nothing to offer the window says so")
print()
print("FAILS:", len(FAILS))
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
