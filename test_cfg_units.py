"""The part table follows File > Units (core cfg_link.py + unitctl.py, Sheets sh_partlink.py, the Workbench wb_partsheet.py): a table written from a part has its lengths in the length unit of the
program (US system: 1524 mm is 60 in, Unit row 'in', Min / Max / Default converted, equations too), the part keeps millimetres, a table in other units is read back correctly through its Unit row,
Add item and From part write into a table in the table's own units, 'To current units' rewrites an old table in one undo step (and leaves a column that holds a formula alone), and in the real
Workbench a value typed in inches reaches the part in mm.  With the default mm system nothing changes.   python test_cfg_units.py"""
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
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.information = staticmethod(lambda *a, **k: None)
import addons
import ext
addons.startup()
addons.register_extensions(ext)

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


import cfg_link as cl
import gpd_app
import pm_model as pm
import sh_book as B
import sh_partlink as pl
import sk_tools as sk
import unitctl
import wb_nodes
import wb_partsheet as ps
import wb_project as wp
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
US, MM = "US (in, lbf, psi)", "Metric (mm, kg, N, s, MPa)"
S = "Sheet1"


def part():
    d = pm.Document()
    d.params = {"Span": "4000", "Depth": "200", "A": "30"}
    d.param_kinds = {"A": "angle"}
    for k in ("g:Span", "g:Depth", "g:A"):
        d.cfg_add_col(k)
    d.cfg_add("Large")
    d.cfg_set_cell("Large", "g:Span", 6000)
    d.cfg_set_cell("Large", "g:Depth", "Span/20 + 10")
    d.cfg_set_cell("Large", "g:A", 45.0)
    return d


def col(sec, key):
    return next(c for c in sec["cols"] if c["key"] == key)


def row(sec, name):
    return next(r for r in sec["rows"] if r["name"] == name)


def near(a, b, tol=1e-9):
    return a is not None and b is not None and abs(float(a) - float(b)) <= tol * max(1.0, abs(float(b)))


def mm_of(d, name, key):
    return float(d.cfg["cells"][name][key])


# ---------------------------------------------------------------------------------------------------------------------------- the pieces
ok(cl.convert_value(1524.0, "mm", "in") == 60.0 and cl.convert_value(60.0, "in", "mm") == 1524.0, "1524 mm is 60 in, and 60 in is 1524 mm (exactly, no 59.99999999999999)")
ok(cl.convert_value("1000", "mm", "in") == 39.3700787402 and cl.convert_value(39.3700787402, "in", "mm") == 1000.0, "1000 mm = 39.3700787402 in and back to 1000 mm")
ok(cl.convert_value(2.0, "ft", "cm") == 60.96 and cl.convert_value(1.5, "m", "mm") == 1500.0, "feet, metres and centimetres go through millimetres: 2 ft = 60.96 cm, 1.5 m = 1500 mm")
ok(cl.convert_value(45.0, "deg", "rad") == 45.0 and cl.convert_value(True, "mm", "in") is True and cl.convert_value("Large", "mm", "in") == "Large" and cl.convert_value(None, "mm", "in") is None,
   "an angle, a yes / no, a name and a blank are not converted")
ok(cl.convert_value("Span/20 + 10", "mm", "in") == "Span/20 + 0.39370079" and cl.convert_value("Span/20 + 0.39370079", "in", "mm") == "Span/20 + 10", "an equation: the 10 is a length (0.39370079 in), the 20 and the name are not; it comes back as 10")
ok(cl.convert_value("=A1*2", "mm", "in") == "=A1*2", "a sheet formula is left alone")

