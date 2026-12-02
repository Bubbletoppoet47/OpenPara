import faulthandler; faulthandler.dump_traceback_later(300, exit=True)
"""lidar_data.py: the LiDAR frames of a project as numbers for the LiDAR network (numpy and Pillow; no PyTorch).

What it checks, with data made up so the answers can be worked out by hand: the frames of a real project (made by importing three made-up Gimble recordings) are every picture
that has a depth image, annotated or not, in the order of recording and sample, and a picture whose depth file is gone is not listed; the split holds out whole recordings (those asked
for, or chosen by the seed; a single recording falls back to blocks and says so) or blocks of consecutive pictures with the gap taken out of the training side beside each held-out block, the
same for the same seed, never leaving nothing to train on; the histogram of dot distances adds up, the suggested range is the 99th percentile rounded up to 5 m and kept between 5 and 200 m;
the network's size keeps the picture's shape in multiples of 16; the target at the network's size holds the lower median of the dots in a cell, held between 0.3 m and the range, and marks the
far ones; the error by range is worked out by hand (both numbers held to the range first, the range-or-more bin, within 10 % and 20 % with the rounding of the arithmetic allowed for);
interpolation gives the nearest dot, an inverse-distance mean of the four nearest, the same with and without scipy, and nothing when it has no dots; the hidden dots are the same for the same
picture and seed; the baseline on a smooth made-up scene gets worse as it is given fewer dots; the camera of the recordings is read from meta.json and differences are warned about;
the weights of the cells of a made-up picture worked out by hand (dots per cell, spread of their distances, the count gate times the spread modulator, the floor, the scale that makes the
average 1, the trust level of each dot, the error split by trust, the lines for the log).
python test_lidar_data.py"""
import json
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ADD = os.path.join(HERE, "addons_src")
sys.path.insert(0, os.path.join(ADD, "trainer"))
sys.path.insert(0, os.path.join(ADD, "annotator", "app"))
import numpy as np
from PIL import Image

import annotator_core as ac
import lidar_data as ld

FAILS = []
TMP = tempfile.mkdtemp()


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


# ---------------------------------------------------------------- three made-up recordings, imported into a real project
W, H, HORIZON, KDEPTH = 64, 48, 20, 40.0          # the ground is at z = KDEPTH / (row - HORIZON): 1.4 m at the bottom row, 40 m just under the horizon


def make_session(name, n, seed, focal=60.0, size=(W, H)):
    folder = os.path.join(TMP, "raw", f"{len(os.listdir(os.path.join(TMP, 'raw'))) if os.path.isdir(os.path.join(TMP, 'raw')) else 0}", name)
    os.makedirs(os.path.join(folder, "images"))
    os.makedirs(os.path.join(folder, "depth"))
    g = np.random.default_rng(seed)
    w, h = size
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(n):
        rows = np.arange(h)[:, None] * np.ones((1, w))
        img = np.stack([np.clip(rows * 255.0 / h + g.normal(0, 6, (h, w)), 0, 255)] * 3, 2).astype(np.uint8)
        depth = np.zeros((h, w), np.uint16)
        v, u = np.nonzero(g.random((h, w)) < 0.12)
        keep = v > HORIZON
        v, u = v[keep], u[keep]
        z = KDEPTH / (v - HORIZON) * np.exp(g.normal(0, 0.02, len(v)))
        depth[v, u] = np.round(z * 1000).astype(np.uint16)
        Image.fromarray(img).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=92)
        Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,{len(z)},{len(z)},1.0")
    with open(os.path.join(folder, "index.csv"), "w") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(folder, "meta.json"), "w") as f:
        json.dump({"image_size": [w, h], "camera_matrix": [[focal, 0, w / 2], [0, focal, h / 2], [0, 0, 1]], "distortion": [0, 0, 0, 0, 0]}, f)
    return folder


def make_project(specs):
    root = os.path.join(TMP, f"p{len(os.listdir(TMP))}.annotator")
    os.makedirs(root)
    P = ac.Project(root)
    P.add_class("person")
    for name, n, seed, focal in specs:
        P.import_gimble_session(make_session(name, n, seed, focal))
    return P


P = make_project([("20261128_100000", 30, 1, 60.0), ("20261128_110000", 24, 2, 60.0), ("20261128_120000", 18, 3, 61.0)])
ids = sorted(P.manifest["images"])
for i in ids[:5] + ids[40:43]:
    P.set_boxes(i, [(0, 0.5, 0.7, 0.2, 0.3)])                          # a few pictures with a box: annotated ones
fr = ld.frames_of(P)
ok(len(fr) == 72 and all(os.path.exists(f.depth) and os.path.exists(f.image) for f in fr), f"every picture with a depth image is a frame ({len(fr)} of 72)")
ok(sum(1 for f in fr if f.annotated) == 8 and sum(1 for f in fr if not f.annotated) == 64, "annotated or not: both are frames")
ok([(f.session, f.index) for f in fr] == sorted((f.session, f.index) for f in fr) and fr[0].session == "20261128_100000" and fr[0].index == 0 and fr[-1].index == 17, "in the order of recording and sample")
ok(all((f.width, f.height) == (W, H) and f.turns == 0 for f in fr), "with the picture's size")
os.remove(fr[3].depth)
m = P.manifest["images"][fr[5].id]
m["has_depth"] = False
fr2 = ld.frames_of(P)
ok(len(fr2) == 70 and fr[3].id not in {f.id for f in fr2} and fr[5].id not in {f.id for f in fr2}, "a picture whose depth file is gone, or that has none, is not a frame")
m["has_depth"] = True
Image.fromarray(np.zeros((H, W), np.uint16)).save(fr[3].depth)             # put a (empty) depth back for the rest
fr = ld.frames_of(P)

