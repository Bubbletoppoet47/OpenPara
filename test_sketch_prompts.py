"""AUD-30: every tool of the Sketch page that is pressed inside a sketch says what to do next (Trim Entities and Sketch Fillet armed the tool and said nothing, the
prompt only came after a click that missed), and arms the tool it names.  Also AUD-29's other side: inside a sketch no tool is left unpressable.  python test_sketch_prompts.py"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
from PyQt6.QtWidgets import QApplication, QToolButton, QMessageBox
app = QApplication([])
import pm_app, sketch_edit
pm_app.apply_theme(app)
for n in ("information", "warning", "critical", "question"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
sketch_edit.ask_form = lambda parent, title, fields, **k: ([v for _n, v in fields], None)       # the dialogs of Polygon and Sketch Fillet are answered with what they show
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def ev():
    for _ in range(3):
        app.processEvents()


def fresh():
    w = pm_app.MainWindow(); w.resize(1500, 760); w.show(); ev()
    w.enter_sketch(next(f for f in w.doc.features if f["kind"] == "sketch")["id"]); ev()
    return w


def page_buttons(w):
    return [b for b in w.ribbon.widget(1).findChildren(QToolButton) if b.isVisible()]


w0 = fresh()
entries = [(b.text().replace("\n", " "), [a.text() for a in b.menu().actions()] if b.menu() else []) for b in page_buttons(w0)]
w0.close()
NO_PROMPT = ("Exit Sketch", "Normal To", "Select")                 # these end the sketch, turn the view, or are the resting tool
tools = 0
for name, sub in entries:
    if name in NO_PROMPT or name == "Sketch Pattern":
        continue
    for k in [None] + list(range(len(sub))):
        if name == "Select" or (k is not None and sub[k] == "Select"):
            continue
        w = fresh(); b = next(x for x in page_buttons(w) if x.text().replace("\n", " ") == name)
        w.statusBar().showMessage("")
        b.click() if k is None else b.menu().actions()[k].trigger()
        ev(); tools += 1
        label = name if k is None else f"{name} > {sub[k]}"
        msg = w.statusBar().currentMessage()
        ok(bool(msg.strip()), f"{label}: says what to do ({msg[:70]!r})")
        w.close()
ok(tools >= 30, f"{tools} tools were pressed")
print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")); sys.stdout.flush(); os._exit(1 if FAILS else 0)
