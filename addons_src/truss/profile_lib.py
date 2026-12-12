"""The profile library of the Truss Generator: families, shapes, sizes, and the drawing of every section.  No Qt, no build123d: the build (`truss_core._face`) and the pictures on the
shape cards both read the same drawing (`ops`), so what is shown is what is built.

A profile in a truss project is {"kind", "params", ...}: the kind is one of `truss_core.PROFILES` and the params are its numbers (mm, or formulas).  The library adds, on top of that,
what the picker needs: a FAMILY holds SHAPES (a shape is a kind with its own list of SIZES, each size a set of params), and a profile may remember which shape and size it was picked from
(`"lib": {"shape": key, "size": label}`); a profile from before the library has no `lib` and the shape is worked out from its kind.

The drawing is a list of operations in the plane across the member: x across the truss plane, y out of it (y up):
    (mode, "rect", cx, cy, w, h)   (mode, "rrect", cx, cy, w, h, r)   (mode, "circle", cx, cy, d)   (mode, "poly", [(x, y), ...])      mode: "add" or "sub"
Adds come first.  Sections are drawn in their plain form (no root fillets): the area of a drawn section is a little under the published one (a few per cent for rolled steel shapes);
the T-slot sections are fitted so that the area and the second moments of area match the published ones (see `test_truss_lib.py`)."""
import math
from fractions import Fraction

IN = 25.4
FAMILIES = ["Tube & pipe", "Solid", "Structural", "Extrusions"]


def mm(x_in):
    return round(x_in * IN, 3)


def ifmt(x):
    """Inches as a person writes them: 1/8, 1 1/2, 0.083, 6."""
    f = Fraction(x).limit_denominator(32)
    if abs(float(f) - x) < 1e-6:
        w, r = divmod(f.numerator, f.denominator)
        if r == 0:
            return str(w)
        return f"{w} {r}/{f.denominator}" if w else f"{r}/{f.denominator}"
    return f"{x:g}"


def mfmt(x):
    return f"{x:g}"


# ---------------------------------------------------------------------------------------------------- the drawing of a section
def _tslot_cavity(face, slot, lip, pocket, depth):
    """One T-slot cut into a face at distance `face` from the middle of the cell, face up (+y): the throat, then the pocket that widens under the lips and narrows to its floor."""
    fw = pocket * 0.5
    return [(-slot / 2, face), (slot / 2, face), (slot / 2, face - lip), (pocket / 2, face - lip), (fw / 2, face - depth), (-fw / 2, face - depth), (-pocket / 2, face - lip), (-slot / 2, face - lip)]


def _rot(pts, deg, cx, cy):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in pts]