# ---------------------------------------------------------------- the split
ids = {f.id: f for f in fr}
asg, info = ld.split_frames(fr, "recordings", 0.2, seed=1, val_sessions=["20261128_110000"])
ok({ids[i].session for i, v in asg.items() if v == "val"} == {"20261128_110000"} and sum(v == "val" for v in asg.values()) == 24 and info["val_sessions"] == ["20261128_110000"] and "gap" not in asg.values(),
   "recordings: the one asked for is held out whole, nothing else, no gap")
asg1, info1 = ld.split_frames(fr, "recordings", 0.3, seed=5)
asg2, _ = ld.split_frames(fr, "recordings", 0.3, seed=5)
vs = {ids[i].session for i, v in asg1.items() if v == "val"}
ok(asg1 == asg2 and 1 <= len(vs) < 3 and info1["val"] == sum(len(x) for x in [[f for f in fr if f.session == s] for s in vs]), f"recordings by seed: the same twice, whole recordings only ({sorted(vs)})")
ok(any(ld.split_frames(fr, "recordings", 0.3, seed=s)[1]["val_sessions"] != info1["val_sessions"] for s in range(6, 16)), "another seed can choose other recordings")
all_val, ia = ld.split_frames(fr, "recordings", 0.2, seed=0, val_sessions=["20261128_100000", "20261128_110000", "20261128_120000"])
ok(sum(v == "train" for v in all_val.values()) > 0 and "one trains anyway" in ia["note"], "every recording asked for validation: one still trains, and it says so")
one = [f for f in fr if f.session == "20261128_100000"]
a1, i1 = ld.split_frames(one, "recordings", 0.2, seed=0)
ok(i1["mode_used"] == "blocks" and "only one recording" in i1["note"] and 0 < sum(v == "val" for v in a1.values()) < 30, "a single recording cannot be held out whole: blocks of it are, and the note says so")

sess = ld.sessions_of(fr)
had_gap = False
for seed in range(8):
    ab, ib = ld.split_frames(fr, "blocks", 0.25, block=10, gap=2, seed=seed)
    cnt = {k: sum(v == k for v in ab.values()) for k in ("train", "val", "gap")}
    had_gap = had_gap or cnt["gap"] > 0
    bad_gap, bad_edge, split_block = 0, 0, 0
    for s_, lst in sess.items():
        marks = [ab[f.id] for f in lst]
        for k, mk in enumerate(marks):
            near_val = any(marks[j] == "val" for j in range(max(0, k - 2), min(len(marks), k + 3)))
            if mk == "gap" and not near_val:
                bad_gap += 1
            if mk == "train" and any(marks[j] == "val" for j in (k - 1, k + 1) if 0 <= j < len(marks)):
                bad_edge += 1
        for a in range(0, len(lst), 10):
            if len({m_ for m_ in marks[a:a + 10] if m_ == "val"}) and any(m_ == "val" for m_ in marks[a:a + 10]) and not all(m_ == "val" for m_ in marks[a:a + 10]):
                split_block += 1
    ok(sum(cnt.values()) == 72 and cnt["val"] >= 18 and bad_gap == 0 and bad_edge == 0 and split_block == 0,
       f"blocks, seed {seed}: {cnt['train']} train, {cnt['val']} held out, {cnt['gap']} gap; a block is held out whole, a gap picture is within 2 pictures of a held-out one, and no training picture touches one")
ok(had_gap, "a held-out block with a training block beside it has a gap of 2 pictures beside it (some seed shows it)")
ab, ib = ld.split_frames(fr, "blocks", 0.25, block=10, gap=2, seed=3)
cnt = {k: sum(v == k for v in ab.values()) for k in ("train", "val", "gap")}
ok(ld.split_frames(fr, "blocks", 0.25, block=10, gap=2, seed=3)[0] == ab and ld.split_frames(fr, "blocks", 0.25, block=10, gap=2, seed=4)[0] != ab, "the same seed gives the same split, another seed another")
a0, i0 = ld.split_frames(fr, "blocks", 0.25, block=10, gap=0, seed=3)
ok(i0["gap"] == 0 and i0["val"] == cnt["val"] and i0["train"] == 72 - cnt["val"], "a gap of 0 leaves nothing out")
big, ibig = ld.split_frames(fr, "blocks", 0.5, block=1000, gap=50, seed=0)
ok(sum(v == "train" for v in big.values()) > 0 and sum(v == "val" for v in big.values()) > 0 and ibig["block_used"] == 14 and "short" in ibig["note"],
   "blocks of 1000 pictures in 72 pictures: smaller blocks are used (a fifth of the pictures, 14) so that both sides exist, and the note says so")
two, _ = ld.split_frames(fr[:2], "blocks", 0.5, block=1, gap=5, seed=0)
ok(sorted(two.values()) == ["train", "val"], "two frames: one trains, one is held out (the gap does not take the last training picture)")
ok(ld.split_frames([], "blocks")[0] == {}, "no frames: nothing")

