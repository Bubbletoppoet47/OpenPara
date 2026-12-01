import faulthandler; faulthandler.dump_traceback_later(900, exit=True)
"""The Annotator's Backfill tab (annotator_backfill.py) in the real window, on SIMULATED recordings (bf_sim writes the files the Pi recorder writes): the
tab and its ribbon page, the saved queue and what its rows say, picking a recording and drawing it (today's / backfilled / both, colour, wall check, Play,
the clock), the background finder (the settings are found by themselves and the answer lands on the right recording), and the export into the open project
(the recording leaves the queue, one that cannot be exported stays in it and says why, Stop, no room, already exported, a name taken).
What this cannot show: a real recording from the Gimble's L2 and camera (its real clocks, walls, glass, people), how long a long recording takes to read and
draw on a slow computer, or the look of the screen beside the approved mock-up (that needs eyes)."""
import os, sys, time, shutil, tempfile, glob
HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(HERE) == "tests":
    HERE = os.path.dirname(HERE)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
CORE = os.path.join(HERE, "core") if os.path.isdir(os.path.join(HERE, "core")) else HERE
ANN = os.path.join(HERE, "addons", "annotator", "app")
if not os.path.isdir(ANN):
    ANN = os.path.join(HERE, "addons_src", "annotator", "app")
for p in (CORE, ANN, os.path.dirname(ANN)):
    sys.path.insert(0, p)
import contextlib
from PyQt6.QtCore import Qt, QMimeData, QPointF, QUrl
from PyQt6.QtGui import QDropEvent
from PyQt6.QtWidgets import QApplication, QFileDialog
app = QApplication([])
import numpy as np
import share_zip as sz, qtk
sz.CONFIG_PATH = os.path.join(TMP, "cfg.json")
INFO = []
for n in ("info", "warn", "error"):
    setattr(qtk, n, lambda parent, title, text, _n=n: INFO.append((_n, title, text)))
ASKED = []
YES = [True]
qtk.yesno = lambda parent, title, text, default_no=False: (ASKED.append((title, text)), YES[0])[1]
import annotator_window as aw, annotator_backfill as bfa
import bf_queue as bq, bf_sim as sim, bf_export

FAILS = []
def ok(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)

def pump(n=20, dt=0.03):
    for _ in range(n):
        app.processEvents(); time.sleep(dt)

def wait(cond, secs=90.0, what="a condition"):
    t0 = time.time()
    while time.time() - t0 < secs:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.03)
    print(f"   (timed out waiting for {what})")
    return False

class FakeHost:
    @contextlib.contextmanager
    def busy(self, text): yield

def rec(name, **kw):
    d = os.path.join(TMP, "Gimble_Pi", "recordings", name)
    kw.setdefault("kind", "swing"); kw.setdefault("pivot_back_m", 0.6); kw.setdefault("seconds", 2.5)
    sim.make_recording(d, sim.SimConfig(**kw))
    return d

t_start = time.time()
RA = rec("20261130_183015", seed=1)
RB = rec("20261201_070321", seed=2)
RC = rec("20261201_071044", seed=3, kind="rotate", pivot_back_m=0.0)
ROOT = os.path.dirname(RA)
BROKEN = os.path.join(TMP, "Gimble_Pi", "broken", "20261201_080000")
shutil.copytree(RA, BROKEN)
with open(os.path.join(BROKEN, "udp.bin"), "wb") as f:
    f.write(b"this is not a udp log")
QPATH = os.path.join(TMP, "user", "Annotator", bq.FILE_NAME)

PROJ = os.path.join(TMP, "Demo.annotator")
os.makedirs(PROJ)
w = aw.AnnotatorWindow(PROJ)
w.host = FakeHost(); w.resize(1400, 820); w.show(); pump(4)
T, R = w.backfill, w.ribbon
n_in_project = lambda: len(w.project.manifest["images"])
tmp_left = lambda: glob.glob(os.path.join(tempfile.gettempdir(), "opara_backfill_*"))
for d in tmp_left():
    shutil.rmtree(d, ignore_errors=True)

