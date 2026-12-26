"""cfg_link.py - a TABLE SECTION (made in a sheet) drives the configuration table of a PART or of an ASSEMBLY, feed-forward only.  No Qt, no file access and no add-on in it: the Sheets
add-on and the Workbench only hand this module a plain dict (the section) and read a plain Report back, so a part never depends on an add-on and a part saved on its own keeps everything
it needs.

An ASSEMBLY has a sheet of its own (a separate Sheets block wired into the assembly block, not the sheet of its parts) and the sheet may only choose, for each row, which configuration
of each part is used (columns c:<component>) and what is suppressed (x:<component> a part, m:<mate> a mate).  The mates' values, the patterns' numbers and the assembly's globals stay
typed in the assembly, and nothing flows from the assembly into its parts.  The columns of an assembly's section offer the configuration names the parts have now (a typo is refused with
the list).

A section is the table the sheet shows:  one column for every item of the part that a configuration can change, one row for every configuration, and above the values the DECLARATION of each
column (what the person typing a value needs to be told):

    {"format": "openpara-cfg-section", "version": 1, "name": "Configurations", "active": "<id>",
     "cols": [{"key": "g:Span", "label": "Span", "kind": "number", "unit": "mm", "lo": 1000, "hi": 9000, "choices": None, "default": 4000.0, "hint": "Clear span", "expr": True}, ...],
     "rows": [{"id": "<stable id>", "name": "Default", "values": {"g:Span": 4000.0, "s:f3": False}}, ...]}

    kind     number | whole (a count) | yesno | choice | text
    unit     what the numbers are in: a length unit (mm, in, ft, cm, m), "deg" or "" (the part works in mm and degrees and converts what a sheet says back into them; a table made in the
             Workbench is written in the length unit of File > Units, see make_section)
    expr     True: text that is an equation of the part is taken as it is (when the part can work it out)
    key      the column of the part's configuration table: g:<global>, d:<sketch>:<dimension>, f:<feature>:<field>, s:<feature> (pm_model.py)

    make_section(doc, name, keys)    the section of a part as it is now (the first time a sheet is filled from a part, or again for a new sheet)
    apply(doc, section)              the part takes the section: its configurations are matched by STABLE ID (then by name, as cfg_model.resolve does), a renamed one stays the
                                     same configuration, new rows become configurations, every value is checked against its declaration (a value that fails is refused with
                                     the reason and the old value stays), the declarations are kept in the part, and the part says whom it takes its values from (cfg["src"]).
                                     The sheet wins: a value changed in the part since is overwritten.  -> Report
    preview(doc, section)            the same on a copy: what apply would do
    release(doc)                     the sheet is gone: the part keeps the last values and the declarations and owns its table again
    source_of(doc) / is_driven(doc, key)   who drives the table (None when nobody) and whether a column is driven

What is kept in the part file is VALUES ONLY: the numbers the sheet gave, the declarations and where they came from; the formulas stay in the sheet.
"""
import ast
import copy
import math

import cfg_ids

FORMAT = "openpara-cfg-section"
VERSION = 1
KINDS = ("number", "whole", "yesno", "choice", "text")
DECL_FIELDS = ("label", "kind", "unit", "lo", "hi", "choices", "default", "hint", "expr")
DEFAULT_NAME = "Configurations"
_UNIT_WORDS = {"°": "deg", "degree": "deg", "degrees": "deg", "millimeter": "mm", "millimeters": "mm", "millimetre": "mm", "millimetres": "mm",
               "centimeter": "cm", "centimeters": "cm", "centimetre": "cm", "centimetres": "cm", "meter": "m", "meters": "m", "metre": "m", "metres": "m",
               "inch": "in", "inches": "in", "\"": "in", "foot": "ft", "feet": "ft", "'": "ft", "micron": "um", "µm": "um", "μm": "um", "radian": "rad", "radians": "rad"}
LENGTH_UNITS = {"mm": 1.0, "um": 0.001, "cm": 10.0, "m": 1000.0, "km": 1000000.0, "in": 25.4, "ft": 304.8}      # -> mm, what the part works in
ANGLE_UNITS = {"deg": 1.0, "rad": 180.0 / math.pi, "grad": 0.9}                                                  # -> degrees
ASM_KEYS = ("c", "x", "m")               # what the sheet of an ASSEMBLY may drive: a part's configuration, a part suppressed, a mate suppressed
_YES = ("yes", "true", "1", "y", "suppressed")
_NO = ("no", "false", "0", "n", "")


