"""AUD-11: a button with no text says what it is on hover.  The three colour swatches of Visualize (spotlight, floor, background) had neither text nor tooltip.   python test_visualize_swatches.py"""
import os, tempfile
_ud = os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
open(os.path.join(_ud, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation"]}')
import addons
addons.NOT_RELEASED = ()
addons.startup()
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtWidgets import QApplication, QPushButton, QToolButton, QAbstractButton
app = QApplication([])
import render_studio as st
w = st.RenderStudio()
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


for name in ("sp_col", "fl_col", "o_bgc"):
    b = getattr(w, name)
    ok(b.toolTip().strip() != "", f"{name}: the swatch says what it colours ({b.toolTip()})")
bare = [b for b in w.findChildren(QAbstractButton) if not b.text().strip() and b.icon().isNull() and not b.toolTip().strip() and type(b) in (QPushButton, QToolButton) and not b.objectName().startswith("qt_")]
ok(not bare, f"no button of the window is blank and silent ({len(bare)} found)")
print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")); sys.stdout.flush(); os._exit(1 if FAILS else 0)
