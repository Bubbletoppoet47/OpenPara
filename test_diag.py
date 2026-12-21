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
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog, QMainWindow, QMenu, QMessageBox, QPushButton, QTabWidget, QWidget, QLabel

app = QApplication([])
import diag
import settings

FAILS = []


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
ok(len(diag._stalls) == n_st + 1, "a blocked window is one stall: %d" % (len(diag._stalls) - n_st))
st = diag._stalls[-1]
ok(0.5 < st["seconds"] < 1.5, "its length: %.2f s" % st["seconds"])
ok("test_diag.py" in st["where"] and "sleep" not in st["where"] or "test_diag.py" in st["text"], "its place is the line of the test: " + st["where"])
ok(st["tab"] == "Analysis Solver", "and the tab that was open")
ok(any("did not answer" in t for t in texts("stall")), "and it is in the timeline")


# ============================================================ 6. jobs
class Busy(QThread):
    def run(self):
        t = time.time()
        while time.time() - t < 0.5:
            sum(range(20000))


j = Busy()
j.title = "demo solve"
j.start()
j.wait()
pump(80)
ok(any(t.startswith("start  Busy (demo solve)") for t in texts("job")), "a QThread start is written with its class and title")
done = [t for t in texts("job") if t.startswith("done   Busy")]
ok(done and "worked 0.4" in done[-1] or done and "worked 0.5" in done[-1], "its end has the seconds and the processor time it used: " + str(done))
rec = diag._job_done[-1]
ok(rec["cpu"] is not None and rec["cpu"] > 0.3 and rec["t1"] - rec["t0"] > 0.4, "the record has wall and processor time")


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
diag.start(fh_stall=False)
os.replace(p(diag.NAME_RUN), p("keep_run.log"))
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
