"""dr_panels.py - the panels of the Drawings window.

    NewDrawingDialog(sheet)       the first thing a new drawing asks: the sheet (standard sizes only, landscape or portrait, a preview) and the kind of projection
    DimTextDialog(dim, ...)       a dimension double-clicked: the text it says (typed over the measurement; Reset to measured brings the measurement back) and its own decimals
    ModelViewPanel(tab)           Model View: the models, the nine orientations, the display style, the scale; picking an orientation lets the view follow the pointer to the sheet.
                                  The style buttons and the scale field work on ONE view: the one that follows the pointer or is selected (undo takes it back); with none, they set
                                  what the next view starts with
    ProjectedPanel(tab)           Projected View: the view to project from, the display style and the scale (the parent's unless set); the pointer picks the side.  The same: the view
                                  just put down is the one they change
    ToolPanel(tab)                Dimension (the person picks the type: Horizontal, Vertical, Aligned, Diameter, Radius, Angle) / Center Mark / Centerline / Note / Balloon / Linear Note Pattern / Line / Rectangle / Circle / Arc: what to click, the options of the tool
                                  (a note's text, size and leader; the number of the next balloon; the direction, spacing and number of a note pattern), and ✔ OK to leave the tool
    ColorButton                   a colour for the text or the background of table cells: a small palette, none, and More colours...
    OutlinePanel(tab)             the tree of the drawing (sheet, models, views and what is drawn on each, the notes, what is drawn on the sheet) with the Details of the selected item below it
                                  The Details of a length, diameter or radius have the Nearest section (NearestBox, FractionRow): the fraction of an inch below and above it, Copy, and
                                  Replace (the dimension then says the fraction with a ~ in front: an estimate; on the Exact row the fraction it is on, with no ~) / Restore (it says what it
                                  measures again).  The Sheet details have Decimals and "Show units on dimensions"

A panel never changes the document itself: it asks the tab (dr_tab.DrawingTab), which keeps the undo and the dirty mark.
"""
import weakref

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QLineEdit, QListWidget, QListWidgetItem, QMenu, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QSplitter, QStackedWidget, QToolButton, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget)

import dr_annot as A
import dr_fraction as F
import dr_icons as I
import dr_items as IT
import dr_model as M
import dr_proj as P
import dr_sheet as S
import ui_kit

STYLE_BUTTONS = [("wireframe", "Wireframe"), ("hlv", "Hidden Lines\nVisible"), ("hlr", "Hidden Lines\nRemoved"), ("shaded_edges", "Shaded With\nEdges"), ("shaded", "Shaded")]
DIM_ICON = {"h": "dr_dim_h", "v": "dr_dim_v", "a": "dr_dim_len", "dia": "dr_dim_dia", "rad": "dr_dim_rad", "ang": "dr_dim_ang"}
TEXT_COLORS = [("Black", "#000000"), ("Dark grey", "#555555"), ("Red", "#c0392b"), ("Orange", "#d35400"), ("Green", "#1e8449"), ("Blue", "#1f5fbf"), ("Purple", "#7d3c98")]
FILL_COLORS = [("Light yellow", "#fff2a8"), ("Light green", "#d5f5d0"), ("Light blue", "#d6e6ff"), ("Light red", "#ffd6d6"), ("Light orange", "#ffe0b8"), ("Light grey", "#e6e6e6")]
BIG_QSS = "QToolButton{font-size:11px; padding:2px;} QToolButton:checked{background:#cfe3fb; border:1px solid #6aa0e0;} QToolButton:disabled{color:#a0a0a0;}"


def section(text):
    lb = QLabel(text)
    lb.setStyleSheet("font-weight:600; color:#4a5872; padding:8px 0 2px 0;")
    return lb


def program_length_unit():
    """The length unit of the program (File > Units): mm, in, m, cm or ft; mm when there is no units module."""
    try:
        import unitctl
        return unitctl.length_unit()
    except Exception:                                              # noqa: BLE001
        return "mm"


def icon_button(icon_key, text, tip, px=32, checkable=True):
    b = QToolButton()
    b.setIcon(I.icon(icon_key, px))
    b.setIconSize(QSize(px, px))
    b.setText(text)
    b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
    b.setToolTip(tip or text.replace("\n", " "))
    b.setCheckable(checkable)
    b.setAutoRaise(True)
    b.setStyleSheet(BIG_QSS)
    b.setMinimumWidth(64)
    return b


def ok_cancel(on_ok, on_cancel):
    row = QHBoxLayout()
    ok = QPushButton("✔ OK")
    ok.setToolTip("Finish")
    ok.clicked.connect(lambda _c=False: on_ok())
    cancel = QPushButton("✖ Cancel")
    cancel.clicked.connect(lambda _c=False: on_cancel())
    row.addWidget(ok)
    row.addWidget(cancel)
    row.addStretch(1)
    return row


def scale_combo(current=None):
    cb = QComboBox()
    cb.setEditable(True)
    for t, _v in M.SCALES:
        cb.addItem(t)
    cb.lineEdit().setPlaceholderText("1:2, 2:1, 0.5 ...")
    ui_kit.tame_combo(cb, 8)
    cb.setCurrentIndex(-1)                                   # nothing picked: a new view takes the scale the drawing starts its views at
    if current:
        cb.setCurrentText(current)
    return cb


