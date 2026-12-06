"""lidar_calib.py - the calibration of the Gimble (its lens and where its LiDAR sits) and how the LiDAR network's depth images are brought to one calibration (numpy only: no OpenCV, no Qt).

A Gimble recording holds, for every picture, a depth image: the LiDAR dots drawn onto the pixels of the picture.  Where a dot lands depends on two things the Gimble knew when it
recorded: the LENS (how the camera bends the view: a pixel <-> a direction) and the ALIGNMENT (where the LiDAR sits in front of the camera: a rotation R and a shift t, p_camera = R p_lidar + t).
If either was wrong (the first lens model was right only near the middle of the picture), the dots land on the wrong pixels, and the corners of the picture got no dots at all.

The Gimble's calibration programs now write gimble_calibration.json: the lens and the alignment together ("gimble-calibration-1").  This file is what the Trainer takes.  When a LiDAR run
starts, the depth images of the recordings that were made with another calibration are DONE AGAIN with the file's, and only in the run's own frozen copy:

    - the annotations, the pictures and the project are never touched (the run gets new depth files; a recording with the same calibration is linked as before)
    - from the raw LiDAR points when the recording kept them (Route 1: exact, and the corners of the picture get their dots), checked against the recording's own depth image first
    - else from the depth image alone (Route 2): every dot is lifted back to 3D with the lens and the alignment the recording was made with, and drawn again with the file's.  Dots that the
      old lens could not place (the corners) cannot come back, a dot hidden behind a nearer one in the same pixel stays hidden, and a dot moves by up to half a pixel from rounding.

What is here:
    load_file(path)                  the calibration of a file (ValueError with a plain sentence when it cannot be used)
    from_meta(meta)                  the calibration a recording's depth images were made with: its "calibration" block, else the older numbers of its meta.json
    judge(src, dst, size)            "same" | "fix" | "cannot" (and why) for a recording
    plan_sessions(...)               that, for every recording a run uses
    correct_depth / depth_from_points  Route 2 / Route 1
    plan_text / result_text          the sentences for the window and the log
"""
import collections
import hashlib
import json
import math
import os
import threading

import numpy as np

FORMAT = "gimble-calibration-1"
MAX_THETA_DEG = 88.0                     # nothing at or beyond this angle off the axis is used (the depth is the z distance along the axis)
ZMIN = 0.02                              # the nearest a dot is kept (m): the Gimble's own limit
ASPECT_TOL = 0.01                        # the picture and the lens numbers must have the same shape, to this much
FOCAL_TOL = 0.30                         # a lens whose focal length is this far from the recording's own is not the same camera
SAME_PX = 0.1                            # two lenses are the same when no ray lands more than this far apart (pixels)
SAME_ANGLE_DEG = 0.02                    # and two alignments when they turn less than this and shift less than SAME_SHIFT_M
SAME_SHIFT_M = 0.0005
VERIFY_SHARE = 0.9                       # the raw points are used only when they reproduce at least this share of the recording's own dots
GRID_MAX_PIXELS = 6_000_000              # a picture with more pixels than this is lifted dot by dot (the table of its rays would be too big)
GRID_KEEP = 3


# ---------------------------------------------------------------- the lenses (the same maths as the Gimble's gimble_lens.py)
def _k3(K):
    K = np.asarray(K, float).reshape(3, 3).copy()
    if not np.all(np.isfinite(K)) or K[0, 0] <= 0 or K[1, 1] <= 0:
        raise ValueError("the camera matrix is not usable (a focal length is zero or negative)")
    if abs(K[0, 1]) > 1e-3 * K[0, 0]:
        raise ValueError("a camera matrix with skew is not supported")
    return K


def _theta_d(theta, D):
    t2 = theta * theta
    return theta * (1.0 + t2 * (D[0] + t2 * (D[1] + t2 * (D[2] + t2 * D[3]))))


def _dtheta_d(theta, D):
    t2 = theta * theta
    return 1.0 + t2 * (3 * D[0] + t2 * (5 * D[1] + t2 * (7 * D[2] + t2 * 9 * D[3])))


