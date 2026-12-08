"""
dc_qt.py - the document (dc_model) in a Qt text document, and back.  The editor window (dc_tab) edits a QTextDocument; this module is the only place that knows how a block of
the model looks there.

    load_into(qdoc, doc, media)       fills the QTextDocument (it is cleared first; undo history starts empty and the document is not "modified")
    to_model(qdoc, base, media)       -> a new model document read from the QTextDocument; `base` is the document it was loaded from (its title, page and source are kept)
    style_of(kind, level)             -> Style: the size, weight, alignment and spacing a kind of block has
    apply_style(cursor, kind, level)  gives the block under the cursor (and its text) the style of that kind of block

Where the model's data lives in Qt: the kind of a block, its id, where it came from in the PDF (prov), the import's notes and the LINK of a table or picture that follows a Sheets
data block of the Workbench (dc_link.py) are properties of the block's (or table's) format, so they
follow the block through typing, splitting and moving (a block that is split gets a fresh id and no prov for the new half).  A figure is a block that holds one picture
(a resource called media/...).  A table is a QTextTable.  A page break is a small grey line of text that the export ignores.  Lists are QTextLists, one per nesting level.

What the model keeps and Qt does not: nothing is lost on a round trip of what the editor can make (tests/test_documents_bridge.py).  What Qt keeps and the model does not (an
inline picture in the middle of a line, a table inside a table, a text frame) is dropped when the document is read back, and to_model returns the plain sentences for it
in the second result of `losses(qdoc)`.
"""
import json
import re
from collections import namedtuple

from PyQt6.QtCore import QUrl, Qt
from PyQt6.QtGui import (QBrush, QColor, QFont, QImage, QPageSize, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat, QTextImageFormat, QTextListFormat,
                         QTextTable, QTextTableFormat, QTextLength)

import dc_model as M

PX = 96.0 / 72.0                                                    # one point in the document's pixels
UP = QTextFormat.Property.UserProperty.value
P_KIND, P_ID, P_PROV, P_NOTES, P_MATH, P_HEADER, P_EQ, P_ALT, P_LINK = (UP + i for i in range(1, 10))
DEFAULT_FONT, DEFAULT_SIZE = "Arial", 11.0
BREAK_TEXT = "· · ·   page break   · · ·"
ORDERED_STYLES = (QTextListFormat.Style.ListDecimal, QTextListFormat.Style.ListLowerAlpha, QTextListFormat.Style.ListUpperAlpha,
                  QTextListFormat.Style.ListLowerRoman, QTextListFormat.Style.ListUpperRoman)
ALIGN_TO_QT = {"left": Qt.AlignmentFlag.AlignLeft, "center": Qt.AlignmentFlag.AlignHCenter, "right": Qt.AlignmentFlag.AlignRight, "justify": Qt.AlignmentFlag.AlignJustify}
Style = namedtuple("Style", "size bold italic align before after")
HEADING_STYLES = {1: Style(18, True, False, "left", 14, 6), 2: Style(14, True, False, "left", 12, 5), 3: Style(12, True, False, "left", 10, 4),
                  4: Style(11, True, False, "left", 8, 3), 5: Style(11, True, True, "left", 8, 3), 6: Style(10, True, False, "left", 8, 3)}


def page_pixels(size):
    """(width, height) of a sheet of paper ("letter" or "a4") in the document's pixels (96 to the inch), in whole pixels: the very numbers the PDF writer has for the same paper
    (dc_qtpdf), so that the text is laid out on the same width for the screen and for the PDF."""
    pid = QPageSize.PageSizeId.A4 if size == "a4" else QPageSize.PageSizeId.Letter
    s = QPageSize(pid).sizePixels(96)
    return float(s.width()), float(s.height())


