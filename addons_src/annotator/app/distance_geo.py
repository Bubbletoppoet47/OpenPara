"""distance_geo.py - reads the Trainer's distance-only models ("geo" models, .opdm files) in the Annotator, with numpy alone.

A geo model looks at a box and its class, never at the picture: the box is moved into the letterboxed picture the model was trained on, six numbers are taken from it (the place of its
centre, its bottom edge, the log of its height, width and shape) with one 0/1 column per class, and the model answers a distance in metres (kept inside 0.2 - 60 m).

The Trainer writes these files (addons_src/trainer/dist_models.py).  This is the other end: the same arithmetic, written again here so the Annotator needs neither the Trainer add-on nor
PyTorch.  test_distance_geo.py saves a model of every kind with the Trainer's own code and checks that the answers here are the same numbers.

    model = distance_geo.load(path)                         # a gradient-boosting file asks for trust_pickle=True (it holds a pickle, which can run code when it is read)
    metres = model.predict_named(xyxy, W0, H0, ["person", "vehicle"])      # boxes in the pixels of the original picture; a class the model was not trained on gives nan

Kinds: pinhole (d = k / box height), loglinear, knn, gp (Gaussian process), mlp (a small network) and boosting (scikit-learn trees, the only one that needs more than numpy).
"""
import base64
import json
import pickle

import numpy as np

FORMAT = "opara-distance-model-v1"
EXT = ".opdm"
D_MIN, D_MAX = 0.2, 60.0
FEATURES = ("centre_x", "centre_y", "bottom_edge", "ln_height", "ln_width", "ln_shape")
FAMILIES = {}
KIND_TEXT = {"pinhole": "formula d = k / height", "loglinear": "log-linear regression", "knn": "k nearest neighbours", "boosting": "gradient boosting", "gp": "Gaussian process",
             "mlp": "neural network"}


class UntrustedModel(Exception):
    """A model file holds a pickle and the caller did not say it trusts the file."""


def register(cls):
    FAMILIES[cls.family] = cls
    return cls


# ------------------------------------------------------------------------------------------------------------------------------------ the box as numbers
def letterbox_params(W0, H0, S):
    """(scale, left, top) of a W0 x H0 picture letterboxed to S x S (scaled to fit, grey bars on the short side)."""
    r = S / max(H0, W0)
    nh, nw = max(1, round(H0 * r)), max(1, round(W0 * r))
    return r, (S - nw) // 2, (S - nh) // 2


def orig_to_letterbox(xyxy, W0, H0, S):
    """(N, 4) x1 y1 x2 y2 in the pixels of the original picture -> the same in the pixels of the letterboxed S x S picture."""
    b = np.asarray(xyxy, float).reshape(-1, 4)
    r, left, top = letterbox_params(W0, H0, S)
    out = b * r
    out[:, [0, 2]] += left
    out[:, [1, 3]] += top
    return out


def geometry(xyxy, S):
    """(N, 6) the six numbers of boxes (N, 4) in the pixels of a letterboxed S x S picture."""
    b = np.asarray(xyxy, float).reshape(-1, 4)
    x1, y1, x2, y2 = b[:, 0], b[:, 1], b[:, 2], b[:, 3]
    w, h = np.maximum(x2 - x1, 1.0), np.maximum(y2 - y1, 1.0)
    return np.stack([(x1 + x2) / 2 / S, (y1 + y2) / 2 / S, y2 / S, np.log(h / S), np.log(w / S), np.log(h / w)], 1)


def with_class(feat, cls, nc):
    """The six numbers plus one 0/1 column per class when there is more than one class."""
    if nc <= 1:
        return feat
    oh = np.zeros((len(feat), nc))
    oh[np.arange(len(feat)), np.clip(np.asarray(cls, int), 0, nc - 1)] = 1.0
    return np.concatenate([feat, oh], 1)


def _col(X, name):
    return X[:, FEATURES.index(name)]


def _class_of(X, nc):
    return np.argmax(X[:, 6:6 + nc], axis=1) if nc > 1 else np.zeros(len(X), int)


class Standardiser:
    def __init__(self, mean, std):
        self.mean, self.std = np.asarray(mean, float), np.asarray(std, float)

    def apply(self, X):
        return (np.asarray(X, float) - self.mean) / self.std

    @classmethod
    def from_json(cls, d):
        return cls(d["mean"], d["std"])


