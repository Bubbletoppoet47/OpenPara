import faulthandler; faulthandler.dump_traceback_later(200, exit=True)
"""lidar_eval.py: the LiDAR network, plain interpolation and the geo models judged box by box against confirmed distances (numpy and Pillow; no PyTorch).

Data made up so every answer can be worked out by hand.  Six 64 x 48 frames of one recording, a LiDAR dot every 4 pixels (u = 0, 4 .. 60, v = 0, 4 .. 44) at 10 m except inside the
box of the frame, where the dots are at the box's own distance.  Three frames hold one confirmed box each (5 m a person, 10 m a person, 20 m a car); one frame holds two boxes no one
confirmed a distance for (no pick, and a pick of 0); one frame is not annotated; one is on the training side.  A made-up network answers a constant per frame (5, 12 and 15 m),
and a made-up pinhole geo model d = 1500 / (10 x the box's height in pixels) (the 64 x 48 picture is letterboxed to 640, scale 10) answers 6.25, 12.5 and 25 m for the heights 24, 12 and 6 pixels.
python test_lidar_eval.py"""
import json
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ADD = os.path.join(HERE, "addons_src")
ANN = os.path.join(ADD, "annotator", "app")
sys.path.insert(0, os.path.join(ADD, "trainer"))
sys.path.insert(0, ANN)
import numpy as np
from PIL import Image

import annotator_core as ac
import distance_geo as dg
import lidar_data as ld
import lidar_eval as le

FAILS = []
TMP = tempfile.mkdtemp()


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def near(a, b, tol=1e-6):
    return a is not None and abs(a - b) <= tol


W, H = 64, 48
# (frame number, box in pixels x0, y0, x1, y1, class number, pick or "none")
BOXES = {0: [((24, 12, 40, 36), 0, 5.0)],                       # 16 x 24 pixels, a person at 5 m
         1: [((20, 18, 44, 30), 0, 10.0)],                      # 24 x 12 pixels, a person at 10 m
         2: [((28, 21, 36, 27), 1, 20.0)],                      # 8 x 6 pixels, a car at 20 m
         3: [((4, 4, 16, 16), 0, None), ((40, 4, 52, 16), 0, 0.0)]}


def make_project():
    folder = os.path.join(TMP, "raw", "ra")
    os.makedirs(os.path.join(folder, "images"))
    os.makedirs(os.path.join(folder, "depth"))
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(6):
        Image.fromarray(np.full((H, W, 3), 80 + k, np.uint8)).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=95)
        depth = np.zeros((H, W), np.uint16)
        depth[0:H:4, 0:W:4] = 10000
        for (x0, y0, x1, y1), _c, d in BOXES.get(k, []):
            inside = np.zeros((H, W), bool)
            inside[y0:y1 + 1, x0:x1 + 1] = True
            m = (depth > 0) & inside
            depth[m] = int(round(1000 * (d or 10.0)))
        Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,{int((depth > 0).sum())},{int((depth > 0).sum())},1.0")
    open(os.path.join(folder, "index.csv"), "w").write("\n".join(lines) + "\n")
    json.dump({"image_size": [W, H], "camera_matrix": [[60.0, 0, W / 2], [0, 60.0, H / 2], [0, 0, 1]], "distortion": [0, 0, 0, 0, 0]}, open(os.path.join(folder, "meta.json"), "w"))
    root = os.path.join(TMP, "p.annotator")
    os.makedirs(root)
    P = ac.Project(root)
    P.add_class("person")
    P.add_class("car")
    P.import_gimble_session(folder)
    frames = ld.frames_of(P)
    assert len(frames) == 6 and [f.index for f in frames] == [0, 1, 2, 3, 4, 5], [f.index for f in frames]
    for k, boxes in BOXES.items():
        f = frames[k]
        nb = [(c, ((x0 + x1) / 2) / W, ((y0 + y1) / 2) / H, (x1 - x0) / W, (y1 - y0) / H) for (x0, y0, x1, y1), c, _d in boxes]
        picks = [None if d is None else {"distance_m": d, "u": int((b[0] + b[2]) / 2), "v": int((b[1] + b[3]) / 2)} for (b, _c, d) in boxes]
        P.set_boxes(f.id, nb, distances=picks)
    f5 = frames[5]                                               # annotated too, but on the training side
    P.set_boxes(f5.id, [(0, 0.5, 0.5, 0.25, 0.5)], distances=[{"distance_m": 7.0, "u": 32, "v": 24}])
    return P, ld.frames_of(P)