def style_of(kind, level=1):
    if kind == "title":
        return Style(22, True, False, "center", 0, 12)
    if kind == "heading":
        return HEADING_STYLES[min(max(int(level), 1), 6)]
    if kind == "caption":
        return Style(10, False, False, "left", 3, 9)
    if kind == "page_break":
        return Style(8, False, False, "center", 6, 6)
    return Style(DEFAULT_SIZE, False, False, "left", 0, 6)


def _align_name(fmt):
    a = fmt.alignment()
    if a & Qt.AlignmentFlag.AlignHCenter:
        return "center"
    if a & Qt.AlignmentFlag.AlignRight:
        return "right"
    if a & Qt.AlignmentFlag.AlignJustify:
        return "justify"
    return "left"


# ---------------------------------------------------------------------------------------------------- the model into Qt
def char_format(run, base):
    f = QTextCharFormat()
    f.setFontFamilies([run.get("font") or DEFAULT_FONT])
    f.setFontPointSize(float(run.get("size") or base.size))
    f.setFontWeight(QFont.Weight.Bold if (run.get("b") or base.bold) else QFont.Weight.Normal)
    f.setFontItalic(bool(run.get("i") or base.italic))
    f.setFontUnderline(bool(run.get("u")))
    if run.get("sup"):
        f.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignSuperScript)
    elif run.get("sub"):
        f.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignSubScript)
    if run.get("hl"):
        f.setBackground(QBrush(QColor(run["hl"])))
    if run.get("color"):
        f.setForeground(QBrush(QColor(run["color"])))
    if run.get("math"):
        f.setProperty(P_MATH, True)
    return f


def block_format(b, st=None):
    kind = b.get("kind", "paragraph")
    st = st or style_of(kind, b.get("level", 1))
    f = QTextBlockFormat()
    f.setProperty(P_KIND, kind)
    f.setProperty(P_ID, b.get("id", ""))
    if b.get("prov"):
        f.setProperty(P_PROV, json.dumps(b["prov"]))
    if b.get("notes"):
        f.setProperty(P_NOTES, json.dumps(b["notes"]))
    f.setAlignment(ALIGN_TO_QT[b.get("align", st.align)])
    f.setTopMargin(st.before * PX)
    f.setBottomMargin(st.after * PX)
    if kind == "heading":
        f.setHeadingLevel(int(b.get("level", 1)))
    if b.get("indent"):
        f.setTextIndent(float(b["indent"]) * PX)
    if b.get("line") and abs(float(b["line"]) - 1.0) > 0.004:
        set_line(f, float(b["line"]))
    if kind == "page_break":
        f.setPageBreakPolicy(QTextBlockFormat.PageBreakFlag.PageBreak_AlwaysAfter)
    return f


def set_line(fmt, mult):
    """Line spacing of a block format as a multiple of single spacing (Qt: proportional height, in percent of the font's own line height; 1.0 is single)."""
    if abs(mult - 1.0) <= 0.004:
        fmt.setLineHeight(0.0, QTextBlockFormat.LineHeightTypes.SingleHeight.value)
    else:
        fmt.setLineHeight(round(mult * 100.0, 1), QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)


def line_of(fmt):
    """The line spacing of a block format as a multiple of single spacing (1.0 for single)."""
    if fmt.lineHeightType() == QTextBlockFormat.LineHeightTypes.ProportionalHeight.value and fmt.lineHeight() > 0:
        return round(fmt.lineHeight() / 100.0, 2)
    return 1.0


def _insert_runs(cursor, runs, base):
    for r in runs or []:
        cursor.insertText(r["text"].replace("\n", " "), char_format(r, base))


