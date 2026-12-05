"""
dc_link.py - tables and pictures of a document that FOLLOW a Sheets block of the Workbench.

In a Workbench project a Sheets block can be wired into the "Sheets data" cell of a Document block.  The Sheets block gives its NAMED RANGES (as tables) and its CHARTS (as pictures); the
Document's window can put one of them in (a linked table, a linked picture), and when the Sheets block changes, Refresh / Update Project writes them again.  This module is the Qt side
of that, and the only place that knows how a link is kept:

    a linked table or picture carries "link": {"from": the Sheets block's id, "kind": "table" | "chart", "key": the named range ("Prices", "Sheet2!Prices") or the chart ("Sheet1!chart1"),
                                                "sig": a fingerprint of what it was last made from, "title": what to call it}
    (dc_qt keeps it as a property of the table's / the picture's format, so it follows the block through editing, saving and loading)

The Documents add-on needs no Sheets code: the items come as plain data (what sh_share.py makes):

    sources = {block id: {"title": "Sheets 1", "tables": {key: Table}, "charts": {key: Chart}}}
    Table = {"key", "title", "rows", "cols", "cells": [[{"text", "align", "fill", "b", "i", "color"}]], "sig"}       Chart = {"key", "title", "w", "h", "png": bytes, "sig"}

    insert_table / insert_chart    put a linked table / picture in at a cursor (one undo step)
    sync(qdoc, media, sources, page)   writes every linked table and picture again whose source changed (ONE undo step for all of them); -> a Report
    sync_file(path, sources)       the same for an .opdoc file that is not open (the file is saved when something changed)

What is written again: only an item whose "sig" is not the one it was made from (so a document that is up to date is not touched, and Ctrl+Z does not find an empty step).  Text typed into a linked
table is replaced the next time its source changes; a table that the person merged cells in is made plain again first.  An item whose source is gone (the name was deleted, the Sheets block is
not wired any more) is left exactly as it is and named in the report.
"""
import json

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QBrush, QColor, QImage, QTextBlockFormat, QTextCursor, QTextDocument, QTextImageFormat, QTextTable

import dc_file as F
import dc_model as M
import dc_qt as Q

CELL_PT = 10.0
MAX_ROWS, MAX_COLS = 500, 60


class Report:
    """What a sync did: the titles of the tables and pictures written again, how many were up to date, what could not be found."""

    def __init__(self):
        self.tables, self.charts, self.same, self.missing = [], [], 0, []

    @property
    def changed(self):
        return bool(self.tables or self.charts)

    def text(self):
        bits = []
        if self.tables:
            bits.append(f"{len(self.tables)} linked table{'s' if len(self.tables) != 1 else ''} written again ({', '.join(self.tables[:4])}{'...' if len(self.tables) > 4 else ''})")
        if self.charts:
            bits.append(f"{len(self.charts)} linked picture{'s' if len(self.charts) != 1 else ''} written again ({', '.join(self.charts[:4])}{'...' if len(self.charts) > 4 else ''})")
        if not bits and not self.missing:
            bits.append("no linked table or picture needed a change" if self.same else "this document has no linked table or picture")
        for title, why in self.missing[:4]:
            bits.append(f"{title}: {why}")
        if len(self.missing) > 4:
            bits.append(f"and {len(self.missing) - 4} more that could not be found")
        return "; ".join(bits) + "."


def make_link(node_id, kind, item, title=""):
    return {"from": node_id, "kind": kind, "key": item["key"], "sig": item.get("sig", ""), "title": title or item.get("title", item["key"])}


# ---------------------------------------------------------------------------------------------------- one cell, one table
def _runs(cell):
    text = str(cell.get("text", ""))
    if not text:
        return []
    return [M.run(text, b=bool(cell.get("b")), i=bool(cell.get("i")), color=cell.get("color"))]


