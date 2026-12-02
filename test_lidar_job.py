import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
"""train_lidar_job.py, run the way the Trainer runs it (a background process given a job.json) on a made-up ground plane seen by a camera.  Everything that does not need PyTorch is
tested here: the plain-interpolation size (the log, baseline.json, result.json, no model file), the verdict lines against the baseline (hand-worked numbers), the plain messages for
runs that cannot be done (no training frames, no held-out frames, a network size with no PyTorch), and --selftest.  Where PyTorch is installed, --selftest also trains for real (three
epochs of the smallest network) and the file it writes is read back; where it is not, the test says so and checks the message that tells a person what to install."""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(HERE) == "tests":
    HERE = os.path.dirname(HERE)
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
TR = os.path.join(ADD, "trainer")
sys.path.insert(0, TR)
import train_lidar_job as tj

TMP = tempfile.mkdtemp()
JOB = os.path.join(TR, "train_lidar_job.py")
try:
    import torch  # noqa: F401
    HAVE_TORCH = True
except ImportError:
    HAVE_TORCH = False


def ok(msg):
    print("ok:", msg, flush=True)


def run_job(folder, *extra, timeout=250):
    p = subprocess.run([sys.executable, JOB, os.path.join(folder, "job.json")] + list(extra), capture_output=True, text=True, timeout=timeout, cwd=TMP)
    return p.returncode, p.stdout + p.stderr


def result_of(folder):
    with open(os.path.join(folder, "result.json"), encoding="utf-8") as f:
        return json.load(f)


def edit_frames(folder, fn):
    path = os.path.join(folder, "lidar", "frames.json")
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    fn(d)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f)


# ---- the plain baseline: no network, no PyTorch
base_dir = os.path.join(TMP, "baseline")
job = tj.make_selftest_job(base_dir, frames=24, size="baseline")
assert job["size"] == "baseline" and os.path.isfile(os.path.join(base_dir, "job.json"))
code, log = run_job(base_dir)
assert code == 0, log
res = result_of(base_dir)
assert res["ok"] is True and res["kind"] == "lidar_net" and res["range_m"] == 30.0, res
assert "Plain interpolation only" in res["message"] and "no model was made" in res["message"], res["message"]
assert not res.get("saved") and not res.get("best"), "no network, so no model file"
assert not os.path.exists(os.path.join(base_dir, "models")) and not os.path.exists(os.path.join(base_dir, "project_models")), "and no folder for one"
rows = res["baseline"]
assert [(r["method"], r["keep"]) for r in rows] == [(m, k) for m in ("nearest dot", "4 nearest dots") for k in (1.0, 0.1, 0.01)], [(r["method"], r["keep"]) for r in rows]
assert all(r["n"] > 100 for r in rows), "hundreds of hidden dots in the six held-out frames"
by = {(r["method"], r["keep"]): r for r in rows}
for m in ("nearest dot", "4 nearest dots"):
    assert by[(m, 1.0)]["median_rel"] < by[(m, 0.1)]["median_rel"] < by[(m, 0.01)]["median_rel"], f"{m}: the fewer dots it is given, the worse it does"
    assert by[(m, 1.0)]["known_per_frame"] > by[(m, 0.1)]["known_per_frame"] > by[(m, 0.01)]["known_per_frame"] > 0
    assert by[(m, 1.0)]["within_20"] > by[(m, 0.01)]["within_20"]
assert by[("nearest dot", 1.0)]["median_rel"] < 0.2, "a flat ground with a dot in one of seven pixels: the nearest dot is a good guess"
with open(os.path.join(base_dir, "baseline.json"), encoding="utf-8") as f:
    bj = json.load(f)
assert len(bj["rows"]) == 6 and bj["rows"][0]["scores"]["n"] == rows[0]["n"], "baseline.json holds the same numbers in full"
ok("size 'Plain interpolation only' runs without PyTorch, writes baseline.json and result.json for six rows, hides dots honestly (fewer dots given, a larger error) and makes no model")

assert "No held-out box has a confirmed distance" in log and res["boxes"]["n_boxes"] == 0 and res["boxes"]["methods"] == [], "no boxes in the data: said in words, and no row of nothing"
first = log.index("training frames")
assert log.startswith("18 training frames, 6 held out"), log[:120]
for need in ("dots in 24 frames", "distance of the dots: half within", "maximum range 30 m", "plain interpolation at", "given 100 % of the other dots", "given 1 % of the other dots",
             "(the baseline took", "Plain interpolation only, no network was trained"):
    assert need in log, f"the log says '{need}'"
assert log.index("distance of the dots") > first and log.index("plain interpolation at") > log.index("maximum range"), "the data is described before the baseline is run"
ok("the log says what is in the data (frames, the distances of the dots, the range) before the baseline, then what was and was not done")

again = os.path.join(TMP, "baseline_again")
tj.make_selftest_job(again, frames=24, size="baseline")
run_job(again)
assert result_of(again)["baseline"] == rows, "the same data and seed give the same numbers"
ok("the same data gives the same numbers")

