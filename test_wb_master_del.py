"""A name the Master does not have any more (CFG-19), in the real program window.  The Master decides the names: when the tabs of the blocks hold a name the Master has not (the person deleted it in
the Master), the person is asked ONCE what to do: Remove (the row leaves every tab and each block drops that configuration, only those names) or Restore master (the names go
back into the Master).  "Default" is only the name every block starts with (CFG-20, 28 Dec 2026): typed over in the Master it is renamed in every tab and block, deleted it is asked about like
any other name, and the Master always keeps at least one name.  Nobody to ask (a test, a script): nothing is changed and a note names the names.  Analyze network never brings a removed name back, and reads the names of a block into the
Master only the first time it reads that block.  The tabs' lock tips say who drives what (names: the Master, values: the tab).  The Sheets window has the Master group (Analyze network, Add name).
python test_wb_master_del.py"""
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

from PyQt6.QtGui import QGuiApplication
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
import config_panels as cp
import gpd_app
import pm_model as pm
import sh_partlink as pl
import sh_tab
import sk_tools as sk
import wb_master as wm
import wb_partsheet as ps
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
QDialog.exec = lambda self: 0
NOTES = []
W.note = lambda text: NOTES.append(text)
ASKED = []
REAL_ASK = wm.ask_gone                                            # (the box itself, tested at the end; the other tests put a person's answer in its place)


def answer(v):
    """What the person answers when asked about the names the Master has not (None = nobody to ask)."""
    wm.ask_gone = lambda tab, node, gone: (ASKED.append([n for n, _b in gone]), v)[1]


def part_json(depth, cfgs):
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


def comp_id(node, start):
    return next(c["id"] for c in asm_of(node).components if c["name"].startswith(start))


def cfgs_of(node):
    return list(node.data["asm"]["cfg"]["names"]) if node.kind == "assembly" else list(node.data["doc"]["cfg"]["names"])


class Net:
    """Master (a Sheets block) -> Post, Bolt (parts) -> Gate A, Gate B (assemblies) -> Yard (takes Gate A): the network of the CFG-18 tests, with the names Large, M10 and Tall in the Master."""

    def __init__(self):
        self.M = W.add_block("sheets", 40, 200, title="Master")
        self.nP = W.add_block("part", 330, 60, title="Post", data={"doc": part_json(10, {"Large": 30})})
        self.nB = W.add_block("part", 330, 360, title="Bolt", data={"doc": part_json(8, {"M10": 12})})
        self.gA = W.add_block("assembly", 640, 60, title="Gate A", data={"asm": asm_with([("Post", "part", self.nP.data["doc"], self.nP.id)])})
        self.gB = W.add_block("assembly", 640, 360, title="Gate B", data={"asm": asm_with([("Post", "part", self.nP.data["doc"], self.nP.id), ("Bolt", "part", self.nB.data["doc"], self.nB.id)])})
        for a, b in ((self.nP, self.gA), (self.nP, self.gB), (self.nB, self.gB)):
            W.scene.make_link(a.id, "geometry", b.id, "parts")
        W.scene.make_link(self.M.id, "document", self.nP.id, "table")
        W.scene.make_link(self.M.id, "document", self.nB.id, "table")
        answer(None)
        wm.read_chain(W, self.M, ask=lambda X, s: True)
        wm.add_name(W, self.M, "Tall")
        self.yard = W.add_block("assembly", 950, 60, title="Yard", data={"asm": asm_with([("Gate A", "assembly", self.gA.data["asm"], self.gA.id)])})
        W.scene.make_link(self.gA.id, "geometry", self.yard.id, "parts")
        wm.read_chain(W, self.M, ask=lambda X, s: True)
        W.update_project()
        self.blocks = [self.nP, self.nB, self.gA, self.gB, self.yard]

    def master(self):
        with ps._book(W, self.M, make=True) as bk:
            return [(m["row"], m["name"]) for m in wm.read_names(bk.wb)]

    def tab(self, node):
        ent = self.M.data["master"]["blocks"][node.id]
        with ps._book(W, self.M, make=True) as bk:
            return [r["name"] for r in pl.read_section(bk.wb, ent["defined"])["rows"]]

    def clear(self, *names):
        """The person deletes these names in the Master (every name when none is given)."""
        with ps._book(W, self.M, make=True) as bk:
            sh = wm._master_sheet(bk.wb)
            for r, n in [(m["row"], m["name"]) for m in wm.read_names(bk.wb) if not names or m["name"] in names]:
                bk.wb.set_input(sh, r, 1, "")
                bk.wb.set_input(sh, r, 2, "")
            ps._store(W, self.M, bk)

    def put(self, node, row, key, value):
        ent = self.M.data["master"]["blocks"][node.id]
        with ps._book(W, self.M, make=True) as bk:
            wb = bk.wb
            b = pl.find_sections(wb)[ent["defined"]]
            head, first = pl._layout(wb, b)
            col = pl._col_of(wb, b, head, key)
            r = next(r for r in range(first, b.r2 + 1) if pl._text(wb, b.sheet, r, b.c1 + 1) == row)
            wb.set_input(b.sheet, r, col, value)
            ps._store(W, self.M, bk)

    def names_everywhere(self):
        return {n.title: sorted(cfgs_of(n)) for n in self.blocks}


