import faulthandler; faulthandler.dump_traceback_later(290, exit=True)
"""lidar_net.py with the distance-ranges answer (the "bins" head): the loss, the readout, the network, the training loop, the model file and the heat map (needs PyTorch; without it the test
says so and passes nothing it did not run).

What it checks, with numbers worked out by hand: the cross-entropy of chances that are all equal is ln(number of ranges) whatever the true distance is, and with weights it is the sum of
weight times that over the NUMBER of cells that hold dots (a cell with no dot never counts, however large its weight); chances that equal the answer key cost exactly the key's own spread
(lidar_data.soft_floor), the pull on the scores of a cell is (chance - key) over the number of cells, and a cell at the range costs least when the chances are in the last ranges; the tensor
versions of the answer key and of the median agree with the numpy ones; a cell split between near and far shows the likelier side and a cell whose chances are in the last range shows
exactly the range; the network gives a map (B, 1, H, W) held between ln(dmin) and ln(range) and scores (B, ranges, H, W), differs from the one-number network only in its last layer, and
a one-number state does not fit it; short training runs log what the network answers with, keep the error on training frames next to the held-out error (or none when asked for none),
and take the cell weights too; a model file keeps the head, a file with no head is still a one-number network, the file is read back to the same map, and lidar_predict.py (what Model
testing and the heat-map viewer run) gives a map in metres from a bins file; the job writes the head into the file for both answers.
python test_lidar_bins_net.py"""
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
    print("PyTorch is not installed in this Python: the distance-ranges network and its training were not run (nothing here is tested without it)")
    sys.exit(0)
import json
import math
import re
import subprocess

import numpy as np

import lidar_data as ld
import lidar_model as lm
import lidar_net as lnet
import train_lidar_job as tj

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


LN4 = math.log(4.0)
# ---------------------------------------------------------------- the loss, worked out by hand (four ranges between ln 0 and ln 4, a bell 0.5 wide)
lo, hi, S = 0.0, 4.0, 0.5
zeros = torch.zeros(1, 4, 1, 2)                                     # (B, ranges, H, W): equal scores, so equal chances of 1/4
ln = torch.tensor([[[1.3, 3.2]]])
mask = torch.tensor([[[True, True]]])
l0 = lnet.bins_loss(zeros, ln, mask, lo, hi, S)
ok(abs(float(l0) - LN4) < 1e-6, f"chances that are all equal cost ln 4 = {LN4:.6f} at any cell, whatever its true distance: {float(l0):.6f}")
lw = lnet.bins_loss(zeros, ln, mask, lo, hi, S, weight=torch.tensor([[[3.0, 1.0]]]))
ok(abs(float(lw) - 2 * LN4) < 1e-6, f"with weights 3 and 1 it is (3 x ln 4 + 1 x ln 4) / 2 = {2 * LN4:.6f}: {float(lw):.6f}")
lone = lnet.bins_loss(zeros, ln, torch.tensor([[[True, False]]]), lo, hi, S, weight=torch.tensor([[[1.0, 1e6]]]))
ok(abs(float(lone) - LN4) < 1e-6, "a cell with no dot never counts, however large its weight")
ones = lnet.bins_loss(zeros, ln, mask, lo, hi, S, weight=torch.ones(1, 1, 2))
ok(abs(float(ones) - float(l0)) < 1e-7, "every weight 1 is the plain mean")
key = torch.from_numpy(ld.soft_target([2.0, 1.0], lo, hi, 4, S)).float()                  # the answer key of two cells (n, ranges)
perfect = torch.log(key.clamp_min(1e-30)).T.reshape(1, 4, 1, 2)                              # scores whose chances ARE the key
lp = lnet.bins_loss(perfect, torch.tensor([[[2.0, 1.0]]]), mask, lo, hi, S)
ent = float(np.mean([-(k[k > 0] * np.log(k[k > 0])).sum() for k in key.numpy().astype(np.float64)]))
ok(abs(float(lp) - ent) < 1e-4 and abs(float(lnet.bins_loss(perfect[:, :, :, :1], torch.tensor([[[2.0]]]), mask[:, :, :1], lo, hi, S)) - ld.soft_floor(lo, hi, 4, S)) < 1e-4,
   f"chances equal to the key cost the key's own spread, {ent:.4f} nats here and soft_floor {ld.soft_floor(lo, hi, 4, S):.4f} for a middle distance: {float(lp):.4f}")
