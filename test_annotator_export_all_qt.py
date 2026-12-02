import faulthandler; faulthandler.dump_traceback_later(200, exit=True)
"""The Annotator's Export zip button asks what goes in the zip when some pictures are not annotated: Everything or Annotated only (or Cancel).  With nothing annotated the
question is 'put them in anyway, without boxes?' and Everything is the default; with some annotated, Annotated only is the default; with all annotated there is no question; an empty project says
there is nothing to export.  Everything makes a zip with the pictures that are not annotated too (no boxes), which another Annotator imports as pictures still to annotate.
Made-up recordings, a real window (offscreen).  python test_annotator_export_all_qt.py"""
import contextlib
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
ADD = os.path.join(HERE, "addons_src")
for p in (HERE, os.path.join(ADD, "annotator", "app"), os.path.join(ADD, "annotator")):
    sys.path.insert(0, p)
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
app = QApplication([])
import numpy as np
from PIL import Image

import share_zip as sz
import qtk
sz.CONFIG_PATH = os.path.join(TMP, "cfg.json")
INFO = []
for n in ("info", "warn", "error"):
    setattr(qtk, n, lambda parent, title, text, _n=n: INFO.append((_n, title, text)))
qtk.yesno = lambda *a, **k: True
qtk.ask_string = lambda *a, **k: "Tester"
import annotator_window as aw, annotator_tab as at, annotator_core as ac

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def pump(n=20, dt=0.05):
    for _ in range(n):
        app.processEvents(); time.sleep(dt)


def wait_job(w):
    for _ in range(400):
        app.processEvents()
        if not w._bg_job:
            return
        time.sleep(0.05)
    raise AssertionError("background job did not finish")


class FakeHost:
    def __init__(self): self.cards = []
    @contextlib.contextmanager
    def busy(self, text):
        self.cards.append(text); yield


def make_session(name, n, seed):
    folder = os.path.join(TMP, "raw", name)
    os.makedirs(os.path.join(folder, "images")); os.makedirs(os.path.join(folder, "depth"))
    g = np.random.default_rng(seed)
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(n):
        Image.fromarray(g.integers(0, 255, (48, 64, 3)).astype(np.uint8)).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=92)
        d = np.zeros((48, 64), np.uint16); d[10:20, 10:30] = 5000
        Image.fromarray(d).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,200,200,1.0")
    open(os.path.join(folder, "index.csv"), "w").write("\n".join(lines) + "\n")
    json.dump({"image_size": [64, 48]}, open(os.path.join(folder, "meta.json"), "w"))
    return folder


asked, choice = [], {"want": "Everything"}


def fake_exec(self):
    asked.append({"text": self.text(), "buttons": [b.text() for b in self.buttons()], "default": self.defaultButton().text() if self.defaultButton() else None})
    self._pick = next((b for b in self.buttons() if b.text().startswith(choice["want"])), None)


QMessageBox.exec = fake_exec
QMessageBox.clickedButton = lambda self: self._pick


def window():
    w = at.make_tab(None)
    w.host = FakeHost(); w.resize(1000, 700); w.show(); pump(4)
    return w


def export(w, path, want):
    asked.clear(); INFO.clear(); choice["want"] = want
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (path, ""))
    w.export_zip(); wait_job(w); pump(2)


# ---------------------------------------------------------------- an empty project
w = window()
export(w, os.path.join(TMP, "empty.zip"), "Everything")
ok(not asked and any(t == "Nothing to export" and "no pictures" in x for _n, t, x in INFO) and not os.path.exists(os.path.join(TMP, "empty.zip")), "an empty project: nothing to export, and it says so, with no question")

# ---------------------------------------------------------------- nothing annotated: everything is offered, and is the default
w.project.add_class("person")
w.project.import_gimble_session(make_session("20261202_100000", 6, 1))
w.project.import_gimble_session(make_session("20261202_110000", 4, 2))
z1 = os.path.join(TMP, "all_unannotated.zip")
export(w, z1, "Everything")
a = asked[0] if asked else {}
ok(len(asked) == 1 and "None of the 10 picture(s) is annotated yet" in a["text"] and a["buttons"] == ["Everything (10)", "Cancel"] and a["default"] == "Everything (10)",
   f"nothing annotated: the question offers Everything (10) and Cancel, Everything first ({a})")
