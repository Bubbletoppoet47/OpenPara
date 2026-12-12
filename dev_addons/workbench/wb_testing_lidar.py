"""wb_testing_lidar.py - what Model testing needs to try a LiDAR network (.oplm) on a recorded session.  No Qt (numpy and Pillow; the Trainer add-on's own modules for the numbers).

A LiDAR network looks at a whole picture and answers how far every part of it is: a depth map, the "heat map".  PyTorch runs it, and the Python of the window may not have PyTorch,
so the training Python runs it (the Trainer's lidar_predict.py, one program for the whole session; run_maps).  The maps are kept in a folder (MapRun), so that the tolerance, the part of
the box and the views change without running the network again.  Two tests are made from the maps:

    dot test   the map at every LiDAR dot of every picture, against the dot (DotTest).  The network never sees the LiDAR, so every dot of a session it was not trained on is a fair answer.
               Error of a dot = |map - LiDAR| / LiDAR, both held between 0.3 m and the maximum range, as everywhere in the LiDAR work (lidar_data.score_dots).  A dot is good when its
               error is at most the tolerance, which the person sets and can change afterwards: the dots are kept, not the verdict.
    box test   a detector finds the boxes, and the network's distance for a box is the median of its map over the middle part of the box (half of its width and height unless the
               person says otherwise: lidar_eval.answer_from_map).  MapOnBoxes gives the Analyse tab's run those distances, so the run is judged as every other model is.

A network that says "insufficient LiDAR support" where it cannot tell (lidar_data.SUPPORT_NAME) gives, next to each map, the chance that each cell has support (lidar_predict.py writes
<number>_support.npy).  The MapRun blanks the cells below the network's threshold (NaN), and everything here already treats a NaN as "the map says nothing": a dot in a blank cell is not
answered (it is not an error, and it is counted: DotTest.unanswered_total), and a box whose middle is all blank has no distance (box_answer gives None).
"""
import json
import os
import shutil
import subprocess
import threading
from collections import OrderedDict

import numpy as np

MIDDLE = 0.5                           # the middle half of a box (half its width, half its height) is what the network is asked
MIN_DOTS = 20                          # a picture with fewer dots than this is not listed among the worst
SESSION_NOTE = "Test on a recording the network was not trained on: the dots of a recording it trained on are answers it has seen."


class Stopped(RuntimeError):
    """The person stopped the run (the message is empty: the Analyse tab shows a message only when there is one)."""

    def __init__(self):
        super().__init__("")


def _t():
    """(lidar_data, lidar_view, lidar_eval, trainer_core): the Trainer add-on's modules."""
    import lidar_data as ld
    import lidar_eval as le
    import lidar_view as lv
    import trainer_core as tc
    return ld, lv, le, tc


# ------------------------------------------------------------------------------------------------------------------ running the network
def _kill(proc):
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=20)
        else:
            import signal
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except (OSError, subprocess.SubprocessError):
        proc.kill()


class MapRun:
    """The maps of one network on one session: <folder>/<frame number>.npy, float32 metres at the network's own size.  Read one at a time (the last few stay in memory)."""
    KEEP = 6

    def __init__(self, folder, session, range_m, paths, model_path="", python="", label="", supports=None, threshold=None):
        self.folder, self.range_m, self.label = folder, float(range_m), label
        self.paths = dict(paths)                                       # frame index -> .npy file
        self.supports = dict(supports or {})                           # frame index -> _support.npy file (the chance of LiDAR support), for a network that says where it cannot tell
        self.threshold = 0.5 if threshold is None else float(threshold)
        self.session_folder = os.path.abspath(session.folder)
        self.model_path, self.python = model_path, python
        self.pictures = {os.path.normcase(os.path.abspath(fr.image)): fr.index for fr in session.frames}
        self._cache, self._lock = OrderedDict(), threading.Lock()

    def __len__(self):
        return len(self.paths)

    def has(self, index):
        return index in self.paths

    def get(self, index):
        """The map of frame `index` (h, w) float32 (NaN where the network says "insufficient LiDAR support"), or None when the network gave none for it."""
        path = self.paths.get(index)
        if not path:
            return None
        with self._lock:
            hit = self._cache.get(index)
            if hit is not None:
                self._cache.move_to_end(index)
                return hit
        try:
            m = np.load(path).astype(np.float32)
            sp = self.supports.get(index)
            if sp:
                m = np.where(np.load(sp).astype(np.float32) >= self.threshold, m, np.float32(np.nan)).astype(np.float32)
        except (OSError, ValueError):
            return None
        with self._lock:
            self._cache[index] = m
            while len(self._cache) > self.KEEP:
                self._cache.popitem(last=False)
        return m

    def map_for_picture(self, path):
        i = self.pictures.get(os.path.normcase(os.path.abspath(path)))
        return None if i is None else self.get(i)

    def drop(self):
        with self._lock:
            self._cache.clear()
        shutil.rmtree(self.folder, ignore_errors=True)


