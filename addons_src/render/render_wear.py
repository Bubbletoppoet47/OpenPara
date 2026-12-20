"""
render_wear.py - rust and worn paint for the Renderer (Visualize).  No Qt, no CAD: it takes the scene description that render_core.py reads and
gives each body that has a "wear" a material whose colour, roughness and metallic change over the surface.

How it works (the meshes have no texture coordinates, so the pattern lives in space, not on the surface):
  1. Points are spread over each body's surface.  For each point: how open it is to the sky (ambient occlusion by shooting rays at ALL the bodies, once
     with a short reach for tight crevices and once with a long reach for corners), how far the nearest sharp edge is, and which way it faces.
  2. Everything is put on a 3-D grid of small cubes (voxels) round the body: a voxel takes what the nearest surface point has.  Noise is evaluated at the
     voxel's world position, so a pattern runs on from one body into the next and there is no seam.
  3. Where the wear is worst is one number per voxel (noise + crevices + edges + up-facing + vertical streaks).  "Amount" is the share of the surface
     that is worn: the threshold is the matching quantile over ALL bodies of one look group, so the group wears as one.
  4. Colour, roughness and metallic grids are baked and given to Mitsuba as volume textures of a "principled" material.
Appearance only: nothing here touches the geometry, the mass or an analysis.

  wear_of(body)          the body's wear settings, cleaned up, or None when it has none (kind "none" or amount 0)
  prepare(sc, tmp, mi, say)   bakes every body that has a wear (cached for the life of the process, keyed by the scene object)
  bsdf(sc, i, T)         the material dict of body i (None when it has no wear)
Wear of a body: {"kind": "rust" | "paint", "amount": 0..1, "scale": 0.25..4, "seed": 1.., "edge": 0..3}
  rust   the body's own colour / roughness / metallic is bare metal that rusts
  paint  the body's colour is paint: it chips (edges first), the metal shows through and rusts
"""
import math
import os
import time

import numpy as np

KINDS = ("rust", "paint")
VOXEL_BUDGET = 6_000_000        # voxels over all bodies (about 20 bytes each, twice: here and in Mitsuba)
VOXEL_MIN = 0.5                 # mm: the smallest cube
SAMPLES_MAX = 400_000           # surface points per body
SAMPLES_ALL = 1_500_000         # and over all bodies
AO_RAYS = 12
REACH_TIGHT = 14.0              # mm: a crevice
REACH_WIDE = 70.0               # mm: a corner or a recess

_CACHE = {}                     # id(scene) -> {body index: baked grids}


# ---------------------------------------------------------------------------------------------- settings
def _num(v, lo, hi, default):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if x != x:
        return default
    return min(hi, max(lo, x))


def wear_of(b):
    """The body's wear cleaned up (kind, amount 0..1, scale 0.25..4, seed, edge 0..3), or None when it has none that shows."""
    w = b.get("wear") if isinstance(b, dict) else None
    if not isinstance(w, dict) or w.get("kind") not in KINDS:
        return None
    out = {"kind": w["kind"], "amount": _num(w.get("amount"), 0.0, 1.0, 0.0), "scale": _num(w.get("scale"), 0.25, 4.0, 1.0),
           "seed": int(_num(w.get("seed"), 1, 9999, 1)), "edge": _num(w.get("edge"), 0.0, 3.0, 1.0)}
    return out if out["amount"] > 0 else None


# ---------------------------------------------------------------------------------------------- noise (in space, so it needs no texture coordinates)
_TAB = np.random.default_rng(7).random((64, 64, 64), dtype=np.float32)


