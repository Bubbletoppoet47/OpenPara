"""sh_partlink.py - the TABLE SECTION of a Part or of an Assembly in a sheet: what a Part (or an Assembly) pulls its configuration table from.  No window in it (the grid, the ribbon and the
Workbench call it).  A section of an assembly has the title "Assembly table" and the defined name  AssemblyTable_<name>; its columns are c: (which configuration of a part a component uses),
x: (a component suppressed) and m: (a mate suppressed); everything else is the same.

A section is a block of cells under one defined name  PartTable_<name>  (so a Part pulls it BY NAME: moving or resizing the block never breaks the link):

    Part table | Configurations                              title row: the words "Part table" and the name of the section
    Item       | Configuration | Span      | Depth    | Bolted        what each column is called
    Key        |               | g:Span    | g:Depth  | s:f3          which item of the part it drives (g: global, d: dimension, f: feature number, s: suppressed)
    Type       |               | number    | number   | yes/no        number | whole number | yes/no | choice | text
    Unit       |               | mm        | mm       |               mm | deg | (nothing)
    Min / Max  |               | 1000/9000 |          |               the smallest and the largest value allowed
    Choices    |               |           |          |               a | b | c   (for the type "choice")
    Default    |               | 4000      | 200      | FALSE         what the part had when the table was made (information)
    Hint       |               | Clear span| ...      | ...           one line for the person typing
    <id>       | Default       | 4000      | 200      | FALSE         one row for every configuration: its stable id (cfg_ids.py; blank in a new row), its name, its values
    <id>       | Large         | 6000      | 220      | FALSE

    write_section(wb, section)     put a section (cfg_link.make_section) in a workbook: new, over the old one, or (merge=True) only what is missing, leaving what is typed there
    read_section(wb, name)         the section as the sheet holds it now (cfg_link.apply takes it); None when there is none
    find_sections(wb)              {defined name: Block}
    set_ids(wb, name, {config: id})  write the ids a part made for the new rows into the Id column
    section_at(wb, sheet, r, c)    the Block of the table that holds a cell, or None
    delete_section(wb, name)       the table leaves the sheet (one undo step)
    problems(wb, names)            [(sheet, row, column, why)] of every value that its column's declaration refuses
    guide_words(guide)             (label, what it takes, problem) in words, for the strip under the ribbon
    guide_at(wb, sheet, r, c)      what a person typing in this cell needs to be told: label, unit, range, choices, hint, and what is wrong with the value now (None outside a table)

Values only: a cell that holds a formula gives its VALUE to the part; the formula stays in the sheet.
"""
import re

import cfg_link
import sh_book as B
import sh_engine as E

PREFIX = "PartTable_"
TITLE = "Part table"
ASM_PREFIX = "AssemblyTable_"
ASM_TITLE = "Assembly table"
PREFIXES = (PREFIX, ASM_PREFIX)
TITLES = {"part": TITLE, "assembly": ASM_TITLE}
ROWS = ("Item", "Key", "Type", "Unit", "Min", "Max", "Choices", "Default", "Hint")
TYPE_WORDS = {"number": "number", "whole": "whole number", "yesno": "yes/no", "choice": "choice", "text": "text"}
WORD_TYPES = {"number": "number", "numeric": "number", "whole number": "whole", "whole": "whole", "integer": "whole", "count": "whole", "yes/no": "yesno", "yesno": "yesno",
              "boolean": "yesno", "bool": "yesno", "choice": "choice", "list": "choice", "text": "text"}
HEAD_FILL = "#cfe3fb"
GREY = "#6b7280"
BANDS = {"c": "Part picks", "x": "Suppress component", "m": "Suppress mate"}         # the title row of an assembly's table says which columns are which (CFG-18)
BAND_FILL = {"c": "#d9e7fb", "x": "#fde7c6", "m": "#fde7c6"}


class PlaceError(Exception):
    """A section that cannot be put where it is asked for (something else is in the way)."""