P, frames = make_project()
assign = {f.id: ("train" if f.index == 5 else "val") for f in frames}
ok(frames[4].annotated is False and all(f.annotated for i, f in enumerate(frames) if i != 4), "the frames are 0 to 3 and 5 annotated, 4 not")

# ---------------------------------------------------------------- the boxes with a confirmed distance
rows = le.box_rows(P, frames, assign)
ok([(r["frame"], r["k"], r["cls"], r["truth"]) for r in rows] == [(frames[0].id, 0, "person", 5.0), (frames[1].id, 0, "person", 10.0), (frames[2].id, 0, "car", 20.0)],
   "the held-out boxes with a confirmed distance are the three, in order of frame (no pick, a pick of 0, an unannotated frame and a training frame leave none): " + str([(r['frame'][-8:], r['truth']) for r in rows]))
r0 = rows[0]
ok(near(r0["cx"], 0.5) and near(r0["cy"], 0.5) and near(r0["w"], 0.25) and near(r0["h"], 0.5) and r0["u"] == 32 and r0["v"] == 24, "a row holds the box as 0 to 1 fractions and where the pick was made")
ok([r["truth"] for r in le.box_rows(P, frames, assign, side="train")] == [7.0], "the other side gives the one box of the training frame")
ok(le.box_rows(P, frames, {}) == [], "frames with no side give no boxes")
ok(le.xyxy_of(r0, W, H) == (24.0, 12.0, 40.0, 36.0) and le.middle_of((24, 12, 40, 36)) == (28.0, 18.0, 36.0, 30.0), "the box in pixels, and its middle half (half the width and the height)")

# ---------------------------------------------------------------- the answer from a map
m = np.full((12, 16), 99.0)                                     # cells of 4 x 4 pixels: the box 24..40 x 12..36 covers columns 6..9 and rows 3..8
m[4:8, 7:9] = 5.0                                               # the middle half 28..36 x 18..30 is columns 7..8, rows 4..7 (4.5 rounds out to 4, 7.5 to 8)
ok(le.answer_from_map(m, r0, W, H) == 5.0, "the answer is the median over the cells of the middle half only: the whole box (24 cells, 16 of them at 99) would say 99")
m2 = np.full((12, 16), 10.0)
m2[4:8, 7:9] = [[1, 2], [3, 4], [5, 6], [7, 8]]
ok(le.answer_from_map(m2, r0, W, H) == 4.5, "the median of the eight cells 1 .. 8 is 4.5")
tiny = dict(r0, cx=0.1, cy=0.1, w=1 / W, h=1 / H)
ok(le.answer_from_map(m2, tiny, W, H) == 10.0, "a box smaller than a cell still has one cell")
corner = dict(r0, cx=1.0, cy=1.0, w=0.1, h=0.1)
ok(le.answer_from_map(m2, corner, W, H) == 10.0, "a box on the edge of the picture is cut at the edge of the map")
mn = m2.copy()
mn[4:8, 7:9] = np.nan
ok(math.isnan(le.answer_from_map(mn, r0, W, H)), "a middle with nothing finite in it answers NaN")
mn[4, 7] = 3.0
ok(le.answer_from_map(mn, r0, W, H) == 3.0, "and one finite cell is enough")
big = np.full((24, 32), 6.0)
ok(le.answer_from_map(big, r0, W, H) == 6.0, "a map at another size works the same")

# ---------------------------------------------------------------- the answer from the dots around the box
u, v, z = ld.dots_of(ld.read_depth_mm(frames[0].depth))
inside = (u >= 24) & (u <= 40) & (v >= 12) & (v <= 36)
ok(inside.sum() == 5 * 7 and set(np.round(z[inside], 3)) == {5.0} and set(np.round(z[~inside], 3)) == {10.0}, "the made-up frame: 35 dots inside the box at 5 m, all the others at 10 m")
a = le.answer_from_dots(u, v, z, r0, W, H)
ok(near(a, 10.0), f"interpolation from the dots outside the box says 10 m, the 5 m dots inside it are never used ({a})")
ok(math.isnan(le.answer_from_dots(u[~inside][:2], v[~inside][:2], z[~inside][:2], r0, W, H)), "fewer than three dots outside the box: NaN")
ok(math.isnan(le.answer_from_dots(u[inside], v[inside], z[inside], r0, W, H)), "dots only inside the box: NaN")
ok(math.isnan(le.answer_from_dots(np.array([]), np.array([]), np.array([]), r0, W, H)), "no dots at all: NaN")
zz = z.copy()
zz[~inside & (u < 24)] = 8.0                                    # the dots left of the box at 8 m, the others at 10 m: the answer is between the two
b = le.answer_from_dots(u, v, zz, r0, W, H)
ok(8.0 < b < 10.0, f"dots at 8 m on one side and 10 m on the other give something in between ({b:.3f})")

