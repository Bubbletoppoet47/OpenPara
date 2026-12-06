import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
"""The calibration of the Gimble (lidar_calib.py): the lens, the alignment, and doing a depth image again with another calibration.

What it checks: the two lens models give the numbers OpenCV gives (the pixel of a point, the ray of a pixel, a lens for a picture of another size); the first model's turning point is found
and its pixels beyond it are refused; a calibration file is read, and every way it can be wrong is a plain sentence (not there, not text, not the Gimble's, another version, a lens that is not
known, a rotation that is not one, a shift in the wrong unit); a recording's own calibration is read from its calibration block or from the older numbers of its meta.json; a recording made with
the same calibration is told from one made with another (also at another picture size), and one of another shape or another camera is refused with its reason; a depth image done again from itself
(Route 2) puts the dots where the new calibration would have put them, for every quarter turn the Annotator may have given the picture, and keeps the nearer of two dots in a pixel; the raw
points (Route 1) give exactly what an independent drawing gives, fill the corners the old lens left empty, and are used only when they reproduce the recording's own depth image; the sentences
for the window and the log.
python test_lidar_calib.py"""
import json
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.join(HERE, "addons_src", "trainer")):
    sys.path.insert(0, p)
import numpy as np

import lidar_calib as lc

try:
    import cv2
except ImportError:                                  # the comparison with OpenCV is skipped, everything else runs
    cv2 = None

FAILS = []
TMP = tempfile.mkdtemp()


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def raises(fn, *words):
    try:
        fn()
    except ValueError as e:
        msg = str(e)
        return all(w.lower() in msg.lower() for w in words), msg
    return False, "no error"


W, H = 640, 480
K_OLD = [[239.80, 0, 295.94], [0, 240.08, 216.56], [0, 0, 1]]          # the numbers the Gimble's first calibration had (it turns round at 312 px, 56.5 degrees)
D_OLD = [-0.017558, 0.017964, 0.000245, 0.000558, -0.016090]
K_NEW = [[236.0, 0, 318.0], [0, 236.0, 238.0], [0, 0, 1]]
D_NEW = [0.025, -0.006, 0.002, -0.0004]


def rot(axis, deg):
    a = np.asarray(axis, float)
    a /= np.linalg.norm(a)
    th = math.radians(deg)
    Kx = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + math.sin(th) * Kx + (1 - math.cos(th)) * (Kx @ Kx)


R0 = np.array([[0, -1, 0], [0, 0, -1], [1, 0, 0]], float)          # the LiDAR looks along the camera's axis (x forward -> z)
T0 = np.array([0.02, -0.06, -0.03])
OLD = lc.Calibration(lc.Radtan(K_OLD, D_OLD, (W, H)), R0, T0)
NEW = lc.Calibration(lc.Fisheye(K_NEW, D_NEW, (W, H)), rot([1, 2, 3], 1.4) @ R0, T0 + np.array([0.011, -0.007, 0.004]), name="gimble_calibration.json")

# ---------------------------------------------------------------- the lenses against OpenCV
rng = np.random.default_rng(3)


def cone(n, deg, near=0.5, far=8.0):
    th = np.radians(rng.uniform(0, deg, n))
    ph = rng.uniform(0, 2 * np.pi, n)
    r = rng.uniform(near, far, n)
    return np.column_stack([np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph), np.cos(th)]) * r[:, None]


