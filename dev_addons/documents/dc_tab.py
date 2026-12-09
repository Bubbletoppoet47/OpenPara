"""
dc_tab.py - the Document tab: a ribbon (Home, Insert, File, View), a page to type on, an outline pane and, for a document that was read from a PDF, an import check.

Files: .opdoc (see dc_file).  A PDF opens as a new, unsaved document (dc_import) and is saved as .opdoc; "Save as PDF" writes a PDF from the document (dc_export).
The page is laid out in pages, as in a word processor: Qt breaks the text onto sheets of the paper size (US Letter or A4) with the margins on all four sides, and "Save as PDF" prints
the same Qt layout (dc_qtpdf), so the PDF has the same pages as the screen.  A page break puts what follows on a new page.  Paragraphs have line spacing: single, 1.5 or double.
What it does not do yet (and says so where it matters): zoom, find and replace, comments, tracked changes, headers and footers, page numbers on the paper, .docx.

The tab follows the protocol the program's window expects of a document tab: title(), is_dirty(), save(as_new), can_close(), shutdown(), path, host.
In a Workbench block (attach_block_file) the tab works on the block's own file: Save writes it, a document or PDF that is opened or read replaces what is in it (after asking),
Save as writes a copy elsewhere and leaves the block as it is.
The model is dc_model; Qt is only the editor (dc_qt moves a document into it and back).
"""
import os
import re

from PyQt6.QtCore import QRectF, QSize, QSizeF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QImage, QKeySequence, QPainter, QPixmap, QShortcut, QTextCharFormat, QTextCursor, QTextDocument
from PyQt6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFontComboBox, QFormLayout, QFrame,
                             QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QProgressDialog, QPushButton, QScrollArea, QSpinBox, QSplitter, QTabWidget, QTextEdit,
                             QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import dc_export as X
import dc_file as F
import dc_gate_tools as GT
import dc_icons as I
import dc_import as IMP
import dc_link as L
import dc_model as M
import dc_qt as Q
import dc_qtpdf as QP
import ui_kit

CHIP = ui_kit.ACCENT
FILTER = "OpenPara document (*.opdoc);;All files (*)"
OPEN_FILTER = "Documents and PDF files (*.opdoc *.pdf);;OpenPara document (*.opdoc);;PDF file (*.pdf);;All files (*)"
PICTURE_FILTER = "Pictures (*.png *.jpg *.jpeg *.bmp *.gif);;All files (*)"
HIGHLIGHT = ui_kit.WARN
DESK, EDGE = "#cbd3e0", "#8793ad"                                  # the grey desk the pages lie on, and the edge of a page
PAGE_GAP = 14                                                      # pixels of desk drawn between two pages
LINE_CHOICES = (("Single", 1.0), ("1.5 lines", 1.5), ("Double", 2.0))
STYLES = [("Paragraph", "paragraph", 1), ("Title", "title", 1), ("Heading 1", "heading", 1), ("Heading 2", "heading", 2), ("Heading 3", "heading", 3),
          ("Heading 4", "heading", 4), ("Heading 5", "heading", 5), ("Heading 6", "heading", 6), ("Caption", "caption", 1)]
SIZES = ["8", "9", "10", "10.5", "11", "12", "14", "16", "18", "20", "24", "28", "36", "48", "72"]
RIBBON_QSS = ("QToolButton{padding:2px; border:1px solid transparent; border-radius:4px;} QToolButton:hover{border:1px solid #6aa0e0;} QToolButton:disabled{color:#7a869c;} "
              "QToolButton:checked{background:#cfe3fb; border:1px solid #6aa0e0;}")


# ---------------------------------------------------------------------------------------------------- the import check, in words
def report_lines(rep):
    """The import report as plain sentences, most important first.  [(level, text)] with level "", "warn" or "good"."""
    if not rep:
        return []
    out = []
    n_pdf, n_doc, n_pic = rep.get("words_in_pdf", 0), rep.get("words_in_document", 0), rep.get("words_in_pictures", 0)
    lost, extra, furniture = rep.get("words_not_found", 0), rep.get("words_extra", 0), rep.get("words_left_out_as_page_furniture", 0)
    pct = 100.0 * (1 - lost / n_pdf) if n_pdf else 100.0
    out.append(("good" if lost <= max(2, n_pdf * 0.01) else "warn", f"{pct:.1f} % of the PDF's {n_pdf:,} words are in the document ({lost:,} not found)."))
    if n_pic:
        out.append(("", f"{n_pic:,} more words are inside pictures (drawings and equations are kept as pictures, so they cannot be edited as text)."))
    if extra:
        out.append(("warn", f"{extra:,} words are in the document that were not in the PDF's text."))
    if furniture:
        out.append(("", f"{furniture:,} words were left out as page headers, footers or page numbers."))
    if rep.get("order_checked_words"):
        same = rep.get("order_same", 1.0)
        out.append(("good" if same >= 0.97 else "warn", f"Reading order matches the PDF's own for {same * 100:.1f} % of the words."))
    if rep.get("scanned_pages"):
        out.append(("warn", f"{rep['scanned_pages']} page(s) had no text (scans). They are not read: there is no text recognition (OCR) yet."))
    if rep.get("two_column_pages"):
        out.append(("", f"{rep['two_column_pages']} page(s) have two columns and were read left column first. A paragraph that continues from one column to the next is not joined."))
    if rep.get("joined_over_page_breaks"):
        out.append(("", f"{rep['joined_over_page_breaks']} paragraph(s) that ran over a page break were joined."))
    kinds = rep.get("blocks", {})
    if kinds:
        names = {"title": "title", "heading": "headings", "paragraph": "paragraphs", "list_item": "list items", "table": "tables", "figure": "pictures", "caption": "captions"}
        out.append(("", "Found: " + ", ".join(f"{v} {names.get(k, k)}" for k, v in kinds.items() if v) + "."))
    for note in rep.get("notes", []):
        out.append(("warn", note))
    return out


def render_crop(original, page, bbox, width=360, margin=18.0):
    """A picture of that part of the original PDF page (a little around the block) with the block outlined.  None when it cannot be made."""
    if not original or not page or not bbox or X.pymupdf is None:
        return None
    try:
        pdf = X.pymupdf.open(stream=original, filetype="pdf")
        try:
            pg = pdf[int(page) - 1]
            r = X.pymupdf.Rect(*bbox)
            clip = (r + (-margin, -margin * 2, margin, margin * 2)) & pg.rect
            if clip.is_empty:
                return None
            zoom = max(1.0, min(4.0, width / max(clip.width, 1.0)))              # never smaller than the original: the panel scrolls instead
            pm = pg.get_pixmap(matrix=X.pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False)
            img = QImage.fromData(pm.tobytes("png"))
        finally:
            pdf.close()
    except (RuntimeError, ValueError, IndexError):
        return None
    from PyQt6.QtGui import QPainter, QPen
    p = QPainter(img)
    p.setPen(QPen(QColor(ui_kit.ACCENT), 2))
    p.drawRect(round((r.x0 - clip.x0) * zoom), round((r.y0 - clip.y0) * zoom), round(r.width * zoom), round(r.height * zoom))
    p.end()
    return img


