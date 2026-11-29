"""The automatic train / validation split in blocks (dataset_split.py): the numbers behind it, with no window and no files.

What it checks: the settings are held to usable numbers (a gap is shorter than a block); the pictures of a set are cut into blocks of the chosen size, in order, each picture once, a short
tail joining the block before it; the same seed gives the same plan and another seed another one; the validation side gets about the chosen share of the pictures and of every count
(boxes per class, boxes with a distance per class, boxes in each distance range); the gap comes out of the training block beside a validation block and never out of a validation block;
a plan made again from what was stored changes nothing, and a picture added later forms a new block that alone is decided; a pinned block stays where it is, also when everything is decided
again; a block with nothing annotated is not decided; a validation set that is already there is counted in the share; pictures with no boxes at all can be split too; the warnings say what
the split cannot give.   python test_dataset_split.py"""
import os
import sys
import random

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "addons_src", "annotator", "app"))
import numpy as np
import dataset_split as ds

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


CLASSES = ["person", "vehicle", "pole"]


def make_inputs(sizes, seed=0, annotated=0.8, with_boxes=True):
    """{'classes', 'sets', 'fixed'}: sets of the given sizes, each picture annotated with chance `annotated`, a few boxes of random classes, most with a distance."""
    rnd = random.Random(seed)
    sets = {}
    for si, n in enumerate(sizes):
        pics = []
        for k in range(n):
            feat = None
            if rnd.random() < annotated:
                boxes, picks = [], []
                if with_boxes:
                    for _b in range(rnd.choice([0, 1, 1, 2, 3])):
                        c = rnd.choices([0, 1, 2], [6, 3, 1])[0]
                        boxes.append((c, 0.5, 0.5, 0.2, 0.3))
                        picks.append({"distance_m": rnd.choice([1.5, 3, 4, 7, 9, 12, 15, 25])} if rnd.random() < 0.7 else None)
                feat = ds.picture_features(boxes, picks, len(CLASSES))
            pics.append({"id": f"gim_s{si}_{k:06d}", "feat": feat})
        sets[f"s{si}"] = pics
    return {"classes": CLASSES, "sets": sets, "fixed": {}}


def side_of(plan, pic_id):
    return {"val": "val", "gap": "unused"}.get(plan["final"].get(pic_id), "train")


# ---- 1. settings
ok(ds.clean_settings({"block": 20, "gap": 99})["gap"] == 19, "a gap is always shorter than its block")
ok(ds.clean_settings({"block": 1})["block"] == 2 and ds.clean_settings({"share": 0.9})["share"] == 0.5 and ds.clean_settings({"share": 0})["share"] == 0.05, "block and share are held to their ranges")
ok(ds.clean_settings({}) == {"block": 20, "gap": 5, "share": 0.2, "seed": 1}, "the defaults are block 20, gap 5, share 20 %, seed 1")
ok(ds.clean_settings({"block": "12", "gap": "3.4"})["gap"] == 3, "numbers given as text are read")

# ---- 2. the blocks
inp = make_inputs([103, 61, 20, 9])
plan = ds.build_plan(inp, {"block": 20, "gap": 5, "share": 0.2, "seed": 1})
for sid, pics in inp["sets"].items():
    ids = [p["id"] for p in pics]
    mine = [b for b in plan["blocks"] if b["set"] == sid]
    flat = [i for b in mine for i in b["images"]]
    ok(flat == ids, f"set {sid}: every picture is in exactly one block, in recording order")
    sizes = [len(b["images"]) for b in mine]
    ok(all(s >= 20 for s in sizes[:-1]) and (len(ids) < 20 or sizes[-1] >= 10 or len(sizes) == 1) and max(sizes) < 30, f"set {sid}: blocks are about 20 pictures, a short tail joins the one before it {sizes}")
ok(len({b["id"] for b in plan["blocks"]}) == len(plan["blocks"]), "block ids are all different")

# ---- 3. seeds
again = ds.build_plan(inp, {"block": 20, "gap": 5, "share": 0.2, "seed": 1})
ok(again["final"] == plan["final"], "the same seed gives the same plan")
mid = make_inputs([400, 300, 250, 150], seed=3)
plans = {sd: ds.build_plan(mid, {"block": 20, "gap": 5, "share": 0.2, "seed": sd})["final"] for sd in (1, 2, 3)}
ok(len({tuple(sorted(f.items())) for f in plans.values()}) == 3, "other seeds give other plans")

