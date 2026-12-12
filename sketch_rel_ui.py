"""
sketch_rel_ui.py - draws the Add Relation / Dimension side panel of a sketch (the Properties tab of the Part window) in the format of the Mate panel of an assembly:
the prompt line, one labelled box per pick, the value of a dimension, OK / Cancel / Clear picks, and the types as buttons with icons.

    fill(app, ed)        put the panel into app.props_lay (app.clear_props() was called); the state is ed.panel, what to draw is ed.panel_info()

It only draws.  What a click does is in SketchEditor (panel_pick, panel_ok ...) and the rules are in sketch_rel.py; the boxes and the prompt line are mate_slots.py's.
"""
from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton, QSizePolicy, QVBoxLayout, QWidget)

import mate_slots
import sketch_rel_icons
import suggest
import ui_kit as K

BTN_CSS = ("QPushButton { text-align:left; padding:4px 8px; border:1px solid #cfd6e0; border-radius:6px; background:white; } "
           "QPushButton:hover { background:#eef4f7; } QPushButton:checked { border:2px solid #0e7f86; background:#e6f3f4; }")


def fill(app, ed):
    """Draw the panel.  Returns the widgets worth testing: {"boxes", "ok", "cancel", "clear", "types", "value", "driven", "angle"}."""
    info = ed.panel_info()
    lay = app.props_lay
    out = {"boxes": [], "types": {}, "value": None, "driven": None, "angle": {}}
    if info is None:
        return out
    lay.setSpacing(4)
    app.props_title.setText(info["title"])
    if info["done"]:
        lay.addWidget(mate_slots.PromptBar("✔  " + info["done"], tone="done"))
    lay.addWidget(mate_slots.PromptBar(info["prompt"], info["step"]))
    for b in info["boxes"]:
        box = mate_slots.SlotBox(b["k"], b["label"], b["text"], b["hint"], active=b["active"])
        box.picked.connect(ed.panel_repick)
        box.cleared.connect(ed.panel_drop)
        lay.addWidget(box)
        out["boxes"].append(box)
    dim = info["dim"]
    if dim is not None:
        out.update(_dimension(lay, ed, dim))
    row = QHBoxLayout()
    row.setSpacing(4)
    tips = {"✔  OK": "Add this and keep picking. OK with nothing picked closes the panel.",
            "✖  Cancel": "Close the panel (what was already added stays).",
            "Clear picks": "Empty all the boxes"}
    for text, fn, key in (("✔  OK", ed.panel_ok, "ok"), ("✖  Cancel", ed.panel_cancel, "cancel"), ("Clear picks", ed.panel_clear, "clear")):
        b = QPushButton(text)
        b.setToolTip(tips[text])
        b.clicked.connect(lambda _c=False, f=fn: f())
        row.addWidget(b)
        out[key] = b
    w = QWidget()
    w.setLayout(row)
    lay.addWidget(w)
    out["ok"].setDefault(True)
    grid = QGridLayout()
    grid.setSpacing(4)
    grid.setContentsMargins(0, 2, 0, 0)
    grp = QButtonGroup(app.props)
    grp.setExclusive(True)
    for i, (t, name, tip) in enumerate(info["types"]):
        b = QPushButton("  " + name)
        b.setIcon(sketch_rel_icons.icon(t, 24))
        b.setIconSize(QSize(22, 22))
        b.setMinimumHeight(34)
        b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        b.setCheckable(True)
        b.setStyleSheet(BTN_CSS)
        b.setToolTip(tip)
        b.setChecked(info["type"] == t)
        b.clicked.connect(lambda _c=False, t=t: ed.panel_set_type(t))
        grp.addButton(b)
        grid.addWidget(b, i // 2, i % 2)
        out["types"][t] = b
    gw = QWidget()
    gw.setLayout(grid)
    lay.addWidget(gw)
    if info["type"] is not None:
        hint = QLabel(dict((t, tip) for t, _n, tip in info["types"])[info["type"]] + ".")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color:{K.MUTED};")
        lay.addWidget(hint)
    if info["error"]:
        er = QLabel(info["error"])
        er.setStyleSheet(f"color:{K.BAD};")
        er.setWordWrap(True)
        lay.addWidget(er)
    if info["note"]:
        nt = QLabel(info["note"])
        nt.setStyleSheet(f"color:{K.WARN};")
        nt.setWordWrap(True)
        lay.addWidget(nt)
    lay.addStretch(1)
    return out


def _dimension(lay, ed, dim):
    """The value of the dimension: what it measures now, the box (a number, a name, a formula such as Width/2), Driven, and for two crossing lines which angle."""
    out = {"value": None, "driven": None, "angle": {}}
    box = QWidget()
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 4, 0, 0)
    v.setSpacing(3)
    cap = QLabel(dim["label"])
    cap.setStyleSheet(f"color:{K.MUTED}; font-size:11px;")
    v.addWidget(cap)
    e = QLineEdit(dim["text"])
    e.setEnabled(dim["ready"])
    e.setPlaceholderText("pick the items to see its value" if not dim["ready"] else "")
    e.setToolTip("A number, a name for a new symbol, or a formula using the Globals, e.g.  Width/2.  Tick Driven to measure instead of drive.")
    if dim["ready"]:
        suggest.attach(e, ed.suggest_names)
        e.textChanged.connect(ed.panel_set_value)
        e.returnPressed.connect(ed.panel_ok)
    v.addWidget(e)
    out["value"] = e
    if dim["ready"] and dim["measured"]:
        m = QLabel(dim["measured"])
        m.setStyleSheet(f"color:{K.MUTED};")
        v.addWidget(m)
    cb = QCheckBox("Driven (measure only: it does not constrain the sketch)")
    cb.setToolTip("A driven dimension shows what the geometry measures. It never adds a constraint, so it cannot make the sketch redundant or conflicting.")
    cb.setChecked(dim["driven"])
    cb.setEnabled(dim["ready"])
    cb.toggled.connect(ed.panel_set_driven)
    v.addWidget(cb)
    out["driven"] = cb
    ang = dim["angle"]
    if ang is not None:
        q = QLabel("The two lines make two different angles. Which one?")
        q.setWordWrap(True)
        v.addWidget(q)
        grp = QButtonGroup(box)
        for kind, text in (("acute", f"Acute angle (less than 90°):   {ang['acute']:.4g}°"), ("obtuse", f"Obtuse angle (more than 90°):   {ang['obtuse']:.4g}°")):
            r = QRadioButton(text)
            r.setChecked(ang["kind"] == kind)
            r.clicked.connect(lambda _c=False, k=kind: ed.panel_set_angle(k))
            grp.addButton(r)
            v.addWidget(r)
            out["angle"][kind] = r
    lay.addWidget(box)
    return out