class LinkError(Exception):
    """A section that cannot be read at all (not a section, made by a newer program)."""


# ---------------------------------------------------------------------------------------------------------------------------- declarations
def _unit_word(text):
    t = str(text or "").strip().lower()
    return _UNIT_WORDS.get(t, t)


def unit_factor(sheet_unit, part_unit):
    """-> (factor, why): the number that turns a value in the sheet's unit into the part's (mm for lengths, degrees for angles).  A blank unit means the part's own;
    a unit that does not fit the column (kg for a length, inches for a count) gives (None, the reason)."""
    u = _unit_word(sheet_unit)
    if u in ("", part_unit):
        return 1.0, ""
    if part_unit == "mm" and u in LENGTH_UNITS:
        return LENGTH_UNITS[u], ""
    if part_unit == "deg" and u in ANGLE_UNITS:
        return ANGLE_UNITS[u], ""
    return None, f"unit '{sheet_unit}' does not fit this column: the part keeps it in {part_unit or 'plain numbers'}"


def _tidy(v):
    """A converted number without the dust of the conversion: 12 digits cannot bring 157.480314961 in back to exactly 4000 mm (it is 4000.00000001), so a number that is within 1e-9
    (relative) of one with six decimals is that number."""
    r = round(v, 6)
    return r if abs(v - r) <= 1e-9 * max(1.0, abs(v)) else v


def _scaled(v, factor):
    return v if v is None or factor == 1.0 else _tidy(float(f"{v * factor:.12g}"))


def _scale_equation(text, factor):
    """An equation (text) with its length constants multiplied by `factor`; names, functions and factors such as the 2 of 2*W stay (unitctl decides which numbers are lengths)."""
    import unitctl
    return unitctl.scale_expr(text, factor, to_mm=factor > 1.0)


def convert_value(v, from_unit, to_unit):
    """A value of a table cell written in the length unit `from_unit`, in `to_unit` ('1524' mm -> 60 in; the equation 'W/2 + 3' mm -> 'W/2 + 0.11811024' in).  Anything that is not a
    number or an equation (yes / no, a choice, text, a blank) and a unit that is not a length is returned as it is."""
    a, b = _unit_word(from_unit), _unit_word(to_unit)
    if a == b or a not in LENGTH_UNITS or b not in LENGTH_UNITS or v is None or isinstance(v, bool):
        return v
    k = LENGTH_UNITS[a] / LENGTH_UNITS[b]
    n = _number_of(v)
    if n is not None:
        out = float(f"{n * k:.12g}")
        return _tidy(out) if b == "mm" else out                        # (only what goes back into the part's millimetres is tidied: in inches the digits are all there are)
    if isinstance(v, str) and v.strip() and not v.lstrip().startswith("="):
        return _scale_equation(v, k)
    return v


def to_unit(section, unit, per_key=None):
    """A copy of the section with its LENGTH columns (the ones whose Unit is a length: mm, in, ft ...) written in `unit`: the Unit, the limits, the default of every such column and the
    value of every configuration (an equation too).  per_key = {column key: unit} gives some columns a unit of their own (merging into a table whose columns are in other units).
    Angles, counts, yes / no, choices and text have no length in them and stay as they are.  With nothing to convert the section itself comes back."""
    target = {c["key"]: (per_key or {}).get(c["key"], unit) for c in section.get("cols") or []}
    todo = {}
    for c in section.get("cols") or []:
        a, b = _unit_word(c.get("unit")), _unit_word(target[c["key"]])
        if a in LENGTH_UNITS and b in LENGTH_UNITS and a != b:
            todo[c["key"]] = (a, b)
    if not todo:
        return section
    out = copy.deepcopy(section)
    for c in out["cols"]:
        if c["key"] in todo:
            a, b = todo[c["key"]]
            for f in ("lo", "hi", "default"):
                c[f] = convert_value(c.get(f), a, b)
            c["unit"] = b
    for r in out.get("rows") or []:
        vals = r.get("values") or {}
        for key, (a, b) in todo.items():
            if key in vals:
                vals[key] = convert_value(vals[key], a, b)
    return out


