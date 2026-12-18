"""tutorial_window.py - the Tutorial window: a window of its own (it can sit beside the program) with three pages.

    the list     the lessons by group, a filter box, a tick on the lessons you finished; double-click (or Enter) opens one
    a lesson     its title, what it is about, its steps in a list, and one button: Start (Continue when you stopped half way)
    a step       one row of circles (filled up to the step you are on; click one to go there), the step's title and text, its picture with the
                 numbered marks drawn on it, Back and Next (Finish on the last step: it ticks the lesson and returns to the list)

The place you stopped at in each lesson is kept (tutorial_core.Progress) every time a step is shown.  The lessons are the files in lessons/ (tutorial_core.py says how they are written)."""
import html
import os

from PyQt6.QtCore import QPoint, QRect, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QPushButton, QScrollArea, QStackedWidget, QToolButton,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import tutorial_core as tc

# all from the program's palette (tools/check_palette.py): the kit ink, the Analysis Systems violet, the cfg grey, paper, the pressed-ribbon blue, the data green, the kit body line
NAVY, VIOLET, INK, GREY, BAND, SELECTED, GREEN, LINE = "#10204d", "#6a3fb8", "#10204d", "#5e6877", "#ffffff", "#cfe3fb", "#2e8b57", "#cbd3e0"
PRIMARY = f"QPushButton{{background:{NAVY};color:white;border:1px solid {NAVY};border-radius:4px;padding:6px 18px;}}QPushButton:disabled{{background:#808a9c;border-color:#808a9c;}}"
LINK = f"QPushButton{{border:none;background:transparent;color:{VIOLET};padding:4px 2px;font-weight:600;}}"
PICTURE_WIDTH = 520
BADGE_R = tc.BADGE_R


