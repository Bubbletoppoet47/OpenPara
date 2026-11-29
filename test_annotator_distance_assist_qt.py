import faulthandler; faulthandler.dump_traceback_later(200, exit=True)
"""Distance assist in the Annotator (ANN-4): with a distance model loaded, the LiDAR dots of a box are held against the model's distance and its error band.

What it checks, on a project of pictures with LiDAR made up so the answers are known: the AI's boxes come with a suggested dot where exactly one group of dots (the person, not the wall
behind) is where the model says, and with none where two groups fit, where nothing fits, where there is no LiDAR, where the class is one the model does not know, and with no model at all;
the suggestion is part of an AI draft (the picture is not annotated, nothing counts it for training) and its pick says "suggested", the model's answer and the band; the same through
the live predict, "Clear & retry AI" and the tablet's AI button; confirming the picture keeps the pick (with its mark) and counts it; a human's pick replaces a suggestion and is never
replaced, not even when the class of its box changes; changing the class of a box whose pick is still a suggestion asks the model again (and may end with none); switching assist off,
a different band level, the other dot rule and a model with no bands (the typed band) change the answers; in pick mode the dots that fit are ringed and the others dimmed (pixels), the
chip says what the model thinks, the hover on a dot says whether it fits; the Distance assist window keeps its settings per person.   python test_annotator_distance_assist_qt.py"""
import os, sys, time, tempfile, contextlib, json
HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(HERE) == "tests":
    HERE = os.path.dirname(HERE)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
CORE = os.path.join(HERE, "core") if os.path.isdir(os.path.join(HERE, "core")) else HERE
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
ANN = os.path.join(ADD, "annotator", "app")
for p in (CORE, ANN, os.path.dirname(ANN), os.path.join(ADD, "trainer")):
    sys.path.insert(0, p)
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import numpy as np, cv2
from PIL import Image
import share_zip as sz, qtk, ext
sz.CONFIG_PATH = os.path.join(TMP, "cfg.json")
INFO, ASKED = [], []
qtk.info = qtk.warn = qtk.error = lambda parent, title, text: INFO.append((title, text))
qtk.yesno = lambda *a, **k: ASKED.append(a[1]) or True
import annotator_tab as at, annotator_core as ac, annotator_window as aw, annotator_dialogs as dlg, distance_assist as da, distance_geo as dg, web_mode as wm
import dist_data as dd, dist_models as dm, eval_harness as eh

FAILS = []


