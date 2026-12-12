import faulthandler; faulthandler.dump_traceback_later(900, exit=True)
"""The parameter sweep of the LiDAR network, without a window (lidar_sweep.py; trainer_core.start_run(sweep=...); needs PyTorch for the second half, like test_lidar_maps_job.py).

First half, no network: the settings a sweep can vary and how a typed value is read (sizes by name, whole numbers, limits, yes/no, a choice), the Train on / Score on lists that pair by position
(and the sentence when they do not), the rows a table is made of, the sweep and run folder names, the key that says a finished run can be kept (every setting, the Trainer's distortions, not the cores),
the epoch lines of the log, the numbers of a result, runs.csv, the sheet of maps, the sentence when the pictures changed during a sweep, what is copied out of a run folder.
Second half, a real run on a made-up recording (a flat ground, a Speck network, a few epochs, the training Python of this test):
  * a row runs as a normal Trainer run, its results are in <output>/<sweep>/run_NN_.../ (the record, the model, the maps, every dot, history.csv ...), the Trainer's own copy of the run is gone, no model
    went into the project's models, and the Trainer's settings are exactly as they were
  * the same row again is kept ("resumed") and nothing is trained; a changed setting is run again; the table's numbering can change and the finished run is still found
  * Stop kills the training and leaves nothing of the run; a run that cannot start is a "failed" record with the reason, not an exception, and leaves nothing in the project
python test_lidar_sweep.py"""
import copy
import csv
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp(prefix="opara_sweep_")
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
for p in (HERE, os.path.join(ADD, "annotator", "app"), os.path.join(ADD, "trainer")):
    sys.path.insert(0, p)
import numpy as np
from PIL import Image

import lidar_maps as lmaps
import lidar_model as lm
import lidar_sweep as sw

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def raises(fn, *words):
    try:
        fn()
    except ValueError as e:
        return all(w.lower() in str(e).lower() for w in words), str(e)
    return False, "no error"


# ---------------------------------------------------------------- what can be varied
ids = [p["id"] for p in sw.PARAMS]
ok(len(ids) == len(set(ids)) and {"size", "epochs", "stride_train", "stride_val", "seed", "lr", "weight_decay"} <= set(ids), f"{len(ids)} settings can be varied, each once: {', '.join(ids)}")
ok("patience" not in ids and sw.ALWAYS == {"patience": 0}, "'Stop early' is not one of them: a sweep always goes the whole way")
ok([k for k, _n in sw.SIZE_CHOICES] == ["k", "t", "n", "s", "m", "l"], "the sizes are the network's six (not the plain interpolation)")
ok(sw.size_key("Speck") == "k" and sw.size_key("tiny") == "t" and sw.size_key(" N ") == "n" and sw.size_key("l") == "l", "a size is read by its name, in any case, or by its letter")
good, text = raises(lambda: sw.size_key("huge"), "huge", "Speck", "Large")
ok(good, f"a size that is not one says which are: {text}")
ok(sw.convert("epochs", "40") == 40 and sw.convert("lr", "0.001") == 0.001 and sw.convert("weights", "no") is False and sw.convert("weights", "Yes") is True, "whole numbers, numbers and yes/no are read")
ok(sw.convert("weight_decay", "Moderate") == "moderate" and sw.convert("head", "NUMBER") == "number", "a choice is read in any case")
ok(raises(lambda: sw.convert("epochs", "1.5"), "epochs", "whole number")[0] and raises(lambda: sw.convert("epochs", "abc"), "'abc'")[0], "a whole number must be whole, and a word is not a number")
good, text = raises(lambda: sw.convert("epochs", "0"), "epochs", "outside", "1", "5000")
ok(good, f"a value outside the Trainer's own limits says the limits: {text}")
ok(raises(lambda: sw.convert("stride_train", "100001"), "outside")[0] and raises(lambda: sw.convert("seed", "1000000"), "outside")[0] and sw.convert("seed", "999999") == 999999, "Train on and Seed have the Trainer's limits")
ok(raises(lambda: sw.convert("weight_decay", "huge"), "soft", "moderate", "aggressive")[0] and raises(lambda: sw.convert("weights", "maybe"), "yes/no")[0], "a choice and a yes/no that are not one say so")
ok(sw.param_text("size", "k") == "Speck" and sw.param_text("weights", True) == "yes" and sw.param_text("lr", 0.002) == "0.002" and sw.param_text("epochs", 40) == "40", "the text of a value is the one the table takes back")
ok(all(sw.convert(p["id"], sw.param_text(p["id"], sw.convert(p["id"], sw.now_values({"lr": 0.002, "epochs": 40, "stride_train": 1, "stride_val": 1, "share": 20, "weight_decay": "soft", "batch": 8, "width": 320, "seed": 0,
                                                                                    "weights": True, "support": True, "head": "bins", "bins": 64, "softness": 10}, "n")[p["id"]]))) is not None for p in sw.PARAMS), "what the Trainer holds now reads back through the table")