def tslot_ops(p):
    """A T-slot extrusion: a grid of cells (nx by ny, one cell is the 'pitch' of the series), a T-slot in every face that lies on the outside, a bore in the middle of each cell, a small hole
    in each outer corner, and, between two cells, one hollow cavity (a long hexagon: cav_w along the line the cells share, cav_e across it at its ends, cav_h across it in the middle)."""
    w, h = float(p["w"]), float(p["h"])
    pitch = max(float(p["pitch"]), 1e-6)
    nx, ny = max(1, round(w / pitch)), max(1, round(h / pitch))
    cw, ch = w / nx, h / ny
    slot, lip, pocket, depth = float(p["slot"]), float(p["lip"]), float(p["pocket"]), float(p["depth"])
    bore, corner = float(p["bore"]), float(p["corner"])
    cav_w, cav_h = float(p.get("cav_w", 0) or 0), float(p.get("cav_h", 0) or 0)
    out = [("add", "rect", 0.0, 0.0, w, h)]
    for i in range(nx):
        for j in range(ny):
            cx, cy = -w / 2 + cw * (i + 0.5), -h / 2 + ch * (j + 0.5)
            for deg, outer, face in ((0, j == ny - 1, ch / 2), (180, j == 0, ch / 2), (-90, i == nx - 1, cw / 2), (90, i == 0, cw / 2)):
                if outer:
                    out.append(("sub", "poly", _rot(_tslot_cavity(face, slot, lip, pocket, depth), deg, cx, cy)))
            if bore > 0:
                out.append(("sub", "circle", cx, cy, bore))
            if corner > 0:
                for sx in (-1, 1):
                    for sy in (-1, 1):
                        if (sx < 0 and i == 0 or sx > 0 and i == nx - 1) and (sy < 0 and j == 0 or sy > 0 and j == ny - 1):
                            out.append(("sub", "circle", cx + sx * (cw / 2 - lip - corner / 2), cy + sy * (ch / 2 - lip - corner / 2), corner))
    if cav_w > 0 and cav_h > 0:
        c = max(min(pitch / 2 - depth, cav_w / 2), 0.0)             # half the width of a core: the pocket floors of the two cells beside it
        e = float(p.get("cav_e", 0) or 0) or cav_h                  # the height of the hollow at its two ends (the same as in the middle when not given)
        hexa = [(-cav_w / 2, -e / 2), (-c, -cav_h / 2), (c, -cav_h / 2), (cav_w / 2, -e / 2), (cav_w / 2, e / 2), (c, cav_h / 2), (-c, cav_h / 2), (-cav_w / 2, e / 2)]
        for i in range(nx):
            for j in range(1, ny):                                  # cells stacked along y: the line they share runs along x
                out.append(("sub", "poly", [(-w / 2 + cw * (i + 0.5) + u, -h / 2 + ch * j + v) for u, v in hexa]))
        for i in range(1, nx):
            for j in range(ny):                                     # cells side by side: the line they share runs along y
                out.append(("sub", "poly", [(-w / 2 + cw * i + v, -h / 2 + ch * (j + 0.5) + u) for u, v in hexa]))
    return out


def ops(kind, p):
    """The drawing of a section of this kind with these numbers (mm)."""
    p = {k: float(v) for k, v in p.items()}
    if kind == "rect_tube":
        out = [("add", "rect", 0.0, 0.0, p["w"], p["h"])]
        if p["t"] > 0 and p["w"] - 2 * p["t"] > 0 and p["h"] - 2 * p["t"] > 0:
            out.append(("sub", "rect", 0.0, 0.0, p["w"] - 2 * p["t"], p["h"] - 2 * p["t"]))
        return out
    if kind == "rounded_tube":
        r = min(max(p["r"], 0.0), min(p["w"], p["h"]) / 2 - 0.05)
        out = [("add", "rrect", 0.0, 0.0, p["w"], p["h"], r)]
        if p["t"] > 0 and p["w"] - 2 * p["t"] > 0 and p["h"] - 2 * p["t"] > 0:
            out.append(("sub", "rrect", 0.0, 0.0, p["w"] - 2 * p["t"], p["h"] - 2 * p["t"], max(r - p["t"], 0.0)))
        return out
    if kind == "round_tube":
        out = [("add", "circle", 0.0, 0.0, p["d"])]
        if p["t"] > 0 and p["d"] - 2 * p["t"] > 0:
            out.append(("sub", "circle", 0.0, 0.0, p["d"] - 2 * p["t"]))
        return out
    if kind == "rect_bar":
        return [("add", "rect", 0.0, 0.0, p["w"], p["h"])]
    if kind == "round_bar":
        return [("add", "circle", 0.0, 0.0, p["d"])]
    if kind == "flat_bar":
        return [("add", "rect", 0.0, 0.0, p["w"], p["t"])]
    if kind == "angle":
        a, b, t = p["a"], p["b"], p["t"]
        x0, y0 = -a / 2, -b / 2
        return [("add", "poly", [(x0, y0), (x0 + a, y0), (x0 + a, y0 + t), (x0 + t, y0 + t), (x0 + t, y0 + b), (x0, y0 + b)])]
    if kind == "channel":                                           # depth h along x, flange width b along y, the web on the -y side, opening toward +y
        h, b, tw, tf = p["h"], p["b"], p["tw"], p["tf"]
        return [("add", "rect", 0.0, -b / 2 + tw / 2, h, tw), ("add", "rect", -(h / 2 - tf / 2), 0.0, tf, b), ("add", "rect", h / 2 - tf / 2, 0.0, tf, b)]
    if kind == "ibeam":                                             # depth h along x (the web lies in the truss plane), flange width b along y
        h, b, tw, tf = p["h"], p["b"], p["tw"], p["tf"]
        return [("add", "rect", 0.0, 0.0, h, tw), ("add", "rect", -(h / 2 - tf / 2), 0.0, tf, b), ("add", "rect", h / 2 - tf / 2, 0.0, tf, b)]
    if kind == "tee":                                               # the flange on the -x side, the stem pointing toward +x
        h, b, tw, tf = p["h"], p["b"], p["tw"], p["tf"]
        return [("add", "rect", 0.0, 0.0, h, tw), ("add", "rect", -(h / 2 - tf / 2), 0.0, tf, b)]
    if kind == "tslot":
        return tslot_ops(p)
    raise ValueError(f"unknown profile {kind}")


