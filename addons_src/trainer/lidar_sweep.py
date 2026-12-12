"""lidar_sweep.py - a parameter sweep of the LiDAR network: the same Trainer run again and again with other values of some of its settings, each run's results kept in a folder you choose.
No window and no PyTorch in this file (the training job is the Trainer's own, started by TrainingProject.start_run); the study window of the Workbench drives it (trainer_study.py).

What a sweep is:
    * the pictures, the held-out recordings, the calibration and every setting that is not varied are the Trainer's, as they stand when the run starts: a sweep never changes the Trainer's settings
    * the settings that can be varied (PARAMS): the network size, the epochs, Train on and Score on (one in N pictures), the held-out share, the learning rate, the weight decay, the batch size,
      the picture width, the seed, the trust weights and what the network answers with; "Stop early" is always off in a sweep (every run goes the whole way), so the runs are comparable
    * one run at a time, each a normal Trainer run (the Trainer's frozen copy of the pictures, the training job, the diagnostic, the maps), in the Trainer's runs folder
    * when a run ends its results are copied to  <output folder>/<sweep name>/run_NN_<what varied>/  and the Trainer's own copy of the run is deleted, so the project never fills up with a sweep:
          sweep_run.json      this run's record: what was varied, every setting it ran with, the numbers, the pictures it used, how long it took
          job.json, log.txt, result.json, history.json, history.csv, diagnostic.txt, frame_errors.json, boxes.json, baseline.json
          model.oplm          the network (never added to the project's models: take one in from here when you want it)
          error_map.png, bias_map.png, gap_map.png, count_map.png, examples.png, examples.json, maps.csv, maps.npz   (lidar_maps)
          dots_heldout.npz, dots_train.npz                                                                         every dot as read, to draw any other map
      and the sweep's own files:   sweep.json (what was set), runs.csv (one line a run), maps_sheet.png (the error maps side by side on one scale), README.txt
    * a run that already finished with the same settings on the same data is not run again (Resume), a sweep name that is taken becomes the next free "sweep N"
    * Train on and Score on are lists of equal length that pair by position: "1, 10, 50" with "2, 22, 80" is three runs (1 with 2, 10 with 22, 50 with 80)
Honest limits: the best epoch is chosen on the same held-out pictures that score it, so "best" is a little optimistic (the last epoch's error is kept beside it); two runs with a different
Score on score different pictures; and two networks of the same settings differ by a point or so from the seed alone.
"""
import csv
import hashlib
import json
import os
import re
import shutil
import time

import lidar_data as ld
import lidar_model as lm

FORMAT = "openpara-sweep-run"
LIDAR_TYPE = "lidar_net"
LIDAR_LABEL = "Distance: LiDAR network (the picture only)"
SHORT_LABEL = "Distance: LiDAR network"
ALWAYS = {"patience": 0}                              # what a sweep fixes (every run goes the whole way)
KEEP = ("job.json", "log.txt", "result.json", "history.json", "diagnostic.txt", "frame_errors.json", "boxes.json", "baseline.json", "error_map.png", "bias_map.png", "gap_map.png",
        "count_map.png", "examples.png", "examples.json", "maps.csv", "maps.npz", "dots_heldout.npz", "dots_train.npz")      # copied out of the Trainer's run folder
SIZE_CHOICES = [(k, n) for k, n in lm.SIZE_NAMES.items() if k != "baseline"]
GROUP = "inputs"                                      # (the study lists them as "<block>: inputs")


class Stopped(Exception):
    """The person pressed Stop."""


# ---------------------------------------------------------------- what can be varied
# id, label (the Trainer window's own words), group, kind (int | float | choice | bool), limits or choices, key in the run's settings
PARAMS = [
    {"id": "size", "label": "Size", "group": "net", "kind": "choice", "choices": [n for _k, n in SIZE_CHOICES]},
    {"id": "epochs", "label": "Epochs", "group": "train", "kind": "int", "lo": 1, "hi": 5000},
    {"id": "stride_train", "label": "Train on", "group": "data", "kind": "int", "lo": 1, "hi": 100000},
    {"id": "stride_val", "label": "Score on", "group": "data", "kind": "int", "lo": 1, "hi": 100000},
    {"id": "share", "label": "Held out (recordings, %)", "group": "data", "kind": "int", "lo": 1, "hi": 90},
    {"id": "lr", "label": "Learning rate", "group": "train", "kind": "float", "lo": 1e-6, "hi": 1.0},
    {"id": "weight_decay", "label": "Weight decay", "group": "train", "kind": "choice", "choices": list(ld.WEIGHT_DECAY)},
    {"id": "batch", "label": "Batch size", "group": "train", "kind": "int", "lo": 1, "hi": 256},
    {"id": "width", "label": "Picture width", "group": "net", "kind": "int", "lo": 64, "hi": 1024},
    {"id": "seed", "label": "Seed", "group": "train", "kind": "int", "lo": 0, "hi": 999999},
    {"id": "weights", "label": "Weight cells by how well their dots agree", "group": "train", "kind": "bool"},
    {"id": "support", "label": "Say \"insufficient LiDAR support\" where it cannot tell", "group": "train", "kind": "bool"},
    {"id": "head", "label": "Answer with", "group": "net", "kind": "choice", "choices": ["bins", "number"]},
    {"id": "bins", "label": "Distance ranges", "group": "net", "kind": "int", "lo": 8, "hi": 256},
    {"id": "softness", "label": "Softness (%)", "group": "net", "kind": "int", "lo": 1, "hi": 50},
]
BY_ID = {p["id"]: p for p in PARAMS}
SHORT = {"size": "", "epochs": "e", "stride_train": "t", "stride_val": "s", "share": "h", "lr": "lr", "weight_decay": "wd", "batch": "b", "width": "w", "seed": "seed", "weights": "wt", "support": "su", "head": "",
         "bins": "bins", "softness": "soft"}