class Block:
    def __init__(self, defined, sheet, r1, c1, r2, c2):
        self.defined, self.sheet, self.r1, self.c1, self.r2, self.c2 = defined, sheet, r1, c1, r2, c2

    def rect(self):
        return self.r1, self.c1, self.r2, self.c2

    def has(self, sheet, r, c):
        return sheet == self.sheet and self.r1 <= r <= self.r2 and self.c1 <= c <= self.c2

    def __repr__(self):
        return f"Block({self.defined}, {self.sheet}!{E.addr(self.r1, self.c1)}:{E.addr(self.r2, self.c2)})"


def defined_name(section_name, target="part"):
    s = re.sub(r"[^A-Za-z0-9_]+", "_", str(section_name or "")).strip("_") or "Configurations"
    return (ASM_PREFIX if target == "assembly" else PREFIX) + s


def target_of(defined):
    """"assembly" for the defined name of an assembly's table, else "part"."""
    return "assembly" if str(defined).casefold().startswith(ASM_PREFIX.casefold()) else "part"


# ---------------------------------------------------------------------------------------------------------------------------- finding sections
def _names(wb):
    """[(defined name, refers_to, sheet scope or None)] of every name that starts with PREFIX or ASM_PREFIX."""
    out = []
    pre = tuple(x.casefold() for x in PREFIXES)
    for k, v in wb.names.items():
        if k.casefold().startswith(pre):
            out.append((k, v, None))
    for s in wb.sheets:
        for k, v in s.names.items():
            if k.casefold().startswith(pre):
                out.append((k, v, s.name))
    return out


def find_sections(wb):
    """{defined name: Block} of the table sections of a workbook."""
    out = {}
    for k, v, scope in _names(wb):
        p = wb.parse_range(str(v).lstrip("="), scope)
        if p is None:
            continue
        sh, r1, c1, r2, c2 = p
        b = Block(k, sh, r1, c1, r2, c2)
        _grow(wb, b)
        out[k] = b
    return out


def _grow(wb, b):
    """The table grows as a row is typed right under it (like an Excel table): the rows below the named range that are not empty belong to it."""
    mr, _mc = wb.extent(b.sheet)
    while b.r2 < mr and any(wb.cell(b.sheet, b.r2 + 1, c) is not None and wb.cell(b.sheet, b.r2 + 1, c).raw is not None for c in range(b.c1, b.c2 + 1)):
        b.r2 += 1


def _find(wb, name, target=None):
    """The block called `name` (see read_section); target "part" / "assembly" looks only at the tables of that kind (a part table and an assembly table may have the same name)."""
    blocks = find_sections(wb)
    if target is not None:
        blocks = {k: b for k, b in blocks.items() if target_of(k) == target}
    if name in blocks:
        return blocks[name]
    for k, b in blocks.items():
        if k.casefold() in (str(name).casefold(), defined_name(name).casefold(), defined_name(name, "assembly").casefold()):
            return b
    for b in blocks.values():                                           # by the name in the title cell
        if _text(wb, b.sheet, b.r1, b.c1 + 1).casefold() == str(name).strip().casefold():
            return b
    return None


# ---------------------------------------------------------------------------------------------------------------------------- reading
def _text(wb, sheet, r, c):
    v = wb.value(sheet, r, c)
    if v is None or isinstance(v, E.Err):
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    return str(v).strip()


def _num(wb, sheet, r, c):
    v = wb.value(sheet, r, c)
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except ValueError:
        return None


def _typed(wb, sheet, r, c):
    """What a cell gives the part: None (blank), a bool, a float, a text, or {"err": "#REF!"}."""
    v = wb.value(sheet, r, c)
    if v is None:
        return None
    if isinstance(v, E.Err):
        return {"err": str(v)}
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v)
    return t if t.strip() else None


def _layout(wb, b):
    """-> (head {lower label: row}, first data row) of a block, or None when the title row is not there."""
    if _text(wb, b.sheet, b.r1, b.c1).casefold() not in (TITLE.casefold(), ASM_TITLE.casefold()):
        return None
    labels = {x.casefold() for x in ROWS}
    head, r = {}, b.r1 + 1
    while r <= b.r2 and _text(wb, b.sheet, r, b.c1).casefold() in labels:
        head[_text(wb, b.sheet, r, b.c1).casefold()] = r
        r += 1
    if "key" not in head:
        return None
    return head, r


