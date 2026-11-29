import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
"""wb_testing_lidar.py: what Model testing does with a LiDAR network, without a window (and without PyTorch: a stand-in for the Trainer's lidar_predict.py gives the maps).

The program that runs the network is run on a whole session through a list file (a session is more pictures than a command line holds); a picture it cannot read, a missing PyTorch, a bad
network file, a program that gives nothing and a Stop are each answered in words and leave no folder behind.  The dot test is checked against numbers worked out here from the made-up
session (the dots are 3 m and 6 m for the objects and 8 m and 9 m for the walls behind them): the share within the tolerance, the median and the mean error, the error by distance range, the
worst pictures, and another tolerance (33.0 % against 33.5 %) giving other numbers from the same maps.  The box test: the distance of a box is the median of the map over its middle.
python test_wb_testing_lidar.py"""
import csv
import json
import os
import shutil
import sys
import tempfile
import textwrap
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ANN = os.path.join(HERE, "addons_src", "annotator", "app")
sys.path[:0] = [os.path.join(HERE, "dev_addons", "workbench"), ANN, os.path.join(HERE, "addons_src", "trainer")]
import numpy as np

import annotator_analysis as aa
import wb_testing_lidar as wtl

TMP = tempfile.mkdtemp(prefix="opara_wbl_")
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


# the stand-in for the Trainer's lidar_predict.py: the same command line (MODEL OUT_DIR PICTURE... or @LISTFILE) and the same lines of JSON.  The "network" (a JSON file) says what to do.
STANDIN = os.path.join(TMP, "standin.py")
open(STANDIN, "w").write(textwrap.dedent('''
    import json, os, sys, time
    import numpy as np
    model, out = sys.argv[1], sys.argv[2]
    pics = []
    for a in sys.argv[3:]:
        if a.startswith("@"):
            pics += [ln.rstrip("\\r\\n") for ln in open(a[1:], encoding="utf-8") if ln.strip()]
        else:
            pics.append(a)
    try:
        cfg = json.load(open(model))
    except Exception as e:
        print("The network file could not be used: " + str(e))
        sys.exit(1)
    if cfg.get("exit"):
        print(cfg.get("say", "stopped"))
        sys.exit(cfg["exit"])
    os.makedirs(out, exist_ok=True)
    for k, pic in enumerate(pics):
        if cfg.get("sleep"):
            time.sleep(cfg["sleep"])
        if k in cfg.get("fail", []):
            print(json.dumps({"picture": pic, "error": "OSError: this picture cannot be read"}), flush=True)
            continue
        if cfg.get("noise"):
            print("some noise from a library", flush=True)
        v = cfg["values"][k % len(cfg["values"])]
        m = np.full((24, 32), v, np.float32)
        p = os.path.join(out, str(k) + ".npy")
        np.save(p, m)
        print(json.dumps({"picture": pic, "map": p, "w": 32, "h": 24, "range_m": cfg.get("range", 20.0)}), flush=True)
'''))


def network(name, **cfg):
    p = os.path.join(TMP, name + ".oplm")
    json.dump(cfg, open(p, "w"))
    return p


def run(net, session, out, **kw):
    return wtl.run_maps(sys.executable, net, session, out, script=STANDIN, **kw)


def say(fn):
    try:
        fn()
    except RuntimeError as e:
        return str(e)
    return None


session = aa.open_session(aa.make_demo_session(os.path.join(TMP, "session")))
N = len(session)
VALUES = [3.0, 4.0, 6.0, 4.0, 2.0, 9.0]                             # what the stand-in says for frame 0 ... 5, everywhere in the picture

print("--- running the network on a session")
seen = []
maps, errors = run(network("good", values=VALUES, range=20.0, fail=[3], noise=True), session, os.path.join(TMP, "m1"), progress=lambda d, t: seen.append((d, t)))
ok(len(maps) == N - 1 and errors == ["OSError: this picture cannot be read"], f"every picture but the one that cannot be read has its map ({len(maps)} of {N}; {errors})")
ok(not maps.has(3) and maps.get(3) is None and maps.has(0), "and the missing one is said to have none")
ok(maps.range_m == 20.0 and maps.get(0).shape == (24, 32) and maps.get(0).dtype == np.float32 and float(maps.get(2)[5, 5]) == 6.0, "a map is (h, w) float32 metres, as the network gave it")
ok(maps.map_for_picture(session.frames[5].image) is not None and float(maps.map_for_picture(session.frames[5].image)[0, 0]) == 9.0 and maps.map_for_picture(os.path.join(TMP, "x.jpg")) is None,
   "a map is found by the path of its picture")
