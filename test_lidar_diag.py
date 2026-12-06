import faulthandler; faulthandler.dump_traceback_later(290, exit=True)
"""The LiDAR network's diagnostic report (TRN-14): lidar_diag (the text, NumPy only), lidar_net.collect_dots (the dots and the network's answers there) and the job step that writes it.

What it checks, with numbers worked out by hand:
  * the helpers: the stats of a set of dots (median, mean, percentiles, within 10 / 20, bias, share too far), distances and answers held between 0.3 m and the range, dots that cannot be scored left
    out, the scale fix (one factor per group; per frame, per recording, whole set), the right-for-every-cell floor (the lower median of the cell's own dots, cells of different frames apart),
    the rule that answers with the typical distance of a picture row, the learning-rate share
  * the report: every section there, the key numbers equal to a recomputation, the recordings table with its scale fix, the alignment probe naming the best offset (a tie goes to the dot's own cell),
    the epoch table thinned to the first, last and best epochs, a section that fails saying so while the others are still written, no held-out dots, nothing about folders on the computer
  * collect_dots (PyTorch): the same dots and the same median error as evaluate(), the trust levels of lidar_data.dot_levels, a frame with too many dots thinned evenly (the levels read before the thinning),
    the alignment table read from the map at the right cells (a stand-in network whose answer is its column number)
  * the job: diagnostic.txt in the run folder, the same text in the model file's header, the log line; a diagnostic that fails never fails the run and leaves no key in the file.
python test_lidar_diag.py"""
import json
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
TR = os.path.join(ADD, "trainer")
sys.path.insert(0, TR)
import numpy as np

import lidar_data as ld
import lidar_diag as dg

TMP = tempfile.mkdtemp()
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def near(a, b, tol=1e-9):
    return a is not None and b is not None and abs(a - b) <= tol


def fake(frame, true, pred, cell=None, fu=None, fv=None, level=None, shifts=(), shift_rel=None, capped=0):
    """What collect_dots gives, made by hand."""
    n = len(true)
    return {"frame": np.asarray(frame, np.int32), "cell": np.asarray(cell if cell is not None else np.arange(n), np.int32), "fu": np.asarray(fu if fu is not None else np.full(n, 0.5), np.float32),
            "fv": np.asarray(fv if fv is not None else np.full(n, 0.5), np.float32), "true": np.asarray(true, np.float32), "pred": np.asarray(pred, np.float32),
            "level": np.asarray(level if level is not None else np.full(n, 1), np.int8), "capped": capped, "shifts": tuple(shifts),
            "shift_rel": np.zeros((0, len(shifts) ** 2), np.float32) if shift_rel is None else np.asarray(shift_rel, np.float32), "shift_frame": np.zeros(0, np.int32)}


# ---------------------------------------------------------------- the helpers
d = dg.prep(fake([0, 0, 0, 0], [1, 2, 4, 8], [1.05, 1.7, 4, 12]), 30.0)
s = dg.stats(d["rel"], d["sgn"])
ok(s["n"] == 4 and near(s["median"], 0.1, 1e-6) and near(s["mean"], 0.175, 1e-6), f"four dots (truth 1, 2, 4, 8; answers 1.05, 1.7, 4, 12): errors 5, 15, 0 and 50 %, median 0.1 and mean 0.175: {s['median']:.4f}, {s['mean']:.4f}")
ok(near(s["p75"], 0.2375, 1e-6) and near(s["p90"], 0.395, 1e-6), f"their 75th and 90th percentiles are 0.2375 and 0.395: {s['p75']:.4f}, {s['p90']:.4f}")
ok(near(s["w10"], 0.5) and near(s["w20"], 0.75) and near(s["bias"], 0.025, 1e-6) and near(s["far"], 0.5), f"two of four within 10 %, three within 20 %, bias 0.025 (the middle of -0.15 and 0), half of the answers too far: {s}")
ok(dg.stats(np.zeros(0))["n"] == 0, "no dots: a set of nothing, not a division by zero")

d = dg.prep(fake([0] * 5, [0.1, 50.0, 0.0, np.nan, 4.0], [0.3, 30.0, 2.0, 2.0, np.inf]), 30.0)
ok(d is not None and len(d["tc"]) == 2 and near(d["rel"][0], 0.0, 1e-6) and near(d["rel"][1], 0.0, 1e-6), "a truth under 0.3 m and an answer or truth beyond the range are held there (error 0); a truth of 0, a missing truth and an answer that is not a number are left out")
ok(dg.prep(fake([0], [0.0], [1.0]), 30.0) is None and dg.prep(None, 30.0) is None and dg.prep(fake([], [], []), 30.0) is None, "nothing that can be scored: None")

