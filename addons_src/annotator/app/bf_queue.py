"""
bf_queue.py - the Backfill tab's saved queue: which raw recordings are waiting to be backfilled, what was found for each, and the few things
the tab remembers (whether to look for the settings by itself, whether to keep the LiDAR points, the rig's settings from the last recording).

It is a small file on this computer (<user folder>/Annotator/backfill_queue.json), not a part of any project, so the list is still there next
time and for every project.  A recording leaves the queue when it has been exported; the recording's own folder is never changed or moved.

No Qt in here (so it can be tested without a window), and nothing here reads a whole recording: a recording is looked at only through its
small files (meta.json, frames.csv, one picture).  Reading the LiDAR packets is the job of bf_session, in the tab's own threads.
"""
import json
import os
import time

import cv2
import numpy as np

import bf_engine as eng
import bf_format as fmt

VERSION = 1
FILE_NAME = "backfill_queue.json"

# What the settings of one recording are called in the queue
WAITING = "waiting"      # not looked at yet (the finder was off when it was added, or the program was closed first)
FINDING = "finding"      # the finder is working on it right now (never saved: after a restart it is "waiting" again)
FOUND = "found"          # the finder has run; what it set and what it kept is in item["found"]
FAILED = "failed"        # the finder could not run, or the recording could not be read (item["why"] says which)
STATES = (WAITING, FINDING, FOUND, FAILED)

# The settings that belong to the rig and carry from one recording to the next: the camera's delay and how the IMU is mounted.  The turning
# point and the speed belong to how the rig was held and moved in one recording, so they start at nothing for each new one.
RIG_FIELDS = ("delay", "axes", "invert", "source")

DEFAULT_OPTIONS = {"auto_find": True, "keep_lidar": False, "colour": "distance", "mode": "backfilled", "speed": 1.0, "reach_m": 2.0, "band_m": 0.5,
                   "last_dir": ""}
CLOCKS = ("auto", "sensor", "arrival")


# ---------------------------------------------------------------------------------------------------------------------------
# Looking at a folder without reading the whole recording
# ---------------------------------------------------------------------------------------------------------------------------

def is_recording(folder):
    """True for a raw recording the Pi recorder wrote: meta.json, frames.csv and udp.bin side by side."""
    try:
        return os.path.isdir(folder) and all(os.path.isfile(os.path.join(folder, n)) for n in (fmt.META_FILE, fmt.FRAMES_CSV, fmt.UDP_FILE))
    except (OSError, TypeError, ValueError):
        return False


def find_recordings(root, depth=3):
    """The recordings at `root`: the folder itself when it is one, otherwise the ones inside it (up to `depth` folders down, oldest name
    first).  A recording's own subfolders are not searched.  Returns absolute paths."""
    root = os.path.abspath(root)
    if is_recording(root):
        return [root]
    out = []

    def walk(folder, left):
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return
        for n in names:
            p = os.path.join(folder, n)
            if not os.path.isdir(p):
                continue
            if is_recording(p):
                out.append(p)
            elif left > 1:
                walk(p, left - 1)
    if os.path.isdir(root):
        walk(root, depth)
    return out


def peek_recording(folder):
    """What the queue shows about a recording, from its small files only: {name, pictures, seconds, size}; None when it cannot be read."""
    try:
        rows = fmt.read_frames_csv(os.path.join(folder, fmt.FRAMES_CSV))
        meta = fmt.read_meta(folder)
        size = [int(meta["image_size"][0]), int(meta["image_size"][1])]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None
    if not rows:
        return None
    return dict(name=os.path.basename(os.path.normpath(folder)), pictures=len(rows),
                seconds=float(rows[-1][1] - rows[0][1]) if len(rows) > 1 else 0.0, size=size)


