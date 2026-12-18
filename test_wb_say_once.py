"""AUD-6: what the Workbench says is on the screen once.  With the Workbench in front the sentence is the line under the schematic only; with another tab in front (a block
just opened in its own tab) the window's status bar says it too, because the line under the schematic is not on show then.   python test_wb_say_once.py"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
os.environ["OPARA_DEV_ADDONS"] = os.path.join(HERE, "dev_addons")
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import gpd_app
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


sh = gpd_app.AppShell(); sh.new_part()
sh.statusBar().clearMessage()
w = sh.new_addon_tab("workbench")
ok(sh.statusBar().currentMessage() == "", "a Workbench being built (its first words) does not put them in the status bar of the tab in front")
sh.statusBar().clearMessage()
ok(sh.cur() is w, "the Workbench is in front")
w.say("Example loaded: 24 blocks.")
ok(w.line.text() == "Example loaded: 24 blocks." and sh.statusBar().currentMessage() == "", "in front: the line under the schematic says it, the status bar does not")
p = sh.new_part()
ok(sh.cur() is p and sh.cur() is not w, "another tab is in front")
w.say("Bar: edit it in its tab.")
ok(sh.statusBar().currentMessage() == "Bar: edit it in its tab." and w.line.text() == "Bar: edit it in its tab.", "behind another tab: the status bar says it as well")
print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")); sys.stdout.flush(); os._exit(1 if FAILS else 0)