ok(seen and seen[-1] == (N, N) and [d for d, _t in seen] == sorted(d for d, _t in seen) and "noise" not in "".join(str(s) for s in seen), f"progress counts the pictures done ({seen[-1] if seen else None})")
ok(os.path.isfile(os.path.join(TMP, "m1", "pictures.txt")), "the pictures went to the program in a list file")
for k in range(N):                                                   # (more than the cache keeps)
    maps.get(k)
ok(len(maps._cache) <= maps.KEEP, f"only a few maps stay in memory ({len(maps._cache)})")
maps.drop()
ok(not os.path.isdir(os.path.join(TMP, "m1")), "dropping the maps takes their folder away")

print("--- a recording longer than a command line")
big = aa.Session(session.folder, [aa.Frame(i, session.frames[i % N].key, session.frames[i % N].image, session.frames[i % N].depth) for i in range(3000)], {})
t0 = time.time()
bm, be = run(network("big", values=[5.0]), big, os.path.join(TMP, "m2"))
ok(len(bm) == 3000 and not be, f"3000 pictures go through one program run ({len(bm)} maps, {time.time() - t0:.1f} s)")
bm.drop()

print("--- what can go wrong, in words")
m3 = os.path.join(TMP, "m3")
e = say(lambda: run(network("notorch", exit=2, say="PyTorch is not installed in this Python (No module named 'torch'), so the network cannot be run."), session, m3))
ok(e is not None and "PyTorch is not installed" in e and not os.path.isdir(m3), f"no PyTorch: the program's own sentence, and no folder left ({e})")
e = say(lambda: run(network("badfile", exit=1, say="The network file could not be used: ValueError: not a network"), session, m3))
ok(e is not None and "could not be used" in e and not os.path.isdir(m3), f"a network file that cannot be used ({e})")
e = say(lambda: run(network("allfail", values=[1.0], fail=list(range(N))), session, m3))
ok(e is not None and "cannot be read" in e and not os.path.isdir(m3), f"no map for any picture says why ({e})")
e = say(lambda: wtl.run_maps(os.path.join(TMP, "no_such_python.exe"), network("x", values=[1.0]), session, m3, script=STANDIN))
ok(e is not None and "could not be started" in e and not os.path.isdir(m3), f"a Python that cannot be started ({e})")

print("--- Stop")
flag = {"stop": False}
import threading
threading.Timer(1.2, lambda: flag.update(stop=True)).start()
t0 = time.time()
raised = None
try:
    run(network("slow", values=[1.0], sleep=5.0), session, m3, stop=lambda: flag["stop"])
except wtl.Stopped as ex:
    raised = ex
took = time.time() - t0
ok(raised is not None and str(raised) == "" and took < 4.5 and not os.path.isdir(m3), f"Stop ends the program at once and quietly: no message, no folder ({took:.1f} s)")
ok(isinstance(raised, RuntimeError), "(the Analyse tab shows a message only when there is one)")

print("--- the dot test, against numbers worked out here")
net = network("dots", values=VALUES, range=20.0)
maps, _ = run(net, session, os.path.join(TMP, "m4"))
dt = wtl.DotTest.build(session, maps, "dots net", progress=None)


def expected(tol, values=VALUES, rng=20.0):
    """[(frame, z, relative error)] for every dot of the made-up session, from the table the session was made from (no LiDAR where the table says none)."""
    out = []
    for k, boxes in aa.DEMO_BOXES.items():
        for _slot, _cls, _conf, _pred, d_obj, d_wall, lidar in boxes:
            if lidar:
                for z, n in ((d_wall, 30), (d_obj, 70)):
                    zc, vc = min(max(z, 0.3), rng), min(max(values[k], 0.3), rng)
                    out += [(k, z, abs(vc - zc) / zc)] * n
    return out


exp = expected(0.1)
for tol in (0.10, 0.3, 0.335, 0.5, 1.0):
    s = dt.summary(tol)
    want_in = sum(1 for _k, _z, r in exp if r <= tol + 1e-9) / len(exp)
    ok(s["dots"] == len(exp) == 700 and abs(s["within"] - want_in) < 1e-9, f"{tol * 100:g} %: {s['within'] * 100:.2f} % of {s['dots']} dots within (worked out: {want_in * 100:.2f} %)")