# ---------------------------------------------------------------------------------------------------------------------------- the sheet dialog
class PaperPreview(QWidget):
    """The sheet as it lies on the table, to scale, on a grey ground, with its size written under it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.size_key, self.landscape = S.DEFAULT, True
        self.setMinimumSize(260, 220)

    def set_sheet(self, size_key, landscape):
        self.size_key, self.landscape = size_key, landscape
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor("#a9b1bf"))
        w, h = S.dims(self.size_key, self.landscape)
        room = QRectF(self.rect()).adjusted(24, 20, -24, -44)
        k = min(room.width() / w, room.height() / h)
        r = QRectF(room.center().x() - w * k / 2, room.center().y() - h * k / 2, w * k, h * k)
        p.fillRect(r.translated(3, 4), QColor(0, 0, 0, 55))
        p.fillRect(r, QColor("#ffffff"))
        p.setPen(QPen(QColor("#7d8799"), 1))
        p.drawRect(r)
        f = QFont(self.font())
        f.setPointSizeF(10)
        p.setFont(f)
        p.setPen(QColor("#10204d"))
        label = S.size(self.size_key)[1]
        inch = self.size_key.startswith("ansi")
        text = (f"{S.inch_text(w, h)}   ({w:.1f} x {h:.1f} mm)" if inch else f"{w:g} x {h:g} mm   ({S.inch_text(w, h)})")
        p.drawText(QRectF(0, self.height() - 40, self.width(), 18), Qt.AlignmentFlag.AlignCenter, text)
        p.setPen(QColor("#33415c"))
        p.drawText(QRectF(0, self.height() - 22, self.width(), 18), Qt.AlignmentFlag.AlignCenter, label.split("  ")[0] + (", landscape" if self.landscape else ", portrait"))
        p.end()


class NewDrawingDialog(QDialog):
    """Sheet setup: standard sizes only (ANSI A to E, ISO A4 to A0), landscape or portrait, and the projection (third angle by default)."""

    def __init__(self, sheet=None, parent=None, title="New drawing", ok_text="Create"):
        super().__init__(parent)
        self.setWindowTitle(title)
        sheet = sheet or {"size": S.DEFAULT, "landscape": True, "first_angle": False}
        lay = QVBoxLayout(self)
        lay.addWidget(ui_kit.note("Pick the sheet.  Only the standard sizes are offered."))
        body = QHBoxLayout()
        left = QVBoxLayout()
        self.sizes = QListWidget()
        self.sizes.setIconSize(QSize(20, 20))
        for key, label, _w, _h in S.SIZES:
            it = QListWidgetItem(I.icon("dr_sheet", 20), label)
            it.setData(Qt.ItemDataRole.UserRole, key)
            self.sizes.addItem(it)
        self.sizes.setMinimumWidth(230)
        left.addWidget(self.sizes, 1)
        row = QHBoxLayout()
        self.land = icon_button("dr_landscape", "Landscape", "The long side runs left to right", 24)
        self.port = icon_button("dr_portrait", "Portrait", "The long side runs up and down", 24)
        grp = QButtonGroup(self)
        grp.setExclusive(True)
        grp.addButton(self.land)
        grp.addButton(self.port)
        row.addWidget(self.land)
        row.addWidget(self.port)
        row.addStretch(1)
        left.addLayout(row)
        form = QFormLayout()
        self.proj = QComboBox()
        self.proj.addItem("Third angle (US: ANSI)", False)
        self.proj.addItem("First angle (ISO)", True)
        form.addRow("Projection", self.proj)
        left.addLayout(form)
        body.addLayout(left, 0)
        self.preview = PaperPreview()
        body.addWidget(self.preview, 1)
        lay.addLayout(body, 1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.ok = ui_kit.primary(QPushButton(ok_text))
        self.ok.clicked.connect(self.accept)
        self.ok.setDefault(True)
        btns.addWidget(cancel)
        btns.addWidget(self.ok)
        lay.addLayout(btns)
        keys = [s[0] for s in S.SIZES]
        self.sizes.setCurrentRow(keys.index(sheet["size"]) if sheet["size"] in keys else 0)
        (self.land if sheet.get("landscape", True) else self.port).setChecked(True)
        self.proj.setCurrentIndex(1 if sheet.get("first_angle") else 0)
        self.sizes.currentRowChanged.connect(lambda _r: self.sync())
        self.land.toggled.connect(lambda _c: self.sync())
        self.sizes.itemDoubleClicked.connect(lambda _i: self.accept())
        self.resize(640, 420)
        self.sync()

    def sync(self):
        self.preview.set_sheet(self.size_key(), self.land.isChecked())

    def size_key(self):
        it = self.sizes.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it is not None else S.DEFAULT

    def result_sheet(self):
        return {"size": self.size_key(), "landscape": self.land.isChecked(), "first_angle": bool(self.proj.currentData())}


def fixed_sample(k):
    return A.fixed(12.3456, k)


def dec_combo(first_text):
    """A box of decimals: the first line is what has none of its own (the document's setting; Auto for the document), then 0 .. A.DEC_MAX."""
    c = QComboBox()
    c.addItem(first_text, None)
    for k in range(A.DEC_MAX + 1):
        c.addItem(f"{k}   ({fixed_sample(k)})", k)
    return c


def dec_label(n):
    return "Auto" if n is None else str(n)


class DimTextDialog(QDialog):
    """A dimension double-clicked: what it says, and how many decimals it measures with.  The text starts as what it says; typing over it overrides the measurement (the text is shown
    as typed); Reset to measured brings the measurement back.  The decimals are the dimension's own, over the document's setting; a measurement follows them as they are picked."""

    def __init__(self, dim, measure, doc_dec, current, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Dimension text")
        self.measure = measure                                     # measure(dec or None) -> what the dimension measures, as text
        self.measured = self.measure(dim.get("dec"))
        lay = QVBoxLayout(self)
        lay.addWidget(ui_kit.note("The text is what the dimension says on the sheet.  Type over it to change it; the model keeps its own value."))
        form = QFormLayout()
        self.edit = QLineEdit(current)
        self.edit.selectAll()
        form.addRow("Says", self.edit)
        self.dec = dec_combo(f"Document setting ({dec_label(doc_dec)})")
        self.dec.setCurrentIndex(max(0, self.dec.findData(dim.get("dec"))))
        form.addRow("Decimals", self.dec)
        lay.addLayout(form)
        row = QHBoxLayout()
        self.meas = QLabel("")
        self.reset = QPushButton("Reset to measured")
        self.reset.clicked.connect(lambda _c=False: self.edit.setText(self.measured))
        row.addWidget(self.meas, 1)
        row.addWidget(self.reset)
        lay.addLayout(row)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.ok = ui_kit.primary(QPushButton("OK"))
        self.ok.clicked.connect(self.accept)
        self.ok.setDefault(True)
        btns.addWidget(cancel)
        btns.addWidget(self.ok)
        lay.addLayout(btns)
        self.dec.activated.connect(lambda _i: self.decimals_picked())
        self.edit.textChanged.connect(lambda _t: self.sync())
        self.sync()

    def decimals_picked(self):
        """A measurement that was not typed over follows the decimals; text that was typed stays."""
        was_measured = self.edit.text().strip() == self.measured
        self.measured = self.measure(self.dec.currentData())
        if was_measured:
            self.edit.setText(self.measured)
        self.sync()

    def sync(self):
        over = self.edit.text().strip() not in ("", self.measured)
        self.meas.setText(f"Measured  {self.measured}" if over else "It says what it measures.")
        self.reset.setEnabled(over)

    def result_values(self):
        """(the text typed over the measurement or None, the decimals of the dimension or None)."""
        t = self.edit.text().strip()
        return (None if t in ("", self.measured) else t), self.dec.currentData()


# ---------------------------------------------------------------------------------------------------------------------------- Model View
class ModelViewPanel(QWidget):
    """The Model View PropertyManager: pick a model, an orientation, a style and a scale; the view then follows the pointer until it is clicked onto the sheet."""
    TITLE = "Model View"

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.busy = False
        self.start_style, self.start_scale = "hlv", ""            # what the next view starts with while no view is the one these controls work on
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addLayout(ok_cancel(lambda: tab.finish_command(True), lambda: tab.finish_command(False)))
        t = QLabel(self.TITLE)
        t.setStyleSheet("font-weight:bold; font-size:13px; padding:4px 0;")
        lay.addWidget(t)
        lay.addWidget(section("Part / Assembly to Insert"))
        self.models = QListWidget()
        self.models.setMaximumHeight(96)
        self.models.setIconSize(QSize(18, 18))
        self.models.currentRowChanged.connect(lambda _r: (self.sync_hint(), self.refresh_cfg()))
        lay.addWidget(self.models)
        self.cfg_title = section("Configuration")
        self.cfg_box = QComboBox()
        self.cfg_box.setToolTip("Which configuration of this part or assembly the views of it show.  Kept by the configuration's id, so a rename in the part is followed.")
        self.cfg_box.activated.connect(lambda i: tab.pick_model_config(self.current_model(), self.cfg_box.itemText(i)))
        lay.addWidget(self.cfg_title)
        lay.addWidget(self.cfg_box)
        self.add_btn = QPushButton("Add from file...")
        self.add_btn.setToolTip("Bring a part (.gpd) or an assembly (.gpa) into the drawing")
        self.add_btn.clicked.connect(lambda _c=False: tab.add_model_file())
        lay.addWidget(self.add_btn)
        lay.addWidget(section("Orientation"))
        grid = QGridLayout()
        grid.setSpacing(2)
        self.orient = QButtonGroup(self)
        self.orient.setExclusive(False)
        self.obtn = {}
        for i, name in enumerate(P.ORIENTATIONS):
            b = icon_button(I.ORIENT_ICON[name], name, f"{name} view: click here, then click on the sheet to put it down")
            b.clicked.connect(lambda _c=False, n=name: self.pick_orientation(n))
            grid.addWidget(b, i // 3, i % 3)
            self.obtn[name] = b
        lay.addLayout(grid)
        lay.addWidget(section("Display Style"))
        row = QHBoxLayout()
        row.setSpacing(2)
        self.style = QButtonGroup(self)
        self.sbtn = {}
        for key, label in STYLE_BUTTONS:
            b = icon_button(I.STYLE_ICON[key], label, label.replace("\n", " "), 28)
            b.setMinimumWidth(58)
            on = key in M.STYLE_KEYS
            b.setEnabled(on)
            if not on:
                b.setToolTip(label.replace("\n", " ") + " is not built yet")
            else:
                b.clicked.connect(lambda _c=False, k=key: self.style_clicked(k))
            self.style.addButton(b)
            self.sbtn[key] = b
            row.addWidget(b)
        self.style.setExclusive(True)
        self.sbtn["hlv"].setChecked(True)
        lay.addLayout(row)
        lay.addWidget(section("Scale"))
        self.scale = scale_combo()
        self.scale.setToolTip("The scale of this view: type it (1:2, 2:1, 0.5) or pick one.  Every view has a scale of its own.")
        self.scale.activated.connect(lambda _i: self.scale_edited())
        self.scale.lineEdit().editingFinished.connect(self.scale_edited)
        lay.addWidget(self.scale)
        self.target = ui_kit.note("")
        lay.addWidget(self.target)
        self.hint = ui_kit.note("")
        lay.addWidget(self.hint)
        lay.addStretch(1)
        self.refresh()

    def refresh(self):
        """The drawing changed: the list of models follows, and the style and the scale show the view they work on."""
        d = self.tab.d
        cur = self.current_model()
        self.models.blockSignals(True)
        self.models.clear()
        for m in d.models:
            it = QListWidgetItem(I.icon("dr_assembly" if m["kind"] == "assembly" else "dr_part", 18), m["name"])
            it.setData(Qt.ItemDataRole.UserRole, m["id"])
            self.models.addItem(it)
            if m["id"] == cur:
                self.models.setCurrentItem(it)
        if self.models.currentRow() < 0 and self.models.count():
            self.models.setCurrentRow(0)
        self.models.blockSignals(False)
        self.add_btn.setVisible(not self.tab.models_from_wires)
        self.sync_hint()
        self.refresh_cfg()
        self.show_view()

    def refresh_cfg(self):
        """The Configuration box: there when the model picked above has more than one, showing the one its views are drawn in."""
        mid = self.current_model()
        names, shown = [], None
        if mid is not None:
            try:
                names, shown, _gone = self.tab.d.model_configs(mid)
            except M.DrawingError:
                names = []
        self.cfg_box.blockSignals(True)
        self.cfg_box.clear()
        if len(names) > 1:
            self.cfg_box.addItems([n for _i, n in names])
            self.cfg_box.setCurrentText(shown)
        self.cfg_box.blockSignals(False)
        self.cfg_title.setVisible(len(names) > 1)
        self.cfg_box.setVisible(len(names) > 1)

    def target_view(self):
        """The view that the style buttons and the scale field change now (None: the next view)."""
        return self.tab.panel_view("model")

    def show_view(self):
        """The style buttons and the scale field show the view they work on; with none, what the next view starts with."""
        v = self.target_view()
        self.busy = True
        try:
            style = v["style"] if v is not None else self.start_style
            for k, b in self.sbtn.items():
                b.setChecked(k == style)
            self.scale.lineEdit().setPlaceholderText(f"new views: {M.scale_text(self.tab.d.scale)}" if self.tab.d.views else "set by the first view")
            self.scale.setCurrentText(M.scale_text(v["scale"]) if v is not None else self.start_scale)
            self.target.setText(f"These change {v['name']}." if v is not None else "These set the style and the scale of the next view you put down.")
        finally:
            self.busy = False

    def current_model(self):
        it = self.models.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it is not None else None

    def current_style(self):
        for k, b in self.sbtn.items():
            if b.isChecked():
                return k
        return "hlv"

    def style_clicked(self, key):
        if self.busy:
            return
        self.start_style = key
        self.tab.panel_style("model", key)

    def scale_edited(self):
        if self.busy:
            return
        text = self.scale.currentText().strip()
        if self.target_view() is None:
            self.start_scale = text                                  # nothing to change: the next view starts at it (checked when the view is made)
            return
        if not text:
            self.show_view()
            return
        self.tab.panel_scale("model", text)
        self.show_view()                                             # a scale that is not a scale goes back to the view's own

    def sync_hint(self):
        if not self.tab.d.models:
            self.hint.setText("There is no part or assembly in the drawing yet. " + ("Wire one into this block in the Workbench." if self.tab.models_from_wires else "Add one from a file."))
        else:
            self.hint.setText("Pick an orientation, then click on the sheet to put the view down.  Click a view on the sheet to change its style or its scale here.")

    def pick_orientation(self, name):
        for n, b in self.obtn.items():
            b.setChecked(n == name)
        mid = self.current_model()
        if mid is None:
            self.obtn[name].setChecked(False)
            self.tab.status.say("Pick the part or assembly to show first.", "warn")
            return
        text = self.scale.currentText().strip()
        self.tab.start_model_view(mid, name, self.current_style(), text or None)

    def clear_pick(self):
        for b in self.obtn.values():
            b.setChecked(False)


# ---------------------------------------------------------------------------------------------------------------------------- Projected View
class ProjectedPanel(QWidget):
    """The Projected View PropertyManager: the style and the scale of the views put down by it.  They start as the parent's; the buttons and the scale field change the view just put
    down (or the one that is selected), and what is set here is what the next views start with."""
    TITLE = "Projected View"

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.busy = False
        self.start_style, self.start_scale = None, ""               # None: the parent's
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addLayout(ok_cancel(lambda: tab.finish_command(True), lambda: tab.finish_command(False)))
        t = QLabel(self.TITLE)
        t.setStyleSheet("font-weight:bold; font-size:13px; padding:4px 0;")
        lay.addWidget(t)
        lay.addWidget(section("Parent view"))
        self.parent_lbl = QLabel("")
        self.parent_lbl.setWordWrap(True)
        lay.addWidget(self.parent_lbl)
        lay.addWidget(section("Display Style"))
        row = QHBoxLayout()
        row.setSpacing(2)
        self.style = QButtonGroup(self)
        self.sbtn = {}
        for key, label in STYLE_BUTTONS:
            b = icon_button(I.STYLE_ICON[key], label, label.replace("\n", " "), 28)
            b.setMinimumWidth(58)
            b.setEnabled(key in M.STYLE_KEYS)
            if key in M.STYLE_KEYS:
                b.clicked.connect(lambda _c=False, k=key: self.style_clicked(k))
            self.style.addButton(b)
            self.sbtn[key] = b
            row.addWidget(b)
        self.style.setExclusive(True)
        lay.addLayout(row)
        self.same = QPushButton("Same as parent")
        self.same.setCheckable(True)
        self.same.setChecked(True)
        self.same.setToolTip("The style of the parent view (also for the views put down next)")
        self.same.clicked.connect(lambda _c=False: self.same_clicked())
        lay.addWidget(self.same)
        lay.addWidget(section("Scale"))
        self.scale = scale_combo()
        self.scale.setToolTip("The scale of this view: type it (1:2, 2:1, 0.5) or pick one.  Left empty, a new view takes the scale of its parent.")
        self.scale.activated.connect(lambda _i: self.scale_edited())
        self.scale.lineEdit().editingFinished.connect(self.scale_edited)
        lay.addWidget(self.scale)
        self.target = ui_kit.note("")
        lay.addWidget(self.target)
        self.hint = ui_kit.note("")
        lay.addWidget(self.hint)
        lay.addStretch(1)

    def style_choice(self):
        """The style of the next projected view (None: its parent's)."""
        return None if self.same.isChecked() else self.start_style

    def scale_choice(self):
        """The scale of the next projected view as a number (None: its parent's; a text that is not a scale counts as none)."""
        text = self.start_scale.strip()
        if not text:
            return None
        try:
            return M.parse_scale(text)
        except M.DrawingError:
            return None

    def target_view(self):
        return self.tab.panel_view("projected")

    def parent_view(self):
        return next((v for v in self.tab.d.views if v["id"] == self.tab.canvas.proj_parent), None)

    def set_parent(self, view):
        if view is None:
            self.parent_lbl.setText("Click the view on the sheet to project from.")
            self.hint.setText("")
            self.show_view()
            return
        self.parent_lbl.setText(f"{view['name']}  ({view['orient']}, {M.scale_text(view['scale'])})")
        self.hint.setText("Move the pointer to the side of the parent where the new view should go, then click.  Where you click it is put in line with the parent, and from then on it is a view of its own: move, scale, turn or change it as you like.")
        self.show_view(view)

    def show_view(self, parent=None):
        """The buttons and the scale field show the view they change; with none, what the next projected view starts with (its parent's unless set here)."""
        v = self.target_view()
        parent = parent or self.parent_view() or (next((x for x in self.tab.d.views if x["id"] == self.tab.canvas.sel), None) if v is None else None)
        self.busy = True
        try:
            if v is not None:
                style, scale = v["style"], M.scale_text(v["scale"])
            else:
                style = self.start_style if not self.same.isChecked() else (parent["style"] if parent is not None else None)
                scale = self.start_scale
            for k, b in self.sbtn.items():
                b.setChecked(k == style)
            self.scale.lineEdit().setPlaceholderText(f"like the parent: {M.scale_text(parent['scale'])}" if parent is not None else "like the parent")
            self.scale.setCurrentText(scale)
            self.target.setText(f"These change {v['name']}." if v is not None else "These set the style and the scale of the next view you put down.")
        finally:
            self.busy = False

    def style_clicked(self, key):
        if self.busy:
            return
        self.start_style = key
        self.busy = True
        self.same.setChecked(False)
        self.busy = False
        self.tab.panel_style("projected", key)

    def same_clicked(self):
        if self.busy:
            return
        if self.same.isChecked():
            self.tab.panel_style("projected", None)                   # the parent's style
        self.show_view()

    def scale_edited(self):
        if self.busy:
            return
        text = self.scale.currentText().strip()
        v = self.target_view()
        self.start_scale = text
        if v is not None and not text:
            self.show_view()
            return
        self.tab.panel_scale("projected", text)
        if v is not None:
            self.show_view()


# ---------------------------------------------------------------------------------------------------------------------------- the tools of the Annotation and Sketch pages

class FocusTextEdit(QPlainTextEdit):
    """A multi-line text box that says when the person has finished with it (it lost the focus): the text is then applied."""
    finished = pyqtSignal()

    def focusOutEvent(self, ev):
        super().focusOutEvent(ev)
        self.finished.emit()


class ColorButton(QToolButton):
    """The colour of the text or of the background of table cells: the button shows the colour that is in use, and opens a small palette with the choice of none (the automatic text colour, no
    background) and More colours...; picked(colour) gives "#rrggbb" or None."""
    picked = pyqtSignal(object)

    def __init__(self, glyph, swatches, none_label, tip):
        super().__init__()
        self.glyph, self.color = glyph, None
        self.setToolTip(tip)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setAutoRaise(True)
        menu = QMenu(self)
        a = menu.addAction(none_label)
        a.triggered.connect(lambda _c=False: self.picked.emit(None))
        menu.addSeparator()
        for name, hx in swatches:
            act = menu.addAction(self._swatch(hx), name)
            act.triggered.connect(lambda _c=False, h=hx: self.picked.emit(h))
        menu.addSeparator()
        more = menu.addAction("More colours...")
        more.triggered.connect(self._more)
        self.setMenu(menu)
        self.set_color(None)

    @staticmethod
    def _swatch(hx):
        pm = QPixmap(16, 16)
        pm.fill(QColor(hx))
        return QIcon(pm)

    def _more(self):
        c = QColorDialog.getColor(QColor(self.color or "#000000"), self, "Colour")
        if c.isValid():
            self.picked.emit(c.name())

    def set_color(self, hx):
        """Shows the colour in use (None: the automatic one / no background; and when the picked cells differ)."""
        self.color = hx
        pm = QPixmap(22, 22)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        f = QFont(self.font())
        f.setBold(True)
        f.setPixelSize(14)
        p.setFont(f)
        p.setPen(QColor("#2a3447"))
        p.drawText(QRectF(0, 0, 22, 17), Qt.AlignmentFlag.AlignCenter, self.glyph)
        if hx:
            p.fillRect(QRectF(3, 17, 16, 4), QColor(hx))
        else:
            p.setPen(QPen(QColor("#9aa3b2"), 1))
            p.drawRect(QRectF(3, 17, 15, 3))
        p.end()
        self.setIcon(QIcon(pm))


class PatternDirection(QWidget):
    """One direction of a note pattern: its angle (with Horizontal, Vertical and Pick line), the spacing between the notes and how many notes."""

    def __init__(self, panel, which):
        super().__init__()
        self.panel, self.which = panel, which
        f = QFormLayout(self)
        f.setContentsMargins(0, 0, 0, 0)
        self.angle = QDoubleSpinBox()
        self.angle.setRange(0.0, 359.99)
        self.angle.setDecimals(2)
        self.angle.setSuffix(" °")
        self.angle.setWrapping(True)
        self.angle.setToolTip("The direction, counter-clockwise from the right-hand side of the sheet.")
        self.space = QDoubleSpinBox()
        self.space.setRange(-2000.0, 2000.0)
        self.space.setDecimals(2)
        self.space.setSuffix(" mm")
        self.space.setToolTip("From a note to the next one (corner to corner).  A negative spacing goes the other way.")
        self.count = QSpinBox()
        self.count.setRange(1, IT.MAX_COPIES)
        self.count.setToolTip("The notes in this direction, the first one included.")
        row = QHBoxLayout()
        self.horiz = QPushButton("Horizontal")
        self.vert = QPushButton("Vertical")
        self.pick = QPushButton("Pick line")
        self.pick.setCheckable(True)
        self.pick.setToolTip("Then click a line of a view: the notes follow its direction.")
        for b in (self.horiz, self.vert, self.pick):
            b.setAutoDefault(False)
            row.addWidget(b)
        f.addRow(row)
        f.addRow("Angle", self.angle)
        f.addRow("Spacing", self.space)
        f.addRow("Notes", self.count)
        self.horiz.clicked.connect(lambda _c=False: self.set_angle(0.0))
        self.vert.clicked.connect(lambda _c=False: self.set_angle(90.0))
        self.pick.toggled.connect(lambda on: panel.pattern_pick_line(which, on))
        for w in (self.angle, self.space, self.count):
            w.editingFinished.connect(lambda: panel.pattern_edited(which))
        self.count.valueChanged.connect(lambda _v: panel.pattern_edited(which))

    def set_angle(self, a):
        self.angle.setValue(a)
        self.panel.pattern_edited(self.which)

    def show_values(self, a, s, c):
        for w, v in ((self.angle, a), (self.space, s), (self.count, c)):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)

    def values(self):
        return self.angle.value(), self.space.value(), self.count.value()


class ToolPanel(QWidget):
    """The PropertyManager of a tool: a title, what to click, the options of the tool, and OK (leave the tool)."""
    TITLES = {"dim": "Dimension", "center_mark": "Center Mark", "centerline": "Centerline", "note": "Note", "balloon": "Balloon", "table": "Table", "note_pattern": "Linear Note Pattern",
              "line": "Line", "rect": "Rectangle", "circle": "Circle", "arc": "Arc", "detail": "Detail View"}
    HELP = {"dim": ["Pick the type first.", "Horizontal, Vertical, Length: a line or two points.", "Diameter, Radius: a circle or an arc.", "Angle: two lines that meet."],
            "center_mark": ["Click a circle or an arc (or its centre point): a cross is put on it."],
            "centerline": ["Click two parallel lines: a dash-dot line is put midway between them."],
            "note": ["Type the text, choose its size and a leader.", "Without a leader: click where the text goes.", "With a leader: click what it points at, then where the text goes."],
            "balloon": ["Click the edge or the face of a view that the balloon points at, then where the circle goes.", "The number counts on by itself."],
            "table": ["Click where the top-left corner of the table goes.", "A bill of materials is put there: Item, Qty, Part number and Description, with three empty rows."],
            "note_pattern": ["Click the note to repeat.", "Set the direction, the spacing and how many notes in each direction.", "Direction 2 is a second row: leave it at 1 note for a single row."],
            "line": ["Click the start, then the end.  The next click carries on from the end."], "rect": ["Click one corner, then the opposite corner."],
            "detail": ["Click the centre of the detail on a view: a corner, an end or the middle of a circle snaps.", "Click a point on the circle: it reaches as far from the centre as that.", "Click where the detail view goes."],
            "circle": ["Click the centre, then a point on the circle."], "arc": ["Click the centre, the start, then the end.  The arc runs counter-clockwise from the start."]}
    AFTER = {"dim": "After the picks, move the pointer to where the dimension should go and click.  What it measures is the type you picked, wherever you put it.  Drag a dimension later to move it; the number is always the model's, whatever the scale.",
             "center_mark": "Pick as many as you like, then OK.", "centerline": "Pick pairs of lines, one pair after another, then OK.",
             "note": "Double-click a note later to change its text.  Drag the square at the end of its leader to point it somewhere else.",
             "balloon": "Drag the square at the end of the leader to point it at something else.  Double-click a balloon to change its number.",
             "table": "The table is selected when it is down: click a cell and type in it, hover its left rule or its top rule and click the + to add a row or a column, right-click for more.  The Details on the left set the font, the size, the colours and the alignment of the picked cells.  The grip at its corner moves it.",
             "note_pattern": "The first note is the one you clicked; the others are copies of it, so changing its text changes them all.  A negative spacing goes the other way.",
             "line": "Points snap to the corners of the views and to the ends of what is drawn.  Drag the squares on a selected line to change it.",
             "rect": "Points snap to the corners of the views and to the ends of what is drawn.  Drag the squares on a selected rectangle to change it.",
             "circle": "Points snap to the corners of the views and to the ends of what is drawn.  Drag the squares on a selected circle to change it.",
             "arc": "Points snap to the corners of the views and to the ends of what is drawn.  Drag the squares on a selected arc to change it.",
             "detail": "The detail view starts at twice the scale of its view: change the Scale, the letter or the radius of the circle in its Details.  Dimension it like any view.  It turns with its view and goes if its view looks another way."}

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.name = "dim"
        self.busy = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addLayout(ok_cancel(lambda: tab.finish_tool(), lambda: tab.finish_tool()))
        self.title = QLabel("")
        self.title.setStyleSheet("font-weight:bold; font-size:13px; padding:4px 0;")
        lay.addWidget(self.title)
        # ---- the type of a dimension (the ones of the Part sketcher's Dimension menu)
        self.opt_dim = QWidget()
        dl = QVBoxLayout(self.opt_dim)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(section("Type"))
        dgrid = QGridLayout()
        dgrid.setSpacing(2)
        self.dim_btn = {}
        for i, (key, label) in enumerate(A.DIM_TYPES):
            b = icon_button(DIM_ICON[key], label.replace(" / ", "\n"), label, 26)
            b.clicked.connect(lambda _c=False, k=key: self.dim_type_clicked(k))
            dgrid.addWidget(b, i // 3, i % 3)
            b.setMinimumWidth(60)
            self.dim_btn[key] = b
        dl.addLayout(dgrid)
        lay.addWidget(self.opt_dim)
        # ---- the options of a note
        self.opt_note = QWidget()
        nl = QVBoxLayout(self.opt_note)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.addWidget(section("Text"))
        self.n_text = QPlainTextEdit()
        self.n_text.setFixedHeight(76)
        self.n_text.setPlaceholderText("Type the note here")
        self.n_text.textChanged.connect(self.options_edited)
        nl.addWidget(self.n_text)
        nf = QFormLayout()
        self.n_size = QComboBox()
        self.n_size.setEditable(True)
        for pt in IT.NOTE_SIZES:
            self.n_size.addItem(str(pt), float(pt))
        self.n_size.activated.connect(lambda _i: self.options_edited())
        self.n_size.lineEdit().editingFinished.connect(self.options_edited)
        self.n_size.setToolTip("Font size in points.  14 is the height of the numbers of a dimension.")
        self.n_leader = QComboBox()
        self.n_leader.addItem("No leader", None)
        self.n_leader.addItem("Straight leader", "straight")
        self.n_leader.addItem("Bent leader", "bent")
        self.n_leader.activated.connect(lambda _i: self.options_edited())
        nf.addRow("Size (pt)", self.n_size)
        nf.addRow("Leader", self.n_leader)
        nl.addLayout(nf)
        lay.addWidget(self.opt_note)
        # ---- the options of a balloon
        self.opt_balloon = QWidget()
        bf = QFormLayout(self.opt_balloon)
        bf.setContentsMargins(0, 0, 0, 0)
        self.b_text = QLineEdit()
        self.b_text.setToolTip("The number in the next balloon.  It counts on after each one.")
        self.b_text.textChanged.connect(self.options_edited)
        bf.addRow("Next number", self.b_text)
        lay.addWidget(self.opt_balloon)
        # ---- the options of a note pattern
        self.opt_pattern = QWidget()
        pl = QVBoxLayout(self.opt_pattern)
        pl.setContentsMargins(0, 0, 0, 0)
        self.p_note = QLabel("")
        self.p_note.setWordWrap(True)
        pl.addWidget(self.p_note)
        self.p_dir = {}
        for which, title in ((1, "Direction 1"), (2, "Direction 2")):
            pl.addWidget(section(title))
            self.p_dir[which] = box = PatternDirection(self, which)
            pl.addWidget(box)
        self.p_remove = QPushButton("Remove the pattern")
        self.p_remove.setToolTip("The note stays; its copies go away.")
        self.p_remove.clicked.connect(lambda _c=False: self.pattern_removed())
        pl.addWidget(self.p_remove)
        lay.addWidget(self.opt_pattern)
        for w in (self.opt_dim, self.opt_note, self.opt_balloon, self.opt_pattern):
            w.setVisible(False)                                   # set_tool shows the options of the tool that opens; the panel is not as tall as all of them together before that
        lay.addWidget(section("What to click"))
        self.what = QLabel("")
        self.what.setWordWrap(True)
        lay.addWidget(self.what)
        self.after = ui_kit.note("")
        lay.addWidget(self.after)
        lay.addStretch(1)
        tab.canvas.options_changed.connect(self.sync)

    def set_tool(self, name):
        self.name = name
        self.title.setText(self.TITLES.get(name, name))
        self.what.setText("\n".join("•  " + t for t in self.HELP.get(name, [])))
        self.after.setText(self.AFTER.get(name, ""))
        self.opt_dim.setVisible(name == "dim")
        self.opt_note.setVisible(name == "note")
        self.opt_balloon.setVisible(name == "balloon")
        self.opt_pattern.setVisible(name == "note_pattern")
        self.sync()

    def sync(self):
        """The canvas's options into the boxes (the next balloon number moves on by itself)."""
        o = self.tab.canvas.opts
        self.busy = True
        try:
            if self.n_text.toPlainText() != o.get("text", ""):
                self.n_text.setPlainText(o.get("text", ""))
            self.n_size.setEditText(A.number_text(o.get("size", IT.NOTE_SIZE), 2))
            self.n_leader.setCurrentIndex(max(0, self.n_leader.findData(o.get("leader"))))
            if self.b_text.text() != o.get("balloon", ""):
                self.b_text.setText(o.get("balloon", ""))
            self.sync_pattern()
            for k, b in self.dim_btn.items():
                b.setChecked(self.tab.canvas.dim_type == k)
        finally:
            self.busy = False

    def dim_type_clicked(self, key):
        if self.busy:
            return
        self.tab.canvas.set_dim_type(key)
        self.tab.canvas.setFocus()
        self.sync()

    def pattern_note(self):
        """The note the pattern tool is working on, or None."""
        aid = self.tab.canvas.pattern_note
        if aid is None:
            return None
        try:
            n = self.tab.d.annot(aid)
        except M.DrawingError:
            return None
        return n if n.get("type") == "note" else None

    def sync_pattern(self):
        n = self.pattern_note()
        pat = (n or {}).get("pattern")
        self.p_note.setText("Click the note to repeat." if n is None else "Note:  " + IT.label(n))
        for which, box in self.p_dir.items():
            box.setEnabled(bool(pat))
            if pat:
                box.show_values(pat["a%d" % which], pat["s%d" % which], pat["c%d" % which])
        self.p_remove.setEnabled(bool(pat))
        for which, box in self.p_dir.items():
            box.pick.setChecked(self.tab.canvas.pattern_pick == which)

    def pattern_edited(self, which):
        """A box of direction `which` was changed: the whole pattern is set from the boxes of that direction."""
        if self.busy:
            return
        n = self.pattern_note()
        if n is None:
            return
        a, s, c = self.p_dir[which].values()
        self.tab.set_note_pattern(n["id"], **{"a%d" % which: a, "s%d" % which: s, "c%d" % which: c})

    def pattern_pick_line(self, which, on):
        """Pick line: the next click on a line of a view gives the direction."""
        cv = self.tab.canvas
        if self.busy or self.pattern_note() is None:
            return
        cv.pattern_pick = which if on else 0
        cv.options_changed.emit()
        cv.hint.emit(cv._tool_hint("note_pattern"))
        cv.setFocus()
        cv.update()

    def pattern_removed(self):
        n = self.pattern_note()
        if n is not None:
            self.tab.set_note_pattern(n["id"], remove=True)

    def options_edited(self):
        if self.busy:
            return
        o = self.tab.canvas.opts
        o["text"] = self.n_text.toPlainText()
        try:
            o["size"] = IT.clean_size(float(self.n_size.currentText().replace(",", ".")))
        except ValueError:
            pass
        o["leader"] = self.n_leader.currentData()
        o["balloon"] = self.b_text.text()
        if self.name == "note":
            self.tab.canvas.hint.emit(self.tab.canvas._tool_hint("note"))


ANNOT_LABEL = {"linear": "Dimension", "diameter": "Diameter", "radius": "Radius", "angle": "Angle", "center_mark": "Center Mark", "centerline": "Centerline", "note": "Note", "balloon": "Balloon",
               "line": "Line", "rect": "Rectangle", "circle": "Circle", "arc": "Arc", "table": "Table"}
ANNOT_ICON = {"linear": "dr_dim", "diameter": "dr_dim_dia", "radius": "dr_dim_rad", "angle": "dr_dim_ang", "center_mark": "dr_center_mark", "centerline": "dr_centerline", "note": "dr_note",
              "balloon": "dr_balloon", "line": "dr_draw_line", "rect": "dr_draw_rect", "circle": "dr_draw_circle", "arc": "dr_draw_arc", "table": "dr_table"}


def annot_label(a):
    """What an item is called: a linear dimension by what the person chose to measure (Horizontal, Vertical, Length / distance), the rest by its type."""
    if a.get("type") == "linear":
        return {"h": "Horizontal", "v": "Vertical"}.get(a.get("mode"), "Length / distance")
    return ANNOT_LABEL.get(a.get("type"), "Dimension")


def annot_icon(a):
    if a.get("type") == "linear":
        return DIM_ICON.get(a.get("mode") or "a", "dr_dim")
    return ANNOT_ICON.get(a.get("type"), "dr_dim")


def annot_text(a, say=None):
    """How an item reads in the Outline: 'Diameter  ⌀6', 'Center Mark', 'Balloon  3', the first line of a note, 'Line', '... (lost)'."""
    if a.get("type") in ("note", "balloon", "table") + IT.DRAW_TYPES:
        return IT.label(a)
    t = annot_label(a)
    if a.get("type") in ("linear", "diameter", "radius", "angle"):
        try:
            t += "   " + (say(a) if say else A.text(a))
        except (KeyError, ValueError, IndexError, ZeroDivisionError):
            pass
    return t + ("   (lost)" if a.get("lost") else "")


# ---------------------------------------------------------------------------------------------------------------------------- Nearest: the fractions of an inch around a dimension
INK, BLUE, SEL, LO, GRID, BODY = "#10204d", "#2d60c4", "#2f6fed", "#7a869c", "#cfe3fb", "#cbd3e0"      # the palette of the theme


class RulerStrip(QWidget):
    """One step of the inch ruler: a tick at each end (and at the middle when the length is exactly on a fraction), three small ticks between, a dot where the dimension is with its
    number above, the fractions under the ticks."""

    def __init__(self):
        super().__init__()
        self.res = None
        self.shown = ""
        self.setMinimumHeight(66)
        self.setMaximumHeight(66)

    def set_result(self, res):
        self.res = res
        self.shown = res.measured.rsplit(" ", 1)[0] if res else ""
        self.update()

    def paintEvent(self, _e):
        res = self.res
        if res is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, right, y = 30.0, self.width() - 30.0, 36.0
        span = max(10.0, right - left)
        at = lambda pos: left + span * pos
        p.setPen(QPen(QColor(BODY), 2))
        p.drawLine(int(left), int(y), int(right), int(y))
        majors = [0.0, 1.0] + ([0.5] if res.exact else [])
        for k in range(1, 4):
            q = QPen(QColor(LO), 1)
            p.setPen(q)
            x = at(k / 4.0)
            if res.exact and k == 2:
                continue
            p.drawLine(int(x), int(y), int(x), int(y + 5))
        for pos in majors:
            p.setPen(QPen(QColor(INK), 2))
            p.drawLine(int(at(pos)), int(y - 7), int(at(pos)), int(y + 9))
        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)
        fm = p.fontMetrics()
        for pos, text in res.labels:
            bold = res.exact and pos == 0.5
            ff = QFont(f)
            ff.setBold(bold)
            p.setFont(ff)
            w = p.fontMetrics().horizontalAdvance(text)
            x = min(self.width() - w - 2.0, max(2.0, at(pos) - w / 2.0))
            p.setPen(QColor(BLUE if bold else LO))
            p.drawText(int(x), int(y + 24), text)
        p.setFont(f)
        mx = at(res.marker)
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.setBrush(QColor(SEL))
        p.drawEllipse(QRectF(mx - 5.0, y - 5.0, 10.0, 10.0))
        w = fm.horizontalAdvance(self.shown)
        p.setPen(QColor(INK))
        p.drawText(int(min(self.width() - w - 2.0, max(2.0, mx - w / 2.0))), int(y - 12), self.shown)
        p.end()


# A button that cannot be pressed looks grey: the program's theme gives every widget the same text colour (QWidget { color: ... }), disabled ones too, so without this a greyed out Replace
# or Restore looks like any other button.
GREY_OUT_QSS = "QPushButton:disabled { color:#9aa3b2; background:#eef1f6; border:1px solid #dde2ea; }"


class FractionRow(QFrame):
    """One answer: Lower / Upper / Exact, the fraction large, its value in the unit of the program (and the unreduced form in brackets), the gap to the dimension, Replace (the dimension
    on the sheet says this fraction: with a ~ in front on the Lower / Upper rows, an estimate; with none on the Exact row, because nothing is estimated) and Copy."""
    replace_clicked = pyqtSignal(str)                              # "lower" / "upper" / "exact"

    def __init__(self):
        super().__init__()
        self.plain = ""
        self.side = ""
        self.setStyleSheet(f"FractionRow {{ border:1px solid {BODY}; border-radius:5px; }}")
        g = QGridLayout(self)
        g.setContentsMargins(8, 4, 8, 5)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(0)
        self.kind = QLabel("")
        self.big = QLabel("")
        self.sub = QLabel("")
        self.gap = QLabel("")
        self.copy = QPushButton("Copy")
        self.copy.setToolTip("Copy this fraction (for example 3 5/16\") to the clipboard.")
        self.copy.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.copy.clicked.connect(lambda _c=False: self.do_copy())
        self.replace = QPushButton("Replace")
        self.replace.setStyleSheet(GREY_OUT_QSS)
        self.replace.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.replace.clicked.connect(lambda _c=False: self.replace_clicked.emit(self.side))
        self.big.setStyleSheet(f"font-size:17px; font-weight:700; color:{INK};")
        self.sub.setStyleSheet(f"font-size:11px; color:{LO};")
        self.gap.setStyleSheet(f"font-size:12px; color:{INK};")
        g.addWidget(self.kind, 0, 0)                               # (the two buttons one over the other, under the gap: side by side they do not fit a narrow panel)
        g.addWidget(self.gap, 0, 1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        g.addWidget(self.big, 1, 0)
        g.addWidget(self.sub, 2, 0)
        g.addWidget(self.replace, 1, 1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        g.addWidget(self.copy, 2, 1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        g.setColumnStretch(0, 1)

    def show_row(self, r, used=False, can=True, why=""):
        """`used`: the sheet says this row now (Replace is greyed out); `can`: Replace may be pressed (not over text that was typed); `why`: what to say when it may not."""
        self.plain = r.plain
        self.side = r.label.lower()                                # "lower" / "upper" / "exact"
        exact = self.side == "exact"
        self.replace.setVisible(True)
        self.replace.setEnabled(can and not used)                  # (greyed out on the row the sheet says now: Restore, or the other row, changes it)
        if exact:
            tip = ("The sheet says this fraction now (no ~: the length is exactly on it).  Restore brings the decimal back." if used else
                   "The sheet says this fraction instead of the decimal.  There is no ~ in front: the length is exactly on it, nothing is estimated.  Restore brings the decimal back.")
        else:
            tip = ("The sheet says this fraction now (with a ~ in front).  Restore brings the measured value back." if used else
                   "The sheet says this fraction, with a ~ in front: it is an estimate, not the measured value.  Restore brings the measured value back.")
        self.replace.setToolTip(tip if can else why)
        self.kind.setText(r.label)
        self.kind.setStyleSheet(f"font-size:11px; font-weight:600; color:{BLUE if r.label == 'Exact' else LO};")
        self.big.setText(r.text)
        self.sub.setText(r.value + (f"  ({r.raw})" if r.raw else ""))
        self.gap.setText(r.gap)

    def do_copy(self):
        QApplication.clipboard().setText(self.plain)
        self.copy.setText("Copied")
        QTimer.singleShot(1200, self._copy_again)

    def _copy_again(self):
        try:
            self.copy.setText("Copy")
        except RuntimeError:                                       # (the panel is gone)
            pass


class NearestBox(QWidget):
    """The Nearest section of the Details of a dimension: the step (1/8, 1/16, 1/32 of an inch), what the dimension measures, the fraction below and above it (one row when it is exactly
    on one), a ruler, and a note.  The numbers are in the length unit of the program, written once; the fractions are of an inch."""
    step_chosen = pyqtSignal(int)
    replace_chosen = pyqtSignal(str)                               # "lower" / "upper": the dimension says that fraction, as an estimate (~); "exact": it says the fraction it is on (no ~)
    restore_clicked = pyqtSignal()                                 # the dimension says what it measures again

    def __init__(self, step):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        head = QHBoxLayout()
        head.setSpacing(0)
        head.addWidget(section("Nearest"))
        head.addSpacing(8)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.btn = {}
        for i, n in enumerate(F.STEPS):
            b = QPushButton(f"1/{n}")
            b.setCheckable(True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setToolTip(f"Round to the nearest {F.STEP_NAME[n]} of an inch.")
            last = len(F.STEPS) - 1
            r = "5px" if i == last else "0"
            l = "5px" if i == 0 else "0"
            b.setStyleSheet(f"QPushButton {{ border:1px solid {BODY}; padding:2px 9px; background:#ffffff; color:{INK}; border-top-left-radius:{l}; border-bottom-left-radius:{l}; "
                            f"border-top-right-radius:{r}; border-bottom-right-radius:{r}; {'' if i == 0 else 'margin-left:-1px;'} }}"
                            f"QPushButton:checked {{ background:{SEL}; border-color:{SEL}; color:#ffffff; font-weight:700; }}")
            self.group.addButton(b, n)
            self.btn[n] = b
            head.addWidget(b)
            b.clicked.connect(lambda _c=False, n=n: self.step_chosen.emit(n))
        head.addStretch(1)
        lay.addLayout(head)
        self.restore = QPushButton("Restore")
        self.restore.setStyleSheet(GREY_OUT_QSS)
        self.restore.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.restore.setToolTip("Say the measured value again: the decimal, without the ~.")
        self.restore.clicked.connect(lambda _c=False: self.restore_clicked.emit())
        self.says = ui_kit.note("")                                # what the sheet says while the value is replaced
        rest = QHBoxLayout()                                       # (a line of its own: in the heading the section would not fit a narrow panel)
        rest.addWidget(self.says, 1)
        rest.addWidget(self.restore, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(rest)
        cols = QHBoxLayout()
        self.measures = QLabel("")
        self.measures.setStyleSheet(f"font-size:11px; color:{INK};")
        self.gap_head = QLabel("")
        self.gap_head.setStyleSheet(f"font-size:11px; color:{LO};")
        cols.addWidget(self.measures, 1)
        cols.addWidget(self.gap_head)
        cols.addSpacing(70)
        lay.addLayout(cols)
        self.rows = [FractionRow(), FractionRow()]
        for r in self.rows:
            lay.addWidget(r)
            r.replace_clicked.connect(self.replace_chosen.emit)
        self.near = ui_kit.note("")
        lay.addWidget(self.near)
        self.ruler = RulerStrip()
        lay.addWidget(self.ruler)
        lay.addWidget(ui_kit.note("Fractions are of an inch.  The numbers follow the Units setting (File > Units).  Copy puts the fraction on the clipboard."))
        self.set_step(step)

    def set_step(self, n):
        b = self.btn.get(n)
        if b is not None:
            b.setChecked(True)

    def step(self):
        return self.group.checkedId()

    def show_result(self, res, est=None, says="", can=True, why="", frac=None, fsays=""):
        """`est`: the estimate the dimension is replaced by ({"step", "side"}) or None; `says`: what the sheet says then; `frac`: the conversion it has ({"step"}) or None, `fsays` what the
        sheet says then (the fraction, no ~; empty when the length is not on it any more); `can`: Replace may be pressed; `why`: what to say when it may not."""
        self.set_step(res.step)
        self.measures.setText("Measures  " + res.measured)
        self.gap_head.setText(res.gap_head)
        shown = est is not None and bool(says)                       # (an estimate on a length that is exactly on a step says nothing: it is true as measured)
        converted = frac is not None and bool(fsays)
        self.restore.setEnabled(est is not None or frac is not None)
        if converted:
            note = f"The sheet says  {fsays}  (a fraction, no ~: the length is exactly on it).  Restore brings the decimal back."
        elif frac is not None:
            note = "The sheet says what it measures: that length is no longer exactly on the fraction it was converted to."
        elif shown:
            note = f"The sheet says  {says}  (the {est['side']} 1/{est['step']}).  Restore brings the measured value back."
        elif est is not None:
            note = "The sheet says what it measures: that length is exactly on a fraction, so nothing is replaced."
        else:
            note = ""
        self.says.setText(note)
        self.says.setVisible(bool(note))
        for i, row in enumerate(self.rows):
            row.setVisible(i < len(res.rows))
            if i < len(res.rows):
                lab = res.rows[i].label.lower()
                used = (converted and lab == "exact") or (shown and est["step"] == res.step and lab == est["side"])
                row.show_row(res.rows[i], used, can, why)
        self.near.setText(res.neighbours)
        self.near.setVisible(bool(res.neighbours))
        self.ruler.set_result(res)


# ---------------------------------------------------------------------------------------------------------------------------- Outline and Details
class OutlinePanel(QWidget):
    """The tree of the drawing and the Details of the selected item (sheet, model, view)."""

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.busy = False
        self.frac_step = F.load_step()                              # the step of the Nearest fractions: kept for the next dimension (and the next run)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(18)
        self.tree.setIconSize(QSize(18, 18))
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.currentItemChanged.connect(self.tree_selected)
        split.addWidget(self.tree)
        self.details = QStackedWidget()
        self.details.addWidget(self._page_none())
        self.details.addWidget(self._page_sheet())
        self.details.addWidget(self._page_model())
        self.details.addWidget(self._page_view())
        self.details.addWidget(self._page_annot())
        self.details.addWidget(self._page_note())
        self.details.addWidget(self._page_balloon())
        self.details.addWidget(self._page_item())
        self.details.addWidget(self._page_table())
        split.addWidget(self.details)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        lay.addWidget(split)
        tab.canvas.te.changed.connect(self.table_state_changed)
        self.watch_units()
        self.rebuild()

    # ---- the Details pages
    def _wrap(self, title):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 6, 8, 6)
        t = QLabel(title)
        t.setStyleSheet("font-weight:600; color:#1a56c4; padding-bottom:4px;")
        lay.addWidget(t)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        lay.addLayout(form)
        lay.addStretch(1)
        return w, form, lay

    def _page_none(self):
        w, _f, lay = self._wrap("Details")
        lay.insertWidget(1, ui_kit.note("Pick the sheet, a model or a view in the tree (or click a view on the sheet) to see and change its details."))
        return w

    def _page_sheet(self):
        w, f, _lay = self._wrap("Sheet")
        self.sh_size = QComboBox()
        for key, label, _w, _h in S.SIZES:
            self.sh_size.addItem(label, key)
        ui_kit.tame_combo(self.sh_size, 18)
        self.sh_land = QComboBox()
        self.sh_land.addItem("Landscape", True)
        self.sh_land.addItem("Portrait", False)
        self.sh_proj = QComboBox()
        self.sh_proj.addItem("Third angle", False)
        self.sh_proj.addItem("First angle", True)
        for c in (self.sh_size, self.sh_land, self.sh_proj):
            c.activated.connect(lambda _i: self.sheet_edited())
        f.addRow("Size", self.sh_size)
        f.addRow("Direction", self.sh_land)
        f.addRow("Projection", self.sh_proj)
        self.sh_dec = dec_combo("Auto")
        self.sh_dec.setToolTip("How many decimals the dimensions show.  Auto: four significant digits (an angle two decimals).  A number keeps the zeros: 12.30.  A dimension can have its own.")
        self.sh_dec.activated.connect(lambda _i: self.decimals_edited())
        f.addRow("Decimals", self.sh_dec)
        self.sh_units = QCheckBox("Show units on dimensions")
        self.sh_units.setToolTip("A measured length says its unit: 100 mm, 1.5\u2033.  Text typed over a dimension, fractions and angles are not changed.")
        self.sh_units.clicked.connect(lambda _c=False: self.units_shown_edited())
        f.addRow("", self.sh_units)
        return w

    def _page_model(self):
        w, f, lay = self._wrap("Model")
        self.m_name = QLabel("")
        self.m_kind = QLabel("")
        self.m_src = QLabel("")
        self.m_src.setWordWrap(True)
        self.m_views = QLabel("")
        f.addRow("Name", self.m_name)
        f.addRow("Kind", self.m_kind)
        f.addRow("Comes from", self.m_src)
        f.addRow("Views", self.m_views)
        self.m_remove = QPushButton("Remove model and its views")
        self.m_remove.clicked.connect(lambda _c=False: self.tab.remove_model(self.cur_id))
        lay.insertWidget(2, self.m_remove)
        return w

    def _page_view(self):
        w, f, lay = self._wrap("View")
        self.v_name = QLineEdit()
        self.v_name.editingFinished.connect(self.view_renamed)
        self.v_model = QLabel("")
        self.v_orient = QComboBox()
        for n in P.ORIENTATIONS:
            self.v_orient.addItem(I.icon(I.ORIENT_ICON[n], 18), n, n)
        self.v_orient.activated.connect(lambda _i: self.tab.set_view_orient(self.cur_id, self.v_orient.currentData()))
        self.v_turn = QLabel("")                                  # how the view is turned on the sheet (DRW-1)
        self.v_turn.setWordWrap(True)
        self.v_turn_l = QPushButton("Turn left 90\u00b0")
        self.v_turn_l.setToolTip("Turn the picture of this view 90 degrees to the left on the sheet, like a sheet of paper.  The dimensions and notes of the view turn with it.")
        self.v_turn_l.clicked.connect(lambda _c=False: self.tab.turn_view(self.cur_id, 1))
        self.v_turn_r = QPushButton("Turn right 90\u00b0")
        self.v_turn_r.setToolTip("Turn the picture of this view 90 degrees to the right on the sheet, like a sheet of paper.  The dimensions and notes of the view turn with it.")
        self.v_turn_r.clicked.connect(lambda _c=False: self.tab.turn_view(self.cur_id, -1))
        self.v_style = QComboBox()
        for k, label in M.STYLES:
            self.v_style.addItem(I.icon(I.STYLE_ICON[k], 18), label, k)
        ui_kit.tame_combo(self.v_style, 18)
        self.v_style.activated.connect(lambda _i: self.tab.set_view_style(self.cur_id, self.v_style.currentData()))
        self.v_scale = scale_combo()
        self.v_scale.activated.connect(lambda _i: self.scale_edited())
        self.v_scale.lineEdit().editingFinished.connect(self.scale_edited)
        f.addRow("Name", self.v_name)
        f.addRow("Model", self.v_model)
        f.addRow("Orientation", self.v_orient)
        trow = QWidget()
        tl = QHBoxLayout(trow)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.addWidget(self.v_turn_l)
        tl.addWidget(self.v_turn_r)
        f.addRow("Turn", trow)
        f.addRow("", self.v_turn)
        f.addRow("Style", self.v_style)
        f.addRow("Scale", self.v_scale)
        self.v_det_of = QLabel("")                                # a detail view (DRW-8): the view it is a detail of, its letter and the radius of its circle
        self.v_det_letter = QLineEdit()
        self.v_det_letter.setMaxLength(3)
        self.v_det_letter.setToolTip("The letter on the circle and under the detail view: A, B ...")
        self.v_det_letter.editingFinished.connect(self.detail_letter_edited)
        self.v_det_r = QDoubleSpinBox()
        self.v_det_r.setRange(0.01, 100000.0)
        self.v_det_r.setDecimals(2)
        self.v_det_r.setSuffix(" mm")
        self.v_det_r.setKeyboardTracking(False)
        self.v_det_r.setToolTip("The radius of the circle on the model: what the detail view shows is what is inside it.")
        self.v_det_r.valueChanged.connect(lambda _v: self.detail_radius_edited())
        f.addRow("Detail of", self.v_det_of)
        f.addRow("Letter", self.v_det_letter)
        f.addRow("Circle radius", self.v_det_r)
        self.v_wvis = self._weight_box("The thickness of the visible edges of this view on paper, as a pen would draw them.  Make it thinner for a small part that looks heavy.")
        self.v_whid = self._weight_box("The thickness of the hidden (dashed) edges of this view on paper.")
        self.v_wvis.valueChanged.connect(lambda _v: self.weights_edited())
        self.v_whid.valueChanged.connect(lambda _v: self.weights_edited())
        self.v_wall = QPushButton("Apply to all views")
        self.v_wall.setToolTip("Give every view of the drawing these two thicknesses.")
        self.v_wall.clicked.connect(lambda _c=False: self.weights_edited(everywhere=True))
        f.addRow("Visible edges", self.v_wvis)
        f.addRow("Hidden edges", self.v_whid)
        f.addRow("", self.v_wall)
        self.v_del = QPushButton("Delete view")
        self.v_del.clicked.connect(lambda _c=False: self.tab.delete_view(self.cur_id))
        lay.insertWidget(2, self.v_del)
        self.v_form = f
        return w

    @staticmethod
    def _weight_box(tip):
        b = QDoubleSpinBox()
        b.setRange(M.WEIGHT_MIN, M.WEIGHT_MAX)
        b.setDecimals(2)
        b.setSingleStep(0.05)
        b.setSuffix(" mm")
        b.setKeyboardTracking(False)                               # a number typed counts when it is finished (Enter, or leaving the field), the arrows at once
        b.setToolTip(tip)
        return b

    def _page_annot(self):
        w, f, lay = self._wrap("Dimension")
        self.a_type = QLabel("")
        self.a_value = QLineEdit()                                # what it says: type over it to change the text (the measurement stays what the model says)
        self.a_value.setToolTip("What the dimension says.  Type over it to change the text; Reset to measured brings the model's value back.")
        self.a_value.editingFinished.connect(self.dim_text_edited)
        self.a_ovr = QWidget()                                    # shown while the text is typed over the measurement
        ol = QHBoxLayout(self.a_ovr)
        ol.setContentsMargins(0, 0, 0, 0)
        self.a_meas = QLabel("")
        self.a_reset = QPushButton("Reset to measured")
        self.a_reset.setToolTip("Say what the model measures again.")
        self.a_reset.clicked.connect(lambda _c=False: self.tab.set_dim(self.cur_id, text=None))
        ol.addWidget(self.a_meas, 1)
        ol.addWidget(self.a_reset)
        self.a_dec = dec_combo("Document setting")
        self.a_dec.setToolTip("How many decimals this dimension shows.  It wins over the Decimals of the sheet.")
        self.a_dec.activated.connect(lambda _i: self.dim_decimals_edited())
        self.a_view = QLabel("")
        self.a_state = QLabel("")
        self.a_state.setWordWrap(True)
        f.addRow("Kind", self.a_type)
        f.addRow("Says", self.a_value)
        f.addRow(self.a_ovr)
        f.addRow("Decimals", self.a_dec)
        f.addRow("On", self.a_view)
        f.addRow("", self.a_state)
        self.a_near = NearestBox(self.frac_step)                  # the fractions of an inch just below and above a length (not for an angle)
        self.a_near.step_chosen.connect(self.fraction_step_chosen)
        self.a_near.replace_chosen.connect(self.fraction_replace)
        self.a_near.restore_clicked.connect(self.fraction_restore)
        self.a_near.hide()
        lay.insertWidget(2, self.a_near)
        self.a_del = QPushButton("Delete")
        self.a_del.clicked.connect(lambda _c=False: self.tab.delete_annot(self.cur_id))
        lay.insertWidget(3, self.a_del)
        scroll = QScrollArea()                                     # (a tall page must not make the Details taller than the panel can give)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(w)
        return scroll

    def _page_note(self):
        w, f, lay = self._wrap("Note")
        self.n_text = FocusTextEdit()
        self.n_text.setFixedHeight(90)
        self.n_text.finished.connect(self.note_edited)
        self.n_size = QComboBox()
        self.n_size.setEditable(True)
        for pt in IT.NOTE_SIZES:
            self.n_size.addItem(str(pt), float(pt))
        self.n_size.activated.connect(lambda _i: self.note_edited())
        self.n_size.lineEdit().editingFinished.connect(self.note_edited)
        self.n_leader = QComboBox()
        self.n_leader.addItem("No leader", None)
        self.n_leader.addItem("Straight leader", "straight")
        self.n_leader.addItem("Bent leader", "bent")
        self.n_leader.activated.connect(lambda _i: self.note_edited())
        f.addRow("Text", self.n_text)
        f.addRow("Size (pt)", self.n_size)
        f.addRow("Leader", self.n_leader)
        self.n_pat = QLabel("")
        self.n_pat.setWordWrap(True)
        f.addRow("Pattern", self.n_pat)
        prow = QHBoxLayout()
        self.n_pat_edit = QPushButton("Repeat...")
        self.n_pat_edit.clicked.connect(lambda _c=False: self.tab.start_tool("note_pattern"))
        self.n_pat_off = QPushButton("Remove pattern")
        self.n_pat_off.clicked.connect(lambda _c=False: self.tab.set_note_pattern(self.cur_id, remove=True))
        prow.addWidget(self.n_pat_edit)
        prow.addWidget(self.n_pat_off)
        f.addRow(prow)
        self.n_del = QPushButton("Delete")
        self.n_del.clicked.connect(lambda _c=False: self.tab.delete_annot(self.cur_id))
        lay.insertWidget(2, self.n_del)
        return w

    def _page_balloon(self):
        w, f, lay = self._wrap("Balloon")
        self.bl_text = QLineEdit()
        self.bl_text.editingFinished.connect(self.balloon_edited)
        self.bl_view = QLabel("")
        f.addRow("Number", self.bl_text)
        f.addRow("On", self.bl_view)
        self.bl_del = QPushButton("Delete")
        self.bl_del.clicked.connect(lambda _c=False: self.tab.delete_annot(self.cur_id))
        lay.insertWidget(2, self.bl_del)
        return w

    def _page_item(self):
        w, f, lay = self._wrap("Drawn on the sheet")
        self.i_type = QLabel("")
        self.i_size = QLabel("")
        f.addRow("Kind", self.i_type)
        f.addRow("Size (mm)", self.i_size)
        lay.insertWidget(1, ui_kit.note("Drag the squares on it to change it; drag the line itself to move it."))
        self.i_del = QPushButton("Delete")
        self.i_del.clicked.connect(lambda _c=False: self.tab.delete_annot(self.cur_id))
        lay.insertWidget(3, self.i_del)
        return w

    def _page_table(self):
        w, f, lay = self._wrap("Table")
        lay.insertWidget(1, ui_kit.note("Click a cell and type.  Drag across cells, or click the strip beside a row or above a column, to pick more.  The + on a rule adds a row or a column; "
                                        "right-click for more.  Delete empties the picked cells; the grip at the corner moves the table.  Merge cells joins the picked cells into one, "
                                        "for a title row."))
        self.t_pick = QLabel("")
        self.t_pick.setStyleSheet("font-weight:600; color:#2a3447;")
        self.t_font = QComboBox()
        self.t_font.addItem("Default", "")
        for fam in QFontDatabase.families():
            self.t_font.addItem(fam, fam)
        ui_kit.tame_combo(self.t_font, 18)
        self.t_font.setToolTip("The font of the picked cells.  Default is the font of the sheet.")
        self.t_font.activated.connect(lambda _i: self.table_look(font=self.t_font.currentData() or None))
        self.t_size = QComboBox()
        self.t_size.setEditable(True)
        self.t_size.setMaximumWidth(70)
        for pt in IT.NOTE_SIZES:
            self.t_size.addItem(str(pt), float(pt))
        self.t_size.activated.connect(lambda _i: self.table_size_edited())
        self.t_size.lineEdit().editingFinished.connect(self.table_size_edited)
        self.t_size.setToolTip("The size of the text of the picked cells, in points.  With the whole table picked it is the size of the table.")
        top = QHBoxLayout()
        top.addWidget(self.t_font, 1)
        top.addWidget(self.t_size)
        self.t_bold, self.t_italic, self.t_under = QToolButton(), QToolButton(), QToolButton()
        for b_, text, key, tip in ((self.t_bold, "B", "bold", "Bold (Ctrl+B)"), (self.t_italic, "I", "italic", "Italic (Ctrl+I)"), (self.t_under, "U", "underline", "Underline (Ctrl+U)")):
            b_.setText(text)
            b_.setCheckable(True)
            b_.setAutoRaise(True)
            b_.setToolTip(tip)
            fnt = QFont(b_.font())
            fnt.setBold(key == "bold")
            fnt.setItalic(key == "italic")
            fnt.setUnderline(key == "underline")
            b_.setFont(fnt)
            b_.setMinimumWidth(28)
            b_.clicked.connect(lambda on, k=key: self.table_look(**{k: bool(on)}))
        self.t_color = ColorButton("A", TEXT_COLORS, "Automatic", "The colour of the text of the picked cells.")
        self.t_color.picked.connect(lambda hx: self.table_look(color=hx))
        self.t_fill = ColorButton("\u25a7", FILL_COLORS, "No fill", "The background of the picked cells (highlight).")
        self.t_fill.picked.connect(lambda hx: self.table_look(fill=hx))
        self.t_al = {}
        for key, label, tip in (("left", "Left", "Align the text of the picked cells to the left."), ("center", "Center", "Center the text of the picked cells."),
                                ("right", "Right", "Align the text of the picked cells to the right.")):
            b_ = QToolButton()
            b_.setText(label)
            b_.setCheckable(True)
            b_.setAutoRaise(True)
            b_.setToolTip(tip)
            b_.clicked.connect(lambda _on, k=key: self.table_look(align=k))
            self.t_al[key] = b_
        row = QHBoxLayout()
        row.setSpacing(2)
        for b_ in (self.t_bold, self.t_italic, self.t_under, self.t_color, self.t_fill):
            row.addWidget(b_)
        row.addStretch(1)
        row2 = QHBoxLayout()
        row2.setSpacing(2)
        for b_ in self.t_al.values():
            row2.addWidget(b_)
        row2.addStretch(1)
        self.t_merge, self.t_unmerge = QPushButton("Merge cells"), QPushButton("Unmerge cells")
        self.t_merge.setToolTip("Join the picked cells into one (a title row, say).  It shows the text and the look of the first cell; the text of the others is dropped (Ctrl+Z brings it back).")
        self.t_unmerge.setToolTip("Take the merged cells in the pick apart again.")
        self.t_merge.clicked.connect(lambda _c=False: self.table_merge(True))
        self.t_unmerge.clicked.connect(lambda _c=False: self.table_merge(False))
        row3 = QHBoxLayout()
        row3.setSpacing(4)
        row3.addWidget(self.t_merge)
        row3.addWidget(self.t_unmerge)
        row3.addStretch(1)
        f.addRow("Picked", self.t_pick)
        f.addRow(top)
        f.addRow(row)
        f.addRow(row2)
        f.addRow(row3)
        self.t_header = QCheckBox("First row is a header (heavier rule under it)")
        self.t_header.toggled.connect(lambda _on: self.table_header_edited())
        self.t_width = QDoubleSpinBox()
        self.t_width.setRange(0.0, IT.TABLE_MAX_COL)
        self.t_width.setDecimals(1)
        self.t_width.setSuffix(" mm")
        self.t_width.setSpecialValueText("Fit the text")
        self.t_width.setKeyboardTracking(False)
        self.t_width.setToolTip("The least width of the picked columns.  A column is never narrower than its text; 'Fit the text' makes it exactly as wide as its widest cell.")
        self.t_width.valueChanged.connect(lambda _v: self.table_width_edited())
        f.addRow("", self.t_header)
        f.addRow("Column width", self.t_width)
        self.t_del = QPushButton("Delete table")
        self.t_del.clicked.connect(lambda _c=False: self.tab.delete_annot(self.cur_id))
        lay.insertWidget(3, self.t_del)
        return w

    # ---- the tree
    cur_kind, cur_id = "none", None

    def rebuild(self):
        d = self.tab.d
        self.busy = True
        keep = ("view", self.tab.canvas.sel) if self.tab.canvas.sel else ("annot", self.tab.canvas.sel_annot) if self.tab.canvas.sel_annot else (self.cur_kind, self.cur_id)
        self.tree.clear()
        w, h = d.sheet_dims()
        root = QTreeWidgetItem([f"Sheet1   {S.size(d.sheet['size'])[1].split('  ')[0]}, {'landscape' if d.sheet['landscape'] else 'portrait'}"])
        root.setIcon(0, I.icon("dr_sheet", 18))
        root.setData(0, Qt.ItemDataRole.UserRole, ("sheet", None))
        self.tree.addTopLevelItem(root)
        mroot = QTreeWidgetItem(root, ["Models"])
        mroot.setIcon(0, I.icon("dr_part", 18))
        mroot.setData(0, Qt.ItemDataRole.UserRole, ("folder", None))
        for m in d.models:
            it = QTreeWidgetItem(mroot, [m["name"]])
            it.setIcon(0, I.icon("dr_assembly" if m["kind"] == "assembly" else "dr_part", 18))
            it.setData(0, Qt.ItemDataRole.UserRole, ("model", m["id"]))
        vroot = QTreeWidgetItem(root, ["Views"])
        vroot.setIcon(0, I.icon("dr_view", 18))
        vroot.setData(0, Qt.ItemDataRole.UserRole, ("folder", None))
        items, aitems = {}, {}

        def add(v, parent):
            turned = M.TURN_TEXT[int(v.get("turn", 0)) % 4]
            if v["kind"] == "detail":
                try:
                    of = d.view(v["of"])["name"]
                except M.DrawingError:
                    of = "-"
                it = QTreeWidgetItem(parent, [f"{v['name']}   of {of}, {M.scale_text(v['scale'])}"])
                it.setIcon(0, I.icon("dr_detail", 18))
            else:
                it = QTreeWidgetItem(parent, [f"{v['name']}   {v['orient']}, {M.scale_text(v['scale'])}" + (f", {turned}" if turned else "")])
                it.setIcon(0, I.icon(I.ORIENT_ICON.get(v["orient"], "dr_view"), 18))
            it.setData(0, Qt.ItemDataRole.UserRole, ("view", v["id"]))
            items[v["id"]] = it
            for a in d.view_items(v["id"]):
                at = QTreeWidgetItem(it, [annot_text(a, self.tab.canvas.r.text_of)])
                at.setIcon(0, I.icon(annot_icon(a), 18))
                at.setData(0, Qt.ItemDataRole.UserRole, ("annot", a["id"]))
                aitems[a["id"]] = at
        for v in d.views:
            add(v, vroot)                                          # (a view projected from another is a view of its own: no nesting)
        for title, icon, recs in (("Notes", "dr_note", d.notes), ("Tables", "dr_table", d.tables), ("Drawn on the sheet", "dr_draw_line", d.lines)):
            if not recs:
                continue
            folder = QTreeWidgetItem(root, [title])
            folder.setIcon(0, I.icon(icon, 18))
            folder.setData(0, Qt.ItemDataRole.UserRole, ("folder", None))
            for a in recs:
                at = QTreeWidgetItem(folder, [annot_text(a, self.tab.canvas.r.text_of)])
                at.setIcon(0, I.icon(annot_icon(a), 18))
                at.setData(0, Qt.ItemDataRole.UserRole, ("annot", a["id"]))
                aitems[a["id"]] = at
        self.tree.expandAll()
        target = None
        if keep[0] == "view" and keep[1] in items:
            target = items[keep[1]]
        elif keep[0] == "annot" and keep[1] in aitems:
            target = aitems[keep[1]]
        elif keep[0] == "model":
            target = next((mroot.child(i) for i in range(mroot.childCount()) if mroot.child(i).data(0, Qt.ItemDataRole.UserRole)[1] == keep[1]), None)
        elif keep[0] == "sheet":
            target = root
        self.items, self.aitems = items, aitems
        if target is not None:
            self.tree.setCurrentItem(target)
            self.cur_kind, self.cur_id = keep
        else:
            self.tree.setCurrentItem(None)
            self.cur_kind, self.cur_id = "none", None
        self.busy = False
        self.show_details()

    def tree_selected(self, cur, _prev):
        if self.busy:
            return
        kind, ident = cur.data(0, Qt.ItemDataRole.UserRole) if cur is not None else ("none", None)
        self.cur_kind, self.cur_id = kind, ident
        if kind == "view":
            self.tab.canvas.set_selected(ident, emit=False)
        elif kind == "annot":
            self.tab.canvas.set_selected_annot(ident, emit=False)
        else:
            self.tab.canvas.set_selected(None, emit=False)
            self.tab.canvas.set_selected_annot(None, emit=False)
        self.show_details()

    def select_view(self, vid):
        """The sheet selected a view (or none): the tree follows."""
        if self.busy:
            return
        it = getattr(self, "items", {}).get(vid) if vid else None
        self.busy = True
        if it is not None:
            self.tree.setCurrentItem(it)
            self.cur_kind, self.cur_id = "view", vid
        else:
            if self.cur_kind == "view":
                self.tree.setCurrentItem(None)
                self.cur_kind, self.cur_id = "none", None
        self.busy = False
        self.show_details()

    def select_annot(self, aid):
        """The sheet selected a dimension / mark (or none): the tree follows."""
        if self.busy:
            return
        it = getattr(self, "aitems", {}).get(aid) if aid else None
        self.busy = True
        if it is not None:
            self.tree.setCurrentItem(it)
            self.cur_kind, self.cur_id = "annot", aid
        elif self.cur_kind == "annot":
            self.tree.setCurrentItem(None)
            self.cur_kind, self.cur_id = "none", None
        self.busy = False
        self.show_details()

    def set_orient_item(self, orient):
        """The orientation box shows the standard orientation of the view; a view that looks along none of them (one projected from an Isometric view) shows "Custom" as a last item
        that is there only while it is selected."""
        n = len(P.ORIENTATIONS)
        while self.v_orient.count() > n:
            self.v_orient.removeItem(self.v_orient.count() - 1)
        if orient not in P.ORIENTATIONS:
            self.v_orient.addItem(I.icon("dr_view", 18), M.CUSTOM, M.CUSTOM)
        self.v_orient.setCurrentIndex(max(0, self.v_orient.findData(orient)))

    def show_details(self):
        d = self.tab.d
        k = self.cur_kind
        self.busy = True
        try:
            if k == "sheet":
                self.sh_size.setCurrentIndex(max(0, self.sh_size.findData(d.sheet["size"])))
                self.sh_land.setCurrentIndex(0 if d.sheet["landscape"] else 1)
                self.sh_proj.setCurrentIndex(1 if d.sheet["first_angle"] else 0)
                self.sh_dec.setCurrentIndex(max(0, self.sh_dec.findData(d.decimals)))
                self.sh_units.setChecked(bool(d.show_units))
                self.details.setCurrentIndex(1)
            elif k == "model":
                m = d.model(self.cur_id)
                self.m_name.setText(m["name"])
                self.m_kind.setText("Assembly" if m["kind"] == "assembly" else "Part")
                self.m_src.setText(self.tab.source_text(m))
                n = len([v for v in d.views if v["model"] == m["id"]])
                self.m_views.setText(f"{n} view{'s' if n != 1 else ''}")
                self.m_remove.setVisible(not self.tab.models_from_wires)
                self.details.setCurrentIndex(2)
            elif k == "view":
                v = d.view(self.cur_id)
                self.v_name.setText(v["name"])
                self.v_model.setText(d.model(v["model"])["name"])
                self.set_orient_item(v["orient"])
                tt = M.TURN_TEXT[int(v.get("turn", 0)) % 4]
                self.v_turn.setText(f"This view is {tt}." if tt else "")
                self.v_turn.setVisible(bool(tt))
                self.v_turn_l.setEnabled(v["kind"] == "model")
                self.v_turn_r.setEnabled(v["kind"] == "model")
                self.v_style.setCurrentIndex(max(0, self.v_style.findData(v["style"])))
                self.v_scale.setCurrentText(M.scale_text(v["scale"]))
                is_det = v["kind"] == "detail"
                for wdg in (self.v_det_of, self.v_det_letter, self.v_det_r):
                    self.v_form.setRowVisible(wdg, is_det)
                self.v_orient.setEnabled(not is_det)               # (a detail looks the way its parent looks)
                if is_det:
                    self.v_det_of.setText(d.view(v["of"])["name"])
                    self.v_det_letter.setText(v["letter"])
                    self.v_det_r.setValue(v["region"]["r"])
                w_vis, w_hid = d.weights(v)
                self.v_wvis.setValue(w_vis)
                self.v_whid.setValue(w_hid)
                self.details.setCurrentIndex(3)
            elif k == "annot" and d.annot(self.cur_id).get("type") == "note":
                a = d.annot(self.cur_id)
                if self.n_text.toPlainText() != a["text"]:
                    self.n_text.setPlainText(a["text"])
                self.n_size.setEditText(A.number_text(a.get("size", IT.NOTE_SIZE), 2))
                self.n_leader.setCurrentIndex(max(0, self.n_leader.findData((a.get("leader") or {}).get("kind"))))
                pat = a.get("pattern")
                self.n_pat.setText("none" if not pat else IT.pattern_text(pat))
                self.n_pat_edit.setText("Edit pattern..." if pat else "Repeat...")
                self.n_pat_off.setVisible(bool(pat))
                self.details.setCurrentIndex(5)
            elif k == "annot" and d.annot(self.cur_id).get("type") == "balloon":
                a = d.annot(self.cur_id)
                self.bl_text.setText(a["text"])
                try:
                    self.bl_view.setText(d.view(a["view"])["name"])
                except M.DrawingError:
                    self.bl_view.setText("-")
                self.details.setCurrentIndex(6)
            elif k == "annot" and d.annot(self.cur_id).get("type") == "table":
                self.show_table(d.annot(self.cur_id))
                self.details.setCurrentIndex(8)
            elif k == "annot" and d.annot(self.cur_id).get("type") in IT.DRAW_TYPES:
                a = d.annot(self.cur_id)
                self.i_type.setText(ANNOT_LABEL[a["type"]])
                self.i_size.setText(IT.describe(a))
                self.details.setCurrentIndex(7)
            elif k == "annot":
                a = d.annot(self.cur_id)
                self.a_type.setText(annot_label(a))
                is_dim = a["type"] in A.DIM_KINDS
                self.a_value.setText(self.tab.canvas.r.text_of(a) if is_dim else "-")
                self.a_value.setEnabled(is_dim)
                over = is_dim and bool(str(a.get("text") or "").strip())
                self.a_ovr.setVisible(over)
                if over:
                    self.a_meas.setText("Measured  " + self.tab.dim_measure(a, a.get("dec")))
                self.a_dec.setEnabled(is_dim)
                self.a_dec.setItemText(0, f"Document setting ({dec_label(d.decimals)})")
                self.a_dec.setCurrentIndex(max(0, self.a_dec.findData(a.get("dec"))))
                self.a_view.setText(d.view(a["view"])["name"])
                self.a_state.setText("Its geometry is not in the model any more.  Delete it, or change the model back." if a.get("lost") else "")
                self.a_state.setStyleSheet("color:#c0392b;")
                self.show_nearest(a)
                self.details.setCurrentIndex(4)
            else:
                self.details.setCurrentIndex(0)
        except M.DrawingError:
            self.details.setCurrentIndex(0)
        self.busy = False

    # ---- Nearest: the fractions of an inch around a length
    def show_nearest(self, a):
        """Fill the Nearest section of the dimension `a`: linear, diameter and radius have it, an angle has none.  It rounds what the MODEL measures, not what the dimension says
        (a text typed over the number changes nothing here)."""
        if a["type"] == "angle" or a["type"] not in A.DIM_KINDS:
            self.a_near.hide()
            return
        try:
            res = F.nearest(A.value(a), self.frac_step, self.tab.canvas.r.to_disp, program_length_unit())
        except (KeyError, ValueError, IndexError, ZeroDivisionError, TypeError):
            self.a_near.hide()
            return
        typed = bool(str(a.get("text") or "").strip())
        est = F.clean_est(a.get("est"))
        self.a_near.show_result(res, est, A.est_text(a) or "", not typed, "This dimension has text typed over it.  Press Reset to measured first." if typed else "",
                                F.clean_frac(a.get("frac")), A.fraction_text(a) or "")
        self.a_near.show()

    def fraction_replace(self, side):
        """Replace was pressed on the Lower or the Upper fraction: the dimension says it, with a ~ in front, in the step that is picked now (kept with the dimension).  On the Exact row
        it says the fraction it is on, with no ~ (it is not an estimate)."""
        if self.busy or self.cur_kind != "annot":
            return
        if side == "exact":
            self.tab.set_dim(self.cur_id, frac={"step": self.frac_step})
        else:
            self.tab.set_dim(self.cur_id, est={"step": self.frac_step, "side": side})
        self.show_details()

    def fraction_restore(self):
        """Restore: the dimension says what it measures again (the estimate or the fraction goes)."""
        if self.busy or self.cur_kind != "annot":
            return
        self.tab.set_dim(self.cur_id, est=None, frac=None)
        self.show_details()

    def fraction_step_chosen(self, step):
        """1/8, 1/16 or 1/32 was picked: kept for the next dimension, and this one is worked out again."""
        self.frac_step = int(step)
        F.save_step(self.frac_step)
        if self.cur_kind == "annot":
            try:
                self.show_nearest(self.tab.d.annot(self.cur_id))
            except M.DrawingError:
                pass

    def watch_units(self):
        """The units of the program changed (File > Units): the numbers of the Nearest section are written again (the fractions stay)."""
        try:
            import unitctl
        except ImportError:
            return
        me = weakref.ref(self)

        def changed(*_a):
            p = me()
            if p is None:
                unitctl.off_change(changed)
                return
            try:
                p.units_changed()
            except RuntimeError:                                   # (the panel is gone)
                unitctl.off_change(changed)
        self._unit_fn = changed
        unitctl.on_change(changed)

    def units_changed(self):
        if self.cur_kind == "annot":
            try:
                self.show_nearest(self.tab.d.annot(self.cur_id))
            except M.DrawingError:
                pass

    # ---- edits
    def decimals_edited(self):
        if self.busy:
            return
        self.tab.set_decimals(self.sh_dec.currentData())

    def units_shown_edited(self):
        if self.busy:
            return
        self.tab.set_show_units(self.sh_units.isChecked())

    def dim_text_edited(self):
        """The text of the dimension was typed over (or made the measurement again by typing it): the box says what it says."""
        if self.busy or self.cur_kind != "annot":
            return
        try:
            a = self.tab.d.annot(self.cur_id)
        except M.DrawingError:
            return
        t = self.a_value.text().strip()
        meas = self.tab.dim_measure(a, a.get("dec"))
        if (a.get("est") or a.get("frac")) and t == self.tab.canvas.r.text_of(a):      # (the box was left as it was: the estimate or fraction stays, it is not frozen as typed text)
            return
        self.tab.set_dim(self.cur_id, text=None if t in ("", meas) else t)
        self.show_details()                                        # (an empty box, or what it measures, is nothing to change: the box says what the dimension says again)

    def dim_decimals_edited(self):
        if self.busy or self.cur_kind != "annot":
            return
        self.tab.set_dim(self.cur_id, dec=self.a_dec.currentData())

    def sheet_edited(self):
        if self.busy:
            return
        self.tab.set_sheet(self.sh_size.currentData(), self.sh_land.currentData(), self.sh_proj.currentData())

    def note_edited(self):
        if self.busy or self.cur_kind != "annot":
            return
        try:
            size = float(self.n_size.currentText().replace(",", "."))
        except ValueError:
            size = None
        self.tab.set_note(self.cur_id, self.n_text.toPlainText(), size, self.n_leader.currentData())

    def balloon_edited(self):
        if self.busy or self.cur_kind != "annot":
            return
        self.tab.set_balloon_text(self.cur_id, self.bl_text.text())

    # ---- a table's Details: how the picked cells look (the cells themselves are typed on the sheet)
    def show_table(self, t):
        """The tools of the Details show what the picked cells look like (the table is edited on the sheet, see dr_tabledit)."""
        self.t_header.setChecked(bool(t.get("header")))
        self.table_toolbar_state()

    def table_now(self):
        """The table the Details show, None when it is not one."""
        if self.cur_kind != "annot":
            return None
        try:
            t = self.tab.d.annot(self.cur_id)
        except M.DrawingError:
            return None
        return t if t.get("type") == "table" else None

    def table_editor(self):
        """The canvas's table editor, when it is working in the table the Details show."""
        t = self.table_now()
        te = self.tab.canvas.te
        return te if t is not None and te.tid == t["id"] else None

    def table_toolbar_state(self):
        """The buttons show what the picked cells look like (mixed: nothing is shown as set)."""
        te = self.table_editor()
        if te is None:
            self.t_merge.setEnabled(False)
            self.t_unmerge.setEnabled(False)
            return
        self.t_merge.setEnabled(te.can_merge())
        self.t_unmerge.setEnabled(te.can_unmerge())
        st = te.format_state()
        if st is None:
            return
        was = self.busy
        self.busy = True
        try:
            self.t_pick.setText(te.describe())
            if st["font"] is None:
                self.t_font.setCurrentIndex(-1)
            else:
                i = self.t_font.findData(st["font"])
                if i < 0:                                                      # a font this computer does not have: still shown, as it is in the file
                    self.t_font.addItem(st["font"], st["font"])
                    i = self.t_font.count() - 1
                self.t_font.setCurrentIndex(i)
            self.t_size.setEditText("" if st["size"] is None else A.number_text(st["size"], 2))
            for b_, k in ((self.t_bold, "bold"), (self.t_italic, "italic"), (self.t_under, "underline")):
                b_.setChecked(bool(st[k]))
            self.t_color.set_color(st["color"])
            self.t_fill.set_color(st["fill"])
            for k, b_ in self.t_al.items():
                b_.setChecked(st["align"] == k)
            t = te.table()
            cols = te.columns()
            ws = {float(t["widths"][c]) for c in cols}
            self.t_width.setValue(ws.pop() if len(ws) == 1 else 0.0)
        finally:
            self.busy = was

    def table_state_changed(self):
        """What is picked on the sheet (or what the picked cells look like) changed."""
        if self.busy or self.table_editor() is None:
            return
        self.table_toolbar_state()

    def table_look(self, **style):
        """A tool of the Details: the looks of the picked cells."""
        te = self.table_editor()
        if self.busy or te is None:
            return
        te.apply_format(**style)
        self.table_toolbar_state()

    def table_merge(self, join):
        """Merge cells / Unmerge cells: the picked cells joined into one, or the merged cells among them taken apart."""
        te = self.table_editor()
        if self.busy or te is None:
            return
        (te.merge if join else te.unmerge)()
        self.table_toolbar_state()

    def table_size_edited(self):
        if self.busy:
            return
        try:
            size = float(self.t_size.currentText().replace(",", "."))
        except ValueError:
            self.table_toolbar_state()
            return
        self.table_look(size=size)

    def table_header_edited(self):
        if self.busy:
            return
        t = self.table_now()
        if t is not None:
            self.tab.set_table(t["id"], None, self.t_header.isChecked())

    def table_width_edited(self):
        te = self.table_editor()
        if self.busy or te is None:
            return
        te.apply_width(self.t_width.value())

    def view_renamed(self):
        if self.busy or self.cur_kind != "view":
            return
        self.tab.rename_view(self.cur_id, self.v_name.text())

    def scale_edited(self):
        if self.busy or self.cur_kind != "view":
            return
        self.tab.set_view_scale(self.cur_id, self.v_scale.currentText())

    def detail_letter_edited(self):
        if self.busy or self.cur_kind != "view":
            return
        self.tab.set_detail(self.cur_id, letter=self.v_det_letter.text())

    def detail_radius_edited(self):
        if self.busy or self.cur_kind != "view":
            return
        self.tab.set_detail(self.cur_id, radius=self.v_det_r.value())

    def weights_edited(self, everywhere=False):
        if self.busy or self.cur_kind != "view":
            return
        if everywhere:
            self.tab.set_view_weights(self.cur_id, self.v_wvis.value(), self.v_whid.value(), everywhere=True)
        else:
            self.tab.set_view_weights(self.cur_id, self.v_wvis.value(), self.v_whid.value())
