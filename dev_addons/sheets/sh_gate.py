"""
sh_gate.py - the Sheets side of the live door that the Documents add-on opens (dc_gate_tools.py): what read_workbook and edit_workbook do to the Sheets tabs that the person has opened to
Claude.  The door, its token, its server and the list_documents tool belong to the Documents add-on; Sheets only registers a kind of tab ("workbook") with it.  Without the Documents add-on
there is no door, and a Sheets tab has no 'Claude may' box (available() says so).

    available()                      True when the Documents add-on is installed (its door can be used)
    set_level(tab, level)            "off" | "read" | "edit": what Claude may do with this tab's workbook (the tab's 'Claude may' box calls this)
    render(tab, sheet, range, ...)   the text that read_workbook gives;  check_edits / apply  the pieces of edit_workbook, for the tests

How a workbook is addressed.  Cells are A1-style addresses; every op names its sheet (or the range does).  The VERSION that read_workbook gives and edit_workbook wants moves on whenever the
workbook is found changed: wb.version (every change of a cell, a format, a row, a sheet, a name) and a fingerprint of the charts (a moved or edited chart does not move wb.version).  An
edit made on any other version is refused ("read it again").  After its own edit the door hands out the new version, so that Claude can go on without reading again when nobody touched the
workbook.  The edits are checked first (names, addresses, sizes, formulas that cannot be read), then applied inside ONE undo group (Workbook.begin_group: Ctrl+Z takes all of them back, charts
and sheet changes too); if one fails half way the workbook is put back exactly as it was (its undo and redo steps too).
"""
import hashlib
import json
import re
import weakref

from PyQt6.QtCore import QTimer

import sh_book as B
import sh_chart
import sh_deps
import sh_engine as E
import sh_fmt
import sh_presets

KIND = "workbook"
LEVELS = ("off", "read", "edit")
LABELS = {"off": "Off", "read": "Can read", "edit": "Can read and edit"}
FLASH_MS = 8000
MAX_CELLS = 50_000                      # cells one op writes, formats or fills
MAX_OPS = 100
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_\.]*$")
DEFAULT_HEADER_FILL = "#cfe3fb"
DEFAULT_BAND_FILL = "#cbd3e0"
DEFAULT_LIMIT_COLOUR = "#d6453d"
DEF_W, DEF_H = 72, 22                   # the grid's default column width and row height in pixels (sh_grid.DEF_W / DEF_H)


class Refuse(Exception):
    """An edit that cannot be applied: the whole call is undone and the reason goes back to the model."""


def controller():
    """The Documents add-on's door (dc_gate_tools), or None when that add-on is not installed."""
    try:
        import dc_gate_tools as GT
        return GT
    except Exception:                                                # noqa: BLE001  (not installed, or its own libraries are missing)
        return None


def available():
    return controller() is not None


def register():
    """Makes the door know about workbooks (once).  -> the door's module, or None."""
    GT = controller()
    if GT is None:
        return None
    if KIND not in GT.GATE.kinds:
        GT.GATE.register_kind(KIND, Handler(GT))
    return GT


def set_level(tab, level):
    GT = register()
    if GT is None:
        raise OSError("The Documents add-on is not installed, and it opens the door.")
    return GT.GATE.set_access(tab, level, KIND)


def get_level(tab):
    GT = controller()
    return GT.GATE.access(tab) if GT is not None else "off"


# ------------------------------------------------------------------------------------------------------------------------------------------------ the version
_uid = [0]


def wb_uid(wb):
    """A number that belongs to this Workbook object for good: a tab that opens another file gets another one, so a version of the old workbook is never taken for the new one."""
    u = getattr(wb, "_gate_uid", None)
    if u is None:
        _uid[0] += 1
        u = wb._gate_uid = _uid[0]
    return u


def stamp(tab):
    """What the workbook is, as far as the version check goes: which workbook, its change counter, how many sheets, and the charts (moving a chart does not move the counter)."""
    wb = tab.wb
    ch = hashlib.blake2b(json.dumps([s.charts for s in wb.sheets], sort_keys=True, default=str).encode("utf-8"), digest_size=8).hexdigest()
    return (wb_uid(wb), wb.version, len(wb.sheets), ch)


def version(tab):
    """The number the client works with: it moves on whenever the workbook is found changed, and no number is ever used twice."""
    k = stamp(tab)
    if getattr(tab, "_gate_key", None) != k:
        tab._gate_key = k
        tab._gate_ver = getattr(tab, "_gate_ver", 0) + 1
    return tab._gate_ver


def hand_out(tab):
    """The version that is told to the client: it may edit on it as long as the workbook is not found changed."""
    v = version(tab)
    tab._gate_read = v
    return v


# ------------------------------------------------------------------------------------------------------------------------------------------------ addresses
def col_name(c):
    return E.col_letter(c)


def rect_text(r1, c1, r2, c2):
    a, b = E.addr(r1, c1), E.addr(r2, c2)
    return a if a == b else f"{a}:{b}"


def parse_range_text(text, where, what="range"):
    """'Sheet1!A1:C9' / 'A1:C9' / 'B2' / 'B:B' / '3:5' -> (sheet or None, r1, c1, r2, c2, kind).  Raises Refuse."""
    if not isinstance(text, str) or not text.strip():
        raise Refuse(f"{where}: '{what}' is missing.")
    try:
        toks = E.tokenize(text.strip())
    except E.FormulaError:
        toks = []
    if len(toks) != 1 or toks[0][0] != "ref":
        raise Refuse(f"{where}: '{text}' is not a {what} of cells (write it like 'A1:C9', 'B2', 'B:B' or 'Sheet2!A1:C9').")
    t = toks[0][4]
    r1, c1, r2, c2 = t.rect()
    return t.sheet, r1, c1, r2, c2, t.kind


def parse_cell(text, where, what="cell"):
    sheet, r1, c1, r2, c2, kind = parse_range_text(text, where, what)
    if kind != "cell":
        raise Refuse(f"{where}: '{text}' must be one cell such as B2.")
    return sheet, r1, c1


def parse_cols(text, where):
    """'B' or 'A:C' -> (first column, last column)."""
    m = re.match(r"^\s*([A-Za-z]{1,3})\s*(?::\s*([A-Za-z]{1,3}))?\s*$", str(text))
    if not m:
        raise Refuse(f"{where}: '{text}' is not a column or a run of columns (write 'B' or 'A:C').")
    a = E.col_index(m.group(1))
    b = E.col_index(m.group(2)) if m.group(2) else a
    if not (1 <= a <= E.MAXCOL and 1 <= b <= E.MAXCOL):
        raise Refuse(f"{where}: there is no column '{text}'.")
    return min(a, b), max(a, b)


def parse_rows(text, where):
    m = re.match(r"^\s*(\d+)\s*(?::\s*(\d+))?\s*$", str(text))
    if not m:
        raise Refuse(f"{where}: '{text}' is not a row or a run of rows (write '3' or '1:3').")
    a = int(m.group(1))
    b = int(m.group(2)) if m.group(2) else a
    if not (1 <= a <= E.MAXROW and 1 <= b <= E.MAXROW):
        raise Refuse(f"{where}: there is no row '{text}'.")
    return min(a, b), max(a, b)


def axis_pos(sizes, default, i):
    """Where column / row i (1-based) starts, in pixels: the default size for every one, except the ones with a size of their own."""
    return (i - 1) * default + sum(v - default for k, v in sizes.items() if k < i)


def axis_index(sizes, default, off, limit):
    lo, hi = 1, limit
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if axis_pos(sizes, default, mid) <= off:
            lo = mid
        else:
            hi = mid - 1
    return lo


def cell_pos(sheet, r, c):
    return [axis_pos(sheet.col_w, DEF_W, c), axis_pos(sheet.row_h, DEF_H, r)]