def table_spec(item, link, bid):
    """The model block (what Q._insert_table takes) of a Sheets table."""
    rows, cols = min(int(item["rows"]), MAX_ROWS), min(int(item["cols"]), MAX_COLS)
    cells = [{"r": r, "c": c, "rs": 1, "cs": 1, "runs": _runs(item["cells"][r][c]), "fill": item["cells"][r][c].get("fill"), "align": item["cells"][r][c].get("align", "left")}
             for r in range(rows) for c in range(cols)]
    return {"id": bid, "rows": rows, "cols": cols, "header": True, "cells": cells, "link": link}


def insert_table(qdoc, cursor, item, node_id, bid):
    """A linked table at the cursor (after the block it is in).  Returns the QTextTable."""
    spec = table_spec(item, make_link(node_id, "table", item), bid)
    cursor.beginEditBlock()
    table = Q._insert_table(cursor, qdoc, spec)
    cursor.endEditBlock()
    return table


def _write_cell(qdoc, table, r, c, cell, header):
    tc = table.cellAt(r, c)
    cur = QTextCursor(qdoc)
    cur.setPosition(tc.firstCursorPosition().position())
    cur.setPosition(tc.lastCursorPosition().position(), QTextCursor.MoveMode.KeepAnchor)
    cur.removeSelectedText()
    cf = tc.format().toTableCellFormat()
    if cell.get("fill"):
        cf.setBackground(QBrush(QColor(cell["fill"])))
    else:
        cf.clearBackground()
    tc.setFormat(cf)
    cc = tc.firstCursorPosition()
    bf = QTextBlockFormat()
    bf.setAlignment(Q.ALIGN_TO_QT.get(cell.get("align", "left"), Q.ALIGN_TO_QT["left"]))
    cc.setBlockFormat(bf)                                                      # (not setBlockCharFormat: in an empty cell that IS the cell's own format, with its fill)
    Q._insert_runs(cc, [dict(rn, **({"b": True} if header else {})) for rn in _runs(cell)], Q.style_of("paragraph")._replace(size=CELL_PT))


def rewrite_table(qdoc, table, item, link):
    """The table `table` of the document takes the rows, columns and cells of the Sheets table `item` (inside the caller's edit block)."""
    rows, cols = min(int(item["rows"]), MAX_ROWS), min(int(item["cols"]), MAX_COLS)
    for r in range(table.rows()):                                              # a cell that was merged is split first: the new content has no merged cells
        for c in range(table.columns()):
            cell = table.cellAt(r, c)
            if (cell.rowSpan() > 1 or cell.columnSpan() > 1) and cell.row() == r and cell.column() == c:
                table.splitCell(r, c, 1, 1)
    if table.rows() != rows or table.columns() != cols:
        table.resize(rows, cols)
    for r in range(rows):
        for c in range(cols):
            _write_cell(qdoc, table, r, c, item["cells"][r][c], r == 0)
    tf = table.format()
    tf.setProperty(Q.P_HEADER, True)
    tf.setProperty(Q.P_LINK, json.dumps(link))
    table.setFormat(tf)


# ---------------------------------------------------------------------------------------------------- one picture
def add_media(qdoc, media, item):
    """The picture of a Sheets chart as a resource of the document.  -> its name (media/sheet_<sig>.png)."""
    name = f"media/sheet_{item['sig']}.png"
    if name not in media:
        media[name] = bytes(item["png"])
    img = QImage.fromData(media[name])
    qdoc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), img)
    return name


def fit(item, avail_pt):
    """(w, h) in points of a chart's picture, shrunk to the width of the page when it is wider."""
    w, h = float(item["w"]), float(item["h"])
    if avail_pt and w > avail_pt:
        h *= avail_pt / w
        w = avail_pt
    return round(w, 1), round(h, 1)


def available_width(page):
    page = page or {}
    return M.PAGE_SIZES.get(page.get("size", "letter"), M.PAGE_SIZES["letter"])[0] - 2 * float(page.get("margin_pt", 72))


