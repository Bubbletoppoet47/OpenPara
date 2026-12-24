"""Drawings (dev add-on drawings): what a dimension says (DRW-7) - the Decimals of the document (Auto, or 0..5 with the zeros kept) and of one dimension (its own wins), the text a person
types over a measurement (shown as typed, the model's value stays), Reset to measured, the Details and the dialog that edit them, one undo step each, the file (old files open as before,
damaged values go), the units, and the PDF (the typed text is text in it).   python test_dr_dimtext.py"""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import json
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "dev_addons", "drawings"), os.path.join(HERE, "dev_addons", "workbench"), os.path.join(HERE, "shared"), HERE]
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

app = QApplication([])
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests_support"))
import sign_font
sign_font.give()                                         # (the windowless platform on Windows has no font with the diameter sign; the real one has)
import pm_app
pm_app.apply_theme(app)
import dr_annot as A
import dr_model as M
import dr_panels as PN
import dr_render as R
import dr_tab as T

T.DrawingTab.ASK_SHEET = False
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def settle():
    for _ in range(3):
        app.processEvents()


def plate(w, h):
    import pm_model as pm
    import sk_tools as sk
    d = pm.Document()
    d.params = {"H": "10"}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    rc = sk.add_rect_corner(m, (0, 0), (w, h))
    m.add_con("dim_h", [("ln", rc["lns"][0])], value=float(w))
    m.add_con("dim_v", [("ln", rc["lns"][1])], value=float(h))
    m.add_circle(m.add_point(w / 2.0, h / 2.0), 8.0)
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    return json.loads(d.to_json())


tmp = tempfile.mkdtemp(prefix="dr_dimtext_")

# ---------------------------------------------------------------------------------------------------------------------------- the text of a dimension (no window)
d = M.Drawing()
mid = d.add_model("Plate", "part", plate(250.04, 60), src="n1")
v = d.add_view(mid, "Top", (150, 110), scale=0.5)
pr = d.projection(v)
top = A.pick(pr, (125.0, 60.0), 0.5)
dm = d.add_dim(v["id"], [top], "linear", "h")
circ = A.pick(pr, (125.02 + 8.0, 30.0), 0.5)
dd = d.add_dim(v["id"], [circ], "diameter")
ok(abs(A.value(dm) - 250.04) < 1e-6, "the plate is 250.04 long")
ok(A.text(dm, R.default_fmt) == "250", "Auto shows four significant digits: 250.04 reads '250' (the rounding that was wrong)")
ok(A.text(dd) == "⌀16", "a diameter reads as before")
ok(A.text(dm, None, 2) == "250.04" and A.text(dm, None, 0) == "250" and A.text(dm, None, 5) == "250.04000", "the document's decimals: the zeros are kept")
ok(A.text(dd, None, 1) == "⌀16.0" and A.text(dm, None, 3) == "250.040", "also on a diameter, and 3 decimals")
dm["dec"] = 1
ok(A.text(dm, None, 4) == "250.0", "the dimension's own decimals win over the document's")
dm.pop("dec")
ok(A.text(dm, lambda mm: "<%s>" % mm) == "<250.04>", "Auto uses the program's way of writing a length (fmt)")
ok(A.text(dm, None, 2, lambda mm: mm / 25.4) == "9.84" and A.text(dm, lambda mm: "x", 2, lambda mm: mm / 25.4) == "9.84", "fixed decimals are of the units of the program (to_disp)")
ang = {"type": "angle", "refs": [], "dec": None}
ok(A.fixed(30.0, 2) == "30.00" and A.fixed(-0.001, 2) == "0.00" and A.fixed(2.5, 0) in ("2", "3"), "fixed(): zeros kept, never '-0.00'")

d.set_dim(dm["id"], text="250.04 REF")
ok(A.text(dm, None, 2) == "250.04 REF" and abs(A.value(dm) - 250.04) < 1e-6, "typed text is shown as typed, and the value is still the model's")
ok(A.measured_text(dm, None, 2) == "250.04" and A.measured_text(dm, R.default_fmt) == "250", "measured_text ignores the typed text")
d.set_dim(dm["id"], text=None)
ok("text" not in dm and A.text(dm, R.default_fmt) == "250", "None: it says what it measures again")
d.set_dim(dm["id"], text="  12  ")
ok(dm["text"] == "12", "the typed text is trimmed")
d.set_dim(dm["id"], text="   ")
ok("text" not in dm, "blank: it measures again")
d.set_dim(dm["id"], dec=2)
ok(dm["dec"] == 2 and "text" not in dm and A.text(dm) == "250.04", "dec only: the text is left alone")
d.set_dim(dm["id"], text="A", dec=None)
ok(dm["text"] == "A" and "dec" not in dm, "both at once; dec None: the document's again")
d.set_dim(dm["id"], text=None)
for bad in (6, -1, 1.5, "x"):
    try:
        d.set_dim(dm["id"], dec=bad)
        ok(False, f"decimals {bad!r} are refused")
    except M.DrawingError:
        ok(True, f"decimals {bad!r} are refused")
