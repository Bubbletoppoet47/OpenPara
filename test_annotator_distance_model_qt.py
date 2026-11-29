import faulthandler; faulthandler.dump_traceback_later(170, exit=True)
"""The Annotator and a distance model of the Trainer (a .opdm file): Models tab > Load distance model, and the Analyse tab running a detector and a distance model as a pair.

What it checks: the Models page has the Load distance model button (with a menu) and the status bar says there is none; a model file is loaded, the status bar and its hover text say what
it is and which classes of the project it knows nothing about; it is kept in the person's settings and a new window loads it again, silently; a file that is not a distance model is refused
and the loaded one stays; a gradient-boosting file (a pickle) asks first, is refused on No, and when trusted is remembered for that very file only (a changed file asks again, and a start-up
never asks); Remove forgets it (also at the next start); in the Analyse tab the Distance model box lists the model's own distance, the loaded file and Choose a file, the loaded one is chosen
until the person picks another; a run with a detector that only finds boxes and a distance model gives the distances of the distance model, box by box, by class name; a class the distance
model does not know gets no distance and the note says so; the detector's own distance is not used when a distance model is chosen; a boosting file that was never trusted stops the run
with a plain message; a run with "the model's own distance" is as before.   python test_annotator_distance_model_qt.py"""
import os, sys, tempfile, time, json, contextlib, types
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
ANN = os.path.join(HERE, "addons_src", "annotator", "app")
for p in (HERE, ANN, os.path.dirname(ANN), os.path.join(HERE, "addons_src", "trainer")):
    sys.path.insert(0, p)
from PyQt6.QtWidgets import QApplication, QFileDialog
app = QApplication([])
import numpy as np
import share_zip as sz, qtk, ext
sz.CONFIG_PATH = os.path.join(TMP, "cfg.json")
INFO, ASKED = [], []
for n in ("info", "warn", "error"):
    setattr(qtk, n, lambda parent, title, text, _n=n: None if title == "Download models" else INFO.append((_n, title, text)))
YES = {"answer": True}
qtk.yesno = lambda parent, title, text, default_no=False: ASKED.append(title) or YES["answer"]
qtk.ask_string = lambda *a, **k: "Tester"
import annotator_tab as at, annotator_window as aw, annotator_analysis as aa, annotator_analyse as ana, distance_geo as dg
import dist_data as dd, dist_models as dm

FAILS = []


def ok(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def pump(n=10, dt=0.03):
    for _ in range(n):
        app.processEvents(); time.sleep(dt)


def wait_run(A):
    for _ in range(400):
        app.processEvents()
        if not A.running:
            pump(3)
            return
        time.sleep(0.05)
    raise AssertionError("the analysis did not finish")


class FakeHost:
    @contextlib.contextmanager
    def busy(self, text):
        yield


# ---------------------------------------------------------------- model files made by the Trainer's own code
S, F, CAM, HORIZON = 640, 420.0, 1.2, 300.0


def scene(n, seed, heights=(1.7, 3.4)):
    rng = np.random.default_rng(seed)
    cls = rng.integers(0, len(heights), n)
    d = np.exp(rng.uniform(np.log(2.5), np.log(20.0), n))
    h = F * np.asarray(heights)[cls] / d
    w = 0.4 * h
    cx = rng.uniform(100, 540, n)
    y2 = HORIZON + F * CAM / d
    xyxy = np.stack([cx - w / 2, y2 - h, cx + w / 2, y2], 1)
    names = [f"gim_rec{r:02d}_{k:06d}" for k, r in enumerate(rng.integers(0, 8, n))]
    return dd.Boxes(dd.geometry(xyxy, S), cls, d * np.exp(rng.normal(0, 0.05, n)), xyxy, names, len(heights), ["person", "vehicle"], S)


train = scene(500, 1)
pin = dm.make("pinhole", S, 2, ["person", "vehicle"]).fit(train)
pin_path = pin.save(os.path.join(TMP, "pinhole.opdm"), scores={"dist_median_err": 0.06})
loglin = dm.make("loglinear", S, 2, ["person", "vehicle"]).fit(train)
loglin_path = loglin.save(os.path.join(TMP, "loglin.opdm"), scores={"dist_median_err": 0.05})
boost = dm.make("boosting", S, 2, ["person", "vehicle"]).fit(train, folds=3, learning_rates=(0.1,), depths=(2,), max_iter=20)
boost_path = boost.save(os.path.join(TMP, "boost.opdm"))
junk = os.path.join(TMP, "junk.opdm")
open(junk, "w").write("{}")


def window():
    ext.MENU_ITEMS.clear()
    w = at.make_tab(None)
    w.host = FakeHost(); w.resize(1300, 800); w.show(); pump(5)
    return w


# ---------------------------------------------------------------- the button, and nothing loaded
w = window()
btn = next((b for b in w.ribbon.buttons.values() if b.text().replace("\n", " ") == "Load distance model"), None)
ok(w.distance_model is None and w.dist_status.text() == "No distance model", f"the status bar says there is no distance model ({w.dist_status.text()})")
acts = [a.text() for a in w.dist_menu.actions()]
ok(acts == ["Load a distance model file…", "Remove the distance model"] and not w.dist_menu.actions()[1].isEnabled(), f"the Load distance model menu: {acts}, Remove is greyed")
ok(btn is not None and btn.menu() is w.dist_menu and len(btn.toolTip()) > 14, "the Models page has the Load distance model button, with its menu and a hover tip")
for c in ("person", "vehicle", "pole"):
    w.project.add_class(c)

# ---------------------------------------------------------------- load one
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (pin_path, ""))
ok(w.load_distance_model() and w.distance_model is not None and w.distance_model.family == "pinhole", "a model file is loaded from the file dialog")
ok(w.dist_status.text() == "Distance: formula d = k / height" and "median error 6.0 %" in w.dist_status.toolTip() and pin_path in w.dist_status.toolTip(), f"the status bar says what it is: {w.dist_status.text()}")
ok("No distance for the classes: pole" in w.dist_status.toolTip(), "and its hover text says the project's class 'pole' gets no distance from it")
ok(w.distance_unknown_classes() == ["pole"] and w.distance_unknown_classes(["Person", "bus"]) == ["bus"], "distance_unknown_classes() names the classes it was not trained on")
ok(w.dist_menu.actions()[1].isEnabled(), "Remove is now available")
ok(json.load(open(aw.ui_settings_path()))["distance_model"] == pin_path, "the person's settings keep the file")
ok(not ASKED, "a plain model asks nothing")

