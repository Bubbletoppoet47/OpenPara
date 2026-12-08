import faulthandler; faulthandler.dump_traceback_later(120, exit=True)
"""Import Gimble session... takes several session folders at once (Ctrl-click, Shift-click in the folder picker).  Fast: tiny made-up recordings, no real data, Qt offscreen.

What it checks:
 - the picker (qtk.dirs_dialog) is Qt's own dialog in folder mode with extended selection in both of its lists, shows folders only, and real simulated Ctrl-clicks and
   Shift-clicks on the list pick the folders they should (picked_dirs: sorted, folders only); accepting keeps the picks; ask_dirs gives [] when cancelled;
 - find_sessions: two picked sessions are those two; a folder that is no recording is skipped and named; the folder that holds the sessions gives them all (and says it was opened);
   a session picked beside the folder that holds it is counted once; a folder that does not exist is skipped; nothing found gives no sessions;
 - the import itself on a made-up window: three picked sessions are imported in one go with ONE question (the sample interval) and no "Import all sessions?"; the message says
   3 sessions and names the skipped folder; one session folder behaves as before; the folder that holds the sessions still asks "Import all sessions?"; a cancelled picker
   does nothing; a pick of nothing but a non-recording is refused in words; importing the same three again adds nothing.
python test_annotator_pick_sessions.py"""
import os
import shutil
import sys
import tempfile
import threading
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ADD = os.path.join(HERE, "addons_src")
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
for p in (HERE, os.path.join(ADD, "annotator", "app"), os.path.join(ADD, "annotator_gimble")):
    sys.path.insert(0, p)
import numpy as np
from PIL import Image
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QFileDialog, QListView, QTreeView, QAbstractItemView

import annotator_core as ac
import qtk
import gimble_ext

from PyQt6.QtCore import QSettings
for fmt in (QSettings.Format.NativeFormat, QSettings.Format.IniFormat):         # Qt's file dialog keeps its view mode and last folders between runs: not in this test
    QSettings.setPath(fmt, QSettings.Scope.UserScope, os.path.join(TMP, "qtsettings"))
APP = QApplication.instance() or QApplication([])
FAILS = []
W, H = 32, 24


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def make_session(parent, name, n, seed):
    folder = os.path.join(parent, name)
    os.makedirs(os.path.join(folder, "images"))
    os.makedirs(os.path.join(folder, "depth"))
    g = np.random.default_rng(seed)
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(n):
        img = g.integers(0, 255, (H, W, 3)).astype(np.uint8)
        depth = np.zeros((H, W), np.uint16)
        v, u = np.nonzero(g.random((H, W)) < 0.1)
        depth[v, u] = g.integers(500, 20000, len(v)).astype(np.uint16)
        Image.fromarray(img).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=90)
        Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,{len(v)},{len(v)},1.0")
    with open(os.path.join(folder, "index.csv"), "w") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(folder, "meta.json"), "w") as f:
        f.write('{"image_size": [%d, %d]}' % (W, H))
    return folder


RAW = os.path.join(TMP, "raw")
os.makedirs(RAW)
N = 4
S = [make_session(RAW, name, N, i) for i, name in enumerate(("20261201_100000", "20261201_110000", "20261201_120000"))]
NOTES = os.path.join(RAW, "notes")                                   # a folder that is no recording
os.makedirs(NOTES)
open(os.path.join(NOTES, "readme.txt"), "w").close()
open(os.path.join(RAW, "loose.txt"), "w").close()                    # a file beside the folders: the picker must not offer it

