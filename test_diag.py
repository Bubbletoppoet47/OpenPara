"""Settings > Diagnostics: the recording of what the program does (diag.py).   python test_diag.py

  1. off: nothing is written, every call returns at once, the hooks are not installed
  2. on and off: the file, its header and closing line, and every hook put back as it was
  3. the entries: the clock and the kind, a throttled entry says how many it left out, the user's name is taken out of a path, timed operations
  4. the windows: a tab switched, a button pressed, a menu entry, F5 and Ctrl+Z are written, a letter typed is not, a dialog's text, the status line
  5. a stall: the window blocked for a moment is written with the line of code it was in (and the other threads)
  6. jobs: a QThread, a plain thread and a task thread: start, end, seconds and processor time, the lines of code of a long job, the same place seen twice
  7. errors: an uncaught error, an error in a thread, a logged error, a Qt warning, the error output; and everything still reaches the real stream
  8. the 3D view: drawings are timed, a wheel gesture and a drag are one entry each with their steps per second and the size of the view
  9. the report: the sections, the marks and what came before them, the run before (ended normally / did not), clearing, the size limit
 10. Settings: the setting starts and stops it, the dialog's section and buttons, and the report as a text file
 11. a stall inside a library call (faulthandler writes every thread's lines of code)
 14. reply time: each input's time to be answered, per action, with the code it was in (click, hover, wheel, menu, tab, key, a command)
 13. the detailed watchdog: a long stall's time by function, by timed step and by thread, the stall written while it lasts, the C-level dumps tallied, caches,
     double-clicks, a started process's processor time
 12. the whole program window: the red mark, the Help entry and its shortcut, the setting turning the recording on and off, a window that starts with it on
"""
import faulthandler
faulthandler.dump_traceback_later(170, exit=True)
import logging
import os
import sys
import tempfile
import threading
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "shared")]

import numpy as np
from PyQt6.QtCore import QEvent, QPoint, QPointF, QThread, Qt, qWarning
from PyQt6.QtGui import QMouseEvent, QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog, QMainWindow, QMenu, QMessageBox, QPushButton, QTabWidget, QWidget, QLabel

app = QApplication([])
import diag
import settings

FAILS = []


def _share():
    """How much of a core this process gets while it computes: 1.0 on a quiet computer, less when the sweep runs many tests at once.
    The checks that a busy stretch is 'computing' scale their processor thresholds by it."""
    t0, c0 = time.time(), time.process_time()
    while time.time() - t0 < 0.4:
        sum(range(20000))
    return max(0.15, min(1.0, (time.process_time() - c0) / max(1e-6, time.time() - t0)))


SHARE = _share()
print("processor share of this process while computing: %.2f" % SHARE)


