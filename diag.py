"""
diag.py - Settings > Diagnostics: a recording of what the program is doing, kept as a text file that can be sent back.

It records METADATA only: when something happened, what it was called, how long it took and how big it was.  It never records a model, a sketch,
typed text, a file's contents or a password.  A file name appears only where the program itself says it (a tab's name, an error message), with the
user's name in the path replaced.

What is recorded (every line has a clock time and the seconds since the recording began):
  session   the computer and the program: versions, cores, memory, the graphics card, the screens, the settings that are not the default
  tab       the tab, page or window that was opened; the dialogs and their text (a message box says what it says)
  click     a button, menu entry or key (F-keys, Esc, Enter, Delete and every Ctrl / Alt shortcut; letters you type are NOT recorded)
  status    what the status line said
  job       every background thread (a solver, a mesh, a loader): start, end, seconds, and how much of that the computer really worked (cpu)
  stage     where a long job is: its own progress text and, every few seconds, the lines of code it is in (the same place twice = stuck there)
  nav       each turn / pan / zoom of the 3D view: how long it lasted, steps per second, the time of a step and of a drawing, the model's size
  render    a drawing of a 3D view that took long
  pick      a pick or hover that took long
  lag       an input (click, key, hover, wheel, tab, menu entry) that took long to be answered: how long, the limit for its kind, the code it was in;
            the report also counts every answer per action: HOW FAST THE PROGRAM ANSWERED
  stall     the window stopped answering: how long, and the lines of code it was in (and every other thread), so what was blocking it
  error     an error that was not caught, a Qt or library warning, a line the program wrote to its error output
  sample    every few seconds: processor use, memory, drawings per second, running jobs
  mark      the moments you marked yourself (Ctrl+Alt+M)

The recording is kept in the data folder (diag_run.log for this run, diag_prev.log for the run before, so that a freeze that ends in "End task" is
still there afterwards) and is limited in size.  report_text() makes the one text file: what stands out first, then the timeline.

Nothing here may ever be the reason something else fails: every entry point swallows its own errors, and with the recording off each call returns at
once (a flag test).  No Qt import at the top: the module can be imported before the application exists.
"""
import atexit
import collections
import faulthandler
import logging
import os
import platform
import re
import sys
import threading
import time
import traceback
import weakref

import paths

NAME_RUN = "diag_run.log"
NAME_PREV = "diag_prev.log"
NAME_STALL = "diag_stall.txt"             # faulthandler: every thread's Python stack while the window thread is stuck inside a library call
NAME_STALL_PREV = "diag_stall_prev.txt"
MEM_LINES = 30000                         # entries kept in memory (the report's timeline)
FILE_CAP = 5_000_000                      # bytes of the file of one run; past it the older half of the entries goes
STALL_S = 0.2                             # the window did not answer for this long: a stall
SLOW_RENDER_S = 0.15                      # a drawing of a 3D view this slow is written down
SLOW_STEP_S = 0.12                        # a hover / pick / pivot search this slow is written down
NAV_IDLE_S = 0.6                          # a turn, pan or zoom is over when no step came for this long
JOB_SAMPLE_FIRST_S = 3.0                  # a job running this long gets its lines of code looked at ...
JOB_SAMPLE_EVERY_S = 5.0                  # ... and then every this many seconds
FH_TIMEOUT_S = 4.0                        # faulthandler dumps every stack when the window has not beaten for this long (a library call that keeps Python's lock)
SAMPLE_EVERY_S = 5.0
TRACE_EVERY_S = 0.25                      # while the window does not answer, its lines of code are taken this often (the whole time it lasts) ...
TRACE_MAX = 4000                          # ... at most this many per stall (past that every second one is dropped)
STACK_DEPTH = 30                          # lines of code kept of each look
LONG_S = 2.0                              # a stall this long gets the table of where its time went
LIVE_AT_S = 2.0                           # a stall still going after this long is written down at once ("STILL STUCK"), again at 10 s, then every LIVE_EVERY_S
LIVE_EVERY_S = 30.0
DETAIL_S = 1.0                            # from this long on a stall also gets the processor time of every thread
LAG_NOTE_S = 0.15                         # an input answered this slowly is written down, with the code it was in
LIMITS = {"move": 0.05, "drag": 0.05, "wheel": 0.08, "key": 0.1, "click": 0.1, "tab": 0.5, "menu": 1.0, "command": 1.0}   # seconds a person accepts for each kind of input

_lock = threading.RLock()
_S = {"on": False, "t0": 0.0, "wall0": 0.0, "fh": None, "fh_stall": None, "size": 0, "path": None, "fh_t": 0.0, "tab": "", "sampling": False, "dog": None,
      "hooked": False, "filter": None, "app": None, "ended": None, "fh_ok": True, "cpu0": 0.0, "last_sample": 0.0, "quiet_t": 0.0, "tee": None, "atexit": False}
_lines = collections.deque(maxlen=MEM_LINES)             # (seconds since start, wall clock, kind, text)
_counts = collections.Counter()
_last = {}                                               # throttle key -> [time, suppressed count]
_stalls = []                                             # {"t", "seconds", "where", "text", ... (see _stall)}
_active = {}                                             # thread id -> the timed steps open on that thread (diag.timed), outermost first
_caches = {}                                             # name -> [hits, misses]  (diag.cache)
_lat = {}                                                # action -> {"n", "sum", "max", "over", "excess", "times", "worst", "usual"}  (reply times)
_pend = [None]                                           # the input that waits for its answer: {"t", "kind", "name", "tab", "n", "smp"}
_errors = collections.OrderedDict()                      # first line -> [count, first time, full text]
_jobs = {}                                               # id -> record (see _job_begin)
_job_done = []                                           # finished job records (the last 400)
_navs = []                                               # finished navigation bursts (the last 300)
_cur_nav = [None]
_stats = {}                                              # name -> [count, total s, max s, slow count]
_render = {"n": 0, "sum": 0.0, "max": 0.0, "slow": 0, "bins": [0, 0, 0, 0, 0], "t": 0.0, "n_int": 0, "sum_int": 0.0, "max_int": 0.0}
_plotters = []                                           # [weakref(plotter), label, [(render window ref, observer ids)]]
_gl = {"text": None}
_marks = []                                              # (seconds, text)
_patches = []                                            # (owner, name, original) to put back
_tl = threading.local()
_HOME = os.path.expanduser("~")
_BIN_EDGES = (0.016, 0.033, 0.1, 0.25)                   # drawing times: under 16 ms, 33 ms, 100 ms, 250 ms, more


# ------------------------------------------------------------------------------------------------------ small helpers
def is_on():
    return _S["on"]


def tick():
    """The start of something to time: a number to give to nav_step / since (0.0 when nothing is recorded, so the call costs nothing)."""
    return time.perf_counter() if _S["on"] else 0.0


def data_folder():
    return paths.user_dir()


def _path(name):
    return os.path.join(paths.user_dir(), name)


def scrub(text, limit=None):
    """The text with the user's name taken out of every path, control characters removed and, with `limit`, cut short."""
    try:
        s = str(text)
        if _HOME and len(_HOME) > 3:
            s = s.replace(_HOME, "~").replace(_HOME.replace("\\", "/"), "~")
        s = re.sub(r"(?i)([A-Z]:[\\/]+Users[\\/]+)[^\\/\s\"']+", r"\1<user>", s)
        s = re.sub(r"(/home/|/Users/)[^/\s\"']+", r"\1<user>", s)
        s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)
        if limit and len(s) > limit:
            s = s[:limit] + f"... (+{len(s) - limit} characters)"
        return s
    except Exception:                                    # noqa: BLE001
        return ""


def _clock(wall):
    return time.strftime("%H:%M:%S", time.localtime(wall)) + f".{int((wall % 1) * 1000):03d}"


def _fmt(rec):
    rel, wall, kind, text = rec
    first, *rest = str(text).split("\n")
    out = f"{_clock(wall)} {rel:9.3f}s  {kind:<7} {first}"
    for r in rest:
        out += "\n" + " " * 31 + r
    return out


def _short_frames(frame, n=8, skip_self=True):
    """The innermost n lines of code of a thread: 'file.py:123 name', innermost first."""
    out = []
    try:
        for f in traceback.walk_stack(frame):
            fn = f[0].f_code.co_filename
            if skip_self and os.path.basename(fn) == "diag.py":
                continue
            parts = fn.replace("\\", "/").split("/")
            nm = "/".join(parts[-2:]) if "site-packages" in fn and len(parts) > 1 else parts[-1]
            out.append(f"{nm}:{f[1]} {f[0].f_code.co_name}")
            if len(out) >= n:
                break
    except Exception:                                    # noqa: BLE001
        pass
    return out


def _mb(n):
    return f"{n / 1048576.0:,.0f} MB"


def rss_bytes():
    """The memory this process holds now (psutil when there is one, else the platform's own answer); 0 when unknown."""
    try:
        import psutil
        return psutil.Process().memory_info().rss
    except Exception:                                    # noqa: BLE001
        pass
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
            pmc = PMC()
            pmc.cb = ctypes.sizeof(PMC)
            ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
            return int(pmc.WorkingSetSize)
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except Exception:                                    # noqa: BLE001
        return 0


def _ram():
    try:
        import psutil
        m = psutil.virtual_memory()
        return m.total, m.available
    except Exception:                                    # noqa: BLE001
        pass
    try:
        if sys.platform == "win32":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong), ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
            ms = MS()
            ms.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
            return ms.ullTotalPhys, ms.ullAvailPhys
        info = {}
        with open("/proc/meminfo") as f:
            for ln in f:
                k, _, v = ln.partition(":")
                info[k] = int(v.split()[0]) * 1024
        return info.get("MemTotal", 0), info.get("MemAvailable", 0)
    except Exception:                                    # noqa: BLE001
        return 0, 0


# ------------------------------------------------------------------------------------------------------ the entries
def _open_run(rotate=True):
    """diag_run.log -> diag_prev.log (and the same for the stall dump), then a new diag_run.log."""
    try:
        for cur, prev in ((NAME_RUN, NAME_PREV), (NAME_STALL, NAME_STALL_PREV)):
            c = _path(cur)
            if os.path.exists(c):
                if rotate:
                    os.replace(c, _path(prev))
                else:
                    os.remove(c)
    except OSError:
        pass
    _S["fh"] = open(_path(NAME_RUN), "w", encoding="utf-8", buffering=1, errors="replace")
    _S["size"] = 0


def _raw(text):
    """One line of the file that is not an entry (the header lines start with '# ')."""
    fh = _S["fh"]
    if fh is None:
        return
    try:
        fh.write(text + "\n")
        _S["size"] += len(text) + 1
    except (OSError, ValueError):
        pass


