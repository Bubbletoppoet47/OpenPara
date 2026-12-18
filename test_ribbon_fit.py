"""AUD-4: a ribbon page that is wider than the window (the Part's Sketch page is about 1560 px wide: a 1366 or 1536 px screen) gets a scroll bar; the bar used to take
its room from the buttons, so the second line of every label was cut off ("Trim", "Entities" cut), and a label wider than its button was elided ("Cons...tion").
Now the ribbon is taller by the bar while one of its pages needs it (the same on every page, so the view under it does not jump at a click on a tab; it keeps its height when every page fits), and a button is never narrower than its longest label line.   python test_ribbon_fit.py"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
from PyQt6.QtWidgets import QApplication, QToolButton, QScrollArea
app = QApplication([])
import gpd_app
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def spin(n=12):
    for _ in range(n):
        app.processEvents(); time.sleep(0.03)


def cut_labels(win):
    """The buttons of the page on show whose label (any line) is cut: below the visible part of the page, or wider than the button."""
    sc = win.ribbon.currentWidget(); vp = sc.viewport(); out = []
    for b in sc.widget().findChildren(QToolButton):
        if not b.text() or not b.isVisible():
            continue
        top = b.mapTo(vp, b.rect().topLeft()).y()
        if top + b.height() > vp.height() + 1:
            out.append((b.text().replace("\n", " "), "below the bar"))
        longest = max((b.fontMetrics().horizontalAdvance(t) for t in b.text().split("\n")), default=0)
        if longest + 4 > b.width():
            out.append((b.text().replace("\n", " "), "wider than the button"))
    return out


sh = gpd_app.AppShell(); w = sh.new_part(demo=True)
base = w.ribbon.base_h
ok(base == 104, "the window asks for 104 px (%s)" % base)
for width in (1366, 1536):
    sh.resize(width, 800); sh.show(); spin(); w.ribbon.setCurrentIndex(1); spin()
    sb = w.ribbon.currentWidget().horizontalScrollBar()
    ok(sb.maximum() > 0, "%d px: the Sketch page is wider than the window, so it has a scroll bar" % width)
    ok(w.ribbon.height() == base + sb.sizeHint().height(), "%d px: the ribbon is taller by the bar (%d)" % (width, w.ribbon.height()))
    ok(cut_labels(w) == [], "%d px: no label is cut: %s" % (width, cut_labels(w)))
# the height does not depend on the page on show: no jump of the view under the ribbon at a click on a tab (the Features page is narrower than the Sketch page)
sh.resize(1366, 800); spin(20)
hs = []
for i in range(w.ribbon.count()):
    w.ribbon.setCurrentIndex(i); spin(8); hs.append(w.ribbon.height())
ok(len(set(hs)) == 1 and hs[0] > base, "1366 px: the ribbon is as tall on every page, whichever is on show (%s)" % hs)
sh.resize(2300, 800); spin(20)
sb = w.ribbon.currentWidget().horizontalScrollBar()
ok(sb.maximum() == 0 and w.ribbon.height() == base, "2300 px: the page fits, no bar, the ribbon is back to %d px (%d)" % (base, w.ribbon.height()))
ok(cut_labels(w) == [], "2300 px: no label is cut")
w.ribbon.setCurrentIndex(0); spin()
ok(w.ribbon.height() == base and cut_labels(w) == [], "the Part Features page: unchanged height, no label cut")
a = sh.new_assembly(); sh.resize(1366, 800); spin()
for i in range(a.ribbon.count()):
    a.ribbon.setCurrentIndex(i); spin()
    ok(cut_labels(a) == [], "assembly ribbon page %s at 1366 px: no label is cut" % a.ribbon.tabText(i))
print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")); sys.stdout.flush(); os._exit(1 if FAILS else 0)
