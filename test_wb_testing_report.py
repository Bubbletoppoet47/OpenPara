import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
"""wb_testing_report.py and wb_testing_report_pdf.py: the report of a LiDAR network's dot test (the numbers, the words, the PDF), without the window.

The numbers are checked against values worked out here, not by the code under test: a handful of dots whose errors can be done by hand, a network that is exactly 20 % too far everywhere, the
Wilson interval against a known value, the block resampling against a recording whose pictures are all good or all bad (where a per-dot interval would be far too narrow).  The sentences
come from fixed rules, so each rule is made to fire on a recording built to trigger it (a network that leans, an error that grows with distance or towards the bottom of the photo, a
few awful pictures, a recording that gets worse half way, a network file that says it was better at training) and the clean recording is checked to trigger none of them.  The box section
is checked with the made-up session (5 boxes judged, 3 passing) and with a longer one for the comparison of two detectors.  The PDF is written and read back: its pages, its words, its
pictures, its empty case.
python test_wb_testing_report.py"""
import math
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
ANN = os.path.join(HERE, "addons_src", "annotator", "app")
sys.path[:0] = [os.path.join(HERE, "dev_addons", "workbench"), ANN, os.path.join(HERE, "addons_src", "trainer")]
import numpy as np
from PIL import Image

import annotator_analysis as aa
import lidar_data as ld
import wb_testing_lidar as wtl
import wb_testing_report as wr

TMP = tempfile.mkdtemp(prefix="opara_wbr_")
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def near(a, b, tol=1e-5):
    return a is not None and b is not None and abs(a - b) <= tol


def make_dt(fn, n_pics=40, dots=300, range_m=30.0, zmax=None, seed=0, W=640, H=480, name="syn", label="net"):
    """A recording of made-up dots: z (1 m up to zmax, even on a log scale), where the dot is, and fn(rng, picture, z, x, y) the network's answer (x and y 0 to 1 across the photo)."""
    rng = np.random.default_rng(seed)
    zmax = zmax or range_m * 0.93
    frames, sizes = [], []
    for i in range(n_pics):
        z = np.exp(rng.uniform(np.log(1.0), np.log(zmax), dots))
        u, v = rng.integers(0, W, dots), rng.integers(0, H, dots)
        p = fn(rng, i, z, u / W, v / H)
        frames.append((z.astype(np.float32), np.asarray(p, np.float32), u.astype(np.int16), v.astype(np.int16)))
        sizes.append((W, H))
    return wtl.DotTest(name, label, range_m, frames, n_pics, "", sizes)


def text_of(rep):
    return " ".join(rep["findings"] + rep["next_steps"] + rep["caveats"])


def has(rep, key, part):
    return any(part in s for s in rep[key])


def held(x, hi):
    return np.clip(np.asarray(x, np.float64), ld.DMIN, hi)


# ============================================================================================================================ the numbers, by hand
print("--- the numbers of four dots, worked out by hand")
z = np.array([2.0, 4.0, 5.0, 10.0], np.float32)
p = np.array([2.2, 3.0, 5.0, 12.0], np.float32)
dt4 = wtl.DotTest("hand", "net", 30.0, [(z, p, np.array([10, 20, 30, 40], np.int16), np.array([10, 20, 30, 40], np.int16))], 1, "", [(100, 100)])
a4 = dt4.arrays()
m = wr.metrics(a4, 0.12)
ok(m["n"] == 4 and near(m["within"], 0.5), f"within 12 %: the 10 % dot and the exact one, 2 of 4 ({m['within']})")
ok(near(m["median_rel"], 0.15) and near(m["absrel"], 0.1375), f"median error 15 % (of 10, 25, 0, 20 %), AbsRel 13.75 % ({m['median_rel']:.4f}, {m['absrel']:.4f})")
ok(near(m["mae_m"], 0.8) and near(m["rmse_m"], math.sqrt(1.26)) and near(m["bias_m"], 0.3), f"mean error 0.8 m, RMSE sqrt(1.26) m, bias +0.3 m ({m['mae_m']}, {m['rmse_m']:.4f}, {m['bias_m']})")
ok(near(m["bias_rel"], 0.0125) and near(m["bias_median_rel"], 0.05), f"the signed error: mean +1.25 %, median +5 % (of +10, -25, 0, +20 %) ({m['bias_rel']:.4f}, {m['bias_median_rel']:.4f})")
want_log = math.sqrt(np.mean([math.log(1.1) ** 2, math.log(0.75) ** 2, 0.0, math.log(1.2) ** 2]))
ok(near(m["rmse_log"], want_log, 1e-5), f"the RMSE of the logs ({m['rmse_log']:.5f}; worked out {want_log:.5f})")
ok(near(m["p90_rel"], 0.235, 1e-5), f"the 90th percentile of the errors 0, 10, 20, 25 % is 23.5 % ({m['p90_rel']:.4f})")
ok(near(m["d1"], 0.75) and near(m["d2"], 1.0) and near(m["d3"], 1.0), f"the dot at 3 against 4 is the only one beyond a factor 1.25 ({m['d1']}, {m['d2']}, {m['d3']})")
ok(wr.metrics(a4, 0.12, np.array([False] * 4))["within"] is None and wr.metrics(a4, 0.12, np.array([False] * 4))["n"] == 0, "no dots: every number says none")
ok(near(a4["x"][1], 0.2) and near(a4["y"][3], 0.4) and list(a4["pic"]) == [0, 0, 0, 0], "the dots' place in the photo is a share of its width and height")

