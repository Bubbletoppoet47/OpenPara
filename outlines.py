"""
outlines.py - the outlines of the 3D views, found in a picture of the model instead of drawn as lines in space (planning/design/viewport, VW-10).

Why: a line drawn in space is either pushed toward the viewer a little (then it shows through a thin wall once the part is small on the
screen) or it is not (then it is lost where the face is tilted).  Here the model is drawn once more into a hidden picture in which every pixel
holds the NUMBER OF THE FACE it shows, plus the depth.  An outline is wherever two neighbouring pixels belong to different faces, or the
depth jumps.  Only what is visible has a pixel, so nothing hidden can show, and the same picture is what picking can read (VW-11).

    face_pairs(faces, base=0)      B-rep: which faces meet, and is the edge between them a sharp one or a tangent (smooth) one -> (keys, sharp)
    encode_ids(ids) / decode_ids   a face number <-> the colour of its pixels in the hidden picture
    edge_coverage(F, zb, ...)      the detector (numpy only): face-number picture + depth -> how much of each screen pixel an outline covers
    IdPicture                      the hidden off-screen picture of a model (face numbers + depth), made on demand
    OutlineLayer(plotter)          what a window owns: schedules the picture when the view is still, shows the result over the 3D view

The layer works only while the view is still.  While it moves (a drag, the wheel, a turn) the old line actors the window passes in are shown, as
before, and the layer takes over again a moment after the view stops (QUIET_MS).  Nothing in here needs a graphics driver feature beyond what
the 3D view uses already; if anything fails the layer switches itself off and the old lines stay.
"""
import math
import os
import threading
import time

import numpy as np

import settings

try:
    import pyvista as pv
    import vtk
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
except Exception:                                    # pragma: no cover - only without VTK
    pv = None
    vtk = None

CREASE_DEG = 30.0        # two faces that meet at more than this angle make a sharp edge; less is a tangent (smooth) edge, drawn lighter
JUMP = 1.5               # a depth step of more than this many pixels' worth of depth is one part in front of another (a silhouette)
TANGENT_ALPHA = 0.45     # how strongly a tangent edge is drawn
LINE_RGB = (33, 38, 51)  # the outline colour (the old line actor's (0.13, 0.15, 0.20))
LINE_SOFT_RGB = (115, 128, 153)
WIDTH_PER_LINE_PX = 0.70   # the stroke is this fraction of File > Settings > Outline thickness (checked against the approved prototype: same ink)
MAX_HI_PIXELS = 9.0e6    # the hidden picture is at most this many pixels (it is drawn at up to 2x the size of the window, for smooth lines)
QUIET_MS = 140           # the view must be still this long before the picture is made
SOFTEN_SIGMA = 0.6       # blur (window pixels) that makes the stroke anti-aliased
KEY_SHIFT = 24           # a face pair is the key  low << 24 | high


# ---------------------------------------------------------------------------------------------------------------- B-rep: which faces meet
def _dihedral(face_a, face_b, edge):
    """The angle (degrees) between the outward normals of two faces along the edge they share: 0 = smooth (tangent), 90 = a box corner."""
    try:
        p = edge.position_at(0.5)
        na, nb = face_a.normal_at(p), face_b.normal_at(p)
        c = float(na.X * nb.X + na.Y * nb.Y + na.Z * nb.Z)
        return math.degrees(math.acos(max(-1.0, min(1.0, c))))
    except Exception:                                # an edge we cannot judge is drawn as a sharp one
        return 180.0


def face_pairs(faces, base=0, crease_deg=CREASE_DEG):
    """For the faces of ONE solid (a list of build123d faces; face i gets the number base + i): every pair of faces that share an edge, as
    (keys, sharp): keys is a sorted int64 array (low number << 24 | high number), sharp a bool array (False = a tangent, smooth edge).
    A seam (a round face meeting itself) is not a pair.  A pair that shares several edges is sharp if any of them is."""
    buckets = {}
    for i, f in enumerate(faces):
        try:
            es = f.edges()
        except Exception:
            continue
        for e in es:
            try:
                buckets.setdefault(hash(e), []).append((i, e))
            except Exception:
                continue
    pairs = {}
    for lst in buckets.values():
        for a in range(len(lst)):
            for b in range(a + 1, len(lst)):
                (ia, ea), (ib, eb) = lst[a], lst[b]
                if ia == ib:
                    continue
                try:
                    if not ea.is_same(eb):
                        continue
                except Exception:
                    continue
                key = (base + min(ia, ib), base + max(ia, ib))
                sharp = _dihedral(faces[ia], faces[ib], ea) > crease_deg
                pairs[key] = pairs.get(key, False) or sharp
    if not pairs:
        return np.zeros(0, np.int64), np.zeros(0, bool)
    ks = sorted(pairs)
    return (np.array([(lo << KEY_SHIFT) | hi for lo, hi in ks], np.int64), np.array([pairs[k] for k in ks], bool))