class ImportCheck(QWidget):
    """The panel at the right of a document that was read from a PDF: what the import found, and the original next to the block you are in."""

    def __init__(self):
        super().__init__()
        self.original = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        head = QLabel("Import check")
        head.setStyleSheet(f"font-weight:600; color:{ui_kit.INK};")
        lay.addWidget(head)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.RichText)
        self.summary.setAlignment(Qt.AlignmentFlag.AlignTop)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setWidget(self.summary)
        sc.setMinimumHeight(120)
        lay.addWidget(sc, 2)
        self.where = QLabel("")
        self.where.setStyleSheet(f"color:{ui_kit.MUTED};")
        self.where.setWordWrap(True)
        lay.addWidget(self.where)
        self.crop = QLabel("")
        self.crop.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        self.crop.setMinimumHeight(80)
        sc2 = QScrollArea()
        sc2.setWidgetResizable(True)
        sc2.setFrameShape(QFrame.Shape.NoFrame)
        sc2.setWidget(self.crop)
        lay.addWidget(sc2, 3)
        self.notes = QLabel("")
        self.notes.setWordWrap(True)
        self.notes.setStyleSheet(f"color:{ui_kit.WARN};")
        lay.addWidget(self.notes)

    def set_source(self, source, original):
        self.original = original
        rep = (source or {}).get("report")
        colours = {"": ui_kit.INK, "warn": ui_kit.WARN, "good": ui_kit.GOOD}
        lines = report_lines(rep)
        name = (source or {}).get("name", "")
        head = f"<p style='color:{ui_kit.MUTED}'>Read from <b>{name}</b> ({(source or {}).get('pages', '?')} pages).</p>" if source else ""
        self.summary.setText(head + "".join(f"<p style='color:{colours[lv]}'>{t}</p>" for lv, t in lines))
        self.show_block(None, None)

    def show_block(self, prov, notes):
        self.notes.setText("\n".join(notes or []))
        if not prov:
            self.where.setText("Click in the text to see where it was on the PDF page.")
            self.crop.clear()
            return
        self.where.setText(f"From page {prov.get('page')} of the PDF:")
        img = render_crop(self.original, prov.get("page"), prov.get("bbox"), width=max(240, self.width() - 40))
        if img is None:
            self.crop.setText("The original page is not available.")
        else:
            self.crop.setPixmap(QPixmap.fromImage(img))


# ---------------------------------------------------------------------------------------------------- small dialogs
class TableDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Insert table")
        form = QFormLayout(self)
        self.rows, self.cols = QSpinBox(), QSpinBox()
        self.rows.setRange(1, 200)
        self.cols.setRange(1, 30)
        self.rows.setValue(3)
        self.cols.setValue(3)
        self.header = QCheckBox("The first row is a heading")
        self.header.setChecked(True)
        form.addRow("Rows", self.rows)
        form.addRow("Columns", self.cols)
        form.addRow("", self.header)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)


class Editor(QTextEdit):
    """The pages.  Tab and Shift+Tab move a list item in and out; a picture that is pasted goes to the tab as a picture block.  The text is laid out on sheets of `page` (a QSizeF in
    pixels, set by the tab): Qt makes the editor lay the document out on one endless page as wide as the window whenever the window's width changes, so the sheet size is put back
    after each such change.  The desk between two sheets is drawn over the margins where one sheet ends and the next begins."""
    image_pasted = None                                                    # set by the tab: called with a QImage
    page = None                                                            # the QSizeF of one sheet, or None (not laid out in pages)

    def apply_page_size(self):
        if self.page is not None and self.document().pageSize() != self.page:
            self.document().setPageSize(self.page)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.apply_page_size()

    def showEvent(self, ev):
        super().showEvent(ev)
        self.apply_page_size()

    def paintEvent(self, ev):
        super().paintEvent(ev)
        if self.page is None or self.page.height() <= 0:
            return
        n = self.document().pageCount()
        if n < 2:
            return
        p = QPainter(self.viewport())
        top = -self.verticalScrollBar().value()
        for k in range(1, n):
            y = top + k * self.page.height()
            gap = QRectF(0.0, y - PAGE_GAP / 2.0, float(self.viewport().width()), float(PAGE_GAP))
            if not gap.intersects(QRectF(ev.rect())):
                continue
            p.fillRect(gap, QColor(DESK))
            p.setPen(QColor(EDGE))
            p.drawLine(0, round(gap.top()), self.viewport().width(), round(gap.top()))
            p.drawLine(0, round(gap.bottom()) - 1, self.viewport().width(), round(gap.bottom()) - 1)
        p.end()

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab) and not self.textCursor().currentTable():
            cur = self.textCursor()
            if cur.block().textList() is not None or cur.hasSelection():
                Q.change_depth(cur, -1 if (ev.key() == Qt.Key.Key_Backtab or ev.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 1)
                ev.accept()
                return
        super().keyPressEvent(ev)

    def canInsertFromMimeData(self, source):
        return source.hasImage() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source):
        if source.hasImage() and not source.hasText() and self.image_pasted is not None:
            img = source.imageData()
            if isinstance(img, QImage) and not img.isNull():
                self.image_pasted(img)
                return
        if source.hasText():
            self.textCursor().insertText(source.text())                    # text comes in plain: the page's own styles decide how it looks
            return
        super().insertFromMimeData(source)