def _columns(wb, b, head):
    """[(column, key)] of the value columns, and the notes about the ones that cannot be used."""
    cols, notes = [], []
    for c in range(b.c1 + 2, b.c2 + 1):
        key = _text(wb, b.sheet, head["key"], c)
        if not key:
            lab = _text(wb, b.sheet, head.get("item", head["key"]), c)
            if lab:
                notes.append(f"column '{lab}' has no Key, so it drives nothing")
            continue
        cols.append((c, key))
    return cols, notes


def read_section(wb, name):
    """The section called `name` (the defined name, the name in the title, or the name without the prefix) as the sheet holds it now; None when there is no such section."""
    b = _find(wb, name)
    if b is None:
        return None
    lay = _layout(wb, b)
    if lay is None:
        return None
    head, first = lay
    cols, notes = _columns(wb, b, head)
    out_cols = []
    for c, key in cols:
        word = _text(wb, b.sheet, head["type"], c).casefold() if "type" in head else ""
        choices = [x.strip() for x in _text(wb, b.sheet, head["choices"], c).split("|") if x.strip()] if "choices" in head else None
        out_cols.append({"key": key, "label": _text(wb, b.sheet, head["item"], c) if "item" in head else key, "kind": WORD_TYPES.get(word, ""),
                         "unit": _text(wb, b.sheet, head["unit"], c) if "unit" in head else "",
                         "lo": _num(wb, b.sheet, head["min"], c) if "min" in head else None, "hi": _num(wb, b.sheet, head["max"], c) if "max" in head else None,
                         "choices": choices or None, "default": _typed(wb, b.sheet, head["default"], c) if "default" in head else None,
                         "hint": _text(wb, b.sheet, head["hint"], c) if "hint" in head else ""})
    rows = []
    for r in range(first, b.r2 + 1):
        rid, nm = _text(wb, b.sheet, r, b.c1), _text(wb, b.sheet, r, b.c1 + 1)
        vals = {key: _typed(wb, b.sheet, r, c) for c, key in cols}
        if not rid and not nm and all(v is None for v in vals.values()):
            continue
        rows.append({"id": rid or None, "name": nm, "values": {k: v for k, v in vals.items() if v is not None}})
    target = "assembly" if _text(wb, b.sheet, b.r1, b.c1).casefold() == ASM_TITLE.casefold() else "part"
    title = _text(wb, b.sheet, b.r1, b.c1 + 1) or b.defined.split("_", 1)[-1]
    sec = {"format": cfg_link.FORMAT, "version": cfg_link.VERSION, "name": title, "cols": out_cols, "rows": rows, "notes": notes}
    if target == "assembly":
        sec["target"] = "assembly"
    return sec


# ---------------------------------------------------------------------------------------------------------------------------- writing
def _raw(v):
    """What goes in a cell for a value of the part."""
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.strip())
        except ValueError:
            return "'" + v if v.startswith("=") else v
    return str(v)


def _grid(section):
    """{(row offset, column offset): raw}, the number of rows and of columns of the block."""
    cols, rows = section.get("cols") or [], section.get("rows") or []
    g = {(0, 0): TITLES.get(section.get("target") or "part", TITLE), (0, 1): section.get("name") or cfg_link.DEFAULT_NAME}
    for i, label in enumerate(ROWS):
        g[(1 + i, 0)] = label
    g[(1, 1)] = "Configuration"
    for j, col in enumerate(cols):
        c = 2 + j
        g[(1, c)] = col.get("label") or col["key"]
        g[(2, c)] = col["key"]
        g[(3, c)] = TYPE_WORDS.get(col.get("kind"), "number")
        for off, val in ((4, col.get("unit") or None), (5, col.get("lo")), (6, col.get("hi")), (7, " | ".join(col["choices"]) if col.get("choices") else None),
                         (8, _raw(col.get("default"))), (9, col.get("hint") or None)):
            if val is not None:
                g[(off, c)] = float(val) if off in (5, 6) else val
    first = 1 + len(ROWS)
    for i, row in enumerate(rows):
        r = first + i
        if row.get("id"):
            g[(r, 0)] = row["id"]
        g[(r, 1)] = row.get("name") or ""
        for j, col in enumerate(cols):
            v = _raw((row.get("values") or {}).get(col["key"]))
            if v is not None:
                g[(r, 2 + j)] = v
    return g, first + len(rows), 2 + len(cols)