class Fisheye:
    """Kannala-Brandt (OpenCV's cv2.fisheye, no skew): the angle off the axis theta is bent to theta_d = theta (1 + k1 theta^2 + k2 theta^4 + k3 theta^6 + k4 theta^8)
    and the pixel is the centre + focal * theta_d * the direction in the picture."""
    model = "fisheye"

    def __init__(self, K, D, size, valid_theta_deg=None):
        self.K = _k3(K)
        D = np.asarray(D, float).reshape(-1)[:4]
        self.D = np.concatenate([D, np.zeros(4 - len(D))])
        self.size = (int(size[0]), int(size[1]))
        th = np.linspace(0.0, math.radians(150.0), 3001)
        bad = np.nonzero(_dtheta_d(th, self.D) <= 1e-3)[0]
        self.theta_mono = float(th[bad[0]]) if len(bad) else float(th[-1])
        limit = math.radians(MAX_THETA_DEG)
        if valid_theta_deg:
            limit = min(limit, math.radians(float(valid_theta_deg)))
        self.theta_max = min(limit, self.theta_mono)

    def scaled_to(self, w, h):
        if (int(w), int(h)) == self.size:
            return self
        K = self.K.copy()
        K[0, :] *= w / self.size[0]
        K[1, :] *= h / self.size[1]
        return Fisheye(K, self.D, (w, h), math.degrees(self.theta_max))

    def project(self, pts):
        """(N,3) points in the camera frame -> (pixels (N,2), ok (N,)): ok when in front of the camera and inside the angle the lens is good for."""
        pts = np.asarray(pts, float).reshape(-1, 3)
        x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
        r = np.hypot(x, y)
        theta = np.arctan2(r, z)
        ok = (theta <= self.theta_max) & (z > 0)
        td = _theta_d(np.minimum(theta, self.theta_mono), self.D)
        with np.errstate(divide="ignore", invalid="ignore"):
            s = np.where(r > 1e-12, td / np.where(r > 1e-12, r, 1.0), 1.0 / np.maximum(z, 1e-12))
        K = self.K
        return np.column_stack([K[0, 0] * x * s + K[0, 2], K[1, 1] * y * s + K[1, 2]]), ok

    def unproject(self, uv):
        """(N,2) pixels -> (unit rays (N,3), ok (N,))."""
        uv = np.asarray(uv, float).reshape(-1, 2)
        K = self.K
        xn, yn = (uv[:, 0] - K[0, 2]) / K[0, 0], (uv[:, 1] - K[1, 2]) / K[1, 1]
        rd = np.hypot(xn, yn)
        theta = rd.copy()
        for _ in range(30):
            f = _theta_d(theta, self.D) - rd
            theta = np.clip(theta - f / np.maximum(_dtheta_d(theta, self.D), 1e-3), 0.0, self.theta_mono)
        ok = (np.abs(_theta_d(theta, self.D) - rd) < 1e-9) & (theta <= self.theta_max)
        with np.errstate(divide="ignore", invalid="ignore"):
            k = np.where(rd > 1e-12, np.sin(theta) / np.where(rd > 1e-12, rd, 1.0), 1.0)
        return np.column_stack([xn * k, yn * k, np.cos(theta)]), ok

    def to_json(self):
        return {"model": "fisheye", "image_size": list(self.size), "camera_matrix": self.K.tolist(), "distortion_coefficients": self.D.tolist(),
                "valid_theta_deg": round(math.degrees(self.theta_max), 3)}


class Radtan:
    """The first model: a pinhole camera plus OpenCV's radial and tangential coefficients (k1 k2 p1 p2 [k3 [k4 k5 k6]]), with the cut the Gimble used (nothing is placed at or beyond a ray
    whose x^2 + y^2 reaches 4 z^2: about 63 degrees off the axis)."""
    model = "radtan"

    def __init__(self, K, dist, size, cut=True):
        self.K = _k3(K)
        D = np.asarray(dist, float).reshape(-1)
        if len(D) > 8:
            raise ValueError(f"a lens with {len(D)} distortion numbers is not supported (up to 8)")
        self.D = np.concatenate([D, np.zeros(8 - len(D))])
        self.size = (int(size[0]), int(size[1]))
        self.cut = bool(cut)

    def scaled_to(self, w, h):
        if (int(w), int(h)) == self.size:
            return self
        K = self.K.copy()
        K[0, :] *= w / self.size[0]
        K[1, :] *= h / self.size[1]
        return Radtan(K, self.D, (w, h), self.cut)

    def _distort(self, xp, yp):
        k1, k2, p1, p2, k3, k4, k5, k6 = self.D
        r2 = xp * xp + yp * yp
        with np.errstate(all="ignore"):
            radial = (1.0 + r2 * (k1 + r2 * (k2 + r2 * k3))) / (1.0 + r2 * (k4 + r2 * (k5 + r2 * k6)))
            return xp * radial + 2 * p1 * xp * yp + p2 * (r2 + 2 * xp * xp), yp * radial + p1 * (r2 + 2 * yp * yp) + 2 * p2 * xp * yp

    def project(self, pts):
        pts = np.asarray(pts, float).reshape(-1, 3)
        x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
        ok = z > 1e-9
        if self.cut:
            ok &= (x * x + y * y) < 4.0 * z * z
        with np.errstate(all="ignore"):
            zz = np.where(ok, z, 1.0)
            xd, yd = self._distort(x / zz, y / zz)
        K = self.K
        uv = np.column_stack([K[0, 0] * xd + K[0, 2], K[1, 1] * yd + K[1, 2]])
        ok &= np.all(np.isfinite(uv), axis=1)
        return np.where(ok[:, None], uv, -1e9), ok

    def unproject(self, uv, tol_px=0.25):
        """Pixels -> unit rays by undoing the distortion (a fixed-point loop).  ok is False for a pixel that does not turn back into itself: beyond the point where the old curve turns round,
        nothing real ever landed there."""
        uv = np.asarray(uv, float).reshape(-1, 2)
        if not len(uv):
            return np.empty((0, 3)), np.empty(0, bool)
        K = self.K
        x0, y0 = (uv[:, 0] - K[0, 2]) / K[0, 0], (uv[:, 1] - K[1, 2]) / K[1, 1]
        k1, k2, p1, p2, k3, k4, k5, k6 = self.D
        x, y = x0.copy(), y0.copy()
        with np.errstate(all="ignore"):
            for _ in range(60):
                r2 = x * x + y * y
                radial = (1.0 + r2 * (k1 + r2 * (k2 + r2 * k3))) / (1.0 + r2 * (k4 + r2 * (k5 + r2 * k6)))
                dx = 2 * p1 * x * y + p2 * (r2 + 2 * x * x)
                dy = p1 * (r2 + 2 * y * y) + 2 * p2 * x * y
                x, y = (x0 - dx) / radial, (y0 - dy) / radial
        rays = np.column_stack([x, y, np.ones(len(x))])
        rays /= np.linalg.norm(rays, axis=1, keepdims=True)
        back, ok = self.project(rays)
        with np.errstate(invalid="ignore"):
            ok &= np.nan_to_num(np.hypot(back[:, 0] - uv[:, 0], back[:, 1] - uv[:, 1]), nan=1e9) < tol_px
        return rays, ok

    def to_json(self):
        return {"model": "radtan", "image_size": list(self.size), "camera_matrix": self.K.tolist(), "distortion_coefficients": self.D.tolist(), "cut": self.cut}


