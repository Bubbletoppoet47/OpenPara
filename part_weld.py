"""
part_weld.py - Tools > Weld in the Part window: the feature's panel, the picks that fill it, and the arrows that show where each bead travels.  The bead itself is weld.py, the
feature's run is Document.run_weld (pm_model.py).  The methods are attached to pm_app.MainWindow by install().

The panel follows the UI standard (planning/design/ui-standards/README.md), rules S1 to S8, S10, S12, S13 and S15:
    S1   prompt line with the step, pick boxes, fields, ticks, the error line (the Part tab's own, above), OK / Cancel (the Part tab's shared ones at the top - UIS-5)
    S2   typed numbers with the unit in the label (no sliders); a number, a Global or a formula
    S3   "Reverse direction" is a tick
    S4   the profile and the waveform are dropdowns of names only
    S5   the pick boxes have a cross
    S6   "Auto closed loop" is a tick and is on (the chain of edges that meet in one joint is followed round)
    S7   the Reference is a pick box (an edge, an axis or a plane) with the Reverse tick under it
    S15  the caption stands above the box it belongs to
    S12  colours come from ui_kit
The one place it differs from the sketch panels: OK / Cancel are the Part tab's, and the bead is rebuilt (and shown in the view) as values are typed, like every other feature.

State: self.weld_slot = "edge" | "face1" | "face2" | "split" | "ref": the box the next click in the view goes into.
"""
import math

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication, QButtonGroup, QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

import mate_slots
import pm_model as pm
import ui_kit as K
import unitctl
import view3d
import viewpick
import weld

SLOTS = ("edge", "face1", "face2", "split", "ref")
EDGE_HINT = "click the edge the weld goes along"
FACE_HINT = "picked from the edge"
SPLIT_MODES = (("point", "Point"), ("plane", "Plane"), ("equal", "Equal parts"))
ROUND_NAME = "Round (corner)"


def waiting(st):
    """True while the feature only waits for its edge (that is a hint, not an error)."""
    return pm.WELD_WAITING in st


def busy_start(win):
    """A weld takes seconds to build (the rippled surface is fused into the part): while the part rebuilds, the cursor waits and the status line says so.  -> True when started."""
    if not any(f["kind"] == "weld" and not f.get("suppressed") for f in win.doc.features):
        return False
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    win.say("Building the weld ...")
    QApplication.processEvents()
    return True


def busy_end(started):
    if started:
        QApplication.restoreOverrideCursor()


