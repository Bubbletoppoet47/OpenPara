"""fence_tab.py - the Fencing window: an input assembly in the 3D view (click its faces and edges), the wire mesh panels laid over it, and the output assembly.

Left: the input, the list of panels and the boxes of the selected panel (Where, Offset, Pattern, Advanced, Calculated) and the Output.  Right: the 3D view of the input with the
picks, the area of the selected panel and the wires.  The engine is fence_core.py; the wire mesh geometry is wiremesh.py."""
import os

import numpy as np
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                             QPushButton, QScrollArea, QSplitter, QVBoxLayout, QWidget)

import fence_core as fc
import ui_kit as K
import unitctl
from mate_slots import PromptBar, SlotBox

try:
    import navview                           # the part window's mouse in a plain pyvista view
except Exception:                            # noqa: BLE001
    navview = None

BODY_COL = (0.80, 0.82, 0.86)
MESH_COL = (0.74, 0.78, 0.84)
MESH_SEL = (0.20, 0.45, 0.95)
PICK_COL = (1.0, 0.45, 0.0)
PLANE_COL = (0.20, 0.45, 0.95)
REGION_COL = (0.05, 0.62, 0.58)
SEG_CSS = (f"QPushButton {{ padding:4px 10px; border:1px solid {K.LINE}; background:white; color:{K.INK}; }}"
           f"QPushButton:checked {{ background:{K.TEAL}; color:white; border-color:{K.TEAL}; font-weight:600; }}"
           f"QPushButton:hover:!checked {{ background:{K.BG}; }}")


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


def section(title, number=None, open_=True, help_text=None):
    s = K.Section("fence", number, title, open_=open_, help_text=help_text)
    inner = QWidget()
    form = QFormLayout(inner)
    form.setContentsMargins(0, 0, 0, 0)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    s.body.addWidget(inner)
    return s, form


def to_poly(V, F):
    import pyvista as pv
    return pv.PolyData(np.asarray(V, float), np.hstack([np.full((len(F), 1), 3), np.asarray(F, np.int64)]).ravel())


def face_mesh(body, face, tol=0.5):
    """(vertices in the assembly's frame, triangles) of one face of a body."""
    v, t = face.tessellate(tol, 0.3)
    if not len(t):
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    return body.to_world(np.array([(p.X, p.Y, p.Z) for p in v], float)), np.array(t, np.int64)


def body_mesh(body):
    """The whole body as triangles (assembly frame) with the index of the face each belongs to (cached)."""
    if getattr(body, "_mesh", None) is None:
        Vs, Fs, ids, off = [], [], [], 0
        for i, f in enumerate(body.solid.faces()):
            V, F = face_mesh(body, f)
            if len(F):
                Vs.append(V)
                Fs.append(F + off)
                ids.append(np.full(len(F), i))
                off += len(V)
        body._mesh = (np.concatenate(Vs), np.concatenate(Fs), np.concatenate(ids)) if Vs else (np.zeros((0, 3)), np.zeros((0, 3), np.int64), np.zeros(0, int))
    return body._mesh


def seg_dist(P, a, b):
    ab = b - a
    t = np.clip(((P - a) @ ab) / max(float(ab @ ab), 1e-12), 0.0, 1.0)
    return np.linalg.norm(P - (a + ab * t[:, None]), axis=1)