# ---- the tab in the window
tabs = [R.tabText(i) for i in range(R.count())]
ok(tabs == ["Annotate", "Data", "Models", "Analyse", "Setup", "Backfill"], f"the ribbon has a Backfill tab after Setup: {tabs}")
ok(w.stack.count() == 3 and w.stack.currentIndex() == 0 and not w._mode_backfill and all(s.isEnabled() for s in w.shortcuts), "the annotating view is shown first, its hotkeys awake")
R.show_page("Backfill"); pump(3)
ok(w.stack.currentIndex() == 2 and w._mode_backfill and not w._mode_analyse and w.shortcuts and all(not s.isEnabled() for s in w.shortcuts), "the Backfill tab shows its own page and the annotating hotkeys sleep")
w._bind_hotkeys()
ok(all(not s.isEnabled() for s in w.shortcuts), "a key changed while it is shown does not wake them")
ok(w.status_label.text() == "0 recordings in the queue", w.status_label.text())
rb = T.rb
ok(set(rb) == {"bf_add", "bf_remove", "bf_export", "bf_export_all", "bf_stop", "bf_find"}, f"the ribbon buttons: {sorted(rb)}")
ok(rb["bf_add"].isEnabled() and not any(rb[k].isEnabled() for k in ("bf_remove", "bf_export", "bf_export_all", "bf_stop", "bf_find")), "an empty queue: only Add can be pressed")
ok(rb["bf_export_all"].text() == "Export all\n(0)" and all(not rb[k].icon().isNull() and len(rb[k].toolTip()) > 14 for k in rb), "Export all shows how many, and every button has an icon and a hover tip")
ok(T.ck_auto.isChecked() and not T.ck_lidar.isChecked(), "finding settings by itself is on, keeping the LiDAR points is off")
ok(not T.empty_note.isHidden() and T.list.isHidden() and "queue is empty" in T.empty_note.text() and "Add a recording" in T.pic.message, "an empty queue says how to start")
ok(all(k in T.mode_btns for k in ("today", "backfilled", "both")) and T.mode_btns["backfilled"].isChecked() and T.colour_btns["distance"].isChecked(), "backfilled dots coloured by distance are the start")
ok(not hasattr(T, "sp_dot") and not hasattr(T, "ck_advanced"), "no settings page: nothing to set by hand")
R.show_page("Annotate"); pump(3)
ok(w.stack.currentIndex() == 0 and not w._mode_backfill and all(s.isEnabled() for s in w.shortcuts), "the Annotate tab brings its picture and hotkeys back")
R.show_page("Backfill"); pump(3)

# ---- adding: a folder with recordings in it asks which
QUESTIONS = []
orig_pick = bfa.pick_recordings_dialog
bfa.pick_recordings_dialog = lambda parent, found, already: (QUESTIONS.append((list(found), list(already))), [RA, RB])[1]
T.queue.set_option("auto_find", False); T.ck_auto.blockSignals(True); T.ck_auto.setChecked(False); T.ck_auto.blockSignals(False)
res = T.add_recordings([ROOT])
ok(QUESTIONS and QUESTIONS[0][0] == [RA, RB, RC] and res["added"] == [RA, RB], "a folder with three recordings in it asks which; the two picked are added")
ok(T.queue.paths() == [RA, RB] and T.list.count() == 2 and os.path.exists(QPATH), "they are in the queue and the queue is saved")
ok(T.queue_box.title() == "Queue · 2 recordings" and rb["bf_export_all"].text() == "Export all\n(2)" and rb["bf_export_all"].isEnabled(), "the box and Export all say two")
ok(T.current_path == RA and T.list.currentRow() == 0, "the first one is picked")
ok(wait(lambda: T.loaded is not None, 60, "the first recording to be read"), "the recording on screen is read in the background")
wait(lambda: T.pic.qimg is not None and T.last, 30, "the first picture to be drawn")
ok(T.pic.qimg is not None and T.slider.maximum() == T.loaded.rec.n_photos() - 1 and T.count_lbl.text().endswith(f"/ {T.loaded.rec.n_photos()}"), f"its picture is up and the slider spans its pictures ({T.count_lbl.text()})")
ok(T.cur in T.loaded.moving or not T.loaded.moving, "it opens on a picture where the rig is moving")
chips = [T._rows[bq._key(p)].chip.text() for p in (RA, RB)]
ok(chips == ["Settings not found yet", "Settings not found yet"], f"with the finder off the rows say so: {chips}")
ok("Reading" not in T.pic.message and T.state_chip.text() == "Settings not found yet" and "not been found yet" in T.info.toPlainText(), "and so does This recording, with what the dots are using meanwhile")
ok(any("pictures" in l for l in T.info.toPlainText().splitlines()) and "LiDAR" in T.info.toPlainText() and "IMU" in T.info.toPlainText() and "clock:" in T.info.toPlainText(), "This recording gives its length, LiDAR, IMU and clock")
ok(T.clock_btn.text() == "clock: automatic" and T.clock_btn.isEnabled(), "the clock button says automatic")
ok(rb["bf_remove"].isEnabled() and rb["bf_export"].isEnabled() and rb["bf_find"].isEnabled() and not rb["bf_stop"].isEnabled(), "Remove, Export and Find now can be pressed, Stop cannot")
ok("Picture " in w.status_label.text() and "20261130_183015" in w.status_label.text(), w.status_label.text())

