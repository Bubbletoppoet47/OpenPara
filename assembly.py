"""
assembly.py - the assembly workspace (one tab of the program).

  * Project tree: the assembly, its components (with their origin planes) and its mates.
  * Insert Components: pick part files (.gpd); the first one is fixed in place, the others float.
  * Move Component / Rotate Component: drag a component in the view; a component with mates slides only where the mates allow.
  * Mate: click two items (face, edge, point, or a component's origin plane in the tree), choose the mate type, press the green check.
  * Component patterns and Mirror Components: derived copies of the chosen components.
  * Edit Component opens the part in its own tab.
"""
import ast
import copy
import json
import math
import os
import traceback

import numpy as np
from PyQt6.QtCore import QEvent, QObject, QSize, Qt, QTimer
from PyQt6.QtGui import QAction, QBrush, QColor
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                             QListWidget, QMainWindow, QMenu, QMessageBox, QPushButton, QRadioButton, QButtonGroup, QTabWidget,
                             QSizePolicy, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QInputDialog, QTableWidget, QTableWidgetItem, QHeaderView, QComboBox)

import asm_cfg_follow
import asm_links as al
import diag
import asm_measure
import asm_model as am
import asm_refs
import asm_sub
import cfg_ids
import config_panels
import material_look
import mini_tree
import icons
import mate_icons
import mate_slots
import icon_set
import lam
import pm_model as pm
import settings
import ui_kit
import unitctl
import pm_app
import part_refgeo
import nav
import navpivot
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

PALETTE = [(0.62, 0.70, 0.82), (0.84, 0.72, 0.60), (0.66, 0.80, 0.66), (0.80, 0.66, 0.80), (0.82, 0.80, 0.60), (0.60, 0.80, 0.82)]     # (no longer used: every component is the neutral part colour)
SEL_COL, HI_COL = (0.45, 0.72, 1.0), (1.0, 0.45, 0.0)          # the old fixed colours; the windows use view3d.select_rgb() / hover_rgb() (File > Settings > 3D View)
MATE_NAMES = {"coincident": "Coincident", "parallel": "Parallel", "perpendicular": "Perpendicular", "tangent": "Tangent",
              "concentric": "Concentric", "lock": "Lock", "distance": "Distance", "angle": "Angle", "symmetric": "Symmetric"}
MATE_BTN_CSS = ("QPushButton { text-align:left; padding:4px 8px; border:1px solid #cfd6e0; border-radius:6px; background:white; } "
                "QPushButton:hover { background:#eef4f7; } QPushButton:checked { border:2px solid #0e7f86; background:#e6f3f4; }")
PREVIEW_COL = (0.20, 0.45, 0.95)       # faded blue: what a pattern / mirror about to be made adds (same as the part window)
PREVIEW_FADE = 0.42
MATE_HELP = {"coincident": "face/face, point/point, point/face, edge/edge, ...", "parallel": "faces or edges parallel",
             "perpendicular": "faces or edges at 90 degrees", "tangent": "flat face, cylinder, sphere or straight edge touching a curved face",
             "concentric": "cylinders / circles share an axis", "lock": "the two components keep their position to each other",
             "distance": "type the distance (a pipe or hole to a flat face: its centre line stays that far from the face)", "angle": "type the angle", "symmetric": "pick two items, then the mirror plane"}


class ViewGeom:
    """The small bit of the sketch editor that the navigation code asks the app for: view size, rays and projection."""

    def __init__(self, plotter):
        self.pl = plotter
        self.size_fn = self.default_size

    def default_size(self):
        r = self.pl.devicePixelRatioF()
        return max(1.0, self.pl.width() * r), max(1.0, self.pl.height() * r)

    def matrix(self):
        W, H = self.size_fn()
        m = self.pl.camera.GetCompositeProjectionTransformMatrix(W / H, -1, 1)
        return np.array([[m.GetElement(i, j) for j in range(4)] for i in range(4)]), W, H

    def to_screen(self, P):
        M, W, H = self.matrix()
        P = np.atleast_2d(np.asarray(P, float))
        h = np.hstack([P, np.ones((len(P), 1))]) @ M.T
        return np.column_stack([(h[:, 0] / h[:, 3] + 1) / 2 * W, (h[:, 1] / h[:, 3] + 1) / 2 * H])

    def ray(self, px, py):
        M, W, H = self.matrix()
        inv = np.linalg.inv(M)
        pts = []
        for z in (-1.0, 1.0):
            v = inv @ np.array([2 * px / W - 1, 2 * py / H - 1, z, 1.0])
            pts.append(v[:3] / v[3])
        return pts[0], pts[1] - pts[0]

    @property
    def active(self):
        return False


class DragHook(QObject):
    """Dragging components in the assembly view.

    Left-drag moves the component under the cursor (it is selected by the press), right-drag rotates it; with Move / Rotate Component on, the left
    button does that tool's action.  Hold X, Y or Z while dragging: a left-drag then slides along that world axis, a right-drag turns about it.  The
    lock lasts only while the key is held (let go and the drag is free again).  Esc cancels the drag.  A press that does not move is a plain click
    (the click hook selects).  The middle button still moves the view.  Installed before the navigation hook."""

    AXIS_KEYS = {Qt.Key.Key_X: 0, Qt.Key.Key_Y: 1, Qt.Key.Key_Z: 2}
    THRESH = 4.0

    def __init__(self, plotter, win):
        super().__init__(plotter)
        self.win, self.pl = win, plotter
        self.state = None
        self.press = None                 # {"btn", "x", "y"} of a button that is down and has not started a drag yet (or whose drag is on)
        self.held = []                    # X / Y / Z keys that are down, in the order pressed
        self.last = (0.0, 0.0)
        self.cancelled = False
        from PyQt6.QtWidgets import QWidget as _W
        for w in [plotter] + list(plotter.findChildren(_W)):
            w.installEventFilter(self)

    def xy(self, obj, ev):
        r = obj.devicePixelRatioF()
        p = ev.position()
        return p.x() * r, (obj.height() - p.y() - 1) * r

    def axis(self):
        return self.held[-1] if self.held else None

    def kind_for(self, btn):
        if btn == Qt.MouseButton.RightButton:
            return "rotate"
        return "rotate" if self.win.mode == "rotate" else "move"

    def finish(self, commit=True):
        st, self.state = self.state, None
        if st is not None:
            self.win.drag_end(st) if commit else self.win.drag_cancel(st)
        self.press = None

    def eventFilter(self, obj, ev):
        try:
            t = ev.type()
            if t in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and not ev.isAutoRepeat():
                k = ev.key()
                if k in self.AXIS_KEYS:
                    ax = self.AXIS_KEYS[k]
                    if t == QEvent.Type.KeyPress:
                        if ax in self.held:
                            self.held.remove(ax)
                        self.held.append(ax)
                    elif ax in self.held:
                        self.held.remove(ax)
                    if self.state is not None:                         # the lock comes and goes at once, without moving the mouse
                        self.win.drag_move(self.state, self.last[0], self.last[1], self.axis())
                elif k == Qt.Key.Key_Escape and t == QEvent.Type.KeyPress and self.state is not None:
                    self.cancelled = True
                    self.finish(commit=False)
                return False
            if t == QEvent.Type.FocusOut:
                self.held.clear()
                return False
            if self.win.mode not in (None, "move", "rotate"):
                return False
            if t == QEvent.Type.MouseButtonPress and ev.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
                x, y = self.xy(obj, ev)
                self.press = {"btn": ev.button(), "x": x, "y": y}
                self.state, self.cancelled, self.last = None, False, (x, y)
                try:
                    obj.setFocus()                                     # so that X / Y / Z reach this hook
                except Exception:
                    pass
            elif t == QEvent.Type.MouseMove and self.press is not None and not self.cancelled:
                x, y = self.xy(obj, ev)
                self.last = (x, y)
                if not (ev.buttons() & self.press["btn"]):
                    return False
                if self.state is None:
                    if math.hypot(x - self.press["x"], y - self.press["y"]) < self.THRESH:
                        return False
                    self.state = self.win.drag_begin(self.press["x"], self.press["y"], self.kind_for(self.press["btn"]))
                    if self.state is None:
                        self.cancelled = True                          # nothing to drag here: leave this press alone
                        return False
                    if self.axis() is not None:                        # a key held before the drag: the lock starts at the press point
                        self.win.drag_move(self.state, self.press["x"], self.press["y"], self.axis())
                self.win.drag_move(self.state, x, y, self.axis())
            elif t == QEvent.Type.MouseButtonRelease and self.press is not None and ev.button() == self.press["btn"]:
                if self.state is not None:
                    self.finish(commit=True)
                elif not self.cancelled and ev.button() == Qt.MouseButton.LeftButton and self.win.mode in ("move", "rotate"):
                    self.win.select_at(self.press["x"], self.press["y"])      # a plain click in a tool mode still selects
                self.press, self.cancelled = None, False
        except Exception:
            self.state, self.press = None, None
            self.win.say("Drag failed: " + traceback.format_exc(limit=2))
        return False


