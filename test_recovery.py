"""
Recovery copies (recovery.py, recovery_keeper.py) and the "Saved" text of Ctrl+S (autosave.py, gpd_app.py), headless, with a fake clock.

  the files: written in one step, read back, found by the scan, out of date when the person's file is newer, left alone when another program that is
             running owns them, the writer thread keeps the order (a write then a remove leaves nothing) and writes the newest of two asks once
  the keeper: a blank new tab leaves no copy; an edit leaves one QUIET_S after it (not before); changes that never stop leave one after MAX_WAIT_S; the
             person's file, the tab's Undo / Redo and its unsaved mark are never touched; no rebuild; nothing during a drag; undo back to the saved state or a
             save removes the copy; the cost of a look is paid for by waiting; a full disk shows nowhere
  Ctrl+S:    saves at once even when nothing changed, says "Saved hh:mm:ss" (green) beside the switch whether or not it is on, red with the reason on a failure
  AutoSave:  waits while a part has unbuilt sketch edits or a drawing has a tool half done; the copy does not wait
  after a crash: Restore (the tab points at the file, marked unsaved), Open as separate tabs, a file that is open already, Discard, Not now; for a Part, an
             Assembly, a Drawing, a Sheet, a Document, a Circuit; closing a tab or the window removes the copy
"""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import hashlib
import json
import os
import sys
import tempfile
import threading
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["OPARA_DEV_ADDONS"] = os.path.join(HERE, "dev_addons")
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, HERE)
import recovery

TMP = tempfile.mkdtemp(prefix="opara_rec_")
recovery.FOLDER = os.path.join(TMP, "rec")
N = [0]


def ok(cond, what):
    N[0] += 1
    assert cond, what


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


# =============================================================================================================== the files (no Qt)
eid = recovery.id_for_path(os.path.join(TMP, "a.gpd"))
ok(eid == recovery.id_for_path(os.path.join(TMP, "sub", "..", "a.gpd")), "one id per file, however the path is spelled")
ok(recovery.new_token().startswith("u-") and recovery.new_token() != recovery.new_token(), "a token per unsaved document")
meta = {"path": os.path.join(TMP, "a.gpd"), "title": "a.gpd", "kind": "Part", "ext": ".gpd", "time": time.time(), "pid": os.getpid()}
recovery.write_now(eid, meta, b'{"x":1}')
es = recovery.scan()
ok(len(es) == 1 and es[0].id == eid and es[0].payload() == b'{"x":1}' and es[0].ext == ".gpd" and es[0].path == meta["path"], "written and read back")
ok(not [f for f in os.listdir(recovery.folder()) if f.endswith(".tmp")], "no temporary file is left")
# a file that was saved after the copy was made: the copy is out of date and the scan removes it
open(meta["path"], "w").write("saved")
os.utime(meta["path"], (time.time() + 5, time.time() + 5))
ok(recovery.scan() == [] and not os.path.exists(recovery.file_of(eid)), "out of date: removed by the scan")
recovery.write_now(eid, dict(meta, time=time.time() + 20), b"newer")
ok(len(recovery.scan()) == 1, "newer than the file: offered")
os.remove(meta["path"])
ok(len(recovery.scan()) == 1, "the file is gone: the copy is all that is left")
recovery.remove_now(eid)
# another program that is running owns its copies; a program that is gone does not
recovery.write_now("u-live", dict(meta, path=None, pid=os.getpid() + 1), b"x")
recovery.write_now("u-dead", dict(meta, path=None, pid=os.getpid() + 2), b"y")
ids = [e.id for e in recovery.scan(alive=lambda pid: pid == os.getpid() + 1)]
ok(ids == ["u-dead"], ("a running program's copies are not offered", ids))
recovery.remove_now("u-live"); recovery.remove_now("u-dead")
# files that are not copies are left alone
open(os.path.join(recovery.folder(), "junk.rec"), "wb").write(b"not a copy")
open(os.path.join(recovery.folder(), "notes.txt"), "w").write("hello")
ok(recovery.scan() == [] and os.path.exists(os.path.join(recovery.folder(), "junk.rec")), "something that does not read as a copy is ignored, not deleted")
os.remove(os.path.join(recovery.folder(), "junk.rec"))
# retarget: the copy of a file opened as a separate document keeps its content under a new id
recovery.write_now(eid, dict(meta, time=time.time() + 30), b"work")
e = recovery.scan()[0]
e2 = recovery.retarget(e, "u-moved", path=None)
ok(e2.path is None and e2.payload() == b"work" and not os.path.exists(recovery.file_of(eid)) and os.path.exists(recovery.file_of("u-moved")), "retarget")
recovery.remove_now("u-moved")
# the writer thread: order is kept, the newest of two asks wins, removing after writing leaves nothing
recovery.put("w1", meta, b"one")
recovery.put("w1", meta, b"two")
ok(recovery.flush(), "flushed")
ok(recovery.read_header(recovery.file_of("w1"))["size"] == 3 and recovery.scan()[0].payload() == b"two", "the newest content is what is on the disk")
recovery.put("w1", meta, b"three")
recovery.drop("w1")
ok(recovery.flush() and not os.path.exists(recovery.file_of("w1")), "a write then a remove leaves nothing")
recovery.drop("w1")
recovery.put("w1", meta, b"four")
ok(recovery.flush() and os.path.exists(recovery.file_of("w1")), "a remove then a write leaves the copy")
recovery.drop("w1"); recovery.flush()
# a failing disk never raises into the caller; the next write works again
real_write = recovery.write_now
recovery.write_now = lambda *a, **k: (_ for _ in ()).throw(OSError("disk is full"))
recovery.put("w2", meta, b"x"); ok(recovery.flush(), "flushed after a failure")
ok("disk is full" in (recovery.WRITER.error or ""), "the failure is kept for the tooltip")
recovery.write_now = real_write
recovery.put("w2", meta, b"x"); recovery.flush()
ok(recovery.WRITER.error is None and os.path.exists(recovery.file_of("w2")), "the next copy works and clears the failure")
recovery.drop("w2"); recovery.flush()
ok(recovery.scan() == [], "clean")
print("files OK", N[0])

