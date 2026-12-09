import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
"""The maps of where in the picture the LiDAR network is wrong (lidar_maps; NumPy and Pillow only).

What it checks, with numbers worked out by hand (dots whose relative error is the same everywhere in a half of the picture, so each cell's answer is known before it is computed; the errors are kept off the 10 % and 20 % edges of 'within' because the job's float32 could tip a dot over):
  * the grid: the cell of a dot (the edges of the picture land in the last cell), the median, mean, bias, within 10 and within 20 of every cell, the dot count of every cell, a cell with too few
    dots (or none) holding NaN for everything but its count, the gap to the training error (NaN where either side has too few dots), the summary's worst cells
  * the pictures: the size of every map, the colour of a cell equal to the scale's colour for its value, the same value in two different runs giving the same colour (the scales are fixed), a cell
    with too few dots grey, the count map's busiest cell at the dark end, text still drawn when the font cannot place it by anchor, the sheet of several maps with a missing run
  * the files: maps.csv (one line per cell and side, percentages, an empty value for a cell with too few dots), maps.npz read back into the same arrays with the grid and scales in its meta, the raw
    dots only when asked (and read back with the ids of the frames), no gap map and no training lines when there are no training dots, nothing written when there are no held-out dots,
    examples.png and examples.json when pictures are given
python test_lidar_maps.py"""
import csv
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
sys.path.insert(0, os.path.join(ADD, "trainer"))
import numpy as np
from PIL import Image

import lidar_diag as dg
import lidar_maps as lm

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


TMP = tempfile.mkdtemp(prefix="opara_maps_")
GW, GH = lm.GRID_W, lm.GRID_H


def dots(n, rel_top, rel_bottom, seed, hole=True, frames=7):
    """n dots at random places; the top half of the picture (fv < 0.5) is answered rel_top too far, the bottom half rel_bottom (negative: too near).  With `hole`, the top left cell holds only 10 dots."""
    r = np.random.default_rng(seed)
    fu, fv = r.random(n), r.random(n)
    if hole:
        inside = (fu < 1 / GW) & (fv < 1 / GH)
        keep = np.flatnonzero(~inside)
        fu, fv = fu[keep], fv[keep]
        fu = np.r_[fu, r.random(10) / GW]
        fv = np.r_[fv, r.random(10) / GH]
    m = len(fu)
    true = r.uniform(2.0, 20.0, m)
    pred = true * (1 + np.where(fv < 0.5, rel_top, rel_bottom))
    return {"frame": r.integers(0, frames, m).astype(np.int32), "cell": np.zeros(m, np.int32), "fu": fu.astype(np.float32), "fv": fv.astype(np.float32), "true": true.astype(np.float32),
            "pred": pred.astype(np.float32), "level": np.full(m, -1, np.int8), "capped": 0, "cap": 20000}


held = dots(40000, 0.08, -0.15, 1)
train = dots(20000, 0.08, -0.10, 2)
H, T = dg.prep(held, 30.0), dg.prep(train, 30.0)
hs, ts = lm.grid_stats(H), lm.grid_stats(T)

