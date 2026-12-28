"""cfg_link.py + asm_model.py (a table section drives the configuration table of an ASSEMBLY, feed-forward only): the section made from an assembly (only what a sheet may drive: which
configuration of each part, what is suppressed), the declarations (the parts' configurations as the choices, live; yes / no for a suppress switch), the assembly taking a section
(configurations matched by stable id, then by name; a part configuration its part does not have refused with the list; mate values, pattern numbers and globals refused as columns), the
table read-only while a sheet drives it, nothing added by the follow of the parts, drift noticed, the part configurations no row uses, release, a closed assembly (no window: the copies of
the parts inside it tell what they have), and an assembly that no sheet ever touched working exactly as before.   python test_cfg_asm.py"""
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

import asm_cfg_follow
import asm_model as am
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


def make_part(depth, cfgs):
    """A 10 x 10 block extruded by H, with one configuration per entry of cfgs ({name: H}); the part's own Default is H = depth."""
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


def make_asm():
    """Three components: a Frame (Default, Large, Compact), a Bolt (Default, M10) and a Screw (the Bolt's part again); two mates; a closed assembly (no window)."""
    a = am.Assembly()
    pf = a.embed_part("Frame", "part", make_part(10, {"Large": 30, "Compact": 5}))
    pb = a.embed_part("Bolt", "part", make_part(10, {"M10": 12}))
    cf = a.add_component(pf, fixed=True)
    cb = a.add_component(pb)
    cs = a.add_component(pb, name="Screw")
    m1 = a.add_mate("distance", [], value=5.0)
    m2 = a.add_mate("distance", [], value=7.0)
    return a, cf, cb, cs, m1, m2


A, CF, CB, CS, M1, M2 = make_asm()
KF, KB, XB, XS, MB1, MB2 = f"c:{CF['id']}", f"c:{CB['id']}", f"x:{CB['id']}", f"x:{CS['id']}", f"m:{M1['id']}", f"m:{M2['id']}"
KEYS = [KF, KB, XB, XS, MB1]

# ---------------------------------------------------------------------------------------------------------------------------- an assembly without a window knows what its parts have
ok(cl.is_assembly(A) and not cl.is_assembly(pm.Document()), "an Assembly is told from a Part")
ok(A.cfg_part_names(CF) == ["Default", "Large", "Compact"], f"the copy of the part inside the assembly tells its configurations ({A.cfg_part_names(CF)})")
ok(A.cfg_part_names(CB) == ["Default", "M10"] and A.cfg_part_names(CS) == ["Default", "M10"], "also for the bolt and the screw (the same part)")
ok(set(A.cfg_part_ids(CF)) == {"Default", "Large", "Compact"} and all(A.cfg_part_ids(CF).values()), "and their stable ids")
ok(A.cfg_read(KF) == "Default" and A.cfg_read(XS) is False and A.cfg_read(MB1) is False, "a column reads what the assembly has now (the part's active configuration, not suppressed)")
ok(A.cfg_read("v:" + M1["id"]) == 5.0, "a mate's value is still read")
A.cfg_write(KF, "Large")
ok(A.comp(CF["id"])["config"] == "Large" and A.comp(CF["id"]).get("config_id") == A.cfg_part_ids(CF)["Large"], "writing a part configuration also keeps its stable id")
A.cfg_write(KF, "Default")
A.comp(CF["id"]).pop("config", None)
A.comp(CF["id"]).pop("config_id", None)

