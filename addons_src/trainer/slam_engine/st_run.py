"""st_run.py - runs a recording through the engine, or loads what an earlier run of the same settings saved (numpy only, no Qt).

Saved results go in the program's own cache folder, never in the dataset: <cache>/<dataset>/<recording>/<settings>/track.npz and map-<settings>.npz.  A saved result is used only when its
settings, the engine's version and the lens are the same as now.
"""
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass

import st_core as sc


def _short(d):
    return hashlib.sha1(json.dumps(d, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:10]


def _safe(name):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(name)).strip("_")[:60] or "x"


@dataclass
class Result:
    track: object
    fmap: object
    grid: object
    params: object
    folder: str
    track_cached: bool = False
    map_cached: bool = False
    seconds: float = 0.0
    stopped: bool = False


def cache_folder(root, project, session, params, lens):
    p = params.checked()
    return os.path.join(root, _safe(project.fingerprint), _safe(session), _short({"track": p.track_key(), "lens": sc.lens_id(lens)}))


def make_grid(project, frames, params, lens):
    """The rays of the recording's pictures: sized from a depth image (so a dataset whose pictures were scaled works too)."""
    p = params.checked()
    d = project.read_depth(frames[min(p.start, len(frames) - 1)])
    return sc.RayGrid(lens, d.shape[1], d.shape[0])


def cached_result(project, session, lens, params, root):
    """-> Result made of what an earlier run of exactly these settings saved, or None when the track or the map is not saved (or was saved by other settings, another engine or another lens).
    Nothing is run."""
    p = params.checked()
    frames = project.frames_of(session)
    if len(frames) < 3:
        return None
    try:
        grid = make_grid(project, frames, p, lens)
    except (ValueError, OSError):
        return None
    folder = cache_folder(root, project, session, p, lens)
    tpath = os.path.join(folder, "track.npz")
    mpath = os.path.join(folder, "map-" + _short(p.map_key()) + ".npz")
    lid = sc.lens_id(lens)
    try:
        tr, _m = sc.load_track(tpath)
        if tr.params != p.track_key() or tr.lens_id != lid or tr.cancelled or not len(tr.index):
            return None
        fm, _m = sc.load_map(mpath)
        if fm.params != p.map_key() or fm.lens_id != lid:
            return None
    except (OSError, ValueError, KeyError):
        return None
    return Result(track=tr, fmap=fm, grid=grid, params=p, folder=folder, track_cached=True, map_cached=True)


def run_recording(project, session, lens, params, root, progress=None, cancel=None, use_cache=True):
    """-> Result.  progress(fraction 0..1, text); cancel() -> True stops placing / fusing and keeps what is done (not saved).  Raises ValueError with a sentence for a bad recording or lens."""
    p = params.checked()
    t0 = time.perf_counter()
    frames = project.frames_of(session)
    if len(frames) < 3:
        raise ValueError("this recording has fewer than three pictures")
    grid = make_grid(project, frames, p, lens)
    folder = cache_folder(root, project, session, p, lens)
    tpath = os.path.join(folder, "track.npz")
    mpath = os.path.join(folder, "map-" + _short(p.map_key()) + ".npz")
    lid = sc.lens_id(lens)

    def prog(a, b, text, lo, hi):
        if progress is not None:
            progress(lo + (hi - lo) * (a / max(b, 1)), text)

    track, track_cached = None, False
    if use_cache and os.path.isfile(tpath):
        try:
            tr, _m = sc.load_track(tpath)
            if tr.params == p.track_key() and tr.lens_id == lid and not tr.cancelled and len(tr.index):
                track, track_cached = tr, True
        except (OSError, ValueError, KeyError):
            track = None
    if track is None:
        track = sc.run_track(project, frames, grid, p, progress=lambda a, b, t: prog(a, b, t, 0.0, 0.85), cancel=cancel)
        if track.cancelled and len(track.index) < 2:
            return Result(track=track, fmap=None, grid=grid, params=p, folder=folder, seconds=time.perf_counter() - t0, stopped=True)
        if not len(track.index):
            raise ValueError("no picture could be placed: there are too few LiDAR dots in this part of the recording")
        if not track.cancelled:
            try:
                sc.save_track(tpath, track)
            except OSError:
                pass
    fmap, map_cached = None, False
    if use_cache and track_cached and os.path.isfile(mpath):
        try:
            fm, _m = sc.load_map(mpath)
            if fm.params == p.map_key() and fm.lens_id == lid:
                fmap, map_cached = fm, True
        except (OSError, ValueError, KeyError):
            fmap = None
    if fmap is None:
        # after a stop during the placing, the pictures that were placed are all put in the map (that is what "use what is done" means)
        fmap = sc.run_fuse(project, frames, track, grid, p, progress=lambda a, b, t: prog(a, b, t, 0.85, 1.0), cancel=None if track.cancelled else cancel)
        if fmap is None:
            raise ValueError("the map is empty: no picture could be placed")
        if not track.cancelled and not (cancel is not None and cancel()):
            try:
                sc.save_map(mpath, fmap)
            except OSError:
                pass
    stopped = bool(track.cancelled or (cancel is not None and cancel()))
    if progress is not None:
        progress(1.0, "Done")
    return Result(track=track, fmap=fmap, grid=grid, params=p, folder=folder, track_cached=track_cached, map_cached=map_cached, seconds=time.perf_counter() - t0, stopped=stopped)
