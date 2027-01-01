"""fence_tab.py - the Fencing Generator window: an input assembly in the 3D view and the wire mesh panels laid over it.

A ribbon across the top has the three steps in the order they are done - Plane, Boundary, Pattern (the offset of the mesh from the boundary is a fold-out of the Pattern step) - and the
step that is lit has its panel on the left.  Above it is the list of panels (one piece of mesh each; a fence can have several).  Right: the 3D view of the input as the Part and Assembly
windows show it (fence_view.py), with a Show menu (planes, fade the input), the hover outline of what a click would take, the selector, the view cube and the axes; F fits the view.
The Plane and Boundary steps pick in the view the way a mate does: a labelled box for each pick, and a red line when a click cannot be used.

The input is not chosen here: the window is the tab of a Fencing Generator block in a Workbench project and takes the assembly wired into the block's Source cell (attach_workbench,
refresh_from_wired).  The output is the block's too: the input as it is plus the panels, one assembly (fence_core.make_output).  The engine is fence_core.py; the wire mesh geometry
is wiremesh.py."""
import copy
import math
import os

import numpy as np
from PyQt6.QtCore import QObject, Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                             QRadioButton, QScrollArea, QSplitter, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

import fence_core as fc
import fence_icons
import fence_view as fv
import refgeo
import ui_kit as K
import unitctl
from mate_slots import SlotBox

BODY_COL = (0.80, 0.82, 0.86)
MESH_COL, MESH_SEL, PICK_COL, PLANE_COL, REGION_COL = fv.MESH_COL, fv.MESH_SEL, fv.PICK_COL, fv.PLANE_PICK_COL, fv.REGION_COL
to_poly, seg_dist = fv.to_poly, fv.seg_dist
SEG_CSS = (f"QPushButton {{ padding:4px 10px; border:1px solid {K.LINE}; background:white; color:{K.INK}; }}"
           f"QPushButton:checked {{ background:{K.TEAL}; color:white; border-color:{K.TEAL}; font-weight:600; }}"
           f"QPushButton:hover:!checked {{ background:{K.BG}; }}")