# ---------------------------------------------------------------- the judgement
nets = {frames[0].id: 5.0, frames[1].id: 12.0, frames[2].id: 15.0}
net_map = lambda f: np.full((12, 16), nets[f.id])               # noqa: E731
pin = os.path.join(TMP, "pinhole.opdm")
json.dump({"format": dg.FORMAT, "family": "pinhole", "id": "pin", "imgsz": 640, "nc": 1, "names": ["person"], "params": {"k": [1500.0]}}, open(pin, "w"))
boost = os.path.join(TMP, "boost.opdm")
json.dump({"format": dg.FORMAT, "family": "boosting", "id": "bst", "imgsz": 640, "nc": 1, "names": ["person"], "pickled": True, "params": {"blob": "AAAA"}}, open(boost, "w"))
junk = os.path.join(TMP, "junk.opdm")
open(junk, "w").write("{not json")
held = [f for f in frames if assign[f.id] == "val"]
res = le.evaluate(rows, held, 30.0, geo_paths=[pin, boost, junk], net_map=net_map, lib_dir=ANN)
ok(res["n_boxes"] == 3 and res["n_frames"] == 3 and res["range_m"] == 30.0, "three boxes in three frames")
ok([m["name"] for m in res["methods"]] == ["LiDAR network", "dots around the box", "pinhole"] and [m["kind"] for m in res["methods"]] == ["network", "interpolation", "geo"], "the methods: the network, the dots around the box, then each geo model that could be read")
by = {m["name"]: m for m in res["methods"]}
n = by["LiDAR network"]["scores"]
ok(by["LiDAR network"]["n"] == 3 and near(n["median_rel"], 0.20) and near(n["within_10"], 1 / 3) and near(n["within_20"], 2 / 3) and near(n["mae_m"], 7 / 3),
   f"network: answers 5, 12, 15 at 5, 10, 20 m: errors 0, 20 and 25 %: median 20 %, a third within 10 %, two thirds within 20 %, mean 7/3 m ({n['median_rel']:.3f}, {n['within_20']:.3f}, {n['mae_m']:.3f})")
nb = {b["name"]: b for b in n["bins"]}
ok(nb["5-10 m"]["n"] == 1 and near(nb["5-10 m"]["median_rel"], 0.0) and nb["10-20 m"]["n"] == 1 and near(nb["10-20 m"]["median_rel"], 0.2) and nb["20-30 m"]["n"] == 1 and near(nb["20-30 m"]["median_rel"], 0.25)
   and nb["0-2 m"]["n"] == 0 and nb["30 m or more"]["n"] == 0, "by range: each box in the range of its own distance")
a = by["dots around the box"]["scores"]
ok(by["dots around the box"]["n"] == 3 and near(a["median_rel"], 0.5, 1e-6) and near(a["within_10"], 1 / 3) and near(a["within_20"], 1 / 3) and near(a["mae_m"], 5.0, 1e-6),
   f"dots around the box: always 10 m: errors 100, 0 and 50 %: median 50 %, one box in three within 20 %, mean 5 m ({a['median_rel']:.3f}, {a['mae_m']:.3f})")
g = by["pinhole"]
ok(g["n"] == 2 and near(g["scores"]["median_rel"], 0.25) and g["scores"]["within_20"] == 0.0 and near(g["scores"]["mae_m"], (1.25 + 2.5) / 2),
   f"the geo model answers 6.25 and 12.5 m for the two persons (25 % off each) and nothing for the car, a class it does not know: n 2, median 25 %, mean 1.875 m ({g['n']}, {g['scores']['mae_m']:.3f})")
ok(len(res["notes"]) == 2 and any(t.startswith("boost: not opened, the file holds a pickle") for t in res["notes"]) and any(t.startswith("junk: could not be read") for t in res["notes"]),
   "a file with a pickle is not opened and a file that cannot be read is left out, each with its reason: " + str(res["notes"]))