# ---------------------------------------------------------------- the lists
ok(sw.parse_list("1, 10, 50", "stride_train") == [1, 10, 50] and sw.parse_list("1;10 50", "stride_train") == [1, 10, 50] and sw.parse_list(" 7 ", "stride_val") == [7], "a list is split at commas, semicolons or spaces")
ok(raises(lambda: sw.parse_list("", "stride_train"), "train on", "nothing")[0] and raises(lambda: sw.parse_list("1, x", "stride_val"), "score on", "'x'")[0], "an empty list and a bad entry name the list")
ok(sw.paired("1, 10, 50", "2, 22, 80") == [(1, 2), (10, 22), (50, 80)], "Train on and Score on pair by position: 1 with 2, 10 with 22, 50 with 80")
good, text = raises(lambda: sw.paired("1, 10", "2"), "Train on has 2 entries", "Score on has 1")
ok(good, f"lists of different length: {text}")
ok("Train on has 1 entry and" in raises(lambda: sw.paired("1", "2, 3"))[1], "one entry is not 'entries'")
rows = sw.design_rows(["Speck", "Tiny"], [10, 40], [(1, 2), (10, 22)], fixed={"seed": "3"})
ok(len(rows) == 8 and rows[0] == {"size": "Speck", "epochs": "10", "stride_train": "1", "stride_val": "2", "seed": "3"} and rows[1]["stride_train"] == "10" and rows[2]["epochs"] == "40" and rows[4]["size"] == "Tiny",
   "a table is every size, every epochs, every pair, in that nesting; fixed settings go in every row")
rows = sw.design_rows([None], [5, 10], [(1, 2), (10, 22)])
ok(rows == [{"epochs": "5", "stride_train": "1", "stride_val": "2"}, {"epochs": "5", "stride_train": "10", "stride_val": "22"}, {"epochs": "10", "stride_train": "1", "stride_val": "2"},
            {"epochs": "10", "stride_train": "10", "stride_val": "22"}], "a list that is not used (None) leaves its setting out of the rows")
ok(sw.design_rows(["Tiny"], [None], [(None, None)]) == [{"size": "Tiny"}], "so does an epochs list or a pair list that is not used")

# ---------------------------------------------------------------- one run's settings
base = {"share": 20, "stride_train": 1, "stride_val": 1, "seed": 0, "lr": 0.002, "epochs": 40, "batch": 8, "width": 320, "patience": 5, "weights": True, "head": "bins", "bins": 64, "softness": 10,
        "cores": 0, "weight_decay": "soft"}
before = copy.deepcopy(base)
size, prm = sw.effective(base, "n", {"size": "Speck", "epochs": "12", "stride_train": "10", "stride_val": "22", "weights": "no"})
ok(size == "k" and prm["epochs"] == 12 and prm["stride_train"] == 10 and prm["stride_val"] == 22 and prm["weights"] is False and prm["lr"] == 0.002, "a row's values go over the Trainer's settings and nothing else changes")
ok(prm["patience"] == 0 and base == before, "'Stop early' is off in every run, and the Trainer's own settings are not touched")
ok(sw.effective(base, "baseline", {})[0] == "n" and sw.effective(base, None, {"nonsense": "1"})[1]["epochs"] == 40, "no size chosen (or the plain interpolation) is Nano; an unknown id is ignored")
ok(raises(lambda: sw.effective(base, "n", {"epochs": "0"}), "epochs")[0], "a row with a value that cannot be used is refused with the reason")
sp = sw.study_params(base, "t")
ok(len(sp) == len(sw.PARAMS) and sp[0]["id"] == "size" and sp[0]["now"] == "Tiny" and sp[0]["choices"][0] == "Speck" and next(x for x in sp if x["id"] == "epochs")["now"] == "40"
   and next(x for x in sp if x["id"] == "weights")["kind"] == "bool" and next(x for x in sp if x["id"] == "weight_decay")["choices"] == ["soft", "moderate", "aggressive"],
   "the study is offered every setting with what the Trainer holds now (the size by name, the choices listed)")