def thumbnail(folder, width=96):
    """A small BGR picture from the middle of a recording (None when there is none to read): what the queue shows beside its name."""
    try:
        rows = fmt.read_frames_csv(os.path.join(folder, fmt.FRAMES_CSV))
        for r in (rows[len(rows) // 2], rows[0]) if rows else ():
            img = cv2.imread(os.path.join(folder, r[2]), cv2.IMREAD_COLOR)
            if img is not None and img.size:
                h = max(1, int(round(img.shape[0] * width / img.shape[1])))
                return cv2.resize(img, (width, h), interpolation=cv2.INTER_AREA)
    except (OSError, ValueError, IndexError):
        pass
    return None


# ---------------------------------------------------------------------------------------------------------------------------
# Settings <-> plain data (for the file)
# ---------------------------------------------------------------------------------------------------------------------------

def params_to_dict(p):
    """The settings as numbers and words only, so they can be written to the queue file."""
    return dict(back=float(p.back), fwd=float(p.fwd), delay=float(p.delay), source=str(p.source),
                axes=np.asarray(p.axes, float).reshape(3, 3).tolist(), invert=bool(p.invert), pivot_back=float(p.pivot_back),
                velocity=[float(v) for v in p.velocity], rmin=float(p.rmin), rmax=float(p.rmax), occlusion=bool(p.occlusion),
                debias=bool(p.debias))


def params_from_dict(d, base=None):
    """Settings from what params_to_dict wrote.  A missing or broken field keeps the value in `base` (or the default): a hand-edited or
    older file never stops the tab from opening."""
    p = base or eng.Params()
    if not isinstance(d, dict):
        return p
    kw = {}
    for k in ("back", "fwd", "delay", "pivot_back", "rmin", "rmax"):
        try:
            v = float(d[k])
            if np.isfinite(v):
                kw[k] = v
        except (KeyError, TypeError, ValueError):
            pass
    if d.get("source") in ("quat", "gyro"):
        kw["source"] = d["source"]
    for k in ("invert", "occlusion", "debias"):
        if isinstance(d.get(k), bool):
            kw[k] = d[k]
    try:
        a = np.array(d["axes"], float).reshape(3, 3)
        if np.all(np.isfinite(a)):
            kw["axes"] = a
    except (KeyError, TypeError, ValueError):
        pass
    try:
        v = tuple(float(x) for x in d["velocity"])
        if len(v) == 3 and all(np.isfinite(v)):
            kw["velocity"] = v
    except (KeyError, TypeError, ValueError):
        pass
    return p.with_(**kw)


def _key(path):
    return os.path.normcase(os.path.abspath(path))


def _num(v, default, kind=float):
    """A number from the file: the value when it is one, otherwise `default` (a hand-edited file never stops the queue from opening)."""
    try:
        if isinstance(v, bool):
            return default
        v = kind(v)
        return v if v == v and abs(v) != float("inf") else default
    except (TypeError, ValueError, OverflowError):
        return default


def _size(v):
    try:
        w, h = (int(x) for x in v)
        return [w, h]
    except (TypeError, ValueError):
        return [0, 0]


# ---------------------------------------------------------------------------------------------------------------------------
# The queue
# ---------------------------------------------------------------------------------------------------------------------------

class Queue:
    """The list of recordings waiting, kept in a file.  Used from the window's own thread only (threads hand their results over with
    the window's post()), so there is no locking in here."""

    def __init__(self, path):
        self.path = path
        self.items = []
        self.rig = {}
        self.options = dict(DEFAULT_OPTIONS)
        self.problem = ""                # what is wrong with the file, said once by the tab (empty: nothing)
        self.load()

    # ---- the file
    def load(self):
        self.items, self.rig, self.options, self.problem = [], {}, dict(DEFAULT_OPTIONS), ""
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                raise ValueError("not a queue file")
        except (OSError, ValueError) as e:
            self.problem = f"The saved queue could not be read ({e}). It was set aside as {os.path.basename(self.path)}.bad and the queue starts empty."
            try:
                os.replace(self.path, self.path + ".bad")
            except OSError:
                pass
            return
        seen = set()
        for it in d.get("items", []) if isinstance(d.get("items"), list) else []:
            if not isinstance(it, dict) or not isinstance(it.get("path"), str) or _key(it["path"]) in seen:
                continue
            seen.add(_key(it["path"]))
            st = it.get("state") if it.get("state") in STATES else WAITING
            self.items.append(dict(path=it["path"], name=str(it.get("name") or os.path.basename(os.path.normpath(it["path"]))),
                                   added=_num(it.get("added"), 0.0), pictures=_num(it.get("pictures"), 0, int), seconds=_num(it.get("seconds"), 0.0),
                                   size=_size(it.get("size")), state=WAITING if st == FINDING else st,
                                   settings=it.get("settings") if isinstance(it.get("settings"), dict) else None,
                                   found=it.get("found") if isinstance(it.get("found"), dict) else None, why=str(it.get("why") or ""),
                                   clock=it.get("clock") if it.get("clock") in CLOCKS else "auto"))
        if isinstance(d.get("rig"), dict):
            self.rig = {k: d["rig"][k] for k in RIG_FIELDS if k in d["rig"]}
        if isinstance(d.get("options"), dict):
            for k, default in DEFAULT_OPTIONS.items():
                v = d["options"].get(k)
                if isinstance(v, type(default)) or (isinstance(default, float) and isinstance(v, int) and not isinstance(v, bool)):
                    self.options[k] = type(default)(v)

    def save(self):
        """Written whole, to a side file first, so a power cut cannot leave half a queue.  Best effort: a queue that cannot be saved is
        still right in memory."""
        d = dict(version=VERSION, items=self.items, rig=self.rig, options=self.options)
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=1)
            os.replace(tmp, self.path)
            return True
        except OSError:
            return False

    # ---- the list
    def paths(self):
        return [it["path"] for it in self.items]

    def get(self, path):
        k = _key(path)
        return next((it for it in self.items if _key(it["path"]) == k), None)

    def index(self, path):
        k = _key(path)
        return next((i for i, it in enumerate(self.items) if _key(it["path"]) == k), -1)

    def add(self, folders):
        """Puts recordings in the queue (each a recording, or a folder with recordings in it).  Returns {added: [paths], already: [paths],
        not_recordings: [what was given]}; one that is already in the queue is not added twice."""
        added, already, bad = [], [], []
        for f in folders:
            found = find_recordings(f)
            if not found:
                bad.append(f)
                continue
            for p in found:
                if p in added or p in already:
                    continue
                if self.get(p) is not None:
                    already.append(p)
                    continue
                info = peek_recording(p)
                if info is None:
                    bad.append(p)
                    continue
                self.items.append(dict(path=p, name=info["name"], added=time.time(), pictures=info["pictures"], seconds=info["seconds"],
                                       size=info["size"], state=WAITING, settings=None, found=None, why="", clock="auto"))
                added.append(p)
        if added:
            self.save()
        return dict(added=added, already=already, not_recordings=bad)

    def remove(self, path):
        i = self.index(path)
        if i < 0:
            return False
        del self.items[i]
        self.save()
        return True

    # ---- what is known about one recording
    def set_state(self, path, state, why=""):
        it = self.get(path)
        if it is not None:
            it["state"], it["why"] = state, why
            if state != FINDING:
                self.save()
        return it

    def set_found(self, path, params, result=None):
        """The finder is done: its settings and what it said about each step (a Result from bf_auto, or None for settings from elsewhere)."""
        it = self.get(path)
        if it is None:
            return None
        it["settings"] = params_to_dict(params)
        it["state"], it["why"] = FOUND, ""
        it["found"] = None if result is None else dict(
            when=time.time(), lines=list(result.lines()), seconds=float(getattr(result, "seconds", 0.0)),
            steps=[dict(name=s.name, status=s.status, sure=s.sure) for s in result.steps])
        self.remember_rig(params, save=False)
        self.save()
        return it

    def set_clock(self, path, mode):
        it = self.get(path)
        if it is not None and mode in CLOCKS and it["clock"] != mode:
            it["clock"] = mode
            self.save()
        return it

    def params_for(self, path):
        """The settings to use for a recording: its own when it has some, otherwise the rig's from the last recording that had any, otherwise
        the defaults."""
        it = self.get(path)
        if it is not None and it.get("settings"):
            return params_from_dict(it["settings"])
        return params_from_dict(self.rig)

    def remember_rig(self, params, save=True):
        d = params_to_dict(params)
        self.rig = {k: d[k] for k in RIG_FIELDS}
        if save:
            self.save()

    def set_option(self, name, value):
        if name in DEFAULT_OPTIONS and self.options.get(name) != value:
            self.options[name] = value
            self.save()

    def counts(self):
        """How many recordings are in each state: {waiting, finding, found, failed}."""
        c = {s: 0 for s in STATES}
        for it in self.items:
            c[it["state"]] = c.get(it["state"], 0) + 1
        return c

    def kinds_found(self, path):
        """Which settings the finder set for a recording, in words: ['camera delay', 'IMU axes', ...] (what it changed, not what it kept)."""
        it = self.get(path)
        names = {"delay": "camera delay", "axes": "IMU axes", "pivot": "turning point", "speed": "speed"}
        if it is None or not it.get("found"):
            return []
        return [names[s["name"]] for s in it["found"].get("steps", []) if s.get("status") == "set" and s.get("name") in names]
