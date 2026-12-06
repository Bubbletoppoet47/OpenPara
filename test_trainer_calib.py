import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
"""The calibration in a LiDAR run of the Trainer (trainer_core.py, lidar_data.py, lidar_calib.py, train_lidar_job.py).

What it checks, with made-up recordings of one scene seen through the Gimble's first lens (and one seen through the new calibration), imported into an Annotator project as they would be:
- no calibration chosen: everything is linked as before (the run's depth images are the project's own files), and the run says nothing about a calibration
- a calibration chosen: a recording made with another calibration gets NEW depth images in the run (from its raw points where it kept them, exactly what the points give with the new
  calibration; from its depth image alone otherwise, exactly what lidar_calib gives), a recording made with the same calibration is linked as it is, a recording of another shape is linked
  as it is and said so; the same with one thread and with six; a picture turned in the Annotator comes out turned
- the raw points are used only when they are the ones the recording's depth image was made from (points of another recording are not used, and that is said)
- the project is never touched: every file of the Annotator's project is byte for byte the same after the run, and the run's files are new files (not links to the project's)
- a calibration file that is gone or not one stops the run before anything is made, with a sentence; the plan and the window's words say what will happen
- the camera of the frames says the corrected recordings share the file's lens (so their different old calibrations are not a warning), and the model header keeps what was done
- the run log tells what the calibration did; a calibration file is kept in the project (keep_calibration) and a bad one is refused
python test_trainer_calib.py"""
import hashlib
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
ADD = os.path.join(HERE, "addons_src")
for p in (HERE, os.path.join(ADD, "annotator", "app"), os.path.join(ADD, "trainer")):
    sys.path.insert(0, p)
import numpy as np
from PIL import Image

import lidar_calib as lc
import lidar_data as ld
import trainer_core as tc

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


W, H = 640, 480
K_OLD = [[239.80, 0, 295.94], [0, 240.08, 216.56], [0, 0, 1]]
D_OLD = [-0.017558, 0.017964, 0.000245, 0.000558, -0.016090]
K_NEW = [[236.0, 0, 318.0], [0, 236.0, 238.0], [0, 0, 1]]
D_NEW = [0.025, -0.006, 0.002, -0.0004]
R0 = np.array([[0, -1, 0], [0, 0, -1], [1, 0, 0]], float)
T0 = np.array([0.02, -0.06, -0.03])
th = np.radians(1.4)
a = np.array([1.0, 2.0, 3.0]) / np.sqrt(14)
Kx = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
RNEW = (np.eye(3) + np.sin(th) * Kx + (1 - np.cos(th)) * (Kx @ Kx)) @ R0
OLD = lc.Calibration(lc.Radtan(K_OLD, D_OLD, (W, H)), R0, T0)
NEW = lc.Calibration(lc.Fisheye(K_NEW, D_NEW, (W, H)), RNEW, T0 + np.array([0.011, -0.007, 0.004]), note="made for the test")
RANGE = (0.3, 40.0)
NF = 5                                          # pictures per recording


def scene(seed):
    g = np.random.default_rng(seed)
    n = 2500
    th_ = np.radians(g.uniform(0, 100, n))
    ph = g.uniform(0, 2 * np.pi, n)
    r = g.uniform(0.8, 9.0, n)
    d = np.column_stack([np.sin(th_) * np.cos(ph), np.sin(th_) * np.sin(ph), np.cos(th_)]) * r[:, None]
    xyz = np.column_stack([d[:, 2], -d[:, 0], -d[:, 1]])                    # the LiDAR frame: x forward
    return np.column_stack([xyz, g.uniform(0, 255, n)]).astype(np.float32)


def meta_of(cal, kind, size=(W, H)):
    m = {"image_size": list(size), "camera_matrix": cal.lens.K.tolist(), "distortion": cal.lens.D.tolist(), "R_camera_from_lidar": cal.R.tolist(), "t_camera_from_lidar_m": cal.t.tolist(),
         "depth_range_m": list(RANGE)}
    if kind == "block":
        blk = {"format": lc.FORMAT, "id": cal.id, "note": cal.note, "lens": cal.lens.to_json(), "R_camera_from_lidar": cal.R.tolist(), "t_camera_from_lidar_m": cal.t.tolist()}
        m["calibration"] = blk
        m["camera_matrix"], m["distortion"] = K_OLD, D_OLD                      # the old numbers stay beside it, as the Gimble writes them
    return m