def vnoise(q, off=0):
    """Value noise 0..1 at lattice coordinates q (N, 3), repeating every 64 cells."""
    i0 = np.floor(q).astype(np.int32)
    f = (q - i0).astype(np.float32)
    u = f * f * f * (f * (f * 6 - 15) + 10)
    x0, y0, z0 = (i0[:, 0] + off) & 63, (i0[:, 1] + 3 * off) & 63, (i0[:, 2] + 5 * off) & 63
    x1, y1, z1 = (x0 + 1) & 63, (y0 + 1) & 63, (z0 + 1) & 63
    ux, uy, uz = u[:, 0], u[:, 1], u[:, 2]
    t = _TAB
    c00 = t[x0, y0, z0] * (1 - ux) + t[x1, y0, z0] * ux
    c10 = t[x0, y1, z0] * (1 - ux) + t[x1, y1, z0] * ux
    c01 = t[x0, y0, z1] * (1 - ux) + t[x1, y0, z1] * ux
    c11 = t[x0, y1, z1] * (1 - ux) + t[x1, y1, z1] * ux
    return (c00 * (1 - uy) + c10 * uy) * (1 - uz) + (c01 * (1 - uy) + c11 * uy) * uz


def _rots(seed, n):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        q, _r = np.linalg.qr(rng.normal(size=(3, 3)))
        out.append((q.astype(np.float32), rng.uniform(0, 64, 3).astype(np.float32)))
    return out


def fbm(p, scale, octaves=4, seed=1, stretch=(1.0, 1.0, 1.0), gain=0.5):
    """Fractal noise 0..1 at world positions p (N, 3) in mm.  `scale` = the size of the biggest features (mm); a `stretch` of (1, 1, 0.16) gives
    features that are long in Z (streaks)."""
    rots = _rots(seed, octaves)
    st = np.asarray(stretch, np.float32)
    out = np.zeros(len(p), np.float32)
    amp, tot = 1.0, 0.0
    for k in range(octaves):
        r, o = rots[k]
        q = (p * st) @ r.T / (scale / 2 ** k) + o
        out += amp * vnoise(q, off=seed * 7 + k)
        tot += amp
        amp *= gain
    out /= tot
    return np.clip((out - 0.5) * 2.2 + 0.5, 0, 1)          # value noise sits near 0.5: stretch it back to about 0..1


def smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------------------------------------- features of a surface
def sharp_edges(v, f, angle=36.0):
    """The sharp edges of a mesh as two point arrays (start, end): edges whose two faces meet at more than `angle` degrees, and open edges."""
    key = np.round(v / 1e-3).astype(np.int64)
    uq, inv = np.unique(key, axis=0, return_inverse=True)
    inv = np.asarray(inv).reshape(-1)
    pv = np.zeros((len(uq), 3))
    pv[inv] = v
    wf = inv[f]
    fn = np.cross(pv[wf[:, 1]] - pv[wf[:, 0]], pv[wf[:, 2]] - pv[wf[:, 0]])
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
    e = np.concatenate([wf[:, [0, 1]], wf[:, [1, 2]], wf[:, [2, 0]]])
    fi = np.tile(np.arange(len(f)), 3)
    e = np.sort(e, axis=1)
    k = e[:, 0].astype(np.int64) * (len(uq) + 1) + e[:, 1]
    order = np.argsort(k, kind="stable")
    k, e, fi = k[order], e[order], fi[order]
    start = np.flatnonzero(np.r_[True, k[1:] != k[:-1]])
    cnt = np.diff(np.r_[start, len(k)])
    two = cnt == 2
    s2 = start[two]
    cosd = np.einsum("ij,ij->i", fn[fi[s2]], fn[fi[s2 + 1]])
    keep = np.zeros(len(start), bool)
    keep[np.flatnonzero(two)[cosd < math.cos(math.radians(angle))]] = True
    keep[~two] = True
    seg = e[start[keep]]
    if not len(seg):
        return np.zeros((0, 3)), np.zeros((0, 3))
    return pv[seg[:, 0]], pv[seg[:, 1]]


