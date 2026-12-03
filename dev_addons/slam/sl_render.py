"""sl_render.py - draws a map of points as a picture: seen from a point that can be moved round it, or from straight above (numpy only: no Qt, so the tests read the pixels).

    colours_of(points, intensity, mode)      a colour for each point: by height ("height"), by how bright the LiDAR saw it ("intensity") or all alike ("flat")
    View                                     where the picture is taken from: turn (yaw, pitch), distance, the point looked at, and whether it is the top view
    fit(points)                              a View that shows all of the points
    render(points, rgb, view, w, h, path)    the picture (h, w, 3) uint8: the nearest point wins each pixel, far points are a little dimmer, the path of the rig drawn over it

Points must already stand the right way up (z is up): see sl_core.up_rotation.
"""
import math
from dataclasses import dataclass, field

import numpy as np

HEIGHT_RAMP = ("#7c4dcc", "#2f6fed", "#0e9488", "#2e8b57", "#c27a00", "#d6453d")      # low ... high: purple, blue, teal, green, amber, red (hues of the palette)
INTENSITY_RAMP = ("#5f6b7a", "#808a9c", "#cbd3e0", "#ffffff")                          # dull ... bright: greys of the palette
FLAT = "#cbd3e0"
BACKGROUND = "#10204d"                                                               # the kit's navy ink
PATH = "#ff7300"
START = "#00b4ff"
END = "#ffffff"
FOV_DEG = 55.0
NEAR = 0.2
POINT_PX = 2


def _rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float64)


def ramp(stops, t):
    """Colours (..., 3) uint8 for positions t (0 to 1) along the colours `stops` (hex strings)."""
    s = np.stack([_rgb(h) for h in stops])
    t = np.clip(np.nan_to_num(np.asarray(t, np.float64), nan=0.0), 0.0, 1.0) * (len(s) - 1)
    k = np.minimum(t.astype(int), len(s) - 2)
    f = (t - k)[..., None]
    return np.round(s[k] * (1 - f) + s[k + 1] * f).astype(np.uint8)


def colours_of(points, intensity=None, mode="height"):
    """(N,3) uint8: a colour for each point.  Height and intensity are stretched between the 2nd and the 98th percentile, so a few stray points do not wash the rest out."""
    p = np.asarray(points, np.float64).reshape(-1, 3)
    n = len(p)
    if n == 0:
        return np.zeros((0, 3), np.uint8)
    if mode == "intensity" and intensity is not None:
        v = np.asarray(intensity, np.float64)
        stops = INTENSITY_RAMP
    elif mode == "flat":
        return np.tile(_rgb(FLAT).astype(np.uint8), (n, 1))
    else:
        v = p[:, 2]
        stops = HEIGHT_RAMP
    lo, hi = np.percentile(v, [2, 98])
    if hi - lo < 1e-9:
        return ramp(stops, np.full(n, 0.5))
    return ramp(stops, (v - lo) / (hi - lo))


@dataclass
class View:
    yaw: float = 0.8                                  # turn about the vertical axis (radians): where the eye is, seen from above
    pitch: float = 0.5                                # how high the eye is above the map's level (radians)
    dist: float = 20.0                                # how far the eye is from the point looked at (m)
    centre: np.ndarray = field(default_factory=lambda: np.zeros(3))
    top: bool = False                                 # the view from straight above: no perspective, north (+y of the map) up the picture
    scale: float = 10.0                               # the top view: pixels to the metre

    def copy(self):
        return View(self.yaw, self.pitch, self.dist, np.array(self.centre, float), self.top, self.scale)


def fit(points, w=800, h=600, top=False):
    """A View that shows all of `points` (the middle of the bulk of them, far enough to take in the 2nd to 98th percentile)."""
    p = np.asarray(points, np.float64).reshape(-1, 3)
    v = View(top=top)
    if not len(p):
        return v
    lo, hi = np.percentile(p, [2, 98], axis=0)
    v.centre = (lo + hi) / 2
    ext = hi - lo
    radius = max(float(np.linalg.norm(ext)) / 2, 1.0)
    v.dist = radius / math.tan(math.radians(FOV_DEG) / 2) * 1.05
    v.scale = max(min(w / max(ext[0], 1.0), h / max(ext[1], 1.0)) * 0.92, 0.05)
    return v


def _camera(view):
    eye = view.centre + view.dist * np.array([math.cos(view.pitch) * math.cos(view.yaw), math.cos(view.pitch) * math.sin(view.yaw), math.sin(view.pitch)])
    f = view.centre - eye
    f /= np.linalg.norm(f)
    r = np.cross(f, np.array([0.0, 0.0, 1.0]))
    if np.linalg.norm(r) < 1e-9:
        r = np.array([1.0, 0.0, 0.0])
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    return eye, f, r, u


