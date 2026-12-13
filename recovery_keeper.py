"""
recovery_keeper.py - decides when the recovery copy of each open tab is made, and brings the copies back after a crash (the files and the background
writer are in recovery.py; autosave.py owns the keeper and calls tick() once a second).

When a copy is made.  Every tab that can describe itself in its own file format (a method rec_dump() -> (extension, bytes), which changes nothing about the
tab) is looked at once a second.  A tab that has a cheap counter (rec_stamp(): it moves when the document may have changed) is only examined when the counter
moved: QUIET_S after the last change (the person stopped), or MAX_WAIT_S after the first one when the changes do not stop.  The real test ("is it different from
the file?") and the writing-out of the document run only then (and now and then, SAFETY_S, in case a change did not move the counter); a tab without a counter is
examined every POLL_S.  Whatever the examination costs is paid for by waiting: it may take at most DUTY of the time, however big the document is (the same budget
as the star after the tab name).  The writing to the disk is done by a thread: the window only makes the text.  Nothing is made during a drag or with a dialog open.

What a copy never does: it never writes the person's own file, never rebuilds the model, never ends a tool, and never changes the tab (its Undo / Redo, its
unsaved mark and its file name stay as they are).  A tab that was never saved gets a copy once it differs from what it was when it opened (a blank tab leaves none).
"""
import os
import time

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

import recovery

QUIET_S = 2.0              # a copy is made this long after the last change ...
MAX_WAIT_S = 10.0          # ... or this long after the first change when the changes keep coming
SAFETY_S = 30.0            # the real test runs at least this often (a change that did not move the counter is found within this time)
POLL_S = 2.0               # a tab without a counter is examined this often
BUSY_S = 1.0               # a drag or a dialog: look again in a moment
MIN_GAP_S = 1.0
DUTY = 0.03                # the share of the time the examinations may take
_UNSET = object()


def covered(w):
    return callable(getattr(w, "rec_dump", None))


def stamp_of(w):
    """The tab's cheap counter, or None when it has none (or it cannot tell now)."""
    fn = getattr(w, "rec_stamp", None)
    if not callable(fn):
        return None
    try:
        return fn()
    except Exception:                                      # noqa: BLE001
        return None


def mark_unsaved(w):
    """A tab that was brought back from a copy counts as having unsaved changes until it is saved (whatever the tab's own test says)."""
    w.__dict__["_force_dirty"] = True
    inner = w.save

    def save(*a, **k):
        r = inner(*a, **k)
        if r is not False and getattr(w, "path", None):
            w.__dict__["_force_dirty"] = False
        return r
    w.save = save


