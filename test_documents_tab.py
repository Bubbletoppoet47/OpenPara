"""
test_documents_tab.py - the Document tab (dev_addons/documents/dc_tab.py), driven the way the ribbon drives it.  Needs PyQt6 and PyMuPDF; runs without a screen (offscreen).

  typing, bold, a heading style, a list, a table, a picture, find, page size
  save -> open again -> the same document; "Save as PDF"; a PDF read in (unsaved, import check shown, the original crop for the block under the cursor)
  files that cannot be opened say so in plain words and leave the page alone
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "dev_addons", "documents"))
try:
    import ui_kit                                                       # noqa: F401  (the repository root, when the test runs from there)
except ImportError:
    sys.path.insert(0, "/home/claude/openpara")

from PyQt6.QtGui import QColor, QImage, QTextCursor
from PyQt6.QtWidgets import QApplication

import dc_file as F
import dc_model as M
import dc_tab as T

try:
    import pymupdf
except ImportError:
    print("test_documents_tab skipped: PyMuPDF (pymupdf) is not installed")
    sys.exit(0)

app = QApplication.instance() or QApplication([])
TMP = tempfile.mkdtemp(prefix="opdoc_tab_")


def tab():
    t = T.make_tab()
    t.problems = []
    t.problem = lambda title, text: t.problems.append((title, text))
    return t


def style_index(name):
    return [s[0] for s in T.STYLES].index(name)


def kinds(doc):
    return [b["kind"] for b in doc["blocks"]]


def make_pdf(path):
    d = pymupdf.open()
    pg = d.new_page()
    pg.insert_text((72, 100), "A Short Report", fontsize=22, fontname="hebo")
    y = 140
    for line in ("The first paragraph says that distance can be read from a picture.", "It runs over two lines so that it is a paragraph."):
        pg.insert_text((72, y), line, fontsize=11, fontname="helv")
        y += 14
    pg.insert_text((72, y + 16), "1 Method", fontsize=14, fontname="hebo")
    pg.insert_text((72, y + 44), "We looked at many frames and checked each one by hand for errors.", fontsize=11, fontname="helv")
    d.save(path)
    d.close()


def main():
    # ---- the report in words
    lines = T.report_lines({"pages": 2, "words_in_pdf": 200, "words_in_document": 195, "words_in_pictures": 4, "words_left_out_as_page_furniture": 6, "words_not_found": 1,
                            "words_extra": 0, "order_same": 0.99, "order_checked_words": 190, "scanned_pages": 1, "two_column_pages": 1, "joined_over_page_breaks": 2,
                            "blocks": {"heading": 3, "paragraph": 9}, "notes": ["Page 2 has no text."]})
    text = "\n".join(t for _l, t in lines)
    assert "99.5 %" in text and "scans" in text and "two columns" in text and "Page 2 has no text." in text and "3 headings, 9 paragraphs" in text, text
    assert T.report_lines(None) == []

    # ---- a new tab and some typing
    t = tab()
    t.show()
    assert t.title() == "Document" and not t.is_dirty()
    t.edit.setFocus()
    t.edit.textCursor().insertText("Hello world")
    assert t.is_dirty()
    t.edit.selectAll()
    t.toggle_bold()
    doc, media = t.current_model()
    M.validate(doc)
    assert doc["blocks"][0]["runs"] == [M.run("Hello world", b=True)], doc["blocks"][0]
    t.toggle_bold()
    t.edit.moveCursor(QTextCursor.MoveOperation.Start)
    t.apply_style_index(style_index("Heading 1"))
    doc, _ = t.current_model()
    assert doc["blocks"][0]["kind"] == "heading" and doc["blocks"][0]["level"] == 1 and doc["blocks"][0]["runs"] == [M.run("Hello world")], doc["blocks"][0]
    assert t.style_box.currentText() == "Heading 1"
    t.refresh_outline()
    assert t.outline_tree.topLevelItemCount() == 1 and t.outline_tree.topLevelItem(0).text(0) == "Hello world"
    assert "2 words" in t.count_lbl.text()

    # ---- a list, a table, a picture, a page break
    t.edit.moveCursor(QTextCursor.MoveOperation.End)
    c = t.edit.textCursor()
    c.insertBlock()
    c.insertText("first item")
    c.insertBlock()
    c.insertText("second item")
    t.edit.setTextCursor(c)
    t.edit.selectAll()
    t.list_toggle(False)
    doc, _ = t.current_model()
    assert [b["kind"] for b in doc["blocks"]].count("list_item") >= 2, kinds(doc)
    t.list_toggle(False)
    doc, _ = t.current_model()
    assert "list_item" not in kinds(doc), kinds(doc)
    t.edit.moveCursor(QTextCursor.MoveOperation.End)
    t.ask_table = lambda: (2, 3, True)
    t.insert_table_dialog()
    doc, _ = t.current_model()
    tb = [b for b in doc["blocks"] if b["kind"] == "table"]
    assert len(tb) == 1 and (tb[0]["rows"], tb[0]["cols"], tb[0]["header"]) == (2, 3, True), tb
    t.sync_controls()
    cur = t.edit.textCursor()
    cur.setPosition(t.qdoc.find("second item").position())
    t.edit.setTextCursor(cur)
    png = os.path.join(TMP, "pic.png")
    img = QImage(300, 150, QImage.Format.Format_RGB32)
    img.fill(QColor("white"))
    img.save(png)
    t.ask_picture = lambda: png
    t.insert_picture_dialog()
    t.insert_break()
    doc, media = t.current_model()
    M.validate(doc)
    figs = [b for b in doc["blocks"] if b["kind"] == "figure"]
    assert len(figs) == 1 and figs[0]["image"] in media and abs(figs[0]["w"] - 225.0) < 0.6, (figs, list(media))
    assert "page_break" in kinds(doc)

    # ---- find
    t.find_edit.setText("second")
    assert t.find(True) and t.edit.textCursor().selectedText() == "second"
    t.find_edit.setText("zzzzz")
    assert not t.find(True) and "Not found" in t.find_note.text()

    # ---- the page
    t.page_size.setCurrentText("A4")
    t.page_changed()
    assert t.doc["page"]["size"] == "a4" and abs(t.edit.width() - round(595.28 * 96 / 72) - 2) <= 1, t.edit.width()

    # ---- save and open again
    out = os.path.join(TMP, "one.opdoc")
    t.ask_save_path = lambda default: out
    assert t.is_dirty() and t.save() and not t.is_dirty() and t.title() == "one.opdoc"
    before, mb = t.current_model()
    t2 = tab()
    assert t2.open_path(out) and t2.title() == "one.opdoc" and not t2.is_dirty()
    after, ma = t2.current_model()
    assert M.document_text(after) == M.document_text(before)
    assert kinds(after) == kinds(before), (kinds(after), kinds(before))
    assert after["page"]["size"] == "a4" and t2.page_size.currentText() == "A4"
    assert set(ma) == set(mb)

    # ---- Save as PDF
    pdf_out = os.path.join(TMP, "one.pdf")
    t.ask_pdf_out = lambda default: pdf_out
    t.export_pdf_dialog()
    with pymupdf.open(pdf_out) as d:
        words = d[0].get_text().lower()
    assert "hello world" in words and "second item" in words, words

    # ---- a PDF is read in: new, unsaved, with the import check
    src = os.path.join(TMP, "report.pdf")
    make_pdf(src)
    t3 = tab()
    t3.show()
    assert t3.import_pdf(src)
    assert t3.is_dirty() and t3.path is None and t3.title() == "report" and t3.doc["source"]["kind"] == "pdf"
    assert not t3.check.isHidden() and t3.b_check.isChecked() and t3.original
    doc3, _ = t3.current_model()
    assert "A Short Report" in M.document_text(doc3) and "Method" in M.document_text(doc3), M.document_text(doc3)
    assert any(b.get("prov") for b in doc3["blocks"])
    assert kinds(doc3) == kinds(t3.doc) and M.document_text(doc3) == M.document_text(t3.doc), "what the page holds is what the import made"
    t3.edit.moveCursor(QTextCursor.MoveOperation.Start)
    t3.on_cursor()
    assert "page 1" in t3.check.where.text() and t3.check.crop.pixmap() is not None and not t3.check.crop.pixmap().isNull(), t3.check.where.text()
    out3 = os.path.join(TMP, "report.opdoc")
    t3.ask_save_path = lambda default: out3
    assert t3.save() and not t3.is_dirty()
    op = F.peek(out3) if hasattr(F, "peek") else None
    t4 = tab()
    assert t4.open_path(out3) and t4.original and t4.doc["source"]["name"] == "report.pdf"

    # ---- files that cannot be read
    t5 = tab()
    t5.edit.textCursor().insertText("keep me")
    t5.qdoc.setModified(False)
    junk = os.path.join(TMP, "junk.opdoc")
    with open(junk, "wb") as f:
        f.write(b"this is not a zip")
    assert not t5.open_path(junk)
    assert t5.problems and "could not be opened" in t5.problems[-1][1], t5.problems
    assert t5.qdoc.toPlainText() == "keep me"
    notpdf = os.path.join(TMP, "fake.pdf")
    with open(notpdf, "wb") as f:
        f.write(b"not a pdf at all")
    assert not t5.open_path(notpdf)
    assert len(t5.problems) == 2 and t5.qdoc.toPlainText() == "keep me", t5.problems
    assert not t5.open_path(os.path.join(TMP, "missing.opdoc"))
    t.shutdown()
    print("test_documents_tab OK")


if __name__ == "__main__":
    main()