print("--- a network that is exactly 20 % too far")
dtx = make_dt(lambda rng, i, z, x, y: z * 1.2, zmax=20)
ax = dtx.arrays()
mx = wr.metrics(ax, 0.25)
zz = np.concatenate([f[0] for f in dtx.frames]).astype(np.float64)
ok(mx["n"] == 12000 and near(mx["within"], 1.0) and near(wr.metrics(ax, 0.15)["within"], 0.0), "all of the dots are within 25 % and none within 15 %")
ok(near(mx["median_rel"], 0.2, 1e-4) and near(mx["bias_rel"], 0.2, 1e-4) and near(mx["bias_median_rel"], 0.2, 1e-4) and near(mx["p95_rel"], 0.2, 1e-4), "every error is +20 %: median, bias, 95th percentile")
ok(near(mx["mae_m"], float(np.mean(0.2 * zz)), 1e-3) and near(mx["rmse_m"], float(np.sqrt(np.mean((0.2 * zz) ** 2))), 1e-3), "the error in metres follows the distances (worked out from them)")
ok(near(mx["rmse_log"], math.log(1.2), 1e-5) and near(mx["d1"], 1.0), "the log error is ln 1.2 and every dot is within a factor 1.25")
dty = make_dt(lambda rng, i, z, x, y: z * 1.3, zmax=20)
my = wr.metrics(dty.arrays(), 0.25)
ok(near(my["d1"], 0.0) and near(my["d2"], 1.0) and near(my["bias_median_rel"], 0.3, 1e-4), "at 30 % too far no dot is within 1.25 but all are within 1.25 squared")
dtn = make_dt(lambda rng, i, z, x, y: z * 0.8, zmax=20)
mn = wr.metrics(dtn.arrays(), 0.25)
ok(near(mn["bias_median_rel"], -0.2, 1e-4) and near(mn["median_rel"], 0.2, 1e-4), "20 % too near: the bias is negative, the size of the error the same")

print("--- intervals")
g = np.repeat(np.arange(40), 25)
one = np.ones(g.size)
allgood = wr.boot_ci(g, one, one, 200, 0)
ok(allgood == (1.0, 1.0), f"every dot good: the interval is the point ({allgood})")
alt = (g % 2 == 0).astype(float)                                       # whole pictures good or bad: 20 of 40 good
ci = wr.boot_ci(g, alt, one, 400, 0)
ok(ci is not None and ci[0] < 0.5 < ci[1] and ci[1] - ci[0] > 0.2, f"pictures that are all good or all bad: a wide interval round 0.5, the width of resampling pictures, not dots ({ci})")
ok(wr.boot_ci(g, alt, one, 400, 0) == wr.boot_ci(g, alt, one, 400, 0), "the same seed gives the same interval")
ok(wr.boot_ci(np.zeros(10), np.ones(10), np.ones(10), 100) is None and wr.boot_ci(np.array([]), np.array([]), np.array([]), 100) is None, "one group, or none: no interval")
ok(wr.boot_ci(g, np.zeros(g.size), np.zeros(g.size), 100) is None, "nothing to divide by: no interval")
lo, hi = wr.wilson(50, 100)
ok(abs(lo - 0.4038) < 5e-4 and abs(hi - 0.5962) < 5e-4, f"Wilson 50 of 100: 40.4 % to 59.6 % ({lo:.4f}, {hi:.4f})")
lo, hi = wr.wilson(0, 10)
ok(lo == 0.0 and abs(hi - 0.2775) < 5e-4 and wr.wilson(0, 0) is None, f"Wilson 0 of 10 starts at 0, 0 of 0 has none ({lo}, {hi:.4f})")
ok([wr.block_for(n) for n in (0, 10, 39, 40, 100, 400, 5000)] == [1, 1, 1, 2, 5, 10, 10], f"blocks of up to 10 pictures, fewer in a short recording ({[wr.block_for(n) for n in (0, 10, 39, 40, 100, 400, 5000)]})")
ok(wr.pct(0.1234) == "12.3 %" and wr.pct(0.1234, 0) == "12 %" and wr.pct(None) == "-" and wr.tol_text(0.335) == "33.5 %" and wr.tol_text(0.1) == "10 %", "percentages are written the same way everywhere")

# ============================================================================================================================ the recordings the sentences are made for
rngs = {}


def clean(rng, i, z, x, y):
    return z * (1 + rng.normal(0, 0.03, z.size))


def lean_near(rng, i, z, x, y):
    return z * 0.85 * (1 + rng.normal(0, 0.02, z.size))


def lean_far(rng, i, z, x, y):
    return z * 1.15 * (1 + rng.normal(0, 0.02, z.size))


def with_distance(rng, i, z, x, y):
    return z * (1 + rng.normal(0, 1, z.size) * (0.02 + 0.01 * z))


def with_position(rng, i, z, x, y):
    return z * (1 + rng.normal(0, 1, z.size) * (0.02 + 0.25 * y))


AWFUL = (3, 13, 23, 33)


def few_awful(rng, i, z, x, y):
    return z * rng.uniform(0.3, 2.5, z.size) if i in AWFUL else z * (1 + rng.normal(0, 0.02, z.size))