def lens_from_json(d):
    """A lens from the "lens" part of a calibration: {"model", "resolution": {"width", "height"} or "image_size", "camera_matrix", "distortion_coefficients", "valid_theta_deg"}."""
    try:
        res = d.get("resolution")
        size = (res["width"], res["height"]) if isinstance(res, dict) else d["image_size"]
        size = (int(size[0]), int(size[1]))
        K = d["camera_matrix"]
        D = d.get("distortion_coefficients", d.get("distortion"))
        if D is None:
            raise KeyError("distortion_coefficients")
        model = d.get("model", "radtan")
    except (KeyError, TypeError, IndexError, ValueError) as e:
        raise ValueError(f"the lens part is incomplete ({e})") from None
    if size[0] < 16 or size[1] < 16:
        raise ValueError("the lens says a picture size that is too small")
    if model == "fisheye":
        return Fisheye(K, D, size, d.get("valid_theta_deg"))
    if model == "radtan":
        return Radtan(K, D, size, cut=bool(d.get("cut", True)))
    raise ValueError(f"a lens model called '{model}' is not known here (fisheye and radtan are)")


def lens_id(lens):
    s = json.dumps([lens.model, list(lens.size), np.round(lens.K, 2).tolist(), np.round(lens.D, 6).tolist()])
    return hashlib.sha1(s.encode()).hexdigest()[:10]


def calibration_id(lens, R, t):
    """The same short name the Gimble's programs give a calibration (a hash of the lens and the alignment, rounded)."""
    s = json.dumps([lens_id(lens), np.round(np.asarray(R, float), 5).tolist(), np.round(np.asarray(t, float), 4).tolist()])
    return hashlib.sha1(s.encode()).hexdigest()[:12]


def _sample_rays(lens, n=21):
    top = min(getattr(lens, "theta_max", math.radians(60.0)), math.radians(75.0)) if lens.model == "fisheye" else math.atan(2.0) * 0.98
    th = np.linspace(0.0, top, n)
    ph = np.linspace(0, 2 * math.pi, 24, endpoint=False)
    T, P = np.meshgrid(th, ph)
    T, P = T.ravel(), P.ravel()
    return np.column_stack([np.sin(T) * np.cos(P), np.sin(T) * np.sin(P), np.cos(T)])


def same_lens(a, b, size, tol_px=SAME_PX):
    """True when a and b, as pictures of this size, put the same rays on the same pixels (within tol_px) - whatever their numbers look like."""
    if a.model != b.model:
        return False
    a, b = a.scaled_to(*size), b.scaled_to(*size)
    rays = _sample_rays(a)
    ua, oka = a.project(rays)
    ub, okb = b.project(rays)
    if (oka != okb).any():
        return False
    both = oka & okb
    return bool(not both.any() or float(np.max(np.hypot(*(ua[both] - ub[both]).T))) <= tol_px)


# ---------------------------------------------------------------- a calibration
class Calibration:
    """A lens and an alignment: p_camera = R p_lidar + t (metres), the depth is the z of p_camera, the pixel is lens.project(p_camera)."""

    def __init__(self, lens, R, t, ident=None, note="", name=""):
        R = np.asarray(R, float).reshape(3, 3)
        t = np.asarray(t, float).reshape(3)
        if not (np.all(np.isfinite(R)) and np.all(np.isfinite(t))):
            raise ValueError("the alignment holds numbers that are not numbers")
        if np.abs(R @ R.T - np.eye(3)).max() > 1e-3 or abs(np.linalg.det(R) - 1.0) > 1e-3:
            raise ValueError("the LiDAR rotation is not a rotation (its rows are not at right angles, or it mirrors)")
        if float(np.linalg.norm(t)) > 5.0:
            raise ValueError("the LiDAR is said to sit more than 5 m from the camera: the shift must be in metres")
        self.lens, self.R, self.t = lens, R, t
        self.id = str(ident) if ident else calibration_id(lens, R, t)
        self.note, self.name = str(note or ""), str(name or "")

    def public(self):
        """What is kept about it in a run (small, plain)."""
        return {"id": self.id, "model": self.lens.model, "image_size": list(self.lens.size), "note": self.note, "name": self.name, "camera_matrix": self.lens.K.tolist()}