def pos_cell(sheet, pos):
    x, y = pos
    return axis_index(sheet.row_h, DEF_H, y, E.MAXROW), axis_index(sheet.col_w, DEF_W, x, E.MAXCOL)


# ------------------------------------------------------------------------------------------------------------------------------------------------ reading
def esc(text):
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\r", "").replace("\n", "\\n")


def cell_text(wb, s, r, c):
    """What a cell says in a read: the text it displays; a formula as '=formula -> shown'; a formatted number as 'shown [exact]'; text that looks like a number with its apostrophe."""
    cell = s.cells.get((r, c))
    if cell is None or cell.raw is None:
        return ""
    raw = cell.raw
    if cell.is_formula:
        return f"{raw} -> {wb.display(s.name, r, c)}"
    if isinstance(raw, str):
        return raw
    shown = wb.display(s.name, r, c)
    if isinstance(raw, float) and cell.fmt not in ("General", None, "") and shown != E.num_to_text(raw):
        return f"{shown} [{E.num_to_text(raw)}]"
    return shown


def style_text(st):
    parts = []
    if st.fmt not in (None, "", "General"):
        parts.append(f'number format "{st.fmt}"')
    if st.bold:
        parts.append("bold")
    if st.italic:
        parts.append("italic")
    if st.fg:
        parts.append(f"text colour {st.fg}")
    if st.bg:
        parts.append(f"fill {st.bg}")
    if st.align:
        parts.append(f"align {st.align}")
    return ", ".join(parts) or "default"


def rects_of(cells):
    """A set of (row, col) -> rectangles that cover exactly those cells (runs along each row, joined with the identical run in the next row)."""
    runs = {}
    for r, c in sorted(cells):
        row = runs.setdefault(r, [])
        if row and row[-1][1] == c - 1:
            row[-1][1] = c
        else:
            row.append([c, c])
    out, open_ = [], {}
    for r in sorted(runs):
        now = {}
        for c1, c2 in runs[r]:
            k = (c1, c2)
            if k in open_ and open_[k][2] == r - 1:
                open_[k][2] = r
                now[k] = open_[k]
            else:
                now[k] = [r, c1, r, c2]
                out.append(now[k])
        open_ = {k: v for k, v in now.items()}
    return [tuple(x) for x in out]


def used_text(s):
    mr, mc = s.used()
    return rect_text(1, 1, mr, mc) if mr and mc else "empty"


def chart_cell(s, ch):
    pos = ch.get("pos") or [40, 40]
    try:
        r, c = pos_cell(s, pos)
        return E.addr(r, c)
    except Exception:                                                # noqa: BLE001
        return "?"


def chart_lines(wb, s, ch):
    """One chart as the fields that edit_workbook can change."""
    out = [f"{ch.get('id')} on '{s.name}': {ch.get('type', 'line')} chart" + (f' "{ch["title"]}"' if ch.get("title") else " (no title)")]
    d = ch.get("data") or {}
    if d.get("range"):
        out.append(f"  data: {d['range']}")
    if ch.get("x"):
        out.append(f"  x: {ch['x']}" + (f' (label "{ch["x_label"]}")' if ch.get("x_label") else ""))
    for i, sr in enumerate(ch.get("series", []), 1):
        out.append(f"  series {i}: {sr.get('y')}" + (f' "{sr["label"]}"' if sr.get("label") else "") + f" axis {sr.get('axis', 'L')} {sr.get('style', 'line')} {sr.get('color', '')}".rstrip())
    for side in ("left", "right"):
        ax = ch.get(side) or {}
        bits = [f'label "{ax["label"]}"' if ax.get("label") else "", f'units "{ax["units"]}"' if ax.get("units") else "", "log" if ax.get("log") else "",
                f"min {ax['min']}" if ax.get("min") is not None else "", f"max {ax['max']}" if ax.get("max") is not None else ""]
        bits = [b for b in bits if b]
        if bits:
            out.append(f"  {side} axis: " + ", ".join(bits))
    xb = [f"min {ch['x_min']}" if ch.get("x_min") is not None else "", f"max {ch['x_max']}" if ch.get("x_max") is not None else "", "log" if ch.get("x_log") else "",
          f'units "{ch["x_units"]}"' if ch.get("x_units") else ""]
    if any(xb):
        out.append("  x axis: " + ", ".join(b for b in xb if b))
    for k, what in (("limits", "limit"), ("zones", "zone"), ("notes", "note")):
        for item in ch.get(k, []):
            out.append(f"  {what}: " + ", ".join(f"{a}={b!r}" if isinstance(b, str) else f"{a}={b}" for a, b in item.items() if b not in (None, "")))
    flags = [f for f, on in (("stacked", ch.get("stacked")), ("x on the vertical axis", ch.get("swap")), ("no grid", not ch.get("grid", True)), ("no legend", not ch.get("legend", True))) if on]
    out.append(f"  at {chart_cell(s, ch)}, {ch.get('size', sh_chart.DEFAULT_SIZE)[0]} x {ch.get('size', sh_chart.DEFAULT_SIZE)[1]} px" + (f"; {', '.join(flags)}" if flags else ""))
    return out


def overview(tab, did):
    wb = tab.wb
    ver = hand_out(tab)
    lines = [f'Workbook "{tab.title()}" ({did}), version {ver}, {"unsaved changes" if tab.is_dirty() else "saved"}. {len(wb.sheets)} sheet{"s" if len(wb.sheets) != 1 else ""}:']
    for i, s in enumerate(wb.sheets, 1):
        extras = [f"{len(s.charts)} chart{'s' if len(s.charts) != 1 else ''}" if s.charts else "", f"{len(s.pictures)} picture{'s' if len(s.pictures) != 1 else ''}" if s.pictures else "",
                  f"{len(s.links)} imported stud{'ies' if len(s.links) != 1 else 'y'}" if s.links else ""]
        mr, mc = s.used()
        lines.append(f"  {i}. {s.name}: cells used {used_text(s)}" + (f" ({mr} rows, {mc} columns)" if mr and mc else "") + "".join(", " + x for x in extras if x))
    names = [f"{k} = {v}" for k, v in wb.names.items()] + [f"{k} = {v} (only on {s.name})" for s in wb.sheets for k, v in s.names.items()]
    if names:
        lines.append("Names: " + "; ".join(names))
    charts = [(s, ch) for s in wb.sheets for ch in s.charts]
    if charts:
        lines.append("Charts:")
        for s, ch in charts:
            lines += chart_lines(wb, s, ch)
    lines.append("Read the cells of a sheet with read_workbook(sheet=...) or of a range with range=...; formats=true shows how they look.")
    mr, mc = wb.sheets[0].used()
    if len(wb.sheets) == 1 and mr and mc and mr * mc <= 2000:                # (one small sheet: its cells come with the overview, one call less)
        text, _v, _d = read_range(tab, did, None, None, False, 60000)
        lines.append("")
        lines.append(text)
    return "\n".join(lines), ver