rnd = torch.randn(1, 4, 1, 2, requires_grad=True)
lnet.bins_loss(rnd, torch.tensor([[[2.0, 1.0]]]), mask, lo, hi, S).backward()
expect = (torch.softmax(rnd.detach(), 1) - key.T.reshape(1, 4, 1, 2)) / 2
ok(bool(torch.allclose(rnd.grad, expect, atol=1e-6)), "the pull on the scores of a cell is (its chances - its key) over the number of cells")
farlog = [torch.zeros(1, 4, 1, 1) for _ in range(3)]
farlog[0][0, 3, 0, 0] = 5.0                                                                  # chances in the last range
farlog[2][0, 0, 0, 0] = 5.0                                                                  # chances in the first range
lf = [float(lnet.bins_loss(x, torch.tensor([[[hi]]]), torch.tensor([[[True]]]), lo, hi, S)) for x in farlog]
ok(lf[0] < lf[1] < lf[2], f"a cell at the range costs least with its chances in the last range, more with them spread, most in the first: {lf[0]:.3f} < {lf[1]:.3f} < {lf[2]:.3f}")
rg = torch.randn(1, 4, 1, 2, requires_grad=True)
emp = lnet.bins_loss(rg, ln, torch.zeros(1, 1, 2, dtype=torch.bool), lo, hi, S)
emp.backward()
ok(float(emp) == 0.0 and rg.grad is not None, "no cell with a dot: a loss of 0 that can still be differentiated")

# ---------------------------------------------------------------- the tensor versions agree with the numpy ones
rng = np.random.default_rng(1)
vals = rng.uniform(math.log(0.3), math.log(30.0), 200)
tn = ld.soft_target(vals, math.log(0.3), math.log(30.0), 64, 0.1)
tt = lnet.soft_target_t(torch.from_numpy(vals), math.log(0.3), math.log(30.0), 64, 0.1).numpy()
ok(float(np.abs(tn - tt).max()) < 1e-5, f"the answer key is the same in torch and in numpy (largest difference {float(np.abs(tn - tt).max()):.1e})")
lg = torch.from_numpy(rng.normal(0, 2, (3, 64, 5, 7))).float()
mt = lnet.median_ln_t(lg, math.log(0.3), math.log(30.0))
pn = torch.softmax(lg, 1).numpy().astype(np.float64).transpose(0, 2, 3, 1)
mn = ld.median_ln(pn, math.log(0.3), math.log(30.0))
ok(tuple(mt.shape) == (3, 1, 5, 7) and float(np.abs(mt[:, 0].numpy() - mn).max()) < 1e-4, f"the median is the same in torch and in numpy, as a map (B, 1, H, W) (largest difference {float(np.abs(mt[:, 0].numpy() - mn).max()):.1e})")
L0, H0 = math.log(0.3), math.log(30.0)
two = torch.full((1, 64, 1, 1), -30.0)
two[0, 5, 0, 0], two[0, 50, 0, 0] = math.log(0.6), math.log(0.4)
step = (H0 - L0) / 64
shown = float(lnet.median_ln_t(two, L0, H0))
ok(abs(shown - (L0 + (5 + 0.5 / 0.6) * step)) < 1e-4 and math.exp(shown) < 3.0, f"a cell split 60 / 40 between near and far shows the likelier side, {math.exp(shown):.2f} m, not the middle between them (about 3 m)")
last = torch.full((1, 64, 1, 1), -30.0)
last[0, 63, 0, 0] = 5.0
ok(abs(math.exp(float(lnet.median_ln_t(last, L0, H0))) - 30.0) < 1e-4, "a cell whose chances are in the last range shows exactly the maximum range")

