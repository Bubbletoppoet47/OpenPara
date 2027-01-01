"""build_truss_icons.py - draws the three step icons of the Truss Generator's ribbon (Profiles, Members, Joints) and writes addons_src/truss/truss_icons.py.

    python build_truss_icons.py

Profiles: the 2D Static Structural block icon's I-section (purple, without its mesh), taken from the chosen drawing file.
Members:  two I-beams in a T, in the same true isometric view, light and shading as the 3D Static Structural block icon (light2.py).  The stem is coped to the cross bar
          (its flanges stop at the cross bar's flange face, its web runs on to the cross bar's web), each beam has its own outline, and the I-shaped end of each beam is one shape.
Joints:   the same T seen straight down, turned a quarter turn clockwise: the cross bar is the tall bar on the right, the stem points left from its middle.
Needs numpy and shapely (design time only; the program itself only reads the generated file)."""
import math
import os
import re

import numpy as np
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
DRAWINGS = os.path.join(HERE, "..", "block-icons", "drawings")

# ---- the camera and the three lights of the 3D Static Structural icon
PSI, THETA = math.radians(45), math.radians(35.264)                   # true isometric
CP, SP, CT, TT = math.cos(PSI), math.sin(PSI), math.cos(THETA), math.tan(THETA)
unit = lambda v: np.array(v, float) / np.linalg.norm(v)
KEY, FILL = unit((-0.25, -0.8, 0.55)), unit((0.6, -0.3, 0.74))
WK, WF, AMB = 0.75, 0.15, 0.15                                        # key, fill and ambient weights
B0 = 0.50                                                             # the brightness a face keeps its own colour at
S = lambda u, v, z: ((u * CP + v * SP) / CT, -z + (u * SP - v * CP) * TT)   # (u, v, z) -> the picture


def bright(n):
    return AMB + WK * max(0.0, float(np.dot(n, KEY))) + WF * max(0.0, float(np.dot(n, FILL)))


B_TOP, B_SIDE, B_FRONT = bright((0, 0, 1)), bright((1, 0, 0)), bright((0, -1, 0))
B_SHADOW = AMB + WF * max(0.0, float(np.dot((0, 0, 1), FILL)))


def tone(b, b0):
    """A brightness -> an overlay on the face's own colour: ('p', opacity) lightens, ('k', opacity) darkens."""
    if b >= b0:
        return "p", round(min(0.9, (b - b0) / (1 - b0) * 0.85), 3)
    return "k", round((b0 - b) / b0 * 0.5, 3)


def back3(plane, x, y):
    """The point of a face plane ('u' | 'v' | 'z', value) that the picture point (x, y) shows."""
    ax, c0 = plane
    if ax == "u":
        v = (x * CT - c0 * CP) / SP
        return (c0, v, -y + (c0 * SP - v * CP) * TT)
    if ax == "v":
        u = (x * CT - c0 * SP) / CP
        return (u, c0, -y + (u * SP - c0 * CP) * TT)
    X, Y = x * CT, (y + c0) / TT
    return (CP * X + SP * Y, SP * X - CP * Y, c0)


depth = lambda p: p[0] - p[1] + p[2]                                  # larger = nearer the eye


def ibeam_boxes(axis, c, start, end, W, H, TF, TW, name):
    """The three boxes (two flanges, a web) of an I-beam lying along u or v; c is its centre on the other axis."""
    if axis == "u":
        return [(start, end, c - W / 2, c + W / 2, H - TF, H, "flange", name), (start, end, c - W / 2, c + W / 2, 0, TF, "flange", name),
                (start, end, c - TW / 2, c + TW / 2, TF, H - TF, "web", name)]
    return [(c - W / 2, c + W / 2, start, end, H - TF, H, "flange", name), (c - W / 2, c + W / 2, start, end, 0, TF, "flange", name),
            (c - TW / 2, c + TW / 2, start, end, TF, H - TF, "web", name)]


def faces_of(bx):
    """The faces of a box that the camera sees (top, +u, -v).  The end profile of each beam is not among them: it is added as one I-shaped face."""
    u0, u1, v0, v1, z0, z1, kind, nm = bx
    out = [dict(n="top", plane=("z", z1), kind=kind, box=bx, p3=[(u0, v0, z1), (u1, v0, z1), (u1, v1, z1), (u0, v1, z1)])]
    if nm != "A":                                                     # the cross bar's +u face is its end profile
        out.append(dict(n="right", plane=("u", u1), kind=kind, box=bx, p3=[(u1, v0, z0), (u1, v1, z0), (u1, v1, z1), (u1, v0, z1)]))
    if nm != "B" or v0 > 1e-9:                                        # the stem's -v face at v = 0 is its end profile
        out.append(dict(n="front", plane=("v", v0), kind=kind, box=bx, p3=[(u0, v0, z0), (u1, v0, z0), (u1, v0, z1), (u0, v0, z1)]))
    return out


