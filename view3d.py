"""
view3d.py - the look and the selection of the 3D views: the part window, the assembly window and the 3D simulation windows (planning/design/viewport).

    part_rgb() hover_rgb() select_rgb() pivot_rgb()   the colours of File > Settings > 3D View, as (r, g, b) floats
    KINDS, pick_px(kind), filter_of(kind)    the geometry selector: General, Point, Edge, Face, Body; the reach of each; what a tool may pick
    SelectorBar                              the five buttons that sit beside "Show"; .kind, .set_kind(), signal changed(kind)
    face_outline(mesh)                       the lines along the edge of a face (holes too), for the hover outline
    HoverLayer(plotter)                      the one thing drawn under the cursor: an outline, a line, a point, or a filled face; .clear()
    Shadow(plotter)                          the soft floor shadow: .update(meshes), .clear(), .set_enabled(on)
    hold_render(plotter)                     "with": no draw until the block ends (pyvista draws the whole scene after every add_mesh)
    one_draw                                 decorator for a method that builds a scene on self.plotter: it is drawn once, when the method ends

Nothing here knows about a window; a window gives it a plotter, meshes and pixels.
"""
import contextlib
import functools
import math

import numpy as np

import settings
from PyQt6.QtCore import QTimer

try:
    import pyvista as pv
except Exception:                                    # pragma: no cover - only without pyvista
    pv = None

# how a part's surface is lit: brighter shadows than before, so a neutral grey reads as grey (a mid-grey face, a lighter side) and not as dark
SHADING = dict(ambient=0.50, diffuse=0.65, specular=0.22, specular_power=22)
# File > Settings > 3D View > "Shading and lighting": smooth surfaces, three lights that follow the camera, a little shine, soft contact shading (Lighting below)
SHADING_ON = dict(ambient=0.48, diffuse=0.58, specular=0.30, specular_power=44)

KINDS = ("general", "point", "edge", "face", "body")
KIND_NAMES = {"general": "General", "point": "Point", "edge": "Edge", "face": "Face", "body": "Body"}
KIND_TIPS = {
    "general": "General: pick whatever is under the cursor (a corner, an edge or a face).",
    "point": "Point: pick corners only. The reach for a point is wider (File > Settings > Picking & Snapping).",
    "edge": "Edge: pick edges only. The reach for an edge is wider (File > Settings > Picking & Snapping).",
    "face": "Face: pick faces only. A click never lands on a neighbouring edge or corner.",
    "body": "Body: pick a whole part (a whole component in an assembly).",
}


# ------------------------------------------------------------------------------------------------------------ colours and reach
def part_rgb():
    return settings.rgb("part_color")


def hover_rgb():
    return settings.rgb("hover_color")


def select_rgb():
    return settings.rgb("select_color")


def pivot_rgb():
    """The colour of the feature the view turns about while the middle button is down (green: orange is the hover, blue the selection)."""
    return settings.rgb("pivot_color")


@contextlib.contextmanager
def hold_render(plotter):
    """No draw until the block ends.  pyvista draws the whole scene again after every add_mesh, so a scene of N parts was drawn about 2 N times while it was
    built (a 30-part assembly: 72 draws, 80% of the time of one rebuild).  The caller draws once afterwards.  Can be nested; a plotter without the switch is left alone."""
    was = getattr(plotter, "suppress_rendering", None)
    if plotter is None or was is None:
        yield
        return
    plotter.suppress_rendering = True
    try:
        yield
    finally:
        plotter.suppress_rendering = was


def one_draw(fn):
    """A method that clears self.plotter and adds the scene piece by piece (rebuild_scene, draw, show_shapes): held back while it runs, drawn once at the end."""
    @functools.wraps(fn)
    def wrapper(self, *a, **k):
        pl = getattr(self, "plotter", None)
        try:
            with hold_render(pl):
                return fn(self, *a, **k)
        finally:
            if pl is not None:
                try:
                    pl.render()
                except Exception:
                    pass
    return wrapper