# ---------------------------------------------------------------- names and keys
root = os.path.join(TMP, "names")
os.makedirs(os.path.join(root, "sweep 1"))
os.makedirs(os.path.join(root, "sweep 2"))
ok(sw.next_sweep_name(root) == "sweep 3" and sw.next_sweep_name(os.path.join(TMP, "none")) == "sweep 1", "a sweep with no name is the next free 'sweep N'")
ok(sw.next_sweep_name(root, "a/b:c ") == "a_b_c" and sw.next_sweep_name(root, "my sweep") == "my sweep", "a typed name is kept, made safe for a folder")
ok(sw.run_folder_name(3, {"size": "Speck", "epochs": "40", "stride_train": "10", "stride_val": "22"}) == "run_03_speck_e40_t10_s22" and sw.run_folder_name(12, {}) == "run_12", "a run folder says its number and what it varies")
ok(sw.run_folder_name(1, {"weights": "no", "lr": "0.001", "weight_decay": "Moderate"}).startswith("run_01_lr0.001_wd") and ":" not in sw.run_folder_name(1, {"lr": "a:b"}), "and is a safe name")
k1 = sw.run_key("k", {"epochs": 10, "lr": 0.002, "cores": 0}, {"enabled": False})
ok(k1 == sw.run_key("k", {"lr": 0.002, "epochs": 10, "cores": 8}, {"enabled": False}), "the key does not depend on the order of the settings or on the cores")
ok(len({k1, sw.run_key("t", {"epochs": 10, "lr": 0.002}, {"enabled": False}), sw.run_key("k", {"epochs": 11, "lr": 0.002}, {"enabled": False}), sw.run_key("k", {"epochs": 10, "lr": 0.003}, {"enabled": False}),
        sw.run_key("k", {"epochs": 10, "lr": 0.002}, {"enabled": True})}) == 5, "but it does on the size, any setting, and the Trainer's distortions")

# ---------------------------------------------------------------- the log, the result
st = {}
ok(sw.epoch_progress("starting\n", st) is None, "a log with no epoch line says nothing")
line = "epoch 3/40  loss 1.2345  held out: median error 18.4 %, 51 % within 20 %, mean 1.25 m  training frames: median error 12.0 %, 60 % within 20 %  (95 s)\n"
ok(sw.epoch_progress("noise\n" + line, st) == "epoch 3/40, held out 18.4 %", f"the last epoch line gives 'epoch 3/40, held out 18.4 %': {sw.epoch_progress(line, {})}")
ok(sw.epoch_progress("more text\n", st) == "epoch 3/40, held out 18.4 %" and sw.epoch_progress("epoch 4/40  loss 1.0  held out: median error 17.0 %, 5 % within 20 %\n", st) == "epoch 4/40, held out 17.0 %", "and is kept until the next one")
ok(sw.stage_text("copy", 10, 120) == "getting the pictures ready 10/120" and sw.stage_text("start", 0, 0) == "starting the training", "the stages of getting a run ready are said in words")
hist = [{"epoch": 1, "loss": 2.0, "val_median_rel": 0.30, "val_within_20": 0.2, "val_mae_m": 3.0, "train_median_rel": 0.28, "train_within_20": 0.22, "seconds": 30.0},
        {"epoch": 2, "loss": 1.0, "val_median_rel": 0.15, "val_within_20": 0.5, "val_mae_m": 1.9, "train_median_rel": 0.10, "train_within_20": 0.6, "seconds": 31.0},
        {"epoch": 3, "loss": 0.9, "val_median_rel": 0.17, "val_within_20": 0.45, "val_mae_m": 2.0, "train_median_rel": 0.08, "train_within_20": 0.7, "seconds": 31.0}]          # each epoch row holds that epoch's OWN seconds (a real run: 28 s, 28 s, ...)
res = {"ok": True, "history": hist, "info": {"epoch": 2, "total_epochs": 3, "dist_mae_m": 1.9}}
m = sw.metrics_of(res)
ok(m["err_best"] == 0.15 and m["err_last"] == 0.17 and m["within20"] == 0.5 and m["train_err"] == 0.10 and m["best_epoch"] == 2 and m["epochs_run"] == 3 and m["seconds"] == 92.0, f"the numbers of a run: best epoch's and last epoch's error, within 20 %, training error: {m}")
rec = {"index": 1, "status": "ok", "metrics": m, "seconds": 130.0, "parameters": 12345, "pictures": {"train": 1200, "val": 300}, "folder": "x", "maps": {"worst_cell_error": 0.31, "largest_gap": 0.12}}
o = sw.case_outputs(rec, [x["id"] for x in sw.OUTPUTS])
ok(o["err_best"] == 15.0 and o["err_last"] == 17.0 and o["within20"] == 50.0 and o["train_err"] == 10.0 and o["best_epoch"] == 2 and o["minutes"] == 1.5 and o["parameters"] == 12345
   and o["worst_cell"] == 31.0 and o["largest_gap"] == 12.0 and o["pictures"] == "1,200 / 300" and o["folder"] == "x", f"the study's table takes them in per cent, minutes and points: {o}")
