"""Stable configuration ids (cfg_ids.py, pm_model.py, asm_model.py, asm_links.py, truss_core.py): a configuration keeps an id when it is renamed, a file from before ids has the same ids in
every copy, and a rename in the part is followed through the Truss Generator and the linked assembly (the truss's names, the sub-assembly, the component's choice, the table's rows).
python test_cfg_ids.py"""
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

# ------------------------------------------------------------------------------------------------------------------------------------ the ids of the models
import cfg_ids as ci
d = pm.Document()
ok(d.cfg_ids() == {"Default": "legacy:Default"} and "ids" not in d.cfg, "a new part has the one configuration Default, with its legacy id, and stores no ids")
d.cfg_add("Wide")
w_id = d.cfg_ids()["Wide"]
ok(w_id != ci.legacy_id("Wide") and not w_id.startswith("legacy:") and d.cfg["ids"] == {"Wide": w_id}, f"a new configuration has an id of its own ({w_id}), and only that one is stored")
d2 = pm.Document.from_json(d.to_json())
ok(d2.cfg_ids() == d.cfg_ids(), "ids survive save and reopen")
d.cfg_add("Copy", copy_of="Wide")
ok(d.cfg_ids()["Copy"] not in (w_id, ci.legacy_id("Copy")), "a copy of a configuration is a new configuration with an id of its own")
d.cfg_rename("Wide", "Wider")
ok(d.cfg_ids()["Wider"] == w_id and "Wide" not in d.cfg_ids(), "a rename keeps the id")
d.cfg_delete("Wider")
d.cfg_add("Wider")
ok(d.cfg_ids()["Wider"] != w_id, "delete and add with the same name is a new configuration (a new id)")
old = {"active": "Default", "names": ["Default", "Wide"], "cols": [], "cells": {"Default": {}, "Wide": {}}}
copies = [pm.Document.from_json(json.dumps({"cfg": json.loads(json.dumps(old))})) if False else None]
dold = pm.Document()
dold.cfg = json.loads(json.dumps(old))
dold2 = pm.Document.from_json(dold.to_json())
ok(dold.cfg_ids() == dold2.cfg_ids() == {"Default": "legacy:Default", "Wide": "legacy:Wide"}, "a file from before ids has the same ids in every copy of it")
dold.cfg_rename("Wide", "Broad")
ok(dold.cfg_ids()["Broad"] == "legacy:Wide" and dold.cfg["ids"] == {"Broad": "legacy:Wide"}, "an old configuration that is renamed keeps its legacy id (and that is stored)")
ok(ci.renames(dold2.cfg, dold.cfg) == {"Wide": "Broad"}, "a copy of the old file sees the rename by the id")
ok(ci.renames({"names": ["A", "B"]}, {"names": ["A", "B"]}) == {}, "nothing is renamed when nothing changed")
ok(ci.renames({"names": ["A", "B"], "ids": {"A": "x1", "B": "x2"}}, {"names": ["B", "A"], "ids": {"A": "x2", "B": "x1"}}) == {}, "two names that swap are left alone")
a = am.Assembly()
a.cfg_add("Wide")
aid = a.cfg_ids()["Wide"]
a.cfg_rename("Wide", "Wider")
ok(a.cfg_ids() == {"Default": "legacy:Default", "Wider": aid}, "an assembly's configurations have ids the same way")
a2 = am.Assembly.from_json(a.to_json())
ok(a2.cfg_ids() == a.cfg_ids(), "and they survive save and reopen")
a.cfg_delete("Wider")
ok("ids" not in a.cfg, "a deleted configuration leaves no id behind")

# ------------------------------------------------------------------------------------------------------------------------------------ a rename in the part, through the pipeline
c = sw.asm.components[0]
cid_ = c["id"]
sub = sw.part_doc(c)
ok(cfg_ids_of := ci.ids_of(sub.cfg), f"the sub-assembly of the truss has ids ({cfg_ids_of})")
PID = d0.cfg_ids()["Wide"]                                    # the id the part gave its configuration Wide
ok(sub.cfg["names"] == ["Default", "Wide"] and ci.ids_of(sub.cfg) == {"Default": "legacy:Default", "Wide": PID} and PID.startswith("c"), "the truss's sub-assembly has the part's configurations with the part's ids")
sw.snapshot()
if "Wide" not in sw.asm.cfg["names"]:                          # a row of the assembly's own table: the component in the truss's Wide configuration (the table already has it since CFG-2)
    sw.asm.cfg_add("Wide")
    sw.asm.cfg_set_cell("Wide", f"c:{cid_}", "Wide") if f"c:{cid_}" in sw.asm.cfg["cols"] else (sw.asm.cfg_add_col(f"c:{cid_}"), sw.asm.cfg_set_cell("Wide", f"c:{cid_}", "Wide"))