def _occlusion(scene, mi, p, n, reach, rays, seed):
    """Share of the hemisphere above each point that is open to `reach` mm (1 = fully open, 0 = shut in)."""
    rng = np.random.default_rng(seed)
    s = len(p)
    a = np.where(np.abs(n[:, :1]) > 0.9, np.array([[0, 1.0, 0]]), np.array([[1.0, 0, 0]]))
    t = np.cross(n, a)
    t /= np.linalg.norm(t, axis=1, keepdims=True)
    b = np.cross(n, t)
    hit = np.zeros(s, np.float32)
    o = (p + n * 0.05).astype(np.float32)
    for _ in range(rays):
        r1, r2 = rng.random(s), rng.random(s)
        lx, ly, lz = np.sqrt(r2) * np.cos(2 * np.pi * r1), np.sqrt(r2) * np.sin(2 * np.pi * r1), np.sqrt(1 - r2)
        d = (lx[:, None] * t + ly[:, None] * b + lz[:, None] * n).astype(np.float32)
        ray = mi.Ray3f(mi.Point3f(mi.Float(o[:, 0]), mi.Float(o[:, 1]), mi.Float(o[:, 2])), mi.Vector3f(mi.Float(d[:, 0]), mi.Float(d[:, 1]), mi.Float(d[:, 2])))
        ray.maxt = mi.Float(float(reach))
        hit += np.array(scene.ray_test(ray), dtype=np.float32)
    return 1.0 - hit / rays


def _can_trace(mi):
    """Ray queries on arrays need a vectorised Mitsuba mode (LLVM or CUDA); the plain scalar mode has none."""
    try:
        return "scalar" not in str(mi.variant())
    except Exception:                                        # noqa: BLE001
        return False


def voxel_size(extents, budget=VOXEL_BUDGET, vmin=VOXEL_MIN):
    """The cube size (mm) at which the grids of all the bodies together stay within `budget` voxels (never smaller than vmin)."""
    ext = np.asarray(extents, float).reshape(-1, 3)

    def total(v):
        return float(np.sum(np.prod(np.ceil((ext + 8 * v) / v), axis=1)))

    if total(vmin) <= budget:
        return vmin
    lo, hi = vmin, max(vmin * 2, float(ext.max()) + 1)
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if total(mid) > budget else (lo, mid)
    return hi


def surface_features(b, scene, mi, vox, seed):
    """Samples on one body's surface and, on its grid, what the nearest sample has: dict with the grid (lo, dims, vox), `near` (flat indices of the
    voxels within 3 cubes of the surface), their world positions `pos`, and per voxel ao_s, ao_b, edge, nz, dist."""
    from scipy.spatial import cKDTree
    v, n, f = b["v"], b["n"], b["f"]
    lo, hi = v.min(0), v.max(0)
    pad = 4 * vox
    lo_g = lo - pad
    dims = np.ceil((hi - lo + 2 * pad) / vox).astype(int)
    tri = v[f]
    area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    tot = float(area.sum())
    if tot <= 0:
        return None
    s = int(min(b["samples_cap"], max(2000, tot / (0.8 * vox) ** 2)))
    rng = np.random.default_rng(seed)
    ti = rng.choice(len(f), size=s, p=area / tot)
    r1, r2 = rng.random(s), rng.random(s)
    sq = np.sqrt(r1)
    w0, w1, w2 = 1 - sq, sq * (1 - r2), sq * r2
    p = w0[:, None] * tri[ti, 0] + w1[:, None] * tri[ti, 1] + w2[:, None] * tri[ti, 2]
    nn = n[f][ti]
    nrm = w0[:, None] * nn[:, 0] + w1[:, None] * nn[:, 1] + w2[:, None] * nn[:, 2]
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
    if scene is not None:
        ao_s = _occlusion(scene, mi, p, nrm, REACH_TIGHT, AO_RAYS, seed + 1)
        ao_b = _occlusion(scene, mi, p, nrm, REACH_WIDE, AO_RAYS, seed + 2)
    else:                                                    # no vectorised ray queries: no crevice information
        ao_s = ao_b = np.ones(s, np.float32)
    a, c = sharp_edges(v, f)
    if len(a):
        ne = np.maximum(2, (np.linalg.norm(c - a, axis=1) / (0.5 * vox)).astype(int))
        ne = np.minimum(ne, 4000)
        t = np.concatenate([np.linspace(0, 1, k) for k in ne])
        owner = np.repeat(np.arange(len(a)), ne)
        pts = a[owner] + (c[owner] - a[owner]) * t[:, None]
        edist = cKDTree(pts).query(p)[0].astype(np.float32)
    else:
        edist = np.full(s, 1e4, np.float32)
    tree = cKDTree(p)
    gx = lo_g[0] + (np.arange(dims[0]) + 0.5) * vox
    gy = lo_g[1] + (np.arange(dims[1]) + 0.5) * vox
    gz = lo_g[2] + (np.arange(dims[2]) + 0.5) * vox
    g = np.stack(np.meshgrid(gx, gy, gz, indexing="ij"), -1).reshape(-1, 3).astype(np.float32)
    dist, idx = tree.query(g, distance_upper_bound=3.0 * vox, workers=2)
    near = np.flatnonzero(np.isfinite(dist))
    idx = idx[near]
    return {"lo": lo_g, "dims": dims, "vox": vox, "near": near, "pos": g[near], "dist": dist[near].astype(np.float32), "ao_s": ao_s[idx].astype(np.float32),
            "ao_b": ao_b[idx].astype(np.float32), "edge": edist[idx], "nz": nrm[idx, 2].astype(np.float32)}


