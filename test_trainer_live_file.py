"""The files a training run writes while the Trainer window reads them (addons_src/trainer/job_common.py replace_file, train_nn_job.Live).

On Windows a file cannot be replaced while another program has it open.  The window reads live.json of a run many times a second, and a run whose
rename met a reader dropped that write without a word: when it was the LAST one, the window went on showing a run as "running" and the next as
"queued" after the training had ended (seen in Ian's run of 2026-12-24: test_nn_live failed its first try that way).
What it checks, on any system, with a rename that is refused a number of times the way Windows refuses it: a state the window must see (a run
began, ended, or was skipped) waits for the reader and gets through; a row of the curve does not wait, and what it could not write goes out with
the next row; a reader that never lets go does not stop the training; result.json waits longer and, held for good, says so.
What it cannot show: a real second program holding the file on Windows; that is Ian's run of the whole sweep."""
import faulthandler; faulthandler.dump_traceback_later(120, exit=True)
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ADD = os.path.join(HERE, "addons_src")
sys.path[:0] = [os.path.join(ADD, "trainer"), os.path.join(ADD, "annotator", "app")]
import job_common as jc
import train_nn_job as tj

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


T = tempfile.mkdtemp(prefix="opara_live_")
real_replace = os.replace
REFUSE = {"n": 0, "calls": 0}


def held(src, dst):
    """os.replace as on Windows while a reader has the file open: refused REFUSE["n"] more times, then done."""
    REFUSE["calls"] += 1
    if REFUSE["n"] > 0:
        REFUSE["n"] -= 1
        raise PermissionError(13, "The process cannot access the file because it is being used by another process", dst)
    return real_replace(src, dst)


def read():
    with open(os.path.join(T, "live.json"), encoding="utf-8") as f:
        return json.load(f)


jc.os.replace = held
try:
    # ---- replace_file by itself
    a, b = os.path.join(T, "a.tmp"), os.path.join(T, "a.json")
    open(a, "w").write("1")
    REFUSE.update(n=3, calls=0)
    ok(jc.replace_file(a, b, wait=2.0) and open(b).read() == "1" and REFUSE["calls"] == 4, "a rename that is refused three times is tried again and gets through")
    open(a, "w").write("2")
    REFUSE.update(n=10 ** 6, calls=0)
    t0 = time.time()
    ok(jc.replace_file(a, b, wait=0.3) is False and 0.25 < time.time() - t0 < 1.5 and open(b).read() == "1" and os.path.exists(a), "a reader that never lets go: it gives up after the wait, the old file stays")
    REFUSE.update(n=10 ** 6, calls=0)
    ok(jc.replace_file(a, b, wait=0.0) is False and REFUSE["calls"] == 1, "with no wait it is tried once")
    REFUSE["n"] = 0

    # ---- the live file of a run
    plan = [{"tag": "one", "status": "queued", "epoch": 0, "val_err": None}, {"tag": "two", "status": "queued", "epoch": 0, "val_err": None}]
    live = tj.Live(T, plan, 10, 0.1)
    live.begin(0, 1)
    ok(read()["runs"][0]["status"] == "running", "a run that begins is written")
    REFUSE.update(n=5, calls=0)
    live.end(0, "done", epochs_run=10, val_err=0.05)
    ok(read()["runs"][0]["status"] == "done" and not live._owed, "the END of a run gets through a reader (the rename was refused five times first)")
    live.begin(1, 1)
    time.sleep(0.45)                                      # (past the pause between two rows)
    REFUSE.update(n=1, calls=0)
    live.epoch(1, {"epoch": 3, "val_median_rel_err": 0.2}, [{"epoch": 3}])
    ok(read()["runs"][1]["epoch"] == 0 and live._owed and REFUSE["calls"] == 1, "a row of the curve does not wait for a reader: it is tried once and is owed")
    live.epoch(1, {"epoch": 4, "val_median_rel_err": 0.2}, [{"epoch": 3}, {"epoch": 4}])
    ok(read()["runs"][1]["epoch"] == 4 and not live._owed, "and goes out with the next row, at once (not after the usual pause)")
    REFUSE.update(n=10 ** 6, calls=0)
    t0 = time.time()
    live.end(1, "done", epochs_run=10, val_err=0.04)
    ok(time.time() - t0 < 6 and live._owed and read()["runs"][1]["status"] == "running", "a reader that never lets go does not stop the training: the write is owed")
    REFUSE["n"] = 0
    live.skip_rest()
    ok(read()["runs"][1]["status"] == "done" and not live._owed, "and the next state that is written carries it")

    # ---- result.json
    job = {"run_dir": T}
    REFUSE.update(n=4, calls=0)
    jc.write_result(job, ok=True, message="fine")
    ok(json.load(open(os.path.join(T, "result.json")))["message"] == "fine", "result.json gets through a reader")
finally:
    jc.os.replace = real_replace

print()
if FAILS:
    print("FAILED:")
    for f in FAILS:
        print("  " + f)
    raise SystemExit(1)
print("OK test_trainer_live_file")