# =============================================================================================================== the keeper, the shell, Ctrl+S
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
app = QApplication([])
import addons, ext
addons.startup(); addons.register_extensions(ext)
import autosave, fileio, gpd_app, recovery_keeper as RK
import pm_model as pm, sk_tools as sk, settings

FAKE = [5000.0]
autosave.clock = lambda: FAKE[0]
autosave.STORE = os.path.join(TMP, "autosave.json")
WARN, ASKED = [], []
QMessageBox.warning = staticmethod(lambda *a, **k: WARN.append(a[2:]) or QMessageBox.StandardButton.Ok)
QMessageBox.information = staticmethod(lambda *a, **k: ASKED.append(a[2:]) or QMessageBox.StandardButton.Ok)
ANSWER = [QMessageBox.StandardButton.Discard]
QMessageBox.question = staticmethod(lambda *a, **k: ANSWER[0])
TARGET = [os.path.join(TMP, "part.gpd")]
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (TARGET[0], ""))


def new_shell():
    s_ = type("Shell", (*ext.SHELL_MIXINS, gpd_app.AppShell), {})()
    s_.autosave.timer.stop()                          # (the test ticks by hand: a real timer must not tick a window the test is not looking at)
    return s_


def tick(sh, seconds=1.0, n=1):
    for _ in range(n):
        FAKE[0] += seconds
        sh.autosave.tick()


def copies():
    recovery.flush()
    return {e.id: e for e in recovery.scan()}


def edit(w):
    d = w.doc
    w.snapshot()
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    sk.add_rect_corner(m, (0, 0), (5, 5)); sk.solve_model(m); d.store_sketch(s["id"])
    w.update_all()