sw.asm.cfg_apply("Wide")
sw.doc_memo.clear()
ok(c.get("config") == "Wide" and c.get("config_id") == PID, f"the component is in the truss's Wide configuration and knows its id ({c.get('config')}, {c.get('config_id')})")
XW = comp_x(sw, c)
ok(XW > X0 + 900, f"and the truss is longer ({X0:.0f} -> {XW:.0f})")
W.sync_editors()

tw = W.open_cell(nT.id, "document")                           # the truss has built its Wide configuration (it has part names for it) and it has a placement of a member
tc.Built(tw.p, tw.src, "Wide")
mid0 = tw.p["members"][0]["id"]
tw.p["place"] = {"Wide": {mid0: {"dx": 0.0, "dy": 0.0, "dz": 0.0, "rot": 0.0, "mark": "kept"}}}
ok("Wide" in tw.p["names"] and mid0 in tw.p["names"]["Wide"], "(the truss has part names for its Wide configuration)")
nm_before = dict(tw.p["names"]["Wide"])
W.sync_editors()
pe = W.open_cell(nP.id, "geometry")
pe.doc.cfg_rename("Wide", "Wider")
pe.update_all()
W.sync_editors()
done, failed = W.refresh_project()
ok(not failed, f"Refresh Project after the rename in the part ({failed})")
tw2 = W.open_cell(nT.id, "document")
src2 = tc.SketchSource(tw2.p["sketch"]["doc"], tw2.p["sketch"]["sid"])
ok(src2.configs() == ["Default", "Wider"], f"the truss reads the part's configurations ({src2.configs()})")
ok("Wide" not in tw2.p["names"] and tw2.p["names"].get("Wider") == nm_before, f"the part names of the truss follow the rename ({sorted(tw2.p['names'])})")
ok("Wide" not in tw2.p["place"] and tw2.p["place"].get("Wider", {}).get(mid0, {}).get("mark") == "kept", f"and so do its placements ({sorted(tw2.p['place'])})")
asm = wb_tools.truss_assembly(W, nT)
ok(asm is not None and asm["cfg"]["names"] == ["Default", "Wider"] and ci.ids_of(asm["cfg"]) == {"Default": "legacy:Default", "Wider": PID}, f"the truss's sub-assembly has the new name and the same id ({asm['cfg']['names']}, {ci.ids_of(asm['cfg'])})")
sw2 = W.open_cell(nA.id, "geometry")
c = sw2.asm.components[0]
done = sw2.link_rebuild(ask=False)
rows = [n for n in sw2.asm.cfg["names"] if sw2.asm.cfg["cells"].get(n, {}).get(f"c:{cid_}") == "Wider"]
ok(len(rows) == 1 and not any(sw2.asm.cfg["cells"].get(n, {}).get(f"c:{cid_}") == "Wide" for n in sw2.asm.cfg["names"]), f"the row of the assembly's table follows the rename (rows setting the truss to Wider: {rows})")
sw2.asm.cfg_apply(rows[0])
sw2.doc_memo.clear()
ok(c.get("config") == "Wider" and c.get("config_id") == PID, f"the component is in Wider, the same configuration ({c.get('config')}, {c.get('config_id')})")
XW2 = comp_x(sw2, c)
ok(abs(XW2 - XW) < 1.0, f"and the truss is as long as before the rename ({XW:.0f} -> {XW2:.0f})")
c["config"] = "Gone"                                           # a name nobody knows: the id still finds the configuration
sw2.doc_memo.clear()
ok(abs(comp_x(sw2, c) - XW) < 1.0, "a component whose name is not found is found by its id")
c["config"] = "Wider"

print("FAILED: " + "; ".join(FAILS) if FAILS else "Configuration ids: all passed")
sys.exit(1 if FAILS else 0)