# ---------------------------------------------------------------------------------------------------- the tab
class DocumentsTab(QWidget):
    installer = None

    def __init__(self, path=None):
        super().__init__()
        self.host = None
        self.path = None
        self.title_text = "Document"
        self.doc = M.new_document("")
        self.media = {}
        self.original = None
        self.unsaved_import = False
        self.block_file = None                  # the file of the Workbench block this tab works on (see attach_block_file)
        self.sheets_source = None               # what gives this block's Sheets data (see attach_sheets_source)
        self.version = 0                        # moves on with every change of the page and is never used twice (the live gate's "version", see dc_gate_tools)
        self.dialogs = []
        self.media_counter = 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.build_title())
        self.edit = Editor()
        self.edit.image_pasted = self.insert_qimage
        self.qdoc = self.edit.document()
        lay.addWidget(self.build_ribbon())
        lay.addWidget(self.build_find_row())
        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(5)
        self.outline_tree = QTreeWidget()
        self.outline_tree.setHeaderHidden(True)
        self.outline_tree.setMinimumWidth(150)
        self.outline_tree.itemClicked.connect(self.nav_clicked)
        self.split.addWidget(self.outline_tree)
        self.split.addWidget(self.build_page())
        self.check = ImportCheck()
        self.check.setMinimumWidth(240)
        self.split.addWidget(self.check)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        self.split.setStretchFactor(2, 0)
        self.split.setSizes([190, 680, 340])
        lay.addWidget(self.split, 1)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 8, 0)
        self.status = ui_kit.StatusLine("")
        bottom.addWidget(self.status, 1)
        self.n_words = 0
        self.count_lbl = QLabel("")
        self.count_lbl.setStyleSheet(f"color:{ui_kit.MUTED};")
        bottom.addWidget(self.count_lbl)
        lay.addLayout(bottom)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(350)
        self.timer.timeout.connect(self.refresh_outline)
        self.edit.cursorPositionChanged.connect(self.on_cursor)
        self.edit.currentCharFormatChanged.connect(lambda _f: self.sync_controls())
        self.qdoc.contentsChanged.connect(self.on_contents)
        self.qdoc.contentsChange.connect(self.on_change)      # (unlike contentsChanged it is silent when an edit block changed nothing)
        self.qdoc.modificationChanged.connect(lambda _m: self.update_title())
        self.qdoc.documentLayout().documentSizeChanged.connect(lambda _s: self.fit_height())
        self.qdoc.documentLayout().pageCountChanged.connect(lambda _n: self.fit_height())
        for key, fn in (("Ctrl+B", self.toggle_bold), ("Ctrl+I", self.toggle_italic), ("Ctrl+U", self.toggle_underline), ("Ctrl+F", self.show_find)):
            sc = QShortcut(QKeySequence(key), self.edit)
            sc.setContext(Qt.ShortcutContext.WidgetShortcut)
            sc.activated.connect(fn)
        self.check.setVisible(False)
        self.new_document()
        if path:
            self.open_path(path)

    # ------------------------------------------------------------------ building the window
    def build_title(self):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(8, 5, 8, 3)
        h.addWidget(ui_kit.kind_chip("Document", CHIP))
        self.title_lbl = QLabel("Document")
        self.title_lbl.setStyleSheet(f"font-weight:600; color:{ui_kit.INK};")
        h.addWidget(self.title_lbl)
        h.addStretch(1)
        return w

    def btn(self, key, text, slot=None, checkable=False, tip="", px=24, small=False):
        b = QToolButton()
        b.setIcon(I.icon(key, px if not small else 20))
        b.setIconSize(QSize(px, px) if not small else QSize(20, 20))
        b.setText(text)
        b.setCheckable(checkable)
        b.setToolTip(tip or text.replace("\n", " "))
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly if small else Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        b.setAutoRaise(True)
        if slot is not None:
            if checkable:
                b.clicked.connect(lambda _c=False, s=slot: s())
            else:
                b.clicked.connect(lambda _c=False, s=slot: s())
        b.setObjectName("btn_" + key)
        return b

    def group(self, title, rows):
        """A ribbon group: `rows` is a list of rows (each a list of widgets) and the caption goes under them."""
        f = QFrame()
        v = QVBoxLayout(f)
        v.setContentsMargins(6, 2, 6, 0)
        v.setSpacing(1)
        for row in rows:
            h = QHBoxLayout()
            h.setSpacing(1)
            for wdg in row:
                h.addWidget(wdg)
            h.addStretch(0)
            v.addLayout(h)
        cap = QLabel(title)
        cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cap.setStyleSheet(f"color:{ui_kit.MUTED}; font-size:10px;")
        v.addWidget(cap)
        return f

    def page(self, groups):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(4, 2, 4, 2)
        h.setSpacing(0)
        for i, g in enumerate(groups):
            if i:
                sep = QFrame()
                sep.setFrameShape(QFrame.Shape.VLine)
                sep.setStyleSheet(f"color:{ui_kit.LINE};")
                h.addWidget(sep)
            h.addWidget(g)
        h.addStretch(1)
        sc = QScrollArea()
        sc.setWidget(w)
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setFixedHeight(96)
        return sc

    def build_ribbon(self):
        self.ribbon = QTabWidget()
        self.ribbon.setDocumentMode(True)
        self.ribbon.setStyleSheet(RIBBON_QSS)
        b = self.btn
        self.b_undo = b("undo", "Undo", lambda: self.edit.undo(), small=True)
        self.b_redo = b("redo", "Redo", lambda: self.edit.redo(), small=True)
        self.font_box = QFontComboBox()
        self.font_box.setFixedWidth(150)
        self.font_box.setCurrentFont(QFont(Q.DEFAULT_FONT))
        self.font_box.activated.connect(lambda _i: self.set_font_family(self.font_box.currentFont().family()))
        self.size_box = QComboBox()
        self.size_box.setEditable(True)
        self.size_box.addItems(SIZES)
        self.size_box.setFixedWidth(64)
        self.size_box.setCurrentText("11")
        self.size_box.activated.connect(lambda _i: self.size_entered())
        self.size_box.lineEdit().editingFinished.connect(self.size_entered)
        self.b_bold = b("bold", "Bold", self.toggle_bold, True, "Bold (Ctrl+B)", small=True)
        self.b_ital = b("italic", "Italic", self.toggle_italic, True, "Italic (Ctrl+I)", small=True)
        self.b_under = b("underline", "Underline", self.toggle_underline, True, "Underline (Ctrl+U)", small=True)
        self.b_sup = b("sup", "Superscript", lambda: self.toggle_script("sup"), True, small=True)
        self.b_sub = b("sub", "Subscript", lambda: self.toggle_script("sub"), True, small=True)
        self.b_hl = b("highlight", "Highlight", self.toggle_highlight, True, small=True)
        self.b_col = b("color", "Text colour", self.pick_colour, False, small=True)
        self.b_bul = b("bullets", "Bulleted list", lambda: self.list_toggle(False), True, small=True)
        self.b_num = b("numbers", "Numbered list", lambda: self.list_toggle(True), True, small=True)
        self.b_out = b("outdent", "Decrease indent", lambda: self.indent(-1), small=True)
        self.b_in = b("indent", "Increase indent", lambda: self.indent(1), small=True)
        self.aligns = {k: b(k, k.capitalize(), (lambda kk=k: self.align(kk)), True, f"Align {k}", small=True) for k in ("left", "center", "right", "justify")}
        self.style_box = QComboBox()
        self.style_box.addItems([s[0] for s in STYLES])
        self.style_box.setFixedWidth(120)
        self.style_box.activated.connect(lambda i: self.apply_style_index(i))
        self.line_box = QComboBox()
        for text, mult in LINE_CHOICES:
            self.line_box.addItem(text, mult)
        self.line_box.setFixedWidth(120)
        self.line_box.setToolTip("Line spacing of the paragraphs: single, 1.5 lines or double. Text inside a table keeps single spacing.")
        self.line_box.activated.connect(lambda _i: self.set_line_spacing(self.line_box.currentData()))
        home = self.page([
            self.group("Undo", [[self.b_undo, self.b_redo]]),
            self.group("Clipboard", [[b("paste", "Paste", lambda: self.edit.paste()), b("cut", "Cut", lambda: self.edit.cut(), small=True),
                                      b("copy", "Copy", lambda: self.edit.copy(), small=True)]]),
            self.group("Font", [[self.font_box, self.size_box], [self.b_bold, self.b_ital, self.b_under, self.b_sup, self.b_sub, self.b_hl, self.b_col]]),
            self.group("Paragraph", [[self.b_bul, self.b_num, self.b_out, self.b_in], list(self.aligns.values())]),
            self.group("Style", [[self.style_box], [self.line_box]]),
            self.group("Find", [[b("find", "Find", self.show_find)]]),
        ])
        self.b_table = b("table", "Table", self.insert_table_dialog)
        tip = "Needs a Sheets block wired into the Sheets data cell of this Document block in the Workbench"
        self.b_sheet_table = b("sheet_table", "Table from\nSheets…", lambda: self.insert_from_sheets_dialog("table"), tip="A named range of a wired Sheets block as a table that follows it. " + tip)
        self.b_sheet_chart = b("sheet_chart", "Chart from\nSheets…", lambda: self.insert_from_sheets_dialog("chart"), tip="A chart of a wired Sheets block as a picture that follows it. " + tip)
        self.b_links = b("links", "Update\nlinks", self.update_links, tip="Writes the linked tables and pictures again from their Sheets blocks. " + tip)
        for w in (self.b_sheet_table, self.b_sheet_chart, self.b_links):
            w.setEnabled(False)
        self.table_btns = {
            "row_above": b("row_above", "Row above", lambda: self.table_op("row_above"), small=True), "row_below": b("row_below", "Row below", lambda: self.table_op("row_below"), small=True),
            "col_left": b("col_left", "Column left", lambda: self.table_op("col_left"), small=True), "col_right": b("col_right", "Column right", lambda: self.table_op("col_right"), small=True),
            "row_delete": b("row_delete", "Delete row", lambda: self.table_op("row_delete"), small=True), "col_delete": b("col_delete", "Delete column", lambda: self.table_op("col_delete"), small=True),
            "merge": b("merge", "Merge cells", lambda: self.table_op("merge"), small=True), "split": b("split", "Split cell", lambda: self.table_op("split"), small=True)}
        t = list(self.table_btns.values())
        insert = self.page([
            self.group("Insert", [[self.b_table, b("picture", "Picture", self.insert_picture_dialog), b("pagebreak", "Page\nbreak", self.insert_break)]]),
            self.group("Table", [t[:4], t[4:]]),
            self.group("From Sheets", [[self.b_sheet_table, self.b_sheet_chart, self.b_links]]),
        ])
        self.gate_box = QComboBox()
        for lv in GT.LEVELS:
            self.gate_box.addItem(GT.LABELS[lv], lv)
        self.gate_box.setToolTip("Lets Claude read this document, or read and change it, while it is open here. Off by default; it is for this document only.")
        self.gate_box.activated.connect(lambda _i: self.set_gate_level(self.gate_box.currentData()))
        self.b_check = b("check", "Import\ncheck", self.toggle_check, True)
        self.b_nav = b("nav", "Outline", self.toggle_nav, True)
        self.b_nav.setChecked(True)
        file_page = self.page([
            self.group("Document", [[b("open", "Open…", self.open_dialog), b("save", "Save", lambda: self.save()), b("saveas", "Save as…", lambda: self.save(as_new=True))]]),
            self.group("PDF", [[b("import", "Read a\nPDF…", self.import_dialog), b("pdf", "Save as\nPDF…", self.export_pdf_dialog)]]),
            self.group("Claude", [[QLabel("Claude may"), self.gate_box], [b("claude", "Connect…", self.connect_dialog, tip="How to let Claude Code or Claude Desktop use this door")]]),
        ])
        self.page_size = QComboBox()
        self.page_size.addItems(["Letter", "A4"])
        self.page_size.activated.connect(lambda _i: self.page_changed())
        self.margin_box = QDoubleSpinBox()
        self.margin_box.setRange(18.0, 144.0)
        self.margin_box.setSuffix(" pt")
        self.margin_box.setSingleStep(6.0)
        self.margin_box.setValue(72.0)
        self.margin_box.editingFinished.connect(self.page_changed)
        view = self.page([
            self.group("Show", [[self.b_nav, self.b_check]]),
            self.group("Page", [[QLabel("Size"), self.page_size], [QLabel("Margin"), self.margin_box]]),
        ])
        for name, pg in (("Home", home), ("Insert", insert), ("File", file_page), ("View", view)):
            self.ribbon.addTab(pg, name)
        return self.ribbon

    def build_find_row(self):
        self.find_row = QWidget()
        h = QHBoxLayout(self.find_row)
        h.setContentsMargins(8, 3, 8, 3)
        h.addWidget(QLabel("Find"))
        self.find_edit = QLineEdit()
        self.find_edit.setFixedWidth(260)
        self.find_edit.returnPressed.connect(lambda: self.find(True))
        h.addWidget(self.find_edit)
        for text, fwd in (("Previous", False), ("Next", True)):
            bt = QPushButton(text)
            bt.clicked.connect(lambda _c=False, f=fwd: self.find(f))
            h.addWidget(bt)
        self.find_note = QLabel("")
        self.find_note.setStyleSheet(f"color:{ui_kit.MUTED};")
        h.addWidget(self.find_note)
        h.addStretch(1)
        cl = QToolButton()
        cl.setText("×")
        cl.clicked.connect(lambda _c=False: self.find_row.setVisible(False))
        h.addWidget(cl)
        self.find_row.setVisible(False)
        return self.find_row

    def build_page(self):
        """The page: a white sheet, centred on a grey desk, as wide as the paper; it grows with the text and the desk scrolls."""
        self.desk = QScrollArea()
        self.desk.setWidgetResizable(True)
        self.desk.setFrameShape(QFrame.Shape.NoFrame)
        self.desk.setStyleSheet(f"QScrollArea{{background:{DESK};}}")
        holder = QWidget()
        holder.setStyleSheet(f"background:{DESK};")
        h = QHBoxLayout(holder)
        h.setContentsMargins(16, 16, 16, 16)
        h.addStretch(1)
        self.edit.setFrameShape(QFrame.Shape.NoFrame)
        self.edit.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.edit.setStyleSheet(f"QTextEdit{{background:white; color:black; border:1px solid {EDGE};}}")
        self.edit.setAcceptRichText(True)
        h.addWidget(self.edit, 0, Qt.AlignmentFlag.AlignTop)
        h.addStretch(1)
        self.desk.setWidget(holder)
        return self.desk

    # ------------------------------------------------------------------ the page
    def page_px(self):
        """(width, height) of one sheet in pixels: whole pixels, the same ones that the PDF's pages have (dc_qtpdf), so that a line breaks in the same place on both."""
        return Q.page_pixels(self.doc.get("page", {}).get("size", "letter"))

    def apply_page(self):
        w, h = self.page_px()
        self.qdoc.setDocumentMargin(float(self.doc["page"].get("margin_pt", 72)) * Q.PX)
        self.edit.setFixedWidth(round(w) + 2)                         # (+2: the border of the sheet)
        self.edit.page = QSizeF(w, h)
        self.edit.apply_page_size()
        self.qdoc.setUseDesignMetrics(True)
        self.fit_height()

    def fit_height(self):
        """The editor is as tall as its sheets: as many as the text needs, and at least one."""
        w, h = self.page_px()
        lay = self.qdoc.documentLayout()
        pages = max(1, lay.pageCount() if lay is not None else 1)
        self.edit.setFixedHeight(int(pages * h + 0.999) + 2)
        self.update_counts()
        self.edit.viewport().update()

    def page_of_cursor(self):
        """The number of the sheet the cursor is on (1 is the first)."""
        w, h = self.page_px()
        r = self.edit.cursorRect()
        return max(1, min(int((r.center().y() + self.edit.verticalScrollBar().value()) // h) + 1, max(1, self.qdoc.pageCount())))

    def update_counts(self):
        n = max(1, self.qdoc.pageCount())
        self.count_lbl.setText(f"Page {self.page_of_cursor()} of {n}, {self.n_words:,} words")

    def page_changed(self):
        size = "a4" if self.page_size.currentText() == "A4" else "letter"
        self.doc["page"] = {"size": size, "margin_pt": float(self.margin_box.value())}
        self.apply_page()
        self.qdoc.setModified(True)

    def sync_page_controls(self):
        pg = self.doc.get("page", {})
        self.page_size.setCurrentText("A4" if pg.get("size") == "a4" else "Letter")
        self.margin_box.setValue(float(pg.get("margin_pt", 72)))

    # ------------------------------------------------------------------ the document in and out
    def new_document(self):
        doc = M.new_document("")
        doc["blocks"] = [M.new_block(doc, "paragraph", "")]
        self.load_document(doc, {}, None, None, False, "Document")

    def attach_block_file(self, f):
        """The tab is the window of a Workbench block whose document is the file `f`: from now on it is saved there, and only there."""
        self.block_file = f
        self.path = f
        self.update_title()

    def load_document(self, doc, media, original, path, unsaved, title):
        if self.block_file:
            if path != self.block_file:
                unsaved = True                  # it came from somewhere else (a PDF, another file): it is the block's now, saved into the block and not over where it came from
            path = self.block_file
        self.doc = doc
        self.media = dict(media)
        self.original = original
        self.path = path
        self.unsaved_import = bool(unsaved)
        self.title_text = title
        Q.load_into(self.qdoc, doc, self.media)
        self.sync_page_controls()
        self.apply_page()
        src = doc.get("source")
        self.check.set_source(src, original)
        has = bool(src and src.get("kind") == "pdf")
        self.b_check.setEnabled(has)
        self.check.setVisible(has)
        self.b_check.setChecked(has)
        self.qdoc.setModified(False)
        self.version += 1
        self.edit.moveCursor(QTextCursor.MoveOperation.Start)
        self.refresh_outline()
        self.sync_controls()
        self.update_title()

    def current_model(self):
        """The document as it is on the page now, with the media it uses."""
        doc = Q.to_model(self.qdoc, self.doc, self.media)
        self.doc["_last_id"] = doc.get("_last_id", 0)
        used = M.media_used(doc)
        return doc, {n: self.media[n] for n in used if n in self.media}

    def open_path(self, path):
        low = path.lower()
        if low.endswith(".pdf"):
            return self.import_pdf(path)
        try:
            op = F.load(path)
        except (M.DocError, OSError) as ex:
            self.problem("Open", f"{os.path.basename(path)} could not be opened.\n\n{ex}")
            return False
        self.load_document(op.doc, op.media, op.original, path, False, os.path.basename(path))
        self.status.say(f"Opened {path}", "good")
        return True

    def import_pdf(self, path):
        dlg = QProgressDialog(f"Reading {os.path.basename(path)}…", "Cancel", 0, 100, self)
        dlg.setWindowTitle("Reading a PDF")
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(400)

        def progress(done, total):
            dlg.setMaximum(max(total, 1))
            dlg.setValue(done)
            dlg.setLabelText(f"Reading page {min(done + 1, total)} of {total}…")
            QApplication.processEvents()
            return not dlg.wasCanceled()
        try:
            res = IMP.import_pdf(path, progress=progress)
        except IMP.Cancelled:
            self.status.say("Reading the PDF was cancelled.", "warn")
            return False
        except IMP.Unavailable as ex:
            self.problem("Read a PDF", str(ex))
            return False
        except (M.DocError, OSError, RuntimeError, ValueError) as ex:
            self.problem("Read a PDF", f"{os.path.basename(path)} could not be read.\n\n{ex}")
            return False
        finally:
            dlg.close()
        stem = os.path.splitext(os.path.basename(path))[0]
        res.doc["title"] = res.doc.get("title") or stem
        self.load_document(res.doc, res.media, res.original, None, True, stem)
        rep = res.report
        bad = [t for lv, t in report_lines(rep) if lv == "warn"]
        self.status.say(f"Read {rep.get('pages', '?')} pages from {os.path.basename(path)}." + (f" {len(bad)} thing(s) to look at: see the import check." if bad else ""),
                        "warn" if bad else "good")
        return True

    def save(self, as_new=False):
        if as_new and self.block_file:
            return self.save_copy()
        p = self.path
        if not p or as_new:
            p = self.ask_save_path(self.path or (self.title_text if self.title_text != "Document" else "document") + ".opdoc")
            if not p:
                return False
            if not p.lower().endswith(".opdoc"):
                p += ".opdoc"
        try:
            doc, media = self.current_model()
            F.save(p, doc, media, self.original)
        except (M.DocError, OSError) as ex:
            self.status.say(f"Couldn't save: {ex}", "bad")
            return False
        self.path = p
        self.doc = doc
        self.unsaved_import = False
        self.qdoc.setModified(False)
        self.update_title()
        self.status.say(f"Saved {p}", "good")
        return True

    def save_copy(self):
        """Save as in a Workbench block: a copy of the document goes where the person says; the block keeps its own document and stays as it is."""
        base = os.path.splitext(self.title_text if self.title_text != "Document" else os.path.basename(self.block_file))[0] + ".opdoc"
        p = self.ask_save_path(base)
        if not p:
            return False
        if not p.lower().endswith(".opdoc"):
            p += ".opdoc"
        try:
            doc, media = self.current_model()
            F.save(p, doc, media, self.original)
        except (M.DocError, OSError) as ex:
            self.status.say(f"Couldn't save the copy: {ex}", "bad")
            return False
        self.status.say(f"Saved a copy as {p} (the document in the project is as it was; Save keeps it there).", "good")
        return True

    def ask_replace(self, p):
        """In a Workbench block: True when the person agrees that what is in the block is replaced by the file `p`."""
        r = QMessageBox.question(self, "Replace the document", f"Replace what is in this block with {os.path.basename(p)}?\n\nWhat is in the block now is lost unless it is saved as a copy first.",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        return r == QMessageBox.StandardButton.Yes

    def export_pdf(self, p):
        try:
            doc, _media = self.current_model()
            QP.to_pdf(self.qdoc, doc, p)
        except (M.DocError, OSError, RuntimeError, ValueError) as ex:
            self.status.say(f"Couldn't save the PDF: {ex}", "bad")
            return False
        notes = Q.losses(self.qdoc)
        self.status.say(f"Saved {p}." + ((" " + " ".join(notes)) if notes else ""), "warn" if notes else "good")
        return True

    # dialogs that a test replaces
    def ask_save_path(self, default):
        p, _ = QFileDialog.getSaveFileName(self, "Save", default, FILTER)
        return p

    def ask_open_path(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open", "", OPEN_FILTER)
        return p

    def ask_pdf_in(self):
        p, _ = QFileDialog.getOpenFileName(self, "Read a PDF", "", "PDF file (*.pdf)")
        return p

    def ask_pdf_out(self, default):
        p, _ = QFileDialog.getSaveFileName(self, "Save as PDF", default, "PDF file (*.pdf)")
        return p

    def ask_picture(self):
        p, _ = QFileDialog.getOpenFileName(self, "Insert picture", "", PICTURE_FILTER)
        return p

    def ask_table(self):
        d = TableDialog(self)
        if d.exec() != QDialog.DialogCode.Accepted:
            return None
        return d.rows.value(), d.cols.value(), d.header.isChecked()

    def ask_colour(self):
        c = QColorDialog.getColor(QColor(ui_kit.INK), self, "Text colour")
        return c.name() if c.isValid() else None

    def problem(self, title, text):
        self.status.say(text.split("\n")[0], "bad")
        QMessageBox.warning(self, title, text)

    def open_dialog(self):
        p = self.ask_open_path()
        if p:
            self.open_in_tab(p)

    def import_dialog(self):
        p = self.ask_pdf_in()
        if p:
            self.open_in_tab(p)

    def open_in_tab(self, p):
        """Opens in this tab when it is empty and unchanged, in a new tab of the program otherwise.  In a Workbench block it is always this tab (the block's document), after asking
        when there is something in it."""
        if self.block_file:
            if (self.is_dirty() or self.has_content()) and not self.ask_replace(p):
                return
            self.open_path(p)
            return
        if (self.is_dirty() or self.path or self.has_content()) and self.host is not None and hasattr(self.host, "new_addon_tab"):
            self.host.new_addon_tab("documents", p)
        else:
            self.open_path(p)

    def set_gate_level(self, level):
        """File > Claude: what Claude may do with THIS document ("off", "read", "edit").  The door opens with the first document that is open to Claude and shuts with the last."""
        try:
            GT.GATE.set_access(self, level)
        except OSError as ex:
            self.gate_box.setCurrentIndex(0)
            self.problem("Claude", f"The door could not be opened: {ex}")
            return False
        i = self.gate_box.findData(level)
        if i >= 0:
            self.gate_box.setCurrentIndex(i)
        st = GT.GATE.status()
        self.status.say({"off": "Claude can no longer see this document.", "read": f"Claude can read this document ({st['url']}).",
                         "edit": f"Claude can read and change this document; each change is one undo step ({st['url']})."}[level], "warn" if level != "off" else "good")
        return True

    def connect_dialog(self):
        import dc_gate_dialog as GD
        dlg = GD.GateDialog(self)
        self.dialogs.append(dlg)
        dlg.finished.connect(lambda _r, d=dlg: self.dialogs.remove(d) if d in self.dialogs else None)
        dlg.show()
        return dlg

    def has_content(self):
        return bool(self.qdoc.toPlainText().strip()) or self.qdoc.characterCount() > 1 and self.qdoc.begin().next().isValid()

    def export_pdf_dialog(self):
        base = os.path.splitext(self.title())[0] + ".pdf"
        p = self.ask_pdf_out(base)
        if p:
            if not p.lower().endswith(".pdf"):
                p += ".pdf"
            self.export_pdf(p)

    # ------------------------------------------------------------------ the shell's questions
    def title(self):
        return os.path.basename(self.path) if self.path else self.title_text

    def is_dirty(self):
        return self.qdoc.isModified() or self.unsaved_import

    # ---- the recovery copy and AutoSave (recovery_keeper.py, autosave.py): cheap questions that never change the document
    def rec_stamp(self):
        return (self.qdoc.revision(), self.qdoc.isModified(), self.unsaved_import)

    def rec_dump(self):
        """(file extension, the .opdoc file as bytes) of the document as it is on the page now, for the recovery copy.  Nothing about the tab changes."""
        doc, media = self.current_model()
        return ".opdoc", F.to_bytes(doc, media, self.original)

    def update_title(self):
        self.title_lbl.setText(self.title() + (" *" if self.is_dirty() else ""))

    def can_close(self):
        return True

    def do_undo(self):                                                    # (the program's Edit > Undo / Redo)
        self.edit.undo()

    def do_redo(self):
        self.edit.redo()

    def shutdown(self):
        GT.GATE.set_access(self, "off")
        self.timer.stop()
        for d in list(self.dialogs):
            d.close()

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key.Key_S and ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.save()
            ev.accept()
            return
        super().keyPressEvent(ev)

    # ------------------------------------------------------------------ outline, counts, the import check
    def on_change(self, _pos, _removed, _added):
        self.version += 1

    def on_contents(self):
        self.timer.start()
        self.update_title()

    def refresh_outline(self):
        self.outline_tree.clear()
        stack = []
        blk = self.qdoc.begin()
        n_words = 0
        while blk.isValid():
            t = blk.text()
            n_words += len(re.findall(r"\w+", t))
            kind = blk.blockFormat().property(Q.P_KIND)
            if kind in ("title", "heading") and t.strip():
                level = 0 if kind == "title" else (blk.blockFormat().headingLevel() or 1)
                it = QTreeWidgetItem([t.strip()[:80]])
                it.setData(0, Qt.ItemDataRole.UserRole, blk.position())
                while stack and stack[-1][0] >= level:
                    stack.pop()
                (stack[-1][1].addChild(it) if stack else self.outline_tree.addTopLevelItem(it))
                stack.append((level, it))
            blk = blk.next()
        self.outline_tree.expandAll()
        self.n_words = n_words
        self.update_counts()

    def nav_clicked(self, item, _col=0):
        pos = item.data(0, Qt.ItemDataRole.UserRole)
        if pos is None:
            return
        cur = self.edit.textCursor()
        cur.setPosition(int(pos))
        self.edit.setTextCursor(cur)
        self.follow_cursor()
        self.edit.setFocus()

    def follow_cursor(self):
        r = self.edit.cursorRect()
        pt = self.edit.mapTo(self.desk.widget(), r.center())
        self.desk.ensureVisible(pt.x(), pt.y(), 40, 80)

    def on_cursor(self):
        self.sync_controls()
        self.follow_cursor()
        self.update_counts()
        if self.check.isVisible():
            bf = self.edit.textCursor().blockFormat()
            tbl = self.edit.textCursor().currentTable()
            src = tbl.format() if tbl is not None else bf
            prov, notes = Q._json(src, Q.P_PROV, None), Q._json(src, Q.P_NOTES, [])
            self.check.show_block(prov, notes)

    def toggle_nav(self):
        self.outline_tree.setVisible(self.b_nav.isChecked())

    def toggle_check(self):
        self.check.setVisible(self.b_check.isChecked())
        if self.check.isVisible():
            self.on_cursor()

    # ------------------------------------------------------------------ the ribbon's controls follow the cursor
    def sync_controls(self):
        cur = self.edit.textCursor()
        f = self.edit.currentCharFormat()
        va = f.verticalAlignment()
        pairs = ((self.b_bold, f.fontWeight() >= 600), (self.b_ital, f.fontItalic()), (self.b_under, f.fontUnderline()),
                 (self.b_sup, va == QTextCharFormat.VerticalAlignment.AlignSuperScript), (self.b_sub, va == QTextCharFormat.VerticalAlignment.AlignSubScript),
                 (self.b_hl, f.background().style() != Qt.BrushStyle.NoBrush))
        for b, on in pairs:
            b.blockSignals(True)
            b.setChecked(bool(on))
            b.blockSignals(False)
        fam = Q.family_of(f) or Q.DEFAULT_FONT
        self.font_box.blockSignals(True)
        self.font_box.setCurrentFont(QFont(fam))
        self.font_box.blockSignals(False)
        self.size_box.blockSignals(True)
        sz = f.fontPointSize() or Q.DEFAULT_SIZE
        self.size_box.setCurrentText(f"{sz:g}")
        self.size_box.blockSignals(False)
        lk = Q.list_kind(cur)
        for b, on in ((self.b_bul, lk == "bullet"), (self.b_num, lk == "number")):
            b.blockSignals(True)
            b.setChecked(on)
            b.blockSignals(False)
        al = self.edit.alignment()
        cur_al = "center" if al & Qt.AlignmentFlag.AlignHCenter else "right" if al & Qt.AlignmentFlag.AlignRight else "justify" if al & Qt.AlignmentFlag.AlignJustify else "left"
        for k, b in self.aligns.items():
            b.blockSignals(True)
            b.setChecked(k == cur_al)
            b.blockSignals(False)
        line = Q.line_of(cur.blockFormat())
        li = next((i for i, (_t, m) in enumerate(LINE_CHOICES) if abs(m - line) < 0.01), -1)
        self.line_box.blockSignals(True)
        self.line_box.setCurrentIndex(li)
        self.line_box.setPlaceholderText("" if li >= 0 else f"{line:g} lines")
        self.line_box.blockSignals(False)
        kind, level = Q.kind_of_block(cur.block())
        idx = 0
        for i, (_n, k, lv) in enumerate(STYLES):
            if k == kind and (k != "heading" or lv == level):
                idx = i
        self.style_box.blockSignals(True)
        self.style_box.setCurrentIndex(idx)
        self.style_box.blockSignals(False)
        in_table = cur.currentTable() is not None
        for b in self.table_btns.values():
            b.setEnabled(in_table)

    # ------------------------------------------------------------------ editing
    def merge(self, fmt):
        cur = self.edit.textCursor()
        if not cur.hasSelection():
            cur.select(QTextCursor.SelectionType.WordUnderCursor)
            if cur.hasSelection() and cur.selectedText().strip():
                cur.mergeCharFormat(fmt)
        else:
            cur.mergeCharFormat(fmt)
        self.edit.mergeCurrentCharFormat(fmt)

    def toggle_bold(self):
        f = QTextCharFormat()
        f.setFontWeight(QFont.Weight.Normal if self.edit.currentCharFormat().fontWeight() >= 600 else QFont.Weight.Bold)
        self.merge(f)
        self.sync_controls()

    def toggle_italic(self):
        f = QTextCharFormat()
        f.setFontItalic(not self.edit.currentCharFormat().fontItalic())
        self.merge(f)
        self.sync_controls()

    def toggle_underline(self):
        f = QTextCharFormat()
        f.setFontUnderline(not self.edit.currentCharFormat().fontUnderline())
        self.merge(f)
        self.sync_controls()

    def toggle_script(self, which):
        want = QTextCharFormat.VerticalAlignment.AlignSuperScript if which == "sup" else QTextCharFormat.VerticalAlignment.AlignSubScript
        f = QTextCharFormat()
        f.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignNormal if self.edit.currentCharFormat().verticalAlignment() == want else want)
        self.merge(f)
        self.sync_controls()

    def toggle_highlight(self):
        from PyQt6.QtGui import QBrush
        f = QTextCharFormat()
        if self.edit.currentCharFormat().background().style() != Qt.BrushStyle.NoBrush:
            f.setBackground(QBrush(Qt.BrushStyle.NoBrush))
        else:
            f.setBackground(QBrush(QColor(HIGHLIGHT).lighter(190)))
        self.merge(f)
        self.sync_controls()

    def pick_colour(self):
        c = self.ask_colour()
        if c:
            from PyQt6.QtGui import QBrush
            f = QTextCharFormat()
            f.setForeground(QBrush(QColor(c)))
            self.merge(f)

    def set_font_family(self, fam):
        f = QTextCharFormat()
        f.setFontFamilies([fam])
        self.merge(f)
        self.edit.setFocus()

    def size_entered(self):
        try:
            v = float(self.size_box.currentText().replace(",", "."))
        except ValueError:
            self.sync_controls()
            return
        if not 4 <= v <= 400:
            self.status.say("A text size is between 4 and 400 points.", "warn")
            self.sync_controls()
            return
        f = QTextCharFormat()
        f.setFontPointSize(v)
        self.merge(f)
        self.edit.setFocus()

    def align(self, kind):
        self.edit.setAlignment(Q.ALIGN_TO_QT[kind])
        self.sync_controls()

    def set_line_spacing(self, mult):
        cur = self.edit.textCursor()
        n = Q.set_line_spacing(cur, float(mult))
        if not n:
            self.status.say("Line spacing is for paragraphs outside tables; text in a table cell keeps single spacing.", "warn")
        self.sync_controls()
        self.edit.setFocus()

    def list_toggle(self, ordered):
        Q.toggle_list(self.edit.textCursor(), ordered)
        self.sync_controls()

    def indent(self, delta):
        Q.change_depth(self.edit.textCursor(), delta)
        self.sync_controls()

    def apply_style_index(self, i):
        _name, kind, level = STYLES[i]
        cur = self.edit.textCursor()
        cur.beginEditBlock()
        for blk in Q.blocks_in(cur):
            c = QTextCursor(blk)
            if kind != "paragraph" and blk.textList() is not None:
                blk.textList().remove(blk)
            if kind == "paragraph" and blk.textList() is not None:
                continue
            Q.apply_style(c, kind, level)
        cur.endEditBlock()
        self.edit.setFocus()
        self.sync_controls()
        self.refresh_outline()

    def insert_table_dialog(self):
        res = self.ask_table()
        if res:
            rows, cols, header = res
            Q.insert_table(self.edit.textCursor(), rows, cols, header)

    def table_op(self, op):
        cur = self.edit.textCursor()
        t = cur.currentTable()
        if t is None:
            return
        cell = t.cellAt(cur)
        if op == "row_above":
            t.insertRows(cell.row(), 1)
        elif op == "row_below":
            t.insertRows(cell.row() + cell.rowSpan(), 1)
        elif op == "col_left":
            t.insertColumns(cell.column(), 1)
        elif op == "col_right":
            t.insertColumns(cell.column() + cell.columnSpan(), 1)
        elif op == "row_delete":
            if t.rows() > 1:
                t.removeRows(cell.row(), 1)
            else:
                self.status.say("A table keeps at least one row.", "warn")
        elif op == "col_delete":
            if t.columns() > 1:
                t.removeColumns(cell.column(), 1)
            else:
                self.status.say("A table keeps at least one column.", "warn")
        elif op == "merge":
            if cur.hasSelection():
                t.mergeCells(cur)
            else:
                self.status.say("Select the cells to merge first.", "warn")
        elif op == "split":
            if cell.rowSpan() > 1 or cell.columnSpan() > 1:
                t.splitCell(cell.row(), cell.column(), 1, 1)
            else:
                self.status.say("This cell is not merged.", "warn")

    def insert_picture_dialog(self):
        p = self.ask_picture()
        if not p:
            return
        try:
            with open(p, "rb") as f:
                data = f.read()
        except OSError as ex:
            self.problem("Insert picture", f"The picture could not be read.\n\n{ex}")
            return
        img = QImage.fromData(data)
        if img.isNull():
            self.problem("Insert picture", f"{os.path.basename(p)} is not a picture this program can read.")
            return
        ext = os.path.splitext(p)[1].lower()
        self.add_picture(img, data if ext in (".png", ".jpg", ".jpeg") else None, ext.lstrip(".") if ext in (".png", ".jpg", ".jpeg") else "png", os.path.basename(p))

    def insert_qimage(self, img):
        self.add_picture(img, None, "png", "pasted picture")

    def add_picture(self, img, raw, ext, alt):
        from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QUrl
        if raw is None:
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            img.save(buf, "PNG")
            raw, ext = bytes(ba), "png"
        self.media_counter += 1
        while f"media/img{self.media_counter}.{ext}" in self.media:
            self.media_counter += 1
        name = f"media/img{self.media_counter}.{ext}"
        self.media[name] = raw
        self.qdoc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), img)
        w_pt, h_pt = img.width() * 0.75, img.height() * 0.75              # 96 dpi pictures
        avail = M.PAGE_SIZES[self.doc["page"]["size"]][0] - 2 * float(self.doc["page"].get("margin_pt", 72))
        if w_pt > avail:
            h_pt *= avail / w_pt
            w_pt = avail
        Q.insert_figure(self.edit.textCursor(), name, w_pt, h_pt, alt)

    def insert_break(self):
        Q.insert_page_break(self.edit.textCursor())

    # ------------------------------------------------------------------ tables and pictures that follow a Sheets block (the Workbench, dc_link.py)
    def attach_sheets_source(self, src):
        """The tab is the window of a Workbench Document block: `src.fetch()` gives what the Sheets blocks wired into its Sheets data cell have ({block id: {"title", "tables", "charts",
        "notes", "skipped"}}, see dc_link.py).  The buttons From Sheets work from now on."""
        self.sheets_source = src
        for w in (self.b_sheet_table, self.b_sheet_chart, self.b_links):
            w.setEnabled(src is not None)

    def sheet_choices(self, kind):
        """[(block id, key, text)] of the tables or charts that the wired Sheets blocks give, and [reasons] for what was left out."""
        if self.sheets_source is None:
            return [], ["This document is not a Document block with a Sheets block wired into it."]
        out, why = [], []
        srcs = self.sheets_source.fetch()
        if not srcs:
            why.append("No Sheets block is wired into this block: draw a wire from the Document cell of a Sheets block to the Sheets data cell of this one.")
        for nid, src in srcs.items():
            for key, item in (src.get("tables" if kind == "table" else "charts") or {}).items():
                out.append((nid, key, f"{src.get('title', nid)}: {item.get('title', key)}"))
            why += [f"{src.get('title', nid)}: {k}: {r}" for k, r in src.get("skipped_tables" if kind == "table" else "skipped_charts", [])]
            why += [f"{src.get('title', nid)}: {n}" for n in src.get("notes", [])] if kind == "chart" else []
        return out, why

    def ask_sheet_item(self, kind, choices):
        """The index of the table or chart the person picks from `choices` ([text]), or None."""
        d = QDialog(self)
        d.setWindowTitle("Table from Sheets" if kind == "table" else "Chart from Sheets")
        lay = QVBoxLayout(d)
        lay.addWidget(QLabel("Pick one. It is put in at the cursor and follows the Sheets block: Update Project writes it again when the sheet changes."))
        lst = QListWidget()
        lst.addItems(choices)
        lst.setCurrentRow(0)
        lst.itemDoubleClicked.connect(lambda _it: d.accept())
        lay.addWidget(lst)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        lay.addWidget(bb)
        if d.exec() != QDialog.DialogCode.Accepted or lst.currentRow() < 0:
            return None
        return lst.currentRow()

    def insert_from_sheets_dialog(self, kind):
        choices, why = self.sheet_choices(kind)
        if not choices:
            what = "named range (Sheets: Formulas > Names)" if kind == "table" else "chart"
            self.status.say(f"There is no {what} to take from the wired Sheets blocks." + ("  " + " ".join(why[:2]) if why else ""), "warn")
            return False
        i = self.ask_sheet_item(kind, [c[2] for c in choices])
        if i is None:
            return False
        return self.insert_from_sheets(choices[i][0], kind, choices[i][1])

    def insert_from_sheets(self, node_id, kind, key):
        """Puts the named range (kind "table") or the chart (kind "chart") `key` of the Sheets block `node_id` in at the cursor, linked to it.  -> True when it was put in."""
        src = (self.sheets_source.fetch() if self.sheets_source is not None else {}).get(node_id)
        item = ((src or {}).get("tables" if kind == "table" else "charts") or {}).get(key)
        if item is None:
            self.status.say(f"'{key}' is not in the wired Sheets block any more.", "bad")
            return False
        cur = self.edit.textCursor()
        bid = M.next_id(self.doc)
        if kind == "table":
            L.insert_table(self.qdoc, cur, item, node_id, bid)
        else:
            L.insert_chart(self.qdoc, self.media, cur, item, node_id, bid, self.doc.get("page"))
        self.status.say(f"Put in {item.get('title', key)} from {src.get('title', node_id)}. It follows the Sheets block: Update Project writes it again when that changes (text typed into it is replaced then).", "good")
        return True

    def sync_links(self, sources):
        """Writes the linked tables and pictures of this document again where their sources changed (ONE undo step).  -> dc_link.Report"""
        rep = L.sync(self.qdoc, self.media, sources, self.doc.get("page"))
        if rep.changed:
            self.version += 1
        return rep

    def update_links(self):
        if self.sheets_source is None:
            self.status.say("This document is not a Document block with a Sheets block wired into it.", "warn")
            return None
        rep = self.sync_links(self.sheets_source.fetch())
        self.status.say("Linked tables and pictures: " + rep.text(), "good" if not rep.missing else "warn")
        return rep

    # ------------------------------------------------------------------ find
    def show_find(self):
        self.find_row.setVisible(True)
        cur = self.edit.textCursor()
        if cur.hasSelection():
            self.find_edit.setText(cur.selectedText())
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    def find(self, forward=True):
        text = self.find_edit.text()
        if not text:
            return False
        flags = QTextDocument.FindFlag(0) if forward else QTextDocument.FindFlag.FindBackward
        if self.edit.find(text, flags):
            self.find_note.setText("")
            return True
        cur = self.edit.textCursor()
        self.edit.moveCursor(QTextCursor.MoveOperation.Start if forward else QTextCursor.MoveOperation.End)
        if self.edit.find(text, flags):
            self.find_note.setText("Went round to the other end.")
            return True
        self.edit.setTextCursor(cur)
        self.find_note.setText("Not found.")
        return False


def make_tab(path=None):
    return DocumentsTab(path)