if cv2 is not None:
    P = cone(400, 80)
    fl = lc.Fisheye(K_NEW, D_NEW, (W, H))
    uv, good = fl.project(P)
    ref, _ = cv2.fisheye.projectPoints(P.reshape(-1, 1, 3), np.zeros(3), np.zeros(3), np.array(K_NEW), np.array(D_NEW))
    ok(good.all() and np.abs(uv - ref.reshape(-1, 2)).max() < 1e-6, f"the fisheye lens puts points where cv2.fisheye does (80 degrees off the axis; largest difference {np.abs(uv - ref.reshape(-1, 2)).max():.1e} px)")
    P = cone(400, 55)
    rl = lc.Radtan(K_OLD, D_OLD, (W, H))
    uv, good = rl.project(P)
    ref, _ = cv2.projectPoints(P.reshape(-1, 1, 3), np.zeros(3), np.zeros(3), np.array(K_OLD), np.array(D_OLD))
    ok(good.all() and np.abs(uv - ref.reshape(-1, 2)).max() < 1e-6, f"the first lens model puts points where cv2.projectPoints does ({np.abs(uv - ref.reshape(-1, 2)).max():.1e} px)")
    D8 = [-0.2, 0.05, 0.001, 0.0005, 0.01, 0.1, 0.02, 0.005]
    r8 = lc.Radtan(K_OLD, D8, (W, H))
    uv, good = r8.project(P)
    ref, _ = cv2.projectPoints(P.reshape(-1, 1, 3), np.zeros(3), np.zeros(3), np.array(K_OLD), np.array(D8))
    ok(good.all() and np.abs(uv - ref.reshape(-1, 2)).max() < 1e-6, "and with 8 coefficients (the rational model)")

for lens, deg, what in ((lc.Fisheye(K_NEW, D_NEW, (W, H)), 80, "fisheye"), (lc.Radtan(K_OLD, D_OLD, (W, H)), 50, "first model")):
    P = cone(500, deg)
    ray = P / np.linalg.norm(P, axis=1, keepdims=True)
    uv, good = lens.project(P)
    back, okb = lens.unproject(uv)
    err = np.degrees(np.arccos(np.clip((back * ray).sum(axis=1), -1, 1)))
    ok(good.all() and okb.all() and err.max() < 0.005, f"{what}: a pixel turns back into the direction it came from (largest error {err.max():.5f} degrees, {deg} degrees off the axis)")

# the first model turns round: beyond that point the pixels are refused, not answered wrongly
rl = lc.Radtan([[240.0, 0, 320.0], [0, 240.0, 240.0], [0, 0, 1]], [-0.5, 0, 0, 0, 0], (W, H))
edge = np.array([[320 + x, 240.0] for x in (50, 125, 150, 319)])   # k1 = -0.5 turns round at 141 px (focal 240 here)
rays, good = rl.unproject(edge)
ok(good[0] and good[1] and not good[2] and not good[3], f"the first model turns round: pixels near the middle turn back, the ones past the turning point are refused ({good.tolist()})")
fl = lc.Fisheye(K_NEW, D_NEW, (W, H), valid_theta_deg=70)
rays, good = fl.unproject(np.array([[318.0, 238.0], [630.0, 238.0], [639.0, 479.0]]))
ok(good[0] and not good[2], f"a fisheye lens refuses rays beyond the angle it is good for (valid_theta_deg 70: {good.tolist()})")
half = fl.scaled_to(320, 240)
uv_full, _ = fl.project(np.array([[0.3, -0.2, 1.0]]))
uv_half, _ = half.project(np.array([[0.3, -0.2, 1.0]]))
ok(half.size == (320, 240) and np.allclose(uv_full / 2, uv_half), "a lens for a picture half the size puts every direction at half the pixel")
ok(lc.same_lens(fl, fl.scaled_to(2560, 1440).scaled_to(W, H), (W, H)) and not lc.same_lens(fl, lc.Fisheye(K_NEW, [0.04] + D_NEW[1:], (W, H)), (W, H)) and
   not lc.same_lens(lc.Radtan(K_OLD, D_OLD, (W, H)), fl, (W, H)), "same_lens: a lens is the same as itself at another size and back, not the same as one with other numbers or the other model")

