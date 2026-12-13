"""
naming_cases.py - parts of many kinds of geometry for the naming tests (test_naming_*.py).  Not a test itself.

CASES[name](**params) builds a part Document (rebuilt, every feature ok) from its parameters; DEFAULT[name] are the parameters it is built with when none are given, SWEEP[name]
the values each parameter is tried at by the parameter-sweep tests (a thin and a thick version, small steps and big ones).  A parameter can be changed by building the case again
with a new value (the feature ids and the sketch pieces' ids are then the same as before, which is what the names are made of) or, for the ones in EDIT[name], on the Document itself.

The cases are ordered from easy to hard:  plain plates, a plate with holes and a boss on a face, a stepped part, a part with fillets and chamfers, a stepped shaft (revolve) with a
keyway, a thin-walled tube, a loft, a sweep along a bent path, patterns and a mirror, a drafted extrude (and mid-plane), a body brought in from a STEP file, and an extrude up to a face.
"""
import math

import numpy as np
from build123d import Box, Cylinder

import pm_model as pm
import sk_tools as sk


# --------------------------------------------------------------------------------------------------------- helpers
def join(m):
    """Tie together points that sit on the same spot (what snapping does when a person draws)."""
    ids = list(m.pts)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if math.dist(m.pts[a], m.pts[b]) < 1e-6:
                sk.con(m, "coincident", [("pt", a), ("pt", b)])


def mk(d, plane, *shapes):
    """A sketch on `plane` holding the shapes [(sk function, args)]; -> its feature."""
    s = d.add(pm.new_feature("sketch", plane=plane))
    d.rebuild()
    m = d.models[s["id"]]
    for fn, args in shapes:
        fn(m, *args)
    join(m)
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.rebuild()
    return s


def rect(w, h, cx=0.0, cy=0.0):
    return (sk.add_rect_corner, ((cx - w / 2, cy - h / 2), (cx + w / 2, cy + h / 2)))


def circle(r, cx=0.0, cy=0.0):
    return (sk.add_circle, ((cx, cy), (cx + r, cy)))


def feat(d, kind, **kw):
    f = d.add(pm.new_feature(kind, **kw))
    d.rebuild()
    return f


def boss(d, s, depth, **kw):
    return feat(d, "extrude", sketch=s["id"], depth=str(depth), end1="blind", **kw)


def cut(d, s, depth=None, **kw):
    if depth is None:
        return feat(d, "cut", sketch=s["id"], end1="through", **kw)
    return feat(d, "cut", sketch=s["id"], depth=str(depth), end1="blind", **kw)


def faces_where(solid, geom=None, normal=None, dot=0.99):
    out = []
    for f in solid.faces():
        if geom and f.geom_type.name != geom:
            continue
        if normal is not None:
            n = f.normal_at()
            if float(np.array([n.X, n.Y, n.Z]) @ np.array(normal, float)) < dot:
                continue
        out.append(f)
    return out


def top_face(solid):
    """The highest flat face that faces up."""
    return max(faces_where(solid, "PLANE", (0, 0, 1)), key=lambda f: f.center().Z)


def edges_where(solid, geom=None, along=None, dot=0.9):
    out = []
    for e in solid.edges():
        if geom and e.geom_type.name != geom:
            continue
        if along is not None:
            t = e.tangent_at(0.5)
            if abs(float(np.array([t.X, t.Y, t.Z]) @ np.array(along, float))) < dot:
                continue
        out.append(e)
    return out


# --------------------------------------------------------------------------------------------------------- the cases
def plate(W=60.0, H=40.0, T=10.0):
    d = pm.Document()
    boss(d, mk(d, {"base": "Top"}, rect(W, H)), T)
    return d


def plate_block(W=60.0, H=40.0, T=10.0, B=12.0, BH=10.0):
    """A plate with a block on its top face (the block's sketch is drawn ON the face)."""
    d = plate(W, H, T)
    s = mk(d, {"face": d.face_ref(top_face(d.solid))}, rect(B, B, 5.0, 3.0))
    boss(d, s, BH)
    return d