def outline(kind, p):
    """What another member is cut against when it butts on this one: the section with no hollow.  Tubes are filled; the open shapes (angle, tee) are their own shape;
    channel, I-beam and T-slot are the plain outside rectangle, so an end sits square on the outside face."""
    p = {k: float(v) for k, v in p.items()}
    if kind in ("rect_tube", "rect_bar"):
        return [("add", "rect", 0.0, 0.0, p["w"], p["h"])]
    if kind == "rounded_tube":
        r = min(max(p["r"], 0.0), min(p["w"], p["h"]) / 2 - 0.05)
        return [("add", "rrect", 0.0, 0.0, p["w"], p["h"], r)]
    if kind in ("round_tube", "round_bar"):
        return [("add", "circle", 0.0, 0.0, p["d"])]
    if kind in ("channel", "ibeam"):
        return [("add", "rect", 0.0, 0.0, p["h"], p["b"])]
    if kind == "tslot":
        return [("add", "rect", 0.0, 0.0, p["w"], p["h"])]
    return [o for o in ops(kind, p) if o[0] == "add"]


# ---------------------------------------------------------------------------------------------------- what each box means
LABELS = {
    "rect_tube": {"w": ("Width", "Across the truss plane."), "h": ("Height", "Out of the truss plane."), "t": ("Wall", "")},
    "rounded_tube": {"w": ("Width", "Across the truss plane."), "h": ("Height", "Out of the truss plane."), "t": ("Wall", ""), "r": ("Corner radius", "Outside radius of the corners.")},
    "round_tube": {"d": ("Outside diameter", ""), "t": ("Wall", "")},
    "round_bar": {"d": ("Diameter", "")},
    "rect_bar": {"w": ("Width", "Across the truss plane."), "h": ("Height", "Out of the truss plane.")},
    "flat_bar": {"w": ("Width", "Across the truss plane."), "t": ("Thickness", "")},
    "angle": {"a": ("Leg across the plane", "The leg that lies across the truss plane."), "b": ("Leg out of the plane", "The leg that stands out of the truss plane."), "t": ("Thickness", "")},
    "channel": {"h": ("Depth", "Back to back of the flanges (the web lies in the truss plane)."), "b": ("Flange width", ""), "tw": ("Web thickness", ""), "tf": ("Flange thickness", "Average thickness: the flanges are drawn parallel.")},
    "ibeam": {"h": ("Depth", "Outside to outside of the flanges (the web lies in the truss plane)."), "b": ("Flange width", ""), "tw": ("Web thickness", ""), "tf": ("Flange thickness", "Average thickness: the flanges are drawn parallel.")},
    "tee": {"h": ("Depth", "Back of the flange to the end of the stem."), "b": ("Flange width", ""), "tw": ("Stem thickness", ""), "tf": ("Flange thickness", "")},
    "tslot": {"w": ("Width", "Across the truss plane."), "h": ("Height", "Out of the truss plane."), "slot": ("Slot opening", "The throat of each T-slot."), "bore": ("Centre bore", "The hole in the middle of each cell."),
              "pitch": ("Cell size", "One cell of the series: the size of a single-slot-per-face section (20 for a 2020)."), "lip": ("Lip thickness", "How deep the throat of the slot is."),
              "pocket": ("Pocket width", "The width of the T-slot under the lips."), "depth": ("Slot depth", "From the face to the floor of the slot."),
              "corner": ("Corner hole", "Diameter of the small hole in each outer corner (0: none)."), "cav_w": ("Cavity along", "Between two cells: the hollow's size along the line they share (0: none)."),
              "cav_e": ("Cavity at the ends", "Between two cells: the hollow's size across that line, at its two ends."), "cav_h": ("Cavity across", "Between two cells: the hollow's size across that line, in the middle.")},
}
ADVANCED = {"tslot": ("pitch", "lip", "pocket", "depth", "corner", "cav_w", "cav_e", "cav_h")}


