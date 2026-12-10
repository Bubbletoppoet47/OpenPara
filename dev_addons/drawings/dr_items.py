"""dr_items.py - what is drawn on the sheet itself (no Qt here): notes (text, with a leader if wanted), balloons (a number in a circle, with a leader to a view) and plain drawing items
(line, rectangle, circle, arc: no constraints, just where they were put).  The geometry, the shapes the renderer paints and the canvas picks, the handles a person drags.

    A note:    {"id": "n1", "type": "note", "text": "...", "pos": [x, y] (the top-left corner of the text, sheet mm, y up), "size": points,
                "leader": None | {"kind": "straight" | "bent", "view": vid | None, "p": [x, y]},
                "pattern": None | {"a1", "s1", "c1", "a2", "s2", "c2"}}     a linear pattern: c1 notes (the note itself is the first) s1 mm apart along the direction a1 (degrees,
                                                                         0 = to the right, counter-clockwise), and c2 rows of them s2 mm apart along a2; every copy has its own copy of the leader
               the tip of the leader is a point in the frame of a view (so it follows the view when the view moves or changes scale), or a point of the sheet (view None)
    A balloon: {"id": "b1", "type": "balloon", "text": "1", "view": vid, "tip": [x, y] (in the view's frame), "snap": bool (the tip is on an edge: an arrow; else a dot),
                "pos": [x, y] (the middle of the circle, sheet mm)}
    A table:   {"id": "t1", "type": "table", "pos": [x, y] (the top-left corner, sheet mm, y up), "size": points (one text size for the whole table), "rows": [[text, ...], ...]
                (every row has as many cells as the first; text only), "header": bool (the first row is a header: a heavier rule under it), "align": ["left" | "center" | "right"]
                for every column, "widths": [mm, ...] for every column (0 = as wide as its text needs; a number is the least width: a column is never narrower than its text)}
               typed by hand (no import); the cells are as wide as the text and the rows as tall as the text, so what is typed always fits.
               "fmt": [[None | {...}, ...], ...] the style of every cell (the same shape as "rows"; None = the table's own): "font" (family; none = the sheet font), "size" (points),
               "bold", "italic", "underline" (true), "color" (text, "#rrggbb"), "fill" (the background, "#rrggbb"), "align" (this cell's own, over its column's)
               "merges": [[r0, c0, r1, c1], ...] (only when there are some; DRW-12) cells a person joined into one: the rectangle from (r0, c0) to (r1, c1), both included, two cells or more, none
               overlapping another.  The top-left cell of a merge is the merged cell: its text and its style are what is shown, over the whole rectangle (no rule inside it, one fill, the text
               aligned across it); the other cells of the rectangle stay in "rows" and "fmt" but are empty and not drawn.  Nothing is merged unless a person does it.
    An item:   {"id": "l1", "type": "line" | "rect" | "circle" | "arc", ...} in sheet mm:  line "p": [[x, y], [x, y]];  rect "p": [[xmin, ymin], [xmax, ymax]];  circle "c", "r";
               arc "c", "r", "a0", "a1" (counter-clockwise from a0 to a1, radians, a1 - a0 in (0, 2 pi])

    new_table(pos, rows, size, header, align, widths) / clean_table(t) / bom_starter() / parse_paste(text) / table_layout(t, metrics) / table_shape(t, metrics)    tables
    cell_style(t, r, c) / clean_fmt(f) / sync_fmt(t) / cell_at(t, p, metrics) / table_gutters(t, metrics)    the style a cell has, a style mended, "fmt" the shape of "rows", the cell under a point
    table_merges(t) / merge_map(t) / merge_at(t, r, c) / expand_box(t, box) / visible_cells(t, box)    the merged cells of a table, which one a cell is in, a pick grown to hold whole merges
    note_shape(n, tip, metrics) / balloon_shape(b, tip, metrics) / item_shape(it)     what is painted: "segs" (polylines), "heads" [(tip, direction away from the tip along the line, size)],
        "dots" [(point, radius)], "lines" [(text, (x, baseline y))], "size" (points), "box" (all of it), "boxes" (one for each copy of a note), "circle" (c, r), "arc" (c, r, a0, a1), "kind"
    distance(shape, p)                  how far a point is from it (0 on a note's text, inside a balloon)
    handles(item) / drag_handle(item, name, p) / translate(item, dx, dy)
    Metrics(size, width, cap, pitch)    how big text is (the renderer measures it with the real font; without one a plain estimate is used)
"""
import math

import dr_annot as A

TAU = 2.0 * math.pi
PT = 25.4 / 72.0                    # one point in mm
NOTE_SIZE = 14.0                    # points: the same height as the numbers of a dimension
NOTE_SIZES = (8, 10, 12, 14, 18, 24, 36)
BALLOON_SIZE = 14.0
LEAD_GAP = 1.2                      # the leader stops this far from the text
LAND = 6.0                          # the length of the level part of a bent leader
BALLOON_R = 4.5                     # the smallest balloon (mm); a longer number makes it bigger
BALLOON_PAD = 1.4
DOT_R = 0.8                         # the dot at the end of a leader that ends on a face
DRAW_W = 0.35                       # the weight of the lines that are drawn on the sheet (mm)
DRAW_TYPES = ("line", "rect", "circle", "arc")
MIN_R = 0.05
TABLE_SIZE = 10.0                   # points: the text of a table (2.5 mm capitals, the smaller size of ISO 3098)
TABLE_W = DRAW_W                    # the rules of a table (mm); the one under the header is twice as heavy
HEAVY_W = 2.0 * DRAW_W
TABLE_MAX_ROWS, TABLE_MAX_COLS = 100, 12
TABLE_ALIGNS = ("left", "center", "right")
TABLE_MIN_COL = 4.0                 # a column is at least this wide (mm)
TABLE_MAX_COL = 400.0
TABLE_CELL_CHARS = 200
TABLE_FMT_KEYS = ("font", "size", "bold", "italic", "underline", "color", "fill", "align")
MAX_COPIES = 400                    # a pattern of notes is at most this many
MIN_SPACING = 0.1