# ---------------------------------------------------------------------------------------------------------------------------- nobody to ask: nothing is changed, said once
n = Net()
ok([x[1] for x in n.master()] == ["Default", "Large", "M10", "Tall"] and n.tab(n.nP) == ["Default", "Large", "M10", "Tall"], f"start: the Master and the tab of Post hold Default, Large, M10, Tall ({n.master()})")
ok(all(v == sorted(["Default", "Large", "M10", "Tall"]) for v in n.names_everywhere().values()), f"start: every block has the four configurations ({n.names_everywhere()})")
answer(None)
ASKED.clear()
NOTES.clear()
n.clear("Large", "M10", "Tall")
r = W.update_project()
ok(all(v == sorted(["Default", "Large", "M10", "Tall"]) for v in n.names_everywhere().values()) and n.tab(n.nP) == ["Default", "Large", "M10", "Tall"] and n.tab(n.gB) == ["Default", "Large", "M10", "Tall"],
   "nobody to ask: no tab lost a row and no block lost a configuration")
ok(len([t for t in NOTES if "does not have" in t]) == 1 and "Large, M10, Tall" in NOTES[0] and "nothing was removed" in NOTES[0], f"and ONE note names the names, said once for all the blocks that took their table: {NOTES}")
ok(not n.M.data["master"].get("drop"), "nothing is waiting to be dropped")

# ---------------------------------------------------------------------------------------------------------------------------- Restore master: the names go back
answer("restore")
ASKED.clear()
ok_, text = wm.read_chain(W, n.M, ask=lambda X, s: True)
ok(ASKED == [["Large", "M10", "Tall"]], f"Analyze network asks once, with the three names: {ASKED}")
ok([x[1] for x in n.master()] == ["Default", "Large", "M10", "Tall"], f"Restore master: the names are in the Master again ({n.master()})")
ok(all(v == sorted(["Default", "Large", "M10", "Tall"]) for v in n.names_everywhere().values()) and "in the Master again" in text, f"nothing was lost in any block, and the text says so: {text[-90:]}")
ASKED.clear()
W.update_project()
ASKED.clear()
wm.read_chain(W, n.M, ask=lambda X, s: True)
ok(ASKED == [], "with the Master and the tabs agreeing nobody is asked")

# ---------------------------------------------------------------------------------------------------------------------------- Remove through Update Project: only those names, in every block
n = Net()
answer("remove")
ASKED.clear()
n.clear("Tall")
n.put(n.nP, "Large", "g:H", "31")
W.update_project()
ok(ASKED == [["Tall"]], f"asked ONCE (not once per block), with the one name: {ASKED}")
ok(all(v == sorted(["Default", "Large", "M10"]) for v in n.names_everywhere().values()), f"Remove takes only Tall out of every block: {n.names_everywhere()}")
ok(n.tab(n.nP) == ["Default", "Large", "M10"] and n.tab(n.gB) == ["Default", "Large", "M10"] and n.tab(n.yard) == ["Default", "Large", "M10"], "and out of every tab, which keep their other rows")
ok(not n.M.data["master"].get("drop"), "what was waiting to be dropped has been dropped")
ok(abs(float(pm.Document.from_json(json.dumps(n.nP.data["doc"])).cfg["rows"]["Large"]["cells"]["g:H"]) - 31) < 1e-9 if "rows" in n.nP.data["doc"]["cfg"] else True, "a value typed in a tab that stays is untouched")