def plate_holes(W=80.0, H=50.0, T=12.0, D=6.0, OFF=10.0, CB=3.0):
    """A plate with four through holes and a counterbore at each (drawn on the top face)."""
    d = plate(W, H, T)
    pts = [(sx * (W / 2 - OFF), sy * (H / 2 - OFF)) for sx in (-1, 1) for sy in (-1, 1)]
    cut(d, mk(d, {"base": "Top"}, *[circle(D / 2, x, y) for x, y in pts]))
    cut(d, mk(d, {"face": d.face_ref(top_face(d.solid))}, *[circle(D * 0.9, x, y) for x, y in pts]), CB)
    return d


def stepped(W=70.0, H=40.0, T1=8.0, T2=14.0, S=30.0, SLOT=6.0):
    """A base, a step on its top face, and a slot cut across the step."""
    d = plate(W, H, T1)
    boss(d, mk(d, {"face": d.face_ref(top_face(d.solid))}, rect(S, H * 0.6, -W / 4, 0.0)), T2)
    cut(d, mk(d, {"face": d.face_ref(top_face(d.solid))}, rect(SLOT, H, -W / 4, 0.0)), T2 * 0.5)
    return d


def rounded_box(L=50.0, Wd=30.0, Hh=20.0, R=4.0, C=1.5):
    """A box with its four vertical edges rounded and its top edges chamfered (the edges are picked on the part, as a person does)."""
    d = pm.Document()
    boss(d, mk(d, {"base": "Top"}, rect(L, Wd)), Hh)
    feat(d, "fillet", size=str(R), edges=[d.edge_ref(e) for e in edges_where(d.solid, "LINE", (0, 0, 1))])
    feat(d, "chamfer", size=str(C), edges=[d.edge_ref(e) for e in top_face(d.solid).edges()])
    return d


def shaft(R1=12.0, L1=30.0, R2=8.0, L2=25.0, KW=4.0):
    """A stepped shaft (a revolve about the sketch's Y axis), a keyway cut into the thin end and a chamfer round its end."""
    d = pm.Document()
    s = mk(d, {"base": "Front"}, (sk.add_line, ((0, 0), (R1, 0))), (sk.add_line, ((R1, 0), (R1, L1))), (sk.add_line, ((R1, L1), (R2, L1))),
           (sk.add_line, ((R2, L1), (R2, L1 + L2))), (sk.add_line, ((R2, L1 + L2), (0, L1 + L2))), (sk.add_line, ((0, L1 + L2), (0, 0))))
    feat(d, "revolve", sketch=s["id"], angle="360", axis="sy", merge=True)
    cut(d, mk(d, {"base": "Front"}, rect(KW, L2 - 8.0, R2, L1 + L2 / 2.0)), 2 * KW)
    circ = max(edges_where(d.solid, "CIRCLE"), key=lambda e: e.center().Z)
    feat(d, "chamfer", size="1", edges=[d.edge_ref(circ)])
    return d


def tube(W=50.0, H=30.0, T=40.0, WALL=3.0):
    """A thin-walled rectangular tube with a mid-plane rib across it."""
    d = pm.Document()
    boss(d, mk(d, {"base": "Top"}, rect(W, H)), T, thin=True, thickness=str(WALL), thin_side="inside")
    rib = mk(d, {"base": "Top", "offset": str(T / 2)}, rect(W - 2 * WALL + 0.5, WALL))
    feat(d, "extrude", sketch=rib["id"], depth=str(WALL), end1="mid")
    return d


def lofted(A=30.0, B=12.0, Hg=25.0, D=5.0):
    """A square-to-circle loft with a hole drilled through its small end."""
    d = pm.Document()
    s0 = mk(d, {"base": "Top"}, rect(A, A))
    s1 = mk(d, {"base": "Top", "offset": str(Hg)}, circle(B / 2))
    feat(d, "loft", sections=[s0["id"], s1["id"]])
    cut(d, mk(d, {"face": d.face_ref(top_face(d.solid))}, circle(D / 2)), Hg * 0.6)
    return d


def swept(R=3.0, L1=20.0, BEND=10.0, L2=0.0):
    """A square bar swept along a line and a quarter circle."""
    d = pm.Document()
    prof = mk(d, {"base": "Top"}, rect(2 * R, 2 * R))
    path = mk(d, {"base": "Front"}, (sk.add_line, ((0, 0), (0, L1))),
              (sk.add_arc_3pt, ((0, L1), (BEND, L1 + BEND), (BEND * (1 - math.cos(math.pi / 4)), L1 + BEND * math.sin(math.pi / 4)))))
    feat(d, "sweep", sketch=prof["id"], path=path["id"], merge=True)
    return d


