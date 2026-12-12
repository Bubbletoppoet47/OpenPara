"""lidar_maps.py - where in the picture the LiDAR network is wrong: maps of the held-out error (and of the bias, the gap to the training error and the number of dots behind each cell),
drawn as pictures and kept as numbers.  Needs only NumPy and Pillow (the training job gives it the dots lidar_net.collect_dots read, the same ones the diagnostic reads).

What a run writes into its folder (all of it from the best epoch's network, the one in the model file):
    error_map.png    the median relative error |answer - truth| / truth of the held-out dots in each cell of the picture, darker = worse
    bias_map.png     the median of (answer - truth) / truth: blue = the network answers too near, orange = too far
    gap_map.png      the held-out error minus the training error of the same cell (in points): where it does well on the pictures it trained on and worse on new ones
    count_map.png    how many held-out dots stand behind each cell; a cell with fewer than MIN_DOTS is grey in every map
    examples.png     EXAMPLES held-out pictures, evenly spaced through the pictures the run scores: the picture | its dots coloured by error | the network's depth map
    examples.json    which pictures they are
    maps.csv         the numbers behind the maps, one line per cell and side (held out, training), percentages
    maps.npz         the same as arrays ((GRID_H, GRID_W): n, median, mean, bias, within_10, within_20, and gap) with the grid, the scales and the settings; fractions, not percentages
    dots_heldout.npz, dots_train.npz   only when asked (a sweep does): every dot as read - frame, cell, fu, fv, true, pred, level - and the id of each frame, to draw any other map

The grid is the same for every run (GRID_W x GRID_H cells, each 1/GRID_W of the picture's width and 1/GRID_H of its height) and so are the colour scales (ERR_MAX, BIAS_MAX, GAP_MAX), so the
maps of two runs, two sizes or two data sets can be put side by side and read by eye; a run's own network size does not matter.  The dots are the run's held-out dots (all of them unless a
picture had more than the diagnostic's cap), which are the pictures its Score on picks: runs with a different Score on score different pictures.
Nothing here is weighted.  Errors are relative with the distances held between lidar_data.DMIN and the range, as everywhere in the Trainer.
"""
import csv
import json
import os

import numpy as np

GRID_W, GRID_H = 16, 12              # cells across and down
MIN_DOTS = 30                        # a cell with fewer dots than this is not trusted: no value, grey
ERR_MAX = 0.40                       # the darkest end of the error maps: 40 % or more
BIAS_MAX = 0.30                      # the ends of the bias maps: 30 % too near / 30 % too far, or more
GAP_MAX = 0.15                       # the dark end of the gap maps: 15 points or more
EXAMPLES = 6                         # pictures in examples.png
CELL_PX = 40                         # one cell of a full-size map, in pixels
FILES = ("error_map.png", "bias_map.png", "gap_map.png", "count_map.png", "examples.png", "examples.json", "maps.csv", "maps.npz")

BG = (246, 248, 250)
INK = (18, 48, 74)
SOFT = (61, 83, 104)
NO_DATA = (213, 218, 224)
ERR_STOPS = ((238, 245, 246), (111, 183, 194), (18, 48, 74))
BIAS_STOPS = ((43, 108, 176), (240, 240, 240), (217, 130, 43))
GAP_STOPS = ((251, 241, 227), (138, 74, 12))
COUNT_STOPS = ((243, 245, 247), (74, 91, 106))


# ---------------------------------------------------------------- the numbers
def cell_index(fu, fv, gw=GRID_W, gh=GRID_H):
    """The cell (row * gw + column) of dots at fractions fu (across) and fv (down) of the picture."""
    cu = np.minimum((np.asarray(fu, np.float64) * gw).astype(np.int64), gw - 1)
    cv = np.minimum((np.asarray(fv, np.float64) * gh).astype(np.int64), gh - 1)
    return np.clip(cv, 0, gh - 1) * gw + np.clip(cu, 0, gw - 1)


