"""
ui_kit.py - small building blocks every window of the program and of its add-ons can share, so they look and behave like one program.

    fit_panel(split, panel, content)      a side panel opens as wide as its contents need - nothing cut off, no sideways scroll bar
    fit_dock(window, dock, content)       the same for a dock panel;   tame_combo(combo)  a long drop-down that does not force the panel wide
    EmptyState(title, text, actions)      what a view shows while there is nothing in it yet: what this is for, and the buttons to begin
    Section(kind, n, title)               a numbered, foldable block of a side panel (the look of the simulation panels), fold remembered
    StepRibbon / StepStack / StepPage     a ribbon of the steps of a piece of work, in the order they are done; a click shows only that step's panel
    top_bar(window, bar)                  the bar on top of a QMainWindow-based tab (its menu bar is hidden, never deleted)
    StatusLine()                          one quiet line for "what just happened" at the bottom of a tab
    kind_chip(text)                       a small coloured label that says what kind of document this is
    primary(button) / quiet(button)       the two button weights: the one action that moves the work on, and everything else
    note(text)                            a grey, wrapping note under a control
    QuickBlock(owner, row=False)          the fixed block of a program: Save ▾ (Save, Save As..., Save All), Undo, Redo, the stoplight (Update) and a gear ▾ (Settings, Units,
                                          Add-ons).  In a ribbon: 2 columns x 3 rows with a tall light, drawn at the left of every ribbon page (BlockRibbon);
                                          row=True: one row, for a program with a strip on top (the Workbench).  (BLK-1)
    BlockRibbon                           a QTabWidget (the ribbon pages with the tab row under them) with a QuickBlock over the left of its pages; every call of a QTabWidget works

Colours are the ones of the program's theme (pm_app.THEME); nothing here knows about any add-on.
"""
from PyQt6.QtCore import QEvent, QObject, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import (QApplication, QComboBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QStackedWidget, QStyle,
                             QTabWidget, QToolBar, QToolButton, QToolTip, QVBoxLayout, QWidget)

INK = "#1f2a3c"
MUTED = "#6a7790"
FAINT = "#9aa3b2"
LINE = "#d5dbe6"
BG = "#f3f5f9"
ACCENT = "#2b7de9"
ACCENT_DARK = "#1a56c4"
TEAL = "#0e7f86"
WARN = "#a05000"
BAD = "#b00020"
GOOD = "#2e7d32"

PRIMARY_QSS = (f"QPushButton {{ background:{TEAL}; color:white; font-weight:600; border:none; border-radius:6px; padding:7px 16px; }}"
               "QPushButton:hover { background:#12949c; } QPushButton:pressed { background:#0b6a70; }"
               "QPushButton:disabled { background:#b9c4cc; color:#eef2f4; }")


def primary(b):
    """The one button of a panel that moves the work on (Solve, Run, Start training): teal, bold."""
    b.setStyleSheet(PRIMARY_QSS)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def note(text, color=MUTED):
    lb = QLabel(text)
    lb.setWordWrap(True)
    lb.setStyleSheet(f"color:{color}; font-size:11px;")
    return lb


def kind_chip(text, color="#7c4dcc"):
    """A small rounded label ("1D FEA", "Study") in the colour of that family of documents."""
    lb = QLabel(text)
    lb.setStyleSheet(f"background:{color}; color:white; font-weight:600; font-size:11px; border-radius:9px; padding:2px 9px;")
    lb.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    return lb


def content_width(content):
    """The width a scrolled panel needs so that its contents are shown whole, with room for the vertical scroll bar."""
    try:
        content.ensurePolished()
        if content.layout() is not None:
            content.layout().activate()
        w = max(content.minimumSizeHint().width(), content.layout().minimumSize().width() if content.layout() is not None else 0)
    except RuntimeError:
        return 0
    bar = QApplication.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent) if QApplication.instance() else 16
    return w + bar + 6


class _Fitter(QObject):
    """Keeps a side panel at least as wide as its contents need.  It sets the width when the tab is built and widens the panel when the
    contents grow later (a longer label after an import, a section that is unfolded) - but never after the user dragged the divider, and it
    never makes the panel narrower: what the user sized stays."""
    def __init__(self, content, lo, hi, get_w, set_w, moved_signal=None):
        super().__init__(content)
        self.content, self.lo, self.hi, self.get_w, self.set_w = content, lo, hi, get_w, set_w
        self.user = False
        self.busy = False
        if moved_signal is not None:
            moved_signal.connect(self.dragged)
        content.installEventFilter(self)

    def dragged(self, *_a):
        if not self.busy:
            self.user = True

    def want(self):
        return max(self.lo, min(self.hi, content_width(self.content)))

    def apply(self, grow_only=False):
        if self.busy:
            return
        self.busy = True
        try:
            w = self.want()
            if not grow_only or (not self.user and w > self.get_w() + 1):
                self.set_w(w)
        except RuntimeError:
            pass                                              # the tab was closed before the first layout
        finally:
            self.busy = False

    def eventFilter(self, obj, ev):
        if obj is self.content and ev.type() == QEvent.Type.LayoutRequest:
            QTimer.singleShot(0, lambda: self.apply(grow_only=True))
        return False