def load_into(qdoc, doc, media):
    qdoc.blockSignals(True)
    qdoc.setUndoRedoEnabled(False)
    qdoc.clear()
    qdoc.setDefaultFont(QFont(DEFAULT_FONT, int(DEFAULT_SIZE)))
    qdoc.setDocumentMargin(0)
    for name, data in media.items():
        img = QImage.fromData(data)
        qdoc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), img)
    pg = doc.get("page", {})
    avail = max(36.0, M.PAGE_SIZES.get(pg.get("size", "letter"), M.PAGE_SIZES["letter"])[0] - 2 * float(pg.get("margin_pt", 72)))     # the text's width in points
    cur = QTextCursor(qdoc)
    fresh = True                                                     # the (empty) block the cursor is in has not been used yet
    lists = {}                                                       # depth -> the QTextList that the next item of that depth joins
    for b in doc.get("blocks", []):
        kind = b.get("kind")
        if kind != "list_item":
            lists.clear()
        if kind == "table":
            if fresh:                                                # Qt keeps the empty block it stands in in front of the table: mark it, so that it is not read back
                gap = QTextBlockFormat()
                gap.setProperty(P_KIND, "gap")
                cur.setBlockFormat(gap)
            _insert_table(cur, qdoc, b)                              # (after a block with text, Qt puts the table behind that block: nothing to add)
            cur.movePosition(QTextCursor.MoveOperation.End)
            fresh = True
            continue
        st = style_of(kind, b.get("level", 1))
        bf = block_format(b, st)
        if fresh:
            cur.setBlockFormat(bf)
            cur.setBlockCharFormat(QTextCharFormat())
        else:
            cur.insertBlock(bf, QTextCharFormat())
        fresh = False
        if kind in M.TEXT_KINDS:
            base = st
            if kind == "list_item":
                depth, ordered = int(b.get("depth", 0)), bool(b.get("ordered"))
                lf = QTextListFormat()
                lf.setStyle(QTextListFormat.Style.ListDecimal if ordered else QTextListFormat.Style.ListDisc)
                lf.setIndent(depth + 1)
                for d in [d for d in lists if d > depth]:
                    del lists[d]
                lst = lists.get(depth)
                if lst is not None and (lst.format().style() in ORDERED_STYLES) == ordered:
                    lst.add(cur.block())
                else:
                    lists[depth] = cur.createList(lf)
            _insert_runs(cur, b.get("runs"), base)
        elif kind == "figure":
            f = QTextImageFormat()
            f.setName(b["image"])
            fw, fh = float(b["w"]), float(b["h"])
            if fw > avail and fw > 0:                                # a picture wider than the text is scaled to the text's width (it would be cut at the page edge)
                fh, fw = fh * avail / fw, avail
            f.setWidth(fw * PX)
            f.setHeight(fh * PX)
            cur.insertImage(f)
            cur.block()
            bf2 = cur.blockFormat()
            bf2.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            bf2.setProperty(P_ALT, b.get("alt", ""))
            bf2.setProperty(P_EQ, bool(b.get("eq")))
            if b.get("link"):
                bf2.setProperty(P_LINK, json.dumps(b["link"]))
            cur.setBlockFormat(bf2)
        elif kind == "page_break":
            cf = QTextCharFormat()
            cf.setFontPointSize(st.size)
            cf.setForeground(QBrush(QColor("#7a869c")))
            cur.insertText(BREAK_TEXT, cf)
    qdoc.setUndoRedoEnabled(True)
    qdoc.blockSignals(False)
    qdoc.setModified(False)
    qdoc.clearUndoRedoStacks()


