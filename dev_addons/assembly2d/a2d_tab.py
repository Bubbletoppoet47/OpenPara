"""
a2d_tab.py - the 2D Assembly tab: a ribbon (Layout, Relations), the Outline + Details column on the left, the workspace in the middle (a2d_canvas) and a status line.  It looks and
behaves like the Part and Drawing windows.

A 2D assembly puts parts and assemblies on a flat workspace as lines (hidden lines removed, each one seen from its own side: Top, Front, Right, Back, Left or Bottom), and is a BODY that can be
moved, turned, fixed and tied to the others with relations (coincident, concentric, collinear, parallel, perpendicular, horizontal, vertical, tangent, distance, angle, pinned point).  Dragging a
body snaps it to the points and lines of the others and makes the relation when it is let go.  What it stands for is a real 3D assembly (to_assembly), which a Drawing, an analysis or another
assembly can take.

Files: .op2da (JSON: the copies of the models, the bodies and their places, the relations; the lines of every side that is shown are kept so it opens without the CAD kernel).
In a Workbench block ("2D Assembly") it works like the Assembly block: the Parts cell OFFERS the parts and assemblies wired into it to Insert Component (insert_hook), which inserts them LINKED (they
follow their block: link_hook, link_rebuild); anything else inserted is a plain copy.
"""
import hashlib
import json
import os

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox, QScrollArea, QSplitter, QTabWidget, QToolButton, QVBoxLayout, QWidget)

import a2d_canvas as C
import a2d_icons as I
import a2d_model as M
import a2d_panels as PN
import ui_kit

FILTER = "2D Assembly (*.op2da);;All files (*)"
RIBBON_QSS = "QToolButton{font-size:11px; padding:2px;} QToolButton:disabled{color:#999999;} QToolButton:checked{background:#cfe3fb; border:1px solid #6aa0e0;}"
UNDO_LIMIT = 60
REL_ORDER = ("coincident", "concentric", "collinear", "parallel", "perpendicular", "horizontal", "vertical", "tangent", "distance", "angle", "pin")
REL_TIP = {"coincident": "A point on a point, a line or a circle", "concentric": "The centres of two circles, or a centre and a point", "collinear": "Two lines on one line",
           "parallel": "Two lines parallel", "perpendicular": "Two lines at a right angle", "horizontal": "A line horizontal, or two points level", "vertical": "A line vertical, or two points plumb",
           "tangent": "A line or a circle tangent to a circle", "distance": "A typed distance between two points, a point and a line, or two lines",
           "angle": "A typed angle between two lines", "pin": "A point stays where it is: the body can still turn about it"}


