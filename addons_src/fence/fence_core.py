"""fence_core.py - the Fencing Generator add-on's engine: a fence (wire mesh panels) laid over an ASSEMBLY.  No window in it.

The input is an assembly: a Part (one component), an Assembly, or a Truss (which is an assembly of its members).  The output is an assembly again: the input
as it is, plus one component for each wire mesh panel (or the panels alone).  A panel is a Part whose only feature is a "fencemesh" feature: the recipe of the
mesh (where its plane is, the area it covers, the pattern) kept in the file, from which the wires are made as solids when the part is built (fence_ext.py).
So the fence can be put in a bigger assembly like any other part, and it moves with the frame it was made for.

  project dict      {"format": "openpara-fence", "version": 1, "name", "source": {"name", "origin", "asm": the input assembly's JSON text} or None,
                     "panels": [{"id", "name", "params": {...}, "pick": {"plane": spec or None, "bnd": [spec, ...]}}], "counter", "output": {"fence_only"}}
  a pick spec       {"k": "base", "n": "Front"|"Top"|"Right"}  a plane of the assembly's own frame
                    {"k": "aref", "id": reference plane id}  a reference plane the input assembly was given
                    {"k": "face"|"edge", "c": component id, "r": ref}  a face / an edge of a component, as asm_model.face_ref / edge_ref (or, for a round face, {"c": [x, y, z], "g": "CYLINDER"})
                    a boundary pick may also carry "off": its own offset (text or number), in place of the panel's, perpendicular to the edge in the plane
                    the plane pick may carry "off" too: a distance (text or number) the plane is moved along its normal - a base plane, a reference plane or a face
                    {"k": "ref", "refs": [assembly reference, ...], "t": plane type of refgeo.PLANE_TYPES or None (follows the picks), "d": distance, "ang": angle, "flip": bool}
                      a plane made the way the assembly makes a reference plane (asm_refs.py): up to three references - {"c": component id, "k": "face"|"edge"|"vertex", "r": ref}, or of the
                      assembly {"c": "@", "k": "plane"|"axis"|"origin", "r": {"n": base plane name} | {"id": reference id} | None} - and a type (offset, angle, parallel, perpendicular, mid plane,
                      through 3 points, coincident).  The older "base" / "aref" / "face" picks (with "off") still work; the window shows them as the same plane made with this tool (as_ref_plane).
  Scene(text, cfg=None)   the input assembly loaded without a window: the placed bodies, in the assembly's frame, in the configuration cfg ({"id", "name"}; cfg_model.py)
  build_panel       picks -> plane, boundary, region, wires (wiremesh.py)          make_output   the output assembly
All lengths are mm.
"""
import hashlib
import json
import math
import os

import numpy as np

import wiremesh as W

FORMAT = "openpara-fence"
KIND = "fencemesh"                       # the feature kind of the part a panel is made into
SOURCE_FILE = "source.gpa"
MAX_SOLIDS = 20000                       # a panel with more wires than this is not turned into solids (it would take minutes to show)
S3 = math.sqrt(3.0)

# a parameter is (key, label, default, kind, tip); kind: "length" | "float" | "angle" | "choice:a|b|..."
PARAMS = [
    ("src", "Boundary from", "outline", "choice:outline|centre", "Outline: the edges or flat faces you pick are the edge of the mesh.  Tube centre: pick the tubes - a flat face of each, the round face of a round tube, or the top of a welded frame; the mesh spans their middle lines."),
    ("offset", "Offset", "0", "length", "Moves the edge of the mesh from the boundary.  0 puts it right on the boundary."),
    ("side", "Offset goes", "in", "choice:in|out", "In: the mesh is smaller than the boundary.  Out: the mesh is larger than the boundary (to reach past the tubes, for instance)."),
    ("pattern", "Pattern", "chicken", "choice:chicken|welded|chain", "Chicken wire: twisted hexagons.  Welded mesh: wires crossing at right angles.  Chain link: a diamond weave."),
    ("mesh", "Mesh size", "25", "length", "The opening of the mesh: across the flats of a hexagon, or the spacing of the wires."),
    ("mesh_w", "Opening width", "", "length", "Welded mesh: the spacing of the vertical wires.  Chain link: the width of one diamond, corner to corner.  Empty: the mesh size (for chain link, a diamond whose flat sides are that far apart)."),
    ("mesh_h", "Opening height", "", "length", "Welded mesh: the spacing of the horizontal wires.  Chain link: the height of one diamond, corner to corner.  Empty: the same as the width."),
    ("wire", "Wire diameter", "1.2", "length", "The thickness of the wire."),
    ("angle", "Turn the pattern by (deg)", "0", "angle", "Turns the pattern about the plane's normal.  0 lines up with the plane's X direction."),
]
ADVANCED = [
    ("twists", "Twists per hex side", "1.5", "float", "Chicken wire only: how many turns the two wires make round each other on a twisted side."),
    ("detail", "Show the twists", "no", "choice:no|yes", "Draws the twisted wires as two strands in the view.  Slower on a large area; the numbers and the solids do not change."),
]
CHOICE_TEXT = {"outline": "Outline", "centre": "Tube centre", "in": "Inward", "out": "Outward", "chicken": "Chicken wire", "welded": "Welded mesh",
               "chain": "Chain link", "no": "No", "yes": "Yes"}


class FenceError(ValueError):
    """A problem with the fence, in words for the person who sees it."""


_FUNCS = {"sin": lambda a: math.sin(math.radians(a)), "cos": lambda a: math.cos(math.radians(a)), "tan": lambda a: math.tan(math.radians(a)),
          "sqrt": math.sqrt, "abs": abs, "min": min, "max": max, "pi": math.pi, "round": round}


def num(text):
    """A number or a simple formula -> float."""
    if isinstance(text, (int, float)):
        return float(text)
    t = str(text).strip().replace("^", "**")
    if not t:
        raise FenceError("an empty field")
    try:
        return float(eval(t, {"__builtins__": {}}, dict(_FUNCS)))
    except Exception as ex:                                                 # noqa: BLE001
        raise FenceError(f"'{text}': {ex}")


def defaults():
    return {k: d for k, _l, d, _t, _tip in PARAMS + ADVANCED}


OPTIONAL = ("mesh_w", "mesh_h")              # numbers that may be left empty (the value is then None: see opening())


def numbers(raw):
    """The parameters of a panel as numbers (and strings for the choices; None for an optional number that is empty)."""
    out = {}
    for k, _label, d, t, _tip in PARAMS + ADVANCED:
        v = (raw or {}).get(k, d)
        if k in OPTIONAL and (v is None or str(v).strip() in ("", "None")):
            out[k] = None
            continue
        out[k] = str(v) if t.startswith("choice") else num(v)
    return out


