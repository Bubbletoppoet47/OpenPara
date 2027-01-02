"""
part_flatten.py - the Flat Pattern feature in the part window: its panel, the click that picks the face that stays in place, the bend lines and the
faces that stopped it.  The unfolding itself is flatten.py, the feature's run is Document.run_flatten (pm_model.py).  The methods are attached to
pm_app.MainWindow by install().
"""
import numpy as np
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

import flatten
import pm_model as pm
import unitctl
import viewpick

MARK_COL = (0.90, 0.15, 0.15)            # the faces that are not a plain sheet
BEND_COL = (0.10, 0.20, 0.45)
CONFIG_NAME = "Flat Pattern"
HINT = "Click the face that stays in place, usually the biggest flat face of the sheet."


def waiting(st):
    """True while the feature only waits for its face (that is a hint, not an error)."""
    return pm.FLAT_WAITING in st


def flat_pick_active(self):
    f = self.doc.feature(self.sel) if self.sel else None
    return bool(f is not None and f["kind"] == "flatten" and self.face_pick == f["id"] and self.left.currentIndex() == 1)


def start_flatten(self):
    """Tools > Flat Pattern: add the feature, give the part a 'Flat Pattern' configuration that has it (the 'Default' one keeps the folded part)
    and wait for the click on the face that stays in place."""
    d = self.doc
    if d.solid is None:
        self.say("There is no part to flatten yet: make the sheet-metal part first.")
        return
    self.snapshot()
    f = d.add(pm.new_feature("flatten", face=None, kfactor=str(flatten.K_DEFAULT), bends_on=True))
    try:
        make_configuration(d, f)
    except pm.ModelError as ex:                                      # (the feature is still added: it can be switched on and off by hand)
        self.say(f"Flat Pattern added, but its configuration could not be made: {ex}")
    self.sel, self.sel_face, self.sel_plane, self.sel_edges = f["id"], None, None, []
    self.created_new = f["id"]
    self.face_pick = f["id"]
    self.update_all(fit=False)
    self.left.setCurrentIndex(1)
    self.say(HINT)


def make_configuration(d, f):
    """The feature is suppressed in every configuration but the new 'Flat Pattern' one (a name the user may change later).  An existing
    configuration of that name is reused."""
    key = f"s:{f['id']}"
    d.cfg_add_col(key)
    if CONFIG_NAME not in d.cfg["names"]:
        d.cfg_add(CONFIG_NAME, copy_of=d.cfg["active"] if d.cfg["active"] in d.cfg["names"] else d.cfg["names"][0])
    for name in d.cfg["names"]:
        d.cfg_set_cell(name, key, name != CONFIG_NAME)
    d.cfg_apply(CONFIG_NAME)


def info_text(res):
    """The read-outs of the panel from what the last run found: [(label, text)]."""
    if not res or "thickness" not in res:
        return []
    u = unitctl.length_unit()
    t = lambda v: f"{unitctl.to_disp(v):.4g}"
    rows = [("Thickness", f"{t(res['thickness'])} {u}  (found from the part)")]
    b = res.get("bends") or []
    if b:
        r = sorted({round(x["r_in"], 4) for x in b})
        rad = t(r[0]) if len(r) == 1 else f"{t(r[0])} to {t(r[-1])}"
        rows.append(("Bends", f"{len(b)}, inner radius {rad} {u}"))
    else:
        rows.append(("Bends", "none (the sheet is already flat)"))
    L, W = res["size"]
    rows.append(("Flat size", f"{unitctl.to_disp(L):.2f} x {unitctl.to_disp(W):.2f} {u}"))
    return rows