# the scale fix: frame 0 is answered 1.2 times too far, frame 1 0.8 times (truth 2, 4, 8 in each)
t3 = [2, 4, 8, 2, 4, 8]
d = dg.prep(fake([0, 0, 0, 1, 1, 1], t3, [x * 1.2 for x in t3[:3]] + [x * 0.8 for x in t3[3:]]), 30.0)
per_frame = dg.scale_fixed_error(d, d["frame"], 30.0)
ok(float(per_frame.max()) < 1e-6, f"one scale fix per frame takes the error to nothing: {per_frame.max():.2e}")
whole = dg.scale_fixed_error(d, np.zeros(6, np.int64), 30.0)
f = math.sqrt(0.96)
want = (abs(1.2 / f - 1) + abs(1 - 0.8 / f)) / 2
ok(near(float(np.median(whole)), want, 1e-6), f"one scale fix for the whole set leaves the two frames on either side of it (median {want:.4f}): {np.median(whole):.4f}")

# the floor: cell 5 of frame 0 holds 2, 4, 6 (answer 4), cell 6 of frame 0 holds 10, cell 5 of frame 1 holds 2, 4 (answer 2, the lower median)
d = dg.prep(fake([0, 0, 0, 0, 1, 1], [2, 4, 6, 10, 2, 4], [1] * 6, cell=[5, 5, 5, 6, 5, 5]), 30.0)
fl = np.sort(dg.cell_floor_error(d))
ok(np.allclose(fl, [0, 0, 0, 1 / 3, 0.5, 1.0]), f"the floor of a cell answered by the lower median of its own dots (cells of different frames apart): {np.round(fl, 4).tolist()}")
ok(near(float(np.median(fl)), 1 / 6, 1e-9), "and its median is one sixth")

# the row rule: rows 0 to 10 % of the training dots are 4 m, rows 50 to 60 % are 10 m
fit = dg.prep(fake([0] * 6, [4, 4, 4, 10, 10, 10], [1] * 6, fv=[0.05] * 3 + [0.55] * 3), 30.0)
app_ = dg.prep(fake([0] * 3, [5, 8, math.sqrt(40)], [1] * 3, fv=[0.02, 0.51, 0.95]), 30.0)
re_ = dg.fitted_rule_error(fit, app_, 10, "fv")
ok(np.allclose(re_, [0.2, 0.25, 0.0], atol=1e-6), f"a rule that answers with the typical distance of the row (a band with no training dots gets the overall typical distance): {np.round(re_, 4).tolist()}")

ok(dg.per_frame_cap(397) == 3000000 // 397 and dg.per_frame_cap(10) == dg.DOT_CAP and dg.per_frame_cap(10 ** 6) == dg.DOT_FLOOR and dg.per_frame_cap(0) == dg.DOT_CAP and dg.per_frame_cap(100, budget=500000) == 5000,
   f"the dots read from each frame: the budget shared (397 frames: {dg.per_frame_cap(397)}), never more than {dg.DOT_CAP:,}, never under {dg.DOT_FLOOR:,}, and no frames is not a division by zero")
ok(near(dg.lr_fraction(0.0), 0.04) and near(dg.lr_fraction(ld.ONECYCLE_PCT), 1.0) and dg.lr_fraction(1.0) < 1e-5 and 0.0 < dg.lr_fraction(0.5) < 1.0, "the learning rate starts at a twenty-fifth of its peak, is at the peak at 15 % and is nearly nothing at the end")

# ---------------------------------------------------------------- the report
rng = np.random.default_rng(3)


