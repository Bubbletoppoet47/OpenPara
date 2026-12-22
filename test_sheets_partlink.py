"""Sheets (dev_addons/sheets/sh_partlink.py): the table section of a Part in a sheet - written from a part (with the declaration of every column above the values), read back (what cfg_link
takes), placed, merged, grown by typing under it, the guide for the person typing (label, unit, range, choices, hint, and what is wrong with the value), the ids written back, one undo step,
and the .opsheet and .xlsx files keeping it.   python test_sheets_partlink.py"""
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

import cfg_link as cl
import pm_model as pm
import sh_book as B
import sh_partlink as pl
import sh_deps
import sh_xlsx

S = "Sheet1"
T = tempfile.mkdtemp(prefix="opara_pl_")
atexit.register(shutil.rmtree, T, True)
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def part():
    d = pm.Document()
    d.params = {"Span": "4000", "Depth": "200", "A": "30"}
    d.param_kinds = {"A": "angle"}
    for k in ("g:Span", "g:Depth", "g:A"):
        d.cfg_add_col(k)
    d.cfg_add("Large")
    d.cfg_set_cell("Large", "g:Span", 6000)
    d.cfg_set_cell("Large", "g:Depth", "Span/20")
    d.cfg_set_cell("Large", "g:A", 45.0)
    return d


def cells(wb, r1, r2, c1=1, c2=5, sheet=S):
    return [[wb.display(sheet, r, c) for c in range(c1, c2 + 1)] for r in range(r1, r2 + 1)]


# ---------------------------------------------------------------------------------------------------------------------------- writing
d = part()
wb = B.Workbook()
sec = cl.make_section(d, "Frame")
b = pl.write_section(wb, sec)
ok(b.sheet == S and (b.r1, b.c1) == (1, 1) and (b.r2, b.c2) == (12, 5), f"the table is written at A1 and is 12 rows x 5 columns ({b})")
ok(wb.names == {"PartTable_Frame": "='Sheet1'!$A$1:$E$12"}, "it is under the defined name PartTable_Frame, so the part pulls it by name")
g = cells(wb, 1, 12)
ok(g[0][:2] == ["Part table", "Frame"], "row 1: the words 'Part table' and the name of the section")
ok([r[0] for r in g[1:10]] == ["Item", "Key", "Type", "Unit", "Min", "Max", "Choices", "Default", "Hint"], "then the nine declaration rows")
ok(g[1][1:] == ["Configuration", "Span", "Depth", "A"] and g[2][2:] == ["g:Span", "g:Depth", "g:A"], "the Item row names the columns and the Key row says which item of the part each drives")
ok(g[3][2:] == ["number", "number", "number"] and g[4][2:] == ["mm", "mm", "deg"], "the type and the unit of every column")
ok(g[8][2:] == ["4000", "200", "30"] and g[9][2].startswith("Global variable"), "the default (what the part had) and a hint")
ok(g[10][:2] == ["legacy:Default", "Default"] and g[10][2:] == ["4000", "200", "30"], "a row for every configuration: its stable id, its name, its values")
ok(g[11][1:] == ["Large", "6000", "Span/20", "45"], "an equation of the part is kept as text, a number as a number")
ok(wb.cell(S, 12, 4).raw == "Span/20" and wb.value(S, 12, 3) == 6000.0, "(the text is not a formula in the sheet)")
ok(wb.cell(S, 2, 1).st is not None and wb.cell(S, 2, 1).st.bold and wb.cell(S, 3, 3).st.italic, "the header is bold, the declaration rows are italic grey")
ok(wb.can_undo() and wb.undo_label() == "Insert part table", "putting the table in is one step")
wb.undo()
ok(wb.cell(S, 1, 1) is None and wb.names == {} and pl.find_sections(wb) == {}, "one undo takes all of it back, the name too")
wb.redo()
ok(sorted(pl.find_sections(wb)) == ["PartTable_Frame"], "and redo brings it back")

# ---------------------------------------------------------------------------------------------------------------------------- reading
back = pl.read_section(wb, "Frame")
ok(back["name"] == "Frame" and back["format"] == cl.FORMAT, "read_section gives the section by its name")
ok([r["name"] for r in back["rows"]] == ["Default", "Large"] and back["rows"][0]["id"] == "legacy:Default", "its rows, with the stable ids")
ok(back["rows"][1]["values"] == {"g:Span": 6000.0, "g:Depth": "Span/20", "g:A": 45.0}, "its values: numbers as numbers, an equation as text")
c = {x["key"]: x for x in back["cols"]}
ok(c["g:A"]["unit"] == "deg" and c["g:Span"]["kind"] == "number" and c["g:Span"]["label"] == "Span" and c["g:Span"]["hint"].startswith("Global"), "its declarations are read back")
ok(c["g:Span"]["lo"] is None and c["g:Span"]["hi"] is None and c["g:Span"]["choices"] is None, "a blank Min, Max and Choices are None")
for name in ("PartTable_Frame", "partTable_frame", "FRAME", " Frame "):
    ok(pl.read_section(wb, name) is not None, f"it is found as '{name}'")