# ---------------------------------------------------------------------------------------------------------------------------- text metrics
class Metrics:
    """How big text of a size (points) is, in mm: width(line), cap (a capital's height), pitch (one line to the next)."""

    def __init__(self, size, width=None, cap=None, pitch=None, bold=False):
        em = size * PT
        self.size = size
        self.em = em
        self.cap = cap if cap is not None else 0.72 * em
        self.pitch = pitch if pitch is not None else 1.3 * em
        self._w = width
        self._bold = bold

    def width(self, line):
        return self._w(line) if self._w is not None else (0.59 if self._bold else 0.55) * self.em * len(line)


def default_metrics(size, font=None, bold=False, italic=False):
    return Metrics(size, bold=bool(bold))


def _hyp(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _unit(a, b):
    """The direction from a to b (a unit vector); (1, 0) when they are the same point."""
    d = math.hypot(b[0] - a[0], b[1] - a[1])
    return ((b[0] - a[0]) / d, (b[1] - a[1]) / d) if d > 1e-12 else (1.0, 0.0)


# ---------------------------------------------------------------------------------------------------------------------------- making the records
def clean_size(size):
    try:
        s = float(size)
    except (TypeError, ValueError):
        return NOTE_SIZE
    return min(200.0, max(2.0, s)) if s == s else NOTE_SIZE


def new_note(text, pos, size=NOTE_SIZE, leader=None):
    n = {"type": "note", "text": str(text), "pos": [float(pos[0]), float(pos[1])], "size": clean_size(size), "leader": None}
    if leader:
        n["leader"] = {"kind": "bent" if leader.get("kind") == "bent" else "straight", "view": leader.get("view"), "p": [float(leader["p"][0]), float(leader["p"][1])]}
    return n


def new_balloon(text, view, tip, pos, snap=True):
    return {"type": "balloon", "text": str(text), "view": view, "tip": [float(tip[0]), float(tip[1])], "snap": bool(snap), "pos": [float(pos[0]), float(pos[1])]}


def new_item(kind, **g):
    """A drawing item from what was clicked: line (a, b), rect (a, b: opposite corners), circle (c, through: a point of the circle), arc (c, start, end); None when there is nothing to draw."""
    if kind == "line":
        a, b = g["a"], g["b"]
        return {"type": "line", "p": [[float(a[0]), float(a[1])], [float(b[0]), float(b[1])]]} if _hyp(a, b) > 1e-6 else None
    if kind == "rect":
        a, b = g["a"], g["b"]
        x0, x1, y0, y1 = min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1])
        return {"type": "rect", "p": [[float(x0), float(y0)], [float(x1), float(y1)]]} if x1 - x0 > 1e-6 and y1 - y0 > 1e-6 else None
    if kind == "circle":
        r = _hyp(g["c"], g["through"])
        return {"type": "circle", "c": [float(g["c"][0]), float(g["c"][1])], "r": float(r)} if r > MIN_R else None
    if kind == "arc":
        c, s, e = g["c"], g["start"], g["end"]
        r = _hyp(c, s)
        if r <= MIN_R or _hyp(c, e) <= 1e-9:
            return None
        a0 = math.atan2(s[1] - c[1], s[0] - c[0])
        sweep = (math.atan2(e[1] - c[1], e[0] - c[0]) - a0) % TAU
        if sweep < 1e-3:
            return None
        return {"type": "arc", "c": [float(c[0]), float(c[1])], "r": float(r), "a0": float(a0), "a1": float(a0 + sweep)}
    return None


def valid(it):
    """True when a record read from a file has everything a note / balloon / drawing item needs (a damaged file must not break the window)."""
    try:
        if not isinstance(it.get("id"), str):
            return False
        t = it.get("type")
        pt = lambda q: (float(q[0]), float(q[1]))
        if t == "note":
            pt(it["pos"])
            str(it["text"])
            ld = it.get("leader")
            if ld:
                pt(ld["p"])
                if ld.get("kind") not in ("straight", "bent"):
                    return False
            return True
        if t == "balloon":
            pt(it["pos"])
            pt(it["tip"])
            return isinstance(it.get("view"), str)
        if t in ("line", "rect"):
            pt(it["p"][0])
            pt(it["p"][1])
            return True
        if t == "circle":
            pt(it["c"])
            return float(it["r"]) > 0
        if t == "arc":
            pt(it["c"])
            return float(it["r"]) > 0 and float(it["a1"]) > float(it["a0"])
        if t == "table":
            pt(it["pos"])
            clean_table(it)                                            # (a table that is a little damaged is mended; one that is nothing is not a table)
            return True
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return False
    return False


# ---------------------------------------------------------------------------------------------------------------------------- tables
def clean_cell(x):
    """The text of a cell: one line (a new line or a tab is a space), at most TABLE_CELL_CHARS."""
    t = str(x if x is not None else "").replace("\r\n", " ").replace("\n", " ").replace("\r", " ").replace("\t", " ")
    return t[:TABLE_CELL_CHARS]