class Keeper:
    def __init__(self, host, clock):
        self.host, self.clock = host, clock

    # ------------------------------------------------------------------ one tab
    @staticmethod
    def state(w):
        return w.__dict__.setdefault("_rec", {"id": None, "token": None, "seen": _UNSET, "done": _UNSET, "changed": None, "quiet": 0.0, "hash": None,
                                              "base": None, "next": 0.0, "safe": 0.0, "written": None, "error": None})

    @staticmethod
    def path_of(w):
        p = getattr(w, "path", None)
        return p if isinstance(p, str) and p else None

    def eid(self, w, st):
        p = self.path_of(w)
        if p:
            return recovery.id_for_path(p)
        if not st["token"]:
            st["token"] = recovery.new_token()
        return st["token"]

    def last_written(self, w):
        """When the last copy of tab w was made (time.time()), or None."""
        return self.state(w)["written"] if "_rec" in w.__dict__ else None

    # ------------------------------------------------------------------ the timer
    def tick(self):
        now = self.clock()
        busy = QApplication.mouseButtons() != Qt.MouseButton.NoButton or QApplication.activeModalWidget() is not None
        for i in range(self.host.tabs.count()):
            w = self.host.tabs.widget(i)
            if not covered(w) or self.host.project_of(w) is not None:
                continue                                   # (the editor of a Workbench block is in its project's copy)
            st = self.state(w)
            if now < st["next"]:
                continue
            if busy:
                st["next"] = now + BUSY_S
                continue
            try:
                self.look(w, st, now)
            except Exception as ex:                        # noqa: BLE001 - a tab that cannot describe itself never disturbs the others
                st["error"] = str(ex) or type(ex).__name__
                st["next"] = now + max(MIN_GAP_S, POLL_S)

    def look(self, w, st, now):
        stamp = stamp_of(w)
        if st["base"] is None and not self.path_of(w):
            due = True                                     # a document that was never saved: what it is now is what it was opened as (the baseline)
        elif stamp is None:
            due = True                                     # no counter: the real test, spaced out by the budget below
        else:
            if stamp != st["seen"]:
                st["seen"], st["quiet"] = stamp, now
                if st["changed"] is None:
                    st["changed"] = now
            if stamp != st["done"]:
                due = now - st["quiet"] >= QUIET_S or (st["changed"] is not None and now - st["changed"] >= MAX_WAIT_S)
            else:
                due = now >= st["safe"]
        if not due:
            return
        t0 = time.perf_counter()
        self.capture(w, st)
        st["done"], st["changed"], st["safe"] = stamp, None, now + SAFETY_S
        cost = time.perf_counter() - t0
        st["next"] = now + max(POLL_S if stamp is None else MIN_GAP_S, cost * (1.0 / DUTY - 1.0))

    def capture(self, w, st):
        """The real test and, when the tab differs from its file, the copy."""
        untitled = not self.path_of(w)
        dump = None
        if untitled and st["base"] is None:
            dump = w.rec_dump()
            st["base"] = recovery.digest(dump[1])
        if not self.host.tab_dirty(w):
            self.discard(st)
            return
        ext, payload = dump or w.rec_dump()
        h = recovery.digest(payload)
        if h == st["hash"]:
            return
        if untitled and h == st["base"]:
            self.discard(st)                               # (a tab that is as it was when it opened has nothing to bring back)
            return
        self.write(w, st, ext, payload, h)

    def write(self, w, st, ext, payload, h):
        eid = self.eid(w, st)
        if st["id"] and st["id"] != eid:
            recovery.drop(st["id"])                        # the tab got a name: the copy of the unnamed document goes
        elif st["id"] is None and os.path.isfile(recovery.file_of(eid)):
            self.put_aside(eid)                            # a copy from an earlier run that nobody has decided about: kept as it is
        st["id"] = eid
        try:
            title = w.title()
        except Exception:                                  # noqa: BLE001
            title = ""
        try:
            kind = self.host.kind_label(w)
        except Exception:                                  # noqa: BLE001
            kind = ""
        recovery.put(eid, {"path": self.path_of(w), "title": title, "kind": kind, "ext": ext, "time": time.time(), "pid": os.getpid()}, payload)
        st["hash"], st["written"], st["error"] = h, time.time(), None

    @staticmethod
    def put_aside(eid):
        meta = recovery.read_header(recovery.file_of(eid))
        if meta is None or int(meta.get("pid") or 0) == os.getpid():
            return
        try:
            recovery.retarget(recovery.Entry(meta, recovery.file_of(eid)), recovery.new_token(), path=meta.get("path"))
        except Exception:                                  # noqa: BLE001
            pass

    @staticmethod
    def discard(st):
        if st["id"]:
            recovery.drop(st["id"])
        st["id"], st["hash"], st["written"] = None, None, None

    # ------------------------------------------------------------------ what the shell tells the keeper
    def saved(self, w):
        """The tab was saved (Ctrl+S, AutoSave, Save All): its copy is out of date."""
        if "_rec" not in w.__dict__:
            return
        st = self.state(w)
        self.discard(st)
        st["safe"] = 0.0                                   # looked at again at the next tick: the real test says whether it is clean

    def forget(self, w):
        """The tab was closed (saved or discarded): its copy goes."""
        if "_rec" in w.__dict__:
            self.discard(self.state(w))

    def forget_all(self):
        for i in range(self.host.tabs.count()):
            self.forget(self.host.tabs.widget(i))

    # ------------------------------------------------------------------ after a crash
    def restore(self, e, as_copy=False):
        """Brings the copy `e` back as a tab, marked as having unsaved changes.  -> (tab or None, a sentence for the person or "").
        as_copy: as a separate tab with no file (the person's own file is not involved); a file that is open in a tab already comes back that way."""
        host, note = self.host, ""
        data = e.payload()
        target = e.path
        if target and (as_copy or host.find_tab(target) is not None):
            if not as_copy:
                note = f"{os.path.basename(target)} is open in a tab already, so its recovered work came back as a separate tab."
            target = None
        ext = e.ext or (os.path.splitext(e.path)[1] if e.path else "")
        folder = os.path.dirname(os.path.abspath(e.path)) if e.path else ""
        if not (folder and os.path.isdir(folder)):
            folder = recovery.folder()
        tmp = None
        for d in dict.fromkeys([folder, recovery.folder()]):          # next to the file (relative links keep working), else in the recovery folder
            cand = os.path.join(d, ".opara-recovered-" + e.id + ext)
            try:
                with open(cand, "wb") as f:
                    f.write(data)
                tmp = cand
                break
            except OSError:
                continue
        if tmp is None:
            return None, "The recovered work could not be written out to be opened."
        try:
            w = host.open_path(tmp)
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        if w is None:
            return None, f"{e.title or e.id} could not be opened."
        new_id = recovery.id_for_path(target) if target else (e.id if e.id.startswith("u-") else recovery.new_token())
        recovery.retarget(e, new_id, path=target)
        w.path = target
        st = self.state(w)
        st["id"], st["token"], st["base"], st["hash"] = new_id, (None if target else new_id), "", None
        mark_unsaved(w)
        host.refresh_titles()
        return w, note