def draw_marks(pm, marks):
    """The picture with its numbered marks on it (a copy).  {"n", "x", "y"}: a ring on the point, its number touching it at the upper right (dx, dy, r change that);
    {"n", "rect": [x, y, w, h]}: the box outlined, its number at the right end."""
    out = QPixmap(pm)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    col = QColor(tc.MARK_COLOR)
    for m in marks:
        g = tc.mark_geometry(m)
        p.setPen(QPen(col, 3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if g[0] == "rect":
            _k, x, y, w, h, bx, by = g
            p.drawRoundedRect(QRect(int(x), int(y), int(w), int(h)), 4, 4)
        else:
            _k, x, y, r, bx, by = g
            p.drawEllipse(QPoint(int(x), int(y)), int(r), int(r))
        p.setPen(QPen(QColor("white"), 2))
        p.setBrush(col)
        p.drawEllipse(QPoint(int(bx), int(by)), BADGE_R, BADGE_R)
        p.setPen(QColor("white"))
        f = QFont("Arial", 10)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRect(int(bx) - BADGE_R, int(by) - BADGE_R, 2 * BADGE_R, 2 * BADGE_R), Qt.AlignmentFlag.AlignCenter, str(m["n"]))
    p.end()
    return out


def render_picture(path, marks, max_width=PICTURE_WIDTH):
    """The picture of a step as shown: its marks drawn on it at the picture's own size, then made no wider than max_width.  None when there is no such picture."""
    if not path or not os.path.isfile(path):
        return None
    pm = QPixmap(path)
    if pm.isNull():
        return None
    if marks:
        pm = draw_marks(pm, marks)
    if pm.width() > max_width:
        pm = pm.scaledToWidth(max_width, Qt.TransformationMode.SmoothTransformation)
    return pm


def swatch(color):
    pm = QPixmap(12, 12)
    pm.fill(QColor(color))
    return QIcon(pm)


def label(text="", color=None, size=None, bold=False, wrap=False):
    l = QLabel(text)
    css = "background:transparent;"
    if color:
        css += f"color:{color};"
    if size:
        css += f"font-size:{size}pt;"
    if bold:
        css += "font-weight:600;"
    l.setStyleSheet(css)
    l.setWordWrap(wrap)
    return l


class TutorialWindow(QMainWindow):
    LIST, LESSON, STEP = 0, 1, 2

    def __init__(self, lessons=None, progress=None, parent=None):
        super().__init__(parent)
        if lessons is None:
            lessons, self.load_problems = tc.load_lessons()
        else:
            self.load_problems = []
        self.lessons = list(lessons)
        self.progress = progress if progress is not None else tc.Progress()
        self.lesson = None
        self.step_index = 0
        try:
            import channel
            name = channel.app_name()
        except Exception:                                      # noqa: BLE001
            name = "OpenPara"
        self.title_base = f"{name} Tutorial"
        self.setWindowTitle(self.title_base)
        self.resize(760, 720)
        self.setMinimumSize(520, 420)
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self.stack.addWidget(self._build_list())
        self.stack.addWidget(self._build_lesson())
        self.stack.addWidget(self._build_step())
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, activated=self._left)
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, activated=self._right)
        self.show_list()

    # ------------------------------------------------------------------ pieces
    def _band(self, left=(), right=()):
        w = QWidget()
        w.setObjectName("band")
        w.setStyleSheet(f"#band{{background:{BAND};border-top:1px solid {LINE};border-bottom:1px solid {LINE};}}")
        h = QHBoxLayout(w)
        h.setContentsMargins(14, 8, 14, 8)
        for x in left:
            h.addWidget(x)
        h.addStretch(1)
        for x in right:
            h.addWidget(x)
        return w

    def _back_link(self):
        b = QPushButton("\u2039  All lessons")
        b.setStyleSheet(LINK)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(lambda _c=False: self.show_list())
        return b

    # ------------------------------------------------------------------ the list
    def _build_list(self):
        w = QWidget()
        w.setStyleSheet("background:white;")
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        top = QWidget()
        tl = QHBoxLayout(top)
        tl.setContentsMargins(14, 12, 14, 8)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter lessons...")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(lambda _t: self.fill_list())
        tl.addWidget(self.filter)
        v.addWidget(top)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(False)
        self.tree.setItemsExpandable(False)
        self.tree.setIndentation(22)
        self.tree.setIconSize(QSize(12, 12))
        self.tree.setFrameShape(QFrame.Shape.NoFrame)
        self.tree.setUniformRowHeights(True)
        self.tree.setStyleSheet(f"QTreeWidget{{background:white;}}QTreeWidget::item{{height:22px;}}QTreeWidget::item:selected{{background:{SELECTED};color:{INK};}}QTreeWidget::item:hover{{background:{SELECTED};}}")
        hd = self.tree.header()
        hd.setStretchLastSection(False)
        hd.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hd.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.tree.setColumnWidth(1, 40)
        self.tree.itemActivated.connect(lambda it, _c=0: self._activated(it))
        v.addWidget(self.tree, 1)
        self.list_note = label("", GREY, wrap=True)
        self.list_note.setContentsMargins(14, 6, 14, 8)
        v.addWidget(self.list_note)
        return w

    def fill_list(self, select=None):
        """The rows of the list for what the filter says; the lesson `select` (an id) is the one selected (else the first lesson)."""
        self.tree.clear()
        self.rows = {}
        first = None
        for g, ls in tc.grouped(self.lessons, self.filter.text()):
            gi = QTreeWidgetItem(self.tree, [g, ""])
            ft = gi.font(0)
            ft.setBold(True)
            gi.setFont(0, ft)
            gi.setIcon(0, swatch(tc.GROUP_COLOR[g]))
            gi.setFlags(Qt.ItemFlag.ItemIsEnabled)
            gi.setFirstColumnSpanned(True)
            for l in ls:
                it = QTreeWidgetItem(gi, [l.title, "\u2713" if self.progress.done(l.id) else ""])
                it.setData(0, Qt.ItemDataRole.UserRole, l.id)
                it.setForeground(1, QColor(GREEN))
                it.setTextAlignment(1, Qt.AlignmentFlag.AlignCenter)
                self.rows[l.id] = it
                first = first or it
            gi.setExpanded(True)
        target = self.rows.get(select) or first
        if target is not None:
            self.tree.setCurrentItem(target)
        notes = []
        if not self.lessons:
            notes.append("There are no lessons in this copy.")
        elif not self.rows:
            notes.append("No lesson matches the filter.")
        if self.load_problems:
            notes.append(f"{len(self.load_problems)} lesson file{'s' if len(self.load_problems) != 1 else ''} could not be used: " + " | ".join(self.load_problems[:3]))
        self.list_note.setText("  ".join(notes))
        self.list_note.setVisible(bool(notes))

    def _activated(self, item):
        lid = item.data(0, Qt.ItemDataRole.UserRole)
        if lid:
            self.open_lesson(lid)

    def titles_in_list(self):
        """[(group, [lesson titles])] as the list shows them now."""
        out = []
        for i in range(self.tree.topLevelItemCount()):
            g = self.tree.topLevelItem(i)
            out.append((g.text(0), [g.child(j).text(0) for j in range(g.childCount())]))
        return out

    def show_list(self, select=None):
        select = select or (self.lesson.id if self.lesson else None)
        self.fill_list(select)
        self.stack.setCurrentIndex(self.LIST)
        self.setWindowTitle(self.title_base)
        self.tree.setFocus()

    # ------------------------------------------------------------------ a lesson
    def _build_lesson(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._band(left=[self._back_link()]))
        body = QWidget()
        body.setStyleSheet("background:white;")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(22, 20, 22, 10)
        self.l_title = label("", INK, 24, True)
        self.l_desc = label("", GREY, wrap=True)
        self.l_steps = QLabel()
        self.l_steps.setTextFormat(Qt.TextFormat.RichText)
        self.l_steps.setStyleSheet("background:transparent;")
        self.l_steps.setContentsMargins(0, 12, 0, 0)
        bl.addWidget(self.l_title)
        bl.addWidget(self.l_desc)
        bl.addWidget(self.l_steps)
        bl.addStretch(1)
        v.addWidget(body, 1)
        self.start_btn = QPushButton("Start  \u25b6")
        self.start_btn.setStyleSheet(PRIMARY)
        self.start_btn.clicked.connect(lambda _c=False: self.start_lesson())
        v.addWidget(self._band(right=[self.start_btn]))
        return w

    def lesson_by_id(self, lid):
        return next((l for l in self.lessons if l.id == lid), None)

    def open_lesson(self, lid):
        l = self.lesson_by_id(lid)
        if l is None:
            return False
        self.lesson = l
        self.l_title.setText(l.title)
        self.l_desc.setText(l.description)
        self.l_desc.setVisible(bool(l.description))
        rows = "".join(f"<tr><td width='28' style='color:#7a869c'>{i}</td><td>{html.escape(s.title)}</td></tr>" for i, s in enumerate(l.steps, 1))
        self.l_steps.setText(f"<table cellpadding='5'>{rows}</table>")
        self.start_btn.setText(("Continue" if self.progress.step(l.id, len(l.steps)) > 0 else "Start") + "  \u25b6")
        self.stack.setCurrentIndex(self.LESSON)
        self.setWindowTitle(f"{self.title_base}  -  {l.title}")
        return True

    # ------------------------------------------------------------------ a step
    def _build_step(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.s_lesson = label("", GREY)
        v.addWidget(self._band(left=[self._back_link()], right=[self.s_lesson]))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setStyleSheet("background:white;")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(22, 16, 22, 14)
        bl.setSpacing(6)
        self.dots_row = QHBoxLayout()
        self.dots_row.setSpacing(0)
        self.dots_row.setContentsMargins(0, 0, 0, 0)
        bl.addLayout(self.dots_row)
        self.s_title = label("", INK, 15, True, wrap=True)
        self.s_text = QLabel()
        self.s_text.setTextFormat(Qt.TextFormat.RichText)
        self.s_text.setWordWrap(True)
        self.s_text.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.s_text.setStyleSheet("background:transparent;")
        self.s_pic = QLabel()
        self.s_pic.setStyleSheet("background:transparent;")
        self.s_pic.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        bl.addWidget(self.s_title)
        bl.addWidget(self.s_text)
        bl.addWidget(self.s_pic)
        bl.addStretch(1)
        scroll.setWidget(body)
        v.addWidget(scroll, 1)
        self.back_btn = QPushButton("\u25c0  Back")
        self.back_btn.clicked.connect(lambda _c=False: self.prev_step())
        self.next_btn = QPushButton("Next  \u25b6")
        self.next_btn.setStyleSheet(PRIMARY)
        self.next_btn.clicked.connect(lambda _c=False: self.next_step())
        v.addWidget(self._band(left=[self.back_btn], right=[self.next_btn]))
        self.dots = []
        return w

    def _set_dots(self, total, current):
        while self.dots_row.count():
            it = self.dots_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.dots = []
        for i in range(total):
            b = QToolButton()
            b.setText("\u25cf" if i <= current else "\u25cb")
            b.setAutoRaise(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(f"{i + 1}. {self.lesson.steps[i].title}")
            b.setStyleSheet(f"QToolButton{{color:{VIOLET};font-size:13pt;border:none;padding:0;background:transparent;}}")
            b.setFixedWidth(22)
            b.clicked.connect(lambda _c=False, i=i: self.go_step(i))
            self.dots_row.addWidget(b)
            self.dots.append(b)
        self.dots_row.addStretch(1)

    def start_lesson(self):
        if self.lesson is None:
            return
        self.go_step(self.progress.step(self.lesson.id, len(self.lesson.steps)))

    def go_step(self, i):
        l = self.lesson
        if l is None:
            return
        i = max(0, min(int(i), len(l.steps) - 1))
        s = l.steps[i]
        self.step_index = i
        self.progress.set_step(l.id, i)
        self.s_lesson.setText(l.title)
        self._set_dots(len(l.steps), i)
        self.s_title.setText(s.title)
        self.s_text.setText(tc.rich(s.text))
        pm = render_picture(s.image, s.marks)
        if pm is not None:
            self.s_pic.setPixmap(pm)
        else:
            self.s_pic.clear()
        self.s_pic.setVisible(pm is not None)
        self.back_btn.setEnabled(i > 0)
        self.next_btn.setText("Finish" if i == len(l.steps) - 1 else "Next  \u25b6")
        self.stack.setCurrentIndex(self.STEP)
        self.setWindowTitle(f"{self.title_base}  -  {l.title}")

    def next_step(self):
        l = self.lesson
        if l is None:
            return
        if self.step_index >= len(l.steps) - 1:
            self.progress.finish(l.id)
            self.show_list(select=l.id)
        else:
            self.go_step(self.step_index + 1)

    def prev_step(self):
        if self.lesson is not None and self.step_index > 0:
            self.go_step(self.step_index - 1)

    def _left(self):
        if self.stack.currentIndex() == self.STEP:
            self.prev_step()

    def _right(self):
        if self.stack.currentIndex() == self.STEP:
            self.next_step()

    def page(self):
        return ("list", "lesson", "step")[self.stack.currentIndex()]
