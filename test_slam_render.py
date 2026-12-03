"""The scan map's picture-making (no Qt): sl_render colours points by height, brightness or alike, puts the nearest point on each pixel, draws the top view the right way round (+x to
the right, +y up the picture), draws the path of the rig with its start and end, and leaves points behind the eye out.
What this cannot show: how it looks on the screen next to the rest of the program (that needs eyes)."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "dev_addons", "slam"))
import sl_render as R  # noqa: E402


def rgb(h):
    return tuple(int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))


BG = rgb(R.BACKGROUND)

# ---------------------------------------------------------------- colours
z = np.linspace(0, 3, 1000)
pts = np.stack([np.zeros(1000), np.zeros(1000), z], axis=1)
c = R.colours_of(pts, None, "height")
assert c.shape == (1000, 3) and c.dtype == np.uint8
assert tuple(c[0]) == rgb(R.HEIGHT_RAMP[0]) and tuple(c[-1]) == rgb(R.HEIGHT_RAMP[-1]), "the lowest and the highest points take the ends of the ramp"
assert len({tuple(x) for x in c}) > 100, "in between it runs through many colours"
outlier = pts.copy()
outlier[-1, 2] = 300.0                                                    # one stray point far above must not wash the rest out
c2 = R.colours_of(outlier, None, "height")
assert len({tuple(x) for x in c2}) > 100
inten = np.arange(1000) % 256
ci = R.colours_of(pts, inten, "intensity")
assert tuple(ci[np.argmin(inten)]) == rgb(R.INTENSITY_RAMP[0]) and tuple(ci[np.argmax(inten)]) == rgb(R.INTENSITY_RAMP[-1])
assert np.array_equal(R.colours_of(pts, None, "intensity"), c), "no intensity to go by: it falls back to height"
cf = R.colours_of(pts, inten, "flat")
assert len({tuple(x) for x in cf}) == 1 and tuple(cf[0]) == rgb(R.FLAT)
level = R.colours_of(np.zeros((50, 3)), None, "height")
assert len({tuple(x) for x in level}) == 1, "a map without any height is one colour, not an error"
assert R.colours_of(np.zeros((0, 3)), None, "height").shape == (0, 3)

# ---------------------------------------------------------------- the top view
W, H = 400, 300
v = R.View(top=True, scale=20.0, centre=np.array([0.0, 0.0, 0.0]))
col_r, col_g = np.array([[255, 0, 0]], np.uint8), np.array([[0, 255, 0]], np.uint8)
img = R.render(np.array([[3.0, 0.0, 0.0]]), col_r, v, W, H, point_px=1)
ys, xs = np.nonzero((img == [255, 0, 0]).all(axis=2))
assert len(xs) == 1 and xs[0] == W // 2 + 60 and ys[0] == H // 2, (xs, ys)          # 3 m to +x: 60 px right of the middle, on the middle row
img = R.render(np.array([[0.0, 2.0, 0.0]]), col_r, v, W, H, point_px=1)
ys, xs = np.nonzero((img == [255, 0, 0]).all(axis=2))
assert len(xs) == 1 and xs[0] == W // 2 and ys[0] == H // 2 - 40, (xs, ys)          # 2 m to +y: 40 px UP the picture
img = R.render(np.array([[0.0, 0.0, 1.0], [0.0, 0.0, 2.5]]), np.vstack([col_r, col_g]), v, W, H, point_px=1)
assert (img[H // 2, W // 2] == [0, 255, 0]).all(), "from above the highest point is the nearest: it wins the pixel"
assert (R.render(np.zeros((0, 3)), np.zeros((0, 3), np.uint8), v, W, H)[5, 5] == BG).all() and R.render(np.zeros((0, 3)), np.zeros((0, 3), np.uint8), v, W, H).shape == (H, W, 3)

# ---------------------------------------------------------------- the 3D view
v3 = R.View(yaw=0.0, pitch=0.0, dist=10.0, centre=np.array([0.0, 0.0, 0.0]))        # the eye is on +x, looking at the origin (along -x): +y is to its right
near_p, far_p = np.array([[4.0, 0.0, 0.0]]), np.array([[-4.0, 0.0, 0.0]])
img = R.render(np.vstack([near_p, far_p]), np.vstack([col_r, col_g]), v3, W, H, point_px=1, fog=False)
assert (img[H // 2, W // 2] == [255, 0, 0]).all(), "two points in line: the near one is seen, the far one hidden behind it"
x, y, d = R.project(np.array([[0.0, 1.0, 0.0], [0.0, -1.0, 0.0]]), v3, W, H)
assert x[0] > W / 2 > x[1] and abs(y[0] - H / 2) < 1e-6 and d[0] > 0, "+y is to the right of an eye that looks along -x (z up)"
x, y, d = R.project(np.array([[0.0, 0.0, 1.0]]), v3, W, H)
assert y[0] < H / 2, "up is up the picture"
behind = np.array([[20.0, 0.0, 0.0]])                                              # behind the eye (the eye is at x = 10)
assert (R.render(behind, col_r, v3, W, H, point_px=1) == BG).all(), "a point behind the eye is not drawn"
fog_img = R.render(np.array([[3.0, 0.5, 0.0], [-9.0, 0.5, 0.0]]), np.vstack([col_r, col_r]), v3, W, H, point_px=1, fog=True)
vis = fog_img[(fog_img != BG).any(axis=2)]
assert len(vis) == 2 and vis[:, 0].max() > vis[:, 0].min(), "far points are dimmer than near ones"

# ---------------------------------------------------------------- the path
path = np.stack([np.linspace(-3, 3, 30), np.linspace(-2, 2, 30), np.zeros(30)], axis=1)
img = R.render(np.zeros((0, 3)), np.zeros((0, 3), np.uint8), v, W, H, path=path)
assert (img == rgb(R.PATH)).all(axis=2).sum() > 100, "the path is drawn as a line"
assert (img == rgb(R.START)).all(axis=2).sum() >= 9 and (img == rgb(R.END)).all(axis=2).sum() >= 9, "its start and its end are marked"
assert R.render(np.zeros((0, 3)), np.zeros((0, 3), np.uint8), v, W, H, path=path[:1]).shape == (H, W, 3), "one position is not a path: nothing to draw"

# ---------------------------------------------------------------- fitting
cloud = np.random.default_rng(3).normal(size=(5000, 3)) * np.array([6.0, 3.0, 1.0]) + np.array([20.0, -10.0, 1.0])
fv = R.fit(cloud, W, H, top=True)
assert np.allclose(fv.centre, [20, -10, 1], atol=0.6) and fv.top
img = R.render(cloud, R.colours_of(cloud), fv, W, H)
shown = (img != BG).any(axis=2)
px, py, _pz = R.project(cloud, fv, W, H)
inside = float(np.mean((px >= 0) & (px < W) & (py >= 0) & (py < H)))
assert shown.sum() > 500 and inside > 0.95, "the bulk of it (the 2nd to 98th percentile) fits in the picture: %.3f of the points" % inside
assert shown[H // 2 - 30:H // 2 + 30, W // 2 - 60:W // 2 + 60].sum() > 200, "and it is in the middle"
f3 = R.fit(cloud, W, H, top=False)
img3 = R.render(cloud, R.colours_of(cloud), f3, W, H)
assert (img3 != BG).any(axis=2).sum() > 500
assert R.fit(np.zeros((0, 3))).dist > 0, "nothing to fit: a plain view, not an error"
for w, h in ((1, 1), (3, 2), (50, 1)):
    assert R.render(cloud, R.colours_of(cloud), fv, w, h, path=path).shape == (h, w, 3), "even a sliver of a window does not fail"

print("OK test_slam_render")
