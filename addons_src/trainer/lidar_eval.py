"""lidar_eval.py - the LiDAR network, plain interpolation and the geo models judged box by box against the distances a person confirmed.  numpy and Pillow only (the network's maps
come in from outside), so everything here is tested without PyTorch.

The question: for a box that has a confirmed distance, how close does each way of guessing come?
    "LiDAR network"                    the median of the network's depth map over the middle half of the box (the network sees the picture only)
    "dots around the box"              plain interpolation: the four nearest LiDAR dots that are NOT inside the box, weighted by 1 / distance^2 in pixels, asked at a grid of
                                       places over the middle half of the box and taken as the median.  It shows what looking at the LiDAR around a box tells, without looking in it.
    a geo model (.opdm)                the model's answer for the box and its class (it never sees the picture or the LiDAR)
The boxes are those of the held-out annotated frames that have a confirmed distance pick (a suggestion nobody confirmed is not one).  A geo model has its own validation split, so it may have
been trained on some of these boxes; the report says so.  Both numbers are held between 0.3 m and the maximum range before they are compared, as everywhere in the LiDAR work.
"""
import os
import sys

import numpy as np

import lidar_data as ld

MIDDLE = 0.5                          # the middle half of a box (half its width, half its height) is what is asked
GRID = 7                              # the places asked of the interpolation: up to 7 x 7 over the middle half of the box
NET = "LiDAR network"
AROUND = "dots around the box"


# ---------------------------------------------------------------- the boxes
def box_rows(data, frames, assign, side="val"):
    """The boxes with a confirmed distance of the annotated frames on `side` ("val" = held out): rows that can be written to frames.json.
    Each: frame, k (its place among the frame's boxes), cls (the class name), cx, cy, w, h (the box, 0 to 1), truth (metres) and u, v (where the pick was made)."""
    names = list(data.classes)
    rows = []
    for f in frames:
        if assign.get(f.id) != side or not f.annotated:
            continue
        boxes = data.get_boxes(f.id)
        picks = data.get_distances(f.id, len(boxes))
        for k, ((cls, xc, yc, w, h), pick) in enumerate(zip(boxes, picks)):
            try:
                d = float((pick or {}).get("distance_m"))
            except (TypeError, ValueError):
                continue
            if not d > 0:
                continue
            rows.append({"frame": f.id, "k": k, "cls": names[cls] if 0 <= cls < len(names) else str(cls), "cx": float(xc), "cy": float(yc), "w": float(w), "h": float(h),
                         "truth": d, "u": (pick or {}).get("u"), "v": (pick or {}).get("v")})
    return rows


def xyxy_of(row, W, H):
    """The box of a row in the pixels of a W x H picture: (x0, y0, x1, y1)."""
    return ((row["cx"] - row["w"] / 2) * W, (row["cy"] - row["h"] / 2) * H, (row["cx"] + row["w"] / 2) * W, (row["cy"] + row["h"] / 2) * H)


def middle_of(box, share=MIDDLE):
    """The middle `share` of a box (x0, y0, x1, y1), as a box."""
    x0, y0, x1, y1 = box
    cx, cy, w, h = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) * share, (y1 - y0) * share
    return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2


# ---------------------------------------------------------------- one answer per box
def answer_from_map(m, row, W, H, share=MIDDLE):
    """The median of a depth map m (h, w) in metres over the cells that the middle of the box touches (at least one cell).  NaN when there is nothing finite there."""
    h, w = m.shape[:2]
    x0, y0, x1, y1 = middle_of(xyxy_of(row, W, H), share)
    c0, c1 = int(np.floor(x0 * w / W)), int(np.ceil(x1 * w / W))
    r0, r1 = int(np.floor(y0 * h / H)), int(np.ceil(y1 * h / H))
    c0, r0 = max(0, min(c0, w - 1)), max(0, min(r0, h - 1))
    c1, r1 = max(c0 + 1, min(c1, w)), max(r0 + 1, min(r1, h))
    cut = np.asarray(m, float)[r0:r1, c0:c1]
    cut = cut[np.isfinite(cut)]
    return float(np.median(cut)) if cut.size else float("nan")


