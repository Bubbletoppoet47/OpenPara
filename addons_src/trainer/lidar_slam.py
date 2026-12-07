"""lidar_slam.py - the SLAM map's dots for the training frames of a LiDAR run (numpy, scipy and Pillow; the engine is in the folder slam_engine beside this file).

What the option does when it is on ("SLAM map dots" next to the calibration of the Model page):
    * every recording that has training frames is placed by the SLAM engine from ALL its pictures (not only the ones the Stride chooses: the engine needs the whole walk), and its map is kept in
      <project>/slam_maps.  The first run places each recording (minutes, several recordings at a time); the next runs read the kept maps and only look at them;
    * each TRAINING frame of the run's frozen copy gets the map's dots that are sure enough (confidence at least the cutoff, counting only looks that were not through the cube, and not a cube
      that looks like something that moved) added to its own dots.  Own dots are never moved or removed;
    * held-out (validation) frames are never touched, so the network is tested on pictures that have no map dots;
    * the project's own depth images and the Annotator are not written to: the frames of a run are copies, and a frame that gets dots is written as a new file.

With a calibration chosen, the engine sees the depth images the way the run does (the ones that are done again with the chosen calibration are done again first) and uses the calibration's lens, so
the map dots are drawn with the same lens as the own dots and the calibration is not applied twice.  Without one, each recording's own camera numbers (its meta.json) are used.
"""
import dataclasses
import hashlib
import os
import sys
import threading
import time
import types
from collections import OrderedDict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE_ENV = "OPENPARA_SLAM_ENGINE"
ENGINE_FILES = ("st_core.py", "st_dots.py", "st_run.py", "st_product.py", "st_project.py", "st_vo.py")
CUTOFF = 0.75
KEEP_OPEN = 3                                            # recordings whose maps are held in memory at once while frames are written (frames come recording by recording)


def engine_dir():
    """The folder the engine's files are in (slam_engine beside this file, or the folder OPENPARA_SLAM_ENGINE names), or "" when they are not there."""
    for d in (os.environ.get(ENGINE_ENV), os.path.join(HERE, "slam_engine")):
        if d and all(os.path.isfile(os.path.join(d, f)) for f in ENGINE_FILES):
            return d
    return ""


def engine():
    """The engine's modules (st_core, st_dots, st_run, st_product, st_project; st_vo is loaded by st_core) as one object.  The Trainer's own lidar_calib is the one the engine imports (this folder comes first)."""
    d = engine_dir()
    if not d:
        raise ValueError("The SLAM option needs the SLAM engine, and it is not beside the Trainer (the folder slam_engine).\n\nInstall the Trainer add-on again (Add-ons), or switch the SLAM option off.")
    if HERE in sys.path:
        sys.path.remove(HERE)
    sys.path.insert(0, HERE)
    if d not in sys.path:
        sys.path.append(d)
    import st_core
    import st_dots
    import st_product
    import st_project
    import st_run
    return types.SimpleNamespace(sc=st_core, dots=st_dots, run=st_run, product=st_product, project=st_project)


def lcal():
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import lidar_calib
    return lidar_calib


# =====================================================================================================================  one recording as the engine wants it
class Source:
    """The pictures of one recording of a run, in the form the engine reads (its project interface), the way the run sees them: depth images done again with the chosen calibration where the
    run does them again.  Everything is read from the files of the frames; nothing is written."""

    def __init__(self, session, rows, fingerprint, fix=None):
        self.name = session
        self.kind = "trainer"
        self.fingerprint = fingerprint
        self.fix = fix                                   # (source Calibration, target Calibration) or None
        self.rows = rows                                 # [(id, image path, depth path, time, width, height, turns)] in the recording's order
        e = engine()
        self._frames = [e.project.Frame(r[0], session, k + 1, r[3], r[4], r[5], r[6]) for k, r in enumerate(rows)]
        self.sessions = {session: self._frames}
        self.position = {r[0]: k for k, r in enumerate(rows)}
        self._paths = {r[0]: (r[1], r[2]) for r in rows}

    def frames_of(self, session):
        return self._frames

    def count(self):
        return len(self._frames)

    def read_depth(self, f):
        from PIL import Image
        with Image.open(self._paths[f.uid][1]) as im:
            stored = np.array(im).astype(np.uint16)
        if self.fix is not None:
            stored = lcal().correct_depth(stored, self.fix[0], self.fix[1], f.turns)[0]
        k = int(f.turns) % 4
        return np.ascontiguousarray(np.rot90(stored, k=k)) if k else stored

    def read_picture(self, f):
        from PIL import Image
        with Image.open(self._paths[f.uid][0]) as im:
            a = np.ascontiguousarray(np.asarray(im.convert("RGB"), np.uint8))
        k = int(f.turns) % 4
        return np.ascontiguousarray(np.rot90(a, k=k)) if k else a

    def close(self):
        pass