def _a1(sheet, r1, c1, r2, c2):
    return f"='{sheet}'!{E.addr(r1, c1, True, True)}:{E.addr(r2, c2, True, True)}"


def _free_spot(wb, sheet):
    mr, mc = wb.extent(sheet)
    return (1, 1) if mr == 0 else (mr + 2, 1)


def write_section(wb, section, sheet=None, at=None, merge=False, label="Insert part table"):
    """Put the section in the workbook.  A new one goes at `at` (row, column) on `sheet` (default: below what is on the active sheet).  When the workbook already has a section of that
    name it is written over where it is, or with merge=True only what is missing is added (a column or a configuration the table does not have yet, a blank cell): what is typed in a
    cell stays.  All of it is one undo step.  -> Block."""
    cfg_link._check(section)
    dn = defined_name(section.get("name"), section.get("target") or "part")
    old = find_sections(wb).get(dn)
    wb.begin_group(label)
    try:
        if old is not None and merge:
            b = _merge(wb, old, section)
            if section.get("target") == "assembly":
                _bands(wb, b)
            return b
        if old is not None:
            sheet, (r0, c0) = old.sheet, (old.r1, old.c1)
            wb.clear(sheet, old.rect(), styles=True)
        else:
            sheet = sheet or wb.sheets[wb.active].name
            r0, c0 = at or _free_spot(wb, sheet)
        g, nr, nc = _grid(section)
        if old is None:
            _need_room(wb, sheet, r0, c0, r0 + nr - 1, c0 + nc - 1)
        for (dr, dc), raw in g.items():
            wb.set_raw(sheet, r0 + dr, c0 + dc, raw)
        b = Block(dn, sheet, r0, c0, r0 + nr - 1, c0 + nc - 1)
        _style(wb, b, len(section.get("rows") or []))
        wb.set_name(dn, _a1(sheet, *b.rect()))
        if section.get("target") == "assembly":
            _bands(wb, b)
        return b
    finally:
        wb.end_group()


def _bands(wb, b):
    """An assembly's table names its column groups in the title row, right of the table's name: where a run of part picks (c:), of components suppressed (x:) or of mates suppressed (m:)
    starts, its words (and the colour of the group over all its columns).  Text of a person's own in that row is left alone."""
    lay = _layout(wb, b)
    if lay is None:
        return
    head, _first = lay
    words, prev = set(BANDS.values()), None
    for c, key in _columns(wb, b, head)[0]:
        g = key.partition(":")[0]
        cur = _text(wb, b.sheet, b.r1, c)
        want = BANDS.get(g, "") if g != prev else ""
        if want and cur != want and (not cur or cur in words):
            wb.set_raw(b.sheet, b.r1, c, want)
        elif not want and cur in words:
            wb.clear(b.sheet, (b.r1, c, b.r1, c))
        if g in BAND_FILL:
            wb.set_style(b.sheet, (b.r1, c, b.r1, c), bold=True, bg=BAND_FILL[g])
        prev = g


def _need_room(wb, sheet, r1, c1, r2, c2):
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            cell = wb.cell(sheet, r, c)
            if cell is not None and cell.raw is not None:
                raise PlaceError(f"there is already something at {E.addr(r, c)} of '{sheet}': choose another place for the table")


def _style(wb, b, nrows):
    wb.set_style(b.sheet, (b.r1, b.c1, b.r1, b.c2), bold=True)
    item = b.r1 + 1
    wb.set_style(b.sheet, (item, b.c1, item, b.c2), bold=True, bg=HEAD_FILL)
    wb.set_style(b.sheet, (item + 1, b.c1, item + len(ROWS) - 1, b.c2), italic=True, fg=GREY)
    if nrows:
        first = b.r1 + 1 + len(ROWS)
        wb.set_style(b.sheet, (first, b.c1, first + nrows - 1, b.c1), fg=GREY)