def make_session(name, cal, kind="legacy", points=True, size=(W, H), seed=0, wrong_points=False):
    folder = os.path.join(TMP, "raw", name)
    for sub in ("images", "depth", "lidar"):
        os.makedirs(os.path.join(folder, sub))
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(NF):
        pts = scene(seed * 100 + k)
        depth, _c = lc.depth_from_points(pts, cal, size, RANGE)
        Image.fromarray(np.full((size[1], size[0], 3), 70 + k, np.uint8)).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=90)
        Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lid = ""
        if points:
            lid = f"lidar/{k:06d}.npz"
            np.savez(os.path.join(folder, lid), points=scene(seed * 100 + k + 50) if wrong_points else pts)
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,{lid},{len(pts)},{int((depth > 0).sum())},1.0")
    open(os.path.join(folder, "index.csv"), "w").write("\n".join(lines) + "\n")
    json.dump(meta_of(cal, kind, size), open(os.path.join(folder, "meta.json"), "w"))
    return folder


tp = tc.TrainingProject(os.path.join(TMP, "C.training"))
tp.data.add_class("person")
SESSIONS = {"s_pts": dict(cal=OLD, seed=1), "s_bare": dict(cal=OLD, points=False, seed=2), "s_same": dict(cal=NEW, kind="block", seed=3),
            "s_odd": dict(cal=lc.Calibration(lc.Radtan(np.array(K_OLD) * [[0.78, 1, 0.78], [1, 1, 1], [1, 1, 1]], D_OLD, (500, H)), R0, T0), size=(500, H), seed=4),
            "s_bad": dict(cal=OLD, wrong_points=True, seed=5)}
for name, kw in SESSIONS.items():
    tp.data.import_gimble_session(make_session(name, **kw), copy_lidar=True)
ids = {n: sorted(i for i, m in tp.data.manifest["images"].items() if m["session_id"] == n) for n in SESSIONS}
ok(all(len(v) == NF for v in ids.values()) and len(tp.data.manifest["images"]) == NF * len(SESSIONS), f"{len(SESSIONS)} recordings of {NF} pictures imported (with their raw points where they have them)")
ok(not os.path.exists(tp.data.lidar_path(ids["s_bare"][0])) and os.path.exists(tp.data.lidar_path(ids["s_pts"][0])), "s_bare kept no raw points, s_pts did")

# one picture of each of two recordings is turned in the Annotator (the depth image turns with it)
turned_pts, turned_bare = ids["s_pts"][1], ids["s_bare"][1]
tp.data.rotate_image(turned_pts, clockwise=True)
tp.data.rotate_image(turned_bare, clockwise=True)
ok(tp.data.manifest["images"][turned_pts]["quarter_turns_cw"] == 1 and tp.data.manifest["images"][turned_pts]["width"] == H, "two pictures are turned a quarter turn clockwise (480 wide, 640 high now)")