ok("support" in sw.BY_ID and sw.BY_ID["support"]["kind"] == "bool" and sw.SHORT["support"] == "su", "the sweep can vary whether the network says 'insufficient LiDAR support'")
hist_s = [dict(h, val_blanked=0.2 - 0.05 * i, val_empty_blanked=0.9, val_supported_blanked=0.02, val_kept_median_rel=0.11 - 0.01 * i) for i, h in enumerate(hist)]
ms = sw.metrics_of({"ok": True, "history": hist_s, "info": {"epoch": 2, "total_epochs": 3}})
ok(abs(ms["blank_dots"] - 0.15) < 1e-12 and ms["empty_blank"] == 0.9 and ms["supported_blank"] == 0.02 and abs(ms["kept_err"] - 0.10) < 1e-12, "the best epoch's blank shares and the error at the dots it answered are read from the history")
os_ = sw.case_outputs({"metrics": ms}, ["blank_dots", "kept_err", "empty_blank"])
ok(abs(os_["blank_dots"] - 15.0) < 1e-9 and abs(os_["kept_err"] - 10.0) < 1e-9 and os_["empty_blank"] == 90.0, f"the table takes them in per cent: {os_}")
ok(m["blank_dots"] is None and sw.case_outputs(rec, ["blank_dots", "kept_err", "empty_blank"]) == {"blank_dots": None, "kept_err": None, "empty_blank": None}, "a run that did not say it has none (nothing is made up)")
rows_s = sw.runs_csv_rows([dict(rec, metrics=ms, values={}, params={})])
ok(rows_s[0][-4:] == ["blank_dots_best_pct", "error_at_answered_dots_best_pct", "empty_cells_blank_best_pct", "supported_cells_blank_best_pct"] and rows_s[1][-4:] == [15.0, 10.0, 90.0, 2.0] and len(rows_s[0]) == len(rows_s[1]),
   f"runs.csv has the four columns, filled for this run: {rows_s[1][-4:]}")
rows_p = sw.runs_csv_rows([dict(rec, values={}, params={})])
ok(rows_p[1][-4:] == ["", "", "", ""] and len(rows_p[0]) == len(rows_p[1]), "and empty for a run that did not say it")
m40 = sw.metrics_of({"history": [{"epoch": i + 1, "val_median_rel": 0.1, "seconds": 28.0} for i in range(40)], "info": {"epoch": 29}})
ok(m40["seconds"] == 1120.0 and sw.case_outputs({"metrics": m40}, ["minutes"])["minutes"] == 18.7, f"the training time of 40 epochs of 28 s is 18.7 minutes, not one epoch's half minute: {m40['seconds']}")
ok(sw.metrics_of({"history": [{"epoch": 1, "val_median_rel": 0.1}], "info": {}})["seconds"] is None, "a history with no times gives no training time (nothing is made up)")
ok(set(sw.case_outputs({"status": "failed"}, ["err_best", "minutes", "pictures"]).values()) == {None}, "a run that failed has no numbers (nothing is made up)")
ok(sw.metrics_of({"history": [], "info": {}})["err_best"] is None, "a result with no history gives no error rather than a crash")

# ---------------------------------------------------------------- what is copied out of a run folder
rd = os.path.join(TMP, "fakerun")
os.makedirs(os.path.join(rd, "models"))
os.makedirs(os.path.join(rd, "lidar", "images"))
for n in ("job.json", "log.txt", "history.json", "diagnostic.txt", "error_map.png", "maps.npz", "dots_heldout.npz", "best_state.pt", "stop_after_run"):
    open(os.path.join(rd, n), "w").write("x")
open(os.path.join(rd, "models", "lidar" + lm.EXT), "wb").write(b"model")
open(os.path.join(rd, "lidar", "frames.json"), "w").write("{}")
json.dump(res, open(os.path.join(rd, "result.json"), "w"))
dest = os.path.join(TMP, "dest")
got = sw.collect(rd, dest)
have = sorted(os.listdir(dest))
ok("model.oplm" in have and "history.csv" in have and "error_map.png" in have and "maps.npz" in have and "dots_heldout.npz" in have and "result.json" in have and "log.txt" in have, f"the record, model, maps, dots, history and log are copied: {have}")
ok("best_state.pt" not in have and "frames.json" not in have and "stop_after_run" not in have and not os.path.exists(os.path.join(dest, "lidar")), "the training state, the frozen pictures and the control files are not")
rows = list(csv.reader(open(os.path.join(dest, "history.csv"), encoding="utf-8")))
ok(rows[0][:3] == ["epoch", "loss", "val_median_rel"] and len(rows) == 4 and rows[2][2] == "0.15" and rows[1][0] == "1", "history.csv is the history, an epoch a line")
ok(sw.collect(os.path.join(TMP, "nothing"), os.path.join(TMP, "dest2")) == [], "a run folder that is not there gives nothing, no error")

# ---------------------------------------------------------------- the sweep's own files
out = os.path.join(TMP, "out")
sweep = "sweep 1"


