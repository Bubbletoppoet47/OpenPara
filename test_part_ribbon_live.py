"""Part window (AUD-7): every button of the ribbon can be pressed.  A button that is grey for good (a placeholder for something the program does not do) says nothing and invites a click that
does nothing; there is none.   python test_part_ribbon_live.py"""
import faulthandler
faulthandler.dump_traceback_later(120, exit=True)
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
from PyQt6.QtWidgets import QApplication, QToolButton

app = QApplication([])
import pm_app

w = pm_app.MainWindow()
w.show()
for _ in range(3):
    app.processEvents()
dead = []
total = 0
for i in range(w.ribbon.count()):
    for b in w.ribbon.widget(i).findChildren(QToolButton):
        total += 1
        if not b.isEnabled():
            dead.append((w.ribbon.tabText(i), b.text().replace("\n", " ")))
print(("ok   " if total > 30 else "FAIL ") + f"the ribbon has its buttons ({total})")
print(("ok   " if not dead else "FAIL ") + f"none is grey for good ({dead})")
os._exit(0 if total > 30 and not dead else 1)
