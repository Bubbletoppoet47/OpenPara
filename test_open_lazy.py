import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
"""A big project opens without reading everything.

Made-up projects of a few thousand frames, with every file lookup under the project counted:
  the Annotator's Project opens with reconcile=False without a lookup per picture (and still does with the old default, and still forgets deleted files when asked),
  a set summary and the Trainer's numbers come from the manifest alone until they are counted, then read each label file once (and not again when a set changes side),
  the Annotator window follows the open picture in its frame list without rebuilding it (the list always equals what the manifest says it should hold),
  a picture deleted outside the program is found when it is opened, "Sync deleted files" still works,
  the Trainer window shows the frame counts at once, "-" for the boxes, and fills them in when Count is pressed."""
import contextlib
import os
import random
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(HERE) == "tests":
    HERE = os.path.dirname(HERE)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
CORE = os.path.join(HERE, "core") if os.path.isdir(os.path.join(HERE, "core")) else HERE
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
for p in (CORE, os.path.join(ADD, "annotator", "app"), os.path.join(ADD, "annotator"), os.path.join(ADD, "trainer")):
    sys.path.insert(0, p)
from PyQt6.QtWidgets import QApplication, QMessageBox
app = QApplication([])
from PIL import Image
import share_zip as sz
sz.CONFIG_PATH = os.path.join(TMP, "cfg.json")
ME = sz.set_identity({}, "Tester")
sz.save_config({"name": "Tester", "id": ME["id"]})
import qtk
INFO = []
for n in ("info", "warn", "error"):
    setattr(qtk, n, lambda parent, title, text, _n=n: INFO.append((_n, title, text)))
qtk.yesno = lambda *a, **k: True
QMessageBox.information = staticmethod(lambda p, t, x, *a, **k: INFO.append(("info", t, x)))
QMessageBox.warning = staticmethod(lambda p, t, x, *a, **k: INFO.append(("warn", t, x)))
import annotator_core as ac
import annotator_panel as pnl
import annotator_tab as at
import lidar_data as ld
import trainer_core as tc
import trainer_tab as tt
tt.TrainerTab._ask_download = lambda self, text, choices: None          # (the scan for a Python may end while a window is open and then offers a download in a modal box: the test never answers it)

N, SESS, ANNOTATED = 2400, 6, 120
pic = os.path.join(TMP, "one.jpg")
Image.new("RGB", (32, 24), (90, 120, 150)).save(pic)
PIC = open(pic, "rb").read()
dpng = os.path.join(TMP, "one.png")
Image.fromarray(__import__("numpy").full((24, 32), 2500, "uint16")).save(dpng)
DEPTH = open(dpng, "rb").read()


def ok(msg):
    print("ok:", msg, flush=True)


def pump(n=6, dt=0.02):
    for _ in range(n):
        app.processEvents(); time.sleep(dt)


def fill(project, n=N, sessions=SESS, annotated=ANNOTATED):
    """n made-up frames in the project: the first `annotated` are annotated (one box each, a distance on the even ones); every frame has a depth image."""
    ids = []
    for k in range(n):
        sid = f"s{k % sessions}"
        iid = f"{sid}_{k // sessions:05d}"
        ann = k < annotated
        project.manifest["images"][iid] = {"source": "x", "session_id": sid, "sample_index": k // sessions, "time_unix": 0.0, "annotated": ann, "ai_pending": False,
                                           "width": 32, "height": 24, "has_depth": True, "depth_pixels": 100, "sharpness": 1.0, "quarter_turns_cw": 0}
        sub = "annotated" if ann else "unannotated"
        with open(os.path.join(project.images_dir, sub, iid + ".jpg"), "wb") as f:
            f.write(PIC)
        with open(os.path.join(project.depth_dir, iid + ".png"), "wb") as f:
            f.write(DEPTH)
        if ann:
            with open(os.path.join(project.labels_dir, "annotated", iid + ".txt"), "w") as f:
                f.write(f"{k % 2} 0.5 0.5 0.2 0.2\n")
            if k % 2 == 0:
                with open(project.distance_path(iid), "w") as f:
                    f.write('{"boxes": [{"distance_m": 3.0, "u": 1, "v": 1}]}')
        ids.append(iid)
    project.save_manifest()
    return ids


class Lookups:
    """How many times a file lookup (os.path.exists / isfile / isdir) is made for a path under `root`."""
    def __init__(self, root):
        self.root, self.n = os.path.normpath(root), 0

    def _wrap(self, orig):
        def f(path, *a, **k):
            try:
                if os.path.normpath(os.fspath(path)).startswith(self.root):
                    self.n += 1
            except TypeError:
                pass
            return orig(path, *a, **k)
        return f

    @contextlib.contextmanager
    def on(self):
        saved = (os.path.exists, os.path.isfile, os.path.isdir)
        os.path.exists, os.path.isfile, os.path.isdir = (self._wrap(x) for x in saved)
        self.n = 0
        try:
            yield self
        finally:
            os.path.exists, os.path.isfile, os.path.isdir = saved


