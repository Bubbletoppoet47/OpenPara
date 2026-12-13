"""partgen_panel.py - the Part Generator as a panel in the left column of the Part window (it used to be a window of its own).

One panel for every generated part: the Part type at the top (changed while the part is new), then the boxes of that type.
  gears      Size, Advanced, Placement, and what is worked out from them (the part shows faded in the view while the panel is open)
A part file made when the Part Generator still had a Wire mesh shows a note instead: the mesh is now made in the Fencing Generator add-on.
The numbers are boxes of the Part window itself (win.expr_edit) so formulas, the Globals and File > Units work as everywhere else.
"""
import re

import partgen
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QComboBox, QFormLayout, QLabel, QPushButton, QWidget

import ui_kit as K

CHOICE_TEXT = {"right": "Right hand", "left": "Left hand", "Top": "Z (Top plane)", "Front": "-Y (Front plane)", "Right": "X (Right plane)", **dict(partgen.SIZE_MODES)}


def kind_of(f):
    return f.get("gen") if f.get("gen") in partgen.PART_TYPES else "Spur gear"


def raw_of(f):
    f.setdefault("params", {})
    for k, v in partgen.defaults(kind_of(f)).items():
        f["params"].setdefault(k, v)
    return f["params"]


def place_of(f):
    p = f.setdefault("place", {})
    for k, _l, d in partgen.PLACEMENT:
        p.setdefault(k, d)
    return p


# ------------------------------------------------------------------------------------------- small controls
def section(title, number=None, open_=True, summary=None, help_text=None):
    s = K.Section("partgen", number, title, open_=open_, help_text=help_text, summary=summary)
    inner = QWidget()
    form = QFormLayout(inner)
    form.setContentsMargins(0, 0, 0, 0)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    s.body.addWidget(inner)
    return s, form


def set_params(win, f, **kv):
    """Change parameters (a step to undo) and rebuild."""
    win.snapshot()
    f["params"].update(kv)
    win.update_all()


def combo_row(win, form, f, k, label, options, tip=""):
    cb = QComboBox()
    for v in options:
        cb.addItem(CHOICE_TEXT.get(v, v), v)
    cb.setCurrentIndex(max(0, cb.findData(str(f["params"].get(k)))))
    cb.setToolTip(tip)
    cb.activated.connect(lambda _i: cb.currentData() != str(f["params"].get(k)) and set_params(win, f, **{k: cb.currentData()}))
    K.tame_combo(cb, 12)
    form.addRow(label, cb)
    return cb


def param_rows(win, form, f, defs):
    """The boxes of a list of parameters (partgen's (key, label, default, kind, tip))."""
    for k, label, _d, t, tip in defs:
        if t.startswith("choice"):
            opts = t.split(":")[1].split("|")
            combo_row(win, form, f, k, label, opts, tip)
        else:
            e = win.expr_edit(form, label, f, k, store=f["params"], kind="length" if t == "length" else "number")
            e.setToolTip(tip + "\n" + e.toolTip())


# ------------------------------------------------------------------------------------------- read-outs
def fill_rows(lay, rows):
    while lay.rowCount():
        lay.removeRow(0)
    for lab, txt in rows:
        v = QLabel(txt)
        v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addRow(lab, v)


def gear_rows(win, f):
    v = partgen.numbers(kind_of(f), f.get("params") or {}, win.doc.num)
    return partgen.readouts(kind_of(f), v), partgen.warnings(kind_of(f), v)


# ------------------------------------------------------------------------------------------- the panel
def switch_kind(win, f, kind):
    """The part type was changed (only while the part is new): each type keeps what was typed while the panel is open."""
    old = kind_of(f)
    if kind == old:
        return
    win.snapshot()
    stash = win.__dict__.setdefault("pg_raw", {}).setdefault(f["id"], {})
    stash[old] = dict(f.get("params") or {})
    m = re.fullmatch(re.escape(old.replace(" ", "-")) + r"(\d+)", f.get("name") or "")
    f["gen"] = kind
    f["params"] = dict(stash.get(kind) or partgen.defaults(kind))
    if m:
        f["name"] = kind.replace(" ", "-") + m.group(1)
    win.pg = None
    win.update_all()