# ---------------------------------------------------------------------------------------------------- the sizes
def _tube_label(w, h, t):
    return f"{ifmt(w)} x {ifmt(h)} x {ifmt(t)} in"


def _rect_tube_sizes(rounded=False):
    out = []
    inch = [(1, 1, (1 / 16, 1 / 8)), (1.25, 1.25, (1 / 8,)), (1.5, 1.5, (1 / 8, 3 / 16)), (2, 2, (1 / 8, 3 / 16, 1 / 4)), (2.5, 2.5, (3 / 16, 1 / 4)), (3, 3, (3 / 16, 1 / 4)),
            (4, 4, (3 / 16, 1 / 4, 3 / 8)), (5, 5, (1 / 4, 3 / 8)), (6, 6, (1 / 4, 3 / 8)),
            (2, 1, (1 / 8,)), (3, 1, (1 / 8,)), (3, 2, (1 / 8, 3 / 16, 1 / 4)), (4, 2, (3 / 16, 1 / 4)), (4, 3, (1 / 4,)), (6, 2, (1 / 4,)), (6, 4, (1 / 4, 3 / 8))]
    for w, h, walls in inch:
        for t in walls:
            p = {"w": mm(w), "h": mm(h), "t": mm(t)}
            if rounded:
                p["r"] = round(2 * p["t"], 2)
            out.append((_tube_label(w, h, t), p))
    metric = [(20, 20, 2), (25, 25, 2), (30, 30, 2), (40, 40, 2), (40, 40, 3), (50, 50, 3), (60, 60, 3), (80, 80, 4), (100, 100, 4), (40, 20, 2), (50, 30, 3), (60, 40, 3), (80, 40, 3), (100, 50, 4)]
    for w, h, t in metric:
        p = {"w": float(w), "h": float(h), "t": float(t)}
        if rounded:
            p["r"] = float(2 * t)
        out.append((f"{w} x {h} x {t} mm", p))
    return out


def _round_tube_sizes():
    out = []
    for od in (0.75, 1, 1.25, 1.5, 1.75, 2, 2.5, 3, 3.5, 4):
        for t in (0.065, 0.083, 0.12, 0.1875):
            if t * 4 <= od:
                out.append((f"{ifmt(od)} x {ifmt(t)} in", {"d": mm(od), "t": mm(t)}))
    for d, t in ((20, 2), (25, 2), (30, 2), (40, 2), (40, 3), (50, 3), (60, 3), (76, 3), (89, 3)):
        out.append((f"{d} x {t} mm", {"d": float(d), "t": float(t)}))
    return out


