"""
render_scene.py - from a part / assembly file to a render scene (no Qt windows here; used by render_studio.py).

  load_bodies(path, cfg=None)  [(name, solid, material name)] of a part (.gpd) or an assembly (.gpa; only the parts that are visible in it), in the configuration cfg ({"id", "name"}) (cfg_model.py)
  default_appearance(mat)      colour / roughness / metallic for a material name (material_look.py)
  Bodies                       the bodies list; .looks holds what the part's / component's Display tab sets (the link into Visualize)
  effective_look / set_override / clear_override / carry_looks   the look of a body: the part's look with what is set in Visualize laid over it
  mesh_of(solid)               (vertices, normals, triangles): per face, so edges stay sharp and curved faces are smooth
  new_project(bodies, source)  the starting render project (cameras, sun, floor, ...): a transparent background and no floor, so a picture is the part alone
  scene_for_render(proj, bodies, folder)   the scene dict that render_core.py reads (meshes written to folder as .npz), model turned so
                                           that the chosen "up" axis is Z
"""
import json
import math
import os

import numpy as np

import material_look as ml

# ---------------------------------------------------------------------------------------------- appearance
# The look of a body is: what its material gives (material_look.look_of), with what the part's Display tab and then the assembly's component set
# laid over it (the link), with what is set here in Visualize laid over that.  The project keeps all three apart, so "Update from original" can
# bring a changed part colour in without losing what was set here:
#   proj["source_look"][body]  the look from the part / assembly (material + Display tabs), every key
#   proj["look_over"][body]    only the keys set in Visualize
#   proj["appearance"][body]   the two together: what is drawn and rendered
LOOKS = ml.LOOKS
DEFAULT_LOOK = ml.DEFAULT_LOOK
LOOK_KEYS = ml.KEYS


def default_appearance(material_name):
    """colour / roughness / metallic that go with a material name."""
    return ml.look_of(material_name)


def effective_look(proj, name):
    """The look drawn for a body: the source look with what was set in Visualize over it."""
    src = (proj.get("source_look") or {}).get(name) or (proj.get("appearance") or {}).get(name) or ml.look_of("")
    return ml.combine(src, (proj.get("look_over") or {}).get(name))


def refresh_appearance(proj):
    """Works proj["appearance"] out again from the source looks and the overrides."""
    proj["appearance"] = {n: effective_look(proj, n) for n in (proj.get("source_look") or proj.get("appearance") or {})}


def set_override(proj, name, key, value):
    """Sets one key of a body's look in Visualize (colour: [r, g, b]; metallic / roughness: 0..1).  A value that is not valid is ignored."""
    v = ml.colour(value) if key == "color" else ml.number(value)
    if key not in LOOK_KEYS or v is None:
        return False
    proj.setdefault("look_over", {}).setdefault(name, {})[key] = v
    refresh_appearance(proj)
    return True


def clear_override(proj, name, key=None):
    """Back to the part's look: one key, or (key None) all of the body's."""
    o = (proj.get("look_over") or {}).get(name)
    if o:
        if key is None:
            o.clear()
        else:
            o.pop(key, None)
        if not o:
            proj["look_over"].pop(name, None)
    refresh_appearance(proj)


def overridden(proj, name):
    """The keys of a body's look that are set in Visualize, in the order colour, metallic, roughness."""
    o = (proj.get("look_over") or {}).get(name) or {}
    return [k for k in ("color", "metallic", "roughness") if k in o]


def legacy_overrides(appearance, bodies):
    """A project made before the link kept only the whole look of each body: what differs from the material's look counts as set in Visualize."""
    out = {}
    for n, _s, m in bodies:
        ap, base = (appearance or {}).get(n), ml.look_of(m)
        if not ap:
            continue
        d = {}
        for k in LOOK_KEYS:
            v = ap.get(k)
            if v is None:
                continue
            same = all(abs(float(x) - float(y)) < 1e-6 for x, y in zip(v, base[k])) if k == "color" else abs(float(v) - float(base[k])) < 1e-6
            if not same:
                d[k] = list(v) if k == "color" else float(v)
        if d:
            out[n] = d
    return out