def gets_worse(rng, i, z, x, y):
    return z * (1 + rng.normal(0, 0.02 if i < 20 else 0.2, z.size))


print("--- the clean recording says what is true and nothing else")
dtc = make_dt(clean)
rc = wr.build(dtc, 0.2, now="2026-01-01 00:00")
ok(not rc["empty"] and rc["dots"] == 12000 and rc["pictures_with_dots"] == 40 and rc["block"] == 2, f"12000 dots in 40 pictures, blocks of 2 ({rc['dots']}, {rc['pictures_with_dots']}, {rc['block']})")
ok(rc["findings"][0].startswith("100 % of the 12,000 dots are within ±20 % of the LiDAR distance"), f"the first sentence is the headline ({rc['findings'][0][:90]})")
ok(has(rc, "findings", "The error hardly depends on distance") and not has(rc, "findings", "The error depends on distance"), "the error does not depend on distance")
bad = ("leans one way", "where the dot is in the photo", "concentrated", "half of the recording", "At training", "For comparison")
ok(not any(has(rc, "findings", s) for s in bad), f"no sentence about a lean, a place, a few pictures, a half, training ({[s for s in rc['findings']][1:]})")
ok(len(rc["next_steps"]) == 1 and rc["next_steps"][0].startswith("Test again on a recording made on another day"), f"the only next step is to test elsewhere ({rc['next_steps']})")
ok(rc["concentration"] is None and not rc["training"] and rc["boxes"]["runs"] == [] and rc["boxes"]["training"] is None, "nothing failed (no concentration), no network file, no box test")
ok(has(rc, "caveats", "does not say which recordings it trained on") and has(rc, "caveats", "LiDAR is the reference"), "and the caveats say the network file said nothing about its training")

print("--- the numbers of the report are the dot test's")
s = dtc.summary(0.2)
ok(near(rc["overall"]["within"], s["within"]) and near(rc["overall"]["median_rel"], s["median_rel"], 1e-6) and near(rc["overall"]["mae_m"], s["mae_m"], 1e-6), "the share within, the median and the mean error equal DotTest.summary's")
rg = {r["name"]: r for r in rc["ranges"]}
sb = {b["name"]: b for b in s["bins"]}
ok(all(rg[n]["n"] == sb[n]["n"] for n in sb) and sum(r["n"] for r in rc["ranges"]) == rc["dots"], f"the ranges hold the same dots, and every dot is in one ({[(r['name'], r['n']) for r in rc['ranges']]})")
zz = np.concatenate([f[0] for f in dtc.frames])
ok(rg["2-5 m"]["n"] == int(((zz >= 2) & (zz < 5)).sum()) and rg["30 m or more"]["n"] == 0, "the ranges go by the distance the dot says (worked out from the dots)")
cv = rc["curve"]
i_t = cv["tol"].index(0.2)
ok(near(cv["within"][i_t], rc["overall"]["within"]) and all(b >= a for a, b in zip(cv["within"], cv["within"][1:])), "the tolerance curve rises and passes through the chosen tolerance's share")
ok(int(rc["histogram"]["counts"].sum()) == rc["dots"] and int(rc["density"]["counts"].sum()) == rc["dots"] and int(rc["position"]["count"].sum()) == rc["dots"], "the histogram, the density picture and the grid hold every dot once")
ok(rc["position"]["count"].shape == (6, 8) and len(rc["position"]["down"]) == 3, "the position grid is 8 across and 6 down, and thirds")
ok(len(rc["series"]) == 40 and all(a <= b for a, b in zip([r["frame"] for r in rc["series"]], [r["frame"] for r in rc["series"]][1:])), "one row for each picture along the recording")
ok([r["within"] for r in rc["worst"]] == sorted(r["within"] for r in rc["worst"]) and len(rc["worst"]) == 6 and len(rc["best"]) == 4, "the six worst are worst first, the four best are there")
ok(rc["overall"]["ci"]["within"][0] <= rc["overall"]["within"] <= rc["overall"]["ci"]["within"][1], "the interval holds the estimate")
rc2 = wr.build(dtc, 0.2, now="2026-01-01 00:00")
ok(rc2["overall"]["ci"] == rc["overall"]["ci"] and rc2["ranges"][1]["ci"] == rc["ranges"][1]["ci"], "built twice, the intervals are the same (the seed is fixed)")
rt = wr.build(dtc, 0.05, now="x")
ok(rt["overall"]["within"] < rc["overall"]["within"] and rt["tol"] == 0.05, "another tolerance gives another share from the same dots")

print("--- a network that leans")
dtl = make_dt(lean_near)
rn = wr.build(dtl, 0.2, now="x")
zl, pl = (held(np.concatenate([f[k] for f in dtl.frames]), 30) for k in (0, 1))
ob = float(np.median((pl - zl) / zl))
ok(has(rn, "findings", "The network leans one way") and has(rn, "findings", f"{wr.NEAR} than the LiDAR by a median {100 * abs(ob):.1f} %"), f"it says which way and by how much (worked out {100 * ob:+.1f} %)")
ok(has(rn, "next_steps", "answers nearer than the LiDAR") and has(rn, "next_steps", "rig's height and tilt"), "and what to try")
rf = wr.build(make_dt(lean_far), 0.2, now="x")
ok(has(rf, "findings", f"{wr.FAR} than the LiDAR") and not has(rf, "findings", f"{wr.NEAR} than the LiDAR"), "the other way it says farther")