# ---------------------------------------------------------------------------------------------------------------------------- the section made from an assembly
sec = cl.make_section(A, "Variants", KEYS + ["v:" + M1["id"], "g:H"])
ok(sec["target"] == "assembly" and sec["name"] == "Variants", "the section says it is for an assembly")
ok([c["key"] for c in sec["cols"]] == KEYS, f"only what a sheet may drive goes in (c:, x:, m:); a mate's value and a global are left out ({[c['key'] for c in sec['cols']]})")
by = {c["key"]: c for c in sec["cols"]}
ok(by[KF]["kind"] == "choice" and by[KF]["choices"] == ["Default", "Large", "Compact"], "a part configuration is a choice, with the configurations its part has")
ok(by[KF]["unit"] == "" and not by[KF]["expr"], "with no unit and no equations")
ok(by[XS]["kind"] == "yesno" and by[MB1]["kind"] == "yesno", "a suppress switch of a part or of a mate is yes / no")
ok(by[KF]["label"].startswith("Configuration@") and by[XS]["label"].startswith("$SUPPRESS@"), f"the labels are the assembly's own ({by[KF]['label']}, {by[XS]['label']})")
ok([r["name"] for r in sec["rows"]] == ["Default"] and sec["rows"][0]["values"][KF] == "Default", "one row for the assembly's configuration, with what it has")
sec_all = cl.make_section(A, "All")
ok(sec_all["cols"] == [] or all(c["key"].partition(":")[0] in cl.ASM_KEYS for c in sec_all["cols"]), "with no keys the table's own columns are taken: only the ones a sheet may drive")
ok(cl.key_problem(A, "v:M1") and cl.key_problem(A, "n:P1:n") and cl.key_problem(A, "g:H") and cl.key_problem(A, KF) is None, "key_problem: values, patterns and globals are refused, the three kinds are fine")
ok(cl.key_problem(pm.Document(), "g:H") is None, "a part's columns are still all fine")

# ---------------------------------------------------------------------------------------------------------------------------- the assembly takes a section
sec["rows"] = [
    {"id": "legacy:Default", "name": "Default", "values": {KF: "Default", KB: "Default", XB: False, XS: True, MB1: False}},
    {"id": None, "name": "Large", "values": {KF: "large", KB: "M10", XB: False, XS: True, MB1: False}},
    {"id": None, "name": "Light", "values": {KF: "Compact", KB: "M99", XB: True, XS: False, MB1: True}},
]
before = copy.deepcopy(A.cfg)
prev = cl.preview(A, sec)
ok(A.cfg == before and A.cfg.get("src") is None, "a preview changes nothing")
ok("Large" in prev.added and "Light" in prev.added and prev.refused, f"and says what would happen ({prev.text()})")
rep = cl.apply(A, sec, source={"block": "Sheets Assembly"})
ok(A.cfg["names"] == ["Default", "Large", "Light"], f"the rows became configurations ({A.cfg['names']})")
ok(A.cfg["cells"]["Large"][KF] == "Large", "a part configuration is found whatever the case it is typed in")
ok(A.cfg["cells"]["Light"][KF] == "Compact" and A.cfg["cells"]["Light"][XB] is True and A.cfg["cells"]["Light"][MB1] is True, "suppression of a part and of a mate are taken")
ok(any(r[0] == "Light" and r[1] == KB and r[2] == "M99" and "Default, M10" in r[3] for r in rep.refused), f"a part configuration the part does not have is refused with the list ({rep.refused})")
ok(A.cfg["cells"]["Light"][KB] == "Default", "and the assembly keeps what it had in that cell")
ok(len(rep.new_ids) == 2 and all(rep.new_ids.values()), "the new configurations got ids for the sheet's Id column")
ok(A.cfg["src"]["owner"] == "sheet" and A.cfg["src"]["block"] == "Sheets Assembly" and A.cfg["src"]["section"] == "Variants" and set(A.cfg["src"]["keys"]) == set(KEYS), "the assembly says whom it takes its choices from")
ok(cl.is_driven(A, key=KF) and cl.is_driven(A, name="Large") and not cl.is_driven(A, key="v:" + M1["id"]), "is_driven answers for columns and configurations")
ok(cl.source_of(A)["section"] == "Variants", "source_of says the table")
ok(A.cfg["decl"][KF]["choices"] is None and A.cfg["decl"][KF]["kind"] == "choice", "the declarations are kept, but not the list of choices (the parts are asked each time)")
ok(not rep.clean and "Default, M10" in rep.text(), "the report is not clean")