ok(pl.read_section(wb, "Other") is None, "a section that is not there is None")
# a part takes what the sheet holds
d2 = part()
rep = cl.apply(d2, back)
ok(rep.changed == 0 and rep.clean, "the part takes the section that was made from it with no change at all")
# the person types in the sheet
wb.set_input(S, 11, 3, "4500")
wb.set_input(S, 12, 4, "=C12/20")
wb.set_input(S, 7, 3, "5000")
wb.set_input(S, 6, 3, "1000")
back = pl.read_section(wb, "Frame")
c = {x["key"]: x for x in back["cols"]}
ok(c["g:Span"]["lo"] == 1000.0 and c["g:Span"]["hi"] == 5000.0, "a typed Min and Max are read")
ok(back["rows"][0]["values"]["g:Span"] == 4500.0 and back["rows"][1]["values"]["g:Depth"] == 300.0, "a cell that holds a formula gives its VALUE; the formula stays in the sheet")
ok(wb.cell(S, 12, 4).raw == "=C12/20", "(the formula is still there)")
rep = cl.apply(d2, back)
ok(not rep.clean and any(k == "g:Span" and n == "Large" for n, k, _v, _w in rep.refused), "6000 is over the typed Max of 5000: refused")
ok(float(d2.cfg["cells"]["Default"]["g:Span"]) == 4500.0 and float(d2.cfg["cells"]["Large"]["g:Depth"]) == 300.0, "and the rest is taken (4500, and the 300 the formula gives)")
ok(not any(isinstance(v, str) and v.startswith("=") for r in d2.cfg["cells"].values() for v in r.values()), "no sheet formula reaches the part")
wb.set_input(S, 11, 4, "=1/0")
back = pl.read_section(wb, "Frame")
ok(back["rows"][0]["values"]["g:Depth"] == {"err": "#DIV/0!"}, "a cell that shows an error is handed over as that error")
rep = cl.apply(d2, back)
ok(any(w == "the cell shows #DIV/0!" for _n, _k, _v, w in rep.refused), "and refused with it")

# ---------------------------------------------------------------------------------------------------------------------------- the guide for the person typing
wb.set_input(S, 11, 4, "200")
wb.set_input(S, 12, 3, "6000")
g1 = pl.guide_at(wb, S, 12, 3)
ok(g1["where"] == "value" and g1["key"] == "g:Span" and g1["config"] == "Large" and g1["unit"] == "mm" and g1["lo"] == 1000.0, "a value cell: what it is, its configuration, its unit and range")
ok("above" in g1["problem"], f"and what is wrong with the value: {g1['problem']}")
wb.set_input(S, 12, 3, "4999")
ok(pl.guide_at(wb, S, 12, 3)["problem"] == "", "a value that fits has no problem")
ok(pl.guide_at(wb, S, 12, 4)["problem"] == "", "an equation in a column that takes equations is not a problem")
ok(pl.guide_at(wb, S, 11, 3)["problem"] == "" and pl.guide_at(wb, S, 5, 3) is None, "a blank cell is fine; the declaration rows have no guide")
ok(pl.guide_at(wb, S, 12, 2)["where"] == "name" and pl.guide_at(wb, S, 11, 1)["where"] == "id", "the name column and the id column have their own hints")
ok(pl.guide_at(wb, S, 30, 3) is None and pl.guide_at(wb, "Nope", 12, 3) is None, "outside the table there is no guide")
# a yes/no column and a choice column
d3 = part()
d3.params["Q"] = "1"
d3.features.append(pm.new_feature("sketch", plane={"base": "Top"}))
sec3 = cl.make_section(d3, "Mix", keys=["g:Span", "g:Q"])
sec3["cols"][0]["kind"] = "choice"
sec3["cols"][0]["choices"] = ["Bolt", "Screw"]
sec3["cols"][1]["kind"] = "yesno"
wb3 = B.Workbook()
b3 = pl.write_section(wb3, sec3)
ok(cells(wb3, 4, 4, 3, 4) == [["choice", "yes/no"]] and cells(wb3, 8, 8, 3, 3) == [["Bolt | Screw"]], "types and choices are written in words")
wb3.set_input(S, 11, 3, "Screw")
wb3.set_input(S, 11, 4, "maybe")
wb3.set_input(S, 12, 3, "Nail")
ok(pl.guide_at(wb3, S, 11, 3)["problem"] == "" and "yes or no" in pl.guide_at(wb3, S, 11, 4)["problem"], "a choice that is offered is fine; 'maybe' is not yes or no")
ok(pl.guide_at(wb3, S, 12, 3)["problem"] == "must be one of: Bolt, Screw" and pl.guide_at(wb3, S, 12, 3)["choices"] == ["Bolt", "Screw"], "a choice that is not offered says which are")
back3 = pl.read_section(wb3, "Mix")
ok({x["key"]: x["choices"] for x in back3["cols"]} == {"g:Span": ["Bolt", "Screw"], "g:Q": None}, "the choices are read back as a list")
ok(back3["rows"][0]["values"]["g:Span"] == "Screw", "(and the chosen word)")

