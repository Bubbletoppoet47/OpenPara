"""chain_core.py - the Chain Generator's engine: a chain of round-wire links that hangs the way it would in steady state, from a rough path in 3D.  No window in it.

The input is an ASSEMBLY (what the chain touches: posts, bars, a floor, a wall; optional).  You give the rough path (control points in 3D, joined by straight lines or a smooth spline), the pins
(where the chain is held: a link at the start or at the end, or any link) and the link (style, wire diameter, size).  SOLVE lets the links hang under gravity, like a motion study, and checks the
result (chain_solver.py).  LOCK keeps the positions of the links in the project: opening the file does not solve again, and the lock says when the path, the pins, the link, the contacts or the input
changed since ("out of date").  The output is an ASSEMBLY again: the input as it is plus one component for each link, all of them instances of ONE link part (so Visualize looks at them as one group),
which an assembly, a Drawing or Visualize takes like any other.

  project dict   {"format": "openpara-chain", "version": 1, "name", "source": {"name", "origin", "asm": the input assembly's JSON text} or None,
                  "path": {"mode": "spline" | "line", "points": [[x, y, z], ...],                          mm; each point is a KEY LINK: a link of the chain that has a place and a direction
                           "keys": [{"turn": [heading, tilt] deg from the automatic direction, "pull": 1.0, how firmly the curve keeps the direction,
                                     "roll": deg or None, how the link faces (a lock), "hold": "free" | "lock"}, ...]},      optional, one for each point (absent: all automatic)
                  "link": {"style", "wire", "len", "wid"}                                                   mm; len and wid are the Length and Width of the CENTRE of the wire (the line that runs through the
                                                                                                             middle of the wire all round the link), "" = from the style.  How far two links bend comes from their
                                                                                                             shape, not a setting; the radius of the ends is half the width.  (Older files have "inner_len" and
                                                                                                             "inner_wid", the opening: they are read, and turned into len and wid when the file is opened.)
                  "count": {"mode": "fit" | "fixed", "n"},
                  "pins": [{"link": "start" | "end" | an index, "point": [x, y, z] or None (= the end of the path), "axis": [x, y, z] or None,
                            "hold": "pin" (default) | "lock", "side": "start" | "end" (a pin: which end of the link it goes through), "dir": [x, y, z] or None (a lock: along the chain)}],
                  (a PIN holds one end of the link: the centre of the curve at that end is the point and the link swings about it, `axis` is an optional peg direction.  A LOCK holds the whole
                   link: `point` is its centre, `dir` the way the chain runs through it, `axis` the way its flat side faces.)
                  "contacts": {"assembly": true, "ignore": [component ids], "floor": {"on": false, "z": 0}, "friction": 0.5},
                  "gravity": [0, 0, -1], "solve": {"steps", "seconds", "free" (the free orientation, experimental), "alpha" (its smoothing, 0.02..1)},
                  "lock": None or {"sig", "inputs", "links": [{"pos", "rv"}], "check", "count", "when"},
                  "output": {"chain_only": false},
                  "ref": None or {"c": component id, "name"}      the reference part: in the output the links are one rigid component locked to it (one Lock mate), so the chain moves with that part from
                                                                  one configuration of the input to the next instead of staying where it was solved (CFG-16)}
All lengths are mm."""
import collections
import hashlib
import json
import math
import os
import threading
import time

import numpy as np

import chain_solver as cs

FORMAT = "openpara-chain"
SOURCE_FILE = "source.gpa"
STYLE_KEYS = tuple(cs.STYLES)


class ChainError(ValueError):
    """A problem with the chain, in words for the person who sees it."""


def new_project(name="Chain"):
    return {"format": FORMAT, "version": 1, "name": name, "source": None,
            "path": {"mode": "spline", "points": []},
            "link": {"style": "standard", "wire": 5.0, "len": "", "wid": ""},
            "count": {"mode": "fit", "n": 30},
            "pins": [{"link": "start", "point": None, "axis": None}, {"link": "end", "point": None, "axis": None}],
            "contacts": {"assembly": True, "ignore": [], "floor": {"on": False, "z": 0.0}, "friction": 0.5},
            "gravity": [0.0, 0.0, -1.0], "solve": {"steps": 6000, "seconds": 90.0}, "sim": {"mode": "float", "g": 1.0, "damping": 1.5}, "lock": None, "output": {"chain_only": False},
            "ref": None}


def to_json(p):
    return json.dumps(p, indent=1)


def from_json(text):
    p = json.loads(text)
    if p.get("format") != FORMAT:
        raise ChainError("this is not a chain project")
    base = new_project(p.get("name", "Chain"))
    for k, v in p.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            base[k].update(v)
        else:
            base[k] = v
    base["contacts"]["floor"] = {**new_project()["contacts"]["floor"], **(p.get("contacts", {}).get("floor") or {})}
    _centre_wire(base["link"])
    return base


def _centre_wire(L):
    """An older file gives the opening (inner_len, inner_wid): the same link as a Length and Width of the centre of the wire is the opening plus one wire diameter."""
    for old, new in (("inner_len", "len"), ("inner_wid", "wid")):
        v = L.pop(old, "")
        if str(v).strip() and not str(L.get(new, "")).strip():
            try:
                L[new] = float(v) + float(L.get("wire", 5.0))
            except (TypeError, ValueError):
                pass
        L.setdefault(new, "")


def save(p, folder):
    """project.json and source.gpa (the one copy of the input assembly) in the project folder."""
    os.makedirs(folder, exist_ok=True)
    import fileio
    slim = dict(p)
    src = p.get("source")
    if src and src.get("asm"):
        fileio.write_text(os.path.join(folder, SOURCE_FILE), src["asm"])
        slim["source"] = {"name": src["name"], "origin": src.get("origin", "assembly"), "file": SOURCE_FILE, "from": src.get("from")}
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
            raise ChainError(f"the input file {os.path.basename(path)} is missing from the project folder")
    return p


# ------------------------------------------------------------------------------------------------------------------------------------ the input assembly
def wrap_part(text, name):
    """A part file's text as an assembly of one component (the part is kept inside it); a part with several configurations gives an assembly with a row of each name."""
    import asm_model as am
    try:
        obj = json.loads(text)
    except ValueError as ex:
        raise ChainError(f"{name} is not a part file: {ex}")
    a = am.Assembly()
    path = a.embed_part(name, "part", obj)
    comp = a.add_component(path, name, fixed=True)
    import asm_cfg_follow
    asm_cfg_follow.follow(a.cfg, [comp], lambda c: obj.get("cfg"), rows=True)           # the generator's assembly has the configurations of its input: a row for each (CFG-16; not an assembly the person builds, CFG-20)
    return a.to_json()


def source_from_text(text, name, origin):
    """origin "part": a part's JSON text (wrapped into an assembly); "assembly" / "truss" / "fence" / "chain": an assembly's JSON text with its parts inside it."""
    asm = wrap_part(text, name) if origin == "part" else text
    try:
        import asm_model as am
        am.Assembly.from_json(asm)
    except Exception as ex:                                                  # noqa: BLE001
        raise ChainError(f"{name} could not be read as an assembly: {ex}")
    return {"name": name, "origin": origin, "asm": asm, "from": digest(text)}


def source_from_file(path):
    name = os.path.splitext(os.path.basename(path))[0]
    low = path.lower()
    try:
        if low.endswith(".gpa"):
            import asm_embed
            text, _warns = asm_embed.self_contained_text(path)
            return source_from_text(text, name, "assembly")
        with open(path, encoding="utf-8") as f:
            return source_from_text(f.read(), name, "part")
    except ChainError:
        raise
    except Exception as ex:                                                  # noqa: BLE001
        raise ChainError(f"{os.path.basename(path)} could not be read: {ex}")


