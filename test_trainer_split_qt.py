import faulthandler; faulthandler.dump_traceback_later(170, exit=True)
"""The Trainer's Auto split window (trainer_split.py) and the Data page around it.

What it checks: the "Use as" box has a third choice, "Split in blocks", and choosing it opens the window with that set ticked and writes nothing yet; the window shows a plan (the
summary, the balance table with a row for pictures, each class, each class with a distance and each distance range, and the blocks); changing a setting makes a new plan; a gap is shown
shorter than its block; pinning blocks works from the buttons; Close writes nothing; Apply writes the plan and the Data page says how many pictures train, validate and are left out;
opened again with a picture added later, the window keeps every decided block and decides only the new ones; "Decide everything again" asks first; End the split puts the sets back to
training; the ribbon has the Auto split button; a project with nothing annotated says so instead of opening.   python test_trainer_split_qt.py"""
import os, sys, tempfile, time, contextlib
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
ADD = os.path.join(HERE, "addons_src")
for p in (HERE, os.path.join(ADD, "annotator", "app"), os.path.join(ADD, "trainer")):
    sys.path.insert(0, p)
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
app = QApplication([])
import numpy as np, cv2
import annotator_core as ac, dataset_zip as dz, share_zip as sz
sz.CONFIG_PATH = os.path.join(TMP, "cfg.json")
ME = sz.set_identity({}, "Tester")
sz.save_config({"name": "Tester", "id": ME["id"]})
import trainer_core as tc, trainer_tab as tt, trainer_split as tsp

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


MSG, ASKED = [], []
QMessageBox.information = staticmethod(lambda p, t, x, *a, **k: MSG.append((t, x)))
QMessageBox.warning = staticmethod(lambda p, t, x, *a, **k: MSG.append((t, x)))
QMessageBox.critical = staticmethod(lambda p, t, x, *a, **k: MSG.append(("ERR " + t, x)))
ASK = {"answer": QMessageBox.StandardButton.Yes}
QMessageBox.question = staticmethod(lambda *a, **k: ASKED.append(a[2] if len(a) > 2 else "") or ASK["answer"])
tt.TrainerTab._ask_download = lambda self, text, choices: None


def pump(n=10, dt=0.03):
    for _ in range(n):
        app.processEvents(); time.sleep(dt)


def wait(cond, secs=60):
    t0 = time.time()
    while not cond():
        app.processEvents(); time.sleep(0.05)
        assert time.time() - t0 < secs, "timed out"


W, H = 64, 48


def video(name, frames):
    path = os.path.join(TMP, name + ".mp4")
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 10, (W, H))
    for k in range(frames):
        vw.write(np.full((H, W, 3), (40 + k % 60, 90, 140), np.uint8))
    vw.release()
    return path


def make_zip(name, sets, annotate=0.9, seed=0):
    pr = ac.Project(os.path.join(TMP, name))
    for c in ("person", "vehicle", "pole"):
        pr.add_class(c)
    pr.editor_id = ME["id"]
    rnd = np.random.RandomState(seed)
    for si, (sid, n) in enumerate(sets):
        res = pr.import_video(video(f"{name}_{si}", n), stride=1, session_name=sid)
        for i in sorted(res["new_ids"]):
            if rnd.rand() < annotate:
                boxes, picks = [], []
                for _b in range(rnd.choice([1, 1, 2, 3])):
                    boxes.append((int(rnd.choice([0, 1, 2], p=[0.6, 0.3, 0.1])), 0.5, 0.5, 0.25, 0.4))
                    picks.append({"distance_m": float(rnd.choice([1.5, 3, 4, 7, 9, 12, 25])), "u": 10, "v": 10} if rnd.rand() < 0.7 else None)
                pr.set_boxes(i, boxes, picks)
    pr.save_manifest()
    z = os.path.join(TMP, name + ".zip")
    dz.export_zip(pr, z, ME)
    return z


class Host:
    @contextlib.contextmanager
    def busy(self, text):
        yield


# ---- a project with nothing annotated in it says so
w0 = tt.make_tab(None); w0.host = Host(); w0.resize(1200, 800); w0.show(); pump(3)
MSG.clear()
w0.open_split()
ok(MSG and "no annotated pictures" in MSG[-1][1], "no annotated pictures: the window does not open, it says why")
w0.close()

# ---- two sets in the Trainer
z = make_zip("A", [("setA", 120), ("setB", 80)])
w = tt.make_tab(None); w.host = Host(); w.resize(1300, 850); w.show(); pump(3)
QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([z], ""))
w.import_zip()
wait(lambda: not w._bg and w.status.text() == "" and w.sets_table.rowCount() == 2)
box = w.sets_table.cellWidget(0, 3)
ok([box.itemText(i) for i in range(box.count())] == ["Training", "Validation", "Split in blocks"], "the 'Use as' box has Training, Validation and Split in blocks")
ok("Auto split" in " ".join(b.text() for b in w.bar_buttons), "the Data page's ribbon has the Auto split button")
ok(w.sets_table.columnWidth(3) >= 130 and not w.sets_table.horizontalScrollBar().isVisible(), "the last column of the table is not cut off")

