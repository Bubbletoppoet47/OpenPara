"""lidar_distort: the changes the LiDAR network's training makes to a training picture as it is loaded.  The settings are made safe (clean), a vertical shift moves the picture and its
cells together and leaves the new rows empty, haze blends toward a light grey-blue, the annotator's photometric changes are the annotator's own, a share of the pictures is changed and the
rest left alone, the same seed gives the same changes, and the sample window's picture (preview) shows each end of the ranges.
What this cannot show: the network reading the changed pictures (test_lidar_net_distort.py) or the window (test_trainer_lidar_qt.py)."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "addons_src", "trainer"), os.path.join(HERE, "addons_src", "annotator", "app")]
import annotator_core as ac  # noqa: E402
import lidar_distort as lx  # noqa: E402


def ok(cond, msg):
    assert cond, msg
    print("ok:", msg, flush=True)


NEUTRAL = {"brightness": (1.0, 1.0), "contrast": (1.0, 1.0), "saturation": (1.0, 1.0), "blur_radius": (0.0, 0.0), "blur_chance": 0.0, "noise_sigma": (0.0, 0.0), "jpeg_quality": (100, 100)}


def cfg_of(share=1.0, haze=(0.0, 0.0), shift=(0.0, 0.0), **ranges):
    return lx.clean({"share": share, "ranges": dict(NEUTRAL, **ranges), "haze": haze, "shift": shift})


H, W = 24, 32
rows_img = np.repeat(np.linspace(0.0, 1.0, H, dtype=np.float32)[None, :, None], 3, 0).repeat(W, 2)        # every row has its own grey, rising downward
ok(rows_img.shape == (3, H, W), "the test picture is (3, h, w)")

# ---------------------------------------------------------------- the settings made safe
ok(lx.clean(None) is None and lx.clean({}) is None and lx.clean({"share": 0}) is None, "no settings, or a share of 0: nothing to do")
c = lx.clean({"share": 3, "ranges": {"brightness": [1.4, 0.6], "jpeg_quality": [95.0, 35.0], "blur_chance": 7}, "haze": [0.8, 0.1], "shift": [0.3, -0.3]})
ok(c["share"] == 1.0 and c["ranges"]["brightness"] == (0.6, 1.4) and c["ranges"]["jpeg_quality"] == (35, 95) and all(isinstance(v, int) for v in c["ranges"]["jpeg_quality"]),
   "a share above 1 is 1, a pair in the wrong order is put right, the JPEG quality is whole numbers")
ok(c["ranges"]["blur_chance"] == 1.0 and c["ranges"]["haze"] == (0.1, 0.8) and c["ranges"]["shift"] == (-0.3, 0.3), "the blur chance is held to 0..1; haze and shift are put in order")
c = lx.clean({"share": 0.5, "haze": [0.0, 5.0], "shift": [-2, 2]})
ok(c["ranges"]["haze"] == (0.0, 1.0) and c["ranges"]["shift"] == (-0.45, 0.45), "haze is held to 0..1 and a shift to under half the picture")
c = lx.clean({"share": 0.5})
ok(c["ranges"]["brightness"] == tuple(ac.DEFAULT_DISTORTION_RANGES["brightness"]) and c["ranges"]["haze"] == lx.DEFAULT_RANGES["haze"] and c["ranges"]["shift"] == lx.DEFAULT_RANGES["shift"],
   "what is missing takes the annotator's default, and the default haze and shift")
once = lx.clean({"share": 0.4, "ranges": {"brightness": [0.5, 1.5]}, "haze": [0.1, 0.3], "shift": [-0.02, 0.07]})
ok(lx.clean(once) == once and once["ranges"]["haze"] == (0.1, 0.3) and once["ranges"]["shift"] == (-0.02, 0.07), "clean of what clean gave is the same (the job and the data set both clean it)")
ok(lx.clean({"share": "x"})["share"] == lx.DEFAULT_SHARE, "a share that is not a number takes the default share")
ok(lx.photometric_is_neutral(cfg_of()["ranges"]) and not lx.photometric_is_neutral(cfg_of(brightness=(0.9, 1.1))["ranges"]) and not lx.photometric_is_neutral(cfg_of(jpeg_quality=(60, 90))["ranges"])
   and not lx.photometric_is_neutral(cfg_of(noise_sigma=(0, 5))["ranges"]) and not lx.photometric_is_neutral(cfg_of(blur_chance=1.0, blur_radius=(0, 2))["ranges"])
   and lx.photometric_is_neutral(cfg_of(blur_chance=0.0, blur_radius=(0, 2))["ranges"]), "every type at its no-change value is neutral; any one that is not makes it not neutral (a blur with a chance of 0 is neutral)")

# ---------------------------------------------------------------- the vertical shift: the picture and its cells move together
ln = np.zeros((H, W), np.float32)
mask = np.zeros((H, W), bool)
far = np.zeros((H, W), bool)
wt = np.zeros((H, W), np.float32)
mask[10, 5], far[10, 7], wt[10, 5] = True, True, 0.8
ln[10, 5] = 1.5
im2, (ln2, mask2, far2, wt2) = lx.shift_rows(4, rows_img, (ln, mask, far, wt))
ok(np.allclose(im2[:, 4:], rows_img[:, :H - 4]) and np.allclose(im2[:, :4], rows_img[:, :1]), "shifted down by 4: the picture moves down and the new top rows repeat its top row")
ok(mask2[14, 5] and not mask2[10, 5] and far2[14, 7] and ln2[14, 5] == 1.5 and wt2[14, 5] == np.float32(0.8), "the dot, its far flag, its target and its weight moved down with the picture")
ok(not mask2[:4].any() and not far2[:4].any() and not wt2[:4].any() and mask2.sum() == 1, "the new rows hold no dots and no weight, so they teach nothing")
im3, (ln3, mask3, far3, wt3) = lx.shift_rows(-4, rows_img, (ln, mask, far, wt))
ok(np.allclose(im3[:, :H - 4], rows_img[:, 4:]) and np.allclose(im3[:, H - 4:], rows_img[:, -1:]) and mask3[6, 5] and mask3.sum() == 1 and not mask3[H - 4:].any(), "shifted up by 4: the same, the other way")
m_edge = np.zeros((H, W), bool)
m_edge[H - 2, 3] = True
_i, (m4,) = lx.shift_rows(5, rows_img, (m_edge,), (False,))
ok(not m4.any(), "a dot pushed out of the picture is gone")
im0, g0 = lx.shift_rows(0, rows_img, (mask,))
ok(im0 is rows_img and g0[0] is mask, "a shift of 0 gives the same arrays back")
ok(lx.shift_rows(H, rows_img, (mask,))[0] is rows_img, "a shift of the whole height or more changes nothing")
ok(im2.dtype == np.float32 and mask2.dtype == bool and wt2.dtype == np.float32 and ln2.dtype == np.float32, "the types of the arrays stay as they were")
ok(np.array_equal(rows_img, np.repeat(np.linspace(0.0, 1.0, H, dtype=np.float32)[None, :, None], 3, 0).repeat(W, 2)) and mask[10, 5], "the arrays it was given are not changed")

# ---------------------------------------------------------------- haze
ok(lx.haze(rows_img, 0.0) is rows_img, "a haze of 0 gives the same picture back")
full = lx.haze(rows_img, 1.0)
ok(np.allclose(full[0], lx.HAZE_TONE[0]) and np.allclose(full[2], lx.HAZE_TONE[2]), "a haze of 1 is the haze colour everywhere")
half = lx.haze(rows_img, 0.5)
ok(np.allclose(half[1], rows_img[1] * 0.5 + lx.HAZE_TONE[1] * 0.5) and half.std() < rows_img.std() and 0.0 <= half.min() and half.max() <= 1.0 and half.dtype == np.float32,
   "a haze of half is the mix, the picture has less contrast, and it stays within 0 to 1")

# ---------------------------------------------------------------- the annotator's changes
rng = np.random.default_rng(3)
noisy = rng.random((3, 40, 40)).astype(np.float32)
dark = lx.photometric(noisy, np.random.default_rng(1), cfg_of(brightness=(0.5, 0.5))["ranges"])
ok(abs(float(dark.mean()) / float(noisy.mean()) - 0.5) < 0.05 and dark.shape == noisy.shape and dark.dtype == np.float32, "a brightness of 0.5 halves the light, by the annotator's own function")
ok(lx.photometric(noisy, np.random.default_rng(1), cfg_of()["ranges"]) is noisy, "no-change values leave the picture alone, not even recompressed")
a = lx.photometric(noisy, np.random.default_rng(5), cfg_of(noise_sigma=(10, 10))["ranges"])
b = lx.photometric(noisy, np.random.default_rng(5), cfg_of(noise_sigma=(10, 10))["ranges"])
c2 = lx.photometric(noisy, np.random.default_rng(6), cfg_of(noise_sigma=(10, 10))["ranges"])
ok(np.array_equal(a, b) and not np.array_equal(a, c2), "the same seed gives the same noise, another seed another noise")

# ---------------------------------------------------------------- apply: a share of the pictures, in the order shift, haze, annotator
ok(lx.apply(None, np.random.default_rng(0), rows_img)[0] is rows_img, "no settings: the picture is returned as it is")
ident = cfg_of(share=1.0)
o, g, k = lx.apply(ident, np.random.default_rng(0), rows_img, (mask,))
ok(np.array_equal(o, rows_img) and g[0] is mask and k == 0, "a share of 1 with every change at its no-change value changes nothing")
mid = cfg_of(share=0.5, haze=(0.3, 0.3))
changed = sum(0 if lx.apply(mid, np.random.default_rng(s), rows_img)[0] is rows_img else 1 for s in range(400))
ok(150 < changed < 250, f"a share of 0.5 changes about half of the pictures ({changed} of 400)")
every = cfg_of(share=0.01, haze=(0.3, 0.3))
ok(lx.apply(every, np.random.default_rng(0), rows_img, always=True)[0] is not rows_img, "always=True changes the picture whatever the share (the sample window)")
sh = cfg_of(share=1.0, shift=(-0.25, 0.25))
seen = set()
good = True
for s in range(60):
    o, (m_, w_), k = lx.apply(sh, np.random.default_rng(s), rows_img, (mask, wt))
    seen.add(k)
    good &= (abs(k) <= round(0.25 * H)) and (k == 0 or not m_[:max(k, 0)].any())
    if abs(k) < 10 and mask.any():
        r_new = 10 + k
        good &= bool(m_[r_new, 5]) and m_.sum() == 1 and bool(np.isclose(w_[r_new, 5], 0.8))
ok(good and len(seen) > 8, f"the shift is drawn from its range ({len(seen)} different shifts in 60 draws), never beyond it, and the dot always lands on the row its picture row went to")
o1 = lx.apply(cfg_of(haze=(0.0, 0.6), shift=(-0.1, 0.1), brightness=(0.7, 1.3)), np.random.default_rng(11), rows_img, (mask,))
o2 = lx.apply(cfg_of(haze=(0.0, 0.6), shift=(-0.1, 0.1), brightness=(0.7, 1.3)), np.random.default_rng(11), rows_img, (mask,))
ok(np.array_equal(o1[0], o2[0]) and o1[2] == o2[2] and np.array_equal(o1[1][0], o2[1][0]), "the same seed makes the same changes")

# ---------------------------------------------------------------- the sample window's picture
sc = lx.sample_scene()
ok(sc.shape == (240, 320, 3) and sc.dtype == np.uint8 and sc.std() > 20 and len(np.unique(sc.reshape(-1, 3), axis=0)) > 12, "the sample scene is a 320 x 240 picture (the network's size) with several different colours")
small = lx.sample_scene(160, 120)
ok(small.shape == (120, 160, 3) and len(np.unique(small.reshape(-1, 3), axis=0)) > 12, "and it can be made at another size")
ok(np.array_equal(lx.sample_scene(), sc), "the same scene every time")
full_cfg = cfg_of(brightness=(0.6, 1.4), noise_sigma=(0.0, 12.0), blur_chance=0.5, blur_radius=(0.0, 1.5), haze=(0.0, 0.4), shift=(-0.05, 0.05), jpeg_quality=(35, 95))
ok(np.array_equal(lx.preview(full_cfg, "original"), sc) and np.array_equal(lx.preview(None, "to"), sc), "the original is the scene; no settings leave it alone")
f_, t_ = lx.preview(full_cfg, "from"), lx.preview(full_cfg, "to")
ok(f_.shape == sc.shape and t_.shape == sc.shape and not np.array_equal(f_, t_) and not np.array_equal(f_, sc), "'from' and 'to' are different pictures, and differ from the original")
ok(np.array_equal(lx.preview(full_cfg, "from"), f_) and np.array_equal(lx.preview(full_cfg, "to"), t_), "the 'from' and 'to' pictures are the same every time")
r1, r2, r3 = lx.preview(full_cfg, "random", seed=1), lx.preview(full_cfg, "random", seed=1), lx.preview(full_cfg, "random", seed=2)
ok(np.array_equal(r1, r2) and not np.array_equal(r1, r3), "a random draw is the same for a seed and different for another seed")
bright_lo, bright_hi = lx.preview(cfg_of(brightness=(0.6, 1.4)), "from"), lx.preview(cfg_of(brightness=(0.6, 1.4)), "to")
ok(bright_lo.mean() < sc.mean() < bright_hi.mean(), "brightness: the 'from' end is darker than the scene and the 'to' end lighter")
haze_lo, haze_hi = lx.preview(cfg_of(haze=(0.0, 0.6)), "from"), lx.preview(cfg_of(haze=(0.0, 0.6)), "to")
ok(np.abs(haze_lo.astype(int) - sc.astype(int)).max() <= 1 and haze_hi.std() < sc.std() * 0.6, "haze: a haze of 0 at the 'from' end leaves the scene, 0.6 at the 'to' end washes it out")
blur_lo, blur_hi = lx.preview(cfg_of(blur_chance=0.5, blur_radius=(0.0, 3.0)), "from"), lx.preview(cfg_of(blur_chance=0.5, blur_radius=(0.0, 3.0)), "to")


def edges(a):
    return float(np.abs(np.diff(a.astype(np.float32), axis=1)).mean())


ok(np.array_equal(blur_lo, sc) and edges(blur_hi) < edges(sc) * 0.8, "blur: a radius of 0 at the 'from' end is sharp, 3 at the 'to' end has softer edges")
noise_hi = lx.preview(cfg_of(noise_sigma=(0.0, 20.0)), "to")
ok(edges(noise_hi) > edges(sc), "noise: the 'to' end is grainier")
shift_to, shift_from = lx.preview(cfg_of(shift=(-0.05, 0.05)), "to"), lx.preview(cfg_of(shift=(-0.05, 0.05)), "from")
ok(np.array_equal(shift_to[12:], sc[:-12]) and np.array_equal(shift_from[:-12], sc[12:]), "shift: +0.05 of 240 rows moves the scene 12 rows down, -0.05 moves it 12 rows up")
print("test_lidar_distort: all passed")
