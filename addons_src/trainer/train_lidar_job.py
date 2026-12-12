"""train_lidar_job.py - trains the LiDAR network (a camera-only depth heat map) and judges it at LiDAR dots it has not seen.
Run by the Trainer as   python train_lidar_job.py <run>/job.json   and by hand as   python train_lidar_job.py --selftest   (a few seconds of training on made-up pictures, to find out
whether PyTorch and this code work on this computer before hours are spent on a real run).

What it does, in order:
    1  reads <run>/lidar/frames.json (the Trainer wrote it: the frames that train and the frames that are held out, whole recordings or blocks, and the camera of the recordings)
       and prints what is in it: how many, the histogram of dot distances, the maximum range, warnings about the camera
    2  the plain baseline: a fifth of the dots of every held-out frame are hidden and filled in from the others by interpolation (nearest dot, the four nearest), given all of them,
       one in ten and one in a hundred.  This needs no PyTorch.  With size "baseline" the run ends here.
    3  the network, from scratch (lidar_net): the loss only at real dots, each cell pulling as hard as it can be trusted (how many dots it holds, how well they agree; the "weights"
       setting, on unless switched off), no zoom or scale change, scored at the held-out dots after every epoch (not weighted), and at a sample of the training frames the same way
       (the training error); the best epoch is kept.  The "head" setting says what the network answers with: "bins" (the default; a spread of chances over `bins` distance ranges, with
       a bell of credit `softness` per cent wide around the true distance) or "number" (one number per cell, as before).  The "support" setting (on unless switched off) adds the second
       answer, "insufficient LiDAR support": which cells have no dots near them and so cannot be answered (lidar_data.support_labels; the radii are set from the training frames)
    4  the verdict: the network's error at the hidden dots next to the baseline's at the same dots, by distance range, and which shares of dots the baseline needs to do as well
    5  box by box (lidar_eval): the held-out boxes that have a confirmed distance, answered by the network (the middle half of the box on its map), by plain interpolation from the
       dots around the box, and by each geo model (.opdm) of the project; boxes.json in the run folder.  The plain-interpolation size does this too, without the network.
    6  the diagnostic (lidar_diag): one plain-text report of where the best epoch's error sits (by distance, recording, place in the picture, scale, alignment ...), written to diagnostic.txt in
       the run folder and kept in the model file's header (trained.diagnostic), for the Trainer's Diagnostic window; it never fails a run
    6b the maps (lidar_maps): where in the picture the best epoch's error sits, as pictures (error_map.png, bias_map.png, gap_map.png, count_map.png, examples.png) and as numbers
       (maps.csv, maps.npz) in the run folder, made from the dots the diagnostic read; with "raw_dots" in the job (a sweep sets it) every dot is kept too (dots_heldout.npz, dots_train.npz);
       it never fails a run
    7  the model file (.oplm, lidar_model) in the project's Distance folder, and result.json for the Trainer
"""
import json
import os
import shutil
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import numpy as np  # noqa: E402

import job_common as jc  # noqa: E402
import lidar_calib as lcal  # noqa: E402
import lidar_data as ld  # noqa: E402
import lidar_eval as le  # noqa: E402
import lidar_model as lm  # noqa: E402

DEFAULTS = {"range_m": None, "seed": 0, "lr": 2e-3, "patience": 0, "workers": None, "weights": True, "head": "bins", "bins": 64, "softness": 10, "cores": 0, "weight_decay": "soft", "support": True}


def fail(job, message):
    print(message, flush=True)
    jc.write_result(job, ok=False, message=message)
    return 1


def frame_of(r):
    return ld.Frame(r["id"], r.get("session", ""), int(r.get("index", 0)), r["image"], r["depth"], int(r.get("width", 0)), int(r.get("height", 0)), 0, bool(r.get("annotated")))