# ---------------------------------------------------------------- the histogram and the range
stats = ld.range_stats(fr)
tot = sum(len(ld.dots_of(ld.read_depth_mm(f.depth))[2]) for f in fr)
ok(stats["dots"] == tot and sum(stats["counts"]) == min(tot, 400000) and stats["frames"] == 72, f"the histogram adds up to the dots ({stats['dots']:,} dots in {stats['frames']} frames)")
ok(0 < stats["percentiles"]["50"] < stats["percentiles"]["90"] <= stats["percentiles"]["99"] <= stats["percentiles"]["max"] <= 45.0, f"percentiles in order: {stats['percentiles']}")
z = np.concatenate([ld.dots_of(ld.read_depth_mm(f.depth))[2] for f in fr])
want = math.ceil(np.percentile(z, 99) / 5) * 5
ok(stats["suggested_range"] == want and stats["suggested_range"] % 5 == 0, f"the suggested range is the 99th percentile rounded up to 5 m: {stats['suggested_range']:g} m")
ok(ld.suggest_range(np.array([])) == 5.0 and ld.suggest_range(np.array([1.0, 2.0, 3.0])) == 5.0 and ld.suggest_range(np.linspace(1, 900, 1000)) == 200.0 and ld.suggest_range(np.linspace(1, 47, 1000)) == 50.0, "the range stays between 5 m and 200 m; 1 - 47 m of dots ask for 50 m")
small = ld.range_stats(fr[:10], max_frames=3)
ok(small["frames"] == 3, "at most max_frames frames are read")
e = ld.range_stats([])
ok(e["dots"] == 0 and e["suggested_range"] == 5.0 and ld.hist_text(e) == ["no LiDAR dots found"], "no frames: no dots, said so")
txt = ld.hist_text(stats, 5.0)
ok(len(txt) == 3 and "maximum range 5 m: about" in txt[2], f"the text for the log: {txt[2]}")

# ---------------------------------------------------------------- the network's size and the target
ok(ld.net_size(640, 480) == (320, 240) and ld.net_size(1920, 1080) == (320, 176) and ld.net_size(64, 48, 64) == (64, 48) and ld.net_size(10, 10, 5) == (16, 16), "the network's size keeps the shape, in multiples of 16")
u = np.array([0, 1, 1, 7])
v = np.array([0, 1, 0, 7])
zz = np.array([3.0, 5.0, 4.0, 100.0])
ln, mask, far = ld.dots_to_grid(u, v, zz, 8, 8, 4, 4, 30.0)
ok(ln.shape == (4, 4) and mask.sum() == 2 and mask[0, 0] and mask[3, 3], "two cells have dots (2 x 2 pixels each)")
ok(abs(ln[0, 0] - math.log(4.0)) < 1e-6, "three dots 3, 4 and 5 m: the cell holds the median, 4 m")
ok(far[3, 3] and not far[0, 0] and abs(ln[3, 3] - math.log(30.0)) < 1e-6, "the cell with the dot at 100 m is far and holds the range, 30 m")
ln2b, mk2b, _ = ld.dots_to_grid(np.array([7, 6]), np.array([7, 7]), np.array([0.1, 100.0]), 8, 8, 4, 4, 30.0)
ok(abs(ln2b[3, 3] - math.log(0.3)) < 1e-6, "two dots in a cell, 0.1 m and 100 m: the lower median, 0.1 m held at 0.3 m")
ln2, mk2, fr2_ = ld.dots_to_grid(np.array([7]), np.array([7]), np.array([100.0]), 8, 8, 4, 4, 30.0)
ok(fr2_[3, 3] and abs(ln2[3, 3] - math.log(30.0)) < 1e-6, "a dot at 100 m with a range of 30 m is a far cell and holds 30 m")
ln3, mk3, _ = ld.dots_to_grid(np.array([6]), np.array([7]), np.array([0.1]), 8, 8, 4, 4, 30.0)
ok(abs(ln3[3, 3] - math.log(0.3)) < 1e-6, "a dot nearer than 0.3 m is held at 0.3 m")
ln4, mk4, fr4 = ld.dots_to_grid(np.array([], int), np.array([], int), np.array([]), 8, 8, 4, 4, 30.0)
ok(mk4.sum() == 0 and fr4.sum() == 0, "no dots: an empty target")
m_ = np.arange(16, dtype=float).reshape(4, 4)
ok(list(ld.sample_map(m_, np.array([0, 7, 3]), np.array([0, 7, 5]), 8, 8)) == [0.0, 15.0, 9.0], "a map is read at the cell each dot falls in")
cu_, cv_ = ld.cell_of(np.array([0, 639, 320]), np.array([0, 479, 240]), 640, 480, 320, 240)
ok(list(cu_) == [0, 319, 160] and list(cv_) == [0, 239, 120], "pixels of a 640 x 480 picture fall in the cells of a 320 x 240 map two by two")

# ---------------------------------------------------------------- the error by range, worked out by hand
sc = ld.score_dots(np.array([1.1, 3.0, 8.0, 40.0]), np.array([1.0, 3.0, 10.0, 50.0]), 30.0)
ok(sc["n"] == 4 and abs(sc["median_rel"] - 0.05) < 1e-12 and sc["within_10"] == 0.75 and sc["within_20"] == 1.0 and abs(sc["mae_m"] - (0.1 + 0 + 2 + 0) / 4) < 1e-12,
   f"true 1, 3, 10, 50 m and answers 1.1, 3, 8, 40 m, range 30 m: errors 10 %, 0, 20 %, 0 (50 and 40 are both 30 m): median 5 %, 3 of 4 within 10 %, all within 20 %, mean {sc['mae_m']:.3f} m")
