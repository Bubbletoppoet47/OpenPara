"""
sketch_rel.py - what the Add Relation / Dimension side panel of a sketch asks for.  No Qt in here: the rules are plain functions, so they can be tested without a window.

    REL_TYPES, DIM_TYPES            the relation and dimension types, in the order the panel lists them
    NAMES[type], HELP[type]         the button text and the tool tip
    make_constraint(type, picks)    do the picks complete the type?  -> the picks (ready), "more" (the next box is waiting) or None (they do not fit)
    slot_count(type, picks)         how many pick boxes the panel shows
    slots(type, picks)              [(label, hint, ask)] one entry per box:  label over the box, hint inside the empty box, ask in the prompt line
    add_pick(type, group, picks, key, at)    what a click on the sketch does to the picks -> (new picks, note); new picks None = refused, note says why
    trim_for(type, picks)           the longest start of the picks that the type takes (when the type is changed after picking)
    prompt(type, group, picks)      (the prompt line, the "2 of 3" step text)

A pick is a key of the sketch editor: ("pt", id) ("ln", id) ("ci", id) ("ar", id) ("sp", id).  The panel (sketch_rel_ui.py) draws what these rules say; the editor
(sketch_edit.py) keeps the picks and makes the relation or dimension when OK is pressed.  To change what a type asks for, edit SPECS here.
"""

REL_TYPES = ("horizontal", "vertical", "parallel", "perpendicular", "collinear", "coincident", "concentric", "tangent", "equal", "fixed", "midpoint", "pierce")
DIM_TYPES = ("dim_h", "dim_v", "dim_len", "dim_rad", "dim_dia", "dim_ang")
GROUPS = {"rel": REL_TYPES, "dim": DIM_TYPES}
TITLES = {"rel": "Add Relation", "dim": "Dimension"}
KINDS = ("pt", "ln", "ci", "ar")                    # what a click can pick ("sp", a spline end, only for Tangent)

NAMES = {"horizontal": "Horizontal", "vertical": "Vertical", "parallel": "Parallel", "perpendicular": "Perpendicular", "collinear": "Collinear",
         "coincident": "Coincident", "concentric": "Concentric", "tangent": "Tangent", "equal": "Equal", "fixed": "Fix", "midpoint": "Midpoint",
         "pierce": "Pierce", "dim_h": "Horizontal", "dim_v": "Vertical", "dim_len": "Length / distance", "dim_rad": "Radius", "dim_dia": "Diameter",
         "dim_ang": "Angle"}
HELP = {
    "horizontal": "Make a line horizontal, or put two points at the same height",
    "vertical": "Make a line vertical, or put two points above each other",
    "parallel": "Make two lines parallel",
    "perpendicular": "Make two lines meet at a right angle",
    "collinear": "Put two lines on the same infinite line",
    "coincident": "Put a point on a point, a line, an arc or a circle",
    "concentric": "Give two circles or arcs the same centre",
    "tangent": "Make a line, arc or circle touch another without a corner",
    "equal": "Make lines the same length, or circles and arcs the same radius (as many as you like)",
    "fixed": "Fix a point where it is",
    "midpoint": "Put a point at the middle of a line",
    "pierce": "Hold a point where a curve of another shown sketch passes through this plane",
    "dim_h": "The horizontal distance between two points, or along a line",
    "dim_v": "The vertical distance between two points, or along a line",
    "dim_len": "The length of a line, or the distance between two points",
    "dim_rad": "The radius of a circle or an arc",
    "dim_dia": "The diameter of a circle or an arc",
    "dim_ang": "The angle between two lines",
}

_LINE_OR_PTS = ("horizontal", "vertical", "dim_h", "dim_v", "dim_len")
_PAIR_LINES = ("parallel", "perpendicular", "collinear", "dim_ang")