s = dt.summary(0.1)
rels = sorted(r for _k, _z, r in exp)
ok(abs(s["median_rel"] - float(np.median(rels))) < 1e-6, f"the median error ({s['median_rel']:.4f}; worked out {float(np.median(rels)):.4f})")
mae = sum(abs(min(max(VALUES[k], .3), 20) - z) for k, z, _r in exp) / len(exp)
ok(abs(s["mae_m"] - mae) < 1e-5, f"the mean error in metres ({s['mae_m']:.4f}; worked out {mae:.4f})")
ok(s["frames"] == 5 and s["pictures"] == N, f"5 of {N} pictures had dots ({s['frames']})")
names = [b["name"] for b in s["bins"]]
ok(names == ["0-2 m", "2-5 m", "5-10 m", "10-20 m", "20 m or more"], f"the ranges are the Trainer's for a 20 m range ({names})")
by = {b["name"]: b for b in s["bins"]}
ok(by["2-5 m"]["n"] == sum(1 for _k, z, _r in exp if 2 <= z < 5) and by["5-10 m"]["n"] == sum(1 for _k, z, _r in exp if 5 <= z < 10) and by["0-2 m"]["n"] == 0 and by["0-2 m"]["within"] is None,
   f"the dots by range ({[(b['name'], b['n']) for b in s['bins']]})")
ok(abs(by["2-5 m"]["median_rel"] - float(np.median([r for _k, z, r in exp if 2 <= z < 5]))) < 1e-6, "and the error in each range")
ok(sum(b["n"] for b in s["bins"]) == s["dots"], "every dot is in one range")

print("--- another tolerance, the same maps")
a, b = dt.summary(0.33)["within"], dt.summary(0.335)["within"]
ok(a < b, f"33.0 % and 33.5 % give different shares ({a:.3f}, {b:.3f}): the tolerance has tenths")
before = dt.summary(0.1)["within"]
dt.summary(0.5)
ok(dt.summary(0.1)["within"] == before, "and moving it back gives the first numbers again (the dots are kept, not the verdict)")
ok(wtl.tol_text(0.1) == "10 %" and wtl.tol_text(0.025) == "2.5 %" and wtl.tol_text(0.335) == "33.5 %", "the tolerance is written with its tenth when it has one")

print("--- the pictures where it did worst")
w = dt.worst(0.1)
per = {}
for k, _z, r in exp:
    per.setdefault(k, []).append(r)
want = sorted(per, key=lambda k: (sum(1 for r in per[k] if r <= 0.1 + 1e-9) / len(per[k]), -float(np.median(per[k]))))
ok([r["frame"] - 1 for r in w] == want, f"worst first, by the share within ({[r['frame'] for r in w]}; worked out {[k + 1 for k in want]})")
ok(all(r["dots"] >= wtl.MIN_DOTS for r in w) and len(w) == 5, "a picture without dots is not listed")
rows = dt.frame_rows(0.1, [os.path.basename(fr.image) for fr in session.frames])
ok(rows[0]["image"] == "000000.jpg" and rows[0]["dots"] == 200, f"a row for each picture with dots, with its picture's name ({rows[0]})")

print("--- the CSV")
cp = os.path.join(TMP, "dots.csv")
dt.write_csv(cp, 0.1, [os.path.basename(fr.image) for fr in session.frames])
rows = list(csv.reader(open(cp, encoding="utf-8")))
ok(rows[0] == ["session", "network", "good when the error is at most", "maximum range (m)"] and rows[1] == ["session", "dots net", "0.1", "20.0"], f"it starts with the settings ({rows[1]})")
alls = next(r for r in rows if r and r[0] == "all")
ok(alls[1] == "700" and abs(float(alls[2]) - dt.summary(0.1)["within"]) < 1e-3, f"the numbers for all dots ({alls})")
ok(any(r and r[0] == "2-5 m" for r in rows) and not any(r and r[0] == "0-2 m" for r in rows), "and for each range that has dots")
frame_rows = rows[rows.index(["frame", "image", "dots", "within", "median error", "mean error (m)"]) + 1:]
ok(len(frame_rows) == 5 and frame_rows[0][1] == "000000.jpg", f"and a row for each picture with dots ({len(frame_rows)})")

print("--- a session without dots, and a network that gave nothing for a picture")
empty = aa.Session(session.folder, [aa.Frame(i, f"{i}", session.frames[3].image, None) for i in range(3)], {})
em = wtl.MapRun(os.path.join(TMP, "m5"), empty, 20.0, {}, "", "")
de = wtl.DotTest.build(empty, em, "none")
se = de.summary(0.1)
ok(se["dots"] == 0 and se["within"] is None and se["median_rel"] is None and de.worst(0.1) == [] and de.analysed() == 0, f"no dots: the numbers say none, nothing is divided by zero ({se['dots']})")
ok(say(lambda: de.write_csv(os.path.join(TMP, "none.csv"), 0.1)) is None, "and the CSV is still written")
maps2, _ = run(network("part", values=VALUES, fail=[0]), session, os.path.join(TMP, "m6"))
dp = wtl.DotTest.build(session, maps2, "part")
ok(dp.summary(0.1)["dots"] == 700 - 200 and dp.summary(0.1)["frames"] == 4, f"a picture without a map has no dots in the test ({dp.summary(0.1)['dots']})")

