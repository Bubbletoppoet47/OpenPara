"""The fixed block of a program (BLK-1, ui_kit.QuickBlock): on the Part and the Assembly window it sits at the left of the ribbon, the same on every tab, with the tab row full width
under it; Save ▾ (Save, Save As..., Save All), Undo, Redo, the stoplight (Update) and the gear (Settings, Units, Add-ons).  In the Workbench it is one row at the left of the strip, with no
Undo and Redo, and the strip has lost its New, Open, Save, Save As and Update Project buttons.  Every other tab (BLK-2) has the one-row block at the left of the AutoSave row instead (no Undo
and Redo, a light only when the tab has one), and the File menu lists no Save, Save As or Save All at all (their shortcuts stay).  python test_quick_block.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(250, exit=True)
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

from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import QApplication, QLabel, QMessageBox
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
import ui_kit
import wb_project as wp
import wb_tab
app = QApplication([])
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)


def settle():
    for _ in range(4):
        app.processEvents()


sh = gpd_app.AppShell()
sh.resize(1400, 800)
sh.show()
settle()
CALLS = []
sh.save_now = lambda as_new=False: CALLS.append(("save_as" if as_new else "save"))
sh.save_all = lambda: CALLS.append("save_all")
sh.settings_dialog = lambda: CALLS.append("settings")
sh.units_dialog = lambda: CALLS.append("units")
sh.addons_dialog = lambda: CALLS.append("addons")
sh.rebuild = lambda: CALLS.append("rebuild")


def file_menu():
    return [a for a in sh.menuBar().actions() if a.text().replace("&", "") == "File"][0].menu()


def visible_texts():
    return [a.text().split("\t")[0] for a in file_menu().actions() if a.isVisible() and not a.isSeparator()]


# ------------------------------------------------------------------------------------------------------------------------------------ the Part window
pw = sh.new_part()
settle()
b = pw.quick_block
ok(isinstance(b, ui_kit.QuickBlock) and isinstance(pw.ribbon, ui_kit.BlockRibbon) and b.parent() is pw.ribbon, "the Part window has the block, over its ribbon")
ok(pw.ribbon.count() >= 3 and pw.ribbon.tabPosition() == pw.ribbon.TabPosition.South, "the ribbon is still a tab widget with its tab row under the pages")
geoms = []
for i in range(pw.ribbon.count()):
    pw.ribbon.setCurrentIndex(i)
    settle()
    geoms.append((b.geometry().x(), b.geometry().y(), b.geometry().width(), b.geometry().height(), b.isVisible()))
ok(len(set(geoms)) == 1 and geoms[0][4] and geoms[0][0] == 0 and geoms[0][2] == ui_kit.BLOCK_W, f"the block is the same, in the same place, on every ribbon tab ({geoms[0]})")
tb = pw.ribbon.tabBar()
ok(tb.y() >= geoms[0][1] + geoms[0][3] - 1 and pw.ribbon.width() >= 1000 and tb.geometry().left() == 0, f"the tab row is under the block, from the left edge ({tb.geometry()})")
for i in range(pw.ribbon.count()):
    pg = pw.ribbon.widget(i).widget()
    ok(pg.layout().contentsMargins().left() >= ui_kit.BLOCK_W, f"page {i} leaves room for the block at its left")
    if i == 1:
        break
# the buttons
b.save_btn.click()
b.act_save_as.trigger()
b.act_save_all.trigger()
b.act_save.trigger()
ok(CALLS == ["save", "save_as", "save_all", "save"], f"Save ▾: the button saves, the menu has Save As... and Save All ({CALLS})")
ok([a.text().split("\t")[0] for a in b.save_btn.menu().actions()] == ["Save", "Save As...", "Save All"], "Save ▾ lists Save, Save As..., Save All")
CALLS.clear()
b.act_settings.trigger()
b.act_units.trigger()
b.act_addons.trigger()
ok(CALLS == ["settings", "units", "addons"] and [a.text() for a in b.gear_btn.menu().actions()] == ["Settings...", "Units...", "Add-ons..."], f"the gear lists Settings, Units, Add-ons and each opens its own window ({CALLS})")
U = []
pw.do_undo = lambda: U.append("undo")
pw.do_redo = lambda: U.append("redo")
b.undo_btn.click()
b.redo_btn.click()
ok(U == ["undo", "redo"] and b.undo_btn.isEnabled() and b.redo_btn.isEnabled(), "Undo and Redo act on the window")
# the stoplight
state = lambda: b.light.state
ok(state() == "off" and "no feature" in b.light.toolTip(), f"a part with no feature: no lamp ({b.light.toolTip()})")
import pm_model as pm
import sk_tools as sk
s = pw.doc.add(pm.new_feature("sketch", plane={"base": "Top"}))
pw.doc.rebuild()
m = pw.doc.models[s["id"]]
sk.add_rect_corner(m, (0, 0), (20, 20))
sk.solve_model(m)
pw.doc.store_sketch(s["id"])
pw.doc.add(pm.new_feature("extrude", sketch=s["id"], depth="10"))
pw.update_all()
settle()
ok(state() == "ok" and "Up to date" in b.light.toolTip(), "a part that is built: green")
pw.stale = True
pw.refresh_block()
ok(state() == "stale" and "rebuild" in b.light.toolTip().lower(), "edits not built yet: amber")
pw.stale = False
fid = next(f["id"] for f in pw.doc.features if f["kind"] == "extrude")
pw.doc.status[fid] = "error: could not build"
pw.refresh_block()
ok(state() == "failed", "a feature that failed: red")
pw.doc.status[fid] = "ok"
pw.refresh_block()
ok(state() == "ok", "and green again when it is built")
CALLS.clear()
b.light.click()
ok(CALLS == ["rebuild"], f"the light of a part of its own is Rebuild ({CALLS})")
# the File menu
t = visible_texts()
ok(not any(x in t for x in ("Save", "Save As...", "Save All", "Export (STEP, STL)...")), f"the File menu does not list Save, Save As, Save All or Export ({t})")
ok("Open..." in t and "Add-ons..." in t and "Units..." in t and "Settings..." in t and "New Part" in t and "Close Tab" in t, "it keeps New, Open, Add-ons, Units, Settings, Close Tab")
ok(sh.acts["save"].shortcut() == QKeySequence("Ctrl+S") and sh.acts["save_as"].shortcut() == QKeySequence("Ctrl+Shift+S") and sh.acts["save_all"].shortcut() == QKeySequence("Ctrl+Alt+S")
   and all(sh.acts[k] in sh.actions() for k in ("save", "save_as", "save_all")), "the shortcuts of Save, Save As and Save All are still there")

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
sh.activateWindow()
sh.tabs.setCurrentWidget(pw)
settle()
CALLS.clear()
QTest.keyClick(pw, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
QTest.keyClick(pw, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
settle()
ok(CALLS == ["save", "save_as"], f"Ctrl+S and Ctrl+Shift+S still save on a tab that has the block, with no entry in the File menu ({CALLS})")

# ------------------------------------------------------------------------------------------------------------------------------------ the Assembly window
aw = sh.new_assembly()
settle()
ab = aw.quick_block
ok(isinstance(ab, ui_kit.QuickBlock) and ab.parent() is aw.ribbon and ab.geometry().width() == ui_kit.BLOCK_W and ab.isVisible(), "the Assembly window has the same block")
ok(ab.light.state == "off", "an empty assembly: no lamp")
ppath = os.path.join(tempfile.mkdtemp(prefix="opara_qb_"), "p.gpd")
open(ppath, "w").write(pw.doc.to_json())
aw.insert_files([ppath])
settle()
ok(ab.light.state == "ok", f"an assembly with a part: green ({ab.light.state})")
aw.block_stale = True
aw.refresh_block()
ok(ab.light.state == "stale" and "linked part changed" in ab.light.toolTip(), "a linked part changed: amber")
aw.block_stale = False
aw.block_problems = ["P: no shape"]
aw.refresh_block()
ok(ab.light.state == "failed" and "Not all of it is drawn" in ab.light.toolTip(), "a component that cannot be drawn: red")
aw.block_problems = []
aw.refresh_block()
ok(ab.light.state == "ok", "and green again")
CALLS.clear()
ab.light.click()
ok(CALLS == ["rebuild"], "the light of an assembly of its own is Rebuild")
sh.tabs.setCurrentWidget(aw)
settle()
ok(aw.quick_block.isVisible() and "Save" not in visible_texts(), "the File menu follows the tab on screen (Assembly: no Save entries)")

# ------------------------------------------------------------------------------------------------------------------------------------ a tab without a block of its own (BLK-2)
tbk = sh.top_block
ok(isinstance(tbk, ui_kit.QuickBlock) and tbk.row and tbk.parent() is not None and not tbk.isVisible(), "the window has a one-row block in the AutoSave row, hidden while the tab on screen has its own")
other = QLabel("something")
other.title = lambda: "something"
other.save = lambda as_new=False: True
sh.add_tab(other)
sh.tabs.setCurrentWidget(other)
settle()
ok(tbk.isVisible() and sh.autosave.bar.isAncestorOf(tbk), "a tab without the block: the AutoSave row shows it")
ok(tbk.geometry().x() < sh.autosave.switch.mapTo(sh.autosave.bar, sh.autosave.switch.rect().topLeft()).x(), "at the left of the AutoSave switch")
ok(not tbk.undo_btn.isVisible() and not tbk.redo_btn.isVisible() and not tbk.light.isVisible(), "with no Undo, no Redo, and no light (the tab has none)")
ok(not any(x in visible_texts() for x in ("Save", "Save As...", "Save All")), "the File menu has no Save entries for it either")
CALLS.clear()
tbk.save_btn.click()
tbk.act_save_as.trigger()
tbk.act_save_all.trigger()
tbk.act_settings.trigger()
tbk.act_units.trigger()
tbk.act_addons.trigger()
ok(CALLS == ["save", "save_as", "save_all", "settings", "units", "addons"], f"its Save ▾ and gear do what the ones of the Part do ({CALLS})")
ok(tbk.save_btn.isEnabled() and tbk.act_save_as.isEnabled(), "Save is on for a tab that can save")
nosave = QLabel("nothing to save")
nosave.title = lambda: "nothing to save"
sh.add_tab(nosave)
sh.tabs.setCurrentWidget(nosave)
settle()
ok(tbk.isVisible() and not tbk.save_btn.isEnabled() and not tbk.act_save_as.isEnabled(), "and off for a tab that cannot")
# a tab that has a light of its own gets it in the block
LIT = {"state": "stale"}
UP = []
nosave.block_light = lambda: (LIT["state"], "Needs an update")
nosave.block_update = lambda: UP.append("update")
sh.update_window()
settle()
ok(tbk.light.isVisible() and tbk.light.state == "stale" and tbk.light.toolTip() == "Needs an update", "a tab that reports a light: the block shows it")
tbk.light.click()
ok(UP == ["update"], "and a click on it is that tab's update")
LIT["state"] = "ok"
sh.update_window()
ok(tbk.light.state == "ok", "it follows the tab")
sh.tabs.setCurrentWidget(pw)
settle()
ok(not tbk.isVisible(), "on a Part the block of the AutoSave row is hidden again (it has its own)")
sh.tabs.setCurrentWidget(other)
settle()
ok(tbk.isVisible() and not tbk.light.isVisible(), "and back on the other tab it is there, with no light")
sh.tabs.setCurrentWidget(pw)
settle()

# ------------------------------------------------------------------------------------------------------------------------------------ the Workbench
for fn in ext.hooks("shell.start"):
    fn(sh)
wb = next(sh.tabs.widget(i) for i in range(sh.tabs.count()) if isinstance(sh.tabs.widget(i), wb_tab.WorkbenchTab))
sh.tabs.setCurrentWidget(wb)
settle()
wbb = wb.quick_block
ok(isinstance(wbb, ui_kit.QuickBlock) and wbb.row and wbb.isVisible(), "the Workbench has the block as one row in its strip")
ok(not wbb.undo_btn.isVisible() and not wbb.redo_btn.isVisible(), "with no Undo and Redo (the Workbench has none)")
bar = wb.findChild(type(wb.findChildren(__import__("PyQt6.QtWidgets", fromlist=["QToolBar"]).QToolBar)[0]), "wbBar")
strip = [a.text() for a in bar.actions() if not a.isSeparator() and a.text()]
ok(not any(x in strip for x in ("New", "Open...", "Save", "Save As...", "Update Project")) and "Refresh Project" in strip and "Import..." in strip, f"the strip lost New, Open, Save, Save As and Update Project; Refresh Project stays ({strip})")
ok(all(k in wb.acts for k in ("new", "open", "save", "save_as", "update", "refresh")), "(the actions are still there for the commands that use them)")
ok("Open..." in visible_texts() and "New Part" in visible_texts() and "Save" not in visible_texts(), "New and Open are in the File menu; Save is in the block")
CALLS.clear()
wbb.save_btn.click()
wbb.act_save_as.trigger()
ok(CALLS == ["save", "save_as"], f"Save ▾ in the Workbench saves through the program window ({CALLS})")
# the light follows the project
ok(wbb.light.state == "off", "an empty project: no lamp")
prj = wb.project
a1 = prj.add_node("part", "A")
a2 = prj.add_node("part", "B")
real = prj.node_status
for sts, want in (({a1.id: wp.OK, a2.id: wp.OK}, "ok"), ({a1.id: wp.OK, a2.id: wp.UPDATE}, "stale"), ({a1.id: wp.REFRESH, a2.id: wp.OK}, "stale"),
                  ({a1.id: wp.OK, a2.id: wp.FAILED}, "failed"), ({a1.id: wp.INCOMPLETE, a2.id: wp.INCOMPLETE}, "off"), ({a1.id: wp.INCOMPLETE, a2.id: wp.OK}, "ok"),
                  ({a1.id: wp.UPDATE, a2.id: wp.FAILED}, "failed")):
    prj.node_status = lambda nid, sts=sts: sts[nid]
    wb.refresh_block()
    ok(wbb.light.state == want and wbb.light.toolTip(), f"the light for {[v for v in sts.values()]} is {want} ({wbb.light.state})")
prj.node_status = lambda nid: wp.UPDATE
wb.refresh_block()
ok("Update required" in wbb.light.toolTip() and "Update Project" in wbb.light.toolTip(), f"amber says what is out of date ({wbb.light.toolTip()})")
prj.node_status = real
UP = []
wb.update_project = lambda only=None: UP.append(only)
wbb.light.click()
ok(UP == [None], f"the light is Update Project (the whole project) ({UP})")
# the light follows the scene's own refresh
prj.node_status = lambda nid: wp.FAILED
wb.scene.refresh()
ok(wbb.light.state == "failed", "and follows the schematic when its marks are drawn again")
prj.node_status = real
wb.scene.refresh()
# the light of a block's own window: that block and what feeds it
c = prj.add_node("part", "C")
d = prj.add_node("part", "D")
prj.links = [wp.Link(a1.id, "geometry", a2.id, "geometry"), wp.Link(a2.id, "geometry", c.id, "geometry")]
UP.clear()
wb.update_block_chain(c.id)
ok(UP == [{a1.id, a2.id, c.id}] and d.id not in UP[0], f"a block's own light updates that block and every block that feeds it, nothing else ({UP})")
UP.clear()
wb.update_block_chain(a1.id)
ok(UP == [{a1.id}], "a block that nothing feeds updates alone")
UP.clear()
ed = sh.new_part()
settle()
wb.register_editor(c, ed)
ed.block_update()
ok(UP == [{a1.id, a2.id, c.id}], f"the light in the window of a block's part does the same ({UP})")
CALLS.clear()
ed.in_block = False
ed.block_update()
ok(CALLS == ["rebuild"], "and a part that is not in a block rebuilds")

print()
print("FAILED:" if FAILS else "all passed", *FAILS, sep="\n" if FAILS else " ")
os._exit(1 if FAILS else 0)