def is_assembly(doc):
    """True for an Assembly (asm_model.py): its table takes part configurations and suppression only."""
    return hasattr(doc, "mates") and hasattr(doc, "components")


def key_problem(doc, key):
    """None when the table of `doc` can take a column called `key`, else why not (an assembly's sheet only picks part configurations and suppression)."""
    if is_assembly(doc) and key.partition(":")[0] not in ASM_KEYS:
        return "an assembly's sheet only picks part configurations (c:) and suppression (x:, m:); mate values, pattern numbers and globals are typed in the assembly"
    return None


def _asm_decl(doc, key, d):
    """The declaration of an assembly column: the part configurations a component can use (live: what its part has now), or yes / no for a suppress switch."""
    kind, _, rest = key.partition(":")
    d["unit"], d["expr"] = "", False
    if kind == "c":
        c = doc.comp(rest)
        d.update(kind="choice", choices=list(doc.cfg_part_names(c)) if c is not None else [], hint="Which configuration of the part this component uses")
    elif kind == "x":
        d.update(kind="yesno", hint="Yes = this component is suppressed (left out of the assembly)")
    elif kind == "m":
        d.update(kind="yesno", hint="Yes = this mate is suppressed (not used when the assembly is solved)")
    return d


def default_decl(doc, key):
    """What the part itself says about a column: its label, what kind of number it is and in what unit (the part works in mm and degrees)."""
    kind, _, rest = key.partition(":")
    try:
        label = doc.cfg_label(key)
    except Exception:                                                  # noqa: BLE001 - a key of a feature that is gone
        label = key
    d = {"key": key, "label": label, "kind": "number", "unit": "mm", "lo": None, "hi": None, "choices": None, "default": None, "hint": "", "expr": True}
    if is_assembly(doc):
        return _asm_decl(doc, key, d)
    if kind == "g":
        pk = (getattr(doc, "param_kinds", None) or {}).get(rest)
        d["unit"] = "deg" if pk == "angle" else ("" if pk == "number" else "mm")
        d["hint"] = f"Global variable {rest}"
    elif kind == "s":
        d.update(kind="yesno", unit="", expr=False, hint="Yes = this feature is suppressed (left out of the part)")
    elif kind == "d":
        d["hint"] = "A dimension of a sketch"
        try:
            fid, _, cid = rest.partition(":")
            m = doc.sketch_model_raw(doc.feature(fid))
            c = m.con_by_id(int(cid)) if cid.isdigit() else m.con_by_id(cid)
            if c and c["type"] == "dim_ang":
                d["unit"] = "deg"
        except Exception:                                              # noqa: BLE001
            pass
    elif kind == "f":
        ck = None
        try:
            ck = doc.cfg_kind(key)
        except Exception:                                              # noqa: BLE001
            pass
        field = rest.partition(":")[2]
        if ck == "angle":
            d["unit"] = "deg"
        elif ck == "number":
            d["unit"] = ""
            if field.startswith("count"):
                d.update(kind="whole", lo=1)
    return d


def effective_decl(doc, key, col=None):
    """The declaration of a column.  With no section (making one): the part's own idea, over it what the part kept from the sheet it had.  With a section's column: the part's own idea,
    over it what the SHEET says - the sheet owns the declaration, so a blank Min, Max, Choices or Hint there means "none" (a blank Type or Unit says nothing: the part's own stays)."""
    d = default_decl(doc, key)
    if col is None:
        for k, v in ((getattr(doc, "cfg", None) or {}).get("decl") or {}).get(key, {}).items():
            if k in DECL_FIELDS:
                d[k] = v
    else:
        for k in ("label", "kind", "unit", "expr"):
            if col.get(k) not in (None, ""):
                d[k] = col[k]
        for k in ("lo", "hi", "choices", "hint", "default"):
            if k in col:
                d[k] = col[k]
    if d["kind"] not in KINDS:
        d["kind"] = default_decl(doc, key)["kind"]
    if is_assembly(doc):                                               # the assembly knows what its parts have now: the sheet's list of choices is only what was there when it was made
        own = default_decl(doc, key)
        d.update(kind=own["kind"], unit="", expr=False, choices=own["choices"])
    return d