# ------------------------------------------------------------------------------------------------------------------ the window of the waveform
class WaveWindow(QWidget):
    """The waveform: the side view (the ripple on the dashed nominal surface, the ends tapered when ticked) over the top view (the bead from above with its ripple lines and the
    travel arrow).  Everything is drawn along the travel coordinate u (in pitches), so Reverse direction mirrors the whole window."""
    HEIGHT = 150
    N = 5

    def __init__(self, f, num):
        super().__init__()
        self.f, self.num = f, num
        self.setFixedHeight(self.HEIGHT)
        self.setMinimumWidth(210)

    def values(self):
        f, n = self.f, self.num

        def get(key, dflt):
            try:
                return float(n(f.get(key, dflt)))
            except Exception:                                                  # noqa: BLE001  (half-typed text)
                return float(n(dflt))
        return dict(pitch=max(get("pitch", "2"), 1e-6), bow=get("bow", "0.6"), sharp=get("sharp", "0"), skew=get("skew", "0"), tl=get("taper_len", "3"))

    def paintEvent(self, _e):
        v = self.values()
        f = self.f
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        x0, x1 = 30, w - 12
        L = x1 - x0
        rev = bool(f.get("reverse"))
        name = f.get("wave", "Sine")
        n = self.N
        X = (lambda u: x0 + L * u / n) if not rev else (lambda u: x1 - L * u / n)
        p.fillRect(self.rect(), self.palette().base())
        p.setPen(QPen(QColor(K.LINE), 1))
        p.drawRect(0, 0, w - 1, h - 1)
        small = QFont(self.font())
        small.setPixelSize(9)
        p.setFont(small)
        uu = np.linspace(0, n, 40 * n + 1)
        wv = weld.wave(name, uu, v["sharp"], v["skew"])
        yc, a = 36, 20
        p.setPen(QColor(K.MUTED))
        p.drawText(QRectF(3, yc - 6, 26, 12), Qt.AlignmentFlag.AlignLeft, "side")
        p.setPen(QPen(QColor(K.FAINT), 1, Qt.PenStyle.DashLine))
        p.drawLine(int(x0), int(yc), int(x1), int(yc))
        path = QPainterPath()
        tl = max(v["tl"] / v["pitch"], 1e-6)
        for i, u in enumerate(uu):
            fd = 1.0
            for on, t in ((f.get("taper0", True), u / tl), (f.get("taper1", True), (n - u) / tl)):
                if on:
                    t = min(max(t, 0.0), 1.0)
                    fd *= t * t * (3 - 2 * t)
            pt = QPointF(X(u), yc - a * fd * float(wv[i]))
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        p.setPen(QPen(QColor(K.TEAL), 2))
        p.drawPath(path)
        p.setPen(QColor(K.MUTED))
        p.drawText(QRectF(x0, 60, L / n, 11), Qt.AlignmentFlag.AlignCenter, "pitch")
        p.setPen(QPen(QColor(K.LINE), 1))
        p.drawLine(6, 76, w - 6, 76)
        y0, y1 = 86, 128
        ym = (y0 + y1) / 2
        p.setPen(QColor(K.MUTED))
        p.drawText(QRectF(3, ym - 6, 26, 12), Qt.AlignmentFlag.AlignLeft, "top")
        hp = (y1 - y0) / 2
        body = QPainterPath()
        body.moveTo(QPointF(X(0), ym - hp))
        body.lineTo(QPointF(X(n), ym - hp))
        body.lineTo(QPointF(X(n), ym + hp))
        body.lineTo(QPointF(X(0), ym + hp))
        body.closeSubpath()
        p.setPen(QPen(QColor(K.FAINT), 1))
        p.setBrush(QColor(mate_slots.tint(K.WARN, 0.18)))
        p.drawPath(body)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(K.INK), 1.3))
        crest = float(np.argmax(weld.wave(name, np.linspace(0, 1, 400, endpoint=False), v["sharp"], v["skew"]))) / 400.0
        bp = v["bow"] / v["pitch"]
        for k in range(-1, n + 1):
            pp = QPainterPath()
            started = False
            for xx in np.linspace(-1, 1, 21):
                u = k + crest + bp * xx * xx                                    # the ripple line bows forward at the edges of the bead
                if not 0 <= u <= n:
                    started = False
                    continue
                pt = QPointF(X(u), ym + xx * hp)
                if not started:
                    pp.moveTo(pt)
                    started = True
                else:
                    pp.lineTo(pt)
            p.drawPath(pp)
        ax0, ax1 = (x0 + 4, x1 - 42) if not rev else (x1 - 42, x0 + 4)
        ya = y1 + 11
        p.setPen(QPen(QColor(K.TEAL), 1.6))
        p.drawLine(QPointF(ax0, ya), QPointF(ax1, ya))
        d = 1 if ax1 > ax0 else -1
        p.drawLine(QPointF(ax1, ya), QPointF(ax1 - 5 * d, ya - 3))
        p.drawLine(QPointF(ax1, ya), QPointF(ax1 - 5 * d, ya + 3))
        p.setPen(QColor(K.MUTED))
        p.drawText(QRectF(x1 - 38, ya - 6, 38, 12), Qt.AlignmentFlag.AlignRight, "travel")
        p.end()


# ------------------------------------------------------------------------------------------------------------------ start
def weld_feature(self):
    f = self.doc.feature(self.sel) if self.sel else None
    return f if f is not None and f["kind"] == "weld" else None


def weld_pick_active(self):
    return weld_feature(self) is not None and self.left.currentIndex() == 1 and getattr(self, "weld_slot", "edge") in SLOTS