idx = json.loads(zipfile.ZipFile(z1).read("index.json")) if os.path.exists(z1) else {}
ok(len(idx.get("images", [])) == 10 and idx.get("format") == sz.FORMAT_ALL and all(e["annotated"] is False for e in idx["images"]), "the zip has all 10 pictures, none annotated, in the new format")
ok(any(t == "Exported" and "10 image(s): 0 annotated and 10 without boxes" in x and "10 with LiDAR depth" in x for _n, t, x in INFO), f"the message says what went in ({INFO[-1][2].splitlines()[0] if INFO else ''})")

z2 = os.path.join(TMP, "cancelled.zip")
export(w, z2, "Cancel")
ok(len(asked) == 1 and not os.path.exists(z2) and not w._bg_job and not INFO, "Cancel: no file, no job, no message")

# ---------------------------------------------------------------- some annotated: Annotated only is the default, Everything and Cancel are offered
ids = sorted(w.project.manifest["images"])
for i in ids[:3]:
    w.project.set_boxes(i, [(0, 0.5, 0.5, 0.2, 0.2)])
z3 = os.path.join(TMP, "mixed_all.zip")
export(w, z3, "Everything")
a = asked[0] if asked else {}
ok(len(asked) == 1 and "3 annotated and 7 not annotated" in a["text"] and a["buttons"] == ["Everything (10)", "Annotated only (3)", "Cancel"] and a["default"] == "Annotated only (3)",
   f"some annotated: the question offers Everything (10), Annotated only (3), Cancel; Annotated only is the default ({a})")
idx = json.loads(zipfile.ZipFile(z3).read("index.json"))
ok(len(idx["images"]) == 10 and sum(1 for e in idx["images"] if e.get("annotated") is False) == 7 and any(t == "Exported" and "10 image(s): 3 annotated and 7 without boxes" in x for _n, t, x in INFO),
   "Everything: 10 pictures, 7 of them without boxes, and the message says 3 annotated and 7 without boxes")
z4 = os.path.join(TMP, "mixed_ann.zip")
export(w, z4, "Annotated only")
idx = json.loads(zipfile.ZipFile(z4).read("index.json"))
ok(len(idx["images"]) == 3 and idx["format"] == sz.FORMAT and any(t == "Exported" and "3 annotated image(s)" in x for _n, t, x in INFO), "Annotated only: the 3 annotated pictures in the old format, the message as it always was")

# ---------------------------------------------------------------- all annotated: no question at all
w3 = window()
w3.project.add_class("person")
w3.project.import_gimble_session(make_session("20261202_120000", 3, 3))
for i in sorted(w3.project.manifest["images"]):
    w3.project.set_boxes(i, [(0, 0.5, 0.5, 0.2, 0.2)])
z5 = os.path.join(TMP, "allann.zip")
export(w3, z5, "Everything")
ok(not asked and os.path.exists(z5) and len(json.loads(zipfile.ZipFile(z5).read("index.json"))["images"]) == 3, "everything annotated: no question, the zip as before")

# ---------------------------------------------------------------- another Annotator imports the full zip
w2 = window()
sz.CONFIG_PATH = os.path.join(TMP, "cfg2.json"); w2.cfg = {}; w2.me = None
proj2 = os.path.join(TMP, "Other.annotator")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (proj2, ""))
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (z3, ""))
INFO.clear()
w2.import_zip(); wait_job(w2); pump(6)
imgs = w2.project.manifest["images"]
ok(len(imgs) == 10 and sum(1 for i in imgs if w2.project.is_annotated(i)) == 3, f"the other Annotator has the 10 pictures, 3 annotated ({len(imgs)})")
ok(any(t == "Import complete" and "10 new image(s) (7 without boxes: still to annotate)" in x for _n, t, x in INFO), f"and says that 7 of them are still to annotate ({INFO[-1][2] if INFO else ''})")
todo = [i for i in imgs if not w2.project.is_annotated(i)]
ok(len(todo) == 7 and all(w2.project.get_boxes(i) == [] for i in todo), "the 7 are in the to-do list, with no boxes")
INFO.clear()
w2.import_zip(); wait_job(w2); pump(4)
ok(len(w2.project.manifest["images"]) == 10 and any("Nothing new" in x or "0 new" in x or "identical" in x for _n, _t, x in INFO), "importing it again adds nothing")

# ---------------------------------------------------------------- the button says it
tip = w.ribbon.buttons["export_zip"].toolTip()
ok("not annotated" in tip, f"the button's hint mentions the question ({tip[:60]}...)")

print("FAILED: " + "; ".join(FAILS) if FAILS else "export everything (window): all passed")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if FAILS else 0)
