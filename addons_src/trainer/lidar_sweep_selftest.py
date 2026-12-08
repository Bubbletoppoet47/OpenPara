"""lidar_sweep_selftest.py - the built-in test example of the LiDAR sweep (TRN-20): a sweep of three rows on made-up pictures of a flat ground, with no window and no recordings of yours, to find out
whether this computer can run a sweep before a real one is started.

    python lidar_sweep_selftest.py                       the Python that runs this file also trains (it needs torch)
    python lidar_sweep_selftest.py --python PATH         train with the Python at PATH (the one the Trainer is set to use)
    python lidar_sweep_selftest.py --keep                keep the folder it made (its path is printed)

It makes four made-up recordings in a new folder, a training project from them, and runs three rows through the same code the study window uses (lidar_sweep.run_case): two sizes' worth of settings
(Speck, 2 epochs; Speck, 1 epoch with Train on 2 and Score on 3), then the first row again (it must be KEPT, nothing trained), then a row with a size that does not exist (it must be REFUSED, in words).
It then reads the sweep folder back and prints the report that the sweep panel's Copy report button gives for a real sweep, with a verdict.  Send that report back.  Exit code 0 when every check passed.
A few seconds to a minute on a CPU; it needs numpy, Pillow and the Annotator's files (the add-ons folder next to this one), and torch in the training Python.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.join(os.path.dirname(HERE), "annotator", "app"), os.path.dirname(HERE)):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)

W, H, HORIZON = 64, 48, 20


def make_session(root, name, n):
    """A made-up recording of a flat ground in the Gimble's folder layout (the pictures, the depth images, index.csv, meta.json)."""
    import numpy as np
    from PIL import Image
    folder = os.path.join(root, "raw", name)
    os.makedirs(os.path.join(folder, "images"))
    os.makedirs(os.path.join(folder, "depth"))
    rng = np.random.default_rng(sum(map(ord, name)))
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(n):
        img = np.zeros((H, W, 3), np.uint8)
        img[:HORIZON] = (120, 160, 220)
        img[HORIZON:] = (90, 110, 80)
        img[HORIZON:, :, 1] += (np.arange(H - HORIZON)[:, None] * 2).astype(np.uint8)
        img += rng.integers(0, 6, img.shape, dtype=np.uint8)
        Image.fromarray(img).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=92)
        depth = np.zeros((H, W), np.uint16)
        for row in range(HORIZON + 2, H, 2):
            depth[row, ::3] = int(min(60000.0, 60000.0 / (row - HORIZON + 0.5)))                 # millimetres: a flat ground
        Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,100,100,1.0")
    with open(os.path.join(folder, "index.csv"), "w") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(folder, "meta.json"), "w") as f:
        json.dump({"image_size": [W, H], "camera_matrix": [[40.0, 0, W / 2], [0, 40.0, H / 2], [0, 0, 1]], "distortion": [0, 0, 0, 0, 0]}, f)
    return folder


