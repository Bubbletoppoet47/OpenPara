import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
"""Model testing with a network that says "insufficient LiDAR support" where it cannot tell (wb_testing_lidar.py, wb_testing_report.py), without a window and without PyTorch.

A stand-in for the Trainer's lidar_predict.py gives, next to each map, the chance that each cell has support (the left half of every picture is supported, the right half is not), as the real
program does.  What it checks: the maps come back with NaN in the cells below the network's threshold and the guess untouched elsewhere, a network that does not say it gives the maps it
always gave; the dot test does not answer the dots in blank cells (they are counted, they are not errors, the error is worked out at the others, against numbers worked out here from the
made-up session), the share of unanswered dots is in the summary, the CSV and the report's findings (and not when there are none); a box whose middle is blank has no distance and one whose
middle is not does; the heat map shows the blank cells white; the threshold in the program's line is the one used.
python test_wb_testing_lidar_support.py"""
import csv
import json
import os
import shutil
import sys
import tempfile
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
ANN = os.path.join(HERE, "addons_src", "annotator", "app")
sys.path[:0] = [os.path.join(HERE, "dev_addons", "workbench"), ANN, os.path.join(HERE, "addons_src", "trainer")]
import numpy as np

import annotator_analysis as aa
import lidar_data as ld
import lidar_view as lv
import wb_testing_lidar as wtl
import wb_testing_report as wr

TMP = tempfile.mkdtemp(prefix="opara_wbls_")
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


STANDIN = os.path.join(TMP, "standin.py")
open(STANDIN, "w").write(textwrap.dedent('''
    import json, os, sys
    import numpy as np
    model, out = sys.argv[1], sys.argv[2]
    pics = []
    for a in sys.argv[3:]:
        if a.startswith("@"):
            pics += [ln.rstrip("\\r\\n") for ln in open(a[1:], encoding="utf-8") if ln.strip()]
        else:
            pics.append(a)
    cfg = json.load(open(model))
    os.makedirs(out, exist_ok=True)
    for k, pic in enumerate(pics):
        v = cfg["values"][k % len(cfg["values"])]
        m = np.full((24, 32), v, np.float32)
        p = os.path.join(out, str(k) + ".npy")
        np.save(p, m)
        line = {"picture": pic, "map": p, "w": 32, "h": 24, "range_m": cfg.get("range", 20.0)}
        if cfg.get("support"):
            sp = np.full((24, 32), 0.9, np.float16)
            sp[:, 16:] = 0.1                                   # the right half of every picture has insufficient LiDAR support
            sp[:, 15] = 0.5                                    # (a cell exactly at the threshold is answered)
            q = os.path.join(out, str(k) + "_support.npy")
            np.save(q, sp)
            line["support"], line["threshold"] = q, cfg.get("threshold", 0.5)
        print(json.dumps(line), flush=True)
'''))


def network(name, **cfg):
    p = os.path.join(TMP, name + ".oplm")
    json.dump(cfg, open(p, "w"))
    return p


def run(net, session, out):
    return wtl.run_maps(sys.executable, net, session, out, script=STANDIN)


session = aa.open_session(aa.make_demo_session(os.path.join(TMP, "session")))
N = len(session)
VALUES = [3.0, 4.0, 6.0, 4.0, 2.0, 9.0]

print("--- the maps")
maps, _ = run(network("sup", values=VALUES, support=True), session, os.path.join(TMP, "m1"))
m0 = maps.get(0)
ok(m0.shape == (24, 32) and m0.dtype == np.float32, "a map is (h, w) float32 metres")
ok(np.isnan(m0[:, 16:]).all() and np.isfinite(m0[:, :16]).all() and float(m0[0, 0]) == 3.0, "the right half has insufficient LiDAR support: NaN; the left half is the network's guess, untouched")
ok(not np.isnan(m0[:, 15]).any(), "a cell exactly at the threshold is answered, as the network's own rule is")
ok(maps.threshold == 0.5 and len(maps.supports) == N, "the run kept the threshold the program gave and a support file for every picture")
m_hi, _ = run(network("sup_hi", values=VALUES, support=True, threshold=0.95), session, os.path.join(TMP, "m1b"))
ok(np.isnan(m_hi.get(0)).all(), "a higher threshold in the program's line blanks more (here every cell)")
m_lo, _ = run(network("sup_lo", values=VALUES, support=True, threshold=0.05), session, os.path.join(TMP, "m1c"))
ok(np.isfinite(m_lo.get(0)).all(), "and a lower one blanks none")
plain, _ = run(network("plain", values=VALUES), session, os.path.join(TMP, "m1d"))
ok(np.isfinite(plain.get(0)).all() and not plain.supports and plain.threshold == 0.5, "a network that does not say it gives the maps it always gave")
ok(maps.map_for_picture(session.frames[2].image) is not None and np.isnan(maps.map_for_picture(session.frames[2].image)[0, 20]), "a map found by its picture's path has the blanks too")

print("--- the dot test")
dt = wtl.DotTest.build(session, maps, "sup net")
dp = wtl.DotTest.build(session, plain, "plain net")
exp_blank, exp_total = 0, 0
per_frame = []
for fr in session.frames:
    if not fr.depth:
        per_frame.append(0)
        continue
    d = ld.read_depth_mm(fr.depth)
    H, W = d.shape[:2]
    u, v, z = ld.dots_of(d)
    cu, _cv = ld.cell_of(u, v, W, H, 32, 24)
    b = int((cu >= 16).sum())
    per_frame.append(b)
    exp_blank += b
    exp_total += len(z)