def fit_panel(split, panel, content, lo=340, hi=640, index=0):
    """Makes the side panel `panel` (pane `index` of the splitter) as wide as `content` needs, between `lo` and `hi` pixels; the rest of the
    splitter gets what is left.  Set when the tab is built, again when it is first laid out (fonts and styles are known then), and widened
    when the contents grow - until the user drags the divider, which then stays where they put it.  The width is not remembered."""
    def get_w():
        sizes = split.sizes()
        return sizes[index] if index < len(sizes) else 10 ** 6            # (the panel was taken out of the splitter by another window that shows it: nothing to widen here)

    def set_w(want):
        sizes = split.sizes()
        n = split.count()
        if n <= index:
            return
        others = [i for i in range(n) if i != index]
        total = sum(sizes)
        new = [0] * n
        new[index] = want
        if total <= 0:                                        # not laid out yet: the panel gets its width, the view gets the rest
            for i in others:
                new[i] = 1000
        else:
            rest = max(200, total - want)
            had = sum(sizes[i] for i in others)
            for i in others:
                new[i] = int(rest * sizes[i] / had) if had > 0 else rest // max(1, len(others))
        split.setSizes(new)
        panel.fitted_w = want
    f = _Fitter(content, lo, hi, get_w, set_w, split.splitterMoved)
    panel.fitter = f
    f.apply()
    QTimer.singleShot(0, f.apply)
    return panel


def fit_dock(window, dock, content, lo=340, hi=640):
    """The same for a panel that is a dock of a QMainWindow (the Visualize properties): as wide as its contents need."""
    def set_w(want):
        dock.setMinimumWidth(min(want, lo))
        window.resizeDocks([dock], [want], Qt.Orientation.Horizontal)
        dock.fitted_w = want
    f = _Fitter(content, lo, hi, lambda: dock.width(), set_w)
    dock.fitter = f
    f.apply()
    QTimer.singleShot(0, f.apply)
    return dock


def tame_combo(combo, chars=16):
    """A drop-down with long entries no longer forces its panel wide: it asks for room for `chars` characters, shows the whole text in the
    list that drops down, and the whole current text as a tooltip."""
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(chars)
    combo.setMinimumWidth(combo.sizeHint().width())          # (Qt keeps the old, wide minimum otherwise: a layout would still give it the full width)
    try:
        combo.view().setTextElideMode(Qt.TextElideMode.ElideNone)
        combo.view().setMinimumWidth(combo.view().sizeHintForColumn(0) + 28)
    except Exception:
        pass
    combo.currentTextChanged.connect(lambda t, c=combo: c.setToolTip(t))
    combo.setToolTip(combo.currentText())
    return combo