class Body:
    """A component of the input: its part's solid in the part's own coordinates, and where the assembly puts it."""

    def __init__(self, comp, doc, T):
        self.id, self.name, self.comp, self.doc = comp["id"], comp["name"], comp, doc
        self.solid = doc.solid
        self.T = np.array(T, float)
        self.R, self.t = self.T[:3, :3], self.T[:3, 3]
        self._mesh = None
        self._size = None
        self._face_ids = None
        self._edges = None
        self.color = None                 # the colour the assembly window gives this component (None: the program's part colour), 0..1 each
        self.opacity = 1.0                # the component's opacity times its part's

    def to_world(self, pts):
        return np.asarray(pts, float).reshape(-1, 3) @ self.R.T + self.t

    def mesh(self):
        """(V, F) in the assembly's frame, the triangles turned outwards (each face is checked against the normal the solid gives it)."""
        if self._mesh is not None:
            return self._mesh
        from build123d import Vector
        V, F, ids, off = [], [], [], 0
        tol = max(0.05, float(self.size()) / 400.0)                          # once per body: the bounding box of a solid is the slow part of the whole load
        for i, f in enumerate(self.solid.faces()):
            try:
                v, t = f.tessellate(tol, 0.35)
            except Exception:                                                # noqa: BLE001
                continue
            if not v or not t:
                continue
            P = np.array([[q.X, q.Y, q.Z] for q in v])
            T = np.array(t, dtype=np.int64)
            n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
            c = P[T].mean(1)
            k = int(np.argmax(np.linalg.norm(n, axis=1)))
            try:
                want = f.normal_at(Vector(*c[k]))
                if float(np.dot(n[k], [want.X, want.Y, want.Z])) < 0:
                    T = T[:, ::-1]
            except Exception:                                                # noqa: BLE001
                pass
            V.append(P)
            F.append(T + off)
            ids.append(np.full(len(T), i, np.int64))
            off += len(P)
        if not V:
            self._mesh = (np.zeros((0, 3)), np.zeros((0, 3), np.int64))
            self._face_ids = np.zeros(0, np.int64)
        else:
            self._mesh = (self.to_world(np.vstack(V)), np.vstack(F))
            self._face_ids = np.concatenate(ids)
        return self._mesh

    def face_ids(self):
        """The face of the solid each triangle of mesh() belongs to (what smooth shading needs)."""
        self.mesh()
        return self._face_ids

    def edges(self):
        """([polylines in the assembly's frame], [sharp?]) of the solid's edges, the lines the assembly window draws over its parts; ([], None) when they cannot be made.  The part's
        own edges are found once per solid (copies of a part share them) and moved to where this component is."""
        if self._edges is None:
            try:
                polys, sharp = _solid_edges(self.solid, self.doc)
                self._edges = ([self.to_world(q) for q in polys], sharp)
            except Exception:                                                # noqa: BLE001
                self._edges = ([], None)
        return self._edges

    def size(self):
        """The longest side of the solid's bounding box, measured once (the bounding box of a solid is the slow part of the whole load)."""
        if self._size is None:
            try:
                bb = self.solid.bounding_box()
                self._size = float(max(bb.size.X, bb.size.Y, bb.size.Z))
            except Exception:                                                # noqa: BLE001
                self._size = 100.0
        return self._size


_EDGE_CACHE = collections.OrderedDict()


def _solid_edges(solid, doc):
    """(polylines in the part's own coordinates, sharp flags in the same order) of a solid: what the assembly window draws as its lines.  Kept for the last few solids."""
    key = id(solid)
    with _CACHE_LOCK:
        hit = _EDGE_CACHE.get(key)
    if hit is not None and hit[0] is solid:
        return hit[1], hit[2]
    import motionlines
    polys = [np.asarray(q, float) for q in doc.edge_lines(solid)]
    try:
        sharp = motionlines.edge_sharpness(solid)
    except Exception:                                                        # noqa: BLE001
        sharp = None
    with _CACHE_LOCK:
        _EDGE_CACHE[key] = (solid, polys, sharp)                             # the solid is kept too, so that its id cannot be used by another
        while len(_EDGE_CACHE) > 80:
            _EDGE_CACHE.popitem(last=False)
    return polys, sharp


def solved_assembly(text):
    """The input assembly as the Scene has it (its parts wired in, patterns made, the mates solved) without making any solid but the ones a mate needs: (loader, assembly)."""
    import assembly                                                          # noqa: F401 - installs the loader's methods (part_doc, ...)
    import asm_model as am
    import asm_patterns
    import asm_sub
    L = asm_sub.Loader("chain-input", None, ())
    try:
        L.asm = am.Assembly.from_json(text)
        L.wire(L.asm)
        try:
            asm_patterns.rebuild_derived(L)
            L.asm.solve()
            asm_patterns.rebuild_derived(L)
        except am.MateError:
            pass
    except Exception as ex:                                                  # noqa: BLE001
        raise ChainError(f"the input assembly could not be loaded: {ex}")
    return L, L.asm


class Scene:
    """The input assembly loaded without a window: .bodies (visible components that have a solid), .errors (what could not be built)."""

    def __init__(self, text, cfg=None):
        import assembly                                                      # noqa: F401 - installs the loader's methods (part_doc, ...)
        import asm_model as am
        import asm_patterns
        import asm_sub
        L = asm_sub.Loader("chain-input", None, ())
        try:
            L.asm = am.Assembly.from_json(text)
            L.wire(L.asm)
            try:
                asm_patterns.rebuild_derived(L)
                L.asm.solve()
                asm_patterns.rebuild_derived(L)
            except am.MateError:
                pass
        except Exception as ex:                                              # noqa: BLE001
            raise ChainError(f"the input assembly could not be loaded: {ex}")
        self.L, self.asm = L, L.asm
        self.load_secs = 0.0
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
            b = Body(c, d, self.asm.T4(c))
            try:                                                             # what the assembly window does (base_color, opacity_of): the component's own, else the part's
                base = L.part_base(c)
                pd = base.display if base is not None else {}
                b.color = c.get("color") or pd.get("color")
                b.opacity = float(c.get("opacity", 1.0)) * float(pd.get("opacity", 1.0))
            except Exception:                                                # noqa: BLE001
                pass
            self.bodies.append(b)

    def prepare_meshes(self):
        """Make the mesh of every body now (what the window draws), so that drawing is quick; this is the other slow part of a load, and the part a thread does."""
        for b in self.bodies:
            b.mesh()
            b.edges()
        return self

    def body(self, cid):
        return next((b for b in self.bodies if b.id == cid), None)

    def bounds(self):
        lo, hi = np.full(3, 1e30), np.full(3, -1e30)
        for b in self.bodies:
            V, _F = b.mesh()
            if len(V):
                lo, hi = np.minimum(lo, V.min(0)), np.maximum(hi, V.max(0))
        return (lo, hi) if len(self.bodies) and lo[0] < 1e29 else (np.zeros(3), np.zeros(3))


def digest(text):
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------------------------------------------------------------------------ the loaded inputs (kept for the next time)
# Loading an input assembly (every part rebuilt, every face meshed) takes seconds for a big input, and the same input is loaded again and again: the window is opened again, a wire is
# refreshed, a second chain takes the same assembly.  The last few are kept, by the digest of the input text.  A Scene is never changed after it is made (the window only reads it), so
# windows can share one.
CACHE_SIZE = 3
_CACHE = collections.OrderedDict()
_CACHE_LOCK = threading.Lock()


def cached_scene(text):
    """The Scene kept for this input text, or None."""
    key = digest(text)
    with _CACHE_LOCK:
        sc = _CACHE.get(key)
        if sc is not None:
            _CACHE.move_to_end(key)
        return sc


