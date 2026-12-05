"""The Document block of the Workbench (dev_addons/workbench/wb_tools.py DocumentAdapter, dev_addons/documents/dc_tab.py block mode) in the real program window: a block opens the
Documents tab on its own .opdoc, opening is not a change, typing is read back into the project (the cell goes from 'incomplete' to ok), the project file holds the document, Save
writes into the block, a document or a PDF opened in the tab REPLACES what is in the block (after asking) and never asks for a file name, Save as writes a copy and leaves the block
alone, an .opdoc file can be imported (a file that is not a Documents file is refused in plain words), exporting twice makes two files that open on their own, and rename / delete /
a switched-off add-on work.
python test_wb_document.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import json
import os
import shutil
import sys
import tempfile
import zipfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
for n in ("workbench", "documents"):
    shutil.copytree(os.path.join(HERE, "dev_addons", n), os.path.join(DEV, n), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

try:
    import pymupdf
except ImportError:
    print("test_wb_document skipped: PyMuPDF (pymupdf) is not installed")
    sys.exit(0)

from PyQt6.QtWidgets import QApplication, QMessageBox
MSGS = []
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
import addons
import ext
addons.startup()
addons.register_extensions(ext)

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


import dc_file as F
import dc_model as M
import dc_tab
import gpd_app
import recent
import wb_import
import wb_nodes
import wb_project as wp
import wb_tab
import wb_tools
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
T = tempfile.mkdtemp(prefix="opara_wbdoc_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)
P = W.project

ASK = {"replace": True, "asked": [], "save_to": None}
SAVE_ASKED = []


def ask_replace(self, p):
    ASK["asked"].append(os.path.basename(p))
    return ASK["replace"]


def ask_save_path(self, default):
    SAVE_ASKED.append(default)
    return ASK["save_to"]


dc_tab.DocumentsTab.ask_replace = ask_replace
dc_tab.DocumentsTab.ask_save_path = ask_save_path


def stamp(nid):
    return P.cell(nid, "document")["stamp"]


def text_of(w):
    return w.qdoc.toPlainText().strip()


def type_text(w, s):
    w.edit.moveCursor(w.edit.textCursor().MoveOperation.End)
    w.edit.textCursor().insertText(s)


def make_pdf(path, words):
    d = pymupdf.open()
    pg = d.new_page()
    pg.insert_text((72, 100), "A Short Report", fontsize=22, fontname="hebo")
    pg.insert_text((72, 140), words, fontsize=11, fontname="helv")
    d.save(path)
    d.close()


def make_opdoc(path, words):
    doc = M.new_document("Made elsewhere")
    doc["blocks"] = [M.new_block(doc, "paragraph", words)]
    F.save(path, doc, {})


def slot_doc(node):
    """The document that the block holds, read from the bytes in the project."""
    f = os.path.join(T, "peek.opdoc")
    wp.unpack_file(node.data["file"], T, "peek.opdoc")
    return F.load(f).doc


# ---------------------------------------------------------------------------------------------------------------------------------- the block
ok(isinstance(W, wb_tab.WorkbenchTab), "the program opened a Workbench at the start")
ok(wb_nodes.adapter_for("document") is not None and "document" not in wb_nodes.check_kinds(), "the Workbench has a Document block (it is not listed as 'not wired in')")
ok(wb_nodes.availability(W, "document")[0], "the toolbox offers it")
ok(wp.spec_of("document").standalone == ".opdoc" and wp.spec_of("document").group == "Component Tools", "it is a Component Tool saved on its own as .opdoc")
ok(not wb_nodes.adapter_for("document").folder, "its document is one file")

n = W.add_block("document", 60, 60, title="My notes")
ok(not n.data.get("file"), "a new block holds nothing yet")
ok(P.status(n.id, "document") == wp.INCOMPLETE, f"and says incomplete ({P.status(n.id, 'document')})")
s0 = stamp(n.id)
w = W.open_cell(n.id, "document")
ok(w is not None and shell.tabs.indexOf(w) >= 0 and isinstance(w, dc_tab.DocumentsTab), "double-click opens the Documents tab")
ok(W.editor_of(n.id) is w and w in shell.dependents(W), "the workbench knows it, and the program closes it with the workbench")
f = W.node_state[n.id]["file"]
ok(f.startswith(W.workspace) and os.path.basename(f) == "My notes.opdoc" and os.path.isfile(f), f"its document is in the project's workspace, named after the block ({os.path.basename(f)})")
ok(w.block_file == f and w.path == f, "and the tab works on that file")
ok(not any(os.path.abspath(i["path"]) == os.path.abspath(f) for i in recent.items()), "it is not in the recent list")
tabs, cur = shell.session_tabs()
ok(all(t["path"] != os.path.abspath(f) for t in tabs), "nor in the session")
ok(W.open_cell(n.id, "document") is w, "a second double-click shows the same tab")
ok(W.sync_editors() == [] and stamp(n.id) == s0, "opening it is not a change")
ok(not w.is_dirty() and P.status(n.id, "document") == wp.INCOMPLETE, "the tab is not 'unsaved', and the cell is still incomplete: nothing was written in it")

type_text(w, "Notes on the bracket")
ok(w.is_dirty(), "after typing it is unsaved")
ch = W.sync_editors()
ok(ch == [n.id] and stamp(n.id) == s0 + 1, f"the project reads it back and the cell changed ({ch})")
ok(bool(n.data.get("file")) and P.status(n.id, "document") == wp.OK, f"the block holds the document and is ready: ok ({P.status(n.id, 'document')})")
ok(not w.is_dirty(), "reading it back saved it in the workspace")
ok("Notes on the bracket" in M.document_text(slot_doc(n)), "what the block holds is what was typed")
ok(W.sync_editors() == [] and stamp(n.id) == s0 + 1, "the same state again is not a change")

# Save in the tab writes into the block (no file name asked)
type_text(w, " and the hinge")
SAVE_ASKED.clear()
ok(w.save() and SAVE_ASKED == [] and w.path == f, "Save writes the block's file and asks for no file name")
ok(W.sync_editors() == [n.id] and "the hinge" in M.document_text(slot_doc(n)), "and the project takes it")

# ---------------------------------------------------------------------------------------------------------------------------------- Save as is a copy
copy_to = os.path.join(T, "copy of notes.opdoc")
ASK["save_to"] = copy_to
s1 = stamp(n.id)
ok(w.save(as_new=True) and os.path.isfile(copy_to), "Save as writes a copy where the person says")
ok(w.path == f and w.block_file == f and not w.is_dirty(), "the tab is still on the block's file")
ok("Notes on the bracket" in M.document_text(F.load(copy_to).doc), "the copy is the document")
ok(W.sync_editors() == [] and stamp(n.id) == s1, "and the block is not changed by it")
ASK["save_to"] = None
ok(not w.save(as_new=True) and w.path == f, "cancelling the file name leaves everything as it was")

# ---------------------------------------------------------------------------------------------------------------------------------- an .opdoc or a PDF opened in the tab replaces the block's document
other = os.path.join(T, "other.opdoc")
make_opdoc(other, "A page from somewhere else")
ASK["replace"] = False
ASK["asked"].clear()
w.open_in_tab(other)
ok(ASK["asked"] == ["other.opdoc"] and "bracket" in text_of(w) and "somewhere else" not in text_of(w), "opening another document asks first, and 'No' leaves the block's document alone")
ASK["replace"] = True
s2 = stamp(n.id)
SAVE_ASKED.clear()
w.open_in_tab(other)
ok("somewhere else" in text_of(w) and "bracket" not in text_of(w), "'Yes' puts the other document in the tab")
ok(w.path == f and w.is_dirty(), "it is the block's now (not saved over the file it came from, and unsaved in the block)")
ok(M.document_text(F.load(other).doc) == "A page from somewhere else", "the file it came from is untouched")
ok(W.sync_editors() == [n.id] and stamp(n.id) == s2 + 1 and SAVE_ASKED == [], "the project takes it without asking for a file name")
ok("somewhere else" in M.document_text(slot_doc(n)), "the block holds the other document now")

pdf = os.path.join(T, "report.pdf")
make_pdf(pdf, "The first paragraph says that distance can be read from a picture.")
ASK["asked"].clear()
s3 = stamp(n.id)
# (the ribbon's Read a PDF button asks for the file, then calls open_in_tab)
w.ask_pdf_in = lambda: pdf
w.import_dialog()
ok(ASK["asked"] == ["report.pdf"], "reading a PDF into a block that has something in it asks first")
ok("A Short Report" in text_of(w) and w.doc["source"]["kind"] == "pdf" and w.original, "the PDF is read into the tab, with its import check")
ok(w.path == f and w.is_dirty(), "the block's file is the document's file, unsaved (a PDF read in is never saved over the PDF)")
SAVE_ASKED.clear()
ok(W.sync_editors() == [n.id] and SAVE_ASKED == [] and stamp(n.id) == s3 + 1, "the project saves it into the block without asking for a file name")
d = slot_doc(n)
ok(d["source"]["kind"] == "pdf" and "A Short Report" in M.document_text(d), "the block holds the document made from the PDF")
ok(os.path.getsize(pdf) > 0 and zipfile.is_zipfile(f) and "original.pdf" in zipfile.ZipFile(f).namelist(), "and the PDF it was read from is kept in it (for the import check)")

# a PDF that is not one says so and leaves the block alone
junk = os.path.join(T, "junk.opdoc")
open(junk, "wb").write(b"this is not a zip")
w.problems = []
w.problem = lambda title, text: w.problems.append((title, text))
before = text_of(w)
w.open_in_tab(junk)
ok(bool(w.problems) and text_of(w) == before and not w.is_dirty(), "a file that cannot be read says so in plain words and leaves the document alone")

# ---------------------------------------------------------------------------------------------------------------------------------- the project file, and back
f1 = os.path.join(T, "docs.opara")
import PyQt6.QtWidgets as qw
qw.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (f1, ""))
ok(W.save(True) and os.path.isfile(f1), "Save writes the project")
raw = json.load(open(f1))
byk = {x["kind"]: x for x in raw["nodes"]}
ok(bool(byk["document"]["data"].get("file")), "the .opara file holds the document inside it")
ok(not P.is_dirty(), "saved: not changed")
ok(shell.close_tab(shell.tabs.indexOf(w)) and W.editor_of(n.id) is None, "the Documents tab closes")
ok(all(os.path.abspath(p) not in [os.path.abspath(x["path"]) for x in recent.items()] for p in shell.closed), "it is not in Window > Reopen closed tab or recent")

shell.tabs.setCurrentWidget(W)
W.load(f1)
P = W.project
n = [x for x in P.nodes.values() if x.kind == "document"][0]
ok(P.path == f1 and not P.is_dirty() and W.node_state == {}, "a project that was just opened is not changed, and no editor state is left over")
ok(P.status(n.id, "document") == wp.OK, "the block is ok after opening the file (nothing computed)")
s4 = stamp(n.id)
w = W.open_cell(n.id, "document")
ok(w is not None and "A Short Report" in text_of(w) and w.doc["source"]["kind"] == "pdf", "the document comes back as it was, with its import check")
ok(not w.is_dirty() and W.sync_editors() == [] and stamp(n.id) == s4, "and opening it is still not a change")
type_text(w, " Second edit.")
ok(W.sync_editors() == [n.id] and stamp(n.id) == s4 + 1, "a second edit is read back again (the stamp moves on)")

# ---------------------------------------------------------------------------------------------------------------------------------- rename, export
P.rename_node(n.id, "Report")
old_file = W.node_state[n.id]["file"]
shell.close_tab(shell.tabs.indexOf(W.editor_of(n.id)))
w = W.open_cell(n.id, "document")
ok(not os.path.exists(old_file) and os.path.basename(W.node_state[n.id]["file"]) == "Report.opdoc", f"after a rename the file follows the name ({os.path.basename(W.node_state[n.id]['file'])})")
ok("Second edit." in text_of(w) and w.block_file == W.node_state[n.id]["file"], "with its content, and the tab works on the new file")

out = os.path.join(T, "out")
os.makedirs(out)
ad = wb_nodes.adapter_for("document")
type_text(w, " Third.")
p1 = ad.export(W, n, out)
p2 = ad.export(W, n, out)
ok(p1 != p2 and p1.endswith(".opdoc") and p2.endswith(".opdoc") and os.path.isfile(p1) and os.path.isfile(p2), f"exporting twice makes two documents, never overwrites ({os.path.basename(p1)}, {os.path.basename(p2)})")
ok("Third." in M.document_text(F.load(p1).doc), "the export has what is in the tab (it is read back first)")
w2 = shell.new_addon_tab("documents", p1)
ok(w2 is not None and "Third." in text_of(w2) and w2.block_file is None and w2.path == p1, "the exported document opens in the Documents tab by itself (not as a block)")
if w2 is not None:
    shell.close_tab(shell.tabs.indexOf(w2))

# an empty block refuses to export
ne = W.add_block("document", 60, 300, title="Empty")
try:
    ad.export(W, ne, out)
    refused = False
except ValueError as ex:
    refused = "nothing in it" in str(ex)
ok(refused, "an empty block cannot be exported (it says why)")

# ---------------------------------------------------------------------------------------------------------------------------------- importing an .opdoc
before = len(P.nodes)
nodes_in, notes = wb_import.import_item(W, other)
ok(len(nodes_in) == 1 and nodes_in[0].kind == "document" and nodes_in[0].title == "other", f"an .opdoc file becomes a Document block named after the file ({[x.kind for x in nodes_in]})")
ok(P.status(nodes_in[0].id, "document") == wp.OK and "somewhere else" in M.document_text(slot_doc(nodes_in[0])), "ready, with the document inside")
ok(M.document_text(F.load(other).doc) == "A page from somewhere else", "and the file is not touched")
wi = W.open_cell(nodes_in[0].id, "document")
ok(wi is not None and "somewhere else" in text_of(wi), "it opens in the Documents tab")
nf = os.path.join(T, "notazip.opdoc")
open(nf, "wb").write(b"{\"format\": \"openpara-document\"}")
nj = os.path.join(T, "wrong.opdoc")
with zipfile.ZipFile(nj, "w") as z:
    z.writestr("document.json", json.dumps({"format": "openpara-sheet"}))
nz = os.path.join(T, "nodoc.opdoc")
with zipfile.ZipFile(nz, "w") as z:
    z.writestr("readme.txt", "hello")
for bad, why in ((nf, "plain text"), (nj, "another kind of document"), (nz, "a zip with no document.json")):
    n_before = len(P.nodes)
    try:
        wb_import.import_item(W, bad)
        said = ""
    except wb_import.ImportProblem as ex:
        said = str(ex)
    ok("cannot be imported: it is not a" in said and len(P.nodes) == n_before, f"{why} is refused in plain words and adds no block ({said[:90]})")
ok(wb_import.what_is(other) == ("tool", "document"), "the import knows .opdoc as a Document")

# ---------------------------------------------------------------------------------------------------------------------------------- delete, add-on off
nd = n
wd = W.editor_of(nd.id)
ok(wd is not None, "(the document tab is open)")
W.scene.clearSelection()
sel = [it for it in W.scene.items() if hasattr(it, "nid") and it.nid == nd.id]
ok(bool(sel), "(the block is on the schematic)")
sel[0].setSelected(True)
type_text(wd, " unsaved")
ok(wd.is_dirty(), "(the document has unsaved changes)")
ok(W.delete_selected() == 1, "Delete removes the block")
ok(nd.id not in P.nodes and shell.tabs.indexOf(wd) < 0 and nd.id not in W.node_state, "and closes its tab without asking about it, and forgets its state")

real = addons.tab_kinds
addons.tab_kinds = lambda: {k: v for k, v in real().items() if k != "documents"}
okk, why = wb_nodes.availability(W, "document")
ok(not okk and "Documents" in why, f"with the Documents add-on switched off the block says so ({why[:80]})")
nn = [x for x in P.nodes.values() if x.kind == "document"][0]
ok(W.open_cell(nn.id, "document") is None, "and does not open")
addons.tab_kinds = real

print("FAILED: " + "; ".join(FAILS) if FAILS else "document block: all passed")
sys.exit(1 if FAILS else 0)
