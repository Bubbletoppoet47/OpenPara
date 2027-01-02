"""
pm_app.py - a small parametric modeller with a SolidWorks-style workflow.

  * FeatureManager tree on the left: Origin planes, Sketches, Boss-Extrude, Cut-Extrude, Fillet, Chamfer, in build order.
    Errors turn a feature red, later features are greyed (not built), a rollback bar steps back in the history.
  * Pick a plane in the tree or a face in the view, press Sketch, edit the sketch in the Properties panel, press Boss / Cut.
  * Every number is an expression ("W/2 + 3") that can use the Globals (Equations) table; change a global and the part rebuilds.
  * Fillet / Chamfer: press the button, click the edges in the view.
Run:  python pm_app.py [file.gpd]        needs: pip install build123d pyvista pyvistaqt PyQt6
"""
import math
import os
import sys
import traceback

import numpy as np
from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtGui import QAction, QBrush, QColor, QKeySequence
from PyQt6.QtWidgets import (QAbstractItemView, QScrollArea, QWidgetAction, QApplication, QFrame, QTabWidget, QToolButton, QCheckBox, QComboBox, QDockWidget, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QListWidget,
                             QInputDialog, QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QToolBar,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import diag
import paths
import ext
import ui_kit
import pm_model as pm
import settings
import unitctl
import suggest
import sketch_tables
import evaluate
import config_panels
import material_look
import sketch_edit
import sketch_offset_ui
import sketch_text_ui
import sketch_pattern_ui
import sketch_rel_ui
import icons
import icon_set
import nav
import navpivot
import mini_tree
import part_refgeo
import part_flatten
import part_weld
import part_preview
import part_repeat
import part_section
import planetag
import motionlines
import outlines
import pixelpick
import view3d
import viewpick

try:
    import pyvista as pv
    from pyvistaqt import QtInteractor
except Exception as _ex:                                   # the window still opens; the view says what is missing
    pv, QtInteractor = None, None
    VIEW_ERROR = f"{type(_ex).__name__}: {_ex}"
else:
    VIEW_ERROR = None

SKETCH_COL, SKETCH_SEL = (0.95, 0.55, 0.05), (0.1, 0.45, 1.0)
# the part colour, the fill of a selected face and the orange of an outline are settings (File > Settings > 3D View): view3d.part_rgb() and so on


add_face_highlight = part_refgeo.add_face_highlight
PLANE_COL = {"Front": (0.35, 0.60, 0.95), "Top": (0.45, 0.80, 0.45), "Right": (0.90, 0.55, 0.40)}
LIVE_MS = 220                                           # a number typed in a feature's panel is applied (and previewed) this long after the last key

ICON_MENUS = ("Tools",)                                 # the drop-down buttons whose entries carry a small icon
ICON = {"sketch": "✎", "extrude": "▣", "cut": "▢", "fillet": "◜", "chamfer": "◿",
        "revolve": "◔", "revolve_cut": "◒", "partgen": "⚙", "imported": "⇩", "sweep": "⥁", "sweep_cut": "⥀", "loft": "⏢", "loft_cut": "⏥", "pattern": "☷", "mirror": "⧓", "refplane": "▱", "refaxis": "⁞", "refpoint": "·", "flatten": "▭", "weld": "≋"}


class MainWindow(view3d.FitWhenSized, QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.doc = pm.Document()
        self.path = None
        self.undo, self.redo = [], []
        self.sel = None                  # selected feature id
        self.sel_plane = None            # "Front" | "Top" | "Right"
        self.sel_face = None             # {"ref": face ref (None for a curved face), "index": face index in the shown solid}
        self.sel_edges = []              # edge refs picked in the view (Shift adds); Fillet / Chamfer / Convert Entities use them
        self.nav = None
        self.mass_units = "Metric (mm, g)"
        self.measure_unit = unitctl.length_unit()
        self.measuring = False
        self.meas_items, self.meas_segs, self.meas_sig = [], [], None
        self.measure_panel = self.mass_dialog = self.section_dialog = None
        qs = paths.qsettings()
        self.vis = {k: qs.value("show_" + k, "1") in ("1", 1, True, "true") for k in ("planes", "origin", "refgeo", "sketches", "dims", "edges")}
        self.plane_show = {"Front": True, "Top": True, "Right": True}
        self.show_origin_item = True
        self.rg_edit = None              # reference plane / axis feature whose references are being picked
        self.actor_refs = {}
        self.edge_polys = []             # outline polylines of the edges in the view (for picking)
        self.busy = False
        self.cam = None
        self.actor_part = None
        self.actor_planes, self.actor_plane_edges = {}, {}
        self.setWindowTitle("Parametric Modeller")
        self.resize(1300, 800)
        self.build_ui()
        if path and os.path.exists(path):
            self.open_file(path)
        else:
            self.demo()
        self.update_all(fit=True)
        self.saved_json = self.doc.to_json()

    def title(self):
        return os.path.basename(self.path) if self.path else getattr(self, "tab_name", None) or "Part1"

    def is_dirty(self):
        return self.doc.to_json() != getattr(self, "saved_json", None)

    # ---- the recovery copy and AutoSave (recovery_keeper.py, autosave.py): cheap questions that never change the document
    rec_ver = 0                          # +1 at every edit / undo / rebuild: "something may have changed" without writing the document out to find out

    def rec_stamp(self):
        return self.rec_ver

    def rec_dump(self):
        """(file extension, the part file's text) of the part as it is now, for the recovery copy.  No rebuild, no change to the tab."""
        return ".gpd", self.doc.to_json(compact=True).encode("utf-8")

    def autosave_busy(self):
        """True while saving the file would first rebuild the whole part (edits made inside a sketch are not built yet): AutoSave waits for the sketch to be left."""
        return bool(self.stale)

    # ------------------------------------------------------------------ window
    def build_ui(self):
        # (the File / Edit / View menus live in the program window, gpd_app.py)
        self.flip_act = QAction("Zoom: wheel toward you = in", self)
        self.flip_act.setCheckable(True)
        self.flip_act.setChecked(True)
        self.flip_act.setToolTip("Untick to reverse the mouse-wheel zoom direction")
        self.flip_act.toggled.connect(lambda on: self.nav.flip_zoom(not on) if self.nav is not None else None)
        # ---- the ribbon: Features / Sketch tabs of big buttons, greyed ones are not built yet
        self.page_lead = ui_kit.BLOCK_W                      # the pages leave room at the left for the fixed block (BLK-1)
        self.ribbon = ui_kit.BlockRibbon()
        self.ribbon.setFixedHeight(104)
        self.ribbon.setDocumentMode(True)
        self.ribbon.setTabPosition(QTabWidget.TabPosition.South)
        self.act = {}
        self.menu_btns = {}
        self.ribbon.addTab(self.ribbon_page([
            ("extrude", "▣", "Extruded\nBoss/Base", "Add material from a sketch", lambda: self.command("extrude")),
            ("revolve", "◔", "Revolved\nBoss/Base", "Spin a sketch around an axis to add material", lambda: self.command("revolve")),
            ("sweep", "⥁", "Swept\nBoss/Base", "Slide a profile sketch along a path sketch to add material", lambda: self.command("sweep")),
            ("loft", "⏢", "Lofted\nBoss/Base", "Blend two or more section sketches into a solid", lambda: self.command("loft")),
            "|",
            ("cut", "▢", "Extruded\nCut", "Remove material with a sketch", lambda: self.command("cut")),
            ("revolve_cut", "◒", "Revolved\nCut", "Spin a sketch around an axis to remove material", lambda: self.command("revolve_cut")),
            ("sweep_cut", "⥀", "Swept\nCut", "Slide a profile sketch along a path sketch to remove material", lambda: self.command("sweep_cut")),
            ("loft_cut", "⏥", "Lofted\nCut", "Blend section sketches into a shape and remove it", lambda: self.command("loft_cut")),
            "|",
            ("fillet", "◜", "Fillet", "Round edges: press, then click edges", lambda: self.command("fillet")),
            ("chamfer", "◿", "Chamfer", "Bevel edges: press, then click edges", lambda: self.command("chamfer")),
            ("menu_cmd", "☷", "Linear\nPattern", "Repeat features in a line or around an axis", [
                ("Linear Pattern", lambda: self.command("pattern_linear")), ("Circular Pattern", lambda: self.command("pattern_circular"))]),
            ("mirror", "⧓", "Mirror", "Mirror features about a plane or a flat face", lambda: self.command("mirror")),
            "|",
            ("menu_cmd", "▱", "Reference\nGeometry", "Planes, axes and points to sketch on, mirror about or mate to", [
                ("Plane", lambda: self.command("refplane")), ("Axis", lambda: self.command("refaxis")), ("Point", lambda: self.command("refpoint"))]),
            "|",
            ("menu_cmd", "🛠", "Tools", "Part Generator (gears and other parts from a few parameters), Flat Pattern (lay a sheet-metal part flat), Text (letters in the open sketch) and Weld (a rippled bead along an edge)", [
                ("Part Generator", lambda: self.command("partgen")), ("Flat Pattern", lambda: self.command("flatten")), ("Text", lambda: self.command("text")),
                ("Weld", lambda: self.command("weld"))]),
        ]), "Part Features")
        T = lambda name: (lambda: self.set_tool(name))
        self.menu_btns = {}
        self.ribbon.addTab(self.ribbon_page([
            ("sketch", "✎", "Sketch", "Start a sketch on the selected plane or face", lambda: self.command("sketch")),
            ("exit", "✔", "Exit\nSketch", "Leave the sketch (Esc with the Select tool also leaves it)", lambda: self.leave_sketch()),
            ("normal", "⊡", "Normal To", "Turn the view to face the sketch plane", lambda: self.ed.normal_to() if self.ed.active else None),
            "|",
            ("menu", "➤", "Select", "Select: click to pick (Shift adds, drag a point to move it, drag on empty space for a box) - or Box Select, where every drag is a box", [
                ("Select", "select"), ("Box Select", "box_select")]),
            ("menu", "╱", "Line", "Line: click points, each click continues the chain (double-click or Esc ends it)", [
                ("Line", "line"), ("Centerline", "centerline"), ("Midpoint Line", "midline")]),
            ("menu", "▭", "Rectangle", "Rectangles", [
                ("Corner Rectangle", "rect_corner"), ("Center Rectangle", "rect_center"), ("3 Point Corner Rectangle", "rect_3pt"),
                ("3 Point Center Rectangle", "rect_3pt_center"), ("Parallelogram", "parallelogram")]),
            ("menu", "◯", "Circle", "Circles", [("Circle", "circle"), ("Perimeter Circle", "circle_3pt")]),
            ("menu", "⌒", "Arc", "Arcs", [("Centerpoint Arc", "arc_center"), ("Tangent Arc", "arc_tangent"), ("3 Point Arc", "arc_3pt")]),
            ("menu", "⬭", "Slot", "Slots", [("Straight Slot", "slot_straight"), ("Centerpoint Straight Slot", "slot_center"),
                                         ("Centerpoint Arc Slot", "slot_arc_center"), ("3 Point Arc Slot", "slot_arc_3pt")]),
            ("tool_spline", "∿", "Spline", "Click points the curve passes through; double-click the last one to finish (click the first point again to close it)", T("spline")),
            ("tool_polygon", "⬡", "Polygon", "Click the centre, then a corner (asks for the number of sides)", T("polygon")),
            ("tool_point", "•", "Point", "Click to place a point", T("point")),
            "|",
            ("tool_fillet", "◜", "Sketch\nFillet", "Round a corner where two lines meet: click the corner", T("fillet")),
            ("tool_trim", "✂", "Trim\nEntities", "Click the piece of a line, arc or circle to cut away", T("trim")),
            ("tool_offset", "⧉", "Offset\nEntities", "Open the Offset Entities panel: click the lines, arcs or circles (or select them first), set the distance, press OK. The offset stays held to the originals.", lambda: self.ed.command_offset()),
            (None, "⧓", "Mirror\nEntities", "Select entities, press, then click the line to mirror about", lambda: self.ed.command_mirror() and self.sync_tool()),
            ("menu_cmd", "⁝⁝", "Sketch\nPattern", "Copy the selection", [
                ("Linear Sketch Pattern", lambda: self.ed.command_linear()), ("Circular Sketch Pattern", lambda: self.ed.command_circular())]),
            (None, "✥", "Move\nEntities", "Select entities first, then enter how far", lambda: self.ed.command_move()),
            (None, "┄", "Construction", "Make the selected lines / arcs / circles construction geometry (or normal again)", lambda: self.ed.command_construction()),
            (None, "⤓", "Convert\nEntities", "Copy the edges of the part that lie in this plane into the sketch", lambda: self.ed.command_convert()),
            "|",
            ("panel_rel", "⟂", "Add\nRelation", "Open the Add Relation panel: choose the relation, click what it applies to, press OK", lambda: self.relation_panel("rel")),
            ("panel_dim", "↔", "Dimension", "Open the Dimension panel: choose the type, click the items, type the value, press OK", lambda: self.relation_panel("dim")),
        ]), "Sketch")
        self.ribbon.addTab(self.ribbon_page([
            ("mass", "⚖", "Mass\nProperties", "Mass, volume, center of mass and moments of inertia", lambda: self.mass_open()),
            ("section", "◫", "Section\nProperties", "Area, centroid and area moments of inertia of a cut through the part: the Front, Top or Right plane, a reference plane, or a flat face you click", lambda: self.section_open()),
            ("measure", "↔", "Measure", "Measure points, edges and faces: click one or two items in the view", lambda: self.measure_toggle()),
        ]), "Evaluate")
        self.quick_block = ui_kit.QuickBlock(self)
        self.ribbon.set_block(self.quick_block)
        self.ribbon.setCurrentIndex(0)
        # ---- the left panel: FeatureManager / PropertyManager / Equations
        self.left = QTabWidget()
        self.axis_pick = False
        self.face_pick = None
        self.face_pick_off = set()
        self.left.currentChanged.connect(lambda _i: self.draw() if getattr(self, "plotter", None) is not None and not self.busy else None)
        self.left.setTabPosition(QTabWidget.TabPosition.North)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(18)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.tree_menu)
        self.tree.currentItemChanged.connect(self.tree_selected)
        self.tree.itemChanged.connect(self.tree_check)
        self.tree.itemDoubleClicked.connect(self.tree_double)
        self.left.setIconSize(QSize(26, 26))
        self.left.addTab(self.tree, icons.icon("tab tree", 26), "")
        self.left.setTabToolTip(0, "Part tree")
        pmw = QWidget()
        pml = QVBoxLayout(pmw)
        pml.setContentsMargins(6, 6, 6, 6)
        head = QHBoxLayout()
        self.b_ok = QPushButton("✔ OK")
        self.b_ok.clicked.connect(self.pm_ok)
        self.b_cancel = QPushButton("✖ Cancel")
        self.b_cancel.clicked.connect(self.pm_cancel)
        head.addWidget(self.b_ok)
        head.addWidget(self.b_cancel)
        head.addStretch(1)
        pml.addLayout(head)
        self.props_title = QLabel("")
        self.props_title.setStyleSheet("font-weight:bold; font-size:13px; padding:4px 0;")
        pml.addWidget(self.props_title)
        self.props = QWidget()
        self.props_lay = QVBoxLayout(self.props)
        self.props_lay.setContentsMargins(0, 0, 0, 0)
        self.props_scroll = QScrollArea()             # a tall panel (the Part Generator's, a long list of boxes) scrolls here; without this it set the minimum height of the whole window,
        self.props_scroll.setWidgetResizable(True)    # the window grew past a laptop screen and its tab bar (at the bottom) was off the screen
        self.props_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.props_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.props_scroll.setWidget(self.props)
        pml.addWidget(self.props_scroll, 1)
        self.left.addTab(pmw, icons.icon("tab properties", 26), "")
        self.left.setTabToolTip(1, "Properties")
        gw = QWidget()
        gl = QVBoxLayout(gw)
        gl.setContentsMargins(6, 6, 6, 6)
        gl.addWidget(QLabel("Equations (global variables). Use the names in any number field."))
        self.gtab = QTableWidget(0, 4)
        self.gtab.setHorizontalHeaderLabels(["Name", "Equation", "Value", "Type"])
        self.gtab.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.gtab.itemChanged.connect(self.global_edited)
        self.gtab.setItemDelegateForColumn(1, suggest.SuggestDelegate(self.suggest_names, self.gtab))
        gl.addWidget(self.gtab)
        row = QHBoxLayout()
        b = QPushButton("+ Add")
        b.clicked.connect(self.global_add)
        row.addWidget(b)
        b = QPushButton("Delete")
        b.clicked.connect(self.global_del)
        row.addWidget(b)
        gl.addLayout(row)
        self.eq_dialog = QDialog(self)                      # the Equations folder of the tree opens this
        self.eq_dialog.setWindowTitle("Equations")
        self.eq_dialog.setWindowFlag(Qt.WindowType.Tool, True)
        self.eq_dialog.resize(420, 360)
        QVBoxLayout(self.eq_dialog).addWidget(gw)
        self.cfg_panel = config_panels.ConfigPanel(self, "part")
        self.left.addTab(self.cfg_panel, icons.icon("tab configurations", 26), "")
        self.left.setTabToolTip(2, "Configurations")
        self.disp_panel = config_panels.DisplayPanel(self)
        self.left.addTab(self.disp_panel, icons.icon("tab display", 26), "")
        self.left.setTabToolTip(3, "Display")
        self.left.setMinimumWidth(340)
        self.left.setMaximumWidth(460)
        # ---- the view
        view = QWidget()
        vl = QVBoxLayout(view)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)
        vl.addWidget(self.ribbon)
        bar = QWidget()
        bar.setObjectName("showbar")
        bar.setStyleSheet("#showbar{background:#cfd9ea; border:none;}")      # same blue as the top of the 3D view, so the button floats in it
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(6, 3, 6, 0)
        bl.addStretch(1)
        sb = QToolButton()
        sb.setText("Show  ▾")
        sb.setToolTip("Choose what is drawn in the view (tick as many as you like; click elsewhere to close)")
        sb.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        sb.setStyleSheet("QToolButton{background:rgba(255,255,255,170); border:1px solid #8fa6c8; border-radius:9px; padding:2px 14px; color:#1d2a44;}"
                         "QToolButton:hover{background:rgba(255,255,255,240);} QToolButton::menu-indicator{image:none;}")
        sm = QMenu(sb)
        self.show_checks = {}
        for key, label in (("planes", "Planes"), ("origin", "Origin"), ("refgeo", "Reference geometry"), ("sketches", "Sketches"), ("dims", "Sketch dimensions"),
                           ("edges", "Part edges")):
            cbx = QCheckBox(label)
            cbx.setChecked(self.vis[key])
            cbx.setStyleSheet("QCheckBox{padding:4px 14px 4px 10px;} QCheckBox:hover{background:#dbe8fa;}")
            cbx.toggled.connect(lambda on, k=key: self.set_show(k, on))
            wa = QWidgetAction(sm)               # a widget inside the menu: ticking it does not close the menu
            wa.setDefaultWidget(cbx)
            sm.addAction(wa)
            self.show_checks[key] = cbx
        sm.addSeparator()
        wl = QWidgetAction(sm)
        wl.setDefaultWidget(nav.lock_checkbox(self))
        sm.addAction(wl)
        sb.setMenu(sm)
        bl.addWidget(sb)
        self.selector = view3d.SelectorBar.make(self, self.selector_changed)       # General / Point / Edge / Face / Body, right beside Show
        bl.addSpacing(8)
        bl.addWidget(self.selector.widget)
        bl.addStretch(1)
        bar.setFixedHeight(28)
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self.left, 0)
        self.plotter = None
        self.ed = None
        self.hover_layer, self.pivot_layer, self.shadow = None, None, None
        self.lighting = None
        self.outlines, self._pair_cache = None, None             # outlines.py: the outlines found in a picture of the model (VW-10)
        self._sharp_cache = None                                 # (solid, a bool per edge: sharp, not tangent): the colour of the lines shown while the view moves
        self.sel_points, self.sel_body, self.sel_sig = [], False, None
        if pv is None:
            body.addWidget(QLabel("The 3D view needs:  pip install pyvista pyvistaqt\n\n" + (VIEW_ERROR or "")), 1)
        else:
            self.plotter = QtInteractor(self)
            right = QWidget()
            rl = QVBoxLayout(right)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(0)
            rl.addWidget(bar)                 # the Show button sits over the 3D view only, so the tree reaches up to the ribbon
            rl.addWidget(self.plotter, 1)
            body.addWidget(right, 1)
            self.mini = mini_tree.MiniTree(self, self.plotter)
            try:
                self.plotter.set_background("#f7f9fc", top="#cfd9ea")
                try:
                    self.plotter.renderer.enable_lightkit()
                except Exception:
                    pass
                try:
                    self.plotter.enable_anti_aliasing("fxaa")
                except Exception:
                    pass
                try:   # push faces back a little and pull edge lines forward, so the outline of a cut shows on its walls and floor
                    import vtk
                    vtk.vtkMapper.SetResolveCoincidentTopologyToPolygonOffset()
                    vtk.vtkMapper.SetResolveCoincidentTopologyPolygonOffsetParameters(1.5, 1.5)
                    vtk.vtkMapper.SetResolveCoincidentTopologyLineOffsetParameters(-settings.PULL_PX, -settings.PULL_PX)
                except Exception:
                    pass
            except Exception:
                pass
            self.plotter.add_axes()
            self.hover_layer = view3d.HoverLayer(self.plotter)
            self.pivot_layer = view3d.HoverLayer(self.plotter, view3d.pivot_rgb)      # the feature the view turns about (green), while the middle button is down
            self.shadow = view3d.Shadow(self.plotter)
            self.outlines = outlines.OutlineLayer(self.plotter)
            outlines.attach_readout(self.outlines, self.plotter, "part")
            self.lighting = view3d.Lighting(self.plotter)
            self.hook = viewpick.ClickHook(self.plotter, self.on_click, on_move=self.on_hover)
            self.ed = sketch_edit.SketchEditor(self)
            self.sk_hook = sketch_edit.SketchHook(self.plotter, self.ed)
            self.sync_sketch_buttons()
            self.nav = nav.NavHook(self.plotter, self)         # installed last: it sees the mouse events first
            nav.sync_lock_checkbox(self)
            self.flip_act.blockSignals(True)
            self.flip_act.setChecked(self.nav.wheel_sign == 1)
            self.flip_act.blockSignals(False)
        vl.addLayout(body, 1)
        self.setCentralWidget(view)
        self.mode_label = QLabel("Editing Part")
        self.statusBar().addPermanentWidget(self.mode_label)
        self.units_label = QLabel()
        self.statusBar().addPermanentWidget(self.units_label)
        self.show_units_label()
        unitctl.on_change(self.show_units_label)
        self.destroyed.connect(lambda *_: unitctl.off_change(self.show_units_label))
        self.statusBar().showMessage("Select a plane, then press Sketch.")
        self.created_new = None          # feature id made by the command now open in the PropertyManager
        self.pg = None                   # the Part Generator's own state for the panel that is open (an add-on's feature may keep a pick box that waits for a click here, see ext.py)
        from PyQt6.QtGui import QShortcut
        QShortcut(QKeySequence(Qt.Key.Key_F2), self.tree, activated=lambda: self.rename_feature(), context=Qt.ShortcutContext.WidgetShortcut)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=lambda: self.ed.cancel() if self.ed is not None and self.ed.active else None)
        for key_ in (Qt.Key.Key_Return, Qt.Key.Key_Enter):               # Enter finishes the spline being drawn
            QShortcut(QKeySequence(key_), self, activated=lambda: self.ed.finish_spline() if (self.ed is not None and self.ed.active
                                                                                              and self.ed.tool == "spline") else None)
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self, activated=self.delete_key)

    def add_render(self):
        sh = self.window()
        if hasattr(sh, "add_render"):
            sh.add_render()

    def ribbon_page(self, items):
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(6 + getattr(self, "page_lead", 0), 2, 6, 2)
        lay.setSpacing(2)
        for it in items:
            if it == "|":
                f = QFrame()
                f.setFrameShape(QFrame.Shape.VLine)
                f.setFrameShadow(QFrame.Shadow.Sunken)
                lay.addWidget(f)
                continue
            key, glyph, text, tip, fn = it
            b = QToolButton()
            ic = icons.ribbon_icon(text)
            b.setText(text if ic is not None else f"{glyph}\n{text}")
            if ic is not None:
                b.setIcon(ic)
                b.setIconSize(QSize(36, 36))
                b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setToolTip(tip or text.replace("\n", " "))
            b.setAutoRaise(True)
            b.setStyleSheet("QToolButton{font-size:11px; padding:2px;} QToolButton:disabled{color:#a0a0a0;}")
            b.ensurePolished()
            b.setMinimumWidth(ui_kit.label_width(b, text))                        # the longest line of the label fits: never "Cons...tion"
            b.setMinimumHeight(70)
            if key in ("menu", "menu_cmd"):
                self.make_menu(b, key, glyph, text, fn)
                lay.addWidget(b)
                continue
            if key in ("panel_rel", "panel_dim") or (key or "").startswith("toggle_"):                # opens the side panel; lit while that panel is open (sync_tool) / a switch, lit while it is on (toggle_)
                b.setCheckable(True)
                b.setStyleSheet(b.styleSheet() + " QToolButton:checked{background:#cfe3fb; border:1px solid #6aa0e0;}")
            if key and key.startswith("tool_"):
                b.setCheckable(True)
                b.setAutoExclusive(True)
                b.setStyleSheet(b.styleSheet() + " QToolButton:checked{background:#cfe3fb; border:1px solid #6aa0e0;}")
            if fn is None:
                b.setEnabled(False)
            else:
                b.clicked.connect(lambda _c=False, f=fn: f())
            if key:
                self.act[key] = b
            lay.addWidget(b)
        lay.addStretch(1)
        from PyQt6.QtWidgets import QScrollArea
        sc_ = QScrollArea()
        sc_.setWidget(page)
        sc_.setWidgetResizable(True)
        sc_.setFrameShape(QFrame.Shape.NoFrame)
        sc_.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return sc_

    def make_menu(self, b, kind, glyph, text, entries):
        """A SolidWorks-style button with a drop-down: the button repeats the last choice, the arrow opens the list."""
        menu = QMenu(b)
        names = []
        state = {"last": None}
        ic = icons.ribbon_icon(text)
        if ic is not None:
            b.setText(text)
            b.setIcon(ic)
            b.setIconSize(QSize(36, 36))
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)

        def run(label, what):
            if kind == "menu_cmd":
                what()
                return
            self.set_tool(what)
            state["last"] = (label, what)
            if b.icon().isNull():
                b.setText(f"{glyph}\n{label.replace(' ', chr(10), 1) if len(label) > 11 else label}")
        for label, what in entries:
            act = menu.addAction(label)
            if text in ICON_MENUS:                                  # (the Tools menu shows the ribbon drawing of each entry)
                ic_ = icons.ribbon_icon(label, 20)
                if ic_ is not None:
                    act.setIcon(ic_)
            act.triggered.connect(lambda _c=False, l=label, w=what: run(l, w))
            if kind != "menu_cmd":
                names.append(what)
        b.setMenu(menu)
        b.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        b.setCheckable(kind == "menu")
        b.setStyleSheet(b.styleSheet() + " QToolButton:checked{background:#cfe3fb; border:1px solid #6aa0e0;}")
        b.clicked.connect(lambda _c=False: run(*(state["last"] or entries[0])) if kind != "menu_cmd" else b.showMenu())
        self.menu_btns[b] = names

    def pm_ok(self):
        self.weld_slot = "edge"
        self.axis_pick = False
        self.face_pick = None
        self.rp_pick = None
        self.pg = None
        self.created_new = None
        self.rg_edit = None
        self.left.setCurrentIndex(0)

    def pm_cancel(self):
        self.weld_slot = "edge"
        self.axis_pick = False
        self.face_pick = None
        self.rp_pick = None
        self.pg = None
        fid = self.created_new
        if fid and self.doc.feature(fid) is not None:
            self.do_undo()
            while self.undo and self.doc.feature(fid) is not None:       # what was changed in its panel took a step each: Cancel goes back to before the feature
                self.do_undo()
        self.created_new = None
        self.rg_edit = None
        self.pg = None                                   # (taking the feature back redrew a panel: nothing waits for a click now)
        self.left.setCurrentIndex(0)

    def enter_sketch(self, fid):
        """Open a sketch for editing: face the plane, show the sketch tools."""
        f = self.doc.feature(fid)
        if f is None or f["kind"] != "sketch" or self.ed is None:
            return
        if self.doc.status.get(fid) != "ok":
            self.say("This sketch cannot be opened: " + self.doc.status.get(fid, "not built"))
            return
        self.sel, self.sel_face, self.sel_plane = fid, None, None
        self.ed.begin(fid)
        self.ribbon.setCurrentIndex(1)
        self.left.setCurrentIndex(1)
        self.show_props()
        self.set_tool("select")
        self.mode_label.setText("Editing Sketch")
        self.sync_sketch_buttons()
        self.say("Sketch open: pick a tool in the ribbon. Alt+drag orbits, middle drag pans, wheel zooms. Esc ends a tool, Exit Sketch leaves.")

    def set_tool(self, name):
        if self.ed is None or not self.ed.active:
            return
        if name == "polygon":
            r = sketch_edit.ask_form(self, "Polygon", [("Number of sides", float(self.ed.poly_n))])
            if r is None:
                return
            self.ed.poly_n = max(3, int(round(r[0][0])))
        elif name == "fillet":
            r = sketch_edit.ask_form(self, "Sketch fillet", [(unitctl.label("Radius (mm)"), unitctl.to_disp(float(self.ed.fillet_r)))], evaluator=self.ed.eval_field, names=self.suggest_names)
            if r is None or r[0][0] <= 0:
                return
            self.ed.fillet_r = unitctl.from_disp(r[0][0])
        self.ed.reset_tool(name)
        self.sync_tool()
        self.ed.say_prompt()
        self.ed.redraw()

    def relation_panel(self, group):
        """The Add Relation ("rel") / Dimension ("dim") ribbon button: the side panel opens, with no type chosen (items selected in the sketch fill its boxes).
        Pressing the button of a panel that is open leaves it as it is."""
        if self.ed is None or not self.ed.active:
            return
        if self.ed.panel is not None and self.ed.panel["group"] == group:
            self.left.setCurrentIndex(1)
        else:
            self.ed.open_panel(group)
        self.sync_tool()

    def relation_command(self, name):
        """Open the Add Relation / Dimension panel with the type `name` already chosen (no click on the sketch has to be made first)."""
        if self.ed is None or not self.ed.active:
            return
        self.ed.start_relation(name)
        self.sync_tool()

    def sync_tool(self):
        """Exactly one tool button is lit: the plain buttons (Spline, Point...) and the drop-down ones (Select, Line...) are not in one exclusive
        group, so every other one is unchecked by hand."""
        t = self.ed.tool if self.ed is not None else "select"
        mine = self.act.get("tool_" + t)
        for k, b in self.act.items():
            if k.startswith("tool_") and b is not mine and b.isCheckable() and b.isChecked():
                b.setAutoExclusive(False)
                b.setChecked(False)
                b.setAutoExclusive(True)
        if mine is not None:
            mine.setChecked(True)
        for mb, names in self.menu_btns.items():
            if mb.isCheckable():
                mb.setChecked(t in names)
        open_group = self.ed.panel["group"] if self.ed is not None and self.ed.panel is not None else None
        for key, g in (("panel_rel", "rel"), ("panel_dim", "dim")):                  # the Add Relation / Dimension buttons: lit while their panel is open
            b = self.act.get(key)
            if b is not None and b.isChecked() != (open_group == g):
                b.setChecked(open_group == g)

    def undo_pop(self):
        if self.undo:
            self.undo.pop()

    def sync_sketch_buttons(self):
        """In a sketch only Exit Sketch is offered; outside one only Sketch."""
        inside = self.ed is not None and self.ed.active
        if self.act.get("sketch") is not None:
            self.act["sketch"].setVisible(not inside)
        if self.act.get("exit") is not None:
            self.act["exit"].setVisible(inside)
        sel = getattr(self, "selector", None)
        if sel is not None:
            sel.set_enabled(not inside)                              # a sketch picks with its own editor
            if inside and self.hover_layer is not None:
                self.hover_layer.clear()

    stale = False

    def ensure_built(self):
        """Bring the feature tree and the 3D part up to date after edits made inside a sketch (one rebuild, when it is needed)."""
        if self.stale:
            self.update_all(keep_props=True)

    def leave_sketch(self):
        self.created_new = None
        if self.ed is not None and self.ed.active:
            self.ed.end()
        self.b_ok.setVisible(True)                        # (the Add Relation / Dimension panel hides them)
        self.b_cancel.setVisible(True)
        self.sync_tool()
        self.mode_label.setText("Editing Part")
        self.left.setCurrentIndex(0)
        self.ribbon.setCurrentIndex(0)
        self.sync_sketch_buttons()
        if self.stale:
            self.update_all(keep_props=True)            # the one rebuild of everything the sketch edits changed
        else:
            self.draw()

    def say(self, text):
        self.statusBar().showMessage(text)

    # ------------------------------------------------------------------ document handling
    def demo(self):
        d = self.doc
        d.params = {"Length": "60", "Width": "40", "Height": "15", "HoleD": "Width/4"}
        s = d.add(pm.new_feature("sketch", plane={"base": "Top"}, entities=[{"kind": "rect", "cx": 0, "cy": 0, "w": "Length", "h": "Width"}]))
        d.add(pm.new_feature("extrude", sketch=s["id"], depth="Height"))
        d.rebuild()

    def snapshot(self):
        self.rec_ver += 1
        self.undo.append((self.doc.to_json(), self.sel))
        self.undo = self.undo[-60:]
        self.redo = []

    def rescale_history(self, sid, k):
        """The first dimension of a part set the scale of sketch `sid` (times k): every earlier state kept for Undo / Redo gets the same scale, so Undo can
        take back the dimension but never the scale."""
        import sketcher_core as sc

        def fix(js):
            try:
                d = pm.Document.from_json(js)
                f = d.feature(sid)
                if f is not None and f.get("model"):
                    m = sc.Model()
                    m.from_json(f["model"])
                    m.scale_all(k)
                    f["model"] = m.to_json()
                d.scale_set = True
                return d.to_json()
            except Exception:
                return js
        self.undo = [(fix(js), sel) for js, sel in self.undo]
        self.redo = [(fix(js), sel) for js, sel in self.redo]

    def restore(self, js, sel):
        self.rec_ver += 1
        self.doc = pm.Document.from_json(js)
        self.rg_edit = None
        self.sel, self.sel_face, self.sel_plane = sel, None, None
        self.update_all()

    def do_undo(self):
        if self.undo:
            self.redo.append((self.doc.to_json(), self.sel))
            self.restore(*self.undo.pop())

    def do_redo(self):
        if self.redo:
            self.undo.append((self.doc.to_json(), self.sel))
            self.restore(*self.redo.pop())

    def new_doc(self):
        self.snapshot()
        self.doc, self.path, self.sel, self.sel_face, self.sel_plane = pm.Document(), None, None, None, None
        self.update_all(fit=True)

    def open_dialog(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open", "", "Part (*.gpd);;All files (*)")
        if p:
            self.open_file(p)
            self.update_all(fit=True)

    def open_file(self, p):
        self.rec_ver += 1
        try:
            self.doc = pm.Document.from_json(open(p, encoding="utf-8").read())
            self.path = p
            self.sel = self.sel_face = self.sel_plane = None
            self.undo, self.redo = [], []
            self.setWindowTitle(f"Parametric Modeller - {os.path.basename(p)}")
        except Exception as ex:
            QMessageBox.warning(self, "Open", str(ex))

    def save(self, as_new=False):
        """Save (the file the part has), or Save As: a part file, a STEP file or an STL file of one, several or all configurations (save_as.py).  In the editor of a Workbench block the
        project keeps the part: Save As writes a copy, this tab stays on the block's file."""
        self.ensure_built()
        import save_as
        import sim_links
        if as_new and getattr(self, "in_block", False):
            return save_as.save_copy(self, self.path or "part.gpd")
        old_base = sim_links.base_dir(self)
        if as_new or not self.path:
            r = save_as.ask(self, as_new, self.path or "part.gpd")
            if r is None:
                return False
            if r["export"]:
                return save_as.do_export(self, r)
            self.path = r["path"]
        sim_links.rebase(self, old_base)
        import fileio
        text = self.doc.to_json()                        # (once: the file and "what was saved" are the same text)
        fileio.write_text(self.path, text)
        self.saved_json = text
        self.setWindowTitle(f"Parametric Modeller - {os.path.basename(self.path)}")
        also = sim_links.save_open(self)
        self.say(f"Saved {self.path}" + (f"  (and the simulation{'s' if len(also) > 1 else ''} {', '.join(also)})" if also else ""))
        return True

    # ------------------------------------------------------------------ commands (the toolbar)
    def command(self, key):
        d = self.doc
        if key in ("refplane", "refaxis", "refpoint"):
            self.rg_start(key)
            return
        if key == "partgen":
            self.partgen_open(None)
            return
        if key == "flatten":
            self.start_flatten()
            return
        if key == "weld":
            self.start_weld()
            return
        if key == "text":
            if not self.ed.active:
                self.say("Open a sketch first: Text puts letters into the sketch you are editing.")
                return
            self.ed.command_text()
            return
        if key == "sketch":
            plane = None
            cur = d.feature(self.sel) if self.sel else None
            if cur is not None and cur["kind"] == "refplane" and self.sel_face is None:
                self.make_sketch({"ref": cur["id"]})
                return
            if self.sel_face is not None:
                if self.sel_face.get("ref") is None:
                    self.say("That face is curved - a sketch needs a flat face.")
                    return
                plane = {"face": self.sel_face["ref"]}
            elif self.sel_plane:
                plane = {"base": self.sel_plane}
            else:
                m = QMenu(self)
                for nm in ("Front", "Top", "Right"):
                    m.addAction(nm, lambda n=nm: self.make_sketch({"base": n}))
                m.exec(self.cursor().pos())
                return
            self.make_sketch(plane)
        elif key in ("extrude", "cut"):
            sk = d.feature(self.sel) if self.sel else None
            if sk is None or sk["kind"] != "sketch":
                sks = [f for f in d.features if f["kind"] == "sketch"]
                sk = sks[-1] if sks else None
            if sk is None:
                self.say("Make a sketch first.")
                return
            self.snapshot()
            f = d.add(pm.new_feature(key, sketch=sk["id"], depth="10", end1="blind"))
            self.sel = f["id"]
            self.created_new = f["id"]
            self.update_all()
            self.left.setCurrentIndex(1)
        elif key in ("revolve", "revolve_cut"):
            sk = d.feature(self.sel) if self.sel else None
            if sk is None or sk["kind"] != "sketch":
                sks = [f for f in d.features if f["kind"] == "sketch"]
                sk = sks[-1] if sks else None
            if sk is None:
                self.say("Make a sketch first.")
                return
            self.snapshot()
            f = d.add(pm.new_feature(key, sketch=sk["id"], angle="360", axis="auto", merge=True))
            self.sel = f["id"]
            self.created_new = f["id"]
            self.update_all()
            self.left.setCurrentIndex(1)
            self.say("Spins about a centerline of the sketch if there is one, otherwise about the sketch's vertical axis.")
        elif key in ("sweep", "sweep_cut"):
            sks = [g for g in d.features if g["kind"] == "sketch"]
            if len(sks) < 2:
                self.say("A sweep needs two sketches: the profile (the shape) and the path (a line / arc chain it follows).")
                return
            cur = d.feature(self.sel) if self.sel else None
            prof = cur if (cur is not None and cur["kind"] == "sketch") else sks[-2]
            path = next((g for g in reversed(sks) if g["id"] != prof["id"]), None)
            self.snapshot()
            f = d.add(pm.new_feature(key, sketch=prof["id"], path=path["id"], merge=True))
            self.sel = f["id"]
            self.created_new = f["id"]
            self.update_all()
            self.left.setCurrentIndex(1)
            self.say("Profile = the closed shape, Path = the sketch with the line / arc chain. Change either in the panel.")
        elif key in ("loft", "loft_cut"):
            sks = [g for g in d.features if g["kind"] == "sketch"]
            if len(sks) < 2:
                self.say("A loft needs at least two section sketches (one closed shape each, on different planes).")
                return
            cur = d.feature(self.sel) if self.sel else None
            secs = [g["id"] for g in sks[-2:]]
            if cur is not None and cur["kind"] == "sketch" and cur["id"] not in secs:
                secs = [cur["id"], secs[-1]]
            self.snapshot()
            f = d.add(pm.new_feature(key, sections=secs, merge=True))
            self.sel = f["id"]
            self.created_new = f["id"]
            self.update_all()
            self.left.setCurrentIndex(1)
            self.say("The loft blends the sections in the order of the list. Add more sections or reorder them in the panel.")
        elif key in ("pattern_linear", "pattern_circular", "mirror"):
            if d.solid is None:
                self.say("Make a solid first.")
                return
            srcs = [g["id"] for g in d.features if g["kind"] in pm.SOLID_FEATURES]
            pick = [self.sel] if self.sel in srcs else srcs[-1:]
            self.snapshot()
            if key == "mirror":
                f = d.add(pm.new_feature("mirror", features=pick, source="features", plane={"base": "Right"}))
            elif key == "pattern_linear":
                f = d.add(pm.new_feature("pattern", ptype="linear", features=pick, source="features", dir1="X", count="3", spacing="10"))
            else:
                f = d.add(pm.new_feature("pattern", ptype="circular", features=pick, source="features", axis="Z", count="4", angle="360"))
            self.sel = f["id"]
            self.created_new = f["id"]
            self.update_all()
            self.left.setCurrentIndex(1)
        elif key in ("fillet", "chamfer"):
            if d.solid is None:
                self.say("Make a solid first.")
                return
            self.snapshot()
            edges = list(self.sel_edges)
            if not edges and self.sel_face is not None:
                try:
                    edges = [d.edge_ref(e, d.solid) for e in d.solid.faces()[self.sel_face["index"]].edges()]
                except Exception:
                    edges = []
            f = d.add(pm.new_feature(key, size="2", edges=edges))
            self.sel_edges, self.sel_face = [], None
            self.sel = f["id"]
            self.created_new = f["id"]
            self.update_all()
            self.left.setCurrentIndex(1)
            self.say(("Your selection is used. " if f["edges"] else "")
                     + "Click edges (or a face for all its edges) to add or remove them, set the size, then press OK. The faded colour shows the change.")

    def partgen_open(self, f):
        """Make a new generated part (f is None) or change feature f: the Part Generator add-on's panel (the left column); asks to install it when it is missing."""
        import ext
        spec = ext.feature("partgen")
        if spec is None:
            ext.ask_install("partgen", self)
            return
        spec["edit"](self, f)

    def partgen_pick(self, x, y):
        """A click in the view while a box of the Part Generator's panel is waiting for it (an add-on's feature may have one): the add-on takes it.  True when it did."""
        import ext
        spec = ext.feature("partgen")
        fn = spec.get("pick") if spec else None
        return bool(fn and fn(self, x, y))

    def partgen_pick_tree(self, kind, key):
        """A click on a plane or a reference plane in the small tree while the Part Generator's plane box waits for one.  True when it was used."""
        import ext
        spec = ext.feature("partgen")
        fn = spec.get("pick_tree") if spec else None
        return bool(fn and fn(self, kind, key))

    def draw_partgen(self, pl, pv):
        """What the Part Generator add-on shows in the view besides the solid."""
        import ext
        spec = ext.feature("partgen")
        fn = spec.get("draw") if spec else None
        if fn:
            try:
                fn(self, pl, pv)
            except Exception:
                pass

    def make_sketch(self, plane):
        self.snapshot()
        f = self.doc.add(pm.new_feature("sketch", plane=plane))
        self.sel, self.sel_face, self.sel_plane = f["id"], None, None
        self.created_new = f["id"]
        self.update_all()
        self.enter_sketch(f["id"])

    # ------------------------------------------------------------------ the tree
    def tree_selected(self, item, _prev=None):
        if self.busy or item is None:
            return
        kind, key = item.data(0, Qt.ItemDataRole.UserRole) or (None, None)
        if kind == "equations":
            self.eq_dialog.show()
            self.eq_dialog.raise_()
            return
        if kind == "plane":
            self.sel, self.sel_plane, self.sel_face = None, key, None
        elif kind == "feature":
            if self.rg_edit and key != self.rg_edit:
                self.rg_edit = None
            self.sel, self.sel_plane = key, None
        else:
            return
        self.show_props()
        self.draw()

    def edit_material(self):
        import mat_lib
        dlg = mat_lib.MaterialDialog(self, self.doc.material)
        if dlg.exec() and dlg.result_material():
            self.snapshot()
            self.doc.material = dlg.result_material()
            self.refresh_tree()
            self.show_props()

    def tree_double(self, item, _col=0):
        kind, key = item.data(0, Qt.ItemDataRole.UserRole) or (None, None)
        if kind == "material":
            self.edit_material()
            return
        if kind == "sim":
            self.open_linked_sim(key)
            return
        if kind == "render":
            self.open_linked_sim(key, "renders")
            return
        if kind != "feature":
            return
        f = self.doc.feature(key)
        if f is not None and f["kind"] == "sketch":
            self.enter_sketch(key)
        elif part_refgeo.is_ref(f):
            self.left.setCurrentIndex(1)
            self.rg_begin(f)
        elif f is not None and f["kind"] == "partgen":
            self.partgen_open(f)
        else:
            self.left.setCurrentIndex(1)

    def refresh_tree(self):
        d = self.doc
        self.busy = True
        self.tree.clear()
        root = QTreeWidgetItem(self.tree, ["⬢  Part1" + (f"   ({unitctl.volume_text(d.solid.volume, 5)})" if d.solid is not None else "")])
        root.setExpanded(True)
        QTreeWidgetItem(root, [f"▣  Solid Bodies({1 if d.solid is not None else 0})"])
        QTreeWidgetItem(root, ["∑  Equations" + (f"  ({len(d.params)})" if d.params else "")]).setData(0, Qt.ItemDataRole.UserRole, ("equations", None))
        mi = QTreeWidgetItem(root, [f"◈  Material <{self.doc.material['name']}>"])
        mi.setData(0, Qt.ItemDataRole.UserRole, ("material", None))
        mi.setToolTip(0, "Double-click (or right-click > Edit Material...) to change the material")
        for nm in ("Front", "Top", "Right"):
            it = QTreeWidgetItem(root, [f"▯  {nm} Plane"])
            it.setData(0, Qt.ItemDataRole.UserRole, ("plane", nm))
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Checked if self.plane_show.get(nm, True) else Qt.CheckState.Unchecked)
            if self.sel_plane == nm:
                self.tree.setCurrentItem(it)
        oi = QTreeWidgetItem(root, ["⊹  Origin"])
        oi.setData(0, Qt.ItemDataRole.UserRole, ("origin", None))
        oi.setFlags(oi.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        oi.setCheckState(0, Qt.CheckState.Checked if self.show_origin_item else Qt.CheckState.Unchecked)
        import sim_links
        import ext
        L = sim_links.sims(self) if ext.present("simulation") else []      # the links stay in the file when the add-on is not there
        if L:
            si = QTreeWidgetItem(root, [f"∿  Simulations ({len(L)})"])
            si.setData(0, Qt.ItemDataRole.UserRole, ("sims", None))
            for e in L:
                sit = QTreeWidgetItem(si, ["∿  " + sim_links.label(e) + ("   ✖ file not found" if sim_links.missing(self, e) else "")])
                sit.setData(0, Qt.ItemDataRole.UserRole, ("sim", e["path"]))
                sit.setToolTip(0, sim_links.abs_of(self, e) + "\nDouble-click to open")
                if sim_links.missing(self, e):
                    sit.setForeground(0, QBrush(QColor(200, 0, 0)))
        R = sim_links.renders(self) if ext.present("render") else []
        if R:
            ri = QTreeWidgetItem(root, [f"◉  Renders ({len(R)})"])
            ri.setData(0, Qt.ItemDataRole.UserRole, ("renders", None))
            for e in R:
                rit = QTreeWidgetItem(ri, ["◉  " + sim_links.label(e) + ("   ✖ file not found" if sim_links.missing(self, e) else "")])
                rit.setData(0, Qt.ItemDataRole.UserRole, ("render", e["path"]))
                rit.setToolTip(0, sim_links.abs_of(self, e) + "\nDouble-click to open")
                if sim_links.missing(self, e):
                    rit.setForeground(0, QBrush(QColor(200, 0, 0)))
        used = {sid for f in d.features for sid in d.feature_sketches(f)}
        item_of = {}

        def add_feature(parent, f, i):
            st = d.status.get(f["id"], "")
            by = d.feature(f.get("sup_by")) if f.get("sup_by") else None
            tag = {"ok": "", "suppressed": "  (suppressed)" if by is None else f"  (suppressed with {by['name']})", "rolled back": "",
                   "not built": "  (not built)"}.get(st, "  ✖")
            sk = f["kind"] == "sketch"
            under = ""
            if sk:
                under = "(-) "                       # an under-defined sketch: dimensions are only expressions here
            it = QTreeWidgetItem(parent, [f"{under}{f['name']}{tag}"])
            it.setIcon(0, icon_set.for_feature(f["kind"]))
            it.setData(0, Qt.ItemDataRole.UserRole, ("feature", f["id"]))
            if sk:
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Checked if self.sketch_flag(f) else Qt.CheckState.Unchecked)
            elif part_refgeo.is_ref(f):
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Checked if f.get("show", True) else Qt.CheckState.Unchecked)
            if st.startswith("error"):
                it.setForeground(0, QBrush(QColor(200, 0, 0)))
                it.setToolTip(0, st)
            elif st in ("not built", "suppressed", "rolled back"):
                it.setForeground(0, QBrush(QColor(150, 150, 150)))
                if st == "suppressed":                 # struck through: suppressed (not the same as hidden)
                    fnt = it.font(0)
                    fnt.setStrikeOut(True)
                    it.setFont(0, fnt)
                    it.setToolTip(0, "Suppressed: skipped when the part is built." + (f" It depends on {by['name']}." if by is not None else ""))
            if f["id"] == self.sel:
                self.tree.setCurrentItem(it)
            item_of[f["id"]] = it
            return it

        for i, f in enumerate(d.features):
            if f["kind"] == "sketch" and f["id"] in used:
                continue                              # shown under the feature that uses it
            it = add_feature(root, f, i)
            for sid in d.feature_sketches(f):
                sk = d.feature(sid)
                if sk is not None:
                    add_feature(it, sk, d.features.index(sk))
                    it.setExpanded(True)
        # rollback bar (the blue line): after the last built feature
        if d.rollback is not None:
            last = d.features[d.rollback]
            anchor = item_of.get(last["id"])
            bar = QTreeWidgetItem(root, ["━━━━━━━━━━━━━━━━━━━━━━"])
            bar.setForeground(0, QBrush(QColor(0, 110, 200)))
            bar.setFlags(Qt.ItemFlag.ItemIsEnabled)
            if anchor is not None and anchor.parent() is root:
                root.takeChild(root.indexOfChild(bar))
                root.insertChild(root.indexOfChild(anchor) + 1, bar)
        else:
            bar = QTreeWidgetItem(root, ["━━━━━━━━━━━━━━━━━━━━━━"])
            bar.setForeground(0, QBrush(QColor(0, 110, 200)))
            bar.setFlags(Qt.ItemFlag.ItemIsEnabled)
        icon_set.decorate_tree(self.tree, "component")
        self.tree.expandAll()
        self.busy = False
        if getattr(self, "mini", None) is not None:
            self.mini.sync()

    def open_linked_sim(self, path_key, attr="sims"):
        import sim_links
        e = next((x for x in sim_links.links(self, attr) if x["path"] == path_key), None)
        if e is None:
            return
        if sim_links.open_sim(self, e) is None:
            self.say("That simulation file was not found: " + sim_links.abs_of(self, e))

    def unlink_sim(self, path_key, attr="sims"):
        import sim_links
        e = next((x for x in sim_links.links(self, attr) if x["path"] == path_key), None)
        if e is not None:
            self.snapshot()
            sim_links.remove(self, sim_links.abs_of(self, e), attr)
            self.refresh_tree()

    def tree_menu(self, pos):
        it = self.tree.itemAt(pos)
        if it is None:
            return
        kind, key = it.data(0, Qt.ItemDataRole.UserRole) or (None, None)
        if kind == "render":
            m = QMenu(self)
            m.addAction("Open render", lambda: self.open_linked_sim(key, "renders"))
            m.addAction("Remove from this list (the file stays)", lambda: self.unlink_sim(key, "renders"))
            m.exec(self.tree.viewport().mapToGlobal(pos))
            return
        if kind == "sim":
            m = QMenu(self)
            m.addAction("Open simulation", lambda: self.open_linked_sim(key))
            m.addAction("Remove from this list (the file stays)", lambda: self.unlink_sim(key))
            m.exec(self.tree.viewport().mapToGlobal(pos))
            return
        if kind == "material":
            m = QMenu(self)
            m.addAction("Edit Material...", self.edit_material)
            m.exec(self.tree.viewport().mapToGlobal(pos))
            return
        if kind != "feature":
            return
        f = self.doc.feature(key)
        m = QMenu(self)
        if part_refgeo.is_ref(f):
            m.addAction("Edit references", lambda: (self.left.setCurrentIndex(1), self.rg_begin(f)))
            m.addSeparator()
        m.addAction("Rename...   (F2)", lambda: self.rename_feature(key))
        m.addAction("Roll back to here", lambda: self.set_rollback(key))
        m.addAction("Roll forward (to the end)", lambda: self.set_rollback(None))
        m.addSeparator()
        if f["suppressed"]:
            back = [g["name"] for g in self.doc.features if g.get("sup_by") == key]
            m.addAction("Unsuppress" + (f"  (and {len(back)} that followed it)" if back else ""), lambda: self.toggle_suppress(key))
        else:
            try:
                n = len(self.doc.suppress_closure(key))
            except Exception:
                n = 0
            m.addAction("Suppress" + (f"  (and {n} feature{'s' if n != 1 else ''} that depend{'' if n != 1 else 's'} on it)" if n else ""),
                        lambda: self.toggle_suppress(key))
        m.addAction("Delete", lambda: self.delete_feature(key))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def rename_feature(self, fid=None, new=None):
        """Right-click > Rename or F2 on a tree item.  The Configurations headers follow (they read the live name)."""
        if fid is None:
            it = self.tree.currentItem()
            kind, key = (it.data(0, Qt.ItemDataRole.UserRole) or (None, None)) if it is not None else (None, None)
            if kind != "feature":
                return
            fid = key
        f = self.doc.feature(fid)
        if f is None:
            return
        if new is None:
            new, ok = QInputDialog.getText(self, "Rename", "New name:", QLineEdit.EchoMode.Normal, f["name"])
            if not ok:
                return
        if new.strip() == f["name"]:
            return
        self.snapshot()
        try:
            self.doc.rename_feature(fid, new)
        except pm.ModelError as ex:
            self.undo_pop()
            self.say(f"Not renamed: {ex}")
            return
        self.update_all(keep_props=True)

    def set_rollback(self, fid):
        self.snapshot()
        idx = None if fid is None else next(i for i, f in enumerate(self.doc.features) if f["id"] == fid)
        if idx == len(self.doc.features) - 1:
            idx = None
        self.doc.rollback = idx
        self.update_all()

    def toggle_suppress(self, fid):
        """Suppress / unsuppress a feature.  Features that cannot be built without it are suppressed with it (and come back with it)."""
        f = self.doc.feature(fid)
        if f is None:
            return
        self.snapshot()
        going = not f["suppressed"]
        changed = self.doc.set_suppressed(fid, going)
        if self.sel in changed or (going and self.sel == fid):
            self.left.setCurrentIndex(0)
        self.update_all()
        names = ", ".join(self.doc.feature(i)["name"] for i in changed if self.doc.feature(i) is not None)
        self.say(f"{f['name']} {'suppressed' if going else 'unsuppressed'}" + (f" - and {names}, which {'depend' if going else 'followed it'}." if changed else "."))

    def delete_feature(self, fid):
        users = [g["name"] for g in self.doc.features if fid in self.doc.feature_sketches(g)]
        if users and QMessageBox.question(self, "Delete", f"{', '.join(users)} use this sketch and will fail. Delete anyway?") != QMessageBox.StandardButton.Yes:
            return
        self.snapshot()
        self.doc.remove(fid)
        if self.sel == fid:
            self.sel = None
        self.update_all()

    # ------------------------------------------------------------------ properties panel
    def clear_props(self):
        while self.props_lay.count():
            w = self.props_lay.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def expr_edit(self, form, label, feat, key, store=None, kind=None, live_on=True):
        """A box for a number / formula.  A length (label with '(mm)', or an Offset) is shown and read in the current unit
        (File > Units) and kept in mm; a count or an angle is shown as it is.  live_on=False: the value is applied when the box is left or Enter is pressed, not while
        typing (a feature that takes seconds to build, like the weld)."""
        if kind is None:
            kind = "length" if ("(mm)" in label or key == "offset") else "number"
        tgt0 = feat if store is None else store
        shown = unitctl.expr_to_display(str(tgt0[key]), kind)
        e = QLineEdit(shown)
        e.setToolTip("A number or an expression using the Globals, e.g.  Width/2 + 3"
                     + ("\nA length is in " + unitctl.length_unit() + "; you can also type  3 in,  25 mm,  2 ft ..." if kind == "length" else ""))
        cur = {"shown": shown, "val": str(tgt0[key])}           # what the box showed and what was stored when it was last settled (the box outlives many edits)
        live = {"snap": False, "start": None}                   # a live change was made (and the undo step for it taken); the value the edit started from
        timer = QTimer(e)
        timer.setSingleShot(True)
        timer.setInterval(LIVE_MS)

        def value_of_text():
            return cur["val"] if e.text() == cur["shown"] else unitctl.expr_from_display(e.text(), kind)

        def live_apply():
            """The panel of the last feature is open, so the view shows what the feature does: it follows what is typed."""
            if self.preview_feature() is not feat or (e.text() == cur["shown"] and not live["snap"]):
                return
            tgt = feat if store is None else store
            try:
                new = value_of_text()
                self.doc.num(new)                               # half-typed text ('1+', 'Wid') waits for the rest
            except Exception:
                return
            if str(tgt[key]) == new:
                return
            if not live["snap"]:
                self.snapshot()
                live["snap"], live["start"] = True, str(tgt[key])
            tgt[key] = new
            self.update_all(keep_props=True)

        def typed(_t=None):
            if live_on and self.preview_feature() is feat:
                timer.start()

        def done():
            timer.stop()
            tgt = feat if store is None else store
            if live["snap"]:                                    # the edit was applied while typing: settle the final text
                live["snap"] = False
                new = value_of_text()
                changed = str(tgt[key]) != new
                if changed:
                    tgt[key] = new
                if new == live["start"]:
                    self.undo_pop()                             # typed and typed back: no step to undo
                if changed or new == live["start"]:
                    self.update_all(keep_props=True)
            elif e.text() != cur["shown"]:
                new = unitctl.expr_from_display(e.text(), kind)
                if str(tgt[key]) != new:
                    self.snapshot()
                    tgt[key] = new
                    self.update_all(keep_props=True)
            cur["shown"], cur["val"] = e.text(), str(tgt[key])
        timer.timeout.connect(live_apply)
        e.textEdited.connect(typed)
        e.editingFinished.connect(done)
        suggest.attach(e, self.suggest_names)
        form.addRow(unitctl.label(label) if kind == "length" else label, e)
        return e

    def suggest_names(self):
        """The names offered under a formula box: globals, named dimensions, the open sketch's symbols, functions."""
        sm = self.ed.m if (self.ed is not None and self.ed.active) else None
        return suggest.names_of(self.doc, sm)

    def combo(self, form, label, feat, key, options, default):
        cb = QComboBox()
        for val, text in options:
            cb.addItem(text, val)
        cur = feat.get(key) or default
        cb.setCurrentIndex(max(0, [v for v, _ in options].index(cur) if cur in [v for v, _ in options] else 0))

        def ch(_i):
            self.snapshot()
            feat[key] = cb.currentData()
            self.update_all()
        cb.currentIndexChanged.connect(ch)
        form.addRow(label, cb)
        return cb

    def extrude_panel(self, form, f):
        """Properties of Boss-Extrude / Cut-Extrude: contour, end conditions, second direction, draft, thin feature."""
        d = self.doc
        k = f["kind"]
        sks = [g for g in d.features if g["kind"] == "sketch"]
        cb = QComboBox()
        for g in sks:
            cb.addItem(g["name"], g["id"])
        ids = [g["id"] for g in sks]
        cb.setCurrentIndex(ids.index(f["sketch"]) if f["sketch"] in ids else 0)

        def ch(_i):
            self.snapshot()
            f["sketch"], f["pts"] = cb.currentData(), []
            self.update_all()
        cb.currentIndexChanged.connect(ch)
        form.addRow("Sketch", cb)
        sk_ = d.feature(f["sketch"])
        info = d.region_info(sk_) if sk_ is not None and sk_["id"] in d.models else []
        if len(info) > 1:
            form.addRow(QLabel("Contours  (tick the regions to use):"))
            chosen = f.get("pts") or []
            polys = d.region_polys(sk_)
            import pm_model
            for n, (area, pt) in enumerate(info):
                c = QCheckBox(f"Region {n + 1}   area {unitctl.area_text(area, 5)}")
                on = (not chosen) or any(pm_model._inside(p, polys[n][0], polys[n][1]) for p in chosen)
                c.setChecked(on)

                def tog(_v, n=n):
                    allpts = [list(i2[1]) for i2 in info]
                    cur = [list(q) for q in (f.get("pts") or allpts)]
                    has = [q for q in cur if pm_model._inside(q, polys[n][0], polys[n][1])]
                    cur = [q for q in cur if q not in has] if has else cur + [list(info[n][1])]
                    if not cur:
                        self.say("At least one contour must stay selected.")
                        self.show_props()
                        return
                    self.snapshot()
                    f["pts"] = cur
                    self.update_all()
                c.toggled.connect(tog)
                form.addRow(c)
        ends = [("blind", "Blind"), ("mid", "Mid Plane"), ("through", "Through All"), ("face", "Up To Face")]
        cur = d.end_condition(f, 1)
        e1 = self.combo(form, "End condition", f, "end1", ends, cur)
        del e1
        if cur in ("blind", "mid"):
            self.expr_edit(form, "Depth (mm)", f, "depth")
        if cur == "face" or (f.get("dir2") and d.end_condition(f, 2) == "face"):
            self.face_row(form, f)
        self.check(form, "Reverse direction", f, "reverse")
        if cur != "mid":
            self.check(form, "Direction 2", f, "dir2")
            if f.get("dir2"):
                self.combo(form, "  End condition 2", f, "end2", [x for x in ends if x[0] != "mid"], d.end_condition(f, 2))
                if d.end_condition(f, 2) == "blind":
                    f.setdefault("depth2", "10")
                    self.expr_edit(form, "  Depth 2 (mm)", f, "depth2")
        self.check(form, "Draft", f, "draft_on")
        if f.get("draft_on"):
            f.setdefault("draft", "3")
            self.expr_edit(form, "  Angle (deg)", f, "draft")
            self.check(form, "  Draft outward", f, "draft_out")
        self.check(form, "Thin feature", f, "thin")
        if f.get("thin"):
            f.setdefault("thickness", "2")
            self.expr_edit(form, "  Wall (mm)", f, "thickness")
            self.combo(form, "  Wall on", f, "thin_side", [("inside", "Inside the outline"), ("outside", "Outside the outline"),
                                                           ("mid", "Both sides")], "inside")
        if k == "extrude":
            f.setdefault("merge", True)
            self.check(form, "Merge result", f, "merge")
        else:
            self.check(form, "Flip side to cut (keep what is inside)", f, "flip_side")

    def revolve_panel(self, form, f):
        d = self.doc
        sks = [g for g in d.features if g["kind"] == "sketch"]
        cb = QComboBox()
        for g in sks:
            cb.addItem(g["name"], g["id"])
        ids = [g["id"] for g in sks]
        cb.setCurrentIndex(ids.index(f["sketch"]) if f["sketch"] in ids else 0)

        def ch(_i):
            self.snapshot()
            f["sketch"], f["pts"], f["axis"] = cb.currentData(), [], "auto"
            self.update_all()
        cb.currentIndexChanged.connect(ch)
        form.addRow("Sketch", cb)
        self.axis_panel_rows(form, f)
        self.expr_edit(form, "Angle (deg)", f, "angle")
        self.check(form, "Reverse direction", f, "reverse")
        if f["kind"] == "revolve":
            f.setdefault("merge", True)
            self.check(form, "Merge result", f, "merge")

    def imported_panel(self, form, f):
        """An imported body: where it came from and its size.  Its own dimensions cannot be edited (a STEP file has no sketches), but features can be added on top."""
        form.addRow("From", QLabel(f.get("source", "a STEP file")))
        if f.get("mesh_tris"):
            form.addRow("Mesh body", QLabel(f"{f['mesh_tris']} triangles, each one a flat face"))
        s = self.doc.after.get(f["id"])
        if s is not None:
            b = s.bounding_box()
            form.addRow("Size", QLabel(f"{unitctl.to_disp(b.size.X):.4g} x {unitctl.to_disp(b.size.Y):.4g} x {unitctl.to_disp(b.size.Z):.4g} {unitctl.length_unit()}"))
            form.addRow("Volume", QLabel(unitctl.volume_text(s.volume, 5)))
        form.addRow(QLabel("The shape is stored inside this part. Add sketches, cuts, holes and fillets on top of it." if not f.get("mesh_tris") else
                           "The triangles are stored inside this part; the solid, one flat face for each, is made from them when the part is opened.  A sketch and a cut work on it, a fillet does not."))

    def partgen_panel(self, form, f):
        """A generated part: the add-on's summary, or a note that the add-on is needed (the data stays in the file)."""
        import ext
        spec = ext.feature("partgen")
        if spec is None:
            form.addRow("Type", QLabel(f.get("gen", "?")))
            form.addRow(QLabel("This part " + ext.need_text("partgen") + ".\nIts parameters are kept in the file."))
            b = QPushButton("Get the Part Generator...")
            b.clicked.connect(lambda: ext.ask_install("partgen", self))
            form.addRow(b)
            return
        spec["panel"](self, form, f)

    def addon_feature_panel(self, form, f):
        """A feature an add-on made that has no window of its own: the add-on's summary, or a note that the add-on is needed (the data stays in the file)."""
        aid = ext.KIND_ADDON[f["kind"]]
        spec = ext.feature(f["kind"])
        if spec is None:
            form.addRow(QLabel("This part " + ext.need_text(aid) + ".\nIts data is kept in the file."))
            b = QPushButton("Get the " + ext.label(aid) + "...")
            b.clicked.connect(lambda: ext.ask_install(aid, self))
            form.addRow(b)
            return
        spec["panel"](self, form, f)

    def sketch_pick(self, form, label, f, key, exclude=()):
        """A drop-down of the sketches that can be picked for f[key]."""
        d = self.doc
        sks = [g for g in d.features if g["kind"] == "sketch" and g["id"] not in exclude]
        cb = QComboBox()
        cb.addItem("(none)", None)
        for g in sks:
            cb.addItem(g["name"], g["id"])
        ids = [None] + [g["id"] for g in sks]
        cb.setCurrentIndex(ids.index(f.get(key)) if f.get(key) in ids else 0)

        def ch(_i):
            self.snapshot()
            f[key] = cb.currentData()
            if key == "sketch":
                f["pts"] = []
            self.update_all()
        cb.currentIndexChanged.connect(ch)
        form.addRow(label, cb)
        return cb

    def sweep_panel(self, form, f):
        self.sketch_pick(form, "Profile", f, "sketch")
        self.sketch_pick(form, "Path", f, "path")
        self.check(form, "Reverse path direction", f, "reverse")
        self.combo(form, "Profile turns", f, "orient", [("follow", "Follows the path"), ("frenet", "Frenet frame (bends with the curve)")], "follow")
        self.check(form, "Twist along the path", f, "twist_on")
        if f.get("twist_on"):
            f.setdefault("twist", "90")
            self.expr_edit(form, "Total twist (deg)", f, "twist")
            note = QLabel("Positive twist is right-handed along the path. Needs a smooth path (no sharp corners).")
            note.setWordWrap(True)
            form.addRow(note)
        if f["kind"] == "sweep":
            f.setdefault("merge", True)
            self.check(form, "Merge result", f, "merge")
        else:
            self.check(form, "Flip side (keep inside)", f, "flip_side")

    def loft_panel(self, form, f):
        d = self.doc
        form.addRow(QLabel("Sections, in order (each: one closed shape):"))
        lw = QListWidget()
        lw.setFixedHeight(110)
        secs = f.setdefault("sections", [])
        for sid in secs:
            g = d.feature(sid)
            lw.addItem(g["name"] if g is not None else "(missing sketch)")
        form.addRow(lw)

        def edit(fn):
            self.snapshot()
            fn()
            self.update_all()

        def mv(delta):
            r = lw.currentRow()
            if r < 0 or not 0 <= r + delta < len(secs):
                return
            edit(lambda: secs.insert(r + delta, secs.pop(r)))

        def rm():
            r = lw.currentRow()
            if r >= 0:
                edit(lambda: secs.pop(r))
        row = QHBoxLayout()
        for text, fn in (("Up", lambda: mv(-1)), ("Down", lambda: mv(1)), ("Remove", rm)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        form.addRow(row)
        free = [g for g in d.features if g["kind"] == "sketch" and g["id"] not in secs]
        if free:
            cb = QComboBox()
            for g in free:
                cb.addItem(g["name"], g["id"])
            add = QPushButton("Add section")
            add.clicked.connect(lambda: edit(lambda: secs.append(cb.currentData())))
            row2 = QHBoxLayout()
            row2.addWidget(cb, 1)
            row2.addWidget(add)
            form.addRow(row2)
        self.check(form, "Ruled (straight between sections)", f, "ruled")
        if f["kind"] == "loft":
            f.setdefault("merge", True)
            self.check(form, "Merge result", f, "merge")
        else:
            self.check(form, "Flip side (keep inside)", f, "flip_side")

    def repeat_panel(self, form, f):
        """Properties of Linear / Circular Pattern and Mirror."""
        d = self.doc
        k = f["kind"]
        self.combo(form, "Repeat", f, "source", [("features", "Chosen features"), ("body", "The whole body")], "features")
        if f.get("source", "features") == "features":
            form.addRow(QLabel("Features (tick to repeat):"))
            for g in d.features:
                if g["kind"] not in pm.SOLID_FEATURES:
                    continue
                if d.features.index(g) >= d.features.index(f):
                    break
                c = QCheckBox(g["name"])
                c.setChecked(g["id"] in f.get("features", []))

                def tog(v, gid=g["id"]):
                    self.snapshot()
                    cur = [x for x in f.get("features", []) if x != gid]
                    f["features"] = cur + [gid] if v else cur
                    self.update_all()
                c.toggled.connect(tog)
                form.addRow(c)
        if k == "mirror":
            pl = f.get("plane") or {"base": "Right"}
            cbp = QComboBox()
            opts = [("Front", "Front plane"), ("Top", "Top plane"), ("Right", "Right plane"), ("face", "A flat face")]
            opts += [("ref:" + g["id"], g["name"]) for g in d.features if g["kind"] == "refplane" and d.features.index(g) < d.features.index(f)]
            for v, t in opts:
                cbp.addItem(t, v)
            cur = pl.get("base", "ref:" + pl["ref"] if "ref" in pl else "face")
            cbp.setCurrentIndex(max(0, [o[0] for o in opts].index(cur) if cur in [o[0] for o in opts] else 0))

            def chp(_i):
                v = cbp.currentData()
                if v == "face":
                    if self.sel_face is None or self.sel_face.get("ref") is None:
                        self.say("Click a flat face of the part first, then choose this.")
                        self.show_props()
                        return
                    newp = {"face": self.sel_face["ref"]}
                elif v.startswith("ref:"):
                    newp = {"ref": v[4:]}
                else:
                    newp = {"base": v}
                self.snapshot()
                f["plane"] = newp
                self.update_all()
            cbp.currentIndexChanged.connect(chp)
            form.addRow("Mirror about", cbp)
            return
        axes = [("X", "X"), ("Y", "Y"), ("Z", "Z"), ("edge", "Selected edge")]
        for kk, vv in (("count2", "2"), ("spacing2", "10"), ("dir2", "Y"), ("angle", "360")):
            f.setdefault(kk, vv)
        if f.get("ptype") == "linear":
            self.combo(form, "Direction", f, "dir1", axes, "X")
            self.expr_edit(form, "Copies", f, "count")
            self.expr_edit(form, "Spacing (mm)", f, "spacing")
            self.check(form, "Reverse direction", f, "reverse")
            self.check(form, "Second direction", f, "dir2_on")
            if f.get("dir2_on"):
                self.combo(form, "  Direction 2", f, "dir2", axes[:3], "Y")
                self.expr_edit(form, "  Copies 2", f, "count2")
                self.expr_edit(form, "  Spacing 2 (mm)", f, "spacing2")
        else:
            self.combo(form, "Axis", f, "axis", axes, "Z")
            self.expr_edit(form, "Copies", f, "count")
            self.expr_edit(form, "Angle (deg)", f, "angle")
            self.check(form, "Reverse direction", f, "reverse")
        if "edge" in (f.get("dir1"), f.get("axis")):
            form.addRow(QLabel("Edge: " + ("chosen" if f.get("edge1") else "none yet - click an edge in the view, then press the button")))
            b = QPushButton("Use the selected edge")

            def usee():
                if not self.sel_edges:
                    self.say("Click an edge of the part first.")
                    return
                self.snapshot()
                f["edge1"] = self.sel_edges[0]
                self.update_all()
            b.clicked.connect(usee)
            form.addRow(b)

    def check(self, form, label, feat, key):
        c = QCheckBox()
        c.setChecked(bool(feat.get(key)))

        def tog(v):
            self.snapshot()
            feat[key] = bool(v)
            self.update_all()
        c.toggled.connect(tog)
        form.addRow(label, c)

    def show_props(self):
        self.clear_props()
        panel = self.ed is not None and self.ed.active and self.ed.panel is not None
        pat = self.ed is not None and self.ed.active and self.ed.pat is not None
        off = self.ed is not None and self.ed.active and self.ed.off is not None
        txp = self.ed is not None and self.ed.active and self.ed.tx is not None
        self.b_ok.setVisible(not (panel or pat or off or txp))     # the Add Relation / Dimension, Sketch Pattern, Offset Entities and Text panels have their own OK and Cancel
        self.b_cancel.setVisible(not (panel or pat or off or txp))
        if panel:
            self.panel_widgets = sketch_rel_ui.fill(self, self.ed)
            return
        if pat:
            self.panel_widgets = sketch_pattern_ui.fill(self, self.ed)
            return
        if off:
            self.panel_widgets = sketch_offset_ui.fill(self, self.ed)
            return
        if txp:
            self.panel_widgets = self.ed.tx_ui = sketch_text_ui.fill(self, self.ed)
            return
        d = self.doc
        f = d.feature(self.sel) if self.sel else None
        box = QWidget()
        form = QFormLayout(box)
        form.setContentsMargins(0, 0, 0, 0)
        self.props_lay.addWidget(box)
        if f is None:
            self.props_title.setText("Properties")
            msg = "Plane " + self.sel_plane + "  -  press Sketch." if self.sel_plane else (
                "Face selected  -  press Sketch to draw on it." if self.sel_face else (
                    f"{len(self.sel_edges)} edge(s) selected  -  press Fillet or Chamfer." if self.sel_edges else "Nothing selected."))
            form.addRow(QLabel(msg))
            return
        self.props_title.setText(f"{f['name']}  ({f['kind']})")
        st = d.status.get(f["id"], "")
        waiting = (f["kind"] in ("fillet", "chamfer") and not f.get("edges")) or "pick the face to extrude up to" in st or part_flatten.waiting(st) or part_weld.waiting(st)
        if st.startswith("error") and not waiting:
            lab = QLabel(st)
            lab.setStyleSheet("color:#c00000;")
            lab.setWordWrap(True)
            form.addRow(lab)
        k = f["kind"]
        if k == "sketch":
            pl = f["plane"]
            form.addRow("On", QLabel(pl["base"] + " plane" if "base" in pl else (d.feature(pl["ref"]) or {"name": "a deleted plane"})["name"] if "ref" in pl else "a face"))
            if "base" in pl:
                self.expr_edit(form, "Offset", pl, "offset") if "offset" in pl else None
            self.sketch_table(f)
        elif k in ("extrude", "cut"):
            self.extrude_panel(form, f)
        elif k in ("revolve", "revolve_cut"):
            self.revolve_panel(form, f)
        elif k == "partgen":
            self.partgen_panel(form, f)
        elif k == "flatten":
            self.flatten_panel(form, f)
        elif k == "weld":
            self.weld_panel(form, f)
        elif k in ext.KIND_ADDON:                                  # a kind another add-on brought (the Fencing Generator add-on's wire mesh panel)
            self.addon_feature_panel(form, f)
        elif k == "imported":
            self.imported_panel(form, f)
        elif k in ("sweep", "sweep_cut"):
            self.sweep_panel(form, f)
        elif k in ("loft", "loft_cut"):
            self.loft_panel(form, f)
        elif k in ("pattern", "mirror"):
            self.repeat_panel(form, f)
        elif part_refgeo.is_ref(f):
            self.ref_panel(form, f)
        else:
            self.expr_edit(form, "Radius (mm)" if k == "fillet" else "Distance (mm)", f, "size")
            self.edge_list_panel(form, f)

    def set_free_motion(self, on):
        self.free_motion = bool(on)
        if self.ed is not None:
            self.ed.redraw()

    def sketch_table(self, sk):
        """Properties of a sketch: how well it is defined, its dimensions (editable) and its relations (deletable)."""
        d = self.doc
        m, rep = d.models.get(sk["id"]), d.reports.get(sk["id"])
        if m is None:
            return
        lab = QLabel(("CONFLICT: some relations fight each other (shown red)." if rep.conflicts else
                      "Fully defined." if rep.dof == 0 else f"Under defined: {rep.dof} degrees of freedom left.") if rep else "")
        lab.setStyleSheet("font-weight:bold; color:" + ("#c00000" if rep and rep.conflicts else "#1a7f1a" if rep and rep.dof == 0 else "#1f4fb4"))
        self.props_lay.addWidget(lab)
        fm = QCheckBox("Show free motion")
        fm.setToolTip("Light up the points that can still move and draw an arrow along each free direction, so you know where to add a constraint")
        fm.setChecked(bool(getattr(self, "free_motion", False)))
        fm.toggled.connect(self.set_free_motion)
        self.props_lay.addWidget(fm)
        if self.ed is not None:
            self.ed.hl = set()
        dims = [c for c in m.cons if c["type"] in sketch_edit.DIMS]
        vhead = "Value / equation" + ("" if unitctl.is_mm() else f" ({unitctl.length_unit()})")
        t = sketch_tables.ConTable(["Dimension", vhead], editable=(0, 1))
        rows, tips = [], {}
        for c in dims:
            ang = c["type"] == "dim_ang"
            if c.get("expr"):
                shown = unitctl.expr_to_display(str(c["expr"]), "number" if ang else "length")
            else:
                shown = f"{(c['value'] if ang else unitctl.to_disp(c['value'])):.6g}"
            rows.append((c["id"], [str(c.get("name", c["type"])), shown]))
            tips[c["id"]] = c["type"] + "  -  double-click to rename or change; the name can be used in formulas and is listed in Configurations"
        t.fill(rows, tips)
        ids = [c["id"] for c in dims]
        shown_txt = {(r, 1): rows[r][1][1] for r in range(len(rows))}

        def edited(item):
            r = item.row()
            if item.column() == 1 and item.text() != shown_txt.get((r, 1)):
                self.set_sketch_dimension(sk["id"], ids[r], item.text())
            elif item.column() == 0 and item.text() != str(dims[r].get("name", dims[r]["type"])):
                self.snapshot()
                try:
                    self.doc.rename_dimension(sk["id"], ids[r], item.text())
                except pm.ModelError as ex:
                    self.undo_pop()
                    self.say(f"Not renamed: {ex}")
                    self.show_props()
                    return
                self.doc.models.pop(sk["id"], None)
                self.update_all()
        t.itemChanged.connect(edited)
        t.setItemDelegateForColumn(1, suggest.SuggestDelegate(self.suggest_names, t))
        rels, pat_n = [], {}
        for c in m.cons:                                  # a sketch pattern's relations are one row ("pattern": how many it holds)
            if c["type"] in sketch_edit.DIMS:
                continue
            g = c.get("pat")
            if g is not None:
                pat_n[g] = pat_n.get(g, 0) + 1
                if pat_n[g] > 1:
                    continue
            rels.append(c)
        rt = sketch_tables.ConTable(["Relation", "Applies to", ""])
        rt.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        rt.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        rt.fill([(c["id"], ["pattern", f"{sum(1 for x in m.cons if x.get('pat') == c['pat'])} relations", ""] if c.get("pat") is not None else
                 [c["type"], " ".join(k + str(i) for k, i in c["refs"]), "auto" if c.get("auto") else ""]) for c in rels])
        self.sk_tables = {"dims": t, "rels": rt, "sid": sk["id"]}

        def lit(table, which):
            """A row was selected in a table: light up what it concerns in the sketch."""
            if self.ed is None or not self.ed.active or self.ed.sk_id != sk["id"]:
                return
            picked = table.selected_ids()
            other = self.sk_tables["rels" if which == "dims" else "dims"]
            other.blockSignals(True)
            other.clearSelection()
            other.blockSignals(False)
            cons = [m.con_by_id(i) for i in picked]
            cons += [x for c in list(cons) if c and c.get("pat") is not None for x in m.cons if x.get("pat") == c["pat"] and x is not c]
            self.ed.hl = {tuple(r) for c in cons if c for r in c["refs"]}
            self.ed.sel = [("con", i) for i in picked] if which == "dims" else []
            self.ed.redraw()
            if picked:
                self.say(f"{len(picked)} {'dimension' if which == 'dims' else 'relation'}(s) selected - lit in the sketch; Delete removes them.")
        t.itemSelectionChanged.connect(lambda: lit(t, "dims"))
        rt.itemSelectionChanged.connect(lambda: lit(rt, "rels"))
        self.props_lay.addWidget(sketch_tables.panel(f"Dimensions ({len(dims)}):", t, "Delete selected dimension(s)",
                                                     lambda: self.delete_sketch_rows(t)))
        self.props_lay.addWidget(sketch_tables.panel(f"Relations ({len(rels)}):", rt, "Delete selected relation(s)",
                                                     lambda: self.delete_sketch_rows(rt)))

    def delete_key(self):
        fw = QApplication.focusWidget()
        if fw is not None and fw.property("sk_table") and fw.state() != QAbstractItemView.State.EditingState:
            self.delete_sketch_rows(fw)
        elif self.ed is not None and self.ed.active:
            self.ed.delete_selected()

    def delete_sketch_rows(self, table):
        """The Delete button / key of a sketch table."""
        if self.ed is None or not self.ed.active or self.ed.m is None:
            return
        ids = table.selected_ids()
        if not ids:
            self.say("Select a row first.")
            return
        items = [("con", i) for i in ids]
        if not self.ed.confirm_delete(items):
            return
        self.ed.sel, self.ed.hl = [], set()
        self.ed.commit(lambda mm: mm.delete(items))
        self.doc.prune_cfg()
        self.update_all()

    def sync_sketch_tables(self):
        """The selection in the sketch changed: select the matching dimension rows in the table."""
        tabs = getattr(self, "sk_tables", None)
        if not tabs or self.ed is None or not self.ed.active or tabs.get("sid") != self.ed.sk_id:
            return
        try:
            tabs["dims"].select_ids({i for k, i in self.ed.sel if k == "con"})
            tabs["rels"].blockSignals(True)
            tabs["rels"].clearSelection()
            tabs["rels"].blockSignals(False)
        except RuntimeError:
            pass                                                # the tables were rebuilt

    def set_sketch_dimension(self, sid, cid, txt):
        m = self.doc.models.get(sid)
        c = m.con_by_id(cid) if m else None
        if not c:
            return
        self.snapshot()
        try:
            expr, val = sketch_edit.SketchEditor.dim_from_text(m, txt, c["value"], c["type"])
        except ValueError as ex:
            self.undo_pop()
            self.say(str(ex))
            return
        c["value"] = val
        if expr:
            c["expr"] = expr
            if expr.isidentifier():
                c["name"] = expr
        else:
            c.pop("expr", None)
        self.finish_sketch_edit(sid)

    def finish_sketch_edit(self, sid):
        import sk_tools
        self.doc.reports[sid] = sk_tools.solve_model(self.doc.models[sid])
        self.doc.store_sketch(sid)
        self.update_all()

    def cfg_model(self):
        return self.doc

    def cfg_choices(self, key):
        return None

    def cfg_candidates(self):
        return self.doc.cfg_candidates()

    def config_changed(self):
        self.update_all(keep_props=True)

    def display_items(self):
        return [(self.title().rsplit(".", 1)[0], self.doc.display, None, view3d.part_rgb(), material_look.look_of((self.doc.material or {}).get("name", "")))]

    def display_changed(self):
        self.draw()
        self.disp_panel.refresh()

    def display_live(self):
        a = self.actor_part
        if a is not None:
            try:
                a.prop.opacity = float(self.doc.display.get("opacity", 1.0))
                self.plotter.render()
            except Exception:
                pass

    def settings_changed(self, keys):
        """File > Settings was changed: the view is redrawn with the new accuracy / line values."""
        keys = set(keys)
        if keys & {"edge_gap", "surf_gap", "line_px", "part_color", "hover_color", "select_color", "shadow", "shading"} and self.plotter is not None:
            try:
                self.draw()
            except Exception:
                pass
        if self.ed is not None and self.ed.active and keys & {"snap_px", "pick_px", "label_px", "dim_line_px", "dim_line_style", "ext_line_px", "ext_line_style", "ext_gap_pct", "ext_over_pct", "arrow_pct", "arrow_style", "text_pt", "dim_color", "dim_sel_color"}:
            self.ed.redraw()

    def show_units_label(self, *_a):
        """The unit code at the bottom right (MMGS / IPS ...) follows the unit system chosen in File > Units."""
        self.units_label.setText(f"   {unitctl.system_code()}   ")
        self.units_label.setToolTip(unitctl.system_tip())

    def units_changed(self, *_a):
        """File > Units was changed: everything that shows a length is redrawn in the new unit (nothing stored changes)."""
        self.show_units_label()
        self.measure_unit = unitctl.length_unit()
        if self.mass_dialog is not None:
            self.mass_dialog.units_changed()
        if self.section_dialog is not None:
            self.section_dialog.units_changed()
        if self.measure_panel is not None:
            self.measure_panel.units_changed()
        self.refresh_tree()
        self.refresh_globals()
        try:
            self.cfg_panel.refresh()
        except Exception:
            pass
        self.show_props()
        if self.ed is not None and self.ed.active:
            self.ed.redraw()
        if self.doc.solid is not None:
            self.say(f"Units: {unitctl.length_unit()}  -  volume {unitctl.volume_text(self.doc.solid.volume, 5)}")

    def refresh_globals(self):
        """The Globals table.  A 'length' global is shown in the current unit (File > Units) although it is kept in mm; a 'number'
        (a count, a ratio) or an 'angle' is shown as it is."""
        self.busy = True
        t = self.gtab
        t.setRowCount(len(self.doc.params))
        t.setHorizontalHeaderLabels(["Name", f"Equation ({unitctl.length_unit()})", "Value", "Type"])
        src = self.doc.cfg.get("src")
        driven = {k for k in self.doc.params if src and f"g:{k}" in (src.get("keys") or ())}      # globals a sheet drives (cfg_link.py): shown, not edited here
        for r, (k, e) in enumerate(self.doc.params.items()):
            kind = self.doc.param_kinds.get(k, "length")
            t.setItem(r, 0, QTableWidgetItem(k))
            t.setItem(r, 1, QTableWidgetItem(unitctl.expr_to_display(str(e), kind)))
            if k in driven:
                tip = (f"{k} comes from the tab '{src.get('section') or 'sheet'}' of the Master '{src.get('block') or 'Master'}': change it there" if src.get("master")
                       else f"{k} is driven by the sheet table '{src.get('section') or 'sheet'}': change it there")
                for col in (0, 1):
                    it = t.item(r, col)
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    it.setForeground(QBrush(config_panels.LOCK_TEXT))
                    it.setBackground(QBrush(config_panels.LOCK_FILL))
                    it.setToolTip(tip)
                t.item(r, 0).setIcon(config_panels.lock_icon())
            val = self.doc.values.get(k)
            if val is not None and kind == "length":
                val = unitctl.to_disp(val)
            v = QTableWidgetItem(f"{val:.6g}" if val is not None else "?")
            v.setFlags(Qt.ItemFlag.ItemIsEnabled)
            t.setItem(r, 2, v)
            cb = QComboBox()
            cb.addItems(["length", "number", "angle"])
            cb.setCurrentText(kind)
            cb.setToolTip("length: shown in the program's unit (File > Units).  number / angle: never converted (a count, a ratio, degrees)")
            cb.currentTextChanged.connect(lambda txt, k=k: self.global_kind(k, txt))
            if k in driven:
                cb.setEnabled(False)
            t.setCellWidget(r, 3, cb)
        self.busy = False

    def global_kind(self, name, kind):
        """The Type of a global was changed: its number is kept (in mm / as it is) and only its meaning changes."""
        if self.busy:
            return
        self.snapshot()
        if kind == "length":
            self.doc.param_kinds.pop(name, None)
        else:
            self.doc.param_kinds[name] = kind
        self.update_all(keep_props=True)

    def global_edited(self, _item):
        if self.busy:
            return
        old_names = list(self.doc.params)
        row_names = [(self.gtab.item(r, 0).text() if self.gtab.item(r, 0) else "").strip() for r in range(self.gtab.rowCount())]
        if len(row_names) == len(old_names):
            diff = [i for i, (a, b) in enumerate(zip(old_names, row_names)) if a != b]
            if len(diff) == 1 and row_names[diff[0]]:
                self.snapshot()
                try:
                    self.doc.rename_global(old_names[diff[0]], row_names[diff[0]])
                except pm.ModelError as ex:
                    self.undo_pop()
                    self.say(f"Not renamed: {ex}")
                    self.refresh_globals()
                    return
                self.say(f"Renamed {old_names[diff[0]]} to {row_names[diff[0]]}; the formulas and Configurations that used it follow.")
                self.update_all(keep_props=True)
                return
        self.snapshot()
        new, old = {}, self.doc.params
        shown = {}
        for r in range(self.gtab.rowCount()):
            k = (self.gtab.item(r, 0).text() if self.gtab.item(r, 0) else "").strip()
            e = (self.gtab.item(r, 1).text() if self.gtab.item(r, 1) else "").strip()
            if k and k.isidentifier():
                kind = self.doc.param_kinds.get(k, "length")
                if k in old and e == unitctl.expr_to_display(str(old[k]), kind):
                    new[k] = old[k]                                # not edited: keep the stored text exactly
                else:
                    new[k] = unitctl.expr_from_display(e, kind) if e else "0"
        self.doc.param_kinds = {k: v for k, v in self.doc.param_kinds.items() if k in new}
        self.doc.params = new
        self.update_all(keep_props=True)

    def global_add(self):
        self.snapshot()
        n = 1
        while f"P{n}" in self.doc.params:
            n += 1
        self.doc.params[f"P{n}"] = unitctl.expr_from_display("10")        # 10 in the current unit, kept in mm
        self.update_all(keep_props=True)

    def global_del(self):
        r = self.gtab.currentRow()
        if r >= 0 and self.gtab.item(r, 0):
            name = self.gtab.item(r, 0).text()
            src = self.doc.cfg.get("src")
            if src and f"g:{name}" in (src.get("keys") or ()):
                self.say(f"{name} is driven by the sheet table '{src.get('section') or 'sheet'}': change it there")
                return
            self.snapshot()
            self.doc.params.pop(name, None)
            self.update_all(keep_props=True)

    # ------------------------------------------------------------------ rebuild + draw
    def update_all(self, fit=False, keep_props=False, light=False):
        """Rebuild and redraw.  light=True (an edit inside a sketch): only the sketch is rebuilt and drawn - the feature tree and the 3D part
        are rebuilt once, when the sketch is left (or before anything needs the part: Save, Export, mass properties ...)."""
        self.rec_ver += 1
        if light and self.ed is not None and self.ed.active and self.ed.sk_id and self.doc.feature(self.ed.sk_id) is not None:
            self.doc.rebuild_sketch(self.ed.sk_id)
            self.stale = True
            self.refresh_globals()
            if not keep_props:
                self.show_props()
            self.rescale_planes()
            self.ed.redraw()
            self.refresh_block()
            return
        self.stale = False
        busy = part_weld.busy_start(self)
        try:
            self.doc.rebuild()
        finally:
            part_weld.busy_end(busy)
        if self.ed is not None and self.ed.active and (self.doc.feature(self.ed.sk_id) is None or self.ed.sk_id not in self.doc.planes):
            self.ed.end()
            self.mode_label.setText("Editing Part")
            self.ribbon.setCurrentIndex(0)
        errs = [f"{f['name']}: {s[7:]}" for f in self.doc.features for s in [self.doc.status.get(f["id"], "")] if s.startswith("error")]
        self.refresh_tree()
        self.refresh_globals()
        self.cfg_panel.refresh()
        self.disp_panel.refresh()
        if not keep_props:
            self.show_props()
        self.draw(fit)
        if errs:
            self.say("Rebuild error - " + errs[0])
        elif self.doc.solid is not None:
            self.say(f"Rebuilt: {len([f for f in self.doc.features if self.doc.status.get(f['id']) == 'ok'])} features, "
                     f"volume {unitctl.volume_text(self.doc.solid.volume, 5)}")
        self.refresh_block()

    # ------------------------------------------------------------------ the fixed block (ui_kit.QuickBlock): its light and its Update
    def block_light(self):
        """(state, text) of the stoplight: red when a feature failed to build, amber when edits are not built yet, green when the part is built, no lamp for a part with no feature."""
        d = self.doc
        bad = [f for f in d.features if str(d.status.get(f["id"], "")).startswith("error")]
        if bad:
            return "failed", f"The last rebuild failed: {bad[0]['name']}. Press to rebuild."
        if not d.features:
            return "off", "Nothing to rebuild yet: the part has no feature"
        if self.stale:
            return "stale", "Edits are not built yet: press to rebuild (Ctrl+B)"
        return "ok", "Up to date: the part is built"

    def block_update(self):
        """The light was pressed.  A window that belongs to a block of a Workbench project updates that block and what feeds it; a window of its own rebuilds (Ctrl+B)."""
        wb = self.depends_on() if getattr(self, "in_block", False) and callable(getattr(self, "depends_on", None)) else None
        nid = next((k for k, e in getattr(wb, "editors", {}).items() if e is self), None) if wb is not None else None
        if wb is not None and nid is not None and hasattr(wb, "update_block_chain"):
            wb.update_block_chain(nid)
            return
        sh = self.window()
        if hasattr(sh, "rebuild") and hasattr(sh, "acts"):
            sh.rebuild()
        else:
            (self.refresh_parts if hasattr(self, "refresh_parts") else self.update_all)()

    def refresh_block(self):
        b = getattr(self, "quick_block", None)
        if b is not None:
            b.refresh()

    def shown_solid(self):
        """The solid drawn in the view: the part (while a fillet / chamfer is selected it shows the rounded result, as a preview)."""
        info = self.preview_info()
        return info["before"] if info is not None else self.doc.solid

    def pick_solid(self):
        """The solid whose edges can be picked: the part, or - while a fillet / chamfer is selected - the part before it."""
        d = self.doc
        info = self.preview_info()
        if info is not None:                               # a feature is being previewed: its edges / faces are those of the part before it
            return info["before"]
        f = d.feature(self.sel) if self.sel else None
        if f is not None and f["kind"] in ("fillet", "chamfer", "weld") and d.status.get(f["id"]) == "ok":
            i = d.features.index(f)
            return d.after.get(d.features[i - 1]["id"]) if i > 0 else None
        return d.solid

    # ------------------------------------------------------------------ what is shown
    def sketch_flag(self, f):
        """The sketch's own checkbox in the tree (a sketch no feature uses is on by default, one a feature uses is off)."""
        if f.get("show") is not None:
            return bool(f["show"])
        return not any(f["id"] in self.doc.feature_sketches(g) for g in self.doc.features)

    def sketch_shown(self, f):
        """Is the sketch drawn?  Show > Sketches off hides all of them; with it on, each sketch's checkbox in the tree decides.
        Selecting a sketch does not show it.  Only the sketch that is open for editing is always drawn (by the sketch editor)."""
        if self.ed is not None and self.ed.active and self.ed.sk_id == f["id"]:
            return True
        cur = self.doc.feature(self.sel) if self.sel else None
        if cur is not None and cur["kind"] != "sketch" and self.left.currentIndex() == 1 and f["id"] in self.doc.feature_sketches(cur):
            return True                                     # the sketch a feature is being made from stays visible while its panel is open
        return bool(self.vis["sketches"]) and self.sketch_flag(f)

    def set_show(self, key, on):
        self.vis[key] = bool(on)
        paths.qsettings().setValue("show_" + key, "1" if on else "0")
        self.refresh_tree()
        self.draw()

    def tree_check(self, item, _col=0):
        """The checkbox of a sketch / plane / origin in the tree."""
        if self.busy:
            return
        kind, key = item.data(0, Qt.ItemDataRole.UserRole) or (None, None)
        on = item.checkState(0) == Qt.CheckState.Checked
        if kind == "plane":
            self.plane_show[key] = on
        elif kind == "origin":
            self.show_origin_item = on
        elif kind == "feature":
            f = self.doc.feature(key)
            if f is not None and (f["kind"] == "sketch" or part_refgeo.is_ref(f)):
                f["show"] = on
        self.draw()

    @staticmethod
    def merged_lines(polys):
        """Many polylines -> one PolyData (one actor draws them all: much faster than one actor each)."""
        polys = [p for p in polys if len(p) >= 2]
        if not polys:
            return None
        pts = np.vstack(polys)
        cells, off = [], 0
        for p in polys:
            cells += [len(p)] + list(range(off, off + len(p)))
            off += len(p)
        pd = pv.PolyData()
        pd.points = pts
        pd.lines = np.array(cells)
        return pd

    def edge_pts(self, ref, solid, n=24):
        e = self.doc.resolve_edge(ref, solid)
        return np.array([tuple(e.position_at(j / (n - 1))) for j in range(n)])

    # ------------------------------------------------------------------ how big the part is: Zoom to Fit and the size of the origin planes
    def model_bounds(self):
        """(xmin, xmax, ymin, ymax, zmin, zmax) of what is in the view: the part (or the part before a feature being previewed), the bodies of that
        preview, the sketches that are drawn and the sketch that is open.  None while there is nothing yet (then the origin planes are all there is)."""
        boxes = []
        if self.view_cells is not None and self.view_cells.n_points:
            boxes.append(tuple(self.view_cells.bounds))
        info = self.preview_info()
        if info is not None:
            for shape, _col in info["parts"]:
                try:
                    b = shape.bounding_box()
                    boxes.append((b.min.X, b.max.X, b.min.Y, b.max.Y, b.min.Z, b.max.Z))
                except Exception:
                    pass
        d = self.doc
        for f in d.features:
            if f["kind"] == "sketch" and d.status.get(f["id"]) == "ok" and not (self.ed is not None and self.ed.active and self.ed.sk_id == f["id"]) \
                    and self.sketch_shown(f):
                for p in d.sketch_lines(f):
                    if len(p):
                        boxes.append((p[:, 0].min(), p[:, 0].max(), p[:, 1].min(), p[:, 1].max(), p[:, 2].min(), p[:, 2].max()))
        if self.ed is not None and self.ed.active:
            b = self.ed.world_bounds()
            if b is not None:
                boxes.append(b)
        if not boxes:
            return None
        a = np.array(boxes, float)
        return (a[:, 0].min(), a[:, 1].max(), a[:, 2].min(), a[:, 3].max(), a[:, 4].min(), a[:, 5].max())

    def plane_size(self, b=None, has_solid=None):
        """Side of the Front / Top / Right planes and length scale of the origin axes: they grow with the part and with the sketches (and always
        take in the origin), so they never end up a speck beside a large sketch."""
        b = self.model_bounds() if b is None else b
        if has_solid is None:
            has_solid = self.view_cells is not None
        if b is None:
            return 30.0
        ext = max(max(b[1], 0.0) - min(b[0], 0.0), max(b[3], 0.0) - min(b[2], 0.0), max(b[5], 0.0) - min(b[4], 0.0))
        return 0.75 * max(ext, 10.0) if has_solid else max(30.0, 1.25 * ext)

    def rescale_planes(self):
        """The sketch grew or shrank: the origin planes and axes follow (they are centred on the origin, so scaling the actors is exact)."""
        if self.plotter is None or not getattr(self, "actor_planes", None) and not getattr(self, "actor_origin", None):
            return
        drawn = getattr(self, "plane_drawn", None)
        if not drawn:
            return
        new = self.plane_size()
        if abs(new - drawn) < 0.02 * drawn and getattr(self, "plane_k", 1.0) == 1.0:
            return
        k = new / drawn
        if abs(k - getattr(self, "plane_k", 1.0)) < 0.02 * k:
            return
        self.plane_k = k
        for a in (list(self.actor_planes.values()) + list(getattr(self, "actor_plane_edges", {}).values()) + list(getattr(self, "actor_origin", []))):
            try:
                a.SetScale(k, k, k)                               # the outline and the letter are part of the plane's meshes, so they grow with it
            except Exception:
                pass

    def fit_view(self):
        """Zoom to Fit: the whole part and the sketches (and, in a sketch, the sketch) fill the view, from the direction the camera looks now.  An empty
        part fits the origin planes."""
        pl = self.plotter
        if pl is None:
            return
        b = self.model_bounds()
        if b is None:
            pl.reset_camera()
            pl.render()
            return
        view3d.fit_box(pl, b[0::2], b[1::2])
        pl.render()
        self.note_fit()

    def zoom_fit(self):
        self.fit_view()

    def sharp_flags(self, solid):
        """A bool per edge of `solid` (in the order of d.edge_lines): True = sharp, False = tangent; None when it cannot be told.  Kept for the solid."""
        c = self._sharp_cache
        if c is None or c[0] is not solid:
            try:
                flags = motionlines.edge_sharpness(solid)
            except Exception:
                flags = None
            c = self._sharp_cache = (solid, flags)
        return c[1]

    def set_outlines(self, solid, line_actor):
        """Give the part that was just drawn to the outline layer: while the view stands still it shows outlines found in a picture of the part (outlines.py,
        VW-10), while the view moves it shows `line_actor`, the lines in space."""
        ol = self.outlines
        if ol is None or self.view_cells is None:
            return
        try:
            c = self._pair_cache
            if c is None or c[0] is not solid:
                c = (solid, outlines.face_pairs(list(solid.faces())))
                self._pair_cache = c
            m = self.view_cells
            ol.set_scene([(m, np.asarray(m.cell_data["face"], dtype=np.int64), None)], c[1], [line_actor])
        except Exception:
            ol.clear()

    @view3d.one_draw                                          # drawn once at the end, not after every piece (AUD-2)
    def draw(self, fit=False):
        pl = self.plotter
        if pl is None:
            return
        try:
            self.cam = None if fit else pl.camera_position
        except Exception:
            self.cam = None
        pl.clear()
        pl.add_axes()
        if self.hover_layer is not None:
            self.hover_layer.actor, self.hover_layer.key = None, None
        if self.pivot_layer is not None:
            self.pivot_layer.actor, self.pivot_layer.key = None, None
        if self.shadow is not None:
            self.shadow.actor = None
        d = self.doc
        solid = self.shown_solid()
        if self.sel_sig is not solid:                              # a selected point or body belongs to the solid it was picked on
            self.sel_points, self.sel_body, self.sel_sig = [], False, None
        pick = self.pick_solid()
        self.actor_part, self.view_cells, self.edge_polys = None, None, []
        if self.outlines is not None:
            self.outlines.clear()
        if solid is not None:
            verts, cells, face_id, off = [], [], [], 0
            for i, v, t in d.mesh(solid):
                verts.append(v)
                cells.append(np.hstack([np.full((len(t), 1), 3), t + off]).ravel())
                face_id += [i] * len(t)
                off += len(v)
            if verts:
                m = pv.PolyData(np.vstack(verts), np.concatenate(cells))
                m.cell_data["face"] = np.array(face_id)
                self.view_cells = m
                shaded = view3d.shading_on()
                if shaded:                                                  # File > Settings > Shading and lighting
                    view3d.smooth_normals(m, face_id)
                self.actor_part = pl.add_mesh(m, color=d.display.get("color") or view3d.part_rgb(), opacity=self.part_opacity(),
                                              smooth_shading=False, pickable=True, show_edges=False, reset_camera=False,
                                              **view3d.surface_style())
                if shaded:
                    try:
                        self.actor_part.prop.SetInterpolationToPhong()
                    except Exception:
                        pass
                if self.lighting is not None:
                    self.lighting.apply(float(np.linalg.norm(np.array(m.bounds[1::2]) - np.array(m.bounds[0::2]))))
                if self.measuring:
                    for it in self.meas_items:
                        if it["kind"] == "face":
                            cs = np.where(np.array(face_id) == it["idx"])[0]
                            if len(cs):
                                add_face_highlight(pl, m.extract_cells(cs), view3d.select_rgb())
                if self.sel_face is not None and solid is d.solid:
                    cs = np.where(np.array(face_id) == self.sel_face["index"])[0]
                    if len(cs):
                        add_face_highlight(pl, m.extract_cells(cs), view3d.select_rgb())
                if self.sel_body:
                    add_face_highlight(pl, m, view3d.select_rgb())
                if self.sel_points:
                    pl.add_mesh(pv.PolyData(np.array([it["pt"] for it in self.sel_points], float)), color=view3d.hover_rgb(), point_size=12,
                                render_points_as_spheres=True, lighting=False, pickable=False, reset_camera=False)
                if self.shadow is not None:
                    self.shadow.update([(m, None)])
            elif self.shadow is not None:
                self.shadow.clear()
        if pick is not None:
            self.edge_polys = d.edge_lines(pick)
            if self.vis["edges"]:
                if pick is solid:        # the lines in space look like those of the picture: sharp edges dark, tangent ones lighter, as thin
                    ml = motionlines.build(self.edge_polys, self.sharp_flags(solid))
                    line_actor = pl.add_mesh(ml, scalars="rgb", rgb=True, line_width=outlines.WIDTH_PER_LINE_PX * settings.get("line_px"), pickable=False,
                                             reset_camera=False) if ml is not None else None
                else:
                    ml = self.merged_lines(self.edge_polys)
                    line_actor = pl.add_mesh(ml, color=(0.45, 0.50, 0.60), line_width=0.7 * settings.get("line_px"), pickable=False,
                                             reset_camera=False) if ml is not None else None
                if line_actor is not None:
                    if pick is solid and self.view_cells is not None:      # a view that stands still gets the outlines of a picture of the part instead (outlines.py)
                        self.set_outlines(solid, line_actor)
            f = d.feature(self.sel) if self.sel else None
            hot = list(self.sel_edges) + (list(f["edges"]) if f is not None and f["kind"] in ("fillet", "chamfer", "weld") else [])
            polys = []
            for ref in hot:
                try:
                    polys.append(self.edge_pts(ref, pick))
                except Exception:
                    pass
            ml = self.merged_lines(polys)
            if ml is not None:
                pl.add_mesh(ml, color=view3d.hover_rgb(), line_width=5, pickable=False, reset_camera=False)
        if self.measuring:
            if self.meas_sig is not solid:
                self.meas_sig, self.meas_items, self.meas_segs = solid, [], []
            mp = [self.edge_polys[it["idx"]] for it in self.meas_items if it["kind"] == "edge" and it["idx"] < len(self.edge_polys)]
            ml = self.merged_lines(mp)
            if ml is not None:
                pl.add_mesh(ml, color=view3d.hover_rgb(), line_width=5, pickable=False, reset_camera=False)
            vp = [tuple(it["shape"].center()) for it in self.meas_items if it["kind"] == "vertex"]
            vp += [p for sg in self.meas_segs for p in (tuple(sg[0]), tuple(sg[1]))]
            if vp:
                pl.add_mesh(pv.PolyData(np.array(vp)), color=view3d.hover_rgb(), point_size=11, render_points_as_spheres=True, pickable=False, reset_camera=False)
            ml = self.merged_lines([np.array(sg) for sg in self.meas_segs])
            if ml is not None:
                pl.add_mesh(ml, color=(0.95, 0.45, 0.05), line_width=3, pickable=False, reset_camera=False)
        # sketches (up to the rollback bar): the visible ones, the selected one thicker
        normal, chosen = [], []
        for f in d.features:
            if f["kind"] == "sketch" and d.status.get(f["id"]) == "ok" and not (self.ed is not None and self.ed.active and self.ed.sk_id == f["id"]):
                if self.sketch_shown(f):
                    (chosen if f["id"] == self.sel else normal).extend(d.sketch_lines(f))
        for polys, col, w in ((normal, SKETCH_COL, 2.2), (chosen, SKETCH_SEL, 3.5)):
            ml = self.merged_lines(polys)
            if ml is not None:
                pl.add_mesh(ml, color=col, line_width=w, pickable=False, reset_camera=False)
        # origin planes (small, translucent; click to select) and the origin
        size = self.plane_size(has_solid=solid is not None)
        self.plane_drawn, self.plane_k = size, 1.0
        self.actor_planes, self.actor_origin = {}, []
        self.actor_plane_edges = {}
        if self.vis["planes"]:
            for nm in pm.BASE_PLANES:
                if not self.plane_show.get(nm, True) and self.sel_plane != nm:
                    continue
                sel = self.sel_plane == nm
                # the square, its thin outline and the letter F / T / R cut out of its top right corner (reference planes have names instead)
                a_, e_ = planetag.draw_plane(pl, pv, nm, size / 2, PLANE_COL[nm], 0.45 if sel else 0.12, 2.5 if sel else 1.25, pickable=True)
                self.actor_planes[nm] = a_
                self.actor_plane_edges[nm] = e_
        self.draw_refgeo(pl, pv, solid, size)
        self.draw_preview(pl, pv)
        self.draw_partgen(pl, pv)
        self.draw_flatten(pl, pv)
        self.draw_weld(pl, pv)
        self.draw_section(pl, pv)
        if self.vis["origin"] and self.show_origin_item:
            L = 0.45 * size
            for vec, col in (((L, 0, 0), (0.85, 0.2, 0.2)), ((0, L, 0), (0.2, 0.7, 0.2)), ((0, 0, L), (0.2, 0.35, 0.9))):
                self.actor_origin.append(pl.add_mesh(pv.Line((0, 0, 0), vec), color=col, line_width=2.5, pickable=False, reset_camera=False))
            self.actor_origin.append(pl.add_mesh(pv.PolyData(np.array([[0.0, 0.0, 0.0]])), color=(0.8, 0.15, 0.55), point_size=9, render_points_as_spheres=True,
                                                 pickable=False, reset_camera=False))
        if self.cam is not None:
            pl.camera_position = self.cam
        else:
            pl.camera_position = "iso"
            pl.reset_camera()
            self.fit_view()                                    # opened or asked to fit: the part fills the view, not the planes and axes round it (AUD-8)
        if self.ed is not None and self.ed.active:
            self.ed.redraw()
        else:
            pl.render()

    # ------------------------------------------------------------------ clicks in the view
    # ------------------------------------------------------------------ evaluate: mass properties and measure
    def mass_open(self):
        self.ensure_built()
        if self.doc.solid is None:
            self.say("Make a solid first.")
            return
        if self.mass_dialog is not None:
            self.mass_dialog.close()
        self.mass_dialog = evaluate.MassDialog(self)
        self.mass_dialog.show()

    def measure_toggle(self):
        if self.measuring:
            self.measure_stop()
            return
        if self.ed is not None and self.ed.active:
            self.say("Leave the sketch first.")
            return
        self.measuring = True
        self.tool_wants_general()
        if "measure" in self.act:
            self.act["measure"].setCheckable(True)
            self.act["measure"].setChecked(True)
        self.sel_edges, self.sel_face, self.sel_plane = [], None, None
        if self.measure_panel is None:
            self.measure_panel = evaluate.MeasurePanel(self)
        self.measure_panel.show()
        self.measure_clear()
        self.say("Measure: click points, edges or faces in the view (two items give a distance).")

    def measure_stop(self):
        self.measuring = False
        if "measure" in self.act:
            self.act["measure"].setChecked(False)
        if self.measure_panel is not None:
            self.measure_panel.hide()
        self.meas_items, self.meas_segs = [], []
        self.draw()

    def measure_clear(self):
        self.meas_items, self.meas_segs = [], []
        self.measure_update()

    def measure_update(self):
        if self.measure_panel is None:
            return
        text, self.meas_segs = evaluate.measure_report(self.meas_items, self.measure_panel.options(), unitctl.length_unit())
        self.measure_panel.out.setPlainText(text)
        self.draw()

    def measure_pick(self, x, y):
        solid = self.shown_solid()
        if solid is None or self.ed is None:
            return
        ed = self.ed
        wpp = viewpick.world_per_pixel(self.plotter)
        item = None
        v = self.vertex_at(x, y, 9.0)
        if v is not None:
            item = {"kind": "vertex", "idx": v[0], "shape": v[1]}
        if item is None:
            ei = self.pick_edge(x, y)
            ps = self.pick_solid()
            if ei is not None and ps is not None:
                item = {"kind": "edge", "idx": int(ei), "shape": ps.edges()[ei]}
        if item is None:
            r = self.surface_at(x, y)
            if r is not None and self.actor_part is not None and viewpick.same_actor(self.actor_part, r[1]):
                idx = int(self.view_cells.cell_data["face"][r[2]])
                item = {"kind": "face", "idx": idx, "shape": solid.faces()[idx]}
        if item is None:
            return
        same = [it for it in self.meas_items if it["kind"] == item["kind"] and it["idx"] == item["idx"]]
        if same:
            self.meas_items = [it for it in self.meas_items if it not in same]
        elif len(self.meas_items) >= 2:
            self.meas_items = [item]
        else:
            self.meas_items.append(item)
        self.measure_update()

    def on_click(self, x, y):
        if self.ed is not None and self.ed.active:
            return
        if self.measuring:
            try:
                self.measure_pick(x, y)
            except Exception:
                self.say("Measure failed: " + traceback.format_exc(limit=2))
            return
        shift = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        try:
            self.pick_model(x, y, shift)
        except Exception:
            self.say("Click failed: " + traceback.format_exc(limit=2))

    def context_menu(self, x, y, gpos):
        """Right click in the view."""
        menu = QMenu(self)
        if self.ed is not None and self.ed.active:
            acts = self.ed.context_actions(x, y)
        else:
            ei = self.pick_edge(x, y)
            if not self.sel_edges:
                self.pick_model(x, y)                  # whatever is under the cursor (an edge, a face or a plane) is what the menu is about
            acts = []
            if self.sel_edges:
                acts += [("Fillet", lambda: self.command("fillet")), ("Chamfer", lambda: self.command("chamfer"))]
            if self.sel_face is not None:
                acts += [("Sketch", lambda: self.command("sketch"))]
            elif self.sel_plane is not None and not self.sel_edges:
                acts += [("Sketch", lambda: self.command("sketch"))]
            if not acts:
                acts = [("Sketch", lambda: self.command("sketch"))]
        for label, fn in acts:
            menu.addAction(label).triggered.connect(lambda _c=False, f=fn: f())
        menu.exec(gpos)

    # ------------------------------------------------------------------ picking from the picture of the view (pixelpick.py, VW-11)
    def pixel_view(self):
        """The picture of the view as it stands (outlines.py), ready to answer picks, or None when there is none that fits: the view has just moved or been
        redrawn (the picture is made when it has been still for a moment), the part's lines are off, or the faces shown are not the ones that can be picked
        (a feature is being previewed).  Every pick then falls back on rays and screen distances, as it was before the picture."""
        ol = self.outlines
        if ol is None or self.view_cells is None or self.actor_part is None:
            return None
        pvw = ol.pick_view()
        if pvw is None or not ol.items or ol.items[0][0] is not self.view_cells:
            return None
        if self.pick_solid() is not self.shown_solid():
            return None
        return pvw

    def edge_set(self):
        """The edges of the part in one array for pixelpick (kept while the edge list is the same)."""
        c = getattr(self, "_edge_set", None)
        if c is None or c[0] is not self.edge_polys:
            c = (self.edge_polys, pixelpick.EdgeSet(self.edge_polys))
            self._edge_set = c
        return c[1]

    def vertex_points(self, solid):
        """(vertices, their points (N, 3)) of the solid, kept while it is the same solid."""
        c = getattr(self, "_vert_pts", None)
        if c is None or c[0] is not solid:
            verts = solid.vertices()
            c = (solid, verts, np.array([tuple(v.center()) for v in verts]).reshape(-1, 3))
            self._vert_pts = c
        return c[1], c[2]

    def first_cell(self, face):
        """A cell of the view's mesh that belongs to face number `face` (callers want 'the cell that was hit', and read the face number off it)."""
        c = getattr(self, "_first_cell", None)
        if c is None or c[0] is not self.view_cells:
            ids = np.asarray(self.view_cells.cell_data["face"], dtype=np.int64)
            first = np.full(int(ids.max()) + 2, -1, np.int64)
            u, i = np.unique(ids, return_index=True)
            first[u] = i
            c = (self.view_cells, first)
            self._first_cell = c
        return int(c[1][face]) if 0 <= face < len(c[1]) else -1

    def other_actors(self):
        """The pickable things in the view that are not the part and so are not in the picture: the origin planes and the reference planes, axes and points."""
        acts = list(getattr(self, "actor_planes", {}).values()) + list(getattr(self, "actor_refs", {}).values())
        return [a for a in acts if a is not None]

    def surface_at(self, x, y, wide=True):
        """What viewpick.pick_surface gives - (point in space, actor, cell number) of the surface under the pixel - but taken from the picture of the view
        when there is one: the face the eye sees at that pixel (wide: or, failing that, within a few pixels of it), no ray to miss a thin part and no reach
        that takes the face beside a silhouette.  The planes and reference geometry are not in the picture; a ray finds those, and wins where it is nearer."""
        pvw = self.pixel_view()
        if pvw is None:
            return viewpick.pick_surface(self.plotter, x, y) if wide else viewpick.pick_surface(self.plotter, x, y, wide=False)
        others = self.other_actors()
        reach = pixelpick.FACE_REACH_PX * self.plotter.devicePixelRatioF() if wide else 0.0
        for r_px, wide_ray in ((0.0, False), (reach, True)):          # first what is exactly at the pixel, then (a click) what is within a few pixels of it
            if wide_ray and not wide:
                break
            hit = pvw.face_near(x, y, r_px)
            other = viewpick.pick_among(self.plotter, x, y, others, wide=wide_ray)
            part = None
            if hit is not None:
                cell, pos = self.first_cell(hit[0]), pvw.point_at(hit[2], hit[3])
                if cell >= 0 and pos is not None:
                    part = (tuple(float(c) for c in pos), self.actor_part, cell)
            if part is not None and other is not None:
                return other if pvw.nearer(other[0], part[0]) else part
            if part is not None or other is not None:
                return part or other
        return None

    def pick_edge(self, x, y, reach=None):
        """Index of the edge (in the shown solid) closest to the pixel and not hidden behind the part, or None.  reach: how many pixels away it may be
        (8 when not given; the selector gives a wider one).  With a picture of the view the nearest edge is the one whose nearest VISIBLE point is the
        nearest to the cursor; without one it is the nearest on the screen whose nearest point a ray finds in front."""
        solid = self.pick_solid()
        if solid is None or not self.edge_polys or self.ed is None:
            return None
        ed = self.ed
        tol = (8.0 if reach is None else float(reach)) * self.plotter.devicePixelRatioF()
        pvw = self.pixel_view()
        if pvw is not None:
            got = pvw.nearest_edge(self.edge_set(), x, y, tol)
            return None if got is None else int(got[0])
        cands = []
        for i, pts in enumerate(self.edge_polys):
            try:
                dist, j, t = ed.seg_dist(ed.to_screen(pts), x, y)
            except Exception:
                continue
            if dist <= tol:
                cands.append((dist, i, pts[j] + (pts[j + 1] - pts[j]) * t))
        cands.sort(key=lambda c: c[0])
        wpp = viewpick.world_per_pixel(self.plotter)
        for dist, i, q in cands[:5]:
            if self.actor_part is None or self.pick_solid() is not self.shown_solid():
                return i
            sx, sy = ed.to_screen(q)[0]
            hit = viewpick.pick_actor(self.plotter, sx, sy, self.actor_part)
            if hit is None or np.linalg.norm(np.array(hit) - q) <= max(0.5, 6.0 * wpp):
                return i
        return None

    def vertex_at(self, x, y, reach):
        """(index, vertex) of the corner of the shown solid within `reach` pixels of the cursor and not hidden behind the part, or None."""
        solid = self.shown_solid()
        if solid is None or self.ed is None:
            return None
        verts, pts = self.vertex_points(solid)
        if not verts:
            return None
        pvw = self.pixel_view()
        if pvw is not None:
            got = pvw.nearest_point(pts, x, y, reach * self.plotter.devicePixelRatioF())
            return None if got is None else (got[0], verts[got[0]])
        wpp = viewpick.world_per_pixel(self.plotter)
        scr = np.array(self.ed.to_screen(pts))
        dd = np.hypot(scr[:, 0] - x, scr[:, 1] - y)
        for i in np.argsort(dd)[:3]:
            if dd[i] > reach * self.plotter.devicePixelRatioF():
                break
            hit = viewpick.pick_actor(self.plotter, scr[i][0], scr[i][1], self.actor_part) if self.actor_part is not None else None
            if hit is None or np.linalg.norm(np.array(hit) - pts[i]) <= max(0.5, 6.0 * wpp):
                return int(i), verts[i]
        return None

    # ------------------------------------------------------------------ the geometry selector and the hover outline
    def sel_kind(self):
        """The kind the selector asks for now: General inside a sketch and while rounding (Fillet / Chamfer take edges and faces)."""
        if self.selector is None or (self.ed is not None and self.ed.active):
            return "general"
        f = self.doc.feature(self.sel) if self.sel else None
        if f is not None and f["kind"] in ("fillet", "chamfer"):
            return "general"
        return self.selector.kind

    def selector_changed(self, kind):
        if self.hover_layer is not None:
            self.hover_layer.clear(render=True)
        self.say({"general": "Selecting: whatever is under the cursor.", "point": "Selecting points (corners).", "edge": "Selecting edges.",
                  "face": "Selecting faces.", "body": "Selecting the whole body."}[kind])

    def tool_wants_general(self):
        """A tool that picks several kinds (Measure, Fillet, Chamfer, ...) puts the selector back to General when it starts."""
        if self.selector is not None and self.selector.kind != "general":
            self.selector.set_kind("general")

    def what_is_under(self, x, y, kind=None):
        """What a click at (x, y) would take, by the selector: {"kind": "point" | "edge" | "face" | "body", ...} or None.  Used by the hover outline and
        by the picks, so what lights up is what is picked."""
        if self.plotter is None or self.shown_solid() is None or self.ed is None or self.actor_part is None:
            return None
        kind = kind or self.sel_kind()
        if kind in ("general", "point"):
            v = self.vertex_at(x, y, view3d.pick_px("point") if kind == "point" else view3d.pick_px("general"))
            if v is not None:
                return {"kind": "point", "idx": v[0], "shape": v[1], "pt": tuple(v[1].center())}
            if kind == "point":
                return None
        if kind in ("general", "edge"):
            ei = self.pick_edge(x, y, view3d.pick_px("edge") if kind == "edge" else None)
            ps = self.pick_solid()
            if ei is not None and ps is not None:
                return {"kind": "edge", "idx": int(ei)}
            if kind == "edge":
                return None
        r = self.surface_at(x, y)
        if r is None or not viewpick.same_actor(self.actor_part, r[1]):
            return None
        if kind == "body":
            return {"kind": "body"}
        return {"kind": "face", "idx": int(self.view_cells.cell_data["face"][r[2]])}

    def general_hover_off(self):
        """File > Settings > "Also with the General selector" is off and the selector really is General (not a tool that borrows it: Measure, a fillet)."""
        if settings.get("hover_general") or self.selector is None or self.selector.kind != "general" or self.measuring:
            return False
        f = self.doc.feature(self.sel) if self.sel else None
        return not (f is not None and f["kind"] in ("fillet", "chamfer"))

    def on_hover(self, x, y):
        """The cursor moved over the view: outline what a click would pick (a face by its edges, an edge, a point, a whole body)."""
        hl = self.hover_layer
        if hl is None:
            return
        try:
            if not settings.get("hover") or (self.ed is not None and self.ed.active) or self.general_hover_off():
                if hl.actor is not None:
                    hl.clear(render=True)
                return
            t_pick = diag.tick()
            it = self.what_is_under(x, y)
            diag.since("hover pick (part view)", t_pick)
            key = None if it is None else (it["kind"], it.get("idx"))
            if key == hl.key and (hl.actor is not None or key is None):
                return
            hl.clear()
            hl.key = key
            if it is not None:
                k = it["kind"]
                if k == "face":
                    cs = np.where(np.array(self.view_cells.cell_data["face"]) == it["idx"])[0]
                    if len(cs):
                        hl.show_outline(self.view_cells.extract_cells(cs), key=key)
                elif k == "edge":
                    hl.show_lines(self.merged_lines([self.edge_polys[it["idx"]]]), key=key)
                elif k == "point":
                    hl.show_point(it["pt"], key=key)
                elif k == "body":
                    hl.show_fill(self.view_cells, key=key)
            self.plotter.render()
        except Exception:
            pass

    # ------------------------------------------------------------------ the point the view turns about (nav.py asks for it when the middle button goes down)
    def nav_surface(self, x, y):
        """The world point of the part's surface under the pixel (the zoom goes toward it), or None."""
        if self.actor_part is None:
            return None
        r = self.surface_at(x, y, wide=False)
        return tuple(r[0]) if r is not None and viewpick.same_actor(self.actor_part, r[1]) else None

    def nav_vertex(self, x, y, tries=40):
        """(distance in pixels, index, vertex) of the corner nearest the pixel on the screen (depth does not count) that is not hidden behind the part."""
        solid = self.shown_solid()
        if solid is None or self.ed is None or self.actor_part is None:
            return None
        verts, pts = self.vertex_points(solid)
        if not verts:
            return None
        pvw = self.pixel_view()
        if pvw is not None:
            got = pvw.nearest_visible_point(pts, x, y)
            return None if got is None else (got[1], got[0], verts[got[0]])
        scr = np.array(self.ed.to_screen(pts))
        dd = np.hypot(scr[:, 0] - x, scr[:, 1] - y)
        cam, hpx = self.plotter.camera, self.ed.size_fn()[1]
        for i in np.argsort(dd)[:tries]:
            hit = viewpick.pick_actor(self.plotter, scr[i][0], scr[i][1], self.actor_part)
            if not navpivot.hidden_behind(cam, hit, pts[i], hpx):
                return float(dd[i]), int(i), verts[i]
        return None

    def nav_edge(self, x, y, tries=40):
        """(distance in pixels, index, nearest point of it) of the edge nearest the pixel on the screen that is not hidden behind the part."""
        solid = self.pick_solid()
        if solid is None or not self.edge_polys or self.ed is None or self.actor_part is None:
            return None
        ed = self.ed
        pvw = self.pixel_view()
        if pvw is not None:
            got = pvw.nearest_edge(self.edge_set(), x, y, math.inf)
            return None if got is None else (got[1], got[0], got[2])
        cands = []
        for i, pts in enumerate(self.edge_polys):
            try:
                dist, j, t = ed.seg_dist(ed.to_screen(pts), x, y)
            except Exception:
                continue
            cands.append((dist, i, pts[j] + (pts[j + 1] - pts[j]) * t))
        cands.sort(key=lambda c: c[0])
        check = self.pick_solid() is self.shown_solid()
        cam, hpx = self.plotter.camera, ed.size_fn()[1]
        for dist, i, q in cands[:tries]:
            if not check:
                return dist, i, q
            sx, sy = ed.to_screen(q)[0]
            hit = viewpick.pick_actor(self.plotter, sx, sy, self.actor_part)
            if not navpivot.hidden_behind(cam, hit, q, hpx):
                return dist, i, q
        return None

    def nav_face_at(self, x, y):
        """Number of the face of the part drawn at the pixel, or None."""
        r = self.surface_at(x, y, wide=False)
        if r is None or not viewpick.same_actor(self.actor_part, r[1]):
            return None
        return int(self.view_cells.cell_data["face"][r[2]])

    def nav_face(self, x, y, rmax, near_edge=None):
        """(distance in pixels, face number) of the face drawn nearest the pixel: rings of picks around the cursor out to rmax; failing that the face beside
        the nearest edge."""
        pvw = self.pixel_view()
        if pvw is not None:
            got = pvw.face_nearest(x, y, rmax)
            if got is not None:
                return got[0], got[1]
        size = tuple(self.ed.size_fn())
        found = navpivot.ring_probe(x, y, rmax, self.nav_face_at, size=size) if pvw is None else None
        if found is not None:
            return found[0], found[1]
        if near_edge is not None:
            d, _, q = near_edge
            sx, sy = self.ed.to_screen(q)[0]
            for ox, oy in ((0, 0), (3, 0), (-3, 0), (0, 3), (0, -3)):
                fi = self.nav_face_at(sx + ox, sy + oy)
                if fi is not None:
                    return d, fi
        return None

    def nav_item(self, x, y, kind):
        """Nothing is within reach of the cursor: the feature of this kind (General: any kind) nearest on the screen, as what_is_under would give it, or
        None when nothing of that kind can be seen."""
        size = tuple(self.ed.size_fn())
        corners = navpivot.box_corners(self.view_cells.bounds)
        if not navpivot.screen_box_overlaps(self.ed.to_screen(corners), size):
            return None                                           # the part is not in view at all
        diag = math.hypot(size[0], size[1])
        cands = []
        ne = None
        if kind in ("general", "point"):
            v = self.nav_vertex(x, y)
            if v is not None:
                cands.append((v[0], "point", {"kind": "point", "idx": v[1], "shape": v[2], "pt": tuple(v[2].center())}))
        if kind in ("general", "edge", "face", "body"):
            ne = self.nav_edge(x, y)
            if ne is not None and kind in ("general", "edge"):
                cands.append((ne[0], "edge", {"kind": "edge", "idx": ne[1]}))
        if kind in ("general", "face", "body"):
            rmax = diag if not cands else min(diag, min(c[0] for c in cands) + navpivot.TIE_PX)
            f = self.nav_face(x, y, rmax, ne)
            if f is not None:
                cands.append((f[0], "body" if kind == "body" else "face", {"kind": "body"} if kind == "body" else {"kind": "face", "idx": f[1]}))
        c = navpivot.choose(cands)
        return None if c is None else c[2]

    def nav_feature(self, x, y):
        """The feature the view turns about when the middle button goes down at (x, y): what the selector would take under the cursor, else the one nearest
        on the screen (depth does not count).  None (the view turns about its own centre) while a sketch is open or when nothing is in view."""
        if self.plotter is None or self.ed is None or self.ed.active or self.shown_solid() is None or self.actor_part is None or self.view_cells is None:
            return None
        kind = self.sel_kind()
        it = self.what_is_under(x, y, kind) or self.nav_item(x, y, kind)
        if it is None:
            return None
        k = it["kind"]
        if k == "point":
            c = it["pt"]
        elif k == "edge":
            c = navpivot.bbox_centre(self.edge_polys[it["idx"]])
        elif k == "face":
            c = navpivot.mesh_cells_centroid(self.view_cells, np.where(np.array(self.view_cells.cell_data["face"]) == it["idx"])[0])
        else:
            c = navpivot.bbox_centre(self.view_cells.points)
        return navpivot.Feature(k, c, tag=it)

    def nav_show(self, feat):
        """Draw the feature the view is turning about in the pivot colour (the hover outline gives way to it)."""
        hl, it = self.pivot_layer, feat.tag
        if hl is None:
            return
        if self.hover_layer is not None:
            self.hover_layer.clear()
        k = it["kind"]
        if k == "face":
            cs = np.where(np.array(self.view_cells.cell_data["face"]) == it["idx"])[0]
            if len(cs):
                hl.show_outline(self.view_cells.extract_cells(cs))
        elif k == "edge":
            hl.show_lines(self.merged_lines([self.edge_polys[it["idx"]]]))
        elif k == "point":
            hl.show_point(it["pt"])
        elif k == "body":
            hl.show_fill(self.view_cells)

    def nav_hide(self):
        if self.pivot_layer is not None:
            self.pivot_layer.clear()
        if self.hover_layer is not None:
            self.hover_layer.clear()

    def pick_point_select(self, x, y, shift, it=None):
        it = it or self.what_is_under(x, y, "point")
        if it is None:
            self.sel_points, self.sel_body = ([] if not shift else self.sel_points), False
            self.draw()
            return
        pt = it["pt"]
        same = [q for q in self.sel_points if q["idx"] == it["idx"]]
        self.sel_points = [q for q in self.sel_points if q not in same] if same else (self.sel_points + [it] if shift else [it])
        self.sel_body, self.sel_sig = False, self.shown_solid()
        self.sel_face, self.sel_plane, self.sel_edges = None, None, []
        self.refresh_tree()
        self.show_props()
        self.draw()
        u = unitctl.length_unit()
        self.say("Point selected: (" + ", ".join(f"{unitctl.to_disp(c):.5g}" for c in pt) + f") {u}")

    def pick_body_select(self, x, y):
        it = self.what_is_under(x, y, "body")
        self.sel_body = it is not None
        self.sel_points = []
        self.sel_sig = self.shown_solid() if self.sel_body else None
        self.sel_face, self.sel_plane, self.sel_edges = None, None, []
        self.refresh_tree()
        self.show_props()
        self.draw()
        self.say("Body selected." if self.sel_body else "Nothing under the cursor.")

    def pick_model(self, x, y, shift=False):
        """A click on the part: an edge when the cursor is close to one, else the face (or a plane).  Works in a sketch too."""
        pl = self.plotter
        sketching = self.ed is not None and self.ed.active
        if not sketching and self.partgen_pick(x, y):
            return
        if not sketching and self.rg_feature() is not None:
            self.rg_pick(x, y)
            return
        if not sketching and getattr(self, "axis_pick", False) and self.rv_axis_pick(x, y):
            return
        if not sketching and self.face_pick_active():
            self.pick_to_face(x, y)
            return
        if not sketching and self.flat_pick_active():
            self.pick_flat_face(x, y)
            return
        if not sketching and self.weld_pick_active():
            self.pick_weld(x, y, shift)
            return
        if not sketching and self.rp_pick_active():
            self.rp_pick_click(x, y)
            return
        f = self.doc.feature(self.sel) if self.sel else None
        solid = self.shown_solid()
        kind = self.sel_kind()
        if kind == "point":
            self.pick_point_select(x, y, shift)
            return
        if kind == "body":
            self.pick_body_select(x, y)
            return
        if kind == "general" and not sketching and (f is None or f["kind"] not in ("fillet", "chamfer")):      # a corner right under the cursor is a point
            v = self.vertex_at(x, y, view3d.pick_px("general"))
            if v is not None:
                self.pick_point_select(x, y, shift, {"kind": "point", "idx": v[0], "shape": v[1], "pt": tuple(v[1].center())})
                return
        ei = None if kind == "face" else self.pick_edge(x, y, view3d.pick_px("edge") if kind == "edge" else None)
        if kind == "edge" and ei is None:                            # Edge picks edges only: a click elsewhere picks nothing
            if not shift:
                self.sel_edges, self.sel_face, self.sel_plane = [], None, None
            self.sel_points, self.sel_body = [], False
            self.show_props()
            self.draw()
            return
        if ei is not None and self.pick_solid() is not None:
            ref = self.doc.edge_ref(self.pick_solid().edges()[ei], self.pick_solid())
            if f is not None and f["kind"] in ("fillet", "chamfer") and not sketching:
                keep = [q for q in f["edges"] if not self.same_edge(q, ref)]
                self.snapshot()
                f["edges"] = keep if len(keep) < len(f["edges"]) else keep + [ref]
                self.update_all(keep_props=True)
                return
            keep = [q for q in self.sel_edges if not self.same_edge(q, ref)]
            if len(keep) < len(self.sel_edges):
                self.sel_edges = keep                      # clicking a selected edge again removes it
            elif shift or (f is not None and f["kind"] in ("fillet", "chamfer")):
                self.sel_edges = self.sel_edges + [ref]
            else:
                self.sel_edges = [ref]
            self.sel_face, self.sel_plane = None, None
            self.sel_points, self.sel_body = [], False
            if not sketching:
                self.sel = None
                self.refresh_tree()
                self.show_props()
            self.draw()
            n = len(self.sel_edges)
            self.say(f"{n} edge(s) selected" + ("  -  press Convert Entities to copy them into the sketch." if sketching
                                                  else "  -  press Fillet or Chamfer (Shift-click adds more edges)."))
            return
        r = self.surface_at(x, y)
        if r is None:
            self.sel_points, self.sel_body = [], False
            if not shift:
                self.sel_face = self.sel_plane = None
                self.sel_edges = []
            if not sketching:
                self.show_props()
            self.draw()
            return
        pos, actor, cid = r
        if not sketching and self.select_ref_from_view(actor):
            return
        if not sketching:
            for nm, a in self.actor_planes.items():
                if viewpick.same_actor(a, actor) and not (self.actor_part is not None and viewpick.same_actor(self.actor_part, actor)):
                    self.sel, self.sel_plane, self.sel_face, self.sel_edges = None, nm, None, []
                    self.refresh_tree()
                    self.show_props()
                    self.draw()
                    self.say(f"{nm} plane selected - press Sketch.")
                    return
        if self.actor_part is None or not viewpick.same_actor(self.actor_part, actor):
            return
        idx = int(self.view_cells.cell_data["face"][cid])
        face = solid.faces()[idx]
        if not sketching and f is not None and f["kind"] in ("fillet", "chamfer"):
            self.fc_toggle_face(f, face)                    # a face while rounding: all of its edges
            return
        flat = face.geom_type.name == "PLANE"
        self.sel_points, self.sel_body = [], False
        self.sel_face = {"ref": self.doc.face_ref(face, solid) if flat else None, "index": idx}
        self.sel_plane, self.sel_edges = None, ([] if not shift else self.sel_edges)
        if sketching:
            self.say("Face selected - press Convert Entities to copy its outline into the sketch.")
        else:
            self.say("Face selected - press Sketch to draw on it." if flat else "Curved face selected (a sketch needs a flat face).")
            if not (f is not None and f["kind"] == "sketch"):
                self.sel = None
            self.refresh_tree()
            self.show_props()
            self.section_face_clicked()                    # (Section Properties, when its window is open, takes the face)
        self.draw()

    @staticmethod
    def same_edge(a, b):
        return np.linalg.norm(np.array(a["m"]) - np.array(b["m"])) < 1e-3

    def nearest_edge(self, solid, p):
        tol = 10 * viewpick.world_per_pixel(self.plotter)
        best, bd = None, 1e18
        for e, pts in zip(solid.edges(), self.doc.edge_lines(solid)):
            a, b = pts[:-1], pts[1:]
            ab = b - a
            t = np.clip(np.einsum("ij,ij->i", p - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-12), 0, 1)
            dist = float(np.min(np.linalg.norm(a + ab * t[:, None] - p, axis=1)))
            if dist < bd:
                best, bd = e, dist
        return best if bd <= tol else None


THEME = """
QMainWindow, QWidget { font-family: 'Segoe UI', 'Noto Sans', sans-serif; font-size: 12px; color: #1f2a3c; }
QMainWindow { background: #f3f5f9; }
QToolBar { background: #ffffff; border-bottom: 1px solid #d5dbe6; spacing: 4px; padding: 2px 6px; }
QToolBar QToolButton { padding: 4px 10px; border-radius: 4px; }
QToolBar QToolButton:hover { background: #e6efff; }
QTabWidget::pane { border: 0; background: #ffffff; }
QTabBar::tab { background: transparent; padding: 5px 16px; margin: 0 2px; border-top-left-radius: 5px; border-top-right-radius: 5px; color: #4a5872; }
QTabBar::tab:selected { background: #ffffff; color: #1a56c4; font-weight: 600; border-bottom: 2px solid #2b7de9; }
QTabBar::tab:hover:!selected { background: #e9eefa; }
QToolButton { border: 1px solid transparent; border-radius: 6px; padding: 2px; }
QToolButton:hover { background: #e6efff; border-color: #bcd3f7; }
QToolButton:pressed { background: #cfe0fb; }
QToolButton::menu-button { border: 0; width: 12px; }
QTreeWidget, QTableWidget, QListWidget { background: #ffffff; border: 1px solid #d5dbe6; border-radius: 4px; alternate-background-color: #f7f9fc; }
QTreeWidget::item:selected, QTableWidget::item:selected, QListWidget::item:selected { background: #cfe0fb; color: #12223f; }
QHeaderView::section { background: #eef2f9; border: 0; border-bottom: 1px solid #d5dbe6; padding: 3px 6px; color: #4a5872; }
QLineEdit, QComboBox, QDoubleSpinBox { background: #ffffff; border: 1px solid #c8d0de; border-radius: 4px; padding: 3px 6px; }
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus { border-color: #2b7de9; }
QPushButton { background: #ffffff; border: 1px solid #c8d0de; border-radius: 5px; padding: 4px 12px; }
QPushButton:hover { background: #e6efff; border-color: #2b7de9; }
QStatusBar { background: #ffffff; border-top: 1px solid #d5dbe6; }
QMenu { background: #ffffff; border: 1px solid #c8d0de; padding: 4px; }
QMenu::item { padding: 5px 22px; border-radius: 4px; }
QMenu::item:selected { background: #cfe0fb; color: #12223f; }
QCheckBox::indicator:checked { background: #2b7de9; border: 1px solid #1a56c4; border-radius: 3px; }
QCheckBox::indicator:unchecked { background: #ffffff; border: 1px solid #98a4ba; border-radius: 3px; }
QScrollBar:horizontal { height: 8px; background: transparent; }
QScrollBar::handle:horizontal { background: #c3cde0; border-radius: 4px; }
"""


def apply_theme(app):
    try:
        app.setStyle("Fusion")
    except Exception:
        pass
    app.setStyleSheet(THEME)


part_refgeo.install(MainWindow)
part_preview.install(MainWindow)
part_repeat.install(MainWindow)
part_section.install(MainWindow)
part_flatten.install(MainWindow)
part_weld.install(MainWindow)


def main():
    import gpd_app
    gpd_app.main()


if __name__ == "__main__":
    main()
