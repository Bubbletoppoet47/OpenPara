import faulthandler; faulthandler.dump_traceback_later(60, exit=True)
"""distance_assist.py: which LiDAR dot of a box the distance model's answer points to.  numpy only.

What it checks, with dots made up so the answers can be worked out by hand: the band as an interval of metres (a dot fits when |predicted - z| / z <= band, no upper end from band 1 on);
the dots of a box are cut into groups by distance (the person and the wall behind are two groups; a gap grows with the distance); a group fits when its median is inside the band and it has
at least 3 dots; one fitting group chooses a dot (the one nearest the group's median distance, or the one nearest the middle of the box, as the rule says; the middle of the box breaks a
tie); two fitting groups choose none; no fitting group, no dots, no answer from the model, a class it does not know: none, each with its reason; dots outside the box are never used; the
suggestion record says it is a suggestion and where it came from; a human's pick is not one.   python test_distance_assist.py"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, "addons_src", "annotator", "app"), HERE):
    sys.path.insert(0, p)
import numpy as np

import distance_assist as da

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


BOX = (100.0, 100.0, 200.0, 300.0)                                        # the middle is (150, 200)


def dots(spec):
    """spec = [(u, v, z)] -> three arrays."""
    a = np.array(spec, float).reshape(-1, 3)
    return a[:, 0], a[:, 1], a[:, 2]


def grid(z, n=12, around=(150, 200), spread=20.0, seed=0, jitter=0.03):
    """n dots at about distance z, scattered around a point of the picture."""
    g = np.random.default_rng(seed)
    return [(around[0] + g.uniform(-spread, spread), around[1] + g.uniform(-spread * 2, spread * 2), z + g.normal(0, jitter)) for _ in range(n)]


# ---------------------------------------------------------------- the band as metres
lo, hi = da.interval(6.0, 0.2)
ok(abs(lo - 5.0) < 1e-12 and abs(hi - 7.5) < 1e-12, f"6 m with a band of 20 % keeps dots from {lo:.2f} to {hi:.2f} m (|6 - z| / z <= 0.2)")
for z in (4.99, 5.0, 7.5, 7.51):
    inside = lo <= z <= hi
    ok(inside == (abs(6.0 - z) / z <= 0.2 + 1e-12) or abs(abs(6.0 - z) / z - 0.2) < 1e-9, f"a dot at {z} m is {'in' if inside else 'out'} - the interval and the relative error agree")
lo1, hi1 = da.interval(6.0, 1.0)
ok(math.isinf(hi1) and abs(lo1 - 3.0) < 1e-12 and math.isinf(da.interval(6.0, 1.5)[1]), "from a band of 100 % on there is no upper end (a dot at any distance beyond is within 100 %)")
ok(da.interval(6.0, 0.0) == (6.0, 6.0) and da.interval(6.0, -0.3) == (6.0, 6.0), "a band of nothing is the answer itself")

# ---------------------------------------------------------------- groups
z = np.array([5.0, 5.1, 5.05, 8.0, 8.1, 12.0])
gs = da.groups_of(z)
ok([sorted(z[g].tolist()) for g in gs] == [[5.0, 5.05, 5.1], [8.0, 8.1], [12.0]], "the person at 5 m, the wall at 8 m and a far thing at 12 m are three groups, nearest first")
ok(len(da.groups_of(np.array([5.0, 5.2, 5.4, 5.6, 5.8]))) == 1, "dots a step of 0.2 m apart are one group however long the chain (it is neighbours that count)")
ok(len(da.groups_of(np.array([20.0, 21.4]))) == 1 and len(da.groups_of(np.array([20.0, 21.7]))) == 2, "the allowed gap grows with the distance (8 %: 1.6 m at 20 m)")
ok(len(da.groups_of(np.array([1.0, 1.4]))) == 2 and len(da.groups_of(np.array([1.0, 1.25]))) == 1, "and has a floor of 0.3 m near the camera")
ok(da.groups_of(np.array([])) == [] and [g.tolist() for g in da.groups_of(np.array([3.0]))] == [[0]], "no dot: no group; one dot: one group")

# ---------------------------------------------------------------- one group fits: a dot is chosen
person = grid(5.0, 14, seed=1)
wall = grid(8.0, 20, around=(120, 130), spread=15.0, seed=2)
u, v, zz = dots(person + wall)
r = da.assist(u, v, zz, BOX, 5.3, 0.2)
ok(r["why"] == "one" and r["pick"] is not None and abs(zz[r["pick"]] - 5.0) < 0.2, f"the model says 5.3 m, band 20 %: the person's group fits (4.4 - 6.6 m), the wall's does not: a dot at {zz[r['pick']]:.2f} m is chosen")
ok(len(r["groups"]) == 2 and [g["fits"] for g in r["groups"]] == [True, False] and r["groups"][0]["n"] == 14, "two groups, the first one fits")
ok(bool(np.all(r["fits"] == ((zz[r["inside"]] >= r["low"]) & (zz[r["inside"]] <= r["high"])))) and r["fits"].sum() == 14, "the dots that fit (to be lit) are the 14 of the person; the 20 of the wall are dimmed")
g0 = r["groups"][0]
want = g0["idx"][np.argmin(np.abs(zz[g0["idx"]] - g0["median"]))]
ok(r["pick"] == want, "the rule 'median': the dot nearest the group's median distance")
c = da.assist(u, v, zz, BOX, 5.3, 0.2, rule="centre")
away = np.hypot(u[g0["idx"]] - 150, v[g0["idx"]] - 200)
ok(c["pick"] == g0["idx"][np.argmin(away)], "the rule 'centre': the dot of that group nearest the middle of the box")
ok(c["pick"] in g0["idx"].tolist() and r["pick"] in g0["idx"].tolist(), "either way the dot is one of the group that fits, never of the wall")

# tie: the middle of the box breaks it
u2, v2, z2 = dots([(110, 110, 5.0), (150, 200, 5.0), (190, 290, 5.0), (140, 190, 5.0)])
r2 = da.assist(u2, v2, z2, BOX, 5.0, 0.2)
ok(r2["pick"] == 1 and da.assist(u2, v2, z2, BOX, 5.0, 0.2, rule="centre")["pick"] == 1, "dots at one distance: the one at the middle of the box wins")

# ---------------------------------------------------------------- two groups fit: none
u, v, zz = dots(grid(5.0, 10, seed=3) + grid(6.2, 10, around=(120, 130), spread=15.0, seed=4))
r = da.assist(u, v, zz, BOX, 5.6, 0.3)
ok(r["why"] == "several" and r["pick"] is None and [g["fits"] for g in r["groups"]] == [True, True] and r["fits"].all(), "the object at 5 m and the thing behind it at 6.2 m are both inside 5.6 m +- 30 %: no dot is chosen, both are lit")
r = da.assist(u, v, zz, BOX, 5.0, 0.05)
ok(r["why"] == "one" and abs(zz[r["pick"]] - 5.0) < 0.2 and r["fits"].sum() == 10, "with a tighter band (5 %) only the nearer fits and it is chosen")

# ---------------------------------------------------------------- none fits, no dots, no answer
r = da.assist(u, v, zz, BOX, 12.0, 0.2)
ok(r["why"] == "nofit" and r["pick"] is None and not r["fits"].any() and not any(g["fits"] for g in r["groups"]), "the model says 12 m and nothing is there: none is chosen, every dot is dimmed")
r = da.assist(*dots([]), BOX, 5.0, 0.2)
ok(r["why"] == "nodots" and r["pick"] is None and len(r["inside"]) == 0 and r["groups"] == [], "a picture with no dots: none")
far = dots(grid(5.0, 10, around=(400, 400), spread=10.0))
r = da.assist(*far, BOX, 5.0, 0.2)
ok(r["why"] == "nodots" and r["pick"] is None, "dots outside the box are never used")
for bad in (None, float("nan"), 0.0, -2.0):
    r = da.assist(u, v, zz, BOX, bad, 0.2)
    ok(r["why"] == "unknown" and r["pick"] is None and r["low"] is None, f"the model's answer is {bad}: no suggestion, and it says the model has no answer")
r = da.assist(u, v, zz, BOX, 5.0, None)
ok(r["why"] == "unknown" and r["pick"] is None, "no band at all: no suggestion")

# ---------------------------------------------------------------- fewer than 3 dots is not a group that fits
u, v, zz = dots(grid(5.0, 2, seed=5) + grid(8.0, 12, around=(120, 130), spread=15.0, seed=6))
r = da.assist(u, v, zz, BOX, 5.0, 0.2)
ok(r["why"] == "nofit" and r["pick"] is None and r["fits"].sum() == 2, "two dots at the right distance are noise: none chosen (the two are still lit)")
u, v, zz = dots(grid(5.0, 3, seed=5))
ok(da.assist(u, v, zz, BOX, 5.0, 0.2)["pick"] is not None, "three dots are enough")

# ---------------------------------------------------------------- the dots at the edge of the box count
ue, ve, ze = dots([(100, 100, 5.0), (200, 300, 5.0), (150, 200, 5.0)])
ok(len(da.dots_in_box(ue, ve, BOX)) == 3 and len(da.dots_in_box(ue, ve, (101, 101, 199, 299))) == 1, "dots on the edge of the box are inside it")

# ---------------------------------------------------------------- the record
u, v, zz = dots(grid(5.0, 8, seed=7))
r = da.assist(u, v, zz, BOX, 5.2, 0.2)
rec = da.suggestion(u, v, zz, r["pick"], 5.2, 0.2, "class")
ok(rec["suggested"] is True and abs(rec["distance_m"] - zz[r["pick"]]) < 1e-9 and rec["u"] == int(round(u[r["pick"]])) and rec["v"] == int(round(v[r["pick"]])) and rec["model_m"] == 5.2 and rec["band"] == 0.2
   and rec["band_source"] == "class", f"the suggestion keeps the dot, its distance, what the model said and the band: {rec}")
ok(da.is_suggestion(rec) and not da.is_suggestion({"distance_m": 5.0, "u": 1, "v": 2}) and not da.is_suggestion(None) and not da.is_suggestion({"distance_m": 5.0, "suggested": False}),
   "a human's pick (no mark), a cleared one (None) and an unmarked one are not suggestions")

print("FAILED: " + "; ".join(FAILS) if FAILS else "distance assist: all passed")
sys.exit(1 if FAILS else 0)