def _clean_width(w):
    try:
        f = float(w)
    except (TypeError, ValueError):
        return 0.0
    if not (f == f) or f <= 0:
        return 0.0
    return min(TABLE_MAX_COL, max(TABLE_MIN_COL, f))


def clean_table(t):
    """Mends a table record in place (what a person typed or a file holds): rows of the same length of single-line text, between 1 x 1 and TABLE_MAX_ROWS x TABLE_MAX_COLS, one alignment
    and one width for every column, a size in range.  Raises ValueError when there is no row at all."""
    rows = t.get("rows")
    if not isinstance(rows, (list, tuple)) or not rows:
        raise ValueError("a table has at least one row")
    rows = [list(r) if isinstance(r, (list, tuple)) else [r] for r in rows][:TABLE_MAX_ROWS]
    n = max(1, min(TABLE_MAX_COLS, max(len(r) for r in rows)))
    t["rows"] = [[clean_cell(c) for c in (r + [""] * n)[:n]] for r in rows]
    al = list(t.get("align") or [])
    t["align"] = [al[i] if i < len(al) and al[i] in TABLE_ALIGNS else "left" for i in range(n)]
    ws = list(t.get("widths") or [])
    t["widths"] = [_clean_width(ws[i]) if i < len(ws) else 0.0 for i in range(n)]
    try:
        t["size"] = clean_size(float(t.get("size", TABLE_SIZE)))
    except (TypeError, ValueError):
        t["size"] = TABLE_SIZE
    t["header"] = bool(t.get("header", False))
    fm = t.get("fmt")
    fm = fm if isinstance(fm, (list, tuple)) else []
    t["fmt"] = [[clean_fmt(fm[i][j]) if i < len(fm) and isinstance(fm[i], (list, tuple)) and j < len(fm[i]) else None for j in range(n)] for i in range(len(t["rows"]))]
    clean_merges(t)
    return t


def clean_merges(t):
    """Mends "merges" of a table whose rows are mended: each one a rectangle of two cells or more inside the table, none over another (the later one goes); the cells a merge hides say
    nothing.  A table with no merge has no "merges" key at all."""
    nr, nc = len(t["rows"]), len(t["rows"][0])
    raw = t.get("merges")
    out, used = [], set()
    for m in raw if isinstance(raw, (list, tuple)) else []:
        try:
            r0, c0, r1, c1 = (int(x) for x in m)
        except (TypeError, ValueError, OverflowError):
            continue
        r0, r1, c0, c1 = max(0, min(r0, r1)), min(nr - 1, max(r0, r1)), max(0, min(c0, c1)), min(nc - 1, max(c0, c1))
        if r0 > r1 or c0 > c1 or (r0 == r1 and c0 == c1):
            continue
        cells = {(r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)}
        if cells & used:
            continue
        used |= cells
        out.append([r0, c0, r1, c1])
    out.sort()
    for r0, c0, r1, c1 in out:
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if (r, c) != (r0, c0):
                    t["rows"][r][c] = ""
    if out:
        t["merges"] = out
    else:
        t.pop("merges", None)
    return t


def table_merges(t):
    """The merged cells of a table: [(r0, c0, r1, c1)], the corners included; [] when none."""
    return [tuple(m) for m in (t.get("merges") or [])]


def merge_map(t):
    """{(row, column): (r0, c0, r1, c1)} for every cell that is part of a merge (the merged cell itself too)."""
    out = {}
    for mg in table_merges(t):
        for r in range(mg[0], mg[2] + 1):
            for c in range(mg[1], mg[3] + 1):
                out[(r, c)] = mg
    return out


def merge_at(t, r, c):
    """The merge (r0, c0, r1, c1) that the cell (r, c) is part of; None when it is a cell of its own."""
    for mg in table_merges(t):
        if mg[0] <= r <= mg[2] and mg[1] <= c <= mg[3]:
            return mg
    return None


def expand_box(t, box):
    """The box (r0, c0, r1, c1) grown until it cuts no merged cell: a pick that touches a merge holds all of it."""
    r0, c0, r1, c1 = box
    mgs = table_merges(t)
    grown = bool(mgs)
    while grown:
        grown = False
        for m in mgs:
            if m[0] <= r1 and m[2] >= r0 and m[1] <= c1 and m[3] >= c0 and (m[0] < r0 or m[2] > r1 or m[1] < c0 or m[3] > c1):
                r0, c0, r1, c1 = min(r0, m[0]), min(c0, m[1]), max(r1, m[2]), max(c1, m[3])
                grown = True
    return r0, c0, r1, c1


def visible_cells(t, box=None):
    """The cells that are seen in the box (all the table when None): a merged cell is one of them, the cells it hides are not.  -> [(row, column)]."""
    nr, nc = len(t["rows"]), len(t["rows"][0])
    r0, c0, r1, c1 = box if box is not None else (0, 0, nr - 1, nc - 1)
    mm = merge_map(t)
    return [(r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1) if not (mm.get((r, c)) and mm[(r, c)][:2] != (r, c))]


def _hex(x):
    """'#rrggbb' (lower case) from a colour written as '#rgb' or '#rrggbb'; None when it is not one."""
    if not isinstance(x, str):
        return None
    h = x.strip().lstrip("#").lower()
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6 or any(c not in "0123456789abcdef" for c in h):
        return None
    return "#" + h