def grid_stats(d, gw=GRID_W, gh=GRID_H, min_dots=None):
    """The numbers of every cell from the dots d (lidar_diag.prep: fu, fv, rel, sgn) -> {"n", "median", "mean", "bias", "within_10", "within_20"}, each (gh, gw);
    n is always filled, the others are NaN in a cell with fewer than min_dots dots (and everywhere when d is None)."""
    min_dots = MIN_DOTS if min_dots is None else int(min_dots)
    nan = np.full((gh, gw), np.nan)
    out = {"n": np.zeros((gh, gw), np.int64)}
    for k in ("median", "mean", "bias", "within_10", "within_20"):
        out[k] = nan.copy()
    if d is None or len(d["rel"]) == 0:
        return out
    idx = cell_index(d["fu"], d["fv"], gw, gh)
    rel, sgn = np.asarray(d["rel"], np.float64), np.asarray(d["sgn"], np.float64)
    order = np.argsort(idx, kind="stable")
    ks = idx[order]
    start = np.flatnonzero(np.r_[True, ks[1:] != ks[:-1]])
    end = np.r_[start[1:], len(ks)]
    for s, e in zip(start, end):
        c = int(ks[s])
        r, q = divmod(c, gw)
        sel = order[s:e]
        out["n"][r, q] = e - s
        if e - s < min_dots:
            continue
        x = rel[sel]
        out["median"][r, q] = float(np.median(x))
        out["mean"][r, q] = float(x.mean())
        out["bias"][r, q] = float(np.median(sgn[sel]))
        out["within_10"][r, q] = float((x <= 0.10 + 1e-9).mean())
        out["within_20"][r, q] = float((x <= 0.20 + 1e-9).mean())
    return out


def gap_of(held, train):
    """Held-out median error minus training median error, cell by cell (a fraction, so 0.04 = 4 points); NaN where either is missing."""
    if held is None or train is None:
        return None
    return held["median"] - train["median"]