# (label over the box, text inside it while empty, what the prompt line says)
SPECS = {
    "line_or_points": [("Line or first point", "click a line, or a point", "Pick a line, or the first point"),
                       ("Second point", "click the second point", "Pick the second point")],
    "lines": [("First line", "click a line", "Pick the first line"), ("Second line", "click a line", "Pick the second line")],
    "coincident": [("First item", "click a point, line, arc or circle", "Pick a point, line, arc or circle"),
                   ("Second item", "click a point, line, arc or circle (one of the two must be a point)", "Pick the second item (one of the two must be a point)")],
    "concentric": [("First circle or arc", "click a circle or an arc", "Pick the first circle or arc"),
                   ("Second circle or arc", "click a circle or an arc", "Pick the second circle or arc")],
    "tangent": [("First item", "click a line, arc, circle or spline end", "Pick a line, arc, circle or spline end"),
                ("Second item", "click a line, arc, circle or spline end", "Pick the second item")],
    "equal": [("First item", "click a line, arc or circle", "Pick a line, arc or circle"),
              ("Second item", "click one of the same kind", "Pick another of the same kind (lines with lines, circles and arcs with each other)")],
    "fixed": [("Point", "click the point to fix", "Pick the point to fix")],
    "midpoint": [("First item", "click a point or a line", "Pick a point or a line"),
                 ("Second item", "click the line (or the point)", "Pick the line for the point, or the point for the line")],
    "pierce": [("Point of this sketch", "click a point of this sketch", "Pick a point of this sketch"),
               ("Item of another sketch", "click a line, arc, circle or point of another shown sketch", "Pick a line, arc, circle or point of another shown sketch")],
    "round": [("Circle or arc", "click a circle or an arc", "Pick a circle or an arc")],
    "none": [("First item", "click anything of this sketch", "Pick the items, then choose a type"),
             ("Second item", "click anything of this sketch", "Pick the second item")],
}


def _spec_key(tool):
    if tool in _LINE_OR_PTS:
        return "line_or_points"
    if tool in _PAIR_LINES:
        return "lines"
    if tool in ("dim_rad", "dim_dia"):
        return "round"
    return tool if tool in SPECS else "none"


# ---------------------------------------------------------------------------------------------------- which picks complete a type
def make_constraint(tool, picks):
    """Do the picked entities complete the tool?  -> refs, 'more' or None (invalid)."""
    k = [p[0] for p in picks]
    if not k:
        return None
    if tool in ("concentric", "tangent", "coincident") and len(k) > 2:       # these take two (Equal alone takes any number)
        return None
    if tool in ("horizontal", "vertical", "dim_h", "dim_v", "dim_len"):
        if k == ["ln"]:
            return picks
        if k == ["pt"]:
            return "more"
        if k == ["pt", "pt"] and picks[0] != picks[1]:
            return picks
        return None
    if tool in ("parallel", "perpendicular", "collinear"):
        if k == ["ln"]:
            return "more"
        return picks if k == ["ln", "ln"] and picks[0] != picks[1] else None
    if tool == "equal":
        if len(k) == 1:
            return "more" if k[0] in ("ln", "ci", "ar") else None
        lines = all(x == "ln" for x in k)
        rounds = all(x in ("ci", "ar") for x in k)
        return picks if (lines or rounds) and len(set(picks)) == len(picks) else None
    if tool == "concentric":
        if len(k) == 1:
            return "more" if k[0] in ("ci", "ar") else None
        return picks if k[1] in ("ci", "ar") and picks[0] != picks[1] else None
    if tool == "tangent":
        if len(k) == 1:
            return "more" if k[0] in ("ln", "ci", "ar", "sp") else None
        if "sp" in k:                                     # a spline end with a line, an arc or another spline
            return picks if all(x in ("sp", "ln", "ar") for x in k) and picks[0] != picks[1] else None
        return picks if sorted(["ln" if x == "ln" else "c" for x in k]) == ["c", "ln"] else None
    if tool == "coincident":
        if len(k) == 1:
            return "more" if k[0] in ("pt", "ln", "ci", "ar") else None
        if "pt" not in k or picks[0] == picks[1]:
            return None
        return picks
    if tool == "fixed":
        return picks if k == ["pt"] else None
    if tool == "midpoint":
        if len(k) == 1:
            return "more" if k[0] in ("pt", "ln") else None
        return picks if sorted(k) == ["ln", "pt"] else None
    if tool in ("dim_rad", "dim_dia"):
        return picks if k in (["ci"], ["ar"]) else None
    if tool == "dim_ang":
        if k == ["ln"]:
            return "more"
        return picks if k == ["ln", "ln"] and picks[0] != picks[1] else None
    if tool == "pierce":                                   # which of the two is of another sketch is checked when the relation is made
        if len(k) == 1:
            return "more" if k[0] in KINDS else None
        return picks if len(k) == 2 and picks[0] != picks[1] and all(x in KINDS for x in k) else None
    return None


def fits(tool, picks):
    """Could these picks be (the start of) this type?"""
    return make_constraint(tool, list(picks)) is not None


def fits_any(group, picks):
    """Is there a type of the group that takes these picks (or the start of them)?"""
    return any(fits(t, picks) for t in GROUPS[group])