sh = new_shell()
A, K = sh.autosave, sh.autosave.keeper
w = sh.new_part()
sh.tabs.setCurrentWidget(w)
# --- a blank new tab leaves no copy
tick(sh, 1.0, 10)
ok(copies() == {}, "a blank new part leaves no copy")
# --- an edit leaves one QUIET_S after it, not before
edit(w)
tick(sh, 1.0, 1)
ok(copies() == {}, "not yet: the person may still be at it")
tick(sh, 1.0, int(RK.QUIET_S) + 1)
c = copies()
ok(len(c) == 1, ("the copy of an unsaved part", c))
e = next(iter(c.values()))
ok(e.path is None and e.ext == ".gpd" and e.id.startswith("u-") and e.pid == os.getpid(), "an unnamed part: a token, no file, the part extension")
back = pm.Document.from_json(e.payload().decode())
ok(len(back.features) == len(w.doc.features) and back.features[0]["kind"] == "sketch", "the copy is the part as it is now")
ok(RK.recovery.digest(e.payload()) == K.state(w)["hash"], "the keeper knows what it wrote")
# --- nothing changed: nothing is written again
n_writes = []
real_put = recovery.put
recovery.put = lambda *a, **k: (n_writes.append(1), real_put(*a, **k))[1]
tick(sh, 1.0, 40)
ok(n_writes == [], "nothing changed, nothing written")
# --- changes that never stop: a copy after MAX_WAIT_S, not before
for _ in range(int(RK.MAX_WAIT_S) - 2):
    edit(w); tick(sh, 1.0)
ok(n_writes == [], "still being edited: no copy yet")
for _ in range(4):
    edit(w); tick(sh, 1.0)
ok(len(n_writes) >= 1, "a copy is made even though the edits never stopped (MAX_WAIT_S)")
recovery.put = real_put
# --- Ctrl+S on a part with no file: asks for a name, saves, says so; the copy goes
undo_before, tab_text_before = len(w.undo), sh.tabs.tabText(sh.tabs.indexOf(w))
TARGET[0] = os.path.join(TMP, "part.gpd")
sh.acts["save"].trigger()
ok(w.path == TARGET[0] and os.path.isfile(TARGET[0]), "Ctrl+S saved the new part")
ok(A.status.text().startswith("Saved ") and "c00000" not in A.status.styleSheet() and "1a7f37" in A.status.styleSheet(), ("the text says Saved, in green", A.status.text(), A.status.styleSheet()))
ok(not A.switch.isChecked(), "the switch was off: the text still shows")
ok(copies() == {}, "saved: the copy is gone")
ok(not sh.tab_dirty(w), "saved: not dirty")
# the green goes after a few seconds
FAKE[0] += autosave.FLASH_S + 0.5; A.sync()
ok("1a7f37" not in A.status.styleSheet() and A.status.text().startswith("Saved "), "the text stays, the green goes")
# --- Ctrl+S saves at once even when nothing changed
writes = []
real_wt = fileio.write_text
fileio.write_text = lambda p, t, e="utf-8": (writes.append(p), real_wt(p, t, e))[1]
t0 = A.status.text()
sh.acts["save"].trigger()
ok(writes == [TARGET[0]] and A.status.text().startswith("Saved "), "Ctrl+S writes even though nothing changed")
# --- a part with a file: the copy never touches the file, the tab's history or its unsaved mark; no rebuild
before = sha(TARGET[0])
edit(w)
saved_json_before = w.saved_json
ub = len(w.undo)
rebuilds = []
real_ua, real_eb = w.update_all, w.ensure_built
w.ensure_built = lambda *a, **k: (rebuilds.append("ensure"), real_eb(*a, **k))[1]
tick(sh, 1.0, int(RK.QUIET_S) + 2)
c = copies()
pid_ = recovery.id_for_path(TARGET[0])
ok(list(c) == [pid_] and c[pid_].path == TARGET[0], ("one copy, under the file's own id", list(c)))
ok(sha(TARGET[0]) == before and w.saved_json == saved_json_before and len(w.undo) == ub, "the file, the saved state and Undo are untouched")
ok(rebuilds == [] and sh.tab_dirty(w), "no rebuild, and the tab still says it has unsaved changes")
sh.refresh_titles()
ok(sh.tabs.tabText(sh.tabs.indexOf(w)).endswith("*"), "the star is on")
w.ensure_built = real_eb
# --- undo back to the saved state: nothing to bring back
w.do_undo()
tick(sh, 1.0, int(RK.QUIET_S) + 2)
ok(not sh.tab_dirty(w) and copies() == {}, "back to the saved state: the copy goes")
# --- Save then edit then Ctrl+S removes the copy
edit(w); tick(sh, 1.0, int(RK.QUIET_S) + 2)
ok(len(copies()) == 1, "a copy again")
sh.acts["save"].trigger()
ok(copies() == {} and not sh.tab_dirty(w), "Ctrl+S removes the copy at once")
# --- nothing during a drag, a moment after it
edit(w)
real_mb = QApplication.mouseButtons
QApplication.mouseButtons = staticmethod(lambda: Qt.MouseButton.LeftButton)
tick(sh, 1.0, int(RK.QUIET_S) + 4)
ok(copies() == {}, "no copy during a drag")
QApplication.mouseButtons = real_mb
tick(sh, RK.BUSY_S + 0.1, 3)
ok(len(copies()) == 1, "a copy a moment after the drag")
# --- the cost of a look is paid for by waiting (the same duty budget as the star after the tab name)
st = K.state(w)
real_dump = w.rec_dump
def slow():
    time.sleep(0.06)
    return real_dump()
