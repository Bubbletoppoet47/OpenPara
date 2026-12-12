import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
"""The data side of "insufficient LiDAR support" (lidar_data.py; numpy only, no PyTorch).

What it checks: the window counts (how many cells with dots lie in a square around every cell, cut off at the picture's edge) against a brute-force count; the answer key (a dot within r1
cells is supported, no dot within r2 is empty, in between nothing is asked) on a hand-drawn picture; the gap between a dot and the nearest other dot; how the radii are set from the training
frames (a dense rig gets the smallest empty patch, a sparser one a wider patch, a very sparse one is held at the largest, no dots at all gets the smallest) and what the labelled cells add up to;
the setting's limits and what a missing one means (every model file made before the answer existed has none); the depth map with the blank cells as NaN; the scores of the answer (the share
of dots left blank, the error at the dots that were answered, the share of empty and of supported cells left blank) against numbers worked out here; the words for the log; the speed.
python test_lidar_support.py"""
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "addons_src", "trainer"))
import numpy as np

import lidar_data as ld

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def brute(occ, r):
    h, w = occ.shape
    out = np.zeros((h, w), int)
    for y in range(h):
        for x in range(w):
            out[y, x] = occ[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1].sum()
    return out


rng = np.random.default_rng(3)

print("--- the window counts")
occ = rng.random((23, 31)) < 0.12
ok(all((brute(occ, r) == ld.window_counts(occ, r)).all() for r in (0, 1, 2, 5, 30)), "the count of dots in a square of every size (also one bigger than the picture) is what counting them one by one gives")
ok((ld.window_counts(np.zeros((5, 6), bool), 2) == 0).all() and ld.window_counts(np.ones((4, 4), bool), 1)[0, 0] == 4 and ld.window_counts(np.ones((4, 4), bool), 1)[1, 1] == 9,
   "an empty picture counts nothing, and a square at the corner is cut off at the edge (4 cells), inside it is whole (9)")

print("--- the answer key")
g = np.zeros((15, 15), bool)
g[7, 7] = True
lab = ld.support_labels(g, 1, 3)
ok(lab.dtype == np.int8 and lab.shape == g.shape, "the answer key is one number (int8) for every cell")
ok(int((lab == 1).sum()) == 9 and (lab[6:9, 6:9] == 1).all(), "a single dot: its own cell and the eight around it are supported (r1 = 1)")
ok((lab[7, 4:11] != 0).all() and lab[7, 3] == 0 and lab[7, 11] == 0 and lab[3, 7] == 0 and lab[0, 0] == 0, "no dot within 3 cells: empty from 4 cells away on; the cells 2 and 3 away are in between")
ok(set(np.unique(lab[g.nonzero()[0][0] - 3:g.nonzero()[0][0] + 4, 7 - 3:7 + 4])) == {-1, 1}, "between the supported cells and the empty ones is a ring that is not asked (-1)")
ok(((lab == -1) == ((ld.window_counts(g, 3) > 0) & (ld.window_counts(g, 1) == 0))).all(), "the ring is exactly: a dot within r2 and none within r1")
none = ld.support_labels(np.zeros((6, 7), bool), 1, 3)
ok((none == 0).all(), "a picture with no dot at all is empty everywhere")
full = ld.support_labels(np.ones((6, 7), bool), 1, 3)
ok((full == 1).all(), "a picture with a dot in every cell is supported everywhere")

print("--- the gap between dots")
g2 = np.zeros((30, 30), bool)
g2[5, 5] = g2[5, 7] = True          # two dots two cells apart
g2[25, 25] = True                   # alone: 20 cells from the nearest
gap = ld.dot_gaps(g2, 12)
ok([int(x) for x in gap] == [2, 2, 13], f"two dots two cells apart are each 2 from the nearest other; a lone one is 13 (nothing within 12): {[int(x) for x in gap]}")
g3 = np.zeros((10, 10), bool)
g3[4, 4] = g3[5, 5] = True
ok(list(ld.dot_gaps(g3)) == [1, 1], "a dot at the corner of another is 1 away (the larger of the row and the column distance)")
ok(ld.dot_gaps(np.zeros((4, 4), bool)).size == 0, "no dots, no gaps")
big = rng.random((30, 40)) < 0.04
ys, xs = np.nonzero(big)
ref = []
for i in range(len(ys)):
    best = 99
    for j in range(len(ys)):
        if j != i:
            best = min(best, max(abs(int(ys[i]) - int(ys[j])), abs(int(xs[i]) - int(xs[j]))))
    ref.append(min(best, 13))