names = [b["name"] for b in sc["bins"]]
ok(names == ["0-2 m", "2-5 m", "5-10 m", "10-20 m", "20-30 m", "30 m or more"], f"the ranges for 30 m: {names}")
ns = [b["n"] for b in sc["bins"]]
ok(ns == [1, 1, 0, 1, 0, 1] and sc["bins"][2]["median_rel"] is None and abs(sc["bins"][3]["median_rel"] - 0.2) < 1e-9 and sc["bins"][5]["median_rel"] == 0.0 and sc["bins"][5]["hi"] is None, f"dots by range {ns}: 10 m is in 10-20 m, an empty range has no numbers, 'or more' has no upper end")
ok([b[0] for b in ld.bins_for(5.0)] == ["0-2 m", "2-5 m", "5 m or more"] and ld.bins_for(200.0)[-2][0] == "160-200 m", "the ranges follow the range: 5 m has three, 200 m ends with 160-200 m")
bad = ld.score_dots(np.array([1.0, np.nan, 2.0, 3.0]), np.array([1.0, 2.0, np.nan, -1.0]), 30.0)
ok(bad["n"] == 1, "a dot with no answer, no label or a label of 0 or less is left out")
none = ld.score_dots(np.array([]), np.array([]), 30.0)
ok(none["n"] == 0 and none["median_rel"] is None and ld.scores_text(none)[0].endswith("no dots"), "no dots: no numbers")
lines = ld.scores_text(sc, "  ")
ok(lines[0].startswith("  all ranges") and len(lines) == 1 + 4 and "10-20 m" in lines[3], "the lines for the log: one for all, one per range that has dots")
tight = ld.score_dots(np.array([1.1]), np.array([1.0]), 30.0)
ok(tight["within_10"] == 1.0, "1.1 against 1.0 is within 10 % (the rounding of 0.10000000000000009 is allowed for)")

# ---------------------------------------------------------------- interpolation
ku, kv, kz = np.array([0, 10, 20, 30]), np.array([0, 0, 0, 0]), np.array([1.0, 2.0, 4.0, 8.0])
q = np.array([10, 12, 25]), np.array([0, 0, 0])
n1 = ld.interpolate_at(ku, kv, kz, *q, k=1)
ok(list(n1) == [2.0, 2.0, 4.0] or list(n1) == [2.0, 2.0, 8.0], f"the nearest dot: {list(n1)} (25 is as near 20 as 30)")
n4 = ld.interpolate_at(ku, kv, kz, *q, k=4)
ok(abs(n4[0] - 2.0) < 0.05, "at a known dot the four-nearest mean is that dot")
w = 1.0 / np.maximum(np.abs(ku - 12.0), 0.5) ** 2
ok(abs(n4[1] - (w * kz).sum() / w.sum()) < 1e-12, "at 12 the four nearest are weighted by 1 / distance squared")
ok(np.allclose(ld.interpolate_at(ku, kv, kz, *q, k=4, tree=False), n4) and np.allclose(ld.interpolate_at(ku, kv, kz, *q, k=1, tree=False)[:2], n1[:2]), "with and without scipy the answers are the same")
ok(np.isnan(ld.interpolate_at(np.array([]), np.array([]), np.array([]), *q)).all() and len(ld.interpolate_at(ku, kv, kz, np.array([]), np.array([]))) == 0, "no dots to go by: NaN; nothing asked: nothing")
ok(len(ld.interpolate_at(ku[:2], kv[:2], kz[:2], *q, k=4)) == 3, "fewer dots than k: the ones there are")

# ---------------------------------------------------------------- the hidden dots
h1 = ld.hidden_dots("gim_a_000001", 200, seed=0)
ok(h1.sum() == 40 and (ld.hidden_dots("gim_a_000001", 200, seed=0) == h1).all() and not (ld.hidden_dots("gim_a_000002", 200, seed=0) == h1).all() and not (ld.hidden_dots("gim_a_000001", 200, seed=1) == h1).all(),
   "a fifth of the dots are hidden; the same picture and seed hide the same ones, another picture or seed other ones")
ok(ld.hidden_dots("x", 9, 0).sum() == 0 and ld.hidden_dots("x", 10, 0).sum() == 2, "a picture with fewer than 10 dots hides none")

# ---------------------------------------------------------------- the baseline on the smooth made-up scene
val = [f for f in fr if f.session == "20261128_110000"]
base = ld.baseline_eval(val, 30.0, seed=0)
rows = {(r["method"], r["keep"]): r for r in base["rows"]}
ok(set(rows) == {(m, k) for m in ("nearest dot", "4 nearest dots") for k in (1.0, 0.1, 0.01)} and base["frames"] == 24 and base["hidden_dots"] > 0, f"{len(rows)} rows: two methods, three shares kept ({base['hidden_dots']:,} hidden dots in {base['frames']} frames)")
e1, e2, e3 = (rows[("4 nearest dots", k)]["scores"]["median_rel"] for k in (1.0, 0.1, 0.01))
ok(e1 < e2 < e3 and e1 < 0.10, f"the plain baseline gets worse the fewer dots it is given: {100 * e1:.1f} %, {100 * e2:.1f} %, {100 * e3:.1f} %")
ok(rows[("4 nearest dots", 1.0)]["known_per_frame"] > rows[("4 nearest dots", 0.1)]["known_per_frame"] > rows[("4 nearest dots", 0.01)]["known_per_frame"] >= 3, "and says how many dots it was given per frame")
ok(ld.baseline_eval(val, 30.0, seed=0)["rows"][0]["scores"] == base["rows"][0]["scores"], "the same seed, the same numbers")
btxt = ld.baseline_text(base)
ok(len(btxt) == 1 + 6 and "hidden dots" in btxt[0] and "given 100 %" in btxt[1], "the lines for the log")
mem = {"A": np.zeros((6, 8), np.uint16)}
for k, (uu, vv, zm) in enumerate([(0, 0, 1000), (1, 0, 1000), (2, 0, 2000), (3, 0, 2000), (4, 0, 3000), (5, 0, 3000), (6, 0, 4000), (7, 0, 4000), (0, 5, 5000), (7, 5, 5000)]):
    mem["A"][vv, uu] = zm