def start_weld(self):
    """Tools > Weld: add the feature (the edges that are selected go straight in) and wait for the edge."""
    d = self.doc
    if d.solid is None:
        self.say("There is no part to weld yet: make the parts first.")
        return
    self.snapshot()
    f = d.add(pm.new_feature("weld", edges=list(self.sel_edges), auto=True, face1=None, face2=None, split_mode="point", splits=[], equal="2",
                             profile=weld.DEFAULTS["profile"], a=_s(weld.DEFAULTS["a"]), b=_s(weld.DEFAULTS["b"]), wave=weld.DEFAULTS["wave"], pitch=_s(weld.DEFAULTS["pitch"]),
                             depth=_s(weld.DEFAULTS["depth"]), sharp="0", skew="0", bow=_s(weld.DEFAULTS["bow"]), taper0=True, taper1=True, taper_len=_s(weld.DEFAULTS["taper_len"]),
                             refdir=None, reverse=False))
    self.sel, self.sel_face, self.sel_plane, self.sel_edges = f["id"], None, None, []
    self.created_new = f["id"]
    self.weld_slot = "edge"
    self.update_all(fit=False)
    self.left.setCurrentIndex(1)
    self.say(pm.WELD_WAITING[0].upper() + pm.WELD_WAITING[1:] + "." if not f["edges"] else "Set the size and the ripple, then press OK.")


def _s(v):
    return f"{v:g}"


# ------------------------------------------------------------------------------------------------------------------ the panel
def _before(d, f):
    """The part as it is just before the feature."""
    i = d.features.index(f)
    return d.after.get(d.features[i - 1]["id"]) if i > 0 else None


def _face_words(face):
    return {"PLANE": "Flat face", "CYLINDER": "Cylinder face", "CONE": "Cone face", "SPHERE": "Sphere face", "TORUS": "Torus face"}.get(face.geom_type.name, "Curved face")


def joint_of(d, f):
    """(face 1, face 2, angle) of the first picked edge in the part before the feature, or None."""
    before = _before(d, f)
    if before is None or not f.get("edges"):
        return None
    try:
        e = d.resolve_edge(f["edges"][0], before)
        return weld.joint_faces(before, e)
    except Exception:                                                        # noqa: BLE001
        return None


def _caption(text):
    c = QLabel(text)
    c.setWordWrap(True)
    c.setStyleSheet(f"color:{K.MUTED}; font-size:11px;")
    return c


def _heading(text):
    h = QLabel(text)
    h.setStyleSheet(f"color:{K.INK}; font-weight:600; padding-top:6px;")
    return h


def _names(self, form, label, items, cur, on_pick, tip=""):
    """A dropdown of names only (S4)."""
    c = QComboBox()
    c.addItems(items)
    if cur in items:
        c.setCurrentIndex(items.index(cur))
    c.setToolTip(tip)
    c.activated.connect(lambda i: on_pick(items[i]))
    form.addRow(label, c)
    return c


def _slot(self, form, key, label, text, hint, on_clear):
    box = mate_slots.SlotBox(key, label, text, hint, active=getattr(self, "weld_slot", "edge") == key)
    box.picked.connect(lambda _k, k=key: _set_slot(self, k))
    box.cleared.connect(lambda _k: on_clear())
    form.addRow(box)
    return box


def _set_slot(self, key):
    self.weld_slot = key
    self.show_props()
    self.say({"edge": "Click the edge the weld goes along.", "face1": "Click face 1 (the one the width is measured on).", "face2": "Click face 2 (the one the height is measured on).",
              "split": "Click the points (or the flat faces) to split the weld at.", "ref": "Click an edge, an axis or a plane: the beads travel towards it."}[key])


def _tick(self, form, f, key, text, tip, default=False):
    c = QCheckBox(text)
    c.setChecked(bool(f.get(key, default)))
    c.setToolTip(tip)

    def tog(v):
        self.snapshot()
        f[key] = bool(v)
        self.update_all(keep_props=key in ("taper0", "taper1", "reverse"))
        if key in ("taper0", "taper1", "reverse"):
            self.show_props()
    c.toggled.connect(tog)
    form.addRow(c)
    return c


def _drop(self, f, key, value=None):
    self.snapshot()
    f[key] = value
    self.update_all()