# which pixels two directions share: only the first model has them
ok(not lc.fold_mask(lc.Radtan(K_OLD, [-0.05, 0, 0, 0, 0], (W, H)), W, H).any(), "a first-model lens whose curve never turns round has no shared pixels")
ok(not lc.fold_mask(lc.Fisheye(K_NEW, D_NEW, (W, H)), W, H).any(), "the fisheye lens has none either")
fm = lc.fold_mask(lc.Radtan(K_OLD, D_OLD, (W, H)), W, H)
yy, xx = np.nonzero(fm)
rr = np.hypot(xx - K_OLD[0][2], yy - K_OLD[1][2])
ok(fm.any() and 75 < rr.min() < 100 and 310 < rr.max() < 322 and fm[216, 296 + 200] and not fm[216, 296 + 40],
   f"the first lens of the Gimble (turns round at 312 px) shares the pixels from {rr.min():.0f} to {rr.max():.0f} px from its centre, and none nearer or beyond")

# ---------------------------------------------------------------- a calibration file
def block(cal, **over):
    d = {"format": lc.FORMAT, "id": cal.id, "note": "test", "lens": cal.lens.to_json(), "R_camera_from_lidar": cal.R.tolist(), "t_camera_from_lidar_m": cal.t.tolist()}
    d.update(over)
    return d