PIPE = [("1/2", 0.840, 0.109, 0.147), ("3/4", 1.050, 0.113, 0.154), ("1", 1.315, 0.133, 0.179), ("1 1/4", 1.660, 0.140, 0.191), ("1 1/2", 1.900, 0.145, 0.200), ("2", 2.375, 0.154, 0.218),
        ("2 1/2", 2.875, 0.203, 0.276), ("3", 3.500, 0.216, 0.300), ("3 1/2", 4.000, 0.226, 0.318), ("4", 4.500, 0.237, 0.337), ("5", 5.563, 0.258, 0.375), ("6", 6.625, 0.280, 0.432),
        ("8", 8.625, 0.322, 0.500)]                               # ASME B36.10: nominal size, outside diameter, wall of schedule 40, wall of schedule 80 (inches)


def _pipe_sizes():
    return [(f"NPS {nps} - Sch {sch}", {"d": mm(od), "t": mm(t)}) for nps, od, w40, w80 in PIPE for sch, t in ((40, w40), (80, w80))]


def _round_bar_sizes():
    out = [(f"{ifmt(d)} in", {"d": mm(d)}) for d in (0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1, 1.25, 1.5, 2, 2.5, 3)]
    return out + [(f"{d} mm", {"d": float(d)}) for d in (6, 8, 10, 12, 16, 20, 25, 30, 40, 50)]


def _rect_bar_sizes():
    out = [(f"{ifmt(s)} x {ifmt(s)} in", {"w": mm(s), "h": mm(s)}) for s in (0.25, 0.375, 0.5, 0.625, 0.75, 1, 1.25, 1.5, 2)]
    out += [(f"{ifmt(w)} x {ifmt(h)} in", {"w": mm(w), "h": mm(h)}) for w, h in ((1, 0.5), (1.5, 0.75), (2, 1), (3, 2))]
    out += [(f"{s} x {s} mm", {"w": float(s), "h": float(s)}) for s in (10, 12, 16, 20, 25, 30, 40, 50)]
    return out


def _flat_bar_sizes():
    out = []
    for t, widths in ((1 / 8, (1, 1.25, 1.5, 2, 3, 4)), (3 / 16, (1, 1.5, 2)), (1 / 4, (1, 1.5, 2, 3, 4, 6)), (3 / 8, (2, 3, 4)), (1 / 2, (2, 3, 4))):
        out += [(f"{ifmt(w)} x {ifmt(t)} in", {"w": mm(w), "t": mm(t)}) for w in widths]
    return out + [(f"{w} x {t} mm", {"w": float(w), "t": float(t)}) for w, t in ((20, 3), (25, 3), (30, 4), (40, 5), (50, 5), (50, 6), (60, 6), (80, 8), (100, 10))]


def _angle_sizes():
    legs = [(1, 1, (1 / 8,)), (1.5, 1.5, (1 / 8, 3 / 16)), (2, 2, (1 / 8, 3 / 16, 1 / 4, 3 / 8)), (2.5, 2.5, (1 / 4, 3 / 8)), (3, 3, (1 / 4, 3 / 8, 1 / 2)), (4, 4, (1 / 4, 3 / 8, 1 / 2)),
            (5, 5, (3 / 8, 1 / 2)), (6, 6, (3 / 8, 1 / 2)), (3, 2, (3 / 16, 1 / 4, 3 / 8)), (3.5, 2.5, (1 / 4,)), (4, 3, (1 / 4, 3 / 8)), (5, 3, (1 / 4, 3 / 8)), (6, 4, (3 / 8,))]
    out = [(f"L{ifmt(a)}x{ifmt(b)}x{ifmt(t)}", {"a": mm(a), "b": mm(b), "t": mm(t)}) for a, b, ts in legs for t in ts]
    return out + [(f"{a} x {a} x {t} mm", {"a": float(a), "b": float(a), "t": float(t)}) for a, t in ((20, 3), (25, 3), (30, 3), (40, 4), (50, 5), (60, 6), (75, 6))]