ok(list(ld.dot_gaps(big, 12)) == ref, f"the gap of every dot of a random picture is what a one-by-one search gives ({len(ref)} dots)")

print("--- the setting")
ok(ld.clean_support(None) is None and ld.clean_support(False) is None and ld.clean_support("on") is None, "no setting, or one that is not a dict, is: the network does not say where it cannot tell (every model file made before it)")
ok(ld.clean_support({}) == {"r1": 1, "r2": 3, "threshold": 0.5}, "an empty dict is the defaults")
c = ld.clean_support({"r1": 9, "r2": 2, "threshold": 5})
ok(c == {"r1": 4, "r2": 5, "threshold": 0.95}, f"values are held inside their limits and r2 stays above r1: {c}")
ok(ld.clean_support({"r1": "x", "r2": None, "threshold": float("nan")}) == {"r1": 1, "r2": 3, "threshold": 0.5}, "a value that is not a number falls back to the defaults")
ok(ld.clean_support({"r2": 99})["r2"] == ld.SUPPORT_R2_MAX, "the empty patch is never wider than the largest")
ok(ld.SUPPORT_NAME == "insufficient LiDAR support", "the words are the ones the person chose")


# ---- the radii, set from frames made here: a depth image is (H, W) millimetres, 0 where the LiDAR had no return
class F:
    def __init__(self, depth):
        self.depth = depth


def frames_with_spacing(step, n=6, W=160, H=120, jitter=0, seed=0):
    r = np.random.default_rng(seed)
    out = {}
    fr = []
    for k in range(n):
        d = np.zeros((H, W), np.uint16)
        for y in range(2, H - 2, step):
            for x in range(2, W - 2, step):
                yy, xx = y + int(r.integers(-jitter, jitter + 1)), x + int(r.integers(-jitter, jitter + 1))
                d[min(max(yy, 0), H - 1), min(max(xx, 0), W - 1)] = 5000
        out[f"f{k}"] = d
        fr.append(F(f"f{k}"))
    return fr, (lambda key: out[key])


print("--- the radii are set from the frames")
w, h = 80, 60                                         # the network's size: two picture pixels to a cell
for step, want in ((2, 3), (8, 6), (16, 10), (60, 12)):
    fr, reader = frames_with_spacing(step)
    cal = ld.calibrate_support(fr, w, h, 30.0, reader=reader)
    cells_per_dot = step / 2.0
    ok(cal["r1"] == 1 and cal["r2"] == want and cal["frames"] == 6, f"dots every {step} pixels ({cells_per_dot:g} cells): the nearest other dot is {cal['gap']} cells away for 95 % of the dots, so r2 = {cal['r2']} (expected {want})")
    tot = sum(cal["labelled"].values())
    ok(tot == 6 * w * h, f"every cell is in one of the three groups: {cal['labelled']} = {tot}")
cal = ld.calibrate_support([F("none")], w, h, 30.0, reader=lambda _k: np.zeros((120, 160), np.uint16))
ok(cal["gap"] is None and cal["r2"] == ld.SUPPORT_R2_MIN and cal["cells"] == 0 and cal["labelled"]["empty"] == w * h, "no dots in any frame: the smallest empty patch, and every cell is empty")
cal = ld.calibrate_support([F("bad"), F("f0")], w, h, 30.0, reader=lambda k: (_ for _ in ()).throw(OSError("gone")) if k == "bad" else np.zeros((120, 160), np.uint16))
ok(cal["frames"] == 1, "a depth image that cannot be read is skipped")
fr, reader = frames_with_spacing(4, n=10)
c1 = ld.calibrate_support(fr, w, h, 30.0, reader=reader, workers=1)
c4 = ld.calibrate_support(fr, w, h, 30.0, reader=reader, workers=4)
ok(c1 == c4, "the radii are the same with one reading thread or four")
cs = ld.calibrate_support(fr, w, h, 30.0, reader=reader, max_frames=3)
ok(cs["frames"] == 3, "at most max_frames frames are looked at (evenly spaced)")
ok(ld.clean_support(c1) == {"r1": c1["r1"], "r2": c1["r2"], "threshold": 0.5}, "what calibrate_support gives is a setting that clean_support keeps as it is")

print("--- the map with blank cells")
depth = np.full((4, 5), 7.0, np.float32)
prob = np.full((4, 5), 0.9)
prob[1, 2] = 0.2
prob[3, 4] = 0.5
bm = ld.blank_map(depth, prob, 0.5)
ok(bm.dtype == np.float32 and np.isnan(bm[1, 2]) and not np.isnan(bm[3, 4]) and int(np.isnan(bm).sum()) == 1, "a cell below the threshold is NaN, one exactly at it is answered")
ok(int(np.isnan(ld.blank_map(depth, prob, 0.95)).sum()) == 20 and not np.isnan(ld.blank_map(depth, prob, 0.1)).any(), "a higher threshold blanks more, a lower one less")
ok((depth == 7.0).all(), "the depth map that was given is not changed")