class AssemblyWindow(lam.Mixin, view3d.FitWhenSized, QMainWindow):
    embed = False                     # True (the Workbench sets it): a component that is inserted is COPIED into the assembly, and an old file with paths is read as copies
    link_hook = None                  # the place that holds the originals of linked copies (the Workbench sets it; asm_links.py): sources(win, fresh) -> {id: JSON of the original wired
                                      # to this assembly}, edit(win, id) -> the editor of the original, describe(win, id) -> its name, pulled(win) -> the copies were renewed
    links_on_rebuild = True           # the Rebuild button renews the linked copies without asking (coming back to the tab asks first)
    ribbon_page = pm_app.MainWindow.ribbon_page
    block_update = pm_app.MainWindow.block_update
    refresh_block = pm_app.MainWindow.refresh_block
    add_render = pm_app.MainWindow.add_render
    make_menu = pm_app.MainWindow.make_menu

    def __init__(self, path=None, shell=None):
        super().__init__()
        self.shell = shell
        self.asm = am.Assembly()
        self.wire(self.asm)
        self.path = None
        self.undo, self.redo = [], []
        self.sel_comp = None
        self.mode = None                  # None | "move" | "rotate" | "mate" | "pattern" | "mirror"
        self.mate_sel, self.mate_type, self.mate_opts, self.mate_pre = [], None, {}, None
        self.mate_active, self.mate_done, self.mate_error, self.mate_built = None, "", "", None       # the box the next pick goes into (None: the first empty one); the green line after OK
        self.mate_edit = None             # while editing: {'orig': mate, 'idx': position in the list}
        self.pat = None                   # the pattern / mirror being edited
        self.rg = None                    # the reference plane / axis being made
        self.world_geo = []
        asm_refs.init_vis(self)
        self.entries = {}                 # component id -> scene data
        self.hi_actors = []
        self.measure_items, self.meas_segs, self.meas_actors = [], [], []     # the Measure tool: the (up to two) picked items, the lines drawn between them
        self.measure_panel, self.measure_unit, self._meas_busy = None, None, False
        self.measure_timer = QTimer(self)
        self.measure_timer.setSingleShot(True)
        self.measure_timer.setInterval(80)
        self.measure_timer.timeout.connect(lambda: self.measure_update())
        self.selector = None              # General / Point / Edge / Face / Body (view3d.SelectorBar, made with the Show bar); decides what a click may pick
        self.pick_sel = []                # the point / edge / face picked with the selector in the normal mode (drawn like a tool's picks)
        self.hover_layer, self.shadow = None, None
        self.hover_key, self.hover_actor = None, None
        self.pivot_actor, self.pivot_pull = None, None     # the feature the view turns about (nav_show), drawn in the pivot colour
        self.mesh_cache = {}              # (part path, id(solid)) -> (mesh, edge polylines, local bbox centre)
        self.pair_cache = {}              # id(mesh) -> (mesh, keys, sharp, number of faces): which faces of a shape meet, for the outline picture
        self.sharp_cache = {}             # id(mesh) -> (mesh, a bool per edge: sharp, not tangent): the colour of the lines shown while the view moves
        self.first_cells = {}             # id(mesh) -> (mesh, a cell of each face): what a pick from the picture hands back as 'the cell that was hit'
        self.outlines, self.lighting = None, None
        self.lam_init()                   # Large Assembly Mode (lam.py): on / off, the label in the status bar, the coarse twins of the parts
        self.outline_cids = []            # the component of each item the outline layer was given
        self.outline_bases = []           # and the first face number of each (a part's faces are numbered from there in the picture)
        self.embed_edit = {}              # embedded part key -> the temporary file it is being edited in (Edit Component), see sync_embedded
        self._link_declined = None        # what the originals were when the person answered "Not now" to the rebuild question: the same changes are not asked again
        self.embed_dir = None
        self.part_cache = {}              # absolute path -> (mtime, Document)
        self.doc_memo = {}                # (part path, configuration) -> Document, cleared when parts may have changed
        self.busy = False
        self.cam = None
        self.nav = None
        self.hook = None
        self.act = {}
        self.menu_btns = {}
        self.plotter = None
        self.build_ui()
        if not (path and os.path.exists(path) and self.open_file(path)):             # (open_file draws and fits what it opened)
            self.update_all(fit=True)

    # ------------------------------------------------------------------ window
    def build_ui(self):
        self.flip_act = QAction("Zoom: wheel toward you = in", self)
        self.flip_act.setCheckable(True)
        self.flip_act.setChecked(True)
        self.flip_act.toggled.connect(lambda on: self.nav.flip_zoom(not on) if self.nav is not None else None)
        self.page_lead = ui_kit.BLOCK_W                      # the pages leave room at the left for the fixed block (BLK-1)
        self.ribbon = ui_kit.BlockRibbon()
        self.ribbon.setFixedHeight(104)
        self.ribbon.setDocumentMode(True)
        self.ribbon.setTabPosition(QTabWidget.TabPosition.South)
        self.ribbon.addTab(self.ribbon_page([
            ("insert", "▣", "Insert\nComponents", "Add parts, assemblies or STEP files to the assembly", lambda: self.insert_dialog()),
            ("menu_cmd", "✥", "Move\nComponent", "Drag a component (Move) or turn it (Rotate)", [
                ("Move Component", lambda: self.set_mode("move")), ("Rotate Component", lambda: self.set_mode("rotate"))]),
            "|",
            ("mate", "⚯", "Mate", "Click two items, choose the mate, press the green check", lambda: self.mate_start()),
            "|",
            ("menu_cmd", "☷", "Linear Component\nPattern", "Repeat components in a line or around an axis", [
                ("Linear Component Pattern", lambda: self.pattern_start("linear")),
                ("Circular Component Pattern", lambda: self.pattern_start("circular"))]),
            ("mirror", "⧓", "Mirror\nComponents", "Mirror components about a plane or a flat face", lambda: self.pattern_start("mirror")),
            "|",
            ("edit", "✎", "Edit\nComponent", "Open the selected component's part in its own tab", lambda: self.edit_component()),
            "|",
            ("menu_cmd", "▱", "Reference\nGeometry", "Planes and axes built from the components (to mate to, mirror about...)", [
                ("Plane", lambda: asm_refs.start(self, "refplane")), ("Axis", lambda: asm_refs.start(self, "refaxis"))]),
            "|",
            ("toggle_lam", "▥", "Large Assembly\nMode", lam.TIP, lambda: self.lam_toggle()),      # lit while the mode is on
        ]), "Assembly Features")
        self.ribbon.addTab(self.ribbon_page([
            ("mass", "⚖", "Mass\nProperties", "Mass, center of mass and moments of inertia of the whole assembly", lambda: self.mass_open()),
            ("measure", "↔", "Measure", "Minimum, center and maximum distance between two points, edges, faces or pipes: click two items in the view", lambda: self.measure_toggle()),
        ]), "Evaluate")
        import addons
        if addons.offered("render"):                        # where this copy offers Visualize: without the add-on the button offers to install it
            self.ribbon.addTab(self.ribbon_page([("render_new", "◉", "Preview / Render", "Visualize this assembly: Previs, a live lit Preview, and ray-traced pictures and videos", lambda: self.add_render())]), "Visualize")
        self.quick_block = ui_kit.QuickBlock(self)
        self.ribbon.set_block(self.quick_block)
        self.left = QTabWidget()
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(18)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.tree_menu)
        self.tree.currentItemChanged.connect(self.tree_selected)
        self.tree.itemDoubleClicked.connect(self.tree_double)
        self.tree.itemChanged.connect(self.tree_checked)
        self.left.setIconSize(QSize(26, 26))
        self.left.currentChanged.connect(self.left_changed)
        self.left.addTab(self.tree, icons.icon("tab tree", 26), "")
        self.left.setTabToolTip(0, "Assembly tree")
        self.props = QWidget()
        self.props_lay = QVBoxLayout(self.props)
        self.props_lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.left.addTab(self.props, icons.icon("tab properties", 26), "")
        self.left.setTabToolTip(1, "Properties")
        self.cfg_panel = config_panels.ConfigPanel(self, "assembly")
        self.left.addTab(self.cfg_panel, icons.icon("tab configurations", 26), "")
        self.left.setTabToolTip(2, "Configurations")
        self.disp_panel = config_panels.DisplayPanel(self)
        self.left.addTab(self.disp_panel, icons.icon("tab display", 26), "")
        self.left.setTabToolTip(3, "Display")
        self.build_globals_tab()
        self.left.setMinimumWidth(340)
        self.left.setMaximumWidth(460)
        view = QWidget()
        vl = QVBoxLayout(view)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)
        vl.addWidget(self.ribbon)
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self.left, 0)
        if pv is None:
            body.addWidget(QLabel("The 3D view needs:  pip install pyvista pyvistaqt\n\n" + (VIEW_ERROR or "")), 1)
        else:
            self.plotter = QtInteractor(self)
            right = QWidget()
            rl = QVBoxLayout(right)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(0)
            rl.addWidget(asm_refs.make_show_bar(self))
            rl.addWidget(self.plotter, 1)
            body.addWidget(right, 1)
            self.mini = mini_tree.MiniTree(self, self.plotter)
            try:
                self.plotter.set_background("#f7f9fc", top="#cfd9ea")
                self.plotter.renderer.enable_lightkit()
                self.plotter.enable_anti_aliasing("fxaa")
            except Exception:
                pass
            self.plotter.add_axes()
            self.ed = ViewGeom(self.plotter)
            self.setup_fps()
            self.shadow = view3d.Shadow(self.plotter)
            self.outlines = outlines.OutlineLayer(self.plotter)
            outlines.attach_readout(self.outlines, self.plotter, "assembly", lift=30)
            self.lighting = view3d.Lighting(self.plotter)
            self.lam_coarse = lam.Coarse(self)
            self.lam_coarse.attach()
            self.hook = viewpick.ClickHook(self.plotter, self.on_click, on_move=self.on_hover)
            self.drag_hook = DragHook(self.plotter, self)
            self.nav = nav.NavHook(self.plotter, self)         # installed last: it sees the mouse events first
            nav.sync_lock_checkbox(self)
            self.flip_act.blockSignals(True)
            self.flip_act.setChecked(self.nav.wheel_sign == 1)
            self.flip_act.blockSignals(False)
        vl.addLayout(body, 1)
        self.setCentralWidget(view)
        self.statusBar().showMessage("Insert Components to start the assembly.")
        self.lam_make_label()
        from PyQt6.QtGui import QKeySequence, QShortcut
        QShortcut(QKeySequence(Qt.Key.Key_F2), self.tree, activated=lambda: self.rename_item(), context=Qt.ShortcutContext.WidgetShortcut)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=lambda: self.set_mode(None))
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self, activated=self.delete_selected)
        QShortcut(QKeySequence.StandardKey.Copy, self, activated=self.copy_selected)
        QShortcut(QKeySequence.StandardKey.Paste, self, activated=self.paste_component)

    def units_changed(self, *_a):
        """File > Units was changed: what shows a length is redrawn (the stored positions stay in mm)."""
        d = getattr(self, "mass_dlg", None)
        if d is not None:
            try:
                d.units_changed()
            except RuntimeError:
                pass
        try:
            self.refresh_tree()
            if self.sel_comp:
                self.show_comp_props()
        except Exception:
            pass

    def say(self, text):
        self.statusBar().showMessage(text)

    def title(self):
        return os.path.basename(self.path) if self.path else "Assembly1"

    def undo_pop(self):
        if self.undo:
            self.undo.pop()

    # ----- what the Configurations and Display tabs ask of the window
    def cfg_model(self):
        return self.asm

    def cfg_choices(self, key):
        if key.startswith("c:"):
            c = self.asm.comp(key[2:])
            return self.asm.part_cfgs_fn(c) if c is not None else []
        return None

    def cfg_candidates(self):
        return self.asm.cfg_candidates()

    def config_changed(self):
        self.doc_memo.clear()
        self.asm._cache.clear()
        try:
            self.follow_report = self.asm.follow_refs(True)         # every mate looks its faces up in the parts of the configuration that is on now, and learns the names they have there
        except Exception:                                           # noqa: BLE001
            self.follow_report = None
        self.solve_all()
        self.update_all()
        self.show_comp_props()

    def display_items(self):
        out = []
        for k, c in enumerate(self.asm.components):
            if not c.get("derived"):
                out.append((c["name"], c, "hidden", view3d.part_rgb(), self.component_look(c)))
        return out

    def component_look(self, c):
        """The look a component has without its own setting: its part's own Display setting over its material's look."""
        try:
            base = self.part_base(c)
        except Exception:
            base = None
        disp = getattr(base, "display", None) if base is not None and not getattr(base, "is_sub", False) else None
        return material_look.resolve(self.component_material(c), material_look.explicit(disp))

    def component_material(self, c):
        """The name of the material of a component's part ("" for a sub-assembly or a part that cannot be read)."""
        try:
            base = self.part_base(c)
        except Exception:
            return ""
        return ((getattr(base, "material", None) or {}).get("name", "")) if base is not None and not getattr(base, "is_sub", False) else ""

    def display_changed(self):
        self.update_all()

    def display_live(self):
        for cid, e in self.entries.items():
            c = self.asm.comp(cid)
            try:
                e["actor"].prop.opacity = self.opacity_of(c)
                if isinstance(e.get("lod"), dict):
                    e["lod"]["actor"].prop.opacity = e["actor"].prop.opacity
            except Exception:
                pass
        if self.plotter is not None:
            self.plotter.render()

    # ------------------------------------------------------------------ parts
    def abs(self, p):
        if os.path.isabs(p) or not self.path:
            return p
        return os.path.normpath(os.path.join(os.path.dirname(self.path), p))

    def wire(self, a):
        a.solid_fn = self.solid_of
        a.refgeo_fn = lambda c: (lambda d: d.refgeo if d is not None else {})(self.part_doc(c))
        a.part_cfg_fn = lambda c: (lambda d: d.cfg["active"] if d is not None else None)(self.part_base(c))
        a.part_cfgs_fn = lambda c: (lambda d: list(d.cfg["names"]) if d is not None else [])(self.part_base(c))
        a.part_cfg_ids_fn = lambda c: (lambda d: cfg_ids.ids_of(d.cfg) if d is not None else {})(self.part_base(c))

    def embedded_base(self, c):
        """The Document of a component that lives inside the assembly file (asm_embed.py): built from the stored copy, or the live Document of the tab it is being edited in."""
        key = am.embed_key(c["path"])
        ent = self.asm.parts.get(key)
        if ent is None:
            return None
        if ent.get("kind") == "assembly":
            try:
                return asm_sub.sub_doc(self, c["path"], None, text=json.dumps(ent["asm"]))
            except asm_sub.SubLoop:
                return None
        ed = getattr(self, "embed_edit", {}).get(key)
        if ed and getattr(self, "shell", None) is not None:
            d = self.shell.part_doc(ed)
            if d is not None:
                return d
        hit = self.part_cache.get(("embedded", key))
        diag.cache("Assembly: embedded part", hit is not None and hit[0] is ent["doc"])
        if hit is None or hit[0] is not ent["doc"]:
            try:
                with diag.timed("Assembly: rebuild an embedded part from its history", slow=0.3, detail=str(c.get("name") or key)):
                    d = pm.Document.from_json(json.dumps(ent["doc"]))
                    d.rebuild()
            except Exception:
                return None
            hit = (ent["doc"], d)
            self.part_cache[("embedded", key)] = hit
        return hit[1]

    def part_base(self, c):
        """The part's Document as it is in its own tab / file (whatever configuration is active there)."""
        if c.get("derived"):
            c = self.asm.root(c) or c
        if am.is_embedded(c["path"]):
            return self.embedded_base(c)
        p = self.abs(c["path"])
        if p.lower().endswith(".gpa"):
            try:
                return asm_sub.sub_doc(self, p, None)
            except asm_sub.SubLoop:
                if hasattr(self, "stack"):          # inside a sub-assembly load: let the loop be reported
                    raise
                return None
        if self.shell is not None:
            d = self.shell.part_doc(p)
            if d is not None:
                return d
        try:
            mt = os.path.getmtime(p)
        except OSError:
            return None
        hit = self.part_cache.get(p)
        diag.cache("Assembly: part file", hit is not None and hit[0] == mt)
        if hit is None or hit[0] != mt:
            try:
                with diag.timed("Assembly: rebuild a part from its file", slow=0.3, detail=os.path.basename(p)):
                    d = pm.Document.from_json(open(p, encoding="utf-8").read())
                    d.rebuild()
            except Exception:
                return None
            hit = (mt, d)
            self.part_cache[p] = hit
        return hit[1]

    def part_doc(self, c):
        """The Document of a component in the configuration the component asks for."""
        if c.get("derived"):
            c = self.asm.root(c) or c
        key = (c["path"], c.get("config"), c.get("config_id"))
        diag.cache("Assembly: part_doc memo", key in self.doc_memo)
        if key in self.doc_memo:
            return self.doc_memo[key]
        if c["path"].lower().endswith(".gpa") and am.is_embedded(c["path"]):
            ent = self.asm.parts.get(am.embed_key(c["path"]))
            try:
                doc = asm_sub.sub_doc(self, c["path"], c.get("config"), text=json.dumps(ent["asm"]), cfg_id=c.get("config_id")) if ent is not None else None
            except asm_sub.SubLoop:
                doc = None
            self.doc_memo[key] = doc
            return doc
        if c["path"].lower().endswith(".gpa"):
            try:
                doc = asm_sub.sub_doc(self, self.abs(c["path"]), c.get("config"), cfg_id=c.get("config_id"))
            except asm_sub.SubLoop:
                if hasattr(self, "stack"):
                    raise
                doc = None
            self.doc_memo[key] = doc
            return doc
        base = self.part_base(c)
        doc = base
        cfg = c.get("config")
        if base is not None:                                 # the configuration is found by its id first (a rename in the part leaves the id), then by its name
            cfg = cfg_ids.name_of(base.cfg, c.get("config_id")) or cfg
        if base is not None and cfg and cfg in base.cfg["names"] and cfg != base.cfg["active"]:
            try:
                doc = base.copy()
                doc.cfg_apply(cfg)
                doc.rebuild()
            except Exception:
                doc = base
        self.doc_memo[key] = doc
        return doc

    def solid_of(self, c):
        if c.get("derived"):
            src = self.asm.root(c)
            c = src or c
        d = self.part_doc(c)
        return d.solid if d is not None else None

    # ------------------------------------------------------------------ files / undo
    def snapshot(self):
        self.rec_ver += 1
        self.sync_embedded()
        self.undo.append((self.asm.to_json(), self.sel_comp))
        del self.undo[:-60]
        self.redo.clear()

    def restore(self, js, sel):
        self.rec_ver += 1
        a = am.Assembly.from_json(js)
        self.wire(a)
        self.doc_memo.clear()
        self.asm, self.sel_comp = a, sel
        self.mate_edit = None
        self.rg = None
        was_mate = self.mode == "mate"
        if was_mate:                                        # Undo while Mate is open: the panel closes (its saved positions belong to the state that is gone)
            self.mode, self.mate_sel, self.mate_pre, self.mate_type, self.mate_opts = None, [], None, None, {}
            self.mate_active, self.mate_done, self.mate_error, self.mate_built = None, "", "", None
        self.set_mode(None, quiet=True)
        self.solve_all()
        self.update_all()
        if was_mate:
            self.show_comp_props()
            self.left.setCurrentIndex(0)

    def do_undo(self):
        if self.undo:
            self.redo.append((self.asm.to_json(), self.sel_comp))
            self.restore(*self.undo.pop())

    def do_redo(self):
        if self.redo:
            self.undo.append((self.asm.to_json(), self.sel_comp))
            self.restore(*self.redo.pop())

    def new_doc(self):
        self.snapshot()
        self.asm = am.Assembly()
        self.wire(self.asm)
        self.path = None
        self.update_all(fit=True)

    def open_file(self, p):
        self.rec_ver += 1
        try:
            self.asm = am.Assembly.from_json(open(p, encoding="utf-8").read())
            self.wire(self.asm)
            self.doc_memo.clear()
            self.part_cache.clear()
            self.path = p
            self.undo, self.redo = [], []
            self.sel_comp = None
            if self.embed:                                  # an old file with paths: its parts are copied into the assembly (the files are not touched)
                import asm_embed
                warns = asm_embed.embed_references(self.asm, os.path.dirname(os.path.abspath(p)))
                if warns:
                    self.say(" ".join(warns[:3]))
            self.solve_all()
            self.stamp_names()
            self.saved_json = self.asm.to_json()
            self.update_all(fit=True)                        # opened: drawn and fitted (a window that was made empty and given its file afterwards, as the Workbench does, kept the view of its empty scene: AUD-5)
            return True
        except Exception as ex:
            QMessageBox.warning(self, "Open", str(ex))
            return False

    def stamp_names(self):
        """A file made before persistent names (naming.py): the faces, edges and points its mates point at get their names now (once its parts are built), so the first edit of a part
        is already followed by name.  Silent: it is not an edit (the file is not "changed"; the names are written with the next save)."""
        try:
            self.asm.follow_refs(True)
        except Exception:                                    # noqa: BLE001
            pass

    def save(self, as_new=False):
        """Save (the file the assembly has), or Save As: an assembly file, a STEP file or an STL file of one, several or all configurations (save_as.py).  In the editor of a Workbench
        block the project keeps the assembly: Save As writes a copy with no links to the project, this tab stays on the block's file."""
        import save_as
        import sim_links
        if as_new and getattr(self, "in_block", False):
            return save_as.save_copy(self, self.path or "assembly.gpa")
        old_base = sim_links.base_dir(self)
        if as_new or not self.path:
            r = save_as.ask(self, as_new, self.path or "assembly.gpa")
            if r is None:
                return False
            if r["export"]:
                return save_as.do_export(self, r)
            self.path = r["path"]
        sim_links.rebase(self, old_base)
        self.sync_embedded()
        base = os.path.dirname(self.path)
        for c in self.asm.components:                    # paths inside the file are relative to the assembly when they can be
            if am.is_embedded(c["path"]):
                continue
            try:
                ap = self.abs(c["path"]) if not os.path.isabs(c["path"]) else c["path"]
                c["path"] = os.path.relpath(ap, base)
            except ValueError:
                pass
        import fileio
        text = self.asm.to_json()                        # (once: the file and "what was saved" are the same text)
        fileio.write_text(self.path, text)
        self.saved_json = text
        also = sim_links.save_open(self)
        self.say(f"Saved {self.path}" + (f"  (and the simulation{'s' if len(also) > 1 else ''} {', '.join(also)})" if also else ""))
        return True

    def is_dirty(self):
        self.sync_embedded()
        return self.asm.to_json() != getattr(self, "saved_json", am.Assembly().to_json())

    # ---- the recovery copy and AutoSave (recovery_keeper.py, autosave.py): cheap questions that never change the document
    rec_ver = 0                          # +1 at every edit / undo / rebuild

    def rec_stamp(self):
        """What changed since the last look, or None when a part that is edited in a tab of its own is part of this assembly (then only the real test tells)."""
        return None if self.embed_edit else self.rec_ver

    def rec_dump(self):
        """(file extension, the assembly file's text) as it is now, for the recovery copy.  Nothing about the tab changes."""
        self.sync_embedded()
        return ".gpa", self.asm.to_json(compact=True).encode("utf-8")

    # ------------------------------------------------------------------ components that live inside the file (asm_embed.py)
    def sync_embedded(self):
        """A component being edited (Edit Component on an embedded one) is a tab of its own: what is in that tab goes back into the assembly's copy.  -> True when a copy changed."""
        changed = False
        for key, tmp in list(self.embed_edit.items()):
            ent = self.asm.parts.get(key)
            if ent is None:
                self.embed_edit.pop(key, None)
                continue
            d = self.shell.part_doc(tmp) if self.shell is not None else None
            try:
                if d is not None:
                    text = d.to_json()                        # the tab is open: its Document, edited or not
                elif os.path.isfile(tmp):
                    text = open(tmp, encoding="utf-8").read()   # the tab was closed: what was saved last
                else:
                    continue
                obj = json.loads(text)
            except Exception:
                continue
            field = "asm" if ent.get("kind") == "assembly" else "doc"
            if obj != ent.get(field):
                ent[field] = obj
                changed = True
        if changed:
            self.doc_memo.clear()
            self.part_cache = {k: v for k, v in self.part_cache.items() if not (isinstance(k, tuple) and k and k[0] == "embedded")}
        return changed

    def embed_component(self, item):
        """A part or assembly becomes a copy inside this assembly and a component of it.  item: a file path, or {"name", "kind": "part" | "assembly", "text": its JSON} (a
        part of the project the Workbench holds).  -> the component, or None (the reason is said)."""
        import asm_embed
        try:
            if isinstance(item, dict):
                vpath = self.asm.embed_part(item["name"], item["kind"], json.loads(item["text"]), link=item.get("link"), extra=item.get("extra"))
            else:
                vpath, warns = asm_embed.embed_file(self.asm, item)
                if warns:
                    self.say(" ".join(warns[:3]))
        except (asm_embed.EmbedError, ValueError, KeyError) as ex:
            self.say(str(ex))
            return None
        return self.asm.add_component(vpath, fixed=not self.asm.components)

    def shutdown(self):
        import shutil
        if self.embed_dir:
            shutil.rmtree(self.embed_dir, ignore_errors=True)

    # ------------------------------------------------------------------ the scene
    def solve_all(self):
        self.asm._cache.clear()
        self.refresh_derived()                  # the copies first: a mate may pick one (they are not in the file, they are made from the patterns)
        try:
            self.asm.solve()
        except am.MateError as ex:
            self.say("Mate problem: " + str(ex))
        self.refresh_derived()
        self.note_lost_refs()

    def note_lost_refs(self):
        """Which mates cannot find the face, edge or point they point at in the parts as they are now (a component whose configuration has another shape): said once in the status line,
        listed in the stoplight, and kept in self.mate_lost.  Nothing is changed here."""
        try:
            rep = self.asm.follow_refs(False) if self.asm.mates else None
        except Exception:                                           # noqa: BLE001
            rep = None
        a = self.asm
        out, seen = [], set()
        for p in (rep or {}).get("problems", []):
            if not p["mate"] or p["suppressed"]:
                continue
            key = (p["label"], p["comp"])
            if key in seen:
                continue
            seen.add(key)
            try:
                cfg = a.cfg_read("c:" + p["comp"])
            except Exception:                                       # noqa: BLE001
                cfg = None
            where = p["comp_name"] + (f" in {cfg}" if cfg else "")
            out.append(f"{p['label']} cannot find its {p['kind'] or 'face'} in {where}: {p['why']}")
        self.mate_lost = out
        text = "  |  ".join(out)
        if text != getattr(self, "_lost_say", ""):                  # say it once, not at every solve
            self._lost_say = text
            if text:
                self.say("A mate is not holding - " + text + ".  Pick it again in the Mates list.")

    def update_all(self, fit=False):
        self.rec_ver += 1
        self.refresh_tree()
        self.rebuild_scene(fit)
        self.cfg_panel.refresh()
        self.disp_panel.refresh()
        self.refresh_globals()
        self.refresh_block()

    def block_light(self):
        """(state, text) of the stoplight: red when a component's shape cannot be made, amber when a linked part changed, green when it is up to date, no lamp for an empty assembly."""
        if not self.asm.components:
            return "off", "Nothing to update yet: no component"
        if getattr(self, "block_problems", None):
            return "failed", "Not all of it is drawn: " + "  |  ".join(self.block_problems[:2]) + ".  Press to rebuild."
        if getattr(self, "mate_lost", None):
            return "failed", "A mate is not holding: " + "  |  ".join(self.mate_lost[:2]) + (f"  (and {len(self.mate_lost) - 2} more)" if len(self.mate_lost) > 2 else "")
        if getattr(self, "block_stale", None):
            return "stale", "A linked part changed: press to bring the new version in"
        return "ok", "Up to date"

    def entry_mesh(self, c):
        d = self.part_doc(c if not c.get("derived") else (self.asm.root(c) or c))
        solid = d.solid if d is not None else None
        if solid is None:
            return None
        src = c if not c.get("derived") else (self.asm.root(c) or c)
        key = (src["path"], id(solid))
        hit = self.mesh_cache.get(key)
        if hit is None:
            m = self.mesh_poly(d, solid)
            if m is None:
                return None
            polys = d.edge_lines(solid)
            bb = solid.bounding_box()
            lc = np.array([(bb.min.X + bb.max.X) / 2, (bb.min.Y + bb.max.Y) / 2, (bb.min.Z + bb.max.Z) / 2])
            hit = (m, polys, lc)
            if len(self.mesh_cache) > 80:
                self.mesh_cache.clear()
            self.mesh_cache[key] = hit
        return hit

    @staticmethod
    def mesh_poly(d, solid, tol=None):
        """The triangles of a solid as one PolyData with a face number per cell (tol: surface accuracy in mm, default File > Settings), or None."""
        verts, cells, face_id, off = [], [], [], 0
        for i, v, t in d.mesh(solid, tol=tol):
            verts.append(v)
            cells.append(np.hstack([np.full((len(t), 1), 3), t + off]).ravel())
            face_id += [i] * len(t)
            off += len(v)
        if not verts:
            return None
        m = pv.PolyData(np.vstack(verts), np.concatenate(cells))
        m.cell_data["face"] = np.array(face_id)
        return m

    def coarse_mesh(self, c):
        """The coarser mesh of a component's part for the view that moves (Large Assembly Mode, lam.Coarse), kept per part like entry_mesh's."""
        d = self.part_doc(c if not c.get("derived") else (self.asm.root(c) or c))
        solid = d.solid if d is not None else None
        if solid is None:
            return None
        src = c if not c.get("derived") else (self.asm.root(c) or c)
        key = (src["path"], id(solid))
        hit = self.lod_cache.get(key)
        if hit is None:
            hit = self.mesh_poly(d, solid, lam.coarse_gap())
            if hit is None:
                return None
            if len(self.lod_cache) > 80:
                self.lod_cache.clear()
            self.lod_cache[key] = hit
        return hit

    def scene_diag(self):
        """The diagonal of the box around every component as placed (mm): the size the soft darkening of the shaded look is scaled to."""
        lo, hi = None, None
        for cid, e in self.entries.items():
            c = self.asm.comp(cid)
            if c is None or e.get("mesh") is None or e["mesh"].n_points == 0:
                continue
            b = e["mesh"].bounds
            M = self.asm.T4(c)
            P = np.array([[x, y, z, 1.0] for x in b[0:2] for y in b[2:4] for z in b[4:6]]) @ M.T
            lo = P[:, :3].min(axis=0) if lo is None else np.minimum(lo, P[:, :3].min(axis=0))
            hi = P[:, :3].max(axis=0) if hi is None else np.maximum(hi, P[:, :3].max(axis=0))
        return 0.0 if lo is None else float(np.linalg.norm(hi - lo))

    def pairs_entry(self, m, c):
        """(keys, sharp, number of faces) of a part's shape for the outline picture (outlines.face_pairs), kept per cached mesh."""
        hit = self.pair_cache.get(id(m))
        if hit is None or hit[0] is not m:
            solid = self.solid_of(c)
            faces = list(solid.faces()) if solid is not None else []
            keys, sharp = outlines.face_pairs(faces)
            hit = (m, keys, sharp, len(faces))
            if len(self.pair_cache) > 80:
                self.pair_cache.clear()
            self.pair_cache[id(m)] = hit
        return hit[1], hit[2], hit[3]

    def sharp_entry(self, m, c):
        """A bool per edge of the part's shape (in the order of its edge lines): True = sharp, False = tangent; kept per cached mesh."""
        hit = self.sharp_cache.get(id(m))
        if hit is None or hit[0] is not m:
            solid = self.solid_of(c)
            try:
                flags = motionlines.edge_sharpness(solid) if solid is not None else None
            except Exception:  # noqa: BLE001
                flags = None
            hit = (m, flags)
            if len(self.sharp_cache) > 80:
                self.sharp_cache.clear()
            self.sharp_cache[id(m)] = hit
        return hit[1]

    def set_outlines(self, items, pairs, motion):
        """Give the outline layer the model as drawn now (see rebuild_scene); the view's outlines are found in a picture of it when it is still."""
        ol = self.outlines
        if ol is None:
            return
        try:
            if items:
                ol.set_scene(items, outlines.merge_pairs(pairs), motion)
            else:
                ol.clear()
        except Exception:  # noqa: BLE001
            ol.clear()

    PULL_K = 3e-5       # outline depth bias per pixel of "pull": a fraction of the distance to the camera, so it stays far thinner than any wall

    def pull_matrix(self):
        """A 4x4 that slides every point a hair towards the camera ALONG ITS OWN VIEW RAY (perspective: shrink about the eye), so the outline keeps
        exactly the same place on the screen and only wins the depth test where two parts touch.  The earlier version moved the lines a fixed
        distance in the world (about 25 mm on a 1.5 m tube), which on a thin part is more than its wall: far edges showed through and the lines
        floated away from the surface."""
        pl = self.plotter
        S = np.eye(4)
        try:
            cam = pl.camera
            p, f = np.array(cam.position, float), np.array(cam.focal_point, float)
            v = p - f
            dist = float(np.linalg.norm(v))
            if dist < 1e-9:
                return S
            k = settings.PULL_PX * self.PULL_K
            if cam.GetParallelProjection():
                S[:3, 3] = v / dist * (k * dist)
            else:
                S[:3, :3] *= (1.0 - k)
                S[:3, 3] = p * k
        except Exception:
            pass
        return S

    def pull_edges(self, *_a):
        """Re-apply the depth bias to every outline (and to line / point highlights) whenever the camera moves or the window is resized."""
        try:
            S = self.pull_matrix()
            self._pull_S = S
            for cid, e in self.entries.items():
                c = self.asm.comp(cid)
                if c is not None and e.get("edges") is not None:
                    e["edges"].user_matrix = S @ self.asm.T4(c)
            for a, cid in getattr(self, "pull_actors", []):
                c = self.asm.comp(cid)
                if c is not None:
                    a.user_matrix = S @ self.asm.T4(c)
            ha = getattr(self, "hover_pull", None)
            if ha is not None and self.hover_actor is ha[0]:
                ha[0].user_matrix = S @ np.array(ha[1])
            pp = getattr(self, "pivot_pull", None)
            if pp is not None and self.pivot_actor is pp[0]:
                pp[0].user_matrix = S @ np.array(pp[1])
        except Exception:
            pass

    def hook_edge_pull(self, pl):
        """Keep the outlines pulled towards the viewer whenever the camera moves or the window is resized."""
        try:
            old = getattr(self, "_pull_obs", None)
            if old is not None:
                old[0].RemoveObserver(old[1])
            cam = pl.camera
            self._pull_obs = (cam, cam.AddObserver("ModifiedEvent", self.pull_edges))
        except Exception:
            self._pull_obs = None
        self.pull_edges()

    @view3d.one_draw                                     # drawn once at the end: it was drawn after each added piece, so a rebuild took time with the square of the number of components (AUD-2)
    def rebuild_scene(self, fit=False):
        if self.plotter is None:
            return
        self.lam_follow()                                # Large Assembly Mode: on by itself above the number of components in File > Settings (lam.py)
        with self.lam_view():                            # ... and drawn with its overrides of Shading and lighting and the floor shadow
            self.draw_scene(fit)

    def draw_scene(self, fit=False):
        pl = self.plotter
        if pl is None:
            return
        try:
            self.cam = None if fit else pl.camera_position
        except Exception:
            self.cam = None
        pl.clear()
        pl.add_axes()
        self.hover_key, self.hover_actor = None, None
        self.pivot_actor, self.pivot_pull = None, None
        if self.shadow is not None:
            self.shadow.actor = None
        self.entries, self.hi_actors, self.pull_actors, self.hover_pull = {}, [], [], None
        shaded = view3d.shading_on()
        no_edges = self.lam_flag("lam_edges")             # Large Assembly Mode: no edge lines at all (neither the lines of a moving view nor the picture of a still one)
        ol_items, ol_actors, ol_pairs, ol_cids, ol_bases = [], [], [], [], []
        face_base = 0
        for k, c in enumerate(self.asm.components):
            if c.get("hidden") or c.get("suppressed"):
                continue
            hit = self.entry_mesh(c)
            if hit is None:
                continue
            m, polys, lc = hit
            col = view3d.select_rgb() if c["id"] == self.sel_comp or self.pat_marked(c["id"]) else self.base_color(c, k)
            opa = self.opacity_of(c)
            if self.pat is not None and (c.get("derived") or {}).get("pat") == self.pat["data"]["id"]:
                col, opa = PREVIEW_COL, PREVIEW_FADE                # the copies the pattern / mirror being made will add: faded blue until OK
            if shaded and "Normals" not in m.point_data:
                view3d.smooth_normals(m, np.asarray(m.cell_data["face"]))       # once per shape (the mesh is shared by the copies of a part)
            mt = m.copy(deep=False)                                  # this part's own colour per cell (the cached mesh is shared by its copies)
            rgb = np.empty((mt.n_cells, 3), np.uint8)
            rgb[:] = self.rgb255(col)
            mt.cell_data["rgb"] = rgb
            a = pl.add_mesh(mt, scalars="rgb", rgb=True, preference="cell", opacity=opa, smooth_shading=False, pickable=True, show_edges=False,
                            reset_camera=False, **view3d.surface_style())
            if shaded:
                try:
                    a.prop.interpolation = "Phong"
                except Exception:  # noqa: BLE001
                    pass
            ml = None if no_edges else motionlines.build(polys, self.sharp_entry(m, c))
            ea = pl.add_mesh(ml, scalars="rgb", rgb=True, line_width=outlines.WIDTH_PER_LINE_PX * settings.get("line_px"), pickable=False,
                             reset_camera=False) if ml is not None else None
            if ea is not None:          # while the view moves: lines pulled a little towards the viewer, so a joint between two parts shows its line
                try:
                    pp = settings.PULL_PX
                    ea.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(-pp, -pp)
                except Exception:
                    pass
            self.entries[c["id"]] = {"actor": a, "edges": ea, "mesh": m, "polys": polys, "lc": lc, "k": k, "tint": mt}
            if opa >= 0.999 and not no_edges:            # a see-through part keeps its drawn lines (the picture of the model has no see-through)
                keys, sharp, n_faces = self.pairs_entry(m, c)
                ol_items.append((m, np.asarray(m.cell_data["face"], dtype=np.int64) + face_base, self.asm.T4(c)))
                ol_cids.append(c["id"])
                ol_bases.append(face_base)
                ol_pairs.append(outlines.shift_pairs((keys, sharp), face_base))
                if ea is not None:
                    ol_actors.append(ea)
                face_base += n_faces
        self.hook_edge_pull(pl)
        asm_refs.draw_world(self, pl, pv)             # the origin, its planes, reference planes and axes
        self.update_poses(render=False)
        self.outline_cids, self.outline_bases = ol_cids, ol_bases
        if self.lighting is not None:
            self.lighting.apply(self.scene_diag())
        self.set_outlines(ol_items, ol_pairs, ol_actors)
        self.update_shadow()
        self.draw_highlights(render=False)
        if self.cam is not None:
            pl.camera_position = self.cam
        elif self.entries:
            pl.camera_position = "iso"
            self.fit_model()
        else:
            pl.camera_position = "iso"
            pl.reset_camera()
        if self.lam_coarse is not None:
            self.lam_coarse.reset()                      # the camera as it is now is still; the coarse twins of the parts are made (lam.Coarse)
        try:
            pl.render()
        except Exception:
            pass

    def fit_model(self):
        """The view fitted to the components, from the direction it looks now - not to the planes and axes round the origin (AUD-8)."""
        pl = self.plotter
        b = asm_refs.model_bounds(self)
        if b is None:
            pl.reset_camera()
            return
        view3d.fit_box(pl, b[0], b[1], 1.25)                # (the same fit as the Part window's Zoom to Fit, with a bit more room round the components)
        self.note_fit()

    def zoom_fit(self):
        """Zoom to Fit (F): the components fill the view."""
        if self.plotter is not None:
            self.fit_model()
            self.plotter.render()

    def update_shadow(self):
        """The soft floor shadow under the components (drawn again when the scene is rebuilt, not while a component is being dragged)."""
        if self.shadow is None:
            return
        try:
            ms = []
            for cid, e in self.entries.items():
                c = self.asm.comp(cid)
                if c is not None and e.get("mesh") is not None:
                    ms.append((e["mesh"], self.asm.T4(c)))
            with self.lam_view():                         # (Large Assembly Mode: no shadow)
                self.shadow.update(ms)
        except Exception:
            pass

    LINE_RGB = (33, 38, 51)

    @staticmethod
    def rgb255(col):
        return [int(round(255 * float(v))) for v in col]

    def paint(self, e, col):
        """A part's surface colour (kept per cell, so that a face can be tinted on its own)."""
        for mt in (e["tint"], e["lod"]["tint"] if isinstance(e.get("lod"), dict) else None):          # (the coarse twin of Large Assembly Mode has its own copy of the colours)
            if mt is None:
                continue
            arr = mt.cell_data["rgb"]
            arr[:] = self.rgb255(col)
            mt.cell_data["rgb"] = arr
            mt.GetCellData().Modified()
            mt.Modified()

    def setup_fps(self):
        """Dev (Playground) build only: a frame-rate read-out at the bottom right of the 3D view, counted from the renders that really happen."""
        try:
            import channel
            if channel.name_of_channel() != "playground":
                return
        except Exception:  # noqa: BLE001
            return
        import time
        from PyQt6.QtCore import QTimer
        self._frames = []
        orig = self.plotter.render

        def counted(*a, **k):
            self._frames.append(time.perf_counter())
            return orig(*a, **k)
        self.plotter.render = counted
        lbl = QLabel("-- fps", self.plotter)
        lbl.setStyleSheet("background:rgba(255,255,255,170); color:#16324f; padding:2px 6px; border-radius:4px; font-size:11px;")
        lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.fps_label = lbl

        def tick():
            now = time.perf_counter()
            self._frames = [t for t in self._frames if now - t <= 1.0]
            lbl.setText(f"{len(self._frames)} fps")
            lbl.adjustSize()
            lbl.move(max(0, self.plotter.width() - lbl.width() - 8), max(0, self.plotter.height() - lbl.height() - 8))
            lbl.show()
            lbl.raise_()
        self.fps_timer = QTimer(self)
        self.fps_timer.timeout.connect(tick)
        self.fps_timer.start(400)

    def update_poses(self, render=True):
        poses = {}
        for cid, e in self.entries.items():
            c = self.asm.comp(cid)
            if c is None:
                continue
            M = self.asm.T4(c)
            poses[cid] = M
            e["actor"].user_matrix = M
            if isinstance(e.get("lod"), dict):
                e["lod"]["actor"].user_matrix = M            # the coarse twin sits where the part sits (Large Assembly Mode)
            if e["edges"] is not None:
                e["edges"].user_matrix = getattr(self, "_pull_S", np.eye(4)) @ M
        if self.outlines is not None and self.outlines.items:
            self.outlines.set_matrices([poses.get(cid) for cid in self.outline_cids])
        pulled = {id(a) for a, _c in getattr(self, "pull_actors", [])}
        S = getattr(self, "_pull_S", np.eye(4))
        for a, cid in self.hi_actors:
            c = self.asm.comp(cid)
            if c is not None:
                a.user_matrix = (S if id(a) in pulled else np.eye(4)) @ self.asm.T4(c)
        if self.mode == "measure" and not self._meas_busy:
            self.measure_timer.start()                       # the numbers follow the components (after the movement settles a little)
        if render and self.plotter is not None:
            try:
                self.plotter.render()
            except Exception:
                pass

    def base_color(self, c, k):
        base = self.part_base(c)
        pd = base.display if base is not None else {}
        return c.get("color") or pd.get("color") or view3d.part_rgb()

    def opacity_of(self, c):
        base = self.part_base(c)
        return float(c.get("opacity", 1.0)) * float((base.display if base is not None else {}).get("opacity", 1.0))

    def set_selected_color(self):
        for cid, e in self.entries.items():
            c = self.asm.comp(cid)
            if self.pat is not None and (c.get("derived") or {}).get("pat") == self.pat["data"]["id"]:
                continue                                              # the faded blue preview copies keep their colour
            col = view3d.select_rgb() if cid == self.sel_comp or self.pat_marked(cid) else self.base_color(c, e["k"])
            self.paint(e, col)
        if self.plotter is not None:
            self.plotter.render()

    def draw_highlights(self, render=True):
        pl = self.plotter
        for a, _cid in self.hi_actors:
            try:
                pl.remove_actor(a)
            except Exception:
                pass
        self.hi_actors = []
        for it in self.mate_sel + (self.pat.get("hi", []) if self.pat else []) + (self.rg["refs"] if self.rg else []) + (self.measure_items if self.mode == "measure" else []) + self.pick_sel:
            if it["kind"] in ("plane", "axis", "origin") or it["cid"] == "@":
                a = asm_refs.highlight_extra(self, pl, pv, it)
                if a is not None:
                    self.hi_actors.append((a, "@"))
                continue
            e = self.entries.get(it["cid"])
            if e is None:
                continue
            a = None
            if it["kind"] == "face":
                cs = np.where(np.array(e["mesh"].cell_data["face"]) == it["idx"])[0]
                if len(cs):
                    a = part_refgeo.add_face_highlight(pl, e["mesh"].extract_cells(cs), view3d.select_rgb())      # lifted + depth-biased: no speckle
            elif it["kind"] == "edge" and it["idx"] < len(e["polys"]):
                ml = pm_app.MainWindow.merged_lines([e["polys"][it["idx"]]])
                a = pl.add_mesh(ml, color=view3d.hover_rgb(), line_width=5, pickable=False, reset_camera=False)
                self.pull_actors.append((a, it["cid"]))
            elif it["kind"] == "vertex":
                a = pl.add_mesh(pv.PolyData(np.array([it["pt"]])), color=view3d.hover_rgb(), point_size=12, render_points_as_spheres=True,
                                pickable=False, reset_camera=False)
                self.pull_actors.append((a, it["cid"]))
            if a is not None:
                self.hi_actors.append((a, it["cid"]))
        if self.rg and self.rg.get("ent") is not None:                 # preview of the plane / axis being made
            try:
                pa, _ = asm_refs.shape_actor(self, pl, pv, self.rg["ent"], asm_refs.REF_COL, 0.3, asm_refs.scene_size(self), 1.4)
                self.hi_actors.append((pa, "@"))
            except Exception:
                pass
        self.draw_measure_lines()
        self.update_poses(render=render)

    # ------------------------------------------------------------------ Measure
    def measure_toggle(self):
        if self.mode == "measure":
            self.set_mode(None)
            return
        self.set_mode("measure", quiet=True)
        self.measure_items = []
        if self.measure_panel is None:
            import evaluate
            self.measure_panel = evaluate.MeasurePanel(self)
            for k in ("cc", "mx"):                                   # an assembly wants all three numbers
                self.measure_panel.opt[k].setChecked(True)
            self.measure_panel.opt["cc"].setText("Center")
            self.measure_panel.opt["cc"].setToolTip("Center to center: axis to axis for pipes, holes and straight edges")
        self.measure_panel.show()
        self.measure_update()
        self.say("Measure: click two points, edges, faces or pipes (Esc to stop).")

    def measure_end(self):
        """Leaving the tool: close the panel, take the lines and highlights away."""
        self.measure_items, self.meas_segs = [], []
        self.measure_timer.stop()
        if self.measure_panel is not None:
            self.measure_panel.hide()
        self.mode = None
        self.draw_highlights()

    def measure_stop(self):
        if self.mode == "measure":
            self.set_mode(None)

    def measure_clear(self):
        self.measure_items = []
        self.measure_update()

    def measure_pick(self, it):
        key = lambda i: (i["cid"], i["kind"], i["idx"], repr(i["ref"].get("r")) if i["cid"] == "@" or i["kind"] in ("plane", "axis", "origin") else "")
        same = [i for i in self.measure_items if key(i) == key(it)]
        if same:
            self.measure_items = [i for i in self.measure_items if i not in same]
        elif len(self.measure_items) >= 2:
            self.measure_items = [it]
        else:
            self.measure_items.append(it)
        self.measure_update()

    def measure_update(self):
        if self.measure_panel is None or self.mode != "measure":
            return
        self._meas_busy = True
        try:
            text, self.meas_segs = asm_measure.report(self.asm, self.measure_items, self.measure_panel.options(), unitctl.length_unit())
            self.measure_panel.out.setPlainText(text)
            self.draw_highlights()
        finally:
            self._meas_busy = False

    def draw_measure_lines(self):
        pl = self.plotter
        for a in self.meas_actors:
            try:
                pl.remove_actor(a)
            except Exception:
                pass
        self.meas_actors = []
        if self.mode != "measure" or pl is None:
            return
        for p, q, col in self.meas_segs:
            if float(np.linalg.norm(np.asarray(q) - np.asarray(p))) < 1e-9:
                continue
            for mesh, kw in ((pv.Line(np.asarray(p, float), np.asarray(q, float)), {"line_width": 4}),
                             (pv.PolyData(np.array([p, q], float)), {"point_size": 9, "render_points_as_spheres": True})):
                a = pl.add_mesh(mesh, color=col, lighting=False, pickable=False, reset_camera=False, **kw)
                try:                                                     # drawn over the parts, so a line inside a pipe is still seen
                    a.mapper.SetResolveCoincidentTopologyToPolygonOffset()
                    a.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(-1, -66000)
                    a.mapper.SetRelativeCoincidentTopologyPointOffsetParameter(-66000)
                except Exception:
                    pass
                self.meas_actors.append(a)

    # ------------------------------------------------------------------ the tree
    def link_tag(self, c, src, stale):
        """(the text after a component's name in the tree, its tooltip) for a component that follows a part: linked, linked with a changed part waiting, or the link lost."""
        if c.get("derived") or not am.is_embedded(c["path"]) or self.link_hook is None:
            return "", ""
        key = am.embed_key(c["path"])
        ent = self.asm.parts.get(key) or {}
        lid = ent.get("link")
        if not lid:
            return "", ""
        if lid not in src:
            lost = getattr(self.link_hook, "lost_text", None)
            if callable(lost):                                   # the place that holds the originals says why in its own words (a file that is not there)
                try:
                    return "  (link lost)", lost(self, lid)
                except Exception:                                # noqa: BLE001
                    pass
            return "  (link lost)", "The part this component followed is not wired to this assembly any more (or was deleted). The component keeps its last copy; wire the part in again to follow it."
        try:
            name = self.link_hook.describe(self, lid)
        except Exception:                                        # noqa: BLE001
            name = str(ent.get("name") or lid)
        note = getattr(self.link_hook, "edit_note", None)
        edit_how = "Edit Component opens the project that made it." if str(lid).startswith("file:") and callable(note) else "Edit Component edits the part itself."
        return ("  (linked, part changed)" if key in stale else "  (linked)"), f"Follows {name}. " + ("The part changed: Rebuild brings the new version in." if key in stale else edit_how)

    @staticmethod
    def shape_problem(pd):
        """(short text for the tree, full text) when a component is not all drawn: a part that has no shape, or a sub-assembly that lost some of its parts.  None when it is all there."""
        if pd is None:
            return None
        if getattr(pd, "is_sub", False):
            if not pd.missing:
                return None
            short = f"{pd.total - len(pd.missing)} of {pd.total} parts drawn"
            return short, short + ". No shape: " + "; ".join(f"{nm} ({why})" for nm, why in pd.missing)
        if pd.solid is None:
            why = asm_sub.no_shape_reason(pd)
            if why:
                return "no shape", f"no shape: {why}"
        return None

    def refresh_tree(self):
        self.busy = True
        self.tree.clear()
        a = self.asm
        root = QTreeWidgetItem(self.tree, [f"⬢  {os.path.splitext(self.title())[0]}"])
        root.setExpanded(True)
        for nm in ("Front", "Top", "Right"):
            p = QTreeWidgetItem(root, [f"▯  {nm} Plane"])
            p.setData(0, Qt.ItemDataRole.UserRole, ("wplane", nm))
            p.setFlags(p.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            p.setCheckState(0, Qt.CheckState.Checked if a.world_show.get(nm, True) else Qt.CheckState.Unchecked)
        o = QTreeWidgetItem(root, ["⊹  Origin"])
        o.setData(0, Qt.ItemDataRole.UserRole, ("worigin",))
        o.setFlags(o.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        o.setCheckState(0, Qt.CheckState.Checked if a.world_show.get("origin", True) else Qt.CheckState.Unchecked)
        if a.refs:
            rr = QTreeWidgetItem(root, [f"▱  Reference Geometry ({len(a.refs)})"])
            rr.setExpanded(True)
            for f in a.refs:
                it = QTreeWidgetItem(rr, [("▱  " if f["kind"] == "refplane" else "⁞  ") + f["name"]])
                it.setData(0, Qt.ItemDataRole.UserRole, ("aref", f["id"]))
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Checked if f.get("show", True) else Qt.CheckState.Unchecked)
                if f.get("suppressed"):
                    self.mark_suppressed(it, f)
                else:
                    try:
                        a.ref_entity(f["id"])
                    except am.MateError as ex:
                        it.setForeground(0, QBrush(QColor("#c00000")))
                        it.setToolTip(0, str(ex))
        link_src = self.link_sources(fresh=False)
        link_stale = set(al.stale(a.parts, link_src)) if link_src else set()
        comps = QTreeWidgetItem(root, [f"▣  Components ({len(a.components)})"])
        comps.setExpanded(True)
        problems = []                                              # components that are not (all) drawn, for the message in the status bar
        for c in a.components:
            tag = "(f)" if c.get("fixed") else ("(-)" if a.dof.get(c["id"], 6) else "")
            if c.get("suppressed"):
                tag = "(suppressed)"
            if c.get("derived"):
                tag = "(pattern)" if c["derived"].get("kind") != "mirror" else "(mirror)"
            lt = self.link_tag(c, link_src, link_stale)
            it = QTreeWidgetItem(comps, [f"{tag + ' ' if tag else ''}{c['name']}{'  (hidden)' if c.get('hidden') else ''}{lt[0]}"])
            if lt[0]:
                it.setToolTip(0, lt[1])
                if "(linked)" not in lt[0]:                              # a lost link, or a part that changed: it needs a look
                    it.setForeground(0, QBrush(QColor(ui_kit.WARN)))
            it.setData(0, Qt.ItemDataRole.UserRole, ("comp", c["id"]))
            if c.get("suppressed"):
                self.mark_suppressed(it, c)
            if self.d_ok(c) is False:
                it.setForeground(0, QBrush(QColor("#c00000")))
                it.setText(0, it.text(0) + "   ✖ part file not found")
            if not c.get("derived"):
                for nm in ("Front", "Top", "Right"):
                    p = QTreeWidgetItem(it, [f"▯  {nm} Plane"])
                    p.setData(0, Qt.ItemDataRole.UserRole, ("cplane", c["id"], nm))
                o = QTreeWidgetItem(it, ["⊹  Origin"])
                o.setData(0, Qt.ItemDataRole.UserRole, ("corigin", c["id"]))
                pd = self.part_doc(c)
                it.setIcon(0, icon_set.qicon("subassembly" if getattr(pd, "is_sub", False) else "component", 16))
                bad = self.shape_problem(pd)
                if bad:
                    it.setForeground(0, QBrush(QColor("#c00000")))
                    it.setText(0, it.text(0) + "   ✖ " + bad[0])
                    it.setToolTip(0, bad[1])
                    problems.append(f"{c['name']}: {bad[1]}")
                cfgs = [n for n in (a.part_cfgs_fn(c) or [])] if pd is not None else []
                if len(cfgs) > 1:
                    self.add_config_row(it, c, cfgs)
                if getattr(pd, "is_sub", False):
                    inside = QTreeWidgetItem(it, [f"▣  Parts inside ({len(pd.leaf_names)})"])
                    for nm in pd.leaf_names:
                        QTreeWidgetItem(inside, [nm]).setFlags(Qt.ItemFlag.ItemIsEnabled)
                    for nm, why in pd.missing:
                        q = QTreeWidgetItem(inside, [f"{nm}   ✖ no shape: {why}"])
                        q.setFlags(Qt.ItemFlag.ItemIsEnabled)
                        q.setForeground(0, QBrush(QColor("#c00000")))
                for g in (pd.features if pd is not None else []):
                    if g["kind"] in ("refplane", "refaxis") and g["id"] in pd.refgeo:
                        q = QTreeWidgetItem(it, [("▱  " if g["kind"] == "refplane" else "⁞  ") + g["name"]])
                        q.setData(0, Qt.ItemDataRole.UserRole, ("cref", c["id"], g["id"], g["kind"]))
            if c["id"] == self.sel_comp:
                self.tree.setCurrentItem(it)
        self.block_problems, self.block_stale = problems, bool(link_stale)
        text = "  |  ".join(problems)
        if text != getattr(self, "_shape_say", ""):                  # say it once, not at every refresh
            self._shape_say = text
            if text:
                self.say("Not all of it is drawn - " + text)
        if a.patterns:
            pp = QTreeWidgetItem(root, [f"☷  Patterns ({len(a.patterns)})"])
            pp.setExpanded(True)
            for p in a.patterns:
                it = QTreeWidgetItem(pp, [p["name"] + ("  (suppressed)" if p.get("suppressed") else "")])
                it.setData(0, Qt.ItemDataRole.UserRole, ("pattern", p["id"]))
                it.setToolTip(0, "Double-click (or right-click > Edit) to change the pattern.  Right-click: Suppress, Delete.  The Delete key removes it with its copies.")
                if p.get("suppressed"):
                    self.mark_suppressed(it, p)
        import sim_links
        import ext
        L = sim_links.sims(self) if ext.present("simulation") else []      # the links stay in the file when the add-on is not there
        if L:
            si = QTreeWidgetItem(root, [f"∿  Simulations ({len(L)})"])
            si.setExpanded(True)
            for e in L:
                sit = QTreeWidgetItem(si, ["∿  " + sim_links.label(e) + ("   ✖ file not found" if sim_links.missing(self, e) else "")])
                sit.setData(0, Qt.ItemDataRole.UserRole, ("sim", e["path"]))
                sit.setToolTip(0, sim_links.abs_of(self, e) + "\nDouble-click to open")
                if sim_links.missing(self, e):
                    sit.setForeground(0, QBrush(QColor("#c00000")))
        R = sim_links.renders(self) if ext.present("render") else []
        if R:
            ri = QTreeWidgetItem(root, [f"◉  Renders ({len(R)})"])
            ri.setExpanded(True)
            for e in R:
                rit = QTreeWidgetItem(ri, ["◉  " + sim_links.label(e) + ("   ✖ file not found" if sim_links.missing(self, e) else "")])
                rit.setData(0, Qt.ItemDataRole.UserRole, ("render", e["path"]))
                rit.setToolTip(0, sim_links.abs_of(self, e) + "\nDouble-click to open")
                if sim_links.missing(self, e):
                    rit.setForeground(0, QBrush(QColor("#c00000")))
        mm = QTreeWidgetItem(root, [f"⚯  Mates ({len(a.mates)})"])
        mm.setExpanded(True)
        for m in a.mates:
            st = a.status.get(m["id"], "")
            names = ", ".join(sorted({"Assembly" if r["c"] == "@" else (a.comp(r["c"]) or {"name": "?"})["name"] for r in m["refs"]}))
            it = QTreeWidgetItem(mm, [f"{m.get('name') or MATE_NAMES[m['type']] + m['id'][1:]}  ({names})" + ("  ✖" if st.startswith("error") else "  (suppressed)" if m.get("suppressed") else "")])
            it.setData(0, Qt.ItemDataRole.UserRole, ("mate", m["id"]))
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Unchecked if m.get("suppressed") else Qt.CheckState.Checked)
            if m.get("suppressed"):
                self.mark_suppressed(it, m)
            if st.startswith("error"):
                it.setForeground(0, QBrush(QColor("#c00000")))
                it.setToolTip(0, st)
        icon_set.decorate_tree(self.tree, "assembly")
        self.busy = False
        cur = self.tree.currentItem()
        if cur is not None and self.sel_comp:
            self.tree.scrollToItem(cur)                  # the selected component is highlighted and in view
        if getattr(self, "mini", None) is not None:
            self.mini.sync()

    def add_config_row(self, parent, c, cfgs):
        """The Configurations row of a component that has several: its icon, its label and a drop-down with the component's configurations."""
        row = QTreeWidgetItem(parent, [""])
        row.setData(0, Qt.ItemDataRole.UserRole, ("ccfg", c["id"]))
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 4, 0)
        h.setSpacing(5)
        pic = QLabel()
        pic.setPixmap(icon_set.pixmap("config", 16))
        h.addWidget(pic)
        h.addWidget(QLabel("Configurations"))
        box = QComboBox()
        box.addItems(cfgs)
        cur = self.asm.cfg_read("c:" + c["id"])
        box.setCurrentIndex(max(0, box.findText(str(cur))))
        box.setToolTip("Which configuration of this component the assembly uses (in the assembly's active configuration)")
        box.activated.connect(lambda _i, cid=c["id"], b=box: QTimer.singleShot(0, lambda: self.set_comp_config(cid, b.currentText())))
        h.addWidget(box)
        h.addStretch(1)
        self.tree.setItemWidget(row, 0, w)

    def set_comp_config(self, cid, name):
        a = self.asm
        c = a.comp(cid)
        if c is None or name == a.cfg_read("c:" + cid):
            return
        self.snapshot()
        key = "c:" + cid
        if key not in a.cfg["cols"]:
            a.cfg_add_col(key)                       # the Configurations table gets its column the first time
        a.cfg_set_cell(a.cfg["active"], key, name)
        self.config_changed()

    def d_ok(self, c):
        if c.get("derived"):
            return True
        return self.part_doc(c) is not None

    def tree_selected(self, cur, _prev):
        if self.busy or cur is None:
            return
        data = cur.data(0, Qt.ItemDataRole.UserRole) or (None,)
        if asm_refs.pick_from_data(self, data):
            return
        if self.mode in ("mate", "refgeo"):
            return
        if data[0] in ("comp", "cplane", "corigin", "cref"):
            self.sel_comp = data[1]
            self.set_selected_color()
            self.show_comp_props()                      # filled in for when you open Properties; the tab itself is left alone
        elif data[0] == "mate":
            self.show_mate_props(data[1])
        # a pattern row is only selected by a click (like a mate or a reference plane): it opens by double-click or right-click > Edit,
        # so Delete, Suppress and Rename can act on it from the tree

    def tree_menu(self, pos):
        it = self.tree.itemAt(pos)
        if it is None:
            return
        data = it.data(0, Qt.ItemDataRole.UserRole) or (None,)
        if data[0] == "comp" and self.mode is None and self.sel_comp != data[1]:
            self.tree.setCurrentItem(it)                # a right-click selects the component first, so the menu is about the part you clicked
        menu = QMenu(self)
        if data[0] in ("comp", "mate", "pattern", "aref") and not (data[0] == "comp" and (self.asm.comp(data[1]) or {}).get("derived")):
            menu.addAction("Rename...   (F2)").triggered.connect(lambda: self.rename_item(data[0], data[1]))
            menu.addSeparator()
        if data[0] == "comp":
            self.component_menu(menu, data[1])
        elif data[0] == "render":
            menu.addAction("Open render").triggered.connect(lambda: self.open_linked_sim(data[1], "renders"))
            menu.addAction("Remove from this list (the file stays)").triggered.connect(lambda: self.unlink_sim(data[1], "renders"))
        elif data[0] == "sim":
            menu.addAction("Open simulation").triggered.connect(lambda: self.open_linked_sim(data[1]))
            menu.addAction("Remove from this list (the file stays)").triggered.connect(lambda: self.unlink_sim(data[1]))
        elif data[0] == "aref":
            menu.addAction("Edit").triggered.connect(lambda: asm_refs.start(self, "refplane", edit=data[1]))
            self.suppress_menu_action(menu, "aref", data[1])
            menu.addAction("Delete").triggered.connect(lambda: asm_refs.delete_ref(self, data[1]))
        elif data[0] == "mate":
            m = self.asm.mate(data[1])
            menu.addAction("Edit Mate").triggered.connect(lambda: self.mate_edit_start(data[1]))
            self.suppress_menu_action(menu, "mate", data[1])
            menu.addAction("Delete Mate").triggered.connect(lambda: self.delete_mate(data[1]))
        elif data[0] == "pattern":
            menu.addAction("Edit").triggered.connect(lambda: self.pattern_edit(data[1]))
            self.suppress_menu_action(menu, "pattern", data[1])
            menu.addAction("Delete").triggered.connect(lambda: self.pattern_delete(data[1]))
        if menu.actions():
            menu.exec(self.tree.viewport().mapToGlobal(pos))

    def rename_item(self, kind=None, iid=None, new=None):
        """Right-click > Rename or F2 on a component, mate, pattern or reference item."""
        if kind is None:
            it = self.tree.currentItem()
            data = (it.data(0, Qt.ItemDataRole.UserRole) or (None, None)) if it is not None else (None, None)
            kind, iid = data[0], data[1]
        group = {"comp": self.asm.components, "mate": self.asm.mates, "pattern": self.asm.patterns, "aref": self.asm.refs}.get(kind)
        item = next((x for x in group if x["id"] == iid), None) if group is not None else None
        if item is None or item.get("derived"):
            return
        cur = self.asm.mate_label(item) if kind == "mate" else item["name"]
        if new is None:
            new, ok = QInputDialog.getText(self, "Rename", "New name:", QLineEdit.EchoMode.Normal, cur)
            if not ok:
                return
        if new.strip() == cur:
            return
        self.snapshot()
        try:
            self.asm.rename(kind, iid, new)
        except am.MateError as ex:
            self.undo_pop()
            self.say(f"Not renamed: {ex}")
            return
        self.refresh_derived()
        self.update_all()

    def component_menu(self, menu, cid):
        c = self.asm.comp(cid)
        if c is None:
            return
        if not c.get("derived"):
            menu.addAction("Float" if c.get("fixed") else "Fix").triggered.connect(lambda: self.toggle_fixed(cid))
            menu.addAction("Edit Component").triggered.connect(lambda: (setattr(self, "sel_comp", cid), self.edit_component()))
            menu.addAction("Duplicate component   (Ctrl+C, Ctrl+V)").triggered.connect(lambda: self.duplicate_component(cid))
        menu.addAction("Show" if c.get("hidden") else "Hide").triggered.connect(lambda: self.toggle_hidden(cid))
        if not c.get("derived"):
            self.suppress_menu_action(menu, "comp", cid)
            menu.addAction("Delete Component").triggered.connect(lambda: self.delete_component(cid))

    # ------------------------------------------------------------------ component commands
    def insert_dialog(self):
        hook = getattr(self, "insert_hook", None)            # the Workbench offers the parts of its project first (and "Browse for a file...")
        if hook is not None and hook(self):
            return
        import exchange_dialog
        files, _ = QFileDialog.getOpenFileNames(self, "Insert components", os.path.dirname(self.path) if self.path else "", exchange_dialog.INSERT_FILTER)
        if files:
            self.insert_files(files)

    def insert_files(self, files):
        """files: paths (.gpd, .gpa, or a STEP file: its solids come in as copies inside the assembly) and {"name", "kind", "text", "link"} (a part the Workbench holds; a STEP file's
        solids).  The solids of one STEP file that came in as separate components ("group") keep their places in relation to each other."""
        import exchange_dialog
        files = exchange_dialog.expand_step_files(self, files)
        files = self.link_files(files)
        if not files:
            return
        self.snapshot()
        group_x, group_fixed = {}, set()                      # where the solids of a STEP file went as a group, and whether they are fixed (the assembly was empty)
        for f in files:
            label = f["name"] if isinstance(f, dict) else os.path.basename(f)
            if self.embed or isinstance(f, dict):
                c = self.embed_component(f)                  # a copy goes into the assembly: no path, no loop
                if c is None:
                    continue
            else:
                if f.lower().endswith(".gpa"):
                    if self.path and os.path.normcase(os.path.abspath(f)) == os.path.normcase(os.path.abspath(self.path)):
                        self.say("An assembly cannot contain itself.")
                        continue
                    try:
                        ok = asm_sub.sub_doc(self, f, None) is not None
                    except asm_sub.SubLoop:
                        self.say(f"{os.path.basename(f)} contains this assembly - inserting it would make a loop.")
                        continue
                    if not ok:
                        self.say(f"{os.path.basename(f)} could not be opened.")
                        continue
                c = self.asm.add_component(f, fixed=not self.asm.components)
            try:                                    # a part / assembly with several configurations gets its choosing column at once, and a row for each of its configurations
                if len(self.asm.part_cfgs_fn(c) or []) > 1:
                    self.asm.cfg_add_col("c:" + c["id"])
                    self.follow_configs(only={c["id"]}, fresh={c["id"]}, snapshot=False)
            except Exception:
                pass
            d = self.part_doc(c)
            grp = f.get("group") if isinstance(f, dict) else None
            if grp is not None and grp in group_fixed:
                c["fixed"] = True
            if d is None or d.solid is None:
                self.say(f"{label} has no solid yet (or could not be opened).")
            elif grp is not None and grp in group_x:
                c["pos"] = [group_x[grp], 0.0, 0.0]               # the same shift for every solid of the file, so they stay as they were to each other
            else:
                if grp is not None and len(self.asm.components) == 1:
                    group_x[grp] = 0.0                            # the assembly was empty: the solids stay where the file has them, fixed
                    group_fixed.add(grp)
                    c["fixed"] = True
                elif len(self.asm.components) > 1:
                    bb = d.solid.bounding_box()
                    right = -1e18
                    for o in self.asm.components[:-1]:
                        od = self.part_doc(o)
                        if od is not None and od.solid is not None:
                            ob = od.solid.bounding_box()
                            right = max(right, o["pos"][0] + ob.max.X)
                    if right > -1e17:
                        x = right + 20 - (f["group_min_x"] if grp is not None else bb.min.X)      # beside what is there; a file's solids by the left edge of all of them
                        c["pos"] = [x, 0.0, 0.0]
                        if grp is not None:
                            group_x[grp] = x
            self.sel_comp = c["id"]
        self.solve_all()
        self.update_all(fit=len(self.asm.components) == len(files))
        self.say("The first component is fixed; the others float. Use Move Component, or Mate to put them together.")

    def duplicate_component(self, cid):
        """A copy of a component: the same part / assembly and configuration, floating (not fixed, no mates), set beside the original and selected.
        One undo step.  Returns the new component's id (None when there is nothing to copy)."""
        src = self.asm.comp(cid)
        if src is None or src.get("derived"):
            if src is not None:
                self.say("A pattern copy cannot be duplicated: duplicate the component it was made from.")
            return None
        self.snapshot()
        c = copy.deepcopy(src)
        n = 1 + sum(1 for o in self.asm.components if o.get("base") == src.get("base"))
        c["id"] = self.asm.next_id("C")
        c["name"] = f"{src.get('base', 'Part')}<{n}>"
        while any(o["name"] == c["name"] for o in self.asm.components):
            n += 1
            c["name"] = f"{src.get('base', 'Part')}<{n}>"
        c["fixed"], c["hidden"] = False, False
        c.pop("derived", None)
        shift = 30.0
        try:
            d = self.part_doc(src)
            if d is not None and d.solid is not None:
                bb = d.solid.bounding_box()
                shift = float(bb.size.X) + 10.0
        except Exception:
            pass
        c["pos"] = [src["pos"][0] + shift, src["pos"][1], src["pos"][2]]
        self.asm.components.append(c)
        for key in (f"c:{cid}", f"x:{cid}"):                      # its choice of configuration / suppress switch is copied row by row
            if key in self.asm.cfg.get("cols", []):
                nk = key.split(":")[0] + ":" + c["id"]
                self.asm.cfg["cols"].append(nk)
                for row in self.asm.cfg["cells"].values():
                    if key in row:
                        row[nk] = row[key]
        self.sel_comp = c["id"]
        self.solve_all()
        self.update_all()
        self.say(f"Duplicated: {c['name']} is beside the original and selected - drag it into place.")
        return c["id"]

    def copy_selected(self):
        if self.sel_comp is not None and self.asm.comp(self.sel_comp) is not None:
            self.clip_comp = self.sel_comp
            self.say(f"Copied {self.asm.comp(self.sel_comp)['name']}  (Ctrl+V to paste).")

    def paste_component(self):
        cid = getattr(self, "clip_comp", None)
        if cid is None or self.asm.comp(cid) is None:
            self.say("Nothing copied: select a component and press Ctrl+C.")
            return
        self.duplicate_component(cid)

    def toggle_fixed(self, cid):
        self.snapshot()
        c = self.asm.comp(cid)
        c["fixed"] = not c.get("fixed")
        self.solve_all()
        self.update_all()

    def toggle_hidden(self, cid):
        c = self.asm.comp(cid)
        c["hidden"] = not c.get("hidden")
        self.update_all()

    def delete_component(self, cid):
        c = self.asm.comp(cid)
        if c is None:
            return
        n = len([m for m in self.asm.mates if any(r["c"] == cid for r in m["refs"])])
        if QMessageBox.question(self, "Delete component", f"Delete {c['name']}" + (f" and its {n} mate(s)?" if n else "?")) != QMessageBox.StandardButton.Yes:
            return
        self.snapshot()
        self.asm.remove_component(cid)
        self.sel_comp = None
        self.solve_all()
        self.update_all()

    def mini_pick(self, data):
        return asm_refs.mini_pick(self, data)

    def open_linked_sim(self, path_key, attr="sims"):
        import sim_links
        e = next((x for x in sim_links.links(self, attr) if x["path"] == path_key), None)
        if e is not None and sim_links.open_sim(self, e) is None:
            self.say("That simulation file was not found: " + sim_links.abs_of(self, e))

    def unlink_sim(self, path_key, attr="sims"):
        import sim_links
        e = next((x for x in sim_links.links(self, attr) if x["path"] == path_key), None)
        if e is not None:
            self.snapshot()
            sim_links.remove(self, sim_links.abs_of(self, e), attr)
            self.refresh_tree()

    def tree_double(self, it, _c):
        data = it.data(0, Qt.ItemDataRole.UserRole) or ("",)
        if data[0] == "sim":
            self.open_linked_sim(data[1])
        elif data[0] == "render":
            self.open_linked_sim(data[1], "renders")
        elif data[0] == "comp":
            return                                      # double-click on a component does nothing (it is selected by the first click)
        elif data[0] == "mate" and self.mode is None:
            self.mate_edit_start(data[1])
        elif data[0] == "aref" and self.mode is None:
            asm_refs.start(self, "refplane", edit=data[1])
        elif data[0] == "pattern" and self.mode is None:
            self.pattern_edit(data[1])

    def tree_checked(self, it, col):
        if self.busy:
            return
        data = it.data(0, Qt.ItemDataRole.UserRole) or ("",)
        on = it.checkState(0) == Qt.CheckState.Checked
        if data[0] in ("wplane", "worigin", "aref"):
            if data[0] == "wplane":
                self.asm.world_show[data[1]] = on
            elif data[0] == "worigin":
                self.asm.world_show["origin"] = on
            else:
                f = next((r for r in self.asm.refs if r["id"] == data[1]), None)
                if f is not None:
                    f["show"] = on
            QTimer.singleShot(0, self.rebuild_scene)
            return
        if data[0] != "mate" or self.mode is not None:
            QTimer.singleShot(0, self.update_all)
            return
        m = self.asm.mate(data[1])
        if m is not None and (it.checkState(0) == Qt.CheckState.Unchecked) != bool(m.get("suppressed")):
            QTimer.singleShot(0, lambda mid=data[1]: self.mate_suppress(mid))

    def delete_selected(self):
        cur = self.tree.currentItem()
        data = (cur.data(0, Qt.ItemDataRole.UserRole) if cur is not None else None) or ("",)
        if self.mode is None and data[0] == "mate" and self.tree.hasFocus():
            self.delete_mate(data[1])
            return
        if self.mode is None and data[0] == "aref" and self.tree.hasFocus():
            asm_refs.delete_ref(self, data[1])
            return
        if self.mode is None and data[0] == "pattern" and self.tree.hasFocus():
            self.pattern_delete(data[1])                # the pattern goes with its copies; the original components stay
            return
        if self.mode is None and self.sel_comp and self.tree.hasFocus():
            self.delete_component(self.sel_comp)

    def delete_mate(self, mid):
        self.snapshot()
        self.asm.mates = [m for m in self.asm.mates if m["id"] != mid]
        self.solve_all()
        self.update_all()

    def mate_suppress(self, mid):
        self.toggle_suppress("mate", mid)

    def item_label(self, kind, iid):
        o = self.asm._item(kind, iid)
        if o is None:
            return "?"
        return self.asm.mate_label(o) if kind == "mate" else o["name"]

    def mark_suppressed(self, it, o):
        """A suppressed item in the tree: grey and struck through (suppressed is not the same as hidden)."""
        it.setForeground(0, QBrush(QColor("#888888")))
        f = it.font(0)
        f.setStrikeOut(True)
        it.setFont(0, f)
        by = o.get("sup_by")
        if by:
            k2, _, i2 = by.partition(":")
            it.setToolTip(0, "Suppressed: it depends on " + self.item_label(k2, i2) + ".")
            if "(suppressed" not in it.text(0):
                it.setText(0, it.text(0) + f"  (suppressed with {self.item_label(k2, i2)})")
        else:
            it.setToolTip(0, "Suppressed: left out of the assembly (not drawn, not solved). Hide only stops it being drawn.")

    def suppress_menu_action(self, menu, kind, iid):
        """'Suppress' / 'Unsuppress' for a component, mate, pattern or reference item, with how many others follow it."""
        o = self.asm._item(kind, iid)
        if o is None:
            return
        if o.get("suppressed"):
            key = f"{kind}:{iid}"
            n = sum(1 for g in (self.asm.components, self.asm.mates, self.asm.refs, self.asm.patterns) for x in g if x.get("sup_by") == key)
            menu.addAction("Unsuppress" + (f"  (and {n} that followed it)" if n else "")).triggered.connect(lambda: self.toggle_suppress(kind, iid))
        else:
            n = len(self.asm.suppress_closure(kind, iid))
            menu.addAction("Suppress" + (f"  (and {n} that depend{'' if n != 1 else 's'} on it)" if n else "")).triggered.connect(
                lambda: self.toggle_suppress(kind, iid))

    def toggle_suppress(self, kind, iid):
        """Suppress / unsuppress a component, mate, pattern or reference item - and what is built on it.  One undo step."""
        o = self.asm._item(kind, iid)
        if o is None or o.get("derived"):
            return
        self.snapshot()
        going = not o.get("suppressed")
        changed = self.asm.set_suppressed(kind, iid, going)
        if kind == "comp" and going and self.sel_comp == iid:
            self.sel_comp = None
        self.solve_all()
        self.refresh_derived()
        self.update_all()
        names = ", ".join(self.item_label(k, i) for k, i in changed)
        self.say(f"{self.item_label(kind, iid)} {'suppressed' if going else 'unsuppressed'}" + (f" - and {names}, which {'depend on it' if going else 'followed it'}." if changed else "."))

    def edit_component(self):
        c = self.asm.comp(self.sel_comp) if self.sel_comp else None
        if c is None:
            self.say("Select a component first.")
            return
        if c.get("derived"):
            c = self.asm.root(c) or c
        if self.shell is None:
            self.say("Edit Component works inside the full program window.")
            return
        if am.is_embedded(c["path"]):
            ent = self.asm.parts.get(am.embed_key(c["path"])) or {}
            if ent.get("link") and ent["link"] in self.link_sources(fresh=False):
                return self.edit_linked(ent["link"])
            if ent.get("link"):
                self.say("The part this component followed is not wired to this assembly any more, so this is a plain copy: wire the part in again to follow it. You are editing the copy.")
            return self.edit_embedded(c)
        self.shell.open_part(self.abs(c["path"]))

    # ------------------------------------------------------------------ components that follow a part kept somewhere else (asm_links.py)
    def link_sources(self, fresh=True):
        """{link id: the JSON of the original} of the originals that are wired to this assembly; {} when nothing in it is linked or nothing holds originals.  fresh: the places
        where originals are edited are read first (not needed just to draw the tree)."""
        h = self.link_hook
        if h is None or not al.linked(self.asm.parts):
            return {}
        try:
            return h.sources(self, fresh) or {}
        except Exception as ex:                                  # noqa: BLE001
            self.say(f"The linked parts could not be looked at: {ex}")
            return {}

    def link_files(self, files):
        """Files brought into an assembly that keeps its own copies (the Workbench): one that a project saved as a linked standalone is offered as a component that follows the file (the
        place that holds the originals asks follow or copy, link_hook.file_item).  -> the files, with those replaced by items, and the ones that were cancelled left out."""
        conv = getattr(self.link_hook, "file_item", None) if self.embed else None
        if not callable(conv):
            return files
        out = []
        for f in files:
            if isinstance(f, str) and f.lower().endswith((".gpd", ".gpa")):
                try:
                    it = conv(self, f)
                except Exception as ex:                          # noqa: BLE001
                    self.say(f"{os.path.basename(f)} could not be looked at: {ex}")
                    it = None
                if it is False:
                    continue
                out.append(it if it is not None else f)
            else:
                out.append(f)
        return out

    def edit_linked(self, lid):
        """Edit Component on a component that follows an original: the original's own editor opens (changing it changes every assembly that follows it)."""
        try:
            w = self.link_hook.edit(self, lid)
        except Exception as ex:                                  # noqa: BLE001
            self.say(f"The part could not be opened: {ex}")
            return None
        if w is None:
            self.say("The part could not be opened.")
        else:
            note = getattr(self.link_hook, "edit_note", None)
            text = note(self, lid) if callable(note) else None
            self.say(text or "This component follows the part: you are editing the part itself. Come back to the assembly to rebuild it with the change.")
        return w

    def ask_rebuild(self, names):
        """The question when a linked part changed.  -> True to rebuild.  (Replaced in the tests.)"""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Rebuild the assembly")
        what = f"The linked part {names[0]} changed." if len(names) == 1 else "These linked parts changed: " + ", ".join(names) + "."
        box.setText(what + "\n\nRebuild the assembly with the new version?")
        box.setInformativeText("A mate that used something the change took away can break. Undo brings the old version back.")
        yes = box.addButton("Rebuild", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(yes)
        box.exec()
        return box.clickedButton() is yes

    def follow_configs(self, only=None, fresh=(), linked_only=False, snapshot=True):
        """The rows of the configuration table follow the configurations of the parts (asm_cfg_follow.py): one row per configuration of a part, with the same name, setting that
        component's column to it.  linked_only: only the components that follow a part in the Workbench.  snapshot: one undo step when something changes (False when the caller made
        one).  -> the report of asm_cfg_follow.follow, or None when nothing changed."""
        a = self.asm
        a.cfg_capture()
        if a.cfg.get("src"):                                 # a sheet drives the table: its rows are the sheet's
            if not linked_only:
                src = a.cfg["src"]
                unused = a.cfg_unused()
                self.say(f"The table is driven by the sheet table '{src.get('section') or 'sheet'}': add the rows there."
                         + (" No row uses: " + ", ".join(f"{c} / {n}" for c, n in unused) + "." if unused else ""))
            return None
        comps = [c for c in a.components if not c.get("derived")]
        if linked_only:
            comps = [c for c in comps if am.is_embedded(c.get("path", "")) and (a.parts.get(am.embed_key(c["path"])) or {}).get(al.LINK)]

        def part_cfg_of(c):
            d = self.part_base(c)
            return d.cfg if d is not None else None
        trial = copy.deepcopy(a.cfg)
        rep = asm_cfg_follow.follow(trial, comps, part_cfg_of, only, fresh)
        if trial == a.cfg:
            return None
        if snapshot:
            self.snapshot()
        a.cfg.clear()
        a.cfg.update(trial)
        self.doc_memo.clear()
        try:
            self.cfg_panel.refresh()
        except Exception:                                    # noqa: BLE001
            pass
        bits = []
        if rep["added"]:
            bits.append("configurations added: " + ", ".join(rep["added"]))
        if rep["renamed"]:
            bits.append("renamed with the part: " + ", ".join(f"{o} to {n}" for o, n in rep["renamed"]))
        if rep["gone"]:
            bits.append("no longer in the part: " + ", ".join(rep["gone"]))
        if bits:
            self.say("The configuration table follows its parts - " + "; ".join(bits) + ".")
        return rep

    def link_rebuild(self, ask=True):
        """Renews the copies of the linked parts that changed.  ask: ask first (coming back to the tab); a "Not now" is remembered, so the same change is not asked about again.
        One undo step.  -> True when the copies were renewed."""
        parts = self.asm.parts
        src = self.link_sources()
        keys = al.stale(parts, src)
        if not keys:
            self._link_declined = None
            return False
        sig = al.signature(parts, src, keys)
        if ask:
            if self._link_declined == sig:
                return False
            if not self.ask_rebuild([str(parts[k].get("name") or k) for k in keys]):
                self._link_declined = sig
                return False
        self.snapshot()
        ren = {}
        done = al.pull(parts, src, ren)
        if ren:                                                  # a configuration the part renamed: the components (and the rows of the table) that use it keep using it
            al.follow(self.asm.components, self.asm.cfg, ren, lambda c: am.embed_key(c["path"]) if am.is_embedded(c.get("path", "")) else None)
        self._link_declined = None
        self.doc_memo.clear()
        self.mesh_cache.clear()
        self.lod_cache.clear()
        self.part_cache = {k: v for k, v in self.part_cache.items() if not (isinstance(k, tuple) and k and k[0] == "embedded")}
        replaced = self.close_copy_edits(done)
        self.follow_configs(linked_only=True, snapshot=False)         # a configuration the part gained, renamed or lost
        try:
            self.link_hook.pulled(self)
        except Exception:                                        # noqa: BLE001
            pass
        self._link_note = "Rebuilt with the new version of " + ", ".join(str(parts[k].get("name") or k) for k in done) + "." + (" The copy that was open for editing was replaced." if replaced else "")
        self.say(self._link_note)
        self._link_snapshotted = True                                # (the mates that follow their parts are brought up to date inside this one undo step)
        return True

    def close_copy_edits(self, keys):
        """A copy that was being edited in its own tab (Edit Component, while its link was lost) and is renewed from its part: the tab would win over the new copy, so it is closed (what was
        edited in it is replaced, as the person asked for the rebuild).  -> True when a tab was closed."""
        out = False
        for k in keys:
            tmp = self.embed_edit.pop(k, None)
            i = self.shell.find_tab(tmp) if tmp and self.shell is not None else None
            if i is None:
                continue
            w = self.shell.tabs.widget(i)
            try:
                if w.is_dirty():
                    w.save()                                     # (a temporary file: the tab can then close without a question)
            except Exception:                                    # noqa: BLE001
                pass
            out = self.shell.close_tab(i) or out
        return out

    def edit_embedded(self, c):
        """Edit Component on a copy that lives inside this assembly: the copy is written to a temporary file and opened in a tab of its own; the assembly sees the edits at once
        (embedded_base reads the tab's Document) and keeps them (sync_embedded).  Only this assembly's copy changes."""
        import tempfile
        key = am.embed_key(c["path"])
        ent = self.asm.parts.get(key)
        if ent is None:
            self.say("That component's copy is missing from the assembly.")
            return None
        self.sync_embedded()
        tmp = self.embed_edit.get(key)
        if tmp and self.shell.find_tab(tmp) is not None:
            i = self.shell.find_tab(tmp)
            self.shell.tabs.setCurrentIndex(i)
            return self.shell.tabs.widget(i)
        if self.embed_dir is None:
            self.embed_dir = tempfile.mkdtemp(prefix="opara_emb_")
        is_asm = ent.get("kind") == "assembly"
        tmp = os.path.join(self.embed_dir, f"{key}_{ent.get('name') or 'part'}{'.gpa' if is_asm else '.gpd'}")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(ent["asm" if is_asm else "doc"], indent=1))
        self.embed_edit[key] = tmp
        w = self.shell.open_part(tmp)
        if w is not None:
            w.no_session = True                              # it lives in a temporary folder: not in the session, not in the recent list
            w.depends_on = lambda: self                      # closing the assembly closes it
            w.title = lambda n=c["name"]: f"{n} (in the assembly)"
            if hasattr(w, "asm"):
                w.embed = True                               # an assembly copy edited in its own window keeps its parts inside it too
        return w

    def refresh_parts(self, manual=False):
        """Called when this tab is shown again (and by the Rebuild button, manual=True): pick up edited parts.  The linked parts that changed are renewed first: coming back to the tab
        asks, the Rebuild button does not."""
        self._link_note, self._link_snapshotted = "", False
        renewed = self.link_rebuild(ask=not manual)
        self.sync_embedded()
        self.asm._cache.clear()
        self.doc_memo.clear()
        self.__dict__.pop("sub_cache", None)
        note = self.follow_mates() if (manual or renewed) else ""
        self.solve_all()
        self.mesh_cache.clear()
        self.lod_cache.clear()
        self.update_all()
        if note:
            self.say(((self._link_note + " ") if self._link_note else "Rebuilt. ") + note)

    def follow_mates(self):
        """After the parts were rebuilt: every mate looks its faces, edges and points up again by name, and is brought up to date (one undo step with the rebuild).  -> the summary
        for the status line: how many mates followed and which ones could not find their face again (they are listed with their reason in Mate Report; pick them again)."""
        before = None if self._link_snapshotted else self.asm.to_json()
        try:
            rep = self.asm.follow_refs(True)
        except Exception:                                            # noqa: BLE001
            return ""
        self.follow_report = rep
        if rep["changed"] and before is not None:
            self.rec_ver += 1
            self.undo.append((before, self.sel_comp))
            del self.undo[:-60]
            self.redo.clear()
        if not rep["mates"]:
            return ""
        bad = rep["lost"] + rep["ambiguous"]
        names = sorted({n for n, _ in bad})
        n_ok = rep["followed"]
        nouns = [w for w in ("face", "edge", "point") if any(f"the {w} it refers to" in r or f"more than one {w}" in r for _, r in bad)] or ["face"]
        out = f"{n_ok} mate{'s' if n_ok != 1 else ''} followed"
        if names:
            out += f", {len(names)} could not find {'its' if len(names) == 1 else 'their'} {' or '.join(nouns)} again ({', '.join(names[:4])}{', ...' if len(names) > 4 else ''}): pick {'it' if len(names) == 1 else 'them'} again."
        else:
            out += "."
        return out

    # ------------------------------------------------------------------ properties
    def clear_props(self):
        while self.props_lay.count():
            it = self.props_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    # ------------------------------------------------------------------ globals of the assembly
    def build_globals_tab(self):
        """The assembly's own Globals: a name and an equation.  Any number box of the assembly (component position, mate
        distance / angle, pattern spacing) takes these names or a formula, so changing a global moves the model."""
        self.gbusy = False
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.addWidget(QLabel("Globals of this assembly.  Type a name or formula (e.g.  Gap*2 + 5) in a position, mate distance or pattern spacing box."))
        self.gtab = QTableWidget(0, 4)
        self.gtab.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.gtab.itemChanged.connect(self.global_edited)
        lay.addWidget(self.gtab)
        row = QHBoxLayout()
        b = QPushButton("+ Global")
        b.clicked.connect(self.global_add)
        row.addWidget(b)
        b = QPushButton("- Delete")
        b.clicked.connect(self.global_del)
        row.addWidget(b)
        lay.addLayout(row)
        self.left.addTab(box, icons.icon("tab equations", 26), "")
        self.left.setTabToolTip(self.left.count() - 1, "Globals (equations)")

    def refresh_globals(self):
        self.gbusy = True
        t = self.gtab
        t.setRowCount(len(self.asm.params))
        t.setHorizontalHeaderLabels(["Name", f"Equation ({unitctl.length_unit()})", "Value", "Type"])
        try:
            self.asm.evaluate_params()
        except am.MateError:
            pass
        for r, (k, e) in enumerate(self.asm.params.items()):
            kind = self.asm.param_kinds.get(k, "length")
            t.setItem(r, 0, QTableWidgetItem(k))
            t.setItem(r, 1, QTableWidgetItem(unitctl.expr_to_display(str(e), kind)))
            val = self.asm.values.get(k)
            if val is not None and kind == "length":
                val = unitctl.to_disp(val)
            v = QTableWidgetItem(f"{val:.6g}" if val is not None else "?")
            v.setFlags(Qt.ItemFlag.ItemIsEnabled)
            t.setItem(r, 2, v)
            cb = QComboBox()
            cb.addItems(["length", "number", "angle"])
            cb.setCurrentText(kind)
            cb.currentTextChanged.connect(lambda txt, k=k: self.global_kind(k, txt))
            t.setCellWidget(r, 3, cb)
        self.gbusy = False

    def global_kind(self, name, kind):
        if self.gbusy:
            return
        self.snapshot()
        if kind == "length":
            self.asm.param_kinds.pop(name, None)
        else:
            self.asm.param_kinds[name] = kind
        self.refresh_globals()

    def global_edited(self, _item):
        if self.gbusy:
            return
        self.snapshot()
        new, old = {}, self.asm.params
        for r in range(self.gtab.rowCount()):
            k = (self.gtab.item(r, 0).text() if self.gtab.item(r, 0) else "").strip()
            e = (self.gtab.item(r, 1).text() if self.gtab.item(r, 1) else "").strip()
            if k and k.isidentifier():
                kind = self.asm.param_kinds.get(k, "length")
                if k in old and e == unitctl.expr_to_display(str(old[k]), kind):
                    new[k] = old[k]
                else:
                    new[k] = unitctl.expr_from_display(e, kind) if e else "0"
        self.asm.param_kinds = {k: v for k, v in self.asm.param_kinds.items() if k in new}
        self.asm.params = new
        self.solve_all()
        self.update_all()

    def global_add(self):
        self.snapshot()
        n = 1
        while f"P{n}" in self.asm.params:
            n += 1
        self.asm.params[f"P{n}"] = unitctl.expr_from_display("10")
        self.solve_all()
        self.update_all()

    def global_del(self):
        r = self.gtab.currentRow()
        if r >= 0 and self.gtab.item(r, 0):
            self.snapshot()
            self.asm.params.pop(self.gtab.item(r, 0).text(), None)
            self.solve_all()
            self.update_all()

    def parse_field(self, text, length):
        """What was typed in a number box -> (number in mm / degrees / as it is, formula in mm or None).  A number, a number with a
        unit ('2 in'), a global name or a formula (Gap*2 + 3).  Raises ValueError."""
        t = str(text).strip().lstrip("=").strip()
        if not t:
            raise ValueError("empty")
        try:
            return (unitctl.from_disp(float(t)) if length else float(t)), None
        except ValueError:
            pass
        mm_text = unitctl.expr_from_display(t, "length" if length else "number")
        try:
            self.asm.evaluate_params()
            val = self.asm.eval_expr(mm_text)
        except am.MateError as ex:
            raise ValueError(str(ex))
        has_name = any(isinstance(n, ast.Name) and n.id not in am.FUNCS for n in ast.walk(ast.parse(mm_text, mode="eval")))
        return val, (mm_text if has_name else None)

    def field_text(self, key, value, length):
        """The text a number box starts with: the formula when the number is driven by one."""
        ex = self.asm.exprs.get(key) if key else None
        if ex:
            return unitctl.expr_to_display(ex, "length" if length else "number")
        return unitctl.num(unitctl.to_disp(value), 8) if length else unitctl.num(value, 8)

    def num_edit(self, form, label, getter, setter, key=None):
        """A number box.  A length (label with '(mm)') is held in mm but shown / typed in the program's unit (File > Units).  With a
        key it also takes a global name or a formula, which stays stored so that changing the global moves the model."""
        length = "(mm)" in label
        e = QLineEdit(self.field_text(key, getter(), length))
        e.setToolTip("A number, or a formula using the assembly's Globals, e.g.  Gap*2 + 5")

        def done():
            try:
                v, expr = self.parse_field(e.text(), length)
            except ValueError:
                e.setText(self.field_text(key, getter(), length))
                return
            if key and expr:
                if expr != self.asm.exprs.get(key):
                    self.snapshot()
                    self.asm.set_expr(key, expr)
                    self.solve_all()
                    self.update_all()
                return
            had = bool(key and key in self.asm.exprs)
            if abs(v - getter()) > 1e-7 or had:
                self.snapshot()
                if had:
                    self.asm.set_expr(key, None)
                setter(v)
        e.editingFinished.connect(done)
        form.addRow(unitctl.label(label), e)

    def left_changed(self, i):
        """You opened the Properties tab: it shows the selected component (it is not opened for you when you click one)."""
        if i == 1 and self.mode is None and getattr(self, "pat", None) is None and getattr(self, "rg", None) is None:
            try:
                self.show_comp_props()
            except Exception:
                pass

    def show_comp_props(self):
        self.clear_props()
        c = self.asm.comp(self.sel_comp) if self.sel_comp else None
        box = QWidget()
        form = QFormLayout(box)
        form.setContentsMargins(0, 0, 0, 0)
        self.props_lay.addWidget(box)
        if c is None:
            form.addRow(QLabel("Nothing selected."))
            return
        form.addRow(QLabel(f"<b>{c['name']}</b>"))
        if c.get("derived"):
            form.addRow(QLabel("A copy made by a pattern or mirror (edit the pattern to change it)."))
            return
        form.addRow("File", QLabel(os.path.basename(c["path"])))
        fx = QCheckBox()
        fx.setChecked(bool(c.get("fixed")))
        fx.toggled.connect(lambda _v: self.toggle_fixed(c["id"]))
        form.addRow("Fixed", fx)
        form.addRow(QLabel(f"Degrees of freedom left: {self.asm.dof.get(c['id'], 6) if not c.get('fixed') else 0}"))
        if not c.get("fixed"):
            for i, ax in enumerate("XYZ"):
                self.num_edit(form, f"Position {ax} (mm)", lambda i=i: c["pos"][i], lambda v, i=i: self.set_pose(c, "pos", i, v), key=f"pos:{c['id']}:{i}")
            for i, ax in enumerate("XYZ"):
                self.num_edit(form, f"Rotation vector {ax} (deg)", lambda i=i: np.degrees(c["rv"][i]), lambda v, i=i: self.set_pose(c, "rv", i, np.radians(v)), key=f"rv:{c['id']}:{i}")

    def set_pose(self, c, key, i, v):
        c[key][i] = float(v)
        self.solve_all()
        self.update_all()

    # ------------------------------------------------------------------ view picking
    def view_vectors(self):
        cam = self.plotter.camera
        pos, foc, up = np.array(cam.position), np.array(cam.focal_point), np.array(cam.up)
        d = am.unit(foc - pos)
        right = am.unit(np.cross(d, up))
        up2 = np.cross(right, d)
        return d, right, up2

    def comp_at(self, actor):
        for cid, e in self.entries.items():
            if viewpick.same_actor(e["actor"], actor):
                return cid
        return None

    # ---- picking from the picture of the view (pixelpick.py, VW-11)
    def pixel_view(self):
        """The picture of the view as it stands (outlines.py), ready to answer picks, or None when there is none that fits: the view has just moved or the
        scene has been redrawn (the picture is made when it has been still for a moment), or a see-through part is shown (it is not in the picture).  Every
        pick then falls back on rays and screen distances, as it was before the picture."""
        ol = self.outlines
        if ol is None or not self.outline_cids or len(self.outline_cids) != len(self.entries) or len(ol.items) != len(self.outline_cids):
            return None
        return ol.pick_view()

    def face_owner(self, g):
        """(index in outline_cids, face number inside that part) of face number g of the picture."""
        i = int(np.searchsorted(self.outline_bases, g, side="right")) - 1
        return i, int(g - self.outline_bases[i])

    def first_cell(self, cid, face):
        """A cell of the component's mesh that belongs to its face number `face`."""
        m = self.entries[cid]["mesh"]
        c = self.first_cells.get(id(m))
        if c is None or c[0] is not m:
            ids = np.asarray(m.cell_data["face"], dtype=np.int64)
            first = np.full(int(ids.max()) + 2 if len(ids) else 1, -1, np.int64)
            u, i = np.unique(ids, return_index=True)
            first[u] = i
            c = (m, first)
            if len(self.first_cells) > 200:
                self.first_cells.clear()
            self.first_cells[id(m)] = c
        return int(c[1][face]) if 0 <= face < len(c[1]) else -1

    def surface_hit(self, x, y, wide=True):
        """(point in space, component id, cell number) of the part surface under the pixel, or None: the face the eye sees there when the picture of the
        view is current (wide: failing that, the nearest within a few pixels), else a ray."""
        pvw = self.pixel_view()
        if pvw is not None:
            hit = pvw.face_near(x, y, pixelpick.FACE_REACH_PX * self.plotter.devicePixelRatioF() if wide else 0.0)
            if hit is None:
                return None
            i, local = self.face_owner(hit[0])
            cid = self.outline_cids[i]
            pos, cell = pvw.point_at(hit[2], hit[3]), self.first_cell(cid, local)
            if pos is None or cell < 0:
                return None
            return np.array(pos), cid, cell
        self.lam_exact()                                  # a ray pick reads cell numbers of the fine meshes: Large Assembly Mode shows them for it
        r = viewpick.pick_surface(self.plotter, x, y, wide=wide)
        if r is None:
            return None
        pos, actor, cid_cell = r
        cid = self.comp_at(actor)
        if cid is None:
            return None
        return np.array(pos), cid, int(cid_cell)

    def pick_item_picture(self, pvw, x, y):
        """pick_item from the picture: the corner, else the edge, else the face nearest the cursor on the screen among what can be SEEN there, of every
        part that is drawn within reach of the cursor (a part behind the one under the cursor can give an edge that sticks out beside it)."""
        flt = self.pick_filter
        dpr = self.plotter.devicePixelRatioF()
        px = view3d.pick_px(self.selector.kind if self.selector is not None else "general") * dpr
        face = pvw.face_near(x, y, pixelpick.FACE_REACH_PX * dpr)
        near = pvw.faces_within(x, y, px + 1.0)
        if face is not None:
            near.add(face[0])
        owners = sorted({self.face_owner(g)[0] for g in near})
        best_v, best_e = None, None
        for i in owners:
            cid = self.outline_cids[i]
            e, c = self.entries.get(cid), self.asm.comp(cid)
            solid = self.solid_of(c) if c is not None else None
            if e is None or solid is None:
                continue
            M = self.asm.T4(c)
            if flt["vertex"]:
                d = self.nav_data(cid)
                if d is not None and len(d["verts"]):
                    got = pvw.nearest_point(self.nav_world(cid, d["verts"]), x, y, px)
                    if got is not None and (best_v is None or got[1] < best_v[0]):
                        best_v = (got[1], cid, got[0], solid, d["verts"][got[0]])
            if flt["edge"]:
                es = e.get("eset")
                if es is None:
                    es = e["eset"] = pixelpick.EdgeSet(e["polys"])
                got = pvw.nearest_edge(es, x, y, px, pts=(es.pts @ M[:3, :3].T) + M[:3, 3]) if len(es.pts) else None
                if got is not None and (best_e is None or got[1] < best_e[0]):
                    best_e = (got[1], cid, got[0], solid)
        if best_v is not None:
            _d, cid, i, solid, P = best_v
            return {"cid": cid, "kind": "vertex", "idx": i, "pt": list(P), "ref": {"c": cid, "k": "vertex", "r": am.vertex_ref(solid.vertices()[i], solid)}, "label": "Point"}
        if best_e is not None:
            _d, cid, k, solid = best_e
            return {"cid": cid, "kind": "edge", "idx": k, "pt": None, "ref": {"c": cid, "k": "edge", "r": am.edge_ref(solid.edges()[k], solid)}, "label": "Edge"}
        if face is None or not flt["face"]:
            return None
        i, fi = self.face_owner(face[0])
        cid = self.outline_cids[i]
        solid = self.solid_of(self.asm.comp(cid))
        if solid is None:
            return None
        f = solid.faces()[fi]
        return {"cid": cid, "kind": "face", "idx": fi, "pt": None, "ref": {"c": cid, "k": "face", "r": am.face_ref(f, solid)},
                "label": {"PLANE": "Face", "CYLINDER": "Cylindrical face", "SPHERE": "Spherical face"}.get(f.geom_type.name, "Face")}

    def pick_item(self, x, y):
        """What is under the cursor: {"cid", "kind": vertex | edge | face, "idx", "ref", "pt", "label"} or None."""
        pvw = self.pixel_view()
        if pvw is not None:
            return self.pick_item_picture(pvw, x, y)
        h = self.surface_hit(x, y)
        if h is None:
            return None
        hit, cid, cell = h
        e = self.entries[cid]
        c = self.asm.comp(cid)
        solid = self.solid_of(c)
        if solid is None:
            return None
        M = self.asm.T4(c)
        wpp = viewpick.world_per_pixel(self.plotter)
        flt = self.pick_filter
        px = view3d.pick_px(self.selector.kind if self.selector is not None else "general")     # General: the usual reach; Point / Edge: their own, wider one
        near = max(1e-6, 30.0 * px * wpp)           # only a loose test in space (an edge behind the surface is not meant); the real one is in pixels
        cur = np.array([float(x), float(y)])
        # a vertex close to the cursor (measured on the screen, in pixels)
        verts = solid.vertices() if flt["vertex"] else []
        if verts:
            P = np.array([[v.center().X, v.center().Y, v.center().Z] for v in verts])
            W = (P @ M[:3, :3].T) + M[:3, 3]
            S = viewpick.project_display(self.plotter, W)
            dpx = np.linalg.norm(S - cur, axis=1)
            dpx[np.isnan(dpx)] = 1e18
            dpx[np.linalg.norm(W - hit, axis=1) > near] = 1e18
            i = int(np.argmin(dpx))
            if dpx[i] <= px:
                return {"cid": cid, "kind": "vertex", "idx": i, "pt": list(P[i]), "ref": {"c": cid, "k": "vertex", "r": am.vertex_ref(verts[i], solid)},
                        "label": "Point"}
        # an edge close to the cursor
        best, bd = None, 1e18
        for i, pts in enumerate(e["polys"] if flt["edge"] else []):
            if len(pts) < 2:
                continue
            Wp = (pts @ M[:3, :3].T) + M[:3, 3]
            a3, b3 = Wp[:-1], Wp[1:]
            ab3 = b3 - a3
            t3 = np.clip(np.einsum("ij,ij->i", hit - a3, ab3) / np.maximum(np.einsum("ij,ij->i", ab3, ab3), 1e-12), 0, 1)
            if float(np.linalg.norm(a3 + ab3 * t3[:, None] - hit, axis=1).min()) > near:     # nowhere near the point on the surface that was hit
                continue
            Sp = viewpick.project_display(self.plotter, Wp)
            if np.isnan(Sp).any():
                continue
            a_, b_ = Sp[:-1], Sp[1:]
            dd = float(viewpick.seg_distance_px(cur, a_, b_).min())
            if dd < bd:
                best, bd = i, dd
        if best is not None and bd <= px:
            return {"cid": cid, "kind": "edge", "idx": best, "pt": None, "ref": {"c": cid, "k": "edge", "r": am.edge_ref(solid.edges()[best], solid)},
                    "label": "Edge"}
        if not flt["face"]:
            return None
        fi = int(e["mesh"].cell_data["face"][cell])
        face = solid.faces()[fi]
        return {"cid": cid, "kind": "face", "idx": fi, "pt": None, "ref": {"c": cid, "k": "face", "r": am.face_ref(face, solid)},
                "label": {"PLANE": "Face", "CYLINDER": "Cylindrical face", "SPHERE": "Spherical face"}.get(face.geom_type.name, "Face")}

    # ------------------------------------------------------------------ hover highlight and settings
    @property
    def HOVER_COL(self):
        return view3d.hover_rgb()                       # File > Settings > 3D View

    def settings_changed(self, keys):
        """File > Settings was changed: redraw what depends on it."""
        keys = set(keys)
        if keys & {"edge_gap", "surf_gap"}:
            self.mesh_cache.clear()
            self.lod_cache.clear()
        if keys & {"edge_gap", "surf_gap", "line_px", "shading"}:
            try:
                self.rebuild_scene()
            except Exception:
                pass
        if keys & {"part_color", "select_color", "hover_color"}:
            try:
                self.rebuild_scene()
            except Exception:
                pass
        if keys & {k for k in settings.SPEC if k.startswith("lam_")}:        # Large Assembly Mode: when it turns on by itself, and what it does
            try:
                before = self.lam_on
                self.lam_follow()
                if before or self.lam_on:                                      # on, or just off again: drawn again (a change of what the mode does, or of whether it is on)
                    self.rebuild_scene()
            except Exception:
                traceback.print_exc()
        if "shadow" in keys and self.shadow is not None:
            with self.lam_view():
                self.shadow.set_enabled(bool(settings.get("shadow")))
        if "hover" in keys and (not settings.get("hover") or self.lam_flag("lam_hover")):
            self.clear_hover()

    def clear_hover(self, render=True):
        a, self.hover_actor, self.hover_key = self.hover_actor, None, None
        if a is not None and self.plotter is not None:
            try:
                self.plotter.remove_actor(a)
                if render:
                    self.plotter.render()
            except Exception:
                pass

    def hover_item(self, x, y):
        """What the cursor is over, for the outline: in a tool what a click would pick; in the normal mode what the selector asks for (General: the corner,
        edge or face under the cursor, though a click takes the whole component; File > Settings can switch that one off)."""
        kind = self.selector.kind if self.selector is not None else "general"
        if self.mode in self.TOOL_MODES:
            return self.pick_item(x, y)
        if self.mode is not None:
            return None
        if kind == "general":                                     # a click still takes the whole component; the outline shows the corner, edge or face under the cursor
            return self.pick_item(x, y) if settings.get("hover_general") else None
        if kind == "body":
            h = self.surface_hit(x, y)
            return None if h is None else {"cid": h[1], "kind": "body", "idx": 0}
        return self.pick_item(x, y)

    def item_actor(self, it, colour):
        """The actor that outlines a picked item ({"cid", "kind", "idx", "pt"}: a face by its edges, an edge, a corner, a body tinted) in `colour`, sitting where
        its component sits, and the (actor, matrix) pair that keeps lines and points pulled toward the viewer (None for the others).  (None, None) when there
        is nothing to draw."""
        pl, e = self.plotter, self.entries.get(it["cid"])
        a, pull = None, None
        if e is None:
            return None, None
        if it["kind"] == "face":
            cs = np.where(np.array(e["mesh"].cell_data["face"]) == it["idx"])[0]
            if len(cs):
                lines = view3d.face_outline(view3d._lift(e["mesh"].extract_cells(cs), 4e-4))
                if lines is not None:
                    a = pl.add_mesh(lines, color=colour, line_width=view3d.HoverLayer.LINE_PX, lighting=False, pickable=False, reset_camera=False)
                    view3d.HoverLayer._bias(a)
        elif it["kind"] == "body":
            a = pl.add_mesh(e["mesh"], color=colour, opacity=0.35, lighting=False, pickable=False, reset_camera=False)
            view3d.HoverLayer._bias(a)
        elif it["kind"] == "edge" and it["idx"] < len(e["polys"]):
            a = pl.add_mesh(pm_app.MainWindow.merged_lines([e["polys"][it["idx"]]]), color=colour, line_width=4, pickable=False, reset_camera=False)
        elif it["kind"] == "vertex":
            a = pl.add_mesh(pv.PolyData(np.array([it["pt"]])), color=colour, point_size=10, render_points_as_spheres=True,
                            pickable=False, reset_camera=False)
        if a is not None:
            try:
                a.user_matrix = e["actor"].user_matrix           # it sits where its component sits
                if it["kind"] in ("edge", "vertex"):             # lines and points get the same depth bias as the outlines
                    pull = (a, np.array(e["actor"].user_matrix))
                    a.user_matrix = getattr(self, "_pull_S", np.eye(4)) @ pull[1]
            except Exception:
                pass
        return a, pull

    def on_hover(self, x, y):
        """The cursor moved over the view while picking: outline the face / edge / point (or tint the body) a click would take."""
        if not settings.get("hover") or self.lam_flag("lam_hover") or self.plotter is None:        # (Large Assembly Mode can leave the outline under the cursor out)
            if self.hover_actor is not None:
                self.clear_hover()
            return
        it = self.hover_item(x, y)
        key = None if it is None else (it["cid"], it["kind"], it["idx"])
        if key == self.hover_key:
            return
        self.clear_hover(render=False)
        self.hover_key = key
        if it is None:
            self.plotter.render()
            return
        pl = self.plotter
        a, pull = self.item_actor(it, self.HOVER_COL)
        if a is not None:
            self.hover_pull = pull
            self.hover_actor = a
        pl.render()

    # ------------------------------------------------------------------ the point the view turns about (nav.py asks for it when the middle button goes down)
    def nav_surface(self, x, y):
        """The world point of the surface under the pixel (the zoom goes toward it), or None."""
        h = self.surface_hit(x, y, wide=False)
        return None if h is None else tuple(h[0])

    def nav_data(self, cid):
        """What the nearest-feature search needs of a component, made once per drawing of the scene: its corners and its edge segments (local coordinates)."""
        e = self.entries.get(cid)
        if e is None:
            return None
        d = e.get("nav")
        if d is None:
            c = self.asm.comp(cid)
            solid = self.solid_of(c) if c is not None else None
            verts = np.array([[v.center().X, v.center().Y, v.center().Z] for v in solid.vertices()], float) if solid is not None else np.zeros((0, 3))
            pts, i0, i1, pid, n = [], [], [], [], 0
            for k, p in enumerate(e["polys"]):
                p = np.asarray(p, float).reshape(-1, 3)
                if len(p) >= 2:
                    ix = np.arange(n, n + len(p) - 1)
                    i0.append(ix)
                    i1.append(ix + 1)
                    pid.append(np.full(len(ix), k))
                pts.append(p)
                n += len(p)
            d = {"verts": verts.reshape(-1, 3), "pts": np.vstack(pts) if pts else np.zeros((0, 3)),
                 "i0": np.concatenate(i0) if i0 else np.zeros(0, int), "i1": np.concatenate(i1) if i1 else np.zeros(0, int),
                 "pid": np.concatenate(pid) if pid else np.zeros(0, int)}
            e["nav"] = d
        return d

    def nav_world(self, cid, P):
        M = self.asm.T4(self.asm.comp(cid))
        return (np.asarray(P, float).reshape(-1, 3) @ M[:3, :3].T) + M[:3, 3]

    def nav_vertex(self, x, y, tries=40):
        """(distance in pixels, component, index of the corner) of the corner nearest the pixel on the screen (depth does not count) that is not hidden."""
        cur = np.array([float(x), float(y)])
        cand = []
        for cid in self.entries:
            d = self.nav_data(cid)
            if d is None or not len(d["verts"]):
                continue
            W = self.nav_world(cid, d["verts"])
            S = viewpick.project_display(self.plotter, W)
            dd = np.linalg.norm(S - cur, axis=1)
            dd[np.isnan(dd)] = 1e18
            for i in np.argsort(dd)[:tries]:
                if dd[i] < 1e17:
                    cand.append((float(dd[i]), cid, int(i), W[i], S[i]))
        cand.sort(key=lambda c: c[0])
        cam, hpx = self.plotter.camera, self.plotter.renderer.GetSize()[1]
        for dist, cid, i, w3, s in cand[:tries]:
            h = self.surface_hit(s[0], s[1], wide=False)
            if not navpivot.hidden_behind(cam, None if h is None else h[0], w3, hpx):
                return dist, cid, i
        return None

    def nav_edge(self, x, y, tries=40):
        """(distance in pixels, component, edge number, nearest point of it in the world) of the edge nearest the pixel on the screen that is not hidden."""
        cur = np.array([float(x), float(y)])
        cand = []
        for cid in self.entries:
            d = self.nav_data(cid)
            if d is None or not len(d["i0"]):
                continue
            W = self.nav_world(cid, d["pts"])
            S = viewpick.project_display(self.plotter, W)
            dist, t = navpivot.seg_nearest_px(cur, S[d["i0"]], S[d["i1"]])
            dist[np.isnan(dist)] = 1e18
            seen = set()
            for j in np.argsort(dist):
                if dist[j] >= 1e17 or len(seen) >= tries:
                    break
                k = int(d["pid"][j])
                if k in seen:
                    continue
                seen.add(k)
                q = W[d["i0"][j]] + (W[d["i1"][j]] - W[d["i0"][j]]) * float(t[j])
                cand.append((float(dist[j]), cid, k, q))
        cand.sort(key=lambda c: c[0])
        cam, hpx = self.plotter.camera, self.plotter.renderer.GetSize()[1]
        for dist, cid, k, q in cand[:tries]:
            s = viewpick.project_display(self.plotter, q)[0]
            h = self.surface_hit(s[0], s[1], wide=False)
            if not navpivot.hidden_behind(cam, None if h is None else h[0], q, hpx):
                return dist, cid, k, q
        return None

    def nav_face_at(self, x, y):
        """(component, face number) of the face drawn at the pixel, or None."""
        h = self.surface_hit(x, y, wide=False)
        if h is None:
            return None
        _, cid, cell = h
        return cid, int(self.entries[cid]["mesh"].cell_data["face"][cell])

    def nav_face(self, x, y, rmax, near_edge=None):
        """(distance in pixels, component, face number) of the face drawn nearest the pixel: rings of picks around the cursor out to rmax; failing that the
        face beside the nearest edge."""
        pvw = self.pixel_view()
        if pvw is not None:
            got = pvw.face_nearest(x, y, rmax)
            if got is not None:
                i, local = self.face_owner(got[1])
                return got[0], self.outline_cids[i], local
        size = tuple(self.ed.size_fn())
        found = navpivot.ring_probe(x, y, rmax, self.nav_face_at, size=size) if pvw is None else None
        if found is not None:
            return found[0], found[1][0], found[1][1]
        if near_edge is not None:
            d, _, _, q = near_edge
            s = viewpick.project_display(self.plotter, q)[0]
            for ox, oy in ((0, 0), (3, 0), (-3, 0), (0, 3), (0, -3)):
                r = self.nav_face_at(s[0] + ox, s[1] + oy)
                if r is not None:
                    return d, r[0], r[1]
        return None

    def nav_in_view(self):
        """Is any part of the model inside the view (the boxes of the components, projected)?"""
        size = tuple(self.ed.size_fn())
        pts = []
        for cid, e in self.entries.items():
            try:
                pts.append(self.nav_world(cid, navpivot.box_corners(e["mesh"].bounds)))
            except Exception:
                continue
        if not pts:
            return False
        return navpivot.screen_box_overlaps(viewpick.project_display(self.plotter, np.vstack(pts)), size)

    def nav_item(self, x, y, kind):
        """Nothing is within reach of the cursor: the feature of this kind (General: any kind) nearest on the screen, as pick_item gives it, or None when
        nothing of that kind can be seen."""
        if not self.nav_in_view():
            return None
        size = tuple(self.ed.size_fn())
        diag = math.hypot(size[0], size[1])
        cands = []
        ne = None
        if kind in ("general", "point"):
            v = self.nav_vertex(x, y)
            if v is not None:
                cands.append((v[0], "point", {"cid": v[1], "kind": "vertex", "idx": v[2], "pt": list(self.nav_data(v[1])["verts"][v[2]])}))
        if kind in ("general", "edge", "face", "body"):
            ne = self.nav_edge(x, y)
            if ne is not None and kind in ("general", "edge"):
                cands.append((ne[0], "edge", {"cid": ne[1], "kind": "edge", "idx": ne[2]}))
        if kind in ("general", "face", "body"):
            rmax = diag if not cands else min(diag, min(c[0] for c in cands) + navpivot.TIE_PX)
            f = self.nav_face(x, y, rmax, ne)
            if f is not None:
                cands.append((f[0], "body" if kind == "body" else "face",
                              {"cid": f[1], "kind": "body", "idx": 0} if kind == "body" else {"cid": f[1], "kind": "face", "idx": f[2]}))
        c = navpivot.choose(cands)
        return None if c is None else c[2]

    def nav_centre(self, it):
        """The middle of a picked item, in the world: a corner itself, the middle of the box around an edge, the centroid of a face, the middle of a body."""
        cid, e, k = it["cid"], self.entries[it["cid"]], it["kind"]
        if k == "vertex":
            loc = np.asarray(it["pt"], float)
        elif k == "edge":
            loc = navpivot.bbox_centre(e["polys"][it["idx"]])
        elif k == "face":
            loc = navpivot.mesh_cells_centroid(e["mesh"], np.where(np.array(e["mesh"].cell_data["face"]) == it["idx"])[0])
        else:
            loc = navpivot.bbox_centre(navpivot.box_corners(e["mesh"].bounds))
        return self.nav_world(cid, loc)[0]

    def nav_feature(self, x, y):
        """The feature the view turns about when the middle button goes down at (x, y): what the selector would take under the cursor, else the one nearest
        on the screen (depth does not count).  None (the view turns about its own centre) when nothing is in view."""
        if self.plotter is None or not self.entries or self.ed is None:
            return None
        kind = self.selector.kind if self.selector is not None else "general"
        if kind == "body" and self.mode not in self.TOOL_MODES:
            h = self.surface_hit(x, y)
            it = None if h is None else {"cid": h[1], "kind": "body", "idx": 0}
        else:
            it = self.pick_item(x, y)
            if kind == "body":
                kind = "general"                               # a tool cannot use Body: it takes whatever is nearest
        it = it or self.nav_item(x, y, kind)
        if it is None or it["cid"] not in self.entries:
            return None
        return navpivot.Feature(it["kind"], self.nav_centre(it), tag=it)

    def nav_show(self, feat):
        """Draw the feature the view is turning about in the pivot colour (the hover outline gives way to it)."""
        self.clear_hover(render=False)
        self.nav_hide(render=False)
        a, pull = self.item_actor(feat.tag, view3d.pivot_rgb())
        self.pivot_actor, self.pivot_pull = a, pull

    def nav_hide(self, render=False):
        a, self.pivot_actor, self.pivot_pull = self.pivot_actor, None, None
        if a is not None and self.plotter is not None:
            try:
                self.plotter.remove_actor(a)
            except Exception:
                pass
        self.clear_hover(render=False)

    def on_click(self, x, y):
        if self.mode in ("move", "rotate"):
            return
        try:
            if self.mode == "measure":
                it = self.pick_item(x, y) or asm_refs.world_pick(self, x, y)
                if it is not None:
                    self.measure_pick(it)
                return
            if self.mode == "mate":
                it = self.pick_item(x, y) or asm_refs.world_pick(self, x, y)
                if it is not None:
                    self.add_mate_ref(it["ref"], it)
                return
            if self.mode == "refgeo":
                it = self.pick_item(x, y) or asm_refs.world_pick(self, x, y)
                if it is not None:
                    asm_refs.rg_toggle(self, it)
                return
            if self.mode in ("pattern",):
                h = self.surface_hit(x, y)
                if h is not None:
                    self.pat_toggle_comp(h[1])
                return
            if self.mode == "mirror_plane":
                it = self.pick_item(x, y)
                if it is None or it["kind"] != "face":
                    it = asm_refs.world_pick(self, x, y)
                    it = it if it is not None and it["kind"] == "plane" else None
                if it is not None:
                    self.pat_set_plane(it)
                return
            if self.mode == "axis_pick":
                it = self.pick_item(x, y) or asm_refs.world_pick(self, x, y)
                if it is not None:
                    self.pat_set_entity(it)
                return
            kind = self.selector.kind if self.selector is not None else "general"
            self.pick_sel = []
            if kind in ("point", "edge", "face"):                       # the selector asks for geometry: that is what is picked, not the component
                it = self.pick_item(x, y)
                self.sel_comp = None
                if it is not None:
                    self.pick_sel = [it]
                    c = self.asm.comp(it["cid"])
                    self.say(f"{it['label']} of {c['name'] if c else '?'}")
                self.set_selected_color()
                self.refresh_tree()
                self.draw_highlights()
                return
            h = self.surface_hit(x, y)
            self.sel_comp = h[1] if h is not None else None
            self.set_selected_color()
            self.refresh_tree()
            self.draw_highlights()
            self.show_comp_props()                      # a click only selects: Properties is opened by hand
        except Exception:
            self.say("Click failed: " + traceback.format_exc(limit=2))

    def context_menu(self, x, y, gpos):
        menu = QMenu(self)
        h = self.surface_hit(x, y)
        if h is not None:
            self.sel_comp = h[1]
            self.set_selected_color()
            self.refresh_tree()
            self.component_menu(menu, h[1])
        if menu.actions():
            menu.exec(gpos)

    # ------------------------------------------------------------------ move / rotate
    def set_mode(self, mode, quiet=False):
        if self.mode == "measure" and mode != "measure":
            self.measure_end()
        if mode in ("move", "rotate") and not self.asm.components:
            self.say("Insert a component first.")
            return
        if self.mode == "mate" and mode != "mate" and self.mate_pre is not None:
            self.mate_cancel(quiet=True)
        if self.mode == "refgeo" and mode != "refgeo" and self.rg is not None:
            asm_refs.cancel(self, quiet=True)
        if self.mode in ("pattern", "mirror_plane", "axis_pick") and mode not in ("pattern", "mirror_plane", "axis_pick") and self.pat is not None:
            self.pattern_cancel(quiet=True)
        self.mode = mode
        if mode in self.TOOL_MODES:                         # a tool picks geometry: Body means nothing to it, so the selector goes back to General
            self.pick_sel = []
            if self.selector is not None and self.selector.kind == "body":
                self.selector.set_kind("general", quiet=True)
        if not quiet:
            self.say({"move": "Move Component: drag a component (Esc to stop).", "rotate": "Rotate Component: drag a component (Esc to stop).",
                      None: "Select a component by clicking it."}.get(mode, ""))

    AXIS_NAMES = ("X", "Y", "Z")
    AXIS_COLORS = ((0.90, 0.20, 0.20), (0.20, 0.70, 0.25), (0.20, 0.40, 0.95))

    def drag_begin(self, x, y, kind=None):
        """Start dragging the component under pixel (x, y): kind is "move" or "rotate" (default: what the tool mode says).  None when there is nothing
        to drag.  The press selects the component."""
        h = self.surface_hit(x, y)
        if h is None:
            return None
        hit, cid, _cell = h
        c = self.asm.comp(cid)
        if c.get("fixed") or c.get("derived"):
            self.say(f"{c['name']} is " + ("a pattern copy." if c.get("derived") else "fixed - right-click it and choose Float to move it."))
            return None
        self.snapshot()
        self.asm.drag_reset()
        for k in self.asm.cluster(cid):                      # the sizes the drag solver needs, computed once now (not on the first step)
            kc = self.asm.comp(k)
            if kc is not None:
                self.asm._comp_scale(kc)
        self.sel_comp = cid
        self.set_selected_color()
        if self.mode in (None, "move", "rotate"):
            self.show_comp_props()
        R, t = self.asm.pose(c)
        d, right, up = self.view_vectors()
        lc = self.entries[cid]["lc"]
        st = {"cid": cid, "kind": kind or ("rotate" if self.mode == "rotate" else "move"), "x": x, "y": y, "hit": hit, "R": R, "t": t,
                "lhit": R.T @ (hit - t), "cur": (R, t), "lock": None, "p0": np.array(hit, float), "s0": 0.0, "d": d, "right": right, "up": up,
                "cluster": self.asm.cluster(cid), "lc": lc}
        st["branch"] = None
        if settings.get("drag_solver") == "branch":          # Settings > Assembly: the experimental solver follows the mouse (asm_branch.py); read once per drag
            try:
                import asm_branch
                st["branch"] = asm_branch.BranchDrag(self.asm, cid, st["cluster"], st["lhit"])
            except Exception:                                # noqa: BLE001  (whatever the reason, the current solver does the drag)
                st["branch"] = None
        self.show_axis_lock(st)
        return st

    @staticmethod
    def along_axis(origin, a, ray_o, ray_d):
        """How far along the line origin + s*a the mouse ray comes closest (a, ray_d unit vectors)."""
        w0 = origin - ray_o
        b, dd, e = float(a @ ray_d), float(a @ w0), float(ray_d @ w0)
        den = 1.0 - b * b
        if den < 1e-6:
            return 0.0
        return (b * e - dd) / den

    def drag_move(self, st, x, y, axis=None):
        """One step of a drag.  axis: None (free) or 0 / 1 / 2 (X / Y / Z held): a move slides along that axis, a rotation turns about it."""
        if axis != st["lock"]:                              # the lock was engaged or released: carry on from where the component is now
            R1, t1 = st["cur"]
            st["R"], st["t"] = R1, t1
            st["hit"] = R1 @ st["lhit"] + t1
            st["x"], st["y"] = x, y
            st["lock"] = axis
            if st["kind"] == "move":                          # where the mouse is now counts as the start: nothing jumps
                p_r, dirn = self.ed.ray(x, y)
                dirn = am.unit(dirn)
                if axis is None:
                    den = float(dirn @ st["d"])
                    st["p0"] = p_r + dirn * (float((st["hit"] - p_r) @ st["d"]) / den) if abs(den) > 1e-9 else st["hit"]
                else:
                    st["s0"] = self.along_axis(st["hit"], np.eye(3)[axis], p_r, dirn)
            self.show_axis_lock(st)
        c = self.asm.comp(st["cid"])
        a = None if axis is None else np.eye(3)[axis]
        if st["kind"] == "move":
            p_r, dirn = self.ed.ray(x, y)
            dirn = am.unit(dirn)
            if a is None:
                den = float(dirn @ st["d"])
                if abs(den) < 1e-9:
                    return
                p1 = p_r + dirn * (float((st["hit"] - p_r) @ st["d"]) / den)
                delta = p1 - st["p0"]
            else:
                delta = a * (self.along_axis(st["hit"], a, p_r, dirn) - st["s0"])
            R, t = st["R"], st["t"] + delta
        else:
            c0 = st["R"] @ st["lc"] + st["t"]
            if a is None:
                dx, dy = x - st["x"], y - st["y"]
                Rd = am.axis_rotation(st["up"], dx * 0.01) @ am.axis_rotation(st["right"], -dy * 0.01)
            else:
                sc = self.ed.to_screen(c0)[0]
                v0 = np.array([st["x"] - sc[0], st["y"] - sc[1]])
                v1 = np.array([x - sc[0], y - sc[1]])
                sgn = 1.0 if float(-(a @ st["d"])) > 0 else -1.0       # an axis pointing at the viewer turns anticlockwise on screen
                if np.linalg.norm(v0) > 5.0 and np.linalg.norm(v1) > 1e-6:
                    ang = math.atan2(v0[0] * v1[1] - v0[1] * v1[0], float(v0 @ v1))
                else:
                    ang = (x - st["x"]) * 0.01
                Rd = am.axis_rotation(a, ang * sgn)
            R = Rd @ st["R"]
            t = c0 - R @ st["lc"]
        st["cur"] = (R, t)
        if st.get("branch") is not None:
            st["branch"].step(R, t)                          # hub first, then the parts outward; hands the move to the current solver when it cannot follow
        else:
            self.asm.solve(drag={st["cid"]: (R, t)}, limit=st["cluster"], grab={st["cid"]: st["lhit"]})
        self.refresh_derived()
        self.update_poses()

    def show_axis_lock(self, st):
        """A coloured line through the component along the held axis, and the status text; both go when the key is let go."""
        pl = self.plotter
        try:
            pl.remove_actor("axis_lock", render=False)
        except Exception:
            pass
        ax = st["lock"]
        what = "Move" if st["kind"] == "move" else "Rotate"
        if ax is None:
            self.say(f"{what} freely  (hold X, Y or Z to lock to an axis)")
            pl.render()
            return
        import pyvista as pv
        R, t = st["cur"]
        c0 = R @ st["lc"] + t
        a = np.eye(3)[ax]
        L = 0.6 * float(pl.camera.GetDistance())
        pl.add_mesh(pv.Line(tuple(c0 - a * L), tuple(c0 + a * L)), color=self.AXIS_COLORS[ax], line_width=3, name="axis_lock", pickable=False, reset_camera=False)
        self.say(f"{what} {'along' if st['kind'] == 'move' else 'about'} {self.AXIS_NAMES[ax]}")
        pl.render()

    def drag_end(self, st):
        try:
            self.plotter.remove_actor("axis_lock", render=False)
        except Exception:
            pass
        self.asm.solve()
        self.refresh_derived()
        self.refresh_tree()
        self.update_poses()
        self.show_comp_props()
        b = st.get("branch") if isinstance(st, dict) else None
        if b is not None:
            self.last_drag_stats = dict(b.stats, mode=b.mode)
            if b.stats["moves"]:
                self.say(b.summary())

    def drag_cancel(self, st):
        """Esc during a drag: the component goes back where it was (the undo step the drag started is taken back and forgotten)."""
        try:
            self.plotter.remove_actor("axis_lock", render=False)
        except Exception:
            pass
        mode = self.mode
        self.do_undo()
        self.redo.clear()
        self.mode = mode
        self.say("Drag cancelled.")

    def select_at(self, x, y):
        h = self.surface_hit(x, y)
        self.sel_comp = h[1] if h is not None else None
        self.set_selected_color()
        self.refresh_tree()
        self.show_comp_props()

    # ------------------------------------------------------------------ mates
    def mate_start(self):
        if len(self.asm.components) < 1:
            self.say("Insert a component first.")
            return
        self.set_mode(None, quiet=True)
        self.mode = "mate"
        self.mate_sel, self.mate_type, self.mate_opts = [], None, {}
        self.mate_active, self.mate_done, self.mate_error, self.mate_built = None, "", "", None
        self.mate_pre = {c["id"]: (list(c["pos"]), list(c["rv"])) for c in self.asm.components}
        self.draw_highlights()
        self.show_mate_panel()
        self.left.setCurrentIndex(1)
        self.say("Mate: click two items (faces, edges, points - or a component's planes, or the assembly's own planes and origin, in the tree). OK adds the mate and keeps this panel open for the next one; OK with nothing picked closes it."
                 + (" The first component is fixed: unfix it (right-click it) to see it move." if len(self.asm.components) == 1 and self.asm.components[0].get("fixed") else ""))

    def sel_item_from_ref(self, ref):
        """The pick-list entry (with what the highlight needs) for a stored mate reference."""
        cid, k = ref["c"], ref["k"]
        if k in ("plane", "axis") and "id" in (ref.get("r") or {}):
            if cid == "@":
                f = next((x for x in self.asm.refs if x["id"] == ref["r"]["id"]), None)
                nm = f["name"] if f else "?"
            else:
                c0 = self.asm.comp(cid)
                pd = self.part_doc(c0) if c0 else None
                nm = next((g["name"] for g in (pd.features if pd else []) if g["id"] == ref["r"]["id"]), "?")
            return {"cid": cid, "kind": k, "idx": -1, "label": nm, "ref": ref}
        if k == "plane":
            return {"cid": cid, "kind": "plane", "idx": -1, "label": f"{ref['r']['n']} Plane", "ref": ref}
        if k == "origin":
            return {"cid": cid, "kind": "origin", "idx": -1, "label": "Origin", "ref": ref}
        c = self.asm.comp(cid)
        solid = self.solid_of(c) if c else None
        idx, label, pt = -1, {"face": "Face", "edge": "Edge", "vertex": "Point"}[k], None
        if solid is not None:
            r = ref["r"]
            if k == "face":
                label = {"PLANE": "Face", "CYLINDER": "Cylindrical face", "SPHERE": "Spherical face"}.get(r.get("g"), "Face")
            res, _kind = am.resolve_ref(ref, solid)               # by its name (naming.py); a pick that cannot be found (or could be two things) leaves idx -1: its box stays empty
            if res is not None and res.found:
                el = res.require()
                pool = solid.faces() if k == "face" else solid.edges() if k == "edge" else solid.vertices()
                idx = next((i for i, x in enumerate(pool) if x == el), -1)
                if k == "vertex" and idx >= 0:
                    v = solid.vertices()[idx].center()
                    pt = [v.X, v.Y, v.Z]
        return {"cid": cid, "kind": k, "idx": idx, "pt": pt, "label": label, "ref": ref}

    def mate_edit_start(self, mid):
        m = self.asm.mate(mid)
        if m is None:
            return
        self.set_mode(None, quiet=True)
        self.mode = "mate"
        self.mate_sel = [{**self.sel_item_from_ref(r), "slot": i} for i, r in enumerate(m["refs"])]
        self.mate_sel = [s for s in self.mate_sel if s["idx"] != -1 or s["kind"] in ("plane", "origin")]      # a pick that can no longer be found leaves its box empty
        self.mate_active, self.mate_done = None, ""
        self.mate_type = m["type"]
        self.mate_opts = {"value": m["value"]} if m.get("value") is not None else {}
        if self.asm.exprs.get(f"val:{m['id']}"):
            self.mate_opts["expr"] = self.asm.exprs[f"val:{m['id']}"]
        self.mate_pre = {c["id"]: (list(c["pos"]), list(c["rv"])) for c in self.asm.components}
        idx = self.asm.mates.index(m)
        self.mate_edit = {"orig": copy.deepcopy(m), "idx": idx}
        del self.asm.mates[idx]                       # the other mates keep solving; this one is what the panel previews
        self.draw_highlights()
        self.mate_preview()
        self.show_mate_panel()
        self.left.setCurrentIndex(1)
        self.say("Edit mate: change the picks, type or value, then press OK. Click a picked item again to drop it.")

    def add_mate_ref(self, ref, item):
        """A click on an item while Mate waits for picks: it goes into the active box (the one you clicked), else the first empty one, else it replaces the last.
        Clicking an item that is already picked drops it from its box."""
        for i, s in enumerate(self.mate_sel):
            if s["ref"] == ref:
                del self.mate_sel[i]
                self.mate_active = None
                break
        else:
            k = self.mate_target_slot()
            self.mate_sel = [s for s in self.mate_sel if s.get("slot") != k]
            self.mate_sel.append({**item, "ref": ref, "slot": k})
            self.mate_sel.sort(key=lambda s: s.get("slot", 99))
            self.mate_active = None
        self.mate_done = ""
        if self.mate_edit:
            self.mate_opts = {}
        if len(self.mate_sel) >= 2 and self.mate_type is None:
            self.mate_type = "coincident"
        self.draw_highlights()
        self.mate_preview()
        self.show_mate_panel()

    def mate_needed(self):
        return len(mate_slots.slots_for(self.mate_type))

    def mate_slot_items(self):
        """One entry per box of the current mate type: the picked item, or None while the box is empty."""
        out = [None] * self.mate_needed()
        for s in self.mate_sel:
            k = s.get("slot")
            if isinstance(k, int) and 0 <= k < len(out) and out[k] is None:
                out[k] = s
        return out

    def mate_target_slot(self):
        """The box the next pick goes into."""
        items = self.mate_slot_items()
        k = self.mate_active
        if isinstance(k, int) and 0 <= k < len(items):
            return k
        for i, s in enumerate(items):
            if s is None:
                return i
        return len(items) - 1

    def mate_prompt(self):
        """The one line on top of the Mate panel: what to do next, and where that is in the picks ("3 of 3")."""
        infos, items = mate_slots.slots_for(self.mate_type), self.mate_slot_items()
        k = self.mate_active if isinstance(self.mate_active, int) and 0 <= self.mate_active < len(items) else next((i for i, s in enumerate(items) if s is None), None)
        if k is not None:
            return f"Pick the {infos[k][0].lower()}", f"{k + 1} of {len(infos)}"
        if self.mate_type == "distance":
            return "Set the distance, then press OK", ""
        if self.mate_type == "angle":
            return "Set the angle, then press OK", ""
        return "Press OK to add the mate", ""

    def mate_slot_click(self, k):
        self.mate_active = k
        self.show_mate_panel()

    def mate_slot_clear(self, k):
        self.mate_sel = [s for s in self.mate_sel if s.get("slot") != k]
        self.mate_active = k                                   # the emptied box waits for its next pick
        self.mate_done = ""
        if self.mate_edit:
            self.mate_opts = {}
        self.draw_highlights()
        self.mate_preview()
        self.show_mate_panel()

    def build_mate(self):
        ty = self.mate_type
        items = self.mate_slot_items()
        if ty is None or any(s is None for s in items):
            return None
        m = {"id": "preview", "type": ty, "refs": [s["ref"] for s in items], "suppressed": False}
        if ty in ("distance", "angle") and "value" in self.mate_opts:
            m["value"] = self.mate_opts["value"]
        return m

    def mate_preview(self):
        for cid, (pos, rv) in self.mate_pre.items():
            c = self.asm.comp(cid)
            c["pos"], c["rv"] = list(pos), list(rv)
        self.mate_error = ""
        m = self.build_mate()
        if m is not None:
            try:
                if len({r["c"] for r in m["refs"]}) < 2 and m["type"] != "symmetric":
                    raise am.MateError("pick items on two different components")
                o = self.mate_edit["orig"] if self.mate_edit else None
                if o is not None and o["type"] == m["type"] and o["refs"] == m["refs"]:
                    m = copy.deepcopy(o)                      # same picks and type: keep every option it already had
                    m["id"], m["suppressed"] = "preview", False
                    if "value" in self.mate_opts and m["type"] in ("distance", "angle") and self.mate_opts["value"] is not None:
                        m["value"] = self.mate_opts["value"]
                    if self.mate_opts.get("flip"):
                        self.flip_mate(m)
                else:
                    self.asm.prepare(m)
                    if self.mate_opts.get("flip"):
                        self.flip_mate(m)
                self.mate_opts.setdefault("value", m.get("value"))
                ok = self.asm.solve(extra=[m])
                if not ok:
                    st = self.asm.status.get(m["id"], "")
                    self.mate_error = ("This mate conflicts with the mates already holding the parts, so they stayed where they are and it was left out."
                                       if st == am.Assembly.CONFLICT else
                                       "No position was found where this mate holds, so the parts stayed where they were." if st == am.Assembly.NO_FIT
                                       else "These items cannot be mated with the other mates as they are.")
                self.mate_built = m
            except am.MateError as ex:
                self.mate_error = str(ex)
                self.mate_built = None
        else:
            self.mate_built = None
        self.refresh_derived()
        if any(s["kind"] in ("plane", "axis", "origin") for s in self.mate_sel):
            self.draw_highlights(render=False)
        self.update_poses()

    @staticmethod
    def flip_mate(m):
        if "al" in m:
            m["al"] = "aligned" if m["al"] == "opposed" else "opposed"
        if "sgn" in m:
            m["sgn"] = -m["sgn"]
        if "tk" in m:
            m["tk"] = "int" if m["tk"] == "ext" else "ext"

    @property
    def pick_filter(self):
        """What a click in the mate / reference / measure tools may pick: {"face", "edge", "vertex"} -> bool, from the selector (view3d.filter_of)."""
        return view3d.filter_of(self.selector.kind if self.selector is not None else "general")

    TOOL_MODES = ("mate", "refgeo", "pattern", "mirror_plane", "axis_pick", "measure")

    def selector_changed(self, kind):
        """The selector (beside Show) was changed: the old hover and pick go, and a tool that was waiting for a pick starts again with the new kind."""
        self.clear_hover()
        if self.pick_sel:
            self.pick_sel = []
            self.draw_highlights()
        self.say({"general": "Selecting: whatever is under the cursor.", "point": "Selecting points (corners).", "edge": "Selecting edges.",
                  "face": "Selecting faces.", "body": "Selecting whole components."}[kind])
        if self.mode == "mate":
            self.show_mate_panel()

    def show_mate_panel(self):
        self.clear_props()
        self.props_lay.setSpacing(4)
        lab = QLabel("<b>Mate</b>")
        self.props_lay.addWidget(lab)
        if self.mate_done:
            self.props_lay.addWidget(mate_slots.PromptBar("✔  " + self.mate_done, tone="done"))
        text, step = self.mate_prompt()
        self.props_lay.addWidget(mate_slots.PromptBar(text, step))
        target = self.mate_target_slot()
        for k, ((label, hint), it) in enumerate(zip(mate_slots.slots_for(self.mate_type), self.mate_slot_items())):
            c = self.asm.comp(it["cid"]) if it else None
            name = f"{it['label']}<{c['name'] if c else ('Assembly' if it['cid'] == '@' else '?')}>" if it else ""
            box = mate_slots.SlotBox(k, label, name, hint, active=(k == target and (it is None or self.mate_active == k)))
            box.picked.connect(self.mate_slot_click)
            box.cleared.connect(self.mate_slot_clear)
            self.props_lay.addWidget(box)
        row = QHBoxLayout()
        row.setSpacing(4)
        tips = {"✔  OK": "Add this mate and keep picking. OK with nothing picked closes the panel.",
                "✖  Cancel": "Drop the mate you are building and close the panel (mates already added stay).",
                "Clear picks": "Empty all the boxes"}
        for text, fn in (("✔  OK", self.mate_ok), ("✖  Cancel", lambda: self.mate_cancel()), ("Clear picks", self.mate_clear)):
            b = QPushButton(text)
            b.setToolTip(tips[text])
            b.clicked.connect(fn)
            row.addWidget(b)
        w = QWidget()
        w.setLayout(row)
        self.props_lay.addWidget(w)
        grp = QButtonGroup(self.props)
        grp.setExclusive(True)
        for ty in am.TYPES:
            b = QPushButton("  " + MATE_NAMES[ty])
            b.setIcon(mate_icons.icon(ty))
            b.setIconSize(QSize(22, 22))
            b.setMinimumHeight(32)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.setCheckable(True)
            b.setStyleSheet(MATE_BTN_CSS)
            b.setToolTip(MATE_HELP[ty])
            b.setChecked(self.mate_type == ty)
            b.toggled.connect(lambda on, ty=ty: on and self.set_mate_type(ty))
            grp.addButton(b)
            self.props_lay.addWidget(b)
        if self.mate_type in ("distance", "angle"):
            form = QFormLayout()
            dist = self.mate_type == "distance"
            v0 = self.mate_opts.get("value", "")
            ex0 = self.mate_opts.get("expr")
            e = QLineEdit(unitctl.expr_to_display(ex0, "length" if dist else "number") if ex0 else
                          (unitctl.num(unitctl.to_disp(v0), 8) if dist and v0 != "" else str(v0)))
            e.setToolTip("A number, or a formula using the assembly's Globals, e.g.  Gap*2 + 5")

            def done():
                try:
                    v, expr = self.parse_field(e.text(), dist)
                except ValueError:
                    return
                self.mate_opts["value"] = v
                self.mate_opts["expr"] = expr
                self.mate_preview()
            e.editingFinished.connect(done)
            form.addRow(unitctl.label("Distance (mm)") if dist else "Angle (deg)", e)
            w = QWidget()
            w.setLayout(form)
            self.props_lay.addWidget(w)
        if self.mate_type in ("coincident", "distance", "tangent"):
            cb = QCheckBox("Flip (aligned / opposite side)")
            cb.setChecked(bool(self.mate_opts.get("flip")))
            cb.toggled.connect(lambda v: (self.mate_opts.__setitem__("flip", bool(v)), self.mate_preview(), self.show_mate_panel()))
            self.props_lay.addWidget(cb)
        if self.mate_type:
            hint = QLabel(MATE_HELP[self.mate_type])
            hint.setWordWrap(True)
            self.props_lay.addWidget(hint)
        if getattr(self, "mate_error", ""):
            er = QLabel(self.mate_error)
            er.setStyleSheet("color:#c00000;")
            er.setWordWrap(True)
            self.props_lay.addWidget(er)

    def set_mate_type(self, ty):
        if ty == self.mate_type:
            return
        self.mate_type = ty
        self.mate_opts = {}
        self.mate_active = None
        need = self.mate_needed()
        if any(s.get("slot", 0) >= need for s in self.mate_sel):         # a type with fewer boxes: the pick of a box it no longer has (the mirror plane) goes
            self.mate_sel = [s for s in self.mate_sel if s.get("slot", 0) < need]
            self.draw_highlights()
        self.mate_preview()
        self.show_mate_panel()

    def mate_clear(self):
        self.mate_sel = []
        self.mate_active, self.mate_done = None, ""
        if self.mate_edit:
            self.mate_opts = {}
        self.draw_highlights()
        self.mate_preview()
        self.show_mate_panel()

    def mate_ok(self):
        """OK adds the mate and keeps the panel open for the next one.  With nothing picked it closes the panel.  (Editing a mate: OK saves the change and closes.)"""
        m = getattr(self, "mate_built", None)
        if not self.mate_sel and not self.mate_edit:
            self.finish_mate()
            self.say("Mate closed.")
            return
        if m is None or self.mate_error:
            self.say(self.mate_error or (self.mate_prompt()[0] + ", or press Cancel."))
            return
        for cid, (pos, rv) in self.mate_pre.items():          # undo the preview so the snapshot holds the old positions
            c = self.asm.comp(cid)
            c["pos"], c["rv"] = list(pos), list(rv)
        ed = self.mate_edit
        if ed:
            self.asm.mates.insert(ed["idx"], ed["orig"])      # the snapshot must still hold the old mate
        self.snapshot()
        m = dict(m)
        if ed:
            m["id"], m["suppressed"] = ed["orig"]["id"], bool(ed["orig"].get("suppressed"))
            self.asm.mates[ed["idx"]] = m
            self.mate_edit = None
        else:
            m["id"] = self.asm.next_id("M")
            self.asm.mates.append(m)
        if m["type"] in ("distance", "angle"):
            self.asm.set_expr(f"val:{m['id']}", self.mate_opts.get("expr"))      # a formula / global keeps driving the value
        self.solve_all()
        msg = f"{MATE_NAMES[m['type']]} mate {'updated' if ed else 'added'}."
        comps = [self.asm.comp(self.asm.driver(r["c"])) for r in m["refs"] if r["c"] != "@"]        # a pick on a pattern copy is placed by the component it was made from
        warn = ""
        if comps and all(c and c.get("fixed") for c in comps):
            warn = " Every component in it is fixed, so nothing moves: un-fix one (right-click it) to let the mate position it."
            msg += warn
        if ed:
            self.finish_mate()
            self.say(msg)
            return
        self.mate_sel, self.mate_opts, self.mate_active = [], {}, None          # ready for the next mate: same type, empty boxes, the parts where this mate left them
        self.mate_error, self.mate_built = "", None
        self.mate_pre = {c["id"]: (list(c["pos"]), list(c["rv"])) for c in self.asm.components}
        self.mate_done = msg.rstrip(".") if warn else f"{MATE_NAMES[m['type']]} mate added"
        self.update_all()
        self.draw_highlights()
        self.show_mate_panel()
        self.say(msg + " Pick items for another mate, or press OK with nothing picked to close.")

    def finish_mate(self):
        self.mode, self.mate_sel, self.mate_pre, self.mate_type, self.mate_opts = None, [], None, None, {}
        self.mate_active, self.mate_done, self.mate_error, self.mate_built = None, "", "", None
        self.update_all()
        self.show_comp_props()
        self.left.setCurrentIndex(0)

    def mate_cancel(self, quiet=False):
        if self.mate_edit:
            self.asm.mates.insert(self.mate_edit["idx"], self.mate_edit["orig"])
            self.mate_edit = None
        if self.mate_pre is not None:
            for cid, (pos, rv) in self.mate_pre.items():
                c = self.asm.comp(cid)
                if c is not None:
                    c["pos"], c["rv"] = list(pos), list(rv)
        self.solve_all()
        self.finish_mate()
        if not quiet:
            self.say("Mate cancelled.")

    def show_mate_props(self, mid):
        self.clear_props()
        m = self.asm.mate(mid)
        if m is None:
            return
        self.props_lay.addWidget(QLabel(f"<b>{m.get('name') or MATE_NAMES[m['type']] + mid[1:]}</b>"))
        st = self.asm.status.get(mid, "")
        if st.startswith("error"):
            er = QLabel(st)
            er.setStyleSheet("color:#c00000;")
            er.setWordWrap(True)
            self.props_lay.addWidget(er)
        for r in m["refs"]:
            c = self.asm.comp(r["c"])
            self.props_lay.addWidget(QLabel(f"{r['k']}  of  {c['name'] if c else ('the assembly' if r['c'] == '@' else '?')}"))
        if m["type"] in ("distance", "angle"):
            form = QFormLayout()
            dist = m["type"] == "distance"
            vkey = f"val:{m['id']}"
            e = QLineEdit(self.field_text(vkey, m.get("value") or 0.0, dist))
            e.setToolTip("A number, or a formula using the assembly's Globals, e.g.  Gap*2 + 5")

            def done():
                try:
                    v, expr = self.parse_field(e.text(), dist)
                except ValueError:
                    return
                if expr != self.asm.exprs.get(vkey) or (not expr and v != m.get("value")):
                    self.snapshot()
                    self.asm.set_expr(vkey, expr)
                    m["value"] = v
                    self.solve_all()
                    self.update_all()
            e.editingFinished.connect(done)
            form.addRow(unitctl.label("Distance (mm)") if dist else "Angle (deg)", e)
            w = QWidget()
            w.setLayout(form)
            self.props_lay.addWidget(w)

    # ------------------------------------------------------------------ derived copies: patterns and mirror
    def refresh_derived(self):
        from asm_patterns import rebuild_derived
        try:
            rebuild_derived(self)
        except am.MateError as ex:
            self.say("Pattern problem: " + str(ex))

    def pattern_start(self, kind):
        from asm_patterns import start
        start(self, kind)

    def pattern_edit(self, pid):
        from asm_patterns import edit
        edit(self, pid)

    def pattern_delete(self, pid):
        from asm_patterns import delete
        delete(self, pid)

    def pattern_cancel(self, quiet=False):
        from asm_patterns import cancel
        cancel(self, quiet)

    def pat_marked(self, cid):
        """True while a pattern / mirror is being made and this component is one of the ones it repeats: it is drawn in the selection colour."""
        return self.pat is not None and cid in (self.pat["data"].get("seeds") or [])

    def pat_toggle_comp(self, cid):
        from asm_patterns import toggle_comp
        toggle_comp(self, cid)

    def pat_set_plane(self, item):
        from asm_patterns import set_plane
        set_plane(self, item)

    def pat_set_entity(self, item):
        from asm_patterns import set_entity
        set_entity(self, item)

    # ------------------------------------------------------------------ evaluate
    def mass_open(self):
        from asm_patterns import mass_dialog
        mass_dialog(self)


def unused(*_a):
    return QApplication, QAbstractItemView, QToolButton, QSize


asm_sub.install_loader(AssemblyWindow)
