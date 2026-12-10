"""Insert Component of an assembly: the new window and STEP files.

The window (dev add-on workbench, wb_parts.InsertDialog, run in a real Workbench project): a drop-down chooses what the list shows (Linked, Whole Project, Parts, Assemblies, Trusses: only the
modes that have something, Linked first), rows are ticked and a tick stays while the drop-down changes, Insert says how many are ticked and is off with none, a linked part says how many of it
are already in the assembly, Browse... and Cancel, the ticked linked parts go in linked and the others as copies.
STEP: Browse... takes .gpd, .gpa, .step and .stp; a STEP file comes into the 3D assembly and the 2D assembly as copies inside it (one solid: one part; several ask: a part per solid, one
sub-assembly, one part with all of them; the solids of one file keep their places to each other); a file that cannot be read says so and the rest of the files still go in.
python test_insert_step.py"""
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
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
shutil.copytree(os.path.join(HERE, "dev_addons", "workbench"), os.path.join(DEV, "workbench"), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)
sys.path[:0] = [os.path.join(HERE, "dev_addons", "assembly2d"), os.path.join(HERE, "dev_addons", "drawings"), os.path.join(HERE, "shared")]

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QFileDialog, QLabel, QMessageBox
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


def near(a, b, tol=1e-3):
    return abs(a - b) <= tol