def fake_run(idx, values, err, status="ok", key=None, digest="d1", data=None):
    folder = os.path.join(out, sweep, sw.run_folder_name(idx, values))
    os.makedirs(folder, exist_ok=True)
    held = {"n": np.full((12, 16), 60), "median": np.full((12, 16), err), "mean": np.full((12, 16), err), "bias": np.zeros((12, 16)), "within_10": np.full((12, 16), 0.3), "within_20": np.full((12, 16), 0.6)}
    if status == "ok":
        lmaps.write_npz(os.path.join(folder, "maps.npz"), held, None, {"size": "k"})
    r = {"index": idx, "values": values, "size": "k", "size_name": "Speck", "params": sw.effective(base, "n", values)[1], "key": key or f"k{idx}", "data": data or {"frames": 100}, "status": status,
         "seconds": 100.0 + idx, "error": None if status == "ok" else "line one\nline two", "pictures": {"train": 10, "val": 5, "digest": digest},
         "metrics": sw.metrics_of(res) if status == "ok" else {}, "maps": {"worst_cell_error": 0.4, "largest_gap": 0.1}, "parameters": 999 if status == "ok" else None}
    sw.write_record(folder, r)
    return folder


f1 = fake_run(1, {"size": "Speck", "epochs": "10", "stride_train": "1", "stride_val": "2"}, 0.12)
f2 = fake_run(2, {"size": "Speck", "epochs": "10", "stride_train": "10", "stride_val": "22"}, 0.25)
f3 = fake_run(3, {"size": "Tiny", "epochs": "10", "stride_train": "10", "stride_val": "22"}, 0.0, status="failed")
r1 = sw.read_record(f1)
ok(r1["folder"] == f1 and r1["format"] == sw.FORMAT and r1["values"]["epochs"] == "10", "a record is read back with the folder it is in")
ok(sw.read_record(os.path.join(TMP, "none")) is None and sw.read_record(os.path.join(out, sweep)) is None, "a folder with no record is no run")
recs = sw.update_sweep_files(out, sweep, meta={"varied": ["stride_train", "stride_val"], "rows": 3})
bd = os.path.join(out, sweep)
ok([r["index"] for r in recs] == [1, 2, 3] and all(os.path.isfile(os.path.join(bd, n)) for n in ("sweep.json", "runs.csv", "maps_sheet.png", "README.txt")), f"sweep.json, runs.csv, maps_sheet.png and README.txt are written: {sorted(os.listdir(bd))}")
sj1 = open(os.path.join(bd, "sweep.json"), encoding="utf-8").read()
time.sleep(1.1)
sw.update_sweep_files(out, sweep, meta={"varied": ["other"]})
ok(open(os.path.join(bd, "sweep.json"), encoding="utf-8").read() == sj1, "sweep.json says how the sweep began and is not rewritten by the runs that follow")
table = list(csv.reader(open(os.path.join(bd, "runs.csv"), encoding="utf-8")))
head, body = table[0], table[1:]
ok(len(body) == 3 and all(len(r) == len(head) for r in body), f"runs.csv: a header and a line for each run, every line as long as the header ({len(head)} columns)")
col = {c: i for i, c in enumerate(head)}
ok(body[0][col["size"]] == "Speck" and body[0][col["held_out_error_best_pct"]] == "15.0" and body[0][col["held_out_error_last_pct"]] == "17.0" and body[0][col["training_minutes"]] == "1.5"
   and body[0][col["varied"]] == "size epochs stride_train stride_val" and body[1][col["stride_train"]] == "10" and body[0][col["weights"]] == "yes", "its numbers are in per cent and minutes; every setting's value is there; the 'varied' column says which were varied")
ok(body[2][col["status"]] == "failed" and body[2][col["error"]] == "line one | line two" and body[2][col["held_out_error_best_pct"]] == "", "a failed run is a line with its reason on one line and no numbers")
from PIL import Image as _I
im = _I.open(os.path.join(bd, "maps_sheet.png"))
ok(im.size[0] > 200 and im.size[1] > 100, f"the sheet of maps is a picture ({im.size[0]} x {im.size[1]})")
rb, cb = sw.sheet_labels(r1)
ok(rb == "Speck 10 ep" and cb == "1 / 2", f"in the sheet a run sits in the row 'Speck 10 ep' and the column '1 / 2': '{rb}' / '{cb}'")
ok(sw.sheet_labels({"values": {"size": "Tiny", "lr": "0.01"}}) == ("Tiny", "lr 0.01") and sw.sheet_labels({"values": {}}) == ("run", "-"), "other settings are columns by their name")
d = sw.find_done(bd, "k1", {"frames": 100})
ok(d and d[0] == f1 and sw.find_done(bd, "k1", {"frames": 101}) is None and sw.find_done(bd, "k3", {"frames": 100}) is None and sw.find_done(bd, "nope", {"frames": 100}) is None,
   "a finished run is found by its key and its data (not by its name); a failed run, other data or another key are not found")