def _fingerprint(session, rows, lens_id, fix):
    h = hashlib.sha1()
    h.update(f"{session}|{lens_id}|{'fix' if fix else 'as'}|".encode())
    for r in rows:
        h.update(f"{r[0]},{r[6]};".encode())
    return h.hexdigest()[:14]


# =====================================================================================================================  building the maps (in other processes)
def _build_task(t):
    t0 = time.perf_counter()
    try:
        e = engine()
        src = Source(t["session"], t["rows"], t["fingerprint"], t["fix"])
        res = e.run.run_recording(src, t["session"], t["lens"], e.sc.Params(**t["params"]), t["cache"])
        return {"session": t["session"], "ok": True, "placed": int(len(res.track.index)), "lost": int(res.track.lost.sum()), "cubes": int(len(res.fmap)),
                "moving": int(res.fmap.moving().sum()), "seconds": round(time.perf_counter() - t0, 1)}
    except Exception as ex:                              # a recording that cannot be placed must not stop the others (its frames stay as recorded)
        return {"session": t["session"], "ok": False, "error": f"{type(ex).__name__}: {ex}", "seconds": round(time.perf_counter() - t0, 1)}


# =====================================================================================================================  the run's SLAM state
class SlamDots:
    """What a run needs to put map dots on its training frames: built by prepare(), used by add() (from many threads), described by report()."""

    def __init__(self, cache_root, cutoff=CUTOFF):
        self.cache_root = cache_root
        self.cutoff = float(cutoff)
        self.sources = {}                                # session -> (Source, lens)
        self.status = {}                                 # session -> {"maps": "kept" | "made" | "failed" | "no lens", "why": ...}
        self.stats = {}                                  # session -> counts of the frames written
        self.lock = threading.Lock()
        self._open = OrderedDict()
        self.params = None
        self.e = None
        self.seconds = 0.0

    # ---- before the frames are written
    def _load(self, session):
        src, lens = self.sources[session]
        return self.e.product.open_recording(src, session, lens, self.params, self.cache_root, build=False)

    def _recording(self, session):
        with self.lock:
            rec = self._open.get(session)
            if rec is not None:
                self._open.move_to_end(session)
                return rec
            if session not in self.sources or self.status.get(session, {}).get("maps") not in ("kept", "made"):
                return None
            rec = self._load(session)
            if rec is None:
                self.status[session] = {"maps": "failed", "why": "the kept map could not be read"}
                return None
            rec.fmap.tree()                              # built once here, not by several threads at once
            self._open[session] = rec
            while len(self._open) > KEEP_OPEN:
                self._open.popitem(last=False)
            return rec

    # ---- one frame
    def add(self, f, dest):
        """Adds the map's sure dots to the depth image `dest` (the frame's file in the run's copy, as the run has it: already done again with the calibration where it was).  A new file is
        written over `dest` (which may be a link to the project's own depth image: the link is replaced, never written through).  -> True when dots were added."""
        st = self.stats.setdefault(f.session, {"frames": 0, "changed": 0, "own_dots": 0, "added_dots": 0, "left_plain": 0, "errors": 0})
        try:
            rec = self._recording(f.session)
            with self.lock:
                st["frames"] += 1
            if rec is None:
                with self.lock:
                    st["left_plain"] += 1
                return False
            from PIL import Image
            with Image.open(dest) as im:
                stored = np.array(im).astype(np.uint16)
            k = int(f.turns) % 4
            depth = np.ascontiguousarray(np.rot90(stored, k=k)) if k else stored
            pos = self.sources[f.session][0].position[f.id]
            out, d = self.e.product.depth_for_picture(rec, pos, self.cutoff, "add", True, depth=depth)
            n_own, n_new = int((depth > 0).sum()), int((out > 0).sum())
            with self.lock:
                st["own_dots"] += n_own
                if d.note:
                    st["left_plain"] += 1
            if n_new <= n_own:
                return False
            back = np.ascontiguousarray(np.rot90(out, k=-k)) if k else out
            tmp = dest + ".slam"
            Image.fromarray(back.astype(np.uint16)).save(tmp, format="PNG", compress_level=3)
            os.replace(tmp, dest)
            with self.lock:
                st["changed"] += 1
                st["added_dots"] += n_new - n_own
            return True
        except Exception:                                # a frame that cannot be read or written stays as it is
            with self.lock:
                st["errors"] += 1
            return False

    def report(self):
        """Plain numbers for frames.json: what was done, per recording."""
        rec = {}
        for s in sorted(set(self.status) | set(self.stats)):
            r = dict(self.status.get(s, {}))
            r.update(self.stats.get(s, {}))
            rec[s] = r
        return {"mode": "add", "cutoff": self.cutoff, "only_never_seen_through": True, "engine": getattr(self.e.sc, "ENGINE", None) if self.e else None,
                "changed": sum(r.get("changed", 0) for r in rec.values()), "added_dots": sum(r.get("added_dots", 0) for r in rec.values()),
                "recordings": rec, "prepare_seconds": round(self.seconds, 1),
                "limits": ["Own dots are kept exactly; only dots are added.", "Held-out frames are left as recorded.",
                           "The map has no IMU or loop closure, so a long recording can drift a little.",
                           "Things that moved are left out only where the map saw them leave."]}