# the window is driven from here instead of being shown modally
SEEN = {}
SCRIPT = {"fn": None}


def fake_exec(self):
    SEEN["dlg"] = self
    self._timer.stop()
    return SCRIPT["fn"](self) if SCRIPT["fn"] else 0


tsp.SplitDialog.exec = fake_exec


def grab(dlg, name):
    if os.environ.get("SPLIT_SHOT"):
        dlg.show(); pump(5)
        dlg.grab().save(os.path.join(os.environ["SPLIT_SHOT"], name))


# ---- choosing 'Split in blocks' opens the window with that set ticked, and writes nothing
before = dict(w.tp.data.manifest["split"])


def first(dlg):
    ok(dlg.chosen_sets() == ["setA"], f"opened with the chosen set ticked ({dlg.chosen_sets()})")
    ok(dlg.settings() == {"block": 20, "gap": 5, "share": 0.2, "seed": 1}, f"with the defaults: block 20, gap 5, share 20 % ({dlg.settings()})")
    dlg._replan()
    ok(dlg._plan is not None and dlg.preview.rowCount() == 1 + 3 + 3 + 5, f"the balance table has a row for pictures, 3 classes, 3 classes with a distance and 5 ranges ({dlg.preview.rowCount()})")
    n_blocks = dlg.blocks.rowCount()
    ok(n_blocks >= 4, f"the blocks are listed ({n_blocks})")
    ok("validation" in dlg.summary.text() and "left out" in dlg.summary.text(), f"the summary says what goes where: {dlg.summary.text()}")
    row0 = [dlg.preview.item(0, c).text() for c in range(6)]
    ok(row0[0] == "Pictures" and float(row0[4].split()[0]) > 12 and float(row0[4].split()[0]) < 28, f"validation holds about its share of the pictures ({row0})")
    ok(dlg.preview.item(1, 0).text() == "Boxes: person" and dlg.preview.item(4, 0).text() == "Boxes with a distance: person" and dlg.preview.item(7, 0).text() == "Distance range: under 2 m", "the rows are named in plain words")
    ok(not dlg.redo.isEnabled(), "'Decide everything again' is not offered before anything was decided")
    ok(dict(w.tp.data.manifest["split"]) == before, "the plan on the screen is not written anywhere")
    grab(dlg, "split_first.png")
    # a setting changes the plan
    dlg.block.setValue(10); dlg._replan()
    ok(dlg.blocks.rowCount() > n_blocks, f"a smaller block makes more blocks ({n_blocks} -> {dlg.blocks.rowCount()})")
    dlg.gap.setValue(30); dlg.block.setValue(10); dlg._replan()
    ok(dlg.gap.value() == 9, f"a gap is shown shorter than its block ({dlg.gap.value()})")
    dlg.block.setValue(20); dlg.gap.setValue(5); dlg._replan()
    # pins
    dlg.blocks.selectRow(0); dlg._pin("val"); app.processEvents()
    ok(dlg.blocks.item(0, 5).text() == "Validation" and dlg.blocks.item(0, 4).text() == "Validation", "a block pinned to validation says so")
    dlg.blocks.selectRow(1); dlg._pin("train")
    ok(dlg.blocks.item(1, 4).text() == "Training" and dlg.blocks.item(1, 5).text() == "Training", "a block pinned to training says so")
    dlg.blocks.selectRow(1); dlg._pin(None)
    ok(dlg.blocks.item(1, 5).text() == "", "a pin can be taken away")
    dlg.seed.setValue(7); dlg._replan()
    ok(dlg.blocks.item(0, 4).text() == "Validation", "the pinned block stays validation under another seed")
    ok(dlg._plan["pictures"]["val"] > 0 and not any("No picture is left" in x for x in dlg._plan["warnings"]), "there are validation pictures")
    ok(dict(w.tp.data.manifest["split"]) == before, "pinning and settings still write nothing")
    return 0                                                       # closed without Apply


SCRIPT["fn"] = first
w.sets_table.cellWidget(0, 3).setCurrentIndex(2)
ok(w.tp.data.session_role("setA") == "train" and w.tp.data.manifest["split"] == before, "closing the window without Apply leaves the set as it was")
ok(w.sets_table.cellWidget(0, 3).currentData() == "train", "and the Data page still says Training")

# ---- Apply
APPLIED = {}


def second(dlg):
    dlg.sets_list.item(1).setCheckState(tt.Qt.CheckState.Checked)       # setB too
    dlg._replan()
    ok(sorted(dlg.chosen_sets()) == ["setA", "setB"], "a second set can be ticked in the window")
    dlg.blocks.selectRow(0); dlg._pin("val")
    APPLIED["plan"] = dlg._plan
    dlg._apply()
    ok(dlg.applied, "Apply writes the plan and closes the window")
    return 1


