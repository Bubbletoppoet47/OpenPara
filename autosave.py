"""
autosave.py - the AutoSave switch at the top of the window, like Word's, the "Saved hh:mm:ss" text beside it, and the recovery copies.

Three things happen here:

* Ctrl+S (and Save, Save As, Save All) saves at once, however the AutoSave timer stands, and the text beside the switch says "Saved 1:52:07 PM" (green for a
  few seconds), whether or not the switch is on.  If the save failed the text turns red and says why.
* The switch: while it is On, the tab on screen is looked at once every "AutoSave every" (Settings > Performance, minutes:seconds, 1:00 unless changed; never
  sooner than 5 seconds): a tab with unsaved changes is written to ITS OWN FILE then ("AutoSaved 1:52:40 PM"), so a burst of edits or a rebuild after every
  keystroke writes once, the (costly) test "has this changed?" runs only when the tab's counter moved (or now and then), and nothing is written while a mouse
  button is held (a drag), a dialog is open, or the tab is in the middle of something that saving would break (a part with edits inside a sketch that are not
  built yet, a drawing with a tool half done: the look is repeated a moment later).  The file is replaced in one step (see fileio.py) and no backup is made;
  Undo / Redo are not touched.  The switch is remembered per file in userdata/autosave.json.  Off by default; a file with no name asks for one when turned on.
* Recovery copies (recovery_keeper.py), always on, whatever the switch says: a few seconds after you stop editing, a second file with the unsaved work is
  written in the background to the program's own data folder.  Your file is not touched; the window does not wait.  After a crash the next start offers
  the copies back.
"""
import json
import os
import time

import recovery_keeper
import settings

from PyQt6.QtCore import QObject, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QAbstractButton, QApplication, QHBoxLayout, QLabel, QToolBar, QWidget

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE = os.path.join(HERE, "userdata", "autosave.json")
TICK_MS = 1000                 # the timer only compares clocks; the "changed?" test runs when a tab's interval is up
RETRY_S = 5.0                  # a failed save is tried again after this long (or the interval, when that is shorter)
BUSY_S = 1.0                   # a look that finds a drag or a dialog is repeated after this long
DEFER_S = 2.0                  # a look that finds the tab in the middle of something (an unbuilt sketch edit, a half-done tool) is repeated after this long
FLASH_S = 3.0                  # the "Saved" text is green this long
CHECK_EVERY = 4                # the real "has it changed?" test runs at least once per this many intervals even when the tab's counter did not move
clock = time.monotonic         # (a test puts its own clock here)


def interval():
    """Seconds between two looks at a tab."""
    try:
        return max(5.0, float(settings.get("autosave_s")))
    except Exception:          # noqa: BLE001
        return 60.0


