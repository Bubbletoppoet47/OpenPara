"""
recovery.py - recovery copies of the documents that are open (Qt-free: the files, the background writer, the scan at start).

A recovery copy is a second file, kept apart from the person's own file, that holds the unsaved work of one open tab.  It is written a moment after
the person stops editing (recovery_keeper.py decides when), by a background thread, so that the window never waits for the disk; the person's own
file is never touched by it.  It goes away when the tab is saved or closed.  After a crash (or a power cut) the copies that are left are found at
the next start and the person is asked what to do with them (gpd_app.py: offer_recovery).

One copy = one file  <user folder>/Recovery/<id>.rec :   b"OPREC1 " + one line of JSON (the header) + b"\\n" + the document in the tab's own file
format (what Save would have written).  The header: id, path (the file the tab had, or None for a document that was never saved), title, kind, ext
(the file extension the payload opens with), time (when the copy was made), pid (the program that made it).  The id is a hash of the file's path (one copy
per file) or "u-" and a random token (one copy per unsaved document).
"""
import hashlib
import json
import os
import threading
import time
import uuid

import paths

FOLDER = None                      # a test puts its own folder here; None = <user folder>/Recovery
MAGIC = b"OPREC1 "
HEADER_MAX = 1 << 16
SUFFIX = ".rec"


def folder():
    d = FOLDER or os.path.join(paths.user_dir(), "Recovery")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


def id_for_path(path):
    """The id of the copy of the file `path` (one copy per file, however the path is spelled)."""
    return "p-" + hashlib.sha1(os.path.normcase(os.path.abspath(path)).encode("utf-8", "replace")).hexdigest()[:20]


def new_token():
    """The id of the copy of a document that has no file yet."""
    return "u-" + uuid.uuid4().hex[:16]


def digest(payload):
    return hashlib.sha1(payload).hexdigest()


def file_of(eid):
    return os.path.join(folder(), eid + SUFFIX)


# ---------------------------------------------------------------------------------------------------------------- the files
def pack(meta, payload):
    return MAGIC + json.dumps(meta, separators=(",", ":"), ensure_ascii=True).encode("ascii") + b"\n" + bytes(payload)


def write_now(eid, meta, payload):
    """Writes the copy `eid` in one step (a temporary file, flushed to the disk, then renamed over the old copy: a crash leaves the old copy or the new one)."""
    meta = dict(meta, id=eid, size=len(payload))
    final = file_of(eid)
    tmp = f"{final}.{os.getpid()}.tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(pack(meta, payload))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, final)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def remove_now(eid):
    try:
        os.remove(file_of(eid))
    except OSError:
        pass


class Entry:
    """One copy found on the disk (the header only; the payload is read when it is restored)."""

    def __init__(self, meta, file):
        self.meta, self.file = meta, file
        self.id = meta.get("id") or os.path.basename(file)[:-len(SUFFIX)]
        self.path = meta.get("path") or None
        self.title = meta.get("title") or ""
        self.kind = meta.get("kind") or ""
        self.ext = meta.get("ext") or ""
        self.time = float(meta.get("time") or 0.0)
        self.pid = int(meta.get("pid") or 0)

    def payload(self):
        with open(self.file, "rb") as f:
            raw = f.read()
        i = raw.index(b"\n")
        return raw[i + 1:]

    def newer_than_file(self):
        """False when the person's own file was written after this copy was made (the copy is then out of date)."""
        if not self.path:
            return True
        try:
            return os.path.getmtime(self.path) < self.time
        except OSError:
            return True                                    # the file is gone (moved, deleted): the copy is all that is left


def read_header(file):
    try:
        with open(file, "rb") as f:
            head = f.read(HEADER_MAX)
        if not head.startswith(MAGIC):
            return None
        i = head.index(b"\n")
        meta = json.loads(head[len(MAGIC):i].decode("ascii"))
        return meta if isinstance(meta, dict) else None
    except (OSError, ValueError):
        return None