def _insert_table(cur, qdoc, b):
    """Puts the table of the model block `b` in at the cursor and returns the QTextTable."""
    tf = QTextTableFormat()
    tf.setBorder(0.6)
    tf.setBorderStyle(QTextTableFormat.BorderStyle.BorderStyle_Solid)
    tf.setCellPadding(3)
    tf.setCellSpacing(0)
    tf.setBorderCollapse(True)
    tf.setWidth(QTextLength(QTextLength.Type.PercentageLength, 100))
    tf.setProperty(P_KIND, "table")
    tf.setProperty(P_ID, b.get("id", ""))
    tf.setProperty(P_HEADER, bool(b.get("header")))
    if b.get("prov"):
        tf.setProperty(P_PROV, json.dumps(b["prov"]))
    if b.get("notes"):
        tf.setProperty(P_NOTES, json.dumps(b["notes"]))
    if b.get("link"):
        tf.setProperty(P_LINK, json.dumps(b["link"]))
    table = cur.insertTable(int(b["rows"]), int(b["cols"]), tf)
    cells = sorted(b.get("cells", []), key=lambda c: (c["r"], c["c"]))
    for c in cells:                                                  # merge first, so that a spanned cell has one place to be filled
        if c.get("rs", 1) > 1 or c.get("cs", 1) > 1:
            table.mergeCells(c["r"], c["c"], c.get("rs", 1), c.get("cs", 1))
    for c in cells:
        cell = table.cellAt(c["r"], c["c"])
        cf = cell.format().toTableCellFormat()
        if c.get("fill"):
            cf.setBackground(QBrush(QColor(c["fill"])))
        cell.setFormat(cf)
        cc = cell.firstCursorPosition()
        bf = QTextBlockFormat()
        bf.setAlignment(ALIGN_TO_QT.get(c.get("align", "left"), Qt.AlignmentFlag.AlignLeft))
        cc.setBlockFormat(bf)
        base = style_of("paragraph")
        _insert_runs(cc, [dict(r, **({"b": True} if (b.get("header") and c["r"] == 0) else {})) for r in c.get("runs", [])], base._replace(size=10))
    return table


# ---------------------------------------------------------------------------------------------------- Qt into the model
def family_of(fmt):
    """The first font family a character format names, or "" (PyQt6 crashes when fontFamilies() is asked of a format that has none, so it is asked only when set)."""
    if fmt.hasProperty(QTextFormat.Property.FontFamilies):
        fams = fmt.fontFamilies()
        if fams:
            return fams[0]
    return ""


def _runs_of_block(block, base):
    runs = []
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        it += 1
        f = frag.charFormat()
        text = frag.text().replace(" ", "\n")
        if f.isImageFormat():
            continue
        text = text.replace("￼", "")
        if not text:
            continue
        fmt = {}
        if f.fontWeight() >= 600 and not base.bold:
            fmt["b"] = True
        if f.fontItalic() and not base.italic:
            fmt["i"] = True
        if f.fontUnderline():
            fmt["u"] = True
        va = f.verticalAlignment()
        if va == QTextCharFormat.VerticalAlignment.AlignSuperScript:
            fmt["sup"] = True
        elif va == QTextCharFormat.VerticalAlignment.AlignSubScript:
            fmt["sub"] = True
        if f.property(P_MATH):
            fmt["math"] = True
        if f.background().style() != Qt.BrushStyle.NoBrush:
            fmt["hl"] = f.background().color().name()
        if f.hasProperty(QTextFormat.Property.ForegroundBrush) and f.foreground().color().name() != QColor("black").name():
            fmt["color"] = f.foreground().color().name()
        fam = family_of(f)
        if fam and fam.lower() != DEFAULT_FONT.lower():
            fmt["font"] = fam
        size = f.fontPointSize()
        if size and abs(size - base.size) > 0.05:
            fmt["size"] = round(float(size), 2)
        runs.append(M.run(text, **fmt))
    return M.normalize_runs(runs)


def _prop(fmt, pid, default=None):
    v = fmt.property(pid)
    return default if v is None or (isinstance(v, str) and v == "" and default is not None) else v


def _json(fmt, pid, default):
    v = fmt.property(pid)
    if isinstance(v, str) and v:
        try:
            return json.loads(v)
        except ValueError:
            pass
    return default