# ---------------------------------------------------------------------------------------------------------------------------- Remove through Analyze network, BEFORE Update Project: Analyze does not undo it
n = Net()
answer("remove")
ASKED.clear()
n.clear("Large", "M10", "Tall")
ok_, text = wm.read_chain(W, n.M, ask=lambda X, s: True)
ok(ASKED == [["Large", "M10", "Tall"]], f"asked once: {ASKED}")
ok(all(n.tab(b) == ["Default"] for b in n.blocks), f"every tab holds only Default at once ({[n.tab(b) for b in n.blocks]})")
ok(all(v == sorted(["Default", "Large", "M10", "Tall"]) for v in n.names_everywhere().values()) and bool(n.M.data["master"].get("drop")), "the blocks still have them until they take their table; the drop is waiting")
ok("removed Large, M10, Tall" in text, f"the text says what was removed: {text[-100:]}")
W.update_project()
ok(all(v == ["Default"] for v in n.names_everywhere().values()), f"Update Project: every block has only Default ({n.names_everywhere()})")
ok(not n.M.data["master"].get("drop"), "the drop is done")
ASKED.clear()
ok_, text = wm.read_chain(W, n.M, ask=lambda X, s: True)
ok([x[1] for x in n.master()] == ["Default"] and all(n.tab(b) == ["Default"] for b in n.blocks) and ASKED == [], f"a later Analyze network brings no name back and asks nothing ({n.master()})")
src = n.nP.data["doc"]["cfg"].get("src") or {}
ok(src.get("master") is True and src.get("block") == "Master" and src.get("section") == "Post", f"the part's table remembers that a Master drives it ({src})")

# ---------------------------------------------------------------------------------------------------------------------------- the Master keeps at least one name (CFG-20)
n = Net()
answer("remove")
ASKED.clear()
n.clear()                                                         # every row of the Master
W.update_project()
ok(ASKED == [["Large", "M10", "Tall"]], f"the Master keeps the first name its tabs have, so that one is not asked about: {ASKED}")
ok(all(v == ["Default"] for v in n.names_everywhere().values()) and all(n.tab(b) == ["Default"] for b in n.blocks), "every block and every tab keeps that name")
ok([x[1] for x in n.master()] == ["Default"], f"and the Master has it again ({n.master()})")

# ---------------------------------------------------------------------------------------------------------------------------- "Default" is a name like any other (CFG-20)
n = Net()
answer("remove")
ASKED.clear()
n.clear("Default")                                                # the person deletes Default in the Master (the other names are still there)
W.update_project()
ok(ASKED == [["Default"]], f"Default is asked about like any other name: {ASKED}")
ok(all(v == ["Large", "M10", "Tall"] for v in n.names_everywhere().values()), f"Remove takes it out of every block: {n.names_everywhere()}")
ok(all(n.tab(b) == ["Large", "M10", "Tall"] for b in n.blocks) and [x[1] for x in n.master()] == ["Large", "M10", "Tall"], f"and out of every tab and the Master ({n.master()})")
ok(n.nP.data["doc"]["cfg"]["active"] in n.nP.data["doc"]["cfg"]["names"] and asm_of(n.gB).cfg["active"] in asm_of(n.gB).cfg["names"], "the blocks that had it active moved to a configuration they still have")
n = Net()
answer("restore")
ASKED.clear()
n.clear("Default")
W.update_project()
ok(ASKED == [["Default"]] and all(v == ["Default", "Large", "M10", "Tall"] for v in n.names_everywhere().values()) and "Default" in [x[1] for x in n.master()], "Restore master brings it back everywhere")

# ---------------------------------------------------------------------------------------------------------------------------- Default typed over in the Master is renamed everywhere (Ian, 28 Dec 2026)
n = Net()
answer(None)
ASKED.clear()
kP, kB = f"c:{comp_id(n.gB, 'Post')}", f"c:{comp_id(n.gB, 'Bolt')}"
with ps._book(W, n.M, make=True) as bk:
    sh = wm._master_sheet(bk.wb)
    row = next(m["row"] for m in wm.read_names(bk.wb) if m["name"] == "Default")
    bk.wb.set_input(sh, row, 1, "Standard")                       # typed over the name; the grey "Sent as" still says Default
    ps._store(W, n.M, bk)