def carry_looks(new, old, bodies):
    """The looks set in Visualize in project `old` carried into `new` (a fresh project round `bodies`): only bodies that are still there; the rest follows the part."""
    over = old.get("look_over")
    if over is None:
        over = legacy_overrides(old.get("appearance"), bodies)
    new["look_over"] = {n: dict(o) for n, o in over.items() if n in new.get("source_look", {}) and o}
    refresh_appearance(new)


# ---------------------------------------------------------------------------------------------- bodies
class Bodies(list):
    """[(name, solid, material name)] and, in .looks, {name: what the part's / component's Display tab sets} (only the keys that are set).
    .configs, .shown, .applied, .gone: the configurations of the model and the one these bodies are in (tag_configs)."""

    def __init__(self, items=(), looks=None):
        super().__init__(items)
        self.looks = dict(looks or {})
        self.configs, self.shown, self.applied, self.gone = [], None, None, None         # see tag_configs: the configurations of the model and which one these bodies are in


def bodies_from_widget(w, cfg=None):
    """Bodies of an open part or assembly tab (what is on screen, saved or not), in the configuration `cfg` ({"id", "name"}) when that is another than the tab's own: built from a copy,
    the tab is not touched."""
    import cfg_model
    if hasattr(w, "asm"):
        import asm_sub
        name = cfg_model.resolve(w.asm, cfg)
        L, a = (cfg_model.assembly_in(w, name) if name and name != w.asm.cfg["active"] else (w, w.asm))
        return tag_configs(Bodies([(n, sd, (m or {}).get("name", "")) for n, sd, m in asm_sub.bodies_of(L, a)], asm_sub.looks_of(L, a)), w.asm, cfg, name)
    name = cfg_model.resolve(w.doc, cfg)
    doc = cfg_model.part_in(w.doc, name) if name and name != w.doc.cfg["active"] else w.doc
    if getattr(doc, "solid", None) is None:
        return tag_configs(Bodies(), w.doc, cfg, name)
    nm = os.path.splitext(os.path.basename(w.path))[0] if getattr(w, "path", None) else "Part"
    return tag_configs(Bodies([(nm, doc.solid, (doc.material or {}).get("name", ""))], {nm: ml.explicit(doc.display)}), w.doc, cfg, name)


def tag_configs(bodies, model, spec, name):
    """What the Configuration box of Visualize needs, on the Bodies: .configs [(id, name)] of the model, .shown (the configuration the bodies are in), .applied ({"id", "name"} when the
    project's choice `spec` was found and put in, else None), .gone (the stored choice, when the model no longer has it)."""
    import cfg_model
    bodies.configs, active = cfg_model.configs(model)
    bodies.shown = name or active
    bodies.applied = cfg_model.spec_of(model, name) if name else None
    bodies.gone = spec if (spec and not name) else None
    return bodies


def load_bodies(path, cfg=None):
    """Bodies of the file.  Needs a QApplication (the assembly is opened without showing it).  cfg: {"id", "name"} of the configuration to show (found by its id, then its name); a
    configuration that is gone shows the model as saved (.gone says so)."""
    import cfg_model
    low = path.lower()
    if low.endswith(".gpa"):
        import assembly
        import asm_sub
        w = assembly.AssemblyWindow(path, shell=None)
        try:
            name = cfg_model.resolve(w.asm, cfg)
            if name and name != w.asm.cfg["active"]:
                w.asm.cfg_apply(name)
                w.doc_memo.clear()
                w.asm._cache.clear()
                w.solve_all()
            out = Bodies([(n, s, (m or {}).get("name", "")) for n, s, m in asm_sub.bodies_of(w, w.asm)], asm_sub.looks_of(w, w.asm))
            return tag_configs(out, w.asm, cfg, name)
        finally:
            w.deleteLater()
    import pm_model as pm
    with open(path, "r", encoding="utf-8") as fh:
        doc = pm.Document.from_json(fh.read())
    name = cfg_model.resolve(doc, cfg)
    if name and name != doc.cfg["active"]:
        doc.cfg_apply(name)
    doc.rebuild()
    if doc.solid is None:
        return tag_configs(Bodies(), doc, cfg, name)
    nm = os.path.splitext(os.path.basename(path))[0]
    return tag_configs(Bodies([(nm, doc.solid, doc.material.get("name", ""))], {nm: ml.explicit(doc.display)}), doc, cfg, name)