def pid_alive(pid):
    """True when the process `pid` is running (another OpenPara window that is making copies of its own)."""
    if pid <= 0:
        return False
    try:
        if os.name == "nt":
            import ctypes
            k32 = ctypes.windll.kernel32
            h = k32.OpenProcess(0x1000, 0, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            code = ctypes.c_ulong()
            ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
            k32.CloseHandle(h)
            return bool(ok) and code.value == 259          # STILL_ACTIVE
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except Exception:                                      # noqa: BLE001
        return False


def scan(own_pid=None, alive=pid_alive):
    """The copies that belong to no running program, oldest first.  A copy of a file that was saved after the copy was made is out of date and is removed
    here; a file that does not read as a copy is left alone (a leftover temporary file older than a day is removed)."""
    own_pid = os.getpid() if own_pid is None else own_pid
    out, d = [], folder()
    try:
        names = os.listdir(d)
    except OSError:
        return out
    now = time.time()
    for n in names:
        f = os.path.join(d, n)
        if n.endswith(".tmp"):
            try:
                if now - os.path.getmtime(f) > 86400:
                    os.remove(f)
            except OSError:
                pass
            continue
        if not n.endswith(SUFFIX):
            continue
        meta = read_header(f)
        if meta is None:
            continue
        e = Entry(meta, f)
        if e.pid and e.pid != own_pid and alive(e.pid):
            continue
        if not e.newer_than_file():
            remove_now(e.id)
            continue
        out.append(e)
    out.sort(key=lambda e: e.time)
    return out


def retarget(e, new_id, path=None):
    """Gives the copy `e` another id (and file path): the unsaved work of a file opened as a separate, unnamed document keeps its copy."""
    payload = e.payload()
    meta = dict(e.meta, id=new_id, path=path, time=time.time(), pid=os.getpid())
    write_now(new_id, meta, payload)
    if new_id != e.id:
        remove_now(e.id)
    return Entry(dict(meta, size=len(payload)), file_of(new_id))


# ---------------------------------------------------------------------------------------------------------------- the writer thread
class Writer:
    """One background thread that does the writing and removing, in the order it was asked.  A copy that is asked for again before the thread got to
    it is written once, with the newest content."""

    def __init__(self):
        self.cv = threading.Condition()
        self.pending = {}                                  # id -> ("w", meta, payload) | ("d", None, None)
        self.busy = False
        self.thread = None
        self.error = None                                  # the text of the last failure, None after a success

    def _run(self):
        while True:
            with self.cv:
                while not self.pending:
                    self.busy = False
                    self.cv.notify_all()
                    self.cv.wait()
                eid = next(iter(self.pending))
                op, meta, payload = self.pending.pop(eid)
                self.busy = True
            try:
                if op == "w":
                    write_now(eid, meta, payload)
                else:
                    remove_now(eid)
                self.error = None
            except Exception as ex:                        # noqa: BLE001 - a full disk never reaches the window; the next copy tries again
                self.error = str(ex) or type(ex).__name__

    def _ensure(self):
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._run, name="recovery-writer", daemon=True)
            self.thread.start()

    def put(self, eid, meta, payload):
        with self.cv:
            self.pending[eid] = ("w", meta, payload)
            self._ensure()
            self.cv.notify_all()

    def drop(self, eid):
        with self.cv:
            self.pending[eid] = ("d", None, None)
            self._ensure()
            self.cv.notify_all()

    def flush(self, timeout=10.0):
        """Waits until everything asked for is on the disk (the window closing, a test).  -> True when it is."""
        end = time.monotonic() + timeout
        with self.cv:
            while self.pending or self.busy:
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self.cv.wait(min(left, 0.05))
        return True


WRITER = Writer()


def put(eid, meta, payload):
    WRITER.put(eid, meta, payload)


def drop(eid):
    WRITER.drop(eid)


def flush(timeout=10.0):
    return WRITER.flush(timeout)