print("--- an error that grows with distance")
rd = wr.build(make_dt(with_distance), 0.1, now="x")
ok(has(rd, "findings", "The error depends on distance: the median is smallest at") and has(rd, "findings", "largest at 20-30 m"), f"it names the ranges ({[s[:110] for s in rd['findings'] if 'depends' in s]})")
ok(has(rd, "next_steps", "Look at 20-30 m"), "and says to look at the worst one")
ok(not has(rd, "findings", "leans one way") and not has(rd, "findings", "where the dot is in the photo"), "and not at a lean or a place that is not there")

print("--- an error that grows towards the bottom of the photo")
rp = wr.build(make_dt(with_position), 0.1, now="x")
ok(has(rp, "findings", "depends on where the dot is in the photo") and has(rp, "findings", "bottom third"), f"{[s[:120] for s in rp['findings'] if 'photo' in s]}")
ok(has(rp, "next_steps", "LiDAR-to-camera calibration near the edges"), "it points at the calibration")
tops = rp["position"]["down"]
ok(tops[0]["median_rel"] < tops[2]["median_rel"] and tops[0]["n"] + tops[1]["n"] + tops[2]["n"] == rp["dots"], f"the thirds: the top is better than the bottom ({tops[0]['median_rel']:.3f}, {tops[2]['median_rel']:.3f})")

print("--- a few awful pictures")
dtf = make_dt(few_awful)
rw = wr.build(dtf, 0.1, now="x")
c = rw["concentration"]
ok(c["pictures"] == 40 and c["worst_pictures"] == 4 and c["failed_share"] > 0.95 and abs(c["dots_share"] - 0.1) < 1e-9, f"4 of 40 pictures hold the failures ({c})")
ok(has(rw, "findings", "The failures are concentrated: the worst 4 pictures (10 % of them)") and has(rw, "next_steps", "Open the worst pictures"), "the sentence and the step")
ok({r["frame"] for r in rw["worst"][:4]} == {i + 1 for i in AWFUL} and not ({r["frame"] for r in rw["best"]} & {i + 1 for i in AWFUL}), f"they are the worst pictures, and not among the best ({[r['frame'] for r in rw['worst'][:4]]})")
ok(not has(rw, "findings", "half of the recording"), "they are spread over both halves, so no sentence about a half")

print("--- a recording that gets worse half way")
dth = make_dt(gets_worse)
rh = wr.build(dth, 0.1, now="x")
def share_within(frames, tol):
    z_, p_ = (held(np.concatenate([f[k] for f in frames]), 30) for k in (0, 1))
    return float((abs(p_ - z_) / z_ <= tol + 1e-9).mean())


f1, f2 = share_within(dth.frames[:20], 0.1), share_within(dth.frames[20:], 0.1)
ok(near(rh["halves"]["first"], f1, 1e-3) and near(rh["halves"]["second"], f2, 1e-3) and f1 > 0.95 > 0.5 > f2, f"first half {f1:.2f}, second {f2:.2f}, as worked out ({rh['halves']['first']:.2f}, {rh['halves']['second']:.2f})")
ok(has(rh, "findings", "does better in the first half of the recording") and has(rh, "findings", "change of scene or light"), "and it says so")
ok(wr.halves(make_dt(clean, n_pics=8).arrays(), 0.2) is None, "a recording of 8 pictures has no halves to compare")

print("--- dots beyond the range")
dtr = make_dt(clean, zmax=45.0)
rr = wr.build(dtr, 0.2, now="x")
zr = np.concatenate([f[0] for f in dtr.frames])
ok(near(rr["at_range_limit"], float((zr >= 30).mean()), 1e-9) and has(rr, "findings", "at or beyond the 30 m range"), f"{100 * rr['at_range_limit']:.0f} % are held at the range, and it says the error there says little")
ok(rr["ranges"][-1]["name"] == "30 m or more" and rr["ranges"][-1]["n"] == int((zr >= 30).sum()), "and they are in the last range")

print("--- a perfect network, and one that is held at the range everywhere")
dtq = make_dt(lambda rng, i, z, x, y: z, zmax=20)
rq = wr.build(dtq, 0.1, now="x", boot=100)
ok(near(rq["overall"]["within"], 1.0) and near(rq["overall"]["median_rel"], 0.0) and rq["concentration"] is None and rq["findings"] and not has(rq, "findings", "nan"), f"every answer right: no division by zero, no failures ({rq['findings'][:2]})")
dtz = make_dt(lambda rng, i, z, x, y: np.full(z.size, 30.0), zmax=45.0, n_pics=20)
rz = wr.build(dtz, 0.1, now="x", boot=100)
ok(rz["overall"]["n"] == 6000 and rz["findings"], "an answer that is always the range gives a report too")
os.makedirs(os.path.join(TMP, "q"))
wpdf.write_pdf(rq, os.path.join(TMP, "q", "perfect.pdf")) if "wpdf" in globals() else None

print("--- ranges that have too little")
rl = wr.build(make_dt(clean, n_pics=3, dots=100), 0.2, now="x")
ok(any(r["low"] for r in rl["ranges"]) and has(rl, "next_steps", "Ranges with too few dots or pictures to trust"), "a range with dots in fewer than 5 pictures is flagged, and the next step says to record more there")
ok(rl["dots"] == 300 and rl["findings"] and rl["block"] == 1, "(a recording of 3 pictures still gets a report)")

