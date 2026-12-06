"""lidar_diag.py - the diagnostic report of the LiDAR network: one plain-text page that says where the error of a trained network sits, to be read by a person (or pasted into a chat).
Needs only NumPy (the job gives it what lidar_net.collect_dots read; the Trainer's window shows the text the job kept).

What is asked of the numbers, in order (each section stands on its own; a section that fails says so and the others are still written):
    key numbers   the answers to the questions below in one block
    epochs        the held-out and training error epoch by epoch, with how far the learning rate had fallen
    overall       the error at the held-out dots and at the training frames' dots: how far off, which way (too near or too far), how many are within 10 and 20 per cent
    by distance   the same by the labelled distance of the dot, and whether the answers are squashed towards the middle (slope of ln answer against ln truth)
    ceilings      what a good answer could score: the answer that is right for every cell (the median of the cell's own dots), the answer a picture-row-only rule gives, one constant answer
    scale         how much of the error is a wrong scale: the error left when one scale fix is allowed for the whole set, for each recording, for each frame
    recordings    the held-out error recording by recording (their scale offsets show a camera that sits differently)
    in picture    the error by picture row and picture column, and as a grid
    alignment     the error when the map is read a few cells away from the dot (the best offset shows labels and picture that do not line up)
    trust         the error by the trust level of the dot's cell
    worst frames  the held-out frames with the largest error
    then          the baseline, the box by box result and the calibration the job printed (lines the job gives)
Everything is relative error  |answer - truth| / truth  with both held between lidar_data.DMIN and the maximum range, the way the score is made; "bias" is the median of
(answer - truth) / truth: below 0 the answers are too near, above 0 too far.  Nothing is weighted.
"""
import math
import time

import numpy as np

import lidar_data as ld

SHIFTS = (-6, -4, -2, 0, 2, 4, 6)          # the offsets (cells of the network's map) the alignment probe reads at, up and down and left and right
ROW_BANDS = 10                             # bands of the picture from top to bottom
COL_BANDS = 5                              # bands from left to right
FIT_BANDS = 20                             # the rows the picture-row-only rule is fitted at
WORST = 10                                 # worst frames listed
RECORDINGS = 30                            # recordings listed
EPOCH_ROWS = 40                            # rows of the epoch table before it is thinned
MIN_FRAME_DOTS = 20                        # a frame with fewer dots is not ranked among the worst
DOT_BUDGET = 3000000                       # the most dots read from one set of frames (the report holds them all in memory): a frame with more than its share is thinned evenly
DOT_CAP = 20000                            # and no frame gives more than this
DOT_FLOOR = 1000                           # nor fewer (when it has them), however many frames there are
LR_DIV, LR_FINAL = 25.0, 1e4               # OneCycleLR's own defaults: the start is peak / 25, the end start / 10000