Fm = ld.Frame("A", "s", 0, "", "A", 8, 6, 0, False)
hide = ld.hidden_dots("A", 10, seed=0)
bm = ld.baseline_eval([Fm], 30.0, keeps=(1.0,), seed=0, reader=lambda p: mem[p])
uu, vv, zz_ = ld.dots_of(mem["A"])
pred = ld.interpolate_at(uu[~hide], vv[~hide], zz_[~hide], uu[hide], vv[hide], k=1)
want_s = ld.score_dots(pred, zz_[hide], 30.0)
got_s = [r for r in bm["rows"] if r["method"] == "nearest dot"][0]["scores"]
ok(bm["hidden_dots"] == 2 and got_s == want_s, "on a tiny picture the baseline's numbers are the ones worked out directly from the hidden dots")

# ---------------------------------------------------------------- the camera
cam = ld.camera_of(P, fr)
ok(cam["image_size"] == [W, H] and cam["camera_matrix"][0][0] == 60.0 and len(cam["sessions"]) == 3, f"the camera is read from meta.json: {cam['image_size']}, fx {cam['camera_matrix'][0][0]}")
ok(cam["consistent"] and cam["warnings"] == [], "focal lengths of 60 and 61 pixels (1.7 % apart) agree")
P2 = make_project([("20261128_100000", 6, 1, 60.0), ("20261128_110000", 6, 2, 75.0)])
c2 = ld.camera_of(P2, ld.frames_of(P2))
ok(not c2["consistent"] and any("focal lengths" in w for w in c2["warnings"]), f"recordings with focal lengths 25 % apart are warned about: {c2['warnings']}")
P3 = make_project([("20261128_100000", 6, 1, 60.0)])
f3 = ld.frames_of(P3)
P3.rotate_image(f3[0].id)
c3 = ld.camera_of(P3, ld.frames_of(P3))
ok(any("turned in the Annotator" in w for w in c3["warnings"]), "a picture turned in the Annotator is warned about (the camera matrix no longer fits it)")
ok(ld.camera_of(P3, [])["camera_matrix"] is None and ld.camera_of(P3, [])["consistent"], "no frames: no camera, no complaint")
shutil.rmtree(os.path.join(P3.sessions_dir, "20261128_100000"))
c4 = ld.camera_of(P3, ld.frames_of(P3))
ok(c4["camera_matrix"] is None and c4["image_size"], "a recording whose meta.json is gone: no matrix, the size is the pictures'")

# ---- the stop-early rule of the LiDAR network
ok([ld.stop_counts_from(n) for n in (100, 40, 10, 1)] == [58, 23, 6, 1], f"the epoch the count starts at (the learning rate is down to half): {[ld.stop_counts_from(n) for n in (100, 40, 10, 1)]}")


def run_rule(scores, epochs, patience):
    """-> the epoch the rule stops at (None: it runs on), for held-out scores per epoch."""
    since, best = 0, None
    for e, s in enumerate(scores, 1):
        improved = best is None or s < best
        best = s if improved else best
        since, stop = ld.early_stop_step(since, improved, e, epochs, patience)
        if stop:
            return e
    return None


flat = [0.30] + [0.31] * 99
ok(run_rule(flat, 100, 0) is None, "patience 0 never stops, however flat the score is")
ok(run_rule(flat, 100, 10) == 67, f"a flat score at 100 epochs, patience 10: the count starts at epoch 58, so it stops at 67 and not at 11: {run_rule(flat, 100, 10)}")
ok(run_rule(flat, 100, 60) is None, "a patience longer than what is left of the run never stops it")
falling = [0.5 - 0.004 * e for e in range(100)]
ok(run_rule(falling, 100, 5) is None, "a score that keeps getting better is never stopped")
steps = [0.30] * 30 + [0.20] * 70                          # flat while the rate is high, better later, then flat again
ok(run_rule(steps, 100, 10) == 67, "a flat stretch before the count starts is forgiven; the long flat end then stops it")
late = [0.3 - 0.001 * e for e in range(70)] + [0.24] * 30
ok(run_rule(late, 100, 10) == 80, f"a best at epoch 70 then flat: stops 10 epochs later: {run_rule(late, 100, 10)}")
ok(ld.early_stop_step(5, True, 90, 100, 3) == (0, False), "a better score resets the count")
ok(ld.early_stop_step(2, False, 10, 100, 3) == (2, False), "an epoch before the count starts adds nothing")
ok(ld.early_stop_step(2, False, 58, 100, 3) == (3, True), "from epoch 58 of 100 it adds, and reaching the patience stops")

# ---------------------------------------------------------------- the weights: how far a cell can be trusted
# A 40 x 20 picture at network size 4 x 2 (cells of 10 x 10 pixels), four cells with dots:
#   cell 0 (col 0, row 0): three dots at 5.0, 5.1, 5.2 m   -> count 3, median 5.1, spread (5.2 - 5.0) / 5.1 = 0.03922
#   cell 1 (col 1, row 0): one dot at 10 m                  -> count 1, spread 0
#   cell 2 (col 2, row 0): two dots at 3 m and 9 m          -> count 2, the lower median is 3, spread (9 - 3) / 3 = 2
#   cell 7 (col 3, row 1): four dots at 50 m, range 30 m    -> count 4, all held to 30 m, spread 0
memw = {"A": np.zeros((20, 40), np.uint16)}
for uu, vv, zm in [(1, 1, 5000), (2, 1, 5100), (3, 1, 5200), (15, 1, 10000), (21, 1, 3000), (22, 1, 9000), (31, 11, 50000), (32, 11, 50000), (33, 11, 50000), (34, 11, 50000)]:
    memw["A"][vv, uu] = zm
