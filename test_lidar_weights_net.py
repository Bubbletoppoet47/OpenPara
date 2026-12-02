import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
"""lidar_net.py with the cell weights: the loss, the data and the training loop (needs PyTorch; without it the test says so and passes nothing it did not run).

What it checks, with numbers worked out by hand: the loss with no weights is the plain mean of the smooth L1 at the cells that hold dots (as before); with every weight 1 it is the same number;
with weights it is the sum of weight times error over the NUMBER of cells that hold dots (so weights with an average of 1 keep the loss at the size it had), a cell with no dot never counts
whatever its weight, a far cell punishes only answers below the range under a weight as well, and the pull on the answer of a cell grows in step with its weight; the dataset gives a weight
map that is above 0 exactly where the target has a dot (also after a mirror), averages 1 over the cells with dots, and is the plain 1 per dot cell when there is no calibration;
the held-out score is the same with and without the calibration (nothing there is weighted) and the split by trust adds up to it; a short training run with the weights logs what it does,
puts the error by trust in every epoch and in its scores, and one without them logs that every cell pulls the same and has no split; both runs are held out on the same dots.
python test_lidar_weights_net.py"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
TR = os.path.join(ADD, "trainer")
sys.path.insert(0, TR)
try:
    import torch
except ImportError:
    print("PyTorch is not installed in this Python: the weighted loss and the training loop were not run (nothing here is tested without it)")
    sys.exit(0)
import json
import re

import numpy as np

import lidar_data as ld
import lidar_net as lnet
import train_lidar_job as tj

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


# ---------------------------------------------------------------- the loss, worked out by hand
# smooth L1 with beta 0.2: an error of 1 costs 1 - 0.5 * 0.2 = 0.9, an error of 0 costs 0.
pred = torch.zeros(1, 1, 4)
tgt = torch.tensor([[[1.0, 1.0, 0.0, 5.0]]])
mask = torch.tensor([[[True, True, True, False]]])
far = torch.zeros(1, 1, 4, dtype=torch.bool)
plain = lnet.masked_loss(pred, tgt, mask, far)
ok(abs(float(plain) - 0.6) < 1e-6, f"no weights: the mean over the three cells that hold dots, (0.9 + 0.9 + 0) / 3 = 0.6: {float(plain):.6f}")
ones = lnet.masked_loss(pred, tgt, mask, far, weight=torch.ones(1, 1, 4))
ok(abs(float(ones) - float(plain)) < 1e-7, f"every weight 1 is the same loss: {float(ones):.6f}")
wts = torch.tensor([[[2.0, 0.5, 3.0, 9.0]]])
wl = lnet.masked_loss(pred, tgt, mask, far, weight=wts)
ok(abs(float(wl) - 0.75) < 1e-6, f"weights 2 and 0.5 on the two cells with an error, 3 on the right one, 9 on a cell with no dot: (2 x 0.9 + 0.5 x 0.9 + 3 x 0) / 3 = 0.75: {float(wl):.6f}")
ok(abs(float(lnet.masked_loss(pred, tgt, mask, far, weight=torch.tensor([[[2.0, 0.5, 3.0, 1e6]]]))) - 0.75) < 1e-6, "a cell with no dot never counts, however large its weight")
p2 = torch.tensor([[[0.0, 0.0, 0.0, 0.0]]], requires_grad=True)
lnet.masked_loss(p2, tgt, mask, far, weight=wts).backward()
g = p2.grad[0, 0]
ok(abs(float(g[0] / g[1]) - 4.0) < 1e-5 and float(g[3]) == 0.0, f"the pull on a cell grows with its weight (2 against 0.5: four times as hard) and a cell with no dot is not pulled: {g.tolist()}")
farm = torch.tensor([[[True, True, True, False]]])
hi = torch.tensor([[[3.0, 0.0, 0.0, 0.0]]])
lo = torch.tensor([[[2.0, 2.0, 0.0, 0.0]]])
farloss = lnet.masked_loss(hi, lo, mask, farm, weight=torch.tensor([[[7.0, 1.0, 1.0, 1.0]]]))
ok(abs(float(farloss) - (0.0 + 1.9 + 0.0) / 3) < 1e-5, f"at a far cell an answer above the range's (3 for 2) costs nothing even with a weight of 7, one below it (0 for 2: 2 - 0.1 = 1.9) costs: {float(farloss):.6f}")
empty = lnet.masked_loss(torch.zeros(1, 1, 2, requires_grad=True), torch.zeros(1, 1, 2), torch.zeros(1, 1, 2, dtype=torch.bool), torch.zeros(1, 1, 2, dtype=torch.bool), weight=torch.ones(1, 1, 2))
ok(float(empty) == 0.0, "no cell with a dot: a loss of 0 that can still be differentiated")

# ---------------------------------------------------------------- the data
TMP = tempfile.mkdtemp()
folder = os.path.join(TMP, "run")
job = tj.make_selftest_job(folder, frames=16, size="n", epochs=2)
fr = json.load(open(os.path.join(folder, "lidar", "frames.json"), encoding="utf-8"))
rows_t, rows_v = fr["train"], fr["val"]
pw, ph = ld.net_size(64, 48, 64)
cal = ld.calibrate_weights([tj.frame_of(r) for r in rows_t], pw, ph, 30.0)
ok(cal["cells"] > 0 and cal["frames"] == len(rows_t) and cal["scale"] > 0, f"the calibration of the made-up training frames: {cal['cells']:,} cells, count_full {cal['count_full']}, scale {cal['scale']:.3f}")
ds = lnet.Frames(rows_t, pw, ph, 30.0, False, cal)
items = [ds[i] for i in range(len(ds))]
ok(all(len(it) == 5 for it in items) and items[0][4].shape == items[0][1].shape and items[0][4].dtype == torch.float32, "the dataset gives picture, target, mask, far and weight")
ok(all(bool(((it[4] > 0) == it[2]).all()) for it in items), "the weight is above 0 exactly at the cells that hold a dot")
tot = sum(float(it[4].sum()) for it in items)
cnt = sum(int(it[2].sum()) for it in items)
ok(abs(tot / cnt - 1.0) < 1e-3, f"over the frames the calibration was set from, the average weight of a cell with a dot is 1: {tot / cnt:.5f}")
plain_ds = lnet.Frames(rows_t, pw, ph, 30.0, False)
it0 = plain_ds[0]
ok(bool((it0[4] == it0[2].float()).all()), "with no calibration the weight is 1 at every cell with a dot and 0 elsewhere")
tr_ds = lnet.Frames(rows_t, pw, ph, 30.0, True, cal)
flipped_ok = all(bool(((it[4] > 0) == it[2]).all()) for it in (tr_ds[i % len(tr_ds)] for i in range(40)))
ok(flipped_ok, "in training (mirrored half of the time) the weights are mirrored with the target: still above 0 exactly at the dots")

# ---------------------------------------------------------------- the score does not use the weights
torch.manual_seed(0)
net = lnet.build("n", True, ld.DMIN, 30.0)
dev = torch.device("cpu")
sc0, sh0 = lnet.evaluate(net, rows_v, pw, ph, 30.0, dev, batch=4, seed=0)
sc1, sh1 = lnet.evaluate(net, rows_v, pw, ph, 30.0, dev, batch=4, seed=0, cal=cal)
ok(sc0["n"] == sc1["n"] and abs(sc0["median_rel"] - sc1["median_rel"]) < 1e-12 and abs(sc0["mae_m"] - sc1["mae_m"]) < 1e-12 and sh0["n"] == sh1["n"],
   f"the same held-out dots and the same score with or without the calibration: {sc0['n']:,} dots, median error {100 * sc0['median_rel']:.2f} %")
ok("by_trust" not in sc0 and "by_trust" in sc1 and "by_trust" in sh1, "the split by trust is there only when the weights are")
ok(sum(r["n"] for r in sc1["by_trust"]) == sc1["n"] and abs(sum(r["share"] for r in sc1["by_trust"]) - 1.0) < 1e-9 and [r["name"] for r in sc1["by_trust"]] == ["low", "middle", "high"],
   f"the three trust levels add up to all the held-out dots: {[r['n'] for r in sc1['by_trust']]} of {sc1['n']}")
ok(sum(r["n"] for r in sh1["by_trust"]) == sh1["n"], "and to the hidden dots")

# ---------------------------------------------------------------- a short training run, with and without
cfg = {"size": "n", "width": pw, "height": ph, "range_m": 30.0, "epochs": 2, "batch": 4, "lr": 3e-3, "seed": 0, "workers": 0, "patience": 0}
log_on, log_off = [], []
res_on = lnet.train(rows_t, rows_v, dict(cfg, weights=cal), log=log_on.append)
res_off = lnet.train(rows_t, rows_v, dict(cfg), log=log_off.append)
txt_on, txt_off = "\n".join(log_on), "\n".join(log_off)
ok("training loss: each cell pulls as hard as it can be trusted" in txt_on and "the held-out score is not weighted" in txt_on, "with the weights the log says how the loss is made")
ok("training loss: every cell that holds a dot pulls the same" in txt_off and "by trust" not in txt_off, "without them it says every cell pulls the same, and the epoch lines have no split")
ep = [l for l in log_on if l.startswith("epoch ")]
ok(len(ep) == 2 and all(re.search(r"by trust \(high / middle / low\): (-|[\d.]+) / (-|[\d.]+) / (-|[\d.]+) %", l) and l.rstrip().endswith("s)") for l in ep), f"each epoch line of the weighted run has the error by trust: {ep[0][:160]}")
ok(all("val_by_trust" in r and set(r["val_by_trust"]) == {"low", "middle", "high"} for r in res_on["history"]) and all("val_by_trust" not in r for r in res_off["history"]), "the history keeps the split per epoch, only for the weighted run")
ok(res_on["scores"]["n"] == res_off["scores"]["n"] and res_on["scores_hidden"]["n"] == res_off["scores_hidden"]["n"] and "by_trust" in res_on["scores"] and "by_trust" not in res_off["scores"],
   "both runs are held out on the same dots; only the weighted run has a split")
ok(all(np.isfinite(r["loss"]) for r in res_on["history"] + res_off["history"]) and res_on["best_epoch"] in (1, 2), "the losses are finite and a best epoch was kept")
ok(abs(res_on["history"][0]["loss"] - res_off["history"][0]["loss"]) < 1e-5,
   f"here every cell holds one dot, so every cell is trusted alike and the weights are all 1: the same seed gives the same training loss with and without them ({res_on['history'][0]['loss']:.6f})")

# cells that hold several dots, trusted unequally: the picture's network size is smaller than the picture (32 x 32 for 64 x 48)
cal2 = ld.calibrate_weights([tj.frame_of(r) for r in rows_t], 32, 32, 30.0)
ds2 = lnet.Frames(rows_t, 32, 32, 30.0, False, cal2)
allw = np.concatenate([it[4][it[2]].numpy() for it in (ds2[i] for i in range(len(ds2)))])
ok(allw.std() > 0.05 and abs(allw.mean() - 1.0) < 1e-3 and allw.min() >= cal2["floor"] * cal2["scale"] - 1e-6 and sum(1 for n in cal2["levels"] if n) >= 2,
   f"cells of several dots: the weights differ (std {allw.std():.3f}, from {allw.min():.2f} to {allw.max():.2f}), average {allw.mean():.4f}, trust levels {cal2['levels']}")
cfg2 = dict(cfg, width=32, height=32)
r2_on = lnet.train(rows_t, rows_v, dict(cfg2, weights=cal2), log=lambda _s: None)
r2_off = lnet.train(rows_t, rows_v, dict(cfg2), log=lambda _s: None)
ok(abs(r2_on["history"][0]["loss"] - r2_off["history"][0]["loss"]) > 1e-4, f"with unequal trust the weights change the training loss: {r2_on['history'][0]['loss']:.5f} against {r2_off['history'][0]['loss']:.5f}")
ok(r2_on["scores"]["n"] == r2_off["scores"]["n"] and sum(r["n"] for r in r2_on["scores"]["by_trust"]) == r2_on["scores"]["n"] and sum(1 for r in r2_on["scores"]["by_trust"] if r["n"]) >= 2,
   f"and the held-out dots are the same, split over at least two trust levels: {[r['n'] for r in r2_on['scores']['by_trust']]}")

import shutil
shutil.rmtree(TMP, ignore_errors=True)
print("FAILED: " + "; ".join(FAILS) if FAILS else "lidar weights (network): all passed")
sys.exit(1 if FAILS else 0)
