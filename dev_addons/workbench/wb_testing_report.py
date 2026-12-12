"""wb_testing_report.py - the numbers and the words of the LiDAR network's report (the PDF of Model testing).  No Qt: numpy, Pillow and the Trainer's own modules.

build() takes the dot test of a session (wb_testing_lidar.DotTest) and answers a plain dict, `rep`, that the PDF writer (wb_testing_report_pdf.py) only has to draw:

    overall      the numbers for all dots: the share within the tolerance, the median and mean error, bias, the 90th and 95th percentile, RMSE, RMSE of the logarithm, and the share within
                 1.25, 1.25^2 and 1.25^3 (the usual depth-estimation numbers), each with an interval
    by_range     the same for each distance range, with the number of dots AND of pictures behind it, and a flag where there are too few to trust
    fine         the error with its sign in narrow ranges (the bias and its spread, for the chart)
    curve        the share within the tolerance for every tolerance from 1 % to 100 %
    density      the network's answer against the dot's distance (a 2D histogram)
    histogram    how the signed errors are spread
    position     the error across the photo (a grid), and by thirds
    series       the share within the tolerance picture by picture, along the recording
    worst, best  the pictures where it did worst / best; concentration says how much of the failure sits in a few pictures
    training     what the network file says about its own training, and how the ranges of this recording compare with the training dots
    boxes        the box-by-box numbers recorded at training (confirmed distances), and the box test of the runs made in the window on this recording, with each run's pass share by class
                 and by distance, and the runs set against the network box by box
    findings, next_steps, caveats   sentences, written from the numbers by fixed rules (no guessing: a rule that does not apply says nothing)

Intervals: the dots of one picture, and of pictures a moment apart, are nearly the same dots, so an interval that treats every dot as a separate try would be far too narrow.  They come from
resampling BLOCKS of neighbouring pictures (the block is 10 pictures, fewer in a short recording) 400 times; the interval is the middle 95 % of what comes out.  It tells how much a few
pictures swing the number.  It cannot tell how another place or another day would score: that needs another recording.
"""
import time

import numpy as np

BLOCK = 10                                 # pictures in a block that is resampled together
BOOT = 400                                 # resamples for an interval
LOW_DOTS = 200                             # a range with fewer dots than this is flagged ...
LOW_PICS = 5                               # ... and so is a range that has dots in fewer pictures than this
FINE_MIN = 30                              # a narrow range with fewer dots than this is not drawn
DENSITY = 48                               # cells along each side of the answer-against-distance picture
GRID = (8, 6)                              # cells across and down the photo
CELL_MIN = 100                             # a cell with fewer dots than this is left empty
HIST_BINS = 41                             # the signed-error histogram: -100 % ... +100 %
BOX_MIN = 20                               # boxes two runs must share before they are compared
DELTAS = (1.25, 1.25 ** 2, 1.25 ** 3)
NEAR, FAR = "nearer", "farther"            # the network's answer against the dot: below 0 the network says nearer


def _t():
    import wb_testing_lidar as wtl
    return wtl._t()


def _aa():
    import annotator_analysis as aa
    return aa


def pct(x, digits=1):
    """0.1234 -> "12.3 %"; None -> "-"."""
    return "-" if x is None else f"{100 * x:.{digits}f} %"


def tol_text(tol):
    return f"{tol * 100:g} %"