FW = ld.Frame("A", "s", 0, "", "A", 40, 20, 0, False)
du, dv, dz = ld.dots_of(memw["A"])
order_w = np.lexsort((du, dv))                                    # the dots in the order they were written above
cells, cnt, spr = ld.cell_stats(du, dv, dz, 40, 20, 4, 2, 30.0)
ok(list(cells) == [0, 1, 2, 7] and list(cnt) == [3, 1, 2, 4], f"the cells that hold dots, and how many dots each holds: {list(cells)}, {list(cnt)}")
ok(np.allclose(spr, [0.2 / 5.1, 0.0, 2.0, 0.0], atol=1e-4), f"the spread of a cell is (farthest - nearest) / median, the distances held to the range first: {np.round(spr, 4)}")
e_c, e_n, e_s = ld.cell_stats([], [], [], 40, 20, 4, 2, 30.0)
ok(len(e_c) == len(e_n) == len(e_s) == 0, "no dots: no cells")

cal = ld.calibrate_weights([FW], 4, 2, 30.0, reader=lambda p: memw[p])
ok(cal["count_full"] == 4, f"full trust from the 75th percentile of the dots per cell, (1, 2, 3, 4) -> 3.25 -> 4 dots: {cal['count_full']}")
ok(abs(cal["spread_lo"] - 0.2 / 5.1) < 1e-6 and abs(cal["spread_hi"] - (0.2 / 5.1 + 0.9 * (2.0 - 0.2 / 5.1))) < 1e-6,
   f"the spread ramp runs from the median (0.0392) to the 95th percentile (1.804) of the cells that hold two dots or more: {cal['spread_lo']:.4f} to {cal['spread_hi']:.4f}")