def parse(d, name=""):
    """A Calibration from a calibration block / gimble_calibration.json (a dict).  ValueError with a sentence when it is not one."""
    if not isinstance(d, dict):
        raise ValueError("this is not a calibration file")
    block = d.get("calibration") if isinstance(d.get("calibration"), dict) else d
    if not isinstance(block.get("lens"), dict) or "R_camera_from_lidar" not in block or "t_camera_from_lidar_m" not in block:
        raise ValueError("this is not a Gimble calibration: it needs a lens and the LiDAR's rotation and shift (the Gimble's settings folder has gimble_calibration.json)")
    lens = lens_from_json(block["lens"])
    try:
        return Calibration(lens, block["R_camera_from_lidar"], block["t_camera_from_lidar_m"], block.get("id"), block.get("note", ""), name)
    except (TypeError, ValueError) as e:
        raise ValueError(str(e) if isinstance(e, ValueError) else "the alignment could not be read") from None


_FILES = {}


def load_file(path):
    """The Calibration of gimble_calibration.json, raising ValueError with a sentence a person can act on.  Read again only when the file changed."""
    path = os.fspath(path)
    try:
        st = os.stat(path)
    except OSError:
        raise ValueError(f"The calibration file is not there: {path}") from None
    key = (path, st.st_mtime_ns, st.st_size)
    hit = _FILES.get(path)
    if hit and hit[0] == key:
        return hit[1]
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        raise ValueError(f"{os.path.basename(path)} cannot be read as a calibration file (it is not a text file of the Gimble's kind)") from None
    if isinstance(d, dict) and d.get("format") not in (None, FORMAT) and "lens" in d:
        raise ValueError(f"{os.path.basename(path)} is a calibration of another version ('{d.get('format')}'); this Trainer reads '{FORMAT}'")
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise ValueError(f"{os.path.basename(path)} is not a Gimble calibration file (it should say \"{FORMAT}\"): choose gimble_calibration.json from the Gimble's settings folder")
    cal = parse(d, name=os.path.basename(path))
    _FILES[path] = (key, cal)
    return cal


def from_meta(meta):
    """-> (Calibration, None) the depth images of a recording were made with, or (None, why) when its meta.json does not say enough.
    A recording from the new Gimble carries a "calibration" block; an older one has camera_matrix + distortion (a radtan lens) and R_camera_from_lidar + t_camera_from_lidar_m."""
    if not isinstance(meta, dict):
        return None, "its meta.json cannot be read"
    cal = meta.get("calibration")
    if isinstance(cal, dict) and isinstance(cal.get("lens"), dict):
        try:
            lj = dict(cal["lens"])
            if "resolution" not in lj and "image_size" not in lj:
                lj["image_size"] = meta.get("image_size")
            return Calibration(lens_from_json(lj), cal["R_camera_from_lidar"], cal["t_camera_from_lidar_m"], cal.get("id"), cal.get("note", "")), None
        except (KeyError, TypeError, ValueError) as e:
            return None, f"its calibration block is not usable ({e})"
    need = ("camera_matrix", "distortion", "image_size", "R_camera_from_lidar", "t_camera_from_lidar_m")
    miss = [k for k in need if k not in meta]
    if miss:
        return None, "its meta.json does not say " + ", ".join(miss)
    try:
        return Calibration(Radtan(meta["camera_matrix"], meta["distortion"], meta["image_size"]), meta["R_camera_from_lidar"], meta["t_camera_from_lidar_m"]), None
    except (TypeError, ValueError) as e:
        return None, f"its camera numbers are not usable ({e})"


def read_meta(data, session):
    """The meta.json of a recording of the project `data`, {} when there is none."""
    p = os.path.join(getattr(data, "sessions_dir", "") or "", str(session), "meta.json")
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def same_alignment(a, b):
    ang = math.degrees(math.acos(max(-1.0, min(1.0, (float(np.trace(a.R.T @ b.R)) - 1.0) / 2.0))))
    return ang <= SAME_ANGLE_DEG and float(np.linalg.norm(a.t - b.t)) <= SAME_SHIFT_M


def judge(src, dst, size):
    """-> (action, why) for a recording whose pictures are `size` = (width, height) (as the camera made them, not turned): "same" (made with the same calibration: nothing to do), "fix"
    (its depth images can be done again) or "cannot" (why: the recording and the calibration do not describe the same kind of picture)."""
    if src is None:
        return "cannot", "the recording does not say which calibration its depth images were made with"
    w, h = int(size[0]), int(size[1])
    for who, cal in (("the recording's camera numbers are", src), ("the calibration file is", dst)):
        sw, sh = cal.lens.size
        if abs((sw / sh) / (w / h) - 1.0) > ASPECT_TOL:
            return "cannot", f"its pictures are {w}x{h} but {who} for {sw}x{sh} (another shape)"
    fs, fd = src.lens.scaled_to(w, h).K[0, 0], dst.lens.scaled_to(w, h).K[0, 0]
    if abs(fd / fs - 1.0) > FOCAL_TOL:
        return "cannot", f"the calibration's lens looks quite different from the one the recording was made with (focal length {fd:.0f} against {fs:.0f} pixels): another camera?"
    if same_lens(src.lens, dst.lens, (w, h)) and same_alignment(src, dst):
        return "same", ""
    return "fix", ""