# the steps of the ribbon: key, name, what it is for (the tooltip of the button; the step's own page has no text of it)
STEPS = [("plane", "Plane", "The plane the mesh lies in, made the way the assembly makes a reference plane."),
         ("bnd", "Boundary", "The edges, flat faces or tubes that mark the edge of the mesh."),
         ("pattern", "Pattern", "Chicken wire, welded mesh or chain link: the size of an opening and the wire; and how far the mesh stops short of the boundary (Offset).")]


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
    def plotter(self):
        """The 3D view (the main window's Zoom to Fit, F, is enabled by it)."""
        return getattr(getattr(self, "view", None), "plotter", None)

    def zoom_fit(self):
        """Zoom to Fit (F): the input fills the 3D view."""
        self.view.zoom_fit()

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
        self.step = "plane"                                      # the step of the ribbon that is showing
        self.slot = None                                         # "plane" / "bnd": the box that waits for a click in the view
        self.plane_orig = None                                   # (panel id, the plane pick as it was when the Plane step was opened): what Cancel brings back
        self.dirty = False
        self.busy = False
        self.wb = None
        self.last_output = None
        self.calc = None
        self.last_view_error = None
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 4)
        root.setSpacing(4)
        # ---- the top bar: what this is, and the configuration of the input the fence is made on (shown when the input has more than one)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.lbl_cfg = QLabel("Configuration")
        self.cfg = QComboBox()
        self.cfg.setToolTip("Which configuration of the input assembly the fence is made on.  It is kept by the configuration's id, so a rename in the input is followed;\n"
                            "the output assembly has this configuration active.")
        self.cfg.setMinimumWidth(110)
        self.cfg.activated.connect(lambda i: self.pick_config(self.cfg.itemText(i)))
        for w_ in (K.kind_chip("Fence", "#2f6fed"), self.lbl_cfg, self.cfg):
            bar.addWidget(w_)
        bar.addStretch(1)
        root.addLayout(bar)
        # ---- the ribbon
        self.ribbon = K.StepRibbon()
        for i, (key, name, tip) in enumerate(STEPS, 1):
            self.ribbon.add(key, name, fence_icons.icon(key), tip, i)
        self.ribbon.picked.connect(self.step_clicked)
        root.addWidget(self.ribbon)
        self.empty = K.EmptyState("No input yet", "")
        self.outer = QStackedWidget()                            # the guidance while there is no input, the working view once there is one
        self.outer.addWidget(self.empty)
        root.addWidget(self.outer, 1)
        sp = self.split = QSplitter(Qt.Orientation.Horizontal)
        self.outer.addWidget(sp)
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
        self.msg = QLabel("")                                    # a click that could not be used, or an input that could not be read: red, and only while there is something to say
        self.msg.setWordWrap(True)
        self.msg.setStyleSheet(f"color:{K.BAD};")
        self.msg.setVisible(False)
        ll.addWidget(self.msg)
        self.err = QLabel("")
        self.err.setWordWrap(True)
        self.err.setStyleSheet(f"color:{K.BAD};")
        ll.addWidget(self.err)
        # ---- the panel of the step
        self.pages = {}
        self.stack = K.StepStack()
        for i, (key, name, tip) in enumerate(STEPS, 1):
            pg = K.StepPage(name, i)                            # the step's name only: what it is for is the ribbon button's tooltip
            self.pages[key] = pg
            self.stack.add_page(key, pg)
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

    # ------------------------------------------------------------------ the file
    def title(self):
        if self.path:
            return os.path.splitext(os.path.basename(self.path.rstrip("/\\")))[0]
        return self.p.get("name") or "Fence"

    def is_dirty(self):
        return self.dirty

    def say(self, text):
        """The red line under the panel list: a click that could not be used, an input that could not be read.  Nothing else is said there (say("") takes it away)."""
        self.msg.setText(text)
        self.msg.setVisible(bool(text))

    def touch(self):
        self.dirty = True

    def save_copy(self):
        """Save As in a Workbench block: a copy of the fence goes into a .fence folder the person picks; the block keeps its own fence and this tab stays on it."""
        path, _ = QFileDialog.getSaveFileName(self, "Save a copy of the fence (a folder; the block stays as it is)", self.p["name"] + ".fence", "Fence project (*.fence)")
        if not path:
            return False
        if not path.lower().endswith(".fence"):
            path += ".fence"
        fc.save(self.p, path)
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
        """The tab of a Fencing Generator block in a Workbench project.  `hook` answers source() -> (assembly JSON text, name, origin) of what is wired into the block's Source cell (or None).
        The input is taken from there by itself, here, with nothing to press; the first panel is made with it."""
        self.wb = hook
        self.refresh_from_wired()
        self.refresh_input()

    def refresh_from_wired(self):
        """Read the input again from what is wired into the block (picks that still find their faces are kept); a fence with no panel yet gets its first one.  -> True when the input changed."""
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
                self.after_input()                                           # (the same input: a window with no panel still gets its first)
                return False
            self.set_source(src, keep_picks=True)
        except fc.FenceError as ex:
            self.say(str(ex))
            return False
        self.after_input()
        return True

    # ------------------------------------------------------------------ the input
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
        """The input is in: with no panel yet, a first one is made and waits for its plane (so on to the Plane step)."""
        if ok and self.scene is not None and not self.p["panels"]:
            self.add_panel()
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
        self.set_step("plane", refresh=False)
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
        t = it.text().strip()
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
            return "plane"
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
            self.show_panel()
            self.arm()

    def marks(self):
        """{step: (mark, why)} of the ribbon: a thin green line round a step that is done (Plane and Boundary picked, the Pattern laid as a panel) and a red one round the Pattern when the
        panel cannot be made (why is its reason, for the tooltip)."""
        pn = self.panel()
        if pn is None or self.scene is None:
            return {k: (None, "") for k, _n, _t in STEPS}
        bad = self.errors.get(pn["id"], "")
        laid = self.built.get(pn["id"]) is not None
        return {"plane": ("check" if fc.plane_picked(pn["pick"]["plane"]) else None, ""),
                "bnd": ("check" if pn["pick"]["bnd"] else None, ""),
                "pattern": ("check" if laid else "ask" if bad else None, bad)}

    def refresh_marks(self):
        pn = self.panel()
        for key, (mark, why) in self.marks().items():
            self.ribbon.set_mark(key, mark)
            tip = dict((k, t) for k, _n, t in STEPS)[key]
            self.ribbon.button(key).setToolTip(tip + (f"\n{why}" if why else ""))
        for key in ("plane", "bnd"):
            self.ribbon.set_step_enabled(key, self.scene is not None and pn is not None)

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
                self.say("That cannot be used for the plane.")
                return True
            self.toggle_plane_ref(ref)
            return True
        if it["kind"] in ("vertex", "origin", "axis"):
            self.say("A point or an axis is not part of the boundary: click an edge or a flat face of the input.")
            return True
        if it["kind"] == "plane":
            self.say("A plane is not part of the boundary: click an edge or a flat face of the input.")
            return True
        if it["kind"] == "edge":
            if src != "outline":
                self.say("Tubes are picked by a face of each, not by an edge.  Click a flat face of a tube, its round face, or the top of a frame.")
                return True
            spec = fc.edge_pick(it["body"], it["edge"])
        else:
            gt = it["face"].geom_type.name
            if src == "outline" and gt != "PLANE":
                self.say("An outline is taken from a flat face or from edges: click a flat face or an edge.")
                return True
            if src == "centre" and gt not in ("PLANE", "CYLINDER"):
                self.say("Pick a tube by a flat face of it, by its round face, or pick the top of a frame.")
                return True
            spec = fc.face_pick(it["body"], it["face"])
        here = next((q for q in pk["bnd"] if same_pick(q, spec)), None)
        if here is not None:
            pk["bnd"] = [q for q in pk["bnd"] if q is not here]
        else:
            pk["bnd"] = pk["bnd"] + [spec]
        self.changed(structural=True)
        QTimer.singleShot(0, self.arm)
        return True

    def pick_base_plane(self, name):
        """The Front / Top / Right plane of the assembly picked for the plane (a test calls this; a click on its square does the same)."""
        if self.panel() is None:
            return
        self.toggle_plane_ref({"c": "@", "k": "plane", "r": {"n": name}})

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

    def toggle_plane_ref(self, ref):
        """A click in the Plane step: the thing becomes one of the references of the plane (up to three, the newest kept); clicked again it is taken away - as in the assembly."""
        pn = self.panel()
        if pn is None:
            return
        spec = self.plane_spec(pn)
        refs = spec["refs"]
        if ref in refs:
            refs.remove(ref)
        else:
            refs.append(ref)
            spec["refs"] = refs[-3:]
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
        """What depends on the input: the guidance page while there is none (the ribbon and the working view while there is), the configuration box, the panel buttons."""
        src = self.p.get("source")
        have = src is not None and self.scene is not None
        self.outer.setCurrentWidget(self.split if have else self.empty)
        self.ribbon.setVisible(have)
        if self.wb is not None:
            self.empty.set_text("No input yet", "The input comes from the block wired into this block's Source cell: a Part, an Assembly or a Truss Generator.  Wire one in, then open this block again (or update the project).")
        else:
            self.empty.set_text("No input yet", "A fence takes its input from the block wired into the Source cell of a Fencing Generator block in the Workbench.")
        names = [n for _i, n in self.scene.configs] if self.scene is not None else []
        self.cfg.blockSignals(True)
        self.cfg.clear()
        self.cfg.addItems(names)
        if self.scene is not None and self.scene.shown in names:
            self.cfg.setCurrentText(self.scene.shown)
        self.cfg.blockSignals(False)
        for w_ in (self.lbl_cfg, self.cfg):
            w_.setVisible(len(names) > 1)                        # one configuration: nothing to choose, so it is not shown
        self.btn_add.setEnabled(have)
        self.btn_del.setEnabled(self.panel() is not None)

    def refresh_list(self):
        """One row for each panel, its name and nothing else (how it stands is on the ribbon's marks and the Pattern step)."""
        self.busy = True
        self.lst.clear()
        for pn in self.p["panels"]:
            it = QListWidgetItem(pn["name"])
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
        """Make the panel of the step that is showing again from the data."""
        self.busy = True
        self.clear_form()
        self.calc = None
        pn = self.panel()
        form = self.form
        if pn is None:
            form.addRow(QLabel("Add a panel to start."))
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
        """The Configuration box at the top: the fence is made on the input in this configuration (kept in the project by its id; the picks stay)."""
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

    def plane_box_clicked(self, _i):
        """A box of the Plane step was clicked: the view takes the next pick."""
        self.set_step("plane")

    def drop_plane_ref(self, i):
        pn = self.panel()
        if pn is None or not pn["pick"]["plane"]:
            return
        spec = self.plane_spec(pn)
        if i < len(spec["refs"]):
            del spec["refs"][i]
        if not spec["refs"]:
            pn["pick"]["plane"] = None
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
            self.say("Pick the references first.")
            return
        done, ent, err = self.plane_state(pl)
        if ent is None:
            self.say(err or "The plane is not complete yet: pick what the type needs.")
            return
        self.slot = None
        self.plane_orig = None                                   # what Cancel brings back from here on is this plane
        if not pn["pick"]["bnd"]:
            self.set_step("bnd")
        else:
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
        self.changed(structural=True)
        self.arm()

    def build_bnd(self, form, pn):
        pk = pn["pick"]
        src = pn["params"].get("src", "outline")
        self.slot_boxes(form, pn)
        w = seg([("outline", fc.CHOICE_TEXT["outline"]), ("centre", fc.CHOICE_TEXT["centre"])], src, self.change_src)
        w.setToolTip(dict((k, tip) for k, _l, _d, _t, tip in fc.PARAMS)["src"])
        form.addRow("Boundary from", w)
        if pk["bnd"]:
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

    def drop_pick(self, i):
        pn = self.panel()
        if pn is None or i >= len(pn["pick"]["bnd"]):
            return
        pn["pick"]["bnd"].pop(i)
        self.changed(structural=True)

    def build_offset(self, form, pn):
        """The Offset fold-out of the Pattern step: how far the edge of the mesh is from the boundary, as a whole and (when edges are picked) for each edge."""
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
        used = (str(pn["params"].get("offset", "0")).strip() not in ("", "0") or str(pn["params"].get("side", "in")) != "in"
                or any(fc.own_offset(q) is not None for q in pn["pick"]["bnd"]))
        s3 = K.Section("fence", None, "Offset", open_=used)                  # closed until an offset is in use
        inner3 = QWidget()
        f3 = QFormLayout(inner3)
        f3.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)          # a long label sits over its field: the panel never needs a sideways scroll bar
        f3.setContentsMargins(0, 0, 0, 0)
        s3.body.addWidget(inner3)
        self.build_offset(f3, pn)
        form.addRow(s3)
        s4 = K.Section("fence", None, "Advanced", open_=str(pn["params"].get("detail", "no")) != "no" or str(pn["params"].get("twists", "1.5")) != "1.5")
        inner = QWidget()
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
        self.config_status(form)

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

    def config_status(self, form):
        """An input with several configurations: a fold-out under the Pattern step that says, for each panel, the configurations it could be made in and, for those it could not, why.
        It is worked out when the fold-out is opened (each panel is made in each configuration)."""
        if self.scene is None or not self.p.get("source") or not self.p["panels"] or len(self.scene.configs) < 2:
            return
        sec = K.Section("fence", None, "Configurations", open_=False)
        inner = QWidget()
        lay = QFormLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        sec.body.addWidget(inner)
        form.addRow(sec)
        done = []

        def fill(on=True):
            if not on or done:
                return
            done.append(1)
            try:
                names, _shown, res = fc.build_each(self.p, self.scene)
            except Exception:                                                # noqa: BLE001 - a status is not worth an error box
                return
            lay.addRow(K.note(f"The input has {len(names)} configurations.  Each panel is made on the input in each with the same picks.  The output's table picks the panel's configuration "
                              "of the same name, and a panel that could not be made in one is switched off there."))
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
                lay.addRow(lab)
        sec.toggle.toggled.connect(fill)
        self.config_fill = fill
        if sec.is_open():
            fill()

    def change_src(self, v):
        pn = self.panel()
        if pn is None or v == pn["params"].get("src", "outline"):
            return
        pn["params"]["src"] = v
        pn["pick"]["bnd"] = []                                   # what is picked means something else now
        self.slot = "bnd" if self.scene is not None else None
        self.changed(structural=True)
        self.arm()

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

    def scene_errors(self):
        """The parts of the input that could not be built, in a few lines (the fence goes on what could)."""
        errs = list(self.scene.errors) if self.scene is not None else []
        return "\n".join(errs[:3] + ([f"... and {len(errs) - 3} more"] if len(errs) > 3 else []))

    def update_readouts(self):
        pn = self.panel()
        if pn is None:
            self.err.setStyleSheet(f"color:{K.BAD};")
            self.err.setText(self.scene_errors())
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
        self.err.setText("\n".join(t for t in (self.scene_errors(), self.errors.get(pn["id"], "")) if t))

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

def make_tab(host=None, path=None):
    p = path if path and (path.lower().endswith(".fence") or path.lower().endswith("project.json") or os.path.isfile(os.path.join(path, "project.json"))) else None
    return FenceTab(host, p)