d = part()
sec_mm = cl.make_section(d, "Frame")
sec_in = cl.make_section(d, "Frame", unit="in")
ok(sec_mm == cl.make_section(d, "Frame", unit="mm") and col(sec_mm, "g:Span")["unit"] == "mm" and row(sec_mm, "Large")["values"]["g:Span"] == 6000, "with the default unit a section is exactly what it was (mm)")
ok(col(sec_in, "g:Span")["unit"] == "in" and col(sec_in, "g:A")["unit"] == "deg", "in inches the lengths say in, the angle says deg")
ok(near(col(sec_in, "g:Span")["default"], 4000 / 25.4) and near(row(sec_in, "Large")["values"]["g:Span"], 6000 / 25.4), "the Default and the values are in inches (4000 mm = 157.48031496 in)")
ok(row(sec_in, "Large")["values"]["g:A"] == 45.0, "an angle keeps its degrees")
ok(row(sec_in, "Large")["values"]["g:Depth"] == "Span/20 + 0.39370079", "an equation has its length in inches and keeps its names")
ok(sec_in is not sec_mm and sec_mm["cols"][0]["unit"] == "mm", "converting does not change the section it was made from")
d2 = part()
rep = cl.apply(d2, sec_in)
ok(rep.changed == 0 and not rep.refused, f"a table in inches handed back to the part it came from changes nothing ({rep.text()})")
ok(mm_of(d2, "Large", "g:Span") == 6000.0 and d2.cfg["decl"]["g:Span"]["unit"] == "mm", "the part has 6000 mm and keeps its own unit")
ok(d2.cfg["cells"]["Large"]["g:Depth"] == "Span/20 + 10", "an equation of the table comes back to the part in mm (Span/20 + 10)")
row(sec_in, "Large")["values"]["g:Span"] = 100.0
row(sec_in, "Large")["values"]["g:Depth"] = "Span/20 + 1"
rep = cl.apply(d2, sec_in)
ok(mm_of(d2, "Large", "g:Span") == 2540.0 and d2.cfg["cells"]["Large"]["g:Depth"] == "Span/20 + 25.4", "100 in is 2540 mm and an equation with 1 in is + 25.4 in the part")
col(sec_in, "g:Span")["lo"], col(sec_in, "g:Span")["hi"] = 50.0, 200.0
row(sec_in, "Large")["values"]["g:Span"] = 30.0
rep = cl.apply(d2, sec_in)
ok(any("below" in w for _n, _k, _v, w in rep.refused) and mm_of(d2, "Large", "g:Span") == 2540.0, "the limits are the table's: 30 in is below its 50 in minimum and is refused")
ok(abs(d2.cfg["decl"]["g:Span"]["lo"] - 1270.0) < 1e-9 and d2.cfg["decl"]["g:Span"]["hi"] == 5080.0, "the part keeps the limits in mm (50 in = 1270, 200 in = 5080)")
sec_ft = cl.make_section(d, "Frame", unit="ft")
ok(col(sec_ft, "g:Span")["unit"] == "ft" and near(row(sec_ft, "Large")["values"]["g:Span"], 6000 / 304.8), "a feet table is written in feet")
d3 = part()
ok(cl.apply(d3, sec_ft).changed == 0 and mm_of(d3, "Large", "g:Span") == 6000.0, "and read back in mm without a change")

# ---------------------------------------------------------------------------------------------------------------------------- in the sheet
wb = B.Workbook()
blk = pl.write_section(wb, sec_in_ := cl.make_section(part(), "Frame", unit="in"))
r0 = blk.r1
unit_row = r0 + 4
ok(wb.display(S, unit_row, 3) == "in" and wb.display(S, unit_row, 5) == "deg", "the Unit row of the sheet says in for the lengths and deg for the angle")
ok(wb.display(S, r0 + 10, 3) == "157.480315" or wb.display(S, r0 + 10, 3).startswith("157.48"), f"the Default configuration shows 157.48... in ({wb.display(S, r0 + 10, 3)})")
back = pl.read_section(wb, "Frame")
d4 = part()
rep = cl.apply(d4, back)
ok(rep.changed == 0 and not rep.refused, f"reading the sheet back and giving it to the part changes nothing ({rep.text()})")

# the table in mm, written the old way
wb = B.Workbook()
pl.write_section(wb, cl.make_section(part(), "Frame"))
back = pl.read_section(wb, "Frame")
ok(col(back, "g:Span")["unit"] == "mm" and row(back, "Large")["values"]["g:Span"] == 6000.0, "a table written in mm says so in its Unit row")
# From part again, later, in inches: the table keeps its own units; what is added is written in them
for r in range(1, 20):
    if wb.display(S, r, 2) == "Large":
        large = r
