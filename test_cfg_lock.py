"""The part window while a sheet drives its configuration table (cfg_link.py): the "Driven by" chip, the locked names / columns / cells, the locked globals, the notice when a
driven value is edited by hand, and a part nobody drives looking and working as it always did.   python test_cfg_lock.py"""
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
os.environ["OPARA_NO_UPDATE"] = "1"
atexit.register(shutil.rmtree, UD, True)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QInputDialog

app = QApplication([])
import cfg_link as cl
import pm_app

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


EDIT = Qt.ItemFlag.ItemIsEditable
w = pm_app.MainWindow()                       # the demo part: Length / Width / Height / HoleD
d = w.doc
cp = w.cfg_panel
for key in ("g:Height", "g:Width"):
    cp.add_column(key)
QInputDialog.getText = staticmethod(lambda *a, **k: ("Tall", True))
cp.add_config()
cp.table.item(d.cfg["names"].index("Tall"), 1 + d.cfg["cols"].index("g:Height")).setText("40")
cp.refresh()
ok(cp.chip.isHidden() and bool(cp.table.item(0, 1).flags() & EDIT), "a part that no sheet drives has no chip and editable cells")
gt = w.gtab
ok(all(gt.item(r, 1).flags() & EDIT for r in range(gt.rowCount())), "(and editable globals)")

# a sheet takes the table
sec = cl.make_section(d, "Frame")
sec["cols"] = [c for c in sec["cols"] if c["key"] == "g:Height"]
sec["rows"] = [r for r in sec["rows"]]
rep = cl.apply(d, sec, source={"block": "Design"})
w.update_all(keep_props=True)
app.processEvents()
ok(cl.is_driven(d, key="g:Height") and not cl.is_driven(d, key="g:Width"), "the sheet drives Height and not Width")
ok(not cp.chip.isHidden(), "the chip is shown while a sheet drives the table")
ok(cp.chip.text() == "Driven by Design > Frame" and "Height" in cp.chip_more.text() and "Width" not in cp.chip_more.text(), "the chip says who drives the table, and next to it which columns")
cols = d.cfg["cols"]
jh, jw = 1 + cols.index("g:Height"), 1 + cols.index("g:Width")
t = cp.table
ok(all(not (t.item(r, jh).flags() & EDIT) for r in range(t.rowCount())), "every cell of a driven column is read-only")
ok(all(bool(t.item(r, jw).flags() & EDIT) for r in range(t.rowCount())), "the cells of a column the part owns stay editable")
ok(all(not (t.item(r, 0).flags() & EDIT) and not t.item(r, 0).icon().isNull() for r in range(t.rowCount())), "the names of the configurations the sheet lists are read-only and have a padlock")
ok(not t.horizontalHeaderItem(jh).icon().isNull() and t.horizontalHeaderItem(jw).icon().isNull(), "a driven column has a padlock in its header, another does not")
ok("change it there" in t.item(0, jh).toolTip(), "a locked cell says where to change it")
# a configuration of the part's own (not in the sheet) is the part's
d.cfg_add("Mine")
cp.refresh()
rm = d.cfg["names"].index("Mine")
ok(bool(t.item(rm, 0).flags() & EDIT) and t.item(rm, 0).icon().isNull(), "a configuration the sheet does not list stays the part's own")
ok(not (t.item(rm, jh).flags() & EDIT), "(its driven column is still the sheet's)")
# editing a locked cell, directly, is refused with the reason
said = []
w.say = lambda text: said.append(text)
before = d.cfg["cells"]["Default"]["g:Height"]
cp.set_value("Default", "g:Height", "99")
ok(d.cfg["cells"]["Default"]["g:Height"] == before and said and "driven by the sheet table 'Frame'" in said[-1], "setting a driven cell is refused and says why (no crash)")
said.clear()
t.setCurrentCell(0, jh)
cp.remove_column()
ok("g:Height" in d.cfg["cols"] and said and "change it there" in said[-1], "Remove Column on a driven column is refused and says why")
# the active configuration can still be changed
other = [n for n in d.cfg["names"] if n != d.cfg["active"]][0]
cp.activate(other)
ok(d.cfg["active"] == other, "choosing which configuration is active is still the part's own")
# the globals
gnames = [gt.item(r, 0).text() for r in range(gt.rowCount())]
rH, rW = gnames.index("Height"), gnames.index("Width")
ok(not (gt.item(rH, 1).flags() & EDIT) and not (gt.item(rH, 0).flags() & EDIT) and bool(gt.item(rW, 1).flags() & EDIT), "a driven global is read-only (name and equation), the others are not")
ok(not gt.cellWidget(rH, 3).isEnabled() and gt.cellWidget(rW, 3).isEnabled(), "(its Type cannot be changed either)")
said.clear()
gt.setCurrentCell(rH, 0)
w.global_del()
ok("Height" in d.params and said and "change it there" in said[-1], "deleting a driven global is refused and says why")
gt.setCurrentCell(rW, 0)
n0 = len(d.params)
w.global_del()
ok("Width" not in d.params and len(d.params) == n0 - 1, "a global the sheet does not drive can be deleted")

# editing a driven value somewhere else (the properties panel writes the document) is noticed, not blocked
said.clear()
d.params["Height"] = "77"
cp.refresh()
ok(any("Height was changed here" in s and "sets it back at its next refresh" in s for s in said), "a driven value edited by hand says that the sheet sets it back at its next refresh")
said.clear()
cp.refresh()
ok(not said, "(and says it once)")
# release: the part owns its table again
cl.release(d)
cp.refresh()
ok(cp.chip.isHidden() and all(bool(t.item(r, 0).flags() & EDIT) for r in range(t.rowCount())) and bool(cp.table.item(0, 1).flags() & EDIT), "when the sheet lets go, the chip and the locks are gone")
print()
print("FAILS:", len(FAILS))
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
