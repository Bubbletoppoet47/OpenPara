import faulthandler; faulthandler.dump_traceback_later(240, exit=True)
"""Import Gimble session...: the samples are copied several at once (annotator_core.import_workers, _ordered_map).  Fast: tiny made-up recordings, no real data, no window.

What it checks:
 - import_workers: the computer's cores minus 2, never fewer than 2 nor more than 32 (1, 2, 3, 4, 8, 16, 34 and 64 cores; the computer's own count when none is given);
 - _ordered_map: the results come back in the order of the items however long each one took; one worker runs them in this thread; the first error is raised and the items
   still waiting are not started; only a few items are handed to the pool ahead (a long list is not all queued at once);
 - the SAME result whatever the number of workers (1, 2, 3, 8, 32): the same new ids in the same order, the same missing / no-depth / skipped, the same project record
   (the manifest) and the same files byte for byte - made-up sessions with a PNG picture, a missing picture, a depth of the wrong size, a sample without depth, lidar points,
   a sample listed twice, and a sample interval of 3;
 - samples already in the project are skipped and their files not touched; an import run again adds nothing;
 - really at the same time: with several workers more than one copy runs at once and never more than the workers; with one worker never more than one; with no number given
   the count of import_workers() is what is used;
 - a file that cannot be read stops the import with the same error whatever the number of workers, the project's record on the disk is not written, and not the whole
   session is started after it;
 - the progress callback: called from the importing thread, never going back, ending with (total, total), at most every PROGRESS_INTERVAL (every sample when 0, the first and the
   last when long), and an import of samples that were all there says (total, total) once.
python test_import_parallel.py"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp()
for p in (HERE, os.path.join(HERE, "addons_src", "annotator", "app")):
    sys.path.insert(0, p)
import numpy as np
from PIL import Image

import annotator_core as ac

FAILS = []
W, H = 32, 24


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def raises(fn, kinds=(Exception,)):
    try:
        fn()
    except kinds as e:
        return e
    return None


# ---------------------------------------------------------------- how many workers
ok([ac.import_workers(c) for c in (1, 2, 3, 4, 8, 16, 34, 64)] == [2, 2, 2, 2, 6, 14, 32, 32],
   f"cores minus 2, at least 2, at most 32: 1,2,3,4,8,16,34,64 cores give {[ac.import_workers(c) for c in (1, 2, 3, 4, 8, 16, 34, 64)]}")
own = ac.import_workers()
ok(isinstance(own, int) and 2 <= own <= 32 and own == max(2, min(32, (os.cpu_count() or 1) - 2)), f"this computer's own count gives {own} workers ({os.cpu_count()} cores)")


# ---------------------------------------------------------------- _ordered_map
def slow_square(x):
    time.sleep(0.02 if x % 3 == 0 else 0.0)                          # the early ones take longest: they must still come out first
    return x * x


items = list(range(40))
for w in (1, 4, 16):
    ok(list(ac._ordered_map(slow_square, items, w)) == [x * x for x in items], f"{w} worker(s): results come back in the order of the items")
main = threading.get_ident()
seen = set(ac._ordered_map(lambda x: threading.get_ident(), range(6), 1))
ok(seen == {main}, "one worker runs the items in the calling thread")
seen = set(ac._ordered_map(lambda x: (time.sleep(0.01), threading.get_ident())[1], range(12), 4))
ok(main not in seen and len(seen) >= 2, f"several workers run them in other threads ({len(seen)} threads)")

started = []
lock = threading.Lock()


def boom(x):
    with lock:
        started.append(x)
    time.sleep(0.01)
    if x == 3:
        raise KeyError("item 3")
    return x


e = raises(lambda: list(ac._ordered_map(boom, range(1000), 2)), (KeyError,))
ok(e is not None and e.args == ("item 3",), "the first error is raised as it was")
ok(len(started) <= 3 + 2 * ac.IMPORT_QUEUE_PER_WORKER + 4, f"a failure stops the work: {len(started)} of 1000 items were started")
started.clear()
list(ac._ordered_map(lambda x: started.append(x), range(100), 2))
ok(sorted(started) == list(range(100)), "every item is run once")
ahead = []
gen = ac._ordered_map(lambda x: (ahead.append(x), time.sleep(0.005))[0], range(1000), 2)
next(gen)
time.sleep(0.2)
ok(len(ahead) <= 2 * ac.IMPORT_QUEUE_PER_WORKER + 4, f"only a few items are handed ahead ({len(ahead)} started after the first result of 1000)")
gen.close()


# ---------------------------------------------------------------- made-up recordings
def make_session(parent, name, n, seed, extras=True):
    folder = os.path.join(parent, name)
    for sub in ("images", "depth", "lidar"):
        os.makedirs(os.path.join(folder, sub))
    g = np.random.default_rng(seed)
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(n):
        img = g.integers(0, 255, (H, W, 3)).astype(np.uint8)
        depth = np.zeros((H, W), np.uint16)
        v, u = np.nonzero(g.random((H, W)) < 0.1)
        depth[v, u] = g.integers(500, 20000, len(v)).astype(np.uint16)
        image_ref, depth_ref, lidar_ref = f"images/{k:06d}.jpg", f"depth/{k:06d}.png", f"lidar/{k:06d}.npz"
        if extras and k == 3:                                          # a picture that is no JPEG: it is saved as one
            image_ref = f"images/{k:06d}.png"
            Image.fromarray(img).save(os.path.join(folder, image_ref))
        else:
            Image.fromarray(img).save(os.path.join(folder, image_ref), quality=90)
        if extras and k == 5:                                          # depth of another size: the sample comes in without depth
            Image.fromarray(np.zeros((H + 2, W), np.uint16)).save(os.path.join(folder, depth_ref))
        else:
            Image.fromarray(depth).save(os.path.join(folder, depth_ref))
        if extras and k % 4 == 0:
            np.savez(os.path.join(folder, lidar_ref), pts=g.random((20, 4)).astype(np.float32))
        else:
            lidar_ref = ""
        if extras and k == 7:
            os.remove(os.path.join(folder, image_ref))                 # listed, but the picture is not there
        if extras and k == 9:
            depth_ref = ""                                             # a sample without depth
        lines.append(f"{k},{1.7e9 + k},{image_ref},{depth_ref},{lidar_ref},20,{len(v)},{1.0 + k}")
        if extras and k == 11:
            lines.append(f"{k},{1.7e9 + k},{image_ref},{depth_ref},{lidar_ref},20,{len(v)},{1.0 + k}")      # the same sample listed twice
    with open(os.path.join(folder, "index.csv"), "w") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(folder, "meta.json"), "w") as f:
        f.write('{"image_size": [%d, %d]}' % (W, H))
    return folder


RAW = os.path.join(TMP, "raw")
os.makedirs(RAW)
S1 = make_session(RAW, "20261201_100000", 40, 1)
S2 = make_session(RAW, "20261201_110000", 25, 2)
S3 = make_session(RAW, "20261201_120000", 30, 3, extras=False)


def tree(root):
    out = {}
    for dp, _dn, fns in os.walk(root):
        for fn in fns:
            if fn == "manifest.json":
                continue
            path = os.path.join(dp, fn)
            with open(path, "rb") as f:
                out[os.path.relpath(path, root)] = f.read()
    return out


def run(workers, name, stride=1, sessions=(S1, S2, S3)):
    proj = ac.Project(os.path.join(TMP, f"{name}.annotator"))
    res = [proj.import_gimble_session(s, stride=stride, copy_lidar=True, workers=workers) for s in sessions]
    return proj, res


base, base_res = run(1, "w1")
r1 = base_res[0]
ok(len(r1["new_ids"]) == 39 and r1["missing"] == [7] and r1["no_depth"] == [5, 9] and r1["skipped_existing"] == 1,
   f"the first made-up session: 39 new, #7 missing, #5 and #9 without depth, the listed-twice one skipped ({len(r1['new_ids'])} {r1['missing']} {r1['no_depth']} {r1['skipped_existing']})")
ok(os.path.exists(base.image_path(r1["new_ids"][3])) and Image.open(base.image_path(r1["new_ids"][3])).format == "JPEG", "the PNG picture came in as a JPEG")
base_tree = tree(os.path.join(TMP, "w1.annotator"))
base_manifest = json.dumps(base.manifest, sort_keys=True)
ok(len(base_tree) > 100, f"the made-up import has files to compare ({len(base_tree)})")
for w in (2, 3, 8, 32):
    proj, res = run(w, f"w{w}")
    root = os.path.join(TMP, f"w{w}.annotator")
    ok(res == base_res, f"{w} workers: the same answers (new ids in order, missing, no depth, skipped)")
    ok(json.dumps(proj.manifest, sort_keys=True) == base_manifest, f"{w} workers: the same project record")
    ok(list(proj.manifest["images"]) == list(base.manifest["images"]), f"{w} workers: the images are in the record in the same order")
    t = tree(root)
    ok(t == base_tree, f"{w} workers: the same files, byte for byte ({len(t)} files)")
with open(os.path.join(TMP, "w8.annotator", "manifest.json")) as f:
    ok(json.load(f) == json.loads(base_manifest), "the record written to the disk is the same too")

p3, res3 = run(8, "stride3", stride=3)
b3, base3 = run(1, "stride3_w1", stride=3)
ok(res3 == base3 and json.dumps(p3.manifest, sort_keys=True) == json.dumps(b3.manifest, sort_keys=True), "a sample interval of 3 gives the same with 8 workers as with 1")
ok(sorted(i["sample_index"] for i in p3.manifest["images"].values() if i["session_id"] == "20261201_120000") == list(range(0, 30, 3)),
   "with a sample interval of 3 the third session brings in samples 0, 3, 6 ... 27")

# ---------------------------------------------------------------- samples that are there are skipped, and run again adds nothing
again = [base.import_gimble_session(s, stride=1, copy_lidar=True, workers=8) for s in (S1, S2, S3)]
ok([(r["new_ids"], r["missing"], r["skipped_existing"]) for r in again] == [([], [7], 40), ([], [7], 25), ([], [], 30)],
   f"importing the same three again adds nothing: the ones that were there are skipped, the picture that never was is still reported missing ({[(len(r['new_ids']), r['missing'], r['skipped_existing']) for r in again]})")
pre = ac.Project(os.path.join(TMP, "pre.annotator"))
first_id = f"gim_{os.path.basename(S3)}_000000"
pre.manifest["images"][first_id] = {"source": "gimble", "session_id": os.path.basename(S3), "annotated": False, "has_depth": False}
with open(pre.image_path(first_id), "wb") as f:
    f.write(b"KEEP ME")
r = pre.import_gimble_session(S3, stride=1, copy_lidar=True, workers=8)
with open(pre.image_path(first_id), "rb") as f:
    kept = f.read()
ok(kept == b"KEEP ME" and r["skipped_existing"] == 1 and len(r["new_ids"]) == 29 and first_id not in r["new_ids"], "a sample that is already in the project is left alone: its file is not touched")

# ---------------------------------------------------------------- at the same time
real_copy = ac.shutil.copyfile
live = {"now": 0, "max": 0}
lk = threading.Lock()


def slow_copy(a, b, *args, **kw):
    with lk:
        live["now"] += 1
        live["max"] = max(live["max"], live["now"])
    time.sleep(0.004)
    try:
        return real_copy(a, b, *args, **kw)
    finally:
        with lk:
            live["now"] -= 1


ac.shutil.copyfile = slow_copy
try:
    for w, name in ((1, "c1"), (4, "c4")):
        live.update(now=0, max=0)
        ac.Project(os.path.join(TMP, f"{name}.annotator")).import_gimble_session(S3, workers=w)
        if w == 1:
            ok(live["max"] == 1, f"one worker never copies two files at once (most at once: {live['max']})")
        else:
            ok(2 <= live["max"] <= 4, f"4 workers copy at the same time and never more than 4 (most at once: {live['max']})")
    live.update(now=0, max=0)
    real_workers = ac.import_workers
    ac.import_workers = lambda cores=None: 3
    try:
        ac.Project(os.path.join(TMP, "cdefault.annotator")).import_gimble_session(S3)
    finally:
        ac.import_workers = real_workers
    ok(2 <= live["max"] <= 3, f"with no number given the import uses import_workers() (3 here): most at once {live['max']}")
finally:
    ac.shutil.copyfile = real_copy

# ---------------------------------------------------------------- a file that cannot be read
BAD = make_session(RAW, "20261201_130000", 60, 4, extras=False)
with open(os.path.join(BAD, "images", "000020.jpg"), "wb") as f:
    f.write(b"this is not a picture")
errs = []
for w in (1, 8):
    proj = ac.Project(os.path.join(TMP, f"bad{w}.annotator"))
    proj.save_manifest()
    with open(proj.manifest_path) as f:
        before = f.read()
    e = raises(lambda: proj.import_gimble_session(BAD, workers=w))
    errs.append(type(e))
    with open(proj.manifest_path) as f:
        after = f.read()
    ok(e is not None and after == before, f"{w} worker(s): an unreadable picture stops the import and the record on the disk is not written ({type(e).__name__})")
    ids = list(proj.manifest["images"])
    ok(ids == [f"gim_20261201_130000_{k:06d}" for k in range(20)], f"{w} worker(s): the samples before it are in the record, in order, and none after it ({len(ids)})")
ok(errs[0] is errs[1], "the same kind of error with 1 and with 8 workers")

# ---------------------------------------------------------------- the progress callback
for w in (1, 8):
    calls = []
    threads = set()

    def cb(d, t):
        calls.append((d, t))
        threads.add(threading.get_ident())

    old = ac.PROGRESS_INTERVAL
    ac.PROGRESS_INTERVAL = 0
    try:
        ac.Project(os.path.join(TMP, f"p{w}.annotator")).import_gimble_session(S3, progress_cb=cb, workers=w)
    finally:
        ac.PROGRESS_INTERVAL = old
    done = [d for d, _t in calls]
    ok(calls[-1] == (30, 30) and done == sorted(done) and all(t == 30 for _d, t in calls) and len(calls) >= 30, f"{w} worker(s): progress never goes back and ends with (30, 30) ({len(calls)} calls)")
    ok(threads == {threading.get_ident()}, f"{w} worker(s): the progress callback is called from the importing thread")

calls = []
ac.PROGRESS_INTERVAL = 3600
try:
    ac.Project(os.path.join(TMP, "plong.annotator")).import_gimble_session(S3, progress_cb=lambda d, t: calls.append((d, t)), workers=8)
finally:
    ac.PROGRESS_INTERVAL = old
ok(calls == [(0, 30), (30, 30)], f"with a long interval only the first and the last are told ({calls})")
calls = []
ac.PROGRESS_INTERVAL = 0
try:
    base.import_gimble_session(S3, progress_cb=lambda d, t: calls.append((d, t)), workers=8)
finally:
    ac.PROGRESS_INTERVAL = old
ok(calls == [(30, 30)], f"an import of samples that were all there says (30, 30) once ({calls})")

shutil.rmtree(TMP, ignore_errors=True)
print()
print("FAILED: " + "; ".join(FAILS) if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