def _block_to_model(block, doc, seen):
    bf = block.blockFormat()
    kind = bf.property(P_KIND)
    kind = kind if kind in M.KINDS and kind != "table" else None
    text = block.text()
    lst = block.textList()
    if kind is None:
        kind = "list_item" if lst is not None else "paragraph"
    if kind == "list_item" and lst is None:
        kind = "paragraph"
    if lst is not None and kind in ("paragraph", "heading", "caption", "title"):
        kind = "list_item"
    level = bf.headingLevel() or 1
    bid = bf.property(P_ID)
    bid = bid if isinstance(bid, str) and bid else None
    first = bid is not None and bid not in seen
    if not first:
        bid = M.next_id(doc)                                         # a split-off half, a pasted block or a new one: a fresh id
    seen.add(bid)
    prov = _json(bf, P_PROV, None) if first else None
    notes = _json(bf, P_NOTES, []) if first else []
    out = {"id": bid, "kind": kind}
    if kind == "page_break":
        pass
    elif kind == "figure" or (text.strip("￼  ") == "" and "￼" in text and _first_image(block)):
        img = _first_image(block)
        if img is None:
            return None
        out["kind"] = "figure"
        out.update(image=img.name(), w=round(img.width() / PX, 1), h=round(img.height() / PX, 1), alt=bf.property(P_ALT) or "", eq=bool(bf.property(P_EQ)))
        if first and _json(bf, P_LINK, None):
            out["link"] = _json(bf, P_LINK, None)
    else:
        st = style_of(kind, level)
        out["runs"] = _runs_of_block(block, st)
        out["align"] = _align_name(bf)
        if abs(line_of(bf) - 1.0) > 0.004:
            out["line"] = line_of(bf)
        if kind == "heading":
            out["level"] = min(max(int(level), 1), 6)
        if kind == "list_item":
            lf = lst.format()
            out["ordered"] = lf.style() in ORDERED_STYLES
            out["depth"] = max(0, min(M.MAX_DEPTH, lf.indent() - 1))
        if bf.textIndent() and kind == "paragraph":
            out["indent"] = round(bf.textIndent() / PX, 1)
    if prov:
        out["prov"] = prov
    if notes:
        out["notes"] = notes
    return out


def _first_image(block):
    it = block.begin()
    while not it.atEnd():
        f = it.fragment().charFormat()
        it += 1
        if f.isImageFormat():
            return f.toImageFormat()
    return None


def _cell_blocks(table, cell):
    """[(block, inside a table nested in this cell)] for the blocks of one cell, in order."""
    out = []
    blk = cell.firstCursorPosition().block()
    end = cell.lastCursorPosition().position()
    while blk.isValid() and blk.position() <= end:
        t = QTextCursor(blk).currentTable()
        out.append((blk, t is not None and t != table and t.format().property(P_KIND) == "table" and t.parentFrame() is not None
                    and _inside(t, table)))
        blk = blk.next()
    return out


def _inside(inner, outer):
    f = inner.parentFrame()
    while f is not None:
        if f == outer:
            return True
        f = f.parentFrame()
    return False


def _table_to_model(table, doc, seen):
    tf = table.format()
    bid = tf.property(P_ID)
    bid = bid if isinstance(bid, str) and bid else None
    first = bid is not None and bid not in seen
    if not first:
        bid = M.next_id(doc)
    seen.add(bid)
    cells = []
    base = style_of("paragraph")._replace(size=10)
    for r in range(table.rows()):
        for c in range(table.columns()):
            cell = table.cellAt(r, c)
            if cell.row() != r or cell.column() != c:
                continue
            runs, align = [], "left"
            n = 0
            for blk, nested in _cell_blocks(table, cell):
                if nested:
                    continue
                if n == 0:
                    align = _align_name(blk.blockFormat())
                elif runs:
                    runs.append(M.run("\n"))
                runs += _runs_of_block(blk, base._replace(bold=bool(tf.property(P_HEADER)) and r == 0))
                n += 1
            bg = cell.format().background()
            cells.append({"r": r, "c": c, "rs": cell.rowSpan(), "cs": cell.columnSpan(), "runs": M.normalize_runs(runs),
                          "fill": bg.color().name() if bg.style() != Qt.BrushStyle.NoBrush else None, "align": align})
    out = {"id": bid, "kind": "table", "rows": table.rows(), "cols": table.columns(), "header": bool(tf.property(P_HEADER)), "cells": cells}
    if first and _json(tf, P_PROV, None):
        out["prov"] = _json(tf, P_PROV, None)
    if first and _json(tf, P_NOTES, []):
        out["notes"] = _json(tf, P_NOTES, [])
    if first and _json(tf, P_LINK, None):
        out["link"] = _json(tf, P_LINK, None)
    return out