def fit_box(pl, lo, hi, margin=1.08):
    """Zoom to Fit: the box lo..hi fills the view of the plotter `pl` from the direction its camera looks now, with `margin` (1.08: 8 % of room) round it.  It uses the shape of the
    view as it is (a tall window and a wide one differ) and, for a parallel camera, its scale."""
    cam = pl.camera
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    c = (lo + hi) / 2
    half = (hi - lo) / 2
    corners = c + np.array([[sx * half[0], sy * half[1], sz * half[2]] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
    d = np.array(cam.GetFocalPoint()) - np.array(cam.GetPosition())
    d = d / max(float(np.linalg.norm(d)), 1e-12)
    up = np.array(cam.GetViewUp(), float)
    right = np.cross(d, up)
    if float(np.linalg.norm(right)) < 1e-9:
        right = np.cross(d, np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.array([0.0, 1.0, 0.0]))
    right = right / np.linalg.norm(right)
    up = np.cross(right, d)
    rel = corners - c
    w_, h_, z_ = np.abs(rel @ right), np.abs(rel @ up), rel @ d
    W, H = max(1.0, float(pl.width())), max(1.0, float(pl.height()))
    aspect = W / H
    if cam.GetParallelProjection():
        cam.SetParallelScale(max(float(h_.max()), float(w_.max()) / aspect, 1e-6) * margin)
        dist = max(float(np.linalg.norm(np.array(cam.GetFocalPoint()) - np.array(cam.GetPosition()))), 2.0 * float(np.linalg.norm(hi - lo)), 1.0)
    else:
        th = math.tan(math.radians(cam.GetViewAngle()) / 2)
        dist = float(np.max(np.maximum(h_ / th, w_ / (th * aspect)) - z_)) * margin
        dist = max(dist, 1e-3)
    cam.SetFocalPoint(*c)
    cam.SetPosition(*(c - d * dist))
    pl.renderer.reset_camera_clipping_range()


class FitWhenSized:
    """For a window with a 3D view (the Part and the Assembly window): a fit made before the window had its size - it is made, then shown, and a view that is not on screen is 100 x 30
    pixels - is made again the first time the view has its size (opened from a file or from the Workbench, the model fills the view: AUD-8).  The window has `zoom_fit()`, and calls
    `note_fit()` after each fit it makes."""
    fit_wait = False

    def view_sized(self):
        pl = getattr(self, "plotter", None)
        return pl is not None and self.isVisible() and pl.width() >= 200 and pl.height() >= 150

    def note_fit(self):
        self.fit_wait = not self.view_sized()

    def showEvent(self, ev):
        super().showEvent(ev)
        if self.fit_wait:
            QTimer.singleShot(0, self.fit_if_waiting)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.fit_wait:
            QTimer.singleShot(0, self.fit_if_waiting)

    def fit_if_waiting(self):
        if self.fit_wait and self.view_sized():
            self.zoom_fit()


def shading_on():
    """File > Settings > 3D View > Shading and lighting."""
    return bool(settings.get("shading"))


def surface_style():
    """The material parameters for add_mesh of a part's surface: the flat look (SHADING) or the shaded one (SHADING_ON)."""
    return SHADING_ON if shading_on() else SHADING


def smooth_normals(mesh, face_of_cell):
    """`mesh` (triangles, vertices not shared between faces) with a smooth normal at every vertex: the area-weighted mean of the triangles around it WITHIN
    its face, so a curved face shades smoothly (a seam where a round face is cut open is welded first) and the edge between two faces stays sharp.
    Returns the same mesh with point_data["Normals"] set (and made the active normals)."""
    pts = np.asarray(mesh.points, float)
    tri = np.asarray(mesh.faces).reshape(-1, 4)[:, 1:]
    face_of_cell = np.asarray(face_of_cell, np.int64)
    if len(pts) == 0 or len(tri) == 0:
        return mesh
    a, b, c = pts[tri[:, 0]], pts[tri[:, 1]], pts[tri[:, 2]]
    n = np.cross(b - a, c - a)                                  # its length is twice the area: the weight
    fv = np.empty(len(pts), np.int64)
    for k in range(3):
        fv[tri[:, k]] = face_of_cell
    diag = float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0))) or 1.0
    q = np.round((pts - pts.min(axis=0)) / (diag * 1e-6)).astype(np.int64)
    key = fv * 1000003 + q[:, 0] * 998244353 + q[:, 1] * 1000000007 + q[:, 2] * 19260817        # one number per (face, position): collisions are astronomically rare
    _u, inv = np.unique(key, return_inverse=True)
    acc = np.zeros((len(_u), 3))
    for k in range(3):
        for i in range(3):
            acc[:, i] += np.bincount(inv[tri[:, k]], weights=n[:, i], minlength=len(_u))
    vn = acc[inv]
    ln = np.linalg.norm(vn, axis=1, keepdims=True)
    bad = ln[:, 0] < 1e-18
    if bad.any():                                               # a vertex with no area around it (cannot happen on a real face): any direction
        vn[bad] = (0.0, 0.0, 1.0)
        ln[bad] = 1.0
    vn = vn / ln
    mesh.point_data["Normals"] = vn.astype(np.float32)
    try:
        mesh.GetPointData().SetNormals(mesh.point_data.GetArray("Normals"))
    except Exception:
        pass
    return mesh


