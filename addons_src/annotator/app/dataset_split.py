"""dataset_split.py - the automatic train / validation split: blocks of consecutive pictures, balanced on what is in them.

No toolkit and no files in here: numbers in, a plan out.  annotator_core.Project gathers the numbers (split_inputs), asks for a plan (build_plan), and writes the one the person
accepts (apply_split).  The Trainer's "Auto split" window shows the plan before anything is written.

Why blocks.  Neighbouring pictures of one recording are near-copies of each other.  A split that puts picture 100 in training and picture 101 in validation lets the model see
the answer it is scored on, and the score comes out better than the model is.  So the pictures of a set, in recording order, are cut into BLOCKS of `block` consecutive pictures
and a whole block goes to one side.  Between a validation block and the training block next to it, `gap` pictures are left out of both (they come out of the training block, so the
validation block stays whole).  Block and gap are counted in pictures of the project, not seconds: sets that were thinned out are already spread over more time per picture.

What is balanced.  The validation side should hold about `share` of everything: pictures, boxes of each class, boxes with a LiDAR distance of each class, and boxes in each distance
range (RANGE_NAMES).  Which blocks go to validation is chosen by a seeded random start and a local search (flip a block, swap two blocks) that makes the validation sums as close as
possible to share x total on every one of those counts, each measured against its own total so that a rare class counts as much as a common one.  The same seed gives the same split.

Stability.  A block, once decided, keeps its side when the plan is made again ("update"): pictures added later form new blocks, and only those are decided.  "redo" decides everything again
(a pinned block keeps its pin).  A block with no annotated picture is not decided yet (it trains until it has something in it).
"""
import random

import numpy as np

RANGE_EDGES = (2.0, 5.0, 10.0, 20.0)                                   # metres: the edges of the distance ranges the split balances on
RANGE_NAMES = ("under 2 m", "2 to 5 m", "5 to 10 m", "10 to 20 m", "over 20 m")
DEFAULTS = {"block": 20, "gap": 5, "share": 0.2, "seed": 1}
BLOCK_RANGE, GAP_MAX, SHARE_RANGE = (2, 1000), 200, (0.05, 0.5)
SIDES = ("train", "val")
WARN_FEW_BOXES = 5                                                      # a class with fewer validation boxes than this is flagged


def clean_settings(s=None):
    """The settings as whole, usable numbers: {'block', 'gap', 'share', 'seed'}.  A gap is always shorter than a block."""
    s = dict(DEFAULTS, **{k: v for k, v in (s or {}).items() if k in DEFAULTS and v is not None})
    block = int(max(BLOCK_RANGE[0], min(BLOCK_RANGE[1], round(float(s["block"])))))
    gap = int(max(0, min(GAP_MAX, block - 1, round(float(s["gap"])))))
    share = float(max(SHARE_RANGE[0], min(SHARE_RANGE[1], float(s["share"]))))
    return {"block": block, "gap": gap, "share": share, "seed": int(s["seed"])}


def range_index(metres):
    for k, edge in enumerate(RANGE_EDGES):
        if metres < edge:
            return k
    return len(RANGE_EDGES)


def pick_metres(pick):
    """The distance of a pick ({'distance_m', 'u', 'v'}) in metres, or None."""
    try:
        m = float((pick or {}).get("distance_m"))
    except (TypeError, ValueError):
        return None
    return m if m == m and m > 0 else None


def feature_names(classes):
    """What is counted for a block, in order: pictures; boxes per class; boxes with a distance per class; boxes per distance range."""
    return (["pictures"] + [f"boxes: {c}" for c in classes] + [f"distance boxes: {c}" for c in classes] + [f"range: {n}" for n in RANGE_NAMES])


def picture_features(boxes, picks, nclasses):
    """The counts of ONE annotated picture (the order of feature_names): boxes = [(class, xc, yc, w, h)], picks aligned with them."""
    f = [0.0] * (1 + 2 * nclasses + len(RANGE_NAMES))
    f[0] = 1.0
    for b, pk in zip(boxes, picks):
        c = int(b[0])
        if not 0 <= c < nclasses:
            continue
        f[1 + c] += 1
        m = pick_metres(pk)
        if m is not None:
            f[1 + nclasses + c] += 1
            f[1 + 2 * nclasses + range_index(m)] += 1
    return f


