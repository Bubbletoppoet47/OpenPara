"""
vis_glyphs.py - what the Previs 3D view draws besides the model: the ground grid, the cameras, the sun and the spot light, and the move handles.

They are drawn the way Blender draws them, so that going between the two programs feels the same (Ian's decision, VIS-5):
  camera      a pyramid from the lens to the picture frame, and the little triangle above the frame; the selected one is orange with a filled triangle
  target      a "plain axes" cross where a camera with a target lock looks, joined to the camera by a dashed line (a camera without the lock has none)
  spot light  the light icon (two rings and a dot), the cone's end with its soft-edge ring, the cone's two sides, its axis and a dashed line to the ground
  sun         the light icon with twelve rays, a line in the direction the light travels and a dashed line to the ground
  handles     three arrows (X red, Y green, Z blue, Blender's colours), three plane squares and a centre circle, drawn on top of everything

Only lines and flat surfaces are made, never a mesh from bare points: pv.PolyData(points) makes a vertex of every point, and those vertices are drawn as dots
(the "ton of dots" of the old spot light cone), so every line mesh here is made from an empty PolyData with its points and lines set (see _lines).
Every builder returns a list of (mesh, options for add_mesh).  Sizes are fractions of the model's diagonal.  No Qt here: the view and its tests use it as it is.
"""
import math

import numpy as np
import pyvista as pv

# Blender's colours: the axes, the selected object, ordinary objects, the little names
AXIS_RGB = ((1.0, 0.20, 0.32), (0.545, 0.863, 0.0), (0.157, 0.565, 1.0))
AXIS_NAMES = ("X", "Y", "Z")
SEL_COL, SEL_TEXT = "#FFAA40", "#E07B00"
CAM_COL, LIGHT_COL, TEXT_COL = "#101010", "#3a3a3a", "#222222"
BG_TOP, BG_BOTTOM = "#f3f6fa", "#cdd7e6"                  # the soft light gradient behind the scene
GRID_COL, GRID_FAR = "#b5c0d0", "#d9e0ea"                 # the grid near the middle, and as it fades away
CAM_SIZE = 0.11                                           # a camera's pyramid is about 3 of these deep
SPOT_CONE = 0.28                                          # the longest the cone of a spot light is drawn
LINE = 1.5