def weld_panel(self, form, f):
    d = self.doc
    for k, v in (("auto", True), ("split_mode", "point"), ("splits", []), ("equal", "2"), ("profile", weld.DEFAULTS["profile"]), ("wave", weld.DEFAULTS["wave"]),
                 ("a", "4"), ("b", "4"), ("pitch", "2"), ("depth", "0.5"), ("sharp", "0"), ("skew", "0"), ("bow", "0.6"), ("taper0", True), ("taper1", True), ("taper_len", "3")):
        f.setdefault(k, v)
    slot = getattr(self, "weld_slot", "edge")
    if slot not in SLOTS:
        slot = self.weld_slot = "edge"
    res = d.ext_out.get(f["id"]) or {}
    st = d.status.get(f["id"], "")
    has_edge = bool(f["edges"])
    round_ = res.get("kind") == "round"
    joint = joint_of(d, f) if has_edge else None

    # ---- the prompt line (S1)
    if not has_edge:
        prompt, step = "Click the edge the weld goes along", "1 of 3"
    elif st.startswith("error") and not waiting(st):
        prompt, step = "Change the size or the edge", "2 of 3"
    else:
        prompt, step = "Set the size and the ripple, then press OK", "3 of 3"
    form.addRow(mate_slots.PromptBar(prompt, step))

    # ---- path
    form.addRow(_heading("Path"))
    n = len(f["edges"])
    _slot(self, form, "edge", "Edge", f"{n} edge{'s' if n != 1 else ''}" if n else "", EDGE_HINT, lambda: _drop(self, f, "edges", []))
    _tick(self, form, f, "auto", "Auto closed loop", "The edges that meet in one joint are followed round (a ring on a post, the four sides of a tube). Off: only the edges you click.", True)
    t1 = _face_words(joint[0]) if joint else ""
    t2 = _face_words(joint[1]) if joint else ""
    _slot(self, form, "face1", "Face 1", (_face_words_ref(d, f, "face1") or t1) if (f.get("face1") or joint) else "", FACE_HINT, lambda: _drop(self, f, "face1", None))
    _slot(self, form, "face2", "Face 2", (_face_words_ref(d, f, "face2") or t2) if (f.get("face2") or joint) else "", FACE_HINT, lambda: _drop(self, f, "face2", None))
    phi = res.get("phi") or ((joint[2], joint[2]) if joint else None)
    if phi:
        lo, hi = phi
        ang = f"{lo:.0f}°" if abs(hi - lo) < 1.0 else f"{lo:.0f}° to {hi:.0f}°"
        form.addRow(_caption(f"Angle between the faces: {ang}" + ("  -  past 180° the weld is a round" if lo > 178 else "")))

    # ---- split
    form.addRow(_heading("Split"))
    seg = QWidget()
    h = QHBoxLayout(seg)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(0)
    grp = QButtonGroup(seg)
    grp.setExclusive(True)
    for i, (key, text) in enumerate(SPLIT_MODES):
        b = QPushButton(text)
        b.setCheckable(True)
        b.setChecked(f["split_mode"] == key)
        b.setToolTip({"point": "Split the weld at points you click", "plane": "Split the weld where a plane or a flat face crosses it",
                      "equal": "Split each chain into equal parts"}[key])
        b.clicked.connect(lambda _c=False, k=key: _set_split_mode(self, f, k))
        grp.addButton(b)
        h.addWidget(b)
    form.addRow(seg)
    if f["split_mode"] == "equal":
        self.expr_edit(form, "Parts", f, "equal", kind="number", live_on=False)
    else:
        items = [it for it in f["splits"] if (it.get("k") == "plane") == (f["split_mode"] == "plane")]
        text = f"{len(items)} picked" if items else ""
        _slot(self, form, "split", "Splits", text, "click points" if f["split_mode"] == "point" else "click flat faces", lambda: _drop_splits(self, f))
    if res.get("segments"):
        per = res["length"] / res["segments"]
        form.addRow(_caption(f"{res['segments']} run{'s' if res['segments'] != 1 else ''}, about {unitctl.to_disp(per):.1f} {unitctl.length_unit()} each"))

    # ---- size
    form.addRow(_heading("Size"))
    profiles = [ROUND_NAME] if round_ else list(weld.PROFILES)
    c = _names(self, form, "Nominal profile", profiles, ROUND_NAME if round_ else f["profile"], lambda name: _set(self, f, "profile", name),
               "The section of the bead before the ripple is added." if not round_ else "Past 180 degrees the weld takes the corner's material and rounds it (no ripple).")
    c.setEnabled(not round_)
    self.expr_edit(form, "Width, on face 1 (mm)", f, "a", kind="length", live_on=False)
    self.expr_edit(form, "Height, on face 2 (mm)", f, "b", kind="length", live_on=False)

    # ---- waveform (a round has none)
    if not round_:
        form.addRow(_heading("Ripple"))
        _names(self, form, "Waveform", weld.WAVE_NAMES, f["wave"], lambda name: _set(self, f, "wave", name), "The shape of one ripple, seen along the bead.")
        form.addRow(WaveWindow(f, d.num))
        self.expr_edit(form, "Pitch (mm)", f, "pitch", kind="length", live_on=False)
        self.expr_edit(form, "Depth (mm)", f, "depth", kind="length", live_on=False).setToolTip("From the bottom of a ripple to its top.")
        self.expr_edit(form, "Sharpness (%)", f, "sharp", kind="number", live_on=False).setToolTip("0 keeps the waveform as drawn; more squeezes the flanks so only the crests stay tall.")
        self.expr_edit(form, "Skew (%)", f, "skew", kind="number", live_on=False).setToolTip("Moves the crest later (positive) or earlier (negative) inside one pitch.")
        self.expr_edit(form, "Ripple bow (mm)", f, "bow", kind="length", live_on=False).setToolTip("How far the middle of a ripple line trails behind its ends: the ripple lines are arcs.")
        _tick(self, form, f, "taper0", "Taper start", "The ripple grows from nothing at the start of each run.", True)
        _tick(self, form, f, "taper1", "Taper end", "The ripple dies away at the end of each run.", True)
        self.expr_edit(form, "Taper length (mm)", f, "taper_len", kind="length", live_on=False)

    # ---- direction
    form.addRow(_heading("Direction"))
    rd = f.get("refdir")
    _slot(self, form, "ref", "Reference", _ref_words(d, rd), "an edge, axis or plane", lambda: _drop(self, f, "refdir", None))
    _tick(self, form, f, "reverse", "Reverse direction", "The beads travel the other way. The default is the direction of the edge (or towards the Reference).")

    # ---- result
    form.addRow(_heading("Result"))
    name = QLineEdit(f["name"])
    name.setToolTip("The name in the feature tree")

    def renamed():
        t = name.text().strip()
        if t and t != f["name"]:
            self.snapshot()
            f["name"] = t
            self.refresh_tree()
    name.editingFinished.connect(renamed)
    form.addRow("Name", name)