def clean_fmt(f):
    """The style of one cell mended: only the keys that are known, with values in range (bold, italic, underline only when true).  None when nothing is set."""
    if not isinstance(f, dict):
        return None
    out = {}
    for k, v in f.items():
        if k == "font" and isinstance(v, str) and v.strip():
            out[k] = v.strip()[:80]
        elif k == "size":
            try:
                z = float(v)
            except (TypeError, ValueError):
                continue
            if z == z and 2.0 <= z <= 200.0:
                out[k] = z
        elif k in ("bold", "italic", "underline") and v is True:
            out[k] = True
        elif k in ("color", "fill") and _hex(v) is not None:
            out[k] = _hex(v)
        elif k == "align" and v in TABLE_ALIGNS:
            out[k] = v
    return out or None


def sync_fmt(t):
    """Makes "fmt" the shape of "rows" again after rows or columns were added (new cells have no style of their own)."""
    nr, nc = len(t["rows"]), len(t["rows"][0])
    fm = t.get("fmt") if isinstance(t.get("fmt"), list) else []
    fm = [list(r) if isinstance(r, list) else [] for r in fm][:nr]
    fm += [[] for _ in range(nr - len(fm))]
    t["fmt"] = [(r + [None] * nc)[:nc] for r in fm]


def cell_style(t, r, c):
    """What a cell looks like: {"font" ("" = the sheet font), "size", "bold", "italic", "underline", "color" (None = the line colour), "fill" (None = no fill), "align"}: its own style over the
    table's (the size of the whole table, the alignment of its column)."""
    f = None
    try:
        f = t["fmt"][r][c]
    except (KeyError, IndexError, TypeError):
        f = None
    f = f or {}
    al = t.get("align") or []
    return {"font": f.get("font", ""), "size": clean_size(f.get("size", t.get("size", TABLE_SIZE))), "bold": bool(f.get("bold")), "italic": bool(f.get("italic")),
            "underline": bool(f.get("underline")), "color": f.get("color"), "fill": f.get("fill"), "align": f.get("align") or (al[c] if c < len(al) else "left")}


def bom_starter():
    """The rows of a new table: a bill of materials, the headings and three empty rows.  -> (rows, align)."""
    return [["Item", "Qty", "Part number", "Description"], ["", "", "", ""], ["", "", "", ""], ["", "", "", ""]], ["center", "center", "left", "left"]


def new_table(pos, rows=None, size=TABLE_SIZE, header=True, align=None, widths=None):
    if rows is None:
        rows, align = bom_starter()
    t = {"type": "table", "pos": [float(pos[0]), float(pos[1])], "rows": rows, "size": size, "header": header, "align": align or [], "widths": widths or []}
    return clean_table(t)


def parse_paste(text):
    """The cells of text copied from a spreadsheet or typed: a new line ends a row, a tab ends a cell.  -> [[str]]; [] when there is nothing."""
    s = str(text).replace("\r\n", "\n").replace("\r", "\n")
    if s.endswith("\n"):
        s = s[:-1]
    if s == "":
        return []
    return [[clean_cell(c) for c in line.split("\t")] for line in s.split("\n")]


def _cell_metrics(mt, st):
    """The metrics of a cell's text; a metrics function that only knows sizes is asked for the size alone when the cell has no font of its own."""
    if st["font"] or st["bold"] or st["italic"]:
        try:
            return mt(st["size"], st["font"] or None, st["bold"], st["italic"])
        except TypeError:
            pass
    return mt(st["size"])


def table_layout(t, mt=default_metrics):
    """Where the rules of a table are: {"m": metrics (of the table's own size), "colw": [mm], "rowh": mm (a row of the table's own size), "rowhs": [mm for every row], "xs": [x of each vertical
    rule, one more than columns], "ys": [y of each horizontal rule, from the top down, one more than rows], "styles": [[cell style]], "cm": [[metrics of each cell's text]], "owner": {(row, column):
    the merge (r0, c0, r1, c1) the cell is part of}}.  A column is as wide as its widest text and its two margins (or the width asked for, when that is more), a row as tall as its tallest cell: a
    capital and its margins.  A merged cell does not make one column wider: only when its text is wider than all the columns it spans, those grow (by the same each); likewise its rows."""
    m = mt(clean_size(t.get("size", TABLE_SIZE)))
    padx, pady = 0.6 * m.em, 0.5 * m.em
    rows = t["rows"]
    ncol = len(rows[0])
    nrow = len(rows)
    owner = merge_map(t)
    styles = [[cell_style(t, i, j) for j in range(ncol)] for i in range(len(rows))]
    plain = all(not (st["font"] or st["bold"] or st["italic"]) and abs(st["size"] - m.size) < 1e-9 for r_ in styles for st in r_)
    cm = [[m if plain else _cell_metrics(mt, st) for st in r_] for r_ in styles]
    asked = list(t.get("widths") or [])
    colw = []
    for c in range(ncol):
        need = max((cm[i][c].width(rows[i][c]) + 1.2 * cm[i][c].em for i in range(nrow) if (i, c) not in owner), default=0.0)
        colw.append(max(need, TABLE_MIN_COL, float(asked[c]) if c < len(asked) else 0.0))
    rowh = m.cap + 2.0 * pady
    rowhs = []
    for i in range(nrow):
        hs = [cm[i][j].cap + 1.0 * cm[i][j].em for j in range(ncol) if (i, j) not in owner or (owner[(i, j)][0] == owner[(i, j)][2] and owner[(i, j)][:2] == (i, j))]
        rowhs.append(max(hs, default=rowh))
    for r0, c0, r1, c1 in sorted(table_merges(t), key=lambda g: g[3] - g[1]):          # a merged cell whose text is wider than its columns widens them
        txt = rows[r0][c0]
        if txt != "":
            more = cm[r0][c0].width(txt) + 1.2 * cm[r0][c0].em - sum(colw[c0:c1 + 1])
            if more > 1e-9:
                for c in range(c0, c1 + 1):
                    colw[c] += more / (c1 - c0 + 1)
    for r0, c0, r1, c1 in sorted(table_merges(t), key=lambda g: g[2] - g[0]):          # (and one that is taller than its rows makes them taller)
        if r1 > r0:
            more = cm[r0][c0].cap + 1.0 * cm[r0][c0].em - sum(rowhs[r0:r1 + 1])
            if more > 1e-9:
                for r in range(r0, r1 + 1):
                    rowhs[r] += more / (r1 - r0 + 1)
    x0, y0 = t["pos"]
    xs = [x0]
    for w in colw:
        xs.append(xs[-1] + w)
    ys = [y0]
    for h in rowhs:
        ys.append(ys[-1] - h)
    return {"m": m, "colw": colw, "rowh": rowh, "rowhs": rowhs, "xs": xs, "ys": ys, "padx": padx, "pady": pady, "styles": styles, "cm": cm, "owner": owner}