bb = res["by_box"]
ok(len(bb) == 3 and bb[0]["truth"] == 5.0 and bb[0]["LiDAR network"] == 5.0 and near(bb[0]["dots around the box"], 10.0, 1e-3) and bb[0]["pinhole"] == 6.25 and bb[2]["pinhole"] is None and bb[2]["cls"] == "car",
   "each box has its answers (None where there was none)")
json.dumps(res)                                                                       # (plain data: it goes into result.json)

lines = le.boxes_text(res)
text = "\n".join(lines)
ok(lines[0].startswith("Box by box: 3 held-out boxes with a confirmed distance, in 3 frames (each way of guessing answers the middle half of the box; distances and answers are held to 30 m):"), lines[0])
ok(any(l.startswith("  LiDAR network") and "3 boxes: median error 20.0 %" in l and "33 % within 10 %" in l and "67 % within 20 %" in l for l in lines), "the table row of the network")
ok(any(l.startswith("  pinhole") and "2 boxes: median error 25.0 %" in l for l in lines) and "  LiDAR network by range:" in lines and "10-20 m" in text, "the row of the geo model and the errors by range")
ok("may have been trained on some of these boxes" in text and "boost: not opened" in text, "the caveat about the geo models' own split and the notes are in the text")
v = le.box_verdict(res)
ok(v == ["the network, given only the picture: 20.0 %; dots around the box: 50.0 %  ->  the network is better", "the network, given only the picture: 20.0 %; pinhole: 25.0 %  ->  the network is better"], "one line for each other way of guessing: " + str(v))
worse = {"methods": [{"name": "LiDAR network", "kind": "network", "n": 2, "scores": {"n": 2, "median_rel": 0.3}}, {"name": "pinhole", "kind": "geo", "n": 2, "scores": {"n": 2, "median_rel": 0.1}},
                     {"name": "empty", "kind": "geo", "n": 0, "scores": {"n": 0}}]}
ok(le.box_verdict(worse) == ["the network, given only the picture: 30.0 %; pinhole: 10.0 %  ->  the network is not better"], "a model that answered no box is not compared, and a network that is worse says so")
ok(le.box_verdict(None) == [] and le.box_verdict({"methods": [{"name": "dots around the box", "kind": "interpolation", "n": 1, "scores": {"n": 1, "median_rel": 0.1}}]}) == [], "no network, no verdict")

# ---------------------------------------------------------------- without a network, without boxes
res2 = le.evaluate(rows, held, 30.0, geo_paths=[pin], net_map=None, lib_dir=ANN)
ok([m["name"] for m in res2["methods"]] == ["dots around the box", "pinhole"] and res2["methods"][0]["scores"]["n"] == 3, "the plain-interpolation size has no network row")
ok(not le.box_verdict(res2) and not any("LiDAR network" in t for t in le.boxes_text(res2)), "and no verdict")
res3 = le.evaluate([], held, 30.0, geo_paths=[pin], net_map=net_map, lib_dir=ANN)
ok(res3["n_boxes"] == 0 and le.boxes_text(res3)[0].startswith("No held-out box has a confirmed distance") and le.boxes_text(None)[0].startswith("No held-out box"), "no boxes: it says so in words and does not fail")
res4 = le.evaluate(rows, [f for f in held if f.id != frames[0].id], 30.0, net_map=net_map)
ok(res4["n_boxes"] == 2 and len(res4["by_box"]) == 2, "a box whose frame is not among the frames judged is left out")
res5 = le.evaluate(rows, held, 30.0, geo_paths=[os.path.join(TMP, "nothing.opdm")], net_map=lambda f: None, lib_dir=ANN)
by_name = {m["name"]: m for m in res5["methods"]}
ok(by_name["LiDAR network"]["n"] == 0 and by_name["dots around the box"]["n"] == 3 and any(t.startswith("nothing: could not be read") for t in res5["notes"]),
   "a network with no map for a frame answers no box and does not stop the others, and a missing file is a note")
res6 = le.evaluate(rows, held, 30.0, geo_paths=[pin])                                  # (no lib_dir: the Annotator's reader is already imported here)
ok(len(res6["methods"]) == 2, "the geo reader is found when it is already on the path")
cnt = [0]


def counting(f):
    cnt[0] += 1
    return net_map(f)


le.evaluate(rows + rows, held, 30.0, net_map=counting)
ok(cnt[0] == 3, "the network is asked once for each frame, not once for each box")

ok(not FAILS, "all of it" if not FAILS else f"{len(FAILS)} failed: {FAILS}")
print("lidar eval ok" if not FAILS else "lidar eval FAILED")
sys.exit(1 if FAILS else 0)