# ---------------------------------------------------------------------------------------------------------------------------- checking a value
def _number_of(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.strip().replace(",", ""))
        except ValueError:
            return None
    return None


_EQ_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Name, ast.Call, ast.Load, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod, ast.FloorDiv, ast.USub, ast.UAdd)


def known_names(doc):
    """The names an equation of the part may use: its functions, its globals and the sketch dimensions that have a name of their own (the part need not be built)."""
    import pm_model
    names = set(pm_model.FUNCS) | set(getattr(doc, "params", None) or {}) | set(getattr(doc, "dimvals", None) or {})
    for f in getattr(doc, "features", None) or []:
        if f.get("kind") != "sketch":
            continue
        try:
            for c in doc.sketch_model_raw(f).cons:
                if c.get("user_name") and c.get("name"):
                    names.add(c["name"])
        except Exception:                                              # noqa: BLE001 - a sketch that cannot be read adds no names
            pass
    return names


def equation_problem(doc, text, names=None):
    """None when the part can read the equation (numbers, + - * / ** %, brackets, the names and functions the part has), else why not.  It is not worked out: that needs the built part."""
    import pm_model
    try:
        tree = ast.parse(str(text).strip(), mode="eval")
    except SyntaxError as ex:
        return f"the equation cannot be read ({ex.msg})"
    known = known_names(doc) if doc is not None else names              # (no part and no names: only what the equation is made of is checked)
    for node in ast.walk(tree):
        if not isinstance(node, _EQ_NODES) or (isinstance(node, ast.Constant) and (isinstance(node.value, bool) or not isinstance(node.value, (int, float)))):
            return "the equation cannot be worked out: only numbers, names, + - * / ** % and brackets and the part's functions can be used in it"
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id in pm_model.FUNCS):
            return "the equation cannot be worked out: that is not a function of the part"
        if isinstance(node, ast.Name) and known is not None and node.id not in known:
            return f"the equation cannot be worked out: '{node.id}' is not a name the part knows"
    return None


def check_value(decl, value, doc=None, names=None):
    """-> (ok, reason, clean value).  A blank value is not checked (it says nothing).  An equation is checked against the part's names (`doc`), or against `names` when only those are known
    (the sheet's own check); with neither, only what it is made of."""
    if isinstance(value, dict) and "err" in value:
        return False, f"the cell shows {value['err']}", None
    kind = decl.get("kind", "number")
    if kind == "yesno":
        if isinstance(value, bool):
            return True, "", value
        if isinstance(value, (int, float)) and value in (0, 1):
            return True, "", bool(value)
        t = str(value).strip().lower()
        if t in _YES:
            return True, "", True
        if t in _NO:
            return True, "", False
        return False, "needs yes or no (TRUE or FALSE)", None
    if kind == "choice":
        ch = [str(c) for c in (decl.get("choices") or [])]
        t = str(value).strip()
        for c in ch:
            if c.casefold() == t.casefold():
                return True, "", c
        return False, "must be one of: " + ", ".join(ch) if ch else "this column has no choices declared", None
    if kind == "text":
        return True, "", str(value)
    n = _number_of(value)
    if n is None:
        if kind == "number" and decl.get("expr") and isinstance(value, str) and value.strip():
            why = equation_problem(doc, value, names)
            if why:
                return False, why, None
            return True, "", value.strip()
        return False, ("needs a whole number" if kind == "whole" else "needs a number"), None
    if not math.isfinite(n):
        return False, "needs a finite number", None
    if kind == "whole":
        if abs(n - round(n)) > 1e-9:
            return False, "needs a whole number", None
        n = int(round(n))
    lo, hi = decl.get("lo"), decl.get("hi")
    if lo is not None and n < lo:
        return False, f"{n:g} is below the smallest allowed value ({lo:g})", None
    if hi is not None and n > hi:
        return False, f"{n:g} is above the largest allowed value ({hi:g})", None
    return True, "", n


