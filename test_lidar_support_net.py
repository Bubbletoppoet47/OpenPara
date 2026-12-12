import faulthandler; faulthandler.dump_traceback_later(500, exit=True)
"""The network's second answer, "insufficient LiDAR support" (lidar_net.py, train_lidar_job.py, lidar_predict.py, trainer_core.lidar_predict).  Needs PyTorch.

What it checks: the extra layer is there only when asked for (so a network and a model file made before the answer existed are exactly what they were), both heads give both answers from one
pass, and the distances do not depend on the support layer; the loss against hand-worked numbers (half the supported cells and half the empty ones count, a cell that is not asked costs
nothing, no cell at all costs nothing); the dataset's answer key agrees with the cells that hold dots after the mirror and the shift of the picture; a short training run on made-up pictures
(dots only below the horizon) learns to leave the sky blank and the ground answered, with the distance error as good as without it; the scores at held-out dots (all, then none, left blank);
predict() blanks the cells below the threshold and not otherwise; the model file keeps the setting and an old file without it loads and answers as before; the program the heat-map viewer and
Model testing run writes the chances next to the map and the Trainer's helper turns them into a map with NaN; a whole job run (settings, log, header, result, switched off); the speed.
python test_lidar_support_net.py"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TR = os.path.join(HERE, "addons_src", "trainer")
sys.path[:0] = [TR, os.path.join(HERE, "addons_src", "annotator", "app")]
import numpy as np
import torch

import lidar_data as ld
import lidar_model as lm
import lidar_net as lnet
import train_lidar_job as tj
import trainer_core as tc

FAILS = []
TMP = tempfile.mkdtemp(prefix="opara_sup_")


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


torch.manual_seed(0)
x = torch.rand(2, 3, 32, 48)

print("--- the layer is there only when asked for")
for bins in (0, 16):
    plain = lnet.build("t", True, ld.DMIN, 30.0, bins)
    withs = lnet.build("t", True, ld.DMIN, 30.0, bins, True)
    ok(plain.sup is None and not plain.support and withs.sup is not None and withs.support, f"bins={bins}: the support layer exists only with support=True")
    ok(lnet.count_params(withs) == lnet.count_params(plain) + lnet.WIDTHS["t"] + 1, f"bins={bins}: it is one 1 x 1 layer: {lnet.WIDTHS['t']} weights and a bias")
    ok(not any(k.startswith("sup") for k in plain.state_dict()) and any(k.startswith("sup") for k in withs.state_dict()), f"bins={bins}: and only its weights are in the saved state")
    withs.load_state_dict({k: v for k, v in withs.state_dict().items()})
    plain.eval(); withs.eval()
    withs.load_state_dict(dict(plain.state_dict(), **{k: v for k, v in withs.state_dict().items() if k.startswith("sup")}))     # the same distance weights, plus a support layer
    with torch.no_grad():
        a, b = plain.depth(x), withs.depth(x)
        d, p = withs.answer(x)
        y, s = withs.heads(x)
    ok(torch.allclose(a, b) and torch.allclose(b, d), f"bins={bins}: the distances are the same with the support layer there or not")
    ok(p.shape == d.shape == (2, 32, 48) and float(p.min()) >= 0.0 and float(p.max()) <= 1.0 and s.shape == (2, 1, 32, 48), f"bins={bins}: the chance of support is a number from 0 to 1 for every cell, at the size of the map")
    pd, pp = plain.answer(x)
    ok(pp is None and torch.allclose(pd, a), f"bins={bins}: a network without it answers the distance and no chance")
    ok(plain.heads(x)[1] is None and y.shape[1] == max(1, bins), f"bins={bins}: heads() gives the distance scores and the support score (None without)")

print("--- the loss")
sc = torch.zeros(1, 4, 4)
lab = torch.full((1, 4, 4), -1, dtype=torch.int8)
ok(float(lnet.support_loss(sc, lab)) == 0.0, "no cell is asked: the loss is 0 (and it can still be called backward on)")
sc2 = torch.zeros(1, 4, 4, requires_grad=True)
lnet.support_loss(sc2, lab).backward()
lab[0, 0, 0] = 1
ok(abs(float(lnet.support_loss(sc, lab)) - np.log(2.0)) < 1e-6, "one supported cell, scored 0 (a half chance): the loss is ln 2")
lab[0, 1:, :] = 0
ok(abs(float(lnet.support_loss(sc, lab)) - np.log(2.0)) < 1e-6, "the same chance everywhere: still ln 2 however many cells of each kind")
sc3 = torch.zeros(1, 4, 4)
sc3[0, 0, 0] = 4.0                                   # the one supported cell is right (chance 0.982), the twelve empty cells are at a half
want = 0.5 * (np.log1p(np.exp(-4.0)) + np.log(2.0))
ok(abs(float(lnet.support_loss(sc3, lab)) - want) < 1e-6, "the supported cells and the empty cells count half each: one right cell and twelve cells at a half give the mean of their two losses")
sc4 = torch.zeros(1, 4, 4)
sc4[0, 1:, :] = -4.0                                 # the empty cells are right, the one supported cell is at a half
want = 0.5 * (np.log(2.0) + np.log1p(np.exp(-4.0)))
ok(abs(float(lnet.support_loss(sc4, lab)) - want) < 1e-6, "and the twelve empty cells do not outweigh the one supported cell")
lab2 = torch.full((1, 4, 4), -1, dtype=torch.int8)
lab2[0, 0, :] = 0
ok(abs(float(lnet.support_loss(sc, lab2)) - np.log(2.0)) < 1e-6, "only one kind of cell asked: the mean of that kind")
ok(abs(float(lnet.support_loss(torch.full((1, 4, 4), 30.0), lab2)) - 30.0) < 1e-3, "a sure wrong answer is expensive (a score of 30 for an empty cell costs 30, with no overflow)")

print("--- the dataset's answer key")
folder = os.path.join(TMP, "job")
job = tj.make_selftest_job(folder, frames=24, size="n", epochs=3)
fr = json.load(open(os.path.join(folder, "lidar", "frames.json"), encoding="utf-8"))
rows_t, rows_v = fr["train"], fr["val"]
pw, ph = 64, 48
sup = ld.clean_support({"r1": 1, "r2": 4})
ds0 = lnet.Frames(rows_t, pw, ph, 30.0, False)
ds1 = lnet.Frames(rows_t, pw, ph, 30.0, False, None, None, 0, sup)
ok(len(ds0[0]) == 5 and len(ds1[0]) == 6, "without support the dataset gives the five things it always gave, with it a sixth")
item = ds1[0]
ok(item[5].dtype == torch.int8 and item[5].shape == (ph, pw) and set(item[5].unique().tolist()) <= {-1, 0, 1}, "the answer key is (h, w) int8 with 1, 0 and -1")
ok(bool((item[5].numpy() == ld.support_labels(item[2].numpy(), 1, 4)).all()), "and it is the key of the cells that hold dots")
ok(all(bool((ds1[i][5].numpy() == ld.support_labels(ds1[i][2].numpy(), 1, 4)).all()) for i in range(len(rows_t))), "for every picture")
tr = lnet.Frames(rows_t, pw, ph, 30.0, True, None, None, 0, sup)
agree = True
for _ in range(3):
    for i in range(len(rows_t)):
        it = tr[i]
        agree &= bool((it[5].numpy() == ld.support_labels(it[2].numpy(), 1, 4)).all())
ok(agree, "mirrored or not, the key always agrees with the dots the network is given")
import lidar_distort as lx
NEUTRAL = {"brightness": (1.0, 1.0), "contrast": (1.0, 1.0), "saturation": (1.0, 1.0), "blur_radius": (0.0, 0.0), "blur_chance": 0.0, "noise_sigma": (0.0, 0.0), "jpeg_quality": (100, 100)}
dis = {"share": 1.0, "ranges": NEUTRAL, "haze": (0.0, 0.0), "shift": (0.15, 0.15)}
trs = lnet.Frames(rows_t, pw, ph, 30.0, True, None, dis, 3, sup)
agree = True
for i in range(len(rows_t)):
    it = trs[i]
    agree &= bool((it[5].numpy() == ld.support_labels(it[2].numpy(), 1, 4)).all())
ok(agree, "and after the Trainer's distortions (a shift of the picture with its dots)")
top = ds1[0][5].numpy()[:10]
ok(bool((top == 0).all()), "the made-up pictures have no dots above the horizon: the top rows are all empty")
bottom = ds1[0][5].numpy()[-12:]
ok(int((bottom == 1).sum()) > bottom.size // 2, "and below it most cells are next to a dot")

print("--- a training run learns where it cannot tell")
cfg_sup = ld.clean_support({"r1": 1, "r2": 4, "threshold": 0.5})
cfg = {"size": "n", "width": pw, "height": ph, "range_m": 30.0, "epochs": 25, "batch": 4, "lr": 3e-3, "seed": 0, "workers": 0, "head": ld.clean_head("bins"), "support": cfg_sup}
logs = []
t0 = time.time()
res = lnet.train(rows_t, rows_v, cfg, log=logs.append)
secs_on = time.time() - t0
last = res["history"][-1]
ok(res["support"] == cfg_sup, "train() hands back the setting it trained with")
ok(last["val_empty_blanked"] > 0.9 and last["val_supported_blanked"] < 0.1 and last["val_blanked"] < 0.1, f"after {len(res['history'])} epochs the sky is blank ({100 * last['val_empty_blanked']:.0f} % of empty cells) and the ground is not "
   f"({100 * last['val_supported_blanked']:.0f} % of supported cells, {100 * last['val_blanked']:.0f} % of dots)")
ok(any("blank:" in l for l in logs) and any("insufficient LiDAR support" in l for l in logs), "the log says it, and the epoch lines say how much was blank")
cfg_off = dict(cfg, support=None)
t0 = time.time()
res_off = lnet.train(rows_t, rows_v, cfg_off, log=lambda s: None)
secs_off = time.time() - t0
lo = res_off["history"][-1]
ok("val_blanked" not in lo and res_off["support"] is None and not any(k.startswith("sup") for k in res_off["state"]), "switched off: no blank scores, no support layer in the state")
ok(last["val_median_rel"] < 0.05 and lo["val_median_rel"] < 0.05, f"the distance error is small with it ({100 * last['val_median_rel']:.1f} %) and without it ({100 * lo['val_median_rel']:.1f} %)")
ok(abs(last["val_median_rel"] - lo["val_median_rel"]) < 0.02, "and the same within the noise of two runs")
ok(secs_on < 1.6 * secs_off + 2.0, f"the extra answer costs little time: {secs_on:.1f} s with, {secs_off:.1f} s without, for 25 epochs")

print("--- the scores at held-out dots")
net = lnet.from_state("n", 30.0, res["state"], head=res["head"], support=res["support"])
dev = next(net.parameters()).device
sc_all, _sh = lnet.evaluate(net, rows_v, pw, ph, 30.0, dev, support=cfg_sup)
s = sc_all["support"]
ok(s["dots"] == sc_all["n"] and s["blanked_share"] < 0.1 and s["empty_blanked_share"] > 0.9 and s["supported_blanked_share"] < 0.1 and s["threshold"] == 0.5, f"evaluate() gives the support scores: {100 * s['blanked_share']:.1f} % of dots blank")
ok(abs(s["all"]["median_rel"] - sc_all["median_rel"]) < 1e-12, "the 'all dots' error in them is the run's own score")
sc_plain, _ = lnet.evaluate(net, rows_v, pw, ph, 30.0, dev)
ok("support" not in sc_plain and sc_plain["median_rel"] == sc_all["median_rel"] and sc_plain["n"] == sc_all["n"], "without a setting there are no support scores, and the distance score does not change")
with torch.no_grad():
    for bias, name in ((-30.0, "blank everywhere"), (30.0, "answered everywhere")):
        net.sup.bias.fill_(bias)
        s2 = lnet.evaluate(net, rows_v, pw, ph, 30.0, dev, support=cfg_sup)[0]["support"]
        if bias < 0:
            ok(s2["blanked_share"] == 1.0 and s2["empty_blanked_share"] == 1.0 and s2["supported_blanked_share"] == 1.0 and s2["kept"]["n"] == 0, f"{name}: every dot, every empty and every supported cell is blank, and nothing was answered")
        else:
            ok(s2["blanked_share"] == 0.0 and s2["empty_blanked_share"] == 0.0 and s2["supported_blanked_share"] == 0.0 and s2["kept"]["n"] == s2["all"]["n"], f"{name}: nothing is blank, and every dot was answered")
net.load_state_dict(res["state"])

print("--- predict")
pic = rows_v[0]["image"]
hdr = {"input": [pw, ph], "support": cfg_sup}
d0 = lnet.predict(net, hdr, pic)
db_ = lnet.predict(net, hdr, pic, blank=True)
dd, pp = lnet.predict_both(net, hdr, pic)
ok(np.isfinite(d0).all() and np.array_equal(d0, dd) and pp.shape == d0.shape, "predict() with no blanking still gives a distance in every cell, as it always did")
blank = pp < 0.5
ok(np.isnan(db_[blank]).all() and np.array_equal(db_[~blank], d0[~blank]) and blank.any() and (~blank).any(), f"blank=True: NaN in exactly the cells below the threshold ({blank.mean() * 100:.0f} % of the picture), the guess untouched elsewhere")
hdr_hi = {"input": [pw, ph], "support": {"r1": 1, "r2": 4, "threshold": 0.95}}
ok(int(np.isnan(lnet.predict(net, hdr_hi, pic, blank=True)).sum()) >= int(blank.sum()), "a higher threshold in the file's header blanks at least as many")
ok(lnet.threshold_of({"support": {"threshold": 0.7}}) == 0.7 and lnet.threshold_of({}) == ld.SUPPORT_THRESHOLD and lnet.threshold_of(None) == ld.SUPPORT_THRESHOLD, "the threshold is the file's, or the default")
plain_net = lnet.from_state("n", 30.0, res_off["state"], head=res_off["head"])
ok(np.isfinite(lnet.predict(plain_net, {"input": [pw, ph]}, pic, blank=True)).all() and lnet.predict_both(plain_net, {"input": [pw, ph]}, pic)[1] is None, "a network without the answer has no blank cells, with or without blank=True")

print("--- the model file")
path = lm.write(os.path.join(TMP, "with.oplm"), lm.make_header("n", (pw, ph), (pw, ph), 30.0, ld.DMIN, params=res["params"], head=res["head"], support=res["support"]), lnet.state_bytes(res["state"]))
h = lm.read_header(path)
ok(h["support"] == cfg_sup and "insufficient LiDAR support" in lm.describe(h), f"the header keeps the setting and describe() says it: {lm.describe(h)}")
m2, h2 = lnet.load(path, torch.device("cpu"))
ok(m2.support and np.array_equal(lnet.predict(m2, h2, pic, blank=True), lnet.predict(net.cpu(), hdr, pic, blank=True), equal_nan=True), "a file is read back as a network with the support answer, giving the same blank map")
path_old = lm.write(os.path.join(TMP, "old.oplm"), lm.make_header("n", (pw, ph), (pw, ph), 30.0, ld.DMIN, params=res_off["params"], head=res_off["head"]), lnet.state_bytes(res_off["state"]))
ho = lm.read_header(path_old)
ok(ho["support"] is None and "insufficient" not in lm.describe(ho), "a file made without it says none")
m3, _h3 = lnet.load(path_old, torch.device("cpu"))
ok(not m3.support and np.isfinite(lnet.predict(m3, ho, pic, blank=True)).all(), "and loads, as before, as a network that answers everywhere")
import zipfile
legacy = os.path.join(TMP, "legacy.oplm")
with zipfile.ZipFile(path_old) as zi, zipfile.ZipFile(legacy, "w") as zo:                   # a header written before the key existed: no "support" at all
    hd = json.loads(zi.read(lm.HEADER))
    hd.pop("support", None)
    zo.writestr(lm.HEADER, json.dumps(hd))
    zo.writestr(lm.WEIGHTS, zi.read(lm.WEIGHTS))
hl = lm.read_header(legacy)
ok(hl is not None and hl["support"] is None and lnet.load(legacy, torch.device("cpu"))[0].support is False, "a header with no 'support' key at all (every file made before) is read, and loads as no support")

print("--- the program the viewer and Model testing run")
out = os.path.join(TMP, "out")
r = subprocess.run([sys.executable, os.path.join(TR, "lidar_predict.py"), path, out, pic, rows_v[1]["image"]], capture_output=True, text=True, timeout=300)
lines = [json.loads(ln) for ln in r.stdout.splitlines() if ln.startswith("{")]
ok(r.returncode == 0 and len(lines) == 2 and all(d.get("support") and d["threshold"] == 0.5 for d in lines), f"it prints the support file and the threshold next to the map ({len(lines)} lines)")
sp = np.load(lines[0]["support"])
mp = np.load(lines[0]["map"])
ok(sp.dtype == np.float16 and sp.shape == mp.shape and float(sp.min()) >= 0 and float(sp.max()) <= 1 and np.isfinite(mp).all(), "the support file is float16 chances from 0 to 1 at the map's size; the map in metres is as ever")
ok(os.path.basename(lines[0]["map"]) == "0.npy" and os.path.basename(lines[0]["support"]) == "0_support.npy", "named after the picture's number, so Model testing finds the map by its number")
r2 = subprocess.run([sys.executable, os.path.join(TR, "lidar_predict.py"), path_old, os.path.join(TMP, "out2"), pic], capture_output=True, text=True, timeout=300)
l2 = [json.loads(ln) for ln in r2.stdout.splitlines() if ln.startswith("{")]
ok(r2.returncode == 0 and len(l2) == 1 and "support" not in l2[0] and not any(f.endswith("_support.npy") for f in os.listdir(os.path.join(TMP, "out2"))), "a file without the answer: the line and the folder are as they were")
m_blank, why = tc.lidar_predict(sys.executable, path, pic)
ok(m_blank is not None and why == "" and np.isnan(m_blank).any() and np.isfinite(m_blank).any(), f"the Trainer's helper gives a map with NaN where the network cannot tell ({100 * float(np.isnan(m_blank).mean()):.0f} % of it)")
m_all, _ = tc.lidar_predict(sys.executable, path_old, pic)
ok(m_all is not None and np.isfinite(m_all).all(), "and a map with no NaN for a file without the answer")
b = tc.blank_by_support(np.full((2, 2), 5.0), np.array([[0.9, 0.1], [0.5, 0.49]]), 0.5)
ok(int(np.isnan(b).sum()) == 2 and b[0, 0] == 5.0 and b[1, 0] == 5.0, "blank_by_support: at the threshold is answered, below it is blank")

print("--- a whole job")
job["params"]["workers"] = 0
job["epochs"] = 6
job["raw_dots"] = False
said = []
code = tj.run(job, say=said.append)
resj = json.load(open(os.path.join(folder, "result.json"), encoding="utf-8"))
hh = lm.read_header(resj["saved"][0])
ok(code == 0 and resj["ok"] and hh["support"] and set(hh["support"]) == {"r1", "r2", "threshold"} and hh["support"]["r2"] >= 3, f"the job's model file says what it was trained with: {hh['support']}")
ok(hh["trained"]["support_calibration"]["labelled"] and hh["trained"]["support_scores"]["dots"] > 0 and resj["support"]["dots"] > 0 and resj["support_cfg"] == hh["support"], "the file and result.json keep how the radii were set and the scores")
txt = "\n".join(said)
ok("radii" in txt and "insufficient LiDAR support" in txt and "held-out dots fall in blank cells" in txt, "the log names it, says how the radii were set, and gives the blank scores")
ok("blank:" in "\n".join(l for l in open(os.path.join(folder, "log.txt"), encoding="utf-8").read().splitlines()) if os.path.exists(os.path.join(folder, "log.txt")) else True, "(the epoch lines carry the blank shares)")
diag = open(os.path.join(folder, "diagnostic.txt"), encoding="utf-8").read()
ok("insufficient LiDAR support" in diag, "and so does the diagnostic report")
job2 = tj.make_selftest_job(os.path.join(TMP, "job2"), frames=16, size="k", epochs=2)
job2["params"]["support"] = False
said2 = []
code2 = tj.run(job2, say=said2.append)
res2 = json.load(open(os.path.join(TMP, "job2", "result.json"), encoding="utf-8"))
h2_ = lm.read_header(res2["saved"][0])
ok(code2 == 0 and h2_["support"] is None and res2.get("support") is None and any("does not say" in l for l in said2), "switched off in the job's settings: no support in the file, no scores, and the log says the network answers a distance everywhere")
ok(tj.DEFAULTS["support"] is True and tc.LIDAR_DEFAULTS["support"] is True, "a new run says it unless told not to")

shutil.rmtree(TMP, ignore_errors=True)
print("\n" + ("ALL OK" if not FAILS else f"{len(FAILS)} FAILED:\n  " + "\n  ".join(FAILS)))
sys.exit(1 if FAILS else 0)