class View3D(QWidget):
    """A small 3D view (pyvista); if it cannot start, a label says so.  The mouse is the part window's (navview.py); a left click only picks."""

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.plotter = None
        self.navview = None
        self.nav = None
        try:
            from pyvistaqt import QtInteractor
            self.plotter = QtInteractor(self)
            K.view_background(self.plotter)
            lay.addWidget(self.plotter.interactor, 1)
            if navview is not None:
                try:
                    self.navview = navview.attach(self.plotter)
                    self.nav = self.navview.hook
                except Exception:                                            # noqa: BLE001
                    self.navview = self.nav = None
            row = QHBoxLayout()
            for text, fn in (("Iso", lambda: self.set_view("iso")), ("Top", lambda: self.set_view("xy")), ("Front", lambda: self.set_view("xz")), ("Side", lambda: self.set_view("yz")),
                             ("Fit", lambda: self.set_view("fit"))):
                b = QPushButton(text)
                b.clicked.connect(fn)
                row.addWidget(b)
            self.fade = QCheckBox("Fade the input")
            self.fade.setToolTip("Draws the input assembly faded so that the fence is easier to see")
            row.addWidget(self.fade)
            row.addStretch(1)
            lay.addLayout(row)
        except Exception as ex:                                              # noqa: BLE001
            lay.addWidget(QLabel(f"The 3D view could not start: {ex}"))

    def set_view(self, which):
        if self.plotter is None:
            return
        try:
            {"iso": self.plotter.view_isometric, "xy": self.plotter.view_xy, "xz": self.plotter.view_xz, "yz": self.plotter.view_yz, "fit": self.plotter.reset_camera}[which]()
            self.plotter.render()
        except Exception:                                                    # noqa: BLE001
            pass

    def enable_pick(self, callback):
        if self.plotter is None or self.navview is None:
            return False
        self.navview.pick_click(callback)
        return True

    def disable_pick(self):
        if self.navview is not None:
            self.navview.stop_click()