# ---- box by box: the held-out boxes with a confirmed distance, answered without the network
ANN = os.path.join(ADD, "annotator", "app")
bx_dir = os.path.join(TMP, "boxes")
tj.make_selftest_job(bx_dir, frames=24, size="baseline")
pin = os.path.join(TMP, "pinhole.opdm")
json.dump({"format": "opara-distance-model-v1", "family": "pinhole", "id": "pin", "imgsz": 640, "nc": 1, "names": ["person"], "params": {"k": [200.0]}}, open(pin, "w"))
bst = os.path.join(TMP, "boost.opdm")
json.dump({"format": "opara-distance-model-v1", "family": "boosting", "id": "bst", "imgsz": 640, "nc": 1, "names": ["person"], "pickled": True, "params": {"blob": "AAAA"}}, open(bst, "w"))


def add_boxes(d):
    d["boxes"] = [{"frame": r["id"], "k": 0, "cls": "person", "cx": 0.5, "cy": 0.8, "w": 0.2, "h": 0.3, "truth": t, "u": 32, "v": 38} for r, t in zip(d["val"][:3], (2.0, 2.5, 3.0))]


edit_frames(bx_dir, add_boxes)
jpath = os.path.join(bx_dir, "job.json")
jb = json.load(open(jpath))
jb.update(geo_models=[pin, bst, os.path.join(TMP, "gone.opdm")], lib_dir=ANN)
json.dump(jb, open(jpath, "w"))
code, log = run_job(bx_dir)
assert code == 0, log
res = result_of(bx_dir)
bxs = res["boxes"]
assert bxs["n_boxes"] == 3 and bxs["n_frames"] == 3 and [m["name"] for m in bxs["methods"]] == ["dots around the box", "pinhole"], bxs
assert all(m["n"] == 3 and m["median_rel"] is not None for m in bxs["methods"]), bxs["methods"]
assert any(t.startswith("boost: not opened, the file holds a pickle") for t in bxs["notes"]) and any(t.startswith("gone: could not be read") for t in bxs["notes"]), bxs["notes"]
assert "Box by box: 3 held-out boxes with a confirmed distance, in 3 frames" in log and "  dots around the box" in log and "  pinhole " in log and "boost: not opened" in log, log[-1800:]
assert "LiDAR network" not in log.split("Box by box")[1], "no network in a run that trains none"
full = json.load(open(os.path.join(bx_dir, "boxes.json")))
first_val = json.load(open(os.path.join(bx_dir, "lidar", "frames.json")))["val"][0]["id"]
assert len(full["by_box"]) == 3 and full["by_box"][0]["frame"] == first_val and full["by_box"][0]["truth"] == 2.0, full["by_box"][0]
assert set(full["by_box"][0]) >= {"frame", "k", "cls", "truth", "dots around the box", "pinhole"} and full["by_box"][0]["pinhole"] == round(200.0 / (0.3 * 48 * 10), 3), full["by_box"][0]
ok("the plain-interpolation size judges the held-out boxes with a confirmed distance box by box (the dots around the box, the geo model), notes the pickle it did not open and the file it could not read, and writes boxes.json")

# ---- a network size when PyTorch is not there: said plainly, the baseline is still made
if not HAVE_TORCH:
    nt = os.path.join(TMP, "no_torch")
    tj.make_selftest_job(nt, frames=24, size="s", epochs=2)
    code, log = run_job(nt)
    assert code == 1, log
    res = result_of(nt)
    assert res["ok"] is False and "PyTorch is not installed" in res["message"] and "baseline above does not need it" in res["message"], res
    assert os.path.isfile(os.path.join(nt, "baseline.json")) and "given 100 % of the other dots" in log, "the baseline was made and printed before the message"
    assert log.index("given 100 % of the other dots") < log.index("PyTorch is not installed"), "first the baseline, then the message"
    assert not os.path.exists(os.path.join(nt, "models")) and not os.path.exists(os.path.join(nt, "project_models")), "no model was made"
    ok("a network size with no PyTorch fails with a plain message, after the baseline, and makes no model")
else:
    print("note: PyTorch is installed here, so the no-PyTorch message is not tested", flush=True)

# ---- runs that cannot be done
for what, mutate, message in (("no training frames", lambda d: d.update(train=[]), "There are no training frames."),
                              ("no held-out frames", lambda d: d.update(val=[]), "There are no held-out frames: nothing could say how good the network is.")):
    d = os.path.join(TMP, what.replace(" ", "_"))
    tj.make_selftest_job(d, frames=24, size="baseline")
    edit_frames(d, mutate)
    code, log = run_job(d)
    assert code == 1 and message in log, log
    res = result_of(d)
    assert res["ok"] is False and res["message"] == message, res
    assert not os.path.exists(os.path.join(d, "baseline.json")), "nothing was computed"
