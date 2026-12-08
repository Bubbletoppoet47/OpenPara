"""test_documents_pages.py - the Documents add-on lays its text out in pages, and "Save as PDF" has the pages of the screen (dc_tab.py, dc_qt.py, dc_qtpdf.py).

  the sheet is US Letter (816 x 1056 px at 96 to the inch) or A4, the same whole pixels as the PDF writer's paper; the margins are on all four sides of every sheet; no line crosses a margin
  the layout stays in pages after the editor is resized, typing, a changed margin or a changed paper; a tab nobody has shown has its pages too (the door reads the page count)
  a page break starts a new page, on the screen and in the PDF, and its grey line is not in the PDF
  line spacing (single, 1.5, double): the control, the model, the .opdoc, the style change, a new paragraph, text in a table, the PDF's line pitch, Claude's door
  the PDF has the screen's pages, word for word and page by page (plain text, a list, a table that runs over pages, a picture, justified text, 1.5 and double spacing, A4, wide margins)
  the bookmarks name the page the heading is on, on the screen too
Needs PyQt6 and PyMuPDF; runs without a screen (offscreen).
"""
import faulthandler
import os
import random
import re
import sys
import tempfile

faulthandler.dump_traceback_later(900, exit=True)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "dev_addons", "documents"))
sys.path.insert(0, HERE)

from PyQt6.QtCore import QBuffer, QIODevice, QMarginsF, QSettings, QSizeF, Qt
from PyQt6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPdfWriter, QTextCursor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

TMP = tempfile.mkdtemp(prefix="opdoc_pages_")
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, os.path.join(TMP, "settings"))

import dc_gate_tools as GT
import dc_model as M
import dc_qt as Q
import dc_qtpdf as QP
import dc_tab as T

try:
    import pymupdf
except ImportError:
    print("test_documents_pages skipped: PyMuPDF (pymupdf) is not installed")
    sys.exit(0)

app = QApplication.instance() or QApplication([])
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


WORDS = "steel aluminium bracket hinge load stress strain mass design torque beam bolt weld fatigue crack mode shear".split()


def sentence(rng, lo, hi):
    return " ".join(rng.choice(WORDS) for _ in range(rng.randint(lo, hi))) + "."


def essay(sections=5, per=8, seed=3, line=None, align=None, title="Long essay"):
    rng = random.Random(seed)
    d = M.new_document(title)
    blocks = [M.new_block(d, "title", "The long essay")]
    for i in range(sections * per):
        if i % per == 0:
            blocks.append(M.new_block(d, "heading", f"Section {i // per + 1}", level=1))
        b = M.new_block(d, "paragraph", sentence(rng, 60, 140))
        if line:
            b["line"] = line
        if align:
            b["align"] = align
        blocks.append(b)
    d["blocks"] = blocks
    return d


def tab(doc, show=True):
    t = T.make_tab()
    t.problems = []
    t.problem = lambda title, text: t.problems.append((title, text))
    t.load_document(doc, {}, None, None, False, doc.get("title", "Document"))
    if show:
        t.show()
        app.processEvents()
    return t