def flatten_panel(self, form, f):
    d = self.doc
    f.setdefault("kfactor", str(flatten.K_DEFAULT))
    f.setdefault("bends_on", True)
    st = d.status.get(f["id"], "")
    on = self.face_pick == f["id"]
    has = bool(f.get("face"))
    if has and not on:
        text = "Fixed face: picked"
    elif on:
        text = "Click the face that stays in place" if not has else "Click the new fixed face"
    else:
        text = "Fixed face: none yet"
    lab = QLabel(text)
    lab.setStyleSheet("color:#9c6914;" if on else "color:#317652;" if has else "")
    lab.setWordWrap(True)
    form.addRow(lab)
    row = QHBoxLayout()
    b = QPushButton("Stop picking" if on else ("Pick another face" if has else "Pick face"))

    def tog():
        if on:
            self.face_pick = None
        else:
            if has:                                                    # the part is flat now, and the click is on the folded one: take the face back first
                self.snapshot()
                f["face"] = None
                self.face_pick = f["id"]
                self.update_all()
                self.say(HINT)
                return
            self.face_pick = f["id"]
            self.say(HINT)
        self.show_props()
    b.clicked.connect(tog)
    row.addWidget(b)
    w = QWidget()
    w.setLayout(row)
    form.addRow(w)
    e = self.expr_edit(form, "K-factor", f, "kfactor", kind="number")
    e.setToolTip("Where the sheet neither stretches nor shortens in a bend, as a part of the thickness measured from the inside: 0.33 to 0.5 for most sheet metal.\n"
                 "A number or an expression using the Globals.")
    self.check(form, "Show bend lines", f, "bends_on")
    for k, v in info_text(d.ext_out.get(f["id"])):
        form.addRow(k, QLabel(v))


def pick_flat_face(self, x, y):
    """A click while the panel waits for the face: a flat face of the (folded) part becomes the fixed face."""
    f = self.doc.feature(self.sel) if self.sel else None
    r = self.surface_at(x, y)
    solid = self.shown_solid()
    if f is None or r is None or solid is None or self.actor_part is None or not viewpick.same_actor(self.actor_part, r[1]):
        self.say("Click a flat face of the part.")
        return
    face = solid.faces()[int(self.view_cells.cell_data["face"][r[2]])]
    if face.geom_type.name != "PLANE":
        self.say("That face is a bend or curved - pick a flat face of the sheet.")
        return
    self.snapshot()
    f["face"] = self.doc.face_ref(face, solid)
    self.face_pick = None
    self.update_all(fit=True)
    st = self.doc.status.get(f["id"], "")
    if st != "ok":
        self.say(st[7:] if st.startswith("error: ") else st)


def _cells_of(self, solid, ref):
    face = self.doc.resolve_face(ref, solid)
    best = next(i for i, g in enumerate(solid.faces()) if g == face)
    cs = np.where(np.array(self.view_cells.cell_data["face"]) == best)[0]
    return self.view_cells.extract_cells(cs) if len(cs) else None


def draw_flatten(self, pl, pv):
    """Over the part: the bend lines of a flat pattern, and (when the sheet cannot be flattened) the faces that are the reason."""
    import part_refgeo
    d = self.doc
    for f in d.features:
        if f["kind"] != "flatten" or f.get("suppressed"):
            continue
        res = d.ext_out.get(f["id"]) or {}
        st = d.status.get(f["id"], "")
        if st == "ok" and f.get("bends_on", True):
            for b in res.get("bends", []):
                try:
                    pl.add_mesh(pv.Line(tuple(b["line"][0]), tuple(b["line"][1])), color=BEND_COL, line_width=1.6, opacity=0.55, pickable=False,
                                reset_camera=False)
                except Exception:
                    pass
        elif st.startswith("error") and res.get("marks") and self.view_cells is not None:
            solid = self.shown_solid()
            for ref in res["marks"]:
                try:
                    m = _cells_of(self, solid, ref)
                    if m is not None:
                        part_refgeo.add_face_highlight(pl, m, MARK_COL)
                except Exception:
                    pass


def install(cls):
    for fn in (flat_pick_active, start_flatten, flatten_panel, pick_flat_face, draw_flatten):
        setattr(cls, fn.__name__, fn)