w.rec_dump = slow
edit(w)
tick(sh, 1.0, int(RK.QUIET_S) + 2)
gap = st["next"] - FAKE[0]
ok(gap >= 0.05 * (1 / RK.DUTY - 1) - 1.5, ("a slow look is followed by a long wait", gap))
w.rec_dump = real_dump
st["next"] = 0.0
# --- the real test is not run on every tick of an idle tab
real_td = sh.tab_dirty
cnt = []
sh.tab_dirty = lambda t: (cnt.append(1), real_td(t))[1]
tick(sh, 1.0, 90)
ok(len(cnt) <= 90 / RK.SAFETY_S + 2, ("an idle tab is not tested at every tick", len(cnt)))
sh.tab_dirty = real_td
# --- a full disk shows nowhere and the next copy works
recovery.write_now = lambda *a, **k: (_ for _ in ()).throw(OSError("disk is full"))
edit(w); tick(sh, 1.0, int(RK.QUIET_S) + 2); recovery.flush()
ok(WARN == [], "no dialog for a copy that could not be written")
recovery.write_now = real_write
edit(w); tick(sh, 1.0, int(RK.QUIET_S) + 2)
ok(len(copies()) == 1 and recovery.WRITER.error is None, "written once the disk works again")
sh.acts["save"].trigger()
ok(copies() == {}, "saved")
fileio.write_text = real_wt
print("keeper / Ctrl+S OK", N[0])

# --- a failing Ctrl+S: a dialog and red text with the reason; a False from a tab that has a file says so in red too
orig_save = w.save
def boom(*a, **k): raise OSError("the disk is full")
w.save = boom
sh.acts["save"].trigger()
ok(len(WARN) == 1 and "the disk is full" in A.status.text() and "c00000" in A.status.styleSheet(), ("red, with the reason", A.status.text()))
w.save = lambda *a, **k: False
sh.acts["save"].trigger()
ok("Could not save" in A.status.text() and "c00000" in A.status.styleSheet(), "a save that says False is shown as a failure")
w.save = orig_save
sh.acts["save"].trigger()
ok(A.status.text().startswith("Saved ") and "c00000" not in A.status.styleSheet(), "and the next save that works says Saved")
# a cancelled name does not claim anything
w2 = sh.new_part(); sh.tabs.setCurrentWidget(w2)
A.sync(); msg_before = A.status.text()
TARGET[0] = ""
sh.acts["save"].trigger()
ok(w2.path is None and not A.status.text().startswith("Saved "), "a cancelled Save says nothing about having saved")
TARGET[0] = os.path.join(TMP, "second.gpd")
sh.close_tab(sh.tabs.indexOf(w2))

