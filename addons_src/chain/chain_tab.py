"""chain_tab.py - the Chain Generator window: an input assembly in the 3D view, a chain laid along a rough path, hung under gravity until it is at rest, and locked in that position.

A ribbon across the top has the steps in the order they are done - Input, Path, Link, Pins, Solve, Output - and the step that is lit has its panel on the left.  Right: the 3D view
(chain_view.py) with the input faded, the path and its points, the pins and the links.  The Path and Pins steps take clicks in the view (a point on the surface of the input, or on the floor).
Solve runs on another thread with a progress bar and Cancel; Lock keeps the position in the project (and makes it out of date when the path, the link, the pins, the contacts, gravity or the
input change afterwards).  The Output step saves an assembly of the input and the locked links, which is also what the Workbench block gives to the next block.

The engine is chain_core.py (the project, the input assembly, the output) over chain_solver.py (position based dynamics on the link centres).  Nothing here is needed to run them: the window
has a synchronous solve_now() / lock_now() the tests use."""
import json
import os
import time

import numpy as np
from PyQt6.QtCore import QEventLoop, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                             QMessageBox, QProgressBar, QPushButton, QScrollArea, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import chain_core as cc
import chain_icons
import chain_solver as cs
import chain_view as cv
import ui_kit as K
import unitctl

SEG_CSS = (f"QPushButton {{ padding:4px 10px; border:1px solid {K.LINE}; background:white; color:{K.INK}; }}"
           f"QPushButton:checked {{ background:{K.TEAL}; color:white; border-color:{K.TEAL}; font-weight:600; }}"
           f"QPushButton:hover:!checked {{ background:{K.BG}; }}")
# the steps of the ribbon: key, name, what it is for
STEPS = [("input", "Input", "The assembly the chain hangs in (optional), what it may touch, and the floor."),
         ("path", "Path", "The line the chain starts along: key links, each with a place and a direction; the program lays the other links between them.  The solver lets it hang from there."),
         ("link", "Link", "The kind of link, the wire, and how many links the chain has."),
         ("pins", "Pins", "Where the chain is held: its two ends, or any link."),
         ("solve", "Solve", "Let the chain hang until it is at rest, look at the checks, then lock that position."),
         ("output", "Output", "The assembly of the input and the locked chain: saved as a file, or given on to the next block.")]
GRAVITY = [("Down (-Z)", (0.0, 0.0, -1.0)), ("Up (+Z)", (0.0, 0.0, 1.0)), ("Toward -Y", (0.0, -1.0, 0.0)), ("Toward +Y", (0.0, 1.0, 0.0)), ("Toward -X", (-1.0, 0.0, 0.0)),
           ("Toward +X", (1.0, 0.0, 0.0))]


def fmt(mm):
    """A length held in mm as text in the current unit (File > Units)."""
    return unitctl.num(unitctl.to_disp(float(mm)), 6)


def read_len(text):
    """Text in the current unit -> mm; ValueError when it is not a number."""
    return unitctl.from_disp(float(str(text).strip().replace(",", ".")))