# ---------------------------------------------------------------------------------------------------------------------------- reading the part
def make_section(doc, name=DEFAULT_NAME, keys=None, unit="mm"):
    """The section of a part as it is now.  keys: the columns (default: every column of the part's table); a key the table does not have yet gets a column with the part's current value
    (a configuration has nothing of its own in it until a section is applied).  unit: the length unit the table is written in (File > Units: the Workbench passes the program's); the
    part itself keeps millimetres, and apply() turns whatever unit a column says back into them."""
    doc.cfg_capture()
    cfg = doc.cfg
    keys = list(cfg["cols"] if keys is None else keys)
    if is_assembly(doc):
        keys = [k for k in keys if key_problem(doc, k) is None]       # (the table of the assembly may hold more: only what a sheet can drive goes in the section)
    ids = cfg_ids.ids_of(cfg)
    active = cfg["cells"].get(cfg["active"], {})
    cols = []
    for key in keys:
        d = effective_decl(doc, key)
        cur = active.get(key, doc.cfg_read(key))
        d["default"] = cur
        cols.append(d)
    rows = []
    new_keys = {c["key"]: c["default"] for c in cols if c["key"] not in cfg["cols"] and c.get("default") is not None}
    for n in cfg["names"]:
        row = cfg["cells"].get(n, {})
        vals = {k: copy.deepcopy(row[k]) for k in keys if k in row}
        for k, v in new_keys.items():                                  # a column the table does not have yet starts with the part's own value in every row (what Add Column does)
            vals.setdefault(k, copy.deepcopy(v))
        rows.append({"id": ids[n], "name": n, "values": vals})
    sec = {"format": FORMAT, "version": VERSION, "name": name, "active": ids[cfg["active"]], "cols": cols, "rows": rows}
    if is_assembly(doc):
        sec["target"] = "assembly"
    return to_unit(sec, unit)


# ---------------------------------------------------------------------------------------------------------------------------- the report
class Report:
    """What applying a section did (or, for preview, would do)."""

    def __init__(self):
        self.changed = 0                  # values that are different now
        self.added = []                   # configurations made from new rows
        self.renamed = []                 # [(old name, new name)]
        self.dropped = []                 # configurations removed (only when asked)
        self.kept_extra = []              # configurations of the part that the sheet does not list (kept)
        self.added_cols = []              # columns the table did not have
        self.skipped_cols = []            # [(key, why)]
        self.refused = []                 # [(configuration, key, value, why)]
        self.blank = 0                    # cells left empty in the sheet: those values are not driven
        self.new_ids = {}                 # {name: id} of the configurations that got an id here (the sheet writes them in its Id column)
        self.unused = []                  # [(component, part configuration)] of an assembly: a configuration its part has that no row of the sheet uses (information)
        self.converted = []               # ["Span: in -> mm"] columns the sheet wrote in another unit than the part keeps (said in text(); it is how a table in inches is read, not a problem)
        self.notes = []

    @property
    def clean(self):
        return not (self.refused or self.skipped_cols or self.notes)

    def text(self):
        out = []
        if self.changed:
            out.append(f"{self.changed} value(s) changed")
        if self.added:
            out.append("new configuration(s): " + ", ".join(self.added))
        if self.renamed:
            out.append("renamed: " + ", ".join(f"{a} -> {b}" for a, b in self.renamed))
        if self.dropped:
            out.append("removed: " + ", ".join(self.dropped))
        if self.kept_extra:
            out.append("not in the sheet, kept: " + ", ".join(self.kept_extra))
        if self.added_cols:
            out.append(f"{len(self.added_cols)} column(s) added to the table")
        for k, why in self.skipped_cols:
            out.append(f"column {k} skipped: {why}")
        for n, k, v, why in self.refused:
            out.append(f"{n} / {k}: {v!r} refused, {why}")
        if self.unused:
            out.append("no row uses: " + ", ".join(f"{c} / {n}" for c, n in self.unused))
        if self.converted:
            out.append("converted: " + ", ".join(self.converted))
        out.extend(self.notes)
        return "; ".join(out) if out else "nothing to change"


# ---------------------------------------------------------------------------------------------------------------------------- applying
def _check(section):
    if not isinstance(section, dict) or section.get("format") != FORMAT:
        raise LinkError("that is not a configuration table section")
    if int(section.get("version", 1)) > VERSION:
        raise LinkError("that section was made by a newer OpenPara")