def patterned(N=4, S=15.0, T=10.0):
    """A plate with a hole repeated along a line, a boss and its mirror image."""
    d = pm.Document()
    boss(d, mk(d, {"base": "Top"}, rect(90.0, 40.0, 0.0, 0.0)), T)
    hole = cut(d, mk(d, {"base": "Top"}, circle(3.0, -30.0, 0.0)))
    feat(d, "pattern", ptype="linear", features=[hole["id"]], source="features", dir1="X", count=str(N), spacing=str(S))
    b = boss(d, mk(d, {"face": d.face_ref(top_face(d.solid))}, rect(8.0, 8.0, 20.0, 10.0)), 6.0)
    feat(d, "mirror", features=[b["id"]], source="features", plane={"base": "Right"})
    return d


def bolt_circle(N=6, RB=25.0, T=8.0):
    """A disc with a bore and a circle of holes (a circular pattern about Z)."""
    d = pm.Document()
    boss(d, mk(d, {"base": "Top"}, circle(40.0)), T)
    cut(d, mk(d, {"base": "Top"}, circle(8.0)))
    hole = cut(d, mk(d, {"base": "Top"}, circle(3.0, RB, 0.0)))
    feat(d, "pattern", ptype="circular", features=[hole["id"]], source="features", axis="Z", count=str(N), angle="360")
    return d


def drafted(DR=5.0, T=20.0, W=40.0):
    """A drafted extrude (the walls lean) built from the middle plane."""
    d = pm.Document()
    s = mk(d, {"base": "Top"}, rect(W, W * 0.6))
    feat(d, "extrude", sketch=s["id"], depth=str(T), end1="mid", draft_on=True, draft=str(DR))
    return d


def imported(W=40.0, H=30.0, T=12.0, BH=8.0):
    """A body brought in from a STEP file (a plate with a hole through it), with a boss on its top face."""
    import exchange
    from build123d import Pos
    body = Box(W, H, T) - Pos(8, 0, 0) * Cylinder(4.0, T + 2)
    d = pm.Document()
    feat(d, "imported", brep=exchange.pack(body), source="plate.step")
    boss(d, mk(d, {"face": d.face_ref(top_face(d.solid))}, rect(10.0, 10.0, -8.0, 0.0)), BH)
    return d


def up_to_face(HT=30.0, T=6.0):
    """A plate with a tower on it and a pin that grows from the plate up to the level of the tower's top."""
    d = plate(80.0, 40.0, T)
    boss(d, mk(d, {"face": d.face_ref(top_face(d.solid))}, rect(14.0, 14.0, -20.0, 0.0)), HT)
    tower_top = top_face(d.solid)
    plate_top = [f for f in faces_where(d.solid, "PLANE", (0, 0, 1)) if abs(f.center().Z - T) < 1e-6][0]
    s = mk(d, {"face": d.face_ref(plate_top)}, circle(4.0, 20.0, 0.0))
    feat(d, "extrude", sketch=s["id"], end1="face", to_face=d.face_ref(tower_top))
    return d


CASES = {"plate": plate, "plate_block": plate_block, "plate_holes": plate_holes, "stepped": stepped, "rounded_box": rounded_box, "shaft": shaft, "tube": tube, "lofted": lofted,
         "swept": swept, "patterned": patterned, "bolt_circle": bolt_circle, "drafted": drafted, "imported": imported, "up_to_face": up_to_face}

DEFAULT = {"plate": dict(W=60.0, H=40.0, T=10.0), "plate_block": dict(W=60.0, H=40.0, T=10.0, B=12.0, BH=10.0), "plate_holes": dict(W=80.0, H=50.0, T=12.0, D=6.0, OFF=10.0, CB=3.0),
           "stepped": dict(W=70.0, H=40.0, T1=8.0, T2=14.0, S=30.0, SLOT=6.0), "rounded_box": dict(L=50.0, Wd=30.0, Hh=20.0, R=4.0, C=1.5),
           "shaft": dict(R1=12.0, L1=30.0, R2=8.0, L2=25.0, KW=4.0), "tube": dict(W=50.0, H=30.0, T=40.0, WALL=3.0), "lofted": dict(A=30.0, B=12.0, Hg=25.0, D=5.0),
           "swept": dict(R=3.0, L1=20.0, BEND=10.0), "patterned": dict(N=4, S=15.0, T=10.0), "bolt_circle": dict(N=6, RB=25.0, T=8.0),
           "drafted": dict(DR=5.0, T=20.0, W=40.0), "imported": dict(W=40.0, H=30.0, T=12.0, BH=8.0), "up_to_face": dict(HT=30.0, T=6.0)}