ok(sw.data_warning(recs) is None, "pictures that agree: no warning")
fake_run(4, {"size": "Speck", "epochs": "10", "stride_train": "1", "stride_val": "2"}, 0.13, digest="d2")
ok("different pictures" in (sw.data_warning(sw.update_sweep_files(out, sweep)) or ""), "runs of the same split on different pictures: a warning that they cannot be compared")
ok(sw.update_sweep_files(out, "no such sweep") == [], "an empty or missing sweep folder gives no records")

# ---------------------------------------------------------------- a real run, a made-up recording
try:
    import torch  # noqa: F401
except ImportError:
    print("skip  PyTorch is not installed: the second half (a real run) is not made")
    print("\n" + ("ALL OK" if not FAILS else f"{len(FAILS)} FAILED"))
    sys.exit(1 if FAILS else 0)

import trainer_core as tc

W, H, HORIZON = 64, 48, 20


def make_session(name, n):
    folder = os.path.join(TMP, "raw", name)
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
            depth[row, ::3] = int(min(60000.0, 60000.0 / (row - HORIZON + 0.5)))        # millimetres: a flat ground
        Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,100,100,1.0")
    open(os.path.join(folder, "index.csv"), "w").write("\n".join(lines) + "\n")
    json.dump({"image_size": [W, H], "camera_matrix": [[40.0, 0, W / 2], [0, 40.0, H / 2], [0, 0, 1]], "distortion": [0, 0, 0, 0, 0]}, open(os.path.join(folder, "meta.json"), "w"))
    return folder


tp = tc.TrainingProject(os.path.join(TMP, "S.training"))
tp.data.add_class("person")
for name in ("ra", "rb", "rc", "rd"):
    tp.data.import_gimble_session(make_session(name, 16))
PRM = {"share": 25, "stride_train": 1, "stride_val": 1, "seed": 1, "epochs": 2, "batch": 4, "width": 64, "cores": 1, "weights": False}
tp.set_settings({"model": {"type": "lidar_net", "size": "n", "params": dict(PRM)}})
settings_before = json.dumps(tp.settings, sort_keys=True, default=str)
snap = sw.snapshot(tp)
ok(snap["type"] == "lidar_net" and snap["size"] == "n" and snap["params"]["epochs"] == 2 and snap["data"]["frames"] == 64 and snap["data"]["recordings"] == 4, f"the snapshot of the Trainer: model, size, settings and the pictures it has: {snap['data']}")


def listing(folder):
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


models_before = [os.path.join(dp, f) for dp, _dn, fs in os.walk(tp.models_dir) for f in fs]
said = []
t0 = time.time()
vals = {"size": "Speck", "epochs": "2", "stride_train": "1", "stride_val": "1"}
rec = sw.run_case(tp, vals, index=1, out_root=out, sweep="real", python=sys.executable, me_name="tester", progress=said.append, cancel=lambda: False, base=snap, poll=0.2)
t_first = time.time() - t0
fol = os.path.join(out, "real", "run_01_speck_e2_t1_s1")
ok(rec["status"] == "ok" and rec["folder"] == fol and not rec.get("resumed"), f"a row runs as a normal Trainer run and succeeds ({t_first:.0f} s): {rec.get('error')}")
have = listing(fol)
need = ["sweep_run.json", "job.json", "log.txt", "result.json", "history.json", "history.csv", "diagnostic.txt", "model.oplm", "error_map.png", "bias_map.png", "count_map.png", "examples.png", "maps.csv",
        "maps.npz", "dots_heldout.npz", "dots_train.npz"]
