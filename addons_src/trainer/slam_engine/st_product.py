"""st_product.py - the map product: the SLAM map's dots for the pictures of a dataset, built for every recording in parallel, kept in the cache, and written out as a copy of the dataset
(numpy, scipy and PIL only, no Qt).

    python st_product.py build  --dataset <zip or Annotator folder> --calibration <file> [--cache <folder>] [--jobs N]
    python st_product.py export --dataset <zip or Annotator folder> --calibration <file> --out <new zip or folder> [--hold-out name,name | --hold-out-share 0.2 --seed 1]
                                [--mode add|map|plain] [--cutoff 0.75] [--all-looks] [--jobs N] [--force]

What it does, in one sentence per part:
    build   places every recording (the same run as the SLAM testing program, so a recording already run there is not run again) and keeps its map in the cache;
    export  writes a copy of the dataset in the same format whose depth images of the training recordings also carry the map's sure, still dots; the recordings it is told to hold out are
            copied as they are, and nothing of the original is changed.

What a picture gets (st_dots.py has the rules):
    add     its own dots exactly as recorded (never moved, never removed), plus the map's dots that are sure enough (confidence at least the cutoff, counting only looks that were not through the cube,
            and not a cube that looks like something that moved) where the picture has no dot of its own nearby or the nearby own dot says the same distance;
    map     the map's sure dots only (not recommended: it throws away what the picture measured of things that move);
    plain   the picture as recorded.
A picture whose place is a guess (not matched), or that lies outside the part of the recording that was placed, keeps its own dots.

The calibration: the dataset's depth images carry no calibration of their own, so the lens of the calibration file chosen here is taken to be the one they were drawn with (the same assumption the SLAM
testing program makes).  The new dots are drawn with that lens, the same way the Gimble draws its own, so the Trainer's calibration compensation treats them like the own dots.
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import multiprocessing
import os
import random
import shutil
import sys
import tempfile
import time
import zipfile
from collections import namedtuple
from dataclasses import asdict

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np

import st_core as sc
import st_dots
import st_run
from st_project import Project

CUTOFF = st_dots.CUTOFF
MODES = st_dots.MODE_KEYS
THREAD_VARS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")
DEFAULT_CACHE = os.path.join(HERE, "cache")

Dots = namedtuple("Dots", "u v z source note")          # source 0 = an own dot, 1 = a map dot; note = why the picture got only its own dots ("" when it did not)


# =====================================================================================================================  one recording
class Recording:
    """A placed recording with its map: asks for the dots of any of its pictures.  Built by open_recording()."""

    def __init__(self, project, session, lens, params, res):
        self.project, self.session, self.lens, self.params, self.res = project, session, lens, params.checked(), res
        self.frames = project.frames_of(session)
        self.track, self.fmap, self.grid = res.track, res.fmap, res.grid
        self.first = int(self.track.index[0]) if len(self.track.index) else 0
        self.last = int(self.track.index[-1]) if len(self.track.index) else 0

    def usable(self, i):
        """-> (True, "") when the map can speak for picture i, else (False, why): outside the placed part, or its place is a guess."""
        i = int(i)
        tr = self.track
        if not len(tr.index) or i < self.first or i > self.last:
            return False, "outside the part of the recording that was placed"
        node = int(np.argmin(np.abs(tr.index - i)))
        placed = int(tr.index[node]) == i
        step = max(1, int(tr.params.get("step", 1)))
        if bool(tr.lost[node]) and (placed or abs(int(tr.index[node]) - i) <= step):
            return False, "its place is a guess (the picture was not matched)"
        return True, ""

    def view(self, i):
        """The map as seen from picture i (st_core.MapView)."""
        return sc.view_from_map(self.fmap, self.track.pose_at(int(i)), self.grid, self.params.max_range)


def open_recording(project, session, lens, params, cache_root=None, build=True, progress=None, cancel=None):
    """-> Recording from the cache folder (placing the recording first when `build` and it is not there), or None when it is not in the cache and `build` is false (or the run was stopped)."""
    root = cache_root or DEFAULT_CACHE
    res = st_run.cached_result(project, session, lens, params, root)
    if res is None:
        if not build:
            return None
        res = st_run.run_recording(project, session, lens, params, root, progress=progress, cancel=cancel)
        if res.stopped or res.fmap is None:
            return None
    return Recording(project, session, lens, params, res)


def own_dots(depth_mm):
    """(u, v, z) of every dot of a depth image: pixel columns, rows and metres along the axis."""
    v, u = np.nonzero(depth_mm)
    return u.astype(np.float64), v.astype(np.float64), depth_mm[v, u].astype(np.float64) / 1000.0


def dots_for_picture(rec, idx, cutoff=CUTOFF, mode="add", static_only=True, depth=None):
    """The dots picture `idx` of a Recording gets in `mode` ("plain" | "add" | "map") with the map's dots of confidence at least `cutoff`.  -> Dots(u, v, z, source, note).
    `depth` is the picture's own depth image (as the camera made it) when the caller has it already."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if depth is None:
        depth = rec.project.read_depth(rec.frames[int(idx)])
    u, v, z = own_dots(depth)
    own_src = np.zeros(len(z), np.int8)
    if mode == "plain":
        return Dots(u, v, z, own_src, "")
    ok, why = rec.usable(idx)
    if not ok:
        return Dots(u, v, z, own_src, why)
    uu, vv, zz, src = st_dots.choose(u, v, z, rec.view(idx), mode, cutoff, static_only)
    return Dots(uu, vv, zz, src, "")


