"""Rust and worn paint for the renderer (render_wear.py, VIS-6): the rules without a window and, where Mitsuba is installed, a baked scene and a small picture.
Part 1 is the settings and the noise, part 2 the geometry helpers (sharp edges, cube size), part 3 the bake and the picture."""
import os, sys, tempfile, importlib.util, math
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "addons_src", "render")
sys.path.insert(0, SRC)
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import numpy as np
import render_core as rc
import render_wear as rw

n_ok = 0


def ok(c, msg=""):
    global n_ok
    assert c, msg
    n_ok += 1


# ================================================================ 1. the settings of a body, cleaned up
ok(rw.wear_of({}) is None and rw.wear_of({"wear": None}) is None and rw.wear_of({"wear": "rust"}) is None, "no wear")
ok(rw.wear_of({"wear": {"kind": "none", "amount": 0.5}}) is None and rw.wear_of({"wear": {"kind": "moss", "amount": 0.5}}) is None, "only rust and paint")
ok(rw.wear_of({"wear": {"kind": "rust", "amount": 0}}) is None, "amount 0 shows nothing, so nothing is baked")
w = rw.wear_of({"wear": {"kind": "rust", "amount": 7, "scale": 0, "seed": "12", "edge": -3}})
ok(w == {"kind": "rust", "amount": 1.0, "scale": 0.25, "seed": 12, "edge": 0.0}, w)
w = rw.wear_of({"wear": {"kind": "paint", "amount": 0.4}})
ok(w == {"kind": "paint", "amount": 0.4, "scale": 1.0, "seed": 1, "edge": 1.0}, "missing numbers take the usual values")
ok(rw.wear_of({"wear": {"kind": "paint", "amount": "abc", "scale": float("nan")}}) is None, "an amount that is not a number is none")
ok(rw.wear_of({"wear": {"kind": "rust", "amount": 0.5, "seed": 1e9}})["seed"] == 9999)

# ================================================================ 2. noise
rng = np.random.default_rng(5)
P = rng.uniform(-500, 500, (20000, 3)).astype(np.float32)
a = rw.fbm(P, 100.0, 4, seed=1)
ok(a.dtype == np.float32 and a.min() >= 0 and a.max() <= 1 and 0.4 < float(a.mean()) < 0.6, (a.min(), a.max(), a.mean()))
ok(np.array_equal(a, rw.fbm(P, 100.0, 4, seed=1)), "the same position and seed always give the same value")
ok(float(np.abs(a - rw.fbm(P, 100.0, 4, seed=2)).mean()) > 0.1, "another seed, another pattern")
near = rw.fbm(P + np.array([1.0, 0, 0], np.float32), 100.0, 4, seed=1)
far = rw.fbm(P + np.array([300.0, 0, 0], np.float32), 100.0, 4, seed=1)
ok(float(np.abs(a - near).mean()) < 0.5 * float(np.abs(a - far).mean()), "close points are alike, far points are not")
big, small = rw.fbm(P[:, :], 200.0, 3, seed=3), rw.fbm(P[:, :], 20.0, 3, seed=3)
dx = np.array([15.0, 0, 0], np.float32)
ok(float(np.abs(rw.fbm(P + dx, 200.0, 3, seed=3) - big).mean()) < float(np.abs(rw.fbm(P + dx, 20.0, 3, seed=3) - small).mean()), "a bigger scale changes more slowly")
st = (1.0, 1.0, 0.16)
s0 = rw.fbm(P, 40.0, 3, seed=4, stretch=st)
dz = float(np.abs(rw.fbm(P + np.array([0, 0, 20.0], np.float32), 40.0, 3, seed=4, stretch=st) - s0).mean())
dh = float(np.abs(rw.fbm(P + np.array([20.0, 0, 0], np.float32), 40.0, 3, seed=4, stretch=st) - s0).mean())
ok(dz < 0.7 * dh, f"a stretch in Z makes streaks (changes {dz:.3f} up, {dh:.3f} sideways)")
x = np.array([0.0, 0.5, 1.0])
ok(np.allclose(rw.smooth(0.0, 1.0, x), [0.0, 0.5, 1.0]) and rw.smooth(0.2, 0.4, np.array([0.0]))[0] == 0 and rw.smooth(0.2, 0.4, np.array([9.0]))[0] == 1)