def _runs(flags):
    """[(first, last)] of the stretches of True in a list."""
    out, start = [], None
    for k, f in enumerate(flags):
        if f and start is None:
            start = k
        elif not f and start is not None:
            out.append((start, k - 1))
            start = None
    if start is not None:
        out.append((start, len(flags) - 1))
    return out


def table_shape(t, mt=default_metrics):
    """A table as lines: "segs" (the rules), "heavy" (the rule under the header), "lines" (the text of every cell, aligned), "box" (all of it), "boxes" (the text of each cell: what a
    click on a table hits besides the rules), "fills" ([(x0, y0, x1, y1, "#rrggbb")]: the backgrounds, painted first) and "cells" (the text of every cell with what it looks like: [{"r", "c", "text",
    "pos" (the baseline's start), "size", "font", "bold", "italic", "underline", "color"}] - what the renderer paints).  A merged cell is one cell over its whole rectangle: no rule inside it, one
    fill, its text aligned and centred across it ("r", "c": its top-left cell); the cells it hides draw nothing."""
    L = table_layout(t, mt)
    xs, ys, rows, owner = L["xs"], L["ys"], t["rows"], L["owner"]
    nr, nc = len(rows), len(rows[0])
    left, right, top, bottom = xs[0], xs[-1], ys[0], ys[-1]
    segs = [[(left, top), (right, top), (right, bottom), (left, bottom), (left, top)]]
    heavy = []
    for i in range(1, nr):                                         # a rule stops where it would run through a merged cell
        for a, b in _runs([not (owner.get((i - 1, j)) and owner[(i - 1, j)][2] >= i) for j in range(nc)]):
            sg = [(xs[a], ys[i]), (xs[b + 1], ys[i])]
            (heavy if (t.get("header") and i == 1) else segs).append(sg)
    for j in range(1, nc):
        for a, b in _runs([not (owner.get((i, j - 1)) and owner[(i, j - 1)][3] >= j) for i in range(nr)]):
            segs.append([(xs[j], ys[a]), (xs[j], ys[b + 1])])
    lines, boxes, cells, fills = [], [], [], []
    for i, r in enumerate(rows):
        for j, txt in enumerate(r):
            mg = owner.get((i, j))
            if mg is not None and mg[:2] != (i, j):
                continue                                           # (a cell a merge hides)
            r1, c1 = (mg[2], mg[3]) if mg is not None else (i, j)
            st, cm = L["styles"][i][j], L["cm"][i][j]
            cx0, cx1 = xs[j], xs[c1 + 1]
            if st["fill"]:
                fills.append((cx0, ys[r1 + 1], cx1, ys[i], st["fill"]))
            if txt == "":
                continue
            w = cm.width(txt)
            a = st["align"]
            base = (ys[i] + ys[r1 + 1]) / 2.0 - cm.cap / 2.0
            x = cx0 + 0.6 * cm.em if a == "left" else cx1 - 0.6 * cm.em - w if a == "right" else (cx0 + cx1) / 2.0 - w / 2.0
            lines.append((txt, (x, base)))
            boxes.append((x, base, x + w, base + cm.cap))
            cells.append({"r": i, "c": j, "text": txt, "pos": (x, base), "size": st["size"], "font": st["font"], "bold": st["bold"], "italic": st["italic"], "underline": st["underline"],
                          "color": st["color"], "w": w})
    return _empty("table", segs=segs, heavy=heavy, lines=lines, size=L["m"].size, box=(left, bottom, right, top), boxes=boxes, fills=fills, cells=cells)


def cell_at(t, p, mt=default_metrics):
    """(row, column) of the cell under the sheet point p; None when p is outside the table."""
    L = table_layout(t, mt)
    xs, ys = L["xs"], L["ys"]
    if not (xs[0] <= p[0] <= xs[-1] and ys[-1] <= p[1] <= ys[0]):
        return None
    c = max(j for j in range(len(xs) - 1) if p[0] >= xs[j] - 1e-12)
    r = max(i for i in range(len(ys) - 1) if p[1] <= ys[i] + 1e-12)
    return r, c