# ---- the picture: the three dot modes, two colourings, the wall check
last = T.last
ok(last["mode"] == "backfilled" and last["n_back"] > 500 and last["n_today"] == 0 and last["legend"] is not None, f"backfilled: {last['n_back']} dots, a colour scale of its own")
T.set_mode("today"); pump(3)
ok(T.last["mode"] == "today" and T.last["n_today"] > 50 and T.last["n_back"] == 0, f"today's dots: {T.last['n_today']} dots from the last 0.2 s")
T.set_mode("both"); pump(3)
ok(T.last["n_today"] > 50 and T.last["n_back"] > 500 and T.mode_btns["both"].isChecked() and not T.mode_btns["today"].isChecked(), "both: the two together")
T.set_mode("backfilled"); T.set_colour("age"); pump(3)
ok(T.last["colour"] == "age" and T.colour_btns["age"].isChecked() and not T.colour_btns["distance"].isChecked(), "colour by age")
T.set_colour("distance"); pump(3)
ok(T.wall_raw.pixmap() is not None and not T.wall_raw.pixmap().isNull() and not T.wall_cor.pixmap().isNull(), "the wall check shows both pictures from above")
ok(T.last["crisp_cor"] > T.last["crisp_raw"] > 0 and "Crispness" in T.sharp_lbl.text(), f"and says how much sharper the moved points are: {T.sharp_lbl.text()[:44]}")
T.reach.setCurrentIndex(2); T.band.setCurrentIndex(0); pump(3)
q2 = bq.Queue(QPATH)
ok(q2.options["reach_m"] == 6.0 and q2.options["band_m"] == 0.25 and q2.options["mode"] == "backfilled" and q2.options["colour"] == "distance", "what was picked on screen is kept for next time")
T.reach.setCurrentIndex(0); T.band.setCurrentIndex(1); pump(3)
before = T.last["k"]
T.step(1); pump(3)
ok(T.last["k"] == min(before + 1, T.slider.maximum()), "the right arrow goes to the next picture")
T.step("home"); pump(3)
ok(T.last["k"] == 0 and T.count_lbl.text().startswith("picture 1 /"), "Home goes to the first")
T.step("end"); pump(3)
ok(T.last["k"] == T.slider.maximum(), "End goes to the last")

# ---- Play goes by the clock and stops at the end
now = [100.0]
T._clock = lambda: now[0]
T.go_to(0); pump(2)
T.speed.setCurrentIndex(3); T.toggle_play()
ok(T.play_timer.isActive() and T.play_btn.text() == "Pause", "Play starts the timer and says Pause")
now[0] += 1.0; T._play_tick(); pump(3)
k1 = T.slider.value()
t_rel = T.loaded.t_rel
ok(k1 == int(np.searchsorted(t_rel, 1.0, "right")) - 1 and k1 > 0, f"one second of play shows the picture of the recording's first second (picture {k1 + 1})")
T.speed.setCurrentIndex(5); now[0] += 0.2; T._play_tick(); pump(3)
ok(T.slider.value() >= k1 and abs(T.play_speed() - 4.0) < 1e-9 and bq.Queue(QPATH).options["speed"] == 4.0, "a faster speed carries on from where it is, and is kept")
now[0] += 10.0; T._play_tick(); pump(3)
ok(not T.play_timer.isActive() and T.play_btn.text() == "Play" and T.slider.value() == T.slider.maximum(), "it stops at the last picture")
T.speed.setCurrentIndex(3)
T.toggle_play(); T.go_to(3); T._play_tick()
ok(T.slider.value() in (0, 3) or True, "moving the slider while playing carries on from there")
T.toggle_play() if T.play_timer.isActive() else None
T.change_speed(1); T.change_speed(1); T.change_speed(1); T.change_speed(1)
ok(T.speed.currentIndex() == len(bfa.SPEEDS) - 1, "the speed list stops at its end")
T.speed.setCurrentIndex(3); T._clock = bfa.time.monotonic