ok(ASKED == [] and [x[1] for x in n.master()][0] == "Standard", f"typed over in the Master ({n.master()})")
good, text = wm.read_chain(W, n.M, ask=lambda X, s: True)
ok(good and ASKED == [] and "does not have" not in text, f"Analyze network before the names were sent asks nothing and does not call the rename a deletion: {text}")
done, failed = W.update_project()
ok(not failed, f"Update Project ({failed})")
want = ["Standard", "Large", "M10", "Tall"]
ok([x[1] for x in n.master()] == want, f"the Master holds the new name once, no Default is brought back ({n.master()})")
ok(all(n.tab(b) == want for b in n.blocks), f"every tab has the new name in the place of Default ({[n.tab(b) for b in n.blocks]})")
ok(all(v == sorted(want) for v in n.names_everywhere().values()), f"every block has it, and no Default: {n.names_everywhere()}")
ok(n.nP.data["doc"]["cfg"]["active"] == "Standard" and asm_of(n.gB).cfg["active"] == "Standard", "the one that was active is the renamed configuration")
ok(asm_of(n.gB).cfg["cells"]["Standard"][kP] == "Standard" and asm_of(n.gB).cfg["cells"]["Large"][kP] == "Large", f"Gate B picks the Post's renamed configuration in its row ({asm_of(n.gB).cfg['cells']['Standard']})")
d = pm.Document.from_json(json.dumps(n.nP.data["doc"]))
d.cfg_apply("Standard")
d.rebuild()
ok(d.solid is not None and abs(d.solid.bounding_box().max.Z - d.solid.bounding_box().min.Z - 10) < 1e-6, "and it is the configuration the part had (the same height: 10), not a new one")
done, failed = W.update_project()
good, text = wm.read_chain(W, n.M, ask=lambda X, s: True)
ok(not done and ASKED == [] and [x[1] for x in n.master()] == want and all(v == sorted(want) for v in n.names_everywhere().values()), f"a second Update Project and Analyze network change nothing ({done} done, {n.master()})")

# ---------------------------------------------------------------------------------------------------------------------------- a block is read into the Master only the first time
n = Net()
answer("remove")
n.clear("Large", "M10", "Tall")
W.update_project()
pin = W.add_block("part", 330, 600, title="Pin", data={"doc": part_json(5, {"Long": 20})})
W.scene.make_link(pin.id, "geometry", n.gA.id, "parts")
W.scene.make_link(n.M.id, "document", pin.id, "table")
ASKED.clear()
ok_, text = wm.read_chain(W, n.M, ask=lambda X, s: True)
ok("Long" in [x[1] for x in n.master()] and n.tab(pin) == ["Default", "Long"], f"a block the Master has not read yet gives its names to the Master the first time ({n.master()}, {n.tab(pin)})")
ok(ASKED == [], "and nobody is asked about it")
n.clear("Long")
ok_, text = wm.read_chain(W, n.M, ask=lambda X, s: True)
ok(ASKED == [["Long"]] and "Long" not in [x[1] for x in n.master()] and n.tab(pin) == ["Default"], f"deleted in the Master it is asked about, removed, and Analyze does not read it back ({ASKED}, {n.master()}, {n.tab(pin)})")

# ---------------------------------------------------------------------------------------------------------------------------- an assembly row that picks a removed configuration
n = Net()
answer("remove")
kP = f"c:{comp_id(n.gB, 'Post')}"
n.put(n.gB, "Default", kP, "Large")
W.update_project()
n.clear("Large")
try:
    W.update_project()
    err = None
except Exception as e:                                           # noqa: BLE001
    err = e
ok(err is None, f"Update Project after removing a configuration an assembly row picks does not fail ({err!r})")
with ps._book(W, n.M, make=True) as bk:
    sec = pl.read_section(bk.wb, n.M.data["master"]["blocks"][n.gB.id]["defined"])
pick = {r["name"]: r["values"].get(kP) for r in sec["rows"]}
print("     Gate B picks of Post after the removal:", pick)
ok("Large" not in pick and "Large" not in cfgs_of(n.nP) and "Large" not in cfgs_of(n.gB), f"Large is gone from the tab (its row), the part and the assembly ({pick})")
ok(pick["Default"] == "Large" and any("'Large' refused" in t and "Default" in t for t in NOTES), "the value typed in a row that stays is not changed; the assembly says which cell picks a configuration that is gone")
ok(asm_of(n.gB).cfg["names"] == cfgs_of(n.gB) and all(c for c in asm_of(n.gB).components), "the assembly still loads")

# ---------------------------------------------------------------------------------------------------------------------------- the question itself (the box)
n = Net()
QGuiApplication.platformName = staticmethod(lambda: "windows")
seen = {}
_exec = QMessageBox.exec