# ============================================================================================================================ what the network file says
print("--- the network file")
EDGES = [0.0, 2.0, 5.0, 10.0, 20.0]


def header(median_rel=0.02, val_sessions=None, counts=(40, 300, 400, 250, 10), boxes=True, baseline=True):
    h = {"size": "s", "params": 1234567, "input": [320, 240], "native_size": [640, 480], "range_m": 30.0, "created": 1.7e9,
         "scores": {"dist_median_err": median_rel, "dist_within_20": 0.91, "dist_mae_m": 0.7},
         "by_range": [{"name": "2-5 m", "n": 2000, "median_rel": 0.04}],
         "baseline": [{"method": "idw", "keep": 1.0, "known_per_frame": 4200, "n": 5000, "median_rel": 0.12, "within_20": 0.7, "mae_m": 1.9}] if baseline else [],
         "trained": {"frames_train": 900, "frames_val": 220, "split": {"mode_used": "blocks", "note": "", "val_sessions": list(val_sessions or [])}, "epochs": 100, "best_epoch": 71,
                     "device": "cuda", "torch": "2.5", "histogram": {"edges": EDGES, "counts": list(counts)}}}
    if boxes:
        h["trained"]["boxes"] = {"n_boxes": 240, "n_frames": 80, "range_m": 30.0, "notes": ["it trained on some of these"], "methods": [
            {"name": "LiDAR network", "kind": "network", "n": 240, "median_rel": 0.06, "within_10": 0.7, "within_20": 0.92, "mae_m": 0.5},
            {"name": "dots around the box", "kind": "interpolation", "n": 230, "median_rel": 0.14, "within_10": 0.4, "within_20": 0.7, "mae_m": 1.2},
            {"name": "classic", "kind": "geo", "n": 240, "median_rel": 0.09, "within_10": 0.55, "within_20": 0.85, "mae_m": 0.8}]}
    return h


dtd = make_dt(with_distance)
now = wr.build(dtd, 0.1, now="x")["overall"]["median_rel"]
rtr = wr.build(dtd, 0.1, header=header(0.02), now="x")
ok(has(rtr, "findings", "At training the network's median error at the dots it was held out on was 2.0 %") and has(rtr, "findings", "differs from what it trained on"), f"it was better at training: the sentence says the recording differs ({[s[:100] for s in rtr['findings'] if 'training' in s]})")
rtr2 = wr.build(dtd, 0.1, header=header(now), now="x")
ok(has(rtr2, "findings", "At training the network's median error at its held-out dots was") and not has(rtr2, "findings", "differs from what it trained on"), "about the same at training: no suggestion of a difference")
ok(has(rtr, "findings", "plain interpolation of the other LiDAR dots (no network) scored a median error of 12.0 %"), "the comparison with plain interpolation, where the file has it")
ok(not has(wr.build(dtd, 0.1, header=header(0.02, baseline=False), now="x"), "findings", "plain interpolation"), "and not where it does not")
cov = rtr["training"]["coverage"]
ok(near(cov["0-2 m"], 40 / 1000) and near(cov["2-5 m"], 0.3) and near(cov["20-30 m"], 0.01) and near(cov["30 m or more"], 0.0), f"the share of the training dots in each range, from the histogram it kept ({cov})")
far = {r["name"]: r for r in rtr["ranges"]}["20-30 m"]
ok(near(far["train_share"], 0.01) and far["train_n"] is None, "and each range's row has it")
ok(has(rtr, "findings", "Few training dots lay at 20-30 m (1.0 % of them) and the error is largest there"), "a range with few training dots and the largest error is named")
ok(wr.coverage(None, ld.bins_for(30.0)) == {} and wr.coverage({"trained": {"histogram": {"edges": [0], "counts": [0]}}}, ld.bins_for(30.0)) == {}, "a file without a histogram gives no coverage")
ok(wr.training_info(None, ld.bins_for(30.0)) is None, "no header: no training information")
t = rtr["training"]
ok(t["frames_train"] == 900 and t["frames_val"] == 220 and t["best_epoch"] == 71 and t["split_mode"] == "blocks" and near(t["median_rel"], 0.02), "the training facts are carried over")
ok(has(wr.build(dtd, 0.1, header=header(val_sessions=["syn"]), now="x"), "caveats", "one of those held out when the network was trained, so it is a fair test"), "a recording the network was held out on is a fair test")
ok(has(wr.build(dtd, 0.1, header=header(val_sessions=["other"]), now="x"), "caveats", "this one, syn, is not among them"), "one that is not among them may flatter the network")