def to_model(qdoc, base, media=None, units=None):
    """The Qt document as a model document.  `base` gives the title, the page and the source; the blocks are read from qdoc.  `units`, when it is a list, gets the Qt object (a QTextBlock
    or a QTextTable) of every model block, in the same order: what the live gate edits."""
    doc = M.new_document(base.get("title", ""))
    doc["page"] = dict(base.get("page", doc["page"]))
    doc["source"] = base.get("source")
    top = int(base.get("_last_id", 0))
    for b in base.get("blocks", []):                                 # ids only grow: none that was ever in the base document is handed out again
        m = re.fullmatch(r"b(\d+)", str(b.get("id", "")))
        if m:
            top = max(top, int(m.group(1)))
    doc["_last_id"] = top
    seen, blocks = set(), []
    it = qdoc.rootFrame().begin()
    after_table = False
    while not it.atEnd():
        frame, block = it.currentFrame(), it.currentBlock()
        it += 1
        if isinstance(frame, QTextTable):
            blocks.append(_table_to_model(frame, doc, seen))
            if units is not None:
                units.append(frame)
            after_table = True
            continue
        if frame is not None:
            after_table = False
            continue                                                 # a text frame: not part of the model (see losses())
        if not block.isValid():
            continue
        if block.text() == "" and block.blockFormat().property(P_KIND) == "gap":
            after_table = False
            continue                                                 # the empty block that Qt keeps in front of a table
        was_after_table, after_table = after_table, False
        if was_after_table and block.text() == "" and not block.blockFormat().property(P_KIND) and not block.next().isValid():
            continue                                                 # the empty block that Qt keeps after a table at the end of the document
        b = _block_to_model(block, doc, seen)
        if b is not None:
            blocks.append(b)
            if units is not None:
                units.append(block)
    doc["blocks"] = blocks
    return doc


def losses(qdoc):
    """Plain sentences for what the editor holds that the model cannot keep: pictures in the middle of a line, text frames, tables inside tables."""
    out = []
    inline = frames = nested_tables = 0
    it = qdoc.rootFrame().begin()
    while not it.atEnd():
        frame, block = it.currentFrame(), it.currentBlock()
        it += 1
        if isinstance(frame, QTextTable):
            inner = set()
            for r in range(frame.rows()):
                for c in range(frame.columns()):
                    for blk, is_nested in _cell_blocks(frame, frame.cellAt(r, c)):
                        if is_nested:
                            inner.add(QTextCursor(blk).currentTable().format().property(P_ID) or blk.position())
            nested_tables += len(inner)
        elif frame is not None:
            frames += 1
        elif block.isValid() and block.blockFormat().property(P_KIND) != "figure" and "\ufffc" in block.text():
            inline += 1
    if inline:
        out.append(f"{inline} picture{'s' if inline != 1 else ''} in the middle of a line cannot be kept; put a picture on a line of its own.")
    if frames:
        out.append(f"{frames} text frame{'s' if frames != 1 else ''} cannot be kept.")
    if nested_tables:
        out.append(f"{nested_tables} table{'s' if nested_tables != 1 else ''} inside a table cannot be kept.")
    return out