class Lighting:
    """The light of one 3D view.  apply(diag) puts it as File > Settings > Shading and lighting says: off = no lights of its own, the one light at the
    camera that VTK gives a scene without lights, which is how the views always looked; on = three lights fixed to the camera (key from the upper left,
    a cool fill from the right, a rim from behind) and soft darkening where surfaces come close (SSAO, radius a small part of `diag`, the size of the
    model).  A window that clears its plotter to draw again loses its lights, so apply() looks at what is there and puts it right; call it after the
    scene is drawn."""

    def __init__(self, plotter):
        self.pl = plotter
        self.mode = None
        self.ssao_radius = None
        self.failed = False

    def _count(self):
        try:
            return int(self.pl.renderer.GetLights().GetNumberOfItems())
        except Exception:
            return -1

    def apply(self, diag=None):
        if self.pl is None:
            return
        on = shading_on()
        want = 3 if on else 0
        if on != self.mode or self._count() != want:
            self.mode = on
            try:
                self.pl.remove_all_lights()
                if on:
                    for pos, inten, col in (((-0.75, 0.95, 1.0), 0.90, (1.0, 0.98, 0.94)), ((0.95, -0.15, 1.0), 0.38, (0.88, 0.92, 1.0)), ((0.25, 1.10, -1.0), 0.38, (1, 1, 1))):
                        self.pl.add_light(pv.Light(position=pos, focal_point=(0, 0, 0), color=col, intensity=inten, light_type="camera light"))
            except Exception:
                pass
        if on and diag and not self.failed:
            r = round(0.025 * float(diag), 6)
            if r != self.ssao_radius:
                try:
                    self.pl.enable_ssao(radius=r, bias=0.1 * r, kernel_size=128, blur=True)
                    self.ssao_radius = r
                except Exception:
                    self.failed = True
        elif not on and self.ssao_radius is not None:
            try:
                self.pl.disable_ssao()
            except Exception:
                pass
            self.ssao_radius = None


def pick_px(kind):
    """How far from the cursor (screen pixels) a point or an edge may be and still be picked, for the chosen kind of the selector."""
    key = {"point": "pick_point_px", "edge": "pick_edge_px"}.get(kind, "pick3d_px")
    return float(settings.get(key))


def filter_of(kind):
    """What a tool (a mate, a reference, a measure) may pick under the chosen kind: {"face", "edge", "vertex"} -> bool.  Body is not a thing a tool
    can use, so it allows all three."""
    if kind in ("point", "edge", "face"):
        return {"face": kind == "face", "edge": kind == "edge", "vertex": kind == "point"}
    return {"face": True, "edge": True, "vertex": True}