# ---- 4. the share, on the pictures and on every count
big = make_inputs([400, 300, 250, 150], seed=3)
bp = ds.build_plan(big, {"block": 20, "gap": 5, "share": 0.2, "seed": 4})
tr, va, un = (np.array(bp["stats"][k]) for k in ("train", "val", "unused"))
share = va / np.maximum(tr + va, 1)
names = bp["names"]
ok(abs(share[0] - 0.2) < 0.03, f"about 20 % of the pictures are validation ({share[0]:.3f})")
for k, n in enumerate(names):
    if tr[k] + va[k] >= 60:
        ok(abs(share[k] - 0.2) < 0.07, f"'{n}': validation holds {share[k]:.3f} of its {int(tr[k] + va[k])}")
ok(bp["pictures"]["val"] == int(va[0]) and bp["pictures"]["train"] == int(tr[0]) and bp["pictures"]["unused"] == int(un[0]), "the picture counts match the stats")
total_ann = sum(1 for pics in big["sets"].values() for p in pics if p["feat"] is not None)
ok(bp["pictures"]["train"] + bp["pictures"]["val"] + bp["pictures"]["unused"] == total_ann, "every annotated picture is training, validation or left out, once")
for sh in (0.1, 0.35):
    q = ds.build_plan(big, {"block": 20, "gap": 5, "share": sh, "seed": 4})
    v, t = q["stats"]["val"][0], q["stats"]["train"][0]
    ok(abs(v / (v + t) - sh) < 0.04, f"a share of {sh} is met ({v / (v + t):.3f})")

# ---- 5. the gap
for b_i, b in enumerate(bp["blocks"]):
    pass
bad_val_gap, gap_ok = 0, True
by_set = {}
for b in bp["blocks"]:
    by_set.setdefault(b["set"], []).append(b)
for mine in by_set.values():
    for b in mine:
        if b["side"] == "val" and any(bp["final"].get(i) != "val" for i in b["images"]):
            bad_val_gap += 1
    for a, b in zip(mine, mine[1:]):
        sa, sb = a["side"] or "train", b["side"] or "train"
        if sa == "val" and sb == "train":
            want = set(b["images"][:5])
            got = {i for i in b["images"] if bp["final"].get(i) == "gap"}
            gap_ok &= want <= got
        if sa == "train" and sb == "val":
            want = set(a["images"][-5:])
            got = {i for i in a["images"] if bp["final"].get(i) == "gap"}
            gap_ok &= want <= got
        if sa == sb == "train":
            gap_ok &= not any(bp["final"].get(i) == "gap" for i in a["images"][5:-5] + b["images"][5:-5])
ok(bad_val_gap == 0, "a validation block is whole: nothing is cut out of it")
ok(gap_ok, "5 pictures of the training block beside each validation block are left out, and none elsewhere")
nogap = ds.build_plan(big, {"block": 20, "gap": 0, "share": 0.2, "seed": 4})
ok(not any(v == "gap" for v in nogap["final"].values()), "a gap of 0 leaves nothing out")

# ---- 6. stability
stored = ds.stored_state(bp, list(big["sets"]))["blocks"]
same = ds.build_plan(big, {"block": 20, "gap": 5, "share": 0.2, "seed": 99}, existing=stored)
ok(same["final"] == bp["final"] and [b["side"] for b in same["blocks"]] == [b["side"] for b in bp["blocks"]], "made again from what was stored (another seed), nothing moves")
grown = {"classes": CLASSES, "sets": {k: list(v) for k, v in big["sets"].items()}, "fixed": {}}
extra = make_inputs([60], seed=9, annotated=1.0)["sets"]["s0"]
grown["sets"]["s0"] += [{"id": f"gim_s0_{1000 + k:06d}", "feat": p["feat"]} for k, p in enumerate(extra)]
up = ds.build_plan(grown, {"block": 20, "gap": 5, "share": 0.2, "seed": 5}, existing=stored)
old_sides = {b["id"]: b["side"] for b in bp["blocks"]}
ok(all(old_sides[b["id"]] == b["side"] for b in up["blocks"] if not b["new"]), "pictures added later: every block decided before keeps its side")
ok(sum(b["new"] for b in up["blocks"]) == 3 and all(b["side"] in ds.SIDES for b in up["blocks"] if b["new"]), "the 60 new pictures form 3 new blocks and those are decided")
ok(len({b["id"] for b in up["blocks"]}) == len(up["blocks"]), "new block ids do not clash with the old ones")
redo = ds.build_plan(big, {"block": 20, "gap": 5, "share": 0.2, "seed": 7}, existing=stored, mode="redo")
ok(redo["final"] != bp["final"], "redo decides everything again")

