"""cfg_link.py + pm_model.py (a table section drives the configuration table of a PART, feed-forward only): the section made from a part, the part taking a section (configurations matched by
stable id, then by name; every value checked against its declaration and refused with the reason; the sheet wins; values only), the table read-only while a sheet drives it, release,
and a part that no sheet ever touched working exactly as before.   python test_cfg_link.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(250, exit=True)
import copy
import json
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
sys.path.insert(0, HERE)

import cfg_ids
import cfg_link as cl
import pm_model as pm
import sk_tools as sk

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def raises(fn, exc=Exception):
    try:
        fn()
    except exc as ex:
        return str(ex)
    return None


def make_part():
    """A 20 x 20 plate (depth H) with a cut that can be suppressed, two globals and an angle global, with a table of H, W, the first dimension, the cut and the depth of the extrude."""
    d = pm.Document()
    d.params = {"W": "40", "H": "10", "A": "30"}
    d.param_kinds = {"A": "angle"}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    r = sk.add_rect_corner(m, (0, 0), (20, 20))
    m.add_con("dim_h", [("ln", r["lns"][0])], value=20.0)
    m.add_con("dim_v", [("ln", r["lns"][1])], value=20.0)
    sk.solve_model(m)
    d.store_sketch(s["id"])
    e = d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    cut = d.add(pm.new_feature("cut", sketch=s["id"], depth="3", end1="blind"))
    d.rebuild()
    dims = [c for c in m.cons if c["type"] in ("dim_h", "dim_v")]
    kd = f"d:{s['id']}:{dims[0]['id']}"
    keys = {"H": "g:H", "W": "g:W", "A": "g:A", "dim": kd, "cut": f"s:{cut['id']}", "depth": f"f:{e['id']}:depth"}
    for k in keys.values():
        d.cfg_add_col(k)
    d.cfg_add("Tall")
    d.cfg_set_cell("Tall", "g:H", "30")
    d.cfg_set_cell("Tall", kd, 50.0)
    d.cfg_set_cell("Tall", keys["cut"], True)
    return d, keys


def row(sec, name):
    return next(r for r in sec["rows"] if r["name"] == name)


def col(sec, key):
    return next(c for c in sec["cols"] if c["key"] == key)


# ---------------------------------------------------------------------------------------------------------------------------- the section made from a part
d, K = make_part()
sec = cl.make_section(d, "Frame")
ok(sec["format"] == cl.FORMAT and sec["name"] == "Frame", "a section has its format and its name")
ok([c["key"] for c in sec["cols"]] == d.cfg["cols"], "its columns are the columns of the part's table, in that order")
ok([r["name"] for r in sec["rows"]] == ["Default", "Tall"], "its rows are the configurations of the part, in order")
ids = cfg_ids.ids_of(d.cfg)
ok(row(sec, "Default")["id"] == "legacy:Default" and row(sec, "Tall")["id"] == ids["Tall"] and sec["active"] == ids["Default"], "every row carries the stable id of its configuration")
ok(col(sec, K["H"])["kind"] == "number" and col(sec, K["H"])["unit"] == "mm", "a global is a number in mm")
ok(col(sec, K["A"])["unit"] == "deg", "an angle global is in degrees")
ok(col(sec, K["cut"])["kind"] == "yesno" and col(sec, K["cut"])["unit"] == "", "a suppress column is yes/no")
ok(col(sec, K["dim"])["unit"] == "mm" and col(sec, K["depth"])["unit"] == "mm", "a dimension and the depth of an extrude are in mm")
ok(col(sec, K["H"])["hint"] != "" and col(sec, K["H"])["label"] == "H", "the part gives a label and a hint of its own")
ok(row(sec, "Tall")["values"][K["H"]] == "30" and row(sec, "Tall")["values"][K["dim"]] == 50.0, "the rows carry the values of the configurations")
ok(json.loads(json.dumps(sec)) == sec, "a section is plain data (JSON)")
ok(d.cfg.get("src") is None and d.cfg.get("decl") is None, "making a section changes nothing in the part")
sec_g = cl.make_section(d, "G", keys=["g:H", "g:Nope"])
ok([c["key"] for c in sec_g["cols"]] == ["g:H", "g:Nope"], "a section can be made for chosen keys")

# ---------------------------------------------------------------------------------------------------------------------------- checking one value
dn = {"kind": "number", "unit": "mm", "lo": 10, "hi": 100, "choices": None, "expr": False}
ok(cl.check_value(dn, 50) == (True, "", 50.0) and cl.check_value(dn, "1,00") == (True, "", 100.0), "a number, or a text that is one, is taken (commas ignored)")
ok(cl.check_value(dn, 5)[0] is False and "below" in cl.check_value(dn, 5)[1], "a number under Min is refused, with the reason")
ok(cl.check_value(dn, 500)[0] is False and "above" in cl.check_value(dn, 500)[1], "a number over Max is refused, with the reason")
ok(cl.check_value(dn, True)[0] is False and cl.check_value(dn, "abc")[0] is False, "a yes/no or a word is not a number where the column takes no equation")
ok(cl.check_value(dn, float("nan"))[0] is False, "NaN is refused")
dw = {"kind": "whole", "lo": 1, "hi": 12}
ok(cl.check_value(dw, 4.0) == (True, "", 4) and isinstance(cl.check_value(dw, 4.0)[2], int), "a whole number comes back as an int")
ok(cl.check_value(dw, 2.5)[1] == "needs a whole number" and cl.check_value(dw, 0)[0] is False and cl.check_value(dw, 13)[0] is False, "a count must be whole and inside its range")
dy = {"kind": "yesno"}
ok([cl.check_value(dy, v)[2] for v in (True, False, 1, 0, "yes", "No", "TRUE", "false")] == [True, False, True, False, True, False, True, False], "yes/no takes TRUE, FALSE, 1, 0, yes and no")
ok(cl.check_value(dy, "maybe")[0] is False and cl.check_value(dy, 2)[0] is False, "anything else is refused for yes/no")
dc = {"kind": "choice", "choices": ["Bolt", "Screw"]}
ok(cl.check_value(dc, "screw") == (True, "", "Screw"), "a choice is matched without regard to case and comes back as declared")
ok(cl.check_value(dc, "Nail")[1] == "must be one of: Bolt, Screw", "a choice that is not offered is refused with the list")
ok(cl.check_value({"kind": "text"}, 5) == (True, "", "5"), "text takes anything")
ok(cl.check_value(dn, {"err": "#REF!"})[1] == "the cell shows #REF!", "a cell that shows an error is refused with the error")
de = {"kind": "number", "expr": True}
ok(cl.check_value(de, "H*2", d)[0] is True and cl.check_value(de, "Nope*2", d)[0] is False, "an equation is taken only when the part can work it out")

# ---------------------------------------------------------------------------------------------------------------------------- the part takes a section
d, K = make_part()
snap = d.to_json()
sec = cl.make_section(d, "Frame")
row(sec, "Tall")["values"][K["H"]] = 45.0
row(sec, "Default")["values"][K["H"]] = 25.0
row(sec, "Default")["values"][K["cut"]] = True
rep = cl.preview(d, sec)
ok(d.to_json() == snap, "a preview does not touch the part")
ok(rep.changed == 3 and rep.clean, "the preview counts what would change")
rep = cl.apply(d, sec)
ok(rep.changed == 3 and rep.clean and not rep.added and not rep.refused, f"apply: three values changed, nothing refused ({rep.text()})")
ok(float(d.cfg["cells"]["Tall"][K["H"]]) == 45.0 and float(d.cfg["cells"]["Default"][K["H"]]) == 25.0, "the rows have the sheet's values")
ok(d.cfg["active"] == "Default" and float(d.params["H"]) == 25.0, "the active configuration is written into the part itself (the global H)")
d.rebuild()
ok(abs(d.solid.volume - 20 * 20 * 25) < 1e-3, f"the solid follows the sheet: {d.solid.volume:.1f} = 20 x 20 x 25")
d.cfg_apply("Tall")
d.rebuild()
ok(abs(d.solid.volume - 50 * 20 * 45) < 1e-3, f"and so does the other configuration: {d.solid.volume:.1f} = 50 x 20 x 45")
rep2 = cl.apply(d, sec)
ok(rep2.changed == 0 and rep2.clean, "applying the same section again changes nothing")

# the sheet wins over a change made in the part since
d.cfg_apply("Default")
d.params["H"] = "99"
d.cfg_capture()
cl.apply(d, sec)
ok(float(d.cfg["cells"]["Default"][K["H"]]) == 25.0 and float(d.params["H"]) == 25.0, "a value changed in the part since is overwritten by the sheet's")

# ---------------------------------------------------------------------------------------------------------------------------- matching: by stable id, then by name
d, K = make_part()
ids = cfg_ids.ids_of(d.cfg)
sec = cl.make_section(d)
tall = row(sec, "Tall")
tall["name"] = "Taller"
tall["values"][K["H"]] = 33.0
rep = cl.apply(d, sec)
ok(d.cfg["names"] == ["Default", "Taller"] and rep.renamed == [("Tall", "Taller")], "a row with the id of a configuration and a new name renames it")
ok(cfg_ids.ids_of(d.cfg)["Taller"] == ids["Tall"], "the configuration keeps its stable id")
ok(float(d.cfg["cells"]["Taller"][K["H"]]) == 33.0 and d.cfg["cells"]["Taller"][K["cut"]] is True, "and its other values stay (no new configuration, nothing lost)")
d2, K2 = make_part()
sec2 = cl.make_section(d2)
row(sec2, "Tall")["id"] = None
row(sec2, "Tall")["values"][K2["H"]] = 31.0
rep = cl.apply(d2, sec2)
ok(d2.cfg["names"] == ["Default", "Tall"] and not rep.added and float(d2.cfg["cells"]["Tall"][K2["H"]]) == 31.0, "a row with no id is matched by its name")
d3, K3 = make_part()
sec3 = cl.make_section(d3)
row(sec3, "Tall")["id"] = "some-other-copy"
rep = cl.apply(d3, sec3)
ok(d3.cfg["names"] == ["Default", "Tall"] and not rep.added, "an id this part does not know falls back to the name (as cfg_model.resolve does)")
# a name that another configuration has: refused, not merged
d4, K4 = make_part()
sec4 = cl.make_section(d4)
sec4["rows"] = [r for r in sec4["rows"] if r["name"] == "Tall"]
sec4["rows"][0]["name"] = "Default"
rep = cl.apply(d4, sec4)
ok(len(rep.refused) == 1 and rep.refused[0][2] == "Default" and "another configuration" in rep.refused[0][3], "a rename to a name another configuration has is refused, with the reason")
ok(d4.cfg["names"] == ["Default", "Tall"] and not rep.renamed, "(both configurations are still there, under their own names)")
# two rows with one name
d5, K5 = make_part()
sec5 = cl.make_section(d5)
sec5["rows"].append({"id": None, "name": "Tall", "values": {K5["H"]: 77.0}})
rep = cl.apply(d5, sec5)
ok(any("twice" in n for n in rep.notes) and float(d5.cfg["cells"]["Tall"][K5["H"]]) == 30.0, "a name that is in the sheet twice: the second row is skipped and said")
# new rows
d6, K6 = make_part()
sec6 = cl.make_section(d6)
sec6["rows"].append({"id": None, "name": "Wide", "values": {K6["W"]: 60.0}})
sec6["rows"].append({"id": "from-another-part", "name": "Narrow", "values": {K6["W"]: 20.0}})
sec6["rows"].append({"id": None, "name": "", "values": {K6["W"]: 1.0}})
rep = cl.apply(d6, sec6)
ok(rep.added == ["Wide", "Narrow"] and d6.cfg["names"] == ["Default", "Tall", "Wide", "Narrow"], "a new row becomes a configuration; a row with no name is skipped and said")
ok(any("no configuration name" in n for n in rep.notes), "(and it says so)")
ok(float(d6.cfg["cells"]["Wide"][K6["W"]]) == 60.0 and float(d6.cfg["cells"]["Wide"][K6["H"]]) == 10.0, "a new configuration starts as a copy of the active one, then takes the sheet's values")
ok(cfg_ids.ids_of(d6.cfg)["Narrow"] == "from-another-part", "a new row that has an id keeps it (the same configuration in another copy of the part)")
ok(list(rep.new_ids) == ["Wide"] and rep.new_ids["Wide"] == cfg_ids.ids_of(d6.cfg)["Wide"], "a new row with no id is given one, and the report says which (the sheet writes it in)")

# ---------------------------------------------------------------------------------------------------------------------------- what is not taken
d, K = make_part()
sec = cl.make_section(d)
col(sec, K["H"]).update(lo=5.0, hi=40.0)
row(sec, "Default")["values"][K["H"]] = 50.0
row(sec, "Tall")["values"][K["H"]] = "H*Q"
row(sec, "Default")["values"][K["W"]] = "H*2"
row(sec, "Tall")["values"][K["W"]] = {"err": "#DIV/0!"}
row(sec, "Tall")["values"][K["cut"]] = "maybe"
rep = cl.apply(d, sec)
why = {(n, k): w for n, k, _v, w in rep.refused}
ok("above" in why.get(("Default", K["H"]), ""), "a value over the Max of the sheet is refused")
ok(float(d.cfg["cells"]["Default"][K["H"]]) == 10.0, "and the old value stays")
ok("cannot be worked out" in why.get(("Tall", K["H"]), ""), "an equation the part cannot work out is refused, with the reason")
ok(d.cfg["cells"]["Default"][K["W"]] == "H*2", "an equation the part can work out is taken as it is")
ok(why.get(("Tall", K["W"])) == "the cell shows #DIV/0!", "a cell that shows an error is refused with the error")
ok("yes or no" in why.get(("Tall", K["cut"]), ""), "a word that is not yes or no is refused for a yes/no column")
ok(not rep.clean and "refused" in rep.text(), "the report says it was not clean")
# the declaration is the sheet's: clearing Max takes the limit away
col(sec, K["H"]).update(hi=None)
row(sec, "Default")["values"][K["H"]] = 50.0
rep = cl.apply(d, sec)
ok(float(d.cfg["cells"]["Default"][K["H"]]) == 50.0 and not any(k == K["H"] and n == "Default" for n, k, _v, _w in rep.refused), "a blank Max in the sheet means no limit")
# blank cells are not driven
sec = cl.make_section(d)
del row(sec, "Tall")["values"][K["H"]]
row(sec, "Default")["values"][K["W"]] = ""
before = d.cfg["cells"]["Tall"][K["H"]]
rep = cl.apply(d, sec)
ok(d.cfg["cells"]["Tall"][K["H"]] == before and rep.blank >= 2, "a blank cell leaves the part's value alone")
# units: a column in another length or angle unit is converted to what the part works in (mm, degrees)
d, K = make_part()
sec = cl.make_section(d)
col(sec, K["H"]).update(unit="in", lo=0.2, hi=4.0)
col(sec, K["A"])["unit"] = "°"
col(sec, K["W"])["unit"] = ""
row(sec, "Default")["values"][K["H"]] = 1.0
row(sec, "Default")["values"][K["A"]] = 45.0
rep = cl.apply(d, sec)
ok(not rep.skipped_cols and float(d.cfg["cells"]["Default"][K["H"]]) == 25.4, "a column in inches is taken in mm (1 in = 25.4 mm)")
ok(float(d.cfg["cells"]["Default"][K["A"]]) == 45.0 and float(d.cfg["cells"]["Default"][K["W"]]) == 40.0, "(a degree sign, and a blank unit, are the part's own unit: nothing is converted)")
ok(any("from in to mm" in n for n in rep.converted) and "from in to mm" in rep.text() and not rep.notes, "the report says what was converted (it is said in the report, not as a note: a table in another unit is no problem)")
ok(d.cfg["decl"][K["H"]]["unit"] == "mm" and abs(d.cfg["decl"][K["H"]]["lo"] - 5.08) < 1e-9 and abs(d.cfg["decl"][K["H"]]["hi"] - 101.6) < 1e-9, "the part keeps the declaration in its own unit, limits converted")
row(sec, "Default")["values"][K["H"]] = 5.0
rep = cl.apply(d, sec)
ok(float(d.cfg["cells"]["Default"][K["H"]]) == 25.4 and any(k == K["H"] and "largest allowed" in w and "(4)" in w for _n, k, _v, w in rep.refused),
   "the limits are in the sheet's unit: 5 in is above the 4 in limit, refused, and the value stays")
d, K = make_part()
sec = cl.make_section(d)
col(sec, K["H"])["unit"] = "ft"
col(sec, K["W"])["unit"] = "cm"
col(sec, K["A"])["unit"] = "rad"
row(sec, "Default")["values"][K["H"]] = 2.0
row(sec, "Default")["values"][K["W"]] = 12.5
row(sec, "Default")["values"][K["A"]] = 3.141592653589793
rep = cl.apply(d, sec)
ok(float(d.cfg["cells"]["Default"][K["H"]]) == 609.6 and float(d.cfg["cells"]["Default"][K["W"]]) == 125.0 and abs(float(d.cfg["cells"]["Default"][K["A"]]) - 180.0) < 1e-9,
   "feet, centimetres and radians are converted (2 ft = 609.6 mm, 12.5 cm = 125 mm, pi rad = 180 deg)")
d, K = make_part()
sec = cl.make_section(d)
col(sec, K["H"])["unit"] = "m"
row(sec, "Default")["values"][K["H"]] = "H/2"
row(sec, "Default")["values"][K["H"]] = "H/2 + 0.5"
rep = cl.apply(d, sec)
ok(d.cfg["cells"]["Default"][K["H"]] == "H/2 + 500" and not rep.refused, "an equation written in another unit is converted: the length in it is (H/2 + 0.5 m = H/2 + 500 mm), the name is not (it is in mm already)")
d, K = make_part()
sec = cl.make_section(d)
col(sec, K["H"])["unit"] = "in"
row(sec, "Default")["values"][K["H"]] = "H/2 + 3"
rep = cl.apply(d, sec)
ok(d.cfg["cells"]["Default"][K["H"]] == "H/2 + 76.2" and not rep.refused, "3 in in an equation is 76.2 mm")
row(sec, "Default")["values"][K["H"]] = "Nope/2 + 3"
rep = cl.apply(d, sec)
ok(d.cfg["cells"]["Default"][K["H"]] == "H/2 + 76.2" and any("Nope" in w for _n, _k, _v, w in rep.refused), "an equation in another unit is still checked: a name the part does not know is refused, the old value stays")
d, K = make_part()
sec = cl.make_section(d)
col(sec, K["H"])["unit"] = "m"
row(sec, "Default")["values"][K["H"]] = "H/2"
rep = cl.apply(d, sec)
ok(d.cfg["cells"]["Default"][K["H"]] == "H/2" and not rep.refused, "an equation with no length in it ('H/2') is taken as it is in any unit")
d, K = make_part()
sec = cl.make_section(d)
col(sec, K["H"])["unit"] = "kg"
col(sec, K["A"])["unit"] = "in"
row(sec, "Default")["values"][K["H"]] = 1.0
row(sec, "Default")["values"][K["A"]] = 1.0
rep = cl.apply(d, sec)
ok(sorted(k for k, _w in rep.skipped_cols) == sorted([K["H"], K["A"]]) and all("does not fit" in w for _k, w in rep.skipped_cols),
   "a unit that does not fit the column (kg for a length, inches for an angle) is skipped, with the reason")
ok(float(d.cfg["cells"]["Default"][K["H"]]) == 10.0, "(its values are not taken)")
ok(cl.unit_factor("", "mm") == (1.0, "") and cl.unit_factor("Inches", "mm")[0] == 25.4 and cl.unit_factor("m", "deg")[0] is None and cl.unit_factor("in", "")[0] is None,
   "unit_factor knows the words (case and plurals), and refuses a length unit for an angle or a count")
# keys
d, K = make_part()
sec = cl.make_section(d)
sec["cols"].append(dict(col(sec, K["H"]), key="g:Missing"))
sec["cols"].append(dict(col(sec, K["H"]), key="s:f999"))
rep = cl.apply(d, sec)
ok(sorted(k for k, _w in rep.skipped_cols) == ["g:Missing", "s:f999"], "a column of an item the part does not have is skipped")
d, K = make_part()
d.cfg_del_col("g:W")
sec = cl.make_section(d, keys=["g:H", "g:W"])
row(sec, "Tall")["values"]["g:W"] = 55.0
rep = cl.apply(d, sec)
ok("g:W" in d.cfg["cols"] and rep.added_cols == ["g:W"] and float(d.cfg["cells"]["Tall"]["g:W"]) == 55.0, "a column the table did not have yet is added when the part has the item")
# configurations the sheet does not list
d, K = make_part()
sec = cl.make_section(d)
sec["rows"] = [r for r in sec["rows"] if r["name"] != "Tall"]
rep = cl.apply(d, sec)
ok(rep.kept_extra == ["Tall"] and d.cfg["names"] == ["Default", "Tall"], "a configuration the sheet does not list is kept, and said")
rep = cl.apply(d, sec, drop_missing=True)
ok(rep.dropped == ["Tall"] and d.cfg["names"] == ["Default"], "and removed only when asked")
d, K = make_part()
sec = cl.make_section(d)
sec["rows"] = [r for r in sec["rows"] if r["name"] != "Default"]
d.cfg_apply("Tall")
rep = cl.apply(d, sec, drop_missing=True)
ok(d.cfg["names"] == ["Tall"] and d.cfg["active"] == "Tall", "the part always keeps at least one configuration")
ok(raises(lambda: cl.apply(d, {"format": "nope"}), cl.LinkError) is not None, "something that is not a section is refused")
ok(raises(lambda: cl.apply(d, {"format": cl.FORMAT, "version": 99, "rows": []}), cl.LinkError) is not None, "a section from a newer OpenPara is refused")

# ---------------------------------------------------------------------------------------------------------------------------- the table is read-only while a sheet drives it
d, K = make_part()
sec = cl.make_section(d, "Frame")
cl.apply(d, sec, source={"block": "Frame sheet"})
src = cl.source_of(d)
ok(src["owner"] == "sheet" and src["section"] == "Frame" and src["block"] == "Frame sheet" and set(src["keys"]) == set(d.cfg["cols"]), "the part says who it takes its values from")
ok(cl.is_driven(d, key=K["H"]) and cl.is_driven(d, name="Tall") and not cl.is_driven(d, key="g:Other"), "is_driven says which columns and configurations come from the sheet")
m = raises(lambda: d.cfg_set_cell("Tall", K["H"], 5), pm.ModelError)
ok(m is not None and "driven by the sheet table 'Frame'" in m and "change it there" in m, f"a driven value cannot be changed in the part's table: {m}")
ok(raises(lambda: d.cfg_del_col(K["H"]), pm.ModelError) is not None, "a driven column cannot be removed")
ok(raises(lambda: d.cfg_rename("Tall", "T2"), pm.ModelError) is not None and raises(lambda: d.cfg_delete("Tall"), pm.ModelError) is not None, "a driven configuration cannot be renamed or deleted")
d.params["Z"] = "1"
d.cfg_add_col("g:Z")
d.cfg_set_cell("Tall", "g:Z", "5")
ok("g:Z" in d.cfg["cols"] and d.cfg["cells"]["Tall"]["g:Z"] == "5", "an item the sheet does not drive can still be added and edited")
d.cfg_add("Mine")
ok("Mine" in d.cfg["names"] and not cl.is_driven(d, name="Mine"), "a configuration of the part's own can still be added")
ok(float(d.cfg["cells"]["Tall"][K["H"]]) == 30.0, "(and the driven values are untouched)")
# saved on its own: values and declarations stay, no formula
d2 = pm.Document.from_json(d.to_json())
ok(cl.source_of(d2)["section"] == "Frame" and d2.cfg["decl"][K["H"]]["unit"] == "mm", "a part saved on its own keeps where its values came from, and the declarations")
ok(d2.cfg["names"] == d.cfg["names"] and d2.cfg["cells"] == d.cfg["cells"], "and all its configurations")
ok(raises(lambda: d2.cfg_set_cell("Tall", K["H"], 5), pm.ModelError) is not None, "it is still read-only after the part is opened again")
ok(not any(isinstance(v, str) and v.startswith("=") for r in d2.cfg["cells"].values() for v in r.values()), "no formula is kept in the part: values only")
# release
old = cl.release(d2)
ok(old["section"] == "Frame" and cl.source_of(d2) is None, "release: the part owns its table again")
d2.cfg_set_cell("Tall", K["H"], 5)
d2.cfg_rename("Tall", "T2")
ok(d2.cfg["cells"]["T2"][K["H"]] == 5 and d2.cfg["decl"][K["H"]]["kind"] == "number", "and can edit it, with the last values and the declarations kept")
# making a section from a part that kept declarations gives them back
sec_back = cl.make_section(d2, "Frame")
ok(col(sec_back, K["H"])["unit"] == "mm" and col(sec_back, K["A"])["unit"] == "deg", "a new sheet filled from the part gets the declarations the part kept")
# an old part
legacy = {"names": ["Default", "Big"], "active": "Default", "cols": ["g:H"], "cells": {"Default": {"g:H": "10"}, "Big": {"g:H": "50"}}}
dl = pm.Document()
dl.params = {"H": "10"}
dl.cfg = copy.deepcopy(legacy)
dl.cfg_set_cell("Big", "g:H", "60")
dl.cfg_rename("Big", "Huge")
dl.cfg_delete("Default")
ok(dl.cfg["names"] == ["Huge"] and dl.cfg["cells"]["Huge"]["g:H"] == "60", "a part no sheet ever touched works exactly as before")
ok("src" not in dl.cfg and "decl" not in dl.cfg, "(and has nothing of the sheet link in it)")
ok(cl.source_of(dl) is None and not cl.is_driven(dl, key="g:H"), "source_of and is_driven say so")

print()
print("FAILS:", len(FAILS))
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