def insert_chart(qdoc, media, cursor, item, node_id, bid, page=None):
    """A linked picture of a Sheets chart at the cursor, on a line of its own."""
    name = add_media(qdoc, media, item)
    w, h = fit(item, available_width(page))
    Q.insert_figure(cursor, name, w, h, alt=item.get("title", ""), bid=bid, link=make_link(node_id, "chart", item))
    return name


def rewrite_figure(qdoc, media, block, item, link, page):
    """The picture in `block` is replaced by the new picture of the chart (the block's id and place stay)."""
    name = add_media(qdoc, media, item)
    w, h = fit(item, available_width(page))
    cur = QTextCursor(block)
    cur.movePosition(QTextCursor.MoveOperation.StartOfBlock)
    cur.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
    cur.removeSelectedText()
    f = QTextImageFormat()
    f.setName(name)
    f.setWidth(w * Q.PX)
    f.setHeight(h * Q.PX)
    cur.insertImage(f)
    bf = block.blockFormat()
    bf.setProperty(Q.P_LINK, json.dumps(link))
    bf.setProperty(Q.P_ALT, item.get("title", ""))
    QTextCursor(block).setBlockFormat(bf)


# ---------------------------------------------------------------------------------------------------- finding what is linked
def linked_units(qdoc):
    """[(kind, Qt object, link dict)] of every linked table (QTextTable) and picture (QTextBlock) in the document, in order."""
    out = []
    it = qdoc.rootFrame().begin()
    while not it.atEnd():
        frame, block = it.currentFrame(), it.currentBlock()
        it += 1
        if isinstance(frame, QTextTable):
            lk = Q._json(frame.format(), Q.P_LINK, None)
            if lk:
                out.append(("table", frame, lk))
        elif frame is None and block.isValid():
            lk = Q._json(block.blockFormat(), Q.P_LINK, None)
            if lk and block.blockFormat().property(Q.P_KIND) == "figure":
                out.append(("chart", block, lk))
    return out


def sync(qdoc, media, sources, page=None):
    """Writes again every linked table and picture of `qdoc` whose source changed, as ONE undo step.  `media` ({name: bytes}) gets the new pictures.  -> Report."""
    rep = Report()
    todo = []
    for kind, unit, lk in linked_units(qdoc):
        src = sources.get(lk.get("from"))
        title = lk.get("title") or lk.get("key")
        if src is None:
            rep.missing.append((title, "its Sheets block is not wired into this block any more"))
            continue
        item = (src.get("tables" if kind == "table" else "charts") or {}).get(lk.get("key"))
        if item is None:
            what = "named range" if kind == "table" else "chart"
            rep.missing.append((title, f"there is no {what} '{lk.get('key')}' in '{src.get('title', 'the Sheets block')}' any more"))
            continue
        if item.get("sig") == lk.get("sig"):
            rep.same += 1
            continue
        todo.append((kind, unit, item, dict(lk, sig=item.get("sig", ""), title=item.get("title", title))))
    if not todo:
        return rep
    cur = QTextCursor(qdoc)
    cur.beginEditBlock()
    try:
        for kind, unit, item, link in reversed(todo):                            # the last one first: the places of the earlier ones do not move
            if kind == "table":
                rewrite_table(qdoc, unit, item, link)
                rep.tables.append(link["title"])
            else:
                rewrite_figure(qdoc, media, unit, item, link, page)
                rep.charts.append(link["title"])
    finally:
        cur.endEditBlock()
    rep.tables.reverse()
    rep.charts.reverse()
    return rep


def sync_file(path, sources):
    """The same for an .opdoc that is not open: the file is read, written again where its sources changed, and saved only then.  -> Report."""
    op = F.load(path)
    qdoc = QTextDocument()
    Q.load_into(qdoc, op.doc, op.media)
    media = dict(op.media)
    rep = sync(qdoc, media, sources, op.doc.get("page"))
    if rep.changed:
        doc = Q.to_model(qdoc, op.doc, media)
        used = M.media_used(doc)
        F.save(path, doc, {n: media[n] for n in used if n in media}, op.original)
    return rep