def made_up(n_frames, per, scales, noise=0.05, rowbump=None, level=True):
    fr, cell, fu, fv, tr, pr, lv = [], [], [], [], [], [], []
    for f in range(n_frames):
        v, u = rng.random(per), rng.random(per)
        t = np.clip(30 * (1 - v) ** 2 + 0.5, 0.3, 40)
        p = t * scales[f % len(scales)] * np.exp(rng.normal(0, noise, per))
        if rowbump:
            p = np.where((v > rowbump[0]) & (v < rowbump[1]), p * 1.5, p)
        fr.append(np.full(per, f)); cell.append((np.floor(v * 30) * 40 + np.floor(u * 40)).astype(int)); fu.append(u); fv.append(v); tr.append(t); pr.append(p)
        lv.append(rng.integers(0, 3, per) if level else np.full(per, -1))
    cat = np.concatenate
    return fake(cat(fr), cat(tr), cat(pr), cell=cat(cell), fu=cat(fu), fv=cat(fv), level=cat(lv))


held = made_up(6, 800, [1.2, 0.8], rowbump=(0.30, 0.40))
train = made_up(4, 800, [1.0], noise=0.02)
hist = [{"epoch": e, "loss": 3.0 - e * 0.01, "val_median_rel": 0.2 - e * 0.001, "val_within_20": 0.5, "train_median_rel": 0.2 - e * 0.002, "train_within_20": 0.6} for e in range(1, 101)]
info = {"generated": "2026-12-06 01:00", "settings": [("network", "Tiny (t), 312,168 parameters"), ("seed", 0)], "history": hist, "epochs": 120, "best_epoch": 100, "range_m": 30.0, "held": held,
        "train": train, "held_frames": [{"id": f"h{k}", "session": "rec_a" if k % 2 == 0 else "rec_b"} for k in range(6)],
        "train_frames": [{"id": f"t{k}", "session": "rec_a"} for k in range(4)], "extra": [("the baseline", ["nearest dot: 6.7 %"]), ("empty one", [])]}
txt = dg.build_report(info)
for title in ("key numbers", "epochs", "overall", "error by labelled distance", "what other answers would score", "how much of the error is scale", "recording by recording (held-out)",
              "where in the picture", "alignment probe (held-out)", "trust levels", "worst frames (held-out)", "the baseline"):
    ok(f"== {title} ==" in txt, f"the report has its section {title!r}")
ok("== empty one ==" not in txt and "nearest dot: 6.7 %" in txt, "extra lines from the job are in, an extra section with no lines is not")
ok(f"{'network:':<26}Tiny (t), 312,168 parameters" in txt and "made 2026-12-06 01:00" in txt, "the settings the job gave and the time are at the top")
H = dg.prep(held, 30.0)
want_med = float(np.median(H["rel"]))
ok(f"held-out median error {100 * want_med:.1f} %" in txt, f"the key numbers say the held-out median error recomputed here: {100 * want_med:.1f} %")
ok(f"training frames {100 * float(np.median(dg.prep(train, 30.0)['rel'])):.1f} %" in txt, "and the training frames' median error")
rec = txt.split("== recording by recording (held-out) ==")[1].split("==")[0]
ok("rec_a" in rec and "rec_b" in rec and "2 held-out recordings" in rec, f"both held-out recordings are listed: {rec.strip().splitlines()[0]}")
lines = {l.split()[0]: l for l in rec.splitlines() if l.strip().startswith(("rec_a", "rec_b"))}
ok(lines["rec_a"].rstrip().endswith("%") and float(lines["rec_a"].split()[-2]) < 8.0 and float(lines["rec_b"].split()[-2]) < 8.0, f"after its own scale fix a recording's error is the noise that is left (frames within a recording share a scale here): {lines}")
scale = txt.split("== how much of the error is scale ==")[1].split("==")[0]
ok("one scale fix per frame" in scale and "one scale fix per recording" in scale and "one scale fix for the whole set" in scale, "the scale section has its three fixes")
ok(float(np.median(dg.scale_fixed_error(H, H["frame"], 30.0))) < want_med / 2, "a scale fix per frame takes more than half of this made-up error away (it is mostly scale)")
rows = txt.split("by picture row")[1].split("by picture column")[0]
worst_band = [l for l in rows.splitlines() if " 30 -  40 %" in l]
ok(worst_band and float(worst_band[0].split("%")[2].split()[0]) > 20.0, f"the row band with a bump (30 to 40 %) is the one with the largest error: {worst_band[:1]}")
ok("the picture row band with the largest error: 30 - 40 % of the height" in txt, "and the key numbers name it")
ep = txt.split("== epochs ==")[1].split("==")[0]
ep_rows = [l for l in ep.splitlines() if l.strip()[:1].isdigit()]
ok(len(ep_rows) <= dg.EPOCH_ROWS + 2 and any(l.split()[0] == "100" and "<- best" in l for l in ep_rows) and any(l.split()[0] == "1" for l in ep_rows) and "one epoch in" in ep, f"100 epochs are thinned to {len(ep_rows)} rows with the first, the last and the best: {ep.splitlines()[-6:]}")
ok("epochs run 100 of 120" in ep and "gap (held-out minus training): first" in ep, "the epochs section says how many epochs ran of how many")
for hist_small in ([], [{"epoch": 1}]):
    t2 = dg.build_report(dict(info, history=hist_small))
    ok("== epochs ==" in t2 and "== worst frames" in t2, f"a history of {len(hist_small)} epochs (or one with no scores) does not stop the report")