def opening(v):
    """(width, height) of one opening of a welded mesh or a chain link from the numbers of a panel, or None for chicken wire (see wiremesh.openings).
    An empty height is the width."""
    if v["pattern"] == "chicken":
        return None
    w, h = v.get("mesh_w"), v.get("mesh_h")
    if w and not h:
        h = w
    return (w, h)


# ------------------------------------------------------------------------------------------------------- the project
def new_project(name="Fence"):
    return {"format": FORMAT, "version": 1, "name": name, "source": None, "panels": [], "counter": 0, "output": {"fence_only": False}}


def to_json(p):
    return json.dumps(p, indent=1)


def from_json(text):
    p = json.loads(text)
    if p.get("format") != FORMAT:
        raise FenceError("this is not a fence project")
    base = new_project(p.get("name", "Fence"))
    base.update(p)
    base["output"] = {**new_project()["output"], **(p.get("output") or {})}
    for pn in base["panels"]:
        pn["params"] = {**defaults(), **(pn.get("params") or {})}
        pk = pn.setdefault("pick", {})
        pk.setdefault("plane", None)
        pk.setdefault("bnd", [])
    return base


def save(p, folder):
    """project.json and source.gpa (the one copy of the input assembly) in the project folder."""
    os.makedirs(folder, exist_ok=True)
    import fileio
    slim = dict(p)
    src = p.get("source")
    if src and src.get("asm"):
        fileio.write_text(os.path.join(folder, SOURCE_FILE), src["asm"])
        slim["source"] = {"name": src["name"], "origin": src.get("origin", "assembly"), "file": SOURCE_FILE}
    fileio.write_text(os.path.join(folder, "project.json"), to_json(slim))
    return os.path.join(folder, "project.json")


def load(folder):
    if not os.path.isdir(folder):
        folder = os.path.dirname(folder)
    with open(os.path.join(folder, "project.json"), encoding="utf-8") as f:
        p = from_json(f.read())
    src = p.get("source")
    if src and not src.get("asm"):
        path = os.path.join(folder, src.get("file") or SOURCE_FILE)
        try:
            with open(path, encoding="utf-8") as f:
                src["asm"] = f.read()
        except OSError:
            raise FenceError(f"the input file {os.path.basename(path)} is missing from the project folder")
    return p


def add_panel(p, params=None):
    p["counter"] = int(p.get("counter", 0)) + 1
    panel = {"id": f"F{p['counter']}", "name": f"Panel {p['counter']}", "params": {**defaults(), **(params or {})}, "pick": {"plane": None, "bnd": []}}
    p["panels"].append(panel)
    return panel


def panel_by_id(p, pid):
    return next((q for q in p["panels"] if q["id"] == pid), None)


def remove_panel(p, pid):
    p["panels"] = [q for q in p["panels"] if q["id"] != pid]


# ------------------------------------------------------------------------------------------------------- the input
def wrap_part(text, name):
    """A part file's text as an assembly of one component (the part is kept inside it); a part with several configurations gives an assembly with a row of each name."""
    import asm_model as am
    try:
        obj = json.loads(text)
    except ValueError as ex:
        raise FenceError(f"{name} is not a part file: {ex}")
    a = am.Assembly()
    path = a.embed_part(name, "part", obj)
    comp = a.add_component(path, name, fixed=True)
    import asm_cfg_follow
    asm_cfg_follow.follow(a.cfg, [comp], lambda c: obj.get("cfg"))           # a part with several configurations: the assembly has a row for each (CFG-16), as one made in its window has
    return a.to_json()


def source_from_text(text, name, origin):
    """origin "part": a part's JSON text (wrapped into an assembly); "assembly" / "truss": an assembly's JSON text with its parts inside it."""
    asm = wrap_part(text, name) if origin == "part" else text
    try:
        import asm_model as am
        am.Assembly.from_json(asm)
    except Exception as ex:                                                  # noqa: BLE001
        raise FenceError(f"{name} could not be read as an assembly: {ex}")
    return {"name": name, "origin": origin, "asm": asm}


def source_from_file(path):
    """A .gpd (part) or .gpa (assembly) file; an assembly that refers to part files gets them copied inside it."""
    name = os.path.splitext(os.path.basename(path))[0]
    low = path.lower()
    try:
        if low.endswith(".gpa"):
            import asm_embed
            text, _warns = asm_embed.self_contained_text(path)
            return source_from_text(text, name, "assembly")
        with open(path, encoding="utf-8") as f:
            return source_from_text(f.read(), name, "part")
    except FenceError:
        raise
    except Exception as ex:                                                  # noqa: BLE001
        raise FenceError(f"{os.path.basename(path)} could not be read: {ex}")


class Body:
    """A component of the input: its part's solid in the part's own coordinates, and where the assembly puts it."""

    def __init__(self, comp, doc, T):
        self.id, self.name, self.comp, self.doc = comp["id"], comp["name"], comp, doc
        self.solid = doc.solid
        self.T = np.array(T, float)
        self.R, self.t = self.T[:3, :3], self.T[:3, 3]
        self._world = None
        self._next = None

    def neighbours(self, face):
        """The faces that share an edge with a face of this body (found once for the body)."""
        import naming
        if self._next is None:
            self._next = naming.face_neighbours(self.solid)
        return self._next.get(face, set())

    def world(self):
        """The solid where the assembly puts it."""
        if self._world is None:
            import asm_sub
            self._world = asm_sub.place(self.solid, self.T)
        return self._world

    def to_world(self, pts):
        return np.asarray(pts, float).reshape(-1, 3) @ self.R.T + self.t


class Scene:
    """The input assembly loaded without a window: .bodies (visible components that have a solid), .errors (what could not be built)."""

    def __init__(self, text, cfg=None):
        import assembly                                                      # noqa: F401 - installs the loader's methods (part_doc, ...)
        import cfg_model
        import asm_model as am
        import asm_patterns
        import asm_sub
        L = asm_sub.Loader("fence-input", None, ())
        try:
            L.asm = am.Assembly.from_json(text)
            L.wire(L.asm)
            self.configs, active = cfg_model.configs(L.asm)                  # the configurations of the input, and the one the project chose (found by its id, then its name)
            name = cfg_model.resolve(L.asm, cfg)
            self.shown, self.gone = name or active, (cfg if cfg and not name else None)
            if name and name != active:
                L.asm.cfg_apply(name)
            try:
                asm_patterns.rebuild_derived(L)
                L.asm.solve()
                asm_patterns.rebuild_derived(L)
            except am.MateError:
                pass
        except Exception as ex:                                              # noqa: BLE001
            raise FenceError(f"the input assembly could not be loaded: {ex}")
        self.L, self.asm = L, L.asm
        self.bodies, self.errors = [], []
        for c in self.asm.components:
            if c.get("hidden") or c.get("suppressed"):
                continue
            src = (self.asm.root(c) or c) if c.get("derived") else c
            try:
                d = L.part_doc(src) if src is not None else None
            except Exception as ex:                                          # noqa: BLE001
                d = None
                self.errors.append(f"{c['name']}: {ex}")
            if d is None or d.solid is None:
                if d is None:
                    self.errors.append(f"{c['name']}: its part could not be loaded")
                continue
            self.bodies.append(Body(c, d, self.asm.T4(c)))

    def body(self, cid):
        b = next((b for b in self.bodies if b.id == cid), None)
        if b is None:
            c = next((c for c in self.asm.components if c["id"] == cid), None)
            if c is None:
                raise FenceError(f"the component {cid} it refers to is no longer in the assembly")
            raise FenceError(f"the component {cid} ({c['name']}) it refers to is no longer in the assembly in this configuration (suppressed, hidden or without a shape there)")
        return b

    def size(self):
        """The diagonal of the box round the input (mm)."""
        lo, hi = np.full(3, 1e30), np.full(3, -1e30)
        for b in self.bodies:
            bb = b.world().bounding_box()
            lo, hi = np.minimum(lo, [bb.min.X, bb.min.Y, bb.min.Z]), np.maximum(hi, [bb.max.X, bb.max.Y, bb.max.Z])
        return float(np.linalg.norm(hi - lo)) if self.bodies else 0.0