def answer_from_dots(u, v, z, row, W, H, share=MIDDLE, k=4, min_dots=3):
    """Plain interpolation for a box: the dots (u, v, z) that are not inside the box fill in the middle of the box (the median over a grid of places there).  NaN with fewer than
    `min_dots` dots outside the box."""
    x0, y0, x1, y1 = xyxy_of(row, W, H)
    u, v, z = np.asarray(u, float), np.asarray(v, float), np.asarray(z, float)
    out = ~((u >= x0) & (u <= x1) & (v >= y0) & (v <= y1))
    if int(out.sum()) < min_dots:
        return float("nan")
    mx0, my0, mx1, my1 = middle_of((x0, y0, x1, y1), share)
    gu, gv = np.meshgrid(np.linspace(mx0, mx1, GRID), np.linspace(my0, my1, GRID))
    est = ld.interpolate_at(u[out], v[out], z[out], gu.ravel(), gv.ravel(), k=k)
    est = est[np.isfinite(est)]
    return float(np.median(est)) if est.size else float("nan")


def load_geo(paths, lib_dir=None):
    """The geo models in `paths`: -> ([(name, model)], [notes]).  A file that holds a pickle (gradient boosting) is not opened, a file that cannot be read is left out, and each
    says why in the notes.  The reader (distance_geo, the Annotator's) is found through lib_dir."""
    notes, out = [], []
    if not paths:
        return out, notes
    if lib_dir and lib_dir not in sys.path:
        sys.path.insert(0, lib_dir)
    try:
        import distance_geo as dg
    except ImportError:
        return out, ["the geo models could not be read here (distance_geo was not found), so they are not in the comparison"]
    for p in paths:
        name = os.path.splitext(os.path.basename(p))[0]
        try:
            if dg.needs_trust(p):
                notes.append(f"{name}: not opened, the file holds a pickle (a pickle can run code when it is read; open it in the Annotator if you trust it)")
                continue
            out.append((name, dg.load(p)))
        except Exception as e:  # noqa: BLE001
            notes.append(f"{name}: could not be read ({type(e).__name__}: {e})")
    return out, notes


def geo_answers(model, rows, sizes):
    """The model's answers for the rows (NaN for a class it does not know).  sizes = {frame id: (W, H)}."""
    out = np.full(len(rows), np.nan)
    groups = {}
    for i, r in enumerate(rows):
        groups.setdefault(tuple(sizes[r["frame"]]), []).append(i)
    for (W, H), idx in groups.items():
        xyxy = [xyxy_of(rows[i], W, H) for i in idx]
        out[idx] = model.predict_named(np.array(xyxy, float), W, H, [rows[i]["cls"] for i in idx])
    return out


# ---------------------------------------------------------------- the whole judgement
def evaluate(rows, frames, range_m, geo_paths=(), net_map=None, lib_dir=None, reader=ld.read_depth_mm, share=MIDDLE):
    """Judges the boxes `rows` (box_rows) on the held-out `frames` (lidar_data.Frame) against their confirmed distances.
    net_map(frame) -> the network's depth map (h, w) in metres for that frame, or None when there is no network (the plain-interpolation size).
    -> {"n_boxes", "n_frames", "range_m", "methods": [{"name", "kind", "n", "scores"}], "notes": [...], "by_box": [{frame, k, cls, truth, <method name>: answer ...}]}, the methods in the
    order: the network, the dots around the box, then each geo model."""
    by_id = {f.id: f for f in frames}
    rows = [r for r in rows if r["frame"] in by_id]
    sizes = {f.id: (f.width, f.height) for f in frames}
    notes = []
    truth = np.array([r["truth"] for r in rows], float)
    answers = {}
    if net_map is not None and rows:
        cache = {}
        col = []
        for r in rows:
            f = by_id[r["frame"]]
            if f.id not in cache:
                cache[f.id] = net_map(f)
            m = cache[f.id]
            col.append(float("nan") if m is None else answer_from_map(m, r, f.width, f.height, share))
        answers[NET] = ("network", np.array(col))
    if rows:
        dots, col = {}, []
        for r in rows:
            f = by_id[r["frame"]]
            if f.id not in dots:
                dots[f.id] = ld.dots_of(reader(f.depth))
            col.append(answer_from_dots(*dots[f.id], r, f.width, f.height, share))
        answers[AROUND] = ("interpolation", np.array(col))
    models, geo_notes = load_geo(geo_paths, lib_dir)
    notes += geo_notes
    for name, model in models:
        answers[name] = ("geo", geo_answers(model, rows, sizes) if rows else np.array([]))
    methods = []
    for name, (kind, ans) in answers.items():
        methods.append({"name": name, "kind": kind, "n": int(np.isfinite(ans).sum()), "scores": ld.score_dots(ans, truth, range_m)})
    by_box = []
    for i, r in enumerate(rows):
        d = {"frame": r["frame"], "k": r["k"], "cls": r["cls"], "truth": r["truth"]}
        d.update({name: (None if not np.isfinite(ans[i]) else round(float(ans[i]), 3)) for name, (_k, ans) in answers.items()})
        by_box.append(d)
    return {"n_boxes": len(rows), "n_frames": len({r["frame"] for r in rows}), "range_m": float(range_m), "methods": methods, "notes": notes, "by_box": by_box}