# ------------------------------------------------------------------------------------------------------------------ intervals
def block_for(n_pictures):
    """The block of pictures that is resampled together: BLOCK, or fewer when the recording is short (at least 20 blocks where it can be)."""
    return int(max(1, min(BLOCK, n_pictures // 20)))


def boot_ci(groups, num, den, boot=BOOT, seed=0, level=0.95):
    """The interval of sum(num) / sum(den) when the groups are resampled with replacement (groups: one number per item, items in a group go together).  None when there are fewer than
    two groups or nothing to divide by."""
    g = np.asarray(groups)
    if g.size == 0:
        return None
    _u, inv = np.unique(g, return_inverse=True)
    n_g = len(_u)
    if n_g < 2:
        return None
    n = np.bincount(inv, weights=np.asarray(den, float), minlength=n_g)
    s = np.bincount(inv, weights=np.asarray(num, float), minlength=n_g)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n_g, size=(int(boot), n_g))
    big_n, big_s = n[idx].sum(1), s[idx].sum(1)
    ok = big_n > 0
    if ok.sum() < 0.5 * boot:
        return None
    r = big_s[ok] / big_n[ok]
    lo = (1.0 - level) / 2.0 * 100.0
    return float(np.percentile(r, lo)), float(np.percentile(r, 100.0 - lo))


def wilson(k, n, z=1.96):
    """The Wilson interval of a share k / n (None when n is 0)."""
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return float(max(0.0, c - h)), float(min(1.0, c + h))


# ------------------------------------------------------------------------------------------------------------------ the numbers of a set of dots
def metrics(a, tol, sel=None):
    """The numbers for the dots `sel` (a boolean array, or None for all) of `a` (DotTest.arrays).  Everything None when there are no dots."""
    if sel is not None:
        a = {k: v[sel] for k, v in a.items()}
    n = int(a["zc"].size)
    keys = ("within", "median_rel", "absrel", "mae_m", "rmse_m", "bias_rel", "bias_median_rel", "bias_m", "p90_rel", "p95_rel", "rmse_log", "d1", "d2", "d3")
    if n == 0:
        return dict({"n": 0}, **{k: None for k in keys})
    zc, pc, rel, err, sgn = a["zc"], a["pc"], a["rel"], a["err"], a["sgn"]
    ratio = np.maximum(pc / zc, zc / pc)
    return {"n": n, "within": float((rel <= tol + 1e-9).mean()), "median_rel": float(np.median(rel)), "absrel": float(rel.mean()), "mae_m": float(err.mean()),
            "rmse_m": float(np.sqrt(np.mean((pc - zc) ** 2))), "bias_rel": float(sgn.mean()), "bias_median_rel": float(np.median(sgn)), "bias_m": float(np.mean(pc - zc)),
            "p90_rel": float(np.percentile(rel, 90)), "p95_rel": float(np.percentile(rel, 95)), "rmse_log": float(np.sqrt(np.mean((np.log(pc) - np.log(zc)) ** 2))),
            "d1": float((ratio < DELTAS[0]).mean()), "d2": float((ratio < DELTAS[1]).mean()), "d3": float((ratio < DELTAS[2]).mean())}


def intervals(a, tol, groups, sel=None, boot=BOOT, seed=0):
    """{"within", "mae_m", "absrel": (low, high) or None} for the dots `sel`."""
    if sel is not None:
        a = {k: v[sel] for k, v in a.items()}
        groups = groups[sel]
    one = np.ones(len(groups))
    return {"within": boot_ci(groups, (a["rel"] <= tol + 1e-9).astype(float), one, boot, seed), "mae_m": boot_ci(groups, a["err"], one, boot, seed + 1),
            "absrel": boot_ci(groups, a["rel"], one, boot, seed + 2)}


def by_range(a, tol, range_m, groups, boot=BOOT, seed=0):
    """One row per distance range (the Trainer's: lidar_data.bins_for), by the distance the dot says."""
    ld = _t()[0]
    out = []
    for k, (name, lo, hi) in enumerate(ld.bins_for(range_m)):
        sel = (a["z"] >= lo) & (a["z"] < hi)
        row = {"name": name, "lo": float(lo), "hi": None if not np.isfinite(hi) else float(hi)}
        row.update(metrics(a, tol, sel))
        row["pictures"] = int(len(np.unique(a["pic"][sel]))) if row["n"] else 0
        row["low"] = bool(row["n"]) and (row["n"] < LOW_DOTS or row["pictures"] < LOW_PICS)
        row["ci"] = intervals(a, tol, groups, sel, boot, seed + 10 * (k + 1)) if row["n"] else {}
        out.append(row)
    return out


def fine_profile(a, range_m):
    """The error with its sign in narrow ranges (a geometric ladder between 1 m and the range): {"edges", "n", "median", "q25", "q75", "q10", "q90", "within_med": median |error|}.
    A narrow range with fewer than FINE_MIN dots has None."""
    ld = _t()[0]
    lo = 1.0 if range_m > 5 else ld.DMIN
    edges = np.geomspace(lo, range_m, 13)
    which = np.digitize(a["zc"], edges[1:-1])
    out = {"edges": [float(e) for e in edges], "n": [], "median": [], "q25": [], "q75": [], "q10": [], "q90": [], "median_abs": []}
    for k in range(len(edges) - 1):
        sel = which == k
        n = int(sel.sum())
        out["n"].append(n)
        if n < FINE_MIN:
            for key in ("median", "q25", "q75", "q10", "q90", "median_abs"):
                out[key].append(None)
            continue
        sg = a["sgn"][sel]
        q = np.percentile(sg, [10, 25, 50, 75, 90])
        for key, v in zip(("q10", "q25", "median", "q75", "q90"), q):
            out[key].append(float(v))
        out["median_abs"].append(float(np.median(a["rel"][sel])))
    return out


def tolerance_curve(a, tol):
    """The share of dots within each tolerance from 1 % to 100 % of the distance (and at the chosen one): {"tol": [...], "within": [...]}."""
    rel = np.sort(a["rel"])
    tols = np.unique(np.concatenate([np.geomspace(0.01, 1.0, 60), [float(tol)]]))
    within = np.searchsorted(rel, tols + 1e-9, side="right") / float(rel.size)
    return {"tol": [float(t) for t in tols], "within": [float(w) for w in within]}


def density(a, range_m):
    """How the network's answer (up) goes with the dot's distance (across), both held between 0.3 m and the range: {"edges", "counts" (answer rows, distance columns)}."""
    ld = _t()[0]
    edges = np.linspace(ld.DMIN, range_m, DENSITY + 1)
    counts, _x, _y = np.histogram2d(a["pc"], a["zc"], bins=[edges, edges])
    return {"edges": [float(e) for e in edges], "counts": counts.astype(np.int64)}


def error_histogram(a):
    """The signed error as a share of the distance, from -100 % to +100 % (what lies beyond is counted in the end cells): {"edges", "counts", "beyond": share beyond +-100 %}."""
    sg = a["sgn"]
    edges = np.linspace(-1.0, 1.0, HIST_BINS + 1)
    counts = np.histogram(np.clip(sg, -1.0, 1.0), bins=edges)[0]
    return {"edges": [float(e) for e in edges], "counts": counts.astype(np.int64), "beyond": float((np.abs(sg) > 1.0).mean())}


def position(a, tol):
    """The error across the photo: a grid GRID[0] across and GRID[1] down, each cell with the median error, the share within the tolerance and its number of dots (None where there are
    fewer than CELL_MIN dots); and by thirds, across and down."""
    nx, ny = GRID
    ix = np.minimum((a["x"] * nx).astype(int), nx - 1)
    iy = np.minimum((a["y"] * ny).astype(int), ny - 1)
    med = [[None] * nx for _ in range(ny)]
    within = [[None] * nx for _ in range(ny)]
    count = np.zeros((ny, nx), np.int64)
    for r in range(ny):
        for c in range(nx):
            sel = (ix == c) & (iy == r)
            count[r, c] = int(sel.sum())
            if count[r, c] >= CELL_MIN:
                med[r][c] = float(np.median(a["rel"][sel]))
                within[r][c] = float((a["rel"][sel] <= tol + 1e-9).mean())

    def thirds(coord, names):
        k = np.minimum((coord * 3).astype(int), 2)
        out = []
        for i, name in enumerate(names):
            sel = k == i
            out.append({"name": name, "n": int(sel.sum()), "median_rel": float(np.median(a["rel"][sel])) if sel.sum() >= CELL_MIN else None,
                        "within": float((a["rel"][sel] <= tol + 1e-9).mean()) if sel.sum() >= CELL_MIN else None})
        return out
    return {"nx": nx, "ny": ny, "median_rel": med, "within": within, "count": count, "down": thirds(a["y"], ["top third", "middle third", "bottom third"]),
            "across": thirds(a["x"], ["left third", "middle third", "right third"])}


# ------------------------------------------------------------------------------------------------------------------ along the recording
def pictures_table(dt, tol, names=None):
    """One row per picture with dots (DotTest.frame_rows)."""
    return dt.frame_rows(tol, names)


def concentration(a, tol, share=0.1):
    """How much of the failure sits in a few pictures: the worst `share` of the pictures (by the number of dots outside the tolerance) hold what share of all such dots.
    -> {"pictures", "worst_pictures", "failed_share" (of the dots outside the tolerance, held by those pictures), "dots_share" (of all dots), "failed"} or None when nothing failed."""
    out = a["rel"] > tol + 1e-9
    if not out.any():
        return None
    pics, inv = np.unique(a["pic"], return_inverse=True)
    failed = np.bincount(inv, weights=out.astype(float), minlength=len(pics))
    total = np.bincount(inv, minlength=len(pics))
    k = max(1, int(round(len(pics) * share)))
    top = np.argsort(-failed, kind="stable")[:k]
    return {"pictures": int(len(pics)), "worst_pictures": int(k), "failed_share": float(failed[top].sum() / failed.sum()), "dots_share": float(total[top].sum() / total.sum()),
            "failed": int(failed.sum())}


def halves(a, tol):
    """The share within the tolerance in the first and in the second half of the recording's pictures: {"first", "second", "n_first", "n_second"} or None."""
    pics = np.unique(a["pic"])
    if len(pics) < 10:
        return None
    cut = pics[len(pics) // 2]
    f, s = a["pic"] < cut, a["pic"] >= cut
    if not f.any() or not s.any():
        return None
    return {"first": float((a["rel"][f] <= tol + 1e-9).mean()), "second": float((a["rel"][s] <= tol + 1e-9).mean()), "n_first": int(f.sum()), "n_second": int(s.sum())}


# ------------------------------------------------------------------------------------------------------------------ what the network file says
def coverage(h, bins):
    """The share of the training dots in each range of `bins` ([(name, lo, hi)]), from the histogram the network file kept: {name: share}.  {} when it kept none."""
    hist = ((h or {}).get("trained") or {}).get("histogram") or {}
    edges, counts = hist.get("edges"), hist.get("counts")
    if not edges or not counts or not sum(counts):
        return {}
    total = float(sum(counts))
    return {name: sum(c for e, c in zip(edges, counts) if lo <= e < hi) / total for name, lo, hi in bins}


def training_info(h, bins):
    """What the network file records about itself, for the report.  None when `h` is None (no file, or a header that could not be read)."""
    if not h:
        return None
    tr = h.get("trained") or {}
    split = tr.get("split") or {}
    sc = h.get("scores") or {}
    out = {"size": h.get("size"), "params": h.get("params"), "input": h.get("input"), "native": h.get("native_size"), "range_m": h.get("range_m"), "created": h.get("created"),
           "epochs": tr.get("epochs"), "best_epoch": tr.get("best_epoch"), "batch": tr.get("batch"), "lr": tr.get("lr"), "device": tr.get("device"), "torch": tr.get("torch"),
           "frames_train": tr.get("frames_train"), "frames_val": tr.get("frames_val"), "hidden_dots": tr.get("hidden_dots"), "seed": tr.get("seed"),
           "split_mode": split.get("mode_used") or split.get("mode"), "val_sessions": list(split.get("val_sessions") or []), "split_note": split.get("note") or "",
           "median_rel": sc.get("dist_median_err"), "within_20": sc.get("dist_within_20"), "mae_m": sc.get("dist_mae_m"),
           "by_range": {b.get("name"): b for b in (h.get("by_range") or []) if b.get("name")}, "baseline": list(h.get("baseline") or []), "coverage": coverage(h, bins)}
    return out


def box_numbers_at_training(h):
    """The box-by-box judgement kept in the network file (held-out boxes with a confirmed distance: the network, plain interpolation, the geo models), with an interval for each share.
    None when the file has none.  The boxes are not independent (several in a picture), so the Wilson interval here is the narrowest the numbers could have."""
    bx = ((h or {}).get("trained") or {}).get("boxes")
    if not bx or not bx.get("methods"):
        return None
    out = {"n_boxes": bx.get("n_boxes"), "n_frames": bx.get("n_frames"), "range_m": bx.get("range_m"), "notes": list(bx.get("notes") or []), "methods": []}
    for m in bx["methods"]:
        n = int(m.get("n") or 0)
        row = {"name": m.get("name"), "kind": m.get("kind"), "n": n, "median_rel": m.get("median_rel"), "within_10": m.get("within_10"), "within_20": m.get("within_20"), "mae_m": m.get("mae_m")}
        for key in ("within_10", "within_20"):
            row["ci_" + key] = wilson(round(row[key] * n), n) if n and row[key] is not None else None
        out["methods"].append(row)
    return out


# ------------------------------------------------------------------------------------------------------------------ the box test on this recording
def run_rows(an, settings):
    """The judged boxes of a run (annotator_analysis.Analysis) with the Analyse tab's rules: dicts with frame (from 1), cls, key (frame and box, for pairing), passed, off (|LiDAR - model| /
    model), abs_m, lidar_median (m, or None)."""
    aa = _aa()
    m = settings.method
    out = []
    for r in aa.rows(an, settings):
        res = r[f"{m}_result"]
        if res not in ("pass", "fail"):
            continue
        out.append({"frame": r["frame"], "cls": r["class"], "key": (r["frame"], round(r["x1"]), round(r["y1"]), round(r["x2"]), round(r["y2"])), "passed": res == "pass",
                    "off": r[f"{m}_off_pct"] / 100.0, "abs_m": abs(r[f"{m}_m"] - r["predicted_m"]), "lidar_median": r["median_m"]})
    return out


def _share(rows, groups_of, boot, seed):
    n = len(rows)
    k = sum(1 for r in rows if r["passed"])
    ci = boot_ci(groups_of(rows), [1.0 if r["passed"] else 0.0 for r in rows], np.ones(n), boot, seed) if n else None
    return {"n": n, "passed": k, "pass": (k / n) if n else None, "ci": ci}


def run_numbers(name, an, settings, boot=BOOT, seed=0):
    """One run of the window in numbers: the boxes judged, the share that pass (with an interval), the error, and the pass share by class and by distance (the LiDAR's, in the Analyse tab's
    six ranges)."""
    aa = _aa()
    rows = run_rows(an, settings)
    block = block_for(an.analysed)

    def groups_of(rs):
        return np.array([(r["frame"] - 1) // block for r in rs], int)
    out = {"name": name, "frames": an.analysed, "finished": bool(an.finished), "method": aa.METHOD_NAMES[settings.method], "rows": rows}
    out.update(_share(rows, groups_of, boot, seed))
    out["median_off"] = float(np.median([r["off"] for r in rows])) if rows else None
    out["mean_abs_m"] = float(np.mean([r["abs_m"] for r in rows])) if rows else None
    out["by_class"] = []
    for k, cls in enumerate(sorted({r["cls"] for r in rows})):
        sub = [r for r in rows if r["cls"] == cls]
        row = {"name": cls, "low": len(sub) < 10, "median_off": float(np.median([r["off"] for r in sub]))}
        row.update(_share(sub, groups_of, boot, seed + 100 + k))
        out["by_class"].append(row)
    out["by_band"] = []
    for k, (lo, hi) in enumerate(aa.BANDS):
        sub = [r for r in rows if r["lidar_median"] is not None and r["lidar_median"] >= lo and (hi is None or r["lidar_median"] < hi)]
        row = {"name": aa.band_label(lo, hi), "low": 0 < len(sub) < 10}
        row.update(_share(sub, groups_of, boot, seed + 200 + k))
        out["by_band"].append(row)
    return out


def paired(a, b, boot=BOOT, seed=0):
    """Two runs on the boxes they share (the same photo and box): how many of those boxes each passes, and how much more of them `a` passes than `b` (with an interval).
    None when they share fewer than BOX_MIN boxes."""
    by_b = {r["key"]: r for r in b["rows"]}
    both = [(r, by_b[r["key"]]) for r in a["rows"] if r["key"] in by_b]
    if len(both) < BOX_MIN:
        return None
    block = block_for(max(a["frames"], b["frames"]))
    groups = np.array([(ra["frame"] - 1) // block for ra, _rb in both], int)
    pa = np.array([1.0 if ra["passed"] else 0.0 for ra, _rb in both])
    pb = np.array([1.0 if rb["passed"] else 0.0 for _ra, rb in both])
    return {"a": a["name"], "b": b["name"], "n": len(both), "a_pass": float(pa.mean()), "b_pass": float(pb.mean()), "diff": float((pa - pb).mean()),
            "ci": boot_ci(groups, pa - pb, np.ones(len(both)), boot, seed), "a_only": int(((pa == 1) & (pb == 0)).sum()), "b_only": int(((pa == 0) & (pb == 1)).sum())}


def box_section(h, runs, settings, network_label="", boot=BOOT, seed=0):
    """{"training": box_numbers_at_training or None, "runs": [run_numbers], "paired": [paired: the network against each other run], "network": the network's run or None}."""
    out = {"training": box_numbers_at_training(h), "runs": [], "paired": [], "network": None}
    if not runs or settings is None:
        return out
    for k, (name, an) in enumerate(runs):
        out["runs"].append(run_numbers(name, an, settings, boot, seed + 1000 * k))
    mine = next((r for r in out["runs"] if network_label and r["name"].startswith(network_label)), None)
    out["network"] = mine["name"] if mine else None
    if mine:
        for k, r in enumerate(out["runs"]):
            if r is not mine:
                p = paired(mine, r, boot, seed + 77 + k)
                if p:
                    out["paired"].append(p)
    return out


# ------------------------------------------------------------------------------------------------------------------ the whole report
def file_info(path):
    """What identifies a file, for the end of the report: {"name", "size", "modified", "sha256" (the first 16 characters)}, or None when it cannot be read."""
    import hashlib
    import os
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        st = os.stat(path)
    except OSError:
        return None
    return {"name": os.path.basename(path), "size": int(st.st_size), "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)), "sha256": h.hexdigest()[:16]}


def build(dt, tol, header=None, runs=(), settings=None, names=None, now=None, boot=BOOT, seed=0, model_file=None, version=""):
    """The numbers and words of the report for dot test `dt` at tolerance `tol`.  header: the network file's header (lidar_model.read_header) or None.  runs: [(name, Analysis)] of the window's
    box test runs on this session; settings: their annotator_analysis.Settings.  names: the pictures' file names.  model_file: file_info of the network file; version: the program's.  -> rep (a dict)."""
    ld = _t()[0]
    a = dt.arrays()
    bins_all = ld.bins_for(dt.range_m)
    rep = {"session": dt.session_name, "network": dt.label, "tol": float(tol), "range_m": float(dt.range_m), "pictures": int(dt.n_pictures), "pictures_with_dots": int(dt.analysed()),
           "made": now or time.strftime("%Y-%m-%d %H:%M"), "folder": dt.folder, "empty": a is None, "boot": int(boot), "model_file": model_file, "version": version,
           "settings": None if settings is None else {"conf": settings.conf, "tol": settings.tol, "method": settings.method}}
    rep["training"] = training_info(header, bins_all)
    rep["boxes"] = box_section(header, runs, settings, dt.label, boot, seed)
    if a is None:
        rep.update(dots=0, overall=None, ranges=[], findings=[], next_steps=[], worst=[], best=[])
        rep["caveats"] = caveats(rep)
        return rep
    rep["dots"] = int(a["zc"].size)
    rep["unanswered"] = int(dt.unanswered_total())
    rep["block"] = block_for(rep["pictures_with_dots"])
    groups = (a["pic"] // rep["block"]).astype(np.int64)
    rep["overall"] = metrics(a, tol)
    rep["overall"]["ci"] = intervals(a, tol, groups, None, boot, seed)
    rep["at_range_limit"] = float((a["z"] >= dt.range_m).mean())
    rep["ranges"] = by_range(a, tol, dt.range_m, groups, boot, seed + 100)
    cov = (rep["training"] or {}).get("coverage") or {}
    held = (rep["training"] or {}).get("by_range") or {}
    for row in rep["ranges"]:
        row["train_share"] = cov.get(row["name"])
        row["train_median_rel"] = (held.get(row["name"]) or {}).get("median_rel")
        row["train_n"] = (held.get(row["name"]) or {}).get("n")
    rep["fine"] = fine_profile(a, dt.range_m)
    rep["curve"] = tolerance_curve(a, tol)
    rep["density"] = density(a, dt.range_m)
    rep["histogram"] = error_histogram(a)
    rep["position"] = position(a, tol)
    rows = pictures_table(dt, tol, names)
    rep["series"] = rows
    rep["worst"] = dt.worst(tol, 6, names)
    import wb_testing_lidar as wtl
    rep["best"] = sorted([r for r in rows if r["dots"] >= wtl.MIN_DOTS], key=lambda r: (-r["within"], r["median_rel"]))[:4]
    rep["concentration"] = concentration(a, tol)
    rep["halves"] = halves(a, tol)
    rep["findings"] = findings(rep)
    rep["next_steps"] = next_steps(rep)
    rep["caveats"] = caveats(rep)
    return rep


# ------------------------------------------------------------------------------------------------------------------ the words
def _adequate(rows):
    return [r for r in rows if r["n"] and not r["low"]]


def _direction(x):
    return NEAR if x < 0 else FAR


def findings(rep):
    """What the numbers say, in sentences, by fixed rules.  A rule that does not apply says nothing."""
    out = []
    o, tol = rep["overall"], rep["tol"]
    ci = (o.get("ci") or {}).get("within")
    s = f"{pct(o['within'], 0)} of the {o['n']:,} dots are within ±{tol_text(tol)} of the LiDAR distance"
    s += f" ({pct(ci[0], 0)} to {pct(ci[1], 0)} when blocks of {rep['block']} neighbouring pictures are resampled)" if ci else ""
    out.append(s + f". The median error is {pct(o['median_rel'])} of the distance, the mean error {o['mae_m']:.2f} m, and 9 dots in 10 are within {pct(o['p90_rel'], 0)}.")
    if rep.get("unanswered"):
        out.append(f"{rep['unanswered']:,} more dots ({pct(rep['unanswered'] / (rep['unanswered'] + rep['dots']), 0)} of all the dots of the session) fall where the network says \"insufficient LiDAR support\": "
                   "it gave no distance there, so they are in none of the numbers above. A network can lower its error by blanking more, so read this share with the error.")
    good = _adequate(rep["ranges"])
    if len(good) >= 2:
        best = min(good, key=lambda r: r["median_rel"])
        worst = max(good, key=lambda r: r["median_rel"])
        if worst["median_rel"] >= 1.5 * best["median_rel"] and worst["median_rel"] - best["median_rel"] >= 0.02:
            times = f", {worst['median_rel'] / best['median_rel']:.1f} times as large" if best["median_rel"] > 0 else ""
            out.append(f"The error depends on distance: the median is smallest at {best['name']} ({pct(best['median_rel'])}) and largest at {worst['name']} ({pct(worst['median_rel'])}){times}.")
        else:
            lo, hi = min(r["median_rel"] for r in good), max(r["median_rel"] for r in good)
            out.append(f"The error hardly depends on distance: the median is between {pct(lo)} and {pct(hi)} in every range that has enough dots.")
    ob = o["bias_median_rel"]
    signed = [r for r in good if abs(r["bias_median_rel"]) >= 0.03]
    same = [r for r in signed if np.sign(r["bias_median_rel"]) == np.sign(ob)] if abs(ob) >= 0.02 else []
    if abs(ob) >= 0.02 and len(same) >= 2:
        out.append(f"The network leans one way: over all dots its answer is {_direction(ob)} than the LiDAR by a median {pct(abs(ob))} of the distance, and the same holds in "
                   f"{len(same)} ranges ({', '.join(r['name'] for r in same)}).")
    elif abs(ob) >= 0.02:
        out.append(f"Over all dots the network's answer is {_direction(ob)} than the LiDAR by a median {pct(abs(ob))} of the distance, but not in the same way in every range.")
    pos = rep["position"]
    for key, names in (("down", ("top third", "bottom third")), ("across", ("left third", "right third"))):
        cells = [c for c in pos[key] if c["median_rel"] is not None]
        if len(cells) >= 2:
            hi, lo = max(cells, key=lambda c: c["median_rel"]), min(cells, key=lambda c: c["median_rel"])
            if hi["median_rel"] >= 1.3 * lo["median_rel"] and hi["median_rel"] - lo["median_rel"] >= 0.02:
                out.append(f"The error depends on where the dot is in the photo: the median is {pct(hi['median_rel'])} in the {hi['name']} and {pct(lo['median_rel'])} in the {lo['name']}.")
    c = rep.get("concentration")
    if c and c["pictures"] >= 10 and c["failed_share"] >= 0.25 and c["failed_share"] >= 2 * c["dots_share"]:
        out.append(f"The failures are concentrated: the worst {c['worst_pictures']} pictures ({pct(c['worst_pictures'] / c['pictures'], 0)} of them) hold {pct(c['failed_share'], 0)} of the dots outside the "
                   f"tolerance, though they hold only {pct(c['dots_share'], 0)} of all dots.")
    hv = rep.get("halves")
    if hv and abs(hv["first"] - hv["second"]) >= 0.08:
        better, worse = ("first", "second") if hv["first"] > hv["second"] else ("second", "first")
        out.append(f"The network does better in the {better} half of the recording ({pct(hv[better], 0)} within the tolerance) than in the {worse} half ({pct(hv[worse], 0)}): "
                   "look for a change of scene or light.")
    t = rep.get("training")
    if t and t.get("median_rel") is not None and o["median_rel"] is not None:
        then, now = t["median_rel"], o["median_rel"]
        if now >= 1.5 * then and now - then >= 0.02:
            out.append(f"At training the network's median error at the dots it was held out on was {pct(then)}; on this recording it is {pct(now)}. This recording differs from what it trained on "
                       "(scene, light or range), or the held-out dots were easier.")
        else:
            out.append(f"At training the network's median error at its held-out dots was {pct(then)}; on this recording it is {pct(now)}.")
    base = next((b for b in (t or {}).get("baseline", []) if b.get("keep") == 1.0), None) if t else None
    if base and base.get("median_rel") is not None:
        out.append(f"For comparison, plain interpolation of the other LiDAR dots (no network) scored a median error of {pct(base['median_rel'])} at training with every dot kept.")
    for r in good:
        if r.get("train_share") is not None and r["train_share"] < 0.05 and r["median_rel"] >= 1.5 * o["median_rel"]:
            out.append(f"Few training dots lay at {r['name']} ({pct(r['train_share'])} of them) and the error is largest there ({pct(r['median_rel'])}).")
    if rep["at_range_limit"] >= 0.02:
        out.append(f"{pct(rep['at_range_limit'], 0)} of the dots are at or beyond the {rep['range_m']:g} m range: the network is held to it, so the error there says little.")
    return out


def next_steps(rep):
    """What to work on next, from the same numbers, most useful first."""
    out = []
    good = _adequate(rep["ranges"])
    o = rep["overall"]
    if len(good) >= 2:
        worst = max(good, key=lambda r: r["median_rel"])
        if worst["median_rel"] >= 1.5 * o["median_rel"] and worst["median_rel"] - o["median_rel"] >= 0.02:
            s = f"Look at {worst['name']}: the median error there is {pct(worst['median_rel'])}, against {pct(o['median_rel'])} for all dots."
            if worst.get("train_share") is not None:
                s += f" Only {pct(worst['train_share'])} of the training dots lay in that range; more recordings with things at that distance are the first thing to try."
            out.append(s)
    ob = o["bias_median_rel"]
    if abs(ob) >= 0.02:
        out.append(f"The network answers {_direction(ob)} than the LiDAR by {pct(abs(ob))} of the distance (median). A lean that keeps its sign over several ranges can point at what the network learned "
                   "about scale (the rig's height and tilt, the lens) rather than at noise: recordings from another height or tilt would show whether that is the cause.")
    pos = rep["position"]
    spread = [c for key in ("down", "across") for c in pos[key] if c["median_rel"] is not None]
    if spread and max(c["median_rel"] for c in spread) >= 1.3 * min(c["median_rel"] for c in spread) and max(c["median_rel"] for c in spread) - min(c["median_rel"] for c in spread) >= 0.02:
        out.append("The error changes across the photo. Check the LiDAR-to-camera calibration near the edges (a small mismatch there moves dots onto the wrong part of the map), and that the "
                   "training recordings put objects in all parts of the picture.")
    c = rep.get("concentration")
    if c and c["failed_share"] >= 0.25 and c["failed_share"] >= 2 * c["dots_share"]:
        out.append(f"Open the worst pictures (pictures section): {pct(c['failed_share'], 0)} of the failures are in {c['worst_pictures']} of them. Decide for each whether the network or the LiDAR is wrong "
                   "(glass, thin things, a moving object, a calibration that slipped).")
    low = [r["name"] for r in rep["ranges"] if r.get("low")]
    if low:
        out.append(f"Ranges with too few dots or pictures to trust: {', '.join(low)}. Record more there before reading anything into their numbers.")
    bx = rep["boxes"]
    if bx["paired"]:
        worse = [p for p in bx["paired"] if p["ci"] and p["ci"][1] < 0]
        better = [p for p in bx["paired"] if p["ci"] and p["ci"][0] > 0]
        for p in better:
            out.append(f"On the {p['n']} boxes it shares with {p['b']}, the network passes {pct(p['a_pass'], 0)} and {p['b']} {pct(p['b_pass'], 0)}: {100 * p['diff']:+.0f} points, "
                       f"interval {100 * p['ci'][0]:+.0f} to {100 * p['ci'][1]:+.0f}. The recording supports the network being better.")
        for p in worse:
            out.append(f"On the {p['n']} boxes it shares with {p['b']}, the network passes {pct(p['a_pass'], 0)} and {p['b']} {pct(p['b_pass'], 0)}: {100 * p['diff']:+.0f} points, "
                       f"interval {100 * p['ci'][0]:+.0f} to {100 * p['ci'][1]:+.0f}. The recording supports {p['b']} being better.")
    out.append("Test again on a recording made on another day or in another place: the pictures of one recording look alike, so a good score on one may not carry over.")
    return out


def caveats(rep):
    """What the reader must know to trust (or not trust) the numbers."""
    out = ["The LiDAR is the reference, and it has errors of its own (timing against the camera, the calibration, glass and thin things). The report measures how far the network is from the LiDAR, "
           "not from the truth."]
    if rep.get("empty"):
        out.append("There are no LiDAR dots to compare with: the session has no depth pictures, or the network gave no maps for them.")
        return out
    out.append(f"Dots and answers are held between 0.3 m and the maximum range ({rep['range_m']:g} m) before they are compared, as everywhere in the LiDAR work; a dot beyond the range counts as at the range.")
    out.append(f"{rep['pictures_with_dots']} of the session's {rep['pictures']} pictures had dots and a map; the others are not in any number.")
    out.append(f"Intervals come from resampling blocks of {rep['block']} neighbouring pictures {rep['boot']} times (middle 95 %). Pictures a moment apart are nearly the same picture, so even this interval "
               "says only how much a few pictures swing the number, not how another place or day would score.")
    t = rep.get("training")
    if t and t.get("val_sessions"):
        if rep["session"] in t["val_sessions"]:
            out.append("This recording was one of those held out when the network was trained, so it is a fair test.")
        else:
            out.append(f"The network file lists the recordings it was tested on ({', '.join(t['val_sessions'])}); this one, {rep['session']}, is not among them. If it was one the network trained on, "
                       "the numbers are better than they should be.")
    else:
        out.append("The network file does not say which recordings it trained on, so the report cannot tell whether this one was among them. Test on a recording the network has not seen: "
                   "the dots of one it trained on are answers it has seen.")
    if rep["boxes"]["training"] and any(m["kind"] == "geo" for m in rep["boxes"]["training"]["methods"]):
        out.append("A geo model has its own validation split: it may have been trained on some of the boxes in the training-time table, so its numbers there can be better than on boxes it has never seen.")
    if rep["boxes"]["runs"]:
        out.append("The box test on this recording uses the LiDAR inside the box as the reference (the Analyse tab's rule), not a distance a person confirmed. Boxes with too few LiDAR returns or "
                   "no distance are left out.")
    return out
