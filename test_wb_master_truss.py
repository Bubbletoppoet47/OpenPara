"""The MASTER with a Truss Generator in the chain (CFG-12): Study -> Frame sketch (a part) -> Roof truss -> Frame (an assembly) -> Machine.  The truss follows the part, so a name sent to the Master is a configuration of the truss, of the assembly that has the truss and of the one after it.  The first test (test_wb_master.py) has the rest, in the real program window: a Sheets block at the head of a chain holds a sheet called "Master" of configuration NAMES only; "Read the chain" makes
a tab of its own (the part table of a Part, the assembly table of an Assembly) for every Part and Assembly block downstream of it, wires the block's Sheets table cell and chooses the section,
and every name of the Master is a row in every tab; the part configuration cells of an assembly's tab name the same-named configuration of the parts that follow the Master; a name typed in the
Master (or added by "Add configuration name") reaches every tab and every block at the next Update Project, a renamed name is renamed everywhere, a block that is renamed keeps its tab; a block that
takes its table from another sheet keeps it unless it is told to take over; what is typed in a tab is never overwritten.
python test_wb_master_truss.py"""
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
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
for n in ("workbench", "sheets", "documents"):
    shutil.copytree(os.path.join(HERE, "dev_addons", n), os.path.join(DEV, n), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

from PyQt6.QtWidgets import QApplication, QDialog, QMenu, QMessageBox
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
import gpd_app
import pm_model as pm
import sh_partlink as pl
import sk_tools as sk
import wb_master as wm
import wb_nodes
import wb_partsheet as ps
import wb_project as wp
import wb_tools
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
T = tempfile.mkdtemp(prefix="opara_wbmt_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)
QDialog.exec = lambda self: 0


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
    return json.loads(d.to_json())


def asm_with(parts):
    """An assembly whose components are [(name, kind, object, link id or None)]; -> its JSON."""
    a = am.Assembly()
    for nm, kind, obj, link in parts:
        path = a.embed_part(nm, kind, obj, link=link)
        a.add_component(path, name=nm)
    return json.loads(a.to_json())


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


def names_of(node):
    return read_wb(node, lambda wb: [(m["name"], m["sent"]) for m in wm.read_names(wb) or []])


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


def type_name(node, name):
    """Types a name under the last one in the Master, as a person does."""
    def f(wb):
        sh = wm._master_sheet(wb)
        mr, _mc = wb.extent(sh)
        wb.set_input(sh, mr + 1, 1, name)
    edit_sheet(node, f)


def update(only=None):
    return W.update_project(only=only) if only else W.update_project()


def settled():
    """Every cell of every block of the chain is up to date: one Update Project is enough (a table that adds configurations to a block makes the Parts cell of the next one stale)."""
    return all(P.status(n.id, c.key) == wp.OK for n in P.nodes.values() for c in n.spec.cells)


# ---------------------------------------------------------------------------------------------------------------------------- the chain with a truss
nL = W.add_block("sheets", 40, 60, title="Study")
nA = W.add_block("part", 300, 60, title="Frame sketch", data={"doc": build_doc()})
nT = W.add_block("truss", 560, 60, title="Roof truss")
ok(W.scene.make_link(nL.id, "document", nA.id, "table") is not None and W.scene.make_link(nA.id, "geometry", nT.id, "sketch") is not None, "Study -> the part -> the Truss Generator")
done, failed = W.refresh_project()
ok(not failed, f"the truss takes the sketch ({failed})")
tw = W.open_cell(nT.id, "document")
tw.new_profile()
for lid in list(tw.lines()):
    tw.line_picked(lid)
ok(W.sync_editors() == [nT.id], "the truss has members with a profile")
shell.close_tab(shell.tabs.indexOf(tw))
tasm = wb_tools.truss_assembly(W, nT)
ok(tasm is not None and tasm["cfg"]["names"] == ["Default", "Wide"], "and gives an assembly with the configurations of the sketch")
nC = W.add_block("assembly", 820, 60, title="Frame", data={"asm": asm_with([("Roof truss", "assembly", tasm, nT.id)])})
ok(W.scene.make_link(nT.id, "document", nC.id, "parts") is not None, "the truss goes into the assembly")
import wb_parts
wb_parts.AssemblyAdapter.follow_configs(nC.data["asm"])               # as when the truss was inserted in the assembly's window: its table gets the column that picks the truss's configuration
# CFG-20 (28 Dec 2026, changed on purpose): this used to expect a row for each configuration of the truss.  The rows of an assembly are its own; the names come from the Master below.
ok(nC.data["asm"]["cfg"]["names"] == ["Default"] and any(k.startswith("c:") for k in nC.data["asm"]["cfg"]["cols"]), f"(the assembly has one row, its own, and the column that picks its truss's configuration ({nC.data['asm']['cfg']['names']}, {nC.data['asm']['cfg']['cols']}))")
nK = W.add_block("assembly", 1080, 60, title="Machine", data={"asm": asm_with([("Frame", "assembly", nC.data["asm"], nC.id)])})
wb_parts.AssemblyAdapter.follow_configs(nK.data["asm"])
ok(W.scene.make_link(nC.id, "geometry", nK.id, "parts") is not None, "and the assembly into the next one")
ok([n.title for n in wm.chain_blocks(W, nL)] == ["Frame sketch", "Frame", "Machine"], f"the blocks that take a table, the truss between them without one ({[n.title for n in wm.chain_blocks(W, nL)]})")

good, text = wm.read_chain(W, nL)
ok(good and "tabs made for Frame sketch, Frame, Machine" in text and "start Frame sketch, middle Frame, final Machine" in text, f"read the chain: the start and every assembly get a tab: {text}")
ok(read_wb(nL, lambda wb: wb.sheet_names()) == ["Master", "Frame sketch", "Frame", "Machine"], "the truss has no tab (the names pass straight through it), the assemblies around it have one each")
KT, KF = f"c:{comp_id(nC, 'Roof')}", f"c:{comp_id(nK, 'Frame')}"
ma = rows_of(nL, "AssemblyTable_Machine")
ok(names_of(nL) == [("Default", "Default"), ("Wide", "Wide")] and ma["Wide"][KF] == "Wide" and ma["Default"][KF] == "Default", f"the end picks the configuration of the same name of the assembly in the middle ({ma})")
done, failed = update()
ok(not failed and settled(), f"Update Project ({failed})")
ok(asm_of(nC).cfg["names"] == ["Default", "Wide"] and asm_of(nC).cfg["cells"]["Wide"][KT] == "Wide", f"the truss component picks the truss's configuration of the same name ({asm_of(nC).cfg['cells']})")
noid = read_wb(nL, lambda wb: [(dn, r["name"]) for dn in ("PartTable_Frame_sketch", "AssemblyTable_Machine") for r in (pl.read_section(wb, dn) or {"rows": []})["rows"] if not r.get("id")])
ok(not noid, f"every row has its configuration's id ({noid})")

# a name sent at the head: the part, the truss, the assembly with the truss and the next one all get it
good, text = wm.add_name(W, nL, "Narrow")
ok(good and rows_of(nL, "AssemblyTable_Machine")["Narrow"][KF] == "Narrow" and "Narrow" in rows_of(nL, "PartTable_Frame_sketch") and rows_of(nL, "AssemblyTable_Frame")["Narrow"][KT] == "Narrow", f"a row Narrow in each tab, the assemblies picking the same name: {text}")
put(nL, "PartTable_Frame_sketch", "Narrow", "g:Span", "2000")
W.notes = []
done, failed = update()
ok(not failed and settled(), f"Update Project ({failed}, {[P.status(n.id, 'table') for n in (nA, nK)]})")
d = doc_of(nA)
ok(d.cfg["names"] == ["Default", "Wide", "Narrow"], f"the part has Narrow ({d.cfg['names']})")
ok(wb_tools.truss_assembly(W, nT)["cfg"]["names"] == ["Default", "Wide", "Narrow"], "the truss has built it too")
a = asm_of(nC)
ok(a.cfg["names"] == ["Default", "Wide", "Narrow"] and a.cfg["cells"]["Narrow"][KT] == "Narrow", f"Frame has Narrow and its truss is the truss's Narrow ({a.cfg['cells']})")
a = asm_of(nK)
ok(a.cfg["names"] == ["Default", "Wide", "Narrow"] and a.cfg["cells"]["Narrow"][KF] == "Narrow", "Machine has Narrow and picks Frame's Narrow")
ok(not any("refused" in t.lower() for t in W.notes), f"nothing was refused ({W.notes[:2]})")

shutil.rmtree(UD, True)
print()
print("FAILED" if FAILS else "ALL OK", len(FAILS))
for f in FAILS:
    print(" -", f)
sys.exit(1 if FAILS else 0)