# ---------------------------------------------------------------- the picker: Qt's own dialog, several folders, real clicks (in both of its views)
def exercise(mode, label):
    """A dialog in view mode `mode` (Detail = the tree with columns, which is Qt's default; List = the plain list): Ctrl-click and Shift-click on the view that is shown."""
    dlg = qtk.dirs_dialog(None, "pick", RAW)
    dlg.setViewMode(mode)
    dlg.resize(760, 460)
    dlg.show()
    lists = [v for v in dlg.findChildren(QListView) + dlg.findChildren(QTreeView) if v.objectName() in ("listView", "treeView")]
    ok(len(lists) == 2 and all(v.selectionMode() == QAbstractItemView.SelectionMode.ExtendedSelection for v in lists), f"{label}: both file lists of the dialog take several picks (extended selection)")
    ok(dlg.fileMode() == QFileDialog.FileMode.Directory and bool(dlg.testOption(QFileDialog.Option.DontUseNativeDialog)), f"{label}: it is Qt's own dialog (not Windows' one-folder picker), in folder mode")
    view = dlg.findChild(QTreeView if mode == QFileDialog.ViewMode.Detail else QListView, "treeView" if mode == QFileDialog.ViewMode.Detail else "listView")
    for _ in range(100):
        QTest.qWait(30)
        if view.isVisible() and view.model().rowCount(view.rootIndex()) >= 4:
            break
    QTest.qWait(150)                                                    # (the view lays its rows out a moment after they arrive)
    root = view.rootIndex()
    names = [view.model().index(r, 0, root).data() for r in range(view.model().rowCount(root))]
    ok(view.isVisible() and sorted(names) == sorted(["20261201_100000", "20261201_110000", "20261201_120000", "notes"]), f"{label}: the shown list has the four folders and not the loose file ({names})")

    def click(name, mod=Qt.KeyboardModifier.NoModifier):
        idx = view.model().index(names.index(name), 0, root)
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, mod, view.visualRect(idx).center())
        QTest.qWait(400)                                                # (longer than a double-click, so no click counts as the second half of one)

    click("20261201_100000")
    click("20261201_120000", Qt.KeyboardModifier.ControlModifier)
    got = base(qtk.picked_dirs(dlg))
    ok(got == ["20261201_100000", "20261201_120000"], f"{label}: click, then Ctrl-click: the two folders are picked, sorted ({got})")
    click("20261201_110000")
    click("notes", Qt.KeyboardModifier.ShiftModifier)
    got = base(qtk.picked_dirs(dlg))
    ok(got == ["20261201_110000", "20261201_120000", "notes"], f"{label}: click, then Shift-click: the range between them is picked ({got})")
    dlg.accept()
    got = base(qtk.picked_dirs(dlg))
    ok(dlg.result() == 1 and got == ["20261201_110000", "20261201_120000", "notes"], f"{label}: accepting the dialog keeps all the picks, not only the first ({got})")
    dlg.close()


def base(paths):
    return [os.path.basename(p) for p in paths]


exercise(QFileDialog.ViewMode.Detail, "details view")
exercise(QFileDialog.ViewMode.List, "list view")


class Stub:
    def __init__(self, code, files):
        self.code, self.files = code, files

    def exec(self):
        return self.code

    def selectedFiles(self):
        return self.files


real = qtk.dirs_dialog
qtk.dirs_dialog = lambda *a, **k: Stub(0, S)
ok(qtk.ask_dirs(None, "x") == [], "a cancelled picker gives no folders (even when something was highlighted)")
qtk.dirs_dialog = lambda *a, **k: Stub(1, [S[1], S[0], S[0], os.path.join(RAW, "loose.txt"), os.path.join(RAW, "gone")])
got = qtk.ask_dirs(None, "x")
ok(base(got) == ["20261201_100000", "20261201_110000"], f"an accepted picker gives the folders, sorted, each once, no file and no missing path ({base(got)})")
qtk.dirs_dialog = real

# ---------------------------------------------------------------- which folders are recordings
s, sk, ex = gimble_ext.find_sessions([S[2], S[0]])
ok(base(s) == ["20261201_100000", "20261201_120000"] and sk == [] and not ex, "two picked sessions are those two, sorted, nothing skipped")
s, sk, ex = gimble_ext.find_sessions([S[0], NOTES, S[1]])
ok(len(s) == 2 and base(sk) == ["notes"] and not ex, "a folder that is no recording is skipped and named, the others are taken")
s, sk, ex = gimble_ext.find_sessions([RAW])
ok(len(s) == 3 and sk == [] and ex, "the folder that holds the sessions gives all three and says it was opened")
s, sk, ex = gimble_ext.find_sessions([RAW, S[1]])
ok(len(s) == 3, "a session picked beside the folder that holds it is counted once")
s, sk, ex = gimble_ext.find_sessions([os.path.join(RAW, "gone")])
ok(s == [] and base(sk) == ["gone"], "a folder that does not exist is skipped, not an error")
s, sk, ex = gimble_ext.find_sessions([NOTES])
ok(s == [] and base(sk) == ["notes"], "a pick of only a non-recording gives no sessions")
ok("notes" in gimble_ext.skipped_text([NOTES]) and gimble_ext.skipped_text([]) == "", "the skipped line names the folder; no line when nothing was skipped")
many = [os.path.join(RAW, f"f{i}") for i in range(8)]
ok("and 3 more" in gimble_ext.skipped_text(many), "a long list of skipped folders names five and counts the rest")