def _merge(wb, old, section):
    """Add what the sheet lacks, leave what is typed."""
    cur = read_section(wb, old.defined)
    lay = _layout(wb, old)
    if cur is None or lay is None:
        raise PlaceError("the table in the sheet cannot be read (its title or its Key row is gone), so nothing was merged")
    head, first = lay
    units = {}                                                         # a column the table has keeps its own unit: what is added to it is written in that unit (a blank Unit is the part's own, mm)
    for col in cur.get("cols") or []:
        w = cfg_link._unit_word(col.get("unit"))
        if w in cfg_link.LENGTH_UNITS or not w:
            units[col["key"]] = w or "mm"
    section = cfg_link.to_unit(section, None, per_key=units)
    sheet, r1, c1, r2, c2 = old.sheet, old.r1, old.c1, old.r2, old.c2
    have_cols = {key: c for c, key in _columns(wb, old, head)[0]}
    have_rows = {}
    for r in range(first, r2 + 1):
        nm = _text(wb, sheet, r, c1 + 1)
        if nm:
            have_rows[nm] = r
    have_ids = {_text(wb, sheet, r, c1): r for r in range(first, r2 + 1) if _text(wb, sheet, r, c1)}
    new_cols = [c for c in section.get("cols") or [] if c["key"] not in have_cols]
    new_rows = [row for row in section.get("rows") or [] if row.get("name") not in have_rows and not (row.get("id") and row["id"] in have_ids)]
    g, _nr, _nc = _grid(dict(section, cols=new_cols, rows=[]))
    if new_cols:                                                       # their declaration rows go to the right of the block
        _need_room(wb, sheet, r1 + 1, c2 + 1, r2, c2 + len(new_cols))
        for (dr, dc), raw in g.items():
            if dr >= 1 and dc >= 2:
                wb.set_raw(sheet, r1 + dr, c2 + 1 + (dc - 2), raw)
        for j, col in enumerate(new_cols):
            have_cols[col["key"]] = c2 + 1 + j
        c2 += len(new_cols)
        wb.set_style(sheet, (r1 + 1, c2 - len(new_cols) + 1, r1 + 1, c2), bold=True, bg=HEAD_FILL)
        wb.set_style(sheet, (r1 + 2, c2 - len(new_cols) + 1, r1 + len(ROWS), c2), italic=True, fg=GREY)
    if new_rows:
        _need_room(wb, sheet, r2 + 1, c1, r2 + len(new_rows), c2)
        for i, row in enumerate(new_rows):
            r = r2 + 1 + i
            if row.get("id"):
                wb.set_raw(sheet, r, c1, row["id"])
            wb.set_raw(sheet, r, c1 + 1, row.get("name") or "")
            have_rows[row.get("name")] = r
        wb.set_style(sheet, (r2 + 1, c1, r2 + len(new_rows), c1), fg=GREY)
        r2 += len(new_rows)
    for row in section.get("rows") or []:                              # the values: only into cells that are blank
        r = have_rows.get(row.get("name"))
        if r is None:
            continue
        for key, v in (row.get("values") or {}).items():
            c = have_cols.get(key)
            raw = _raw(v)
            if c is None or raw is None:
                continue
            cell = wb.cell(sheet, r, c)
            if cell is None or cell.raw is None:
                wb.set_raw(sheet, r, c, raw)
    for col in section.get("cols") or []:                              # blank declaration cells are filled in; what is typed stays
        c = have_cols.get(col["key"])
        if c is None:
            continue
        for off, val in ((4, col.get("unit") or None), (5, col.get("lo")), (6, col.get("hi")), (7, " | ".join(col["choices"]) if col.get("choices") else None),
                         (9, col.get("hint") or None)):
            row = head.get(ROWS[off - 1].casefold())
            if val is None or row is None:
                continue
            cell = wb.cell(sheet, row, c)
            if cell is None or cell.raw is None:
                wb.set_raw(sheet, row, c, float(val) if off in (5, 6) else val)
    b = Block(old.defined, sheet, r1, c1, r2, c2)
    wb.set_name(old.defined, _a1(sheet, *b.rect()))
    return b


