"""trainer_core.py - the Trainer's project and training jobs.  No Qt here, so it is testable.

A training project (a ".training" folder, marker training.json):

    training.json   settings + import log
    data/           a normal annotator dataset (annotator_core.Project): the zips you import are MERGED into it with the same code the
                    annotator uses, so a master zip made in either program can be handed to the other
    models/         Assist/ Scratch/  every model this project trained (as dated versions, the annotator's Models folder layout)
    runs/<id>/      one folder per training run: dataset/ (the frozen copy it trains on), job.json, log.txt, result.json, the training output

Four kinds of model can be trained (model_types()), all from random weights (nothing pretrained):
    classes + boxes              a stock Ultralytics YOLO model                                            -> models/Assist
    classes + boxes + distance   that detector, then a separate distance model trained after it; one file  -> models/Scratch
    distance only (formulas)     a formula and four classical regressors that look at a box alone (numpy)  -> models/Distance  (.opdm)
    distance only (network)      a small neural network written in numpy, one rung of a ladder of recipes  -> models/Distance  (.opdm)
The distance model learns from the LiDAR distances picked per box in the annotator; the frozen copy carries them in distances.csv.
A distance-only model finds no boxes, so the Annotator cannot use it as a detector: it is kept in this project (and in the Workbench project), not in the Annotator's Models folder.

Distortions are made only for TRAINING pictures; pictures of sets marked Validation are never distorted (the annotator's rule).
A run trains on a frozen copy of the data, so importing or editing while it runs changes nothing about that run.
"""
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ANNOTATOR_APP = os.path.join(os.path.dirname(HERE), "annotator", "app")
MARKER = "training.json"
FORMAT = "openpara-training"
HELPER_SCRIPT = os.path.join(HERE, "train_helper_job.py")
DISTANCE_SCRIPT = os.path.join(HERE, "train_distance_job.py")
CLASSICAL_SCRIPT = os.path.join(HERE, "train_classical_job.py")
NN_SCRIPT = os.path.join(HERE, "train_nn_job.py")
LIDAR_SCRIPT = os.path.join(HERE, "train_lidar_job.py")
DISTANCE_DIR = "Distance"                   # models/Distance: the distance-only models (.opdm files, and the LiDAR networks, .oplm)
DISTANCE_EXT = ".opdm"
LIDAR_EXT = ".oplm"
DISTANCE_EXTS = (DISTANCE_EXT, LIDAR_EXT)
TWO_FORMAT = b"opara-two-model"             # a detector with a distance model added carries this at its start (distance_model.FORMAT)
OLD_DISTANCE_FORMAT = b"gimble-det-dist"    # the earlier kind: one network for boxes and distance (gimble_model.MODEL_FORMAT)
OLD_KIND_TEXT = ("This model is the earlier kind, where one network gave boxes and distance together. It still works in the Annotator and on "
                 "the Gimble, but it cannot be trained further. Train a new Classes + boxes + distance model.")

DISTORTION_TYPES = [   # key, label, range key, low limit, high limit, decimals, neutral value (the type "off")
    ("brightness", "Brightness", "brightness", 0.1, 3.0, 2, (1.0, 1.0)),
    ("contrast", "Contrast", "contrast", 0.1, 3.0, 2, (1.0, 1.0)),
    ("saturation", "Saturation (colour)", "saturation", 0.0, 3.0, 2, (1.0, 1.0)),
    ("blur", "Blur (radius, pixels)", "blur_radius", 0.0, 6.0, 1, (0.0, 0.0)),
    ("noise", "Sensor noise", "noise_sigma", 0.0, 40.0, 1, (0.0, 0.0)),
    ("jpeg", "JPEG compression (quality)", "jpeg_quality", 5, 100, 0, (100, 100)),
]

DEFAULTS = {
    "distortions": {"enabled": False, "count": 5, "types": dict({t[0]: True for t in DISTORTION_TYPES}, haze=False, shift=False), "ranges": {}, "blur_chance": 0.5,
                    "share": 0.6},      # haze, shift and share are the LiDAR network's (lidar_distort): its distortions are made as each picture is loaded, not as copies
    "model": {"type": "yolo", "size": "m", "epochs": 100, "patience": 30, "batch": 16, "imgsz": 640, "classes": None,
              "continue_from": None, "distance_only": True, "name": "", "params": {}},
    "python": "",
}


def libs():
    """Imports the annotator's toolkit-free modules (annotator_core, dataset_zip, share_zip, model_library); raises if that add-on is missing."""
    if not os.path.isdir(ANNOTATOR_APP):
        raise RuntimeError("The Trainer uses the Annotator add-on's code (its merge and model files), and that add-on is not installed.")
    if ANNOTATOR_APP not in sys.path:
        sys.path.insert(0, ANNOTATOR_APP)
    import annotator_core as ac
    import dataset_zip as dz
    import model_library as ml
    import share_zip as sz
    return ac, dz, sz, ml


def user_dir():
    try:
        import paths
        return paths.user_dir()
    except Exception:  # noqa: BLE001
        return os.path.join(os.path.expanduser("~"), ".openpara")


def annotator_models_dir():
    """The annotator's Models folder: what a model must be saved in to appear in the annotator's AI model box."""
    return os.path.join(user_dir(), "Annotator", "Models")


def untitled_dir():
    base = os.path.join(user_dir(), "Trainer", "untitled")
    os.makedirs(base, exist_ok=True)
    return tempfile.mkdtemp(prefix="project_", dir=base)


# ---------------------------------------------------------------- model types

def model_types():
    """{key: spec}: the built-in types plus what add-ons registered with ext.add_model_trainer.
    Built in: classes + boxes (stock YOLO) and classes + boxes + distance (that detector, then a separate distance model).  Both start
    from random weights: 'cfg' is the description a new model is built from, 'fallback' the one for an Ultralytics without it.
    A spec with distance=True trains a model that also gives a distance per box and is saved with the Scratch models."""
    common = {"script": HELPER_SCRIPT, "sizes": ("n", "s", "m", "l"), "default_size": "m", "models_key": "assist", "needs": [],
              "cfg": "yolo26{size}.yaml", "fallback": "yolo11{size}.yaml", "distance": False}
    numeric = {"script": CLASSICAL_SCRIPT, "models_key": "distance", "needs": [], "distance": True, "numpy_only": True, "distortions": False, "continue": False,
               "cfg": None, "fallback": None, "optional_packages": []}
    rung_names = {"ladder": "The whole ladder (rungs 0 - 8)", "demo_sigmoid": "Demo: 8 layers of sigmoid", "demo_relu_he": "Demo: 8 layers of ReLU + He", "demo_bn": "Demo: 8 layers with batch norm"}
    rung_names.update({str(k): f"Rung {k}" for k in range(9)})
    out = {"yolo": dict(common, label="Classes + boxes"),
           "yolo_distance": dict(common, label="Classes + boxes + distance", script=DISTANCE_SCRIPT, models_key="scratch", distance=True),
           "classical_regress": dict(numeric, label="Distance only: formula and regressors", script=CLASSICAL_SCRIPT, optional_packages=["scikit-learn", "scipy"],
                                     sizes=("all", "pinhole", "loglinear", "knn", "boosting", "gp"), default_size="all",
                                     size_names={"all": "All five, compared", "pinhole": "Formula k / height", "loglinear": "Log-linear regression", "knn": "k nearest neighbours",
                                                 "boosting": "Gradient boosting", "gp": "Gaussian process"}),
           "nn_ladder": dict(numeric, label="Distance only: neural network", script=NN_SCRIPT,
                             sizes=("6", "ladder") + tuple(str(k) for k in (0, 1, 2, 3, 4, 5, 7, 8)) + ("demo_sigmoid", "demo_relu_he", "demo_bn"), default_size="6", size_names=rung_names)}
    out["lidar_net"] = dict(numeric, label="Distance: LiDAR network (the picture only)", script=LIDAR_SCRIPT, numpy_only=False, torch_only=True, lidar=True, live_distortions=True, distance=False, optional_packages=[],
                          sizes=("baseline", "k", "t", "n", "s", "m", "l"), default_size="s",
                          size_names={"baseline": "Plain interpolation only (no network)", "k": "Speck (4 channels)", "t": "Tiny (8)", "n": "Nano (16 channels)", "s": "Small (24)", "m": "Medium (32)", "l": "Large (48)"})
    try:
        import ext
        for k, spec in ext.MODEL_TRAINERS.items():
            sp = dict(spec)
            sp.setdefault("label", k)
            sp.setdefault("sizes", ("n", "s", "m", "l"))
            sp.setdefault("default_size", sp["sizes"][0])
            sp.setdefault("models_key", "assist")
            sp.setdefault("needs", [])
            sp.setdefault("distance", False)
            out[k] = sp
    except ImportError:
        pass
    return out


class Cancelled(Exception):
    """Raised by the preparation of a run when the user stopped it before the training program started."""


OLD_TYPES = {"helper": "yolo", "yolo_scratch": "yolo", "yolo_distance_scratch": "yolo_distance"}     # type names of earlier versions


def distance_models():
    """The dist_models module (numpy only; it lives beside this file)."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import dist_models
    return dist_models


def eval_harness():
    """The eval_harness module (numpy only; it lives beside this file): error bands and how they read."""
    distance_models()
    import eval_harness as eh
    return eh


def is_distance_file(path):
    """True for a distance-only model file: .opdm (a model of a box) or .oplm (a LiDAR network)."""
    return str(path).lower().endswith(DISTANCE_EXTS)


def lidar_model():
    """The lidar_model module (standard library only; it lives beside this file): the .oplm file."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import lidar_model as lm
    return lm


def lidar_data():
    """The lidar_data module (numpy and Pillow; it lives beside this file): LiDAR frames, the hold-out split, the range and the baseline."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import lidar_data as ld
    return ld


def lidar_calib():
    """The lidar_calib module (numpy and Pillow; it lives beside this file): the Gimble's calibration file and doing a depth image again with it."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import lidar_calib as lcal
    return lcal


def lidar_slam():
    """The lidar_slam module (numpy, scipy and Pillow; it lives beside this file): the SLAM map's dots for the training frames of a LiDAR run."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import lidar_slam as ls
    return ls


def lidar_fix():
    """The lidar_fix module (numpy and Pillow; it lives beside this file): the hand corrections of the LiDAR dots, and the corrected data as a dataset."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import lidar_fix as lf
    return lf


def lidar_diagnostic(path):
    """The diagnostic text a LiDAR network's file holds (the training job writes it at the end of a run: lidar_diag), or None: the file is not a LiDAR network, or it was made before the
    diagnostic existed (or the job could not make it)."""
    h = lidar_model().read_header(path) if path else None
    d = ((h or {}).get("trained") or {}).get("diagnostic")
    return d if isinstance(d, str) and d.strip() else None


def lidar_distort():
    """The lidar_distort module (numpy and Pillow; it lives beside this file): what the LiDAR network's training does to a training picture, and the Trainer's sample window."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import lidar_distort as lx
    return lx


LIDAR_PREDICT_SCRIPT = os.path.join(HERE, "lidar_predict.py")


def blank_by_support(depth, support, threshold=None):
    """A depth map with NaN where the network's chance of LiDAR support (the same shape, 0 to 1) is below the threshold (0.5 when none is given)."""
    import numpy as np
    thr = 0.5 if threshold is None else float(threshold)
    return np.where(np.asarray(support, np.float32) >= thr, np.asarray(depth, np.float32), np.float32(np.nan)).astype(np.float32)