# --- AutoSave (the real file) waits for a sketch that is not built yet, and for a drawing tool; the copy does not wait
sh.tabs.setCurrentWidget(w)
A.set_on(w, True)
edit(w)
w.stale = True
wr = []
fileio.write_text = lambda p, t, e="utf-8": (wr.append(p), real_wt(p, t, e))[1]
tick(sh, autosave.interval() + 0.1, 3)
ok(wr == [] and len(copies()) == 1, "AutoSave waits for the sketch to be left; the recovery copy was made anyway")
w.stale = False
tick(sh, autosave.DEFER_S + 0.1, 2)
ok(wr == [TARGET[0].replace("second", "part")] or len(wr) == 1, "...and saves when the sketch is left")
ok(A.status.text().startswith("AutoSaved "), ("AutoSave says AutoSaved", A.status.text()))
fileio.write_text = real_wt
A.set_on(w, False)
print("AutoSave waits OK", N[0])

# =============================================================================================================== other tabs: hooks, restore
import dr_tab, dr_model
import sh_tab, sh_book
import dc_tab, dc_file
import circuits_tab
dr_tab.DrawingTab.ASK_SHEET = False

# --- a Drawing: the copy leaves out what still follows the pointer, and never ends the tool
dw = sh.new_addon_tab("drawing"); sh.tabs.setCurrentWidget(dw)
ok(dw is not None, "a drawing tab")
c_ = dw.canvas
dw.d.add_note("hello", (50, 50)) if hasattr(dw.d, "add_note") else None
first = dw.rec_dump()
ok(first[0] == dr_model.EXT, "the drawing extension")
ids_before = {x["id"] for k, v in json.loads(first[1]).items() if isinstance(v, list) for x in v if isinstance(x, dict) and "id" in x}
float_id = None
for k in ("notes", "dims", "balloons", "marks", "lines", "tables"):
    lst = getattr(dw.d, k, None)
    if lst:
        float_id = lst[-1]["id"]
        break
if float_id is not None:
    c_.float_annot = float_id
    cut = {x["id"] for k, v in json.loads(dw.rec_dump()[1]).items() if isinstance(v, list) for x in v if isinstance(x, dict) and "id" in x}
    ok(float_id not in cut and float_id in {x["id"] for k in ("notes", "dims", "balloons", "marks", "lines", "tables") for x in getattr(dw.d, k, [])},
       "a dimension that follows the pointer is left out of the copy, and stays in the drawing")
    c_.float_annot = None
c_.tool = "dim"
ok(dw.autosave_busy(), "a tool in use: AutoSave waits")
c_.tool = None
ok(not dw.autosave_busy(), "no tool: AutoSave does not wait")
# the file is written through a temporary file (a crash leaves the old file whole)
wr = []
fileio.write_text = lambda p, t, e="utf-8": (wr.append(p), real_wt(p, t, e))[1]
dp = os.path.join(TMP, "d1" + dr_model.EXT)
dw.path = None
TARGET[0] = dp
sh.acts["save"].trigger()
ok(wr == [dp] and os.path.isfile(dp), "a drawing is written the safe way")
fileio.write_text = real_wt
sh.close_tab(sh.tabs.indexOf(dw))
print("drawing hooks OK", N[0])


def make_part_file(shell, path, n_edits):
    p = shell.new_part(); shell.tabs.setCurrentWidget(p)
    for _ in range(n_edits):
        edit(p)
    TARGET[0] = path
    shell.save_now()
    return p


def crash(shell):
    """What a crash leaves: the copies are on the disk, nothing else is done (no close, no forget)."""
    recovery.flush()
    shell.autosave.timer.stop()


def new_start():
    """A new run of the program: a new window, no tabs, the question about the copies."""
    s2 = new_shell()
    return s2