# ---------------------------------------------------------------------------------------------------------------------------- placing
wb = B.Workbook()
wb.set_input(S, 1, 1, "notes")
wb.set_input(S, 2, 1, "more notes")
b1 = pl.write_section(wb, cl.make_section(d, "One"))
ok((b1.r1, b1.c1) == (4, 1), "a table goes below what is already on the sheet, with a blank row between")
b2 = pl.write_section(wb, cl.make_section(d, "Two"))
ok(b2.r1 == b1.r2 + 2, "the next one below that")
b3 = pl.write_section(wb, cl.make_section(d, "Three"), at=(1, 10))
ok((b3.r1, b3.c1) == (1, 10), "or where it is asked for (row 1, column J)")
try:
    pl.write_section(wb, cl.make_section(d, "Four"), at=(5, 2))
    ok(False, "a place that is taken is refused")
except pl.PlaceError as ex:
    ok("already something" in str(ex), f"a place that is taken is refused: {ex}")
ok(sorted(pl.find_sections(wb)) == ["PartTable_One", "PartTable_Three", "PartTable_Two"], "all the tables are found by name")
wb.add_sheet("Other")
b5 = pl.write_section(wb, cl.make_section(d, "Frame 2/B"), sheet="Other")
ok(b5.defined == "PartTable_Frame_2_B" and b5.sheet == "Other" and (b5.r1, b5.c1) == (1, 1), "a name with spaces and slashes makes a legal defined name, on the sheet asked for")
ok(pl.read_section(wb, "Frame 2/B")["name"] == "Frame 2/B", "and is found by the name in its title")

# ---------------------------------------------------------------------------------------------------------------------------- over the old one, and merging
wb = B.Workbook()
d = part()
pl.write_section(wb, cl.make_section(d, "Frame"))
wb.set_input(S, 11, 3, "=1000+3000")
wb.set_input(S, 7, 3, "9000")
d.cfg_add("Wide")
d.cfg_set_cell("Wide", "g:Span", 8000)
d.params["Extra"] = "7"
d.cfg_add_col("g:Extra")
sec = cl.make_section(d, "Frame")
bm = pl.write_section(wb, sec, merge=True)
ok(wb.cell(S, 11, 3).raw == "=1000+3000" and wb.value(S, 11, 3) == 4000.0, "merge keeps what is typed in the sheet (a formula)")
ok(wb.cell(S, 7, 3).raw == 9000.0, "and a Max that was typed")
ok((bm.r2, bm.c2) == (13, 6), f"it adds the new configuration below and the new column to the right ({bm})")
g = cells(wb, 1, 13, 1, 6)
ok(g[12][1] == "Wide" and g[12][2] == "8000" and g[2][5] == "g:Extra" and g[3][5] == "number" and g[10][5] == "7", "the new row and the new column are there, with their declarations and values")
ok(wb.names["PartTable_Frame"] == "='Sheet1'!$A$1:$F$13", "and the defined name has grown with them")
back = pl.read_section(wb, "Frame")
ok([r["name"] for r in back["rows"]] == ["Default", "Large", "Wide"] and "g:Extra" in [x["key"] for x in back["cols"]], "read back, the table is complete")
wb.set_input(S, 13, 1, "")
before = len(back["rows"])
pl.write_section(wb, sec, merge=True)
ok(len(pl.read_section(wb, "Frame")["rows"]) == before, "merging the same section again adds nothing")
bo = pl.write_section(wb, sec)
ok(wb.cell(S, 11, 3).raw == 4000.0 and wb.cell(S, 7, 3).raw is None and (bo.r1, bo.c1) == (1, 1), "writing over the old one puts everything back as the part has it, in the same place")
wb.undo()
ok(wb.cell(S, 11, 3).raw == "=1000+3000", "and that is one undo step")
# a merge that has no room
wb = B.Workbook()
pl.write_section(wb, cl.make_section(part(), "Frame"))
wb.set_input(S, 3, 6, "in the way")
d = part()
d.params["Extra"] = "7"
d.cfg_add_col("g:Extra")
try:
    pl.write_section(wb, cl.make_section(d, "Frame"), merge=True)
    ok(False, "a merge with no room is refused")
