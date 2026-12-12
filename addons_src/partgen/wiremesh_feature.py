"""wiremesh_feature.py - the Wire mesh of the Part Generator as a feature of the Part window: what it stores, how its picks become an area, how it is drawn
and how a click in the view fills a pick.  The geometry itself (lattice, cutting, picture) is wiremesh.py.

The feature is a "partgen" feature with gen = "Wire mesh".  Besides the usual params (pattern, mesh, wire, angle, twists, src, offset, side) it keeps
    f["pick"] = {"plane": spec or None, "bnd": [spec, ...]}
where a spec is a reference that survives a rebuild, the same kind the reference planes use (pm_model.Document.spec_entity): {"k": "base", "n": "Front"},
{"k": "ref", "id": ...}, {"k": "face", "r": ...}, {"k": "edge", "r": ...}.

It adds nothing to the solid: the wires are kept as data in doc.ext_out[feature id] (not as hundreds of solids) and drawn from that.
"""
import hashlib

import numpy as np

import partgen
import wiremesh as W

KIND = "Wire mesh"
CACHE = {}                                   # inputs -> the finished mesh (a rebuild runs every feature, so an unchanged mesh must not be made again)
MESH_COL = (0.74, 0.78, 0.84)
ADD_COL = (0.20, 0.45, 0.95)
PICK_COL = (1.0, 0.45, 0.0)
REGION_COL = (0.05, 0.62, 0.58)


def is_mesh(f):
    return f is not None and f.get("kind") == "partgen" and f.get("gen") == KIND


def new_picks():
    return {"plane": None, "bnd": []}


def picks_of(f):
    pk = f.setdefault("pick", new_picks())
    pk.setdefault("plane", None)
    pk.setdefault("bnd", [])
    return pk


# ------------------------------------------------------------------------------------------- picks -> geometry
def _edge_pts(e):
    import settings
    return np.array([tuple(p) for p in settings.edge_points(e)], float).reshape(-1, 3)


def _face_polylines(face, outer_only=False):
    """The boundary edges of a face as (K, 3) polylines (outer wire first)."""
    wires = [face.outer_wire()] + ([] if outer_only else list(face.inner_wires()))
    return [_edge_pts(e) for w in wires for e in w.edges()]


def find_face(doc, r, solid):
    """The face a pick refers to (flat faces by their plane and place, others by their kind and where their middle is)."""
    from pm_model import ModelError
    g = r.get("g", "PLANE")
    if g == "PLANE":
        return doc.resolve_face(r, solid)
    c0, best, sc = np.array(r["c"], float), None, 1e18
    for fc in solid.faces():
        if fc.geom_type.name != g:
            continue
        c = fc.center()
        s = float(np.linalg.norm(np.array([c.X, c.Y, c.Z]) - c0))
        if s < sc:
            best, sc = fc, s
    if best is None:
        raise ModelError("a face it refers to no longer exists")
    return best


def _wire_polylines(wire):
    return [_edge_pts(e) for e in wire.edges()]


def _centre_of_face(face, fr):
    """([(a, b, width)], [closed middle line]) in uv for a picked tube face: the middle line of a flat face lying along the plane (the long way through
    the middle), of a round face (its axis), or - when the flat face is a RING, the top of a welded frame - the middle line all round it."""
    from pm_model import ModelError
    g = face.geom_type.name
    if g == "PLANE":
        n = face.normal_at()
        if abs(float(np.array([n.X, n.Y, n.Z]) @ fr.n)) < 0.5:
            raise ModelError("a tube is picked by its flat face that lies along the plane (or by its round face): this face stands across the plane")
        holes = list(face.inner_wires())
        if holes:
            outer = W.region_from_polylines([fr.uv(p) for p in _wire_polylines(face.outer_wire())])[0][0]
            return [], [W.ring_midline(outer, W.region_from_polylines([fr.uv(p) for p in _wire_polylines(h)])[0][0]) for h in holes]
        pts = np.concatenate([fr.uv(p) for p in _wire_polylines(face.outer_wire())])
        return [W.face_centreline(pts)], []
    if g == "CYLINDER":
        import asm_model as am
        ent = am.face_entity(face)
        p, d = np.asarray(ent["p"], float), np.asarray(ent["d"], float)
        if abs(float(d @ fr.n)) > 0.9:
            raise ModelError("a tube that points straight at the plane has no middle line on it")
        pts = np.concatenate(_face_polylines(face, True))
        s = (pts - p) @ d
        return [(fr.uv(p + d * s.min())[0], fr.uv(p + d * s.max())[0], 2.0 * float(ent["r"]))], []
    raise ModelError("a tube is picked by a flat face or a round (cylindrical) face")


