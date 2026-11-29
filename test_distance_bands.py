import faulthandler; faulthandler.dump_traceback_later(120, exit=True)
"""Error bands of a distance model (the Trainer saves them, the Annotator reads them): eval_harness.error_bands / band_value / bands_text, the .opdm file, and distance_geo's reader.

What it checks: the bands of a made-up set of boxes equal quantiles worked out by hand (all boxes, and each class by itself, relative error |predicted - labelled| / labelled); a class with
fewer than 20 validation boxes has no band of its own and gets the band of all boxes (and says so); a level between two stored ones is read off linearly, one outside them gets the nearest
stored value; names match without caring for case or spaces; boxes with no usable label or answer are left out; a model saved with bands keeps them in its file, the head of the file
(what the Trainer's window lists) has them, the model loads again, and the Annotator's numpy-only reader returns the same numbers as the Trainer's code for every class and level; an older
file with no bands gives a typed fallback (or nothing); the lines of text read as the window and the log show them.   python test_distance_bands.py"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ADD = os.path.join(HERE, "addons_src")
APP, TRN = os.path.join(ADD, "annotator", "app"), os.path.join(ADD, "trainer")
sys.path.insert(0, TRN)
sys.path.insert(0, APP)
import numpy as np

import dist_data as dd
import dist_models as dm
import distance_geo as dg
import eval_harness as eh

FAILS = []
TMP = tempfile.mkdtemp()


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


# ---------------------------------------------------------------- made-up errors worked out by hand
rng = np.random.default_rng(3)
n_a, n_b, n_c = 300, 120, 7                                           # three classes; the third has too few boxes for a band of its own
true = np.concatenate([rng.uniform(2, 20, n_a), rng.uniform(2, 20, n_b), rng.uniform(2, 20, n_c)])
cls = np.concatenate([np.zeros(n_a, int), np.ones(n_b, int), np.full(n_c, 2)])
spread = np.where(cls == 0, 0.05, np.where(cls == 1, 0.20, 0.50))      # class 1 is far less certain than class 0
pred = true * (1 + rng.normal(0, 1, len(true)) * spread)
pred = np.clip(pred, 0.3, None)
names = ["person", "vehicle", "cat"]
bands = eh.error_bands(pred, true, cls, names)
r = np.abs(pred - true) / true
ok(bands["kind"] == "relative" and bands["source"] == "validation" and bands["levels"] == list(eh.BAND_LEVELS) and bands["min_boxes"] == 20, "the bands say what they are and the levels they hold")
want_all = [round(float(v), 5) for v in np.quantile(r, eh.BAND_LEVELS)]
ok(bands["all"]["n"] == len(true) and bands["all"]["values"] == want_all, f"all boxes: {bands['all']['values']} = the quantiles of the relative errors")
for k, nm in enumerate(names):
    want = [round(float(v), 5) for v in np.quantile(r[cls == k], eh.BAND_LEVELS)]
    ok(bands["classes"][nm]["n"] == int((cls == k).sum()) and bands["classes"][nm]["values"] == want, f"{nm}: n = {bands['classes'][nm]['n']}, the same as worked out by hand")
v90 = {nm: eh.band_value(bands, nm, 0.9) for nm in names}
ok(v90["person"][1] == "class" and v90["vehicle"][1] == "class" and v90["person"][0] < 0.2 < v90["vehicle"][0], f"two classes with different certainty get different bands: person {v90['person'][0]:.3f}, vehicle {v90['vehicle'][0]:.3f}")
ok(v90["cat"] == (eh.band_value(bands, None, 0.9)[0], "all") and v90["cat"][1] == "all", "a class with 7 validation boxes gets the band of all boxes, and the answer says so")
ok(eh.band_value(bands, "  PERSON ", 0.9) == v90["person"] and eh.band_value(bands, "bus", 0.9)[1] == "all", "names match without caring for case or spaces; a class that is not in the file gets the band of all boxes")

# ---------------------------------------------------------------- levels between and outside
lo, hi = bands["all"]["values"][3], bands["all"]["values"][4]          # 0.8 and 0.9
mid = eh.band_value(bands, None, 0.85)[0]
ok(abs(mid - (lo + hi) / 2) < 1e-12, "a level between two stored ones is read off linearly (85 % is half way between 80 % and 90 %)")
ok(eh.band_value(bands, None, 0.2)[0] == bands["all"]["values"][0] and eh.band_value(bands, None, 0.99)[0] == bands["all"]["values"][-1], "a level outside the stored ones gets the nearest stored value")
ok(all(a <= b for a, b in zip(bands["all"]["values"], bands["all"]["values"][1:])), "a higher level never has a smaller band")

# ---------------------------------------------------------------- boxes that cannot be used, no boxes, one class
bad_pred, bad_true = pred.copy(), true.copy()
bad_pred[0], bad_true[1], bad_true[2] = np.nan, 0.0, -3.0
b2 = eh.error_bands(bad_pred, bad_true, cls, names)
ok(b2["all"]["n"] == len(true) - 3 and b2["classes"]["person"]["n"] == n_a - 3, "a box with no answer or no usable label is left out")
b0 = eh.error_bands(np.array([]), np.array([]), np.array([], int), names)
ok(b0["all"]["values"] is None and eh.band_value(b0, "person", 0.9) == (None, None) and eh.bands_text(b0)[0].endswith("no validation boxes"), "no validation boxes: no band, and it says so")
b1 = eh.error_bands(pred, true)
ok(b1["classes"] == {} and eh.band_value(b1, "person", 0.9) == eh.band_value(b1, None, 0.9) and b1["all"]["values"] == want_all, "with no class numbers there is the band of all boxes only")
ok(eh.band_value(None, "x", 0.9) == (None, None) and eh.band_value({}, "x", 0.9) == (None, None) and eh.bands_text(None) == [], "no bands in a file (an older one): nothing")

# ---------------------------------------------------------------- the lines of text
lines = eh.bands_text(bands)
ok(len(lines) == 4 and lines[0].startswith("all classes (427 boxes): 50 % within ") and "90 % within " in lines[0], f"the first line is for all classes: {lines[0]}")
ok(lines[1].startswith("person (300 boxes): 50 % within ") and lines[2].startswith("vehicle (120 boxes): "), f"then one line per class: {lines[1]}")
ok(lines[3] == "cat (7 boxes): too few for a band of its own, the band of all classes is used", lines[3])
ok(f"90 % within {eh.band_value(bands, 'person', 0.9)[0] * 100:.1f} %" in lines[1], "the number in the text is the number band_value gives")

# ---------------------------------------------------------------- a model file keeps them; the Annotator reads the same numbers
S, F, CAM, HORIZON = 640, 420.0, 1.2, 300.0


def scene(n, seed):
    g = np.random.default_rng(seed)
    c = g.integers(0, 2, n)
    d = np.exp(g.uniform(np.log(2.5), np.log(20.0), n))
    h = F * np.asarray((1.7, 3.4))[c] / d
    w = 0.4 * h
    cx = g.uniform(100, 540, n)
    y2 = HORIZON + F * CAM / d
    xyxy = np.stack([cx - w / 2, y2 - h, cx + w / 2, y2], 1)
    return dd.Boxes(dd.geometry(xyxy, S), c, d * np.exp(g.normal(0, 0.05, n)), xyxy, [f"gim_rec{k % 8:02d}_{k:06d}" for k in range(n)], 2, ["person", "vehicle"], S)


train, val = scene(500, 1), scene(220, 2)
model = dm.make("pinhole", S, 2, ["person", "vehicle"]).fit(train)
pv = model.predict_boxes(val)
vb = eh.error_bands(pv, val.dist, val.cls, val.names)
path = model.save(os.path.join(TMP, "with_bands.opdm"), scores={"dist_median_err": 0.06}, extra={"error_bands": vb})
head = dm.read_header(path)
ok(head["error_bands"] == vb, "the head of the file (what the Trainer's window lists, never a pickle) has the bands")
ok(dm.load(path).family == "pinhole", "and the model loads again as before")
g = dg.load(path)
same = all(abs(g.band(nm, lv)[0] - eh.band_value(vb, nm, lv)[0]) < 1e-12 and g.band(nm, lv)[1] == eh.band_value(vb, nm, lv)[1]
           for nm in ("person", "vehicle", "PERSON", "bus", None) for lv in (0.5, 0.63, 0.8, 0.85, 0.9, 0.95, 0.99))
ok(same, "the Annotator's numpy-only reader returns the Trainer's numbers for every class and level (to 1e-12), and the same source")
ok(g.bands == vb and "90 % of its validation boxes within " in g.describe(), f"the loaded model has them and describe() says it: {g.describe()}")
exp90 = float(np.quantile(np.abs(pv - val.dist) / val.dist, 0.9))
ok(abs(g.band(None, 0.9)[0] - exp90) < 1e-4, f"nine validation boxes in ten are within {g.band(None, 0.9)[0] * 100:.1f} % ({exp90 * 100:.1f} % worked out directly)")

# ---------------------------------------------------------------- an older file
old = model.save(os.path.join(TMP, "old.opdm"), scores={"dist_median_err": 0.06})
go = dg.load(old)
ok(go.bands is None and go.band("person", 0.9) == (None, None) and go.band("person", 0.9, fallback=0.25) == (0.25, "typed") and "validation boxes within" not in go.describe(),
   "an older file has no bands: nothing, or the typed fallback (and its text does not claim one)")
d = json.load(open(old))
d["error_bands"] = "nonsense"
json.dump(d, open(old, "w"))
ok(dg.load(old).bands is None, "a band that is not a table is ignored")

print("FAILED: " + "; ".join(FAILS) if FAILS else "distance bands: all passed")
sys.exit(1 if FAILS else 0)