SCRIPT["fn"] = second
w.sets_table.cellWidget(0, 3).setCurrentIndex(2)
d = w.tp.data
ok(d.session_role("setA") == "split" and d.session_role("setB") == "split", "after Apply both sets are 'split'")
ok(w.sets_table.cellWidget(0, 3).currentData() == "split" and w.sets_table.cellWidget(1, 3).currentData() == "split", "and the Data page shows 'Split in blocks' for both")
t = w.tp.summary(None)
ok(t["val"] > 0 and t["unused"] > 0 and t["train"] + t["val"] + t["unused"] == len(w.tp.annotated_ids()), f"every annotated picture trains, validates or is left out ({t['train']} / {t['val']} / {t['unused']})")
ok("left out as gaps" in w.data_info.text() and "validation pictures" in w.data_info.text(), f"the Data page says so: {w.data_info.text().splitlines()[0]}")
ok(any(b.get("pin") == "val" for b in d.split_blocks().values()), "the pin is kept in the project")
ok(w.status.text().startswith("Split applied"), f"the status line says it ({w.status.text()})")
stored_sides = {i: d.split_side(i) for i in d.list_images()}

# ---- opened again: kept blocks, redo asks first
def third(dlg):
    ok(sorted(dlg.chosen_sets()) == ["setA", "setB"], "opened again with the sets that are split ticked")
    ok(dlg.settings() == d.split_settings(), "with the settings that were applied")
    dlg._replan()
    ok(dlg.redo.isEnabled() and not dlg.redo.isChecked(), "'Decide everything again' is offered now, and off")
    ok(all(not b["new"] for b in dlg._plan["blocks"]), "no block is new: everything stays as decided")
    ok(dlg._plan["final"] == {k: v for k, v in d._split_state()["final"].items()}, "the plan is the split that is stored")
    dlg.redo.setChecked(True); dlg.seed.setValue(99); dlg._replan()
    ok(all(b["new"] for b in dlg._plan["blocks"]), "with redo every block is cut and decided again")
    ASK["answer"] = QMessageBox.StandardButton.No
    ASKED.clear()
    dlg._apply()
    ok(ASKED and not dlg.applied, "Apply with redo asks first, and No changes nothing")
    ok({i: d.split_side(i) for i in d.list_images()} == stored_sides, "so every picture is where it was")
    ASK["answer"] = QMessageBox.StandardButton.Yes
    return 0


SCRIPT["fn"] = third
w.open_split()

# ---- pictures that arrive later: only the new blocks are decided
rnd = np.random.RandomState(5)
res = d.import_video(video("later", 60), stride=1, session_name="setC")
for i in sorted(res["new_ids"]):
    d.set_boxes(i, [(int(rnd.choice([0, 1, 2], p=[0.6, 0.3, 0.1])), 0.5, 0.5, 0.25, 0.4)], [{"distance_m": float(rnd.choice([2, 6, 11, 22])), "u": 10, "v": 10}])
d.set_session_role("setC", "split")                                   # a set that is split but has no blocks yet: its pictures train
w.refresh_data()
pend = w.tp.summary(None)["pending"]
ok(pend == 60 and "not in a block yet" in w.data_info.text(), f"annotated pictures that are in no block yet are pending and the Data page says so ({pend})")


def fourth(dlg):
    dlg._replan()
    new = [b for b in dlg._plan["blocks"] if b["new"]]
    ok(sorted(dlg.chosen_sets()) == ["setA", "setB", "setC"] and len(new) == 3 and all(b["set"] == "setC" and b["side"] in tsp.dsp.SIDES for b in new), f"only the new set's blocks are decided ({len(new)})")
    want = {i: {"unused": "gap"}.get(v, v) for i, v in stored_sides.items() if v != "train"}
    kept_ok = all(dlg._plan["final"].get(i) == v for i, v in want.items()) and not any(dlg._plan["final"].get(i) for i, v in stored_sides.items() if v == "train")
    ok(kept_ok, "every picture decided before keeps its side")
    grab(dlg, "split_update.png")
    dlg._apply()
    return 1


SCRIPT["fn"] = fourth
w.open_split()
ok(w.tp.summary(None)["pending"] == 0, "after Apply nothing is pending")

# ---- ending the split
def fifth(dlg):
    ASK["answer"] = QMessageBox.StandardButton.No
    dlg._end()
    ok(not dlg.ended and d.split_sets(), "End the split asks first; No leaves it")
    ASK["answer"] = QMessageBox.StandardButton.Yes
    dlg._end()
    ok(dlg.ended, "End the split ends it")
    return 1


SCRIPT["fn"] = fifth
w.open_split()
ok(not d.split_sets() and all(d.session_role(s) == "train" for s in ("setA", "setB")) and w.tp.summary(None)["val"] == 0, "the sets train again and nothing is validation")
ok(w.sets_table.cellWidget(0, 3).currentData() == "train" and "was ended" in w.status.text(), f"the Data page follows ({w.status.text()})")

# ---- Training / Validation from the box still work, and take a set out of the split
w.sets_table.cellWidget(1, 3).setCurrentIndex(1)
ok(d.session_role("setB") == "val" and w.tp.summary(None)["val"] > 0, "Validation in the box still holds a whole set out")

w.close()
print("FAILED: " + "; ".join(FAILS) if FAILS else "trainer split qt: all passed")
sys.exit(1 if FAILS else 0)