# ---- 7. pins
pin_id = next(b["id"] for b in bp["blocks"] if b["annotated"] and b["side"] == "train")
pinned = ds.pin_block(stored, pin_id, "val")
p1 = ds.build_plan(big, {"block": 20, "gap": 5, "share": 0.2, "seed": 4}, existing=pinned)
ok(next(b for b in p1["blocks"] if b["id"] == pin_id)["side"] == "val", "a block pinned to validation is validation")
p2 = ds.build_plan(big, {"block": 20, "gap": 5, "share": 0.2, "seed": 8}, existing=pinned, mode="redo")
ok(next(b for b in p2["blocks"] if b["id"] == pin_id)["side"] == "val", "and stays there when everything is decided again")
unpinned = ds.pin_block(pinned, pin_id, None)
ok(unpinned[pin_id]["pin"] is None, "a pin can be taken away")
pin_t = next(b["id"] for b in bp["blocks"] if b["annotated"] and b["side"] == "val")
p3 = ds.build_plan(big, {"block": 20, "gap": 5, "share": 0.2, "seed": 8}, existing=ds.pin_block(stored, pin_t, "train"), mode="redo")
ok(next(b for b in p3["blocks"] if b["id"] == pin_t)["side"] == "train", "a block pinned to training stays training")

# ---- 7b. redo cuts again; pins set in the window
re10 = ds.build_plan(big, {"block": 10, "gap": 2, "share": 0.2, "seed": 7}, existing=stored, mode="redo")
sizes10 = [len(b["images"]) for b in re10["blocks"]]
ok(max(sizes10) <= 19 and min(sizes10) >= 5 and len(re10["blocks"]) > len(bp["blocks"]), f"redo with a smaller block size cuts the sets into smaller blocks again ({len(bp['blocks'])} -> {len(re10['blocks'])})")
ok(sorted(i for b in re10["blocks"] for i in b["images"]) == sorted(p["id"] for pics in big["sets"].values() for p in pics), "after redo every picture is in exactly one block")
up10 = ds.build_plan(big, {"block": 10, "gap": 2, "share": 0.2, "seed": 7}, existing=stored)
ok([b["images"] for b in up10["blocks"]] == [b["images"] for b in bp["blocks"]], "update with a new block size leaves the blocks decided before as they were")
same_cut = ds.build_plan(big, {"block": 20, "gap": 5, "share": 0.2, "seed": 8}, existing=pinned, mode="redo")
ok(next(b for b in same_cut["blocks"] if b["id"] == pin_id)["pin"] == "val", "redo with the same block size keeps a pin (its block has the same pictures)")
moved_cut = ds.build_plan(big, {"block": 13, "gap": 2, "share": 0.2, "seed": 8}, existing=pinned, mode="redo")
ok(not any(b["pin"] for b in moved_cut["blocks"]), "redo with another block size drops a pin whose block no longer exists")
key = tuple(next(b for b in bp["blocks"] if b["id"] == pin_id)["images"])
w1 = ds.build_plan(big, {"block": 20, "gap": 5, "share": 0.2, "seed": 4}, existing=stored, pins={key: "val"})
wb = next(b for b in w1["blocks"] if b["id"] == pin_id)
ok(wb["side"] == "val" and wb["pin"] == "val", "a pin set in the window (not stored yet) works like a stored one")
w2 = ds.build_plan(big, {"block": 20, "gap": 5, "share": 0.2, "seed": 4}, existing=pinned, pins={key: None})
wb2 = next(b for b in w2["blocks"] if b["id"] == pin_id)
ok(wb2["pin"] is None and wb2["side"] in ds.SIDES, "a pin taken away in the window frees the block (it is decided again)")
w3 = ds.build_plan(big, {"block": 20, "gap": 5, "share": 0.2, "seed": 4}, existing=stored, pins={key: "nonsense"})
ok(next(b for b in w3["blocks"] if b["id"] == pin_id)["pin"] is None, "a pin that is not a side is no pin")

# ---- 8. nothing annotated
empty = make_inputs([40, 40], annotated=0.0)
ep = ds.build_plan(empty, {"block": 20})
ok(all(b["side"] is None for b in ep["blocks"]) and ep["final"] == {}, "blocks with nothing annotated are not decided")
ok(ep["warnings"] == ["There are no annotated pictures to split yet."], "and the plan says so")
half = make_inputs([40], annotated=1.0)
half["sets"]["s0"][20:] = [{"id": p["id"], "feat": None} for p in half["sets"]["s0"][20:]]
hp = ds.build_plan(half, {"block": 20, "share": 0.5})
ok([b["side"] is not None for b in hp["blocks"]] == [True, False], "a block with something annotated is decided, the one after it (nothing annotated) is not")

