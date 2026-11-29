"""trainer_split.py - the Trainer's "Auto split" window: cut the pictures of some sets into blocks of consecutive pictures and give each block to training or validation,
balanced on pictures, boxes of each class, boxes with a distance and the distance ranges.

All the numbers come from dataset_split.py (through TrainingProject.split_plan); this file only shows a plan, lets the person change the settings and pin blocks, and writes the plan
when Apply is pressed.  Nothing is written before that: every change of a setting makes a new plan to look at.
"""
import os
import random
import sys

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QFont
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem,
                             QMenu, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import trainer_core as tc  # noqa: E402
import ui_kit  # noqa: E402

tc.libs()                                                    # puts the annotator's modules on the path (raises when that add-on is missing)
import dataset_split as dsp  # noqa: E402

SIDE_TEXT = {"train": "Training", "val": "Validation", None: "Not decided yet"}
def _tint(color, alpha):
    c = QColor(color)
    c.setAlpha(alpha)
    return c


TINT_VAL = _tint(ui_kit.TEAL, 38)                            # a validation block is lightly teal, a pinned one lightly amber (colours of ui_kit, so the palette check stays quiet)
TINT_PIN = _tint(ui_kit.WARN, 48)
INTRO = ("Neighbouring pictures of one recording look almost the same, so the split is made in blocks: a block is a run of pictures in a row, and the whole block goes to training "
         "or to validation. The blocks are chosen so that validation holds about the same share of everything - pictures, boxes of each class, boxes with a distance and each distance range.")
BLOCK_TIP = "How many pictures in a row go to the same side. Counted in pictures, not seconds."
GAP_TIP = ("Pictures of the training block next to a validation block that are left out of both, so a training picture is never a near-copy of a validation one. "
           "They come out of the training block; the validation block stays whole.")
SHARE_TIP = "About how much of all the pictures (and of every count below) should be validation."
SEED_TIP = "The same seed gives the same split. Re-roll tries another one. It only matters for blocks that are decided now."
REDO_TIP = ("Cut every set into blocks again at the block size above and decide all of them again. Blocks you pinned stay as they are when they come out with the same pictures. "
            "Without this, blocks decided before keep their side and only pictures added since are decided.")


def _row_label(name):
    """'boxes: person' -> 'Boxes: person' ... the counts of dataset_split.feature_names in plain words."""
    for old, new in (("distance boxes: ", "Boxes with a distance: "), ("boxes: ", "Boxes: "), ("range: ", "Distance range: ")):
        if name.startswith(old):
            return new + name[len(old):]
    return name.capitalize()


def _item(text, align=None, bold=False, color=None, bg=None):
    it = QTableWidgetItem(str(text))
    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if align is not None:
        it.setTextAlignment(align)
    if bold:
        f = QFont()
        f.setBold(True)
        it.setFont(f)
    if color:
        it.setForeground(QBrush(QColor(color)))
    if bg is not None:
        it.setBackground(QBrush(bg))
    return it


RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