ok(txt.count("\n") < 400, f"the report is {txt.count(chr(10))} lines: short enough to paste")
ok(TMP not in txt and ":\\" not in txt and "/tmp" not in txt and "/home" not in txt, "the report names no folder on the computer")

# the alignment probe: the map read one cell below the dot gives the lowest error
sh = (-1, 0, 1)
tab = np.full((50, 9), 0.2)
tab[:, 2 * 3 + 1] = 0.05
al = dg.build_report(dict(info, held=dict(held, shifts=sh, shift_rel=tab)))
ok("the lowest is 5.0 % at +1 down and +0 right (15.0 points better)" in al and "alignment probe: the lowest error is +1 down and +0 right, 15.0 points better" in al, "the alignment probe names the best offset and how many points it is better")
al0 = dg.build_report(dict(info, held=dict(held, shifts=sh, shift_rel=np.full((50, 9), 0.2))))
ok("(the same place)" in al0, "when every offset is as good as the dot's own cell, the answer is the dot's own cell")
ok("the alignment probe was not run" in dg.build_report(dict(info, held=dict(held, shifts=(), shift_rel=np.zeros((0, 0))))), "with no table the section says the probe was not run")

# a section that fails says so; the others are still written
real = dg.sec_trust
dg.sec_trust = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
bad = dg.build_report(info)
dg.sec_trust = real
ok("(this section could not be made: RuntimeError: boom)" in bad and "== worst frames (held-out) ==" in bad and "== key numbers ==" in bad, "a section that raises says so in its place, and the sections after it are still there")
none = dg.build_report(dict(info, held=None))
ok("no held-out dots" in none and "== epochs ==" not in none, "no held-out dots: the report says so and stops after the settings")
off = dg.build_report(dict(info, held=made_up(3, 300, [1.0], level=False)))
ok("trust levels are not available" in off, "with the weights off (no trust levels) that section says so")
nof = dg.build_report(dict(info, train=None, train_frames=[]))
ok("== overall ==" in nof and "training frames" not in nof.split("== overall ==")[1].split("==")[0], "without training dots the report is made without the training columns")

# ---------------------------------------------------------------- PyTorch: collect_dots and the job
try:
    import torch
except ImportError:
    print("PyTorch is not installed in this Python: collect_dots and the job step were not run (the report above is all that was tested)")
    print("FAILED: " + "; ".join(FAILS) if FAILS else "lidar diagnostic (report only, no PyTorch): all passed")
    shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(1 if FAILS else 0)

import lidar_model as lm
import lidar_net as lnet
import train_lidar_job as tj

folder = os.path.join(TMP, "data")
job = tj.make_selftest_job(folder, frames=20, size="k", epochs=1)
frames = json.load(open(os.path.join(folder, "lidar", "frames.json"), encoding="utf-8"))
vrows, trows = frames["val"], frames["train"]
PW, PH, RM = 64, 48, 30.0
dev = torch.device("cpu")
torch.manual_seed(0)
net = lnet.build("k", True, ld.DMIN, RM, 64).eval()
cal = ld.calibrate_weights([tj.frame_of(r) for r in trows], PW, PH, RM, workers=1)

class Column(torch.nn.Module):
    """A stand-in network whose answer at a cell is its column number plus one (metres): what a read at an offset must give is known."""
    def forward(self, x):
        return x

    def depth(self, x):
        b, _c, h, w = x.shape
        return (torch.arange(w, dtype=torch.float32)[None, None, :] + 1.0).expand(b, h, w).contiguous()