# --- Restore: a part that was saved once and edited after that
pp = os.path.join(TMP, "restored.gpd")
p1 = make_part_file(sh, pp, 1)
file_v1 = sha(pp)
edit(p1); edit(p1)
tick(sh, 1.0, int(RK.QUIET_S) + 2)
ok(len(copies()) >= 1 and recovery.id_for_path(pp) in copies(), "a copy of the edited part")
features_v2 = len(p1.doc.features)
crash(sh)
sh2 = new_shell()
asked = []
sh2.ask_recovery = lambda es: (asked.append([e.path for e in es]), "restore")[1]
before_n = sh2.tabs.count()
opened = sh2.offer_recovery()
ok(opened >= 1 and pp in sum(asked, []), ("the question lists the file", asked))
tabs = {getattr(sh2.tabs.widget(i), "path", None): sh2.tabs.widget(i) for i in range(sh2.tabs.count())}
r = tabs.get(pp)
ok(r is not None and len(r.doc.features) == features_v2, "restored: the tab points at the file and holds the unsaved work")
ok(sha(pp) == file_v1, "the person's file is as it was")
sh2.refresh_titles()
ok(sh2.tab_dirty(r) and sh2.tabs.tabText(sh2.tabs.indexOf(r)).endswith("*"), "restored tabs are marked as not saved")
ok(not any(os.path.basename(k or "").startswith(".opara-recovered-") for k in tabs) and
   not [f for f in os.listdir(TMP) if f.startswith(".opara-recovered-")], "no temporary file is left, none is a tab's path")
ok(not [k for k in sh2._recent_seen if ".opara-recovered-" in k], "the temporary file is never in the recent list")
sh2.tabs.setCurrentWidget(r)
sh2.acts["save"].trigger()
ok(sha(pp) != file_v1 and not sh2.tab_dirty(r), "saving puts the recovered work into the file and clears the mark")
ok(sh2.autosave.status.text().startswith("Saved "), "...and says so")
tick(sh2, 1.0, 3)
ok(recovery.id_for_path(pp) not in copies(), "...and the copy is gone")
# --- Open as separate tabs
p2 = make_part_file(sh2, os.path.join(TMP, "sep.gpd"), 1)
edit(p2); tick(sh2, 1.0, 1)
sh2.tabs.setCurrentWidget(p2)
tick(sh2, 1.0, int(RK.QUIET_S) + 2)
sp = p2.path; file_s = sha(sp)
crash(sh2)
sh3 = new_shell()
sh3.ask_recovery = lambda es: "copies"
sh3.offer_recovery()
unsaved = [sh3.tabs.widget(i) for i in range(sh3.tabs.count()) if getattr(sh3.tabs.widget(i), "path", None) is None]
ok(len(unsaved) >= 1 and all(sh3.tab_dirty(t) for t in unsaved), "a separate tab with no file, marked as not saved")
ok(sha(sp) == file_s, "the file is not touched")
cs = copies()
ok(recovery.id_for_path(sp) not in cs and any(k.startswith("u-") for k in cs), "the copy now belongs to the separate tab")
# --- the file is open in a tab already: it comes back as a separate tab and says so
crash(sh3)
sh4 = new_shell()
op = sh4.open_path(sp); sh4.tabs.setCurrentWidget(op)
edit(op); tick(sh4, 1.0, int(RK.QUIET_S) + 2)
ok(recovery.id_for_path(sp) in copies(), "a copy of the file that was opened and edited")
crash(sh4)
sh5 = new_shell()
sh5.open_path(sp)
sh5.ask_recovery = lambda es: "restore"
ASKED.clear()
sh5.offer_recovery()
ok(ASKED and "separate tab" in str(ASKED[0]), ("a note says it", ASKED))
ok(sum(1 for i in range(sh5.tabs.count()) if getattr(sh5.tabs.widget(i), "path", None) == sp) == 1, "never two tabs of one file")
# --- Not now keeps them; Discard removes them
crash(sh5)
sh6 = new_shell()
n_before = len(copies())
ok(n_before >= 1, "copies are there")
sh6.ask_recovery = lambda es: None
ok(sh6.offer_recovery() == 0 and len(copies()) == n_before and sh6.tabs.count() == 0, "Not now: nothing opens, nothing is removed")
sh6.ask_recovery = lambda es: "discard"
sh6.offer_recovery()
ok(copies() == {}, "Discard removes them")
print("restore OK", N[0])

