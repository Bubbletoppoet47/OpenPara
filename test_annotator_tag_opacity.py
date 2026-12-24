import faulthandler; faulthandler.dump_traceback_later(120, exit=True)
"""The opacity of the name tag on each box of the Annotator (Annotate ribbon: Tag opacity, an entry with up and down arrows, 0 to 1).

What it checks: the entry is in the Annotate ribbon with the default 1 (the tag as it always was), range 0 to 1, a step of 0.1 per arrow click, and a typed number counts; the tag (its tab and
its text) is drawn at that opacity over the picture - solid at 1, half way between its colour and the picture at 0.5, not there at 0 - and the colours stay the same; the box's outline
is not changed by it; the value is kept in the person's settings (not in the project), a new window starts with it, and an unreadable settings file means 1."""
import os, sys, tempfile, time, json, contextlib
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
ANN = os.path.join(HERE, "addons_src", "annotator", "app")
for p in (HERE, ANN, os.path.dirname(ANN)):
    sys.path.insert(0, p)
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import numpy as np, cv2
import ext
import share_zip as sz
sz.CONFIG_PATH = os.path.join(TMP, "cfg.json")           # this test's own "who am I" file: the person's real one (~/.trash_annotator.json) is never read or written
json.dump({"models_prompt_done": True}, open(sz.CONFIG_PATH, "w"))      # (the first-run offer to download models is not what this test is about, and it would look on the internet)
import annotator_window as aw, annotator_tab as at, annotator_core as ac

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def pump(n=20, dt=0.03):
    for _ in range(n):
        app.processEvents(); time.sleep(dt)


class FakeHost:
    @contextlib.contextmanager
    def busy(self, text):
        yield


def close(a, b, tol=10):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def rgb(c):
    return (c.red(), c.green(), c.blue())


# a project with one dark blue picture and one box on it
W, H = 640, 480
vp = os.path.join(TMP, "v.mp4")
vw = cv2.VideoWriter(vp, cv2.VideoWriter_fourcc(*"mp4v"), 10, (W, H))
for _ in range(3):
    vw.write(np.full((H, W, 3), (150, 60, 30), np.uint8))          # BGR: a blue picture, far from the green of class 1
vw.release()
proj = os.path.join(TMP, "p.annotator"); os.makedirs(proj)
P = ac.Project(proj)
P.add_class("vehicle")
P.add_class("person")
res = P.import_video(vp, stride=1, session_name="20261128_150000")
img_id = sorted(res["new_ids"])[0]
P.set_boxes(img_id, [(1, *ac.pixel_box_to_yolo(200, 150, 440, 360, W, H))], [None])
P.save_manifest()


def window():
    ext.MENU_ITEMS.clear()
    w = at.make_tab(proj)
    w.host = FakeHost(); w.resize(1300, 850); w.show(); pump(15)
    return w


w = window()
w.load_image(img_id); pump(10)
spin = w.tag_opacity_spin

# ---- 1. the entry
page = w.ribbon.widget(w.ribbon.page_index["Annotate"])
ok(spin is not None and page.isAncestorOf(spin), "the entry is on the Annotate ribbon")
ok(spin.value() == 1.0 and spin.minimum() == 0.0 and spin.maximum() == 1.0 and abs(spin.singleStep() - 0.1) < 1e-9, "it starts at 1 (the tag as it was), goes from 0 to 1 and steps by 0.1")
for _ in range(3):
    spin.stepDown()
ok(abs(spin.value() - 0.7) < 1e-9 and abs(w.canvas.tag_opacity - 0.7) < 1e-9, f"three clicks down give 0.7 and the picture uses it ({spin.value()})")
spin.stepUp(); spin.stepUp(); spin.stepUp(); spin.stepUp()
ok(spin.value() == 1.0, "up stops at 1")
for _ in range(14):
    spin.stepDown()