def pattern_fields(ft, wear):
    """Per near voxel: where the wear starts first (rust, paint chips, rust inside bare patches) and the noise that colours it."""
    p, scale, seed, edge_w = ft["pos"], wear["scale"], wear["seed"], wear["edge"]
    nbig = fbm(p, 110 * scale, 4, seed)
    nfine = fbm(p, 7 * scale, 3, seed + 40)
    occ_s, occ_b = 1 - ft["ao_s"], 1 - ft["ao_b"]
    out = {"nbig": nbig, "nfine": nfine}
    if wear["kind"] == "rust":
        nstr = fbm(p, 38 * scale, 3, seed + 80, stretch=(1.0, 1.0, 0.16))
        susc = (0.55 * np.clip(occ_s * 1.6, 0, 1) ** 0.9 + 0.20 * occ_b + 0.42 * np.exp(-ft["edge"] / 5.0) * edge_w + 0.20 * np.clip(ft["nz"], 0, 1)
                + 0.30 * np.clip(nstr - 0.35, 0, 1) * (0.4 + 0.6 * (ft["nz"] > -0.3)))
        out["f"] = (0.52 * nbig + 0.10 * nfine + 0.50 * susc).astype(np.float32)
    else:
        nchip = fbm(p, 26 * scale, 3, seed + 120)
        nchip2 = fbm(p, 9 * scale, 3, seed + 160)
        chip = np.clip(0.62 * nchip + 0.38 * nchip2, 0, 1)
        out["f"] = (0.50 * chip + 0.30 * np.exp(-ft["edge"] / 4.5) * edge_w + 0.20 * np.clip(occ_s * 1.5, 0, 1) + 0.10 * nbig).astype(np.float32)
        out["f2"] = (0.60 * nfine + 0.40 * nbig).astype(np.float32)
    return out


# ---------------------------------------------------------------------------------------------- looks
STEEL = np.array([0.60, 0.62, 0.65], np.float32)
C_ORANGE = np.array([0.40, 0.125, 0.035], np.float32)
C_BROWN = np.array([0.20, 0.07, 0.025], np.float32)
C_DARK = np.array([0.065, 0.028, 0.02], np.float32)
C_OCHRE = np.array([0.36, 0.19, 0.06], np.float32)
C_STAIN = np.array([0.26, 0.15, 0.09], np.float32)


def _threshold(values, cov):
    if cov <= 0 or not len(values):
        return 9.0
    return float(np.quantile(values, 1 - min(cov, 0.999)))


def rust_colour(age, fine, big):
    t = np.clip(age, 0, 1)[:, None]
    c = C_ORANGE * (1 - t) + C_BROWN * t
    c = c * (1 - 0.55 * t ** 2) + C_DARK * 0.55 * t ** 2
    och = np.clip((fine - 0.55) * 2.2, 0, 1)[:, None] * (1 - t)
    c = c * (1 - 0.6 * och) + C_OCHRE * 0.6 * och
    return c * (0.72 + 0.56 * fine)[:, None] * (0.85 + 0.3 * big)[:, None]


