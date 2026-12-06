import faulthandler; faulthandler.dump_traceback_later(120, exit=True)
"""The window of the LiDAR network's diagnostic (TRN-14): the report as read-only monospaced text, Copy all (the clipboard holds all of it), Save as (the person chooses the file; the whole text is
written there as UTF-8; cancelling writes nothing; a place that cannot be written says so in the window and raises nothing; a name with no extension gets .txt) and the name it suggests.
The button of the Trainer that opens it is in test_trainer_lidar_qt.py.
python test_lidar_diag_qt.py"""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
sys.path.insert(0, os.path.join(ADD, "trainer"))
from PyQt6.QtWidgets import QApplication, QFileDialog, QPlainTextEdit
app = QApplication([])
import lidar_diag_dialog as ldd

TMP = tempfile.mkdtemp()
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


TEXT = "LiDAR network diagnostic\nmade 2026-12-06 01:00\n\n== key numbers ==\n  held-out median error 16.3 % (60 % within 20 %), bias -2.1 %\n  Zürich-Ø: ±5 m\n" + "\n".join(f"  row {k}" for k in range(300)) + "\n"
dlg = ldd.LidarDiagnosticDialog(None, TEXT, model_path=os.path.join(TMP, "lidar_t_2026-12-06_0100.oplm"))
dlg.show(); app.processEvents()
ok(isinstance(dlg.view, QPlainTextEdit) and dlg.view.isReadOnly() and dlg.view.toPlainText() == TEXT, "the text is shown as it is, and cannot be edited")
ok(dlg.view.lineWrapMode() == QPlainTextEdit.LineWrapMode.NoWrap, "a long line of a table is not wrapped (it would break the columns)")
ok("lidar_t_2026-12-06_0100.oplm" in dlg.windowTitle(), f"the title names the network's file: {dlg.windowTitle()}")
ok(dlg.copy_btn.text() == "Copy all" and dlg.save_btn.text() == "Save as...", "the buttons are Copy all and Save as...")
ok(ldd.suggested_name("/x/y/lidar_t_2026-12-06_0100.oplm") == "lidar_t_2026-12-06_0100_diagnostic.txt" and ldd.suggested_name(None) == "lidar_diagnostic.txt" and ldd.suggested_name("") == "lidar_diagnostic.txt", "the file name offered is the model file's name and _diagnostic.txt")

QApplication.clipboard().setText("old")
dlg.copy_btn.click(); app.processEvents()
ok(QApplication.clipboard().text() == TEXT, "Copy all puts the whole report on the clipboard, every line of it")
ok(dlg.note.text() == f"Copied {len(TEXT.splitlines()):,} lines to the clipboard.", f"and says so: {dlg.note.text()}")

# Save as: the person chooses the file
asked = []
real = QFileDialog.getSaveFileName
target = os.path.join(TMP, "for the report", "diag.txt")
os.makedirs(os.path.dirname(target))
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (asked.append(a), (target, ""))[1])
dlg.save_btn.click(); app.processEvents()
QFileDialog.getSaveFileName = real
ok(len(asked) == 1 and os.path.basename(asked[0][2]) == "lidar_t_2026-12-06_0100_diagnostic.txt" and "Text file (*.txt)" in asked[0][3], f"Save as asks where, offering the suggested name and text files: {os.path.basename(asked[0][2])!r}")
ok(os.path.isfile(target) and open(target, "rb").read() == TEXT.encode("utf-8"), "the file the person chose holds the whole report, as UTF-8 text with the same lines")
ok(dlg.note.text() == f"Saved {len(TEXT.splitlines()):,} lines to {target}", f"the window says where it was saved: {dlg.note.text()}")

# cancel writes nothing
dlg._pick_path = lambda: ""
before = dlg.note.text()
ok(dlg.save_as() is None and dlg.note.text() == before and sorted(os.listdir(os.path.dirname(target))) == ["diag.txt"], "cancelling the file dialog writes nothing and changes nothing")

# a name with no extension gets .txt; an existing file is replaced by the new text
plain = os.path.join(TMP, "for the report", "no_extension")
dlg._pick_path = lambda: plain
ok(dlg.save_as() == plain + ".txt" and open(plain + ".txt", encoding="utf-8").read() == TEXT, "a name with no extension is saved with .txt")
open(target, "w").write("old file")
dlg._pick_path = lambda: target
ok(dlg.save_as() == target and open(target, encoding="utf-8").read() == TEXT, "saving over a file replaces it")

# a place that cannot be written says so and raises nothing
bad = os.path.join(TMP, "no_such_folder", "x.txt")
dlg._pick_path = lambda: bad
got = dlg.save_as()
ok(got is None and dlg.note.text().startswith("Could not save: ") and not os.path.exists(bad), f"a folder that is not there: nothing is written and the window says why: {dlg.note.text()[:60]}")
adir = os.path.join(TMP, "adir.txt")
os.makedirs(adir)
ok(dlg.save_as(adir) is None and dlg.note.text().startswith("Could not save: "), "a folder given as the file: could not save, no exception")
ok(dlg.save_as(target) == target and dlg.note.text().startswith("Saved "), "a path given directly is used without asking")

# the real file dialog's answer is used, and a dialog with no text is still a window
dlg2 = ldd.LidarDiagnosticDialog(None, "", model_path=None)
ok(dlg2.view.toPlainText() == "" and dlg2.windowTitle() == "LiDAR network diagnostic" and "0 lines" in dlg2.findChildren(type(dlg2.note))[0].text(), "no text: an empty window that still opens")
dlg.close(); dlg2.close()
shutil.rmtree(TMP, ignore_errors=True)
print("FAILED: " + "; ".join(FAILS) if FAILS else "lidar diagnostic window: all passed")
sys.exit(1 if FAILS else 0)