class EmptyState(QWidget):
    """What a view shows while there is nothing in it: a title, one or two plain sentences, and the buttons that begin the work.
    actions: [(text, fn)] - the first one is the main action."""
    def __init__(self, title, text="", actions=(), parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(8)
        self.title = QLabel(title)
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setWordWrap(True)
        self.title.setStyleSheet(f"font-size:15px; font-weight:600; color:{INK};")
        lay.addWidget(self.title)
        self.text = QLabel(text)
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text.setWordWrap(True)
        self.text.setFixedWidth(460)                          # a wrapping label needs its width said, or the centred layout makes it a narrow column
        self.text.setStyleSheet(f"color:{MUTED};")
        self.text.setVisible(bool(text))
        lay.addWidget(self.text, 0, Qt.AlignmentFlag.AlignHCenter)
        row = QHBoxLayout()
        row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.buttons = []
        for i, (label, fn) in enumerate(actions):
            b = QPushButton(label)
            b.clicked.connect(lambda _c=False, f=fn: f())
            if i == 0:
                primary(b)
            row.addWidget(b)
            self.buttons.append(b)
        if actions:
            lay.addSpacing(6)
            lay.addLayout(row)

    def set_text(self, title=None, text=None):
        if title is not None:
            self.title.setText(title)
        if text is not None:
            self.text.setText(text)
            self.text.setVisible(bool(text))


class StatusLine(QLabel):
    """One line at the bottom of a tab for what just happened.  say(text) shows it; say(text, "warn" / "bad" / "good") colours it."""
    COLORS = {"": MUTED, "warn": WARN, "bad": BAD, "good": GOOD}

    def __init__(self, text=""):
        super().__init__(text)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setMinimumWidth(40)                              # a long message never widens the window: it is cut with "..." and shown whole on hover
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.full = text
        self.say(text)

    def say(self, text, level=""):
        self.full = text or ""
        self.setStyleSheet(f"color:{self.COLORS.get(level, MUTED)}; padding:2px 6px;")
        self.setToolTip(self.full)
        self.elide()

    def setText(self, text):                                  # used like a plain label: the whole text is kept, the line shows what fits
        self.say(text)

    def text(self):
        return self.full

    def elide(self):
        fm = self.fontMetrics()
        QLabel.setText(self, fm.elidedText(self.full.replace("\n", "  "), Qt.TextElideMode.ElideRight, max(40, self.width() - 12)))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.elide()


# ---------------------------------------------------------------- numbered, foldable sections of a side panel
PANEL_STATE = "panels.json"
_panel_state = None


def _panels():
    global _panel_state
    if _panel_state is None:
        _panel_state = {}
        try:
            import json
            import os
            import paths
            with open(os.path.join(paths.user_dir(), PANEL_STATE), encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                _panel_state = d
        except (OSError, ValueError, ImportError):
            pass
    return _panel_state


def _remember_panel(key, value):
    st = _panels()
    st[key] = bool(value)
    try:
        import json
        import os
        import paths
        with open(os.path.join(paths.user_dir(), PANEL_STATE), "w", encoding="utf-8") as f:
            json.dump(st, f)
    except (OSError, ImportError):
        pass


class Section(QWidget):
    """A numbered block of a side panel, the same as in the simulation tabs: a heading that folds the block away (the fold is remembered),
    a one-line summary while it is folded, an optional "?" with a longer note.  Put the widgets into  .body  (a QVBoxLayout).
    kind: a name for the panel it belongs to (the key under which the fold is remembered)."""
    HEAD_QSS = ("QPushButton { text-align:left; border:none; border-bottom:1px solid #cfd6e0; padding:3px 2px; font-weight:bold; color:#16324f; }"
                "QPushButton:hover { background:#eef4f7; }")

    def __init__(self, kind, number, title, open_=True, help_text=None, summary=None):
        super().__init__()
        self.key = f"{kind}/{title}"
        self.title, self.number, self.summary = title, number, summary
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 2, 0, 2)
        outer.setSpacing(2)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        self.toggle = QPushButton()
        self.toggle.setCheckable(True)
        self.toggle.setFlat(True)
        self.toggle.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.toggle.setMinimumHeight(26)
        self.toggle.setStyleSheet(self.HEAD_QSS)
        head.addWidget(self.toggle, 1)
        self.help = None
        if help_text:
            self.help = QPushButton("?")
            self.help.setFixedSize(20, 20)
            self.help.setCursor(Qt.CursorShape.PointingHandCursor)
            self.help.setToolTip(help_text)
            self.help.setStyleSheet("QPushButton { border:1px solid #9aa9bb; border-radius:10px; color:#3d5a80; font-weight:bold; background:#ffffff; padding:0; }"
                                    "QPushButton:hover { background:#e6efff; }")
            self.help.clicked.connect(lambda: QToolTip.showText(self.help.mapToGlobal(self.help.rect().bottomLeft()), help_text, self.help))
            head.addWidget(self.help)
        outer.addLayout(head)
        self.sum_lbl = QLabel("")
        self.sum_lbl.setStyleSheet("color:#53647c; font-size:11px; padding-left:18px;")
        self.sum_lbl.setWordWrap(True)
        outer.addWidget(self.sum_lbl)
        self.frame = QWidget()
        self.body = QVBoxLayout(self.frame)
        self.body.setContentsMargins(6, 4, 4, 6)
        outer.addWidget(self.frame)
        self.toggle.toggled.connect(self.set_open)
        self.toggle.setChecked(bool(_panels().get(self.key, open_)))
        self.set_open(self.toggle.isChecked(), save=False)

    def set_open(self, on, save=True):
        self.frame.setVisible(on)
        num = f"{self.number}   " if self.number not in (None, "") else ""
        self.toggle.setText(f"{'▾' if on else '▸'}  {num}{self.title}")
        self.refresh_summary()
        if save:
            _remember_panel(self.key, on)

    def is_open(self):
        return self.toggle.isChecked()

    def refresh_summary(self):
        txt = ""
        if not self.is_open() and self.summary is not None:
            try:
                txt = self.summary() or ""
            except Exception:  # noqa: BLE001 - a summary must never break the panel
                txt = ""
        self.sum_lbl.setText(txt)
        self.sum_lbl.setVisible(bool(txt))


VIEW_BG = ("#f7f9fc", "#cfd9ea")                             # the 3D views of the program: bottom and top of the soft gradient


def view_background(plotter):
    """The background every 3D view of the program has (the Part and Assembly windows' soft gradient)."""
    try:
        plotter.set_background(VIEW_BG[0], top=VIEW_BG[1])
    except Exception:
        pass


BUTTON_QSS = ("QToolButton { background:#ffffff; border:1px solid #c8d0de; border-radius:5px; padding:4px 12px; }"
              "QToolButton:hover { background:#e6efff; border-color:#2b7de9; } QToolButton::menu-indicator { image:none; }")


def menu_button(tool_button):
    """A drop-down tool button that looks like the push buttons next to it (and shows one arrow, not two)."""
    tool_button.setStyleSheet(BUTTON_QSS)
    return tool_button


def top_bar(window, bar):
    """Puts `bar` (the chip + commands strip) at the top of a QMainWindow-based tab and hides the window's own menu bar.
    The menu bar is only hidden, never replaced: QMainWindow.setMenuWidget() would delete it, and with it the menus that the bar's drop-down
    buttons show.  Returns the (fixed) tool bar that holds the bar."""
    window.menuBar().hide()
    tb = QToolBar(window)
    tb.setObjectName("topbar")
    tb.setMovable(False)
    tb.setFloatable(False)
    tb.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
    tb.toggleViewAction().setEnabled(False)                   # it cannot be switched off from a right-click list
    tb.setStyleSheet("QToolBar#topbar { border:0; padding:0; spacing:0; background:transparent; }")
    bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    tb.addWidget(bar)
    window.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
    window.top_bar = tb
    return tb


def hline():
    ln = QFrame()
    ln.setFrameShape(QFrame.Shape.HLine)
    ln.setStyleSheet(f"color:{LINE};")
    return ln


# ---------------------------------------------------------------------------------------------- steps: a ribbon on top, one panel at a time
RIBBON_QSS = ("QToolButton { font-size:11px; padding:2px; border:1px solid transparent; border-radius:3px; }"
              "QToolButton:hover { background:#cfe3fb; } QToolButton:disabled { color:#999999; }"
              "QToolButton:checked { background:#cfe3fb; border:1px solid transparent; }")      # the step you are on: the ribbon's pressed tint
MODE_QSS = (f"QToolButton:checked {{ background:{TEAL}; color:white; border:1px solid {TEAL}; }}"
            "QToolButton:hover:!checked { background:#92c8c6; }")                      # a mode button lit: teal like the big action buttons
# The mark of a step is a thin line round its whole button.  A step with nothing in it has no mark at all (no line, never red):
#   "check" green  = done                "warn" yellow (AMBER) = started but not finished, or it carries a warning: take a look
#   "ask"   red    = a real error: something that was put in is wrong and cannot be built
# "bolt" (the step can be done now) is still worked out by the windows and kept on the button, but it is not drawn while SHOW_BOLT is False;
# switching it on draws it as an orange line (WARN), with nothing else to change.
AMBER = "#c27a00"                                           # the yellow of a step that asks for a look: the palette's amber hue (orange, WARN, is too near the red)
MARKS = {"check": GOOD, "ask": BAD, "warn": AMBER, "bolt": WARN}
SHOW_BOLT = False


def mark_colour(mark):
    """The colour of the line a step's mark draws round its button, or None when the mark is not drawn."""
    if mark == "bolt" and not SHOW_BOLT:
        return None
    return MARKS.get(mark)


class StepButton(QToolButton):
    """One step of a ribbon: an icon over its name and, when it has a mark, a thin green, yellow or red line round the button (mark_colour).  The step you are on has a faint tint.  (`number` is kept for old callers; steps are not numbered on the ribbon.)"""

    def __init__(self, key, text, number=None, icon=None, tip=""):
        super().__init__()
        self.key, self.number, self.mark = key, number, None
        self.setText(text)
        if icon is not None:
            self.setIcon(icon)
            self.setIconSize(QSize(36, 36))
            self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.setCheckable(True)
        self.setAutoRaise(True)
        self.setMinimumSize(74, 70)
        self.setToolTip(tip or text)
        self.setStyleSheet(RIBBON_QSS)

    def paintEvent(self, ev):
        super().paintEvent(ev)
        col = mark_colour(self.mark)
        if col is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(col), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 5, 5)