def convert_units(wb, name, unit, label="Convert part table to the current units"):
    """The length columns of the table (the ones whose Unit is mm, in, ft ...) are rewritten in `unit`: the Unit cell, the Min, Max and Default and every configuration's number or equation
    (1524 mm -> 60 in).  A column that has a formula of the sheet in it is left as it is, and so is a column whose Unit is blank or is not a length.  One undo step.
    -> (the labels of the columns converted, [(label, why) of the columns left]), or None when the sheet has no such table."""
    b = _find(wb, name)
    lay = _layout(wb, b) if b is not None else None
    if lay is None:
        return None
    head, first = lay
    cols, _notes = _columns(wb, b, head)
    to = cfg_link._unit_word(unit)
    if "unit" not in head or to not in cfg_link.LENGTH_UNITS:
        return [], []
    rows = [head[k] for k in ("min", "max", "default") if k in head] + list(range(first, b.r2 + 1))
    plan, done, left = [], [], []
    for c, key in cols:
        cur = cfg_link._unit_word(_text(wb, b.sheet, head["unit"], c))
        lab = _text(wb, b.sheet, head["item"], c) if "item" in head else key
        lab = lab or key
        if cur not in cfg_link.LENGTH_UNITS or cur == to:
            continue
        edits, formula = [(head["unit"], c, to)], False
        for r in rows:
            cell = wb.cell(b.sheet, r, c)
            raw = None if cell is None else cell.raw
            if raw is None or isinstance(raw, bool):
                continue
            if isinstance(raw, str) and raw.lstrip().startswith("="):
                formula = True
                break
            new = cfg_link.convert_value(raw, cur, to)
            if new != raw:
                edits.append((r, c, new))
        if formula:
            left.append((lab, f"it has a formula in it: it stays in {cur}"))
            continue
        plan.append(edits)
        done.append(lab)
    if plan:
        wb.begin_group(label)
        try:
            for edits in plan:
                for r, c, raw in edits:
                    wb.set_raw(b.sheet, r, c, raw)
        finally:
            wb.end_group()
    return done, left


def set_ids(wb, name, ids, target=None):
    """Write the ids that the part made for new configurations ({configuration name: id}) into the Id column; a row that has an id is left alone.  -> how many were written."""
    b = _find(wb, name, target)
    lay = _layout(wb, b) if b is not None else None
    if lay is None:
        return 0
    _head, first = lay
    n = 0
    wb.begin_group("Part table ids")
    try:
        for r in range(first, b.r2 + 1):
            nm = _text(wb, b.sheet, r, b.c1 + 1)
            if nm in ids and not _text(wb, b.sheet, r, b.c1):
                wb.set_raw(b.sheet, r, b.c1, ids[nm])
                n += 1
    finally:
        wb.end_group()
    return n


def section_at(wb, sheet, r, c):
    """The Block of the part table that holds the cell, or None."""
    for b in find_sections(wb).values():
        if b.has(sheet, r, c):
            return b
    return None


def delete_section(wb, name, label="Delete part table"):
    """The table section called `name` (its defined name, its title, or the name of the part table) leaves the sheet: its cells, their styles and its defined name.  One undo step.
    -> True when there was such a table."""
    b = _find(wb, name)
    if b is None:
        return False
    wb.begin_group(label)
    try:
        wb.clear(b.sheet, b.rect(), styles=True)
        for k, _v, scope in _names(wb):
            if k == b.defined:
                wb.delete_name(k, scope)
    finally:
        wb.end_group()
    return True


def delete_rows(wb, name, names, label="Remove configurations"):
    """The rows of the table section `name` (its defined name, its title or the name of the part table) whose configuration is one of `names` (any case) leave the sheet, and what is
    under them moves up: the table keeps its place and its defined name follows.  One undo step.  -> how many rows went."""
    b = _find(wb, name)
    lay = _layout(wb, b) if b is not None else None
    if lay is None:
        return 0
    _head, first = lay
    gone = {str(n).casefold() for n in names}
    rows = [r for r in range(first, b.r2 + 1) if _text(wb, b.sheet, r, b.c1 + 1).casefold() in gone]
    if not rows:
        return 0
    wb.begin_group(label)
    try:
        for r in reversed(rows):
            wb.delete(b.sheet, "r", r, 1)
    finally:
        wb.end_group()
    return len(rows)