def compact(res):
    """The judgement without the box-by-box answers: what goes into result.json and into the model file's header."""
    if not res:
        return None
    return {"n_boxes": res["n_boxes"], "n_frames": res["n_frames"], "range_m": res["range_m"], "notes": list(res.get("notes", [])),
            "methods": [{"name": m["name"], "kind": m["kind"], "n": m["n"], "median_rel": m["scores"].get("median_rel"), "within_10": m["scores"].get("within_10"),
                         "within_20": m["scores"].get("within_20"), "mae_m": m["scores"].get("mae_m")} for m in res["methods"]]}


# ---------------------------------------------------------------- words
def boxes_text(res):
    """Lines for the log: how many boxes, one row per way of guessing (all ranges), then the error in each range for each, and the caveats."""
    if not res or not res.get("n_boxes"):
        return ["No held-out box has a confirmed distance, so there is nothing to compare box by box. Boxes with a distance picked in the Annotator, on frames held out here, would be."]
    out = [f"Box by box: {res['n_boxes']:,} held-out boxes with a confirmed distance, in {res['n_frames']:,} frames (each way of guessing answers the middle half of the box; "
           f"distances and answers are held to {res['range_m']:g} m):"]
    width = max(len(m["name"]) for m in res["methods"])
    for m in res["methods"]:
        s = m["scores"]
        if s.get("n"):
            out.append(f"  {m['name']:<{width}}  {s['n']:>5} boxes: median error {100 * s['median_rel']:.1f} %, {100 * s['within_10']:.0f} % within 10 %, {100 * s['within_20']:.0f} % within 20 %, "
                       f"mean {s['mae_m']:.2f} m")
        else:
            out.append(f"  {m['name']:<{width}}      0 boxes answered")
    for m in res["methods"]:
        if m["scores"].get("n"):
            out.append(f"  {m['name']} by range:")
            out += ld.scores_text(m["scores"], "    ")
    out += ["  " + n for n in res.get("notes", [])]
    if any(m["kind"] == "geo" for m in res["methods"]):
        out.append("  A geo model has its own validation split: it may have been trained on some of these boxes, so its error here can be smaller than on boxes it has never seen.")
    return out


def box_verdict(res):
    """One line per other way of guessing: is the network's median error at the boxes smaller?  [] when there is no network or no box."""
    if not res:
        return []
    by = {m["name"]: m for m in res.get("methods", [])}
    net = by.get(NET)
    if not net or not net["scores"].get("n"):
        return []
    mine = net["scores"]["median_rel"]
    out = []
    for m in res["methods"]:
        if m["name"] == NET or not m["scores"].get("n"):
            continue
        other = m["scores"]["median_rel"]
        out.append(f"the network, given only the picture: {100 * mine:.1f} %; {m['name']}: {100 * other:.1f} %  ->  the network is " + ("better" if mine < other else "not better"))
    return out