raw = ld.raw_weights(cnt, spr, cal)
ok(np.allclose(raw, [0.75, 0.25, 0.2, 1.0], atol=1e-6), f"trust = count gate x spread modulator, never below the floor: 3/4 x 1, 1/4 x 1, 2/4 x 0 -> the floor 0.2, 4/4 x 1: {np.round(raw, 3)}")
ok(abs(cal["scale"] - 1 / 0.55) < 1e-6 and cal["cells"] == 4 and cal["frames"] == 1, f"the weights are scaled so that their average over the cells with dots is 1 (1 / 0.55 = {1 / 0.55:.4f}): {cal['scale']:.4f}")
ok(cal["levels"] == [2, 0, 2], f"cells by trust (low, middle, high): two low (0.25, 0.2), none in the middle, two high (0.75, 1.0): {cal['levels']}")
gw = ld.weights_to_grid(du, dv, dz, 40, 20, 4, 2, 30.0, cal)
ok(gw.shape == (2, 4) and gw.dtype == np.float32, f"the weights are a map at the network's size: {gw.shape} {gw.dtype}")
want_w = np.zeros(8)
want_w[[0, 1, 2, 7]] = np.array([0.75, 0.25, 0.2, 1.0]) / 0.55
ok(np.allclose(gw.reshape(-1), want_w, atol=1e-5), f"a cell's weight is its trust times the scale, and 0 where there are no dots: {np.round(gw.reshape(-1), 3)}")
ok(abs(gw[gw > 0].mean() - 1.0) < 1e-5, f"the average weight over the cells with dots is 1: {gw[gw > 0].mean():.6f}")
lv = ld.dot_levels(du, dv, dz, 40, 20, 4, 2, 30.0, cal)
by_cell = {int(c): int(l) for c, l in zip((dv // 10) * 4 + du // 10, lv)}
ok(by_cell == {0: 2, 1: 0, 2: 0, 7: 2}, f"every dot takes the trust level of its cell (0 low, 2 high): {by_cell}")
ok(len(ld.dot_levels([], [], [], 40, 20, 4, 2, 30.0, cal)) == 0, "no dots, no levels")
rw = ld.raw_weights([1, 2, 4, 8, 1], [0, 0, 0, 0, 0], {"count_full": 4, "floor": 0.2, "spread_lo": None, "spread_hi": None})
ok(np.allclose(rw, [0.25, 0.5, 1.0, 1.0, 0.25]), f"without a spread to go by only the count counts, and the count gate stops at 1: {rw}")
rw = ld.raw_weights([1], [0], {"count_full": 10, "floor": 0.2, "spread_lo": 0.1, "spread_hi": 0.5})
ok(abs(float(rw[0]) - 0.2) < 1e-9, "a cell that would fall below the floor is held at it (1 dot of 10 asked for: 0.1 -> 0.2)")
rw = ld.raw_weights([10, 10, 10, 10], [0.0, 0.1, 0.3, 0.9], {"count_full": 10, "floor": 0.2, "spread_lo": 0.1, "spread_hi": 0.5})
ok(np.allclose(rw, [1.0, 1.0, 0.5, 0.2]), f"the spread modulator is 1 up to its low end, falls in a straight line, and is gone at the high end: {rw}")

# the single-dot picture: no cell holds two dots, so no spread is used and only the count counts
one = {"B": np.zeros((20, 40), np.uint16)}
for uu, vv in [(1, 1), (15, 1), (25, 11)]:
    one["B"][vv, uu] = 5000
c1 = ld.calibrate_weights([ld.Frame("B", "s", 0, "", "B", 40, 20, 0, False)], 4, 2, 30.0, reader=lambda p: one[p])
ok(c1["spread_lo"] is None and c1["count_full"] == 2 and abs(c1["scale"] - 2.0) < 1e-9, f"cells of one dot each: no spread, full trust from 2 dots, every cell 0.5, scale 2: {c1['count_full']}, {c1['scale']}")
ok(ld.calibrate_weights([], 4, 2, 30.0)["scale"] == 1.0 and ld.calibrate_weights([], 4, 2, 30.0)["cells"] == 0, "no frames: nothing counted, scale 1")


def broken(_p):
    raise OSError("gone")


ok(ld.calibrate_weights([FW], 4, 2, 30.0, reader=broken)["frames"] == 0, "a depth image that cannot be read is skipped, not fatal")
many = [ld.Frame(f"M{k}", "s", k, "", "A", 40, 20, 0, False) for k in range(50)]
c5 = ld.calibrate_weights(many, 4, 2, 30.0, max_frames=10, reader=lambda p: memw["A"])
ok(c5["frames"] == 10 and c5["cells"] == 40 and c5["count_full"] == 4, f"at most max_frames frames are looked at, spread evenly: {c5['frames']} frames, {c5['cells']} cells")

# the error by trust, worked out by hand: high-trust dots are the three of cell 0 (answered 10 % too far: 5.5, 5.61, 5.72) and the four of the far cell (answered 30 m: right),
# low-trust dots are cell 1 (answered 12 m for 10: 20 %) and cell 2 (answered 4.5 m for 3 and for 9: 50 % each)
pred_w = np.zeros(len(dz))
true_w = np.asarray(dz, float)
for k, c in enumerate((dv // 10) * 4 + du // 10):
    pred_w[k] = {0: true_w[k] * 1.1, 1: 12.0, 2: 4.5, 7: 30.0}[int(c)]
ts = ld.trust_scores(pred_w, true_w, lv, 30.0)
byn = {r["name"]: r for r in ts}
ok([r["name"] for r in ts] == ["low", "middle", "high"] and [r["n"] for r in ts] == [3, 0, 7], f"error by trust: low, middle, high, with 3, 0 and 7 dots: {[r['n'] for r in ts]}")
ok(abs(byn["high"]["share"] - 0.7) < 1e-9 and abs(byn["low"]["share"] - 0.3) < 1e-9 and byn["middle"]["median_rel"] is None, "the share of all dots, and nothing to say for a level without dots")
ok(abs(byn["high"]["median_rel"] - 0.0) < 1e-9 and abs(byn["high"]["within_20"] - 1.0) < 1e-9 and abs(byn["high"]["mae_m"] - 1.53 / 7) < 1e-4,
   f"high trust: median 0 % (four of seven are right), all within 20 %, mean {byn['high']['mae_m']:.4f} m (1.53 / 7)")
ok(abs(byn["low"]["median_rel"] - 0.5) < 1e-9 and abs(byn["low"]["within_20"] - 1 / 3) < 1e-9 and abs(byn["low"]["mae_m"] - 8 / 3) < 1e-9,
   f"low trust: median 50 %, one in three within 20 %, mean {byn['low']['mae_m']:.4f} m (8 / 3)")
tt = ld.trust_text(ts, "  ")
ok(len(tt) == 3 and tt[0].lstrip().startswith("high trust") and "7 dots (70 %)" in tt[0] and tt[1].lstrip().startswith("middle trust") and "no dots" in tt[1] and tt[2].lstrip().startswith("low trust")
   and "median error 50.0 %" in tt[2], f"the lines for the log: {tt}")
wt = ld.weights_text(cal)
ok("weights are on" in wt[0] and "4 dots or more" in wt[1] and "one dot: 0.25" in wt[1] and "3.9 %" in wt[2] and "180.4 %" in wt[2] and "floor 0.2" in wt[3] and "high trust 2 (50 %), middle 0 (0 %), low 2 (50 %)" in wt[4],
   f"the lines for the log say what the weights are: {wt}")
ok("off" in ld.weights_text(None)[0] and len(ld.weights_text(None)) == 1, "weights off: one line that says so")
ok("no cell holds two dots" in " ".join(ld.weights_text(c1)), "with no spread to go by, the log says so")

# ---- the distance ranges (the "bins" answer), worked out on a grid where a range is one unit wide: ln distance 0 to 4 in 4 ranges
ok(np.allclose(ld.bin_edges_ln(0.0, 4.0, 4), [0, 1, 2, 3, 4]), "four ranges between ln 0 and ln 4 have the edges 0, 1, 2, 3, 4")
ok(np.allclose(ld.bin_edges_m(30.0, 2), [0.3, 3.0, 30.0]), "in metres two ranges between 0.3 m and 30 m meet at 3 m (each is ten times as far as the one before)")
t2 = ld.soft_target([2.0], 0.0, 4.0, 4, 0.5)[0]
ok(abs(t2.sum() - 1.0) < 1e-12 and abs(t2[0] - t2[3]) < 1e-12 and abs(t2[1] - t2[2]) < 1e-12, f"the answer key adds up to 1 and, for a distance in the middle, is the same on both sides: {np.round(t2, 4).tolist()}")
ok(abs(t2[1] - 0.47725) < 1e-3 and abs(t2[0] - 0.02273) < 1e-3, "a bell 0.5 wide centred on the edge between ranges 2 and 3 gives each of them 0.4773 and each outer one 0.0227 (the normal curve at 2 and 4 widths)")
t_far = ld.soft_target([4.0], 0.0, 4.0, 4, 0.5)[0]
ok(abs(t_far.sum() - 1.0) < 1e-12 and abs(t_far[3] - 0.9545) < 1e-3 and abs(t_far[2] - 0.0455) < 1e-3, f"a cell at the range has the half bell below it, so its credit is all in the last ranges: {np.round(t_far, 4).tolist()}")
ok(np.allclose(ld.soft_target([9.0, -3.0], 0.0, 4.0, 4, 0.5), ld.soft_target([4.0, 0.0], 0.0, 4.0, 4, 0.5)), "a distance outside the ranges is held at the nearest end first")
ok(abs(ld.median_ln([0.1, 0.2, 0.3, 0.4], 0.0, 4.0) - (2 + 0.2 / 0.3)) < 1e-12, "the median of 0.1, 0.2, 0.3, 0.4 is 2.667: the chances below 2 add to 0.3 and the range holds 0.3, so 0.2 / 0.3 of the way across it")
ok(ld.median_ln([0.1, 0.1, 0.1, 0.7], 0.0, 4.0) == 4.0, "a median in the last range is the maximum range itself")
split = ld.median_ln([0.6, 0.0, 0.0, 0.4], 0.0, 4.0)
ok(abs(split - 0.5 / 0.6) < 1e-12 and split < 1.7, f"a cell split 60 / 40 between near and far shows the likelier side ({split:.3f}), not the middle between them (the average would be 1.7)")
batch = ld.median_ln(np.array([[[0.1, 0.2, 0.3, 0.4], [0.7, 0.1, 0.1, 0.1]]]), 0.0, 4.0)
ok(batch.shape == (1, 2) and abs(batch[0, 1] - 0.5 / 0.7) < 1e-12, f"it works over any leading shape: {batch.round(3).tolist()}")
vv = np.linspace(0.3, 3.7, 18)
back = ld.median_ln(ld.soft_target(vv, 0.0, 4.0, 64, 0.1), 0.0, 4.0)
ok(float(np.abs(back - vv).max()) < 0.003, f"with 64 ranges and a bell 0.1 wide the median of the answer key is the true distance again, to {float(np.abs(back - vv).max()):.4f} in ln distance")
ok(abs(ld.soft_floor(0.0, 4.0, 4, 0.5) - 0.8778) < 1e-3, f"the lowest the cross-entropy can go for the key of a middle distance (0.0227, 0.4773, 0.4773, 0.0227) is its own spread, 0.878 nats: {ld.soft_floor(0.0, 4.0, 4, 0.5):.4f}")
hd = ld.clean_head("bins")
ok(hd == {"type": "bins", "bins": ld.BINS_DEFAULT, "softness": ld.SOFT_DEFAULT} and ld.BINS_DEFAULT == 64 and ld.SOFT_DEFAULT == 0.1, f"the setting 'bins' is 64 ranges and a bell 0.1 wide until told otherwise: {hd}")
ok(ld.clean_head("number") is None and ld.clean_head(None) is None and ld.clean_head("anything else") is None and ld.clean_head({"type": "number"}) is None, "anything but 'bins' is one number per cell")
ok(ld.clean_head("bins", 9999, 5) == {"type": "bins", "bins": 256, "softness": 0.5} and ld.clean_head("bins", 1, 0) == {"type": "bins", "bins": 8, "softness": 0.01},
   "the number of ranges and the bell are held inside their limits (8 to 256 ranges, 0.01 to 0.5)")
ok(ld.clean_head("bins", "x", None) == hd and ld.clean_head("bins", 48.4, float("nan")) == {"type": "bins", "bins": 48, "softness": 0.1}, "nonsense falls back to the defaults")
ok(ld.clean_head({"type": "bins", "bins": 48, "softness": 0.15}) == {"type": "bins", "bins": 48, "softness": 0.15}, "what a model file holds is read back as it is")
bt = ld.bins_text(hd, 30.0)
ok(len(bt) == 3 and "64 distance ranges from 0.3 m to 30 m, each 7.5 % wider" in bt[0] and "median of the chances" in bt[0] and "10 % wide" in bt[1] and "about 1.77" in bt[2], f"the log says what the network answers with: {bt}")
ok(ld.bins_text(None, 30.0) == ["the network answers with one number for every cell (the natural log of the distance)"], "and for the one-number answer, that")
narrow = ld.bins_text(ld.clean_head("bins", 8, 0.1), 30.0)
ok(len(narrow) == 4 and narrow[3].lstrip().startswith("warning: the bell is narrower than half a range (") and "77.8" in narrow[3], f"a bell narrower than half a range is warned about (8 ranges are each 77.8 % wider than the one before): {narrow[3:]}")
ok(len(ld.bins_text(ld.clean_head("bins", 64, 0.0375), 30.0)) == 3 and len(ld.bins_text(ld.clean_head("bins", 64, 0.03), 30.0)) == 4, "the warning starts below half a range (0.036 in ln distance at 64 ranges), and not at the default")
ok(ld.evenly_spaced(range(10), 4) == [0, 3, 6, 9] and ld.evenly_spaced(range(3), 5) == [0, 1, 2] and ld.evenly_spaced(range(3), 0) == [] and ld.evenly_spaced([], 5) == [], "evenly spaced frames: first and last kept, none when 0 are asked for")

print("FAILED: " + "; ".join(FAILS) if FAILS else "lidar data: all passed")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if FAILS else 0)
