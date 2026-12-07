import faulthandler; faulthandler.dump_traceback_later(600, exit=True)
"""The SLAM option of the Trainer's LiDAR run (TRN-15: addons_src/trainer/lidar_slam.py, slam_engine/, trainer_core.py).

What it checks, with three made-up recordings of one made-up room (two train, one is held out) written the way the Annotator keeps them (a manifest, pictures, depth images, a meta.json
per recording; the room and the walk are tests_support/slam_synth.py):
- the settings: "slam" is off and the cutoff 0.75 unless chosen; a made-up word means off, a cutoff outside 0 to 1 is held to 0 or 1, a word that is not a number means 0.75; no other
  setting of a run changes when the SLAM option is chosen
- importing the Trainer does not load the SLAM module (nothing of it runs unless the option is on); the engine is found beside lidar_slam.py (or where OPENPARA_SLAM_ENGINE says) and a
  Trainer without it says so in a sentence that names the folder
- the words the Data page shows (and nothing when the option is off)
- a run frozen with the option OFF is exactly the run the Trainer always froze (the report says nothing: slam is None)
- a run frozen with it ON: the maps are made the first time (the whole recording is placed, not only the pictures the Stride chose), the TRAINING frames get the map's dots added, every
  dot the frame had is where it was (after the calibration), the HELD-OUT frames are the very files as recorded, a frame that got dots is a new file (the project's depth images are never
  written through: the project is byte for byte the same afterwards), the report says what was added; a second run reads the kept maps; a recording with no camera numbers is left as it
  was and says why
python test_trainer_slam.py"""
import hashlib
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TR = os.path.join(HERE, "addons_src", "trainer")
ENGINE = os.path.join(TR, "slam_engine")
TMP = os.environ.get("OPARA_TEST_SLAM_TMP") or tempfile.mkdtemp()                                  # (the helper processes load this file again: they use the same folder)
os.environ["OPARA_TEST_SLAM_TMP"] = TMP
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
os.environ.pop("OPENPARA_SLAM_ENGINE", None)
sys.path.insert(0, TR)
import numpy as np
from PIL import Image