def _face_words_ref(d, f, key):
    """What the picked face is, in words ('' when it cannot be found)."""
    if not f.get(key):
        return ""
    before = _before(d, f)
    try:
        return _face_words(d.resolve_face(f[key], before))
    except Exception:                                                        # noqa: BLE001
        return "a face (not found)"


def _ref_words(d, rd):
    if not rd:
        return ""
    if rd["k"] == "edge":
        return "An edge"
    if rd["k"] == "axis":
        return (d.feature(rd["ref"]) or {"name": "an axis"})["name"]
    sp = rd["spec"]
    return sp["base"] + " plane" if "base" in sp else (d.feature(sp["ref"]) or {"name": "a plane"})["name"] if "ref" in sp else "A flat face"


def _set(self, f, key, value):
    self.snapshot()
    f[key] = value
    self.update_all(keep_props=True)
    self.show_props()


def _set_split_mode(self, f, key):
    if f["split_mode"] == key:
        return
    self.snapshot()
    f["split_mode"] = key
    self.weld_slot = "split" if key != "equal" else "edge"
    self.update_all()


def _drop_splits(self, f):
    self.snapshot()
    plane = f["split_mode"] == "plane"
    f["splits"] = [it for it in f["splits"] if (it.get("k") == "plane") != plane]
    self.update_all()