def depth_for_picture(rec, idx, cutoff=CUTOFF, mode="add", static_only=True, depth=None):
    """-> (depth image, Dots): the picture's depth image (uint16 mm, as the camera made it) with its dots for `mode`.  In "add" mode every own dot is kept bit for bit."""
    if depth is None:
        depth = rec.project.read_depth(rec.frames[int(idx)])
    d = dots_for_picture(rec, idx, cutoff, mode, static_only, depth=depth)
    H, W = depth.shape
    out = st_dots.depth_image(d.u, d.v, d.z, W, H)
    if mode != "map":
        out = np.where(depth > 0, depth, out).astype(np.uint16)
    return out, d


# =====================================================================================================================  many recordings, in parallel
def _cores():
    return max(os.cpu_count() or 1, 1)


def default_jobs(tasks):
    n = _cores()
    return int(max(1, min(tasks, n if n <= 4 else n - 1, 60)))


_PROJECTS = {}


def _project(path):
    p = _PROJECTS.get(path)
    if p is None:
        p = _PROJECTS[path] = Project(path)
    return p


def close_projects():
    """Lets go of the datasets this process kept open (a zip stays locked on Windows until then)."""
    while _PROJECTS:
        _k, p = _PROJECTS.popitem()
        try:
            p.close()
        except OSError:
            pass


def _params(d):
    return sc.Params(**{k: v for k, v in dict(d).items() if k in sc.Params.__dataclass_fields__})


def _build_job(args):
    dataset, lens_path, params_d, cache_root, session = args
    t0 = time.perf_counter()
    try:
        proj = _project(dataset)
        lens, _w = sc.load_lens(lens_path)
        params = _params(params_d)
        res = st_run.run_recording(proj, session, lens, params, cache_root)
        return {"session": session, "ok": True, "pictures": len(proj.frames_of(session)), "placed": int(len(res.track.index)), "lost": int(res.track.lost.sum()),
                "cubes": int(len(res.fmap)) if res.fmap is not None else 0, "moving": int(res.fmap.moving().sum()) if res.fmap is not None else 0,
                "cached": bool(res.track_cached and res.map_cached), "seconds": round(time.perf_counter() - t0, 1)}
    except Exception as e:                                   # one recording that cannot be placed must not stop the others
        return {"session": session, "ok": False, "error": f"{type(e).__name__}: {e}", "seconds": round(time.perf_counter() - t0, 1)}


def _write_png(path, depth):
    from PIL import Image
    tmp = path + ".part"
    Image.fromarray(np.ascontiguousarray(depth).astype(np.uint16)).save(tmp, format="PNG", compress_level=3)
    os.replace(tmp, path)