# ------------------------------------------------------------------------------------------------------- picks
def _v(p):
    return np.array([p.X, p.Y, p.Z], float)


def find_face(solid, r):
    """The face of a part a pick refers to: by its name (naming.py), else the one of the same kind whose middle is nearest the middle that was picked (flat faces must also face the same way)."""
    import naming as nmg
    eff = r if (r.get("g") or "name" in r) else dict(r, g="PLANE")
    return nmg.resolve_face(eff, solid).require(FenceError)


def find_edge(solid, r):
    import naming as nmg
    return nmg.resolve_edge(r, solid).require(FenceError)


def face_pick(body, face):
    """The pick spec for a face of a body: its names, and where it was (flat faces by plane and place, round ones by kind and where their middle is)."""
    import asm_model as am
    return {"k": "face", "c": body.id, "r": am.face_ref(face, body.solid)}


def edge_pick(body, edge):
    import asm_model as am
    return {"k": "edge", "c": body.id, "r": am.edge_ref(edge, body.solid)}


# ------------------------------------------------------------------------------------------------------- picks that follow a member from size to size
# An input with several sizes (the Truss Generator's configurations) gives a member one stored shape for each size, so the names of its faces ("F1/face/2" in one size, "F2/face/2" in
# the next) and the place of its faces differ from size to size, while the member (the component) stays the same.  A pick is therefore also remembered by what it IS in the member -
# a round wall of this radius along this axis, a flat face that faces this way at this place in the member, an edge that runs this way there - the "role" of the pick.  The role is
# read from the size the picks were made in (the project's configuration) every time the panel is built, so nothing extra is saved in the project, and it is what finds the pick again
# in every other size.  Everything is in the member's own coordinates, so where the assembly puts the member does not matter.
ROLE_ACCEPT = 0.1                       # how far (as a fraction of the member's size) a flat face or an edge may lie from where the role says; farther is another face
ROLE_LOOSE = 0.25                       # ... the same for a face found by its name: the name is kept unless the role says it is something else altogether
ROLE_PARALLEL = 0.999                   # |cos| of the angle between two axes that are the same axis
ROLE_FACING = 0.98                      # cos of the angle between the normals of two flat faces that face the same way


def _extent(solid):
    """(low corner, size) of the box round a member's shape in its own coordinates; the size never reaches zero."""
    bb = solid.bounding_box()
    lo = np.array([bb.min.X, bb.min.Y, bb.min.Z], float)
    hi = np.array([bb.max.X, bb.max.Y, bb.max.Z], float)
    diag = max(float(np.linalg.norm(hi - lo)), 1e-9)
    return lo, np.maximum(hi - lo, 1e-3 * diag), diag