def _trim_file():
    """The file passed its size: the first lines (the header) and the newer half stay."""
    try:
        fh = _S["fh"]
        fh.close()
        with open(_path(NAME_RUN), encoding="utf-8", errors="replace") as f:
            lines = f.read().split("\n")
        notice = "# (older entries of this run were dropped here to keep the file small)"
        head = [x for x in lines[:60] if x.startswith("# ") and x != notice]
        body = [x for x in lines[len([1 for x in lines[:60] if x.startswith("# ")]):]]
        keep = head + [notice] + body[len(body) // 2:]
        with open(_path(NAME_RUN), "w", encoding="utf-8") as f:
            f.write("\n".join(keep))
        _S["fh"] = open(_path(NAME_RUN), "a", encoding="utf-8", buffering=1, errors="replace")
        _S["size"] = os.path.getsize(_path(NAME_RUN))
    except Exception:                                    # noqa: BLE001
        _S["fh"] = None


def _add(t, kind, text):
    rel = t - _S["t0"]
    rec = (rel, _S["wall0"] + rel, kind, scrub(text, 16000 if kind == "stall" else 6000))
    with _lock:
        _lines.append(rec)
        _counts[kind] += 1
        fh = _S["fh"]
        if fh is not None:
            s = _fmt(rec)
            try:
                fh.write(s + "\n")
                _S["size"] += len(s) + 1
            except (OSError, ValueError):
                _S["fh"] = None
            if _S["size"] > FILE_CAP:
                _trim_file()


def note(kind, text="", every=None, key=None):
    """One entry.  `every`: at most one entry per `key` (default: the kind and the first words) in that many seconds; the others are counted and the
    next entry says how many there were."""
    if not _S["on"] or getattr(_tl, "busy", False):
        return
    _tl.busy = True
    try:
        t = time.monotonic()
        text = str(text)
        if every is not None:
            k = (kind, key if key is not None else text[:40])
            with _lock:
                prev = _last.get(k)
                if prev is not None and t - prev[0] < every:
                    prev[1] += 1
                    return
                skipped = prev[1] if prev else 0
                _last[k] = [t, 0]
                if len(_last) > 2000:
                    _last.clear()
            if skipped:
                text += f"   (+{skipped} like it in the last {every:g} s)"
        _add(t, kind, text)
    except Exception:                                    # noqa: BLE001
        pass
    finally:
        _tl.busy = False


def mark(text=""):
    """The person marks a moment (a freeze they are in, something that looked wrong)."""
    if not _S["on"]:
        return False
    t = time.monotonic()
    _marks.append((t - _S["t0"], scrub(text, 400)))
    note("mark", ">>> " + (scrub(text, 400) or "(a marked moment)") + " <<<")
    return True


def stat(name, seconds, slow=SLOW_STEP_S, detail=""):
    """The time of one run of something that happens often (a hover pick, a pivot search); the report lists count / average / longest, and a slow one is
    also written down."""
    if not _S["on"]:
        return
    try:
        if callable(detail):                                 # worked out only for a slow one or a new longest (it can be a costly count)
            old = _stats.get(name)
            detail = detail() if seconds >= slow or old is None or seconds > old[2] else ""
        with _lock:
            st = _stats.setdefault(name, [0, 0.0, 0.0, 0, ""])
            st[0] += 1
            st[1] += seconds
            if seconds > st[2]:
                st[2], st[4] = seconds, str(detail)[:80]
            if seconds >= slow:
                st[3] += 1
        if seconds >= slow:
            took = f"{seconds:.1f} s" if seconds >= 1.0 else f"{seconds * 1000:.0f} ms"
            note("step" if seconds >= 1.0 else "pick", f"{name} took {took}" + (f"  {detail}" if detail else ""), every=1.0, key=name)
    except Exception:                                    # noqa: BLE001
        pass


def since(name, t0, slow=SLOW_STEP_S, detail=""):
    """stat() for something started with tick()."""
    if _S["on"] and t0:
        stat(name, time.perf_counter() - t0, slow, detail)


class _Null:
    detail = ""

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


_NULL = _Null()


class _Timer:
    def __init__(self, name, slow, detail):
        self.name, self.slow, self.detail, self.t0 = name, slow, detail, 0.0

    def label(self):
        d = self.detail
        return self.name + (f" ({d})" if d and not callable(d) else "")        # (a callable detail is not called here: this runs on the watcher's thread)

    def __enter__(self):
        self.t0 = time.perf_counter()
        try:
            _active.setdefault(threading.get_ident(), []).append(self)        # the steps open on this thread: a stall says which of them it was in
        except Exception:                                # noqa: BLE001
            pass
        return self

    def __exit__(self, *a):
        dt = time.perf_counter() - self.t0
        try:
            st = _active.get(threading.get_ident())
            if st:
                if st[-1] is self:
                    st.pop()
                elif self in st:
                    st.remove(self)
        except Exception:                                # noqa: BLE001
            pass
        stat(self.name, dt, self.slow, self.detail)
        return False


def timed(name, slow=SLOW_STEP_S, detail=""):
    """with diag.timed('hover pick') as t: ...   (nothing is done when the recording is off).  Its count, total, average and longest go in the report, one
    that took `slow` seconds is also written down, and a stall says which timed steps were open while it lasted.  `t.detail = '...'` adds what is known only later."""
    return _Timer(name, slow, detail) if _S["on"] else _NULL


def cache(name, hit):
    """One use of a cache: a hit or a miss (the report lists both counts, so it shows whether a rebuild started from nothing)."""
    if not _S["on"]:
        return
    try:
        c = _caches.get(name)
        if c is None:
            c = _caches.setdefault(name, [0, 0])
        c[0 if hit else 1] += 1
    except Exception:                                    # noqa: BLE001
        pass


# ------------------------------------------------------------------------------------------------------ errors
def _exc_text(et, ev, tb, limit=14):
    try:
        return "".join(traceback.format_exception(et, ev, tb, limit=-limit)).rstrip()
    except Exception:                                    # noqa: BLE001
        return f"{getattr(et, '__name__', et)}: {ev}"


def _error(where, text):
    first = ""
    for ln in reversed(str(text).strip().splitlines()):
        if ln.strip():
            first = ln.strip()
            break
    k = scrub(first, 160)
    with _lock:
        e = _errors.get(k)
        if e is None:
            _errors[k] = [1, time.monotonic() - _S["t0"], scrub(text, 3000), where]
            if len(_errors) > 300:
                _errors.popitem(last=False)
        else:
            e[0] += 1
    if e is None:
        note("error", f"{where}: {text}")
    else:
        note("error", f"{where}: {first}   (the same error again, {e[0]} times so far)", every=5.0, key=k)


def _hook_exc(et, ev, tb):
    try:
        if not issubclass(et, (KeyboardInterrupt, SystemExit)):
            _error("uncaught error", _exc_text(et, ev, tb))
    except Exception:                                    # noqa: BLE001
        pass
    prev = _S.get("prev_exc")
    (prev or sys.__excepthook__)(et, ev, tb)


def _hook_thread_exc(args):
    try:
        _error(f"error in thread {getattr(args.thread, 'name', '?')}", _exc_text(args.exc_type, args.exc_value, args.exc_traceback))
    except Exception:                                    # noqa: BLE001
        pass
    prev = _S.get("prev_thr")
    if prev is not None:
        prev(args)


def _hook_unraisable(args):
    try:
        _error("error that could not be raised", f"{args.err_msg or ''} {getattr(args.object, '__qualname__', args.object)!r}\n"
               + _exc_text(args.exc_type, args.exc_value, args.exc_traceback))
    except Exception:                                    # noqa: BLE001
        pass
    prev = _S.get("prev_unr")
    if prev is not None:
        prev(args)


def _qt_message(mode, ctx, msg):
    try:
        name = getattr(mode, "name", str(mode))
        if "Debug" not in name and "Info" not in name:
            note("qt", f"{name}: {msg}", every=2.0, key=str(msg)[:60])
            if "Critical" in name or "Fatal" in name:
                _error("Qt " + name, msg)
    except Exception:                                    # noqa: BLE001
        pass
    prev = _S.get("prev_qt")
    try:
        if prev is not None:
            prev(mode, ctx, msg)
        else:
            _tl.qt = True
            try:
                (sys.__stderr__ or sys.stderr).write(str(msg) + "\n")
            finally:
                _tl.qt = False
    except Exception:                                    # noqa: BLE001
        pass


class _LogHandler(logging.Handler):
    def emit(self, record):
        try:
            if record.name.startswith("diag"):
                return
            msg = record.getMessage()
            note("log", f"{record.levelname} {record.name}: {msg}", every=2.0, key=msg[:60])
            if record.levelno >= logging.ERROR:
                _error(f"logged error ({record.name})", msg + ("\n" + "".join(traceback.format_exception(*record.exc_info)) if record.exc_info else ""))
        except Exception:                                # noqa: BLE001
            pass


class _Tee:
    """sys.stdout / sys.stderr while recording: everything goes on to the real stream; the lines are also written down (30 a second at most)."""

    def __init__(self, orig, kind):
        self._o, self._k, self._buf, self._tokens, self._t = orig, kind, "", 30.0, time.monotonic()

    def write(self, s):
        n = self._o.write(s)
        try:
            if _S["on"] and not getattr(_tl, "qt", False) and isinstance(s, str):
                self._buf += s
                if "\n" in self._buf:
                    *done, self._buf = self._buf.split("\n")
                    for ln in done:
                        if ln.strip():
                            now = time.monotonic()
                            self._tokens = min(30.0, self._tokens + (now - self._t) * 30.0)
                            self._t = now
                            if self._tokens >= 1.0:
                                self._tokens -= 1.0
                                note(self._k, ln.rstrip()[:400])
                if len(self._buf) > 4000:
                    self._buf = self._buf[-400:]
        except Exception:                                # noqa: BLE001
            pass
        return n

    def flush(self):
        return self._o.flush()

    def __getattr__(self, name):
        return getattr(self._o, name)


# ------------------------------------------------------------------------------------------------------ jobs: every background thread
def _job_begin(kind, name, ident=None):
    rec = {"kind": kind, "name": name, "t0": time.monotonic(), "t1": None, "ident": ident, "cpu": None, "state": "running", "last_sample": 0.0, "last_where": None,
           "same": 0}
    with _lock:
        _jobs[id(rec)] = rec
    note("job", f"start  {name}")
    return rec


def _job_end(rec, why="done"):
    if rec["t1"] is not None:
        return
    rec["t1"] = time.monotonic()
    rec["state"] = why
    with _lock:
        _jobs.pop(id(rec), None)
        _job_done.append(rec)
        if len(_job_done) > 400:
            del _job_done[:100]
    wall = rec["t1"] - rec["t0"]
    cpu = f", worked {rec['cpu']:.1f} s of it (this thread alone)" if rec["cpu"] is not None else ""
    if rec.get("cpu_s") is not None:
        cpu = (f", its processes together worked {rec['cpu_s']:.0f} s ({rec['cpu_s'] / max(wall, 1e-6):.1f} cores on average, up to {rec.get('peak_n', 1)} processes, "
               f"up to {rec.get('peak_mb', 0) / 1048576.0:,.0f} MB)")
    note("job", f"{why:<6} {rec['name']}: {wall:.2f} s{cpu}")


def _job_title(obj):
    n = type(obj).__name__
    t = getattr(obj, "title", None)
    if isinstance(t, str) and t:
        n += f" ({t})"
    elif type(obj).__name__ == "QThread":
        try:
            p = obj.parent()
            if p is not None:
                n += f" of {type(p).__name__}"
        except Exception:                                # noqa: BLE001
            pass
    return n


def _wrap_run(cls_owner, name):
    """cls_owner.run is replaced by a version that notes the thread it runs on (to look at its lines of code) and the processor time it used."""
    orig = cls_owner.__dict__.get(name)
    if orig is None or getattr(orig, "_diag", False):
        return

    def run(self, *a, **k):
        rec = getattr(self, "_diag_rec", None)
        if rec is None or not _S["on"]:
            return orig(self, *a, **k)
        rec["ident"] = threading.get_ident()
        c0 = time.thread_time()
        try:
            return orig(self, *a, **k)
        finally:
            rec["cpu"] = time.thread_time() - c0
    run._diag = True
    run.__name__ = getattr(orig, "__name__", "run")
    try:
        setattr(cls_owner, name, run)
        _patches.append((cls_owner, name, orig))
    except (TypeError, AttributeError):
        pass


def _owner_with_run(cls):
    for c in cls.__mro__:
        if "run" in c.__dict__:
            return None if c.__module__ in ("PyQt6.QtCore", "builtins", "threading") else c
    return None


def _qthread_start(orig):
    def start(self, *a, **k):
        if _S["on"]:
            try:
                rec = _job_begin("qthread", _job_title(self))
                self._diag_rec = rec
                o = _owner_with_run(type(self))
                if o is not None:
                    _wrap_run(o, "run")
                self.finished.connect(lambda r=rec: _job_end(r, "done"))
            except Exception:                            # noqa: BLE001
                pass
        return orig(self, *a, **k)
    return start


def _thread_start(orig):
    def start(self):
        try:
            nm = getattr(self, "name", "") or ""
            if _S["on"] and not nm.startswith(("diag-", "ThreadPoolExecutor", "pydevd", "QueueFeederThread")):
                tgt = getattr(self, "_target", None)
                rec = _job_begin("thread", f"thread {nm}" + (f" ({getattr(tgt, '__qualname__', tgt)})" if tgt is not None else ""))
                inner = self.run

                def run(rec=rec, inner=inner):
                    rec["ident"] = threading.get_ident()
                    c0 = time.thread_time()
                    try:
                        return inner()
                    finally:
                        rec["cpu"] = time.thread_time() - c0
                        _job_end(rec, "done")
                self.run = run
        except Exception:                                # noqa: BLE001
            pass
        return orig(self)
    return start


class _Worker:
    def __init__(self, label):
        self.label, self.rec, self.c0 = label, None, 0.0

    def __enter__(self):
        self.adopted = False
        with _lock:                                       # a plain QThread that was started for this: it becomes this job (one record, not two)
            for r in _jobs.values():
                if r["kind"] == "qthread" and r["ident"] is None and r["name"].startswith("QThread"):
                    r["name"], r["ident"], self.rec, self.adopted = f"{self.label} (on its own thread)", threading.get_ident(), r, True
                    break
        if not self.adopted:
            self.rec = _job_begin("task", self.label, threading.get_ident())
        self.c0 = time.thread_time()
        return self

    def __exit__(self, et, ev, tb):
        self.rec["cpu"] = time.thread_time() - self.c0
        if not self.adopted:
            _job_end(self.rec, "failed" if et else "done")
        return False


def worker(label):
    """with diag.worker('FEA solve'): ...   inside a thread that is not a QThread subclass (a Worker moved to a thread): its start, end, processor time, and
    the lines of code it is in while it runs."""
    return _Worker(label) if _S["on"] else _NULL


def _process_start(orig):
    def start(self, *a, **k):
        if _S["on"]:
            try:
                prog, args = (a[0], list(a[1]) if len(a) > 1 and not isinstance(a[1], int) and not hasattr(a[1], "name") else []) \
                    if a and isinstance(a[0], str) else (self.program(), self.arguments())
                label = os.path.basename(str(prog)) + " " + " ".join(os.path.basename(str(x)) if os.sep in str(x) or "/" in str(x) else str(x) for x in args[:4])
                label = " ".join(label.split())[:90]     # one line: an argument can be a whole script
                rec = _job_begin("process", f"process {label.strip()}")
                self.started.connect(lambda r=rec, q=self: r.__setitem__("pid", int(q.processId())))
                self.finished.connect(lambda code, status, r=rec: (rec.__setitem__("cpu", None), note("job", f"process exit code {code}"), _job_end(r, "done")))
                self.errorOccurred.connect(lambda err, r=rec: note("error", f"process error {getattr(err, 'name', err)}: {label.strip()}"))
            except Exception:                            # noqa: BLE001
                pass
        return orig(self, *a, **k)
    return start


def _popen_init(orig):
    def init(self, *a, **k):
        if _S["on"]:
            try:
                args = a[0] if a else k.get("args", "")
                parts = args if isinstance(args, (list, tuple)) else str(args).split()
                note("job", "subprocess " + " ".join(os.path.basename(str(x)) for x in list(parts)[:4]))
            except Exception:                            # noqa: BLE001
                pass
        return orig(self, *a, **k)
    return init


def _status_message(orig):
    def show(self, text, *a, **k):
        if _S["on"]:
            try:
                note("status", text, every=1.0, key="s:" + str(text)[:40])
            except Exception:                            # noqa: BLE001
                pass
        return orig(self, text, *a, **k)
    return show


_MISSING = object()


def _patch(owner, name, make):
    """owner.name is replaced by make(original).  What is put back later is the class's own entry (a sip method is a descriptor: the value getattr gives
    for it cannot stand in its place)."""
    try:
        raw = owner.__dict__.get(name, _MISSING)
        orig = getattr(owner, name)
        setattr(owner, name, make(orig))
        _patches.append((owner, name, raw))
        return True
    except Exception:                                    # noqa: BLE001
        return False


# ------------------------------------------------------------------------------------------------------ the 3D views: drawings and navigation
def scene_info(plotter):
    """How big what a plotter shows is: actors, points, cells (looked at only when a turn / pan / zoom begins)."""
    try:
        acts = plotter.renderer.GetActors()
        n, pts, cells = 0, 0, 0
        acts.InitTraversal()
        for _ in range(min(acts.GetNumberOfItems(), 3000)):
            a = acts.GetNextActor()
            if a is None:
                break
            if not a.GetVisibility():
                continue
            n += 1
            m = a.GetMapper()
            d = m.GetInput() if m is not None and hasattr(m, "GetInput") else None
            if d is not None:
                pts += d.GetNumberOfPoints()
                cells += d.GetNumberOfCells()
        return {"actors": n, "points": pts, "cells": cells}
    except Exception:                                    # noqa: BLE001
        return {}


def _scene_text(s):
    return f"{s.get('actors', 0)} actors, {s.get('points', 0):,} points, {s.get('cells', 0):,} cells" if s else "size unknown"


def _gl_report(rw):
    """The graphics card as the window reports it, or None when the window has no OpenGL context yet: asking one that has none
    ends the program on Windows (an access violation seen in the test run of 2026-12-21), so it is asked only after a drawing."""
    try:
        if not rw.GetInitialized():
            return None
        txt = rw.ReportCapabilities()
        out = []
        for key in ("OpenGL vendor string", "OpenGL renderer string", "OpenGL version string"):
            m = re.search(re.escape(key) + r":\s*(.+)", txt)
            if m:
                out.append(m.group(1).strip())
        return " | ".join(out)
    except Exception:                                    # noqa: BLE001
        return ""


def register_plotter(plotter, label=""):
    """A 3D view announces itself (NavHook does, always); when the recording runs its drawings are timed."""
    try:
        _plotters[:] = [p for p in _plotters if p[0]() is not None]
        for p in _plotters:
            if p[0]() is plotter:
                return
        ent = [weakref.ref(plotter), label or "view", []]
        _plotters.append(ent)
        if _S["on"]:
            _observe(ent)
    except Exception:                                    # noqa: BLE001
        pass


def _observe(ent):
    pl = ent[0]()
    if pl is None or ent[2]:
        return
    try:
        rw = pl.render_window
        if rw is None:
            return
        label = ent[1]
        t = [0.0]

        def start(*_a):
            t[0] = time.perf_counter()

        def end(*_a):
            if t[0]:
                _render_done(label, time.perf_counter() - t[0])
                t[0] = 0.0
            if _gl["text"] is None:
                _gl_once(rw)
        ids = (rw.AddObserver("StartEvent", start), rw.AddObserver("EndEvent", end))
        ent[2].append((weakref.ref(rw), ids))
        if _gl["text"] is None:
            _gl_once(rw)                                 # only when the window has already drawn; otherwise after its first drawing
    except Exception:                                    # noqa: BLE001
        pass


def _gl_once(rw):
    try:
        txt = _gl_report(rw)
        if txt is None:
            return
        _gl["text"] = txt
        if txt:
            note("session", "graphics: " + txt)
    except Exception:                                    # noqa: BLE001
        pass


def _unobserve(ent):
    for rwr, ids in ent[2]:
        rw = rwr()
        if rw is not None:
            for i in ids:
                try:
                    rw.RemoveObserver(i)
                except Exception:                        # noqa: BLE001
                    pass
    ent[2].clear()


def _render_done(label, dt):
    if not _S["on"]:
        return
    with _lock:
        r = _render
        r["n"] += 1
        r["sum"] += dt
        r["max"] = max(r["max"], dt)
        r["n_int"] += 1
        r["sum_int"] += dt
        r["max_int"] = max(r["max_int"], dt)
        b = 0
        while b < 4 and dt >= _BIN_EDGES[b]:
            b += 1
        r["bins"][b] += 1
        r["t_end"], r["last"] = time.perf_counter(), dt
        cur = _cur_nav[0]
        if cur is not None:
            cur["draws"] += 1
            cur["draw_sum"] += dt
            cur["draw_max"] = max(cur["draw_max"], dt)
        if dt >= SLOW_RENDER_S:
            r["slow"] += 1
    if dt >= SLOW_RENDER_S:
        note("render", f"drawing of {label} took {dt * 1000:.0f} ms", every=1.0, key="render:" + label)


def nav_step(plotter, kind, t0):
    """One step of a turn / pan / zoom of a 3D view (t0 from tick() at the start of the step: the whole handling is timed, the pick for the point
    to zoom to and the camera arithmetic as well as the drawing).  Steps close together are one gesture, written down when it is over."""
    if not _S["on"] or not t0:
        return
    try:
        now = time.perf_counter()
        dt = now - t0
        with _lock:
            cur = _cur_nav[0]
            if cur is not None and (cur["kind"] != kind or now - cur["last"] > NAV_IDLE_S):
                _nav_close_locked()
                cur = None
            if cur is None:
                cur = _cur_nav[0] = {"kind": kind, "t_wall": time.time(), "t0": t0, "last": now, "last_start": t0, "n": 0, "sum": 0.0, "max": 0.0, "gap": 0.0,
                                     "draws": 0, "draw_sum": 0.0, "draw_max": 0.0, "scene": scene_info(plotter), "label": type(plotter).__name__}
                if _render.get("t_end", 0.0) >= t0:                  # the drawing of this very step came before the gesture was begun
                    cur["draws"], cur["draw_sum"], cur["draw_max"] = 1, _render["last"], _render["last"]
            else:
                cur["gap"] = max(cur["gap"], t0 - cur["last"])
            cur["n"] += 1
            cur["sum"] += dt
            cur["max"] = max(cur["max"], dt)
            cur["last"] = now
    except Exception:                                    # noqa: BLE001
        pass


def _nav_close_locked():
    cur, _cur_nav[0] = _cur_nav[0], None
    if cur is None or cur["n"] == 0:
        return
    span = max(cur["last"] - cur["t0"], 1e-6)
    cur["span"] = span
    cur["steps_per_s"] = cur["n"] / span if cur["n"] > 1 else 0.0
    _navs.append(cur)
    if len(_navs) > 300:
        del _navs[:60]
    avg = cur["sum"] / cur["n"]
    dav = cur["draw_sum"] / cur["draws"] if cur["draws"] else 0.0
    slow = (cur["n"] > 3 and cur["steps_per_s"] < 12.0) or cur["max"] >= 0.25
    text = (f"{cur['kind']:<6} {span:.2f} s, {cur['n']} steps" + (f" ({cur['steps_per_s']:.0f} per second)" if cur["n"] > 1 else "")
            + f", a step took {avg * 1000:.0f} ms on average and {cur['max'] * 1000:.0f} ms at most"
            + (f", a drawing {dav * 1000:.0f} ms / {cur['draw_max'] * 1000:.0f} ms" if cur["draws"] else "")
            + (f", the longest wait between steps {cur['gap'] * 1000:.0f} ms" if cur["n"] > 1 else "")
            + f"; the view holds {_scene_text(cur['scene'])}" + ("   <- SLOW" if slow else ""))
    cur["slow"] = slow
    # written outside the lock's reach of the sampler: note() takes it again, which an RLock allows
    note("nav", text)


def nav_flush():
    with _lock:
        _nav_close_locked()


# ------------------------------------------------------------------------------------------------------ the window's own pulse: stalls
# ------------------------------------------------------------------------------------------------------ looking at a stall
_STD = os.path.dirname(os.__file__).replace("\\", "/").lower()
_names = {}


def _is_own(fn):
    """True for the program's own lines of code (its files and its add-ons); False for Python's own, the libraries and generated code."""
    f = str(fn).replace("\\", "/").lower()
    return not (f.startswith("<") or f.startswith(_STD) or "site-packages" in f or "dist-packages" in f)


def _nm(fn):
    n = _names.get(fn)
    if n is None:
        parts = str(fn).replace("\\", "/").split("/")
        n = "/".join(parts[-2:]) if "site-packages" in str(fn) and len(parts) > 1 else parts[-1]
        if len(_names) > 3000:
            _names.clear()
        _names[fn] = n
    return n


def _lab(fr):
    """'file.py:123 name' of one (file, line, function)."""
    return f"{_nm(fr[0])}:{fr[1]} {fr[2]}"


def _stack(frame, depth=STACK_DEPTH):
    """The innermost `depth` lines of code of a thread as (file, line, function), innermost first."""
    out = []
    try:
        for f, ln in traceback.walk_stack(frame):
            co = f.f_code
            if os.path.basename(co.co_filename) == "diag.py":
                continue
            out.append((co.co_filename, ln, co.co_name))
            if len(out) >= depth:
                break
    except Exception:                                    # noqa: BLE001
        pass
    return out


def _steps_open(ident):
    """The labels of the timed steps (diag.timed) open on a thread, outermost first."""
    try:
        lst = _active.get(ident)
        return [t.label() for t in list(lst)] if lst else []
    except Exception:                                    # noqa: BLE001
        return []


def _psutil():
    try:
        import psutil
        return psutil
    except Exception:                                    # noqa: BLE001
        return None


def _snap(detail=False):
    """The program's own counters now: memory, disk and pipe I/O, page faults and, with `detail`, the processor time of every thread ({thread id: s})."""
    out = {}
    ps = _psutil()
    if ps is None:
        rss = rss_bytes()
        if rss:
            out["rss"] = rss
        return out
    try:
        p = ps.Process()
        mi = p.memory_info()
        out["rss"] = mi.rss
        out["pf"] = getattr(mi, "num_page_faults", None)
        try:
            io = p.io_counters()
            out.update(rb=io.read_bytes, wb=io.write_bytes, rc=io.read_count, wc=io.write_count)
        except Exception:                                # noqa: BLE001
            pass
        if detail:
            out["thr"] = {t.id: t.user_time + t.system_time for t in p.threads()}
    except Exception:                                    # noqa: BLE001
        pass
    return out


def _other_threads(skip_ident):
    out = []
    try:
        names = {t.ident: t.name for t in threading.enumerate()}
        with _lock:
            jobs = {r["ident"]: r["name"] for r in _jobs.values() if r["ident"]}
        for ident, fr in sys._current_frames().items():
            if ident == skip_ident or ident == threading.get_ident():
                continue
            nm = names.get(ident, "")
            if nm.startswith("diag-"):
                continue
            where = _short_frames(fr, 3)
            if where:
                out.append(f"  thread {jobs.get(ident) or nm or ident}: " + "  <-  ".join(where))
    except Exception:                                    # noqa: BLE001
        pass
    return out[:8]


def _begin(dog, now):
    """The first look at a stall: what to measure it against."""
    fh = _S["fh_stall"]
    try:
        pos = fh.tell() if fh is not None else None
    except Exception:                                    # noqa: BLE001
        pos = None
    return {"beat": dog.last, "t_det": now, "samples": [], "idx": {}, "lab": [], "sidx": {}, "slab": [], "t_last": 0.0, "res0": _snap(), "thr0": None, "thr_t": 0.0,
            "others": [], "t_oth": 0.0, "live_next": LIVE_AT_S, "fh_pos": pos, "tab0": _S["tab"], "lk": threading.Lock(), "done": False}


def _take(cur, frame, ident, now):
    """One look at the window thread: its lines of code and the timed steps it is in (kept as numbers into the stall's own lists)."""
    ids = []
    for fr in _stack(frame):
        i = cur["idx"].get(fr)
        if i is None:
            i = cur["idx"][fr] = len(cur["lab"])
            cur["lab"].append((fr, _is_own(fr[0])))
        ids.append(i)
    sids = []
    for s in _steps_open(ident):
        i = cur["sidx"].get(s)
        if i is None:
            i = cur["sidx"][s] = len(cur["slab"])
            cur["slab"].append(s)
        sids.append(i)
    if len(cur["samples"]) >= TRACE_MAX:
        del cur["samples"][1::2]
    cur["samples"].append((now, tuple(ids), tuple(sids)))


def _live(dog, cur, now, late):
    """A stall that is still going is written down while it lasts (a freeze that ends in End Task never writes its closing entry)."""
    n = cur["live_next"]
    cur["live_next"] = 10.0 if n < 10.0 else 30.0 if n < 30.0 else n + LIVE_EVERY_S
    where, step = "(not seen yet)", "none"
    if cur["samples"]:
        _, ids, sids = cur["samples"][-1]
        pick = next((cur["lab"][j][0] for j in ids if cur["lab"][j][1]), None) or (cur["lab"][ids[0]][0] if ids else None)
        if pick:
            where = _lab(pick)
        if sids:
            step = cur["slab"][sids[-1]]
    pct = 100.0 * (time.process_time() - dog.pcpu_last) / max(now - dog.last, 1e-6)
    note("stall", f"STILL STUCK: the window has not answered for {late:.0f} s  (tab: {_S['tab'] or 'none'})\n"
                  f"  in {where}\n  innermost timed step open: {step}\n"
                  f"  the program used {pct:.0f} % of one core since it began (100 = one core), memory {_mb(rss_bytes())}")


def _look(dog, cur, now, late):
    with cur["lk"]:
        if cur["done"]:
            return
        if late >= DETAIL_S and cur["thr0"] is None:
            cur["thr0"], cur["thr_t"] = _snap(True).get("thr") or {}, now
        if now - cur["t_last"] >= TRACE_EVERY_S:
            cur["t_last"] = now
            fr = sys._current_frames().get(dog.main_id)
            if fr is not None:
                _take(cur, fr, dog.main_id, now)
        if not cur["others"] or (late >= LONG_S and now - cur["t_oth"] >= 5.0 and len(cur["others"]) < 12):
            cur["t_oth"] = now
            cur["others"].append(_other_threads(dog.main_id))
        if late >= cur["live_next"]:
            _live(dog, cur, now, late)


# ------------------------------------------------------------------------------------------------------ reply time (latency)
# What a person feels is not only the stalls of 0.2 s and more: it is how long every click, key, hover, turn of the wheel and tab takes to be answered.
# An input that reaches the window starts a clock; the clock stops when the window is idle again (the event loop is about to wait: the handler, the
# events queued behind it and the redrawing are all done).  Meanwhile the watcher looks at the window thread every 20 ms, so that a slow answer names the
# code it was in.  Everything is kept per action (what was clicked, hovered, opened) as numbers: how many, the typical time, the slow ones, the worst.
_RANK = {"move": 0, "wheel": 1, "drag": 1, "key": 2, "click": 3, "tab": 4, "menu": 5, "command": 6}
_PHRASE = {"move": "hover over ", "drag": "drag in ", "wheel": "wheel on ", "click": "click on ", "key": "", "tab": "", "menu": "", "command": ""}
_ROOT_FNS = {"gpd_app.py main", "gpd_app.py <module>", "diag.py _idle"}
_LAT_KEEP = 400                                          # answer times kept per action (for the typical and the 95 % time)


def _lat_begin(kind, name, tab=None):
    """An input (or a command) starts waiting for its answer.  A second input before the first is answered adds to the same wait; a more specific one names it."""
    try:
        p = _pend[0]
        if p is None:
            _pend[0] = {"t": time.perf_counter(), "kind": kind, "name": name, "tab": _S["tab"] if tab is None else tab, "n": 1, "smp": [], "cpu": time.thread_time()}
        else:
            p["n"] += 1
            if _RANK[kind] > _RANK[p["kind"]]:
                p["kind"], p["name"] = kind, name
    except Exception:                                    # noqa: BLE001
        pass


def _lat_name(kind, name):
    """What the input turned out to be (a menu entry, a tab): the wait that is going on gets that name, or starts if nothing was waiting."""
    p = _pend[0]
    if p is None:
        _lat_begin(kind, name)
    elif _RANK[kind] >= _RANK[p["kind"]]:
        p["kind"], p["name"] = kind, name


def _lat_sample(p, main_id):
    """One look at the window thread for an input that is still waiting: the program's own innermost line, its functions, the library line under it, the open steps."""
    if time.perf_counter() - p["t"] < 0.02 or len(p["smp"]) >= 600:
        return
    fr = sys._current_frames().get(main_id)
    if fr is None:
        return
    st = _stack(fr)
    own = [x for x in st if _is_own(x[0])]
    line = _lab(own[0]) if own else None
    fns = tuple(sorted({f"{_nm(f)} {fn}" for f, _ln, fn in own} - _ROOT_FNS))
    lib = _lab(st[0]) if st and not _is_own(st[0][0]) else None
    p["smp"].append((line, fns, lib, tuple(_steps_open(main_id))))


def _lat_where(p):
    """Where the waiting input's time went: the innermost line, the functions it passed through, the library line, the open steps (shares of the looks)."""
    smp = [s for s in p["smp"] if s[0] is not None or s[1]]
    n = len(smp)
    if not n:
        return {"n": 0}
    c_line, c_fn, c_lib, c_step = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    for line, fns, lib, steps in smp:
        c_line[line or "(library code only)"] += 1
        for f in fns:
            if not f.endswith(" <module>"):
                c_fn[f] += 1
        if lib:
            c_lib[lib] += 1
        for s in {x.split(" (", 1)[0] for x in steps}:
            c_step[s] += 1

    def top(c, k):
        return [(a, round(100.0 * b / n)) for a, b in c.most_common(k)]
    return {"n": n, "line": top(c_line, 2), "fn": top(c_fn, 3), "lib": top(c_lib, 1), "steps": top(c_step, 2)}


def _where_text(w):
    if not w or not w.get("n"):
        return "no look of the code: it was inside one library call, or too short"
    out = []
    if w["line"]:
        out.append("in " + ", ".join(f"{a} ({b} %)" for a, b in w["line"]))
    if w["fn"]:
        out.append("through " + ", ".join(a for a, _b in w["fn"]))
    if w["lib"]:
        out.append("library line " + w["lib"][0][0])
    if w["steps"]:
        out.append("steps: " + ", ".join(f"{a} ({b} %)" for a, b in w["steps"]))
    return "; ".join(out) + f"   [{w['n']} looks]"


def _usual_key(w):
    """The function the answer was mostly in: the innermost own line's function (its line number dropped, so the same function counts as one)."""
    try:
        if w and w.get("line") and w["line"][0][0] != "(library code only)":
            return re.sub(r":\d+ ", " ", w["line"][0][0], count=1)
        if w and w.get("fn"):
            return w["fn"][0][0]
    except Exception:                                    # noqa: BLE001
        pass
    return None


def _lat_record(p, dt):
    kind = p["kind"]
    key = _PHRASE[kind] + p["name"] + (f"  [{p['tab']}]" if p["tab"] and kind in ("move", "drag", "wheel", "click", "key") else "")
    lim = LIMITS[kind]
    w = _lat_where(p) if (dt >= LAG_NOTE_S or dt > lim) and p["smp"] else None
    with _lock:
        r = _lat.get(key)
        if r is None:
            if len(_lat) > 300:
                return
            r = _lat[key] = {"kind": kind, "n": 0, "sum": 0.0, "max": 0.0, "over": 0, "excess": 0.0, "times": [], "worst": None, "usual": collections.Counter(), "cpu_worst": 0.0}
        r["n"] += 1
        r["sum"] += dt
        if len(r["times"]) < _LAT_KEEP:
            r["times"].append(dt)
        else:
            r["times"][r["n"] % _LAT_KEEP] = dt
        if dt > lim:
            r["over"] += 1
            r["excess"] += dt - lim
            u = _usual_key(w)
            if u:
                r["usual"][u] += 1
        if dt > r["max"]:
            r["max"] = dt
            r["worst"] = w
            r["cpu_worst"] = 0.0
    if dt >= LAG_NOTE_S:
        note("lag", f"{key} was answered after {dt:.2f} s" + (f" (limit {lim:g} s)" if dt > lim else "") + (f"; {_where_text(w)}" if w else ""), every=1.0, key="lag:" + key)


def _idle():
    """The window's event loop is about to wait: whatever input was waiting has been answered."""
    p = _pend[0]
    if p is None:
        return
    _pend[0] = None
    try:
        if _S["on"]:
            _lat_record(p, time.perf_counter() - p["t"])
    except Exception:                                    # noqa: BLE001
        pass


class _Action:
    """`with diag.action("name"):` times a command the program runs itself (a test, a timer, a button's handler called from code) the way an input is timed."""
    __slots__ = ("name", "kind")

    def __init__(self, name, kind="command"):
        self.name, self.kind = name, kind

    def __enter__(self):
        if _S["on"]:
            _pend[0] = None
            _lat_begin("command" if self.kind not in _RANK else self.kind, self.name, tab="")
        return self

    def __exit__(self, *_a):
        _idle()
        return False


def action(name, kind="command"):
    return _Action(name, kind)


def _pct(times, q):
    s = sorted(times)
    return s[min(len(s) - 1, int(q * len(s)))] if s else 0.0


def latency_rows():
    """The reply times as rows, most time over the limit first: {"action", "kind", "n", "typical", "p95", "max", "limit", "over", "excess", "feel", "worst", "usual"}."""
    out = []
    with _lock:
        for key, r in _lat.items():
            if not r["n"]:
                continue
            lim = LIMITS[r["kind"]]
            typ, p95 = _pct(r["times"], 0.5), _pct(r["times"], 0.95)
            feel = "smooth" if r["max"] <= lim else ("mostly smooth" if p95 <= lim else ("noticeable" if p95 <= 3 * lim else "laggy"))
            out.append({"action": key, "kind": r["kind"], "n": r["n"], "typical": typ, "p95": p95, "max": r["max"], "limit": lim, "over": r["over"], "excess": r["excess"],
                        "feel": feel, "worst": r["worst"], "usual": r["usual"].most_common(2)})
    out.sort(key=lambda x: (-x["excess"], -x["max"]))
    return out


def _ms(s):
    return f"{s * 1000:.0f} ms" if s < 1.0 else f"{s:.1f} s"


def _latency_lines():
    rows = latency_rows()
    if not rows:
        return []
    out = ["", "HOW FAST THE PROGRAM ANSWERED", "=" * 29,
           "From the moment an input reached the window to the moment the window was idle again (the handler, the events behind it and the redrawing).",
           "Limits: hover and drag 50 ms, wheel 80 ms, click and key 100 ms, opening a tab 0.5 s, a menu entry or a command 1 s.  feel: smooth = never over its limit;",
           "mostly smooth = the usual answer is within it; noticeable = up to 3 times over; laggy = more.  'over' = answers slower than the limit.", ""]
    bad = [r for r in rows if r["over"]]
    fine = [r for r in rows if not r["over"]]
    out.append(f"{'action':<54}{'times':>6}{'typical':>9}{'95 %':>9}{'worst':>9}{'over':>7}  feel")
    for r in bad[:14]:
        out.append(f"{r['action'][:53]:<54}{r['n']:>6}{_ms(r['typical']):>9}{_ms(r['p95']):>9}{_ms(r['max']):>9}{r['over']:>7}  {r['feel']}")
        if r["worst"]:
            out.append("      the slowest: " + _where_text(r["worst"]))
        if r["usual"] and (not r["worst"] or r["usual"][0][0] != _usual_key(r["worst"])):
            out.append("      most often slow in: " + ", ".join(f"{a} ({b}x)" for a, b in r["usual"]))
    if len(bad) > 14:
        out.append(f"  ... and {len(bad) - 14} more actions over their limit")
    if fine:
        fine.sort(key=lambda r: -r["max"])
        for r in fine[:8]:
            out.append(f"{r['action'][:53]:<54}{r['n']:>6}{_ms(r['typical']):>9}{_ms(r['p95']):>9}{_ms(r['max']):>9}{r['over']:>7}  {r['feel']}")
        if len(fine) > 8:
            out.append(f"{len(fine) - 8} more actions ({sum(r['n'] for r in fine[8:])} answers) were never over their limit; the slowest of them: {fine[8]['action'].strip()} {_ms(fine[8]['max'])}")
    return out


def _make_dog():
    import perf

    class Dog(perf.SlowWatch):
        """SlowWatch that hands each stall to the recording: the window thread's lines of code taken four times a second for as long as the stall lasts, the timed
        steps it was in, the processor time of the window thread and of the whole program, and a line written at once for a stall that is still going."""

        def __init__(self):
            super().__init__(threshold=STALL_S, beat_ms=50)
            self.lk = threading.Lock()
            self.cur = None
            self.pcpu_last, self.tcpu_last = time.process_time(), time.thread_time()

        def start(self):
            self.pcpu_last, self.tcpu_last = time.process_time(), time.thread_time()
            super().start()

        def watch(self):
            while self.running:
                time.sleep(0.02 if _pend[0] is not None else 0.03)
                try:
                    now = time.monotonic()
                    p = _pend[0]
                    if p is not None:
                        _lat_sample(p, self.main_id)
                    with self.lk:
                        late = now - self.last - self.beat_ms / 1000.0
                        if late <= self.threshold:
                            continue
                        cur = self.cur
                        if cur is None or cur["beat"] != self.last:
                            cur = self.cur = _begin(self, now)
                    _look(self, cur, now, late)
                except Exception:                        # noqa: BLE001
                    pass

        def beat(self):
            now = time.monotonic()
            with self.lk:
                last, self.last = self.last, now
                gap = now - last - self.beat_ms / 1000.0
                cur, self.cur = self.cur, None
            p_cpu, w_cpu = time.process_time() - self.pcpu_last, time.thread_time() - self.tcpu_last
            if gap >= self.threshold:
                try:
                    if cur is not None:
                        with cur["lk"]:
                            cur["done"] = True
                    _stall(gap, cur, last, now, self.main_id, p_cpu, w_cpu)
                except Exception:                        # noqa: BLE001
                    pass
            self.pcpu_last, self.tcpu_last = time.process_time(), time.thread_time()
            if _S["fh_ok"] and now - _S["fh_t"] > 0.5:
                _arm_fh(now)
    return Dog()


_FH_THREAD = re.compile(r"^(?:Current thread|Thread) 0x([0-9a-fA-F]+)")
_FH_FRAME = re.compile(r'^\s+File "([^"]+)", line (\d+) in (\S+)')


def _tally_dumps(text, main_id):
    """The C-level dumps (faulthandler, one every FH_TIMEOUT_S while the window does not answer) in `text`: -> (how many, Counter of the window thread's innermost
    own line, Counter of its innermost line of any kind)."""
    n, own, top = 0, collections.Counter(), collections.Counter()
    mine, got_top, got_own = False, False, False
    for ln in text.split("\n"):
        if ln.startswith("Timeout"):
            n += 1
            mine, got_top, got_own = False, False, False
            continue
        m = _FH_THREAD.match(ln)
        if m:
            try:
                mine = int(m.group(1), 16) == main_id
            except ValueError:
                mine = False
            continue
        if mine:
            f = _FH_FRAME.match(ln)
            if f:
                fr = (f.group(1), f.group(2), f.group(3))
                if not got_top:
                    top[_lab(fr)] += 1
                    got_top = True
                if not got_own and _is_own(fr[0]):
                    own[_lab(fr)] += 1
                    got_own = True
    return n, own, top


def _trigger(start_rel):
    """What was clicked / opened just before a stall began: ('click menu: Update this system', seconds before) or (None, 0)."""
    try:
        with _lock:
            for rel, _wall, kind, text in reversed(_lines):
                if rel > start_rel + 0.05:
                    continue
                if start_rel - rel > 30.0:
                    break
                if kind in ("click", "tab", "dialog", "mark"):
                    return f"{kind} " + str(text).split("\n")[0][:90], max(0.0, start_rel - rel)
    except Exception:                                    # noqa: BLE001
        pass
    return None, 0.0


def _top(counter, n):
    return sorted(counter.items(), key=lambda kv: -kv[1])[:n]


def _summarise(cur, gap, start_t, end_t):
    """The look-ups of one stall as numbers: where the window thread was, how long, in each of the program's functions and timed steps."""
    smp, lab, slab = cur["samples"], cur["lab"], cur["slab"]
    if not smp:
        return None
    n = len(smp)
    excl, inc, lib, stp = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    stl = {}                                             # step name -> Counter of its full labels (a step is named once, its detail says which one)
    bk = 10.0 if gap <= 200.0 else gap / 20.0
    buckets, cov = {}, 0.0
    for i, (t, ids, sids) in enumerate(smp):
        last = i + 1 >= n
        w = max(0.0, min((end_t if last else smp[i + 1][0]) - t, 0.5 if last else 2.0))
        cov += w
        own_line, own_fn, seen = None, None, set()
        for j in ids:
            fr, own = lab[j]
            if own:
                fn = f"{_nm(fr[0])} {fr[2]}"
                if own_line is None:
                    own_line, own_fn = _lab(fr), fn
                seen.add(fn)
        excl[own_line or "(no line of the program in the innermost %d)" % STACK_DEPTH] += w
        for fn in seen:
            if fn not in ("gpd_app.py main", "gpd_app.py <module>"):
                inc[fn] += w
        if ids and not lab[ids[0]][1]:
            lib[_lab(lab[ids[0]][0])] += w
        by_name = {}
        for k in set(sids):
            by_name.setdefault(slab[k].split(" (", 1)[0], []).append(slab[k])
        for nm, lbls in by_name.items():
            stp[nm] += w
            for lb in lbls:
                stl.setdefault(nm, collections.Counter())[lb] += w
        buckets.setdefault(int(max(0.0, t - start_t) // bk), collections.Counter())[own_fn or "(library code only)"] += w
    return {"n": n, "covered": cov, "excl": _top(excl, 8), "inc": _top(inc, 10), "lib": _top(lib, 4), "steps": _top(stp, 8), "steps_all": dict(_top(stp, 20)), "step_labels": {k: _top(c, 3) + [len(c)] for k, c in stl.items() if k in dict(_top(stp, 8))},
            "buckets": [(b * bk, (b + 1) * bk, _top(c, 3)) for b, c in sorted(buckets.items())[:20]], "bk": bk,
            "first": [_lab(lab[j][0]) for j in smp[0][1]], "last": [_lab(lab[j][0]) for j in smp[-1][1]]}


def _long_lines(S, gap):
    """The tables of a long stall."""
    def share(v):
        return f"{v:.1f} s ({100.0 * v / max(gap, 1e-6):.0f} %)"
    out = [f"  looked at {min(S['covered'], gap):.0f} of {gap:.0f} s ({S['n']} looks; the rest is the first 0.2 s and any time inside one library call that kept Python's lock)"]
    if S["steps"]:
        out.append("  the program's own timed steps that were open (a stall can be in several at once):")
        for k, v in S["steps"]:
            lb = S["step_labels"].get(k) or []
            n_lb = lb[-1] if lb and isinstance(lb[-1], int) else 1
            if n_lb <= 1:
                out.append(f"      {lb[0][0] if lb and not isinstance(lb[0], int) else k}: {share(v)}")
            else:
                top = lb[0]
                out.append(f"      {k}: {share(v)}, in {n_lb} different ones; the one open longest: {top[0][len(k):].strip(' ()') or top[0]} ({top[1]:.1f} s)")
    else:
        out.append("  no timed step of the program was open (nothing here is wired to say what it was doing beyond the lines of code)")
    out.append("  where the time went, innermost line of the program's own code (the library call it was in is under the next heading):")
    out += [f"      {k}   {share(v)}" for k, v in S["excl"]]
    if S["lib"]:
        out.append("  the library line at the top of the stack:")
        out += [f"      {k}   {share(v)}" for k, v in S["lib"]]
    out.append("  the program's functions on the stack, the whole time they were (a function that calls others counts their time too):")
    out += [f"      {k}   {share(v)}" for k, v in S["inc"]]
    if len(S["buckets"]) > 1:
        out.append(f"  what the window was doing, every {S['bk']:.0f} s:")
        for t0, t1, top in S["buckets"]:
            tot = sum(v for _k, v in top) or 1.0
            out.append(f"      {t0:.0f} - {t1:.0f} s: " + ", ".join(f"{k} {v:.1f} s" for k, v in top))
    out.append("  the lines of code when it began (innermost first):")
    out += [f"      {x}" for x in S["first"]]
    if S["last"] and S["last"] != S["first"]:
        out.append("  and at its last look:")
        out += [f"      {x}" for x in S["last"][:12]]
    return out


def _res_lines(res0, res1, thr0, thr1, main_native, gap):
    """Memory, disk and page faults during the stall (from 0.2 s into it), and the processor time of the other threads."""
    out = []
    bits = []
    if res0.get("rss") and res1.get("rss"):
        bits.append(f"memory {_mb(res0['rss'])} -> {_mb(res1['rss'])}")
    if "rb" in res0 and "rb" in res1:
        bits.append(f"disk and pipes: read {_mb(res1['rb'] - res0['rb'])} in {res1['rc'] - res0['rc']:,} calls, wrote {_mb(res1['wb'] - res0['wb'])} in {res1['wc'] - res0['wc']:,} calls")
    if res0.get("pf") is not None and res1.get("pf") is not None:
        bits.append(f"{res1['pf'] - res0['pf']:,} page faults")
    if bits:
        out.append("  " + "; ".join(bits))
    if thr0 is not None and thr1:
        names = {t.native_id: t.name for t in threading.enumerate()}
        named, lib = {}, 0.0
        for i, v in thr1.items():
            if i == main_native:
                continue
            d = v - thr0.get(i, 0.0)
            if d <= 0:
                continue
            if names.get(i):
                named[names[i]] = named.get(names[i], 0.0) + d
            else:
                lib += d
        tot = sum(named.values()) + lib
        if tot >= 0.2:
            parts = [f"{k} {v:.1f} s" for k, v in _top(named, 3) if v >= 0.05]
            if lib >= 0.05:
                parts.append(f"library threads (maths, VTK, OpenCascade) {lib:.1f} s")
            out.append("  the other threads' processor time while it lasted: " + ", ".join(parts))
    return out


def _stall(gap, cur, last, now, main_id, p_cpu, w_cpu):
    """The window thread was away for `gap` seconds (from the beat at `last` to `now`)."""
    start_t = last + 0.05
    start_rel = start_t - _S["t0"]
    S = _summarise(cur, gap, start_t, now) if cur is not None else None
    wall = max(now - last, 1e-6)
    res1 = _snap(detail=gap >= DETAIL_S) if cur is not None else {}
    lines = [f"  the window thread worked {w_cpu:.1f} s of it ({100.0 * w_cpu / wall:.0f} %); the whole program used {100.0 * p_cpu / wall:.0f} % of one core (100 = one core)"]
    if cur is not None:
        lines += _res_lines(cur["res0"], res1, cur["thr0"], res1.get("thr"), _S.get("main_native"), gap)
    trig, before = _trigger(start_rel)
    if trig:
        lines.append(f"  just before it began: {trig}  ({before:.1f} s earlier)")
    where = "(not caught: the window thread kept Python's other threads waiting)"
    if S is not None and cur is not None:
        ids0 = cur["samples"][0][1]
        if gap >= LONG_S and S["excl"]:
            where = S["excl"][0][0]                      # a long stall is named after where most of its time went, not where it began
        elif ids0:
            where = _lab(cur["lab"][ids0[0]][0])
        if gap >= LONG_S:
            lines += _long_lines(S, gap)
        else:
            picks, tprev = [], -9.0
            for t, ids, _sids in cur["samples"]:
                if not picks or (t - tprev >= 1.0 and len(picks) < 4):
                    picks.append((t - start_t, [_lab(cur["lab"][j][0]) for j in ids[:9]]))
                    tprev = t
            for i, (late, fr) in enumerate(picks):
                lines.append(f"  after {late:.1f} s, the window was in:" if i else "  at the start of the stall the window was in:")
                lines += [f"      {x}" for x in fr]
                if i >= 1 and fr == picks[i - 1][1]:
                    lines[-len(fr) - 1] = f"  after {late:.1f} s: the same lines of code"
                    del lines[-len(fr):]
            if S["steps"]:
                lines.append("  timed steps open: " + ", ".join(k for k, _v in S["steps"][:3]))
    else:
        lines.append("  (its lines of code could not be read: the window held Python's other threads back the whole time" + ("; a stall of 4 s or more has C-level dumps" if gap >= FH_TIMEOUT_S else "") + ")")
    if cur is not None and cur["others"]:
        tally = collections.Counter(x for snap in cur["others"] for x in snap)
        m = len(cur["others"])
        if gap >= LONG_S and m > 1:
            lines.append(f"  the other threads (what each was in; {m} looks):")
            lines += [f"  {x}" + (f"   [{c} of {m} looks]" if c != m else "") for x, c in _top(tally, 6)]
        elif cur["others"][0]:
            lines.append("  the other threads at that moment:")
            lines += [f"  {x}" for x in cur["others"][0]]
    if cur is not None and cur["fh_pos"] is not None and gap >= FH_TIMEOUT_S:
        try:
            p = _path(NAME_STALL)
            if os.path.getsize(p) > cur["fh_pos"]:
                with open(p, "rb") as f:
                    f.seek(cur["fh_pos"])
                    txt = f.read(3_000_000).decode("utf-8", "replace")
                n, own, top = _tally_dumps(txt, main_id)
                if n:
                    lines.append(f"  C-level dumps while it lasted: {n} (one every {FH_TIMEOUT_S:g} s, taken even when Python's lock was held); the window thread's innermost line of the program:")
                    lines += [f"      {k}: {c} of {n} dumps" for k, c in _top(own, 4)]
        except Exception:                                # noqa: BLE001
            pass
    quiet = gap > 60 and p_cpu / wall < 0.05 and w_cpu / wall < 0.05
    asleep = "   (the program used almost no processor in all that time: the computer may have been asleep, or the window was waiting on something outside the program)" if quiet else ""
    tab = _S["tab"]
    tab_note = f"; it was '{cur['tab0']}' when the stall began" if cur is not None and cur["tab0"] != tab and cur["tab0"] else ""
    clock = f"from {_clock(_S['wall0'] + start_rel)[:8]} to {_clock(_S['wall0'] + now - _S['t0'])[:8]}, " if gap >= LONG_S else ""
    with _lock:
        _stalls.append({"t": start_rel, "seconds": gap, "where": where, "text": "\n".join(lines), "tab": tab, "trigger": trig, "steps": (S or {}).get("steps_all", {}),
                        "w_cpu": w_cpu, "p_cpu": p_cpu, "wall": wall, "long": gap >= LONG_S, "clock": _clock(_S["wall0"] + start_rel)})
        if len(_stalls) > 500:
            del _stalls[:100]
    note("stall", f"the window did not answer for {gap:.2f} s  ({clock}tab: {tab or 'none'}{tab_note}){asleep}\n" + "\n".join(lines))


def _arm_fh(now):
    fh = _S["fh_stall"]
    if fh is None:
        return
    try:
        _S["fh_t"] = now
        if fh.tell() > 400_000:
            fh.seek(0)
            fh.truncate()
        faulthandler.dump_traceback_later(FH_TIMEOUT_S, repeat=True, file=fh)
    except Exception:                                    # noqa: BLE001
        _S["fh_ok"] = False


# ------------------------------------------------------------------------------------------------------ the sampler thread
_job_ids_seen = set()


def _poll_procs(jobs):
    """The processor time and memory of each process job (the renderer is one: a QProcess) and of every process it started, looked at every second so that one
    that ends in between is not lost."""
    ps = _psutil()
    if ps is None:
        return
    for rec in jobs:
        pid = rec.get("pid")
        if not pid:
            continue
        try:
            p = ps.Process(pid)
            group = [p] + p.children(recursive=True)
        except Exception:                                # noqa: BLE001
            continue
        mem, pids = 0, rec.setdefault("pids", {})
        for q in group:
            try:
                ct = q.cpu_times()
                pids[q.pid] = max(pids.get(q.pid, 0.0), ct.user + ct.system)
                mem += q.memory_info().rss
            except Exception:                            # noqa: BLE001
                pass
        rec["cpu_s"] = sum(pids.values())
        rec["peak_mb"] = max(rec.get("peak_mb", 0), mem)
        rec["peak_n"] = max(rec.get("peak_n", 0), len(group))


def _sampler():
    while _S["sampling"]:
        time.sleep(1.0)
        try:
            _tick()
        except Exception:                                # noqa: BLE001
            pass


def _tick():
    if not _S["on"]:
        return
    now = time.monotonic()
    with _lock:
        cur = _cur_nav[0]
        if cur is not None and time.perf_counter() - cur["last"] > NAV_IDLE_S:
            _nav_close_locked()
        jobs = list(_jobs.values())
    frames = None
    active = 0
    procs = [r for r in jobs if r.get("pid")]
    if procs:
        _poll_procs(procs)
    for rec in jobs:
        age = now - rec["t0"]
        active += 1
        if rec["ident"] is None or age < JOB_SAMPLE_FIRST_S:
            continue
        if now - rec["last_sample"] < JOB_SAMPLE_EVERY_S:
            continue
        rec["last_sample"] = now
        frames = frames if frames is not None else sys._current_frames()
        fr = frames.get(rec["ident"])
        if fr is None:
            continue
        where = _short_frames(fr, 5)
        if not where:
            continue
        if where == rec["last_where"]:
            rec["same"] += 1
            if rec["same"] <= 3 or rec["same"] % 6 == 0:
                note("stage", f"{rec['name']} ({age:.0f} s): still in the same place (seen {rec['same'] + 1} times, {rec['same'] * JOB_SAMPLE_EVERY_S:.0f} s): {where[0]}")
        else:
            rec["same"] = 0
            note("stage", f"{rec['name']} ({age:.0f} s): in " + "  <-  ".join(where))
        rec["last_where"] = where
    # the pulse of the program
    if now - _S["last_sample"] >= SAMPLE_EVERY_S:
        wall = now - _S["last_sample"] if _S["last_sample"] else SAMPLE_EVERY_S
        _S["last_sample"] = now
        cpu = time.process_time()
        pct = 100.0 * (cpu - _S["cpu0"]) / max(wall, 1e-6)
        _S["cpu0"] = cpu
        with _lock:
            n, s, m = _render["n_int"], _render["sum_int"], _render["max_int"]
            _render["n_int"], _render["sum_int"], _render["max_int"] = 0, 0.0, 0.0
        quiet = (n == 0 and active == 0 and pct < 15.0 and not procs)
        if quiet and now - _S["quiet_t"] < 60.0:
            return
        _S["quiet_t"] = now
        txt = (f"processor {pct:.0f} % (100 = one core), memory {_mb(rss_bytes())}, {threading.active_count()} threads, {active} job{'s' if active != 1 else ''} running"
               + (f", {n / wall:.0f} drawings per second (average {s / n * 1000:.0f} ms, longest {m * 1000:.0f} ms)" if n else ""))
        try:
            thr = _snap(True).get("thr")
            if thr:                                          # which threads the processor time went to: the window thread, or the others
                prev, _S["thr_prev"] = _S.get("thr_prev"), (now, thr)
                if prev:
                    dt, mn = max(now - prev[0], 1e-6), _S.get("main_native")
                    d_all = sum(max(0.0, v - prev[1].get(i, 0.0)) for i, v in thr.items())
                    d_main = max(0.0, thr.get(mn, 0.0) - prev[1].get(mn, 0.0))
                    txt += f", the window thread {100.0 * d_main / dt:.0f} % and the other threads {100.0 * (d_all - d_main) / dt:.0f} %"
            for rec in procs[:3]:                            # a process this program started (the renderer): its own processor use, all its processes together
                if rec.get("cpu_s") is not None:
                    prev, rec["cpu_prev"] = rec.get("cpu_prev"), (now, rec["cpu_s"])
                    if prev:
                        txt += (f"; {re.sub(chr(40) + '.*', '', rec['name'])[:44].strip()}: {100.0 * (rec['cpu_s'] - prev[1]) / max(now - prev[0], 1e-6):.0f} % of a core "
                                f"(its processes together), {rec.get('peak_mb', 0) / 1048576.0:,.0f} MB")
        except Exception:                                    # noqa: BLE001
            pass
        note("sample", txt)



# ------------------------------------------------------------------------------------------------------ the windows: tabs, dialogs, buttons, keys
def _event_filter_class():
    """-> (the filter class, hook_widget, attach_existing).  The filter sees every event of the program, so it looks at the type first and only a few types further."""
    from PyQt6.QtCore import QEvent, QObject, Qt
    from PyQt6.QtGui import QKeySequence
    from PyQt6.QtWidgets import QAbstractButton, QDialog, QMenu, QMessageBox, QStackedWidget, QTabWidget

    seen = weakref.WeakSet()
    ET = QEvent.Type
    WATCH = {ET.MouseButtonRelease, ET.KeyPress, ET.Show, ET.MouseButtonDblClick, ET.ContextMenu}
    INPUT = {ET.MouseButtonPress: "click", ET.MouseButtonDblClick: "click", ET.ContextMenu: "click", ET.MouseMove: "move", ET.Wheel: "wheel", ET.KeyPress: "key"}
    PLAIN_KEYS = {int(Qt.Key.Key_Escape), int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter), int(Qt.Key.Key_Delete), int(Qt.Key.Key_Backspace), int(Qt.Key.Key_Tab)}
    F_LO, F_HI = int(Qt.Key.Key_F1), int(Qt.Key.Key_F35)
    MODIFIER_KEYS = {int(Qt.Key.Key_Control), int(Qt.Key.Key_Alt), int(Qt.Key.Key_Shift), int(Qt.Key.Key_Meta), int(Qt.Key.Key_AltGr)}
    MODS = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier

    def outermost(tw):
        p = tw.parentWidget()
        while p is not None:
            if isinstance(p, QTabWidget):
                return False
            p = p.parentWidget()
        return True

    def tab_changed(tw, i):
        try:
            if i < 0:
                return
            w = tw.widget(i)
            cls = type(w).__name__ if w is not None else "?"
            if isinstance(tw, QTabWidget):
                nm = tw.tabText(i).replace("&", "")
                if outermost(tw):
                    _S["tab"] = nm
                    _lat_name("tab", f"opening the {nm} tab")
                note("tab", f"{nm}  ({cls})" + ("" if outermost(tw) else "   [inside a tab]"))
            else:
                note("page", f"{cls}", every=0.2, key="page:" + cls)
        except Exception:                                # noqa: BLE001
            pass

    def what(obj):
        """'ClassName in Window / tab' of what was clicked (the viewport of a view is named after the view)."""
        cls = type(obj).__name__
        try:
            par = obj.parent()
            if cls == "QWidget" and par is not None:
                cls = type(par).__name__
            win = type(obj.window()).__name__
        except Exception:                                # noqa: BLE001
            win = "?"
        return f"{cls} in {win}" + (f" / {_S['tab']}" if _S["tab"] else "")

    def action_done(act):
        try:
            nm = "menu: " + act.text().replace("&", "").split("\t")[0]
            note("click", nm)
            _lat_name("menu", nm)
        except Exception:                                # noqa: BLE001
            pass

    def input_began(t, obj, ev):
        """An input reached a widget: the clock of its answer starts (the first input of a wait names it; the cheap path is a move while one waits)."""
        if not obj.isWidgetType():                       # the window system's copy of the event (a QWindow); the widget under it names the wait
            return
        kind = INPUT[t]
        p = _pend[0]
        if p is not None and kind == "move":
            p["n"] += 1
            return
        cls = type(obj).__name__
        if cls == "QWidget":
            par = obj.parent()
            if par is not None:
                cls = type(par).__name__
        if kind == "move" and ev.buttons() != Qt.MouseButton.NoButton:
            kind = "drag"
        elif kind == "click" and isinstance(obj, QAbstractButton):
            cls = "button '" + (obj.text() or obj.toolTip() or obj.objectName() or cls).replace("&", "").strip().split("\n")[0][:40] + "'"
        elif kind == "key":
            k = int(ev.key())
            if k in MODIFIER_KEYS:
                return
            cls = "typing in " + cls if not (F_LO <= k <= F_HI or k in PLAIN_KEYS or ev.modifiers() & MODS) else "key " + QKeySequence(ev.keyCombination()).toString() + " in " + cls
        _lat_begin(kind, cls)

    def hook_widget(obj):
        """Connects a tab widget / stack / menu that is already on the screen (or one that is just being shown)."""
        if obj in seen:
            return
        if isinstance(obj, QTabWidget):
            seen.add(obj)
            obj.currentChanged.connect(lambda i, o=obj: tab_changed(o, i))
        elif isinstance(obj, QStackedWidget):
            if isinstance(obj.parent(), QTabWidget):     # the stack inside a tab widget: the tab widget says it
                return
            seen.add(obj)
            obj.currentChanged.connect(lambda i, o=obj: tab_changed(o, i))
        elif isinstance(obj, QMenu):
            seen.add(obj)
            obj.triggered.connect(action_done)

    def attach_existing(app):
        for w in app.allWidgets():
            hook_widget(w)
            if isinstance(w, QTabWidget) and outermost(w) and w.currentIndex() >= 0 and w.isVisible():
                _S["tab"] = w.tabText(w.currentIndex()).replace("&", "")
                note("tab", f"{_S['tab']}  ({type(w.currentWidget()).__name__})   [open when the recording began]")

    class Filter(QObject):
        def eventFilter(self, obj, ev):
            try:
                t = ev.type()
                if t in INPUT:
                    input_began(t, obj, ev)
                if t not in WATCH:
                    return False
                if t == ET.MouseButtonRelease:
                    if isinstance(obj, QAbstractButton) and ev.button() == Qt.MouseButton.LeftButton and obj.isEnabled() and obj.rect().contains(ev.position().toPoint()):
                        txt = (obj.text() or obj.toolTip() or obj.objectName() or type(obj).__name__).replace("&", "").strip().split("\n")[0]
                        note("click", f"button '{txt[:60]}'  in {type(obj.window()).__name__}" + (f" / {_S['tab']}" if _S["tab"] else ""), every=0.15, key="b:" + txt)
                elif t == ET.MouseButtonDblClick:
                    if ev.button() == Qt.MouseButton.LeftButton:
                        note("click", "double-click on " + what(obj), every=0.3, key="d:" + type(obj).__name__)
                elif t == ET.ContextMenu:
                    note("click", "right-click menu asked on " + what(obj), every=0.3, key="c:" + type(obj).__name__)
                elif t == ET.KeyPress:
                    if not ev.isAutoRepeat():
                        k = int(ev.key())
                        if k not in MODIFIER_KEYS and (F_LO <= k <= F_HI or k in PLAIN_KEYS or ev.modifiers() & MODS):
                            try:
                                name = QKeySequence(ev.keyCombination()).toString()
                            except Exception:            # noqa: BLE001
                                name = str(k)
                            where = type(obj.window()).__name__ if hasattr(obj, "window") else "?"
                            note("click", f"key {name}  in {where}" + (f" / {_S['tab']}" if _S["tab"] else ""), every=0.1, key="k:" + name)
                else:
                    if isinstance(obj, (QTabWidget, QStackedWidget, QMenu)):
                        hook_widget(obj)
                    elif isinstance(obj, QDialog) and obj.isWindow():
                        extra = ""
                        if isinstance(obj, QMessageBox):
                            extra = ": " + (obj.text() or "").replace("\n", " ")[:300]
                        note("dialog", f"opened {type(obj).__name__} '{obj.windowTitle()[:80]}'{extra}")
            except Exception:                            # noqa: BLE001
                pass
            return False
    return Filter, hook_widget, attach_existing


def _app_state(state):
    note("session", "the program is now " + getattr(state, "name", str(state)).replace("Application", "").lower())


# ------------------------------------------------------------------------------------------------------ the session header
def _versions():
    out = []
    try:
        import version
        import channel
        out.append(f"OpenPara {version.__version__}  ({channel.name_of_channel()} build)")
        try:
            import json
            with open(os.path.join(channel.HERE, "channel.json"), encoding="utf-8") as f:
                extra = json.load(f)
            out.append("build file: " + ", ".join(f"{k}={v}" for k, v in extra.items() if isinstance(v, (str, int, float))))
        except Exception:                                # noqa: BLE001
            pass
    except Exception:                                    # noqa: BLE001
        out.append("OpenPara (version unknown)")
    out.append(f"Python {platform.python_version()} ({platform.architecture()[0]}), {platform.platform()}")
    for mod, label in (("PyQt6.QtCore", None), ("vtk", "VTK"), ("numpy", "numpy"), ("scipy", "scipy"), ("pyvista", "pyvista"), ("OCP", "OpenCascade (OCP)"),
                       ("torch", "torch"), ("psutil", "psutil")):
        m = sys.modules.get(mod)
        if m is None:
            continue
        try:
            if mod == "PyQt6.QtCore":
                out.append(f"Qt {m.qVersion()}, PyQt6 {m.PYQT_VERSION_STR}")
            elif mod == "vtk":
                out.append(f"VTK {m.vtkVersion.GetVTKVersion()}")
            else:
                out.append(f"{label} {getattr(m, '__version__', '?')}")
        except Exception:                                # noqa: BLE001
            pass
    return out


def system_lines():
    out = _versions()
    try:
        import perf
        n = os.cpu_count() or 1
        aff = perf.current_affinity()
        import settings
        out.append(f"Cores: {n} on this computer, the program may use {aff if aff else n}  (Settings: {perf.describe(settings.get('cores'))})")
    except Exception:                                    # noqa: BLE001
        out.append(f"Cores: {os.cpu_count()}")
    tot, avail = _ram()
    if tot:
        out.append(f"Memory: {_mb(tot)} in the computer, {_mb(avail)} free now; this program holds {_mb(rss_bytes())}")
    try:
        from PyQt6.QtGui import QGuiApplication
        for i, s in enumerate(QGuiApplication.screens()):
            g = s.geometry()
            out.append(f"Screen {i + 1}: {g.width()} x {g.height()}, scale {s.devicePixelRatio():g}, {s.refreshRate():.0f} Hz")
    except Exception:                                    # noqa: BLE001
        pass
    if _gl["text"]:
        out.append("Graphics: " + _gl["text"])
    try:
        import settings
        d = settings.defaults()
        diff = [f"{k}={settings.get(k)}" for k in sorted(d) if settings.get(k) != d[k] and k != "diag_record"]
        out.append("Settings that are not the default: " + (", ".join(diff) if diff else "none"))
    except Exception:                                    # noqa: BLE001
        pass
    try:
        import addons
        act = [a for a in addons.known() if addons.is_active(a)]
        vs = []
        for a in act:
            try:
                vs.append(f"{a} {addons.info(a).get('version', '')}".strip())
            except Exception:                            # noqa: BLE001
                vs.append(a)
        out.append("Add-ons on: " + (", ".join(vs) if vs else "none"))
    except Exception:                                    # noqa: BLE001
        pass
    env = sorted(f"{k}={scrub(v, 60)}" for k, v in os.environ.items() if k.startswith("OPARA_") and k != "OPARA_USER_DIR")
    if env:
        out.append("Environment: " + ", ".join(env))
    return out


# ------------------------------------------------------------------------------------------------------ switching it on and off
def start(fh_stall=True, sampler=True):
    """Begin recording (from the window's thread, after the QApplication exists).  -> True when it is on."""
    with _lock:
        if _S["on"]:
            return True
        try:
            _open_run()
        except OSError:
            _S["fh"] = None
        _S.update(t0=time.monotonic(), wall0=time.time(), ended=None, tab="", fh_ok=bool(fh_stall), last_sample=0.0, cpu0=time.process_time(), quiet_t=0.0,
                  main_native=threading.get_native_id(), thr_prev=None)
        _lines.clear()
        _counts.clear()
        _last.clear()
        _stalls.clear()
        _errors.clear()
        _jobs.clear()
        _job_done.clear()
        _navs.clear()
        _stats.clear()
        _caches.clear()
        _lat.clear()
        _pend[0] = None
        _active.clear()
        _marks.clear()
        _cur_nav[0] = None
        _render.update(n=0, sum=0.0, max=0.0, slow=0, bins=[0, 0, 0, 0, 0], n_int=0, sum_int=0.0, max_int=0.0)
        _gl["text"] = None
        _S["on"] = True
    header = [f"# OpenPara recording, started {time.strftime('%Y-%m-%d %H:%M:%S')} (computer's clock), process {os.getpid()}"]
    header += ["# " + scrub(ln, 600) for ln in system_lines()]
    _S["header"] = header
    for ln in header:
        _raw(ln)
    note("session", "recording started")
    _install(fh_stall, sampler)
    if not _S["atexit"]:
        _S["atexit"] = True
        atexit.register(_at_exit)
    return True


def stop(why="recording turned off"):
    """End recording: the hooks go, the file gets its closing line."""
    with _lock:
        if not _S["on"]:
            return
    _nav_flush_safe()
    note("session", why)
    _uninstall()
    with _lock:
        _S["on"] = False
        _S["ended"] = time.time()
        _raw(f"# end ({why}) {time.strftime('%Y-%m-%d %H:%M:%S')}")
        fh, _S["fh"] = _S["fh"], None
        try:
            if fh is not None:
                fh.close()
        except OSError:
            pass


def _nav_flush_safe():
    try:
        nav_flush()
    except Exception:                                    # noqa: BLE001
        pass


def _at_exit():
    if _S["on"]:
        stop("the program was closed")


def _install(fh_stall, sampler):
    if _S["hooked"]:
        return
    _S["hooked"] = True
    try:
        _S["prev_exc"], sys.excepthook = sys.excepthook, _hook_exc
        _S["prev_thr"], threading.excepthook = threading.excepthook, _hook_thread_exc
        _S["prev_unr"], sys.unraisablehook = sys.unraisablehook, _hook_unraisable
        logging.getLogger().addHandler(_log_handler)
        t_out = _Tee(sys.stdout, "out") if sys.stdout is not None else None
        t_err = _Tee(sys.stderr, "err") if sys.stderr is not None else None
        if t_out is not None:
            sys.stdout = t_out
        if t_err is not None:
            sys.stderr = t_err
        _S["tee"] = (t_out, t_err)
        import subprocess
        _patch(subprocess.Popen, "__init__", _popen_init)
    except Exception:                                    # noqa: BLE001
        pass
    app = None
    try:
        from PyQt6.QtCore import QThread, QProcess, qInstallMessageHandler
        from PyQt6.QtWidgets import QApplication, QStatusBar
        _S["prev_qt"] = qInstallMessageHandler(_qt_message)
        _patch(QThread, "start", _qthread_start)
        _patch(QProcess, "start", _process_start)
        _patch(QStatusBar, "showMessage", _status_message)
        app = QApplication.instance()
    except Exception:                                    # noqa: BLE001
        app = None
    if app is not None:
        try:
            _S["app"] = app
            cls, _hook, attach = _event_filter_class()
            flt = _S["filter"] = cls(app)
            app.installEventFilter(flt)
            attach(app)
            try:
                from PyQt6.QtCore import QAbstractEventDispatcher
                disp = QAbstractEventDispatcher.instance()
                if disp is not None:
                    disp.aboutToBlock.connect(_idle)
                    _S["disp"] = disp
            except Exception:                            # noqa: BLE001
                pass
            app.applicationStateChanged.connect(_app_state)
            app.aboutToQuit.connect(_at_exit)
            for ent in _plotters:
                _observe(ent)
            dog = _S["dog"] = _make_dog()
            dog.start()
            try:
                import settings
                settings.on_change(_settings_changed)
            except Exception:                            # noqa: BLE001
                pass
        except Exception:                                # noqa: BLE001
            pass
    if fh_stall and _S["fh_ok"]:
        try:
            _S["fh_stall"] = open(_path(NAME_STALL), "w", encoding="utf-8", errors="replace")
            _arm_fh(time.monotonic())
        except OSError:
            _S["fh_ok"] = False
    if sampler:
        _S["sampling"] = True
        threading.Thread(target=_sampler, name="diag-sampler", daemon=True).start()
    _patch(threading.Thread, "start", _thread_start)             # last: the threads this module starts itself are not jobs


def _uninstall():
    _S["sampling"] = False
    try:
        faulthandler.cancel_dump_traceback_later()
    except Exception:                                    # noqa: BLE001
        pass
    fh, _S["fh_stall"] = _S["fh_stall"], None
    try:
        if fh is not None:
            fh.close()
    except OSError:
        pass
    dog, _S["dog"] = _S["dog"], None
    if dog is not None:
        try:
            dog.stop()
        except Exception:                                # noqa: BLE001
            pass
    disp, _S["disp"] = _S.get("disp"), None
    if disp is not None:
        try:
            disp.aboutToBlock.disconnect(_idle)
        except Exception:                                # noqa: BLE001
            pass
    _pend[0] = None
    app, flt = _S.get("app"), _S.get("filter")
    if app is not None and flt is not None:
        try:
            app.removeEventFilter(flt)
            app.applicationStateChanged.disconnect(_app_state)
            app.aboutToQuit.disconnect(_at_exit)
        except Exception:                                # noqa: BLE001
            pass
    _S["filter"] = None
    for ent in _plotters:
        _unobserve(ent)
    try:
        from PyQt6.QtCore import qInstallMessageHandler
        qInstallMessageHandler(_S.get("prev_qt"))
    except Exception:                                    # noqa: BLE001
        pass
    for owner, name, raw in reversed(_patches):
        try:
            if raw is _MISSING:
                delattr(owner, name)
            else:
                setattr(owner, name, raw)
        except Exception:                                # noqa: BLE001
            pass
    _patches.clear()
    try:
        if sys.excepthook is _hook_exc:
            sys.excepthook = _S.get("prev_exc") or sys.__excepthook__
        if threading.excepthook is _hook_thread_exc:
            threading.excepthook = _S.get("prev_thr") or threading.__excepthook__
        if sys.unraisablehook is _hook_unraisable:
            sys.unraisablehook = _S.get("prev_unr") or sys.__unraisablehook__
        logging.getLogger().removeHandler(_log_handler)
        t_out, t_err = _S.get("tee") or (None, None)
        if t_out is not None and sys.stdout is t_out:
            sys.stdout = t_out._o
        if t_err is not None and sys.stderr is t_err:
            sys.stderr = t_err._o
        _S["tee"] = None
    except Exception:                                    # noqa: BLE001
        pass
    _S["hooked"] = False


_log_handler = _LogHandler(level=logging.WARNING)


def _settings_changed(keys):
    try:
        if _S["on"]:
            import settings
            for k in keys:
                if k != "diag_record":
                    v = settings.get(k)
                    note("setting", f"{k} = {v}")
    except Exception:                                    # noqa: BLE001
        pass


_followed = {"on": False}


def follow_settings():
    """The window calls this once: the setting 'diag_record' (Settings > Diagnostics) starts and stops the recording from now on, and is applied now."""
    try:
        import settings
        if not _followed["on"]:
            _followed["on"] = True
            settings.on_change(_changed)
        _changed(["diag_record"])
    except Exception:                                    # noqa: BLE001
        pass


def _changed(keys):
    try:
        import settings
        if "diag_record" in keys:
            want = bool(settings.get("diag_record"))
            if want and not _S["on"]:
                start(fh_stall=os.environ.get("OPARA_DIAG_NO_FH") != "1")
            elif not want and _S["on"]:
                stop("recording turned off in Settings")
    except Exception:                                    # noqa: BLE001
        pass


# ------------------------------------------------------------------------------------------------------ what the Settings page shows
def status():
    """{'on', 'since', 'entries', 'stalls', 'errors', 'jobs', 'navs', 'file', 'bytes'} for the Settings page."""
    with _lock:
        return {"on": _S["on"], "since": _S["wall0"] if _S["on"] else None, "entries": len(_lines), "stalls": len(_stalls), "errors": len(_errors),
                "jobs": len(_jobs), "running": len(_jobs), "navs": len(_navs), "marks": len(_marks), "file": _path(NAME_RUN), "bytes": _S["size"],
                "has_previous": os.path.exists(_path(NAME_PREV))}


def clear():
    """Forget what was recorded so far (the recording itself goes on when it is on)."""
    with _lock:
        _lines.clear()
        _counts.clear()
        _stalls.clear()
        _errors.clear()
        _job_done.clear()
        _navs.clear()
        _stats.clear()
        _marks.clear()
        _render.update(n=0, sum=0.0, max=0.0, slow=0, bins=[0, 0, 0, 0, 0], n_int=0, sum_int=0.0, max_int=0.0)
        if _S["on"] and _S["fh"] is not None:
            try:
                _S["fh"].close()
            except OSError:
                pass
            try:
                _S["fh"] = open(_path(NAME_RUN), "w", encoding="utf-8", buffering=1, errors="replace")
                _S["size"] = 0
                for ln in _S.get("header") or []:
                    _raw(ln)
            except OSError:
                _S["fh"] = None
    for p in (NAME_PREV, NAME_STALL_PREV):
        try:
            os.remove(_path(p))
        except OSError:
            pass
    if _S["on"]:
        _raw(f"# {time.strftime('%Y-%m-%d %H:%M:%S')} the recording was cleared here")
        note("session", "the recording was cleared")


def mark_dialog(parent=None):
    """Asks what just happened and marks the moment."""
    try:
        from PyQt6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getText(parent, "Mark this moment", "What just happened? (you can leave this empty)")
        if ok:
            mark(text)
            return True
    except Exception:                                    # noqa: BLE001
        pass
    return False


# ------------------------------------------------------------------------------------------------------ the report
IMPORTANT = {"stall", "lag", "step", "error", "qt", "mark", "job", "tab", "dialog", "session", "setting", "nav", "stage", "log", "render", "pick", "click"}


def _fmt_dur(s):
    s = int(s)
    return f"{s // 3600} h {s % 3600 // 60} min" if s >= 3600 else f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def _standing_out():
    out = []
    with _lock:
        stalls, errors, navs, jobs_done, running = list(_stalls), list(_errors.items()), list(_navs), list(_job_done), list(_jobs.values())
        stats, render = dict(_stats), dict(_render)
        marks = list(_marks)
    now = time.monotonic()
    if stalls:
        tot = sum(s["seconds"] for s in stalls)
        mx = max(stalls, key=lambda s: s["seconds"])
        rec_len = max(now - _S["t0"], 1.0) if _S["t0"] else 0.0
        out.append(f"The window stopped answering {len(stalls)} time{'s' if len(stalls) != 1 else ''} ({tot:.1f} s in all" + (f", {100.0 * tot / rec_len:.0f} % of the recording" if rec_len else "")
                   + f"; the longest {mx['seconds']:.1f} s, starting at {_fmt_dur(mx['t'])} into the recording, in tab '{mx['tab'] or 'none'}').")
        where = collections.Counter(s["where"] for s in stalls)
        for w, c in where.most_common(5):
            sec = sum(s["seconds"] for s in stalls if s["where"] == w)
            out.append(f"    {c} x {sec:.1f} s in {w}")
        trig = {}
        for s in stalls:
            if s.get("trigger"):
                b = trig.setdefault(s["trigger"], [0, 0.0])
                b[0] += 1
                b[1] += s["seconds"]
        if trig:
            out.append("Frozen time by what was clicked or opened just before each stall began (count, seconds):")
            for k, (c, sec) in sorted(trig.items(), key=lambda kv: -kv[1][1])[:6]:
                out.append(f"    {k}: {c} x, {sec:.1f} s")
        stp = collections.Counter()
        for s in stalls:
            for k, v in (s.get("steps") or {}).items():
                stp[k] += v
        if stp:
            out.append("Frozen time by the program's own timed steps that were open (seconds; a stall can be in several steps at once, so these can add up to more than the total):")
            for k, v in stp.most_common(8):
                out.append(f"    {k}: {v:.1f} s")
        big = [s for s in stalls if s["seconds"] >= 1.0 and s.get("wall")]
        if big:
            busy = sum(1 for s in big if s["w_cpu"] / s["wall"] >= 0.8)
            idle = sum(1 for s in big if s["w_cpu"] / s["wall"] < 0.2)
            out.append(f"Of the {len(big)} stall{'s' if len(big) != 1 else ''} of 1 s or more, the window thread was computing in {busy} (80 % or more of the time on the processor), "
                       f"waiting in {idle} (under 20 %), in between in {len(big) - busy - idle}.")
    else:
        out.append("The window never stopped answering for longer than %.1f s." % STALL_S)
    if running:
        for r in running:
            out.append(f"A job is still running: {r['name']}, {now - r['t0']:.0f} s so far" + (f", where it was last seen: {r['last_where'][0]}" if r["last_where"] else "") + ".")
    if jobs_done:
        by = collections.OrderedDict()
        for r in jobs_done:
            nm = re.sub(r"\s*\(.*", "", r["name"]) if r["kind"] != "task" else r["name"]
            b = by.setdefault(nm, [0, 0.0, 0.0, 0.0, 0])
            w = r["t1"] - r["t0"]
            b[0] += 1
            b[1] += w
            b[2] = max(b[2], w)
            b[3] += (r.get("cpu_s") if r.get("cpu_s") is not None else r["cpu"]) or 0.0
            b[4] += 0 if r["state"] == "done" else 1
        out.append("Background jobs that ended (count, total, longest, processor time of the job's own thread, failed). The helper threads of a maths library "
                   "are not in that time (a process job shows all its processes together); the 'processor' lines show the whole program:")
        for nm, b in sorted(by.items(), key=lambda kv: -kv[1][1])[:12]:
            out.append(f"    {nm}: {b[0]} x, {b[1]:.1f} s, longest {b[2]:.1f} s, worked {b[3]:.1f} s" + (f", {b[4]} failed" if b[4] else ""))
    slow_nav = [n for n in navs if n.get("slow")]
    lat = latency_rows()
    if lat:
        bad = [r for r in lat if r["over"]]
        n_all = sum(r["n"] for r in lat)
        n_over = sum(r["over"] for r in lat)
        out.append(f"Answers to inputs: {n_all} answers to {len(lat)} different actions; {n_over} were slower than the limit for their kind ({len(bad)} actions); the list is in HOW FAST THE PROGRAM ANSWERED.")
        for r in bad[:4]:
            out.append(f"    {r['action'].strip()}: {r['over']} of {r['n']} over {_ms(r['limit'])}, typical {_ms(r['typical'])}, worst {_ms(r['max'])} ({r['feel']})")
    if navs:
        out.append(f"3D navigation: {len(navs)} gestures, {len(slow_nav)} slow (under 12 steps a second, or one step over 0.25 s).")
        for n in sorted(slow_nav, key=lambda n: -n["max"])[:5]:
            out.append(f"    {n['kind']} {n['span']:.1f} s, {n['n']} steps, longest step {n['max'] * 1000:.0f} ms; {_scene_text(n['scene'])}")
    if render["n"]:
        b = render["bins"]
        out.append(f"Drawings of 3D views: {render['n']}, average {render['sum'] / render['n'] * 1000:.0f} ms, longest {render['max'] * 1000:.0f} ms; "
                   f"under 16 ms: {b[0]}, 16-33: {b[1]}, 33-100: {b[2]}, 100-250: {b[3]}, over 250: {b[4]}.")
    if stats:
        out.append("Timed operations (count, total, average, longest, slow ones):")
        for nm, st in sorted(stats.items(), key=lambda kv: -kv[1][1])[:14]:
            long = f"{st[2]:.1f} s" if st[2] >= 1.0 else f"{st[2] * 1000:.0f} ms"
            tot_s = f"{st[1]:.1f} s" if st[1] >= 1.0 else f"{st[1] * 1000:.0f} ms"
            out.append(f"    {nm}: {st[0]} x, {tot_s} in all, {st[1] / st[0] * 1000:.0f} ms on average, {long} longest" + (f" ({st[4]})" if len(st) > 4 and st[4] else "") + f", {st[3]} slow")
    with _lock:
        caches = dict(_caches)
    if caches:
        out.append("Caches (hits / misses; a miss is work done again):")
        for nm, (h, m) in sorted(caches.items(), key=lambda kv: -kv[1][1])[:10]:
            out.append(f"    {nm}: {h:,} hits, {m:,} misses")
    if errors:
        out.append(f"{len(errors)} different error{'s' if len(errors) != 1 else ''}:")
        for k, e in errors[:12]:
            out.append(f"    {e[0]} x  {e[3]}: {k}")
    if marks:
        out.append(f"Marked moments: " + "; ".join(f"{_fmt_dur(t)} '{x or 'marked'}'" for t, x in marks[:10]))
    return out


def _long_freezes():
    """Every stall of LONG_S or more with its table, longest first (the same text is in the timeline at the time it ended)."""
    with _lock:
        st = [s for s in _stalls if s.get("long")]
    if not st:
        return []
    out = ["", "THE LONG FREEZES, MEASURED", "=" * 26,
           f"Every stall of {LONG_S:.0f} s or more, longest first. The numbers are measured: the window thread's lines of code were taken {1 / TRACE_EVERY_S:.0f} times a second "
           "for as long as it lasted, and the processor time is the program's own count."]
    for i, s in enumerate(sorted(st, key=lambda s: -s["seconds"])[:8], 1):
        out.append("")
        out.append(f"{i}. {s.get('clock', '')[:8]}  {s['seconds']:.1f} s  (tab '{s['tab'] or 'none'}')")
        out += str(s["text"]).split("\n")
    if len(st) > 8:
        out.append("")
        out.append(f"({len(st) - 8} shorter ones are in the timeline)")
    return out


def _around_marks(lines, before=10.0, after=3.0, cap=40):
    """For each marked moment (the first ten): what happened in the `before` seconds before it and the `after` seconds after, the newest `cap` entries of that."""
    out = []
    idx = [i for i, r in enumerate(lines) if r[2] == "mark"]
    for i in idx[:10]:
        t = lines[i][0]
        near = [r for r in lines if t - before <= r[0] <= t + after]
        left = max(0, len(near) - cap)
        out.append(f"--- the {before:.0f} s before and the {after:.0f} s after the mark at {_clock(lines[i][1])} ---")
        if left:
            out.append(f"    ({left} older entries of that time are left out here; they are in the timeline below)")
        out += [_fmt(r) for r in near[left:]]
    return out


def _previous_run():
    p = _path(NAME_PREV)
    if not os.path.exists(p):
        return []
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            raw = f.read().split("\n")
    except OSError:
        return []
    raw = [x for x in raw if x != ""]
    if not raw:
        return []
    ended = [x for x in raw[-3:] if x.startswith("# end")]
    out = ["", "THE RUN BEFORE THIS ONE", "=" * 23]
    out.append(("It ended normally: " + ended[-1][2:]) if ended else
               "It did NOT end normally: the file stops without its closing line, so the program was stopped from outside (End task, a crash, power) or the window was frozen "
               "when it was stopped. The last entries are the ones that matter.")
    head = [x for x in raw if x.startswith("# ")][:14]
    out += head
    body = [x for x in raw if not x.startswith("# ")]
    out.append(f"(last {min(len(body), 160)} of {len(body)} lines)")
    out += body[-160:]
    sp = _path(NAME_STALL_PREV)
    try:
        if os.path.exists(sp) and os.path.getsize(sp) > 0:
            with open(sp, encoding="utf-8", errors="replace") as f:
                txt = f.read()
            out += ["", "Every thread's lines of code while the window was stuck (library level, no clock times; the last ones of that run):", scrub(txt[-9000:])]
    except OSError:
        pass
    return out


def _stall_dumps():
    p = _path(NAME_STALL)
    try:
        if os.path.exists(p) and os.path.getsize(p) > 0:
            with open(p, encoding="utf-8", errors="replace") as f:
                txt = f.read()
            return ["", "WHILE THE WINDOW WAS STUCK INSIDE A LIBRARY CALL", "=" * 47,
                    "Every few seconds that the window did not answer, the C-level watch (it works even when a library call keeps Python's lock) wrote every thread's lines of "
                    "code. The tally of all of them is under each long freeze above; these are the newest ones, newest line first within each dump (no clock times):",
                    scrub(txt[-6000:])]
    except OSError:
        pass
    return []


def report_text(max_timeline=5000):
    """The whole report as one text."""
    with _lock:
        lines = list(_lines)
        on = _S["on"]
        t0 = _S["wall0"]
    _nav_flush_safe()
    now = time.time()
    out = ["OPENPARA DIAGNOSTIC REPORT", "=" * 26,
           f"Made {time.strftime('%Y-%m-%d %H:%M:%S')} (the computer's clock).  "
           + (f"Recording since {time.strftime('%H:%M:%S', time.localtime(t0))} ({_fmt_dur(now - t0)}), {len(lines)} entries." if on or lines else "Nothing is being recorded now."),
           "This file holds metadata only: times, names, durations and sizes of what the program did. No models, sketches, typed text or file contents.",
           "Lines are: clock time, seconds since the recording began, the kind of entry, then what it says.", "", "THIS COMPUTER AND PROGRAM", "=" * 25]
    out += system_lines()
    if on or lines:
        out += ["", "WHAT STANDS OUT", "=" * 15] + _standing_out()
        out += _long_freezes()
        out += _latency_lines()
        am = _around_marks(lines)
        if am:
            out += ["", "AROUND THE MOMENTS YOU MARKED", "=" * 29] + am
    out += _stall_dumps()
    out += _previous_run()
    if lines:
        keep = lines
        note_short = ""
        if len(lines) > max_timeline:
            tail = len(lines) - max_timeline // 2
            keep = [r for i, r in enumerate(lines) if i >= tail or r[2] in IMPORTANT and r[2] != "click"]
            if len(keep) > max_timeline:
                keep = keep[-max_timeline:]
            note_short = f"  (shortened: {len(keep)} of {len(lines)} entries; the newest are all there, older ones only the important kinds)"
        out += ["", "TIMELINE OF THIS RUN" + note_short, "=" * 20]
        out += [_fmt(r) for r in keep]
    return "\n".join(out) + "\n"


def default_report_name():
    return f"OpenPara diagnostics {time.strftime('%Y-%m-%d %H%M')}.txt"


def save_report(path):
    """Writes the report to `path` (UTF-8 text).  -> the path."""
    txt = report_text()
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
    return path