def clear_cache():
    with _CACHE_LOCK:
        _CACHE.clear()


def warm():
    """Import what a load needs.  Called on the main thread before a load starts on another, so that nothing is imported on the thread."""
    import assembly                                                          # noqa: F401
    import asm_model                                                         # noqa: F401
    import asm_patterns                                                      # noqa: F401
    import asm_sub                                                           # noqa: F401
    import exchange                                                          # noqa: F401


def load_scene(text, cache=True):
    """The Scene of an input assembly with its meshes made, from the cache when this input was loaded before (ChainError when it cannot be loaded).  Safe on any thread."""
    sc = cached_scene(text) if cache else None
    if sc is not None:
        return sc
    t0 = time.time()
    sc = Scene(text).prepare_meshes()
    sc.load_secs = time.time() - t0
    if cache:
        with _CACHE_LOCK:
            _CACHE[digest(text)] = sc
            while len(_CACHE) > CACHE_SIZE:
                _CACHE.popitem(last=False)
    return sc


# ------------------------------------------------------------------------------------------------------------------------------------ what the project means
def link_params(p):
    """The link as numbers (mm): {"d", "li", "wi", "len", "wid", "stud", "style", "custom"}.  len and wid are the Length and Width of the centre of the wire, li and wi the opening (inner length and
    width = len - d, wid - d).  An empty Length or Width is the style's own (in wire diameters).  How far two links bend is not here: it comes from the wires."""
    L = p["link"]
    style = L.get("style", "standard")
    if style not in cs.STYLES:
        raise ChainError(f"unknown link style '{style}'")
    _lbl, li, wi, _bend, stud = cs.STYLES[style]
    d = _num(L.get("wire"), "the wire diameter", 5.0)
    if d <= 0:
        raise ChainError("the wire diameter must be more than zero")
    own_len, own_wid = str(L.get("len", "")).strip(), str(L.get("wid", "")).strip()
    if own_len:
        len_mm = _num(L.get("len"), "the Length", None)
    elif str(L.get("inner_len", "")).strip():                                   # a project dict made by hand with the opening (an old file is turned into len when it is opened)
        len_mm, own_len = _num(L.get("inner_len"), "the inner length", None) + d, "x"
    else:
        len_mm = (li + 1.0) * d
    if own_wid:
        wid_mm = _num(L.get("wid"), "the Width", None)
    elif str(L.get("inner_wid", "")).strip():
        wid_mm, own_wid = _num(L.get("inner_wid"), "the inner width", None) + d, "x"
    else:
        wid_mm = (wi + 1.0) * d
    li_mm, wi_mm = len_mm - d, wid_mm - d
    if wi_mm < d * (1.0 - 1e-9):
        raise ChainError("the Width of a link must be at least two wire diameters: the opening has to let the wire of the next link through")
    if li_mm < wi_mm + d:
        raise ChainError("the Length of a link must be at least its Width plus a wire diameter")
    return {"d": d, "li": li_mm, "wi": wi_mm, "len": len_mm, "wid": wid_mm, "stud": stud, "style": style, "custom": bool(own_len or own_wid)}


def straight_mm(lk):
    """The length of the straight sides of a link (mm), from link_params: the distance between the centres of the two curves at its ends."""
    r = (lk["wi"] + lk["d"]) / 2
    return max(lk["li"] - 2 * r + lk["d"], 0.0)


def _num(v, what, default=None):
    if v is None or (isinstance(v, str) and not v.strip()):
        if default is None:
            raise ChainError(f"{what} is empty")
        return float(default)
    try:
        return float(v)
    except (TypeError, ValueError):
        raise ChainError(f"{what}: '{v}' is not a number")


KEY_DEFAULT = {"turn": [0.0, 0.0], "roll": None, "pull": 1.0, "hold": "free"}
PITCH_FIT = 0.93                                   # the spacing of the links (in opening lengths) the count "as many as fit" works with


def keys_of(p):
    """One key link for each point of the path: {"turn": [heading, tilt] degrees, "roll": degrees or None, "pull": number, "hold": "free" | "lock"}; what is not given is automatic."""
    n = len(p["path"]["points"])
    ks = p["path"].get("keys") or []
    out = []
    for i in range(n):
        k = {"turn": list(KEY_DEFAULT["turn"]), "roll": None, "pull": 1.0, "hold": "free"}
        if i < len(ks) and isinstance(ks[i], dict):
            for a in k:
                if a in ks[i] and ks[i][a] is not None:
                    k[a] = list(ks[i][a]) if a == "turn" else ks[i][a]
        try:
            k["turn"] = [float(k["turn"][0]), float(k["turn"][1])]
            k["pull"] = float(k["pull"])
            k["roll"] = None if k["roll"] is None else float(k["roll"])
        except (TypeError, ValueError, IndexError):
            raise ChainError(f"key link {i + 1} has a turn, a roll or a pull that is not a number")
        k["hold"] = "lock" if k["hold"] == "lock" else "free"
        out.append(k)
    return out


def key_is_set(k):
    """True when the key link has anything of its own (a turn, a pull, a roll, a hold): the others are automatic."""
    return bool(k["turn"][0] or k["turn"][1] or abs(k["pull"] - 1.0) > 1e-9 or k["roll"] is not None or k["hold"] != "free")


def set_key(p, i, **kw):
    """Changes the key link i (turn, roll, pull, hold); the list of keys is kept as long as the points and dropped when every key is automatic again."""
    ks = keys_of(p)
    ks[i].update(kw)
    p["path"]["keys"] = ks
    if not any(key_is_set(k) for k in ks):
        p["path"].pop("keys", None)


def reset_key(p, i):
    set_key(p, i, turn=[0.0, 0.0], roll=None, pull=1.0, hold="free")


def add_point(p, pt, index=None):
    """A new key link at pt (after the last, or at index); the keys keep their points."""
    pts = p["path"]["points"]
    ks = keys_of(p) if p["path"].get("keys") else None
    i = len(pts) if index is None else index
    pts.insert(i, [float(v) for v in pt])
    if ks is not None:
        ks.insert(i, {"turn": [0.0, 0.0], "roll": None, "pull": 1.0, "hold": "free"})
        p["path"]["keys"] = ks


def remove_point(p, i):
    ks = keys_of(p) if p["path"].get("keys") else None
    del p["path"]["points"][i]
    if ks is not None:
        del ks[i]
        p["path"]["keys"] = ks
        if not any(key_is_set(k) for k in ks):
            p["path"].pop("keys", None)


def clear_points(p):
    p["path"]["points"] = []
    p["path"].pop("keys", None)


def _heading_tilt(a, heading, tilt):
    """The unit direction a turned by `heading` degrees about the vertical (counter-clockwise seen from above) and then `tilt` degrees up (negative: down)."""
    h, t = math.radians(heading), math.radians(tilt)
    c, s_ = math.cos(h), math.sin(h)
    v = np.array([c * a[0] - s_ * a[1], s_ * a[0] + c * a[1], a[2]])
    if abs(t) < 1e-12:
        return v
    w = np.cross([0.0, 0.0, 1.0], v)
    if np.linalg.norm(w) < 1e-9:
        w = np.array([1.0, 0.0, 0.0])
    w = w / np.linalg.norm(w)
    t = -t                                                                       # about w a positive angle tips the direction down
    return v * math.cos(t) + np.cross(w, v) * math.sin(t) + w * (w @ v) * (1 - math.cos(t))