except pl.PlaceError:
    ok(True, "a merge that would write over something is refused")
ok(wb.cell(S, 3, 6).raw == "in the way" and len(pl.read_section(wb, "Frame")["cols"]) == 3, "and nothing was changed")

# ---------------------------------------------------------------------------------------------------------------------------- typing under the table; ids
wb = B.Workbook()
d = part()
pl.write_section(wb, cl.make_section(d, "Frame"))
wb.set_input(S, 13, 2, "XL")
wb.set_input(S, 13, 3, "9000")
wb.set_input(S, 14, 2, "XXL")
ok(pl.find_sections(wb)["PartTable_Frame"].r2 == 14, "rows typed right under the table belong to it, like an Excel table")
wb.set_input(S, 16, 2, "far away")
ok(pl.find_sections(wb)["PartTable_Frame"].r2 == 14, "(a row after a gap does not)")
back = pl.read_section(wb, "Frame")
ok([r["name"] for r in back["rows"]] == ["Default", "Large", "XL", "XXL"] and back["rows"][2]["id"] is None, "the new rows are read, with no id")
rep = cl.apply(d, back)
ok(rep.added == ["XL", "XXL"] and sorted(rep.new_ids) == ["XL", "XXL"], "the part makes configurations of them and says which ids it gave")
n = pl.set_ids(wb, "Frame", rep.new_ids)
ok(n == 2 and wb.value(S, 13, 1) == rep.new_ids["XL"] and wb.value(S, 14, 1) == rep.new_ids["XXL"], "the ids are written in the Id column")
ok(pl.set_ids(wb, "Frame", {"XL": "other"}) == 0 and wb.value(S, 13, 1) == rep.new_ids["XL"], "an id that is there is never overwritten")
ok(pl.set_ids(wb, "Nothing", {"XL": "x"}) == 0, "(and a table that is not there writes nothing)")
# the new row is renamed in the sheet: the same configuration follows
wb.set_input(S, 13, 2, "Extra large")
rep = cl.apply(d, pl.read_section(wb, "Frame"))
ok(rep.renamed == [("XL", "Extra large")] and "XL" not in d.cfg["names"], "a row renamed in the sheet renames its configuration in the part (it has its id now)")

# ---------------------------------------------------------------------------------------------------------------------------- damage
wb = B.Workbook()
pl.write_section(wb, cl.make_section(part(), "Frame"))
wb.set_input(S, 1, 1, "")
ok(pl.read_section(wb, "Frame") is None and pl.guide_at(wb, S, 11, 3) is None, "a table whose title row is gone cannot be read, and gives no guide")
try:
    pl.write_section(wb, cl.make_section(part(), "Frame"), merge=True)
    ok(False, "a merge into a table that cannot be read is refused")
except pl.PlaceError as ex:
    ok("cannot be read" in str(ex), "a merge into it is refused, with the reason")
wb = B.Workbook()
pl.write_section(wb, cl.make_section(part(), "Frame"))
wb.set_input(S, 3, 3, "")
ok(pl.read_section(wb, "Frame")["cols"] == [x for x in pl.read_section(wb, "Frame")["cols"] if x["key"] != "g:Span"] and len(pl.read_section(wb, "Frame")["cols"]) == 2, "a column with no Key drives nothing")
ok(any("no Key" in nn for nn in pl.read_section(wb, "Frame")["notes"]), "(and the section says so)")

# ---------------------------------------------------------------------------------------------------------------------------- the files
wb = B.Workbook()
d = part()
pl.write_section(wb, cl.make_section(d, "Frame"))
p = os.path.join(T, "t.opsheet")
wb.save(p)
wl = B.Workbook.load(p)
ok(pl.read_section(wl, "Frame") == pl.read_section(wb, "Frame"), "an .opsheet file keeps the table: the same section after saving and reading")
if sh_deps.openpyxl() is None:                       # the embedded Python on the laptop has no openpyxl: the same skip as test_sheets_xlsx
    print("SKIP the .xlsx round trip: openpyxl is not installed here")
else:
    x = os.path.join(T, "t.xlsx")
    notes = sh_xlsx.export_xlsx(wb, x)
    wx, notes2 = sh_xlsx.import_xlsx(x)
    sx = pl.read_section(wx, "Frame")
    ok(sx is not None and [r["name"] for r in sx["rows"]] == ["Default", "Large"] and sx["rows"][1]["values"]["g:Span"] == 6000.0, f"an .xlsx file keeps the table too ({notes} {notes2})")

print()
print("FAILS:", len(FAILS))
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