# ---------------------------------------------------------------- the import, on a made-up window
class Win:
    def __init__(self, project):
        self.project = project
        self._bg_job = False
        self._sessions_refresh = None
        self.progress = []

    def ensure_saved(self, why):
        return True

    def set_progress(self, t):
        self.progress.append(t)

    def post(self, fn):
        fn()

    def _refresh_image_list(self):
        pass

    def _update_status(self):
        pass


LOG = {"yesno": [], "int": [], "info": [], "error": []}
ASK = {"dirs": [], "yes": True}
qtk.ask_dirs = lambda *a, **k: ASK["dirs"]
qtk.yesno = lambda parent, title, text, default_no=False: (LOG["yesno"].append((title, text)), ASK["yes"])[1]
qtk.ask_int = lambda parent, title, label, initial=1, minimum=1, maximum=1_000_000: (LOG["int"].append(title), 1)[1]
qtk.info = lambda parent, title, text: LOG["info"].append((title, text))
qtk.error = lambda parent, title, text: LOG["error"].append((title, text))


def run_import(win, dirs, path=None):
    for k in LOG:
        LOG[k].clear()
    ASK["dirs"] = dirs
    gimble_ext.import_gimble_session(win, path)
    t0 = time.time()
    while win._bg_job and time.time() - t0 < 60:
        time.sleep(0.05)


P = ac.Project(os.path.join(TMP, "P.annotator"))
win = Win(P)
run_import(win, [S[2], S[0], NOTES])
ok(len(P.manifest["images"]) == 2 * N, f"two of three picked sessions and a non-recording: {len(P.manifest['images'])} pictures in the project (8 expected)")
ok(len(LOG["int"]) == 1 and LOG["yesno"] == [], "ONE question about the sample interval, and no 'Import all sessions?'")
msg = LOG["info"][0][1] if LOG["info"] else ""
ok("from 2 session(s)" in msg and "notes" in msg and "Skipped 1" in msg, f"the message says 2 sessions and names the skipped folder ({msg!r})")
ok(os.path.isdir(os.path.join(P.sessions_dir, "20261201_100000")) and os.path.isdir(os.path.join(P.sessions_dir, "20261201_120000")) and not os.path.isdir(os.path.join(P.sessions_dir, "20261201_110000")),
   "exactly the picked sessions are in the project")

run_import(win, S)
ok(len(P.manifest["images"]) == 3 * N and len(LOG["int"]) == 1 and LOG["yesno"] == [], f"all three picked: 12 pictures, one question, no 'import all' ({len(P.manifest['images'])})")
ok("Added 4 new" in LOG["info"][0][1] and "already in the project" in LOG["info"][0][1], "only the third was new; the other two were left alone")

run_import(win, S)
ok(len(P.manifest["images"]) == 3 * N and "Added 0 new" in LOG["info"][0][1], "the same three again add nothing")

P2 = ac.Project(os.path.join(TMP, "P2.annotator"))
win2 = Win(P2)
run_import(win2, [S[1]])
ok(len(P2.manifest["images"]) == N and LOG["yesno"] == [] and len(LOG["int"]) == 1, "one session folder: as before (one session, no 'import all')")

P3 = ac.Project(os.path.join(TMP, "P3.annotator"))
win3 = Win(P3)
run_import(win3, [RAW])
ok(len(LOG["yesno"]) == 1 and LOG["yesno"][0][0] == "Import all sessions?" and "3 session(s)" in LOG["yesno"][0][1] and len(P3.manifest["images"]) == 3 * N,
   "the folder that holds the sessions still asks 'Import all sessions?' once, then imports all three")

P4 = ac.Project(os.path.join(TMP, "P4.annotator"))
win4 = Win(P4)
ASK["yes"] = False
run_import(win4, [RAW])
ok(len(P4.manifest["images"]) == 0 and LOG["int"] == [], "answering No to 'Import all sessions?' imports nothing and asks nothing more")
ASK["yes"] = True

run_import(win4, [])
ok(len(P4.manifest["images"]) == 0 and LOG["error"] == [] and LOG["int"] == [] and LOG["yesno"] == [], "a cancelled picker does nothing, and says nothing")

run_import(win4, [NOTES])
ok(len(P4.manifest["images"]) == 0 and len(LOG["error"]) == 1 and LOG["error"][0][0] == "Not a Gimble session", "a pick of only a non-recording is refused in words")

run_import(win4, [], path=S[0])
ok(len(P4.manifest["images"]) == N and LOG["yesno"] == [], "a folder handed over by another add-on (path=...) is imported without the picker, as before")

print("FAILED: " + "; ".join(FAILS) if FAILS else "pick several sessions: ALL OK")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if FAILS else 0)
