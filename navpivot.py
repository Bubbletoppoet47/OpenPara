"""
navpivot.py - how a 3D view turns and zooms, SolidWorks style.  Plain numpy (no Qt, no window): nav.py (the mouse), the part window, the assembly
and the other 3D viewers use it.

    rotate_about(cam, pivot, dx, dy)     turn the camera about a point of the model (it stays where it is on the screen), not about the view's centre
    zoom_plan(pos, fp, f, ray, hit, size)  where the camera goes for one zoom step: toward the surface under the cursor, in steps that never shrink to nothing
    choose(candidates)                   which of several features is nearest on the screen (ties: point, then edge, then face, then body)
    ring_probe(cx, cy, rmax, probe)      the nearest pixel around the cursor where probe(x, y) finds something
    Feature                              what the view turns about: its kind, its centre (a point in the world) and whatever the window needs to draw it
    bbox_centre(points), area_centroid(points, tris), mesh_cells_centroid(mesh, cells)

The window decides what a "feature" is (a corner, an edge, a face or a whole body of a part or of a component); this module does the maths.
"""
import math
import time

import numpy as np

ORBIT_DEG_PER_PX = 0.35          # how far the view turns for one pixel of a middle-button drag (the same as before)
ZOOM_FLOOR = 0.05                # a wheel notch moves as if the surface were at least this fraction of the model's size away (so it never crawls)
NEAR_STOP = 0.003                # the camera stops this fraction of the model's size from the surface it zooms at (about the near clipping plane)
NEAR_TOL = 0.002                 # the renderer's near clipping tolerance (VTK's default is 0.01: geometry closer than 1 % of the depth range was cut off)
TIE_PX = 2.0                     # two features this close (pixels) in distance count as equally near; the lower rank wins
RANK = {"point": 0, "vertex": 0, "edge": 1, "face": 2, "body": 3}