class Assembly2DTab(QWidget):
    def __init__(self, path=None):
        super().__init__()
        self.host = None
        self.path = None
        self.kind = "assembly2d"
        self.title_text = "2D Assembly"
        self.a = M.Assembly2D()
        self.insert_hook = None                       # the Workbench: Insert Component offers the parts of the project first (wb_parts.choose_and_insert)
        self.link_hook = None                         # the Workbench: the originals that linked models follow (wb_parts.LinkHook)
        self._link_declined = None
        self.undo_stack, self.redo_stack = [], []
        self.state = self.a.snapshot()
        self.version, self.saved_version = 0, 0
        self._merge = None
        self.pick = None                              # what is picked: ("body", id) | ("rel", id) | ("model", id) | None
        self.queue = []                               # the models still to be put down by the Insert command
        self._sync = False
        self.act = {}
        self.build_ui()
        if path:
            self.open_path(path)
        self.after_change(reset=True)

    # ------------------------------------------------------------------------------------------------------------------------ the window
    def build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.canvas = C.AsmCanvas(self.a)
        self.ribbon = ui_kit.FitRibbon()
        self.ribbon.setFixedHeight(104)
        self.ribbon.setDocumentMode(True)
        self.ribbon.setTabPosition(QTabWidget.TabPosition.South)
        self.ribbon.addTab(self.ribbon_page([
            ("insert", "a2_insert", "Insert\nComponent", "Put a part or an assembly on the workspace: the ones wired into the block first (they follow their part), or a file.  The first body is fixed",
             lambda: self.insert_command()),
            "|",
            ("select", "a2_select", "Select", "Pick and drag bodies (ends the tool that is open)", lambda: self.finish_tool()),
            ("rotate", "a2_rotate", "Rotate\nBody", "Click a point of a body and turn it about that point; it snaps square", lambda: self.start_tool("rotate")),
            ("fit", "a2_fit", "Fit to\nWindow", "Show everything", lambda: self.canvas.fit()),
            "|",
            ("rebuild", "a2_rebuild", "Rebuild", "The bodies that follow a part of the project take its new version", lambda: self.link_rebuild(ask=False)),
            ("delete", "a2_delete", "Delete", "Delete the selected body (and its relations) or the selected relation", lambda: self.delete_pick(self.pick)),
            "|",
            ("save", "a2_save", "Save", "Save the 2D assembly (.op2da)", lambda: self.save()),
            ("export", "a2_export", "Save as\n3D Assembly", "Write the assembly this layout stands for as a .gpa file: every body is a component put where it is here", lambda: self.export_3d_dialog()),
            "|",
            ("undo", "a2_undo", "Undo", "Undo the last change", lambda: self.do_undo()),
            ("redo", "a2_redo", "Redo", "Redo", lambda: self.do_redo()),
        ]), "Layout")
        rel_items = [(f"rel_{t}", I.REL_ICON[t], M.LABEL[t].replace(" ", "\n", 1) if len(M.LABEL[t]) > 11 else M.LABEL[t], REL_TIP[t] + ".  Pick " + M.HINT[t],
                      (lambda _t=t: self.start_tool("relation", _t))) for t in REL_ORDER]
        self.ribbon.addTab(self.ribbon_page([
            ("fix", "a2_fix", "Fix", "The selected body stays where it is", lambda: self.set_fixed_selected(True)),
            ("float", "a2_float", "Float", "The selected body can move again", lambda: self.set_fixed_selected(False)),
            "|"] + rel_items + [
            "|",
            ("snap", "a2_coincident", "Snap", "Dragging a body snaps it to the points and lines of the others", lambda: self.toggle("snap")),
            ("auto", "a2_relation", "Snap makes\nRelations", "Letting go of a body at a snap makes the relation (shown in the Outline as auto)", lambda: self.toggle("auto")),
            ("show", "a2_view", "Show\nRelations", "Mark the relations on the workspace", lambda: self.toggle("show")),
        ]), "Relations")
        self.ribbon.setCurrentIndex(0)
        for k in ("select", "rotate", "snap", "auto", "show") + tuple(f"rel_{t}" for t in REL_ORDER):
            self.act[k].setCheckable(True)
        for k in ("snap", "auto", "show"):
            self.act[k].setChecked(True)
        self.act["select"].setChecked(True)
        # ---- the left column: Outline + Details
        self.left = QSplitter(Qt.Orientation.Vertical)
        self.outline = PN.OutlinePanel(self)
        self.details = PN.DetailsPanel(self)
        self.left.addWidget(self.outline)
        self.left.addWidget(self.details)
        self.left.setStretchFactor(0, 3)
        self.left.setStretchFactor(1, 2)
        self.left.setMinimumWidth(320)
        self.left.setMaximumWidth(440)
        root.addWidget(self.left, 0)
        # ---- the workspace
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        rl.addWidget(self.ribbon)
        bar = QWidget()
        bar.setObjectName("hintbar")
        bar.setStyleSheet("#hintbar{background:#cbd3e0; border:none;}")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(8, 3, 8, 3)
        self.hint_lbl = QLabel("")
        self.hint_lbl.setStyleSheet("color:#10204d;")
        self.hint_lbl.setMinimumWidth(100)
        bl.addWidget(self.hint_lbl, 1)
        bar.setFixedHeight(26)
        rl.addWidget(bar)
        rl.addWidget(self.canvas, 1)
        foot = QWidget()
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(0)
        self.status = ui_kit.StatusLine("")
        fl.addWidget(self.status, 1)
        self.dof_lbl = QLabel("")
        self.dof_lbl.setStyleSheet("color:#7a869c; padding:2px 8px;")
        self.dof_lbl.setMinimumWidth(260)
        self.coord_lbl = QLabel("")
        self.coord_lbl.setStyleSheet("color:#7a869c; padding:2px 8px;")
        self.coord_lbl.setMinimumWidth(150)
        fl.addWidget(self.dof_lbl)
        fl.addWidget(self.coord_lbl)
        rl.addWidget(foot)
        root.addWidget(right, 1)
        cv = self.canvas
        cv.selection_changed.connect(self.on_canvas_select)
        cv.changed.connect(lambda what: self.commit(what))
        cv.hint.connect(self.set_hint)
        cv.status.connect(self.status.say)
        cv.coords.connect(self.show_coords)
        cv.place_requested.connect(self.on_place)
        cv.placing.connect(self.on_placing)
        cv.tool_changed.connect(self.on_tool_changed)
        cv.delete_requested.connect(lambda bid: self.delete_pick(("body", bid)))
        cv.context_requested.connect(self.canvas_menu)
        for seq, fn in (("Ctrl+Z", self.do_undo), ("Ctrl+Y", self.do_redo), ("Ctrl+Shift+Z", self.do_redo)):
            QShortcut(QKeySequence(seq), self, activated=fn, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.set_hint("")

    def ribbon_page(self, items):
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(2)
        for it in items:
            if it == "|":
                f = QFrame()
                f.setFrameShape(QFrame.Shape.VLine)
                f.setFrameShadow(QFrame.Shadow.Sunken)
                lay.addWidget(f)
                continue
            key, icon_key, text, tip, fn = it[:5]
            menu = it[5] if len(it) > 5 else None
            b = QToolButton()
            b.setText(text)
            b.setIcon(I.icon(icon_key, 36))
            b.setIconSize(QSize(36, 36))
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setToolTip(tip or text.replace("\n", " "))
            b.setAutoRaise(True)
            b.setMinimumHeight(70)
            b.setStyleSheet(RIBBON_QSS)
            b.ensurePolished()
            b.setMinimumWidth(ui_kit.label_width(b, text))
            if menu:
                m = QMenu(b)
                for label, ikey, choice in menu:
                    act = m.addAction(I.icon(ikey, 20), label)
                    act.triggered.connect(lambda _c=False, f=fn, v=choice: f(v))
                b.setMenu(m)
                b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            else:
                b.clicked.connect(lambda _c=False, f=fn: f())
            self.act[key] = b
            lay.addWidget(b)
        lay.addStretch(1)
        sc = QScrollArea()
        sc.setWidget(page)
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return sc

    def show_coords(self, x, y):
        """The pointer on the workspace, in the unit of File > Units."""
        k = M.length_k()
        d = 1 if abs(k - 1.0) < 1e-12 else 3
        self.coord_lbl.setText(f"x {x / k:.{d}f}   y {y / k:.{d}f} {M.length_unit()}")

    def units_changed(self, *_a):
        """File > Units changed: every length on the page says the new unit (the document is in mm and stays as it is)."""
        try:
            self.details.refresh_units()
            self.outline.rebuild()
            self.details.show_for(self.pick if self.pick_exists(self.pick) else None)
            self.coord_lbl.setText("")
            self.canvas.update()
        except RuntimeError:                                      # the window is gone
            pass

    def set_hint(self, text):
        self.hint_lbl.setText(text or ("Insert Component puts a part or an assembly on the workspace." if not self.a.bodies else
                                       "Drag a body to move it: it snaps to the others.  Relations > pick a relation to tie bodies together."))

    # ------------------------------------------------------------------------------------------------------------------------ the document, undo, dirty
    def commit(self, what="", merge=None, reset=False):
        """The document changed (a person did something): it can be undone, the file is dirty, everything that shows it is brought up to date.  merge = a key: a change with the same key
        straight after the last one (nothing else happened, the file was not saved in between) is one step to undo."""
        merged = merge is not None and self._merge == (merge, self.version) and self.version != self.saved_version
        if not merged:
            self.undo_stack.append(self.state)
            del self.undo_stack[:-UNDO_LIMIT]
        self.redo_stack.clear()
        self.state = self.a.snapshot()
        self.version += 1
        self._merge = None if merge is None else (merge, self.version)
        self.after_change(reset=reset)

    def after_change(self, reset=False):
        self.canvas.refresh(reset=reset)
        self.outline.rebuild()
        self.details.show_for(self.pick if self.pick_exists(self.pick) else None)
        self.dof_lbl.setText(self.a.status_text())
        for k, st in (("undo", self.undo_stack), ("redo", self.redo_stack)):
            self.act[k].setEnabled(bool(st))
        self.update_buttons()
        if not self.canvas.tool and self.canvas.mode == "select":
            self.set_hint("")

    def update_buttons(self):
        body = self.pick[1] if self.pick is not None and self.pick[0] == "body" and self.a.has_body(self.pick[1]) else None
        b = self.a.body(body) if body else None
        self.act["fix"].setEnabled(b is not None and not b["fixed"])
        self.act["float"].setEnabled(b is not None and b["fixed"])
        self.act["delete"].setEnabled(self.pick_exists(self.pick))
        self.act["rebuild"].setEnabled(self.link_hook is not None and any(m.get("src") for m in self.a.models))
        self.act["export"].setEnabled(bool(self.a.bodies))

    def pick_exists(self, pk):
        if pk is None:
            return False
        kind, i = pk
        return {"body": self.a.has_body, "rel": lambda x: any(r["id"] == x for r in self.a.relations), "model": lambda x: any(m["id"] == x for m in self.a.models)}[kind](i)

    def do_undo(self):
        self.canvas.tool_end()
        self.canvas.end_place()
        if not self.undo_stack:
            return False
        self.redo_stack.append(self.state)
        self.state = self.undo_stack.pop()
        self.a.restore(self.state)
        self.version += 1
        self.after_change(reset=True)
        return True

    def do_redo(self):
        self.canvas.tool_end()
        self.canvas.end_place()
        if not self.redo_stack:
            return False
        self.undo_stack.append(self.state)
        self.state = self.redo_stack.pop()
        self.a.restore(self.state)
        self.version += 1
        self.after_change(reset=True)
        return True

    def is_dirty(self):
        return self.version != self.saved_version

    # ---- the recovery copy and AutoSave (recovery_keeper.py, autosave.py): cheap questions that never change the document
    def rec_stamp(self):
        return self.version

    def rec_dump(self):
        """(file extension, the file's text) as it is now, for the recovery copy.  A body that is only a ghost following the pointer is not part of the document."""
        return M.EXT, self.a.to_json().encode("utf-8")

    def autosave_busy(self):
        """True while something is half done (a body being dragged or turned, a relation half picked, a body following the pointer): saving ends it, so AutoSave waits."""
        c = self.canvas
        return c.tool is not None or c.mode != "select" or c.drag is not None

    def title(self):
        return os.path.basename(self.path) if self.path else self.title_text

    def can_close(self):
        return True

    def shutdown(self):
        self.canvas.tool_end(emit=False)
        self.canvas.end_place(emit=False)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key.Key_S and ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.save()
            ev.accept()
            return
        super().keyPressEvent(ev)

    def guard(self, fn, *args, **kw):
        """Runs an edit of the document; a message that says what is wrong goes to the status line.  -> (True, result) or (False, None)."""
        try:
            return True, fn(*args, **kw)
        except M.A2DError as ex:
            self.status.say(str(ex), "bad")
            return False, None

    # ------------------------------------------------------------------------------------------------------------------------ files
    def open_path(self, path):
        try:
            with open(path, encoding="utf-8") as f:
                a = M.Assembly2D.from_json(f.read())
        except (OSError, M.A2DError) as ex:
            self.status.say(f"Couldn't open {os.path.basename(path)}: {ex}", "bad")
            return False
        self.canvas.tool_end(emit=False)
        self.canvas.end_place(emit=False)
        self.a = a
        self.canvas.a = a
        self.path = path
        self.pick = None
        self.undo_stack, self.redo_stack = [], []
        self.state = a.snapshot()
        self.version = self.saved_version = 0
        self.after_change(reset=True)
        self.canvas.fit()
        self.status.say(f"Opened {path}", "good")
        return True

    def save(self, as_new=False):
        self.canvas.tool_end()
        self.canvas.end_place()
        if not self.path or as_new:
            p, _ = QFileDialog.getSaveFileName(self, "Save 2D assembly", self.path or "assembly" + M.EXT, FILTER)
            if not p:
                return False
            if not p.lower().endswith(M.EXT):
                p += M.EXT
            self.path = p
        return self.save_to(self.path)

    def save_to(self, path):
        try:
            import fileio
            fileio.write_text(path, self.a.to_json())                   # (a temporary file, then renamed: a crash leaves the old file whole)
        except OSError as ex:
            self.status.say(f"Couldn't save: {ex}", "bad")
            return False
        self.path = path
        self.saved_version = self.version
        self.status.say(f"Saved {path}", "good")
        return True

    def export_3d_dialog(self):
        base = os.path.splitext(self.title())[0] + ".gpa"
        p, _ = QFileDialog.getSaveFileName(self, "Save as a 3D assembly", base, "Assembly (*.gpa)")
        if not p:
            return None
        return self.export_3d(p if p.lower().endswith(".gpa") else p + ".gpa")

    def export_3d(self, path):
        try:
            import fileio
            fileio.write_text(path, json.dumps(self.a.to_assembly(), indent=1))
        except (OSError, M.A2DError) as ex:
            self.status.say(f"Couldn't write the assembly: {ex}", "bad")
            return None
        self.status.say(f"Wrote {path}: {len(self.a.bodies)} component{'s' if len(self.a.bodies) != 1 else ''}, each put where it is here.", "good")
        return path

    def to_assembly(self):
        """The 3D assembly this layout stands for (the JSON object of a .gpa): what the Workbench block gives to the blocks wired out of it."""
        return self.a.to_assembly()

    # ------------------------------------------------------------------------------------------------------------------------ inserting
    def insert_command(self):
        """Insert Component: in a Workbench block the project's parts are offered first (insert_hook); else a file."""
        self.canvas.tool_end()
        self.canvas.end_place(emit=False)
        hook = self.insert_hook
        if hook is not None:
            try:
                if hook(self):
                    return
            except Exception as ex:                                      # noqa: BLE001
                self.status.say(f"The project's parts could not be offered: {ex}", "bad")
        self.insert_file_dialog()

    def insert_file_dialog(self):
        import exchange_dialog
        paths, _ = QFileDialog.getOpenFileNames(self, "Insert a part or an assembly", "", exchange_dialog.INSERT_FILTER + ";;All files (*)")
        if paths:
            self.insert_files(paths)

    @staticmethod
    def read_model_file(path):
        """(name, kind, data) of a .gpd (a part) or a .gpa (an assembly, with a copy of every part in it)."""
        name = os.path.splitext(os.path.basename(path))[0]
        if path.lower().endswith(".gpa"):
            import asm_embed
            text, _warns = asm_embed.self_contained_text(path)
            return name, "assembly", json.loads(text)
        with open(path, encoding="utf-8") as f:
            return name, "part", json.load(f)

    def insert_files(self, files):
        """The parts and assemblies to put on the workspace: paths of files, or {"name", "kind", "text", "link"} (the Workbench: the JSON of a part or assembly of the project; "link" = the
        block it follows, or None for a copy).  A STEP file comes in as copies (its solids as parts, or one sub-assembly: exchange_dialog.step_items).  Each is drawn from the Top (a right click while
        it follows the pointer chooses another side); then they follow the pointer one after another, a click puts one down.  -> [model ids]."""
        import exchange_dialog
        files = exchange_dialog.expand_step_files(self, files)
        self.drop_unused()
        mids = []
        for f in files:
            name = f.get("name", "That part") if isinstance(f, dict) else os.path.basename(str(f))
            mid, known = None, None
            try:
                if isinstance(f, dict):
                    kind, data, src = f["kind"], json.loads(f["text"]), f.get("link")
                else:
                    name, kind, data = self.read_model_file(f)
                    src = None
                known = self.a.model_of_src(src) if src else None
                mid = self.a.add_model(name, kind, data, src)
                if known is None:
                    self.a.proj_of(mid)                                   # (can it be drawn at all?)
                mids.append(mid)
            except M.A2DError as ex:
                if mid is not None and known is None:
                    self.a.remove_model(mid)
                self.status.say(f"{name} could not be put on the workspace: {ex}", "bad")
            except Exception as ex:                                      # noqa: BLE001 (a file that is not a part or an assembly)
                if mid is not None and known is None:
                    self.a.remove_model(mid)
                self.status.say(f"Couldn't read {name}: {ex}", "bad")
        if mids:
            self.queue = list(mids)
            self.canvas.begin_place(self.queue[0])
            self.status.say("Click on the workspace to put " + ("it" if len(mids) == 1 else "them one after another") + " down." + ("  The first body is fixed." if not self.a.bodies else ""))
        return mids

    def drop_unused(self):
        """A model that no body uses (it was inserted but never put down) is not kept."""
        used = {b["model"] for b in self.a.bodies}
        for m in [m for m in self.a.models if m["id"] not in used]:
            self.a.models = [x for x in self.a.models if x["id"] != m["id"]]
            self.a.shapes.pop(m["id"], None)

    def on_place(self, mid, x, y):
        view = (self.canvas.ghost or {}).get("view", M.DEFAULT_VIEW)
        ok, bid = self.guard(self.a.add_body, mid, x, y, view=view)
        if not ok:
            self.canvas.end_place()
            return
        self.queue = self.queue[1:] if self.queue and self.queue[0] == mid else self.queue
        if self.queue:
            same = self.queue[0] == mid
            self.canvas.ghost = {"mid": self.queue[0], "view": view if same else M.DEFAULT_VIEW}
        fixed = self.a.body(bid)["fixed"]
        self.commit("place")
        self.canvas.set_selected(bid)
        self.status.say(f"Put down {self.a.body(bid)['name']}" + (" (fixed: the first body stays where it is)." if fixed else ".") + "  Click again for another, Esc ends.")

    def on_placing(self, on):
        if not on:
            self.queue = []
            self.drop_unused()
            self.after_change()

    def place_another(self, mid, view=M.DEFAULT_VIEW):
        """Another body of a model that is already in the document (from the same side as the one it was made from)."""
        self.queue = [mid]
        self.canvas.begin_place(mid, view)

    # ------------------------------------------------------------------------------------------------------------------------ the Workbench: linked models
    def link_sources(self, fresh=True):
        """{block id: the JSON of the original} of the blocks wired into the Parts cell; {} when nothing here follows a block."""
        h = self.link_hook
        if h is None or not any(m.get("src") for m in self.a.models):
            return {}
        try:
            return h.sources(self, fresh) or {}
        except Exception as ex:                                          # noqa: BLE001
            self.status.say(f"The linked parts could not be looked at: {ex}", "bad")
            return {}

    def ask_rebuild(self, names):
        """The question when a linked part changed.  -> True to rebuild.  (Replaced in the tests.)"""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Rebuild the 2D assembly")
        what = f"The linked part {names[0]} changed." if len(names) == 1 else "These linked parts changed: " + ", ".join(names) + "."
        box.setText(what + "\n\nRebuild the 2D assembly with the new version?")
        box.setInformativeText("A relation that used a line the change took away is lost (shown in red).  Undo brings the old version back.")
        yes = box.addButton("Rebuild", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(yes)
        box.exec()
        return box.clickedButton() is yes

    def link_rebuild(self, ask=True):
        """The models that follow a part that changed are drawn again from it (the bodies keep their places).  ask: ask first (coming back to the tab); a "Not now" is remembered so the same
        change is not asked about again.  One undo step.  -> True when the copies were renewed."""
        src = self.link_sources()
        stale, _lost = self.a.link_state(src)
        if not stale:
            self._link_declined = None
            return False
        names = [self.a.model(m)["name"] for m in stale]
        sig = hashlib.md5(json.dumps([(m, M.model_hash(src[self.a.model(m)["src"]])) for m in sorted(stale)]).encode()).hexdigest()
        if ask:
            if self._link_declined == sig:
                return False
            if not self.ask_rebuild(names):
                self._link_declined = sig
                return False
        self.canvas.tool_end()
        self.canvas.end_place()
        out = self.a.pull_links(src)
        self._link_declined = None
        self.commit("rebuild", reset=True)
        try:
            self.link_hook.pulled(self)
        except Exception:                                                # noqa: BLE001
            pass
        bits = []
        if out["refreshed"]:
            bits.append("Rebuilt with the new version of " + ", ".join(out["refreshed"]) + ".")
        if out["failed"]:
            bits.append("; ".join(f"{n} could not be drawn: {why}" for n, why in out["failed"]))
        if out["lost"]:
            bits.append(f"{out['lost']} relation{'s' if out['lost'] != 1 else ''} lost their lines (red in the Outline): delete them, or change the part back.")
        self.status.say("  ".join(bits) or "Nothing changed.", "warn" if out["failed"] or out["lost"] else "good")
        return bool(out["refreshed"])

    links_on_rebuild = True                       # the program's Rebuild (Edit > Rebuild, Ctrl+B) renews the linked models without asking, like the Rebuild button

    def refresh_parts(self, manual=False):
        """What the program's Rebuild calls: the linked models follow their parts again (nothing to do in a window that is not part of a project)."""
        if self.link_hook is None:
            return False
        return self.link_rebuild(ask=False)

    def edit_linked(self, mid):
        """Edit the part of a model that follows a block: the block's own editor opens."""
        m = self.a.model(mid)
        if self.link_hook is None or not m.get("src"):
            self.status.say("That model is a copy: it has no part of the project to edit.", "warn")
            return None
        try:
            w = self.link_hook.edit(self, m["src"])
        except Exception as ex:                                          # noqa: BLE001
            self.status.say(f"The part could not be opened: {ex}", "bad")
            return None
        if w is not None:
            self.status.say("This model follows the part: you are editing the part itself.  Come back and Rebuild to take the change.")
        return w

    # ------------------------------------------------------------------------------------------------------------------------ editing
    def set_body_view(self, bid, view):
        """Turn ONE body to another side (its right-click menu: Select View; the Side box of its Details).  Nothing else on the workspace changes."""
        self.canvas.tool_end()
        self.canvas.end_place()
        if not self.a.has_body(bid):
            return False
        b = self.a.body(bid)
        if view == b.get("view", M.DEFAULT_VIEW):
            return True
        ok, lost = self.guard(self.a.set_body_view, bid, view)
        if not ok:
            self.after_change(reset=True)
            return False
        self.commit("side", reset=True)
        self.status.say(f"{b['name']} is shown from its {view.lower()} now; the other bodies stay as they are." +
                        (f"  {lost} relation{'s' if lost != 1 else ''} of it lost their lines on this side (red): delete them, or turn it back." if lost else ""), "warn" if lost else "info")
        return True

    def set_fixed(self, bid, flag):
        ok, _ = self.guard(self.a.set_fixed, bid, flag)
        if ok:
            self.commit("fix")
        return ok

    def set_fixed_selected(self, flag):
        if self.pick is not None and self.pick[0] == "body" and self.a.has_body(self.pick[1]):
            return self.set_fixed(self.pick[1], flag)
        self.status.say("Pick a body first.", "warn")
        return False

    def rename_body(self, bid, name):
        ok, _ = self.guard(self.a.rename_body, bid, name)
        if ok:
            self.commit("rename", merge=("rename", bid))
        else:
            self.after_change()
        return ok

    def set_pose(self, bid, x, y, rot):
        ok, got = self.guard(self.a.place_body, bid, x, y, rot)
        if not ok:
            self.after_change()
            return False
        if not got:
            self.status.say("It went as far as its relations let it.", "warn")
        self.commit("pose", merge=("pose", bid))
        return True

    def set_relation_value(self, rid, value):
        ok, _ = self.guard(self.a.set_relation_value, rid, value)
        if ok:
            self.commit("value", merge=("value", rid))
        else:
            self.after_change()
        return ok

    def delete_body(self, bid):
        n = sum(1 for r in self.a.relations if any(x["body"] == bid for x in r["refs"]))
        name = self.a.body(bid)["name"]
        ok, _ = self.guard(self.a.remove_body, bid)
        if ok:
            if self.pick == ("body", bid):
                self.pick = None
            self.commit("delete", reset=True)
            self.status.say(f"Deleted {name}" + (f" and the {n} relation{'s' if n != 1 else ''} on it." if n else "."))
        return ok

    def delete_pick(self, pk):
        if pk is None or not self.pick_exists(pk):
            return False
        kind, i = pk
        if kind == "body":
            return self.delete_body(i)
        if kind == "rel":
            self.a.remove_relation(i)
            if self.pick == pk:
                self.pick = None
            self.canvas.set_rel_selected(None)
            self.commit("delete relation")
            return True
        m = self.a.model(i)                                              # a model: its bodies go with it
        ok, _ = self.guard(self.a.remove_model, i)
        if ok:
            self.pick = None
            self.commit("delete model", reset=True)
            self.status.say(f"Removed {m['name']} and its bodies.")
        return ok

    # ------------------------------------------------------------------------------------------------------------------------ tools, picks, menus
    def start_tool(self, name, rel_type=None):
        self.canvas.tool_begin(name, rel_type)

    def finish_tool(self):
        self.canvas.tool_end()
        self.canvas.end_place()
        self.act["select"].setChecked(True)

    def on_tool_changed(self, name):
        self.act["select"].setChecked(name is None)
        self.act["rotate"].setChecked(name == "rotate")
        for t in REL_ORDER:
            self.act[f"rel_{t}"].setChecked(name == "relation" and self.canvas.rel_type == t)
        if name is None:
            self.set_hint("")

    def toggle(self, key):
        on = self.act[key].isChecked()
        if key == "snap":
            self.canvas.snap_on = on
        elif key == "auto":
            self.canvas.auto_relate = on
        else:
            self.canvas.show_relations = on
            self.canvas.update()

    def on_canvas_select(self, bid):
        if self._sync:
            return
        self.pick = ("body", bid) if bid is not None else None
        self.outline.select(self.pick)
        self.details.show_for(self.pick)
        self.update_buttons()

    def on_outline_pick(self, pk):
        """A row of the Outline was picked: a body is selected on the workspace, a relation's picks are shown on it."""
        self.pick = pk
        self._sync = True
        try:
            self.canvas.set_selected(pk[1] if pk is not None and pk[0] == "body" else None)
            self.canvas.set_rel_selected(pk[1] if pk is not None and pk[0] == "rel" else None)
        finally:
            self._sync = False
        self.details.show_for(pk)
        self.update_buttons()

    def outline_menu(self, pk, gpos):
        if pk is None:
            return None
        return self.pick_menu(pk, gpos)

    def side_menu(self, menu, current, fn):
        """"Select View" with the six sides (the current one is ticked); choosing one calls fn(side)."""
        sub = menu.addMenu(I.icon(I.VIEW_ICON[current], 18), "Select View")
        for v in M.VIEWS:
            act = sub.addAction(I.icon(I.VIEW_ICON[v], 20), v)
            act.setCheckable(True)
            act.setChecked(v == current)
            act.triggered.connect(lambda _checked=False, v=v: fn(v))
        return sub

    def canvas_menu(self, bid, gpos):
        if bid == "ghost":
            return self.ghost_menu(gpos)
        if bid is not None:
            return self.pick_menu(("body", bid), gpos)
        m = QMenu(self)
        m.addAction("Insert Component...", self.insert_command)
        m.addAction("Fit to Window", self.canvas.fit)
        m.exec(gpos)
        return m

    def ghost_menu(self, gpos):
        """The right click while a body follows the pointer: the side it is put down with, or stop."""
        g = self.canvas.ghost
        if g is None:
            return None
        m = QMenu(self)
        self.side_menu(m, g["view"], self.canvas.set_ghost_view)
        m.addSeparator()
        m.addAction("Stop placing", lambda: self.canvas.end_place())
        m.exec(gpos)
        return m

    def pick_menu(self, pk, gpos):
        kind, i = pk
        m = QMenu(self)
        if kind == "body" and self.a.has_body(i):
            b = self.a.body(i)
            self.side_menu(m, b.get("view", M.DEFAULT_VIEW), lambda v: self.set_body_view(i, v))
            m.addSeparator()
            m.addAction("Float" if b["fixed"] else "Fix", lambda: self.set_fixed(i, not b["fixed"]))
            m.addAction("Place another copy", lambda: self.place_another(b["model"], b.get("view", M.DEFAULT_VIEW)))
            if self.link_hook is not None and self.a.model(b["model"]).get("src"):
                m.addAction("Edit the part", lambda: self.edit_linked(b["model"]))
            m.addSeparator()
            m.addAction("Delete", lambda: self.delete_pick(pk))
        elif kind == "rel":
            m.addAction("Delete", lambda: self.delete_pick(pk))
        elif kind == "model":
            m.addAction("Place another body", lambda: self.place_another(i))
            if self.link_hook is not None and self.a.model(i).get("src"):
                m.addAction("Edit the part", lambda: self.edit_linked(i))
            m.addAction("Remove it and its bodies", lambda: self.delete_pick(pk))
        if m.isEmpty():
            return None
        m.exec(gpos)
        return m


def make_tab(path=None):
    return Assembly2DTab(path)
