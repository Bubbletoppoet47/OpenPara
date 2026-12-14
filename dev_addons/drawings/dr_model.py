"""dr_model.py - the document of a drawing (no Qt here): the sheet, the models it shows (a copy of every part / assembly, so the file is self-contained), the views, and the
annotations.  Saved as an .opdraw file (JSON).

    Drawing()                                   a new drawing: Letter landscape, third-angle projection, no model, no view
    d.set_sheet(size, landscape, first_angle)   the standard sheet sizes only (dr_sheet.py)
    d.add_model(name, kind, data, src=None)     a copy of a part ("part": the JSON of a .gpd) or an assembly ("assembly": the JSON of a .gpa); -> its id.  src = the Workbench block it
                                                came from (a Drawing block takes its models from its wires)
    d.refresh_model(mid, data)                  the model changed: every view of it is projected again; -> the ids of the views
    d.add_view(mid, orient, center, scale=None, style="hlv")      a model view: Front, Back, Left, Right, Top, Bottom, Isometric, Trimetric, Dimetric, placed with the middle of its
                                                lines at `center` (mm on the sheet); the scale defaults to d.scale, the scale a new model view starts at
                                                (the first view sets it so the whole model fits); every view has a scale and a style of its own
    d.add_projected(parent, side, pos, style=None, scale=None, linked=False)     a view projected from `parent` to the "right" / "left" / "up" / "down" of it (third-angle: it
                                                shows the side you moved to; first-angle: the opposite side).  It is made from the direction of its parent, at its scale and style
                                                (or the ones given), and after that it is a view of its own, a model view (DRW-2): its own orientation, scale, style, position and
                                                turn; nothing that happens to the parent happens to it, except that every view is drawn again when the model changes.  linked=True
                                                is the view that still follows the pointer while it is being placed (kind "projected": aligned with its parent); d.detach_view(vid)
                                                puts it down
    d.move_view(vid, x, y)                      moves a view (a view that is still being placed only along its axis)
    d.turn_view(vid, quarters)                  turns the picture of a view on the sheet, like a sheet of paper: +1 = 90 degrees to the left, -1 = to the right (DRW-1); the
                                                orientation does not change; what is fixed to the view turns with it
    d.add_detail(parent, center, radius, pos=None, scale=None)     a DETAIL view (DRW-8): a circle of a model view (its centre in the parent's frame, its radius in model mm) shown
                                                again, clipped to the circle, at `scale` (the parent's x 2 until set) with its centre at `pos` on the sheet.  It has its parent's
                                                model, direction and style, a letter (A, B ...) and the name "Detail A"; the parent shows the circle and the letter, the detail
                                                says DETAIL A / SCALE 2:1.  Dimensions, marks, balloons and notes attach to it like to any view.  d.set_detail(vid, letter=, radius=),
                                                d.details_of(vid), d.detail_geometry(v), d.detail_label(v)
    d.set_scale(vid, s), d.set_style(vid, style), d.set_orient(vid, name)
    d.set_weights(vid, vis=None, hid=None)      the thickness of the visible / hidden edges of a view, mm on paper (WEIGHT_MIN..WEIGHT_MAX); d.weights(v) -> (vis, hid) (the default
                                                where the view has none of its own); d.set_weights_all(vis, hid) gives every view the same
    d.add_dim / add_mark / remove_annot         a dimension may be taken off a centerline (its refs carry "mark": the id of the centerline, dr_annot.mark_ref); removing the
                                                centerline removes those dimensions too (-> their ids)
    d.set_decimals(n) / d.decimals              how many decimals the dimensions of the document show (None: Auto, 4 significant digits and 2 decimals for an angle; else 0..5, the zeros
                                                kept); d.set_dim(aid, text=, dec=, est=, frac=) overrides the text of one dimension (text: what it says, "" / None: what it measures again),
                                                its own decimals (None: the document's), replaces its value by an estimate (est = {"step": 8 | 16 | 32, "side": "lower" |
                                                "upper"}: it says "~3 5/16″"; None: it measures again; typed text takes it off) or converts it to the fraction it is exactly on
                                                (frac = {"step": 8 | 16 | 32}: it says "9/16″", no ~; None: it measures again); the typed text is shown as typed
    d.convert_fractions(step=16)                every length dimension that is exactly on a step of an inch says that fraction (no ~); -> {"converted", "inexact", "typed", "angles"...}
                                                (the Convert button of the Annotation ribbon, DRW-15).  d.show_units: a length says its unit ("100 mm", 1.5″), on unless turned off
                                                (d.set_show_units(on)); typed text is never given one
    d.add_note / set_note / add_balloon / set_balloon_text / add_item / set_tip / move_item / drag_handle      notes, balloons and the lines, rectangles, circles and arcs of the sheet
    d.add_table(pos, rows=None, ...) / set_table / set_table_cells / set_table_format / merge_cells / unmerge_cells / paste_table / table_insert / table_remove / set_table_col      tables typed by hand (a bill of materials to start
                                                from); the cells are as wide and as tall as their text
    d.set_pattern(note, remove=False, a1=, s1=, c1=, a2=, s2=, c2=)     the Linear Note Pattern of a note: c1 notes s1 mm apart along a1 degrees, in c2 rows s2 mm apart along a2
    d.to_json() / Drawing.from_json(text)       the file; the lines of every view are in it (a drawing opens at once and shows without its models)

A view has: id, name ("Drawing View1"), kind ("model"; "projected" only while it is being placed; "detail"), model, orient (a standard orientation, or "Custom" for a direction that is none of
them: a view projected from an isometric one), turn (0..3 quarter turns to the left since the orientation was set), eye / up (the direction it looks from, and the direction that is
up on the sheet, in the model's frame), parent, side, origin (where the model's
origin is on the sheet, mm: the lines are drawn at origin + scale * point), scale (a number: 2 means 2:1, 0.5 means 1:2), style, geom (the projection), and, only when it was
changed, w_vis / w_hid (the thickness of its visible / hidden edges, mm: a view without them has the defaults, so a drawing from before keeps its look).  A detail view also has: of (the
id of the model view it is a detail of), region {"c": the centre of the circle as a point of the MODEL (a point of the parent's frame: right * x + up * y), "r": its radius, model mm} and
letter.  Its lines are the model's from the direction of its parent (kept the same: a detail turns with its parent, and goes when the parent looks another way); it shows only what is
inside the circle.
"""
import copy
import hashlib
import json
import math
import re

import dr_annot as A
import dr_fraction as F
import dr_geom as G
import dr_items as IT
import dr_proj as P
import dr_sheet as S

FORMAT = "openpara-drawing"
VERSION = 1
EXT = ".opdraw"

STYLES = [("wireframe", "Wireframe"), ("hlv", "Hidden Lines Visible"), ("hlr", "Hidden Lines Removed"), ("shaded_edges", "Shaded With Edges"), ("shaded", "Shaded")]
STYLE_KEYS = [k for k, _l in STYLES]
SHADED = ("shaded_edges", "shaded")                               # these show the surface (a picture), the others lines only
HIDDEN_LINES = ("wireframe", "hlv")                               # these need the hidden lines of the projection
WEIGHT_VIS = 0.50                                                 # the thickness of the visible edges of a view, mm on paper (the default; a view may have its own)
WEIGHT_HID = 0.25                                                 # the thickness of its hidden edges
WEIGHT_MIN, WEIGHT_MAX = 0.05, 2.0                                # the thinnest and the thickest a person may ask for
SCALES = [("1:1", 1.0), ("1:2", 0.5), ("1:4", 0.25), ("1:5", 0.2), ("1:10", 0.1), ("1:20", 0.05), ("1:50", 0.02), ("1:100", 0.01), ("2:1", 2.0), ("4:1", 4.0),
          ("5:1", 5.0), ("10:1", 10.0), ("20:1", 20.0), ("50:1", 50.0)]
FIT_FRACTION = 0.5                                                # the first view fills at most this much of the sheet's width and height
ANNOT = ("notes", "dims", "balloons", "marks", "lines", "tables")          # what is drawn on top of the views
SIDES = ("right", "left", "up", "down")
CUSTOM = "Custom"                                                 # the orientation of a view whose direction is none of the nine
TURN_TEXT = ("", "turned 90 degrees left", "turned 180 degrees", "turned 90 degrees right")
OPPOSITE = {"right": "left", "left": "right", "up": "down", "down": "up"}
DETAIL_FACTOR = 2.0                                               # a detail view starts at this many times the scale of its parent
DETAIL_LETTERS = "ABCDEFGHJKLMNPRTUVWY"                           # (not I, O, Q, S, X, Z: they are taken for 1, 0, 0, 5, a cross and 2)