def boundary_region(doc, f, solid, fr):
    """The area the picks enclose (before the offset): a region in the uv of the plane."""
    from pm_model import ModelError
    src = (f.get("params") or {}).get("src", "outline")
    polys, lines, loops = [], [], []
    try:
        for spec in picks_of(f)["bnd"]:
            k, r = spec["k"], spec.get("r") or {}
            if src == "outline":
                if k == "edge":
                    polys.append(fr.uv(_edge_pts(doc.resolve_edge(r, solid))))
                elif k == "face":
                    face = find_face(doc, r, solid)
                    if face.geom_type.name != "PLANE":
                        raise ModelError("an outline is taken from a flat face")
                    polys += [fr.uv(p) for p in _face_polylines(face)]
                else:
                    raise ModelError("the boundary is made of edges and flat faces")
            else:
                if k != "face":
                    raise ModelError("tubes are picked by a face of each")
                ln, lp = _centre_of_face(find_face(doc, r, solid), fr)
                lines += ln
                loops += lp
        return W.region_from_polylines(polys) if src == "outline" else W.region_from_centrelines(lines, loops=loops)
    except W.MeshError as ex:
        raise ModelError(str(ex))


def _key(fr, bnd, v, density):
    h = hashlib.md5()
    h.update(repr(fr.key()).encode())
    for o, hs in bnd:
        for r in [o] + list(hs):
            h.update(np.round(np.ascontiguousarray(r), 5).tobytes())
        h.update(b"|")
    h.update(repr(sorted((k, v[k]) for k in v if k != "detail") + [density]).encode())
    return h.hexdigest()


def build(doc, f, solid):
    """Run the feature: the solid is returned as it was; the mesh goes to doc.ext_out[f["id"]]."""
    from pm_model import ModelError
    v = partgen.numbers(KIND, f.get("params") or {}, doc.num)
    out = {"kind": KIND}
    doc.ext_out[f["id"]] = out
    pk = picks_of(f)
    if not pk["plane"] or not pk["bnd"]:
        out["waiting"] = True
        return solid
    ent = doc.spec_entity(pk["plane"], solid)
    if ent.get("t") != "plane":
        raise ModelError("the first pick must be a plane or a flat face")
    fr = W.Frame(ent["p"], ent["n"], ent.get("x"))
    bnd = boundary_region(doc, f, solid, fr)
    dist = abs(v["offset"])
    try:
        region = W.offset_region(bnd, dist, (v["side"] == "out") != (v["offset"] < 0)) if dist > 0 else bnd
    except W.MeshError as ex:
        raise ModelError(str(ex))
    density = float((doc.material or {}).get("density", 7850.0))
    key = _key(fr, region, v, density)
    res = CACHE.get(key)
    if res is None:
        try:
            res = W.make(fr, region, v["pattern"], v["mesh"], v["wire"], v["angle"], v["twists"], density)
        except W.MeshError as ex:
            raise ModelError(str(ex))
        CACHE[key] = res
        while len(CACHE) > 8:
            CACHE.pop(next(iter(CACHE)))
    out.update(frame=fr, bnd=bnd, region=region, mesh=res)
    return solid


def stats(doc, f):
    """The numbers of the built mesh, or None."""
    out = getattr(doc, "ext_out", {}).get(f["id"])
    return out["mesh"]["stats"] if out and "mesh" in out else None


# ------------------------------------------------------------------------------------------- picking in the view
def editing(win):
    """The wire mesh whose panel is open and which is waiting for a click (state in win.pg), or None."""
    st = getattr(win, "pg", None)
    if not isinstance(st, dict) or not st.get("slot"):
        return None
    f = win.doc.feature(st.get("fid")) if st.get("fid") else None
    if not is_mesh(f) or win.sel != f["id"] or win.left.currentIndex() != 1:
        return None
    return f


def _flat_or_cyl(doc, face):
    g = face.geom_type.name
    if g == "PLANE":
        return {"k": "face", "r": doc.face_ref(face)}
    c = face.center()
    return {"k": "face", "r": {"c": [c.X, c.Y, c.Z], "g": g}}


def pick(win, x, y):
    """A click in the view while the Plane or Boundary box of the panel is waiting.  True when the click was used."""
    import viewpick
    f = editing(win)
    if f is None:
        return False
    d, st = win.doc, win.pg
    pk = picks_of(f)
    solid = win.shown_solid()
    src = (f.get("params") or {}).get("src", "outline")
    spec = None
    if st["slot"] == "bnd" and src == "outline" and solid is not None:
        ei = win.pick_edge(x, y)
        if ei is not None and win.pick_solid() is not None:
            spec = {"k": "edge", "r": d.edge_ref(win.pick_solid().edges()[ei])}
    if spec is None:
        r = win.surface_at(x, y)
        if r is None:
            return True
        pos, actor, cid = r
        is_part = win.actor_part is not None and viewpick.same_actor(win.actor_part, actor)
        if st["slot"] == "plane" and not is_part:
            for nm, a in win.actor_planes.items():
                if viewpick.same_actor(a, actor):
                    spec = {"k": "base", "n": nm}
            for fid, a in getattr(win, "actor_refs", {}).items():
                g = d.feature(fid)
                if viewpick.same_actor(a, actor) and g is not None and g["kind"] == "refplane":
                    spec = {"k": "ref", "id": fid, "kind": "plane"}
        elif is_part and solid is not None:
            face = solid.faces()[int(win.view_cells.cell_data["face"][cid])]
            if st["slot"] == "plane":
                if face.geom_type.name != "PLANE":
                    win.say("That face is curved - the plane must be a flat face, or a plane.")
                    return True
                spec = {"k": "face", "r": d.face_ref(face)}
            elif src == "outline" and face.geom_type.name != "PLANE":
                win.say("An outline is taken from a flat face or from edges.")
                return True
            elif src == "centre" and face.geom_type.name not in ("PLANE", "CYLINDER"):
                win.say("Pick a tube by a flat face of it, by its round face, or pick the top of a frame.")
                return True
            else:
                spec = _flat_or_cyl(d, face)
    if spec is None:
        win.say("Click a flat face of the part, or a plane." if st["slot"] == "plane" else "Click an edge or a face of the part.")
        return True
    win.snapshot()
    if st["slot"] == "plane":
        pk["plane"] = spec
        st["slot"] = "bnd" if not pk["bnd"] else None
        win.say("Plane picked." + ("  Now pick the boundary." if not pk["bnd"] else ""))
    else:
        pk["bnd"] = [q for q in pk["bnd"] if q != spec] if spec in pk["bnd"] else pk["bnd"] + [spec]
        win.say(f"{len(pk['bnd'])} picked.  Click one again to remove it; click the other box to change the plane.")
    win.update_all()
    return True