# the active row was written into the assembly
ok(A.cfg["active"] == "Default" and A.comp(CS["id"])["suppressed"] is True, "the active row (Default) is on: the screw is suppressed as the sheet says")
A.cfg_apply("Light")
ok(A.comp(CF["id"])["config"] == "Compact" and A.comp(CB["id"])["suppressed"] is True and A.comp(CS["id"])["suppressed"] is False, "activating a row puts every part in its configuration and suppression")
ok(A.mate(M1["id"])["suppressed"] is True and A.mate(M2["id"])["suppressed"] is False, "and the mate suppression")
ok(A.comp(CF["id"]).get("config_id") == A.cfg_part_ids(CF)["Compact"], "a closed assembly keeps the stable id of the part configuration it picked")
A.cfg_apply("Default")

# ---------------------------------------------------------------------------------------------------------------------------- what cannot be a column
bad = {"format": cl.FORMAT, "version": 1, "name": "Other", "target": "assembly",
       "cols": [{"key": "v:" + M1["id"], "kind": "number"}, {"key": "g:H", "kind": "number"}, {"key": "n:P1:n", "kind": "whole"}, {"key": KF, "kind": "choice"}],
       "rows": [{"id": "legacy:Default", "name": "Default", "values": {"v:" + M1["id"]: 3, "g:H": 4, "n:P1:n": 2, KF: "Default"}}]}
r2 = cl.preview(A, bad)
skipd = dict(r2.skipped_cols)
ok(set(skipd) == {"v:" + M1["id"], "g:H", "n:P1:n"} and all("only picks part configurations" in w for w in skipd.values()), f"a mate's value, a global and a pattern's number are refused as columns, with the reason")
ok(A.mate(M1["id"])["value"] == 5.0, "so the mate keeps the value typed in the assembly")
e = raises(lambda: cl.apply(A, {k: v for k, v in sec.items() if k != "target"}), cl.LinkError)
ok(e is not None and "part table" in e and "assembly" in e, f"a part table cannot drive an assembly ({e})")
e = raises(lambda: cl.apply(pm.Document(), sec), cl.LinkError)
ok(e is not None and "assembly table" in e, f"and an assembly table cannot drive a part ({e})")

# ---------------------------------------------------------------------------------------------------------------------------- read-only while a sheet drives it
e = raises(lambda: A.cfg_set_cell("Large", KF, "Compact"), am.MateError)
ok(e is not None and "driven by the sheet table 'Variants'" in e, f"a driven cell cannot be edited in the assembly ({e})")
e = raises(lambda: A.cfg_delete("Large"), am.MateError)
ok(e is not None and "comes from the sheet table" in e, f"a driven configuration cannot be deleted ({e})")
e = raises(lambda: A.cfg_rename("Large", "Big"), am.MateError)
ok(e is not None and "comes from the sheet table" in e, f"or renamed ({e})")
e = raises(lambda: A.cfg_del_col(KF), am.MateError)
ok(e is not None, f"or a driven column removed ({e})")
A.cfg_add("Mine")
ok("Mine" in A.cfg["names"] and A.cfg["cells"]["Mine"][KF] == A.cfg["cells"]["Default"][KF], "a row typed in the assembly is still allowed (the sheet does not know it; it starts as a copy)")
e = raises(lambda: A.cfg_set_cell("Mine", KF, "Large"), am.MateError)
ok(e is not None, "but a column the sheet drives is the sheet's in every row")
A.cfg_delete("Mine")
A.cfg_add_col("v:" + M1["id"])
A.cfg_set_cell("Default", "v:" + M1["id"], 9.0)
ok(A.mate(M1["id"])["value"] == 9.0, "a column the sheet does not drive stays editable in the assembly (a mate's value)")
A.cfg_del_col("v:" + M1["id"])

# ---------------------------------------------------------------------------------------------------------------------------- drift
A.comp(CF["id"])["config"] = "Compact"
A.cfg_capture()
ok(len(A.driven_drift) == 1 and "Configuration@" in A.driven_drift[0], f"a driven value changed in the assembly is noticed ({A.driven_drift})")
A.comp(CF["id"])["config"] = "Default"
A.cfg["cells"]["Default"][KF] = "Default"
A.cfg_capture()
ok(A.driven_drift == [], "nothing is noticed when the assembly has what the sheet says")