import lidar_calib as lc
import trainer_core as tc

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for blk in iter(lambda: fh.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def tree_hash(root):
    h = hashlib.md5()
    for r, _d, names in sorted(os.walk(root)):
        for n in sorted(names):
            p = os.path.join(r, n)
            h.update(os.path.relpath(p, root).encode() + md5(p).encode())
    return h.hexdigest()


def main():
    """(In a function, and run only as the main program: the engine's several-at-a-time work starts new processes, which load this file again.)"""
    # ---------------------------------------------------------------- nothing of it is loaded until it is asked for
    ok("lidar_slam" not in sys.modules, "importing the Trainer does not load the SLAM module (nothing of it runs unless the option is on)")
    ok(os.path.isdir(ENGINE) and all(os.path.isfile(os.path.join(ENGINE, f)) for f in ("st_core.py", "st_dots.py", "st_run.py", "st_product.py", "st_project.py", "st_vo.py")),
       "the six engine files are in the add-on's slam_engine folder")
    ls = tc.lidar_slam()
    ok(ls.engine_dir() == ENGINE or os.path.samefile(ls.engine_dir(), ENGINE), f"the engine is found beside lidar_slam.py: {ls.engine_dir()}")
    old_here = ls.HERE
    try:
        ls.HERE = TMP
        ok(ls.engine_dir() == "", "a Trainer without the engine finds none")
        try:
            ls.engine()
            said = ""
        except ValueError as e:
            said = str(e)
        ok("slam_engine" in said and "Install the Trainer add-on again" in said, f"and says so in a sentence that names the folder: {said[:90]!r}")
    finally:
        ls.HERE = old_here


    # ---------------------------------------------------------------- the settings
    def tpj(params=None):
        tp = object.__new__(tc.TrainingProject)
        tp.meta = {"settings": {"model": {"params": dict(params or {})}}}
        return tp


    ok(tc.LIDAR_DEFAULTS["slam"] == "off" and tc.LIDAR_DEFAULTS["slam_cutoff"] == 0.75, "the defaults: off, cutoff 0.75")
    p = tpj().lidar_params()
    ok((p["slam"], p["slam_cutoff"]) == ("off", 0.75), "a project with no setting gets the defaults")
    p = tpj({"slam": "ADD", "slam_cutoff": "0.4"}).lidar_params()
    ok((p["slam"], p["slam_cutoff"]) == ("add", 0.4), "add is read in any case and a cutoff given as text is read")
    p = tpj({"slam": "yes please", "slam_cutoff": 7}).lidar_params()
    ok((p["slam"], p["slam_cutoff"]) == ("off", 1.0), "a made-up word means off and a cutoff above 1 is held to 1")
    ok(tpj({"slam": "add", "slam_cutoff": -3}).lidar_params()["slam_cutoff"] == 0.0, "a cutoff below 0 is held to 0")
    ok(tpj({"slam": "add", "slam_cutoff": "x"}).lidar_params()["slam_cutoff"] == 0.75, "a cutoff that is not a number is 0.75")
    ok(tpj({"slam": None}).lidar_params()["slam"] == "off", "None means off")
    a = tpj({"stride_train": 7, "share": 33, "calibration": "", "weight_decay": "moderate"}).lidar_params()
    b = tpj({"stride_train": 7, "share": 33, "calibration": "", "weight_decay": "moderate", "slam": "add"}).lidar_params()
    ok(all(a[k] == b[k] for k in a if k != "slam") and (a["stride_train"], a["share"], a["weight_decay"]) == (7, 33, "moderate"), "choosing the option changes no other setting of the run")

    # ---------------------------------------------------------------- the words of the Data page
    from collections import namedtuple
    F = namedtuple("F", "id session")
    frames = [F("a1", "r1"), F("a2", "r1"), F("b1", "r2"), F("v1", "r3")]
    assign = {"a1": "train", "a2": "train", "b1": "train", "v1": "val"}
    ok(ls.plan_text({"frames": frames, "assign": assign, "params": {"slam": "off"}}) == [], "with the option off the Data page says nothing of it")
    t = ls.plan_text({"frames": frames, "assign": assign, "params": {"slam": "add", "slam_cutoff": 0.6}})
    ok(len(t) == 1 and all(w in t[0] for w in ("3 training frames", "2 recordings", "0.60", "held-out")), f"with it on it says how many frames and recordings, the cutoff, and that held-out frames are left alone: {t}")

    # ---------------------------------------------------------------- a run's frozen copy, without and with the map's dots
    sys.path.append(ENGINE)                                                                          # st_core, st_synth's partner (the Trainer's own lidar_calib is first on the path)
    sys.path.insert(0, os.path.join(HERE, "tests_support"))
    import slam_synth as ss

    lens = ss.default_lens()
    walks = {"rec_a": ss.Walk(n=30, seed=3, rgb=True), "rec_b": ss.Walk(n=30, seed=7, rgb=True), "rec_v": ss.Walk(n=16, seed=11, rgb=True)}
    proj = os.path.join(TMP, "annotator")
    IMAGES, DEPTH, SESSIONS = (os.path.join(proj, "images"), os.path.join(proj, "depth"), os.path.join(proj, "sessions"))
    for d in (IMAGES, DEPTH, SESSIONS):
        os.makedirs(d)
    man = {}
    for name, w in walks.items():
        for k in range(w.n):
            dep, img = w.frame(k)
            uid = f"{name}_{k:04d}"
            Image.fromarray(img).save(os.path.join(IMAGES, uid + ".jpg"), quality=92)
            Image.fromarray(dep.astype(np.uint16)).save(os.path.join(DEPTH, uid + ".png"))
            man[uid] = {"has_depth": True, "session_id": name, "sample_index": k + 1, "time_unix": 1.8e9 + k / 8.0, "width": 640, "height": 480, "quarter_turns_cw": 0, "annotated": False}
    R, T = np.eye(3), np.array([0.0, 0.0, 0.0])
    lj = lens.to_json()
    other = json.loads(json.dumps(lj))                                                               # rec_b was made with a lens a little off the chosen one: its depth images are done again
    other["camera_matrix"][0][0] *= 1.02
    other["camera_matrix"][1][1] *= 1.02
    other["camera_matrix"][0][2] += 2.0
    for name, lens_json in (("rec_a", lj), ("rec_b", other), ("rec_v", lj)):
        os.makedirs(os.path.join(SESSIONS, name))
        with open(os.path.join(SESSIONS, name, "meta.json"), "w") as fh:
            json.dump({"image_size": [640, 480], "calibration": {"id": "cal-" + name, "lens": lens_json, "R_camera_from_lidar": R.tolist(), "t_camera_from_lidar_m": T.tolist()}}, fh)
    CAL = os.path.join(TMP, "gimble_calibration.json")
    with open(CAL, "w") as fh:
        json.dump({"format": lc.FORMAT, "id": "chosen", "note": "chosen", "lens": lj, "R_camera_from_lidar": R.tolist(), "t_camera_from_lidar_m": T.tolist()}, fh)


    class Data:
        manifest = {"images": man}
        classes = []
        sessions_dir = SESSIONS

        def image_path(self, i):
            return os.path.join(IMAGES, i + ".jpg")

        def depth_path(self, i):
            return os.path.join(DEPTH, i + ".png")


    data = Data()
    tp = object.__new__(tc.TrainingProject)
    tp.root = os.path.join(TMP, "training")
    os.makedirs(tp.root)
    tp.lidar_source = lambda: data
    tp.data = data
    PARAMS = {"share": 20, "seed": 0, "stride_train": 3, "stride_val": 2, "calibration": CAL, "slam": "add", "slam_cutoff": 0.3, "cores": 2}
    tp.meta = {"settings": {"model": {"params": PARAMS}, "lidar_pins": {"rec_a": "train", "rec_b": "train", "rec_v": "val"}}}
    SOURCE_HASH = tree_hash(proj)


    def plan(**over):
        prm = dict(PARAMS)
        prm.update(over)
        return tp.lidar_plan(prm)


    def read(path):
        with Image.open(path) as im:
            return np.array(im).astype(np.uint16)


    pl = plan()
    tr = [f for f in pl["frames"] if pl["assign"][f.id] == "train"]
    va = [f for f in pl["frames"] if pl["assign"][f.id] == "val"]
    ok({f.session for f in tr} == {"rec_a", "rec_b"} and {f.session for f in va} == {"rec_v"} and len(tr) == 20, f"the plan is the one the strides chose: {len(tr)} training frames of 2 recordings, the third held out")
    ok(pl["calibration"]["sessions"]["rec_a"]["action"] == "same" and pl["calibration"]["sessions"]["rec_b"]["action"] == "fix", "rec_a was made with the chosen calibration, rec_b was not")

    # -- off: the frozen copy the Trainer always made
    out_off = tp.freeze_lidar(os.path.join(TMP, "run_off"), plan(slam="off"), None, None)
    with open(os.path.join(TMP, "run_off", "lidar", "frames.json")) as fh:
        fr_off = json.load(fh)
    ok(out_off["slam"] is None and fr_off["slam"] is None, "with the option off the run says nothing of SLAM")
    ok(all(md5(r["depth"]) == md5(data.depth_path(r["id"])) for r in fr_off["train"] if r["session"] == "rec_a"), "and a recording made with the chosen calibration is linked as recorded")
    ref = {r["id"]: read(r["depth"]) for r in fr_off["train"]}                                       # what the own dots are after the calibration, once

    # -- on
    shutil.rmtree(os.path.join(tp.root, "slam_maps"), ignore_errors=True)
    steps = []
    sd = tc.lidar_slam().prepare(tp, pl, lambda d, t: steps.append((d, t)), None)
    ok({s: v["maps"] for s, v in sd.status.items()} == {"rec_a": "made", "rec_b": "made"}, f"the maps of the two training recordings were made (the held-out one was not looked at): {[(s, v['maps']) for s, v in sd.status.items()]}")
    ok(bool(steps) and steps[-1] == (2, 2), f"the progress ended at 2 of 2 recordings: {steps[-1:]}")
    ok(os.path.isdir(os.path.join(tp.root, "slam_maps")), "the maps are kept in the project's slam_maps folder")
    ok(sd.sources["rec_a"][0].count() == 30, "the whole recording placed the map, not only the pictures the stride chose")
    out = tp.freeze_lidar(os.path.join(TMP, "run_on"), pl, None, None, slam=sd)
    rep = out["slam"]
    ok(rep["changed"] > 5 and rep["added_dots"] > 1000 and rep["cutoff"] == 0.3, f"the report says what was added: {rep['changed']} frames changed, {rep['added_dots']} dots, cutoff {rep['cutoff']}")
    ok("rec_v" not in rep["recordings"], "the held-out recording is not in the report: not touched, not even looked at")
    with open(os.path.join(TMP, "run_on", "lidar", "frames.json")) as fh:
        frames_on = json.load(fh)
    ok(frames_on["slam"]["changed"] == rep["changed"], "the run's frames.json keeps the same report")
    changed, same_own, never_fewer, got = 0, True, True, []
    for r in frames_on["train"]:
        new, old = read(r["depth"]), ref[r["id"]]
        if int((new > 0).sum()) > int((old > 0).sum()):
            got.append(r)
        same_own = same_own and bool(np.array_equal(new[old > 0], old[old > 0]))
        never_fewer = never_fewer and int((new > 0).sum()) >= int((old > 0).sum())
        changed += int((new > 0).sum() > (old > 0).sum())
    ok(same_own, "every dot a training frame had is exactly where it was (own dots are never moved or removed)")
    ok(never_fewer and changed == rep["changed"], f"a training frame never has fewer dots, and {changed} have more, as the report says")
    ok(all(md5(r["depth"]) == md5(data.depth_path(r["id"])) for r in frames_on["val"]), "the held-out frames are the very files as recorded")
    ok(tree_hash(proj) == SOURCE_HASH, "the project's own files are byte for byte the same afterwards (links replaced, never written through)")
    ok(bool(got) and not any(os.path.samefile(r["depth"], data.depth_path(r["id"])) for r in got), "a frame that got dots is a new file in the run, not a link to the project's depth image")

    # -- the second run reads the kept maps
    sd2 = tc.lidar_slam().prepare(tp, pl, None, None)
    ok({s: v["maps"] for s, v in sd2.status.items()} == {"rec_a": "kept", "rec_b": "kept"} and sd2.seconds < 60, f"a second run reads the kept maps ({sd2.seconds:.1f} s)")

    # -- a recording whose camera numbers are gone
    pl2 = plan(calibration="")
    pl2["calibration"] = None
    meta_b = os.path.join(SESSIONS, "rec_b", "meta.json")
    os.rename(meta_b, meta_b + ".off")
    try:
        sd3 = tc.lidar_slam().prepare(tp, pl2, None, None)
    finally:
        os.rename(meta_b + ".off", meta_b)
    ok(sd3.status["rec_b"]["maps"] == "no lens" and "no lens" in sd3.status["rec_b"]["why"], f"a recording with no camera numbers has no map and says why: {sd3.status['rec_b']}")
    ok(sd3.status["rec_a"]["maps"] in ("made", "kept"), "the other recording is not held up by it")
    f = next(f for f in pl2["frames"] if f.session == "rec_b" and pl2["assign"][f.id] == "train")
    dest = os.path.join(TMP, "x.png")
    shutil.copyfile(f.depth, dest)
    ok(not sd3.add(f, dest) and md5(dest) == md5(f.depth), "its frames get nothing added and stay exactly as they were")

    shutil.rmtree(TMP, ignore_errors=True)
    print("FAILED: " + "; ".join(FAILS) if FAILS else "trainer SLAM option: all passed")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