def mesh_of(solid, tol=None):
    """(v, n, f): vertices Nx3, unit normals Nx3, triangles Mx3.  Each face is meshed on its own so the edges between faces stay sharp;
    flat faces get their plane normal, curved faces smooth normals from their own triangles."""
    bb = solid.bounding_box()
    diag = math.sqrt(bb.size.X ** 2 + bb.size.Y ** 2 + bb.size.Z ** 2) or 1.0
    tol = tol or max(diag * 0.0006, 0.005)
    V, N, F = [], [], []
    base = 0
    for face in solid.faces():
        try:
            verts, tris = face.tessellate(tol, 0.15)
        except Exception:
            continue
        if not len(tris):
            continue
        v = np.array([[p.X, p.Y, p.Z] for p in verts], float)
        t = np.array(tris, int)
        fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])          # triangle normals (length = 2 x area)
        try:
            c = face.center()
            out = face.normal_at(c)
            out = np.array([out.X, out.Y, out.Z], float)
        except Exception:
            out = fn.sum(0)
        if face.geom_type.name == "PLANE":
            n = np.tile(out / (np.linalg.norm(out) or 1.0), (len(v), 1))
            flip = (fn @ out) < 0
        else:
            n = np.zeros_like(v)
            for k in range(3):
                np.add.at(n, t[:, k], fn)
            nl = np.linalg.norm(n, axis=1, keepdims=True)
            n = n / np.where(nl > 1e-12, nl, 1.0)
            # point the vertex normals out of the solid: compare with the surface normal at a sample vertex
            try:
                p0 = verts[len(verts) // 2]
                ref = face.normal_at(p0)
                ref = np.array([ref.X, ref.Y, ref.Z], float)
                if float(n[len(v) // 2] @ ref) < 0:
                    n = -n
            except Exception:
                pass
            flip = np.einsum("ij,ij->i", fn, n[t].sum(1)) < 0
        t = np.where(flip[:, None], t[:, ::-1], t)
        V.append(v)
        N.append(n)
        F.append(t + base)
        base += len(v)
    if not V:
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 3), int)
    return np.concatenate(V), np.concatenate(N), np.concatenate(F)


# ---------------------------------------------------------------------------------------------- the project
UP_AXES = {"+Z": 2, "-Z": 2, "+Y": 1, "-Y": 1, "+X": 0, "-X": 0}


def up_vector(name):
    v = np.zeros(3)
    v[UP_AXES[name]] = 1.0 if name[0] == "+" else -1.0
    return v


def rotation_to_z(name):
    """3x3 rotation that turns the chosen up axis into +Z."""
    def rx(a):
        c, s = math.cos(a), math.sin(a)
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], float)

    def ry(a):
        c, s = math.cos(a), math.sin(a)
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], float)
    return {"+Z": np.eye(3), "-Z": rx(math.pi), "+Y": rx(math.pi / 2), "-Y": rx(-math.pi / 2), "+X": ry(-math.pi / 2), "-X": ry(math.pi / 2)}[name]


def bounds_of(meshes):
    lo, hi = np.full(3, 1e30), np.full(3, -1e30)
    for v, _n, _f in meshes:
        if len(v):
            lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0))
    if not np.all(np.isfinite(lo)) or lo[0] > hi[0]:
        lo, hi = np.full(3, -50.0), np.full(3, 50.0)
    return lo, hi