def _export_job(args):
    dataset, lens_path, params_d, cache_root, session, stage, mode, cutoff, static_only = args
    t0 = time.perf_counter()
    try:
        proj = _project(dataset)
        lens, _w = sc.load_lens(lens_path)
        rec = open_recording(proj, session, lens, _params(params_d), cache_root, build=True)
        if rec is None:
            raise ValueError("the recording could not be placed")
        out = {"session": session, "ok": True, "pictures": 0, "changed": 0, "own_dots": 0, "added_dots": 0, "plain_outside": 0, "plain_guess": 0, "changed_uids": {}, "seconds": 0.0}
        for i, f in enumerate(rec.frames):
            depth = proj.read_depth(f)
            out["pictures"] += 1
            d = dots_for_picture(rec, i, cutoff, mode, static_only, depth=depth)
            n_own = int((depth > 0).sum())
            out["own_dots"] += n_own
            if d.note:
                out["plain_outside" if d.note.startswith("outside") else "plain_guess"] += 1
                continue
            added = int((d.source == 1).sum())
            if mode == "map":
                new = st_dots.depth_image(d.u, d.v, d.z, depth.shape[1], depth.shape[0])
            elif added:
                new = np.where(depth > 0, depth, st_dots.depth_image(d.u, d.v, d.z, depth.shape[1], depth.shape[0])).astype(np.uint16)
            else:
                continue
            if mode != "map" and int((new > 0).sum()) == n_own:
                continue                                    # every map dot landed on an own pixel: nothing was added
            stored = np.ascontiguousarray(np.rot90(new, k=-(int(f.turns) % 4))) if int(f.turns) % 4 else new
            os.makedirs(stage, exist_ok=True)
            _write_png(os.path.join(stage, f.uid + ".png"), stored)
            out["changed"] += 1
            out["added_dots"] += int((new > 0).sum()) - n_own if mode != "map" else int((new > 0).sum())
            out["changed_uids"][f.uid] = int((new > 0).sum())
        out["seconds"] = round(time.perf_counter() - t0, 1)
        return out
    except Exception as e:
        return {"session": session, "ok": False, "error": f"{type(e).__name__}: {e}", "seconds": round(time.perf_counter() - t0, 1)}


class _OneThread:
    """While open, the processes started get one thread each for numpy's own libraries (the pool is what uses the cores)."""

    def __enter__(self):
        self.old = {k: os.environ.get(k) for k in THREAD_VARS}
        for k in THREAD_VARS:
            os.environ[k] = "1"
        return self

    def __exit__(self, *a):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def run_pool(fn, tasks, jobs=0, progress=None, cancel=None, label="recordings"):
    """Runs fn on every task in separate processes (the first task first).  -> the results in the order of `tasks`.  jobs <= 1 runs them here, one after another."""
    tasks = list(tasks)
    n = len(tasks)
    results = [None] * n
    if not n:
        return results
    jobs = int(jobs) if jobs and jobs > 0 else default_jobs(n)
    jobs = max(1, min(jobs, n))
    if jobs == 1:
        try:
            for k, t in enumerate(tasks):
                if cancel is not None and cancel():
                    break
                results[k] = fn(t)
                if progress is not None:
                    progress(k + 1, n, f"{k + 1} of {n} {label} done")
        finally:
            close_projects()
        return results
    with _OneThread():
        with cf.ProcessPoolExecutor(max_workers=jobs, mp_context=multiprocessing.get_context("spawn")) as ex:
            futs = {ex.submit(fn, t): k for k, t in enumerate(tasks)}
            done = 0
            try:
                for fu in cf.as_completed(futs):
                    results[futs[fu]] = fu.result()
                    done += 1
                    if progress is not None:
                        progress(done, n, f"{done} of {n} {label} done")
                    if cancel is not None and cancel():
                        for other in futs:
                            other.cancel()
                        break
            finally:
                for other in futs:
                    other.cancel()
    return results


def _longest_first(project, sessions):
    return sorted(sessions, key=lambda s: -len(project.frames_of(s)))


def build_all(dataset, lens_path, params=None, cache_root=None, sessions=None, jobs=0, progress=None, cancel=None):
    """Places every recording of the dataset (or `sessions`) and keeps their maps in the cache; a recording already in the cache is not placed again.  -> list of one dict per recording
    (session, ok, error, pictures, placed, lost, cubes, moving, cached, seconds), in the order of the dataset."""
    params = params or sc.Params()
    cache_root = cache_root or DEFAULT_CACHE
    proj = Project(dataset)
    try:
        names = list(proj.sessions) if sessions is None else [s for s in sessions]
        bad = [s for s in names if s not in proj.sessions]
        if bad:
            raise ValueError("this dataset has no recording called " + ", ".join(bad))
        order = _longest_first(proj, names)
    finally:
        proj.close()
    tasks = [(os.path.abspath(dataset), os.path.abspath(lens_path), asdict(params.checked()), os.path.abspath(cache_root), s) for s in order]
    res = run_pool(_build_job, tasks, jobs, progress, cancel)
    by = {r["session"]: r for r in res if r}
    return [by[s] for s in names if s in by]