def verdict(sc_net, base):
    """Lines that say how the network's error at the hidden dots compares with the baseline's: for each share of dots the baseline is given, whether the network (given none) is better."""
    if not sc_net or not sc_net.get("n"):
        return ["no held-out dots: nothing to compare"]
    net = sc_net["median_rel"]
    best = {}
    for r in base.get("rows", []):
        if r["scores"]["n"]:
            m = r["scores"]["median_rel"]
            if r["keep"] not in best or m < best[r["keep"]][0]:
                best[r["keep"]] = (m, r["method"], r["known_per_frame"])
    out = [f"the network, given no dots: median error {100 * net:.1f} % at {sc_net['n']:,} hidden dots"]
    for keep in sorted(best, reverse=True):
        m, method, kn = best[keep]
        out.append(f"  plain interpolation ({method}) given {100 * keep:g} % of the other dots (~{kn:.0f} per frame): {100 * m:.1f} %  ->  the network is " + ("better" if net < m else "not better"))
    beaten = [k for k in best if net < best[k][0]]
    if not best:
        out.append("there is no baseline to compare with")
    elif len(beaten) == len(best):
        out.append("so the network beats plain interpolation even when that is given every other dot.")
    elif beaten:
        out.append(f"so the network beats plain interpolation only when that is given {100 * max(beaten):g} % of the other dots or fewer.")
    else:
        out.append(f"so the network does not beat plain interpolation here, not even when that is given only {100 * min(best):g} % of the other dots.")
    return out


def prep_text(prep):
    """The log line (or two) about the work done before the job started, from job["prep"] (the Trainer made it): how many pictures were listed and chosen, and how long each part took."""
    if not prep:
        return []
    bits = [f"{int(prep.get('listed', 0)):,} pictures listed, {int(prep.get('chosen', 0)):,} chosen"]
    for key, what in (("choose_s", "chosen from the list"), ("look_s", "files looked at"), ("link_s", "files linked"), ("stats_s", "dots counted")):
        if prep.get(key) is not None:
            bits.append(f"{what} in {float(prep[key]):.1f} s")
    return ["getting the frames ready: " + ", ".join(bits) + (f" ({int(prep['threads'])} threads)" if prep.get("threads") else "")]


def diagnostic_text(lnet, net, res, cfg, job, fr, train_rows, val_rows, extra, size_name, native, torch_version, keep=None):
    """The text of the diagnostic (lidar_diag.build_report) for the network `net` (the best epoch's): it reads every held-out dot and the dots of the same training frames the training error
    is read at, and says what the network answers there.  `extra` = [(title, lines)] the log already printed (baseline, boxes, calibration, weights).
    `keep`, a dict, is given what was read ("held", "train" and the training frames "probe") so the maps (lidar_maps) are made from the same dots without reading them again."""
    import lidar_diag as dg
    import lidar_distort as lx
    device = next(net.parameters()).device
    kw = dict(batch=max(1, min(16, int(cfg["batch"]) * 2)), workers=min(int(cfg.get("workers", 0)), 4), amp=device.type == "cuda", cal=cfg.get("weights"),
              threads=int(cfg.get("threads", 1)), seed=int(cfg["seed"]))
    w, h, range_m = int(cfg["width"]), int(cfg["height"]), float(cfg["range_m"])
    held = lnet.collect_dots(net, val_rows, w, h, range_m, device, shifts=dg.SHIFTS, per_frame_cap=dg.per_frame_cap(len(val_rows)), **kw)
    probe = ld.evenly_spaced(train_rows, ld.PROBE_FRAMES)
    train = lnet.collect_dots(net, probe, w, h, range_m, device, per_frame_cap=dg.per_frame_cap(len(probe)), **kw) if probe else None
    if keep is not None:
        keep.update(held=held, train=train, probe=probe)
    split = fr.get("split") or {}
    head = res.get("head")
    hist = res["history"]
    best = next((r for r in hist if r["epoch"] == res["best_epoch"]), {})
    settings = [("Trainer", job.get("trainer") or "?"), ("network", f"{size_name} ({cfg['size']}), {res['params']:,} parameters"),
                ("picture fed to it", f"{w} x {h} (recordings {native[0]} x {native[1]}), maximum range {range_m:g} m"),
                ("answers with", f"{head['bins']} distance ranges, credit bell {head['softness']:g} wide (in ln distance)" if head else "one number per cell"),
                ("insufficient LiDAR support", (f"said where there are no dots near: dot within {cfg['support']['r1']} cell(s) = supported, none within {cfg['support']['r2']} = empty, blank below a "
                                                f"{100 * cfg['support']['threshold']:.0f} % chance") if cfg.get("support") else "not said (a distance in every cell)"),
                ("trust weights", "on" if cfg.get("weights") else "off"), ("weight decay", f"{cfg['weight_decay']} ({ld.WEIGHT_DECAY[cfg['weight_decay']]:g})"),
                ("learning rate (peak)", f"{cfg['lr']:g}"), ("batch", cfg["batch"]), ("seed", cfg["seed"]),
                ("epochs", f"{len(hist)} run of {cfg['epochs']}, best epoch {res['best_epoch']}" + (" (stopped early)" if len(hist) < cfg["epochs"] else "")),
                ("frames", f"{len(train_rows):,} training, {len(val_rows):,} held out" + (f", {split['gap']:,} left out between them" if split.get("gap") else "")),
                ("split", f"{split.get('mode_used', split.get('mode', '?'))}, one in {split.get('train_stride', 1)} trains, one in {split.get('val_stride', 1)} is scored"
                          + (f", {split['skip']:,} skipped" if split.get("skip") else "")),
                ("held-out dots read", f"{len(held['true']):,}" + (f" ({held['capped']} frames thinned to at most {held['cap']:,} dots each)" if held.get("capped") else " (all of them)")),
                ("training dots read", (f"{len(train['true']):,} in {len(probe)} frames" + (f" ({train['capped']} thinned to at most {train['cap']:,} dots each)" if train.get("capped") else " (all of them)")) if train else "none"),
                ("training pictures", " ".join(x.strip() for x in lx.describe(lx.clean(job.get("distortions")))).replace("training pictures: ", "", 1)),
                ("device", f"{res['device']}, PyTorch {torch_version}"),
                ("best epoch's scores", f"held out {100 * best.get('val_median_rel', float('nan')):.1f} %" + (f", training frames {100 * best['train_median_rel']:.1f} %" if best.get("train_median_rel") is not None else ""))]
    return dg.build_report({"generated": time.strftime("%Y-%m-%d %H:%M"), "settings": settings, "history": hist, "epochs": cfg["epochs"], "best_epoch": res["best_epoch"], "range_m": range_m,
                            "held": held, "train": train, "held_frames": [{"id": r["id"], "session": r.get("session", "")} for r in val_rows],
                            "train_frames": [{"id": r["id"], "session": r.get("session", "")} for r in probe], "extra": extra})


