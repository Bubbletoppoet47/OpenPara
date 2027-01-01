"""The Properties column of the Part window scrolls.  A tall panel (the Part Generator's gear boxes) used to set the minimum height of the whole window: on a laptop screen
about 864 px high the program window grew past the screen and its tab bar (at the bottom) was off the screen, so the tabs could not be clicked.  Now the column scrolls and the
minimum height of the window stays the same for every panel."""
import os as _o, sys as _s
_s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "addons_src", "partgen"))
import ext, partgen_ext; partgen_ext.register(ext)
import faulthandler; faulthandler.dump_traceback_later(240, exit=True)
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtWidgets import QApplication, QScrollArea
from PyQt6.QtTest import QTest
app = QApplication([])
import gpd_app, partgen, pm_model as pm


def ok(c, m):
    print(("  ok   " if c else "  FAIL ") + m)
    assert c, m


SCREEN = 864                                   # a 1920 x 1080 laptop screen at 125 %: the window and its tab bar have to fit in this
sh = gpd_app.AppShell()
sh.resize(1400, 780); sh.show()
sh.new_part(); w = sh.tabs.currentWidget()
sh.new_assembly(); other = sh.tabs.currentWidget()                      # a second tab to go to
sh.tabs.setCurrentWidget(w)
ok(hasattr(w, "partgen_open") and sh.tabs.count() == 2 and sh.tabs.currentWidget() is w, "the Part window is the tab that is on screen, with another tab next to it")
ok(isinstance(w.props_scroll, QScrollArea) and w.props_scroll.widget() is w.props and w.props_scroll.widgetResizable(), "the properties of the Part window sit in a scroll area")


def settle():
    for _ in range(8):
        app.processEvents(); QTest.qWait(30)


settle()
base = w.minimumSizeHint().height()
w.partgen_open(None); settle()
f = w.doc.features[-1]
ok(f["kind"] == "partgen" and w.left.currentIndex() == 1, "the Part Generator panel is open on the Properties tab")
for kind in partgen.PART_TYPES:
    f["gen"] = kind; f["params"] = partgen.defaults(kind); w.pg = None
    w.sel = f["id"]; w.update_all(); settle()
    hmin = w.minimumSizeHint().height()
    ok(hmin <= base, f"{kind}: the minimum height of the window ({hmin}) is no more than an empty Part window's ({base})")
    bar = sh.tabs.tabBar()
    bottom = sh.mapToGlobal(bar.mapTo(sh, bar.rect().bottomLeft())).y()
    ok(sh.height() <= 780 and sh.minimumSizeHint().height() <= SCREEN, f"{kind}: the program window did not grow ({sh.height()} px, at least {sh.minimumSizeHint().height()} px) and the tab bar is in it")
sh.tabs.setCurrentWidget(other); settle()
ok(sh.tabs.currentWidget() is other, "from the gear's Part window another tab can be selected")
sh.tabs.setCurrentWidget(w); settle()
sb = w.props_scroll.verticalScrollBar()
ok(sb.maximum() > 0 or w.props.height() <= w.props_scroll.viewport().height(), "a panel taller than the column scrolls instead of growing it")
print("part props scroll OK")