# =====================================================================================================================  the dataset copy
def choose_holdout(sessions, holdout=(), share=0.0, seed=1):
    """The recordings that stay as they were: the names given, plus (when share > 0) whole recordings drawn with `seed` until about that share of the recordings is held out.  At least one is
    always left for training.  -> list of names in dataset order."""
    names = list(sessions)
    bad = [h for h in holdout if h not in names]
    if bad:
        raise ValueError("this dataset has no recording called " + ", ".join(bad))
    held = set(holdout)
    if share and share > 0:
        want = min(int(round(min(max(share, 0.0), 0.95) * len(names))), len(names) - 1)      # a share never takes the last recording
        pool = [n for n in names if n not in held]
        random.Random(int(seed)).shuffle(pool)
        for n in pool[:max(want - len(held), 0)]:
            held.add(n)
    if len(held) >= len(names):
        raise ValueError("every recording is held out: at least one has to be left for training")
    return [n for n in names if n in held]


def _same_place(a, b):
    try:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    except OSError:
        return False


def _inside(child, parent):
    c, p = os.path.normcase(os.path.realpath(child)), os.path.normcase(os.path.realpath(parent))
    return c == p or c.startswith(p.rstrip("\\/") + os.sep)


def _update_index(data, changed_pixels, layout):
    """The index of the copy: the same, with the number of dots of each changed picture (depth_pixels) brought up to date.  Everything else is left as it was."""
    if layout == "share" and isinstance(data.get("images"), list):
        for m in data["images"]:
            n = changed_pixels.get(str(m.get("uid")))
            if n is not None and "depth_pixels" in m:
                m["depth_pixels"] = int(n)
    elif isinstance(data.get("images"), dict):
        for uid, m in data["images"].items():
            n = changed_pixels.get(str(uid))
            if n is not None and isinstance(m, dict) and "depth_pixels" in m:
                m["depth_pixels"] = int(n)
    return data


def _copy_zip(src_path, dest, stage_of, changed_pixels, prefix, cancel=None, progress=None):
    """A new zip of the same entries as the source's; the depth images in `stage_of` (uid -> staged png) replace the ones of the same uid; index.json gets the new dot counts."""
    part = dest + ".part"
    n_done = 0
    with zipfile.ZipFile(src_path) as zin, zipfile.ZipFile(part, "w", zipfile.ZIP_STORED, allowZip64=True) as zout:
        infos = zin.infolist()
        for k, zi in enumerate(infos):
            if cancel is not None and cancel():
                raise InterruptedError("stopped")
            name = zi.filename
            rel = name[len(prefix):] if name.startswith(prefix) else name
            data = None
            if rel == "index.json" or rel == "manifest.json":
                d = json.loads(zin.read(zi))
                layout = "share" if rel == "index.json" else "folder"
                data = json.dumps(_update_index(d, changed_pixels, layout)).encode("utf-8")
            elif rel.startswith("depth/") and rel.endswith(".png"):
                uid = rel[len("depth/"):-len(".png")]
                if uid in stage_of:
                    with open(stage_of[uid], "rb") as fh:
                        data = fh.read()
                    n_done += 1
            if data is None:
                data = zin.read(zi)
            ni = zipfile.ZipInfo(name, date_time=zi.date_time)
            ni.compress_type = zipfile.ZIP_STORED if rel.endswith((".jpg", ".png")) else zi.compress_type
            ni.external_attr = zi.external_attr
            zout.writestr(ni, data)
            if progress is not None and k % 2000 == 0:
                progress(k + 1, len(infos), f"writing the copy: {k + 1:,} of {len(infos):,} files")
    os.replace(part, dest)
    return n_done


def _copy_folder(src, dest, stage_of, changed_pixels, cancel=None, progress=None):
    """A new folder of the same files: unchanged files are hard links (or copies where links cannot be made) and so cost no space; a changed file is written as a new file, so the
    original is never written to."""
    part = dest + ".part"
    if os.path.exists(part):
        shutil.rmtree(part)
    files = []
    for root, _dirs, names in os.walk(src):
        for n in names:
            files.append(os.path.join(root, n))
    n_done = 0
    for k, f in enumerate(files):
        if cancel is not None and cancel():
            raise InterruptedError("stopped")
        rel = os.path.relpath(f, src)
        to = os.path.join(part, rel)
        os.makedirs(os.path.dirname(to), exist_ok=True)
        relp = rel.replace("\\", "/")
        uid = relp[len("depth/"):-len(".png")] if relp.startswith("depth/") and relp.endswith(".png") else None
        if uid is not None and uid in stage_of:
            shutil.copyfile(stage_of[uid], to)
            n_done += 1
        elif relp == "manifest.json":
            with open(f, encoding="utf-8") as fh:
                d = json.load(fh)
            with open(to, "w", encoding="utf-8") as fh:
                json.dump(_update_index(d, changed_pixels, "folder"), fh)
        else:
            try:
                os.link(f, to)
            except OSError:
                shutil.copy2(f, to)
        if progress is not None and k % 2000 == 0:
            progress(k + 1, len(files), f"writing the copy: {k + 1:,} of {len(files):,} files")
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.replace(part, dest)
    return n_done