def _clean_keys(p):
    """(points (K, 3), keys [K dicts]) with a point that lies on the one before it taken out (as path_polyline always did), and the chord-length parameter of the points."""
    pts = np.array(p["path"]["points"], float).reshape(-1, 3)
    ks = keys_of(p)
    keep = [0] + [i for i in range(1, len(pts)) if np.linalg.norm(pts[i] - pts[i - 1]) > 1e-6]
    return pts[keep], [ks[i] for i in keep]


def _tangents(pts):
    """(u, D): the chord-length parameter of the points (0..1) and the derivative of the smooth curve of path_polyline at each of them (per unit of u): what 'automatic' means for a key link."""
    from scipy.interpolate import splprep, splev
    d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    u = d / d[-1]
    tck, _u = splprep(pts.T, u=u, k=min(3, len(pts) - 1), s=0)
    return u, np.array(splev(u, tck, der=1)).T


def path_polyline(p, n=500):
    """The rough path as a dense polyline (n, 3) mm: straight pieces between the key links, or a smooth curve through them.  The smooth curve is the one cubic spline through the points; a key link
    with a turn or a pull of its own leaves its place the way it says (the others keep the direction the spline gives them), each piece between two key links is a cubic with a place and a
    direction at each end."""
    pts = np.array(p["path"]["points"], float).reshape(-1, 3)
    if len(pts) < 2:
        raise ChainError("the path needs at least two points")
    pts, ks = _clean_keys(p)
    if len(pts) < 2:
        raise ChainError("the path needs at least two different points")
    if p["path"].get("mode", "spline") == "line":
        return pts
    custom = any(key_is_set(k) and (k["turn"][0] or k["turn"][1] or abs(k["pull"] - 1.0) > 1e-9) for k in ks)
    if len(pts) == 2 and not custom:
        return pts
    from scipy.interpolate import splprep, splev
    if not custom:
        d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
        tck, _u = splprep(pts.T, u=d / d[-1], k=min(3, len(pts) - 1), s=0)
        return np.array(splev(np.linspace(0, 1, n), tck)).T
    u, D = _tangents(pts)
    M = np.zeros_like(D)
    for i, k in enumerate(ks):
        mag = float(np.linalg.norm(D[i]))
        a = D[i] / max(mag, 1e-12)
        a = _heading_tilt(a, k["turn"][0], k["turn"][1])
        M[i] = a * mag * max(k["pull"], 0.0)
    per = max(int(n / (len(pts) - 1)), 8)
    out = []
    for i in range(len(pts) - 1):
        h = u[i + 1] - u[i]
        t = np.linspace(0.0, 1.0, per, endpoint=(i == len(pts) - 2))[:, None]
        h00, h10, h01, h11 = 2 * t ** 3 - 3 * t ** 2 + 1, t ** 3 - 2 * t ** 2 + t, -2 * t ** 3 + 3 * t ** 2, t ** 3 - t ** 2
        out.append(h00 * pts[i] + h10 * h * M[i] + h01 * pts[i + 1] + h11 * h * M[i + 1])
    return np.vstack(out)


def key_directions(p):
    """(K, 3) the unit direction the chain runs through each key link (the path's own tangent there, with the key's turn)."""
    pts, ks = _clean_keys(p)
    if len(pts) < 2:
        return np.zeros((len(pts), 3))
    u, D = _tangents(pts) if p["path"].get("mode", "spline") != "line" else (None, None)
    out = []
    for i in range(len(pts)):
        if D is None:
            a = pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]
            a = a / max(np.linalg.norm(a), 1e-12)
        else:
            a = D[i] / max(np.linalg.norm(D[i]), 1e-12)
        out.append(_heading_tilt(a, ks[i]["turn"][0], ks[i]["turn"][1]) if D is not None else a)
    return np.array(out)


def link_count(p, poly=None, lk=None):
    c = p["count"]
    if c.get("mode") == "fixed":
        n = int(_num(c.get("n"), "the number of links", 30))
    else:
        lk = lk or link_params(p)
        poly = path_polyline(p) if poly is None else poly
        # the pins at the two ends of the path hold the centres of the curves of the outer ends, so the centres of the first and the last link lie half a straight length inside the path
        n = int(round(max(cs.path_length(poly) - straight_mm(lk), 0.0) / (PITCH_FIT * lk["li"]))) + 1
    if n < 3:
        raise ChainError("a chain needs at least 3 links")
    if n > 800:
        raise ChainError(f"{n} links is more than the solver is meant for (800): use a larger link or a shorter path")
    return n


def _share(total, weights):
    """total whole numbers, each at least 1, in proportion to the weights (largest remainder)."""
    w = np.maximum(np.asarray(weights, float), 1e-9)
    k = len(w)
    ideal = total * w / w.sum()
    cnt = np.maximum(np.floor(ideal).astype(int), 1)
    while cnt.sum() < total:
        cnt[int(np.argmax(ideal - cnt))] += 1
    while cnt.sum() > total:
        j = int(np.argmax(np.where(cnt > 1, cnt - ideal, -1e9)))
        if cnt[j] <= 1:
            break
        cnt[j] -= 1
    return cnt


def _anchors(p, pts, n):
    """{path point: link} for the held links in the middle of the chain that have a "centre" (where the path passes through that link) lying on a point of the path: the layout puts that
    link on that point, so that a pin or a lock a person moved is where the path goes.  Anchors that do not rise along the path are left out."""
    out = {}
    for pin in p.get("pins") or []:
        c, where = pin.get("centre"), pin.get("link", "start")
        if c is None or where in ("start", "end") or not len(pts):
            continue
        try:
            j = int(where)
            d = np.linalg.norm(pts - np.array([float(v) for v in c], float), axis=1)
        except (TypeError, ValueError):
            continue
        i = int(np.argmin(d))
        if 0 < j < n - 1 and 0 < i < len(pts) - 1 and d[i] < 1e-3:
            out[i] = j
    keep, last = {}, 0
    for i in sorted(out):
        if out[i] > last:
            keep[i], last = out[i], out[i]
    return keep


def path_layout(p, poly=None, lk=None, n=None):
    """Where the links start, with the key links as links of the chain: {"poly", "key_arc" (K: where each key link lies along the path, mm), "kn" (K: which link each key link is), "counts"
    (K-1: links between two key links), "x0" (n, 3) the centres of the links, "stretch" (K-1: the spacing of the links against the one the count works with, 0.0 = as many as fit),
    "bend" (K-1: the sharpest bend between neighbouring links of the stretch, degrees), "n"}.  Raises ChainError when there are more key links than links."""
    lk = lk or link_params(p)
    poly = path_polyline(p) if poly is None else poly
    pts, _ks = _clean_keys(p)
    n = link_count(p, poly, lk) if n is None else n
    arc = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(poly, axis=0), axis=1))]
    idx, prev = [], 0
    for i, q in enumerate(pts):                                                  # where each key link is on the polyline: the nearest sample, going forward
        lo = prev if i < len(pts) - 1 else len(poly) - 1
        hi = len(poly) if i < len(pts) - 1 else len(poly)
        j = lo + int(np.argmin(np.linalg.norm(poly[lo:hi] - q, axis=1)))
        idx.append(j)
        prev = j
    idx[0], idx[-1] = 0, len(poly) - 1
    K = len(pts)
    if n - 1 < K - 1:
        raise ChainError(f"the path has {K} key links but the chain only {n} links: a key link is a link, so there must be at least as many links")
    seg = np.array([arc[idx[i + 1]] - arc[idx[i]] for i in range(K - 1)])
    forced = [(0, 0)] + sorted(_anchors(p, np.array(pts, float).reshape(-1, 3), n).items()) + [(K - 1, n - 1)]
    counts = np.zeros(K - 1, int)
    for (i1, j1), (i2, j2) in zip(forced[:-1], forced[1:]):                          # between two held links (or an end) the links are shared out by the length of each stretch
        if j2 - j1 < i2 - i1:
            raise ChainError(f"a held link is too close to the next one: between link {j1 + 1} and link {j2 + 1} there are {i2 - i1} key points but only {j2 - j1} links")
        counts[i1:i2] = _share(j2 - j1, seg[i1:i2])
    x0 = []
    for i in range(K - 1):
        sub = poly[idx[i]:idx[i + 1] + 1]
        if len(sub) < 2:
            sub = np.array([pts[i], pts[i + 1]])
        pieces = cs.resample(sub, int(counts[i]) + 1)
        x0.append(pieces[:-1] if i < K - 2 else pieces)
    x0 = np.vstack(x0)
    kn = np.r_[0, np.cumsum(counts)].astype(int)
    for i in range(K):                                                            # a key link is where its key is
        x0[kn[i]] = pts[i]
    stretch = (seg / counts) / (PITCH_FIT * lk["li"]) - 1.0
    ch = cs.unit(np.diff(x0, axis=0))
    ang = np.degrees(np.arccos(np.clip((ch[1:] * ch[:-1]).sum(1), -1, 1))) if len(ch) > 1 else np.zeros(0)   # the bend at links 1 .. n-2
    bend = []
    for i in range(K - 1):
        a, b = max(kn[i], 1), min(kn[i + 1], n - 2)
        bend.append(float(ang[a - 1:b].max()) if b >= a else 0.0)
    return {"poly": poly, "key_arc": arc[idx], "kn": kn, "counts": counts, "x0": x0, "stretch": stretch, "bend": np.array(bend), "n": int(n)}