# ---------------------------------------------------------------- 1. the Annotator's Project
root = os.path.join(TMP, "A")
base = ac.Project(root, default_classes=["cup", "bottle"], reconcile=False)
ids = fill(base)
assert len(base.manifest["images"]) == N and base.image_count() == N

with Lookups(root).on() as lk:
    p = ac.Project(root, reconcile=False)
assert lk.n < 60 and p.startup_reconciled == [] and p.image_count() == N, f"{lk.n} lookups to open {N} pictures"
ok(f"reconcile=False opens {N} pictures with {lk.n} file lookups")
with Lookups(root).on() as lk:
    p2 = ac.Project(root)
assert lk.n >= N and p2.startup_reconciled == [], f"the old default still looks at every picture ({lk.n})"
ok(f"the default (reconcile=True) still looks at every picture ({lk.n} lookups)")

with Lookups(root).on() as lk:
    rows = p.session_summary(check_files=False)
assert lk.n == 0 and sum(r["samples"] for r in rows) == N and sum(r["with_depth"] for r in rows) == N and sum(r["annotated"] for r in rows) == ANNOTATED
with Lookups(root).on() as lk:
    full = p.session_summary()
assert lk.n >= N and [(r["session_id"], r["samples"], r["annotated"], r["with_depth"]) for r in full] == [(r["session_id"], r["samples"], r["annotated"], r["with_depth"]) for r in rows]
victim = ids[-1]
os.remove(p.depth_path(victim))
assert sum(r["with_depth"] for r in p.session_summary()) == N - 1 and sum(r["with_depth"] for r in p.session_summary(check_files=False)) == N
ok("session_summary(check_files=False) makes no lookup and counts the manifest's depth flags; the default checks the files")

# a picture whose file is gone: found for the one picture asked about, the rest left alone
gone = ids[500]
os.remove(p.image_path(gone))
assert p.forget_if_missing(gone) is True and gone not in p.manifest["images"] and p.image_count() == N - 1
assert p.forget_if_missing(gone) is False and p.forget_if_missing(ids[501]) is False and ids[501] in p.manifest["images"]
assert ac.Project(root, reconcile=False).image_count() == N - 1, "forgetting was saved"
for i in (ids[600], ids[601]):
    os.remove(ac.Project(root, reconcile=False).image_path(i))
q = ac.Project(root, reconcile=False)
assert q.image_count() == N - 1 and q.startup_reconciled == []
q2 = ac.Project(root)
assert sorted(q2.startup_reconciled) == sorted([ids[600], ids[601]]) and q2.image_count() == N - 3
ok("forget_if_missing forgets one picture; reconcile=True (the default) and reconcile_deleted_images still clean up as before")

# ---------------------------------------------------------------- 2. the Trainer's numbers
tp = tc.TrainingProject(os.path.join(TMP, "T.training"))
tp.data.classes[:] = ["cup", "bottle"]
tp.data.save_classes()
tids = fill(tp.data)
tp.save()
tp = tc.TrainingProject(tp.root)                    # (reopened: the project reads its manifest again)
assert len(tp.data.manifest["images"]) == N