# ---------------------------------------------------------------- the network
nb = lnet.build("n", True, ld.DMIN, 30.0, 64)
nn_ = lnet.build("n", True, ld.DMIN, 30.0)
x = torch.rand(2, 3, 32, 48)
ob, lgb, on = nb(x), nb.logits(x), nn_(x)
ok(tuple(ob.shape) == (2, 1, 32, 48) == tuple(on.shape) and tuple(lgb.shape) == (2, 64, 32, 48), f"both networks give a map (B, 1, H, W); the bins one also has scores (B, ranges, H, W): {tuple(lgb.shape)}")
db = nb.depth(x)
ok(float(ob.min()) >= nb.lo - 1e-5 and float(ob.max()) <= nb.hi + 1e-5 and float(db.min()) >= ld.DMIN - 1e-4 and float(db.max()) <= 30.0 + 1e-3 and tuple(db.shape) == (2, 32, 48),
   f"the bins map is held between ln(dmin) and ln(range), in metres from {float(db.min()):.2f} to {float(db.max()):.2f}")
try:
    nn_.logits(x)
    bad = False
except ValueError:
    bad = True
ok(bad, "a one-number network has no scores per range, and says so")
ok(lnet.count_params(nb) - lnet.count_params(nn_) == 63 * 17, f"the two differ only in the last layer: 63 more outputs of 16 weights and a bias each = {63 * 17} parameters: {lnet.count_params(nb) - lnet.count_params(nn_)}")
sb, sn = nb.state_dict(), nn_.state_dict()
diff = [k for k in sb if sb[k].shape != sn[k].shape]
ok(list(sb) == list(sn) and diff == ["head.weight", "head.bias"], f"the weights of the two have the same names, and differ in shape only at the head: {diff}")
try:
    nb.load_state_dict(sn)
    wrong = False
except RuntimeError:
    wrong = True
ok(wrong, "a one-number state does not fit a bins network (a file is read with the head it says)")

# ---------------------------------------------------------------- short training runs
TMP = tempfile.mkdtemp()
folder = os.path.join(TMP, "run")
job = tj.make_selftest_job(folder, frames=16, size="n", epochs=2)
fr = json.load(open(os.path.join(folder, "lidar", "frames.json"), encoding="utf-8"))
rows_t, rows_v = fr["train"], fr["val"]
pw, ph = ld.net_size(64, 48, 64)
cfg = {"size": "n", "width": pw, "height": ph, "range_m": 30.0, "epochs": 2, "batch": 4, "lr": 3e-3, "seed": 0, "workers": 0, "patience": 0}
head = ld.clean_head("bins", 32, 0.1)
log_b, log_n, log_0 = [], [], []
res_b = lnet.train(rows_t, rows_v, dict(cfg, head=head), log=log_b.append)
res_n = lnet.train(rows_t, rows_v, dict(cfg), log=log_n.append)
res_0 = lnet.train(rows_t, rows_v, dict(cfg, head=head, probe=0), log=log_0.append)
tb, tn_, t0 = "\n".join(log_b), "\n".join(log_n), "\n".join(log_0)
ok(res_b["head"] == head and res_n["head"] is None, f"train() hands back the head it trained: {res_b['head']} and {res_n['head']}")
ok("32 distance ranges from 0.3 m to 30 m" in tb and "bell of credit 10 % wide" in tb and "one number for every cell" not in tb, "a bins run says what the network answers with, and how the key is made")
ok("one number for every cell" in tn_ and "distance ranges" not in tn_, "a run with no head says one number per cell, as before")
ep = [ln_ for ln_ in log_b if ln_.startswith("epoch ")]
ok(len(ep) == 2 and all(re.search(r"held out: median error [\d.]+ %.*training frames: median error [\d.]+ %, \d+ % within 20 %", ln_) and ln_.rstrip().endswith("s)") for ln_ in ep),
   f"every epoch line has the training-frame error next to the held-out error: {ep[0][:170]}")