OUTPUTS = [
    {"id": "err_best", "label": "Held-out error, best epoch (%)", "numeric": True},
    {"id": "err_last", "label": "Held-out error, last epoch (%)", "numeric": True},
    {"id": "within20", "label": "Within 20 %, best epoch (%)", "numeric": True},
    {"id": "train_err", "label": "Training-frames error, best epoch (%)", "numeric": True},
    {"id": "best_epoch", "label": "Best epoch", "numeric": True},
    {"id": "blank_dots", "label": "Dots in cells left blank, best epoch (%)", "numeric": True},
    {"id": "kept_err", "label": "Error at the dots that were answered, best epoch (%)", "numeric": True},
    {"id": "empty_blank", "label": "Empty cells left blank, best epoch (%)", "numeric": True},
    {"id": "minutes", "label": "Training time (minutes)", "numeric": True},
    {"id": "parameters", "label": "Network parameters", "numeric": True},
    {"id": "worst_cell", "label": "Worst map cell, error (%)", "numeric": True},
    {"id": "largest_gap", "label": "Largest gap, held out minus training (points)", "numeric": True},
    {"id": "pictures", "label": "Pictures (train / held out)", "numeric": False},
    {"id": "folder", "label": "Run folder", "numeric": False},
]
OUT_DEFAULT = ("err_best", "err_last", "minutes")                    # ticked when a sweep study is made


def size_name(key):
    return lm.SIZE_NAMES.get(key, key)


def size_key(text):
    """The size key ("k") of a size's name ("Speck"), of the key itself, or of its name in any case; ValueError when it is none of them."""
    t = str(text).strip().lower()
    for k, n in SIZE_CHOICES:
        if t in (k, n.lower()):
            return k
    raise ValueError(f"'{text}' is not a size of the LiDAR network. The sizes are " + ", ".join(n for _k, n in SIZE_CHOICES) + ".")


def parse_bool(text):
    t = str(text).strip().lower()
    if t in ("1", "true", "yes", "y", "on", "x"):
        return True
    if t in ("0", "false", "no", "n", "off"):
        return False
    raise ValueError(f"'{text}' is not yes/no.")


def convert(pid, text):
    """The value (the type the run's settings hold) of what was typed for the setting `pid`; ValueError with a plain sentence when it cannot be used."""
    p = BY_ID[pid]
    label, t = p["label"], str(text).strip()
    if pid == "size":
        return size_key(t)
    if p["kind"] == "choice":
        low = {c.lower(): c for c in p["choices"]}
        if t.lower() not in low:
            raise ValueError(f"{label}: '{text}' is not one of " + ", ".join(p["choices"]) + ".")
        return low[t.lower()]
    if p["kind"] == "bool":
        return parse_bool(t)
    try:
        v = int(t) if p["kind"] == "int" else float(t)
        if p["kind"] == "int" and float(t) != v:
            raise ValueError
    except ValueError:
        raise ValueError(f"{label}: '{text}' is not a " + ("whole number." if p["kind"] == "int" else "number.")) from None
    if not (p["lo"] <= v <= p["hi"]):
        raise ValueError(f"{label}: {text} is outside {p['lo']:g} to {p['hi']:g}.")
    return v


