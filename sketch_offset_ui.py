"""
sketch_offset_ui.py - draws the Offset Entities side panel of a sketch (the Properties tab of the Part window), in the format of the Sketch Pattern panel: the
prompt line with the step, a box for the entities to offset, the distance, three ticks, OK / Cancel.

    fill(app, ed)        put the panel into app.props_lay (app.clear_props() was called); the state is ed.off, what to draw is ed.offset_info()

It only draws.  What a click does is in sketch_offset_panel.OffsetPanel (offset_press, offset_ok ...); the offset itself is sketcher_offset.py.
"""
from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QWidget

import mate_slots
import suggest
import ui_kit as K
import unitctl
from sketch_pattern_ui import _field

ITEM_HINT = "click lines, arcs or circles, or drag a box"
TICKS = (("reverse", "Reverse direction", "Offset to the other side. Outward is the default (for an open line: to its left)."),
         ("both", "Both sides", "Make a copy on each side of the originals."),
         ("auto", "Auto closed loop", "Clicking one piece of a closed outline takes the whole outline. Shift+click takes just that piece."))


def fill(app, ed):
    """Draw the panel.  Returns the widgets worth testing: {"items", "dist", "ticks", "ok", "cancel", "error"}."""
    info = ed.offset_info()
    out = {"items": None, "dist": None, "ticks": {}, "ok": None, "cancel": None, "error": None}
    if info is None:
        return out
    lay = app.props_lay
    lay.setSpacing(4)
    app.props_title.setText(info["title"])
    lay.addWidget(mate_slots.PromptBar(info["prompt"], info["step"]))
    box = mate_slots.SlotBox(0, "Entities to offset", info["items"], ITEM_HINT, active=not info["items"])
    box.cleared.connect(lambda _k: ed.offset_drop_items())
    lay.addWidget(box)
    out["items"] = box
    err = QLabel(info["error"])
    err.setWordWrap(True)
    err.setStyleSheet(f"color:{K.BAD};")
    err.setVisible(bool(info["error"]))
    e = _field(lay, unitctl.label("Distance (mm)"), str(info["dist"]))
    suggest.attach(e, ed.suggest_names)
    e.setToolTip("A number, or a formula using the Globals, e.g.  Width/2")

    def typed(text):
        ed.offset_set(text)
        msg = ed.offset_info()["error"] if ed.off is not None else ""
        err.setText(msg)
        err.setVisible(bool(msg))
        out["ok"].setEnabled(ed.off is not None and bool(ed.off["items"]) and not msg)        # OK waits while a message is showing
    e.textChanged.connect(typed)
    e.returnPressed.connect(lambda: ed.offset_ok())
    out["dist"] = e
    for key, text, tip in TICKS:
        c = QCheckBox(text)
        c.setChecked(bool(info[key]))
        c.setToolTip(tip)
        c.toggled.connect(lambda on, k=key: ed.offset_toggle(k, on))
        lay.addWidget(c)
        out["ticks"][key] = c
    lay.addWidget(err)
    out["error"] = err
    row = QHBoxLayout()
    row.setSpacing(4)
    for text, fn, key, tip in (("✔  OK", ed.offset_ok, "ok", "Make the offset and close the panel. The copies stay held to the originals."),
                               ("✖  Cancel", ed.offset_cancel, "cancel", "Close the panel; nothing is offset")):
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