def members_icon(W=24.5, H=89.7, TF=6.2, TW=6.8, LA=87.7, V0=50.0, fit=21.0, center=(12.0, 12.0)):
    """Two I-beams in a T (the beam of the 3D Static Structural icon, in its units), as the elements of a 24 grid drawing."""
    a = (W - TW) / 2
    uc = LA / 2
    boxes = ibeam_boxes("u", V0 + W / 2, 0, LA, W, H, TF, TW, "A")                      # the cross bar
    boxes += [(uc - W / 2, uc + W / 2, 0, V0, H - TF, H, "flange", "B"), (uc - W / 2, uc + W / 2, 0, V0, 0, TF, "flange", "B"),
              (uc - TW / 2, uc + TW / 2, 0, V0 + a, TF, H - TF, "web", "B")]           # the stem, coped to the cross bar
    faces = []
    for bx in boxes:
        faces += faces_of(bx)
    section = [(-W / 2, 0), (W / 2, 0), (W / 2, TF), (TW / 2, TF), (TW / 2, H - TF), (W / 2, H - TF), (W / 2, H), (-W / 2, H), (-W / 2, H - TF), (-TW / 2, H - TF), (-TW / 2, TF), (-W / 2, TF)]
    faces.append(dict(n="right", plane=("u", LA), kind="end", box=(0, 0, 0, 0, 0, 0, "end", "A"), p3=[(LA, V0 + W / 2 + d, z) for d, z in section]))
    faces.append(dict(n="front", plane=("v", 0.0), kind="end", box=(0, 0, 0, 0, 0, 0, "end", "B"), p3=[(uc + d, 0.0, z) for d, z in section]))
    for f in faces:
        f["poly"] = Polygon([S(*q) for q in f["p3"]])
    visible = []
    for f in faces:                                                   # what of each face is not hidden behind a nearer one
        v = f["poly"]
        for g in faces:
            if g is f or not v.intersects(g["poly"]):
                continue
            inter = f["poly"].intersection(g["poly"])
            if inter.area < 1e-6:
                continue
            pt = inter.representative_point()
            if depth(back3(g["plane"], pt.x, pt.y)) > depth(back3(f["plane"], pt.x, pt.y)) + 1e-6:
                v = v.difference(g["poly"])
        if not v.is_empty and v.area > 1e-6:
            visible.append((f, v))
    groups = {}                                                       # one outline per beam and plane
    for f, v in visible:
        web = f["kind"] == "web" and (f["n"] == "right" or (f["n"] == "front" and f["plane"][1] > 1e-6))
        groups.setdefault((f["n"], f["plane"], f["box"][7], "web" if web else "other"), []).append(v)
    shadow = []                                                       # what the upper flanges shade on the lower flange's top face
    for (u0, u1, v0, v1, z0, z1, _k, _n) in [b for b in boxes if b[5] > TF + 1e-9 and b[4] >= TF - 1e-9]:
        pts = [(u - (z - TF) / KEY[2] * KEY[0], v - (z - TF) / KEY[2] * KEY[1]) for u in (u0, u1) for v in (v0, v1) for z in (z0, z1)]
        shadow.append(Polygon(pts).convex_hull)
    shadow = unary_union(shadow)
    pts = np.vstack([np.array(p.exterior.coords) for polys in groups.values() for v in polys for p in (v.geoms if hasattr(v, "geoms") else [v])])
    lo, hi = pts.min(0), pts.max(0)
    sc = fit / max(hi[0] - lo[0], hi[1] - lo[1])
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    T = lambda x, y: (center[0] + (x - cx) * sc, center[1] + (y - cy) * sc)

    def path_d(poly):
        out = ""
        for p in (poly.geoms if hasattr(poly, "geoms") else [poly]):
            if p.is_empty or p.geom_type != "Polygon":
                continue
            for ring in [p.exterior] + list(p.interiors):
                out += "M" + "L".join("%.2f %.2f" % T(x, y) for x, y in list(ring.coords)[:-1]) + "z"
        return out

    def fill(cls, poly, brightness, b0):
        d = path_d(poly)
        if not d:
            return ""
        s = '<path class="%s" style="stroke:none" d="%s"/>' % (cls, d)
        kind, op = tone(brightness, b0)
        if op > 0.004:
            s += '<path class="%s" style="stroke:none;opacity:%s" d="%s"/>' % (kind, op, path_d(poly))
        return s

    fills, lines = [], []
    for (n, plane, _nm, role), polys in sorted(groups.items(), key=lambda kv: 0 if kv[0][3] == "web" else 1):
        u_ = unary_union(polys)
        if n == "top":
            z = plane[1]
            if abs(z - TF) < 1e-6:                                    # the lower flanges' top faces: the part in the upper flanges' shadow is darker
                for p in (u_.geoms if hasattr(u_, "geoms") else [u_]):
                    puv = Polygon([back3(plane_of_z(z), *q)[:2] for q in list(p.exterior.coords)[:-1]])
                    for part, b in ((puv.difference(shadow), B_TOP), (puv.intersection(shadow), B_SHADOW)):
                        for q in (part.geoms if hasattr(part, "geoms") else [part]):
                            if q.geom_type == "Polygon" and q.area > 1e-6:
                                fills.append(fill("b", Polygon([S(x, y, z) for x, y in list(q.exterior.coords)[:-1]]), b, B0))
            else:
                fills.append(fill("p", u_, B_TOP, B_TOP))
        elif n == "right":
            if role == "web":
                fills.append('<path class="a" style="stroke:none" d="%s"/><path class="k" style="stroke:none;opacity:0.10" d="%s"/>' % (path_d(u_), path_d(u_)))
            else:
                fills.append(fill("b", u_, B_SIDE, B0))
        else:
            fills.append(fill("a" if role == "web" else "b", u_, B_FRONT, B0))
        lines.append('<path class="l" stroke-width="0.8" stroke-linejoin="round" stroke-linecap="round" d="%s"/>' % path_d(u_))
    return "".join(fills) + "".join(lines)