def _chunks(ids, block):
    """`ids` cut into runs of `block`; a last run shorter than half a block joins the one before it."""
    runs = [ids[i:i + block] for i in range(0, len(ids), block)]
    if len(runs) > 1 and len(runs[-1]) * 2 < block:
        tail = runs.pop()
        runs[-1] = runs[-1] + tail
    return runs


def _block_id(sid, k):
    return f"{sid}:{k}"


def _weights(names):
    return np.array([2.0 if k == 0 else 1.0 for k in range(len(names))])


def _optimise(F, fixed_val, total, free, init, share, weights, rng):
    """Which of the free blocks go to validation.  F (blocks x features); fixed_val = the validation sums already decided; total = what the share is taken of;
    free = indices of the blocks to decide; init = the set of them that start as validation, or None for a random start.  -> set of indices that are validation."""
    target = share * total
    denom = np.maximum(total, 1.0)
    live = total > 0
    w = weights * live

    def cost(S):
        d = (S - target) / denom
        return float((w * d * d).sum())

    val = {i for i in free if init is not None and i in init}
    S = fixed_val + (F[sorted(val)].sum(axis=0) if val else 0.0)
    if init is None:                                                     # no start given: fill with random blocks until the share of pictures is there
        order = list(free)
        rng.shuffle(order)
        for i in order:
            if S[0] >= target[0]:
                break
            val.add(i)
            S = S + F[i]
    best = cost(S)
    order = list(free)
    for _pass in range(4):
        moved = False
        rng.shuffle(order)
        for i in order:                                                  # flip one block
            S2 = S - F[i] if i in val else S + F[i]
            c = cost(S2)
            if c < best - 1e-12:
                val.symmetric_difference_update({i})
                S, best, moved = S2, c, True
        ins = [i for i in free if i in val]
        outs = [i for i in free if i not in val]
        if ins and outs:                                                 # swap a validation block for a training one
            for _t in range(min(20000, 150 * len(free))):
                a, b = rng.choice(ins), rng.choice(outs)
                S2 = S - F[a] + F[b]
                c = cost(S2)
                if c < best - 1e-12:
                    val.discard(a)
                    val.add(b)
                    ins[ins.index(a)] = b
                    outs[outs.index(b)] = a
                    S, best, moved = S2, c, True
        if not moved:
            break
    return val