def tree_hash(root):
    """A hash of every file (name and bytes) under the project's data folder: the Annotator's pictures, depth images, raw points, manifest."""
    h = hashlib.sha256()
    for base, dirs, files in os.walk(root):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(base, f)
            h.update(os.path.relpath(p, root).encode())
            with open(p, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()


before = tree_hash(tp.data_dir)
PRM = {"share": 20, "stride_train": 1, "stride_val": 1, "seed": 0, "cores": 1}
tp.set_settings({"model": {"type": "lidar_net", "size": "baseline", "params": dict(PRM)}})
CAL_FILE = os.path.join(TMP, "gimble_calibration.json")
json.dump({"format": lc.FORMAT, "id": NEW.id, "note": NEW.note, "lens": NEW.lens.to_json(), "R_camera_from_lidar": NEW.R.tolist(), "t_camera_from_lidar_m": NEW.t.tolist()}, open(CAL_FILE, "w"))


def samefile(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def read(path):
    return ld.read_depth_mm(path)


def rows_of(run):
    fr = json.load(open(os.path.join(run, "lidar", "frames.json"), encoding="utf-8"))
    return {r["id"]: r for r in fr["train"] + fr["val"]}, fr


# ---------------------------------------------------------------- no calibration: as before
plan0 = tp.lidar_plan(PRM)
ok(plan0["calibration"] is None and plan0["params"]["calibration"] == "", "no calibration chosen: the plan has none (the setting is empty)")
out0 = tp.freeze_lidar(os.path.join(TMP, "run0"), plan0)
rows0, fr0 = rows_of(os.path.join(TMP, "run0"))
src0 = {f.id: f for f in plan0["frames"]}
ok(len(rows0) == NF * len(SESSIONS) and all(samefile(src0[i].depth, r["depth"]) and samefile(src0[i].image, r["image"]) for i, r in rows0.items()), "every picture and depth image of the run is the project's own file, linked, as before")
ok(out0["calibration"] is None and fr0["calibration"] is None and fr0["camera"].get("calibration") is None, "and nothing about a calibration is kept or said")

# ---------------------------------------------------------------- a calibration chosen
kept = tp.keep_calibration(CAL_FILE)
ok(kept == os.path.join(tp.root, "calibration", NEW.id, "gimble_calibration.json") and open(kept, "rb").read() == open(CAL_FILE, "rb").read() and tp.keep_calibration(CAL_FILE) == kept,
   "keep_calibration copies the file unchanged into the project, in a folder named by the calibration's id, under its own name (and the same one is kept once)")
PC = dict(PRM, calibration=kept)
plan = tp.lidar_plan(PC)
cal = plan["calibration"]
S = cal["sessions"]
ok(cal["error"] is None and cal["target"].id == NEW.id and plan["params"]["calibration"] == kept, "the plan reads the calibration")
ok(S["s_pts"]["action"] == "fix" and S["s_pts"]["points"] and S["s_bare"]["action"] == "fix" and not S["s_bare"]["points"] and S["s_same"]["action"] == "same" and S["s_odd"]["action"] == "cannot"
   and S["s_bad"]["action"] == "fix", f"s_pts and s_bare (the first lens) are to be fixed, s_same was made with it, s_odd is another shape: {[(n, s['action']) for n, s in sorted(S.items())]}")
words = " | ".join(lc.plan_text(cal))
ok("gimble_calibration.json: fisheye" in words and "will be done again" in words and "did not keep the raw LiDAR points" in words and "s_odd" in words and "another shape" in words, "the window's words say what will happen: " + words[:230] + " ...")

run1, run6 = os.path.join(TMP, "run1"), os.path.join(TMP, "run6")
out1 = tp.freeze_lidar(run1, plan)
plan6 = tp.lidar_plan(dict(PC, cores=6))
out6 = tp.freeze_lidar(run6, plan6)
rows1, fr1 = rows_of(run1)
rows6, fr6 = rows_of(run6)
by_id = {f.id: f for f in plan["frames"]}


def expected_points(img_id, session):
    pts = np.load(tp.data.lidar_path(img_id))["points"]
    return lc.depth_from_points(pts, NEW, (W, H), RANGE, turns=by_id[img_id].turns)[0]


# Route 1: a recording with its raw points
good = True
for i in ids["s_pts"]:
    got = read(rows1[i]["depth"])
    good &= bool(np.array_equal(got, expected_points(i, "s_pts"))) and not samefile(by_id[i].depth, rows1[i]["depth"]) and not np.array_equal(got, read(by_id[i].depth))
ok(good, f"s_pts (raw points kept): every depth image of the run is exactly what the points give with the new calibration ({NF} pictures, one of them turned), and a new file, not the project's")
# Route 2: a recording without them
good = True
for i in ids["s_bare"]:
    srcd = read(by_id[i].depth)
    exp = lc.correct_depth(srcd, OLD, NEW, turns=by_id[i].turns)[0]
    good &= bool(np.array_equal(read(rows1[i]["depth"]), exp)) and not samefile(by_id[i].depth, rows1[i]["depth"])
ok(good, "s_bare (no raw points): every depth image is the old one done again from itself, exactly as lidar_calib does it (the turned one too)")
t_run, t_src = read(rows1[turned_pts]["depth"]), read(by_id[turned_pts].depth)
ok(t_run.shape == (W, H) and t_run.shape == t_src.shape and (t_run > 0).sum() > 1000, "the turned picture's new depth image is turned with it (640 rows, 480 columns) and has its dots")
# the others as they were
ok(all(samefile(by_id[i].depth, rows1[i]["depth"]) for i in ids["s_same"]), "s_same (made with this calibration): linked as it is, no new file")
ok(all(samefile(by_id[i].depth, rows1[i]["depth"]) for i in ids["s_odd"]), "s_odd (another shape): linked as it is")
ok(all(samefile(by_id[i].image, rows1[i]["image"]) for i in rows1), "every picture is linked as it is")
# the points of another recording are not used
good = True
for i in ids["s_bad"]:
    good &= bool(np.array_equal(read(rows1[i]["depth"]), lc.correct_depth(read(by_id[i].depth), OLD, NEW)[0]))
rep = fr1["calibration"]
ok(good and rep["sessions"]["s_bad"]["points_used"] is False and rep["sessions"]["s_bad"]["points_agree"] < 0.1, "s_bad: raw points that are not the ones its depth images were made from are not used (done from the depth image) and that is kept in the report")
ok(rep["sessions"]["s_pts"]["points_used"] is True and rep["sessions"]["s_pts"]["route1"] == NF and rep["sessions"]["s_bare"]["route2"] == NF and rep["sessions"]["s_same"]["action"] == "same" and
   rep["sessions"]["s_odd"]["action"] == "cannot" and "another shape" in rep["sessions"]["s_odd"]["why"], "the report says, for every recording, what was done and by which route")
ok(rep["fixed"] == 3 * NF and rep["route1"] == NF and rep["route2"] == 2 * NF and rep["id"] == NEW.id and rep["model"] == "fisheye" and rep["dots_out"] > 0, f"the report's totals: {rep['fixed']} depth images done again ({rep['route1']} from points, {rep['route2']} from the image)")
ok(out1["calibration"] == rep, "freeze_lidar returns the same report")
# one thread and six give the same files
same6 = all(np.array_equal(read(rows1[i]["depth"]), read(rows6[i]["depth"])) for i in rows1)
ok(same6 and fr6["calibration"]["fixed"] == rep["fixed"] and fr6["calibration"]["sessions"] == rep["sessions"], "one thread and six give the same depth images and the same report")
ok(not [f for base, _d, fs in os.walk(run1) for f in fs if f.endswith(".part")], "no half-written file is left in the run")
# the project is never touched
ok(tree_hash(tp.data_dir) == before, "the Annotator's project (pictures, depth images, raw points, manifest, sessions) is byte for byte the same after the runs")
ok(os.stat(by_id[ids["s_pts"][0]].depth).st_nlink >= 1 and not samefile(rows1[ids["s_pts"][0]]["depth"], by_id[ids["s_pts"][0]].depth), "and the run's corrected files are not links to it")
# the dots the new calibration reaches in the corners come only with the raw points
yy, xx = np.nonzero(read(rows1[ids["s_pts"][2]]["depth"]))
yb, xb = np.nonzero(read(rows1[ids["s_bare"][2]]["depth"]))
cs = int((np.hypot(xx - 296, yy - 217) > 330).sum())
cb = int((np.hypot(xb - 296, yb - 217) > 330).sum())
ok(cs > 20 and cb <= cs // 4, f"the corners (more than 330 px from the middle): {cs} dots where the raw points were kept, {cb} where only the depth image was")

# the camera of the frames
cam = fr1["camera"]
ok(cam["calibration"]["id"] == NEW.id and cam["calibration"]["fixed"] == rep["fixed"] and cam["calibration"]["route1"] == NF, "the camera of the run says the calibration that was used and how much it did")
sess = cam["sessions"]
ok(all(abs(sess[n]["camera_matrix"][0][0] - 236.0) < 1e-6 for n in ("s_pts", "s_bare", "s_same", "s_bad")) and sess["s_pts"]["calibrated"] and not sess["s_odd"]["calibrated"],
   "the recordings brought to the calibration have its focal length, the one that could not be is as it was")
ok(any("s_odd" in w and "not brought to the calibration" in w for w in cam["warnings"]) and not any("focal lengths" in w for w in cam["warnings"]),
   f"the recording that could not be corrected is a warning with the reason, and the old and new focal lengths are not: {cam['warnings']}")
plain = tp.lidar_camera(plan0)
ok(plain["calibration"] is None and not plain["sessions"]["s_pts"]["calibrated"], "without a calibration the camera is read as before")
ok(sess["s_pts"]["image_size"] == [W, H], "and a recording's picture size is its own")

# the statistics of the run are those of the corrected depth images
st_run = fr1["stats"]
ok(st_run["dots"] > 0 and st_run["dots"] != fr0["stats"]["dots"], f"the histogram of the run counts the corrected dots ({st_run['dots']:,} against {fr0['stats']['dots']:,} as recorded)")

# ---------------------------------------------------------------- the log of the job
import train_lidar_job as tj
lines = lc.result_text(rep)
ok(lines[0].startswith("calibration gimble_calibration.json (fisheye lens, 640x480, id " + NEW.id + ")"), "the log line names the calibration: " + lines[0][:150])
ok(any("depth images done again" in l and "15" in l for l in lines[:1]) and any("s_odd" in l and "WARNING" in l for l in lines) and any("s_bad" in l and "raw points do not match" in l for l in lines),
   "and says how many were done and from what, the recording that could not be, and the points that were not used: " + " | ".join(l[:80] for l in lines[1:4]))
ok(any("from the depth image alone" in l and "two directions" in l for l in lines), "and that the dots of the first lens that are on shared pixels may still be wrong")
run_dir = os.path.join(TMP, "joblog")
tj.make_selftest_job(run_dir, frames=24, size="baseline")
fp = os.path.join(run_dir, "lidar", "frames.json")
d = json.load(open(fp))
d["calibration"] = rep
json.dump(d, open(fp, "w"))
said = []
tj.run(json.load(open(os.path.join(run_dir, "job.json"))), said.append)
text = "\n".join(said)
ok("calibration gimble_calibration.json (fisheye lens" in text and "depth images done again" in text and text.index("depth images done again") < text.index("distance of the dots"),
   "the job prints what the calibration did, before the numbers of the dots")
run_dir2 = os.path.join(TMP, "joblog2")
tj.make_selftest_job(run_dir2, frames=24, size="baseline")
said2 = []
tj.run(json.load(open(os.path.join(run_dir2, "job.json"))), said2.append)
ok("depth images done again" not in "\n".join(said2), "a run with no calibration says nothing of one")

# ---------------------------------------------------------------- a calibration that cannot be used stops the run before anything is made
for what, path, words_ in (("a file that is gone", os.path.join(TMP, "gone.json"), "not there"), ("a file of another kind", os.path.join(TMP, "gimble_calibration.json.bak"), "not a Gimble calibration")):
    if what != "a file that is gone":
        json.dump({"hello": 1}, open(path, "w"))
    p_bad = tp.lidar_plan(dict(PRM, calibration=path))
    ok(p_bad["calibration"]["error"] and words_ in p_bad["calibration"]["error"], f"{what}: the plan carries the sentence ({p_bad['calibration']['error'][:80]})")
    try:
        tp.freeze_lidar(os.path.join(TMP, "run_bad"), p_bad)
        raised = None
    except ValueError as e:
        raised = str(e)
    ok(raised and words_ in raised and not os.path.exists(os.path.join(TMP, "run_bad", "lidar", "frames.json")), f"{what}: the run is not made")
try:
    tp.keep_calibration(os.path.join(TMP, "gimble_calibration.json.bak"))
    kept_bad = True
except ValueError as e:
    kept_bad = False
    kept_msg = str(e)
ok(not kept_bad and "not a Gimble calibration" in kept_msg, "keep_calibration refuses a file that is not a calibration, with the sentence")
ok(tree_hash(tp.data_dir) == before, "the project is still the same after all of it")

# a stopped run leaves nothing of a half-made picture
try:
    tp.freeze_lidar(os.path.join(TMP, "run_stop"), tp.lidar_plan(PC), None, lambda: True)
    stopped = False
except tc.Cancelled:
    stopped = True
ok(stopped and not [f for base, _d, fs in os.walk(os.path.join(TMP, "run_stop")) for f in fs if f.endswith(".part")], "stopping a run with a calibration chosen works and leaves no half-written file")
# the params
ok(tp.lidar_params({"calibration": None})["calibration"] == "" and tp.lidar_params({"calibration": kept})["calibration"] == kept and tc.LIDAR_DEFAULTS["calibration"] == "", "the calibration is a setting of the run: empty by default, a path when chosen")

print("\n" + ("ALL OK" if not FAILS else f"{len(FAILS)} FAILED:\n  " + "\n  ".join(FAILS)))
sys.exit(1 if FAILS else 0)