def shift_pairs(pair, base):
    """The (keys, sharp) of one solid made for faces 0 ... n, for the same solid whose faces are numbered base + 0 ... base + n."""
    keys, sharp = pair
    return keys + np.int64(base) * np.int64((1 << KEY_SHIFT) + 1), sharp


def merge_pairs(parts):
    """Join the (keys, sharp) of several solids (their face numbers must not overlap) into one sorted pair."""
    parts = [p for p in parts if p is not None and len(p[0])]
    if not parts:
        return np.zeros(0, np.int64), np.zeros(0, bool)
    k = np.concatenate([p[0] for p in parts])
    s = np.concatenate([p[1] for p in parts])
    o = np.argsort(k, kind="stable")
    return k[o], s[o]


# ---------------------------------------------------------------------------------------------------------------- face number <-> colour
def encode_ids(ids):
    """Face numbers (0 ...) -> (n, 3) uint8 colours; 0 is kept for 'nothing here' (so a number n is stored as n + 1)."""
    i = np.asarray(ids, dtype=np.int64) + 1
    return np.stack([i & 255, (i >> 8) & 255, (i >> 16) & 255], axis=-1).astype(np.uint8)


def decode_ids(rgba):
    """(H, W, 4 or 3) uint8 picture -> (H, W) int32 face numbers, -1 where no face was drawn."""
    a = np.ascontiguousarray(rgba)
    if a.shape[-1] == 4:
        v = a.view(np.uint32)[..., 0] & 0xFFFFFF
    else:
        a = a.astype(np.uint32)
        v = a[..., 0] | (a[..., 1] << 8) | (a[..., 2] << 16)
    return v.astype(np.int32) - 1


# ---------------------------------------------------------------------------------------------------------------- the detector
def _despeckle(F):
    """A one-pixel island or hairline of another number inside a face is a crack between two separately meshed faces (a pixel centre fell
    through it): give it back to the face around it.  Works in place and returns F."""
    for _ in range(2):
        d = F[:, 1:] != F[:, :-1]
        ys, xs = np.nonzero(d[:, :-1] & d[:, 1:])
        xs += 1
        ok = F[ys, xs - 1] == F[ys, xs + 1]
        ys, xs = ys[ok], xs[ok]
        F[ys, xs] = F[ys, xs - 1]
        d = F[1:, :] != F[:-1, :]
        ys, xs = np.nonzero(d[:-1, :] & d[1:, :])
        ys += 1
        ok = F[ys - 1, xs] == F[ys + 1, xs]
        ys, xs = ys[ok], xs[ok]
        F[ys, xs] = F[ys - 1, xs]
    return F


def _thresholds(clip, fovy_deg, parallel_scale, parallel, height, jump):
    """The depth step (in window-depth units, 0 near .. 1 far) that is `jump` pixels' worth, as a function of the window depth of the pixel."""
    n, f = float(clip[0]), float(clip[1])
    if parallel:
        t = jump * 2.0 * float(parallel_scale) / height / max(f - n, 1e-12)
        return lambda z: np.full_like(z, t, dtype=np.float32) if hasattr(z, "shape") else t
    kappa = 2.0 * math.tan(math.radians(fovy_deg) / 2.0) / height
    zc = f / max(f - n, 1e-12)
    return lambda z: (jump * kappa) * (zc - z)       # 1/depth is linear in the window depth, and a plane is linear in 1/depth


