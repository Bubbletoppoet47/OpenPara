"""truss_core.py - the Truss Generator's engine (no Qt): the members of a truss from the lines of a sketch, with the cuts worked out from how
the members meet.

A project is one JSON-able dict (the folder `<name>.truss/` holds it as project.json next to the sketch part it was made from):

    {"format": "openpara-truss", "version": 4, "name": "Roof truss",
     "sketch": {"doc": <the part document as JSON text>, "sid": <sketch feature id>, "name": "Sketch1"},
     "profiles": [{"id": "p1", "name": "Profile 1", "kind": "rect_tube", "params": {"w": 50.8, "h": 50.8, "t": 3.0}, "color": 0}, ...],
     "members": [member, ...],  "names": {config: {member id: part name}},  "place": {config: {member id: {"dx","dy","dz","rot"}}}, "next": 1}
    member = {"id": "m1", "name": "Top chord", "line": <sketch line id>, "profile": None | a profile id,       # there is no default: a member with no profile is not built
              "ref": "center" | "left" | "right",     # what the sketch line is: the centreline, or the left / right face (looking start -> end)
              "offset": "0",                          # the line is this far from that reference, across the member (mm, + = to the left)
              "roll": 0.0, "ends": {"start": joint, "end": joint},
              "crimp": {"on": True, "len": "", "w": "", "h": ""}}    # optional, round tube / pipe only: both ends crimped flat (a loft from the round to an oval, Conform Connect);
                                                                       # an empty size is automatic (crimp_defaults); the oval's width lies in the plane of the sketch, "roll" turns it
    joint  = {"kind": "auto"}                                          # worked out from the sketch (see resolve_end)
           | {"kind": "free"}                                          # a square end at the joint point
           | {"kind": "butt" | "conform", "to": member id, "face": None | "left" | "right" | "start" | "end", "gap": "0",   # Butt Connect (flat) / Conform Connect (fits the curve)
              "also": {"to": member id, "face": ..., "gap": "0"}}      # the end sits on that face of the other member (None: the long side nearest); "also" (Add member, optional):
                                                                       # a second member the same end sits on too, a vertical under the peak of two chords: the end is cut by both
           | {"kind": "miter", "with": member id}                      # a clean corner: both members cut on the bisector

Nothing is cut by hand.  A member is its profile extruded along its line; each end that meets another member is extended and trimmed:
butt = extended to the chosen face of the other member and cut flat on that face's plane (on round pipe: minus the pipe, the curved saddle, and
everything beyond its axis);  miter = minus the far side of the bisecting plane.  The stock length (the longest extrusion) is read from the finished shape.
Every sketch configuration builds its own set of members.  A formula in a field can use the sketch's variables and dimensions, `len_<line id>`,
`angle_<line id>` and `joint_<id>_<id>` (the angle between two lines that meet).
"""
import json
import math
import re

import cfg_ids
import profile_lib as pl

SKETCH_FILE = "sketch.gpd"
FORMAT = "openpara-truss"
SEP = "_"

# ---------------------------------------------------------------------------------------------------- expressions
_FUNCS = {"sin": lambda a: math.sin(math.radians(a)), "cos": lambda a: math.cos(math.radians(a)), "tan": lambda a: math.tan(math.radians(a)),
          "asin": lambda a: math.degrees(math.asin(a)), "acos": lambda a: math.degrees(math.acos(a)), "atan": lambda a: math.degrees(math.atan(a)),
          "atan2": lambda a, b: math.degrees(math.atan2(a, b)), "sqrt": math.sqrt, "abs": abs, "min": min, "max": max, "pi": math.pi,
          "radians": math.radians, "degrees": math.degrees, "round": round}


class TrussError(Exception):
    pass


def num(text, names=None):
    """A number or a formula (variables from `names`) -> float."""
    if isinstance(text, (int, float)):
        return float(text)
    t = str(text).strip().replace("^", "**")
    if not t:
        raise TrussError("an empty field")
    try:
        return float(eval(t, {"__builtins__": {}}, {**_FUNCS, **(names or {})}))
    except NameError as ex:
        raise TrussError(f"'{text}': unknown name ({ex})")
    except Exception as ex:
        raise TrussError(f"'{text}': {ex}")


# ---------------------------------------------------------------------------------------------------- profiles
PROFILES = {
    "rect_tube": ("Rectangular / square tube", {"w": 50.8, "h": 50.8, "t": 3.0}, lambda p: (p["w"], p["h"])),
    "rounded_tube": ("Rounded square / rectangular tube", {"w": 50.8, "h": 50.8, "t": 3.0, "r": 6.0}, lambda p: (p["w"], p["h"])),
    "round_tube": ("Round tube", {"d": 48.3, "t": 3.0}, lambda p: (p["d"], p["d"])),
    "rect_bar": ("Solid rectangle", {"w": 50.8, "h": 12.7}, lambda p: (p["w"], p["h"])),
    "round_bar": ("Solid round", {"d": 25.4}, lambda p: (p["d"], p["d"])),
    "angle": ("Angle (L)", {"a": 50.8, "b": 50.8, "t": 4.8}, lambda p: (p["a"], p["b"])),
    "flat_bar": ("Flat bar", {"w": 50.8, "t": 6.35}, lambda p: (p["w"], p["t"])),
    # the shapes of the profile library (profile_lib.py): drawn from its section drawing, in the same plane as the others
    "channel": ("Channel (C)", {"h": 152.4, "b": 48.768, "tw": 5.08, "tf": 8.712}, lambda p: (p["h"], p["b"])),
    "ibeam": ("I-beam / wide flange", {"h": 203.2, "b": 203.073, "tw": 7.239, "tf": 11.049}, lambda p: (p["h"], p["b"])),
    "tee": ("Tee", {"h": 101.6, "b": 203.073, "tw": 7.239, "tf": 11.049}, lambda p: (p["h"], p["b"])),
    "tslot": ("T-slot extrusion", pl.tslot_params("20", 1, 1), lambda p: (p["w"], p["h"])),
}
_LIB_KINDS = ("channel", "ibeam", "tee", "tslot")                # built from profile_lib.ops / outline


def default_profile():
    return {"kind": "rect_tube", "params": dict(PROFILES["rect_tube"][1])}


def add_profile(p, kind="rect_tube", params=None, name=None):
    """A new named profile in the project (a copy of the kind's usual sizes unless params are given)."""
    if kind not in PROFILES:
        raise TrussError(f"unknown profile {kind}")
    used = {x["name"] for x in p["profiles"]}
    n = 1
    while f"Profile {n}" in used:
        n += 1
    num_id = int(p.get("next_profile") or 1)
    while any(x["id"] == f"p{num_id}" for x in p["profiles"]):
        num_id += 1
    p["next_profile"] = num_id + 1
    pr = {"id": f"p{num_id}", "name": name or f"Profile {n}", "kind": kind, "params": dict(params if params is not None else PROFILES[kind][1]), "color": num_id - 1}
    p["profiles"].append(pr)
    return pr


def profile_by_id(p, pid):
    return next((x for x in p.get("profiles", []) if x["id"] == pid), None) if isinstance(pid, str) else None


def remove_profile(p, pid):
    """Delete a profile: the members that had it have none."""
    p["profiles"] = [x for x in p["profiles"] if x["id"] != pid]
    for m in p["members"]:
        if m.get("profile") == pid:
            m["profile"] = None


def member_profile(project, m):
    """The member's profile as {"kind", "params"}, or None when it has none (a member with no profile is not built)."""
    pr = profile_by_id(project, m.get("profile"))
    return None if pr is None else {"kind": pr["kind"], "params": pr["params"]}


def _profile_of(project, m):
    prof = member_profile(project, m)
    if prof is None:
        raise TrussError(f"{m['name']} has no profile yet")
    return prof


def profile_extent(prof, names=None):
    """(size across y, size across z) of a profile dict, in mm.  y lies in the plane of the truss."""
    kind = prof["kind"]
    if kind not in PROFILES:
        raise TrussError(f"unknown profile {kind}")
    p = {k: num(v, names) for k, v in {**PROFILES[kind][1], **prof.get("params", {})}.items()}
    return PROFILES[kind][2](p)


def _face(prof, names, filled=False):
    """The profile as a build123d face in the YZ plane (centred), normal along +X.  filled: a tube without its hollow (what another member butts against)."""
    from build123d import BuildSketch, Circle, Mode, Plane, Polygon, Rectangle, fillet
    kind = prof["kind"]
    p = {k: num(v, names) for k, v in {**PROFILES[kind][1], **prof.get("params", {})}.items()}
    if kind in _LIB_KINDS:
        return _face_from_ops(pl.outline(kind, p) if filled else pl.ops(kind, p))
    if kind == "rounded_tube":
        r = min(max(p["r"], 0.0), min(p["w"], p["h"]) / 2 - 0.05)
        with BuildSketch(Plane.YZ) as so:
            Rectangle(p["w"], p["h"])
            if r > 0.01:
                fillet(so.vertices(), radius=r)
        face = so.sketch
        if not filled and p["t"] > 0 and p["w"] - 2 * p["t"] > 0 and p["h"] - 2 * p["t"] > 0:
            with BuildSketch(Plane.YZ) as si:
                Rectangle(p["w"] - 2 * p["t"], p["h"] - 2 * p["t"])
                if r - p["t"] > 0.01:
                    fillet(si.vertices(), radius=r - p["t"])
            face = face - si.sketch
        return face
    with BuildSketch(Plane.YZ) as s:
        if kind == "rect_tube":
            Rectangle(p["w"], p["h"])
            if not filled and p["t"] > 0 and p["w"] - 2 * p["t"] > 0 and p["h"] - 2 * p["t"] > 0:
                Rectangle(p["w"] - 2 * p["t"], p["h"] - 2 * p["t"], mode=Mode.SUBTRACT)
        elif kind == "round_tube":
            Circle(p["d"] / 2)
            if not filled and p["t"] > 0 and p["d"] - 2 * p["t"] > 0:
                Circle(p["d"] / 2 - p["t"], mode=Mode.SUBTRACT)
        elif kind == "rect_bar":
            Rectangle(p["w"], p["h"])
        elif kind == "round_bar":
            Circle(p["d"] / 2)
        elif kind == "flat_bar":
            Rectangle(p["w"], p["t"])
        elif kind == "angle":
            a, b, t = p["a"], p["b"], p["t"]
            x0, z0 = -a / 2, -b / 2
            Polygon([(x0, z0), (x0 + a, z0), (x0 + a, z0 + t), (x0 + t, z0 + t), (x0 + t, z0 + b), (x0, z0 + b)], align=None)
        else:
            raise TrussError(f"unknown profile {kind}")
    return s.sketch


def _face_from_ops(ops):
    """A face in the YZ plane from a drawing of profile_lib (adds first, then the subtractions)."""
    from build123d import BuildSketch, Circle, Locations, Mode, Plane, Polygon, Rectangle, RectangleRounded
    with BuildSketch(Plane.YZ) as s:
        for mode in ("add", "sub"):
            m = Mode.ADD if mode == "add" else Mode.SUBTRACT
            for o in ops:
                if o[0] != mode:
                    continue
                if o[1] == "rect":
                    with Locations((o[2], o[3])):
                        Rectangle(o[4], o[5], mode=m)
                elif o[1] == "rrect":
                    with Locations((o[2], o[3])):
                        RectangleRounded(o[4], o[5], o[6], mode=m)
                elif o[1] == "circle":
                    with Locations((o[2], o[3])):
                        Circle(o[4] / 2, mode=m)
                elif o[1] == "poly":
                    Polygon(*o[2], align=None, mode=m)
    return s.sketch