def seg(options, current, on_pick):
    """A row of buttons of which one is on: options [(value, text)]."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(0)
    grp = QButtonGroup(w)
    grp.setExclusive(True)
    for v, text in options:
        b = QPushButton(text)
        b.setCheckable(True)
        b.setChecked(v == current)
        b.setStyleSheet(SEG_CSS)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setProperty("value", v)
        b.clicked.connect(lambda _c=False, v=v: on_pick(v))
        grp.addButton(b)
        h.addWidget(b, 1)
    w.group = grp
    return w


def seg_set(w, value):
    for b in w.group.buttons():
        b.setChecked(b.property("value") == value)


class SolveJob(QThread):
    """The solver on a thread of its own.  progress() is called by the solver; it returns False after stop is set, which makes the solver finish at once with what it has."""
    done = pyqtSignal(object, str)

    def __init__(self, job, polish):
        super().__init__()
        self.job, self.polish = job, polish
        self.it, self.total, self.stop = 0, 1, False

    def progress(self, it, total):
        self.it, self.total = it, total
        return not self.stop

    def run(self):
        try:
            res = cc.run_job(self.job, self.progress, self.polish)
            self.done.emit(res, "")
        except Exception as ex:                                              # noqa: BLE001
            self.done.emit(None, str(ex) or ex.__class__.__name__)


class LoadJob(QThread):
    """The input assembly loaded (every part rebuilt, every face meshed) on a thread of its own, so that the window is there at once.  done(generation, scene, kind, text): kind is "" when
    the scene is made, "chain" when the input cannot be loaded (text says why), "other" when the thread itself failed (the window then loads it on its own thread, the slow way)."""
    done = pyqtSignal(int, object, str, str)

    def __init__(self, text, gen):
        super().__init__()
        self.text, self.gen = text, gen

    def run(self):
        try:
            sc = cc.load_scene(self.text)
            self.done.emit(self.gen, sc, "", "")
        except cc.ChainError as ex:
            self.done.emit(self.gen, None, "chain", str(ex))
        except Exception as ex:                                              # noqa: BLE001
            self.done.emit(self.gen, None, "other", f"{type(ex).__name__}: {ex}")


class ChainTab(QWidget):
    KIND = "chain"

    @property
    def nav(self):
        return getattr(getattr(self, "view", None), "nav", None)

    def __init__(self, host=None, path=None):
        super().__init__()
        self.host = host
        self.path = None
        self.p = cc.new_project("Chain")
        self.ghost = None                                       # the path before the last change of a key link (dashed in the view)
        self.drag0 = None                                       # what a drag of a key link in the view works on (key_drag_begin)
        self.scene = None
        self.loader = None                                       # the LoadJob of the input that is being loaded (None when nothing is loading)
        self.gen = 0                                             # counts the loads: an answer of an older load is not used
        self.old_loaders = []                                    # loads that are not wanted any more but still running (the window waits for them when it closes)
        self.step = "input"
        self.pick = None                                         # None / "path" / "pin" / "dir": what a click in the view takes
        self.busy_box = False
        self.dirty = False
        self.busy = False
        self.wb = None
        self.last_output = None
        self.last_view_error = None
        self.result = None                                       # the last Solve (not kept in the project; the lock is)
        self.result_sig = None
        self.cancelled = False
        self.job = None
        self.last_key = None
        self.sig_at_start = None
        self.t0 = 0.0
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        # ---- the ribbon
        self.ribbon = K.StepRibbon()
        for i, (key, name, tip) in enumerate(STEPS, 1):
            self.ribbon.add(key, name, chain_icons.icon(key), tip, i)
        self.ribbon.picked.connect(self.step_clicked)
        root.addWidget(self.ribbon)
        sp = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(sp, 1)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(6, 6, 6, 6)
        self.lbl_input = QLabel("No input assembly (optional)")
        self.lbl_input.setWordWrap(True)
        self.lbl_input.setStyleSheet(f"color:{K.MUTED};")
        ll.addWidget(self.lbl_input)
        self.lbl_lock = QLabel("")
        self.lbl_lock.setWordWrap(True)
        ll.addWidget(self.lbl_lock)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        self.msg.setStyleSheet(f"color:{K.WARN};")
        ll.addWidget(self.msg)
        # ---- the panels of the steps
        self.pages = {}
        self.stack = K.StepStack()
        for i, (key, name, tip) in enumerate(STEPS, 1):
            pg = K.StepPage(name, i, tip)
            self.pages[key] = pg
            self.stack.add_page(key, pg)
        self.build_input()
        self.build_path()
        self.build_link()
        self.build_pins()
        self.build_solve()
        self.build_output()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.stack)
        ll.addWidget(self.scroll, 1)
        sp.addWidget(left)
        self.view = cv.ChainView(self)
        sp.addWidget(self.view)
        sp.setSizes([430, 700])
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.escape).setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.timer = QTimer(self)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.tick)
        unitctl.on_change(self.units_changed)
        self.destroyed.connect(lambda *a: unitctl.off_change(self.units_changed))
        if path:
            self.open_path(path)
        self.refresh_all(fit=True)

    # ------------------------------------------------------------------ small helpers
    def title(self):
        if self.path:
            return os.path.splitext(os.path.basename(self.path.rstrip("/\\")))[0]
        return self.p.get("name") or "Chain"

    def is_dirty(self):
        return self.dirty

    def say(self, text, bad=False):
        """A line under the input label: what just happened; red (bad) for what could not be done."""
        self.msg.setStyleSheet(f"color:{K.BAD if bad else K.WARN};")
        self.msg.setText(text)

    def touch(self):
        self.dirty = True

    def edit(self, key, text="", width=None, tip=""):
        e = QLineEdit(text)
        e.setProperty("key", key)
        if tip:
            e.setToolTip(tip)
        if width:
            e.setMaximumWidth(width)
        return e

    def button(self, text, slot, tip="", key=None):
        b = QPushButton(text)
        if tip:
            b.setToolTip(tip)
        if key:
            b.setProperty("key", key)
        b.clicked.connect(lambda _c=False: slot())
        return b

    def table(self, headers, height=150):
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        t.verticalHeader().setDefaultSectionSize(22)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        t.setMinimumHeight(height)
        t.setMaximumHeight(height + 60)
        return t

    # ------------------------------------------------------------------ building the steps
    def build_input(self):
        pg = self.pages["input"]
        self.btn_input = self.button("Input...", self.input_menu, "The assembly the chain hangs in: a part or assembly that is open in a tab, or a part / assembly file.  A copy is kept in the project's folder.")
        self.btn_new = self.button("New project...", self.new_project, "Make the chain's own .chain folder first.")
        self.btn_example = self.button("Load example", lambda: self.load_example(), "Two posts, a bar between them and a chain hung from the tops of the posts over the bar: to see what each step does.")
        row = QHBoxLayout()
        row.addWidget(self.btn_input)
        row.addWidget(self.btn_new)
        row.addWidget(self.btn_example)
        row.addStretch(1)
        pg.lay.insertLayout(3, row)
        f = pg.form
        self.chk_contact = QCheckBox("The chain touches the assembly")
        self.chk_contact.setToolTip("Off: the chain ignores the input completely (it is only drawn).")
        self.chk_contact.toggled.connect(self.contact_toggled)
        f.addRow(self.chk_contact)
        self.lst_bodies = QListWidget()
        self.lst_bodies.setToolTip("Tick the parts the chain can rest on or hang over; the others are ignored.")
        self.lst_bodies.setMinimumHeight(70)
        self.lst_bodies.setMaximumHeight(140)
        self.lst_bodies.itemChanged.connect(self.body_toggled)
        f.addRow("Parts it touches", self.lst_bodies)
        self.chk_floor = QCheckBox("A floor")
        self.chk_floor.setToolTip("A flat plane the chain can rest on.")
        self.chk_floor.toggled.connect(self.floor_changed)
        self.ed_floor = self.edit("floor_z", width=90, tip="Height of the floor (Z)")
        self.ed_floor.editingFinished.connect(self.floor_changed)
        fr = QHBoxLayout()
        fr.addWidget(self.chk_floor)
        fr.addWidget(QLabel("at Z ="))
        fr.addWidget(self.ed_floor)
        self.lbl_unit_floor = QLabel("")
        fr.addWidget(self.lbl_unit_floor)
        fr.addStretch(1)
        f.addRow(fr)
        self.ed_fric = self.edit("friction", width=70, tip="0 = ice, 0.5 = ordinary, 1 = very rough")
        self.ed_fric.editingFinished.connect(self.friction_changed)
        f.addRow("Friction", self.ed_fric)

    def build_path(self):
        pg = self.pages["path"]
        self.seg_mode = seg([("spline", "Smooth curve"), ("line", "Straight pieces")], "spline", self.mode_picked)
        pg.form.addRow("Through the key links", self.seg_mode)
        self.tbl_path = self.table(["Key", "Set", "Links to next", "Stretch", "Bend"], 150)
        self.tbl_path.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_path.itemSelectionChanged.connect(self.key_row_changed)
        pg.form.addRow(self.tbl_path)
        self.btn_pick_path = self.button("Add key links in the view", self.toggle_pick_path, "Click in the view to add a key link on the surface under the cursor (or on the floor); Esc stops.")
        self.btn_pick_path.setCheckable(True)
        self.btn_add_pt = self.button("Add a key link", self.add_point, "A key link after the last, to type over")
        self.btn_del_pt = self.button("Remove", self.remove_point, "Remove the picked key link")
        self.btn_clear_pt = self.button("Clear", self.clear_points, "Remove all the key links")
        self.btn_pick_key = self.button("Move in the view", self.toggle_pick_key, "Click in the view for the new place of the picked key link (on the surface under the cursor, or on the floor); Esc stops.")
        self.btn_pick_key.setCheckable(True)
        self.btn_key_auto = self.button("Back to automatic", self.key_auto, "The picked key link takes the direction the curve gives it again, with no pull, roll or hold of its own")
        self.btn_tool_move = self.button("Drag to move", lambda: self.drag_tool("move"), "A left-drag in the view moves the key link under the cursor, as Move Component does (a right-drag rotates it)")
        self.btn_tool_rotate = self.button("Drag to rotate", lambda: self.drag_tool("rotate"), "A left-drag in the view rotates the key link under the cursor, as Rotate Component does")
        for b_ in (self.btn_tool_move, self.btn_tool_rotate):
            b_.setCheckable(True)
        r1 = QHBoxLayout()
        r1.addWidget(self.btn_pick_path)
        r1.addStretch(1)
        r2 = QHBoxLayout()
        for b_ in (self.btn_add_pt, self.btn_del_pt, self.btn_clear_pt):
            r2.addWidget(b_)
        r2.addStretch(1)
        pg.form.addRow(r1)
        pg.form.addRow(r2)
        self.box_key = QGroupBox("")
        kf = QFormLayout(self.box_key)
        self.ed_k = {}
        for key, w in (("kx", 66), ("ky", 66), ("kz", 66), ("kh", 56), ("kt", 56), ("kr", 56), ("kpull", 56)):
            e = self.edit(key, width=w)
            e.editingFinished.connect(lambda k=key: self.key_edited(k))
            self.ed_k[key] = e
        self.ed_k["kx"].setToolTip("Where the key link is (its centre)")
        self.ed_k["kh"].setToolTip("Turns the direction the chain leaves this key link in, about the vertical, from the automatic one (positive: counter-clockwise seen from above)")
        self.ed_k["kt"].setToolTip("Tips that direction up (positive) or down")
        self.ed_k["kr"].setToolTip("How the link faces, turned about the path: used when the key link is locked.  Empty: the flat side is as the solver finds it")
        self.ed_k["kpull"].setToolTip("How firmly the curve keeps the direction: 1 is the automatic value, more makes the curve go on longer before it bends, less lets it bend sooner")
        self.lbl_k_unit = QLabel("")
        place, turn = QHBoxLayout(), QHBoxLayout()
        for lab, k in (("X", "kx"), ("Y", "ky"), ("Z", "kz")):
            place.addWidget(QLabel(lab))
            place.addWidget(self.ed_k[k])
        place.addWidget(self.lbl_k_unit)
        place.addStretch(1)
        for lab, k in (("Heading", "kh"), ("Tilt", "kt"), ("Roll", "kr")):
            turn.addWidget(QLabel(lab))
            turn.addWidget(self.ed_k[k])
        turn.addWidget(QLabel("deg"))
        turn.addStretch(1)
        kf.addRow("Place", place)
        kf.addRow("Turn", turn)
        kf.addRow("Pull", self.ed_k["kpull"])
        self.seg_khold = seg([("free", "Free"), ("lock", "Lock")], "free", self.key_hold_picked)
        kf.addRow("Hold", self.seg_khold)
        self.lbl_kwarn = QLabel("")
        self.lbl_kwarn.setWordWrap(True)
        self.lbl_kwarn.setStyleSheet(f"color:{K.BAD};")
        kf.addRow(self.lbl_kwarn)
        lbl_drag = QLabel("In the view, left-drag the key link to move it and right-drag to rotate it; hold X, Y or Z to keep to that axis, Esc to cancel.  The dashed line is the path before.")
        lbl_drag.setWordWrap(True)
        lbl_drag.setStyleSheet(f"color:{K.MUTED};")
        kf.addRow(lbl_drag)
        kb = QHBoxLayout()
        kb.addWidget(self.btn_pick_key)
        kb.addWidget(self.btn_key_auto)
        kb.addStretch(1)
        kf.addRow(kb)
        kt = QHBoxLayout()
        kt.addWidget(self.btn_tool_move)
        kt.addWidget(self.btn_tool_rotate)
        kt.addStretch(1)
        kf.addRow(kt)
        pg.form.addRow(self.box_key)
        self.lbl_path = QLabel("")
        self.lbl_path.setWordWrap(True)
        self.lbl_path.setStyleSheet(f"color:{K.MUTED};")
        pg.form.addRow(self.lbl_path)
        self.lbl_path_unit = QLabel("")

    def build_link(self):
        pg = self.pages["link"]
        f = pg.form
        self.cmb_style = QComboBox()
        for k, (label, li, wi, bend, stud) in cs.STYLES.items():
            self.cmb_style.addItem(label, k)
        self.cmb_style.setToolTip("Short, standard and long links differ in the length and width of the link; a stud link has a bar across it.  Typing a Length or a Width of your own makes it Custom.")
        self.cmb_style.currentIndexChanged.connect(self.style_changed)
        f.addRow("Link", self.cmb_style)
        self.ed_wire = self.edit("wire", width=90, tip="The diameter of the wire")
        self.ed_wire.editingFinished.connect(lambda: self.link_edited("wire"))
        self.lbl_wire_unit = QLabel("")
        wr = QHBoxLayout()
        wr.addWidget(self.ed_wire)
        wr.addWidget(self.lbl_wire_unit)
        wr.addStretch(1)
        f.addRow("Wire diameter", wr)
        self.seg_count = seg([("fit", "As many as fit the path"), ("fixed", "A number")], "fit", self.count_mode_picked)
        f.addRow("Links", self.seg_count)
        self.ed_n = self.edit("n", "30", width=70, tip="The number of links")
        self.ed_n.editingFinished.connect(lambda: self.link_edited("n"))
        f.addRow("Number of links", self.ed_n)
        self.box_centre = QGroupBox("Centre of the wire")
        cf = QFormLayout(self.box_centre)
        self.ed_len = self.edit("len", width=90, tip="The length of the link measured along the middle of the wire.  Empty: the style's own")
        self.ed_len.editingFinished.connect(lambda: self.link_edited("len"))
        self.ed_wid = self.edit("wid", width=90, tip="The width of the link measured across the middle of the wire.  Empty: the style's own")
        self.ed_wid.editingFinished.connect(lambda: self.link_edited("wid"))
        self.lbl_len_unit, self.lbl_wid_unit = QLabel(""), QLabel("")
        for lab, ed, un in (("Length", self.ed_len, self.lbl_len_unit), ("Width", self.ed_wid, self.lbl_wid_unit)):
            row = QHBoxLayout()
            row.addWidget(ed)
            row.addWidget(un)
            row.addStretch(1)
            cf.addRow(lab, row)
        note = QLabel("The line that runs through the middle of the wire all round the link.  The ends are half circles of the width.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{K.MUTED};")
        cf.addRow(note)
        f.addRow(self.box_centre)
        self.box_made = QGroupBox("Worked out from these")
        mf = QFormLayout(self.box_made)
        self.lbl_made = {}
        for key, lab in (("opening", "Opening"), ("outside", "Outside"), ("straight", "Straight part"), ("radius", "End radius"), ("pitch", "Taut spacing")):
            l = QLabel("")
            self.lbl_made[key] = l
            mf.addRow(lab, l)
        f.addRow(self.box_made)
        self.lbl_link = QLabel("")
        self.lbl_link.setWordWrap(True)
        self.lbl_link.setStyleSheet(f"color:{K.MUTED};")
        f.addRow(self.lbl_link)
        self.err_link = QLabel("")
        self.err_link.setWordWrap(True)
        self.err_link.setStyleSheet(f"color:{K.BAD};")
        f.addRow(self.err_link)

    def build_pins(self):
        pg = self.pages["pins"]
        f = pg.form
        head = QLabel("Held links")
        head.setStyleSheet("font-weight:600;")
        f.addRow(head)
        self.tbl_pins = self.table(["Link", "Hold", "End", "X", "Y", "Z"], 110)
        self.tbl_pins.itemChanged.connect(self.pin_edited)
        self.tbl_pins.itemSelectionChanged.connect(self.pin_selected)
        f.addRow(self.tbl_pins)
        # the fields of the picked row: a pin has an end and an optional peg, a lock has its place, its direction and its flat side
        self.box_held = QGroupBox("")
        hf = QFormLayout(self.box_held)
        self.seg_hold = seg([("pin", "Pin: one end"), ("lock", "Lock: both ends")], "pin", self.hold_picked)
        hf.addRow("Hold", self.seg_hold)
        self.seg_side = seg([("start", "Toward the start"), ("end", "Toward the end")], "start", self.side_picked)
        hf.addRow("Which end", self.seg_side)

        def xyz(key, tip):
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            eds = []
            for c in "xyz":
                e = self.edit(f"{key}_{c}", width=76, tip=tip)
                e.editingFinished.connect(lambda key=key: self.held_edited(key))
                h.addWidget(e)
                eds.append(e)
            h.addStretch(1)
            return w, eds
        w, self.ed_hp = xyz("hp", "The centre of the curve at the pin's end (a pin), or the centre of the link (a lock)")
        hf.addRow("End's centre", w)
        self.row_hp = hf.rowCount() - 1
        w, self.ed_hdir = xyz("hdir", "The way the chain runs through the locked link, towards its last link (x y z)")
        hf.addRow("Points along the chain", w)
        self.row_hdir = hf.rowCount() - 1
        w, self.ed_hax = xyz("hax", "x y z: the direction of the peg (a pin) or the way the flat side faces (a lock).  Empty: free")
        hf.addRow("Peg direction (optional)", w)
        self.row_hax = hf.rowCount() - 1
        self.box_form = hf
        f.addRow(self.box_held)
        self.btn_pick_pin = self.button("Pick the point in the view", self.toggle_pick_pin, "Click in the view: the picked pin goes to the point under the cursor.")
        self.btn_pick_pin.setCheckable(True)
        self.btn_pick_dir = self.button("Pick the direction in the view", self.toggle_pick_dir, "Click a point the chain runs towards from the lock: its direction is set from the lock to there.")
        self.btn_pick_dir.setCheckable(True)
        self.btn_add_pin = self.button("Add a pin", self.add_pin, "Hold the end of one more link in place")
        self.btn_add_lock = self.button("Add a lock", self.add_lock, "Hold one more whole link in place, with its direction and its flat side")
        self.btn_del_pin = self.button("Remove", self.remove_pin, "Remove the picked pin or lock")
        self.btn_reset_pin = self.button("Ends of the path", self.reset_pins, "Hold the outer ends of the first and the last link at the two ends of the path")
        r1 = QHBoxLayout()
        r1.addWidget(self.btn_pick_pin)
        r1.addWidget(self.btn_pick_dir)
        r1.addStretch(1)
        r2 = QHBoxLayout()
        for b in (self.btn_add_pin, self.btn_add_lock, self.btn_del_pin, self.btn_reset_pin):
            r2.addWidget(b)
        r2.addStretch(1)
        f.addRow(r1)
        f.addRow(r2)
        note = K.note("Link: start, end, or a link's number (1 is the first).  Pin: holds one end of the link at the centre of its curve; the link swings about it, and a peg direction "
                      "(x y z) turns its flat side square to it.  Lock: holds both ends: the link's place, its direction along the chain and the way its flat side faces.  "
                      "How the links turn against each other comes from the shape of the link.")
        note.setMinimumHeight(84)                                                    # keeps its lines when the fields above it come and go
        note.setWordWrap(True)
        f.addRow(note)

    def build_solve(self):
        pg = self.pages["solve"]
        f = pg.form
        self.cmb_gravity = QComboBox()
        for label, _v in GRAVITY:
            self.cmb_gravity.addItem(label)
        self.cmb_gravity.currentIndexChanged.connect(self.gravity_changed)
        f.addRow("Gravity", self.cmb_gravity)
        self.seg_orient = seg([("alt", "Alternating"), ("free", "Free (experimental)")], "alt", self.orient_picked)
        self.seg_orient.setToolTip("Alternating: neighbouring links are square to each other.  Free: every link turns about its own axis as its wires and what it lies on allow, and may sit part of the way into the next.")
        f.addRow("Link orientation", self.seg_orient)
        self.ed_alpha = self.edit("alpha", "0.3", width=70, tip="Smoothing of the turns while the chain settles, 0.02 to 1.  Smaller is calmer and slower; 1 is none.  It falls during the run so the motion dies out.")
        self.ed_alpha.editingFinished.connect(self.solve_settings_edited)
        f.addRow("Smoothing", self.ed_alpha)
        self.chk_polish = QCheckBox("Move crossing wires apart afterwards")
        self.chk_polish.setChecked(True)
        self.chk_polish.setToolTip("After the chain is at rest, links whose wires pass through each other are pushed apart and it settles again.")
        f.addRow(self.chk_polish)
        self.ed_seconds = self.edit("seconds", "90", width=70, tip="The longest the solver may run")
        self.ed_seconds.editingFinished.connect(self.solve_settings_edited)
        self.ed_steps = self.edit("steps", "6000", width=70, tip="The most steps the solver may take")
        self.ed_steps.editingFinished.connect(self.solve_settings_edited)
        f.addRow("Time limit (s)", self.ed_seconds)
        f.addRow("Step limit", self.ed_steps)
        self.btn_solve = self.button("Solve", self.start_solve, "Let the chain hang from the path until it is at rest")
        self.btn_cancel = self.button("Cancel", self.cancel_solve, "Stop now and keep what it has")
        self.btn_cancel.setEnabled(False)
        row = QHBoxLayout()
        row.addWidget(self.btn_solve)
        row.addWidget(self.btn_cancel)
        row.addStretch(1)
        f.addRow(row)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setMaximumHeight(8)
        f.addRow(self.bar)
        self.lbl_result = QLabel("")
        self.lbl_result.setWordWrap(True)
        self.lbl_result.setTextFormat(Qt.TextFormat.RichText)
        f.addRow(self.lbl_result)
        self.btn_lock = self.button("Lock this position", self.lock_clicked, "Keep the links where they are now.  They stay until you unlock or lock again.")
        self.btn_unlock = self.button("Unlock", self.unlock_clicked, "Forget the locked position")
        row2 = QHBoxLayout()
        row2.addWidget(self.btn_lock)
        row2.addWidget(self.btn_unlock)
        row2.addStretch(1)
        f.addRow(row2)

    def build_output(self):
        pg = self.pages["output"]
        f = pg.form
        self.chk_only = QCheckBox("The chain alone (leave the input out)")
        self.chk_only.toggled.connect(self.only_toggled)
        f.addRow(self.chk_only)
        self.btn_save_asm = self.button("Save assembly...", lambda: self.save_assembly(), "Write the output - the input and the locked links - as an assembly file, with its parts inside it")
        row = QHBoxLayout()
        row.addWidget(self.btn_save_asm)
        row.addStretch(1)
        f.addRow(row)
        self.lbl_output = QLabel("")
        self.lbl_output.setWordWrap(True)
        self.lbl_output.setStyleSheet(f"color:{K.MUTED};")
        f.addRow(self.lbl_output)

    # ------------------------------------------------------------------ the project file
    def need_folder(self, why):
        if self.path:
            return True
        QMessageBox.information(self, "Save the chain first", f"{why}\n\nA chain is kept in its own .chain folder.  Choose where to save it.")
        return bool(self.save())

    def new_project(self):
        if self.dirty and (self.p["path"]["points"] or self.p.get("source") or self.p.get("lock")):
            ans = QMessageBox.question(self, "New project", "The current chain has changes that are not saved.  Save them first?",
                                       QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel)
            if ans == QMessageBox.StandardButton.Cancel:
                return
            if ans == QMessageBox.StandardButton.Yes and not self.save():
                return
        start = os.path.join(os.path.dirname(self.path) if self.path else "", "Chain.chain")
        path, _ = QFileDialog.getSaveFileName(self, "New chain project (a folder)", start, "Chain project (*.chain)")
        if not path:
            return
        if not path.lower().endswith(".chain"):
            path += ".chain"
        if os.path.isfile(os.path.join(path, "project.json")):
            self.open_path(path)
            self.refresh_all(fit=True)
            self.say("That folder already holds a chain: it is open.")
            return
        self.p = cc.new_project(os.path.splitext(os.path.basename(path.rstrip("/\\")))[0] or "Chain")
        self.ghost = None                                       # the path before the last change of a key link (dashed in the view)
        self.reset_state()
        cc.save(self.p, path)
        self.path = path
        self.dirty = False
        self.step = "input"
        self.refresh_all(fit=True)
        self.say("New chain.  Lay the path in the Path step, or load the example.")

    def reset_state(self):
        self.drop_loader()
        self.scene, self.result, self.result_sig, self.pick, self.cancelled = None, None, None, None, False

    def save_copy(self):
        """Save As in a Workbench block: a copy goes into a .chain folder the person picks; the block keeps its own chain and this tab stays on it."""
        path, _ = QFileDialog.getSaveFileName(self, "Save a copy of the chain (a folder; the block stays as it is)", self.p["name"] + ".chain", "Chain project (*.chain)")
        if not path:
            return False
        if not path.lower().endswith(".chain"):
            path += ".chain"
        cc.save(self.p, path)
        self.say(f"A copy of the chain was saved to {path}.  The project keeps its own chain.")
        return True

    def save(self, as_new=False):
        if as_new and self.wb is not None:
            return self.save_copy()
        path = self.path
        if as_new or not path:
            start = self.path or (self.p["name"] + ".chain")
            path, _ = QFileDialog.getSaveFileName(self, "Save chain project (a folder)", start, "Chain project (*.chain)")
            if not path:
                return False
            if not path.lower().endswith(".chain"):
                path += ".chain"
        cc.save(self.p, path)
        self.path = path
        self.dirty = False
        return True

    def open_path(self, path):
        folder = os.path.dirname(path) if path.lower().endswith("project.json") else path
        try:
            self.p = cc.load(folder)
            self.ghost = None                                       # the path before the last change of a key link (dashed in the view)
        except (cc.ChainError, OSError, ValueError) as ex:
            QMessageBox.warning(self, "Open chain", f"The chain could not be opened: {ex}")
            return
        self.path = folder
        self.reset_state()
        self.load_scene()
        self.step = "solve" if self.p.get("lock") else "path" if not self.p["path"]["points"] else "solve"
        self.dirty = False

    def load_example(self, confirm=True):
        """The built-in example: two posts, a bar, a spline path and the pins on the tops of the posts.  Replaces the chain of this window."""
        if confirm and (self.p["path"]["points"] or self.p.get("source")):
            if QMessageBox.question(self, "Load example", "The example replaces the path, the input and the lock of this chain.  Go on?") != QMessageBox.StandardButton.Yes:
                return False
        keep = self.p.get("name") if self.path else None
        self.p = cc.example_project()
        self.ghost = None                                       # the path before the last change of a key link (dashed in the view)
        if keep:
            self.p["name"] = keep
        self.reset_state()
        self.touch()
        self.load_scene()
        self.set_step("path", refresh=False)
        self.refresh_all(fit=True)
        self.say("The example: two posts with a bar between them, and a chain pinned to the tops of the posts.  Go to Solve to hang it.")
        return True

    # ------------------------------------------------------------------ the Workbench block
    def attach_workbench(self, hook):
        """The tab of a Chain Generator block in a Workbench project.  `hook` answers source() -> (assembly JSON text, name, origin) of what is wired into the block's Source cell (or None) and
        export_file(start) -> the file the person chose for Save assembly (or "")."""
        self.wb = hook
        self.btn_input.setText("Import")
        self.btn_input.setToolTip("Take the assembly wired into this block's Source cell (a part, an assembly, a truss, a fence or another chain), or read it again.")
        self.refresh_from_wired()
        self.fill_all()

    def import_linked(self):
        try:
            got = self.wb.source()
        except Exception as ex:                                              # noqa: BLE001
            self.say(f"The wired input could not be read: {ex}", True)
            return False
        if not got:
            self.say("Nothing to import: wire a Part, an Assembly, a Truss, a Fence or another Chain Generator block into this block's Source cell, then press Import.")
            return False
        if self.refresh_from_wired():
            self.say(f"{got[1]} imported as the input.")
            return True
        self.say(f"{got[1]} is already the input: nothing changed.")
        return False

    def refresh_from_wired(self):
        """Read the input again from what is wired into the block.  True when it changed."""
        if self.wb is None:
            return False
        try:
            got = self.wb.source()
        except Exception as ex:                                              # noqa: BLE001
            self.say(f"The wired input could not be read: {ex}", True)
            return False
        if not got:
            return False
        text, name, origin = got
        if (self.p.get("source") or {}).get("from") == cc.digest(text):
            return False
        try:
            self.set_source(cc.source_from_text(text, name, origin))
        except cc.ChainError as ex:
            self.say(str(ex), True)
            return False
        return True

    # ------------------------------------------------------------------ the input
    def open_inputs(self):
        """[(label, text, name, origin)] of the parts and assemblies open in the program's tabs."""
        out = []
        tabs = getattr(self.host, "tabs", None)
        if tabs is None:
            return out
        for i in range(tabs.count()):
            w = tabs.widget(i)
            t = tabs.tabText(i)
            t = t[:-2] if t.endswith(" *") else t
            try:
                if hasattr(w, "asm") and hasattr(w.asm, "components"):
                    import asm_embed
                    import asm_model as am
                    a = am.Assembly.from_json(w.asm.to_json())
                    base = os.path.dirname(os.path.abspath(getattr(w, "path", None) or ".")) if getattr(w, "path", None) else os.getcwd()
                    asm_embed.embed_references(a, base)
                    out.append((f"Assembly: {t}", a.to_json(), t, "assembly"))
                elif getattr(getattr(w, "doc", None), "features", None) and callable(getattr(w.doc, "to_json", None)):
                    out.append((f"Part: {t}", w.doc.to_json(), t, "part"))
            except Exception:                                                # noqa: BLE001
                continue
        return out

    def input_menu(self):
        if self.wb is not None:
            self.import_linked()
            return
        m = QMenu(self)
        opened = self.open_inputs()
        for label, text, name, origin in opened:
            m.addAction(label, lambda _c=False, text=text, name=name, origin=origin: self.set_source_text(text, name, origin))
        if opened:
            m.addSeparator()
        m.addAction("A part or assembly file...", self.input_file)
        if self.p.get("source"):
            m.addSeparator()
            m.addAction("Remove the input", self.remove_source)
        m.exec(self.btn_input.mapToGlobal(self.btn_input.rect().bottomLeft()))

    def input_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Input of the chain", "", "Part or assembly (*.gpd *.gpa)")
        if path:
            self.set_source_file(path)

    def set_source_file(self, path):
        try:
            src = cc.source_from_file(path)
        except cc.ChainError as ex:
            QMessageBox.warning(self, "Input", str(ex))
            return False
        return self.set_source(src)

    def set_source_text(self, text, name, origin):
        try:
            src = cc.source_from_text(text, name, origin)
        except cc.ChainError as ex:
            QMessageBox.warning(self, "Input", str(ex))
            return False
        return self.set_source(src)

    def remove_source(self):
        self.p["source"] = None
        self.p["contacts"]["ignore"] = []
        self.touch()
        self.load_scene()
        self.refresh_all()

    def set_source(self, src):
        """A new input: the path, the pins and the lock stay (the lock becomes out of date: the input changed)."""
        self.p["source"] = src
        self.touch()
        if self.path:
            cc.save(self.p, self.path)
            self.dirty = False
        self.load_scene()
        self.refresh_all(fit=True)
        return True

    def load_scene(self, wait=False):
        """Load the input assembly (without a window).  An input that was loaded before (this window or another, the last few) is there at once; a new one is loaded on a thread of its own and the
        window says so until it is there (load_done); wait=True waits for it (see wait_input).  Where a thread cannot be used the input is loaded here, which only takes longer."""
        src = self.p.get("source")
        self.drop_loader()
        self.scene = None
        text = src.get("asm") if src else None
        if not text:
            return
        sc = cc.cached_scene(text)
        if sc is not None:
            self.scene = sc
            self.scene_ready()
            return
        if os.environ.get("OPARA_CHAIN_SYNC_LOAD") or not self.start_loader(text):
            self.load_here(text)
            return
        self.update_readouts()
        if wait:
            self.wait_input()

    def start_loader(self, text):
        try:
            cc.warm()                                            # (imported here, not on the thread)
            j = LoadJob(text, self.gen)
            j.done.connect(self.load_done)
            j.finished.connect(lambda j=j: self.loader_finished(j))
            self.loader = j
            j.start()
            return True
        except Exception:                                                    # noqa: BLE001
            self.loader = None
            return False

    def load_here(self, text):
        """The input loaded on this thread (no thread to use, or the thread failed)."""
        try:
            self.scene = cc.load_scene(text)
        except cc.ChainError as ex:
            self.say(str(ex), True)
            return
        self.scene_ready()

    def scene_ready(self):
        ids = {b.id for b in self.scene.bodies}
        self.p["contacts"]["ignore"] = [i for i in self.p["contacts"].get("ignore", []) if i in ids]

    def load_done(self, gen, scene, kind, text):
        """The thread is done (on this thread again).  An answer for an input that is not the input any more is not used."""
        if gen != self.gen:
            return
        self.loader = None
        if scene is not None:
            self.scene = scene
            self.scene_ready()
        elif kind == "other":
            src = self.p.get("source")
            self.load_here(src["asm"] if src else "")
        else:
            self.say(text, True)
        self.refresh_all(fit=True)

    def loader_finished(self, j):
        if j in self.old_loaders:
            self.old_loaders.remove(j)
        if j is not self.loader:
            j.deleteLater()

    def drop_loader(self):
        """The input that is loading (if any) is not wanted any more: its answer will not be used, and the window keeps the thread until it ends."""
        self.gen += 1
        j, self.loader = self.loader, None
        if j is not None and j.isRunning():
            self.old_loaders.append(j)

    def wait_input(self, msec=120000):
        """Wait until the input is loaded (the window keeps working).  True when it is (or there is no input).  For scripts and the tests; a person just waits."""
        t0 = time.time()
        while self.loader is not None and (time.time() - t0) * 1000 < msec:
            j = self.loader
            j.wait(20)
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        return self.loader is None

    def shutdown(self):
        """The window is closed: the threads end first (a thread that is deleted while it runs ends the program)."""
        self.timer.stop()
        self.gen += 1
        if self.job is not None:
            self.job.stop = True
            self.job.wait(15000)
        for j in ([self.loader] if self.loader is not None else []) + list(self.old_loaders):
            try:
                j.done.disconnect()
            except TypeError:
                pass
            j.wait(120000)
        self.loader, self.old_loaders = None, []

    # ------------------------------------------------------------------ the steps
    def step_clicked(self, key):
        self.say("")
        self.set_step(key)

    def set_step(self, key, refresh=True):
        if key not in self.pages:
            return
        if key != self.step:
            self.pick = None
            self.ghost = None
        self.step = key
        self.ribbon.select(key, emit=False)
        self.stack.show_key(key)
        if refresh:
            self.fill_all()
            self.refresh_view(fit=False)
        self.arm()

    def arm(self):
        """The view takes clicks while the Path or Pins step waits for one."""
        for b, k in ((self.btn_pick_path, "path"), (self.btn_pick_key, "key"), (self.btn_pick_pin, "pin"), (self.btn_pick_dir, "dir")):
            b.setChecked(self.pick == k)
        hint = {"key": "Click for the new place of the picked key link", "path": "Click to add a key link", "pin": "Click the point for the held link", "dir": "Click a point the chain runs towards from the lock"}.get(self.pick, "")
        self.view.set_mode(self.pick, hint)

    def escape(self):
        if self.pick:
            self.pick = None
            self.say("Picking stopped.")
            self.arm()

    # ------------------------------------------------------------------ what the window shows
    def refresh_all(self, fit=False):
        self.ribbon.select(self.step, emit=False)
        self.stack.show_key(self.step)
        self.fill_all()
        self.refresh_view(fit=fit)
        self.arm()

    def fill_all(self):
        """Every widget of every step from the project (the pages are made once and filled again from the data)."""
        self.last_key = self.state_key()
        self.busy = True
        try:
            self.fill_input()
            self.fill_path()
            self.fill_link()
            self.fill_pins()
            self.fill_solve()
            self.fill_output()
        finally:
            self.busy = False
        self.update_readouts()
        for pg in self.pages.values():
            pg.body.layout().invalidate()
        self.stack.updateGeometry()

    def fill_input(self):
        C = self.p["contacts"]
        self.chk_contact.setChecked(bool(C.get("assembly", True)))
        self.lst_bodies.clear()
        if self.scene is not None:
            skip = set(C.get("ignore") or [])
            for b in self.scene.bodies:
                it = QListWidgetItem(b.name)
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Unchecked if b.id in skip else Qt.CheckState.Checked)
                it.setData(Qt.ItemDataRole.UserRole, b.id)
                self.lst_bodies.addItem(it)
        self.lst_bodies.setEnabled(bool(C.get("assembly", True)) and self.scene is not None)
        fl = C.get("floor", {})
        self.chk_floor.setChecked(bool(fl.get("on")))
        self.ed_floor.setText(fmt(fl.get("z", 0.0)))
        self.ed_floor.setEnabled(bool(fl.get("on")))
        self.lbl_unit_floor.setText(unitctl.length_unit())
        self.ed_fric.setText(unitctl.num(C.get("friction", 0.5), 3))
        self.btn_new.setVisible(self.wb is None)
        self.btn_example.setVisible(True)

    def fill_path(self):
        seg_set(self.seg_mode, self.p["path"].get("mode", "spline"))
        sel = self.tbl_path.currentRow()
        self.fill_key_readouts()
        if 0 <= sel < len(self.p["path"]["points"]):
            self.tbl_path.selectRow(sel)
        self.key_selected()

    def key_info(self):
        """(link, layout, (lo, hi) bend limits) of the path as it stands, or None when it cannot be laid yet (a link or a path that is not usable)."""
        try:
            lk = cc.link_params(self.p)
            lay = cc.path_layout(self.p, None, lk)
        except cc.ChainError:
            return None
        try:
            lim = cc.bend_limits(lk)
        except Exception:                                                              # noqa: BLE001
            lim = None
        return lk, lay, lim

    def fill_key_readouts(self):
        """The table of key links: the key and its link, what is set on it, and for the stretch up to the next one: the links, how far the spacing is from the usual, the sharpest bend."""
        t = self.tbl_path
        ks = cc.keys_of(self.p)
        info = self.key_info()
        t.blockSignals(True)
        t.setRowCount(len(ks))
        for r in range(len(ks)):
            for c in range(5):
                if t.item(r, c) is None:
                    it = QTableWidgetItem("")
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    t.setItem(r, c, it)
        for r, k in enumerate(ks):
            lab = f"{r + 1}"
            what = []
            if k["turn"][0] or k["turn"][1]:
                what.append("turn")
            if abs(k["pull"] - 1.0) > 1e-9:
                what.append("pull")
            if k["hold"] == "lock":
                what.append("lock")
            if k["roll"] is not None:
                what.append("roll")
            if info is not None and r < len(info[1]["kn"]):
                lab = f"{r + 1}  (link {int(info[1]['kn'][r]) + 1})"
            vals = [lab, ", ".join(what) if what else "auto", "", "", ""]
            if info is not None and r < len(info[1]["counts"]):
                lay, lim = info[1], info[2]
                vals[2] = str(int(lay["counts"][r]))
                vals[3] = f"{lay['stretch'][r] * 100:+.1f} %"
                vals[4] = f"{lay['bend'][r]:.1f} deg"
            for c, v in enumerate(vals):
                it = t.item(r, c)
                if it is not None:
                    it.setText(v)
                    it.setForeground(QBrush(QColor(K.INK)))
            if info is not None and r < len(info[1]["counts"]) and info[2] is not None:
                b = info[1]["bend"][r]
                col = K.BAD if b > info[2][1] else K.INK
                t.item(r, 4).setForeground(QBrush(QColor(col)))
        t.blockSignals(False)

    def key_selected(self):
        """The fields under the table show the key link that is picked."""
        r = self.tbl_path.currentRow()
        pts = self.p["path"]["points"]
        box = self.box_key
        if not (0 <= r < len(pts)):
            box.hide()
            self.update_key_buttons()
            return
        ks = cc.keys_of(self.p)
        k = ks[r]
        info = self.key_info()
        nl = f"  (link {int(info[1]['kn'][r]) + 1})" if info is not None and r < len(info[1]["kn"]) else ""
        box.setTitle(f"Key {r + 1}{nl}")
        was = self.busy
        self.busy = True
        for c, key in enumerate(("kx", "ky", "kz")):
            self.ed_k[key].setText(fmt(pts[r][c]))
        self.ed_k["kh"].setText(unitctl.num(k["turn"][0], 4))
        self.ed_k["kt"].setText(unitctl.num(k["turn"][1], 4))
        self.ed_k["kr"].setText("" if k["roll"] is None else unitctl.num(k["roll"], 4))
        self.ed_k["kr"].setEnabled(k["hold"] == "lock")
        self.ed_k["kpull"].setText(unitctl.num(k["pull"], 4))
        self.lbl_k_unit.setText(unitctl.length_unit())
        seg_set(self.seg_khold, k["hold"])
        self.busy = was
        box.show()
        self.key_warning()
        self.update_key_buttons()

    def key_warning(self):
        """Under the fields of a key link: when the links beside it start further out of line than any two links can bend."""
        r = self.tbl_path.currentRow()
        info = self.key_info()
        txt = ""
        if info is not None and info[2] is not None and 0 <= r < len(self.p["path"]["points"]):
            lay, (lo, hi) = info[1], info[2]
            near = [lay["bend"][i] for i in (r - 1, r) if 0 <= i < len(lay["bend"])]
            if near and max(near) > hi:
                txt = (f"Starts too sharp: the links here start {max(near):.0f} deg out of line from one to the next, and these links bend {lo:.0f} to {hi:.0f} deg at most (it depends on which "
                       f"way the joint bends).  The solver straightens it unless the key link is locked.")
        self.lbl_kwarn.setText(txt)

    def update_key_buttons(self):
        r = self.tbl_path.currentRow()
        have = 0 <= r < len(self.p["path"]["points"])
        self.btn_key_auto.setEnabled(have and cc.key_is_set(cc.keys_of(self.p)[r]))

    def fill_link(self):
        L, N = self.p["link"], self.p["count"]
        i = self.cmb_style.findData(L.get("style", "standard"))
        for k in range(self.cmb_style.count()):
            self.cmb_style.setItemText(k, cs.STYLES[self.cmb_style.itemData(k)][0])
        self.cmb_style.setCurrentIndex(max(i, 0))
        self.ed_wire.setText(fmt(L.get("wire", 5.0)))
        u = unitctl.length_unit()
        for lab in (self.lbl_wire_unit, self.lbl_len_unit, self.lbl_wid_unit):
            lab.setText(u)
        for key, ed in (("len", self.ed_len), ("wid", self.ed_wid)):
            v = str(L.get(key, "")).strip()
            ed.setText(fmt(float(v)) if v else "")
        seg_set(self.seg_count, N.get("mode", "fit"))
        self.ed_n.setText(str(N.get("n", 30)))
        self.ed_n.setEnabled(N.get("mode") == "fixed")
        try:
            lk = cc.link_params(self.p)
            self.ed_len.setPlaceholderText(f"{fmt(cs.STYLES[lk['style']][1] * lk['d'] + lk['d'])} {u}")
            self.ed_wid.setPlaceholderText(f"{fmt(cs.STYLES[lk['style']][2] * lk['d'] + lk['d'])} {u}")
            if lk["custom"] and i >= 0:
                self.cmb_style.setItemText(i, f"Custom (from {cs.STYLES[lk['style']][0]})")
        except cc.ChainError:
            pass

    @staticmethod
    def pin_end_text(pin):
        """What the End column says: where the pin goes through the link, or both for a lock."""
        if pin.get("hold") == "lock":
            return "both"
        side = cc.pin_side(pin)
        where = pin.get("link", "start")
        if (where == "start" and side < 0) or (where == "end" and side > 0):
            return "outer"
        return "start side" if side < 0 else "end side"

    def pin_row(self, pin):
        where = pin.get("link", "start")
        link = where if where in ("start", "end") else str(int(where) + 1)
        pt = pin.get("point")
        return [link, "Lock" if pin.get("hold") == "lock" else "Pin", self.pin_end_text(pin)] + ([fmt(v) for v in pt] if pt else ["", "", ""])

    def fill_pins(self, box=True):
        t = self.tbl_pins
        pins = self.p.get("pins") or []
        sel = t.currentRow()
        t.blockSignals(True)
        t.setRowCount(len(pins))
        u = unitctl.length_unit()
        t.setHorizontalHeaderLabels(["Link", "Hold", "End", f"X ({u})", f"Y ({u})", f"Z ({u})"])
        for r, pin in enumerate(pins):
            for c, text in enumerate(self.pin_row(pin)):
                it = QTableWidgetItem(text)
                if c in (1, 2):
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                t.setItem(r, c, it)
        t.blockSignals(False)
        if 0 <= sel < len(pins):
            t.selectRow(sel)
        if box:
            self.fill_held_box()

    def sel_pin(self):
        r = self.tbl_pins.currentRow()
        return r if 0 <= r < len(self.p.get("pins") or []) else -1

    def fill_held_box(self):
        """The fields under the table for the picked row (Pin or Lock)."""
        r = self.sel_pin()
        box = self.box_held
        box.setVisible(r >= 0)
        self.btn_pick_dir.setVisible(r >= 0 and self.p["pins"][r].get("hold") == "lock")
        if r < 0:
            return
        pin = self.p["pins"][r]
        lock = pin.get("hold") == "lock"
        where = pin.get("link", "start")
        name = where if where in ("start", "end") else str(int(where) + 1)
        box.setTitle(f"Link {name}: {'Lock' if lock else 'Pin'}")
        self.busy_box = True
        try:
            seg_set(self.seg_hold, "lock" if lock else "pin")
            seg_set(self.seg_side, "start" if cc.pin_side(pin) < 0 else "end")
            u = unitctl.length_unit()
            fl = self.box_form
            fl.labelForField(self.ed_hp[0].parentWidget()).setText(f"Link's centre ({u})" if lock else f"End's centre ({u})")
            fl.labelForField(self.ed_hax[0].parentWidget()).setText("Flat side faces" if lock else "Peg direction (optional)")
            fl.setRowVisible(self.seg_side, not lock)
            fl.setRowVisible(self.row_hdir, lock)
            pt = pin.get("point")
            for e, v in zip(self.ed_hp, pt if pt else ["", "", ""]):
                e.setText(fmt(v) if v != "" else "")
            for eds, key in ((self.ed_hax, "axis"), (self.ed_hdir, "dir")):
                v = pin.get(key)
                for e, c in zip(eds, v if v else ["", "", ""]):
                    e.setText(unitctl.num(c, 4) if c != "" else "")
        finally:
            self.busy_box = False

    def fill_solve(self):
        g = tuple(float(v) for v in self.p.get("gravity", (0, 0, -1)))
        k = next((i for i, (_l, v) in enumerate(GRAVITY) if np.allclose(v, g)), 0)
        self.cmb_gravity.setCurrentIndex(k)
        S = self.p.get("solve", {})
        seg_set(self.seg_orient, "free" if S.get("free") else "alt")
        self.ed_alpha.setText(unitctl.num(S.get("alpha", 0.3), 4))
        self.ed_alpha.setEnabled(bool(S.get("free")))
        self.ed_seconds.setText(unitctl.num(S.get("seconds", 90.0), 6))
        self.ed_steps.setText(str(int(S.get("steps", 6000))))

    def fill_output(self):
        self.chk_only.setChecked(bool(self.p["output"].get("chain_only")))
        self.chk_only.setEnabled(bool(self.p.get("source")))

    def refresh_input(self):
        src = self.p.get("source")
        if not src and self.wb is not None:
            self.lbl_input.setText("No input assembly (optional).  Wire a Part, Assembly, Truss or Fence block into this block's Source cell and press Import in the Input step.")
        elif not src:
            self.lbl_input.setText("No input assembly (optional).  The chain can also hang free: lay a path and solve.")
        else:
            n = len(self.scene.bodies) if self.scene is not None else 0
            bad = f"  ({len(self.scene.errors)} could not be built)" if self.scene is not None and self.scene.errors else ""
            if self.loader is not None:
                self.lbl_input.setText(f"Input: {src['name']} ({src.get('origin', 'assembly')}) - loading the parts...")
            else:
                self.lbl_input.setText(f"Input: {src['name']} ({src.get('origin', 'assembly')}, {n} part{'s' if n != 1 else ''}){bad}")
            self.lbl_input.setToolTip("\n".join(self.scene.errors) if self.scene is not None else "")

    def update_readouts(self):
        """The things that follow from the data: the labels, the enabled buttons."""
        self.refresh_input()
        st, text = cc.status(self.p)
        col = {"none": K.MUTED, "locked": K.GOOD, "stale": K.WARN}[st]
        self.lbl_lock.setStyleSheet(f"color:{col}; font-weight:600;")
        self.lbl_lock.setText(text)
        self.btn_unlock.setEnabled(st != "none")
        have = self.fresh_result() is not None
        self.btn_lock.setEnabled(have and self.job is None)
        self.btn_solve.setEnabled(self.job is None and self.loader is None)
        self.btn_solve.setToolTip("Let the chain hang from the path until it is at rest" if self.loader is None else "The input is still loading")
        self.btn_cancel.setEnabled(self.job is not None)
        self.btn_del_pt.setEnabled(self.tbl_path.currentRow() >= 0)
        self.fill_key_readouts()
        self.key_warning()
        self.update_key_buttons()
        self.btn_del_pin.setEnabled(self.tbl_pins.currentRow() >= 0)
        self.btn_clear_pt.setEnabled(bool(self.p["path"]["points"]))
        # the path
        try:
            poly = cc.path_polyline(self.p)
            ln = cs.path_length(poly)
            self.lbl_path.setText(f"{len(self.p['path']['points'])} key links, {cc.link_count(self.p, poly)} links along {unitctl.length_text(ln, 5)}.")
            self.lbl_path.setStyleSheet(f"color:{K.MUTED};")
        except cc.ChainError as ex:
            self.lbl_path.setText(str(ex))
            self.lbl_path.setStyleSheet(f"color:{K.WARN};")
        # the link
        try:
            lk = cc.link_params(self.p)
            n = cc.link_count(self.p)
            u = unitctl.length_unit()
            lt = unitctl.length_text
            d, r = lk["d"], lk["wid"] / 2
            self.lbl_made["opening"].setText(f"{fmt(lk['li'])} x {fmt(lk['wi'])} {u}")
            self.lbl_made["outside"].setText(f"{fmt(lk['len'] + d)} x {fmt(lk['wid'] + d)} {u}")
            self.lbl_made["straight"].setText(f"{fmt(lk['len'] - lk['wid'])} {u} each side")
            self.lbl_made["radius"].setText(f"{fmt(r)} {u}, half the width")
            self.lbl_made["pitch"].setText(f"{fmt(lk['li'])} {u}, the length of the opening")
            self.lbl_link.setText(f"{n} links, about {lt(n * lk['li'], 4)} of chain.")
            self.err_link.setText("")
        except cc.ChainError as ex:
            for l in self.lbl_made.values():
                l.setText("")
            self.lbl_link.setText("")
            self.err_link.setText(str(ex))
        self.lbl_result.setText(self.result_html())
        lk = self.p.get("lock")
        n = len(lk["links"]) if lk else 0
        alone = self.p["output"].get("chain_only") or not self.p.get("source")
        self.lbl_output.setText(f"The output is {'the chain alone' if alone else 'the input assembly and the chain'}: {n} links, all of one link part." if n
                                else "Nothing to give on yet: solve the chain and lock it.")
        self.btn_save_asm.setEnabled(n > 0)

    def units_changed(self, *a):
        if getattr(self, "busy", False):
            return
        self.fill_all()

    def refresh_view(self, fit=False):
        if self.view.plotter is None:
            return
        self.view.draw(fit)

    # ------------------------------------------------------------------ what the view shows
    def fresh_result(self):
        """The last Solve when it is of the chain as it is now (nothing it depends on was changed since), else None."""
        if self.result is not None and self.result_sig == cc.signature(self.p):
            return self.result
        return None

    def shown_links(self):
        r = self.fresh_result()
        if r is not None:
            return r["links"]
        lk = self.p.get("lock")
        return lk["links"] if lk else []

    def shown_locked(self):
        return self.fresh_result() is None and bool(self.p.get("lock"))

    # ------------------------------------------------------------------ editing the input and contacts
    def state_key(self):
        """What the person edits, as text (to tell an edit from a field that was only visited)."""
        p = self.p
        return json.dumps([p["path"], p["link"], p["count"], p["pins"], p["contacts"], p.get("gravity"), p.get("solve"), p["output"], p.get("name")], sort_keys=True, default=str)

    def changed(self, view=True):
        """Something of the project changed: it is not saved, the lock may be out of date, the picture and the readouts follow."""
        key = self.state_key()
        if key == self.last_key:
            return
        self.last_key = key
        self.touch()
        self.update_readouts()
        if view:
            self.refresh_view(fit=False)

    def contact_toggled(self, on):
        if self.busy:
            return
        self.p["contacts"]["assembly"] = bool(on)
        self.lst_bodies.setEnabled(bool(on) and self.scene is not None)
        self.changed()

    def body_toggled(self, item):
        if self.busy:
            return
        skip = set(self.p["contacts"].get("ignore") or [])
        bid = item.data(Qt.ItemDataRole.UserRole)
        (skip.discard if item.checkState() == Qt.CheckState.Checked else skip.add)(bid)
        self.p["contacts"]["ignore"] = sorted(skip)
        self.changed()

    def floor_changed(self, *a):
        if self.busy:
            return
        fl = self.p["contacts"]["floor"]
        fl["on"] = self.chk_floor.isChecked()
        try:
            fl["z"] = read_len(self.ed_floor.text())
        except ValueError:
            self.say("The height of the floor is not a number.", True)
        self.ed_floor.setEnabled(fl["on"])
        self.ed_floor.setText(fmt(fl["z"]))
        self.changed()

    def friction_changed(self):
        if self.busy:
            return
        try:
            v = float(self.ed_fric.text().replace(",", "."))
            if not 0 <= v <= 2:
                raise ValueError
            self.p["contacts"]["friction"] = v
        except ValueError:
            self.say("Friction is a number from 0 to 2.", True)
        self.ed_fric.setText(unitctl.num(self.p["contacts"]["friction"], 3))
        self.changed(view=False)

    # ------------------------------------------------------------------ the path
    def mode_picked(self, v):
        if self.busy:
            return
        self.p["path"]["mode"] = v
        self.changed()

    def key_edited(self, key):
        """A field of the picked key link was typed over."""
        if self.busy:
            return
        r = self.tbl_path.currentRow()
        pts = self.p["path"]["points"]
        if not (0 <= r < len(pts)):
            return
        e = self.ed_k[key]
        if key != "kr":
            self.key_snapshot()
        try:
            if key in ("kx", "ky", "kz"):
                pts[r]["xyz".index(key[1])] = round(read_len(e.text()), 6)
            elif key in ("kh", "kt"):
                v = float(e.text().strip().replace(",", "."))
                turn = list(cc.keys_of(self.p)[r]["turn"])
                turn[0 if key == "kh" else 1] = v
                if abs(turn[1]) > 89.0:
                    raise ValueError
                cc.set_key(self.p, r, turn=turn)
            elif key == "kr":
                t = e.text().strip()
                cc.set_key(self.p, r, roll=None if not t else float(t.replace(",", ".")))
            elif key == "kpull":
                v = float(e.text().strip().replace(",", "."))
                if not 0.1 <= v <= 5.0:
                    raise ValueError
                cc.set_key(self.p, r, pull=v)
        except ValueError:
            self.say({"kt": "A tilt is a number of degrees between -89 and 89.", "kpull": "A pull is a number between 0.1 and 5."}.get(key, "That is not a usable number."), True)
        self.fill_key_readouts()
        self.key_selected()
        self.changed()

    # ------------------------------------------------------------------ the arrows and rings in the view
    def key_row_changed(self):
        """Another key link was picked in the table: its fields, and its handles in the view; the dashed path before belongs to the one that was picked."""
        self.ghost = None
        self.key_selected()
        if not self.busy:
            self.refresh_view(fit=False)

    def key_snapshot(self):
        """Keep the path as it is (the view draws it dashed) until another key link is picked: the first change of a key link calls this, the later ones find it kept."""
        if self.ghost is None:
            try:
                self.ghost = np.array(cc.path_polyline(self.p), float)
            except cc.ChainError:
                pass

    def drag_tool(self, which):
        """The Drag to move / Drag to rotate buttons: what the left mouse button does in the view (neither: it moves, and the right button rotates, as in the assembly)."""
        on = self.btn_tool_move.isChecked() if which == "move" else self.btn_tool_rotate.isChecked()
        self.view.tool = which if on else None
        self.btn_tool_move.setChecked(self.view.tool == "move")
        self.btn_tool_rotate.setChecked(self.view.tool == "rotate")
        self.say({"move": "Drag to move: drag a key link in the view (Esc to stop).", "rotate": "Drag to rotate: drag a key link in the view (Esc to stop)."}.get(self.view.tool, ""))

    def pick_key(self, i):
        """A key link was clicked in the view: it is the one picked in the table."""
        if 0 <= i < self.tbl_path.rowCount():
            self.tbl_path.selectRow(i)

    def key_drag_begin(self, i, kind):
        """A key link is taken in the view.  Returns what the drag works on: (centre, direction, flat side), the flat side None unless the key link is locked; None when this drag cannot start
        (a rotation of a key link that has no direction yet)."""
        pts = self.p["path"]["points"]
        if not (0 <= i < len(pts)):
            return None
        if self.tbl_path.currentRow() != i:
            self.tbl_path.selectRow(i)
        k = cc.keys_of(self.p)[i]
        try:
            dirs = cc.key_directions(self.p)
            v = dirs[i] if len(dirs) == len(pts) and float(np.linalg.norm(dirs[i])) > 0.5 else None
        except cc.ChainError:
            v = None
        if kind == "rotate" and (v is None or cc.auto_direction(self.p, i) is None):
            self.say("This key link has no direction to turn: it needs a second key link, and a path that is not made of straight pieces.", True)
            return None
        had = self.ghost is not None
        self.key_snapshot()
        self.drag0 = {"r": i, "kind": kind, "points": json.loads(json.dumps(self.p["path"]["points"])), "keys": json.loads(json.dumps(self.p["path"].get("keys"))), "roll": k["roll"],
                      "v": None if v is None else np.array(v, float), "ghost_new": not had}
        f = cc.flat_axis(v, k["roll"] or 0.0) if (v is not None and k["hold"] == "lock") else None
        return np.array(pts[i], float), (np.array([1.0, 0.0, 0.0]) if v is None else np.array(v, float)), f

    def key_drag_apply(self, pt, v, f):
        """The key link being dragged is at pt, runs in direction v and faces f (chain_drag.KeyDrag.cur): the project follows."""
        d = getattr(self, "drag0", None)
        if d is None or d["r"] >= len(self.p["path"]["points"]):
            return
        r = d["r"]
        self.p["path"]["points"][r] = [round(float(c), 3) for c in pt]
        if d["kind"] == "rotate" and d["v"] is not None:
            tn = cc.turn_for(self.p, r, v)
            if tn is not None:
                cc.set_key(self.p, r, turn=tn)
                if f is not None:
                    v2 = cc.key_directions(self.p)[r]
                    roll = round(cc.roll_for(v2, f), 3)
                    if d["roll"] is not None or abs(roll) > 0.5:
                        cc.set_key(self.p, r, roll=roll)
            else:
                self.say("A straight-line path has no direction to turn: a key link only moves.", True)
        self.fill_key_readouts()
        self.key_selected()
        self.changed()

    def key_drag_end(self, commit=True):
        """The drag is over.  Not committed (Esc): the key link goes back to where it was."""
        d, self.drag0 = getattr(self, "drag0", None), None
        if d is not None and not commit:
            self.p["path"]["points"] = d["points"]
            if d["keys"] is None:
                self.p["path"].pop("keys", None)
            else:
                self.p["path"]["keys"] = d["keys"]
            if d["ghost_new"]:
                self.ghost = None
            self.fill_key_readouts()
            self.key_selected()
            self.changed()
            self.say("Drag cancelled.")
        self.refresh_view(fit=False)

    def key_hold_picked(self, v):
        if self.busy:
            return
        r = self.tbl_path.currentRow()
        if 0 <= r < len(self.p["path"]["points"]):
            cc.set_key(self.p, r, hold=v)
            self.fill_key_readouts()
            self.key_selected()
            self.changed()

    def key_auto(self):
        r = self.tbl_path.currentRow()
        if 0 <= r < len(self.p["path"]["points"]):
            self.key_snapshot()
            cc.reset_key(self.p, r)
            self.fill_key_readouts()
            self.key_selected()
            self.changed()

    def toggle_pick_path(self):
        self.pick = "path" if self.btn_pick_path.isChecked() else None
        self.say("Click in the view to add key links along the path.  Esc when done." if self.pick else "")
        self.arm()

    def toggle_pick_key(self):
        self.pick = "key" if self.btn_pick_key.isChecked() and self.tbl_path.currentRow() >= 0 else None
        self.say("Click in the view for the new place of the key link.  Esc when done." if self.pick else "")
        self.arm()

    def add_point(self):
        pts = self.p["path"]["points"]
        try:
            step = cc.link_params(self.p)["li"] * 2
        except cc.ChainError:
            step = 20.0
        self.ghost = None
        cc.add_point(self.p, [0.0, 0.0, 0.0] if not pts else [round(pts[-1][0] + step, 6), pts[-1][1], pts[-1][2]])
        self.fill_path()
        self.tbl_path.selectRow(len(pts) - 1)
        self.changed()

    def remove_point(self):
        r = self.tbl_path.currentRow()
        if 0 <= r < len(self.p["path"]["points"]):
            self.ghost = None
            cc.remove_point(self.p, r)
            self.fill_path()
            self.changed()

    def clear_points(self):
        self.ghost = None
        cc.clear_points(self.p)
        self.fill_path()
        self.changed()

    # ------------------------------------------------------------------ the link
    def style_changed(self, *a):
        if self.busy:
            return
        self.p["link"]["style"] = self.cmb_style.currentData()
        self.fill_link()
        self.changed()

    def count_mode_picked(self, v):
        if self.busy:
            return
        self.p["count"]["mode"] = v
        self.ed_n.setEnabled(v == "fixed")
        self.changed()

    def link_edited(self, key):
        if self.busy:
            return
        L = self.p["link"]
        try:
            if key == "wire":
                v = read_len(self.ed_wire.text())
                if v <= 0:
                    raise ValueError
                L["wire"] = v
            elif key in ("len", "wid"):
                t = (self.ed_len if key == "len" else self.ed_wid).text().strip()
                L[key] = "" if not t else read_len(t)
            elif key == "n":
                v = int(float(self.ed_n.text()))
                if v < 3:
                    raise ValueError
                self.p["count"]["n"] = v
        except ValueError:
            self.say("That is not a usable number.", True)
        self.busy = True
        self.fill_link()
        self.busy = False
        self.changed()

    # ------------------------------------------------------------------ the pins
    def pin_selected(self):
        if self.busy:
            return
        self.fill_held_box()
        self.update_readouts()
        if self.pick in ("pin", "dir"):
            self.pick = None
            self.arm()

    def pin_edited(self, item):
        if self.busy:
            return
        r, c = item.row(), item.column()
        pins = self.p["pins"]
        pin = pins[r]
        text = item.text().strip()
        try:
            if c == 0:
                low = text.lower()
                if low in ("start", "end"):
                    pin["link"] = low
                else:
                    k = int(text)
                    if k < 1:
                        raise ValueError
                    pin["link"] = k - 1
            elif c in (3, 4, 5):
                cells = [self.tbl_pins.item(r, k).text().strip() for k in (3, 4, 5)]
                if all(not x for x in cells):
                    pin["point"] = None
                else:
                    pin["point"] = [round(read_len(x or "0"), 6) for x in cells]
        except ValueError:
            self.say("A held link is start, end or a number; a point has three numbers.", True)
        self.busy = True
        self.fill_pins()
        self.busy = False
        self.changed()

    def held_edited(self, key):
        """One of the three fields of the picked row: its point, its peg or flat side, or the direction of a lock."""
        if self.busy or getattr(self, "busy_box", False):
            return
        r = self.sel_pin()
        if r < 0:
            return
        pin = self.p["pins"][r]
        eds, name, length = {"hp": (self.ed_hp, "point", True), "hax": (self.ed_hax, "axis", False), "hdir": (self.ed_hdir, "dir", False)}[key]
        cells = [e.text().strip() for e in eds]
        bad = False
        try:
            if all(not c for c in cells):
                pin[name] = None
            elif length:
                pin[name] = [round(read_len(c or "0"), 6) for c in cells]
            else:
                v = [float(c.replace(",", ".") or "0") for c in cells]
                if not any(v):
                    if all(cells):                                                   # all three typed and all zero: not a direction
                        raise ValueError
                    return                                                           # still being typed
                pin[name] = [round(c, 6) for c in v]
        except ValueError:
            bad = True
            self.say("A point has three numbers; a direction is x y z (not all zero).", True)
        self.busy = True
        self.fill_pins(box=bad)                                                      # the fields keep what is being typed unless it was refused
        self.busy = False
        self.changed()

    def link_index(self, pin, n=None):
        """The 0-based link a pin holds (start 0, end the last)."""
        where = pin.get("link", "start")
        if where == "start":
            return 0
        if where == "end":
            return (n if n is not None else cc.link_count(self.p)) - 1
        return int(where)

    def suggest_for(self, pin):
        """The place, direction and flat side of the link a held row is on, from the last result or the path (None when the path is not laid)."""
        try:
            return cc.suggest_lock(self.p, self.link_index(pin), self.fresh_result())
        except (cc.ChainError, ValueError, IndexError):
            return None

    def straight_mm(self):
        try:
            return cc.straight_mm(cc.link_params(self.p))
        except cc.ChainError:
            return 0.0

    def hold_picked(self, v):
        """Pin / Lock for the picked row: a lock takes the link's place, direction and flat side from where the link is now; a pin takes the centre of the curve at its end."""
        if self.busy:
            return
        r = self.sel_pin()
        if r < 0:
            return
        pin = self.p["pins"][r]
        if (pin.get("hold") == "lock") == (v == "lock"):
            return
        hs = self.straight_mm() / 2
        if v == "lock":
            sg = self.suggest_for(pin)
            if sg is None:
                self.say("Lay the path first: a lock takes the place and direction of the link from it.", True)
                self.fill_held_box()
                return
            pin["hold"], pin["point"], pin["dir"] = "lock", sg["point"], sg["dir"]
            pin["axis"] = pin.get("axis") or sg["axis"]
        else:
            c, d = pin.get("point"), pin.get("dir")
            if c is not None and d is not None:
                pin["point"] = [round(float(a) + cc.pin_side(pin) * hs * float(b), 6) for a, b in zip(c, d)]
            pin["hold"] = "pin"
            pin.pop("dir", None)
        self.fill_pins()
        self.changed()

    def side_picked(self, v):
        if self.busy:
            return
        r = self.sel_pin()
        if r < 0:
            return
        pin = self.p["pins"][r]
        pin["side"] = v
        self.fill_pins()
        self.changed()

    def add_held(self, lock):
        n = 3
        try:
            n = cc.link_count(self.p)
        except cc.ChainError:
            pass
        k = len(self.p["pins"])
        pin = {"link": max(n // 2, 1) if k >= 2 else "end", "point": None, "axis": None}
        sg = self.suggest_for(pin)
        if lock:
            pin["hold"] = "lock"
            if sg is not None:
                pin["point"], pin["dir"], pin["axis"] = sg["point"], sg["dir"], sg["axis"]
        elif sg is not None and pin["link"] not in ("start", "end"):
            hs = self.straight_mm() / 2
            pin["point"] = [round(float(a) - hs * float(b), 6) for a, b in zip(sg["point"], sg["dir"])]
        self.p["pins"].append(pin)
        self.fill_pins()
        self.tbl_pins.selectRow(len(self.p["pins"]) - 1)
        self.changed()

    def add_pin(self):
        self.add_held(False)

    def add_lock(self):
        self.add_held(True)

    def remove_pin(self):
        r = self.tbl_pins.currentRow()
        if 0 <= r < len(self.p["pins"]):
            del self.p["pins"][r]
            self.fill_pins()
            self.changed()

    def reset_pins(self):
        self.p["pins"] = [{"link": "start", "point": None, "axis": None}, {"link": "end", "point": None, "axis": None}]
        self.fill_pins()
        self.changed()

    def toggle_pick_pin(self):
        if self.btn_pick_pin.isChecked() and self.tbl_pins.currentRow() < 0:
            self.btn_pick_pin.setChecked(False)
            self.say("Pick a pin in the list first.")
            return
        self.pick = "pin" if self.btn_pick_pin.isChecked() else None
        self.say("Click in the view for the point of the picked pin." if self.pick else "")
        self.arm()

    def toggle_pick_dir(self):
        r = self.sel_pin()
        if self.btn_pick_dir.isChecked() and (r < 0 or self.p["pins"][r].get("hold") != "lock" or self.p["pins"][r].get("point") is None):
            self.btn_pick_dir.setChecked(False)
            self.say("Pick a lock with a place in the list first.")
            return
        self.pick = "dir" if self.btn_pick_dir.isChecked() else None
        self.say("Click in the view for a point the chain runs towards from the picked lock." if self.pick else "")
        self.arm()

    def view_picked(self, mode, pt):
        """A click in the view took this point (mm)."""
        pt = [round(float(v), 3) for v in pt]
        if mode == "path":
            self.ghost = None
            cc.add_point(self.p, pt)
            self.fill_path()
            self.changed()
            self.say(f"Key link {len(self.p['path']['points'])} added.")
        elif mode == "key":
            r = self.tbl_path.currentRow()
            if 0 <= r < len(self.p["path"]["points"]):
                self.key_snapshot()
                self.p["path"]["points"][r] = pt
                self.pick = None
                self.fill_path()
                self.changed()
                self.arm()
                self.say(f"Key link {r + 1} moved to the picked point.")
        elif mode == "pin":
            r = self.tbl_pins.currentRow()
            if 0 <= r < len(self.p["pins"]):
                self.p["pins"][r]["point"] = pt
                self.pick = None
                self.fill_pins()
                self.changed()
                self.arm()
                self.say(f"Held link {r + 1} moved to the picked point.")
        elif mode == "dir":
            r = self.sel_pin()
            if r >= 0 and self.p["pins"][r].get("point") is not None:
                v = np.array(pt, float) - np.array(self.p["pins"][r]["point"], float)
                if float(np.linalg.norm(v)) < 1e-6:
                    self.say("That is the lock's own point: pick another one.", True)
                    return
                self.p["pins"][r]["dir"] = [round(float(c), 5) for c in v / np.linalg.norm(v)]
                self.pick = None
                self.fill_pins()
                self.changed()
                self.arm()
                self.say(f"The lock on link {r + 1} now runs towards the picked point.")

    # ------------------------------------------------------------------ solving
    def gravity_changed(self, *a):
        if self.busy:
            return
        self.p["gravity"] = list(GRAVITY[self.cmb_gravity.currentIndex()][1])
        self.changed()

    def orient_picked(self, value):
        if self.busy:
            return
        S = self.p["solve"]
        if value == "free":
            S["free"] = True
        else:
            S.pop("free", None)
        self.fill_solve()
        self.changed()

    def solve_settings_edited(self):
        if self.busy:
            return
        S = self.p["solve"]
        try:
            S["seconds"] = max(float(self.ed_seconds.text().replace(",", ".")), 1.0)
            S["steps"] = max(int(float(self.ed_steps.text())), 100)
            a = float(self.ed_alpha.text().replace(",", ".")) if self.ed_alpha.text().strip() else 0.3
            S["alpha"] = min(max(a, 0.02), 1.0)
        except ValueError:
            self.say("The limits are numbers.", True)
        self.fill_solve()
        self.touch()

    def make_job(self):
        """The job for the solver (read on this thread), or None with the reason said."""
        bad = cc.problems_of(self.p)
        if bad:
            self.say("Not ready: " + "; ".join(bad), True)
            return None
        if self.p.get("source") and self.scene is None:
            if self.loader is not None:
                self.wait_input()
            else:
                self.load_scene(wait=True)
        try:
            return cc.prepare(self.p, self.scene)
        except cc.ChainError as ex:
            self.say(str(ex), True)
            return None

    def start_solve(self):
        if self.job is not None:
            return
        job = self.make_job()
        if job is None:
            return
        self.pick = None
        self.arm()
        self.cancelled = False
        self.sig_at_start = cc.signature(self.p)
        self.t0 = time.time()
        self.job = SolveJob(job, self.chk_polish.isChecked())
        self.job.done.connect(self.solve_done)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.say(f"Solving {job['n']} links...")
        self.update_readouts()
        self.job.start()
        self.timer.start()

    def tick(self):
        j = self.job
        if j is None:
            self.timer.stop()
            return
        self.bar.setValue(int(100 * min(j.it / max(j.total, 1), 1.0)))

    def cancel_solve(self):
        if self.job is not None:
            self.job.stop = True
            self.cancelled = True
            self.say("Stopping...")

    def solve_done(self, res, err):
        j, self.job = self.job, None
        self.timer.stop()
        if j is not None:
            j.wait()
            j.deleteLater()
        self.bar.setValue(100 if res is not None else 0)
        if res is None:
            self.say(f"The chain could not be solved: {err}", True)
            self.update_readouts()
            return
        if self.sig_at_start != cc.signature(self.p):
            self.say("The chain was changed while it was solving: the result is not used.  Solve again.", True)
            self.update_readouts()
            return
        self.apply_result(res)
        self.say(("Stopped early.  " if self.cancelled else "") + f"Solved in {time.time() - self.t0:.0f} s.")

    def apply_result(self, res):
        self.result, self.result_sig = res, cc.signature(self.p)
        self.update_readouts()
        self.refresh_view(fit=False)

    def solve_now(self, polish=True):
        """Solve on this thread (for the tests and for scripts).  Returns the result, or None when it could not be solved."""
        job = self.make_job()
        if job is None:
            return None
        self.cancelled = False
        try:
            res = cc.run_job(job, None, polish)
        except cc.ChainError as ex:
            self.say(f"The chain could not be solved: {ex}", True)
            return None
        self.apply_result(res)
        return res

    def result_html(self):
        r = self.fresh_result()
        if r is None:
            if self.result is not None:
                return f"<span style='color:{K.WARN}'>The last result is out of date: something it was solved from has changed.  Solve again.</span>"
            return f"<span style='color:{K.MUTED}'>Not solved yet.</span>"
        v = r["check"]
        head = (f"<b style='color:{K.GOOD}'>The chain is at rest and the checks pass.</b>" if v["ok"] else f"<b style='color:{K.BAD}'>The checks found problems:</b>")
        lines = [head]
        if not v["ok"]:
            lines += [f"&bull; {x}" for x in v["problems"]]
        lines += [f"<span style='color:{K.WARN}'>&bull; {x}</span>" for x in v.get("warnings", [])]
        u = unitctl.length_unit()
        lines.append(f"<span style='color:{K.MUTED}'>{v['links']} links; wires clear each other by {v['clearance']:.2f} (1 = touching, under {cs.OK_CLEAR:g} is crossing); the largest bend used was {v['bend']:.0f} deg; "
                     f"neighbouring links are turned {v.get('turn_min', 90):.0f} to {v.get('turn_max', 90):.0f} deg from each other; "
                     f"pins and locks hold to {v['pin_miss']:.2f} wire diameters; {v['penetration']:.2f} wire diameters into an obstacle; {v.get('steps', 0)} steps"
                     + (", crossing wires pushed apart" if r.get("cleaned") else "") + f".  Lowest link at {fmt(float(np.min(r['x'][:, 2])))} {u} (Z).</span>")
        return "<br>".join(lines)

    # ------------------------------------------------------------------ lock
    def lock_now(self, force=False):
        """Keep the last result as the locked position.  False (and a line saying why) when there is none, or it has problems and force is off."""
        r = self.fresh_result()
        if r is None:
            self.say("Solve the chain first: there is no up-to-date result to lock.", True)
            return False
        try:
            cc.lock(self.p, r, force=force)
        except cc.ChainError as ex:
            self.say(str(ex), True)
            return False
        self.result, self.result_sig = None, None
        self.touch()
        self.update_readouts()
        self.refresh_view(fit=False)
        self.say(f"Locked: {len(self.p['lock']['links'])} links keep this position.")
        return True

    def lock_clicked(self):
        r = self.fresh_result()
        if r is None:
            self.say("Solve the chain first: there is no up-to-date result to lock.", True)
            return
        if not r["check"]["ok"]:
            ans = QMessageBox.question(self, "Lock with problems", "The checks found problems:\n\n- " + "\n- ".join(r["check"]["problems"]) + "\n\nLock this position anyway?")
            if ans != QMessageBox.StandardButton.Yes:
                return
            self.lock_now(force=True)
            return
        self.lock_now()

    def unlock_clicked(self):
        cc.unlock(self.p)
        self.touch()
        self.update_readouts()
        self.refresh_view(fit=False)
        self.say("Unlocked: the chain has no position kept.")

    # ------------------------------------------------------------------ the output
    def only_toggled(self, on):
        if self.busy:
            return
        self.p["output"]["chain_only"] = bool(on)
        self.touch()
        self.update_readouts()

    def output_assembly(self):
        """The output assembly (dict) and {what: why it is not in it}."""
        return cc.make_output(self.p, self.scene)

    def save_assembly(self, path=None):
        out, errs = self.output_assembly()
        if out is None:
            self.say("Nothing to save yet: " + "; ".join(f"{k}: {v}" for k, v in errs.items()), True)
            return False
        if not path:
            start = os.path.join(os.path.dirname(self.path) if self.path else "", cc.output_name(self.p) + ".gpa")
            if self.wb is not None:
                path = self.wb.export_file(start)
            else:
                path, _ = QFileDialog.getSaveFileName(self, "Save the output assembly", start, "Assembly (*.gpa)")
            if not path:
                return False
        if not path.lower().endswith(".gpa"):
            path += ".gpa"
        import fileio
        fileio.write_text(path, json.dumps(out, indent=1))
        self.last_output = path
        self.say(f"Saved {os.path.basename(path)}: {len(out['components'])} components, everything inside it.")
        return True


def make_tab(host=None, path=None):
    p = path if path and (path.lower().endswith(".chain") or path.lower().endswith("project.json") or os.path.isfile(os.path.join(path, "project.json"))) else None
    return ChainTab(host, p)
