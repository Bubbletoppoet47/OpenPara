"""fence_tab.py - the Fencing Generator window: an input assembly in the 3D view, the wire mesh panels laid over it, and the output assembly.

A ribbon across the top has the steps in the order they are done - Input, Plane, Boundary, Offset, Pattern, Output - and the step that is lit has its panel on the left.  Above
the steps is the list of panels (one piece of mesh each; a fence can have several).  Right: the 3D view of the input as the Part and Assembly windows show it (fence_view.py),
with a Show menu (planes, fade the input), the hover outline of what a click would take and the selector.  The Plane and Boundary steps pick in the view the way a mate does:
a prompt line, a labelled box for each pick, and a red line when a click cannot be used.  The engine is fence_core.py; the wire mesh geometry is wiremesh.py."""
import copy
import math
import os

import numpy as np
from PyQt6.QtCore import QObject, Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QRadioButton,
                             QScrollArea, QSplitter, QToolButton, QVBoxLayout, QWidget)

import fence_core as fc
import fence_icons
import fence_view as fv
import refgeo
import ui_kit as K
import unitctl
from mate_slots import PromptBar, SlotBox

BODY_COL = (0.80, 0.82, 0.86)
MESH_COL, MESH_SEL, PICK_COL, PLANE_COL, REGION_COL = fv.MESH_COL, fv.MESH_SEL, fv.PICK_COL, fv.PLANE_PICK_COL, fv.REGION_COL
to_poly, seg_dist = fv.to_poly, fv.seg_dist
SEG_CSS = (f"QPushButton {{ padding:4px 10px; border:1px solid {K.LINE}; background:white; color:{K.INK}; }}"
           f"QPushButton:checked {{ background:{K.TEAL}; color:white; border-color:{K.TEAL}; font-weight:600; }}"
           f"QPushButton:hover:!checked {{ background:{K.BG}; }}")
# the steps of the ribbon: key, name, what it is for
STEPS = [("input", "Input", "The part, assembly or truss the fence goes on."),
         ("plane", "Plane", "The plane the mesh lies in, made the way the assembly makes a reference plane."),
         ("bnd", "Boundary", "The edges, flat faces or tubes that mark the edge of the mesh."),
         ("offset", "Offset", "How far the mesh stops short of the boundary - for all of it, or for each edge."),
         ("pattern", "Pattern", "Chicken wire, welded mesh or chain link: the size of an opening and the wire."),
         ("output", "Output", "What the fence is saved as: an assembly of the input and the panels, or the panels alone.")]


def disp(text):
    """A length formula stored in mm -> text in the current unit (File > Units)."""
    return unitctl.expr_to_display(str(text))


def store(text):
    t = str(text).strip()
    try:
        return unitctl.expr_from_display(t) if t else t
    except Exception:                                                        # noqa: BLE001
        return t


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


def same_pick(a, b):
    """Two pick specs name the same thing (an own offset does not make a pick another one)."""
    return {k: v for k, v in a.items() if k != "off"} == {k: v for k, v in b.items() if k != "off"}


class FocusWatch(QObject):
    """Tells when a line edit gets and loses the focus (the offsets list lights the edge of the row being edited)."""

    def __init__(self, edit, on_in, on_out):
        super().__init__(edit)
        self.on_in, self.on_out = on_in, on_out
        edit.installEventFilter(self)

    def eventFilter(self, obj, ev):
        from PyQt6.QtCore import QEvent
        if ev.type() == QEvent.Type.FocusIn:
            self.on_in()
        elif ev.type() == QEvent.Type.FocusOut:
            self.on_out()
        return False