def lidar_predict(python, model_path, picture, script=None, timeout=600):
    """The depth map of a LiDAR network for one picture, made by the training Python (it has PyTorch; the Python of the window may not).
    -> (map (h, w) float32 in metres, "") or (None, a message that says why not).  A network that says "insufficient LiDAR support" where it cannot tell has NaN in those cells."""
    import tempfile
    script = script or LIDAR_PREDICT_SCRIPT
    out = tempfile.mkdtemp(prefix="lidar_view_")
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    try:
        try:
            r = subprocess.run([python, script, model_path, out, picture], capture_output=True, text=True, timeout=timeout,
                               env=child_env(python, {"PYTHONIOENCODING": "utf-8"}), **kw)
        except subprocess.TimeoutExpired:
            return None, f"The network took more than {timeout} seconds for one picture and was stopped."
        except OSError as e:
            return None, f"The training Python could not be started: {e}"
        lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
        if r.returncode != 0:
            return None, (lines[-1] if lines else (r.stderr.strip().splitlines() or [f"The network program ended with code {r.returncode}."])[-1])
        for ln in lines:
            if ln.startswith("{"):
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                if d.get("error"):
                    return None, d["error"]
                if d.get("map"):
                    import numpy as np
                    m = np.load(d["map"]).astype(np.float32)
                    if d.get("support") and os.path.exists(d["support"]):               # the network says where it cannot tell: those cells are blank (NaN), "insufficient LiDAR support"
                        m = blank_by_support(m, np.load(d["support"]), d.get("threshold"))
                    return m, ""
        return None, "The network program gave no map."
    finally:
        shutil.rmtree(out, ignore_errors=True)


