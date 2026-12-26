"""The Configurations and Display tabs of the left panel (for parts and for assemblies)."""
from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QMenu, QMessageBox,
                             QPushButton, QSizePolicy, QSlider, QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import asm_cfg_follow
import material_look
import unitctl


def color_css(c):
    return "#%02x%02x%02x" % tuple(int(round(255 * x)) for x in c)


LOCK_TEXT = QColor("#7b8494")
LOCK_FILL = QColor("#f1f3f7")


def lock_icon(px=12):
    """A small padlock, drawn here (no file, no font): what marks a name or a column that a sheet drives."""
    pm_ = QPixmap(px, px)
    pm_.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm_)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(LOCK_TEXT)
    pen.setWidthF(1.3)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(int(px * 0.28), 1, int(px * 0.44), int(px * 0.5), 0, 180 * 16)
    p.setBrush(QBrush(LOCK_TEXT))
    p.drawRoundedRect(int(px * 0.18), int(px * 0.42), int(px * 0.64), int(px * 0.5), 1.5, 1.5)
    p.end()
    return QIcon(pm_)


# ---------------------------------------------------------------------------------------------- configurations
class ConfigPanel(QWidget):
    """Tree of configurations + the configuration table.  `owner` is the part window or the assembly window;
    `model` (a property of the owner) is its Document / Assembly, which provides the cfg_* methods."""

    def __init__(self, owner, noun):
        super().__init__()
        self.owner, self.noun = owner, noun
        self.busy = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        self.chip_row = QWidget()                  # "Driven by <sheet> > <table>" and the columns it drives, while a sheet drives the table (parts only: cfg_link.py)
        crow = QHBoxLayout(self.chip_row)
        crow.setContentsMargins(0, 0, 0, 0)
        self.chip = QLabel()
        self.chip.setStyleSheet("background:#e8f1fd; color:#14529f; padding:1px 9px; border-radius:9px;")
        self.chip.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.chip_more = QLabel()
        self.chip_more.setStyleSheet("color:#7b8494;")
        self.chip_more.setWordWrap(True)
        crow.addWidget(self.chip)
        crow.addWidget(self.chip_more, 1)
        self.chip_row.setVisible(False)
        self.chip.setVisible(False)
        lay.addWidget(self.chip_row)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setMaximumHeight(150)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.tree_menu)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self.activate(it.data(0, Qt.ItemDataRole.UserRole)))
        lay.addWidget(self.tree)
        row = QHBoxLayout()
        b = QPushButton("Add Configuration")
        b.clicked.connect(self.add_config)
        row.addWidget(b)
        if noun == "assembly":
            b = QPushButton("Add Rows for Parts")
            b.setToolTip("Add a row for each configuration of the parts in this assembly, with the same name, that sets the part's column to it.  Rows and cells that are there stay as they are.")
            b.clicked.connect(self.follow_parts)
            row.addWidget(b)
        self.col_btn = QPushButton("Add Column")
        self.col_btn.setToolTip("Put a global, a dimension or a suppress switch in the table")
        self.col_menu = QMenu(self.col_btn)
        self.col_menu.aboutToShow.connect(self.fill_col_menu)
        self.col_btn.setMenu(self.col_menu)
        row.addWidget(self.col_btn)
        b = QPushButton("Remove Column")
        b.clicked.connect(self.remove_column)
        row.addWidget(b)
        lay.addLayout(row)
        frow = QHBoxLayout()                 # which kind of column Add Column offers
        frow.addWidget(QLabel("Add Column shows:"))
        self.col_group = QComboBox()
        self.col_group.addItems(["All"] + list(self.GROUPS[noun].values()))
        self.col_group.setToolTip("Filter the Add Column list: only this kind of item is offered")
        self.col_sub = QComboBox()
        self.col_sub.setToolTip("Only the items of one sketch or feature")
        self.col_sub.addItem("All")
        self.col_sub.setVisible(False)
        self.col_group.currentTextChanged.connect(lambda _t: self.fill_sub())
        frow.addWidget(self.col_group, 1)
        frow.addWidget(self.col_sub, 1)
        lay.addLayout(frow)
        self.table = QTableWidget(0, 1)
        self.table.itemChanged.connect(self.cell_changed)
        if noun == "part":
            import suggest
            self.table.setItemDelegate(suggest.SuggestDelegate(lambda: suggest.names_of(self.owner.doc), self.table, exclude=(0,)))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectItems)
        lay.addWidget(self.table, 1)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)

    @property
    def m(self):
        return self.owner.cfg_model()

    # ----- the pieces the owner supplies ---------------------------------------------------
    def title(self):
        return f"{self.owner.title().rsplit('.', 1)[0]} Configuration(s)"

    def refresh(self):
        m = self.m
        self.busy = True
        m.cfg_capture()
        c = m.cfg
        drift = getattr(m, "driven_drift", None) or []
        if drift and c.get("src"):
            self.owner.say(f"{', '.join(drift)} {'was' if len(drift) == 1 else 'were'} changed here, though the sheet table '{c['src'].get('section') or 'sheet'}' drives "
                           f"{'it' if len(drift) == 1 else 'them'}: the sheet sets {'it' if len(drift) == 1 else 'them'} back at its next refresh.")
        self.tree.clear()
        root = QTreeWidgetItem(self.tree, [self.title()])
        root.setExpanded(True)
        gone = asm_cfg_follow.gone_rows(c) if self.noun == "assembly" else {}
        src, dkeys, dnames = self.driven(c)
        self.show_chip(src, dkeys, m)
        for n in c["names"]:
            act = n == c["active"]
            it = QTreeWidgetItem(root, [("✔  " if act else "      ") + f"{n} [{self.owner.title().rsplit('.', 1)[0]}]" + ("  (no longer in the part)" if n in gone else "")])
            it.setData(0, Qt.ItemDataRole.UserRole, n)
            if n in dnames:
                it.setIcon(0, lock_icon())
                it.setToolTip(0, self.lock_tip(src, f"The configuration {n} comes from the sheet table", names=True))
            if act:
                f = it.font(0)
                f.setBold(True)
                it.setFont(0, f)
        cols = c["cols"]
        t = self.table
        t.clear()
        t.setRowCount(len(c["names"]))
        t.setColumnCount(1 + len(cols))
        t.setHorizontalHeaderLabels(["Configuration"] + [m.cfg_label(k) for k in cols])
        for j, k in enumerate(cols):
            if k in dkeys:
                hi = QTableWidgetItem(m.cfg_label(k))
                hi.setIcon(lock_icon())
                hi.setToolTip(self.lock_tip(src, f"{m.cfg_label(k)} is driven by the sheet table"))
                t.setHorizontalHeaderItem(1 + j, hi)
        for r, n in enumerate(c["names"]):
            it = QTableWidgetItem(n)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            if n in dnames:
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)           # (it can still be ticked: which configuration is active is the part's own choice)
                it.setIcon(lock_icon())
                it.setToolTip(self.lock_tip(src, f"The configuration {n} comes from the sheet table", names=True))
            it.setCheckState(Qt.CheckState.Checked if n == c["active"] else Qt.CheckState.Unchecked)
            if n == c["active"]:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
                it.setBackground(QBrush(QColor("#e1ecfb")))
            if n in gone:
                f = it.font()
                f.setItalic(True)
                it.setFont(f)
                it.setToolTip("This configuration is no longer in the part it followed.  The row stays until you delete it.")
            t.setItem(r, 0, it)
            for j, k in enumerate(cols):
                self.fill_cell(r, 1 + j, n, k, c["cells"].get(n, {}).get(k))
                if k in dkeys:
                    self.lock_cell(r, 1 + j, self.lock_tip(src, f"{m.cfg_label(k)} is driven by the sheet table"))
        self.hint.setText("Tick a box to activate a configuration (one is always active); double-click a name to rename it. Edit the cells to change a configuration; "
                          f"the table is the only place its values are stored.  Add Column puts {self.noun} items in the table.")
        self.busy = False

    # ----- a table that a sheet drives (cfg_link.py): what is the sheet's is shown, and cannot be edited here
    @staticmethod
    def driven(c):
        """(source, {driven column keys}, {driven configuration names}); (None, set(), set()) when nothing drives the table."""
        src = c.get("src") if isinstance(c, dict) else None
        if not src:
            return None, set(), set()
        import cfg_ids
        ids = set(src.get("ids") or ())
        names = {n for n in c["names"] if cfg_ids.id_of(c, n) in ids}
        return src, set(src.get("keys") or ()), names

    @staticmethod
    def source_text(src):
        block, section = src.get("block"), src.get("section") or "the sheet"
        return f"{block} > {section}" if block else section

    def lock_tip(self, src, what, names=False):
        if src.get("master"):                                                  # a table a Master drives (wb_master.py): the names are the Master's, the values the tab's
            tab = src.get("section") or "sheet"
            if names:
                return f"Names come from the Master '{src.get('block') or 'Master'}'. Values are typed in the tab '{tab}'.\nChange a name in the Master, a value in the tab."
            return f"Values come from the tab '{tab}' of the Master '{src.get('block') or 'Master'}': change them there."
        return f"{what} '{src.get('section') or 'sheet'}': change it there"

    def show_chip(self, src, dkeys, m):
        if not src:
            self.chip_row.setVisible(False)
            self.chip.setVisible(False)
            return
        labels = [m.cfg_label(k) for k in src.get("keys") or () if k in m.cfg["cols"]]
        self.chip.setText(f"Driven by {self.source_text(src)}")
        self.chip_more.setText(f"{', '.join(labels)}: change them in the sheet" if labels else "")
        self.chip_row.setVisible(True)
        self.chip.setVisible(True)

    def lock_cell(self, r, col, tip):
        t = self.table
        it = t.item(r, col)
        if it is not None:
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if it.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)      # (a yes / no that the sheet drives: shown, not clickable)
            it.setForeground(QBrush(LOCK_TEXT))
            it.setBackground(QBrush(LOCK_FILL))
            it.setToolTip(tip)
        w = t.cellWidget(r, col)
        if w is not None:
            w.setEnabled(False)
            w.setToolTip(tip)

    def fill_cell(self, r, col, name, key, val):
        t = self.table
        if self.is_flag(key):
            it = QTableWidgetItem("")
            it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if val else Qt.CheckState.Unchecked)
            t.setItem(r, col, it)
        elif self.choices(key) is not None:
            cb = QComboBox()
            opts = self.choices(key)
            cb.addItems(opts)
            cb.setCurrentText(str(val) if val in opts else (opts[0] if opts else ""))
            cb.currentTextChanged.connect(lambda txt, n=name, k=key: self.set_value(n, k, txt))
            t.setCellWidget(r, col, cb)
        else:
            t.setItem(r, col, QTableWidgetItem(self.cell_text(key, val)))

    def is_length(self, key):
        """Does this column hold a length (mm in the file, shown in the program's unit)?  A count, an angle or a flag does not."""
        kind, _, rest = key.partition(":")
        m = self.m
        try:
            if kind == "g":
                return getattr(m, "param_kinds", {}).get(rest, "length") == "length"
            if kind == "d":
                fid, _, cid = rest.partition(":")
                f = m.feature(fid)
                if f is None or f["kind"] != "sketch":
                    return False
                c = m.sketch_model_raw(f).con_by_id(int(cid) if cid.isdigit() else cid)
                return bool(c) and c["type"] != "dim_ang"
            if kind == "f":
                return m.cfg_kind(key) == "length"
            if kind == "v":
                mt = next((x for x in m.mates if x["id"] == rest), None)
                return mt is not None and mt["type"] == "distance"
            if kind == "n":
                return rest.rpartition(":")[2] in ("s1", "s2")
        except Exception:
            return False
        return False

    def cell_text(self, key, val):
        if val is None:
            return ""
        if self.is_length(key):
            if isinstance(val, str):
                return unitctl.expr_to_display(val)
            return f"{unitctl.to_disp(float(val)):.6g}"
        return f"{val:.6g}" if isinstance(val, float) else str(val)

    def is_flag(self, key):
        return key.startswith(("s:", "x:", "m:"))

    def choices(self, key):
        return self.owner.cfg_choices(key)

    def cell_changed(self, it):
        if self.busy:
            return
        m = self.m
        r, col = it.row(), it.column()
        name = m.cfg["names"][r]
        if col == 0:
            if it.text() == name:          # only the check box changed
                if it.checkState() == Qt.CheckState.Checked and name != m.cfg["active"]:
                    self.activate(name)
                else:                      # unchecking the active one (or a stray change): put the checks back
                    QTimer.singleShot(0, self.refresh)
                return
            try:
                self.owner.snapshot()
                m.cfg_rename(name, it.text())
            except Exception as ex:
                self.owner.say(str(ex))
            self.owner.config_changed()
            return
        key = m.cfg["cols"][col - 1]
        if self.is_flag(key):
            self.set_value(name, key, it.checkState() == Qt.CheckState.Checked)
        else:
            txt = it.text().strip()
            length = self.is_length(key)
            try:
                val = float(txt) if self.numeric(key) else txt
                if length:
                    val = unitctl.from_disp(val) if isinstance(val, float) else unitctl.expr_from_display(val)
            except ValueError:
                val = unitctl.expr_from_display(txt) if length else txt
            self.set_value(name, key, val)

    def numeric(self, key):
        return key.startswith(("v:", "n:", "d:"))

    def set_value(self, name, key, val):
        if self.busy:
            return
        self.owner.snapshot()
        try:
            self.m.cfg_set_cell(name, key, val)
        except Exception as ex:                      # a column or configuration that a sheet drives
            self.owner.undo_pop()
            self.owner.say(str(ex))
            QTimer.singleShot(0, self.refresh)
            return
        self.owner.config_changed()

    # ----- commands -----------------------------------------------------------------------
    def activate(self, name):
        if not name or name == self.m.cfg["active"]:
            return
        self.owner.snapshot()
        try:
            self.m.cfg_apply(name)
        except Exception as ex:
            self.owner.say(str(ex))
            return
        self.owner.config_changed()
        self.owner.say(f"Configuration {name} is active.")

    def follow_parts(self):
        if self.m.cfg.get("src"):                              # (a sheet drives the table: the window says so)
            self.owner.follow_configs()
            return
        if self.owner.follow_configs() is None:
            self.owner.say("The table already has a row for every configuration of its parts.")

    def add_config(self, copy_of=None):
        name, ok = QInputDialog.getText(self, "Add Configuration", "Name:", text=f"Config{len(self.m.cfg['names']) + 1}")
        if not ok:
            return
        try:
            self.owner.snapshot()
            self.m.cfg_add(name, copy_of if isinstance(copy_of, str) else None)
        except Exception as ex:
            self.owner.undo_pop()
            QMessageBox.warning(self, "Add Configuration", str(ex))
            return
        self.owner.config_changed()

    def tree_menu(self, pos):
        it = self.tree.itemAt(pos)
        name = it.data(0, Qt.ItemDataRole.UserRole) if it is not None else None
        menu = QMenu(self)
        if name:
            menu.addAction("Activate").triggered.connect(lambda: self.activate(name))
            menu.addAction("Copy").triggered.connect(lambda: self.add_config(name))
            menu.addAction("Rename").triggered.connect(lambda: self.rename(name))
            menu.addAction("Delete").triggered.connect(lambda: self.delete(name))
        else:
            menu.addAction("Add Configuration").triggered.connect(self.add_config)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def rename(self, name):
        new, ok = QInputDialog.getText(self, "Rename", "New name:", text=name)
        if ok:
            try:
                self.owner.snapshot()
                self.m.cfg_rename(name, new)
            except Exception as ex:
                self.owner.undo_pop()
                QMessageBox.warning(self, "Rename", str(ex))
                return
            self.owner.config_changed()

    def delete(self, name):
        try:
            self.owner.snapshot()
            self.m.cfg_delete(name)
        except Exception as ex:
            self.owner.undo_pop()
            QMessageBox.warning(self, "Delete", str(ex))
            return
        self.owner.config_changed()

    # the kinds of column, by the first letter of the column's key
    GROUPS = {"part": {"g": "Globals", "d": "Sketch dimensions", "f": "Feature values", "s": "Suppress switches"},
              "assembly": {"c": "Components", "x": "Suppress switches", "m": "Suppress switches", "v": "Mate values", "n": "Patterns"}}

    def candidates(self):
        """[(key, label, group, sub)] of the columns not in the table yet: group = the kind, sub = its sketch / feature (or '')."""
        cols = set(self.m.cfg["cols"])
        names = self.GROUPS.get(self.noun, self.GROUPS["part"])
        out = []
        for key, label, _v in self.owner.cfg_candidates():
            if key in cols:
                continue
            g = names.get(key.split(":", 1)[0], "Other")
            sub = label.rsplit("@", 1)[1] if g in ("Sketch dimensions", "Feature values") and "@" in label else ""
            out.append((key, label, g, sub))
        return out

    def fill_sub(self):
        """The second drop-down: the sketches (or features) that have something to offer in the chosen kind."""
        g = self.col_group.currentText()
        keep = self.col_sub.currentText()
        subs = []
        if g in ("Sketch dimensions", "Feature values"):
            for _k, _l, gg, sub in self.candidates():
                if gg == g and sub and sub not in subs:
                    subs.append(sub)
        self.col_sub.blockSignals(True)
        self.col_sub.clear()
        self.col_sub.addItem("All")
        self.col_sub.addItems(subs)
        if keep in subs:
            self.col_sub.setCurrentText(keep)
        self.col_sub.blockSignals(False)
        self.col_sub.setVisible(bool(subs))

    def fill_col_menu(self):
        menu = self.col_menu
        menu.clear()
        self.fill_sub()
        g, sub = self.col_group.currentText(), self.col_sub.currentText()
        shown = [c for c in self.candidates() if (g == "All" or c[2] == g) and (sub == "All" or self.col_sub.isHidden() or c[3] == sub)]
        last = None
        for key, label, grp, sb in shown:
            if g == "All" and grp != last:
                menu.addSection(grp)
                last = grp
            text = f"{sb} · {label.rsplit('@', 1)[0]}" if sb and sub == "All" else label.rsplit("@", 1)[0] if sb else label
            menu.addAction(text).triggered.connect(lambda _c=False, k=key: self.add_column(k))
        if not shown:
            menu.addAction("(nothing of this kind is left to add)" if (g != "All" or sub != "All") else "(everything is already in the table)").setEnabled(False)

    def add_column(self, key):
        try:
            self.owner.snapshot()
            self.m.cfg_add_col(key)
        except Exception as ex:
            self.owner.undo_pop()
            QMessageBox.warning(self, "Add Column", str(ex))
            return
        self.owner.config_changed()

    def remove_column(self):
        col = self.table.currentColumn()
        cols = self.m.cfg["cols"]
        if col < 1 or col > len(cols):
            self.owner.say("Click a cell in the column to remove first.")
            return
        self.owner.snapshot()
        try:
            self.m.cfg_del_col(cols[col - 1])
        except Exception as ex:
            self.owner.undo_pop()
            self.owner.say(str(ex))
            return
        self.owner.config_changed()