def unit(v):
    v = np.asarray(v, float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else v


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def mix(a, b, t):
    """a colour (hex or rgb) t of the way from a to b, as rgb."""
    a = np.array(hexrgb(a) if isinstance(a, str) else a, float)
    b = np.array(hexrgb(b) if isinstance(b, str) else b, float)
    return tuple(float(x) for x in a * (1 - t) + b * t)


def faded(col, t=0.75):
    """the colour of a thin helper line: the colour a bit toward the ground it is drawn on"""
    return mix(BG_BOTTOM, col, t)


def _lines(pairs):
    """Line segments (p, q) as one mesh with no vertex cells (so nothing can show as a dot)."""
    pts, ln = [], []
    for p, q in pairs:
        ln += [2, len(pts), len(pts) + 1]
        pts += [p, q]
    pd = pv.PolyData()
    pd.points = np.array(pts, float).reshape(-1, 3)
    pd.lines = np.array(ln, int)
    return pd


def polyline(pts, closed=False):
    pts = np.array(pts, float)
    if closed:
        pts = np.vstack([pts, pts[:1]])
    pd = pv.PolyData()
    pd.points = pts
    pd.lines = np.hstack([[len(pts)], np.arange(len(pts))])
    return pd


def _ring(c, e1, e2, r, n=48):
    return polyline([c + r * (math.cos(2 * math.pi * k / n) * e1 + math.sin(2 * math.pi * k / n) * e2) for k in range(n)], closed=True)


def _dashed(p, q, dash, gap):
    """A dashed line from p to q as segments; None when p = q."""
    p, q = np.array(p, float), np.array(q, float)
    L = float(np.linalg.norm(q - p))
    if L < 1e-9:
        return None
    d = (q - p) / L
    out, s = [], 0.0
    while s < L:
        out.append((p + d * s, p + d * min(L, s + dash)))
        s += dash + gap
    return _lines(out)


def _polygon(pts):
    pts = np.array(pts, float)
    pd = pv.PolyData()
    pd.points = pts
    pd.faces = np.hstack([[len(pts)], np.arange(len(pts))])
    return pd


def thin(pairs, col, width=LINE):
    return (_lines(pairs), dict(color=col, line_width=width, lighting=False))


class Basis:
    """The 3D view's own directions (forward, right, up), so the round things can face it."""

    def __init__(self, pos, foc, up=(0, 0, 1)):
        self.pos, self.foc = np.array(pos, float), np.array(foc, float)
        self.fw = unit(self.foc - self.pos)
        rt = np.cross(self.fw, np.array(up, float))
        self.rt = unit(rt) if np.linalg.norm(rt) > 1e-9 else unit(np.cross(self.fw, [0.0, 1.0, 0.0]))
        self.up = np.cross(self.rt, self.fw)

    @classmethod
    def of(cls, plotter):
        pos, foc, up = plotter.camera_position
        return cls(pos, foc, up)

    def dist(self):
        return float(np.linalg.norm(self.foc - self.pos))


# ---------------------------------------------------------------------------------------------------------------- the ground grid
def grid_step(diag):
    """A round grid step (1, 2 or 5 times a power of ten) of about an eighth of the model."""
    raw = max(float(diag), 1e-6) / 8.0
    k = 10.0 ** math.floor(math.log10(raw))
    return min((m * k for m in (1, 2, 5, 10)), key=lambda s: abs(math.log(s / raw)))


def grid_items(cen, diag, ax, level, sign=1.0, steps=16):
    """The ground: a fine grid on the plane across axis `ax` at height `level`, fading away from the model, and the two world axes on it in their own colours.
    Returns (items, step)."""
    step = grid_step(diag)
    ua, va = [a for a in range(3) if a != ax]
    cu, cv = round(float(cen[ua]) / step) * step, round(float(cen[va]) / step) * step
    lift = 0.0015 * diag * sign
    N = steps
    ij = np.arange(-N, N + 1)
    jj = np.arange(-N, N)
    bands = ((0.0, 5.0), (5.0, 9.0), (9.0, 13.0), (13.0, 99.0))
    fade = (1.0, 0.62, 0.34, 0.16)
    segs = [[] for _ in bands]

    def at(u, v, z):
        p = np.zeros(3)
        p[ua], p[va], p[ax] = u, v, z
        return p

    for i in ij:
        for j in jj:
            for (a, b) in (((i, j), (i, j + 1)), ((j, i), (j + 1, i))):          # one cell's edge along each direction
                r = math.hypot((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
                for bi, (lo, hi) in enumerate(bands):
                    if lo <= r < hi:
                        segs[bi].append((at(cu + a[0] * step, cv + a[1] * step, level + lift), at(cu + b[0] * step, cv + b[1] * step, level + lift)))
                        break
    out = []
    for bi, s in enumerate(segs):
        if s:
            out.append((_lines(s), dict(color=mix(GRID_FAR, GRID_COL, fade[bi]), line_width=1.0, lighting=False)))
    ext = N * step
    z2 = level + 2 * lift
    # the two world axes: the line along `ua` is where the `va` coordinate is 0, and the other way round (each in the colour of the axis it runs along)
    for axis_i, (pa, pb) in ((ua, (at(cu - ext, 0.0, z2), at(cu + ext, 0.0, z2))), (va, (at(0.0, cv - ext, z2), at(0.0, cv + ext, z2)))):
        out.append((_lines([(pa, pb)]), dict(color=mix(GRID_FAR, AXIS_RGB[axis_i], 0.85), line_width=1.6, lighting=False)))
    return out, step


# ---------------------------------------------------------------------------------------------------------------- the camera and its target
def camera_frame(c, aspect, diag):
    """(lens, forward, right, up, half height of the frame, its four corners, depth) of a camera's pyramid; None when it has no direction."""
    o, t = np.array(c["origin"], float), np.array(c["target"], float)
    L = float(np.linalg.norm(t - o))
    if L < 1e-9:
        return None
    fw = (t - o) / L
    rt = np.cross(fw, np.array(c.get("up", [0, 0, 1]), float))
    if np.linalg.norm(rt) < 1e-9:
        return None
    rt = unit(rt)
    upv = np.cross(rt, fw)
    depth = min(3.0 * CAM_SIZE * diag, 0.8 * L)
    h = depth * math.tan(math.radians(c["fov"]) / 2)
    cor = [o + fw * depth + sx * rt * h * aspect + sy * upv * h for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    return o, fw, rt, upv, h, cor, depth


def camera_triangle(c, aspect, diag):
    """The little triangle above the picture frame (the camera's 'up')."""
    f = camera_frame(c, aspect, diag)
    if f is None:
        return None
    o, fw, rt, upv, h, cor, depth = f
    hw = aspect * h
    a = o + fw * depth + upv * h * 1.12
    return [a - rt * 0.50 * hw, a + rt * 0.50 * hw, a + upv * 0.46 * h]


def camera_segments(c, aspect, diag):
    """The lines of a camera glyph (what a click can take hold of)."""
    f = camera_frame(c, aspect, diag)
    if f is None:
        return []
    o, fw, rt, upv, h, cor, depth = f
    tri = camera_triangle(c, aspect, diag)
    return [(o, k) for k in cor] + [(cor[i], cor[(i + 1) % 4]) for i in range(4)] + [(tri[i], tri[(i + 1) % 3]) for i in range(3)]


def camera_glyph(c, aspect, diag, selected):
    """Pyramid from the lens to the picture frame, the frame, and the triangle above it (filled when the camera is the selected one).  [] when it has no direction."""
    f = camera_frame(c, aspect, diag)
    if f is None:
        return []
    col = SEL_COL if selected else CAM_COL
    lw = 2.3 if selected else LINE
    tri = camera_triangle(c, aspect, diag)
    out = [thin([(f[0], k) for k in f[5]] + [(f[5][i], f[5][(i + 1) % 4]) for i in range(4)], col, lw)]
    if selected:
        out.append((_polygon(tri), dict(color=col, lighting=False)))
    out.append(thin([(tri[i], tri[(i + 1) % 3]) for i in range(3)], col, lw))
    return out


def camera_label(c, diag):
    """(where, text) of a camera's name: next to the lens, below it; a camera without a target lock says so."""
    o, t = np.array(c["origin"], float), np.array(c["target"], float)
    fw = unit(t - o)
    upv = np.array(c.get("up", [0, 0, 1]), float)
    return o - fw * 0.10 * diag - upv * 0.10 * diag, c["name"] + ("" if c.get("lock", True) else "  (free)")


def target_segments(t, diag):
    t = np.array(t, float)
    r = 0.05 * diag
    return [(t - np.eye(3)[i] * r, t + np.eye(3)[i] * r) for i in range(3)]


def target_glyph(origin, target, diag, selected):
    """The cross (Blender's plain axes empty) where a camera with a target lock looks, and the dashed line from the camera to it."""
    col = SEL_COL if selected else CAM_COL
    out = [thin(target_segments(target, diag), col, 1.8 if selected else 1.4)]
    d = _dashed(origin, target, 0.05 * diag, 0.028 * diag)
    if d is not None:
        out.append((d, dict(color=mix(BG_BOTTOM, col if selected else "#000000", 0.75), line_width=1.1, lighting=False)))
    return out


# ---------------------------------------------------------------------------------------------------------------- lights
def ground_line(P, ax, level, diag, col):
    """A dashed line from a light straight down to the ground, with a small ring where it lands."""
    g = np.array(P, float)
    g[ax] = level
    a, b = [i for i in range(3) if i != ax]
    e1, e2 = np.eye(3)[a], np.eye(3)[b]
    out = []
    d = _dashed(P, g, 0.04 * diag, 0.025 * diag)
    if d is not None:
        out.append((d, dict(color=faded(col), line_width=1.0, lighting=False)))
    out.append((_ring(g, e1, e2, 0.022 * diag, 28), dict(color=faded(col), line_width=1.2, lighting=False)))
    return out


def light_icon(P, basis, diag, col):
    """Blender's light icon: a ring with a dot in it and a fainter ring round it, facing the viewer."""
    r = 0.030 * diag
    return [(_ring(P, basis.rt, basis.up, r, 40), dict(color=col, line_width=LINE, lighting=False)),
            (_ring(P, basis.rt, basis.up, r * 1.9, 56), dict(color=mix(BG_BOTTOM, col, 0.55), line_width=1.0, lighting=False)),
            (pv.Sphere(radius=r * 0.2, center=P, theta_resolution=14, phi_resolution=14), dict(color=col, lighting=False))]


def spot_beam_length(cone, diag, dist):
    """How long the light cone is drawn: a fixed length, shorter for a wide angle (so it stays small) and never past the target.  The angle is always right."""
    tc = math.tan(math.radians(min(max(float(cone), 1.0), 85.0)))
    return min(max(0.05 * diag, min(SPOT_CONE * diag, 0.20 * diag / tc)), 0.9 * dist), tc


def spot_frame(sp, diag):
    P, tgt = np.array(sp["pos"], float), np.array(sp["target"], float)
    L = float(np.linalg.norm(tgt - P))
    if L < 1e-9:
        return None
    a = (tgt - P) / L
    e1 = np.cross(a, [0.0, 0.0, 1.0])
    if np.linalg.norm(e1) < 1e-9:
        e1 = np.cross(a, [0.0, 1.0, 0.0])
    e1 = unit(e1)
    clen, tc = spot_beam_length(sp["cone"], diag, L)
    return P, tgt, a, e1, np.cross(a, e1), clen, tc


def spot_glyph(sp, diag, basis, selected, ax=2, level=0.0, blend=0.15):
    """The spot light: the light icon, the cone's end with its soft-edge ring, the cone's two sides (as seen from here), its axis, and a line to the ground."""
    f = spot_frame(sp, diag)
    if f is None:
        return []
    P, tgt, a, e1, e2, clen, tc = f
    col = SEL_COL if selected else LIGHT_COL
    Rr = clen * tc
    C = P + a * clen
    out = light_icon(P, basis, diag, col)
    out.append((_ring(C, e1, e2, Rr, 72), dict(color=col, line_width=LINE, lighting=False)))
    if blend > 0:
        out.append((_ring(C, e1, e2, Rr * (1.0 - blend), 72), dict(color=mix(BG_BOTTOM, col, 0.7), line_width=1.0, lighting=False)))
    d = basis.fw
    m = math.hypot(float(d @ e1), float(d @ e2))
    phi = math.atan2(float(d @ e2), float(d @ e1))
    q = tc * float(a @ d)
    if m > 1e-6 and abs(q / m) <= 1.0:
        dth = math.acos(q / m)
        ths = [phi + dth, phi - dth]
    else:
        ths = [0.0, math.pi]
    out.append(thin([(P, C + (math.cos(t) * e1 + math.sin(t) * e2) * Rr) for t in ths], col))
    out.append(thin([(P, C)], faded(col), 1.0))
    out += ground_line(P, ax, level, diag, col)
    return out


def spot_segments(sp, diag):
    """What a click can take hold of: the cone's axis and its edge (the lamp itself is a point, see spot_icon_radius)."""
    f = spot_frame(sp, diag)
    if f is None:
        return []
    P, tgt, a, e1, e2, clen, tc = f
    C = P + a * clen
    Rr = clen * tc
    ring = [C + Rr * (math.cos(2 * math.pi * k / 24) * e1 + math.sin(2 * math.pi * k / 24) * e2) for k in range(25)]
    return [(P, C)] + [(ring[k], ring[k + 1]) for k in range(24)] + [(P, ring[0]), (P, ring[6]), (P, ring[12]), (P, ring[18])]


def spot_icon_radius(diag):
    return 0.030 * diag * 1.9


def sun_position(cen, v, diag):
    return np.array(cen, float) + unit(v) * 1.2 * diag


def sun_glyph(cen, v, diag, basis, ax=2, level=0.0, selected=False):
    """The sun: the light icon with twelve rays, the direction the light travels, and a line to the ground."""
    n = -unit(v)
    P = sun_position(cen, v, diag)
    col = SEL_COL if selected else LIGHT_COL
    r = 0.040 * diag
    out = [(_ring(P, basis.rt, basis.up, r, 48), dict(color=col, line_width=LINE, lighting=False)),
           (pv.Sphere(radius=r * 0.16, center=P, theta_resolution=14, phi_resolution=14), dict(color=col, lighting=False))]
    rays = []
    for k in range(12):
        ang = 2 * math.pi * k / 12
        u = math.cos(ang) * basis.rt + math.sin(ang) * basis.up
        rays.append((P + u * r * 1.35, P + u * r * 2.0 * (1.0 if k % 2 == 0 else 0.8)))
    out.append(thin(rays, col, 1.3))
    out.append(thin([(P, P + n * 0.26 * diag)], col))
    out += ground_line(P, ax, level, diag, col)
    return out


# ---------------------------------------------------------------------------------------------------------------- the move handles
HANDLE_ARROW = (0.20, 0.80)          # an arrow's shaft runs from 0.2 to 0.8 of the handles' size, its head sits at 0.92 and is 0.26 long
HANDLE_PLANE = (0.30, 0.20)          # a plane square: its centre at 0.3 on each of its two axes, 0.2 wide
HANDLE_RING = 0.150                  # the centre circle's radius


def handle_size(basis, fov_deg, frac=0.24):
    """The handles' size in the model's units: about the same on the screen whatever the zoom (24 % of the height of what the view sees, at the handles' distance)."""
    return frac * basis.dist() * math.tan(math.radians(fov_deg) / 2)


def handles_glyph(o, gl, basis, active=None):
    """Blender's move handles at o: arrows X Y Z, the three plane squares, a circle in the middle.  active: the part under the mouse (an axis 0-2, ("p", axis) for a
    plane square, "free" for the circle) is drawn lighter."""
    o = np.array(o, float)
    E = np.eye(3)
    out = []
    for i in range(3):
        j, k = [(1, 2), (2, 0), (0, 1)][i]
        c = o + (E[j] + E[k]) * HANDLE_PLANE[0] * gl
        sq = pv.Plane(center=c, direction=E[i], i_size=HANDLE_PLANE[1] * gl, j_size=HANDLE_PLANE[1] * gl)
        out.append((sq, dict(color=mix((1, 1, 1), AXIS_RGB[i], 0.85 if active == ("p", i) else 0.62), lighting=False)))
    for i in range(3):
        a = E[i]
        col = mix(AXIS_RGB[i], (1, 1, 1), 0.38) if active == i else AXIS_RGB[i]
        out.append(thin([(o + a * HANDLE_ARROW[0] * gl, o + a * HANDLE_ARROW[1] * gl)], col, 3.6 if active == i else 2.6))
        out.append((pv.Cone(center=o + a * 0.92 * gl, direction=a, height=0.26 * gl, radius=0.085 * gl, resolution=28), dict(color=col, lighting=False)))
    out.append((_ring(o, basis.rt, basis.up, HANDLE_RING * gl, 48), dict(color="#5a5a5a", line_width=1.4, lighting=False)))
    out.append((_ring(o, basis.rt, basis.up, 0.128 * gl, 48), dict(color=(1, 1, 1), line_width=3.0 if active == "free" else 2.6, lighting=False)))
    return out


def lock_line(c0, axis, length):
    """The line through the thing being moved along the axis whose key is held, in that axis's colour."""
    a = np.eye(3)[axis]
    c0 = np.array(c0, float)
    return [(_lines([(c0 - a * length, c0 + a * length)]), dict(color=AXIS_RGB[axis], line_width=1.8, lighting=False))]
