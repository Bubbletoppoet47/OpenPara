"""surface.py - a surface mesh from a scan: the point cloud of the Scan map and the path the rig took (numpy, scipy, pyvista; no Qt).

    read_cloud(path)                       a point cloud from a .ply (binary or text) or a .xyz / .txt / .csv file -> Cloud(points, time, intensity)
    read_path(path)                        the rig's path from a .csv in the TUM form (time x y z qx qy qz qw) -> (times, positions)
    find_path_file(cloud_path)             the path file that was saved next to a cloud, or None
    origins_for(points, time, path_t, path_p)  where the rig was when each point was seen
    suggest_voxel(points)                  a first guess for the size of a cube
    build_surface(points, origins, voxel)  -> SurfaceResult: the triangles of the surface that the points and the free space in front of them say

How the surface is found.  A LiDAR point says more than "there is something here": the beam went from the rig to the point without meeting anything, so all the space between them is
empty.  Every point is a ray from where the rig was to the point.  Space the rays passed through is marked empty; near the end of a ray (2 cubes in front of the point and 2 behind)
the cubes get how far in front of the point they are (a signed distance, the average of all rays that came by), and the surface is where this is zero (marching cubes, so it can lie
between the cubes: finer than the cube).  A ray that would run through another measured cube on its way (it grazes a surface, or it was guessed from the wrong place) is not used, so a
wall is never carved away from the other side.  Cubes no ray went through are unknown and count as solid.  At the end only the surface near measured points is kept (the edge of what was
seen, in the air, is not a wall), tiny loose pieces are dropped, and the triangles face the empty space.

It is for a scene that stood still while it was scanned.  A person walking through leaves lone points that make bits of surface; delete them in the viewer.
"""
import math
import os
import time as _time
from dataclasses import dataclass, field

import numpy as np
import pyvista as pv
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from tasks import Cancelled, tick  # noqa: F401  (Cancelled: the progress callback may raise it to stop the work)

MAX_RAYS = 1_500_000            # more points than this: every n-th is used
MAX_CELLS = 30_000_000          # more cubes than this: the cube is made larger
SAMPLE_BUDGET = 3_000_000       # samples along rays worked on at once (memory)
STEP = 0.7                      # distance between samples along a ray, in cubes
TRUNC = 2.0                     # the signed distance goes from +1 to -1 over this many cubes in front of the point and behind it (larger rounds corners more, smaller is noisier)
MARGIN = 2.5                    # a ray is blocked by a measured cube further than this many cubes in front of its own point
KEEP_NEAR = 2.0                 # a triangle is kept when a measured point is within this many cubes
MIN_PIECE = 60                  # loose pieces of fewer triangles than this are dropped
FREE_WEIGHT = 3.0               # how much "a ray went through this cube" counts against the distances measured near a point (in samples): a lone point in the air is outvoted
FREE_UNTIL = 10.0               # ... but only where few samples were measured (fewer than this): where many rays measured the distance, it is theirs alone (no lean to the far side)


class SurfaceError(ValueError):
    """Something the person can fix (a file that is not a point cloud, too few points): the text says what."""


@dataclass
class Cloud:
    points: np.ndarray                      # (N,3) float64
    time: object = None                     # (N,) seconds of the recording each point was seen in (NaN where not known), or None
    intensity: object = None                # (N,) or None


@dataclass
class SurfaceResult:
    mesh: object                            # pyvista.PolyData (triangles), in the units of the points
    voxel: float                            # the size of a cube that was used (may be larger than asked: see notes)
    dims: tuple = (0, 0, 0)
    rays: int = 0                           # rays cast
    blocked: int = 0                        # of those, given up because another measured cube was in the way
    notes: list = field(default_factory=list)
    seconds: float = 0.0

    def summary(self):
        return (f"{self.mesh.n_cells:,} triangles from {self.rays:,} rays ({self.blocked:,} given up), cube {self.voxel * 1000:.1f} mm, grid {self.dims[0]} x {self.dims[1]} x {self.dims[2]}, "
                f"{self.seconds:.1f} s." + ("  " + "  ".join(self.notes) if self.notes else ""))


# ------------------------------------------------------------------------------------------------------------------------------ files
_PLY_TYPES = {"char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1", "short": "i2", "int16": "i2", "ushort": "u2", "uint16": "u2", "int": "i4", "int32": "i4",
              "uint": "u4", "uint32": "u4", "float": "f4", "float32": "f4", "double": "f8", "float64": "f8"}