ok(exp_total == 700 and 0 < exp_blank < 700, f"the made-up session has {exp_total} dots, {exp_blank} of them in the right half of their pictures")
s = dt.summary(0.1)
ok(s["dots"] == exp_total - exp_blank and s["unanswered"] == exp_blank == dt.unanswered_total(), f"the answered dots ({s['dots']}) and the dots in blank cells ({s['unanswered']}) add up to the session's {exp_total}")
ok(dt.unanswered == per_frame, "and the unanswered dots are counted picture by picture")
ok(dp.summary(0.1)["unanswered"] == 0 and dp.summary(0.1)["dots"] == 700, "the network that does not say it answers every dot")
# the error at the answered dots, worked out here: every answered dot gets its picture's value
want = []
for k, fr in enumerate(session.frames):
    if not fr.depth:
        continue
    d = ld.read_depth_mm(fr.depth)
    H, W = d.shape[:2]
    u, v, z = ld.dots_of(d)
    cu, _cv = ld.cell_of(u, v, W, H, 32, 24)
    for zz in z[cu < 16]:
        zc = min(max(float(zz), 0.3), 20.0)
        pc = min(max(VALUES[k % len(VALUES)], 0.3), 20.0)
        want.append(abs(pc - zc) / zc)
ok(len(want) == s["dots"] and abs(s["median_rel"] - float(np.median(want))) < 1e-5 and abs(s["within"] - sum(1 for r in want if r <= 0.1 + 1e-9) / len(want)) < 1e-9,
   f"the error is worked out at the dots that were answered only: median {s['median_rel']:.4f} (worked out {float(np.median(want)):.4f})")
ok(all(np.isfinite(f[1]).all() for f in dt.frames if f is not None), "no unanswered dot is kept among the answers (no NaN inside the test)")
ok(sum(b["n"] for b in s["bins"]) == s["dots"], "the ranges add up to the answered dots")
ok(dt.worst(0.1) is not None and all(r["dots"] >= wtl.MIN_DOTS for r in dt.worst(0.1)), "the worst pictures are still listed")

print("--- the CSV")
cp = os.path.join(TMP, "dots.csv")
dt.write_csv(cp, 0.1)
rows = list(csv.reader(open(cp, encoding="utf-8")))
line = next((r for r in rows if r and r[0].startswith("insufficient LiDAR support")), None)
ok(line is not None and line[1] == str(exp_blank), f"the CSV says how many dots fell where the network could not tell ({line})")
cp2 = os.path.join(TMP, "dots2.csv")
dp.write_csv(cp2, 0.1)
ok(not any(r and r[0].startswith("insufficient") for r in csv.reader(open(cp2, encoding="utf-8"))), "and says nothing of it for a network that does not say it")

print("--- the report")
rep = wr.build(dt, 0.1, now="2026-01-01 00:00")
ok(rep["unanswered"] == exp_blank and rep["dots"] == s["dots"], "the report has the answered and the unanswered dots")
txt = " ".join(rep["findings"])
ok("insufficient LiDAR support" in txt and f"{exp_blank:,} more dots" in txt and "none of the numbers above" in txt and "blanking more" in txt, f"the findings say it, with the caution that blanking lowers the error: {[f for f in rep['findings'] if 'insufficient' in f][0][:140]}")
rp = wr.build(dp, 0.1, now="2026-01-01 00:00")
ok(rp["unanswered"] == 0 and "insufficient" not in " ".join(rp["findings"]), "no such sentence for a network that answered every dot")

print("--- the box test")
W, H = 320, 240
left, right = (30, 60, 110, 140), (200, 60, 280, 140)          # the middle half of the first is in cells 4..12 across, of the second 22..30
ok(wtl.box_answer(m0, left, W, H) == 3.0, "a box whose middle is in the supported half gets the network's distance")
ok(wtl.box_answer(m0, right, W, H) is None, "a box whose middle is in the blank half has no distance: insufficient LiDAR support")
mixed = (100, 60, 220, 140)
ok(wtl.box_answer(m0, mixed, W, H) == 3.0, "a box that is half in each takes the median of the cells that were answered")
src = lambda path: ([("a", 0.9) + left + (None,), ("b", 0.8) + right + (None,)], (W, H))        # noqa: E731
pred = wtl.MapOnBoxes(src, type("M", (), {"map_for_picture": lambda self, p: m0})(), 0.5)
out = pred("x.jpg")
ok([o[6] for o in out] == [3.0, None], f"the run gives the first box its distance and the second none ({[o[6] for o in out]})")

print("--- the picture")
heat = m0.astype(np.float64)
img = wtl.compose((24, 32), None, heat, 20.0)
ok(tuple(img[5, 25]) == (255, 255, 255) and tuple(img[5, 5]) != (255, 255, 255), "the heat map shows the blank cells white (not the no-data grey)")
ok(tuple(img[5, 25]) != tuple(lv._GREY.astype(np.uint8)), "which is not the colour of 'no data'")
ok(lv.has_blank(heat) and not lv.has_blank(np.full((3, 3), 5.0)) and not lv.has_blank(None), "the viewer can tell whether a map has blank cells")
ok(wtl.dot_errors(m0, np.array([100, 300]), np.array([100, 100]), np.array([3.0, 3.0]), W, H, 20.0)[1] != wtl.dot_errors(m0, np.array([100, 300]), np.array([100, 100]), np.array([3.0, 3.0]), W, H, 20.0)[1], "the error of a dot in a blank cell is NaN, not a number")

shutil.rmtree(TMP, ignore_errors=True)
print("\n" + ("ALL OK" if not FAILS else f"{len(FAILS)} FAILED:\n  " + "\n  ".join(FAILS)))
sys.exit(1 if FAILS else 0)