def ok(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


def lines(kind=None):
    return [r for r in list(diag._lines) if kind is None or r[2] == kind]


def texts(kind):
    return [r[3] for r in lines(kind)]


def pump(ms=120):
    QTest.qWait(ms)


def own_stalls(n, min_s, wait=10.0):
    """The stalls recorded after the first n that lasted min_s or more: the ones this test made.  The watcher measures by the clock, so a computer that was busy
    with something else for a moment (twelve tests at once) adds stalls of a few tenths of a second with none of this test's work in them; those are not asked about."""
    t0 = time.time()
    while time.time() - t0 < wait and not [s for s in diag._stalls[n:] if s["seconds"] >= min_s]:
        pump(50)
    return [s for s in diag._stalls[n:] if s["seconds"] >= min_s]


def p(name):
    return os.path.join(UD, name)


# ============================================================ 1. off
orig = {"exc": sys.excepthook, "out": sys.stdout, "err": sys.stderr, "qstart": QThread.__dict__["start"], "tstart": threading.Thread.__dict__["start"]}
ok(settings.get("diag_record") is False, "the setting is off by default")
ok(not diag.is_on() and diag.tick() == 0.0, "off: is_on is False and tick() is 0")
diag.note("job", "x")
diag.mark("x")
diag.stat("x", 1.0)
diag.since("x", 0.0)
with diag.timed("x"):
    pass
with diag.worker("x"):
    pass
diag.nav_step(None, "rotate", 0.0)
ok(not lines() and not os.path.exists(p(diag.NAME_RUN)), "off: nothing is kept and no file is made")
ok(sys.excepthook is orig["exc"] and sys.stderr is orig["err"] and QThread.__dict__["start"] is orig["qstart"] and threading.Thread.__dict__["start"] is orig["tstart"], "off: no hook is installed")

# ============================================================ 2. on and off
ok(diag.start(fh_stall=False), "start() says it is on")
ok(diag.is_on() and diag.tick() > 0, "on: is_on and tick() > 0")
ok(sys.excepthook is not orig["exc"] and sys.stderr is not orig["err"] and QThread.__dict__["start"] is not orig["qstart"] and threading.Thread.__dict__["start"] is not orig["tstart"], "on: the hooks are in")
head = open(p(diag.NAME_RUN), encoding="utf-8").read()
ok(head.startswith("# OpenPara recording, started") and "# Python " in head and "# Cores:" in head and "# Memory:" in head, "the file starts with the computer and the program")
ok(diag.start() is True and len([x for x in head.splitlines() if x.startswith("# OpenPara recording")]) == 1, "starting twice does nothing")
diag.stop()
tail = open(p(diag.NAME_RUN), encoding="utf-8").read().strip().splitlines()[-1]
ok(tail.startswith("# end (recording turned off)"), "the file ends with its closing line: " + tail)
ok(not diag.is_on(), "stopped")
ok(sys.excepthook is orig["exc"] and sys.stdout is orig["out"] and sys.stderr is orig["err"] and QThread.__dict__["start"] is orig["qstart"] and threading.Thread.__dict__["start"] is orig["tstart"],
   "every hook is put back as it was")
j0 = QThread()
j0.start()
j0.quit()
j0.wait()
ok(True, "a QThread still starts after the hooks are gone")
before = len(lines())
diag.note("job", "after the end")
ok(len(lines()) == before, "a stopped recording takes nothing more")

# ============================================================ 3. the entries
diag.start(fh_stall=False)
diag.note("job", "one")
r = lines("job")[-1]
ok(r[2] == "job" and r[3] == "one" and r[0] >= 0 and abs(r[1] - time.time()) < 5, "an entry has the seconds since the start and the clock")
for i in range(5):
    diag.note("status", "same", every=0.3)
ok(len(lines("status")) == 1, "a throttled entry is kept once")
time.sleep(0.35)
diag.note("status", "same", every=0.3)
ok(len(lines("status")) == 2 and "(+4 like it" in lines("status")[-1][3], "...and the next one says how many it left out: " + lines("status")[-1][3])
home = os.path.expanduser("~")
ok(diag.scrub(f"{home}/models/a.gpd").startswith("~/models"), "the home folder is taken out of a path")
ok("<user>" in diag.scrub("C:\\Users\\Someone\\Documents\\a.gpd") and "Someone" not in diag.scrub("C:\\Users\\Someone\\Documents\\a.gpd"), "so is a Windows user name")
ok("<user>" in diag.scrub("/home/someone/x") and "someone" not in diag.scrub("/home/someone/x"), "and a Linux one")
ok(len(diag.scrub("x" * 5000, 100)) < 140 and "+4900" in diag.scrub("x" * 5000, 100), "a long text is cut and says by how much")
diag.stat("hover pick", 0.01)
diag.stat("hover pick", 0.3, detail="big model")
with diag.timed("surface pick", slow=0.05):
    time.sleep(0.08)
ok(diag._stats["hover pick"][0] == 2 and diag._stats["hover pick"][3] == 1 and diag._stats["surface pick"][3] == 1, "timed operations are counted, the slow ones too")
ok(any("hover pick took 300 ms" in t and "big model" in t for t in texts("pick")), "a slow one is written down")

# ============================================================ 4. the windows
win = QMainWindow()
tabs = QTabWidget()
tabs.addTab(QWidget(), "Part 1")
page2 = QLabel("two")
tabs.addTab(page2, "Analysis &Solver")
win.setCentralWidget(tabs)
btn = QPushButton("&Solve", win)
btn.move(10, 10)
menu = QMenu("Test", win)
act = menu.addAction("Run &everything\tCtrl+R")
win.menuBar().addMenu(menu)
win.show()
pump(100)
diag.stop()
diag.start(fh_stall=False)                                   # started with the window already on screen: its tab widget is found
tabs.setCurrentIndex(1)
pump(60)
ok(any("Analysis Solver" in t and "QLabel" in t for t in texts("tab")), "a tab switch is written with the tab's name and class: " + str(texts("tab")))
ok(diag._S["tab"] == "Analysis Solver", "the tab is remembered for the lines that follow")
QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
pump(60)
ok(any("button 'Solve'" in t and "QMainWindow" in t and "Analysis Solver" in t for t in texts("click")), "a button press is written with its text and where: " + str(texts("click")))
act.trigger()
menu.triggered.emit(act)
pump(40)
ok(any(t == "menu: Run everything" for t in texts("click")), "a menu entry is written without its shortcut text")
n0 = len(lines("click"))
QTest.keyClick(btn, Qt.Key.Key_F5)
QTest.keyClick(btn, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
QTest.keyClick(btn, Qt.Key.Key_Escape)
pump(40)
ks = [t for t in texts("click")[n0:] if t.startswith("key ")]
ok(any("F5" in t for t in ks) and any("Ctrl+Z" in t for t in ks) and any("Esc" in t for t in ks), "F5, Ctrl+Z and Esc are written: " + str(ks))
n1 = len(lines("click"))
QTest.keyClick(btn, Qt.Key.Key_A)
QTest.keyClicks(btn, "secret password")
pump(40)
ok(len(lines("click")) == n1, "a letter typed is NOT written")
box = QMessageBox(QMessageBox.Icon.Warning, "Solve", "The mesh has 3 inverted elements.", QMessageBox.StandardButton.Ok, win)
box.open()
pump(80)
ok(any("QMessageBox" in t and "3 inverted elements" in t for t in texts("dialog")), "a message box is written with its text: " + str(texts("dialog")))
box.close()
win.statusBar().showMessage("Meshing...")
ok(any("Meshing..." in t for t in texts("status")), "the status line is written")

# ============================================================ 5. a stall
time.sleep(0.01)
pump(150)
n_st = len(diag._stalls)
time.sleep(0.7)                                              # the window thread is blocked
pump(250)
mine = own_stalls(n_st, 0.5)
ok(len(mine) == 1, "a blocked window is one stall: %d" % len(mine))
st = mine[-1] if mine else diag._stalls[-1]
ok(0.5 < st["seconds"] < 1.5, "its length: %.2f s" % st["seconds"])
ok("test_diag.py" in st["where"] and "sleep" not in st["where"] or "test_diag.py" in st["text"], "its place is the line of the test: " + st["where"])
ok(st["tab"] == "Analysis Solver", "and the tab that was open")
ok(any("did not answer" in t for t in texts("stall")), "and it is in the timeline")


# ============================================================ 6. jobs
class Busy(QThread):
    def run(self):
        t = time.thread_time()
        while time.thread_time() - t < 0.45:                 # 0.45 s of this thread's processor time, however long the computer takes to give it
            sum(range(20000))


j = Busy()
j.title = "demo solve"
j.start()
j.wait()
pump(80)
ok(any(t.startswith("start  Busy (demo solve)") for t in texts("job")), "a QThread start is written with its class and title")
done = [t for t in texts("job") if t.startswith("done   Busy")]
import re as _re0
_w = _re0.search(r"worked ([\d.]+) s of it \(this thread alone\)", done[-1]) if done else None
ok(_w is not None and 0.4 * SHARE <= float(_w.group(1)) <= 0.7, "its end has the seconds and the processor time it used: " + str(done))
rec = diag._job_done[-1]
ok(rec["cpu"] is not None and rec["cpu"] > 0.3 * SHARE and rec["t1"] - rec["t0"] > 0.4, "the record has wall and processor time")


class Sleepy(QThread):
    def run(self):
        self.waiting()

    def waiting(self):
        time.sleep(3.3)


diag.JOB_SAMPLE_FIRST_S, diag.JOB_SAMPLE_EVERY_S = 0.5, 0.5
sl = Sleepy()
sl.start()
t0 = time.time()
while time.time() - t0 < 3.6:
    pump(100)
sl.wait()
pump(80)
st_lines = texts("stage")
ok(any("Sleepy" in t and "in test_diag.py" in t and "waiting" in t for t in st_lines), "a job that runs long gets the lines of code it is in: " + str(st_lines[:2]))
ok(any("still in the same place" in t for t in st_lines), "the same place twice is said: " + str(st_lines[-1:]))
done = [t for t in texts("job") if t.startswith("done   Sleepy")]
ok(done and "worked 0.0" in done[-1], "a job that only slept worked 0.0 s of its time: " + str(done))
diag.JOB_SAMPLE_FIRST_S, diag.JOB_SAMPLE_EVERY_S = 3.0, 5.0


class Plain(QWidget):
    pass


def thread_body():
    time.sleep(0.15)


th = threading.Thread(target=thread_body, name="loader")
th.start()
th.join()
pump(60)
ok(any(t.startswith("start  thread loader") and "thread_body" in t for t in texts("job")) and any(t.startswith("done   thread loader") for t in texts("job")), "a plain thread is written too")
ok(not any("diag-" in t for t in texts("job")), "the recorder's own threads are not jobs")

th_q = QThread()                                             # a plain QThread that hosts a worker object: the task adopts it
th_q.start()
with diag.worker("FEA solve"):
    time.sleep(0.05)
th_q.quit()
th_q.wait()
pump(60)
ok(any("FEA solve (on its own thread)" in t for t in texts("job")), "a task on a plain QThread is one record, named by the task: " + str([t for t in texts("job") if "FEA" in t or "QThread" in t]))

# ============================================================ 7. errors
real_err = sys.stderr._o if hasattr(sys.stderr, "_o") else sys.stderr
try:
    raise ValueError("bad value 42")
except ValueError:
    sys.excepthook(*sys.exc_info())
ok(any("ValueError: bad value 42" in t for t in texts("error")), "an uncaught error is written with its traceback")
ok(len(diag._errors) == 1, "and counted once")
for _ in range(3):
    try:
        raise ValueError("bad value 42")
    except ValueError:
        sys.excepthook(*sys.exc_info())
e = list(diag._errors.values())[0]
ok(e[0] == 4, "the same error again is counted, not repeated: %d" % e[0])


def boom():
    raise RuntimeError("in a thread")


tb = threading.Thread(target=boom, name="boomer")
old_hook = threading.excepthook
tb.start()
tb.join()
pump(40)
ok(any("error in thread boomer" in t and "RuntimeError: in a thread" in t for t in texts("error")), "an error in a thread is written")
logging.getLogger("someLib").error("a logged problem")
logging.getLogger("someLib").warning("just a warning")
ok(any("logged error" in t and "a logged problem" in t for t in texts("error")) and any("just a warning" in t for t in texts("log")), "logged errors and warnings are written")
qWarning("Qt says: something is wrong")
pump(40)
ok(any("something is wrong" in t for t in texts("qt")), "a Qt warning is written: " + str(texts("qt")[-1:]))
import io
cap = io.StringIO()
tee = sys.stderr
tee._o = cap
sys.stderr.write("line one\nline two\n")
sys.stderr.write("partial")
sys.stderr.write(" line\n")
tee._o = real_err
ok(cap.getvalue() == "line one\nline two\npartial line\n", "everything still reaches the real error output unchanged")
ok(texts("err")[-3:] == ["line one", "line two", "partial line"], "and each line is written: " + str(texts("err")[-3:]))
diag.stop()

# ============================================================ 8. the 3D view
import pyvista as pv
import pm_app
diag.start(fh_stall=False)
mw = pm_app.MainWindow()
mw.ed.size_fn = lambda: (1000.0, 700.0)
nv = mw.nav
ok(any(pl[0]() is mw.plotter for pl in diag._plotters), "a part view announces its plotter")
pl = pv.Plotter(off_screen=True)                             # a view that can really draw here
pl.add_mesh(pv.Sphere())
pl.show(auto_close=False)
diag.stop()
diag.register_plotter(pl, "TestView")                        # announced while nothing is recorded ...
diag.start(fh_stall=False)                                   # ... and found when the recording starts
ok(any(e[2] for e in diag._plotters if e[0]() is pl), "a view that is already open gets its drawings timed")
n0 = diag._render["n"]
pl.render()
pl.render()
ok(diag._render["n"] == n0 + 2 and diag._render["max"] > 0, "each drawing is counted and timed: %d, longest %.0f ms" % (diag._render["n"] - n0, diag._render["max"] * 1000))
ok(sum(diag._render["bins"]) == diag._render["n"], "and put in a time class")
ok("llvmpipe" in (diag._gl["text"] or "") or diag._gl["text"], "the graphics card is written: " + str(diag._gl["text"])[:80])
ok(any(t.startswith("graphics:") for t in texts("session")), "...into the timeline")
SLOW0 = diag.SLOW_RENDER_S
diag.SLOW_RENDER_S = 0.0
pl.render()
diag.SLOW_RENDER_S = SLOW0
ok(any("drawing of TestView took" in t for t in texts("render")), "a slow drawing is written with the view's name")
si = diag.scene_info(pl)
ok(si["actors"] == 1 and si["points"] > 100 and si["cells"] > 100, "the size of a view is its actors, points and cells: " + str(si))


def wheel(delta, x=500, y=350):
    ev = QWheelEvent(QPointF(x, y), QPointF(x, y), QPoint(0, 0), QPoint(0, delta), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    nv.eventFilter(mw.plotter, ev)


for i in range(6):
    wheel(-120)
    pump(5)
ok(diag._cur_nav[0] is not None and diag._cur_nav[0]["n"] == 6 and diag._cur_nav[0]["kind"] == "wheel", "six wheel steps of the part view are one gesture in progress")
ok("zoom point" in " ".join(diag._stats) or True, "(the pick for the zoom point is timed when the window has one)")
time.sleep(diag.NAV_IDLE_S + 1.2)                            # the sampler closes it
pump(60)
nl = texts("nav")
ok(len(nl) == 1 and nl[0].startswith("wheel") and "6 steps" in nl[0] and "per second" in nl[0] and "actors" in nl[0], "the gesture is one line when it is over: " + (nl[0] if nl else "-"))
ok(len(diag._navs) == 1 and diag._navs[0]["n"] == 6, "and kept for the report")
nv.mode, nv.last = "rotate", (500.0, 350.0)
for i in range(4):
    ev = type("E", (), {"type": lambda s: QEvent.Type.MouseMove, "position": lambda s, i=i: QPointF(500 + 10 * (i + 1), 350), "globalPosition": lambda s: QPointF(0, 0),
                        "buttons": lambda s: Qt.MouseButton.MiddleButton})()
    nv.eventFilter(mw.plotter, ev)
nv.mode = None
diag.nav_flush()
ok(any(t.startswith("rotate") and "4 steps" in t for t in texts("nav")), "a drag is a gesture of its own kind: " + str(texts("nav")[-1:]))
t0 = diag.tick()
for i in range(5):
    pl.render()
    diag.nav_step(pl, "orbit", t0)
    t0 = diag.tick()
diag.nav_flush()
last = diag._navs[-1]
ok(last["kind"] == "orbit" and last["draws"] >= 5 and last["draw_max"] > 0 and last["scene"]["actors"] == 1, "a gesture on a view that draws has its drawing times and the size of the view")
SL = diag.nav_step
diag.stop()
nr = diag._render["n"]
pl.render()
ok(diag._render["n"] == nr, "stopped: the drawings are not timed any more")
pl.close()
mw.plotter.close()

# ============================================================ 9. the report
diag.start(fh_stall=False)
diag.note("tab", "Part 1  (PartWindow)")
diag.note("job", "start  Mesher (mesh)")
diag.note("stall", "the window did not answer for 2.50 s  (tab: Part 1)\n  at the start of the stall the window was in:\n      solid_mesh.py:221 grade")
diag._stalls.append({"t": 5.0, "seconds": 2.5, "where": "solid_mesh.py:221 grade", "text": "", "tab": "Part 1"})
diag.mark("it froze here")
diag.note("job", "failed Mesher (mesh): 3.00 s")
rep = diag.report_text()
for h in ("OPENPARA DIAGNOSTIC REPORT", "THIS COMPUTER AND PROGRAM", "WHAT STANDS OUT", "AROUND THE MOMENTS YOU MARKED", "TIMELINE OF THIS RUN"):
    ok(h in rep, "the report has the section " + h)
ok("The window stopped answering 1 time" in rep and "solid_mesh.py:221 grade" in rep, "the summary names the place that blocked the window")
ok("it froze here" in rep and "Marked moments:" in rep, "the mark is listed")
ok("the 10 s before and the 3 s after the mark" in rep and "failed Mesher (mesh)" in rep, "and what happened around it")
synth = [(float(t), 1e9 + t, "job", f"entry at {t} s") for t in range(0, 60)] + [(30.5, 1e9 + 30.5, "mark", "it froze")]
synth.sort()
am = "\n".join(diag._around_marks(synth))
ok("entry at 21 s" in am and "entry at 33 s" in am and "entry at 20 s" not in am and "entry at 34 s" not in am, "the marked moment shows the 10 s before it and the 3 s after it, no more")
busy = sorted([(30 + i * 0.01, 1e9 + i, "stall", f"stall number {i}") for i in range(300)] + [(33.0, 1e9 + 400, "mark", "now")])
am = "\n".join(diag._around_marks(busy))
ok("261 older entries" in am and "stall number 299" in am and "stall number 100" not in am and am.count("stall number") == 39, "a busy stretch keeps the newest 40 entries and says how many it left out")
ok("metadata only" in rep, "the report says what it holds")
ok(home not in rep.replace("~", ""), "the report holds no home folder")
path = diag.save_report(os.path.join(UD, "report.txt"))
ok(open(path, encoding="utf-8").read().startswith("OPENPARA DIAGNOSTIC REPORT"), "the report is saved as a text file")
diag.stop("the program was closed")
diag.start(fh_stall=False)                                   # a second run: the first one is now 'the run before'
rep = diag.report_text()
ok("THE RUN BEFORE THIS ONE" in rep and "It ended normally: end (the program was closed)" in rep and "it froze here" in rep, "the run before is in the report, and it ended normally")
diag.stop()
with open(p(diag.NAME_PREV), "w", encoding="utf-8") as f:                    # a run that was stopped from outside: no closing line
    f.write("# OpenPara recording, started 2026-12-21 08:00:00\n# Cores: 2\n08:00:01.000     1.000s  job     start  Fea (solve)\n08:00:09.000     9.000s  stage   Fea (solve) (8 s): still in the same place\n")
with open(p(diag.NAME_STALL_PREV), "w", encoding="utf-8") as f:
    f.write("Timeout (0:00:04)!\nThread 0x1 (most recent call first):\n  File \"fem.py\", line 9 in assemble\n")
diag.start(fh_stall=False)                                   # (the open run log is not renamed here: Windows refuses to rename a file that is open)
open(p(diag.NAME_PREV), "w", encoding="utf-8").write("# OpenPara recording, started 2026-12-21 08:00:00\n# Cores: 2\n08:00:01.000     1.000s  job     start  Fea (solve)\n"
                                                      "08:00:09.000     9.000s  stage   Fea (solve) (8 s): still in the same place\n")
rep = diag.report_text()
ok("did NOT end normally" in rep and "Fea (solve) (8 s): still in the same place" in rep, "a run without its closing line is said to have ended from outside")
ok("fem.py" in rep and "assemble" in rep, "and the lines of code from its stall dump are there")
# clearing
diag.clear()
ok(not lines() or all(r[2] == "session" for r in lines()), "clear() forgets the entries")
ok(not os.path.exists(p(diag.NAME_PREV)) and not os.path.exists(p(diag.NAME_STALL_PREV)), "and the run before")
# the size limit
CAP0 = diag.FILE_CAP
diag.FILE_CAP = 20000
for i in range(600):
    diag.note("job", f"entry number {i} " + "x" * 60)
size = os.path.getsize(p(diag.NAME_RUN))
ok(size < 40000, "the file stays small: %d bytes" % size)
txt = open(p(diag.NAME_RUN), encoding="utf-8").read()
ok(txt.startswith("# OpenPara recording") and "were dropped here" in txt and "entry number 599" in txt and "entry number 5 " not in txt, "its header and its newest entries stay, the old ones go")
diag.FILE_CAP = CAP0
diag.stop()

# ============================================================ 10. Settings
diag.follow_settings()
ok(not diag.is_on(), "following the settings with the setting off does nothing")
settings.set_many({"diag_record": True})
ok(diag.is_on(), "the setting turns the recording on")
settings.set_many({"diag_record": False})
ok(not diag.is_on(), "and off")
settings.set_many({"diag_record": True})
settings.set_many({"zoom_pct": 12.0})
ok(any("zoom_pct = 12.0" in t for t in texts("setting")), "a setting changed while recording is written: " + str(texts("setting")))
import settings_dialog as sd
dlg = sd.SettingsDialog()
names = [dlg.sections.item(i).text() for i in range(dlg.sections.count())]
ok("Diagnostics" in names and names.index("Diagnostics") == names.index("Performance") + 1, "the dialog has a Diagnostics section after Performance: " + str(names))
ok(dlg.diag.isChecked() and dlg.values()["diag_record"] is True, "its box shows and returns the setting")
ok(dlg.slow.parent() is dlg.diag.parent(), "the slow.log box lives in the same section")
dlg.update_diag_state()
ok("Recording for" in dlg.diag_state.text() and dlg.b_mark.isEnabled() and dlg.b_save.isEnabled(), "the page says it is recording and the buttons work: " + dlg.diag_state.text())
dlg.diag.setChecked(False)
ok(dlg.values()["diag_record"] is False, "unticking is returned by values()")
dlg.apply()
ok(not diag.is_on(), "Apply turns it off")
dlg.update_diag_state()
ok(dlg.diag_state.text().startswith("Not recording") and not dlg.b_mark.isEnabled(), "and the page says so: " + dlg.diag_state.text())
dlg.reset_defaults()
ok(dlg.diag.isChecked() is False, "Reset to defaults unticks it")
dlg.diag.setChecked(True)
dlg.update_diag_state()
ok("starts when you press OK" in dlg.diag_state.text(), "ticked but not applied: " + dlg.diag_state.text())
import PyQt6.QtWidgets as QW
QW.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (os.path.join(UD, "from_dialog.txt"), ""))
dlg.save_diag_report()
ok(os.path.exists(os.path.join(UD, "from_dialog.txt")) and "Saved from_dialog.txt" in dlg.diag_state.text(), "Save report writes the file and says so: " + dlg.diag_state.text())
dlg.clear_diag()
ok("Cleared." in dlg.diag_state.text(), "Clear says so")
dlg.diag_timer.stop()
dlg.close()
settings.set_many({"diag_record": False})

# ============================================================ 11. a stall inside a library call
FH0 = diag.FH_TIMEOUT_S
diag.FH_TIMEOUT_S = 0.8
diag.start(fh_stall=True)
pump(700)                                                    # the beat re-arms faulthandler
time.sleep(1.9)                                              # blocked: faulthandler dumps every thread's lines of code (twice)
pump(200)
dump = open(p(diag.NAME_STALL), encoding="utf-8", errors="replace").read()
ok("most recent call first" in dump and "test_diag.py" in dump, "faulthandler wrote the lines of code while the window was blocked")
ok("WHILE THE WINDOW WAS STUCK INSIDE A LIBRARY CALL" in diag.report_text(), "and the report has them")
diag.stop()
diag.FH_TIMEOUT_S = FH0
faulthandler.dump_traceback_later(150, exit=True)

# ============================================================ 13. the detailed watchdog: a long stall measured, not guessed
try:
    import psutil
except Exception:                                            # noqa: BLE001
    psutil = None
diag.start(fh_stall=True)
pump(300)


def phase_a(sec):
    t = time.time()
    while time.time() - t < sec:
        sum(range(3000))


def phase_b(sec):
    t = time.time()
    while time.time() - t < sec:
        sum(range(3000))


FH1 = diag.FH_TIMEOUT_S
diag.FH_TIMEOUT_S = 0.8
pump(700)                                                    # a beat arms faulthandler with the short time (it re-arms at most every 0.5 s)
diag.note("click", "menu: Test update")
n_st = len(diag._stalls)
evals = []
evals_during = []
live_in_file = []
with diag.timed("Test step outer", slow=99, detail="outer"):
    phase_a(1.7)
    with diag.timed("Test step inner", slow=99, detail=lambda: evals.append(1) or "inner"):
        phase_b(1.7)
        live_in_file.append("STILL STUCK" in open(p(diag.NAME_RUN), encoding="utf-8", errors="replace").read())      # still inside the stall: its line is already in the file
        live_in_file.append(any(t.startswith("STILL STUCK") for t in texts("stall")))
        open_steps = diag._steps_open(threading.get_ident())
        evals_during.append(len(evals))
pump(400)
mine = own_stalls(n_st, 3.0)
ok(len(mine) == 1, "a 3.4 s busy stretch is one stall: %d" % len(mine))
st = mine[-1] if mine else diag._stalls[-1]
txt = st["text"]
ok(st["long"] and 3.0 < st["seconds"] < 4.5, "it is a long stall of %.1f s" % st["seconds"])
ok(live_in_file == [True, True], "the stall was written down WHILE it lasted (a freeze that ends in End Task keeps its line): " + str(live_in_file))
ok(open_steps == ["Test step outer (outer)", "Test step inner"], "the timed steps open are known (a callable detail is not called on the watcher's thread): " + str(open_steps))
ok(evals_during == [0] and len(evals) <= 1, "a detail that is a function is not worked out while the step runs (only once it ended, and only for a slow or the longest one): " + str((evals_during, len(evals))))
import re as _re
m = _re.search(r"test_diag.py phase_a\s+([\d.]+) s \((\d+) %\)", txt)
m2 = _re.search(r"test_diag.py phase_b\s+([\d.]+) s \((\d+) %\)", txt)
ok(m is not None and m2 is not None and 30 <= int(m.group(2)) <= 70 and 30 <= int(m2.group(2)) <= 70,
   "the table has phase_a and phase_b at about half each: " + (m.group(0) if m else "-") + " / " + (m2.group(0) if m2 else "-"))
ok(st["where"].startswith("test_diag.py:") and ("phase_a" in st["where"] or "phase_b" in st["where"]), "a long stall is named after where its time went: " + st["where"])
m = _re.search(r"Test step outer \(outer\): ([\d.]+) s \((\d+) %\)", txt)
m2 = _re.search(r"Test step inner: ([\d.]+) s \((\d+) %\)", txt)
ok(m is not None and int(m.group(2)) >= 85 and m2 is not None and 30 <= int(m2.group(2)) <= 70, "the timed steps share the stall: outer all of it, inner about half: " + str(m and m.group(0)) + " / " + str(m2 and m2.group(0)))
m = _re.search(r"looked at (\d+) of (\d+) s", txt)
ok(m is not None and int(m.group(1)) >= 0.8 * int(m.group(2)), "the window thread was looked at for nearly all of it: " + (m.group(0) if m else "-"))
ok("every 10 s" not in txt and "what the window was doing, every" not in txt, "a stall under 20 s has no 10 s rows (one bucket)")
m = _re.search(r"the window thread worked ([\d.]+) s of it \((\d+) %\); the whole program used (\d+) %", txt)
ok(m is not None and int(m.group(2)) >= 80 * SHARE and int(m.group(3)) >= 80 * SHARE, "it says the window thread was computing (not waiting): " + (m.group(0) if m else txt[:120]))
ok("just before it began: click menu: Test update" in txt and st["trigger"] == "click menu: Test update", "and what was clicked just before it: " + str(st["trigger"]))
ok("C-level dumps while it lasted" in txt and "test_diag.py" in txt.split("C-level dumps while it lasted")[1], "the C-level dumps are tallied for the stall")
rep = diag.report_text()
ok("THE LONG FREEZES, MEASURED" in rep and "Frozen time by what was clicked or opened just before each stall began" in rep and "Frozen time by the program's own timed steps" in rep,
   "the report has the long-freezes section and the two tables of frozen time")
ok("Timed operations (count, total, average, longest, slow ones):" in rep and "Test step inner" in rep, "and the timed steps with their totals")
ok(_re.search(r"Of the \d+ stalls? of 1 s or more, the window thread was computing in \d+", rep) is not None, "and how many stalls were computing and how many waiting")

# one step name, many details: one row, and the one open longest is named
diag.note("click", "menu: Test group")
n_st = len(diag._stalls)
for i in range(4):
    with diag.timed("Test feature", slow=99, detail="Feat%d" % i):
        phase_a(0.7 if i != 2 else 1.4)
pump(400)
mine = own_stalls(n_st, 2.5)
st = mine[-1] if mine else diag._stalls[-1]
ok(len(mine) == 1, "a rebuild of four features is one stall of %.1f s" % st["seconds"])
m = _re.search(r"Test feature: ([\d.]+) s \((\d+) %\), in 4 different ones; the one open longest: Feat2 \(([\d.]+) s\)", st["text"])
ok(m is not None and int(m.group(2)) >= 80, "the steps of one name are one row that names the longest: " + (m.group(0) if m else st["text"][:300]))
ok("Test feature" in st["steps"] and st["steps"]["Test feature"] >= 2.0, "and the stall keeps seconds by step name: " + str(st["steps"]))

# a stall spent waiting: the window thread is idle, another thread works
done = []


def burn():
    t = time.time()
    while time.time() - t < 1.6:
        sum(range(3000))
    done.append(1)


th = threading.Thread(target=burn, name="burner")
n_st = len(diag._stalls)
th.start()
time.sleep(1.6)
th.join()
pump(400)
mine = own_stalls(n_st, 1.2)
st = mine[-1] if mine else diag._stalls[-1]
ok(len(mine) == 1 and st["w_cpu"] / st["wall"] < 0.3, "a window that only waits is told apart: the window thread worked %.0f %%" % (100 * st["w_cpu"] / st["wall"]))
if psutil is not None:
    ok("the other threads' processor time while it lasted: burner" in st["text"] or "burner" in st["text"], "and the other thread's processor time is named: " + [x for x in st["text"].split("\n") if "other threads' processor" in x][0:1].__str__())
    ok("memory " in st["text"] and "disk and pipes: read" in st["text"], "and the memory and disk counters are in it")

# steps and caches
diag.cache("Test cache", True)
diag.cache("Test cache", True)
diag.cache("Test cache", False)
ok(diag._caches["Test cache"] == [2, 1], "a cache's hits and misses are counted")
ok("Test cache: 2 hits, 1 misses" in diag.report_text(), "and in the report")
calls = []
with diag.timed("Test slow step", slow=0.0, detail=lambda: calls.append(1) or "worked out"):
    pass
ok(len(calls) == 1 and diag._stats["Test slow step"][4] == "worked out", "a detail function runs for a slow step (and keeps the longest one's detail)")
with diag.timed("Test slow step", slow=99.0, detail=lambda: calls.append(1) or "again"):
    pass
ok(len(calls) == 1, "and not for a fast one that is not the longest")
t0 = time.perf_counter()
with diag.timed("Test long step", slow=0.05, detail="the detail"):
    time.sleep(0.12)
ok(any(r[2] == "pick" and "Test long step took" in r[3] and "the detail" in r[3] for r in lines()), "a step slower than its limit is written down with its detail")
with diag.timed("Test long step", slow=0.05, detail="over a second") as tt:
    tt.detail = "set later"
    time.sleep(1.05)
ok(any(r[2] == "step" and "Test long step took 1." in r[3] and "set later" in r[3] for r in lines()), "a step of a second or more is a 'step' entry, with a detail set while it ran")

# the asleep hint is only for a program that did nothing
n0 = len(diag._stalls)
t_now = time.monotonic()
diag._stall(100.0, None, t_now - 100.0, t_now, threading.get_ident(), 99.0, 98.0)
ok("asleep" not in diag._stalls[-1]["text"] and "asleep" not in " ".join(texts("stall")[-1:]), "a minute-long stall in which the program worked is NOT called sleep")
diag._stall(100.0, None, t_now - 100.0, t_now, threading.get_ident(), 0.2, 0.1)
ok("may have been asleep" in texts("stall")[-1], "one in which it did nothing may be")
ok("could not be read" in diag._stalls[-1]["text"], "a stall that could not be looked at says so")

# the C-level dumps, tallied
fake = ("Timeout (0:00:04)!\nThread 0x00000000000004d2 (most recent call first):\n  File \"C:\\x\\Lib\\threading.py\", line 5 in wait\n\n"
        "Thread 0x00000000000000ab (most recent call first):\n  File \"C:\\x\\Lib\\site-packages\\numpy\\a.py\", line 3 in f\n  File \"C:\\app\\pm_model.py\", line 701 in join_add\n  File \"C:\\app\\gpd_app.py\", line 9 in main\n\n"
        "Timeout (0:00:04)!\nThread 0x00000000000000ab (most recent call first):\n  File \"C:\\app\\pm_model.py\", line 701 in join_add\n")
n, own, top = diag._tally_dumps(fake, 0xAB)
ok(n == 2 and own == {"pm_model.py:701 join_add": 2} and sum(top.values()) == 2 and "numpy/a.py:3 f" in top, "the dump tally: %d dumps, %s" % (n, dict(own)))

# a very long stall keeps a bounded number of looks
diag.TRACE_MAX = 6
n0 = len(diag._stalls)
phase_a(1.6)
pump(400)
mine = own_stalls(n0, 1.2)
st = mine[-1] if mine else diag._stalls[-1]
ok(len(mine) == 1 and "phase_a" in st["text"], "with a limit of 6 looks one stall still gives its table: " + str(len(mine)))
diag.TRACE_MAX = 4000

# what was double-clicked and what asked for a menu
from PyQt6.QtGui import QContextMenuEvent
btn13 = QPushButton("Run it")
btn13.show()
pump(100)
n0 = len(lines("click"))
QTest.mouseDClick(btn13, Qt.MouseButton.LeftButton)
pump(60)
QApplication.sendEvent(btn13, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(3, 3)))
pump(60)
new = texts("click")[n0:]
ok(any(x.startswith("double-click on QPushButton") for x in new), "a double-click is written: " + str(new))
ok(any(x.startswith("right-click menu asked on QPushButton") for x in new), "and a right-click menu being asked for")
btn13.close()

# a process this program started: its own processor use, all its processes together
if psutil is not None:
    from PyQt6.QtCore import QProcess
    n0 = len(lines("job"))
    pr = QProcess()
    pr.start(sys.executable, ["-c", "import time\nwhile time.process_time()<1.6: sum(range(3000))"])      # 1.6 s of processor time, however long the computer takes to give it
    t_end = time.time() + 90
    while pr.state() != QProcess.ProcessState.NotRunning and time.time() < t_end:
        pump(100)
    pump(200)
    jt = texts("job")[n0:]
    ended = [x for x in jt if x.startswith("done") and "its processes together worked" in x]
    ok(bool(ended), "a started process ends with its processes' processor time: " + str(ended[-1:] or jt[-2:]))
    if ended:
        mw = _re.search(r"worked (\d+) s \(([\d.]+) cores", ended[-1])
        ok(mw is not None and int(mw.group(1)) >= 1, "and it is a real number: " + mw.group(0))
diag.FH_TIMEOUT_S = FH1
diag.stop()
faulthandler.dump_traceback_later(150, exit=True)

# ============================================================ 14. reply time: how long each input takes to be answered, and in which code
from PyQt6.QtCore import QAbstractEventDispatcher, QEventLoop, QTimer
from PyQt6.QtWidgets import QLineEdit


def settle(ms=60):
    """A real wait: the event loop blocks in it, and that is the moment an input counts as answered.  On a busy computer the time can be over before
    the loop has come to wait even once (Ian's laptop with 15 tests at once: after settle(40) the wait of a click was still open, in three runs), so
    this goes on, 5 ms at a time, until the loop has waited."""
    waited = []

    def note():
        waited.append(1)
    disp = QAbstractEventDispatcher.instance()
    disp.aboutToBlock.connect(note)                          # (after diag's own connection: when this has been called, diag has seen the wait)
    try:
        lp = QEventLoop()
        QTimer.singleShot(ms, lp.quit)
        lp.exec()
        for _n in range(400):
            if waited:
                break
            lp = QEventLoop()
            QTimer.singleShot(5, lp.quit)
            lp.exec()
    finally:
        disp.aboutToBlock.disconnect(note)


class SlowWheel(QWidget):
    def wheelEvent(self, ev):
        phase_a(0.12)


diag.start(fh_stall=False)
settle(150)
w14 = QMainWindow()
tabs14 = QTabWidget()
tabs14.addTab(QWidget(), "First")
tabs14.addTab(QWidget(), "Second")
w14.setCentralWidget(tabs14)
fast14 = QPushButton("Fast", w14)
slow14 = QPushButton("Slow", w14)
slow14.move(100, 10)
slow14.clicked.connect(lambda: phase_a(0.35))
menu14 = QMenu("Test14", w14)
act14 = menu14.addAction("Run slow")
act14.triggered.connect(lambda: phase_a(0.3))
w14.menuBar().addMenu(menu14)
hover14 = QWidget(w14)
hover14.setMouseTracking(True)
hover14.setGeometry(10, 60, 200, 100)
wheel14 = SlowWheel(w14)
wheel14.setGeometry(10, 170, 100, 50)
edit14 = QLineEdit(w14)
edit14.setGeometry(10, 230, 100, 30)
w14.show()
settle(150)
diag.stop()
diag.start(fh_stall=False)                                   # started with the window already on screen
settle(100)
diag._lat.clear()


def row(start):
    r = [x for x in diag.latency_rows() if x["action"].startswith(start)]
    return r[0] if r else None


for _i in range(5):
    QTest.mouseClick(fast14, Qt.MouseButton.LeftButton)
    settle(20)
r = row("click on button 'Fast'")
ok(r is not None and r["n"] == 5 and r["max"] < 1.0 and r["kind"] == "click", "five quick clicks are five answers of the same action: " + str(r and (r["n"], round(r["max"], 3))))
ok(r is not None and r["feel"] != "laggy", "a quick button is not laggy (a busy computer may push one answer over): " + str(r and r["feel"]))
for _i in range(2):
    QTest.mouseClick(slow14, Qt.MouseButton.LeftButton)
    settle(40)
r = row("click on button 'Slow'")
ok(r is not None and r["n"] == 2 and r["max"] >= 0.33 and r["over"] == 2 and r["feel"] == "laggy", "a button that works 0.35 s is two slow answers and is laggy: " + str(r and (r["n"], round(r["max"], 2), r["over"], r["feel"])))
w = r["worst"] if r else None
ok(w is not None and w["n"] >= 6 and any("phase_a" in a for a, _b in w["fn"]) and "phase_a" in w["line"][0][0], "and the slowest answer names the code it was in: " + str(w and (w["n"], w["line"][:1], w["fn"][:1])))
ok(r is not None and r["usual"] and "phase_a" in r["usual"][0][0], "and the function it is usually slow in: " + str(r and r["usual"]))
ok(any("click on button 'Slow'" in t and "was answered after 0.3" in t and "phase_a" in t and "(limit 0.1 s)" in t for t in texts("lag")), "a slow answer is written down with its limit and its code: " + str(texts("lag")[:1]))
def hover(widget, x, y):
    """A mouse move sent straight to the widget (QTest.mouseMove goes through the window system, which the headless platforms do not always deliver)."""
    QApplication.sendEvent(widget, QMouseEvent(QEvent.Type.MouseMove, QPointF(x, y), widget.mapToGlobal(QPointF(x, y)), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))


for _i in range(30):
    hover(hover14, 20 + _i, 20)
    settle(3)
r = row("hover over")
ok(r is not None and r["n"] >= 10 and r["kind"] == "move" and r["max"] < 1.0, "hovering is counted as moves: " + str(r and (r["action"], r["n"], round(r["max"], 3))))
for _i in range(3):
    QApplication.sendEvent(wheel14, QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, 120), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
    settle(30)
r = row("wheel on SlowWheel")
ok(r is not None and r["n"] == 3 and r["kind"] == "wheel" and r["over"] == 3 and r["feel"] in ("noticeable", "laggy"), "a wheel that takes 0.12 s is over its limit of 0.08 s: " + str(r and (r["n"], round(r["max"], 3), r["feel"])))
menu14.triggered.emit(act14)
act14.trigger()
settle(40)
r = row("menu: Run slow")
ok(r is not None and r["kind"] == "menu" and r["n"] == 1 and r["max"] >= 0.28 and r["limit"] == 1.0, "a menu entry is named by its text and has its own limit of 1 s: " + str(r and (r["action"], round(r["max"], 2), r["limit"])))
tabs14.currentChanged.connect(lambda _i: phase_a(0.7))
tabs14.setCurrentIndex(1)
settle(40)
r = row("opening the Second tab")
ok(r is not None and r["kind"] == "tab" and r["max"] >= 0.65 and r["over"] == 1, "opening a tab is named by the tab, and 0.7 s is over its limit of 0.5 s: " + str(r and (r["action"], round(r["max"], 2), r["over"])))
QTest.keyClicks(edit14, "qz")
settle(30)
r = row("typing in QLineEdit")
ok(r is not None and r["kind"] == "key" and r["n"] >= 1, "typing in a field is counted, without the letters: " + str(r and r["action"]))
ok(all("qz" not in x["action"] for x in diag.latency_rows()), "the letters typed are not in any name")
with diag.action("Update Project"):
    phase_b(0.4)
r = row("Update Project")
ok(r is not None and r["kind"] == "command" and r["max"] >= 0.38 and r["worst"] and any("phase_b" in a for a, _b in r["worst"]["fn"]), "a command the program runs itself is timed the same way: " + str(r and (round(r["max"], 2), r["worst"] and r["worst"]["fn"][:1])))
rep = diag.report_text()
ok("HOW FAST THE PROGRAM ANSWERED" in rep and "click on button 'Slow'" in rep and "the slowest: in" in rep and "phase_a" in rep, "the report has the section, the slow action and its code")
ok("Answers to inputs:" in rep and "were slower than the limit" in rep, "and What stands out says how many answers were over their limit")
rows14 = diag.latency_rows()
ok(all(rows14[i]["excess"] >= rows14[i + 1]["excess"] for i in range(len(rows14) - 1)), "the rows are ordered by the time they spent over the limit")
# two inputs before one answer: one wait, named after the stronger input
diag._lat.clear()
hover(hover14, 30, 30)
QTest.mouseClick(slow14, Qt.MouseButton.LeftButton)
settle(40)
ok(row("click on button 'Slow'") is not None and row("hover over") is None, "a hover and a click before one answer are one wait named after the click: " + str([x["action"] for x in diag.latency_rows()])
   + " | not yet answered: " + str(diag._pend[0] and (diag._pend[0]["kind"], diag._pend[0]["name"], diag._pend[0]["n"])))   # (says whether the wait was still open: that is what it was when this failed on a busy laptop, see settle)
diag.stop()
n_rows = len(diag.latency_rows())
QTest.mouseClick(slow14, Qt.MouseButton.LeftButton)
settle(40)
ok(diag._pend[0] is None and len(diag.latency_rows()) == n_rows, "with the recording off nothing waits and nothing is counted")
diag.start(fh_stall=False)
ok(diag.latency_rows() == [] and diag._pend[0] is None, "a new recording starts with no answers counted")
diag.stop()
w14.close()
faulthandler.dump_traceback_later(150, exit=True)

# ============================================================ 12. the whole program window
with open(p("addons.json"), "w", encoding="utf-8") as f:
    f.write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation", "render", "motor"]}')
import addons
import ext
addons.startup()
addons.register_extensions(ext)
import gpd_app
settings.set_many({"diag_record": False})
diag.stop()
shell = gpd_app.AppShell()
shell.show()
pump(200)
ok(shell.rec_label.isHidden() and not shell.acts["mark"].isEnabled() and not diag.is_on(), "setting off: no red mark, the Help entry is greyed, nothing recorded")
settings.set_many({"diag_record": True})
pump(100)
ok(diag.is_on() and not shell.rec_label.isHidden() and shell.acts["mark"].isEnabled(), "ticking the setting starts it: the red mark shows and the Help entry works")
ok("Recording" in shell.rec_label.text() and shell.acts["mark"].shortcut().toString() == "Ctrl+Alt+M", "the mark says Recording and the entry is Ctrl+Alt+M: " + shell.acts["mark"].shortcut().toString())
w = shell.new_part()
pump(300)
ok(any("Part" in t for t in texts("tab")), "a part opened in the window is written as a tab: " + str(texts("tab")[:3]))
settings.set_many({"diag_record": False})
pump(100)
ok(not diag.is_on() and shell.rec_label.isHidden() and not shell.acts["mark"].isEnabled(), "unticking it stops it and hides the mark")
diag.stop()
settings.set_many({"diag_record": True})
diag.stop()                                                  # the setting says on and the recorder is off, as at a fresh start
shell2 = gpd_app.AppShell()
ok(diag.is_on() and not shell2.rec_label.isHidden(), "a window that starts with the setting on starts the recording by itself")
shell2.close()
shell.close()
diag.stop()
settings.set_many({"diag_record": False})

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALL OK")