def summary(held, train=None):
    """The few numbers a table row or a log line wants: the held-out median of every trusted cell's error, the worst three cells (by row and column, 1 = the top left) and the share of dots in trusted cells."""
    med, n = held["median"], held["n"]
    ok = np.isfinite(med)
    out = {"cells": int(med.size), "trusted_cells": int(ok.sum()), "dots": int(n.sum()), "dots_in_trusted_cells": int(n[ok].sum())}
    if ok.any():
        order = np.argsort(np.where(ok, med, -1.0), axis=None)[::-1][:3]
        out["worst_cells"] = [{"row": int(i // med.shape[1]) + 1, "col": int(i % med.shape[1]) + 1, "median_error": round(float(med.flat[i]), 4), "dots": int(n.flat[i])} for i in order if ok.flat[i]]
        out["best_cell_error"] = round(float(np.nanmin(med)), 4)
        out["worst_cell_error"] = round(float(np.nanmax(med)), 4)
    gap = gap_of(held, train)
    if gap is not None and np.isfinite(gap).any():
        out["largest_gap"] = round(float(np.nanmax(gap)), 4)
    return out


# ---------------------------------------------------------------- colours
def ramp(stops, t):
    """Colours (..., 3) uint8 at positions t (0 to 1) along evenly spaced stops; NaN gives NO_DATA."""
    t = np.asarray(t, np.float64)
    st = np.asarray(stops, np.float64)
    pos = np.nan_to_num(np.clip(t, 0.0, 1.0), nan=0.0) * (len(st) - 1)
    k = np.minimum(pos.astype(int), len(st) - 2)
    f = (pos - k)[..., None]
    rgb = st[k] * (1 - f) + st[k + 1] * f
    rgb = np.where(np.isnan(t)[..., None], np.asarray(NO_DATA, np.float64), rgb)
    return np.round(rgb).astype(np.uint8)


def spec_of(kind, values=None):
    """What a kind of map is drawn with: the scale (lo, hi), its colours, how a value is written in a cell, and the marks of the colour bar [(value, text)]."""
    if kind == "error":
        return {"lo": 0.0, "hi": ERR_MAX, "stops": ERR_STOPS, "cell": lambda v: f"{100 * v:.0f}", "ticks": [(0.0, "0 %"), (0.1, "10 %"), (0.2, "20 %"), (0.3, "30 %"), (ERR_MAX, "40 % or more")],
                "caption": "median error of the held-out dots, in per cent"}
    if kind == "bias":
        return {"lo": -BIAS_MAX, "hi": BIAS_MAX, "stops": BIAS_STOPS, "cell": lambda v: f"{100 * v:+.0f}", "ticks": [(-BIAS_MAX, "30 % too near"), (0.0, "0"), (BIAS_MAX, "30 % too far")],
                "caption": "median of (answer - truth) / truth, in per cent: below 0 the network answers too near"}
    if kind == "gap":
        return {"lo": 0.0, "hi": GAP_MAX, "stops": GAP_STOPS, "cell": lambda v: f"{100 * v:+.0f}", "ticks": [(0.0, "0 or less"), (0.05, "5"), (0.10, "10"), (GAP_MAX, "15 points or more")],
                "caption": "held-out error minus training error of the cell, in points"}
    hi = float(np.nanmax(values)) if values is not None and np.isfinite(values).any() and np.nanmax(values) > 0 else 1.0
    return {"lo": 0.0, "hi": hi, "stops": COUNT_STOPS, "cell": lambda v: _short(v), "ticks": [(0.0, "0"), (hi / 2, _short(hi / 2)), (hi, _short(hi))],
            "caption": "held-out dots in the cell (the colour scale ends at the busiest cell of this run)"}


def _short(v):
    v = float(v)
    return f"{v / 1000:.1f}k" if v >= 1000 else f"{v:.0f}"


# ---------------------------------------------------------------- drawing
def _font(size, bold=False):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except (TypeError, OSError):
        return ImageFont.load_default()


def _text(draw, xy, text, font, fill=INK, anchor="la"):
    try:
        draw.text(xy, text, font=font, fill=fill, anchor=anchor)
    except (TypeError, ValueError):
        draw.text(xy, text, font=font, fill=fill)


def _ink_on(rgb):
    r, g, b = [int(x) for x in rgb]
    return (255, 255, 255) if 0.299 * r + 0.587 * g + 0.114 * b < 140 else INK


def _bar(draw, x, y, w, h, spec, font):
    """The colour bar with its marks, under (x, y) w wide and h high."""
    t = np.linspace(0.0, 1.0, max(2, int(w)))
    cols = ramp(spec["stops"], t)
    for i in range(int(w)):
        draw.line([(x + i, y), (x + i, y + h - 1)], fill=tuple(int(c) for c in cols[i]))
    draw.rectangle([x, y, x + w - 1, y + h - 1], outline=SOFT)
    span = (spec["hi"] - spec["lo"]) or 1.0
    for val, label in spec["ticks"]:
        px = x + int(round((val - spec["lo"]) / span * (w - 1)))
        draw.line([(px, y + h), (px, y + h + 4)], fill=SOFT)
        anchor = "ra" if px > x + w - 40 else ("la" if px < x + 40 else "ma")
        _text(draw, (px, y + h + 6), label, font, SOFT, anchor)


def render_map(values, kind, title, subtitle="", footer="", cell=CELL_PX, counts=None):
    """One map as a picture: the cells (a value written in each, a grey cell where there were too few dots), the picture's edges named, the colour bar.  values: (gh, gw), a fraction for
    the error, the bias and the gap, a number of dots for the count; NaN = no value.  -> a PIL image."""
    from PIL import Image, ImageDraw
    vals = np.asarray(values, np.float64)
    gh, gw = vals.shape
    spec = spec_of(kind, vals)
    f_big, f_mid, f_small = _font(max(11, cell // 3)), _font(15), _font(12)
    left, top, right = 64, 74, 28
    bar_h = 14
    W = left + gw * cell + right
    foot_lines = [x for x in (spec["caption"], footer) if x]
    Hh = top + gh * cell + 30 + bar_h + 34 + 17 * len(foot_lines) + 12
    img = Image.new("RGB", (W, Hh), BG)
    dr = ImageDraw.Draw(img)
    _text(dr, (left, 14), title, _font(18), INK)
    if subtitle:
        _text(dr, (left, 42), subtitle, f_small, SOFT)
    span = (spec["hi"] - spec["lo"]) or 1.0
    t = (vals - spec["lo"]) / span
    cols = ramp(spec["stops"], t)
    for r in range(gh):
        for c in range(gw):
            x0, y0 = left + c * cell, top + r * cell
            rgb = tuple(int(x) for x in cols[r, c])
            dr.rectangle([x0, y0, x0 + cell - 1, y0 + cell - 1], fill=rgb, outline=(255, 255, 255))
            if np.isfinite(vals[r, c]):
                _text(dr, (x0 + cell // 2, y0 + cell // 2), spec["cell"](vals[r, c]), f_big, _ink_on(rgb), "mm")
            else:
                _text(dr, (x0 + cell // 2, y0 + cell // 2), "-", f_big, SOFT, "mm")
    dr.rectangle([left, top, left + gw * cell - 1, top + gh * cell - 1], outline=INK)
    for frac, lab in ((0.0, "top"), (0.5, "middle"), (1.0, "bottom")):
        y = top + int(round(frac * (gh * cell - 1)))
        _text(dr, (left - 8, y), lab, f_small, SOFT, "rm" if 0.0 < frac < 1.0 else ("rt" if frac == 0.0 else "rb"))
    for frac, lab in ((0.0, "left"), (0.5, "middle"), (1.0, "right")):
        x = left + int(round(frac * (gw * cell - 1)))
        _text(dr, (x, top + gh * cell + 6), lab, f_small, SOFT, "la" if frac == 0.0 else ("ma" if frac == 0.5 else "ra"))
    by = top + gh * cell + 30
    _bar(dr, left, by, gw * cell, bar_h, spec, f_small)
    y = by + bar_h + 34
    for line in foot_lines:
        _text(dr, (left, y), line, f_small, SOFT)
        y += 17
    return img


def render_sheet(entries, title, footer="", cell=8):
    """Many error maps in one picture, on the one colour scale: entries = [{"row": text, "col": text, "values": (gh, gw) median errors (fractions) or None}], the rows and columns in the order they
    first appear.  -> a PIL image."""
    from PIL import Image, ImageDraw
    rows, cols = [], []
    for e in entries:
        if e["row"] not in rows:
            rows.append(e["row"])
        if e["col"] not in cols:
            cols.append(e["col"])
    gh, gw = GRID_H, GRID_W
    for e in entries:
        if e.get("values") is not None:
            gh, gw = np.asarray(e["values"]).shape
            break
    spec = spec_of("error")
    f_small, f_mid = _font(12), _font(15)
    mw, mh, pad = gw * cell, gh * cell, 12
    label_w = max(70, 8 * max([len(r) for r in rows] + [4]))
    col_h = 34
    caption = "median held-out error by part of the picture; one colour scale for every map; grey = too few dots"
    bar_w = max(420, min(440, len(cols) * (mw + pad) - pad))             # wide enough that '30 %' and '40 % or more' do not run into each other
    meas = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    text_w = max(meas.textlength(t, font=f_small) for t in (caption, footer or " "))
    W = int(max(label_w + len(cols) * (mw + pad) + pad, label_w + bar_w + 70, label_w + text_w + pad, 460))   # (a one-column sheet is narrow: its notes must still fit)
    Hh = 56 + col_h + len(rows) * (mh + pad) + 78 + (17 if footer else 0)
    img = Image.new("RGB", (W, Hh), BG)
    dr = ImageDraw.Draw(img)
    _text(dr, (pad, 12), title, _font(18), INK)
    for j, c in enumerate(cols):
        _text(dr, (label_w + j * (mw + pad) + mw // 2, 56 + col_h - 6), c, f_small, SOFT, "ms")
    for i, r in enumerate(rows):
        y = 56 + col_h + i * (mh + pad)
        _text(dr, (label_w - 8, y + mh // 2), r, f_small, INK, "rm")
        for j, c in enumerate(cols):
            x = label_w + j * (mw + pad)
            e = next((q for q in entries if q["row"] == r and q["col"] == c), None)
            if e is None or e.get("values") is None:
                dr.rectangle([x, y, x + mw - 1, y + mh - 1], fill=NO_DATA, outline=SOFT)
                _text(dr, (x + mw // 2, y + mh // 2), "no run", f_small, SOFT, "mm")
                continue
            vals = np.asarray(e["values"], np.float64)
            colours = ramp(spec["stops"], (vals - spec["lo"]) / (spec["hi"] - spec["lo"]))
            for a in range(gh):
                for b in range(gw):
                    rgb = tuple(int(q) for q in colours[a, b])
                    dr.rectangle([x + b * cell, y + a * cell, x + (b + 1) * cell - 1, y + (a + 1) * cell - 1], fill=rgb)
            dr.rectangle([x, y, x + mw - 1, y + mh - 1], outline=INK)
    by = 56 + col_h + len(rows) * (mh + pad) + 14
    _bar(dr, label_w, by, bar_w, 12, spec, f_small)
    _text(dr, (label_w, by + 12 + 34), caption, f_small, SOFT)
    if footer:
        _text(dr, (label_w, by + 12 + 51), footer, f_small, SOFT)
    return img


def render_examples(items, range_m, size=(288, 216)):
    """examples.png: for each picture a line of three: the picture, its LiDAR dots coloured by error (the error scale of the maps), the network's depth map.  items = [{"id", "session",
    "photo": a PIL image, "dots": (fu, fv, rel) arrays, "depth": a (h, w) map in metres or None, "median": the picture's median error or None}].  -> a PIL image."""
    from PIL import Image, ImageDraw
    import lidar_view as lv
    pw, ph = size
    pad, head, lab = 12, 46, 22
    n = len(items)
    W = pad + 3 * (pw + pad)
    Hh = head + n * (ph + lab + pad) + 74
    img = Image.new("RGB", (W, Hh), BG)
    dr = ImageDraw.Draw(img)
    f_small = _font(12)
    _text(dr, (pad, 12), "Held-out pictures: the picture | the LiDAR dots, coloured by error | the network's depth map", _font(16), INK)
    spec = spec_of("error")
    for k, it in enumerate(items):
        y = head + k * (ph + lab + pad)
        photo = it["photo"].convert("RGB").resize((pw, ph))
        img.paste(photo, (pad, y + lab))
        dots = photo.copy()
        dd = ImageDraw.Draw(dots)
        fu, fv, rel = [np.asarray(a, np.float64) for a in it["dots"]]
        col = ramp(spec["stops"], np.clip(rel / ERR_MAX, 0.0, 1.0))
        for u, v, c in zip(fu, fv, col):
            x, yy = u * pw, v * ph
            dd.ellipse([x - 2, yy - 2, x + 2, yy + 2], fill=tuple(int(q) for q in c))
        img.paste(dots, (pad + pw + pad, y + lab))
        if it.get("depth") is not None:
            dm = lv.colorize(np.asarray(it["depth"], np.float64), range_m, blank=True)
            img.paste(Image.fromarray(dm).resize((pw, ph), Image.NEAREST), (pad + 2 * (pw + pad), y + lab))
        else:
            dr.rectangle([pad + 2 * (pw + pad), y + lab, pad + 2 * (pw + pad) + pw - 1, y + lab + ph - 1], fill=NO_DATA)
        med = it.get("median")
        _text(dr, (pad, y + 3), f"{it.get('session') or ''} {it.get('id')}" + (f"   median error {100 * med:.1f} %" if med is not None and np.isfinite(med) else ""), f_small, INK)
    by = head + n * (ph + lab + pad) + 6
    _bar(dr, pad, by, 2 * pw, 12, spec, f_small)
    _text(dr, (pad, by + 48), "dots: error of the answer at the dot (the scale of the maps).  depth map: near to far, " + f"nearest answer to {range_m:g} m, even in the logarithm."
          + (f"  black: {lv.BLANK_TEXT}." if any(lv.has_blank(it.get("depth")) for it in items) else ""), f_small, SOFT)
    return img


# ---------------------------------------------------------------- the files
def _csv_rows(side, st):
    gh, gw = st["n"].shape
    for r in range(gh):
        for c in range(gw):
            def pct(k):
                v = st[k][r, c]
                return "" if not np.isfinite(v) else f"{100 * v:.3f}"
            yield [side, r + 1, c + 1, f"{c / gw:.5f}", f"{(c + 1) / gw:.5f}", f"{r / gh:.5f}", f"{(r + 1) / gh:.5f}", int(st["n"][r, c]), pct("median"), pct("mean"), pct("bias"),
                   pct("within_10"), pct("within_20")]


CSV_HEAD = ["side", "row", "col", "u_from", "u_to", "v_from", "v_to", "dots", "median_error_pct", "mean_error_pct", "bias_pct", "within_10_pct", "within_20_pct"]


def write_csv(path, held, train):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEAD)
        w.writerows(_csv_rows("held_out", held))
        if train is not None:
            w.writerows(_csv_rows("training", train))


def write_npz(path, held, train, meta):
    arrays = {f"held_{k}": v for k, v in held.items()}
    if train is not None:
        arrays.update({f"train_{k}": v for k, v in train.items()})
        arrays["gap"] = gap_of(held, train)
    arrays["meta"] = np.array(json.dumps(meta))
    np.savez_compressed(path, **arrays)


def read_npz(path):
    """maps.npz -> {"held": stats, "train": stats or None, "gap": array or None, "meta": dict}; None when it cannot be read."""
    try:
        with np.load(path, allow_pickle=False) as z:
            held = {k[5:]: z[k] for k in z.files if k.startswith("held_")}
            train = {k[6:]: z[k] for k in z.files if k.startswith("train_")} or None
            return {"held": held, "train": train, "gap": z["gap"] if "gap" in z.files else None, "meta": json.loads(str(z["meta"]))}
    except (OSError, ValueError, KeyError):
        return None


def write_raw(path, d, frame_ids, meta):
    """Every dot of one side as read by lidar_net.collect_dots (d: its dict) -> a compressed .npz with the frame ids and the meta."""
    keys = [k for k in ("frame", "cell", "fu", "fv", "true", "pred", "level") if k in d]
    arrays = {k: np.asarray(d[k]) for k in keys}
    arrays["frame_ids"] = np.array([str(x) for x in frame_ids])
    arrays["meta"] = np.array(json.dumps(meta))
    np.savez_compressed(path, **arrays)


def write_all(run_dir, held, train, range_m, meta=None, examples=None, raw=False, frame_ids_held=(), frame_ids_train=()):
    """Everything above into run_dir, from the dots lidar_net.collect_dots gave for the held-out frames (`held`) and a sample of the training frames (`train`, or None).
    meta: what to write into maps.npz (the run's settings in words).  examples: the items render_examples takes (or None).  raw: also keep the dots.
    -> {"files": [names written], "summary": summary(), "notes": [lines for the log]}.  Raises nothing for a missing side: with no held-out dots it writes nothing and says so."""
    import lidar_diag as dg
    os.makedirs(run_dir, exist_ok=True)
    meta = dict(meta or {})
    H, T = dg.prep(held, range_m), dg.prep(train, range_m)
    if H is None:
        return {"files": [], "summary": None, "notes": ["there were no held-out dots, so no maps were made"]}
    hs = grid_stats(H)
    ts = grid_stats(T) if T is not None else None
    meta.update({"grid_w": GRID_W, "grid_h": GRID_H, "min_dots": MIN_DOTS, "err_max": ERR_MAX, "bias_max": BIAS_MAX, "gap_max": GAP_MAX, "range_m": float(range_m),
                 "units": "fractions (0.15 = 15 %); gap in fractions of error (0.04 = 4 points); n in dots", "rows": "top of the picture first", "cols": "left first"})
    notes, files = [], []
    sub = (meta.get("title") or "held-out pictures, the network of the best epoch") + f"  |  {int(hs['n'].sum()):,} dots"
    foot = f"Cells with fewer than {MIN_DOTS} dots are grey. Each cell is 1/{GRID_W} of the picture's width and 1/{GRID_H} of its height."

    def save(name, image):
        image.save(os.path.join(run_dir, name))
        files.append(name)
    save("error_map.png", render_map(hs["median"], "error", "Where the network is wrong (error)", sub, foot))
    save("bias_map.png", render_map(hs["bias"], "bias", "Too near or too far (bias)", sub, foot))
    gap = gap_of(hs, ts)
    if gap is not None:
        save("gap_map.png", render_map(gap, "gap", "Held out minus training (gap)", sub + f"  |  training: {int(ts['n'].sum()):,} dots", foot))
    save("count_map.png", render_map(hs["n"].astype(np.float64), "count", "Dots behind each cell", sub, foot))
    write_csv(os.path.join(run_dir, "maps.csv"), hs, ts)
    files.append("maps.csv")
    write_npz(os.path.join(run_dir, "maps.npz"), hs, ts, meta)
    files.append("maps.npz")
    if examples:
        try:
            save("examples.png", render_examples(examples, range_m))
            with open(os.path.join(run_dir, "examples.json"), "w", encoding="utf-8") as f:
                json.dump([{"id": e.get("id"), "session": e.get("session"), "median_error": e.get("median")} for e in examples], f, indent=1)
            files.append("examples.json")
        except Exception as e:  # noqa: BLE001  the pictures are a courtesy: the maps stand without them
            notes.append(f"examples.png could not be made: {type(e).__name__}: {e}")
    if raw:
        write_raw(os.path.join(run_dir, "dots_heldout.npz"), held, frame_ids_held, meta)
        files.append("dots_heldout.npz")
        if train is not None:
            write_raw(os.path.join(run_dir, "dots_train.npz"), train, frame_ids_train, meta)
            files.append("dots_train.npz")
    summ = summary(hs, ts)
    notes.append(f"maps: {len(files)} files in {run_dir}; {summ['trusted_cells']} of {summ['cells']} cells have at least {MIN_DOTS} dots")
    if summ.get("worst_cells"):
        w = summ["worst_cells"][0]
        notes.append(f"the worst cell: row {w['row']} of {GRID_H} from the top, column {w['col']} of {GRID_W} from the left, median error {100 * w['median_error']:.1f} % ({w['dots']:,} dots)")
    return {"files": files, "summary": summ, "notes": notes}