# AISC: designation, depth, flange width, web thickness, flange thickness, area (inches).  The channel flange thickness is the average one (the flanges are drawn parallel).
W_SHAPES = [("W4x13", 4.16, 4.06, 0.28, 0.345, 3.83), ("W6x12", 6.03, 4.00, 0.23, 0.28, 3.55), ("W6x15", 5.99, 5.99, 0.23, 0.26, 4.43), ("W8x18", 8.14, 5.25, 0.23, 0.33, 5.26),
            ("W8x31", 8.00, 7.995, 0.285, 0.435, 9.13), ("W10x22", 10.17, 5.75, 0.24, 0.36, 6.49), ("W10x33", 9.73, 7.96, 0.29, 0.435, 9.71), ("W12x26", 12.22, 6.49, 0.23, 0.38, 7.65),
            ("W12x35", 12.50, 6.56, 0.30, 0.52, 10.3)]
C_SHAPES = [("C3x4.1", 3, 1.41, 0.17, 0.273, 1.21), ("C4x5.4", 4, 1.584, 0.184, 0.296, 1.59), ("C5x6.7", 5, 1.75, 0.19, 0.32, 1.97), ("C6x8.2", 6, 1.92, 0.2, 0.343, 2.4),
            ("C8x11.5", 8, 2.26, 0.22, 0.39, 3.38), ("C10x15.3", 10, 2.6, 0.24, 0.436, 4.49), ("C12x20.7", 12, 2.942, 0.282, 0.501, 6.09)]
IPE = [("IPE 100", 100, 55, 4.1, 5.7, 10.32), ("IPE 120", 120, 64, 4.4, 6.3, 13.21), ("IPE 140", 140, 73, 4.7, 6.9, 16.43), ("IPE 160", 160, 82, 5.0, 7.4, 20.09), ("IPE 180", 180, 91, 5.3, 8.0, 23.95),
       ("IPE 200", 200, 100, 5.6, 8.5, 28.48), ("IPE 220", 220, 110, 5.9, 9.2, 33.37), ("IPE 240", 240, 120, 6.2, 9.8, 39.12), ("IPE 270", 270, 135, 6.6, 10.2, 45.95),
       ("IPE 300", 300, 150, 7.1, 10.7, 53.81)]                       # EN 10365: designation, h, b, tw, tf (mm), area (cm2)
HEB = [("HEB 100", 100, 100, 6, 10, 20.8), ("HEB 120", 120, 120, 6.5, 11, 27.2), ("HEB 140", 140, 140, 7, 12, 34.4), ("HEB 160", 160, 160, 8, 13, 43.4), ("HEB 180", 180, 180, 8.5, 14, 52.2),
       ("HEB 200", 200, 200, 9, 15, 62.5), ("HEB 220", 220, 220, 9.5, 16, 72.8), ("HEB 240", 240, 240, 10, 17, 84.8), ("HEB 260", 260, 260, 10, 17.5, 94.8),
       ("HEB 280", 280, 280, 10.5, 18, 105.0), ("HEB 300", 300, 300, 11, 19, 119.0)]      # the last number is the mass in kg/m (the area is not on the page that was used)


def _ibeam_sizes():
    out = [(n, {"h": mm(d), "b": mm(b), "tw": mm(tw), "tf": mm(tf)}) for n, d, b, tw, tf, _a in W_SHAPES]
    out += [(n, {"h": float(h), "b": float(b), "tw": float(tw), "tf": float(tf)}) for n, h, b, tw, tf, _a in IPE]
    return out + [(n, {"h": float(h), "b": float(b), "tw": float(tw), "tf": float(tf)}) for n, h, b, tw, tf, _m in HEB]


def _channel_sizes():
    return [(n, {"h": mm(d), "b": mm(b), "tw": mm(tw), "tf": mm(tf)}) for n, d, b, tw, tf, _a in C_SHAPES]


def _tee_sizes():
    out = []
    for n, d, b, tw, tf, _a in W_SHAPES:
        depth, wt = n[1:].split("x")                                # WT is half of a W: depth d/2, mass/2
        out.append((f"WT{ifmt(float(depth) / 2) if float(depth) % 2 else int(float(depth) / 2)}x{float(wt) / 2:g}  (half of {n})", {"h": mm(d / 2), "b": mm(b), "tw": mm(tw), "tf": mm(tf)}))
    return out