def param_text(pid, value):
    """The text shown for a setting's value (the form `convert` takes back)."""
    if pid == "size":
        return size_name(value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    return format(value, ".10g") if isinstance(value, float) else str(value)


def now_values(params, model_size):
    """{id: text} of every sweepable setting as the Trainer has it now (params: TrainingProject.lidar_params())."""
    out = {"size": size_name(model_size if model_size in lm.SIZE_NAMES and model_size != "baseline" else "n")}
    for p in PARAMS[1:]:
        out[p["id"]] = param_text(p["id"], params.get(p["id"]))
    return out


def study_params(params, model_size):
    """The inputs the study offers (study_iface's form) with the value the Trainer holds now."""
    now = now_values(params, model_size)
    return [{"id": p["id"], "group": GROUP, "label": p["label"], "kind": p["kind"] if p["kind"] in ("bool", "choice") else "text",
             "choices": ([n for _k, n in SIZE_CHOICES] if p["id"] == "size" else list(p["choices"])) if p["kind"] == "choice" else None, "now": now[p["id"]]} for p in PARAMS]


def effective(params, model_size, values):
    """What one run uses: (size key, the run's settings) from the Trainer's own (`params` = lidar_params()) with the typed `values` {id: text} put over them and the sweep's fixed settings;
    ValueError when a value cannot be used."""
    out = dict(params)
    size = model_size if model_size in lm.SIZE_NAMES and model_size != "baseline" else "n"
    for pid, text in values.items():
        if pid not in BY_ID:
            continue
        v = convert(pid, text)
        if pid == "size":
            size = v
        else:
            out[pid] = v
    out.update(ALWAYS)
    return size, out


# ---------------------------------------------------------------- the lists
def parse_list(text, pid):
    """'1, 10, 50' -> [1, 10, 50] for the setting `pid` (commas, semicolons or spaces between the entries); ValueError names the entry that cannot be used."""
    parts = [x for x in re.split(r"[,;\s]+", str(text).strip()) if x]
    if not parts:
        raise ValueError(f"{BY_ID[pid]['label']}: nothing is typed.")
    out = []
    for x in parts:
        v = convert(pid, x)
        out.append(v)
    return out


def paired(train_text, score_text):
    """[(train, score)] from the two lists of Train on and Score on, which pair by position; ValueError when they differ in length or an entry cannot be used."""
    a, b = parse_list(train_text, "stride_train"), parse_list(score_text, "stride_val")
    if len(a) != len(b):
        raise ValueError(f"Train on has {len(a)} {'entry' if len(a) == 1 else 'entries'} and Score on has {len(b)}: they must match, one Score on for each Train on.")
    return list(zip(a, b))


def design_rows(sizes, epochs, pairs, fixed=None):
    """The rows of a sweep table: for every size, every epochs value, every pair (Train on, Score on), in that order of nesting.  Each row is {id: text}; `fixed` is added to every row.
    A None in place of a size, an epochs value or half of a pair means that setting is not varied: it has no entry in the rows (give [None] for a whole list that is not used)."""
    rows = []
    for s in sizes:
        for e in epochs:
            for t, v in pairs:
                r = {}
                if s is not None:
                    r["size"] = s if isinstance(s, str) else size_name(s)
                if e is not None:
                    r["epochs"] = str(e)
                if t is not None:
                    r["stride_train"] = str(t)
                if v is not None:
                    r["stride_val"] = str(v)
                r.update(fixed or {})
                rows.append(r)
    return rows


# ---------------------------------------------------------------- folders and names
def clean_name(text, fallback="sweep"):
    t = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(text or "")).strip().strip(".")
    return t[:80] or fallback


def next_sweep_name(root, wanted=None):
    """`wanted` when no folder of that name is in `root`, else the first free "sweep N" (1, 2, ...).  A name that is typed and exists is the sweep that is being resumed: the caller decides."""
    if wanted:
        return clean_name(wanted)
    n = 1
    while os.path.exists(os.path.join(root, f"sweep {n}")):
        n += 1
    return f"sweep {n}"


def unique_sweep_name(root, wanted=None):
    """The name of a NEW sweep in `root`: `wanted` (made safe for a folder) when no folder of that name is there, else it with 2, 3 ... after it ("sweep 2"); no wanted name: the first free "sweep N".
    A sweep is never written over."""
    if not (wanted or "").strip():
        return next_sweep_name(root)
    name = clean_name(wanted)
    if not os.path.exists(os.path.join(root, name)):
        return name
    n = 2
    while os.path.exists(os.path.join(root, f"{name} {n}")):
        n += 1
    return f"{name} {n}"


def begin_sweep(root, name, meta=None):
    """Makes the folder <root>/<name> and writes README.txt and (with `meta`: what was set) sweep.json into it, unless they are there (a resumed sweep keeps its own).  -> the folder."""
    base = os.path.join(root, name)
    os.makedirs(base, exist_ok=True)
    sj = os.path.join(base, "sweep.json")
    if meta is not None and not os.path.exists(sj):
        with open(sj, "w", encoding="utf-8") as f:
            json.dump(dict(meta, format="openpara-sweep", name=name, started=time.strftime("%Y-%m-%d %H:%M:%S")), f, indent=1, default=str)
    if not os.path.exists(os.path.join(base, "README.txt")):
        with open(os.path.join(base, "README.txt"), "w", encoding="utf-8") as f:
            f.write(README)
    return base


def run_folder_name(index, values):
    """run_03_speck_e40_t10_s22: the number of the row and what the row varies."""
    bits = []
    for pid in (p["id"] for p in PARAMS):
        if pid in values:
            text = str(values[pid]).strip().lower()
            bits.append(clean_name(SHORT[pid] + text.replace(" ", ""), "x"))
    return f"run_{int(index):02d}" + ("_" + "_".join(bits) if bits else "")