def run_maps(python, model_path, session, out_dir, progress=None, stop=None, script=None, label=""):
    """Runs the network (the training Python, the Trainer's lidar_predict.py) on every picture of `session`.  -> (MapRun, [what went wrong for single pictures]).
    progress(done, total) after each picture; stop() -> True ends it (Stopped).  Raises RuntimeError with a sentence when PyTorch is missing, the network file cannot be used or the program
    gives nothing."""
    _ld, _lv, _le, tc = _t()
    script = script or tc.LIDAR_PREDICT_SCRIPT
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir, exist_ok=True)
    listing = os.path.join(out_dir, "pictures.txt")
    with open(listing, "w", encoding="utf-8") as f:
        for fr in session.frames:
            f.write(fr.image + "\n")
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {"start_new_session": True}
    try:
        proc = subprocess.Popen([python, "-u", script, model_path, out_dir, "@" + listing], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                env=tc.child_env(python, {"PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}), **kw)
    except OSError as e:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise RuntimeError(f"The Python that runs the network could not be started ({python}): {e}") from e
    finished, killed = threading.Event(), threading.Event()

    def watch():
        while not finished.wait(0.2):
            if stop is not None and stop():
                killed.set()
                _kill(proc)
                return
    threading.Thread(target=watch, daemon=True).start()
    paths, supports, threshold, errors, range_m, last, total = {}, {}, None, [], None, "", len(session.frames)
    try:
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            d = None
            if line.startswith("{"):
                try:
                    d = json.loads(line)
                except ValueError:
                    d = None
            if d is None:
                last = line
                continue
            if d.get("error"):
                errors.append(str(d["error"]))
            elif d.get("map"):
                try:
                    paths[int(os.path.splitext(os.path.basename(d["map"]))[0])] = d["map"]
                except ValueError:
                    continue
                if d.get("support"):
                    supports[int(os.path.splitext(os.path.basename(d["map"]))[0])] = d["support"]
                    threshold = d.get("threshold", threshold)
                range_m = d.get("range_m", range_m)
            if progress is not None:
                progress(len(paths) + len(errors), total)
        code = proc.wait()
    finally:
        finished.set()
    if killed.is_set():
        shutil.rmtree(out_dir, ignore_errors=True)
        raise Stopped()
    if code != 0:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise RuntimeError(last or f"The network program ended with code {code}.")
    if not paths:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise RuntimeError(errors[0] if errors else (last or "The network program gave no maps."))
    return MapRun(out_dir, session, range_m or 30.0, paths, model_path, python, label, supports, threshold), errors


# ------------------------------------------------------------------------------------------------------------------ the box test
def box_answer(m, box, W, H, share=MIDDLE):
    """The network's distance for a pixel box (x1, y1, x2, y2) of a W x H picture: the median of the map over the middle `share` of the box.  None when the map says nothing there."""
    _ld, _lv, le, _tc = _t()
    row = {"cx": (box[0] + box[2]) / 2 / W, "cy": (box[1] + box[3]) / 2 / H, "w": (box[2] - box[0]) / W, "h": (box[3] - box[1]) / H}
    a = le.answer_from_map(m, row, W, H, share)
    return None if a != a else float(a)


class MapOnBoxes:
    """The predictor of a run: the boxes of `source` (a DetectorBoxes), the distance of each from the network's map of the picture."""
    has_distance = True

    def __init__(self, source, maps, share=MIDDLE):
        self.source, self.maps, self.share = source, maps, share

    def __call__(self, path):
        dets, (W, H) = self.source(path)
        if not dets:
            return []
        m = self.maps.map_for_picture(path)
        return [(d[0], d[1], d[2], d[3], d[4], d[5], None if m is None else box_answer(m, (d[2], d[3], d[4], d[5]), W, H, self.share)) for d in dets]


# ------------------------------------------------------------------------------------------------------------------ the dot test
class DotTest:
    """The network's map at every LiDAR dot of a session.  Kept for each picture: the distance of each dot (z), what the map said there (p, as the network gave it) and where the dot
    is (u, v), so that another tolerance gives its numbers at once and the report can say how the error runs with distance, across the picture and across the recording.  The error of
    a dot (a share of its distance, and in metres) is worked out from z and p when it is asked for."""

    def __init__(self, session_name, label, range_m, frames, n_pictures, folder="", sizes=None, unanswered=None):
        self.session_name, self.label, self.range_m, self.folder = session_name, label, float(range_m), folder
        self.unanswered = unanswered if unanswered is not None else [0] * len(frames)        # per picture: the dots that fall where the map says nothing ("insufficient LiDAR support")
        self.frames = frames                                                 # per picture: None, or (z, p, u, v) arrays (float32, float32, int16, int16)
        self.sizes = sizes if sizes is not None else [None] * len(frames)    # per picture: (width, height) of its photo, or None
        self.n_pictures = n_pictures
        self._cat = None
        self._full = None

    @classmethod
    def build(cls, session, maps, label="", progress=None, stop=None):
        ld, _lv, _le, _tc = _t()
        out, sizes, unanswered = [], [], []
        total = len(session.frames)
        for fr in session.frames:
            if stop is not None and stop():
                raise Stopped()
            res, size, blank = None, None, 0
            m = maps.get(fr.index)
            if m is not None and fr.depth:
                try:
                    d = ld.read_depth_mm(fr.depth)
                except (OSError, ValueError):
                    d = None
                if d is not None:
                    H, W = d.shape[:2]
                    size = (W, H)
                    u, v, z = ld.dots_of(d)
                    if len(z):
                        p = ld.sample_map(m, u, v, W, H)
                        good = np.isfinite(p)
                        blank = int((~good).sum())
                        res = (z[good].astype(np.float32), p[good].astype(np.float32), u[good].astype(np.int16), v[good].astype(np.int16))
            out.append(res)
            sizes.append(size)
            unanswered.append(blank)
            if progress is not None:
                progress(fr.index + 1, total)
        return cls(session.name, label, maps.range_m, out, total, os.path.abspath(session.folder), sizes, unanswered)

    def unanswered_total(self):
        """How many dots fall where the network says "insufficient LiDAR support": they are not answered, so they are in no error below."""
        return int(sum(self.unanswered))

    # ---- the error of the dots
    def _errors(self, f):
        """(zc, pc, rel, err) of one picture's dots: the distance of the dot and the map's answer, both held between 0.3 m and the maximum range (as everywhere in the LiDAR work),
        the error as a share of the dot's distance (rel) and in metres (err)."""
        ld = _t()[0]
        zc = np.clip(f[0].astype(np.float64), ld.DMIN, self.range_m)
        pc = np.clip(f[1].astype(np.float64), ld.DMIN, self.range_m)
        err = np.abs(pc - zc)
        return zc, pc, err / zc, err

    def arrays(self):
        """What the report asks of the dots, one entry per dot over all pictures (None when there are no dots): z (as the dot says), zc and pc (held), rel and err (|error| as a share
        of zc, and in metres), sgn (the error with its sign as a share of zc: below 0 the network says nearer than the dot), x and y (where the dot is, 0 to 1 across the photo) and
        pic (the picture's number from 0)."""
        if self._full is None:
            parts = [(i, f) for i, f in enumerate(self.frames) if f is not None and len(f[0])]
            if not parts:
                return None
            cols = {k: [] for k in ("z", "zc", "pc", "rel", "err", "sgn", "x", "y", "pic")}
            for i, f in parts:
                zc, pc, rel, err = self._errors(f)
                W, H = self.sizes[i] if self.sizes[i] else (1, 1)
                for k, a in (("z", f[0].astype(np.float64)), ("zc", zc), ("pc", pc), ("rel", rel.astype(np.float32)), ("err", err.astype(np.float32)), ("sgn", (pc - zc) / zc),
                             ("x", f[2] / float(W)), ("y", f[3] / float(H)), ("pic", np.full(len(zc), i, np.int32))):
                    cols[k].append(a)
            self._full = {k: np.concatenate(v) for k, v in cols.items()}
        return self._full

    # ---- numbers
    def analysed(self):
        return sum(1 for f in self.frames if f is not None and len(f[0]))

    def _all(self):
        if self._cat is None:
            parts = [f for f in self.frames if f is not None and len(f[0])]
            if parts:
                res = [self._errors(f) for f in parts]
                self._cat = (np.concatenate([f[0] for f in parts]), np.concatenate([r[2] for r in res]).astype(np.float32), np.concatenate([r[3] for r in res]).astype(np.float32))
            else:
                self._cat = tuple(np.zeros(0, np.float32) for _ in range(3))
        return self._cat

    @staticmethod
    def _stats(rel, err, tol):
        if rel.size == 0:
            return {"n": 0, "within": None, "median_rel": None, "mae_m": None}
        return {"n": int(rel.size), "within": float((rel <= tol + 1e-9).mean()), "median_rel": float(np.median(rel)), "mae_m": float(err.mean())}

    def summary(self, tol):
        """{"frames", "dots", "within", "median_rel", "mae_m", "bins": [{"name", "n", "within", "median_rel", "mae_m"}], "tol"} (None where there is nothing to say)."""
        ld, _lv, _le, _tc = _t()
        z, rel, err = self._all()
        out = {"tol": float(tol), "frames": self.analysed(), "pictures": self.n_pictures, "range_m": self.range_m}
        s = self._stats(rel, err, tol)
        out.update(dots=s["n"], within=s["within"], median_rel=s["median_rel"], mae_m=s["mae_m"], unanswered=self.unanswered_total())
        out["bins"] = []
        for name, lo, hi in ld.bins_for(self.range_m):
            sel = (z >= lo) & (z < hi)
            row = {"name": name}
            row.update(self._stats(rel[sel], err[sel], tol))
            out["bins"].append(row)
        return out

    def frame_rows(self, tol, names=None):
        """One dict per picture with dots: {"frame" (from 1), "image", "dots", "within", "median_rel", "mae_m"}."""
        rows = []
        for i, f in enumerate(self.frames):
            if f is None or not len(f[0]):
                continue
            _zc, _pc, rel, err = self._errors(f)
            s = self._stats(rel.astype(np.float32), err.astype(np.float32), tol)
            rows.append({"frame": i + 1, "image": names[i] if names and i < len(names) else "", "dots": s["n"], "within": s["within"], "median_rel": s["median_rel"], "mae_m": s["mae_m"]})
        return rows

    def worst(self, tol, k=12, names=None):
        """The pictures with the smallest share of dots within the tolerance (ties: the larger median error), those with at least MIN_DOTS dots."""
        rows = [r for r in self.frame_rows(tol, names) if r["dots"] >= MIN_DOTS]
        rows.sort(key=lambda r: (r["within"], -r["median_rel"]))
        return rows[:k]

    def write_csv(self, path, tol, names=None):
        """The settings, the numbers for all dots and for each distance range, and one row for each picture."""
        import csv
        s = self.summary(tol)
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["session", "network", "good when the error is at most", "maximum range (m)"])
            w.writerow([self.session_name, self.label, tol, self.range_m])
            w.writerow([])
            w.writerow(["range", "dots", "within", "median error", "mean error (m)"])
            w.writerow(["all", s["dots"], _r(s["within"]), _r(s["median_rel"]), _r(s["mae_m"])])
            if s["unanswered"]:
                w.writerow(["insufficient LiDAR support (dots in blank cells, not answered)", s["unanswered"]])
            for b in s["bins"]:
                if b["n"]:
                    w.writerow([b["name"], b["n"], _r(b["within"]), _r(b["median_rel"]), _r(b["mae_m"])])
            w.writerow([])
            w.writerow(["frame", "image", "dots", "within", "median error", "mean error (m)"])
            for r in self.frame_rows(tol, names):
                w.writerow([r["frame"], r["image"], r["dots"], _r(r["within"]), _r(r["median_rel"]), _r(r["mae_m"])])
        return path


def _r(v):
    return "" if v is None else round(float(v), 4)


# ------------------------------------------------------------------------------------------------------------------ what is shown
def compose(shape, camera=None, heat_map=None, range_m=30.0, alpha=0.6, grey=(35, 39, 46)):
    """The picture of a frame with its layers: the camera (an (H, W, 3) uint8 array, or None for a plain dark ground) and the heat map (h, w) metres over it (alpha of it; all of it
    when there is no camera).  -> (H, W, 3) uint8."""
    _ld, lv, _le, _tc = _t()
    H, W = shape
    base = np.asarray(camera, np.uint8) if camera is not None else np.full((H, W, 3), grey, np.uint8)
    if heat_map is None:
        return base
    return lv.blend(base, lv.colorize(heat_map, range_m, blank=True), float(alpha) if camera is not None else 1.0)


def dot_errors(m, u, v, z, W, H, range_m):
    """The error of a map m at dots (u, v, z) of a W x H picture, as a share of the dot's distance (NaN where the map says nothing)."""
    ld, _lv, _le, _tc = _t()
    p = ld.sample_map(m, np.asarray(u).astype(np.int64), np.asarray(v).astype(np.int64), W, H).astype(np.float64)
    zc = np.clip(np.asarray(z, np.float64), ld.DMIN, range_m)
    pc = np.clip(p, ld.DMIN, range_m)
    return np.where(np.isfinite(p), np.abs(pc - zc) / zc, np.nan)


def tol_text(tol):
    """0.1 -> "10 %", 0.025 -> "2.5 %"."""
    return f"{tol * 100:g} %"
