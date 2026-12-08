"""
dc_qtpdf.py - Save as PDF from the page's own layout: the PDF has the pages that the screen has.

    to_pdf(qdoc, doc, path=None)   -> PDF bytes (also written to `path`);  `qdoc` is the QTextDocument on the page (dc_tab), `doc` the model it was read into (the title and the page)
    page_numbers(qdoc)             -> [the sheet each block starts on] (what the bookmarks use; also what the tests compare with the PDF)

Why this and not dc_export.to_pdf: that one lays the text out again with another engine (PyMuPDF's Story: its own line breaking and spacing), so a page range read on the screen was not the
range of the PDF.  Here the document that is on the screen is printed by the same engine that laid it out: the same text width (dc_qt.page_pixels is the PDF writer's own pixel size
of the paper), the same margins, the same fonts and line breaking (design metrics, so no screen or printer rounding), the same line spacing, the same page breaks.

What is different from the screen, on purpose: the grey line that stands for a page break on the screen becomes a blank line of the same height (the new page it makes stays), and the
desk between two sheets is not drawn.  What the PDF cannot do: a picture taller or wider than the text area is cut at the page, as it is on the screen.
The bookmarks (one per heading) and the producer name are added with PyMuPDF; without it the PDF is the same, just without bookmarks.
"""
from PyQt6.QtCore import QBuffer, QIODevice, QMarginsF, QSizeF
from PyQt6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextCharFormat, QTextCursor

import dc_model as M
import dc_qt as Q

try:
    import pymupdf
except ImportError:                                                  # the PDF is made without it, only the bookmarks are not
    pymupdf = None

DPI = 96                                                              # the document's pixels per inch: the writer works in the same pixels as the screen


def _writer(device, size):
    w = QPdfWriter(device)
    w.setPageSize(QPageSize(QPageSize.PageSizeId.A4 if size == "a4" else QPageSize.PageSizeId.Letter))
    w.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Point)      # (the text's margins are the document's own, so the pages are the same as on the screen)
    w.setResolution(DPI)
    return w


def printable(qdoc, size):
    """A copy of the document laid out for the PDF writer of `size` paper.  The copy is what is printed; the document on the screen is not touched."""
    clone = qdoc.clone()
    clone.setUseDesignMetrics(True)
    blk = clone.begin()
    while blk.isValid():                                              # a page break is a grey line of text on the screen: here it keeps its height and loses its words
        if blk.blockFormat().property(Q.P_KIND) == "page_break":
            c = QTextCursor(blk)
            c.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            cf = QTextCharFormat()
            cf.setFontPointSize(Q.style_of("page_break").size)
            c.insertText(" ", cf)
        blk = blk.next()
    w, h = Q.page_pixels(size)
    clone.setPageSize(QSizeF(w, h))
    return clone


def page_numbers(qdoc, size="letter"):
    """[(block, sheet number)] for every text block of the document, 1 for the first sheet, found on a printable copy (so, as in the PDF)."""
    clone = printable(qdoc, size)
    lay = clone.documentLayout()
    h = clone.pageSize().height()
    lay.documentSize()
    out, blk = [], clone.begin()
    while blk.isValid():
        out.append((blk.text(), int(lay.blockBoundingRect(blk).top() // h) + 1))
        blk = blk.next()
    return out


def _toc(clone):
    """[[level, title, sheet]] for the headings: the sheet is where the heading's first line is in the layout."""
    lay = clone.documentLayout()
    h = clone.pageSize().height()
    toc, last = [], 0
    blk = clone.begin()
    while blk.isValid():
        if blk.blockFormat().property(Q.P_KIND) == "heading" and blk.text().strip():
            level = min(int(blk.blockFormat().headingLevel() or 1), last + 1) if toc else 1
            toc.append([level, blk.text().strip()[:120], int(lay.blockBoundingRect(blk).top() // h) + 1])
            last = level
        blk = blk.next()
    return toc


def to_pdf(qdoc, doc, path=None):
    """The document that is on the page as PDF bytes (and in the file `path`, when given: OSError when it cannot be written)."""
    size = doc.get("page", {}).get("size", "letter")
    if size not in M.PAGE_SIZES:
        size = "letter"
    clone = printable(qdoc, size)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    w = _writer(buf, size)
    w.setTitle(str(doc.get("title", "") or ""))
    w.setCreator("OpenPara Documents")
    clone.documentLayout().setPaintDevice(w)
    clone.setPageSize(QSizeF(w.width(), w.height()))                     # (the writer's own pixels: the sheet the screen has)
    clone.print(w)
    buf.close()
    data = bytes(buf.data())
    if not data.startswith(b"%PDF"):
        raise RuntimeError("The PDF could not be made.")
    if pymupdf is not None:
        try:
            pdf = pymupdf.open(stream=data, filetype="pdf")
            pdf.set_metadata({"title": str(doc.get("title", "") or ""), "producer": "OpenPara Documents"})
            toc = [t for t in _toc(clone) if t[2] <= len(pdf)]
            if toc:
                pdf.set_toc(toc)
            data = pdf.tobytes(garbage=3, deflate=True)
            pdf.close()
        except (RuntimeError, ValueError):                                # the bookmarks are a courtesy: the PDF itself is good
            pass
    if path:
        with open(path, "wb") as f:
            f.write(data)
    return data