def run_key(size, params, extra=None):
    """What a finished run must have been made with for Resume to take it: the network size and every setting of the run (not `cores`, which changes only the speed), and `extra` (the
    Trainer's distortions); nothing about the data (see data_mark)."""
    keep = {k: params.get(k) for k in sorted(params) if k not in ("cores",)}
    return hashlib.sha1(json.dumps([size, keep, extra], sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def data_mark(project):
    """What can be said about the pictures from the manifest alone (no file is read): the LiDAR pictures, the annotated ones, the recordings."""
    try:
        return ld.counts_of(project)
    except Exception:  # noqa: BLE001
        return {}


# ---------------------------------------------------------------- the records
def record_path(folder):
    return os.path.join(folder, "sweep_run.json")


def read_record(folder):
    """The record of the run in `folder` (its "folder" is where it is read, not where it was made), or None when the folder holds none."""
    try:
        with open(record_path(folder), encoding="utf-8") as f:
            j = json.load(f)
    except (OSError, ValueError):
        return None
    if not (isinstance(j, dict) and j.get("format") == FORMAT):
        return None
    j["folder"] = folder
    return j


def write_record(folder, rec):
    os.makedirs(folder, exist_ok=True)
    tmp = record_path(folder) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dict(rec, format=FORMAT), f, indent=1, default=str)
    os.replace(tmp, record_path(folder))


def _training_seconds(hist):
    """The training's own time: the sum of the epochs' times (each epoch row of the history holds that epoch's own seconds, not the time so far).  None when no row says."""
    secs = [float(r["seconds"]) for r in hist if isinstance(r, dict) and r.get("seconds") is not None]
    return round(sum(secs), 1) if secs else None


def metrics_of(result):
    """The numbers of a finished run (fractions) from its result.json."""
    hist = result.get("history") or []
    info = result.get("info") or {}
    ep = info.get("epoch")
    best = next((r for r in hist if r.get("epoch") == ep), hist[-1] if hist else {})
    last = hist[-1] if hist else {}
    return {"err_best": best.get("val_median_rel"), "err_last": last.get("val_median_rel"), "within20": best.get("val_within_20"), "within20_last": last.get("val_within_20"),
            "train_err": best.get("train_median_rel"), "train_err_last": last.get("train_median_rel"), "best_epoch": ep, "blank_dots": best.get("val_blanked"),
            "kept_err": best.get("val_kept_median_rel"), "empty_blank": best.get("val_empty_blanked"), "supported_blank": best.get("val_supported_blanked"), "epochs": info.get("total_epochs"), "epochs_run": len(hist),
            "mae_m": info.get("dist_mae_m"), "seconds": _training_seconds(hist)}


def case_outputs(rec, keys):
    """{output id: number or text} for the study's table from a run's record (percentages as numbers of per cent)."""
    m = (rec or {}).get("metrics") or {}
    mp = ((rec or {}).get("maps") or {})

    def pct(x):
        return None if x is None else round(100.0 * float(x), 2)
    secs = m.get("seconds") if m.get("seconds") is not None else (rec or {}).get("seconds")           # the training's own time (all its epochs), else the whole run's
    out = {"err_best": pct(m.get("err_best")), "err_last": pct(m.get("err_last")), "within20": pct(m.get("within20")), "train_err": pct(m.get("train_err")), "best_epoch": m.get("best_epoch"),
           "blank_dots": pct(m.get("blank_dots")), "kept_err": pct(m.get("kept_err")), "empty_blank": pct(m.get("empty_blank")),
           "minutes": None if secs is None else round(float(secs) / 60.0, 1), "parameters": (rec or {}).get("parameters"),
           "worst_cell": pct(mp.get("worst_cell_error")), "largest_gap": None if mp.get("largest_gap") is None else round(100.0 * float(mp["largest_gap"]), 2),
           "pictures": (lambda p: f"{p.get('train', 0):,} / {p.get('val', 0):,}" if p else None)((rec or {}).get("pictures")), "folder": (rec or {}).get("folder")}
    return {k: out.get(k) for k in keys}


# ---------------------------------------------------------------- one run
def frames_digest(run_dir):
    """(the pictures of a run, a fingerprint of which ones) from the run's frames.json: {"train": n, "val": n, "digest": text}; None when it cannot be read."""
    try:
        with open(os.path.join(run_dir, "lidar", "frames.json"), encoding="utf-8") as f:
            fr = json.load(f)
        ids = sorted(r["id"] for r in fr["train"]) + ["|"] + sorted(r["id"] for r in fr["val"])
        return {"train": len(fr["train"]), "val": len(fr["val"]), "digest": hashlib.sha1("\n".join(ids).encode("utf-8")).hexdigest()[:16], "split": fr.get("split")}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def history_csv(result, path):
    hist = result.get("history") or []
    cols = ["epoch", "loss", "val_median_rel", "val_within_20", "val_mae_m", "train_median_rel", "train_within_20", "train_mae_m", "seconds"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in hist:
            w.writerow(["" if r.get(c) is None else r.get(c) for c in cols])


def collect(run_dir, dest):
    """Copies what a finished (or failed) run left into `dest` (see KEEP; the model as model.oplm; history.csv) -> [names copied]."""
    os.makedirs(dest, exist_ok=True)
    got = []
    for name in KEEP:
        src = os.path.join(run_dir, name)
        if os.path.isfile(src):
            shutil.copyfile(src, os.path.join(dest, name))
            got.append(name)
    model = os.path.join(run_dir, "models", "lidar" + lm.EXT)
    if os.path.isfile(model):
        shutil.copyfile(model, os.path.join(dest, "model" + lm.EXT))
        got.append("model" + lm.EXT)
    try:
        with open(os.path.join(run_dir, "result.json"), encoding="utf-8") as f:
            history_csv(json.load(f), os.path.join(dest, "history.csv"))
            got.append("history.csv")
    except (OSError, ValueError):
        pass
    return got


def epoch_progress(text, state):
    """The last 'epoch k/N ... held out: median error X %' line of a log chunk -> 'epoch k/N, held out X %' (state keeps the last one between calls)."""
    for line in str(text).splitlines():
        m = re.match(r"epoch (\d+)/(\d+).*?held out: median error ([\d.]+) %", line)
        if m:
            state["epoch"], state["total"], state["err"] = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return f"epoch {state['epoch']}/{state['total']}, held out {state['err']:.1f} %" if "epoch" in state else None


def stage_text(stage, done, total):
    words = {"copy": "getting the pictures ready", "slam": "making the SLAM maps", "model": "reading the model", "start": "starting the training", "take": "taking the pictures"}
    return words.get(stage, stage) + (f" {done:,}/{total:,}" if total else "")


def find_done(base, key, mark):
    """A run in the sweep folder `base` that finished OK with this key on this data, whatever its folder is called (a table that was changed since renumbers its rows) -> (folder, record) or None."""
    for fn in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        d = os.path.join(base, fn)
        r = read_record(d)
        if r and r.get("status") == "ok" and r.get("key") == key and r.get("data") == mark:
            return d, r
    return None


def snapshot(tp):
    """What a sweep takes from the Trainer when it starts and holds to the end, so changing the Trainer's window during a sweep changes nothing in it: (lidar_params, size, distortions, data mark)."""
    m = tp.settings.get("model") or {}
    return {"params": dict(tp.lidar_params()), "size": m.get("size"), "type": m.get("type"), "distortions": json.loads(json.dumps(tp.settings.get("distortions"), default=str)),
            "data": data_mark(tp.lidar_data_project())}


def run_case(tp, values, *, index, out_root, sweep, python, me_name, progress, cancel, base=None, extra=None, poll=1.0, sleep=time.sleep):
    """Runs ONE row of a sweep on the TrainingProject `tp` (trainer_core) and keeps its results in <out_root>/<sweep>/run_NN_.../ -> the run's record (a dict; "status" is "ok" or "failed").
    values: {setting id: text} of the settings the row varies; base: snapshot(tp) taken when the sweep started (else taken now).
    progress(text) says what is going on; cancel() says whether Stop was pressed (-> Stopped; nothing of the run is kept).
    A run that already finished with the same settings on the same data is not run again (the record comes back with "resumed": True).  extra: put into the record (the sweep's own facts).
    Never changes tp's settings: the run is started with the size and the settings of the row given to start_run."""
    base = base or snapshot(tp)
    if base.get("type") != LIDAR_TYPE:
        raise ValueError(f"The Trainer's model is not '{SHORT_LABEL}'. A LiDAR sweep needs it: choose it on the Trainer's Model page.")
    size, params = effective(base["params"], base.get("size"), values)
    key = run_key(size, params, base.get("distortions"))
    mark = base.get("data")
    sweep_dir = os.path.join(out_root, sweep)
    folder = os.path.join(sweep_dir, run_folder_name(index, values))
    done = find_done(sweep_dir, key, mark)
    if done:
        d, old = done
        old.update(index=int(index), values=dict(values))
        write_record(d, old)                                       # the table's own numbering from now on; nothing else of the run is touched
        old["resumed"] = True
        progress("already done: kept as it was")
        return old
    if os.path.isdir(folder):
        shutil.rmtree(folder, ignore_errors=True)                  # a stopped or failed run, or one made with other settings: made again
    t0 = time.time()
    rec = {"index": int(index), "values": dict(values), "size": size, "size_name": size_name(size), "params": {k: params[k] for k in sorted(params)}, "key": key, "data": mark,
           "started": time.strftime("%Y-%m-%d %H:%M:%S"), "folder": folder, "status": "failed", "error": None}
    rec.update(extra or {})
    run_dir = None
    state = {}
    runs_before = _listing(getattr(tp, "runs_dir", None))
    try:
        def tick(stage, done_=0, total=0):
            progress(stage_text(stage, done_, total))
        job = tp.start_run(me_name, progress_cb=tick, python=python, stop=cancel, size=size, params=dict(params), sweep={"raw_dots": True})
        run_dir = job.run_dir
        while job.poll() is None:
            if cancel():
                job.stop()
                raise Stopped()
            text = epoch_progress(job.read_log(), state)
            if text:
                progress(text)
            sleep(poll)
        epoch_progress(job.read_log(), state)
        result = job.result() or {}
        ok = job.poll() == 0 and bool(result.get("ok"))
        rec["seconds"] = time.time() - t0
        rec["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
        rec["pictures"] = frames_digest(run_dir)
        if ok:
            rec.update(status="ok", metrics=metrics_of(result), maps=((result.get("maps") or {}).get("summary")), parameters=_parameters(run_dir))
        else:
            rec["error"] = result.get("message") or _tail(os.path.join(run_dir, "log.txt")) or "the training did not finish"
        rec["files"] = collect(run_dir, folder)
    except Stopped:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ == "Cancelled":                        # trainer_core.Cancelled: Stop pressed while the pictures were being got ready
            shutil.rmtree(folder, ignore_errors=True)
            raise Stopped() from None
        rec["error"] = str(e) if isinstance(e, ValueError) else f"{type(e).__name__}: {e}"
        rec["seconds"] = time.time() - t0
        if run_dir:
            try:
                rec["files"] = collect(run_dir, folder)
            except OSError:
                pass
    finally:
        if run_dir and os.path.isdir(run_dir):
            shutil.rmtree(run_dir, ignore_errors=True)            # the project keeps nothing of a sweep's runs
        elif run_dir is None:                                      # the run did not start (the training Python could not be started, say): whatever folder it made
            for name in _listing(getattr(tp, "runs_dir", None)) - runs_before:
                shutil.rmtree(os.path.join(tp.runs_dir, name), ignore_errors=True)
    write_record(folder, rec)
    return rec


def _listing(folder):
    try:
        return set(os.listdir(folder)) if folder else set()
    except OSError:
        return set()


def _parameters(run_dir):
    """The network's parameter count: from the model file's header."""
    h = lm.read_header(os.path.join(run_dir, "models", "lidar" + lm.EXT))
    try:
        return int(h["params"]) if h else None
    except (KeyError, TypeError, ValueError):
        return None


def _tail(path, n=12):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = [x for x in f.read().splitlines() if x.strip()]
        return "\n".join(lines[-n:])
    except OSError:
        return ""


# ---------------------------------------------------------------- the sweep's own files
README = """This folder is one sweep of the LiDAR network, made by OpenPara's Parametric Study with a Trainer wired in.

sweep.json         what was set: the settings that were varied, every one that was not, the pictures' counts, when it started
runs.csv           one line for each run: what it varied, its error (best epoch and last epoch), time, size, the worst cell of its map ... (errors in per cent)
maps_sheet.png     the error map of every run side by side, on ONE colour scale: where in the picture each run is wrong
run_NN_<what varied>/   one folder for each run:
    sweep_run.json   this run's record: the values it varied, every setting it ran with, its numbers, the pictures it used
    model.oplm       the network (the best epoch's); open it from the Trainer to use it
    error_map.png    median error of the held-out dots in each part of the picture (the same grid and the same colours in every run)
    bias_map.png     too near (blue) or too far (orange)
    gap_map.png      held-out error minus training error: where it does well on pictures it trained on and worse on new ones
    count_map.png    how many held-out dots stand behind each cell (grey cells in the maps have too few)
    examples.png     six held-out pictures, their dots coloured by error, and the network's depth map
    maps.csv         the numbers behind the maps, one line for each cell (per cent)
    maps.npz         the same as arrays (fractions) with the grid and the scales: numpy.load("maps.npz")
    dots_heldout.npz every held-out dot as read (frame, cell, fu, fv across and down the picture 0 to 1, true and pred metres, level) and the id of each frame
    dots_train.npz   the same for a sample of the training frames
    history.csv, history.json, log.txt, diagnostic.txt, frame_errors.json, boxes.json, baseline.json, result.json, job.json   as the Trainer writes them

The best epoch of a run is chosen on the same held-out pictures that score it, so its error is a little optimistic: err_last is the error of the last epoch.
Two runs with a different Score on score different pictures. Two networks of the same settings differ by about a point from the seed alone.
"""


def sheet_labels(rec):
    """(row label, column label) of a run in maps_sheet.png: rows are the size and the epochs, columns what else was varied (Train on / Score on first)."""
    v = rec.get("values") or {}
    row = " ".join(x for x in (v.get("size"), (f"{v['epochs']} ep" if "epochs" in v else None)) if x) or "run"
    cols = []
    if "stride_train" in v or "stride_val" in v:
        cols.append(f"{v.get('stride_train', '-')} / {v.get('stride_val', '-')}")
    for k in sorted(x for x in v if x not in ("size", "epochs", "stride_train", "stride_val")):
        cols.append(f"{SHORT.get(k) or k} {v[k]}")
    return row, ", ".join(cols) or "-"


def setting_text(r, pid):
    """What setting `pid` was in the run `r` (the value it ran with, whether the row varied it or not)."""
    if pid == "size":
        return r.get("size_name") or size_name(r.get("size"))
    v = (r.get("params") or {}).get(pid)
    return "" if v is None else param_text(pid, v)


CSV_COLUMNS = ["held_out_error_best_pct", "held_out_error_last_pct", "within_20_best_pct", "training_error_best_pct", "best_epoch", "epochs_run", "training_minutes", "total_minutes",
               "parameters", "worst_cell_error_pct", "largest_gap_points", "pictures_train", "pictures_held_out", "error", "blank_dots_best_pct", "error_at_answered_dots_best_pct",
               "empty_cells_blank_best_pct", "supported_cells_blank_best_pct"]            # (the last four: "insufficient LiDAR support"; empty when the run did not say it)


def runs_csv_rows(records):
    """runs.csv: a header line and one line for each run: its number, folder, status, what the row varied, the value of every setting it ran with, then its numbers."""
    rows = [["run", "folder", "status", "varied"] + [p["id"] for p in PARAMS] + CSV_COLUMNS]
    for r in records:
        o = case_outputs(r, [x["id"] for x in OUTPUTS])
        pic = r.get("pictures") or {}
        m = r.get("metrics") or {}
        total = None if r.get("seconds") is None else round(float(r["seconds"]) / 60.0, 1)
        rows.append([r.get("index"), os.path.basename(r.get("folder") or ""), r.get("status"), " ".join(sorted((r.get("values") or {}), key=lambda k: [p["id"] for p in PARAMS].index(k) if k in BY_ID else 99))]
                    + [setting_text(r, p["id"]) for p in PARAMS]
                    + ["" if o[k] is None else o[k] for k in ("err_best", "err_last", "within20", "train_err", "best_epoch")] + [m.get("epochs_run", ""), "" if o["minutes"] is None else o["minutes"],
                       "" if total is None else total, "" if r.get("parameters") is None else r["parameters"], "" if o["worst_cell"] is None else o["worst_cell"],
                       "" if o["largest_gap"] is None else o["largest_gap"], pic.get("train", ""), pic.get("val", ""), (r.get("error") or "").replace("\n", " | ")]
                    + ["" if o[k] is None else o[k] for k in ("blank_dots", "kept_err", "empty_blank")] + ["" if m.get("supported_blank") is None else round(100.0 * float(m["supported_blank"]), 2)])
    return rows


def read_records(base):
    """[(record, folder)] of every run folder in the sweep folder `base`, in the order of their numbers."""
    out = []
    for fn in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        r = read_record(os.path.join(base, fn))
        if r:
            out.append((r, os.path.join(base, fn)))
    out.sort(key=lambda x: x[0].get("index", 0))
    return out


def update_sweep_files(root, sweep, meta=None):
    """Writes sweep.json (once, from `meta`), README.txt (once), runs.csv and maps_sheet.png of <root>/<sweep> from the records of the runs there; called after every run, so the folder is whole at
    any moment.  -> the records, in the order of their numbers.  The sheet is a courtesy: when it cannot be made the numbers are still in runs.csv and in each run's folder."""
    base = os.path.join(root, sweep)
    if not os.path.isdir(base):
        return []
    items = read_records(base)
    recs = [r for r, _d in items]
    begin_sweep(root, sweep, meta)
    if not recs:
        return recs
    tmp = os.path.join(base, "runs.csv.tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(runs_csv_rows(recs))
    os.replace(tmp, os.path.join(base, "runs.csv"))
    try:
        import lidar_maps as lmaps
        entries = []
        for r, d in items:
            if r.get("status") != "ok":
                continue
            z = lmaps.read_npz(os.path.join(d, "maps.npz"))
            row, col = sheet_labels(r)
            entries.append({"row": row, "col": col, "values": z["held"]["median"] if z else None})
        if entries:
            sheet = lmaps.render_sheet(entries, f"{sweep}: where in the picture each run is wrong", "columns: Train on / Score on (one in N pictures); rows: size and epochs; one colour scale")
            sheet.save(os.path.join(base, "maps_sheet.png"))
    except Exception:  # noqa: BLE001
        pass
    return recs


def data_warning(recs):
    """A sentence when runs that should have used the same pictures did not (the Annotator's folder changed during the sweep), else None."""
    seen = {}
    for r in recs:
        p = r.get("pictures") or {}
        if r.get("status") != "ok" or not p.get("digest"):
            continue
        k = tuple((r.get("params") or {}).get(x) for x in ("share", "seed", "stride_train", "stride_val"))
        seen.setdefault(k, set()).add(p["digest"])
    bad = [k for k, v in seen.items() if len(v) > 1]
    return ("Runs with the same held-out share, seed, Train on and Score on used different pictures: the Annotator's data changed during the sweep. Those runs cannot be compared.") if bad else None


# ---------------------------------------------------------------- the report to send back
EXPECTED_FILES = ("sweep_run.json", "model.oplm", "error_map.png", "bias_map.png", "count_map.png", "maps.npz", "dots_heldout.npz", "history.csv", "log.txt", "job.json", "result.json")
SWEEP_FILES = ("sweep.json", "README.txt", "runs.csv")


def _num(x, nd=2):
    return "-" if x is None else (f"{float(x):.{nd}f}" if isinstance(x, (int, float)) and x == x else str(x))


def report_text(base, header=None):
    """One text about the sweep in the folder `base` that can be pasted into a message: what was set, every run (what it varied, its numbers, its files), and a verdict that lists what looks wrong
    (a run that failed, a file that is missing, a number that is not a number, the pictures that changed during the sweep).  `header` is a list of lines put first (the program's and the training Python's versions).
    -> (text, problems), `problems` a list of sentences ([] when nothing looks wrong)."""
    problems = []
    lines = ["OpenPara LiDAR sweep report", ""] + list(header or [])
    try:
        with open(os.path.join(base, "sweep.json"), encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError):
        meta = {}
    items = read_records(base)
    recs = [r for r, _d in items]
    lines += [f"sweep:      {meta.get('name') or os.path.basename(base)}  ({base})", f"started:    {meta.get('started', '?')}", f"Trainer:    {meta.get('trainer', '?')}, model {meta.get('model', '?')}, size in the Trainer {meta.get('size_in_the_trainer', '?')}",
              f"python:     {meta.get('python', '?')}"]
    d = meta.get("data") or {}
    if d:
        lines.append("pictures:   " + ", ".join(f"{k} {v}" for k, v in d.items() if isinstance(v, (int, float, str)) and k != "digest"))
    st = meta.get("settings_in_the_trainer") or {}
    if st:
        lines.append("Trainer's settings: " + ", ".join(f"{k} {st[k]}" for k in sorted(st)))
    lines.append("varied:     " + (", ".join(meta.get("varied") or []) or "?") + f";  fixed in every run: {meta.get('fixed_in_every_run')}")
    n_ok = sum(1 for r in recs if r.get("status") == "ok")
    secs = sum(float(r.get("seconds") or 0) for r in recs)
    lines += [f"runs:       {len(recs)} ({n_ok} ok, {len(recs) - n_ok} failed), {secs / 60:.1f} minutes in all", ""]
    if not recs:
        problems.append("the folder holds no run")
    for r, d_ in items:
        o = case_outputs(r, [p["id"] for p in OUTPUTS])
        v = r.get("values") or {}
        what = ", ".join(f"{BY_ID[k]['label']} {v[k]}" for k in (p["id"] for p in PARAMS) if k in v) or "the Trainer's settings as they are"
        name = os.path.basename(d_)
        lines.append(f"run {int(r.get('index') or 0):02d}  {what}  -  {'OK' if r.get('status') == 'ok' else 'FAILED'}  ({name})")
        if r.get("status") == "ok":
            lines.append(f"    held-out error: best epoch {_num(o['err_best'])} % (epoch {o['best_epoch']}), last epoch {_num(o['err_last'])} %; within 20 %: {_num(o['within20'])} %; training frames: {_num(o['train_err'])} %")
            lines.append(f"    {o['parameters']:,} parameters; {_num(r.get('seconds'), 1)} s for the run; pictures (train / held out): {o['pictures']}; worst map cell {_num(o['worst_cell'])} %, largest gap {_num(o['largest_gap'])} points")
            for k in ("err_best", "err_last", "within20", "train_err", "parameters"):
                if o[k] is None or (isinstance(o[k], float) and o[k] != o[k]):
                    problems.append(f"run {int(r.get('index') or 0):02d}: {k} has no number")
            here = set(os.listdir(d_)) if os.path.isdir(d_) else set()
            gone = [n for n in EXPECTED_FILES if n not in here]
            lines.append(f"    {len(EXPECTED_FILES) - len(gone)} of {len(EXPECTED_FILES)} expected files are in its folder" + (f"; MISSING: {', '.join(gone)}" if gone else ""))
            if gone:
                problems.append(f"run {int(r.get('index') or 0):02d}: missing files: {', '.join(gone)}")
        else:
            err = [x for x in str(r.get("error") or "no reason was recorded").splitlines() if x.strip()]
            lines.append("    why: " + (err[0] if err else "no reason was recorded"))
            lines += ["         " + x for x in err[1:4]]
            tail = _tail(os.path.join(d_, "log.txt"), 8)
            if tail:
                lines += ["    end of its log:"] + ["        " + x for x in tail.splitlines()]
            problems.append(f"run {int(r.get('index') or 0):02d} failed: {err[0] if err else 'no reason was recorded'}")
    lines.append("")
    here = set(os.listdir(base)) if os.path.isdir(base) else set()
    missing = [n for n in SWEEP_FILES if n not in here]
    if recs and n_ok and "maps_sheet.png" not in here:
        missing.append("maps_sheet.png")
    lines.append("the sweep's own files: " + (", ".join(n for n in SWEEP_FILES + ("maps_sheet.png",) if n in here) or "none") + (f";  MISSING: {', '.join(missing)}" if missing else ""))
    if missing:
        problems.append("missing in the sweep folder: " + ", ".join(missing))
    keys = [r.get("key") for r in recs if r.get("status") == "ok"]
    if len(set(keys)) != len(keys):
        problems.append("two runs of the same settings on the same pictures were made (the table has a row twice)")
    w = data_warning(recs)
    if w:
        problems.append(w)
    lines.append("")
    lines.append("VERDICT: " + ("nothing looks wrong." if not problems else f"{len(problems)} thing{'s' if len(problems) != 1 else ''} to look at:"))
    lines += ["  - " + p for p in problems]
    return "\n".join(lines) + "\n", problems