plane_of_z = lambda z: ("z", z)


def joints_icon(W=24.5, TW=6.8, LA=87.7, V0=50.0, fit=21.0):
    """The Members T seen straight down and turned a quarter turn clockwise: two white plates, the cross bar tall on the right, the stem pointing left."""
    s = fit / LA
    w, la, v0 = W * s, LA * s, V0 * s
    h = v0 + w
    x0, y0 = 12 - la / 2, 12 - h / 2
    cross, stem = (x0, y0, la, w), (12 - w / 2, y0 + w, w, v0)        # before the turn: cross bar along the top, stem hanging below it

    def turn(r):                                                      # a quarter turn clockwise about the centre of the icon: (dx, dy) -> (-dy, dx)
        x, y, rw, rh = r
        xs, ys = [12 - (y - 12), 12 - (y + rh - 12)], [12 + (x - 12), 12 + (x + rw - 12)]
        return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))

    cross, stem = turn(cross), turn(stem)
    R = lambda r: "M%.2f %.2fh%.2fv%.2fh%.2fz" % (r[0], r[1], r[2], r[3], -r[2])
    out = "".join('<path class="p" style="stroke:none" d="%s"/>' % R(r) for r in (cross, stem))
    return out + "".join('<path class="l" stroke-width="0.8" stroke-linejoin="round" d="%s"/>' % R(r) for r in (cross, stem))


def profiles_icon():
    """The 2D Static Structural block icon's I-section: its fill and its outline, not its mesh (the file's first and third paths)."""
    with open(os.path.join(DRAWINGS, "final_04_static_structural_2d.svg"), encoding="utf-8") as f:
        paths = re.findall(r"<path [^>]*/>", f.read())
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">' + paths[0] + paths[2] + "</svg>"


HEAD = '''"""truss_icons.py - the icons of the three steps of the Truss Generator's ribbon (Profiles, Members, Joints), as data for icon_kit.register_layered.  GENERATED by
planning/design/icons/truss-icons/build_truss_icons.py: do not edit by hand, change the script and run it again.

    icon(step) -> QIcon (None when the program has no icon_kit)      STEPS  [(key, icon key)]
Profiles is the I-section of the 2D Static Structural block icon (without its mesh); Members is two I-beams in a T in the isometric view of the 3D Static Structural icon;
Joints is that T seen from above, turned a quarter turn clockwise."""
try:
    import icon_kit
except ImportError:                                         # a program older than this add-on: the ribbon has no pictures
    icon_kit = None

'''


def main():
    layers = {"trs_profiles": [("svg", profiles_icon(), None)], "trs_members": [("frag", members_icon(), "ana")], "trs_joints": [("frag", joints_icon(), "ana")]}
    body = "LAYERS = {\n" + "".join("    %r: %s,\n" % (k, repr(v)) for k, v in layers.items()) + "}\n"
    tail = '''STEPS = [("profiles", "trs_profiles"), ("members", "trs_members"), ("joints", "trs_joints")]
_done = False


def register():
    global _done
    if icon_kit is not None and not _done:
        icon_kit.register_layered(LAYERS)
        _done = True


def icon(step, px=36):
    """The QIcon of a step ("profiles", "members" or "joints"), or None."""
    if icon_kit is None:
        return None
    register()
    return icon_kit.qicon("trs_" + step, px)
'''
    out = os.path.join(ROOT, "addons_src", "truss", "truss_icons.py")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(HEAD + body + "\n" + tail)
    print("wrote", out)


if __name__ == "__main__":
    main()