def apply_style(cursor, kind, level=1):
    """Gives the block under the cursor the style of `kind` (size, weight, alignment, spacing); its text takes the style's size and weight."""
    st = style_of(kind, level)
    block = cursor.block()
    bf = cursor.blockFormat()
    keep = {P_ID: bf.property(P_ID), P_PROV: bf.property(P_PROV), P_NOTES: bf.property(P_NOTES)}
    nf = QTextBlockFormat(bf)
    nf.setProperty(P_KIND, kind)
    nf.setHeadingLevel(int(level) if kind == "heading" else 0)
    nf.setAlignment(ALIGN_TO_QT[st.align])
    nf.setTopMargin(st.before * PX)
    nf.setBottomMargin(st.after * PX)
    for k, v in keep.items():
        if v is not None:
            nf.setProperty(k, v)
    cursor.beginEditBlock()
    cursor.setBlockFormat(nf)
    c2 = QTextCursor(block)
    c2.select(QTextCursor.SelectionType.BlockUnderCursor)
    c2.setPosition(block.position())
    c2.setPosition(block.position() + max(block.length() - 1, 0), QTextCursor.MoveMode.KeepAnchor)
    cf = QTextCharFormat()
    cf.setFontPointSize(st.size)
    cf.setFontWeight(QFont.Weight.Bold if st.bold else QFont.Weight.Normal)
    cf.setFontItalic(st.italic)
    c2.mergeCharFormat(cf)
    cursor.mergeBlockCharFormat(cf)
    cursor.endEditBlock()


# ---------------------------------------------------------------------------------------------------- editing helpers (what the ribbon buttons do)
def blocks_in(cursor):
    """The text blocks the cursor, or its selection, touches (blocks inside tables included)."""
    doc = cursor.document()
    a, b = sorted((cursor.anchor(), cursor.position()))
    out, blk = [], doc.findBlock(a)
    while blk.isValid() and blk.position() <= b:
        out.append(blk)
        blk = blk.next()
    return out


def insert_table(cursor, rows, cols, header=True):
    """An empty table at the cursor (after the block the cursor is in).  Returns the QTextTable."""
    b = {"rows": int(rows), "cols": int(cols), "header": bool(header), "cells": []}
    cursor.beginEditBlock()
    _insert_table(cursor, cursor.document(), b)
    cursor.endEditBlock()
    return cursor.currentTable()


def insert_figure(cursor, name, w_pt, h_pt, alt="", bid=None, link=None):
    """A picture on a line of its own at the cursor; `name` is the resource name (media/...) that was added to the document.  `bid` is its block id and `link` its link to a
    Sheets chart (dc_link.py), when it has them."""
    cursor.beginEditBlock()
    if cursor.block().text():
        cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
    bf = QTextBlockFormat()
    bf.setProperty(P_KIND, "figure")
    if bid:
        bf.setProperty(P_ID, bid)
    if link:
        bf.setProperty(P_LINK, json.dumps(link))
    bf.setProperty(P_ALT, alt)
    bf.setProperty(P_EQ, False)
    bf.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    bf.setTopMargin(6 * PX)
    bf.setBottomMargin(6 * PX)
    cursor.setBlockFormat(bf)
    f = QTextImageFormat()
    f.setName(name)
    f.setWidth(float(w_pt) * PX)
    f.setHeight(float(h_pt) * PX)
    cursor.insertImage(f)
    cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
    cursor.endEditBlock()


def insert_page_break(cursor):
    cursor.beginEditBlock()
    if cursor.block().text():
        cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
    st = style_of("page_break")
    cursor.setBlockFormat(block_format({"kind": "page_break", "id": ""}, st))
    cf = QTextCharFormat()
    cf.setFontPointSize(st.size)
    cf.setForeground(QBrush(QColor("#7a869c")))
    cursor.insertText(BREAK_TEXT, cf)
    cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
    cursor.endEditBlock()