def shade_rust(ft, fl, thr, amount, base, rough0, metal0):
    """colour (n,3), roughness (n), metallic (n) of the near voxels for bare metal (base, rough0, metal0) that rusts."""
    f = fl["f"]
    m = smooth(thr - 0.03, thr + 0.03, f)
    age = np.clip((f - thr) / 0.30, 0, 1) * m
    halo = smooth(thr - 0.20, thr, f) * (1 - m)
    occ = 1 - ft["ao_s"]
    c = base[None, :] * (1 - 0.30 * occ * amount)[:, None]
    c = c * (1 - 0.55 * halo)[:, None] + C_STAIN * 0.55 * halo[:, None] * (0.7 + 0.6 * fl["nfine"])[:, None]
    col = c * (1 - m)[:, None] + rust_colour(age, fl["nfine"], fl["nbig"]) * m[:, None]
    rough = (rough0 + 0.30 * halo + 0.25 * occ * amount) * (1 - m) + (0.74 + 0.22 * fl["nfine"]) * m
    metal = metal0 * (1 - 0.35 * halo) * (1 - 0.94 * m)
    return col, rough, metal


def shade_paint(ft, fl, e, thr2, amount, paint, rough0, metal0, dense_halo):
    """The same for painted metal: `e` is 1 where the paint has gone, `dense_halo` the blurred bare mask (rust stains the paint round a chip)."""
    rr = smooth(thr2 - 0.04, thr2 + 0.04, fl["f2"]) * e
    age = np.clip((fl["f2"] - thr2) / 0.25, 0, 1) * rr
    halo = np.clip(dense_halo * 2.2, 0, 1) * (0.5 + 0.5 * fl["nfine"]) * (1 - e)
    occ = 1 - ft["ao_s"]
    pc = paint[None, :] * (1 - 0.35 * occ * amount)[:, None]
    pc = pc * (1 - 0.55 * halo)[:, None] + C_STAIN * 0.45 * halo[:, None]
    bare = STEEL[None, :] * (0.75 + 0.5 * fl["nfine"])[:, None]
    under = bare * (1 - rr)[:, None] + rust_colour(age, fl["nfine"], fl["nbig"]) * rr[:, None]
    col = pc * (1 - e)[:, None] + under * e[:, None]
    rough = rough0 * (1 - e) + (0.40 * (1 - rr) + (0.74 + 0.22 * fl["nfine"]) * rr) * e
    metal = metal0 * (1 - e) + (1 - rr) * e
    return col, rough, metal


# ---------------------------------------------------------------------------------------------- the whole scene
def _scene_for_rays(sc, tmp, mi):
    import render_core as rc
    d = {"type": "scene"}
    for i, b in enumerate(sc["bodies"]):
        z = np.load(b["mesh"])
        p = os.path.join(tmp, f"wear_ray{i}.ply")
        rc.write_ply(p, z["v"], z["n"], z["f"])
        d[f"b{i}"] = {"type": "ply", "filename": p}
    return mi.load_dict(d)