def project(points, view, w, h):
    """Where points land in a picture of w x h pixels -> (x, y, depth) arrays (float); depth <= 0 or NEAR means behind the eye (not drawn)."""
    p = np.asarray(points, np.float64).reshape(-1, 3)
    if view.top:
        x = w / 2 + (p[:, 0] - view.centre[0]) * view.scale
        y = h / 2 - (p[:, 1] - view.centre[1]) * view.scale
        return x, y, (view.centre[2] + 1e6) - p[:, 2]                      # the nearest is the highest
    eye, f, r, u = _camera(view)
    d = p - eye
    z = d @ f
    fpx = (h / 2) / math.tan(math.radians(FOV_DEG) / 2)
    with np.errstate(divide="ignore", invalid="ignore"):
        x = w / 2 + fpx * (d @ r) / z
        y = h / 2 - fpx * (d @ u) / z
    return x, y, z


def _line(img, xs, ys, rgb, width=2):
    """Joins the points (xs, ys) in order with a line (pixels, clipped to the picture)."""
    h, w = img.shape[:2]
    if len(xs) < 2:
        return
    px, py = [], []
    for i in range(len(xs) - 1):
        n = int(min(2000, max(abs(xs[i + 1] - xs[i]), abs(ys[i + 1] - ys[i]), 1)))
        px.append(np.linspace(xs[i], xs[i + 1], n, endpoint=False))
        py.append(np.linspace(ys[i], ys[i + 1], n, endpoint=False))
    px, py = np.concatenate(px), np.concatenate(py)
    for oy in range(width):
        for ox in range(width):
            x = np.round(px).astype(np.int64) + ox
            y = np.round(py).astype(np.int64) + oy
            ok = (x >= 0) & (x < w) & (y >= 0) & (y < h)
            img[y[ok], x[ok]] = rgb


def _mark(img, x, y, rgb, r=4):
    h, w = img.shape[:2]
    if not (np.isfinite(x) and np.isfinite(y)):
        return
    x, y = int(round(x)), int(round(y))
    img[max(0, y - r):min(h, y + r + 1), max(0, x - r):min(w, x + r + 1)] = rgb


def render(points, rgb, view, w, h, path=None, point_px=POINT_PX, fog=True):
    """The picture of `points` (N,3) coloured `rgb` (N,3 uint8) as `view` sees them: (h, w, 3) uint8.  `path` (K,3) is the path of the rig, drawn as a line with its start and end marked."""
    w, h = int(max(w, 1)), int(max(h, 1))
    img = np.empty((h, w, 3), np.uint8)
    img[:] = _rgb(BACKGROUND).astype(np.uint8)
    p = np.asarray(points, np.float64).reshape(-1, 3)
    if len(p):
        x, y, z = project(p, view, w, h)
        ok = np.isfinite(x) & np.isfinite(y) & (z > (0 if view.top else NEAR)) & (x >= 0) & (x < w - point_px) & (y >= 0) & (y < h - point_px)
        idx = np.nonzero(ok)[0]
        if len(idx):
            xi, yi = x[idx].astype(np.int64), y[idx].astype(np.int64)
            order = np.argsort(z[idx], kind="stable")
            pix = (yi * w + xi)[order]
            _u, first = np.unique(pix, return_index=True)                      # the first of each pixel in order of depth is the nearest
            keep = idx[order[first]]
            col = np.asarray(rgb, np.float64)[keep]
            if fog and not view.top and len(keep) > 1:
                zz = z[keep]
                lo, hi = float(zz.min()), float(zz.max())
                col = col * (1.0 - 0.45 * (zz - lo) / max(hi - lo, 1e-9))[:, None]
            col = np.clip(np.round(col), 0, 255).astype(np.uint8)
            xk, yk = x[keep].astype(np.int64), y[keep].astype(np.int64)
            for oy in range(point_px):
                for ox in range(point_px):
                    img[yk + oy, xk + ox] = col
    if path is not None and len(path) > 1:
        px, py, pz = project(np.asarray(path, np.float64), view, w, h)
        good = np.isfinite(px) & np.isfinite(py) & (pz > (0 if view.top else NEAR))
        if good.sum() > 1:
            _line(img, px[good], py[good], _rgb(PATH).astype(np.uint8))
            _mark(img, px[good][0], py[good][0], _rgb(START).astype(np.uint8))
            _mark(img, px[good][-1], py[good][-1], _rgb(END).astype(np.uint8))
    return img
