import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
"""distance_geo.py: the Annotator reads the Trainer's distance-only models (.opdm files) with numpy alone, and gets the same numbers the Trainer's own code gets.

What it checks: a model of every kind (the formula with one class and with two, log-linear with and without the width, k nearest neighbours, a Gaussian process, a neural network of three
recipes among them batch normalisation, gradient boosting) is fitted and saved by the Trainer's code (dist_models.py), read again by distance_geo.py, and answers the same distances for
the same boxes (to 1e-9), from the letterboxed numbers and from boxes in the pixels of the original picture; reading everything but boosting imports neither PyTorch nor scikit-learn
(the module is run alone in a fresh Python); a file that holds a pickle is refused unless the caller trusts it; classes are matched by name (any order, any case) and a class the model
was not trained on gets nan; a file that is not a distance model, or a kind this version does not know, is refused with a plain message.   python test_distance_geo.py"""
import json
import os
import subprocess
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

FAILS = []
TMP = tempfile.mkdtemp()
S = 640
F, CAM, HORIZON = 420.0, 1.2, 300.0


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def scene(n, seed, heights=(1.7,), recordings=8):
    rng = np.random.default_rng(seed)
    cls = rng.integers(0, len(heights), n)
    d = np.exp(rng.uniform(np.log(2.5), np.log(20.0), n))
    H = np.asarray(heights)[cls]
    h = F * H / d
    w = 0.4 * h
    cx = rng.uniform(100, 540, n)
    y2 = HORIZON + F * CAM / d
    xyxy = np.stack([cx - w / 2, y2 - h, cx + w / 2, y2], 1)
    label = d * np.exp(rng.normal(0, 0.06, n))
    rec = rng.integers(0, recordings, n)
    names = [f"gim_rec{r:02d}_{k:06d}" for k, r in enumerate(rec)]
    names_cls = ["person", "vehicle", "pole"][:len(heights)]
    return dd.Boxes(dd.geometry(xyxy, S), cls, label, xyxy, names, len(heights), names_cls, S)


def save_and_load(model, name, **kw):
    path = model.save(os.path.join(TMP, name + dm.EXT), scores={"dist_median_err": 0.081, "dist_within_20": 0.9, "dist_mae_m": 0.7})
    return path, dg.load(path, **kw)


def same(a, b, tol=1e-9):
    a, b = np.asarray(a, float), np.asarray(b, float)
    return a.shape == b.shape and float(np.max(np.abs(a - b))) <= tol


train1, val1 = scene(600, 1), scene(250, 2)
train2, val2 = scene(700, 3, heights=(1.7, 3.4)), scene(250, 4, heights=(1.7, 3.4))
W0, H0 = 1280, 720                                                       # the original picture; its boxes are moved into the 640 x 640 letterbox the models were trained on


def to_original(b):
    """The boxes of a Boxes (letterboxed pixels) back in the pixels of a 1280 x 720 picture."""
    r, left, top = dd.letterbox_params(W0, H0, S)
    xy = b.xyxy.copy()
    xy[:, [0, 2]] -= left
    xy[:, [1, 3]] -= top
    return xy / r


# ---------------------------------------------------------------- one model of every kind, written by the Trainer and read here
cases = []
cases.append(("pinhole, 1 class", dm.make("pinhole", S, 1, ["person"]).fit(train1), val1))
cases.append(("pinhole, 2 classes", dm.make("pinhole", S, 2, ["person", "vehicle"]).fit(train2), val2))
cases.append(("log-linear", dm.make("loglinear", S, 1, ["person"]).fit(train1), val1))
cases.append(("log-linear + width, 2 classes", dm.make("loglinear", S, 2, ["person", "vehicle"], use_width=True).fit(train2), val2))
cases.append(("k nearest neighbours (distance weights)", dm.make("knn", S, 2, ["person", "vehicle"]).fit(train2, k=7, weights="distance"), val2))
cases.append(("k nearest neighbours (uniform)", dm.make("knn", S, 1, ["person"]).fit(train1, k=5, weights="uniform"), val1))
cases.append(("Gaussian process", dm.make("gp", S, 2, ["person", "vehicle"]).fit(scene(220, 5, heights=(1.7, 3.4)), max_rows=220, restarts=0), val2))
for rung, label in ((0, "network, 1986 recipe (sigmoid, metres / 20)"), (6, "network, ReLU on ln d"), (8, "network, batch normalisation")):
    m = dm.make("mlp", S, 2, ["person", "vehicle"]).fit(train2, val=val2, rung=rung, epochs=12)
    cases.append((label, m, val2))
for label, model, val in cases:
    name = label.split(",")[0].split(" (")[0].replace(" ", "_") + str(len(os.listdir(TMP)))
    path, g = save_and_load(model, name)
    X = val.X()
    mine, theirs = g.answer(X), model.answer(X)
    ok(same(mine, theirs), f"{label}: the distances from the letterboxed numbers are the Trainer's ({np.max(np.abs(mine - theirs)):.2e})")
    xo = to_original(val)
    a = g.predict_m_orig(xo, W0, H0, val.cls)
    b = model.predict_m_orig(xo, W0, H0, val.cls)
    ok(same(a, b), f"{label}: and the same from boxes in the original picture ({np.max(np.abs(a - b)):.2e})")
    ok(g.family == model.family and g.nc == model.nc and g.names == model.names and g.imgsz == S, f"{label}: the file's kind, classes and size are read")