sc, _sh = lnet.evaluate(net, vrows, PW, PH, RM, dev, batch=4, seed=0, cal=cal)
c = lnet.collect_dots(net, vrows, PW, PH, RM, dev, batch=4, cal=cal)
dd = dg.prep(c, RM)
ok(len(c["true"]) == sc["n"] == len(dd["rel"]), f"collect_dots reads the same dots as evaluate: {len(c['true'])} and {sc['n']}")
ok(abs(float(np.median(dd["rel"])) - sc["median_rel"]) < 5e-3, f"and, for the network, the same median error to within what a second pass through it can change (the median of a spread of chances can jump a range when a cell sits on one half): {np.median(dd['rel']):.6f} and {sc['median_rel']:.6f}")
sc_s, _ = lnet.evaluate(Column(), vrows, PW, PH, RM, dev, batch=4, seed=0, cal=cal)
c_s = lnet.collect_dots(Column(), vrows, PW, PH, RM, dev, batch=4, cal=cal)
d_s = dg.prep(c_s, RM)
ok(len(c_s["true"]) == sc_s["n"] and abs(float(np.median(d_s["rel"])) - sc_s["median_rel"]) < 1e-6,
   f"with a stand-in network that answers the same every time, the median error is the same as evaluate's to 1e-6: {np.median(d_s['rel']):.6f} and {sc_s['median_rel']:.6f}")
ok(abs(float(np.mean(np.abs(d_s["pc"] - d_s["tc"]))) - sc_s["mae_m"]) < 1e-4 and abs(float((d_s["rel"] <= 0.2 + 1e-9).mean()) - sc_s["within_20"]) < 1e-3,
   "and so are the mean error in metres and the share within 20 %")
by = {t["name"]: t["n"] for t in sc["by_trust"]}
ok({n: int((c["level"] == k).sum()) for k, n in enumerate(ld.TRUST_NAMES)} == by, f"the trust level of every dot gives evaluate's dots by trust: {by}")
ok(set(np.unique(c["frame"])) == set(range(len(vrows))) and (c["fu"] > 0).all() and (c["fu"] < 1).all() and (c["fv"] > 0).all() and (c["fv"] < 1).all(), "every frame is there, and the places in the picture are inside it")
ok(c["capped"] == 0 and c["shift_rel"].shape == (0, 0) and len(c["shift_frame"]) == 0, "with no offsets asked for there is no table")

# a frame with too many dots is thinned evenly; the levels were read before that
cap = lnet.collect_dots(net, vrows, PW, PH, RM, dev, batch=4, cal=cal, per_frame_cap=50)
ok(cap["capped"] == len(vrows) and all((cap["frame"] == k).sum() == 50 for k in range(len(vrows))), f"a cap of 50 dots a frame thins every frame to 50 and says {cap['capped']} were thinned")
dw, dh, u, v, z = lnet._read_dots(vrows[0])
keep = np.unique(np.linspace(0, len(z) - 1, 50).round().astype(np.int64))
lv_all = ld.dot_levels(u, v, z, dw, dh, PW, PH, RM, cal)
first = cap["frame"] == 0
ok(np.allclose(cap["true"][first], z[keep]) and (cap["level"][first] == lv_all[keep]).all(), "the dots kept are evenly spaced ones and their levels are those of the whole frame's cells")


stub = Column()
sh = (-2, 0, 2)
al = lnet.collect_dots(stub, vrows[:3], PW, PH, RM, dev, batch=3, shifts=sh, shift_dots=10 ** 6, seed=0)
exp_rel, exp_pred = [], []
for r in vrows[:3]:
    dw, dh, u, v, z = lnet._read_dots(r)
    cu, cv = ld.cell_of(u, v, dw, dh, PW, PH)
    tc_ = np.clip(z.astype(np.float64), ld.DMIN, RM)
    exp_pred.append(cu + 1.0)
    exp_rel.append(np.stack([np.abs(np.clip(np.clip(cu + dx, 0, PW - 1) + 1.0, ld.DMIN, RM) - tc_) / tc_ for _dy in sh for dx in sh], 1))