class StepRibbon(QFrame):
    """The ribbon of a piece of work: its steps left to right in the order they are done, each a button (icon over its name; look of the Part
    window's ribbon).  Exactly one is lit; `picked(key)` is sent when the user chooses one.  No arrows and no numbers between or on the steps
    (the order is the order left to right); StepRibbon(arrows=True) brings the small "then" arrows back.

        add(key, text, icon=None, tip="", number=None)      set_mark(key, "check" | "warn" | "ask" | "bolt" | None)   (a green line, a yellow one, a red one, an orange one that is held back)
        select(key)   current()   keys()   button(key)      set_step_visible(key, on)   set_step_enabled(key, on)   clear()
        add_gap()                                            a thin divider between groups of buttons
        add_mode(key, text, icon=None, tip="")               a button that is not a step but a way of looking (Previs / Preview): teal when lit,
                                                             `moded(key)` is sent on a click, set_mode_lit(key) lights one (the others go out)"""
    picked = pyqtSignal(str)
    moded = pyqtSignal(str)

    def __init__(self, parent=None, arrows=False):
        super().__init__(parent)
        self.arrows_on, self.modes = arrows, {}
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet(f"StepRibbon {{ background:{BG}; border-bottom:1px solid {LINE}; }}")
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(6, 2, 6, 2)
        self.lay.setSpacing(0)
        self.lay.addStretch(1)
        self.btns, self.arrows, self._cur = {}, {}, None

    def add(self, key, text, icon=None, tip="", number=None):
        b = StepButton(key, text, number, icon, tip)
        b.clicked.connect(lambda _c=False, k=key: self.select(k))
        if self.btns and self.arrows_on:
            ar = QLabel("\u203a")                                   # a small arrow: this step, then the next
            ar.setStyleSheet(f"color:{FAINT}; font-size:20px; padding:0 1px;")
            ar.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.lay.insertWidget(self.lay.count() - 1, ar)
            self.arrows[key] = ar
        self.lay.insertWidget(self.lay.count() - 1, b)
        self.btns[key] = b
        return b

    def add_gap(self):
        ln = QFrame()
        ln.setFrameShape(QFrame.Shape.VLine)
        ln.setStyleSheet(f"color:{LINE};")
        ln.setFixedWidth(14)
        self.lay.insertWidget(self.lay.count() - 1, ln)

    def add_mode(self, key, text, icon=None, tip=""):
        b = StepButton(key, text, None, icon, tip)
        b.setStyleSheet(RIBBON_QSS + MODE_QSS)
        b.clicked.connect(lambda _c=False, k=key: self.moded.emit(k))
        self.lay.insertWidget(self.lay.count() - 1, b)
        self.modes[key] = b
        return b

    def set_mode_lit(self, key):
        for k, b in self.modes.items():
            b.setChecked(k == key)

    def clear(self):
        """No step lit (the panel on show belongs to a mode button)."""
        for b in self.btns.values():
            b.setChecked(False)
        self._cur = None

    def keys(self):
        return list(self.btns)

    def button(self, key):
        return self.btns[key]

    def current(self):
        return self._cur

    def select(self, key, emit=True):
        if key not in self.btns:
            return
        self._cur = key
        for k, b in self.btns.items():
            b.setChecked(k == key)
        if emit:
            self.picked.emit(key)

    def set_mark(self, key, mark):
        b = self.btns.get(key)
        if b is not None and b.mark != mark:
            b.mark = mark
            b.update()

    def set_step_visible(self, key, on):
        b = self.btns.get(key)
        if b is None:
            return
        b.setVisible(on)
        if key in self.arrows:
            self.arrows[key].setVisible(on)
        shown = [k for k, x in self.btns.items() if not x.isHidden()]          # the first step shown has no arrow before it
        for k, ar in self.arrows.items():
            ar.setVisible(k in shown and shown.index(k) > 0)

    def set_step_enabled(self, key, on):
        b = self.btns.get(key)
        if b is not None:
            b.setEnabled(on)