def export_dataset(dataset, lens_path, dest, params=None, cache_root=None, holdout=(), holdout_share=0.0, seed=1, mode="add", cutoff=CUTOFF, static_only=True, jobs=0, force=False,
                   progress=None, cancel=None):
    """Writes a copy of `dataset` (an Annotator export .zip or project folder) at `dest` whose training recordings' depth images also carry the map's dots (see the top of this file); the held-out
    recordings are copied as they are.  The original is not changed.  -> a report dict (also written next to the copy as <dest>.slam.json)."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    params = (params or sc.Params()).checked()
    cache_root = cache_root or DEFAULT_CACHE
    dataset, dest = os.path.abspath(dataset), os.path.abspath(dest)
    if _same_place(dataset, dest) or (os.path.isdir(dataset) and _inside(dest, dataset)) or (os.path.isdir(dest) and _inside(dataset, dest)):
        raise ValueError("the copy has to go somewhere other than the dataset itself (or inside it)")
    is_zip = os.path.isfile(dataset)
    if is_zip and not dest.lower().endswith(".zip"):
        raise ValueError("the dataset is a zip, so the copy has to be one too: give a name ending in .zip")
    if os.path.exists(dest) and not force:
        raise ValueError(f"{dest} is already there: choose another name (or allow it to be replaced)")
    proj = Project(dataset)
    try:
        sessions = list(proj.sessions)
        held = choose_holdout(sessions, holdout, holdout_share, seed)
        train = [s for s in sessions if s not in held]
        order = _longest_first(proj, train)
        prefix = proj._zip_prefix if is_zip else ""
        fingerprint = proj.fingerprint
    finally:
        proj.close()
    parent = os.path.dirname(dest) or "."
    os.makedirs(parent, exist_ok=True)
    stage_root = tempfile.mkdtemp(prefix=".slam_stage_", dir=parent)
    t0 = time.perf_counter()
    try:
        tasks = [(dataset, os.path.abspath(lens_path), asdict(params), os.path.abspath(cache_root), s, os.path.join(stage_root, f"{k:04d}"), mode, float(cutoff), bool(static_only))
                 for k, s in enumerate(order)]
        res = run_pool(_export_job, tasks, jobs, lambda a, b, t: progress(0.9 * a / max(b, 1), t) if progress else None, cancel)
        if cancel is not None and cancel():
            raise InterruptedError("stopped")
        failed = {t[4]: (r or {}).get("error", "not finished") for t, r in zip(tasks, res) if not r or not r.get("ok")}
        stage_of, changed_pixels, per = {}, {}, {}
        for t, r in zip(tasks, res):
            if not r or not r.get("ok"):
                continue
            for uid, npx in r["changed_uids"].items():
                stage_of[uid] = os.path.join(t[5], uid + ".png")
                changed_pixels[uid] = npx
            per[t[4]] = {k: v for k, v in r.items() if k not in ("changed_uids", "ok", "session")}
        if is_zip:
            n = _copy_zip(dataset, dest, stage_of, changed_pixels, prefix, cancel, lambda a, b, t: progress(0.9 + 0.1 * a / max(b, 1), t) if progress else None)
        else:
            n = _copy_folder(dataset, dest, stage_of, changed_pixels, cancel, lambda a, b, t: progress(0.9 + 0.1 * a / max(b, 1), t) if progress else None)
    finally:
        shutil.rmtree(stage_root, ignore_errors=True)
        for leftover in (dest + ".part",):
            if os.path.isfile(leftover):
                try:
                    os.remove(leftover)
                except OSError:
                    pass
    rep = {"what": "A copy of the dataset whose training recordings' depth images also carry SLAM map dots", "made": time.strftime("%Y-%m-%d %H:%M:%S"),
           "source": dataset, "source_fingerprint": fingerprint, "copy": dest, "mode": mode, "cutoff": float(cutoff), "only_never_seen_through": bool(static_only),
           "calibration_file": os.path.abspath(lens_path), "engine": sc.ENGINE, "settings": asdict(params), "held_out": held, "training": train, "failed": failed,
           "pictures_changed": int(n), "recordings": per, "seconds": round(time.perf_counter() - t0, 1),
           "limits": ["Own dots are kept exactly as recorded; only dots are added.", "The dataset has no calibration of its own: the lens of the calibration file was taken to be the one its depth images were drawn with.",
                      "The map has no IMU or loop closure: a long recording can drift, and the dots at its far end are then a little off.",
                      "A thing that moved is left out only if the map saw it leave; something still standing at the end of the recording looks still.",
                      "The held-out recordings are plain on purpose: a model tested on them sees no map dots."]}
    with open(dest + ".slam.json", "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1)
    return rep


def report_text(rep):
    lines = [f"Copy: {rep['copy']}", f"Mode: {rep['mode']}, map dots with confidence at least {rep['cutoff']:.2f}" + (", counting only looks that were not through the cube" if rep["only_never_seen_through"] else ""),
             f"{rep['pictures_changed']:,} pictures got map dots; {len(rep['training'])} recordings used, {len(rep['held_out'])} held out ({', '.join(rep['held_out']) or 'none'}).", ""]
    for s, r in rep["recordings"].items():
        share = 100.0 * r["added_dots"] / max(r["own_dots"], 1)
        lines.append(f"  {s}: {r['changed']:,} of {r['pictures']:,} pictures changed, {r['added_dots']:,} dots added to {r['own_dots']:,} own dots ({share:.0f} %), "
                     f"{r['plain_outside'] + r['plain_guess']:,} left plain (not placed / a guess), {r['seconds']:.0f} s")
    for s, why in rep["failed"].items():
        lines.append(f"  {s}: NOT done ({why}); its pictures were copied as they were")
    return "\n".join(lines)


# =====================================================================================================================  command line
def _build_params(a):
    p = sc.Params()
    if getattr(a, "step", None):
        p.step = a.step
    return p.checked()


def main(argv=None):
    ap = argparse.ArgumentParser(description="SLAM map product: build the maps of a dataset, or write a copy of it that carries the map's dots.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("build", "export"):
        sp = sub.add_parser(name)
        sp.add_argument("--dataset", required=True)
        sp.add_argument("--calibration", required=True)
        sp.add_argument("--cache", default="")
        sp.add_argument("--jobs", type=int, default=0)
        sp.add_argument("--step", type=int, default=0)
    sub.choices["build"].add_argument("--recording", action="append")
    ex = sub.choices["export"]
    ex.add_argument("--out", required=True)
    ex.add_argument("--hold-out", default="", help="names of recordings to leave as they are, separated by commas")
    ex.add_argument("--hold-out-share", type=float, default=0.0)
    ex.add_argument("--seed", type=int, default=1)
    ex.add_argument("--mode", choices=MODES, default="add")
    ex.add_argument("--cutoff", type=float, default=CUTOFF)
    ex.add_argument("--all-looks", action="store_true", help="count looks through the cube too and keep cubes that look like movers")
    ex.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    params = _build_params(a)
    cache = a.cache or DEFAULT_CACHE

    def prog(done, total, text):
        print(f"  {text}", flush=True)

    try:
        if a.cmd == "build":
            out = build_all(a.dataset, a.calibration, params, cache, a.recording, a.jobs, prog)
            for r in out:
                print(f"{r['session']}: " + (f"{r['placed']} placed, {r['lost']} lost, {r['cubes']:,} cubes ({r['moving']} look like movers), {'from the cache' if r['cached'] else 'built'} in {r['seconds']} s"
                                              if r["ok"] else "FAILED " + r["error"]))
            return 0 if all(r["ok"] for r in out) else 1
        hold = [h.strip() for h in a.hold_out.split(",") if h.strip()]
        rep = export_dataset(a.dataset, a.calibration, a.out, params, cache, hold, a.hold_out_share, a.seed, a.mode, a.cutoff, not a.all_looks, a.jobs, a.force,
                             lambda f, t: print(f"  {100 * f:3.0f} %  {t}", flush=True))
        print(report_text(rep))
        return 0 if not rep["failed"] else 1
    except (ValueError, OSError) as e:
        print("Cannot do that: " + str(e))
        return 2


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