# T-slot series: the cell (pitch), the slot opening and the bore, and the numbers that make the drawn section match the published area and second moments of area (see test_truss_lib.py).
# dbl: the hollow between two cells (along the shared line, across it at the ends, across it in the middle).  Every section is one piece with webs of 0.8 mm or more.
TSLOT_SERIES = {
    "10": dict(pitch=25.4, slot=6.5, lip=2.05, pocket=13.96, depth=8.36, bore=4.2, corner=3.18, dbl=(19.57, 6.02, 15.15)),
    "15": dict(pitch=38.1, slot=8.2, lip=2.5, pocket=19.64, depth=12.10, bore=6.6, corner=2.89, dbl=(26.51, 7.6, 22.2)),
    "20": dict(pitch=20.0, slot=6.0, lip=1.62, pocket=10.11, depth=6.88, bore=4.2, corner=2.93, dbl=(15.72, 8.59, 12.06)),
    "30": dict(pitch=30.0, slot=8.0, lip=1.52, pocket=20.25, depth=9.34, bore=6.8, corner=3.04, dbl=(22.73, 6.75, 17.14)),
    "40": dict(pitch=40.0, slot=8.0, lip=3.0, pocket=19.59, depth=12.78, bore=6.8, corner=2.44, dbl=(30.03, 8.44, 22.58)),
    "45": dict(pitch=45.0, slot=10.0, lip=2.02, pocket=28.74, depth=13.65, bore=8.5, corner=6.34, dbl=None),
}


def tslot_params(series, nx, ny):
    s = TSLOT_SERIES[series]
    p = {"w": round(s["pitch"] * nx, 3), "h": round(s["pitch"] * ny, 3)}
    p.update({k: s[k] for k in ("pitch", "slot", "lip", "pocket", "depth", "bore", "corner")})
    d = s["dbl"] if nx * ny > 1 and s["dbl"] else (0.0, 0.0, 0.0)
    p["cav_w"], p["cav_e"], p["cav_h"] = d
    return p


def _tslot_metric_sizes():
    return [(f"{n} - {nx * int(float(TSLOT_SERIES[ser]['pitch']))} x {ny * int(float(TSLOT_SERIES[ser]['pitch']))} mm", tslot_params(ser, nx, ny))
            for n, ser, nx, ny in (("2020", "20", 1, 1), ("2040", "20", 1, 2), ("3030", "30", 1, 1), ("3060", "30", 1, 2), ("4040", "40", 1, 1), ("4080", "40", 1, 2), ("4545", "45", 1, 1))]


def _tslot_inch_sizes():
    return [("1010 - 1 x 1 in", tslot_params("10", 1, 1)), ("1020 - 1 x 2 in", tslot_params("10", 1, 2)), ("1515 - 1 1/2 x 1 1/2 in", tslot_params("15", 1, 1)), ("1530 - 1 1/2 x 3 in", tslot_params("15", 1, 2))]


def _shape(family, label, kind, sizes, default, tip="", note=""):
    return {"family": family, "label": label, "kind": kind, "sizes": sizes, "default": default, "tip": tip, "note": note}