def view_camera(lo, hi, direction, fov=35.0, name="Camera", up="+Z"):
    """A camera looking at the middle of the model from `direction` (given as if the up axis were Z: X right, -Y towards the viewer)."""
    R = rotation_to_z(up)
    direction = R.T @ np.array(direction, float)                 # into model coordinates
    cen = 0.5 * (lo + hi)
    diag = float(np.linalg.norm(hi - lo))
    d = np.array(direction, float)
    d /= np.linalg.norm(d)
    dist = 0.62 * diag / math.tan(math.radians(fov) / 2) + 0.2 * diag
    return {"name": name, "origin": [float(x) for x in cen + d * dist], "target": [float(x) for x in cen],
            "up": [float(x) for x in up_vector(up)], "fov": fov}


def camera_frame(origin, target, up_name="+Z"):
    """(forward, up, right) of a camera that looks from origin to target with a LEVEL horizon: `up` is the model's up direction made square to the line of sight.  Looking straight
    along the up direction there is no horizon, and the +Y of the Z-up frame is used instead (the way the Top view is drawn).  None when origin and target are the same point."""
    f = np.array(target, float) - np.array(origin, float)
    n = float(np.linalg.norm(f))
    if n < 1e-12:
        return None
    f = f / n
    for ref in (up_vector(up_name), rotation_to_z(up_name).T @ np.array([0.0, 1.0, 0.0])):
        u = ref - float(ref @ f) * f
        m = float(np.linalg.norm(u))
        if m > 1e-6:
            u = u / m
            return f, u, np.cross(f, u)
    return None


def camera_roll(c, up_name="+Z"):
    """The roll of camera dict `c` in degrees, -180..180: 0 = the horizon is level (the model's up direction points up in the picture), + = the camera is turned clockwise (seen
    from behind it), - anticlockwise.  Read from the camera's stored up vector."""
    fr = camera_frame(c["origin"], c["target"], up_name)
    if fr is None:
        return 0.0
    f, u, r = fr
    cu = np.array(c.get("up", [0, 0, 1]), float)
    cu = cu - float(cu @ f) * f
    if float(np.linalg.norm(cu)) < 1e-9:
        return 0.0
    return math.degrees(math.atan2(float(cu @ r), float(cu @ u)))


def set_camera_roll(c, deg, up_name="+Z"):
    """Turn camera dict `c` to the roll `deg` (see camera_roll) by writing its up vector."""
    fr = camera_frame(c["origin"], c["target"], up_name)
    if fr is None:
        return
    f, u, r = fr
    a = math.radians(float(deg))
    c["up"] = [float(x) for x in u * math.cos(a) + r * math.sin(a)]


PRESET_VIEWS = {"Iso": (1.0, -1.2, 0.8), "Front": (0.0, -1.0, 0.0), "Back": (0.0, 1.0, 0.0), "Right": (1.0, 0.0, 0.0), "Left": (-1.0, 0.0, 0.0),
                "Top": (0.0, -0.001, 1.0)}


def new_project(bodies, meshes, source=""):
    lo, hi = bounds_of(meshes)
    diag = float(np.linalg.norm(hi - lo))
    cen = 0.5 * (lo + hi)
    iso = view_camera(lo, hi, PRESET_VIEWS["Iso"], name="Iso")
    iso["pic"] = True                                      # "pic": a picture is taken of this camera when Render is pressed (Render items)
    looks = getattr(bodies, "looks", {})
    src_look = {n: ml.resolve(m, looks.get(n)) for n, _s, m in bodies}
    return {
        "version": 1, "source": source, "up": "+Z",
        "source_look": src_look, "look_over": {}, "appearance": {n: dict(v) for n, v in src_look.items()},
        "cameras": [iso, dict(view_camera(lo, hi, PRESET_VIEWS["Front"], name="Front"), pic=False)],
        "sun": {"on": True, "shadows": True, "date": "2026-06-21", "time": "16:00", "tz": -7.0, "lat": 33.415, "lon": -111.832, "north": 0.0,
                "turbidity": 3.0, "intensity": 1.0},
        "ambient": 0.0,
        "spot": {"on": False, "pos": [float(cen[0] + diag), float(cen[1] - diag), float(hi[2] + diag)], "target": [float(x) for x in cen],
                 "power": 50.0, "cone": 35.0, "color": [1.0, 1.0, 1.0]},
        "floor": {"on": False, "z": float(lo[2]), "color": [0.62, 0.62, 0.62], "roughness": 0.8},
        "render": {"width": 1280, "height": 720, "spp": 128, "exposure": 0.5, "max_depth": 8, "background": "transparent", "bg_color": [1.0, 1.0, 1.0],
                   "denoise": False, "fireflies": True, "video_format": "prores"},
        "output": {"folder": "", "name": "render"},
        "anim": {"curved": True, "ease": False, "seconds": 10.0, "fps": 30},
    }