wb.clear(S, (large, 3, large, 3))
sec_new = cl.make_section(part(), "Frame", unit="in")
pl.write_section(wb, sec_new, merge=True)
ok(wb.value(S, large, 3) == 6000.0, f"merging a table in inches into a table in mm: the blank cell gets 6000 (mm), not 236.2 ({wb.value(S, large, 3)})")
ok(wb.display(S, 5, 3) == "mm", "and the column is still in mm")
# a column that is not in the table yet is written in the program's unit
wb = B.Workbook()
d6 = part()
pl.write_section(wb, cl.make_section(d6, "Frame", keys=["g:Span"]))
pl.write_section(wb, cl.make_section(d6, "Frame", keys=["g:Span", "g:Depth"], unit="in"), merge=True, label="Add part table items")
sec = pl.read_section(wb, "Frame")
ok(col(sec, "g:Span")["unit"] == "mm" and col(sec, "g:Depth")["unit"] == "in", "Add item: the new column is in the program's unit, the old one stays in mm")
ok(near(row(sec, "Default")["values"]["g:Depth"], 200 / 25.4), "(the new column's values are in inches: 200 mm = 7.874 in)")
rep = cl.apply(part(), sec)
ok(rep.changed == 0 and not rep.refused, f"and the part takes the mixed table without a change ({rep.text()})")
# a blank Unit is the part's own (mm)
wb = B.Workbook()
pl.write_section(wb, cl.make_section(part(), "Frame"))
wb.set_input(S, 5, 3, "")
pl.write_section(wb, cl.make_section(part(), "Frame", unit="in"), merge=True)
sec = pl.read_section(wb, "Frame")
ok(col(sec, "g:Span")["unit"] == "mm" and row(sec, "Large")["values"]["g:Span"] == 6000.0, "a column with no Unit is the part's own, mm: a merge fills the Unit with mm and does not call the numbers inches")

# ---------------------------------------------------------------------------------------------------------------------------- To current units
wb = B.Workbook()
d7 = part()
sec7 = cl.make_section(d7, "Frame")
col(sec7, "g:Span")["lo"], col(sec7, "g:Span")["hi"] = 1000.0, 9000.0
pl.write_section(wb, sec7)
res = pl.convert_units(wb, "Frame", "in")
ok(res == (["Span", "Depth"], []), f"the two length columns are converted ({res})")
sec = pl.read_section(wb, "Frame")
ok(col(sec, "g:Span")["unit"] == "in" and col(sec, "g:A")["unit"] == "deg", "Span and Depth say in now, the angle still says deg")
ok(near(col(sec, "g:Span")["lo"], 1000 / 25.4) and near(col(sec, "g:Span")["hi"], 9000 / 25.4), "the limits are in inches too (1000 mm = 39.37 in)")
ok(near(row(sec, "Large")["values"]["g:Span"], 6000 / 25.4) and row(sec, "Large")["values"]["g:A"] == 45.0 and row(sec, "Large")["values"]["g:Depth"] == "Span/20 + 0.39370079", "values, an equation and an angle: as they should be")
rep = cl.apply(part(), sec)
ok(rep.changed == 0 and not rep.refused, f"the part takes the converted table without a change ({rep.text()})")
wb.undo()
sec = pl.read_section(wb, "Frame")
ok(col(sec, "g:Span")["unit"] == "mm" and row(sec, "Large")["values"]["g:Span"] == 6000.0, "all of it is one undo step: Undo gives the mm table back")
wb.redo()
ok(pl.convert_units(wb, "Frame", "in") == ([], []), "a table that is in the unit already says so and changes nothing")
pl.convert_units(wb, "Frame", "mm")
sec = pl.read_section(wb, "Frame")
ok(col(sec, "g:Span")["unit"] == "mm" and row(sec, "Large")["values"]["g:Span"] == 6000.0 and row(sec, "Large")["values"]["g:Depth"] == "Span/20 + 10" and col(sec, "g:Span")["lo"] == 1000.0,
   "in and back to mm gives the same numbers, the same equation and the same limits")
wb.set_input(S, 11, 4, "=C11*2")                                   # a formula of the sheet in the Depth column of Default
res = pl.convert_units(wb, "Frame", "in")
sec = pl.read_section(wb, "Frame")
ok(res[0] == ["Span"] and len(res[1]) == 1 and res[1][0][0] == "Depth" and col(sec, "g:Depth")["unit"] == "mm", f"a column with a formula of the sheet in it is left as it is, and said ({res})")
ok(pl.convert_units(wb, "Nope", "in") is None, "no such table: None")