# ------------------------------------------------------------------------------------------------------------ the outline of a face
def _surface(grid):
    """The surface of an unstructured grid (what extract_cells gives) as PolyData, without the version warning."""
    try:
        return grid.extract_surface(algorithm="dataset_surface")
    except TypeError:
        return grid.extract_surface()


def face_outline(mesh):
    """The lines along the border of a face's triangles (the borders of its holes too) as a PolyData of lines, or None.  A seam where the
    triangulation of a round face is cut open is not a border: the points are merged first, so only the true outline is left."""
    if pv is None or mesh is None or mesh.n_cells == 0:
        return None
    try:
        surf = mesh if isinstance(mesh, pv.PolyData) else _surface(mesh)
        surf = surf.clean(point_merging=True, tolerance=1e-7)
        edges = surf.extract_feature_edges(boundary_edges=True, feature_edges=False, manifold_edges=False, non_manifold_edges=False)
        return edges if edges.n_cells else None
    except Exception:
        return None


def _lift(mesh, amount_of_diag):
    """The mesh moved a hair along its point normals (so an outline drawn on a face is not hidden by it)."""
    try:
        m = mesh.compute_normals(cell_normals=False, point_normals=True, split_vertices=False, inplace=False)
        diag = float(np.linalg.norm(np.array(m.bounds[1::2]) - np.array(m.bounds[0::2]))) or 1.0
        m.points = m.points + m.point_data["Normals"] * (diag * amount_of_diag)
        return m
    except Exception:
        return mesh


class HoverLayer:
    """What is drawn under the cursor: ONE actor at a time.  show_outline(face mesh) draws the outline of a face; show_lines(lines) an edge;
    show_point(xyz) a dot; show_fill(mesh) a filled face (a body); clear() takes it away.  `matrix` puts it where its component sits."""

    LINE_PX = 3.0

    def __init__(self, plotter, colour=None):
        self.pl = plotter
        self.actor = None
        self.key = None
        self.colour = colour or hover_rgb            # a function giving (r, g, b): the hover colour, or the pivot colour for the layer of the rotation point

    def clear(self, render=False):
        a, self.actor, self.key = self.actor, None, None
        if a is not None and self.pl is not None:
            try:
                self.pl.remove_actor(a)
            except Exception:
                pass
            if render:
                try:
                    self.pl.render()
                except Exception:
                    pass

    def _lines(self, lines, matrix):
        a = self.pl.add_mesh(lines, color=self.colour(), line_width=self.LINE_PX, lighting=False, pickable=False, reset_camera=False)
        self._bias(a)
        return self._place(a, matrix)

    @staticmethod
    def _bias(a):
        try:
            mp = a.GetMapper()
            mp.SetResolveCoincidentTopologyToPolygonOffset()
            mp.SetRelativeCoincidentTopologyLineOffsetParameters(-6.0, -6.0)
            mp.SetRelativeCoincidentTopologyPolygonOffsetParameters(-6.0, -6.0)
        except Exception:
            pass

    @staticmethod
    def _place(a, matrix):
        if matrix is not None:
            try:
                a.user_matrix = np.array(matrix)
            except Exception:
                pass
        return a

    def show_outline(self, face_mesh, matrix=None, key=None):
        """The outline of a face; True when there was an outline to draw."""
        self.clear()
        lines = face_outline(_lift(face_mesh, 4e-4) if hasattr(face_mesh, "compute_normals") else face_mesh)
        if lines is None:
            return False
        self.actor, self.key = self._lines(lines, matrix), key
        return True

    def show_lines(self, lines, matrix=None, key=None):
        self.clear()
        if lines is None:
            return False
        self.actor, self.key = self._lines(lines, matrix), key
        return True

    def show_point(self, xyz, matrix=None, key=None):
        self.clear()
        a = self.pl.add_mesh(pv.PolyData(np.array([xyz], float)), color=self.colour(), point_size=11, render_points_as_spheres=True, lighting=False,
                             pickable=False, reset_camera=False)
        self._bias(a)
        self.actor, self.key = self._place(a, matrix), key
        return True

    def show_fill(self, mesh, matrix=None, key=None):
        """A filled (translucent) mesh, for a hovered body."""
        self.clear()
        a = self.pl.add_mesh(_lift(mesh, 2e-4) if hasattr(mesh, "compute_normals") else mesh, color=self.colour(), opacity=0.35, lighting=False, pickable=False,
                             reset_camera=False)
        self._bias(a)
        self.actor, self.key = self._place(a, matrix), key
        return True


