"""The Master and the blocks between its start and its end (CFG-16): the START of a chain is the first Part or Assembly, the END the last Assembly, and every Assembly in between is the MIDDLE - it gets
no tab, the names pass straight through it - and so do the Truss, Fencing and Chain Generators.  In the real program window: the roles of a chain of any shape; a middle assembly that already has a
tab (a project read before) keeps it and still gets the names; a name typed in the Master reaches the end assembly through a Fencing Generator (the panel is made in every configuration, the assembly
that holds the fence follows it); a Chain Generator passes the names on; a fence whose panel cannot be made in one configuration still gives the others (wb_tools.fence_assembly).
python test_wb_master_gen.py"""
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
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor", "controls", "circuits"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
for n in ("workbench", "sheets", "documents"):
    shutil.copytree(os.path.join(HERE, "dev_addons", n), os.path.join(DEV, n), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox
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


import asm_model as am
import cfg_model
import fence_core as fc
import gpd_app
import pm_model as pm
import sh_partlink as pl
import sk_tools as sk
import wb_master as wm
import wb_parts
import wb_project as wp
import wb_tools
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
import wb_partsheet as ps
T = tempfile.mkdtemp(prefix="opara_wbmastergen_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)
QDialog.exec = lambda self: 0


def part_json(depth, cfgs):
    """A 10 x 10 block extruded by H; one configuration for every entry of cfgs ({name: H}) besides the Default."""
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


def asm_with(parts):
    """An assembly whose components are [(name, kind, object, link id or None)]; -> its JSON."""
    a = am.Assembly()
    for nm, kind, obj, link in parts:
        path = a.embed_part(nm, kind, obj, link=link)
        a.add_component(path, name=nm)
    return json.loads(a.to_json())


def as_window_does(node):
    """The table of an assembly made in its window has a row for each configuration of the parts it holds."""
    wb_parts.AssemblyAdapter.follow_configs(node.data["asm"])


def doc_of(node):
    return pm.Document.from_json(json.dumps(node.data["doc"]))


def asm_of(node):
    return am.Assembly.from_json(json.dumps(node.data["asm"]))


def comp_id(node, start):
    return next(c["id"] for c in asm_of(node).components if c["name"].startswith(start))


def edit_sheet(node, fn):
    with ps._book(W, node, make=True) as bk:
        r = fn(bk.wb)
        ps._store(W, node, bk)
        return r


def read_wb(node, fn):
    with ps._book(W, node) as bk:
        return fn(bk.wb)


def rows_of(node, dn):
    def f(wb):
        sec = pl.read_section(wb, dn)
        return {r["name"]: r["values"] for r in sec["rows"]} if sec else None
    return read_wb(node, f)


def put(node, dn, row, key, value):
    def f(wb):
        b = pl.find_sections(wb)[dn]
        head, first = pl._layout(wb, b)
        col = pl._col_of(wb, b, head, key)
        r = next((r for r in range(first, b.r2 + 1) if pl._text(wb, b.sheet, r, b.c1 + 1) == row), None)
        wb.set_input(b.sheet, r, col, value)
    edit_sheet(node, f)


def update():
    return W.update_project()


def titles(roles):
    return {P.nodes[k].title: v for k, v in roles.items()}


# ---------------------------------------------------------------------------------------------------------------------------- the roles in chains of different shapes
L = W.add_block("sheets", 40, 60, title="Study")
a1 = W.add_block("part", 300, 60, title="Post", data={"doc": part_json(10, {"Large": 30})})
m1 = W.add_block("assembly", 560, 60, title="Frame", data={"asm": asm_with([("Post", "part", a1.data["doc"], a1.id)])})
m2 = W.add_block("assembly", 820, 60, title="Bay", data={"asm": asm_with([("Frame", "assembly", None, m1.id)])})
m2.data["asm"] = asm_with([("Frame", "assembly", m1.data["asm"], m1.id)])
m3 = W.add_block("assembly", 1080, 60, title="Hall", data={"asm": asm_with([("Bay", "assembly", None, m2.id)])})
m3.data["asm"] = asm_with([("Bay", "assembly", m2.data["asm"], m2.id)])
for a, b in ((a1, m1), (m1, m2), (m2, m3)):
    W.scene.make_link(a.id, "geometry", b.id, "parts")
W.scene.make_link(L.id, "document", a1.id, "table")
ok(titles(wm.chain_roles(W, L)) == {"Post": "start", "Frame": "middle", "Bay": "middle", "Hall": "end"}, f"a Part and three Assemblies: the first Part starts it, the last Assembly ends it, the two in between are the middle ({titles(wm.chain_roles(W, L))})")
good, text = wm.read_chain(W, L)
ok(good and "tabs made for Post, Hall" in text and "pass straight through Frame, Bay" in text, f"read the chain: {text}")
ok(read_wb(L, lambda wb: wb.sheet_names()) == ["Master", "Post", "Hall"], "tabs for the start and the end only")
ok(not P.incoming_all(m1.id, "table") and not P.incoming_all(m2.id, "table") and [k.a for k in P.incoming_all(m3.id, "table")] == [L.id], "the Sheets block is wired into those two")

# a Sheets block wired straight into an Assembly: that Assembly starts the chain (what comes before it is not in the Master)
L2 = W.add_block("sheets", 40, 360, title="Second study")
b1 = W.add_block("assembly", 560, 360, title="Start asm", data={"asm": asm_with([("Post", "part", a1.data["doc"], a1.id)])})
b2 = W.add_block("assembly", 820, 360, title="End asm", data={"asm": asm_with([("Start", "assembly", None, b1.id)])})
b2.data["asm"] = asm_with([("Start", "assembly", b1.data["asm"], b1.id)])
W.scene.make_link(b1.id, "geometry", b2.id, "parts")
W.scene.make_link(L2.id, "document", b1.id, "table")
ok(titles(wm.chain_roles(W, L2)) == {"Start asm": "start", "End asm": "end"}, f"an Assembly with the Sheets wire and one Assembly after it: start and end ({titles(wm.chain_roles(W, L2))})")
good, text = wm.read_chain(W, L2)
ok(good and "tabs made for Start asm, End asm" in text and "middle" not in text, f"both get a tab, nothing is in the middle: {text}")
W.scene.remove_nodes([L2.id, b1.id, b2.id])

# blocks that nothing connects are each a start
L3 = W.add_block("sheets", 40, 560, title="Third study")
c1 = W.add_block("assembly", 300, 560, title="Source asm", data={"asm": asm_with([("Post", "part", a1.data["doc"], a1.id)])})
c2 = W.add_block("part", 560, 560, title="Derived part", data={"doc": part_json(10, {})})
ok(titles(wm.chain_roles(W, L3, [c1, c2])) == {"Source asm": "start", "Derived part": "start"}, "blocks that nothing connects are each a start")
W.scene.remove_nodes([L3.id, c1.id, c2.id])

# ---------------------------------------------------------------------------------------------------------------------------- a middle assembly that already has a tab keeps it
real_roles = wm.chain_roles


def legacy_roles(tab, sheets_node, blocks=None):
    r = real_roles(tab, sheets_node, blocks)
    return {k: ("end" if v == "middle" else v) for k, v in r.items()}


wm.chain_roles = legacy_roles                                              # a project read before CFG-16: every block had a tab
ok(wm.read_chain(W, L)[0] and sorted(read_wb(L, lambda wb: wb.sheet_names())) == sorted(["Master", "Post", "Frame", "Bay", "Hall"]), "(a chain read the old way: a tab for every block)")
wm.chain_roles = real_roles
good, text = wm.read_chain(W, L)
ok(good and "already up to date" in text and "a tab it already had is kept: Frame, Bay" in text, f"read again under the new rule: nothing is taken away, and it says so: {text}")
ok(sorted(read_wb(L, lambda wb: wb.sheet_names())) == sorted(["Master", "Post", "Frame", "Bay", "Hall"]) and [k.a for k in P.incoming_all(m1.id, "table")] == [L.id], "the tabs of Frame and Bay are still there and still wired")
good, text = wm.add_name(W, L, "Tall")
ok(good and "4 tab" in text and all("Tall" in (rows_of(L, d) or {}) for d in ("PartTable_Post", "AssemblyTable_Frame", "AssemblyTable_Bay", "AssemblyTable_Hall")), f"and they still get a row for a new name: {text}")
W.scene.remove_nodes([L.id, a1.id, m1.id, m2.id, m3.id])

# ---------------------------------------------------------------------------------------------------------------------------- a name typed at the head reaches the end through a Fencing Generator
N = W.add_block("sheets", 40, 60, title="Fence study")
nP = W.add_block("part", 300, 60, title="Column", data={"doc": part_json(10, {"Large": 30})})
nF = W.add_block("fence", 560, 60, title="Hall fence")
ok(W.scene.make_link(N.id, "document", nP.id, "table") is not None and W.scene.make_link(nP.id, "geometry", nF.id, "source") is not None, "Study -> the part -> the Fencing Generator")
done, failed = W.refresh_project()
ok(not failed, f"the fence takes the part ({failed})")
fw = W.open_cell(nF.id, "document")
pn = fw.add_panel()
fw.pick_at((5, 5, 10))
fw.plane_ok()
fw.pick_at((5, 5, 10))
pn["params"]["pattern"] = "welded"
pn["params"]["mesh"] = "5"
fw.changed(structural=True)
ok(not fc.waiting(pn) and pn["id"] not in fw.errors, f"a panel over the top of the column: {fw.errors.get(pn['id'])}")
ok(W.sync_editors() == [nF.id], "the project takes the fence")
shell.close_tab(shell.tabs.indexOf(fw))
fa = wb_tools.fence_assembly(W, nF)
ok(fa is not None and fa["cfg"]["names"] == ["Default", "Large"], f"the fence gives an assembly with the configurations of the column ({None if fa is None else fa['cfg']['names']})")
nE = W.add_block("assembly", 820, 60, title="Fenced hall", data={"asm": asm_with([("Fence", "assembly", fa, nF.id)])})
as_window_does(nE)
ok(W.scene.make_link(nF.id, "document", nE.id, "parts") is not None, "the fence goes into the assembly")
ok(titles(wm.chain_roles(W, N)) == {"Column": "start", "Fenced hall": "end"}, f"the roles: the fence is no block with a tab ({titles(wm.chain_roles(W, N))})")
good, text = wm.read_chain(W, N)
ok(good and "tabs made for Column, Fenced hall" in text, f"read the chain: {text}")
KF = f"c:{comp_id(nE, 'Fence')}"
er = rows_of(N, "AssemblyTable_Fenced_hall")
ok(set(er) == {"Default", "Large"} and er["Large"].get(KF) == "Large", f"the end's tab picks the fence's configuration of the same name ({er})")
done, failed = update()
ok(not failed, f"Update Project ({failed})")

good, text = wm.add_name(W, N, "Tall")
ok(good and "Tall" in (rows_of(N, "AssemblyTable_Fenced_hall") or {}) and rows_of(N, "AssemblyTable_Fenced_hall")["Tall"].get(KF) == "Tall", f"a name added at the head: the end has a row that picks the fence's Tall ({text})")
put(N, "PartTable_Column", "Tall", "g:H", "50")
W.notes = []
done, failed = update()
ok(not failed, f"Update Project ({failed})")
ok(doc_of(nP).cfg["names"] == ["Default", "Large", "Tall"], f"the column has the configuration Tall ({doc_of(nP).cfg['names']})")
fa = wb_tools.fence_assembly(W, nF)
ok(fa is not None and fa["cfg"]["names"] == ["Default", "Large", "Tall"], f"the Fencing Generator made its panels again with it: the fence has Tall ({None if fa is None else fa['cfg']['names']})")
ft = am.Assembly.from_json(json.dumps(fa))
sc = fc.Scene(json.dumps(fa), cfg_model.spec_of(ft, "Tall"))
panel = next((b for b in sc.bodies if b.comp["name"] == "Panel 1"), None)
bb = panel.solid.bounding_box() if panel is not None else None
ok(bb is not None and abs((bb.min.Z + bb.max.Z) / 2 - 50) < 2.0, f"and the panel of Tall lies on the top of the column at its height of 50 ({None if bb is None else (round(bb.min.Z, 1), round(bb.max.Z, 1))})")
a = asm_of(nE)
ok(a.cfg["names"] == ["Default", "Large", "Tall"] and a.cfg["cells"]["Tall"].get(KF) == "Tall", f"the assembly with the fence has Tall and picks the fence's Tall ({a.cfg['cells']})")
ok(not any("refused" in t.lower() for t in W.notes), f"nothing was refused ({W.notes[:2]})")
ok(all(P.status(n.id, c.key) == wp.OK for n in P.nodes.values() for c in n.spec.cells), "every cell of every block is ok after ONE Update Project")

# ---------------------------------------------------------------------------------------------------------------------------- a Chain Generator in the middle passes the names on as well
nC = W.add_block("chain", 560, 260, title="Hall chain")
nE2 = W.add_block("assembly", 820, 260, title="Chained hall")
ok(W.scene.make_link(nP.id, "geometry", nC.id, "source") is not None and W.scene.make_link(nC.id, "document", nE2.id, "parts") is not None, "(a Chain Generator takes the column and goes into another assembly)")
ids = {nP.id}
ok(wm._follows(W, nC, ids) and wm._follows(W, nF, ids) and wm._follows(W, nE2, ids), "the Master reaches an assembly through the chain, the fence and the assembly that holds one")
ok(not wm._follows(W, nC, {nE.id}) and not wm._follows(W, nE, {nC.id}), "and not the other way round")
W.scene.remove_nodes([nC.id, nE2.id])

# ---------------------------------------------------------------------------------------------------------------------------- a panel that cannot be made in one configuration: the fence still gives the others
def block_part():
    """A 20 x 20 mm block L high (20 in Default, 10 in Short, 40 in Long).  The frame below: two of them, the second suppressed in Tiny, and one panel on the second."""
    d = pm.Document()
    d.params = {"L": "20"}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    sk.add_rect_corner(m, (0, 0), (20, 20))
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="L"))
    d.rebuild()
    d.cfg_add_col("g:L")
    for n, v in (("Short", 10), ("Long", 40)):
        d.cfg_add(n)
        d.cfg_set_cell(n, "g:L", str(v))
    d.cfg_apply("Default")
    d.rebuild()
    return json.loads(d.to_json())