# the values each parameter is tried at: a little (0.1), a step (1), more (5), a lot (50) up from the default, and down where the part allows it.  Only parameters whose change keeps
# the part's topology (no feature disappears, no face is cut in two) are listed: that is what makes "the same face" mean something.
SWEEP = {
    "plate": {"T": [3.0, 5.0, 9.9, 10.1, 11.0, 15.0, 20.0, 50.0, 100.0], "W": [30.0, 59.0, 61.0, 65.0, 110.0], "H": [20.0, 39.0, 41.0, 45.0, 90.0]},
    "plate_block": {"T": [4.0, 9.0, 11.0, 15.0, 30.0, 60.0], "W": [40.0, 59.0, 61.0, 65.0, 100.0], "BH": [2.0, 9.0, 11.0, 15.0, 60.0], "B": [4.0, 8.0, 16.0, 20.0]},
    "plate_holes": {"T": [5.0, 11.0, 13.0, 20.0, 60.0], "D": [3.0, 5.0, 7.0, 9.0], "OFF": [6.0, 9.0, 11.0, 14.0], "W": [60.0, 79.0, 81.0, 100.0, 200.0]},
    "stepped": {"T1": [4.0, 7.0, 9.0, 13.0, 40.0], "T2": [10.0, 13.0, 15.0, 19.0, 60.0], "W": [60.0, 69.0, 71.0, 80.0, 130.0]},
    "rounded_box": {"Hh": [8.0, 19.0, 21.0, 25.0, 70.0], "L": [30.0, 49.0, 51.0, 60.0, 100.0], "R": [2.0, 3.0, 5.0, 7.0], "C": [0.5, 1.0, 2.0]},
    "shaft": {"L1": [15.0, 29.0, 31.0, 40.0, 80.0], "L2": [20.0, 24.0, 26.0, 35.0, 75.0], "R1": [10.0, 11.0, 13.0, 15.0], "R2": [6.0, 7.0, 9.0, 10.0]},
    "tube": {"T": [20.0, 39.0, 41.0, 50.0, 90.0], "W": [40.0, 49.0, 51.0, 60.0, 100.0], "WALL": [2.0, 2.5, 3.5, 4.0]},
    "lofted": {"Hg": [15.0, 24.0, 26.0, 30.0, 75.0], "A": [25.0, 29.0, 31.0, 40.0], "B": [8.0, 11.0, 13.0, 16.0]},
    "swept": {"L1": [10.0, 19.0, 21.0, 30.0, 70.0], "BEND": [8.0, 9.0, 11.0, 14.0], "R": [2.0, 2.5, 3.5, 4.0]},
    "patterned": {"S": [10.0, 14.0, 16.0, 20.0], "T": [5.0, 9.0, 11.0, 20.0, 60.0]},
    "bolt_circle": {"RB": [20.0, 24.0, 26.0, 30.0], "T": [4.0, 7.0, 9.0, 20.0, 58.0]},
    "drafted": {"DR": [2.0, 4.0, 6.0, 8.0], "T": [10.0, 19.0, 21.0, 30.0, 70.0], "W": [30.0, 39.0, 41.0, 50.0, 90.0]},
    "imported": {"BH": [3.0, 7.0, 9.0, 15.0, 58.0]},
    "up_to_face": {"HT": [20.0, 29.0, 31.0, 40.0, 80.0], "T": [4.0, 5.0, 7.0, 10.0]},
}


def build(name, **over):
    p = dict(DEFAULT[name])
    p.update(over)
    return CASES[name](**p)


def make_refs(solid, doc=None):
    """A reference to every face (flat, round, spherical), every straight and circular edge and every point of `solid`, the way the picks of the windows make them:
    -> [(kind, element, ref)]."""
    import naming as nmg
    out = []
    for f in solid.faces():
        out.append(("face", f, nmg.face_ref(solid, f)))
    for e in solid.edges():
        if e.geom_type.name in ("LINE", "CIRCLE"):
            out.append(("edge", e, nmg.edge_ref(solid, e)))
    for v in solid.vertices():
        out.append(("vertex", v, nmg.vertex_ref(solid, v)))
    return out