def _unit3(v):
    v = np.asarray(v, float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else v


def _role_point(solid, p):
    lo, size, diag = _extent(solid)
    return [float(x) for x in p], [float(x) for x in (np.asarray(p, float) - lo) / size], diag


def role_of_face(solid, face):
    """What a picked face is in its member (a dict that is kept as JSON), or None for a kind of face a pick is never made of."""
    import asm_model as am
    g = face.geom_type.name
    if g not in ("PLANE", "CYLINDER"):
        return None
    p, fr, diag = _role_point(solid, _v(face.center()))
    role = {"g": g, "p": p, "fr": fr, "diag": diag}
    if g == "PLANE":
        role["n"] = [float(x) for x in _unit3(_v(face.normal_at()))]
    else:
        ent = am.face_entity(face)
        role.update(r=float(ent["r"]), d=[float(x) for x in _unit3(ent["d"])], ap=[float(x) for x in ent["p"]])
    return role


def role_of_edge(solid, edge):
    """What a picked edge is in its member: its kind, the way it runs, where its middle is (and its radius for a circle)."""
    p, fr, diag = _role_point(solid, _v(edge.position_at(0.5)))
    role = {"g": edge.geom_type.name, "p": p, "fr": fr, "diag": diag, "d": [float(x) for x in _unit3(_v(edge.tangent_at(0.5)))]}
    if role["g"] == "CIRCLE":
        role["r"] = float(edge.radius)
    return role


def _role_score(role, solid, q):
    """How far the point q (in the member's coordinates, in the size it is in now) is from where the role says, as a fraction of the member: the nearer of 'the same place in
    the member' (a face at the far end stays at the far end) and 'the same distance from where the member starts' (a face a hand from the start stays a hand from it)."""
    lo, size, _d = _extent(solid)
    near_abs = float(np.linalg.norm(np.asarray(q, float) - np.asarray(role["p"], float))) / max(role["diag"], 1e-9)
    near_rel = float(np.linalg.norm((np.asarray(q, float) - lo) / size - np.asarray(role["fr"], float)))
    return min(near_abs, near_rel)


def _same_radius(a, b):
    return abs(float(a) - float(b)) <= 1e-4 * max(float(a), 1.0)


def _face_fits(role, solid, face, limit):
    """Is this face what the role says: the same kind, and the same radius round the same axis (a round wall), or facing the same way at about the same place (a flat face)?"""
    import asm_model as am
    if face.geom_type.name != role["g"]:
        return False
    if role["g"] == "CYLINDER":
        ent = am.face_entity(face)
        return _same_radius(ent["r"], role["r"]) and abs(float(_unit3(ent["d"]) @ np.asarray(role["d"], float))) >= ROLE_PARALLEL
    if float(_unit3(_v(face.normal_at())) @ np.asarray(role["n"], float)) < ROLE_FACING:
        return False
    return _role_score(role, solid, _v(face.center())) <= limit


def _edge_fits(role, solid, edge, limit):
    if edge.geom_type.name != role["g"]:
        return False
    if abs(float(_unit3(_v(edge.tangent_at(0.5))) @ np.asarray(role["d"], float))) < ROLE_FACING:
        return False
    if role["g"] == "CIRCLE" and not _same_radius(edge.radius, role["r"]):
        return False
    return _role_score(role, solid, _v(edge.position_at(0.5))) <= limit


def _the_one(cands, what, where, accept=ROLE_ACCEPT):
    """The best of [(score, thing)] that is near enough.  Raises FenceError when there is none, or when the two best are equally good."""
    cands = sorted((c for c in cands if c[0] <= accept), key=lambda c: c[0])
    if not cands:
        raise FenceError(f"{where} has no {what} like the one that was picked")
    if len(cands) > 1 and cands[1][0] - cands[0][0] < 1e-4:
        raise FenceError(f"{where} has more than one {what} like the one that was picked, and nothing says which")
    return cands[0][1]


def _off_axis(p, ap0, d0):
    """How far the point p is from the line through ap0 along d0."""
    v = np.asarray(p, float) - ap0
    return float(np.linalg.norm(v - (v @ d0) * d0))


def role_find_face(body, role):
    """The face of the member that the role describes, in the size the member is in now.  Raises FenceError."""
    import asm_model as am
    where = f"{body.name}"
    if role["g"] == "CYLINDER":
        ap0, d0, r0 = np.asarray(role["ap"], float), _unit3(role["d"]), float(role["r"])
        tol = 1e-3 * max(r0, 1.0)
        lines = []                                                           # [axis point, axis direction, [faces]]: the walls that lie round the same axis line are one tube
        for f in body.solid.faces():
            if f.geom_type.name != "CYLINDER" or not _face_fits(role, body.solid, f, 1.0):
                continue
            ent = am.face_entity(f)
            p = np.asarray(ent["p"], float)
            ln = next((ln for ln in lines if _off_axis(p, ln[0], ln[1]) <= tol), None)
            if ln is None:
                lines.append([p, _unit3(ent["d"]), [f]])
            else:
                ln[2].append(f)
        if not lines:
            raise FenceError(f"{where} has no round wall of radius {r0:.4g} along the axis that was picked")
        lines.sort(key=lambda ln: _off_axis(ln[0], ap0, d0))
        if len(lines) > 1 and _off_axis(lines[1][0], ap0, d0) - _off_axis(lines[0][0], ap0, d0) < tol:
            raise FenceError(f"{where} has more than one round tube of radius {r0:.4g}, and nothing says which")
        return max(lines[0][2], key=lambda f: float(f.area))                  # the biggest wall of the tube
    cands = [(_role_score(role, body.solid, _v(f.center())), f) for f in body.solid.faces()
             if f.geom_type.name == role["g"] and float(_unit3(_v(f.normal_at())) @ np.asarray(role["n"], float)) >= ROLE_FACING]
    return _the_one(cands, "flat face that faces the same way near the same place", where)


def role_find_edge(body, role):
    cands = [(_role_score(role, body.solid, _v(e.position_at(0.5))), e) for e in body.solid.edges() if _edge_fits(role, body.solid, e, 1e9)]
    return _the_one(cands, "edge that runs the same way near the same place", f"{body.name}")


def _own_feature_names(ref, solid):
    """The ref with its names turned to the feature the member has in this size: a member kept one stored shape for each size (feature F1 for one, F2 for the next) and
    only the one of the size it is in is on, so the names of a pick made in another size are the same names under this feature's id.  None when there is nothing to turn."""
    import re
    import naming as nmg
    nm = nmg.names_of(solid)
    names = ref.get("name")
    if nm is None or not len(nm) or not names:
        return None
    fids = {n.split("/")[0] for n in nm.inverse()}
    if len(fids) != 1:
        return None
    (fid,) = fids
    new = [re.sub(r"(?<![\w])F\d+(?=/)", fid, n) for n in names]
    return None if new == list(names) else dict(ref, name=new)


def pick_face(body, spec, role=None):
    """The face a boundary pick is of, in the size `body` is in.  Without a role (the size the picks were made in) it is found as always, by its names and then by where it was.  With
    the role of the pick (read in the size it was made in) a face found by its names is kept if it fits the role; if not, the names under this size's own feature are tried, and
    then the role itself: what the face is in the member."""
    if role is None:
        return find_face(body.solid, spec["r"])
    tries = [spec["r"]]
    own = _own_feature_names(spec["r"], body.solid)
    if own is not None:
        tries.append(own)
    for r in tries:
        try:
            f = find_face(body.solid, r)
        except FenceError:
            continue
        if _face_fits(role, body.solid, f, ROLE_LOOSE):
            return f
    return role_find_face(body, role)


def pick_edge(body, spec, role=None):
    if role is None:
        return find_edge(body.solid, spec["r"])
    tries = [spec["r"]]
    own = _own_feature_names(spec["r"], body.solid)
    if own is not None:
        tries.append(own)
    for r in tries:
        try:
            e = find_edge(body.solid, r)
        except FenceError:
            continue
        if _edge_fits(role, body.solid, e, ROLE_LOOSE):
            return e
    return role_find_edge(body, role)


def _role_of_ref(scene, ref):
    """The role of a face or an edge of a member that a reference or a pick points at, read in this scene; None for anything else or for what cannot be found here."""
    try:
        if ref.get("c") == "@" or ref.get("k") not in ("face", "edge"):
            return None
        b = scene.body(ref["c"])
        if ref["k"] == "face":
            return role_of_face(b.solid, find_face(b.solid, ref["r"]))
        return role_of_edge(b.solid, find_edge(b.solid, ref["r"]))
    except Exception:                                                        # noqa: BLE001 - the pick itself says what is wrong when the panel is built
        return None


def pick_roles(scene, panel):
    """{"bnd": [the role of each boundary pick of the panel], "plane": [the role of each pick the plane is made of]}, read in this scene (the size the picks were made in);
    None for a pick that is no face or edge of a member, or cannot be read here."""
    pl = panel["pick"].get("plane")
    if not pl:
        plane = []
    elif pl["k"] == "ref":
        plane = [_role_of_ref(scene, r) for r in pl["refs"]]
    elif pl["k"] == "face":
        plane = [_role_of_ref(scene, {"c": pl["c"], "k": "face", "r": pl["r"]})]
    else:
        plane = []
    return {"bnd": [_role_of_ref(scene, spec) for spec in panel["pick"]["bnd"]], "plane": plane}


def _edge_pts(e):
    import settings
    return np.array([tuple(p) for p in settings.edge_points(e)], float).reshape(-1, 3)


def _face_polylines(face, outer_only=False):
    wires = [face.outer_wire()] + ([] if outer_only else list(face.inner_wires()))
    return [_edge_pts(e) for w in wires for e in w.edges()]


def _wire_polylines(wire):
    return [_edge_pts(e) for e in wire.edges()]


def plane_of(scene, spec, roles=None):
    """roles: what the picks the plane is made of are in their members (pick_roles), for a scene of another size than the one they were picked in.
    The Frame a plane pick gives: a plane made with the tool ("ref"), or - the older picks - a base plane of the assembly, a reference plane or a flat face of a component, moved along its normal by the pick's own "off"
    (positive: the way the normal points, the way the view draws it), so a plane that is only there to hold an offset needs no assembly of its own."""
    if spec["k"] == "ref":
        ent = ref_plane(scene, spec, roles)
        return W.Frame(np.asarray(ent["p"], float), np.asarray(ent["n"], float), np.asarray(ent["x"], float) if ent.get("x") is not None else None)
    fr = _plane_frame(scene, spec, roles[0] if roles else None)
    o = own_offset(spec)
    if o is not None:
        d = num(o)
        if abs(d) > 0.0:
            fr = W.Frame(fr.o + d * fr.n, fr.n, fr.ex)
    return fr


def _plane_frame(scene, spec, role=None):
    """The plane a pick names, before its offset."""
    import asm_model as am
    if spec["k"] == "base":
        return W.Frame(np.zeros(3), am.BASE_N[spec["n"]], am.BASE_X[spec["n"]])
    if spec["k"] == "aref":
        try:
            ent = scene.asm.ref_entity(spec["id"])
        except Exception as ex:                                              # noqa: BLE001
            raise FenceError(str(ex))
        if ent.get("t") != "plane":
            raise FenceError("a reference axis is not a plane")
        return W.Frame(np.asarray(ent["p"], float), np.asarray(ent["n"], float), np.asarray(ent["x"], float) if ent.get("x") is not None else None)
    if spec["k"] != "face":
        raise FenceError("the plane is a flat face or a plane")
    b = scene.body(spec["c"])
    face = pick_face(b, spec, role)
    if face.geom_type.name != "PLANE":
        raise FenceError("the plane must be a flat face, or a plane")
    return W.Frame(b.R @ _v(face.center()) + b.t, b.R @ _v(face.normal_at()), None)


def new_ref_plane():
    """A plane pick that has nothing picked yet (what the tool keeps while the person chooses the type before picking).  The distance starts at 0: the mesh lies in what is picked."""
    return {"k": "ref", "refs": [], "t": None, "d": "0", "ang": "45", "flip": False}


def plane_picked(spec):
    """The plane pick has something to make a plane of."""
    return bool(spec) and (spec["k"] != "ref" or bool(spec["refs"]))


def _ref_by_role(b, ref, role):
    """The entity (in the member's coordinates) of a face or an edge reference in another size than the one it was picked in: found by its names, else by what it is in the member."""
    import asm_model as am
    import naming as nmg
    r = ref.get("r") or {}
    if ref["k"] == "face":
        ent = am.face_entity(pick_face(b, {"r": r}, role))
    else:
        ent = am.edge_entity(pick_edge(b, {"r": r}, role))
    if ent.get("t") in ("axis", "line", "circle") and "d" in ent:
        ent["d"] = ent["d"] * nmg.turn_to(ent["d"], r)
    return ent


def ref_entity(scene, ref, role=None):
    """The geometry (refgeo entity, in the assembly's frame) an assembly-style reference points at - a face, an edge or a vertex of a component of the input, or a plane, an axis or the
    origin of the assembly itself.  Raises FenceError.  role: what the face or the edge is in its member (role_of_face), for a scene of another size than the one it was picked in."""
    import asm_model as am
    try:
        if ref["c"] == "@" or ref["k"] in ("plane", "axis"):
            return scene.asm.entity(ref)
        b = scene.body(ref["c"])
        r = ref.get("r") or {}
        if ref["k"] == "face" and not (r.get("g") or "name" in r):          # an old pick: a flat face, found by where it was
            ref = dict(ref, r=dict(r, g="PLANE"))
        if role is not None and ref["k"] in ("face", "edge"):
            return am.to_world(_ref_by_role(b, ref, role), (b.R, b.t))
        return am.to_world(am.local_entity(ref, b.solid), (b.R, b.t))
    except FenceError:
        raise
    except Exception as ex:                                                  # noqa: BLE001 - MateError and the kernel's own
        raise FenceError(str(ex))


def ref_plane(scene, spec, roles=None):
    """The plane (a refgeo entity) a "ref" pick makes.  roles: the role of each of its references (pick_roles), or None."""
    import refgeo
    ents = [ref_entity(scene, r, roles[i] if roles else None) for i, r in enumerate(spec["refs"])]
    try:
        return refgeo.compute_plane(spec.get("t") or None, ents, num(spec.get("d", "10")), num(spec.get("ang", "45")), bool(spec.get("flip")))
    except refgeo.RefError as ex:
        raise FenceError(str(ex))


def ref_type(scene, spec):
    """The type a "ref" pick has: the one chosen, else the one its references call for (as the assembly's tool does)."""
    import refgeo
    if spec.get("t"):
        return spec["t"]
    ents = []
    for r in spec["refs"]:
        try:
            ents.append(ref_entity(scene, r))
        except FenceError:
            ents.append({"t": "point"})
    return refgeo.infer_plane_type(ents)


def as_ref_plane(spec):
    """A plane pick in the form of the tool, without changing it: a base plane, a reference plane or a flat face (with its own offset) is the plane the tool makes from that one item - "Offset
    distance" by the offset (none: 0).  A "ref" pick is itself."""
    if spec["k"] == "ref":
        return spec
    if spec["k"] == "base":
        ref = {"c": "@", "k": "plane", "r": {"n": spec["n"]}}
    elif spec["k"] == "aref":
        ref = {"c": "@", "k": "plane", "r": {"id": spec["id"]}}
    else:
        ref = {"c": spec["c"], "k": "face", "r": spec["r"]}
    o = own_offset(spec)
    return {"k": "ref", "refs": [ref], "t": None, "d": str(o) if o is not None else "0", "ang": "45", "flip": False}


CRIMP_REACH = 4.0                       # a crimped end reaches at most this many tube widths past the round part
CRIMP_ROUND = ("PLANE", "CYLINDER")


def _tube_reach(body, face, p, d, r, lo, hi):
    """(lo, hi): where the middle line of a tube runs from and to along its axis (p, d), in the world.  A round face ends where the crimp begins (the Truss
    Generator's "Crimped ends" loft the pipe to an oval), so the line made from it alone stops a hand short of the tube it joins and the middle lines never
    meet.  The faces that join the round face (curved, not flat and not round) belong to the crimped end: the line runs to the far end of them.  It only
    ever grows, and a face that is not close to the tube (a blend, a fillet far off) is left out."""
    cap = CRIMP_REACH * 2.0 * r
    a, b = lo, hi
    for nf in body.neighbours(face):
        if nf.geom_type.name in CRIMP_ROUND:
            continue
        vs, _t = nf.tessellate(0.5, 0.5)
        q = body.to_world([[v.X, v.Y, v.Z] for v in vs])
        s = (q - p) @ d
        off = np.linalg.norm((q - p) - np.outer(s, d), axis=1)
        if not len(s) or float(off.max()) > 3.0 * r:
            continue
        if float(s.max()) > hi and float(s.max()) - hi <= cap:
            b = max(b, float(s.max()))
        if float(s.min()) < lo and lo - float(s.min()) <= cap:
            a = min(a, float(s.min()))
    return a, b


def _centre_of_face(body, face, fr):
    """([(a, b, width)], [closed middle line]) in uv for a picked tube face (see the Part Generator's old wire mesh: a flat face lying along the plane, a round face, or a ring)."""
    g = face.geom_type.name
    if g == "PLANE":
        n = body.R @ _v(face.normal_at())
        if abs(float(n @ fr.n)) < 0.5:
            raise FenceError("a tube is picked by its flat face that lies along the plane (or by its round face): this face stands across the plane")
        holes = list(face.inner_wires())

        def uv(poly):
            return fr.uv(body.to_world(poly))
        if holes:
            outer = W.region_from_polylines([uv(p) for p in _wire_polylines(face.outer_wire())])[0][0]
            return [], [W.ring_midline(outer, W.region_from_polylines([uv(p) for p in _wire_polylines(h)])[0][0]) for h in holes]
        pts = np.concatenate([uv(p) for p in _wire_polylines(face.outer_wire())])
        return [W.face_centreline(pts)], []
    if g == "CYLINDER":
        import asm_model as am
        ent = am.face_entity(face)
        p, d = body.R @ np.asarray(ent["p"], float) + body.t, body.R @ np.asarray(ent["d"], float)
        if abs(float(d @ fr.n)) > 0.9:
            raise FenceError("a tube that points straight at the plane has no middle line on it")
        r = float(ent["r"])
        pts = body.to_world(np.concatenate(_face_polylines(face, True)))
        s = (pts - p) @ d
        lo, hi = _tube_reach(body, face, p, d, r, float(s.min()), float(s.max()))
        return [(fr.uv(p + d * lo)[0], fr.uv(p + d * hi)[0], 2.0 * r)], []
    raise FenceError("a tube is picked by a flat face or a round (cylindrical) face")


def boundary_region(scene, panel, fr, detail=False, roles=None):
    """The area the picks of a panel enclose (before the offset): a region in the uv of the plane.  detail: (region, owners) where owners says, for every edge of
    every ring of the region, which pick it lies on (W.segment_owners; None when the boundary is made of tubes).  roles: for a scene that is another size than the one the picks
    were made in, what each pick is in its member (pick_roles), so that it is found again there."""
    src = (panel.get("params") or {}).get("src", "outline")
    polys, owner, lines, loops = [], [], [], []
    try:
        for i, spec in enumerate(panel["pick"]["bnd"]):
            k = spec["k"]
            b = scene.body(spec["c"])
            role = roles[i] if roles else None
            if src == "outline":
                if k == "edge":
                    polys.append(fr.uv(b.to_world(_edge_pts(pick_edge(b, spec, role)))))
                    owner.append(i)
                elif k == "face":
                    face = pick_face(b, spec, role)
                    if face.geom_type.name != "PLANE":
                        raise FenceError("an outline is taken from a flat face")
                    ps = [fr.uv(b.to_world(p)) for p in _face_polylines(face)]
                    polys += ps
                    owner += [i] * len(ps)
                else:
                    raise FenceError("the boundary is made of edges and flat faces")
            else:
                if k != "face":
                    raise FenceError("tubes are picked by a face of each")
                ln, lp = _centre_of_face(b, pick_face(b, spec, role), fr)
                lines += ln
                loops += lp
        region = W.region_from_polylines(polys) if src == "outline" else W.region_from_centrelines(lines, loops=loops)
        if not detail:
            return region
        return region, (W.segment_owners(region, polys, owner) if src == "outline" else None)
    except W.MeshError as ex:
        raise FenceError(str(ex))


def global_inset(v):
    """How far the panel's own offset moves every edge into the area (negative: out of it) - the offset, turned by "Offset goes"."""
    return float(v["offset"]) if v["side"] == "in" else -float(v["offset"])


def own_offset(spec):
    """The offset a boundary pick carries as its own, as typed (None when it has none)."""
    o = spec.get("off")
    return None if o is None or str(o).strip() == "" else o


def edge_insets(panel, v, owners):
    """The distance every edge of the boundary moves in (negative: out), as W.offset_region_each takes it - or None when no pick has an offset of its own
    (then the panel's one offset is applied the usual way).  An own offset counts the same way as the panel's: positive goes the way "Offset goes" says."""
    if not owners:
        return None
    g = global_inset(v)
    mine = {}
    for i, spec in enumerate(panel["pick"]["bnd"]):
        o = own_offset(spec)
        if o is not None:
            d = num(o)
            mine[i] = d if v["side"] == "in" else -d
    if not any(abs(d - g) > 1e-9 for d in mine.values()):
        return None
    pick = lambda arr: np.array([mine.get(int(o), g) for o in arr], float)
    return [(pick(oo), [pick(h) for h in hh]) for oo, hh in owners]


def edge_note(scene, fr, spec):
    """In words, how a picked edge lies in the plane and which way its own offset runs: ("vertical", "sideways") ... for the list in the window."""
    try:
        b = scene.body(spec["c"])
        if spec["k"] == "edge":
            pts = fr.uv(b.to_world(_edge_pts(find_edge(b.solid, spec["r"]))))
        else:
            return "a face: its whole outline moves by the same offset", ""
    except Exception:                                                          # noqa: BLE001
        return "", ""
    chord = pts[-1] - pts[0]
    ln = float(np.linalg.norm(chord))
    if ln < 1e-9:
        return "closed outline", "all round"
    dev = float(np.abs((pts - pts[0]) @ np.array([-chord[1], chord[0]]) / ln).max())
    if dev > 1e-3 * ln + 1e-6:
        return "curved edge", "across it, all along"
    ang = math.degrees(math.atan2(chord[1], chord[0])) % 180.0
    up = abs(float(fr.ey[2])) > 0.9                                              # the plane stands up: its v direction is up
    if min(ang, 180.0 - ang) < 3.0:
        return ("horizontal edge" if up else "edge along the plane's X"), ("up and down" if up else "along the plane's Y")
    if abs(ang - 90.0) < 3.0:
        return ("vertical edge" if up else "edge along the plane's Y"), ("sideways" if up else "along the plane's X")
    return f"slanted edge ({ang:.0f} deg)", "square to the edge"


# ------------------------------------------------------------------------------------------------------- a panel
CACHE = {}                                   # inputs -> the finished mesh (the same numbers are not made twice)


def _key(fr, bnd, v, density):
    h = hashlib.md5()
    h.update(repr(fr.key()).encode())
    for o, hs in bnd:
        for r in [o] + list(hs):
            h.update(np.round(np.ascontiguousarray(r), 5).tobytes())
        h.update(b"|")
    h.update(repr(sorted((k, v[k]) for k in v if k != "detail") + [density]).encode())
    return h.hexdigest()


def make_mesh(fr, bnd, v, density=7850.0, per=None):
    """The offset boundary and the wires: (region, mesh dict) for a frame, a boundary region and the numbers of a panel.  per: a distance for every edge of the
    boundary (edge_insets), in place of the panel's one offset."""
    dist = abs(v["offset"])
    try:
        if per is not None:
            region = W.offset_region_each(bnd, per)
        else:
            region = W.offset_region(bnd, dist, (v["side"] == "out") != (v["offset"] < 0)) if dist > 0 else bnd
        key = _key(fr, region, v, density)
        res = CACHE.get(key)
        if res is None:
            res = W.make(fr, region, v["pattern"], v["mesh"], v["wire"], v["angle"], v["twists"], density, opening(v))
            CACHE[key] = res
            while len(CACHE) > 8:
                CACHE.pop(next(iter(CACHE)))
    except W.MeshError as ex:
        raise FenceError(str(ex))
    return region, res


def waiting(panel):
    pk = panel["pick"]
    return not plane_picked(pk["plane"]) or not pk["bnd"]


def build_panel(scene, panel, density=7850.0, roles=None):
    """A panel's plane, boundary, area and wires: {"frame", "bnd", "region", "mesh"}; None while a pick is still missing.  Raises FenceError.  roles: what the picks are in their
    members (pick_roles), for a scene of another size than the one the picks were made in."""
    if waiting(panel):
        return None
    v = numbers(panel["params"])
    fr = plane_of(scene, panel["pick"]["plane"], roles["plane"] if roles else None)
    bnd, owners = boundary_region(scene, panel, fr, detail=True, roles=roles["bnd"] if roles else None)
    region, res = make_mesh(fr, bnd, v, density, edge_insets(panel, v, owners))
    return {"frame": fr, "bnd": bnd, "region": region, "mesh": res}


def picture(res, fr, full):
    """The wires as triangles for the view (cached with the mesh)."""
    key = (bool(full), fr.key())
    pics = res.setdefault("_pic", {})
    if key not in pics:
        pics[key] = W.picture(res, fr, full)
    return pics[key]


# ------------------------------------------------------------------------------------------------------- wires as solids
def _hex(R):
    return [(R * math.cos(math.radians(30 + 60 * k)), R * math.sin(math.radians(30 + 60 * k))) for k in range(6)]


def _prism(R, L):
    from build123d import Face, Vector, Wire, extrude
    return extrude(Face(Wire.make_polygon([Vector(x, y, 0.0) for x, y in _hex(R)], close=True)), amount=L)


def wire_solids(res, fr):
    """Every wire of a mesh as a six-sided prism with the same cross-section AREA as the round wire, so the mass is the mesh's mass (a round wire would be a hundred triangles each,
    a prism twenty).  A twisted side of chicken wire is one prism with the area of both strands and of their turns.  The flat faces of a prism face the plane's normal, so the two
    families of a welded mesh lie one on the other.  Prisms of the same length and size are one shape placed many times."""
    from build123d import Location, Plane
    pc, tw, fam = res["pieces"], res["tw"], res["fam"]
    if len(pc) > MAX_SOLIDS:
        raise FenceError(f"this panel has {len(pc):,} wires: as solids the most is {MAX_SOLIDS:,} - use a larger mesh size or make the panel in parts")
    r = res["wire"] / 2.0
    pat = res["pattern"]
    z = np.where(fam == 0, r, -r) if pat != "chicken" else np.zeros(len(pc))
    a, b = fr.xyz(pc[:, 0], z), fr.xyz(pc[:, 1], z)
    d = b - a
    L = np.linalg.norm(d, axis=1)
    d = d / np.maximum(L, 1e-12)[:, None]
    side = res["mesh"] / S3 if pat == "chicken" else 1.0
    helix = np.where(tw, np.sqrt(1.0 + (2 * math.pi * r * res["twists"] / side) ** 2), 1.0)
    R = np.where(tw, r * np.sqrt(4 * math.pi * helix / (3 * S3)), r * math.sqrt(2 * math.pi / (3 * S3)))
    cache, out = {}, []
    n = tuple(fr.n)
    for i in range(len(pc)):
        key = (round(float(L[i]), 2), round(float(R[i]), 3))
        t = cache.get(key)
        if t is None:
            t = cache[key] = _prism(key[1], max(key[0], 1e-3))
        out.append(t.moved(Location(Plane(origin=tuple(a[i]), x_dir=n, z_dir=tuple(d[i])))))
    return out


def recipe_at(recipe, cfg=None):
    """The recipe of a panel's part in the configuration `cfg` of the part: a panel made for an input with several configurations keeps its own plane and area for each
    ("by_cfg": {configuration name: {"frame", "region"}}); one that could not be made in a configuration says why ("why").  A recipe without them is the same in every configuration."""
    by = recipe.get("by_cfg")
    if not by or cfg is None:
        return recipe
    r = by.get(cfg)
    if r is None:
        why = (recipe.get("why") or {}).get(cfg)
        raise FenceError(f"this panel could not be made in the configuration {cfg}" + (f": {why}" if why else ""))
    return {**recipe, "frame": r["frame"], "region": r["region"]}


def mesh_solid(recipe, cfg=None):
    """The solid of a panel's part, from the recipe kept in its fencemesh feature (in the configuration cfg of the part): (compound of the wires, the mesh dict, the frame)."""
    from build123d import Compound
    recipe = recipe_at(recipe, cfg)
    fr = W.Frame(recipe["frame"]["o"], recipe["frame"]["n"], recipe["frame"].get("x"))
    v = numbers(recipe["params"])
    region = [(np.array(o, float), [np.array(h, float) for h in hs]) for o, hs in recipe["region"]]
    key = _key(fr, region, v, float(recipe.get("density", 7850.0)))
    res = CACHE.get(key)
    if res is None:
        try:
            res = W.make(fr, region, v["pattern"], v["mesh"], v["wire"], v["angle"], v["twists"], float(recipe.get("density", 7850.0)), opening(v))
        except W.MeshError as ex:
            raise FenceError(str(ex))
        CACHE[key] = res
        while len(CACHE) > 8:
            CACHE.pop(next(iter(CACHE)))
    return Compound(wire_solids(res, fr)), res, fr


def recipe_of(built, panel, density=7850.0):
    """What a part keeps of a panel so that it can make the wires again: the plane, the area it covers (after the offset), the pattern and sizes."""
    fr = built["frame"]
    return {"frame": {"o": [round(float(x), 6) for x in fr.o], "n": [round(float(x), 9) for x in fr.n], "x": [round(float(x), 9) for x in fr.ex]},
            "region": [[np.round(o, 5).tolist(), [np.round(h, 5).tolist() for h in hs]] for o, hs in built["region"]],
            "params": {k: ("" if v is None else str(v)) for k, v in numbers(panel["params"]).items()}, "density": density}


def panel_part(built, panel, density=7850.0, configs=None, active=None):
    """The part file (JSON object) of a panel: one fencemesh feature.  configs: for an input with several configurations, {configuration name: the built panel (build_panel), or the
    reason (text) it could not be made there}, in the order of the input's table - the part then has a configuration of each name (the one called `active` is on), and its feature
    makes the panel of the configuration the part is in.  `built` is the one the recipe's own plane and area are of (the configuration the person worked in)."""
    import pm_model as pm
    doc = pm.Document()
    doc.material = {**doc.material, "density": density}
    recipe = recipe_of(built, panel, density)
    if configs and len(configs) > 1:
        by, why = {}, {}
        for name, b in configs.items():
            if isinstance(b, str):
                why[name] = b
            elif b is not None:
                r = recipe_of(b, panel, density)
                by[name] = {"frame": r["frame"], "region": r["region"]}
        recipe["by_cfg"], recipe["why"] = by, why
        names = list(configs)
        doc.cfg_rename(doc.cfg["active"], names[0])
        for n in names[1:]:
            doc.cfg_add(n, copy_of=names[0])
        doc.cfg_apply(active if active in names else names[0])
    f = pm.new_feature(KIND, recipe=recipe)
    f["name"], f["id"] = panel["name"].replace(" ", "-"), "F1"
    doc.features.append(f)
    doc.counter[KIND] = 1
    return json.loads(doc.to_json())


# ------------------------------------------------------------------------------------------------------- the output
def input_configs(project):
    """([configuration names of the input in the order of its table], the base assembly)."""
    import asm_model as am
    import cfg_model
    base = am.Assembly.from_json(project["source"]["asm"])
    return [n for _i, n in cfg_model.configs(base)[0]] or ["Default"], base


def build_each(project, scene=None):
    """Every panel of the project made in every configuration of the input (same picks: a face or an edge is found again by its names in each one):
    (the configuration names in the order of the input's table, the name of the one the project is on, {panel name: {configuration name: the built panel (build_panel),
    None while a pick is still missing, or the reason (text) it could not be made}}).  An input with one configuration is made once, as before."""
    import cfg_model
    src = project["source"]
    names, base = input_configs(project)
    scene = scene or Scene(src["asm"], src.get("config"))
    shown = scene.shown if scene.shown in names else names[0]
    res = {q["name"]: {} for q in project["panels"]}
    roles = {q["name"]: pick_roles(scene, q) for q in project["panels"]} if len(names) > 1 else {}        # what each pick is, read in the size the picks were made in
    for name in (names if len(names) > 1 else [shown]):
        try:
            sc = scene if name == shown else Scene(src["asm"], cfg_model.spec_of(base, name))
        except FenceError as ex:
            for q in project["panels"]:
                res[q["name"]][name] = str(ex)
            continue
        for q in project["panels"]:
            try:
                b = build_panel(sc, q, roles=None if sc is scene else roles.get(q["name"]))
                if b is not None and b["mesh"]["stats"]["pieces"] > MAX_SOLIDS:
                    raise FenceError(f"this panel has {b['mesh']['stats']['pieces']:,} wires: as solids the most is {MAX_SOLIDS:,} - use a larger mesh size or make the panel in parts")
                res[q["name"]][name] = b
            except FenceError as ex:
                res[q["name"]][name] = str(ex)
    return names, shown, res


def make_output(project, scene=None):
    """The output assembly (a JSON-able dict) and {panel name: why it is not in it} (a panel that could not be made in some configurations only is in it and, for each such
    configuration, "<panel> (<configuration>)": why).  The input as it is (unless the project asks for the fence only) plus one component for each panel that is ready.
    For an input with several configurations each panel is a part with a configuration of the same name for each, made on the input in that configuration, and the output's table
    picks it: choosing a configuration of the output puts the input and the panels in it.  Returns (None, errors) when there is nothing to give."""
    import asm_cfg_follow
    import asm_model as am
    src = project.get("source")
    if not src or not src.get("asm"):
        return None, {"input": "no input assembly yet"}
    names, shown, res = build_each(project, scene)
    several = len(names) > 1
    errors = {}
    fence_only = bool(project["output"].get("fence_only"))
    asm = am.Assembly() if fence_only else am.Assembly.from_json(src["asm"])
    if not fence_only:
        import cfg_model
        name = cfg_model.resolve(asm, src.get("config"))                     # the input in the configuration the panels were made on
        if name and name != asm.cfg["active"]:
            asm.cfg_apply(name)
    elif several:                                                            # the panels alone still have one row for each configuration of the input
        asm.cfg_rename(asm.cfg["active"], names[0])
        for n in names[1:]:
            asm.cfg_add(n)
        asm.cfg_apply(shown)
    n = 0
    for panel in project["panels"]:
        per = res[panel["name"]]
        built = [b for b in per.values() if isinstance(b, dict)]
        if not built:
            why = [b for b in per.values() if isinstance(b, str)]
            errors[panel["name"]] = (why[0] if why else None) or "its plane or its boundary has not been picked"
            continue
        main = per.get(shown) if isinstance(per.get(shown), dict) else built[0]
        try:
            part = panel_part(main, panel, configs=({k: v for k, v in per.items() if v is not None} if several else None), active=shown)
        except FenceError as ex:
            errors[panel["name"]] = str(ex)
            continue
        path = asm.embed_part(panel["name"], "part", part)
        comp = asm.add_component(path, panel["name"], fixed=True)
        n += 1
        if not several:
            continue
        asm_cfg_follow.follow(asm.cfg, [comp], lambda c, pc=part["cfg"]: pc, fresh=[comp["id"]])          # a column that picks the panel's configuration, the same name in each row
        missing = {k: v for k, v in per.items() if isinstance(v, str)}
        if missing:                                                          # not made in a configuration: it is suppressed there, and says why
            key = f"x:{comp['id']}"
            asm.cfg["cols"].append(key)
            for row in asm.cfg["names"]:
                asm.cfg["cells"].setdefault(row, {})[key] = row in missing
            for k, why in missing.items():
                errors[f"{panel['name']} ({k})"] = why
            if shown in missing:
                comp["suppressed"] = True
    if not n and fence_only:
        return None, errors
    return json.loads(asm.to_json()), errors


def output_name(project):
    return (project.get("name") or "Fence").strip() or "Fence"