def read_range(tab, did, sheet_arg, range_arg, formats, max_chars):
    wb = tab.wb
    where = "read_workbook"
    if range_arg:
        sh, r1, c1, r2, c2, kind = parse_range_text(range_arg, where)
    else:
        sh, r1, c1, r2, c2, kind = None, None, None, None, None, "sheet"
    sh = sh or sheet_arg
    if sh is None:
        if len(wb.sheets) == 1:
            sh = wb.sheets[0].name
        else:
            raise Refuse("Name the sheet (the sheet argument, or 'Sheet1!A1:C9' in the range). The sheets are: " + ", ".join(wb.sheet_names()) + ".")
    s = wb.get_sheet(sh)
    if s is None:
        raise Refuse(f"There is no sheet '{sh}'. The sheets are: " + ", ".join(wb.sheet_names()) + ".")
    mr, mc = s.used()
    if kind == "sheet":
        if not mr or not mc:
            ver = hand_out(tab)
            return f"Sheet '{s.name}' is empty. (workbook {did}, version {ver})", ver, None
        r1, c1, r2, c2 = 1, 1, mr, mc
    else:
        r2, c2 = min(r2, max(mr, r1)), min(c2, max(mc, c1))                   # (a range is cut down to the cells the sheet uses: B:B or A1:XFD9 are fine)
    ver = hand_out(tab)
    head = (f"Sheet '{s.name}', {rect_text(r1, c1, r2, c2)} (workbook {did}, version {ver}). Each line is one row; cells are separated by ' | ', empty ones are empty. "
            "A cell shows the text it displays; a formula is written '=formula -> shown'; a formatted number 'shown [exact value]'; a ' in front means text that looks like a number.")
    cols = " | ".join(col_name(c) for c in range(c1, c2 + 1)) if c2 - c1 < 60 else f"{col_name(c1)} ... {col_name(c2)}"
    lines = [head, f"columns: {cols}"]
    size = sum(len(x) for x in lines)
    rows = sorted({r for (r, c), cell in s.cells.items() if r1 <= r <= r2 and c1 <= c <= c2 and cell.raw is not None})
    nxt = None
    last = r1 - 1
    for r in rows:
        if r > last + 1:
            gap = f"row {last + 1}: empty" if r == last + 2 else f"rows {last + 1}-{r - 1}: empty"
            lines.append(gap)
            size += len(gap) + 1
        cells = [esc(cell_text(wb, s, r, c)) for c in range(c1, c2 + 1)]
        while cells and not cells[-1]:
            cells.pop()
        text = f"row {r}: " + " | ".join(cells)
        if size + len(text) > max_chars and r > r1:
            nxt = r
            break
        lines.append(text)
        size += len(text) + 1
        last = r
    if nxt is None and last < r2 and rows:
        lines.append(f"rows {last + 1}-{r2}: empty" if last + 1 < r2 else f"row {last + 1}: empty")
    if not rows:
        lines.append("(no cell in this range holds anything)")
    if nxt is not None:
        lines.append(f"... stopped before row {nxt} (the reply is long). To read on: range '{rect_text(nxt, c1, r2, c2)}' on sheet '{s.name}'.")
    if formats:
        lines += format_lines(s, r1, c1, r2, c2 if nxt is None else c2, stop=nxt)
    charts = s.charts if kind == "sheet" else []
    for ch in charts:
        lines += chart_lines(wb, s, ch)
    data = {"workbook": did, "sheet": s.name, "range": rect_text(r1, c1, r2, c2), "version": ver, "next_range": rect_text(nxt, c1, r2, c2) if nxt else None}
    return "\n".join(lines), ver, data


def format_lines(s, r1, c1, r2, c2, stop=None):
    """How the cells of a range look: each look once, with the rectangles that have it; the column widths and row heights that are not the default."""
    by = {}
    last = (stop - 1) if stop else r2
    for (r, c), cell in s.cells.items():
        if r1 <= r <= last and c1 <= c <= c2 and cell.st is not None:
            by.setdefault(cell.st, set()).add((r, c))
    out = ["formats:"]
    if not by:
        out.append("  (every cell in this range has the default look)")
    for st, cells in sorted(by.items(), key=lambda kv: min(kv[1])):
        out.append(f"  {style_text(st)}: " + ", ".join(rect_text(*a) for a in rects_of(cells)))
    cw = {c: w for c, w in s.col_w.items() if c1 <= c <= c2 and w != DEF_W}
    rh = {r: h for r, h in s.row_h.items() if r1 <= r <= last and h != DEF_H}
    if cw:
        out.append("column widths (px, default 72): " + ", ".join(f"{col_name(c)}={w}" for c, w in sorted(cw.items())))
    if rh:
        out.append("row heights (px, default 22): " + ", ".join(f"{r}={h}" for r, h in sorted(rh.items())))
    return out


# ------------------------------------------------------------------------------------------------------------------------------------------------ checking the edits
class Sheets:
    """The sheet names as they will be while the edits are applied one after the other (an earlier edit may add or rename a sheet)."""

    def __init__(self, wb):
        self.names = wb.sheet_names()

    def find(self, name):
        for n in self.names:
            if n == name:
                return n
        for n in self.names:
            if n.casefold() == str(name).casefold():
                return n
        return None

    def list(self):
        return ", ".join(self.names)


def _sheet(sheets, e, where, range_sheet=None):
    name = range_sheet or e.get("sheet")
    if range_sheet and e.get("sheet") and sheets.find(e["sheet"]) != sheets.find(range_sheet):
        raise Refuse(f"{where}: the range names sheet '{range_sheet}' but 'sheet' says '{e['sheet']}'.")
    if not name:
        if len(sheets.names) == 1:
            return sheets.names[0]
        raise Refuse(f"{where}: name the sheet ('sheet', or in the range: 'Sheet1!A1:C9'). The sheets are: {sheets.list()}.")
    found = sheets.find(name)
    if found is None:
        raise Refuse(f"{where}: there is no sheet '{name}'. The sheets are: {sheets.list()}.")
    return found


def _int(e, key, where, lo, hi, default=None):
    v = e.get(key, default)
    if v is None:
        raise Refuse(f"{where}: '{key}' is missing.")
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise Refuse(f"{where}: '{key}' must be a whole number from {lo} to {hi}.")
    return v


def _num(e, key, where, lo, hi):
    v = e.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        raise Refuse(f"{where}: '{key}' must be a number from {lo} to {hi}.")
    return float(v)


def _bool(e, key, where):
    v = e.get(key)
    if not isinstance(v, bool):
        raise Refuse(f"{where}: '{key}' must be true or false.")
    return v


def _colour(v, where, key, none_ok=True):
    """'#rrggbb' -> '#rrggbb' (lower case); 'none' -> None."""
    if isinstance(v, str) and v.strip().lower() == "none" and none_ok:
        return None
    if not isinstance(v, str) or not HEX.match(v.strip()):
        raise Refuse(f"{where}: '{key}' must be a colour like '#2f6fed'" + (" or 'none'." if none_ok else "."))
    return v.strip().lower()


def _number_format(v, where, key="number_format"):
    if not isinstance(v, str) or not v.strip() or len(v) > 60:
        raise Refuse(f"{where}: '{key}' must be a number format such as '0.00', '#,##0', '0%', '$#,##0.00', '@' (text) or 'General'.")
    try:
        sh_fmt.show(1234.5, v)
        sh_fmt.show(-1.0, v)
    except Exception as ex:                                          # noqa: BLE001
        raise Refuse(f"{where}: the number format '{v}' cannot be used ({type(ex).__name__}).")
    return v


def _rect_arg(sheets, e, key, where, whole_ok=True, limit=MAX_CELLS):
    """The range in e[key] -> (sheet, (r1, c1, r2, c2), kind).  A whole column or row ('B:B', '3:5') is cut down to the cells the sheet uses when it is applied."""
    sh, r1, c1, r2, c2, kind = parse_range_text(e.get(key), where, key)
    if kind in ("col", "row") and not whole_ok:
        raise Refuse(f"{where}: '{e.get(key)}' must be a block of cells such as A1:C9.")
    name = _sheet(sheets, e, where, sh)
    if kind not in ("col", "row") and (r2 - r1 + 1) * (c2 - c1 + 1) > limit:
        raise Refuse(f"{where}: {rect_text(r1, c1, r2, c2)} is more than {limit:,} cells; do it in parts.")
    return name, (min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)), kind


def _check_value(v, where, addr):
    if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
        raise Refuse(f"{where}: {addr} is not a finite number.")
    if v is None or isinstance(v, (bool, int, float)):
        return
    if not isinstance(v, str):
        raise Refuse(f"{where}: {addr} is not a number, text, true/false or null.")
    if len(v) > 32000:
        raise Refuse(f"{where}: the text for {addr} is longer than 32,000 characters.")
    if v.startswith("=") and len(v) > 1:
        bad = E.check(v)
        if bad:
            raise Refuse(f"{where}: the formula for {addr} cannot be read ({bad}): {v}")