class SplitDialog(QDialog):
    """The window.  `tab` is the Trainer tab (it owns the TrainingProject as `tab.tp`); `preselect` = sets to tick when the window opens.
    After exec(): `applied` (a plan was written), `ended` (the split was ended), `removed` (distorted copies deleted by Apply)."""

    def __init__(self, tab, preselect=(), parent=None):
        super().__init__(parent or tab)
        self.tab, self.tp = tab, tab.tp
        self.setWindowTitle("Auto split: training and validation")
        self.resize(1120, 740)
        self.applied = self.ended = False
        self.removed = 0
        self._plan = None
        self._pins = {}                                      # {tuple of a block's pictures: 'train' | 'val' | None}: pins set in this window, not stored yet
        self._cache = {}                                     # {picture id: counts}: the label files are read once
        self._inputs = {}                                    # {tuple of set ids: inputs}
        self._loading = True
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._replan)
        self._build(preselect)
        self._loading = False
        self._replan()

    # ------------------------------------------------------------------ the window
    def _build(self, preselect):
        outer = QHBoxLayout(self)
        outer.setSpacing(10)
        left = QVBoxLayout()
        right = QVBoxLayout()
        outer.addLayout(left, 0)
        outer.addLayout(right, 1)

        intro = ui_kit.note(INTRO)
        intro.setWordWrap(True)
        intro.setMaximumWidth(340)
        left.addWidget(intro)

        left.addWidget(self._head("Sets in the split"))
        self.sets_list = QListWidget()
        self.sets_list.setMaximumWidth(340)
        self.sets_list.setMinimumHeight(110)
        rows = self.tp.sets()
        want = set(preselect)
        for row in rows:
            it = QListWidgetItem(f"{row['session_id']}   ({row['samples']} pictures, {row['annotated']} annotated)")
            it.setData(Qt.ItemDataRole.UserRole, row["session_id"])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            on = row["role"] == "split" or row["session_id"] in want
            it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            if row["role"] == "val" and row["session_id"] not in want:
                it.setToolTip("This whole set is validation now. Tick it to split it in blocks instead.")
            self.sets_list.addItem(it)
        self.sets_list.itemChanged.connect(lambda _i: self._changed())
        left.addWidget(self.sets_list)
        left.addWidget(ui_kit.note("A set that is not ticked keeps what it is set to on the Data page (all training, or all validation)."))

        left.addWidget(self._head("Settings"))
        cfg = self.tp.data.split_settings()
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        self.block = self._spin(dsp.BLOCK_RANGE[0], dsp.BLOCK_RANGE[1], cfg["block"], BLOCK_TIP)
        self.gap = self._spin(0, dsp.GAP_MAX, cfg["gap"], GAP_TIP)
        self.share = self._spin(int(dsp.SHARE_RANGE[0] * 100), int(dsp.SHARE_RANGE[1] * 100), round(cfg["share"] * 100), SHARE_TIP, " %")
        self.seed = self._spin(0, 999999, cfg["seed"], SEED_TIP)
        self.reroll = QPushButton("Re-roll")
        self.reroll.setToolTip(SEED_TIP)
        self.reroll.clicked.connect(self._reroll)
        for r, (text, w, tip) in enumerate((("Block (pictures)", self.block, BLOCK_TIP), ("Gap (pictures)", self.gap, GAP_TIP), ("Validation share", self.share, SHARE_TIP))):
            lb = QLabel(text)
            lb.setToolTip(tip)
            grid.addWidget(lb, r, 0)
            grid.addWidget(w, r, 1, 1, 2)
        lb = QLabel("Seed")
        lb.setToolTip(SEED_TIP)
        grid.addWidget(lb, 3, 0)
        grid.addWidget(self.seed, 3, 1)
        grid.addWidget(self.reroll, 3, 2)
        grid.setColumnStretch(1, 1)
        holder = QWidget()
        holder.setLayout(grid)
        holder.setMaximumWidth(340)
        left.addWidget(holder)
        self.redo = QCheckBox("Decide everything again")
        self.redo.setToolTip(REDO_TIP)
        self.redo.toggled.connect(lambda _c: self._changed())
        left.addWidget(self.redo)
        self.redo_note = ui_kit.note(REDO_TIP)
        self.redo_note.setWordWrap(True)
        self.redo_note.setMaximumWidth(340)
        left.addWidget(self.redo_note)
        left.addStretch(1)

        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("font-weight:600;")
        right.addWidget(self.summary)
        right.addWidget(ui_kit.note("The table counts every annotated picture of the project. Sets that are not in the split count as the Data page sets them (all training, or all validation)."))
        self.preview = QTableWidget(0, 6)
        self.preview.setHorizontalHeaderLabels(["", "Training", "Validation", "Left out", "Validation share", "Aim"])
        hh = self.preview.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in range(1, 6):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.preview.verticalHeader().setVisible(False)
        self.preview.verticalHeader().setDefaultSectionSize(22)
        self.preview.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.preview.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.preview.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)      # every row is on show: it is the whole balance
        right.addWidget(self.preview, 0)
        self.warn = QLabel("")
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet(f"color:{ui_kit.WARN};")
        right.addWidget(self.warn)

        right.addWidget(self._head("Blocks"))
        self.blocks_info = ui_kit.note("")
        self.blocks_info.setWordWrap(True)
        right.addWidget(self.blocks_info)
        self.blocks = QTableWidget(0, 7)
        self.blocks.setHorizontalHeaderLabels(["Set", "Block", "Pictures", "Annotated", "Goes to", "Pinned", "New"])
        bh = self.blocks.horizontalHeader()
        bh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in range(1, 7):
            bh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.blocks.verticalHeader().setVisible(False)
        self.blocks.verticalHeader().setDefaultSectionSize(22)
        self.blocks.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.blocks.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.blocks.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.blocks.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.blocks.customContextMenuRequested.connect(self._block_menu)
        self.blocks.setMinimumHeight(150)
        right.addWidget(self.blocks, 4)
        pins = QHBoxLayout()
        self.pin_val = QPushButton("Pin to validation")
        self.pin_train = QPushButton("Pin to training")
        self.pin_off = QPushButton("Remove pin")
        for b, side in ((self.pin_val, "val"), (self.pin_train, "train"), (self.pin_off, None)):
            b.setToolTip("A pinned block keeps its side whatever the settings say; the other blocks are balanced around it.")
            b.clicked.connect(lambda _c=False, s=side: self._pin(s))
            pins.addWidget(b)
        pins.addStretch(1)
        right.addLayout(pins)
        self.blocks.itemSelectionChanged.connect(self._pin_buttons)

        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        self.msg.setStyleSheet(f"color:{ui_kit.WARN};")
        right.addWidget(self.msg)
        buttons = QHBoxLayout()
        self.end_btn = QPushButton("End the split...")
        self.end_btn.setToolTip("Every set goes back to training (a set held out whole stays validation). The blocks are forgotten.")
        self.end_btn.clicked.connect(self._end)
        self.apply_btn = QPushButton("Apply")
        ui_kit.primary(self.apply_btn)
        self.apply_btn.clicked.connect(self._apply)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.reject)
        self.end_btn.setEnabled(bool(self.tp.data.split_sets()))
        buttons.addWidget(self.end_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.apply_btn)
        buttons.addWidget(self.close_btn)
        right.addLayout(buttons)

    @staticmethod
    def _head(text):
        lb = QLabel(text.upper())
        lb.setStyleSheet(f"color:{ui_kit.MUTED}; font-size:11px; font-weight:600; letter-spacing:1px;")
        return lb

    def _spin(self, lo, hi, value, tip, suffix=""):
        sp = QSpinBox()
        sp.setRange(lo, hi)
        sp.setValue(int(value))
        sp.setToolTip(tip)
        if suffix:
            sp.setSuffix(suffix)
        sp.valueChanged.connect(lambda _v: self._changed())
        return sp

    # ------------------------------------------------------------------ what is chosen
    def chosen_sets(self):
        return [self.sets_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.sets_list.count())
                if self.sets_list.item(i).checkState() == Qt.CheckState.Checked]

    def settings(self):
        return {"block": self.block.value(), "gap": self.gap.value(), "share": self.share.value() / 100.0, "seed": self.seed.value()}

    def _changed(self):
        if not self._loading:
            self._timer.start()

    def _reroll(self):
        self.seed.setValue(random.randint(1, 999999))

    # ------------------------------------------------------------------ the plan
    def _inputs_for(self, sets):
        key = tuple(sets)
        if key not in self._inputs:
            self._inputs[key] = self.tp.data.split_inputs(sets, cache=self._cache)
        return self._inputs[key]

    def _stored_blocks_of(self, sets):
        chosen = set(sets)
        return [b for b in self.tp.data.split_blocks().values() if b.get("set") in chosen]

    def _replan(self):
        sets = self.chosen_sets()
        self.redo.setEnabled(bool(self._stored_blocks_of(sets)))
        self.redo_note.setVisible(self.redo.isEnabled())
        if not sets:
            self._plan = None
            self._show_empty()
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            inputs = self._inputs_for(sets)
            mode = "redo" if self.redo.isChecked() and self.redo.isEnabled() else "update"
            plan = self.tp.split_plan(self.settings(), mode, sets, inputs, dict(self._pins))
        finally:
            QApplication.restoreOverrideCursor()
        self._plan = plan
        self._loading = True                                  # a gap is always shorter than its block: show the number that is used
        try:
            if self.gap.value() != plan["settings"]["gap"]:
                self.gap.setValue(plan["settings"]["gap"])
        finally:
            self._loading = False
        self._show(plan)

    def _show_empty(self):
        self.summary.setText("No set is ticked.")
        self.preview.setRowCount(0)
        self.blocks.setRowCount(0)
        self.warn.setText("")
        self.blocks_info.setText("")
        self.msg.setText("Tick at least one set to split. To stop splitting altogether, use End the split.")
        self.apply_btn.setEnabled(False)
        self._pin_buttons()

    def _show(self, plan):
        pics = plan["pictures"]
        total = pics["train"] + pics["val"] + pics["unused"]
        share = pics["val"] / max(1, pics["train"] + pics["val"])
        self.summary.setText(f"{pics['train']} training, {pics['val']} validation ({share * 100:.1f} %), {pics['unused']} left out - of {total} annotated pictures in the split")
        self._fill_preview(plan)
        self._fill_blocks(plan)
        self.warn.setText("\n".join(plan["warnings"]))
        self.msg.setText("")
        self.apply_btn.setEnabled(True)
        self._pin_buttons()

    def _fill_preview(self, plan):
        st, aim = plan["stats"], plan["settings"]["share"]
        names = plan["names"]
        self.preview.setRowCount(len(names))
        self.preview.setFixedHeight(self.preview.horizontalHeader().height() + 22 * len(names) + 6)
        for r, name in enumerate(names):
            tr, va, un = st["train"][r], st["val"][r], st["unused"][r]
            all_ = tr + va
            frac = va / all_ if all_ else None
            off = bool(all_) and (va == 0 or abs(frac - aim) > 0.07)
            color = ui_kit.WARN if off else None
            self.preview.setItem(r, 0, _item(_row_label(name), color=color, bold=(r == 0)))
            self.preview.setItem(r, 1, _item(int(tr), RIGHT))
            self.preview.setItem(r, 2, _item(int(va), RIGHT))
            self.preview.setItem(r, 3, _item(int(un), RIGHT))
            self.preview.setItem(r, 4, _item("-" if frac is None else f"{frac * 100:.1f} %", RIGHT, color=color, bold=off))
            self.preview.setItem(r, 5, _item(f"{aim * 100:.0f} %", RIGHT, color=ui_kit.MUTED))

    def _fill_blocks(self, plan):
        blocks = plan["blocks"]
        kept = sum(1 for b in blocks if not b["new"])
        new = sum(1 for b in blocks if b["new"] and b["side"] is not None)
        undecided = sum(1 for b in blocks if b["side"] is None)
        self.blocks_info.setText(f"{len(blocks)} blocks: {kept} kept as decided before, {new} decided now"
                                 + (f", {undecided} with nothing annotated yet (they train until something in them is annotated and the split is updated)" if undecided else "")
                                 + ". Select blocks and pin them to a side if you want them there for good.")
        self.blocks.setUpdatesEnabled(False)
        try:
            self.blocks.setRowCount(len(blocks))
            for r, b in enumerate(blocks):
                bg = TINT_VAL if b["side"] == "val" else None
                if b["pin"] in dsp.SIDES:
                    bg = TINT_PIN
                number = b["id"].rsplit(":", 1)[-1]
                cells = (b["set"], number, len(b["images"]), b["annotated"], SIDE_TEXT.get(b["side"], str(b["side"])),
                         SIDE_TEXT[b["pin"]] if b["pin"] in dsp.SIDES else "", "new" if b["new"] else "")
                for c, v in enumerate(cells):
                    it = _item(v, RIGHT if c in (1, 2, 3) else None, bold=(c == 5 and bool(v)), bg=bg)
                    if c == 0:
                        it.setData(Qt.ItemDataRole.UserRole, tuple(b["images"]))
                    self.blocks.setItem(r, c, it)
        finally:
            self.blocks.setUpdatesEnabled(True)

    # ------------------------------------------------------------------ pins
    def _selected_keys(self):
        rows = sorted({i.row() for i in self.blocks.selectedIndexes()})
        out = []
        for r in rows:
            it = self.blocks.item(r, 0)
            if it is not None:
                out.append(it.data(Qt.ItemDataRole.UserRole))
        return out

    def _pin_buttons(self):
        has = bool(self._selected_keys())
        for b in (self.pin_val, self.pin_train, self.pin_off):
            b.setEnabled(has)

    def _pin(self, side):
        keys = self._selected_keys()
        if not keys:
            return
        for k in keys:
            self._pins[tuple(k)] = side
        self._replan()

    def _block_menu(self, pos):
        if not self._selected_keys():
            return
        m = QMenu(self)
        m.addAction("Pin to validation", lambda: self._pin("val"))
        m.addAction("Pin to training", lambda: self._pin("train"))
        m.addAction("Remove pin", lambda: self._pin(None))
        m.exec(self.blocks.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ the buttons
    def _apply(self):
        plan = self._plan
        if plan is None or not plan["sets"]:
            return
        if self.redo.isChecked() and self.redo.isEnabled():
            ans = QMessageBox.question(self, "Decide everything again",
                                       "Every block will be cut and chosen again, so pictures that were validation can become training and the other way round. "
                                       "Scores of models trained before will not be comparable with the new ones.\n\nApply?",
                                       QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if ans != QMessageBox.StandardButton.Yes:
                return
        self.removed = self.tp.apply_split(plan)
        self.applied = True
        self.accept()

    def _end(self):
        ans = QMessageBox.question(self, "End the split",
                                   "Every set that is split in blocks goes back to training (a set held out whole stays validation), and the blocks are forgotten.\n\nEnd the split?",
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if ans != QMessageBox.StandardButton.Yes:
            return
        self.tp.clear_split()
        self.ended = True
        self.accept()