ok("a run with no training frames, or none held out, fails at once with a plain message and a result.json that says so")

# ---- the verdict, with hand-worked numbers
def base(*rows):                                           # (keep, method, median) -> what baseline_eval returns, the part the verdict reads
    return {"rows": [{"keep": k, "method": m, "known_per_frame": 200 * k, "scores": {"n": n, "median_rel": v}} for k, m, v, n in rows]}


B = base((1.0, "nearest dot", 0.067, 300), (1.0, "4 nearest dots", 0.040, 300), (0.1, "nearest dot", 0.200, 300), (0.1, "4 nearest dots", 0.221, 300),
         (0.01, "nearest dot", 0.428, 300), (0.01, "4 nearest dots", 0.466, 300))
lines = tj.verdict({"n": 1200, "median_rel": 0.10}, B)
assert lines[0] == "the network, given no dots: median error 10.0 % at 1,200 hidden dots", lines[0]
assert lines[1].startswith("  plain interpolation (4 nearest dots) given 100 % of the other dots (~200 per frame): 4.0 %") and lines[1].endswith("not better"), lines[1]
assert lines[2].startswith("  plain interpolation (nearest dot) given 10 % of the other dots (~20 per frame): 20.0 %") and lines[2].endswith("->  the network is better"), lines[2]
assert lines[3].startswith("  plain interpolation (nearest dot) given 1 % of the other dots (~2 per frame): 42.8 %") and lines[3].endswith("->  the network is better"), lines[3]
assert lines[-1] == "so the network beats plain interpolation only when that is given 10 % of the other dots or fewer.", lines[-1]
assert len(lines) == 5, lines
lines = tj.verdict({"n": 50, "median_rel": 0.03}, B)
assert lines[-1] == "so the network beats plain interpolation even when that is given every other dot." and all(l.endswith("better") and not l.endswith("not better") for l in lines[1:-1]), lines
lines = tj.verdict({"n": 50, "median_rel": 0.50}, B)
assert lines[-1] == "so the network does not beat plain interpolation here, not even when that is given only 1 % of the other dots.", lines[-1]
assert all(l.endswith("not better") for l in lines[1:-1]), lines
lines = tj.verdict({"n": 50, "median_rel": 0.30}, B)
assert lines[-1] == "so the network beats plain interpolation only when that is given 1 % of the other dots or fewer.", lines[-1]
assert tj.verdict(None, B) == ["no held-out dots: nothing to compare"] and tj.verdict({"n": 0, "median_rel": 0.1}, B) == ["no held-out dots: nothing to compare"]
none = tj.verdict({"n": 10, "median_rel": 0.1}, {"rows": []})
assert none == ["the network, given no dots: median error 10.0 % at 10 hidden dots", "there is no baseline to compare with"], none
empty = tj.verdict({"n": 10, "median_rel": 0.1}, base((1.0, "nearest dot", 0.0, 0), (0.1, "nearest dot", 0.3, 100)))
assert len(empty) == 3 and "100 %" not in empty[1] and "given 10 %" in empty[1], "a row with no hidden dots says nothing"
ok("the verdict says, for each share of dots the baseline is given, whether the network is better, and sums it up (all, some, none, nothing to compare)")

fr = tj.frame_of({"id": "a_001", "session": "a", "index": 3, "image": "/x.jpg", "depth": "/x.png", "width": "640", "height": 480, "annotated": 1})
assert (fr.id, fr.session, fr.index, fr.image, fr.depth, fr.width, fr.height, fr.turns, fr.annotated) == ("a_001", "a", 3, "/x.jpg", "/x.png", 640, 480, 0, True), fr
ok("a frame row of frames.json becomes a frame, sizes as numbers")

# ---- --selftest
p = subprocess.run([sys.executable, JOB, "--selftest"], capture_output=True, text=True, timeout=270, cwd=TMP)
out = p.stdout + p.stderr
if not HAVE_TORCH:
    assert p.returncode == 2, out
    assert out.startswith("SELF TEST: PyTorch is not installed in this Python") and "run this again" in out, out
    assert "Traceback" not in out, "a missing PyTorch is a message, not a crash"
    ok("--selftest without PyTorch says so in one line and exits with 2 (no traceback)")
else:
    assert p.returncode == 0 and "SELF TEST OK" in out, out
    assert "Held-out dots by distance range" in out and "the network, given no dots" in out, "the self test goes through the same path as a real run, verdict included"
    assert "cell weights are on" in out and "count: a cell with" in out and "(setting the weights took" in out and "training loss: each cell pulls as hard as it can be trusted" in out, "the weights are on by default and the log says how they were set"
    assert "by trust (high / middle / low)" in out and "All held-out dots by how far their cell can be trusted" in out and "high trust" in out and "low trust" in out, "the error is split by trust in the epoch lines and at the end"
    ok("--selftest trains three epochs on a made-up ground plane, writes a model file, reads it back and gets a map of the right shape and range")
print("lidar job ok")