# ---------------------------------------------------------------- a file that is no distance model; the loaded one stays
INFO.clear()
ok(not w.load_distance_model(junk) and INFO and INFO[-1][1] == "Not a distance model" and w.distance_model.path == pin_path, "a file that is not a distance model is refused, and the loaded model stays")
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: ("", ""))
ok(not w.load_distance_model() and w.distance_model.path == pin_path, "cancelling the file dialog changes nothing")

# ---------------------------------------------------------------- a new window loads it again, silently
w2 = window()
ok(w2.distance_model is not None and w2.distance_model.path == pin_path and w2.dist_status.text() == "Distance: formula d = k / height", "a new window loads the kept model by itself")
ok(not ASKED and not INFO[1:], "and shows no question and no message")

# ---------------------------------------------------------------- a pickle asks; the answer is kept for that file only
YES["answer"] = False
ok(not w2.load_distance_model(boost_path) and ASKED == ["Trust this file?"] and w2.distance_model.path == pin_path, "a boosting file (a pickle) asks first; No leaves the loaded model as it was")
YES["answer"] = True
ASKED.clear()
ok(w2.load_distance_model(boost_path) and w2.distance_model.family == "boosting" and ASKED == ["Trust this file?"], "and Yes loads it")
ASKED.clear()
ok(w2.distance_file_trusted(boost_path) and not w2.distance_file_trusted(pin_path), "trust is kept for that file, not for others")
w3 = window()
ok(w3.distance_model is not None and w3.distance_model.family == "boosting" and not ASKED, "a new window loads the trusted pickle without asking")
with open(boost_path, "a") as f:                                       # the file changes: it is not the file that was trusted
    f.write("\n")
w4 = window()
ok(w4.distance_model is None and not ASKED and w4.dist_status.text() == "No distance model", "a changed file is not opened at start-up (and nothing is asked then)")
ASKED.clear()
ok(w4.load_distance_model(pin_path) and not ASKED, "loading a plain model again")

# ---------------------------------------------------------------- remove
w4.remove_distance_model()
ok(w4.distance_model is None and w4.dist_status.text() == "No distance model" and "distance_model" not in json.load(open(aw.ui_settings_path())), "Remove forgets it, and the settings too")
w5 = window()
ok(w5.distance_model is None, "a new window starts with none")
w5.load_distance_model(pin_path)

# ---------------------------------------------------------------- the Analyse tab: a pair
A = w5.analyse
P = A.panel
items = [(P.dist_combo.itemText(i), P.dist_combo.itemData(i)) for i in range(P.dist_combo.count())]
ok([t for t, _d in items] == [ana.OWN_DISTANCE, "pinhole.opdm", "Choose a file…"] and P.dist_combo.currentData() == pin_path, f"the Distance model box: {[t for t, _d in items]}, the loaded model is the one chosen")

sess = aa.make_demo_session(os.path.join(TMP, "dataset", "20261125_184611"))
ok(A.open_session(sess), "a recorded session is open")
W0, H0 = aa.DEMO_W, aa.DEMO_H


class Detector:
    """A detector that only finds boxes (no distance), with classes 0 = person, 1 = vehicle, 2 = cat."""
    class_names = ["person", "vehicle", "cat"]

    def __init__(self, path):
        self.path = path

    def predict_boxes(self, image_path, conf_threshold=0.25):
        return [(0, 0.30, 0.60, 0.10, 0.40), (1, 0.70, 0.65, 0.20, 0.30), (2, 0.50, 0.50, 0.10, 0.10)]

    def describe(self):
        return "fake detector"