def _ply(path):
    with open(path, "rb") as f:
        raw = f.read()
    end = raw.find(b"end_header")
    if end < 0 or not raw.startswith(b"ply"):
        raise SurfaceError("This is not a .ply file.")
    nl = raw.find(b"\n", end)
    head = raw[:end].decode("ascii", "replace").replace("\r", "").splitlines()
    body = nl + 1
    fmt = next((ln.split()[1] for ln in head if ln.startswith("format")), "")
    elements, cur = [], None
    for ln in head:
        w = ln.split()
        if not w:
            continue
        if w[0] == "element":
            cur = [w[1], int(w[2]), []]
            elements.append(cur)
        elif w[0] == "property" and cur is not None:
            if w[1] == "list":
                cur[2].append((w[-1], None))
            else:
                if w[1] not in _PLY_TYPES:
                    raise SurfaceError(f"This .ply has a kind of number ({w[1]}) that is not known here.")
                cur[2].append((w[-1], _PLY_TYPES[w[1]]))
    vert = next((e for e in elements if e[0] == "vertex"), None)
    if vert is None or elements[0] is not vert:
        raise SurfaceError("The .ply has no points to read first.")
    names = [n for n, _t in vert[2]]
    if any(t is None for _n, t in vert[2]) or not {"x", "y", "z"} <= set(names):
        raise SurfaceError("The .ply has no x, y, z of the points.")
    n = vert[1]
    if fmt == "ascii":
        txt = raw[body:].decode("ascii", "replace").splitlines()[:n]
        a = np.array([[float(v) for v in ln.split()[:len(names)]] for ln in txt], np.float64).reshape(-1, len(names))
        cols = {k: a[:, i] for i, k in enumerate(names)}
    else:
        order = ">" if fmt == "binary_big_endian" else "<"
        dt = np.dtype([(k, order + t) for k, t in vert[2]])
        if len(raw) - body < n * dt.itemsize:
            raise SurfaceError("The .ply is shorter than its header says.")
        rec = np.frombuffer(raw, dtype=dt, count=n, offset=body)
        cols = {k: rec[k].astype(np.float64) for k in names}
    return cols


def is_cloud(path):
    """True for a file of points without triangles: a .xyz or .pts, or a .ply whose header has no faces (what the Scan map saves)."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xyz", ".pts"):
        return True
    if ext != ".ply":
        return False
    try:
        with open(path, "rb") as f:
            head = f.read(8192)
    except OSError:
        return False
    end = head.find(b"end_header")
    if end < 0 or not head.startswith(b"ply"):
        return False
    for ln in head[:end].decode("ascii", "replace").replace("\r", "").splitlines():
        w = ln.split()
        if len(w) >= 3 and w[0] == "element" and w[1] == "face" and int(w[2]) > 0:
            return False
    return True


def read_cloud(path):
    """A point cloud from a .ply (binary or text; with a `time` property when the Scan map saved it) or a text file of x y z [intensity] lines."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".ply":
        cols = _ply(path)
        P = np.stack([cols["x"], cols["y"], cols["z"]], axis=1)
        t = cols.get("time")
        inten = cols.get("intensity")
        return Cloud(P, t, inten)
    if ext in (".xyz", ".txt", ".csv", ".pts"):
        try:
            a = np.loadtxt(path, comments="#", delimiter="," if ext == ".csv" else None, ndmin=2)
        except ValueError as e:
            raise SurfaceError(f"The text file could not be read as numbers: {e}")
        if a.shape[1] < 3:
            raise SurfaceError("A point file needs x y z on every line.")
        return Cloud(a[:, :3].astype(np.float64), None, a[:, 3] if a.shape[1] > 3 else None)
    raise SurfaceError("A scan is a .ply or .xyz point cloud.")


def read_path(path):
    """The path of the rig from a .csv in the TUM form (time tx ty tz qx qy qz qw; spaces or commas; lines starting with # are notes) -> (times (K,), positions (K,3))."""
    rows = []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for ln in f:
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            w = ln.replace(",", " ").split()
            try:
                v = [float(x) for x in w]
            except ValueError:
                continue                                    # a header line of words
            if len(v) >= 4:
                rows.append(v[:4])
    if len(rows) < 2:
        raise SurfaceError("The path file needs at least two lines of time x y z (the file the Scan map saves with 'Path of the rig').")
    a = np.array(rows, np.float64)
    order = np.argsort(a[:, 0], kind="stable")
    return a[order, 0], a[order, 1:4]


def _looks_like_path(p):
    try:
        read_path(p)
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            first = next((ln for ln in f if ln.strip() and not ln.startswith("#")), "")
        return len(first.replace(",", " ").split()) >= 7
    except (SurfaceError, OSError):
        return False