def lidar_eval():
    """The lidar_eval module (numpy and Pillow; it lives beside this file): the boxes judged against confirmed distances."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import lidar_eval as le
    return le


def read_distance_header(path):
    """The header of a distance model file of either kind (never a pickle, never torch), or None."""
    if str(path).lower().endswith(LIDAR_EXT):
        return lidar_model().read_header(path)
    return distance_models().read_header(path)


def list_distance_versions(models_dir):
    """The distance-only models in <models_dir>/Distance/*.opdm and *.oplm, newest first, in the shape of model_library.list_versions plus 'kind': 'distance', 'family', 'id', 'pickled'
    and 'info' (what the fit says about itself).  Only the head of each file is read, never a pickle."""
    dmod = distance_models()
    out, d = [], os.path.join(models_dir, DISTANCE_DIR)
    if not os.path.isdir(d):
        return out
    for f in os.listdir(d):
        p = os.path.join(d, f)
        h = dmod.read_header(p) if f.lower().endswith(DISTANCE_EXT) else lidar_model().read_header(p) if f.lower().endswith(LIDAR_EXT) else None
        if h is None:
            continue
        tr = h.get("trained") or {}
        if h.get("family") == lidar_model().FAMILY:                      # a LiDAR network: no boxes, no classes, no pickle
            out.append({"path": p, "file": f, "key": "distance", "kind": "distance", "size": h.get("size"), "ts": h.get("created") or os.path.getmtime(p), "trainer": tr.get("trainer"),
                        "classes": None, "scores": h.get("scores"), "based_on": None, "family": h.get("family"), "id": h.get("id"), "pickled": False, "info": {"range_m": h.get("range_m"),
                        "input": h.get("input"), "params": h.get("params"), "native_size": h.get("native_size")}, "bands": None, "header": h})
            continue
        out.append({"path": p, "file": f, "key": "distance", "kind": "distance", "size": None, "ts": h.get("created") or os.path.getmtime(p), "trainer": tr.get("trainer"),
                    "classes": h.get("names") or tr.get("classes"), "scores": h.get("scores"), "based_on": None, "family": h.get("family"), "id": h.get("id"),
                    "pickled": bool(h.get("pickled")), "info": h.get("info"), "bands": h.get("error_bands")})
    out.sort(key=lambda v: (v["ts"], v["file"]), reverse=True)
    return out


def checkpoint_kind(path):
    """What a .pt model is: "two" (a detector with a distance model added), "old" (the earlier one-network distance model) or "plain"
    (a classes + boxes model, or anything else).  Read without torch: a .pt is a zip whose pickle names the format near its start."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.endswith("data.pkl"):
                    with z.open(n) as f:
                        head = f.read(4 << 20)
                    return "two" if TWO_FORMAT in head else "old" if OLD_DISTANCE_FORMAT in head else "plain"
    except (OSError, zipfile.BadZipFile, KeyError):
        pass
    return "plain"


def is_distance_checkpoint(path):
    """True when this .pt gives a distance per box (either kind of distance model)."""
    return checkpoint_kind(path) != "plain"


def type_for_checkpoint(path, current="yolo"):
    """The model type that continues this .pt.  A model with a distance model goes on as Classes + boxes + distance.  A classes + boxes
    model can go on as either: as it is, or with a distance model trained on top of it - `current` is kept when it is one of the two."""
    if checkpoint_kind(path) != "plain":
        return "yolo_distance"
    return current if current in ("yolo", "yolo_distance") else "yolo"


def default_me():
    """Who the data is stamped as: the name the annotator saved, else this Windows / Linux user (made once and remembered).  Never asks."""
    ac, dz, sz, ml = libs()
    cfg = sz.load_config()
    me = sz.identity(cfg)
    if me:
        return me
    import getpass
    import re
    try:
        raw = getpass.getuser()
    except Exception:  # noqa: BLE001
        raw = "user"
    name = re.sub(r"[^A-Za-z0-9_-]", "_", raw) or "user"
    if sz.person_name_error(name):
        name = "user"
    me = sz.set_identity(cfg, name)
    try:
        sz.save_config(cfg)
    except OSError:
        pass
    return me


# ---------------------------------------------------------------- the machine

def train_python():
    """The Python that runs training: OPARA_TRAIN_PYTHON / GIMBLE_TRAIN_PYTHON, else this one (or 'python' when OpenPara is a packaged program)."""
    for v in ("OPARA_TRAIN_PYTHON", "GIMBLE_TRAIN_PYTHON"):
        if os.environ.get(v):
            return os.environ[v]
    if getattr(sys, "frozen", False):
        return shutil.which("python") or shutil.which("python3") or "python"
    return sys.executable


SITE_HOOK = ("import os as _os, sys as _sys\n_p = _os.environ.get('OPARA_TRAIN_SITE')\n"
             "if _p and _os.path.isdir(_p) and _p not in _sys.path:\n    _sys.path.insert(1, _p)\n")      # what job_common does for the jobs

_PROBE = (SITE_HOOK + "import json,importlib.util as u\nd={}\n"
          "for m in ('torch','ultralytics'):\n"
          "    try:\n        d[m]=__import__(m).__version__\n    except Exception as e:\n        d[m]=None;d[m+'_error']=type(e).__name__+': '+str(e)[:400]\n"
          "import importlib.metadata as _md\n"
          "for m,k in (('numpy','numpy_version'),('scikit-learn','sklearn_version'),('scipy','scipy_version')):\n"
          "    try:\n        d[k]=_md.version(m)\n    except Exception:\n        d[k]=None\n"
          "d['cuda']=False;d['gpu']=None;d['cuda_build']=None\n"
          "if d['torch']:\n    import torch\n    d['cuda']=bool(torch.cuda.is_available())\n    d['cuda_build']=torch.version.cuda\n"
          "    d['gpu']=torch.cuda.get_device_name(0) if d['cuda'] else None\n"
          "print('PROBE'+json.dumps(d))\n")


def check_env(python=None):
    """What training needs on this computer: {'python','torch','ultralytics','cuda','gpu','ok','problems':[...], 'warnings':[...]}."""
    python = python or train_python()
    info = {"python": python, "torch": None, "ultralytics": None, "cuda": False, "gpu": None}
    try:
        r = subprocess.run([python, "-c", _PROBE], capture_output=True, text=True, timeout=120, env=child_env(python))
        for line in r.stdout.splitlines():
            if line.startswith("PROBE"):
                info.update(json.loads(line[5:]))
        ran = any(line.startswith("PROBE") for line in r.stdout.splitlines())
    except (OSError, subprocess.SubprocessError, ValueError):
        ran = False
    problems, warnings = [], []
    if not ran:
        problems.append(f"Python for training could not be started ({python}). Set OPARA_TRAIN_PYTHON to a Python that has torch and ultralytics.")
    else:
        if not info["torch"]:
            if _broken(info, "torch"):
                problems.append(f"torch is installed in the training Python but cannot be loaded: {info['torch_error']}" + _load_hint(info["torch_error"]))
            else:
                problems.append("torch is not installed in the training Python.  Install it:  pip install torch torchvision  "
                                "(for an NVIDIA GPU use the CUDA build from pytorch.org).")
        if not info["ultralytics"]:
            if _broken(info, "ultralytics") and info["torch"]:
                problems.append(f"ultralytics is installed in the training Python but cannot be loaded: {info['ultralytics_error']}")
            elif not _broken(info, "ultralytics"):
                problems.append("ultralytics is not installed in the training Python.  Install it:  pip install ultralytics")
        if info["torch"] and not info["cuda"]:
            if not info.get("cuda_build"):
                warnings.append(f"torch {info['torch']} in this Python is the CPU-only build, so it cannot use your GPU. Pick another Python above that has "
                                "the CUDA build, or install it here:  pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124")
            else:
                warnings.append(f"torch {info['torch']} is the CUDA build ({info['cuda_build']}) but sees no GPU: check the NVIDIA driver "
                                "(run nvidia-smi) and that the GPU is not in use by something else.")
            warnings.append("Without a GPU, training runs on the CPU, which is very slow (fine for a tiny test).")
    info.update(ok=not problems, problems=problems, warnings=warnings, started=ran)
    return info


def lidar_baseline_only(spec, size):
    """True for the LiDAR type with size "baseline": it needs no PyTorch (plain interpolation, numpy and Pillow)."""
    return bool(spec and spec.get("lidar") and size == "baseline")


def env_problems(info, spec=None, size=None):
    """(problems, warnings) of a check_env result for a model type.  The YOLO types need torch and ultralytics (what check_env found); a distance-only type is plain numpy:
    it needs only numpy, and scikit-learn / scipy for the variants that use them (a missing one is a warning: that variant is skipped, the others go on).
    The LiDAR network needs torch but not ultralytics; with size "baseline" (plain interpolation) it needs only numpy."""
    if spec and spec.get("torch_only") and not lidar_baseline_only(spec, size):
        problems = [p for p in info["problems"] if "ultralytics" not in p]
        if not info.get("torch") and not any("torch" in p for p in problems):
            problems.append("torch is not installed in the training Python.  The LiDAR network needs it (size \"Plain interpolation only\" does not).")
        return problems, list(info["warnings"])
    if lidar_baseline_only(spec, size):
        spec = dict(spec, numpy_only=True)
    if not spec or not spec.get("numpy_only"):
        return list(info["problems"]), list(info["warnings"])
    if not info.get("started", True):
        return [p for p in info["problems"] if "could not be started" in p] or ["Python for training could not be started."], []
    problems, warnings = [], []
    if not info.get("numpy_version"):
        problems.append("numpy is not installed in the training Python.  Install it:  pip install numpy")
    missing = [n for n, k in (("scikit-learn", "sklearn_version"), ("scipy", "scipy_version")) if n in spec.get("optional_packages", ()) and not info.get(k)]
    if missing:
        warnings.append(f"{' and '.join(missing)} {'is' if len(missing) == 1 else 'are'} not installed in this Python, so gradient boosting and the Gaussian process cannot be made "
                        f"(the others can).  To get them:  pip install {' '.join(missing)}")
    return problems, warnings


def find_pythons():
    """Pythons on this computer that could be used for training (paths only; probe each with check_env)."""
    found = []

    def add(p):
        if p and os.path.isfile(p) and os.path.normcase(os.path.abspath(p)) not in [os.path.normcase(os.path.abspath(x)) for x in found]:
            found.append(os.path.abspath(p))
    for v in ("OPARA_TRAIN_PYTHON", "GIMBLE_TRAIN_PYTHON"):
        add(os.environ.get(v))
    if not getattr(sys, "frozen", False):
        add(sys.executable)
    for n in ("python", "python3"):
        add(shutil.which(n))
    home = os.path.expanduser("~")
    exe = "python.exe" if os.name == "nt" else "bin/python"
    sub = "Scripts" if os.name == "nt" else "bin"
    names = ("miniconda3", "anaconda3", "Miniconda3", "Anaconda3", ".conda", "venv", ".venv", "yolo_venv", "TrashDetection/venv", "TrashDetection/.venv",
             "TrashDetection_training/venv", "TrashDetection_training/.venv", "Gimble/venv", "Gimble/.venv", "yolo_runs/venv")
    import glob
    for n in names:
        base = os.path.join(home, *n.split("/"))
        add(os.path.join(base, exe))
        add(os.path.join(base, sub, "python.exe" if os.name == "nt" else "python"))
        for envdir in glob.glob(os.path.join(base, "envs", "*")):
            add(os.path.join(envdir, exe))
    return found


def probe_all(paths, progress=None):
    """check_env for each path, several at a time.  Returns the infos, best first (usable and with a GPU first)."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as ex:
        infos = list(ex.map(check_env, paths))
    return sorted(infos, key=lambda i: (not i["ok"], not i["cuda"], paths.index(i["python"]) if i["python"] in paths else 99))


def checkpoint_info(python, path, stop=None):
    """{'size', 'classes', 'distance'} of a .pt model, from its info file next to it, else by loading it in the training Python."""
    ac, dz, sz, ml = libs()
    inf = ml.read_info(path) or {}
    distance = is_distance_checkpoint(path)
    if inf.get("size") and inf.get("classes"):
        return {"size": inf["size"], "classes": list(inf["classes"]), "distance": distance}
    if checkpoint_kind(path) == "old":
        code = ("import json,re,sys,torch\nck=torch.load(sys.argv[1],map_location='cpu',weights_only=False)\n"
                "m=re.search(r'yolo\\d+([nslmx])',str(ck.get('cfg','')))\n"
                "print('CKPT'+json.dumps({'size':m.group(1) if m else None,'classes':list(ck['names'])}))\n")
    else:
        code = _YOLO_CKPT
    try:
        kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
        proc = subprocess.Popen([python, "-c", SITE_HOOK + code, path], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                text=True, env=child_env(python), **kw)
        t0 = time.time()
        while proc.poll() is None:                      # loading torch takes seconds: stay stoppable meanwhile
            if (stop and stop()) or time.time() - t0 > 180:
                proc.kill()
                proc.wait()
                if stop and stop():
                    raise Cancelled()
                break
            time.sleep(0.1)
        for line in proc.stdout.read().splitlines():
            if line.startswith("CKPT"):
                return dict(json.loads(line[4:]), distance=distance)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    raise ValueError(f"Could not read the size and classes of {os.path.basename(path)} with {python}. Is it a YOLO .pt model?")


_YOLO_CKPT = ("import json,re,sys\nfrom ultralytics import YOLO\nm=YOLO(sys.argv[1]);y=m.model.yaml\nn=m.names\n"
              "sc=y.get('scale') or (re.search(r'yolo\\d+([nslmx])',str(y.get('yaml_file',''))) or [None,None])[1]\n"
              "print('CKPT'+json.dumps({'size':sc,'classes':[n[k] for k in sorted(n)] if isinstance(n,dict) else list(n)}))\n")


def env_text(info, spec=None, size=None):
    lines = [f"Training Python: {info['python']}"]
    if spec and spec.get("torch_only") and not lidar_baseline_only(spec, size):
        problems, warnings = env_problems(info, spec, size)
        if info.get("torch"):
            lines.append(f"torch {info['torch']}" + (f"  -  GPU: {info['gpu']}" if info.get("cuda") else "  -  no GPU"))
        if problems and spec.get("lidar"):
            warnings = warnings + ["The size \"Plain interpolation only (no network)\" needs no torch: it shows what a network would have to beat."]
        return "\n".join(lines + problems + warnings)
    if spec and (spec.get("numpy_only") or lidar_baseline_only(spec, size)):
        problems, warnings = env_problems(info, spec, size)
        have = [f"{n} {info[k]}" for n, k in (("numpy", "numpy_version"), ("scikit-learn", "sklearn_version"), ("scipy", "scipy_version")) if info.get(k)]
        return "\n".join(lines + ([", ".join(have)] if have else []) + ["No GPU is used: this model is trained on the processor."] * (not problems) + problems + warnings)
    if info.get("torch"):
        lines.append(f"torch {info['torch']}" + (f"  -  GPU: {info['gpu']}" if info.get("cuda") else "  -  no GPU"))
    if info.get("ultralytics"):
        lines.append(f"ultralytics {info['ultralytics']}")
    return "\n".join(lines + info["problems"] + info["warnings"])


# ---------------------------------------------------------------- torch and ultralytics, downloaded for OpenPara's own Python
#
# OpenPara's own Python has neither.  When it is the training Python, the Trainer can download them into  <user folder>/Trainer/packages
# (never into the program folder: an update replaces that, and the download is hundreds of MB, or about 3 GB with NVIDIA GPU support).
# Every program that runs the training Python gets that folder on its path through OPARA_TRAIN_SITE (child_env): OpenPara's Python ignores
# PYTHONPATH.  A Python you picked yourself is never given the folder and is never installed into.
#
# How: "pip download" (as the add-ons do), the wheels unpacked into a staging folder, then moved into place - so a cancelled or failed
# download leaves nothing half-installed.  Three steps, because pip would otherwise fetch torch a second time for ultralytics:
#   1. torch and torchvision     from the PyTorch index for the CPU or the CUDA build (Windows: the CPU build is the one on PyPI)
#   2. ultralytics               alone (--no-deps) ...
#   3. ... and what ultralytics asks for besides torch, read from the wheel's own metadata
# OPARA_TRAIN_PIP_ARGS adds arguments to every pip call (the tests use it to point pip at a folder of fake wheels).

PACKAGES_VAR = "OPARA_TRAIN_SITE"
CUDA_TAG = "cu124"                                   # the CUDA build of torch to offer (the one the check's hint names too)
DOWNLOAD_TEXT = {"cpu": "about 0.5 GB to download, about 1.5 GB on disk", "cuda": "about 3 GB to download, about 6 GB on disk"}
NEED_FREE_GB = {"cpu": 3.0, "cuda": 12.0, "ultralytics": 1.5}   # free disk space for the download and the unpacked files together
NO_DEPS = ("ultralytics-thop",)                       # asks for torch, which is already downloaded: pip would fetch it again, so it is taken without its needs
PIP_COMMON = ["--only-binary=:all:", "--disable-pip-version-check", "--no-input", "--progress-bar", "off", "--no-cache-dir"]


class InstallError(Exception):
    """What went wrong while downloading the packages, in words for the person."""


def packages_dir():
    try:
        import paths
        return paths.train_packages_dir()
    except Exception:  # noqa: BLE001
        return os.path.join(user_dir(), "Trainer", "packages")


def has_packages():
    d = packages_dir()
    try:
        return os.path.isdir(d) and bool(os.listdir(d))
    except OSError:
        return False


def _norm_path(p):
    return os.path.normcase(os.path.realpath(os.path.abspath(p)))


def own_python():
    """The python.exe that runs pip for the packages: the console python next to OpenPara's own (the same one the add-ons use)."""
    try:
        import paths
        return paths.python_exe()
    except Exception:  # noqa: BLE001
        return sys.executable


def is_own_python(python):
    """True for the Python OpenPara itself runs on: the only one the Trainer downloads packages for."""
    if not python:
        return False
    own = {_norm_path(sys.executable), _norm_path(own_python())}
    try:
        return _norm_path(python) in own
    except OSError:
        return False


def child_env(python, extra=None):
    """The environment for a program run with the training Python: the downloaded packages are on its path (own Python only)."""
    env = dict(os.environ)
    if extra:
        env.update(extra)
    if is_own_python(python) and has_packages():
        env[PACKAGES_VAR] = packages_dir()
    else:
        env.pop(PACKAGES_VAR, None)
    return env


def _broken(info, mod):
    """True when `mod` is installed but could not be loaded (not simply absent)."""
    err = info.get(mod + "_error") or ""
    return bool(err) and not err.startswith(("ModuleNotFoundError", "ImportError: No module named"))


def _load_hint(err):
    if "DLL" in err or "WinError" in err or "dll" in err:
        return ("  On Windows this usually means the Microsoft Visual C++ Redistributable is missing: install it from "
                "https://aka.ms/vs/17/release/vc_redist.x64.exe and scan again.")
    return ""


def missing_packages(info):
    """(torch is missing, ultralytics is missing) for a check_env result - absent, not merely broken."""
    return (not info.get("torch") and not _broken(info, "torch"), not info.get("ultralytics") and not _broken(info, "ultralytics"))


def can_download(info):
    """True when the Trainer can fetch what this Python lacks: it is OpenPara's own Python and torch and/or ultralytics are absent."""
    return bool(info) and is_own_python(info.get("python")) and any(missing_packages(info))


def smi_places():
    """Where nvidia-smi is looked for: on the PATH, and on Windows in the two folders the driver puts it (it is often not on the PATH there)."""
    cands = [shutil.which("nvidia-smi")]
    if os.name == "nt":
        cands += [os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "NVIDIA Corporation", "NVSMI", "nvidia-smi.exe"),
                  os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvidia-smi.exe")]
    return cands


def nvidia_gpu():
    """The name of an NVIDIA GPU in this computer (nvidia-smi), or None."""
    for exe in smi_places():
        if exe and os.path.isfile(exe):
            try:
                kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
                r = subprocess.run([exe, "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, timeout=10, **kw)
            except (OSError, subprocess.SubprocessError):
                continue
            names = [l.strip() for l in r.stdout.splitlines() if l.strip()]
            if r.returncode == 0 and names:
                return names[0]
    return None


def torch_index(kind):
    """The package index torch comes from, or None for PyPI.  PyPI's Windows and macOS torch is the CPU build; its Linux one is a CUDA build."""
    if kind == "cuda":
        return f"https://download.pytorch.org/whl/{CUDA_TAG}"
    return "https://download.pytorch.org/whl/cpu" if sys.platform.startswith("linux") else None


def _kill_tree(proc):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=20)
        else:
            proc.kill()
    except (OSError, subprocess.SubprocessError):
        proc.kill()


def _pip_hint(text):
    low = text.lower()
    if "certificate_verify_failed" in low or "ssl" in low and "certificate" in low:
        return ("\n\nThe download server's certificate was not trusted: this computer or its network (antivirus that scans HTTPS, a firewall, a "
                "VPN) is in the way, or Windows is missing a root certificate. Opening https://pypi.org in your browser once, Windows Update, "
                "or switching off HTTPS scanning for a moment can fix it.")
    if "no matching distribution" in low or "could not find a version" in low:
        return "\n\nNo download exists for this Python or this computer's kind of processor, or the download server does not have it."
    if any(w in low for w in ("connection", "timed out", "max retries", "name or service", "getaddrinfo", "proxy")):
        return "\n\nIs this computer online? The download server could not be reached."
    if "no space left" in low or "errno 28" in low:
        return "\n\nThe disk is full."
    return ""


def _run_pip(args, say, stop, what):
    """Runs  pip <args>  with OpenPara's own Python, saying what it is doing, ending it when stop() says so.  Raises InstallError / Cancelled."""
    extra = shlex.split(os.environ.get("OPARA_TRAIN_PIP_ARGS", ""))
    cmd = [own_python(), "-m", "pip"] + list(args) + PIP_COMMON + extra
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PIP_DISABLE_PIP_VERSION_CHECK="1")
    env.pop(PACKAGES_VAR, None)
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                                errors="replace", env=env, **kw)
    except OSError as e:
        raise InstallError(f"pip could not be started ({e}).")
    tail = []

    def read():
        for raw in proc.stdout:
            line = raw.rstrip()
            if not line:
                continue
            tail.append(line)
            del tail[:-40]
            m = re.match(r"\s*Downloading (\S+) \(([^)]+)\)", line)
            if m:
                say(f"Downloading {m.group(1)} ({m.group(2)}) ...")
            elif line.lstrip().startswith("Collecting "):
                say("Looking up " + line.split()[1] + " ...")
    t = threading.Thread(target=read, daemon=True)
    t.start()
    say(what)
    while t.is_alive():
        if stop():
            _kill_tree(proc)
            t.join(5)
            raise Cancelled()
        t.join(0.25)
    code = proc.wait()
    if code != 0:
        text = "\n".join(tail[-12:])
        raise InstallError(f"The download did not work (pip ended with code {code}):\n{text}{_pip_hint(chr(10).join(tail))}")


def _norm_name(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def _req_name(req):
    m = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", req)
    return _norm_name(m.group(0)) if m else ""


def _wheel_requirements(wheel):
    """What a wheel asks for besides torch and torchvision, as requirement lines (markers kept: pip decides), from its own metadata."""
    import email.parser
    import zipfile
    with zipfile.ZipFile(wheel) as z:
        name = next((n for n in z.namelist() if n.endswith(".dist-info/METADATA")), None)
        if name is None:
            raise InstallError(f"{os.path.basename(wheel)} has no description of what it needs.")
        meta = email.parser.Parser().parsestr(z.read(name).decode("utf-8", "replace"))
    out = []
    for line in meta.get_all("Requires-Dist") or []:
        req = line.strip()
        if re.search(r"\bextra\s*==", req):
            continue
        if _req_name(req) and _req_name(req) not in ("torch", "torchvision"):
            out.append(req)
    return out


def _unpack_all(wheels, staging, say, stop, skip=()):
    """Unpacks every wheel in `wheels` into `staging`, except the packages in `skip` (what an earlier step already put there: a later
    step must never replace it, e.g. the CUDA torch by a CPU one that a dependency dragged in)."""
    import addons
    for w in sorted(os.listdir(wheels)):
        if not w.endswith(".whl") or _norm_name(w.split("-")[0]) in skip:
            continue
        if stop():
            raise Cancelled()
        say(f"Unpacking {w.split('-')[0]} ...")
        try:
            addons.unpack_wheel(os.path.join(wheels, w), staging)
        except Exception as e:  # noqa: BLE001
            raise InstallError(f"Could not unpack {w}: {e}")


def _move_into(src, dst):
    """Moves everything in src into dst, replacing what has the same name (both are on the same drive, so it is quick)."""
    os.makedirs(dst, exist_ok=True)
    for name in os.listdir(src):
        s_, d_ = os.path.join(src, name), os.path.join(dst, name)
        if os.path.isdir(d_) and not os.path.islink(d_):
            shutil.rmtree(d_)
        elif os.path.lexists(d_):
            os.remove(d_)
        os.replace(s_, d_)


def install_packages(kind, need_torch=True, need_ultralytics=True, progress=None, stop=None):
    """Downloads torch (kind 'cpu' or 'cuda') and/or ultralytics for OpenPara's own Python into packages_dir().  progress(text) is called (from
    a worker thread) with what it is doing; stop() -> True ends it (Cancelled).  Raises InstallError.  Nothing is left half done."""
    say = progress or (lambda _t: None)
    stop = stop or (lambda: False)
    if kind not in ("cpu", "cuda"):
        raise InstallError(f"Unknown kind of download: {kind}")
    dest = packages_dir()
    parent = os.path.dirname(dest)
    try:
        os.makedirs(parent, exist_ok=True)
        free = shutil.disk_usage(parent).free / 1e9
    except OSError as e:
        raise InstallError(f"Cannot use the folder {parent}: {e}")
    need = NEED_FREE_GB[kind] if need_torch else NEED_FREE_GB["ultralytics"]
    if free < need:
        raise InstallError(f"There is not enough free disk space for this: about {need:.0f} GB is needed on the drive of {parent}, "
                           f"and {free:.1f} GB is free.")
    staging = dest + ".new"
    work = os.path.join(parent, "packages.download")
    for d in (staging, work):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(staging)
    os.makedirs(work)
    done_already = set()
    try:
        if need_torch:
            wheels = os.path.join(work, "torch")
            os.makedirs(wheels)
            idx = torch_index(kind)
            _run_pip(["download", "--dest", wheels, "torch", "torchvision"] + (["--index-url", idx] if idx else []), say, stop,
                     "Downloading torch " + ("with NVIDIA GPU support" if kind == "cuda" else "(the CPU version)") + " - this is the big one ...")
            _unpack_all(wheels, staging, say, stop)
            done_already = {_norm_name(w.split("-")[0]) for w in os.listdir(wheels) if w.endswith(".whl")}
            shutil.rmtree(wheels, ignore_errors=True)
        if need_ultralytics:
            wheels = os.path.join(work, "ultralytics")
            os.makedirs(wheels)
            _run_pip(["download", "--dest", wheels, "--no-deps", "ultralytics"], say, stop, "Downloading ultralytics ...")
            ultra = [os.path.join(wheels, w) for w in os.listdir(wheels) if w.endswith(".whl")]
            if not ultra:
                raise InstallError("ultralytics was not downloaded.")
            reqs = _wheel_requirements(ultra[0])
            need_dirs = []
            for k, (lines, flags) in enumerate([([r for r in reqs if _req_name(r) not in NO_DEPS], []),
                                                ([r for r in reqs if _req_name(r) in NO_DEPS], ["--no-deps"])]):
                if not lines:
                    continue
                req_file = os.path.join(work, f"ultralytics-needs-{k}.txt")
                with open(req_file, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
                wd = os.path.join(work, f"ultralytics-needs-{k}")
                os.makedirs(wd)
                _run_pip(["download", "--dest", wd, "-r", req_file] + flags, say, stop, "Downloading what ultralytics needs ...")
                need_dirs.append(wd)
            skip = done_already | {"torch", "torchvision"}                # torch comes from step 1 only (or from the Python itself), never from here
            _unpack_all(wheels, staging, say, stop, skip=skip)
            for wd in need_dirs:
                _unpack_all(wd, staging, say, stop, skip=skip)
        if stop():
            raise Cancelled()
        say("Putting the files in place ...")
        _move_into(staging, dest)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


def remove_packages():
    """Deletes what install_packages downloaded.  Raises InstallError when something could not be deleted (a training run still using it)."""
    d = packages_dir()
    for p in (d, d + ".new", d + ".download"):
        shutil.rmtree(p, ignore_errors=True)
    if os.path.exists(d):
        raise InstallError(f"Some files in {d} could not be deleted. Is a training run or the Gimble export still using them?")


# ---------------------------------------------------------------- distortions

def distortion_ranges(d):
    """The annotator's range dictionary for the chosen distortion types: a type that is off gets its 'no change' value."""
    ac = libs()[0]
    r = dict(ac.DEFAULT_DISTORTION_RANGES)
    for key, _label, rk, _lo, _hi, _dec, neutral in DISTORTION_TYPES:
        if key in d.get("ranges", {}):
            r[rk] = tuple(d["ranges"][key])
        if not d["types"].get(key, True):
            r[rk] = neutral
    r["blur_chance"] = float(d.get("blur_chance", 0.5)) if d["types"].get("blur", True) else 0.0
    return r


def lidar_distortions(d):
    """What the LiDAR network's training does to the training pictures, from the distortion settings `d`: None when distortions are off, else {"share", "ranges", "haze", "shift"}
    (lidar_distort.clean takes it).  A type that is ticked off gets its no-change value; haze and shift are off unless ticked."""
    if not d.get("enabled"):
        return None
    lx = lidar_distort()
    out = {"share": float(d.get("share", lx.DEFAULT_SHARE)), "ranges": distortion_ranges(d)}
    for key, _label, rk, _lo, _hi, _dec, neutral in lx.TYPES:
        on = bool((d.get("types") or {}).get(key, False))
        out[rk] = tuple((d.get("ranges") or {}).get(key, lx.DEFAULT_RANGES[rk])) if on else neutral
    return out


def distortion_preview_config(d, lidar):
    """What the Trainer's sample window shows for the distortion settings `d`, as if they were switched on (lidar_distort.clean's answer): the LiDAR network's changes, or, for another type,
    only the changes its distorted copies have (no haze, no shift)."""
    lx = lidar_distort()
    c = lidar_distortions(dict(d, enabled=True))
    if not lidar:
        for key, _label, rk, _lo, _hi, _dec, neutral in lx.TYPES:
            c[rk] = neutral
    return lx.clean(c)


def _pick_m(pk):
    """The distance in metres of a per-box pick ({"distance_m", "u", "v"} or None), or None when it has none."""
    try:
        m = float(pk["distance_m"])
    except (TypeError, KeyError, ValueError):
        return None
    return m if m > 0 and m == m and m != float("inf") else None


def _merge(base, new):
    out = json.loads(json.dumps(base))
    for k, v in (new or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def open_data_project(ac, folder):
    """An Annotator project (annotator_core.Project) on `folder` for reading its numbers: without the file lookup per picture that looks for files deleted outside the
    program (with tens of thousands of pictures that is most of the wait).  An older Annotator add-on that does not know the option is opened the old way."""
    try:
        return ac.Project(folder, reconcile=False)
    except TypeError:
        return ac.Project(folder)


class TrainingProject:
    def __init__(self, root):
        self.ac, self.dz, self.sz, self.ml = libs()
        self.root = os.path.abspath(root)
        os.makedirs(self.root, exist_ok=True)
        self.file = os.path.join(self.root, MARKER)
        self.data_dir = os.path.join(self.root, "data")
        self.models_dir = os.path.join(self.root, "models")
        self.runs_dir = os.path.join(self.root, "runs")
        self.cache_dir = os.path.join(self.root, "weights_cache")
        self.publish_shared = True           # a finished model is also saved in the Annotator's Models folder (a Workbench block keeps its models in its own project instead)
        self.lidar_source = None             # a Workbench block sets a function -> the wired Annotator's project (annotator_core.Project, read in place) or None: the LiDAR network's frames come from there
        try:
            with open(self.file, encoding="utf-8") as f:
                self.meta = json.load(f)
        except (OSError, ValueError):
            self.meta = {}
        self.meta.setdefault("format", FORMAT)
        self.meta.setdefault("settings", {})
        self.meta.setdefault("imports", [])
        for d in (self.data_dir, self.runs_dir, self.cache_dir):
            os.makedirs(d, exist_ok=True)
        self.data = open_data_project(self.ac, self.data_dir)
        self.save()

    def save(self):
        tmp = self.file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.meta, f, indent=2)
        os.replace(tmp, self.file)

    # ---- settings
    @property
    def settings(self):
        st = _merge(DEFAULTS, self.meta["settings"])
        st["model"]["type"] = OLD_TYPES.get(st["model"].get("type"), st["model"].get("type"))      # pretrained types are gone: all random weights
        st["model"].pop("start", None)
        return st

    def set_settings(self, new):
        self.meta["settings"] = _merge(self.meta["settings"], new)
        self.save()

    # ---- data: merge zips in, hand a master zip out
    def plan_import(self, zip_path, me, progress_cb=None):
        """Looks at what importing the zip would do (nothing changes).  The plan has 'conflicts' to ask about; pass it to apply_import."""
        self.data.editor_id = me["id"]
        workdir = tempfile.mkdtemp(prefix="trainer_zip_")
        try:
            plan = self.dz.plan_zip(self.data, zip_path, workdir, me, progress_cb)
        except Exception:
            shutil.rmtree(workdir, ignore_errors=True)
            raise
        plan["_workdir"] = workdir
        plan["_zip"] = zip_path
        return plan

    def apply_import(self, plan, choices, me, progress_cb=None):
        self.data.editor_id = me["id"]
        try:
            res = self.dz.apply_zip(self.data, plan, choices, me, progress_cb)
        finally:
            shutil.rmtree(plan.get("_workdir", ""), ignore_errors=True)
        self.meta["imports"].append({"zip": os.path.basename(plan.get("_zip", "")), "time": time.time()})
        self.save()
        return res

    def discard_plan(self, plan):
        shutil.rmtree(plan.get("_workdir", ""), ignore_errors=True)

    def export_zip(self, zip_path, me, progress_cb=None):
        """One zip with every annotated picture of this project (a 'master' dataset): the annotator can import it, so can another Trainer."""
        self.data.editor_id = me["id"]
        return self.dz.export_zip(self.data, zip_path, me, progress_cb)

    # ---- sets and classes
    def sets(self):
        """One row per set (recording): its name, pictures, annotated pictures and role.  Read from the manifest only: no picture's file is looked at."""
        try:
            return self.data.session_summary(check_files=False)
        except TypeError:                                            # (an older Annotator add-on)
            return self.data.session_summary()

    def set_role(self, session_id, role):
        """role 'train', 'val' (the whole set) or 'split' (in the automatic split, see split_plan / apply_split)."""
        n = self.data.set_session_role(session_id, role)
        self.data.save_manifest()
        return n

    def split_plan(self, settings=None, mode="update", sets=None, inputs=None, pins=None):
        """The automatic split as a plan, written nowhere (annotator_core.Project.split_plan)."""
        return self.data.split_plan(settings, mode, sets, inputs, pins)

    def apply_split(self, plan):
        """Keeps a plan: returns how many distorted copies of pictures that left training were removed."""
        return self.data.apply_split(plan)

    def clear_split(self):
        self.data.clear_split()

    def annotated_ids(self):
        return [i for i in self.data.list_images() if self.data.is_annotated(i)]

    def summary(self, classes=None, count=True, cache=None):
        """Counts for the window: pictures and boxes per class on each side, for the chosen classes (None = all).
        'dist' is how many of those boxes carry a LiDAR distance (what a classes + boxes + distance model learns distance from);
        'distort_pictures' is how many training pictures have a box of any class (those get distorted copies).
        count=False counts only the pictures on each side (from the manifest: no label or distance file is opened, whatever the number of pictures); the box numbers
        are then 0 and out['counted'] is False.  `cache` ({picture id: [(class id, has a distance), ...]}) keeps each picture's files from being read again when the
        numbers are worked out again (a set's role changed, a class ticked); the caller empties it when the data changed."""
        names = list(self.data.classes)
        use = [c for c in names if classes is None or c in classes]
        idx = {names.index(c): n for n, c in enumerate(use)}
        out = {"classes": use, "train": 0, "val": 0, "unsplit": 0, "unused": 0, "pending": self.data.split_pending(), "boxes": {"train": [0] * len(use), "val": [0] * len(use)},
               "dist": {"train": 0, "val": 0}, "distort_pictures": 0, "counted": bool(count)}
        for i in self.annotated_ids():
            side = self.data.split_side(i)
            if side == "unused":                                            # the gap beside a validation block: in neither
                out["unused"] += 1
                continue
            out[side] += 1
            if not count:
                continue
            feats = cache.get(i) if cache is not None else None
            if feats is None:
                boxes = self.data.get_boxes(i)
                feats = [(b[0], _pick_m(pk) is not None) for b, pk in zip(boxes, self.data.get_distances(i, len(boxes)))]
                if cache is not None:
                    cache[i] = feats
            out["distort_pictures"] += side == "train" and bool(feats)      # the pictures that get distorted copies (distortion_plan)
            for cid, has_distance in feats:
                if cid in idx:
                    out["boxes"][side][idx[cid]] += 1
                    out["dist"][side] += has_distance
        return out

    # ---- distortions (training pictures only)
    def clear_distortions(self):
        d = self.data
        d.manifest["distortions"] = {}
        for folder in (d.dist_images_dir, d.dist_labels_dir):
            for fn in os.listdir(folder):
                try:
                    os.remove(os.path.join(folder, fn))
                except OSError:
                    pass
        d.save_manifest()

    def _distortion_sig(self):
        s = self.settings["distortions"]
        return json.dumps([distortion_ranges(s), s["count"]], sort_keys=True, default=list)

    def distortion_plan(self, pictures):
        """What the next start has to make: {'enabled', 'count', 'pictures', 'ready', 'to_make'} for `pictures` training pictures with
        boxes (summary()['distort_pictures']).  'ready' = pictures that already have their copies under the settings as they are now;
        'to_make' = copies still to make.  Read from the picture list only (no files are opened), so it can follow every click."""
        s = self.settings["distortions"]
        count = int(s["count"])
        if not s["enabled"]:
            return {"enabled": False, "count": count, "pictures": pictures, "ready": 0, "to_make": 0}
        ready = 0
        if self.meta.get("distortion_sig") == self._distortion_sig():
            ready = sum(1 for i, v in self.data.manifest["distortions"].items() if len(v) >= count and self.data.split_side(i) == "train")
        ready = min(ready, pictures)
        return {"enabled": True, "count": count, "pictures": pictures, "ready": ready, "to_make": (pictures - ready) * count}

    def prepare_distortions(self, progress_cb=None, stop=None):
        """Makes the distorted copies the settings ask for (replacing earlier ones if the settings changed).  Validation sets get none.
        Returns the number of training pictures that have copies.  progress_cb(done, total) counts training pictures;
        stop() returning True ends it early with Cancelled (the copies made so far are kept, so the next start goes on from there)."""
        s = self.settings["distortions"]
        if not s["enabled"]:
            return 0
        sig = self._distortion_sig()
        if self.meta.get("distortion_sig") != sig:
            self.clear_distortions()
            self.meta["distortion_sig"] = sig
            self.save()
        # sync_labels=False: freeze() writes every copy's labels from its picture's boxes, the copies' own label files are not read here
        if not self.data.ensure_all_distortions(int(s["count"]), distortion_ranges(s), progress_cb, stop=stop, sync_labels=False):
            raise Cancelled()
        return sum(1 for i, v in self.data.manifest["distortions"].items() if v and self.data.split_side(i) == "train")

    # ---- the frozen copy a run trains on
    def freeze(self, dest, classes=None, distortions=False, progress_cb=None, stop=None):
        """Writes an Ultralytics-style dataset into dest from the data as it is NOW (pictures are hard-linked or copied).
        Returns (data_yaml, {'train', 'val', 'classes', 'dist': {'train', 'val'}}).  Distorted copies go to train only.
        distances.csv lists every box that has a LiDAR distance (a distorted copy keeps its picture's distances: only its colours changed).
        progress_cb(done, total) counts the source pictures; stop() returning True ends it with Cancelled."""
        d = self.data
        names = list(d.classes)
        use = [c for c in names if classes is None or c in classes]
        remap = {names.index(c): n for n, c in enumerate(use)}
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        counts = {"train": 0, "val": 0, "dist": {"train": 0, "val": 0}}
        for split in ("train", "val"):
            os.makedirs(os.path.join(dest, "images", split))
            os.makedirs(os.path.join(dest, "labels", split))
        dist_rows = []

        def put(split, name, src, boxes, picks):
            try:
                os.link(src, os.path.join(dest, "images", split, name + ".jpg"))
            except OSError:
                shutil.copyfile(src, os.path.join(dest, "images", split, name + ".jpg"))
            with open(os.path.join(dest, "labels", split, name + ".txt"), "w", encoding="utf-8") as f:
                for (c, xc, yc, w, h), pk in zip(boxes, picks):
                    if c in remap:
                        f.write(f"{remap[c]} {xc:.6f} {yc:.6f} {w:.6f} {h:.6f}\n")
                        m = _pick_m(pk)
                        if m is not None:                      # the same 6 decimals as the label file: boxes are matched by their numbers
                            dist_rows.append((split, name, remap[c], use[remap[c]], f"{xc:.6f}", f"{yc:.6f}", f"{w:.6f}", f"{h:.6f}", f"{m:.3f}"))
                            counts["dist"][split] += 1
            counts[split] += 1

        ids = self.annotated_ids()
        for k, i in enumerate(ids):
            if stop and k % 20 == 0 and stop():
                raise Cancelled()
            if progress_cb:
                progress_cb(k, len(ids))
            split = d.split_side(i)
            if split == "unused":                              # the gap beside a validation block: in neither
                continue
            boxes = d.get_boxes(i)
            picks = d.get_distances(i, len(boxes))
            put(split, i, d.image_path(i), boxes, picks)
            if distortions and split == "train":               # validation pictures are never distorted
                for v in d.manifest["distortions"].get(i, []):
                    p = os.path.join(d.dist_images_dir, v + ".jpg")
                    if os.path.exists(p):
                        put("train", v, p, boxes, picks)
        import csv
        with open(os.path.join(dest, "distances.csv"), "w", newline="", encoding="utf-8") as f:
            wr = csv.writer(f)
            wr.writerow(["split", "image", "class_id", "class", "xc", "yc", "w", "h", "distance_m"])
            wr.writerows(dist_rows)
        yaml_path = os.path.join(dest, "data.yaml")
        with open(yaml_path, "w", encoding="utf-8") as f:
            f.write(f"path: {dest.replace(os.sep, '/')}\ntrain: images/train\nval: images/val\nnc: {len(use)}\nnames:\n")
            for n, c in enumerate(use):
                f.write(f"  {n}: {c}\n")
        counts["classes"] = use
        return yaml_path, counts

    # ---- models
    def distance_dir(self):
        return os.path.join(self.models_dir, DISTANCE_DIR)

    def list_distance_models(self):
        """The distance-only models of this project (models/Distance/*.opdm), newest first, in the shape of ml.list_versions plus 'kind': 'distance', 'family' and 'id'."""
        return list_distance_versions(self.models_dir)

    def list_models(self):
        out = self.list_distance_models()
        for key in self.ml.FOLDERS:
            out += self.ml.list_versions(self.models_dir, key)
        return sorted(out, key=lambda v: v["ts"], reverse=True)

    def import_model(self, path):
        """Takes a model file (a .pt, with its .json information when there is one next to it) into this project's models.  -> the path of the copy.
        The kind is read from the file (a distance model goes with the Scratch models); a file that is here already (same name and size) is not copied again."""
        ml = self.ml
        if is_distance_file(path):
            return self._import_distance_model(path)
        key = "scratch" if checkpoint_kind(path) in ("two", "old") else "assist"
        d = ml.folder_path(self.models_dir, key)
        os.makedirs(d, exist_ok=True)
        stem, n = os.path.splitext(os.path.basename(path))[0], 1
        dest = os.path.join(d, stem + ".pt")
        while os.path.exists(dest):
            if os.path.getsize(dest) == os.path.getsize(path):
                return dest
            n += 1
            dest = os.path.join(d, f"{stem}_{n}.pt")
        tmp = dest + ".part"
        shutil.copyfile(path, tmp)
        os.replace(tmp, dest)
        info = ml.read_info(path)
        if info:
            info = dict(info, kind=key)
            ml._write_json_atomic(ml.info_path(dest), info)
        else:
            ml.ensure_info(key, dest)                    # the size is read from the model itself (needs torch; without it the model is listed with no size)
        return dest

    def _import_distance_model(self, path):
        """A .opdm or .oplm file into models/Distance (a file that is there already, same name and size, is not copied again).  It must be a distance model file."""
        if read_distance_header(path) is None:
            raise ValueError(f"{os.path.basename(path)} is not an OpenPara distance model file.")
        d = self.distance_dir()
        os.makedirs(d, exist_ok=True)
        ext = LIDAR_EXT if path.lower().endswith(LIDAR_EXT) else DISTANCE_EXT
        stem, n = os.path.splitext(os.path.basename(path))[0], 1
        dest = os.path.join(d, stem + ext)
        while os.path.exists(dest):
            if os.path.getsize(dest) == os.path.getsize(path):
                return dest
            n += 1
            dest = os.path.join(d, f"{stem}_{n}{ext}")
        tmp = dest + ".part"
        shutil.copyfile(path, tmp)
        os.replace(tmp, dest)
        return dest

    def export_model(self, path, dest):
        """Writes the model `path` out as a file: the .pt as `dest` (made to end in .pt) and its information as the .json beside it.  -> the .pt written.
        A distance-only model is one file, written as `dest` (made to end in .opdm)."""
        ml = self.ml
        if is_distance_file(path):
            ext = LIDAR_EXT if path.lower().endswith(LIDAR_EXT) else DISTANCE_EXT
            if not dest.lower().endswith(ext):
                dest += ext
            os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
            tmp = dest + ".part"
            shutil.copyfile(path, tmp)
            os.replace(tmp, dest)
            return dest
        if not dest.lower().endswith(".pt"):
            dest += ".pt"
        os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
        tmp = dest + ".part"
        shutil.copyfile(path, tmp)
        os.replace(tmp, dest)
        info = ml.read_info(path)
        if info:
            ml._write_json_atomic(ml.info_path(dest), info)
        return dest

    def remove_model(self, path):
        """Deletes a model of this project (the .pt and its .json, or the one .opdm file)."""
        for f in ((path,) if is_distance_file(path) else (path, self.ml.info_path(path))):
            try:
                os.remove(f)
            except OSError:
                pass

    def newest_matching(self, key, size, classes):
        """The newest saved model of this size whose classes are exactly `classes` (to continue from), or None."""
        best = None
        for d in (self.models_dir, annotator_models_dir()):
            for v in self.ml.list_versions(d, key):
                if v["size"] == size and v["classes"] == list(classes) and (best is None or v["ts"] > best["ts"]):
                    best = v
        return best

    # ---- the LiDAR network
    def lidar_params(self, params=None):
        """The settings of a LiDAR run: LIDAR_DEFAULTS over what the window saved (a missing or empty value is the default)."""
        out = dict(LIDAR_DEFAULTS)
        for k, v in (params if params is not None else (self.settings.get("model") or {}).get("params") or {}).items():
            if k in out and (v is not None or k == "range_m"):
                out[k] = v
        out["calibration"] = str(out.get("calibration") or "")
        out["slam"] = "add" if str(out.get("slam") or "").lower() == "add" else "off"                 # SLAM map dots on the training frames ("add") or not ("off")
        try:
            out["slam_cutoff"] = float(min(max(float(out.get("slam_cutoff", 0.75)), 0.0), 1.0))
        except (TypeError, ValueError):
            out["slam_cutoff"] = 0.75
        out["fixes"] = "off" if str(out.get("fixes") or "on").lower() == "off" else "on"            # the hand corrections of the dots (lidar_fix) used by a run, or not
        out["weight_decay"] = lidar_data().clean_weight_decay(out.get("weight_decay"))
        return out

    def lidar_data_project(self):
        """Where the LiDAR network's frames come from: the Annotator wired to a Workbench block, read where it is (every picture it has with a depth image, annotated or not, and nothing
        is copied here first), else this project's own pictures (the ones taken or imported into it)."""
        fn = self.lidar_source
        if callable(fn):
            try:
                p = fn()
            except Exception:  # noqa: BLE001           (a source that cannot be read now: the project's own pictures are the answer)
                p = None
            if p is not None:
                return p
        return self.data

    def lidar_counts(self):
        """The LiDAR frames the project has, from the manifest alone (see lidar_data.counts_of): what the window shows before the frames are counted."""
        return lidar_data().counts_of(self.lidar_data_project())

    def lidar_plan(self, params=None):
        """What a LiDAR run would use, without making anything: -> {"frames": [...], "assign": {id: side}, "split": info, "camera": ..., "params": ..., "timing": {...}}.
        The pictures are CHOSEN first, from the manifest alone (which recordings are held out, then the 1st and every Nth picture of each: nothing is looked at), and only the files of the
        pictures that were chosen are then looked for (many at a time: the folders are listed once when most of their files are wanted).  A chosen picture that lacks a file is left out
        ("missing" in the allocation, counted in split["missing"] and said in its note); a picture that is skipped is never looked at.  "frames" are all the pictures the manifest lists
        (a window that browses them reads them when it shows one), without the ones that were found to be missing."""
        ld = lidar_data()
        prm = self.lidar_params(params)
        src = self.lidar_data_project()
        t0 = time.perf_counter()
        listed = ld.listed_frames(src, paths=True)
        assign, info = ld.allocate_frames(listed, float(prm["share"]) / 100.0, int(prm["seed"]), prm["stride_train"], prm["stride_val"], pins=self.lidar_pins())
        t1 = time.perf_counter()
        threads = ld.io_threads(prm.get("cores"))
        lost = ld.missing_frames(listed, assign, threads)
        for i in lost:
            assign[i] = "missing"
        if lost:
            gone = set(lost)
            listed = [f for f in listed if f.id not in gone]
            for key in ("train", "val"):
                info[key] = sum(1 for v in assign.values() if v == key)
            info["missing"] = len(lost)
            info["note"] = "; ".join(x for x in (info.get("note"), f"{len(lost):,} of the chosen pictures lack a picture or a depth file") if x)
        info["pins"] = self.lidar_pins()
        t2 = time.perf_counter()
        chosen = info.get("train", 0) + info.get("val", 0) + len(lost)
        cal = lidar_calib().make_plan(src, listed, assign, prm, lidar_path=getattr(src, "lidar_path", None))
        return {"frames": listed, "assign": assign, "split": info, "params": prm, "calibration": cal,
                "timing": {"listed": info.get("frames", 0), "chosen": chosen, "threads": threads, "choose_s": t1 - t0, "look_s": t2 - t1}}

    def lidar_camera(self, plan):
        """The camera of the frames of a plan (lidar_data.camera_of), told which recordings the chosen calibration brings to one camera."""
        lcal = lidar_calib()
        cal = plan.get("calibration")
        return lidar_data().camera_of(self.lidar_data_project(), plan["frames"], calibration=lcal.camera_hint(cal) if cal else None)

    def keep_calibration(self, path):
        """Takes a calibration file into the project (so a run does not need the Gimble's thumb drive): checks it, copies it unchanged to <project>/calibration/<id>/<its name> and returns
        that path (two different calibrations never share a place, the same one is kept once).  A file that cannot be used raises ValueError with a sentence."""
        cal = lidar_calib().load_file(path)
        folder = os.path.join(self.root, "calibration", cal.id)
        os.makedirs(folder, exist_ok=True)
        dest = os.path.join(folder, os.path.basename(path))
        tmp = dest + ".part"
        shutil.copyfile(path, tmp)
        os.replace(tmp, dest)
        return dest

    def lidar_pins(self):
        """The recordings the person marked by hand for the LiDAR network: {recording: "train" | "val"}.  A recording that is not here (or was set back to "auto") is left to the share.
        They are kept with the project's settings (a Workbench block keeps those), by the recording's name: nothing is written into the Annotator's folder.
        A recording that came from a corrected dataset (lidar_fix) says its side in its own meta.json and is on that side unless the person pinned it the other way."""
        pins = self.settings.get("lidar_pins") or {}
        mine = {k: v for k, v in pins.items() if v in ("train", "val")}
        try:
            theirs = lidar_fix().dataset_sides(self.lidar_data_project())      # a recording that came from a corrected dataset says its own side in its meta.json; a pin of the person wins
        except Exception:  # noqa: BLE001
            theirs = {}
        return {**theirs, **mine}

    def set_lidar_pin(self, recording, role):
        """role "train" | "val" marks the recording; "auto" gives it back to the share."""
        if role not in ("train", "val", "auto"):
            raise ValueError("role must be 'train', 'val' or 'auto'")
        self.set_settings({"lidar_pins": {str(recording): role}})

    # ---- hand corrections of the dots (lidar_fix)
    def fix_store(self):
        """The corrections of this project, kept in <project>/lidar_fixes (lidar_fix.FixStore).  Nothing is written into the Annotator's folder."""
        return lidar_fix().FixStore(os.path.join(self.root, "lidar_fixes"))

    def lidar_corrector(self, plan):
        """The Corrector a run of `plan` uses for the depth images of the recordings that are done again with the chosen calibration (None when none is chosen or it cannot be read)."""
        cal = plan.get("calibration")
        if not (cal and cal.get("target")):
            return None
        lcal, src = lidar_calib(), self.lidar_data_project()
        return lcal.Corrector(cal, lidar_path=getattr(src, "lidar_path", None), read_depth=lidar_data().read_depth_mm)

    def lidar_depth_key(self, f, plan, cache=None):
        """Which lens and alignment the dots of picture `f` are drawn with in a run of `plan` (a corrections record is used only with the same one): the chosen calibration's id when the
        recording is done again with it, the recording's own when it is used as recorded (or was made with the same one), "recorded" when it does not say."""
        cache = cache if cache is not None else {}
        cal = plan.get("calibration") or {}
        s = (cal.get("sessions") or {}).get(f.session)
        if s and s.get("action") == "fix" and cal.get("target"):
            return cal["target"].id
        if s and s.get("action") == "same" and s.get("source_id"):
            return s["source_id"]
        if f.session not in cache:
            lcal = lidar_calib()
            src, _why = lcal.from_meta(lcal.read_meta(self.lidar_data_project(), f.session))
            cache[f.session] = src.id if src else "recorded"
        return cache[f.session]

    def lidar_depth_for(self, f, plan, corr=None, fixes=False, cache=None):
        """The depth image of picture `f` ((H, W) uint16 millimetres) exactly as a run of `plan` would have it: done again with the calibration where the plan says so, as recorded otherwise.
        With `fixes` the person's corrections for it are made as well (when they were made with the same lens)."""
        ld = lidar_data()
        if corr is not None and corr.wants(f):
            fd, tmp = tempfile.mkstemp(suffix=".png", prefix="lidar_depth_")
            os.close(fd)
            try:
                depth = ld.read_depth_mm(tmp) if corr.correct(f, tmp) else ld.read_depth_mm(f.depth)
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        else:
            depth = ld.read_depth_mm(f.depth)
        if fixes:
            lf = lidar_fix()
            rec = self.fix_store().get(f.id)
            if rec and rec.get("state") == "fixed" and str(rec.get("calibration") or "") == str(self.lidar_depth_key(f, plan, cache) or ""):
                depth = lf.apply_edits(depth, rec)[0]
        return depth

    def lidar_run_fixes(self, plan):
        """What a run needs to make the person's corrections in its copy of the frames (lidar_fix.RunFixes), or None when there are none."""
        lf = lidar_fix()
        store = self.fix_store()
        if not any(r.get("state") == "fixed" for r in store.index().values()):
            return None
        cache = {}
        return lf.RunFixes(store, lambda f: self.lidar_depth_key(f, plan, cache))

    def lidar_error_runs(self):
        """The runs that kept how far off the network was picture by picture (frame_errors.json), newest first: [{"run", "path", "time", "pictures", "best_epoch"}]."""
        return lidar_fix().error_runs(self.runs_dir)

    def export_lidar_dataset(self, dest, plan=None, progress_cb=None, stop=None, name=""):
        """The data of the LiDAR network as a dataset in the new folder `dest`: every recording whole (every picture, not only the ones the strides use), its depth images as a run would have them
        (calibration done) with the person's corrections in them, each recording wholly training or wholly held out (the side the settings give it now, or the one it already had), written as a
        Gimble recording so the Annotator's own import takes it.  The pictures between the two parts of a single recording that is held out by its last part are left out.  The annotations
        (boxes) are not part of it.  -> {"dataset": dest, "version", "recordings": [...], "pictures", "missing", "skipped_other_lens"}"""
        ld, lf, lcal = lidar_data(), lidar_fix(), lidar_calib()
        plan = plan or self.lidar_plan()
        prm, src = plan["params"], self.lidar_data_project()
        listed = plan["frames"]
        everything, _info = ld.allocate_frames(listed, float(prm["share"]) / 100.0, int(prm["seed"]), 1, 1, pins=self.lidar_pins())
        cal = lcal.make_plan(src, listed, everything, prm, lidar_path=getattr(src, "lidar_path", None))
        if cal and cal.get("error"):
            raise ValueError(cal["error"])
        full = dict(plan, assign=everything, calibration=cal)
        corr = self.lidar_corrector(full)
        store = self.fix_store()
        index = store.index()
        frames = [f for f in listed if everything.get(f.id) in ("train", "val")]
        have = ld.existing_paths([p for f in frames for p in (f.image, f.depth)], ld.io_threads(prm.get("cores")), universe=len(frames))
        gone = [f for f in frames if f.image not in have or f.depth not in have]
        frames = [f for f in frames if f.image in have and f.depth in have]
        if not frames:
            raise ValueError("There are no pictures to export.")
        sides = {}
        for f in frames:
            sides.setdefault(f.session, set()).add(everything[f.id])
        version = store.exports() + 1
        names = lf.dataset_names(sides, version)
        cache = {}
        groups = {}
        for f in frames:
            groups.setdefault((f.session, everything[f.id]), []).append(f)
        skipped_other = 0
        recs = []
        manifest = getattr(src, "manifest", {}).get("images", {})
        for (session, side), fr in sorted(groups.items()):
            key = self.lidar_depth_key(fr[0], full, cache)
            source_meta = lcal.read_meta(src, session)
            carried = ((source_meta.get(lf.DATASET_KEY) or {}).get("edited") or []) if isinstance(source_meta.get(lf.DATASET_KEY), dict) else []
            block = None
            act = ((cal or {}).get("sessions") or {}).get(session, {}).get("action")
            if cal and cal.get("target") and act == "fix":
                block = self._calibration_block(cal)
            edited = set(int(i) for i in carried)
            rows = []
            for f in fr:
                r = index.get(f.id)
                mine = bool(r and r.get("state") == "fixed" and str(r.get("calibration") or "") == str(self.lidar_depth_key(f, full, cache) or ""))
                if r and r.get("state") == "fixed" and not mine:
                    skipped_other += 1
                if mine:
                    edited.add(int(f.index))
                m = manifest.get(f.id) or {}
                rows.append({"index": f.index, "image": f.image, "depth": (lambda f=f: self.lidar_depth_for(f, full, corr, fixes=True, cache=cache)), "time_unix": m.get("time_unix"),
                             "sharpness": m.get("sharpness"), "edited": mine or int(f.index) in edited})
            recs.append({"name": names[(session, side)], "side": side, "frames": rows,
                         "meta": lf.meta_for_export(source_meta, side, version, session, edited, calibration_block=block, calibration_id=key)})
        summary = lf.export_dataset(dest, recs, progress=progress_cb, stop=stop, name=name, version=version)
        store.next_version()
        return {"dataset": dest, "version": version, "recordings": summary["recordings"], "pictures": sum(r["pictures"] for r in summary["recordings"]), "missing": len(gone),
                "skipped_other_lens": skipped_other}

    @staticmethod
    def _calibration_block(cal):
        """The calibration block of a meta.json for the chosen calibration (what the depth images of a recording done again with it are drawn with)."""
        with open(cal["path"], encoding="utf-8") as fh:
            d = json.load(fh)
        block = d.get("calibration") if isinstance(d.get("calibration"), dict) else d
        t = cal["target"]
        return {"lens": block["lens"], "R_camera_from_lidar": block["R_camera_from_lidar"], "t_camera_from_lidar_m": block["t_camera_from_lidar_m"], "id": t.id, "note": block.get("note", "")}

    def import_lidar_dataset(self, folder, progress_cb=None):
        """Takes the recordings of a corrected dataset (export_lidar_dataset) into this project's own pictures.  Each recording keeps the side it was exported on (the Trainer reads it from the
        recording's meta.json, see lidar_pins), so a run holds out the same recordings again whatever the share.  -> [{"session", "side", "new", "skipped", "no_depth"}]
        A Trainer that reads its pictures from a wired Annotator cannot take them in here: they go into the Annotator (Import Gimble session), which keeps them whole."""
        fn = self.lidar_source
        if callable(fn):
            try:
                wired = fn() is not None
            except Exception:  # noqa: BLE001
                wired = False
            if wired:
                raise ValueError("This Trainer reads its pictures from the Annotator wired to it, so the dataset goes into that Annotator: Data > Import Gimble session, once for each recording folder "
                                 "of the dataset. The recordings say which side they are on, and the Trainer takes that from there.")
        return lidar_fix().import_dataset(self.data, folder, progress_cb)

    def lidar_listed(self):
        """The LiDAR frames the manifest lists, no file looked for (cheap, also with tens of thousands of pictures)."""
        return lidar_data().listed_frames(self.lidar_data_project())

    def lidar_sets(self, params=None):
        """One row per recording for the Data page of a LiDAR run, from the manifest alone: {"session_id", "samples", "annotated", "role": "auto" | "train" | "val",
        "goes": what the settings make of it now: "train" | "val"}, and the allocation (info of lidar_data.allocate_frames) as the second value."""
        ld = lidar_data()
        frames = self.lidar_listed()
        prm = self.lidar_params(params)
        pins = self.lidar_pins()
        _assign, info = ld.allocate_frames(frames, float(prm["share"]) / 100.0, int(prm["seed"]), prm["stride_train"], prm["stride_val"], pins=pins)
        held = set(info.get("val_sessions") or [])
        rows = []
        for r in ld.recordings_of(frames):
            rows.append({"session_id": r["session"], "samples": r["frames"], "annotated": r["annotated"], "role": pins.get(r["session"], "auto"),
                         "goes": "val" if r["session"] in held else "train"})
        return rows, info

    def freeze_lidar(self, dest, plan, progress_cb=None, stop=None, slam=None, fixes=None):
        """The frames of a LiDAR run into dest/lidar (pictures and depth images hard-linked or copied, many at a time) and dest/lidar/frames.json: the rows of the frames that train and of
        the frames that are held out, the split, the camera of the recordings and the histogram of the dots of the training frames.  The frames left out between them are not copied.
        With a calibration chosen (plan["calibration"]) the depth images of the recordings that were made with another calibration are NOT linked: new ones are made in the run's folder
        (lidar_calib), from the raw points where the recording kept them and from the depth image otherwise; the pictures, the annotations and the project are not touched.
        `fixes` (lidar_fix.RunFixes) makes the person's corrections of the dots in the copy of the pictures that have some, after the calibration and before the SLAM dots (training and held out).
        -> {"train", "val", "gap", "stats", "camera", "calibration": what was done or None, "slam", "fixes", "timing": {"link_s", "stats_s", "threads"}}"""
        ld = lidar_data()
        lcal = lidar_calib()
        base = os.path.join(dest, "lidar")
        os.makedirs(os.path.join(base, "images"), exist_ok=True)
        os.makedirs(os.path.join(base, "depth"), exist_ok=True)
        rows = {"train": [], "val": []}
        frames = [f for f in plan["frames"] if plan["assign"].get(f.id) in ("train", "val")]
        threads = ld.io_threads(plan["params"].get("cores"))
        src = self.lidar_data_project()
        cal = plan.get("calibration")
        if cal and cal.get("error"):
            raise ValueError(cal["error"])
        corr = lcal.Corrector(cal, lidar_path=getattr(src, "lidar_path", None), read_depth=ld.read_depth_mm) if cal and cal.get("target") else None

        def link(a, b):
            try:
                os.link(a, b)
            except OSError:
                shutil.copyfile(a, b)

        def put(f):
            img, dep = os.path.join(base, "images", f.id + ".jpg"), os.path.join(base, "depth", f.id + ".png")
            link(f.image, img)
            if not (corr and corr.wants(f) and corr.correct(f, dep)):
                link(f.depth, dep)                                # as recorded (no calibration, the same one, or one that cannot be used for this picture)
            if fixes is not None and fixes.wants(f):
                fixes.add(f, dep, plan["assign"].get(f.id))       # the person's corrections of the dots, training and held-out alike: in a NEW file over the link, as the dots stand after the calibration
            if slam is not None and plan["assign"].get(f.id) == "train":
                slam.add(f, dep)                                  # the map's sure dots added, in a NEW file over the link (the project's own depth image is never written to)
            return {"id": f.id, "session": f.session, "index": f.index, "image": img, "depth": dep, "width": f.width, "height": f.height, "annotated": f.annotated}
        t0 = time.perf_counter()
        for k, row in enumerate(ld.par_iter(put, frames, threads)):
            if stop and k % 50 == 0 and stop():
                raise Cancelled()
            if progress_cb and k % 10 == 0:
                progress_cb(k, len(frames))
            rows[plan["assign"][row["id"]]].append(row)
        t1 = time.perf_counter()
        report = corr.report() if corr else None
        slam_report = slam.report() if slam is not None else None
        fix_report = fixes.report() if fixes is not None else None
        cam = self.lidar_camera(plan)
        if report:
            cam["calibration"] = {k: report[k] for k in ("id", "name", "model", "image_size", "camera_matrix", "note", "fixed", "route1", "route2", "dots_in", "dots_out")}
        stats = ld.range_stats([ld.Frame(r["id"], r["session"], r["index"], r["image"], r["depth"], r["width"], r["height"], 0, r["annotated"]) for r in rows["train"]], workers=threads)
        t2 = time.perf_counter()
        with open(os.path.join(base, "frames.json"), "w", encoding="utf-8") as fh:
            json.dump({"train": rows["train"], "val": rows["val"], "split": plan["split"], "camera": cam, "stats": stats, "params": plan["params"], "calibration": report, "slam": slam_report, "fixes": fix_report,
                       "boxes": lidar_eval().box_rows(src, plan["frames"], plan["assign"], "val")}, fh)
        return {"train": len(rows["train"]), "val": len(rows["val"]), "gap": plan["split"].get("gap", 0), "stats": stats, "camera": cam, "calibration": report, "slam": slam_report, "fixes": fix_report,
                "timing": {"link_s": t1 - t0, "stats_s": t2 - t1, "threads": threads}}

    def _start_lidar(self, m, spec, python, me_name, tell, stop, sweep=None):
        """The LiDAR network: no boxes and no distorted copies, the frames with a depth image (all of them, annotated or not: from the wired Annotator where there is one, else the
        project's own), split into training and held-out, then the job.
        sweep (a parameter sweep's run, lidar_sweep): the run saves no model into the project's models (the sweep copies the run's own model out) and, with "raw_dots", keeps every dot."""
        prm = self.lidar_params(m.get("params"))
        tell("copy")
        plan = self.lidar_plan(prm)
        if not plan["frames"]:
            raise ValueError(("None of the pictures in the Annotator has a LiDAR depth image.\n\nThe LiDAR network learns from the dots of a Gimble recording: import one in the Annotator "
                              "(Data > Import session).") if self.lidar_data_project() is not self.data else
                             ("None of the pictures has a LiDAR depth image.\n\nThe LiDAR network learns from the dots of a Gimble recording: import one in the Annotator "
                              "(Data > Import session), then take the data again here."))
        if (plan.get("calibration") or {}).get("error"):
            raise ValueError(plan["calibration"]["error"] + "\n\nChoose the calibration file again on the Model page, or clear it to use the depth images as they were recorded.")
        info = plan["split"]
        if info.get("train", 0) == 0:
            raise ValueError("There are no training frames. Hold out a smaller share, or mark fewer recordings Validation.")
        if info.get("val", 0) == 0:
            raise ValueError("There are no held-out frames, so nothing could say how good the network is.\n\nRaise the share held out, or mark a recording Validation (with one recording, the last part of it is held out).")
        run_id = time.strftime("%Y%m%d_%H%M%S") + f"_{m['type']}_{m['size']}"
        run_dir, n = os.path.join(self.runs_dir, run_id), 1
        while os.path.exists(run_dir):
            n += 1
            run_dir = os.path.join(self.runs_dir, f"{run_id}_{n}")
        os.makedirs(run_dir)
        try:
            slam = None
            if prm.get("slam") == "add":
                tell("slam")
                slam = lidar_slam().prepare(self, plan, lambda d, t: tell("slam", d, t), stop)        # the maps of the recordings: made the first time, read from then on
                if stop and stop():
                    raise Cancelled()
            fixes = self.lidar_run_fixes(plan) if prm.get("fixes") != "off" else None
            out = self.freeze_lidar(run_dir, plan, lambda d, t: tell("copy", d, t), stop, slam=slam, fixes=fixes)
        except BaseException:
            shutil.rmtree(run_dir, ignore_errors=True)
            raise
        job = {"data_yaml": None, "run_dir": run_dir, "type": m["type"], "size": m["size"], "epochs": int(prm["epochs"]), "patience": int(prm["patience"]), "batch": int(prm["batch"]),
               "imgsz": int(prm["width"]), "workers": 2, "device": None, "classes": [], "counts": {"train": out["train"], "val": out["val"]}, "distance": True, "dist_counts": {"train": 0, "val": 0},
               "lr": None, "start_weights": None, "based_on": None, "distance_only": True, "models_key": spec["models_key"],
               "models_dirs": [self.models_dir] + ([annotator_models_dir()] if self.publish_shared else []), "trainer": (m.get("name") or "").strip() or me_name or "trainer", "model_name": (m.get("name") or "").strip(),
               "lib_dir": ANNOTATOR_APP, "params": {k: v for k, v in prm.items() if k in ("range_m", "seed", "lr", "patience", "weights", "support", "head", "bins", "softness", "cores", "weight_decay")},
               "prep": dict(plan.get("timing") or {}, **(out.get("timing") or {})),
               "distortions": lidar_distortions(self.settings["distortions"]),
               "geo_models": [v["path"] for v in self.list_distance_models() if v.get("family") != lidar_model().FAMILY and str(v["path"]).lower().endswith(DISTANCE_EXT)]}
        if sweep:
            job["models_dirs"] = []                                  # a sweep's runs are not models of the project
            job["raw_dots"] = bool(sweep.get("raw_dots", True))
            job["sweep"] = True
        with open(os.path.join(run_dir, "job.json"), "w", encoding="utf-8") as f:
            json.dump(job, f, indent=2)
        if stop and stop():
            shutil.rmtree(run_dir, ignore_errors=True)
            raise Cancelled()
        tell("start")
        return Job.start(run_dir, spec["script"], python, cwd=self.cache_dir)

    # ---- runs
    def start_run(self, me_name, progress_cb=None, python=None, stop=None, **overrides):
        """Freezes the data and starts the training script in the background.  Returns a Job.
        overrides replace values of the saved model settings (type, size, epochs, classes, continue_from, name ...).

        This can take minutes (the distorted copies of thousands of pictures), so a window calls it in a thread:
            progress_cb(stage, done, total)   stage is "model" (reading the model to continue from), "distortions" (training pictures
                                              done), "copy" (pictures put into the run's frozen copy) or "start"; total 0 = not counted
            stop()                            returning True ends it with Cancelled; nothing is left of the run, the copies made are kept"""
        def tell(stage, done=0, total=0):
            if progress_cb:
                progress_cb(stage, done, total)
        s = self.settings
        sweep = overrides.pop("sweep", None)                         # a parameter sweep's run (LiDAR network only): see _start_lidar
        m = dict(s["model"])
        m.update({k: v for k, v in overrides.items() if v is not None})
        m["type"] = OLD_TYPES.get(m["type"], m["type"])
        types = model_types()
        if m["type"] not in types:
            raise ValueError(f"Unknown model type: {m['type']}")
        python = python or s.get("python") or train_python()
        prev = None
        spec = types[m["type"]]
        if not spec.get("continue", True):
            m["continue_from"] = None                                # a distance-only model is trained from random weights: there is nothing to go on from
        if m.get("continue_from"):
            if not os.path.isfile(m["continue_from"]):
                raise ValueError(f"The model to continue from is not there: {m['continue_from']}")
            if types[m["type"]]["script"] in (HELPER_SCRIPT, DISTANCE_SCRIPT):
                if checkpoint_kind(m["continue_from"]) == "old":
                    raise ValueError(OLD_KIND_TEXT)
                m["type"] = type_for_checkpoint(m["continue_from"], m["type"])     # a model with a distance model keeps it
            tell("model")
            prev = checkpoint_info(python, m["continue_from"], stop)
            m["size"] = prev["size"] or m["size"]
        spec = types[m["type"]]                                      # (continuing a model can change the type)
        if m["size"] not in spec["sizes"]:
            m["size"] = spec["default_size"]
        if spec.get("lidar"):
            return self._start_lidar(m, spec, python, me_name, tell, stop, sweep=sweep)
        names = [c for c in self.data.classes if m.get("classes") is None or c in m["classes"]]
        if prev and prev["classes"] != names:
            raise ValueError("The model you are continuing from knows these classes:\n    " + ", ".join(prev["classes"])
                             + "\n\nbut the classes ticked here are:\n    " + ", ".join(names)
                             + "\n\nThey must be the same, in the same order. Tick exactly those classes, or untick \"Continue from existing model\".")
        distort = bool(s["distortions"]["enabled"]) and spec.get("distortions", True)       # (a distance-only model learns from the original pictures' boxes: no copies)
        if distort:
            tell("distortions")
            self.prepare_distortions(lambda d, t: tell("distortions", d, t), stop)
        run_id = time.strftime("%Y%m%d_%H%M%S") + f"_{m['type']}_{m['size']}"
        run_dir, n = os.path.join(self.runs_dir, run_id), 1
        while os.path.exists(run_dir):
            n += 1
            run_dir = os.path.join(self.runs_dir, f"{run_id}_{n}")
        os.makedirs(run_dir)
        try:
            tell("copy")
            yaml_path, counts = self.freeze(os.path.join(run_dir, "dataset"), m.get("classes"), distort,
                                            lambda d, t: tell("copy", d, t), stop)
        except BaseException:
            shutil.rmtree(run_dir, ignore_errors=True)          # nothing is left of a run that did not start
            raise
        if counts["train"] == 0:
            shutil.rmtree(run_dir, ignore_errors=True)
            raise ValueError("There are no training pictures. Import a dataset and keep at least one set as Training.")
        if counts["val"] == 0:
            shutil.rmtree(run_dir, ignore_errors=True)
            raise ValueError("There are no validation pictures. Mark at least one fully annotated set as Validation (the scores come from it).")
        if spec.get("distance") and counts["dist"]["train"] == 0:
            shutil.rmtree(run_dir, ignore_errors=True)
            raise ValueError(("None of the training boxes" + (" of the ticked classes" if m.get("classes") else "") + " has a distance, so "
                             + ("this model" if spec.get("numpy_only") else "the distance part of this model") + " has nothing to learn from.\n\nDistances come from LiDAR recordings: in the Annotator, pick the distance "
                             "of a box on a picture that has depth, then make the dataset zip again.\n\n"
                             + ("" if spec.get("numpy_only") else "To train without distance, choose a \"Classes + boxes\" model type.")).rstrip())
        job = {"data_yaml": yaml_path, "run_dir": run_dir, "type": m["type"], "size": m["size"], "epochs": int(m["epochs"]),
               "patience": int(m["patience"]), "batch": int(m["batch"]), "imgsz": int(m["imgsz"]), "workers": 2, "device": None,
               "classes": counts["classes"], "counts": {"train": counts["train"], "val": counts["val"]},
               "distance": bool(spec.get("distance")), "dist_counts": counts["dist"], "lr": None,
               "start_weights": m["continue_from"] if prev else None, "based_on": os.path.basename(m["continue_from"]) if prev else None,
               # distance_only: the detector of the model to continue from is kept as it is, only the distance model is trained
               "distance_only": bool(prev and spec.get("distance") and m.get("distance_only", True)),
               "cfg": spec.get("cfg", "yolo26{size}.yaml"), "fallback": spec.get("fallback", "yolo11{size}.yaml"),
               "models_key": spec["models_key"], "models_dirs": [self.models_dir] + ([annotator_models_dir()] if self.publish_shared else []),
               "trainer": (m.get("name") or "").strip() or me_name or "trainer", "model_name": (m.get("name") or "").strip(), "lib_dir": ANNOTATOR_APP,
               "params": {k: v for k, v in (m.get("params") or {}).items() if v is not None}}
        with open(os.path.join(run_dir, "job.json"), "w", encoding="utf-8") as f:
            json.dump(job, f, indent=2)
        if stop and stop():
            shutil.rmtree(run_dir, ignore_errors=True)
            raise Cancelled()
        tell("start")
        return Job.start(run_dir, spec["script"], python, cwd=self.cache_dir)


LIDAR_DEFAULTS = {"range_m": None, "share": 20, "stride_train": 1, "stride_val": 1, "seed": 0, "lr": 0.002, "epochs": 40, "batch": 8, "width": 320, "patience": 0, "weights": True, "support": True,
                  "head": "bins", "bins": 64, "softness": 10, "cores": 0, "calibration": "", "weight_decay": "soft", "slam": "off", "slam_cutoff": 0.75, "fixes": "on"}      # support: True = the network also says "insufficient LiDAR support" where it cannot tell (lidar_data.clean_support); weight_decay: "soft" (1e-4, as every run used before), "moderate" or "aggressive" (lidar_data.WEIGHT_DECAY); calibration: the file gimble_calibration.json to bring the depth images to ("" = as recorded); head: "bins" = a spread of chances over `bins` distance ranges (softness in per cent of the distance), "number" = one number per cell


class Job:
    """A training script running in the background, logging to <run>/log.txt."""

    def __init__(self, run_dir, proc, log_path):
        self.run_dir, self.proc, self.log_path = run_dir, proc, log_path
        self.pos = 0
        self.stopped = False

    @classmethod
    def start(cls, run_dir, script, python, cwd=None):
        log_path = os.path.join(run_dir, "log.txt")
        log = open(log_path, "wb")
        kw = {}
        if os.name == "nt":
            kw["creationflags"] = 0x08000000                       # CREATE_NO_WINDOW
        else:
            kw["start_new_session"] = True                          # so Stop can end the whole group (the data loader workers too)
        env = child_env(python, {"PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"})
        try:
            proc = subprocess.Popen([python, "-u", script, os.path.join(run_dir, "job.json")], stdout=log, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, cwd=cwd or run_dir, env=env, **kw)
        except OSError as e:                                        # (Windows does not say WHICH file it could not find or start)
            log.close()
            raise OSError(f"The training Python could not be started ({python}): {e.strerror or e}") from e
        log.close()
        return cls(run_dir, proc, log_path)

    def poll(self):
        """None while running, else the exit code."""
        return self.proc.poll()

    def read_log(self):
        """New text since the last call."""
        try:
            with open(self.log_path, "rb") as f:
                f.seek(self.pos)
                data = f.read()
        except OSError:
            return ""
        self.pos += len(data)
        return data.decode("utf-8", "replace")

    def stop(self):
        self.stopped = True
        if self.proc.poll() is not None:
            return
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], capture_output=True, timeout=20)
            else:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
        except (OSError, subprocess.SubprocessError):
            self.proc.kill()
        try:
            self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.kill()

    STOP_AFTER_FILE = "stop_after_run"                         # the network job looks for this between its runs

    def stop_after_run(self):
        """Asks a distance-network job to finish the run that is going, start no other, and make its model from the runs that finished."""
        try:
            with open(os.path.join(self.run_dir, self.STOP_AFTER_FILE), "w", encoding="utf-8") as f:
                f.write("stop")
        except OSError:
            self.stop()

    def result(self):
        try:
            with open(os.path.join(self.run_dir, "result.json"), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None
