"""a2d_model.py - a 2D assembly: parts and assemblies seen as flat lines (hidden lines removed), each one a BODY with a place on an open workspace (x, y, an angle) that can be moved,
turned, fixed and tied to the others with relations.  Every body has its OWN side ("view": Top, Front, ...): it shows the lines of its part or assembly from that side, and changing the
side of one body does not touch the others.  No Qt here; a2d_canvas.py draws it and a2d_tab.py is the window.

    Assembly2D()                         .models, .bodies (each with its "view"), .relations
    set_body_view(bid, view)             turn ONE body to another side: its middle stays where it was, its relations find their lines again (the ones that cannot are lost)
    add_model(name, kind, data, src)     a copy of a part ("part": the JSON of a .gpd) or an assembly ("assembly": that of a .gpa), kept in the document -> its id ("m1")
    link_state(sources) / pull_links(sources)   the Workbench block: a model that FOLLOWS a part or assembly of the project ("src" = the id of its block) is stale when the original is not
                                     what the copy is; pull_links() draws the copies that are stale again from their originals (a link whose original is not wired any more is lost: the copy stays)
    to_assembly()                        the 3D assembly the layout stands for: every body a component, turned so that its side faces the viewer of the workspace (the Top) and put where the
                                     2D assembly puts it (what the block gives to the blocks wired out of it)
    proj_of(mid, view)                   Proj: the visible lines of the model from that side (x right, y up, mm, the model's origin at (0, 0)) and what can be picked on them
    add_body(mid, x, y, rot, view=)      a body of a model on the workspace (the first body of the document is fixed) -> its id ("b1");  remove_body, set_fixed, place_body
    fit(type, refs) / add_relation(type, refs, value)   see RELATIONS; the refs come from pick() (a point, a line or a circle of a body, in the body's own frame)
    solve() / pull(bid, target, weights)  the relations are solved over the poses of the bodies that are not fixed (Levenberg-Marquardt); pull() moves a body toward a pose as far as the
                                     relations let it (the rest of the pull is projected onto what they still allow, so a body tied to a line slides along it)
    report()                             degrees of freedom of the whole and of each body, redundant and conflicting relations
    pick(p, snap, line)                  what is under a world point: a point (end, centre, middle of a line, a handle of the body's outline), else a line or a circle
    snap_move(bid, delta, radius)        a drag of a body: where the nearest point of it meets a point or a line of another body -> (the delta that makes them meet, what it met)
    snapshot() / restore(s)              undo;   to_json() / from_json(text): the file (.op2da)

RELATIONS (the names of the sketcher's relations; every one acts on the lines of the bodies as they are seen from their sides):
    coincident     point-point, point-line (the point is on the line, which goes on past its ends), point-circle (on the circle)
    concentric     circle/arc centres, or a centre and a point
    collinear      line-line      parallel, perpendicular: line-line      horizontal / vertical: a line, or two points      tangent: line-circle, circle-circle
    distance       point-point, point-line, line-line (parallel and this far apart)      angle: line-line (from the first to the second)      pin: a point stays where it is
A body that is fixed does not move at all.  A distance and an angle are typed numbers (mm, degrees); the others hold what they say.
"""
import copy
import hashlib
import json
import math

import numpy as np

try:
    import unitctl                                                   # File > Units: the lengths the person sees (the model itself is always in mm)
except ImportError:                                                  # pragma: no cover - a copy of this module used on its own
    unitctl = None

EXT = ".op2da"
FORMAT = "openpara-2d-assembly"
VIEWS = ("Top", "Front", "Back", "Left", "Right", "Bottom")
DEFAULT_VIEW = "Top"                                         # the side a body is put down with, and the side the workspace itself is looked at from (the 3D assembly lies in its plane)
def length_k():
    """Millimetres in one length unit of the program (1.0 where File > Units is not there): a length shown is mm / length_k(), a length typed is x * length_k()."""
    return unitctl.mm_per_unit() if unitctl is not None else 1.0


def length_unit():
    """The length unit of the program: 'mm', 'in' ..."""
    return unitctl.length_unit() if unitctl is not None else "mm"


TOL = 1e-8                      # the residual below which a relation holds (mm, or radians for an angle)
BAD = 1e-5                      # a relation whose residual is above this after a solve is not satisfied
HSTEP = 1e-6                    # the step of the numerical derivatives
ROT_COST = 10.0                 # a turn costs this many times what the lines of the body move by: a relation is held by sliding a body before it is turned
LABEL = {"coincident": "Coincident", "concentric": "Concentric", "collinear": "Collinear", "parallel": "Parallel", "perpendicular": "Perpendicular", "horizontal": "Horizontal",
         "vertical": "Vertical", "tangent": "Tangent", "distance": "Distance", "angle": "Angle", "pin": "Pinned point"}
TYPES = tuple(LABEL)
VALUED = ("distance", "angle")
# what each relation takes (the kinds of its picks, in any order)
FITS = {"coincident": [("pt", "pt"), ("line", "pt"), ("circle", "pt")], "concentric": [("circle", "circle"), ("circle", "pt"), ("pt", "pt")], "collinear": [("line", "line")],
        "parallel": [("line", "line")], "perpendicular": [("line", "line")], "tangent": [("circle", "line"), ("circle", "circle")], "horizontal": [("line",), ("pt", "pt")],
        "vertical": [("line",), ("pt", "pt")], "distance": [("pt", "pt"), ("line", "pt"), ("line", "line")], "angle": [("line", "line")], "pin": [("pt",)]}
HINT = {"coincident": "a point, then a point, a line or a circle", "concentric": "a circle, then a circle or a point", "collinear": "a line, then another line",
        "parallel": "a line, then another line", "perpendicular": "a line, then another line", "tangent": "a line or a circle, then a circle", "horizontal": "a line, or two points",
        "vertical": "a line, or two points", "distance": "two points, or a point and a line, or two lines", "angle": "a line, then another line", "pin": "a point"}
SAME_BODY_OK = ("horizontal", "vertical", "pin")        # the ones that mean something on one body (it turns, or it stays)
OUTLINE_SIDES = {"bottom": ((0.0, 0.0), (1.0, 0.0)), "right": ((1.0, 0.0), (1.0, 1.0)), "top": ((1.0, 1.0), (0.0, 1.0)), "left": ((0.0, 1.0), (0.0, 0.0))}
N_OUTLINE = 9                   # the handles of the outline come first in the points of a Proj: the corners, the middles of the sides and the centre of the box


class A2DError(Exception):
    pass


# the sides a 2D assembly can be looked at from: (the direction from the model toward the viewer, the direction up the view), the model's frame (Z up, Front looks along +Y) as dr_proj has it
_SIDES = {"Front": ((0, -1, 0), (0, 0, 1)), "Back": ((0, 1, 0), (0, 0, 1)), "Left": ((-1, 0, 0), (0, 0, 1)), "Right": ((1, 0, 0), (0, 0, 1)),
          "Top": ((0, 0, 1), (0, 1, 0)), "Bottom": ((0, 0, -1), (0, -1, 0))}