ok(all(n in have for n in need), f"its folder holds {len(have)} files: " + ", ".join(n for n in need if n not in have) + (" MISSING" if not all(n in have for n in need) else " all there"))
ok(lm.read_header(os.path.join(fol, "model.oplm")) is not None and rec["parameters"] and rec["parameters"] > 100, f"the model is a model file ({rec['parameters']:,} parameters)")
job = json.load(open(os.path.join(fol, "job.json"), encoding="utf-8"))
ok(job["epochs"] == 2 and job["size"] == "k" and job["patience"] == 0 and job["models_dirs"] == [] and job["raw_dots"] is True and job.get("sweep") is True, "the job was a Speck of 2 epochs that never stops early, saves no model into the project, and keeps every dot")
ok(listing(tp.runs_dir) == [], f"the Trainer's own copy of the run is gone: {listing(tp.runs_dir)}")
models_after = [os.path.join(dp, f) for dp, _dn, fs in os.walk(tp.models_dir) for f in fs]
ok(models_after == models_before, "and no model went into the project's models")
ok(json.dumps(tp.settings, sort_keys=True, default=str) == settings_before, "the Trainer's settings are exactly as they were")
m = rec["metrics"]
ok(m["err_best"] is not None and m["err_last"] is not None and m["best_epoch"] in (1, 2) and m["epochs_run"] == 2 and m["seconds"] > 0, f"the numbers: best {100 * m['err_best']:.1f} %, last {100 * m['err_last']:.1f} %, best epoch {m['best_epoch']}")
ok(rec["pictures"]["train"] > 0 and rec["pictures"]["val"] > 0 and len(rec["pictures"]["digest"]) == 16, f"the pictures it used are counted and fingerprinted: {rec['pictures']['train']} train / {rec['pictures']['val']} held out")
ok(rec["maps"] is not None and rec["maps"]["cells"] == 192, "the summary of its maps is in the record")
raw = np.load(os.path.join(fol, "dots_heldout.npz"))
ok(len(raw["true"]) > 0 and int(lmaps.read_npz(os.path.join(fol, "maps.npz"))["held"]["n"].sum()) <= len(raw["true"]), f"every held-out dot is kept ({len(raw['true']):,})")
ok(any("epoch" in s for s in said) or any("starting the training" in s for s in said), f"progress was told: {said[:3]}")
back = sw.read_record(fol)
ok(back["status"] == "ok" and back["key"] == rec["key"] and back["values"] == vals, "the record on disk is the record")
csv_rows = sw.update_sweep_files(out, "real", meta={"varied": ["size", "epochs"]})
ok(len(csv_rows) == 1 and os.path.isfile(os.path.join(out, "real", "maps_sheet.png")) and os.path.isfile(os.path.join(out, "real", "runs.csv")), "the sweep's files are made from it")

# kept as it was
said2 = []
t0 = time.time()
again = sw.run_case(tp, vals, index=1, out_root=out, sweep="real", python=sys.executable, me_name="tester", progress=said2.append, cancel=lambda: False, base=snap, poll=0.2)
ok(again.get("resumed") is True and again["status"] == "ok" and time.time() - t0 < 5 and listing(tp.runs_dir) == [] and again["metrics"] == rec["metrics"], f"the same row again is kept, not trained ({time.time() - t0:.1f} s): {said2}")
# the numbering of the table changed: still found
moved = sw.run_case(tp, vals, index=7, out_root=out, sweep="real", python=sys.executable, me_name="tester", progress=lambda s: None, cancel=lambda: False, base=snap, poll=0.2)
ok(moved.get("resumed") is True and moved["index"] == 7 and moved["folder"] == fol and sw.read_record(fol)["index"] == 7, "a table that was changed since (the row is now number 7) still finds its finished run and numbers it afresh")
# a changed setting: run again
t0 = time.time()
vals2 = dict(vals, epochs="1")
r2 = sw.run_case(tp, vals2, index=2, out_root=out, sweep="real", python=sys.executable, me_name="tester", progress=lambda s: None, cancel=lambda: False, base=snap, poll=0.2)
ok(r2["status"] == "ok" and not r2.get("resumed") and r2["metrics"]["epochs_run"] == 1 and r2["folder"] != fol and r2["key"] != rec["key"], f"a changed setting is trained ({time.time() - t0:.0f} s) in a folder of its own")
sw.update_sweep_files(out, "real")
tab = list(csv.reader(open(os.path.join(out, "real", "runs.csv"), encoding="utf-8")))
ok(len(tab) == 3 and {r[0] for r in tab[1:]} == {"2", "7"}, f"runs.csv has a line for each of them: {[r[0] for r in tab[1:]]}")

# the report to send back: a healthy sweep
real_dir = os.path.join(out, "real")
text, problems = sw.report_text(real_dir, header=["header line one"])
ok(problems == [] and text.startswith("OpenPara LiDAR sweep report") and "header line one" in text and "VERDICT: nothing looks wrong." in text, f"a healthy sweep has a report with no problems: {problems}")
ok("run 02" in text and "run 07" in text and text.count("11 of 11 expected files") == 2 and "best epoch" in text and "last epoch" in text and "runs.csv" in text and "maps_sheet.png" in text, "it has both runs, their numbers and files, and the sweep's own files")
away = os.path.join(real_dir, os.path.basename(r2["folder"]), "error_map.png")
os.replace(away, away + ".away")
text2, problems2 = sw.report_text(real_dir)
ok(len(problems2) == 1 and "missing files: error_map.png" in problems2[0] and "MISSING: error_map.png" in text2 and "VERDICT: 1 thing to look at" in text2, f"a missing file in a run's folder is named: {problems2}")
os.replace(away + ".away", away)
sheet = os.path.join(real_dir, "maps_sheet.png")
os.replace(sheet, sheet + ".away")
text3, problems3 = sw.report_text(real_dir)
ok(len(problems3) == 1 and "maps_sheet.png" in problems3[0], f"a missing sheet of maps is named: {problems3}")
os.replace(sheet + ".away", sheet)
ok(sw.report_text(real_dir)[1] == [], "and with everything back the report is clean again")
text4, problems4 = sw.report_text(os.path.join(out, "no such sweep"))
ok(problems4 and "holds no run" in problems4[0] and "VERDICT" in text4, f"a folder that is not there has a report that says so: {problems4}")
# the same row on other data is not kept
snap2 = dict(snap, data=dict(snap["data"], frames=snap["data"]["frames"] + 1))
ok(sw.find_done(os.path.join(out, "real"), rec["key"], snap2["data"]) is None, "the same settings on other pictures (the Annotator has more now) are not taken as done")