def _check_set_cells(wb, sheets, e, where):
    sh, r, c = parse_cell(e.get("at"), where, "at")
    vals = e.get("values")
    if not isinstance(vals, list) or not vals or not all(isinstance(row, list) and row for row in vals):
        raise Refuse(f"{where}: 'values' must be a list of rows, each a list of cells (for example [[\"Name\", \"Qty\"], [\"Bolt\", 10]]).")
    nr, nc = len(vals), max(len(row) for row in vals)
    if nr * nc > MAX_CELLS:
        raise Refuse(f"{where}: {nr} rows x {nc} columns is more than {MAX_CELLS:,} cells; write it in parts.")
    if r + nr - 1 > E.MAXROW or c + nc - 1 > E.MAXCOL:
        raise Refuse(f"{where}: the block does not fit on the sheet from {E.addr(r, c)}.")
    for i, row in enumerate(vals):
        for j, v in enumerate(row):
            _check_value(v, where, E.addr(r + i, c + j))
    return {"_sheet": _sheet(sheets, e, where, sh), "_at": (r, c), "_size": (nr, nc)}


def _check_clear(wb, sheets, e, where):
    name, rect, kind = _rect_arg(sheets, e, "range", where)
    what = e.get("what", "contents")
    if what not in ("contents", "formats", "all"):
        raise Refuse(f"{where}: 'what' must be contents, formats or all.")
    return {"_sheet": name, "_rect": rect, "_kind": kind, "_what": what}


def _check_format(wb, sheets, e, where):
    name, rect, kind = _rect_arg(sheets, e, "range", where)
    kw = {}
    if "number_format" in e:
        kw["fmt"] = _number_format(e["number_format"], where)
    for k in ("bold", "italic"):
        if k in e:
            kw[k] = _bool(e, k, where)
    if "color" in e:
        kw["fg"] = _colour(e["color"], where, "color")
    if "fill" in e:
        kw["bg"] = _colour(e["fill"], where, "fill")
    if "align" in e:
        if e["align"] not in ("left", "center", "right", "none"):
            raise Refuse(f"{where}: 'align' must be left, center, right or none.")
        kw["align"] = None if e["align"] == "none" else e["align"]
    if not kw:
        raise Refuse(f"{where}: give at least one of number_format, bold, italic, color, fill, align.")
    return {"_sheet": name, "_rect": rect, "_kind": kind, "_style": kw}


def _check_fill(wb, sheets, e, where):
    n1, a, k1 = _rect_arg(sheets, e, "from", where, whole_ok=False)
    n2, b, k2 = _rect_arg(sheets, e, "to", where, whole_ok=False)
    if n1 != n2:
        raise Refuse(f"{where}: 'from' and 'to' must be on the same sheet.")
    r1, c1, r2, c2 = a
    d1, e1, d2, e2 = b
    vertical = (e1, e2) == (c1, c2) and (d1 == r2 + 1 or d2 == r1 - 1)             # directly below or above, the same columns
    horizontal = (d1, d2) == (r1, r2) and (e1 == c2 + 1 or e2 == c1 - 1)           # directly right or left, the same rows
    if not (vertical or horizontal):
        raise Refuse(f"{where}: 'to' ({e.get('to')}) must be next to 'from' ({e.get('from')}) and in line with it: the same columns above or below it, or the same rows left or right of it.")
    return {"_sheet": n1, "_src": a, "_dst": b}


def _check_shift(wb, sheets, e, where):
    op = e["op"]
    name = _sheet(sheets, e, where)
    n = _int(e, "count", where, 1, 1000, 1)
    if op.endswith("rows"):
        at = _int(e, "at", where, 1, E.MAXROW)
        axis = "r"
    else:
        v = e.get("at")
        if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= E.MAXCOL:
            at = v
        else:
            a, b = parse_cols(v, where)
            if a != b:
                raise Refuse(f"{where}: 'at' must be one column such as 'C'.")
            at = a
        axis = "c"
    return {"_sheet": name, "_axis": axis, "_at": at, "_n": n}


def _check_resize(wb, sheets, e, where):
    name = _sheet(sheets, e, where)
    out = {"_sheet": name, "_cols": None, "_rows": None}
    if "cols" in e or "width" in e:
        if "cols" not in e or "width" not in e:
            raise Refuse(f"{where}: give 'cols' and 'width' together.")
        a, b = parse_cols(e["cols"], where)
        if b - a + 1 > 200:
            raise Refuse(f"{where}: at most 200 columns at a time.")
        out["_cols"] = (a, b, int(_num(e, "width", where, 20, 800)))
    if "rows" in e or "height" in e:
        if "rows" not in e or "height" not in e:
            raise Refuse(f"{where}: give 'rows' and 'height' together.")
        a, b = parse_rows(e["rows"], where)
        if b - a + 1 > 200:
            raise Refuse(f"{where}: at most 200 rows at a time.")
        out["_rows"] = (a, b, int(_num(e, "height", where, 10, 400)))
    if out["_cols"] is None and out["_rows"] is None:
        raise Refuse(f"{where}: give cols and width, or rows and height.")
    return out


def _check_add_sheet(wb, sheets, e, where):
    name = e.get("name")
    if not isinstance(name, str) or not B.Workbook.valid_sheet_name(name):
        raise Refuse(f"{where}: '{name}' cannot be a sheet name (1 to 31 characters, none of [ ] : * ? / \\).")
    if sheets.find(name) is not None:
        raise Refuse(f"{where}: there is already a sheet called '{sheets.find(name)}'.")
    if len(sheets.names) >= 200:
        raise Refuse(f"{where}: a workbook of this door has at most 200 sheets.")
    index = e.get("index")
    if index is not None:
        index = _int(e, "index", where, 0, 200)
    sheets.names.insert(len(sheets.names) if index is None else min(index, len(sheets.names)), name)
    return {"_name": name, "_index": index}


def _check_rename_sheet(wb, sheets, e, where):
    old = sheets.find(e.get("sheet")) if e.get("sheet") else (sheets.names[0] if len(sheets.names) == 1 else None)
    if old is None:
        raise Refuse(f"{where}: 'sheet' must be the name of the sheet to rename. The sheets are: {sheets.list()}.")
    new = e.get("name")
    if not isinstance(new, str) or not B.Workbook.valid_sheet_name(new):
        raise Refuse(f"{where}: '{new}' cannot be a sheet name (1 to 31 characters, none of [ ] : * ? / \\).")
    other = sheets.find(new)
    if other is not None and other != old:
        raise Refuse(f"{where}: there is already a sheet called '{other}'.")
    sheets.names[sheets.names.index(old)] = new
    return {"_old": old, "_new": new}


def _check_define_name(wb, sheets, e, where):
    name = e.get("name")
    if not isinstance(name, str) or not NAME.match(name) or E.parse_addr(name):
        raise Refuse(f"{where}: '{name}' cannot be a name (letters, digits, '_' and '.', starting with a letter or '_', and not a cell address such as A1).")
    sh, r1, c1, r2, c2, kind = parse_range_text(e.get("refers_to"), where, "refers_to")
    if kind in ("col", "row"):
        raise Refuse(f"{where}: 'refers_to' must be a block of cells such as Sheet1!A1:C9.")
    s = _sheet(sheets, e, where, sh)
    ref = f"{E.quote_sheet(s)}!{E.addr(r1, c1, True, True)}" + ("" if (r1, c1) == (r2, c2) else f":{E.addr(r2, c2, True, True)}")
    return {"_name": name, "_refers": "=" + ref}


def _check_delete_name(wb, sheets, e, where):
    name = e.get("name")
    keys = [k for k in wb.names if k.casefold() == str(name).casefold()]
    if not keys:
        raise Refuse(f"{where}: there is no name '{name}' (names: {', '.join(wb.names) or 'none'}).")
    return {"_name": keys[0]}


