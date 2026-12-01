import faulthandler; faulthandler.dump_traceback_later(300, exit=True)
"""The Backfill tab's saved queue (bf_queue): which recordings are waiting, what was found for each, what is remembered from one recording
to the next, and that a damaged or hand-edited queue file never stops the tab from opening.  Recordings here are SIMULATED (bf_sim).
What this cannot show: the queue on a real Pi's folders on another drive that is sometimes not plugged in (a recording that has gone is
only checked as 'missing' by the tab; see test_annotator_backfill.py)."""
import os, sys, json, shutil, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(HERE) == "tests":
    HERE = os.path.dirname(HERE)
TMP = tempfile.mkdtemp()
ANN = os.path.join(HERE, "addons", "annotator", "app")
if not os.path.isdir(ANN):
    ANN = os.path.join(HERE, "addons_src", "annotator", "app")
sys.path.insert(0, ANN)
import numpy as np
import bf_queue as bq, bf_engine as eng, bf_auto, bf_sim as sim, bf_session as ses

FAILS = []
def ok(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)

root = os.path.join(TMP, "Gimble_Pi", "recordings")
names = ("20261130_183015", "20261201_070321", "20261201_071044")
dirs = []
for n in names:
    d = os.path.join(root, n)
    sim.make_recording(d, sim.SimConfig(kind="swing", pivot_back_m=0.6, seconds=1.5, seed=len(dirs) + 1))
    dirs.append(d)
os.makedirs(os.path.join(root, "not_a_recording"))
with open(os.path.join(root, "not_a_recording", "notes.txt"), "w") as f:
    f.write("hello")
qpath = os.path.join(TMP, "user", "Annotator", "backfill_queue.json")

# ---- what is a recording, and what is looked at without reading it all
ok(all(bq.is_recording(d) for d in dirs) and not bq.is_recording(root) and not bq.is_recording(os.path.join(root, "not_a_recording")) and not bq.is_recording(os.path.join(TMP, "nope")), "a recording is a folder with meta.json, frames.csv and udp.bin")
ok(bq.find_recordings(dirs[0]) == [dirs[0]], "a recording folder given by itself is that recording")
ok(bq.find_recordings(root) == dirs, "a folder with recordings in it gives them all, by name")
ok(bq.find_recordings(os.path.join(TMP, "Gimble_Pi")) == dirs, "and so does the folder above it")
ok(bq.find_recordings(os.path.join(TMP, "nope")) == [] and bq.find_recordings(os.path.join(root, "not_a_recording")) == [], "a folder with none, or one that is not there, gives nothing")
info = bq.peek_recording(dirs[0])
ok(info["name"] == names[0] and info["pictures"] > 30 and abs(info["seconds"] - 1.5) < 0.2 and info["size"] == [320, 240], f"peek: name, pictures and length from the small files ({info['pictures']} pictures, {info['seconds']:.1f} s)")
ok(bq.peek_recording(root) is None, "peek of something that is not a recording is None")
th = bq.thumbnail(dirs[0], 96)
ok(th is not None and th.shape == (72, 96, 3) and th.dtype == np.uint8, "a thumbnail is the picture at the width asked for")
ok(bq.thumbnail(root) is None, "no thumbnail for a folder that is not a recording")

# ---- adding
q = bq.Queue(qpath)
ok(q.items == [] and q.problem == "", "a new queue is empty and has nothing to say")
r = q.add([dirs[1]])
ok(r["added"] == [dirs[1]] and r["already"] == [] and r["not_recordings"] == [], "one recording added")
ok(os.path.exists(qpath), "and the queue is saved at once")
r = q.add([root, os.path.join(root, "not_a_recording"), dirs[1]])
ok(r["added"] == [dirs[0], dirs[2]] and r["already"] == [dirs[1]] and r["not_recordings"] == [os.path.join(root, "not_a_recording")], "a folder adds the recordings in it, one already there is not added twice, what is not a recording is said")
ok(q.paths() == [dirs[1], dirs[0], dirs[2]], "the order is the order they were added")
ok(q.get(dirs[0])["pictures"] == info["pictures"] and q.get(dirs[0])["state"] == bq.WAITING and q.get(dirs[0])["clock"] == "auto", "an added recording starts as waiting, with the clock on automatic")
ok(q.get(os.path.join(root, ".", names[0])) is q.get(dirs[0]) and q.get(os.path.join(TMP, "x")) is None, "a path is found however it is written")

# ---- states and what was found
ok(q.set_state(dirs[0], bq.FINDING)["state"] == bq.FINDING and q.counts() == {"waiting": 2, "finding": 1, "found": 0, "failed": 0}, "counts of each state")
d0, W, truth, = dirs[0], None, None
rec = ses.Recording.load(dirs[0])
bf = eng.Backfiller(rec)
res = bf_auto.auto_setup(bf, eng.Params())
q.set_found(dirs[0], res.params, res)
it = q.get(dirs[0])
ok(it["state"] == bq.FOUND and len(it["found"]["lines"]) == 4 and [s["name"] for s in it["found"]["steps"]] == ["delay", "axes", "pivot", "speed"], "found: the settings and what each step said are kept")
ok(q.kinds_found(dirs[0]) == ["camera delay", "IMU axes", "turning point"], f"kinds found: what was set, not what was kept ({q.kinds_found(dirs[0])})")
ok(q.kinds_found(dirs[2]) == [] and q.kinds_found(os.path.join(TMP, "x")) == [], "nothing found: nothing listed")
q.set_state(dirs[2], bq.FAILED, "this recording has no LiDAR packets")
ok(q.get(dirs[2])["state"] == bq.FAILED and "no LiDAR" in q.get(dirs[2])["why"], "a failure says why")
p = q.params_for(dirs[0])
ok(abs(p.delay - res.params.delay) < 1e-9 and np.allclose(p.axes, res.params.axes) and abs(p.pivot_back - res.params.pivot_back) < 1e-9, "the settings come back as they were found")

