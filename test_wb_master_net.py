"""One MASTER per NETWORK (CFG-18), in the real program window.  A network is the Part, Assembly, Truss, Fencing and Chain blocks that are wired together, in either direction; it has ONE Master: the names are
global in the network, what is picked and what is suppressed is local to the tab of each assembly (a part that flows into two final assemblies is no problem), and a block has exactly one owner.
What is tested: one Master wired to two parts claims two final assemblies that share one of them (every block gets every name, a new name reaches all of them); the Network table on the Master sheet (what each
block is, what it feeds) and its rewrite; the tabs of the assemblies hold a yes / no column for every component (picks, then components suppressed, in bands named in the title row) and a suppression typed there
reaches only that assembly; a final assembly that gets another assembly after it becomes a middle one, keeps its tab and its wire, and the new end gets a tab; a second Master cannot read a chain that has an
owner (nothing is changed, it says why); a wire that would join two networks that have a Master each is refused; a project that is in that state anyway says so (the Update Project line, the red light);
deleting a component drops its columns from the table of the assembly; a configuration the parts have and the assembly lacks is said at Update Project.
python test_wb_master_net.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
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
import cfg_link as cl
import gpd_app
import pm_model as pm
import sh_partlink as pl
import sk_tools as sk
import wb_master as wm
import wb_partsheet as ps
import wb_project as wp
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
QDialog.exec = lambda self: 0
SAY = []
_say = W.say
W.say = lambda t, *a, **k: (SAY.append(str(t)), _say(t, *a, **k))[1]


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
    a = am.Assembly()
    for nm, kind, obj, link in parts:
        path = a.embed_part(nm, kind, obj, link=link)
        a.add_component(path, name=nm)
    return json.loads(a.to_json())


def asm_of(node):
    return am.Assembly.from_json(json.dumps(node.data["asm"]))


def doc_of(node):
    return pm.Document.from_json(json.dumps(node.data["doc"]))


def comp_id(node, start):
    return next(c["id"] for c in asm_of(node).components if c["name"].startswith(start))


def read_wb(node, fn):
    with ps._book(W, node) as bk:
        return fn(bk.wb)


def edit_sheet(node, fn):
    with ps._book(W, node, make=True) as bk:
        r = fn(bk.wb)
        ps._store(W, node, bk)
        return r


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
    SAY.clear()
    W.notes = []
    return W.update_project()


def settled():
    return all(P.status(n.id, c.key) == wp.OK for n in P.nodes.values() for c in n.spec.cells)


def network_table(node):
    """{block title: (role, [fed titles])} from the Network table at D1 of the Master sheet."""
    def f(wb):
        sh = wm._master_sheet(wb)
        out = {}
        r = 3
        while pl._text(wb, sh, r, wm.NETWORK_AT):
            feeds = pl._text(wb, sh, r, wm.NETWORK_AT + 2)
            out[pl._text(wb, sh, r, wm.NETWORK_AT)] = (pl._text(wb, sh, r, wm.NETWORK_AT + 1), [] if feeds == "none" else feeds.split(", "))
            r += 1
        return (pl._text(wb, sh, 1, wm.NETWORK_AT), [pl._text(wb, sh, 2, wm.NETWORK_AT + j) for j in range(3)], out)
    return read_wb(node, f)


def bands_of(node, dn):
    """[(column key, the word in the title row at its head)] of the columns that have a group word."""
    def f(wb):
        b = pl.find_sections(wb)[dn]
        head, _first = pl._layout(wb, b)
        return [(key, pl._text(wb, b.sheet, b.r1, c)) for c, key in pl._columns(wb, b, head)[0] if pl._text(wb, b.sheet, b.r1, c)]
    return read_wb(node, f)


def keys_of(node, dn):
    def f(wb):
        b = pl.find_sections(wb)[dn]
        head, _first = pl._layout(wb, b)
        return [key for _c, key in pl._columns(wb, b, head)[0]]
    return read_wb(node, f)


def titles(roles):
    return {P.nodes[k].title: v for k, v in roles.items()}


# ---------------------------------------------------------------------------------------------------------------------------- one Master, two final assemblies that share a part
M = W.add_block("sheets", 40, 60, title="Master")
nP = W.add_block("part", 300, 40, title="Post", data={"doc": part_json(10, {"Large": 30})})
nB = W.add_block("part", 300, 300, title="Bolt", data={"doc": part_json(8, {"M10": 12})})
gA = W.add_block("assembly", 600, 40, title="Gate A", data={"asm": asm_with([("Post", "part", nP.data["doc"], nP.id)])})
gB = W.add_block("assembly", 600, 300, title="Gate B", data={"asm": asm_with([("Post", "part", nP.data["doc"], nP.id), ("Bolt", "part", nB.data["doc"], nB.id)])})
for a, b in ((nP, gA), (nP, gB), (nB, gB)):
    W.scene.make_link(a.id, "geometry", b.id, "parts")
ok(W.scene.make_link(M.id, "document", nP.id, "table") is not None and W.scene.make_link(M.id, "document", nB.id, "table") is not None, "one Master wired into both parts")
ok(titles(wm.chain_roles(W, M)) == {"Post": "start", "Bolt": "start", "Gate A": "end", "Gate B": "end"}, f"two starts, two final assemblies ({titles(wm.chain_roles(W, M))})")
ok(sorted(P.nodes[i].title for i in wm.network_of(P, [nP.id])) == ["Bolt", "Gate A", "Gate B", "Post"], "one network: the Bolt is in it through Gate B")
good, text = wm.read_chain(W, M, ask=lambda X, src: True)
ok(good and "start Post, start Bolt" in text and "final Gate A, final Gate B" in text, f"read the chain: {text}")
sheets = read_wb(M, lambda wb: wb.sheet_names())
ok(sheets[0] == "Master" and sorted(sheets[1:]) == ["Bolt", "Gate A", "Gate B", "Post"], f"a tab for every block ({sheets})")
ok(all([k.a for k in P.incoming_all(n.id, "table")] == [M.id] for n in (nP, nB, gA, gB)), "the Master is wired into every block that has a tab (a block has one owner)")
done, failed = update()
ok(not failed and settled(), f"Update Project ({done} done, {failed})")
NAMES = {"Default", "Large", "M10"}
have = {n.title: set((asm_of(n) if n.kind == "assembly" else doc_of(n)).cfg["names"]) for n in (nP, nB, gA, gB)}
ok(all(v == NAMES for v in have.values()), f"every block has every name, whichever part it came from ({have})")

# ---------------------------------------------------------------------------------------------------------------------------- the Network table
head, cols, rows = network_table(M)
ok(head.casefold().startswith("network") and cols == ["Block", "Role", "Feeds"], f"the Master sheet has a Network table ({head}, {cols})")
norm = {k: (v[0], sorted(v[1])) for k, v in rows.items()}
ok(norm == {"Post": ("Start part", ["Gate A", "Gate B"]), "Bolt": ("Start part", ["Gate B"]), "Gate A": ("Final assembly", []), "Gate B": ("Final assembly", [])}, f"the role of each block and what it feeds ({rows})")
good, text = wm.read_chain(W, M, ask=lambda X, src: True)
ok(good and "already up to date" in text and network_table(M)[2] == rows, f"reading again changes nothing, the table is the same ({text})")
edit_sheet(M, lambda wb: wb.set_raw(wm._master_sheet(wb), 4, wm.NETWORK_AT + 1, "hand typed"))
ok(network_table(M)[2]["Bolt"][0] == "hand typed", "(a role typed over by hand)")
ok(wm.read_chain(W, M, ask=lambda X, src: True)[0] and network_table(M)[2]["Bolt"][0] == "Start part", f"what was typed over in the table is written again by the next Read the chain ({network_table(M)[2]})")
edit_sheet(M, lambda wb: wb.set_raw(wm._master_sheet(wb), 1, wm.NETWORK_AT, "my own notes"))
good, _text = wm.read_chain(W, M, ask=lambda X, src: True)
ok(good and read_wb(M, lambda wb: pl._text(wb, wm._master_sheet(wb), 1, wm.NETWORK_AT)) == "my own notes", "a place taken by something else of the person's is left alone")
edit_sheet(M, lambda wb: wb.set_raw(wm._master_sheet(wb), 1, wm.NETWORK_AT, "Network"))
wm.read_chain(W, M, ask=lambda X, src: True)

# ---------------------------------------------------------------------------------------------------------------------------- the tab of an assembly: picks, then components suppressed, in bands
KPA, KPB, KBB = f"c:{comp_id(gB, 'Post')}", f"x:{comp_id(gB, 'Post')}", f"x:{comp_id(gB, 'Bolt')}"
kb = keys_of(M, "AssemblyTable_Gate_B")
groups = [k.partition(":")[0] for k in kb if k.partition(":")[0] in ("c", "x", "m")]
ok(groups == sorted(groups, key="cxm".index) and {"c", "x"} <= set(groups) and "m" not in groups, f"Gate B's table: part picks, then a yes / no column per component, no mate columns unless asked ({kb})")
ok(KBB in kb and KPB in kb, "a yes / no column for the Post and for the Bolt (what can be left out is in sight)")
bd = dict(bands_of(M, "AssemblyTable_Gate_B"))
ok(set(bd.values()) == {"Part picks", "Suppress component"} and bd.get(KPA) == "Part picks" and bd.get(KPB) == "Suppress component", f"the title row names the groups where each starts ({bd})")
ga = rows_of(M, "AssemblyTable_Gate_A")
ok(all(r.get(f"x:{comp_id(gA, 'Post')}") is False for r in ga.values()), f"nothing is suppressed by default ({ga})")
ok(f"x:{comp_id(gB, 'Bolt')}" not in rows_of(M, "AssemblyTable_Gate_A")["Default"], "Gate A has no column for the Bolt: what is suppressed is local to each assembly")

# a suppression typed in one tab reaches that assembly only
put(M, "AssemblyTable_Gate_B", "Large", KBB, "TRUE")
done, failed = update()
ok(not failed and settled(), f"Update Project ({failed})")
ok(asm_of(gB).cfg["cells"]["Large"][KBB] is True and asm_of(gB).cfg["cells"]["Default"][KBB] is False, f"the Bolt is suppressed in Gate B's Large only ({asm_of(gB).cfg['cells']})")
ok(KBB not in asm_of(gA).cfg["cols"] and not any(v for row in asm_of(gA).cfg["cells"].values() for k, v in row.items() if k.startswith("x:")), "and not in Gate A")

# a name added at the head reaches every tab
good, text = wm.add_name(W, M, "Tall")
ok(good and "4 tab" in text and all("Tall" in (rows_of(M, d) or {}) for d in ("PartTable_Post", "PartTable_Bolt", "AssemblyTable_Gate_A", "AssemblyTable_Gate_B")), f"a name added: a row in each of the four tabs ({text})")
put(M, "PartTable_Post", "Tall", "g:H", "50")
done, failed = update()
ok(not failed and settled() and all("Tall" in asm_of(g).cfg["names"] and "Tall" in doc_of(n).cfg["names"] for g, n in ((gA, nP), (gB, nB))), f"and every block has it ({failed})")
ok(asm_of(gA).cfg["cells"]["Tall"][f"c:{comp_id(gA, 'Post')}"] == "Tall" and asm_of(gB).cfg["cells"]["Tall"][KPA] == "Tall", "each assembly picks the Post's Tall")

# ---------------------------------------------------------------------------------------------------------------------------- a final assembly gets another one after it: it becomes a middle one
nY = W.add_block("assembly", 900, 40, title="Yard", data={"asm": asm_with([("Gate A", "assembly", gA.data["asm"], gA.id)])})
ok(W.scene.make_link(gA.id, "geometry", nY.id, "parts") is not None, "Gate A goes into a new assembly, Yard")
ok(titles(wm.chain_roles(W, M)) == {"Post": "start", "Bolt": "start", "Gate A": "middle", "Gate B": "end", "Yard": "end"}, f"Gate A is a middle assembly now, Yard the end ({titles(wm.chain_roles(W, M))})")
good, text = wm.read_chain(W, M, ask=lambda X, src: True)
ok(good and "middle Gate A" in text and "Yard" in text, f"read the chain: {text}")
ok("Gate A" in read_wb(M, lambda wb: wb.sheet_names()) and "Yard" in read_wb(M, lambda wb: wb.sheet_names()) and [k.a for k in P.incoming_all(gA.id, "table")] == [M.id], "Gate A keeps its tab and its wire, Yard has a tab")
ok(network_table(M)[2]["Gate A"] == ("Middle assembly", ["Yard"]) and network_table(M)[2]["Yard"][0] == "Final assembly", f"the Network table says it ({network_table(M)[2]})")
ok(set(rows_of(M, "AssemblyTable_Yard")) == {"Default", "Large", "M10", "Tall"}, f"Yard has every name ({list(rows_of(M, 'AssemblyTable_Yard'))})")
done, failed = update()
ok(not failed and settled() and "Tall" in asm_of(nY).cfg["names"], f"Update Project: the names reach Yard too ({failed})")
ok(KBB not in keys_of(M, "AssemblyTable_Gate_A"), "and Gate A still has no column of Gate B's")

# ---------------------------------------------------------------------------------------------------------------------------- a second Master cannot take over a chain that has an owner
M2 = W.add_block("sheets", 40, 400, title="Second Master")
ok(W.scene.make_link(M2.id, "document", nB.id, "table") is None, "a block that has a table wired in already takes no other (the cell takes ONE wire)")
nF = W.add_block("part", 300, 600, title="Free part", data={"doc": part_json(5, {})})
ok(W.scene.make_link(M2.id, "document", nF.id, "table") is not None and W.scene.make_link(nF.id, "geometry", gB.id, "parts") is not None, "the second Master has a part of its own, and that part goes into Gate B")
sheets_before = read_wb(M, lambda wb: wb.sheet_names())
links_before = sorted((k.a, k.a_cell, k.b, k.b_cell) for k in P.links)
good, text = wm.read_chain(W, M2, ask=lambda X, src: True)
ok(not good and "Nothing was changed" in text and "Second Master" in text and "a network has one Master" in text and "Master" in text, f"the second Master cannot read a chain that has an owner: {text}")
ok(not wm.has_master(M2) and read_wb(M, lambda wb: wb.sheet_names()) == sheets_before and sorted((k.a, k.a_cell, k.b, k.b_cell) for k in P.links) == links_before, "nothing was changed: no registry, no tab, no wire")
ok(P.nodes[gB.id].data.get("table") is not None and [k.a for k in P.incoming_all(gB.id, "table")] == [M.id], "Gate B still takes its table from the first Master")

# ---------------------------------------------------------------------------------------------------------------------------- a wire that joins two networks that have a Master each is refused
W.scene.remove_nodes([M2.id, nF.id])
R1 = W.add_block("sheets", 40, 700, title="Master R")
r1 = W.add_block("part", 300, 700, title="Rod", data={"doc": part_json(10, {"Large": 20})})
a1 = W.add_block("assembly", 600, 700, title="Rack", data={"asm": asm_with([("Rod", "part", r1.data["doc"], r1.id)])})
W.scene.make_link(r1.id, "geometry", a1.id, "parts")
W.scene.make_link(R1.id, "document", r1.id, "table")
ok(wm.read_chain(W, R1, ask=lambda X, src: True)[0] and wm.has_master(R1), "a second network with a Master of its own (Rod -> Rack)")
why = P.why_not_link(a1.id, "geometry", gB.id, "parts")
ok(why is not None and "a network has one Master" in why and "Master R" in why and "Master" in why, f"the wire from Rack into Gate B is refused, and says why: {why}")
ok(W.scene.make_link(a1.id, "geometry", gB.id, "parts") is None and not any(k.a == a1.id and k.b == gB.id for k in P.links), "it is not made on the canvas")
e = None
try:
    P.link(a1.id, "geometry", gB.id, "parts")
except wp.ProjectError as ex:
    e = str(ex)
ok(e is not None and "a network has one Master" in e, f"nor by the project itself ({e})")
ok(P.why_not_link(r1.id, "geometry", nY.id, "parts") is not None, "from any block of one network to any block of the other")
nPlain = W.add_block("part", 300, 900, title="Plain part", data={"doc": part_json(5, {})})
ok(P.why_not_link(nPlain.id, "geometry", gB.id, "parts") is None, "a block with no Master in its network can join a network (it only gets the names after Read the chain)")
ok(P.why_not_link(M.id, "document", nPlain.id, "table") is None, "a Master can take a free part")
ok(P.why_not_link(M.id, "document", r1.id, "table") is not None, "but not a block of a network that another Master has")
ok(not wm.one_owner_problems(P), "no network has two Masters so far")

# ---------------------------------------------------------------------------------------------------------------------------- a project that is in that state anyway says so
P.links.append(wp.Link(a1.id, "geometry", gB.id, "parts"))                 # as a project file written before this rule may hold it
P.changed()
two = wm.one_owner_problems(P)
ok(len(two) == 1 and "Two Masters in one network" in two[0] and "Master R" in two[0] and "Master" in two[0], f"the project knows ({two})")
state, text = W.block_light()
ok(state == "failed" and "Two Masters" in text, f"the light of the project is red and says it ({state}: {text})")
SAY.clear()
update()
ok(any("Two Masters in one network" in t for t in SAY), f"the Update Project line says it ({SAY[-2:]})")
P.links[:] = [k for k in P.links if not (k.a == a1.id and k.b == gB.id)]
P.changed()
ok(not wm.one_owner_problems(P) and "Two Masters" not in W.block_light()[1], "taking the wire away takes the warning away")
W.scene.remove_nodes([R1.id, r1.id, a1.id, nPlain.id])

# ---------------------------------------------------------------------------------------------------------------------------- a configuration the parts have and the assembly lacks is said
nQ = W.add_block("part", 300, 1100, title="Spare", data={"doc": part_json(10, {"Tiny": 3})})
nZ = W.add_block("assembly", 600, 1100, title="Spare asm", data={"asm": asm_with([("Spare", "part", nQ.data["doc"], nQ.id)])})
W.scene.make_link(nQ.id, "geometry", nZ.id, "parts")
mm = ps.missing_names(asm_of(nZ))
ok(mm == {"Tiny": ["Spare"]}, f"the assembly has not got Tiny, which its Spare has ({mm})")
notes = []


class _Tab:
    def note(self, t):
        notes.append(t)


ps.note_missing(_Tab(), nZ, asm_of(nZ))
ok(len(notes) == 1 and "Tiny" in notes[0] and "Spare" in notes[0] and "add a row" in notes[0], f"and it says so, loudly ({notes})")
W.scene.remove_nodes([nQ.id, nZ.id])

# ---------------------------------------------------------------------------------------------------------------------------- deleting a component drops its columns
a = am.Assembly()
pp = a.embed_part("Post", "part", part_json(10, {"Large": 30}))
pb = a.embed_part("Bolt", "part", part_json(8, {"M10": 12}))
c1 = a.add_component(pp, fixed=True)
c2 = a.add_component(pb)
a.add_mate("distance", [], value=5.0)
k1, k2 = c1["id"], c2["id"]
for key in (f"c:{k1}", f"c:{k2}", f"x:{k1}", f"x:{k2}"):
    a.cfg_add_col(key)
a.cfg_add("Big")
a.cfg["src"] = {"owner": "sheet", "block": "Sheets", "section": "AssemblyTable_X", "keys": [f"c:{k1}", f"c:{k2}", f"x:{k2}"], "ids": []}
sec_before = cl.make_section(a, "X", [f"c:{k1}", f"c:{k2}", f"x:{k2}"])           # the sheet's table, as it was when the Bolt was still there
a.remove_component(k2)
gone = [k for k in a.cfg["cols"] if k.endswith(f":{k2}")] + [k for row in a.cfg["cells"].values() for k in row if k.endswith(f":{k2}")] + [k for k in a.cfg["src"]["keys"] if k.endswith(f":{k2}")]
ok(not gone and f"c:{k1}" in a.cfg["cols"] and f"x:{k1}" in a.cfg["cols"], f"the Bolt left: its pick and its yes / no column left with it, the Post's stay ({a.cfg['cols']}, {gone})")
ok(a.cfg["src"]["keys"] == [f"c:{k1}"], f"and the sheet's list of columns does not name them ({a.cfg['src']['keys']})")
rep = cl.apply(a, sec_before)
gone_cols = {k: w for k, w in rep.skipped_cols}
ok(set(gone_cols) == {f"c:{k2}", f"x:{k2}"} and all("no such component or mate any more" in w and "take the column out of the sheet" in w for w in gone_cols.values()), f"a sheet that still has the Bolt's columns: they are skipped, with the reason ({gone_cols})")
ok(f"c:{k2}" not in a.cfg["cols"] and f"x:{k2}" not in a.cfg["cols"], "and they do not come back into the assembly")

shutil.rmtree(UD, True)
print()
print("FAILED" if FAILS else "ALL OK", len(FAILS))
for f in FAILS:
    print(" -", f)
sys.exit(1 if FAILS else 0)