# ------------------------------------------------------------------------------------------------------------------------------------ the base
class GeoModel:
    family = ""
    pickled = False

    def __init__(self, header):
        self.header = header
        self.imgsz = int(header.get("imgsz", 640))
        self.nc = int(header.get("nc", 1))
        self.names = [str(n) for n in (header.get("names") or [])]
        self.scores = header.get("scores") or {}
        self.bands = header.get("error_bands") if isinstance(header.get("error_bands"), dict) else None      # the Trainer's error bands on its validation boxes (None in an older file)
        self.needs = list(header.get("needs") or [])
        self.info = header.get("info") or {}
        self.created = header.get("created")
        self.id = header.get("id") or ""
        self.path = None

    def load_params(self, p):
        raise NotImplementedError

    def predict_log(self, X):
        raise NotImplementedError

    def answer(self, X):
        """Metres for the rows X (the six numbers, and the class columns), kept inside 0.2 - 60 m."""
        return np.clip(np.exp(self.predict_log(np.asarray(X, float))), D_MIN, D_MAX)

    # -- boxes
    def predict_letterboxed(self, xyxy_lb, cls=None):
        """Metres for boxes (N, 4) in the pixels of the letterboxed imgsz x imgsz picture; cls = the model's class numbers (needed with more than one class)."""
        feat = geometry(xyxy_lb, self.imgsz)
        c = np.zeros(len(feat), int) if cls is None else np.asarray(cls, int)
        return self.answer(with_class(feat, c, self.nc))

    def predict_m_orig(self, xyxy, W0, H0, cls=None):
        """Metres for boxes (N, 4) in the pixels of the original W0 x H0 picture; cls = the model's class numbers."""
        return self.predict_letterboxed(orig_to_letterbox(xyxy, W0, H0, self.imgsz), cls)

    # -- classes by name
    def class_numbers(self, names):
        """For each class name of a detector or of the project: the number of that class in this model, or -1 when the model was not trained on it (the comparison ignores case and
        spaces at the ends).  A model of one class with no name in its file answers for every class."""
        have = {n.strip().lower(): i for i, n in enumerate(self.names)}
        out = []
        for n in names:
            if have:
                out.append(have.get(str(n).strip().lower(), -1))
            else:
                out.append(0 if self.nc <= 1 else -1)
        return out

    def predict_named(self, xyxy, W0, H0, class_names):
        """Metres for boxes in the pixels of the original picture whose classes are given by NAME (one name per box); nan for a box whose class the model does not know."""
        xyxy = np.asarray(xyxy, float).reshape(-1, 4)
        out = np.full(len(xyxy), np.nan)
        if not len(xyxy):
            return out
        nums = np.array(self.class_numbers(class_names), int)
        known = nums >= 0
        if known.any():
            out[known] = self.predict_m_orig(xyxy[known], W0, H0, nums[known])
        return out

    # -- what it is
    @property
    def kind_text(self):
        return KIND_TEXT.get(self.family, self.family)

    def band(self, name=None, level=0.9, fallback=None):
        """(relative error, where it comes from): how far off this model was on the validation boxes of the Trainer.  The relative error |predicted - labelled| / labelled that `level`
        of the boxes of the class `name` (matched like class_numbers) stayed inside ("class"), or of all the boxes ("all") for a class with too few of its own.  A level between two
        stored ones is read off linearly, one outside them gets the nearest.  An older file has no bands: `fallback` (a relative error the person typed, 0.25 for 25 %) comes back as
        "typed", or (None, None) when there is none."""
        levels = (self.bands or {}).get("levels") or []
        mine = None
        if name is not None:
            want = str(name).strip().lower()
            for k, e in ((self.bands or {}).get("classes") or {}).items():
                if str(k).strip().lower() == want:
                    mine = e
                    break
        need = int((self.bands or {}).get("min_boxes", 20))
        for source, e in (("class", mine), ("all", (self.bands or {}).get("all"))):
            if e and e.get("values") and len(e["values"]) == len(levels) and (source == "all" or int(e.get("n", 0)) >= need):
                return float(np.interp(float(level), levels, e["values"])), source
        return (float(fallback), "typed") if fallback is not None else (None, None)

    def describe(self):
        """One line: the kind, the classes it knows, and its median error on the Trainer's validation boxes when the file says so."""
        parts = [self.kind_text + (f" ({self.id})" if self.id else "")]
        if self.names:
            parts.append(", ".join(self.names))
        err = self.scores.get("dist_median_err")
        if isinstance(err, (int, float)):
            parts.append(f"median error {err * 100:.1f} %")
        b90, _src = self.band(None, 0.9)
        if b90 is not None:
            parts.append(f"90 % of its validation boxes within {b90 * 100:.0f} %")
        return "; ".join(parts)