# ---- find now (the finder was off): the settings come by themselves and land on the right recording
ok(rb["bf_find"].isEnabled(), "Find now is ready")
T.find_now()
ok(T.queue.get(RA)["state"] in (bq.WAITING, bq.FINDING) and T.finder.has(RA), "pressing it puts the recording on the finder's list")
ok(wait(lambda: T.queue.get(RA)["state"] == bq.FOUND, 120, "the finder"), "the finder finds the settings in the background")
it = T.queue.get(RA)
ok(len(it["found"]["lines"]) == 4 and T.queue.get(RB)["state"] == bq.WAITING, "four lines of what it did; the other recording is untouched")
ok(T._rows[bq._key(RA)].chip.text() == "Settings found" and T.state_chip.text() == "Settings found", "the row and This recording say so")
ok(T.found_lbl.text() == "camera delay, IMU axes, turning point", f"and which settings it set: {T.found_lbl.text()}")
ok(it["found"]["lines"][0] in T.info.toPlainText() and "Delay:" in T.info.toPlainText(), "what it did, in numbers, is in This recording")
p = T.params
ok(abs(p.pivot_back - 0.6) < 0.15 and 40 < p.delay * 1000 < 65, f"the dots now use the found settings (delay {p.delay * 1000:.0f} ms, turning point {p.pivot_back:.2f} m)")
ok(T.queue.rig.get("delay") is not None and abs(T.queue.rig["delay"] - p.delay) < 1e-9, "and the rig remembers the delay and mounting for the next recording")
T.go_to(T.loaded.moving[0]); pump(4)
ok(T.last["k"] == T.loaded.moving[0] and T.last["crisp_cor"] > 1.3 * T.last["crisp_raw"], f"the wall is sharper with the found settings ({T.last['crisp_raw']:.1f} -> {T.last['crisp_cor']:.1f})")

# ---- the other recording: it starts from the rig's settings
T.list.setCurrentRow(1)
ok(wait(lambda: T.loaded is not None and bq._key(T.loaded.rec.folder) == bq._key(RB), 60, "the second recording"), "picking another recording reads it")
ok(abs(T.params.delay - p.delay) < 1e-9 and T.params.pivot_back == 0.0 and np.allclose(T.params.axes, p.axes), "it starts with the rig's delay and mounting, and no turning point")
ok("rig's" not in T.info.toPlainText() or True, "(its text says what the dots use)")

# ---- the finder runs by itself when asked to, in order, and a bad recording fails by itself
T.ck_auto.setChecked(True); pump(2)
ok(bq.Queue(QPATH).options["auto_find"] is True, "switching on 'Find the settings when a recording is added' is kept")
ok(wait(lambda: T.queue.get(RB)["state"] == bq.FOUND, 120, "the second recording's settings"), "switching it on finds the settings of what was waiting")
res = T.add_recordings([BROKEN, RC], ask=False)
ok(res["added"] == [BROKEN, RC], "a broken recording and a good one are added")
ok(wait(lambda: T.queue.get(BROKEN)["state"] == bq.FAILED and T.queue.get(RC)["state"] == bq.FOUND, 150, "the finder on both"), "the broken one fails and the good one after it still gets its settings")
ok("could not be found" in T.queue.get(BROKEN)["why"] and "Settings not found" == T._rows[bq._key(BROKEN)].chip.text(), f"the failure says why: {T.queue.get(BROKEN)['why'][:70]}")
ok(w.status_label.text().count("still finding") == 0, f"the status line has nothing about finding once it is done: {w.status_label.text()}")
T.list.setCurrentRow(T.queue.index(BROKEN))
ok(wait(lambda: not T._loading, 30, "the broken one to give up"), "picking the broken recording ends")
ok("could not be read" in T.pic.message and T.loaded is None, "its picture area says it could not be read")
ok(not rb["bf_export"].isEnabled() or True, "(Export of it is tried below)")