print("--- the box numbers kept in the network file")
bx = wr.box_numbers_at_training(header())
mm = {m["name"]: m for m in bx["methods"]}
k, n_ = 168, 240
pw = k / n_
d_ = 1 + 1.96 ** 2 / n_
want = ((pw + 1.96 ** 2 / (2 * n_)) / d_ - 1.96 * math.sqrt(pw * (1 - pw) / n_ + 1.96 ** 2 / (4 * n_ * n_)) / d_, (pw + 1.96 ** 2 / (2 * n_)) / d_ + 1.96 * math.sqrt(pw * (1 - pw) / n_ + 1.96 ** 2 / (4 * n_ * n_)) / d_)
ok(bx["n_boxes"] == 240 and len(bx["methods"]) == 3 and near(mm["LiDAR network"]["ci_within_10"][0], want[0], 1e-9) and near(mm["LiDAR network"]["ci_within_10"][1], want[1], 1e-9), f"70 % of 240 boxes: the Wilson interval, worked out ({mm['LiDAR network']['ci_within_10']})")
ok(wr.box_numbers_at_training(header(boxes=False)) is None and wr.box_numbers_at_training(None) is None, "none where the file has none")
ok(has(rtr, "caveats", "A geo model has its own validation split"), "and the caveat about a geo model's own split")

# ============================================================================================================================ the box test on this recording
print("--- the box test on the made-up session")
ds = aa.open_session(aa.make_demo_session(os.path.join(TMP, "demo")))
st = aa.Settings(0.5, 0.10, "median")
an = aa.Analysis(ds, "net (boxes: yolo)", "box")
aa.run_into(an, aa.demo_predictor)
rn1 = wr.run_numbers("net (boxes: yolo)", an, st, boot=100)
ok(rn1["n"] == 5 and rn1["passed"] == 3 and near(rn1["pass"], 0.6), f"5 boxes are judged (a box with no LiDAR, no distance, or a low confidence is not) and 3 pass ({rn1['n']}, {rn1['passed']})")
ok(rn1["method"] == "Median of points" and rn1["frames"] == an.analysed, "the LiDAR number used is named")
ok([b["name"] for b in rn1["by_band"] if b["n"]] == ["2-4 m", "6-8 m"] and [(b["n"], b["passed"]) for b in rn1["by_band"] if b["n"]] == [(3, 2), (2, 1)], f"by the LiDAR's distance: 3 boxes at 3 m (2 pass), 2 at 6 m (1 passes) ({[(b['name'], b['n'], b['passed']) for b in rn1['by_band'] if b['n']]})")
ok(len(rn1["by_class"]) == 1 and rn1["by_class"][0]["name"] == "person" and rn1["by_class"][0]["n"] == 5 and rn1["by_class"][0]["low"], "by class: five persons, too few to trust")
ok(near(rn1["median_off"], 0.0625, 1e-3) and len(rn1["rows"]) == 5, f"the median distance off is 6.3 % (of 0, 3.2, 25, 6.3, 20 %; the Analyse tab rounds to a tenth) ({rn1['median_off']:.4f})")
ok(rn1["ci"] is not None and rn1["ci"][0] <= 0.6 <= rn1["ci"][1], f"with an interval ({rn1['ci']})")
rows_ = wr.run_rows(an, st)
ok(sorted((r["frame"], r["passed"]) for r in rows_) == [(1, True), (1, True), (2, False), (3, False), (3, True)], f"the judged boxes by picture ({sorted((r['frame'], r['passed']) for r in rows_)})")
st2 = aa.Settings(0.5, 0.30, "median")
ok(wr.run_numbers("x", an, st2, boot=50)["passed"] == 5, "at 30 % all five boxes pass (the farthest off is 25 %)")

print("--- two detectors on the same boxes")
big = aa.Session(ds.folder, [aa.Frame(i, ds.frames[i % 6].key, ds.frames[i % 6].image, ds.frames[i % 6].depth) for i in range(120)], {})


def predictor(scale):
    def f(path):
        return [(c, conf, x1, y1, x2, y2, None if d is None else d * scale) for (c, conf, x1, y1, x2, y2, d) in aa.demo_predictor(path)]
    return f


runs = []
for name, sc in (("net (boxes: yolo)", 1.0), ("classic (boxes: yolo)", 1.3)):
    a_ = aa.Analysis(big, name, "box")
    aa.run_into(a_, predictor(sc))
    runs.append((name, a_))
sec = wr.box_section(header(), runs, st, "net", boot=100)
ok([r["n"] for r in sec["runs"]] == [100, 100] and [r["passed"] for r in sec["runs"]] == [60, 0], f"100 boxes each: the network passes 60, the other (30 % too far) none ({[(r['n'], r['passed']) for r in sec['runs']]})")
pr = sec["paired"]
ok(len(pr) == 1 and pr[0]["b"] == "classic (boxes: yolo)" and pr[0]["n"] == 100 and near(pr[0]["diff"], 0.6) and pr[0]["a_only"] == 60 and pr[0]["b_only"] == 0 and pr[0]["ci"][0] > 0, f"on the 100 boxes they share, +60 points, 60 only the network passes ({pr})")
ok(sec["network"] == "net (boxes: yolo)", "the window's run of the network is the one the others are compared with")
rbx = wr.build(dtd, 0.1, header=header(), runs=runs, settings=st, now="x", boot=100)
ok(has(rbx, "next_steps", "On the 100 boxes it shares with classic (boxes: yolo), the network passes 60 % and classic (boxes: yolo) 0 %: +60 points") and has(rbx, "next_steps", "supports the network being better"), f"the next steps say so, in points with an interval ({[s[:150] for s in rbx['next_steps'] if 'shares' in s]})")
ok(has(rbx, "caveats", "not a distance a person confirmed"), "and the caveat says what the box test's reference is")
sec2 = wr.box_section(header(), runs[:1], st, "net", boot=100)
ok(sec2["paired"] == [] and wr.box_section(header(), [], None, "net")["runs"] == [], "one run: nothing to pair; no runs: only what the file says")
short = aa.Analysis(ds, "short (boxes: yolo)", "box")
aa.run_into(short, aa.demo_predictor)
ok(wr.paired(wr.run_numbers("a", an, st, boot=50), wr.run_numbers("b", short, st, boot=50)) is None, "two runs that share fewer than 20 boxes are not compared")

