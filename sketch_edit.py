"""
sketch_edit.py - sketching directly in the 3D view (SolidWorks style), on top of the constraint solver (sketcher_core.Model).

The sketch lives on a plane (origin o, axes x, y, normal z) and is drawn as real 3D lines on a second VTK layer on top of the part, so it
follows the camera by itself: orbit, pan and zoom while sketching and it stays on its plane.  A mouse click is turned into plane
coordinates by shooting a ray through the pixel and cutting it with the plane.

The sketch itself is a sketcher_core.Model (points, lines, circles, arcs, constraints, dimensions); the geometry of every tool is in
sk_tools.py.  Drawing snaps to existing points (re-using them, so shapes are joined) and to lines / circles (a coincident relation is
added), and lines that are almost horizontal or vertical get that relation.  Colours: blue = still has freedom, green = fully defined,
red = conflicting relations, orange = selected, grey = construction.
"""
import copy
import math

import numpy as np
from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QInputDialog, QLineEdit,
                             QLabel, QMessageBox, QVBoxLayout)

import sk_dimlines
import sketch_ext
import sketch_rel as sr
import sk_tools as sk
import suggest
import settings
import unitctl
import sketcher_core as sc
import sketcher_offset as skoff
import sketch_conv
import sketch_offset_panel
import sketch_text_panel

try:
    import pyvista as pv
    from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper, vtkRenderer
except Exception:                                           # the editor then stays inactive (the window says why)
    pv = None
try:
    from vtkmodules.vtkRenderingCore import vtkBillboardTextActor3D
except Exception:
    vtkBillboardTextActor3D = None

COL_FREE, COL_FIXED, COL_BAD = (0.05, 0.30, 0.85), (0.10, 0.60, 0.20), (0.85, 0.10, 0.10)
COL_SEL, COL_CONSTR, COL_PREVIEW, COL_TAG = (1.0, 0.45, 0.0), (0.50, 0.55, 0.70), (0.45, 0.55, 0.75), (0.10, 0.10, 0.10)
COL_ORIGIN = (0.80, 0.15, 0.55)
COL_MOTION = (1.0, 0.55, 0.0)             # Show free motion: points that can still move, and their arrows
COL_EXT = (0.55, 0.25, 0.75)              # points / lines that follow geometry of another sketch (sketch_ext.py)
AX_U, AX_V = (0.85, 0.15, 0.15), (0.15, 0.65, 0.15)
EDGE_ON_COS = 0.12          # the snap / pick / label distances are File > Settings

CONSTRAINTS = ("horizontal", "vertical", "parallel", "perpendicular", "collinear", "coincident", "concentric", "tangent", "equal", "fixed",
               "midpoint")
DIMS = tuple(sc.DIMENSIONS)
SCALE_DIMS = ("dim_h", "dim_v", "dim_len", "dim_rad", "dim_dia", "dim_off")      # the dimensions that can set the scale of a part (an angle cannot)


def disp(v, c_or_type=None):
    """A value of a sketch for the screen: a length in the current unit, an angle as it is."""
    t = c_or_type["type"] if isinstance(c_or_type, dict) else c_or_type
    return float(v) if t == "dim_ang" else unitctl.to_disp(float(v))


def fmt(v):
    v = round(float(v), 4)
    return str(int(v)) if v == int(v) else str(v)


# ---------------------------------------------------------------------------------------------------- dialogs (module functions: tests replace them)
LAST_EXPRS = []            # after ask_form: per numeric field, the formula in mm / degrees when a name was typed, else None


def ask_form(parent, title, fields, checks=(), evaluator=None, names=None):
    """fields [(label, default)], checks [(label, default)] -> ([floats], [bools]) or None.
    With an evaluator(text, label) -> (number shown in the current unit, formula in mm or None) a field is a text box that takes
    a number, a global name or a formula (Width/2); the formulas typed are left in LAST_EXPRS."""
    d = QDialog(parent)
    d.setWindowTitle(title)
    lay = QVBoxLayout(d)
    form = QFormLayout()
    lay.addLayout(form)
    spins = []
    for label, val in fields:
        if evaluator is not None:
            s = QLineEdit(unitctl.num(val, 8) if isinstance(val, (int, float)) else str(val))
            if names is not None:
                suggest.attach(s, names)
        else:
            s = QDoubleSpinBox()
            s.setRange(-1e9, 1e9)
            s.setDecimals(6)
            s.setValue(val)
        form.addRow(label, s)
        spins.append(s)
    boxes = []
    for label, val in checks:
        c = QCheckBox(label)
        c.setChecked(val)
        lay.addWidget(c)
        boxes.append(c)
    bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    bb.rejected.connect(d.reject)
    lay.addWidget(bb)
    result = {}

    def accept():
        if evaluator is None:
            result["v"] = ([s.value() for s in spins], [None] * len(spins))
            d.accept()
            return
        vals, exprs = [], []
        for (label, _), s in zip(fields, spins):
            try:
                v, e = evaluator(s.text(), label)
            except ValueError as ex:
                QMessageBox.warning(d, title, f"{label}: {ex}")
                return
            vals.append(v)
            exprs.append(e)
        result["v"] = (vals, exprs)
        d.accept()
    bb.accepted.connect(accept)
    if d.exec() != QDialog.DialogCode.Accepted:
        return None
    LAST_EXPRS[:] = result["v"][1]
    return result["v"][0], [c.isChecked() for c in boxes]


def ask_angle(parent, acute, obtuse, default, preview=None):
    """Which angle is meant when two lines cross: 'acute' / 'obtuse' (None = cancelled).  preview(kind) lights the sector on the sketch."""
    d = QDialog(parent)
    d.setWindowTitle("Which angle?")
    lay = QVBoxLayout(d)
    lay.addWidget(QLabel("The two lines make two different angles.  Which one do you mean?"))
    from PyQt6.QtWidgets import QRadioButton
    ra = QRadioButton(f"Acute angle  (less than 90°):   {acute:.4g}°")
    ro = QRadioButton(f"Obtuse angle  (more than 90°):   {obtuse:.4g}°")
    (ra if default == "acute" else ro).setChecked(True)
    lay.addWidget(ra)
    lay.addWidget(ro)
    if preview is not None:
        ra.toggled.connect(lambda on: on and preview("acute"))
        ro.toggled.connect(lambda on: on and preview("obtuse"))
        preview("acute" if ra.isChecked() else "obtuse")
    bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    bb.accepted.connect(d.accept)
    bb.rejected.connect(d.reject)
    lay.addWidget(bb)
    if d.exec() != QDialog.DialogCode.Accepted:
        return None
    return "acute" if ra.isChecked() else "obtuse"


def ask_dim(parent, title, text, symbols, names=None, driven=None, default_name=""):
    """A number, a symbol name or an expression (e.g. Width/2) -> text or None.  `names` (a function) feeds the suggestion list.
    driven: a dict {"driven": False} adds the check box 'Driven (measure only)' (assembly sketch); it is filled with the answer.  When it is
    ticked the box holds the dimension's name instead of a value (default_name), because a driven dimension only measures."""
    d = QDialog(parent)
    d.setWindowTitle(title)
    lay = QVBoxLayout(d)
    head = QLabel("Value, symbol or equation  (a new name makes a symbol; globals such as Width can be used):\n"
                  + ("Existing: " + ", ".join(symbols) if symbols else ""))
    lay.addWidget(head)
    e = QLineEdit(text)
    if names is not None:
        suggest.attach(e, names)
    lay.addWidget(e)
    if driven is not None:
        cb = QCheckBox("Driven (measure only: it does not constrain the sketch)")
        cb.setToolTip("A driven dimension shows what the geometry measures. It never adds a constraint, so it cannot make the sketch redundant or conflicting.")
        lay.addWidget(cb)
        keep = {"value": text}

        def flip(on):
            if on:
                keep["value"] = e.text()
                head.setText("Name of the driven dimension (its value is measured from the geometry):")
                e.setText(default_name)
            else:
                head.setText("Value, symbol or equation  (a new name makes a symbol; globals such as Width can be used):")
                e.setText(keep["value"])
            e.selectAll()
        cb.toggled.connect(flip)
    bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    bb.accepted.connect(d.accept)
    bb.rejected.connect(d.reject)
    lay.addWidget(bb)
    e.selectAll()
    if d.exec() != QDialog.DialogCode.Accepted:
        return None
    if driven is not None:
        driven["driven"] = cb.isChecked()
    return e.text().strip()


def ask_yes(parent, title, text):
    return QMessageBox.question(parent, title, text) == QMessageBox.StandardButton.Yes


# ---------------------------------------------------------------------------------------------------- which picks complete a relation
make_constraint = sr.make_constraint          # the rules are in sketch_rel.py (the side panel of Add Relation / Dimension uses them too)


# ---------------------------------------------------------------------------------------------------- the drawing tools: clicks needed and the geometry builder
DRAW = {                                   # name: (clicks, builder(model, specs, editor), prompts)
    "midline": (2, lambda m, p, e: sk.add_midpoint_line(m, p[0], p[1]), ["Click the middle", "Click an end"]),
    "rect_corner": (2, lambda m, p, e: sk.add_rect_corner(m, p[0], p[1]), ["First corner", "Opposite corner"]),
    "rect_center": (2, lambda m, p, e: sk.add_rect_center(m, p[0], p[1]), ["Centre", "A corner"]),
    "rect_3pt": (3, lambda m, p, e: sk.add_rect_3pt(m, p[0], p[1], p[2]), ["Corner", "Next corner (sets the angle)", "A point that sets the width"]),
    "rect_3pt_center": (3, lambda m, p, e: sk.add_rect_3pt_center(m, p[0], p[1], p[2]),
                        ["Centre", "Middle of one side (sets the angle)", "A point that sets the half width"]),
    "parallelogram": (3, lambda m, p, e: sk.add_parallelogram(m, p[0], p[1], p[2]), ["First corner", "Second corner", "Third corner"]),
    "circle": (2, lambda m, p, e: sk.add_circle(m, p[0], p[1]), ["Centre", "A point on the circle"]),
    "circle_3pt": (3, lambda m, p, e: sk.add_circle_3pt(m, p[0], p[1], p[2]), ["First point on the circle", "Second point", "Third point"]),
    "arc_center": (3, lambda m, p, e: sk.add_arc_center(m, p[0], p[1], p[2], e.arc_cw()), ["Centre", "Start point",
                                                                                      "End point (move round the centre to pick the direction)"]),
    "arc_3pt": (3, lambda m, p, e: sk.add_arc_3pt(m, p[0], p[1], p[2]), ["Start point", "End point", "A point on the arc"]),
    "arc_tangent": (2, None, ["Click the end of a line or arc to continue from", "End point of the arc"]),
    "slot_straight": (3, lambda m, p, e: sk.add_slot_straight(m, p[0], p[1], p[2]), ["First end centre", "Second end centre", "A point that sets the width"]),
    "slot_center": (3, lambda m, p, e: sk.add_slot_center(m, p[0], p[1], p[2]), ["Centre", "An end centre", "A point that sets the width"]),
    "slot_arc_center": (4, lambda m, p, e: sk.add_slot_arc_center(m, p[0], p[1], p[2], p[3]),
                        ["Arc centre", "Start (centre of the slot end)", "End (centre of the slot end)", "A point that sets the width"]),
    "slot_arc_3pt": (4, lambda m, p, e: sk.add_slot_arc_3pt(m, p[0], p[1], p[2], p[3]),
                     ["Start (slot end centre)", "End (slot end centre)", "A point on the centre arc", "A point that sets the width"]),
    "polygon": (2, lambda m, p, e: sk.add_polygon(m, p[0], p[1], e.poly_n), ["Centre", "A corner (sets size and rotation)"]),
    "point": (1, lambda m, p, e: sk.pid(m, p[0]), ["Click where the point goes"]),
}
CHAIN = {"line": False, "centerline": True}
EDIT = ("trim", "fillet", "mirror", "convert")
PANEL_TOOLS = ("relation", "dimension", "pierce") + CONSTRAINTS + DIMS      # the tools of the Add Relation / Dimension panel ("relation" / "dimension": no type chosen yet)
ALL_TOOLS = ("select", "box_select", "pattern", "offset", "text") + tuple(CHAIN) + tuple(DRAW) + ("spline",) + EDIT + CONSTRAINTS + DIMS