ok(f"training error: after every epoch {len(rows_t)} training frames are scored" in tb, "the log says what the training error is")
ok(all(np.isfinite(r["loss"]) and r["loss"] > 0 and np.isfinite(r["train_median_rel"]) and 0 < r["train_within_20"] <= 1 + 1e-9 and r["train_mae_m"] > 0 for r in res_b["history"] + res_n["history"]),
   "the history keeps the training error of every epoch, for both answers")
ok(all("train_median_rel" not in r for r in res_0["history"]) and "training frames: median" not in t0 and "training error:" not in t0, "with probe 0 there is no training error, in the history or in the log")
log_3 = []
lnet.train(rows_t, rows_v, dict(cfg, head=head, probe=3, epochs=1), log=log_3.append)
ok("training error: after every epoch 3 training frames are scored" in "\n".join(log_3), "the number of training frames scored can be set")
ok(res_b["scores"]["n"] == res_n["scores"]["n"] == res_0["scores"]["n"] and res_b["scores_hidden"]["n"] == res_n["scores_hidden"]["n"], "the held-out dots are the same whatever the network answers with")
cal = ld.calibrate_weights([tj.frame_of(r) for r in rows_t], pw, ph, 30.0)
log_w = []
res_w = lnet.train(rows_t, rows_v, dict(cfg, head=head, weights=cal), log=log_w.append)
ok("training loss: each cell pulls as hard as it can be trusted" in "\n".join(log_w) and all(np.isfinite(r["loss"]) for r in res_w["history"]) and "val_by_trust" in res_w["history"][0],
   "the cell weights work with the distance ranges: the loss is weighted and the error by trust is kept")

# ---------------------------------------------------------------- it learns (a flat ground seen from a camera: distance k / (row - horizon))
cfg6 = dict(cfg, epochs=8, lr=4e-3)
r_bins = lnet.train(rows_t, rows_v, dict(cfg6, head=head), log=lambda _s: None)
e = [r["val_median_rel"] for r in r_bins["history"]]
ok(min(e) < e[0] * 0.8 or min(e) < 0.35, f"the distance-ranges network learns the made-up ground: median error {100 * e[0]:.0f} % in epoch 1, {100 * min(e):.0f} % at its best")

# ---------------------------------------------------------------- the model file keeps the head
picture = rows_v[0]["image"]
hdr_b = lm.make_header("n", (pw, ph), (64, 48), 30.0, ld.DMIN, params=res_b["params"], head=res_b["head"])
path_b = lm.write(os.path.join(TMP, "bins.oplm"), hdr_b, lnet.state_bytes(res_b["state"]))
net_b, h_b = lnet.load(path_b)
ok(net_b.bins == 32 and h_b["head"] == head, f"a bins file is read back into a network with its 32 ranges: {net_b.bins}")
m_file = lnet.predict(net_b, h_b, picture)
m_mem = lnet.predict(lnet.from_state("n", 30.0, res_b["state"], head=res_b["head"]), {"input": [pw, ph]}, picture)
ok(m_file.shape == (ph, pw) and np.allclose(m_file, m_mem, atol=1e-5) and np.isfinite(m_file).all() and m_file.min() >= ld.DMIN * 0.999 and m_file.max() <= 30.0 * 1.001,
   f"the file gives the same map as the network in memory, in metres from {m_file.min():.2f} to {m_file.max():.2f}, at the network's size {m_file.shape}")