# ------------------------------------------------------------------------------------------------------------ the floor shadow
LIGHT = np.array([0.35, -0.25, -1.0])            # where the light travels: down, a little to the right and away (Z is up)
SHADOW_RES = 256                                 # the picture is this many pixels along its long side
SHADOW_GIVE_UP = 900000                          # more triangles than this in the whole scene: no shadow is drawn (the scene is too big to flatten quickly)
SHADOW_MAX_TRIS = 120000                         # more triangles than this: the smallest are left out (they are covered by their neighbours)


def _blur(a, sigma):
    """A gaussian blur of a 2D array (scipy when there is, else three box passes)."""
    if sigma <= 0.3:
        return a
    try:
        from scipy.ndimage import gaussian_filter
        return gaussian_filter(a, sigma, mode="constant")
    except Exception:
        k = max(1, int(round(sigma * 1.7)))
        out = a.astype(float)
        for _ in range(3):
            for ax in (0, 1):
                c = np.cumsum(np.pad(out, [(k + 1, k) if i == ax else (0, 0) for i in range(2)]), axis=ax)
                out = (np.take(c, range(2 * k + 1, c.shape[ax]), axis=ax) - np.take(c, range(0, c.shape[ax] - 2 * k - 1), axis=ax)) / (2 * k + 1)
        return out


def shadow_image(points, tris, res=SHADOW_RES):
    """The soft shadow of a mesh on the floor under its lowest point, as (RGBA uint8 array [row = y, col = x], (xmin, xmax, ymin, ymax) of the picture,
    floor z).  Rows run along +y, columns along +x.  None when there is nothing to shadow."""
    P = np.asarray(points, float)
    T = np.asarray(tris, int).reshape(-1, 3)
    if len(P) == 0 or len(T) == 0:
        return None
    zmin, zmax = float(P[:, 2].min()), float(P[:, 2].max())
    L = LIGHT / abs(LIGHT[2])
    t = (P[:, 2] - zmin)                                       # height above the floor; the light covers L * t sideways on the way down
    Q = P[:, :2] + L[:2] * t[:, None]                          # where each point's shadow falls on the floor
    ext = float(max(np.ptp(Q[:, 0]), np.ptp(Q[:, 1]), 1e-9))
    pad = 0.30 * ext
    x0, x1 = float(Q[:, 0].min()) - pad, float(Q[:, 0].max()) + pad
    y0, y1 = float(Q[:, 1].min()) - pad, float(Q[:, 1].max()) + pad
    side = max(x1 - x0, y1 - y0)
    w, h = max(8, int(round(res * (x1 - x0) / side))), max(8, int(round(res * (y1 - y0) / side)))
    px = np.column_stack([(Q[:, 0] - x0) / (x1 - x0) * (w - 1), (Q[:, 1] - y0) / (y1 - y0) * (h - 1)])
    if len(T) > SHADOW_MAX_TRIS:                               # keep the largest on the floor
        A = px[T]
        area = np.abs(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]))
        T = T[np.argsort(-area)[:SHADOW_MAX_TRIS]]
    height = max(zmax - zmin, 1e-9)
    low = (t[T].mean(axis=1) < 0.08 * max(height, 0.25 * ext))     # triangles near the floor make the dark contact shadow
    from PIL import Image, ImageDraw
    out = []
    for sel in (np.ones(len(T), bool), low):
        img = Image.new("L", (w, h), 0)
        dr = ImageDraw.Draw(img)
        Ts = T[sel]
        if len(Ts):
            A = px[Ts]
            span = np.maximum(A.max(axis=1) - A.min(axis=1), 0).max(axis=1)
            for tri in A[span > 1.0]:
                dr.polygon([tuple(v) for v in tri], fill=255)
            small = px[np.unique(Ts[span <= 1.0])]
            if len(small):
                xs, ys = np.clip(np.rint(small[:, 0]).astype(int), 0, w - 1), np.clip(np.rint(small[:, 1]).astype(int), 0, h - 1)
                m = np.asarray(img)
                m = m.copy()
                m[ys, xs] = 255
                img = Image.fromarray(m)
        out.append(np.asarray(img, float) / 255.0)
    wide = _blur(out[0], 0.035 * res)
    near = _blur(out[1], 0.012 * res)
    alpha = np.clip(0.38 * wide / max(wide.max(), 1e-9) * (wide > 0) + 0.34 * near, 0, 0.62)
    # the soft part must not stop at the edge of the picture
    alpha[0, :] = alpha[-1, :] = alpha[:, 0] = alpha[:, -1] = 0
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[..., :3] = (20, 24, 34)
    rgba[..., 3] = np.rint(alpha * 255).astype(np.uint8)
    return rgba, (x0, x1, y0, y1), zmin