def wrap_pi(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


class SketchEditor(sketch_offset_panel.OffsetPanel, sketch_text_panel.TextPanel):
    def __init__(self, app):
        self.app = app
        self.pl = app.plotter
        self.sk_id = None
        self.tool = "select"
        self.pending = []                 # point specs already clicked for the shape being drawn
        self.cursor = None                # (u, v) under the mouse (snapped), or None
        self.snapped = None               # "pt" / "on" / None
        self.sel = []                     # selected keys: ("pt", id) ("ln", id) ("ci", id) ("ar", id) ("con", id)
        self.picks = []                   # picks of the relation / dimension tool in progress
        self.panel = None                 # the Add Relation / Dimension side panel while it is open (see open_panel)
        self.pat = None                   # the Linear / Circular Sketch Pattern side panel while it is open (see open_pattern)
        self.off = None                   # the Offset Entities side panel while it is open (sketch_offset_panel.py)
        self.tx = None                    # the Text side panel while it is open (sketch_text_panel.py)
        self.txd = None                   # a drag of a text (its letters or its round handle) that is going on
        self.tx_mem = {}                  # what the next new text starts from (font, size ...)
        self.tx_ui = None                 # the widgets of the Text panel
        self.off_mem = {}                 # what the Offset panel was last set to (distance, ticks): the next one starts from it
        self.last_error = ""              # why the last apply() made nothing (the panel shows it)
        self.last_note = ""               # a warning about what the last apply() made (conflicting, redundant)
        self.press_px = None
        self.box = None                   # selection box being dragged on empty space
        self.press_first = False
        self.drag = None                  # [point id, moved?]
        self.tdrag = None                 # a dimension label being dragged
        self.hl = set()                   # entities lit up because a row of the dimension / relation table is selected
        self.angle_prev = None            # (s1, s2, constraint refs) of the sector shown while the angle dialog is open
        self.tag_len = {}                 # dimension id -> characters of its label
        self.choose = None                # several crossings of a pierce: {"rec": point id, "hits": [world points]} (click one)
        self.host = None                  # tangent arc: the line / arc it continues
        self.poly_n = 6
        self.fillet_r = 5.0
        self.axis_wait = False
        self.arc_acc, self.arc_last = 0.0, None
        self.tags = []                    # (u, v, con id) positions of the dimension labels
        self.ren = None
        self.actors = []                  # the dynamic layer: cursor, rubber band, selection box (changes with every mouse move)
        self.geo_actors = []              # the geometry layer: axes, lines, points (changes when the sketch or the selection changes)
        self.dim_actors = {}              # dimension id -> its actors (so dragging one label rebuilds only that dimension)
        self._sink = None
        self.size_fn = self.default_size  # (W, H) of the view in device pixels (tests replace it)

    @property
    def active(self):
        return self.sk_id is not None

    @property
    def m(self):
        return self.app.doc.models.get(self.sk_id) if self.sk_id else None

    @property
    def rep(self):
        return self.app.doc.reports.get(self.sk_id)

    # ------------------------------------------------------------------ the sketch and its plane
    def sketch(self):
        return self.app.doc.feature(self.sk_id) if self.sk_id else None

    def plane(self):
        p = self.app.doc.planes.get(self.sk_id)
        if p is None:
            return None
        return (np.array(tuple(p.origin)), np.array(tuple(p.x_dir)), np.array(tuple(p.y_dir)), np.array(tuple(p.z_dir)))

    def world_bounds(self):
        """(xmin, xmax, ymin, ymax, zmin, zmax) of everything drawn in the open sketch, in the part's coordinates; None for an empty sketch."""
        m, pl = self.m, self.plane()
        if m is None or pl is None:
            return None
        pts = [np.array([p], float) for i, p in m.pts.items() if i != 0]                 # point 0 is the sketch origin, always there
        for key in sk.all_keys(m):
            try:
                pts.append(sk.polyline(m, key, 48))
            except Exception:
                pass
        if not pts:
            return None
        uv = np.vstack([np.asarray(p, float).reshape(-1, 2) for p in pts])
        w = self.to_world(uv)
        lo, hi = w.min(axis=0), w.max(axis=0)
        return (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2])

    def default_size(self):
        r = self.pl.devicePixelRatioF()
        return max(1.0, self.pl.width() * r), max(1.0, self.pl.height() * r)

    def begin(self, sk_id):
        self.sk_id = sk_id
        self.reset_tool("select")
        self.sel = []
        self.normal_to()

    def end(self):
        try:
            self.prune_ext()
        except Exception:
            pass
        self.choose = None
        self.panel = None
        self.pat = None
        self.off = None
        self.tx, self.txd, self.tx_ui = None, None, None
        self.angle_prev = None
        self.sk_id, self.pending, self.cursor, self.sel, self.picks = None, [], None, [], []
        self.box = None
        self.hide_band()
        self.clear_actors()
        try:
            self.pl.camera.ParallelProjectionOff()
        except Exception:
            pass
        self.pl.render()

    def reset_tool(self, name):
        self.tool, self.pending, self.picks, self.host, self.axis_wait = name, [], [], None, False
        self.arc_acc, self.arc_last = 0.0, None
        if self.panel is not None and name not in PANEL_TOOLS:         # any other tool ends the Add Relation / Dimension panel
            self.close_panel()
        if self.pat is not None and name != "pattern":                 # ... and the Sketch Pattern panel
            self.close_pattern()
        if self.off is not None and name != "offset":                  # ... and the Offset Entities panel
            self.close_offset()
        if self.tx is not None and name != "text":                     # ... and the Text panel (the text is as it was)
            self.close_text()

    # ------------------------------------------------------------------ camera maths
    def matrix(self):
        W, H = self.size_fn()
        m = self.pl.camera.GetCompositeProjectionTransformMatrix(W / H, -1, 1)
        return np.array([[m.GetElement(i, j) for j in range(4)] for i in range(4)]), W, H

    def to_screen(self, P):
        """World points (N, 3) -> device pixels (N, 2), origin at the bottom left."""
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

    def to_plane(self, px, py):
        """Plane coordinates (u, v) under a pixel, or None when the plane is seen edge-on."""
        pl = self.plane()
        if pl is None:
            return None
        o, xd, yd, zd = pl
        p0, d = self.ray(px, py)
        den = float(zd @ d)
        if abs(den) < 1e-12 * max(1.0, float(np.linalg.norm(d))):
            return None
        P = p0 + d * (float((o - p0) @ zd) / den)
        return float((P - o) @ xd), float((P - o) @ yd)

    def to_world(self, uv):
        o, xd, yd, _ = self.plane()
        uv = np.atleast_2d(np.asarray(uv, float))
        return o + uv[:, :1] * xd + uv[:, 1:2] * yd

    def screen_of(self, uv):
        return self.to_screen(self.to_world(uv))

    def edge_on(self):
        pl = self.plane()
        if pl is None:
            return True
        cam = self.pl.camera
        d = np.array(cam.GetFocalPoint()) - np.array(cam.GetPosition())
        return abs(float(pl[3] @ d)) / max(float(np.linalg.norm(d)), 1e-12) < EDGE_ON_COS

    def normal_to(self):
        """Turn the view to look straight at the sketch plane (from the side the normal points to), orthographic, centred on the part."""
        pl = self.plane()
        if pl is None:
            return
        o, xd, yd, zd = pl
        c, size = o.copy(), 60.0
        solid = self.app.doc.solid
        if solid is not None:
            b = solid.bounding_box()
            ctr = np.array([(b.min.X + b.max.X) / 2, (b.min.Y + b.max.Y) / 2, (b.min.Z + b.max.Z) / 2])
            c = o + float((ctr - o) @ xd) * xd + float((ctr - o) @ yd) * yd
            size = max(b.size.X, b.size.Y, b.size.Z, 20.0)
        cam = self.pl.camera
        cam.ParallelProjectionOn()
        cam.SetFocalPoint(*c)
        cam.SetPosition(*(c + zd * size * 4))
        cam.SetViewUp(*yd)
        cam.SetParallelScale(0.75 * size)
        self.pl.renderer.reset_camera_clipping_range()
        self.redraw()

    # ------------------------------------------------------------------ picking and snapping
    def keys(self, m=None):
        m = m or self.m
        return sk.all_keys(m) if m is not None else []

    def poly_screen(self, key):
        return self.screen_of(sk.polyline(self.m, key, 48))

    @staticmethod
    def seg_dist(s, px, py):
        """Smallest distance from the pixel to the polyline s, and the point on it (pixel)."""
        a, b = s[:-1], s[1:]
        ab = b - a
        P = np.array([px, py])
        t = np.clip(np.einsum("ij,ij->i", P - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-12), 0, 1)
        q = a + ab * t[:, None]
        d = np.linalg.norm(q - P, axis=1)
        i = int(np.argmin(d))
        return float(d[i]), i, float(t[i])

    def pick_point(self, px, py, px_tol):
        m = self.m
        ids = [i for i in m.pts]
        if not ids:
            return None
        scr = self.screen_of(np.array([m.pts[i] for i in ids]))
        d = np.linalg.norm(scr - np.array([px, py]), axis=1)
        j = int(np.argmin(d))
        return ids[j] if d[j] <= px_tol else None

    def pick_tag(self, px, py):
        """The dimension whose label is under the pixel: the whole text box counts, not only its anchor point."""
        if not self.tags:
            return None
        r = self.pl.devicePixelRatioF()
        scr = self.screen_of(np.array([(u, v) for u, v, _ in self.tags]))
        best, bd = None, 1e18
        for (u, v, cid), (sx, sy) in zip(self.tags, scr):
            w = self.tag_len.get(cid, 8) * 9.5 * r * settings.get("text_pt") / 14.0
            x0, x1, y0, y1 = sx + 2 * r, sx + 10 * r + w, sy + 2 * r, sy + 28 * r * settings.get("text_pt") / 14.0        # the text sits up and right of its anchor
            if x0 <= px <= x1 and y0 <= py <= y1:
                d = math.hypot(px - (x0 + x1) / 2, py - (y0 + y1) / 2)
                if d < bd:
                    best, bd = cid, d
        if best is not None:
            return best
        d = np.linalg.norm(scr - np.array([px, py]), axis=1)
        j = int(np.argmin(d))
        return self.tags[j][2] if d[j] <= settings.get("label_px") * r else None

    def pick(self, px, py, kinds=None):
        """The entity under the pixel: points first, then the closest line / arc / circle.  -> ("pt", id) ... or None."""
        m = self.m
        if m is None:
            return None
        r = self.pl.devicePixelRatioF()
        if kinds is None or "pt" in kinds:
            p = self.pick_point(px, py, settings.get("pick_px") * r)
            if p is not None:
                return ("pt", p)
        best, bd = None, settings.get("pick_px") * r
        for key in self.keys():
            if kinds is not None and key[0] not in kinds:
                continue
            try:
                d = self.seg_dist(self.poly_screen(key), px, py)[0]
            except Exception:
                continue
            if d < bd:
                best, bd = key, d
        return best

    def snap(self, uv, px, py):
        """-> (spec, (u, v), kind).  spec: ("pt", id) an existing point, ("on", key, u, v) a spot on an entity, or (u, v) a free spot."""
        r = self.pl.devicePixelRatioF()
        p = self.pick_point(px, py, settings.get("snap_px") * r)
        if p is not None:
            return ("pt", p), tuple(self.m.pts[p]), "pt"
        mv = self.model_vertex(px, py, settings.get("snap_px") * r)
        if mv is not None:
            return mv, mv, "pt"
        key = self.pick(px, py, kinds=("ln", "ci", "ar"))
        if key is not None:
            s = self.poly_screen(key)
            _d, i, t = self.seg_dist(s, px, py)
            pl = sk.polyline(self.m, key, 48)
            q = pl[i] + (pl[i + 1] - pl[i]) * t
            return ("on", key, float(q[0]), float(q[1])), (float(q[0]), float(q[1])), "on"
        u, v = round(uv[0], 2), round(uv[1], 2)
        return (u, v), (u, v), None

    def model_vertex(self, px, py, tol):
        """Corner of the part near the pixel -> its (u, v) in the sketch plane (a position only, no link to the part)."""
        solid = self.app.shown_solid()
        if solid is None:
            return None
        if self._mv_key is not solid:
            self._mv_key = solid
            try:
                self._mv = np.array([[v.X, v.Y, v.Z] for v in solid.vertices()])
            except Exception:
                self._mv = np.zeros((0, 3))
        if not len(self._mv):
            return None
        d = np.linalg.norm(self.to_screen(self._mv) - np.array([px, py]), axis=1)
        j = int(np.argmin(d))
        if d[j] > tol:
            return None
        o, xd, yd, _ = self.plane()
        p = self._mv[j] - o
        return (round(float(p @ xd), 6), round(float(p @ yd), 6))

    _mv_key, _mv = None, None

    def coords(self, spec, m=None):
        m = m or self.m
        if sk.is_ref(spec):
            return tuple(m.pts[spec[1]])
        if spec[0] == "on":
            return (spec[2], spec[3])
        return (float(spec[0]), float(spec[1]))

    def resolve(self, m, spec):
        """A spec -> a point reference or coordinates for the builders; a spot on an entity becomes a new point tied to it."""
        if not sk.is_ref(spec) and spec[0] == "on":
            p = m.add_point(spec[2], spec[3])
            sk.con(m, "coincident", [("pt", p), spec[1]], auto=True)
            return ("pt", p)
        return spec

    # ------------------------------------------------------------------ the mouse
    def point_at(self, px, py):
        uv = self.to_plane(px, py)
        if uv is None:
            return None
        spec, xy, kind = self.snap(uv, px, py)
        self.snapped = kind
        return spec, xy

    def press(self, px, py):
        """A left click.  Returns True when the editor used it."""
        if not self.active or self.m is None:
            return False
        if self.edge_on():
            self.app.say("The sketch plane is seen edge-on - press Normal To.")
            return True
        self.press_px = (px, py)
        shift = bool(getattr(self.app, "shift", False))
        t = self.tool
        if t == "box_select":                       # every left drag is a box, even from on top of an entity
            self.box = {"start": (px, py), "end": (px, py), "shift": shift, "active": False}
            return True
        if t == "select":
            tag = self.pick_tag(px, py)
            key = ("con", tag) if tag is not None else self.pick_any_or_text(px, py)
            if tag is not None:
                self.select_click(px, py, shift, key)
                c = self.m.con_by_id(tag)
                uv = self.to_plane(px, py)
                pos0 = self.tag_anchor(c) if c else None
                if c is not None and uv is not None and pos0 is not None:
                    self.tdrag = {"cid": tag, "start": uv, "pos0": pos0, "moved": False}
                return True
            if key is None:
                # empty space: a click picks the part under it, a drag draws a selection box (released in release())
                self.box = {"start": (px, py), "end": (px, py), "shift": shift, "active": False}
                return True
            return self.select_click(px, py, shift, key)
        if t in DRAW or t in CHAIN or t == "spline":
            hit = self.point_at(px, py)
            if hit is None:
                return True
            self.cursor = hit[1]
            self.press_first = not self.pending
            self.click(hit[0], hit[1])
            return True
        if t == "trim":
            key = self.pick(px, py, kinds=("ln", "ar", "ci"))
            uv = self.to_plane(px, py)
            if key is None or uv is None:
                self.app.say("Click the piece of a line, arc or circle to trim away.")
                return True
            self.commit(lambda m: sk.trim(m, key, uv))
            return True
        if t == "fillet":
            p = self.pick_point(px, py, settings.get("snap_px") * self.pl.devicePixelRatioF())
            if p is None:
                self.app.say("Click the corner (the point where two lines meet).")
                return True
            self.commit(lambda m: sk.fillet_corner(m, p, self.fillet_r))
            return True
        if t == "mirror" and self.axis_wait:
            key = self.pick(px, py, kinds=("ln",))
            if key is None:
                self.app.say("Click the line to mirror about (a centerline is usual).")
                return True
            ents = [k for k in self.sel if k[0] in ("ln", "ci", "ar") and k != key]
            self.commit(lambda m: sk.mirror(m, ents, key[1]))
            self.reset_tool("select")
            self.app.sync_tool()
            return True
        if t == "pattern" and self.pat is not None:
            return self.pattern_press(px, py, shift)
        if t == "offset" and self.off is not None:
            return self.offset_press(px, py, shift)
        if t == "text" and self.tx is not None:
            return self.text_press(px, py, shift)
        if self.panel is not None and t in PANEL_TOOLS:
            key = self.pick_any(px, py, kinds=sr.pick_kinds(self.panel["type"]))
            if key is not None:
                self.panel_pick(key)
            return True
        if t in CONSTRAINTS or t in DIMS or t == "pierce":
            key = self.pick_any(px, py, kinds=("pt", "ln", "ci", "ar") + (("sp",) if t == "tangent" else ()))
            if key is None:
                return True
            self.picks.append(key)
            self.try_apply()
            self.redraw()
            return True
        return True

    def select_click(self, px, py, shift, key=None):
        """A click with the Select tool: pick the entity under it (or, on empty space, clear the selection and pick the part)."""
        if key is None:
            tag = self.pick_tag(px, py)
            key = ("con", tag) if tag is not None else self.pick_any(px, py)
        if key is None:
            if not shift:
                self.sel = []
            self.after_select()
            self.redraw()
            self.app.pick_model(px, py, shift)             # nothing of the sketch here: pick an edge / face of the part
            return True
        if shift:
            self.sel = [k for k in self.sel if k != key] if key in self.sel else self.sel + [key]
        else:
            self.sel = [key]
            if key[0] == "pt" and key[1] != 0 and self.tool == "select":
                self.drag = [key[1], False]
            if key[0] == "tx" and self.tool == "select":                # a letter: dragging moves the text
                self.text_start_drag(px, py, key[1], True)
        self.after_select()
        self.redraw()
        return True

    def after_select(self):
        self.hl = set()
        self.app.say(self.describe_selection())
        try:
            self.app.sync_sketch_tables()
        except Exception:
            pass

    def describe_selection(self):
        if not self.sel:
            return "Nothing selected."
        m = self.m
        bits = []
        for k, i in self.sel[:4]:
            try:
                if k == "pt":
                    bits.append(f"point ({m.pts[i][0]:.3f}, {m.pts[i][1]:.3f})")
                elif k == "ln":
                    a, b = m.line_pts(i)
                    bits.append(f"line, length {math.hypot(b[0] - a[0], b[1] - a[1]):.3f}")
                elif k == "ci":
                    bits.append(f"circle, diameter {2 * m.cis[i]['r']:.3f}")
                elif k == "ar":
                    bits.append(f"arc, radius {sk.arc_span(m, i)[1]:.3f}")
                elif k == "con":
                    c = m.con_by_id(i)
                    bits.append(f"{c['type']} {c.get('name', '')}")
                elif k == "tx":
                    bits.append(f"text \"{str(m.texts[i]['text'])[:20]}\"")
            except Exception:
                pass
        return "Selected: " + "; ".join(bits) + (f" (+{len(self.sel) - 4} more)" if len(self.sel) > 4 else "")

    def release(self, px, py):
        """Press-drag-release: the release point is the second point of the shape (for the first click only)."""
        if not self.active:
            return False
        if self.txd is not None:
            self.text_release()
            self.press_px = None
            return True
        if self.drag is not None:
            moved = self.drag[1]
            self.drag = None
            if moved:
                self.finish_drag()
            return True
        if self.tdrag is not None:
            moved = self.tdrag["moved"]
            self.tdrag = None
            self.press_px = None
            if moved:
                self.finish_drag()
            return True
        if self.box is not None:
            self.finish_box(px, py)
            self.press_px = None
            return True
        if self.press_px is None:
            return False
        moved = math.hypot(px - self.press_px[0], py - self.press_px[1]) > 6 * self.pl.devicePixelRatioF()
        self.press_px = None
        if moved and self.press_first and self.pending and (self.tool in DRAW or self.tool in CHAIN or self.tool == "spline"):
            hit = self.point_at(px, py)
            if hit is not None:
                self.click(hit[0], hit[1])
        self.press_first = False
        return True

    def move(self, px, py):
        if not self.active or self.m is None or self.edge_on():
            return
        if self.txd is not None:
            self.text_drag(px, py)
            return
        if self.drag is not None:
            uv = self.to_plane(px, py)
            if uv is None:
                return
            if not self.drag[1]:
                self.app.snapshot()
                self.drag[1] = True
            self.m.solve(pin=(self.drag[0], round(uv[0], 3), round(uv[1], 3)))
            self.redraw()
            return
        if self.tdrag is not None:
            self.drag_label(px, py)
            return
        if self.box is not None:
            b = self.box
            b["end"] = (px, py)
            if not b["active"] and math.hypot(px - b["start"][0], py - b["start"][1]) > 6 * self.pl.devicePixelRatioF():
                b["active"] = True
            if b["active"]:
                self.show_band()
            return
        if self.tool in ("select", "box_select", "pattern", "offset", "text"):
            return
        hit = self.point_at(px, py)
        self.cursor = hit[1] if hit else None
        if self.tool == "arc_center" and len(self.pending) == 2 and self.cursor is not None:
            c = self.coords(self.pending[0])
            a = math.atan2(self.cursor[1] - c[1], self.cursor[0] - c[0])
            if self.arc_last is not None:
                self.arc_acc += wrap_pi(a - self.arc_last)
            self.arc_last = a
        self.redraw_dyn()

    # ------------------------------------------------------------------ selection box
    def show_band(self):
        """The selection box is drawn inside the 3D view (blue = window, left to right; green = crossing, right to left)."""
        self.redraw_dyn()

    def hide_band(self):
        pass

    def draw_box(self):
        b = self.box
        if b is None or not b["active"]:
            return
        (x0, y0), (x1, y1) = b["start"], b["end"]
        uv = [self.to_plane(x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))]
        if any(u is None for u in uv):
            return
        self.polyline(np.array(uv), (0.1, 0.65, 0.25) if x1 < x0 else (0.1, 0.35, 0.9), 2.0)

    @staticmethod
    def seg_hits_rect(a, b, x0, y0, x1, y1):
        """True when the segment a-b touches the rectangle (Liang-Barsky)."""
        t0, t1 = 0.0, 1.0
        dx, dy = b[0] - a[0], b[1] - a[1]
        for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
            if abs(p) < 1e-12:
                if q < 0:
                    return False
            else:
                t = q / p
                if p < 0:
                    t0 = max(t0, t)
                else:
                    t1 = min(t1, t)
                if t0 > t1:
                    return False
        return True

    def box_select(self, start, end, add=False):
        """Selects what is inside the box (dragged left to right) or what the box touches (right to left)."""
        x0, x1 = sorted((start[0], end[0]))
        y0, y1 = sorted((start[1], end[1]))
        crossing = end[0] < start[0]
        found = []
        for key in self.keys() + [("pt", i) for i in self.m.pts if i != 0]:     # keys() has no points: add them
            if key == ("pt", 0):
                continue
            try:
                if key[0] == "pt":
                    s = self.screen_of(np.array([self.m.pts[key[1]]]))
                    hit = bool(x0 <= s[0][0] <= x1 and y0 <= s[0][1] <= y1)
                elif key[0] in ("ln", "ci", "ar"):
                    s = self.poly_screen(key)
                    inside = (s[:, 0] >= x0) & (s[:, 0] <= x1) & (s[:, 1] >= y0) & (s[:, 1] <= y1)
                    if crossing:
                        hit = bool(inside.any()) or any(self.seg_hits_rect(s[i], s[i + 1], x0, y0, x1, y1) for i in range(len(s) - 1))
                    else:
                        hit = bool(inside.all())
                else:
                    continue
            except Exception:
                continue
            if hit:
                found.append(key)
        for u, v, cid in (self.tags or []):
            s = self.screen_of(np.array([(u, v)]))[0]
            if x0 <= s[0] <= x1 and y0 <= s[1] <= y1:
                found.append(("con", cid))
        if add:
            found = list(self.sel) + [k for k in found if k not in self.sel]
        self.sel = found
        return found

    def finish_box(self, px, py):
        b, self.box = self.box, None
        self.hide_band()
        if self.pat is not None and self.tool == "pattern":
            self.pattern_finish_box(b, px, py)
            return
        if self.off is not None and self.tool == "offset":
            self.offset_finish_box(b, px, py)
            return
        if b["active"]:
            found = self.box_select(b["start"], (px, py), add=b["shift"])
            self.after_select()
            self.redraw()
            if found:
                self.app.say(f"Box selected {len(found)} item(s) ({'touching the box' if px < b['start'][0] else 'inside the box'}).")
            else:
                self.app.say("Nothing in the box. Dragging left to right selects what is completely inside; right to left selects "
                             "everything the box touches.")
            return
        self.select_click(b["start"][0], b["start"][1], b["shift"])

    def finish_spline(self, closed=False):
        """Makes the spline through the points clicked so far (Enter / double-click, or a click on the first point to close it)."""
        specs, self.pending = self.pending, []
        if len(specs) < 2:
            self.app.say("A spline needs at least two points: click them in order, double-click the last one.")
            self.redraw()
            return

        def build(m):
            rs = [self.resolve(m, s) for s in specs]
            if closed:
                rs[0] = ("pt", sk.pid(m, rs[0]))
                rs.append(rs[0])
            sk.add_spline(m, rs)
        self.commit(build)
        self.redraw()
        self.say_prompt()

    def double_click(self, px=None, py=None):
        if self.tool == "spline":
            self.finish_spline()
        elif self.tool in CHAIN:
            self.pending = []
            self.redraw()
        elif self.tool in ("select", "box_select"):
            for k in self.sel:
                if k[0] == "con":
                    self.edit_dimension(k[1])
                    return
                if k[0] == "tx" and k[1] in self.m.texts:                # a text: open the panel to change it
                    self.open_text(k[1])
                    return

    def arc_cw(self):
        return self.arc_acc < 0

    # ------------------------------------------------------------------ drawing with the tools
    def click(self, spec, xy):
        t, p = self.tool, self.pending
        if t in CHAIN:
            if not p:
                self.pending, self.chain_start = [spec], None
            elif self.coords(p[-1]) != xy:
                last, h = p[-1], {}

                def build(m):
                    lid = sk.add_line(m, self.resolve(m, last), self.resolve(m, spec), construction=CHAIN[t])
                    h["s"], h["e"] = m.lns[lid]

                if self.commit(build, refresh=False) is None and "e" in h:
                    if self.chain_start is None:
                        self.chain_start = h["s"]
                    closed = h["e"] == self.chain_start
                    self.pending = [] if closed else [("pt", h["e"])]
                    if closed:
                        self.chain_start = None
                    self.app.update_all(keep_props=False, light=True)
        elif t == "spline":
            if p and self.coords(p[-1]) == xy:
                return                                          # the second click of a double-click, or the same spot twice
            if len(p) >= 3 and self.coords(p[0]) == xy:         # back on the first point: a closed spline
                self.pending = p
                self.finish_spline(closed=True)
                return
            self.pending = p + [spec]
        elif t == "arc_tangent":
            if not p:
                if not sk.is_ref(spec):
                    self.app.say("Click the end point of an existing line or arc.")
                    return
                host = self.host_of(spec[1])
                if host is None:
                    self.app.say("That point is not the end of a line or arc.")
                    return
                self.pending, self.host = [spec], host
            else:
                s, host = p[0], self.host
                self.commit(lambda m: sk.add_arc_tangent(m, s[1], host, self.resolve(m, spec)))
                self.pending, self.host = [], None
        elif t in DRAW:
            n, fn, _ = DRAW[t]
            self.pending = p + [spec]
            if len(self.pending) == 2 and t == "arc_center":
                self.arc_acc, self.arc_last = 0.0, None
            if len(self.pending) >= n:
                specs = self.pending
                self.commit(lambda m: fn(m, [self.resolve(m, s) for s in specs], self))
                self.pending = []
                self.arc_acc, self.arc_last = 0.0, None
        self.redraw()
        self.say_prompt()

    chain_start = None

    def host_of(self, pid):
        m = self.m
        for i, (a, b) in m.lns.items():
            if pid in (a, b) and ("ln", i) not in m.constr:
                return ("ln", i)
        for i, ar in m.ars.items():
            if pid in (ar["s"], ar["e"]):
                return ("ar", i)
        return None

    def say_prompt(self):
        t = self.tool
        if t == "box_select":
            self.app.say("Drag a box: left to right selects what is completely inside, right to left everything it touches. Shift / Ctrl adds.")
        elif t in DRAW:
            pr = DRAW[t][2]
            self.app.say(pr[min(len(self.pending), len(pr) - 1)])
        elif t in CHAIN:
            self.app.say("Click the next point (double-click or Esc ends the chain)." if self.pending else "Click the start point.")
        elif t == "spline":
            self.app.say("Click the next point on the spline (double-click the last one to finish; click the first point again to close it)."
                         if self.pending else "Click the first point of the spline.")
        elif t == "arc_tangent":
            self.app.say(DRAW[t][2][min(len(self.pending), 1)])
        elif self.panel is not None and t in PANEL_TOOLS:
            self.app.say(sr.prompt(self.panel["type"], self.panel["group"], self.picks)[0] + ".")
        elif t == "pattern" and self.pat is not None:
            self.app.say(self.pattern_prompt()[0] + ".")
        elif t == "offset" and self.off is not None:
            self.app.say(self.offset_prompt()[0] + ".")
        elif t == "text" and self.tx is not None:
            self.app.say(self.text_prompt()[0] + ".")
        elif t == "trim":
            self.app.say("Click the piece of a line, arc or circle to trim away.")
        elif t == "fillet":
            self.app.say("Click the corner (the point where two lines meet).")
        elif t == "pierce":
            self.app.say("Pierce: click a point of this sketch, then a line, arc, circle or point of another SHOWN sketch (it is held where it passes "
                         "through this plane).")

    def commit(self, fn, refresh=True):
        """Run `fn(model)` as one undoable edit, re-solve, store the sketch and rebuild."""
        m = self.m
        self.app.snapshot()
        try:
            res = fn(m)
        except Exception as ex:
            self.app.say("That failed: " + str(ex))
            self.app.undo_pop()
            return None
        if isinstance(res, str):
            self.app.say(res)
            self.app.undo_pop()
            return res
        self.app.doc.reports[self.sk_id] = sk.solve_model(m)
        self.app.doc.store_sketch(self.sk_id)
        if refresh:
            self.app.update_all(keep_props=False, light=True)
        return res

    def drag_label(self, px, py):
        """Dragging a dimension label.  An angle label that is carried over the intersection to the opposite sector flips to that sector (the same
        angle, so the constraint is still right); anywhere else the label just moves."""
        d = self.tdrag
        if not d["moved"]:
            if math.hypot(px - self.press_px[0], py - self.press_px[1]) <= 6 * self.pl.devicePixelRatioF():
                return
            d["moved"] = True
            self.app.snapshot()
        uv = self.to_plane(px, py)
        c = self.m.con_by_id(d["cid"])
        if uv is None or c is None:
            return
        if c["type"] == "dim_ang" and self.m.line_intersection(c["refs"]) is not None:
            self.m.ensure_angle(c)
            s1, s2, _eps, _v = self.m.angle_default(c["refs"], hint=uv)
            if (s1, s2) == (-c["s1"], -c["s2"]):                     # the opposite sector: same angle, same constraint
                c["s1"], c["s2"] = s1, s2
        base = self.tag_base(c)
        if base is None:
            return
        pos = (d["pos0"][0] + uv[0] - d["start"][0], d["pos0"][1] + uv[1] - d["start"][1])
        if c["type"] == "dim_ang" and sk_dimlines.set_angle_label(self, c, pos):
            self.redraw_label(c["id"])     # an angle's label slides along its arc, between its two lines
            return
        c["off"] = [round(pos[0] - base[0], 4), round(pos[1] - base[1], 4)]
        self.redraw_label(c["id"])

    def angle_options(self, refs, kind=None):
        """The sectors an angle dimension of these two lines can measure.  -> (s1, s2, eps, value, info).
        info is None when there is only one angle (the lines are parallel, or cross at 90 degrees); else {"acute", "obtuse", "kind", "pick_for"}: the two
        values, the one that is meant ("acute" / "obtuse": `kind`, or the side under the cursor) and pick_for(kind) = the sector (s1, s2) of a kind."""
        m = self.m
        s1, s2, eps, val = m.angle_default(refs, hint=self.cursor)
        if m.line_intersection(refs) is None:
            return s1, s2, eps, val, None
        combos = [(a, b) for a in (1, -1) for b in (1, -1)]
        vals = {c: m._sector(refs, *c)[0] for c in combos}
        acute = min(vals.values())
        obtuse = 180.0 - acute
        if abs(acute - 90.0) < 1e-6:
            return s1, s2, eps, val, None
        want = kind or ("acute" if val <= 90.0 + 1e-9 else "obtuse")

        def pick_for(k):
            ok = [c for c in combos if (vals[c] <= 90.0 + 1e-9) == (k == "acute")]
            return (s1, s2) if (s1, s2) in ok else ok[0]
        a_, b_ = pick_for(want)
        v, e = m._sector(refs, a_, b_)
        return a_, b_, e, v, {"acute": acute, "obtuse": obtuse, "kind": want, "pick_for": pick_for}

    def choose_angle(self, refs):
        """(s1, s2, eps, value) for a new angle dimension.  When the two lines cross, a dialog asks which angle is meant (acute / obtuse), with
        the chosen sector lit on the sketch; the side under the cursor is the suggestion.  (The side panel asks in the panel instead: see panel_info.)"""
        s1, s2, eps, val, info = self.angle_options(refs)
        if info is None:
            return s1, s2, eps, val

        def preview(kind):
            self.angle_prev = (info["pick_for"](kind), refs)
            self.redraw()
        try:
            kind = ask_angle(self.app, info["acute"], info["obtuse"], info["kind"], preview)
        finally:
            self.angle_prev = None
            self.redraw()
        if kind is None:
            return None
        a, b = info["pick_for"](kind)
        v, e = self.m._sector(refs, a, b)
        return a, b, e, v

    def change_angle(self, cid):
        """Right-click > Change which angle: the dimension measures the neighbouring sector instead (acute <-> obtuse).  The drawing does not
        move: the dimension's value becomes the value of that sector."""
        m = self.m
        c = m.con_by_id(cid)
        if c is None or c["type"] != "dim_ang" or m.line_intersection(c["refs"]) is None:
            self.app.say("This angle cannot change sector (its lines are parallel).")
            return
        if c.get("expr"):
            self.app.say("This angle is driven by a symbol / equation: remove the equation first (Edit dimension), then change the angle.")
            return
        m.ensure_angle(c)
        a, b = c["s1"], -c["s2"]
        v, e = m._sector(c["refs"], a, b)
        if abs(v - 90.0) < 1e-6:
            self.app.say("Both sides are 90 degrees: nothing to change.")
            return

        def go(mm):
            cc = mm.con_by_id(cid)
            cc["s1"], cc["s2"], cc["eps"], cc["value"] = a, b, e, v
        self.commit(go)

    def finish_drag(self):
        m = self.m
        self.app.doc.reports[self.sk_id] = sk.solve_model(m)
        self.app.doc.store_sketch(self.sk_id)
        self.app.update_all(keep_props=False, light=True)

    # ------------------------------------------------------------------ relations and dimensions
    def try_apply(self):
        if self.tool == "pierce":
            if len(self.picks) < 2:
                return
            msg = self.pierce_apply()
            self.picks = []
            if isinstance(msg, str):
                self.app.say(msg)
            else:
                self.app.say("Pierce relation added: the point follows where the other sketch's geometry passes through this plane.")
            self.prune_ext()
            return
        res = make_constraint(self.tool, self.picks)
        if res == "more":
            self.app.say("Pick the next entity.")
            return
        if res is None:
            self.app.say("That does not fit this tool - pick again.")
            self.picks = []
            return
        self.apply(self.tool, res)
        self.picks = []
        self.prune_ext()

    def apply(self, tool, refs, dim=None):
        """Make the relation / dimension.  A dimension asks for its value in a dialog, unless `dim` (what the side panel holds) answers it:
        {"text": what was typed, "driven": bool, "angle": "acute" / "obtuse" / None}.  -> True when it was made; else False, and self.last_error says why."""
        m = self.m
        kw = {}
        self.last_error, self.last_note = "", ""
        if tool == "fixed":
            kw["xy"] = tuple(m.pts[refs[0][1]])
        if tool in DIMS:
            if tool == "dim_ang":
                if dim is None:
                    ch = self.choose_angle(refs)
                    if ch is None:
                        self.picks = []
                        self.redraw()
                        return False
                    s1, s2, eps, cur = ch
                else:
                    s1, s2, eps, cur, _info = self.angle_options(refs, dim.get("angle"))
                kw.update(s1=s1, s2=s2, eps=eps)
            else:
                cur = m.measure(tool, refs)
            nxt = m.next_dim_name(tool, list(self.app.doc.params))
            choice = {"driven": False}
            if dim is None:
                txt = ask_dim(self.app, "Dimension " + nxt + ("" if tool == "dim_ang" else f"  ({unitctl.length_unit()})"),
                              f"{disp(cur, tool):.8g}", list(m.params), names=self.suggest_names, driven=choice, default_name=nxt)
                if txt is None:
                    return False
            else:
                txt = str(dim.get("text", "")).strip()
                choice["driven"] = bool(dim.get("driven"))
            if choice["driven"]:
                # a driven dimension only measures: the box held its name; the value is what the geometry has now
                used = set(m.params) | set(self.app.doc.params) | {c.get("name") for c in m.cons}
                kw["value"] = cur
                kw["name"] = txt if (txt.isidentifier() and txt not in used) else nxt
                kw["_driven"] = True
            else:
                try:
                    expr, val = self.dim_from_text(m, txt, cur, tool)
                except ValueError as ex:
                    self.last_error = str(ex)
                    self.app.say(str(ex))
                    return False
                kw["value"] = val
                kw["name"] = expr if expr and expr.isidentifier() else nxt
                if expr:
                    kw["expr"] = expr
            if tool in ("dim_h", "dim_v"):
                pa, pb = m._two_points(refs)
                k = 0 if tool == "dim_h" else 1
                kw["sign"] = 1 if pb[k] - pa[k] >= 0 else -1

        make_driven = kw.pop("_driven", False)
        if tool in SCALE_DIMS and not make_driven:
            self.set_part_scale(cur, kw.get("value"))

        if tool == "tangent" and any(r[0] == "sp" for r in refs):
            kw.update(sk.tangent_ends(m, refs))

        def build(mm):
            c = mm.add_con(tool, refs, **kw)
            self.last_con = c["id"]
            if make_driven:
                mm.set_driven(c["id"], True)

        self.last_con = None
        self.commit(build, refresh=False)
        if self.last_con is None:                                # the edit failed (commit said why and took it back)
            self.last_error = "That could not be added."
            return False
        rep = self.rep
        if rep is not None and self.last_con in rep.conflicts:
            self.last_note = "That conflicts with the existing relations (shown red)."
            self.app.say("Warning: that conflicts with the existing relations (shown red).")
        elif rep is not None and self.last_con in rep.redundant:
            self.last_note = "That is redundant: other relations already imply it."
            self.app.say("Note: that is redundant (already implied by other relations).")
        self.app.doc.store_sketch(self.sk_id)
        self.app.update_all(keep_props=False, light=True)
        return True

    last_con = None

    def set_part_scale(self, cur, val):
        """The first (driving, length-type) dimension of a part sets the scale: the whole sketch is scaled uniformly, about its origin, so the dimension is
        true and the shape does not change; the view is scaled with it, so nothing seems to move.  It happens once; Undo can not take it back."""
        d = self.app.doc
        m = self.m
        if d.scale_set:
            return
        if d.has_dimensions():
            d.scale_set = True
            return
        d.scale_set = True
        if m.ctx3d is not None or m.insts or m.ext or m.conv or not val or not cur or cur <= 1e-9 or val <= 0:
            return
        k = float(val) / float(cur)
        if abs(k - 1.0) < 1e-9:
            return
        m.scale_all(k)
        d.store_sketch(self.sk_id)                    # so the Undo snapshot taken next holds the scaled sketch
        self.app.rescale_history(self.sk_id, k)
        self.rescale_view(k)

    def rescale_view(self, k):
        pl = self.plane()
        if pl is None:
            return
        o, cam = pl[0], self.pl.camera
        for get, put in ((cam.GetPosition, cam.SetPosition), (cam.GetFocalPoint, cam.SetFocalPoint)):
            put(*(o + k * (np.array(get()) - o)))
        if cam.GetParallelProjection():
            cam.SetParallelScale(cam.GetParallelScale() * k)
        self.pl.renderer.reset_camera_clipping_range()

    @staticmethod
    def dim_from_text(m, text, value, dtype=None):
        """What was typed -> (expression or None, number in mm / degrees).  A new name makes a symbol.  Raises ValueError.
        A length is typed in the current unit (File > Units), or with its own unit ('3 in')."""
        t = text.strip().lstrip("=").strip()
        length = dtype is not None and dtype != "dim_ang"
        if not t:
            return None, value
        try:
            return None, (unitctl.from_disp(float(t)) if length else float(t))
        except ValueError:
            pass
        if length:
            t = unitctl.expr_from_display(t)
            try:
                return None, float(eval(t, {"__builtins__": {}}, {}))      # '3 in', '25 mm + 1 in'
            except Exception:
                pass
        try:
            syms = sc.expr_symbols(t)
        except SyntaxError:
            raise ValueError(f"'{t}' is not a valid expression")
        missing = [s for s in syms if s not in m.params]
        if t.isidentifier() and t in missing:
            m.add_param(t, value)
        elif missing:
            raise ValueError("Unknown symbol(s): " + ", ".join(missing))
        try:
            val = sc.safe_eval(t, m.param_values())
        except Exception:
            raise ValueError(f"Cannot evaluate '{t}'")
        return t, float(val) if isinstance(val, (int, float)) else value

    def edit_dimension(self, cid):
        m = self.m
        c = m.con_by_id(cid)
        if not c or c["type"] not in DIMS:
            return
        length = c["type"] != "dim_ang"
        shown = unitctl.expr_to_display(c["expr"], "length" if length else "number") if c.get("expr") else f"{disp(c['value'], c):.8g}"
        txt = ask_dim(self.app, "Dimension " + c.get("name", "") + (f"  ({unitctl.length_unit()})" if length else ""), shown, list(m.params), names=self.suggest_names)
        if txt is None:
            return
        self.set_dimension(cid, txt)

    def set_dimension(self, cid, txt):
        def build(m):
            c = m.con_by_id(cid)
            expr, val = self.dim_from_text(m, txt, c["value"], c["type"])
            c["value"] = val
            if expr:
                c["expr"] = expr
                if expr.isidentifier():
                    c["name"] = expr
            else:
                c.pop("expr", None)
        r = self.commit(build, refresh=False)
        self.app.update_all(keep_props=True, light=True)
        return r

    def cancel(self):
        """Esc: drop the shape / relation being made; else go back to the select tool; else leave the sketch."""
        if self.panel is not None:
            self.panel_escape()
        elif self.pat is not None:
            self.pattern_escape()
        elif self.off is not None:
            self.offset_escape()
        elif self.tx is not None:
            self.text_escape()
        elif self.tool == "spline" and len(self.pending) >= 2:
            self.finish_spline()                                  # Esc ends a spline that has points (like ending a line chain), it does not throw it away
        elif self.pending or self.picks or self.axis_wait:
            self.pending, self.picks, self.host, self.axis_wait = [], [], None, False
            self.prune_ext()
            self.redraw()
        elif self.tool != "select":
            self.app.set_tool("select")
        else:
            self.app.leave_sketch()

    def start_relation(self, name):
        """Open the Add Relation / Dimension panel with this type already chosen (the ribbon buttons open it with no type chosen: open_panel)."""
        self.open_panel(sr.group_of(name), name)

    # ------------------------------------------------------------------ the Add Relation / Dimension side panel
    # The ribbon buttons only open the panel.  The panel holds the type (buttons with icons), one box per pick, the value of a dimension and OK / Cancel /
    # Clear picks, like the Mate panel of an assembly.  The editor keeps the state (self.panel and self.picks); pm_app.show_props draws it
    # (sketch_rel_ui.py) from panel_info(); the rules of what a type takes are in sketch_rel.py.
    def open_panel(self, group, type_=None):
        """Add Relation (group "rel") or Dimension ("dim") from the ribbon.  Items already selected in the sketch (or picked in the panel that was open
        for the other group) go into the boxes."""
        carry = list(self.picks) if self.panel is not None else []
        self.reset_tool(type_ or ("relation" if group == "rel" else "dimension"))
        pre = []
        for k in carry or [k for k in self.sel if k[0] in sr.pick_kinds(type_)]:
            if k not in pre:
                pre.append(k)
        if type_ is None:
            keep = []
            for k in pre:
                if sr.fits_any(group, keep + [k]):
                    keep.append(k)
        else:
            keep, _ = sr.trim_for(type_, pre)
        self.panel = {"group": group, "type": type_, "target": None, "value": None, "dname": None, "driven": False, "angle": None,
                      "done": "", "error": "", "note": ""}
        self.picks = keep
        self.sel = [k for k in self.sel if k not in keep]
        if len(pre) > len(keep):
            self.panel["error"] = f"{len(pre) - len(keep)} of the selected items do not fit{' ' + sr.NAMES[type_] if type_ else ''} and were left out."
        self.app.left.setCurrentIndex(1)
        self.app.sync_tool()
        self.panel_refresh()

    def close_panel(self):
        """End the panel: the picks are dropped (what was added stays) and the sketch's own table comes back."""
        if self.panel is None:
            return
        self.panel = None
        self.picks, self.hl, self.angle_prev = [], set(), None
        if self.tool in PANEL_TOOLS:
            self.tool = "select"
        self.prune_ext()
        self.app.sync_tool()
        self.app.show_props()
        self.redraw()

    def panel_refresh(self):
        """Draw the panel again (and the lit picks, the angle sector, the prompt)."""
        p = self.panel
        if p is None:
            return
        self.angle_prev = None
        if p["type"] == "dim_ang" and sr.ready("dim_ang", self.picks) and self.m is not None:
            s1, s2, _e, _v, info = self.angle_options(self.picks, p["angle"])
            if info is not None:
                self.angle_prev = ((s1, s2), list(self.picks))
        self.app.show_props()
        self.redraw()
        self.say_prompt()

    def panel_set_type(self, t):
        p = self.panel
        if p is None or t == p["type"]:
            return
        if t not in sr.GROUPS[p["group"]]:
            raise ValueError(f"{t} is not a {sr.TITLES[p['group']]} type")
        self.picks, dropped = sr.trim_for(t, self.picks)
        self.tool = t
        p.update(type=t, target=None, done="", note="", value=None, dname=None, driven=False, angle=None,
                 error=f"{dropped} pick{'s' if dropped > 1 else ''} did not fit {sr.NAMES[t]} and {'were' if dropped > 1 else 'was'} dropped." if dropped else "")
        if dropped:
            self.prune_ext()
        self.app.sync_tool()
        self.panel_refresh()

    def panel_pick(self, key):
        """A click on the sketch (or a pick made by a test): into the box that is waiting, or - after a click on a box - that box."""
        p = self.panel
        if p is None:
            return
        new, note = sr.add_pick(p["type"], p["group"], self.picks, key, p["target"])
        if new is None:
            p["error"] = note
            self.app.say(note)
            self.app.show_props()
            return
        self.picks = new
        p.update(error=note, done="", note="", value=None, dname=None, angle=None, target=None)
        self.prune_ext()
        self.panel_refresh()

    def panel_drop(self, k):
        """The cross of box k: take that pick back."""
        p = self.panel
        if p is None or not (0 <= k < len(self.picks)):
            return
        del self.picks[k]
        p.update(error="", done="", note="", value=None, dname=None, angle=None, target=None)
        self.prune_ext()
        self.panel_refresh()

    def panel_repick(self, k):
        """A click on box k: the next click on the sketch goes into that box."""
        p = self.panel
        if p is None:
            return
        p["target"] = k if k < len(self.picks) else None
        p["error"] = ""
        self.app.show_props()
        self.app.say(f"Click the item for the {sr.slots(p['type'], self.picks)[k][0].lower()}." if k < len(self.picks) else "Click the next item.")

    def panel_clear(self):
        p = self.panel
        if p is None:
            return
        self.picks, self.hl = [], set()
        p.update(error="", done="", note="", value=None, dname=None, driven=False, angle=None, target=None)
        self.prune_ext()
        self.panel_refresh()

    def panel_escape(self):
        """Esc: drop the picks; with none, close the panel."""
        if self.picks:
            self.panel_clear()
        else:
            self.close_panel()
            self.app.say("Closed.")

    def panel_cancel(self):
        """The Cancel button: close the panel (relations and dimensions already added stay)."""
        self.close_panel()
        self.app.say("Closed. Relations and dimensions already added are kept.")

    def panel_set_value(self, text):
        p = self.panel
        if p is not None:
            p["dname" if p["driven"] else "value"] = text

    def panel_set_driven(self, on):
        p = self.panel
        if p is not None:
            p["driven"] = bool(on)
            p["error"] = ""
            self.app.show_props()

    def panel_set_angle(self, kind):
        p = self.panel
        if p is not None and kind in ("acute", "obtuse"):
            p.update(angle=kind, value=None, error="")
            self.panel_refresh()

    def panel_dim(self):
        """What the dimension's boxes hold, for apply(): {"text", "driven", "angle"}; None when the type is not a dimension or is not ready."""
        p = self.panel
        if p is None or p["type"] not in DIMS or not sr.ready(p["type"], self.picks):
            return None
        d = self.dim_defaults()
        txt = (p["dname"] if p["dname"] is not None else d["name"]) if p["driven"] else (p["value"] if p["value"] is not None else d["text"])
        return {"text": txt, "driven": p["driven"], "angle": p["angle"] or (d["angle"]["kind"] if d["angle"] else None)}

    def dim_defaults(self):
        """The suggested value text, the new dimension's name and - for an angle of two crossing lines - the two sectors, for the picks now in the panel."""
        p, m = self.panel, self.m
        tool, refs = p["type"], list(self.picks)
        info = None
        if tool == "dim_ang":
            _s1, _s2, _e, cur, info = self.angle_options(refs, p["angle"])
        else:
            cur = m.measure(tool, refs)
        return {"cur": cur, "text": f"{disp(cur, tool):.8g}", "name": m.next_dim_name(tool, list(self.app.doc.params)), "angle": info}

    def panel_ok(self):
        """OK: add what is picked and stay in the panel for the next one (same type, empty boxes).  With nothing picked it closes the panel."""
        p = self.panel
        if p is None:
            return False
        if not self.picks:
            self.close_panel()
            self.app.say("Closed.")
            return False
        tool = p["type"]
        word = "relation" if p["group"] == "rel" else "dimension"
        if tool is None:
            p["error"] = f"Choose a {word} type first."
            self.app.say(p["error"])
            self.app.show_props()
            return False
        res = make_constraint(tool, self.picks)
        if res is None or res == "more":
            p["error"] = sr.prompt(tool, p["group"], self.picks)[0] + "." if res == "more" else "These picks do not fit " + sr.NAMES[tool] + ": clear them and pick again."
            self.app.say(p["error"])
            self.app.show_props()
            return False
        if tool == "pierce":
            msg = self.pierce_apply()
            if isinstance(msg, str):
                p["error"] = msg
                self.app.say(msg)
                self.app.show_props()
                return False
            self.last_note = ""
            self.app.say("Pierce relation added: the point follows where the other sketch's geometry passes through this plane.")
            self.app.update_all(keep_props=False, light=True)
        elif not self.apply(tool, res, dim=self.panel_dim() if tool in DIMS else None):
            p["error"] = self.last_error or "That could not be added."
            self.app.show_props()
            return False
        title = (sr.NAMES[tool] + (" dimension" if tool in DIMS else " relation")) if tool != "pierce" else "Pierce relation"
        self.picks, self.hl = [], set()
        p.update(done=f"{title} added", error="", note=self.last_note, value=None, dname=None, driven=False, angle=None, target=None)
        self.prune_ext()
        self.panel_refresh()
        self.app.say(f"{title} added. Pick the next items, or press OK with nothing picked to close.")
        return True

    def describe_key(self, key):
        """What a picked item is, for its box."""
        m = self.m
        k, i = key
        u = unitctl.length_unit()
        try:
            ext = " (other sketch)" if key in sketch_ext.ext_keys(m) else ""
            if k == "pt":
                x, y = m.pts[i]
                return f"Point ({disp(x):.4g}, {disp(y):.4g}){ext}"
            if k == "ln":
                a, b = m.line_pts(i)
                return f"Line, length {disp(math.hypot(b[0] - a[0], b[1] - a[1])):.4g} {u}{ext}"
            if k == "ci":
                return f"Circle, diameter {disp(2 * m.cis[i]['r']):.4g} {u}"
            if k == "ar":
                return f"Arc, radius {disp(sk.arc_span(m, i)[1]):.4g} {u}"
            if k == "sp":
                return "Spline"
        except Exception:
            pass
        return f"{k} {i}"

    def panel_info(self):
        """Everything the panel draws, as plain data (None when the panel is closed)."""
        p = self.panel
        if p is None:
            return None
        tool, group, picks = p["type"], p["group"], list(self.picks)
        boxes = []
        for k, (label, hint, _ask) in enumerate(sr.slots(tool, picks)):
            boxes.append({"k": k, "label": label, "hint": hint, "text": self.describe_key(picks[k]) if k < len(picks) else "",
                          "active": (k == p["target"]) if p["target"] is not None else (k == len(picks))})
        text, step = sr.prompt(tool, group, picks)
        info = {"group": group, "title": sr.TITLES[group], "type": tool, "types": [(t, sr.NAMES[t], sr.HELP[t]) for t in sr.GROUPS[group]],
                "boxes": boxes, "prompt": text, "step": step, "done": p["done"], "error": p["error"], "note": p["note"],
                "ready": sr.ready(tool, picks), "picked": len(picks), "dim": None}
        if tool in DIMS:
            ang = tool == "dim_ang"
            dim = {"ready": info["ready"], "driven": p["driven"], "angle": None, "text": "", "name": "",
                   "label": "Name of the driven dimension" if p["driven"] else ("Angle (degrees)" if ang else unitctl.label("Value (mm)")),
                   "measured": ""}
            if info["ready"]:
                d = self.dim_defaults()
                dim["name"] = d["name"]
                dim["measured"] = f"Now measures {d['text']}{'°' if ang else ' ' + unitctl.length_unit()}"
                dim["angle"] = d["angle"]
                dim["text"] = (p["dname"] if p["dname"] is not None else d["name"]) if p["driven"] else (p["value"] if p["value"] is not None else d["text"])
            info["dim"] = dim
        return info

    def command_construction(self):
        """Turn the selected lines / arcs / circles into construction geometry (or back, when they all are)."""
        ents = self.entities_selected()
        if not ents:
            self.app.say("Select lines, arcs or circles first.")
            return

        def build(m):
            on = all(k in m.constr for k in ents)
            for k in ents:
                if on:
                    m.constr.discard(k)
                else:
                    m.constr.add(k)
        self.commit(build)

    def context_actions(self, px, py):
        """[(label, function)] for a right click: acts on the selection (the entity under the cursor is selected first)."""
        key = None
        tag = self.pick_tag(px, py)
        key = ("con", tag) if tag is not None else self.pick(px, py)
        if key is not None and key not in self.sel:
            self.sel = [key]
            self.redraw()
        out = []
        ents = self.entities_selected()
        if ents:
            on = all(k in self.m.constr for k in ents)
            out.append(("Normal geometry" if on else "Make construction", self.command_construction))
        if any(k[0] in ("ln", "ci", "ar", "pt", "con") for k in self.sel):
            out.append(("Delete", self.delete_selected))
        if any(k[0] == "con" for k in self.sel):
            out.append(("Edit dimension...", lambda: [self.edit_dimension(k[1]) for k in self.sel[:1] if k[0] == "con"]))
            cons = [self.m.con_by_id(k[1]) for k in self.sel if k[0] == "con"]
            if any(c and c["type"] == "dim_ang" for c in cons):
                out.append(("Change which angle...", lambda: [self.change_angle(c["id"]) for c in cons if c and c["type"] == "dim_ang"][:1]))
            if any(c and (c.get("off") or c.get("aoff")) for c in cons):
                out.append(("Reset label position", self.reset_labels))
            if len(cons) == 1 and cons[0]:
                out.append(("Make driving" if cons[0].get("driven") else "Make driven", lambda cid=cons[0]["id"]: self.toggle_driven(cid)))
        if not out:
            out = [("Select", lambda: self.app.set_tool("select"))]
        out += [("Normal To", self.normal_to), ("Exit Sketch", self.app.leave_sketch)]
        return out

    def toggle_driven(self, cid):
        """A driving dimension becomes a measurement of the geometry (driven), or the other way round."""
        c = self.m.con_by_id(cid)
        if c is None:
            return
        on = not c.get("driven")
        self.commit(lambda m: m.set_driven(cid, on))
        self.app.say(("Driven: the dimension now measures the geometry." if on else "Driving: the dimension now constrains the geometry."))

    def reset_labels(self):
        ids = [k[1] for k in self.sel if k[0] == "con"]

        def go(m):
            for i in ids:
                c = m.con_by_id(i)
                if c:
                    c.pop("off", None)
                    c.pop("aoff", None)
        self.commit(go)

    def delete_selected(self):
        if not self.active or not self.sel or self.m is None:
            return
        items = list(self.sel)
        if not self.confirm_delete(items):
            return
        gone = [i for k, i in items if k == "con"]
        texts = [i for k, i in items if k == "tx"]
        items = [it for it in items if it[0] != "tx"]

        def remove(m):
            for i in texts:
                m.texts.pop(i, None)
            if items:
                m.delete(items, orphans=True)
        self.commit(remove)
        self.sel = []
        self.hl = set()
        self.prune_ext()
        if gone:
            self.app.doc.prune_cfg()
            self.app.update_all(keep_props=False, light=True)

    def confirm_delete(self, items):
        """Deleting a dimension whose name a formula elsewhere uses would break that formula: say so first."""
        used = []
        for k, i in items:
            if k == "con":
                c = self.m.con_by_id(i)
                if c and c["type"] in DIMS and c.get("name"):
                    where = self.app.doc.uses_name(c["name"], skip_sketch=self.sk_id)
                    if where:
                        used.append(f"{c['name']} (used in {', '.join(where[:3])}{' ...' if len(where) > 3 else ''})")
        if used:
            return ask_yes(self.app, "Delete dimension", "These names are used by formulas elsewhere, which will fail without them:\n\n  "
                           + "\n  ".join(used) + "\n\nDelete anyway?")
        return True

    # ------------------------------------------------------------------ edit commands that act on the selection
    def entities_selected(self):
        return [k for k in self.sel if k[0] in ("ln", "ci", "ar")]

    def command_mirror(self):
        if not self.entities_selected():
            self.app.say("Select the lines, arcs or circles to mirror first, then press Mirror.")
            return False
        self.reset_tool("mirror")
        self.axis_wait = True
        self.app.say("Now click the line to mirror about.")
        return True

    def suggest_names(self):
        return suggest.names_of(self.app.doc, self.m)

    def eval_field(self, text, label):
        """A dialog box value -> (number in the current unit, formula in mm or None).  Takes a number, a global or sketch
        symbol, or a formula; a length may carry a unit ('2 in').  Raises ValueError."""
        t = text.strip().lstrip("=").strip()
        length = ("(" + unitctl.length_unit()) in label
        if not t:
            raise ValueError("empty")
        try:
            return float(t), None
        except ValueError:
            pass
        mm_text = unitctl.expr_from_display(t) if length else t
        try:
            syms = sc.expr_symbols(mm_text)
        except SyntaxError:
            raise ValueError(f"'{t}' is not a valid expression")
        names = self.m.param_values() if self.m is not None else {}
        missing = [x for x in syms if x not in names]
        if missing:
            raise ValueError("Unknown name(s): " + ", ".join(missing))
        try:
            val = float(sc.safe_eval(mm_text, names))
        except Exception:
            raise ValueError(f"Cannot evaluate '{t}'")
        shown = unitctl.to_disp(val) if length else val
        return shown, (mm_text if syms else None)

    def command_linear(self):
        self.open_pattern("lin")

    def command_circular(self):
        self.open_pattern("circ")

    # ------------------------------------------------------------------ the Linear / Circular Sketch Pattern side panel
    # Pressing the ribbon button opens the panel and nothing else happens until the items are picked (or were selected already): click a line, arc or
    # circle (a click on a closed outline takes the whole outline, Shift+click just that piece), or drag a box.  A circular pattern then asks for its
    # centre: a point of the sketch, or the centroid of the items.  The numbers come last, with a live preview of the copies on the sketch.  OK makes
    # the copies as ONE edit and closes the panel; they are held to their originals (sk_tools.linear_pattern / circular_pattern), so the sketch stays
    # as defined as it was.  The editor keeps the state (self.pat); pm_app.show_props draws the panel (sketch_pattern_ui.py) from pattern_info().
    def open_pattern(self, kind):
        """Linear ("lin") or Circular ("circ") Sketch Pattern from the ribbon.  Items already selected in the sketch go in."""
        carry = list(self.pat["items"]) if self.pat is not None else [k for k in self.sel if k[0] in ("ln", "ci", "ar")]
        old = self.pat
        self.reset_tool("pattern")
        ext = sketch_ext.ext_keys(self.m) if self.m is not None else set()
        u = unitctl.to_disp(10.0)
        self.pat = {"kind": kind, "items": [k for k in carry if k not in ext], "mode": "point", "centre": None, "error": "",
                    "count": (old or {}).get("count", "2" if kind == "lin" else "3"),
                    "f1": f"{u:.8g}" if kind == "lin" else "90", "f2": "0", "prev_key": None, "prev": None}
        if old is not None and old["kind"] == kind:
            self.pat.update(f1=old["f1"], f2=old["f2"], mode=old["mode"], centre=old["centre"])
        elif old is not None:
            self.pat["count"] = "2" if kind == "lin" else "3"
        self.sel = []
        self.pattern_lit()
        self.app.left.setCurrentIndex(1)
        self.app.sync_tool()
        self.app.show_props()
        self.redraw()
        self.say_prompt()

    def close_pattern(self):
        """End the panel (nothing is made)."""
        if self.pat is None:
            return
        self.pat = None
        self.picks, self.hl = [], set()
        if self.tool == "pattern":
            self.tool = "select"
        self.app.sync_tool()
        self.app.show_props()
        self.redraw()

    def pattern_lit(self):
        p = self.pat
        self.picks = list(p["items"]) + ([p["centre"]] if p["centre"] is not None and p["mode"] == "point" else [])

    def pattern_refresh(self):
        self.pattern_lit()
        self.app.show_props()
        self.redraw()
        self.say_prompt()

    def pattern_escape(self):
        """Esc: drop what was picked; with nothing picked, close the panel."""
        p = self.pat
        if p["items"] or p["centre"] is not None:
            p.update(items=[], centre=None, error="")
            self.pattern_refresh()
        else:
            self.close_pattern()
            self.app.say("Closed.")

    def pattern_cancel(self):
        self.close_pattern()
        self.app.say("Closed. Nothing was copied.")

    def pattern_press(self, px, py, shift):
        """A click while the panel is open: an item (a closed outline as a whole, Shift: just that piece) is added - or dropped when it is already in -
        a point becomes the centre; empty space starts a box."""
        p = self.pat
        need_centre = p["kind"] == "circ" and p["mode"] == "point" and bool(p["items"])
        key = self.pick(px, py, ("ln", "ci", "ar") + (("pt",) if need_centre else ()))
        if key is None:
            self.box = {"start": (px, py), "end": (px, py), "shift": shift, "active": False}
            return True
        p["error"] = ""
        if key[0] == "pt":
            p["centre"] = key
        else:
            ext = sketch_ext.ext_keys(self.m)
            group = [k for k in ([key] if shift else sk.outline_of(self.m, key)) if k not in ext]
            if group and all(k in p["items"] for k in group):
                p["items"] = [k for k in p["items"] if k not in group]
            else:
                p["items"] = p["items"] + [k for k in group if k not in p["items"]]
        self.pattern_refresh()
        return True

    def pattern_finish_box(self, b, px, py):
        """A box dragged on empty space adds what it holds (left to right: completely inside; right to left: everything it touches)."""
        if not b["active"]:
            return
        keep = list(self.sel)
        found = self.box_select(b["start"], (px, py), add=False)
        self.sel = keep
        ext = sketch_ext.ext_keys(self.m)
        new = [k for k in found if k[0] in ("ln", "ci", "ar") and k not in ext and k not in self.pat["items"]]
        if not new:
            self.app.say("Nothing new in the box. Left to right takes what is completely inside; right to left everything the box touches.")
            self.redraw()
            return
        self.pat["items"] = self.pat["items"] + new
        self.pat["error"] = ""
        self.pattern_refresh()

    def pattern_drop_items(self):
        self.pat.update(items=[], error="")
        self.pattern_refresh()

    def pattern_drop_centre(self):
        self.pat.update(centre=None, error="")
        self.pattern_refresh()

    def pattern_set_mode(self, mode):
        p = self.pat
        if p is not None and mode in ("point", "centroid") and mode != p["mode"]:
            p.update(mode=mode, centre=None, error="")
            self.pattern_refresh()

    def pattern_set(self, key, text):
        """A box of the panel was typed in: remember it and redraw the preview (the panel itself is not rebuilt, so typing goes on)."""
        if self.pat is not None and key in ("count", "f1", "f2"):
            self.pat[key] = text
            self.pat["error"] = ""                         # a message kept from a refused OK goes as soon as anything is changed
            self.redraw_dyn()

    def pattern_centre_xy(self):
        """Where the circular pattern turns: the picked point, or the centroid of the items (None until there is one)."""
        p = self.pat
        if p["mode"] == "centroid":
            return sk.centroid_xy(self.m, p["items"]) if p["items"] else None
        c = p["centre"]
        return tuple(self.m.pts[c[1]]) if c is not None and c[1] in self.m.pts else None

    def pattern_ready(self):
        p = self.pat
        return bool(p["items"]) and (p["kind"] == "lin" or self.pattern_centre_xy() is not None)

    def pattern_prompt(self):
        """(what to do next, "n of m")"""
        p = self.pat
        circ = p["kind"] == "circ"
        total = 3 if circ else 2
        if not p["items"]:
            return "Pick the items to copy", f"1 of {total}"
        if circ and self.pattern_centre_xy() is None:
            return "Pick the centre point", f"2 of {total}"
        return "Set the copies, then press OK", f"{total} of {total}"

    def pattern_values(self):
        """The numbers of the panel -> (copies, a, b, a_expr, b_expr) in mm / degrees (linear: the two steps; circular: the angle and b = 0),
        or the message saying what is wrong with them."""
        p = self.pat
        try:
            n = float(str(p["count"]).strip())
        except ValueError:
            return "The number of extra copies must be a whole number."
        if n != int(n) or n < 1:
            return "The number of extra copies must be a whole number, at least 1."
        n = int(n)
        try:
            if p["kind"] == "lin":
                (xa, ea), (xb, eb) = (self.eval_field(p["f1"], unitctl.label("Step X (mm)")), self.eval_field(p["f2"], unitctl.label("Step Y (mm)")))
                a, b = unitctl.from_disp(xa), unitctl.from_disp(xb)
                err = sk.pattern_error(n, "lin", a, b)
            else:
                a, ea = self.eval_field(p["f1"], "Angle between copies (deg)")
                b, eb = 0.0, None
                err = sk.pattern_error(n, "circ", a)
        except ValueError as ex:
            return str(ex)
        if err:
            return err
        if p["kind"] == "circ":
            c = self.pattern_centre_xy()
            pts = sk.entity_points(self.m, p["items"])
            if c is not None and pts and max(math.dist(self.m.pts[q], c) for q in pts) < 1e-9:
                return "Everything picked is at the centre, so there is nothing to turn. Pick another centre or other items."
        return n, a, b, ea, eb

    def pattern_info(self):
        """Everything the panel draws, as plain data (None when it is closed)."""
        p = self.pat
        if p is None:
            return None
        m = self.m
        items = p["items"]
        kinds = {"ln": "line", "ci": "circle", "ar": "arc"}
        if len(items) == 1:
            txt = self.describe_key(items[0])
        else:
            cnt = {}
            for k, _ in items:
                cnt[k] = cnt.get(k, 0) + 1
            txt = ", ".join(f"{n} {kinds[k]}{'s' if n > 1 else ''}" for k, n in cnt.items()) if items else ""
        circ = p["kind"] == "circ"
        info = {"kind": p["kind"], "title": "Circular Sketch Pattern" if circ else "Linear Sketch Pattern", "items": txt,
                "mode": p["mode"], "circ": circ, "count": p["count"], "f1": p["f1"], "f2": p["f2"]}
        info["prompt"], info["step"] = self.pattern_prompt()
        cxy = self.pattern_centre_xy()
        if p["mode"] == "centroid":
            info["centre"] = f"Centroid of the items ({unitctl.to_disp(cxy[0]):.4g}, {unitctl.to_disp(cxy[1]):.4g})" if cxy is not None else ""
        else:
            info["centre"] = self.describe_key(p["centre"]) if p["centre"] is not None and p["centre"][1] in m.pts else ""
        info["ready"] = self.pattern_ready()
        v = self.pattern_values() if info["ready"] else None
        info["error"] = (v if isinstance(v, str) else "") or p["error"]
        info["labels"] = ([("count", "Number of extra copies"), ("f1", unitctl.label("Step X (mm)")), ("f2", unitctl.label("Step Y (mm)"))] if not circ
                          else [("count", "Number of extra copies"), ("f1", "Angle between copies (deg)")])
        return info

    def pattern_ok(self):
        """OK: make the copies (one undoable edit, held to the originals) and close the panel."""
        p = self.pat
        if p is None:
            return False
        if not self.pattern_ready():
            p["error"] = "Pick the items to copy first." if not p["items"] else "Pick the centre point first."
            self.app.show_props()
            return False
        v = self.pattern_values()
        if isinstance(v, str):
            p["error"] = v
            self.app.say(v)
            self.app.show_props()
            return False
        n, a, b, ea, eb = v
        kind, items, mode, centre, state = p["kind"], list(p["items"]), p["mode"], p["centre"], p
        taken = list(self.app.doc.params)
        n0 = len(self.m.pts)

        def build(mm):
            if kind == "lin":
                res = sk.linear_pattern(mm, items, n, a, b, ea, eb, taken)
            else:
                cen = sk.add_centroid(mm, items) if mode == "centroid" else centre
                res = sk.circular_pattern(mm, items, n, a, cen, ea, taken)
            return res if isinstance(res, str) else None
        self.pat = None
        self.picks, self.hl, self.sel = [], set(), []
        if self.tool == "pattern":
            self.tool = "select"
        self.commit(build)
        self.app.sync_tool()
        if len(self.m.pts) <= n0:                          # nothing was made (commit said why): the panel comes back as it was
            self.pat = state
            self.tool = "pattern"
            self.pattern_refresh()
            return False
        what = "Linear" if kind == "lin" else "Circular"
        rep = self.rep
        free = f" The sketch still has {rep.dof} degree(s) of freedom (what you copied was not fully defined)." if rep is not None and rep.dof else ""
        self.app.say(f"{what} pattern made: {n} cop{'y' if n == 1 else 'ies'}, held to the original.{free}")
        return True

    def draw_pattern_prev(self):
        """The copies as they will be, drawn light on the sketch while the panel is open (plain geometry on a scratch copy of the sketch)."""
        p = self.pat
        if p is None or not p["items"] or self.m is None:
            return
        v = self.pattern_values()
        if isinstance(v, str):
            return
        n, a, b, _ea, _eb = v
        n = min(n, 200)
        circ = p["kind"] == "circ"
        cen = self.pattern_centre_xy() if circ else None
        if circ and cen is None:
            return
        key = (tuple(p["items"]), p["kind"], n, round(a, 9), round(b, 9), cen, len(self.m.pts), len(self.m.lns))
        if p.get("prev_key") != key:
            try:
                sm = copy.deepcopy(self.m)
                new = (sk.circular_pattern(sm, p["items"], n, a, cen, tie=False) if circ else sk.linear_pattern(sm, p["items"], n, a, b, tie=False))
                p["prev"] = [sk.polyline(sm, k, 48) for k in new if k[0] in ("ln", "ci", "ar")]
            except Exception:
                p["prev"] = []
            p["prev_key"] = key
        for pl in p["prev"]:
            self.polyline(pl, COL_PREVIEW, 2.0)

    def command_move(self):
        ents = self.sel
        if not ents:
            self.app.say("Select what to move first.")
            return
        r = ask_form(self.app, "Move entities", [(unitctl.label("Move X (mm)"), 0.0), (unitctl.label("Move Y (mm)"), 0.0)], evaluator=self.eval_field, names=self.suggest_names)
        if r:
            dx, dy = (unitctl.from_disp(x) for x in r[0])
            self.commit(lambda m: sk.move(m, [k for k in ents if k[0] != "con"], dx, dy))

    # ------------------------------------------------------------------ references to other sketches
    def earlier_sketches(self, with_later=False):
        """Sketches of the part that are built before this one: [(feature, model, frame)].  With_later also lists the ones after it that this
        sketch can be moved behind (see Document.move_blocker): picking from one of those moves this sketch in the feature tree."""
        doc, out, seen_self = self.app.doc, [], False
        for f in doc.features:
            if f["id"] == self.sk_id:
                seen_self = True
                continue
            if f["kind"] != "sketch" or f["id"] not in doc.models or f["id"] not in doc.planes:
                continue
            if seen_self and not (with_later and doc.move_blocker(self.sk_id, f["id"]) is None):
                continue
            out.append((f, doc.models[f["id"]], sketch_ext.frame(doc.planes[f["id"]])))
        return out

    def other_hit(self, px, py, kinds=None):
        """The geometry of another SHOWN sketch under the pixel (the sketch can be built before this one, or moved behind it):
        (distance px, feature, entity key, world point on it) or None.  Points first, then the closest line / arc / circle."""
        tol = settings.get("pick_px") * self.pl.devicePixelRatioF()
        best_pt = best = None
        for f, sm, sfr in self.earlier_sketches(with_later=True):
            if not self.app.sketch_shown(f):
                continue
            if kinds is None or "pt" in kinds:
                ids = list(sm.pts)
                if ids:
                    W = np.array([sketch_ext.lift(sfr, sm.pts[i]) for i in ids])
                    d = np.linalg.norm(self.to_screen(W) - np.array([px, py]), axis=1)
                    j = int(np.argmin(d))
                    if d[j] <= tol and (best_pt is None or d[j] < best_pt[0]):
                        best_pt = (float(d[j]), f, ("pt", ids[j]), W[j])
            for key in [("ln", i) for i in sm.lns] + [("ar", i) for i in sm.ars] + [("ci", i) for i in sm.cis]:
                if kinds is not None and key[0] not in kinds:
                    continue
                W = np.array([sketch_ext.lift(sfr, q) for q in sk.polyline(sm, key, 48)])
                dist, i, t = self.seg_dist(self.to_screen(W), px, py)
                if dist <= tol and (best is None or dist < best[0]):
                    best = (dist, f, key, W[i] + (W[i + 1] - W[i]) * t)
        return best_pt or best

    def pick_any(self, px, py, kinds=None):
        """Like pick(), and when nothing of this sketch is there, geometry of another shown sketch: it is brought into this sketch as a reference
        (a projected point / line, or - for an arc or circle - the point where it passes through this plane) and its key is returned."""
        if self.choose is not None and self.choose_click(px, py):
            return None
        self.prune_ext()                                           # references brought in earlier and never used
        own = self.pick(px, py, kinds)
        if own is not None or self.m is None:
            return own
        hit = self.other_hit(px, py, tuple(x for x in kinds if x != "sp") if kinds else kinds)
        if hit is None:
            return None
        _d, f, key, near = hit
        kind = {"pt": "pt", "ln": "ln", "ar": "pierce", "ci": "pierce"}[key[0]]
        return self.bring_in(kind, f, key, near)

    def bring_in(self, kind, f, key, near):
        """Add a reference to entity `key` of sketch feature `f` to this sketch (moving this sketch behind it in the tree when it is later).
        Returns the key of the new point / line in this sketch, or None (the reason is said)."""
        doc = self.app.doc
        moved = None
        if doc.index_of(f["id"]) > doc.index_of(self.sk_id):         # a sketch is built from what comes before it: move this one behind it
            self.app.snapshot()
            moved = doc.index_of(self.sk_id)
            doc.move_after(self.sk_id, f["id"])
            doc.rebuild()
        res = self.commit(lambda m: sketch_ext.add_reference(doc, self.sk_id, m, kind, f["id"], key, near, label=f["name"]))
        if moved is not None:
            if res is None:
                self.app.undo_pop()                                    # one Undo takes back the move and the reference together
                self.app.say(f"'{doc.feature(self.sk_id)['name']}' was moved behind '{f['name']}' in the feature tree so it can follow it.")
            else:                                                     # it did not work out: put the sketch back
                f_ = doc.features.pop(doc.index_of(self.sk_id))
                doc.features.insert(moved, f_)
                doc.rebuild()
                self.app.undo_pop()
                self.app.update_all(keep_props=False, light=True)
        if res is not None:
            return None
        rec = self.m.ext[-1]
        if kind == "pierce":
            try:
                hits = sketch_ext.crossings(doc, self.sk_id, rec)
            except sketch_ext.Lost:
                hits = []
            if len(hits) > 1:                                         # several crossings: the nearest is taken, the others can be clicked
                self.choose = {"rec": rec["pt"], "hits": [np.array(h) for h in hits]}
                self.app.say("The curve crosses this plane in several places: the nearest to your click is used. Click another highlighted crossing to use that one.")
            self.redraw()
        return ("pt", rec["pt"]) if kind in ("pt", "pierce") else ("ln", rec["ln"])

    def choose_click(self, px, py):
        """With several crossings shown: a click on one of them takes it. True when the click was used."""
        ch = self.choose
        pl = self.plane()
        if ch is None or pl is None:
            return False
        tol = 1.5 * settings.get("pick_px") * self.pl.devicePixelRatioF()
        scr = self.to_screen(np.array(ch["hits"]))
        d = np.linalg.norm(scr - np.array([px, py]), axis=1)
        j = int(np.argmin(d))
        self.choose = None
        if d[j] > tol:
            self.redraw()
            return False
        rec = next((r for r in self.m.ext if r.get("pt") == ch["rec"]), None)
        if rec is None:
            self.redraw()
            return True
        hit = ch["hits"][j]

        def build(m):
            r = next((x for x in m.ext if x.get("pt") == ch["rec"]), None)
            r["last"] = [float(v) for v in hit]
        self.commit(build)
        self.app.say("Crossing chosen. It stays on that crossing when the path changes.")
        return True

    def prune_ext(self):
        """Remove references nothing uses (the ones brought in for a relation that was not made)."""
        m = self.m
        if m is None or not m.ext:
            return
        keep = set(self.sel) | set(self.picks)
        if sketch_ext.prune(m, keep):
            self.app.doc.reports[self.sk_id] = sk.solve_model(m)
            self.app.doc.store_sketch(self.sk_id)
            self.app.update_all(keep_props=False, light=True)

    def pierce_apply(self):
        """The Pierce relation: a point of this sketch is held where a curve of another sketch passes through this plane (or on another
        sketch's point). A line against a line has too few degrees of freedom to be defined that way, so it is refused."""
        m = self.m
        a, b = self.picks[:2]
        ra, rb = sketch_ext.rec_of(m, a), sketch_ext.rec_of(m, b)
        if (ra is None) == (rb is None):
            return "Pick one thing of this sketch and one of another sketch (click the other sketch's line, arc, circle or point)."
        own, other, rec = (a, b, rb) if ra is None else (b, a, ra)
        if own[0] != "pt":
            return ("A line against a line cannot be fixed by a pierce relation: it does not have enough degrees of freedom. Pick a point of "
                    "this sketch (or put a point on the line first).")
        if other[0] == "ln":                                      # the projected line becomes the point where the line passes through the plane
            ent, label, near = tuple(rec["ent"]), rec.get("label"), rec.get("last")
            sketch_id = rec["sketch"]
            doc = self.app.doc

            def build(mm):
                r = sketch_ext.rec_of(mm, other)
                if r is None:
                    return "That reference is gone."
                sketch_ext.remove_record(mm, r)
                err = sketch_ext.add_reference(doc, self.sk_id, mm, "pierce", sketch_id, ent, near, label=label)
                if err:
                    return err
                c = mm.add_con("coincident", [own, ("pt", mm.ext[-1]["pt"])])
                c["pierce"] = True
                self.last_con = c["id"]
            res = self.commit(build, refresh=False)
            if res is None:
                self.app.update_all(keep_props=False, light=True)
            return res
        c_ref = ("pt", rec["pt"] if "pt" in rec else rec["pts"][0])

        def build2(mm):
            c = mm.add_con("coincident", [own, other])
            c["pierce"] = True
            self.last_con = c["id"]
        res = self.commit(build2, refresh=False)
        if res is None:
            self.app.update_all(keep_props=False, light=True)
        return res

    def command_convert(self):
        """Convert Entities: copy picked edges (or the outline of a picked face) of the part into the sketch, projected onto its plane.
        With nothing picked: every edge of the part that lies in the sketch plane.  The copies are fixed where they are AND follow the part: each keeps
        a reference to its edge (sketch_conv.py), so when the part changes the copy moves with it (and everything tied to it, an offset for one)."""
        solid = self.app.shown_solid()
        pl = self.plane()
        if solid is None or pl is None:
            self.app.say("There is no part to convert edges from.")
            return
        doc = self.app.doc
        o, xd, yd, zd = pl
        edges = []
        for ref in self.app.sel_edges:
            try:
                edges.append(doc.resolve_edge(ref, solid))
            except Exception:
                pass
        if not edges and self.app.sel_face is not None:
            try:
                edges = list(solid.faces()[self.app.sel_face["index"]].edges())
            except Exception:
                edges = []
        if not edges:
            for e in solid.edges():
                pts = np.array([tuple(e.position_at(t)) for t in np.linspace(0, 1, 9)])
                if np.max(np.abs((pts - o) @ zd)) <= 1e-6:
                    edges.append(e)
        if not edges:
            self.app.say("Pick edges or a face of the part first (click them in the view), then press Convert Entities.")
            return
        before = doc.solid_before(self.sk_id)                    # the copies follow the edge as it is in the part BEFORE this sketch

        def follow_ref(e):
            """A reference to the same edge in the part before this sketch (None when that part does not have it: a later feature made it)."""
            if before is None:
                return None
            try:
                ref = doc.edge_ref(e, solid)
                if before is not solid:
                    ref = doc.edge_ref(doc.resolve_edge(copy.deepcopy(ref), before), before)
                doc.resolve_edge(copy.deepcopy(ref), before)
                return ref
            except Exception:
                return None
        def runs_back(ref, uv):
            """True when the edge that the reference finds in the part before this sketch runs the other way round than the copy made from the edge `e` picked
            (the same edge can be met either way round, and the copy's start must stay its start when the reference is resolved again)."""
            if ref is None or before is None:
                return False
            try:
                edge = doc.resolve_edge(copy.deepcopy(ref), before)
                q = sketch_conv.to_plane((o, xd, yd, zd), sketch_conv.sample(edge, [0.0, 1.0]))
                same = float(np.linalg.norm(q[0] - uv[0]) + np.linalg.norm(q[1] - uv[-1]))
                back = float(np.linalg.norm(q[0] - uv[-1]) + np.linalg.norm(q[1] - uv[0]))
                return back < same - 1e-9
            except Exception:
                return False
        items = []
        for e in edges:
            pts = np.array([tuple(e.position_at(t)) for t in np.linspace(0, 1, 25)])
            uv = np.column_stack([(pts - o) @ xd, (pts - o) @ yd])
            ref_e = follow_ref(e)
            items.append((str(e.geom_type).split(".")[-1].upper(), uv, ref_e, runs_back(ref_e, uv)))
        approx, loose = [], []

        def build(m):
            made, n_conv0 = 0, len(m.conv)

            def spec(p):
                for i, q in m.pts.items():
                    if abs(q[0] - p[0]) < 1e-6 and abs(q[1] - p[1]) < 1e-6:
                        return ("pt", i)
                return (float(p[0]), float(p[1]))

            def have_line(a, b):
                if not (sk.is_ref(a) and sk.is_ref(b)):
                    return False
                return any({x, y} == {a[1], b[1]} for x, y in m.lns.values())

            def new_line(a, b, ref, t0, t1, back=False):
                lid = sk.add_line(m, spec(a), spec(b), auto=False)
                sketch_conv.hold(m, "ln", lid)
                if ref is not None:
                    if back:                                         # the reference is resolved running the other way: its end is this line's start
                        t0, t1 = 1.0 - t0, 1.0 - t1
                    sketch_conv.add_record(m, "seg", ref, lid, t0=float(t0), t1=float(t1))
                else:
                    loose.append(lid)
            for gt, uv, ref, back in items:
                if np.linalg.norm(uv[0] - uv[-1]) < 1e-9 and gt != "CIRCLE" and np.ptp(uv, axis=0).max() < 1e-9:
                    continue                                         # an edge seen end-on
                if gt == "LINE":
                    if np.linalg.norm(uv[0] - uv[-1]) < 1e-9:
                        continue
                    if not have_line(spec(uv[0]), spec(uv[-1])):
                        new_line(uv[0], uv[-1], ref, 0.0, 1.0, back)
                    made += 1
                    continue
                cc = sk.circumcircle(tuple(uv[3]), tuple(uv[10]), tuple(uv[19])) if gt == "CIRCLE" else None
                if cc is not None and np.max(np.abs(np.hypot(uv[:, 0] - cc[0][0], uv[:, 1] - cc[0][1]) - cc[1])) < 1e-5 * max(1.0, cc[1]):
                    if np.linalg.norm(uv[0] - uv[-1]) < 1e-6:
                        cid = sk.add_circle(m, spec(cc[0]), (cc[0][0] + cc[1], cc[0][1]))
                        sketch_conv.hold(m, "ci", cid)
                        if ref is not None:
                            sketch_conv.add_record(m, "ci", ref, cid)
                        else:
                            loose.append(cid)
                    else:
                        aid = sk.add_arc_3pt(m, spec(uv[0]), spec(uv[-1]), tuple(uv[12]))
                        if aid is not None:
                            sketch_conv.hold(m, "ar", aid)
                            if ref is not None:
                                sketch_conv.add_record(m, "ar", ref, aid)
                            else:
                                loose.append(aid)
                    made += 1
                    continue
                approx.append(gt)                                    # a curve that does not stay a circle / line in this plane: short pieces
                ts = np.linspace(0.0, 1.0, len(uv))
                for i, (a_, b_) in enumerate(zip(uv[:-1], uv[1:])):
                    if np.linalg.norm(a_ - b_) > 1e-9 and not have_line(spec(a_), spec(b_)):
                        new_line(a_, b_, ref, ts[i], ts[i + 1], back)
                made += 1
            if not made:
                return "Nothing could be converted."
            msg = f"Converted {made} edge(s)."
            if len(m.conv) > n_conv0:
                msg += " They follow the part."
            if approx:
                msg += " (A curved edge seen at an angle became short line segments.)"
            if loose:
                msg += f" {len(loose)} piece(s) belong to features after this sketch, so they stay where they are."
            self.app.say(msg)
        r = self.commit(build)
        if r is None:
            self.app.sel_edges, self.app.sel_face = [], None
            self.app.draw()

    # ------------------------------------------------------------------ drawing (a second VTK layer on top of the part)
    def layer(self):
        if self.ren is None:
            self.ren = vtkRenderer()
            self.ren.SetLayer(1)
            self.ren.InteractiveOff()
            rw = self.pl.render_window
            rw.SetNumberOfLayers(3)
            rw.AddRenderer(self.ren)
        self.ren.SetActiveCamera(self.pl.camera)
        return self.ren

    def drop(self, lst):
        if self.ren is not None:
            for a in lst:
                self.ren.RemoveActor(a)
        lst.clear()

    def clear_actors(self):
        self.drop(self.actors)
        self.drop(self.geo_actors)
        for lst in self.dim_actors.values():
            self.drop(lst)
        self.dim_actors = {}

    def actor(self, mesh, color, width=2.0, points=False):
        m = vtkPolyDataMapper()
        m.SetInputData(mesh)
        a = vtkActor()
        a.SetMapper(m)
        pr = a.GetProperty()
        pr.SetColor(*color)
        pr.SetLighting(False)
        if points:
            pr.SetPointSize(width)
            pr.SetRenderPointsAsSpheres(True)
        else:
            pr.SetLineWidth(width)
        self.layer().AddActor(a)
        (self._sink if self._sink is not None else self.actors).append(a)

    def polyline(self, uv, color, width=2.0):
        if len(uv) >= 2:
            self.actor(pv.lines_from_points(self.to_world(uv)), color, width)

    def fill(self, uv, color):
        """A filled flat polygon (an arrowhead or a dot)."""
        if len(uv) >= 3:
            w = self.to_world(np.asarray(uv, float))
            n = len(w)
            self.actor(pv.PolyData(w, faces=np.hstack([[n], np.arange(n)])), color, 1.0)

    def text(self, uv, s, color=COL_TAG, size=14):
        if vtkBillboardTextActor3D is None:
            return
        a = vtkBillboardTextActor3D()
        a.SetInput(s)
        a.SetPosition(*self.to_world(np.array([uv]))[0])
        tp = a.GetTextProperty()
        tp.SetFontSize(size)
        tp.SetColor(*color)
        tp.SetBold(True)
        a.SetDisplayOffset(6, 6)
        self.layer().AddActor(a)
        (self._sink if self._sink is not None else self.actors).append(a)

    def entity_color(self, key):
        m, rep = self.m, self.rep
        if key in self.sel or key in getattr(self, '_lit', ()):
            return COL_SEL, 4.0
        if key in sketch_ext.ext_keys(m):
            return COL_EXT, 2.5
        if key in m.constr:
            return COL_CONSTR, 1.5
        if rep is None:
            return COL_FREE, 3.0
        if rep.conflicts:
            return COL_BAD, 3.0
        k, i = key
        if k == "ci":
            free = i in rep.free_circles or m.cis[i]["c"] in rep.free_pts
        elif k == "ln":
            free = any(p in rep.free_pts for p in m.lns[i])
        elif k == "sp":
            free = any(p in rep.free_pts for p in m.sps[i]["pts"])
        else:
            a = m.ars[i]
            free = any(p in rep.free_pts for p in (a["c"], a["s"], a["e"]))
        return (COL_FREE if free else COL_FIXED), 3.0

    def tag_base(self, c):
        """The automatic place of a dimension's label (plane coordinates), or None."""
        m, t, refs = self.m, c["type"], c["refs"]
        try:
            if t in ("dim_h", "dim_v", "dim_len"):
                a, b = m._two_points(refs)
                return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            if t in ("dim_rad", "dim_dia"):
                k, i = refs[0]
                if k == "ci":
                    cc, r = m.pts[m.cis[i]["c"]], m.cis[i]["r"]
                else:
                    cc, r = m.pts[m.ars[i]["c"]], sk.arc_span(m, i)[1]
                return (cc[0] + 0.7 * r, cc[1] + 0.7 * r)
            if t == "dim_ang":
                I = m.line_intersection(refs)
                if I is not None:
                    m.ensure_angle(c)
                    d1, d2 = m._dir(refs[0][1]), m._dir(refs[1][1])
                    r1 = (c["s1"] * d1[0], c["s1"] * d1[1])
                    r2 = (c["s2"] * d2[0], c["s2"] * d2[1])
                    n1, n2 = math.hypot(*r1) or 1.0, math.hypot(*r2) or 1.0
                    bx, by = r1[0] / n1 + r2[0] / n2, r1[1] / n1 + r2[1] / n2
                    if math.hypot(bx, by) < 1e-9:                      # a straight angle: the normal of the first ray
                        bx, by = -r1[1] / n1, r1[0] / n1
                    nb = math.hypot(bx, by)
                    L = 0.3 * (n1 + n2) / 2
                    return (I[0] + bx / nb * L, I[1] + by / nb * L)
                pts = [p for k, i in refs for p in m.line_pts(i)]
                return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
        except Exception:
            return None
        return None

    def tag_anchor(self, c):
        """Where the label of a dimension is drawn (plane coordinates): its automatic place plus the offset it was dragged to."""
        sh = sk_dimlines.shapes(self, c)
        return None if sh is None else sh["label"]

    def draw_free_motion(self, rep, extk):
        """Show free motion: the points that can still move, lit up, each with an arrow along its free direction (two arrows,
        horizontal and vertical, when it is free in every direction).  Only points - lines, arcs and circles are never lit."""
        m = self.m
        L = 0.05 * self.view_height()
        ids = [i for i in rep.free_dirs if i in m.pts and i != 0 and ("pt", i) not in extk and not (m.p3 and m.p3_owner("pt", i))]
        if not ids:
            return
        self.actor(pv.PolyData(self.to_world(np.array([m.pts[i] for i in ids]))), COL_MOTION, 13.0, points=True)
        for i in ids:
            p = np.array(m.pts[i], float)
            for d in rep.free_dirs[i]:
                d = np.array(d, float)
                n = np.array([-d[1], d[0]])
                self.polyline(np.array([p - d * L, p + d * L]), COL_MOTION, 2.5)
                for s_ in (1, -1):
                    tip = p + s_ * d * L
                    self.fill([tip, tip - s_ * d * 0.35 * L + n * 0.18 * L, tip - s_ * d * 0.35 * L - n * 0.18 * L], COL_MOTION)

    def redraw(self):
        """Everything: geometry layer, dimension layer and dynamic layer."""
        if not self.active or pv is None:
            return
        self.clear_actors()
        m = self.m
        if m is None or self.plane() is None:
            return
        self.build_geo()
        self.build_dims()
        self.build_dyn()
        self.pl.render()

    def redraw_dyn(self):
        """Only the dynamic layer (cursor, rubber band, selection box): what a plain mouse move changes."""
        if not self.active or pv is None:
            return
        self.drop(self.actors)
        if self.m is None or self.plane() is None:
            return
        self.build_dyn()
        self.pl.render()

    def redraw_label(self, cid):
        """Only one dimension (its lines, arrowheads and label): what dragging that label changes.  Nothing else is touched."""
        if not self.active or pv is None:
            return
        c = self.m.con_by_id(cid) if self.m is not None else None
        if c is None or cid not in self.dim_actors:
            self.redraw()
            return
        self.drop(self.dim_actors[cid])
        self.tags = [t for t in self.tags if t[2] != cid]
        self.build_dim(c)
        self.pl.render()

    def build_dyn(self):
        self._sink = self.actors
        try:
            self.draw_preview()
        finally:
            self._sink = None

    def build_dims(self):
        self.tags = []
        self.dim_actors = {}
        for c in self.m.cons:
            self.build_dim(c)

    def build_dim(self, c):
        m = self.m
        if not (c["type"] in DIMS and c.get("grp") is None and self.app.vis["dims"]):
            return
        sh = sk_dimlines.shapes(self, c)
        a = None if sh is None else sh["label"]
        if a is None:
            return
        lst = self.dim_actors[c["id"]] = []
        self._sink = lst
        try:
            self.tags.append((a[0], a[1], c["id"]))
            sel_c = ("con", c["id"]) in self.sel
            drv = bool(c.get("driven"))
            for kind, pts, wd, rgb in sk_dimlines.primitives(sh, sk_dimlines.extent(m), sel_c, drv):
                if kind == "line":
                    self.polyline(pts, rgb, wd)
                else:
                    self.fill(pts, rgb)
            txt = f"{c.get('name', '')} = {disp(c['value'], c):.4g}"
            if drv:
                txt = f"({txt})"                                           # a measured (driven) dimension
            self.tag_len[c["id"]] = len(txt)
            self.text(a, txt, settings.rgb("dim_sel_color" if sel_c else "dim_driven_color" if drv else "dim_color"), int(round(settings.get("text_pt"))))
        finally:
            self._sink = None

    def build_geo(self):
        m = self.m
        self._sink = self.geo_actors
        try:
            self._build_geo(m)
        finally:
            self._sink = None

    def _build_geo(self, m):
        self._lit = set(self.hl) | set(self.picks)           # what a selected dimension (or a selected table row) measures, and what the panel has picked, lights up
        for k_, i_ in self.sel:
            if k_ == "con":
                c_ = m.con_by_id(i_)
                if c_:
                    self._lit |= {tuple(r) for r in c_["refs"]}
        L = 0.04 * self.view_height()
        self.polyline(np.array([(0, 0), (L, 0)]), AX_U, 2.5)
        self.polyline(np.array([(0, 0), (0, L)]), AX_V, 2.5)
        for key in self.keys():
            try:
                col, w = self.entity_color(key)
                self.polyline(sk.polyline(m, key, 48), col, w)
            except Exception:
                continue
        free, fixed, sel, extp = [], [], [], []
        rep = self.rep
        extk = sketch_ext.ext_keys(m)
        for i, p in m.pts.items():
            if i == 0:
                self.actor(pv.PolyData(self.to_world(np.array([p]))), COL_SEL if ("pt", 0) in self.sel else COL_ORIGIN, 11.0, points=True)
                continue
            if ("pt", i) in self.sel or ("pt", i) in getattr(self, '_lit', ()):
                sel.append(p)
            elif ("pt", i) in extk:
                extp.append(p)
            elif rep is not None and not rep.conflicts and i not in rep.free_pts:
                fixed.append(p)
            else:
                free.append(p)
        for pts, col, size in ((free, COL_FREE, 7.0), (fixed, COL_FIXED, 7.0), (extp, COL_EXT, 9.0), (sel, COL_SEL, 10.0)):
            if pts:
                self.actor(pv.PolyData(self.to_world(np.array(pts))), col, size, points=True)
        if getattr(self.app, "free_motion", False) and rep is not None and not rep.conflicts:
            self.draw_free_motion(rep, extk)
        if self.choose is not None and len(self.choose["hits"]) > 1:   # the crossings of a curve with this plane: click one
            self.actor(pv.PolyData(np.array(self.choose["hits"], float)), (1.0, 0.80, 0.10), 14.0, points=True)

    def draw_angle_prev(self):
        (a, b), refs = self.angle_prev
        m = self.m
        I = m.line_intersection(refs)
        if I is None:
            return
        d1, d2 = m._dir(refs[0][1]), m._dir(refs[1][1])
        r1, r2 = (a * d1[0], a * d1[1]), (b * d2[0], b * d2[1])
        n1, n2 = math.hypot(*r1) or 1.0, math.hypot(*r2) or 1.0
        L = 0.35 * (n1 + n2) / 2
        a1, a2 = math.atan2(r1[1], r1[0]), math.atan2(r2[1], r2[0])
        da = wrap_pi(a2 - a1)
        pts = [(I[0] + L * math.cos(a1 + da * k / 24), I[1] + L * math.sin(a1 + da * k / 24)) for k in range(25)]
        self.polyline(np.array([I] + pts + [I]), COL_SEL, 4.0)

    def draw_preview(self):
        self.draw_box()
        self.draw_texts()
        if self.pat is not None:
            self.draw_pattern_prev()
        if self.off is not None:
            self.draw_offset_prev()
        if self.angle_prev is not None:
            self.draw_angle_prev()
        c, t = self.cursor, self.tool
        if c is not None and t not in ("select", "box_select"):
            self.actor(pv.PolyData(self.to_world(np.array([c]))), (1.0, 0.55, 0.0) if self.snapped else (0.4, 0.4, 0.4),
                       11.0 if self.snapped else 7.0, points=True)
        if not self.pending or c is None:
            return
        m = self.m
        try:
            if t in CHAIN:
                self.polyline(np.array([self.coords(self.pending[-1]), c]), COL_PREVIEW, 2.0)
                return
            if t == "spline":
                pts = [tuple(self.coords(s)) for s in self.pending] + ([tuple(c)] if tuple(c) != tuple(self.coords(self.pending[-1])) else [])
                if len(pts) >= 2:
                    self.polyline(sc.spline_curve(pts, 10), COL_PREVIEW, 2.0)
                return
            if t == "arc_tangent":
                sm = copy.deepcopy(m)
                sk.add_arc_tangent(sm, self.pending[0][1], self.host, c)
                base = len(m.pts)
            elif t in DRAW and len(self.pending) < DRAW[t][0]:
                sm = sk.new_model()
                specs = [self.coords(s) for s in self.pending]
                n, fn, _ = DRAW[t]
                specs += [c] * (n - len(specs))
                fn(sm, specs, self)
                base = 0
            else:
                return
            for key in sk.all_keys(sm):
                if t == "arc_tangent" and (key in sk.all_keys(m)):
                    continue
                self.polyline(sk.polyline(sm, key, 48), COL_PREVIEW, 2.0)
            del base
        except Exception:
            pass

    def view_height(self):
        """Height of the view in mm (orthographic) - to size the little axes."""
        try:
            return 2.0 * self.pl.camera.GetParallelScale()
        except Exception:
            return 100.0


