import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
"""The maps in the LiDAR training job (lidar_maps made by train_lidar_job; needs PyTorch, like test_lidar_diag.py).

What it checks, on the job's own made-up pictures of a flat ground (24 pictures, a tiny network, a few epochs):
  * every run writes error_map.png, bias_map.png, gap_map.png, count_map.png, examples.png, examples.json, maps.csv and maps.npz in its run folder, result.json says so, the log says so, the
    raw dots are NOT written unless the job asks (raw_dots, which a sweep sets)
  * with raw_dots the dots are there too: as many as the diagnostic says it read, with the ids of the frames, and the maps made again from them are the maps in maps.npz (so the numbers a sweep
    keeps can be turned into any other map later)
  * the maps are of the best epoch's network (its epoch and the strides are in maps.npz), the six pictures are evenly spaced through the held-out ones, the dots in maps.csv add up to the
    dots the diagnostic read
  * a failure never fails a run: maps that cannot be made, pictures that cannot be made (the maps still are), a diagnostic that was not made (no dots to draw: said so)
python test_lidar_maps_job.py"""
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
sys.path.insert(0, os.path.join(ADD, "trainer"))
import numpy as np

import lidar_data as ld
import lidar_diag as dg
import lidar_maps as lmaps
import lidar_model as lm
import train_lidar_job as tj

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


TMP = tempfile.mkdtemp(prefix="opara_mapsjob_")
ALL = ("error_map.png", "bias_map.png", "gap_map.png", "count_map.png", "examples.png", "examples.json", "maps.csv", "maps.npz")

# ---------------------------------------------------------------- an ordinary run
f1 = os.path.join(TMP, "run1")
job1 = tj.make_selftest_job(f1, frames=24, size="k", epochs=2)
said1 = []
code1 = tj.run(job1, say=said1.append)
res1 = json.load(open(os.path.join(f1, "result.json"), encoding="utf-8"))
have = sorted(os.listdir(f1))
ok(code1 == 0 and res1["ok"], "the run succeeds")
ok(all(n in have for n in ALL), "it wrote " + ", ".join(ALL))
ok(not any(n.startswith("dots_") for n in have), "and no raw dots, because the job did not ask for them")
ok(sorted(res1["maps"]["files"]) == sorted(ALL), "result.json lists the files")
ok(res1["maps"]["summary"]["cells"] == lmaps.GRID_W * lmaps.GRID_H and res1["maps"]["summary"]["dots"] > 0, "and the summary of the cells and dots")
ok(any(l.startswith("Maps:") and "files made" in l for l in said1) and any(l.startswith("maps: ") for l in said1), "the log says the maps were made")
z = lmaps.read_npz(os.path.join(f1, "maps.npz"))
ok(z["meta"]["best_epoch"] == res1["info"]["epoch"] and z["meta"]["epochs"] == 2 and z["meta"]["size"] == "k" and z["meta"]["train_stride"] == 1, "maps.npz says which network it is of: the best epoch, the size, the strides")
diag = open(os.path.join(f1, "diagnostic.txt"), encoding="utf-8").read()
nread = int(re.search(r"held-out dots read:\s+([\d,]+)", diag).group(1).replace(",", ""))
ok(int(z["held"]["n"].sum()) == nread, f"the dots in the maps are the {nread:,} held-out dots the diagnostic read")
rows = [r for r in open(os.path.join(f1, "maps.csv"), encoding="utf-8").read().splitlines()[1:] if r.startswith("held_out")]
ok(sum(int(r.split(",")[7]) for r in rows) == nread, "and so are the counts of maps.csv")
frames = json.load(open(os.path.join(f1, "lidar", "frames.json"), encoding="utf-8"))
want_ids = [r["id"] for r in ld.evenly_spaced(frames["val"], lmaps.EXAMPLES)]
ex = json.load(open(os.path.join(f1, "examples.json"), encoding="utf-8"))
ok([e["id"] for e in ex] == want_ids and len(ex) == len(frames["val"]) == 6, "examples.json: the held-out pictures, evenly spaced through them (all six, there being six held out)")