def view_frame(view):
    """(eye, up, right) of a view as unit vectors of the model's frame: right x up = eye, so a turn of a body counter-clockwise on the screen is a turn about +eye."""
    eye, up = (np.array(v, float) for v in _SIDES[view])
    right = np.cross(-eye, up)
    return eye, up, right / np.linalg.norm(right)


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def model_hash(data):
    return hashlib.sha1(json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------------------------------------------------------- the lines of a model in the view
class Proj:
    """A model seen from the view: its visible lines in the model's own frame.  `ents` are the entities of dr_proj ({"t": "line"|"circle"|"arc"|"poly", "pts", ...}); `pts` are the points
    that can be picked (the nine handles of the outline box first, then the ends of the lines, the centres of the circles and arcs, the middles of the lines), `segs` every piece of every
    line (for finding a body under the pointer)."""

    def __init__(self, view, ents):
        self.view = view
        self.ents = [_entity(e) for e in ents]
        allp = [p for e in self.ents for p in e["pts"]]
        if allp:
            a = np.array(allp, float)
            self.bbox = (float(a[:, 0].min()), float(a[:, 1].min()), float(a[:, 0].max()), float(a[:, 1].max()))
        else:
            self.bbox = (0.0, 0.0, 0.0, 0.0)
        x0, y0, x1, y1 = self.bbox
        pts = [(x0 + fx * (x1 - x0), y0 + fy * (y1 - y0)) for fy in (0.0, 1.0, 0.5) for fx in (0.0, 1.0, 0.5)]            # (0,0) (1,0) (.5,0) (0,1) (1,1) (.5,1) (0,.5) (1,.5) (.5,.5)
        self.handle = [(fx, fy) for fy in (0.0, 1.0, 0.5) for fx in (0.0, 1.0, 0.5)]
        seen = {(round(p[0], 6), round(p[1], 6)) for p in pts}
        segs, lines, circles = [], [], []
        for e in self.ents:
            p = e["pts"]
            segs += [(p[i], p[i + 1]) for i in range(len(p) - 1)]
            ps = []
            if e["t"] == "line":
                lines.append(e)
                ps = [e["a"], e["b"], ((e["a"][0] + e["b"][0]) / 2, (e["a"][1] + e["b"][1]) / 2)]
            elif e["t"] == "circle":
                circles.append(e)
                ps = [e["c"]]
            elif e["t"] == "arc":
                circles.append(e)
                ps = [e["c"], p[0], p[-1]]
            elif e["t"] == "poly":
                ps = [p[0], p[-1]]
            for q in ps:
                key = (round(q[0], 6), round(q[1], 6))
                if key not in seen:
                    seen.add(key)
                    pts.append((float(q[0]), float(q[1])))
        self.pts = np.array(pts, float).reshape(-1, 2)
        self.segs = np.array(segs, float).reshape(-1, 2, 2)
        self.lines, self.circles = lines, circles
        self.la = np.array([e["a"] for e in lines], float).reshape(-1, 2)
        self.lb = np.array([e["b"] for e in lines], float).reshape(-1, 2)

    def outline_pt(self, fx, fy):
        x0, y0, x1, y1 = self.bbox
        return (x0 + fx * (x1 - x0), y0 + fy * (y1 - y0))

    def outline_line(self, side):
        (ax, ay), (bx, by) = OUTLINE_SIDES[side]
        return self.outline_pt(ax, ay), self.outline_pt(bx, by)

    def diag(self):
        return math.hypot(self.bbox[2] - self.bbox[0], self.bbox[3] - self.bbox[1]) or 1.0

    def to_json(self):
        return {"view": self.view, "ents": self.ents}

    @classmethod
    def from_json(cls, d):
        return cls(d["view"], d["ents"])


def _entity(e):
    out = dict(e)
    for k in ("a", "b", "c"):
        if k in out:
            out[k] = (float(out[k][0]), float(out[k][1]))
    out["pts"] = [(float(p[0]), float(p[1])) for p in out["pts"]]
    return out


# ---------------------------------------------------------------------------------------------------------------------------- geometry of the relations
def _pt(pose, p):
    c, s = math.cos(pose[2]), math.sin(pose[2])
    return (pose[0] + c * p[0] - s * p[1], pose[1] + s * p[0] + c * p[1])


def _world(ref, P):
    """A ref of a relation in the world (the pose of its body in P: x, y, radians): a point, (a, b) of a line, (centre, radius) of a circle."""
    pose = P[ref["body"]]
    k = ref["k"]
    if k == "pt":
        return _pt(pose, ref["p"])
    if k == "line":
        return _pt(pose, ref["a"]), _pt(pose, ref["b"])
    return _pt(pose, ref["c"]), float(ref["r"])


def _sd(p, a, b):
    """The signed distance of p from the line a-b (positive on its left)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1e-12
    return (dx * (p[1] - a[1]) - dy * (p[0] - a[0])) / L


def _unit(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1e-12
    return dx / L, dy / L


def _nearest_pi(a):
    """The multiple of pi (0, pi or -pi) that the angle a is nearest to."""
    return 0.0 if abs(a) <= math.pi / 2 else math.copysign(math.pi, a)


def _ang(u, v):
    """The angle from the direction u to the direction v, (-pi, pi]."""
    return math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])


def _kinds(rel):
    return [r["k"] for r in rel["refs"]]


def _res(rel, P):
    """The residuals of a relation (zeros when it holds)."""
    t, refs = rel["type"], rel["refs"]
    k = [r["k"] for r in refs]
    g = [_world(r, P) for r in refs]
    if t == "coincident":
        i = k.index("pt")
        j = 1 - i
        if k[j] == "pt":
            return [g[0][0] - g[1][0], g[0][1] - g[1][1]]
        if k[j] == "line":
            return [_sd(g[i], *g[j])]
        return [math.hypot(g[i][0] - g[j][0][0], g[i][1] - g[j][0][1]) - g[j][1]]
    if t == "concentric":
        c = [x if kk == "pt" else x[0] for x, kk in zip(g, k)]
        return [c[0][0] - c[1][0], c[0][1] - c[1][1]]
    if t == "collinear":
        return [_sd(g[1][0], *g[0]), _sd(g[1][1], *g[0])]
    if t == "parallel":                                          # (angles, not sines: a residual that is a sine has no slope where it is a quarter turn off, and nothing moves;
        return [_wrap(_ang(_unit(*g[0]), _unit(*g[1])) - rel["pm"])]      # and the turn that is wanted is the nearest one: pm is the one the lines were nearest to when it was made)
    if t == "perpendicular":
        return [_wrap(_ang(_unit(*g[0]), _unit(*g[1])) - rel["pm"])]
    if t in ("horizontal", "vertical"):
        if k == ["line"]:
            u = _unit(*g[0])
            return [_wrap(math.atan2(u[1], u[0]) - rel["pm"])]
        return [g[0][1] - g[1][1]] if t == "horizontal" else [g[0][0] - g[1][0]]
    if t == "tangent":
        m = rel.get("mode") or 1
        if "line" in k:
            li = k.index("line")
            c, r = g[1 - li]
            return [m * _sd(c, *g[li]) - r]
        return [math.hypot(g[0][0][0] - g[1][0][0], g[0][0][1] - g[1][0][1]) - abs(g[0][1] + m * g[1][1])]
    if t == "distance":
        d = float(rel["value"])
        if k == ["pt", "pt"]:
            return [math.hypot(g[0][0] - g[1][0], g[0][1] - g[1][1]) - d]
        if "pt" in k:
            pi = k.index("pt")
            return [(rel.get("mode") or 1) * _sd(g[pi], *g[1 - pi]) - d]
        mid = ((g[1][0][0] + g[1][1][0]) / 2, (g[1][0][1] + g[1][1][1]) / 2)
        return [_wrap(_ang(_unit(*g[0]), _unit(*g[1])) - rel["pm"]), (rel.get("mode") or 1) * _sd(mid, *g[0]) - d]
    if t == "angle":
        u, v = _unit(*g[0]), _unit(*g[1])
        return [_wrap(math.atan2(v[1], v[0]) - math.atan2(u[1], u[0]) - math.radians(float(rel["value"])))]
    if t == "pin":
        return [g[0][0] - rel["at"][0], g[0][1] - rel["at"][1]]
    raise A2DError(f"'{t}' is not a relation.")


def _measure(type_, refs, P):
    """What a new relation measures now: {"value", "mode", "at"} as it needs them."""
    k = [r["k"] for r in refs]
    g = [_world(r, P) for r in refs]
    out = {}
    if type_ in ("parallel", "perpendicular", "distance") and k == ["line", "line"]:
        d = _ang(_unit(*g[0]), _unit(*g[1]))
        out["pm"] = (math.pi / 2 if d >= 0 else -math.pi / 2) if type_ == "perpendicular" else _nearest_pi(d)
    elif type_ in ("horizontal", "vertical") and k == ["line"]:
        u = _unit(*g[0])
        a = math.atan2(u[1], u[0])
        out["pm"] = _nearest_pi(a) if type_ == "horizontal" else (math.pi / 2 if a >= 0 else -math.pi / 2)
    if type_ == "tangent":
        if "line" in k:
            li = k.index("line")
            c, _r = g[1 - li]
            out["mode"] = 1 if _sd(c, *g[li]) >= 0 else -1
        else:
            d = math.hypot(g[0][0][0] - g[1][0][0], g[0][0][1] - g[1][0][1])
            r0, r1 = g[0][1], g[1][1]
            out["mode"] = 1 if abs(d - (r0 + r1)) <= abs(d - abs(r0 - r1)) else -1
    elif type_ == "distance":
        if k == ["pt", "pt"]:
            out["value"] = math.hypot(g[0][0] - g[1][0], g[0][1] - g[1][1])
        elif "pt" in k:
            pi = k.index("pt")
            sd = _sd(g[pi], *g[1 - pi])
            out["value"], out["mode"] = abs(sd), 1 if sd >= 0 else -1
        else:
            mid = ((g[1][0][0] + g[1][1][0]) / 2, (g[1][0][1] + g[1][1][1]) / 2)
            sd = _sd(mid, *g[0])
            out["value"], out["mode"] = abs(sd), 1 if sd >= 0 else -1
    elif type_ == "angle":
        u, v = _unit(*g[0]), _unit(*g[1])
        out["value"] = math.degrees(_wrap(math.atan2(v[1], v[0]) - math.atan2(u[1], u[0])))
    elif type_ == "pin":
        out["at"] = [g[0][0], g[0][1]]
    return out


def fit(type_, refs):
    """Do the picks fit the relation?  "ok" | "more" (one more pick is needed) | "bad"."""
    if type_ not in FITS:
        return "bad"
    ks = [r["k"] for r in refs]
    if not ks:
        return "more"
    want = FITS[type_]
    if tuple(sorted(ks)) in [tuple(sorted(w)) for w in want]:
        return "ok"
    if any(len(ks) < len(w) and sorted(ks) == sorted(w)[:len(ks)] or (len(ks) < len(w) and all(x in w for x in ks)) for w in want):
        return "more"
    return "bad"


def describe_fit(type_):
    return f"{LABEL[type_]}: pick {HINT[type_]}."


# ---------------------------------------------------------------------------------------------------------------------------- the document
class Assembly2D:
    def __init__(self):
        self.models, self.bodies, self.relations = [], [], []
        self.counter = {"model": 0, "body": 0, "relation": 0}
        self.shapes = {}                                     # model id -> the build123d shape (made once, never saved)
        self.projs = {}                                      # (model id, view) -> Proj
        self._report = None

    # ---- lookups
    def model(self, mid):
        for m in self.models:
            if m["id"] == mid:
                return m
        raise A2DError("That model is not in the assembly.")

    def body(self, bid):
        for b in self.bodies:
            if b["id"] == bid:
                return b
        raise A2DError("That body is not in the assembly.")

    def relation(self, rid):
        for r in self.relations:
            if r["id"] == rid:
                return r
        raise A2DError("That relation is not in the assembly.")

    def model_of_src(self, src):
        return next((m for m in self.models if m.get("src") == src), None)

    def has_body(self, bid):
        return any(b["id"] == bid for b in self.bodies)

    # ---- the models and their lines
    def add_model(self, name, kind, data, src=None):
        """A copy of a part or an assembly kept in the document.  src: the id of the block it follows (the Workbench); a model that follows that block already is used again."""
        if kind not in ("part", "assembly"):
            raise A2DError("A 2D assembly takes a part or an assembly.")
        if src is not None:
            same = self.model_of_src(src)
            if same is not None:
                return same["id"]
        self.counter["model"] += 1
        m = {"id": f"m{self.counter['model']}", "name": str(name), "kind": kind, "src": src, "data": data, "hash": model_hash(data)}
        self.models.append(m)
        return m["id"]

    def shape(self, mid):
        if mid not in self.shapes:
            m = self.model(mid)
            try:
                import dr_geom
                self.shapes[mid] = dr_geom.shape_of(m["kind"], m["data"])
            except ImportError:
                raise A2DError("The 2D Assembly makes its lines with the Drawings add-on, which is not installed or is switched off (Add-ons).")
            except Exception as ex:                                              # noqa: BLE001 (GeometryError: a model that cannot be built)
                raise A2DError(str(ex))
        return self.shapes[mid]

    def _project(self, mid, view):
        try:
            import dr_proj as P
        except ImportError:
            raise A2DError("The 2D Assembly makes its lines with the Drawings add-on, which is not installed or is switched off (Add-ons).")
        eye, up, _right = P.view_axes(view)
        try:
            pr = P.project_axes(self.shape(mid), eye, up, view, hidden=False)
        except A2DError:
            raise
        except Exception as ex:                                                  # noqa: BLE001
            raise A2DError(f"'{self.model(mid)['name']}' could not be drawn from the {view}: {ex}")
        return Proj(view, pr.vis)

    def proj_of(self, mid, view=DEFAULT_VIEW):
        if view not in VIEWS:
            raise A2DError(f"'{view}' is not a side of a 2D assembly ({', '.join(VIEWS)}).")
        key = (mid, view)
        if key not in self.projs:
            self.projs[key] = self._project(mid, view)
        return self.projs[key]

    def proj_of_body(self, b):
        return self.proj_of(b["model"], b.get("view", DEFAULT_VIEW))

    def link_state(self, sources):
        """({model id: ...} of the models that follow a block whose original is not what the copy is, the ids of the models whose block is not in `sources`).  `sources` is {block id: the JSON
        object of the part / assembly as the project has it now}: only the blocks that are wired into the Parts cell."""
        stale = [m["id"] for m in self.models if m.get("src") in sources and sources[m["src"]] != m["data"]]
        lost = [m["id"] for m in self.models if m.get("src") and m["src"] not in sources]
        return stale, lost

    def pull_links(self, sources):
        """The copies that are stale are drawn again from their originals (the bodies keep their places; a model that cannot be drawn is reported and left as it was).
        -> {"refreshed": [names], "failed": [(name, message)], "lost": relations that lost their lines}."""
        out = {"refreshed": [], "failed": [], "lost": 0}
        stale, _lost = self.link_state(sources)
        for mid in stale:
            m = self.model(mid)
            try:
                self.refresh_model(mid, copy.deepcopy(sources[m["src"]]), m["name"])
                out["refreshed"].append(m["name"])
            except A2DError as ex:
                out["failed"].append((m["name"], str(ex)))
        out["lost"] = sum(1 for r in self.relations if r.get("lost"))
        return out

    def refresh_model(self, mid, data, name=None):
        """The model changed: its lines are made again and the relations find their lines in them.  Nothing changes when the new model cannot be drawn."""
        m = self.model(mid)
        old = (list(self.models), dict(self.shapes), dict(self.projs), copy.deepcopy(self.relations))
        i = self.models.index(m)
        self.models[i] = dict(m, data=data, hash=model_hash(data), name=str(name) if name else m["name"])
        self.shapes.pop(mid, None)
        for key in [k for k in self.projs if k[0] == mid]:
            self.projs.pop(key)
        try:
            for b in self.bodies:
                if b["model"] == mid:
                    self.proj_of_body(b)
        except A2DError:
            self.models, self.shapes, self.projs, self.relations = old
            raise
        self.rematch({b["id"] for b in self.bodies if b["model"] == mid})

    def remove_model(self, mid):
        self.model(mid)
        for b in [b for b in self.bodies if b["model"] == mid]:
            self.remove_body(b["id"])
        self.models = [m for m in self.models if m["id"] != mid]
        self.shapes.pop(mid, None)
        for key in [k for k in self.projs if k[0] == mid]:
            self.projs.pop(key)

    def set_body_view(self, bid, view):
        """Turn ONE body to another side (nothing else changes).  Its middle stays where it was; its relations find their lines again in the new lines (an outline handle goes with the
        box) and the ones that cannot are lost; then the body moves, if it is not fixed, to where its relations hold (the other bodies are not moved; a fixed body is not moved, so the
        bodies that are tied to it follow it).  -> how many relations of this body are lost.  A side that cannot be drawn changes nothing."""
        if view not in VIEWS:
            raise A2DError(f"'{view}' is not a side of a 2D assembly ({', '.join(VIEWS)}).")
        b = self.body(bid)
        old = b.get("view", DEFAULT_VIEW)
        if view == old:
            return sum(1 for r in self.relations if r.get("lost") and any(x["body"] == bid for x in r["refs"]))
        po = self.proj_of_body(b)
        pn = self.proj_of(b["model"], view)                                      # (may raise: nothing has changed yet)
        c0 = self.world_pts(b, [((po.bbox[0] + po.bbox[2]) / 2, (po.bbox[1] + po.bbox[3]) / 2)])[0]
        b["view"] = view
        c1 = self.world_pts(b, [((pn.bbox[0] + pn.bbox[2]) / 2, (pn.bbox[1] + pn.bbox[3]) / 2)])[0]
        b["x"] += float(c0[0] - c1[0])
        b["y"] += float(c0[1] - c1[1])
        self.rematch({bid})
        if b["fixed"]:                                                           # it stays; the bodies tied to it (and what they are tied to) follow
            tied = {x["body"] for r in self.relations if any(y["body"] == bid for y in r["refs"]) for x in r["refs"]} - {bid}
            if tied:
                self.solve(tied)
        else:
            self.solve({bid}, only={bid})
        self._report = None
        return sum(1 for r in self.relations if r.get("lost") and any(x["body"] == bid for x in r["refs"]))

    # ---- the bodies
    def add_body(self, mid, x=0.0, y=0.0, rot=0.0, name=None, fixed=None, view=DEFAULT_VIEW):
        self.model(mid)
        self.proj_of(mid, view)                                              # (a model that cannot be drawn makes no body)
        self.counter["body"] += 1
        n = 1 + sum(1 for b in self.bodies if b["model"] == mid)
        bid = f"b{self.counter['body']}"
        b = {"id": bid, "name": name or f"{self.model(mid)['name']} {n}", "model": mid, "view": view, "x": float(x), "y": float(y), "rot": _norm_deg(rot),
             "fixed": (not self.bodies) if fixed is None else bool(fixed)}
        self.bodies.append(b)
        self._report = None
        return bid

    def remove_body(self, bid):
        mid = self.body(bid)["model"]
        self.bodies = [b for b in self.bodies if b["id"] != bid]
        self.relations = [r for r in self.relations if all(x["body"] != bid for x in r["refs"])]
        if not any(b["model"] == mid for b in self.bodies):                  # the last body of a model: its copy goes with it (inserting it again makes a new one)
            self.models = [m for m in self.models if m["id"] != mid]
            self.shapes.pop(mid, None)
            for key in [k for k in self.projs if k[0] == mid]:
                self.projs.pop(key)
        self._report = None

    def set_fixed(self, bid, flag=True):
        self.body(bid)["fixed"] = bool(flag)
        self._report = None

    def rename_body(self, bid, name):
        name = str(name).strip()
        if not name:
            raise A2DError("A body needs a name.")
        self.body(bid)["name"] = name

    def place_body(self, bid, x=None, y=None, rot=None):
        """Put a body at a pose that was typed: it goes as far as its relations let it (a fixed body does not move).  -> True when it got there."""
        b = self.body(bid)
        if b["fixed"]:
            raise A2DError(f"'{b['name']}' is fixed: it cannot be moved.  Make it free first.")
        tgt = (b["x"] if x is None else float(x), b["y"] if y is None else float(y), b["rot"] if rot is None else float(rot))
        self.pull(bid, tgt, (1.0, 1.0, 1.0))
        self._report = None
        return math.hypot(b["x"] - tgt[0], b["y"] - tgt[1]) < 1e-6 and abs(_norm_deg(b["rot"] - tgt[2])) < 1e-6

    def pose_of(self, bid):
        b = self.body(bid)
        return b["x"], b["y"], math.radians(b["rot"])

    def _P(self):
        return {b["id"]: [b["x"], b["y"], math.radians(b["rot"])] for b in self.bodies}

    def _store(self, P, ids):
        for b in self.bodies:
            if b["id"] in ids:
                x, y, t = P[b["id"]]
                b["x"], b["y"], b["rot"] = float(x), float(y), _norm_deg(math.degrees(t))

    def world_pts(self, b, local):
        t = math.radians(b["rot"])
        c, s = math.cos(t), math.sin(t)
        return np.asarray(local, float).reshape(-1, 2) @ np.array([[c, s], [-s, c]]) + np.array([b["x"], b["y"]])

    def to_local(self, b, p):
        t = math.radians(b["rot"])
        c, s = math.cos(t), math.sin(t)
        dx, dy = p[0] - b["x"], p[1] - b["y"]
        return (c * dx + s * dy, -s * dx + c * dy)

    def bbox(self):
        """(xmin, ymin, xmax, ymax) of every body in the world, or None."""
        pts = []
        for b in self.bodies:
            x0, y0, x1, y1 = self.proj_of_body(b).bbox
            pts.append(self.world_pts(b, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]))
        if not pts:
            return None
        a = np.vstack(pts)
        return float(a[:, 0].min()), float(a[:, 1].min()), float(a[:, 0].max()), float(a[:, 1].max())

    # ---- picking and snapping
    def body_at(self, p, tol):
        """The body under the world point p: the one with a line within tol, else the smallest outline box that holds it."""
        best, bd = None, tol
        for b in reversed(self.bodies):
            pr = self.proj_of_body(b)
            q = self.to_local(b, p)
            if len(pr.segs):
                d = _seg_dists(pr.segs, q).min()
                if d <= bd:
                    best, bd = b["id"], d
        if best is not None:
            return best
        inside = []
        for b in self.bodies:
            x0, y0, x1, y1 = self.proj_of_body(b).bbox
            q = self.to_local(b, p)
            if x0 - tol <= q[0] <= x1 + tol and y0 - tol <= q[1] <= y1 + tol:
                inside.append(((x1 - x0) * (y1 - y0), b["id"]))
        return min(inside)[1] if inside else None

    def pick(self, p, snap, line, kinds=("pt", "line", "circle"), skip=()):
        """What is at the world point p: the nearest point within `snap` (an end of a line, the centre of a circle, the middle of a line, a handle of an outline box: where two are
        alike the outline's wins), else the nearest line or circle within `line`.  -> {"body", "ref", "at", "kind", "outline"} or None."""
        best = None
        if "pt" in kinds:
            bd = snap
            for b in self.bodies:
                if b["id"] in skip:
                    continue
                pr = self.proj_of_body(b)
                q = self.to_local(b, p)
                d = np.hypot(pr.pts[:, 0] - q[0], pr.pts[:, 1] - q[1])
                i = int(np.argmin(d))
                if d[i] < bd or (d[i] == bd and best is None):
                    bd = d[i]
                    best = (b, pr, i)
            if best is not None and bd <= snap:
                b, pr, i = best
                ref = {"body": b["id"], "k": "pt", "p": [float(pr.pts[i][0]), float(pr.pts[i][1])]}
                if i < N_OUTLINE:
                    ref["o"] = list(pr.handle[i])
                at = self.world_pts(b, [pr.pts[i]])[0]
                return {"body": b["id"], "ref": ref, "at": (float(at[0]), float(at[1])), "kind": "pt", "outline": i < N_OUTLINE}
        out = None
        bd = line
        for b in self.bodies:
            if b["id"] in skip:
                continue
            pr = self.proj_of_body(b)
            q = self.to_local(b, p)
            if "line" in kinds:
                for side in OUTLINE_SIDES:
                    a, c = pr.outline_line(side)
                    d = _seg_dist(q, a, c) + 1e-9
                    if d < bd and a != c:
                        bd, out = d, (b, "line", {"body": b["id"], "k": "line", "a": [a[0], a[1]], "b": [c[0], c[1]], "o": side}, True)
                if len(pr.la):
                    ds = _seg_dists(np.stack([pr.la, pr.lb], axis=1), q)
                    i = int(np.argmin(ds))
                    if ds[i] < bd:
                        a, c = pr.la[i], pr.lb[i]
                        bd, out = ds[i], (b, "line", {"body": b["id"], "k": "line", "a": [float(a[0]), float(a[1])], "b": [float(c[0]), float(c[1])]}, False)
            if "circle" in kinds:
                for e in pr.circles:
                    d = _circ_dist(e, q)
                    if d < bd:
                        bd, out = d, (b, "circle", {"body": b["id"], "k": "circle", "c": [e["c"][0], e["c"][1]], "r": float(e["r"])}, False)
        if out is None:
            return None
        b, k, ref, outline = out
        return {"body": b["id"], "ref": ref, "at": self.feature_near(ref, p), "kind": k, "outline": outline}

    def feature_near(self, ref, p):
        """The point of a line or circle ref that is nearest to the world point p (for the mark that shows where it is)."""
        b = self.body(ref["body"])
        q = self.to_local(b, p)
        if ref["k"] == "pt":
            at = ref["p"]
        elif ref["k"] == "line":
            a, c = ref["a"], ref["b"]
            ab = (c[0] - a[0], c[1] - a[1])
            L2 = ab[0] ** 2 + ab[1] ** 2
            t = 0.0 if L2 < 1e-18 else max(0.0, min(1.0, ((q[0] - a[0]) * ab[0] + (q[1] - a[1]) * ab[1]) / L2))
            at = (a[0] + ab[0] * t, a[1] + ab[1] * t)
        else:
            cx, cy = ref["c"]
            dx, dy = q[0] - cx, q[1] - cy
            L = math.hypot(dx, dy) or 1.0
            at = (cx + ref["r"] * dx / L, cy + ref["r"] * dy / L)
        w = self.world_pts(b, [at])[0]
        return float(w[0]), float(w[1])

    def snap_move(self, bid, delta, radius, others=None):
        """A drag of body `bid` by `delta` (x, y): when a point of it ends within `radius` of a point of another body, or of a line of another body, the delta that makes them meet.
        -> (delta, None) or (delta, {"mine": ref, "other": ref, "kind": "pt" | "on", "at": (x, y)})."""
        b = self.body(bid)
        pr = self.proj_of_body(b)
        mine = self.world_pts(b, pr.pts) + np.array(delta, float)
        best = None
        for o in self.bodies:
            if o["id"] == bid or (others is not None and o["id"] not in others):
                continue
            po = self.proj_of_body(o)
            theirs = self.world_pts(o, po.pts)
            # point to point: the handles of the outlines first (they come first in the points, and an equal distance keeps the first)
            dx = mine[:, None, 0] - theirs[None, :, 0]
            dy = mine[:, None, 1] - theirs[None, :, 1]
            d = np.hypot(dx, dy)
            if d.size:
                i, j = np.unravel_index(int(np.argmin(d)), d.shape)
                if d[i, j] <= radius and (best is None or d[i, j] < best[0] - 1e-12):
                    best = (float(d[i, j]), "pt", b, o, int(i), int(j), (float(theirs[j][0] - mine[i][0]), float(theirs[j][1] - mine[i][1])))
        if best is None:
            for o in self.bodies:
                if o["id"] == bid or (others is not None and o["id"] not in others):
                    continue
                po = self.proj_of_body(o)
                segs = [(po.outline_line(s)) for s in OUTLINE_SIDES] + [(po.la[i], po.lb[i]) for i in range(len(po.la))]
                for (la, lb) in segs:
                    wa, wb = self.world_pts(o, [la])[0], self.world_pts(o, [lb])[0]
                    L2 = (wb[0] - wa[0]) ** 2 + (wb[1] - wa[1]) ** 2
                    if L2 < 1e-18:
                        continue
                    t = ((mine[:, 0] - wa[0]) * (wb[0] - wa[0]) + (mine[:, 1] - wa[1]) * (wb[1] - wa[1])) / L2
                    t = np.clip(t, 0.0, 1.0)
                    fx, fy = wa[0] + t * (wb[0] - wa[0]), wa[1] + t * (wb[1] - wa[1])
                    d = np.hypot(mine[:, 0] - fx, mine[:, 1] - fy)
                    i = int(np.argmin(d))
                    if d[i] <= radius and (best is None or d[i] < best[0] - 1e-12):
                        best = (float(d[i]), "on", b, o, i, (la, lb), (float(fx[i] - mine[i][0]), float(fy[i] - mine[i][1])), (float(fx[i]), float(fy[i])))
        if best is None:
            return tuple(delta), None
        if best[1] == "pt":
            _d, _k, b, o, i, j, mv = best
            po = self.proj_of_body(o)
            info = {"kind": "pt", "mine": self._pt_ref_of(b, pr, i), "other": self._pt_ref_of(o, po, j), "at": (float(mine[i][0] + mv[0]), float(mine[i][1] + mv[1]))}
        else:
            _d, _k, b, o, i, (la, lb), mv, at = best
            info = {"kind": "on", "mine": self._pt_ref_of(b, pr, i), "other": self._line_ref_of(o, self.proj_of_body(o), la, lb), "at": at}
        return (delta[0] + mv[0], delta[1] + mv[1]), info

    @staticmethod
    def _pt_ref_of(b, pr, i):
        ref = {"body": b["id"], "k": "pt", "p": [float(pr.pts[i][0]), float(pr.pts[i][1])]}
        if i < N_OUTLINE:
            ref["o"] = list(pr.handle[i])
        return ref

    @staticmethod
    def _line_ref_of(o, po, la, lb):
        ref = {"body": o["id"], "k": "line", "a": [float(la[0]), float(la[1])], "b": [float(lb[0]), float(lb[1])]}
        for side in OUTLINE_SIDES:
            a, c = po.outline_line(side)
            if abs(a[0] - la[0]) + abs(a[1] - la[1]) + abs(c[0] - lb[0]) + abs(c[1] - lb[1]) < 1e-9:
                ref["o"] = side
        return ref

    def ref_world(self, ref):
        """A ref in the world as it is now: ("pt", (x, y)) | ("line", a, b) | ("circle", c, r)."""
        P = self._P()
        w = _world(ref, P)
        if ref["k"] == "pt":
            return ("pt", w)
        if ref["k"] == "line":
            return ("line", w[0], w[1])
        return ("circle", w[0], w[1])

    # ---- the relations
    def active(self):
        """The relations that can be solved: their lines are found and their bodies are there."""
        return [r for r in self.relations if not r.get("lost") and all(self.has_body(x["body"]) for x in r["refs"])]

    def check(self, type_, refs):
        """Raises A2DError (with what is wrong) when the picks cannot make this relation."""
        f = fit(type_, refs)
        if f != "ok":
            raise A2DError(describe_fit(type_) if f == "more" else f"A {LABEL[type_].lower()} does not take those picks.  " + describe_fit(type_))
        bodies = {r["body"] for r in refs}
        if len(bodies) == 1 and len(refs) > 1 and type_ not in SAME_BODY_OK:
            raise A2DError("Both picks are on the same body, which does not change shape: pick something on another body.")
        if all(self.body(x)["fixed"] for x in bodies):
            raise A2DError("The body is fixed" if len(bodies) == 1 else "Both bodies are fixed, so the relation could not move anything.")

    def add_relation(self, type_, refs, value=None, auto=False):
        """A relation of the picks.  A distance or an angle takes the value that was typed, else what it measures now.  The bodies move to hold it; when it cannot be held with the
        others it is not added (A2DError) and everything stays where it was.  -> its id."""
        refs = [copy.deepcopy(r) for r in refs]
        self.check(type_, refs)
        P = self._P()
        extra = _measure(type_, refs, P)
        rel = {"id": "", "type": type_, "refs": refs, "auto": bool(auto)}
        rel.update(extra)
        if type_ in VALUED and value is not None:
            rel["value"] = float(value)
        if type_ == "distance" and rel["value"] < 0:
            raise A2DError("A distance cannot be negative.")
        self.counter["relation"] += 1
        rel["id"] = f"r{self.counter['relation']}"
        saved = [(b["x"], b["y"], b["rot"]) for b in self.bodies]
        self.relations.append(rel)
        self._report = None
        out = self.solve({r["body"] for r in refs})
        if not out["ok"] or rel["id"] in self.conflicts():
            for b, s in zip(self.bodies, saved):
                b["x"], b["y"], b["rot"] = s
            self.relations.remove(rel)
            self.counter["relation"] -= 1
            self._report = None
            raise A2DError("That relation cannot hold with the ones that are already there, so it was not added.")
        return rel["id"]

    def set_relation_value(self, rid, value):
        """Type the distance or the angle of a relation again: the bodies move to the new value; when that cannot be (the others hold) nothing changes (A2DError)."""
        rel = self.relation(rid)
        if rel["type"] not in VALUED:
            raise A2DError(f"A {LABEL[rel['type']].lower()} has no number.")
        value = float(value)
        if rel["type"] == "distance" and value < 0:
            raise A2DError("A distance cannot be negative.")
        old, saved = rel["value"], [(b["x"], b["y"], b["rot"]) for b in self.bodies]
        rel["value"] = value
        self._report = None
        out = self.solve({r["body"] for r in rel["refs"]})
        if not out["ok"] or rid in self.conflicts():
            rel["value"] = old
            for b, s in zip(self.bodies, saved):
                b["x"], b["y"], b["rot"] = s
            self._report = None
            raise A2DError("The other relations do not let it be that, so it was not changed.")

    def remove_relation(self, rid):
        r = self.relation(rid)
        self.relations.remove(r)
        self._report = None

    def label(self, rel):
        """What a relation says, for the list: 'Coincident  Panel 1 (point) - Panel 2 (line)'."""
        names = {"pt": "point", "line": "line", "circle": "circle"}
        parts = []
        for r in rel["refs"]:
            try:
                nm = self.body(r["body"])["name"]
            except A2DError:
                nm = "?"
            parts.append(f"{nm} ({names[r['k']]})")
        val = ""
        if rel["type"] == "distance":
            val = f"  {rel['value'] / length_k():.4g} {length_unit()}"
        elif rel["type"] == "angle":
            val = f"  {rel['value']:.4g}°"
        return f"{LABEL[rel['type']]}  " + "  -  ".join(parts) + val + ("  (lost)" if rel.get("lost") else "")

    def rematch(self, bids):
        """The lines of these bodies were made again: every ref of a relation finds its point, line or circle in them (the outline's handles move with the box); a relation whose lines are
        not there any more is lost (it holds nothing and is shown in red until the lines are back or it is deleted)."""
        for rel in self.relations:
            if not any(r["body"] in bids for r in rel["refs"]):
                continue
            lost = False
            for r in rel["refs"]:
                if r["body"] not in bids:
                    continue
                try:
                    pr = self.proj_of_body(self.body(r["body"]))
                except A2DError:
                    lost = True
                    continue
                if not _refind(r, pr):
                    lost = True
            rel["lost"] = lost
        self._report = None

    # ---- solving
    def _movable(self, only=None):
        return {b["id"] for b in self.bodies if not b["fixed"] and (only is None or b["id"] in only)}

    def _components(self, seeds=None, only=None):
        """[(relations, [body ids])]: the relations that tie bodies that can move, grouped so that each group is solved alone; with `seeds` only the groups that hold one of them; with `only`
        only these bodies may move (the others stay where they are, as if they were fixed)."""
        mov = self._movable(only)
        rels = [r for r in self.active() if any(x["body"] in mov for x in r["refs"])]
        parent = {}

        def find(a):
            while parent.setdefault(a, a) != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        for r in rels:
            ids = sorted({x["body"] for x in r["refs"] if x["body"] in mov})
            for i in ids[1:]:
                parent[find(i)] = find(ids[0])
            find(ids[0])
        groups = {}
        for r in rels:
            ids = {x["body"] for x in r["refs"] if x["body"] in mov}
            groups.setdefault(find(next(iter(ids))), []).append(r)
        out = []
        for root, rs in groups.items():
            vs = sorted({x["body"] for r in rs for x in r["refs"] if x["body"] in mov}, key=lambda i: int(i[1:]))
            if seeds is None or any(v in seeds for v in vs):
                out.append((rs, vs))
        return out

    @staticmethod
    def _eval(rels, P):
        out = []
        for r in rels:
            out += _res(r, P)
        return np.array(out, float)

    def _L(self, bid):
        """What a turn of a body costs per radian, in mm: ROT_COST times how far a turn takes its lines (half the diagonal of its box), so the least movement is a slide where one will do."""
        return max(1.0, ROT_COST * self.proj_of_body(self.body(bid)).diag() / 2.0)

    def _Ls(self, vs):
        return [self._L(b) for b in vs]

    @staticmethod
    def _apply(P, vs, Ls, dq, scale=1.0):
        for i, b in enumerate(vs):
            P[b][0] += scale * dq[3 * i]
            P[b][1] += scale * dq[3 * i + 1]
            P[b][2] += scale * dq[3 * i + 2] / Ls[i]

    def _jac(self, rels, P, vs, Ls=None):
        """The derivatives of the residuals by the poses of the bodies `vs` (x, y in mm and the turn in mm of its lines per radian: 3 each), by central differences, one relation at a time
        (a relation holds two bodies at most)."""
        Ls = Ls or self._Ls(vs)
        col = {b: i for i, b in enumerate(vs)}
        rows = [len(_res(r, P)) for r in rels]
        J = np.zeros((sum(rows), 3 * len(vs)))
        at = 0
        for r, n in zip(rels, rows):
            for b in {x["body"] for x in r["refs"]}:
                if b not in col:
                    continue
                for k in range(3):
                    h = HSTEP / Ls[col[b]] if k == 2 else HSTEP
                    old = P[b][k]
                    P[b][k] = old + h
                    up = np.array(_res(r, P))
                    P[b][k] = old - h
                    dn = np.array(_res(r, P))
                    P[b][k] = old
                    J[at:at + n, 3 * col[b] + k] = (up - dn) / (2 * HSTEP)
            at += n
        return J

    def _lm(self, rels, vs, P, maxit=80, turn=True):
        """Levenberg-Marquardt on the poses of `vs` (turn=False: the bodies only slide, their angles are left alone)."""
        n = 3 * len(vs)
        Ls = self._Ls(vs)
        r = self._eval(rels, P)
        mu = 1e-3
        for _ in range(maxit):
            if len(r) == 0 or np.abs(r).max() < TOL:
                return True
            J = self._jac(rels, P, vs, Ls)
            if not turn:
                J[:, 2::3] = 0.0
            A, g = J.T @ J, J.T @ r
            while True:
                try:
                    dq = -np.linalg.solve(A + mu * np.eye(n), g)
                except np.linalg.LinAlgError:
                    mu *= 10
                    if mu > 1e12:
                        return False
                    continue
                Q = {k: list(v) for k, v in P.items()}
                self._apply(Q, vs, Ls, dq)
                rn = self._eval(rels, Q)
                if float(rn @ rn) < float(r @ r):
                    for b in vs:
                        P[b][:] = Q[b]
                    r, mu = rn, max(mu / 5, 1e-12)
                    break
                mu *= 5
                if mu > 1e12:
                    return np.abs(r).max() < BAD
        return np.abs(r).max() < BAD

    def solve(self, seeds=None, only=None):
        """Bring the bodies to where the relations hold (only the groups that hold one of the bodies in `seeds`, else all; with `only`, only those bodies move).  -> {"ok": every group converged}."""
        ok = True
        for rels, vs in self._components(seeds, only):
            P = self._P()
            good = self._lm(rels, vs, P, turn=False)                             # slide first: a body is only turned when the relations cannot be held by sliding
            if not good:
                P = self._P()
                good = self._lm(rels, vs, P)
            self._store(P, set(vs))
            ok = ok and good
        self._report = None
        return {"ok": ok}

    def pull(self, bid, target, weights=(1.0, 1.0, 0.0)):
        """Move body `bid` toward the pose `target` (x, y, degrees) as far as its relations let it: only the pull weights count (a drag pulls x and y; turning pulls all three).  What the
        relations still allow is followed (a body on a line slides along it); what they do not is left (it stays on the line).  Nothing moves a fixed body."""
        b = self.body(bid)
        if b["fixed"]:
            return False
        w = np.array(weights, float)
        tgt = np.array([float(target[0]), float(target[1]), math.radians(float(target[2]))])
        comp = next(((rs, vs) for rs, vs in self._components({bid}) if bid in vs), None)
        P = self._P()
        if comp is None:                                                         # nothing ties it: it goes where it is pulled
            for k in range(3):
                if w[k]:
                    P[bid][k] = tgt[k]
            self._store(P, {bid})
            self._report = None
            return True
        rels, vs = comp
        k0 = 3 * vs.index(bid)
        Ls = self._Ls(vs)
        size = max((self.proj_of_body(self.body(v)).diag() for v in vs), default=100.0)
        move = math.hypot(tgt[0] - P[bid][0], tgt[1] - P[bid][1]) * (1.0 if w[0] or w[1] else 0.0) + abs(_wrap(tgt[2] - P[bid][2])) * size * (1.0 if w[2] else 0.0)
        steps = int(min(60, max(1, math.ceil(move / max(2.0, 0.04 * size)))))
        for s in range(steps):
            for _ in range(2):                                                    # each fraction of the way: pull, then come back onto the relations
                g = np.zeros(3 * len(vs))
                left = steps - s
                g[k0:k0 + 3] = w * np.array([tgt[0] - P[bid][0], tgt[1] - P[bid][1], _wrap(tgt[2] - P[bid][2]) * Ls[k0 // 3]]) / left
                J = self._jac(rels, P, vs, Ls)
                r = self._eval(rels, P)
                self._apply(P, vs, Ls, _step(J, r, g))
        self._lm(rels, vs, P, 30)
        self._store(P, set(vs))
        self._report = None
        return True

    # ---- what is left free
    def conflicts(self):
        """The ids of the relations that do not hold now."""
        P = self._P()
        return [r["id"] for r in self.active() if len(_res(r, P)) and np.abs(_res(r, P)).max() > BAD]

    def report(self):
        """{"dof": the degrees of freedom left, "bodies": {id: dof (3 free ... 0 fully defined; None for a fixed body)}, "redundant": equations that say nothing new, "conflicts": [ids],
        "lost": [ids]}."""
        if self._report is not None:
            return self._report
        mov = [b["id"] for b in self.bodies if not b["fixed"]]
        rels = [r for r in self.active() if any(x["body"] in mov for x in r["refs"])]
        P = self._P()
        J = self._jac(rels, P, mov) if mov and rels else np.zeros((0, 3 * len(mov)))
        n = 3 * len(mov)
        rank, N = 0, np.eye(n)
        if J.shape[0] and n:
            _u, S, Vt = np.linalg.svd(J, full_matrices=True)
            rank = int((S > 1e-8 * max(1.0, S[0])).sum())
            N = Vt[rank:].T
        per = {}
        for i, bid in enumerate(mov):
            blk = N[3 * i:3 * i + 3, :] if N.shape[1] else np.zeros((3, 0))
            per[bid] = int(np.linalg.matrix_rank(blk, tol=1e-6)) if blk.size else 0
        for b in self.bodies:
            if b["fixed"]:
                per[b["id"]] = None
        self._report = {"dof": n - rank, "bodies": per, "redundant": max(0, J.shape[0] - rank), "conflicts": self.conflicts(), "lost": [r["id"] for r in self.relations if r.get("lost")]}
        return self._report

    def status_text(self):
        r = self.report()
        bits = [f"{len(self.bodies)} bod{'y' if len(self.bodies) == 1 else 'ies'}", f"{len(self.relations)} relation{'s' if len(self.relations) != 1 else ''}",
                "fully defined" if r["dof"] == 0 else f"{r['dof']} degree{'s' if r['dof'] != 1 else ''} of freedom"]
        if r["redundant"]:
            bits.append(f"{r['redundant']} redundant")
        if r["conflicts"]:
            bits.append(f"{len(r['conflicts'])} not holding")
        if r["lost"]:
            bits.append(f"{len(r['lost'])} lost")
        return "   ".join(bits)

    # ---- what the block gives to the blocks wired out of it
    def to_assembly(self):
        """The 3D assembly this layout stands for, as the JSON object of a .gpa: every body is a component (with its own copy of its part, the same part once), turned so that the side it
        shows faces the viewer of the workspace (the Top: a part shown from its Front lies with its front up), turned about that direction by the angle of the body, put where the 2D
        assembly puts it (the origin of the part at x on the right and y on the up of the workspace) and fixed there.  The Top view of this assembly is the lines of the 2D assembly (where
        nothing hides anything)."""
        import asm_model as am
        eye_s, up_s, right_s = view_frame(DEFAULT_VIEW)
        Fs = np.stack([right_s, up_s, eye_s], axis=1)
        a = am.Assembly()
        for b in self.bodies:
            m = self.model(b["model"])
            path = a.embed_part(m["name"], m["kind"], m["data"])
            c = a.add_component(path, name=b["name"], pos=tuple(b["x"] * right_s + b["y"] * up_s), fixed=True)
            eye, up, right = view_frame(b.get("view", DEFAULT_VIEW))
            turn = am.rodrigues(eye_s * math.radians(b["rot"])) @ Fs @ np.stack([right, up, eye], axis=1).T      # the side to the front, then the turn on the workspace
            c["rv"] = [float(v) for v in am.rotvec(turn)]
        return json.loads(a.to_json())

    # ---- undo and the file
    def snapshot(self):
        return {"bodies": copy.deepcopy(self.bodies), "relations": copy.deepcopy(self.relations), "counter": dict(self.counter), "models": list(self.models)}

    def restore(self, s):
        self.bodies, self.relations = copy.deepcopy(s["bodies"]), copy.deepcopy(s["relations"])
        self.counter, self.models = dict(s["counter"]), list(s["models"])
        self._report = None

    def to_json(self):
        used = {(b["model"], b.get("view", DEFAULT_VIEW)) for b in self.bodies}
        models = []
        for m in self.models:
            d = dict(m)
            gs = [self.projs[(m["id"], v)].to_json() for v in VIEWS if (m["id"], v) in used and (m["id"], v) in self.projs]
            if gs:
                d["geoms"] = gs
            models.append(d)
        return json.dumps({"format": FORMAT, "version": 1, "models": models, "bodies": self.bodies, "relations": self.relations, "counter": self.counter},
                          separators=(",", ":"))

    @classmethod
    def from_json(cls, text):
        try:
            d = json.loads(text)
            if not isinstance(d, dict) or d.get("format") != FORMAT:
                raise ValueError("it is not an OpenPara 2D assembly")
            a = cls()
            old_view = d.get("view") if d.get("view") in VIEWS else DEFAULT_VIEW          # (a file of before: one side for the whole sheet)
            a.counter = {"model": 0, "body": 0, "relation": 0, **d.get("counter", {})}
            for m in d.get("models", []):
                gs = m.pop("geoms", None) or ([m["geom"]] if m.get("geom") else [])
                m.pop("geom", None)
                a.models.append(m)
                for g in gs:
                    try:
                        a.projs[(m["id"], g["view"])] = Proj.from_json(g)
                    except Exception:                                           # noqa: BLE001 (damaged lines: they are made again from the model)
                        pass
            ids = {m["id"] for m in a.models}
            a.bodies = [dict(b, view=b["view"] if b.get("view") in VIEWS else old_view) for b in d.get("bodies", []) if b.get("model") in ids]
            bids = {b["id"] for b in a.bodies}
            a.relations = [r for r in d.get("relations", []) if r.get("type") in LABEL and all(x.get("body") in bids for x in r.get("refs", []))]
            return a
        except (ValueError, KeyError, TypeError) as ex:
            raise A2DError(str(ex))


# ---------------------------------------------------------------------------------------------------------------------------- helpers
def _norm_deg(a):
    a = (float(a) + 180.0) % 360.0 - 180.0
    return 180.0 if abs(a + 180.0) < 1e-12 else a


def _seg_dist(p, a, b):
    ab = (b[0] - a[0], b[1] - a[1])
    L2 = ab[0] * ab[0] + ab[1] * ab[1]
    t = 0.0 if L2 < 1e-18 else max(0.0, min(1.0, ((p[0] - a[0]) * ab[0] + (p[1] - a[1]) * ab[1]) / L2))
    return math.hypot(p[0] - (a[0] + ab[0] * t), p[1] - (a[1] + ab[1] * t))


def _seg_dists(segs, q):
    """The distances of the point q from every segment of segs (N, 2, 2)."""
    a, b = segs[:, 0, :], segs[:, 1, :]
    ab = b - a
    L2 = np.maximum((ab * ab).sum(axis=1), 1e-18)
    t = np.clip(((q[0] - a[:, 0]) * ab[:, 0] + (q[1] - a[:, 1]) * ab[:, 1]) / L2, 0.0, 1.0)
    return np.hypot(q[0] - (a[:, 0] + ab[:, 0] * t), q[1] - (a[:, 1] + ab[:, 1] * t))


def _circ_dist(e, q):
    c, r = e["c"], e["r"]
    d = abs(math.hypot(q[0] - c[0], q[1] - c[1]) - r)
    if e["t"] == "circle":
        return d
    ang = math.atan2(q[1] - c[1], q[0] - c[0])
    if (ang - e["a0"]) % (2 * math.pi) <= (e["a1"] - e["a0"]) % (2 * math.pi) + 1e-9:
        return d
    p = e["pts"]
    return min(math.hypot(q[0] - p[0][0], q[1] - p[0][1]), math.hypot(q[0] - p[-1][0], q[1] - p[-1][1]))


def _refind(ref, pr):
    """The ref finds its point, line or circle in the new lines of its body (changing the ref's numbers); False when it is not there."""
    tol = max(1e-6, 1e-4 * pr.diag())
    k = ref["k"]
    if "o" in ref:
        if k == "pt":
            ref["p"] = list(pr.outline_pt(*ref["o"]))
        else:
            a, c = pr.outline_line(ref["o"])
            ref["a"], ref["b"] = list(a), list(c)
        return True
    if k == "pt":
        d = np.hypot(pr.pts[:, 0] - ref["p"][0], pr.pts[:, 1] - ref["p"][1])
        i = int(np.argmin(d))
        if d[i] > tol:
            return False
        ref["p"] = [float(pr.pts[i][0]), float(pr.pts[i][1])]
        return True
    if k == "line":
        for e in pr.lines:
            if _close(e["a"], ref["a"], tol) and _close(e["b"], ref["b"], tol):
                ref["a"], ref["b"] = list(e["a"]), list(e["b"])
                return True
            if _close(e["a"], ref["b"], tol) and _close(e["b"], ref["a"], tol):
                ref["a"], ref["b"] = list(e["b"]), list(e["a"])
                return True
        return False
    for e in pr.circles:
        if _close(e["c"], ref["c"], tol) and abs(e["r"] - ref["r"]) <= tol:
            ref["c"], ref["r"] = list(e["c"]), float(e["r"])
            return True
    return False


def _close(p, q, tol):
    return math.hypot(p[0] - q[0], p[1] - q[1]) <= tol


def _step(J, r, g):
    """One step that corrects the residuals r (the smallest one that does) and follows as much of the pull g as the relations leave free (g projected onto the null space of J)."""
    n = J.shape[1]
    if J.shape[0] == 0:
        return g
    _u, S, Vt = np.linalg.svd(J, full_matrices=True)
    k = int((S > 1e-8 * max(1.0, S[0])).sum())
    U = _u
    corr = -(Vt[:k].T @ ((U[:, :k].T @ r) / S[:k])) if k else np.zeros(n)
    N = Vt[k:].T
    return corr + (N @ (N.T @ g) if N.shape[1] else 0.0)