print("--- the scores")
true = np.array([2.0, 4.0, 8.0, 16.0, 30.0, 12.0])
pred = np.array([2.0, 4.4, 8.0, 8.0, 30.0, 12.0])
db = np.array([False, False, False, True, True, False])          # the 4th and 5th dots fall in blank cells
sc = ld.support_scores(pred, true, db, (100, 90, 40, 4), 30.0)
ok(sc["dots"] == 6 and sc["blanked"] == 2 and abs(sc["blanked_share"] - 2 / 6) < 1e-12, "two of the six dots fall in blank cells")
ok(sc["kept"]["n"] == 4 and sc["all"]["n"] == 6, "the error at the answered dots is worked out at the four that were answered; 'all' keeps every dot, as every other score of a run")
rel_kept = np.array([0.0, 0.4 / 4, 0.0, 0.0])
ok(abs(sc["kept"]["median_rel"] - float(np.median(rel_kept))) < 1e-12 and abs(sc["kept"]["mae_m"] - 0.1) < 1e-12, f"median error {sc['kept']['median_rel']:.4f} and mean {sc['kept']['mae_m']:.3f} m at those four")
rel_all = np.array([0.0, 0.1, 0.0, 0.5, 0.0, 0.0])
ok(abs(sc["all"]["median_rel"] - float(np.median(rel_all))) < 1e-12, "and at all six")
ok(sc["empty_cells"] == 100 and abs(sc["empty_blanked_share"] - 0.9) < 1e-12 and sc["supported_cells"] == 40 and abs(sc["supported_blanked_share"] - 0.1) < 1e-12, "90 of 100 empty cells blank, 4 of 40 supported cells blank")
z = ld.support_scores(np.zeros(0), np.zeros(0), np.zeros(0, bool), (0, 0, 0, 0), 30.0)
ok(z["dots"] == 0 and z["blanked_share"] is None and z["empty_blanked_share"] is None and z["supported_blanked_share"] is None, "nothing to score: no shares, and no division by zero")
nanp = ld.support_scores(np.array([np.nan, 3.0]), np.array([3.0, 3.0]), np.array([False, False]), (0, 0, 0, 0), 30.0)
ok(nanp["kept"]["n"] == 1, "a dot with no answer in the map is not scored")

print("--- the words")
lines = ld.support_text(None)
ok(len(lines) == 1 and "does not say" in lines[0] and "insufficient LiDAR support" in lines[0], f"switched off: one line that says the network answers a distance everywhere ({lines[0][:60]}...)")
cal = {"r1": 1, "r2": 5, "threshold": 0.5, "gap": 3.0, "frames": 12, "cells": 900, "labelled": {"supported": 400, "empty": 500, "between": 100}}
lines = ld.support_text(ld.clean_support(cal), cal)
txt = " ".join(lines)
ok("insufficient LiDAR support" in txt and "50 %" in txt and "no dot within 5 cells" in txt and "not \"far\"" in txt and "40 % supported, 50 % empty, 10 % in between" in txt, f"switched on: what it is, the radii and the shares ({len(lines)} lines)")
lines = ld.support_scores_text(sc)
txt = " ".join(lines)
ok("33.3 % of the 6" in txt and "error at the 4" in txt and "90 % of the 100 empty" in txt and "10 % of the 40 supported" in txt, f"the scores in words: {lines[0][:90]}")
ok(ld.support_scores_text(None) == [] and ld.support_scores_text(z) == [], "no scores, no lines")
ok("\\n" not in "".join(ld.support_text(ld.clean_support({}))), "(no stray escapes)")

print("--- speed")
bigg = rng.random((240, 320)) < 0.05
t0 = time.time()
for _ in range(50):
    ld.support_labels(bigg, 1, 5)
per_labels = (time.time() - t0) / 50 * 1000
t0 = time.time()
for _ in range(20):
    ld.dot_gaps(bigg)
per_gaps = (time.time() - t0) / 20 * 1000
ok(per_labels < 15 and per_gaps < 15, f"the answer key of a 320 x 240 picture takes {per_labels:.2f} ms and the gaps of its dots {per_gaps:.2f} ms")

print("\n" + ("ALL OK" if not FAILS else f"{len(FAILS)} FAILED:\n  " + "\n  ".join(FAILS)))
sys.exit(1 if FAILS else 0)