# ---------------------------------------------------------------- a sweep's run: the raw dots, and trusted cells (the made-up pictures hold few dots, so the bar is lowered)
real_min = lmaps.MIN_DOTS
lmaps.MIN_DOTS = 1
f2 = os.path.join(TMP, "run2")
job2 = tj.make_selftest_job(f2, frames=24, size="k", epochs=2)
job2["raw_dots"] = True
tj.run(job2, say=[].append)
lmaps.MIN_DOTS = real_min
z2 = lmaps.read_npz(os.path.join(f2, "maps.npz"))
with np.load(os.path.join(f2, "dots_heldout.npz")) as raw:
    diag2 = open(os.path.join(f2, "diagnostic.txt"), encoding="utf-8").read()
    n2 = int(re.search(r"held-out dots read:\s+([\d,]+)", diag2).group(1).replace(",", ""))
    ok(len(raw["true"]) == n2 and len(raw["fu"]) == n2, f"with raw_dots the held-out dots are kept: {n2:,}, as many as the diagnostic read")
    f2frames = json.load(open(os.path.join(f2, "lidar", "frames.json"), encoding="utf-8"))
    ok(list(raw["frame_ids"]) == [r["id"] for r in f2frames["val"]] and int(raw["frame"].max()) < len(raw["frame_ids"]), "with the id of every frame, and each dot's frame is an index into them")
    hand = dg.prep({k: raw[k] for k in ("frame", "cell", "fu", "fv", "true", "pred", "level")}, float(z2["meta"]["range_m"]))
    again = lmaps.grid_stats(hand, min_dots=1)
    ok(np.allclose(again["median"], z2["held"]["median"], equal_nan=True) and np.array_equal(again["n"], z2["held"]["n"]), "the maps made again from the raw dots are the maps in maps.npz")
ok(int(np.isfinite(z2["held"]["median"]).sum()) > 20, f"the pictures hold dots in {int(np.isfinite(z2['held']['median']).sum())} of {lmaps.GRID_W * lmaps.GRID_H} cells")
ok(os.path.exists(os.path.join(f2, "dots_train.npz")), "and the training frames' dots")
bias_hi = z2["held"]["bias"][np.isfinite(z2["held"]["bias"])]
ok(len(bias_hi) > 0 and np.all(np.abs(bias_hi) < 50), "the numbers are finite and sensible (the bias is a fraction of the distance)")

# ---------------------------------------------------------------- failures never fail a run
real_write = lmaps.write_all
lmaps.write_all = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
f3 = os.path.join(TMP, "run3")
job3 = tj.make_selftest_job(f3, frames=16, size="k", epochs=1)
said3 = []
code3 = tj.run(job3, say=said3.append)
lmaps.write_all = real_write
res3 = json.load(open(os.path.join(f3, "result.json"), encoding="utf-8"))
ok(code3 == 0 and res3["ok"] and res3["saved"] and res3["maps"] is None, "maps that cannot be made do not fail the run: the model is saved, result.json has no maps")
ok(any("The maps could not be made: RuntimeError: boom" in l for l in said3) and os.path.exists(os.path.join(f3, "diagnostic.txt")) and not os.path.exists(os.path.join(f3, "error_map.png")), "the log says so, the diagnostic is still there, no map is")

real_ex = tj.examples_for
tj.examples_for = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no pictures"))
f4 = os.path.join(TMP, "run4")
job4 = tj.make_selftest_job(f4, frames=16, size="k", epochs=1)
said4 = []
code4 = tj.run(job4, say=said4.append)
tj.examples_for = real_ex
ok(code4 == 0 and os.path.exists(os.path.join(f4, "error_map.png")) and not os.path.exists(os.path.join(f4, "examples.png")), "pictures that cannot be made do not stop the maps")
ok(any("example pictures could not be made: RuntimeError: no pictures" in l for l in said4), "and the log says why")

real_diag = tj.diagnostic_text
tj.diagnostic_text = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
f5 = os.path.join(TMP, "run5")
job5 = tj.make_selftest_job(f5, frames=16, size="k", epochs=1)
said5 = []
code5 = tj.run(job5, say=said5.append)
tj.diagnostic_text = real_diag
ok(code5 == 0 and any("No maps: the held-out dots were not read" in l for l in said5) and not os.path.exists(os.path.join(f5, "error_map.png")), "with no diagnostic there are no dots to draw: the run goes on and the log says no maps")

shutil.rmtree(TMP, ignore_errors=True)
print("FAILED: " + "; ".join(FAILS) if FAILS else "lidar maps in the job: all passed")
sys.exit(1 if FAILS else 0)