class DrawingError(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------------------------- scales
def parse_scale(text):
    """'1:2' -> 0.5, '2:1' -> 2.0, '1' / '0.5' -> that number, '1/4' -> 0.25.  A scale must be over zero (DrawingError otherwise)."""
    t = str(text).strip().replace(" ", "")
    try:
        if ":" in t:
            a, b = t.split(":", 1)
            v = float(a) / float(b)
        elif "/" in t:
            a, b = t.split("/", 1)
            v = float(a) / float(b)
        else:
            v = float(t)
    except (ValueError, ZeroDivisionError):
        raise DrawingError(f"'{text}' is not a scale: type it like 1:2, 2:1 or 0.5.")
    if not (v > 0) or math.isinf(v):
        raise DrawingError(f"'{text}' is not a scale: it must be over zero.")
    return v


def scale_text(s):
    """0.5 -> '1:2', 2 -> '2:1', 1 -> '1:1', 0.4 -> '1:2.5'."""
    for t, v in SCALES:
        if abs(v - s) < 1e-9 * max(1.0, s):
            return t
    if s >= 1:
        return f"{s:.6g}:1"
    return f"1:{1.0 / s:.6g}"


def fit_scale(w, h, sheet_w, sheet_h):
    """The largest standard scale at which something w x h (mm, at 1:1) takes at most FIT_FRACTION of the sheet's width and height."""
    if w <= 0 or h <= 0:
        return 1.0
    want = min(FIT_FRACTION * sheet_w / w, FIT_FRACTION * sheet_h / h)
    best = min(v for _t, v in SCALES)
    for _t, v in SCALES:
        if v <= want + 1e-12 and v > best:
            best = v
    return best


_KEEP = object()                                                             # refresh_model: "the choice of configuration stays"


def model_hash(data):
    return hashlib.sha1(json.dumps(data, sort_keys=True, default=str).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------------------------------------------------------- the document
class Drawing:
    def __init__(self):
        self.sheet = {"size": S.DEFAULT, "landscape": True, "first_angle": False}
        self.models = []
        self.views = []
        self.notes, self.dims, self.balloons, self.marks, self.lines, self.tables = [], [], [], [], [], []
        self.counter = {"view": 0, "model": 0, "dim": 0, "mark": 0, "note": 0, "balloon": 0, "draw": 0, "table": 0}
        self.scale = 1.0                                          # what a new model view starts at (set by the first view); every view then has its own scale
        self.decimals = None                                      # decimals of the dimensions: None = Auto, or 0..A.DEC_MAX (a dimension may have its own: dim["dec"])
        self.show_units = True                                    # a length says its unit: "100 mm", 1.5″ (a drawing file without the key says it too)
        self.cache = {}                                           # model id -> its build123d shape (not saved)
        self._pcache = {}                                         # view id -> (its geom, the Projection made of it) (not saved)

    # ---- the sheet
    def sheet_dims(self):
        return S.dims(self.sheet["size"], self.sheet["landscape"])

    def set_sheet(self, size=None, landscape=None, first_angle=None):
        if size is not None:
            if size not in [s[0] for s in S.SIZES]:
                raise DrawingError(f"'{size}' is not a standard sheet size.")
            self.sheet["size"] = size
        if landscape is not None:
            self.sheet["landscape"] = bool(landscape)
        if first_angle is not None and bool(first_angle) != self.sheet["first_angle"]:
            self.sheet["first_angle"] = bool(first_angle)
            for v in self.views:                                  # a projected view shows the side it is on: the other projection shows the other side
                if v["kind"] == "projected":
                    self.reproject(v)

    def set_decimals(self, n):
        """How many decimals every dimension shows unless it has its own: None (Auto) or 0..A.DEC_MAX."""
        try:
            self.decimals = A.clean_dec(n)
        except ValueError as ex:
            raise DrawingError(str(ex))
        return self.decimals

    def set_show_units(self, on):
        """Whether a measured length says its unit ("100 mm", 1.5″).  Text that was typed over a dimension, fractions and angles are not changed."""
        self.show_units = bool(on)
        return self.show_units

    # ---- the models
    def model(self, mid):
        for m in self.models:
            if m["id"] == mid:
                return m
        raise DrawingError("That model is not in the drawing.")

    def model_of_src(self, src):
        return next((m for m in self.models if m.get("src") == src), None)

    def add_model(self, name, kind, data, src=None):
        if kind not in ("part", "assembly"):
            raise DrawingError("A drawing shows a part or an assembly.")
        self.counter["model"] += 1
        m = {"id": f"m{self.counter['model']}", "name": str(name), "kind": kind, "src": src, "data": data, "hash": model_hash(data)}
        self.models.append(m)
        return m["id"]

    def remove_model(self, mid):
        """The model and every view of it (and of those: the projected views)."""
        self.model(mid)
        for v in [v for v in self.views if v["model"] == mid]:
            if any(x["id"] == v["id"] for x in self.views):               # (it may have gone with its parent)
                self.remove_view(v["id"])
        self.models = [m for m in self.models if m["id"] != mid]
        self.cache.pop(mid, None)

    def shape(self, mid):
        """The build123d shape of a model (made once)."""
        if mid not in self.cache:
            import dr_geom
            m = self.model(mid)
            self.cache[mid] = dr_geom.shape_of(m["kind"], m["data"], m.get("config"))
        return self.cache[mid]

    def model_configs(self, mid):
        """What the Configuration box of a model shows: ([(id, name)], the name it is drawn in, the choice that is gone from the model or None).  (CFG-5)"""
        m = self.model(mid)
        import dr_geom
        return dr_geom.configs_of(m["kind"], m["data"], m.get("config"))

    def set_model_config(self, mid, spec):
        """Draw a model in another of its configurations (spec = {"id", "name"}, or None: as the model is): its views are projected again, and when the model cannot be built in it
        the drawing stays as it was.  The choice is kept by the configuration's id, so a rename or a new copy of the model does not lose it.  -> the ids of the views."""
        m = self.model(mid)
        if (m.get("config") or None) == (spec or None):
            return []
        return self.refresh_model(mid, m["data"], config=spec)

    def refresh_model(self, mid, data, name=None, config=_KEEP):
        """The model changed (a wired block changed): the views of it are projected again.  -> the ids of the views."""
        m = self.model(mid)
        old = (m["data"], m["hash"], m["name"], self.cache.get(mid), [(v, v["geom"], v["eye"], v["up"]) for v in self.views if v["model"] == mid],
               copy.deepcopy((self.dims, self.marks)), m.get("config"))
        m["data"], m["hash"] = data, model_hash(data)
        if name:
            m["name"] = str(name)
        if config is not _KEEP:
            m["config"] = config
        self.cache.pop(mid, None)
        out = []
        try:
            for v in list(self.views):
                if v["model"] == mid and v["kind"] != "detail":        # (a detail view is drawn again with its parent)
                    self.reproject(v)
                    out.append(v["id"])
            out += [d["id"] for d in self.views if d["kind"] == "detail" and d["model"] == mid]
        except Exception:                                          # the new model cannot be built: the drawing keeps the model and the views it had
            m["data"], m["hash"], m["name"] = old[0], old[1], old[2]
            if old[6] is None:
                m.pop("config", None)
            else:
                m["config"] = old[6]
            if old[3] is not None:
                self.cache[mid] = old[3]
            else:
                self.cache.pop(mid, None)
            for v, geom, eye, up in old[4]:
                v["geom"], v["eye"], v["up"] = geom, eye, up
            self.dims, self.marks = old[5]
            raise
        return out

    def sync_models(self, items):
        """A Drawing block of the Workbench: `items` = [{"src", "name", "kind", "data"}] is what is wired into the block now.  A model that is new is added, one whose data (or name)
        changed is refreshed (its views are drawn again; one that cannot be built is reported and left as it was), one that is no longer wired goes with its views.  A model that
        was not wired in (it came from a file) is left alone.  -> {"added", "refreshed", "removed": [names], "failed": [(name, message)], "lost": the number of dimensions and marks
        whose geometry is not in their view any more; "gone": [(model name, configuration)] only when a configuration the drawing was made on left the model}."""
        out = {"added": [], "refreshed": [], "removed": [], "failed": [], "lost": 0}
        want = {it["src"] for it in items}
        for m in [m for m in self.models if m.get("src") and m["src"] not in want]:
            self.remove_model(m["id"])
            out["removed"].append(m["name"])
        for it in items:
            m = self.model_of_src(it["src"])
            if m is None:
                self.add_model(it["name"], it["kind"], it["data"], src=it["src"])
                out["added"].append(it["name"])
            elif model_hash(it["data"]) != m["hash"] or m["name"] != it["name"]:
                try:
                    self.refresh_model(m["id"], it["data"], name=it["name"])
                    out["refreshed"].append(it["name"])
                    if m.get("config"):
                        _n, _shown, gone = self.model_configs(m["id"])
                        if gone:                                           # the configuration the drawing was made on is not in the model any more: it is drawn as the model is
                            m["config"] = None
                            out.setdefault("gone", []).append((it["name"], gone.get("name")))
                        elif _shown != m["config"].get("name"):            # found by its id under another name (a rename): the name kept beside the id follows
                            m["config"] = {**m["config"], "name": _shown}
                except (DrawingError, G.GeometryError) as ex:
                    out["failed"].append((it["name"], str(ex)))
        out["lost"] = len(self.lost_annots())
        return out

    # ---- the views
    def view(self, vid):
        for v in self.views:
            if v["id"] == vid:
                return v
        raise DrawingError("That view is not in the drawing.")

    def children(self, vid):
        return [v for v in self.views if v.get("parent") == vid]

    def details_of(self, vid):
        """The detail views of a view."""
        return [v for v in self.views if v.get("kind") == "detail" and v.get("of") == vid]

    def descendants(self, vid):
        out, todo = [], [vid]
        while todo:
            for c in self.children(todo.pop()):
                out.append(c)
                todo.append(c["id"])
        return out

    def _new_view(self, kind, mid, orient, eye, up, scale, style):
        if style not in STYLE_KEYS:
            raise DrawingError(f"'{style}' is not a display style.")
        self.counter["view"] += 1
        n = self.counter["view"]
        return {"id": f"v{n}", "name": f"Drawing View{n}", "kind": kind, "model": mid, "orient": orient, "turn": 0, "eye": [float(x) for x in eye], "up": [float(x) for x in up],
                "parent": None, "side": None, "origin": [0.0, 0.0], "scale": float(scale), "style": style, "geom": None}

    def project(self, v):
        """The lines of the view (from its model, direction and style)."""
        pr = P.project_axes(self.shape(v["model"]), v["eye"], v["up"], v["orient"], hidden=v["style"] in HIDDEN_LINES, mesh=v["style"] in SHADED)
        v["geom"] = pr.to_json()
        return pr

    def projection(self, v):
        """The lines of a view as a Projection (kept until the view is projected again)."""
        if v["geom"] is None:
            return self.project(v)
        hit = self._pcache.get(v["id"])
        if hit is not None and hit[0] is v["geom"]:
            return hit[1]
        pr = P.Projection.from_json(v["geom"])
        self._pcache[v["id"]] = (v["geom"], pr)
        return pr

    def bbox(self, v):
        """(xmin, ymin, xmax, ymax) of the view's visible lines on the SHEET (mm); of a detail view, of its circle."""
        if v.get("kind") == "detail":
            g = self.detail_geometry(v)
            return (g["c"][0] - g["r"], g["c"][1] - g["r"], g["c"][0] + g["r"], g["c"][1] + g["r"])
        x0, y0, x1, y1 = self.projection(v).bbox()
        s, (ox, oy) = v["scale"], v["origin"]
        return (ox + s * x0, oy + s * y0, ox + s * x1, oy + s * y1)

    def add_view(self, mid, orient, center, scale=None, style="hlv"):
        """A model view with the middle of its lines at `center` = (x, y) mm on the sheet."""
        eye, up, _r = P.view_axes(orient)
        if scale is None:
            first = not self.views
            scale = self.scale
            if first:                                             # the first view sets the scale a new view starts at: the whole model fits (and room for the projected views)
                pr = P.project_axes(self.shape(mid), eye, up, orient, hidden=False)
                x0, y0, x1, y1 = pr.bbox()
                w, h = self.sheet_dims()
                self.scale = scale = fit_scale(x1 - x0, y1 - y0, w, h)
        v = self._new_view("model", mid, orient, eye, up, scale, style)
        pr = self.project(v)
        x0, y0, x1, y1 = pr.bbox()
        v["origin"] = [float(center[0]) - v["scale"] * (x0 + x1) / 2.0, float(center[1]) - v["scale"] * (y0 + y1) / 2.0]
        self.views.append(v)
        return v

    def projected_axes(self, parent, side):
        """(eye, up) of the view projected from `parent` to its `side`."""
        eye, up, right = P.frame_of(parent["eye"], parent["up"])
        s = OPPOSITE[side] if self.sheet["first_angle"] else side
        if s == "right":
            return right, up
        if s == "left":
            return -right, up
        if s == "up":
            return up, -eye
        return -up, eye

    def add_projected(self, parent_id, side, pos, style=None, scale=None, linked=False):
        """A view projected from `parent_id` to its `side` ("right", "left", "up", "down"); `pos` = (x, y) where the person clicked: only the coordinate along the axis counts (the
        other is the parent's: the views are aligned), and the lines are put there by the middle.  It is a view of its own from then on (DRW-2: a model view that is free to move, to
        change orientation, scale, style and turn); linked=True keeps it tied to its parent, which is what a view needs while it is still following the pointer (detach_view lets go)."""
        if side not in SIDES:
            raise DrawingError(f"'{side}' is not a side: right, left, up or down.")
        par = self.view(parent_id)
        if par["kind"] == "detail":
            raise DrawingError("A detail view is not projected from: pick the view it is a detail of.")
        eye, up = self.projected_axes(par, side)
        v = self._new_view("projected", par["model"], "Projected", eye, up, par["scale"] if scale is None else float(scale), style or par["style"])
        v["parent"], v["side"] = par["id"], side
        for k in ("w_vis", "w_hid"):                               # it starts with the thickness of its parent's edges, like its scale and style
            if k in par:
                v[k] = par[k]
        pr = self.project(v)
        x0, y0, x1, y1 = pr.bbox()
        s = v["scale"]
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        if side in ("right", "left"):
            v["origin"] = [float(pos[0]) - s * cx, par["origin"][1]]
        else:
            v["origin"] = [par["origin"][0], float(pos[1]) - s * cy]
        self.views.append(v)
        if not linked:
            self.detach_view(v["id"])
        return v

    def orient_name_of(self, eye, up, tol=1e-6):
        """The standard orientation that looks along `eye` with `up` on top of the sheet, or "Custom"."""
        for name in P.ORIENTATIONS:
            e, u, _r = P.view_axes(name)
            if all(abs(float(x) - float(y)) <= tol for x, y in zip(e, eye)) and all(abs(float(x) - float(y)) <= tol for x, y in zip(u, up)):
                return name
        return CUSTOM

    def detach_view(self, vid):
        """A view that was projected from another one becomes a view of its own (a model view): nothing ties it to its parent any more.  Its orientation is the standard one it
        looks along (a view to the right of the Front view is the Right view), or "Custom"."""
        v = self.view(vid)
        if v["kind"] == "projected":
            v["orient"] = self.orient_name_of(v["eye"], v["up"])
            v["kind"], v["parent"], v["side"] = "model", None, None
        return v

    # ---- detail views
    def detail_letter(self):
        """The next letter that no detail view has: A, B, C ... then A1, B1 ..."""
        used = {v.get("letter") for v in self.views if v.get("kind") == "detail"}
        k = 0
        while True:
            t = DETAIL_LETTERS[k % len(DETAIL_LETTERS)] + (str(k // len(DETAIL_LETTERS)) if k >= len(DETAIL_LETTERS) else "")
            if t not in used:
                return t
            k += 1

    @staticmethod
    def _frame_point(v, c3):
        """Where a point of the model is in the frame of a view: (x, y) in model mm, the view's own frame (x to the right, y up)."""
        _eye, up, right = P.frame_of(v["eye"], v["up"])
        return (float(sum(a * b for a, b in zip(c3, right))), float(sum(a * b for a, b in zip(c3, up))))

    def detail_geometry(self, v):
        """The circle of a detail view, on the sheet (mm): {"c": its centre, "r": its radius} where the detail is, {"pc", "pr"} where it is on the parent (the boundary that is drawn there)."""
        par = self.view(v["of"])
        reg = v["region"]
        fx, fy = self._frame_point(v, reg["c"])
        px, py = self._frame_point(par, reg["c"])
        s, (ox, oy) = v["scale"], v["origin"]
        ps, (pox, poy) = par["scale"], par["origin"]
        return {"c": (ox + s * fx, oy + s * fy), "r": s * reg["r"], "pc": (pox + ps * px, poy + ps * py), "pr": ps * reg["r"], "frame": (fx, fy)}

    def frame_box(self, v):
        """(xmin, ymin, xmax, ymax) of what a view shows, in its own frame (model mm): its lines; of a detail view, its circle.  A dimension is placed against this box."""
        if v.get("kind") == "detail":
            fx, fy = self._frame_point(v, v["region"]["c"])
            r = v["region"]["r"]
            return (fx - r, fy - r, fx + r, fy + r)
        return self.projection(v).bbox()

    def clip_of(self, v):
        """The circle a detail view is cut to, in its own frame: (x, y, r) model mm; None for a view that is not cut."""
        if v.get("kind") != "detail":
            return None
        fx, fy = self._frame_point(v, v["region"]["c"])
        return (fx, fy, float(v["region"]["r"]))

    def detail_label(self, v):
        """The two lines under a detail view: ('DETAIL A', 'SCALE 2:1')."""
        return (f"DETAIL {v['letter']}", f"SCALE {scale_text(v['scale'])}")

    def add_detail(self, parent_id, center, radius, pos=None, scale=None):
        """A detail view of the circle at `center` = (x, y) of the parent's own frame (model mm) with radius `radius` (model mm).  It starts at DETAIL_FACTOR times the scale of its parent
        (or `scale`), with the middle of its circle at `pos` on the sheet (beside the parent when none is given).  -> the view."""
        par = self.view(parent_id)
        if par["kind"] != "model":
            raise DrawingError("A detail view is made from a model view: pick a view that is down on the sheet, not a detail view.")
        r = float(radius)
        if not (r > 0) or math.isinf(r):
            raise DrawingError("The circle of a detail view needs a radius over zero.")
        _eye, up, right = P.frame_of(par["eye"], par["up"])
        c3 = [float(x) for x in (right * float(center[0]) + up * float(center[1]))]
        sc = par["scale"] * DETAIL_FACTOR if scale is None else (parse_scale(scale) if isinstance(scale, str) else float(scale))
        if not (sc > 0):
            raise DrawingError("A scale must be over zero.")
        v = self._new_view("detail", par["model"], par["orient"], par["eye"], par["up"], sc, par["style"])
        v["turn"] = int(par.get("turn", 0))
        v["of"], v["region"], v["letter"] = parent_id, {"c": c3, "r": r}, self.detail_letter()
        v["name"] = f"Detail {v['letter']}"
        for k in ("w_vis", "w_hid"):
            if k in par:
                v[k] = par[k]
        self.project(v)
        if pos is None:                                            # beside its parent, to the right
            g0 = self.bbox(par)
            pos = (g0[2] + sc * r + 12.0, (g0[1] + g0[3]) / 2.0)
        fx, fy = self._frame_point(v, c3)
        v["origin"] = [float(pos[0]) - sc * fx, float(pos[1]) - sc * fy]
        self.views.append(v)
        return v

    def set_detail(self, vid, letter=None, radius=None):
        """The letter (A, B ...: up to three characters, one for each detail view) and / or the radius (model mm) of a detail view; its circle stays where it is."""
        v = self.view(vid)
        if v.get("kind") != "detail":
            raise DrawingError("That is not a detail view.")
        if letter is not None:
            t = str(letter).strip().upper()
            if not t or len(t) > 3 or not re.fullmatch(r"[A-Z0-9]+", t):
                raise DrawingError("The letter of a detail view is one to three letters or digits, like A.")
            if any(w.get("kind") == "detail" and w["id"] != vid and w.get("letter") == t for w in self.views):
                raise DrawingError(f"Another detail view is already called {t}.")
        if radius is not None:
            r = float(radius)
            if not (r > 0) or math.isinf(r):
                raise DrawingError("The radius of the circle must be over zero.")
        if letter is not None:
            if v["name"] == f"Detail {v['letter']}":
                v["name"] = f"Detail {t}"
            v["letter"] = t
        if radius is not None:
            v["region"]["r"] = r
        return v

    def turn_view(self, vid, quarters):
        """Turns the picture of a view on the sheet by `quarters` quarter turns, like a piece of paper: +1 = 90 degrees to the left (counter-clockwise), -1 = to the right; it can be
        done again and again.  The orientation (Isometric, Front ...) does not change; the view stays where its middle is.  The dimensions and marks of the view, its balloons and the leaders
        of notes that point into it turn with it, and so do its detail views.  -> the view."""
        v = self.view(vid)
        if v["kind"] == "detail":
            raise DrawingError("A detail view turns with its parent: turn the view it is a detail of.")
        if v["kind"] != "model":
            raise DrawingError("Put the view down first.")
        q = int(quarters) % 4
        if q == 0:
            return v
        self._turn_by(v, q)
        for det in self.details_of(vid):                           # (the circle is a place of the model: a detail looks the way its parent looks, turned the same)
            self._turn_by(det, q)
        return v

    def _turn_by(self, v, q):
        vid = v["id"]
        steps = [-1] if q == 3 else [1] * q
        bx0, by0, bx1, by1 = self.bbox(v)
        centre = ((bx0 + bx1) / 2.0, (by0 + by1) / 2.0)                 # (the middle of the lines on the sheet: it does not move)
        for st in steps:
            _eye, up, right = P.frame_of(v["eye"], v["up"])
            v["up"] = [float(x) for x in (right if st > 0 else -right)]
            for a in self.dims + self.marks:
                if a.get("view") == vid:
                    A.turn_annot(a, st)
            for n in self.notes:
                ld = n.get("leader")
                if ld and ld.get("view") == vid:
                    ld["p"] = list(A._rot(ld["p"], st))
            for b in self.balloons:
                if b.get("view") == vid:
                    b["tip"] = list(A._rot(b["tip"], st))
                    dx, dy = b["pos"][0] - centre[0], b["pos"][1] - centre[1]
                    rx, ry = A._rot((dx, dy), st)
                    b["pos"] = [centre[0] + rx, centre[1] + ry]
        v["turn"] = (int(v.get("turn", 0)) + q) % 4
        pr = self.project(v)
        s = v["scale"]
        if v["kind"] == "detail":                                  # the middle of its circle stays
            fx, fy = self._frame_point(v, v["region"]["c"])
            v["origin"] = [centre[0] - s * fx, centre[1] - s * fy]
        else:
            x0, y0, x1, y1 = pr.bbox()
            v["origin"] = [centre[0] - s * (x0 + x1) / 2.0, centre[1] - s * (y0 + y1) / 2.0]
        self._annots_follow(v, True)

    def side_of(self, parent_id, pos):
        """Which side of the parent a click at `pos` is on: the larger of the horizontal and the vertical distance from the middle of its lines decides."""
        x0, y0, x1, y1 = self.bbox(self.view(parent_id))
        dx, dy = pos[0] - (x0 + x1) / 2.0, pos[1] - (y0 + y1) / 2.0
        if abs(dx) >= abs(dy):
            return "right" if dx >= 0 else "left"
        return "up" if dy >= 0 else "down"

    def reproject(self, v):
        """The lines of a view again (the model, the style, the sheet's projection changed); a projected view takes the direction its side now means."""
        before = (v["eye"], v["up"])
        if v["kind"] == "projected":
            par = self.view(v["parent"])
            eye, up = self.projected_axes(par, v["side"])
            v["eye"], v["up"] = [float(x) for x in eye], [float(x) for x in up]
        elif v["kind"] == "detail":                                # it looks the way its parent looks
            par = self.view(v["of"])
            v["eye"], v["up"], v["turn"] = list(par["eye"]), list(par["up"]), int(par.get("turn", 0))
        self.project(v)
        same = _same_dir(before, (v["eye"], v["up"]))
        self._annots_follow(v, same)
        for c in self.children(v["id"]):
            self.reproject(c)
        for det in self.details_of(v["id"]):
            if same:
                self.reproject(det)
            else:                                                  # the circle was of the old direction: it has nothing to show now
                self.remove_view(det["id"])

    def move_view(self, vid, x, y):
        """Puts the ORIGIN of a view's lines at (x, y)... as a move: a model view goes where it is put; a projected view only along its axis (the other coordinate stays the
        parent's).  The views projected from it move with it."""
        v = self.view(vid)
        ox, oy = v["origin"]
        nx, ny = float(x), float(y)
        if v["kind"] == "projected":
            par = self.view(v["parent"])
            if v["side"] in ("right", "left"):
                ny = par["origin"][1]
            else:
                nx = par["origin"][0]
        dx, dy = nx - ox, ny - oy
        v["origin"] = [nx, ny]
        for c in self.descendants(vid):
            c["origin"] = [c["origin"][0] + dx, c["origin"][1] + dy]
        return dx, dy

    def center_view(self, vid, x, y):
        """Moves a view so that the middle of its lines is at (x, y) (a projected view only along its axis); -> the step it made."""
        x0, y0, x1, y1 = self.bbox(self.view(vid))
        return self.shift_view(vid, x - (x0 + x1) / 2.0, y - (y0 + y1) / 2.0)

    def shift_view(self, vid, dx, dy):
        """Moves a view by (dx, dy) as the mouse does (a projected view only along its axis); -> the step it made."""
        v = self.view(vid)
        return self.move_view(vid, v["origin"][0] + dx, v["origin"][1] + dy)

    def set_scale(self, vid, scale):
        """A new scale for a view: the middle of its lines stays; a projected view stays in line with its parent, and the views projected from it stay in line with it."""
        v = self.view(vid)
        s = parse_scale(scale) if isinstance(scale, str) else float(scale)
        if not (s > 0):
            raise DrawingError("A scale must be over zero.")
        if v["kind"] == "detail":                                  # the middle of its circle stays where it is
            g = self.detail_geometry(v)
            v["scale"] = s
            fx, fy = self._frame_point(v, v["region"]["c"])
            v["origin"] = [g["c"][0] - s * fx, g["c"][1] - s * fy]
            return s
        c0 = self.bbox(v)
        mid = ((c0[0] + c0[2]) / 2.0, (c0[1] + c0[3]) / 2.0)
        v["scale"] = s
        pr = self.projection(v)
        x0, y0, x1, y1 = pr.bbox()
        v["origin"] = [mid[0] - s * (x0 + x1) / 2.0, mid[1] - s * (y0 + y1) / 2.0]           # the middle of the lines stays where it was
        self._align(v)
        return s

    def _align(self, v):
        """A projected view has the origin of its model in line with its parent's (the cross coordinate); the views projected from it follow in turn."""
        if v["kind"] == "projected":
            par = self.view(v["parent"])
            if v["side"] in ("right", "left"):
                v["origin"][1] = par["origin"][1]
            else:
                v["origin"][0] = par["origin"][0]
        for c in self.children(v["id"]):
            self._align(c)

    def set_style(self, vid, style):
        if style not in STYLE_KEYS:
            raise DrawingError(f"'{style}' is not a display style.")
        v = self.view(vid)
        old = v["style"]
        v["style"] = style
        if (old in HIDDEN_LINES) != (style in HIDDEN_LINES) or (style in SHADED and not self.projection(v).mesh):       # the hidden lines or the triangles are needed (or not) by this style
            self.project(v)
        elif style not in SHADED and v["geom"] is not None and v["geom"].get("mesh"):                                    # the triangles are not needed: the file does not carry them
            v["geom"] = {k: val for k, val in v["geom"].items() if k != "mesh"}

    @staticmethod
    def weights(v):
        """(visible, hidden) thickness of the edges of a view, mm on paper; the defaults where the view has none of its own (or a damaged one)."""
        return _weight(v.get("w_vis"), WEIGHT_VIS), _weight(v.get("w_hid"), WEIGHT_HID)

    def set_weights(self, vid, vis=None, hid=None):
        """The thickness of the visible and / or hidden edges of a view (None leaves it as it is); -> (vis, hid).  A value that is the default is not stored."""
        v = self.view(vid)
        new = {}
        for key, val, name in (("w_vis", vis, "visible"), ("w_hid", hid, "hidden")):
            if val is None:
                continue
            try:
                f = float(val)
            except (TypeError, ValueError):
                raise DrawingError(f"The thickness of the {name} edges must be a number.")
            if not (WEIGHT_MIN - 1e-9 <= f <= WEIGHT_MAX + 1e-9):
                raise DrawingError(f"The thickness of the {name} edges must be between {WEIGHT_MIN:g} and {WEIGHT_MAX:g} mm.")
            new[key] = round(min(WEIGHT_MAX, max(WEIGHT_MIN, f)), 3)
        for key, f in new.items():
            default = WEIGHT_VIS if key == "w_vis" else WEIGHT_HID
            if abs(f - default) < 1e-9:
                v.pop(key, None)
            else:
                v[key] = f
        return self.weights(v)

    def set_weights_all(self, vis, hid):
        """Every view gets the same thickness (both given)."""
        if not self.views:
            raise DrawingError("There is no view in the drawing.")
        for v in self.views:                                       # (checked on the first, so that a bad value changes none)
            self.set_weights(v["id"], vis, hid)
        return self.weights(self.views[0])

    def set_orient(self, vid, name):
        v = self.view(vid)
        if v["kind"] == "detail":
            raise DrawingError("A detail view looks the way its parent looks: change the orientation of the view it is a detail of.")
        if v["kind"] != "model":
            raise DrawingError("A projected view looks along its parent: change the orientation of the parent.")
        eye, up, _r = P.view_axes(name)
        before = (v["eye"], v["up"])
        v["orient"], v["turn"], v["eye"], v["up"] = name, 0, [float(x) for x in eye], [float(x) for x in up]          # (a standard orientation starts upright)
        self.project(v)
        same = _same_dir(before, (v["eye"], v["up"]))
        self._annots_follow(v, same)
        for c in self.children(vid):
            self.reproject(c)
        for det in self.details_of(vid):                           # a circle of the old direction: it goes when the view looks another way (and comes back with Undo)
            if same:
                det["turn"] = 0
                self.reproject(det)
            else:
                self.remove_view(det["id"])

    def remove_view(self, vid):
        """The view, the views projected from it and its detail views."""
        self.view(vid)
        gone = {vid} | {c["id"] for c in self.descendants(vid)}
        while True:                                                # (the details of the views that go, and of those: a detail has none)
            more = {d["id"] for d in self.views if d.get("kind") == "detail" and d.get("of") in gone and d["id"] not in gone}
            if not more:
                break
            gone |= more
        for n in self.notes:                                       # a leader that pointed into a view that goes keeps pointing at the same place on the sheet
            if n.get("leader") and n["leader"].get("view") in gone:
                self._leader_to_sheet(n)
        self.views = [v for v in self.views if v["id"] not in gone]
        for k in ("notes", "dims", "balloons", "marks"):
            setattr(self, k, [a for a in getattr(self, k) if a.get("view") not in gone])

    # ---- dimensions and marks (what is drawn on a view; dr_annot.py)
    def annots(self, vid=None):
        """The dimensions and marks (of one view)."""
        return [a for a in self.dims + self.marks if vid is None or a.get("view") == vid]

    def sheet_items(self):
        """Everything that is drawn over the views, in the order it is painted: dimensions, marks, balloons, notes, drawing items, tables."""
        return self.dims + self.marks + self.balloons + self.notes + self.lines + self.tables

    def annot(self, aid):
        for a in self.sheet_items():
            if a.get("id") == aid:
                return a
        raise DrawingError("That item is not on the drawing.")

    def add_dim(self, vid, refs, kind=None, mode=None):
        """A dimension on a view from what was picked on it (A.pick: points, lines, circles, arcs in the view's frame); -> the dimension.  `kind` ("linear", "diameter", "radius",
        "angle") and, for a linear one, `mode` ("h", "v", "a": horizontal, vertical, along the picks) are what the person chose; without them the picks decide (A.kind_for) and a
        linear dimension goes along the picks.  Where it is drawn comes from place_annot."""
        v = self.view(vid)
        for r in refs:                                             # a dimension taken off a centerline: the centerline has to be on this view (and found)
            if r.get("mark") and not any(m.get("id") == r["mark"] and m.get("view") == vid and not m.get("lost") for m in self.marks):
                raise DrawingError("That centerline is not on this view any more.")
        d = A.new_dim(refs, self.frame_box(v), kind, mode)
        if d is None:
            raise DrawingError("That does not make a dimension: pick a line, a circle, two points, a point and a line, or two lines.")
        self.counter["dim"] += 1
        d["id"], d["view"] = f"d{self.counter['dim']}", vid
        self.dims.append(d)
        return d

    def add_mark(self, vid, refs):
        """A center mark (one circle or arc) or a centerline (two parallel lines) on a view; -> the mark."""
        v = self.view(vid)
        kind = A.mark_kind_for(refs)
        if kind is None:
            raise DrawingError("A center mark goes on a circle or an arc, a centerline between two parallel lines.")
        m = A.new_mark(kind, refs, self.frame_box(v))
        self.counter["mark"] += 1
        m["id"], m["view"] = f"k{self.counter['mark']}", vid
        self.marks.append(m)
        return m

    def place_annot(self, aid, pointer, number=False):
        """Draws a dimension where the pointer is (sheet mm).  `number`: the pointer holds the number of an angle (it slides along the arc: A.place)."""
        a = self.annot(aid)
        if "refs" in a and a.get("type") in ("linear", "diameter", "radius", "angle"):
            v = self.view(a["view"])
            A.place(a, v["scale"], v["origin"], pointer, number)
        return a

    def set_dim(self, aid, text=False, dec=False, est=False, frac=False):
        """Changes what a dimension says: `text` is what the person typed over the measurement (None or blank: it says what it measures again), `dec` is its own number of decimals
        (None: the document's), `est` replaces its value by an estimate, {"step": 8 | 16 | 32, "side": "lower" | "upper"}: it then says "~3 5/16″" (None: it says what it measures again;
        an angle has none), `frac` converts it to the fraction it is exactly on, {"step": 8 | 16 | 32}: it then says "9/16″", with no ~, because nothing is estimated (None: it says what
        it measures again; an angle has none).  Text typed over a dimension takes the estimate and the conversion off it, and one of them takes the other off.  Whatever is left False
        stays.  -> the dimension."""
        a = self.annot(aid)
        if a.get("type") not in ("linear", "diameter", "radius", "angle"):
            raise DrawingError("That is not a dimension.")
        typed_now = (str(a.get("text") or "").strip() if text is False else str(text or "").strip())
        if est is not False and est is not None:
            if a["type"] == "angle":
                raise DrawingError("An angle has no nearest fraction of an inch.")
            e = F.clean_est(est)
            if e is None:
                raise DrawingError("An estimate is 1/8, 1/16 or 1/32 of an inch, the fraction below or above.")
            est = e
            if typed_now:
                raise DrawingError("This dimension has text typed over it.  Reset it to measured first.")
        if frac is not False and frac is not None:
            if a["type"] == "angle":
                raise DrawingError("An angle has no fraction of an inch.")
            fr = F.clean_frac(frac)
            if fr is None:
                raise DrawingError("A fraction is in eighths, sixteenths or thirty-seconds of an inch.")
            frac = fr
            if typed_now:
                raise DrawingError("This dimension has text typed over it.  Reset it to measured first.")
        if dec is not False:
            try:
                k = A.clean_dec(dec)
            except ValueError as ex:
                raise DrawingError(str(ex))
        if text is not False:
            t = None if text is None else str(text).strip()
            if t:
                a["text"] = t
                a.pop("est", None)                                 # (typed text is what it says now)
                a.pop("frac", None)
            else:
                a.pop("text", None)
        if est is not False:
            if est is None:
                a.pop("est", None)
            else:
                a["est"] = est
                a.pop("frac", None)                                # (an estimate and a conversion are two ways of saying it: the last one wins)
        if frac is not False:
            if frac is None:
                a.pop("frac", None)
            else:
                a["frac"] = frac
                a.pop("est", None)
        if dec is not False:
            if k is None:
                a.pop("dec", None)
            else:
                a["dec"] = k
        return a

    def convert_fractions(self, step=None):
        """Every length dimension (linear, diameter, radius) that is exactly on a step of an inch (`step`: 8, 16 or 32; 16 when not given: eighths and quarters are on it too) now says
        that fraction, with no ~.  Left as they are: angles, dimensions with text typed over them, lost ones, and the ones that are not on the step (an estimate is for those).
        -> {"converted": how many were changed, "already": how many were converted before and still are, "inexact": not on the step, "typed": text typed over them, "total": length dimensions}."""
        st = F.CONVERT_STEP if step is None else int(step)
        if st not in F.STEPS:
            raise DrawingError("A fraction is in eighths, sixteenths or thirty-seconds of an inch.")
        out = {"converted": 0, "already": 0, "inexact": 0, "typed": 0, "total": 0}
        for a in self.dims:
            if a.get("type") not in ("linear", "diameter", "radius") or a.get("lost"):
                continue
            out["total"] += 1
            if str(a.get("text") or "").strip():
                out["typed"] += 1
                continue
            try:
                exact = F.is_exact(A.value(a), st)
            except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError):
                out["inexact"] += 1
                continue
            if not exact:
                out["inexact"] += 1
                continue
            if F.clean_frac(a.get("frac")) == {"step": st} and not a.get("est"):
                out["already"] += 1
                continue
            a["frac"] = {"step": st}
            a.pop("est", None)
            out["converted"] += 1
        return out

    def remove_annot(self, aid):
        """Takes an item off the drawing.  A centerline that goes takes the dimensions that were taken off it (they measure from nothing now); -> the ids of those dimensions."""
        a = self.annot(aid)
        gone = []
        if a.get("type") == "centerline":
            gone = [x["id"] for x in self.dims if any(r.get("mark") == aid for r in x.get("refs", []))]
        for k in ("dims", "marks", "balloons", "notes", "lines", "tables"):
            setattr(self, k, [x for x in getattr(self, k) if x.get("id") != aid and x.get("id") not in gone])
        return gone

    def lost_annots(self):
        """The dimensions and marks whose geometry is not in the model any more."""
        return [a for a in self.dims + self.marks if a.get("lost")]

    def dim_shape(self, a, width=None):
        """The lines and the number of a dimension or mark on the sheet.  `width`: how wide the number is (sheet mm) when the caller measured it with the font (Renderer.dim_shape does)."""
        v = self.view(a["view"])
        return A.mark_shape(a, v["scale"], v["origin"]) if a["type"] in ("center_mark", "centerline") else A.shape(a, v["scale"], v["origin"], width, self.clip_of(v))      # (a detail view: its lines end at its circle)

    def item_shape(self, a, mt=None):
        """The shape of any item drawn over the views (what is painted, picked): a dimension, a mark, a note, a balloon, a drawing item.  `mt` measures text (the renderer's font)."""
        t = a.get("type")
        mt = mt or IT.default_metrics
        if t == "note":
            return IT.note_shape(a, self.leader_tip(a), mt)
        if t == "balloon":
            return IT.balloon_shape(a, self.balloon_tip(a), mt)
        if t in IT.DRAW_TYPES:
            return IT.item_shape(a)
        if t == "table":
            return IT.table_shape(a, mt)
        return self.dim_shape(a)

    # ---- notes, balloons and drawing items (what is drawn on the sheet; dr_items.py)
    def _tip(self, vid, p):
        if vid is None:
            return (float(p[0]), float(p[1]))
        try:
            v = self.view(vid)
        except DrawingError:
            return None
        return (v["origin"][0] + v["scale"] * p[0], v["origin"][1] + v["scale"] * p[1])

    def leader_tip(self, n):
        """Where the leader of a note ends on the sheet (mm), None without a leader."""
        ld = n.get("leader")
        return self._tip(ld.get("view"), ld["p"]) if ld else None

    def balloon_tip(self, b):
        return self._tip(b.get("view"), b["tip"])

    def _leader_to_sheet(self, n):
        tip = self.leader_tip(n)
        if tip is None:
            n["leader"] = None
        else:
            n["leader"]["view"], n["leader"]["p"] = None, [tip[0], tip[1]]

    def add_note(self, text, pos, size=IT.NOTE_SIZE, leader=None):
        """A note with its top-left corner at pos (sheet mm); leader = {"kind": "straight" | "bent", "view": a view id or None, "p": the tip in the view's frame (or on the sheet)}."""
        if not str(text).strip():
            raise DrawingError("A note needs some text: type it in the panel first.")
        if leader and leader.get("view") is not None:
            self.view(leader["view"])
        n = IT.new_note(text, pos, size, leader)
        self.counter["note"] += 1
        n["id"] = f"n{self.counter['note']}"
        self.notes.append(n)
        return n

    def add_balloon(self, vid, text, tip, pos, snap=True):
        """A balloon on a view: its circle at pos (sheet mm), its leader to `tip` (the view's frame)."""
        self.view(vid)
        if not str(text).strip():
            raise DrawingError("A balloon needs a number: type it in the panel first.")
        b = IT.new_balloon(text, vid, tip, pos, snap)
        self.counter["balloon"] += 1
        b["id"] = f"b{self.counter['balloon']}"
        self.balloons.append(b)
        return b

    def add_item(self, kind, **geo):
        """A line, a rectangle, a circle or an arc on the sheet (dr_items.new_item)."""
        it = IT.new_item(kind, **geo)
        if it is None:
            raise DrawingError("That draws nothing: the points are on top of each other.")
        self.counter["draw"] += 1
        it["id"] = f"l{self.counter['draw']}"
        self.lines.append(it)
        return it

    # ---- tables (typed by hand: a bill of materials, a list of holes ...)
    def add_table(self, pos, rows=None, size=IT.TABLE_SIZE, header=True, align=None, widths=None):
        """A table with its top-left corner at pos (sheet mm).  Without rows it is a bill of materials to fill in: Item, Qty, Part number, Description and three empty rows."""
        if rows is not None and not (isinstance(rows, (list, tuple)) and rows):
            raise DrawingError("A table needs at least one row.")
        t = IT.new_table(pos, rows, size, header, align, widths)
        self.counter["table"] += 1
        t["id"] = f"t{self.counter['table']}"
        self.tables.append(t)
        return t

    def table(self, aid):
        t = self.annot(aid)
        if t.get("type") != "table":
            raise DrawingError("That is not a table.")
        return t

    def set_table(self, aid, size=None, header=None):
        """The text size (points) of a whole table, and whether its first row is a header."""
        t = self.table(aid)
        if size is not None:
            try:
                f = float(size)
            except (TypeError, ValueError):
                raise DrawingError("The size of the text must be a number of points.")
            if not (2.0 <= f <= 200.0):
                raise DrawingError("The size of the text must be between 2 and 200 points.")
            t["size"] = f
        if header is not None:
            t["header"] = bool(header)
        return t

    def set_table_cells(self, aid, cells):
        """Types text into cells: cells = {(row, column): text}.  A cell that is not in the table is refused (and then none is changed)."""
        t = self.table(aid)
        nr, nc = len(t["rows"]), len(t["rows"][0])
        for (r, c) in cells:
            if not (0 <= r < nr and 0 <= c < nc):
                raise DrawingError("That cell is not in the table.")
        mm = IT.merge_map(t)
        for (r, c), txt in cells.items():                          # (a cell a merge hides is the merged cell: its text goes there, and a cell typed in itself wins over that)
            mg = mm.get((r, c))
            if mg is not None and mg[:2] != (r, c):
                t["rows"][mg[0]][mg[1]] = IT.clean_cell(txt)
        for (r, c), txt in cells.items():
            mg = mm.get((r, c))
            if mg is None or mg[:2] == (r, c):
                t["rows"][r][c] = IT.clean_cell(txt)
        return t

    def merge_cells(self, aid, r0, c0, r1, c1):
        """Joins the cells of the box from (r0, c0) to (r1, c1) into one (DRW-12): it shows the text and the look of the top-left cell over the whole box.  A merged cell the box cuts is taken
        in whole.  The text of the other cells is dropped.  -> ((r0, c0, r1, c1), dropped): the box that was joined and how many cells with text lost theirs."""
        t = self.table(aid)
        nr, nc = len(t["rows"]), len(t["rows"][0])
        r0, r1, c0, c1 = min(int(r0), int(r1)), max(int(r0), int(r1)), min(int(c0), int(c1)), max(int(c0), int(c1))
        if not (0 <= r0 and r1 < nr and 0 <= c0 and c1 < nc):
            raise DrawingError("Those cells are not in the table.")
        box = IT.expand_box(t, (r0, c0, r1, c1))
        r0, c0, r1, c1 = box
        if (r0, c0) == (r1, c1):
            raise DrawingError("Pick two cells or more to merge.")
        if box in IT.table_merges(t):
            raise DrawingError("Those cells are merged already.")
        dropped = 0
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if (r, c) != (r0, c0) and t["rows"][r][c] != "":
                    t["rows"][r][c] = ""
                    dropped += 1
        keep = [list(m) for m in IT.table_merges(t) if not (r0 <= m[0] and m[2] <= r1 and c0 <= m[1] and m[3] <= c1)]
        self._set_merges(t, keep + [[r0, c0, r1, c1]])
        return box, dropped

    def unmerge_cells(self, aid, r0, c0, r1, c1):
        """Takes the merged cells that touch the box apart again: the cells come back empty, each with the look of the merged cell.  -> how many merged cells were taken apart."""
        t = self.table(aid)
        nr, nc = len(t["rows"]), len(t["rows"][0])
        r0, r1, c0, c1 = min(int(r0), int(r1)), max(int(r0), int(r1)), min(int(c0), int(c1)), max(int(c0), int(c1))
        if not (0 <= r0 and r1 < nr and 0 <= c0 and c1 < nc):
            raise DrawingError("Those cells are not in the table.")
        hit = [m for m in IT.table_merges(t) if m[0] <= r1 and m[2] >= r0 and m[1] <= c1 and m[3] >= c0]
        if not hit:
            raise DrawingError("There is no merged cell there.")
        IT.sync_fmt(t)
        for m in hit:
            f = t["fmt"][m[0]][m[1]]
            for r in range(m[0], m[2] + 1):
                for c in range(m[1], m[3] + 1):
                    if (r, c) != (m[0], m[1]):
                        t["fmt"][r][c] = dict(f) if f else None
        self._set_merges(t, [list(m) for m in IT.table_merges(t) if m not in hit])
        return len(hit)

    @staticmethod
    def _set_merges(t, merges):
        """The merges of a table (a table with none has no "merges")."""
        if merges:
            t["merges"] = sorted([int(x) for x in m] for m in merges)
        else:
            t.pop("merges", None)

    def set_table_format(self, aid, cells, reset=False, **style):
        """Sets how cells look: cells = [(row, column), ...]; style any of font (a family), size (points), bold, italic, underline (true / false), color and fill ("#rrggbb"), align ("left" | "center" |
        "right").  A value of None puts that one back to the table's own; reset=True puts them all back.  A cell that is not in the table, or a value out of range, is refused (and then none is changed)."""
        t = self.table(aid)
        nr, nc = len(t["rows"]), len(t["rows"][0])
        cells = [(int(r), int(c)) for r, c in cells]
        if not cells:
            raise DrawingError("Pick the cells first.")
        for (r, c) in cells:
            if not (0 <= r < nr and 0 <= c < nc):
                raise DrawingError("That cell is not in the table.")
        bad = [k for k in style if k not in IT.TABLE_FMT_KEYS]
        if bad:
            raise DrawingError(f"A cell has {', '.join(IT.TABLE_FMT_KEYS)}; not '{bad[0]}'.")
        if style.get("size") is not None:
            try:
                z = float(style["size"])
            except (TypeError, ValueError):
                raise DrawingError("The size of the text must be a number of points.")
            if not (2.0 <= z <= 200.0):
                raise DrawingError("The size of the text must be between 2 and 200 points.")
        for k in ("color", "fill"):
            if style.get(k) is not None and IT._hex(style[k]) is None:
                raise DrawingError(f"The {k} is written like #ff8800.")
        if style.get("align") is not None and style["align"] not in IT.TABLE_ALIGNS:
            raise DrawingError("The alignment is left, center or right.")
        if style.get("font") is not None and not str(style["font"]).strip():
            raise DrawingError("The font needs a name.")
        IT.sync_fmt(t)
        for (r, c) in cells:
            cur = {} if reset else dict(t["fmt"][r][c] or {})
            for k, v in style.items():
                if v is None or v is False:
                    cur.pop(k, None)
                else:
                    cur[k] = v
            t["fmt"][r][c] = IT.clean_fmt(cur)
        return t

    def paste_table(self, aid, row, col, text, report=None):
        """Puts text copied from a spreadsheet (tabs between cells, a new line between rows) into the table with its first cell at (row, col); the table grows to take it, up to
        IT.TABLE_MAX_ROWS rows and IT.TABLE_MAX_COLS columns.  A merged cell is one cell like any other: it takes the first pasted value that lands on it (a block that runs over it has its other
        values for the merged cell left out: report["skipped"] says how many).  -> (rows, columns, clipped): what went in, and whether the rest did not fit."""
        t = self.table(aid)
        cells = IT.parse_paste(text)
        if not cells:
            raise DrawingError("There is nothing to paste: copy some cells (or text with tabs between the cells) first.")
        nr, nc = len(t["rows"]), len(t["rows"][0])
        if not (0 <= row < nr and 0 <= col < nc):
            raise DrawingError("Pick the cell the pasted text starts at.")
        want_r, want_c = row + len(cells), col + max(len(x) for x in cells)
        new_r, new_c = min(IT.TABLE_MAX_ROWS, max(nr, want_r)), min(IT.TABLE_MAX_COLS, max(nc, want_c))
        for r in t["rows"]:
            r.extend([""] * (new_c - nc))
        t["rows"].extend([[""] * new_c for _ in range(new_r - nr)])
        t["align"].extend(["left"] * (new_c - nc))
        t["widths"].extend([0.0] * (new_c - nc))
        IT.sync_fmt(t)
        mm = IT.merge_map(t)
        taken, skipped = set(), 0
        done_r = done_c = 0
        for i, line in enumerate(cells):
            if row + i >= new_r:
                break
            for j, txt in enumerate(line):
                if col + j >= new_c:
                    break
                rc = (row + i, col + j)
                mg = mm.get(rc)
                if mg is not None:                                  # a merged cell: the first value that lands on it, in its top-left cell
                    if mg in taken:
                        skipped += 1
                        continue
                    taken.add(mg)
                    rc = mg[:2]
                t["rows"][rc[0]][rc[1]] = txt
            done_r, done_c = i + 1, max(done_c, min(len(line), new_c - col))
        if report is not None:
            report["skipped"] = skipped
        return done_r, done_c, (want_r > new_r or want_c > new_c)

    def table_insert(self, aid, kind, at):
        """A new empty row or column ("row" / "col") before index `at` (the number of rows / columns puts it last)."""
        t = self.table(aid)
        nr, nc = len(t["rows"]), len(t["rows"][0])
        if kind == "row":
            if nr >= IT.TABLE_MAX_ROWS:
                raise DrawingError(f"A table has at most {IT.TABLE_MAX_ROWS} rows.")
            at = max(0, min(nr, int(at)))
            IT.sync_fmt(t)
            near = at - 1 if at > 0 else 0                         # the new row looks like the one above it (the first row like the one under it), except a header: that one is its own
            src = t["fmt"][near] if not (t.get("header") and near == 0 and nr > 1) else [None] * nc
            t["rows"].insert(at, [""] * nc)
            t["fmt"].insert(at, [dict(f) if f else None for f in src])
            self._set_merges(t, [[m[0] + 1, m[1], m[2] + 1, m[3]] if at <= m[0] else [m[0], m[1], m[2] + 1, m[3]] if at <= m[2] else list(m) for m in IT.table_merges(t)])
        elif kind == "col":
            if nc >= IT.TABLE_MAX_COLS:
                raise DrawingError(f"A table has at most {IT.TABLE_MAX_COLS} columns.")
            at = max(0, min(nc, int(at)))
            IT.sync_fmt(t)
            near = at - 1 if at > 0 else 0
            for i, r in enumerate(t["rows"]):
                f = t["fmt"][i][near]
                r.insert(at, "")
                t["fmt"][i].insert(at, dict(f) if f else None)
            t["align"].insert(at, "left")
            t["widths"].insert(at, 0.0)
            self._set_merges(t, [[m[0], m[1] + 1, m[2], m[3] + 1] if at <= m[1] else [m[0], m[1], m[2], m[3] + 1] if at <= m[3] else list(m) for m in IT.table_merges(t)])
        else:
            raise DrawingError("A row or a column.")
        return t

    def table_remove(self, aid, kind, at):
        """Takes away the row or the column at index `at`; the last row and the last column cannot go (take the table away instead)."""
        t = self.table(aid)
        nr, nc = len(t["rows"]), len(t["rows"][0])
        if kind == "row":
            if nr <= 1:
                raise DrawingError("A table keeps at least one row: delete the table instead.")
            if not 0 <= at < nr:
                raise DrawingError("That row is not in the table.")
            IT.sync_fmt(t)
            del t["rows"][at]
            del t["fmt"][at]
            self._set_merges(t, self._merges_without(t, "row", at))
        elif kind == "col":
            if nc <= 1:
                raise DrawingError("A table keeps at least one column: delete the table instead.")
            if not 0 <= at < nc:
                raise DrawingError("That column is not in the table.")
            IT.sync_fmt(t)
            for i, r in enumerate(t["rows"]):
                del r[at]
                del t["fmt"][i][at]
            del t["align"][at]
            del t["widths"][at]
            self._set_merges(t, self._merges_without(t, "col", at))
        else:
            raise DrawingError("A row or a column.")
        return t

    @staticmethod
    def _merges_without(t, kind, at):
        """The merges of a table after its row or column `at` was taken away: the ones below / right of it move up / left, the ones it runs through get one smaller (one that is a single cell
        then, or was in that row or column only, is gone)."""
        out = []
        k = 0 if kind == "row" else 1
        for m in IT.table_merges(t):
            lo, hi = m[k], m[k + 2]
            if hi < at:
                pass
            elif lo > at:
                lo, hi = lo - 1, hi - 1
            elif lo == hi:
                continue
            else:
                hi -= 1
            n = list(m)
            n[k], n[k + 2] = lo, hi
            if (n[0], n[1]) != (n[2], n[3]):
                out.append(n)
        return out

    def set_table_col(self, aid, col, align=None, width=None):
        """How a column is set: align ("left", "center", "right"), width (mm: the least it is; 0 = as wide as its text needs)."""
        t = self.table(aid)
        if not 0 <= col < len(t["rows"][0]):
            raise DrawingError("That column is not in the table.")
        if align is not None:
            if align not in IT.TABLE_ALIGNS:
                raise DrawingError("Align left, center or right.")
            t["align"][col] = align
        if width is not None:
            try:
                f = float(width)
            except (TypeError, ValueError):
                raise DrawingError("The width of a column must be a number of mm.")
            if f < 0 or f != f or f > IT.TABLE_MAX_COL:
                raise DrawingError(f"The width of a column must be between 0 (fit the text) and {IT.TABLE_MAX_COL:g} mm.")
            t["widths"][col] = 0.0 if f == 0 else max(IT.TABLE_MIN_COL, f)
        return t

    def set_note(self, aid, text=None, size=None, leader=False):
        """Changes a note: its text, its size (points), its leader (None: no leader, "straight" or "bent"; a leader that is not there yet starts to the lower left of the text)."""
        n = self.annot(aid)
        if n.get("type") != "note":
            raise DrawingError("That is not a note.")
        if text is not None:
            if not str(text).strip():
                raise DrawingError("A note needs some text.")
            n["text"] = str(text)
        if size is not None:
            n["size"] = IT.clean_size(size)
        if leader is not False:
            if leader is None:
                n["leader"] = None
            elif n.get("leader"):
                n["leader"]["kind"] = "bent" if leader == "bent" else "straight"
            else:
                n["leader"] = {"kind": "bent" if leader == "bent" else "straight", "view": None, "p": [n["pos"][0] - 20.0, n["pos"][1] - 14.0]}
        return n

    def set_pattern(self, aid, remove=False, **fields):
        """The linear pattern of a note (dr_items): a1, s1, c1 (direction in degrees, spacing in mm, how many) for the first direction and a2, s2, c2 for the second.  A note that has no pattern
        starts with three copies in a row.  remove=True takes the pattern away.  -> the note."""
        n = self.annot(aid)
        if n.get("type") != "note":
            raise DrawingError("Only a note can be repeated in a pattern.")
        if remove:
            n["pattern"] = None
            return n
        pat = dict(n.get("pattern") or IT.default_pattern(IT.note_shape(n, None, IT.default_metrics)["box"]))
        pat.update({k: v for k, v in fields.items() if k in ("a1", "s1", "c1", "a2", "s2", "c2") and v is not None})
        try:
            n["pattern"] = IT.clean_pattern(pat)
        except ValueError as ex:
            raise DrawingError(str(ex))
        return n

    def set_balloon_text(self, aid, text):
        b = self.annot(aid)
        if b.get("type") != "balloon":
            raise DrawingError("That is not a balloon.")
        if not str(text).strip():
            raise DrawingError("A balloon needs a number.")
        b["text"] = str(text).strip()
        return b

    def set_tip(self, aid, x, y, hit=None):
        """Drags the tip of a note's leader or of a balloon's leader to the sheet point (x, y).  hit = (view id, the point in that view's frame, snapped) when the pointer is on a view's lines
        (the tip then follows the view); without it a note's tip is a point of the sheet, and a balloon's stays in its own view."""
        a = self.annot(aid)
        if a.get("type") == "note":
            if not a.get("leader"):
                raise DrawingError("That note has no leader.")
            if hit is not None:
                a["leader"]["view"], a["leader"]["p"] = hit[0], [float(hit[1][0]), float(hit[1][1])]
            else:
                a["leader"]["view"], a["leader"]["p"] = None, [float(x), float(y)]
        elif a.get("type") == "balloon":
            if hit is not None:
                a["view"], a["tip"], a["snap"] = hit[0], [float(hit[1][0]), float(hit[1][1])], bool(hit[2])
            else:
                v = self.view(a["view"])
                a["tip"], a["snap"] = [(x - v["origin"][0]) / v["scale"], (y - v["origin"][1]) / v["scale"]], False
        else:
            raise DrawingError("That has no leader.")
        return a

    def move_item(self, aid, dx, dy):
        """Moves a note, a balloon (its circle), a table or a drawing item by (dx, dy) sheet mm."""
        a = self.annot(aid)
        if a.get("type") not in ("note", "balloon", "table") + IT.DRAW_TYPES:
            raise DrawingError("A dimension moves by its own handles.")
        IT.translate(a, dx, dy)
        return a

    def place_item(self, aid, x, y):
        """Puts a note (its top-left corner) or a balloon (its circle) at the sheet point (x, y); -> the item."""
        a = self.annot(aid)
        if a.get("type") not in ("note", "balloon"):
            raise DrawingError("Only a note or a balloon is put down by its position.")
        a["pos"] = [float(x), float(y)]
        return a

    def drag_handle(self, aid, name, p):
        a = self.annot(aid)
        if a.get("type") not in IT.DRAW_TYPES:
            raise DrawingError("That has no handles.")
        return IT.drag_handle(a, name, p)

    def view_items(self, vid):
        """What is drawn on a view and goes with it: its dimensions, marks and balloons."""
        return [a for a in self.dims + self.marks + self.balloons if a.get("view") == vid]

    def _annots_follow(self, v, same_dir):
        """The lines of a view were drawn again: the dimensions and marks of it find their geometry again in them; when the view looks another way now they have nothing to hold on to
        and go, and so do the balloons of it; a note's leader that pointed into it stays where it points on the sheet."""
        if not same_dir:
            for n in self.notes:
                if n.get("leader") and n["leader"].get("view") == v["id"]:
                    self._leader_to_sheet(n)
            self.balloons = [b for b in self.balloons if b.get("view") != v["id"]]
        mine = [a for a in self.dims + self.marks if a.get("view") == v["id"]]
        if not mine:
            return
        if not same_dir:
            self.dims = [a for a in self.dims if a.get("view") != v["id"]]
            self.marks = [a for a in self.marks if a.get("view") != v["id"]]
            return
        A.rematch(mine, self.projection(v), self.frame_box(v))

    # ---- the file
    def to_json(self):
        d = {"format": FORMAT, "version": VERSION, "sheet": dict(self.sheet), "scale": self.scale, "decimals": self.decimals, "units": bool(self.show_units), "counter": dict(self.counter), "models": self.models, "views": self.views,
             "notes": self.notes, "dims": self.dims, "balloons": self.balloons, "marks": self.marks, "lines": self.lines, "tables": self.tables}
        return json.dumps(d, separators=(",", ":"), default=_plain)

    @classmethod
    def from_json(cls, text):
        try:
            d = json.loads(text)
        except ValueError as ex:
            raise DrawingError(f"This is not a drawing file: {ex}")
        if not isinstance(d, dict) or d.get("format") != FORMAT:
            raise DrawingError("This is not an OpenPara drawing.")
        if int(d.get("version", 1)) > VERSION:
            raise DrawingError("This drawing was made by a newer version of the program.")
        o = cls()
        sh = d.get("sheet") or {}
        o.set_sheet(sh.get("size", S.DEFAULT) if sh.get("size") in [s[0] for s in S.SIZES] else S.DEFAULT, sh.get("landscape", True), False)
        o.sheet["first_angle"] = bool(sh.get("first_angle", False))
        o.scale = float(d.get("scale") or 1.0)
        try:
            o.decimals = A.clean_dec(d.get("decimals"))
        except ValueError:                                         # (a damaged file: Auto)
            o.decimals = None
        o.show_units = bool(d.get("units", True))                  # (a file from before: its lengths say their unit now)
        o.counter.update({k: int(v) for k, v in (d.get("counter") or {}).items() if k in o.counter})
        o.models = [dict(m) for m in d.get("models", []) if isinstance(m, dict) and "id" in m]
        ids = {m["id"] for m in o.models}
        for v in d.get("views", []):
            if isinstance(v, dict) and v.get("model") in ids and v.get("style") in STYLE_KEYS:
                o.views.append(v)
        for k in ("dims", "marks"):
            setattr(o, k, [dict(x) for x in d.get(k, []) if isinstance(x, dict)])
        for a in o.dims:                                           # what a person typed over a dimension, and its own decimals: whatever is damaged goes, the dimension stays
            if "text" in a and not (isinstance(a["text"], str) and a["text"].strip()):
                a.pop("text")
            if "est" in a and (a.get("type") == "angle" or F.clean_est(a["est"]) is None):      # (an estimate that is damaged, or on an angle, goes)
                a.pop("est")
            elif "est" in a:
                a["est"] = F.clean_est(a["est"])
            if "frac" in a and (a.get("type") == "angle" or F.clean_frac(a["frac"]) is None):   # (a conversion that is damaged, or on an angle, goes)
                a.pop("frac")
            elif "frac" in a:
                a["frac"] = F.clean_frac(a["frac"])
            if "text" in a and "frac" in a:                        # (typed text is what it says: it takes the conversion off, like the estimate)
                a.pop("frac")
            if "dec" in a:
                try:
                    k = A.clean_dec(a["dec"])
                except ValueError:
                    k = None
                if k is None:
                    a.pop("dec")
                else:
                    a["dec"] = k
        for k in ("notes", "balloons", "lines", "tables"):         # what is not a whole record is left out: the rest of the drawing opens
            setattr(o, k, [dict(x) for x in d.get(k, []) if isinstance(x, dict) and IT.valid(x)])
        for n in o.notes:                                          # a pattern that is damaged goes; the note is kept
            if n.get("pattern"):
                try:
                    n["pattern"] = IT.clean_pattern(n["pattern"])
                except (ValueError, TypeError, AttributeError):
                    n["pattern"] = None
            else:
                n["pattern"] = None
        for v in o.views:                                          # a drawing from before DRW-2: a projected view is a view of its own now, where it was and looking as it did
            v.setdefault("turn", 0)
            if v.get("kind") == "projected":
                try:
                    o.detach_view(v["id"])
                except (DrawingError, KeyError, TypeError, ValueError):
                    v["kind"], v["parent"], v["side"], v["orient"] = "model", None, None, CUSTOM
        o._check_details()
        view_ids = {v["id"] for v in o.views}
        o.balloons = [b for b in o.balloons if b["view"] in view_ids]
        have = {m.get("id") for m in o.marks if m.get("type") == "centerline"}
        for dm in o.dims:                                          # a dimension taken off a centerline that the file does not have is lost, not an error
            if any(isinstance(r, dict) and r.get("mark") and r["mark"] not in have for r in dm.get("refs", [])):
                dm["lost"] = True
        return o

    def _check_details(self):
        """A file whose detail view is not whole (no circle, a parent that is not there, a parent that is a detail) opens without that view and without what was drawn on it."""
        ok = {v["id"] for v in self.views if v.get("kind") != "detail"}
        keep, dropped = [], set()
        for v in self.views:
            if v.get("kind") != "detail":
                keep.append(v)
                continue
            try:
                reg = v["region"]
                good = (v.get("of") in ok and len(reg["c"]) == 3 and all(math.isfinite(float(x)) for x in reg["c"]) and float(reg["r"]) > 0 and math.isfinite(float(reg["r"]))
                        and isinstance(v.get("letter"), str) and v["letter"].strip() != "" and float(v["scale"]) > 0)
            except (KeyError, TypeError, ValueError):
                good = False
            if good:
                reg["c"], reg["r"] = [float(x) for x in reg["c"]], float(reg["r"])
                keep.append(v)
            else:
                dropped.add(v["id"])
        if dropped:
            self.views = keep
            self.dims = [a for a in self.dims if a.get("view") not in dropped]
            self.marks = [a for a in self.marks if a.get("view") not in dropped]
            self.balloons = [b for b in self.balloons if b.get("view") not in dropped]

    def snapshot(self):
        """Everything that can change, as a value to come back to (undo): the models are shared, not copied (their data never changes in place)."""
        return {"sheet": dict(self.sheet), "scale": self.scale, "decimals": self.decimals, "units": self.show_units, "counter": dict(self.counter), "models": [dict(m) for m in self.models], "views": copy.deepcopy(self.views),
                "annot": {k: copy.deepcopy(getattr(self, k)) for k in ANNOT}}

    def restore(self, snap):
        self.sheet, self.scale, self.counter = dict(snap["sheet"]), snap["scale"], dict(snap["counter"])
        self.decimals = snap.get("decimals")
        self.show_units = bool(snap.get("units", True))
        self.models = [dict(m) for m in snap["models"]]
        self.views = copy.deepcopy(snap["views"])
        for k in ANNOT:
            setattr(self, k, copy.deepcopy(snap["annot"][k]))
        self.cache = {}
        self._pcache = {}

    def used_counters(self):
        return self.counter


def _weight(val, default):
    """A stored thickness, or the default when it is missing or not a usable number."""
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    return f if WEIGHT_MIN - 1e-9 <= f <= WEIGHT_MAX + 1e-9 else default


def _same_dir(a, b, tol=1e-6):
    return all(abs(x - y) <= tol for u, w in zip(a, b) for x, y in zip(u, w))


def _plain(o):
    try:
        import numpy as np
        if isinstance(o, np.generic):
            return o.item()
        if isinstance(o, np.ndarray):
            return o.tolist()
    except ImportError:
        pass
    if isinstance(o, tuple):
        return list(o)
    raise TypeError(f"{type(o).__name__} is not JSON")