# ------------------------------------------------------------------------------------------------------------------ picks
def pick_weld(self, x, y, shift=False):
    """A click in the view while the weld's panel is open: it goes into the box that waits (self.weld_slot)."""
    f = weld_feature(self)
    solid = self.shown_solid()
    if f is None or solid is None:
        return
    slot = getattr(self, "weld_slot", "edge")
    d = self.doc
    if slot == "edge":
        ei = self.pick_edge(x, y, view3d.pick_px("edge"))
        if ei is None or self.pick_solid() is None:
            self.say("Click an edge of the joint.")
            return
        ref = d.edge_ref(self.pick_solid().edges()[ei], self.pick_solid())
        keep = [q for q in f["edges"] if not self.same_edge(q, ref)]
        self.snapshot()
        f["edges"] = keep if len(keep) < len(f["edges"]) else keep + [ref]
        self.update_all(keep_props=True)
        self.show_props()
        st = d.status.get(f["id"], "")
        self.say((st[7:] if st.startswith("error: ") and not waiting(st) else "Set the size and the ripple, then press OK.") if f["edges"] else "Click an edge of the joint.")
        return
    if slot in ("face1", "face2", "split", "ref"):
        if slot == "split" and f["split_mode"] == "point":
            v = self.vertex_at(x, y, view3d.pick_px("general"))
            if v is None:
                self.say("Click a corner of the part.")
                return
            self.snapshot()
            f["splits"] = f["splits"] + [{"k": "vertex", "r": d.vertex_ref(tuple(v[1].center()), solid)}]
            self.update_all()
            return
        if slot == "ref":
            ei = self.pick_edge(x, y, view3d.pick_px("edge"))
            if ei is not None and self.pick_solid() is not None:
                self.snapshot()
                f["refdir"] = {"k": "edge", "r": d.edge_ref(self.pick_solid().edges()[ei], self.pick_solid())}
                self.weld_slot = "edge"
                self.update_all()
                return
        r = self.surface_at(x, y)
        if r is None:
            self.say("Click a face.")
            return
        pos, actor, cid = r
        for fid, a in getattr(self, "actor_refs", {}).items():                      # a reference plane or axis drawn in the view
            if viewpick.same_actor(a, actor):
                g = d.feature(fid)
                if slot == "ref" and g["kind"] == "refaxis":
                    self.snapshot()
                    f["refdir"] = {"k": "axis", "ref": fid}
                elif slot == "ref" and g["kind"] == "refplane":
                    self.snapshot()
                    f["refdir"] = {"k": "plane", "spec": {"ref": fid}}
                elif slot == "split" and g["kind"] == "refplane":
                    self.snapshot()
                    f["splits"] = f["splits"] + [{"k": "plane", "spec": {"ref": fid}}]
                elif slot == "split" and g["kind"] == "refpoint":
                    self.snapshot()
                    f["splits"] = f["splits"] + [{"k": "refpoint", "ref": fid}]
                else:
                    self.say("That cannot go here.")
                    return
                if slot == "ref":
                    self.weld_slot = "edge"
                self.update_all()
                return
        if self.actor_part is None or not viewpick.same_actor(self.actor_part, actor):
            return
        face = solid.faces()[int(self.view_cells.cell_data["face"][cid])]
        if slot in ("face1", "face2"):
            self.snapshot()
            f[slot] = d.face_ref(face, solid)
            self.weld_slot = "edge"
            self.update_all()
            return
        if face.geom_type.name != "PLANE":
            self.say("Click a flat face.")
            return
        self.snapshot()
        ref = d.face_ref(face, solid)
        if slot == "split":
            f["splits"] = f["splits"] + [{"k": "plane", "spec": {"face": ref}}]
        else:
            f["refdir"] = {"k": "plane", "spec": {"face": ref}}
            self.weld_slot = "edge"
        self.update_all()


def weld_pick_tree(self, kind, key):
    """A click on a base plane in the small tree, while the split or the reference waits for one."""
    f = weld_feature(self)
    if f is None or getattr(self, "weld_slot", "edge") not in ("split", "ref"):
        return False
    if kind == "plane":
        spec = {"base": key}
    elif kind == "feature" and (self.doc.feature(key) or {}).get("kind") == "refplane":
        spec = {"ref": key}
    else:
        return False
    self.snapshot()
    if self.weld_slot == "split":
        f["splits"] = f["splits"] + [{"k": "plane", "spec": spec}]
    else:
        f["refdir"] = {"k": "plane", "spec": spec}
        self.weld_slot = "edge"
    self.update_all()
    return True


# ------------------------------------------------------------------------------------------------------------------ the view
ARROW_COL = (0.05, 0.50, 0.52)


def draw_weld(self, pl, pv):
    """Over the part, while a weld's panel is open: an arrow along each bead showing where it travels."""
    f = weld_feature(self)
    d = self.doc
    if f is None or f.get("suppressed") or d.status.get(f["id"]) != "ok":
        return
    res = d.ext_out.get(f["id"]) or {}
    for a in res.get("arrows", []):
        try:
            pl.add_mesh(pv.Arrow(start=tuple(a[0]), direction=tuple(a[1]), scale=float(a[2]), tip_length=0.35, tip_radius=0.12, shaft_radius=0.04), color=ARROW_COL,
                        pickable=False, reset_camera=False)
        except Exception:                                                    # noqa: BLE001
            pass


def install(cls):
    for fn in (weld_pick_active, start_weld, weld_panel, pick_weld, weld_pick_tree, draw_weld):
        setattr(cls, fn.__name__, fn)
