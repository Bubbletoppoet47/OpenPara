"""
sketch_text_ui.py - draws the Text side panel of a sketch (the Properties tab of the Part window), in the format of the Sketch Pattern and Offset Entities panels:
the prompt line with the step, the text, the font with Bold / Italic, the three size boxes, then either the place of the text (angle and centre) or - with
"Follow a curve" ticked - the curve, the side, whether the letters bend and the position along the curve; OK / Cancel (and Delete text for a text that exists).

    fill(app, ed)        put the panel into app.props_lay (app.clear_props() was called); the state is ed.tx, what to draw is ed.text_info()

It only draws.  What a click or a drag does is in sketch_text_panel.TextPanel (text_press, text_drag, text_ok ...); the letters are made by sketch_text.py.
"""
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QRadioButton, QToolButton, QWidget)

import mate_slots
import suggest
import ui_kit as K
import unitctl
from sketch_pattern_ui import _field

CURVE_HINT = "click an arc, a circle, a spline or a closed outline"


def _caption(lay, text):
    cap = QLabel(text)
    cap.setStyleSheet(f"color:{K.MUTED}; font-size:11px;")
    lay.addWidget(cap)


def fill(app, ed):
    """Draw the panel.  Returns the widgets worth testing: {"text", "font", "bold", "italic", "fields", "follow", "curve", "auto", "sides", "bend", "ok",
    "cancel", "delete", "error"}."""
    info = ed.text_info()
    out = {"text": None, "font": None, "bold": None, "italic": None, "fields": {}, "follow": None, "curve": None, "auto": None, "sides": {}, "bend": None,
           "ok": None, "cancel": None, "delete": None, "error": None, "note": None}
    if info is None:
        return out
    lay = app.props_lay
    lay.setSpacing(4)
    app.props_title.setText(info["title"])
    lay.addWidget(mate_slots.PromptBar(info["prompt"], info["step"]))
    err = QLabel(info["error"])
    err.setWordWrap(True)
    err.setStyleSheet(f"color:{K.BAD};")
    err.setVisible(bool(info["error"]))

    def typed_number(key):
        def go(text):
            ed.text_set(key, text)
            msg = ed.text_info()["error"] if ed.tx is not None else ""
            err.setText(msg)
            err.setVisible(bool(msg))
            out["ok"].setEnabled(ed.tx is not None and not msg)
        return go

    _caption(lay, "Text")
    te = QPlainTextEdit(info["text"])
    te.setFixedHeight(64)
    te.setToolTip("What the letters say. A new line starts a new line of text.")
    te.textChanged.connect(lambda: (ed.text_set("text", te.toPlainText()), out["ok"].setEnabled(ed.tx is not None and bool(ed.tx_rec()["text"].strip()))))
    lay.addWidget(te)
    out["text"] = te
    row = QHBoxLayout()
    row.setSpacing(4)
    fc = QComboBox()
    fc.addItems(info["families"])
    if info["font"] in info["families"]:
        fc.setCurrentText(info["font"])
    else:
        fc.insertItem(0, info["font"])
        fc.setCurrentIndex(0)
    fc.setToolTip("The font. Only the fonts installed on this computer are listed.")
    fc.currentTextChanged.connect(lambda t: ed.text_set("font", t))
    row.addWidget(fc, 1)
    for key, label, tip in (("bold", "B", "Bold"), ("italic", "I", "Italic")):
        b = QToolButton()
        b.setText(label)
        f = b.font()
        f.setBold(key == "bold")
        f.setItalic(key == "italic")
        b.setFont(f)
        b.setCheckable(True)
        b.setChecked(bool(info[key]))
        b.setToolTip(tip)
        b.toggled.connect(lambda on, k=key: ed.text_set(k, on))
        row.addWidget(b)
        out[key] = b
    rw = QWidget()
    rw.setLayout(row)
    lay.addWidget(rw)
    out["font"] = fc
    for key, label, tip in (("h", "Letter height (mm)", "Height of the capital letters"),
                            ("w", "Letter width (% of normal)", "100 = the font as it is; more = wider letters"),
                            ("sp", "Letter spacing (% of normal)", "100 = the font as it is; more = the letters further apart")):
        e = _field(lay, unitctl.label(label), str(info[key]))
        e.setToolTip(tip)
        if key == "h":
            suggest.attach(e, ed.suggest_names)
        e.textChanged.connect(typed_number(key))
        out["fields"][key] = e
    fol = QCheckBox("Follow a curve")
    fol.setChecked(bool(info["follow"]))
    fol.setToolTip("Put the letters along an arc, a circle, a spline or a closed outline instead of on a straight line")
    fol.toggled.connect(lambda on: ed.text_toggle("follow", on))
    lay.addWidget(fol)
    out["follow"] = fol
    if info["follow"]:
        box = mate_slots.SlotBox(0, "Curve to follow", info["curve"], CURVE_HINT, active=not info["curve"])
        box.cleared.connect(lambda _k: ed.text_drop_curve())
        lay.addWidget(box)
        out["curve"] = box
        au = QCheckBox("Auto closed loop")
        au.setChecked(bool(info["auto"]))
        au.setToolTip("Clicking one piece of a closed outline takes the whole outline. Shift+click takes just that piece.")
        au.toggled.connect(lambda on: ed.text_toggle("auto", on))
        lay.addWidget(au)
        out["auto"] = au
        row = QHBoxLayout()
        grp = QButtonGroup(app.props)
        for side, text in (("out", "Outside of the curve"), ("in", "Inside of the curve")):
            r = QRadioButton(text)
            r.setChecked(info["side"] == side)
            r.setToolTip("Tops of the letters away from the inside" if side == "out" else "Tops of the letters toward the inside")
            r.clicked.connect(lambda _c=False, s=side: ed.text_set("side", s))
            grp.addButton(r)
            row.addWidget(r)
            out["sides"][side] = r
        rw = QWidget()
        rw.setLayout(row)
        lay.addWidget(rw)
        bd = QCheckBox("Bend the letters with the curve")
        bd.setChecked(bool(info["bend"]))
        bd.setToolTip("Off: every letter keeps its shape and stands on the curve")
        bd.toggled.connect(lambda on: ed.text_set("bend", on))
        lay.addWidget(bd)
        out["bend"] = bd
        keys = (("pos", "Position along the curve (mm)", "Distance from the start of the curve to the middle of the text. Drag the letters to slide them."),)
    else:
        keys = (("ang", "Angle (°)", "Turn of the text about its centre. Drag the round handle above the text to turn it."),
                ("x", "Centre X (mm)", "Where the middle of the text is. Drag the letters to move them."),
                ("y", "Centre Y (mm)", "Where the middle of the text is. Drag the letters to move them."))
    for key, label, tip in keys:
        e = _field(lay, unitctl.label(label), str(info[key]))
        e.setToolTip(tip)
        e.textChanged.connect(typed_number(key))
        out["fields"][key] = e
    lay.addWidget(err)
    out["error"] = err
    note = QLabel(info["note"])
    note.setWordWrap(True)
    note.setStyleSheet(f"color:{K.MUTED};")
    note.setVisible(bool(info["note"]))
    lay.addWidget(note)
    out["note"] = note
    row = QHBoxLayout()
    row.setSpacing(4)
    buttons = [("✔  OK", ed.text_ok, "ok", "Keep the text in the sketch and close the panel."),
               ("✖  Cancel", ed.text_cancel, "cancel", "Close the panel; the sketch is as it was")]
    if not info["new"]:
        buttons.append(("Delete", ed.text_delete, "delete", "Remove this text from the sketch"))
    for text, fn, key, tip in buttons:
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