# ---- what is remembered from one recording to the next
ok(set(q.rig) == set(bq.RIG_FIELDS), "the rig remembers the delay and the mounting, and not the turning point or the speed")
p2 = q.params_for(dirs[1])
ok(abs(p2.delay - res.params.delay) < 1e-9 and np.allclose(p2.axes, res.params.axes) and p2.pivot_back == 0.0 and p2.velocity == (0.0, 0.0, 0.0), "a recording with no settings of its own starts from the rig's, with no turning point and no speed")
ok(bq.Queue(os.path.join(TMP, "other.json")).params_for("anything").delay == 0.0, "with nothing remembered it is the defaults")

# ---- the file, read back
q2 = bq.Queue(qpath)
ok(q2.paths() == q.paths(), "the queue is the same after closing and opening")
ok(q2.get(dirs[0])["state"] == bq.FOUND and q2.get(dirs[2])["state"] == bq.FAILED and q2.get(dirs[1])["state"] == bq.WAITING, "with every recording's state")
ok(q2.get(dirs[0])["found"]["lines"] == it["found"]["lines"] and np.allclose(q2.params_for(dirs[0]).axes, res.params.axes), "and what was found")
q.set_state(dirs[1], bq.FINDING)
q.set_option("auto_find", False)
ok(bq.Queue(qpath).get(dirs[1])["state"] == bq.WAITING, "a recording that was being looked at when the program closed is waiting again")
ok(bq.Queue(qpath).options["auto_find"] is False and bq.Queue(qpath).options["keep_lidar"] is False, "options are kept")
q.set_clock(dirs[0], "arrival")
q.set_clock(dirs[0], "nonsense")
ok(bq.Queue(qpath).get(dirs[0])["clock"] == "arrival", "the clock choice is kept, a nonsense one is ignored")

# ---- leaving the queue
ok(q.remove(dirs[1]) and not q.remove(dirs[1]) and dirs[1] not in q.paths() and dirs[1] not in bq.Queue(qpath).paths(), "removing takes it off the list, and off the file")
ok(all(os.path.isdir(d) and bq.is_recording(d) for d in dirs), "and never touches the recording's own folder")

# ---- a damaged or odd file
with open(qpath, "w") as f:
    f.write("{ this is not json")
qb = bq.Queue(qpath)
ok(qb.items == [] and "could not be read" in qb.problem and os.path.exists(qpath + ".bad") and not os.path.exists(qpath), "a damaged file is set aside and the queue starts empty, with a sentence about it")
with open(qpath, "w") as f:
    json.dump(["a", "list"], f)
qw = bq.Queue(qpath)
ok(qw.items == [] and "could not be read" in qw.problem and os.path.exists(qpath + ".bad"), "a file with the wrong shape is treated the same way")
odd = {"items": [{"path": dirs[0], "state": "dancing", "settings": "x", "clock": 5, "pictures": "many", "seconds": None, "size": "big"}, {"path": 5}, "x", {"path": dirs[0]}, {"path": dirs[2], "settings": {"delay": "slow", "axes": [[1, 2]], "velocity": [1, 2], "pivot_back": 0.3, "back": float("nan")}}],
       "rig": {"delay": 0.01, "evil": 1}, "options": {"auto_find": "yes", "speed": 2, "colour": 3, "reach_m": 5.0}}
with open(qpath, "w") as f:
    json.dump(odd, f)
try:
    qo = bq.Queue(qpath)
    ok(qo.paths() == [dirs[0], dirs[2]], "odd entries are skipped, a repeat is not added twice")
except Exception as e:      # noqa: BLE001
    ok(False, f"odd entries do not raise ({e})")
    qo = None
if qo:
    ok(qo.get(dirs[0])["state"] == bq.WAITING and qo.get(dirs[0])["clock"] == "auto" and qo.get(dirs[0])["pictures"] == 0 and qo.get(dirs[0])["size"] == [0, 0], "an unknown state, clock or number becomes the plain one")
    pp = qo.params_for(dirs[2])
    ok(pp.pivot_back == 0.3 and pp.delay == 0.0 and np.allclose(pp.axes, np.eye(3)) and pp.velocity == (0.0, 0.0, 0.0) and pp.back == 1.0, "a broken setting keeps the default, the good ones are used")
    ok(qo.rig == {"delay": 0.01} and qo.options["auto_find"] is True and qo.options["speed"] == 2.0 and qo.options["colour"] == "distance" and qo.options["reach_m"] == 5.0, "the rig keeps only its own fields, and an option of the wrong kind keeps its default")
    ok(qo.problem == "", "an odd file that can be read says nothing")

# ---- a queue file that cannot be written
bad = bq.Queue(os.path.join(TMP, "afile", "q.json"))
with open(os.path.join(TMP, "afile"), "w") as f:
    f.write("a file where a folder should be")
try:
    ok(bad.add([dirs[0]])["added"] == [dirs[0]] and bad.save() is False and bad.paths() == [dirs[0]], "a queue that cannot be saved is still right in memory")
except Exception as e:      # noqa: BLE001
    ok(False, f"saving to an impossible place does not raise ({e})")

shutil.rmtree(TMP, ignore_errors=True)
print()
print(f"{len(FAILS)} FAILED" if FAILS else "ALL PASSED")
sys.exit(1 if FAILS else 0)
