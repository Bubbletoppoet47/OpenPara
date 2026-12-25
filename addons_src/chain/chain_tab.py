"""chain_tab.py - the Chain Generator window: an input assembly in the 3D view and a chain of links that is simulated live, so that it can be moved about until it looks right, and then locked.

A ribbon across the top has the steps - Input, Chain, Output - and the step that is lit has its panel on the left.  The Chain step holds all that makes the chain: the link, the path with the
number of links (where the chain starts), the Simulation (Float keeps its shape so that it can be moved, Run lets gravity pull it down; Settle now, Lock this position, Unlock) and the held
links (pins and locks).  Right: the 3D view (chain_view.py) with the input faded, the path, and the links moving as the physics (chain_sim.py over chain_physics.py) moves them.  A link is
moved and turned in the view as a component is in the assembly: left-drag moves, right-drag turns, X, Y or Z held keeps to that axis.  Lock keeps the position the chain is in at that moment,
settled or not; it is out of date when the path, the link, the pins, the contacts, gravity or the input change afterwards.  The Output step saves an assembly of the input and the locked
links, which is also what the Workbench block gives to the next block.

The window has a synchronous sim_step(frames) / lock_now() the tests use; nothing else is needed to run the simulation without a person."""
import json
import os
import time

import numpy as np
from PyQt6.QtCore import QEventLoop, QPointF, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                             QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import chain_core as cc
import chain_icons
import chain_physics as cp
import chain_sim as sm
import chain_solver as cs
import chain_view as cv
import pose_math as pm
import ui_kit as K
import unitctl

SEG_CSS = (f"QPushButton {{ padding:4px 10px; border:1px solid {K.LINE}; background:white; color:{K.INK}; }}"
           f"QPushButton:checked {{ background:{K.TEAL}; color:white; border-color:{K.TEAL}; font-weight:600; }}"
           f"QPushButton:hover:!checked {{ background:{K.BG}; }}")
# the steps of the ribbon: key, name, what it is for
STEPS = [("input", "Input", "The assembly the chain hangs in (optional), what it may touch, and the floor."),
         ("chain", "Chain", "The link, the path it starts along, the simulation, and the links that are held: pins and locks.  Lock the position when it looks right."),
         ("output", "Output", "The assembly of the input and the locked chain: saved as a file, or given on to the next block.")]
TICK_MS = 16                                              # the simulation is stepped about 60 times a second while the Chain is on screen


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


class LinkPreview(QWidget):
    """Three links of the chain side by side, drawn to scale: the first and the last seen flat, the one between them edge-on, as they sit in a chain.  Taut: the links are one opening apart."""

    def __init__(self):
        super().__init__()
        self.lk = None
        self.setFixedHeight(88)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_link(self, lk):
        self.lk = lk
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("white"))
        p.setPen(QPen(QColor(K.LINE), 1))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        lk = self.lk
        if not lk:
            return
        d, ln, wd, li = float(lk["d"]), float(lk["len"]), float(lk["wid"]), float(lk["li"])
        total, high = 2 * li + ln + d, wd + d
        s = min((self.width() - 20) / total, (self.height() - 16) / high)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        def mm(v):
            return v * s
        pen = QPen(QColor(K.TEAL), max(mm(d), 1.5))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(cx - mm(ln / 2), cy), QPointF(cx + mm(ln / 2), cy))                      # the link between, edge-on
        pen = QPen(QColor(K.INK), max(mm(d), 1.5))
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for x in (-li, li):                                                                       # the two beside it, flat: the line through the middle of the wire, a stadium
            path = QPainterPath()
            path.addRoundedRect(QRectF(cx + mm(x - ln / 2), cy - mm(wd / 2), mm(ln), mm(wd)), mm(wd / 2), mm(wd / 2))
            p.drawPath(path)
        p.end()