def pick_tree(win, kind, key):
    """A click on a plane (or a reference plane) in the small tree while the Plane box waits for a pick."""
    f = editing(win)
    if f is None or win.pg["slot"] != "plane":
        return False
    if kind == "plane":
        spec = {"k": "base", "n": key}
    elif kind == "feature" and (win.doc.feature(key) or {}).get("kind") == "refplane":
        spec = {"k": "ref", "id": key, "kind": "plane"}
    else:
        return False
    pk = picks_of(f)
    win.snapshot()
    pk["plane"] = spec
    win.pg["slot"] = "bnd" if not pk["bnd"] else None
    win.say("Plane picked." + ("  Now pick the boundary." if not pk["bnd"] else ""))
    win.update_all()
    return True


# ------------------------------------------------------------------------------------------- drawing
def _face_cells(win, spec, solid):
    """The cells of the view's mesh that belong to the face a pick refers to."""
    r = spec["r"]
    faces = solid.faces()
    c0 = np.array(r["c"], float)
    g = r.get("g", "PLANE")
    best = min(range(len(faces)), key=lambda i: float(np.linalg.norm(np.array(tuple(faces[i].center())) - c0)) if faces[i].geom_type.name == g else 1e18)
    return np.where(np.array(win.view_cells.cell_data["face"]) == best)[0]


def picture(res, fr, full):
    key = (bool(full), fr.key())
    pics = res.setdefault("_pic", {})
    if key not in pics:
        pics[key] = W.picture(res, fr, full)
    return pics[key]


def draw(win, pl, pv):
    """The wire meshes of the part (blue while the feature is being made, as for an added body), the picks and the area of the one being edited."""
    d = win.doc
    ext = getattr(d, "ext_out", {})
    for f in d.features:
        if not is_mesh(f):
            continue
        out = ext.get(f["id"])
        if not out or "mesh" not in out:
            continue
        try:
            full = str((f.get("params") or {}).get("detail", "no")) == "yes"
            V, F = picture(out["mesh"], out["frame"], full)
            if not len(V):
                continue
            m = pv.PolyData(V, np.hstack([np.full((len(F), 1), 3), F]).ravel())
            making = win.preview_feature() is f
            pl.add_mesh(m, color=ADD_COL if making else MESH_COL, smooth_shading=False, pickable=False, reset_camera=False,
                        ambient=0.35, diffuse=0.75, specular=0.3, specular_power=25)
        except Exception:
            pass
    f = d.feature(win.sel) if win.sel else None
    if not is_mesh(f) or win.left.currentIndex() != 1 or win.ed is not None and win.ed.active:
        return
    solid = win.shown_solid()
    if solid is not None and win.view_cells is not None:
        from part_refgeo import add_face_highlight
        pk = picks_of(f)
        for s in ([pk["plane"]] if pk["plane"] else []) + list(pk["bnd"]):
            try:
                if s["k"] == "face":
                    cs = _face_cells(win, s, solid)
                    if len(cs):
                        add_face_highlight(pl, win.view_cells.extract_cells(cs), PICK_COL)
                elif s["k"] == "edge":
                    ml = win.merged_lines([win.edge_pts(s["r"], solid)])
                    if ml is not None:
                        pl.add_mesh(ml, color=PICK_COL, line_width=5, pickable=False, reset_camera=False)
            except Exception:
                pass
    out = ext.get(f["id"])
    if out and "region" in out:
        try:
            b = win.view_cells.bounds if win.view_cells is not None else None
            lift = 0.0015 * float(np.linalg.norm(np.array(b[1::2]) - np.array(b[0::2]))) if b is not None else 0.05
            lines = [out["frame"].xyz(np.vstack([r, r[:1]]), lift) for o, hs in out["region"] for r in [o] + list(hs)]
            ml = win.merged_lines(lines)
            if ml is not None:
                pl.add_mesh(ml, color=REGION_COL, line_width=3, pickable=False, reset_camera=False)
        except Exception:
            pass