def build_plan(inputs, settings=None, existing=None, mode="update", pins=None):
    """The split of `inputs` as a plan (nothing is written).

    inputs   {'classes': [names], 'sets': {set id: [{'id': picture id, 'feat': counts or None}]} in recording order (None = not annotated),
              'fixed': {'train': counts, 'val': counts} of the pictures that are not in the split (a whole set used for training or validation)}
    settings clean_settings()
    existing the blocks a plan made before: {block id: {'set', 'images', 'side', 'pin'}}
    mode     'update' keeps every decided block as it is and decides only the new ones; 'redo' cuts every set into blocks again with the block size of the settings and
             decides everything again (a pin stays when its block comes out with exactly the same pictures)
    pins     {tuple of a block's picture ids: 'train' | 'val' | None}: pins the window has set on top of the stored ones (None takes a pin away)

    -> {'settings', 'names', 'blocks': [{'id', 'set', 'images', 'annotated', 'feat', 'side' (None = not decided), 'pin', 'new'}],
        'final': {picture id: 'val' | 'gap'}  (a training picture is absent),
        'stats': {'train': counts, 'val': counts, 'unused': counts, 'target': counts, 'total': counts}, 'pictures': {'train', 'val', 'unused'}, 'warnings': [text]}"""
    cfg = clean_settings(settings)
    classes = list(inputs.get("classes") or [])
    names = feature_names(classes)
    nf = len(names)
    existing = existing or {}
    pins = {tuple(k): v for k, v in (pins or {}).items()}
    redo = mode == "redo"
    fixed = {s: np.array((inputs.get("fixed") or {}).get(s) or [0.0] * nf, float) for s in SIDES}

    blocks = []
    by_set = {}
    for sid, pics in inputs["sets"].items():
        rank = {p["id"]: k for k, p in enumerate(pics)}
        feat = {p["id"]: p.get("feat") for p in pics}
        used, mine = set(), []
        old = [(bid, b) for bid, b in existing.items() if b.get("set") == sid]
        carry = {}
        if redo:                                                         # cut again: only a pin that lands on exactly the same pictures is kept
            carry = {tuple(b.get("images", [])): b.get("pin") for _bid, b in old if b.get("pin") in SIDES}
            old = []
        nxt = 1 + max([int(str(bid).rsplit(":", 1)[-1]) for bid, _b in old if str(bid).rsplit(":", 1)[-1].isdigit()] or [0])
        for bid, b in old:
            ids = [i for i in b.get("images", []) if i in rank and i not in used]
            if not ids:
                continue
            used.update(ids)
            mine.append({"id": bid, "set": sid, "images": sorted(ids, key=rank.get), "side": b.get("side"), "pin": b.get("pin"), "new": False})
        free = [p["id"] for p in pics if p["id"] not in used]
        for run in _chunks(free, cfg["block"]):
            mine.append({"id": _block_id(sid, nxt), "set": sid, "images": run, "side": None, "pin": carry.get(tuple(run)), "new": True})
            nxt += 1
        mine.sort(key=lambda b: rank[b["images"][0]])
        for b in mine:
            key = tuple(b["images"])
            if key in pins:                                              # the window's own pins win over the stored ones
                was, b["pin"] = b["pin"], (pins[key] if pins[key] in SIDES else None)
                if b["pin"] is None and was in SIDES:
                    b["side"] = None                                     # unpinned: it is decided again
            vec = np.zeros(nf)
            n = 0
            for i in b["images"]:
                if feat[i] is not None:
                    vec = vec + np.array(feat[i], float)
                    n += 1
            b["annotated"], b["_vec"] = n, vec
            if b["pin"] in SIDES:
                b["side"] = b["pin"]
            elif n == 0:
                b["side"] = None
        by_set[sid] = mine
        blocks += mine

    F = np.array([b["_vec"] for b in blocks]) if blocks else np.zeros((0, nf))
    total_all = fixed["train"] + fixed["val"] + (F.sum(axis=0) if len(F) else 0.0)
    weights = _weights(names)
    free_idx = [k for k, b in enumerate(blocks) if b["annotated"] and b["pin"] not in SIDES and b["side"] is None]
    rng = random.Random(cfg["seed"])
    unused = np.zeros(nf)
    final = {}
    fixed_val = fixed["val"].copy()                                        # the validation the plan does not decide: a whole set, a pinned block, a block kept as it was
    for k, b in enumerate(blocks):
        if b["side"] == "val" and k not in free_idx:
            fixed_val = fixed_val + b["_vec"]
    val_idx = None
    for _round in range(2):                                                # the second round knows how much the gaps take out of the total
        if free_idx:
            val_idx = _optimise(F, fixed_val, total_all - unused, free_idx, val_idx, cfg["share"], weights, rng)
            for k in free_idx:
                blocks[k]["side"] = "val" if k in val_idx else "train"
        final, unused = _finalise(blocks, by_set, cfg["gap"], inputs, nf)
        if not free_idx:
            break
    for b in blocks:
        b["feat"] = [float(x) for x in b.pop("_vec")]

    stats = _stats(inputs, final, fixed, nf)
    stats["target"] = [cfg["share"] * (a + b) for a, b in zip(stats["train"], stats["val"])]
    stats["total"] = [float(x) for x in total_all]
    pictures = {"train": 0, "val": 0, "unused": 0}
    for sid, pics in inputs["sets"].items():
        for p in pics:
            if p.get("feat") is not None:
                pictures[{"val": "val", "gap": "unused"}.get(final.get(p["id"]), "train")] += 1
    plan = {"settings": cfg, "names": names, "blocks": blocks, "final": final, "stats": stats, "pictures": pictures}
    plan["warnings"] = warnings_for(plan, classes, fixed)
    return plan