def signature(solid):
    """What a part's names say, as plain data: {names of a face, edge or point joined with "|": (kind, size, where)} - two builds of a part have the same signature when every
    name points at the same thing in both (used by test_naming_stable.py, which also compares it between processes)."""
    import naming as nmg
    nm = nmg.names_of(solid)
    out = {}
    for f in solid.faces():
        c = f.center()
        out["f:" + "|".join(nm.of(f))] = (f.geom_type.name, round(f.area, 3), round(c.X, 3), round(c.Y, 3), round(c.Z, 3))
    for e in solid.edges():
        c = e.position_at(0.5)
        out["e:" + "|".join(nmg.edge_names(solid, e))] = (e.geom_type.name, round(e.length, 3), round(c.X, 3), round(c.Y, 3), round(c.Z, 3))
    for v in solid.vertices():
        c = v.center()
        out["v:" + "|".join(nmg.vertex_names(solid, v))] = ("POINT", 0.0, round(c.X, 3), round(c.Y, 3), round(c.Z, 3))
    return out


def shape_signature(s):
    """The shape of a solid as plain numbers (volume, area, box, counts, every face's kind, area and centre): what test_data/naming/golden_shapes.json holds."""
    bb = s.bounding_box()
    faces = sorted((f.geom_type.name, round(float(f.area), 4), round(f.center().X, 4), round(f.center().Y, 4), round(f.center().Z, 4)) for f in s.faces())
    return {"volume": round(float(s.volume), 6), "area": round(float(s.area), 6), "bbox": [round(v, 5) for v in (bb.min.X, bb.min.Y, bb.min.Z, bb.max.X, bb.max.Y, bb.max.Z)],
            "faces": len(s.faces()), "edges": len(s.edges()), "vertices": len(s.vertices()), "solids": len(s.solids()), "face_list": faces}


def runs_of(name):
    """{label: parameters} - the default build and every value of every parameter of SWEEP[name]."""
    runs = {"default": {}}
    for p, vals in SWEEP[name].items():
        for v in vals:
            runs[f"{p}={v}"] = {p: v}
    return runs


def build_signature(name, over):
    """-> shape_signature of the case built with `over`, or None when it does not build (every feature ok)."""
    try:
        d = build(name, **over)
        ok = all(v == "ok" for v in d.status.values()) and d.solid is not None
        return shape_signature(d.solid) if ok else None
    except Exception:                                    # noqa: BLE001
        return None


def case_signatures(name):
    return name, {key: build_signature(name, over) for key, over in runs_of(name).items()}


def same_shape(a, b):
    """Two shape_signatures: '' when they are the same shape, else what differs."""
    if abs(a["volume"] - b["volume"]) > 1e-5 * max(1.0, abs(a["volume"])):
        return f"volume {a['volume']} vs {b['volume']}"
    if abs(a["area"] - b["area"]) > 1e-5 * max(1.0, abs(a["area"])):
        return f"area {a['area']} vs {b['area']}"
    if any(abs(x - y) > 1e-3 for x, y in zip(a["bbox"], b["bbox"])):
        return f"box {a['bbox']} vs {b['bbox']}"
    for k in ("faces", "edges", "vertices", "solids"):
        if a[k] != b[k]:
            return f"{k} {a[k]} vs {b[k]}"
    left = [tuple(f) for f in b["face_list"]]
    for f in a["face_list"]:
        hit = next((g for g in left if g[0] == f[0] and abs(g[1] - f[1]) < 1e-3 * max(1.0, f[1]) and max(abs(g[2] - f[2]), abs(g[3] - f[3]), abs(g[4] - f[4])) < 1e-3), None)
        if hit is None:
            return f"no face like {f}"
        left.remove(hit)
    return ""