ok(d.set_decimals("3") == 3 and d.decimals == 3, "the document's decimals (a number as text too)")
try:
    d.set_decimals(7)
    ok(False, "7 decimals of the document are refused")
except M.DrawingError:
    ok(d.decimals == 3, "7 decimals of the document are refused")
try:
    d.set_dim(d.notes[0]["id"] if d.notes else "n99", text="x")
    ok(False, "a thing that is not a dimension cannot be given text")
except M.DrawingError:
    ok(True, "a thing that is not a dimension cannot be given text")
d.set_decimals(None)

# ---------------------------------------------------------------------------------------------------------------------------- the file
d.set_decimals(2)
d.set_dim(dm["id"], text="250.04 +0.1/-0.0", dec=3)
snap = d.snapshot()
d2 = M.Drawing.from_json(d.to_json())
ok(d2.decimals == 2 and d2.dims[0]["text"] == "250.04 +0.1/-0.0" and d2.dims[0]["dec"] == 3, "the document's decimals, the typed text and the dimension's decimals are in the file")
d.set_decimals(None)
d.set_dim(dm["id"], text=None, dec=None)
d.restore(snap)
ok(d.decimals == 2 and d.dims[0]["text"] == "250.04 +0.1/-0.0", "undo (snapshot) brings them back")
old = json.loads(M.Drawing.from_json(d.to_json()).to_json())
old.pop("decimals")
for a in old["dims"]:
    a.pop("text", None)
    a.pop("dec", None)
d3 = M.Drawing.from_json(json.dumps(old))
ok(d3.decimals is None and A.text(d3.dims[0], R.default_fmt) == "250", "a drawing from before opens as Auto, saying what it measured")
bad = json.loads(d.to_json())
bad["decimals"] = 99
bad["dims"][0]["dec"] = "zz"
bad["dims"][1]["text"] = 5
bad["dims"][1]["dec"] = 17
d4 = M.Drawing.from_json(json.dumps(bad))
ok(d4.decimals is None and "dec" not in d4.dims[0] and "text" not in d4.dims[1] and "dec" not in d4.dims[1], "damaged values go; the dimensions stay")
d.set_decimals(None)
d.set_dim(dm["id"], text=None, dec=None)

# ---------------------------------------------------------------------------------------------------------------------------- the window
t = T.DrawingTab()
t.resize(1250, 800)
t.show()
settle()
cv, out = t.canvas, t.outline
t.d.set_show_units(False)                 # (this test is about decimals; the unit after a length is in test_dr_convert.py)
mid = t.d.add_model("Plate", "part", plate(250.04, 60), src="n1")
v = t.d.add_view(mid, "Top", (150, 110), scale=0.5)
t.commit("view")
pr = t.d.projection(v)
dm_id = t.d.add_dim(v["id"], [A.pick(pr, (125.0, 60.0), 0.5)], "linear", "h")["id"]
t.d.place_annot(dm_id, (150, 150))
dd_id = t.d.add_dim(v["id"], [A.pick(pr, (125.02 + 8.0, 30.0), 0.5)], "diameter")["id"]
t.d.place_annot(dd_id, (190, 130))
t.commit("dim")
DM = lambda: t.d.annot(dm_id)                                      # (undo makes new objects: a dimension is asked for again each time)
DD = lambda: t.d.annot(dd_id)
cv.fit()
settle()
at = lambda x, y: cv.to_screen(x, y).toPoint()
S = lambda p: (v["origin"][0] + v["scale"] * p[0], v["origin"][1] + v["scale"] * p[1])
cv.set_selected_annot(dm_id)
settle()
ok(out.details.currentIndex() == 4 and out.a_value.text() == "250", "the Details of the dimension say '250' (Auto)")
ok(not out.a_ovr.isVisibleTo(out) and out.a_dec.currentData() is None and out.a_dec.itemText(0) == "Document setting (Auto)", "no typed text yet; its decimals are the document's (Auto)")