class SketchHook(QObject):
    """Qt mouse events on the 3D view while a sketch is open: a plain left click / drag belongs to the sketch tools; Alt+left (orbit),
    middle (pan), right (zoom) and the wheel go on to the 3D view as usual."""

    def __init__(self, plotter, ed):
        super().__init__(plotter)
        self.plotter, self.ed = plotter, ed
        self.down = False
        try:
            from PyQt6.QtWidgets import QWidget as _W
            for w in [plotter] + list(plotter.findChildren(_W)):
                w.installEventFilter(self)
        except Exception:
            pass

    def xy(self, obj, ev):
        r = obj.devicePixelRatioF()
        p = ev.position()
        return p.x() * r, (obj.height() - p.y() - 1) * r

    def eventFilter(self, obj, ev):
        ed = self.ed
        if not ed.active:
            return False
        try:
            t = ev.type()
            if t == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
                self.ed.app.shift = bool(ev.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier))
                self.down = ed.press(*self.xy(obj, ev))
                return self.down
            if t == QEvent.Type.MouseButtonDblClick and ev.button() == Qt.MouseButton.LeftButton:
                ed.double_click(*self.xy(obj, ev))
                return True
            if t == QEvent.Type.MouseMove:
                ed.move(*self.xy(obj, ev))
                return False
            if t == QEvent.Type.MouseButtonRelease and ev.button() == Qt.MouseButton.LeftButton and self.down:
                self.down = False
                ed.release(*self.xy(obj, ev))
                return True
        except Exception:
            import traceback
            self.down = False
            ed.app.say("Sketch tool failed: " + traceback.format_exc(limit=3))
        return False