def screen_lines(t):
    """[(sheet number, text of the line, top, bottom)] of every line of every block (cells of tables included), from the layout the editor shows."""
    lay = t.qdoc.documentLayout()
    lay.documentSize()
    H = t.edit.page.height()
    out = []
    blk = t.qdoc.begin()
    while blk.isValid():
        top = lay.blockBoundingRect(blk).top()
        L = blk.layout()
        for k in range(L.lineCount()):
            ln = L.lineAt(k)
            text = blk.text()[ln.textStart():ln.textStart() + ln.textLength()]
            y0, y1 = top + ln.y(), top + ln.y() + ln.height()
            out.append((int(y0 // H) + 1, text, y0, y1))
        blk = blk.next()
    return out


def screen_pages(t):
    pages = {}
    for pn, text, _y0, _y1 in screen_lines(t):
        pages.setdefault(pn, []).append(text)
    return pages


def pdf_of(t, name):
    path = os.path.join(TMP, name)
    t.export_pdf(path)
    return pymupdf.open(path)


MARKER = re.compile(r"^(\d+\.|[•◦▪￼])$")                                  # a list's number or bullet is in the PDF and not in the text of the block; a picture is one character on the screen


def same_pages(t, pdf, exact=True):
    """True when the PDF has as many pages as the screen and the words of each page are the screen's (in the same order when `exact`), list markers and pictures apart."""
    pages = screen_pages(t)
    if len(pdf) != max(pages):
        return False, f"{len(pdf)} PDF pages, {max(pages)} on the screen"
    for pn in sorted(pages):
        sw = [w for w in " ".join(pages[pn]).split() if not MARKER.match(w)]
        pw = [w for w in pdf[pn - 1].get_text().split() if not MARKER.match(w)]
        if (sw != pw) if exact else (sorted(sw) != sorted(pw)):
            return False, f"page {pn}: {len(sw)} words on the screen, {len(pw)} in the PDF"
    return True, ""


# ---------------------------------------------------------------------------------------------------- the paper
print("-- the paper")
ok(Q.page_pixels("letter") == (816.0, 1056.0), f"US Letter is 816 x 1056 pixels at 96 to the inch ({Q.page_pixels('letter')})")
for key, pid in (("letter", QPageSize.PageSizeId.Letter), ("a4", QPageSize.PageSizeId.A4)):
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    w = QPdfWriter(buf)
    w.setPageSize(QPageSize(pid))
    w.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Point)
    w.setResolution(96)
    ok(Q.page_pixels(key) == (float(w.width()), float(w.height())), f"{key}: the screen's sheet is the PDF writer's paper ({Q.page_pixels(key)} and {w.width()} x {w.height()})")
ok(M.new_document("")["page"] == {"size": "letter", "margin_pt": 72}, "a new document is US Letter with one-inch margins")

# ---------------------------------------------------------------------------------------------------- pages on the screen
print("-- pages on the screen")
doc = essay()
t = tab(doc)
H = t.edit.page.height()
n = t.qdoc.pageCount()
ok(t.edit.page == QSizeF(816, 1056) and t.qdoc.pageSize() == QSizeF(816, 1056), f"the text is laid out on sheets of 816 x 1056 ({t.qdoc.pageSize()})")
ok(n >= 5, f"a five-section essay runs over several sheets ({n})")
ok(abs(t.edit.height() - (n * 1056 + 2)) <= 1, f"the editor is as tall as its sheets ({t.edit.height()} for {n} sheets)")
ok(t.edit.width() == 818, f"and as wide as one sheet and its border ({t.edit.width()})")
m_px = 72 * Q.PX
bad = [(pn, round(y0, 1), round(y1, 1)) for pn, _t, y0, y1 in screen_lines(t) if y0 < (pn - 1) * H + m_px - 0.6 or y1 > pn * H - m_px + 0.6]
ok(not bad, f"no line crosses the one-inch margin at the top or the bottom of a sheet ({bad[:3]})")
ok(t.count_lbl.text() == f"Page 1 of {n}, {t.n_words:,} words", f"the status line says what page the cursor is on ({t.count_lbl.text()!r})")
t.edit.moveCursor(QTextCursor.MoveOperation.End)
t.on_cursor()
ok(t.count_lbl.text().startswith(f"Page {n} of {n},"), f"and follows the cursor to the end ({t.count_lbl.text()!r})")
t.edit.moveCursor(QTextCursor.MoveOperation.Start)

# the sheet survives what makes Qt lay the text out on one endless page
t.edit.setFixedWidth(1000)
app.processEvents()
ok(t.qdoc.pageSize() == QSizeF(816, 1056), f"the sheet comes back after the editor's width changed ({t.qdoc.pageSize()})")
t.apply_page()
app.processEvents()
ok(t.edit.width() == 818 and t.qdoc.pageSize() == QSizeF(816, 1056), "the page set-up puts the width right again")
t.resize(1500, 600)
app.processEvents()
ok(t.qdoc.pageSize() == QSizeF(816, 1056) and t.qdoc.pageCount() == n, f"the window changed size: the same sheets ({t.qdoc.pageCount()})")
QTest.keyClicks(t.edit, "typed words ")
app.processEvents()
ok(t.qdoc.pageSize() == QSizeF(816, 1056) and t.qdoc.pageCount() >= n, "typing keeps the sheets")
ok(abs(t.edit.height() - (t.qdoc.pageCount() * 1056 + 2)) <= 1, "and the editor stays as tall as its sheets")
t.qdoc.undo()

pm = t.edit.grab()
img = pm.toImage()
gap_y = round(1056)
px = [QColor(img.pixel(400, y)).name() for y in range(gap_y - 10, gap_y + 10)]
ok(T.DESK in px, f"the desk shows between two sheets ({set(px)})")
ok(QColor(img.pixel(400, 300)).name() == "#ffffff", "and a sheet is white")

# a tab nobody has shown has its sheets too (the door reads the page count of any open document)
hidden = tab(essay(), show=False)
ok(hidden.qdoc.pageCount() == n, f"a tab that was never shown has {hidden.qdoc.pageCount()} sheets as well")

# margins and paper
t.margin_box.setValue(144.0)
t.page_changed()
app.processEvents()
n_wide = t.qdoc.pageCount()
ok(n_wide > n, f"two-inch margins need more sheets ({n_wide} against {n})")
mw = 144 * Q.PX
bad = [(pn, round(y0, 1)) for pn, _t, y0, y1 in screen_lines(t) if y0 < (pn - 1) * H + mw - 0.6 or y1 > pn * H - mw + 0.6]
ok(not bad, f"and no line crosses the two-inch margin ({bad[:3]})")
t.margin_box.setValue(72.0)
t.page_changed()
ok(t.qdoc.pageCount() == n, "back to one inch: the same sheets as before")
t.page_size.setCurrentText("A4")
t.page_changed()
app.processEvents()
ok(t.qdoc.pageSize() == QSizeF(793, 1122) and t.edit.width() == 795, f"A4 is a sheet of 793 x 1122 ({t.qdoc.pageSize()})")
t.page_size.setCurrentText("Letter")
t.page_changed()

# ---------------------------------------------------------------------------------------------------- the PDF is the screen
print("-- the PDF has the screen's pages")
t = tab(essay())
pdf = pdf_of(t, "essay.pdf")
ok(pdf[0].rect.width == 612 and pdf[0].rect.height == 792, f"the PDF's paper is US Letter, 612 x 792 points ({pdf[0].rect})")
good, why = same_pages(t, pdf)
ok(good, f"the essay: the PDF has the pages of the screen, word for word ({why or str(len(pdf)) + ' pages'})")
ok(pdf.metadata.get("title") == "Long essay" and pdf.metadata.get("producer") == "OpenPara Documents", f"the PDF has the title and the producer ({pdf.metadata.get('title')!r})")
toc = pdf.get_toc()
heads = [(b.text().strip(), int(t.qdoc.documentLayout().blockBoundingRect(b).top() // 1056) + 1) for b in
         (t.qdoc.findBlockByNumber(i) for i in range(t.qdoc.blockCount())) if b.blockFormat().property(Q.P_KIND) == "heading"]
ok([(x[1], x[2]) for x in toc] == heads, f"the bookmarks are the headings, on the sheet the screen has them ({toc})")
found = [next((pn + 1 for pn in range(len(pdf)) if pdf[pn].search_for(name)), None) for name, _p in heads]
ok(found == [p for _n, p in heads], f"and the heading's text is on that page of the PDF ({found} and {[p for _n, p in heads]})")
ok(not t.is_dirty(), "saving a PDF does not change the document on the screen")
pdf.close()

# A4 and wide margins
t.page_size.setCurrentText("A4")
t.page_changed()
app.processEvents()
pdf = pdf_of(t, "essay_a4.pdf")
good, why = same_pages(t, pdf)
ok(good and round(pdf[0].rect.width) == 595 and round(pdf[0].rect.height) == 842, f"A4: the PDF is A4 and has the screen's pages ({why or str(len(pdf)) + ' pages'}, {pdf[0].rect})")
pdf.close()
t.page_size.setCurrentText("Letter")
t.margin_box.setValue(108.0)
t.page_changed()
app.processEvents()
pdf = pdf_of(t, "essay_margin.pdf")
good, why = same_pages(t, pdf)
ok(good, f"a margin of 1.5 inches: the same pages ({why or str(len(pdf)) + ' pages'})")
words = pdf[0].get_text("words")
ok(min(w[0] for w in words) >= 108 - 1, f"and the PDF's text starts at the margin ({min(w[0] for w in words):.1f} pt)")
pdf.close()

# justified text, a list, a table that runs over sheets, a picture
rng = random.Random(9)
d = essay(sections=2, per=4, align="justify")
d["blocks"].insert(3, M.new_block(d, "list_item", "first item " + sentence(rng, 20, 30), ordered=False, depth=0))
d["blocks"].insert(4, M.new_block(d, "list_item", "second item " + sentence(rng, 30, 40), ordered=True, depth=0))
cells = [{"r": r, "c": c, "rs": 1, "cs": 1, "runs": [M.run(f"cell{r}x{c} " + sentence(rng, 3, 8))], "fill": None, "align": "left"} for r in range(60) for c in range(3)]
d["blocks"].insert(6, M.new_block(d, "table", rows=60, cols=3, header=True, cells=cells))
png = QImage(300, 200, QImage.Format.Format_RGB32)
png.fill(QColor("#2f6fed"))
buf = QBuffer()
buf.open(QIODevice.OpenModeFlag.WriteOnly)
png.save(buf, "PNG")
media = {"media/pic.png": bytes(buf.data())}
d["blocks"].insert(9, M.new_block(d, "figure", image="media/pic.png", w=225.0, h=150.0, alt="blue"))
t = T.make_tab()
t.problem = lambda a, b: None
t.load_document(d, media, None, None, False, "Mixed")
t.show()
app.processEvents()
pdf = pdf_of(t, "mixed.pdf")
good, why = same_pages(t, pdf, exact=False)
ok(good and len(pdf) >= 3, f"justified text, lists, a 60-row table and a picture: {len(pdf)} PDF pages, the screen's words on each ({why})")
ok(sum(len(p.get_images()) for p in pdf) >= 1, "the picture is in the PDF")
pdf.close()

# ---------------------------------------------------------------------------------------------------- page breaks
print("-- page breaks")
rng = random.Random(5)
d = M.new_document("Breaks")
a = M.new_block(d, "paragraph", "First page " + sentence(rng, 20, 30))
brk = M.new_block(d, "page_break")
b = M.new_block(d, "paragraph", "Second page starts here " + sentence(rng, 20, 30))
brk2 = M.new_block(d, "page_break")
c = M.new_block(d, "paragraph", "Third page " + sentence(rng, 10, 20))
d["blocks"] = [a, brk, b, brk2, c]
t = tab(d)
ok(t.qdoc.pageCount() == 3, f"two page breaks make three sheets ({t.qdoc.pageCount()})")
pages = screen_pages(t)
ok(" ".join(pages[2]).startswith("Second page starts here") and " ".join(pages[3]).startswith("Third page"), "and the text after a break is at the top of the next sheet")
pdf = pdf_of(t, "breaks.pdf")
ok(len(pdf) == 3 and pdf[1].get_text().split()[:4] == ["Second", "page", "starts", "here"] and pdf[2].get_text().split()[:2] == ["Third", "page"],
   f"the PDF has the same three pages ({len(pdf)})")
ok(all("break" not in p.get_text().lower() for p in pdf), "and the grey line that stands for a break on the screen is not in the PDF")
ok(Q.BREAK_TEXT in t.qdoc.toPlainText() and not t.is_dirty(), "while it is still on the screen after the PDF was made")
pdf.close()
t.edit.moveCursor(QTextCursor.MoveOperation.Start)
cur = t.edit.textCursor()
cur.movePosition(QTextCursor.MoveOperation.EndOfBlock)
t.edit.setTextCursor(cur)
before = t.qdoc.pageCount()
t.insert_break()
app.processEvents()
ok(t.qdoc.pageCount() == before + 1, f"the Insert tab's Page break adds a sheet ({before} -> {t.qdoc.pageCount()})")

# ---------------------------------------------------------------------------------------------------- line spacing
print("-- line spacing")
ok([x[0] for x in T.LINE_CHOICES] == ["Single", "1.5 lines", "Double"], "the control offers single, 1.5 lines and double")
for bad_line in (0.1, 3.5, "double", True, None):
    d = essay(1, 1)
    d["blocks"][1]["line"] = bad_line
    try:
        M.validate(d)
        ok(False, f"a line spacing of {bad_line!r} is refused")
    except M.DocError as ex:
        ok("line spacing" in str(ex), f"a line spacing of {bad_line!r} is refused in words ({ex})")
d = essay(1, 1)
d["blocks"][1]["line"] = 1.5
ok(M.validate(d) is d, "and 1.5 is accepted")

d = essay(sections=3, per=6)
t = tab(d)
n1 = t.qdoc.pageCount()
t.edit.selectAll()
n_changed = Q.set_line_spacing(t.edit.textCursor(), 1.5)
t.line_box.setCurrentIndex(2)
t.line_box.activated.emit(2)
app.processEvents()
ok(t.line_box.currentText() == "Double", "the control follows the choice")
n2 = t.qdoc.pageCount()
ok(n2 > n1 * 1.8 and n_changed >= 19, f"double spacing makes the text about twice as long ({n1} sheets -> {n2}; {n_changed} paragraphs)")
model, _m = t.current_model()
ok(all(b.get("line") == 2.0 for b in model["blocks"] if b["kind"] in M.TEXT_KINDS), "every paragraph has line 2.0 in the model")
t.line_box.setCurrentIndex(1)
t.line_box.activated.emit(1)
model, _m = t.current_model()
ok(all(b.get("line") == 1.5 for b in model["blocks"] if b["kind"] in M.TEXT_KINDS) and n1 < t.qdoc.pageCount() < n2, f"1.5 lines: {t.qdoc.pageCount()} sheets, line 1.5 in the model")
t.line_box.setCurrentIndex(0)
t.line_box.activated.emit(0)
model, _m = t.current_model()
ok(t.qdoc.pageCount() == n1 and all("line" not in b for b in model["blocks"]), f"single again: {n1} sheets and no 'line' in the model (single is the default)")
t.undo = None

# one paragraph only, and the control reads the paragraph the cursor is in
t = tab(essay(1, 3))
t.edit.moveCursor(QTextCursor.MoveOperation.Start)
cur = t.edit.textCursor()
cur.movePosition(QTextCursor.MoveOperation.NextBlock, n=2)
t.edit.setTextCursor(cur)
t.line_box.setCurrentIndex(1)
t.line_box.activated.emit(1)
model, _m = t.current_model()
lines = [b.get("line") for b in model["blocks"]]
ok(lines == [None, None, 1.5, None, None], f"only the paragraph the cursor is in changed ({lines})")
t.edit.moveCursor(QTextCursor.MoveOperation.Start)
ok(t.line_box.currentText() == "Single", "the control shows single in a single-spaced paragraph")
cur = t.edit.textCursor()
cur.movePosition(QTextCursor.MoveOperation.NextBlock, n=2)
t.edit.setTextCursor(cur)
ok(t.line_box.currentText() == "1.5 lines", "and 1.5 lines in the 1.5-spaced one")
bf = cur.blockFormat()
Q.set_line(bf, 1.15)
cur.setBlockFormat(bf)
t.sync_controls()
ok(t.line_box.currentIndex() == -1 and "1.15" in t.line_box.placeholderText(), f"another spacing (1.15, from Claude's door or an old file) is shown as it is ({t.line_box.placeholderText()!r})")

# typing on, a new style, a table
t = tab(essay(1, 3))
cur = t.edit.textCursor()
cur.movePosition(QTextCursor.MoveOperation.NextBlock, n=2)
t.edit.setTextCursor(cur)
t.line_box.setCurrentIndex(2)
t.line_box.activated.emit(2)
t.edit.moveCursor(QTextCursor.MoveOperation.EndOfBlock)
QTest.keyClick(t.edit, Qt.Key.Key_Return)
QTest.keyClicks(t.edit, "a new paragraph")
model, _m = t.current_model()
newp = [b for b in model["blocks"] if M.block_text(b) == "a new paragraph"]
ok(newp and newp[0].get("line") == 2.0, "Enter in a double-spaced paragraph starts another double-spaced one")
t.apply_style_index(2)
model, _m = t.current_model()
head = [b for b in model["blocks"] if M.block_text(b) == "a new paragraph"][0]
ok(head["kind"] == "heading" and head.get("line") == 2.0, "a style change keeps the line spacing")
t.edit.moveCursor(QTextCursor.MoveOperation.End)
t.insert_table_at = Q.insert_table(t.edit.textCursor(), 2, 2, True)
t.edit.setTextCursor(t.insert_table_at.cellAt(1, 1).firstCursorPosition())
t.status.say("", "")
t.line_box.setCurrentIndex(2)
t.line_box.activated.emit(2)
ok("table" in t.status.text().lower(), f"in a table cell the control says that cells keep single spacing ({t.status.text()!r})")

# the PDF has the same line pitch as the screen: 12.75 pt for 11 pt text in single spacing (17 px), 1.5 and 2 times that
pitch = {}
for mult in (1.0, 1.5, 2.0):
    d = M.new_document("Pitch")
    p = M.new_block(d, "paragraph", " ".join(["steel bracket"] * 90))
    if mult != 1.0:
        p["line"] = mult
    d["blocks"] = [p]
    t = tab(d)
    pdf = pdf_of(t, f"pitch_{mult}.pdf")
    ys = sorted({round(w[3], 1) for w in pdf[0].get_text("words")})
    gaps = [b - a for a, b in zip(ys, ys[1:])]
    pitch[mult] = sum(gaps) / len(gaps)
    ok(len(pdf) == 1 and len(ys) >= 6, f"spacing {mult:g}: {len(ys)} lines on one PDF page")
    pdf.close()
ok(abs(pitch[1.5] / pitch[1.0] - 1.5) < 0.02 and abs(pitch[2.0] / pitch[1.0] - 2.0) < 0.02, f"the PDF's line pitch is {pitch[1.0]:.2f}, {pitch[1.5]:.2f} and {pitch[2.0]:.2f} pt: 1, 1.5 and 2 times single")
ok(abs(pitch[1.0] - 12.75) < 0.6, f"single spacing is the font's own line height ({pitch[1.0]:.2f} pt for 11 pt text)")

# the PDF of a double-spaced essay has the screen's pages
for mult in (1.5, 2.0):
    t = tab(essay(sections=3, per=6, line=mult))
    pdf = pdf_of(t, f"essay_{mult}.pdf")
    good, why = same_pages(t, pdf)
    ok(good, f"spacing {mult:g}: {len(pdf)} PDF pages, the same words on each page as the screen ({why})")
    pdf.close()

# saved and opened again: the same spacing, the same sheets, the same PDF
import dc_file as F
t = tab(essay(sections=3, per=6, line=1.5))
out = os.path.join(TMP, "spaced.opdoc")
t.ask_save_path = lambda default: out
ok(t.save(), "a 1.5-spaced document is saved")
t2 = T.make_tab()
t2.problem = lambda a, b: None
ok(t2.open_path(out), "and opened again")
t2.show()
app.processEvents()
ok(t2.qdoc.pageCount() == t.qdoc.pageCount(), f"with the same number of sheets ({t2.qdoc.pageCount()})")
pdf_a, pdf_b = pdf_of(t, "spaced_a.pdf"), pdf_of(t2, "spaced_b.pdf")
ok(len(pdf_a) == len(pdf_b) and all(pdf_a[i].get_text() == pdf_b[i].get_text() for i in range(len(pdf_a))), "and the same PDF, page by page")
pdf_a.close()
pdf_b.close()
ok(F.load(out).doc["blocks"][2].get("line") == 1.5, "the file keeps 'line': 1.5")

# ---------------------------------------------------------------------------------------------------- Claude's door
print("-- Claude's door")
t = tab(essay(sections=1, per=3))
snap = GT.snapshot(t)
head = GT.render(t, snap, formats=True)[0]
ok(f"{t.qdoc.pageCount()} page" in head, f"read_document says how many pages the document has ({head.splitlines()[0][:150]!r})")
bid = snap.blocks[2]["id"]
GT.edit(t, snap, [{"op": "line_spacing", "block": bid, "line": 1.5}])
snap = GT.snapshot(t)
ok(snap.by_id[bid][0].get("line") == 1.5, "line_spacing sets 1.5 on a block")
ok("line spacing 1.5" in GT.render(t, snap, formats=True)[0], "read_document with formats shows it")
for bad_edit, word in (({"op": "line_spacing", "block": bid, "line": 0.1}, "line"), ({"op": "line_spacing", "block": bid, "line": "double"}, "line"),
                       ({"op": "line_spacing", "block": bid}, "line"), ({"op": "line_spacing", "block": "b999", "line": 2}, "no block")):
    try:
        GT.check_edits(snap, [bad_edit])
        ok(False, f"{bad_edit} is refused")
    except GT.Refuse as ex:
        ok(word in str(ex), f"{bad_edit} is refused in words ({ex})")
GT.edit(t, snap, [{"op": "insert", "after": bid, "kind": "paragraph", "text": "inserted double", "line": 2}])
snap = GT.snapshot(t)
ins = [b for b in snap.blocks if M.block_text(b) == "inserted double"]
ok(ins and ins[0].get("line") == 2.0, "an inserted paragraph can come with its line spacing")
other = snap.blocks[4]["id"]
GT.edit(t, snap, [{"op": "line_spacing", "block": bid, "line": 2}, {"op": "line_spacing", "block": other, "line": 2}])
now = GT.snapshot(t)
ok(now.by_id[bid][0].get("line") == 2.0 and now.by_id[other][0].get("line") == 2.0, "two spacing edits in one call both apply")
t.edit.undo()
back = GT.Snap(t)
ok(back.by_id[bid][0].get("line") == 1.5 and "line" not in back.by_id[other][0], f"and one Ctrl+Z takes both back ({back.by_id[bid][0].get('line')}, {back.by_id[other][0].get('line')})")
t.edit.redo()
ok(GT.Snap(t).by_id[other][0].get("line") == 2.0, "(Ctrl+Y does them again)")

print()
print("test_documents_pages:", "ALL OK" if not FAILS else f"{len(FAILS)} FAILED")
sys.exit(1 if FAILS else 0)