# ---- 9. a set that is already validation
def totals(sets_):
    return [float(x) for x in np.sum([p["feat"] for pics in sets_.values() for p in pics if p["feat"] is not None], axis=0)]


whole = make_inputs([60], seed=11, annotated=1.0)["sets"]                     # a whole set that is validation already: 60 pictures
zero = [0.0] * len(ds.feature_names(CLASSES))
fx = {"classes": CLASSES, "sets": make_inputs([200], seed=2, annotated=1.0)["sets"], "fixed": {"train": zero, "val": totals(whole)}}
fp = ds.build_plan(fx, {"block": 20, "gap": 0, "share": 0.2, "seed": 3})
whole_big = make_inputs([200], seed=12, annotated=1.0)["sets"]                  # 200 pictures that are validation already, of 400 in all: far above the share
fxa = {"classes": CLASSES, "sets": make_inputs([200], seed=2, annotated=1.0)["sets"], "fixed": {"train": zero, "val": totals(whole_big)}}
fpa = ds.build_plan(fxa, {"block": 20, "gap": 0, "share": 0.2, "seed": 3})
ok(fpa["pictures"]["val"] == 0, "a validation set already far above the share: the plan adds no validation block")
fx2 = {"classes": CLASSES, "sets": make_inputs([400], seed=2, annotated=1.0)["sets"], "fixed": {"train": zero, "val": totals(whole)}}
fp2 = ds.build_plan(fx2, {"block": 20, "gap": 0, "share": 0.2, "seed": 3})
v_all = fp2["stats"]["val"][0]
ok(abs(v_all / 460 - 0.2) < 0.04 and fp2["pictures"]["val"] == v_all - 60 and fp2["pictures"]["val"] < 0.2 * 400, f"a validation set already there counts toward the share: {v_all:.0f} of 460 (the plan adds {fp2['pictures']['val']})")

# ---- 10. no boxes at all
nb = make_inputs([200, 100], with_boxes=False, annotated=1.0)
nbp = ds.build_plan(nb, {"block": 20, "gap": 5, "share": 0.2, "seed": 1})
v, t = nbp["stats"]["val"][0], nbp["stats"]["train"][0]
ok(abs(v / (v + t) - 0.2) < 0.05, f"pictures with no boxes at all are split by the picture share ({v / (v + t):.3f})")

# ---- 11. warnings
rare = make_inputs([120], seed=5, annotated=1.0)
for p in rare["sets"]["s0"]:                                   # class 2 only in the first 3 pictures
    f = list(p["feat"])
    f[1 + 2] = 0.0
    f[1 + 3 + 2] = 0.0
    p["feat"] = f
for p in rare["sets"]["s0"][:3]:
    p["feat"][1 + 2] = 2.0
rw = ds.build_plan(rare, {"block": 20, "gap": 5, "share": 0.2, "seed": 1})
ok(any("pole" in w for w in rw["warnings"]), f"a class with hardly a validation box is flagged: {[w for w in rw['warnings'] if 'pole' in w][:1]}")
one = make_inputs([20], annotated=1.0)
op = ds.build_plan(one, {"block": 20, "share": 0.2})
ok(any("No picture is left" in w for w in op["warnings"]) or op["stats"]["val"][0] > 0, "one block cannot be split: the plan says what is left")

# ---- 12. odd input
ok(ds.build_plan({"classes": CLASSES, "sets": {}, "fixed": {}}, {})["blocks"] == [], "no sets: no blocks, no error")
ok(ds.build_plan({"classes": [], "sets": {"a": [{"id": "x", "feat": ds.picture_features([], [], 0)}]}, "fixed": {}}, {"block": 5})["pictures"]["train"] + 0 >= 0, "no classes: no error")
ok(ds.pick_metres({"distance_m": "3.5"}) == 3.5 and ds.pick_metres({"distance_m": float("nan")}) is None and ds.pick_metres(None) is None and ds.pick_metres({"distance_m": -1}) is None, "a pick's distance is read, a bad one is none")
ok([ds.range_index(m) for m in (0.5, 2, 4.9, 5, 10, 19.9, 20, 60)] == [0, 1, 1, 2, 3, 3, 4, 4], "distance ranges: under 2, 2-5, 5-10, 10-20, over 20")

print("FAILED: " + "; ".join(FAILS) if FAILS else "dataset split: all passed")
sys.exit(1 if FAILS else 0)