# ---------------------------------------------------------------- the grid
ok(lm.cell_index([0.0, 0.999, 1.0, 0.5], [0.0, 0.999, 1.0, 0.5]).tolist() == [0, GH * GW - 1, GH * GW - 1, 6 * GW + 8], "a dot's cell: the corners, the far edge held in the last cell, the middle")
ok(hs["median"].shape == (GH, GW) and hs["n"].shape == (GH, GW), f"every statistic is a {GH} x {GW} grid")
ok(int(hs["n"].sum()) == len(H["rel"]), f"the dot counts add up to the {len(H['rel']):,} dots")
ok(hs["n"][0, 0] == 10 and np.isnan(hs["median"][0, 0]) and np.isnan(hs["bias"][0, 0]) and np.isnan(hs["within_20"][0, 0]), "a cell with 10 dots (fewer than 30) has its count and nothing else")
top, bottom = np.ones((GH, GW), bool), np.ones((GH, GW), bool)
top[GH // 2:, :] = False
bottom[:GH // 2, :] = False
top_ok = top & np.isfinite(hs["median"])
ok(np.allclose(hs["median"][top_ok], 0.08, atol=1e-6) and np.allclose(hs["median"][bottom], 0.15, atol=1e-6), "the median error is 8 % in the top half and 15 % in the bottom half, cell by cell")
ok(np.allclose(hs["mean"][bottom], 0.15, atol=1e-6) and np.allclose(hs["bias"][top_ok], 0.08, atol=1e-6) and np.allclose(hs["bias"][bottom], -0.15, atol=1e-6), "the mean error is the same, the bias +8 % (too far) above and -15 % (too near) below")
ok(np.allclose(hs["within_10"][top_ok], 1.0) and np.allclose(hs["within_10"][bottom], 0.0) and np.allclose(hs["within_20"][bottom], 1.0), "within 10 %: all of the top and none of the bottom; within 20 %: all of the bottom")
gap = lm.gap_of(hs, ts)
ok(np.allclose(gap[top_ok & np.isfinite(ts["median"])], 0.0, atol=1e-6) and np.allclose(gap[bottom], 0.05, atol=1e-6), "the gap to the training error: 0 in the top half, 5 points in the bottom half (15 % held out against 10 % trained)")
ok(np.isnan(gap[0, 0]), "no gap where a side has too few dots")
ok(lm.gap_of(hs, None) is None, "no gap when there are no training dots")
sm = lm.summary(hs, ts)
ok(sm["cells"] == GH * GW and sm["trusted_cells"] == GH * GW - 1 and sm["dots"] == int(hs["n"].sum()) and sm["dots_in_trusted_cells"] == sm["dots"] - 10, "the summary counts the cells and the dots in the trusted cells")
ok(len(sm["worst_cells"]) == 3 and all(w["median_error"] > 0.149 and w["row"] > GH // 2 for w in sm["worst_cells"]) and abs(sm["largest_gap"] - 0.05) < 1e-3, "the worst three cells are in the bottom half at 15 %, the largest gap is 5 points")
empty = lm.grid_stats(None)
ok(int(empty["n"].sum()) == 0 and np.isnan(empty["median"]).all(), "no dots at all: every cell empty")
one = {"fu": np.array([0.99]), "fv": np.array([0.99]), "rel": np.array([0.3]), "sgn": np.array([0.3])}
ok(lm.grid_stats(one, min_dots=1)["median"][GH - 1, GW - 1] == 0.3 and lm.grid_stats(one)["n"][GH - 1, GW - 1] == 1, "one dot in the last cell: counted, and a value only when min_dots allows")

# ---------------------------------------------------------------- the pictures
C = lm.CELL_PX
LEFT, TOP = 64, 74


def pixel(img, r, c):
    return img.getpixel((LEFT + c * C + 3, TOP + r * C + 3))


err_img = lm.render_map(hs["median"], "error", "title", "sub", "foot")
ok(err_img.size == (LEFT + GW * C + 28, TOP + GH * C + 30 + 14 + 34 + 17 * 3 + 12) or err_img.size[0] == LEFT + GW * C + 28, f"the error map is {err_img.size[0]} pixels wide: the cells at {C} pixels")
want = tuple(int(x) for x in lm.ramp(lm.ERR_STOPS, 0.08 / lm.ERR_MAX))
ok(pixel(err_img, 2, 5) == want, f"a cell of 8 % is the scale's colour for 8 % {want}")
want20 = tuple(int(x) for x in lm.ramp(lm.ERR_STOPS, 0.15 / lm.ERR_MAX))
ok(pixel(err_img, 9, 5) == want20 and want20 != want, "a cell of 15 % is the scale's colour for 15 %, a different one")
ok(pixel(err_img, 0, 0) == lm.NO_DATA, "the cell with too few dots is grey")
other = dots(30000, 0.08, -0.15, 99)
other_img = lm.render_map(lm.grid_stats(dg.prep(other, 30.0))["median"], "error", "another run", "", "")
ok(pixel(other_img, 2, 5) == want and pixel(other_img, 9, 5) == want20, "the same errors in another run give the same colours: the scale is fixed, not stretched to the run")
worse = dots(30000, 0.50, -0.60, 7)
worse_img = lm.render_map(lm.grid_stats(dg.prep(worse, 30.0))["median"], "error", "a bad run", "", "")
ok(pixel(worse_img, 2, 5) == tuple(int(x) for x in lm.ramp(lm.ERR_STOPS, 1.0)) == pixel(worse_img, 9, 5), "an error of 50 % and of 60 % are both the darkest colour (40 % or more)")
bias_img = lm.render_map(hs["bias"], "bias", "bias")
ok(pixel(bias_img, 2, 5) == tuple(int(x) for x in lm.ramp(lm.BIAS_STOPS, (0.08 + lm.BIAS_MAX) / (2 * lm.BIAS_MAX))) and pixel(bias_img, 9, 5) == tuple(int(x) for x in lm.ramp(lm.BIAS_STOPS, (-0.15 + lm.BIAS_MAX) / (2 * lm.BIAS_MAX))), "the bias map: too far is on the orange side, too near on the blue side, at the scale's colours")
ok(pixel(bias_img, 2, 5)[0] > pixel(bias_img, 2, 5)[2] and pixel(bias_img, 9, 5)[2] > pixel(bias_img, 9, 5)[0], "orange (red above blue) for too far, blue for too near")
gap_img = lm.render_map(gap, "gap", "gap")
ok(pixel(gap_img, 9, 5) == tuple(int(x) for x in lm.ramp(lm.GAP_STOPS, 0.05 / lm.GAP_MAX)), "the gap map: 5 points at the scale's colour")
cnt = hs["n"].astype(np.float64)
cnt_img = lm.render_map(cnt, "count", "dots")
r_, c_ = np.unravel_index(np.argmax(cnt), cnt.shape)
ok(pixel(cnt_img, r_, c_) == tuple(int(x) for x in lm.ramp(lm.COUNT_STOPS, 1.0)), "the count map: the busiest cell is the dark end of its own scale")
ok(lm.spec_of("count", cnt)["hi"] == cnt.max(), "and that scale ends at the busiest cell")

from PIL import ImageFont  # a font that cannot place text by an anchor must not stop a map from being drawn
real_font = lm._font
lm._font = lambda size, bold=False: ImageFont.load_default_imagefont()
try:
    fallback = lm.render_map(hs["median"], "error", "title", "sub", "foot")
    ok(fallback.size[0] == err_img.size[0] and pixel(fallback, 2, 5) == want, "with a font that has no anchors the map is still drawn, in the same colours")
finally:
    lm._font = real_font

entries = [{"row": "Speck", "col": "1 / 2", "values": hs["median"]}, {"row": "Speck", "col": "10 / 22", "values": lm.grid_stats(dg.prep(worse, 30.0))["median"]},
           {"row": "Tiny", "col": "1 / 2", "values": hs["median"]}]
sheet = lm.render_sheet(entries, "a sweep", "one in N")
ok(sheet.size[0] >= 460 and sheet.size[1] > 2 * GH * 8, f"the sheet has a row for each size and a column for each pair ({sheet.size[0]} x {sheet.size[1]})")
label_w = max(70, 8 * 5)
x0, y0 = label_w, 56 + 34
ok(sheet.getpixel((x0 + 5 * 8 + 3, y0 + 2 * 8 + 3)) == want, "a map in the sheet has the colours of the single map: the same scale")
second = sheet.getpixel((x0 + (GW * 8 + 12) + 5 * 8 + 3, y0 + 2 * 8 + 3))
ok(second == tuple(int(x) for x in lm.ramp(lm.ERR_STOPS, 1.0)), "and a worse run is darker in the same sheet")
nx, ny = x0 + (GW * 8 + 12), y0 + (GH * 8 + 12) + 6
ok(sheet.getpixel((nx + 4, ny)) == lm.NO_DATA, "a pair that was not run is a grey box, not a blank")

foot = "columns: Train on / Score on (one in N pictures); rows: size and epochs; one colour scale"
one = lm.render_sheet(entries[:1], "sweep 1: where in the picture each run is wrong", foot)
from PIL import Image as _Im, ImageDraw as _ID
need = 70 + _ID.Draw(_Im.new("RGB", (1, 1))).textlength(foot, font=lm._font(12))
ok(one.size[0] >= need and one.size[0] >= 70 + 420, f"a sheet of one column is wide enough for its notes under the colour bar and for the scale's labels ({one.size[0]} px; the notes need {need:.0f})")

# ---------------------------------------------------------------- the files
out = os.path.join(TMP, "run1")
res = lm.write_all(out, held, train, 30.0, meta={"title": "Speck, test", "size": "s"}, frame_ids_held=[f"h{i}" for i in range(7)], frame_ids_train=[f"t{i}" for i in range(7)])
names = sorted(os.listdir(out))
ok(res["files"] == ["error_map.png", "bias_map.png", "gap_map.png", "count_map.png", "maps.csv", "maps.npz"] and names == sorted(res["files"]), f"a run writes {len(names)} files and says which: {', '.join(names)}")
ok(not any(n.startswith("dots_") for n in names), "the raw dots are not written unless asked for")
for n in names:
    if n.endswith(".png"):
        im = Image.open(os.path.join(out, n))
        ok(im.format == "PNG" and im.size[0] == 732, f"{n} opens as a PNG, 732 pixels wide")
rows = list(csv.reader(open(os.path.join(out, "maps.csv"), encoding="utf-8")))
ok(rows[0] == lm.CSV_HEAD and len(rows) == 1 + 2 * GH * GW, f"maps.csv: a header and {2 * GH * GW} lines (every cell, held out and training)")
by = {(r[0], int(r[1]), int(r[2])): r for r in rows[1:]}
cell00 = by[("held_out", 1, 1)]
ok(cell00[7] == "10" and cell00[8] == "" and cell00[10] == "", "the cell with 10 dots has its count and empty values, not zeros")
cell = by[("held_out", 12, 16)]
ok(abs(float(cell[8]) - 15.0) < 1e-3 and abs(float(cell[10]) + 15.0) < 1e-3 and float(cell[12]) == 100.0 and float(cell[11]) == 0.0, "a cell of the bottom right: 15 % error, -15 % bias, none within 10 %, all within 20 %")
ok(cell[3:7] == [f"{15 / 16:.5f}", "1.00000", f"{11 / 12:.5f}", "1.00000"], "and says where it is in the picture (fractions of the width and the height)")
tcell = by[("training", 12, 16)]
ok(abs(float(tcell[8]) - 10.0) < 1e-3, "the training side is in the same file: 10 % in that cell")
z = lm.read_npz(os.path.join(out, "maps.npz"))
ok(z is not None and np.allclose(z["held"]["median"], hs["median"], equal_nan=True) and np.array_equal(z["held"]["n"], hs["n"]), "maps.npz holds the same grids (fractions) and reads back")
ok(z["train"] is not None and np.allclose(z["gap"], gap, equal_nan=True) and z["held"]["median"].shape == (GH, GW), "with the training grids and the gap")
ok(z["meta"]["grid_w"] == GW and z["meta"]["err_max"] == lm.ERR_MAX and z["meta"]["title"] == "Speck, test" and z["meta"]["range_m"] == 30.0 and "fractions" in z["meta"]["units"], "and the grid, the scales, the range, the units and the settings in its meta")
ok(lm.read_npz(os.path.join(out, "nothing.npz")) is None, "an unreadable file is None, not an error")

out2 = os.path.join(TMP, "run2")
res2 = lm.write_all(out2, held, train, 30.0, raw=True, frame_ids_held=[f"h{i}" for i in range(7)], frame_ids_train=[f"t{i}" for i in range(7)])
ok("dots_heldout.npz" in res2["files"] and "dots_train.npz" in res2["files"], "asked to, a run also keeps every dot")
with np.load(os.path.join(out2, "dots_heldout.npz")) as zz:
    ok(zz["fu"].shape == held["fu"].shape and np.array_equal(zz["pred"], held["pred"]) and list(zz["frame_ids"]) == [f"h{i}" for i in range(7)] and "grid_w" in str(zz["meta"]), "the raw held-out dots are what was read, with the id of each frame and the settings")
dots2 = np.load(os.path.join(out2, "dots_heldout.npz"))
gx = lm.cell_index(dots2["fu"], dots2["fv"])
ok(np.array_equal(np.bincount(gx, minlength=GH * GW).reshape(GH, GW), hs["n"]), "and the maps can be made again from them: the same counts in every cell")

out3 = os.path.join(TMP, "run3")
res3 = lm.write_all(out3, held, None, 30.0)
rows3 = list(csv.reader(open(os.path.join(out3, "maps.csv"), encoding="utf-8")))
ok("gap_map.png" not in res3["files"] and len(rows3) == 1 + GH * GW and not any(r[0] == "training" for r in rows3), "with no training dots: no gap map, and only held-out lines in the file")
ok(lm.read_npz(os.path.join(out3, "maps.npz"))["train"] is None and lm.read_npz(os.path.join(out3, "maps.npz"))["gap"] is None, "and no training or gap arrays in maps.npz")

out4 = os.path.join(TMP, "run4")
res4 = lm.write_all(out4, None, train, 30.0)
ok(res4["files"] == [] and res4["summary"] is None and "no held-out dots" in res4["notes"][0] and os.listdir(out4) == [], "with no held-out dots nothing is written, and the note says why")
res4b = lm.write_all(out4, {"true": np.zeros(0), "pred": np.zeros(0)}, None, 30.0)
ok(res4b["files"] == [], "an empty set of dots is the same")

# the examples
rng = np.random.default_rng(5)
items = []
for k in range(lm.EXAMPLES):
    n = 80
    items.append({"id": f"pic{k}", "session": "rec1", "photo": Image.fromarray((rng.random((48, 64, 3)) * 255).astype(np.uint8)), "dots": (rng.random(n), rng.random(n), rng.random(n) * 0.5),
                  "depth": rng.uniform(1, 25, (12, 16)), "median": 0.1 + k / 100})
items[1]["depth"] = None
out5 = os.path.join(TMP, "run5")
res5 = lm.write_all(out5, held, train, 30.0, examples=items)
ex = Image.open(os.path.join(out5, "examples.png"))
ok("examples.png" in res5["files"] and ex.size[0] == 12 + 3 * (288 + 12) and ex.size[1] == 46 + lm.EXAMPLES * (216 + 22 + 12) + 74, f"examples.png: three pictures wide, {lm.EXAMPLES} rows ({ex.size[0]} x {ex.size[1]})")
ok(ex.getpixel((12 + 2 * (288 + 12) + 5, 46 + 1 * 250 + 22 + 5)) == lm.NO_DATA, "a picture with no depth map shows a grey box in its place")
exj = json.load(open(os.path.join(out5, "examples.json"), encoding="utf-8"))
ok([e["id"] for e in exj] == [f"pic{k}" for k in range(lm.EXAMPLES)] and abs(exj[2]["median_error"] - 0.12) < 1e-9, "examples.json names the pictures, in order, with their median error")
res6 = lm.write_all(os.path.join(TMP, "run6"), held, train, 30.0, examples=[{"id": "x", "photo": "not a picture", "dots": ([], [], []), "depth": None}])
ok("examples.png" not in res6["files"] and any("examples.png could not be made" in n for n in res6["notes"]) and "error_map.png" in res6["files"], "pictures that cannot be drawn do not stop the maps; the note says so")

shutil.rmtree(TMP, ignore_errors=True)
print("FAILED: " + "; ".join(FAILS) if FAILS else "lidar maps: all passed")
sys.exit(1 if FAILS else 0)