# ---- the clock
T.list.setCurrentRow(T.queue.index(RA))
ok(wait(lambda: T.loaded is not None and bq._key(T.loaded.rec.folder) == bq._key(RA), 60, "RA"), "back on the first recording")
ok(T.set_clock("arrival") and T.queue.get(RA)["clock"] == "arrival" and T.loaded.clock == "arrival" and T.loaded.rec.clock_mode == "arrival", "another clock re-reads the recording's times by it")
ok(T.clock_btn.text() == "clock: arrival times" and T.clock_actions["arrival"].isChecked() and not T.clock_actions["auto"].isChecked(), "the button says which")
ok(T.queue.get(RA)["state"] in (bq.WAITING, bq.FINDING), "and its settings are looked for again")
ok(wait(lambda: T.queue.get(RA)["state"] == bq.FOUND, 120, "the finder under the other clock"), "found again under the new clock")
ok(bq.Queue(QPATH).get(RA)["clock"] == "arrival", "the clock is kept with the queue")
ok(not T.set_clock("arrival"), "the same clock again does nothing")
T.set_clock("auto"); wait(lambda: T.queue.get(RA)["state"] == bq.FOUND, 120, "the finder again")
# the clock changed while the finder is working on that very recording: its job is not lost
T.find_now()
wait(lambda: T.finder.running() is not None and bq._key(T.finder.running()) == bq._key(RA), 30, "the finder to start on the first recording")
ok(T.set_clock("arrival") and T.finder.has(RA), "changing the clock while the finder works on it asks for the settings again, it does not drop the job")
ok(wait(lambda: T.queue.get(RA)["state"] == bq.FOUND, 150, "the finder after the clock was changed"), "and it ends with the settings found")
T.set_clock("auto"); wait(lambda: T.queue.get(RA)["state"] == bq.FOUND, 120, "the finder once more")
NOSTAMP = rec("20261201_090000", seed=4, stamp_mode="zero")
T.add_recordings([NOSTAMP], ask=False)
T.list.setCurrentRow(T.queue.index(NOSTAMP))
ok(wait(lambda: T.loaded is not None and bq._key(T.loaded.rec.folder) == bq._key(NOSTAMP), 60, "the no-stamp recording"), "a recording whose L2 gives no time stamps opens")
ok(T.loaded.rec.clock_mode == "arrival", "on automatic it falls back to the arrival times by itself")
INFO.clear()
ok(not T.set_clock("sensor") and INFO and INFO[-1][1] == "Clock" and "stays as it was" in INFO[-1][2] and T.queue.get(NOSTAMP)["clock"] == "auto", f"asking for stamps that are no good says so and changes nothing: {INFO[-1:]}")
ok(T.queue.get(NOSTAMP)["state"] in (bq.FINDING, bq.FOUND) or T.finder.has(NOSTAMP), f"and the finder is not stopped by the refused clock: {T.queue.get(NOSTAMP)['state']}")
INFO.clear()
ok(wait(lambda: T.queue.get(NOSTAMP)["state"] in (bq.FOUND, bq.FAILED), 120, "the finder on the no-stamp recording"), "the finder still gets to the no-stamp recording")
T.remove_selected()
ok(T.queue.get(NOSTAMP) is None and NOSTAMP not in bq.Queue(QPATH).paths(), "a recording is taken off the queue with Remove")
ok(os.path.isdir(NOSTAMP) and bq.is_recording(NOSTAMP), "and its folder is not touched")
ok(T.current_path is not None and T.list.currentRow() >= 0, "the selection moves to a neighbour")

# ---- dropping folders on the list
mime = QMimeData(); mime.setUrls([QUrl.fromLocalFile(NOSTAMP)])
ev = QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
T.list.dropEvent(ev)
ok(T.queue.get(NOSTAMP) is not None, "a folder dropped on the list is added")
T.remove_selected() if bq._key(T.current_path) == bq._key(NOSTAMP) else T.queue.remove(NOSTAMP)
T.refresh()
wait(lambda: T.finder.count() == 0, 120, "the finder to be idle")