def types_for(group, picks):
    """The types of the group that take the picks as they are (all of them while nothing is picked)."""
    return [t for t in GROUPS[group] if not picks or fits(t, picks)]


def trim_for(tool, picks):
    """The longest start of the picks that `tool` takes -> (picks kept, how many were dropped)."""
    picks = list(picks)
    for n in range(len(picks), -1, -1):
        if n == 0 or fits(tool, picks[:n]):
            return picks[:n], len(picks) - n
    return [], len(picks)


# ---------------------------------------------------------------------------------------------------- the boxes
def slot_count(tool, picks):
    """How many pick boxes are shown."""
    n = len(picks)
    if tool in _LINE_OR_PTS:
        return 1 if picks and picks[0][0] == "ln" else 2
    if tool in ("fixed", "dim_rad", "dim_dia"):
        return 1
    if tool == "equal":
        return max(2, n + 1)                               # a new empty box after each pick: as many as you like
    if tool is None:
        return max(2, n)
    return 2


def slots(tool, picks):
    """[(label, hint, ask)] one per box."""
    spec = SPECS[_spec_key(tool)]
    out = []
    for i in range(slot_count(tool, picks)):
        if i < len(spec):
            out.append(spec[i])
        else:
            out.append((f"Item {i + 1}", "click another of the same kind (or press OK)", "Pick another of the same kind, or press OK"))
    return out


def pick_kinds(tool):
    """What a click may pick for this type: a spline end only for Tangent (or while no type is chosen)."""
    return KINDS + (("sp",) if tool in (None, "tangent") else ())


# ---------------------------------------------------------------------------------------------------- a click on the sketch
def add_pick(tool, group, picks, key, at=None):
    """A click on `key`.  `at` = the box that was clicked to be picked again (None: the next free one).
    -> (new picks, note).  new picks is None when the click is refused; the note then says why (otherwise it is "" or a remark such as 'dropped')."""
    picks = list(picks)
    if key in picks:                                       # clicking a picked item again takes it back
        picks.remove(key)
        return picks, "Dropped that pick."

    def ok(p):
        return fits_any(group, p) if tool is None else fits(tool, p)

    if at is not None and at < len(picks):
        new = list(picks)
        new[at] = key
        if ok(new):
            return new, ""
        if ok(new[:at + 1]):
            return new[:at + 1], "The picks after it did not fit and were dropped."
        return None, _why(tool, group, key, picks)
    new = picks + [key]
    if ok(new):
        return new, ""
    if tool is not None and len(picks) >= slot_count(tool, picks) and make_constraint(tool, picks) not in (None, "more"):
        return None, "The boxes are full: press OK to add it, drop a pick with its cross, or click a box to pick that one again."
    return None, _why(tool, group, key, picks)


def _why(tool, group, key, picks):
    kind = {"pt": "a point", "ln": "a line", "ci": "a circle", "ar": "an arc", "sp": "a spline end"}.get(key[0], "that")
    if tool is None:
        return f"No {'relation' if group == 'rel' else 'dimension'} takes {kind} with the items already picked."
    nxt = slots(tool, picks)
    i = min(len(picks), len(nxt) - 1)
    return f"{NAMES[tool]} does not take {kind} here. {nxt[i][2]}."


# ---------------------------------------------------------------------------------------------------- the prompt line
def prompt(tool, group, picks):
    """(the line on top of the panel, its step text)."""
    n = len(picks)
    if tool is None:
        word = "relation" if group == "rel" else "dimension"
        if not n:
            return f"Choose a {word}, or click the items first", ""
        return f"Choose a {word} for the {n} picked item{'s' if n > 1 else ''}", ""
    box = slots(tool, picks)
    if not n:
        return box[0][2], f"1 of {len(box)}"
    res = make_constraint(tool, picks)
    if res is None:
        return "These picks do not fit - clear them and pick again", ""
    if res == "more" or n < slot_count(tool, picks) and tool != "equal":
        i = min(n, len(box) - 1)
        return box[i][2], f"{i + 1} of {len(box)}"
    if tool == "equal":
        return "Press OK to add it, or pick another item to include", f"{n} picked"
    if tool in DIM_TYPES:
        return "Check the value, then press OK", ""
    return f"Press OK to add {NAMES[tool]}", ""


def ready(tool, picks):
    res = make_constraint(tool, picks) if tool else None
    return res is not None and res != "more"


def group_of(tool):
    return "dim" if tool in DIM_TYPES else "rel"