def _finalise(blocks, by_set, gap, inputs, nf):
    """-> ({picture id: 'val' | 'gap'}, counts of the annotated pictures that are left out).  The gap comes out of the training block beside a validation block."""
    final = {}
    for mine in by_set.values():
        for b in mine:
            if b["side"] == "val":
                final.update({i: "val" for i in b["images"]})
        for a, b in zip(mine, mine[1:]):
            sa, sb = a["side"] or "train", b["side"] or "train"
            if sa == sb or not gap:
                continue
            if sa == "val":
                final.update({i: "gap" for i in b["images"][:gap]})
            else:
                final.update({i: "gap" for i in a["images"][-gap:]})
    left = np.zeros(nf)
    for sid, pics in inputs["sets"].items():
        for p in pics:
            if final.get(p["id"]) == "gap" and p.get("feat") is not None:
                left = left + np.array(p["feat"], float)
    return final, left


def _stats(inputs, final, fixed, nf):
    out = {"train": fixed["train"].copy(), "val": fixed["val"].copy(), "unused": np.zeros(nf)}
    for pics in inputs["sets"].values():
        for p in pics:
            if p.get("feat") is None:
                continue
            side = {"val": "val", "gap": "unused"}.get(final.get(p["id"]), "train")
            out[side] = out[side] + np.array(p["feat"], float)
    return {k: [float(x) for x in v] for k, v in out.items()}


def warnings_for(plan, classes, fixed=None):
    """Plain sentences about what the split cannot give: nothing to validate on, a class with hardly any validation boxes, a distance range with none."""
    names, st = plan["names"], plan["stats"]
    tr, va = st["train"], st["val"]
    out = []
    if not (tr[0] + va[0]):
        return ["There are no annotated pictures to split yet."]
    if va[0] == 0:
        out.append("No picture is left for validation: the scores would have nothing to be measured on.")
    if tr[0] == 0:
        out.append("No picture is left for training.")
    nc = len(classes)
    for k, c in enumerate(classes):
        have, boxes_v = tr[1 + k] + va[1 + k], va[1 + k]
        if have and boxes_v == 0:
            out.append(f"No validation box of class '{c}' (it has {int(have)} in all).")
        elif have and boxes_v < WARN_FEW_BOXES:
            out.append(f"Only {int(boxes_v)} validation boxes of class '{c}' (it has {int(have)} in all): its score will be a guess.")
        d_have, d_val = tr[1 + nc + k] + va[1 + nc + k], va[1 + nc + k]
        if d_have and d_val == 0:
            out.append(f"No validation box of class '{c}' has a distance (it has {int(d_have)} in all).")
    for k, n in enumerate(RANGE_NAMES):
        i = 1 + 2 * nc + k
        if tr[i] + va[i] and va[i] == 0:
            out.append(f"No validation box has a distance {n}.")
    return out


# ------------------------------------------------------------------------------------------------------------------------------------ the plan as it is stored
def stored_state(plan, sets):
    """The part of a plan that is kept in the project: {'settings', 'sets', 'blocks': {id: {'set', 'images', 'side', 'pin'}}, 'final'}."""
    return {"settings": dict(plan["settings"]), "sets": list(sets),
            "blocks": {b["id"]: {"set": b["set"], "images": list(b["images"]), "side": b["side"], "pin": b["pin"]} for b in plan["blocks"]},
            "final": dict(plan["final"])}


def pin_block(existing, block_id, pin):
    """A copy of the stored blocks with one block pinned to 'train' or 'val', or unpinned (None)."""
    out = {k: dict(v) for k, v in (existing or {}).items()}
    if block_id in out:
        out[block_id]["pin"] = pin if pin in SIDES else None
        if pin in SIDES:
            out[block_id]["side"] = pin
    return out
