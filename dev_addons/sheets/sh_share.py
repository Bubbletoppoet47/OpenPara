"""
sh_share.py - what a Sheets document GIVES to other blocks of the Workbench (the "Sheets data" cell of a Document block): its NAMED RANGES as tables and its CHARTS as pictures.
No window; nothing is opened or changed (a file is read, a workbook is looked at).

    items_of(path)        the items of an .opsheet file
    items_of_book(wb)     the items of a workbook that is already loaded

An Items dict is plain data (the Documents add-on needs no Sheets code to use it):

    {"tables": {key: Table}, "charts": {key: Chart}, "notes": [text], "skipped_tables": [(name, why)], "skipped_charts": [(key, why)]}

    Table   {"key", "name", "sheet", "ref", "title", "rows", "cols", "cells": [[{"text", "align", "fill", "b", "i", "color"}, ...], ...], "sig"}
    Chart   {"key", "sheet", "id", "title", "w", "h" (points), "png": bytes, "sig"}

A table is a name of the workbook (Names dialog, or the name box) that refers to a block of two or more cells; a name of one sheet is keyed "Sheet1!Name".  Each cell says what it
SHOWS (a formatted number as it is shown), whether it is aligned, its fill, bold, italic and text colour.  The first row is the header row of the table in the document.  A chart is
drawn as a PNG, twice as sharp as it is shown; its key is "Sheet1!chart1" (the sheet and the chart's id).  "sig" changes exactly when what is in the item changed, so that a
document knows what has to be written again.
"""
import hashlib
import json
import os
import tempfile

import sh_book as B
import sh_chart
import sh_deps
import sh_gate

MAX_ROWS, MAX_COLS = 500, 40                  # a bigger range is not a table for a document
PNG_DPI = 200                                 # the pictures are drawn at twice the 96 dpi that the document shows them at
PX_TO_PT = 0.75


def sig_of(obj):
    return hashlib.sha1(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _range_of(refers_to, default_sheet):
    """(sheet, r1, c1, r2, c2) of a name that refers to a block of cells, or None."""
    text = str(refers_to or "").strip().lstrip("=").replace("$", "")
    if not text:
        return None
    try:
        sheet, r1, c1, r2, c2, kind = sh_gate.parse_range_text(text, "", "name")
    except sh_gate.Refuse:
        return None
    if kind in ("col", "row"):                                  # a whole column or row is not a block of cells
        return None
    return (sheet or default_sheet), min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)


def _cell(wb, sheet, s, r, c, header):
    cell = s.cells.get((r, c))
    text = wb.display(sheet, r, c) if cell is not None and cell.raw is not None else ""
    st = cell.st if cell is not None else None
    align = st.align if st is not None and st.align else None
    if align is None:
        v = wb.value(sheet, r, c) if cell is not None else None
        align = "right" if isinstance(v, (int, float)) and not isinstance(v, bool) else "left"
    return {"text": text, "align": align, "fill": st.bg if st is not None and st.bg else None, "b": bool(st is not None and st.bold) or header,
            "i": bool(st is not None and st.italic), "color": st.fg if st is not None and st.fg else None}


def table_of(wb, key, name, sheet, rect):
    """The Table of the cells `rect` = (r1, c1, r2, c2) of `sheet`."""
    s = wb.get_sheet(sheet)
    r1, c1, r2, c2 = rect
    cells = [[_cell(wb, sheet, s, r, c, r == r1) for c in range(c1, c2 + 1)] for r in range(r1, r2 + 1)]
    ref = f"{sheet}!{B.E.addr(r1, c1)}:{B.E.addr(r2, c2)}"
    t = {"key": key, "name": name, "sheet": sheet, "ref": ref, "title": f"{name} ({ref})", "rows": r2 - r1 + 1, "cols": c2 - c1 + 1, "cells": cells}
    t["sig"] = sig_of(cells)
    return t


def tables_of(wb, skipped):
    out = {}
    first = wb.sheets[0].name if wb.sheets else None
    scopes = [(None, wb.names)] + [(sh.name, sh.names) for sh in wb.sheets]
    for scope, names in scopes:
        for name, refers_to in names.items():
            key = name if scope is None else f"{scope}!{name}"
            rg = _range_of(refers_to, scope or first)
            if rg is None:
                skipped.append((key, "it does not refer to a block of cells"))
                continue
            sheet, r1, c1, r2, c2 = rg
            if wb.get_sheet(sheet) is None:
                skipped.append((key, f"there is no sheet '{sheet}'"))
                continue
            if (r1, c1) == (r2, c2):
                skipped.append((key, "it is one cell (a table needs two or more)"))
                continue
            if r2 - r1 + 1 > MAX_ROWS or c2 - c1 + 1 > MAX_COLS:
                skipped.append((key, f"it is bigger than {MAX_ROWS} rows by {MAX_COLS} columns"))
                continue
            out[key] = table_of(wb, key, name, sheet, (r1, c1, r2, c2))
    return out


def chart_png(wb, ch):
    """(PNG bytes, width pt, height pt) of a chart, or (None, why)."""
    size = tuple(ch.get("size") or sh_chart.DEFAULT_SIZE)
    fd, path = tempfile.mkstemp(suffix=".png", prefix="opara_chart_")
    os.close(fd)
    try:
        why = sh_chart.export(wb, ch, path, size_px=size, dpi=PNG_DPI)
        if why:
            return None, why, 0
        with open(path, "rb") as f:
            data = f.read()
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    return data, size[0] * PX_TO_PT, size[1] * PX_TO_PT


def charts_of(wb, skipped, notes):
    out = {}
    if not any(sh.charts for sh in wb.sheets):
        return out
    if sh_deps.matplotlib() is None:
        notes.append("matplotlib is not installed here, so the charts of the sheet cannot be drawn as pictures.")
        return out
    for sh in wb.sheets:
        for ch in sh.charts:
            key = f"{sh.name}!{ch.get('id')}"
            bad = sh_chart.problems(wb, ch)
            if bad:                                                      # a chart that shows nothing (a range that is gone, no numbers) is not put in a document as a picture
                skipped.append((key, " ".join(bad)))
                continue
            data, w, h = chart_png(wb, ch)
            if data is None:
                skipped.append((key, str(w)))
                continue
            title = ch.get("title") or ch.get("id")
            out[key] = {"key": key, "sheet": sh.name, "id": ch.get("id"), "title": f"{title} ({sh.name})", "w": float(w), "h": float(h), "png": data,
                        "sig": hashlib.sha1(data).hexdigest()[:16]}
    return out


def items_of_book(wb):
    skipped_tables, skipped_charts, notes = [], [], []
    return {"tables": tables_of(wb, skipped_tables), "charts": charts_of(wb, skipped_charts, notes), "notes": notes, "skipped_tables": skipped_tables, "skipped_charts": skipped_charts}


def items_of(path):
    return items_of_book(B.Workbook.load(path))