def _check_style_table(wb, sheets, e, where):
    name, rect, kind = _rect_arg(sheets, e, "range", where, whole_ok=False)
    out = {"_sheet": name, "_rect": rect, "_header": e.get("header", True)}
    if not isinstance(out["_header"], bool):
        raise Refuse(f"{where}: 'header' must be true or false.")
    out["_header_fill"] = _colour(e["header_fill"], where, "header_fill") if "header_fill" in e else DEFAULT_HEADER_FILL
    out["_header_color"] = _colour(e["header_color"], where, "header_color", none_ok=False) if "header_color" in e else None
    out["_align_header"] = e.get("align_header", "center")
    if out["_align_header"] not in ("left", "center", "right"):
        raise Refuse(f"{where}: 'align_header' must be left, center or right.")
    out["_banded"] = e.get("banded", False)
    if not isinstance(out["_banded"], bool):
        raise Refuse(f"{where}: 'banded' must be true or false.")
    out["_band_fill"] = _colour(e["band_fill"], where, "band_fill") if "band_fill" in e else DEFAULT_BAND_FILL
    cf = e.get("column_formats", {})
    if not isinstance(cf, dict):
        raise Refuse(f"{where}: 'column_formats' must be like {{\"C\": \"0.00\"}}.")
    out["_formats"] = {}
    for k, v in cf.items():
        a, b = parse_cols(k, where)
        if a != b or not rect[1] <= a <= rect[3]:
            raise Refuse(f"{where}: column '{k}' of 'column_formats' is not one of the table's columns ({col_name(rect[1])} to {col_name(rect[3])}).")
        out["_formats"][a] = _number_format(v, where, f"column_formats.{k}")
    return out


# ---- charts
def _chart_range(wb, sheets, text, where, key, chart_sheet):
    sh, r1, c1, r2, c2, kind = parse_range_text(text, where, key)
    if kind in ("col", "row"):
        raise Refuse(f"{where}: '{key}' must be a block of cells such as {chart_sheet}!B2:B9, not a whole column or row.")
    name = _sheet(sheets, {}, where, sh or chart_sheet)
    return sh_chart._qualified(name, min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)) if (r1, c1) != (r2, c2) else f"{E.quote_sheet(name)}!{E.addr(r1, c1)}"


def _guide(v, where, key):
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise Refuse(f"{where}: '{key}' must be a number or a cell such as 'Sheet1!$B$2'.")
    if isinstance(v, str):
        t = v.strip()
        if E.check(t if t.startswith("=") else "=" + t):
            raise Refuse(f"{where}: '{key}' ({v}) is not a number or a cell.")
    return v


def check_chart_spec(wb, sheets, spec, where, chart_sheet, adding):
    """The chart object of add_chart / change_chart, checked and with its ranges written out in full.  -> a new dict."""
    if not isinstance(spec, dict):
        raise Refuse(f"{where}: 'chart' must be an object (type, title, data ...).")
    out = {}
    if "type" in spec:
        if spec["type"] not in ("line", "scatter", "column", "bar", "area", "step"):
            raise Refuse(f"{where}: chart type '{spec['type']}' is not one of line, scatter, column, bar, area, step (there is no pie chart).")
        out["type"] = spec["type"]
    for k in ("title", "x_label", "x_units"):
        if k in spec:
            if not isinstance(spec[k], str):
                raise Refuse(f"{where}: '{k}' must be text.")
            out[k] = spec[k]
    for k in ("x_log", "stacked", "swap", "grid", "legend"):
        if k in spec:
            out[k] = _bool(spec, k, where)
    for k in ("x_min", "x_max"):
        if k in spec:
            out[k] = None if spec[k] is None else _num(spec, k, where, -1e300, 1e300)
    for side in ("left", "right"):
        if side in spec:
            ax = spec[side]
            if not isinstance(ax, dict) or set(ax) - {"label", "units", "log", "min", "max"}:
                raise Refuse(f"{where}: '{side}' must be an object with label, units, log, min, max.")
            clean = {}
            for k, v in ax.items():
                if k in ("label", "units"):
                    if not isinstance(v, str):
                        raise Refuse(f"{where}: {side}.{k} must be text.")
                elif k == "log":
                    if not isinstance(v, bool):
                        raise Refuse(f"{where}: {side}.log must be true or false.")
                elif v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
                    raise Refuse(f"{where}: {side}.{k} must be a number or null.")
                clean[k] = v
            out[side] = clean
    if spec.get("data") and (spec.get("x") or spec.get("series")):
        raise Refuse(f"{where}: give 'data' (the cells to make the chart from) or 'x' and 'series', not both.")
    if spec.get("data"):
        parts = sh_chart.split_ranges(spec["data"])
        fixed = [_chart_range(wb, sheets, t, where, "data", chart_sheet) for t in parts]
        if len({q.split("!")[0] for q in fixed}) > 1:
            raise Refuse(f"{where}: all the cells of 'data' must be on one sheet.")
        out["data"] = ", ".join(fixed)
    if spec.get("x"):
        out["x"] = _chart_range(wb, sheets, spec["x"], where, "x", chart_sheet)
    if "series" in spec:
        out["series"] = []
        for i, sr in enumerate(spec["series"], 1):
            w = f"{where}, series {i}"
            if not isinstance(sr, dict) or not sr.get("y"):
                raise Refuse(f"{w}: needs 'y', the range of its values.")
            item = {"y": _chart_range(wb, sheets, sr["y"], w, "y", chart_sheet)}
            if "label" in sr:
                item["label"] = str(sr["label"])
            if "axis" in sr:
                if sr["axis"] not in ("L", "R"):
                    raise Refuse(f"{w}: 'axis' must be L or R.")
                item["axis"] = sr["axis"]
            if "style" in sr:
                if sr["style"] not in ("line", "markers", "both"):
                    raise Refuse(f"{w}: 'style' must be line, markers or both.")
                item["style"] = sr["style"]
            if "color" in sr:
                item["color"] = _colour(sr["color"], w, "color", none_ok=False)
            out["series"].append(item)
    for key, fields, ranged in (("limits", ("axis", "value", "label", "color"), ("value",)), ("zones", ("axis", "lo", "hi", "label", "color"), ("lo", "hi")),
                                ("notes", ("x", "y", "text", "axis"), ())):
        if key in spec:
            out[key] = []
            for i, it in enumerate(spec[key], 1):
                w = f"{where}, {key[:-1]} {i}"
                if not isinstance(it, dict):
                    raise Refuse(f"{w}: must be an object.")
                clean = {}
                for f in fields:
                    if f in it:
                        v = it[f]
                        if f in ranged:
                            v = _guide(v, w, f)
                        elif f in ("x", "y"):
                            v = _num(it, f, w, -1e300, 1e300)
                        elif f == "color":
                            v = _colour(v, w, f, none_ok=False)
                        elif f == "axis" and v not in (("L", "R") if key == "notes" else ("L", "R", "X")):
                            raise Refuse(f"{w}: 'axis' must be {'L or R' if key == 'notes' else 'L, R or X'}.")
                        elif f in ("label", "text"):
                            v = str(v)
                        clean[f] = v
                if key != "notes" and "axis" not in clean:
                    raise Refuse(f"{w}: needs 'axis' (L, R or X).")
                out[key].append(clean)
    if "place_at" in spec:
        sh, r, c = parse_cell(spec["place_at"], where, "place_at")
        out["place_at"] = (r, c)
    if "size" in spec:
        sz = spec["size"]
        if not (isinstance(sz, list) and len(sz) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 160 <= v <= 2000 for v in sz)):
            raise Refuse(f"{where}: 'size' must be [width, height] in pixels, each from 160 to 2000.")
        out["size"] = [int(sz[0]), int(sz[1])]
    if adding and not (out.get("data") or out.get("series")):
        raise Refuse(f"{where}: a chart needs data (the cells to make it from) or series (with their y ranges).")
    return out