def old_reader_find(kind, ref, solid):
    """What the program found a reference with BEFORE persistent names: by position only, from the old fields alone (c, g, n  /  m, g  /  p).  -> the face, edge or point, or None.
    A copy of the old asm_model.local_entity, kept to show that a reference made now still means the same thing to it."""
    def v(p):
        return np.array([p.X, p.Y, p.Z])
    if kind == "vertex":
        pts = [(float(np.linalg.norm(v(x.center()) - np.array(ref["p"]))), x) for x in solid.vertices()]
        pts.sort(key=lambda t: t[0])
        return pts[0][1] if pts and pts[0][0] <= 1.0 else None
    best, sc = None, 1e18
    if kind == "face":
        c0 = np.array(ref["c"])
        for f in solid.faces():
            if f.geom_type.name != ref["g"]:
                continue
            if ref.get("n") is not None and float(v(f.normal_at()) @ np.array(ref["n"])) < 0.98:
                continue
            s = float(np.linalg.norm(v(f.center()) - c0))
            if s < sc:
                best, sc = f, s
    else:
        m0 = np.array(ref["m"])
        for e in solid.edges():
            if e.geom_type.name != ref["g"]:
                continue
            s = float(np.linalg.norm(v(e.position_at(0.5)) - m0))
            if s < sc:
                best, sc = e, s
    return best if best is not None and sc <= 2.0 else None


def refs_in(obj, out=None):
    """Every face / edge reference found anywhere in a feature list (a dict with c+g, or m+g+d): -> [dict]."""
    out = [] if out is None else out
    if isinstance(obj, dict):
        if "c" in obj and "g" in obj and isinstance(obj["c"], list):
            out.append(obj)
        elif "m" in obj and "g" in obj and "d" in obj:
            out.append(obj)
        else:
            for x in obj.values():
                refs_in(x, out)
    elif isinstance(obj, list):
        for x in obj:
            refs_in(x, out)
    return out


# ------------------------------------------------------------------------------------------------------ roles: "the same face" described by what it IS, for the tests that make a mate again from scratch
def role_top(s):
    return max(faces_where(s, "PLANE", (0, 0, 1)), key=lambda f: f.center().Z)


def role_bottom(s):
    return min(faces_where(s, "PLANE", (0, 0, -1)), key=lambda f: f.center().Z)


def role_side(s, axis, sign):
    n = [0, 0, 0]
    n[axis] = sign
    return max(faces_where(s, "PLANE", tuple(n)), key=lambda f: sign * (f.center().X, f.center().Y, f.center().Z)[axis])


def role_holes(s):
    """The cylinders with the smallest radius (the holes), sorted by x then y."""
    cyl = [f for f in s.faces() if f.geom_type.name == "CYLINDER"]
    r0 = min(f.radius for f in cyl)
    return sorted((f for f in cyl if abs(f.radius - r0) < 1e-6), key=lambda f: (round(f.center().X, 6), round(f.center().Y, 6)))


def role_corner_cyl(s):
    """The cylinder face farthest towards +x +y (a rounded corner of a box)."""
    return max((f for f in s.faces() if f.geom_type.name == "CYLINDER"), key=lambda f: f.center().X + f.center().Y)


def role_far_plane(s):
    """The planar face whose centre is farthest from the origin (the end of a swept bar)."""
    return max((f for f in s.faces() if f.geom_type.name == "PLANE"), key=lambda f: (f.center().X ** 2 + f.center().Y ** 2 + f.center().Z ** 2))


def role_corner_point(s, sx=1, sy=1, sz=1):
    return max(s.vertices(), key=lambda v: sx * v.center().X + sy * v.center().Y + sz * v.center().Z)


def pin(r=3.0, h=20.0):
    """A cylinder part (a pin) standing on its sketch plane."""
    d = __import__("pm_model").Document()
    boss(d, mk(d, {"base": "Top"}, circle(r)), h)
    return d


def block(w=10.0, h=10.0, t=10.0):
    d = __import__("pm_model").Document()
    boss(d, mk(d, {"base": "Top"}, rect(w, h)), t)
    return d


def role_edge(s, along, xsign=1, zsign=1):
    """A straight edge parallel to the axis `along` (0, 1, 2) that is farthest towards xsign * x + zsign * z."""
    es = [e for e in s.edges() if e.geom_type.name == "LINE" and abs([e.tangent_at(0.5).X, e.tangent_at(0.5).Y, e.tangent_at(0.5).Z][along]) > 0.99]
    return max(es, key=lambda e: xsign * e.center().X + zsign * e.center().Z)


def role_cyl(s):
    return next(f for f in s.faces() if f.geom_type.name == "CYLINDER")


def role_shoulder(s):
    """The lowest flat face that faces up (the shoulder of a stepped shaft)."""
    return min(faces_where(s, "PLANE", (0, 0, 1)), key=lambda f: f.center().Z)