def _same(a, b):
    na, nb = _number_of(a), _number_of(b)
    if na is not None and nb is not None:
        return abs(na - nb) <= 1e-12 * max(1.0, abs(na), abs(nb))
    return a == b


def apply(doc, section, drop_missing=False, source=None, drop=()):
    """The part takes the section (see the top of the file).  `drop` = names of configurations that go when the sheet does not list them (the Master removed them); every other
    configuration the sheet does not list is kept.  -> Report."""
    _check(section)
    want = section.get("target") or "part"
    if want != ("assembly" if is_assembly(doc) else "part"):
        raise LinkError(f"that table is {'an assembly' if want == 'assembly' else 'a part'} table: it cannot drive {'an assembly' if is_assembly(doc) else 'a part'}")
    rep = Report()
    doc.cfg_capture()
    prev = getattr(doc, "_link_writing", False)
    doc._link_writing = True                                           # the part's own guard (a driven column is read-only) lets this module write
    try:
        _apply(doc, section, drop_missing, source, rep, drop)
    finally:
        doc._link_writing = prev
    return rep


def preview(doc, section, drop_missing=False):
    """What apply would do, worked out on a copy (the part is not touched)."""
    return apply(doc.copy(), section, drop_missing)


def _apply(doc, section, drop_missing, source, rep, drop=()):
    cfg = doc.cfg
    # ---- 1. which configuration of the part each row is: by id first, then by name
    ids = cfg_ids.ids_of(cfg)
    by_id = {i: n for n, i in ids.items()}
    rows, seen = [], set()
    for row in section.get("rows") or []:
        name = str(row.get("name") or "").strip()
        if not name:
            if any(v not in (None, "") for v in (row.get("values") or {}).values()):
                rep.notes.append("a row with values but no configuration name was skipped")
            continue
        if name in seen:
            rep.notes.append(f"configuration '{name}' is in the sheet twice: the second row was skipped")
            continue
        seen.add(name)
        rows.append({"name": name, "id": row.get("id") or None, "values": row.get("values") or {}, "cur": None})
    claimed = set()
    for r in rows:
        if r["id"] and r["id"] in by_id:
            r["cur"] = by_id[r["id"]]
            claimed.add(r["cur"])
    for r in rows:
        if r["cur"] is None and r["name"] in cfg["names"] and r["name"] not in claimed:
            r["cur"] = r["name"]
            claimed.add(r["name"])
    # ---- 2. renames and new configurations
    for r in rows:
        if r["cur"] is not None and r["cur"] != r["name"]:
            if r["name"] in cfg["names"]:
                rep.refused.append((r["cur"], "(name)", r["name"], "that name belongs to another configuration"))
                r["name"] = r["cur"]
                continue
            doc.cfg_rename(r["cur"], r["name"])
            rep.renamed.append((r["cur"], r["name"]))
            r["cur"] = r["name"]
    for r in rows:
        if r["cur"] is None:
            doc.cfg_add(r["name"])
            if r["id"] and r["id"] not in cfg_ids.ids_of(cfg).values():
                cfg_ids.set_ids(cfg, {r["name"]: r["id"]})
            else:
                rep.new_ids[r["name"]] = cfg_ids.id_of(cfg, r["name"])
            rep.added.append(r["name"])
            r["cur"] = r["name"]
    # ---- 3. columns: the ones the part can take, with their declarations
    good = []                                                          # [(key, effective declaration)]
    for col in section.get("cols") or []:
        key = col.get("key")
        if not key:
            continue
        why = key_problem(doc, key)
        if why:
            rep.skipped_cols.append((key, why))
            continue
        d = effective_decl(doc, key, col)
        part_unit = default_decl(doc, key)["unit"]
        if doc.cfg_read(key) is None and key not in cfg["cols"]:
            rep.skipped_cols.append((key, "the assembly has no such component or mate any more: take the column out of the sheet" if is_assembly(doc) else "the part has nothing by that key"))
            continue
        factor, why = unit_factor(col.get("unit"), part_unit)
        if factor is None:
            rep.skipped_cols.append((key, why))
            continue
        if factor != 1.0:
            rep.converted.append(f"{d.get('label') or key} from {_unit_word(col.get('unit'))} to {part_unit}")
        if key not in cfg["cols"]:
            doc.cfg_add_col(key)
            rep.added_cols.append(key)
        good.append((key, d, factor, part_unit))
    # ---- 4. the values
    for r in rows:
        for key, d, factor, part_unit in good:
            v = r["values"].get(key)
            if v is None or (isinstance(v, str) and not v.strip()):
                rep.blank += 1
                continue
            eq = factor != 1.0 and d.get("kind", "number") == "number" and d.get("expr") and isinstance(v, str) and v.strip() and _number_of(v) is None
            if eq:                                                     # an equation written in the sheet's unit: its lengths go into the part's (W/2 + 3 in -> W/2 + 76.2)
                v = _scale_equation(v, factor)
            ok, why, clean = check_value(d, v, doc if (factor == 1.0 or eq) else None)       # (the limits are in the sheet's unit: checked before a number is converted)
            if not ok:
                rep.refused.append((r["cur"], key, v, why))
                continue
            if factor != 1.0:
                if isinstance(clean, str) and not eq:
                    rep.refused.append((r["cur"], key, v, f"{clean!r} cannot be converted from {d.get('unit')} to {part_unit}"))
                    continue
                if isinstance(clean, (int, float)) and not isinstance(clean, bool):
                    clean = _scaled(float(clean), factor)
            if _same(cfg["cells"].get(r["cur"], {}).get(key), clean):
                continue                                                   # the same value (an equation or "200" is not rewritten as 200.0)
            rep.changed += 1
            doc.cfg_set_cell(r["cur"], key, clean)
    # ---- 5. configurations the sheet does not list
    listed = {r["cur"] for r in rows}
    extra = [n for n in cfg["names"] if n not in listed]
    if drop_missing and rows:
        for n in extra:
            if len(cfg["names"]) > 1:
                doc.cfg_delete(n)
                rep.dropped.append(n)
    else:
        gone = {str(d).casefold() for d in drop or ()}
        if gone and rows:                                                  # the ones the Master removed go; the others the sheet does not list stay
            for n in list(extra):
                if n.casefold() in gone and len(cfg["names"]) > 1:
                    doc.cfg_delete(n)
                    rep.dropped.append(n)
                    extra.remove(n)
        rep.kept_extra = extra
    # ---- 6. what the part keeps: the declarations, and whom it takes its values from
    store = cfg.setdefault("decl", {})
    for key, d, factor, part_unit in good:
        e = {k: d[k] for k in DECL_FIELDS if k in d and k != "default"}
        e["unit"] = part_unit                                              # the part keeps its own unit: limits and all
        if is_assembly(doc):
            e["choices"] = None                                            # (the parts' configurations are asked of the parts each time)
        e["lo"], e["hi"] = _scaled(e.get("lo"), factor), _scaled(e.get("hi"), factor)
        store[key] = e
    ids = cfg_ids.ids_of(cfg)
    cfg["src"] = dict({"owner": "sheet", "section": section.get("name") or DEFAULT_NAME, "keys": [g[0] for g in good],
                       "ids": [ids[r["cur"]] for r in rows if r["cur"] in ids]}, **(source or {}))
    if is_assembly(doc):
        rep.unused = doc.cfg_unused()


# ---------------------------------------------------------------------------------------------------------------------------- ownership
def source_of(doc):
    """{"owner": "sheet", "section": ..., "keys": [...], "ids": [...], ...} while a sheet drives the table, else None."""
    return (getattr(doc, "cfg", None) or {}).get("src") or None


def is_driven(doc, key=None, name=None):
    """True when the column `key` (or the configuration called `name`) comes from a sheet."""
    s = source_of(doc)
    if not s:
        return False
    if key is not None and key in (s.get("keys") or ()):
        return True
    if name is not None and cfg_ids.id_of(doc.cfg, name) in (s.get("ids") or ()):
        return True
    return False


def release(doc):
    """The sheet is gone (or the link was cut): the part owns its table again and keeps the last values and the declarations.  -> the old source, or None."""
    return doc.cfg.pop("src", None)