# the document's decimals: the Sheet details
n0 = len(t.undo_stack)
out.tree.setCurrentItem(out.tree.topLevelItem(0))
settle()
ok(out.cur_kind == "sheet" and out.details.currentIndex() == 1 and out.sh_dec.currentData() is None, "the Sheet details have Decimals: Auto")
out.sh_dec.setCurrentIndex(out.sh_dec.findData(2))
out.sh_dec.activated.emit(out.sh_dec.currentIndex())
settle()
ok(t.d.decimals == 2 and len(t.undo_stack) == n0 + 1 and cv.r.text_of(DM()) == "250.04" and cv.r.text_of(DD()) == "⌀16.00", "2 decimals: every dimension follows, one step to undo")
out.sh_dec.activated.emit(out.sh_dec.currentIndex())
settle()
ok(len(t.undo_stack) == n0 + 1, "the same again is nothing to undo")
t.do_undo()
settle()
ok(t.d.decimals is None and cv.r.text_of(DM()) == "250", "undo: Auto again")
t.do_redo()
settle()
ok(t.d.decimals == 2 and cv.r.text_of(DM()) == "250.04", "redo")

# the dimension's own decimals
cv.set_selected_annot(dm_id)
settle()
ok(out.a_value.text() == "250.04" and out.a_dec.itemText(0) == "Document setting (2)", "the dimension's Details follow the document: 250.04, 'Document setting (2)'")
n1 = len(t.undo_stack)
out.a_dec.setCurrentIndex(out.a_dec.findData(0))
out.a_dec.activated.emit(out.a_dec.currentIndex())
settle()
ok(DM()["dec"] == 0 and cv.r.text_of(DM()) == "250" and cv.r.text_of(DD()) == "⌀16.00" and len(t.undo_stack) == n1 + 1, "its own decimals (0) win over the document's (2); the other dimension keeps the document's")
out.a_dec.setCurrentIndex(0)
out.a_dec.activated.emit(0)
settle()
ok("dec" not in DM() and cv.r.text_of(DM()) == "250.04", "'Document setting' gives them up")

# typing over the measurement
n2 = len(t.undo_stack)
out.a_value.setText("250.04 REF")
out.a_value.editingFinished.emit()
settle()
ok(DM()["text"] == "250.04 REF" and cv.r.text_of(DM()) == "250.04 REF" and abs(A.value(DM()) - 250.04) < 1e-6 and len(t.undo_stack) == n2 + 1, "typing over it: it says what was typed, one step to undo, the value is the model's")
ok(out.a_ovr.isVisibleTo(out) and out.a_meas.text() == "Measured  250.04" and out.a_reset.isEnabled(), "the Details say what it measures, and offer Reset to measured")
out.a_value.editingFinished.emit()
settle()
ok(len(t.undo_stack) == n2 + 1, "leaving the box as it is is nothing to undo")
out.a_reset.click()
settle()
ok("text" not in DM() and cv.r.text_of(DM()) == "250.04" and not out.a_ovr.isVisibleTo(out) and out.a_value.text() == "250.04" and len(t.undo_stack) == n2 + 2, "Reset to measured: it measures again (with the decimals it has)")
t.do_undo()
settle()
ok(DM()["text"] == "250.04 REF", "undo of the reset: the typed text is back")
t.do_undo()
settle()
ok("text" not in DM() and out.a_value.text() == "250.04", "undo of the typing: it measures again")
out.a_value.setText("12")
out.a_value.editingFinished.emit()
settle()
ok(DM()["text"] == "12", "any text can be typed (12)")
out.a_value.setText("250.04")
out.a_value.editingFinished.emit()
settle()
ok("text" not in DM(), "typing what it measures is not an override: it measures")
out.a_value.setText("")
out.a_value.editingFinished.emit()
settle()
ok("text" not in DM() and out.a_value.text() == "250.04", "an empty box: it measures")
t.d.dims[0].pop("text", None)

# the text is drawn, and picked by its width
out.a_value.setText("TYPED")
out.a_value.editingFinished.emit()
settle()
ok(cv.r.number_width(cv.r.text_of(DM())) > cv.r.number_width("250"), "the number of a typed text is as wide as that text (it is picked by it)")
shp = A.shape(DM(), v["scale"], v["origin"])
x, y = shp["at"]
ok(cv.r.hit_annot(x, y, 1.0) == dm_id, "and it is found there")

# a double-click: the dialog
t.ask_dim = lambda a: ("200 TYP", 1)
QTest.mouseMove(cv, at(x, y))
QTest.mouseDClick(cv, Qt.MouseButton.LeftButton, pos=at(x, y))
settle()
ok(DM()["text"] == "200 TYP" and DM()["dec"] == 1, "a double-click on a dimension asks for its text and its decimals (the dialog is replaced here)")
t.ask_dim = lambda a: (None, None)
n3 = len(t.undo_stack)
QTest.mouseDClick(cv, Qt.MouseButton.LeftButton, pos=at(x, y))
settle()
ok("text" not in DM() and "dec" not in DM() and len(t.undo_stack) == n3 + 1, "the dialog's (None, None): it measures again with the document's decimals, one step")
t.ask_dim = lambda a: None
n4 = len(t.undo_stack)
QTest.mouseDClick(cv, Qt.MouseButton.LeftButton, pos=at(x, y))
settle()
ok(len(t.undo_stack) == n4, "a cancelled dialog changes nothing")
del t.ask_dim