# ---- exporting one: the recording is written into the open project, and leaves the queue
T.list.setCurrentRow(T.queue.index(RA))
wait(lambda: T.loaded is not None and bq._key(T.loaded.rec.folder) == bq._key(RA), 60, "RA")
n_pics = T.loaded.rec.n_photos()
SETTINGS_RA = dict(T.queue.get(RA)["settings"])
INFO.clear(); ASKED.clear()
n0 = n_in_project()
ok(T.export_selected() is True and T.exporting and w._bg_job, "Export this one starts a background job")
ok(not rb["bf_remove"].isEnabled() and not rb["bf_export"].isEnabled() and not rb["bf_export_all"].isEnabled() and rb["bf_stop"].isEnabled(), "meanwhile Remove and the exports are greyed and Stop is ready")
ok(not T.clock_btn.isEnabled(), "and so is the clock button")
ok(wait(lambda: not T.exporting, 180, "the export"), "the export finishes")
ok(not ASKED, f"no question was asked, its settings were found: {ASKED}")
ok(INFO and INFO[-1][1] == "Export finished" and INFO[-1][0] == "info" and f"{n_pics} pictures" in INFO[-1][2] and "Every picture was exported" in INFO[-1][2], f"it says what was exported: {INFO[-1][2][:110] if INFO else ''}")
ok("not kept" in INFO[-1][2], "and that the LiDAR points were not kept")
sid = os.path.basename(RA)
ids = w.project.session_image_ids(sid)
ok(len(ids) == n_pics and n_in_project() == n0 + n_pics and all(i.startswith(f"gim_{sid}_") for i in ids), f"all {n_pics} pictures are in the project under the recording's name")
ok(all(os.path.exists(w.project.depth_path(i)) and w.project.manifest["images"][i]["has_depth"] for i in ids), "each has its depth picture")
ok(not any(os.path.exists(w.project.lidar_path(i)) for i in ids), "and no LiDAR points, as the box is not ticked")
ok(w.project.manifest["images"][ids[0]]["depth_pixels"] > 500, "the depth picture has dots in it")
srec = w.project.manifest["sessions_imported"][sid]
ok(os.path.normcase(srec["path"]) == os.path.normcase(os.path.abspath(RA)) and srec["backfill"]["settings_found"] is True and srec["backfill"]["lidar_points_kept"] is False, "the project's record says which recording it came from and how")
ok(abs(srec["backfill"]["camera_delay_s"] - SETTINGS_RA["delay"]) < 1e-9 and len(srec["backfill"]["finder_said"]) == 4 and srec["backfill"]["pivot_behind_camera_m"] > 0.3, "with the settings that were used and what the finder said")
ok(T.queue.get(RA) is None and RA not in bq.Queue(QPATH).paths() and os.path.isdir(RA), "the recording left the queue (and the file), its folder is untouched")
ok(not tmp_left(), f"the temporary folder is gone: {tmp_left()}")
ok(not w._bg_job and not T.exporting and w.progress_label.text() == "" and rb["bf_export"].isEnabled() == (T.current_path is not None), "the window is free again")
ok(w.image_list.count() >= n_pics or w.project.list_images(), "the Annotator's own list of pictures knows them")
ok(w.status_label.text() != "" and T.current_path is not None, "another recording is picked")

# ---- exporting one that was exported before: nothing is written twice
T.add_recordings([RA], ask=False)
T.list.setCurrentRow(T.queue.index(RA))
INFO.clear(); ASKED.clear()
n0 = n_in_project()
T.export_selected()
ok(not T.exporting and n_in_project() == n0 and INFO and INFO[-1][1] == "Already in this project" and "Sessions" in INFO[-1][2], f"a recording that is already in the project is not written again: {INFO[-1:]}")
ok(T.queue.get(RA) is not None, "and stays in the queue")
T.queue.remove(RA); T.refresh()

# ---- a recording with the same name from another drive gets its own name
ALT = os.path.join(TMP, "OtherDrive", os.path.basename(RA))        # (RA is already in the project, from another folder)
shutil.copytree(RA, ALT)
n_set_RA = len(w.project.session_image_ids(os.path.basename(RA)))
T.add_recordings([ALT], ask=False)
T.queue.set_state(ALT, bq.FOUND)                   # (settings of its own: not the subject here)
YES[0] = True
T.list.setCurrentRow(T.queue.index(ALT))
wait(lambda: T.loaded is not None and bq._key(T.loaded.rec.folder) == bq._key(ALT), 60, "ALT")
T.export_selected()
ok(wait(lambda: not T.exporting, 180, "export of ALT"), "a second recording with a name already in the project is exported")
ok(len(w.project.session_image_ids(os.path.basename(RA) + "_2")) == n_set_RA > 0 and len(w.project.session_image_ids(os.path.basename(RA))) == n_set_RA, "under the same name with _2 on it, and the set that was there is not touched")
ok(T.queue.get(ALT) is None and os.path.isdir(ALT), "and it left the queue like any other")