# ---------------------------------------------------------------------------------------------------------------------------- linear note patterns
def pattern_offsets(pat):
    """Where the copies of a note are, relative to the note itself: [(dx, dy)], the note's own (0, 0) first, then along direction 1, then the next row."""
    a1, a2 = math.radians(pat["a1"]), math.radians(pat["a2"])
    u1, u2 = (math.cos(a1), math.sin(a1)), (math.cos(a2), math.sin(a2))
    return [(i * pat["s1"] * u1[0] + j * pat["s2"] * u2[0], i * pat["s1"] * u1[1] + j * pat["s2"] * u2[1]) for j in range(pat["c2"]) for i in range(pat["c1"])]


def default_pattern(box):
    """A first pattern for a note whose text fills `box`: three copies in a row, each a little way from the next."""
    return {"a1": 0.0, "s1": round(box[2] - box[0] + 5.0, 1), "c1": 3, "a2": 90.0, "s2": round(box[3] - box[1] + 3.0, 1), "c2": 1}


def clean_pattern(pat):
    """The pattern with every number in range: ValueError (in plain words) when it cannot be made one."""
    try:
        out = {"a1": float(pat["a1"]) % 360.0, "s1": float(pat["s1"]), "c1": int(pat["c1"]), "a2": float(pat["a2"]) % 360.0, "s2": float(pat["s2"]), "c2": int(pat["c2"])}
    except (KeyError, TypeError, ValueError):
        raise ValueError("A pattern needs a direction, a spacing and a number of notes for each direction.")
    if any(v != v or abs(v) == float("inf") for v in out.values()):
        raise ValueError("A pattern needs a direction, a spacing and a number of notes for each direction.")
    if out["c1"] < 1 or out["c2"] < 1:
        raise ValueError("A pattern has at least one note in each direction (the note itself).")
    if out["c1"] * out["c2"] > MAX_COPIES:
        raise ValueError(f"A pattern is at most {MAX_COPIES} notes.")
    for k in (("s1", "c1"), ("s2", "c2")):
        if out[k[1]] > 1 and abs(out[k[0]]) < MIN_SPACING:
            raise ValueError(f"The spacing must be at least {MIN_SPACING} mm.")
    return out


# ---------------------------------------------------------------------------------------------------------------------------- shapes
def _empty(kind, **kw):
    out = {"kind": kind, "segs": [], "heavy": [], "heads": [], "dots": [], "lines": [], "size": 0.0, "box": None, "boxes": [], "circle": None, "arc": None, "fills": [], "cells": []}
    out.update(kw)
    return out


def note_shape(n, tip, mt=default_metrics):
    """The text of a note (the first line's capitals begin at the top-left corner) and its leader to `tip` (a sheet point, or None)."""
    m = mt(clean_size(n.get("size", NOTE_SIZE)))
    lines = str(n.get("text", "")).split("\n")
    x, y = n["pos"]
    w = max(m.width(t) for t in lines)
    h = m.cap + (len(lines) - 1) * m.pitch
    box = (x, y - h, x + w, y)
    out = _empty("note", size=m.size, box=box, boxes=[box], lines=[(t, (x, y - m.cap - i * m.pitch)) for i, t in enumerate(lines)])
    ld = n.get("leader")
    if tip is not None and ld:
        _leader(out, box, tip, ld)
    pat = n.get("pattern")
    if pat:
        try:
            offs = pattern_offsets(clean_pattern(pat))[1:]
        except ValueError:
            offs = []
        base = {k: list(v) if isinstance(v, list) else v for k, v in out.items()}      # the note as it is alone: every copy is made from this
        for dx, dy in offs:
            out["boxes"].append((box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy))
            out["lines"] += [(t, (q[0] + dx, q[1] + dy)) for t, q in base["lines"]]
            out["segs"] += [[(q[0] + dx, q[1] + dy) for q in sg] for sg in base["segs"]]
            out["heads"] += [((tp[0] + dx, tp[1] + dy), d, sz) for tp, d, sz in base["heads"]]
        if offs:
            out["box"] = (min(b[0] for b in out["boxes"]), min(b[1] for b in out["boxes"]), max(b[2] for b in out["boxes"]), max(b[3] for b in out["boxes"]))
    return out


def _leader(out, box, tip, ld):
    """The leader of a note into `out`: the lines and the arrow."""
    cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    left, right = (box[0] - LEAD_GAP, cy), (box[2] + LEAD_GAP, cy)
    bent = ld.get("kind") == "bent"
    cands = [left, right] if bent else [left, right, (cx, box[3] + LEAD_GAP), (cx, box[1] - LEAD_GAP)]
    a = min(cands, key=lambda c: _hyp(c, tip))
    pts = [tuple(tip), a]
    if bent:
        side = -1.0 if a is left else 1.0                       # the level part goes on away from the text, towards the tip
        land = min(LAND, abs(a[0] - tip[0]) / 2.0) if (tip[0] - a[0]) * side > 0 else 0.0      # a tip on the wrong side of the text gets no level part
        if land > 1e-6:
            pts = [tuple(tip), (a[0] + side * land, cy), a]
    out["segs"].append(pts)
    L = _hyp(pts[0], pts[1])
    if L > 1e-6:
        out["heads"].append((pts[0], _unit(pts[0], pts[1]), min(A.ARROW, 0.45 * L)))


