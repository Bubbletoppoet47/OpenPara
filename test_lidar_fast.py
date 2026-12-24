import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
"""The fast way the LiDAR network gets its data ready (lidar_data.py, trainer_core.py, lidar_net.py, train_lidar_job.py).

What it checks: the number of threads and loader processes (automatic by the computer's cores, or the number asked for, kept inside its limits); par_iter gives the results in the order of the
items, really works on several at once, never works far ahead, passes an error on where that item's result is wanted, and is a plain loop with one thread; existing_paths lists a folder ONCE
when most of its files are wanted and looks up single files otherwise, with the same answer either way, and does not fall over a folder that is not there; a run CHOOSES its pictures from the
manifest first and looks only at the files of the pictures it chose (a skipped picture's files are never touched), the choice is the same as the plain allocation of the manifest's list, a chosen
picture with a file gone is left out and said ("missing"), and the same for any number of threads; the frames are linked with several threads into the same frames.json in the same order, stop
works, the timings are filled; the dot counting, the weights and the baseline give the same numbers with one thread and with many; the held-out score of a network is the same with one thread,
with many, and with a loader kept between epochs; the run log says how long getting the frames ready took.
python test_lidar_fast.py"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
ADD = os.path.join(HERE, "addons_src")
for p in (HERE, os.path.join(ADD, "annotator", "app"), os.path.join(ADD, "trainer")):
    sys.path.insert(0, p)
import numpy as np
from PIL import Image

import lidar_data as ld
import trainer_core as tc
import train_lidar_job as tj

# Windows starts each worker process of a DataLoader by running this file again (as "__mp_main__"): the imports above are all a worker needs,
# the test itself runs only in the process that was started.
if __name__ == "__main__":
    FAILS = []


    def ok(cond, text):
        print(("ok   " if cond else "FAIL ") + text, flush=True)
        if not cond:
            FAILS.append(text)


    def same(a, b):
        def fix(x):
            return x.tolist() if hasattr(x, "tolist") else float(x)
        return json.dumps(a, sort_keys=True, default=fix) == json.dumps(b, sort_keys=True, default=fix)


    # ---------------------------------------------------------------- how many threads and processes
    real_count = os.cpu_count
    try:
        seen = {}
        for c in (1, 2, 4, 6, 8, 12, 16, 32):
            os.cpu_count = lambda c=c: c
            seen[c] = (ld.io_threads(), ld.loader_workers())
        ok([seen[c][0] for c in (1, 2, 4, 6, 8, 12, 16, 32)] == [4, 4, 4, 6, 8, 12, 16, 16], f"threads for files, automatic: the cores of the computer, at least 4 and at most 16: {[seen[c][0] for c in sorted(seen)]}")
        ok([seen[c][1] for c in (1, 2, 4, 6, 8, 12, 16, 32)] == [1, 2, 4, 4, 4, 8, 12, 12], f"loader processes, automatic: 4 on a small computer, cores minus 4 above that, at most 12 (16 cores: 12): {[seen[c][1] for c in sorted(seen)]}")
        os.cpu_count = lambda: None
        ok(ld.io_threads() == 4 and ld.loader_workers() == 1, "a computer that does not say how many cores it has gets the small numbers")
    finally:
        os.cpu_count = real_count
    ok(ld.io_threads(6) == 6 and ld.loader_workers(6) == 6, "the number asked for is used as it is, for the threads and for the loader processes")
    ok(ld.loader_workers(100) == 32 and ld.io_threads(100) == 64 and ld.cores_of(100) == 64, "and held inside its limits (64 cores asked for; 32 loader processes at most)")
    ok(all(ld.cores_of(v) == 0 for v in (0, None, "", "x", -3, "-1")), "0, nothing, text and a negative number all mean automatic")
    ok(ld.cores_of("5") == 5 and ld.cores_of(5.6) == 6, "a number typed as text, or with a fraction, is rounded to a whole number")

    # ---------------------------------------------------------------- par_iter
    order = list(range(40))


    def slow(x):
        time.sleep(0.002 * (x % 5))
        return x * x


    ok(list(ld.par_iter(slow, order, 6)) == [x * x for x in order], "many threads give the results in the order of the items")
    ok(list(ld.par_iter(slow, [], 4)) == [] and list(ld.par_iter(slow, [3], 4)) == [9], "nothing, and one item, are fine")
    main_id = threading.get_ident()
    ok(set(ld.par_iter(lambda x: threading.get_ident(), range(5), 1)) == {main_id}, "one thread is a plain loop in the thread that asked")
    lock = threading.Lock()
    now = [0]
    peak = [0]


    def counted(x):
        with lock:
            now[0] += 1
            peak[0] = max(peak[0], now[0])
        time.sleep(0.03)
        with lock:
            now[0] -= 1
        return x


    list(ld.par_iter(counted, range(24), 4))
    ok(2 <= peak[0] <= 4, f"files really are worked on at the same time, and never more than the threads asked for: {peak[0]} at most at once")
    started = []


    def mark(x):
        started.append(x)
        return x


    gen = ld.par_iter(mark, range(1000), 2)
    first = next(gen)
    time.sleep(0.1)
    ok(first == 0 and len(started) <= 2 * 3 + 2, f"it works only a few items ahead of the one that is wanted ({len(started)} started of 1000), not through everything at once")
    gen.close()


    def boom(x):
        if x == 7:
            raise ValueError("seven")
        return x


    got = []
    try:
        for r in ld.par_iter(boom, range(20), 4):
            got.append(r)
        err = None
    except ValueError as e:
        err = str(e)
    ok(err == "seven" and got == list(range(7)), f"an error comes out where the result of that item is wanted, after the ones before it: {got}, {err}")

    # ---------------------------------------------------------------- existing_paths
    base = os.path.join(TMP, "dirs")
    os.makedirs(os.path.join(base, "a"))
    os.makedirs(os.path.join(base, "b"))
    for k in range(100):
        open(os.path.join(base, "a", f"{k:04d}.png"), "wb").close()
    for k in range(0, 100, 2):
        open(os.path.join(base, "b", f"{k:04d}.png"), "wb").close()
    calls = {"exists": [], "scandir": []}
    real_exists, real_scandir = os.path.exists, os.scandir


    def spy_exists(p):
        calls["exists"].append(p)
        return real_exists(p)


    def spy_scandir(p=".", *a):
        calls["scandir"].append(p)
        return real_scandir(p, *a)


    def watched(fn):
        calls["exists"].clear()
        calls["scandir"].clear()
        os.path.exists, os.scandir = spy_exists, spy_scandir
        try:
            return fn()
        finally:
            os.path.exists, os.scandir = real_exists, real_scandir


    wanted = [os.path.join(base, "a", f"{k:04d}.png") for k in range(100)] + [os.path.join(base, "b", f"{k:04d}.png") for k in range(100)] + [os.path.join(base, "c", "0000.png")]
    truth = {p for p in wanted if real_exists(p)}
    got = watched(lambda: ld.existing_paths(wanted, workers=4, universe=201))
    ok(got == truth and len(truth) == 150, f"the files that exist are told from the lists of the folders: {len(got)} of {len(wanted)}")
    mine = [p for p in calls["exists"] if p.startswith(base)]
    ok(len(calls["scandir"]) == 2 and not [p for p in mine if p.endswith(".png") and "c" + os.sep not in p], f"a folder that most of the pictures are wanted from is listed once ({len(calls['scandir'])} folders listed) and its files are not looked up one by one")
    few = [os.path.join(base, "a", f"{k:04d}.png") for k in (3, 4, 5)] + [os.path.join(base, "b", "0001.png")]
    got = watched(lambda: ld.existing_paths(few, workers=4, universe=100000))
    ok(got == {few[0], few[1], few[2]} and len(calls["scandir"]) == 0 and len(calls["exists"]) == 4, f"a few files out of very many are looked up one by one, no folder is listed: {len(calls['exists'])} lookups")
    got = ld.existing_paths(wanted, workers=1)
    ok(got == truth, "without the number of pictures, every file is looked up (and the answer is the same)")
    ok(ld.existing_paths([], 4, universe=10) == set() and ld.existing_paths([os.path.join(base, "nowhere", "x.png")], 4, universe=1) == set(), "nothing wanted, and a folder that is not there, give nothing")
    ok(ld.existing_paths(wanted, 8, universe=201) == ld.existing_paths(wanted, 1, universe=10 ** 9), "listing and looking up give the same answer")

    # ---------------------------------------------------------------- a made-up project: three recordings
    W, H = 32, 24


    def make_session(name, n):
        folder = os.path.join(TMP, "raw", name)
        os.makedirs(os.path.join(folder, "images"))
        os.makedirs(os.path.join(folder, "depth"))
        lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
        for k in range(n):
            Image.fromarray(np.full((H, W, 3), 60 + k, np.uint8)).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=90)
            depth = np.zeros((H, W), np.uint16)
            depth[0:H:3, 0:W:3] = 4000 + 10 * k
            Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
            lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,100,100,1.0")
        open(os.path.join(folder, "index.csv"), "w").write("\n".join(lines) + "\n")
        json.dump({"image_size": [W, H], "camera_matrix": [[30.0, 0, W / 2], [0, 30.0, H / 2], [0, 0, 1]], "distortion": [0, 0, 0, 0, 0]}, open(os.path.join(folder, "meta.json"), "w"))
        return folder


    tp = tc.TrainingProject(os.path.join(TMP, "F.training"))
    tp.data.add_class("person")
    for name in ("ra", "rb", "rc", "rd"):
        tp.data.import_gimble_session(make_session(name, 30))
    PRM = {"share": 25, "stride_train": 3, "stride_val": 2, "seed": 1, "cores": 3}
    tp.set_settings({"model": {"type": "lidar_net", "size": "baseline", "params": dict(PRM)}})
    listed = ld.listed_frames(tp.lidar_data_project(), paths=True)
    ok(len(listed) == 120 and all(f.image and f.depth for f in listed), f"the manifest lists {len(listed)} pictures with the paths their files have")
    ok(all(not f.image and not f.depth for f in ld.listed_frames(tp.lidar_data_project())), "and without `paths` it lists them with no path (nothing needs one)")
    want_assign, want_info = ld.allocate_frames(listed, 0.25, 1, 3, 2, pins=tp.lidar_pins())

    # the choice is made first, from the list, and only the chosen files are looked at
    plan = tp.lidar_plan(PRM)
    chosen = [f for f in listed if want_assign[f.id] in ("train", "val")]
    skipped = [f for f in listed if want_assign[f.id] not in ("train", "val")]
    ok(plan["assign"] == want_assign and plan["split"]["train"] == want_info["train"] and plan["split"]["val"] == want_info["val"],
       f"the choice is the plain allocation of the manifest's list (same strides, same held-out recordings): {want_info['train']} train, {want_info['val']} held out of {len(listed)}")
    ok(len(skipped) > 0 and len(chosen) < len(listed), f"{len(skipped)} pictures are skipped by the strides")
    sparse = dict(PRM, stride_train=10, stride_val=10)
    s_assign, _s_info = ld.allocate_frames(listed, 0.25, 1, 10, 10, pins=tp.lidar_pins())
    s_chosen = [f for f in listed if s_assign[f.id] in ("train", "val")]
    s_skipped = [f for f in listed if s_assign[f.id] not in ("train", "val")]
    sp = watched(lambda: tp.lidar_plan(sparse))
    looked = [p for p in calls["exists"] if p.startswith(TMP)]
    need = {p for f in s_chosen for p in (f.image, f.depth)}
    ok(sp["assign"] == s_assign and 0 < len(s_chosen) < len(listed) // 4, f"a few pictures chosen (one in ten of the training recordings and the held-out ones): {len(s_chosen)} of {len(listed)}")
    ok(set(looked) == need and len(looked) == len(need) and not calls["scandir"], f"only the files of the {len(s_chosen)} chosen pictures were looked at, each once ({len(looked)} lookups), no folder was listed")
    ok(not ({p for f in s_skipped for p in (f.image, f.depth)} & set(looked)), "a skipped picture's files were never touched")
    dense = watched(lambda: tp.lidar_plan(dict(PRM, stride_train=1, stride_val=1)))
    ok(len(calls["scandir"]) == 2 and not [p for p in calls["exists"] if p.startswith(TMP)], f"when most of the pictures are chosen the two folders are listed once each, not looked up file by file ({calls['scandir']})")
    t = plan["timing"]
    ok(t["listed"] == 120 and t["chosen"] == len(chosen) and t["threads"] == 3 and t["choose_s"] >= 0 and t["look_s"] >= 0, f"the plan carries its timings: {t}")
    ok(plan["split"].get("missing") is None and len(plan["frames"]) == 120, "nothing missing, nothing said")

    # a chosen picture whose file is gone is left out and said; a skipped one that is gone is not noticed (it is not used)
    gone_train = next(f for f in chosen if want_assign[f.id] == "train")
    gone_val = next(f for f in chosen if want_assign[f.id] == "val")
    gone_skip = skipped[0]
    os.remove(gone_train.depth)
    os.remove(gone_val.image)
    os.remove(gone_skip.depth)
    for cores in (1, 6):
        prm = dict(PRM, cores=cores)
        p2 = tp.lidar_plan(prm)
        ok(p2["assign"][gone_train.id] == "missing" and p2["assign"][gone_val.id] == "missing" and p2["assign"][gone_skip.id] == want_assign[gone_skip.id], f"{cores} thread(s): the chosen pictures with a file gone are 'missing'; the skipped one is not looked at")
        ok(p2["split"]["missing"] == 2 and p2["split"]["train"] == want_info["train"] - 1 and p2["split"]["val"] == want_info["val"] - 1 and "2 of the chosen pictures lack" in p2["split"]["note"],
           f"{cores} thread(s): two pictures left out of their sides and counted: {p2['split']['train']} train, {p2['split']['val']} held out, note '{p2['split']['note']}'")
        ok(all(p2["assign"][f.id] == want_assign[f.id] for f in listed if f.id not in (gone_train.id, gone_val.id)), f"{cores} thread(s): every other picture goes where it went before")
        ok(gone_train.id not in {f.id for f in p2["frames"]} and gone_val.id not in {f.id for f in p2["frames"]} and len(p2["frames"]) == 118, f"{cores} thread(s): the pictures that are gone are not in the frames")
    nf = ld.frames_of(tp.lidar_data_project(), workers=4)
    ok(len(nf) == 117 and gone_skip.id not in {f.id for f in nf}, "frames_of (the window that browses every picture) still looks for every file and leaves out all three")
    ok(sorted(ld.missing_frames(listed, want_assign, 4)) == sorted([gone_train.id, gone_val.id]), "missing_frames names the chosen pictures that lack a file, and no other")
    ok(ld.missing_frames(listed, want_assign, 4, sides=("val",)) == [gone_val.id], "it can look at one side only")
    # ---------------------------------------------------------------- freezing the frames into a run folder, many at a time
    good = tp.lidar_plan(dict(PRM, cores=1))
    plan6 = tp.lidar_plan(dict(PRM, cores=6))
    progress = []
    out1 = tp.freeze_lidar(os.path.join(TMP, "run1"), good, lambda d, t: progress.append((d, t)))
    out6 = tp.freeze_lidar(os.path.join(TMP, "run6"), plan6)


    def rel(d, dest):
        return json.loads(json.dumps(d).replace(dest.replace("\\", "\\\\"), "<run>"))


    f1 = json.load(open(os.path.join(TMP, "run1", "lidar", "frames.json"), encoding="utf-8"))
    f6 = json.load(open(os.path.join(TMP, "run6", "lidar", "frames.json"), encoding="utf-8"))
    ok(out1["train"] == out6["train"] == good["split"]["train"] and out1["val"] == out6["val"] == good["split"]["val"], f"{out1['train']} train and {out1['val']} held-out frames linked, with one thread and with six")
    ok(rel(f1["train"], os.path.join(TMP, "run1")) == rel(f6["train"], os.path.join(TMP, "run6")) and rel(f1["val"], os.path.join(TMP, "run1")) == rel(f6["val"], os.path.join(TMP, "run6")),
       "the rows of frames.json are the same and in the same order with one thread and with six")
    ok(same(f1["stats"], f6["stats"]), "and so is the histogram of the dots of the training frames")
    rows_all = f1["train"] + f1["val"]
    ok(all(os.path.isfile(r["image"]) and os.path.isfile(r["depth"]) for r in rows_all) and len(rows_all) == len(good["frames"]) - len([1 for f in good["frames"] if good["assign"][f.id] not in ("train", "val")]),
       "every chosen frame has its picture and depth image in the run folder, and no frame that was skipped is copied")
    src = {f.id: f for f in good["frames"]}
    linked = sum(os.stat(r["image"]).st_ino == os.stat(src[r["id"]].image).st_ino for r in rows_all)
    ok(linked == len(rows_all) or os.path.getsize(rows_all[0]["image"]) == os.path.getsize(src[rows_all[0]["id"]].image), f"the files are hard-linked where the disk allows ({linked} of {len(rows_all)}), else copied")
    ok(progress and progress[-1][1] == len(rows_all) and all(0 <= d < t for d, t in progress) and [d for d, _ in progress] == sorted(d for d, _ in progress), f"progress is told as it goes ({len(progress)} times), from 0 up, of {len(rows_all)}")
    tm = out6["timing"]
    ok(tm["threads"] == 6 and tm["link_s"] >= 0 and tm["stats_s"] >= 0 and out1["timing"]["threads"] == 1, f"the timings of freezing are filled: {tm}")
    try:
        tp.freeze_lidar(os.path.join(TMP, "run_stop"), good, None, lambda: True)
        stopped = False
    except tc.Cancelled:
        stopped = True
    ok(stopped, "stop is asked while the frames are linked, and the run is cancelled")

    # ---------------------------------------------------------------- reading dots with many threads gives the same numbers
    folder = os.path.join(TMP, "job")
    job = tj.make_selftest_job(folder, frames=24, size="baseline")
    fr = json.load(open(os.path.join(folder, "lidar", "frames.json"), encoding="utf-8"))
    frames_t = [tj.frame_of(r) for r in fr["train"]]
    frames_v = [tj.frame_of(r) for r in fr["val"]]
    ok(same(ld.range_stats(frames_t, workers=1), ld.range_stats(frames_t, workers=4)), "the histogram of the dots is the same read by one thread or by four")
    pw, ph = ld.net_size(64, 48, 64)
    ok(same(ld.calibrate_weights(frames_t, pw, ph, 30.0, workers=1), ld.calibrate_weights(frames_t, pw, ph, 30.0, workers=4)), "the weights of the cells are the same")
    ok(same(ld.baseline_eval(frames_v, 30.0, seed=0, workers=1), ld.baseline_eval(frames_v, 30.0, seed=0, workers=5)), "the plain-interpolation baseline is the same")
    bad = [ld.Frame("nope", "s", 0, os.path.join(TMP, "no.jpg"), os.path.join(TMP, "no.png"), 64, 48, 0, False)]
    st1, st4 = ld.range_stats(frames_t[:2] + bad, workers=1), ld.range_stats(frames_t[:2] + bad, workers=4)
    ok(same(st1, st4) and st1["dots"] == ld.range_stats(frames_t[:2])["dots"] > 0, "a depth image that cannot be read is left out of the count, with one thread or many, as it always was")

    # ---------------------------------------------------------------- the held-out score of a network
    try:
        import torch
        import lidar_net as lnet
    except ImportError:
        torch = None
        print("PyTorch is not installed in this Python: the scoring of a network was not run")
    if torch is not None:
        torch.manual_seed(0)
        net = lnet.build("n", True, ld.DMIN, 30.0)
        dev = torch.device("cpu")
        rows_v = fr["val"]
        s_one = lnet.evaluate(net, rows_v, pw, ph, 30.0, dev, batch=4, seed=0)
        s_many = lnet.evaluate(net, rows_v, pw, ph, 30.0, dev, batch=4, seed=0, threads=4)
        ok(same(s_one, s_many) and s_one[0]["n"] > 100, f"the held-out score is the same with one thread and with four: {s_one[0]['n']:,} dots, median error {100 * s_one[0]['median_rel']:.2f} %")
        dl = lnet.eval_loader(rows_v, pw, ph, 30.0, batch=4, workers=0)
        s_kept_a = lnet.evaluate(net, rows_v, pw, ph, 30.0, dev, batch=4, seed=0, loader=dl, threads=3)
        s_kept_b = lnet.evaluate(net, rows_v, pw, ph, 30.0, dev, batch=4, seed=0, loader=dl, threads=3)
        ok(same(s_one, s_kept_a) and same(s_kept_a, s_kept_b), "a loader kept between epochs gives the same score again and again")
        dlp = lnet.eval_loader(rows_v, pw, ph, 30.0, batch=4, workers=2)
        ok(dlp.persistent_workers is True and dl.persistent_workers is False, "with helpers the loader keeps them alive between epochs; without, there is nothing to keep")
        s_proc = lnet.evaluate(net, rows_v, pw, ph, 30.0, dev, batch=4, seed=0, loader=dlp, threads=2)
        ok(same(s_one, s_proc), "and the score is the same with the pictures loaded by helper processes")
        del dlp

    # ---------------------------------------------------------------- what the log says
    ok(tj.prep_text(None) == [] and tj.prep_text({}) == [], "a job with nothing about its preparation says nothing")
    lines = tj.prep_text({"listed": 12345, "chosen": 678, "choose_s": 0.04, "look_s": 1.26, "link_s": 3.5, "stats_s": 2.0, "threads": 14})
    ok(len(lines) == 1 and lines[0] == "getting the frames ready: 12,345 pictures listed, 678 chosen, chosen from the list in 0.0 s, files looked at in 1.3 s, files linked in 3.5 s, dots counted in 2.0 s (14 threads)",
       f"the line about getting the frames ready: {lines}")
    ok(tj.prep_text({"listed": 5, "chosen": 5})[0] == "getting the frames ready: 5 pictures listed, 5 chosen", "a part that was not timed is left out")
    jp = os.path.join(folder, "job.json")
    j = json.load(open(jp, encoding="utf-8"))
    j["prep"] = {"listed": 40, "chosen": 24, "choose_s": 0.01, "look_s": 0.2, "link_s": 0.3, "stats_s": 0.4, "threads": 3}
    j["params"]["cores"] = 3
    json.dump(j, open(jp, "w", encoding="utf-8"))
    p = subprocess.run([sys.executable, os.path.join(ADD, "trainer", "train_lidar_job.py"), jp], capture_output=True, text=True, timeout=250, cwd=TMP)
    log = p.stdout + p.stderr
    ok(p.returncode == 0, "the job runs with a number of cores asked for")
    if p.returncode != 0:
        print(log)
    ok("getting the frames ready: 40 pictures listed, 24 chosen" in log and "(3 threads)" in log, "the run log says how long getting the frames ready took")
    ok("reading with 3 threads)" in log, "and how long the baseline took, with how many threads it read")
    ok(log.index("getting the frames ready") < log.index("distance of the dots"), "the line about the preparation comes before the description of the data")

    print()
    if FAILS:
        print(f"{len(FAILS)} FAILED")
        for f in FAILS:
            print("  -", f)
        sys.exit(1)
    print("lidar fast ok")