# ------------------------------------------------------------------------------------------------------------ small vector helpers
def unit(v):
    v = np.asarray(v, float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-15 else v


def _rod(v, k, deg):
    """The vector v turned about the axis k (any length) by deg degrees (right-handed)."""
    k = unit(k)
    t = math.radians(deg)
    return v * math.cos(t) + np.cross(k, v) * math.sin(t) + k * float(k @ v) * (1.0 - math.cos(t))


def bbox_centre(points):
    """The middle of the box around some points: the middle of a straight edge, the centre of a circle, the middle of a body."""
    p = np.asarray(points, float).reshape(-1, 3)
    return (p.min(axis=0) + p.max(axis=0)) / 2.0


def area_centroid(points, tris):
    """The centroid of a surface made of triangles (points (N, 3), tris (M, 3) of point numbers), weighted by area."""
    P = np.asarray(points, float)
    T = np.asarray(tris, int).reshape(-1, 3)
    if len(T) == 0:
        return bbox_centre(P)
    a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    cen = (a + b + c) / 3.0
    tot = float(area.sum())
    if tot <= 1e-18:
        return cen.mean(axis=0)
    return (area[:, None] * cen).sum(axis=0) / tot


def mesh_cells_centroid(mesh, cells):
    """The area centroid of some cells of a pyvista mesh (a face of a part).  Line cells that sit in the same mesh have no area and do not count."""
    sub = mesh.extract_cells(np.asarray(cells, int))
    try:
        surf = sub.extract_surface(algorithm="dataset_surface").triangulate()      # (named, so newer pyvista does not warn)
    except TypeError:
        surf = sub.extract_surface().triangulate()
    f = np.asarray(surf.faces)
    if f.size == 0:
        return bbox_centre(sub.points)
    return area_centroid(np.asarray(surf.points), f.reshape(-1, 4)[:, 1:])


# ------------------------------------------------------------------------------------------------------------ turning
def rotate_about(cam, pivot, dx, dy, deg_per_px=ORBIT_DEG_PER_PX):
    """Turn the camera (a vtkCamera) about `pivot` for a mouse move of (dx, dy) pixels: left / right about the view's up direction, up / down about its
    sideways direction.  The whole camera turns as one piece, so the pivot stays exactly where it is on the screen.  With pivot at the focal point this
    is the same as cam.Azimuth(-dx * k); cam.Elevation(-dy * k) (the way the view turned before)."""
    P = np.asarray(pivot, float)
    pos, fp, up = np.array(cam.GetPosition()), np.array(cam.GetFocalPoint()), unit(cam.GetViewUp())
    a, e = -dx * deg_per_px, -dy * deg_per_px
    p, f = _rod(pos - P, up, a), _rod(fp - P, up, a)
    fwd = unit(f - p)
    axis = -unit(np.cross(fwd, up))
    p, f = _rod(p, axis, e), _rod(f, axis, e)
    cam.SetPosition(*(P + p))
    cam.SetFocalPoint(*(P + f))
    cam.OrthogonalizeViewUp()


# ------------------------------------------------------------------------------------------------------------ zooming
def zoom_plan(pos, fp, f, ray, hit, size):
    """Where the camera and its focal point go for one zoom step (f > 1 in, f < 1 out), as (position, focal point).

    The camera moves along the ray through the cursor, so the point under the cursor stays under the cursor.  With a surface under the cursor
    (`hit`, a world point) the step is a part of the way to it; without one (empty space) it is a part of the focal distance, and the camera simply
    travels forward.  No step is smaller than it would be for a surface ZOOM_FLOOR * size away, so the zoom does not slow to a crawl as the camera
    nears something; the camera does stop NEAR_STOP * size from a surface.  The focal plane is moved to go through the surface point, so panning
    and the next zoom measure from what you are looking at.
    size: the diagonal of what is in view."""
    pos, fp = np.asarray(pos, float), np.asarray(fp, float)
    view = fp - pos
    fdist = float(np.linalg.norm(view))
    vdir = view / fdist if fdist > 1e-15 else np.array([0.0, 0.0, -1.0])
    ray = unit(ray)
    floor_d = max(ZOOM_FLOOR * size, 1e-9)
    stop = NEAR_STOP * size
    if hit is not None:
        v = np.asarray(hit, float) - pos
        d = float(np.linalg.norm(v))
        udir = v / d if d > 1e-15 else ray
    else:
        d = max(fdist, floor_d)
        udir = ray
    step = (1.0 - 1.0 / f) * max(d, floor_d)
    if hit is not None and step > 0:
        step = min(step, max(0.0, d - stop))
    move = udir * step
    new_pos, new_fp = pos + move, fp + move
    if hit is not None:
        depth = max(float((np.asarray(hit, float) - new_pos) @ vdir), stop)
        new_fp = new_pos + vdir * depth
    return new_pos, new_fp


def seg_nearest_px(P, a, b):
    """Distance in pixels from the point P (2,) to each segment a[i]-b[i] (arrays (N, 2)), and where on the segment the nearest point is (0 to 1)."""
    ab = b - a
    t = np.clip(np.einsum("ij,ij->i", P - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-12), 0.0, 1.0)
    return np.linalg.norm(a + ab * t[:, None] - P, axis=1), t


def hidden_behind(cam, hit, q, height_px):
    """Is the world point q hidden behind `hit`, the surface point a pick through q's pixel found (None: the pick found nothing, so nothing is in front)?
    Measured along the line of sight, with room for the pixel the pick went through: a point that lies on the surface (or within a few pixels' depth of
    it, on a slope) counts as seen."""
    if hit is None:
        return False
    pos = np.array(cam.GetPosition(), float)
    q, hit = np.asarray(q, float), np.asarray(hit, float)
    if cam.GetParallelProjection():
        v = unit(np.array(cam.GetFocalPoint(), float) - pos)
        dq, dh = float((q - pos) @ v), float((hit - pos) @ v)
        k = 2.0 * cam.GetParallelScale() / max(float(height_px), 1.0)
        return dq > dh + 0.002 * abs(dq) + 3.0 * k
    dq, dh = float(np.linalg.norm(q - pos)), float(np.linalg.norm(hit - pos))
    k = 2.0 * math.tan(math.radians(cam.GetViewAngle()) / 2.0) / max(float(height_px), 1.0)      # world units per pixel for each unit of distance
    return dq > dh + 0.002 * dq + 3.0 * k * dq


# ------------------------------------------------------------------------------------------------------------ which feature
class Feature:
    """What the view turns about: kind ("point", "edge", "face" or "body"), centre (the point it turns about, in the world), and `tag`, whatever the
    window that found it needs to draw it again (a pick, a face number, ...)."""

    def __init__(self, kind, centre, tag=None, label=""):
        self.kind = kind
        self.centre = np.asarray(centre, float)
        self.tag = tag
        self.label = label

    def __repr__(self):
        return f"Feature({self.kind}, {np.round(self.centre, 4).tolist()})"


def choose(cands):
    """The nearest of several (distance in pixels, kind, feature) on the screen: ties within TIE_PX go to the lower rank (point, edge, face, body)."""
    cands = [c for c in cands if c is not None]
    if not cands:
        return None
    dmin = min(c[0] for c in cands)
    near = [c for c in cands if c[0] <= dmin + TIE_PX]
    near.sort(key=lambda c: (RANK.get(c[1], 9), c[0]))
    return near[0]


def ring_probe(cx, cy, rmax, probe, size=None, r0=3.0, grow=1.35, max_probes=500, budget_s=0.35):
    """The nearest place around (cx, cy) where probe(x, y) finds something: the cursor itself first, then rings of growing radius, then a few probes along
    the line to the first hit to find how near it really starts.  Returns (distance in pixels, what probe returned) or None.  size = (W, H): pixels outside
    the view are not tried.  It stops after max_probes tries or budget_s seconds, whichever comes first (a view with nothing near the cursor must not
    make the mouse wait)."""
    t0 = time.monotonic()
    n = 0

    def inside(x, y):
        return size is None or (0 <= x < size[0] and 0 <= y < size[1])

    if inside(cx, cy):
        r = probe(cx, cy)
        n += 1
        if r is not None:
            return 0.0, r
    rad = r0
    ring = 0
    while rad <= rmax:
        k = int(min(64, max(12, round(2 * math.pi * rad / 40.0))))
        for i in range(k):
            t = 2 * math.pi * (i + 0.5 * (ring % 2)) / k
            ux, uy = math.cos(t), math.sin(t)
            x, y = cx + rad * ux, cy + rad * uy
            if not inside(x, y):
                continue
            r = probe(x, y)
            n += 1
            if r is not None:
                lo, hi, res = (rad / grow if rad > r0 else 0.0), rad, r
                for _ in range(6):                           # where along that line does it start?
                    mid = (lo + hi) / 2.0
                    xm, ym = cx + mid * ux, cy + mid * uy
                    rm = probe(xm, ym) if inside(xm, ym) else None
                    if rm is not None:
                        hi, res = mid, rm
                    else:
                        lo = mid
                return hi, res
            if n >= max_probes or time.monotonic() - t0 > budget_s:
                return None
        rad *= grow
        ring += 1
    return None


def screen_box_overlaps(corners_px, size):
    """Does the box of these screen points (N, 2; NaN = behind the camera) touch the view of `size` = (W, H)?  A model whose box does not cannot
    be seen at all."""
    c = np.asarray(corners_px, float)
    if c.size == 0:
        return False
    ok = ~np.isnan(c).any(axis=1)
    if not ok.any():
        return False
    if not ok.all():                                       # a corner behind the camera: the box reaches around the view, so it may be visible
        return True
    lo, hi = c.min(axis=0), c.max(axis=0)
    return bool(hi[0] >= 0 and hi[1] >= 0 and lo[0] <= size[0] and lo[1] <= size[1])


def box_corners(bounds):
    """The 8 corners of a (xmin, xmax, ymin, ymax, zmin, zmax) box."""
    x0, x1, y0, y1, z0, z1 = [float(b) for b in bounds]
    return np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)])