# ---------------------------------------------------------------- a run's plan
def plan_sessions(data, frames, assign, dst, sides=("train", "val"), lidar_path=None):
    """What a run does with every recording it uses: {recording: {"action": "same" | "fix" | "cannot" | "none", "why", "frames": n, "size": [w, h], "source": Calibration or None,
    "range": [lo, hi] or None, "source_id", "points": whether its first picture has raw points}}.  "none" is for a run with no calibration chosen (dst None).
    lidar_path(frame id) gives the file the raw points of a picture would be in."""
    out = {}
    for f in frames:
        if assign.get(f.id) not in sides:
            continue
        s = out.get(f.session)
        if s is None:
            w, h = (f.height, f.width) if f.turns % 2 else (f.width, f.height)
            out[f.session] = {"action": "none", "why": "", "frames": 0, "size": [w, h], "source": None, "range": None, "source_id": None,
                              "points": bool(lidar_path and os.path.isfile(lidar_path(f.id)))}
            s = out[f.session]
        s["frames"] += 1
    if dst is None:
        return out
    for name, s in out.items():
        meta = read_meta(data, name)
        src, why = from_meta(meta)
        s["source"] = src
        s["source_id"] = src.id if src else None
        rng = meta.get("depth_range_m")
        try:
            s["range"] = [float(rng[0]), float(rng[1])] if rng and len(rng) == 2 else None
        except (TypeError, ValueError):
            s["range"] = None
        s["action"], s["why"] = judge(src, dst, s["size"]) if src is not None else ("cannot", why)
    return out


def make_plan(data, frames, assign, params, lidar_path=None):
    """The calibration part of a LiDAR run's plan, from params["calibration"] (a path, or empty for none): None when none is chosen, else {"path", "target": Calibration or None,
    "error": sentence or None, "sessions": plan_sessions(...)}."""
    path = (params or {}).get("calibration")
    if not path:
        return None
    try:
        dst = load_file(path)
    except ValueError as e:
        return {"path": path, "target": None, "error": str(e), "sessions": {}}
    return {"path": path, "target": dst, "error": None, "sessions": plan_sessions(data, frames, assign, dst, lidar_path=lidar_path)}


def camera_hint(plan):
    """What lidar_data.camera_of needs to know about a plan (plain data): the chosen lens and what happens to each recording."""
    if not plan or not plan.get("target"):
        return None
    t = plan["target"]
    return {"id": t.id, "name": t.name, "model": t.lens.model, "size": list(t.lens.size), "K": t.lens.K.tolist(),
            "sessions": {n: {"action": s["action"], "why": s["why"]} for n, s in plan["sessions"].items()}}


def count_actions(plan):
    """{"same": n, "fix": n, "cannot": n} recordings, and the same for pictures (under "frames")."""
    out = {"same": 0, "fix": 0, "cannot": 0, "frames": {"same": 0, "fix": 0, "cannot": 0}}
    for s in (plan or {}).get("sessions", {}).values():
        if s["action"] in out["frames"]:
            out[s["action"]] += 1
            out["frames"][s["action"]] += s["frames"]
    return out


def plan_text(plan):
    """Lines for the window (before a run): what the chosen calibration will do."""
    if not plan:
        return []
    if plan.get("error"):
        return ["Calibration: " + plan["error"]]
    t = plan["target"]
    c = count_actions(plan)
    head = f"Calibration {t.name or 'file'}: {t.lens.model} lens, {t.lens.size[0]}x{t.lens.size[1]}, id {t.id}."
    bits = []
    if c["fix"]:
        bits.append(f"the depth images of {c['frames']['fix']:,} pictures in {c['fix']} recording{'s' if c['fix'] != 1 else ''} will be done again with it")
    if c["same"]:
        bits.append(f"{c['same']} recording{'s were' if c['same'] != 1 else ' was'} made with it already ({c['frames']['same']:,} pictures, left as they are)")
    said = "; ".join(bits)
    lines = [head + (" " + said[0].upper() + said[1:] + "." if bits else "")]
    bare = sorted(n for n, s in plan["sessions"].items() if s["action"] == "fix" and not s["points"])
    if bare:
        lines.append(f"{len(bare)} of them did not keep the raw LiDAR points: their depth images are done again from the depth image alone, and a dot that the first lens drew on the wrong pixel stays wrong. "
                     "Recordings with their raw points are done exactly, corners included.")
    for name, s in sorted(plan["sessions"].items()):
        if s["action"] == "cannot":
            lines.append(f"Warning: recording {name} is used as it is, not corrected: {s['why']}.")
    return lines


# ---------------------------------------------------------------- doing a depth image again
_LOCK = threading.Lock()
_GRIDS = collections.OrderedDict()
_FOLDS = collections.OrderedDict()


def _key(lens, w, h):
    return (json.dumps(lens.to_json(), sort_keys=True), int(w), int(h))


def _grow(mask, n):
    """The mask with every set pixel grown by n pixels each way."""
    for _ in range(n):
        g = mask.copy()
        g[1:] |= mask[:-1]
        g[:-1] |= mask[1:]
        g[:, 1:] |= mask[:, :-1]
        g[:, :-1] |= mask[:, 1:]
        mask = g
    return mask


