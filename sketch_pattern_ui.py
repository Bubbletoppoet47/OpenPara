"""
sketch_pattern_ui.py - draws the Linear / Circular Sketch Pattern side panel of a sketch (the Properties tab of the Part window), in the format of the
Add Relation / Dimension panel: the prompt line with the step, a box for the items to copy, (circular) the centre as a point or the centroid of the items,
the numbers, OK / Cancel.

    fill(app, ed)        put the panel into app.props_lay (app.clear_props() was called); the state is ed.pat, what to draw is ed.pattern_info()

It only draws.  What a click does is in SketchEditor (pattern_press, pattern_ok ...); the copies are made by sk_tools.linear_pattern / circular_pattern.
"""
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton, QVBoxLayout, QWidget

import mate_slots
import suggest
import ui_kit as K

ITEM_HINT = "click lines, arcs or circles, or drag a box"
CENTRE_HINT = "click a point (the origin, a corner, a circle centre)"


def _field(lay, label, text):
    box = QWidget()
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 4, 0, 0)
    v.setSpacing(3)
    cap = QLabel(label)
    cap.setStyleSheet(f"color:{K.MUTED}; font-size:11px;")
    v.addWidget(cap)
    e = QLineEdit(text)
    v.addWidget(e)
    lay.addWidget(box)
    return e


def fill(app, ed):
    """Draw the panel.  Returns the widgets worth testing: {"items", "centre", "modes", "fields", "ok", "cancel", "error"}."""
    info = ed.pattern_info()
    out = {"items": None, "centre": None, "modes": {}, "fields": {}, "ok": None, "cancel": None, "error": None}
    if info is None:
        return out
    lay = app.props_lay
    lay.setSpacing(4)
    app.props_title.setText(info["title"])
    lay.addWidget(mate_slots.PromptBar(info["prompt"], info["step"]))
    box = mate_slots.SlotBox(0, "Items to copy", info["items"], ITEM_HINT, active=not info["items"])
    box.cleared.connect(lambda _k: ed.pattern_drop_items())
    lay.addWidget(box)
    out["items"] = box
    if info["circ"]:
        cap = QLabel("Centre of the turn")
        cap.setStyleSheet(f"color:{K.MUTED}; font-size:11px;")
        lay.addWidget(cap)
        row = QHBoxLayout()
        grp = QButtonGroup(app.props)
        for mode, text in (("point", "A point"), ("centroid", "Centroid of the items")):
            r = QRadioButton(text)
            r.setChecked(info["mode"] == mode)
            r.setToolTip("Turn about a point of the sketch" if mode == "point" else
                         "Turn about the average of the points of the items (a circle: its centre; a rectangle: its middle)")
            r.clicked.connect(lambda _c=False, m=mode: ed.pattern_set_mode(m))
            grp.addButton(r)
            row.addWidget(r)
            out["modes"][mode] = r
        rw = QWidget()
        rw.setLayout(row)
        lay.addWidget(rw)
        cb = mate_slots.SlotBox(1, "Centre point", info["centre"], CENTRE_HINT if info["mode"] == "point" else "",
                                active=info["mode"] == "point" and bool(info["items"]) and not info["centre"])
        cb.cleared.connect(lambda _k: ed.pattern_drop_centre())
        if info["mode"] == "centroid" and cb.drop is not None:
            cb.drop.hide()
        lay.addWidget(cb)
        out["centre"] = cb
    err = QLabel(info["error"])
    err.setWordWrap(True)
    err.setStyleSheet(f"color:{K.BAD};")
    err.setVisible(bool(info["error"]))
    for key, label in info["labels"]:
        e = _field(lay, label, str(info[key]))
        if key != "count":
            suggest.attach(e, ed.suggest_names)
        e.setToolTip("A whole number" if key == "count" else "A number, or a formula using the Globals, e.g.  Width/2")

        def typed(text, k=key):
            ed.pattern_set(k, text)
            msg = ed.pattern_info()["error"] if ed.pat is not None else ""
            err.setText(msg)
            err.setVisible(bool(msg))
            out["ok"].setEnabled(ed.pat is not None and ed.pattern_ready() and not msg)      # OK waits while a message is showing
        e.textChanged.connect(typed)
        e.returnPressed.connect(lambda: ed.pattern_ok())
        out["fields"][key] = e
    lay.addWidget(err)
    out["error"] = err
    row = QHBoxLayout()
    row.setSpacing(4)
    for text, fn, key, tip in (("✔  OK", ed.pattern_ok, "ok", "Make the copies and close the panel. They stay tied to the originals."),
                               ("✖  Cancel", ed.pattern_cancel, "cancel", "Close the panel; nothing is copied")):
        b = QPushButton(text)
        b.setToolTip(tip)
        b.clicked.connect(lambda _c=False, f=fn: f())
        row.addWidget(b)
        out[key] = b
    out["ok"].setEnabled(bool(info["ready"]) and not info["error"])
    out["ok"].setDefault(True)
    w = QWidget()
    w.setLayout(row)
    lay.addWidget(w)
    lay.addStretch(1)
    return out