def joint_bends(x):
    """(n,) the bend at each link of a chain whose link centres are x, in degrees: the angle between the chord that comes into the link and the one that leaves it (0 at the two ends).
    The same angle the Bend column of the key table takes its largest value from."""
    x = np.asarray(x, float)
    out = np.zeros(len(x))
    if len(x) > 2:
        ch = cs.unit(np.diff(x, axis=0))
        out[1:-1] = np.degrees(np.arccos(np.clip((ch[1:] * ch[:-1]).sum(1), -1, 1)))
    return out


def bend_limits(lk):
    """(lo, hi) degrees: the bend between two neighbouring links the wires always allow, and the most they ever allow (it depends on which way the joint bends), for the link of lk with
    its neighbour turned 90 degrees (chain_solver.PairModel; the table of a new link takes a second or two, then it is kept)."""
    geo = cs.Geometry(lk["li"] / lk["d"], lk["wi"] / lk["d"], 0.0, lk["stud"])
    M = cs.pair_model(geo)
    j = int(np.argmin(np.abs(M.phis - 90.0)))
    lim = np.degrees(M.limit[:, j]) * cs.BEND_USE
    return float(lim.min()), float(lim.max())


def min_pitch(lk):
    """The closest two neighbouring links of this wire can sit (mm between their centres)."""
    return 2.0 * lk["d"]


def spacing_stats(p, lay=None, lk=None):
    """How far apart the links start: {"n", "mean", "min", "max" (mm between the centres of neighbours), "taut" (the spacing at which neighbours pull tight: the opening), "closest"}.  A spacing
    above taut is a gap: two links that do not reach each other."""
    lk = lk or link_params(p)
    lay = lay or path_layout(p, None, lk)
    ch = np.linalg.norm(np.diff(lay["x0"], axis=0), axis=1)
    return {"n": int(len(lay["x0"])), "mean": float(ch.mean()) if len(ch) else 0.0, "min": float(ch.min()) if len(ch) else 0.0, "max": float(ch.max()) if len(ch) else 0.0,
            "taut": float(lk["li"]), "closest": min_pitch(lk)}


def count_bounds(p, lk=None, poly=None):
    """(fewest, most) links a Fixed count may have on this path: fewer would leave gaps (the links could not reach), more would crowd them closer than the wire allows."""
    lk = lk or link_params(p)
    poly = path_polyline(p) if poly is None else poly
    L = cs.path_length(poly)
    lo = max(3, int(math.ceil(L / lk["li"] - 1e-9)) + 1)
    hi = min(800, int(math.floor(L / min_pitch(lk) + 1e-9)) + 1)
    return lo, max(lo, hi)


def held_links(p, n=None):
    """{link index: "pin" | "lock"} of the links the chain holds, for the chain as laid now (n links)."""
    n = link_count(p) if n is None else n
    return {int(h["k"]) % n: h["mode"] for h in pins_mm(p, n)}


def dir_to_ht(v):
    """(heading, tilt) in degrees of an undirected direction: the heading is turned into (-90, 90] (a line has no front), the tilt is the slope up (-90..90)."""
    v = np.asarray(v, float)
    v = v / max(float(np.linalg.norm(v)), 1e-12)
    if v[0] < -1e-12 or (abs(v[0]) <= 1e-12 and v[1] < 0):
        v = -v
    tilt = math.degrees(math.asin(max(-1.0, min(1.0, float(v[2])))))
    if math.hypot(v[0], v[1]) < 1e-9:
        return 0.0, (90.0 if v[2] > 0 else -90.0)
    return math.degrees(math.atan2(v[1], v[0])), tilt


def ht_to_dir(heading, tilt):
    """The unit direction with this heading (about the vertical, from +X) and tilt (up)."""
    h, t = math.radians(heading), math.radians(tilt)
    return np.array([math.cos(t) * math.cos(h), math.cos(t) * math.sin(h), math.sin(t)])


def pin_side(pin):
    """-1 for the end of the link that points to the start of the chain, +1 for the one that points to its finish: what a pin says, or (nothing said) the outer end of a first or last link."""
    side = pin.get("side")
    if side in ("start", "end"):
        return -1 if side == "start" else 1
    return 1 if pin.get("link") == "end" else -1


def pins_mm(p, n=None):
    """The held links as dicts {"k": link index (-1 is the last), "mode": "pin" | "lock", "side": -1 | 1, "P": point (3,), "axis": (3,) or None, "dir": (3,) or None}, mm.  "start" is link 0,
    "end" the last, a number a link of the chain.  A pin without a point is held at the start / end of the path; a lock needs its point."""
    pts = np.array(p["path"]["points"], float).reshape(-1, 3)
    out = []
    for i, pin in enumerate(p.get("pins") or []):
        where = pin.get("link", "start")
        idx = 0 if where == "start" else -1 if where == "end" else int(where)
        mode = "lock" if pin.get("hold") == "lock" else "pin"
        pt = pin.get("point")
        if pt is None:
            if mode == "lock":
                raise ChainError(f"lock {i + 1} holds link {where} but has no point")
            if not len(pts):
                raise ChainError("a pin has no point and the path has none either")
            pt = pts[0] if where == "start" else pts[-1] if where == "end" else None
            if pt is None:
                raise ChainError(f"pin {i + 1} holds link {where} but has no point")
        pt = np.array([_num(c, f"the point of pin {i + 1}") for c in pt], float)
        if n is not None and not (-n <= idx < n):
            raise ChainError(f"pin {i + 1} holds link {idx}, but the chain has {n}")
        ax = pin.get("axis")
        dr = pin.get("dir") if mode == "lock" else None
        out.append({"k": idx, "mode": mode, "side": pin_side(pin), "P": pt, "axis": None if not ax else np.array([_num(c, f"the peg of pin {i + 1}") for c in ax], float),
                    "dir": None if not dr else np.array([_num(c, f"the direction of lock {i + 1}") for c in dr], float)})
    if n is not None and any(k["hold"] == "lock" for k in keys_of(p)):          # a key link that is locked holds its link where the key puts it
        lay = path_layout(p, n=n)
        dirs = key_directions(p)
        for i, k in enumerate(keys_of(p)):
            if k["hold"] != "lock":
                continue
            pt, dr = np.array(p["path"]["points"][i], float), dirs[i]
            ax = None
            if k["roll"] is not None:                                             # the flat side of the link faces the way the roll says, from the side of the path that is up
                ax = flat_axis(dr, k["roll"])
            out.append({"k": int(lay["kn"][i]), "mode": "lock", "side": 1, "P": pt, "axis": ax, "dir": dr})
    seen = {}
    for h in out:
        if n is not None:
            k = h["k"] % n
            if k in seen:
                raise ChainError(f"link {k + 1} is held twice: one pin or lock on a link")
            seen[k] = True
    return out


