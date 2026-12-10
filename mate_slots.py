"""
mate_slots.py - the picks of the Mate panel: one labelled box per item a mate needs, and the one line that says what to do next.

    slots_for(type)          [(label, hint)] - one entry per pick the mate type needs, in the order the mate takes them (Symmetric: two items, then the mirror plane)
    SlotBox(k, label, text, hint, active)    one box: its label, the picked item (with a cross to drop it) or a hint while empty; click it to pick that one again
    PromptBar(text, step, tone)              the one-line prompt on top of the panel ("Pick the mirror plane", "3 of 3"); tone "done" is the green confirmation line

To change what a mate type asks for, edit SLOTS.  assembly.py draws the panel and keeps the picks (mate_sel: an item with "slot" = the box it fills).
Colours come from ui_kit (the program's theme); tints are worked out from them, not written down.
"""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

import ui_kit as K

_ANY = "click a face, edge or point"
_FLAT_EDGE = "click a flat face or straight edge"
_CURVED = "click a flat or curved face, or a straight edge"
_AXIS = "click a cylindrical face or a circular edge"
SLOTS = {
    None: [("First item", _ANY), ("Second item", _ANY)],
    "coincident": [("First item", _ANY), ("Second item", _ANY)],
    "parallel": [("First face or edge", _FLAT_EDGE), ("Second face or edge", _FLAT_EDGE)],
    "perpendicular": [("First face or edge", _FLAT_EDGE), ("Second face or edge", _FLAT_EDGE)],
    "tangent": [("First item", _CURVED), ("Second item", _CURVED)],
    "concentric": [("First cylinder or circle", _AXIS), ("Second cylinder or circle", _AXIS)],
    "lock": [("First component", "click a face of the component"), ("Second component", "click a face of the component")],
    "distance": [("First item", _ANY), ("Second item", _ANY)],
    "angle": [("First face or edge", _FLAT_EDGE), ("Second face or edge", _FLAT_EDGE)],
    "symmetric": [("First item", "click a point, flat face or edge"), ("Second item", "click a point, flat face or edge"),
                  ("Mirror plane", "click a plane or flat face")],
}


def slots_for(ty):
    return SLOTS.get(ty, SLOTS[None])


def tint(color, amount):
    """The colour mixed with white: amount 0 is white, 1 is the colour itself."""
    c = QColor(color)
    r, g, b = (round(255 - (255 - v) * amount) for v in (c.red(), c.green(), c.blue()))
    return QColor(r, g, b).name()


class PromptBar(QFrame):
    """One line on top of the panel: what to do next (and where in the picks it is), or - in the green tone - what just happened."""

    def __init__(self, text, step="", tone="prompt", parent=None):
        super().__init__(parent)
        self.setObjectName("promptbar")
        edge = K.GOOD if tone == "done" else K.TEAL
        self.setStyleSheet(f"QFrame#promptbar {{ background:{tint(edge, 0.12)}; border:none; border-left:3px solid {edge}; border-radius:3px; }}"
                           "QLabel { background:transparent; }")
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 7, 10, 7)
        self.text = QLabel(text)
        self.text.setWordWrap(True)
        self.text.setStyleSheet(f"color:{K.INK}; font-weight:600;")
        h.addWidget(self.text, 1)
        self.step = QLabel(step)
        self.step.setStyleSheet(f"color:{K.MUTED};")
        h.addWidget(self.step)
        self.step.setVisible(bool(step))
        self.tone = tone


class _Box(QFrame):
    clicked = pyqtSignal()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)


class SlotBox(QWidget):
    """One pick of a mate.  Empty: dashed, with a hint (teal and solid while it is the one waiting for a pick).  Filled: the item's name and a cross (self.drop) that drops it.
    Clicking the box makes it the one the next pick goes into."""
    picked = pyqtSignal(int)             # the box was clicked: pick this one again
    cleared = pyqtSignal(int)            # its cross was pressed

    def __init__(self, k, label, text="", hint="", active=False, parent=None):
        super().__init__(parent)
        self.k, self.label, self.text, self.hint, self.active = k, label, text, hint, active
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        self.caption = QLabel(label)
        self.caption.setStyleSheet(f"color:{K.MUTED}; font-size:11px;")
        v.addWidget(self.caption)
        self.frame = _Box()
        self.frame.setObjectName("slot")
        self.frame.setFixedHeight(32)
        self.frame.setCursor(Qt.CursorShape.PointingHandCursor)
        self.frame.setToolTip("Click to pick this one again" if text else "The next item you click goes here")
        if text:
            css = f"QFrame#slot {{ background:white; border:{2 if active else 1}px solid {K.TEAL if active else K.LINE}; border-radius:6px; }}"
        elif active:
            css = f"QFrame#slot {{ background:white; border:2px solid {K.TEAL}; border-radius:6px; }}"
        else:
            css = f"QFrame#slot {{ background:{tint(K.LINE, 0.35)}; border:1px dashed {K.FAINT}; border-radius:6px; }}"
        self.frame.setStyleSheet(css + " QLabel { background:transparent; }")
        h = QHBoxLayout(self.frame)
        h.setContentsMargins(10, 0, 6, 0)
        self.value = QLabel(text or hint)
        self.value.setStyleSheet(f"color:{K.INK};" if text else f"color:{K.TEAL if active else K.FAINT}; font-style:italic;")
        h.addWidget(self.value, 1)
        self.drop = None
        if text:
            self.drop = QToolButton()
            self.drop.setText("✕")
            self.drop.setToolTip("Drop this pick")
            self.drop.setCursor(Qt.CursorShape.PointingHandCursor)
            self.drop.setStyleSheet(f"QToolButton {{ border:none; color:{K.FAINT}; padding:2px 4px; }} QToolButton:hover {{ color:{K.BAD}; }}")
            self.drop.clicked.connect(lambda: self.cleared.emit(self.k))
            h.addWidget(self.drop)
        self.frame.clicked.connect(lambda: self.picked.emit(self.k))
        v.addWidget(self.frame)

    @property
    def filled(self):
        return bool(self.text)