def find_path_file(cloud_path):
    """The path file saved next to a cloud: the same name with _path, -path or " path" added, or the same name as .csv; or the only .csv in the folder that looks like a path.  None if not found."""
    folder, name = os.path.split(os.path.abspath(cloud_path))
    base = os.path.splitext(name)[0]
    for cand in (f"{base}_path.csv", f"{base}-path.csv", f"{base} path.csv", f"{base}.csv", "path.csv"):
        p = os.path.join(folder, cand)
        if os.path.isfile(p) and _looks_like_path(p):
            return p
    try:
        csvs = [os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f.lower().endswith(".csv")]
    except OSError:
        return None
    paths = [p for p in csvs if _looks_like_path(p)]
    return paths[0] if len(paths) == 1 else None


# ------------------------------------------------------------------------------------------------------------------------------ where the rig was
def origins_for(points, time, path_t, path_p):
    """(N,3): where the rig was when it saw each point.  `time` (the second each point was seen in) is looked up on the path; a point without a time gets the nearest place of the path.
    Returns (origins, how many points had no time)."""
    P = np.asarray(points, np.float64).reshape(-1, 3)
    O = np.empty_like(P)
    known = np.zeros(len(P), bool) if time is None else np.isfinite(np.asarray(time, float))
    if known.any():
        t = np.asarray(time, float)[known]
        for k in range(3):
            O[known, k] = np.interp(t, path_t, path_p[:, k])
    if (~known).any():
        _d, i = cKDTree(path_p).query(P[~known])
        O[~known] = path_p[i]
    return O, int((~known).sum())


def suggest_voxel(points):
    """A first size for a cube: the distance between neighbouring points (about the Scan map's own cube), rounded to 1 or 2 digits."""
    P = np.asarray(points, np.float64).reshape(-1, 3)
    if len(P) < 10:
        return 0.05
    rng = np.random.default_rng(1)
    take = P[rng.choice(len(P), size=min(len(P), 20000), replace=False)]
    d = cKDTree(P).query(take, k=2)[0][:, 1]
    d = d[d > 0]
    if not len(d):
        return 0.05
    v = float(np.median(d))
    mag = 10 ** math.floor(math.log10(v))
    return float(max(0.005, round(v / mag * 2) / 2 * mag))              # 0.047 -> 0.05, 0.13 -> 0.15


# ------------------------------------------------------------------------------------------------------------------------------ the surface
def _chunks(L, mu_len, s):
    """Slices (a, b) of the rays (sorted by length) so that rays x samples of each stays within the memory budget."""
    n = len(L)
    a = 0
    while a < n:
        b = min(n, a + 256)
        while b < n and (min(b + 256, n) - a) * (int((L[min(b + 256, n) - 1] + mu_len) / s) + 2) <= SAMPLE_BUDGET:
            b = min(b + 256, n)
        yield a, b
        a = b


def _fill_pockets(free3, unknown3, passes=4):
    """Cubes no ray went through but with 5 or 6 of their 6 neighbours empty are gaps between the rays, not solid: they are made empty (a few passes, so a gap of 2 or 3 cubes closes too).
    Changes both arrays; returns how many cubes were filled."""
    total = 0
    for _ in range(passes):
        f = free3.astype(np.uint8)
        c = np.zeros(f.shape, np.uint8)
        c[1:] += f[:-1]
        c[:-1] += f[1:]
        c[:, 1:] += f[:, :-1]
        c[:, :-1] += f[:, 1:]
        c[:, :, 1:] += f[:, :, :-1]
        c[:, :, :-1] += f[:, :, 1:]
        add = unknown3 & (c >= 5)
        k = int(add.sum())
        if not k:
            break
        free3 |= add
        unknown3 &= ~add
        total += k
    return total