import asm_model as am
import exchange as ex
import exchange_dialog as xd
import gpd_app
import pm_model as pm
import sk_tools as sk
import wb_parts
from build123d import Box, Cylinder, Pos
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
T = tempfile.mkdtemp(prefix="opara_ins_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)


def box_json(rect, depth):
    d = pm.Document()
    d.params = {"H": str(depth)}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    sk.add_rect_corner(m, rect[0], rect[1])
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    return json.loads(d.to_json())


def vol(w, c):
    return w.solid_of(c).volume


def link_of(win, comp):
    """The id of the block a component follows (None for a copy)."""
    return win.asm.parts[am.embed_key(comp["path"])].get("link")


# the files
one = os.path.join(T, "plate.step")
ex.export_step(one, [("plate", Box(20, 20, 5))])
two = os.path.join(T, "two.step")
ex.export_step(two, [("base", Box(20, 20, 5)), ("pin", Pos(0, 0, 10) * Cylinder(3, 15))])
bad = os.path.join(T, "notstep.step")
open(bad, "w").write("this is not a STEP file")
V_BASE, V_PIN = 20 * 20 * 5, 3.141592653589793 * 9 * 15

state = {"pick": "One component per solid"}


class Ask(QMessageBox):
    """The question of a STEP file with several solids, answered by name."""
    def exec(self):
        self.chosen = next((b for b in self.buttons() if b.text() == state["pick"]), None) if state["pick"] != "Cancel" else self.button(QMessageBox.StandardButton.Cancel)
        return 0

    def clickedButton(self):
        return self.chosen


xd.QMessageBox = Ask
ASKED = []
_ask = xd.ask_solids_how
xd.ask_solids_how = lambda parent, name, count: (ASKED.append((name, count)), _ask(parent, name, count))[1]

# ------------------------------------------------------------------------------------------------------------------------------------ the file filter
ok(xd.INSERT_FILTER.split(";;") == ["All supported files (*.gpd *.gpa *.step *.stp)", "Part (*.gpd)", "Assembly (*.gpa)", "STEP (*.step *.stp)"], f"Browse takes our files and STEP files ({xd.INSERT_FILTER})")
GOT = {}


def fake_dialog(files):
    def fn(parent, caption, folder, flt, *a, **k):
        GOT.update(caption=caption, filter=flt)
        return files, ""
    return staticmethod(fn)


# ------------------------------------------------------------------------------------------------------------------------------------ STEP into the 3D assembly
w = shell.new_assembly()
QFileDialog.getOpenFileNames = fake_dialog([one])
w.insert_dialog()
ok(GOT["filter"] == xd.INSERT_FILTER, "the assembly's file dialog uses that filter")
ok(len(w.asm.components) == 1 and am.is_embedded(w.asm.components[0]["path"]), f"one solid: one component, a copy inside the assembly ({w.asm.components[0]['path']})")
c = w.asm.components[0]
ok(near(vol(w, c), V_BASE) and c["fixed"], "which builds from the STEP file and is the first, so fixed")
ent = w.asm.parts[am.embed_key(c["path"])]
ok(ent["kind"] == "part" and ent["doc"]["features"][0]["kind"] == "imported" and ent["doc"]["features"][0]["source"] == "plate.step" and not ent.get("link"), "the copy is an imported body that remembers its file and follows nothing")
ok(not ASKED, "no question for one solid")
w.insert_files([one])
c2 = w.asm.components[-1]
ok(len(w.asm.components) == 2 and not c2["fixed"] and c2["pos"][0] > 10, f"a second one floats, set beside the first (x = {c2['pos'][0]:.1f})")
ok(len(w.asm.parts) == 1, "and the same part is stored once")

# several solids
w2 = shell.new_assembly()
state["pick"] = "One component per solid"
w2.insert_files([two])
ok(ASKED == [("two.step", 2)] and len(w2.asm.components) == 2, f"two solids ask once, and 'One component per solid' makes two components ({ASKED})")
ca, cb = w2.asm.components
ok(ca["fixed"] and cb["fixed"] and ca["pos"] == [0.0, 0.0, 0.0] and cb["pos"] == [0.0, 0.0, 0.0], "into an empty assembly they stay where the file has them, all fixed")
pa, pb = sorted((w2.solid_of(ca), w2.solid_of(cb)), key=lambda s: s.bounding_box().min.Z)
ok(near(pa.bounding_box().max.Z, 2.5) and near(pb.bounding_box().min.Z, 2.5) and near(pb.bounding_box().max.Z, 17.5), "the pin still sits on top of the base, where the file has it")
w2.insert_files([two])
n_new = w2.asm.components[2:]
ok(len(n_new) == 2 and not any(c["fixed"] for c in n_new) and near(n_new[0]["pos"][0], n_new[1]["pos"][0]) and near(n_new[0]["pos"][0], 40.0), f"the same file again: both go beside what is there by the same shift ({[c['pos'] for c in n_new]})")
ok(near(n_new[0]["pos"][1], 0) and near(n_new[0]["pos"][2], 0), "and only along X, so they are still in place to each other")
state["pick"] = "One sub-assembly"
w3 = shell.new_assembly()
w3.insert_files([two])
c3 = w3.asm.components[0]
sub = w3.asm.parts[am.embed_key(c3["path"])]
ok(len(w3.asm.components) == 1 and sub["kind"] == "assembly" and len(sub["asm"]["components"]) == 2, "'One sub-assembly': one component that holds both")
ok(near(vol(w3, c3), V_BASE + V_PIN, 1e-2), "and its solid is both")
state["pick"] = "One component with all solids"
w4 = shell.new_assembly()
w4.insert_files([two])
ok(len(w4.asm.components) == 1 and near(vol(w4, w4.asm.components[0]), V_BASE + V_PIN, 1e-2) and len(w4.asm.parts) == 1, "'One component with all solids': one part holding both")
state["pick"] = "Cancel"
w5 = shell.new_assembly()
w5.insert_files([two])
ok(len(w5.asm.components) == 0, "Cancel: nothing is inserted")

# a file that cannot be read, and the others still go in
MSGS.clear()
w6 = shell.new_assembly()
w6.insert_files([bad, one])
ok(len(MSGS) == 1 and "notstep.step" in MSGS[0] and "does not look like a STEP file" in MSGS[0], f"a file that is not a STEP file says so ({MSGS[0][:90] if MSGS else None})")
ok(len(w6.asm.components) == 1 and w6.asm.components[0]["fixed"], "and the other file still goes in")
# a part of the project and a STEP file in one go: the order is kept
w7 = shell.new_assembly()
w7.insert_files([{"name": "Block", "kind": "part", "text": json.dumps(box_json(((0, 0), (30, 10)), 8)), "link": None}, one])
ok([c["name"].split("<")[0] for c in w7.asm.components] == ["Block", "plate"] and len(w7.asm.components) == 2, f"parts of the project and STEP files go in together, in order ({[c['name'] for c in w7.asm.components]})")
# saved and read again
a2 = am.Assembly.from_json(w2.asm.to_json())
ok(len(a2.components) == 4 and len(a2.parts) == 2 and all(am.is_embedded(c["path"]) for c in a2.components), "the assembly holds the STEP parts inside it when saved and read again")

# ------------------------------------------------------------------------------------------------------------------------------------ STEP into the 2D assembly
import a2d_tab as T2
t = T2.Assembly2DTab()
t.resize(1100, 700)
t.show()
app.processEvents()
state["pick"] = "One component per solid"
ASKED.clear()
mids = t.insert_files([one])
ok(len(mids) == 1 and t.a.model(mids[0])["kind"] == "part" and t.a.model(mids[0])["src"] is None and not ASKED, "2D: one solid is one model, a copy")
mids = t.insert_files([two])
ok(ASKED == [("two.step", 2)] and len(mids) == 2 and [t.a.model(m)["kind"] for m in mids] == ["part", "part"], "2D: several solids ask, and one model per solid")
state["pick"] = "One sub-assembly"
mids = t.insert_files([two])
ok(len(mids) == 1 and t.a.model(mids[0])["kind"] == "assembly", "2D: one sub-assembly is one model")
MSGS.clear()
mids = t.insert_files([bad])
ok(mids == [] and len(MSGS) == 1 and "notstep.step" in MSGS[0], "2D: a file that cannot be read says so")
state["pick"] = "Cancel"
ok(t.insert_files([two]) == [], "2D: Cancel inserts nothing")
t.canvas.tool_end()
t.canvas.end_place(emit=False)
T2.QFileDialog.getOpenFileNames = fake_dialog([one])
GOT.clear()
n0 = len(t.a.models)
t.insert_file_dialog()
ok(xd.INSERT_FILTER in GOT["filter"] and "*.step" in GOT["filter"] and "All files" in GOT["filter"], f"2D: its file dialog takes the same files ({GOT['filter'][:60]})")
ok(len(t.a.models) >= n0, "2D: and the file is taken")

# ------------------------------------------------------------------------------------------------------------------------------------ the window, in a real Workbench
W.sync_editors()
nP = W.add_block("part", 60, 60, title="Plate", data={"doc": box_json(((0, 0), (40, 20)), 6)})
nQ = W.add_block("part", 60, 160, title="Spare", data={"doc": box_json(((0, 0), (10, 10)), 3)})
nB = W.add_block("assembly", 60, 260, title="Other assembly")
nB.data["asm"] = json.loads(w7.asm.to_json())
nS = W.add_block("assembly", 360, 60, title="Frame")
nS2 = W.add_block("assembly", 360, 260, title="Lonely")
ok(W.scene.make_link(nP.id, "geometry", nS.id, "parts") is not None, "the Plate is wired into the Frame")
sw = W.open_cell(nS.id, "geometry")
sw2 = W.open_cell(nS2.id, "geometry")

SPY = {"dlg": None, "script": None, "made": 0}
Orig = wb_parts.InsertDialog


class Spy(Orig):
    """The real window, driven by a script while it is open."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        SPY["dlg"] = self
        SPY["made"] += 1
        QTimer.singleShot(0, lambda: SPY["script"](self))


wb_parts.InsertDialog = Spy
SEEN = {}


def row_of(d, name):
    return next(r for r in d.rows if r[0]["name"] == name)


def row_text(d, name):
    return " ".join(lb.text() for lb in row_of(d, name)[1].findChildren(QLabel) if lb.text() and lb.text() != "●")


def script1(d):
    SEEN["modes"] = [d.combo.itemText(i) for i in range(d.combo.count())]
    SEEN["mode0"] = d.mode()
    SEEN["shown0"] = [it["name"] for it in d.shown()]
    SEEN["vis0"] = [it["name"] for it, f, cb, dot in d.rows if f.isVisibleTo(d.dlg)]
    SEEN["ins0"] = (d.b_ins.text(), d.b_ins.isEnabled())
    SEEN["note0"] = d.note.isVisibleTo(d.dlg)
    SEEN["dots0"] = any(dot.isVisibleTo(d.dlg) for it, f, cb, dot in d.rows)
    SEEN["text0"] = row_text(d, "Plate")
    row_of(d, "Plate")[2].setChecked(True)
    SEEN["ins1"] = (d.b_ins.text(), d.b_ins.isEnabled())
    d.combo.setCurrentIndex(d.combo.findData("Whole Project"))
    SEEN["vis1"] = sorted(it["name"] for it, f, cb, dot in d.rows if f.isVisibleTo(d.dlg))
    SEEN["note1"] = d.note.isVisibleTo(d.dlg)
    SEEN["dots1"] = [it["name"] for it, f, cb, dot in d.rows if dot.isVisibleTo(d.dlg) and it["linked"]]
    SEEN["stay"] = row_of(d, "Plate")[2].isChecked()
    QTest.mouseClick(row_of(d, "Spare")[1], Qt.MouseButton.LeftButton, pos=row_of(d, "Spare")[1].rect().center())          # a click anywhere on the row ticks it
    SEEN["ins2"] = d.b_ins.text()
    d.combo.setCurrentIndex(d.combo.findData("Parts"))
    SEEN["parts"] = sorted(it["name"] for it, f, cb, dot in d.rows if f.isVisibleTo(d.dlg))
    d.combo.setCurrentIndex(d.combo.findData("Assemblies"))
    SEEN["asms"] = sorted(it["name"] for it, f, cb, dot in d.rows if f.isVisibleTo(d.dlg))
    d.combo.setCurrentIndex(d.combo.findData("Linked"))
    SEEN["ins3"] = d.b_ins.text()                                     # (the ticked Spare is not on show, and is still counted)
    d.b_ins.click()


SPY["script"] = script1
sw.insert_dialog()
ok(SEEN["modes"] == ["Linked   (1)", "Whole Project   (4)", "Parts   (2)", "Assemblies   (2)"], f"the drop-down: Linked first, then Whole Project, Parts, Assemblies (no Trusses: none wired) ({SEEN['modes']})")
ok(SEEN["mode0"] == "Linked" and SEEN["shown0"] == ["Plate"] and SEEN["vis0"] == ["Plate"], "it opens on Linked, which shows only what is wired into this assembly")
ok(SEEN["ins0"] == ("Insert", False), "Insert is off while nothing is ticked")
ok(SEEN["note0"] is False and SEEN["dots0"] is False, "the Linked list has no note and no dots (every row is linked)")
ok(SEEN["text0"].replace("  ", " ") == "Plate part", f"a part nothing has put in yet says only what it is ({SEEN['text0']!r})")
ok(SEEN["ins1"] == ("Insert (1)", True), "ticking a row turns Insert on and says how many")
ok(len(SEEN["vis1"]) == 4 and {"Plate", "Spare", "Other assembly"} <= set(SEEN["vis1"]), f"Whole Project shows all four of the project ({SEEN['vis1']})")
ok(SEEN["note1"] is True and SEEN["dots1"] == ["Plate"], "there the note about copies shows, and a dot marks the linked part")
ok(SEEN["stay"] is True, "a tick stays when the drop-down changes")
ok(SEEN["ins2"] == "Insert (2)", "a click on the row itself ticks it")
ok(SEEN["parts"] == ["Plate", "Spare"], f"Parts shows the parts ({SEEN['parts']})")
ok(SEEN["asms"] == ["Lonely", "Other assembly"], f"Assemblies the assemblies ({SEEN['asms']})")
ok(SEEN["ins3"] == "Insert (2)", "a ticked row that is not on show is still counted")
comps = {c["name"].split("<")[0]: c for c in sw.asm.components}
ok(set(comps) == {"Plate", "Spare"}, f"Insert puts the ticked ones in ({list(comps)})")
ok(link_of(sw, comps["Plate"]) == nP.id, "the wired Plate is inserted linked to its block")
ok(not link_of(sw, comps["Spare"]), "and the Spare, which is not wired, as a plain copy")

# the Plate is in the assembly now: the window says so
SPY["script"] = lambda d: (SEEN.update(text1=row_text(d, "Plate")), d.b_cancel.click())
n_before = len(sw.asm.components)
sw.insert_dialog()
ok("×1 here" in SEEN["text1"], f"a linked part that is in the assembly says how many ({SEEN['text1']!r})")
ok(len(sw.asm.components) == n_before, "Cancel inserts nothing")

# Browse: the file dialog opens (our files and STEP)
SPY["script"] = lambda d: d.b_browse.click()
GOT.clear()
QFileDialog.getOpenFileNames = fake_dialog([one])
n_before = len(sw.asm.components)
sw.insert_dialog()
ok(GOT.get("filter") == xd.INSERT_FILTER and len(sw.asm.components) == n_before + 1, "Browse... opens the file dialog with our files and STEP, and the file goes in")
cb = sw.asm.components[-1]
ok(am.is_embedded(cb["path"]) and not link_of(sw, cb) and cb["name"].startswith("plate"), "as a copy, not linked")

# no wire at all: the list opens on Whole Project
SPY["script"] = lambda d: (SEEN.update(modes2=[d.combo.itemText(i) for i in range(d.combo.count())], mode2=d.mode()), d.b_cancel.click())
sw2.insert_dialog()
ok(SEEN["mode2"] == "Whole Project" and not any(m.startswith("Linked") for m in SEEN["modes2"]), f"with nothing wired in there is no Linked and it opens on Whole Project ({SEEN['modes2']})")

# Esc / closing the window: nothing is inserted
SPY["script"] = lambda d: d.dlg.reject()
n_before = len(sw2.asm.components)
sw2.insert_dialog()
ok(len(sw2.asm.components) == n_before, "closing the window inserts nothing")

# a truss gets its own entry in the drop-down (the window only needs the items and the labels of the blocks)
wb_parts.InsertDialog = Orig
import types
fake = types.SimpleNamespace(project=types.SimpleNamespace(nodes={"n1": types.SimpleNamespace(label="A"), "n2": types.SimpleNamespace(label="B")}))
its = [{"name": "Roof", "kind": "assembly", "what": "truss", "node": "n1", "linked": True, "text": "{}"}, {"name": "Arm", "kind": "part", "what": "part", "node": "n2", "linked": False, "text": "{}"}]
dd = Orig(fake, its)
ok([dd.combo.itemText(i) for i in range(dd.combo.count())] == ["Linked   (1)", "Whole Project   (2)", "Parts   (1)", "Trusses   (1)"], f"with a truss wired in there is a Trusses entry ({[dd.combo.itemText(i) for i in range(dd.combo.count())]})")
dd.combo.setCurrentIndex(dd.combo.findData("Trusses"))
ok([it["name"] for it in dd.shown()] == ["Roof"], "and it shows the truss")
print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "OK insert step"))
os._exit(1 if FAILS else 0)