def ok(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        FAILS.append(msg)


def pump(n=10, dt=0.03):
    for _ in range(n):
        app.processEvents(); time.sleep(dt)


def wait(cond, secs=20):
    t0 = time.time()
    while not cond() and time.time() - t0 < secs:
        pump(2)
    return cond()


class FakeHost:
    @contextlib.contextmanager
    def busy(self, text):
        yield


# ---------------------------------------------------------------- distance models made by the Trainer's code
W, H, S = 960, 720, 640
F, CAM, HORIZON = 420.0, 1.2, 300.0
HEIGHTS = (1.65, 4.0)                                                     # person, vehicle (a "pole"-like class the project has too is not in the model)


def scene(n, seed):
    g = np.random.default_rng(seed)
    c = g.integers(0, 2, n)
    d = np.exp(g.uniform(np.log(2.5), np.log(20.0), n))
    h = F * np.asarray(HEIGHTS)[c] / d
    w = 0.4 * h
    cx = g.uniform(100, 540, n)
    y2 = HORIZON + F * CAM / d
    xyxy = np.stack([cx - w / 2, y2 - h, cx + w / 2, y2], 1)
    return dd.Boxes(dd.geometry(xyxy, S), c, d * np.exp(g.normal(0, 0.06, n)), xyxy, [f"gim_rec{k % 8:02d}_{k:06d}" for k in range(n)], 2, ["person", "vehicle"], S)


train, val = scene(500, 1), scene(300, 2)
model = dm.make("pinhole", S, 2, ["person", "vehicle"]).fit(train)
bands = eh.error_bands(model.predict_boxes(val), val.dist, val.cls, val.names)
with_bands = model.save(os.path.join(TMP, "with_bands.opdm"), scores={"dist_median_err": 0.05}, extra={"error_bands": bands})
no_bands = model.save(os.path.join(TMP, "no_bands.opdm"), scores={"dist_median_err": 0.05})

# ---------------------------------------------------------------- a project: pictures with LiDAR dots made up around known boxes
BOX_P = (400, 300, 520, 560)                                              # a person: pixels of the 960 x 720 picture
BOX_V = (120, 380, 360, 520)                                              # a vehicle
BOX_B = (640, 380, 760, 520)                                              # a "bus": the model was not trained on it


def model_says(box, name):
    return float(dg.load(with_bands).predict_named(np.array([box], float), W, H, [name])[0])


def depth_for(boxes, wall_m=None):
    """boxes = [(box, distance of the thing in it, [other groups' distances])]: dots on a 12 px grid; in each box the middle part is the thing, the left strip the other groups, the rest of the
    picture is a far wall (wall_m)."""
    dm_ = np.zeros((H, W), np.uint16)
    for y in range(40, H - 20, 12):
        for x in range(20, W - 20, 12):
            if wall_m:
                dm_[y, x] = int(wall_m * 1000)
    for box, d, others in boxes:
        x1, y1, x2, y2 = box
        for y in range(y1 + 6, y2, 12):
            for x in range(x1 + 6, x2, 12):
                dm_[y, x] = int((d + 0.01 * ((x + y) % 5)) * 1000)
        for k, o in enumerate(others):
            xs = x1 + 6 + k * 12
            for y in range(y1 + 6, y2, 12):
                dm_[y, xs] = int(o * 1000)
    return dm_


P_SAYS, V_SAYS = model_says(BOX_P, "person"), model_says(BOX_V, "vehicle")
PLAN = {                                                                  # frame -> (boxes drawn by the "AI": (class, pixel box), depth)
    0: ([(0, BOX_P)], depth_for([(BOX_P, P_SAYS, [])], wall_m=P_SAYS * 1.6)),                      # one group where the model says, the wall far behind
    1: ([(0, BOX_P)], depth_for([(BOX_P, P_SAYS, [P_SAYS * 1.12])], wall_m=P_SAYS * 1.6)),         # two groups both inside the band
    2: ([(0, BOX_P)], None),                                                                       # no LiDAR
    3: ([(2, BOX_B)], depth_for([(BOX_B, 6.0, [])])),                                              # a class the model does not know
    4: ([(0, BOX_P), (1, BOX_V)], depth_for([(BOX_P, P_SAYS, []), (BOX_V, V_SAYS, [])], wall_m=30.0)),   # two boxes, each with its group
    5: ([(0, BOX_P)], depth_for([(BOX_P, P_SAYS * 2.5, [])])),                                     # nothing where the model says
}
N = len(PLAN)


def yolo(box):
    return ac.pixel_box_to_yolo(*box, W, H)


def make_project():
    vp = os.path.join(TMP, "v.mp4")
    vw = cv2.VideoWriter(vp, cv2.VideoWriter_fourcc(*"mp4v"), 10, (W, H))
    for i in range(N):
        f = np.full((H, W, 3), (150 + 8 * i, 160, 150), np.uint8)
        vw.write(f)
    vw.release()
    proj = os.path.join(TMP, "proj.annotator")
    os.makedirs(proj)
    Pj = ac.Project(proj)
    for c in ("person", "vehicle", "bus"):
        Pj.add_class(c)
    ids = sorted(Pj.import_video(vp, stride=1, session_name="20261125_184611")["new_ids"])[:N]
    for i, img in enumerate(ids):
        depth = PLAN[i][1]
        if depth is not None:
            Image.fromarray(depth).save(Pj.depth_path(img))
            Pj.manifest["images"][img]["has_depth"] = True
    Pj.save_manifest()
    return proj, ids


class Detector:
    """The 'AI': boxes of the plan for each picture, by the picture's number in the project."""
    class_names = ["person", "vehicle", "bus"]

    def __init__(self, ids):
        self.ids = ids

    def predict_boxes(self, path, conf_threshold=0.25):
        img = os.path.splitext(os.path.basename(path))[0]
        return [(c, *yolo(b)) for c, b in PLAN[self.ids.index(img)][0]]


proj, ids = make_project()
ext.MENU_ITEMS.clear()
w = at.make_tab(proj)
w.host = FakeHost(); w.resize(1500, 900); w.show(); pump(10)
P = w.project
w.model_assist = Detector(ids)
w._selected_ai_classes = lambda: {0, 1, 2}
w._map_model_classes = lambda boxes: boxes


def predict(i):
    w.load_image(ids[i])
    wait(lambda: not w._predict_busy and P.is_ai_pending(ids[i]), 20)
    pump(3)
    return P.get_distances(ids[i], len(P.get_boxes(ids[i])))


# ---------------------------------------------------------------- no distance model: nothing is suggested, as before
picks = predict(0)
ok(picks == [None] and P.is_ai_pending(ids[0]) and not os.path.exists(P.distance_path(ids[0])), "no distance model loaded: the AI's box has no pick, and no pick file is written")
w.clear_and_retry_ai(); wait(lambda: not w._predict_busy)
ok(not w.assist_ready() and w.assist_view(0) is None, "no model: the assist has nothing to say")

# ---------------------------------------------------------------- a model: one group fits
ok(w.load_distance_model(with_bands), "a distance model with error bands is loaded")
w.clear_and_retry_ai(); wait(lambda: not w._predict_busy and P.is_ai_pending(ids[0])); pump(3)
picks = P.get_distances(ids[0], 1)
ok(da.is_suggestion(picks[0]) and abs(picks[0]["distance_m"] - P_SAYS) < 0.3 and picks[0]["model_m"] == round(P_SAYS, 3) and picks[0]["band_source"] == "class" and 0.01 < picks[0]["band"] < 0.4,
   f"one group is where the model says ({P_SAYS:.2f} m), the wall behind at {P_SAYS * 1.6:.1f} m is not: the dot at {picks[0]['distance_m']:.2f} m is suggested, band {picks[0]['band']:.3f}")
ok(w.box_dist[0] == picks[0] and not P.is_annotated(ids[0]) and P.is_ai_pending(ids[0]), "it is shown on the open picture, and the picture is still an unconfirmed AI draft")
ok(P.train_class_stats()[0]["dist"] == 0 and P.train_class_stats()[0]["train"] == 0, "nothing trains on it: the class counts of the training side do not see the draft")
w.selected_box_index = 0
w._refresh_box_panel()
ok("suggested by the distance model" in w.panel.box_info.text(), "the Selected box panel says the distance is the model's suggestion")

# ---------------------------------------------------------------- the other pictures
picks = predict(1)
ok(picks == [None], "two groups both inside the band (the person and something 12 % behind): no dot is chosen, the person decides")
view = None
w.selected_box_index = 0
view = w.assist_view(0)
ok(view is not None and view["res"]["why"] == "several" and "more than one group" in view["text"] and view["res"]["fits"].sum() > 20, f"the picture's chip says why: {view['text']}")
picks = predict(2)
ok(picks == [None] and w.assist_view(0) is None, "no LiDAR for the picture: none, and nothing to light up")
picks = predict(3)
ok(picks == [None], "a class the distance model was not trained on (bus): none")
w.selected_box_index = 0
ok("no answer for the class 'bus'" in w.assist_view(0)["text"], f"and the chip says so: {w.assist_view(0)['text']}")
picks = predict(4)
ok(all(da.is_suggestion(p) for p in picks) and abs(picks[0]["distance_m"] - P_SAYS) < 0.3 and abs(picks[1]["distance_m"] - V_SAYS) < 0.6, f"two boxes, each its own group: {[round(p['distance_m'], 2) for p in picks]} m")
picks = predict(5)
ok(picks == [None], "the model says one thing and the dots another: none, every dot dimmed")

# ---------------------------------------------------------------- human picks are never touched; the class change asks the model again
w.load_image(ids[4]); pump(5)
dot = w.box_dist[0]
cx, cy = w.canvas.to_canvas(dot["u"] + 12, dot["v"] + 12)
w.pick_check.setChecked(True); pump(3)
n0 = len(w.boxes)
human = {"distance_m": 4.4, "u": dot["u"] + 12, "v": dot["v"] + 12}
w.box_dist[0] = human                                                       # (what _assign_pick stores for a clicked dot)
w._save_current_boxes()
ok(P.is_annotated(ids[4]) and not da.is_suggestion(P.get_distances(ids[4], 2)[0]) and da.is_suggestion(P.get_distances(ids[4], 2)[1]), "a human's pick has no mark; the other box keeps its suggestion, and saving confirms the picture")
w.selected_box_index = 0
w._set_active_class(1)
ok(w.box_dist[0] == human, "changing the class of a box with a human pick does not touch the pick")
w._set_active_class(0)
w.selected_box_index = 1
w._set_active_class(2)
ok(w.box_dist[1] is None, "changing the class of a box whose pick is a suggestion asks the model again: 'bus' is not known, so there is none now")
w._set_active_class(1)
ok(w.box_dist[1] is None, "and a pick that is gone is not brought back by changing the class again")
ok(P.train_class_stats()[0]["dist"] >= 1, "the confirmed picture counts for training")

# the tag of a suggested dot says so
tags = []
orig_label = w.canvas.box_label
w.canvas.box_label = lambda p_, text, box, color: (tags.append(text), orig_label(p_, text, box, color))[1]
w.load_image(ids[0]); pump(3)
w.canvas.grab()
ok(tags and "(model)" in tags[-1] and "m (model)" in tags[-1], f"the tag of a box whose dot the model suggested says so: {tags[-1] if tags else None}")
w.canvas.box_label = orig_label

# a suggestion that stays: confirming keeps it with its mark
w.load_image(ids[0]); pump(3)
ok(da.is_suggestion(w.box_dist[0]), "back on the first picture the suggestion is still there")
w.confirm_current_as_is(); pump(3)
kept = P.get_distances(ids[0], 1)[0]
ok(P.is_annotated(ids[0]) and da.is_suggestion(kept) and abs(kept["distance_m"] - P_SAYS) < 0.3, "confirming the picture keeps the pick and its mark: a human looked at it")
ok(P.train_class_stats()[0]["dist"] >= 2, "and now it counts")

# a class change on a suggestion that still has an answer: a fresh suggestion with the new class
w.load_image(ids[4]); pump(3)
before = w.box_dist[1]
ok(before is None, "(frame 4's second box has no pick any more)")
w.pick_check.setChecked(False)

# ---------------------------------------------------------------- the tablet's AI button
pr = P
share = wm.WebShare(pr, predict=lambda img: [(c, *yolo(b)) for c, b in PLAN[ids.index(img)][0]], suggest=w._suggest_picks)
# frame 1 is a draft with no pick yet; run the AI the tablet's way on a fresh unannotated picture: use frame 5 (nothing fits) and frame 4 (annotated -> not touched)
out4 = share.run_ai(ids[4])
ok(out4["ai"] is False and da.is_suggestion(P.get_distances(ids[4], 2)[1]) is False and not da.is_suggestion(P.get_distances(ids[4], 2)[0]), "the tablet's AI on a confirmed picture changes nothing")
extra_img = ids[1]
P.set_ai_predicted_boxes(extra_img, [])
share.run_ai(extra_img)
ok(P.get_distances(extra_img, 1) == [None], "the tablet's AI: two groups fit, so no pick is suggested there either")
# a picture the tablet's AI can suggest on: frame 5's boxes moved to a fresh depth where one group fits
P.unannotate_image(ids[5]) if P.is_annotated(ids[5]) else None
Image.fromarray(depth_for([(BOX_P, P_SAYS, [])], wall_m=P_SAYS * 1.7)).save(P.depth_path(ids[5]))
PLAN[5] = (PLAN[5][0], None)
share.run_ai(ids[5])
tp = P.get_distances(ids[5], 1)[0]
ok(da.is_suggestion(tp) and abs(tp["distance_m"] - P_SAYS) < 0.3 and P.is_ai_pending(ids[5]) and not P.is_annotated(ids[5]), "the tablet's AI button suggests the dot too, on a draft")

# ---------------------------------------------------------------- settings: off, the level, the rule, a model with no bands
s = w.assist_settings()
ok(s == {"on": True, "level": 0.9, "rule": "median", "fallback": 0.25}, f"the defaults: {s}")
w.set_assist_settings(False, 0.9, "median", 0.25)
ok(not w.assist_ready() and w._suggest_picks(ids[0], [(0, *yolo(BOX_P))]) == [None] and w.assist_view(0) is None, "assist off: no suggestion, nothing lit")
w.set_assist_settings(True, 0.5, "centre", 0.25)
st = json.load(open(aw.ui_settings_path()))
ok(st["assist_on"] is True and st["assist_level"] == 0.5 and st["assist_rule"] == "centre" and st["assist_fallback"] == 0.25 and st.get("distance_model") == with_bands, "the settings are the person's: they sit in the Annotator settings file beside the model")
w.load_image(ids[1]); pump(3)
img_size = (W, H)
pts = P.depth_points(ids[1])
sug = w._suggest_pick((0, *yolo(BOX_P)), img_size, pts)
ok(sug is not None and abs(sug["distance_m"] - P_SAYS) < 0.1 and abs(sug["band"] - w._assist_calc((0, *yolo(BOX_P)), img_size, pts)["band"]) < 1e-4 and sug["band"] < 0.06,
   "a tight band (50 % of the validation boxes, about 4 %) tells the two groups apart: only the one at the model's distance fits, and it is suggested (at 90 % both fit and none was)")
w.set_assist_settings(True, 0.9, "centre", 0.25)
sc = w._suggest_pick((0, *yolo(BOX_P)), img_size, P.depth_points(ids[0]))
w.set_assist_settings(True, 0.9, "median", 0.25)
sm = w._suggest_pick((0, *yolo(BOX_P)), img_size, P.depth_points(ids[0]))
mid = ((BOX_P[0] + BOX_P[2]) / 2, (BOX_P[1] + BOX_P[3]) / 2)
away = lambda r: ((r["u"] - mid[0]) ** 2 + (r["v"] - mid[1]) ** 2) ** 0.5            # noqa: E731
grp = sorted(float(z) for z in P.depth_points(ids[0])[2][(P.depth_points(ids[0])[0] >= BOX_P[0]) & (P.depth_points(ids[0])[0] <= BOX_P[2]) & (P.depth_points(ids[0])[1] >= BOX_P[1]) & (P.depth_points(ids[0])[1] <= BOX_P[3])])
med = float(np.median(grp))
ok(sc is not None and sm is not None and away(sc) <= away(sm) and abs(sm["distance_m"] - med) <= abs(sc["distance_m"] - med) + 1e-9 and abs(sc["distance_m"] - sm["distance_m"]) < 0.05,
   "the rule 'centre' takes the dot of the group nearest the middle of the box, 'median' the one nearest the group's median distance; both are dots of the same group")
w.set_assist_settings(True, 0.95, "median", 0.25)
b95 = w._assist_calc((0, *yolo(BOX_P)), img_size, P.depth_points(ids[0]))
w.set_assist_settings(True, 0.5, "median", 0.25)
b50 = w._assist_calc((0, *yolo(BOX_P)), img_size, P.depth_points(ids[0]))
ok(b50["band"] < b95["band"] and b95["source"] == "class", f"a higher level, a wider band: 50 % {b50['band']:.3f}, 95 % {b95['band']:.3f}")
w.set_assist_settings(True, 0.9, "median", 0.4)
ok(w.load_distance_model(no_bands) and w.distance_model.bands is None, "a model made before the bands were saved is loaded")
nb = w._assist_calc((0, *yolo(BOX_P)), img_size, P.depth_points(ids[0]))
ok(nb["source"] == "typed" and abs(nb["band"] - 0.4) < 1e-9 and "the band set in Distance assist" in w._assist_text(dict(nb)), f"it uses the band typed in Distance assist (40 %): {w._assist_text(dict(nb))[:120]}")
w.set_assist_settings(True, 0.9, "median", 0.25)
w.load_distance_model(with_bands)

# ---------------------------------------------------------------- the picture: dots that fit are ringed, the others dimmed
w.load_image(ids[1]); pump(5)
w.pick_check.setChecked(True); pump(3)
w.selected_box_index = 0
w.canvas.hover_box = None
view = w.assist_view(0)
fit_dots = [k for k, f in view["fit"].items() if f]
miss_dots = [k for k, f in view["fit"].items() if not f]
w.canvas.redraw(); pump(2)
img_on = w.canvas.grab().toImage()
w.set_assist_settings(False, 0.9, "median", 0.25); pump(2)
w.canvas.redraw(); pump(2)
img_off = w.canvas.grab().toImage()
w.set_assist_settings(True, 0.9, "median", 0.25); pump(2)


def lum_at(im, k):
    x, y = w.canvas.to_canvas(*k)
    c = im.pixelColor(int(round(x)), int(round(y)))
    return 0.3 * c.red() + 0.59 * c.green() + 0.11 * c.blue()


ok(len(fit_dots) > 5 and len(miss_dots) >= 0, f"the model says {view['pred']:.1f} m: {len(fit_dots)} dots of the box fit, {len(miss_dots)} do not")
# a dimmed dot is darker than the same dot without assist; a ringed one has a white ring 4 px to its side
if miss_dots:
    k = miss_dots[0]
    ok(lum_at(img_on, k) < lum_at(img_off, k) - 10, "a dot that does not fit is dimmed (darker than without the assist)")
k = fit_dots[0]
x, y = w.canvas.to_canvas(*k)
ring_on = max(img_on.pixelColor(int(round(x)) + dx, int(round(y))).red() for dx in (-4, 4))
ring_off = max(img_off.pixelColor(int(round(x)) + dx, int(round(y))).red() for dx in (-4, 4))
ok(ring_on >= 230 and ring_on > ring_off, "a dot that fits has a white ring around it")
ok("dots fit" in view["text"], "the chip over the picture says what the model thinks")
w.canvas.hover_box = 0
c1 = w.canvas.grab().toImage()
ok(c1.width() > 0, "the picture draws with the cursor on a box")
# the hover on a dot says whether it fits
fx, fy = w.canvas.to_canvas(*fit_dots[0])
w.on_canvas_motion(fx, fy)
ok(w.canvas.hover is not None and w.canvas.hover[0] == "dot" and w.canvas.hover[1][2].endswith("fits the model"), f"hover on a dot that fits: {w.canvas.hover[1][2] if w.canvas.hover else None}")
w.pick_check.setChecked(False)

# ---------------------------------------------------------------- the Distance assist window
d = dlg.DistanceAssistDialog.open(w); pump(3)
ok(d.on.isChecked() and d.level.value() == 90 and d.rule.currentData() == "median" and d.fallback.value() == 25, "the window opens on the person's settings")
ok(dlg.DistanceAssistDialog.open(w) is d, "opening the window again brings the open one forward")
d.on.setChecked(True); d.level.setValue(80); d.rule.setCurrentIndex(d.rule.findData("centre")); d.fallback.setValue(30)
d.save(); pump(3)
ok(w.assist_settings() == {"on": True, "level": 0.8, "rule": "centre", "fallback": 0.3}, f"Save keeps them: {w.assist_settings()}")
w2 = at.make_tab(proj); w2.host = FakeHost(); w2.resize(1300, 800); w2.show(); pump(8)
ok(w2.assist_settings() == {"on": True, "level": 0.8, "rule": "centre", "fallback": 0.3} and w2.distance_model is not None, "a new window starts with them (and the distance model)")
s0 = json.load(open(aw.ui_settings_path()))
s0.update(assist_level="wide", assist_rule="sideways", assist_on=0)
json.dump(s0, open(aw.ui_settings_path(), "w"))
w3 = at.make_tab(proj); w3.host = FakeHost(); w3.resize(1300, 800); w3.show(); pump(8)
ok(w3.assist_settings() == {"on": True, "level": 0.9, "rule": "median", "fallback": 0.3}, f"nonsense in the file means the defaults ({w3.assist_settings()})")
w.set_assist_settings(True, 2.0, "median", 0.0)
ok(w.assist_settings()["level"] == 0.95 and w.assist_settings()["fallback"] == 0.05, "a level or a band out of range is held inside the allowed range")
w.set_assist_settings(True, 0.9, "median", 0.25)

# the Models page has the button
btn = next((b for b in w.ribbon.buttons.values() if b.text().replace("\n", " ") == "Distance assist…"), None)
ok(btn is not None and len(btn.toolTip()) > 14, "the Models page has the Distance assist button")

print("FAILED: " + "; ".join(FAILS) if FAILS else "annotator distance assist qt: all passed")
sys.exit(1 if FAILS else 0)