ok(np.allclose(al["pred"], np.concatenate(exp_pred)), "the stand-in network's answer at each dot is its column number plus one (not held to the range: the table's reads are)")
ok(al["shift_rel"].shape == (len(al["true"]), 9) and np.allclose(al["shift_rel"], np.concatenate(exp_rel), atol=1e-5), "the offset table holds the error of the map read 2 cells left or right (rows up or down change nothing for this network) at every dot, dy major")
ok(np.array_equal(al["shift_frame"], al["frame"]), "with every dot asked for the table's frames are the dots' frames")
part = lnet.collect_dots(stub, vrows[:3], PW, PH, RM, dev, batch=3, shifts=sh, shift_dots=20, seed=0)
ok(len(part["shift_rel"]) == 60 and (np.bincount(part["shift_frame"]) == 20).all(), "at most 20 dots a frame are read at the offsets when that is asked: 60 for 3 frames")
zero = lnet.collect_dots(net, vrows, PW, PH, RM, dev, batch=4, shifts=(0,), shift_dots=10 ** 6)
ok(np.allclose(zero["shift_rel"][:, 0], dg.prep(zero, RM)["rel"], atol=1e-5), "the table's own-cell column is the dot's error, as scored")

# ---------------------------------------------------------------- the job
said = []
code = tj.run(job, say=said.append)
res = json.load(open(os.path.join(folder, "result.json"), encoding="utf-8"))
diag_file = os.path.join(folder, "diagnostic.txt")
text = open(diag_file, encoding="utf-8").read() if os.path.isfile(diag_file) else ""
hh = lm.read_header(res["saved"][0])
ok(code == 0 and res["ok"] and text.startswith("LiDAR network diagnostic") and "== key numbers ==" in text, f"the job writes diagnostic.txt ({len(text.splitlines())} lines) and succeeds")
ok(hh["trained"].get("diagnostic") == text, "the model file's header holds the same text")
ok(any(l.strip().startswith("Diagnostic report:") and "lines" in l for l in said), "the log says the report was made and how long it is")
ok(f"{'network:':<26}Speck (k), " in text and "weight decay:" in text and "seed:" in text and "held-out dots read:" in text, "the report's top has the network, the weight decay, the seed and the dots read")
ok(folder not in text and TMP not in text, "the report does not name the run folder or any other folder")
ok("== the baseline (plain interpolation at the hidden dots) ==" in text and "== the camera ==" in text, "the job added the baseline, the weights, the dots' distances and the camera to the report")

# a set with more dots than its share is thinned, and the report says so (the share is made small here: the made-up frames have about 260 dots each)
folder3 = os.path.join(TMP, "data3")
job3 = tj.make_selftest_job(folder3, frames=16, size="k", epochs=1)
real_cap = dg.per_frame_cap
dg.per_frame_cap = lambda n, budget=None: 100
code3 = tj.run(job3, say=[].append)
dg.per_frame_cap = real_cap
t3 = open(os.path.join(folder3, "diagnostic.txt"), encoding="utf-8").read()
ok(code3 == 0 and "frames thinned to at most 100 dots each" in t3 and "(4 held-out frames had more dots than the cap (100 a frame) and were thinned evenly" in t3 and "frames had more dots than the cap (100 a frame)" in t3,
   "with a cap of 100 dots a frame the report's top and its overall section both say that frames were thinned, and to how many dots")
ok("(all of them)" in text and "were thinned evenly" not in text, "with room for every dot the report says all of them were read and says nothing about thinning")

# a diagnostic that raises does not fail the run, and the file has no such key
folder2 = os.path.join(TMP, "data2")
job2 = tj.make_selftest_job(folder2, frames=16, size="k", epochs=1)
real = tj.diagnostic_text
tj.diagnostic_text = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
said2 = []
code2 = tj.run(job2, say=said2.append)
tj.diagnostic_text = real
res2 = json.load(open(os.path.join(folder2, "result.json"), encoding="utf-8"))
h2 = lm.read_header(res2["saved"][0])
ok(code2 == 0 and res2["ok"] and "diagnostic" not in (h2["trained"] or {}) and not os.path.exists(os.path.join(folder2, "diagnostic.txt")), "a diagnostic that fails does not fail the run: the model file is written, with no diagnostic in it")
ok(any("could not be made: RuntimeError: boom" in l for l in said2), "and the log says the report could not be made and why")
ok(h2["scores"].get("dist_median_err") is not None and h2["scores"]["dist_median_err"] == res2["info"]["dist_median_err"], "the scores in the file are written as before")

shutil.rmtree(TMP, ignore_errors=True)
print("FAILED: " + "; ".join(FAILS) if FAILS else "lidar diagnostic: all passed")
sys.exit(1 if FAILS else 0)