def _roll_basis(dr):
    """(w, z): two unit vectors across the direction dr; w is the side of the path that is up (the way 'up' leans across dr), z = dr x w.  A roll of 0 puts the flat side along z."""
    up = np.array([0.0, 0.0, 1.0]) if abs(dr[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    w = np.cross(dr, np.cross(up, dr))
    w = w / max(np.linalg.norm(w), 1e-12)
    return w, np.cross(dr, w)


def flat_axis(dr, roll):
    """The unit vector the flat side of a link faces, for a link running in direction dr turned by `roll` degrees about it (right-handed about dr, from the side of the path that is up)."""
    w, z = _roll_basis(np.asarray(dr, float))
    r = math.radians(roll)
    return z * math.cos(r) - w * math.sin(r)


def roll_for(dr, ax):
    """The roll (degrees, -180 to 180) that makes the flat side of a link running in direction dr face ax: the other way round from flat_axis."""
    w, z = _roll_basis(np.asarray(dr, float))
    ax = np.asarray(ax, float)
    return math.degrees(math.atan2(-float(ax @ w), float(ax @ z)))


def auto_direction(p, i):
    """The unit direction the curve gives key link i by itself (no turn of its own), or None where a key link has no direction to turn (a straight-line path, fewer than two points)."""
    pts = np.array(p["path"]["points"], float).reshape(-1, 3)
    keep = [0] + [j for j in range(1, len(pts)) if np.linalg.norm(pts[j] - pts[j - 1]) > 1e-6]
    if i not in keep or len(keep) < 2 or p["path"].get("mode", "spline") == "line":
        return None
    _u, D = _tangents(pts[keep])
    a = D[keep.index(i)]
    n = float(np.linalg.norm(a))
    return None if n < 1e-12 else a / n


def turn_for(p, i, v):
    """[heading, tilt] in degrees that make key link i leave in the direction v (the inverse of the turn of key_directions): the heading is how far v is turned about the vertical from the
    automatic direction, the tilt how far it is up from it.  None when the key link has no direction to turn."""
    a = auto_direction(p, i)
    if a is None:
        return None
    v = np.asarray(v, float)
    v = v / max(float(np.linalg.norm(v)), 1e-12)
    el = lambda u: math.degrees(math.asin(max(-1.0, min(1.0, float(u[2])))))                 # noqa: E731
    cur = keys_of(p)[i]["turn"][0]
    if math.hypot(v[0], v[1]) < 1e-6 or math.hypot(a[0], a[1]) < 1e-6:                        # straight up or down: the heading does not mean anything
        h = cur
    else:
        h = (math.degrees(math.atan2(v[1], v[0]) - math.atan2(a[1], a[0])) + 180.0) % 360.0 - 180.0
    return [round(h, 4), round(max(-89.0, min(89.0, el(v) - el(a))), 4)]


def suggest_lock(p, k, res=None):
    """A lock for link k (0-based) that holds the link where it is: {"point", "dir", "axis"} in mm, from the result when there is one, else from the path (the link's place along it, its
    direction there, and the flat side that goes with the width the solver starts from)."""
    if res is not None and len(res["x"]) > k:
        A, W, Z = res["frames"]
        return {"point": [round(float(v), 3) for v in res["x"][k]], "dir": [round(float(v), 4) for v in A[k]], "axis": [round(float(v), 4) for v in Z[k]]}
    poly = path_polyline(p)
    n = link_count(p, poly)
    x = cs.resample(poly, n)
    A, _W, Z = cs.frames(x, cs.width_ref(x, (0.0, 0.0, 1.0)))
    k = max(0, min(int(k), n - 1))
    return {"point": [round(float(v), 3) for v in x[k]], "dir": [round(float(v), 4) for v in A[k]], "axis": [round(float(v), 4) for v in Z[k]]}


def obstacles(p, scene=None):
    """The obstacles of the project in mm: the floor, then the bodies of the input assembly (the ones not on the ignore list)."""
    C = p["contacts"]
    out = []
    mu = float(C.get("friction", 0.5))
    if C.get("floor", {}).get("on"):
        out.append(cs.Plane((0, 0, float(C["floor"].get("z", 0.0))), (0, 0, 1), mu, "floor"))
    if scene is not None and C.get("assembly", True):
        skip = set(C.get("ignore") or [])
        for b in scene.bodies:
            if b.id in skip:
                continue
            V, F = b.mesh()
            if len(F):
                out.append(cs.Mesh(V, F, mu, b.name))
    return out


def inputs_of(p):
    """The parts of the project the solution depends on, each as a short digest: when one changes the lock is out of date."""
    def canon(o):
        """Numbers as floats (a typed 90 and a stored 90.0 are the same chain), everything else as it is."""
        if isinstance(o, bool) or o is None or isinstance(o, str):
            return o
        if isinstance(o, (int, float, np.integer, np.floating)):
            return round(float(o), 6)
        if isinstance(o, dict):
            return {k: canon(v) for k, v in o.items()}
        if isinstance(o, (list, tuple, np.ndarray)):
            return [canon(v) for v in (o.tolist() if isinstance(o, np.ndarray) else o)]
        return o

    def h(o):
        return hashlib.sha1(json.dumps(canon(o), sort_keys=True).encode("utf-8")).hexdigest()[:12]
    src = p.get("source")
    return {"path": h(p["path"]), "link": h([p["link"], p["count"]]), "pins": h(p["pins"]), "contacts": h(p["contacts"]), "gravity": h(p.get("gravity")),
            "input": digest(src["asm"]) if src and src.get("asm") else "",
            "solver": h([True, p["solve"].get("alpha", 0.3)]) if (p.get("solve") or {}).get("free") else ""}


def signature(p):
    return hashlib.sha1(json.dumps(inputs_of(p), sort_keys=True).encode("utf-8")).hexdigest()[:16]


WHAT = {"path": "the path", "link": "the link or the number of links", "pins": "the pins", "contacts": "the contacts", "gravity": "gravity", "input": "the input assembly", "solver": "the orientation option of the solver"}


def status(p):
    """("none" | "locked" | "stale", text): whether the chain is locked, and when it is, whether what it was solved from has changed since."""
    lk = p.get("lock")
    if not lk:
        return "none", "Not locked: lock it when it looks right."
    now = inputs_of(p)
    changed = [WHAT[k] for k in now if lk.get("inputs", {}).get(k, "") != now[k]]
    if changed:
        return "stale", "Locked, but out of date: " + ", ".join(changed) + " changed since it was locked."
    if lk.get("settled") is False:
        return "locked", f"Locked while still moving ({float(lk.get('speed', 0.0)):.1f} mm/s)."
    return "locked", f"Locked: {lk['count']} links in place."


def problems_of(p):
    """What is missing before it can be solved: [] or a list of sentences."""
    out = []
    try:
        path_polyline(p)
    except ChainError as ex:
        out.append(str(ex))
    try:
        link_params(p)
    except ChainError as ex:
        out.append(str(ex))
    return out


# ------------------------------------------------------------------------------------------------------------------------------------ solve and lock
def prepare(p, scene=None):
    """Everything the solver needs, read from the project on the calling thread (the meshes of the input are made here): a job for run_job, which can then run on another thread."""
    poly = path_polyline(p)
    lk = link_params(p)
    n = link_count(p, poly, lk)
    lay = path_layout(p, poly, lk, n)
    return {"poly": poly, "lk": lk, "n": n, "x0": lay["x0"], "pins": pins_mm(p, n), "obs": obstacles(p, scene), "gravity": tuple(p.get("gravity", (0, 0, -1))), "S": dict(p.get("solve", {}))}


def run_job(job, progress=None, polish=True):
    """Hangs the chain of a prepare() job.  Returns chain_solver.hang's answer plus {"links": [{"pos", "rv"}], "count"}; raises ChainError when the input cannot be used."""
    lk, S = job["lk"], job["S"]
    try:
        res = cs.hang(job["poly"], lk["d"], lk["li"], lk["wi"], 0.0, job["n"], job["pins"], job["obs"], gravity=job["gravity"], steps=int(S.get("steps", 6000)),
                      seconds=float(S.get("seconds", 90.0)), polish=polish, progress=progress, stud=lk["stud"], start=job.get("x0"),
                      free=bool(S.get("free", False)), alpha=float(S.get("alpha", 0.3)))
    except cs.ChainError as ex:
        raise ChainError(str(ex))
    res["links"] = placements(res)
    res["count"] = job["n"]
    return res


def solve(p, scene=None, progress=None, polish=True):
    """prepare + run_job: hangs the chain of the project."""
    return run_job(prepare(p, scene), progress, polish)


def held_frames(p, x0, fr):
    """The frames (A, W, Z) of the start layout with every lock turned the way it says: its direction along the chain and, when it gives one, the way its flat side faces (a pin with a peg
    turns only its flat side: it holds no direction).  The other links keep
    the frames the path gives them (the solver settles them around the lock), so a turned lock shows in the picture as the link that is held turned.  fr is what chain_solver.frames gave."""
    A, W, Z = (np.array(v, float) for v in fr)
    try:
        held = pins_mm(p, len(x0))
    except ChainError:
        return A, W, Z
    for h in held:
        if h["dir"] is None and h["axis"] is None:
            continue
        k = int(h["k"]) % len(x0)
        a = A[k]
        if h["mode"] == "lock" and h["dir"] is not None and float(np.linalg.norm(h["dir"])) > 1e-9:
            a = h["dir"] / float(np.linalg.norm(h["dir"]))
        z = h["axis"] if h["axis"] is not None else Z[k]
        for cand in (z, Z[k], W[k], np.array([0.0, 0.0, 1.0]), np.array([1.0, 0.0, 0.0])):          # the flat side must be square to the direction: the first of these that is not along it
            q = np.asarray(cand, float) - float(np.asarray(cand, float) @ a) * a
            if float(np.linalg.norm(q)) > 1e-6:
                z = q / float(np.linalg.norm(q))
                break
        A[k], Z[k], W[k] = a, z, np.cross(z, a)
    return A, W, Z


def placements(res):
    """[{"pos": [x, y, z] mm, "rv": rotation vector}] of the links of a result (the link part lies along x with its width along y and its normal along z)."""
    import asm_model as am
    x = res["x"]
    A, W, Z = res["frames"]
    out = []
    for i in range(len(x)):
        R = np.stack([A[i], W[i], Z[i]], axis=1)
        out.append({"pos": [round(float(v), 4) for v in x[i]], "rv": [round(float(v), 7) for v in am.rotvec(R)]})
    return out


def check_summary(v):
    """The part of a verify() answer that is kept in the lock (plain numbers and words)."""
    keys = ("ok", "links", "clearance", "crossing_pairs", "bend", "turn_min", "turn_max", "pitch_min", "pitch_max", "pin_miss", "penetration", "settled", "residual", "steps")
    out = {k: (float(v[k]) if isinstance(v.get(k), (float, np.floating)) else (bool(v[k]) if isinstance(v.get(k), (bool, np.bool_)) else v[k])) for k in keys if k in v}
    out["problems"], out["warnings"] = list(v.get("problems", [])), list(v.get("warnings", []))
    return out


def lock(p, res, force=False):
    """Keeps the result in the project.  Refused (ChainError) when the checks say it is not good, unless force."""
    v = res["check"]
    if not v["ok"] and not force:
        raise ChainError("the chain has problems: " + "; ".join(v["problems"]) + " (lock it anyway to keep it as it is)")
    p["lock"] = {"sig": signature(p), "inputs": inputs_of(p), "links": res["links"], "check": check_summary(v), "count": len(res["links"]), "when": time.strftime("%Y-%m-%dT%H:%M:%S")}
    return p["lock"]


def unlock(p):
    p["lock"] = None


# ------------------------------------------------------------------------------------------------------------------------------------ the link part and the output
def link_solid(d, li, wi, stud=False):
    """The solid of one link: round wire swept round a stadium (x along the chain, y across, z the normal), centred at the origin."""
    from build123d import BuildLine, CenterArc, Circle, Cylinder, Line, Plane, sweep
    r = (wi + d) / 2
    s = max(li - 2 * r + d, 0.0)
    with BuildLine() as ln:
        Line((-s / 2, -r), (s / 2, -r))
        CenterArc((s / 2, 0), r, -90, 180)
        Line((s / 2, r), (-s / 2, r))
        CenterArc((-s / 2, 0), r, 90, 180)
    path = ln.wire()
    prof = Plane(origin=(-s / 2, -r, 0), x_dir=(0, 0, 1), z_dir=(1, 0, 0)) * Circle(d / 2)
    solid = sweep(prof, path)
    if stud:
        solid = solid + Cylinder(0.42 * d, 2 * r, rotation=(90, 0, 0))
    return solid


def link_part(p):
    """The part file (JSON object) of the link: one imported solid."""
    import exchange
    import pm_model as pm
    lk = link_params(p)
    doc = pm.Document()
    f = pm.new_feature("imported", brep=exchange.pack(link_solid(lk["d"], lk["li"], lk["wi"], lk["stud"])), source="link.step")
    doc.add(f)
    obj = json.loads(doc.to_json())
    return obj


def reference_of(p):
    """The id of the component the output locks the chain to, or None."""
    r = p.get("ref")
    return r.get("c") if isinstance(r, dict) and r.get("c") else None


def make_output(p, scene=None):
    """The output assembly (a JSON-able dict) and {what: why} for what is not in it.  The input as it is (unless the project asks for the chain only) plus one component for each locked link, all
    instances of ONE link part.  With a reference part the links are ONE rigid component, "Chain", locked to that part by one Lock mate: when a configuration of the input moves the part the
    chain moves with it, and it is switched off in the configurations where the part is.  (None, errors) when the chain is not locked."""
    import asm_model as am
    errors = {}
    lk = p.get("lock")
    if not lk or not lk.get("links"):
        return None, {"chain": "it is not locked yet: solve the chain and lock it"}
    src = p.get("source")
    chain_only = p["output"].get("chain_only") or not (src and src.get("asm"))
    asm = am.Assembly() if chain_only else am.Assembly.from_json(src["asm"])
    try:
        part = link_part(p)
    except Exception as ex:                                                  # noqa: BLE001
        return None, {"link": f"the link could not be made: {ex}"}
    ref = reference_of(p)
    rc = None
    if ref and chain_only:
        errors["reference"] = "not used: the chain alone has nothing to be locked to"
    elif ref:
        rc = asm.comp(ref)
        if rc is None:
            errors["reference"] = f"the reference part {(p.get('ref') or {}).get('name', ref)} is no longer in the input: the chain is placed where it was solved"
    holder = asm
    if rc is not None:                                                       # the links go in a sub-assembly of their own, placed where they were solved (its origin is the world's)
        holder = am.Assembly()
    path = holder.embed_part("Link", "part", part)
    for i, k in enumerate(lk["links"], 1):
        c = holder.add_component(path, f"Link {i}", pos=k["pos"], fixed=True)
        c["rv"] = list(map(float, k["rv"]))
    if rc is None:
        return json.loads(asm.to_json()), errors
    try:                                                                     # where the reference part is when the input is solved: the chain was solved against that
        _L, solved = solved_assembly(src["asm"]) if scene is None else (None, scene.asm)
        sr = solved.comp(ref)
        if sr is not None:
            rc["pos"], rc["rv"] = list(sr["pos"]), list(sr.get("rv") or [0.0, 0.0, 0.0])
    except ChainError:
        pass
    chain = asm.add_component(asm.embed_part("Chain", "assembly", json.loads(holder.to_json())), "Chain", pos=(0.0, 0.0, 0.0), fixed=False)
    mate = asm.add_mate("lock", [{"c": rc["id"], "k": "origin", "r": {}}, {"c": chain["id"], "k": "origin", "r": {}}])
    try:
        asm.prepare(mate)
    except am.MateError as ex:
        errors["reference"] = f"the chain could not be locked to {rc['name']}: {ex}"
        asm.mates.remove(mate)
        chain["fixed"] = True
        return json.loads(asm.to_json()), errors
    asm.cfg_capture()
    off = [n for n in asm.cfg["names"] if asm.cfg["cells"].get(n, {}).get(f"x:{rc['id']}")]
    if off:                                                                  # the reference part is switched off in these configurations: so is the chain, and the lock
        for key in (f"x:{chain['id']}", f"m:{mate['id']}"):
            asm.cfg["cols"].append(key)
            for n in asm.cfg["names"]:
                asm.cfg["cells"].setdefault(n, {})[key] = n in off
        errors["chain"] = f"switched off in {', '.join(off)}: the reference part {rc['name']} is switched off there"
        if rc.get("suppressed"):
            chain["suppressed"], mate["suppressed"] = True, True
    return json.loads(asm.to_json()), errors


def output_name(p):
    return (p.get("name") or "Chain").strip() or "Chain"


# ------------------------------------------------------------------------------------------------------------------------------------ the built-in example
def example_assembly():
    """The input of the built-in example: two posts and a round bar between them, as an assembly (parts kept inside it).  Lengths in mm; the posts' tops are at z = 0."""
    import json as _json
    import asm_model as am
    import exchange
    import pm_model as pm
    from build123d import Box, Cylinder, Pos

    def part(solid):
        d = pm.Document()
        d.add(pm.new_feature("imported", brep=exchange.pack(solid), source="x.step"))
        return _json.loads(d.to_json())
    a = am.Assembly()
    post = part(Pos(0, 0, -300) * Box(40, 40, 600))
    bar = part(Pos(0, 0, 0) * Cylinder(25, 260, rotation=(90, 0, 0)))
    for nm, x in (("Post 1", -260), ("Post 2", 260)):
        path = a.embed_part(nm, "part", post)
        a.add_component(path, nm, pos=(x, 0, 0), fixed=True)
    path = a.embed_part("Bar", "part", bar)
    a.add_component(path, "Bar", pos=(0, -30, -250), fixed=True)
    return a.to_json()


def example_project(name="Chain example"):
    """Two posts, a bar between them lower down, and a chain pinned to the tops of the posts that hangs over the bar: it shows the path, the pins, the contact with an assembly and the output."""
    p = new_project(name)
    p["source"] = source_from_text(example_assembly(), "Posts and bar", "assembly")
    p["path"] = {"mode": "spline", "points": [[-260, 0, 45], [-120, 0, -60], [0, -30, -230], [120, 0, -60], [260, 0, 45]]}
    p["pins"] = [{"link": "start", "point": [-260, 0, 45], "axis": None}, {"link": "end", "point": [260, 0, 45], "axis": None}]      # the centres of the curves of the outer ends, over the posts
    p["link"]["wire"] = 8.0
    p["count"] = {"mode": "fit", "n": 30}
    return p


# ------------------------------------------------------------------------------------------------------------------------------------ the picture of a link (for the windows)
_LM = {}


def link_triangles(d, li, wi, stud=False, nphi=10, n_arc=14, n_str=4):
    """(V, F) of a link as a tube round the stadium (x along the chain, y across, z the normal), centred at the origin: what the window draws.  The solids the output holds are link_solid()."""
    key = (round(d, 6), round(li, 6), round(wi, 6), bool(stud), nphi, n_arc, n_str)
    hit = _LM.get(key)
    if hit is not None:
        return hit
    r = (wi + d) / 2
    s = max(li - 2 * r + d, 0.0)
    pts = []
    for t in np.linspace(-np.pi / 2, np.pi / 2, n_arc, endpoint=False):
        pts.append((s / 2 + r * np.cos(t), r * np.sin(t)))
    for x in np.linspace(s / 2, -s / 2, n_str, endpoint=False):
        pts.append((x, r))
    for t in np.linspace(np.pi / 2, 3 * np.pi / 2, n_arc, endpoint=False):
        pts.append((-s / 2 + r * np.cos(t), r * np.sin(t)))
    for x in np.linspace(-s / 2, s / 2, n_str, endpoint=False):
        pts.append((x, -r))
    P = np.c_[np.array(pts), np.zeros(len(pts))]
    T = np.roll(P, -1, 0) - np.roll(P, 1, 0)
    T /= np.linalg.norm(T, axis=1)[:, None]
    N = np.c_[T[:, 1], -T[:, 0], np.zeros(len(P))]
    ph = np.linspace(0, 2 * np.pi, nphi, endpoint=False)
    nrm = np.cos(ph)[None, :, None] * N[:, None, :] + np.sin(ph)[None, :, None] * np.array([0, 0, 1.0])
    V = (P[:, None, :] + d / 2 * nrm).reshape(-1, 3)
    n = len(P)
    F = []
    for i in range(n):
        for j in range(nphi):
            a, b, c, e = (i % n) * nphi + j, ((i + 1) % n) * nphi + j, ((i + 1) % n) * nphi + (j + 1) % nphi, (i % n) * nphi + (j + 1) % nphi
            F += [(a, b, c), (a, c, e)]
    F = np.array(F, np.int64)
    if stud:
        m = 6
        Vs, Fs = [], []
        for y in np.linspace(-r, r, m):
            for q in ph:
                Vs.append((0.42 * d * np.cos(q), y, 0.42 * d * np.sin(q)))
        for i in range(m - 1):
            for j in range(nphi):
                a, b, c, e = i * nphi + j, (i + 1) * nphi + j, (i + 1) * nphi + (j + 1) % nphi, i * nphi + (j + 1) % nphi
                Fs += [(a, b, c), (a, c, e)]
        F = np.vstack([F, np.array(Fs, np.int64) + len(V)])
        V = np.vstack([V, np.array(Vs)])
    _LM[key] = (V, F)
    return V, F


def chain_mesh(p, links):
    """(V, F) of every link of `links` ([{"pos", "rv"}]) merged into one mesh, from the link of the project."""
    import asm_model as am
    lk = link_params(p)
    V0, F0 = link_triangles(lk["d"], lk["li"], lk["wi"], lk["stud"])
    Vs, Fs = [], []
    for i, k in enumerate(links):
        R = am.rodrigues(k["rv"])
        Vs.append(V0 @ R.T + np.array(k["pos"], float))
        Fs.append(F0 + i * len(V0))
    if not Vs:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    return np.vstack(Vs), np.vstack(Fs)
