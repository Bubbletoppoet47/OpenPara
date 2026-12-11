"""The lines drawn while the view moves (VW-10 phase 5).

While a view moves, the outline layer (outlines.py) cannot make its picture in time, so the window shows the lines in space instead.  This module
makes those lines look like the ones in the picture: the same colours and the same tangent test.

    build(polys, sharp)    one PolyData for all the edges of a part, a colour per line: sharp edges dark, tangent (smooth) edges lighter
    edge_sharpness(solid)  for each edge of a solid (in the order of solid.edges()): True if it is a sharp edge, False if the faces meet smoothly

Hiding the lines that lie behind a wall while the view moves is NOT done here (it was tried and dropped for now, see planning/ISSUES.md VW-10).
"""
import numpy as np

import outlines

try:
    import pyvista as pv
except Exception:                                    # pragma: no cover - only without pyvista
    pv = None



def edge_sharpness(solid, crease_deg=outlines.CREASE_DEG):
    """A bool for each edge of `solid` in the order of solid.edges(): True = a sharp edge (the faces on its two sides meet at more than crease_deg),
    False = a tangent (smooth) edge.  A seam (a round face meeting itself: only one face lists it) is tangent, as in the picture, where it is not a line at all;
    an edge that cannot be judged is sharp."""
    faces = list(solid.faces())
    edges = list(solid.edges())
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
    sharp = {}
    for h, lst in buckets.items():
        s = False                      # a seam (one face only) stays tangent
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
                s = s or outlines._dihedral(faces[ia], faces[ib], ea) > crease_deg
        sharp[h] = s
    out = np.ones(len(edges), bool)
    for k, e in enumerate(edges):
        try:
            out[k] = sharp.get(hash(e), True)
        except Exception:
            out[k] = True
    return out


def build(polys, sharp=None):
    """A PolyData of the polylines `polys` (those of two or more points): one line cell each, a colour per line in the cell array "rgb".  `sharp` is a
    bool per polyline (see edge_sharpness) or None (all sharp).  None when there is no line."""
    keep = [k for k, p in enumerate(polys) if len(p) >= 2]
    if not keep or pv is None:
        return None
    pts = np.vstack([np.asarray(polys[k], float).reshape(-1, 3) for k in keep])
    lens = np.array([len(polys[k]) for k in keep], np.int64)
    starts = np.concatenate([[0], np.cumsum(lens)[:-1]])
    cells = np.empty(int(lens.sum() + len(keep)), np.int64)
    pos = np.concatenate([[0], np.cumsum(lens + 1)[:-1]])
    cells[pos] = lens
    for k in range(len(keep)):
        cells[pos[k] + 1:pos[k] + 1 + lens[k]] = np.arange(starts[k], starts[k] + lens[k])
    rgb = np.empty((len(keep), 3), np.uint8)
    rgb[:] = outlines.LINE_RGB
    if sharp is not None:
        sh = np.asarray(sharp, bool)
        if len(sh) == len(polys):
            rgb[~sh[keep]] = outlines.LINE_SOFT_RGB
    pd = pv.PolyData()
    pd.points = pts
    pd.lines = cells
    pd.cell_data["rgb"] = rgb
    pd.set_active_scalars("rgb", preference="cell")
    return pd