class Shadow:
    """The soft shadow on the floor under a model.  update(meshes) draws it (again) for [(PolyData of triangles, 4x4 matrix or None)]; it is hidden
    when the view looks from below the floor, and when File > Settings > 3D View has it off."""

    def __init__(self, plotter):
        self.pl = plotter
        self.actor = None
        self.floor = None
        self.obs = None
        self.last = None

    def enabled(self):
        return bool(settings.get("shadow"))

    def clear(self):
        a, self.actor = self.actor, None
        if a is not None and self.pl is not None:
            try:
                self.pl.remove_actor(a, render=False)
            except Exception:
                pass

    def set_enabled(self, on):
        """The setting changed: draw it again from the last meshes, or take it away."""
        if on and self.last is not None:
            self.update(self.last)
        elif not on:
            self.clear()
            try:
                self.pl.render()
            except Exception:
                pass

    def update(self, meshes):
        self.last = meshes
        self.clear()
        if pv is None or self.pl is None or not self.enabled():
            return
        pts, tris, off = [], [], 0
        for m, mat in meshes or []:
            try:
                if m is None or m.n_cells == 0:
                    continue
                surf = m if isinstance(m, pv.PolyData) else _surface(m)
                if not surf.is_all_triangles:
                    surf = surf.triangulate()
                p = np.asarray(surf.points, float)
                if mat is not None:
                    M = np.asarray(mat, float)
                    p = p @ M[:3, :3].T + M[:3, 3]
                f = np.asarray(surf.faces).reshape(-1, 4)[:, 1:]
                pts.append(p)
                tris.append(f + off)
                off += len(p)
            except Exception:
                continue
        if not pts or sum(len(t) for t in tris) > SHADOW_GIVE_UP:       # nothing to shadow, or too big for the picture to be worth the wait
            return
        try:
            res = shadow_image(np.vstack(pts), np.vstack(tris))
        except Exception:
            return
        if res is None:
            return
        rgba, (x0, x1, y0, y1), zf = res
        quad = pv.PolyData(np.array([[x0, y0, zf], [x1, y0, zf], [x1, y1, zf], [x0, y1, zf]], float), faces=np.array([4, 0, 1, 2, 3]))
        quad.active_texture_coordinates = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], float)
        tex = pv.Texture(rgba)
        try:
            self.actor = self.pl.add_mesh(quad, texture=tex, lighting=False, pickable=False, reset_camera=False, show_scalar_bar=False)
            self.actor.SetUseBounds(False)              # the floor is not part of the model: it does not change where "fit" looks
            mp = self.actor.GetMapper()
            mp.SetResolveCoincidentTopologyToPolygonOffset()
            mp.SetRelativeCoincidentTopologyPolygonOffsetParameters(4.0, 4.0)
        except Exception:
            self.actor = None
            return
        self.floor = zf
        self._watch()
        self.refresh_visibility()

    def _watch(self):
        if self.obs is not None:
            return
        try:
            self.obs = self.pl.camera.AddObserver("ModifiedEvent", lambda *_a: self.refresh_visibility())
        except Exception:
            self.obs = None

    def refresh_visibility(self):
        """Seen from below the floor the picture would cover the model, so it is hidden there."""
        if self.actor is None or self.floor is None:
            return
        try:
            self.actor.SetVisibility(bool(self.pl.camera.position[2] > self.floor))
        except Exception:
            pass