def fold_mask(lens, w, h):
    """(h, w) bool: the pixels that TWO different rays of the first lens model land on.  That model's curve turns round (past about 56 degrees off the axis its pixel radius falls again), so
    a ray beyond the turning point is drawn back over the picture, on top of the pixels of rays on the way out.  Nothing in a depth image says which of the two made a dot there, so a dot on
    such a pixel may have been put in the wrong place by the first lens, and doing the image again cannot know; the raw points can (Route 1).  Found by drawing a fine fan of rays: the ones
    past the fold turn the picture inside out (the sign of the Jacobian flips), and the pixels they land on are the shared ones.  The fisheye lens never folds (it stops where its curve
    would), so it has none."""
    if lens.model != "radtan":
        return np.zeros((h, w), bool)
    key = _key(lens, w, h)
    with _LOCK:
        hit = _FOLDS.get(key)
        if hit is not None:
            return hit
    ext = 2.05 if lens.cut else 3.0
    n = 1201
    xs = np.linspace(-ext, ext, n)
    X, Y = np.meshgrid(xs, xs)
    xd, yd = lens._distort(X, Y)
    U, V = lens.K[0, 0] * xd + lens.K[0, 2], lens.K[1, 1] * yd + lens.K[1, 2]
    with np.errstate(all="ignore"):
        dUdx, dUdy = np.gradient(U, xs, axis=1), np.gradient(U, xs, axis=0)
        dVdx, dVdy = np.gradient(V, xs, axis=1), np.gradient(V, xs, axis=0)
        det = dUdx * dVdy - dUdy * dVdx
        inside = (X * X + Y * Y < 4.0) if lens.cut else np.ones_like(X, bool)
        folded = inside & (det < 0) & np.isfinite(U) & np.isfinite(V)
    ui, vi = np.round(U[folded]).astype(np.int64), np.round(V[folded]).astype(np.int64)
    keep = (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
    mask = np.zeros((h, w), bool)
    mask[vi[keep], ui[keep]] = True
    mask = _grow(mask, 3)                                    # the fan's steps are a few pixels apart
    with _LOCK:
        _FOLDS[key] = mask
        while len(_FOLDS) > GRID_KEEP:
            _FOLDS.popitem(last=False)
    return mask


def _rays_grid(lens, w, h):
    """(unit rays (h, w, 3) float32, ok (h, w)) of every pixel of a w x h picture through lens (ok: the pixel has a ray), kept for the next picture of the same lens (a recording's pictures
    all share one)."""
    key = _key(lens, w, h)
    with _LOCK:
        hit = _GRIDS.get(key)
        if hit is not None:
            _GRIDS.move_to_end(key)
            return hit
    rays = np.empty((h, w, 3), np.float32)
    ok = np.empty((h, w), bool)
    cols = np.arange(w, dtype=float)
    step = max(1, 250_000 // w)
    for y0 in range(0, h, step):
        rows = np.arange(y0, min(h, y0 + step), dtype=float)
        uu, vv = np.meshgrid(cols, rows)
        r, o = lens.unproject(np.column_stack([uu.ravel(), vv.ravel()]))
        rays[y0:y0 + len(rows)] = r.reshape(len(rows), w, 3)
        ok[y0:y0 + len(rows)] = o.reshape(len(rows), w)
    with _LOCK:
        _GRIDS[key] = (rays, ok)
        while len(_GRIDS) > GRID_KEEP:
            _GRIDS.popitem(last=False)
    return rays, ok


def _rays_at(lens, w, h, v, u):
    if w * h <= GRID_MAX_PIXELS:
        rays, ok = _rays_grid(lens, w, h)
        return rays[v, u].astype(float), ok[v, u]
    return lens.unproject(np.column_stack([u, v]).astype(float))


def _draw(p_cam, lens, w, h, zmin=ZMIN, zrange=None):
    """Camera-frame points -> uint16 mm depth image (nearest return per pixel wins, the way the Gimble draws it) and the counts: [off the lens or out of the picture, merged in a pixel]."""
    out = np.zeros((h, w), np.uint16)
    if not len(p_cam):
        return out, 0, 0
    uv, ok = lens.project(p_cam)
    z = p_cam[:, 2]
    ok = ok & (z > zmin) & (uv[:, 0] >= 0) & (uv[:, 0] < w) & (uv[:, 1] >= 0) & (uv[:, 1] < h)
    if zrange is not None:
        ok &= (z >= zrange[0]) & (z <= zrange[1])
    lost = int((~ok).sum())
    if not ok.any():
        return out, lost, 0
    ui = np.clip(np.round(uv[ok, 0]).astype(np.int64), 0, w - 1)
    vi = np.clip(np.round(uv[ok, 1]).astype(np.int64), 0, h - 1)
    zk = z[ok]
    key = vi * w + ui
    order = np.lexsort((zk, key))                     # by pixel, then nearest first
    ks = key[order]
    first = np.concatenate([[True], ks[1:] != ks[:-1]])
    pick = order[first]
    out[vi[pick], ui[pick]] = np.clip(np.round(zk[pick] * 1000.0), 1, 65535).astype(np.uint16)
    return out, lost, int(len(zk) - len(pick))


def _turn_back(depth, turns):
    return np.ascontiguousarray(np.rot90(depth, k=-(int(turns) % 4))) if int(turns) % 4 else depth


def correct_depth(depth_mm, src, dst, turns=0, zmin=ZMIN):
    """Route 2: the depth image of a picture done again from itself.  `turns` = the quarter turns clockwise the Annotator gave the picture (the depth image was turned with it).
    Every dot is lifted to 3D with the recording's own lens (src.lens) and alignment, moved to the LiDAR frame and drawn with dst's.  -> (depth image, counts)
    counts: dots_in, dots_out, off_lens (dots the old lens has no direction for), ambiguous (dots on pixels the first lens model gives two directions: they may be wrong, and stay so), off_picture (they land outside the new picture or beyond its lens), merged (two in one pixel: the nearer stays)."""
    d = np.rot90(np.asarray(depth_mm), k=int(turns) % 4)           # back to the way the camera made it
    h, w = d.shape
    for who, cal in (("recording's", src), ("calibration's", dst)):
        sw, sh = cal.lens.size
        if abs((sw / sh) / (w / h) - 1.0) > ASPECT_TOL:
            raise ValueError(f"the picture is {w}x{h}, not the shape of the {who} lens ({sw}x{sh})")
    sl, dl = src.lens.scaled_to(w, h), dst.lens.scaled_to(w, h)
    v, u = np.nonzero(d)
    counts = {"dots_in": int(len(v)), "dots_out": 0, "off_lens": 0, "off_picture": 0, "merged": 0, "ambiguous": 0, "route": 2}
    if not len(v):
        return _turn_back(np.zeros((h, w), np.uint16), turns), counts
    counts["ambiguous"] = int(fold_mask(sl, w, h)[v, u].sum())     # dots where the first lens put two directions on one pixel (told, not left out)
    z = d[v, u].astype(float) / 1000.0
    rays, ok = _rays_at(sl, w, h, v, u)
    ok = ok & (rays[:, 2] > 1e-3)
    counts["off_lens"] = int((~ok).sum())
    rays, z = rays[ok], z[ok]
    p_cam = rays * (z / rays[:, 2])[:, None]                         # the depth is the z along the axis
    p_lidar = (p_cam - src.t) @ src.R                                # p_cam = R p_lidar + t
    p_new = p_lidar @ dst.R.T + dst.t
    out, lost, merged = _draw(p_new, dl, w, h, zmin)
    counts["off_picture"], counts["merged"] = lost, merged
    counts["dots_out"] = int((out > 0).sum())
    return _turn_back(out, turns), counts


def depth_from_points(points, cal, size, zrange=None, turns=0, zmin=ZMIN):
    """Route 1: the depth image from the raw LiDAR points ((N, >=3), the LiDAR frame, metres) with calibration `cal`, drawn the way the Gimble draws it.  `size` = (width, height) as the camera
    made the picture; `zrange` = (lo, hi) metres kept (the Gimble's dot range).  -> (depth image, counts)"""
    w, h = int(size[0]), int(size[1])
    a = np.asarray(points, float)
    pts = a.reshape(-1, a.shape[-1])[:, :3] if a.ndim >= 2 and a.size else np.zeros((0, 3))
    p_cam = pts @ cal.R.T + cal.t
    out, lost, merged = _draw(p_cam, cal.lens.scaled_to(w, h), w, h, zmin, zrange)
    return _turn_back(out, turns), {"dots_in": int(len(pts)), "dots_out": int((out > 0).sum()), "off_lens": 0, "off_picture": lost, "merged": merged, "ambiguous": 0, "route": 1}


def points_agree(points, depth_mm, src, zrange=None, turns=0):
    """Do the raw points of a picture make the recording's own depth image with the calibration it says it used?  -> (share of its dots reproduced exactly, or None when it has no dots).
    This is the check that lets the raw points be used for a recording: they must be the points its depth image was drawn from."""
    d = np.rot90(np.asarray(depth_mm), k=int(turns) % 4)
    h, w = d.shape
    n = int((d > 0).sum())
    if not n:
        return None
    mine, _c = depth_from_points(points, src, (w, h), zrange)
    near = (np.abs(mine.astype(np.int64) - d.astype(np.int64)) <= 2) & (d > 0) & (mine > 0)
    if int((mine > 0).sum()) > 1.1 * n + 10:
        return 0.0
    return float(near.sum()) / n


def _add(total, c):
    for k in ("dots_in", "dots_out", "off_lens", "off_picture", "merged", "ambiguous"):
        total[k] = total.get(k, 0) + c.get(k, 0)


class Corrector:
    """Does a run's depth images again, picture by picture (called from many threads).  `plan` = make_plan(...); `lidar_path(frame id)` gives the raw points file a picture may have.
    correct(frame, dest) writes the picture's new depth file and returns True; False when this picture's depth image must be used as it is (the caller links it)."""

    def __init__(self, plan, lidar_path=None, read_depth=None):
        self.plan, self.lidar_path, self.read_depth = plan, lidar_path, read_depth
        self.lock = threading.Lock()
        self.route1 = {}                                # recording -> True / False once decided, share it reproduced
        self.sessions = {}                              # recording -> counts for the report
        self.left = {}                                  # recording -> why some pictures stayed as they are

    def wants(self, frame):
        s = (self.plan or {}).get("sessions", {}).get(frame.session)
        return bool(s and s["action"] == "fix")

    def _points(self, frame):
        p = self.lidar_path(frame.id) if self.lidar_path else None
        if not p or not os.path.isfile(p):
            return None
        try:
            with np.load(p) as z:
                pts = np.array(z["points"], np.float32)
            return pts if pts.ndim == 2 and pts.shape[1] >= 3 else None
        except (OSError, ValueError, KeyError):
            return None

    def _decide_route1(self, name, s, frame, pts, depth):
        """The first picture of a recording that has raw points decides for all of them."""
        with self.lock:
            if name in self.route1:
                return self.route1[name][0]
            share = points_agree(pts, depth, s["source"], tuple(s["range"]) if s["range"] else (0.0, 65.535), frame.turns)
            if share is None:
                return False                             # nothing to compare with: ask again at the next picture
            self.route1[name] = (share >= VERIFY_SHARE, share)
            return self.route1[name][0]

    def correct(self, frame, dest):
        s = self.plan["sessions"][frame.session]
        dst = self.plan["target"]
        name = frame.session
        try:
            depth = self.read_depth(frame.depth)
            pts = self._points(frame)
            res = None
            if pts is not None and self._decide_route1(name, s, frame, pts, depth):
                w, h = (depth.shape[1], depth.shape[0]) if frame.turns % 2 == 0 else (depth.shape[0], depth.shape[1])
                res = depth_from_points(pts, dst, (w, h), tuple(s["range"]) if s["range"] else (0.0, 65.535), frame.turns)
            if res is None:
                res = correct_depth(depth, s["source"], dst, frame.turns)
        except (ValueError, OSError) as e:
            with self.lock:
                self.left.setdefault(name, str(e))
            return False
        out, counts = res
        _write_png(dest, out)
        with self.lock:
            c = self.sessions.setdefault(name, {"fixed": 0, "route1": 0, "route2": 0, "route2_dots": 0})
            c["fixed"] += 1
            c["route%d" % counts["route"]] += 1
            if counts["route"] == 2:
                c["route2_dots"] += counts["dots_in"]
            _add(c, counts)
        return True

    def report(self):
        """What was done, as plain numbers (kept in the run's frames.json and in the model's header)."""
        plan = self.plan
        t = plan["target"]
        sess = {}
        for name, s in plan["sessions"].items():
            r = {"action": s["action"], "frames": s["frames"], "why": s["why"], "source_id": s["source_id"]}
            r.update(self.sessions.get(name, {}))
            if name in self.route1:
                r["points_agree"] = round(self.route1[name][1], 4)
                r["points_used"] = bool(self.route1[name][0])
            if name in self.left:
                r["left_because"] = self.left[name]
            sess[name] = r
        done = self.sessions.values()
        return {"id": t.id, "name": t.name, "model": t.lens.model, "image_size": list(t.lens.size), "camera_matrix": t.lens.K.tolist(), "note": t.note,
                "fixed": sum(c["fixed"] for c in done), "route1": sum(c["route1"] for c in done), "route2": sum(c["route2"] for c in done),
                "dots_in": sum(c.get("dots_in", 0) for c in done), "dots_out": sum(c.get("dots_out", 0) for c in done),
                "left": sorted(self.left), "sessions": sess}


def _write_png(path, depth):
    """A uint16 depth image written to a new file (in a temporary one first, so a stopped run never leaves half a picture)."""
    from PIL import Image
    tmp = path + ".part"
    Image.fromarray(np.ascontiguousarray(depth).astype(np.uint16)).save(tmp, format="PNG")
    os.replace(tmp, path)


def result_text(rep):
    """Lines for the run's log: what the calibration did."""
    if not rep:
        return []
    lines = [f"calibration {rep['name'] or 'file'} ({rep['model']} lens, {rep['image_size'][0]}x{rep['image_size'][1]}, id {rep['id']}): "
             f"{rep['fixed']:,} depth images done again ({rep['route1']:,} from the raw points, {rep['route2']:,} from the depth image alone)"
             + (f", {rep['dots_out']:,} of {rep['dots_in']:,} dots placed" if rep["dots_in"] else "")]
    same = [n for n, s in rep["sessions"].items() if s["action"] == "same"]
    if same:
        lines.append(f"  {len(same)} recording{'s' if len(same) != 1 else ''} made with this calibration already: left as they are")
    for n, s in sorted(rep["sessions"].items()):
        if s["action"] == "cannot":
            lines.append(f"  WARNING recording {n}: not corrected, {s['why']}")
        elif s.get("left_because"):
            lines.append(f"  WARNING recording {n}: some pictures not corrected, {s['left_because']}")
        elif s.get("points_agree") is not None and not s.get("points_used"):
            lines.append(f"  recording {n}: its raw points do not match its own depth images ({100 * s['points_agree']:.0f} %), so they were not used")
    amb = sum(s.get("ambiguous", 0) for s in rep["sessions"].values())
    din = sum(s.get("route2_dots", 0) for s in rep["sessions"].values())
    if din and amb:
        lines.append(f"  from the depth image alone: {amb:,} of {din:,} dots ({100 * amb / din:.0f} %) sat where the first lens model gives two directions the same pixel, so some of them may have been "
                     "in the wrong place before and still are")
    return lines