def _find_chart(wb, sheets, e, where):
    cid = e.get("id")
    if not isinstance(cid, str) or not cid:
        raise Refuse(f"{where}: 'id' must be a chart's id (read_workbook lists them).")
    if e.get("sheet"):
        name = _sheet(sheets, e, where)
        s = wb.get_sheet(name)
        hits = [(s, ch) for ch in (s.charts if s else []) if ch.get("id") == cid]
    else:
        hits = [(s, ch) for s in wb.sheets for ch in s.charts if ch.get("id") == cid]
    if not hits:
        ids = ", ".join(f"{ch.get('id')} (on {s.name})" for s in wb.sheets for ch in s.charts) or "there are no charts"
        raise Refuse(f"{where}: there is no chart '{cid}' ({ids}). A chart that an earlier edit of the same call adds has no id yet: put its changes into add_chart.")
    if len(hits) > 1:
        raise Refuse(f"{where}: more than one sheet has a chart '{cid}': add 'sheet'.")
    return hits[0][0].name, cid


def _check_add_chart(wb, sheets, e, where):
    name = _sheet(sheets, e, where)
    if sh_deps.matplotlib() is None:
        raise Refuse(f"{where}: matplotlib is needed to draw charts and is not installed here.")
    return {"_sheet": name, "_chart": check_chart_spec(wb, sheets, e.get("chart"), where, name, True)}


def _check_change_chart(wb, sheets, e, where):
    name, cid = _find_chart(wb, sheets, e, where)
    if sh_deps.matplotlib() is None:
        raise Refuse(f"{where}: matplotlib is needed to draw charts and is not installed here.")
    spec = check_chart_spec(wb, sheets, e.get("chart"), where, name, False)
    if not spec:
        raise Refuse(f"{where}: 'chart' says nothing to change.")
    return {"_sheet": name, "_id": cid, "_chart": spec}


def _check_delete_chart(wb, sheets, e, where):
    name, cid = _find_chart(wb, sheets, e, where)
    return {"_sheet": name, "_id": cid}


CHECKS = {"set_cells": _check_set_cells, "clear": _check_clear, "format": _check_format, "fill": _check_fill, "insert_rows": _check_shift, "delete_rows": _check_shift,
          "insert_cols": _check_shift, "delete_cols": _check_shift, "resize": _check_resize, "add_sheet": _check_add_sheet, "rename_sheet": _check_rename_sheet,
          "define_name": _check_define_name, "delete_name": _check_delete_name, "style_table": _check_style_table, "add_chart": _check_add_chart,
          "change_chart": _check_change_chart, "delete_chart": _check_delete_chart}


def check_edits(wb, edits):
    """Checks every edit without changing anything.  -> the edits with what was worked out of them (keys that start with _).  Raises Refuse."""
    if not isinstance(edits, list) or not edits:
        raise Refuse("'edits' must be a list with at least one edit.")
    if len(edits) > MAX_OPS:
        raise Refuse(f"At most {MAX_OPS} edits in one call; split them.")
    sheets = Sheets(wb)
    plan = []
    for i, e in enumerate(edits, 1):
        where = f"Edit {i}"
        if not isinstance(e, dict) or e.get("op") not in CHECKS:
            raise Refuse(f"{where}: 'op' must be one of {', '.join(CHECKS)}.")
        plan.append({**e, **CHECKS[e["op"]](wb, sheets, e, where)})
    return plan


# ------------------------------------------------------------------------------------------------------------------------------------------------ applying the edits
def _clamp(wb, name, rect, kind):
    """A whole column or row ('B:B') -> the cells the sheet uses of it; None when there is nothing."""
    r1, c1, r2, c2 = rect
    if kind in ("col", "row"):
        mr, mc = wb.extent(name)
        r2, c2 = min(r2, mr), min(c2, mc)
        if r1 > r2 or c1 > c2:
            return None
        if (r2 - r1 + 1) * (c2 - c1 + 1) > MAX_CELLS:
            raise Refuse(f"{rect_text(r1, c1, r2, c2)} is more than {MAX_CELLS:,} cells; do it in parts.")
    return (r1, c1, r2, c2)


def _where(name, rect):
    return f"{E.quote_sheet(name)}!{rect_text(*rect)}"


def _apply_set_cells(tab, e, where, touched, notes):
    wb, name = tab.wb, e["_sheet"]
    r0, c0 = e["_at"]
    wrote = []
    wb.begin("Write cells")
    try:
        for i, row in enumerate(e["values"]):
            for j, v in enumerate(row):
                if v is None:
                    continue
                r, c = r0 + i, c0 + j
                if isinstance(v, bool):
                    raw, hint = v, None
                elif isinstance(v, (int, float)):
                    raw, hint = float(v), None
                else:
                    raw, hint = B.parse_entry(v)
                cell = wb.cell(name, r, c)
                st = ...
                if hint and (cell is None or cell.fmt in ("General", None)):
                    st = B.style_of(fmt=hint) if not (cell and cell.st) else B.intern_style(cell.st._replace(fmt=hint))
                wb.set_raw(name, r, c, raw, st)
                if isinstance(raw, str) and raw.startswith("=") and len(raw) > 1 and len(wrote) < 5000:
                    wrote.append((r, c))
    finally:
        wb.end()
    bad = []
    for r, c in wrote:
        v = wb.value(name, r, c)
        if isinstance(v, E.Err):
            bad.append(f"{name}!{E.addr(r, c)} shows {v.code}")
    if bad:
        notes.append(f"{where}: " + "; ".join(bad[:6]) + (f"; and {len(bad) - 6} more" if len(bad) > 6 else "") + " (the formulas were written as given).")
    touched.append((name, (r0, c0, r0 + len(e["values"]) - 1, c0 + max(len(row) for row in e["values"]) - 1)))


def _apply_clear(tab, e, where, touched, notes):
    wb, name = tab.wb, e["_sheet"]
    rect = _clamp(wb, name, e["_rect"], e["_kind"])
    if rect is None:
        notes.append(f"{where}: there was nothing in {e['range']} to clear.")
        return
    what = e["_what"]
    if what == "formats":
        s = wb.get_sheet(name)
        r1, c1, r2, c2 = rect
        wb.begin("Clear formats")
        try:
            for (r, c), cell in list(s.cells.items()):
                if r1 <= r <= r2 and c1 <= c <= c2 and cell.st is not None:
                    wb._put(name, r, c, cell.raw, None, arr=cell.arr)
        finally:
            wb.end()
    else:
        wb.clear(name, rect, styles=(what == "all"))
    touched.append((name, rect))


def _apply_format(tab, e, where, touched, notes):
    wb, name = tab.wb, e["_sheet"]
    rect = _clamp(wb, name, e["_rect"], e["_kind"])
    if rect is None:
        notes.append(f"{where}: there is nothing in {e['range']} to format (the sheet uses no cell there); give the cells to format as a block such as A1:C9.")
        return
    wb.set_style(name, rect, **e["_style"])
    touched.append((name, rect))


def _apply_fill(tab, e, where, touched, notes):
    wb, name = tab.wb, e["_sheet"]
    wb.fill(name, e["_src"], e["_dst"])
    touched.append((name, e["_dst"]))


def _apply_shift(tab, e, where, touched, notes):
    wb, name = tab.wb, e["_sheet"]
    at, n, axis = e["_at"], e["_n"], e["_axis"]
    if e["op"].startswith("insert"):
        wb.insert(name, axis, at, n)
        mr, mc = wb.extent(name)
        touched.append((name, (at, 1, at + n - 1, max(mc, 1)) if axis == "r" else (1, at, max(mr, 1), at + n - 1)))
    else:
        wb.delete(name, axis, at, n)
        mr, mc = wb.extent(name)
        touched.append((name, (at, 1, at, max(mc, 1)) if axis == "r" else (1, at, max(mr, 1), at)))


