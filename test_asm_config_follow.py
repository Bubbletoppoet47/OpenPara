"""The assembly's configuration table and its parts (asm_cfg_follow.py, assembly.py, wb_parts.py, config_panels.py), as CFG-20 has it: the rows of an assembly are ITS OWN configurations (a new
assembly has Default; the person adds the rest).  A truss or part that is inserted gets only the column that picks its configuration, no row; a row that has the same name as one of the part's
configurations picks it when the column is made (mix and match by name); a new configuration in the part adds no row (it can be picked in the column); a rename in the part renames the cells
that picked it, never a row; a part from a file is the same.  Rows made from parts before CFG-20 (cfg["follow"], in files that exist) keep their names, their cells follow the part's rename
and a configuration the part loses marks the row.  (CFG-2 made one row per configuration of the part; its checks were replaced on 28 Dec 2026 by the ones below, on purpose.)
python test_asm_config_follow.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(290, exit=True)
import json
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
shutil.copytree(os.path.join(HERE, "dev_addons", "workbench"), os.path.join(DEV, "workbench"), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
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


import asm_links as al
import asm_model as am
import assembly
import gpd_app
import pm_model as pm
import sk_tools as sk
import truss_core as tc
import wb_nodes
import wb_parts
import wb_project as wp
import wb_tab
import wb_tools
import PyQt6.QtWidgets as qw
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
T = tempfile.mkdtemp(prefix="opara_wbtl_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)


def build_doc(span=3000):
    """A part with one sketch of three lines (a triangle) and two configurations (Default and Wide) of its Span."""
    d = pm.Document()
    d.params = {"Span": str(span)}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    l1 = sk.add_line(m, (0, 0), (span, 0))
    l2 = sk.add_line(m, (span, 0), (span / 2, 800))
    l3 = sk.add_line(m, (span / 2, 800), (0, 0))
    a0, a1 = m.lns[l1]
    b0, b1 = m.lns[l2]
    c0, c1 = m.lns[l3]
    sk.con(m, "coincident", [("pt", a1), ("pt", b0)])
    sk.con(m, "coincident", [("pt", b1), ("pt", c0)])
    sk.con(m, "coincident", [("pt", c1), ("pt", a0)])
    sk.con(m, "coincident", [("pt", a0), ("pt", 0)])
    sk.con(m, "horizontal", [("ln", l1)])
    sk.con(m, "dim_len", [("ln", l1)], value=float(span), expr="Span", name="SpanDim")
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.cfg_add_col("g:Span")
    d.cfg_add("Wide")
    d.cfg_set_cell("Wide", "g:Span", str(span + 1000))
    d.cfg_apply("Default")
    return d


def doc_json(d):
    return json.loads(d.to_json())


def comp_x(w, c):
    return w.solid_of(c).bounding_box().size.X


# ------------------------------------------------------------------------------------------------------------------------------------ the cells and the wires
sp = wp.spec_of("truss")
ok([c.key for c in sp.cells] == ["sketch", "document"], "a Truss Generator block has a Sketch cell and the Truss Generator cell")
ok(sp.cell("sketch").role == "import" and sp.cell("sketch").optional and not sp.cell("sketch").many and sp.cell("document").provides == ("truss",), "the Sketch cell takes one wire and may stay empty; the truss cell gives one thing")
d0 = build_doc()
nP = W.add_block("part", 60, 60, title="Frame sketch", data={"doc": doc_json(d0)})
nP2 = W.add_block("part", 60, 260, title="Other", data={"doc": doc_json(build_doc(2000))})
nT = W.add_block("truss", 360, 60, title="Roof truss")
nA = W.add_block("assembly", 700, 60, title="Hall")
ok(P.status(nT.id, "sketch") == wp.OK, f"with nothing wired the Sketch cell is ok ({P.status(nT.id, 'sketch')})")
ok(P.status(nT.id, "document") == wp.INCOMPLETE, "and the truss itself is incomplete (nothing in it)")
k = W.scene.make_link(nP.id, "geometry", nT.id, "sketch")
ok(k is not None and [x.a for x in P.incoming_all(nT.id, "sketch")] == [nP.id], "a Part block wires into the Sketch cell")
ok(W.scene.make_link(nP2.id, "geometry", nT.id, "sketch") is None, "only one (a second part is refused: single input)")
ok(W.scene.make_link(nP.id, "geometry", nT.id, "document") is None, "the truss cell takes nothing in")
ok(P.status(nT.id, "sketch") == wp.REFRESH, f"a wired part says refresh ({P.status(nT.id, 'sketch')})")
ok(W.scene.make_link(nT.id, "document", nA.id, "parts") is not None, "the truss wires into the Parts cell of an assembly")
ok(W.scene.make_link(nT.id, "document", nA.id, "geometry") is None, "(and not into the assembly's own cell)")
nT2 = W.add_block("truss", 360, 260, title="Second")
ok(W.scene.make_link(nT.id, "document", nT2.id, "sketch") is None, "a truss does not wire into another truss's sketch")
ok(W.scene.make_link(nT2.id, "document", nA.id, "parts") is not None, "(a second truss may go into the same assembly: the assembly takes any number)")
W.scene.remove_nodes([nT2.id])

# ------------------------------------------------------------------------------------------------------------------------------------ Refresh takes the sketch of the part (the truss is closed)
done, failed = W.refresh_project()
ok(not failed and P.status(nT.id, "sketch") == wp.OK, f"Refresh Project takes the sketch ({P.status(nT.id, 'sketch')}, {failed})")
files = nT.data.get("files")
ok(files and {"project.json", "sketch.gpd"} <= set(files), f"the block holds the truss folder with the sketch ({sorted(files or {})})")
ok(P.status(nT.id, "document") == wp.OK, "the truss has something in it now")
tf = os.path.join(T, "peek.truss")
wp.unpack_folder(files, tf)
pj = tc.load(tf)
ok(pj["sketch"]["name"] and tc.SketchSource(pj["sketch"]["doc"], pj["sketch"]["sid"]).configs() == ["Default", "Wide"], "its sketch is the part's (both configurations)")
ok(len(pj["members"]) == 3 and all(m["profile"] is None for m in pj["members"]), "every line of it is a member already, none with a profile yet")
ok(wb_tools.truss_assembly(W, nT) is None, "a truss whose members have no profile gives nothing to an assembly")

# ------------------------------------------------------------------------------------------------------------------------------------ the window: the wired part is offered; members are made
tw = W.open_cell(nT.id, "document")
ok(tw is not None and tw.wb is not None, "the truss window of the block has the Workbench hook")
# (changed with the rebuilt Truss Generator: there is no Import source list; the window has the wired Part's sketch by itself)
ok(tw.wb.part_block() is not None and tw.wb.part_block().title == "Frame sketch" and tw.p["sketch"]["name"], f"the window has the sketch of the wired part ({tw.p['sketch']['name']})")
ok(tw.p["name"] == nT.title, "and the truss is named after its block")
ok(len(tw.lines()) == 3 and tw.p["sketch"]["name"], "the window shows the part's three lines")
ok(len(tw.p["members"]) == 3 and tw.sel_member == tw.p["members"][0]["id"], "the window has the three members loaded (the first is selected)")
tw.new_profile()                                          # press a new profile, then click each line: the members get it and are built
for lid in list(tw.lines()):
    tw.line_picked(lid)
ok(all(m["profile"] == tw.brush for m in tw.p["members"]) and len(tw.built.members) == 3, "a profile on each of the three members")
ch = W.sync_editors()
ok(ch == [nT.id], f"the project takes the truss ({ch})")
ok(P.status(nA.id, "parts") == wp.REFRESH or P.status(nA.id, "parts") == wp.OK, "(the assembly's Parts cell is looking at it)")

# ------------------------------------------------------------------------------------------------------------------------------------ the output: a sub-assembly
asm1 = wb_tools.truss_assembly(W, nT)
ok(asm1 is not None and len(asm1["components"]) == 3 and len(asm1["parts"]) == 3 and all(v["kind"] == "part" for v in asm1["parts"].values()), "the truss gives ONE assembly with its three members as parts inside it")
ok(all(am.is_embedded(c["path"]) for c in asm1["components"]), "the members are copies inside it (no file)")
ok(asm1["cfg"]["names"] == ["Default", "Wide"], "with the configurations of the sketch")
wb_tools.truss_assembly(W, nT)
W.node_state[nT.id].pop("asm_cache")
asm2 = wb_tools.truss_assembly(W, nT)
ok(asm1 == asm2, "built again from the same truss it is the same (a reopened project does not look changed)")

# ------------------------------------------------------------------------------------------------------------------------------------ Insert Component: the wired truss is linked
sw = W.open_cell(nA.id, "geometry")
ASKED = []
sw.ask_rebuild = lambda names: (ASKED.append(list(names)), True)[1]
items = wb_parts.project_sources(W, exclude=nA.id)
ok([(i["name"], i["linked"], i["what"]) for i in items if i["what"] == "truss"] == [("Roof truss", True, "truss")], f"the chooser offers the wired truss, linked ({[(i['name'], i['linked'], i['what']) for i in items]})")
wb_parts.choose_sources = lambda tab, its, parent=None: ("project", [i for i in its if i["what"] == "truss"])
sw.insert_dialog()
ok(len(sw.asm.components) == 1, "the truss was inserted as ONE component")
c = sw.asm.components[0]
ent = sw.asm.parts[am.embed_key(c["path"])]
ok(ent["kind"] == "assembly" and ent.get("link") == nT.id, f"a sub-assembly that follows the truss block ({ent['kind']}, {ent.get('link')})")
X0 = comp_x(sw, c)
ok(sw.solid_of(c) is not None and X0 > 2900, f"it builds (the truss is {X0:.0f} long)")
ok(W.sync_editors() == [nA.id] and P.status(nA.id, "geometry") == wp.OK and P.status(nA.id, "parts") == wp.OK, "the project takes the assembly; nothing waits to be refreshed")
sw.refresh_tree()
txt = []
root = sw.tree.topLevelItem(0)
for i in range(root.childCount()):
    if root.child(i).text(0).startswith("Components"):
        txt = [root.child(i).child(j).text(0) for j in range(root.child(i).childCount())]
ok(any(t.endswith("(linked)") for t in txt), f"the tree says (linked) ({txt})")

# ------------------------------------------------------------------------------------------------------------------------------------ inserted: the column, no row (CFG-20)
import asm_cfg_follow as acf
import cfg_ids as ci
cid_ = sw.asm.components[0]["id"]
ck = f"c:{cid_}"
cf = sw.asm.cfg
ok(cf["names"] == ["Default"], f"the truss came in with no row for its configurations: the assembly has its own ({cf['names']})")
ok(ck in cf["cols"] and cf["cells"]["Default"][ck] == "Default" and not cf.get("follow"), f"it got the column that picks its configuration, on the configuration it is in ({cf['cells']})")
ok(cf["active"] == "Default", "the assembly stays in the configuration it was in")
sw.asm.cfg_add("Wide")                                          # a row of the assembly's own, made by hand
sw.asm.cfg_set_cell("Wide", ck, "Wide")
ok(cf["names"] == ["Default", "Wide"], "the person adds the assembly's own row")
for name, lo in (("Wide", 4200), ("Default", 3100)):
    sw.asm.cfg_apply(name)
    sw.doc_memo.clear()
    cc = sw.asm.components[0]
    ok(cc.get("config") == name and (comp_x(sw, cc) > lo), f"picking the row {name} puts the truss in {name} (length {comp_x(sw, cc):.0f})")
W.sync_editors()
sw.asm.cfg_add("Mine")                                         # a row made by hand, with its own cell
sw.asm.cfg_set_cell("Mine", ck, "Wide")
mine_before = dict(sw.asm.cfg["cells"]["Mine"])
Mid = ci.id_of(sw.asm.cfg, "Mine")
names_before = list(sw.asm.cfg["names"])
ok(sw.follow_configs() is None, "nothing changes when nothing changed")

# ------------------------------------------------------------------------------------------------------------------------------------ a new configuration in the part: no row, but it can be picked
pe = W.open_cell(nP.id, "geometry")
pe.doc.cfg_add("Long")
pe.doc.cfg_set_cell("Long", "g:Span", "5000")
pe.doc.cfg_apply("Default")
pe.update_all()
W.sync_editors()
done, failed = W.refresh_project()
ok(not failed, f"Refresh Project ({failed})")
cf = sw.asm.cfg
ok(cf["names"] == names_before and "Long" not in cf["names"], f"Refresh Project made no row for Long ({cf['names']})")
ok(cf["cells"]["Mine"] == mine_before and ci.id_of(cf, "Mine") == Mid, "the rows of the assembly are as they were")
sw.asm.cfg_add("Longer assembly")
sw.asm.cfg_set_cell("Longer assembly", ck, "Long")
sw.asm.cfg_apply("Longer assembly")
sw.doc_memo.clear()
ok(comp_x(sw, sw.asm.components[0]) > 5100, f"a row of the assembly's own picks Long: longer still ({comp_x(sw, sw.asm.components[0]):.0f})")
sw.asm.cfg_apply("Default")
sw.doc_memo.clear()
W.sync_editors()

# ------------------------------------------------------------------------------------------------------------------------------------ a rename in the part renames the cells that picked it, never a row
pe.doc.cfg_rename("Long", "Broad")
pe.update_all()
W.sync_editors()
W.refresh_project()
cf = sw.asm.cfg
ok("Longer assembly" in cf["names"] and "Broad" not in cf["names"] and "Long" not in cf["names"], f"the rows keep their names ({cf['names']})")
ok(cf["cells"]["Longer assembly"][ck] == "Broad", f"the cell that picked it follows the rename ({cf['cells']['Longer assembly']})")
sw.asm.cfg_apply("Longer assembly")
sw.doc_memo.clear()
ok(comp_x(sw, sw.asm.components[0]) > 5100, "and the row still puts the truss in the configuration that was Long")
sw.asm.cfg_apply("Default")
sw.doc_memo.clear()

# ------------------------------------------------------------------------------------------------------------------------------------ the assembly closed: Refresh Project does the same in its data
W.sync_editors()
ok(shell.close_tab(shell.tabs.indexOf(sw)), "(the assembly tab is closed)")
pe.doc.cfg_add("Tall")
pe.doc.cfg_set_cell("Tall", "g:Span", "6000")
pe.doc.cfg_apply("Default")
pe.update_all()
W.sync_editors()
done, failed = W.refresh_project()
data = nA.data["asm"]
ok(not failed and "Tall" not in data["cfg"]["names"], f"a closed assembly gets no row for Tall either ({data['cfg']['names']})")
ok(data["cfg"]["cells"]["Mine"] == mine_before and data["cfg"]["cells"]["Default"][ck] == "Default", "and keeps what was there")
sw = W.open_cell(nA.id, "geometry")
sw.ask_rebuild = lambda names: True
ok(sw.asm.cfg["names"] == data["cfg"]["names"], "opened, it shows the same rows")
sw.asm.cfg_set_cell("Mine", ck, "Tall")
sw.asm.cfg_apply("Mine")
sw.doc_memo.clear()
ok(comp_x(sw, sw.asm.components[0]) > 6100, f"a row picks Tall in the column ({comp_x(sw, sw.asm.components[0]):.0f})")
sw.asm.cfg_apply("Default")

# ------------------------------------------------------------------------------------------------------------------------------------ a part from a file: its column on insert, rows that have its names pick them
dp = pm.Document()
dp.cfg_add("Small")
dp.cfg_add("Big")
dtext = dp.to_json()
sw.asm.cfg_add("Small")                                        # a row of the assembly that has the same name as a configuration of the part
n0 = list(sw.asm.cfg["names"])
sw.insert_files([{"name": "Plain part", "kind": "part", "text": dtext, "link": None}])
c2 = sw.asm.components[-1]
ck2 = f"c:{c2['id']}"
cf = sw.asm.cfg
ok(ck2 in cf["cols"] and cf["names"] == n0, f"a part from a file gets its column on insert and no row ({cf['names']})")
ok(cf["cells"]["Small"][ck2] == "Small" and cf["cells"]["Default"][ck2] == "Default", f"a row with the part's name picks it when the column is made, the others stay on the part as it is ({[cf['cells'][n].get(ck2) for n in cf['names']]})")
ok(cf["cells"]["Mine"][ck2] == "Default" and cf["cells"]["Wide"][ck2] == "Default", "(a row named like no configuration of the part leaves the part on its own)")
ok(cf["cells"]["Small"][ck] == cf["cells"]["Default"][ck], "the row that picked the part's Small leaves the truss as it is there")
ok(not cf.get("follow"), "no row remembers a configuration of a part (nothing is made from a part any more)")
ent = sw.asm.parts[am.embed_key(c2["path"])]
ok(not ent.get("link"), "it is not linked")
dq = pm.Document.from_json(dtext)
dq.cfg_add("Tiny")                                             # the part changes: no link, nothing follows it, and a row is never made
ent["doc"] = json.loads(dq.to_json())
sw.doc_memo.clear()
sw.part_cache = {}
ok("Tiny" not in sw.asm.cfg["names"], "nothing follows a part that has no link")
ok(sw.follow_configs() is None and "Tiny" not in sw.asm.cfg["names"], "pressing follow makes no row for it either")
ok(not hasattr(sw.cfg_panel, "follow_parts"), "(there is no Add Rows for Parts button any more)")

# ------------------------------------------------------------------------------------------------------------------------------------ a table that has rows made from a part before CFG-20 (files that exist)
pcfg = {"active": "Default", "names": ["Default", "Old", "Other"], "cols": [], "cells": {"Default": {}, "Old": {}, "Other": {}}}
for n in pcfg["names"]:
    ci.add(pcfg, n)
old = {"active": "Default", "names": ["Default", "Old", "Mine"], "cols": ["c:k1"],
       "cells": {"Default": {"c:k1": "Default"}, "Old": {"c:k1": "Old"}, "Mine": {"c:k1": "Other"}},
       "follow": {"Old": {"k1": {"id": ci.id_of(pcfg, "Old"), "name": "Old"}}}}
ci.add(old, "Default")
ci.add(old, "Old")
ci.add(old, "Mine")
comp_k1 = {"id": "k1", "path": "p", "config": "Default"}
rep = acf.follow(old, [comp_k1], lambda c: pcfg)
ok(old["names"] == ["Default", "Old", "Mine"] and rep["gone"] == [] and not rep.get("added"), f"a table of an older file is left alone: no row made, none renamed ({old['names']}, {rep})")
ci.move(pcfg, "Old", "Older")                                   # the part renames Old (it keeps its id)
pcfg["names"][1] = "Older"
pcfg["cells"]["Older"] = pcfg["cells"].pop("Old")
rep = acf.follow(old, [comp_k1], lambda c: pcfg)
ok(old["names"] == ["Default", "Old", "Mine"], f"the row of an older file keeps its name when the part renames ({old['names']})")
ok(old["cells"]["Old"]["c:k1"] == "Older" and old["follow"]["Old"]["k1"]["name"] == "Older", f"but its cell follows the part ({old['cells']['Old']})")
ok(old["cells"]["Mine"]["c:k1"] == "Other", "a cell the person set to something else is not touched")
pcfg["names"].remove("Older")                                   # the part loses it
pcfg["cells"].pop("Older")
ci.drop(pcfg, "Older")
rep = acf.follow(old, [comp_k1], lambda c: pcfg)
ok(rep["gone"] == ["Old"] and acf.gone_rows(old) == {"Old": ["k1"]} and "Old" in old["names"], f"a configuration the part loses marks the row of an older file, which stays ({rep['gone']})")
old["src"] = {"section": "Variants"}                             # a sheet drives it: nothing is touched
ok(acf.follow(old, [comp_k1], lambda c: pcfg) == {"added": [], "renamed": [], "gone": [], "filled": 0}, "a table a sheet drives is not touched")
# the generators' own assembly (Fencing, Chain Generator) still has a row for each configuration of its input
gen = {"active": "Default", "names": ["Default"], "cols": [], "cells": {"Default": {}}}
ci.add(gen, "Default")
pg = {"active": "Default", "names": ["Default", "Tall"], "cols": [], "cells": {"Default": {}, "Tall": {}}}
ci.add(pg, "Default")
ci.add(pg, "Tall")
rep = acf.follow(gen, [{"id": "g1", "path": "p", "config": "Default"}], lambda c: pg, rows=True)
ok(gen["names"] == ["Default", "Tall"] and gen["cells"]["Tall"]["c:g1"] == "Tall" and rep["added"] == ["Tall"], f"the assembly a generator makes has the configurations of its input ({gen['names']})")
acf.drop_row(gen, "Tall")
gen["names"].remove("Tall")
rep = acf.follow(gen, [{"id": "g1", "path": "p", "config": "Default"}], lambda c: pg, rows=True)
ok("Tall" not in gen["names"], "(a generator's row deleted by hand is not made again)")

# ------------------------------------------------------------------------------------------------------------------------------------ undo and a file on its own
sw.snapshot()
js = sw.asm.to_json()
a3 = am.Assembly.from_json(js)
ok(a3.cfg["names"] == sw.asm.cfg["names"] and a3.cfg.get("follow") == sw.asm.cfg.get("follow"), "the rows are saved in the assembly's file")
ok(a3.cfg["cells"]["Mine"][ck] == "Tall", "(a file on its own switches the truss with them)")

print("FAILED: " + "; ".join(FAILS) if FAILS else "Assembly configuration rows: all passed")
sys.exit(1 if FAILS else 0)