def _lens_and_fix(plan, session, src_data):
    """-> (lens, fix, why): the lens the engine uses for a recording and (source, target) calibrations when its depth images are done again, or (None, None, why)."""
    lc = lcal()
    cal = plan.get("calibration")
    if cal and cal.get("target") is not None:
        s = (cal.get("sessions") or {}).get(session)
        if s and s.get("action") == "fix" and s.get("source") is not None:
            return cal["target"].lens, (s["source"], cal["target"]), ""
        if s and s.get("action") == "same":
            return cal["target"].lens, None, ""
    source, why = lc.from_meta(lc.read_meta(src_data, session))
    if source is None:
        return None, None, "no lens: the recording does not say which camera it was made with (choose a calibration on the Model page)"
    return source.lens, None, ""


def prepare(tp, plan, progress=None, stop=None, cache_root=None, engine_params=None):
    """Makes the SLAM maps of the recordings that have training frames in `plan` (or finds them kept in <project>/slam_maps) and -> a SlamDots ready for add().
    progress(done, total) counts recordings.  A recording that cannot be placed is reported and its frames stay as recorded."""
    e = engine()
    t0 = time.perf_counter()
    prm = plan["params"]
    sd = SlamDots(cache_root or os.path.join(tp.root, "slam_maps"), prm.get("slam_cutoff", CUTOFF))
    sd.e = e
    sd.params = e.sc.Params(**(engine_params or {})).checked()
    src_data = tp.lidar_data_project()
    images = ((getattr(src_data, "manifest", None) or {}).get("images")) or {}
    train_sessions = sorted({f.session for f in plan["frames"] if plan["assign"].get(f.id) == "train"})
    by = {}
    for f in plan["frames"]:
        if f.session in train_sessions:
            by.setdefault(f.session, []).append(f)
    tasks = []
    for s in train_sessions:
        frames = sorted(by[s], key=lambda f: (f.index, f.id))
        rows = []
        for k, f in enumerate(frames):
            t = images.get(f.id, {}).get("time_unix") if isinstance(images, dict) else None
            rows.append((f.id, f.image, f.depth, float(t) if t else k / 8.0, int(f.width), int(f.height), int(f.turns)))
        lens, fix, why = _lens_and_fix(plan, s, src_data)
        if lens is None or len(rows) < 3:
            sd.status[s] = {"maps": "no lens" if lens is None else "too short", "why": why or "fewer than three pictures"}
            continue
        fp = _fingerprint(s, rows, e.sc.lens_id(lens), fix)
        src = Source(s, rows, fp, fix)
        sd.sources[s] = (src, lens)
        if e.product.open_recording(src, s, lens, sd.params, sd.cache_root, build=False) is not None:
            sd.status[s] = {"maps": "kept"}
        else:
            tasks.append({"session": s, "rows": rows, "fingerprint": fp, "fix": fix, "lens": lens, "params": dataclasses.asdict(sd.params),
                          "cache": sd.cache_root})
    total = len(train_sessions)
    if progress:
        progress(total - len(tasks), total)
    if tasks:
        tasks.sort(key=lambda t: -len(t["rows"]))
        cores = int(prm.get("cores") or 0)
        jobs = min(cores, len(tasks)) if cores > 0 else 0
        base = total - len(tasks)
        res = e.product.run_pool(_build_task, tasks, jobs, (lambda a, b, text: progress(base + a, total)) if progress else None, stop)
        for t, r in zip(tasks, res):
            s = t["session"]
            if r and r.get("ok") and e.product.open_recording(sd.sources[s][0], s, sd.sources[s][1], sd.params, sd.cache_root, build=False) is not None:
                sd.status[s] = {"maps": "made", "placed": r["placed"], "lost": r["lost"], "cubes": r["cubes"], "moving_cubes": r["moving"], "seconds": r["seconds"]}
            else:
                sd.status[s] = {"maps": "failed", "why": (r or {}).get("error", "not finished")}
    sd.seconds = time.perf_counter() - t0
    return sd


def plan_text(plan):
    """The lines about the SLAM option for the Model page's summary of what a run would use."""
    prm = plan.get("params") or {}
    if prm.get("slam") != "add":
        return []
    sessions = {f.session for f in plan["frames"] if plan["assign"].get(f.id) == "train"}
    n = sum(1 for f in plan["frames"] if plan["assign"].get(f.id) == "train")
    return [f"SLAM map dots: the {n:,} training frames of {len(sessions)} recording{'s' if len(sessions) != 1 else ''} get the sure, still dots of their SLAM map (confidence at least "
            f"{float(prm.get('slam_cutoff', CUTOFF)):.2f}) added to their own dots; held-out frames stay as recorded. The first run places each recording (minutes); the maps are kept and "
            "read from then on."]