def balloon_shape(b, tip, mt=default_metrics):
    m = mt(BALLOON_SIZE)
    text = str(b.get("text", ""))
    w = m.width(text)
    r = max(BALLOON_R, w / 2.0 + BALLOON_PAD)
    c = (float(b["pos"][0]), float(b["pos"][1]))
    out = _empty("balloon", size=m.size, box=(c[0] - r, c[1] - r, c[0] + r, c[1] + r), circle=(c, r), lines=[(text, (c[0] - w / 2.0, c[1] - m.cap / 2.0))])
    if tip is not None:
        L = _hyp(c, tip)
        if L > r + 0.3:
            u = ((tip[0] - c[0]) / L, (tip[1] - c[1]) / L)
            out["segs"].append([(c[0] + u[0] * r, c[1] + u[1] * r), tuple(tip)])
            if b.get("snap", True):
                out["heads"].append((tuple(tip), (-u[0], -u[1]), min(A.ARROW, 0.5 * (L - r))))
            else:
                out["dots"].append((tuple(tip), DOT_R))
    return out


def _arc_pts(c, r, a0, a1, step_deg=3.75):
    n = max(2, int(math.ceil(math.degrees(abs(a1 - a0)) / step_deg)))
    return [(c[0] + r * math.cos(a0 + (a1 - a0) * k / n), c[1] + r * math.sin(a0 + (a1 - a0) * k / n)) for k in range(n + 1)]


def item_shape(it):
    t = it["type"]
    if t == "line":
        return _empty("line", segs=[[tuple(it["p"][0]), tuple(it["p"][1])]])
    if t == "rect":
        (x0, y0), (x1, y1) = it["p"]
        return _empty("rect", segs=[[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]], box=(x0, y0, x1, y1))
    if t == "circle":
        c, r = tuple(it["c"]), float(it["r"])
        return _empty("circle", segs=[_arc_pts(c, r, 0.0, TAU)], circle=(c, r), box=(c[0] - r, c[1] - r, c[0] + r, c[1] + r))
    if t == "arc":
        c, r = tuple(it["c"]), float(it["r"])
        return _empty("arc", segs=[_arc_pts(c, r, it["a0"], it["a1"])], arc=(c, r, it["a0"], it["a1"]))
    raise ValueError(f"unknown item {t}")


def distance(shp, p):
    """How far p is from what the shape draws (sheet mm): the lines, the outline of a circle, and 0 on the text of a note or inside a balloon."""
    kind = shp["kind"]
    if kind == "circle":                                           # exactly: the polygon the shape also carries is only an estimate of it
        c, r = shp["circle"]
        return abs(_hyp(c, p) - r)
    best = 1e9
    for sg in shp["segs"]:
        for i in range(len(sg) - 1):
            best = min(best, A._seg_dist(p, sg[i], sg[i + 1]))
    if kind == "table":
        for sg in shp["heavy"]:
            best = min(best, A._seg_dist(p, sg[0], sg[1]))
    if kind == "table" and shp["box"] is not None:                 # anywhere in a table is the table (its cells are clicked, not only its rules and its text)
        x0, y0, x1, y1 = shp["box"]
        best = min(best, math.hypot(max(x0 - p[0], 0.0, p[0] - x1), max(y0 - p[1], 0.0, p[1] - y1)))
    elif kind == "note":
        for x0, y0, x1, y1 in shp["boxes"]:
            best = min(best, math.hypot(max(x0 - p[0], 0.0, p[0] - x1), max(y0 - p[1], 0.0, p[1] - y1)))
    elif kind == "balloon":
        c, r = shp["circle"]
        best = min(best, max(0.0, _hyp(c, p) - r))
    return best


# ---------------------------------------------------------------------------------------------------------------------------- moving and dragging
def translate(it, dx, dy):
    """Moves a note, a balloon (the circle, not the tip) or a drawing item."""
    t = it["type"]
    if t in ("note", "balloon", "table"):
        it["pos"] = [it["pos"][0] + dx, it["pos"][1] + dy]
    elif t in ("line", "rect"):
        it["p"] = [[q[0] + dx, q[1] + dy] for q in it["p"]]
    else:
        it["c"] = [it["c"][0] + dx, it["c"][1] + dy]


def handles(it):
    """The points of a drawing item that can be dragged: [(name, (x, y))].  The first one moves the whole item when it has a centre."""
    t = it["type"]
    if t == "line":
        return [("a", tuple(it["p"][0])), ("b", tuple(it["p"][1]))]
    if t == "rect":
        (x0, y0), (x1, y1) = it["p"]
        return [("c0", (x0, y0)), ("c1", (x1, y0)), ("c2", (x1, y1)), ("c3", (x0, y1))]
    if t == "circle":
        c, r = it["c"], it["r"]
        return [("c", tuple(c)), ("r", (c[0] + r, c[1]))]
    if t == "arc":
        c, r = it["c"], it["r"]
        return [("c", tuple(c)), ("s", (c[0] + r * math.cos(it["a0"]), c[1] + r * math.sin(it["a0"]))), ("e", (c[0] + r * math.cos(it["a1"]), c[1] + r * math.sin(it["a1"])))]
    return []


