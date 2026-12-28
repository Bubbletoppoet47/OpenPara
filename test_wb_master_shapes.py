"""Analyze network knows the shapes of a network after a Master (CFG-20): a part into an assembly, several parts into an assembly, an assembly by itself (with or without a Sheets block), and says which
one it found.  The rows of an assembly are the Master's names in every shape (never the names of its parts); an assembly by itself keeps its linked parts' own configurations, picked in its columns;
the Network table calls an assembly with nothing before or after it "Assembly by itself".
python test_wb_master_shapes.py"""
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
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor", "truss", "controls", "circuits"]}')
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
    print("ok  " if cond else "FAIL", text)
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
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
T = tempfile.mkdtemp(prefix="opara_wbmaster_")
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


def doc_of(node):
    return pm.Document.from_json(json.dumps(node.data["doc"]))


def asm_of(node):
    return am.Assembly.from_json(json.dumps(node.data["asm"]))


def height_of(node, cfg):
    d = doc_of(node)
    d.cfg_apply(cfg)
    d.rebuild()
    bb = d.solid.bounding_box()
    return round(bb.max.Z - bb.min.Z, 3)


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



def sec_names(node_sheet):
    return read_wb(node_sheet, lambda wb: {k: [r["name"] for r in (pl.read_section(wb, k) or {"rows": []})["rows"]] for k in pl.find_sections(wb)})


def net_table(node_sheet):
    def f(wb):
        sh = wm._master_sheet(wb)
        out = []
        for r in range(3, 12):
            row = [pl._text(wb, sh, r, 4 + j) for j in range(3)]
            if any(row):
                out.append(row)
        return out
    return read_wb(node_sheet, f)


# ------------------------------------------------------------------------------------------------------------------------------------ S1: a part into an assembly
sA = W.add_block("sheets", 40, 60, title="Sheet A")
pA = W.add_block("part", 300, 60, title="PostA", data={"doc": part_json(10, {"Large": 30})})
aA = W.add_block("assembly", 560, 60, title="MachineA", data={"asm": asm_with([("PostA", "part", pA.data["doc"], pA.id)])})
W.scene.make_link(pA.id, "geometry", aA.id, "parts")
W.scene.make_link(sA.id, "document", pA.id, "table")
good, text = wm.read_chain(W, sA)
ok(good and "A part into an assembly: PostA feeds MachineA" in text and "start PostA, final MachineA" in text, f"a part into an assembly is said ({text})")
ok(wm.network_shape(W, sA, wm.chain_blocks(W, sA), wm.chain_roles(W, sA))[0] == "part-assembly", "(its shape)")
ok(net_table(sA) == [["PostA", "Start part", "MachineA"], ["MachineA", "Final assembly", "none"]], f"the Network table ({net_table(sA)})")
ok(sec_names(sA)["AssemblyTable_MachineA"] == ["Default", "Large"], f"the assembly's rows are the Master's names ({sec_names(sA)})")

# ------------------------------------------------------------------------------------------------------------------------------------ S2: several parts into an assembly
sB = W.add_block("sheets", 40, 360, title="Sheet B")
pB = W.add_block("part", 300, 360, title="PostB", data={"doc": part_json(10, {"Large": 30})})
bB = W.add_block("part", 300, 460, title="BoltB", data={"doc": part_json(8, {"M10": 12})})
aB = W.add_block("assembly", 560, 360, title="MachineB", data={"asm": asm_with([("PostB", "part", pB.data["doc"], pB.id), ("BoltB", "part", bB.data["doc"], bB.id)])})
for p in (pB, bB):
    W.scene.make_link(p.id, "geometry", aB.id, "parts")
    W.scene.make_link(sB.id, "document", p.id, "table")
good, text = wm.read_chain(W, sB)
ok(good and "Several parts into an assembly: PostB, BoltB feed MachineB" in text, f"several parts into an assembly is said ({text})")
ok(wm.network_shape(W, sB, wm.chain_blocks(W, sB), wm.chain_roles(W, sB))[0] == "parts-assembly", "(its shape)")
ok([r[1] for r in net_table(sB)] == ["Start part", "Start part", "Final assembly"], f"the Network table ({net_table(sB)})")
ok(sec_names(sB)["AssemblyTable_MachineB"] == ["Default", "Large", "M10"], f"the assembly has the names of the Master, those of both parts ({sec_names(sB)['AssemblyTable_MachineB']})")