def _header(d):
    return {k: d.get(k) for k in ("family", "id", "imgsz", "nc", "names", "seed", "config", "info", "needs", "pickled", "created", "scores", "trained", "error_bands")}


def from_dict(d, trust_pickle=False):
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise ValueError("This is not an OpenPara distance model file.")
    cls = FAMILIES.get(d.get("family"))
    if cls is None:
        raise ValueError(f"A distance model of the kind {d.get('family')!r} is not known to this version.")
    if cls.pickled and not trust_pickle:
        raise UntrustedModel("This model file holds a pickle of a scikit-learn model. A pickle can run code when it is read: open the file only if you trust where it came from.")
    m = cls(_header(d))
    m.load_params(d["params"])
    return m


def load(path, trust_pickle=False):
    with open(path, encoding="utf-8") as f:
        m = from_dict(json.load(f), trust_pickle)
    m.path = path
    return m


def read_header(path):
    """The first-glance facts of a model file without building the model: -> dict or None (not a distance model file).  Never reads a pickle."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        return None
    return _header(d)


def needs_trust(path):
    """True when the file holds a pickle (so it must not be opened unless the person trusts it)."""
    h = read_header(path)
    return bool(h and h.get("pickled"))


# ------------------------------------------------------------------------------------------------------------------------------------ the kinds
@register
class Pinhole(GeoModel):
    """d = k / h: h the height of the box in pixels of the letterboxed picture, k one number per class."""
    family = "pinhole"

    def load_params(self, p):
        self.k = [float(x) for x in p["k"]]

    def predict_log(self, X):
        h = self.imgsz * np.exp(_col(X, "ln_height"))
        k = np.asarray(self.k, float)[_class_of(X, self.nc)]
        return np.log(k / h)


@register
class LogLinear(GeoModel):
    """ln d = a + b ln h + c (bottom edge) [+ e ln w] [+ a shift per class]."""
    family = "loglinear"

    def load_params(self, p):
        self.coef, self.use_width = np.asarray(p["coef"], float), bool(p.get("use_width", False))

    def design(self, X):
        cols = [np.ones(len(X)), _col(X, "ln_height"), _col(X, "bottom_edge")]
        if self.use_width:
            cols.append(_col(X, "ln_width"))
        if self.nc > 1:
            cols += [X[:, 6 + c] for c in range(1, self.nc)]
        return np.stack(cols, 1)

    def predict_log(self, X):
        return self.design(X) @ self.coef


def _knn_predict(Xs_train, y, Xq, k, weights, chunk=512):
    out = np.empty(len(Xq))
    k = min(int(k), len(Xs_train))
    sq_train = (Xs_train ** 2).sum(1)
    for a in range(0, len(Xq), chunk):
        q = Xq[a:a + chunk]
        d2 = (q ** 2).sum(1)[:, None] + sq_train[None, :] - 2.0 * q @ Xs_train.T
        np.maximum(d2, 0, out=d2)
        idx = np.argpartition(d2, k - 1, axis=1)[:, :k] if k < d2.shape[1] else np.tile(np.arange(d2.shape[1]), (len(q), 1))
        nd = np.sqrt(np.take_along_axis(d2, idx, 1))
        if weights == "distance":
            w = 1.0 / np.maximum(nd, 1e-9)
            out[a:a + chunk] = (w * y[idx]).sum(1) / w.sum(1)
        else:
            out[a:a + chunk] = y[idx].mean(1)
    return out


@register
class KNN(GeoModel):
    """The mean of ln d of the k nearest training boxes (the rows are in the file)."""
    family = "knn"

    def load_params(self, p):
        self.k, self.weights, self.sd = int(p["k"]), p["weights"], Standardiser.from_json(p["standardiser"])
        self.Xs, self.y = np.asarray(p["X"], float), np.asarray(p["y"], float)

    def predict_log(self, X):
        return _knn_predict(self.Xs, self.y, self.sd.apply(X), self.k, self.weights)


@register
class Boosting(GeoModel):
    """scikit-learn gradient boosting.  The file holds a pickle: only opened when the caller trusts it, and only where scikit-learn is installed."""
    family = "boosting"
    pickled = True

    def load_params(self, p):
        self.sd, self.chosen = Standardiser.from_json(p["standardiser"]), p.get("chosen") or {}
        try:
            self.model = pickle.loads(base64.b64decode(p["pickle_b64"]))                 # (only reached when the caller trusts the file)
        except ImportError as e:
            raise ValueError(f"This model needs scikit-learn to be read ({e}). Install it with: pip install scikit-learn") from e

    def predict_log(self, X):
        return self.model.predict(self.sd.apply(X))


@register
class GaussianProcess(GeoModel):
    """Constant x RBF kernel (one length scale per input), answered with numpy from the rows and weights in the file."""
    family = "gp"

    def load_params(self, p):
        self.sd, self.c, self.ls = Standardiser.from_json(p["standardiser"]), float(p["constant"]), np.asarray(p["length_scales"], float)
        self.noise, self.y_mean, self.y_std = float(p["noise"]), float(p["y_mean"]), float(p["y_std"])
        self.Xs, self.alpha = np.asarray(p["X"], float), np.asarray(p["alpha"], float)

    def _cross(self, Xq):
        A, B = Xq / self.ls, self.Xs / self.ls
        d2 = (A ** 2).sum(1)[:, None] + (B ** 2).sum(1)[None, :] - 2.0 * A @ B.T
        return self.c * np.exp(-0.5 * np.maximum(d2, 0))

    def predict_log(self, X):
        Xq = self.sd.apply(X)
        out = np.empty(len(Xq))
        for a in range(0, len(Xq), 1024):
            out[a:a + 1024] = self._cross(Xq[a:a + 1024]) @ self.alpha
        return out * self.y_std + self.y_mean


def _sigmoid(a):
    return 1.0 / (1.0 + np.exp(-np.clip(a, -500.0, 500.0)))


def _act(name, a):
    if name == "sigmoid":
        return _sigmoid(a)
    if name == "tanh":
        return np.tanh(a)
    if name == "relu":
        return np.maximum(a, 0.0)
    if name == "silu":
        return a * _sigmoid(a)
    raise ValueError(f"Unknown activation {name!r} in this model file.")


@register
class Network(GeoModel):
    """A small fully connected network (the Trainer's np_net), run with numpy.  Its target is metres / 20, or the standardised ln d."""
    family = "mlp"

    def load_params(self, p):
        self.sd = Standardiser.from_json(p["standardiser"])
        t = p["target"]
        self.t_kind, self.t_mean, self.t_std = t["kind"], float(t["mean"]), float(t["std"]) if t.get("std") else 1.0
        n = p["net"]
        self.activation, self.batch_norm, self.bn_eps = n["activation"], bool(n.get("batch_norm", False)), float(n.get("bn_eps", 1e-5))
        self.W, self.b = [np.asarray(w, float) for w in n["W"]], [np.asarray(b, float) for b in n["b"]]
        if self.batch_norm:
            self.gamma, self.beta = [np.asarray(x, float) for x in n["gamma"]], [np.asarray(x, float) for x in n["beta"]]
            self.run_mean, self.run_var = [np.asarray(x, float) for x in n["run_mean"]], [np.asarray(x, float) for x in n["run_var"]]

    def _forward(self, X):
        z = np.asarray(X, float)
        for l in range(len(self.W) - 1):
            a = z @ self.W[l].T + self.b[l]
            if self.batch_norm:
                a = self.gamma[l] * ((a - self.run_mean[l]) / np.sqrt(self.run_var[l] + self.bn_eps)) + self.beta[l]
            z = _act(self.activation, a)
        return (z @ self.W[-1].T + self.b[-1])[:, 0]

    def answer(self, X):
        y = self._forward(self.sd.apply(np.asarray(X, float)))
        if self.t_kind == "d20":
            return np.clip(y * 20.0, D_MIN, D_MAX)
        return np.clip(np.exp(np.clip(y * self.t_std + self.t_mean, -20, 20)), D_MIN, D_MAX)

    def predict_log(self, X):
        return np.log(self.answer(X))