# ============================================================================================================================ no dots
print("--- a recording without dots")
dte = wtl.DotTest("none", "net", 30.0, [None, None, None], 3, "", [None, None, None])
re_ = wr.build(dte, 0.1, header=header(), now="x")
ok(re_["empty"] and re_["findings"] == [] and re_["next_steps"] == [] and re_["worst"] == [] and re_["ranges"] == [], "no dots: no numbers, no sentences")
ok(has(re_, "caveats", "There are no LiDAR dots to compare with"), "the caveats say why")

# ============================================================================================================================ what the dot test keeps
print("--- the dot test keeps 12 bytes a dot")
f0 = dtc.frames[0]
ok([x.dtype for x in f0] == [np.float32, np.float32, np.int16, np.int16] and sum(x.itemsize for x in f0[:1] + f0[1:2] + f0[2:]) == 12, f"z and the answer as float32, the place as int16 ({[str(x.dtype) for x in f0]})")
ok(dtc.arrays() is dtc.arrays(), "and the arrays the report asks for are made once")

# ============================================================================================================================ the pictures
print("--- the pictures of the report")
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
import wb_testing_report_pdf as wpdf

W, H = 320, 240
folder = os.path.join(TMP, "pics")
os.makedirs(folder)
img = os.path.join(folder, "000000.jpg")
Image.fromarray(np.full((H, W, 3), 128, np.uint8)).save(img, quality=95)
zs = np.array([5.0, 5.0, 5.0], np.float32)
ps = np.array([5.0, 3.0, 8.0], np.float32)                           # right, too near (blue), too far (orange)
us, vs = np.array([40, 160, 280], np.int16), np.array([40, 120, 200], np.int16)
dtp = wtl.DotTest("pic", "net", 30.0, [(zs, ps, us, vs)], 1, "", [(W, H)])


class S:
    pass


sess = S()
sess.frames = [type("F", (), {"index": 0, "image": img})()]


class FM:
    range_m = 30.0

    def get(self, i):
        return np.full((24, 32), 5.0, np.float32)


