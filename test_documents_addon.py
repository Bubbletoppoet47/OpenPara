"""Documents as a development add-on: it is found from its folder (manifest only, no core file knows it), opens in the program window as a document tab
(File > New, Open on .opdoc), shows the unsaved star, saves through the program's Save / Save As, reads a PDF into a tab of its own, closes cleanly, and uses nothing
outside its folder except the program's shared modules.  (The PDF editor add-on is not touched: it keeps .pdf.)"""
import json
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "dev_addons", "documents")
DEV = tempfile.mkdtemp(prefix="opara_dev_")
shutil.copytree(SRC, os.path.join(DEV, "documents"), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "partgen"))
import addons
import ext

try:
    import pymupdf
except ImportError:
    pymupdf = None

addons.startup()
addons.register_extensions(ext)
assert addons.is_dev("documents") and addons.is_active("documents") and "documents" in addons.known(), "the folder is found as a development add-on"
assert not addons.load_errors().get("documents"), addons.load_errors()
spec = addons.tab_kinds()["documents"]
assert (spec["label"], spec["short"], spec["module"], spec["factory"]) == ("Document", "Doc", "dc_tab", "make_tab") and spec["file_types"] == [".opdoc"], spec
assert spec["args"] == ["path"] and spec["set_host"] is True and addons.status("documents") == "installed"
man = json.load(open(os.path.join(SRC, "addon.json")))
assert man["status"] == "workshopping" and man["name"] == "Documents"
assert ".pdf" not in spec["file_types"], "the PDF editor keeps .pdf"
assert ".pdf" in addons.tab_kinds()["pdfeditor"]["file_types"] if "pdfeditor" in addons.tab_kinds() else True

# nothing outside the add-on folder was needed: no core file mentions it (the add-on stays removable)
core_hits = []
for fn in os.listdir(HERE):
    if fn.endswith(".py") and not fn.startswith("test_"):
        text = open(os.path.join(HERE, fn), encoding="utf-8", errors="ignore").read()
        if "dc_tab" in text or "dev_addons/documents" in text or "opdoc" in text:
            core_hits.append(fn)
assert core_hits == [], core_hits

import gpd_app
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox

app = QApplication([])
asked = []
QMessageBox.question = staticmethod(lambda *a, **k: (asked.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Discard)[1])
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
shell = type("Shell", (*ext.SHELL_MIXINS, gpd_app.AppShell), {})()
shell.show()
app.processEvents()

w = shell.new_addon_tab("documents")
assert w is not None and w.kind == "documents" and w.host is shell and w.path is None
assert shell.tabs.tabText(shell.tabs.count() - 1) == "Document"
w.edit.setFocus()
w.edit.textCursor().insertText("Loads for the roof")
assert w.is_dirty()
shell.refresh_titles()
assert shell.tabs.tabText(shell.tabs.count() - 1) == "Document *"                         # the program's own tab strip shows the unsaved star
f = os.path.join(UD, "loads.opdoc")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (f, ""))
assert shell.save_widget(w, True) is True and os.path.isfile(f) and w.path == f and not w.is_dirty()
assert shell.tabs.tabText(shell.tabs.count() - 1) == "loads.opdoc"
n = shell.tabs.count()
assert shell.open_path(f) is w and shell.tabs.count() == n                               # the same file opens the tab that already has it

shutil.copy(f, os.path.join(UD, "copy.opdoc"))
w2 = shell.open_path(os.path.join(UD, "copy.opdoc"))
assert w2 is not w and w2.kind == "documents" and "Loads for the roof" in w2.qdoc.toPlainText() and shell.tabs.count() == n + 1

if pymupdf is not None:                                                                  # a PDF is read into a tab of its own, unsaved
    src = os.path.join(UD, "handout.pdf")
    d = pymupdf.open()
    pg = d.new_page()
    pg.insert_text((72, 100), "Handout", fontsize=22, fontname="hebo")
    pg.insert_text((72, 140), "The beam carries the snow load to the posts.", fontsize=11, fontname="helv")
    d.save(src)
    d.close()
    w.open_in_tab(src)                                                                   # w has a file already: the PDF goes to a new tab
    assert shell.tabs.count() == n + 2
    w3 = shell.tabs.widget(shell.tabs.count() - 1)
    assert w3.kind == "documents" and w3.path is None and w3.is_dirty() and "snow load" in w3.qdoc.toPlainText() and w3.doc["source"]["kind"] == "pdf"
    shell.refresh_titles()
    assert shell.tabs.tabText(shell.tabs.count() - 1) == "handout *"
    asked.clear()
    assert shell.close_tab(shell.tabs.indexOf(w3)) and len(asked) == 1                    # unsaved: closing asks (here: Discard)

w2.edit.textCursor().insertText(" and more")                                              # unsaved changes: closing asks
asked.clear()
assert shell.close_tab(shell.tabs.indexOf(w2)) and len(asked) == 1
w4 = shell.open_path(os.path.join(UD, "copy.opdoc"))
w4.edit.setFocus()
assert shell.close_tab(shell.tabs.indexOf(w4))                                           # clean: closes without asking
print("OK test_documents_addon")
os._exit(0)