def main(argv=None, out=print):
    ap = argparse.ArgumentParser(description="The built-in test example of the LiDAR sweep.")
    ap.add_argument("--python", default=sys.executable, help="the Python that trains (default: the one running this file)")
    ap.add_argument("--keep", action="store_true", help="keep the folder that is made")
    args = ap.parse_args(argv)
    checks = []

    def check(cond, text):
        checks.append((bool(cond), text))
        out(("ok    " if cond else "FAIL  ") + text)

    try:
        import numpy  # noqa: F401
        import PIL  # noqa: F401
        import lidar_sweep as sw
        import trainer_core as tc
    except ImportError as ex:
        out(f"FAIL  this Python cannot run the test: {ex}")
        return 1
    root = tempfile.mkdtemp(prefix="opara_sweep_selftest_")
    out(f"OpenPara LiDAR sweep: built-in test example   (work folder {root})")
    env = tc.check_env(args.python)
    shown = {k: env.get(k) for k in ("python", "torch", "cuda", "gpu") if env.get(k) not in (None, False, "")}
    out("training Python: " + ", ".join(f"{k} {v}" for k, v in shown.items()))
    problems = tc.env_problems(env, tc.model_types().get("lidar_net"), "n")[0]                  # (the LiDAR network needs torch, not ultralytics)
    check(not problems, "the training Python can train the LiDAR network" + ("" if not problems else ": " + "; ".join(problems)))
    if problems:
        return _end(root, args, checks, out)
    tp = tc.TrainingProject(os.path.join(root, "S.training"))
    tp.data.add_class("person")
    for name in ("ra", "rb", "rc", "rd"):
        tp.data.import_gimble_session(make_session(root, name, 16))
    prm = {"share": 25, "stride_train": 1, "stride_val": 1, "seed": 1, "epochs": 2, "batch": 4, "width": 64, "cores": 1, "weights": False}
    tp.set_settings({"model": {"type": "lidar_net", "size": "n", "params": dict(prm)}})
    before = json.dumps(tp.settings, sort_keys=True, default=str)
    snap = sw.snapshot(tp)
    check(snap["data"]["frames"] == 64 and snap["data"]["recordings"] == 4, f"the test project has {snap['data']['frames']} pictures in {snap['data']['recordings']} recordings")
    outdir, sweep = os.path.join(root, "out"), "selftest"
    meta = {"trainer": "built-in test example", "model": sw.LIDAR_LABEL, "size_in_the_trainer": snap["size"], "settings_in_the_trainer": snap["params"], "fixed_in_every_run": sw.ALWAYS,
            "data": snap["data"], "python": args.python, "varied": ["size", "epochs", "stride_train", "stride_val"]}
    sw.begin_sweep(outdir, sweep, meta)
    rows = [{"size": "Speck", "epochs": "2", "stride_train": "1", "stride_val": "1"}, {"size": "Speck", "epochs": "1", "stride_train": "2", "stride_val": "3"}]
    recs = []
    for i, vals in enumerate(rows, 1):
        t0 = time.time()
        rec = sw.run_case(tp, vals, index=i, out_root=outdir, sweep=sweep, python=args.python, me_name="selftest", progress=lambda t: None, cancel=lambda: False, base=snap, poll=0.5)
        recs.append(rec)
        check(rec["status"] == "ok", f"row {i} ran as a Trainer run ({time.time() - t0:.0f} s)" + ("" if rec["status"] == "ok" else f": {rec.get('error')}"))
    sw.update_sweep_files(outdir, sweep)
    t0 = time.time()
    again = sw.run_case(tp, rows[0], index=1, out_root=outdir, sweep=sweep, python=args.python, me_name="selftest", progress=lambda t: None, cancel=lambda: False, base=snap, poll=0.5)
    check(again.get("resumed") and again["status"] == "ok" and time.time() - t0 < 10, f"the first row again is KEPT and nothing is trained ({time.time() - t0:.1f} s)")
    try:
        sw.effective(snap["params"], snap["size"], {"size": "Huge"})
        check(False, "a size that does not exist is refused")
    except ValueError as ex:
        check("Huge" in str(ex) and "Speck" in str(ex), f"a size that does not exist is REFUSED, in words: {ex}")
    check(json.dumps(tp.settings, sort_keys=True, default=str) == before, "the Trainer's settings are exactly as they were")
    check(not os.listdir(tp.runs_dir) if os.path.isdir(tp.runs_dir) else True, "the project's runs folder has nothing of the sweep")
    text, problems = sw.report_text(os.path.join(outdir, sweep), header=[f"test example, Python {sys.version.split()[0]}, " + ", ".join(f"{k} {v}" for k, v in shown.items() if k != "python")])
    check(not problems, "the report finds nothing wrong" + ("" if not problems else ": " + "; ".join(problems)))
    out("")
    out(text)
    return _end(root, args, checks, out)


def _end(root, args, checks, out):
    bad = [t for ok_, t in checks if not ok_]
    out("SELFTEST PASSED" if not bad else f"SELFTEST FAILED: {len(bad)} of {len(checks)} checks")
    if args.keep:
        out(f"kept: {root}")
    else:
        shutil.rmtree(root, ignore_errors=True)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
