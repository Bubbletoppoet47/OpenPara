"""Copy and paste of blocks in the Workbench (wb_clip.py, wb_canvas.py, wb_tab.py): Ctrl+C / Ctrl+V and Copy / Paste in the menus take one block or several and put independent copies, with no
wires, on the schematic of the open project or of another Workbench tab; what is open in an editor is copied as it is now; a block that followed or published a file becomes a plain copy; the
Master of a Sheets block is not copied.
python test_wb_clip.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(290, exit=True)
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
shutil.copytree(os.path.join(HERE, "dev_addons", "workbench"), os.path.join(DEV, "workbench"), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox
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


import gpd_app
import pm_model as pm
import sk_tools as sk
import truss_core as tc
import wb_canvas as cv
import wb_clip as clip
import wb_project as wp
import PyQt6.QtWidgets as qw
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
T = tempfile.mkdtemp(prefix="opara_wbclip_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)


def build_doc(span=3000):
    """A part with one sketch of three lines (a triangle) and a Span parameter."""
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
    return d


def doc_json(d):
    return json.loads(d.to_json())


def new_tab():
    return shell.new_addon_tab("workbench", None)


def press(tab, key, mod=Qt.KeyboardModifier.ControlModifier):
    tab.view.setFocus()
    QTest.keyClick(tab.view, key, mod)


def select(tab, *nodes):
    tab.scene.clearSelection()
    for n in nodes:
        tab.scene.items_by_id[n.id].setSelected(True)


def new_nodes(tab, before):
    return [n for n in tab.project.nodes.values() if n.id not in before]


def overlaps(tab, ids):
    """True when two of the blocks stand on each other."""
    r = [tab.scene.items_by_id[i].sceneBoundingRect() for i in ids]
    return any(r[i].intersects(r[j]) for i in range(len(r)) for j in range(i + 1, len(r)))


# ------------------------------------------------------------------------------------------------------------------------------------ nothing to copy, nothing to paste
clip.clear()
press(W, Qt.Key.Key_V)
ok(not P.nodes and "nothing to paste" in W.line.text().lower(), f"Ctrl+V with an empty clipboard says so and adds nothing ({W.line.text()[:60]})")
nP = W.add_block("part", 60, 60, title="Frame", data={"doc": doc_json(build_doc())})
W.scene.clearSelection()
press(W, Qt.Key.Key_C)
ok(clip.count() == 0 and "nothing is selected" in W.line.text().lower(), "Ctrl+C with nothing selected says so and copies nothing")

# ------------------------------------------------------------------------------------------------------------------------------------ one block: Ctrl+C, Ctrl+V
nP.notes = "checked on site"
select(W, nP)
press(W, Qt.Key.Key_C)
ok(clip.count() == 1 and "Copied" in W.line.text(), f"Ctrl+C copies the selected block ({W.line.text()[:50]})")
before = set(P.nodes)
nlinks = len(P.links)
clip.pointer_scene = lambda tab: None                          # (the pointer is not over a window that can be measured here: the blocks go where they were)
press(W, Qt.Key.Key_V)
made = new_nodes(W, before)
ok(len(made) == 1, f"Ctrl+V adds one block ({[n.title for n in made]})")
c1 = made[0]
ok(c1.kind == "part" and c1.title == "Frame copy" and c1.id != nP.id and c1.label != nP.label, f"a part named 'Frame copy' with an id and a letter of its own ({c1.id}, {c1.label}, {c1.title})")
ok(c1.data["doc"] == nP.data["doc"] and c1.data["doc"] is not nP.data["doc"], "it holds the same part, as a copy and not the same object")
ok(c1.notes == "checked on site", "and its notes")
ok(len(P.links) == nlinks and not P.incoming_all(c1.id, "geometry") and not P.outgoing(c1.id), "it has no wires")
ok(not overlaps(W, [nP.id, c1.id]), f"it does not stand on the original ({nP.pos} / {c1.pos})")
ok(W.scene.selected_ids() == [c1.id], "the pasted block is the selected one")
ok(P.status(c1.id, "geometry") == P.status(nP.id, "geometry"), f"a part with its content is as ready as the original ({P.status(c1.id, 'geometry')})")
ok("no wires" in W.line.text(), "the status line says it has no wires")

# the copy is independent
c1.data["doc"]["params"]["Span"] = "1234"
ok(nP.data["doc"]["params"]["Span"] == "3000", "changing the copy leaves the original alone")
nP.data["doc"]["params"]["Span"] = "3300"
ok(clip._CLIP["blocks"][0]["data"]["doc"]["params"]["Span"] == "3000", "changing the original after the copy leaves the clipboard alone")
nP.data["doc"]["params"]["Span"] = "3000"

# a second paste: the name counts on, and again no block stands on another
press(W, Qt.Key.Key_V)
c2 = new_nodes(W, before | {c1.id})[0]
ok(c2.title == "Frame copy 2" and not overlaps(W, [nP.id, c1.id, c2.id]), f"a second paste is 'Frame copy 2' and finds its own place ({c2.title})")
# a copy of a copy
select(W, c2)
press(W, Qt.Key.Key_C)
press(W, Qt.Key.Key_V)
c3 = new_nodes(W, before | {c1.id, c2.id})[0]
ok(c3.title == "Frame copy 3", f"a copy of 'Frame copy 2' is 'Frame copy 3', not 'Frame copy 2 copy' ({c3.title})")
W.scene.remove_nodes([c1.id, c2.id, c3.id])

# ------------------------------------------------------------------------------------------------------------------------------------ the pointer decides where it goes
nP2 = W.add_block("part", 60, 300, title="Bracket", data={"doc": doc_json(build_doc(2000))})
select(W, nP2)
press(W, Qt.Key.Key_C)
clip.pointer_scene = lambda tab: QPointF(1000, 700)
b4 = set(P.nodes)
press(W, Qt.Key.Key_V)
c4 = new_nodes(W, b4)[0]
ok(abs(c4.pos[0] - 1000) <= cv.GRID and abs(c4.pos[1] - 700) <= cv.GRID, f"with the pointer over the schematic the copy goes under it ({c4.pos})")
clip.pointer_scene = lambda tab: None
W.scene.remove_nodes([c4.id])

# ------------------------------------------------------------------------------------------------------------------------------------ several blocks: relative places, no wires, the wires of the originals stay
nA = W.add_block("assembly", 400, 60, title="Hall")
k = W.scene.make_link(nP.id, "geometry", nA.id, "parts")
ok(k is not None, "(two blocks wired: the part into the assembly's Parts cell)")
select(W, nA, nP)                                              # (picked in the opposite order to the one they were made in)
press(W, Qt.Key.Key_C)
ok(clip.count() == 2, "two selected blocks are copied")
b5 = set(P.nodes)
nl = len(P.links)
clip.pointer_scene = lambda tab: QPointF(60, 700)
press(W, Qt.Key.Key_V)
clip.pointer_scene = lambda tab: None
ms = new_nodes(W, b5)
ok(len(ms) == 2 and {n.kind for n in ms} == {"part", "assembly"}, f"both are pasted ({[n.title for n in ms]})")
ok(len(P.links) == nl and k.key() in {x.key() for x in P.links}, "no wire is made, and the wire of the originals is still there")
pa, aa = (next(n for n in ms if n.kind == "part"), next(n for n in ms if n.kind == "assembly"))
ok(abs((aa.pos[0] - pa.pos[0]) - (nA.pos[0] - nP.pos[0])) <= 2 * cv.GRID, f"they keep their places to each other ({aa.pos[0] - pa.pos[0]} against {nA.pos[0] - nP.pos[0]})")
ok(set(W.scene.selected_ids()) == {n.id for n in ms}, "both pasted blocks are selected")
ok(pa.title == "Frame copy" and aa.title == "Hall copy", f"the names say they are copies ({pa.title}, {aa.title})")
order = list(P.nodes)
ok(order.index(pa.id) < order.index(aa.id), f"they are pasted in the order of the originals, so the letters follow it ({pa.label}, {aa.label})")
W.scene.remove_nodes([n.id for n in ms])

# ------------------------------------------------------------------------------------------------------------------------------------ copy takes what an open editor holds now
pe = W.open_cell(nP.id, "geometry")
pe.doc.params["Span"] = "4100"
pe.update_all()
ok(nP.data["doc"]["params"]["Span"] == "3000", "(the block still holds the last read of its editor: Span 3000)")
select(W, nP)
press(W, Qt.Key.Key_C)
ok(nP.data["doc"]["params"]["Span"] == "4100", "copying reads the open editor back first")
b6 = set(P.nodes)
press(W, Qt.Key.Key_V)
c6 = new_nodes(W, b6)[0]
ok(c6.data["doc"]["params"]["Span"] == "4100", f"the copy has the edit that was not saved yet ({c6.data['doc']['params']['Span']})")
pe2 = W.open_cell(c6.id, "geometry")
ok(pe2 is not None and pe2 is not pe and pe2.doc.params.get("Span") == "4100", "the copy opens in an editor of its own with that content")
pe2.doc.params["Span"] = "999"
pe2.update_all()
W.sync_editors()
ok(c6.data["doc"]["params"]["Span"] == "999" and nP.data["doc"]["params"]["Span"] == "4100", "editing the copy does not change the original")
W.scene.remove_nodes([c6.id])

# ------------------------------------------------------------------------------------------------------------------------------------ a truss with an editor open
nT = W.add_block("truss", 700, 60, title="Roof truss")
tw = W.open_cell(nT.id, "document")
tw.new_profile()
n_prof = len(tw.p["profiles"])
select(W, nT)
press(W, Qt.Key.Key_C)
b7 = set(P.nodes)
press(W, Qt.Key.Key_V)
c7 = new_nodes(W, b7)[0]
tf = os.path.join(T, "peek.truss")
wp.unpack_folder(c7.data["files"], tf)
ok(len(tc.load(tf)["profiles"]) == n_prof and n_prof >= 1, f"a truss block is copied with the profile that was just made in its open window ({n_prof})")
tw2 = W.open_cell(c7.id, "document")
ok(tw2 is not None and tw2 is not tw and len(tw2.p["profiles"]) == n_prof, "and the copy opens its own Truss Generator window with it")
W.scene.remove_nodes([c7.id])

# ------------------------------------------------------------------------------------------------------------------------------------ the menus
clip.clear()
m = W.build_menu({"on": "empty", "node": None, "cell": None, "link": None, "scene": QPointF(900, 500), "global": None})
paste = next((a for a in m.actions() if a.text().startswith("Paste")), None)
ok(paste is not None and not paste.isEnabled(), "the menu of the empty workspace has Paste, greyed while nothing is copied")
m = W.build_menu({"on": "node", "node": nP.id, "cell": None, "link": None, "scene": QPointF(0, 0), "global": None})
cp = next((a for a in m.actions() if a.text().startswith("Copy")), None)
ok(cp is not None, "the menu of a block has Copy")
select(W, nP)
b8 = set(P.nodes)
cp.trigger()
ok(clip.count() == 1, "Copy in the menu copies the block")
m = W.build_menu({"on": "empty", "node": None, "cell": None, "link": None, "scene": QPointF(900, 500), "global": None})
paste = next(a for a in m.actions() if a.text().startswith("Paste"))
ok(paste.isEnabled(), "and Paste is on now")
paste.trigger()
c8 = new_nodes(W, b8)[0]
ok(abs(c8.pos[0] - 900) <= cv.GRID and abs(c8.pos[1] - 500) <= cv.GRID, f"Paste in the menu puts the copy where the menu was opened ({c8.pos})")
select(W, nP, nA)
m = W.build_menu({"on": "node", "node": nP.id, "cell": None, "link": None, "scene": QPointF(0, 0), "global": None})
ok(any(a.text() == "Copy 2 systems" for a in m.actions()), "with two blocks selected the menu says Copy 2 systems")
W.scene.remove_nodes([c8.id])

# ------------------------------------------------------------------------------------------------------------------------------------ what is not copied: a file link, a published file, the Master
nL = W.add_block("part", 60, 560, title="Plate", data={"doc": doc_json(build_doc()), "src": {"file": {"abs": "/x/Plate.gpd", "rel": "Plate.gpd"}, "fp": "abc", "origin": {"title": "Plate"}},
                                                   "pub": {"file": {"abs": "/x/Out.gpd", "rel": "Out.gpd"}, "fp": "def"}})
nS = W.add_block("sheets", 400, 560, title="Names")
nS.data["master"] = {"blocks": {"n99": {"name": "x"}}, "drop": {"n99": ["Wide"]}}
select(W, nL, nS)
press(W, Qt.Key.Key_C)
b9 = set(P.nodes)
press(W, Qt.Key.Key_V)
ms = new_nodes(W, b9)
cl = next(n for n in ms if n.kind == "part")
cs = next(n for n in ms if n.kind == "sheets")
ok("src" not in cl.data and "pub" not in cl.data and cl.data["doc"] == nL.data["doc"], "a block that followed a file and published one becomes a plain copy that holds the same part")
ok("src" in nL.data and "pub" in nL.data, "and the original is still linked and published")
ok("master" not in cs.data and "master" in nS.data, "the copy of a Sheets block has no Master; the original keeps its own")
ok("follow" in W.line.text() and "Master" in W.line.text(), f"the status line says what was left behind ({W.line.text()[-150:]})")
W.sync_editors()
ok("master" not in cs.data, "and reading the blocks back does not give it one")
W.scene.remove_nodes([n.id for n in ms])

# ------------------------------------------------------------------------------------------------------------------------------------ into another project (the clipboard is the program's)
select(W, nP, nT)
press(W, Qt.Key.Key_C)
B = new_tab()
PB = B.project
ok(not PB.nodes, "(a second Workbench project, empty)")
clip.pointer_scene = lambda tab: None
press(B, Qt.Key.Key_V)
mb = list(PB.nodes.values())
ok(len(mb) == 2 and {n.kind for n in mb} == {"part", "truss"}, f"Ctrl+V in another project pastes both ({[n.title for n in mb]})")
ok({n.title for n in mb} == {"Frame", "Roof truss"} and not PB.links, "with their own names (nothing there to clash with) and no wires")
pb = next(n for n in mb if n.kind == "part")
ok(pb.data["doc"] == nP.data["doc"] and pb.data["doc"] is not nP.data["doc"], "the part is a copy of the one in the first project")
ok(B.open_cell(pb.id, "geometry") is not None and B.open_cell(next(n for n in mb if n.kind == "truss").id, "document") is not None, "both open in the second project")
B.scene.remove_nodes([n.id for n in mb])

# ------------------------------------------------------------------------------------------------------------------------------------ saved and read again
select(W, nP, nT)
press(W, Qt.Key.Key_C)
b10 = set(P.nodes)
press(W, Qt.Key.Key_V)
ms = new_nodes(W, b10)
path = os.path.join(T, "clip.opara")
qw.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (path, ""))
ok(W.save(True), "the project with the pasted blocks is saved")
back = wp.Project.read(path)
ok({n.id for n in ms} <= set(back.nodes) and all(back.nodes[n.id].title == n.title for n in ms), "the pasted blocks are in the file with their names")
bp = back.nodes[next(n for n in ms if n.kind == "part").id]
ok(bp.data["doc"]["params"]["Span"] == nP.data["doc"]["params"]["Span"], "and with what they hold")
ok(not [x for x in back.links if x.a in {n.id for n in ms} or x.b in {n.id for n in ms}], "and still without wires")

# ------------------------------------------------------------------------------------------------------------------------------------ every kind of block
bad = []
for kind in list(wp.KINDS):
    n0 = W.add_block(kind, 60, 900)
    if n0 is None:
        bad.append(f"{kind}: not added")
        continue
    select(W, n0)
    press(W, Qt.Key.Key_C)
    bk = set(P.nodes)
    press(W, Qt.Key.Key_V)
    mk = new_nodes(W, bk)
    if len(mk) != 1 or mk[0].kind != kind or mk[0].title == "" or P.incoming_all(mk[0].id, n0.spec.cells[0].key) or overlaps(W, [n0.id, mk[0].id]):
        bad.append(f"{kind}: {[n.title for n in mk]}")
    W.scene.remove_nodes([n.id for n in mk] + [n0.id])
ok(not bad, f"a new block of every kind ({len(wp.KINDS)}) copies and pastes as a block of its kind with no wires {bad}")

print("\nFAILED: %d" % len(FAILS) if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