def frame_error_file(lnet, net, cfg, train_rows, val_rows, run_dir, best_epoch):
    """Reads the network's answer at the dots of EVERY frame of the run (training and held out, at most a thousand dots each) and writes the median error of each picture to
    <run>/frame_errors.json (lidar_fix.write_errors).  -> how many pictures are in it."""
    import lidar_fix as lf
    device = next(net.parameters()).device
    rows = list(val_rows) + list(train_rows)
    sides = ["val"] * len(val_rows) + ["train"] * len(train_rows)
    w, h, range_m = int(cfg["width"]), int(cfg["height"]), float(cfg["range_m"])
    kw = dict(batch=max(1, min(16, int(cfg["batch"]) * 2)), workers=min(int(cfg.get("workers", 0)), 4), amp=device.type == "cuda", cal=None, threads=int(cfg.get("threads", 1)), seed=int(cfg["seed"]))
    cap = max(300, min(1000, 3000000 // max(1, len(rows))))
    col = lnet.collect_dots(net, rows, w, h, range_m, device, per_frame_cap=cap, **kw)
    out = lf.frame_errors(col, rows, sides, range_m, ld.DMIN)
    lf.write_errors(run_dir, out, best_epoch, range_m)
    return len(out)


def examples_for(lnet, net, cfg, val_rows, range_m, pw, ph):
    """The pictures of examples.png: lidar_maps.EXAMPLES held-out pictures evenly spaced through the ones this run scores, each with its picture, the error at its dots and the network's depth map."""
    import lidar_diag as dg
    import lidar_maps as lmaps
    from PIL import Image
    rows = ld.evenly_spaced(val_rows, lmaps.EXAMPLES)
    if not rows:
        return []
    device = next(net.parameters()).device
    kw = dict(batch=max(1, min(16, int(cfg["batch"]) * 2)), workers=0, amp=device.type == "cuda", cal=None, threads=1, seed=int(cfg["seed"]))
    d = dg.prep(lnet.collect_dots(net, rows, int(cfg["width"]), int(cfg["height"]), range_m, device, per_frame_cap=1500, **kw), range_m)
    items = []
    for k, r in enumerate(rows):
        sel = (d["frame"] == k) if d is not None else np.zeros(0, bool)
        rel = d["rel"][sel] if d is not None else np.zeros(0)
        items.append({"id": r["id"], "session": r.get("session", ""), "photo": Image.open(r["image"]).convert("RGB"),
                      "dots": (d["fu"][sel], d["fv"][sel], rel) if d is not None else ([], [], []), "depth": lnet.predict(net, {"input": [pw, ph], "support": cfg.get("support")}, r["image"], blank=True),
                      "median": float(np.median(rel)) if len(rel) else None})
    return items


def maps_step(lnet, net, res, cfg, job, fr, train_rows, val_rows, keep, size_name, say, pw, ph):
    """Where in the picture the network is wrong (lidar_maps): the error, bias, gap and count maps as pictures, the numbers behind them, six held-out pictures, and (when the job says
    raw_dots, as a sweep does) every dot read.  Made from the dots the diagnostic read, for the network of the best epoch, in the run folder.  -> what lidar_maps.write_all gave, or None."""
    import lidar_maps as lmaps
    if not keep.get("held"):
        say("\n(No maps: the held-out dots were not read.)")
        return None
    split = fr.get("split") or {}
    best = next((r for r in res["history"] if r["epoch"] == res["best_epoch"]), {})
    title = (f"{size_name}, best epoch {res['best_epoch']} of {cfg['epochs']}, one in {split.get('train_stride', 1)} pictures trains, one in {split.get('val_stride', 1)} is scored"
             f"  |  held-out error {100 * best.get('val_median_rel', float('nan')):.1f} %")
    meta = {"title": title, "size": cfg["size"], "size_name": size_name, "epochs": int(cfg["epochs"]), "best_epoch": int(res["best_epoch"]), "parameters": int(res["params"]), "seed": int(cfg["seed"]),
            "lr": float(cfg["lr"]), "train_stride": split.get("train_stride", 1), "val_stride": split.get("val_stride", 1), "frames_train": len(train_rows), "frames_val": len(val_rows),
            "held_out_median": best.get("val_median_rel"), "train_median": best.get("train_median_rel"), "network": "the best epoch's (the one in the model file)"}
    items = None
    try:
        items = examples_for(lnet, net, cfg, val_rows, float(cfg["range_m"]), pw, ph)
    except Exception as e:  # noqa: BLE001  the pictures are a courtesy; the maps stand without them
        traceback.print_exc()
        say(f"\n(The example pictures could not be made: {type(e).__name__}: {e}.)")
    out = lmaps.write_all(job["run_dir"], keep["held"], keep.get("train"), float(cfg["range_m"]), meta=meta, examples=items, raw=bool(job.get("raw_dots")),
                          frame_ids_held=[r["id"] for r in val_rows], frame_ids_train=[r["id"] for r in (keep.get("probe") or [])])
    say("")
    for line in out["notes"]:
        say(line)
    return out


def run(job, say=None):
    say = say or (lambda text="": print(text, flush=True))
    P = dict(DEFAULTS, **(job.get("params") or {}))
    run_dir = job["run_dir"]
    with open(os.path.join(run_dir, "lidar", "frames.json"), encoding="utf-8") as f:
        fr = json.load(f)
    train_rows, val_rows = fr["train"], fr["val"]
    camera = fr.get("camera") or {}
    stats = fr.get("stats") or {}
    if not train_rows:
        return fail(job, "There are no training frames.")
    if not val_rows:
        return fail(job, "There are no held-out frames: nothing could say how good the network is.")
    range_m = float(P["range_m"] or stats.get("suggested_range") or 30.0)
    seed = int(P["seed"])
    size = job["size"]
    say(f"{len(train_rows)} training frames, {len(val_rows)} held out" + (f", {fr['split'].get('gap', 0)} left out between them" if fr.get("split", {}).get("gap") else "")
        + (f", {fr['split']['skip']:,} skipped by the strides (one in {fr['split'].get('train_stride', 1)} trains, one in {fr['split'].get('val_stride', 1)} is scored)" if fr.get("split", {}).get("skip") else "")
        + f" ({fr['split'].get('mode_used', fr['split'].get('mode', '?'))}" + (f"; {fr['split']['note']}" if fr["split"].get("note") else "") + ")")
    for line in prep_text(job.get("prep")):
        say(line)
    for line in lcal.result_text(fr.get("calibration")):
        say(line)
    import lidar_fix as lf
    if lf.report_text(fr.get("fixes")):
        say(lf.report_text(fr.get("fixes")))
    for line in ld.hist_text(stats, range_m):
        say(line)
    for w in camera.get("warnings", []):
        say("warning: " + w)
    W, H = (camera.get("image_size") or [train_rows[0]["width"], train_rows[0]["height"]])
    pw, ph = ld.net_size(W, H, int(job.get("imgsz") or 320))

    val_frames = [frame_of(r) for r in val_rows]
    t0 = time.time()
    threads = ld.io_threads(P.get("cores"))
    base = ld.baseline_eval(val_frames, range_m, seed=seed, workers=threads)
    for line in ld.baseline_text(base):
        say(line)
    with open(os.path.join(run_dir, "baseline.json"), "w", encoding="utf-8") as f:
        json.dump(base, f, indent=1)
    say(f"(the baseline took {time.time() - t0:.1f} s, reading with {threads} threads)")
    box_rows = fr.get("boxes") or []

    def box_report(net_map=None):
        """The held-out boxes with a confirmed distance, judged one by one (the network when there is one, the dots around the box, each geo model); printed and kept in boxes.json."""
        res = le.evaluate(box_rows, val_frames, range_m, geo_paths=job.get("geo_models") or [], net_map=net_map, lib_dir=job.get("lib_dir"))
        say("")
        for line in le.boxes_text(res):
            say(line)
        for line in le.box_verdict(res):
            say(line)
        with open(os.path.join(run_dir, "boxes.json"), "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
        return res

    base_rows = [{"method": r["method"], "keep": r["keep"], "known_per_frame": r["known_per_frame"], "median_rel": r["scores"]["median_rel"], "within_20": r["scores"]["within_20"],
                  "mae_m": r["scores"]["mae_m"], "n": r["scores"]["n"]} for r in base["rows"]]
    if size == "baseline":
        msg = ("Plain interpolation only, no network was trained, so no model was made. The error of the baseline at the held-out dots is in the log "
               "(and in baseline.json in the run folder).")
        bx = box_report()
        say("\n" + msg)
        jc.write_result(job, ok=True, kind="lidar_net", message=msg, baseline=base_rows, range_m=range_m, boxes=le.compact(bx), finished=time.time())
        return 0

    try:
        import lidar_net as lnet
        import torch
    except ImportError as e:
        return fail(job, f"PyTorch is not installed in the training Python ({e}), so the network cannot be trained. The baseline above does not need it.")
    workers = P["workers"] if P["workers"] is not None else ld.loader_workers(P.get("cores"))
    cal = None
    if P.get("weights", True):                                     # how far each cell can be trusted: set from the training frames, at the network's size
        t0 = time.time()
        cal = ld.calibrate_weights([frame_of(r) for r in train_rows], pw, ph, range_m, workers=threads)
        say("")
        for line in ld.weights_text(cal):
            say(line)
        say(f"(setting the weights took {time.time() - t0:.1f} s)")
        say("")
    else:
        say("")
        for line in ld.weights_text(None):
            say(line)
        say("")
    sup_cal = None
    if P.get("support", True):                                     # where the network is to say "insufficient LiDAR support": the radii of "near a dot" and "no dot anywhere near", from the training frames
        t0 = time.time()
        sup_cal = ld.calibrate_support([frame_of(r) for r in train_rows], pw, ph, range_m, workers=threads)
        say(f"(setting the support radii took {time.time() - t0:.1f} s; what they are is in the network's lines below)")
        say("")
    else:
        for line in ld.support_text(None):
            say(line)
        say("")
    head = ld.clean_head(P["head"], P["bins"], float(P["softness"]) / 100.0)             # the setting is in per cent of the distance; the network's own number is in ln distance
    cfg = {"size": size, "width": pw, "height": ph, "range_m": range_m, "epochs": int(job["epochs"]), "batch": int(job["batch"]), "lr": float(P["lr"]), "seed": seed,
           "workers": int(workers), "threads": int(threads), "patience": int(P["patience"]), "weights": cal, "head": head, "distortions": job.get("distortions"),
           "weight_decay": ld.clean_weight_decay(P["weight_decay"]), "support": ld.clean_support(sup_cal) if sup_cal else None, "support_calibration": sup_cal}
    best_pt = os.path.join(run_dir, "best_state.pt")
    res = lnet.train(train_rows, val_rows, cfg, log=lambda s: print(s, flush=True), on_best=lambda _e, st: torch.save(st, best_pt))
    sc, sh = res["scores"], res["scores_hidden"]
    say("\nHeld-out dots by distance range (the network sees the picture only):")
    for line in ld.scores_text(sh, "  "):
        say(line)
    if cal and sc and sc.get("by_trust"):
        say("\nAll held-out dots by how far their cell can be trusted (how many dots it holds, how well they agree; the same dots as the score, not weighted):")
        for line in ld.trust_text(sc["by_trust"], "  "):
            say(line)
    ssup = sc.get("support") if sc else None
    if ssup:
        say("")
        for line in ld.support_scores_text(ssup):
            say(line)
    say("")
    for line in verdict(sh, base):
        say(line)

    net = lnet.from_state(size, range_m, res["state"], head=res["head"], support=res["support"])
    bhead = {"input": [pw, ph], "support": res["support"]}              # what predict reads to blank the cells with insufficient LiDAR support
    bx = box_report(lambda f: lnet.predict(net, bhead, f.image, blank=True))
    try:                                                              # how far off the network was, picture by picture, for the Trainer's Correct dots window; it never fails a run
        t0 = time.time()
        n = frame_error_file(lnet, net, cfg, train_rows, val_rows, run_dir, res["best_epoch"])
        say(f"\nPer-picture errors: {n:,} pictures written to frame_errors.json ({time.time() - t0:.0f} s); the Trainer's Correct dots window lists the worst ones first.")
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        say(f"\n(The per-picture errors could not be made: {type(e).__name__}: {e}. The network and its model file are not affected.)")
    diag = None
    keep = {}                                                         # what the diagnostic reads, kept for the maps
    try:                                                              # the diagnostic can say it could not be made; it never fails the run or the model file
        t0 = time.time()
        extra = [("the baseline (plain interpolation at the hidden dots)", ld.baseline_text(base)), ("box by box", le.boxes_text(bx) + le.box_verdict(bx)),
                 ("calibration of the recordings", lcal.result_text(fr.get("calibration"))), ("the weights", ld.weights_text(cal)), ("insufficient LiDAR support", ld.support_text(cfg.get("support"), cfg.get("support_calibration")) + ld.support_scores_text(ssup)),
                 ("the distances of the dots", ld.hist_text(stats, range_m)),
                 ("the camera", list(camera.get("warnings", [])) or ["no warnings"])]
        diag = diagnostic_text(lnet, net, res, cfg, job, fr, train_rows, val_rows, extra, lm.SIZE_NAMES.get(size, size), (W, H), torch.__version__, keep=keep)
        with open(os.path.join(run_dir, "diagnostic.txt"), "w", encoding="utf-8") as f:
            f.write(diag)
        say(f"\nDiagnostic report: {len(diag.splitlines())} lines, made in {time.time() - t0:.0f} s (the Diagnostic button of the Trainer shows it, with Copy and Save as; it is also kept in the model file and as diagnostic.txt in the run folder).")
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        say(f"\n(The diagnostic report could not be made: {type(e).__name__}: {e}. The network and its model file are not affected.)")
    maps = None
    try:                                                              # the maps of where the error sits; they never fail the run or the model file either
        t0 = time.time()
        maps = maps_step(lnet, net, res, cfg, job, fr, train_rows, val_rows, keep, lm.SIZE_NAMES.get(size, size), say, pw, ph)
        if maps and maps["files"]:
            say(f"Maps: {len(maps['files'])} files made in {time.time() - t0:.0f} s (error_map.png, bias_map.png, gap_map.png, count_map.png, examples.png, maps.csv, maps.npz in the run folder).")
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        say(f"\n(The maps could not be made: {type(e).__name__}: {e}. The network and its model file are not affected.)")
    scores = {"dist_median_err": round(sh["median_rel"], 4), "dist_within_20": round(sh["within_20"], 4), "dist_mae_m": round(sh["mae_m"], 3)} if sh["n"] else {}
    best_row = next((r for r in res["history"] if r["epoch"] == res["best_epoch"]), {})
    cam = {k: camera.get(k) for k in ("image_size", "camera_matrix", "warnings", "consistent", "calibration")}
    trained = {"trainer": job.get("trainer"), "name": job.get("model_name") or None, "frames_train": len(train_rows), "frames_val": len(val_rows), "split": fr.get("split"), "seed": seed, "epochs": cfg["epochs"],
               "best_epoch": res["best_epoch"], "batch": cfg["batch"], "lr": cfg["lr"], "weight_decay": cfg["weight_decay"], "device": res["device"], "torch": torch.__version__, "hidden_dots": sh["n"],
               "held_out_dots": sc["n"] if sc else 0, "histogram": {k: stats.get(k) for k in ("edges", "counts", "percentiles", "dots", "frames")}, "boxes": le.compact(bx),
               "cell_weights": cal, "by_trust": sc.get("by_trust") if sc else None, "head": res["head"], "support": res["support"],
               "support_calibration": sup_cal, "support_scores": ssup, "distortions": job.get("distortions"), "train_median_rel": best_row.get("train_median_rel"),
               "train_within_20": best_row.get("train_within_20")}
    if diag:
        trained["diagnostic"] = diag
    header = lm.make_header(size, (pw, ph), (W, H), range_m, ld.DMIN, camera=cam, params=res["params"], scores=scores, by_range=sh["bins"], baseline=base_rows, trained=trained,
                            head=res["head"], support=res["support"])
    model_path = lm.write(os.path.join(run_dir, "models", "lidar" + lm.EXT), header, lnet.state_bytes(res["state"]))
    saved = []
    mdirs = job.get("models_dirs") or []
    if mdirs:
        d = os.path.join(mdirs[0], "Distance")
        os.makedirs(d, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d_%H%M", time.localtime())
        dest, n = os.path.join(d, f"lidar_{size}_{stamp}{lm.EXT}"), 1
        while os.path.exists(dest):
            n += 1
            dest = os.path.join(d, f"lidar_{size}_{stamp}_{n}{lm.EXT}")
        shutil.copyfile(model_path, dest)
        saved.append(dest)
    info = dict(scores, epoch=res["best_epoch"], total_epochs=cfg["epochs"])
    with open(os.path.join(run_dir, "history.json"), "w", encoding="utf-8") as f:
        json.dump(res["history"], f, indent=1)
    jc.write_result(job, ok=True, kind="lidar_net", best=model_path, info=info, saved=saved, finished=time.time(), by_range=sh["bins"], baseline=base_rows, range_m=range_m,
                    history=res["history"], boxes=le.compact(bx), cell_weights=cal, by_trust=sc.get("by_trust") if sc else None, support=ssup, support_cfg=res["support"],
                    maps={"files": maps["files"], "summary": maps["summary"]} if maps and maps["files"] else None)
    say(f"\nDone. Best epoch {res['best_epoch']} of {cfg['epochs']}: median error {100 * sh['median_rel']:.1f} % at the hidden dots ({100 * sh['within_20']:.0f} % within 20 %)."
        + (f" At that epoch the training frames scored {100 * best_row['train_median_rel']:.1f} % ({100 * best_row['train_within_20']:.0f} % within 20 %)." if best_row.get("train_median_rel") is not None else ""))
    for p in saved:
        say(f"Saved as a new model: {p}")
    return 0


# ---------------------------------------------------------------- the self test
def make_selftest_job(folder, frames=24, size="n", epochs=3):
    """A made-up job: a ground plane seen from a camera (the distance of a pixel below the horizon is k / (row - horizon)), small pictures, a run folder in `folder`."""
    from PIL import Image
    W, H, horizon = 64, 48, 20
    rng = np.random.default_rng(0)
    os.makedirs(os.path.join(folder, "lidar", "images"), exist_ok=True)
    os.makedirs(os.path.join(folder, "lidar", "depth"), exist_ok=True)
    rows = {"train": [], "val": []}
    for k in range(frames):
        split = "val" if k % 4 == 3 else "train"
        rr = np.arange(H)[:, None] * np.ones((1, W))
        img = np.stack([np.clip(rr * 255.0 / H + rng.normal(0, 6, (H, W)), 0, 255)] * 3, 2).astype(np.uint8)
        depth = np.zeros((H, W), np.uint16)
        v, u = np.nonzero(rng.random((H, W)) < 0.15)
        keep = v > horizon
        v, u = v[keep], u[keep]
        depth[v, u] = np.round(40.0 / (v - horizon) * 1000).astype(np.uint16)
        name = f"st_{k:03d}"
        Image.fromarray(img).save(os.path.join(folder, "lidar", "images", name + ".jpg"), quality=92)
        Image.fromarray(depth).save(os.path.join(folder, "lidar", "depth", name + ".png"))
        rows[split].append({"id": name, "session": "st", "index": k, "image": os.path.join(folder, "lidar", "images", name + ".jpg"),
                            "depth": os.path.join(folder, "lidar", "depth", name + ".png"), "width": W, "height": H, "annotated": False})
    allf = [frame_of(r) for r in rows["train"] + rows["val"]]
    stats = ld.range_stats(allf, workers=2)
    with open(os.path.join(folder, "lidar", "frames.json"), "w", encoding="utf-8") as f:
        json.dump({"train": rows["train"], "val": rows["val"], "split": {"mode": "blocks", "gap": 0}, "camera": {"image_size": [W, H], "camera_matrix": None, "warnings": [], "consistent": True},
                   "stats": stats}, f)
    job = {"run_dir": folder, "type": "lidar_net", "size": size, "epochs": epochs, "batch": 4, "imgsz": W, "models_dirs": [os.path.join(folder, "project_models")],
           "trainer": "selftest", "params": {"range_m": 30.0, "seed": 0, "lr": 3e-3, "workers": 0}}
    with open(os.path.join(folder, "job.json"), "w", encoding="utf-8") as f:
        json.dump(job, f)
    return job


def selftest():
    import tempfile
    folder = tempfile.mkdtemp(prefix="lidar_selftest_")
    try:
        job = make_selftest_job(folder)
        job["raw_dots"] = True
        print("self test: made-up pictures of a flat ground, 3 epochs of the smallest network", flush=True)
        code = run(job)
        if code:
            print("SELF TEST FAILED: the run did not finish (see above)")
            return code
        import lidar_maps as lmaps
        missing = [n for n in lmaps.FILES + ("dots_heldout.npz", "dots_train.npz") if not os.path.exists(os.path.join(folder, n))]
        if missing:
            print(f"SELF TEST FAILED: the maps are not all there (missing: {', '.join(missing)})")
            return 1
        saved = (json.load(open(os.path.join(folder, "result.json"), encoding="utf-8")).get("saved") or [None])[0]
        import lidar_net as lnet
        model, header = lnet.load(saved)
        picture = json.load(open(os.path.join(folder, "lidar", "frames.json"), encoding="utf-8"))["val"][0]["image"]
        m = lnet.predict(model, header, picture)
        w, h = header["input"]
        if m.shape != (h, w) or not np.isfinite(m).all() or m.min() < ld.DMIN * 0.99 or m.max() > header["range_m"] * 1.01:
            print(f"SELF TEST FAILED: the map has the wrong shape or values ({m.shape}, {m.min():.2f} to {m.max():.2f} m)")
            return 1
        if not header.get("support"):
            print("SELF TEST FAILED: the model file does not say it answers \"insufficient LiDAR support\"")
            return 1
        d, p = lnet.predict_both(model, header, picture)
        if p is None or p.shape != m.shape or not ((p >= 0) & (p <= 1)).all():
            print("SELF TEST FAILED: the chance of support is missing or outside 0 to 1")
            return 1
        print(f"SELF TEST OK: a model file was written ({os.path.getsize(saved):,} bytes), read back, and gave a {w} x {h} map from {m.min():.1f} to {m.max():.1f} m; the maps and the raw dots were written")
        return 0
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    try:
        if "--selftest" in sys.argv:
            try:
                import torch  # noqa: F401
            except ImportError as e:
                print(f"SELF TEST: PyTorch is not installed in this Python ({e}). Install it (the Trainer's window can download it) and run this again.")
                sys.exit(2)
            code = selftest()
        else:
            code = run(jc.load_job())
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        try:
            if "--selftest" not in sys.argv:
                jc.write_result(jc.load_job(), ok=False, message=f"{type(e).__name__}: {e}")
        except Exception:  # noqa: BLE001
            pass
        code = 1
    sys.exit(code)
