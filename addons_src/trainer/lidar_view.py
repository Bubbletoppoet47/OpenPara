"""lidar_view.py - what a depth map looks like: the colours, the legend, the picture under it, the map the plain interpolation makes from a frame's dots.  numpy and Pillow only; the
window that shows it is lidar_view_dialog.py, the network's own map comes from lidar_predict.py (the training Python has PyTorch, this one need not).

The colour of a distance: near is warm and bright, far is cool and dark, on a ramp made of four colours of OpenPara's palette (sand, teal, blue, navy) whose lightness only goes down.  The
steps are even in the logarithm of the distance (the same step in the picture means the same ratio: 1 m to 2 m looks like 10 m to 20 m), from 0.3 m to the maximum range.  A cell with no
answer is the neutral grey, except in the map of a network that says "insufficient LiDAR support" where it cannot tell: there the cell is white (colorize(..., blank=True)), which is not "far"
(navy) and not "no data" (grey): the network says the cell is outside what it can predict.
"""
import math

import numpy as np

import lidar_data as ld

RAMP = ("#dabe8f", "#0e9488", "#2d60c4", "#10204d")                   # near ... far: sand, teal, blue, navy (all of the palette)
NO_DATA = "#808a9c"                                                   # the kit's grey
BLANK = "#ffffff"                                                     # a network's blank cell: insufficient LiDAR support (paper white: not the grey, not the navy)
BLANK_TEXT = ld.SUPPORT_NAME
NICE = (0.5, 1, 2, 3, 5, 7, 10, 15, 20, 30, 50, 70, 100, 150, 200)    # the distances the legend names, those between the nearest answer and the range


def _rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float64)


_STOPS = np.stack([_rgb(h) for h in RAMP])
_GREY = _rgb(NO_DATA)
_BLANK = _rgb(BLANK)


def t_of(m, range_m, dmin=ld.DMIN):
    """Where a distance is on the ramp, 0 (the nearest answer) to 1 (the range): even in the logarithm, held between the two.  NaN stays NaN."""
    m = np.asarray(m, np.float64)
    lo, hi = math.log(dmin), math.log(max(float(range_m), dmin * 1.0001))
    with np.errstate(invalid="ignore", divide="ignore"):
        t = (np.log(np.clip(m, dmin, range_m)) - lo) / (hi - lo)
    return np.where(np.isfinite(m), np.clip(t, 0.0, 1.0), np.nan)


def ramp_at(t):
    """The colour (..., 3) uint8 of positions t (0 to 1; NaN is the no-data grey)."""
    t = np.asarray(t, np.float64)
    pos = np.nan_to_num(np.clip(t, 0.0, 1.0), nan=0.0) * (len(_STOPS) - 1)
    k = np.minimum(pos.astype(int), len(_STOPS) - 2)
    f = (pos - k)[..., None]
    rgb = _STOPS[k] * (1 - f) + _STOPS[k + 1] * f
    rgb = np.where(np.isnan(t)[..., None], _GREY, rgb)
    return np.round(rgb).astype(np.uint8)


def colorize(m, range_m, dmin=ld.DMIN, blank=False):
    """A depth map (h, w) in metres -> a picture (h, w, 3) uint8.  blank=True: a NaN is a cell the network left blank ("insufficient LiDAR support"), white; otherwise it is the no-data grey."""
    img = ramp_at(t_of(m, range_m, dmin))
    if blank:
        img[np.isnan(np.asarray(m, np.float64))] = _BLANK.astype(np.uint8)
    return img


def has_blank(m):
    """Whether a depth map has blank cells (NaN)."""
    return m is not None and bool(np.isnan(np.asarray(m, np.float64)).any())


def ticks(range_m, dmin=ld.DMIN):
    """The marks of the legend: [(position 0 to 1, label)], the nice distances inside (dmin, range) that are not crowded, and the range at the end as "<range> m or more"."""
    out, last = [], -1.0
    for d in NICE:
        if dmin < d < range_m:
            t = float(t_of(d, range_m, dmin))
            if t - last >= 0.07 and 1.0 - t >= 0.07:
                out.append((t, f"{d:g} m"))
                last = t
    out.append((1.0, f"{range_m:g} m or more"))
    return out


def legend_strip(range_m, width=256, dmin=ld.DMIN):
    """The colour bar of the legend as a picture (1, width, 3) uint8, near on the left."""
    return ramp_at(np.linspace(0.0, 1.0, int(width)))[None]


def blend(picture, heat, alpha=0.6):
    """The heat map (h, w, 3) laid over the picture (H, W, 3) uint8, `alpha` of it (0 to 1): the heat map is stretched to the picture's size.  -> (H, W, 3) uint8."""
    from PIL import Image
    picture = np.asarray(picture, np.uint8)
    H, W = picture.shape[:2]
    big = np.asarray(Image.fromarray(np.asarray(heat, np.uint8)).resize((W, H), Image.BILINEAR), np.float64)
    a = float(min(max(alpha, 0.0), 1.0))
    return np.round(picture.astype(np.float64) * (1 - a) + big * a).astype(np.uint8)


# ---------------------------------------------------------------- the maps and the dots of a frame
def frame_dots(frame, reader=ld.read_depth_mm):
    """The dots of a frame: (u, v, z) in the pixels of its picture and metres."""
    return ld.dots_of(reader(frame.depth))


def interpolated_map(dots, W, H, w, h, range_m, k=4):
    """What plain interpolation makes of the dots (u, v, z) of a W x H picture: a map (h, w) of metres, each cell asked at its centre from the k nearest dots, held between 0.3 m and
    the range.  None when there are no dots."""
    u, v, z = dots
    if len(z) == 0:
        return None
    cu, cv = np.meshgrid((np.arange(w) + 0.5) * W / w, (np.arange(h) + 0.5) * H / h)
    est = ld.interpolate_at(u, v, z, cu.ravel(), cv.ravel(), k=k)
    return np.clip(est, ld.DMIN, range_m).reshape(h, w).astype(np.float32)


def nearest_dot(dots, x, y, max_px=8.0):
    """The dot nearest to the place (x, y) of the picture: (metres, how many pixels away), or None when none is within max_px."""
    u, v, z = dots
    if len(z) == 0:
        return None
    d = np.hypot(np.asarray(u, float) - x, np.asarray(v, float) - y)
    i = int(np.argmin(d))
    return (float(z[i]), float(d[i])) if d[i] <= max_px else None


def value_at(m, x, y, W, H):
    """The value of a map (h, w) at the place (x, y) of a W x H picture."""
    h, w = m.shape[:2]
    c, r = ld.cell_of(np.array([int(x)]), np.array([int(y)]), W, H, w, h)
    return float(m[r[0], c[0]])


def readout(m, dots, x, y, W, H, range_m, label="map"):
    """The words for the place (x, y) of the picture: what the map says there and the nearest LiDAR dot (within 8 pixels)."""
    parts = [f"x {int(x)}, y {int(y)}"]
    if m is not None:
        d = value_at(m, x, y, W, H)
        parts.append(f"{label}: " + (BLANK_TEXT if d != d else f"{range_m:g} m or more" if d >= range_m * 0.999 else f"{d:.1f} m"))
    nd = nearest_dot(dots, x, y) if dots is not None else None
    parts.append(f"LiDAR dot: {nd[0]:.2f} m ({nd[1]:.0f} px away)" if nd else "no LiDAR dot here")
    return "   ".join(parts)