pan = wpdf.Pictures(sess, FM(), dtp, 0.1).panels(0)
ok(set(pan) == {"camera", "heat", "signed"} and pan["camera"].shape == pan["heat"].shape == pan["signed"].shape and pan["camera"].dtype == np.uint8, f"three panels of one size ({pan['camera'].shape})")
ph, pw = pan["camera"].shape[:2]
at = lambda arr, k: tuple(int(c) for c in arr[int(vs[k]) * ph // H, int(us[k]) * pw // W])      # noqa: E731
teal, orange, blue = wpdf.rgb(wpdf.TEAL), wpdf.rgb(wpdf.ORANGE), wpdf.rgb(wpdf.BLUE)
ok(at(pan["camera"], 0) == tuple(teal) and at(pan["camera"], 1) == tuple(orange) and at(pan["camera"], 2) == tuple(orange), f"on the photo a dot within the tolerance is teal, outside it orange ({at(pan['camera'], 0)}, {at(pan['camera'], 1)})")
s0, s1, s2 = at(pan["signed"], 0), at(pan["signed"], 1), at(pan["signed"], 2)
ok(abs(s0[0] - s0[1]) < 12 and s1[2] > s1[0] and s2[0] > s2[2], f"signed error: right is grey, too near is bluish, too far orange-ish ({s0}, {s1}, {s2})")
ok(wpdf.Pictures(sess, FM(), dtp, 0.1).panels(5) is None and wpdf.Pictures(sess, None, dtp, 0.1).panels(0)["heat"].shape == pan["heat"].shape, "a picture that is not there has none; without maps the heat panel is plain")
os.remove(img)
ok(wpdf.Pictures(sess, FM(), dtp, 0.1).panels(0)["camera"].shape[:2] == (ph, pw), "a photo that cannot be read: a plain ground, the dots still drawn")
ready = wpdf.prepare_pictures({"empty": False, "worst": [{"frame": 1}], "best": [{"frame": 1}]}, wpdf.Pictures(sess, FM(), dtp, 0.1))
ok(ready is not None and ready.panels(0) is not None and ready.panels(1) is None and wpdf.prepare_pictures({"empty": True, "worst": [], "best": []}, None) is None, "the pictures are made beforehand, once each")

# ============================================================================================================================ the PDF
print("--- the PDF")
import fitz

import re


def flat(s):
    """Only the letters and digits of a text (a PDF's marks may come back from a reader as codes of the font): what is compared when words are looked for in a PDF."""
    return re.sub(r"[^A-Za-z0-9]", "", s)


NAMES = [f"{i:06d}.jpg" for i in range(40)]
os.makedirs(os.path.join(TMP, "p40"))
for i in range(40):
    Image.fromarray(np.random.default_rng(i).integers(60, 200, (60, 80, 3), dtype=np.uint8)).resize((640, 480)).save(os.path.join(TMP, "p40", NAMES[i]), quality=90)
sess40 = S()
sess40.frames = [type("F", (), {"index": i, "image": os.path.join(TMP, "p40", NAMES[i])})() for i in range(40)]
FM.range_m = 30.0
rep = wr.build(dtf, 0.1, header=header(0.02), runs=runs, settings=st, names=NAMES, now="2026-11-29 23:59", boot=100,
               model_file={"name": "net.oplm", "size": 12345678, "modified": "2026-11-28 12:00", "sha256": "0123456789abcdef"}, version="9.9.9")
rep["network"], rep["session"] = "Net_for_testing", "session_x"
ready = wpdf.prepare_pictures(rep, wpdf.Pictures(sess40, FM(), dtf, 0.1))
out = os.path.join(TMP, "report.pdf")
got = wpdf.write_pdf(rep, out, ready)
doc = fitz.open(out)
text = flat(" ".join(pg.get_text() for pg in doc))
first = flat(doc[0].get_text())
ok(got == out and open(out, "rb").read(5) == b"%PDF-" and 5 <= len(doc) <= 12 and all(len(pg.get_text().strip()) > 40 for pg in doc), f"a PDF of {len(doc)} pages, every page with words ({os.path.getsize(out) // 1024} KB)")
ok(doc[0].rect.width == 612 and doc[0].rect.height == 792, "Letter size")
ok("LiDAR network report" in doc[0].get_text() and "Net_for_testing" in doc[0].get_text() and "session_x" in doc[0].get_text(), "the first page says what it is, the network and the recording")
big_pct = f"{100 * rep['overall']['within']:.0f} %"
ok(flat(big_pct) in first and flat("of 12,000 LiDAR dots are within ±10 % of the distance") in first, f"and the headline: {big_pct} of 12,000 dots within ±10 %")
TILES = ("Median error", "RMSE", "Bias (median)", "90th percentile", "95th percentile", "Within ×1.25")
ok(all(flat(t) in first for t in TILES), f"the tiles of the numbers are on the first page ({[t for t in TILES if flat(t) not in first]} missing)")
lost = [sn[:60] for sn in rep["findings"] + rep["next_steps"] if flat(sn)[:60] not in text]
ok(not lost, f"every finding and every next step is in the PDF ({len(rep['findings'])} + {len(rep['next_steps'])}; missing {lost})")
HEADS = ("What the numbers say", "What to work on next", "The error by distance", "How the answers spread", "Across the photo and along the recording", "The pictures where it did worst and best",
         "Boxes: the distance a model gives for a box", "What the network file says about its training", "What to know before trusting these numbers", "How to repeat it")
ok(all(flat(h) in text for h in HEADS), f"the sections are there ({[h for h in HEADS if flat(h) not in text]} missing)")
ok(flat(rep["caveats"][0])[:60] in text and "0123456789abcdef" in text and "999" in text, "the caveats, the network file's fingerprint and the program's version end the report")
ok(flat("classic (boxes: yolo)") in text and "60points" in text, "the box comparison is in, in points")
imgs = sum(len(pg.get_images()) for pg in doc)
ok(imgs >= 3 * (len(rep["worst"][:wpdf.PICS_WORST]) + len(rep["best"][:wpdf.PICS_BEST])), f"three panels for each picture shown ({imgs} images)")

print("--- the PDF without pictures, without a network file, and empty")
out2 = os.path.join(TMP, "plain.pdf")
wpdf.write_pdf(wr.build(dtc, 0.2, now="x", boot=100), out2)
d2 = fitz.open(out2)
t2 = flat(" ".join(pg.get_text() for pg in d2))
ok(len(d2) >= 4 and flat("The pictures where it did worst and best") not in t2 and flat("What the network file says about its training") not in t2 and flat("Boxes: the distance") not in t2,
   f"no pictures given, no file, no box test: those sections are left out ({len(d2)} pages)")
ok(flat("does not say which recordings it trained on") in t2, "and the trust section says so")
out3 = os.path.join(TMP, "empty.pdf")
wpdf.write_pdf(re_, out3)
d3 = fitz.open(out3)
t3 = flat(" ".join(pg.get_text() for pg in d3))
ok(flat("Nothing to report") in t3 and flat("There are no LiDAR dots to compare with") in t3 and len(d3) <= 4, f"a recording without dots: a page that says so ({len(d3)} pages)")
thrown = None
try:
    wpdf.write_pdf(rep, os.path.join(TMP, "no_such_folder", "x.pdf"), None)
except OSError as e:
    thrown = str(e)
ok(thrown is not None and "is not there" in thrown, f"a folder that is not there is said in words ({thrown})")
wpdf.write_pdf(wr.build(make_dt(clean, n_pics=400, dots=100), 0.2, now="x", boot=100), os.path.join(TMP, "long.pdf"))
wpdf.write_pdf(wr.build(make_dt(clean, n_pics=40, dots=1000), 0.2, now="x", boot=100), os.path.join(TMP, "short.pdf"))
n_long, n_short = len(fitz.open(os.path.join(TMP, "long.pdf"))), len(fitz.open(os.path.join(TMP, "short.pdf")))
ok(n_long == n_short, f"a recording of 400 pictures is no longer than one of 40 ({n_long} pages, {n_short})")

shutil.rmtree(TMP, ignore_errors=True)
print()
print("all passed" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