ok(spin.value() == 0.0, "down stops at 0")
spin.setValue(0.35)
ok(abs(w.canvas.tag_opacity - 0.35) < 1e-9 and spin.text() in ("0.35", "0,35"), f"a number typed or set counts: {spin.text()}")

# ---- 2. the tag at 1, 0.5 and 0, the outline at all of them
cv_ = w.canvas
iw, ih = w.current_pil_image.size
box = w.boxes[0]
x1, y1, x2, y2 = ac.yolo_box_to_pixel(*box[1:], iw, ih)
cx1, cy1 = cv_.to_canvas(x1, y1)
cx2, cy2 = cv_.to_canvas(x2, y2)
tab_pt = (int(cx1) + 3, int(cy1) - 6)                           # inside the tab, above the top edge, near its left end (no text there)
edge_pt = (int(round(cx1)), int((cy1 + cy2) / 2))               # on the left edge of the outline, half way down
col = QColor(aw.color_for_class(1)); col = (col.red(), col.green(), col.blue())


def look(op):
    spin.setValue(op); pump(6)
    cv_.redraw(); pump(4)
    im = cv_.grab().toImage()
    return rgb(im.pixelColor(*tab_pt)), rgb(im.pixelColor(*edge_pt))


tab1, edge1 = look(1.0)
tab0, edge0 = look(0.0)
tabh, edgeh = look(0.5)
ok(close(tab1, col, 12), f"at 1 the tab is the colour of its class: {tab1} (class {col})")
bg = tab0
ok(not close(bg, col, 30) and close(bg, (30, 60, 150), 40), f"at 0 there is no tab: the picture shows through ({bg})")
want = tuple((a + b) / 2 for a, b in zip(col, bg))
ok(close(tabh, want, 14), f"at 0.5 it is half way between its colour and the picture: {tabh} (wanted about {tuple(int(x) for x in want)})")
ok(close(edge1, col, 12) and close(edge0, col, 12) and close(edgeh, col, 12), f"the outline is the same at 1, 0.5 and 0: {edge1} {edgeh} {edge0}")

# the whole tag fades, the text too: nothing of the tag is left over the picture at 0
look(0.0)
im = cv_.grab().toImage()
tw = int(cx2 - cx1) // 2
leftovers = [rgb(im.pixelColor(int(cx1) + dx, int(cy1) - dy)) for dx in range(2, 60, 3) for dy in range(3, 18, 3)]
ok(all(close(c, bg, 14) for c in leftovers), "at 0 not even the text of the tag is left")

# ---- 3. kept for the person, not for the project
settings = os.path.join(os.path.dirname(aw.models_dir()), "settings.json")
look(0.4)
ok(os.path.isfile(settings) and abs(json.load(open(settings))["tag_opacity"] - 0.4) < 1e-9, f"the value is written to the person's settings ({settings})")
ok(not any("tag_opacity" in open(os.path.join(dp, f), errors="ignore").read() for dp, _d, fs in os.walk(proj) for f in fs if f.endswith(".json")), "and not into the project folder")
w.close(); pump(5)
w2 = window()
ok(abs(w2.tag_opacity_spin.value() - 0.4) < 1e-9 and abs(w2.canvas.tag_opacity - 0.4) < 1e-9, "a new window starts with the saved value")
w2.close(); pump(5)
open(settings, "w").write("{ not json")
w3 = window()
ok(w3.tag_opacity_spin.value() == 1.0 and w3.canvas.tag_opacity == 1.0, "a settings file that cannot be read means 1, not an error")
open(settings, "w").write(json.dumps({"tag_opacity": 7}))
w3.close(); pump(5)
w4 = window()
ok(w4.canvas.tag_opacity == 1.0 and w4.tag_opacity_spin.value() == 1.0, "a value outside 0 to 1 in the file is held to 1")
w4.close()

print("FAILED: " + "; ".join(FAILS) if FAILS else "annotator tag opacity: all passed")
sys.exit(1 if FAILS else 0)