def build_surface(points, origins, voxel=0.05, trunc=TRUNC, margin=MARGIN, keep_near=KEEP_NEAR, max_rays=MAX_RAYS, max_cells=MAX_CELLS, progress=None, _debug=None):
    """The surface mesh of a scan.  `points` (N,3) and `origins` (N,3): where each point was seen from.  `voxel`: size of a cube (m).  keep_near=None keeps the whole boundary of the
    empty space, also where nothing was measured.  progress(text, fraction) may raise Cancelled.  Raises SurfaceError for what the person can fix."""
    t0 = _time.perf_counter()
    P = np.asarray(points, np.float64).reshape(-1, 3)
    O = np.asarray(origins, np.float64).reshape(-1, 3)
    if len(P) != len(O):
        raise SurfaceError("There must be one place of the rig for every point.")
    good = np.isfinite(P).all(1) & np.isfinite(O).all(1)
    P, O = P[good], O[good]
    if len(P) < 200:
        raise SurfaceError(f"There are too few points to make a surface ({len(P)}).")
    voxel = float(voxel)
    if not voxel > 0:
        raise SurfaceError("The cube has to be larger than zero.")
    notes = []
    pad = (trunc + 2.0) * voxel
    lo = np.minimum(P.min(0), O.min(0)) - pad
    hi = np.maximum(P.max(0), O.max(0)) + pad
    n = np.ceil((hi - lo) / voxel).astype(np.int64) + 1
    if int(n.prod()) > max_cells:
        f = (float(n.prod()) / max_cells) ** (1.0 / 3.0) * 1.001
        asked = voxel
        voxel *= f
        pad = (trunc + 2.0) * voxel
        lo = np.minimum(P.min(0), O.min(0)) - pad
        hi = np.maximum(P.max(0), O.max(0)) + pad
        n = np.ceil((hi - lo) / voxel).astype(np.int64) + 1
        notes.append(f"The scene is large: the cube was made {voxel * 1000:.0f} mm instead of {asked * 1000:.0f} mm to fit the memory.")
    nx, ny, nz = (int(v) for v in n)
    cells = nx * ny * nz

    def lin_of(x):
        ij = np.floor((x - lo) / voxel).astype(np.int64)
        ij[..., 0] = np.clip(ij[..., 0], 0, nx - 1)
        ij[..., 1] = np.clip(ij[..., 1], 0, ny - 1)
        ij[..., 2] = np.clip(ij[..., 2], 0, nz - 1)
        return (ij[..., 0] * ny + ij[..., 1]) * nz + ij[..., 2]

    tick(progress, "Marking the measured cubes", 0.0)
    occ = np.zeros(cells, bool)
    occ[lin_of(P)] = True
    free = np.zeros(cells, bool)
    S = np.zeros(cells, np.float32)
    W = np.zeros(cells, np.float32)

    # the rays
    if len(P) > max_rays:
        pick = np.random.default_rng(7).choice(len(P), size=max_rays, replace=False)
        notes.append(f"{len(P):,} points: every {len(P) / max_rays:.1f}th was used as a ray ({max_rays:,}).")
    else:
        pick = np.arange(len(P))
    d_all = P[pick] - O[pick]
    L_all = np.linalg.norm(d_all, axis=1)
    keep = L_all > 1.5 * voxel                       # a point right at the rig says nothing about the space between
    pick, d_all, L_all = pick[keep], d_all[keep], L_all[keep]
    order = np.argsort(L_all, kind="stable")
    pick, d_all, L_all = pick[order], d_all[order], L_all[order]
    nr = len(pick)
    if nr < 100:
        raise SurfaceError("Too few points are seen from a different place than where they are: check that the path file belongs to this scan.")
    mu = trunc * voxel
    step = STEP * voxel
    blocked = 0
    done = 0
    for a, b in _chunks(L_all, mu, step):
        o = O[pick[a:b]] - lo
        L = L_all[a:b]
        u = d_all[a:b] / L[:, None]
        K = int((L[-1] + mu) / step) + 2
        t = np.arange(K, dtype=np.float64) * step
        pos = (o[:, None, :] + u[:, None, :] * t[None, :, None]).astype(np.float32)
        ij = np.floor(pos / np.float32(voxel)).astype(np.int64)
        np.clip(ij[..., 0], 0, nx - 1, out=ij[..., 0])
        np.clip(ij[..., 1], 0, ny - 1, out=ij[..., 1])
        np.clip(ij[..., 2], 0, nz - 1, out=ij[..., 2])
        lin = (ij[..., 0] * ny + ij[..., 1]) * nz + ij[..., 2]
        del pos, ij
        sd = (L[:, None] - t[None, :])
        in_zone = sd > -mu
        front = sd > mu
        hit = occ[lin] & (sd > margin * voxel) & (t[None, :] >= 1.0 * voxel)
        any_b = hit.any(axis=1)
        first = hit.argmax(axis=1)
        kk = np.arange(K)[None, :]
        free_mask = front & (~any_b[:, None] | (kk < first[:, None]))
        free[lin[free_mask]] = True
        seen = ~any_b
        blocked += int(any_b.sum())
        near = in_zone & ~front & seen[:, None]
        if near.any():
            idx = lin[near]
            row = np.nonzero(near)[0]                                                # which ray each sample is of
            ci = np.stack([idx // (ny * nz), (idx // nz) % ny, idx % nz], axis=1)
            tc = np.einsum("ij,ij->i", (ci + 0.5) * voxel - o[row], u[row])        # how far along the ray the middle of the cube is (not where the sample happened to fall)
            val = np.clip((L[row] - tc) / mu, -1.0, 1.0)
            uq, inv = np.unique(idx, return_inverse=True)
            S[uq] += np.bincount(inv, weights=val, minlength=len(uq)).astype(np.float32)
            W[uq] += np.bincount(inv, minlength=len(uq)).astype(np.float32)
        done += b - a
        tick(progress, "Casting rays", 0.05 + 0.65 * done / nr)
    del occ
    tick(progress, "Joining the rays", 0.72)
    unknown = (W == 0) & ~free
    filled = _fill_pockets(free.reshape(nx, ny, nz), unknown.reshape(nx, ny, nz))
    del unknown
    F = free.astype(np.float32)
    del free
    with np.errstate(divide="ignore", invalid="ignore"):
        fw = F * (FREE_WEIGHT * np.clip(1.0 - W / FREE_UNTIL, 0.0, 1.0))
        D = np.where(W > 0, (S + fw) / np.maximum(W + fw, 1e-6), np.where(F > 0, 1.0, -1.0)).astype(np.float32)
        del fw
    del S, W, F
    D = D.reshape(nx, ny, nz)
    if _debug is not None:
        _debug.update(D=D, lo=lo, voxel=voxel)

    tick(progress, "Finding the surface", 0.78)
    grid = pv.ImageData(dimensions=(nx, ny, nz), spacing=(voxel, voxel, voxel), origin=tuple(lo + 0.5 * voxel))
    grid.point_data["d"] = D.ravel(order="F")
    raw = grid.contour([0.0], scalars="d", method="flying_edges")
    if raw.n_points == 0 or raw.n_cells == 0:
        raise SurfaceError("No surface was found: the rays did not leave any empty space in front of the points. Check that the path file belongs to this scan, and try a larger cube.")
    raw = raw.triangulate()
    Pm = np.asarray(raw.points, np.float64)
    T = raw.faces.reshape(-1, 4)[:, 1:].astype(np.int64)

    tick(progress, "Keeping what was measured", 0.88)
    if keep_near is not None:
        tree = cKDTree(P)
        c = Pm[T].mean(axis=1)
        dist = tree.query(c)[0]
        kept = dist <= keep_near * voxel
        if not kept.all():
            notes.append(f"{int((~kept).sum()):,} triangles at the edge of the empty space, where nothing was measured, were left out.")
        T = T[kept]
    if not len(T):
        raise SurfaceError("No surface was found near the measured points. Try a larger cube.")

    # loose pieces
    a_, b_ = T.reshape(-1), np.repeat(np.arange(len(T)), 3)
    _u, vi = np.unique(a_, return_inverse=True)
    vt = sp.coo_matrix((np.ones(len(a_)), (vi, b_)), shape=(len(_u), len(T))).tocsr()
    tt = (vt.T @ vt).tocoo()
    _k, lab = connected_components(sp.coo_matrix((np.ones(len(tt.data)), (tt.row, tt.col)), shape=(len(T), len(T))), directed=False)
    sizes = np.bincount(lab)
    small = sizes < MIN_PIECE
    if small.any() and not small.all():
        T = T[~small[lab]]
        notes.append(f"{int(small.sum())} tiny loose pieces were dropped.")

    # the triangles face the empty space
    h = 0.5 * voxel
    a, b, cc = Pm[T[:, 0]], Pm[T[:, 1]], Pm[T[:, 2]]
    nrm = np.cross(b - a, cc - a)
    ln = np.linalg.norm(nrm, axis=1)
    ok = ln > 1e-12
    nrm[ok] /= ln[ok][:, None]
    cen = (a + b + cc) / 3.0
    sample = np.where(ok)[0]
    if len(sample) > 20000:
        sample = np.random.default_rng(3).choice(sample, 20000, replace=False)
    Df = D.reshape(-1)
    ahead = Df[lin_of(cen[sample] + h * nrm[sample])]
    behind = Df[lin_of(cen[sample] - h * nrm[sample])]
    if float(np.mean(ahead - behind)) < 0:
        T = T[:, [0, 2, 1]]
    used, inv = np.unique(T.reshape(-1), return_inverse=True)
    mesh = pv.PolyData(Pm[used], np.hstack([np.full((len(T), 1), 3), inv.reshape(-1, 3)]).ravel())
    return SurfaceResult(mesh=mesh, voxel=voxel, dims=(nx, ny, nz), rays=nr, blocked=blocked, notes=notes, seconds=_time.perf_counter() - t0)