class OwnDistance(Detector):
    def predict_detections(self, image_path, conf_threshold=0.25):
        return [(c, xc, yc, bw, bh, 0.9, 7.0) for (c, xc, yc, bw, bh) in self.predict_boxes(image_path)]


fake = types.ModuleType("gimble_assist")
fake.GimbleAssist = OwnDistance
fake.HelperAssist = Detector
sys.modules["gimble_assist"] = fake
pt = os.path.join(TMP, "det.pt"); open(pt, "wb").write(b"x")
w5._inserted["Trained: detector"] = {"label": "Trained: detector", "path": pt, "kind": "helper"}
w5._inserted["Trained: own"] = {"label": "Trained: own", "path": pt, "kind": "scratch"}
w5._refresh_ai_choices([]); pump(3)
A.predictor_for = A._default_predictor


def expected(model, names):
    boxes = [(0.30, 0.60, 0.10, 0.40), (0.70, 0.65, 0.20, 0.30), (0.50, 0.50, 0.10, 0.10)]
    xyxy = np.array([[(xc - bw / 2) * W0, (yc - bh / 2) * H0, (xc + bw / 2) * W0, (yc + bh / 2) * H0] for xc, yc, bw, bh in boxes])
    return model.predict_named(xyxy, W0, H0, names)


A.panel.model_combo.setCurrentText("Trained: detector")
A.run(); wait_run(A)
dets = A.analysis.frames[0].dets
want = expected(dg.load(pin_path), ["person", "vehicle", "cat"])
ok(not A.running and len(dets) == 3 and abs(dets[0].pred - want[0]) < 1e-9 and abs(dets[1].pred - want[1]) < 1e-9, f"a detector that gives only boxes and the loaded distance model: distances {[None if d.pred is None else round(d.pred, 2) for d in dets]}")
ok(dets[2].pred is None and "cat" in A.panel.model_note.text() and "pinhole.opdm" in A.panel.model_note.text(), f"a class the distance model does not know gets no distance, and the note says so: {A.panel.model_note.text()}")

A.panel.model_combo.setCurrentText("Trained: own")
A.run(); wait_run(A)
dets = A.analysis.frames[0].dets
ok(all(abs(d.pred - w) < 1e-9 for d, w in zip(dets[:2], want[:2])) and all(abs(d.pred - 7.0) > 1e-6 for d in dets[:2]), "a detector with its own distance: the chosen distance model's numbers are used, not the detector's 7.0 m")

# the detector's own distance, when asked for
A.set_distance_choice(None)
ok(A.panel.dist_combo.currentData() is None and A.analysis is None, "choosing the model's own distance")
A.run(); wait_run(A)
ok(all(abs(d.pred - 7.0) < 1e-9 for d in A.analysis.frames[0].dets) and "gives a distance" in A.panel.model_note.text(), "runs as before: the detector's own distance")
A.panel.model_combo.setCurrentText("Trained: detector")
A.run(); wait_run(A)
ok(all(d.pred is None for d in A.analysis.frames[0].dets) and "no distance" in A.panel.model_note.text(), "and a detector with no distance gives none (as before)")

# another file, picked in the Analyse tab
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (loglin_path, ""))
A.set_distance_choice(ana.CHOOSE_FILE)
ok(A.dist_path == loglin_path and A.panel.dist_combo.currentData() == loglin_path and "loglin.opdm" in [A.panel.dist_combo.itemText(i) for i in range(A.panel.dist_combo.count())], "Choose a file adds a distance model to the box and picks it")
A.run(); wait_run(A)
ok(abs(A.analysis.frames[0].dets[0].pred - expected(dg.load(loglin_path), ["person", "vehicle", "cat"])[0]) < 1e-9, "and the run uses that one")
INFO.clear()
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (junk, ""))
A.set_distance_choice(ana.CHOOSE_FILE)
ok(INFO and INFO[-1][1] == "Not a distance model" and A.dist_path == loglin_path, "a file that is no distance model is refused there too, and the choice stays")

# a pickle that was never trusted stops the run with a plain message
other = dm.make("boosting", S, 2, ["person", "vehicle"]).fit(train, folds=3, learning_rates=(0.1,), depths=(2,), max_iter=20)
other_path = other.save(os.path.join(TMP, "other_boost.opdm"))
A.dist_extra.append(other_path)
A.set_distance_choice(other_path)
INFO.clear()
A.run(); wait_run(A)
ok(INFO and INFO[-1][1] == "Analysis failed" and "trust" in INFO[-1][2] and not A.running, f"a pickle that was never trusted: the run stops and says how to trust it ({INFO[-1][2][:70]})")

# the example still works with no model files
A.set_distance_choice(None)
A.example(); wait_run(A)
ok(A.analysis is not None and A.analysis.finished and A.analysis.model == ana.DEMO_LABEL, "the made-up example still runs")

print("FAILED: " + "; ".join(FAILS) if FAILS else "annotator distance model qt: all passed")
sys.exit(1 if FAILS else 0)