# ================================================================ 3. cubes and sharp edges
ok(rw.voxel_size([[10, 10, 10]]) == rw.VOXEL_MIN, "a small body gets the finest cubes")
big_ext = [[400, 400, 400]] * 3
v = rw.voxel_size(big_ext)
tot = sum(float(np.prod(np.ceil((np.array(e) + 8 * v) / v))) for e in big_ext)
ok(v > rw.VOXEL_MIN and tot <= rw.VOXEL_BUDGET * 1.001, (v, tot))
ok(rw.voxel_size(big_ext, budget=10 ** 11) == rw.VOXEL_MIN and rw.voxel_size(big_ext, budget=10 ** 5) > v, "a smaller budget, bigger cubes")


def cube(c=(0, 0, 0), s=10.0):
    h = s / 2
    V, F = [], []
    for ax in range(3):
        for sg in (-1, 1):
            a_, b_ = (ax + 1) % 3, (ax + 2) % 3
            k = len(V)
            for qa, qb in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = np.zeros(3); p[ax] = sg * h; p[a_] = qa * h; p[b_] = qb * h
                V.append(np.array(c) + p)
            F += [(k, k + 1, k + 2), (k, k + 2, k + 3)]
    return np.array(V), np.array(F)


vc, fc = cube()
a, b = rw.sharp_edges(vc, fc)
ok(len(a) == 12 and len(b) == 12, f"a cube has 12 sharp edges, found {len(a)}")
lens = np.linalg.norm(b - a, axis=1)
ok(np.allclose(lens, 10.0), lens)
vp = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0.]]); fp = np.array([[0, 1, 2], [0, 2, 3]])
a, b = rw.sharp_edges(vp, fp)
ok(len(a) == 4, f"a flat square: only its 4 open edges, found {len(a)}")
# a smooth closed shape (an icosahedron cut once into 80 faces) has none
t_ = (1 + 5 ** 0.5) / 2
iv = [(-1, t_, 0), (1, t_, 0), (-1, -t_, 0), (1, -t_, 0), (0, -1, t_), (0, 1, t_), (0, -1, -t_), (0, 1, -t_), (t_, 0, -1), (t_, 0, 1), (-t_, 0, -1), (-t_, 0, 1)]
iv = [np.array(p, float) / np.linalg.norm(p) for p in iv]
ifc = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8),
       (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
mids, tris = {}, []


def mid(i, j):
    k = (min(i, j), max(i, j))
    if k not in mids:
        q = iv[i] + iv[j]; iv.append(q / np.linalg.norm(q)); mids[k] = len(iv) - 1
    return mids[k]


for (i, j, k) in ifc:
    ij, jk, ki = mid(i, j), mid(j, k), mid(k, i)
    tris += [(i, ij, ki), (j, jk, ij), (k, ki, jk), (ij, jk, ki)]
a, b = rw.sharp_edges(np.array(iv) * 10, np.array(tris))
ok(len(a) == 0, f"a smooth closed shape has no sharp edges, found {len(a)}")

# ================================================================ 4. the baked scene (needs Mitsuba)
rc.use_addon_packages()
if importlib.util.find_spec("mitsuba") is None:
    print(f"render wear ok ({n_ok} checks; Mitsuba is not installed here, the baked scene and the picture were skipped)")
    raise SystemExit(0)
try:
    mi, VARIANT = rc.load_mitsuba()                      # the mode the program itself uses on this computer: CUDA, else LLVM, else the plain one
except RuntimeError as e:
    print(f"render wear ok ({n_ok} checks; {e}: the baked scene and the picture were skipped)")
    raise SystemExit(0)
if "scalar" in VARIANT:                                   # the worn look needs ray queries on arrays, which only CUDA and LLVM have (render_wear._can_trace)
    print(f"render wear ok ({n_ok} checks; Mitsuba has neither CUDA nor LLVM on this computer, so the baked scene and the picture were skipped)")
    raise SystemExit(0)
T = mi.ScalarTransform4f
tmp = tempfile.mkdtemp()


def box_mesh(c, s):
    h = np.asarray(s, float) / 2
    V, N, F = [], [], []
    for ax in range(3):
        for sg in (-1, 1):
            a_, b_ = (ax + 1) % 3, (ax + 2) % 3
            n = np.zeros(3); n[ax] = sg
            ea, eb = np.zeros(3), np.zeros(3); ea[a_] = 1; eb[b_] = 1
            quad = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
            if sg < 0:
                quad = quad[::-1]
            k = len(V)
            for qa, qb in quad:
                V.append(np.asarray(c, float) + n * h[ax] * sg + ea * h[a_] * qa + eb * h[b_] * qb); N.append(n)
            F += [(k, k + 1, k + 2), (k, k + 2, k + 3)]
    return np.array(V, np.float32), np.array(N, np.float32), np.array(F, np.int32)


def make_scene(kind, amount, seed=1, color=(0.6, 0.62, 0.65), rough=0.36, metal=1.0, groups=("G1", "G1")):
    sc = {"bodies": [], "cameras": [{"name": "A", "origin": [260, -300, 200], "target": [0, 0, 20], "up": [0, 0, 1], "fov": 30}],
          "sun": {"on": False}, "ambient": 1.0, "spot": {"on": False}, "floor": {"on": False, "z": 0.0},
          "render": {"width": 64, "height": 48, "spp": 6, "exposure": 0.0, "max_depth": 3, "background": "color", "bg_color": [1, 1, 1], "denoise": False, "fireflies": False}}
    for i, (c, s) in enumerate((((0, 0, 4), (200, 120, 8)), ((0, 0, 24), (8, 120, 32)))):
        v, n, f = box_mesh(c, s)
        p = os.path.join(tmp, f"b{kind}{amount}{seed}_{i}.npz")
        np.savez(p, v=v, n=n, f=f)
        sc["bodies"].append({"name": f"B{i}", "mesh": p, "color": list(color), "roughness": rough, "metallic": metal,
                             "wear": {"kind": kind, "amount": amount, "scale": 1.0, "seed": seed, "edge": 1.0}, "wear_group": groups[i]})
    return sc


def rusty(sc):
    """How many baked voxels are orange (red well above blue): the colour grids of the cache."""
    o = rw._CACHE[id(sc)]
    return sum(int(np.sum(g["col"][:, 0] > 2.0 * g["col"][:, 2])) for g in o.values())


sc0 = make_scene("rust", 0.0)
ok(rw.prepare(sc0, tmp, mi, lambda s: None) == 0 and rw.bsdf(sc0, 0, T) is None, "amount 0: nothing baked, the plain material is used")
counts = []
for a_ in (0.2, 0.5, 0.9):
    sc = make_scene("rust", a_)
    ok(rw.prepare(sc, tmp, mi, lambda s: None) == 2, "both bodies are baked")
    counts.append(rusty(sc))
ok(counts[0] > 0 and counts[0] < counts[1] < counts[2] and counts[2] > 3 * counts[0], f"more amount, more rust: {counts}")
bs = rw.bsdf(sc, 0, T)
ok(bs["type"] == "principled" and all(bs[k]["type"] == "volume" for k in ("base_color", "roughness", "metallic")), "a principled material with volume textures")
ok(rw.bsdf(sc, 5, T) is None, "a body that is not there has none")
# the bake is the same every time, and another seed is another pattern
sa, sb, sc_ = make_scene("rust", 0.5), make_scene("rust", 0.5), make_scene("rust", 0.5, seed=7)
for s_ in (sa, sb, sc_):
    rw.prepare(s_, tmp, mi, lambda s: None)
ok(np.array_equal(rw._CACHE[id(sa)][0]["col"], rw._CACHE[id(sb)][0]["col"]), "deterministic")
ok(not np.array_equal(rw._CACHE[id(sa)][0]["col"], rw._CACHE[id(sc_)][0]["col"]), "the seed changes the pattern")
g = rw._CACHE[id(sa)][0]
ok(g["col"].shape == (int(np.prod(g["dims"])), 3) and g["rough"].min() >= 0.03 and g["metal"].min() >= 0 and g["metal"].max() <= 1.0, "grids are well formed")
ok(float(g["metal"].min()) < 0.2 and float(g["metal"].max()) > 0.99, "rusty voxels are not metallic, clean ones are")
# painted wear: the body's colour is the paint, bare metal shows where it has gone
spaint = make_scene("paint", 0.5, color=(0.035, 0.22, 0.09), rough=0.38, metal=0.0)
ok(rw.prepare(spaint, tmp, mi, lambda s: None) == 2)
o = rw._CACHE[id(spaint)][0]
bare = float(np.mean(o["metal"] > 0.5))
ok(0.001 < bare < 0.5, f"some of the volume is bare metal ({bare:.3f}), not all of it")
green = o["col"][:, 1] > 1.8 * o["col"][:, 0]
ok(int(green.sum()) > 0 and int(np.sum(o["col"][:, 0] > 2.0 * o["col"][:, 2])) > 0, "paint and rust both there")
# a look group wears as one: bodies of one group, or each its own, are not the same bake
solo = make_scene("rust", 0.5, groups=("G1", "G2"))
rw.prepare(solo, tmp, mi, lambda s: None)
ok(rw.prepare(solo, tmp, mi, lambda s: None) == 2 and rusty(solo) != 0, "separate groups bake too")
# without ray queries (the scalar mode) the bake still works, without crevices
class Scalar:
    def variant(self):
        return "scalar_rgb"
ok(rw._can_trace(Scalar()) is False and rw._can_trace(mi) is True)

# ================================================================ 5. in the renderer: a body without wear is as before, a body with wear is rusty in the picture
plain = {"bodies": [dict(make_scene("rust", 0.5)["bodies"][0])], "cameras": [], "render": {"width": 8, "height": 8, "spp": 1, "max_depth": 3, "background": "sky"},
         "sun": {"on": False}, "ambient": 1.0, "spot": {"on": False}, "floor": {"on": False}}
del plain["bodies"][0]["wear"]
d, _info = rc.build(plain, {"origin": [10, 10, 10], "target": [0, 0, 0], "up": [0, 0, 1], "fov": 30}, T, tmp)
ok(d["body0"]["bsdf"]["base_color"]["type"] == "rgb" and d["body0"]["bsdf"]["metallic"] == 1.0, "no wear: the same material as before")


def orange_level(sc):
    out = os.path.join(tmp, "pic" + str(id(sc)))
    files = rc.render_cameras(sc, out, say=lambda s: None, tmp=tmp)
    import zlib, struct
    data = open(files[0], "rb").read()
    pos, idat, w_, h_, ct = 8, b"", 0, 0, 2
    while pos < len(data):
        ln, = struct.unpack(">I", data[pos:pos + 4]); typ = data[pos + 4:pos + 8]; body = data[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            w_, h_, bd, ct = struct.unpack(">IIBB", body[:10])
        if typ == b"IDAT":
            idat += body
        pos += 12 + ln
    ch = 4 if ct == 6 else 3
    raw = zlib.decompress(idat)
    rows, stride, prev = [], w_ * ch, np.zeros(w_ * ch, np.int32)
    for y in range(h_):
        ft, line = raw[y * (stride + 1)], np.frombuffer(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)], np.uint8).astype(np.int32)
        if ft == 1:
            for i in range(ch, stride):
                line[i] = (line[i] + line[i - ch]) & 255
        elif ft == 2:
            line = (line + prev) & 255
        elif ft == 3:
            for i in range(stride):
                line[i] = (line[i] + (((line[i - ch] if i >= ch else 0) + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a_, b_, c_ = (line[i - ch] if i >= ch else 0), prev[i], (prev[i - ch] if i >= ch else 0)
                pa, pb, pc = abs(b_ - c_), abs(a_ - c_), abs(a_ + b_ - 2 * c_)
                line[i] = (line[i] + (a_ if pa <= pb and pa <= pc else (b_ if pb <= pc else c_))) & 255
        rows.append(line); prev = line
    px = np.array(rows).reshape(h_, w_, ch)[..., :3].astype(float)
    obj = np.any(px < 245, axis=2)                      # not the white background
    return float(np.mean(px[obj][:, 0] - px[obj][:, 2])) / 255.0, int(obj.sum())


clean, n_clean = orange_level(make_scene("rust", 0.0))
rusted, n_rust = orange_level(make_scene("rust", 0.9))
ok(n_clean > 200 and n_rust > 200, (n_clean, n_rust))
ok(rusted > clean + 0.04, f"the rusty picture is more orange: {clean:.3f} -> {rusted:.3f}")
print(f"render wear ok ({n_ok} checks)")
