"""st_dots.py - which dots a picture gets: its own LiDAR dots, the SLAM map's dots that are sure enough and were never seen through, or both (numpy and scipy only, no Qt).

The map shows, from a picture's place, one dot per cube it can see (st_core.view_from_map).  Each cube has a confidence (how often it was seen, how well the places agree) and a free-space
verdict (how often the LiDAR looked THROUGH it later, which is what a thing that moved and left looks like).  A map dot is used when its confidence is at least the cutoff, counting only
looks that were not through the cube (static_only), and the cube does not look like something that moved.

Modes:
    plain   the picture's own dots only: what the dataset has.
    add     the own dots, plus the map's sure, still dots where the picture has none.  The picture's own measurement always wins: a map dot is left out when an own dot on the same pixel
            or within a few pixels of it says another distance.
    map     the map's sure, still dots only (the own dots are not used).  This throws away what the picture measured of things that move, so it is not the one to start with.
"""
import numpy as np
from scipy.spatial import cKDTree

MODES = (
    ("plain", "The picture's own dots only (as recorded)"),
    ("add", "Own dots plus the map's sure, still dots"),
    ("map", "The map's sure, still dots only"),
)
MODE_KEYS = tuple(k for k, _ in MODES)
CUTOFF = 0.75                       # the confidence from which a map dot is used
CONFLICT_PX = 5.0                   # a map dot this close (pixels) to an own dot that says another distance is left out
SAME_PX = 0.75                      # ... and one this close is on the same pixel: the own dot is kept


def sure_mask(view, cutoff=CUTOFF, static_only=True):
    """Which dots of a MapView (st_core.MapView) are sure enough: confidence (the one that counts only looks that were not through the cube, when static_only) at least the cutoff, and not a
    cube that looks like something that moved."""
    n = 0 if view is None else len(view.z)
    if n == 0:
        return np.zeros(0, bool)
    c = view.static if (static_only and view.static is not None) else view.conf
    ok = np.asarray(c) >= float(cutoff)
    if static_only and view.moving is not None:
        ok &= ~np.asarray(view.moving, bool)
    return ok


def choose(own_u, own_v, own_z, view, mode="add", cutoff=CUTOFF, static_only=True, conflict_px=CONFLICT_PX, tol_abs=0.10, tol_rel=0.05):
    """The dots a picture gets in a mode.  -> (u, v, z, source): source 0 = an own dot, 1 = a map dot (u, v in pixels, z the distance along the camera's axis in metres)."""
    own_u, own_v, own_z = (np.asarray(a, np.float64) for a in (own_u, own_v, own_z))
    if mode not in MODE_KEYS:
        raise ValueError(f"mode must be one of {MODE_KEYS}")
    e = np.zeros(0)
    keep = sure_mask(view, cutoff, static_only) if mode != "plain" else np.zeros(0, bool)
    mu = np.asarray(view.u, np.float64)[keep] if mode != "plain" and len(keep) else e
    mv = np.asarray(view.v, np.float64)[keep] if mode != "plain" and len(keep) else e
    mz = np.asarray(view.z, np.float64)[keep] if mode != "plain" and len(keep) else e
    if mode == "plain":
        return own_u, own_v, own_z, np.zeros(len(own_z), np.int8)
    if mode == "map":
        return mu, mv, mz, np.ones(len(mz), np.int8)
    if len(mz) and len(own_z):
        d, j = cKDTree(np.stack([own_u, own_v], 1)).query(np.stack([mu, mv], 1), k=1)
        oz = own_z[j]
        disagree = np.abs(mz - oz) > np.maximum(tol_abs, tol_rel * oz)
        drop = (d < SAME_PX) | ((d <= conflict_px) & disagree)
        mu, mv, mz = mu[~drop], mv[~drop], mz[~drop]
    return (np.concatenate([own_u, mu]), np.concatenate([own_v, mv]), np.concatenate([own_z, mz]),
            np.concatenate([np.zeros(len(own_z), np.int8), np.ones(len(mz), np.int8)]))


def depth_image(u, v, z, W, H):
    """A depth image (H, W) uint16 millimetres (0 = no dot) from dots: each dot goes to its nearest pixel; where two land on one pixel the nearer wins (the Trainer's own rule)."""
    u, v, z = np.asarray(u, np.float64), np.asarray(v, np.float64), np.asarray(z, np.float64)
    ui, vi = np.rint(u).astype(np.int64), np.rint(v).astype(np.int64)
    ok = (ui >= 0) & (ui < W) & (vi >= 0) & (vi < H) & np.isfinite(z) & (z > 0)
    mm = np.clip(np.rint(z[ok] * 1000.0), 1, 65535).astype(np.uint16)
    flat = np.full(W * H, 65535, np.uint16)
    np.minimum.at(flat, vi[ok] * W + ui[ok], mm)
    flat[flat == 65535] = 0
    return flat.reshape(H, W)