def write(name, d):
    path = os.path.join(TMP, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(d if isinstance(d, str) else json.dumps(d))
    return path


good_path = write("gimble_calibration.json", block(NEW))
got = lc.load_file(good_path)
ok(got.lens.model == "fisheye" and got.id == NEW.id and got.name == "gimble_calibration.json" and np.allclose(got.R, NEW.R) and np.allclose(got.t, NEW.t) and got.note == "test",
   f"a calibration file is read: {got.lens.model} lens, id {got.id}, named after the file")
ok(lc.load_file(good_path) is got, "and read once more only when the file changes")
res_form = block(NEW)
res_form["lens"] = dict(res_form["lens"])
res_form["lens"].pop("image_size")
res_form["lens"]["resolution"] = {"width": W, "height": H}
ok(lc.load_file(write("res.json", res_form)).lens.size == (W, H), "the lens size may be written as resolution {width, height} (what the lens file of the Gimble has)")
t_ok, msg = raises(lambda: lc.load_file(os.path.join(TMP, "nothing.json")), "not there")
ok(t_ok, "a file that is not there: " + msg)
t_ok, msg = raises(lambda: lc.load_file(write("junk.json", "this is not json {")), "cannot be read")
ok(t_ok, "a file that is not text of the right kind: " + msg)
t_ok, msg = raises(lambda: lc.load_file(write("other.json", {"hello": 1})), "not a Gimble calibration", "gimble_calibration.json")
ok(t_ok, "a file of another kind says what to choose instead: " + msg)
t_ok, msg = raises(lambda: lc.load_file(write("v2.json", block(NEW, format="gimble-calibration-2"))), "another version")
ok(t_ok, "a file of another version: " + msg)
bad_lens = block(NEW)
bad_lens["lens"] = dict(bad_lens["lens"], model="pinhole")
t_ok, msg = raises(lambda: lc.load_file(write("badlens.json", bad_lens)), "pinhole", "not known")
ok(t_ok, "a lens model that is not known: " + msg)
t_ok, msg = raises(lambda: lc.load_file(write("badR.json", block(NEW, R_camera_from_lidar=[[1, 1, 0], [0, 1, 0], [0, 0, 1]]))), "not a rotation")
ok(t_ok, "an alignment whose rotation is not one: " + msg)
t_ok, msg = raises(lambda: lc.load_file(write("mirror.json", block(NEW, R_camera_from_lidar=[[1, 0, 0], [0, 1, 0], [0, 0, -1]]))), "not a rotation")
ok(t_ok, "a mirror is not a rotation either")
t_ok, msg = raises(lambda: lc.load_file(write("badt.json", block(NEW, t_camera_from_lidar_m=[20.0, 0, 0]))), "metres")
ok(t_ok, "a shift that is meant in millimetres: " + msg)
noKs = block(NEW)
noKs["lens"] = {k: v for k, v in noKs["lens"].items() if k != "camera_matrix"}
t_ok, msg = raises(lambda: lc.load_file(write("nok.json", noKs)), "lens part is incomplete")
ok(t_ok, "a lens without its camera matrix: " + msg)
skew = block(NEW)
skew["lens"] = dict(skew["lens"], camera_matrix=[[470.0, 5.0, 642.0], [0, 470.0, 358.0], [0, 0, 1]])
t_ok, msg = raises(lambda: lc.load_file(write("skew.json", skew)), "skew")
ok(t_ok, "a camera matrix with skew: " + msg)

# ---------------------------------------------------------------- a recording's own calibration
meta_old = {"image_size": [W, H], "camera_matrix": K_OLD, "distortion": D_OLD, "R_camera_from_lidar": R0.tolist(), "t_camera_from_lidar_m": T0.tolist(), "depth_range_m": [0.3, 40.0]}
src, why = lc.from_meta(meta_old)
ok(src is not None and why is None and src.lens.model == "radtan" and np.allclose(src.R, R0) and src.id == OLD.id, f"an older recording: the first model and the alignment from its meta.json (id {src.id})")
meta_new = dict(meta_old, calibration=block(NEW))
src, why = lc.from_meta(meta_new)
ok(src.lens.model == "fisheye" and src.id == NEW.id and np.allclose(src.t, NEW.t), "a newer recording: its calibration block wins over the old numbers beside it")
for drop in ("R_camera_from_lidar", "camera_matrix", "image_size"):
    src, why = lc.from_meta({k: v for k, v in meta_old.items() if k != drop})
    ok(src is None and drop in why, f"a meta.json without {drop} says so: '{why}'")
src, why = lc.from_meta({})
ok(src is None and "does not say" in why, "an empty meta.json too")
src, why = lc.from_meta(dict(meta_old, calibration={"lens": {"model": "fisheye"}, "R_camera_from_lidar": R0.tolist(), "t_camera_from_lidar_m": T0.tolist()}))
ok(src is None and "calibration block" in why, f"a calibration block that cannot be read is said so: '{why}'")

# ---------------------------------------------------------------- the same calibration, or not
act, _w = lc.judge(NEW, NEW, (W, H))
ok(act == "same", "a recording made with the file's own calibration: same")
copy = lc.Calibration(lc.Fisheye(K_NEW, D_NEW, (W, H)), NEW.R, NEW.t)
ok(lc.judge(copy, NEW, (W, H))[0] == "same", "another copy with the same numbers: same")
big = lc.Calibration(lc.Fisheye(np.array(K_NEW) * [[2, 1, 2], [1, 2, 2], [1, 1, 1]], D_NEW, (2 * W, 2 * H)), NEW.R, NEW.t)
ok(lc.judge(big, NEW, (W, H))[0] == "same", "a recording made at twice the picture size with the same lens (scaled): same")
ok(lc.judge(OLD, NEW, (W, H))[0] == "fix", "the first lens against the new one: fix")
moved = lc.Calibration(NEW.lens, NEW.R, NEW.t + np.array([0.0, 0.003, 0.0]))
ok(lc.judge(moved, NEW, (W, H))[0] == "fix", "the same lens but the LiDAR 3 mm elsewhere: fix")
turned = lc.Calibration(NEW.lens, rot([0, 0, 1], 0.1) @ NEW.R, NEW.t)
ok(lc.judge(turned, NEW, (W, H))[0] == "fix", "the same lens but the LiDAR turned a tenth of a degree: fix")
act, why = lc.judge(OLD, NEW, (500, 480))
ok(act == "cannot" and "another shape" in why, f"pictures of another shape than the lens numbers: refused ({why})")
far = lc.Calibration(lc.Fisheye(np.array(K_NEW) * [[2, 1, 1], [1, 2, 1], [1, 1, 1]], D_NEW, (W, H)), NEW.R, NEW.t)
act, why = lc.judge(OLD, far, (W, H))
ok(act == "cannot" and "another camera" in why, f"a lens whose focal length is far from the recording's own: refused ({why})")
act, why = lc.judge(None, NEW, (W, H))
ok(act == "cannot" and "does not say" in why, "a recording that does not say what it was made with: refused")
smaller = lc.Calibration(lc.Radtan(np.array(K_OLD) * [[0.5, 1, 0.5], [1, 0.5, 0.5], [1, 1, 1]], D_OLD, (W // 2, H // 2)), R0, T0)
ok(lc.judge(smaller, NEW, (W // 2, H // 2))[0] == "fix", "a recording at half the picture size can be corrected (the file's lens is scaled to it)")

# ---------------------------------------------------------------- Route 2: a depth image done again from itself
def world(n, seed, deg=100.0):
    """Points of a made-up scene in the LiDAR frame (x forward), in the cone the LiDAR and camera share."""
    d = cone(n, deg, 0.8, 9.0)                       # in a frame whose z looks forward ...
    return np.column_stack([d[:, 2], -d[:, 0], -d[:, 1]]) * 1.0       # ... turned so that x looks forward (what R0 undoes)


def bake(points, cal, size=(W, H), zrange=(0.3, 40.0)):
    """Independent drawing: OpenCV's own projection, a dictionary, nearest wins."""
    out = np.zeros((size[1], size[0]), np.uint16)
    pc = points[:, :3] @ cal.R.T + cal.t
    best = {}
    if cal.lens.model == "fisheye":
        uv, _ = cv2.fisheye.projectPoints(pc.reshape(-1, 1, 3), np.zeros(3), np.zeros(3), cal.lens.K, cal.lens.D[:4])
        theta = np.arctan2(np.hypot(pc[:, 0], pc[:, 1]), pc[:, 2])
        valid = (theta <= cal.lens.theta_max) & (pc[:, 2] > 0)
    else:
        valid = (pc[:, 2] > 0) & ((pc[:, 0] ** 2 + pc[:, 1] ** 2) < 4 * pc[:, 2] ** 2)
        uv = np.full((len(pc), 1, 2), -1e9)
        if valid.any():
            uv[valid], _ = cv2.projectPoints(pc[valid].reshape(-1, 1, 3), np.zeros(3), np.zeros(3), cal.lens.K, cal.lens.D[:5])
    uv = uv.reshape(-1, 2)
    for (u, v), z, g in zip(uv, pc[:, 2], valid):
        if g and z > 0.02 and zrange[0] <= z <= zrange[1] and 0 <= u < size[0] and 0 <= v < size[1]:
            key = (min(size[1] - 1, int(round(v))), min(size[0] - 1, int(round(u))))
            if key not in best or z < best[key]:
                best[key] = z
    for (v, u), z in best.items():
        out[v, u] = int(np.clip(round(z * 1000), 1, 65535))
    return out


def compare(got, truth, px=1.5, rel=0.015):
    """Share of the dots of `got` that are right: the true image has a dot within px pixels at about the same distance (within rel), or a NEARER dot within px pixels that would hide it (the
    old pixel was rounded and so is the new one, so a dot can land a pixel from where the true image has it, next to a nearer dot it should have been hidden by).  And the median
    distance to the matching dot."""
    gv, gu = np.nonzero(got)
    if not len(gv):
        return 0.0, 0.0
    tv, tu = np.nonzero(truth)
    from scipy.spatial import cKDTree
    tree = cKDTree(np.column_stack([tu, tv]))
    hit, dist = 0, []
    for v, u, zg in zip(gv, gu, got[gv, gu].astype(float)):
        near = [(math.hypot(tu[i] - u, tv[i] - v), float(truth[tv[i], tu[i]])) for i in tree.query_ball_point([u, v], px)]
        same = [d for d, z in near if abs(z - zg) <= rel * zg + 3]
        if same:
            hit += 1
            dist.append(min(same))
        elif any(z < zg - rel * zg - 3 for _d, z in near):
            hit += 1
    return hit / len(gv), (float(np.median(dist)) if dist else 0.0)


PTS = world(9000, 11, 100.0)
truth = bake(PTS, NEW)
old = bake(PTS, OLD)
n_old, n_truth = int((old > 0).sum()), int((truth > 0).sum())
ok(n_old > 3000 and n_truth > n_old, f"the made-up scene: {n_old:,} dots drawn with the first calibration, {n_truth:,} with the new one (the new lens reaches farther out)")
ok(compare(old, truth)[0] < 0.5, f"the old depth image does NOT fit the new calibration (only {100 * compare(old, truth)[0]:.0f} % of its dots are where the new one puts them): the test means something")
fixed, counts = lc.correct_depth(old, OLD, NEW)
share, med = compare(fixed, truth)
fold = lc.fold_mask(OLD.lens, W, H)
amb = counts["ambiguous"] / counts["dots_in"]
ok(fold.any() and 0.05 < amb < 0.95, f"the first lens turns round, so {100 * amb:.0f} % of the dots of its depth images sit on pixels that two different directions land on (a dot past the turning point is drawn back over the picture)")
ok(fixed.dtype == np.uint16 and fixed.shape == (H, W) and share >= 1 - amb - 0.04 and med < 1.0,
   f"Route 2 from the depth image alone: {100 * share:.1f} % of the corrected dots are where the new calibration puts them (the {100 * amb:.0f} % on shared pixels may have been wrong before, and cannot be told apart); median {med:.2f} px off")
clean, c_clean = lc.correct_depth(np.where(fold, 0, old).astype(np.uint16), OLD, NEW)
uv_o, ok_o = OLD.lens.project(PTS @ OLD.R.T + OLD.t)                 # the points the first lens drew on a pixel with one direction only
io = np.round(uv_o).astype(int)
inpic = ok_o & (io[:, 0] >= 0) & (io[:, 0] < W) & (io[:, 1] >= 0) & (io[:, 1] < H)
one_dir = np.zeros(len(PTS), bool)
one_dir[inpic] = ~fold[io[inpic, 1], io[inpic, 0]]
share_c, med_c = compare(clean, bake(PTS[one_dir], NEW))
ok(c_clean["dots_in"] > 100 and c_clean["ambiguous"] == 0 and share_c > 0.99 and med_c < 1.0,
   f"the dots on pixels with one direction only ({c_clean['dots_in']:,}) are placed right: {100 * share_c:.1f} % (within 1.5 px and 1.5 % of the distance, median {med_c:.2f} px: the rounding of two pixels)")
ok(counts["dots_in"] == n_old and counts["dots_out"] == int((fixed > 0).sum()) and counts["dots_out"] <= counts["dots_in"] and counts["route"] == 2,
   f"the counts: {counts['dots_in']:,} dots in, {counts['dots_out']:,} out ({counts['off_picture']} landed outside the picture, {counts['merged']} merged, {counts['off_lens']} the old lens had no direction for)")
ok(counts["dots_in"] - counts["dots_out"] == counts["off_lens"] + counts["off_picture"] + counts["merged"], "and every dot that went is accounted for")
rec = int(((fixed > 0) & (truth > 0)).sum()) / max(1, n_truth)
ok(0.02 < rec < 1.0, f"the dots found again fill {100 * rec:.0f} % of the pixels the new calibration fills (the rest were never in the old image)")
same_img, c_same = lc.correct_depth(old, OLD, OLD)
moved = int((same_img != old).sum())
ok(moved == c_same["off_lens"] + c_same["off_picture"] + c_same["merged"] and np.array_equal(same_img[same_img > 0], old[same_img > 0]) and moved < 0.02 * n_old,
   f"correcting with the calibration it already has moves no dot: {moved} of {n_old:,} are gone (counted), every other is the same pixel at the same distance")
ok(not np.array_equal(lc.correct_depth(np.zeros((H, W), np.uint16), OLD, NEW)[0], 1) and lc.correct_depth(np.zeros((H, W), np.uint16), OLD, NEW)[1]["dots_in"] == 0, "an empty depth image stays empty")

# the Annotator turns a picture and its depth image by quarter turns; the correction must come out turned the same way
for n in (1, 2, 3):
    turned_in = np.ascontiguousarray(np.rot90(old, k=-n))                   # clockwise, as the Annotator does it
    out_t, _c = lc.correct_depth(turned_in, OLD, NEW, turns=n)
    ok(out_t.shape == turned_in.shape and np.array_equal(out_t, np.ascontiguousarray(np.rot90(fixed, k=-n))), f"{n} quarter turn(s): the corrected image is the corrected image turned the same way")

# two dots in one pixel: the nearer one stays
two = np.zeros((H, W), np.uint16)
two[240, 330] = 3000
two[240, 331] = 3010                                        # next to it; after the shift they may fall on one pixel, or not
img, c = lc.correct_depth(two, OLD, NEW)
ok(c["dots_out"] + c["merged"] + c["off_picture"] + c["off_lens"] == 2, "two dots next to each other are both counted, placed or merged")
mid = np.zeros((H, W), np.uint16)
mid[217, 296] = 2000
one, _c = lc.correct_depth(mid, OLD, OLD)
ok(np.array_equal(one, mid), "a dot at the centre stays at the centre")
# nearest wins in a pixel
pc = np.array([[0.0, 0.0, 3.0], [0.0, 0.0, 2.0], [0.0, 0.0, 5.0]])
img, lost, merged = lc._draw(pc, NEW.lens, W, H)
vv, uu = np.nonzero(img)
ok(len(vv) == 1 and img[vv[0], uu[0]] == 2000 and merged == 2, "three points in one pixel: the nearest (2 m) stays, two merged")

# a picture that is not the shape of the lens is refused (the caller leaves it as it is)
t_ok, msg = raises(lambda: lc.correct_depth(np.zeros((500, 700), np.uint16), OLD, NEW), "not the shape")
ok(t_ok, "a depth image of another shape than the lens: " + msg)

# ---------------------------------------------------------------- Route 1: from the raw points
exact, c1 = lc.depth_from_points(PTS, NEW, (W, H), (0.3, 40.0))
ok(np.array_equal(exact, truth) and c1["route"] == 1, f"Route 1 gives exactly what the independent drawing gives ({int((exact > 0).sum()):,} dots)")
ref_old, _c = lc.depth_from_points(PTS, OLD, (W, H), (0.3, 40.0))
ok(np.array_equal(ref_old, old), "and with the first calibration it makes the old depth image bit for bit (so the points can be checked against a recording's own image)")
yy, xx = np.nonzero(truth)
corner_new = int((np.hypot(xx - 296, yy - 217) > 330).sum())
yy, xx = np.nonzero(old)
corner_old = int((np.hypot(xx - 296, yy - 217) > 330).sum())
yy, xx = np.nonzero(fixed)
corner_r2 = int((np.hypot(xx - 296, yy - 217) > 330).sum())
ok(corner_new > 50 and corner_old == 0 and corner_r2 < corner_new // 4, f"the corners (more than 330 px from the middle): {corner_old} dots in the old image, {corner_r2} after Route 2 (it cannot make what was never there), {corner_new} from the raw points")
for n in (1, 3):
    t_img, _c = lc.depth_from_points(PTS, NEW, (W, H), (0.3, 40.0), turns=n)
    ok(np.array_equal(t_img, np.ascontiguousarray(np.rot90(truth, k=-n))), f"Route 1 for a picture turned {n} quarter turn(s) gives the turned image")
share = lc.points_agree(PTS, old, OLD, (0.3, 40.0))
ok(share is not None and share > 0.999, f"the raw points reproduce the recording's own depth image ({100 * share:.2f} %): they may be used")
shifted = PTS + np.array([0.3, 0.0, 0.0])
share = lc.points_agree(shifted, old, OLD, (0.3, 40.0))
ok(share < lc.VERIFY_SHARE, f"points that are not the ones the image was drawn from reproduce only {100 * share:.0f} %: they are not used")
ok(lc.points_agree(PTS, np.zeros((H, W), np.uint16), OLD) is None, "an image with no dots cannot say, so nothing is decided from it")
many = np.concatenate([PTS, world(9000, 12)])
ok(lc.points_agree(many, old, OLD, (0.3, 40.0)) < lc.VERIFY_SHARE, "points from far more than the image shows (another time window) are not used either")
t_img = np.ascontiguousarray(np.rot90(old, k=-1))
ok(lc.points_agree(PTS, t_img, OLD, (0.3, 40.0), turns=1) > 0.999, "the check works on a picture that was turned")

# ---------------------------------------------------------------- the sentences
class F:
    def __init__(self, i, s, w=W, h=H, t=0):
        self.id, self.session, self.width, self.height, self.turns = i, s, w, h, t


class Data:
    sessions_dir = os.path.join(TMP, "sessions")


for name, meta in (("old1", meta_old), ("new1", dict(meta_old, calibration=block(NEW))), ("odd", dict(meta_old, image_size=[500, 480])), ("bare", {})):
    os.makedirs(os.path.join(Data.sessions_dir, name), exist_ok=True)
    json.dump(meta, open(os.path.join(Data.sessions_dir, name, "meta.json"), "w"))
frames = [F("a1", "old1"), F("a2", "old1"), F("b1", "new1"), F("c1", "odd", 500, 480), F("d1", "bare"), F("e1", "old1", H, W, 1)]
assign = {f.id: "train" for f in frames}
assign["a2"] = "skip"
plan = lc.make_plan(Data, frames, assign, {"calibration": good_path})
S = plan["sessions"]
ok(plan["error"] is None and plan["target"].id == NEW.id and set(S) == {"old1", "new1", "odd", "bare"}, "the plan covers the recordings the run uses")
ok(S["old1"]["action"] == "fix" and S["old1"]["frames"] == 2 and S["old1"]["size"] == [W, H] and S["old1"]["range"] == [0.3, 40.0], "an older recording: fix (a skipped picture is not counted; a turned one counts at its original size)")
ok(S["new1"]["action"] == "same" and S["odd"]["action"] == "cannot" and S["bare"]["action"] == "cannot", "a recording made with the file's calibration: same; one of another shape and one that says nothing: cannot")
cnt = lc.count_actions(plan)
ok(cnt["fix"] == 1 and cnt["same"] == 1 and cnt["cannot"] == 2 and cnt["frames"]["fix"] == 2, f"counted: {cnt}")
lines = lc.plan_text(plan)
ok("fisheye" in lines[0] and "2 pictures in 1 recording will be done again" in lines[0] and "1 recording was made with it already" in lines[0] and any("odd" in l and "another shape" in l for l in lines[1:]),
   "the window says what will happen: " + " | ".join(lines))
ok(lc.make_plan(Data, frames, assign, {"calibration": ""}) is None and lc.make_plan(Data, frames, assign, {}) is None and lc.plan_text(None) == [], "no calibration chosen: no plan, nothing said")
bad = lc.make_plan(Data, frames, assign, {"calibration": os.path.join(TMP, "gone.json")})
ok(bad["target"] is None and "not there" in bad["error"] and lc.plan_text(bad) == ["Calibration: " + bad["error"]], "a file that is gone: the plan carries the error and the window says it")

print("\n" + ("ALL OK" if not FAILS else f"{len(FAILS)} FAILED:\n  " + "\n  ".join(FAILS)))
sys.exit(1 if FAILS else 0)
