"""distance_assist.py - which LiDAR dot of a box the distance model's answer points to.  numpy only (no Qt, no PyTorch), so a test can run it alone.

A distance model (the Trainer's geo classic or geo network, read by distance_geo.py) says "this box is about 6.4 m away, and nine boxes in ten are within 22 % of that".  The LiDAR
dots inside the box are many distances at once (the person, the wall behind, the floor in front), so the answer tells which of them to believe:

    1. the band: a dot at z metres fits when |predicted - z| / z <= band   (the same relative error the Trainer scored the model with; see eval_harness)
    2. the groups: the dots of the box, sorted by distance, are cut wherever neighbours are further apart than max(GAP_M, GAP_REL * distance): the person and the wall are two groups
    3. a group fits when its median distance fits the band, and it has at least MIN_DOTS dots (fewer is noise, not an object)
    4. exactly one group fits: one dot of it is chosen (the one nearest the group's median distance, or the one nearest the middle of the box: the person's rule); two or more groups
       fit: none is chosen (the model cannot tell them apart, so the person decides); none fits or the box has no dots: none

assist() only reads and decides.  It never writes a pick: the window stores the answer as a suggestion that a human pick replaces and that stays a draft until the picture is confirmed.
"""
import math

import numpy as np

GAP_M = 0.30                  # neighbouring dots (by distance) further apart than max(GAP_M, GAP_REL * distance) belong to different groups
GAP_REL = 0.08
MIN_DOTS = 3                  # a group of fewer dots does not count as a thing the box shows
RULES = ("median", "centre")  # which dot of the one group that fits is picked: the one at the group's median distance, or the one nearest the middle of the box
DEFAULT_LEVEL = 0.90          # how much of the validation boxes the band covers
DEFAULT_FALLBACK = 0.25       # the band (relative error) for a model file that has none
WHY = {"nodots": "the box has no LiDAR dots", "nofit": "no group of dots is where the model says", "one": "one group of dots is where the model says",
       "several": "more than one group of dots is where the model says", "unknown": "the model has no answer for this class"}


def interval(predicted_m, band):
    """(low, high) metres of the dots that fit: z is inside when |predicted - z| / z <= band, so z >= predicted / (1 + band) and z <= predicted / (1 - band) (no upper end from band 1 on)."""
    band = max(float(band), 0.0)
    return float(predicted_m) / (1.0 + band), (float(predicted_m) / (1.0 - band) if band < 1.0 else math.inf)


def dots_in_box(u, v, box):
    """Indices of the dots (u, v pixels) inside box = (x1, y1, x2, y2) pixels, edges included."""
    x1, y1, x2, y2 = box
    u, v = np.asarray(u, float), np.asarray(v, float)
    return np.flatnonzero((u >= x1) & (u <= x2) & (v >= y1) & (v <= y2))


def groups_of(z):
    """The dots' distances z (any order) cut into groups: a list of index arrays into z, nearest group first, each group in distance order."""
    z = np.asarray(z, float)
    if z.size == 0:
        return []
    order = np.argsort(z, kind="stable")
    zs = z[order]
    cut = np.flatnonzero(np.diff(zs) > np.maximum(GAP_M, GAP_REL * zs[:-1])) + 1
    return [order[a:b] for a, b in zip(np.r_[0, cut], np.r_[cut, len(zs)])]


def assist(u, v, z, box, predicted_m, band, rule="median"):
    """What the distance model's answer says about the dots of one box.
        u, v, z      all the dots of the picture (pixels, metres), parallel arrays
        box          (x1, y1, x2, y2) in the same pixels
        predicted_m  the model's distance for the box (None or nan: no answer); band: the relative error to allow (see interval)
    Returns a dict: "inside" (indices of the dots in the box), "fits" (a bool for each of them: is its distance inside the band), "groups" (one dict each: "idx" indices into u/v/z,
    "median", "n", "fits"), "pick" (the index into u/v/z of the dot to choose, or None), "why" (a key of WHY) and "low" / "high" (the band as metres)."""
    out = {"inside": np.zeros(0, int), "fits": np.zeros(0, bool), "groups": [], "pick": None, "why": "unknown", "low": None, "high": None}
    if predicted_m is None or band is None or not np.isfinite(predicted_m) or not np.isfinite(band) or predicted_m <= 0:
        return out
    u, v, z = np.asarray(u, float), np.asarray(v, float), np.asarray(z, float)
    low, high = interval(predicted_m, band)
    out["low"], out["high"] = low, high
    inside = dots_in_box(u, v, box)
    out["inside"] = inside
    if inside.size == 0:
        out["why"] = "nodots"
        return out
    zi = z[inside]
    out["fits"] = (zi >= low) & (zi <= high)
    for g in groups_of(zi):
        med = float(np.median(zi[g]))
        out["groups"].append({"idx": inside[g], "median": med, "n": int(len(g)), "fits": bool(low <= med <= high and len(g) >= MIN_DOTS)})
    fitting = [g for g in out["groups"] if g["fits"]]
    if not fitting:
        out["why"] = "nofit"
        return out
    if len(fitting) > 1:
        out["why"] = "several"
        return out
    out["why"] = "one"
    g = fitting[0]
    idx = g["idx"]
    cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    away = np.hypot(u[idx] - cx, v[idx] - cy)                                   # how far each dot is from the middle of the box (pixels)
    off = np.abs(z[idx] - g["median"]) if rule != "centre" else np.zeros(len(idx))
    best = np.lexsort((away, np.round(off, 6)))[0]                              # nearest the group's median distance first, the middle of the box breaks ties
    out["pick"] = int(idx[best])
    return out


def suggestion(u, v, z, k, predicted_m, band, source):
    """The pick record of a suggested dot (what is stored beside the box): the dot, its distance, and where the suggestion came from."""
    return {"distance_m": float(z[k]), "u": int(round(float(u[k]))), "v": int(round(float(v[k]))), "suggested": True, "model_m": round(float(predicted_m), 3), "band": round(float(band), 4),
            "band_source": source}


def is_suggestion(pick):
    """True for a pick that the model suggested and no human has chosen (a human's pick has no such mark)."""
    return bool(pick) and bool(pick.get("suggested"))