def _apply_resize(tab, e, where, touched, notes):
    s = tab.wb.get_sheet(e["_sheet"])
    for key, sizes, default in (("_cols", s.col_w, DEF_W), ("_rows", s.row_h, DEF_H)):
        if e[key]:
            a, b, v = e[key]
            for i in range(a, b + 1):
                if v == default:
                    sizes.pop(i, None)
                else:
                    sizes[i] = v


def _apply_add_sheet(tab, e, where, touched, notes):
    tab.wb.add_sheet(e["_name"], e["_index"])


def _apply_rename_sheet(tab, e, where, touched, notes):
    if not tab.wb.rename_sheet(e["_old"], e["_new"]):
        raise Refuse(f"{where}: the sheet '{e['_old']}' could not be renamed to '{e['_new']}'.")


def _apply_define_name(tab, e, where, touched, notes):
    if not tab.wb.set_name(e["_name"], e["_refers"]):
        raise Refuse(f"{where}: '{e['_name']}' could not be defined.")


def _apply_delete_name(tab, e, where, touched, notes):
    tab.wb.delete_name(e["_name"])


def _apply_style_table(tab, e, where, touched, notes):
    wb, name = tab.wb, e["_sheet"]
    r1, c1, r2, c2 = e["_rect"]
    body1 = r1 + 1 if e["_header"] else r1
    wb.begin("Style table")
    try:
        if e["_header"]:
            kw = {"bold": True, "bg": e["_header_fill"], "align": e["_align_header"]}
            if e["_header_color"]:
                kw["fg"] = e["_header_color"]
            wb.set_style(name, (r1, c1, r1, c2), **kw)
        if e["_banded"] and body1 <= r2:
            for i, r in enumerate(range(body1, r2 + 1)):
                wb.set_style(name, (r, c1, r, c2), bg=e["_band_fill"] if i % 2 == 1 else None)
        for c, fmt in e["_formats"].items():
            if body1 <= r2:
                wb.set_style(name, (body1, c, r2, c), fmt=fmt)
    finally:
        wb.end()
    touched.append((name, e["_rect"]))


def _chart_props(wb, s, ch, spec):
    for k in ("type", "title", "x_label", "x_units", "x_log", "x_min", "x_max", "stacked", "swap", "grid", "legend"):
        if k in spec:
            ch[k] = spec[k]
    for side in ("left", "right"):
        if side in spec:
            ch.setdefault(side, sh_chart.axis_def()).update(spec[side])
    if "x" in spec:
        ch["x"] = spec["x"]
    if "series" in spec:
        ch["series"] = []
        for i, sr in enumerate(spec["series"]):
            item = {"y": sr["y"], "label": sr.get("label", ""), "axis": sr.get("axis", "L"), "style": sr.get("style", "line")}
            item["color"] = sr.get("color") or sh_chart.next_color(ch, i)
            ch["series"].append(item)
        ch["data"] = {"range": "", "headers": None, "x_col": None, "switch": False}
    if "limits" in spec:
        ch["limits"] = [{"axis": it["axis"], "value": it["value"], "label": it.get("label", ""), "color": it.get("color", DEFAULT_LIMIT_COLOUR)} for it in spec["limits"]]
    if "zones" in spec:
        ch["zones"] = [{"axis": it["axis"], "lo": it["lo"], "hi": it["hi"], "label": it.get("label", ""), "color": it.get("color", "#c27a00")} for it in spec["zones"]]
    if "notes" in spec:
        ch["notes"] = [{"x": it["x"], "y": it["y"], "text": it["text"], "axis": it.get("axis", "L")} for it in spec["notes"]]
    if "size" in spec:
        ch["size"] = list(spec["size"])


def _chart_ok(wb, ch, where):
    bad = sh_chart.problems(wb, ch)
    if bad:
        raise Refuse(f"{where}: the chart cannot be drawn from those cells: " + " ".join(bad))


def _free_pos(s, pos, own=None):
    """The place for a new chart: where asked, moved down and right while another chart is exactly there."""
    pos = list(pos)
    while any(c is not own and list(c.get("pos") or []) == pos for c in s.charts):
        pos = [pos[0] + 24, pos[1] + 24]
    return pos


def _apply_add_chart(tab, e, where, touched, notes):
    wb = tab.wb
    s = wb.get_sheet(e["_sheet"])
    spec = e["_chart"]
    preset = sh_presets.get(sh_presets.default_name())
    bounds = None
    if spec.get("data"):
        rects, dsheet = [], None
        for t in sh_chart.split_ranges(spec["data"]):
            p = wb.parse_range(t, s.name)
            if p is None or wb.get_sheet(p[0]) is None:
                raise Refuse(f"{where}: '{t}' is not a range of cells.")
            dsheet = p[0]
            rects.append(tuple(p[1:]))
        ch = sh_chart.from_rects(wb, dsheet, rects, s.charts, preset)
        bounds = (min(a[0] for a in rects), min(a[1] for a in rects), max(a[2] for a in rects), max(a[3] for a in rects))
        if not ch["series"]:
            raise Refuse(f"{where}: no series could be made from {spec['data']} (a chart needs at least a column of numbers).")
    else:
        ch = sh_chart.blank(sh_chart.new_id(s.charts), preset=preset)
    _chart_props(wb, s, ch, {k: v for k, v in spec.items() if k != "data"})
    if "place_at" in spec:
        pos = cell_pos(s, *spec["place_at"])
    elif bounds:
        mr, mc = wb.extent(s.name)
        pos = cell_pos(s, bounds[0], bounds[3] + 2) if dsheet == s.name else cell_pos(s, 1, mc + 2)
    else:
        mr, mc = wb.extent(s.name)
        pos = cell_pos(s, 1, mc + 2)
    ch["pos"] = _free_pos(s, pos)
    s.charts.append(ch)
    _chart_ok(wb, ch, where)
    notes.append(f"Added chart '{ch['id']}' on '{s.name}'.")
    tab._gate_chart_touched = True


def _apply_change_chart(tab, e, where, touched, notes):
    wb = tab.wb
    s = wb.get_sheet(e["_sheet"])
    ch = next(c for c in s.charts if c.get("id") == e["_id"])
    spec = e["_chart"]
    if spec.get("data"):
        ch["data"]["range"] = spec["data"]
        msg = sh_chart.rebuild(wb, ch, s.name)
        if msg:
            raise Refuse(f"{where}: {msg}")
    _chart_props(wb, s, ch, {k: v for k, v in spec.items() if k != "data"})
    if "place_at" in spec:
        ch["pos"] = _free_pos(s, cell_pos(s, *spec["place_at"]), own=ch)
    _chart_ok(wb, ch, where)
    notes.append(f"Changed chart '{ch['id']}' on '{s.name}'.")
    tab._gate_chart_touched = True


def _apply_delete_chart(tab, e, where, touched, notes):
    s = tab.wb.get_sheet(e["_sheet"])
    s.charts = [c for c in s.charts if c.get("id") != e["_id"]]
    notes.append(f"Deleted chart '{e['_id']}' from '{s.name}'.")
    tab._gate_chart_touched = True


APPLY = {"set_cells": _apply_set_cells, "clear": _apply_clear, "format": _apply_format, "fill": _apply_fill, "insert_rows": _apply_shift, "delete_rows": _apply_shift,
         "insert_cols": _apply_shift, "delete_cols": _apply_shift, "resize": _apply_resize, "add_sheet": _apply_add_sheet, "rename_sheet": _apply_rename_sheet,
         "define_name": _apply_define_name, "delete_name": _apply_delete_name, "style_table": _apply_style_table, "add_chart": _apply_add_chart,
         "change_chart": _apply_change_chart, "delete_chart": _apply_delete_chart}