# ---------------------------------------------------------------- small helpers
def per_frame_cap(n_frames, budget=None):
    """The most dots read from each of n_frames frames: the budget shared between them, at least DOT_FLOOR and at most DOT_CAP.  A frame with fewer is read whole, so a set that fits is not thinned."""
    budget = DOT_BUDGET if budget is None else int(budget)
    return max(DOT_FLOOR, min(DOT_CAP, budget // max(1, int(n_frames))))


def pct(x, width=6, digits=1):
    """A share (0.163) as '  16.3 %'; '-' for none."""
    if x is None or not np.isfinite(x):
        return "-".rjust(width + 2)
    return f"{100.0 * x:{width}.{digits}f} %"


def num(n):
    return f"{int(n):,}"


def prep(c, range_m):
    """What collect_dots read -> arrays of the dots that can be scored (a finite answer and a distance above 0), with the held distances and the errors; None when there are none."""
    if not c or len(c.get("true", ())) == 0:
        return None
    true = np.asarray(c["true"], np.float64)
    pred = np.asarray(c["pred"], np.float64)
    good = np.isfinite(true) & np.isfinite(pred) & (true > 0)
    if not good.any():
        return None
    d = {k: np.asarray(c[k])[good] for k in ("frame", "cell", "fu", "fv", "level")}
    tc = np.clip(true[good], ld.DMIN, range_m)
    pc = np.clip(pred[good], ld.DMIN, range_m)
    d.update(true=true[good], pred=pred[good], tc=tc, pc=pc, rel=np.abs(pc - tc) / tc, sgn=(pc - tc) / tc, lr=np.log(pc / tc))
    d["shifts"] = tuple(c.get("shifts") or ())
    d["shift_rel"] = c.get("shift_rel")
    d["shift_frame"] = c.get("shift_frame")
    d["capped"] = int(c.get("capped") or 0)
    d["cap"] = int(c.get("cap") or 0)
    return d


def stats(rel, sgn=None):
    """The numbers of one set of dots from their relative errors (and signed ones)."""
    n = int(np.size(rel))
    if n == 0:
        return {"n": 0}
    rel = np.asarray(rel, np.float64)
    out = {"n": n, "median": float(np.median(rel)), "mean": float(rel.mean()), "p75": float(np.percentile(rel, 75)), "p90": float(np.percentile(rel, 90)),
           "w10": float((rel <= 0.10 + 1e-9).mean()), "w20": float((rel <= 0.20 + 1e-9).mean())}
    if sgn is not None:
        sgn = np.asarray(sgn, np.float64)
        out["bias"] = float(np.median(sgn))
        out["far"] = float((sgn > 0).mean())
    return out


def groups(keys):
    """(order, start, end): the dots sorted by key and, for every distinct key, where its run starts and ends in that order."""
    keys = np.asarray(keys)
    order = np.argsort(keys, kind="stable")
    ks = keys[order]
    if len(ks) == 0:
        return order, np.zeros(0, np.int64), np.zeros(0, np.int64)
    start = np.flatnonzero(np.r_[True, ks[1:] != ks[:-1]])
    return order, start, np.r_[start[1:], len(ks)]


def scale_fixed_error(d, keys, range_m):
    """The relative errors left when the answers of every group (the dots with the same key) are scaled by the one factor that makes the median of ln(answer / truth) zero there."""
    order, start, end = groups(keys)
    shift = np.zeros(len(d["lr"]))
    for s, e in zip(start, end):
        idx = order[s:e]
        shift[idx] = np.median(d["lr"][idx])
    pc = np.clip(d["pc"] * np.exp(-shift), ld.DMIN, range_m)
    return np.abs(pc - d["tc"]) / d["tc"]


def cell_floor_error(d):
    """The relative errors if the network answered every cell with the (lower) median of the cell's own dots, as the training target does: the best a one-answer-per-cell network can score."""
    key = d["frame"].astype(np.int64) * (int(d["cell"].max()) + 1) + d["cell"].astype(np.int64)
    order = np.lexsort((d["tc"], key))
    ks, zs = key[order], d["tc"][order]
    start = np.flatnonzero(np.r_[True, ks[1:] != ks[:-1]])
    end = np.r_[start[1:], len(ks)]
    med = np.repeat(zs[(start + end - 1) // 2], end - start)
    return np.abs(med - zs) / zs


def band_of(frac, bands):
    return np.minimum((np.asarray(frac, np.float64) * bands).astype(np.int64), bands - 1)


def fitted_rule_error(fit, apply, bands, axis="fv"):
    """The relative errors at the dots of `apply` of a rule that answers with the typical distance (ln median) of the dots of `fit` in the same band of the picture (rows or columns)."""
    fb, ab = band_of(fit[axis], bands), band_of(apply[axis], bands)
    ans = np.full(bands, np.exp(np.median(np.log(fit["tc"]))))
    for b in range(bands):
        sel = fb == b
        if sel.any():
            ans[b] = np.exp(np.median(np.log(fit["tc"][sel])))
    return np.abs(ans[ab] - apply["tc"]) / apply["tc"]


def lr_fraction(x, pct_start=ld.ONECYCLE_PCT):
    """The learning rate as a share of its largest value at a share x (0 to 1) of the run's steps, by OneCycleLR's cosine schedule."""
    x = min(1.0, max(0.0, float(x)))
    start, peak = 1.0 / LR_DIV, 1.0
    end = start / LR_FINAL
    if x <= pct_start:
        t = x / max(1e-9, pct_start)
        return peak + (start - peak) / 2.0 * (math.cos(math.pi * t) + 1.0)
    t = (x - pct_start) / max(1e-9, 1.0 - pct_start)
    return end + (peak - end) / 2.0 * (math.cos(math.pi * t) + 1.0)


# ---------------------------------------------------------------- the sections
def head_lines(info):
    out = ["LiDAR network diagnostic", f"made {info.get('generated') or time.strftime('%Y-%m-%d %H:%M')}", ""]
    for label, value in info.get("settings") or []:
        out.append(f"{label + ':':<26}{value}")
    out += ["",
            "How to read this: every error is relative, |answer - truth| / truth, with both held between 0.3 m and the maximum range, as the score is made; nothing is weighted.",
            "The held-out numbers are at all the dots of the held-out frames, like the epoch lines of the log (the verdict at the end of the log uses a fifth of them, the hidden ones).",
            "'bias' is the median of (answer - truth) / truth: below 0 the answers are too near, above 0 too far.  The network is the best epoch's, the one the model file holds."]
    return out


def sec_epochs(info, key):
    hist = info.get("history") or []
    if not hist:
        return ["no epochs recorded"]
    epochs = int(info.get("epochs") or len(hist))
    best = info.get("best_epoch")
    pick = list(range(len(hist)))
    if len(hist) > EPOCH_ROWS:
        step = int(math.ceil(len(hist) / float(EPOCH_ROWS - 6)))
        keep = set(range(0, len(hist), step)) | set(range(min(3, len(hist)))) | set(range(max(0, len(hist) - 3), len(hist)))
        if best:
            keep.add(int(best) - 1)
        pick = sorted(k for k in keep if 0 <= k < len(hist))
    out = ["  epoch      loss   held-out   training   gap (pts)   within 20 (held / train)   learning rate (share of its peak)"]
    for k in pick:
        r = hist[k]
        v, t = r.get("val_median_rel"), r.get("train_median_rel")
        gap = (v - t) if v is not None and t is not None else None
        w20 = f"{100 * r['val_within_20']:3.0f} % / " + (f"{100 * r['train_within_20']:3.0f} %" if r.get("train_within_20") is not None else "  -  ") if r.get("val_within_20") is not None else "-"
        out.append(f"  {r['epoch']:>5}  {r.get('loss', float('nan')):8.4f}  {pct(v, 7)}  {pct(t, 7)}  {'-' if gap is None else format(100 * gap, '+8.1f')}   {w20:<24}   {lr_fraction(r['epoch'] / float(epochs)):5.2f}"
                   + ("   <- best" if best and r["epoch"] == best else ""))
    if len(pick) < len(hist):
        out.append(f"  ({len(hist)} epochs; one epoch in {step} is shown, with the first and last three and the best)")
    vals = [r["val_median_rel"] for r in hist if r.get("val_median_rel") is not None]
    trn = [r["train_median_rel"] for r in hist if r.get("train_median_rel") is not None]
    if vals:
        lo = int(np.argmin(vals))
        out.append(f"held-out: lowest {pct(vals[lo], 0).strip()} at epoch {hist[lo]['epoch']}, last {pct(vals[-1], 0).strip()}, mean of the last 5 {pct(float(np.mean(vals[-5:])), 0).strip()}"
                   + (f", change over the last 10 epochs {100 * (vals[-1] - vals[-min(10, len(vals))]):+.1f} points" if len(vals) > 1 else ""))
        key["held_best_epoch"] = hist[lo]["epoch"]
    if trn:
        out.append(f"training frames: first {pct(trn[0], 0).strip()}, last {pct(trn[-1], 0).strip()}"
                   + (f", change over the last 10 epochs {100 * (trn[-1] - trn[-min(10, len(trn))]):+.1f} points" if len(trn) > 1 else ""))
    if vals and trn and len(vals) == len(trn):
        out.append(f"gap (held-out minus training): first {100 * (vals[0] - trn[0]):.1f} points, last {100 * (vals[-1] - trn[-1]):.1f} points")
    out.append(f"epochs run {len(hist)} of {epochs}; the learning rate at the last epoch was {lr_fraction(len(hist) / float(max(1, epochs))):.2f} of its peak")
    return out


def sec_overall(H, T, range_m, key):
    rows = [("held-out", H), ("training frames", T)]
    out = ["                      dots   median    mean     p75     p90   within 10   within 20   bias    too far"]
    for name, d in rows:
        if d is None:
            continue
        s = stats(d["rel"], d["sgn"])
        key["held" if d is H else "train"] = s
        out.append(f"  {name:<16}{num(s['n']):>10}  {pct(s['median'], 5)} {pct(s['mean'], 5)} {pct(s['p75'], 5)} {pct(s['p90'], 5)}   {100 * s['w10']:6.0f} %   {100 * s['w20']:6.0f} %  {pct(s['bias'], 5)}   {100 * s['far']:5.0f} %")
    for name, d in (("held-out", H), ("training", T)):
        if d is not None and d["capped"]:
            out.append(f"({d['capped']} {name} frames had more dots than the cap ({d['cap']:,} a frame) and were thinned evenly; the numbers above are for the dots kept)")
    return out


def sec_by_distance(H, T, range_m, key):
    out = []
    for name, d in (("held-out", H), ("training frames", T)):
        if d is None:
            continue
        out.append(f"  {name}:")
        out.append("    labelled distance        dots   share   median err    bias   within 20   median answer (m)   p10 - p90 of answers (m)")
        total = len(d["tc"])
        for label, lo, hi in ld.bins_for(range_m):
            sel = (d["true"] >= lo) & (d["true"] < hi)
            if not sel.any():
                continue
            s = stats(d["rel"][sel], d["sgn"][sel])
            p = d["pc"][sel]
            out.append(f"    {label:<18}{num(s['n']):>10}  {100 * s['n'] / total:5.1f} %  {pct(s['median'], 7)}  {pct(s['bias'], 5)}   {100 * s['w20']:6.0f} %        {np.median(p):7.2f}          {np.percentile(p, 10):6.2f} - {np.percentile(p, 90):6.2f}")
        ln_t, ln_p = np.log(d["tc"]), np.log(d["pc"])
        if ln_t.std() > 1e-9 and ln_p.std() > 1e-9:
            slope = float(np.polyfit(ln_t, ln_p, 1)[0])
            corr = float(np.corrcoef(ln_t, ln_p)[0, 1])
            out.append(f"    slope of ln(answer) on ln(truth) {slope:.2f} (1.00 = no squash towards the middle; below 1 the near answers are too far and the far ones too near), correlation {corr:.2f}")
            key["slope_held" if d is H else "slope_train"] = slope
            key["corr_held" if d is H else "corr_train"] = corr
    return out


def sec_ceilings(H, T, range_m, key):
    out = ["  how other ways of answering score at the held-out dots (median error; lower is better):"]

    def line(label, value, note=""):
        return f"    {label:<52}{pct(value, 6)}" + (f"   {note}" if note else "")
    out.append(line("the network", float(np.median(H["rel"]))))
    floor = cell_floor_error(H)
    key["cell_floor"] = float(np.median(floor))
    out.append(line("every cell answered right (the median of its own dots)", key["cell_floor"], f"{100 * (floor <= 0.20 + 1e-9).mean():.0f} % within 20 %; the best one answer per cell can do"))
    if T is not None:
        row = fitted_rule_error(T, H, FIT_BANDS, "fv")
        key["row_only"] = float(np.median(row))
        out.append(line(f"picture row only ({FIT_BANDS} bands, fitted on the training dots)", key["row_only"]))
        col = fitted_rule_error(T, H, COL_BANDS * 4, "fu")
        out.append(line(f"picture column only ({COL_BANDS * 4} bands, fitted on the training dots)", float(np.median(col))))
        typical = float(np.exp(np.median(np.log(T["tc"]))))
        key["constant"] = float(np.median(np.abs(typical - H["tc"]) / H["tc"]))
        out.append(line(f"one constant answer ({typical:.1f} m, the training dots' typical distance)", key["constant"]))
    rowo = fitted_rule_error(H, H, FIT_BANDS, "fv")
    key["row_only_oracle"] = float(np.median(rowo))
    out.append(line("picture row only, fitted on these held-out dots", key["row_only_oracle"], "an upper bound for any rule that uses only the row"))
    return out


def sec_scale(H, T, range_m, key):
    out = ["  the median error when the answers may be rescaled afterwards (a scale fix is one factor per group; it is not available to the network, it only shows how much of the error is scale):"]
    out.append("                                                  held-out    training frames")

    def line(label, fh, ft):
        return f"    {label:<46}{pct(fh, 7)}   {pct(ft, 7) if ft is not None else '        -'}"
    out.append(line("as the network answers", float(np.median(H["rel"])), float(np.median(T["rel"])) if T is not None else None))
    g = scale_fixed_error(H, np.zeros(len(H["rel"]), np.int64), range_m)
    gt = scale_fixed_error(T, np.zeros(len(T["rel"]), np.int64), range_m) if T is not None else None
    out.append(line("one scale fix for the whole set", float(np.median(g)), float(np.median(gt)) if gt is not None else None))
    key["fix_all"] = float(np.median(g))
    sess = H.get("session_of_dot")
    if sess is not None:
        s_h = scale_fixed_error(H, sess, range_m)
        s_t = scale_fixed_error(T, T["session_of_dot"], range_m) if T is not None and T.get("session_of_dot") is not None else None
        out.append(line("one scale fix per recording", float(np.median(s_h)), float(np.median(s_t)) if s_t is not None else None))
        key["fix_recording"] = float(np.median(s_h))
    f_h = scale_fixed_error(H, H["frame"], range_m)
    f_t = scale_fixed_error(T, T["frame"], range_m) if T is not None else None
    out.append(line("one scale fix per frame", float(np.median(f_h)), float(np.median(f_t)) if f_t is not None else None))
    key["fix_frame"] = float(np.median(f_h))
    # how the frames' own offsets spread: the median ln(answer / truth) of every frame, as a share
    order, start, end = groups(H["frame"])
    off = np.array([np.median(H["lr"][order[s:e]]) for s, e in zip(start, end) if e - s >= MIN_FRAME_DOTS])
    if off.size:
        sc = np.exp(off) - 1.0
        out.append(f"  the frames' own scale offsets (median answer / truth - 1, {off.size} held-out frames with at least {MIN_FRAME_DOTS} dots): "
                   f"10th percentile {100 * np.percentile(sc, 10):+.1f} %, median {100 * np.median(sc):+.1f} %, 90th {100 * np.percentile(sc, 90):+.1f} %, spread (standard deviation of ln) {off.std():.3f}")
        key["frame_offset_sd"] = float(off.std())
    return out


def sec_recordings(H, T, names, range_m, key):
    sess = H.get("session_of_dot")
    if sess is None:
        return ["no recording names were given"]
    fixed = scale_fixed_error(H, sess, range_m)
    frames_of = {}
    for f, k in zip(*np.unique(H["frame"], return_index=True)):
        frames_of.setdefault(int(sess[k]), set()).add(int(f))
    rows = []
    for k in np.unique(sess):
        sel = sess == k
        s = stats(H["rel"][sel], H["sgn"][sel])
        rows.append((s["median"], int(k), s, float(np.median(fixed[sel])), len(frames_of.get(int(k), ()))))
    rows.sort(reverse=True)
    out = [f"  {len(rows)} held-out recording" + ("" if len(rows) == 1 else "s") + (f" (the {RECORDINGS} with the largest error are listed)" if len(rows) > RECORDINGS else "") + ":",
           "    recording                          frames      dots   median err    bias   within 20   after its own scale fix"]
    for _m, k, s, f, nf in rows[:RECORDINGS]:
        out.append(f"    {names[k][:32]:<32}{nf:>8}{num(s['n']):>10}  {pct(s['median'], 7)}  {pct(s['bias'], 5)}   {100 * s['w20']:6.0f} %        {pct(f, 7)}")
    meds = np.array([r[0] for r in rows])
    out.append(f"  across recordings: median error from {100 * meds.min():.1f} % to {100 * meds.max():.1f} % (their median {100 * np.median(meds):.1f} %)")
    key["recordings"] = len(rows)
    if T is not None and T.get("session_of_dot") is not None:
        tm = np.array([float(np.median(T["rel"][T["session_of_dot"] == k])) for k in np.unique(T["session_of_dot"])])
        out.append(f"  training frames: {tm.size} recording" + ("" if tm.size == 1 else "s") + f", median error from {100 * tm.min():.1f} % to {100 * tm.max():.1f} % (their median {100 * np.median(tm):.1f} %)")
    return out


def sec_in_picture(H, T, range_m, key):
    out = ["  by picture row (top of the picture first):"]
    out.append("    rows (share of height)      dots   share   held-out err    bias   within 20    training err    bias")
    hb = band_of(H["fv"], ROW_BANDS)
    tb = band_of(T["fv"], ROW_BANDS) if T is not None else None
    best_rows = []
    for b in range(ROW_BANDS):
        sel = hb == b
        if not sel.any():
            continue
        s = stats(H["rel"][sel], H["sgn"][sel])
        tr = stats(T["rel"][tb == b], T["sgn"][tb == b]) if T is not None and (tb == b).any() else None
        out.append(f"    {100 * b // ROW_BANDS:>3} - {100 * (b + 1) // ROW_BANDS:>3} %       {num(s['n']):>12}  {100 * s['n'] / len(hb):5.1f} %   {pct(s['median'], 7)}   {pct(s['bias'], 5)}   {100 * s['w20']:6.0f} %"
                   + (f"      {pct(tr['median'], 7)}  {pct(tr['bias'], 5)}" if tr else ""))
        best_rows.append((s["median"], b))
    if best_rows:
        key["worst_row_band"] = max(best_rows)[1]
    out += ["", "  by picture column (left first):", "    columns (share of width)    dots   share   held-out err    bias   within 20    training err    bias"]
    hc = band_of(H["fu"], COL_BANDS)
    tc_ = band_of(T["fu"], COL_BANDS) if T is not None else None
    for b in range(COL_BANDS):
        sel = hc == b
        if not sel.any():
            continue
        s = stats(H["rel"][sel], H["sgn"][sel])
        tr = stats(T["rel"][tc_ == b], T["sgn"][tc_ == b]) if T is not None and (tc_ == b).any() else None
        out.append(f"    {100 * b // COL_BANDS:>3} - {100 * (b + 1) // COL_BANDS:>3} %       {num(s['n']):>12}  {100 * s['n'] / len(hc):5.1f} %   {pct(s['median'], 7)}   {pct(s['bias'], 5)}   {100 * s['w20']:6.0f} %"
                   + (f"      {pct(tr['median'], 7)}  {pct(tr['bias'], 5)}" if tr else ""))
    out += ["", "  held-out median error, rows (down) by columns (across):", "    rows \\ columns   " + "".join(f"{100 * b // COL_BANDS:>3}-{100 * (b + 1) // COL_BANDS:<3}%  " for b in range(COL_BANDS))]
    for r in range(ROW_BANDS):
        cells = []
        for c in range(COL_BANDS):
            sel = (hb == r) & (hc == c)
            cells.append(f"{100 * np.median(H['rel'][sel]):7.1f}  " if sel.sum() >= 50 else "      -   ")
        out.append(f"    {100 * r // ROW_BANDS:>3}-{100 * (r + 1) // ROW_BANDS:<3}%        " + "".join(cells))
    return out


def sec_alignment(H, range_m, key):
    sh, tab = H.get("shifts") or (), H.get("shift_rel")
    if not sh or tab is None or len(tab) == 0:
        return ["the alignment probe was not run"]
    med = np.median(np.asarray(tab, np.float64), axis=0).reshape(len(sh), len(sh))
    k0 = list(sh).index(0) if 0 in sh else None
    best = np.unravel_index(int(np.argmin(med)), med.shape)
    if k0 is not None and med[k0, k0] <= med[best] + 1e-9:                      # a tie goes to the dot's own cell
        best = (k0, k0)
    out = [f"  median error at {len(tab):,} held-out dots when the map is read at an offset from the dot's own cell (cells of the network's map; down, right):",
           "    offset down \\ right   " + "".join(f"{dx:>+8d}" for dx in sh)]
    for i, dy in enumerate(sh):
        out.append(f"    {dy:>+8d}            " + "".join(f"{100 * med[i, j]:7.1f}%" for j in range(len(sh))))
    if k0 is not None:
        base = float(med[k0, k0])
        out.append(f"  at the dot's own cell {100 * base:.1f} %; the lowest is {100 * med[best]:.1f} % at {sh[best[0]]:+d} down and {sh[best[1]]:+d} right"
                   + (" (the same place)" if best == (k0, k0) else f" ({100 * (base - med[best]):.1f} points better)"))
        key["align_best"] = (int(sh[best[0]]), int(sh[best[1]]))
        key["align_gain"] = float(base - med[best])
        key["align_base"] = base
    return out


def sec_trust(H, T, range_m, key):
    out = ["  trust level of the dot's cell (how many dots it holds and how well they agree):", "    level      " + "      dots   share   held-out err    bias   within 20" + ("    training err" if T is not None else "")]
    for k, name in ((2, "high"), (1, "middle"), (0, "low")):
        sel = H["level"] == k
        if not sel.any():
            continue
        s = stats(H["rel"][sel], H["sgn"][sel])
        tr = stats(T["rel"][T["level"] == k]) if T is not None and (T["level"] == k).any() else None
        out.append(f"    {name:<8}{num(s['n']):>12}  {100 * s['n'] / len(H['level']):5.1f} %   {pct(s['median'], 7)}   {pct(s['bias'], 5)}   {100 * s['w20']:6.0f} %" + (f"      {pct(tr['median'], 7)}" if tr else ""))
    if not (H["level"] >= 0).any():
        return ["trust levels are not available (the weights were switched off)"]
    return out


def sec_worst(H, names, frame_ids, range_m, key):
    order, start, end = groups(H["frame"])
    rows = []
    for s, e in zip(start, end):
        if e - s < MIN_FRAME_DOTS:
            continue
        idx = order[s:e]
        f = int(H["frame"][idx[0]])
        rows.append((float(np.median(H["rel"][idx])), f, e - s, float(np.median(H["sgn"][idx])), float(np.median(H["true"][idx]))))
    rows.sort(reverse=True)
    sess = H.get("session_of_dot")
    out = [f"  the {min(WORST, len(rows))} held-out frames with the largest median error (of {len(rows)} with at least {MIN_FRAME_DOTS} dots), then the smallest:",
           "    frame id                          recording                       dots   median err    bias   median distance (m)"]

    def one(r):
        _m, f, n, b, dist = r
        who = names[int(sess[np.flatnonzero(H["frame"] == f)[0]])] if sess is not None else ""
        return f"    {str(frame_ids[f])[:32]:<32}  {who[:28]:<28}{n:>8}  {pct(r[0], 7)}  {pct(b, 5)}   {dist:10.1f}"
    out += [one(r) for r in rows[:WORST]]
    rest = rows[WORST:][-5:]
    if rest:
        out.append("    ...")
        out += [one(r) for r in rest]
    return out


def key_lines(key):
    f = lambda v: pct(v, 0).strip() if v is not None else "-"         # noqa: E731
    out = []
    h, t = key.get("held"), key.get("train")
    if h:
        out.append(f"held-out median error {f(h['median'])} ({100 * h['w20']:.0f} % of dots within 20 %), bias {f(h.get('bias'))}" + (f"; training frames {f(t['median'])}" if t else ""))
    if "cell_floor" in key:
        out.append(f"the best a one-answer-per-cell network could do on these held-out dots: {f(key['cell_floor'])}")
    if "row_only" in key:
        out.append(f"a rule that knows only the picture row: {f(key['row_only'])}; one constant answer: {f(key.get('constant'))}")
    if "fix_all" in key:
        out.append(f"with a scale fix: whole set {f(key['fix_all'])}" + (f", per recording {f(key.get('fix_recording'))}" if "fix_recording" in key else "") + f", per frame {f(key.get('fix_frame'))}")
    if "slope_held" in key:
        out.append(f"slope of ln(answer) on ln(truth): held-out {key['slope_held']:.2f}" + (f", training {key['slope_train']:.2f}" if "slope_train" in key else "") + " (1.00 = no squash)")
    if "align_gain" in key:
        out.append(f"alignment probe: the lowest error is {key['align_best'][0]:+d} down and {key['align_best'][1]:+d} right, {100 * key['align_gain']:.1f} points better than at the dot's own cell")
    if "worst_row_band" in key:
        out.append(f"the picture row band with the largest error: {100 * key['worst_row_band'] // ROW_BANDS} - {100 * (key['worst_row_band'] + 1) // ROW_BANDS} % of the height")
    return out or ["no numbers"]


# ---------------------------------------------------------------- the report
def build_report(info):
    """The text of the diagnostic.  info: {"generated", "settings": [(label, value)], "history": [epoch dicts], "epochs", "best_epoch", "range_m",
    "held", "train": what lidar_net.collect_dots gave (train may be None), "held_frames", "train_frames": [{"id", "session"}], "extra": [(title, [lines])]}.  -> str."""
    range_m = float(info.get("range_m") or 30.0)
    key = {}
    H, T = prep(info.get("held"), range_m), prep(info.get("train"), range_m)
    names, held_ids = [], []
    for part, d in (("held_frames", H), ("train_frames", T)):
        if d is None:
            continue
        frames = info.get(part) or []
        ids = [str(fr.get("id", k)) for k, fr in enumerate(frames)]
        sess = [str(fr.get("session") or "") for fr in frames]
        if part == "held_frames":
            names = sorted(set(sess))
            held_ids = ids
        have = sorted(set(sess))
        idx = {s: i for i, s in enumerate(have if part == "train_frames" else names)}
        if sess and int(d["frame"].max()) < len(sess):
            table = np.array([idx[s] for s in sess], np.int64)
            d["session_of_dot"] = table[d["frame"]]
    lines = head_lines(info)
    if H is None:
        return "\n".join(lines + ["", "There are no held-out dots to read: the rest of the report could not be made."]) + "\n"

    sections = [("epochs", lambda: sec_epochs(info, key)), ("overall", lambda: sec_overall(H, T, range_m, key)), ("error by labelled distance", lambda: sec_by_distance(H, T, range_m, key)),
                ("what other answers would score", lambda: sec_ceilings(H, T, range_m, key)), ("how much of the error is scale", lambda: sec_scale(H, T, range_m, key)),
                ("recording by recording (held-out)", lambda: sec_recordings(H, T, names, range_m, key)), ("where in the picture", lambda: sec_in_picture(H, T, range_m, key)),
                ("alignment probe (held-out)", lambda: sec_alignment(H, range_m, key)), ("trust levels", lambda: sec_trust(H, T, range_m, key)),
                ("worst frames (held-out)", lambda: sec_worst(H, names, held_ids, range_m, key))]
    body = []
    for title, fn in sections:
        try:
            part = fn()
        except Exception as e:  # noqa: BLE001  one section failing must not take the rest of the page with it
            part = [f"  (this section could not be made: {type(e).__name__}: {e})"]
        body += ["", f"== {title} ==", *part]
    for title, extra in info.get("extra") or []:
        if extra:
            body += ["", f"== {title} ==", *["  " + str(x) for x in extra]]
    return "\n".join(lines + ["", "== key numbers =="] + ["  " + x for x in key_lines(key)] + body) + "\n"