def edge_coverage(F, zb, clip, fovy_deg, out_shape, scale, keys=None, sharp=None, width_px=0.75, parallel=False, parallel_scale=1.0,
                  jump=JUMP, tangent_alpha=TANGENT_ALPHA, self_occlusion=True):
    """How much of each pixel of the window an outline covers, from the hidden picture.
    F: (H, W) int32 face number per pixel of the picture (-1 = none).  zb: (H, W) float32 window depth.  clip: the camera's (near, far).
    out_shape: (h, w) of the window; scale: picture pixels per window pixel (H ~ h * scale).  keys, sharp: from face_pairs (a pair that is
    not in there is drawn as a sharp edge).  width_px: the stroke width, in window pixels.  -> (h, w) float32, 0 .. 1."""
    H, W = F.shape
    oh, ow = out_shape
    F = _despeckle(F.copy())
    thr = _thresholds(clip, fovy_deg, parallel_scale, parallel, H, jump)
    wl = width_px / scale
    cx = np.zeros(oh * ow, np.float64)             # links across x (a vertical line), summed per window pixel
    cy = np.zeros(oh * ow, np.float64)
    have = keys is not None and len(keys) > 0
    bound_hi = []                                  # where the face numbers change, for the self-occlusion pass

    def links(a, b, za, zb_, zbefore, zafter, px, py):
        """Weights of the links between pixel a and pixel b (arrays), and the window-pixel index of each link."""
        bg = (a < 0) | (b < 0)
        jl = np.abs(zb_ - (2.0 * za - zbefore))
        jr = np.abs(za - (2.0 * zb_ - zafter))
        step = np.minimum(jl, jr) > thr(0.5 * (za + zb_))
        w = np.ones(len(a), np.float64)
        if have:
            lo = np.minimum(a, b).astype(np.int64)
            hi = np.maximum(a, b).astype(np.int64)
            key = (lo << KEY_SHIFT) | hi
            pos = np.clip(np.searchsorted(keys, key), 0, len(keys) - 1)
            hit = keys[pos] == key
            soft = hit & ~sharp[pos] & ~step & ~bg
            w[soft] = tangent_alpha
        px = np.minimum((px / scale).astype(np.int64), ow - 1)
        py = np.minimum((py / scale).astype(np.int64), oh - 1)
        return w, py * ow + px

    # horizontal neighbours (x, x+1): a line that runs up and down
    yh, xh = np.nonzero(F[:, 1:] != F[:, :-1])
    if len(yh):
        a, b = F[yh, xh], F[yh, xh + 1]
        w, idx = links(a, b, zb[yh, xh], zb[yh, xh + 1], zb[yh, np.maximum(xh - 1, 0)], zb[yh, np.minimum(xh + 2, W - 1)], xh + 1.0, yh + 0.5)
        cx += np.bincount(idx, weights=w * wl, minlength=oh * ow)
        bound_hi.append((yh, xh))
    # vertical neighbours (y, y+1): a line that runs left and right
    yv, xv = np.nonzero(F[1:, :] != F[:-1, :])
    if len(yv):
        a, b = F[yv, xv], F[yv + 1, xv]
        w, idx = links(a, b, zb[yv, xv], zb[yv + 1, xv], zb[np.maximum(yv - 1, 0), xv], zb[np.minimum(yv + 2, H - 1), xv], xv + 0.5, yv + 1.0)
        cy += np.bincount(idx, weights=w * wl, minlength=oh * ow)
        bound_hi.append((yv, xv))
    # one face in front of itself (a torus, a coil): the depth jumps while the number does not; found at window resolution, on the near side only
    if self_occlusion:
        sc = max(1, int(round(scale)))
        Hc, Wc = H // sc, W // sc
        if Hc > 4 and Wc > 4:
            zc = zb[:Hc * sc, :Wc * sc].reshape(Hc, sc, Wc, sc).min(axis=(1, 3))
            near = zc < 0.99999
            bnd = np.zeros((Hc, Wc), bool)
            for ys_, xs_ in bound_hi:
                bnd[np.minimum(ys_ // sc, Hc - 1), np.minimum(xs_ // sc, Wc - 1)] = True
            bnd = bnd | np.roll(bnd, 1, 0) | np.roll(bnd, -1, 0) | np.roll(bnd, 1, 1) | np.roll(bnd, -1, 1)
            thr_c = _thresholds(clip, fovy_deg, parallel_scale, parallel, Hc, jump)
            wc = width_px * sc / scale
            for axis in (1, 0):
                if axis == 1:
                    c0, c1, c2 = zc[:, :-2], zc[:, 1:-1], zc[:, 2:]
                    ok = near[:, :-2] & near[:, 1:-1] & near[:, 2:] & ~bnd[:, 1:-1]
                else:
                    c0, c1, c2 = zc[:-2, :], zc[1:-1, :], zc[2:, :]
                    ok = near[:-2, :] & near[1:-1, :] & near[2:, :] & ~bnd[1:-1, :]
                sd = c0 + c2 - 2.0 * c1
                m = ok & (sd > thr_c(c1))
                ys_, xs_ = np.nonzero(m)
                if len(ys_):
                    if axis == 1:
                        xs_ = xs_ + 1
                    else:
                        ys_ = ys_ + 1
                    px = np.minimum(((xs_ + 0.5) * sc / scale).astype(np.int64), ow - 1)
                    py = np.minimum(((ys_ + 0.5) * sc / scale).astype(np.int64), oh - 1)
                    acc = np.bincount(py * ow + px, weights=np.full(len(px), wc), minlength=oh * ow)
                    if axis == 1:
                        cx += acc
                    else:
                        cy += acc
    cov = np.sqrt(cx * cx + cy * cy).reshape(oh, ow).astype(np.float32)
    return np.clip(_soften(cov), 0.0, 1.0)


def _soften(a, sigma=SOFTEN_SIGMA):
    """A light blur of the coverage (it was counted in whole links, so a slanted line is a staircase); the total ink stays the same."""
    try:
        from scipy.ndimage import gaussian_filter
        return gaussian_filter(a, sigma, mode="constant")
    except Exception:
        p = np.pad(a, 1)
        k = np.array([0.25, 0.5, 0.25], np.float32)
        t = k[0] * p[:, :-2] + k[1] * p[:, 1:-1] + k[2] * p[:, 2:]
        return k[0] * t[:-2] + k[1] * t[1:-1] + k[2] * t[2:]


def overlay_rgba(cov, rgb=LINE_RGB):
    """A coverage image -> a straight-alpha RGBA uint8 picture (row 0 at the bottom, as VTK wants it)."""
    h, w = cov.shape
    out = np.empty((h, w, 4), np.uint8)
    out[..., 0], out[..., 1], out[..., 2] = rgb
    out[..., 3] = np.rint(cov * 255.0).astype(np.uint8)
    return out


def hi_scale(w, h):
    """How many times larger than the window the hidden picture is (1 ... 2, in steps of a quarter): as large as MAX_HI_PIXELS allows."""
    s = math.sqrt(MAX_HI_PIXELS / max(1.0, float(w) * float(h)))
    return max(1.0, min(2.0, math.floor(s * 4.0) / 4.0))


# ---------------------------------------------------------------------------------------------------------------- the hidden picture
class IdPicture:
    """An off-screen picture of a model in which each pixel holds the number of the face it shows (and the depth).
    set_scene([(mesh, face number per cell (int array), 4x4 matrix or None), ...]) gives it the model; capture(camera, w, h) takes the picture
    from a camera: -> (F int32 (h, w), zb float32 (h, w), (near, far)), row 0 at the bottom."""

    def __init__(self):
        self.pl = None
        self.actors = []
        self.by_item = {}
        self.size = None

    def _plotter(self, w, h):
        if self.pl is None:
            self.pl = pv.Plotter(off_screen=True, window_size=(int(w), int(h)), lighting="none")
            try:
                self.pl.ren_win.SetMultiSamples(0)
            except Exception:
                pass
            try:
                self.pl.renderer.SetUseFXAA(False)
            except Exception:
                pass
            self.pl.set_background("black")
            self.size = (int(w), int(h))
        return self.pl

    def set_scene(self, items):
        pl = self._plotter(64, 64) if self.pl is None else self.pl
        for a in self.actors:
            try:
                pl.remove_actor(a, render=False)
            except Exception:
                pass
        self.actors = []
        self.by_item = {}
        for i, (mesh, ids, matrix) in enumerate(items or []):
            if mesh is None or mesh.n_cells == 0:
                continue
            m = mesh.copy(deep=False)
            m.clear_data()
            m.cell_data["_id_rgb"] = encode_ids(ids)
            a = pl.add_mesh(m, scalars="_id_rgb", rgb=True, preference="cell", lighting=False, show_scalar_bar=False, reset_camera=False,
                            smooth_shading=False, pickable=False)
            if matrix is not None:
                a.user_matrix = np.asarray(matrix, float)
            self.actors.append(a)
            self.by_item[i] = a

    def set_matrix(self, i, matrix):
        """Move item i of the scene (the model of a part in an assembly) to a new place."""
        a = self.by_item.get(i)
        if a is not None:
            a.user_matrix = np.eye(4) if matrix is None else np.asarray(matrix, float)

    def capture(self, camera, w, h):
        pl = self._plotter(w, h)
        w, h = int(w), int(h)
        if self.size != (w, h):
            pl.ren_win.SetSize(w, h)
            self.size = (w, h)
        cam = pl.camera
        cam.position = tuple(camera.position)
        cam.focal_point = tuple(camera.focal_point)
        cam.up = tuple(camera.up)
        cam.view_angle = float(camera.view_angle)
        cam.parallel_projection = bool(camera.GetParallelProjection())
        if cam.parallel_projection:
            cam.parallel_scale = float(camera.parallel_scale)
        pl.renderer.ResetCameraClippingRange()
        pl.ren_win.Render()
        clip = tuple(cam.GetClippingRange())
        F = decode_ids(self._read_rgba(w, h))
        zb = self._read_depth(w, h)
        return F, zb, clip

    def _read_rgba(self, w, h):
        rw = self.pl.ren_win
        arr = vtk.vtkUnsignedCharArray()
        try:
            rw.GetRGBACharPixelData(0, 0, w - 1, h - 1, 0, arr)
            a = vtk_to_numpy(arr)
            if a.size == w * h * 4:
                return a.reshape(h, w, 4).copy()
        except Exception:
            pass
        f = vtk.vtkWindowToImageFilter()
        f.SetInput(rw)
        f.SetInputBufferTypeToRGBA()
        f.ReadFrontBufferOff()
        f.Update()
        im = f.GetOutput()
        return vtk_to_numpy(im.GetPointData().GetScalars()).reshape(h, w, 4).copy()

    def _read_depth(self, w, h):
        rw = self.pl.ren_win
        arr = vtk.vtkFloatArray()
        try:
            rw.GetZbufferData(0, 0, w - 1, h - 1, arr)
            a = vtk_to_numpy(arr)
            if a.size == w * h:
                return a.reshape(h, w).astype(np.float32, copy=True)
        except Exception:
            pass
        f = vtk.vtkWindowToImageFilter()
        f.SetInput(rw)
        f.SetInputBufferTypeToZBuffer()
        f.ReadFrontBufferOff()
        f.Update()
        im = f.GetOutput()
        return vtk_to_numpy(im.GetPointData().GetScalars()).reshape(h, w).astype(np.float32, copy=True)

    def close(self):
        pl, self.pl, self.actors, self.by_item = self.pl, None, [], {}
        if pl is not None:
            try:
                pl.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------------------------------------------- the picture over the 3D view
class _Overlay:
    """A second renderer on the window's render window, in front of the 3D view, showing one RGBA picture pixel for pixel."""

    def __init__(self, ren_win):
        self.rw = ren_win
        self.ren = vtk.vtkRenderer()
        self.ren.SetLayer(max(1, ren_win.GetNumberOfLayers()))
        ren_win.SetNumberOfLayers(self.ren.GetLayer() + 1)
        self.ren.InteractiveOff()
        self.ren.SetUseFXAA(False)
        self.ren.SetBackgroundAlpha(0.0)
        self.img = vtk.vtkImageData()
        self.actor = vtk.vtkImageActor()
        self.actor.InterpolateOff()
        self.actor.GetMapper().SetInputData(self.img)
        self.actor.VisibilityOff()
        self.ren.AddActor(self.actor)
        ren_win.AddRenderer(self.ren)
        self.size = None
        self.shown = False

    def set_image(self, rgba):
        h, w = rgba.shape[:2]
        self.img.SetDimensions(w, h, 1)
        self.img.SetSpacing(1, 1, 1)
        arr = numpy_to_vtk(np.ascontiguousarray(rgba).reshape(-1, 4), deep=True, array_type=vtk.VTK_UNSIGNED_CHAR)
        arr.SetName("rgba")
        self.img.GetPointData().SetScalars(arr)
        self.img.Modified()
        if self.size != (w, h):
            cam = self.ren.GetActiveCamera()
            cam.ParallelProjectionOn()
            cam.SetFocalPoint(w / 2.0 - 0.5, h / 2.0 - 0.5, 0)
            cam.SetPosition(w / 2.0 - 0.5, h / 2.0 - 0.5, 100)
            cam.SetViewUp(0, 1, 0)
            cam.SetParallelScale(h / 2.0)
            cam.SetClippingRange(1, 200)
            self.size = (w, h)

    def show(self, on):
        self.actor.SetVisibility(bool(on))
        self.shown = bool(on)

    def remove(self):
        try:
            self.rw.RemoveRenderer(self.ren)
        except Exception:
            pass


def _signature(pl):
    """What the picture depends on in the window: the camera and the size (not the clipping range, which changes at every render)."""
    cam = pl.renderer.GetActiveCamera()
    return (tuple(round(v, 7) for v in cam.GetPosition()), tuple(round(v, 7) for v in cam.GetFocalPoint()), tuple(round(v, 7) for v in cam.GetViewUp()),
            round(cam.GetViewAngle(), 6), bool(cam.GetParallelProjection()), round(cam.GetParallelScale(), 6), tuple(pl.ren_win.GetSize()))


class OutlineLayer:
    """The outlines of one 3D view.  A window makes one with its plotter and calls
         set_scene(items, pairs, motion_actors=[...], style=...)   after it has drawn the model: items = [(mesh, face number per cell, matrix)]
         clear()                                                   when there is nothing to outline
    From then on the layer watches the window: while the camera moves it shows `motion_actors` (the old line actors), when the view has been
    still for QUIET_MS it takes the hidden picture, finds the outlines in a worker thread and shows them over the view instead.
    .stats gives the last timings (ms); .active is False when the layer is off (OPARA_OUTLINES=0, no VTK, or it failed once)."""

    def __init__(self, plotter, qt=True):
        self.pl = plotter
        self.active = pv is not None and os.environ.get("OPARA_OUTLINES", "1") != "0"
        self.items, self.pairs, self.motion = [], None, []
        self.style = {"rgb": LINE_RGB, "scale": 1.0}
        self.picture = IdPicture() if self.active else None
        self.overlay = None
        self.sig = None              # the view the overlay shows
        self._seen = None            # the view of the last frame
        self.last = None             # (F, zb, clip, size) of the picture the overlay was made from (picking reads it, pick_view)
        self._pv = None              # (last, PickView) kept for the picture on show
        self.stats = {}
        self.readout = None          # (label, timer) of the Playground read-out, see attach_readout
        self.gen = 0
        self.error = None
        self._timer = None
        self._obs = None
        self._busy = False
        self._qt = qt
        self._start_timer()
        if self.active:
            try:
                self.overlay = _Overlay(self.pl.ren_win)
                self._obs = self.pl.ren_win.AddObserver("StartEvent", self._before_render)
            except Exception as ex:                  # noqa: BLE001
                self._fail(ex)

    # ---- plumbing
    def _start_timer(self):
        if not self._qt or not self.active:
            return
        try:
            from PyQt6.QtCore import QObject, QTimer, pyqtSignal

            class _Bridge(QObject):
                ready = pyqtSignal(object)

            self._bridge = _Bridge()
            self._bridge.ready.connect(self._finish)
            self._timer = QTimer()
            self._timer.setSingleShot(True)
            self._timer.timeout.connect(self.refresh)
        except Exception as ex:                      # noqa: BLE001
            self._fail(ex)

    def _fail(self, ex):
        self.error = repr(ex)
        self.active = False
        self._show_motion(True)
        if self.overlay is not None:
            self.overlay.show(False)

    def _show_motion(self, on):
        for a in self.motion:
            try:
                a.SetVisibility(bool(on))
            except Exception:
                pass

    def _arm(self, ms):
        if self._timer is not None:
            self._timer.start(int(ms))

    def sync_visible(self):
        """Put the old line actors and the picture in the state the current view calls for (also after the window drew the scene again)."""
        if not self.active or self.overlay is None:
            self._show_motion(True)
            return
        fresh = self.sig is not None and self.sig == _signature(self.pl) and self.items
        self.overlay.show(bool(fresh))
        self._show_motion(not fresh)

    def _before_render(self, *_a):
        """Called just before the window draws a frame: when the view has moved since the picture was made, the picture is hidden for this very
        frame and the old lines are shown, and the picture is asked for again when the view is still."""
        try:
            if not self.active or self.overlay is None:
                return
            cur = _signature(self.pl)
            changed = cur != self._seen              # a frame of the same view (a label repainting over it, say) is not a move
            self._seen = cur
            if self.sig is not None and self.sig != cur:
                self.overlay.show(False)
                self._show_motion(True)
                self.sig = None
                self.gen += 1
                self._arm(QUIET_MS)
            elif changed and self.sig is None and self.items and not self._busy:
                self._arm(QUIET_MS)                  # a view with no picture yet that has just moved: make it when it has been still for a moment
        except Exception as ex:                      # noqa: BLE001
            self._fail(ex)

    # ---- the scene
    def set_scene(self, items, pairs=None, motion_actors=(), style=None):
        """The model this window shows: items = [(PolyData, int array of the face number of each cell, 4x4 matrix or None)]."""
        self.items, self.pairs, self.motion = list(items or []), pairs, list(motion_actors or [])
        if style:
            self.style = dict(self.style, **style)
        self.sig = None
        self.last = None
        self.gen += 1
        if not self.active:
            self._show_motion(True)
            return
        try:
            self.overlay.show(False)
            self._show_motion(True)
            if self.items:
                self.picture.set_scene(self.items)
                self._arm(30 if self._timer is not None else 0)
        except Exception as ex:                      # noqa: BLE001
            self._fail(ex)

    def touch(self):
        """The model changed but the camera did not (a part was moved): the picture shows what was, so hide it and show the old lines; a new
        picture is made when things have been still for a moment."""
        self.sig = None
        self.last = None
        self.gen += 1
        if not self.active or self.overlay is None:
            return
        self.overlay.show(False)
        self._show_motion(True)
        if self.items:
            self._arm(QUIET_MS)

    def set_matrices(self, matrices):
        """The parts of the scene moved: matrices[i] is the new 4x4 of item i (None = no change of that one)."""
        if not self.active or self.picture is None:
            return
        try:
            moved = False
            for i, M in enumerate(matrices):
                if M is None or i >= len(self.items):
                    continue
                m, ids, old = self.items[i]
                if old is not None and np.array_equal(np.asarray(old, float), np.asarray(M, float)):
                    continue
                self.items[i] = (m, ids, np.array(M, float))
                self.picture.set_matrix(i, M)
                moved = True
            if moved:
                self.touch()
        except Exception as ex:                      # noqa: BLE001
            self._fail(ex)

    def pick_view(self):
        """A pixelpick.PickView of the picture on show, or None when there is none that fits the view as it is now: the layer is off, the picture is
        still being made, or the view or the model has changed since (picking then falls back on rays)."""
        try:
            if not self.active or self.last is None or self.sig is None or not self.items:
                return None
            if self.sig != _signature(self.pl):
                return None
            if self._pv is None or self._pv[0] is not self.last:
                import pixelpick
                self._pv = (self.last, pixelpick.PickView.make(self.pl.renderer.GetActiveCamera(), self.last))
            return self._pv[1]
        except Exception:                        # noqa: BLE001
            return None

    def clear(self):
        self.items, self.pairs, self.motion = [], None, []
        self.sig = None
        self.last = None
        self.gen += 1
        if self.overlay is not None:
            self.overlay.show(False)
        if self.picture is not None and self.picture.pl is not None:
            try:
                self.picture.set_scene([])
            except Exception:
                pass

    # ---- one refresh
    def refresh(self, wait=False):
        """Take the picture now if the view is still; the outlines appear a moment later (wait=True: they are there when this returns, for tests)."""
        if not self.active or not self.items or self.overlay is None:
            return False
        if self._busy:
            self._arm(QUIET_MS)
            return False
        try:
            sig = _signature(self.pl)
            w, h = self.pl.ren_win.GetSize()
            if w < 8 or h < 8:
                return False
            s = hi_scale(w, h)
            t0 = time.perf_counter()
            F, zb, clip = self.picture.capture(self.pl.renderer.GetActiveCamera(), int(round(w * s)), int(round(h * s)))
            t1 = time.perf_counter()
        except Exception as ex:                      # noqa: BLE001
            self._fail(ex)
            return False
        gen = self.gen
        args = dict(F=F, zb=zb, clip=clip, fovy=self.pl.renderer.GetActiveCamera().GetViewAngle(), out_shape=(h, w), scale=F.shape[0] / float(h),
                    pairs=self.pairs, parallel=bool(self.pl.renderer.GetActiveCamera().GetParallelProjection()),
                    pscale=self.pl.renderer.GetActiveCamera().GetParallelScale(), style=dict(self.style))
        job = (gen, sig, (w, h), s, t1 - t0, args)
        self._busy = True
        if wait or self._timer is None:
            self._finish(self._compute(job))
        else:
            threading.Thread(target=lambda: self._bridge.ready.emit(self._compute(job)), daemon=True).start()
        return True

    @staticmethod
    def _compute(job):
        gen, sig, size, s, t_pic, a = job
        t0 = time.perf_counter()
        try:
            keys, sharp = a["pairs"] if a["pairs"] is not None else (None, None)
            width = WIDTH_PER_LINE_PX * float(settings.get("line_px")) * a["style"].get("scale", 1.0)
            cov = edge_coverage(a["F"], a["zb"], a["clip"], a["fovy"], a["out_shape"], a["scale"], keys, sharp, width_px=width, parallel=a["parallel"],
                                parallel_scale=a["pscale"])
            rgba = overlay_rgba(cov, a["style"].get("rgb", LINE_RGB))
            return dict(gen=gen, sig=sig, size=size, rgba=rgba, F=a["F"], zb=a["zb"], clip=a["clip"], scale=s, ms_pic=t_pic * 1000.0,
                        ms_detect=(time.perf_counter() - t0) * 1000.0, error=None)
        except Exception as ex:                      # noqa: BLE001
            return dict(gen=gen, sig=sig, error=ex)

    def _finish(self, r):
        self._busy = False
        try:
            if r.get("error") is not None:
                self._fail(r["error"])
                return
            if not self.active or r["gen"] != self.gen or r["sig"] != _signature(self.pl):
                if self.active and self.items and self.sig is None:
                    self._arm(QUIET_MS)              # the view moved while the picture was being made: make it again when it is still
                return
            t0 = time.perf_counter()
            self.overlay.set_image(r["rgba"])
            self.sig = r["sig"]
            self.last = (r["F"], r["zb"], r["clip"], r["size"])
            self.overlay.show(True)
            self._show_motion(False)
            self.pl.render()
            self.stats = dict(picture_ms=round(r["ms_pic"], 1), detect_ms=round(r["ms_detect"], 1), show_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                              size=r["size"], scale=r["scale"])
        except Exception as ex:                      # noqa: BLE001
            self._fail(ex)

    def close(self):
        self.active = False
        if self._obs is not None:
            try:
                self.pl.ren_win.RemoveObserver(self._obs)
            except Exception:
                pass
        if self.overlay is not None:
            self.overlay.remove()
        if self.picture is not None:
            self.picture.close()


# ---------------------------------------------------------------------------------------------------------------- the Playground read-out
def attach_readout(layer, widget, tag, lift=0):
    """Playground build only (a normal OpenPara returns None): a small label at the bottom right of `widget` (the 3D view; `lift` pixels higher when something else sits there) with the timings of the
    last picture of `layer` - the picture (hidden render + read back), the detector, the showing - and a line per picture in outlines.log in the
    user folder (with the graphics card's name on the first line), so the speed can be read off a real computer.  Returns the timer."""
    try:
        import channel
        if channel.name_of_channel() != "playground":
            return None
        from PyQt6.QtCore import QTimer, Qt
        from PyQt6.QtWidgets import QLabel
        import paths
    except Exception:                                    # noqa: BLE001
        return None
    lbl = QLabel("", widget)
    lbl.setStyleSheet("background:rgba(255,255,255,170); color:#16324f; padding:2px 6px; border-radius:4px; font-size:11px;")
    lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    lbl.hide()
    log = os.path.join(paths.user_dir(), "outlines.log")
    state = {"seen": None, "header": False}

    def gpu():
        try:
            txt = layer.pl.ren_win.ReportCapabilities()
            for line in str(txt).splitlines():
                if "renderer string" in line.lower() or "vendor string" in line.lower() or "version string" in line.lower():
                    yield line.strip()
        except Exception:                                # noqa: BLE001
            return

    def write(line):
        try:
            if os.path.exists(log) and os.path.getsize(log) > 200_000:
                os.replace(log, log + ".old")
            with open(log, "a", encoding="utf-8") as f:
                if not state["header"]:
                    state["header"] = True
                    f.write("# %s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), " | ".join(gpu())))
                f.write(line + "\n")
        except OSError:
            pass

    def tick():
        st = dict(layer.stats)
        if not layer.active:
            text = "outlines off" + (": " + str(layer.error)[:60] if layer.error else "")
        elif not st:
            text = "outlines: waiting for the first picture"
        else:
            text = "outlines %dx%d @%gx   picture %.0f   detect %.0f   show %.0f ms" % (st["size"][0], st["size"][1], st["scale"], st["picture_ms"], st["detect_ms"], st["show_ms"])
        if st and st != state["seen"]:
            state["seen"] = st
            cells = sum(int(m.n_cells) for m, _i, _m in layer.items if m is not None)
            write("%s %s %dx%d scale=%g picture=%.1f detect=%.1f show=%.1f cells=%d" % (time.strftime("%H:%M:%S"), tag, st["size"][0], st["size"][1], st["scale"],
                                                                                         st["picture_ms"], st["detect_ms"], st["show_ms"], cells))
        elif not layer.active and state["seen"] != "off":
            state["seen"] = "off"
            write("%s %s off %s" % (time.strftime("%H:%M:%S"), tag, layer.error))
        lbl.setText(text)
        lbl.adjustSize()
        lbl.move(max(0, widget.width() - lbl.width() - 8), max(0, widget.height() - lbl.height() - 8 - int(lift)))
        lbl.show()
        lbl.raise_()

    timer = QTimer(widget)
    timer.timeout.connect(tick)
    timer.start(500)
    layer.readout = (lbl, timer)
    return timer
