"""
planetag.py - the three origin planes (Front, Top, Right) as the part window and the assembly window draw them: a translucent square with a thin
outline, and the letter F, T or R cut out of the square's top right corner.

The letter lies IN the plane (it is part of the plane's geometry, like lettering on glass): the fill has a hole in the shape of the letter, and the
letter's edge is outlined with the same thin line as the square.  It reads correctly from the side the plane's normal points to (the side the standard
Front / Top / Right views look from) and mirrored from behind, and it turns, shrinks and grows with the plane.  It is 8.25 % of the plane's side tall
and sits 3 % of the side from the top and the right edge.  Only the three origin planes get a letter: reference planes keep their names (Plane1 ...) and
a component's own planes are not drawn in the view.

The letter shapes are numbers (planetag_glyphs.py, made by tools/make_planetag_glyphs.py), so nothing here needs a font or another library.

How a window uses it:
    fill, edge = planetag.draw_plane(pl, pv, "Front", half_side, rgb, opacity, line_width, pickable)      # centred on the origin
"""
import numpy as np

import planetag_glyphs

# The plane (fill and outline) is drawn a few depth steps nearer to the viewer than the surface it lies in.  A part's face that lies exactly on the plane
# (a sketch on Front extruded, say) is at the very same depth as the fill, and the graphics card then picks one or the other pixel by pixel: the fill
# showed as stripes, worse the closer you zoomed.  The same amount as the reference geometry uses (part_refgeo.py).  It is in depth-buffer steps, not
# millimetres, so it holds at every zoom and moves the plane by nothing you can see.  A face on a plane therefore always carries the plane's faint tint.
DEPTH_PULL = -2.0

LETTER ={"Front": "F", "Top": "T", "Right": "R"}

# In-plane frame of each origin plane: (right, up, normal).  Right-handed (right x up = normal), the way the standard view that looks at the plane sees it:
# Front looks along +Y (normal -Y), Top looks down (normal +Z), Right looks along -X (normal +X).
FRAMES = {"Front": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0)),
          "Top": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
          "Right": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))}


def frame(name):
    """(right, up, normal) of an origin plane as arrays."""
    r, u, n = FRAMES[name]
    return np.array(r), np.array(u), np.array(n)


def to_world(name, uv, half):
    """Points (n, 2) in the plane's own units (half side = 1) -> world coordinates of the plane centred on the origin with the half side `half`."""
    r, u, _n = frame(name)
    uv = np.asarray(uv, float).reshape(-1, 2)
    return (uv[:, 0:1] * r + uv[:, 1:2] * u) * float(half)


def square_corners(name, half):
    """The four corners of the plane (world coordinates), going round."""
    return to_world(name, [(-1, -1), (1, -1), (1, 1), (-1, 1)], half)


def fill_data(name, half):
    """The translucent fill: the square with the letter cut out.  Returns (points (n, 3), faces) for pyvista (faces = [3, a, b, c, ...])."""
    g = planetag_glyphs.GLYPHS[name]
    pts = to_world(name, g["verts"], half)
    faces = np.array([[3, a, b, c] for a, b, c in g["tris"]], dtype=np.int64).ravel()
    return pts, faces


def ring_list(name, half):
    """The outline: the square, then the letter's edge (and the R's counter).  A list of closed rings, each (k, 3) with the first point repeated."""
    out = [np.vstack([square_corners(name, half), square_corners(name, half)[:1]])]
    for ring in planetag_glyphs.GLYPHS[name]["rings"]:
        p = to_world(name, ring, half)
        out.append(np.vstack([p, p[:1]]))
    return out


def edge_data(name, half):
    """The outline as (points (n, 3), lines) for pyvista (one polyline per ring)."""
    pts, lines, n0 = [], [], 0
    for r in ring_list(name, half):
        pts.append(r)
        lines += [len(r)] + list(range(n0, n0 + len(r)))
        n0 += len(r)
    return np.vstack(pts), np.array(lines, dtype=np.int64)


def draw_plane(pl, pv, name, half, rgb, opacity, line_width=1.25, pickable=False):
    """Draw one origin plane (centred on the origin, half side `half`) in plotter `pl`.  Returns (fill actor, outline actor); only the fill is pickable
    (when `pickable`), the outline never is."""
    pts, faces = fill_data(name, half)
    fill = pv.PolyData(pts, faces=faces)
    a = pl.add_mesh(fill, color=tuple(rgb), opacity=float(opacity), pickable=bool(pickable), lighting=False, reset_camera=False)
    epts, lines = edge_data(name, half)
    edge = pv.PolyData()
    edge.points = epts
    edge.lines = lines
    e = pl.add_mesh(edge, color=tuple(rgb), line_width=float(line_width), pickable=False, lighting=False, reset_camera=False)
    for act in (a, e):
        mp = act.GetMapper()
        mp.SetResolveCoincidentTopologyToPolygonOffset()
        mp.SetRelativeCoincidentTopologyPolygonOffsetParameters(DEPTH_PULL, DEPTH_PULL)
        mp.SetRelativeCoincidentTopologyLineOffsetParameters(DEPTH_PULL, DEPTH_PULL)
    return a, e