A = am.Assembly()
path = A.embed_part("Block", "part", block_part())
bA = A.add_component(path, "Block A", pos=(0, 0, 0), fixed=True)
bB = A.add_component(path, "Block B", pos=(100, 0, 0), fixed=True)
for c in (bA, bB):
    A.cfg_add_col(f"c:{c['id']}")
for nm, pc in (("Tiny", "Short"), ("Huge", "Long")):
    A.cfg_add(nm)
    for c in (bA, bB):
        A.cfg_set_cell(nm, f"c:{c['id']}", pc)
A.cfg_add_col(f"x:{bB['id']}")
for nm in A.cfg["names"]:
    A.cfg_set_cell(nm, f"x:{bB['id']}", nm == "Tiny")
A.cfg_apply("Default")
TXT = A.to_json()
scD = fc.Scene(TXT, cfg_model.spec_of(A, "Default"))
body = scD.body(bB["id"])
top = max(body.solid.faces(), key=lambda f: f.center().Z)
pj = fc.new_project("Whole")
pj["source"] = {"name": "frame", "origin": "assembly", "asm": TXT, "config": cfg_model.spec_of(A, "Default")}
q = fc.add_panel(pj, {"pattern": "welded", "mesh": "5", "wire": "1"})
q["pick"]["plane"], q["pick"]["bnd"] = fc.face_pick(body, top), [fc.edge_pick(body, e) for e in top.edges()]
folder = os.path.join(T, "whole.fence")
fc.save(pj, folder)
nW = W.add_block("fence", 560, 460, title="Partial fence")
nW.data["files"] = wp.pack_folder(folder)
fo = wb_tools.fence_assembly(W, nW)
ok(fo is not None, f"a panel made in two of three configurations: the fence is given ({W.node_state[nW.id].get('asm_why')})")
ok("Panel 1 (Tiny)" in W.node_state[nW.id].get("asm_why", ""), f"and it says where the panel is missing ({W.node_state[nW.id].get('asm_why')})")
oa = am.Assembly.from_json(json.dumps(fo))
ok(oa.cfg["names"] == ["Default", "Tiny", "Huge"], f"with the three configurations of the input ({oa.cfg['names']})")
pcomp = next(c for c in oa.components if c["name"] == "Panel 1")
ok([bool(oa.cfg["cells"][n].get(f"x:{pcomp['id']}")) for n in oa.cfg["names"]] == [False, True, False], "the panel is suppressed in Tiny and only there")

shutil.rmtree(UD, True)
print()
print("FAILED" if FAILS else "ALL OK", len(FAILS))
for f in FAILS:
    print(" -", f)
sys.exit(1 if FAILS else 0)