# ---------------------------------------------------------------------------------------------------------------------------- the follow of the parts adds nothing while a sheet drives it
rows_before = list(A.cfg["names"])
rf = asm_cfg_follow.follow(A.cfg, A.components, lambda c: A.part_cfg_data(c))
ok(rf == {"added": [], "renamed": [], "gone": [], "filled": 0} and A.cfg["names"] == rows_before, "no row is made for a configuration of a part: the rows are the sheet's")

# ---------------------------------------------------------------------------------------------------------------------------- part configurations no row uses
B, bf, bb, bs, _m1, _m2 = make_asm()
kf = f"c:{bf['id']}"
s2 = cl.make_section(B, "Small", [kf])
s2["rows"] = [{"id": "legacy:Default", "name": "Default", "values": {kf: "Default"}}, {"id": None, "name": "Big", "values": {kf: "Large"}}]
r3 = cl.apply(B, s2)
ok(("Frame<1>", "Compact") in r3.unused and ("Frame<1>", "Default") not in r3.unused and ("Frame<1>", "Large") not in r3.unused, f"the part configuration no row uses is said ({r3.unused})")
ok("no row uses: Frame<1> / Compact" in r3.text() and r3.clean, f"in the report, which stays clean ({r3.text()})")
ok(B.cfg_unused() == [("Frame<1>", "Compact")], "cfg_unused answers the same later")

# ---------------------------------------------------------------------------------------------------------------------------- a rename in the sheet and by id
sec2 = cl.make_section(A, "Variants")
ids = {r["name"]: r["id"] for r in sec2["rows"]}
sec2["rows"][1]["name"] = "Large frame"
rr = cl.apply(A, sec2)
ok(rr.renamed == [("Large", "Large frame")] and "Large frame" in A.cfg["names"] and cfg_ids.id_of(A.cfg, "Large frame") == ids["Large"], f"a renamed row stays the same configuration by its id ({rr.renamed})")

# ---------------------------------------------------------------------------------------------------------------------------- saved on its own, and released
back = am.Assembly.from_json(A.to_json())
ok(back.cfg["src"] == A.cfg["src"] and back.cfg["cells"] == A.cfg["cells"], "the file keeps the values, the declarations and where they came from")
ok(raises(lambda: back.cfg_set_cell("Default", KF, "Large"), am.MateError) is not None, "and a reopened assembly is still read-only where the sheet drives it")
old = cl.release(A)
ok(old["section"] == "Variants" and cl.source_of(A) is None, "release gives the table back")
A.cfg_set_cell("Large frame", KF, "Compact")
A.cfg_rename("Large frame", "Large again")
ok(A.cfg["cells"]["Large again"][KF] == "Compact", "the assembly can edit the values and rows it kept")
rf = asm_cfg_follow.follow(A.cfg, A.components, lambda c: A.part_cfg_data(c))
ok(cl.source_of(A) is None and "Compact" not in A.cfg["names"], "and the follow of its parts works again (it makes no rows, CFG-20)")

# ---------------------------------------------------------------------------------------------------------------------------- an assembly nobody drove is as it always was
C, cf2, cb2, cs2, _a, _b = make_asm()
rf = asm_cfg_follow.follow(C.cfg, C.components, lambda c: C.part_cfg_data(c))
# CFG-20 (28 Dec 2026, changed on purpose): this used to expect a row for each configuration of the part (CFG-2).  The rows of an assembly are its own; the part's names are only what its column picks.
ok("src" not in C.cfg and C.cfg["names"] == ["Default"] and f"c:{cf2['id']}" in C.cfg["cols"], f"without a sheet the rows are the assembly's own, the parts' configurations are not made into rows ({C.cfg['names']})")
C.cfg_add("Large")
ok(raises(lambda: C.cfg_set_cell("Large", f"c:{cf2['id']}", "Compact")) is None and C.cfg["cells"]["Large"][f"c:{cf2['id']}"] == "Compact", "and everything can be edited (a row the person adds picks any configuration of the part)")
cp = C.copy()
ok(cp.cfg == C.cfg_snapshot() and cp is not C, "copy() is the same assembly on its own")

print()
print("FAILS:", len(FAILS))
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