def drag_handle(it, name, p):
    """Drags a handle of a drawing item to p; False when that would leave nothing to draw (the item is left as it was)."""
    t = it["type"]
    if t == "line":
        i = 0 if name == "a" else 1
        q = [list(it["p"][0]), list(it["p"][1])]
        q[i] = [float(p[0]), float(p[1])]
        if _hyp(q[0], q[1]) <= 1e-6:
            return False
        it["p"] = q
        return True
    if t == "rect":
        (x0, y0), (x1, y1) = it["p"]
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        i = int(name[1])
        new = new_item("rect", a=corners[(i + 2) % 4], b=p)
        if new is None:
            return False
        it["p"] = new["p"]
        return True
    if t == "circle":
        if name == "c":
            it["c"] = [float(p[0]), float(p[1])]
            return True
        r = _hyp(it["c"], p)
        if r <= MIN_R:
            return False
        it["r"] = float(r)
        return True
    if t == "arc":
        c = it["c"]
        if name == "c":
            it["c"] = [float(p[0]), float(p[1])]
            return True
        if _hyp(c, p) <= MIN_R:
            return False
        ang = math.atan2(p[1] - c[1], p[0] - c[0])
        if name == "s":
            end = it["a1"]
            a0 = ang
            sweep = (end - a0) % TAU
            it["r"], it["a0"], it["a1"] = float(_hyp(c, p)), float(a0), float(a0 + (sweep if sweep > 1e-3 else TAU))
        else:
            sweep = (ang - it["a0"]) % TAU
            if sweep < 1e-3:
                return False
            it["a1"] = float(it["a0"] + sweep)
        return True
    return False


def snap_on(ref, q):
    """Where a click at q (a view's frame) lands on the picked thing: the point, the nearest point of the line, the nearest point of the circle or arc."""
    k = ref["k"]
    if k == "pt":
        return tuple(ref["p"])
    if k == "line":
        a, b = ref["a"], ref["b"]
        ab = (b[0] - a[0], b[1] - a[1])
        n2 = ab[0] * ab[0] + ab[1] * ab[1]
        t = 0.0 if n2 < 1e-18 else min(1.0, max(0.0, ((q[0] - a[0]) * ab[0] + (q[1] - a[1]) * ab[1]) / n2))
        return (a[0] + ab[0] * t, a[1] + ab[1] * t)
    c, r = ref["c"], ref["r"]
    d = _hyp(c, q)
    if d < 1e-12:
        return (c[0] + r, c[1])
    ang = math.atan2(q[1] - c[1], q[0] - c[0])
    if k == "arc":
        a0, a1 = ref["a0"], ref["a1"]
        if (ang - a0) % TAU > (a1 - a0):                               # outside the arc: the nearer end
            e0, e1 = (c[0] + r * math.cos(a0), c[1] + r * math.sin(a0)), (c[0] + r * math.cos(a1), c[1] + r * math.sin(a1))
            return e0 if _hyp(e0, q) <= _hyp(e1, q) else e1
    return (c[0] + r * math.cos(ang), c[1] + r * math.sin(ang))


# ---------------------------------------------------------------------------------------------------------------------------- numbering and words
def next_balloon_text(balloons):
    """The number the next balloon gets: one over the biggest number that is on a balloon (1 for the first)."""
    top = 0
    for b in balloons:
        try:
            top = max(top, int(str(b.get("text", "")).strip()))
        except ValueError:
            continue
    return str(top + 1)


def bump_text(text):
    """'3' -> '4'; anything that is not a whole number stays."""
    try:
        return str(int(str(text).strip()) + 1)
    except ValueError:
        return str(text)


def label(it):
    """How an item reads in the Outline: the first line of a note, the number of a balloon, the kind of a drawing item."""
    t = it.get("type")
    if t == "note":
        first = str(it.get("text", "")).strip().split("\n")[0] if str(it.get("text", "")).strip() else "(empty)"
        return first if len(first) <= 28 else first[:27] + "…"
    if t == "balloon":
        return "Balloon  " + str(it.get("text", ""))
    if t == "table":
        return f"Table  {len(it['rows'])} \u00d7 {len(it['rows'][0])}"
    return {"line": "Line", "rect": "Rectangle", "circle": "Circle", "arc": "Arc"}.get(t, "Item")


def pattern_text(pat):
    """A note pattern in words: '3 notes along 0°, 25 mm apart', '3 × 2 notes: 25 mm along 0°, 8 mm along 90°'."""
    n = A.number_text
    c1, c2 = int(pat["c1"]), int(pat["c2"])
    d1 = f"{n(abs(pat['s1']), 2)} mm along {n(pat['a1'] % 360.0 if pat['s1'] >= 0 else (pat['a1'] + 180.0) % 360.0, 1)}°"
    d2 = f"{n(abs(pat['s2']), 2)} mm along {n(pat['a2'] % 360.0 if pat['s2'] >= 0 else (pat['a2'] + 180.0) % 360.0, 1)}°"
    if c1 == 1 and c2 == 1:
        return "1 note (no copies)"
    if c2 == 1:
        return f"{c1} notes, {d1}"
    if c1 == 1:
        return f"{c2} notes, {d2}"
    return f"{c1} × {c2} notes: {d1}; {d2}"


def describe(it):
    """What a drawing item measures, in mm: 'length 40', 'width 30, height 20', 'diameter 12', 'radius 8, sweep 90°'."""
    t = it["type"]
    n = A.number_text
    if t == "line":
        return "length " + n(_hyp(*it["p"]), 2)
    if t == "rect":
        (x0, y0), (x1, y1) = it["p"]
        return f"width {n(x1 - x0, 2)}, height {n(y1 - y0, 2)}"
    if t == "circle":
        return "diameter " + n(2.0 * it["r"], 2)
    if t == "arc":
        return f"radius {n(it['r'], 2)}, sweep {n(math.degrees(it['a1'] - it['a0']), 1)}°"
    if t == "table":
        return f"{len(it['rows'])} rows, {len(it['rows'][0])} columns"
    return ""