class Switch(QAbstractButton):
    """A small on / off switch (a pill with a knob)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(QSize(38, 20))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on, ok = self.isChecked(), self.isEnabled()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#2b7de9" if on and ok else "#2b7de966" if on else "#b8c1d1" if ok else "#d9dee8"))
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), self.height() / 2, self.height() / 2)
        r = self.height() - 6
        x = self.width() - r - 3 if on else 3
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(x, 3, r, r))


def _key(path):
    return os.path.normcase(os.path.abspath(path)) if path else None


class AutoSave(QObject):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.remembered = self.load_store()
        self.bar = QToolBar("AutoSave", host)
        self.bar.setMovable(False)
        self.bar.setFloatable(False)
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(6, 0, 6, 0)
        lay.setSpacing(8)
        self.switch = Switch()
        self.label = QLabel("AutoSave")
        self.status = QLabel("")
        self.status.setStyleSheet("color:#4a5872;")
        for w in (self.label, self.switch, self.status):
            lay.addWidget(w)
        self.bar.addWidget(box)
        host.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.bar)
        self.switch.clicked.connect(self.clicked)
        self.keeper = recovery_keeper.Keeper(host, lambda: clock())          # (looked up at each call: a test puts its own clock in)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(TICK_MS)
        host.tabs.currentChanged.connect(lambda _i: self.sync())
        self.sync()

    # ------------------------------------------------------------------ the remembered files
    @staticmethod
    def load_store():
        try:
            with open(STORE, encoding="utf-8") as fh:
                return set(json.load(fh))
        except Exception:
            return set()

    def save_store(self):
        try:
            os.makedirs(os.path.dirname(STORE), exist_ok=True)
            from fileio import write_text
            write_text(STORE, json.dumps(sorted(self.remembered)))
        except Exception:
            pass

    # ------------------------------------------------------------------ one tab
    def state(self, w):
        return w.__dict__.setdefault("_autosave", {"on": False, "last": 0.0, "wait": None, "fail": 0, "msg": "", "bad": False, "flash": 0.0,
                                                   "saved_stamp": None, "checked": 0.0})

    def target(self, w):
        """The tab whose AutoSave state `w` shows: the project tab for the editor of a Workbench block (the block's document is saved WITH its project, so the switch
        and the text beside it belong to the project whichever of its tabs is on screen), else w itself."""
        owner = self.host.project_of(w) if w is not None else None
        return owner if owner is not None else w

    def available(self, w):
        return self.host.saveable(w)

    def is_on(self, w):
        return bool(w is not None and self.available(w) and self.state(w)["on"])

    def set_on(self, w, on):
        """Turn AutoSave on / off for tab w.  Turning it on for a file with no name asks for one first (False when that was cancelled).  For the editor of a Workbench
        block it is the project's switch."""
        w = self.target(w)
        if not self.available(w):
            return False
        st = self.state(w)
        if on and not getattr(w, "path", None):
            if not self.host.save_widget(w, as_new=True) or not getattr(w, "path", None):
                st["on"] = False
                self.sync()
                return False
        st["on"], st["last"], st["wait"], st["fail"], st["bad"] = bool(on), clock(), None, 0, False
        k = _key(getattr(w, "path", None))
        if k:
            (self.remembered.add if on else self.remembered.discard)(k)
            self.save_store()
        st["msg"] = "AutoSave is on" if on else ""
        if on and self.host.tab_dirty(w):
            self.write(w)                                  # unsaved changes are saved at once
        self.sync()
        return True

    def clicked(self):
        w = self.target(self.host.cur())
        self.set_on(w, self.switch.isChecked())

    def stamp_now(self, w):
        return recovery_keeper.stamp_of(w)

    def write(self, w):
        """Save tab w now (its own save routine; no dialogs).  True when written."""
        st = self.state(w)
        self.status.setText("Saving...")
        self.status.repaint()
        try:
            ok = w.save()
        except TypeError:
            ok = w.save(as_new=False)
        except Exception as ex:
            ok, err = False, str(ex) or type(ex).__name__
            st["bad"], st["msg"] = True, f"AutoSave failed: {err}"
            return False
        if ok is False:
            st["bad"], st["msg"] = True, "AutoSave could not save"
            return False
        st["bad"], st["fail"], st["last"], st["wait"] = False, 0, clock(), None
        st["msg"] = "AutoSaved " + time.strftime("%I:%M:%S %p").lstrip("0")
        st["saved_stamp"] = self.stamp_now(w)
        self.keeper.saved(w)
        try:
            self.host.refresh_titles()
        except Exception:
            pass
        return True

    def note_saved(self, w):
        """The shell saved tab w (Ctrl+S, Save As, Save All): the text beside the switch says so, for a few seconds in green; the interval starts again; the
        recovery copy of the tab, now out of date, goes."""
        w = self.target(w)
        if not self.available(w):
            return
        st = self.state(w)
        now = clock()
        st["bad"], st["fail"], st["last"], st["wait"] = False, 0, now, None
        st["msg"] = "Saved " + time.strftime("%I:%M:%S %p").lstrip("0")
        st["flash"] = now + FLASH_S
        st["saved_stamp"] = self.stamp_now(w)
        self.keeper.saved(w)
        self.sync()
        QTimer.singleShot(int(FLASH_S * 1000) + 150, self.sync)                  # (the green goes)

    def note_failed(self, w, why):
        """The shell could not save tab w: the text beside the switch turns red and says why."""
        w = self.target(w)
        if not self.available(w):
            return
        st = self.state(w)
        st["bad"], st["msg"] = True, "Could not save: " + (why or "see the message")
        self.sync()

    def tick(self):
        if getattr(self, "_in_tick", False):
            return
        self._in_tick = True
        try:
            self._tick()
        finally:
            self._in_tick = False

    def _tick(self):
        now = clock()
        self.keeper.tick()                                  # the recovery copies (always on)
        for i in range(self.host.tabs.count()):
            w = self.host.tabs.widget(i)
            if not self.available(w) or self.host.project_of(w) is not None:
                continue                                    # (the editor of a block is saved with its project, never on its own)
            st = self.state(w)
            if not st["on"]:
                k = _key(getattr(w, "path", None))
                if k and k in self.remembered:             # a file opened that was left with AutoSave on
                    st["on"], st["last"], st["wait"] = True, now, None
                    st["msg"] = "AutoSave is on"
                continue
            if now - st["last"] < (interval() if st["wait"] is None else st["wait"]):      # (a change of the setting counts at once)
                continue
            st["last"], st["wait"] = now, None
            if QApplication.mouseButtons() != Qt.MouseButton.NoButton or QApplication.activeModalWidget() is not None:
                st["wait"] = BUSY_S                         # not during a drag or with a dialog open: look again in a moment
                continue
            stamp = self.stamp_now(w)
            if stamp is not None and stamp == st["saved_stamp"] and now - st["checked"] < CHECK_EVERY * interval():
                continue                                    # the tab's counter has not moved since the last save: no test needed (yet)
            busy = getattr(w, "autosave_busy", None)
            if callable(busy) and busy():
                st["wait"] = DEFER_S                        # saving now would rebuild the part / end the tool the person is using: a moment later
                continue
            st["checked"] = now
            if not self.host.tab_dirty(w):                  # (the costly test: once per interval, and only when the counter moved)
                st["saved_stamp"] = stamp
                continue
            if not self.write(w):
                st["fail"] += 1
                st["wait"] = min(RETRY_S, interval())       # a failed save is retried soon, without a dialog
        self.sync()

    def sync(self):
        """The switch and the status show the tab on screen."""
        w = self.target(self.host.cur())
        ok = self.available(w)
        self.switch.setEnabled(ok)
        self.switch.blockSignals(True)
        self.switch.setChecked(ok and self.state(w)["on"])
        self.switch.blockSignals(False)
        self.switch.update()
        if not ok:
            self.status.setText("")
            self.switch.setToolTip("This tab has no file of its own to save.")
            self.label.setToolTip(self.switch.toolTip())
            return
        st = self.state(w)
        proj = getattr(w, "owns_editors", False)
        self.switch.setToolTip(("AutoSave: write the project, with everything in its blocks, after every change (no backup is kept; Undo / Redo still work)." if not st["on"]
                                else "AutoSave is on: the project file, with everything in its blocks, is written a moment after each change.") if proj else
                               ("AutoSave: write this file after every change (no backup is kept; Undo / Redo still work)." if not st["on"]
                                else "AutoSave is on: the file is written a moment after each change."))
        self.status.setText(st["msg"])                         # (shown whether or not the switch is on: a Ctrl+S says it saved)
        flash = clock() < st["flash"]
        self.status.setStyleSheet("color:#c00000;" if st["bad"] else "color:#1a7f37;font-weight:600;" if flash else "color:#4a5872;")
        made = self.keeper.last_written(w)
        self.status.setToolTip(("Recovery copy of the unsaved work made at " + time.strftime("%I:%M:%S %p", time.localtime(made)).lstrip("0") + ". It never replaces your file.")
                               if made else "Unsaved work is kept in a recovery copy a few seconds after you stop editing (your file is not touched).")