# the real dialog, opened by the tab (driven from a timer: it is modal)
from PyQt6.QtCore import QTimer


def drive(text, dec_index=None):
    def go():
        w = app.activeModalWidget()
        w.edit.setText(text)
        if dec_index is not None:
            w.dec.setCurrentIndex(dec_index)
            w.decimals_picked()
        w.accept()
    QTimer.singleShot(150, go)


drive("77 REF")
ok(t.ask_dim(DM()) == ("77 REF", None), "the tab's own dialog gives back the text typed")
drive("", 3)
ok(t.ask_dim(DM())[1] == 2, "and the decimals picked (index 3 is 2 decimals)")
QTimer.singleShot(150, lambda: app.activeModalWidget().reject())
ok(t.ask_dim(DM()) is None, "and None when it is cancelled")

# the dialog itself
dlg = PN.DimTextDialog(DM(), lambda dec: t.dim_measure(DM(), dec), t.d.decimals, cv.r.text_of(DM()))
ok(dlg.edit.text() == "250.04" and dlg.measured == "250.04" and not dlg.reset.isEnabled() and dlg.dec.currentData() is None, "the dialog starts with what it says, nothing to reset")
ok(dlg.result_values() == (None, None), "and gives back nothing to change")
dlg.edit.setText("250.0 +0.1")
ok(dlg.reset.isEnabled() and dlg.meas.text() == "Measured  250.04" and dlg.result_values() == ("250.0 +0.1", None), "typed text is a text, Reset is on, the measurement is shown")
dlg.dec.setCurrentIndex(dlg.dec.findData(1))
dlg.decimals_picked()
ok(dlg.edit.text() == "250.0 +0.1" and dlg.measured == "250.0" and dlg.result_values() == ("250.0 +0.1", 1), "decimals picked: the typed text stays, the measurement follows them")
dlg.reset.click()
ok(dlg.edit.text() == "250.0" and dlg.result_values() == (None, 1), "Reset to measured: the measurement with the decimals picked")
dlg.dec.setCurrentIndex(dlg.dec.findData(3))
dlg.decimals_picked()
ok(dlg.edit.text() == "250.040" and dlg.result_values() == (None, 3), "a measurement that was not typed over follows the decimals as they are picked")
dlg2 = PN.DimTextDialog(dict(DM(), dec=4), lambda dec: t.dim_measure(DM(), dec), 2, "250.0400")
ok(dlg2.dec.currentData() == 4 and dlg2.dec.itemText(0) == "Document setting (2)", "the dialog shows the dimension's own decimals and the document's")

# the outline says what it says
t.d.set_dim(dm_id, text="ABC")
t.commit("dimension")
settle()
names = []


def walk(it):
    names.append(it.text(0))
    for i in range(it.childCount()):
        walk(it.child(i))


for i in range(out.tree.topLevelItemCount()):
    walk(out.tree.topLevelItem(i))
ok(any("ABC" in n for n in names), "the Outline shows the typed text")
t.d.set_dim(dm_id, text=None)
t.commit("dimension")
settle()

# a centre mark has no text to type
cm = t.d.add_mark(v["id"], [A.pick(pr, (125.02 + 8.0, 30.0), 0.5)])
t.commit("mark")
cv.set_selected_annot(cm["id"])
settle()
ok(out.details.currentIndex() == 4 and not out.a_value.isEnabled() and not out.a_dec.isEnabled() and out.a_value.text() == "-", "a centre mark: nothing to type or round")

# ---------------------------------------------------------------------------------------------------------------------------- the PDF, the file
t.d.set_dim(dm_id, text="250.04 REF")
t.d.set_decimals(1)
t.commit("dimension")
settle()
pdf = os.path.join(tmp, "dimtext.pdf")
ok(t.export_pdf(pdf) == pdf, "exported")
import fitz
words = fitz.open(pdf)[0].get_text()
ok("REF" in words and "⌀16.0" in words, f"the typed text and the decimals are text in the PDF ({words.split()[:6]})")
path = os.path.join(tmp, "dimtext.opdraw")
ok(t.save_to(path), "saved")
d5 = M.Drawing.from_json(open(path, encoding="utf-8").read())
ok(d5.decimals == 1 and d5.dims[0]["text"] == "250.04 REF", "and opened again with them")

print()
print("ALL OK" if not FAILS else f"{len(FAILS)} FAILED: " + "; ".join(FAILS))
sys.exit(1 if FAILS else 0)