def save_project(proj, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(proj, fh, indent=1)


def load_project(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


# ---------------------------------------------------------------------------------------------- the scene for render_core
def scene_for_render(proj, bodies, meshes, folder, overrides=None):
    """Turns the model so that the chosen up axis is Z (the sun and the sky need Z up), writes the meshes, returns the scene dict."""
    os.makedirs(folder, exist_ok=True)
    R = rotation_to_z(proj.get("up", "+Z"))
    up = up_vector(proj.get("up", "+Z"))
    pt = lambda p: [float(x) for x in R @ np.array(p, float)]
    sc = {"bodies": [], "cameras": []}
    for i, ((name, _s, _m), (v, n, f)) in enumerate(zip(bodies, meshes)):
        if not len(v):
            continue
        p = os.path.join(folder, f"body{i}.npz")
        np.savez(p, v=(v @ R.T).astype(np.float32), n=(n @ R.T).astype(np.float32), f=f.astype(np.int32))
        ap = proj["appearance"].get(name) or default_appearance("")
        sc["bodies"].append({"name": name, "mesh": p, "color": ap["color"], "roughness": ap["roughness"], "metallic": ap["metallic"]})
    for c in proj["cameras"]:
        sc["cameras"].append({"name": c["name"], "origin": pt(c["origin"]), "target": pt(c["target"]), "up": pt(c.get("up", [0, 0, 1])), "fov": c["fov"]})
    sc["sun"] = dict(proj["sun"])
    sc["ambient"] = proj.get("ambient", 0.0)
    sp = dict(proj["spot"])
    sp["pos"], sp["target"] = pt(sp["pos"]), pt(sp["target"])
    sc["spot"] = sp
    fl = dict(proj["floor"])
    fl["z"] = float(fl["z"]) * (1.0 if proj.get("up", "+Z")[0] == "+" else -1.0) if proj.get("up", "+Z")[1] != "Z" or True else fl["z"]
    # the floor height is measured along the chosen up axis (in model coordinates): after the turn it is the new Z of that plane
    fl["z"] = float(np.dot(R @ (up * float(proj["floor"]["z"])), [0, 0, 1]))
    sc["floor"] = fl
    sc["render"] = dict(proj["render"])
    if overrides:
        sc["render"].update(overrides)
    return sc


# ---------------------------------------------------------------------------------------------- the camera path of a video
def _catmull(P, s):
    """Point at parameter s (0 .. len(P)-1) of the uniform Catmull-Rom curve through the points P (passes through every point; the ends are
    continued by mirroring so they have no kink).  P is K x D."""
    P = np.asarray(P, float)
    K = len(P)
    if K == 1:
        return P[0]
    i = int(min(max(math.floor(s), 0), K - 2))
    t = s - i
    p1, p2 = P[i], P[i + 1]
    p0 = P[i - 1] if i > 0 else 2 * P[0] - P[1]
    p3 = P[i + 2] if i + 2 < K else 2 * P[K - 1] - P[K - 2]
    return 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3)


def _linear(P, s):
    P = np.asarray(P, float)
    K = len(P)
    i = int(min(max(math.floor(s), 0), K - 2))
    t = s - i
    return P[i] * (1 - t) + P[i + 1] * t


def path_cameras(cams, n_frames, curved=True, ease=False, name="frame", up_name="+Z"):
    """The cameras of a video: `cams` = the checked cameras in their order (>= 2).  Position, the point looked at and the field of view
    move along a smooth curve through them (Curved; with 3 cameras it passes exactly through the middle one) or along straight pieces
    (Straight); so does the roll (camera_roll), which turns the short way from one camera's to the next.  Constant speed along the path (Ease: starts and stops
    gently).  Returns n_frames camera dicts."""
    if len(cams) < 2:
        raise ValueError("Tick at least two cameras for the animation.")
    O = np.array([c["origin"] for c in cams], float)
    T = np.array([c["target"] for c in cams], float)
    F = np.array([[c["fov"]] for c in cams], float)
    R = np.degrees(np.unwrap(np.radians([camera_roll(c, up_name) for c in cams])))[:, None]        # the rolls, 350 -> 10 degrees is a turn of 20
    K = len(cams)
    f = _catmull if (curved and K > 2) else _linear
    dense = np.linspace(0, K - 1, 2000)
    po = np.array([f(O, s) for s in dense])
    pt = np.array([f(T, s) for s in dense])
    length = np.linalg.norm(np.diff(po, axis=0), axis=1) + 1e-3 * np.linalg.norm(np.diff(pt, axis=0), axis=1)
    if length.sum() < 1e-9:
        length = np.ones(len(dense) - 1)                      # a path that only changes the field of view: constant in parameter
    arc = np.concatenate([[0], np.cumsum(length)])
    arc /= arc[-1]
    out = []
    for i in range(n_frames):
        u = i / max(1, n_frames - 1)
        if ease:
            u = u * u * (3 - 2 * u)
        s = float(np.interp(u, arc, dense))
        fr = {"name": f"{name}_{i:05d}", "origin": [float(x) for x in f(O, s)], "target": [float(x) for x in f(T, s)],
              "up": [0.0, 0.0, 1.0], "fov": float(max(2.0, min(150.0, f(F, s)[0])))}
        set_camera_roll(fr, float(f(R, s)[0]), up_name)
        out.append(fr)
    return out


def path_polyline(cams, curved=True, n=120):
    """Points (n x 3) of the camera position path, for drawing it in the 3D view."""
    O = np.array([c["origin"] for c in cams], float)
    K = len(O)
    f = _catmull if (curved and K > 2) else _linear
    return np.array([f(O, s) for s in np.linspace(0, K - 1, n)])


# ---------------------------------------------------------------------------------------------- settings files (text)
SETTINGS_KIND = "gpd-render-settings"
CAMERAS_KIND = "gpd-render-cameras"
GENERAL_KEYS = ("sun", "ambient", "spot", "floor", "render", "anim")


def export_settings(proj):
    """The general settings as a dict (sun, sky, spot, floor, picture and quality, animation).  No bodies' looks and no cameras: those are
    different for every model (cameras have their own file)."""
    d = {k: copy_json(proj[k]) for k in GENERAL_KEYS if k in proj}
    d["kind"] = SETTINGS_KIND
    d["version"] = 1
    return d


def import_settings(proj, d):
    if d.get("kind") != SETTINGS_KIND:
        raise ValueError("this is not a Visualize settings file")
    for k in GENERAL_KEYS:
        if k in d and isinstance(d[k], dict):
            proj[k] = {**proj.get(k, {}), **copy_json(d[k])}
        elif k in d:
            proj[k] = d[k]


def export_cameras(proj):
    return {"kind": CAMERAS_KIND, "version": 1, "cameras": copy_json(proj["cameras"])}


def import_cameras(d):
    if d.get("kind") != CAMERAS_KIND:
        raise ValueError("this is not a Visualize cameras file")
    return copy_json(d["cameras"])


def copy_json(x):
    return json.loads(json.dumps(x))