def prepare(sc, tmp, mi, say=print):
    """Bakes the wear of every body that has one.  Returns the number of bodies baked."""
    todo = [(i, b, wear_of(b)) for i, b in enumerate(sc["bodies"])]
    todo = [(i, b, w) for i, b, w in todo if w is not None]
    key = id(sc)
    if not todo:
        _CACHE.pop(key, None)
        return 0
    t0 = time.time()
    trace = _can_trace(mi)
    scene = _scene_for_rays(sc, tmp, mi) if trace else None
    if not trace:
        say("Surface wear: this Mitsuba mode cannot trace rays in bulk, so crevices are not found (edges and noise still work).")
    meshes = {}
    for i, b, _w in todo:
        z = np.load(b["mesh"])
        meshes[i] = {"v": z["v"].astype(np.float64), "n": z["n"].astype(np.float64), "f": z["f"].astype(np.int64)}
    ext = [m["v"].max(0) - m["v"].min(0) for m in meshes.values()]
    vox = voxel_size(ext)
    cap = max(20000, min(SAMPLES_MAX, SAMPLES_ALL // len(todo)))
    say(f"Surface wear: {len(todo)} bod{'y' if len(todo) == 1 else 'ies'}, cubes of {vox:.2f} mm ...")
    feats, fields = {}, {}
    for i, b, w in todo:
        m = meshes[i]
        m["samples_cap"] = cap
        ft = surface_features(m, scene, mi, vox, seed=100 + i)
        if ft is None:
            continue
        feats[i] = ft
        fields[i] = pattern_fields(ft, w)
    groups = {}
    for i, b, w in todo:
        if i in feats:
            groups.setdefault(b.get("wear_group") or b.get("name") or str(i), []).append(i)
    out = {}
    for gid, members in groups.items():
        w = wear_of(sc["bodies"][members[0]])
        a = w["amount"]
        shell = {i: feats[i]["dist"] < 1.6 * vox for i in members}
        def pool(key):
            return np.concatenate([fields[i][key][shell[i]] for i in members])
        if w["kind"] == "rust":
            thr = _threshold(pool("f"), 0.97 * a ** 1.15)
        else:
            thr = _threshold(pool("f"), 0.80 * a ** 1.1)
        es = {}
        if w["kind"] == "paint":
            for i in members:
                es[i] = smooth(thr - 0.012, thr + 0.012, fields[i]["f"])
            exposed = np.concatenate([fields[i]["f2"][shell[i] & (es[i] > 0.5)] for i in members])
            thr2 = _threshold(exposed, 0.85 * a ** 0.8)
        for i in members:
            b, ft, fl = sc["bodies"][i], feats[i], fields[i]
            base = np.asarray(b.get("color", [0.6, 0.6, 0.6]), np.float32)
            rough0, metal0 = float(b.get("roughness", 0.4)), float(b.get("metallic", 0.0))
            if w["kind"] == "rust":
                col, rough, metal = shade_rust(ft, fl, thr, a, base, rough0, metal0)
            else:
                from scipy import ndimage as ndi
                d = tuple(int(x) for x in ft["dims"])
                dense = np.zeros(int(np.prod(d)), np.float32)
                dense[ft["near"]] = es[i]
                halo = ndi.gaussian_filter(dense.reshape(d), sigma=max(0.6, 3.5 / ft["vox"])).reshape(-1)[ft["near"]]
                col, rough, metal = shade_paint(ft, fl, es[i], thr2, a, base, rough0, metal0, halo)
            n_all = int(np.prod(ft["dims"]))
            # dense grids: far from the surface the body's own look (never read, except by the edge of the interpolation)
            dc = np.tile(base, (n_all, 1)).astype(np.float32)
            dr = np.full(n_all, max(0.03, rough0), np.float32)
            dm = np.full(n_all, metal0, np.float32)
            dc[ft["near"]] = col
            dr[ft["near"]] = np.maximum(0.03, rough)
            dm[ft["near"]] = np.clip(metal, 0, 1)
            out[i] = {"lo": ft["lo"], "dims": ft["dims"], "vox": ft["vox"], "col": dc, "rough": dr, "metal": dm}
    _CACHE[key] = out
    say(f"Surface wear: done in {time.time() - t0:.1f} s ({sum(int(np.prod(o['dims'])) for o in out.values()) / 1e6:.1f} million voxels).")
    return len(out)


def _vol(arr, o, T):
    """A Mitsuba volume texture from a flat (x, y, z)-ordered array.  Mitsuba's grid is stored (z, y, x, channels)."""
    import mitsuba as mi
    d = tuple(int(x) for x in o["dims"])
    a = np.ascontiguousarray(np.transpose(arr.reshape(*d, -1), (2, 1, 0, 3)).astype(np.float32))
    to_w = T().translate([float(x) for x in o["lo"]]).scale([float(x) * o["vox"] for x in d])
    return {"type": "volume", "volume": {"type": "gridvolume", "grid": mi.VolumeGrid(a), "to_world": to_w, "filter_type": "trilinear", "wrap_mode": "clamp"}}


def bsdf(sc, i, T):
    """The material of body i with its wear baked in, or None (no wear, or it could not be baked)."""
    o = _CACHE.get(id(sc), {}).get(i)
    if o is None:
        return None
    return {"type": "principled", "base_color": _vol(o["col"], o, T), "roughness": _vol(o["rough"][:, None], o, T), "metallic": _vol(o["metal"][:, None], o, T)}