print("--- a stop in the middle of the dot test")
try:
    wtl.DotTest.build(session, maps, "x", stop=lambda: True)
    stopped = False
except wtl.Stopped:
    stopped = True
ok(stopped, "the dot test stops when told to")

print("--- the box test: the middle of the box")
W, H = 320, 240
m = np.full((24, 32), 20.0, np.float32)
m[8:12, 8:12] = 7.0                                                  # a block of 7 m: the middle half of the box below, and a quarter of all of it
box = (60, 60, 140, 140)                                             # the box covers cells x 6..14, y 6..14 of the 32 x 24 map (10 px a cell); its middle half is cells 8..12
ok(wtl.box_answer(m, box, W, H, 0.5) == 7.0, f"the middle half of the box sees the 7 m block ({wtl.box_answer(m, box, W, H, 0.5)})")
ok(wtl.box_answer(m, box, W, H, 1.0) == 20.0, f"all of the box sees mostly the 20 m behind it ({wtl.box_answer(m, box, W, H, 1.0)})")
ok(wtl.box_answer(np.full((24, 32), np.nan, np.float32), box, W, H) is None, "a map with nothing in it gives no answer")
src = lambda path: ([("person", 0.9, 60, 60, 140, 140, None), ("cat", 0.8, 200, 150, 260, 200, None)], (W, H))      # noqa: E731
pred = wtl.MapOnBoxes(src, type("M", (), {"map_for_picture": lambda self, p: m})(), 0.5)
out = pred("x.jpg")
ok([o[0] for o in out] == ["person", "cat"] and out[0][6] == 7.0 and out[1][6] == 20.0 and pred.has_distance, f"each box of the detector gets its distance from the map ({[(o[0], o[6]) for o in out]})")
pred2 = wtl.MapOnBoxes(src, type("M", (), {"map_for_picture": lambda self, p: None})(), 0.5)
ok(all(o[6] is None for o in pred2("x.jpg")), "a picture without a map: the boxes stay, with no distance")
ok(wtl.MapOnBoxes(lambda p: ([], (W, H)), None, 0.5)("x.jpg") == [], "no boxes, no answers")

print("--- the picture with its layers")
cam = np.random.RandomState(1).randint(0, 255, (24, 32, 3)).astype(np.uint8)
heat = np.linspace(0.5, 20, 24 * 32).reshape(24, 32)
ok(np.array_equal(wtl.compose((24, 32), cam, None, 20.0, 0.6), cam), "camera only: the camera picture")
only = wtl.compose((24, 32), None, heat, 20.0, 0.3)
import lidar_view as lv
ok(np.array_equal(only, lv.colorize(heat, 20.0)), "heat map only: all of it, whatever the share")
ok(np.array_equal(wtl.compose((24, 32), cam, heat, 20.0, 0.0), cam) and np.array_equal(wtl.compose((24, 32), cam, heat, 20.0, 1.0), lv.colorize(heat, 20.0)), "both: the share says how much of the heat map covers the camera")
dark = wtl.compose((24, 32), None, None)
ok(dark.shape == (24, 32, 3) and len(np.unique(dark.reshape(-1, 3), axis=0)) == 1, "neither: a plain dark ground (the dots are drawn on it)")
big_cam = np.zeros((48, 64, 3), np.uint8)
ok(wtl.compose((48, 64), big_cam, heat, 20.0, 0.5).shape == (48, 64, 3), "a map of the network's size is stretched to the picture's")

print("--- the error of a map at dots")
mm = np.full((24, 32), 10.0, np.float32)
u, v, z = np.array([5, 100, 300]), np.array([5, 100, 200]), np.array([10.0, 5.0, 40.0])
err = wtl.dot_errors(mm, u, v, z, 320, 240, 20.0)
ok(np.allclose(err, [0.0, 1.0, 0.5]), f"a dot of 10 m under 10 m: 0; a dot of 5 m: 100 %; a dot of 40 m is held at the 20 m range: 50 % ({np.round(err, 3).tolist()})")
nan = np.full((24, 32), np.nan, np.float32)
ok(np.isnan(wtl.dot_errors(nan, u, v, z, 320, 240, 20.0)).all(), "where the map says nothing, there is no error")

shutil.rmtree(TMP, ignore_errors=True)
print()
print("all passed" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