class StepPage(QWidget):
    """The panel of one step: its name and a line on what it is for, then a form (.form, a QFormLayout; or add to .lay)."""

    def __init__(self, title, number=None, intro=""):
        super().__init__()
        self.title, self.number = title, number
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(10, 8, 8, 8)
        self.lay.setSpacing(6)
        self.head = QLabel(title)
        self.head.setStyleSheet(f"color:{INK}; font-size:14px; font-weight:700;")
        self.lay.addWidget(self.head)
        if intro:
            self.lay.addWidget(note(intro))
        self.lay.addWidget(hline())
        self.body = QWidget()
        self.form = QFormLayout(self.body)
        self.form.setContentsMargins(0, 2, 0, 6)
        self.lay.addWidget(self.body)
        self.lay.addStretch(1)


class Fold(QWidget):
    """A heading with an arrow that opens and closes a small form under it (.form, a QFormLayout).  `toggled(bool)` is sent when it opens or closes."""
    toggled = pyqtSignal(bool)

    def __init__(self, title, open_=False, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 2, 0, 0)
        v.setSpacing(2)
        self.btn = QToolButton()
        self.btn.setText(title)
        self.btn.setCheckable(True)
        self.btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn.setStyleSheet(f"QToolButton {{ border:none; font-weight:700; color:{INK}; padding:4px 0; }}")
        self.btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.body = QWidget()
        self.form = QFormLayout(self.body)
        self.form.setContentsMargins(0, 2, 0, 4)
        v.addWidget(self.btn)
        v.addWidget(self.body)
        self.btn.toggled.connect(self._on)
        self.btn.setChecked(open_)
        self._on(open_)

    def _on(self, on):
        self.btn.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.body.setVisible(on)
        self.toggled.emit(bool(on))

    def is_open(self):
        return self.btn.isChecked()

    def set_open(self, on):
        self.btn.setChecked(bool(on))