def set_line_spacing(cursor, mult):
    """Gives the paragraphs the cursor (or its selection) touches the line spacing `mult` (1.0, 1.5, 2.0 ...).  Text in a table cell is left as it is: a cell has no line spacing in the
    document.  Returns how many paragraphs were changed."""
    n = 0
    cursor.beginEditBlock()
    for blk in blocks_in(cursor):
        if QTextCursor(blk).currentTable() is not None:
            continue
        c = QTextCursor(blk)
        bf = c.blockFormat()
        set_line(bf, float(mult))
        c.setBlockFormat(bf)
        n += 1
    cursor.endEditBlock()
    return n


def list_kind(cursor):
    """None, "bullet" or "number": what the block under the cursor is."""
    lst = cursor.block().textList()
    if lst is None:
        return None
    return "number" if lst.format().style() in ORDERED_STYLES else "bullet"


def toggle_list(cursor, ordered):
    """Makes the touched blocks a bulleted/numbered list, or plain paragraphs when they already are that kind of list."""
    blocks = blocks_in(cursor)
    cursor.beginEditBlock()
    want = ListStyleNumber if ordered else ListStyleBullet
    already = all(b.textList() is not None and (b.textList().format().style() in ORDERED_STYLES) == ordered for b in blocks)
    if already:
        for b in blocks:
            b.textList().remove(b)
            c = QTextCursor(b)
            bf = c.blockFormat()
            bf.setProperty(P_KIND, "paragraph")
            bf.setIndent(0)
            c.setBlockFormat(bf)
    else:
        depth = 1
        for b in blocks:
            if b.textList() is not None:
                depth = max(depth, b.textList().format().indent())
        lf = QTextListFormat()
        lf.setStyle(want)
        lf.setIndent(depth)
        for b in blocks:
            if b.textList() is not None:
                b.textList().remove(b)
        c = QTextCursor(blocks[0])
        c.setPosition(blocks[-1].position() + max(blocks[-1].length() - 1, 0), QTextCursor.MoveMode.KeepAnchor)
        c.createList(lf)
        for b in blocks:
            cc = QTextCursor(b)
            bf = cc.blockFormat()
            bf.setProperty(P_KIND, "list_item")
            cc.setBlockFormat(bf)
    cursor.endEditBlock()


def change_depth(cursor, delta):
    """A list item goes one level in or out; a plain paragraph moves its first line in or out by 18 points."""
    cursor.beginEditBlock()
    for b in blocks_in(cursor):
        lst = b.textList()
        if lst is not None:
            lf = lst.format()
            depth = min(max(lf.indent() + delta, 1), M.MAX_DEPTH + 1)
            if depth == lf.indent():
                continue
            lst.remove(b)
            nf = QTextListFormat(lf)
            nf.setIndent(depth)
            prev = b.previous()
            joined = False
            while prev.isValid() and prev.textList() is not None and prev.textList().format().indent() >= depth:
                pl = prev.textList()
                if pl.format().indent() == depth and (pl.format().style() in ORDERED_STYLES) == (lf.style() in ORDERED_STYLES):
                    pl.add(b)
                    joined = True
                    break
                prev = prev.previous()
            if not joined:
                QTextCursor(b).createList(nf)
        else:
            c = QTextCursor(b)
            bf = c.blockFormat()
            bf.setTextIndent(min(max(bf.textIndent() + delta * 18 * PX, 0), 108 * PX))
            c.setBlockFormat(bf)
    cursor.endEditBlock()


def kind_of_block(block):
    """What the block is, as the style box shows it: title, heading 1..6, caption, list_item, paragraph."""
    k = block.blockFormat().property(P_KIND)
    if block.textList() is not None:
        return "list_item", 1
    if k == "heading":
        return "heading", block.blockFormat().headingLevel() or 1
    return (k if k in ("title", "caption") else "paragraph"), 1


ListStyleBullet = QTextListFormat.Style.ListDisc
ListStyleNumber = QTextListFormat.Style.ListDecimal
