import faulthandler; faulthandler.dump_traceback_later(100, exit=True)
"""lidar_view.py: what a depth map looks like (numpy and Pillow; no Qt, no PyTorch).  The colour of a distance (a ramp of four palette colours, even in the logarithm of the distance from
0.3 m to the range, lightness only going down, grey for no answer), the marks of the legend, a heat map laid over a picture, the map plain interpolation makes of a frame's dots, the
dot nearest to a place, and the words for a place.  Worked out by hand.   python test_lidar_view.py"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ADD = os.path.join(HERE, "addons_src")
sys.path.insert(0, os.path.join(ADD, "trainer"))
import numpy as np

import lidar_view as lv

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def near(a, b, tol=1e-9):
    return abs(a - b) <= tol


# ---------------------------------------------------------------- the position on the ramp
ok(near(float(lv.t_of(0.3, 30)), 0.0) and near(float(lv.t_of(30, 30)), 1.0), "the nearest answer (0.3 m) is at 0 and the range is at 1")
ok(near(float(lv.t_of(3.0, 30)), 0.5), "3 m is half way between 0.3 m and 30 m: the steps are even in the logarithm (a factor of 10 each way)")
ok(near(float(lv.t_of(1.0, 10)) , math.log(1 / 0.3) / math.log(10 / 0.3)), "another range: ln(d / 0.3 m) / ln(range / 0.3 m)")
ok(float(lv.t_of(0.05, 30)) == 0.0 and float(lv.t_of(500, 30)) == 1.0 and near(float(lv.t_of(30, 30)), float(lv.t_of(31, 30))), "nearer than the nearest answer and farther than the range are held at the two ends")
t = lv.t_of(np.array([1.0, np.nan, 10.0]), 30)
ok(np.isnan(t[1]) and not np.isnan(t[0]) and t[0] < t[2], "NaN stays NaN and the order of distances is kept")

# ---------------------------------------------------------------- the colours
ok(tuple(lv.ramp_at(0.0)) == (218, 190, 143) and tuple(lv.ramp_at(1.0)) == (16, 32, 77), "the ramp starts at sand (#dabe8f) and ends at navy (#10204d)")
ok(tuple(lv.ramp_at(1 / 3)) == (14, 148, 136) and tuple(lv.ramp_at(2 / 3)) == (45, 96, 196), "a third and two thirds are the other two colours (teal #0e9488 and blue #2d60c4)")
ok(tuple(lv.ramp_at(1 / 6)) == (116, 169, 140), "half way between the first two is the mean of the two: (116, 169, 139.5), the half rounded to the even 140")
ok(tuple(lv.ramp_at(float("nan"))) == (128, 138, 156) and tuple(lv.ramp_at(-3)) == (218, 190, 143) and tuple(lv.ramp_at(9)) == (16, 32, 77), "no answer is the grey (#808a9c); outside 0 to 1 is held at the ends")
strip = lv.ramp_at(np.linspace(0, 1, 200)).astype(float)
luma = strip @ np.array([0.299, 0.587, 0.114])
stops = np.array([lv._rgb(h) for h in lv.RAMP]) @ np.array([0.299, 0.587, 0.114])
ok(bool((np.diff(stops) < -10).all()) and bool((np.diff(luma[::20]) < 0).all()) and bool((np.diff(luma) < 1.0).all()) and luma[0] > 150 and luma[-1] < 40,
   f"the lightness only goes down, from {luma[0]:.0f} to {luma[-1]:.0f} (the four colours are each darker than the one before by more than 10, steps of a tenth are all darker; whole numbers of colour only add noise under 1)")
m = np.array([[0.3, 3.0], [30.0, np.nan]])
c = lv.colorize(m, 30)
ok(c.shape == (2, 2, 3) and c.dtype == np.uint8 and tuple(c[0, 0]) == (218, 190, 143) and tuple(c[1, 0]) == (16, 32, 77) and tuple(c[1, 1]) == (128, 138, 156), "a map becomes a picture: the nearest sand, the range navy, a cell with no answer grey")
ok(tuple(c[0, 1]) == tuple(lv.ramp_at(0.5)), "3 m of a 30 m range is the colour at 0.5")
ok(lv.legend_strip(30, 100).shape == (1, 100, 3) and tuple(lv.legend_strip(30, 100)[0, 0]) == (218, 190, 143) and tuple(lv.legend_strip(30, 100)[0, -1]) == (16, 32, 77), "the legend bar goes from the near colour to the far colour")

# ---------------------------------------------------------------- the legend marks
tk = lv.ticks(30)
ok([lab for _t, lab in tk] == ["0.5 m", "1 m", "2 m", "3 m", "5 m", "7 m", "10 m", "15 m", "30 m or more"], "the marks for 30 m: the nice distances that are not crowded (20 m is too near 15 m), then the range: " + str([lab for _t, lab in tk]))
ok(all(b[0] - a[0] >= 0.07 - 1e-9 for a, b in zip(tk, tk[1:])) and tk[-1][0] == 1.0 and near(dict((lab, t) for t, lab in tk)["3 m"], 0.5), "they are at least 7 % of the bar apart, the range is at the end and 3 m is in the middle")
ok([lab for _t, lab in lv.ticks(5)] == ["0.5 m", "1 m", "2 m", "3 m", "5 m or more"], "a short range has few marks: " + str([lab for _t, lab in lv.ticks(5)]))
ok(len(lv.ticks(200)) > 5 and lv.ticks(200)[-1][1] == "200 m or more", "a long range has more")

# ---------------------------------------------------------------- the heat map over the picture
pic = np.zeros((4, 4, 3), np.uint8)
heat = np.full((2, 2, 3), 200, np.uint8)
b = lv.blend(pic, heat, 0.5)
ok(b.shape == (4, 4, 3) and b.dtype == np.uint8 and (b == 100).all(), "half of a heat map of 200 over a black picture is 100, stretched to the picture's size")
ok((lv.blend(pic, heat, 0.0) == 0).all() and (lv.blend(pic, heat, 1.0) == 200).all() and (lv.blend(pic, heat, 7) == 200).all() and (lv.blend(pic, heat, -1) == 0).all(), "none of it, all of it, and the amount held between 0 and 1")
pic2 = np.full((4, 4, 3), 100, np.uint8)
ok((lv.blend(pic2, np.full((8, 8, 3), 50, np.uint8), 0.25) == 88).all(), "a quarter of 50 over 100 is 87.5, rounded to 88")

# ---------------------------------------------------------------- the map interpolation makes of the dots
W, H = 64, 48
dots = (np.array([0, 63], np.int32), np.array([0, 47], np.int32), np.array([2.0, 20.0], np.float32))
mp = lv.interpolated_map(dots, W, H, 4, 3, 30, k=1)
ok(mp.shape == (3, 4) and mp.dtype == np.float32 and mp[0, 0] == 2.0 and mp[2, 3] == 20.0, "nearest dot, 4 x 3 cells over 64 x 48: the corner cells take the dot beside them (2 m and 20 m)")
ok(mp[0, 1] == 2.0 and mp[2, 2] == 20.0, "and a cell takes the nearer of the two (cell centres 24, 8 and 40, 40)")
mp4 = lv.interpolated_map(dots, W, H, 4, 3, 30, k=4)
ok(2.0 < mp4[1, 1] < 20.0 and mp4[0, 0] < mp4[2, 3], "four nearest (here both dots) weighted by distance: between the two, nearer one counts more")
far = lv.interpolated_map((np.array([5]), np.array([5]), np.array([100.0])), W, H, 4, 3, 30)
near_ = lv.interpolated_map((np.array([5]), np.array([5]), np.array([0.1])), W, H, 4, 3, 30)
ok((far == 30.0).all() and (near_ == np.float32(0.3)).all(), "answers are held between 0.3 m and the range")
ok(lv.interpolated_map((np.array([]), np.array([]), np.array([])), W, H, 4, 3, 30) is None, "no dots: no map")

# ---------------------------------------------------------------- places
d2 = (np.array([10, 12, 40]), np.array([10, 10, 30]), np.array([5.0, 6.0, 9.0]))
ok(lv.nearest_dot(d2, 10, 10) == (5.0, 0.0) and lv.nearest_dot(d2, 13, 10) == (6.0, 1.0), "the nearest dot and how many pixels away")
ok(lv.nearest_dot(d2, 25, 20) is None and lv.nearest_dot(d2, 25, 20, max_px=20.0) is not None and lv.nearest_dot((np.array([]), np.array([]), np.array([])), 1, 1) is None, "none within 8 pixels: None; no dots: None")
mm = np.arange(12, dtype=float).reshape(3, 4)
ok(lv.value_at(mm, 0, 0, W, H) == 0.0 and lv.value_at(mm, 63, 47, W, H) == 11.0 and lv.value_at(mm, 20, 20, W, H) == 5.0 and lv.value_at(mm, 40, 40, W, H) == 10.0, "the value of the cell a place falls in (4 x 3 cells of 16 x 16 pixels)")
mm2 = np.full((3, 4), 7.5)
ok(lv.readout(mm2, d2, 10, 10, W, H, 30, "network") == "x 10, y 10   network: 7.5 m   LiDAR dot: 5.00 m (0 px away)", lv.readout(mm2, d2, 10, 10, W, H, 30, "network"))
ok(lv.readout(np.full((3, 4), 30.0), d2, 60, 5, W, H, 30) == "x 60, y 5   map: 30 m or more   no LiDAR dot here", "at the range the map says 'range or more'; with no dot near there is none to say")
ok(lv.readout(None, None, 3, 4, W, H, 30) == "x 3, y 4   no LiDAR dot here", "without a map or dots there are only the place's numbers")

# ---- a network's blank cells: insufficient LiDAR support
bm = np.full((3, 4), 5.0)
bm[1, 2] = np.nan
grey_img, blank_img = lv.colorize(bm, 30.0), lv.colorize(bm, 30.0, blank=True)
ok(tuple(grey_img[1, 2]) == tuple(lv._GREY.astype(np.uint8)), "a NaN is the no-data grey, as ever")
ok(tuple(blank_img[1, 2]) == (255, 255, 255) and np.array_equal(blank_img[0], grey_img[0]) and np.array_equal(blank_img[2], grey_img[2]), "with blank=True a NaN is white (the network says insufficient LiDAR support), and nothing else changes")
far = lv.colorize(np.full((1, 1), 30.0), 30.0, blank=True)
ok(tuple(far[0, 0]) != (255, 255, 255) and tuple(far[0, 0]) != tuple(blank_img[1, 2]), "the range ('far', navy) is not the blank")
ok(lv.has_blank(bm) and not lv.has_blank(np.full((2, 2), 3.0)) and not lv.has_blank(None) and lv.BLANK_TEXT == "insufficient LiDAR support", "has_blank, and the words of the legend")
ok(lv.readout(bm, d2, 33, 20, W, H, 30, "network") == "x 33, y 20   network: insufficient LiDAR support   no LiDAR dot here", lv.readout(bm, d2, 33, 20, W, H, 30, "network"))
ok(lv.readout(bm, d2, 10, 10, W, H, 30, "network").startswith("x 10, y 10   network: 5.0 m"), "and a cell that was answered reads as before")

ok(not FAILS, "all of it" if not FAILS else f"{len(FAILS)} failed")
print("lidar view ok" if not FAILS else "lidar view FAILED")
sys.exit(1 if FAILS else 0)