# ---------------------------------------------------------------------------------------------------------------------------- the real Workbench in US units
unitctl.set_units(US, persist=False)
ok(unitctl.length_unit() == "in" and ps.length_unit() == "in", "File > Units says inches")
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
QDialog.exec = lambda self: 0


def part_json():
    d = pm.Document()
    d.params = {"H": "254"}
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
    d.cfg_set_cell("Tall", "g:H", 635)
    return json.loads(d.to_json())


def doc_of(node):
    return pm.Document.from_json(json.dumps(node.data["doc"]))


def edit_sheet(node, fn):
    with ps._book(W, node, make=False) as bk:
        fn(bk.wb)
        ps._store(W, node, bk)


def height_in(node, cfg):
    d = doc_of(node)
    d.cfg_apply(cfg)
    d.rebuild()
    return d.solid.bounding_box().size.Z


nP = W.add_block("part", 60, 60, title="Plate", data={"doc": part_json()})
nS = W.add_block("sheets", 360, 60, title="Design")
res = ps.populate(W, nS, nP)
ok(res[0], f"the sheet is filled from the part: {res[1]}")
sec = ps.sections_of(W, nS)["Configurations"]
ok(col(sec, "g:H")["unit"] == "in" and [r["values"]["g:H"] for r in sec["rows"]] == [10.0, 25.0], "in US units the sheet shows the part's 254 mm and 635 mm as 10 in and 25 in, with Unit in")
ok(W.scene.make_link(nS.id, "document", nP.id, "table") is not None, "the sheet is wired into the part")
before = copy.deepcopy(nP.data["doc"])
done, failed = W.update_project(only={nP.id})
ok(not failed and float(doc_of(nP).cfg["cells"]["Default"]["g:H"]) == 254.0 and float(doc_of(nP).cfg["cells"]["Tall"]["g:H"]) == 635.0, "a table made from the part changes none of its values: still 254 mm and 635 mm")
ok(doc_of(nP).cfg["decl"]["g:H"]["unit"] == "mm", "the part keeps its own unit, mm")
sec = ps.sections_of(W, nS)["Configurations"]
first = 1 + 1 + len(pl.ROWS)
edit_sheet(nS, lambda wb: wb.set_input("Sheet1", 12, 3, "40"))
done, failed = W.update_project(only={nP.id})
ok(not failed and float(doc_of(nP).cfg["cells"]["Tall"]["g:H"]) == 1016.0, f"typing 40 in the sheet gives the part 1016 mm (40 in) ({doc_of(nP).cfg['cells']['Tall']['g:H']})")
ok(abs(height_in(nP, "Tall") - 1016.0) < 1e-6 and abs(height_in(nP, "Default") - 254.0) < 1e-6, "the part builds 1016 mm and 254 mm high")
edit_sheet(nS, lambda wb: wb.set_input("Sheet1", 12, 3, "H*2 + 1"))
done, failed = W.update_project(only={nP.id})
ok(not failed and doc_of(nP).cfg["cells"]["Tall"]["g:H"] == "H*2 + 25.4", f"an equation typed in inches is not refused: its 1 in is 25.4 in the part ({doc_of(nP).cfg['cells']['Tall']['g:H']!r})")
# the units go back to mm: the table is still in inches (its Unit row says so) and reads the same
edit_sheet(nS, lambda wb: wb.set_input("Sheet1", 12, 3, "40"))
W.update_project(only={nP.id})
unitctl.set_units(MM, persist=False)
saved = copy.deepcopy(nP.data["doc"])
done, failed = W.update_project(only={nP.id})
ok(not failed and nP.data["doc"] == saved, "the units switched to mm: the table in inches is read as before, the part does not change")
nS2 = W.add_block("sheets", 660, 60, title="Second")
ps.populate(W, nS2, nP, name="Again")
sec2 = ps.sections_of(W, nS2)["Again"]
ok(col(sec2, "g:H")["unit"] == "mm" and row(sec2, "Tall")["values"]["g:H"] == 1016.0, "a table made in mm says mm and 1016")
unitctl.set_units(MM, persist=False)

print()
print("FAILS:", len(FAILS))
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