def fake_exec(self):
    seen["title"] = self.windowTitle()
    seen["text"] = self.text()
    seen["buttons"] = [b.text() for b in self.buttons()]
    seen["default"] = self.defaultButton().text() if self.defaultButton() is not None else None
    seen["escape"] = self.escapeButton().text() if self.escapeButton() is not None else None
    pick = seen.get("click", "Remove")
    next(b for b in self.buttons() if b.text() == pick).click()
    return 0


QMessageBox.exec = fake_exec
gone = [("Large", [n.nP.id, n.gB.id]), ("Tall", [n.nP.id, n.nB.id])]
seen["click"] = "Remove"
got = REAL_ASK(W, n.M, gone)
ok(got == "remove", f"Remove -> 'remove' ({got})")
ok(seen["buttons"] == ["Remove", "Restore master"] and seen["default"] == "Restore master" and seen["escape"] == "Restore master", f"two buttons, Remove and Restore master; closing the box is Restore master ({seen})")
ok(seen["text"].startswith("The Master does not have: Large, Tall.") and "Post" in seen["text"] and "Gate B" in seen["text"] and "Bolt" in seen["text"], f"the box names the names and the blocks: {seen['text']!r}")
ok("Undo in the sheet window" not in seen["text"], "no sheet window is open: it does not promise an Undo")
seen["click"] = "Restore master"
ok(REAL_ASK(W, n.M, gone) == "restore", "Restore master -> 'restore'")
sw = W.open_cell(n.M.id, "document")
REAL_ASK(W, n.M, gone)
ok(sw is not None and "Undo in the sheet window brings the rows back." in seen["text"], "with the sheet window open the box says Undo brings the rows back")
QMessageBox.exec = _exec
del QGuiApplication.platformName

# ---------------------------------------------------------------------------------------------------------------------------- the lock tips
src = {"owner": "sheet", "section": "Post", "block": "Master", "master": True}
tip = cp.ConfigPanel.lock_tip(None, src, "The configuration X comes from the sheet table", names=True)
ok("Master 'Master'" in tip and "tab 'Post'" in tip and "Change a name in the Master, a value in the tab." in tip, f"a name in a table a Master drives: {tip!r}")
tip = cp.ConfigPanel.lock_tip(None, src, "Span is driven by the sheet table")
ok(tip == "Values come from the tab 'Post' of the Master 'Master': change them there.", f"a value: {tip!r}")
tip = cp.ConfigPanel.lock_tip(None, {"owner": "sheet", "section": "Frame"}, "The configuration X comes from the sheet table", names=True)
ok(tip == "The configuration X comes from the sheet table 'Frame': change it there", f"a table that no Master drives keeps its old tip: {tip!r}")

# ---------------------------------------------------------------------------------------------------------------------------- Data > Master in the Sheets window
n = Net()
answer(None)
sw = W.open_cell(n.M.id, "document")
ok(all(k in sw.act for k in ("master_read", "master_add")), "the Sheets window has the Master group (Analyze network, Add name)")
ok(sw.act["master_read"].isEnabled() and sw.act["master_add"].isEnabled(), "both are on in the window of a Sheets block of the Workbench")
ok(sw.act["master_read"].label.replace("\n", " ") == "Analyze network" and sw.act["master_add"].label.replace("\n", " ") == "Add name...", f"the labels: {sw.act['master_read'].label!r}, {sw.act['master_add'].label!r}")
got = sw.master_add_name("Extra")
said = sw.status.text()
ok(got and "'Extra' is in the Master" in said and "5 tab(s)" in said, f"Add name says what it did: {said!r}")
got = sw.master_analyze()
ok(got is True and "Master" in sw.status.text(), f"Analyze network runs from the ribbon: {sw.status.text()[:120]!r}")
W.close_editors()                                                # (the window's workbook is written back to the block)
ok("Extra" in [x[1] for x in n.master()] and all(n.tab(b).count("Extra") == 1 for b in n.blocks), f"the name is in the Master and in the tab of every block ({n.master()})")
plain = sh_tab.SheetsTab()
ok(not plain.act["master_read"].isEnabled() and not plain.act["master_add"].isEnabled() and "Workbench" in plain.act["master_read"].toolTip(), "a Sheets tab of its own: both off, the tooltip says why")
ok(plain.master_analyze() is None and plain.master_add_name("X") is None, "and they do nothing")
W.close_editors()

print()
print("FAILS:", len(FAILS))
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