# ---------------------------------------------------------------- gradient boosting: only with trust
try:
    boost = dm.make("boosting", S, 1, ["person"])
    boost.fit(train1, folds=3, learning_rates=(0.1,), depths=(2,), max_iter=30)
    have_sk = True
except ImportError:
    have_sk = False
if have_sk:
    path, _ = None, None
    path = boost.save(os.path.join(TMP, "boost" + dm.EXT), scores={"dist_median_err": 0.07})
    ok(dg.needs_trust(path), "a boosting file says it holds a pickle")
    try:
        dg.load(path)
        ok(False, "a boosting file is refused without trust")
    except dg.UntrustedModel:
        ok(True, "a boosting file is refused without trust")
    g = dg.load(path, trust_pickle=True)
    ok(same(g.answer(val1.X()), boost.answer(val1.X())), "and with trust it answers the Trainer's numbers")
else:
    print("skip boosting: scikit-learn is not installed here")
ok(not any(dg.needs_trust(os.path.join(TMP, f)) for f in os.listdir(TMP) if f.endswith(dm.EXT) and not f.startswith("boost")), "no other kind holds a pickle")

# ---------------------------------------------------------------- numpy alone
files = [os.path.join(TMP, f) for f in sorted(os.listdir(TMP)) if f.endswith(dm.EXT) and not f.startswith("boost")]
code = ("import sys, json\nsys.path.insert(0, %r)\nimport distance_geo as dg\nimport numpy as np\n"
        "for p in json.loads(%r):\n    m = dg.load(p)\n    m.predict_m_orig(np.array([[100., 100., 140., 220.]]), 1280, 720, [0])\n"
        "bad = [n for n in ('torch', 'sklearn', 'scipy', 'PyQt6', 'cv2', 'ultralytics') if n in sys.modules]\nprint(json.dumps(bad))\n") % (APP, json.dumps(files))
r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
ok(r.returncode == 0 and json.loads(r.stdout.strip().splitlines()[-1]) == [], f"reading every kind but boosting imports no torch, scikit-learn, scipy, Qt or OpenCV ({(r.stdout + r.stderr).strip()[-200:]})")

# ---------------------------------------------------------------- classes by name
two_file = [p for p in files if "pinhole" in os.path.basename(p) and dg.read_header(p)["nc"] == 2][0]
g2 = dg.load(two_file)
ok(g2.class_numbers(["vehicle", "Person", " person ", "pole", "x"]) == [1, 0, 0, -1, -1], "classes are matched by name, whatever the case and the spaces at the ends")
xo = to_original(val2)
names_here = ["vehicle", "person"]                                        # a detector that numbers its classes the other way round
mine = g2.predict_named(xo, W0, H0, [names_here[1 - int(c)] for c in val2.cls])
ok(same(mine, g2.predict_m_orig(xo, W0, H0, val2.cls)), "a detector with its classes in another order gets the same distances (the match is by name)")
withbad = g2.predict_named(xo[:4], W0, H0, ["person", "pole", "vehicle", "cat"])
ok(np.isnan(withbad[1]) and np.isnan(withbad[3]) and not np.isnan(withbad[0]) and not np.isnan(withbad[2]), "a class the model was not trained on gets no distance (nan), the others do")
ok(len(g2.predict_named(np.zeros((0, 4)), W0, H0, [])) == 0, "no boxes: no answers, no error")
one_file = [p for p in files if "pinhole" in os.path.basename(p) and dg.read_header(p)["nc"] == 1][0]
g1 = dg.load(one_file)
ok(g1.class_numbers(["person", "vehicle"]) == [0, -1], "a model of one class answers for that class only")
d = json.load(open(one_file))
d["names"] = []
json.dump(d, open(one_file + "2", "w"))
ok(dg.load(one_file + "2").class_numbers(["a", "b"]) == [0, 0], "a model of one class with no name in its file answers for every class")

# ---------------------------------------------------------------- what the file says, and refusals
ok("formula" in g1.describe() and "median error 8.1 %" in g1.describe() and "person" in g1.describe(), f"describe() says the kind, the classes and the error: {g1.describe()}")
junk = os.path.join(TMP, "junk.opdm")
open(junk, "w").write("not json")
ok(dg.read_header(junk) is None and dg.read_header(os.path.join(TMP, "missing.opdm")) is None, "a file that is not a model, or is not there, has no header")
for bad, what in (({"format": "something-else"}, "another format"), ({"format": dg.FORMAT, "family": "quantum", "params": {}}, "a kind this version does not know")):
    p = os.path.join(TMP, "bad.opdm")
    json.dump(bad, open(p, "w"))
    try:
        dg.load(p)
        ok(False, f"{what} is refused")
    except ValueError as e:
        ok(True, f"{what} is refused: {e}")
try:
    dg.load(junk)
    ok(False, "a file that is not JSON is refused")
except ValueError:
    ok(True, "a file that is not JSON is refused")

print("FAILED: " + "; ".join(FAILS) if FAILS else "distance geo: all passed")
sys.exit(1 if FAILS else 0)