# --- every kind of tab: a blank one leaves no copy, an edit leaves one, a crash brings it back as a tab that is marked unsaved and holds the work
def edit_assembly(t):
    t.snapshot(); t.asm.params["Width"] = "42"; t.update_all()

def edit_drawing(t):
    t.d.add_note("recovered note", (50.0, 50.0)); t.commit("note")

def edit_sheet(t):
    sheet = t.wb.sheet_names()[0]
    t.wb.set_input(sheet, 0, 0, "recovered")

def edit_doc(t):
    t.qdoc.setPlainText("recovered words")

def edit_circuit(t):
    t.scene.add_part("R", 100, 100); t.dirty = True

def edit_controls(t):
    t.sections[0].num.setText("recovered"); t.dirty = True

def check_assembly(t): return t.asm.params.get("Width") == "42"
def check_drawing(t): return any(n.get("text") == "recovered note" for n in t.d.notes)
def check_sheet(t): return t.wb.get_sheet(t.wb.sheet_names()[0]).cells.get((0, 0)) is not None
def check_doc(t): return "recovered words" in t.qdoc.toPlainText()
def check_circuit(t): return len(t.scene.to_json()["parts"]) >= 1
def check_controls(t): return t.to_json()["sections"]["transfer_function"]["num"] == "second"

KINDS = [("assembly", lambda s_: s_.new_assembly(), edit_assembly, check_assembly, ".gpa"),
         ("drawing", lambda s_: s_.new_addon_tab("drawing"), edit_drawing, check_drawing, dr_model.EXT),
         ("sheets", lambda s_: s_.new_addon_tab("sheets"), edit_sheet, check_sheet, ".opsheet"),
         ("documents", lambda s_: s_.new_addon_tab("documents"), edit_doc, check_doc, ".opdoc"),
         ("circuits", lambda s_: s_.new_addon_tab("circuits"), edit_circuit, check_circuit, ".opcirc"),
         ("controls", lambda s_: s_.new_addon_tab("controls"), edit_controls, check_controls, ".opctl")]
for name, make, do_edit, check, ext_ in KINDS:
    for f in os.listdir(recovery.folder()):
        os.remove(os.path.join(recovery.folder(), f))
    sa = new_shell()
    t = make(sa)
    ok(t is not None and hasattr(t, "rec_dump"), (name, "the tab can describe itself"))
    sa.tabs.setCurrentWidget(t)
    tick(sa, 1.0, 8)
    ok(copies() == {}, (name, "a blank tab leaves no copy"))
    do_edit(t)
    tick(sa, 1.0, int(RK.QUIET_S) + 4)
    c = copies()
    ok(len(c) == 1 and next(iter(c.values())).ext == ext_, (name, "an edit leaves a copy with the right extension", {k: v.ext for k, v in c.items()}))
    # --- saved once under a name, then edited again: the copy is under the file's own id
    path = os.path.join(TMP, "kind_" + name + ext_)
    TARGET[0] = path
    sa.acts["save"].trigger()
    ok(os.path.isfile(path), (name, "Ctrl+S wrote the file"))
    tick(sa, 1.0, 3)
    ok(copies() == {}, (name, "saved: no copy"))
    first = sha(path)
    do_edit2 = {"assembly": lambda t_: (t_.snapshot(), t_.asm.params.__setitem__("Depth", "7"), t_.update_all()),
                "drawing": lambda t_: (t_.d.add_note("second note", (60.0, 60.0)), t_.commit("note")),
                "sheets": lambda t_: t_.wb.set_input(t_.wb.sheet_names()[0], 1, 1, "second"),
                "documents": lambda t_: t_.qdoc.setPlainText("recovered words and more"),
                "circuits": lambda t_: (t_.scene.add_part("R", 200, 200), setattr(t_, "dirty", True)),
                "controls": lambda t_: (t_.sections[0].num.setText("second"), setattr(t_, "dirty", True))
                }[name]
    do_edit2(t)
    tick(sa, 1.0, int(RK.QUIET_S) + 4)
    c = copies()
    ok(list(c) == [recovery.id_for_path(path)], (name, "the copy of a saved file is under its own id", list(c)))
    ok(sha(path) == first, (name, "the file is untouched by the copy"))
    crash(sa)
    sb = new_shell()
    sb.ask_recovery = lambda es: "restore"
    ok(sb.offer_recovery() == 1, (name, "one tab came back"))
    r = next((sb.tabs.widget(i) for i in range(sb.tabs.count())), None)
    ok(r is not None and r.path == path and sb.tab_dirty(r), (name, "the tab is the file, marked unsaved"))
    sb.tabs.setCurrentWidget(r)
    sb.refresh_titles()
    ok(sb.tabs.tabText(0).endswith("*"), (name, "with the star"))
    ok(sha(path) == first, (name, "the file is as it was until the person saves"))
    ok(check(r), (name, "the recovered tab holds the work"))
    sb.acts["save"].trigger()
    ok(sha(path) != first and not sb.tab_dirty(r), (name, "saved: the file has the recovered work and the mark is gone"))
    tick(sb, 1.0, 3)
    ok(copies() == {}, (name, "and the copy is gone"))
    sb.close_tab(0)
    print(name, "OK", N[0])