class ChainTab(QWidget):
    KIND = "chain"
    IDLE_HINT = "Drag to move, right-drag to turn; hold X, Y or Z to lock to an axis."          # (the assembly's words)

    @property
    def nav(self):
        return getattr(getattr(self, "view", None), "nav", None)

    @property
    def plotter(self):
        """The 3D view (the main window's Zoom to Fit, F, is enabled by it)."""
        return getattr(getattr(self, "view", None), "plotter", None)

    def zoom_fit(self):
        """Zoom to Fit (F): the input, the path and the links fill the view."""
        self.view.zoom_fit()

    def __init__(self, host=None, path=None):
        super().__init__()
        self.host = host
        self.path = None
        self.p = cc.new_project("Chain")
        self.ghost = None                                       # the path before the last change of a link (dashed in the view)
        self.drag0 = None                                       # what a drag of a link in the view works on (link_drag_begin)
        self.sel_link = None                                    # the picked link (0-based), or None
        self.lay_cache = None                                   # (what the layout was made from, the layout): see layout()
        self.scene = None
        self.loader = None                                       # the LoadJob of the input that is being loaded (None when nothing is loading)
        self.gen = 0                                             # counts the loads: an answer of an older load is not used
        self.old_loaders = []                                    # loads that are not wanted any more but still running (the window waits for them when it closes)
        self.step = "input"
        self.pick = None                                         # None / "path": what a click in the view takes
        self.busy_box = False
        self.dirty = False
        self.busy = False
        self.wb = None
        self.last_output = None
        self.last_view_error = None
        self.sim = None                                          # the live chain (chain_sim.Session), or None: locked, nothing to lay yet, or the physics library is missing
        self.sim_key = None                                      # what the chain was started from (path, link, count): another one starts it again
        self.hold_key = None                                     # the held links, the contacts and gravity the live chain has been given
        self.sim_error = ""                                      # why there is no live chain (said in the Simulation fold)
        self.sim_start = None                                    # the links of a lock that was just undone: the live chain starts from them, once
        self.was_settled = False
        self.check_at = (-1, None)                               # (tick, the checks) of the live chain: made every few ticks
        self.sim_t = 0.0                                         # the clock of the last tick
        self.sim_n = 0                                           # ticks (the readouts are made every few)
        self.last_key = None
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
        self.build_chain()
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
        self.timer.setInterval(TICK_MS)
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




    def build_chain(self):
        """The one page of the chain: the link (what it is made of), the path (where it runs and how many links), and the held links (pins and locks)."""
        pg = self.pages["chain"]
        f = pg.form
        self.fold_link = K.Fold("Link", True)
        self.fold_path = K.Fold("Path", True)
        self.fold_sim = K.Fold("Simulation", True)
        self.fold_held = K.Fold("Held links", True)
        self.fold_info = {}
        for fd in (self.fold_link, self.fold_path, self.fold_sim, self.fold_held):
            fd.toggled.connect(lambda _on: self.fold_titles())
            f.addRow(fd)
        # ---- the link
        lf = self.fold_link.form
        self.cmb_style = QComboBox()
        for k, (label, li, wi, bend, stud) in cs.STYLES.items():
            self.cmb_style.addItem(label, k)
        self.cmb_style.setToolTip("Short, standard and long links differ in the length and width of the link; a stud link has a bar across it.  Typing a Length or a Width of your own makes it Custom.")
        self.cmb_style.currentIndexChanged.connect(self.style_changed)
        lf.addRow("Style", self.cmb_style)

        def with_unit(ed):
            row = QHBoxLayout()
            lab = QLabel("")
            row.addWidget(ed)
            row.addWidget(lab)
            row.addStretch(1)
            return row, lab
        self.ed_wire = self.edit("wire", width=90, tip="The diameter of the wire")
        self.ed_wire.editingFinished.connect(lambda: self.link_edited("wire"))
        row, self.lbl_wire_unit = with_unit(self.ed_wire)
        lf.addRow("Wire", row)
        self.ed_len = self.edit("len", width=90, tip="The length of the link measured along the middle of the wire.  Empty: the style's own")
        self.ed_len.editingFinished.connect(lambda: self.link_edited("len"))
        row, self.lbl_len_unit = with_unit(self.ed_len)
        lf.addRow("Length", row)
        self.ed_wid = self.edit("wid", width=90, tip="The width of the link measured across the middle of the wire.  Empty: the style's own")
        self.ed_wid.editingFinished.connect(lambda: self.link_edited("wid"))
        row, self.lbl_wid_unit = with_unit(self.ed_wid)
        lf.addRow("Width", row)
        self.preview = LinkPreview()
        lf.addRow(self.preview)
        self.lbl_link = QLabel("")
        self.lbl_link.setWordWrap(True)
        self.lbl_link.setStyleSheet(f"color:{K.MUTED};")
        lf.addRow(self.lbl_link)
        self.err_link = QLabel("")
        self.err_link.setWordWrap(True)
        self.err_link.setStyleSheet(f"color:{K.BAD};")
        lf.addRow(self.err_link)
        # ---- the path
        pf = self.fold_path.form
        self.seg_mode = seg([("spline", "Smooth curve"), ("line", "Straight pieces")], "spline", self.mode_picked)
        pf.addRow(self.seg_mode)
        self.seg_count = seg([("fit", "As many as fit"), ("fixed", "A number")], "fit", self.count_mode_picked)
        self.ed_n = self.edit("n", "30", width=64, tip="The number of links")
        self.ed_n.editingFinished.connect(self.count_edited)
        cr = QHBoxLayout()
        cr.addWidget(self.seg_count)
        cr.addWidget(self.ed_n)
        cr.addStretch(1)
        pf.addRow("Links", cr)
        self.lbl_spacing = QLabel("")
        self.lbl_spacing.setWordWrap(True)
        self.lbl_spacing.setStyleSheet(f"color:{K.MUTED};")
        pf.addRow(self.lbl_spacing)
        self.lbl_reach = QLabel("")
        self.lbl_reach.setWordWrap(True)
        self.lbl_reach.setStyleSheet(f"color:{K.WARN}; font-weight:600;")
        pf.addRow(self.lbl_reach)
        self.tbl_path = self.table(["Point", "X", "Y", "Z"], 150)
        self.tbl_path.verticalHeader().hide()
        self.tbl_path.itemChanged.connect(self.point_edited)
        self.tbl_path.itemSelectionChanged.connect(self.path_row_changed)
        pf.addRow(self.tbl_path)
        self.btn_pick_path = self.button("Add in the view", self.toggle_pick_path, "Click in the view to add a point on the surface under the cursor (or on the floor); Esc stops.")
        self.btn_pick_path.setCheckable(True)
        self.btn_add_pt = self.button("Add", self.add_point, "A point after the last, to type over")
        self.btn_del_pt = self.button("Remove", self.remove_point, "Remove the picked point: the path goes through the points beside it, and the chain is shorter when it was an end")
        r2 = QHBoxLayout()
        for b_ in (self.btn_pick_path, self.btn_add_pt, self.btn_del_pt):
            r2.addWidget(b_)
        r2.addStretch(1)
        pf.addRow(r2)
        self.lbl_path = QLabel("")
        self.lbl_path.setWordWrap(True)
        self.lbl_path.setStyleSheet(f"color:{K.WARN};")
        pf.addRow(self.lbl_path)
        # ---- the simulation
        sf_ = self.fold_sim.form
        self.seg_sim = seg([("float", "Float"), ("run", "Run")], "float", self.sim_mode_picked)
        self.seg_sim.setToolTip("Float: no gravity and heavy damping, so the chain keeps its shape and can be moved about.  Run: gravity pulls the chain down and it swings until it is at rest.")
        self.lbl_sim_status = QLabel("")
        self.lbl_sim_status.setStyleSheet(f"color:{K.MUTED};")
        row = QHBoxLayout()
        row.addWidget(self.seg_sim, 1)
        row.addWidget(self.lbl_sim_status, 1)
        sf_.addRow("Mode", row)
        self.ed_g = self.edit("g", "1", width=70, tip="Gravity in g (1 = Earth), pulling down (-Z) while the mode is Run")
        self.ed_g.editingFinished.connect(self.sim_edited)
        sf_.addRow("Gravity", self.ed_g)
        self.ed_damp = self.edit("damping", "1.5", width=70, tip="How hard the links are slowed down: larger settles sooner and swings less")
        self.ed_damp.editingFinished.connect(self.sim_edited)
        sf_.addRow("Damping", self.ed_damp)
        self.btn_settle = self.button("Settle now", self.settle_clicked, "Run with gravity at full speed until the chain stops moving")
        self.btn_lock = self.button("Lock this position", self.lock_clicked, "Keep the links where they are now, settled or not.  They stay until you unlock.")
        self.btn_unlock = self.button("Unlock", self.unlock_clicked, "Forget the locked position and let the chain move again from it")
        r3 = QHBoxLayout()
        for b_ in (self.btn_settle, self.btn_lock, self.btn_unlock):
            r3.addWidget(b_)
        r3.addStretch(1)
        sf_.addRow(r3)
        self.lbl_result = QLabel("")
        self.lbl_result.setWordWrap(True)
        self.lbl_result.setTextFormat(Qt.TextFormat.RichText)
        sf_.addRow(self.lbl_result)
        # ---- the held links
        hf = self.fold_held.form
        self.tbl_pins = self.table(["Link", "Hold", "X", "Y", "Z"], 80)
        self.tbl_pins.verticalHeader().hide()
        self.tbl_pins.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_pins.itemSelectionChanged.connect(self.held_row_changed)
        hf.addRow(self.tbl_pins)
        self.lbl_sel = QLabel("")
        self.lbl_sel.setStyleSheet("font-weight:600;")
        hf.addRow(self.lbl_sel)
        self.box_sel = QWidget()
        sf = QFormLayout(self.box_sel)
        sf.setContentsMargins(0, 0, 0, 0)
        self.box_form = sf
        self.seg_hold = seg([("free", "Free"), ("pin", "Pin"), ("lock", "Lock")], "free", self.hold_picked)
        self.seg_hold.setToolTip("Free: the link moves with the chain.  Pin: one end of the link is held at a point and the link swings about it.  Lock: the link is held where it is, with its direction and its flat side.")
        sf.addRow("Hold", self.seg_hold)
        self.ed_pl = []
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        for c in "xyz":
            e = self.edit(f"pl_{c}", width=76, tip="Where the link is held: the centre of the curve at the pinned end (a pin) or the centre of the link (a lock)")
            e.editingFinished.connect(self.place_edited)
            h.addWidget(e)
            self.ed_pl.append(e)
        self.lbl_pl_unit = QLabel("")
        h.addWidget(self.lbl_pl_unit)
        h.addStretch(1)
        sf.addRow("Place", w)
        self.row_place = w
        self.ed_turn = []
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        for c in "xyz":
            e = self.edit(f"turn_{c}", width=76, tip=f"How the locked link is turned about X, Y and Z (degrees), as in the assembly: it is turned about X first, then Y, then Z, all about the world axes")
            e.editingFinished.connect(self.turn_edited)
            h.addWidget(e)
            self.ed_turn.append(e)
        h.addWidget(QLabel("deg"))
        h.addStretch(1)
        sf.addRow("Turn", w)
        self.row_turn = w
        self.lbl_end = QLabel("")
        self.lbl_end.setWordWrap(True)
        self.lbl_end.setStyleSheet(f"color:{K.MUTED};")
        sf.addRow(self.lbl_end)
        hf.addRow(self.box_sel)

    def build_output(self):
        pg = self.pages["output"]
        f = pg.form
        self.chk_only = QCheckBox("The chain alone (leave the input out)")
        self.chk_only.toggled.connect(self.only_toggled)
        f.addRow(self.chk_only)
        self.cmb_ref = QComboBox()
        self.cmb_ref.setToolTip("Nothing: the links are components of the output, where they were solved.\n"
                                "A part of the input: the links are ONE rigid piece locked to that part (one Lock mate), so when a configuration of the input moves the part, "
                                "the chain moves with it - it is not solved again.")
        self.cmb_ref.activated.connect(self.ref_picked)
        f.addRow("Locked to", self.cmb_ref)
        note = QLabel("Pick the part the chain hangs from (a post, a bar): in each configuration of the input the chain keeps its place relative to that part.  "
                      "Where the part is switched off, so is the chain.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{K.MUTED};")
        f.addRow(note)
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
        self.ghost = None                                       # the path before the last change of a link or a point (dashed in the view)
        self.reset_state()
        cc.save(self.p, path)
        self.path = path
        self.dirty = False
        self.step = "input"
        self.refresh_all(fit=True)
        self.say("New chain.  Lay the path in the Chain step, or load the example.")

    def reset_state(self):
        self.drop_loader()
        self.scene, self.pick = None, None
        self.sim, self.sim_key, self.hold_key, self.sim_error, self.sim_start = None, None, None, "", None
        self.sel_link, self.drag0 = None, None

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
            self.ghost = None                                       # the path before the last change of a link or a point (dashed in the view)
        except (cc.ChainError, OSError, ValueError) as ex:
            QMessageBox.warning(self, "Open chain", f"The chain could not be opened: {ex}")
            return
        self.path = folder
        self.reset_state()
        self.load_scene()
        self.step = "chain"
        self.dirty = False

    def load_example(self, confirm=True):
        """The built-in example: two posts, a bar, a spline path and the pins on the tops of the posts.  Replaces the chain of this window."""
        if confirm and (self.p["path"]["points"] or self.p.get("source")):
            if QMessageBox.question(self, "Load example", "The example replaces the path, the input and the lock of this chain.  Go on?") != QMessageBox.StandardButton.Yes:
                return False
        keep = self.p.get("name") if self.path else None
        self.p = cc.example_project()
        self.ghost = None                                       # the path before the last change of a link or a point (dashed in the view)
        if keep:
            self.p["name"] = keep
        self.reset_state()
        self.touch()
        self.load_scene()
        self.set_step("chain", refresh=False)
        self.refresh_all(fit=True)
        self.say("The example: two posts with a bar between them, and a chain pinned to the tops of the posts.  Move links about, or press Run to let it hang.")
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
        self.sim = None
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
            if key == "chain" and self.sim is not None:
                self.say(self.IDLE_HINT)
        self.step = key
        self.ribbon.select(key, emit=False)
        self.stack.show_key(key)
        if refresh:
            self.fill_all()
            self.refresh_view(fit=False)
        self.arm()

    def arm(self):
        """The view takes clicks while the Chain step waits for a point."""
        self.btn_pick_path.setChecked(self.pick == "path")
        hint = {"path": "Click to add a point to the path"}.get(self.pick, "")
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
        """Every widget of every step from the project (the pages are made once and filled again from the data).  The live chain is brought up to date with the project first."""
        self.sync_sim()
        self.last_key = self.state_key()
        self.busy = True
        try:
            self.fill_input()
            self.fill_chain()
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













    def sim_settings(self):
        """(mode, gravity in g, damping) of the simulation, from the project."""
        S = self.p.setdefault("sim", {})
        return (S.get("mode") if S.get("mode") in sm.MODES else "float", max(float(S.get("g", 1.0)), 0.0), max(float(S.get("damping", 1.5)), 0.0))

    def fill_sim(self):
        mode, g, damp = self.sim_settings()
        seg_set(self.seg_sim, mode)
        self.ed_g.setText(unitctl.num(g, 4))
        self.ed_damp.setText(unitctl.num(damp, 4))

    def fill_output(self):
        self.chk_only.setChecked(bool(self.p["output"].get("chain_only")))
        self.chk_only.setEnabled(bool(self.p.get("source")))
        cur = cc.reference_of(self.p)
        self.cmb_ref.blockSignals(True)
        self.cmb_ref.clear()
        self.cmb_ref.addItem("Nothing - where it was solved", None)
        ids = []
        if self.scene is not None:
            for b in self.scene.bodies:
                self.cmb_ref.addItem(b.name, b.id)
                ids.append(b.id)
        if cur and cur not in ids:
            self.cmb_ref.addItem(f"{(self.p.get('ref') or {}).get('name', cur)} (no longer in the input)", cur)
        self.cmb_ref.setCurrentIndex(max(self.cmb_ref.findData(cur), 0))
        self.cmb_ref.setEnabled(bool(self.p.get("source")) and not self.p["output"].get("chain_only"))
        self.cmb_ref.blockSignals(False)

    def ref_picked(self, _i=0):
        if self.busy:
            return
        cid = self.cmb_ref.currentData()
        if cid == cc.reference_of(self.p):
            return
        self.p["ref"] = {"c": cid, "name": self.cmb_ref.currentText()} if cid else None
        self.touch()
        self.say(f"The output locks the chain to {self.cmb_ref.currentText()}." if cid else "The output places the links where they were solved.")

    def refresh_input(self):
        src = self.p.get("source")
        if not src and self.wb is not None:
            self.lbl_input.setText("No input assembly (optional).  Wire a Part, Assembly, Truss or Fence block into this block's Source cell and press Import in the Input step.")
        elif not src:
            self.lbl_input.setText("No input assembly (optional).  The chain can also hang free: lay a path and press Run.")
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
        locked = bool(self.p.get("lock"))
        live = self.sim is not None
        self.btn_unlock.setEnabled(locked)
        self.btn_lock.setEnabled(live and not locked)
        self.btn_settle.setEnabled(live and not locked)
        for w in (self.seg_sim, self.ed_g, self.ed_damp):                # a locked chain does not move: the simulation's settings wait for Unlock
            w.setEnabled(not locked)
        self.btn_del_pt.setEnabled(self.tbl_path.currentRow() >= 0)
        self.update_chain_readouts()
        self.update_sim_status()
        self.lbl_result.setText(self.result_html())
        lk = self.p.get("lock")
        n = len(lk["links"]) if lk else 0
        alone = self.p["output"].get("chain_only") or not self.p.get("source")
        self.lbl_output.setText(f"The output is {'the chain alone' if alone else 'the input assembly and the chain'}: {n} links, all of one link part." if n
                                else "Nothing to give on yet: lock the chain in the Chain step.")
        self.btn_save_asm.setEnabled(n > 0)

    def update_chain_readouts(self):
        """The lines of the Chain page that follow from the data: the link's numbers, the spacing of the links, what is wrong with the path, and the one-line summaries of the folds."""
        lt = unitctl.length_text
        lk = None
        try:
            lk = cc.link_params(self.p)
            self.line(self.fold_link, self.err_link, "")
            hi = cc.bend_limits(lk)[1]
            self.lbl_link.setText(f"Taut spacing {lt(lk['li'], 4)}.  Two links bend up to {hi:.0f} degrees.")
        except cc.ChainError as ex:
            self.line(self.fold_link, self.err_link, str(ex))
            self.lbl_link.setText("")
        self.preview.set_link(lk)
        got = self.layout()
        n = 0
        if got is not None:
            st = cc.spacing_stats(self.p, got[1], got[0])
            n = st["n"]
            self.lbl_spacing.setText(f"{n} links, {lt(st['mean'], 4)} apart (taut: {lt(st['taut'], 4)})")
            self.lbl_spacing.setStyleSheet(f"color:{K.MUTED};")
            msg = ""
            try:
                bent = int((cc.joint_bends(got[1]["x0"]) > cc.bend_limits(got[0])[1] + 1e-6).sum())
            except Exception:                                                              # noqa: BLE001
                bent = 0
            if bent:
                msg = f"{bent} link{'s' if bent != 1 else ''} start{'' if bent != 1 else 's'} bent more than two links can bend; the simulation straightens {'them' if bent != 1 else 'it'}."
            self.line(self.fold_path, self.lbl_path, msg)
        else:
            self.lbl_spacing.setText("")
            try:
                cc.path_layout(self.p)
                self.line(self.fold_path, self.lbl_path, "")
            except cc.ChainError as ex:
                self.line(self.fold_path, self.lbl_path, str(ex))
        pins = self.p.get("pins") or []
        style = ""
        if lk is not None:
            style = f"{'Custom' if lk['custom'] else cs.STYLES[lk['style']][0]}, wire {lt(lk['d'], 4)}"
        self.fold_info = {self.fold_link: ("Link", style), self.fold_path: ("Path", f"{len(self.p['path']['points'])} points" + (f", {n} links" if n else "")),
                          self.fold_sim: ("Simulation", f"{self.sim_settings()[0].capitalize()}"), self.fold_held: ("Held links", f"{len(pins)} held" if pins else "none held")}
        self.fold_titles()

    def units_changed(self, *a):
        if getattr(self, "busy", False):
            return
        self.fill_all()

    def refresh_view(self, fit=False):
        if self.view.plotter is None:
            return
        self.view.draw(fit)

    # ------------------------------------------------------------------ what the view shows
    def poses(self):
        """(X (n, 3) mm, Q (n, 4) quaternions (x, y, z, w), kind) of the links the view draws: the locked ones, else the live chain, else the links where the path starts them (kind "locked", "live",
        "start"); None when the path lays none."""
        lk = self.p.get("lock")
        if lk and lk.get("links"):
            return np.array([k["pos"] for k in lk["links"]], float), sm.quats_from_rv(lk["links"]), "locked"
        if self.sim is not None:
            X, Q = self.sim.poses()
            return X, Q, "live"
        got = self.layout()
        if got is not None and len(got[1]["x0"]):
            A, W, Z = got[2]
            return np.asarray(got[1]["x0"], float), sm.quats_of(A, W, Z), "start"
        return None

    def shown_locked(self):
        return bool(self.p.get("lock"))

    # ------------------------------------------------------------------ editing the input and contacts
    def state_key(self):
        """What the person edits, as text (to tell an edit from a field that was only visited)."""
        p = self.p
        return json.dumps([p["path"], p["link"], p["count"], p["pins"], p["contacts"], p.get("gravity"), p.get("sim"), p["output"], p.get("name")], sort_keys=True, default=str)

    def changed(self, view=True):
        """Something of the project changed: it is not saved, the lock may be out of date, the picture and the readouts follow."""
        key = self.state_key()
        if key == self.last_key:
            return
        self.last_key = key
        self.touch()
        self.sync_sim()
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

    # ------------------------------------------------------------------ what the Chain page shows
    def layout(self):
        """(link, layout, frames) of the chain as the path lays it now, or None when it cannot be laid (the path, the link or the count is not usable yet).  Kept while nothing it depends on changes."""
        key = json.dumps([self.p["path"], self.p["link"], self.p["count"], self.p["pins"]], sort_keys=True, default=str)
        if self.lay_cache is None or self.lay_cache[0] != key:
            got = None
            try:
                lk = cc.link_params(self.p)
                lay = cc.path_layout(self.p, None, lk)
                x0 = lay["x0"]
                got = (lk, lay, cc.held_frames(self.p, x0, cs.frames(x0, cs.width_ref(x0))))
            except (cc.ChainError, ValueError, IndexError):
                got = None
            self.lay_cache = (key, got)
        return self.lay_cache[1]

    def n_links(self):
        got = self.poses()
        return len(got[0]) if got is not None else 0

    def link_centres(self):
        got = self.poses()
        return None if got is None else got[0]

    def frame_of(self, j):
        """(centre, direction along the chain, flat side) of link j as the view shows it now (live, locked, or where the path starts it), or None."""
        got = self.poses()
        if got is None or not (0 <= j < len(got[0])) or len(got[0]) < 2:
            return None
        R = cp.matrix_from_quat(got[1][j])
        return np.array(got[0][j], float), R[:, 0].copy(), R[:, 2].copy()

    def link_frame(self, j):
        fr = self.frame_of(j)
        return None if fr is None else (fr[0], fr[1])

    def sel_centre(self):
        fr = self.frame_of(self.sel_link) if self.sel_link is not None else None
        return None if fr is None else fr[0]

    def half_straight(self):
        try:
            return cc.straight_mm(cc.link_params(self.p)) / 2.0
        except cc.ChainError:
            return 0.0

    def link_index(self, pin, n=None):
        """The 0-based link a pin holds (start 0, end the last)."""
        where = pin.get("link", "start")
        if where == "start":
            return 0
        if where == "end":
            return (n if n is not None else self.n_links()) - 1
        return int(where)

    def pin_at(self, j, n=None):
        """The row of self.p["pins"] that holds link j, or -1."""
        n = n if n is not None else self.n_links()
        for r, pin in enumerate(self.p.get("pins") or []):
            try:
                if self.link_index(pin, n) == j:
                    return r
            except (TypeError, ValueError):
                continue
        return -1

    def line(self, fold, label, text):
        """A line of text of a part of the page: shown when it has something to say, no room taken when it has not."""
        label.setText(text)
        fold.form.setRowVisible(label, bool(text))

    def fold_titles(self):
        for fd, (title, summ) in self.fold_info.items():
            fd.btn.setText(title if (fd.is_open() or not summ) else f"{title}   {summ}")

    def fill_chain(self):
        self.fill_link()
        self.fill_path()
        self.fill_sim()
        self.fill_held()

    def fill_link(self):
        L = self.p["link"]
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
        try:
            lk = cc.link_params(self.p)
            self.ed_len.setPlaceholderText(f"{fmt(cs.STYLES[lk['style']][1] * lk['d'] + lk['d'])} {u}")
            self.ed_wid.setPlaceholderText(f"{fmt(cs.STYLES[lk['style']][2] * lk['d'] + lk['d'])} {u}")
            if lk["custom"] and i >= 0:
                self.cmb_style.setItemText(i, f"Custom (from {cs.STYLES[lk['style']][0]})")
        except cc.ChainError:
            pass

    def fill_path(self):
        N, pts = self.p["count"], self.p["path"]["points"]
        seg_set(self.seg_mode, self.p["path"].get("mode", "spline"))
        seg_set(self.seg_count, N.get("mode", "fit"))
        fixed = N.get("mode") == "fixed"
        try:
            n = cc.link_count(self.p)
        except cc.ChainError:
            n = int(N.get("n", 30))
        self.ed_n.setText(str(int(N.get("n", 30)) if fixed else n))
        self.ed_n.setEnabled(fixed)
        try:
            lo, hi = cc.count_bounds(self.p)
            self.ed_n.setToolTip(f"The number of links: from {lo} (fewer would leave gaps) to {hi} (more would crowd the links closer than the wire allows) fit this path.")
        except cc.ChainError:
            self.ed_n.setToolTip("The number of links")
        t = self.tbl_path
        sel = t.currentRow()
        t.blockSignals(True)
        t.setRowCount(len(pts))
        u = unitctl.length_unit()
        t.setHorizontalHeaderLabels(["Point", f"X ({u})", f"Y ({u})", f"Z ({u})"])
        for r, pt in enumerate(pts):
            for c, text in enumerate([str(r + 1)] + [fmt(v) for v in pt]):
                it = QTableWidgetItem(text)
                if c == 0:
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                t.setItem(r, c, it)
        t.blockSignals(False)
        if 0 <= sel < len(pts):
            t.selectRow(sel)

    def pin_row(self, pin, P, n):
        where = pin.get("link", "start")
        link = str(1 if where == "start" else n if (where == "end" and n) else where) if where in ("start", "end") else str(int(where) + 1)
        return [link, "Lock" if pin.get("hold") == "lock" else "Pin"] + ([fmt(v) for v in P] if P is not None else ["", "", ""])

    def fill_held(self):
        """The table of held links and the box of the picked link."""
        t = self.tbl_pins
        pins = self.p.get("pins") or []
        n = self.n_links()
        try:
            held = cc.pins_mm(self.p)
        except cc.ChainError:
            held = None
        t.blockSignals(True)
        t.setRowCount(len(pins))
        u = unitctl.length_unit()
        t.setHorizontalHeaderLabels(["Link", "Hold", f"X ({u})", f"Y ({u})", f"Z ({u})"])
        for r, pin in enumerate(pins):
            P = held[r]["P"] if held is not None and r < len(held) else None
            for c, text in enumerate(self.pin_row(pin, P, n)):
                t.setItem(r, c, QTableWidgetItem(text))
        t.clearSelection()
        t.blockSignals(False)
        if self.sel_link is not None:
            r = self.pin_at(self.sel_link, n)
            if r >= 0:
                t.blockSignals(True)
                t.selectRow(r)
                t.blockSignals(False)
        self.fill_sel()

    def fill_sel(self):
        """The box under the table: the picked link (a click in the view, or a row of the table)."""
        j, n = self.sel_link, self.n_links()
        if j is not None and not (0 <= j < n):
            self.sel_link = j = None
        self.box_sel.setVisible(j is not None)
        if j is None:
            self.lbl_sel.setText("Click a link in the view to pick it.")
            return
        r = self.pin_at(j, n)
        pin = self.p["pins"][r] if r >= 0 else None
        lock = pin is not None and pin.get("hold") == "lock"
        was, self.busy = self.busy, True
        try:
            self.lbl_sel.setText(f"Link {j + 1} of {n}")
            seg_set(self.seg_hold, "lock" if lock else "pin" if pin is not None else "free")
            fr = self.frame_of(j)
            P = None
            if pin is not None and pin.get("point") is not None:
                P = pin["point"]
            elif pin is not None:
                try:
                    P = cc.pins_mm(self.p, n)[r]["P"]
                except (cc.ChainError, IndexError):
                    P = None
            if P is None and fr is not None:
                P = fr[0]
            for e, v in zip(self.ed_pl, P if P is not None else ["", "", ""]):
                e.setText(fmt(v) if v != "" else "")
                e.setEnabled(pin is not None)
            self.lbl_pl_unit.setText(unitctl.length_unit())
            self.box_form.setRowVisible(self.row_turn, lock)
            if lock:
                got = self.poses()
                q = sm.quat_from_dir_axis(pin.get("dir"), pin.get("axis"), got[1][j] if got is not None else None)
                for e, v in zip(self.ed_turn, sm.turn_of(q)):
                    e.setText(unitctl.num(v, 4))
            if pin is not None and not lock:
                side = cc.pin_side(pin)
                self.lbl_end.setText(f"Pinned end: toward the {'start' if side < 0 else 'end'}.  Click the loop at the other end in the view to pin that end instead.")
            elif lock:
                self.lbl_end.setText("The link is held where it is.  Drag it in the view to move it, right-drag to turn it; hold X, Y or Z to keep to an axis.")
            else:
                self.lbl_end.setText("Drag the link in the view to pull the chain, or make it a Pin or a Lock to hold it.")
        finally:
            self.busy = was

    # ------------------------------------------------------------------ the path
    def mode_picked(self, v):
        if self.busy:
            return
        self.p["path"]["mode"] = v
        self.fit_count()
        self.refill()
        self.changed()

    def fit_count(self):
        """A fixed number of links stays within what fits the path (fewer would leave gaps, more would crowd the links): it moves into range, and the window says so.  True when it moved."""
        N = self.p["count"]
        if N.get("mode") != "fixed":
            return False
        try:
            lo, hi = cc.count_bounds(self.p)
        except cc.ChainError:
            return False
        n = int(N.get("n", 30))
        m = min(max(n, lo), hi)
        if m != n:
            N["n"] = m
            self.say(f"The chain now has {m} links: the {'fewest' if m == lo else 'most'} that fit this path.")
            return True
        return False

    def refill(self):
        """The points, the count and the held links again from the project (not the link fields, which may be being typed)."""
        was, self.busy = self.busy, True
        try:
            self.fill_path()
            self.fill_held()
        finally:
            self.busy = was

    def ends(self):
        """The first and the last point of the path as they are now (None for a path with none)."""
        pts = self.p["path"]["points"]
        return (list(pts[0]), list(pts[-1])) if pts else (None, None)

    def follow_ends(self, old):
        """A pin or a lock on the first or the last link that sits on an end of the path goes with that end when it moves, is added to, or is removed (the path then ends at the next point)."""
        pts = self.p["path"]["points"]
        if not pts:
            return
        for pin in self.p.get("pins") or []:
            where = pin.get("link")
            if where not in ("start", "end") or pin.get("point") is None:
                continue
            k = 0 if where == "start" else 1
            if old[k] is None:
                continue
            new = pts[0 if k == 0 else -1]
            ref = pin.get("centre") if pin.get("centre") is not None else pin["point"]
            if np.allclose(ref, old[k], atol=1e-3) and not np.allclose(new, old[k], atol=1e-9):
                dl = np.array(new, float) - np.array(old[k], float)
                for key in ("point", "centre"):
                    if pin.get(key) is not None:
                        pin[key] = [round(float(a + b), 6) for a, b in zip(pin[key], dl)]

    def point_edited(self, item):
        """X, Y or Z of a point was typed over."""
        if self.busy:
            return
        r, c = item.row(), item.column()
        pts = self.p["path"]["points"]
        if not (0 <= r < len(pts)) or c not in (1, 2, 3):
            return
        old = self.ends()
        try:
            v = round(read_len(item.text()), 6)
        except ValueError:
            self.say("That is not a usable number.", True)
            self.refill()
            return
        self.key_snapshot()
        pts[r][c - 1] = v
        self.follow_ends(old)
        self.fit_count()
        self.refill()
        self.changed()

    def path_row_changed(self):
        self.btn_del_pt.setEnabled(self.tbl_path.currentRow() >= 0)

    def toggle_pick_path(self):
        self.pick = "path" if self.btn_pick_path.isChecked() else None
        self.say("Click in the view to add points along the path.  Esc when done." if self.pick else "")
        self.arm()

    def add_point(self):
        pts = self.p["path"]["points"]
        try:
            step = cc.link_params(self.p)["li"] * 2
        except cc.ChainError:
            step = 20.0
        self.ghost = None
        old = self.ends()
        cc.add_point(self.p, [0.0, 0.0, 0.0] if not pts else [round(pts[-1][0] + step, 6), pts[-1][1], pts[-1][2]])
        self.follow_ends(old)
        self.fit_count()
        self.refill()
        self.tbl_path.selectRow(len(self.p["path"]["points"]) - 1)
        self.changed()

    def remove_point(self):
        r = self.tbl_path.currentRow()
        if 0 <= r < len(self.p["path"]["points"]):
            self.ghost = None
            old = self.ends()
            cc.remove_point(self.p, r)
            self.follow_ends(old)
            self.fit_count()
            self.refill()
            self.changed()

    # ------------------------------------------------------------------ the link and the count
    def style_changed(self, *a):
        if self.busy:
            return
        self.p["link"]["style"] = self.cmb_style.currentData()
        self.fill_link()
        self.fit_count()
        self.refill()
        self.changed()

    def count_mode_picked(self, v):
        if self.busy:
            return
        if v == "fixed":                                            # the number it has now: switching does not change the chain
            try:
                self.p["count"]["n"] = cc.link_count(self.p)
            except cc.ChainError:
                pass
        self.p["count"]["mode"] = v
        self.fit_count()
        self.refill()
        self.changed()

    def count_edited(self):
        if self.busy:
            return
        try:
            v = int(float(self.ed_n.text().replace(",", ".")))
            if v < 3:
                raise ValueError
            self.p["count"]["n"] = v
        except ValueError:
            self.say("The number of links is a whole number, 3 or more.", True)
        self.fit_count()
        self.refill()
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
        except ValueError:
            self.say("That is not a usable number.", True)
        self.busy = True
        self.fill_link()
        self.busy = False
        self.fit_count()
        self.refill()
        self.changed()

    # ------------------------------------------------------------------ the held links
    def held_entry(self, j, n, mode, side=None):
        """The pin or lock that holds link j where the path lays it now: a pin holds the centre of the curve at one end, a lock the centre of the link, its direction and its flat side.  "centre" is
        where the path passes through the link (the layout keeps the link there when a path point is on it)."""
        c, a, z = self.frame_of(j)
        key = "start" if j == 0 else "end" if j == n - 1 else j
        cen = [round(float(v), 3) for v in c]
        if mode == "lock":
            return {"link": key, "hold": "lock", "point": list(cen), "dir": [round(float(v), 5) for v in a], "axis": [round(float(v), 5) for v in z], "centre": list(cen)}
        if side is None:
            side = -1 if j < (n - 1) / 2.0 else 1                      # the end of the link on the side of the nearer end of the chain
        pt = c + side * a * self.half_straight()
        return {"link": key, "point": [round(float(v), 3) for v in pt], "axis": None, "side": "start" if side < 0 else "end", "centre": cen}

    def hold_picked(self, v):
        """Free / Pin / Lock for the picked link."""
        if self.busy:
            return
        j = self.sel_link
        if j is None:
            return
        n = self.n_links()
        if self.frame_of(j) is None:
            self.say("The path is not laid yet: add points to the path first.", True)
            self.fill_sel()
            return
        pins = self.p["pins"]
        r = self.pin_at(j, n)
        cur = "free" if r < 0 else "lock" if pins[r].get("hold") == "lock" else "pin"
        if v == cur:
            return
        if v == "free":
            del pins[r]
        else:
            entry = self.held_entry(j, n, v)
            if r >= 0:
                pins[r] = entry
            else:
                pins.append(entry)
        pins.sort(key=lambda q: self.link_index(q, n))
        self.refill()
        self.changed()
        self.refresh_view(fit=False)

    def set_pin_side(self, r, side):
        pin = self.p["pins"][r]
        j = self.link_index(pin)
        fr = self.frame_of(j)
        if fr is None:
            return
        c = np.array(pin["centre"], float) if pin.get("centre") is not None else fr[0]
        pin["side"] = "start" if side < 0 else "end"
        pin["point"] = [round(float(v), 3) for v in c + side * fr[1] * self.half_straight()]
        self.refill()
        self.changed()
        self.say(f"Pinned end: toward the {'start' if side < 0 else 'end'}.")

    def pick_link(self, i, x=None, y=None):
        """A link was clicked in the view: it is the picked one.  A click near the loop at the other end of the picked pin pins that end."""
        n = self.n_links()
        if not (0 <= i < n):
            return
        if i == self.sel_link:
            r = self.pin_at(i, n)
            if r >= 0 and self.p["pins"][r].get("hold") != "lock" and x is not None:
                s = self.view.side_at(i, x, y)
                if s is not None and s != cc.pin_side(self.p["pins"][r]):
                    self.set_pin_side(r, s)
            return
        self.ghost = None
        self.sel_link = i
        self.refill()
        self.refresh_view(fit=False)

    def held_row_changed(self):
        if self.busy:
            return
        r = self.tbl_pins.currentRow()
        pins = self.p.get("pins") or []
        if 0 <= r < len(pins):
            try:
                self.sel_link = self.link_index(pins[r])
            except (TypeError, ValueError):
                return
            self.ghost = None
            self.fill_sel()
            self.refresh_view(fit=False)

    def place_edited(self):
        """X, Y or Z of the place of the picked pin or lock was typed over: the link is held there."""
        if self.busy or self.sel_link is None:
            return
        j = self.sel_link
        r = self.pin_at(j)
        if r < 0:
            return
        try:
            q = np.array([read_len(e.text()) for e in self.ed_pl], float)
        except ValueError:
            self.say("A place is three numbers.", True)
            self.fill_sel()
            return
        pin = self.p["pins"][r]
        fr = self.frame_of(j)
        pin["point"] = [round(float(c), 3) for c in q]
        if pin.get("hold") == "lock":
            pin["centre"] = list(pin["point"])
        elif fr is not None:
            pin["centre"] = [round(float(c - cc.pin_side(pin) * a * self.half_straight()), 3) for c, a in zip(q, fr[1])]
        self.refill()
        self.changed()

    def turn_edited(self):
        """X, Y or Z of the turn of the picked lock was typed over."""
        if self.busy or self.sel_link is None:
            return
        j = self.sel_link
        r = self.pin_at(j)
        if r < 0 or self.p["pins"][r].get("hold") != "lock":
            return
        pin = self.p["pins"][r]
        try:
            rx, ry, rz = [float(e.text().replace(",", ".")) for e in self.ed_turn]
        except ValueError:
            self.say("A turn is three numbers of degrees.", True)
            self.fill_sel()
            return
        R = pm.euler_matrix(rx, ry, rz)
        pin["dir"] = [round(float(c), 5) for c in R[:, 0]]
        pin["axis"] = [round(float(c), 5) for c in R[:, 2]]
        self.refill()
        self.changed()

    # ------------------------------------------------------------------ moving and turning links in the view (or by typing a place)
    def key_snapshot(self):
        """Keep the path as it is (the view draws it dashed) until another link is picked: the first change calls this, the later ones find it kept."""
        if self.ghost is None:
            try:
                self.ghost = np.array(cc.path_polyline(self.p), float)
            except cc.ChainError:
                pass

    def drag_ok(self):
        """A link can be dragged: the chain is live (not locked), the Chain step is on and the view is not waiting for a click."""
        return self.sim is not None and not self.p.get("lock") and self.step == "chain" and self.pick is None

    def link_drag_begin(self, i, kind):
        """A link is taken in the view.  Returns what the drag works on: (centre, direction, flat side), the flat side None for a move.  A move pulls a free link (the chain follows, and lets go
        when the button is let go), moves the point a pin holds, or moves a lock.  A turn turns a lock; a pin is turned about its point while the button is down; a free link becomes a lock
        where it is (Esc gives it back), because a link is turned by holding it.  None when this drag cannot start."""
        s = self.sim
        n = self.n_links()
        if s is None or not (0 <= i < n):
            return None
        self.pick_link(i)
        fr = self.frame_of(i)
        if fr is None:
            return None
        pins = self.p["pins"]
        r = self.pin_at(i, n)
        hold = "free" if r < 0 else "lock" if pins[r].get("hold") == "lock" else "pin"
        d = {"j": i, "r": r, "kind": kind, "hold": hold, "centre": fr[0], "dir": fr[1], "flat": fr[2], "snap": json.loads(json.dumps(pins)), "made_lock": False, "pin_turn": False, "grab": False}
        if hold == "pin":
            try:
                d["pin0"] = np.array(cc.pins_mm(self.p, n)[r]["P"], float)
            except (cc.ChainError, IndexError):
                d["pin0"] = fr[0].copy()
            d["cen0"] = np.array(pins[r]["centre"], float) if pins[r].get("centre") is not None else fr[0].copy()
        s.dragging = True
        s.wake()
        self.drag0 = d
        if kind == "move":
            if hold == "free":
                s.world.grab(i, (0.0, 0.0, 0.0), fr[0])
                d["grab"] = True
            return fr[0], fr[1], None
        if hold == "pin":                                                # turned about its point while the button is down
            d["pin_turn"] = True
            return fr[0], fr[1], fr[2]
        if hold == "free":
            entry = self.held_entry(i, n, "lock")
            pins.append(entry)
            pins.sort(key=lambda q: self.link_index(q, n))
            d["r"] = self.pin_at(i, n)
            d["made_lock"] = True
            s.sync_holds(self.p)
            self.hold_key = self.live_key()
            self.refill()
            self.refresh_view(fit=False)
            return fr[0], fr[1], fr[2]
        pin = pins[r]
        return fr[0], np.array(pin["dir"], float) if pin.get("dir") else fr[1], np.array(pin["axis"], float) if pin.get("axis") else fr[2]

    def link_drag_apply(self, pt, v, f):
        """The link being dragged is at pt, runs in direction v and faces f (chain_drag.KeyDrag.cur): the world follows."""
        d, s = self.drag0, self.sim
        if d is None or s is None:
            return
        pins = self.p["pins"]
        r, i = d["r"], d["j"]
        pt = np.asarray(pt, float)
        if d["kind"] == "move":
            if d["hold"] == "free":
                s.world.grab_to(pt)
            elif 0 <= r < len(pins):
                pin = pins[r]
                if d["hold"] == "pin":
                    delta = pt - d["centre"]
                    pin["point"] = [round(float(c), 3) for c in d["pin0"] + delta]
                    pin["centre"] = [round(float(c), 3) for c in d["cen0"] + delta]
                else:
                    pin["point"] = [round(float(c), 3) for c in pt]
                    pin["centre"] = list(pin["point"])
                s.sync_holds(self.p)
        elif d["pin_turn"]:
            q = sm.quat_from_dir_axis(v, f)
            a = cp.matrix_from_quat(q)[:, 0]
            c = d["pin0"] - cc.pin_side(pins[r]) * a * self.half_straight()
            s.world.lock(i, c, q)
            s._temp.add(i)
        elif 0 <= r < len(pins):
            pins[r]["dir"] = [round(float(c), 5) for c in v]
            if f is not None:
                pins[r]["axis"] = [round(float(c), 5) for c in f]
            s.sync_holds(self.p)
        self.hold_key = self.live_key()
        self.last_key = self.state_key()
        self.touch()
        s.wake()
        self.refill()
        self.update_readouts()

    def link_drag_end(self, commit=True):
        """The drag is over.  Not committed (Esc): the held links go back to what they were (a move of a free link cannot be taken back: the chain has moved)."""
        d, self.drag0 = self.drag0, None
        s = self.sim
        if d is None:
            return
        i = d["j"]
        if s is not None:
            s.dragging = False
            if d["grab"]:
                s.world.release()
            if i in s._temp:
                s._temp.discard(i)
                s.world.unlock(i)
            if not commit:
                self.p["pins"] = d["snap"]
                s.sync_holds(self.p)
            else:
                if d["hold"] == "lock":
                    s.stop_where_it_is(i)                                  # a lock pulled beyond what the chain allows stays where the chain stopped it
                s.write_back(self.p)
            self.hold_key = self.live_key()
            s.wake()
        self.sel_link = i
        self.last_key = self.state_key()
        self.refill()
        self.update_readouts()
        self.refresh_view(fit=False)
        if not commit:
            self.say("Drag cancelled.")

    def view_picked(self, mode, pt):
        """A click in the view took this point (mm)."""
        pt = [round(float(v), 3) for v in pt]
        if mode == "path":
            self.ghost = None
            old = self.ends()
            cc.add_point(self.p, pt)
            self.follow_ends(old)
            self.fit_count()
            self.refill()
            self.changed()
            self.say(f"Point {len(self.p['path']['points'])} added.")

    # ------------------------------------------------------------------ the simulation
    def start_key(self):
        """What the live chain is started from: another path, link or count starts it again."""
        return json.dumps([self.p["path"], self.p["link"], self.p["count"]], sort_keys=True, default=str)

    def live_key(self):
        """What the live chain is given while it runs: the held links, the contacts, gravity and the input."""
        return json.dumps([self.p["pins"], self.p["contacts"], self.p.get("gravity"), id(self.scene)], sort_keys=True, default=str)

    def sync_sim(self):
        """The live chain follows the project: it is made (from the path, or from the position that was just unlocked) when there is none or the path, the link or the count changed; the held
        links, the contacts and gravity are given to it while it runs.  None while the chain is locked, the path is not laid, or the input is still loading."""
        if self.p.get("lock"):
            self.sim, self.sim_key, self.sim_error = None, None, ""
            return
        if not self.p["path"]["points"]:
            self.sim, self.sim_key, self.sim_error = None, None, ""
            return
        if not cp.available():
            self.sim, self.sim_error = None, "The physics library is missing, so the chain cannot be simulated here: " + str(cp.error() or "chain_phys is not built for this system.")
            return
        if self.p.get("source") and self.scene is None:                          # the input is loading: the chain starts when it is there (load_done)
            self.sim, self.sim_key, self.sim_error = None, None, ""
            return
        key = self.start_key()
        moved = False
        if self.sim is None or key != self.sim_key:
            if self.sim is None and key == self.sim_key and self.sim_error:       # it could not be made from this, and nothing has changed
                return
            self.sim_key = key
            try:
                self.sim = sm.Session(self.p, self.scene, start=self.sim_start)
                self.sim_error = ""
            except (cc.ChainError, ValueError, IndexError) as ex:
                self.sim, self.sim_error = None, str(ex)
            self.sim_start = None
            self.hold_key = self.live_key()
            self.sim_t, moved = 0.0, True
        elif self.live_key() != self.hold_key:
            self.hold_key = self.live_key()
            self.sim.sync_obstacles(self.p, self.scene)
            self.sim.world.gravity_direction(self.p.get("gravity", (0.0, 0.0, -1.0)))
            self.sim.sync_holds(self.p)
            moved = True
        if self.sim is not None:
            mode, g, damp = self.sim_settings()
            if (self.sim.mode, self.sim.user_g, self.sim.damping) != (mode, g, damp):
                self.sim.set_mode(mode, g, damp)
                moved = True
            if moved:
                self.sim.wake()
                self.was_settled = False
        self.start_timer()

    def start_timer(self):
        """The simulation is stepped by a timer while the window is on screen (OPARA_CHAIN_NO_TIMER=1: not at all, so that a test steps it by hand with sim_step)."""
        if self.sim is not None and self.view.plotter is not None and not os.environ.get("OPARA_CHAIN_NO_TIMER") and not self.timer.isActive():
            self.timer.start()

    def showEvent(self, ev):
        super().showEvent(ev)
        self.sim_t = 0.0
        self.start_timer()

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self.timer.stop()

    def sim_mode_picked(self, v):
        if self.busy:
            return
        self.p.setdefault("sim", {})["mode"] = v
        self.changed(view=False)

    def sim_edited(self):
        if self.busy:
            return
        S = self.p.setdefault("sim", {})
        try:
            g = float(self.ed_g.text().replace(",", "."))
            damp = float(self.ed_damp.text().replace(",", "."))
            if g < 0 or damp < 0:
                raise ValueError
            S["g"], S["damping"] = g, damp
        except ValueError:
            self.say("Gravity and damping are numbers of 0 or more.", True)
        self.fill_sim()
        self.changed(view=False)

    def settle_clicked(self, sync=False):
        """Settle now: Run with gravity at full speed until the chain stops moving (or 1800 steps).  sync: wait for it here (tests and scripts); else the timer runs it in pieces."""
        s = self.sim
        if s is None or self.p.get("lock"):
            return False
        self.p.setdefault("sim", {})["mode"] = "run"
        self.busy = True
        try:
            self.fill_sim()
        finally:
            self.busy = False
        mode, g, damp = self.sim_settings()
        s.set_mode(mode, g, damp)
        s.settle_now()
        self.touch()
        self.last_key = self.state_key()
        if sync:
            while s.step_fast(60):
                pass
            self.after_step(True)
        else:
            self.say("Settling...")
        self.update_readouts()
        return True

    def tick(self):
        """About 60 times a second while the window is on screen: the live chain takes the steps the time since the last tick is worth (not while it is at rest, locked, or hidden)."""
        s = self.sim
        if s is None or self.p.get("lock") or not self.isVisible():
            self.sim_t = 0.0
            return
        now = time.monotonic()
        dt = (now - self.sim_t) if self.sim_t else 1.0 / 60.0
        self.sim_t = now
        if s.fast_left > 0:
            s.step_fast(40)
        elif s.settled and not s.dragging:
            return
        else:
            s.step(int(min(max(round(dt * 60.0), 1), 3)))
        self.after_step()

    def sim_step(self, frames=1):
        """Take `frames` steps here and now (the tests and scripts; the window does it by itself while it is on screen).  Returns the physics' numbers, or None when there is no live chain."""
        s = self.sim
        if s is None:
            return None
        s.step(frames)
        self.after_step(True)
        return s.world.stats()

    def after_step(self, force=False):
        """The view takes the new poses; a lock that the physics held back is written into the project; the status line is made again every few steps and when the chain comes to rest."""
        s = self.sim
        if s is None:
            return
        X, Q = s.poses()
        self.view.update_live(X, Q)
        self.sim_n += 1
        if s.write_back(self.p):
            self.hold_key = self.live_key()
            self.last_key = self.state_key()
            self.touch()
            if self.sim_n % 3 == 0 or force:
                self.refill()
        flip = s.settled != self.was_settled
        if flip or force or self.sim_n % 8 == 0:
            self.was_settled = s.settled
            self.update_sim_status()
            if flip or force:
                self.lbl_result.setText(self.result_html())
                if flip and s.settled:
                    self.view.refresh_shadow()
            if flip and s.settled and s.fast_left == 0 and self.msg.text() == "Settling...":
                self.say("")

    def update_sim_status(self):
        if self.p.get("lock"):
            text = "Locked"
        elif self.sim is not None:
            text = self.sim.status_text()
        elif self.sim_error:
            text = "Not running"
        elif self.loader is not None:
            text = "Loading the input..."
        else:
            text = "Add points to the path to start"
        self.lbl_sim_status.setText(text)

    def result_html(self):
        """The checks of the chain as it is: of the locked position, or of the live chain once it is at rest."""
        lk = self.p.get("lock")
        if lk:
            v, what = lk.get("check") or {}, "locked"
        elif self.sim is not None:
            if not self.sim.settled:
                return f"<span style='color:{K.MUTED}'>The checks are made when the chain is at rest, or when you lock it.</span>"
            v, what = self.sim.check(), "live"
        elif self.sim_error:
            return f"<span style='color:{K.WARN}'>{self.sim_error}</span>"
        else:
            return ""
        if not v:
            return ""
        head = f"<b style='color:{K.GOOD}'>The checks pass.</b>" if v.get("ok") else f"<b style='color:{K.BAD}'>The checks found problems:</b>"
        lines = [head]
        if not v.get("ok"):
            lines += [f"&bull; {x}" for x in v.get("problems", [])]
        lines += [f"<span style='color:{K.WARN}'>&bull; {x}</span>" for x in v.get("warnings", [])]
        lines.append(f"<span style='color:{K.MUTED}'>{v.get('links', 0)} links; wires clear each other by {v.get('clearance', 1.0):.2f} (1 = touching, under {sm.OK_CLEAR:g} is crossing); "
                     f"pins and locks hold to {v.get('pin_miss', 0.0):.2f} wire diameters; {v.get('penetration', 0.0):.2f} wire diameters into an obstacle.</span>")
        return "<br>".join(lines)

    # ------------------------------------------------------------------ lock
    def lock_now(self, force=False):
        """Keep the chain where it is now as the locked position, settled or not.  False (and a line saying why) when there is no live chain, or the checks found problems and force is off."""
        if self.p.get("lock"):
            self.say("The chain is locked already: Unlock it first.", True)
            return False
        s = self.sim
        if s is None:
            self.say("Nothing to lock yet: " + (self.sim_error or "lay a path first."), True)
            return False
        s.write_back(self.p)
        res = s.result()
        try:
            cc.lock(self.p, res, force=force)
        except cc.ChainError as ex:
            self.say(str(ex), True)
            return False
        lk = self.p["lock"]
        lk["settled"], lk["speed"] = bool(s.settled), round(float(s.speed), 2)
        self.sim, self.sim_key = None, None
        self.touch()
        self.last_key = self.state_key()
        self.refill()
        self.update_readouts()
        self.refresh_view(fit=False)
        self.say("Unlock to move the chain again.")
        return True

    def lock_clicked(self):
        s = self.sim
        if s is None:
            self.say("Nothing to lock yet: " + (self.sim_error or "lay a path first."), True)
            return
        v = s.check()
        if not v["ok"]:
            ans = QMessageBox.question(self, "Lock with problems", "The checks found problems:\n\n- " + "\n- ".join(v["problems"]) + "\n\nLock this position anyway?")
            if ans != QMessageBox.StandardButton.Yes:
                return
            self.lock_now(force=True)
            return
        self.lock_now()

    def unlock_clicked(self):
        lk = self.p.get("lock")
        cc.unlock(self.p)
        self.sim_start = lk["links"] if lk else None
        self.sim_key = None
        self.touch()
        self.sync_sim()
        self.refill()
        self.update_readouts()
        self.refresh_view(fit=False)
        self.say("Unlocked: the chain moves again from the position it was locked in.")

    # ------------------------------------------------------------------ the output
    def only_toggled(self, on):
        if self.busy:
            return
        self.p["output"]["chain_only"] = bool(on)
        self.touch()
        self.fill_output()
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