SHAPES = {
    "rect_tube": _shape("Tube & pipe", "Square / rectangular tube", "rect_tube", _rect_tube_sizes(), "2 x 2 x 3/16 in", "Hollow, square or rectangular, sharp corners."),
    "rounded_tube": _shape("Tube & pipe", "Rounded-corner tube", "rounded_tube", _rect_tube_sizes(True), "2 x 2 x 3/16 in", "Hollow, square or rectangular, outside corners rounded (as cold-formed structural tube is)."),
    "round_tube": _shape("Tube & pipe", "Round tube", "round_tube", _round_tube_sizes(), "2 x 0.083 in", "Hollow round tube, by outside diameter and wall."),
    "pipe": _shape("Tube & pipe", "Pipe", "round_tube", _pipe_sizes(), "NPS 2 - Sch 40", "Round pipe by nominal size and schedule (ASME B36.10)."),
    "round_bar": _shape("Solid", "Round bar", "round_bar", _round_bar_sizes(), "1 in", "Solid round."),
    "rect_bar": _shape("Solid", "Square / rectangular bar", "rect_bar", _rect_bar_sizes(), "1 x 1 in", "Solid square or rectangle."),
    "flat_bar": _shape("Solid", "Flat bar", "flat_bar", _flat_bar_sizes(), "2 x 1/4 in", "Solid, wide and thin."),
    "angle": _shape("Structural", "Angle (L)", "angle", _angle_sizes(), "L2x2x1/4", "Two legs at a right angle; equal or unequal."),
    "channel": _shape("Structural", "Channel (C)", "channel", _channel_sizes(), "C6x8.2", "Web and two flanges (American standard channel, flanges drawn parallel).", "Flanges are drawn parallel and without root fillets, so the area is a few per cent under the published one. Another member butts against the outside rectangle."),
    "ibeam": _shape("Structural", "I-beam / wide flange", "ibeam", _ibeam_sizes(), "W8x31", "W shapes, IPE and HEB (flanges drawn parallel, no root fillets).", "Flanges are drawn parallel and without root fillets, so the area is a few per cent under the published one. Another member butts against the outside rectangle."),
    "tee": _shape("Structural", "Tee", "tee", _tee_sizes(), "WT4x15.5  (half of W8x31)", "Flange and stem; the tees cut from W shapes.", "Drawn without root fillets, so the area is a few per cent under the published one."),
    "tslot_m": _shape("Extrusions", "T-slot, metric", "tslot", _tslot_metric_sizes(), "2020 - 20 x 20 mm", "Aluminum T-slot framing, 20, 30, 40 and 45 series.", "Drawn to match the published area and stiffness of the real section; the slot details are close, not the maker's drawing. Another member butts against the outside rectangle. 3030 has no published figure to check against."),
    "tslot_i": _shape("Extrusions", "T-slot, inch (80/20)", "tslot", _tslot_inch_sizes(), "1010 - 1 x 1 in", "Aluminum T-slot framing, 10 and 15 series (inch).", "Drawn to match the published area and stiffness of the real section; the slot details are close, not the maker's drawing. Another member butts against the outside rectangle."),
}
DEFAULT_SHAPE = {"rect_tube": "rect_tube", "rounded_tube": "rounded_tube", "round_tube": "round_tube", "round_bar": "round_bar", "rect_bar": "rect_bar", "flat_bar": "flat_bar", "angle": "angle",
                 "channel": "channel", "ibeam": "ibeam", "tee": "tee", "tslot": "tslot_m"}


def shapes_of(family):
    return [k for k, s in SHAPES.items() if s["family"] == family]


def size_params(shape, label):
    for lb, p in SHAPES[shape]["sizes"]:
        if lb == label:
            return dict(p)
    return None


def default_params(shape):
    s = SHAPES[shape]
    return size_params(shape, s["default"]) or dict(s["sizes"][0][1])


def _same(a, b):
    try:
        return all(abs(float(a[k]) - float(b[k])) < 1e-6 for k in b)
    except (KeyError, TypeError, ValueError):
        return False


def size_of(shape, params):
    """The label of the size whose numbers these are, or None (a custom size)."""
    for lb, p in SHAPES[shape]["sizes"]:
        if _same(params, p):
            return lb
    return None


def shape_of(prof):
    """The shape a profile was picked from: what it remembers, else the first shape of its kind."""
    lib = prof.get("lib") or {}
    if lib.get("shape") in SHAPES and SHAPES[lib["shape"]]["kind"] == prof.get("kind"):
        return lib["shape"]
    if prof.get("kind") == "round_tube":                           # a round tube that is a pipe size is a pipe only if it was picked as one
        return "round_tube"
    return DEFAULT_SHAPE.get(prof.get("kind"))