# --- closing a tab (saved or discarded) and the window removes the copies; a tab that was never changed leaves nothing
for f in os.listdir(recovery.folder()):
    os.remove(os.path.join(recovery.folder(), f))
sc = new_shell()
t = sc.new_part(); sc.tabs.setCurrentWidget(t)
tick(sc, 1.0, 3); edit(t); tick(sc, 1.0, int(RK.QUIET_S) + 3)
ok(len(copies()) == 1, "a copy")
ANSWER[0] = QMessageBox.StandardButton.Cancel
ok(sc.close_tab(0) is False and len(copies()) == 1, "Cancel keeps the tab and its copy")
ANSWER[0] = QMessageBox.StandardButton.Discard
ok(sc.close_tab(0) is True, "Discard closes the tab")
ok(copies() == {}, "...and removes the copy")
t = sc.new_part(); sc.tabs.setCurrentWidget(t)
tick(sc, 1.0, 3); edit(t); tick(sc, 1.0, int(RK.QUIET_S) + 3)
ok(len(copies()) == 1, "a copy again")
sc.confirm_exit = lambda: True
sc.save_window = lambda: None
sc.close()
ok(copies() == {}, "closing the window (the person decided) leaves no copy")

# --- a change that did not move the counter is still found (the real test runs now and then)
sd = new_shell()
t = sd.new_part(); sd.tabs.setCurrentWidget(t)
tick(sd, 1.0, 3)
t.doc.params["Sneaky"] = "1"                       # (no snapshot, no update_all: the counter does not move)
tick(sd, 1.0, 5)
ok(copies() == {}, "not found at once ...")
tick(sd, 1.0, int(RK.SAFETY_S) + 3)
ok(len(copies()) == 1, "... but within SAFETY_S")
crash(sd)
# --- a copy that an earlier run left, nobody decided about, for a file that is then opened and edited: the old copy is put aside, never overwritten
for f in os.listdir(recovery.folder()):
    os.remove(os.path.join(recovery.folder(), f))
se = new_shell()
pe = os.path.join(TMP, "aside.gpd")
pa = make_part_file(se, pe, 1)
old_id = recovery.id_for_path(pe)
recovery.write_now(old_id, {"path": pe, "title": "aside.gpd", "kind": "Part", "ext": ".gpd", "time": time.time() + 100, "pid": os.getpid() + 3}, b"older work")
sf = new_shell()
t = sf.open_path(pe); sf.tabs.setCurrentWidget(t)
edit(t); tick(sf, 1.0, int(RK.QUIET_S) + 3)
c = copies()
ok(len(c) == 2 and old_id in c and c[old_id].pid == os.getpid(), ("the new copy is under the file's id", {k: v.pid for k, v in c.items()}))
aside = [e for k, e in c.items() if k != old_id]
ok(len(aside) == 1 and aside[0].payload() == b"older work" and aside[0].path == pe, "the older copy is kept, put aside under a token")
crash(sf)
print("tabs OK", N[0])

print("OK recovery")
os._exit(0)