hdr_o = {k: v for k, v in lm.make_header("n", (pw, ph), (64, 48), 30.0, ld.DMIN, params=res_n["params"]).items() if k != "head"}      # a file made before the head existed
path_o = lm.write(os.path.join(TMP, "old.oplm"), hdr_o, lnet.state_bytes(res_n["state"]))
net_o, h_o = lnet.load(path_o)
m_old = lnet.predict(net_o, h_o, picture)
ok(net_o.bins == 0 and h_o["head"] is None and m_old.shape == (ph, pw) and np.isfinite(m_old).all(), "a file with no head is read as before: one number per cell, a map at the network's size")
ok(np.allclose(m_old, lnet.predict(lnet.from_state("n", 30.0, res_n["state"]), {"input": [pw, ph]}, picture), atol=1e-5), "and gives the same map as its network in memory")

# ---- what Model testing and the heat-map viewer run: lidar_predict.py on the file, in a separate Python
outd = os.path.join(TMP, "maps")
cp = subprocess.run([sys.executable, os.path.join(TR, "lidar_predict.py"), path_b, outd, picture, rows_v[1]["image"]], capture_output=True, text=True, timeout=120)
lines = [json.loads(ln_) for ln_ in cp.stdout.splitlines() if ln_.startswith("{")]
ok(cp.returncode == 0 and len(lines) == 2 and all("map" in d and d["w"] == pw and d["h"] == ph and d["range_m"] == 30.0 for d in lines), f"lidar_predict.py on a bins file gives two maps: {cp.stdout[-300:]} {cp.stderr[-300:]}")
mp = np.load(lines[0]["map"])
ok(mp.shape == (ph, pw) and mp.dtype == np.float32 and np.allclose(mp, m_file, atol=1e-4) and mp.min() >= ld.DMIN * 0.999 and mp.max() <= 30.0 * 1.001, "the map is a float32 array in metres, the same the file gave in this Python")
cp2 = subprocess.run([sys.executable, os.path.join(TR, "lidar_predict.py"), path_o, os.path.join(TMP, "maps_old"), picture], capture_output=True, text=True, timeout=120)
ok(cp2.returncode == 0 and '"map"' in cp2.stdout, "and on a file with no head")

# ---------------------------------------------------------------- the job: the setting goes into the file
for name, params, want in (("bins", {"head": "bins", "bins": 32, "softness": 10}, {"type": "bins", "bins": 32, "softness": 0.1}), ("number", {"head": "number"}, None),
                           ("default", {}, {"type": "bins", "bins": 64, "softness": 0.1})):
    fd = os.path.join(TMP, "job_" + name)
    jb = tj.make_selftest_job(fd, frames=16, size="n", epochs=2)
    jb["params"] = dict(jb["params"], **params)
    said = []
    code = tj.run(jb, say=said.append)
    res = json.load(open(os.path.join(fd, "result.json"), encoding="utf-8"))
    saved = res["saved"][0]
    hh = lm.read_header(saved)
    ok(code == 0 and res["ok"] and hh["head"] == want and hh["trained"]["head"] == want, f"the job with {name!r} writes the head {want} into the model file: {hh['head']}")
    ok(all("train_median_rel" in r for r in res["history"]) and hh["trained"]["train_median_rel"] is not None and any("At that epoch the training frames scored" in s for s in said),
       "and keeps the training error in result.json, in the file's header and in the last line of the log")
    net_j, hj = lnet.load(saved)
    mj = lnet.predict(net_j, hj, picture)
    ok(net_j.bins == (want["bins"] if want else 0) and mj.shape == (ph, pw) and np.isfinite(mj).all() and mj.min() >= ld.DMIN * 0.999 and mj.max() <= 30.0 * 1.001, f"and the file gives a map in metres ({name})")

import shutil
shutil.rmtree(TMP, ignore_errors=True)
print("FAILED: " + "; ".join(FAILS) if FAILS else "lidar bins (network): all passed")
sys.exit(1 if FAILS else 0)