# Stop: the training is killed and nothing is left
flag = {"stop": False}


def tell(text):
    if "starting the training" in text or text.startswith("epoch"):
        flag["stop"] = True


t0 = time.time()
stopped = False
try:
    sw.run_case(tp, dict(vals, epochs="30"), index=3, out_root=out, sweep="real", python=sys.executable, me_name="tester", progress=tell, cancel=lambda: flag["stop"], base=snap, poll=0.2)
except sw.Stopped:
    stopped = True
ok(stopped and time.time() - t0 < 120, f"Stop ends the run ({time.time() - t0:.0f} s)")
ok(listing(tp.runs_dir) == [] and not [n for n in listing(os.path.join(out, "real")) if "e30" in n], "and nothing is left of it, in the project or in the output")
# Stop before the training starts (while the pictures are got ready)
stopped = False
try:
    sw.run_case(tp, dict(vals, epochs="31"), index=4, out_root=out, sweep="real", python=sys.executable, me_name="tester", progress=lambda s: None, cancel=lambda: True, base=snap, poll=0.2)
except sw.Stopped:
    stopped = True
ok(stopped and listing(tp.runs_dir) == [] and not [n for n in listing(os.path.join(out, "real")) if "e31" in n], "Stop while the pictures are being got ready ends it too, leaving nothing")

# a run that cannot start is a failed record, not an exception
bad = sw.run_case(tp, vals, index=5, out_root=out, sweep="bad", python=os.path.join(TMP, "no_such_python"), me_name="tester", progress=lambda s: None, cancel=lambda: False, base=snap, poll=0.2)
ok(bad["status"] == "failed" and bad["error"] and "no_such_python" in bad["error"] and sw.read_record(bad["folder"])["status"] == "failed", f"the training Python cannot be started: a failed record with the reason ({bad['error'][:80]})")
ok(listing(tp.runs_dir) == [], "and the Trainer's runs folder has nothing of it")
nocal = sw.run_case(tp, vals, index=6, out_root=out, sweep="bad", python=sys.executable, me_name="tester", progress=lambda s: None, cancel=lambda: False, base=dict(snap, params=dict(snap["params"], calibration=os.path.join(TMP, "none.json"))), poll=0.2)
ok(nocal["status"] == "failed" and "calibration" in nocal["error"].lower() and listing(tp.runs_dir) == [], f"a calibration file that is not there: a failed record that says so ({nocal['error'][:70]})")
refuse = None
try:
    sw.run_case(tp, vals, index=8, out_root=out, sweep="bad", python=sys.executable, me_name="tester", progress=lambda s: None, cancel=lambda: False, base=dict(snap, type="yolo_boxes"), poll=0.2)
except ValueError as e:
    refuse = str(e)
ok(refuse and "LiDAR" in refuse, f"a Trainer whose model is not the LiDAR network is refused: {refuse}")
failed_rows = sw.update_sweep_files(out, "bad")
ok(len(failed_rows) == 2 and all(r["status"] == "failed" for r in failed_rows) and not os.path.exists(os.path.join(out, "bad", "maps_sheet.png")), "a sweep of failed runs has its table and no sheet of maps")
btext, bprob = sw.report_text(os.path.join(out, "bad"))
ok(any("run 05 failed" in x for x in bprob) and any("run 06 failed" in x for x in bprob) and btext.count("    why: ") == 2 and "FAILED" in btext and "(0 ok, 2 failed)" in btext, f"the report of a failed sweep says which runs failed and why: {bprob}")
ok(not any("maps_sheet" in x for x in bprob), "and does not ask for a sheet of maps that a sweep of failed runs cannot have")
ok(json.dumps(tp.settings, sort_keys=True, default=str) == settings_before, "after all of it the Trainer's settings are still exactly as they were")

print("\n" + ("ALL OK" if not FAILS else f"{len(FAILS)} FAILED"))
sys.exit(1 if FAILS else 0)