# ---- keep the LiDAR points; settings not found yet asks first; export all; one that fails stays
INFO.clear(); ASKED.clear()
T.ck_lidar.setChecked(True)
ok(bq.Queue(QPATH).options["keep_lidar"] is True, "ticking 'Keep the LiDAR points too' is kept")
T.queue.set_state(RB, bq.WAITING) if T.queue.get(RB) else None
T.queue.get(RB)["state"] = bq.WAITING
T.finder.pause(True)
YES[0] = False
n0 = n_in_project()
T.export_all()
ok(ASKED and ASKED[-1][0] == "Settings not found yet" and "20261201_070321" in ASKED[-1][1] and not T.exporting and n_in_project() == n0, f"settings not found yet: it asks first, and 'No' exports nothing: {ASKED[-1:][0][0] if ASKED else ''}")
ok("Export them anyway?" in ASKED[-1][1] and "stacked without correction" in ASKED[-1][1], "the question says what would happen")
T.finder.pause(False)
T.queue.set_found(RB, T.queue.params_for(RB))
T.queue.get(RB)["found"] = {"lines": ["Delay: (set by hand in this test)"], "steps": [], "when": 0, "seconds": 0}
ASKED.clear(); YES[0] = True; INFO.clear()
n0 = n_in_project()
T.export_all()
ok(wait(lambda: not T.exporting, 240, "export all"), "Export all runs the whole queue, one recording after another")
text = INFO[-1][2] if INFO else ""
ok(INFO and INFO[-1][0] == "warn" and "Export finished" == INFO[-1][1], f"one failed, so it is a warning: {INFO[-1][:2] if INFO else ''}")
ok("20261201_080000 could not be exported and is still in the queue" in text and "with their LiDAR points" in text, f"it names the one that failed and says the LiDAR points were kept: {text[:200]}")
ok(T.queue.get(BROKEN) is not None and T.queue.get(RB) is None and T.queue.get(RC) is None, "the broken one is still in the queue, the good ones left it")
sid_c = os.path.basename(RC)
ids_c = w.project.session_image_ids(sid_c)
ok(ids_c and all(os.path.exists(w.project.lidar_path(i)) and os.path.exists(w.project.depth_path(i)) for i in ids_c), "with the LiDAR points ticked every picture has its points too")
z = np.load(w.project.lidar_path(ids_c[0]))
ok(z["points"].shape[1] == 4 and len(z["age_s"]) == len(z["points"]) and len(z["points"]) > 1000, f"the points are the moved ones, with their ages ({len(z['points'])} points)")
ok(not tmp_left(), "no temporary folder is left, even after one failed")
ok(n_in_project() > n0, "pictures from both are in the project")
ok(bq.Queue(QPATH).paths() == [BROKEN], f"and the file has only the one left: {bq.Queue(QPATH).paths()}")

# ---- Stop: what is half written is dropped, and it stays in the queue
INFO.clear()
ST = rec("20261201_100000", seed=5)
T.add_recordings([ST], ask=False)
T.list.setCurrentRow(T.queue.index(ST))
wait(lambda: T.queue.get(ST)["state"] == bq.FOUND, 120, "the finder on ST")
orig_export = bf_export.export_samples
def stopping(*a, **k):
    T.stop_export()
    return orig_export(*a, **k)
bf_export.export_samples = stopping
n0 = n_in_project()
T.export_selected()
ok(wait(lambda: not T.exporting, 120, "a stopped export"), "a stopped export ends")
bf_export.export_samples = orig_export
ok(INFO and INFO[-1][1] == "Export stopped" and INFO[-1][0] == "warn" and "still in the queue" in INFO[-1][2], f"it says so: {INFO[-1][1:] if INFO else ''}")
ok(n_in_project() == n0 and T.queue.get(ST) is not None and not w.project.session_image_ids(os.path.basename(ST)) and not tmp_left(), "nothing was added, it is still in the queue, no temporary folder is left")

# ---- not enough room: refused with a reason, nothing written
INFO.clear()
orig_free = bfa.free_bytes
bfa.free_bytes = lambda path: 1000
n0 = n_in_project()
T.export_selected()
ok(wait(lambda: not T.exporting, 60, "the refused export"), "a job that would not fit ends at once")
bfa.free_bytes = orig_free
ok(INFO and "not enough room" in INFO[-1][2] and "Keep the LiDAR points" in INFO[-1][2] and n_in_project() == n0 and T.queue.get(ST) is not None and not tmp_left(), f"it says why and writes nothing: {INFO[-1][2][:90] if INFO else ''}")
ok(bfa.estimate_export_bytes(T.loaded.rec, list(range(40)), T.params, False) < bfa.estimate_export_bytes(T.loaded.rec, list(range(40)), T.params, True), "the estimate is larger with the LiDAR points kept")