# ---------------------------------------------------------------------------------------------------------------------------- the guide for the person typing
def _problem(col, v, names=None, live=None):
    """What is wrong with the typed value v in the column `col` of a section ('' when nothing is).  names: what an equation may use (the part's); None = only its make-up is checked.
    live: {column key: the choices its block has NOW} (an assembly's parts' configurations): they replace the list the sheet was made with."""
    if v is None:
        return ""
    if live and col.get("key") in live:
        col = dict(col, kind="choice", choices=list(live[col["key"]]))
    kind = col.get("kind") or "number"
    decl = dict(col, kind=kind, expr=kind == "number" and str(col.get("key", "")).partition(":")[0] in ("g", "d", "f"))
    ok, why, _clean = cfg_link.check_value(decl, v, None, names)
    return "" if ok else why


def guide_words(g):
    """(label, what it takes, problem) in words, for a guide_at result: ('Span', '(mm), 1000 to 5000 - Overall length', '6000 is above the largest allowed value (5000)')."""
    if g.get("where") != "value":
        return "", g.get("hint") or "", g.get("problem") or ""
    bits = []
    kind = g.get("kind") or "number"
    lo, hi = g.get("lo"), g.get("hi")
    if kind == "whole":
        bits.append("whole number")
    elif kind == "yesno":
        bits.append("yes or no")
    elif kind == "text":
        bits.append("text")
    elif kind == "choice":
        bits.append("one of " + ", ".join(str(c) for c in g.get("choices") or []))
    if kind in ("number", "whole"):
        if lo is not None and hi is not None:
            bits.append(f"{lo:g} to {hi:g}")
        elif lo is not None:
            bits.append(f"at least {lo:g}")
        elif hi is not None:
            bits.append(f"at most {hi:g}")
    unit = g.get("unit")
    rest = (f"({unit})" if unit else "") + ((", " if unit and bits else "") + ", ".join(bits) if bits else "")
    if g.get("hint"):
        rest += (" - " if rest else "") + str(g["hint"])
    return g.get("label") or g.get("key") or "", rest.strip(), g.get("problem") or ""


def problems(wb, names=None, live=None):
    """[(sheet, row, column, why)] of every value in every part table that its column's declaration refuses (what the part would refuse at its next refresh)."""
    out = []
    for dn, b in find_sections(wb).items():
        lay = _layout(wb, b)
        if lay is None:
            continue
        head, first = lay
        cols = _columns(wb, b, head)[0]
        sec = read_section(wb, dn)
        by_key = {x["key"]: x for x in (sec or {}).get("cols", [])}
        for r in range(first, b.r2 + 1):
            for c, key in cols:
                col = by_key.get(key)
                if col is None:
                    continue
                why = _problem(col, _typed(wb, b.sheet, r, c), names, live if target_of(dn) == "assembly" else None)
                if why:
                    out.append((b.sheet, r, c, why))
    return out


def guide_at(wb, sheet, r, c, names=None, live=None):
    """What a person typing in the cell (sheet, r, c) needs to be told, or None when the cell is in no table (or on its title / declaration rows).
    {"where": "value" | "name" | "id", "label", "key", "config", "kind", "unit", "lo", "hi", "choices", "hint", "problem"}  problem = "" when the value is fine (or empty)."""
    for b in find_sections(wb).values():
        if not b.has(sheet, r, c):
            continue
        lay = _layout(wb, b)
        if lay is None:
            return None
        head, first = lay
        if r < first:
            return None
        if c == b.c1:
            return {"where": "id", "hint": "The stable id of this configuration (the part fills it in; leave it blank in a new row)", "problem": ""}
        if c == b.c1 + 1:
            return {"where": "name", "hint": "The name of the configuration", "problem": "" if _text(wb, sheet, r, c) else "a configuration needs a name"}
        sec = read_section(wb, b.defined)
        col = next((x for x in (sec or {}).get("cols", []) if _col_of(wb, b, head, x["key"]) == c), None)
        if col is None:
            return None
        d = {k: col.get(k) for k in ("label", "key", "kind", "unit", "lo", "hi", "choices", "hint")}
        d.update(where="value", config=_text(wb, sheet, r, b.c1 + 1))
        if live and target_of(b.defined) == "assembly" and col["key"] in live:
            d.update(kind="choice", choices=list(live[col["key"]]))
        v = _typed(wb, sheet, r, c)
        d["problem"] = _problem(col, v, names, live if target_of(b.defined) == "assembly" else None)
        return d
    return None


def _col_of(wb, b, head, key):
    for c, k in _columns(wb, b, head)[0]:
        if k == key:
            return c
    return None