# ------------------------------------------------------------------------------------------------------------ the selector bar
BAR_CSS = ("QToolButton{background:rgba(255,255,255,170); border:1px solid #8793ad; border-radius:9px; padding:2px 5px;}"
           "QToolButton:hover{background:rgba(255,255,255,240);}"
           "QToolButton:checked{background:#ffffff; border:2px solid #2f6fed;}"
           "QToolButton:disabled{background:rgba(255,255,255,90); border-color:#cbd3e0;}")


class SelectorBar:
    """General / Point / Edge / Face / Body: five exclusive buttons.  Make it with SelectorBar.make(parent, on_change); .widget goes in a layout."""

    @classmethod
    def make(cls, parent=None, on_change=None):
        return cls(parent, on_change)

    def __init__(self, parent=None, on_change=None):
        from PyQt6.QtCore import QSize
        from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QToolButton, QWidget
        import icon_kit
        self.on_change = on_change
        self.kind = "general"
        self.allowed = set(KINDS)
        self.widget = QWidget(parent)
        self.widget.setObjectName("selectbar")
        self.widget.setStyleSheet("#selectbar{background:transparent;}" + BAR_CSS)
        row = QHBoxLayout(self.widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(3)
        self.group = QButtonGroup(self.widget)
        self.group.setExclusive(True)
        self.buttons = {}
        for k in KINDS:
            b = QToolButton()
            b.setCheckable(True)
            b.setAutoRaise(False)
            ic = icon_kit.qicon("sel_" + k, 24)
            if ic is not None:
                b.setIcon(ic)
            b.setIconSize(QSize(20, 20))
            b.setFixedSize(30, 24)
            b.setToolTip(KIND_TIPS[k])
            b.setAccessibleName(KIND_NAMES[k])
            b.setChecked(k == "general")
            b.clicked.connect(lambda _c=False, kk=k: self.set_kind(kk))
            self.group.addButton(b)
            self.buttons[k] = b
            row.addWidget(b)

    def set_kind(self, kind, quiet=False):
        """Choose a kind (quiet: no change signal, for a tool that sets it)."""
        if kind not in KINDS or kind not in self.allowed:
            return
        changed = kind != self.kind
        self.kind = kind
        for k, b in self.buttons.items():
            b.setChecked(k == kind)
        if changed and not quiet and self.on_change is not None:
            self.on_change(kind)

    def set_enabled(self, on):
        self.widget.setEnabled(bool(on))

    def allow(self, kinds, why=""):
        """Only these kinds can be chosen (the others are greyed, their tip says `why`); the chosen kind falls back to General when it is not allowed."""
        self.allowed = set(kinds)
        for k, b in self.buttons.items():
            ok = k in kinds
            b.setEnabled(ok)
            b.setToolTip(KIND_TIPS[k] if ok else (why or "Not used here."))
        if self.kind not in kinds:
            self.set_kind("general" if "general" in kinds else next(iter(kinds)))