def panel(win, form, f):
    if f.get("gen") in partgen.MOVED:
        return moved_panel(win, form, f)
    kind = kind_of(f)
    raw_of(f)
    place_of(f)
    new = win.created_new == f["id"]
    win.pg_upd = None
    # ---- the part type
    cb = QComboBox()
    group = None
    for name, spec in partgen.PART_TYPES.items():
        if spec["group"] != group:
            group = spec["group"]
            cb.addItem(group)
            cb.model().item(cb.count() - 1).setEnabled(False)
        cb.addItem("   " + name, name)
        if name == kind:
            cb.setCurrentIndex(cb.count() - 1)
    cb.setEnabled(new)
    cb.setToolTip("What to make.  A part keeps its type; to make another type, add a new part." if not new else "What to make")
    cb.activated.connect(lambda _i: cb.currentData() and switch_kind(win, f, cb.currentData()))
    form.addRow("Part type", cb)
    if new:
        b = QPushButton("Gear systems...")
        b.setToolTip("A gear train or a planetary set: works out the gears together and opens each one as a part (a new tab each).")
        b.clicked.connect(lambda: open_systems(win, f))
        form.addRow(b)
    gear_panel(win, form, f, kind)


def moved_panel(win, form, f):
    """A feature of an older file: the part type it holds is now made by another add-on.  The part is built as it always was (the feature adds nothing to it)."""
    where = partgen.MOVED[f["gen"]]
    win.pg_upd = None
    form.addRow("Part type", QLabel(f["gen"]))
    note = QLabel(f"The {f['gen'].lower()} is not made in the Part Generator any more: it is made in the {where} add-on, which takes a part or an assembly and gives back an assembly "
                  f"with the mesh in it.\n\nThis feature adds nothing to the part.  Its settings stay in the file; you can delete it.")
    note.setWordWrap(True)
    form.addRow(note)


def open_systems(win, f):
    import partgen_dialog
    dlg = partgen_dialog.GearSystemsDialog(win.doc, win)
    dlg.exec()
    if dlg.systems_done:                                # the parts are open in their own tabs: this empty one goes
        win.pm_cancel()


def gear_panel(win, form, f, kind):
    main, adv = partgen.param_defs(kind)
    s1, f1 = section(kind, "1")
    param_rows(win, f1, f, main)
    form.addRow(s1)
    raw = f["params"]
    s2, f2 = section("Advanced", None, open_=any(str(raw.get(k, dd)) != str(dd) for k, _l, dd, _t, _tip in adv))
    param_rows(win, f2, f, adv)
    form.addRow(s2)
    s3, f3 = section("Placement", None, open_=False)
    pl = place_of(f)
    cb = QComboBox()
    for v in ("Top", "Front", "Right"):
        cb.addItem(CHOICE_TEXT[v], v)
    cb.setCurrentIndex(max(0, cb.findData(pl.get("plane", "Top"))))
    cb.activated.connect(lambda _i: cb.currentData() != pl.get("plane") and (win.snapshot(), pl.__setitem__("plane", cb.currentData()), win.update_all()))
    f3.addRow("Axis along", cb)
    for k, label, _d in partgen.PLACEMENT[1:]:
        win.expr_edit(f3, label, f, k, store=pl, kind="length")
    form.addRow(s3)
    s4, f4 = section("Calculated", None)
    form.addRow(s4)
    msg = QLabel("")
    msg.setWordWrap(True)
    form.addRow(msg)

    def upd():
        st = win.doc.status.get(f["id"], "")
        try:
            rows, warns = gear_rows(win, f)
        except Exception as ex:
            rows, warns = [], [str(ex) or type(ex).__name__]
        fill_rows(f4, rows)
        msg.setStyleSheet(f"color:{K.BAD};" if st.startswith("error") else f"color:{K.WARN};")
        msg.setText(st[7:] if st.startswith("error") else "\n".join(warns))
    upd()
    win.pg_upd = upd