# ---------------------------------------------------------------------------------------------- display
class DisplayPanel(QWidget):
    """Colour, metallic, roughness, transparency and visibility.  `owner.display_items()` gives [(label, store dict, visible key, default colour,
    material look)]: the store holds "color" (None = the program's colour), "metallic" and "roughness" (None = what the material gives; Visualize
    uses them), "opacity" and, for assembly components, "hidden".  The material look (a dict from material_look.look_of; may be left out) is what
    Metallic and Roughness show while they are not set."""
    COLS = ["", "Color", "Metallic", "Roughness", "Transparency", "Shown"]
    C_COLOR, C_MET, C_ROUGH, C_TRANS, C_SHOWN = 1, 2, 3, 4, 5

    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(6, 6, 6, 6)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.lay.addWidget(self.table, 1)
        self.lay.addWidget(QLabel("Color: click the swatch (right-click: the whole row back to the default).\n"
                                  "Metallic and Roughness, 0 to 1, are how Visualize draws it: metallic 0 is paint or plastic, 1 is bare metal; "
                                  "roughness 0 is a mirror, 1 is matt. A grey number is not set here (the material's or the part's value); type one to set it "
                                  "(right-click: back).\n"
                                  "Transparency: 0 = solid, 100 = nearly invisible."))
        self.lay.itemAt(1).widget().setWordWrap(True)

    def refresh(self):
        items = self.owner.display_items()
        t = self.table
        t.clearContents()
        t.setRowCount(len(items))
        for r, item in enumerate(items):
            label, store, visible_key, default_color = item[:4]
            look = item[4] if len(item) > 4 and item[4] else material_look.look_of("")
            it = QTableWidgetItem(label)
            it.setFlags(Qt.ItemFlag.ItemIsEnabled)
            t.setItem(r, 0, it)
            b = QPushButton("")
            col = store.get("color") or default_color
            b.setStyleSheet(f"background:{color_css(col)}; border:1px solid #6b778c; min-height:18px;")
            b.setToolTip("Choose a color (right-click: the whole row back to the default)")
            b.clicked.connect(lambda _c=False, s=store, d=default_color: self.pick(s, d))
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda _p, s=store: self.reset(s))
            t.setCellWidget(r, self.C_COLOR, b)
            for c, key, tip in ((self.C_MET, "metallic", "0 = paint or plastic, 1 = bare metal."), (self.C_ROUGH, "roughness", "0 = a mirror, 1 = completely matt.")):
                t.setCellWidget(r, c, self.number_box(store, key, look[key], tip))
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(0, 95)
            sl.setValue(int(round((1.0 - float(store.get("opacity", 1.0))) * 100)))
            sl.valueChanged.connect(lambda v, s=store: self.set_opacity(s, v))
            sl.sliderReleased.connect(self.owner.display_changed)
            t.setCellWidget(r, self.C_TRANS, sl)
            if visible_key:
                cb = QCheckBox()
                cb.setChecked(not store.get(visible_key))
                cb.toggled.connect(lambda on, s=store, k=visible_key: self.set_shown(s, k, on))
                t.setCellWidget(r, self.C_SHOWN, cb)
        t.resizeColumnsToContents()
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        t.setColumnWidth(self.C_MET, 78)
        t.setColumnWidth(self.C_ROUGH, 78)
        t.setColumnWidth(self.C_TRANS, 120)

    def number_box(self, store, key, from_material, tip):
        """A typed number 0 to 1 (not a slider).  Grey while it is not set (it shows the material's value); right-click sets it back."""
        sp = QDoubleSpinBox()
        sp.setRange(0.0, 1.0)
        sp.setDecimals(2)
        sp.setSingleStep(0.05)
        sp.setKeyboardTracking(False)
        sp.setMinimumWidth(64)
        v = material_look.number(store.get(key))
        sp.blockSignals(True)
        sp.setValue(from_material if v is None else v)
        sp.blockSignals(False)
        self.style_box(sp, v is None)
        sp.setToolTip(tip + ("  Now: not set here (the part's or the material's value)." if v is None else "  Set here (right-click: back to the part / material)."))
        sp.valueChanged.connect(lambda x, s=store, k=key, w=sp: self.set_number(s, k, x, w))
        sp.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        sp.customContextMenuRequested.connect(lambda _p, s=store, k=key: self.unset_number(s, k))
        return sp

    @staticmethod
    def style_box(sp, from_material):
        sp.setStyleSheet("color:#8a93a6;" if from_material else "color:#1f2a3c; font-weight:600;")

    def set_number(self, store, key, v, box):
        self.owner.snapshot()
        store[key] = material_look.number(v)
        self.style_box(box, False)
        box.setToolTip(box.toolTip().split("  Now:")[0].split("  Set here")[0] + "  Set here (right-click: back to the part / material).")
        self.owner.display_live()                              # the 3D view does not show metallic or roughness: nothing to redraw

    def unset_number(self, store, key):
        if material_look.number(store.get(key)) is None:
            return
        self.owner.snapshot()
        store[key] = None
        self.owner.display_changed()

    def pick(self, store, default):
        cur = store.get("color") or default
        c = QColorDialog.getColor(QColor(*[int(round(255 * x)) for x in cur]), self, "Color")
        if c.isValid():
            self.owner.snapshot()
            store["color"] = [c.redF(), c.greenF(), c.blueF()]
            self.owner.display_changed()

    def reset(self, store):
        self.owner.snapshot()
        store["color"] = None
        store["opacity"] = 1.0
        store["metallic"] = None
        store["roughness"] = None
        self.owner.display_changed()

    def set_opacity(self, store, v):
        store["opacity"] = 1.0 - v / 100.0
        self.owner.display_live()

    def set_shown(self, store, key, on):
        self.owner.snapshot()
        store[key] = not on
        self.owner.display_changed()


def unused(*_a):
    return QFont