calls = []
orig_label = ac.load_label_file
ac.load_label_file = lambda path: (calls.append(path), orig_label(path))[1]
try:
    with Lookups(tp.root).on() as lk:
        s0 = tp.summary(count=False)
        sets = tp.sets()
        lc = tp.lidar_counts()
    assert lk.n == 0 and not calls, (lk.n, len(calls))
    assert s0["counted"] is False and s0["train"] == ANNOTATED and s0["val"] == 0 and s0["boxes"]["train"] == [0, 0]
    assert sum(r["samples"] for r in sets) == N and sum(r["annotated"] for r in sets) == ANNOTATED and len(sets) == SESS
    assert lc == {"frames": N, "annotated": ANNOTATED, "recordings": SESS}, lc
    ok("summary(count=False), sets() and lidar_counts() read nothing: no file lookup, no label file")

    cache = {}
    s1 = tp.summary(count=True, cache=cache)
    assert len(calls) == ANNOTATED and len(cache) == ANNOTATED and s1["counted"] is True
    assert s1["boxes"]["train"] == [ANNOTATED // 2, ANNOTATED // 2] and s1["dist"]["train"] == ANNOTATED // 2 and s1["distort_pictures"] == ANNOTATED, s1
    calls.clear()
    tp.set_role("s0", "val")
    s2 = tp.summary(count=True, cache=cache)
    assert not calls, "a set that changed side did not read the files again"
    assert s2["val"] == sum(1 for i in tids[:ANNOTATED] if i.startswith("s0_")) and s2["train"] + s2["val"] == ANNOTATED, s2
    assert sum(s2["boxes"]["train"]) + sum(s2["boxes"]["val"]) == ANNOTATED and s2["distort_pictures"] == s2["train"]
    plain = tp.summary(count=True)                   # (no cache: the same numbers)
    assert plain["boxes"] == s2["boxes"] and plain["dist"] == s2["dist"] and plain["distort_pictures"] == s2["distort_pictures"]
    tp.set_role("s0", "train")
finally:
    ac.load_label_file = orig_label
ok("count=True reads each label file once; the cache keeps a role change from reading them again; the numbers are the same with and without it")

# ---------------------------------------------------------------- 3. the Annotator window follows the open picture
w = at.make_tab(None)
w.resize(1200, 800); w.show(); pump()
rebuilds = []
orig_refresh = w._refresh_image_list
w._refresh_image_list = lambda: (rebuilds.append(1), orig_refresh())[1]
with Lookups(root).on() as lk:
    w.open_project(root)
pump()
assert lk.n < 200, f"opening the window made {lk.n} file lookups for {N} pictures"
assert w.project.image_count() == N - 3 and w.current_image_id is not None
assert " opened in " in w._annotate_status and w._annotate_status.endswith(" s"), w._annotate_status      # (said once: how long it took)
w.next_image()
assert "opened in" not in w._annotate_status
w.prev_image()
ok(f"the Annotator window opens {N - 3} pictures with {lk.n} file lookups")


def listed():
    return [w.image_list.item(i).data(pnl.ROLE_ID) for i in range(w.image_list.count())]


def check(what):
    ids_now = listed()
    assert ids_now == w._visible_image_ids(), f"{what}: the list is not what the manifest says ({len(ids_now)} rows, {len(w._visible_image_ids())} wanted)"
    cur = w.current_image_id
    if cur is not None:
        row = w.image_list.currentRow()
        assert row >= 0 and ids_now[row] == cur, f"{what}: the selected row is not the open picture"


check("open")
first = w.current_image_id
assert first.startswith("s") and not w.project.is_annotated(first)
n0 = w.image_list.count()
rebuilds.clear()
for _ in range(5):
    w.next_image()
check("next x5")
for _ in range(2):
    w.prev_image()
check("prev x2")
assert not rebuilds and w.image_list.count() == n0, "moving about does not rebuild the list"

cur = w.current_image_id
w.boxes = [(0, 0.5, 0.5, 0.2, 0.2)]
w.box_dist = [None]
w._save_current_boxes()
assert w.project.is_annotated(cur) and not rebuilds and cur in listed(), "confirming keeps the open picture in the list, without a rebuild"
row = listed().index(cur)
assert w.image_list.item(row).data(pnl.ROLE_STATE) == "done" and w.image_list.item(row).text().startswith("[✓]")
check("annotated")
w.next_image()
assert cur not in listed() and w.image_list.count() == n0 - 1 and not rebuilds, "the picture that is done leaves the work queue when you move on"
check("moved on from the annotated one")

w.panel.set_show_all(True)
pump(2)
assert rebuilds and w.image_list.count() == w.project.image_count(), "'show annotated too' rebuilds the list once"
rebuilds.clear()
w.next_image(); w.next_image(); w.prev_image()
check("show all, moving about")
assert not rebuilds and w.image_list.count() == w.project.image_count()
w.panel.set_show_all(False)
pump(2)
check("show all off")
rebuilds.clear()

rnd = random.Random(7)
for step in range(80):
    op = rnd.choice(["next", "next", "prev", "annotate", "click", "ai"])
    if op == "next":
        w.next_image()
    elif op == "prev":
        w.prev_image()
    elif op == "annotate":
        w.boxes = [(1, 0.4, 0.4, 0.2, 0.2)]
        w.box_dist = [None]
        w._save_current_boxes()
    elif op == "click":
        w.image_list.setCurrentRow(rnd.randrange(w.image_list.count()))
    else:
        cid = w.current_image_id
        if not w.project.is_annotated(cid):
            w.project.set_ai_predicted_boxes(cid, [(0, 0.5, 0.5, 0.2, 0.2)])
            w._list_row_changed(cid)
            assert w.image_list.item(listed().index(cid)).data(pnl.ROLE_STATE) == "ai"
    check(f"random step {step} ({op})")
assert not rebuilds, f"80 random steps rebuilt the list {len(rebuilds)} times"
ok("80 random steps (next, previous, confirm, click a row, AI draft): the list always equals what the manifest says and was never rebuilt")

# a picture deleted from the program: the list is worked out again
cur = w.current_image_id
w.delete_current_frame()
assert cur not in w.project.manifest["images"] and cur not in listed() and w.current_image_id != cur
check("deleted the open picture")

# a picture deleted outside the program is found when it is opened
far = listed()[-1]
os.remove(w.project.image_path(far))
INFO.clear()
w.load_image(far)
pump(2)
assert far not in w.project.manifest["images"] and far not in listed() and w.current_image_id != far and w.current_image_id is not None
assert any(t == "Frame missing" and far in x for _n, t, x in INFO), INFO
check("opened a missing picture")
ok("a picture deleted outside the program is found when it is opened: forgotten, said so, the next picture opens")

# "Sync deleted files" still catches up with everything
gone2 = listed()[3:6]
for i in gone2:
    os.remove(w.project.image_path(i))
INFO.clear()
w.sync_deleted_files()
assert all(i not in w.project.manifest["images"] for i in gone2) and any(t == "Sync complete" and "3 deleted" in x for _n, t, x in INFO), INFO
check("synced")
ok("Sync deleted files forgets what was deleted outside the program and rebuilds the list")
w.close()

# ---------------------------------------------------------------- 4. the Trainer window
troot = os.path.join(TMP, "W.training")
tw0 = tc.TrainingProject(troot)
tw0.data.classes[:] = ["cup", "bottle"]
tw0.data.save_classes()
fill(tw0.data)
tw0.save()
read = []
ac.load_label_file = lambda path: (read.append(path), orig_label(path))[1]
try:
    with Lookups(troot).on() as lk:
        t = tt.make_tab(troot)
        t.show(); pump(4)
    assert lk.n < 400, f"opening the Trainer made {lk.n} file lookups for {N} pictures"
    assert not read, "opening the Trainer read no label file"
    assert t._counted is False and t.data_table.item(0, 0).text() == f"{ANNOTATED:,}" and t.data_table.item(0, 1).text() == "-" and t.data_table.item(0, 2).text() == "-"
    assert "not counted yet" in t.data_info.text() and "press Count" in t.data_info.text() and f"{ANNOTATED} training and 0 validation pictures" in t.data_info.text(), t.data_info.text()
    assert t.sets_table.rowCount() == SESS and "Showed" in t.status.text() and " s." in t.status.text(), t.status.text()
    ok(f"the Trainer window opens {N} pictures with {lk.n} file lookups and no label file read; the frame counts show, the boxes say '-'")

    t._role_changed("s0", "val")                        # a click that changes the sides: still nothing read
    assert not read and t.sets_table.rowCount() == SESS and "not counted yet" in t.data_info.text()
    t._role_changed("s0", "train")

    t.count_data()
    assert t._counted and len(read) == ANNOTATED, len(read)
    assert t.data_table.item(0, 1).text() == f"{ANNOTATED:,}" and t.data_table.item(0, 2).text() == f"{ANNOTATED // 2:,}", [t.data_table.item(0, c).text() for c in range(4)]
    assert "Boxes in training" in t.data_info.text() and "not counted yet" not in t.data_info.text() and "Counted in" in t.status.text()
    read.clear()
    t._role_changed("s0", "val")
    assert not read and "Boxes in validation" in t.data_info.text(), "after Count a click on a set's role does not read the files again"
    t._role_changed("s0", "train")
    t.refresh_all()
    assert t._counted is False and "not counted yet" in t.data_info.text(), "a project shown again (data taken) is not counted until Count is pressed"
    ok("Count reads each label file once and fills the box numbers; a role click afterwards reads nothing; showing the project again forgets the count")

    # the LiDAR network page: the manifest's frame count until Count
    t.type_box.setCurrentIndex(t.type_box.findData("lidar_net"))
    pump(4)
    assert t._kind() == "lidar" and f"{N:,} frames with LiDAR in {SESS} recordings" in t.lid_info.text() and "press Count" in t.lid_info.text(), t.lid_info.text()
    assert not t.lid_suggest.isEnabled() and not t.lid_view.isEnabled()
    t.count_data()
    deadline = time.time() + 60
    while "dots in" not in t.lid_info.text() and time.time() < deadline:
        pump(2, 0.05)
    assert f"{N:,} frames with LiDAR in {SESS} recordings" in t.lid_info.text() and " to train on" in t.lid_info.text() and "recordings held out" in t.lid_info.text(), t.lid_info.text()
    ok("the LiDAR page shows the manifest's frame count until Count; Count works out the split and the histogram")
    t.close()
finally:
    ac.load_label_file = orig_label

print("OK test_open_lazy")
os._exit(0)