class FenceTab(QWidget):
    KIND = "fence"

    @property
    def nav(self):
        return getattr(getattr(self, "view", None), "nav", None)

    def __init__(self, host=None, path=None):
        super().__init__()
        self.host = host
        self.path = None
        self.p = fc.new_project("Fence")
        self.scene = None
        self.built = {}                                          # panel id -> what fc.build_panel gave (None while it waits)
        self.errors = {}                                         # panel id -> why it could not be built
        self.sel = None                                          # the selected panel's id
        self.slot = None                                         # "plane" / "bnd": the box that waits for a click in the view
        self.dirty = False
        self.busy = False
        self.wb = None
        self.last_output = None
        self._merged = None
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        sp = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(sp)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(6, 6, 6, 6)
        bar = QHBoxLayout()
        self.btn_new = QPushButton("New project...")
        self.btn_new.setToolTip("Make the fence's own .fence folder first; then choose its input.")
        self.btn_new.clicked.connect(self.new_project)
        self.btn_input = QPushButton("Input...")
        self.btn_input.setToolTip("The assembly the fence goes on: a part, an assembly or a truss that is open in a tab, or a part / assembly file.  A copy is kept in the fence's folder.")
        self.btn_input.clicked.connect(self.input_menu)
        self.btn_save = QPushButton("Save assembly...")
        self.btn_save.setToolTip("Write the output - the input and the fence together (or the fence alone) - as an assembly file, with its parts inside it")
        self.btn_save.clicked.connect(lambda _=False: self.save_assembly())
        for b in (self.btn_new, self.btn_input, self.btn_save):
            bar.addWidget(b)
        bar.addStretch(1)
        ll.addLayout(bar)
        self.lbl_input = QLabel("No input yet")
        self.lbl_input.setWordWrap(True)
        self.lbl_input.setStyleSheet(f"color:{K.MUTED};")
        ll.addWidget(self.lbl_input)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        self.msg.setStyleSheet(f"color:{K.WARN};")
        ll.addWidget(self.msg)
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
        self.lst.setMaximumHeight(110)
        self.lst.currentRowChanged.connect(self.row_changed)
        self.lst.itemChanged.connect(self.item_renamed)
        ll.addWidget(self.lst)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.box = QWidget()
        self.form = QFormLayout(self.box)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.scroll.setWidget(self.box)
        ll.addWidget(self.scroll, 1)
        sp.addWidget(left)
        self.view = View3D()
        sp.addWidget(self.view)
        sp.setSizes([430, 650])
        self.view.fade.toggled.connect(lambda *_: self.refresh_view(fit=False))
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
        fc.save(self.p, path)
        self.path = path
        self.dirty = False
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
        self.dirty = False

    def attach_workbench(self, hook):
        """The tab of a Fencing block in a Workbench project.  `hook` answers source() -> (assembly JSON text, name, origin) of what is wired into the block (or None) and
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
            self.say("Nothing to import yet: wire a Part, an Assembly, a Truss Generator or another Fencing block into this block's Source cell, then press Import.")
            return False
        name = got[1]
        if self.refresh_from_wired():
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
            m.addAction(label, lambda text=text, name=name, origin=origin: self.set_source_text(text, name, origin))
        if opened:
            m.addSeparator()
        m.addAction("A part or assembly file...", self.input_file)
        m.exec(self.btn_input.mapToGlobal(self.btn_input.rect().bottomLeft()))

    def input_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Input of the fence", "", "Part or assembly (*.gpd *.gpa)")
        if path:
            self.set_source_file(path)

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
        self.p["source"] = src
        if not keep_picks:
            for pn in self.p["panels"]:
                pn["pick"] = {"plane": None, "bnd": []}
        if self.p.get("name") in ("Fence", "") or not self.p.get("name"):
            pass
        self.touch()
        if self.path:
            fc.save(self.p, self.path)
            self.dirty = False
        self.load_scene()
        return True

    def load_scene(self):
        """Load the input assembly (without a window) and make every panel again."""
        src = self.p.get("source")
        self.scene, self._merged = None, None
        if src and src.get("asm"):
            try:
                self.scene = fc.Scene(src["asm"])
            except fc.FenceError as ex:
                self.say(str(ex))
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
        self.slot = "plane" if self.scene is not None else None
        self.touch()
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
        self.slot = None
        self.touch()
        self.refresh_all()

    def row_changed(self, row):
        if self.busy or row < 0 or row >= len(self.p["panels"]):
            return
        self.sel = self.p["panels"][row]["id"]
        self.slot = self.first_missing()
        self.show_panel()
        self.refresh_view(fit=False)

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
        return "plane" if not pn["pick"]["plane"] else "bnd" if not pn["pick"]["bnd"] else None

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
        self.refresh_list()
        self.refresh_view(fit=False)

    # ------------------------------------------------------------------ picking in the view
    def arm(self):
        """The view takes clicks while a box of the panel waits for one."""
        if self.slot and self.scene is not None:
            self.view.enable_pick(self.pick_at)
        else:
            self.view.disable_pick()

    def merged(self):
        """All bodies as one mesh with cell data comp (index of the body) and face (index of the face in the body)."""
        if self._merged is None and self.scene is not None and self.scene.bodies:
            Vs, Fs, comp, face, off = [], [], [], [], 0
            for ci, b in enumerate(self.scene.bodies):
                V, F, ids = body_mesh(b)
                if len(F):
                    Vs.append(V)
                    Fs.append(F + off)
                    comp.append(np.full(len(F), ci))
                    face.append(ids)
                    off += len(V)
            if Vs:
                m = to_poly(np.concatenate(Vs), np.concatenate(Fs))
                m.cell_data["comp"], m.cell_data["face"] = np.concatenate(comp), np.concatenate(face)
                self._merged = m
        return self._merged

    def locate(self, pt):
        """(body, face index, face, nearest edge or None) at a point of the surface of the input."""
        m = self.merged()
        if m is None:
            return None
        ci = int(m.find_closest_cell(np.asarray(pt, float)))
        if ci < 0:
            return None
        b = self.scene.bodies[int(m.cell_data["comp"][ci])]
        fi = int(m.cell_data["face"][ci])
        face = b.solid.faces()[fi]
        local = (np.asarray(pt, float) - b.t) @ b.R
        near, dist = None, 1e18
        for e in face.edges():
            q = fc._edge_pts(e)
            d = float(min(seg_dist(local[None, :], q[i], q[i + 1])[0] for i in range(len(q) - 1))) if len(q) > 1 else 1e18
            if d < dist:
                near, dist = e, d
        tol = 0.012 * max(self.scene.size(), 1.0)
        return b, fi, face, (near if dist <= tol else None)

    def pick_at(self, pt):
        """A click at a point of the input's surface (the view calls this; so does a test).  True when it was used."""
        pn = self.panel()
        if pn is None or not self.slot or self.scene is None:
            return False
        hit = self.locate(pt)
        if hit is None:
            return False
        b, _fi, face, edge = hit
        pk = pn["pick"]
        src = pn["params"].get("src", "outline")
        if self.slot == "plane":
            if face.geom_type.name != "PLANE":
                self.say("That face is curved - the plane must be a flat face, or a plane of the assembly.")
                return True
            pk["plane"] = fc.face_pick(b, face)
            self.slot = "bnd" if not pk["bnd"] else None
            self.say("Plane picked." + ("  Now pick the boundary." if not pk["bnd"] else ""))
        else:
            if src == "outline" and edge is not None:
                spec = fc.edge_pick(b, edge)
            elif src == "outline" and face.geom_type.name != "PLANE":
                self.say("An outline is taken from a flat face or from edges.")
                return True
            elif src == "centre" and face.geom_type.name not in ("PLANE", "CYLINDER"):
                self.say("Pick a tube by a flat face of it, by its round face, or pick the top of a frame.")
                return True
            else:
                spec = fc.face_pick(b, face)
            pk["bnd"] = [q for q in pk["bnd"] if q != spec] if spec in pk["bnd"] else pk["bnd"] + [spec]
            self.say(f"{len(pk['bnd'])} picked.  Click one again to remove it.")
        self.changed(structural=True)
        QTimer.singleShot(0, self.arm)
        return True

    def pick_base_plane(self, name):
        pn = self.panel()
        if pn is None:
            return
        pn["pick"]["plane"] = {"k": "base", "n": name}
        self.slot = "bnd" if not pn["pick"]["bnd"] else None
        self.say(f"The {name} plane of the assembly picked." + ("  Now pick the boundary." if not pn["pick"]["bnd"] else ""))
        self.changed(structural=True)

    # ------------------------------------------------------------------ the left column
    def refresh_all(self, fit=False):
        self.refresh_list()
        self.refresh_input()
        self.show_panel()
        self.refresh_view(fit=fit)
        self.arm()

    def refresh_input(self):
        src = self.p.get("source")
        if not src and self.wb is not None:
            self.lbl_input.setText("No input yet.  Wire a Part, Assembly or Truss Generator into this block's Source cell, then press Import.")
        elif not src:
            self.lbl_input.setText("No input yet.  Press Input... to choose the part, assembly or truss the fence goes on.")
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
        self.busy = False

    def clear_form(self):
        while self.form.rowCount():
            self.form.removeRow(0)

    def pick_text(self, spec):
        if spec["k"] == "base":
            return f"{spec['n']} plane"
        try:
            b = self.scene.body(spec["c"])
            return f"{b.name}: {'edge' if spec['k'] == 'edge' else 'face'}"
        except fc.FenceError:
            return "(gone)"

    def show_panel(self):
        self.busy = True
        self.clear_form()
        pn = self.panel()
        self.upd = None
        if pn is None:
            self.form.addRow(QLabel("Add a panel to start." if self.p.get("source") else "Choose the input first."))
            self.busy = False
            self.refresh_input()
            return
        pk = pn["pick"]
        src = pn["params"].get("src", "outline")
        slot = self.slot
        # ---- the prompt
        done = bool(pk["plane"] and pk["bnd"])
        if self.scene is None:
            bar = PromptBar("Choose the input: the assembly this panel goes on", "")
        elif slot == "plane":
            bar = PromptBar("Pick the plane the mesh lies in: click a flat face of the input, or use a plane of the assembly", "1 of 2")
        elif slot == "bnd" and not pk["bnd"]:
            bar = PromptBar("Pick the boundary: click edges or flat faces" if src == "outline" else "Pick the tubes: click a flat face of each one, its round face, or the top of a frame", "2 of 2")
        elif done and slot == "bnd":
            bar = PromptBar("Mesh laid.  Click more to add to the boundary", "", tone="done")
        elif done:
            bar = PromptBar("Mesh laid.  Click a box below to change a pick", "", tone="done")
        else:
            bar = PromptBar("Click the Plane or the Boundary box, then click in the view", "")
        self.form.addRow(bar)
        # ---- 1 Where
        s1, f1 = section("Where", "1")
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        ptxt = self.pick_text(pk["plane"]) if pk["plane"] else ""
        sp = SlotBox(0, "Plane", ptxt, "click a flat face, or choose a plane below", slot == "plane")
        btxt = ""
        if pk["bnd"]:
            btxt = self.pick_text(pk["bnd"][0]) if len(pk["bnd"]) == 1 else f"{len(pk['bnd'])} picked"
        sb = SlotBox(1, "Boundary" if src == "outline" else "Tubes", btxt, "click edges or flat faces" if src == "outline" else "click a flat face of each tube, or a frame's top", slot == "bnd")
        if len(pk["bnd"]) > 1:
            sb.frame.setToolTip("\n".join(self.pick_text(q) for q in pk["bnd"]))
        bl.addWidget(sp)
        bl.addWidget(sb)

        def activate(i):
            self.slot = "plane" if i == 0 else "bnd"
            self.say("Click a flat face of the input." if i == 0 else "Click an edge or a face." if src == "outline" else "Click a flat face of a tube, its round face, or the top of a frame.")
            self.show_panel()
            self.arm()

        def clear(i):
            if i == 0:
                pk["plane"] = None
            else:
                pk["bnd"] = []
            self.slot = "plane" if i == 0 else "bnd"
            self.changed(structural=True)
            self.arm()
        sp.picked.connect(activate)
        sb.picked.connect(activate)
        sp.cleared.connect(clear)
        sb.cleared.connect(clear)
        f1.addRow(box)
        cb = QComboBox()
        cb.addItem("A plane of the assembly...", None)
        for nm in ("Front", "Top", "Right"):
            cb.addItem(f"{nm} plane (through the origin)", nm)
        cb.activated.connect(lambda _i: cb.currentData() and self.pick_base_plane(cb.currentData()))
        K.tame_combo(cb, 22)
        f1.addRow("Or use", cb)
        w = seg([("outline", fc.CHOICE_TEXT["outline"]), ("centre", fc.CHOICE_TEXT["centre"])], src, self.change_src)
        w.setToolTip(dict((k, tip) for k, _l, _d, _t, tip in fc.PARAMS)["src"])
        f1.addRow("Boundary from", w)
        self.form.addRow(s1)
        # ---- 2 Offset, 3 Pattern
        byk = {k: (k, label, dd, t, tip) for k, label, dd, t, tip in fc.PARAMS + fc.ADVANCED}
        s2, f2 = section("Offset", "2")
        self.param_rows(f2, pn, [byk["offset"], byk["side"]])
        self.form.addRow(s2)
        s3, f3 = section("Pattern", "3")
        self.param_rows(f3, pn, [byk["pattern"], byk["mesh"], byk["wire"], byk["angle"]])
        self.form.addRow(s3)
        s4, f4 = section("Advanced", None, open_=str(pn["params"].get("detail", "no")) != "no" or str(pn["params"].get("twists", "1.5")) != "1.5")
        self.param_rows(f4, pn, fc.ADVANCED)
        self.form.addRow(s4)
        s5, f5 = section("Calculated", None)
        self.form.addRow(s5)
        self.calc = f5
        self.err = QLabel("")
        self.err.setWordWrap(True)
        self.form.addRow(self.err)
        # ---- Output
        s6, f6 = section("Output", None)
        ow = seg([("with", "Frame and fence"), ("only", "Fence only")], "only" if self.p["output"].get("fence_only") else "with", self.change_output)
        ow.setToolTip("The output is an assembly.  Frame and fence: the input as it is, plus the panels, all in the input's own coordinates.  Fence only: just the panels.")
        f6.addRow("Output", ow)
        self.form.addRow(s6)
        self.busy = False
        self.update_readouts()
        self.refresh_input()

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
        self.changed(structural=k in ("pattern", "detail"))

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
        if pn is None or not hasattr(self, "calc"):
            return
        while self.calc.rowCount():
            self.calc.removeRow(0)
        built = self.built.get(pn["id"])
        if built is not None:
            s = built["mesh"]["stats"]
            L, mu, _du, per_kg, _dd = unitctl.mass_units()
            for lab, txt in [("Mesh area", unitctl.area_text(s["area"], 5)), ("Wire in the mesh", unitctl.length_text(s["length"], 5)), ("Wires (pieces)", f"{s['pieces']:,}"),
                             ("Loose cut ends", f"{s['ends']:,}"), ("Open area", f"{100.0 * s['open']:.1f} %"), ("Mass", f"{s['mass'] * per_kg:.4g} {mu}")]:
                v = QLabel(txt)
                v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                self.calc.addRow(lab, v)
            if s["pieces"] > fc.MAX_SOLIDS:
                self.err.setStyleSheet(f"color:{K.WARN};")
                self.err.setText(f"{s['pieces']:,} wires: shown here, but the output cannot hold more than {fc.MAX_SOLIDS:,} wires as solids.  Use a larger mesh size.")
                return
        self.err.setStyleSheet(f"color:{K.BAD};")
        self.err.setText(self.errors.get(pn["id"], ""))

    # ------------------------------------------------------------------ the 3D view
    def units_changed(self, *a):
        if getattr(self, "busy", False):
            return
        self.show_panel()

    def refresh_view(self, fit=False):
        pl = self.view.plotter
        if pl is None:
            return
        try:
            import pyvista as pv
            pl.clear()
            sc = self.scene
            if sc is not None:
                fade = self.view.fade.isChecked()
                for b in sc.bodies:
                    V, F, _ids = body_mesh(b)
                    if len(F):
                        pl.add_mesh(to_poly(V, F), color=BODY_COL, opacity=0.3 if fade else 1.0, smooth_shading=False, pickable=True, reset_camera=False)
                self.draw_picks(pl, pv)
                for pn in self.p["panels"]:
                    built = self.built.get(pn["id"])
                    if built is None:
                        continue
                    full = str(pn["params"].get("detail", "no")) == "yes"
                    V, F = fc.picture(built["mesh"], built["frame"], full)
                    if len(V):
                        pl.add_mesh(to_poly(V, F), color=MESH_SEL if pn["id"] == self.sel else MESH_COL, smooth_shading=False, pickable=False, reset_camera=False,
                                    ambient=0.35, diffuse=0.75, specular=0.3, specular_power=25)
                    if pn["id"] == self.sel:
                        lift = 0.0015 * max(sc.size(), 1.0)
                        lines = [built["frame"].xyz(np.vstack([r, r[:1]]), lift) for o, hs in built["region"] for r in [o] + list(hs)]
                        ml = self.merged_lines(lines)
                        if ml is not None:
                            pl.add_mesh(ml, color=REGION_COL, line_width=3, pickable=False, reset_camera=False)
            if fit:
                self.view.set_view("iso")
                pl.reset_camera()
            pl.render()
        except Exception:                                                    # noqa: BLE001
            import traceback
            self.last_view_error = traceback.format_exc()

    @staticmethod
    def merged_lines(polys):
        import pyvista as pv
        pts, cells = [], []
        for p in polys:
            p = np.asarray(p, float)
            if len(p) < 2:
                continue
            cells += [len(p)] + list(range(len(pts), len(pts) + len(p)))
            pts += list(p)
        if not pts:
            return None
        m = pv.PolyData()
        m.points = np.array(pts)
        m.lines = np.array(cells)
        return m

    def draw_picks(self, pl, pv):
        pn = self.panel()
        if pn is None:
            return
        specs = ([pn["pick"]["plane"]] if pn["pick"]["plane"] else []) + list(pn["pick"]["bnd"])
        for i, s in enumerate(specs):
            if s["k"] == "base":
                continue
            col = PLANE_COL if (i == 0 and pn["pick"]["plane"]) else PICK_COL
            try:
                b = self.scene.body(s["c"])
                if s["k"] == "face":
                    V, F = face_mesh(b, fc.find_face(b.solid, s["r"]))
                    if len(F):
                        pl.add_mesh(to_poly(V, F), color=col, smooth_shading=False, pickable=False, reset_camera=False, opacity=0.95)
                else:
                    ml = self.merged_lines([b.to_world(fc._edge_pts(fc.find_edge(b.solid, s["r"])))])
                    if ml is not None:
                        pl.add_mesh(ml, color=col, line_width=5, pickable=False, reset_camera=False)
            except Exception:                                                # noqa: BLE001
                continue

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