def edit(tab, edits, notes=None):
    """Checks and applies the edits as one undo step.  -> (changed, [(sheet, rect) touched]).  Raises Refuse (and leaves the workbook as it was, its undo and redo steps too).
    `notes` (a list) gets what the person or the model should be told besides "done" (a formula that shows an error, the id of a chart that was added)."""
    wb = tab.wb
    plan = check_edits(wb, edits)
    notes = notes if notes is not None else []
    saved = (list(wb._undo), list(wb._redo))
    before, v0 = wb.to_json(), wb.version
    wb._group, wb._tx = None, None                                   # (a group that an earlier call left open, because it crashed, is dropped)
    n = len(plan)
    wb.begin_group(f"Claude: {n} change{'s' if n != 1 else ''}")
    touched = []
    tab._gate_chart_touched = False
    try:
        for i, e in enumerate(plan, 1):
            APPLY[e["op"]](tab, e, f"Edit {i}", touched, notes)
        wb.end_group()
    except Exception as ex:                                          # noqa: BLE001
        wb._group, wb._tx, wb._snap = None, None, None
        wb._load_state(before)
        wb._undo[:] = saved[0]
        wb._redo[:] = saved[1]
        wb.version = v0                                              # (the workbook is exactly as it was: not "changed", not "unsaved")
        if isinstance(ex, Refuse):
            raise
        raise Refuse(f"An edit could not be applied ({type(ex).__name__}: {ex}); nothing was changed.")
    changed = wb._undo != saved[0]
    if changed:
        wb._structure()                                              # (the sheets' tabs, sizes and charts follow; the workbook counts as changed)
        if tab._gate_chart_touched:
            try:
                tab.on_charts_changed()
            except Exception:                                        # noqa: BLE001
                pass
    return changed, touched


# ------------------------------------------------------------------------------------------------------------------------------------------------ what the person sees
_flashing = {}


def show_flash(tab, touched):
    """The cells that Claude changed get a light background for a few seconds (display only: nothing in the workbook)."""
    by = {}
    for name, rect in touched:
        by.setdefault(name, []).append(rect)
    try:
        tab.grid.set_flash(by)
    except Exception:                                                # noqa: BLE001
        return
    t = _flashing.get(id(tab))
    if t is None:
        t = QTimer()
        t.setSingleShot(True)
        _flashing[id(tab)] = t
    try:
        t.timeout.disconnect()
    except TypeError:
        pass
    ref = weakref.ref(tab)
    t.timeout.connect(lambda: clear_flash(ref()))
    t.start(FLASH_MS)


def clear_flash(tab):
    if tab is None:
        return
    t = _flashing.pop(id(tab), None)
    if t is not None:
        t.stop()
    try:
        tab.grid.set_flash({})
    except (RuntimeError, AttributeError):                           # (the tab is gone)
        pass


# ------------------------------------------------------------------------------------------------------------------------------------------------ the two tools
class Handler:
    """What the door's controller (dc_gate_tools.Controller) asks of the Sheets add-on: the workbooks' rows of list_documents, read_workbook and edit_workbook."""
    key = "workbooks"

    def __init__(self, GT):
        import dc_gate as G
        self.GT, self.G = GT, G

    def where(self, tab):
        bf = getattr(tab, "block_file", None)
        if bf:
            import os
            return f"the block '{os.path.splitext(os.path.basename(bf))[0]}' of a Workbench project"
        import os
        return os.path.basename(tab.path) if getattr(tab, "path", None) else "not saved yet"

    def list_rows(self):
        rows, lines = [], []
        for did, tab, mode in self.GT.GATE.shared(KIND):
            wb = tab.wb
            sheets = [{"name": s.name, "used": used_text(s), "charts": len(s.charts)} for s in wb.sheets]
            row = {"id": did, "title": tab.title(), "where": self.where(tab), "sheets": sheets, "charts": sum(len(s.charts) for s in wb.sheets), "version": hand_out(tab),
                   "unsaved": bool(tab.is_dirty()), "access": mode}
            rows.append(row)
            nch = row["charts"]
            lines.append(f"{did}: workbook \"{row['title']}\" ({row['where']}), sheets: " + ", ".join(f"{x['name']} ({x['used']})" for x in sheets)
                         + f"; {nch} chart{'s' if nch != 1 else ''}, version {row['version']}, {'unsaved changes' if row['unsaved'] else 'saved'}, access: {mode}")
        return rows, lines

    def clear_flash(self, tab):
        clear_flash(tab)

    def call(self, name, args):
        if name == "read_workbook":
            return self.read_workbook(args)
        return self.edit_workbook(args)

    def _tab(self, args):
        return self.GT.GATE.resolve(args.get("workbook"), KIND)

    def read_workbook(self, args):
        G = self.G
        tab, mode = self._tab(args)
        sheet, rng = args.get("sheet"), args.get("range")
        formats, mx = args.get("formats", False), args.get("max_chars", 60000)
        if (sheet is not None and not isinstance(sheet, str)) or (rng is not None and not isinstance(rng, str)):
            raise G.ToolError("'sheet' and 'range' must be text.")
        if not isinstance(formats, bool):
            raise G.ToolError("'formats' must be true or false.")
        if isinstance(mx, bool) or not isinstance(mx, int) or mx < 1000:
            raise G.ToolError("'max_chars' must be a whole number, at least 1000.")
        did = self.GT.GATE.id_of(tab)
        try:
            if sheet is None and rng is None and not formats:
                text, ver = overview(tab, did)
                data = {"workbook": did, "version": ver, "sheets": tab.wb.sheet_names()}
            else:
                text, ver, data = read_range(tab, did, sheet, rng, formats, min(mx, 200000))
        except Refuse as ex:
            raise G.ToolError(str(ex))
        self.GT.GATE.note(tab, f"Claude read this workbook (version {ver}).")
        return G.ToolResult(text, data or {"workbook": did, "version": ver})

    def edit_workbook(self, args):
        G, GT = self.G, self.GT
        tab, mode = self._tab(args)
        did = GT.GATE.id_of(tab)
        if mode != "edit":
            raise G.ToolError(f"{did} is open to you for reading only. Ask the person to set it to 'Can read and edit' (the Claude tab) in OpenPara.")
        ver = args.get("version")
        if isinstance(ver, bool) or not isinstance(ver, int):
            raise G.ToolError("'version' must be the version number that read_workbook gave.")
        cur = version(tab)
        if ver != cur or getattr(tab, "_gate_read", None) != cur:
            raise G.ToolError(f"The workbook changed since version {ver} (it is at version {cur} now: the person is working in it, or it was changed in OpenPara), or you have not read it yet. "
                              "Nothing was changed. Read it again with read_workbook and make the edits from that.")
        if tab.grid.edit is not None:
            raise G.ToolError("The person is typing in a cell right now. Nothing was changed; try again in a moment.")
        notes = []
        try:
            changed, touched = edit(tab, args.get("edits"), notes)
        except Refuse as ex:
            raise G.ToolError(f"{ex} Nothing was changed.")
        new = hand_out(tab)
        n = len(args["edits"])
        if changed:
            show_flash(tab, touched)
            GT.GATE.note(tab, f"Claude made {n} change{'s' if n != 1 else ''} to this workbook (one undo step: Ctrl+Z takes them all back).", warn=True)
        where = [_where(name, rect) for name, rect in touched]
        msg = ((f"Applied {n} edit{'s' if n != 1 else ''} as one undo step. " if changed else f"{n} edit{'s' if n != 1 else ''} checked and applied, but nothing was different afterwards. ")
               + f"The workbook is now at version {new}; you can edit on that version if the person does not touch the workbook, and read it again to see the result."
               + (f" Cells changed: {', '.join(where[:12])}" + (f" and {len(where) - 12} more" if len(where) > 12 else "") + "." if where else "")
               + (" " + " ".join(notes) if notes else ""))
        return G.ToolResult(msg, {"version": new, "changed": changed, "touched": where, "notes": notes})