class StepStack(QStackedWidget):
    """The pages of a ribbon's steps, one visible at a time.  Its height is the height of the visible page (not of the tallest), its width the
    width of the widest page, so the panel does not jump in width from step to step."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pages = {}
        self.currentChanged.connect(self._sizes)

    def add_page(self, key, page):
        self.pages[key] = page
        self.addWidget(page)
        self._sizes()
        return page

    def show_key(self, key):
        if key in self.pages:
            self.setCurrentWidget(self.pages[key])

    def current_key(self):
        w = self.currentWidget()
        return next((k for k, p in self.pages.items() if p is w), None)

    def _sizes(self, *_a):
        cur = self.currentWidget()
        for w in self.pages.values():
            w.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred if w is cur else QSizePolicy.Policy.Ignored)
        self.updateGeometry()


# ---------------------------------------------------------------------------------------------- the fixed block of a program (BLK-1)
BLOCK_W = 88                                                                # the width a ribbon page leaves free at its left for the block
LAMPS = {"failed": "#d6453d", "stale": "#c27a00", "ok": "#1fb85a"}          # red / amber / green; "off": no lamp lit
LAMP_OFF = "#5f6b7a"
LIGHT_TEXT = {"ok": "Up to date", "stale": "Out of date: press to update", "failed": "The last update failed", "off": "Incomplete: something it needs is missing"}
ICON_BLUE = "#2d60c4"


def block_icon(kind, size=20):
    """The icons of the block, drawn here (no files): "save", "undo", "redo", "gear"."""
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = float(size)
    if kind == "save":
        p.setPen(QPen(QColor(ICON_BLUE), 1.4))
        p.setBrush(QColor("#cfe3fb"))
        body = QPainterPath()
        body.moveTo(2, 2)
        body.lineTo(s - 5, 2)
        body.lineTo(s - 2, 5)
        body.lineTo(s - 2, s - 2)
        body.lineTo(2, s - 2)
        body.closeSubpath()
        p.drawPath(body)
        p.setBrush(QColor(ICON_BLUE))
        p.drawRect(QRectF(5.5, 2, s - 11, 5.5))
        p.setBrush(QColor("#ffffff"))
        p.drawRect(QRectF(5, s - 9.5, s - 10, 7.5))
    elif kind in ("undo", "redo"):
        if kind == "redo":
            p.translate(s, 0)
            p.scale(-1, 1)
        pen = QPen(QColor("#2f6fed"), 2.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        path.moveTo(s - 4, s - 4)
        path.cubicTo(s - 3, 8.5, s - 8, 6.5, 8, 6.5)
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#2f6fed"))
        p.drawPolygon(QPolygonF([_pt(2.5, 6.5), _pt(9.5, 1.5), _pt(9.5, 11.5)]))
    elif kind == "gear":
        import math
        cx = cy = s / 2
        path = QPainterPath()
        pts = []
        for k in range(8):
            a = k * math.pi / 4
            for da, r in ((-0.30, 6.2), (-0.17, 9.0), (0.17, 9.0), (0.30, 6.2)):
                pts.append(_pt(cx + r * math.cos(a + da), cy + r * math.sin(a + da)))
        path.addPolygon(QPolygonF(pts))
        path.closeSubpath()
        p.setPen(QPen(QColor("#555f6c"), 0.8))
        p.setBrush(QColor("#808a9c"))
        p.drawPath(path)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.setBrush(Qt.GlobalColor.black)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(_pt(cx, cy), 3.0, 3.0)
    p.end()
    return QIcon(pm)


def _pt(x, y):
    from PyQt6.QtCore import QPointF
    return QPointF(x, y)


class Stoplight(QToolButton):
    """A traffic light as a button: set_state("ok" green | "stale" amber | "failed" red | "off" no lamp), a click is the Update of the program."""

    def __init__(self, parent=None, size=(26, 52)):
        super().__init__(parent)
        self.state = "off"
        self.setFixedSize(*size)
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_state("off")

    def set_state(self, state, tip=None):
        state = state if state in ("ok", "stale", "failed") else "off"
        self.state = state
        self.setToolTip(tip or LIGHT_TEXT[state])
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        hw = float(min(w - 4, 22))                                           # the housing: as wide as the button allows, no wider than 22
        housing = QRectF((w - hw) / 2, 1.5, hw, h - 3)
        hover = self.underMouse() and self.isEnabled()
        p.setPen(QPen(QColor("#10204d" if not hover else "#2f6fed"), 1.2))
        p.setBrush(QColor("#10204d"))
        p.drawRoundedRect(housing, 5, 5)
        d = min(hw - 6, (h - 3 - 6) / 3.0 - 1.5)
        cx = w / 2
        gap = ((h - 3) - 3 * d) / 4.0
        for i, name in enumerate(("failed", "stale", "ok")):
            cy = 1.5 + gap * (i + 1) + d * i + d / 2
            lit = self.state == name
            if lit:
                glow = QColor(LAMPS[name])
                glow.setAlpha(70)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(glow)
                p.drawEllipse(_pt(cx, cy), d / 2 + 2.2, d / 2 + 2.2)
            p.setPen(QPen(QColor("#10204d"), 0.8))
            p.setBrush(QColor(LAMPS[name] if lit else LAMP_OFF))
            p.drawEllipse(_pt(cx, cy), d / 2, d / 2)
        p.end()


class QuickBlock(QWidget):
    """The fixed block of a program.  `owner` is the window (a Part, an Assembly, the Workbench ...); the block asks it, and the program window it sits in, to do the work:

        Save ▾         the button saves (the owner's own Save), the arrow lists Save / Save As... / Save All
        Undo, Redo     the owner's do_undo / do_redo (greyed when it has none)
        stoplight      owner.block_update() (Update: Rebuild in a standalone Part or Assembly, Update Project in the Workbench ...), coloured by owner.block_light()
        gear ▾         Settings... / Units... / Add-ons... of the program window

    The owner calls refresh() whenever something it shows changed (its light, what can be saved or undone).  Parts the owner has no use for (undo=False) are left out."""

    def __init__(self, owner, row=False, undo=True):
        super().__init__()
        self.owner, self.row, self.has_undo = owner, bool(row), bool(undo)
        self.setObjectName("quickBlock")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("#quickBlock { background:transparent; }"
                           "#quickBlock QToolButton { border:1px solid transparent; border-radius:4px; background:transparent; padding:0; }"
                           "#quickBlock QToolButton:hover:enabled { background:#cfe3fb; border-color:#9bb8f2; }"
                           "#quickBlock QToolButton:pressed { background:#cfe3fb; }"
                           "#quickBlock QToolButton::menu-button { width:11px; border-left:1px solid transparent; }"
                           "#quickBlock QToolButton::menu-indicator { image:none; }")
        self.save_btn = self._button("save", "Save (Ctrl+S): the arrow offers Save As... and Save All", (46, 25))
        self.save_btn.setStyleSheet("QToolButton { border:1px solid #cbd3e0; border-radius:4px; background:#ffffff; } QToolButton:hover:enabled { background:#cfe3fb; border-color:#2f6fed; }"
                                    "QToolButton::menu-indicator { image:none; } QToolButton::menu-button { width:11px; border:none; }")
        self.save_btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        sm = QMenu(self.save_btn)
        self.act_save = self._act(sm, "Save\tCtrl+S", lambda: self.run("save"))
        self.act_save_as = self._act(sm, "Save As...\tCtrl+Shift+S", lambda: self.run("save_as"))
        self.act_save_all = self._act(sm, "Save All\tCtrl+Alt+S", lambda: self.run("save_all"))
        self.save_btn.setMenu(sm)
        self.save_btn.clicked.connect(lambda _c=False: self.run("save"))
        self.undo_btn = self._button("undo", "Undo (Ctrl+Z)", (46, 25))
        self.redo_btn = self._button("redo", "Redo (Ctrl+Y)", (46, 25))
        self.undo_btn.clicked.connect(lambda _c=False: self.run("undo"))
        self.redo_btn.clicked.connect(lambda _c=False: self.run("redo"))
        self.light = Stoplight(size=(26, 36) if self.row else (30, 52))
        self.light.clicked.connect(lambda _c=False: self.run("update"))
        self.gear_btn = self._button("gear", "Settings, Units and Add-ons", (46, 25))
        self.gear_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        gm = QMenu(self.gear_btn)
        self.act_settings = self._act(gm, "Settings...", lambda: self.run("settings"))
        self.act_units = self._act(gm, "Units...", lambda: self.run("units"))
        self.act_addons = self._act(gm, "Add-ons...", lambda: self.run("addons"))
        self.gear_btn.setMenu(gm)
        self.gear_btn.setStyleSheet("QToolButton::menu-indicator { image:none; }")
        if self.row:
            lay = QHBoxLayout(self)
            lay.setContentsMargins(4, 0, 4, 0)
            lay.setSpacing(2)
            lay.addWidget(self.save_btn)
            lay.addWidget(self.light)
            lay.addWidget(self.gear_btn)
            if not self.has_undo:
                self.undo_btn.hide()
                self.redo_btn.hide()
            else:
                lay.insertWidget(1, self.undo_btn)
                lay.insertWidget(2, self.redo_btn)
        else:
            g = QGridLayout(self)
            g.setContentsMargins(4, 2, 2, 2)
            g.setHorizontalSpacing(2)
            g.setVerticalSpacing(1)
            g.addWidget(self.save_btn, 0, 0)
            g.addWidget(self.undo_btn, 1, 0)
            g.addWidget(self.redo_btn, 2, 0)
            g.addWidget(self.light, 0, 1, 2, 1, Qt.AlignmentFlag.AlignCenter)
            g.addWidget(self.gear_btn, 2, 1)
            g.setColumnMinimumWidth(1, 32)
            self.setFixedWidth(BLOCK_W)
        self.refresh()

    def _button(self, kind, tip, size):
        b = QToolButton()
        b.setIcon(block_icon(kind))
        b.setIconSize(QSize(18, 18))
        b.setFixedSize(*size) if not self.row else b.setFixedSize(size[0] - 4, size[1])
        b.setToolTip(tip)
        b.setAutoRaise(True)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return b

    @staticmethod
    def _act(menu, text, fn):
        a = QAction(text, menu)
        a.triggered.connect(lambda _c=False, f=fn: f())
        menu.addAction(a)
        return a

    # ------------------------------------------------------------------ what a click does
    def shell(self):
        """The program window this block sits in (None in a window with no shell, as a test makes one)."""
        w = self.owner.window() if self.owner is not None else None
        return w if w is not None and hasattr(w, "save_now") and hasattr(w, "acts") else None

    def run(self, what):
        o, sh = self.owner, self.shell()
        if what == "save":
            return sh.save_now() if sh is not None else (o.save() if callable(getattr(o, "save", None)) else None)
        if what == "save_as":
            return sh.save_now(True) if sh is not None else (o.save(True) if callable(getattr(o, "save", None)) else None)
        if what == "save_all":
            return sh.save_all() if sh is not None else None
        if what == "undo":
            return o.do_undo() if callable(getattr(o, "do_undo", None)) else None
        if what == "redo":
            return o.do_redo() if callable(getattr(o, "do_redo", None)) else None
        if what == "update":
            r = o.block_update() if callable(getattr(o, "block_update", None)) else None
            self.refresh()
            return r
        if sh is not None:
            return {"settings": sh.settings_dialog, "units": sh.units_dialog, "addons": sh.addons_dialog}[what]()
        return None

    def refresh(self):
        """The light and the greyed buttons follow the owner (its block_light() -> (state, text), what it can save and undo)."""
        o = self.owner
        can = getattr(o, "block_can_save", None)                              # (the window's block asks what the tab on screen can save)
        can_save = bool(can()) if callable(can) else (callable(getattr(o, "save", None)) or self.shell() is not None)
        self.save_btn.setEnabled(bool(can_save))
        self.act_save.setEnabled(bool(can_save))
        self.act_save_as.setEnabled(bool(can_save))
        self.undo_btn.setEnabled(callable(getattr(o, "do_undo", None)))
        self.redo_btn.setEnabled(callable(getattr(o, "do_redo", None)))
        state, tip = ("off", None)
        fn = getattr(o, "block_light", None)
        if callable(fn):
            try:
                state, tip = fn()
            except Exception:                                                # noqa: BLE001 (a light must never break the window)
                state, tip = "off", None
        self.light.set_state(state, tip)
        self.light.setEnabled(callable(getattr(o, "block_update", None)))
        shows = getattr(o, "block_has_light", None)
        if callable(shows):
            self.light.setVisible(bool(shows()))                              # (a tab with no light of its own: no light in the window's block)


def label_width(button, text):
    """The width a ribbon button needs for its longest label line (so a label is never elided: "Cons...tion"); never below the usual 66 px."""
    return max(66, max((button.fontMetrics().horizontalAdvance(t) for t in (text or "").split("\n")), default=0) + 8)


class FitRibbon(QTabWidget):
    """A ribbon (tabs under big buttons) whose page may be wider than the window.  The page then has a scroll bar under its buttons; it used to take its room from them,
    so the second line of every label was cut off (the Part's Sketch page is about 1560 px wide: a 1366 or 1536 px screen).  The ribbon is taller by the bar while ANY of its
    pages needs one, and keeps its height otherwise (AUD-4).  The height follows the window's width only, never the page on show: a ribbon whose height changed with its
    page made the view under it jump by a few pixels at every click on a tab (and a drag that was under way moved).  The window gives the height with setFixedHeight as before."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.base_h = None
        self.currentChanged.connect(lambda _i: QTimer.singleShot(0, self.fit_height))

    def setFixedHeight(self, h):
        self.base_h = h
        super().setFixedHeight(h)

    def needs_bar(self):
        """True when one of the pages is wider than the room it has (what its own minimum size says, so a page not on show counts too)."""
        cur = self.currentWidget()
        vp = self.width() - 2                                      # (the room of a page; its own viewport is not laid out yet when the window is first shown)
        for i in range(self.count()):
            pg = self.widget(i)
            inner = pg.widget() if hasattr(pg, "widget") else None
            if inner is not None and inner.minimumSizeHint().width() > vp:
                return True
        sb = cur.horizontalScrollBar() if hasattr(cur, "horizontalScrollBar") else None
        return bool(sb is not None and sb.maximum() > 0)

    def fit_height(self):
        if self.base_h is None:
            return
        cur = self.currentWidget()
        sb = cur.horizontalScrollBar() if hasattr(cur, "horizontalScrollBar") else None
        extra = (sb.sizeHint().height() if sb is not None else 14) if self.needs_bar() else 0
        if self.height() != self.base_h + extra:
            super().setFixedHeight(self.base_h + extra)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.fit_height()                                          # (at once: the height is settled before the first paint, so the view under the ribbon does not move afterwards)

    def showEvent(self, ev):
        super().showEvent(ev)
        self.fit_height()


class BlockRibbon(FitRibbon):
    """A ribbon with a QuickBlock over the left of its pages: the same block, in the same place, on every tab; the tab row stays full width under it.  Everything a QTabWidget does still works
    (addTab, setCurrentIndex ...), so the windows that drive their ribbon keep their calls; the pages leave BLOCK_W free at their left (ribbon_page(lead=...))."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.block = None

    def set_block(self, block):
        self.block = block
        block.setParent(self)
        block.show()
        self.place()

    def place(self):
        b = self.block
        if b is None:
            return
        tb = self.tabBar()
        south = self.tabPosition() == QTabWidget.TabPosition.South
        h = tb.y() if (south and tb.y() > 0) else max(0, self.height() - tb.height())
        b.setGeometry(0, 0, BLOCK_W if not b.row else b.sizeHint().width(), max(h, 40))
        b.raise_()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.place()

    def showEvent(self, ev):
        super().showEvent(ev)
        self.place()
        QTimer.singleShot(0, self.place)