class FenceTab(QWidget):
    KIND = "fence"

    @property
    def nav(self):
        return getattr(getattr(self, "view", None), "nav", None)

    @property
    def form(self):
        """The form of the panel that is showing."""
        return self.pages[self.step].form

    @property
    def box(self):
        """The widget that holds it."""
        return self.pages[self.step].body

    def __init__(self, host=None, path=None):
        super().__init__()
        self.host = host
        self.path = None
        self.p = fc.new_project("Fence")
        self.scene = None
        self.built = {}                                          # panel id -> what fc.build_panel gave (None while it waits)
        self.errors = {}                                         # panel id -> why it could not be built
        self.sel = None                                          # the selected panel's id
        self.step = "input"                                      # the step of the ribbon that is showing
        self.slot = None                                         # "plane" / "bnd": the box that waits for a click in the view
        self.plane_orig = None                                   # (panel id, the plane pick as it was when the Plane step was opened): what Cancel brings back
        self.dirty = False
        self.busy = False
        self.wb = None
        self.last_output = None
        self.calc = None
        self.last_view_error = None
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        # ---- the ribbon
        self.ribbon = K.StepRibbon()
        for i, (key, name, tip) in enumerate(STEPS, 1):
            self.ribbon.add(key, name, fence_icons.icon(key), tip, i)
        self.ribbon.picked.connect(self.step_clicked)
        root.addWidget(self.ribbon)
        sp = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(sp, 1)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(6, 6, 6, 6)
        # ---- the panels
        pr = QHBoxLayout()
        self.btn_add = QPushButton("+ Add panel")
        self.btn_add.setToolTip("A panel is one piece of mesh: one plane, one boundary, one pattern.  A fence can have several.")
        self.btn_add.clicked.connect(lambda _=False: self.add_panel())
        self.btn_del = QPushButton("Remove")
        self.btn_del.clicked.connect(lambda _=False: self.remove_panel())
        pr.addWidget(QLabel("Panels"))
        pr.addStretch(1)
        pr.addWidget(self.btn_add)
        pr.addWidget(self.btn_del)
        ll.addLayout(pr)
        self.lst = QListWidget()
        self.lst.setMinimumHeight(44)
        self.lst.currentRowChanged.connect(self.row_changed)
        self.lst.itemChanged.connect(self.item_renamed)
        ll.addWidget(self.lst)
        self.lbl_input = QLabel("No input yet")
        self.lbl_input.setWordWrap(True)
        self.lbl_input.setStyleSheet(f"color:{K.MUTED};")
        ll.addWidget(self.lbl_input)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        self.msg.setStyleSheet(f"color:{K.WARN};")
        ll.addWidget(self.msg)
        self.err = QLabel("")
        self.err.setWordWrap(True)
        self.err.setStyleSheet(f"color:{K.BAD};")
        ll.addWidget(self.err)
        # ---- the panel of the step
        self.pages = {}
        self.stack = K.StepStack()
        for i, (key, name, tip) in enumerate(STEPS, 1):
            pg = K.StepPage(name, i, tip)
            self.pages[key] = pg
            self.stack.add_page(key, pg)
        self.build_static()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.stack)
        ll.addWidget(self.scroll, 1)
        sp.addWidget(left)
        self.view = fv.FenceView(self)
        sp.addWidget(self.view)
        sp.setSizes([430, 700])
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.escape).setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        unitctl.on_change(self.units_changed)
        self.destroyed.connect(lambda *a: unitctl.off_change(self.units_changed))
        if path:
            self.open_path(path)
        self.refresh_all()

    def build_static(self):
        """The buttons that stay (the Input step's and the Output step's); the rest of a panel is made again when it changes (show_panel)."""
        self.btn_new = QPushButton("New project...")
        self.btn_new.setToolTip("Make the fence's own .fence folder first; then choose its input.")
        self.btn_new.clicked.connect(self.new_project)
        self.btn_input = QPushButton("Input...")
        self.btn_input.setToolTip("The assembly the fence goes on: a part, an assembly or a truss that is open in a tab, or a part / assembly file.  A copy is kept in the fence's folder.")
        self.btn_input.clicked.connect(self.input_menu)
        self.btn_save = QPushButton("Save assembly...")
        self.btn_save.setToolTip("Write the output - the input and the fence together (or the fence alone) - as an assembly file, with its parts inside it")
        self.btn_save.clicked.connect(lambda _=False: self.save_assembly())
        row = QHBoxLayout()
        row.addWidget(self.btn_input)
        row.addWidget(self.btn_new)
        row.addStretch(1)
        self.pages["input"].lay.insertLayout(3, row)
        row2 = QHBoxLayout()
        row2.addWidget(self.btn_save)
        row2.addStretch(1)
        self.pages["output"].lay.insertLayout(3, row2)

    # ------------------------------------------------------------------ the file
    def title(self):
        if self.path:
            return os.path.splitext(os.path.basename(self.path.rstrip("/\\")))[0]
        return self.p.get("name") or "Fence"

    def is_dirty(self):
        return self.dirty

    def say(self, text, bad=False):
        """A line under the panel list: what just happened; red (bad) for a click that could not be used."""
        self.msg.setStyleSheet(f"color:{K.BAD if bad else K.WARN};")
        self.msg.setText(text)

    def touch(self):
        self.dirty = True

    def need_folder(self, why):
        if self.path:
            return True
        QMessageBox.information(self, "Save the fence first", f"{why}\n\nA fence is kept in its own .fence folder.  Choose where to save it.")
        return bool(self.save())

    def new_project(self):
        if self.dirty and (self.p["panels"] or self.p.get("source")):
            ans = QMessageBox.question(self, "New project", "The current fence has changes that are not saved.  Save them first?",
                                       QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel)
            if ans == QMessageBox.StandardButton.Cancel:
                return
            if ans == QMessageBox.StandardButton.Yes and not self.save():
                return
        start = os.path.join(os.path.dirname(self.path) if self.path else "", "Fence.fence")
        path, _ = QFileDialog.getSaveFileName(self, "New fence project (a folder)", start, "Fence project (*.fence)")
        if not path:
            return
        if not path.lower().endswith(".fence"):
            path += ".fence"
        if os.path.isfile(os.path.join(path, "project.json")):
            self.open_path(path)
            self.refresh_all()
            self.say("That folder already holds a fence: it is open.")
            return
        self.p = fc.new_project(os.path.splitext(os.path.basename(path.rstrip("/\\")))[0] or "Fence")
        self.scene, self.built, self.errors, self.sel, self.slot = None, {}, {}, None, None
        self.view.set_scene(None)
        fc.save(self.p, path)
        self.path = path
        self.dirty = False
        self.step = "input"
        self.refresh_all()
        self.say("New fence.  Press Input... to choose the part or assembly it goes on.")

    def save_copy(self):
        """Save As in a Workbench block: a copy of the fence goes into a .fence folder the person picks; the block keeps its own fence and this tab stays on it."""
        path, _ = QFileDialog.getSaveFileName(self, "Save a copy of the fence (a folder; the block stays as it is)", self.p["name"] + ".fence", "Fence project (*.fence)")
        if not path:
            return False
        if not path.lower().endswith(".fence"):
            path += ".fence"
        fc.save(self.p, path)
        self.say(f"A copy of the fence was saved to {path}.  The project keeps its own fence.")
        return True

    def save(self, as_new=False):
        if as_new and self.wb is not None:
            return self.save_copy()
        path = self.path
        if as_new or not path:
            start = self.path or (self.p["name"] + ".fence")
            path, _ = QFileDialog.getSaveFileName(self, "Save fence project (a folder)", start, "Fence project (*.fence)")
            if not path:
                return False
            if not path.lower().endswith(".fence"):
                path += ".fence"
        fc.save(self.p, path)
        self.path = path
        self.dirty = False
        return True

    def open_path(self, path):
        folder = os.path.dirname(path) if path.lower().endswith("project.json") else path
        try:
            self.p = fc.load(folder)
        except (fc.FenceError, OSError, ValueError) as ex:
            QMessageBox.warning(self, "Open fence", f"The fence could not be opened: {ex}")
            return
        self.path = folder
        self.sel = self.p["panels"][0]["id"] if self.p["panels"] else None
        self.slot = None
        self.load_scene()
        self.step = self.first_step()
        self.dirty = False

    def attach_workbench(self, hook):
        """The tab of a Fencing Generator block in a Workbench project.  `hook` answers source() -> (assembly JSON text, name, origin) of what is wired into the block (or None) and
        export_file(start) -> the file the person chose for Save assembly (or "")."""
        self.wb = hook
        self.btn_input.setText("Import")
        self.btn_input.setToolTip("Take the assembly wired into this block's Source cell (a part, an assembly, a truss or another fence), or read it again: the panels and the picks that still find their faces stay.")
        self.refresh_from_wired()
        self.refresh_input()

    def import_linked(self):
        """Import in a Workbench block: the source is what is wired into the block's Source cell, so nothing is asked about where it comes from."""
        try:
            got = self.wb.source()
        except Exception as ex:                                              # noqa: BLE001
            self.say(f"The wired input could not be read: {ex}")
            return False
        if not got:
            self.say("Nothing to import yet: wire a Part, an Assembly, a Truss Generator or another Fencing Generator block into this block's Source cell, then press Import.")
            return False
        name = got[1]
        if self.refresh_from_wired():
            self.after_input()
            self.say(f"{name} imported as the input.")
            return True
        self.say(f"{name} is already the input: nothing changed.")
        return False

    def refresh_from_wired(self):
        """Read the input again from what is wired into the block (picks that still find their faces are kept)."""
        if self.wb is None:
            return False
        try:
            got = self.wb.source()
        except Exception as ex:                                              # noqa: BLE001
            self.say(f"The wired input could not be read: {ex}")
            return False
        if not got:
            return False
        text, name, origin = got
        try:
            src = fc.source_from_text(text, name, origin)
            if self.p.get("source") and self.p["source"].get("asm") == src["asm"]:
                return False
            self.set_source(src, keep_picks=True)
        except fc.FenceError as ex:
            self.say(str(ex))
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
        if not self.need_folder("The fence keeps a copy of its input."):
            return
        m = QMenu(self)
        opened = self.open_inputs()
        for label, text, name, origin in opened:
            m.addAction(label, lambda _c=False, text=text, name=name, origin=origin: self.after_input(self.set_source_text(text, name, origin)))
        if opened:
            m.addSeparator()
        m.addAction("A part or assembly file...", self.input_file)
        m.exec(self.btn_input.mapToGlobal(self.btn_input.rect().bottomLeft()))

    def input_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Input of the fence", "", "Part or assembly (*.gpd *.gpa)")
        if path:
            self.after_input(self.set_source_file(path))

    def set_source_file(self, path):
        try:
            src = fc.source_from_file(path)
        except fc.FenceError as ex:
            QMessageBox.warning(self, "Input", str(ex))
            return False
        return self.set_source(src)

    def set_source_text(self, text, name, origin, keep_picks=False):
        return self.set_source(fc.source_from_text(text, name, origin), keep_picks)

    def set_source(self, src, keep_picks=False):
        """A new input: the panels stay, their picks are dropped (they pointed at the old input) unless keep_picks (the same input, changed)."""
        old = (self.p.get("source") or {}).get("config")
        if keep_picks and old and not src.get("config"):
            src["config"] = old                                              # the same input, changed: its configuration choice stays (found by its id)
        self.p["source"] = src
        if not keep_picks:
            for pn in self.p["panels"]:
                pn["pick"] = {"plane": None, "bnd": []}
        self.touch()
        if self.path:
            fc.save(self.p, self.path)
            self.dirty = False
        self.load_scene()
        if not keep_picks and self.scene is not None and self.p["panels"]:
            self.set_step(self.first_missing() or "plane")
        return True

    def after_input(self, ok=True):
        """The person chose the input in the window: with no panel yet, a first one is made and waits for its plane (Input is done, so on to the Plane step)."""
        if not ok or self.scene is None:
            return ok
        if not self.p["panels"]:
            self.add_panel()
            self.say("Input is in.  Pick the plane the mesh lies in.")
        return ok

    def load_scene(self):
        """Load the input assembly (without a window) and make every panel again."""
        src = self.p.get("source")
        self.scene = None
        if src and src.get("asm"):
            try:
                self.scene = fc.Scene(src["asm"], src.get("config"))
                if self.scene.gone:                                          # the configuration the project chose is not in the input any more
                    src["config"] = None
                    self.touch()
                    self.say(f"The configuration {self.scene.gone.get('name')} is no longer in the input: it is shown as the input is.")
            except fc.FenceError as ex:
                self.say(str(ex))
        self.view.set_scene(self.scene)
        if self.sel is None and self.p["panels"]:
            self.sel = self.p["panels"][0]["id"]
        self.rebuild_all()
        self.refresh_all(fit=True)

    # ------------------------------------------------------------------ the panels
    def panel(self):
        return fc.panel_by_id(self.p, self.sel) if self.sel else None

    def add_panel(self):
        pn = fc.add_panel(self.p)
        self.sel = pn["id"]
        self.touch()
        self.set_step("plane" if self.scene is not None else "input", refresh=False)
        self.refresh_all()
        return pn

    def remove_panel(self):
        pn = self.panel()
        if pn is None:
            return
        i = self.p["panels"].index(pn)
        fc.remove_panel(self.p, pn["id"])
        self.built.pop(pn["id"], None)
        self.errors.pop(pn["id"], None)
        self.sel = self.p["panels"][min(i, len(self.p["panels"]) - 1)]["id"] if self.p["panels"] else None
        self.touch()
        self.set_step(self.first_step(), refresh=False)
        self.refresh_all()

    def row_changed(self, row):
        if self.busy or row < 0 or row >= len(self.p["panels"]):
            return
        self.sel = self.p["panels"][row]["id"]
        self.say("")
        if self.step in ("plane", "bnd"):
            self.set_step(self.first_missing() or self.step)
        else:
            self.refresh_all()

    def item_renamed(self, it):
        if self.busy:
            return
        pn = fc.panel_by_id(self.p, it.data(Qt.ItemDataRole.UserRole))
        t = it.text().strip().split("  ")[0].strip()
        if pn is not None and t and t != pn["name"]:
            pn["name"] = t
            self.touch()

    def first_missing(self):
        pn = self.panel()
        if pn is None or self.scene is None:
            return None
        return "plane" if not fc.plane_picked(pn["pick"]["plane"]) else "bnd" if not pn["pick"]["bnd"] else None

    def first_step(self):
        """The step a fence opens on: what is still missing, else the pattern."""
        if self.scene is None:
            return "input"
        return self.first_missing() or "pattern"

    def rebuild(self, pn):
        try:
            self.built[pn["id"]] = fc.build_panel(self.scene, pn) if self.scene is not None else None
            self.errors.pop(pn["id"], None)
        except fc.FenceError as ex:
            self.built[pn["id"]] = None
            self.errors[pn["id"]] = str(ex)

    def rebuild_all(self):
        self.built, self.errors = {}, {}
        for pn in self.p["panels"]:
            self.rebuild(pn)

    def changed(self, structural=False):
        """Something of the selected panel changed: make it again, redraw."""
        pn = self.panel()
        if pn is None:
            return
        self.touch()
        self.rebuild(pn)
        if structural:
            self.show_panel()
        else:
            self.update_readouts()
        self.refresh_marks()
        self.refresh_list()
        self.refresh_view(fit=False)

    # ------------------------------------------------------------------ the steps
    def step_clicked(self, key):
        """A step of the ribbon was chosen by the person: what the last click said belongs to the step it was said in."""
        self.say("")
        self.set_step(key)

    def set_step(self, key, refresh=True):
        """Show a step of the ribbon.  The Plane and Boundary steps wait for clicks in the view; the others do not."""
        if key not in self.pages:
            return
        if key != "plane":
            self.plane_orig = None
        self.step = key
        self.slot = {"plane": "plane", "bnd": "bnd"}.get(key) if self.scene is not None and self.panel() is not None else None
        self.ribbon.select(key, emit=False)
        self.stack.show_key(key)
        if refresh:
            self.show_panel()
            self.refresh_view(fit=False)
            self.arm()
        self.view.show_focus(None)

    def arm(self):
        """The view takes clicks while the Plane or the Boundary step waits for one."""
        self.view.set_mode(self.slot if self.scene is not None else None)

    def escape(self):
        """Esc: stop picking (the box can be clicked again to pick more)."""
        if self.slot:
            self.slot = None
            self.say("Picking stopped.  Click a box to pick again.")
            self.show_panel()
            self.arm()

    def refresh_marks(self):
        pn = self.panel()
        rb = self.ribbon
        rb.set_mark("input", "check" if self.p.get("source") else "ask")
        rb.set_mark("plane", "check" if pn is not None and fc.plane_picked(pn["pick"]["plane"]) else None)
        rb.set_mark("bnd", "check" if pn is not None and pn["pick"]["bnd"] else None)
        for key in ("plane", "bnd"):
            rb.set_step_enabled(key, self.scene is not None and pn is not None)

    # ------------------------------------------------------------------ picking in the view
    def describe_item(self, it):
        """What a click on this item would take, in words (the hint over the view)."""
        if it is None:
            return ""
        if it["kind"] in ("plane", "origin", "axis"):
            return it["label"]
        n = it["body"].name
        if it["kind"] == "vertex":
            return f"{n}: point"
        if it["kind"] == "edge":
            return f"{n}: edge"
        return f"{n}: {'flat face' if it['face'].geom_type.name == 'PLANE' else 'curved face'}"

    def pick_at(self, pt):
        """A click at a point of the input's surface (a test calls this; the view calls on_item with what is under the pixel).  True when it was used."""
        it = self.view.item_for_point(pt)
        if it is None:
            return False
        pn = self.panel()
        if self.slot == "bnd" and pn is not None and pn["params"].get("src", "outline") == "outline" and it.get("near_edge") is not None:
            it = it["near_edge"]
        return self.on_item(it)

    def on_item(self, it):
        """The view was clicked on this item (see fence_view.item_at).  True when it was used."""
        pn = self.panel()
        if pn is None or not self.slot or self.scene is None:
            return False
        if it is None:
            return False
        pk = pn["pick"]
        src = pn["params"].get("src", "outline")
        if self.slot == "plane":
            ref = self.ref_of_item(it)
            if ref is None:
                self.say("That cannot be used for the plane.", bad=True)
                return True
            self.toggle_plane_ref(ref, self.describe_item(it))
            return True
        if it["kind"] in ("vertex", "origin", "axis"):
            self.say("A point or an axis is not part of the boundary: click an edge or a flat face of the input.", bad=True)
            return True
        if it["kind"] == "plane":
            self.say("A plane is not part of the boundary: click an edge or a flat face of the input.", bad=True)
            return True
        if it["kind"] == "edge":
            if src != "outline":
                self.say("Tubes are picked by a face of each, not by an edge.  Click a flat face of a tube, its round face, or the top of a frame.", bad=True)
                return True
            spec = fc.edge_pick(it["body"], it["edge"])
        else:
            gt = it["face"].geom_type.name
            if src == "outline" and gt != "PLANE":
                self.say("An outline is taken from a flat face or from edges: click a flat face or an edge.", bad=True)
                return True
            if src == "centre" and gt not in ("PLANE", "CYLINDER"):
                self.say("Pick a tube by a flat face of it, by its round face, or pick the top of a frame.", bad=True)
                return True
            spec = fc.face_pick(it["body"], it["face"])
        here = next((q for q in pk["bnd"] if same_pick(q, spec)), None)
        if here is not None:
            pk["bnd"] = [q for q in pk["bnd"] if q is not here]
            self.say(f"Dropped.  {len(pk['bnd'])} picked.")
        else:
            pk["bnd"] = pk["bnd"] + [spec]
            self.say(f"{len(pk['bnd'])} picked.  Click one again to drop it; press Esc when you are done.")
        self.changed(structural=True)
        QTimer.singleShot(0, self.arm)
        return True

    def pick_base_plane(self, name):
        """The Front / Top / Right plane of the assembly picked for the plane (a test calls this; a click on its square does the same)."""
        if self.panel() is None:
            return
        self.toggle_plane_ref({"c": "@", "k": "plane", "r": {"n": name}}, f"The {name} plane of the assembly")

    def ref_of_item(self, it):
        """The assembly-style reference (asm_refs.py) of what was clicked in the Plane step, or None."""
        import asm_model as am
        k = it["kind"]
        if k == "face":
            return fc.face_pick(it["body"], it["face"])
        if k == "edge":
            return fc.edge_pick(it["body"], it["edge"])
        if k == "vertex":
            b = it["body"]
            return {"k": "vertex", "c": b.id, "r": am.vertex_ref(fv.data_of(b).vertices()[it["vi"]], b.solid)}
        if k == "plane":
            sp = it["spec"]
            return {"c": "@", "k": "plane", "r": {"n": sp["n"]} if sp["k"] == "base" else {"id": sp["id"]}}
        if k in ("origin", "axis"):
            return it["ref"]
        return None

    def plane_spec(self, pn):
        """The plane pick of the panel in the form of the tool, made (or turned from an older pick) so that it can be changed."""
        pk = pn["pick"]
        if pk["plane"] is None:
            pk["plane"] = fc.new_ref_plane()
        elif pk["plane"]["k"] != "ref":
            pk["plane"] = fc.as_ref_plane(pk["plane"])
        return pk["plane"]

    def toggle_plane_ref(self, ref, what):
        """A click in the Plane step: the thing becomes one of the references of the plane (up to three, the newest kept); clicked again it is taken away - as in the assembly."""
        pn = self.panel()
        if pn is None:
            return
        spec = self.plane_spec(pn)
        refs = spec["refs"]
        if ref in refs:
            refs.remove(ref)
            self.say(f"Dropped.  {len(refs)} picked.")
        else:
            refs.append(ref)
            spec["refs"] = refs[-3:]
            self.say(f"{what} picked.  Pick more if the type needs them, click one again to drop it; OK when the plane is right.")
        if not spec["refs"]:
            pn["pick"]["plane"] = None
        self.changed(structural=True)
        QTimer.singleShot(0, self.arm)

    # ------------------------------------------------------------------ the left column
    def refresh_all(self, fit=False):
        self.refresh_list()
        self.refresh_input()
        self.refresh_marks()
        self.ribbon.select(self.step, emit=False)
        self.stack.show_key(self.step)
        self.show_panel()
        self.refresh_view(fit=fit)
        self.arm()

    def refresh_input(self):
        src = self.p.get("source")
        if not src and self.wb is not None:
            self.lbl_input.setText("No input yet.  Wire a Part, Assembly or Truss Generator into this block's Source cell, then press Import.")
        elif not src:
            self.lbl_input.setText("No input yet.  In the Input step, press Input... to choose the part, assembly or truss the fence goes on.")
        else:
            n = len(self.scene.bodies) if self.scene is not None else 0
            bad = f"  ({len(self.scene.errors)} could not be built)" if self.scene is not None and self.scene.errors else ""
            self.lbl_input.setText(f"Input: {src['name']} ({src.get('origin', 'assembly')}, {n} part{'s' if n != 1 else ''}){bad}")
            self.lbl_input.setToolTip("\n".join(self.scene.errors) if self.scene is not None else "")
        self.btn_new.setVisible(self.wb is None)
        self.btn_add.setEnabled(src is not None)
        self.btn_del.setEnabled(self.panel() is not None)

    def refresh_list(self):
        self.busy = True
        self.lst.clear()
        for pn in self.p["panels"]:
            built = self.built.get(pn["id"])
            if pn["id"] in self.errors:
                tag = "  - " + self.errors[pn["id"]][:40]
            elif built is None:
                tag = "  - waiting for picks"
            else:
                tag = f"  - {built['mesh']['stats']['pieces']:,} wires"
            it = QListWidgetItem(pn["name"] + tag)
            it.setData(Qt.ItemDataRole.UserRole, pn["id"])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsEditable)
            self.lst.addItem(it)
            if pn["id"] == self.sel:
                self.lst.setCurrentItem(it)
        self.lst.setFixedHeight(min(max(self.lst.count(), 1), 5) * 22 + 8)
        self.busy = False

    def clear_form(self):
        f = self.form
        while f.rowCount():
            f.removeRow(0)

    def pick_text(self, spec):
        if spec["k"] == "base":
            return f"{spec['n']} plane"
        if spec["k"] == "aref":
            try:
                r = next(r for r in self.scene.asm.refs if r["id"] == spec["id"])
                return f"{r['name']} (reference plane)"
            except (StopIteration, AttributeError):
                return "(plane gone)"
        try:
            b = self.scene.body(spec["c"])
            return f"{b.name}: {'edge' if spec['k'] == 'edge' else 'face'}"
        except fc.FenceError:
            return "(gone)"

    def ref_text(self, ref):
        """What an assembly-style reference points at, in words."""
        k, c = ref["k"], ref["c"]
        r = ref.get("r") or {}
        if c == "@":
            if k == "origin":
                return "Origin"
            if "n" in r:
                return f"{r['n']} plane"
            f = next((f for f in getattr(self.scene.asm, "refs", []) if f["id"] == r.get("id")), None) if self.scene is not None else None
            return f"{f['name']} ({'reference plane' if k == 'plane' else 'reference axis'})" if f is not None else "(gone)"
        try:
            n = self.scene.body(c).name
        except fc.FenceError:
            return "(gone)"
        return f"{n}: " + {"face": "face", "edge": "edge", "vertex": "point", "origin": "origin", "plane": "plane", "axis": "axis"}.get(k, k)

    def plane_state(self, spec):
        """(complete, the plane or None, why not) of a plane pick: complete when it has the picks its type asks for (the optional ones aside)."""
        spec = fc.as_ref_plane(spec)
        need = sum(1 for _l, opt in refgeo.SLOTS[fc.ref_type(self.scene, spec)] if not opt)
        if len(spec["refs"]) < need:
            return False, None, ""
        try:
            return True, fc.ref_plane(self.scene, spec), ""
        except fc.FenceError as ex:
            return True, None, str(ex)

    def plane_summary(self, spec):
        """What the plane is, in a line: "Right plane", "Parallel to Right plane, 0.125 in off", "Half way between ... and ..."."""
        spec = fc.as_ref_plane(spec)
        names = [self.ref_text(r) for r in spec["refs"]]
        if not names:
            return ""
        t = fc.ref_type(self.scene, spec)
        a, b = names[0], names[1] if len(names) > 1 else "?"
        if t == "offset":
            d = spec.get("d", "0")
            txt = a if (not self._is_number(d) or abs(fc.num(d)) == 0.0) else f"Parallel to {a}, {disp(d)} {unitctl.length_unit()} off"
        elif t == "angle":
            txt = f"{a} turned {spec.get('ang', '45')} deg about {b}"
        elif t == "parallel":
            txt = f"Parallel to {a}, through {b}"
        elif t == "perp":
            txt = f"Square to {a}" + (f", through {b}" if len(names) > 1 else "")
        elif t == "mid":
            txt = f"Half way between {a} and {b}"
        elif t == "three":
            txt = "Through " + ", ".join(names[:-1]) + (" and " if len(names) > 1 else "") + names[-1]
        else:
            txt = a if len(names) == 1 else f"Through {a} and {b}"
        return txt + (", flipped" if spec.get("flip") else "")

    def plane_text(self, spec):
        """The plane's name for the Plane box of the Boundary step."""
        return self.plane_summary(spec)

    def show_panel(self):
        """Make the panel of the step that is showing again from the data (the buttons of the Input and Output steps stay)."""
        self.busy = True
        self.clear_form()
        self.calc = None
        pn = self.panel()
        form = self.form
        if self.step == "input":
            self.build_input(form)
        elif pn is None:
            form.addRow(QLabel("Add a panel to start." if self.p.get("source") else "Choose the input first."))
        else:
            getattr(self, "build_" + self.step)(form, pn)
        self.busy = False
        self.update_readouts()
        self.refresh_input()
        self.relayout()
        QTimer.singleShot(0, self.relayout)

    def relayout(self):
        """The panel was filled again: have the layouts measure it again (a row added to a form is not always measured before it is drawn)."""
        pg = self.pages.get(self.step)
        if pg is None:
            return
        pg.body.layout().invalidate()
        pg.layout().invalidate()
        pg.layout().activate()
        self.stack.updateGeometry()

    def prompt(self, pn):
        """The line on top of the Plane and Boundary steps: what to do next, or what is done."""
        pk = pn["pick"]
        src = pn["params"].get("src", "outline")
        if self.step == "plane":
            return self.plane_prompt(pn)
        if self.slot != "bnd":
            return PromptBar("Mesh laid.  Click the Boundary box to add to the boundary" if pk["bnd"] else "Click the Boundary box, then click in the view", "", tone="done" if pk["bnd"] else "prompt")
        what = "click edges or flat faces" if src == "outline" else "click a flat face of each tube, its round face, or the top of a frame"
        if not pk["bnd"]:
            return PromptBar(f"Pick the boundary: {what}", "Boundary")
        return PromptBar(f"{len(pk['bnd'])} picked.  Click more to add, one again to drop it; Esc when done", "Boundary", tone="done")

    def slot_boxes(self, form, pn):
        """The Plane and Boundary boxes, as a mate has its boxes: the one waiting for a click is lit."""
        pk = pn["pick"]
        src = pn["params"].get("src", "outline")
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        ptxt = self.plane_text(pk["plane"]) if pk["plane"] else ""
        sp = SlotBox(0, "Plane", ptxt, "click a flat face or a plane square", self.slot == "plane")
        btxt = ""
        if pk["bnd"]:
            btxt = self.pick_text(pk["bnd"][0]) if len(pk["bnd"]) == 1 else f"{len(pk['bnd'])} picked"
        sb = SlotBox(1, "Boundary" if src == "outline" else "Tubes", btxt, "click edges or flat faces" if src == "outline" else "click a flat face of each tube, or a frame's top",
                     self.slot == "bnd")
        if len(pk["bnd"]) > 1:
            sb.frame.setToolTip("\n".join(self.pick_text(q) for q in pk["bnd"]))
        bl.addWidget(sp)
        bl.addWidget(sb)

        def activate(i):
            self.set_step("plane" if i == 0 else "bnd")
            self.say("Click a plane, a flat face, an edge or a point in the view." if i == 0 else "Click an edge or a flat face." if src == "outline"
                     else "Click a flat face of a tube, its round face, or the top of a frame.")

        def clear(i):
            if i == 0:
                pk["plane"] = None
            else:
                pk["bnd"] = []
            self.set_step("plane" if i == 0 else "bnd", refresh=False)
            self.changed(structural=True)
            self.arm()
        sp.picked.connect(activate)
        sb.picked.connect(activate)
        sp.cleared.connect(clear)
        sb.cleared.connect(clear)
        self.slot_widgets = (sp, sb)
        form.addRow(box)

    # ---- the steps' panels
    def pick_config(self, name):
        """The Configuration box of the Input step: the fence is made on the input in this configuration (kept in the project by its id; the picks stay)."""
        src = self.p.get("source")
        if src is None or self.scene is None:
            return
        spec = next(({"id": i, "name": n} for i, n in self.scene.configs if n == name), None)
        if spec is None or spec == src.get("config") and name == self.scene.shown:
            return
        src["config"] = spec
        self.touch()
        if self.path:
            fc.save(self.p, self.path)
            self.dirty = False
        self.load_scene()
        self.say(f"The fence is made on the input in the configuration {self.scene.shown if self.scene is not None else name}.")

    def build_input(self, form):
        src = self.p.get("source")
        if self.scene is not None and len(getattr(self.scene, "configs", [])) > 1:
            self.cfg_box = QComboBox()
            self.cfg_box.addItems([n for _i, n in self.scene.configs])
            self.cfg_box.setCurrentText(self.scene.shown)
            self.cfg_box.setToolTip("Which configuration of the input assembly the fence is made on. It is kept by the configuration's id, so a rename in the input is followed;\n"
                                    "the output assembly has this configuration active.")
            self.cfg_box.activated.connect(lambda i: self.pick_config(self.cfg_box.itemText(i)))
            form.addRow("Configuration", self.cfg_box)
        if self.scene is not None and src:
            for b in self.scene.bodies[:12]:
                form.addRow(QLabel(f"  {b.name}"))
            if len(self.scene.bodies) > 12:
                form.addRow(QLabel(f"  ... and {len(self.scene.bodies) - 12} more"))
            for e in self.scene.errors[:6]:
                lab = QLabel(e)
                lab.setWordWrap(True)
                lab.setStyleSheet(f"color:{K.BAD};")
                form.addRow(lab)

    def plane_prompt(self, pn):
        """The line on top of the Plane step: what to pick next, or what the plane is."""
        pl = pn["pick"]["plane"]
        refs = fc.as_ref_plane(pl)["refs"] if pl else []
        if not refs:
            return PromptBar("Pick the plane: click a plane, a flat face, an edge or a point in the view", "Plane") if self.slot == "plane" else PromptBar("Click a box, then click in the view", "")
        done, ent, _err = self.plane_state(pl)
        if done and ent is not None:
            return PromptBar(self.plane_summary(pl), "Plane - done" if self.slot == "plane" else "", tone="done")
        slots = refgeo.SLOTS[fc.ref_type(self.scene, fc.as_ref_plane(pl))]
        if len(refs) < len(slots):
            return PromptBar(f"Pick {slots[len(refs)][0].lower()}: click a plane, a flat face, an edge or a point in the view", "Plane")
        return PromptBar("Change the picks or the type: the plane cannot be made from these", "Plane")

    @staticmethod
    def slot_hint(label):
        low = label.lower()
        if "point" in low and "edge" in low:
            return "click a point or an edge"
        if "point" in low:
            return "click a point"
        if "edge" in low or "axis" in low:
            return "click an edge or an axis"
        return "click a plane or a flat face"

    def build_plane(self, form, pn):
        """The Plane step: the plane is made the way the assembly makes a reference plane - the picks, the type, a distance or an angle, flip."""
        pk = pn["pick"]
        if self.plane_orig is None or self.plane_orig[0] != pn["id"]:
            self.plane_orig = (pn["id"], copy.deepcopy(pk["plane"]))
        spec = fc.as_ref_plane(pk["plane"]) if pk["plane"] else fc.new_ref_plane()
        refs = spec["refs"]
        t = fc.ref_type(self.scene, spec)
        slots = refgeo.SLOTS[t]
        picking = self.slot == "plane"
        form.addRow(self.plane_prompt(pn))
        if picking:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            ok = QPushButton("✔  OK")
            ok.setToolTip("The plane is right: go on (to the Boundary when it is not picked yet)")
            ok.clicked.connect(self.plane_ok)
            cancel = QPushButton("✖  Cancel")
            cancel.setToolTip("Bring the plane back as it was when you opened this step")
            cancel.clicked.connect(self.plane_cancel)
            h.addWidget(ok)
            h.addWidget(cancel)
            form.addRow(row)
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        boxes = []
        for k in range(max(len(slots), len(refs))):
            used = k < len(slots)
            lab = (slots[k][0] + (" (optional)" if slots[k][1] else "")) if used else "Not used by this type"
            sb = SlotBox(k, lab, self.ref_text(refs[k]) if k < len(refs) else "", self.slot_hint(slots[k][0]) if used else "click it to see, ✕ to drop it", picking and k == len(refs))
            sb.picked.connect(self.plane_box_clicked)
            sb.cleared.connect(self.drop_plane_ref)
            bl.addWidget(sb)
            boxes.append(sb)
        self.slot_widgets = tuple(boxes)
        form.addRow(box)
        lab = QLabel("Type")
        lab.setStyleSheet(f"color:{K.MUTED}; font-size:11px;")
        form.addRow(lab)
        tbox = QWidget()
        tl = QVBoxLayout(tbox)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(3)
        grp = QButtonGroup(tbox)
        for tp, name, needs, tip in refgeo.PLANE_TYPES:
            rb = QRadioButton(name)
            rb.setToolTip(f"{tip}.  Needs: {needs}")
            rb.setChecked(tp == t)
            rb.toggled.connect(lambda on, tp=tp: on and self.set_plane_type(tp))
            grp.addButton(rb)
            tl.addWidget(rb)
        form.addRow(tbox)
        if not spec.get("t"):
            form.addRow(K.note("The type follows what you pick; choose one to fix it."))

        def field(label, key, length):
            shown = disp(spec[key]) if length else str(spec[key])
            e = QLineEdit(shown)
            e.setProperty("key", "plane_" + key)
            e.editingFinished.connect(lambda e=e, shown=shown: self.set_plane_value(key, e.text(), length) if e.text() != shown else None)
            form.addRow(f"{label} ({unitctl.length_unit()})" if length else label, e)
        if t == "offset":
            field("Distance", "d", True)
        if t == "angle":
            field("Angle (deg)", "ang", False)
        cb = QCheckBox()
        cb.setChecked(bool(spec.get("flip")))
        cb.setToolTip("Turns the plane over: the way its normal points, and so the way a distance goes")
        cb.toggled.connect(self.set_plane_flip)
        form.addRow("Flip", cb)
        if refs:
            done, ent, err = self.plane_state(spec)
            if done and ent is None:
                msg = QLabel(err)
                msg.setWordWrap(True)
                msg.setStyleSheet(f"color:{K.BAD};")
                form.addRow(msg)
        form.addRow(K.note("The plane is drawn in the view, as the assembly draws a reference plane; the boundary is taken square onto it."))

    def plane_box_clicked(self, _i):
        """A box of the Plane step was clicked: the view takes the next pick."""
        self.set_step("plane")
        self.say("Click a plane, a flat face, an edge or a point in the view.")

    def drop_plane_ref(self, i):
        pn = self.panel()
        if pn is None or not pn["pick"]["plane"]:
            return
        spec = self.plane_spec(pn)
        if i < len(spec["refs"]):
            del spec["refs"][i]
        if not spec["refs"]:
            pn["pick"]["plane"] = None
        self.say(f"Dropped.  {len(spec['refs'])} picked.")
        self.changed(structural=True)
        self.arm()

    def set_plane_type(self, t):
        pn = self.panel()
        if pn is None or self.busy:
            return
        spec = self.plane_spec(pn)
        if spec.get("t") == t:
            return
        spec["t"] = t
        self.changed(structural=True)

    def set_plane_value(self, key, text, length):
        pn = self.panel()
        if pn is None:
            return
        spec = self.plane_spec(pn)
        t = store(text) if length else str(text).strip()
        if t == "":
            t = "0" if key == "d" else str(spec.get(key))                  # no distance is distance 0; an angle is not emptied
        if t == str(spec.get(key)):
            return
        spec[key] = t
        self.changed(structural=True)

    def set_plane_flip(self, on):
        pn = self.panel()
        if pn is None or self.busy:
            return
        spec = self.plane_spec(pn)
        if bool(spec.get("flip")) == bool(on):
            return
        spec["flip"] = bool(on)
        self.changed(structural=True)

    def plane_ok(self):
        """OK: the plane is right - stop picking and go on to the Boundary when it is not picked yet."""
        pn = self.panel()
        if pn is None:
            return
        pl = pn["pick"]["plane"]
        if not fc.plane_picked(pl):
            self.say("Pick the references first.", bad=True)
            return
        done, ent, err = self.plane_state(pl)
        if ent is None:
            self.say(err or "The plane is not complete yet: pick what the type needs.", bad=True)
            return
        self.slot = None
        self.plane_orig = None                                   # what Cancel brings back from here on is this plane
        if not pn["pick"]["bnd"]:
            self.say("The plane is made.  Now pick the boundary.")
            self.set_step("bnd")
        else:
            self.say("The plane is made.")
            self.show_panel()
            self.arm()

    def plane_cancel(self):
        """Cancel: the plane is brought back as it was when the Plane step was opened."""
        pn = self.panel()
        if pn is None:
            return
        if self.plane_orig is not None and self.plane_orig[0] == pn["id"]:
            pn["pick"]["plane"] = copy.deepcopy(self.plane_orig[1])
        self.slot = None
        self.say("Cancelled: the plane is as it was.")
        self.changed(structural=True)
        self.arm()

    def build_bnd(self, form, pn):
        pk = pn["pick"]
        src = pn["params"].get("src", "outline")
        form.addRow(self.prompt(pn))
        self.slot_boxes(form, pn)
        w = seg([("outline", fc.CHOICE_TEXT["outline"]), ("centre", fc.CHOICE_TEXT["centre"])], src, self.change_src)
        w.setToolTip(dict((k, tip) for k, _l, _d, _t, tip in fc.PARAMS)["src"])
        form.addRow("Boundary from", w)
        if pk["bnd"]:
            lab = QLabel("Picked (click one again in the view to drop it)")
            lab.setStyleSheet(f"color:{K.MUTED};")
            form.addRow(lab)
            for i, spec in enumerate(pk["bnd"]):
                row = QWidget()
                h = QHBoxLayout(row)
                h.setContentsMargins(0, 0, 0, 0)
                t = QLabel(f"{i + 1}.  {self.pick_text(spec)}")
                h.addWidget(t, 1)
                x = QToolButton()
                x.setText("✕")
                x.setToolTip("Drop this pick")
                x.setStyleSheet(f"QToolButton {{ border:none; color:{K.FAINT}; padding:2px 4px; }} QToolButton:hover {{ color:{K.BAD}; }}")
                x.clicked.connect(lambda _c=False, i=i: self.drop_pick(i))
                h.addWidget(x)
                form.addRow(row)
        form.addRow(K.note("Esc stops picking.  An edge or face near the cursor is outlined before you click."))

    def drop_pick(self, i):
        pn = self.panel()
        if pn is None or i >= len(pn["pick"]["bnd"]):
            return
        pn["pick"]["bnd"].pop(i)
        self.say(f"Dropped.  {len(pn['pick']['bnd'])} picked.")
        self.changed(structural=True)

    def build_offset(self, form, pn):
        byk = {k: (k, label, dd, t, tip) for k, label, dd, t, tip in fc.PARAMS + fc.ADVANCED}
        self.param_rows(form, pn, [byk["offset"], byk["side"]])
        pk = pn["pick"]
        src = pn["params"].get("src", "outline")
        if src != "outline" or not pk["bnd"]:
            form.addRow(K.note("The offset moves every edge of the boundary.  Pick edges (Boundary step, Boundary from Outline) to give each edge its own offset."
                               if src == "outline" else "The offset moves the edge of the area between the tubes' middle lines."))
            return
        head = QLabel("Offset of each edge")
        head.setStyleSheet(f"color:{K.INK}; font-weight:700;")
        form.addRow(head)
        form.addRow(K.note("Measured square to the edge, in the plane: a vertical edge moves sideways, a horizontal edge up or down.  Positive goes the way \"Offset goes\" says.  "
                           "Empty: the offset above."))
        try:
            fr = fc.plane_of(self.scene, pk["plane"]) if pk["plane"] else None
        except fc.FenceError:
            fr = None
        g = fc.num(pn["params"].get("offset", "0")) if self._is_number(pn["params"].get("offset", "0")) else 0.0
        for i, spec in enumerate(pk["bnd"]):
            what, way = fc.edge_note(self.scene, fr, spec) if fr is not None else ("", "")
            lab = QLabel(f"{i + 1}.  {self.pick_text(spec)}" + (f"\n{what}" + (f" - moves {way}" if way else "") if what else ""))
            lab.setStyleSheet(f"color:{K.INK};")
            own = fc.own_offset(spec)
            e = QLineEdit(disp(own) if own is not None else "")
            e.setPlaceholderText(f"{disp(g)} (the offset above)")
            e.setToolTip("This edge's own offset, in " + unitctl.length_unit() + ".  Empty: the offset above.")
            e.setProperty("edge", i)
            e.editingFinished.connect(lambda e=e, i=i: self.set_edge_offset(i, e.text()))
            FocusWatch(e, lambda spec=spec: self.view.show_focus(spec), lambda: self.view.show_focus(None))
            form.addRow(lab, e)

    @staticmethod
    def _is_number(text):
        try:
            fc.num(text)
            return True
        except fc.FenceError:
            return False

    def set_edge_offset(self, i, text):
        pn = self.panel()
        if pn is None or i >= len(pn["pick"]["bnd"]):
            return
        spec = pn["pick"]["bnd"][i]
        t = store(text)
        if t == (fc.own_offset(spec) or ""):
            return
        if t == "":
            spec.pop("off", None)
        else:
            spec["off"] = t
        self.changed(structural=False)

    def default_opening(self, pn):
        """(width, height) an empty Opening field stands for, in mm: from the mesh size."""
        try:
            v = fc.numbers(pn["params"])
            w, h = fc.W.openings(v["pattern"], v["mesh"], (None, None))
            return w, h
        except (fc.FenceError, ValueError):
            return 25.0, 25.0

    def build_pattern(self, form, pn):
        byk = {k: (k, label, dd, t, tip) for k, label, dd, t, tip in fc.PARAMS + fc.ADVANCED}
        pat = str(pn["params"].get("pattern", "chicken"))
        self.param_rows(form, pn, [byk["pattern"]])
        if pat == "chicken":
            self.param_rows(form, pn, [byk["mesh"]])
        else:
            dw, dh = self.default_opening(pn)
            have_w = fc.numbers(pn["params"]).get("mesh_w") if self._numbers_ok(pn) else None
            if have_w and not str(pn["params"].get("mesh_h", "")).strip():
                dh = have_w                                         # a width alone makes the opening square: the height shown is that
            tipw = ("Welded mesh: the spacing of the vertical wires, centre to centre." if pat == "welded" else
                    "Chain link: the width of one diamond opening, corner to corner across.")
            tiph = ("Welded mesh: the spacing of the horizontal wires, centre to centre." if pat == "welded" else
                    "Chain link: the height of one diamond opening, corner to corner up and down.")
            self.opening_row(form, pn, "mesh_w", "Opening width", dw, tipw)
            self.opening_row(form, pn, "mesh_h", "Opening height", dh, tiph)
        self.param_rows(form, pn, [byk["wire"], byk["angle"]])
        s4 = K.Section("fence", None, "Advanced", open_=str(pn["params"].get("detail", "no")) != "no" or str(pn["params"].get("twists", "1.5")) != "1.5")
        inner = QWidget()
        from PyQt6.QtWidgets import QFormLayout
        f4 = QFormLayout(inner)
        f4.setContentsMargins(0, 0, 0, 0)
        s4.body.addWidget(inner)
        self.param_rows(f4, pn, fc.ADVANCED)
        form.addRow(s4)
        s5 = K.Section("fence", None, "Calculated")
        inner5 = QWidget()
        self.calc = QFormLayout(inner5)
        self.calc.setContentsMargins(0, 0, 0, 0)
        s5.body.addWidget(inner5)
        form.addRow(s5)

    @staticmethod
    def _numbers_ok(pn):
        try:
            fc.numbers(pn["params"])
            return True
        except fc.FenceError:
            return False

    def opening_row(self, form, pn, key, label, shown, tip):
        """A field for the width or the height of an opening.  Empty in the file means the mesh size stands in; the field shows that number, and only what
        the person types is kept."""
        stored = pn["params"].get(key, "")
        e = QLineEdit(disp(stored) if str(stored).strip() else disp(("%.4f" % float(shown)).rstrip("0").rstrip(".")))
        shown_text = e.text()
        e.setToolTip(tip + "\n" + f"in {unitctl.length_unit()}")
        e.setProperty("key", key)

        def done(e=e, key=key):
            if e.text().strip() == shown_text and not str(pn["params"].get(key, "")).strip():
                return                                              # not changed: it stays the mesh size's
            self.set_param(pn, key, store(e.text()))
        e.editingFinished.connect(done)
        form.addRow(f"{label} ({unitctl.length_unit()})", e)

    def build_output(self, form, pn):
        ow = seg([("with", "Frame and fence"), ("only", "Fence only")], "only" if self.p["output"].get("fence_only") else "with", self.change_output)
        ow.setToolTip("The output is an assembly.  Frame and fence: the input as it is, plus the panels, all in the input's own coordinates.  Fence only: just the panels.")
        form.addRow("Output", ow)
        n_ok = sum(1 for q in self.p["panels"] if self.built.get(q["id"]) is not None)
        form.addRow(QLabel(f"{n_ok} of {len(self.p['panels'])} panel{'s' if len(self.p['panels']) != 1 else ''} laid"))
        self.config_status(form)

    def config_status(self, form):
        """An input with several configurations: for each panel, the configurations it could be made in and, for those it could not, why."""
        if self.scene is None or not self.p.get("source") or not self.p["panels"]:
            return
        try:
            names, shown, res = fc.build_each(self.p, self.scene)
        except Exception:                                                    # noqa: BLE001 - a status line is not worth an error box
            return
        if len(names) < 2:
            return
        head = QLabel(f"The input has {len(names)} configurations")
        head.setStyleSheet(f"color:{K.INK}; font-weight:700;")
        form.addRow(head)
        form.addRow(K.note("Each panel is made on the input in each configuration with the same picks.  The output's table picks the panel's configuration of the same name, "
                           "and a panel that could not be made in one is switched off there."))
        for q in self.p["panels"]:
            per = res.get(q["name"], {})
            bad = [(n, v) for n, v in per.items() if isinstance(v, str)]
            waiting = [n for n, v in per.items() if v is None]
            if waiting and len(waiting) == len(per):
                txt, tone = f"{q['name']}: waiting for its plane and boundary", K.MUTED
            elif bad:
                txt, tone = f"{q['name']}: not in " + "; ".join(f"{n} ({v})" for n, v in bad), K.BAD
            else:
                txt, tone = f"{q['name']}: in all {len(names)}", K.INK
            lab = QLabel(txt)
            lab.setWordWrap(True)
            lab.setStyleSheet(f"color:{tone};")
            form.addRow(lab)

    def change_src(self, v):
        pn = self.panel()
        if pn is None or v == pn["params"].get("src", "outline"):
            return
        pn["params"]["src"] = v
        pn["pick"]["bnd"] = []                                   # what is picked means something else now
        self.slot = "bnd" if self.scene is not None else None
        self.changed(structural=True)
        self.arm()

    def change_output(self, v):
        self.p["output"]["fence_only"] = (v == "only")
        self.touch()

    def set_param(self, pn, k, v):
        if str(pn["params"].get(k)) == str(v):
            return
        pn["params"][k] = v
        self.changed(structural=k in ("pattern", "detail", "mesh", "mesh_w", "mesh_h", "offset", "side"))

    def param_rows(self, form, pn, defs):
        for k, label, _d, t, tip in defs:
            if t.startswith("choice"):
                opts = t.split(":")[1].split("|")
                w = seg([(v, fc.CHOICE_TEXT.get(v, v)) for v in opts], str(pn["params"].get(k)), lambda v, k=k: self.set_param(pn, k, v))
                w.setToolTip(tip)
                form.addRow(label, w)
            else:
                length = t == "length"
                e = QLineEdit(disp(pn["params"].get(k, "0")) if length else str(pn["params"].get(k, "0")))
                e.setToolTip(tip + ("\n" + f"in {unitctl.length_unit()}" if length else ""))
                e.editingFinished.connect(lambda e=e, k=k, length=length: self.set_param(pn, k, store(e.text()) if length else e.text().strip()))
                form.addRow(label + (f" ({unitctl.length_unit()})" if length else ""), e)
                e.setProperty("key", k)

    def update_readouts(self):
        pn = self.panel()
        if pn is None:
            self.err.setText("")
            return
        built = self.built.get(pn["id"])
        if self.calc is not None:
            while self.calc.rowCount():
                self.calc.removeRow(0)
            if built is not None:
                s = built["mesh"]["stats"]
                L, mu, _du, per_kg, _dd = unitctl.mass_units()
                for lab, txt in [("Mesh area", unitctl.area_text(s["area"], 5)), ("Wire in the mesh", unitctl.length_text(s["length"], 5)), ("Wires (pieces)", f"{s['pieces']:,}"),
                                 ("Loose cut ends", f"{s['ends']:,}"), ("Open area", f"{100.0 * s['open']:.1f} %"), ("Mass", f"{s['mass'] * per_kg:.4g} {mu}")]:
                    v = QLabel(txt)
                    v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                    self.calc.addRow(lab, v)
        if built is not None and built["mesh"]["stats"]["pieces"] > fc.MAX_SOLIDS:
            self.err.setStyleSheet(f"color:{K.WARN};")
            self.err.setText(f"{built['mesh']['stats']['pieces']:,} wires: shown here, but the output cannot hold more than {fc.MAX_SOLIDS:,} wires as solids.  Use a larger mesh size.")
            return
        self.err.setStyleSheet(f"color:{K.BAD};")
        self.err.setText(self.errors.get(pn["id"], ""))

    # ------------------------------------------------------------------ the 3D view
    def units_changed(self, *a):
        if getattr(self, "busy", False):
            return
        self.show_panel()

    def refresh_view(self, fit=False):
        if self.view.plotter is None:
            return
        self.view.draw(fit)

    @staticmethod
    def merged_lines(polys):
        return fv.lines_poly(polys)

    # ------------------------------------------------------------------ the output
    def output_assembly(self):
        """The output assembly (dict) and {panel: why it is not in it}."""
        if not self.p.get("source"):
            return None, {"input": "no input assembly yet"}
        return fc.make_output(self.p, self.scene)

    def save_assembly(self, path=None):
        out, errs = self.output_assembly()
        if out is None:
            self.say("Nothing to save yet: " + "; ".join(f"{k}: {v}" for k, v in errs.items()))
            return False
        if not path:
            start = os.path.join(os.path.dirname(self.path) if self.path else "", fc.output_name(self.p) + ".gpa")
            if self.wb is not None:
                path = self.wb.export_file(start)
            else:
                path, _ = QFileDialog.getSaveFileName(self, "Save the output assembly", start, "Assembly (*.gpa)")
            if not path:
                return False
        if not path.lower().endswith(".gpa"):
            path += ".gpa"
        import json

        import fileio
        fileio.write_text(path, json.dumps(out, indent=1))
        self.last_output = path
        self.say(f"Saved {os.path.basename(path)}: {len(out['components'])} part{'s' if len(out['components']) != 1 else ''}, everything inside it." + (
            "  Left out: " + "; ".join(f"{k}: {v}" for k, v in errs.items()) if errs else ""))
        return True


def make_tab(host=None, path=None):
    p = path if path and (path.lower().endswith(".fence") or path.lower().endswith("project.json") or os.path.isfile(os.path.join(path, "project.json"))) else None
    return FenceTab(host, p)