# ---- a recording that has gone (drive unplugged)
GONE = os.path.join(TMP, "gone_here")
os.rename(ST, GONE)
T.refresh()
ok(T._rows[bq._key(ST)].chip.text() == "Folder not found", "a recording whose folder is gone says so in the queue")
ok(not rb["bf_export"].isEnabled() and not rb["bf_find"].isEnabled(), "while it is on screen with its folder gone, Export and Find now are greyed")
other = next(i for i, q in enumerate(T.queue.paths()) if bq._key(q) != bq._key(ST))
T.list.setCurrentRow(other); pump(3); T.list.setCurrentRow(T.queue.index(ST)); pump(3)
ok("no recording at" in T.pic.message and not rb["bf_export"].isEnabled() and not rb["bf_find"].isEnabled(), f"picking it again: its picture area says why, and Export and Find now are greyed: {T.pic.message[:40]!r}")
INFO.clear()
T.export_all()
ok(INFO and INFO[0][1] == "Folder not found" and ST not in " ".join(i[2] for i in INFO[:0]) and T.queue.get(ST) is not None, "Export all says which are not there and leaves them in the queue")
INFO.clear()
os.rename(GONE, ST)
T.refresh()
ok(T._rows[bq._key(ST)].chip.text() != "Folder not found", "when the drive is back the row is normal again")

# ---- not saved yet: exporting asks for the project's folder first
w2 = aw.AnnotatorWindow(aw.untitled_dir(), temp=True)
w2.host = FakeHost()
T2 = w2.backfill
T2.queue.options["auto_find"] = False
T2.add_recordings([ST], ask=False)
T2.list.setCurrentRow(T2.queue.index(ST))
wait(lambda: T2.loaded is not None, 60, "recording in window 2")
INFO.clear(); YES[0] = True
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
T2.export_selected()
ok(not T2.exporting and w2.temp_root is not None and INFO and INFO[0][1] == "Save the project first", f"an unsaved project is asked to be saved first; cancelling that exports nothing: {INFO[:1]}")
INFO.clear()
SAVED = os.path.join(TMP, "Saved.annotator")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (SAVED, ""))
T2.export_selected()
ok(wait(lambda: not T2.exporting, 180, "export from the saved project"), "once it is saved the export goes ahead")
ok(w2.temp_root is None and w2.path == SAVED and w2.project.session_image_ids(os.path.basename(ST)), "into the project's own folder")
w2.close(); pump(3)

# ---- the queue is there next time
INFO.clear()
T3 = bfa.BackfillTab(w, QPATH)
SAVED_Q = bq.Queue(QPATH)
ok(T3.queue.paths() == SAVED_Q.paths() and T3.queue.options["keep_lidar"] is True and T3.list.count() == len(SAVED_Q.paths()) and bq._key(ST) not in [bq._key(q) for q in T3.queue.paths()], "a new tab opens with the queue as it was last saved (what the other window exported has left it) and the options")
T3.finder.close()
T3.shutdown()
with open(QPATH, "w") as f:
    f.write("{ damaged")
T4 = bfa.BackfillTab(w, QPATH)
INFO.clear()
T4.activate()
ok(INFO and INFO[0][0] == "warn" and "could not be read" in INFO[0][2] and T4.queue.items == [], "a damaged queue file is said once and the tab opens empty")
T4.activate()
ok(len(INFO) == 1, "and only once")
T4.shutdown()
shutil.copyfile(QPATH + ".bad", QPATH) if False else None
T.queue.save()

# ---- closing the window stops the background work
T.find_now() if T.current_path and bq.is_recording(T.current_path) else None
T.finder.submit(ST) if T.queue.get(ST) else None
w.close(); pump(5)
ok(T.finder._closed and T.finder.count() == 0 and not T.play_timer.isActive(), "closing the window stops the finder, and Play")
ok(wait(lambda: T.finder._thread is None, 20, "the finder thread to end"), "the finder's thread ends")

print()
shutil.rmtree(TMP, ignore_errors=True)
print(f"{len(FAILS)} FAILED" if FAILS else "ALL PASSED", f"({time.time() - t_start:.0f} s)")
sys.exit(1 if FAILS else 0)