# ------------------------------------------------------------------------------------------------------------------------------------ S3: an assembly by itself, the sheet wired only to it
sC = W.add_block("sheets", 40, 660, title="Sheet C")
pC = W.add_block("part", 300, 660, title="PostC", data={"doc": part_json(10, {"Large": 30})})
bC = W.add_block("part", 300, 760, title="BoltC", data={"doc": part_json(8, {"M10": 12})})
aC = W.add_block("assembly", 560, 660, title="MachineC", data={"asm": asm_with([("PostC", "part", pC.data["doc"], pC.id), ("BoltC", "part", bC.data["doc"], bC.id)])})
for p in (pC, bC):
    W.scene.make_link(p.id, "geometry", aC.id, "parts")
W.scene.make_link(sC.id, "document", aC.id, "table")
good, text = wm.read_chain(W, sC)
ok(good and "An assembly by itself: the rows of MachineC are the Master's names" in text and "PostC, BoltC are linked to it and keep their own configurations" in text, f"an assembly by itself is said ({text})")
ok(wm.network_shape(W, sC, wm.chain_blocks(W, sC), wm.chain_roles(W, sC))[0] == "assembly", "(its shape)")
ok(net_table(sC) == [["MachineC", "Assembly by itself", "none"]], f"the Network table calls it that ({net_table(sC)})")
ok(sec_names(sC) == {"AssemblyTable_MachineC": ["Default"]}, f"the Master and its tab have the assembly's own names, not those of its parts ({sec_names(sC)})")
done, failed = update()
ok(not failed and settled(), f"Update Project ({failed})")
ok(asm_of(aC).cfg["names"] == ["Default"], f"the assembly has Default only, none of the names of its parts ({asm_of(aC).cfg['names']})")
KC1, KC2 = f"c:{comp_id(aC, 'PostC')}", f"c:{comp_id(aC, 'BoltC')}"
ok(KC1 in asm_of(aC).cfg["cols"] and KC2 in asm_of(aC).cfg["cols"], "but a column for each part that has configurations, to pick them")
good, text = wm.add_name(W, sC, "Large")
ok(good, f"a name added in the Master ({text})")
done, failed = update()
ok(not failed and settled(), f"Update Project ({failed})")
cfgC = asm_of(aC).cfg
ok(cfgC["names"] == ["Default", "Large"], f"the assembly got its row, and only that ({cfgC['names']})")
ok(cfgC["cells"]["Large"][KC1] == "Large" and cfgC["cells"]["Large"][KC2] == "Default", f"the new row picks the part configuration of the same name where the part has it, and the part as it is otherwise ({cfgC['cells']['Large']})")
ok(doc_of(pC).cfg["names"] == ["Default", "Large"] and doc_of(bC).cfg["names"] == ["Default", "M10"], "the linked parts keep their own configurations (the Master does not reach them)")
read_again = wm.read_chain(W, sC)
ok(read_again[0] and asm_of(aC).cfg["names"] == ["Default", "Large"], "Analyze network again changes nothing")

# ------------------------------------------------------------------------------------------------------------------------------------ an assembly by itself without any Sheets block: it works as it always did
aD = W.add_block("assembly", 560, 960, title="MachineD", data={"asm": asm_with([("PostC", "part", pC.data["doc"], pC.id), ("BoltC", "part", bC.data["doc"], bC.id)])})
for p in (pC, bC):
    W.scene.make_link(p.id, "geometry", aD.id, "parts")
import wb_parts
wb_parts.AssemblyAdapter.follow_configs(aD.data["asm"])
cd = asm_of(aD).cfg
ok(cd["names"] == ["Default"] and any(k.startswith("c:") for k in cd["cols"]), f"with no sheet its table has Default and the columns that pick its parts ({cd['names']}, {cd['cols']})")
done, failed = update()
ok(not failed and settled() and asm_of(aD).cfg["names"] == ["Default"], f"Update Project keeps it that way ({failed})")

# ------------------------------------------------------------------------------------------------------------------------------------ nothing wired
sE = W.add_block("sheets", 40, 960, title="Sheet E")
good, text = wm.read_chain(W, sE)
ok(not good and "No Part or Assembly block is wired after 'Sheet E'" in text, f"a Sheets block with nothing wired says so ({text})")

print()
print("FAILS:", len(FAILS))
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