# ---------------------------------------------------------------------------------------------------- the sketch
class SketchSource:
    """The sketches of a project: one part document (with the configurations) and, per configuration, the lines and the variables.
    The truss is made from one sketch (sid) or from several sketches of the same part (more): each sketch lies on its own plane, and its lines are lifted into 3D with that plane,
    so sketches on the Front, Top and Right planes (or on reference planes) make one 3D truss.  frame "flat" (a truss made before 3D, and the default for a project that has
    none) puts every line in the XY plane whatever plane its sketch is on; frame "sketch" uses the plane of each sketch."""

    def __init__(self, doc_json, sid, more=(), frame="sketch"):
        import pm_model as pm
        self.pm = pm
        self.text = doc_json
        self.sid = sid
        self.more = [x for x in dict.fromkeys(more or ()) if x != sid]
        self.frame = frame
        self.doc = pm.Document.from_json(doc_json)
        if self.doc.feature(sid) is None:
            raise TrussError("the sketch is not in the part any more")
        self._cache = {}

    def set_frame(self, frame):
        if frame != self.frame:
            self.frame = frame
            self._lines = {}

    def sids(self):
        return [self.sid] + self.more

    def key(self, sid, lid):
        """The id of a line in the truss: the plain line id for the first sketch (as it always was), s<sketch>_<line> for the others."""
        return lid if sid == self.sid else f"s{sid}_{lid}"

    def configs(self):
        return list(self.doc.cfg["names"])

    def active(self):
        return self.doc.cfg["active"]

    def _built(self, config):
        if config in self._cache:
            return self._cache[config]
        d = self.pm.Document.from_json(self.text)
        d.cfg_apply(config if config in d.cfg["names"] else d.cfg["active"])
        d.rebuild()
        m = d.models.get(self.sid)
        if m is None:
            raise TrussError("the sketch could not be built in configuration " + config)
        self._cache[config] = (d, m)
        return d, m

    def sketch_name(self, sid):
        f = self.doc.feature(sid)
        return f["name"] if f else str(sid)

    def lines(self, config):
        """{line key: {"p0", "p1": (x, y) in its own sketch, "P0", "P1": (x, y, z) in the truss's space, "length": mm, "angle": degrees in its sketch, "up": the normal of its sketch plane,
        "sid": its sketch, "lid": its id there}} - construction lines are left out."""
        cache = self.__dict__.setdefault("_lines", {})
        if config in cache:
            return cache[config]
        d, _m = self._built(config)
        out = {}
        for sid in self.sids():
            m = d.models.get(sid)
            if m is None:
                continue
            plane = d.planes.get(sid)
            if self.frame == "sketch" and plane is not None:
                o, xd, yd, zd = (tuple(float(v) for v in plane.origin), tuple(float(v) for v in plane.x_dir), tuple(float(v) for v in plane.y_dir),
                                 tuple(float(v) for v in plane.z_dir))
            else:
                o, xd, yd, zd = (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
            lift = lambda p: tuple(o[i] + p[0] * xd[i] + p[1] * yd[i] for i in range(3))
            for lid in m.lns:
                if ("ln", lid) in m.constr:
                    continue
                (x0, y0), (x1, y1) = m.line_pts(lid)
                out[self.key(sid, lid)] = {"p0": (x0, y0), "p1": (x1, y1), "P0": lift((x0, y0)), "P1": lift((x1, y1)), "length": math.hypot(x1 - x0, y1 - y0),
                                           "angle": math.degrees(math.atan2(y1 - y0, x1 - x0)), "up": zd, "sid": sid, "lid": lid}
        cache[config] = out
        return out

    def names(self, config):
        """The variables a formula can use: the globals, the named dimensions, and len_/angle_<line id> of every line, joint_<a>_<b> of lines that meet."""
        d, m = self._built(config)
        n = dict(d.values)
        n.update(d.dimvals)
        L = self.lines(config)
        for lid, ln in L.items():
            n[f"len_{lid}"] = ln["length"]
            n[f"angle_{lid}"] = ln["angle"]
        ids = sorted(L, key=lambda i: (str(type(i)), i))
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                try:
                    n[f"joint_{a}_{b}"] = self.joint_angle(config, a, b)
                except TrussError:
                    pass
        return n

    def joint_angle(self, config, l1, l2):
        """The angle in degrees between two lines that share an end point, measured between the two members (0..180)."""
        L = self.lines(config)
        a0, a1 = _ends(L[l1])
        b0, b1 = _ends(L[l2])
        for pa, qa in ((a0, a1), (a1, a0)):
            for pb, qb in ((b0, b1), (b1, b0)):
                if _norm(_sub(pa, pb)) < 1e-6:
                    u, v = _sub(qa, pa), _sub(qb, pb)
                    c = _dot(u, v) / (_norm(u) * _norm(v))
                    return math.degrees(math.acos(max(-1.0, min(1.0, c))))
        raise TrussError("those two lines do not meet")


# ---------------------------------------------------------------------------------------------------- the project
def new_project(name="Truss"):
    return {"format": FORMAT, "version": 5, "name": name, "sketch": None, "frame": "sketch", "profiles": [], "members": [], "names": {}, "place": {},
            "next": 1, "next_profile": 1}


def project_more(p):
    """The ids of the sketches of the truss besides the first one (sketch.sid), which lie on planes of their own."""
    return list((p.get("sketch") or {}).get("more") or [])


def source_of(p):
    """The SketchSource of a project: its part, the sketches in use and how they are placed (None when it has no sketch yet)."""
    sk = p.get("sketch")
    if not sk or not sk.get("doc"):
        return None
    return SketchSource(sk["doc"], sk["sid"], project_more(p), project_frame(p))


def project_frame(p):
    """How the sketches are placed in space: "sketch" = each on its own plane (a 3D truss), "flat" = every line in the XY plane (a truss made before 3D)."""
    return p.get("frame") or "flat"


def to_json(p):
    return json.dumps(p, indent=1)


def from_json(text):
    p = json.loads(text)
    if p.get("format") != FORMAT:
        raise TrussError("not a truss project")
    for m in p.get("members", []):                         # a project from before the joints: the hand cuts are gone, the joints are automatic
        m.pop("cuts", None)
        m.pop("len", None)
        m.setdefault("ref", "center")
        m.setdefault("offset", "0")
        m.setdefault("ends", {})
    _migrate_profiles(p)
    for m in p.get("members", []):                         # before Conform Connect existed a butt on a round tube was cut to its curve: it is a conform now
        for e, j in m["ends"].items():
            if j.get("kind") == "butt":
                o = next((x for x in p["members"] if x["id"] == j.get("to")), None)
                if o is not None and member_profile(p, o) is not None and member_curved(o, p):
                    j["kind"] = "conform"
    _mend_also(p)
    _mend_miters(p)
    if p.get("frame") not in ("flat", "sketch"):
        p["frame"] = "flat"                                # a truss made before 3D lies flat in the XY plane, whatever plane its sketch was on; it stays that way
    for m in p.get("members", []):                         # a crimped end (an option that was removed) is automatic again
        for e, j in list(m["ends"].items()):
            if j.get("kind") == "crimp":
                m["ends"][e] = {"kind": "auto"}
    p["version"] = 5
    return p


def _mend_miters(p):
    """The other members of a miter (a miter of three or more) are kept only where they make sense: they are in the truss and are not the member itself or the first one."""
    ids = {m["id"] for m in p.get("members", [])}
    for m in p.get("members", []):
        for j in m["ends"].values():
            if j.get("kind") != "miter":
                j.pop("others", None)
                continue
            keep = [x for x in dict.fromkeys(j.get("others") or []) if x in ids and x not in (m["id"], j.get("with"))]
            if keep:
                j["others"] = keep
            else:
                j.pop("others", None)


def _mend_also(p):
    """The second member of a butt or conform ("Add member") is kept only where it makes sense: the joint is a butt or a conform, and the member is in the truss, is not the member
    itself and is not the first one either."""
    ids = {m["id"] for m in p.get("members", [])}
    for m in p.get("members", []):
        for j in m["ends"].values():
            a = j.get("also")
            if a is None:
                continue
            if j.get("kind") in ("butt", "conform") and isinstance(a, dict) and a.get("to") in ids and a["to"] not in (m["id"], j.get("to")):
                a.setdefault("face", None)
                a.setdefault("gap", "0")
            else:
                j.pop("also")


def _migrate_profiles(p):
    """Before version 4 a truss had one default profile and a member could have a profile of its own.  Now the profiles are named, the project holds them, and every member points at
    one (or at none).  The old default becomes Profile 1 when a member used it; members with the same own profile share one."""
    if "profiles" in p:
        p.pop("profile", None)
        return
    p["profiles"] = []
    p["next_profile"] = 1
    members = p.get("members", [])
    default = p.pop("profile", None) or default_profile()
    found = {}

    def find(prof):
        full = {"kind": prof["kind"], "params": {**PROFILES.get(prof["kind"], ("", {}, None))[1], **prof.get("params", {})}}
        key = json.dumps(full, sort_keys=True, default=str)
        if key not in found:
            found[key] = add_profile(p, full["kind"], full["params"])["id"]
        return found[key]
    if any(not isinstance(m.get("profile"), dict) for m in members):                  # the default is used: it is Profile 1
        find(default)
    for m in members:
        m["profile"] = find(m["profile"] if isinstance(m.get("profile"), dict) else default)


def _nid(p, prefix):
    n = p["next"]
    p["next"] = n + 1
    return f"{prefix}{n}"


def add_member(p, line, name=None):
    for m in p["members"]:
        if m["line"] == line:
            return m
    m = {"id": _nid(p, "m"), "name": name or f"Member {len(p['members']) + 1}", "line": line, "profile": None, "ref": "center", "offset": "0",
         "roll": 0.0, "ends": {"start": {"kind": "auto"}, "end": {"kind": "auto"}}}
    p["members"].append(m)
    return m


def sketch_line_ids(source):
    """The ids of the lines of a sketch in any of its configurations (construction lines left out), in a steady order."""
    ids = set()
    for c in source.configs():
        ids |= set(source.lines(c))
    return sorted(ids, key=lambda i: (str(type(i)), i))


def sync_members(p, source, only=None):
    """Every line of the sketch is a member: add one for each line that has none (only: just those line ids).  A new member has no profile, so it is not built until it gets one.
    -> the ids of the members made."""
    made = []
    for lid in sketch_line_ids(source):
        if only is not None and lid not in only:
            continue
        if not any(m["line"] == lid for m in p["members"]):
            made.append(add_member(p, lid)["id"])
    return made


def remove_member(p, mid):
    p["members"] = [m for m in p["members"] if m["id"] != mid]
    for m in p["members"]:                                  # a joint that pointed at it goes back to automatic
        for e, j in m["ends"].items():
            if j.get("kind") == "miter" and mid in (j.get("others") or []):      # a member of a miter of three or more goes: the miter keeps the rest
                j["others"] = [x for x in j["others"] if x != mid]
                if not j["others"]:
                    j.pop("others")
            if j.get("kind") == "miter" and j.get("with") == mid and j.get("others"):
                j["with"] = j["others"][0]                                        # the next member of the miter takes its place
                j["others"] = j["others"][1:]
                if not j["others"]:
                    j.pop("others")
            elif j.get("to") == mid or j.get("with") == mid:
                m["ends"][e] = {"kind": "auto"}
            elif (j.get("also") or {}).get("to") == mid:        # the second member of a joint goes: the joint keeps its first one
                j.pop("also")
    for d in (p["names"], p["place"]):
        for c in d.values():
            c.pop(mid, None)


def member(p, mid):
    return next((m for m in p["members"] if m["id"] == mid), None)


def set_end(p, mid, end, kind, other=None, gap="0", face=None, also=None, others=None):
    """Set the joint at one end.  A miter is with the member(s) it meets: they are mitred together (one group, each cut by the bisecting plane with every other).
    also: for a butt or a conform, the second member the end sits on too: {"to": member id, "face": None | ..., "gap": "0"} (Add member).
    others: for a miter, the other members of the miter besides `other` (Add member, as many as needed)."""
    m = member(p, mid)
    if kind == "auto" or kind == "free":
        m["ends"][end] = {"kind": kind}
    elif kind in ("butt", "conform"):
        j = {"kind": kind, "to": other, "face": face, "gap": str(gap)}
        if also and also.get("to") not in (None, other, mid):
            j["also"] = {"to": also["to"], "face": also.get("face"), "gap": str(also.get("gap", "0") or "0")}
        m["ends"][end] = j
    elif kind == "miter":
        j = {"kind": "miter", "with": other}
        extra = [x for x in dict.fromkeys(others or []) if x not in (None, other, mid)]
        if extra:
            j["others"] = extra
        m["ends"][end] = j
    else:
        raise TrussError(f"unknown joint {kind}")


def set_config_names(p, config, prefix=None):
    """Give every member a part name for this configuration (kept when it has one): <project>_<configuration>_<member>."""
    d = p["names"].setdefault(config, {})
    for m in p["members"]:
        if m["id"] not in d:
            d[m["id"]] = SEP.join(_clean(x) for x in (prefix or p["name"], config, m["name"]))
    return d


def _clean(s):
    return re.sub(r"[^\w\-.]+", "_", str(s)).strip("_") or "x"


# ---------------------------------------------------------------------------------------------------- geometry helpers (3D; a flat truss is the same with z = 0)
def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def _mul(a, k):
    return tuple(x * k for x in a)


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    """Two numbers: the z of their cross product.  Three: the cross product."""
    if len(a) == 2:
        return a[0] * b[1] - a[1] * b[0]
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(a):
    return math.sqrt(sum(x * x for x in a))


def _unit(a):
    n = _norm(a)
    if n < 1e-12:
        raise TrussError("a line has no length")
    return tuple(x / n for x in a)


def _ends(ln):
    """The two end points of a sketch line in the truss's 3D space: P0, P1 (a line made by hand with only p0 / p1 is flat, z = 0)."""
    if "P0" in ln:
        return ln["P0"], ln["P1"]
    return (ln["p0"][0], ln["p0"][1], 0.0), (ln["p1"][0], ln["p1"][1], 0.0)


def _on_segment(pt, p0, p1, tol):
    """(is the point on the segment, is it at one of its ends)"""
    d = _sub(p1, p0)
    L2 = _dot(d, d)
    if L2 < 1e-18:
        return False, False
    t = _dot(_sub(pt, p0), d) / L2
    if t < -tol / math.sqrt(L2) or t > 1 + tol / math.sqrt(L2):
        return False, False
    q = _add(p0, _mul(d, t))
    if _norm(_sub(pt, q)) > tol:
        return False, False
    at_end = _norm(_sub(pt, p0)) <= tol or _norm(_sub(pt, p1)) <= tol
    return True, at_end


def _resolve_end(project, lines, m, end, names=None):
    """What an 'auto' joint means at this end of member m: {"kind": free | butt | miter, "to"/"with": member id}.
    Another member's end at the same point, or its line passing through that point, makes a joint.  One member through: this end butts against it.
    Two members ending at the point: a miter (a collinear pair: a square end) when they are the same section in the same plane; else the larger runs through and the other butts on it.
    Three or more: the longest stays whole, the rest butt against it."""
    ln = lines.get(m["line"])
    if ln is None:
        return {"kind": "free"}
    P0, P1 = _ends(ln)
    node = P0 if end == "start" else P1
    span = max([v["length"] for v in lines.values()] + [1.0])
    tol = 1e-6 * span + 1e-4
    through, ending = [], []
    for o in project["members"]:
        if o["id"] == m["id"] or o["line"] not in lines or member_profile(project, o) is None:       # a member with no profile is not built, so nothing joins it yet
            continue
        q0, q1 = _ends(lines[o["line"]])
        hit, at_end = _on_segment(node, q0, q1, tol)
        if hit:
            (ending if at_end else through).append(o)
    if through:
        return {"kind": "butt", "to": through[0]["id"], "gap": "0"}
    if not ending:
        return {"kind": "free"}
    if len(ending) == 1:
        o = ending[0]
        lo = lines[o["line"]]
        q0, q1 = _ends(lo)
        a = _unit(_sub(P1, P0) if end == "start" else _sub(P0, P1))              # leaving the joint along m
        b = _unit(_sub(q1, q0) if _norm(_sub(node, q0)) <= tol else _sub(q0, q1))
        if _norm(_cross(a, b)) < 1e-9:                         # in line: nothing to cut
            return {"kind": "free"}
        try:
            same = section_key(m, project, names) == section_key(o, project, names)
        except TrussError:
            same = True
        if same and _norm(_sub(tuple(ln.get("up") or (0, 0, 1)), tuple(lo.get("up") or (0, 0, 1)))) > 1e-9:
            same = False                                     # in different planes the two sections do not sit square to each other: a miter would not fit, so one butts on the other
        if not same:                                         # a flat miter of two different sections leaves them not touching: the larger runs through, the other butts on it
            am, ao = section_area(m, project, names), section_area(o, project, names)
            order = {x["id"]: i for i, x in enumerate(project["members"])}
            if (am, -order[m["id"]]) > (ao, -order[o["id"]]):
                return {"kind": "free"}
            return {"kind": "butt", "to": o["id"], "gap": "0"}
        return {"kind": "miter", "with": o["id"]}
    group = ending + [m]
    order = {x["id"]: i for i, x in enumerate(project["members"])}
    longest = max(group, key=lambda x: (round(lines[x["line"]]["length"], 6), -order[x["id"]]))        # the longest; a tie goes to the earlier member
    if longest["id"] == m["id"]:
        return {"kind": "free"}
    return {"kind": "butt", "to": longest["id"], "gap": "0"}


def waiting_for(project, lines, m, end):
    """The id of a member with no profile whose line meets this end of member m (its joint waits for that profile), or None."""
    ln = lines.get(m["line"])
    if ln is None:
        return None
    P0, P1 = _ends(ln)
    node = P0 if end == "start" else P1
    span = max([v["length"] for v in lines.values()] + [1.0])
    tol = 1e-6 * span + 1e-4
    for o in project["members"]:
        if o["id"] == m["id"] or o["line"] not in lines or member_profile(project, o) is not None:
            continue
        q0, q1 = _ends(lines[o["line"]])
        if _on_segment(node, q0, q1, tol)[0]:
            return o["id"]
    return None


def resolve_end(project, lines, m, end, names=None):
    """What an 'auto' joint means at this end (see _resolve_end); a butt on a round or turned target is a conform, since a flat cut would only touch along a line."""
    r = _resolve_end(project, lines, m, end, names)
    if r["kind"] == "butt":
        o = member(project, r["to"])
        if o is not None and member_curved(o, project):
            r = dict(r, kind="conform")
    return r


# ---------------------------------------------------------------------------------------------------- one member
CRIMP_FIELDS = ("len", "w", "h")
CRIMP_SEAT = 0.02          # mm: how far past its oval an end on another member is built (and cut away again by that member).  The last edge of the oval touches the other member at one point and
#                            with the end built exactly there the cut is a boolean of two surfaces that only just touch: OpenCascade then, for some lengths and not for the next, returns a broken shape (a
#                            shell with no volume, saved and shown as loose faces).  A hair of overlap makes the two cross, and the cut leaves the same member (0.5 mm3 of 235000 mm3).


def crimp_defaults(od):
    """The crimp of a round tube of outside diameter od when nothing is typed: 1.6 od long, ending in an oval 1.41 od wide and 0.44 od thick.  (The ratios of a 2.00 in crimp to a
    1.76 x 0.55 in oval on 1.25 in tube: the oval has about the circumference of the tube, as a crimp does.)"""
    return {"len": 1.6 * od, "w": 1.408 * od, "h": 0.44 * od}


def crimp_auto(project, m, names=None):
    """The automatic crimp sizes {"len", "w", "h"} (mm) of member m, or None when its profile is not a round tube or pipe (or it has none)."""
    prof = member_profile(project, m)
    if prof is None or prof["kind"] != "round_tube":
        return None
    try:
        od = num({**PROFILES["round_tube"][1], **prof.get("params", {})}["d"], names)
    except TrussError:
        return None
    return crimp_defaults(od) if od > 0 else None


class Geo:
    """A member's place in the truss for one configuration (before any trimming): the axis u, the side it calls left (nl = up x u) and the way it calls up.
    Up is the normal of the plane of its sketch, so a member drawn in a sketch is built exactly as it was in a flat truss, in that plane."""

    def __init__(self, project, m, line, names):
        self.m, self.line, self.names = m, line, dict(names)
        self.prof = _profile_of(project, m)
        self.hy, self.hz = profile_extent(self.prof, self.names)
        self.roll = float(m.get("roll") or 0.0)
        r = math.radians(self.roll)
        self.w = abs(self.hy * math.cos(r)) + abs(self.hz * math.sin(r))               # width across the plane of its sketch
        self.h = abs(self.hy * math.sin(r)) + abs(self.hz * math.cos(r))               # height, out of that plane
        p0, p1 = _ends(line)
        self.u = _unit(_sub(p1, p0))
        up = tuple(line.get("up") or (0.0, 0.0, 1.0))
        self.up = _unit(_sub(up, _mul(self.u, _dot(up, self.u))))                       # square to the axis
        self.nl = _cross(self.up, self.u)                                              # left of the direction of the line
        ref = m.get("ref", "center")
        shift = num(m.get("offset", "0") or "0", self.names)
        if ref == "left":                                                              # the line is the left face: the body lies to its right
            shift -= self.w / 2
        elif ref == "right":
            shift += self.w / 2
        self.c0 = _add(p0, _mul(self.nl, shift))
        self.L0 = line["length"]
        self.angle = line["angle"]
        self._loc = None
        self.crimp = self._crimp_of(m)

    def _crimp_of(self, m):
        """The crimp of a member with Crimped ends on, as {"len", "w", "h", "od", "t"} in mm (an empty field is the automatic size of crimp_defaults), or None."""
        c = m.get("crimp")
        if not isinstance(c, dict) or not c.get("on"):
            return None
        if self.prof["kind"] != "round_tube":
            raise TrussError(f"{m['name']} has Crimped ends, which are for round tube and pipe; its profile is not one")
        p = {k: num(v, self.names) for k, v in {**PROFILES["round_tube"][1], **self.prof.get("params", {})}.items()}
        od, t = p["d"], max(p.get("t", 0.0), 0.0)
        out = {"od": od, "t": t}
        auto = crimp_defaults(od)
        for k in CRIMP_FIELDS:
            text = str(c.get(k) or "").strip()
            out[k] = num(text, self.names) if text else auto[k]
        if min(out["len"], out["w"], out["h"]) <= 0:
            raise TrussError("the crimp length, end width and end thickness must be more than zero")
        if out["w"] < out["h"] - 1e-9:
            raise TrussError("the end width of a crimp must be at least its thickness (use Turn to put the flat the other way)")
        if t > 0 and out["h"] / 2 - t < 0.2:
            raise TrussError(f"the crimped end is too thin for the {t:.2f} mm wall: its thickness must be more than {2 * (t + 0.2):.2f} mm")
        return out

    def crimped(self, ts, te):
        """The member from ts to te along its axis with both ends crimped: round tube between, and at each end a loft (as long as the crimp) to the flat oval, the width across the plane
        of the sketch and the thickness out of it (Turn turns it).  The loft ends where the oval is; nothing is extruded past it - the joint cuts the loft where it meets the other member."""
        from build123d import Plane, Rot, Solid, Wire
        c = self.crimp
        od, t, a, b = c["od"], c["t"], c["w"] / 2, c["h"] / 2
        stations = [(ts, "e"), (ts + c["len"], "c"), (te - c["len"], "c"), (te, "e")]

        def loft(shrink, pad):
            secs = []
            for i, (x, k) in enumerate(stations):
                xx = x - pad if i == 0 else (x + pad if i == len(stations) - 1 else x)
                pl = Plane.YZ.offset(xx)
                secs.append(Wire.make_circle(od / 2 - shrink, pl) if k == "c" else Wire.make_ellipse(a - shrink, b - shrink, pl))
            return Solid.make_loft(secs, ruled=True)
        s = loft(0.0, 0.0)
        if t > 0:
            s = s - loft(t, 0.02)
        if self.roll:
            s = Rot(X=self.roll) * s
        return self.frame_at(0.0) * s

    @property
    def loc(self):
        """Where the member's own frame is: its start, x along the axis, z up (a build123d Location)."""
        if self._loc is None:
            self._loc = self.frame_at(0.0)
        return self._loc

    def frame_at(self, t):
        from build123d import Plane, Vector
        return Plane(origin=Vector(*self.point(t)), x_dir=Vector(*self.u), z_dir=Vector(*self.up)).location

    def point(self, t):
        return _add(self.c0, _mul(self.u, t))

    def raw(self, t0=0.0, t1=None, filled=False):
        """The untrimmed solid from parameter t0 to t1 along the axis.  filled: without the hollow of a tube."""
        from build123d import Rot, extrude
        t1 = self.L0 if t1 is None else t1
        s = extrude(_face(self.prof, self.names, filled), amount=t1 - t0)
        if self.roll:
            s = Rot(X=self.roll) * s
        return self.frame_at(t0) * s


def _curved_kind(kind, roll):
    return kind in ("round_tube", "round_bar") or abs(((float(roll or 0.0) + 45.0) % 90.0) - 45.0) > 1e-6


def is_curved(g):
    """True when a flat cut could not sit on the member's long side: a round section, or one turned off square.  (A rounded-square tube has flat sides.)"""
    return _curved_kind(g.prof["kind"], g.roll)


def member_curved(m, project):
    return _curved_kind(_profile_of(project, m)["kind"], m.get("roll"))


def tc_member(project, mid):
    return next((x for x in project["members"] if x["id"] == mid), None)


def section_key(m, project, names=None, turn=True):
    """What makes two members the same stock: profile kind, its sizes, and the turn (turn=False: the stock alone, whichever way it is turned)."""
    prof = _profile_of(project, m)
    pr = {k: round(num(v, names), 3) for k, v in {**PROFILES[prof["kind"]][1], **prof.get("params", {})}.items()}
    return (prof["kind"], tuple(sorted(pr.items())), round(float(m.get("roll") or 0.0), 3) if turn else 0.0)


def section_area(m, project, names=None):
    hy, hz = profile_extent(_profile_of(project, m), names)
    return hy * hz


def _axis_hit(a, b):
    """Parameter along a's axis where it meets b's axis (the point of a's axis nearest to b's, when two members in space do not quite cross)."""
    n = _cross(a.u, b.u)
    d = _dot(n, n)
    if d < 1e-18:
        raise TrussError("two members that run parallel cannot meet")
    return _dot(_cross(_sub(b.c0, a.c0), b.u), n) / d


def _hit_or_end(a, b, point):
    """_axis_hit, except that two members in line (a window cross: the arms of a miter that run on through the node) meet at the node itself, `point`, along a's axis."""
    try:
        return _axis_hit(a, b)
    except TrussError:
        if _norm(_cross(_sub(point, b.c0), b.u)) > 0.5:
            raise
        return _dot(_sub(point, a.c0), a.u)


def _foot(point, direction, near):
    """The point of the line through `point` along `direction` that is closest to `near`: where a cutting plane is centred, so a short member far from the other member's start is still reached."""
    d = _dot(_sub(near, point), direction)
    return _add(point, _mul(direction, d))


def _plane_foot(point, normal, near):
    """The point of the plane through `point` (square to `normal`) that is closest to `near`."""
    return _sub(near, _mul(normal, _dot(_sub(near, point), normal)))


def _halfspace_cutter(point, n_remove, size):
    """A block that fills the half of space on the side `n_remove` of the plane through `point` (big enough to cover a member lying anywhere near `point`)."""
    from build123d import Align, Box, Plane, Vector
    box = Box(2 * size, 2 * size, size, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return Plane(origin=Vector(*point), z_dir=Vector(*n_remove)).location * box


def _face_toward(o, w):
    """The face of member o that the vector w (from o's start to a point of another member) is on: left / right, or top / bottom when it is out of the plane of o's sketch."""
    wl, wu = _dot(w, o.nl), _dot(w, o.up)
    if abs(wu) > abs(wl) + 1e-9:
        return "top" if wu > 0 else "bottom"
    return "left" if wl > 0 else "right"


def _face_normals(o):
    return {"left": o.nl, "right": _mul(o.nl, -1.0), "top": o.up, "bottom": _mul(o.up, -1.0)}


class Member:
    """A member built for one configuration: the trimmed solid, and what the cut list needs."""

    def __init__(self, project, g, ends, geos, groups=None):
        self.project, self.g, self.m = project, g, g.m
        self.ends = ends                                   # {"start": joint dict, "end": joint dict} - resolved (no 'auto')
        self.geos = geos
        self.groups = groups or {}                         # {"start": [member ids], "end": [...]}: the other members of the miter at each end
        self.info = {"start": {"kind": "free"}, "end": {"kind": "free"}}

    FACES = ("left", "right", "top", "bottom", "start", "end")

    def auto_face(self, o, end):
        """The long side of member o nearest this member's body (what a joint with no face chosen uses)."""
        g = self.g
        far = g.point(0.0 if end == "end" else g.L0)
        return _face_toward(o, _sub(far, o.c0))

    def butt_plan(self, o, j, end):
        """Where this end meets the chosen face of member o: (face, t along this member's axis, a flat plane (a point on it, the normal out of o) or None for a saddle on round pipe,
        angle of the cut, for a saddle the direction from o's axis to this member)."""
        g = self.g
        far = g.point(0.0 if end == "end" else g.L0)                       # this member's body lies toward its other end
        face = j.get("face")
        chosen = face in self.FACES
        if not chosen:
            face = _face_toward(o, _sub(far, o.c0))                          # the long side nearest this member
        round_o = j.get("kind") == "conform"                                   # Conform Connect wraps the target's curve; Butt Connect is always a flat cut
        gap = num(j.get("gap", "0") or "0", g.names)
        normals = _face_normals(o)
        if face in normals and round_o:
            t = _axis_hit(g, o)                                            # a saddle: no flat face, the side only says which way the pipe is approached
            w = _sub(far, o.c0)
            if _dot(w, normals[face]) < 0:
                raise TrussError(f"this member is not on the {face} side of {o.m['name']}")
            toward = normals[face]
            if not chosen:                                                  # no face asked for: the way from the pipe's axis to this member, whatever it is
                perp = _sub(w, _mul(o.u, _dot(w, o.u)))
                if _norm(perp) > 1e-9:
                    toward = _unit(perp)
            return face, t, None, 90.0 - math.degrees(math.acos(min(1.0, abs(_dot(g.u, o.u))))), toward
        if face in normals:
            out_n = normals[face]
            P = _add(o.c0, _mul(out_n, (o.w if face in ("left", "right") else o.h) / 2 + gap))
        else:
            tt = 0.0 if face == "start" else o.L0
            sgn = -1.0 if face == "start" else 1.0
            out_n = _mul(o.u, sgn)
            P = _add(o.point(tt), _mul(out_n, gap))
        if _dot(_sub(far, P), out_n) <= 0:
            raise TrussError(f"this member is not on the outside of the {face} face of {o.m['name']}")
        d = _dot(g.u, out_n)
        if abs(d) < 1e-9:
            raise TrussError(f"{self.m['name']} runs parallel to the {face} face of {o.m['name']}, so that end can never meet it. Choose another member or face, or Automatic.")
        t = _dot(_sub(P, g.c0), out_n) / d
        ang = math.degrees(math.acos(min(1.0, abs(d))))
        return face, t, (P, out_n), ang, None

    def targets(self, j, end):
        """The members an end sits on, planned: [(joint, geometry of the other member, t along this member's axis, plan)].  A butt or a conform sits on one member, or on two when it
        has a second (Add member: a vertical under the peak of two chords); a miter is with the others of its group (the members that are mitred at that point)."""
        if j["kind"] == "miter":
            out = []
            node = self.g.point(0.0 if end == "start" else self.g.L0)
            for oid in self.groups.get(end) or [j.get("with")]:
                o = self.geos.get(oid)
                if o is None:
                    raise TrussError(f"the {end} joint refers to a member that is not in this configuration")
                out.append((j, o, _hit_or_end(self.g, o, node), None))
            return out
        other = j.get("to") or j.get("with")
        o = self.geos.get(other)
        if o is None:
            raise TrussError(f"the {end} joint refers to a member that is not in this configuration")
        plan = self.butt_plan(o, j, end)
        out = [(j, o, plan[1], plan)]
        a = j.get("also")
        if a:
            o2 = self.geos.get(a.get("to"))
            if o2 is None:
                raise TrussError(f"the {end} joint refers to a member that is not in this configuration")
            j2 = {"kind": j["kind"], "to": a["to"], "face": a.get("face"), "gap": a.get("gap", "0")}
            plan2 = self.butt_plan(o2, j2, end)
            out.append((j2, o2, plan2[1], plan2))
        return out

    def end_cutters(self, j, o, t, plan, S):
        """What cuts this end to one member it sits on: ([solids to subtract, in order], [the solids the end first runs into], what the cut list says of the cut).
        A flat face is one half-space; the saddle of a round pipe is the pipe (as if it ran on past its ends) and then everything beyond its axis."""
        g = self.g
        face, tt, flat, ang, toward = plan
        if flat is not None:                                                 # a flat face: cut on its plane
            P, out_n = flat
            half = _halfspace_cutter(_plane_foot(P, out_n, g.point(t)), _mul(out_n, -1.0), S)        # centred where this member's axis meets the face, not at the other member's start
            subtract, touch = [half], [half]
            saddle = False
            n_cut = out_n
        else:                                                                # round pipe: the curved saddle
            ext = 4.0 * (g.w + g.hz + o.w) + 100.0              # the target is cut as if it ran on past its ends, like the flat face line does:
            other = o.raw(-ext, o.L0 + ext, filled=True)         # a member that overhangs the end of the tube is still cut to its face, not left sticking out
            gap = num(j.get("gap", "0") or "0", g.names)
            if gap > 0:
                from build123d import offset
                try:
                    other = offset(other, amount=gap)
                except Exception:
                    pass
            subtract, touch = [other, _halfspace_cutter(_foot(o.c0, o.u, g.point(t)), _mul(toward, -1.0), S)], [other]
            saddle = True
            n_cut = None
        what = {"to": o.m["id"], "face": face, "angle": round(ang, 3), "saddle": saddle, "shape": "cope" if saddle else "flat"}
        bev = self.bevel_of(n_cut)
        if bev:
            what["bevel"] = bev
        return subtract, touch, what

    def cut_butt(self, solid, end, j, o, t, plan, S, made=None):
        """The solid with this end cut to one member it sits on (flat on a face, or the saddle of a round pipe), and what the cut list says of it.  made: the end_cutters already worked out."""
        subtract, _touch, what = made if made is not None else self.end_cutters(j, o, t, plan, S)
        for c in subtract:
            solid = solid - c
        return solid, what

    def crimp_plane(self, end, touch):
        """Where along the axis the flat oval of a crimped end goes: the point at which its LAST edge reaches the other member(s).  Rays along the axis, one from each point of the oval's edge,
        run from the body toward the joint to the first solid they meet; the end whose ray goes farthest is the last to touch, and the oval sits there.  The loft is then cut by the other
        member everywhere it reaches it earlier, so nothing has to be extruded past the oval."""
        from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
        from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
        g, c = self.g, self.g.crimp
        a, b = c["w"] / 2, c["h"] / 2
        r = math.radians(g.roll)
        cr, sr = math.cos(r), math.sin(r)
        sgn = 1.0 if end == "start" else -1.0                       # +1: the body lies toward larger t, so the rays run toward smaller t
        t_far = g.L0 if end == "start" else 0.0
        hits = []
        inters = []
        for solid in touch:
            it = IntCurvesFace_ShapeIntersector()
            it.Load(solid.wrapped, 1e-6)
            inters.append(it)
        for k in range(96):
            ph = 2.0 * math.pi * k / 96
            y0, z0 = a * math.cos(ph), b * math.sin(ph)
            y, z = y0 * cr - z0 * sr, y0 * sr + z0 * cr                    # the turn of the section
            o = _add(g.point(t_far), _add(_mul(g.nl, y), _mul(g.up, z)))
            d = _mul(g.u, -sgn)
            best = None
            for it in inters:
                it.PerformNearest(gp_Lin(gp_Pnt(*o), gp_Dir(*d)), 0.0, 1e9)
                if it.NbPnt() < 1:
                    continue
                w = min(it.WParameter(i) for i in range(1, it.NbPnt() + 1))
                tt = t_far - sgn * w                                            # where along the axis the ray meets that solid
                if best is None or (tt > best if end == "start" else tt < best):         # the first one met from the body
                    best = tt
            if best is not None:
                hits.append(best)
        if not hits:
            raise TrussError(f"the crimped {end} end of {self.m['name']} does not reach the member it sits on")
        return min(hits) if end == "start" else max(hits)

    def crimped_solid(self, partner, S):
        """The member with both ends crimped: where each oval goes (see crimp_plane; a free end has it at the end of the line), then the loft through them."""
        g, c = self.g, self.g.crimp
        made = {end: [self.end_cutters(j, o, t, plan, S) for (j, o, t, plan) in parts] for end, parts in partner.items() if parts and parts[0][0]["kind"] in ("butt", "conform")}
        self.made = made
        planes = {}
        for end in ("start", "end"):
            if end in made:
                planes[end] = self.crimp_plane(end, [x for m_ in made[end] for x in m_[1]])
            else:
                planes[end] = 0.0 if end == "start" else g.L0
        ts, te = planes["start"], planes["end"]
        self.crimp_at = (ts, te)                                  # where along the axis (from the start of the line) the two ovals are
        seat = {end: CRIMP_SEAT if end in made else 0.0 for end in ("start", "end")}
        if te - ts < 2.0 * c["len"] + 1e-6:
            raise TrussError(f"{self.m['name']} is too short to crimp both ends: the two crimps are {2.0 * c['len']:.1f} mm long together and the member has {max(te - ts, 0.0):.1f} mm between where its ends reach the other members")
        return g.crimped(ts - seat["start"], te + seat["end"])         # an end on another member is built a hair past its oval (see CRIMP_SEAT); a free end is not

    def bevel_of(self, n):
        """The bevel of a flat cut whose normal is n: how far the cut leans out of the plane of the member's sketch (0 when it does not), in degrees."""
        if n is None:
            return 0.0
        g = self.g
        if g.prof["kind"] in ("round_tube", "round_bar"):      # a round section has no flats to measure from: out of the plane of its sketch
            lean = abs(_dot(n, g.up))
        else:                                                 # a section with flats: out of the plane of the nearer of its two pairs of flats, so a tube turned to fit a corner (or a quarter turn) is a plain miter
            r = math.radians(g.roll)
            zs = _add(_mul(g.up, math.cos(r)), _mul(g.nl, -math.sin(r)))
            ys = _add(_mul(g.nl, math.cos(r)), _mul(g.up, math.sin(r)))
            lean = min(abs(_dot(n, zs)), abs(_dot(n, ys)))
        b = math.degrees(math.asin(min(1.0, lean)))
        return round(b, 3) if b > 0.05 else 0.0

    def build(self):
        g = self.g
        t0, t1 = 0.0, g.L0
        margin = 2.0 * (g.w + g.hz) + 10.0
        partner = {}
        self.made = {}
        for end in ("start", "end"):
            j = self.ends[end]
            if g.crimp and j["kind"] == "miter":
                raise TrussError("A crimped end sits on the other member with Conform Connect (or is left square with No Cut); it cannot be mitered")
            if j["kind"] in ("butt", "conform", "miter"):
                partner[end] = self.targets(j, end)
                ts = [x[2] for x in partner[end]]                     # the end runs out to the farthest of the faces it sits on, and each one then cuts it back
                if end == "start":
                    t0 = min(ts) - margin
                else:
                    t1 = max(ts) + margin
        if t1 - t0 < 1e-6:
            raise TrussError("the member has no length")
        S = max(g.L0, 1.0) * 4 + 1000.0
        solid = self.crimped_solid(partner, S) if g.crimp else g.raw(t0, t1)
        for end, parts in partner.items():
            out = g.u if end == "start" else _mul(g.u, -1.0)                      # the direction of the body, away from the joint
            angles, bevels, ids = [], [], []
            for k, (j, o, t, plan) in enumerate(parts):
                if j["kind"] in ("butt", "conform"):
                    solid, what = self.cut_butt(solid, end, j, o, t, plan, S, made=(self.made.get(end) or [None] * len(parts))[k])
                    if k == 0:
                        self.info[end] = {"kind": j["kind"], **what}
                    else:
                        self.info[end]["also"] = what                                # the second member of the end (Add member)
                else:
                    so = _hit_or_end(o, g, g.point(t))                                        # where the other member meets this one, along its own axis
                    b = o.u if so < o.L0 / 2 else _mul(o.u, -1.0)                             # its body, away from the joint
                    wv = _add(out, b)
                    inline = _norm(wv) <= 1e-9                                            # the two run in line: in a miter of several members that is a square cut between them
                    if inline and len(parts) == 1:
                        raise TrussError("two members in line cannot be mitered")
                    c = g.point(t)
                    n_keep = _unit(_sub(out, b))                                          # square to the bisecting plane, toward the side where this member is
                    solid = solid - _halfspace_cutter(c, _mul(n_keep, -1.0), S)
                    phi = 90.0 if inline else math.degrees(math.acos(min(1.0, abs(_dot(g.u, _unit(wv))))))
                    angles.append(round(90.0 - phi, 3))
                    bevels.append(self.bevel_of(n_keep))
                    ids.append(o.m["id"])
            if ids:
                self.info[end] = {"kind": "miter", "with": ids[0], "angle": angles[0]}
                if bevels[0]:
                    self.info[end]["bevel"] = bevels[0]
                if len(ids) > 1:                                                       # a miter of three or more: every member of the group cuts the end
                    self.info[end].update({"group": ids, "angles": angles})
                    if any(bevels):
                        self.info[end]["bevels"] = bevels
        if g.crimp:
            for end in ("start", "end"):
                self.info[end]["crimp"] = True
        self.solid = solid
        self.length = float((g.loc.inverse() * solid).bounding_box().size.X)             # the longest extrusion: the stock length
        return solid

    def make_storable(self):
        """The member's solid must survive being saved and read back (a part, an assembly and a project file all keep it as BREP text).  Some shapes are valid in memory and come back
        with an edge that no longer fits its face; those are repaired here (OpenCascade ShapeFix, a volume change of a few millionths).  -> False when it cannot be made to."""
        import exchange as ex
        if not hasattr(ex, "storable"):                            # a program older than this add-on: build as before
            return True
        self.solid, ok = ex.storable(self.solid)
        return ok

    def placed(self, place=None):
        """The solid in the truss plus a manual offset from the Assembly page."""
        return self.xform(self.solid, place)

    @staticmethod
    def xform(s, place=None):
        from build123d import Pos, Rot
        if place and (place.get("dx") or place.get("dy") or place.get("dz") or place.get("rot")):
            if place.get("rot"):
                s = Rot(Z=place["rot"]) * s
            s = Pos(place.get("dx", 0.0), place.get("dy", 0.0), place.get("dz", 0.0)) * s
        return s

    def cut_row(self):
        def angles(e):
            i = self.info[e]
            if i.get("angles"):
                return list(i["angles"])
            return ([i["angle"]] if "angle" in i else []) + ([i["also"]["angle"]] if i.get("also") else [])

        def bevels(e):
            i = self.info[e]
            if i.get("bevels"):
                return list(i["bevels"])
            return ([i.get("bevel", 0.0)] if "angle" in i else []) + ([i["also"].get("bevel", 0.0)] if i.get("also") else [])

        def end_text(e):
            i = self.info[e]
            tail = " crimped" if i.get("crimp") else ""
            if i["kind"] == "free":
                return "free" + tail
            txt = f"{i['kind']} " + "/".join(str(a) for a in angles(e))
            bv = [b for b in bevels(e) if b]
            if bv:
                txt += " bevel " + "/".join(str(b) for b in bv)
            return txt + tail
        row = {"member": self.m["name"], "profile": self.g.prof["kind"], "params": {k: num(v, self.g.names) for k, v in self.g.prof["params"].items()},
               "length": round(self.length, 3), "start": self.info["start"], "end": self.info["end"],
               "start_angles": angles("start"), "end_angles": angles("end"), "start_bevels": bevels("start"), "end_bevels": bevels("end"),
               "start_text": end_text("start"), "end_text": end_text("end")}
        if self.g.crimp:
            row["crimp"] = {k: round(self.g.crimp[k], 3) for k in CRIMP_FIELDS}
        return row


def miter_fit(a, b):
    """How much of the mitred face of member a is matched by the mitred face of member b, in percent (None when it cannot be told).  Two members that were cut on the same bisecting
    plane touch on the faces they share there: if their sections are turned differently the faces only partly cover each other."""
    try:
        ga, gb = a.g, b.g
        if _norm(_sub(ga.up, gb.up)) < 1e-9 and abs(ga.roll - gb.roll) < 1e-9 and ga.prof == gb.prof:         # the same section turned the same way in the same plane: the faces coincide
            return 100.0
        ta, tb = _axis_hit(ga, gb), _axis_hit(gb, ga)
        c = ga.point(ta)
        da = ga.u if ta < ga.L0 / 2 else _mul(ga.u, -1.0)
        db = gb.u if tb < gb.L0 / 2 else _mul(gb.u, -1.0)
        da, db = _mul(da, -1.0), _mul(db, -1.0)                              # the directions from the corner along the two bodies
        n = _unit(_sub(da, db))

        def faces(mb):
            fs = []
            for f in mb.solid.faces():
                if not str(f.geom_type).endswith("PLANE"):
                    continue
                nn = f.normal_at()
                ctr = f.center()
                if abs(abs(nn.X * n[0] + nn.Y * n[1] + nn.Z * n[2]) - 1.0) < 1e-6 and abs(_dot((ctr.X - c[0], ctr.Y - c[1], ctr.Z - c[2]), n)) < 1e-3:
                    fs.append(f)
            return fs
        fa, fb = faces(a), faces(b)
        if not fa or not fb:
            return None
        area_a = sum(f.area for f in fa)
        area_b = sum(f.area for f in fb)
        common = 0.0
        for x in fa:
            for y in fb:
                try:
                    cm = x & y
                    common += cm.area if cm is not None else 0.0
                except Exception:
                    pass
        return 100.0 * common / max(area_a, area_b, 1e-9)
    except Exception:
        return None


# ---------------------------------------------------------------------------------------------------- a whole configuration
class Built:
    """Every member of one configuration: solids, placed solids, the joints as they were resolved, the cut list, and the problems met."""

    def __init__(self, project, source, config, cache=None):
        """cache: the cache_out of the previous Built of this truss; a member whose own data, resolved joints and joint partners are unchanged is reused
        instead of being cut again (the booleans are what take the time)."""
        self.project, self.source, self.config = project, source, config
        source.set_frame(project_frame(project))
        self.members, self.errors, self.resolved, self.warnings = {}, {}, {}, {}
        self.unprofiled = [m["id"] for m in project["members"] if member_profile(project, m) is None]       # not built, and not a problem: each is built as soon as it has a profile
        self.waiting = {}                                    # {member id: {end: id of the member with no profile that this end is waiting for}}
        self.cache_out, self.reused, self.rebuilt = {}, 0, 0
        self.groups = {}                                     # {(member id, end): [ids of the other members mitred with it there]}
        lines = source.lines(config)
        names = source.names(config)
        self.names = set_config_names(project, config)
        geos = {}
        for m in project["members"]:
            if m["id"] in self.unprofiled:
                continue
            ln = lines.get(m["line"])
            if ln is None:
                self.errors[m["id"]] = "its sketch line is not in this configuration"
                continue
            try:
                geos[m["id"]] = Geo(project, m, ln, names)
            except TrussError as ex:
                self.errors[m["id"]] = str(ex)
        ends_of, pending_of = {}, {}
        for m in project["members"]:                         # first how every end is joined, then the members that are mitred together, then the solids
            g = geos.get(m["id"])
            if g is None:
                continue
            ends, pending = {}, {}
            for e in ("start", "end"):
                j = m["ends"].get(e) or {"kind": "auto"}
                if j["kind"] == "auto":
                    ends[e] = resolve_end(project, lines, m, e, names)
                    if ends[e]["kind"] == "butt" and (m.get("crimp") or {}).get("on"):          # the end of a crimped member sits on what it meets with Conform Connect
                        ends[e] = dict(ends[e], kind="conform")
                    w = waiting_for(project, lines, m, e)
                    if w and ends[e]["kind"] == "free":
                        pending[e] = w
                elif j["kind"] in ("butt", "conform", "miter") and (j.get("to") or j.get("with")) in self.unprofiled:
                    ends[e] = {"kind": "free"}                     # the member it names has no profile yet: a square end until it has
                    pending[e] = j.get("to") or j.get("with")
                else:
                    ends[e] = dict(j)
                    a = j.get("also")
                    if a and a.get("to") in self.unprofiled:       # the member added to this end has no profile yet: the end sits on the first one until it has
                        ends[e].pop("also")
                        pending[e] = a["to"]
                    if j["kind"] == "miter" and j.get("others"):    # a member of the miter that has no profile yet is left out until it has
                        ends[e]["others"] = [x for x in j["others"] if x not in self.unprofiled]
                        if len(ends[e]["others"]) != len(j["others"]):
                            pending[e] = next(x for x in j["others"] if x in self.unprofiled)
            ends_of[m["id"]], pending_of[m["id"]] = ends, pending
            if pending:
                self.waiting[m["id"]] = pending
            self.resolved[m["id"]] = {e: dict(j, auto=(m["ends"].get(e) or {"kind": "auto"})["kind"] == "auto") for e, j in ends.items()}
        self.groups = self.miter_groups(geos)
        for m in project["members"]:
            g = geos.get(m["id"])
            if g is None:
                continue
            ends = {e: {k: v for k, v in j.items() if k != "auto"} for e, j in self.resolved[m["id"]].items()}
            gr = {e: self.groups[(m["id"], e)] for e in ("start", "end") if (m["id"], e) in self.groups}
            try:
                key = self.member_key(g, self.resolved[m["id"]], geos, gr)
                mb = (cache or {}).get(key)
                if mb is None:
                    mb = Member(project, g, ends, geos, gr)
                    mb.build()
                    if not mb.make_storable():
                        raise TrussError("its shape cannot be saved and read back as a valid solid, even after repair, so it is left out of the exports and the assembly. "
                                         "Change its crimp or its end joints a little, or turn the crimp off")
                    self.rebuilt += 1
                else:
                    self.reused += 1
                    mb.m, mb.g, mb.geos, mb.groups = g.m, g, geos, gr
                self.cache_out[key] = mb
                self.members[m["id"]] = mb
            except TrussError as ex:
                self.errors[m["id"]] = str(ex)
            except Exception as ex:                          # a boolean that fails on odd geometry
                self.errors[m["id"]] = f"could not build: {ex}"
        self.check_joints()

    def miter_groups(self, geos):
        """The members that are mitred together at one point.  Every miter names the member(s) it meets (the first, and the others added to it); the members named at one point
        are ONE group: each is cut by the bisecting plane with every other, so they fit together whichever of them the miter was set on.  An end that is automatic and is named by
        a miter joins the group; an end the user set to something else keeps it (and is reported).  -> {(member id, end): [ids of the other members of its group]}"""
        refs = {}
        for mid, r in self.resolved.items():
            for e, j in r.items():
                if j["kind"] == "miter":
                    refs[(mid, e)] = [x for x in [j.get("with")] + list(j.get("others") or []) if x is not None]
        parent = {}

        def find(x):
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def end_near(y, node):
            g = geos.get(y)
            if g is None:
                return None
            return "start" if _norm(_sub(g.point(0.0), node)) <= _norm(_sub(g.point(g.L0), node)) else "end"
        for (mid, e), parts in refs.items():
            g = geos.get(mid)
            if g is None:
                continue
            node = g.point(0.0 if e == "start" else g.L0)
            find((mid, e))
            for y in parts:
                ey = end_near(y, node)
                if ey is not None and y != mid:
                    parent[find((y, ey))] = find((mid, e))
        sets = {}
        for k in list(parent):
            sets.setdefault(find(k), []).append(k)
        order = {m["id"]: i for i, m in enumerate(self.project["members"])}
        out = {}
        for ks in sets.values():
            ks.sort(key=lambda k: (order.get(k[0], 0), k[1]))
            if len({k[0] for k in ks}) < 2:
                continue
            for (mid, e) in ks:
                r = self.resolved.get(mid)
                if r is None:
                    continue
                others = list(dict.fromkeys(k[0] for k in ks if k[0] != mid))
                if r[e]["kind"] != "miter" and r[e].get("auto"):         # automatic: it joins the miter that names it
                    r[e] = {"kind": "miter", "with": others[0], "others": others[1:], "auto": True}
                if r[e]["kind"] == "miter":
                    out[(mid, e)] = others
        return out

    @staticmethod
    def geo_key(g):
        return json.dumps([g.m, g.prof, g.names, g.line], sort_keys=True, default=str)

    def member_key(self, g, resolved, geos, groups=None):
        """Everything that decides what this member's solid is: its own geometry, how its two ends were resolved, and the geometry of the members it joins."""
        ps = {x for j in resolved.values() for x in (j.get("to"), j.get("with"), (j.get("also") or {}).get("to"), *(j.get("others") or ())) if x is not None}
        for ids in (groups or {}).values():
            ps |= set(ids)
        partners = sorted(ps)
        return json.dumps([self.geo_key(g), resolved, groups or {}, [self.geo_key(geos[p]) for p in partners if p in geos]], sort_keys=True, default=str)

    def shape_key(self, mid):
        mb = self.members[mid]
        pl = self.project["place"].get(self.config, {}).get(mid)
        return (id(mb.solid), tuple(sorted(pl.items())) if pl else None)

    def check_joints(self):
        """Things that build but will not fit well: a hand-made miter of two different sections (the pieces do not touch), a miter whose cut faces do not line up (sections turned
        differently), a flat Butt Connect on a round or turned target (it touches along a line only), and, in a 3D truss, an end that stops just short of another member."""
        names = self.source.names(self.config)
        self.fit = {}
        for mid, r in self.resolved.items():
            msgs = []
            a = tc_member(self.project, mid)
            for e, j in r.items():
                if j["kind"] == "miter" and not j.get("auto"):
                    partners = self.groups.get((mid, e)) or [j.get("with")]
                    for oid in partners:
                        o = tc_member(self.project, oid)
                        try:
                            if a and o and section_key(a, self.project, names, turn=False) != section_key(o, self.project, names, turn=False):
                                msgs.append(f"A miter of two different sections leaves them not touching ({a['name']} and {o['name']}). Use a Butt Connect: the larger member runs through.")
                        except TrussError:
                            pass
                elif j["kind"] == "butt":
                    for jj in (j, j.get("also")):                                  # the member it sits on, and the second one (Add member)
                        if jj and jj.get("face") in (None, "left", "right", "top", "bottom"):
                            o = tc_member(self.project, jj.get("to"))
                            if o is not None and member_curved(o, self.project):
                                msgs.append(f"Butt Connect on {o['name']} touches along a line only, because its side is curved. Use Conform Connect.")
            msgs += self.fit_messages(mid)
            if project_frame(self.project) == "sketch":
                msgs += self.near_misses(mid, r)
            if msgs:
                self.warnings[mid] = "\n".join(dict.fromkeys(msgs))

    def corner_rolls(self, mid, end):
        """{member id: turn in degrees} that sets the sections of the miter at this end of member mid, and of every other member of it, square to the plane of the corner: then
        their mitred faces coincide.  None when it is not a miter of members that lie in one plane (nothing to square them to)."""
        ids = [mid] + list(self.groups.get((mid, end)) or [])
        if len(ids) < 2 or any(i not in self.members for i in ids):
            return None
        g0 = self.members[mid].g
        node = g0.point(0.0 if end == "start" else g0.L0)
        dirs = {}
        for i in ids:
            g = self.members[i].g
            near_start = _norm(_sub(g.point(0.0), node)) <= _norm(_sub(g.point(g.L0), node))
            dirs[i] = g.u if near_start else _mul(g.u, -1.0)
        n = None
        for i in ids:
            for k in ids:
                c = _cross(dirs[i], dirs[k])
                if _norm(c) > 1e-6:
                    n = _unit(c)
                    break
            if n is not None:
                break
        if n is None or any(abs(_dot(d, n)) > 1e-6 for d in dirs.values()):
            return None
        out = {}
        for i in ids:
            g = self.members[i].g
            best = None
            for nn in (n, _mul(n, -1.0)):
                # the turn of the section about its axis (from the way its sketch calls "up") that makes it square to the corner's normal
                ang = math.degrees(math.atan2(_dot(g.u, _cross(g.up, nn)), _dot(g.up, nn)))
                if best is None or abs(ang) < abs(best):
                    best = ang
            out[i] = round(best + 0.0, 6)
        return out

    def near_misses(self, mid, r):
        """An end that was left free but stops within 2 mm of another member: probably meant to join it."""
        out = []
        lines = self.source.lines(self.config)
        m = tc_member(self.project, mid)
        ln = lines.get(m["line"]) if m else None
        if ln is None:
            return out
        span = max([v["length"] for v in lines.values()] + [1.0])
        tol = 1e-6 * span + 1e-4
        P0, P1 = _ends(ln)
        for e, j in r.items():
            if j["kind"] != "free" or not j.get("auto"):
                continue
            node = P0 if e == "start" else P1
            for o in self.project["members"]:
                lo = lines.get(o["line"])
                if o["id"] == mid or lo is None:
                    continue
                q0, q1 = _ends(lo)
                if _on_segment(node, q0, q1, tol)[0]:
                    continue
                if _on_segment(node, q0, q1, 2.0)[0]:
                    d = _norm(_sub(node, _foot(q0, _unit(_sub(q1, q0)), node)))
                    out.append(f"The {e} of {m['name']} stops {d:.2f} mm from {o['name']} and is not joined to it. Move the point onto the other line, or set the joint by hand.")
        return out

    def fit_messages(self, mid):
        """How well the cut faces of the miters of this member line up with the members they meet: a warning under 99 %."""
        out = []
        mb = self.members.get(mid)
        if mb is None:
            return out
        for e in ("start", "end"):
            ids = self.groups.get((mid, e))
            if not ids:
                continue
            for oid in ids:
                ob = self.members.get(oid)
                if ob is None or (oid, mid) in self.fit:
                    continue
                pct = miter_fit(mb, ob)
                self.fit[(mid, oid)] = pct
                if pct is not None and pct < 99.0:
                    a, o = tc_member(self.project, mid), tc_member(self.project, oid)
                    out.append(f"The mitred faces of {a['name']} and {o['name']} line up on {pct:.0f} % of their area. Turn a section (the Turn field) so both sit square to the corner, or use a Butt Connect.")
        return out

    def placed(self, mid):
        return self.members[mid].placed(self.project["place"].get(self.config, {}).get(mid))

    def cut_list(self):
        rows = []
        for m in self.project["members"]:
            mb = self.members.get(m["id"])
            if mb:
                r = mb.cut_row()
                r["part"] = self.names.get(m["id"], m["name"])
                rows.append(r)
        return rows

    def hit(self, point, tol=3.0):
        """The member and face under a point picked in the 3D view: (member id, 'left' | 'right' | 'start' | 'end') or None."""
        r = self.hit_detail(point, tol)
        return None if r is None else (r["mid"], r["face"])

    def hit_detail(self, point, tol=3.0):
        """{"mid", "face", "curved"}: the member and face under a picked point; curved = the click was on a round tube or on a rounded corner (no flat face there).
        A click on the face's side picks by its direction; a click on the top or bottom picks the nearest side of the member."""
        from build123d import Vector, Vertex
        v = Vertex(*point)
        best, bd = None, tol
        for mid in self.members:
            d = self.placed(mid).distance_to(v)
            if d < bd:
                best, bd = mid, d
        if best is None:
            return None
        g = self.members[best].g
        multi = bool(project_more(self.project))                                # sketches on several planes: a click on the top or the bottom is a face too
        rel = _sub(point, g.c0)
        s_, r_ = _dot(rel, g.u), _dot(rel, g.nl)
        round_ = is_curved(g)
        nv = (0.0, 0.0, 0.0)
        try:
            sol = self.placed(best)
            f = min(sol.faces(), key=lambda f: f.distance_to(v))
            n = f.normal_at(Vector(*point))
            nv = (n.X, n.Y, n.Z)
        except Exception:
            pass
        nz = abs(_dot(nv, g.up))
        m_ = math.sqrt(max(0.0, 1.0 - nz * nz)) if _norm(nv) > 0.5 else 0.0
        if multi and not round_ and nz > 0.9:
            return {"mid": best, "face": "top" if _dot(nv, g.up) > 0 else "bottom", "curved": False}
        if m_ > 0.5 and not round_:                                            # a face seen from the side: its direction decides
            cand = {"left": g.nl, "right": _mul(g.nl, -1.0), "start": _mul(g.u, -1.0), "end": g.u}
            face = max(cand, key=lambda k: _dot(nv, cand[k]))
            return {"mid": best, "face": face, "curved": g.prof["kind"] == "rounded_tube" and m_ < 0.95}
        if round_:
            if multi:
                rad = _sub(rel, _mul(g.u, s_))
                ru = _dot(rad, g.up)
                if abs(ru) > abs(r_) + 1e-9:
                    return {"mid": best, "face": "top" if ru > 0 else "bottom", "curved": True}
            return {"mid": best, "face": "left" if r_ > 0 else "right", "curved": True}
        dist = {"left": abs(r_ - g.w / 2), "right": abs(r_ + g.w / 2), "start": abs(s_), "end": abs(s_ - g.L0)}      # a top / bottom click
        return {"mid": best, "face": min(dist, key=dist.get), "curved": False}

    def face_shape(self, target_mid, face, curved=False):
        """The chosen face of a member as a shape to draw on top of it (placed like the member), or None when it cannot be found."""
        mb = self.members.get(target_mid)
        if mb is None:
            return None
        g = mb.g
        place = self.project["place"].get(self.config, {}).get(target_mid)
        want = {"left": g.nl, "right": _mul(g.nl, -1.0), "top": g.up, "bottom": _mul(g.up, -1.0), "start": _mul(g.u, -1.0), "end": g.u}.get(face)
        if want is None:
            return None
        try:
            from build123d import Compound
            if curved and is_curved(g) and face in ("left", "right", "top", "bottom"):          # a round tube: the half of its surface that faces the other member
                env = g.raw(0, g.L0, filled=True)
                try:
                    from build123d import offset
                    env = offset(env, amount=0.4)                                        # a hair above the surface, so it is not hidden by it
                except Exception:
                    pass
                half = env & _halfspace_cutter(g.c0, want, g.L0 * 2 + 1000.0)
                fs = [f for f in half.faces() if not str(f.geom_type).endswith("PLANE")]
            else:
                fs = []
                for f in mb.solid.faces():
                    if not str(f.geom_type).endswith("PLANE"):
                        continue
                    n = f.normal_at()
                    d = n.X * want[0] + n.Y * want[1] + n.Z * want[2]
                    side = abs(n.X * g.up[0] + n.Y * g.up[1] + n.Z * g.up[2])                 # how much the face looks along the member's up
                    if face in ("top", "bottom"):
                        if d > 0.9:
                            fs.append((d, f.area, f))
                    elif d > (0.3 if face in ("start", "end") else 0.9) and side < 0.2:
                        fs.append((d, f.area, f))
                if not fs:
                    return None
                from build123d import Pos
                fs = [Pos(want[0] * 0.4, want[1] * 0.4, want[2] * 0.4) * max(fs, key=lambda t: (round(t[1]), t[0]))[2]]           # a hair above the surface
            return mb.xform(Compound(fs), place) if fs else None
        except Exception:
            return None

    def joint_highlights(self, mid):
        """[(shape, ok)] the faces the joints of member mid sit on, for drawing: ok=False when the joint could not be built (the face is drawn red).  An end with a second
        member (Add member) shows the face of each."""
        out = []
        for e in ("start", "end"):
            j = (self.resolved.get(mid) or {}).get(e)
            if not j or j["kind"] not in ("butt", "conform"):
                continue
            mb = self.members.get(mid)
            for jj in (j, j.get("also") and {"kind": j["kind"], **j["also"]}):
                o = self.members.get(jj["to"]) if jj else None
                if o is None:
                    continue
                try:
                    g = Geo(self.project, tc_member(self.project, mid), self.source.lines(self.config)[tc_member(self.project, mid)["line"]], self.source.names(self.config))
                    face = jj.get("face")
                    if face not in Member.FACES:
                        face = _face_toward(o.g, _sub(g.point(0.0 if e == "end" else g.L0), o.g.c0))
                except Exception:
                    continue
                sh = self.face_shape(jj["to"], face, curved=(j["kind"] == "conform"))
                if sh is not None:
                    out.append((sh, mb is not None and mid not in self.errors))
        return out

    def assembly(self):
        from build123d import Compound
        return Compound([self.placed(mid) for mid in self.members])


def cut_list_csv(rows, unit=None):
    """unit: (name, mm per unit) of the length column; None = mm.  Files and projects hold mm; only this text follows File > Units."""
    name, k = unit or ("mm", 1.0)
    out = [f"part,member,profile,length_{name},start,end"]
    for r in rows:
        out.append(",".join([r["part"], r["member"], r["profile"], f"{r['length'] / k:.4f}".rstrip("0").rstrip("."), r["start_text"].replace(" ", "_"),
                             r["end_text"].replace(" ", "_")]))
    return "\n".join(out) + "\n"


def _unique_files(project):
    """One file name per member, the same in every configuration (the per-configuration names live in the cut list)."""
    used, out = set(), {}
    for m in project["members"]:
        base = _clean(m["name"]) or m["id"]
        nm, k = base, 2
        while nm.lower() in used:
            nm, k = f"{base}_{k}", k + 1
        used.add(nm.lower())
        out[m["id"]] = nm
    return out


def export(project, source, folder, configs=None, step=True, stl=True, unit=None, openpara=True):
    """Write the project into folder/exports/: ONE set of OpenPara files (a part per member holding every configuration, and one configurable
    assembly), one cut list with a configuration column, and, per configuration, read-only STEP / STL snapshots in exports/<config>/."""
    import os
    from build123d import export_step, export_stl
    configs = list(configs or source.configs())
    out = os.path.join(folder, "exports")
    os.makedirs(out, exist_ok=True)
    written, errors, builts = [], {}, {}
    for c in configs:
        b = Built(project, source, c)
        builts[c] = b
        for mid, why in b.errors.items():
            errors[f"{c}: {mid}"] = why
    files = _unique_files(project)
    for c, b in builts.items():
        if not b.members or not (step or stl):
            continue
        sub = os.path.join(out, _clean(c))
        os.makedirs(sub, exist_ok=True)
        for mid in b.members:
            nm = files[mid]
            if step:
                export_step(b.placed(mid), os.path.join(sub, nm + ".step")); written.append(f"{_clean(c)}/{nm}.step")
            if stl:
                export_stl(b.placed(mid), os.path.join(sub, nm + ".stl")); written.append(f"{_clean(c)}/{nm}.stl")
        if step:
            export_step(b.assembly(), os.path.join(sub, "assembly.step")); written.append(f"{_clean(c)}/assembly.step")
    if openpara and any(b.members for b in builts.values()):
        written += export_openpara(project, builts, files, out)
    name_, k = unit or ("mm", 1.0)
    lines = [f"config,part,member,profile,length_{name_},start,end"]
    for c, b in builts.items():
        rows = cut_list_csv(b.cut_list(), unit).splitlines()[1:]
        lines += [f"{_clean(c)},{r}" for r in rows]
    with open(os.path.join(out, "cut_list.csv"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    written.append("cut_list.csv")
    return out, written, errors


def _config_ids(builts):
    """{configuration name: its stable id} in the sketch the builts were made from (cfg_ids.py)."""
    b = next(iter(builts.values()), None)
    return cfg_ids.ids_of(b.source.doc.cfg) if b is not None else {}


def _member_document(m, nm, configs, builts, present):
    """The part (a pm_model Document) of one member: one solid per configuration it is in, the same configurations as the truss."""
    import exchange as ex
    import pm_model as pm
    d = pm.Document()
    fids = {}
    for c in present:
        shape, ok = ex.storable(builts[c].placed(m["id"]))             # also with the offset of the Assembly page applied
        if not ok:
            raise TrussError(f"{nm} ({c}): its shape cannot be saved and read back as a valid solid, even after repair")
        f = d.add(pm.new_feature("imported", brep=ex.pack(shape), source="Truss Generator", name=f"{nm} ({c})"))
        fids[c] = f["id"]
    d.rebuild()
    d.cfg["names"] = [configs[0]]
    d.cfg["active"] = configs[0]
    d.cfg["cells"] = {configs[0]: {}}
    d.cfg.pop("ids", None)
    for c in configs[1:]:
        d.cfg_add(c)
    cfg_ids.set_ids(d.cfg, _config_ids(builts))                    # the same ids as the sketch's configurations: a rename in the part is found again by them
    d.cfg["cols"] = [f"s:{fid}" for fid in fids.values()]
    for c in configs:
        d.cfg["cells"][c] = {f"s:{fids[k]}": (k != c) for k in present}      # only this configuration's solid is switched on
    d.cfg["active"] = configs[0]
    for c0, fid in fids.items():                                   # the document starts in the first configuration
        d.feature(fid)["suppressed"] = c0 != configs[0]
    d.rebuild()
    return d


def _configured_assembly(project, builts, files, place_part):
    """The truss as ONE configurable assembly.  place_part(assembly, member, file name, Document) puts the member's part somewhere and gives the path the component takes: a file
    name next to the assembly (export_openpara) or a copy inside the assembly (embedded_assembly).  -> the Assembly."""
    import asm_model
    configs = list(builts)
    a = asm_model.Assembly()
    comps = {}
    for m in project["members"]:
        present = [c for c in configs if m["id"] in builts[c].members]
        if not present:
            continue
        nm = files[m["id"]]
        d = _member_document(m, nm, configs, builts, present)
        path = place_part(a, m, nm, d)
        comp = a.add_component(path, name=nm, fixed=True)
        comp["config"] = configs[0]
        comps[m["id"]] = (comp, present)
    a.cfg["names"] = [configs[0]]
    a.cfg["active"] = configs[0]
    a.cfg["cells"] = {configs[0]: {}}
    a.cfg.pop("ids", None)
    for c in configs[1:]:
        a.cfg_add(c)
    cfg_ids.set_ids(a.cfg, _config_ids(builts))
    a.cfg["cols"] = []
    for mid, (comp, present) in comps.items():
        a.cfg["cols"] += [f"c:{comp['id']}", f"x:{comp['id']}"]
    for c in configs:
        a.cfg["cells"][c] = {}
        for mid, (comp, present) in comps.items():
            a.cfg["cells"][c][f"c:{comp['id']}"] = c if c in present else present[0]
            a.cfg["cells"][c][f"x:{comp['id']}"] = c not in present                  # a member that is not in this configuration is suppressed
    for mid, (comp, present) in comps.items():                        # the assembly starts in the first configuration
        comp["config"] = configs[0] if configs[0] in present else present[0]
        comp["suppressed"] = configs[0] not in present
    return a


def export_openpara(project, builts, files, out):
    """One part (.gpd) per member holding one solid per configuration, and one assembly (.gpa) with the same configurations: put it in a bigger
    assembly as a sub-assembly and pick the configuration there.  The parts sit exactly where they are in the truss, so the assembly places them at the origin."""
    import os
    written = []

    def to_file(_a, m, nm, d):
        with open(os.path.join(out, nm + ".gpd"), "w", encoding="utf-8") as f:
            f.write(d.to_json())
        written.append(nm + ".gpd")
        return nm + ".gpd"
    a = _configured_assembly(project, builts, files, to_file)
    asm_name = _clean(project["name"]) or "Truss"
    with open(os.path.join(out, asm_name + ".gpa"), "w", encoding="utf-8") as f:
        f.write(a.to_json())
    written.append(asm_name + ".gpa")
    return written


def embedded_assembly(project, source, configs=None):
    """The truss as ONE configurable assembly whose parts are copies INSIDE it (no files): what a bigger assembly takes as a sub-assembly (the Workbench wires a truss into an
    assembly this way).  -> (the assembly as a JSON-able dict, {"config: member id": why} of what could not be built); (None, errors) when no member could be built."""
    configs = list(configs or source.configs())
    builts, errors = {}, {}
    for c in configs:
        b = Built(project, source, c)
        builts[c] = b
        for mid, why in b.errors.items():
            errors[f"{c}: {mid}"] = why
    if not any(b.members for b in builts.values()):
        return None, errors
    files = _unique_files(project)
    a = _configured_assembly(project, builts, files, lambda asm, m, nm, d: asm.embed_part(nm, "part", json.loads(d.to_json())))
    return json.loads(a.to_json()), errors


def save(project, folder):
    """The project folder: project.json and sketch.gpd, the sketch part itself with all its configurations (the one copy of the sketch)."""
    import os
    os.makedirs(folder, exist_ok=True)
    sk = project.get("sketch")
    slim = dict(project)
    if sk and sk.get("doc"):
        import fileio
        fileio.write_text(os.path.join(folder, SKETCH_FILE), sk["doc"])
        slim["sketch"] = {"sid": sk["sid"], "name": sk["name"], "file": SKETCH_FILE}
        if sk.get("more"):
            slim["sketch"]["more"] = list(sk["more"])
    import fileio
    fileio.write_text(os.path.join(folder, "project.json"), to_json(slim))
    return os.path.join(folder, "project.json")


def load(folder):
    import os
    if not os.path.isdir(folder):
        folder = os.path.dirname(folder)
    with open(os.path.join(folder, "project.json"), encoding="utf-8") as f:
        p = from_json(f.read())
    sk = p.get("sketch")
    if sk and not sk.get("doc"):                          # the sketch lives in the folder as sketch.gpd
        path = os.path.join(folder, sk.get("file") or SKETCH_FILE)
        try:
            with open(path, encoding="utf-8") as f:
                sk["doc"] = f.read()
        except OSError:
            raise TrussError(f"the sketch file {os.path.basename(path)} is missing from the project folder")
    return p


def reload_sketch(project, folder):
    """Read sketch.gpd again (after it was edited and saved): the members, joints and profiles stay.  Returns what changed:
    {"new_configs": [...], "gone_configs": [...], "missing_lines": [member names whose sketch line is no longer there], "new_members": [ids of the members made for new lines],
    "renamed_configs": [(old name, new name)] of the configurations the part renamed: they keep their id, so they are the same configuration here}."""
    import os
    sk = project.get("sketch")
    path = os.path.join(folder, (sk or {}).get("file") or SKETCH_FILE)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    return reload_sketch_text(project, text)


def reload_sketch_text(project, text):
    """The sketch of the project is this part document now (the same sketch, edited): the members, joints and profiles stay.  Same report as reload_sketch."""
    sk = project.get("sketch")
    old = source_of(project)
    ids_now = {i for i, _n in sketch_ids(text)}
    gone = [i for i in project_more(project) if i not in ids_now]                       # a sketch that is not in the part any more leaves the truss, with its members
    if gone:
        sk["more"] = [i for i in project_more(project) if i in ids_now]
        if not sk["more"]:
            sk.pop("more")
        for m in [m for m in project["members"] if any(str(m["line"]).startswith(f"s{i}_") for i in gone)]:
            remove_member(project, m["id"])
    new = SketchSource(text, sk["sid"], project_more(project), project_frame(project))
    ren = cfg_ids.renames(old.doc.cfg, new.doc.cfg) if old else {}
    for key in ("names", "place"):                                                       # a configuration the part renamed is the same configuration here
        if ren and isinstance(project.get(key), dict):
            moved = cfg_ids.rename_keys(project[key], ren)
            project[key].clear()
            project[key].update(moved)
    before = [ren.get(c, c) for c in old.configs()] if old else []
    after = new.configs()
    missing = []
    for m in project["members"]:
        if not any(m["line"] in new.lines(c) for c in after):
            missing.append(m["name"])
    old_ids = set(sketch_line_ids(old)) if old else set()
    sk["doc"] = text
    made = sync_members(project, new, only=set(sketch_line_ids(new)) - old_ids)          # a line that was added to the sketch is a member too
    return {"new_configs": [c for c in after if c not in before], "gone_configs": [c for c in before if c not in after], "missing_lines": missing, "new_members": made,
            "renamed_configs": sorted(ren.items())}


def sketch_ids(text):
    """[(sketch id, name)] of the sketches in a part document (JSON text)."""
    import pm_model as pm
    d = pm.Document.from_json(text)
    return [(f["id"], f["name"]) for f in d.features if f["kind"] == "sketch"]


def take_sketch(project, text):
    """A part that is wired to the truss gives its sketch (the Workbench's Refresh of the Sketch cell).  No sketch in the truss yet: the part's first sketch becomes it.  The truss has one:
    the same sketch (by its id) is read again from the new part, and the members stay.  -> {"first": True, "name": the sketch taken, "others": [names of the other sketches]} for a first
    sketch, else the report of reload_sketch_text.  Raises TrussError when there is nothing to take."""
    sks = sketch_ids(text)
    if not sks:
        raise TrussError("the wired part has no sketch")
    sk = project.get("sketch")
    if not sk or not sk.get("doc"):
        sid, name = sks[0]
        project["sketch"] = {"doc": text, "sid": sid, "name": name}
        sync_members(project, SketchSource(text, sid, (), project_frame(project)))
        return {"first": True, "name": name, "others": [n for _i, n in sks[1:]]}
    if not any(i == sk["sid"] for i, _n in sks):
        raise TrussError(f"the sketch '{sk.get('name')}' is not in the wired part any more (the truss keeps the copy it has)")
    sk["name"] = next(n for i, n in sks if i == sk["sid"])
    return reload_sketch_text(project, text)


def add_sketch(project, sid):
    """Another sketch of the same part joins the truss: its lines are lifted into 3D with its own plane and become members (no profile yet).  A truss with more than one sketch is
    always placed by the sketch planes.  -> the ids of the members made.  Raises TrussError when the truss has no sketch or the part has no such sketch."""
    sk = project.get("sketch")
    if not sk or not sk.get("doc"):
        raise TrussError("import the first sketch before adding more")
    if sid == sk["sid"] or sid in project_more(project):
        return []
    if not any(i == sid for i, _n in sketch_ids(sk["doc"])):
        raise TrussError("that sketch is not in the part")
    sk["more"] = project_more(project) + [sid]
    project["frame"] = "sketch"
    return sync_members(project, source_of(project))


def remove_sketch(project, sid):
    """A sketch leaves the truss (the first one cannot): its members go with it, and any joint that named one of them goes back to automatic.  -> the number of members removed."""
    sk = project.get("sketch")
    if not sk or sid not in project_more(project):
        raise TrussError("that sketch is not one of the extra sketches of this truss")
    gone = [m["id"] for m in project["members"] if str(m["line"]).startswith(f"s{sid}_")]
    for mid in gone:
        remove_member(project, mid)
    sk["more"] = [i for i in project_more(project) if i != sid]
    if not sk["more"]:
        sk.pop("more")
    return len(gone)


def set_frame(project, frame):
    """"sketch": every sketch on its own plane (a 3D truss).  "flat": every line in the XY plane, as a truss made before 3D (only for a truss of one sketch)."""
    if frame not in ("sketch", "flat"):
        raise TrussError(f"unknown frame {frame}")
    if frame == "flat" and project_more(project):
        raise TrussError("a truss of several sketches is placed by their planes")
    project["frame"] = frame
