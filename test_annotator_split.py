"""The automatic split in blocks, in the project (annotator_core.Project): who is training, validation or left out, and everything that has to follow.

What it checks: a project with no split behaves as before (a set held out whole is validation, the rest trains); a set put in the split trains until a plan is applied; the plan from the project
reads the boxes and distances and is not written until it is applied; once applied every picture is training, validation or left out (the gap), the lists the Trainer's export writes hold no
picture of the gap, and validation and gap pictures have no distorted copies (copies of pictures that went to validation are deleted at once); the per-class counts agree with the sides;
a picture annotated later waits (pending) until the split is updated and then joins a new block without moving the old ones; a pin holds; renaming a set renames its blocks and decisions,
deleting a set or a picture forgets them; setting a set back to training or to validation takes it out of the split; the project file round-trips; ending the split puts everything back.
python test_annotator_split.py"""
import os
import sys
import tempfile
import json

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
ANN = os.path.join(HERE, "addons_src", "annotator", "app")
sys.path.insert(0, ANN)
import numpy as np
import cv2
import annotator_core as ac
import dataset_split as dsp

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


W, H = 64, 48


def video(name, frames):
    path = os.path.join(TMP, name + ".mp4")
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 10, (W, H))
    rnd = np.random.RandomState(abs(hash(name)) % 1000)
    for k in range(frames):
        im = np.full((H, W, 3), (40 + k % 50, 90, 140), np.uint8)
        im[rnd.randint(0, H - 8):, rnd.randint(0, W - 8):] = (200, 30 + k % 90, 60)
        vw.write(im)
    vw.release()
    return path


def make_project(sizes, annotate=0.85, seed=0):
    root = os.path.join(TMP, f"p{len(os.listdir(TMP))}.annotator")
    os.makedirs(root)
    P = ac.Project(root)
    for c in ("person", "vehicle", "pole"):
        P.add_class(c)
    rnd = np.random.RandomState(seed)
    for si, n in enumerate(sizes):
        res = P.import_video(video(f"v{si}_{len(sizes)}_{n}", n), stride=1, session_name=f"20261128_1{si}0000")
        ids = sorted(res["new_ids"])
        for k, i in enumerate(ids):
            if rnd.rand() < annotate:
                boxes, picks = [], []
                for _b in range(rnd.choice([1, 1, 2, 3])):
                    c = int(rnd.choice([0, 1, 2], p=[0.6, 0.3, 0.1]))
                    boxes.append((c, 0.5, 0.5, 0.25, 0.4))
                    picks.append({"distance_m": float(rnd.choice([1.5, 3, 4, 7, 9, 12, 25])), "u": 10, "v": 10} if rnd.rand() < 0.7 else None)
                P.set_boxes(i, boxes, picks)
    P.save_manifest()
    return P


def sides(P):
    out = {"train": 0, "val": 0, "unused": 0}
    for i in P.list_images():
        if P.is_annotated(i):
            out[P.split_side(i)] += 1
    return out


# ---- 1. no split: as before
P = make_project([70, 50])
a, b = [r["session_id"] for r in P.session_summary()]
n_ann = sum(1 for i in P.list_images() if P.is_annotated(i))
ok(sides(P) == {"train": n_ann, "val": 0, "unused": 0} and all(r["role"] == "train" for r in P.session_summary()), "no split: every picture trains and every set says 'train'")
P.set_session_role(b, "val")
ok(P.session_role(b) == "val" and all(P.is_val_image(i) == (P.manifest["images"][i]["session_id"] == b) for i in P.list_images()), "a set held out whole is validation, as before")
P.set_session_role(b, "train")
ok(P.session_role(b) == "train" and not any(P.is_val_image(i) for i in P.list_images()), "and goes back to training")
try:
    P.set_session_role(b, "banana")
    ok(False, "a wrong role is refused")
except ValueError:
    ok(True, "a wrong role is refused")

# ---- 2. a set in the split trains until a plan is applied
P.set_session_role(a, "split")
P.set_session_role(b, "split")
ok(P.session_role(a) == "split" and sorted(P.split_sets()) == sorted([a, b]), "a set can be put in the split")
ok(sides(P)["val"] == 0 and sides(P)["unused"] == 0, "until a plan is applied its pictures train")

# ---- 3. the plan reads the boxes, writes nothing
before = json.dumps(P.manifest, sort_keys=True, default=list)
plan = P.split_plan({"block": 10, "gap": 2, "share": 0.25, "seed": 3})
ok(json.dumps(P.manifest, sort_keys=True, default=list) == before, "making a plan writes nothing")
ok(plan["pictures"]["train"] + plan["pictures"]["val"] + plan["pictures"]["unused"] == n_ann, "the plan holds every annotated picture once")
ok(plan["names"][0] == "pictures" and plan["stats"]["total"][0] == n_ann, "and its totals are read from the project")
nb = sum(1 for i in P.list_images() if P.is_annotated(i) for _b in P.get_boxes(i))
ok(abs(sum(plan["stats"]["total"][1:4]) - nb) < 1e-6, f"the boxes per class add up to the boxes in the project ({nb})")
inputs = P.split_inputs()
plan2 = P.split_plan({"block": 10, "gap": 2, "share": 0.25, "seed": 3}, inputs=inputs)
ok(plan2["final"] == plan["final"], "a plan made from the inputs already read is the same")

# ---- 4. apply
removed0 = P.ensure_all_distortions(2)
n_variants = sum(len(v) for v in P.manifest["distortions"].values())
removed = P.apply_split(plan)
s = sides(P)
ok(s["val"] == plan["pictures"]["val"] and s["unused"] == plan["pictures"]["unused"] and s["train"] == plan["pictures"]["train"], f"after apply the sides are the plan's: {s}")
ok(s["val"] > 0 and s["unused"] > 0, "there is validation and there is a gap")
ok(all((P.split_side(i) == "train") == bool(v) for i, v in P.manifest["distortions"].items()), "no validation or gap picture keeps distorted copies")
ok(removed > 0 and removed == n_variants - sum(len(v) for v in P.manifest["distortions"].values()), f"{removed} copies of pictures that left training were removed, and the count says so")
ok(all(not os.path.exists(os.path.join(P.dist_images_dir, f"{i}_dist{k}.jpg")) for i in P.list_images() if P.is_annotated(i) and P.split_side(i) != "train" for k in range(1, 3)), "and their files are gone")
P2 = ac.Project(P.root)
ok(sides(P2) == s and P2.split_settings() == plan["settings"] and sorted(P2.split_sets()) == sorted([a, b]), "the split is in the project file: a project opened again has it")

# ---- 5. stats and export agree with the sides
st = P.train_class_stats()
ok(sum(c["val"] for c in st) == sum(len(P.get_boxes(i)) for i in P.list_images() if P.is_annotated(i) and P.split_side(i) == "val"), "boxes per class on the validation side agree with the sides")
ok(sum(c["train"] for c in st) == sum(len(P.get_boxes(i)) for i in P.list_images() if P.is_annotated(i) and P.split_side(i) == "train"), "and on the training side (the gap is in neither)")
res = P.export_dataset(include_distortions=True, ensure_distortions=True, distortion_count=2)
train_txt = open(os.path.join(P.root, "train.txt")).read().split()
val_txt = open(os.path.join(P.root, "val.txt")).read().split()
names = lambda L: {os.path.splitext(os.path.basename(x))[0] for x in L}
gap_ids = {i for i in P.list_images() if P.is_annotated(i) and P.split_side(i) == "unused"}
val_ids = {i for i in P.list_images() if P.is_annotated(i) and P.split_side(i) == "val"}
ok(not (names(train_txt) | names(val_txt)) & gap_ids, "no picture of the gap is in train.txt or val.txt")
ok(names(val_txt) == val_ids, "val.txt holds the validation pictures, and no copies")
ok(res["n_unused"] == len(gap_ids) and res["val_count"] == len(val_ids), "the export says how many pictures it left out")
ok(not any("_dist" in x for x in val_txt) and any("_dist" in x for x in train_txt), "distorted copies are in train.txt only")
rows = open(os.path.join(P.root, "distances.csv")).read().splitlines()[1:]
ok(not any(r.split(",")[1] in gap_ids for r in rows), "distances.csv has no row from the gap")

# ---- 6. pictures annotated later
idle = next(i for i in P.list_images() if not P.is_annotated(i) and P.manifest["images"][i]["session_id"] == a)
blk_of = next(b for b in P.split_blocks().values() if idle in b["images"])
P.set_boxes(idle, [(0, 0.5, 0.5, 0.2, 0.3)], [{"distance_m": 4.0, "u": 1, "v": 1}])
want = {"val": "val", "train": "train"}[blk_of["side"]] if any(i != idle and P.is_annotated(i) for i in blk_of["images"]) else None
ok(want is None or P.split_side(idle) in (want, "unused"), "a picture annotated inside a block that is decided joins that block's side")
ok(P.split_pending() == 0, "and is not pending")
res_new = P.import_video(video("later", 45), stride=1, session_name="20261128_200000")
new_ids = sorted(res_new["new_ids"])
for k, i in enumerate(new_ids):
    P.set_boxes(i, [(0, 0.5, 0.5, 0.25, 0.4)], [{"distance_m": 2.0 + k % 9, "u": 3, "v": 3}])
P.set_session_role("20261128_200000", "split")
ok(P.split_pending() == len(new_ids), f"pictures of a new set in the split are pending ({P.split_pending()})")
old_sides = {i: P.split_side(i) for i in P.list_images() if i not in new_ids}
up = P.split_plan()
ok(sum(b["new"] for b in up["blocks"]) >= 4 and all(not b["new"] or b["set"] == "20261128_200000" for b in up["blocks"]), "the update makes new blocks for the new set only")
P.apply_split(up)
ok(P.split_pending() == 0, "after the update nothing is pending")
ok(all(old_sides[i] == P.split_side(i) for i in old_sides), "and no picture decided before has moved")
ok(any(P.split_side(i) == "val" for i in new_ids), "the new set has validation pictures now")

# ---- 7. pins
blk = next(k for k, b in P.split_blocks().items() if b["side"] == "train" and any(P.is_annotated(i) for i in b["images"]))
P.pin_split_block(blk, "val")
pp = P.split_plan(mode="redo", settings={"seed": 77})
ok(next(b for b in pp["blocks"] if b["id"] == blk)["side"] == "val", "a pinned block stays validation when everything is decided again")
try:
    P.pin_split_block("nope:1", "val")
    ok(False, "pinning a block that is not there is refused")
except ValueError:
    ok(True, "pinning a block that is not there is refused")
kept = dict(P._split_state()["settings"])
ok(P.split_plan(mode="redo", settings={"seed": 5})["settings"]["block"] == kept["block"], "a plan asked for with only a new seed keeps the block size, gap and share that are kept")
r5 = P.split_plan(mode="redo", settings={"block": 5, "gap": 1})
ok(r5["settings"]["block"] == 5 and max(len(b["images"]) for b in r5["blocks"]) < 10 and len(r5["blocks"]) > len(P.split_blocks()), "redo with a smaller block size cuts the sets in smaller blocks")
ok(P.split_plan()["settings"] == kept, "asking for a plan writes nothing: the kept settings are still the ones from before")
P.pin_split_block(blk, None)
keyb = tuple(P.split_blocks()[blk]["images"])
wp = P.split_plan(mode="update", pins={keyb: "val"})
ok(next(b for b in wp["blocks"] if b["id"] == blk)["side"] == "val" and P.split_blocks()[blk]["pin"] is None, "a pin passed with the request counts in the plan and is not stored")

# ---- 8. rename, delete picture, delete set
old_blocks = P.split_blocks()
old_final = dict(P._split_state()["final"])
res = P.rename_session(a, "20261128_999999")
ren = P.split_blocks()
ok(not any(k.startswith(a + ":") for k in ren) and any(k.startswith("20261128_999999:") for k in ren), "renaming a set renames its blocks")
ok(all(b["set"] == "20261128_999999" for k, b in ren.items() if k.startswith("20261128_999999:")), "and their set name")
ok(all(res["id_map"][i] in P.manifest["images"] for i in res["id_map"]), "the pictures are renamed")
ok(sum(1 for v in P._split_state()["final"].values() if v == "val") == sum(1 for v in old_final.values() if v == "val"), "and what the split decided follows the new picture names")
ok(sides(P)["val"] == sum(1 for i in P.list_images() if P.is_annotated(i) and P.split_side(i) == "val") and P.session_role("20261128_999999") == "split", "the renamed set is still in the split")
victim = next(i for i in P.list_images() if P.split_side(i) == "val")
P.delete_image(victim)
ok(victim not in P._split_state()["final"], "deleting a picture forgets its decision")
P.delete_session("20261128_999999")
ok("20261128_999999" not in P.split_sets() and not any(b["set"] == "20261128_999999" for b in P.split_blocks().values()), "deleting a set takes its blocks out of the split")
ok(all(i not in P._split_state()["final"] for i in res["id_map"].values()), "and its decisions")

# ---- 9. a set out of the split
P3 = make_project([60, 60], seed=4)
c, d = [r["session_id"] for r in P3.session_summary()]
for s_ in (c, d):
    P3.set_session_role(s_, "split")
P3.apply_split(P3.split_plan({"block": 10, "gap": 2, "share": 0.3, "seed": 1}))
ok(sides(P3)["val"] > 0, "two sets split")
P3.set_session_role(c, "val")
ok(P3.session_role(c) == "val" and all(P3.is_val_image(i) for i in P3.list_images() if P3.manifest["images"][i]["session_id"] == c and P3.is_annotated(i)), "a set then held out whole is all validation")
ok(P3.split_sets() == [d] and not any(b["set"] == c for b in P3.split_blocks().values()), "and is out of the split")
P3.set_session_role(d, "train")
ok(P3.split_sets() == [] and sides(P3)["unused"] == 0 and not any(P3.is_val_image(i) for i in P3.list_images() if P3.manifest["images"][i]["session_id"] == d), "a set back to training is out of the split and nothing of it is left out")

# ---- 10. a set already validation stays out of the plan's sets and counts in the share
P4 = make_project([80, 80, 80], seed=6)
x, y, z = [r["session_id"] for r in P4.session_summary()]
P4.set_session_role(z, "val")
for s_ in (x, y):
    P4.set_session_role(s_, "split")
pl = P4.split_plan({"block": 10, "gap": 0, "share": 0.2, "seed": 1})
ok(set(pl["sets"]) == {x, y}, "the plan holds the sets that are in the split, not the one held out whole")
P4.apply_split(pl)
ok(P4.session_role(z) == "val" and sides(P4)["val"] >= sum(1 for i in P4.list_images() if P4.manifest["images"][i]["session_id"] == z and P4.is_annotated(i)), "the set held out whole is still validation, and counts")
added = pl["pictures"]["val"]
ok(added <= 25, f"a set held out whole already is above the share, so the plan adds hardly any validation ({added} pictures)")

# ---- 11. end the split
P4.clear_split()
ok(P4.split_sets() == [] and sides(P4)["unused"] == 0 and P4.session_role(z) == "val" and P4.session_role(x) == "train", "ending the split puts the sets back to training; the one held out whole stays validation")

# ---- 12. an old project file (no 'split' key) opens
P5 = make_project([30])
m = json.load(open(P5.manifest_path))
m.pop("split", None)
json.dump(m, open(P5.manifest_path, "w"))
P5b = ac.Project(P5.root)
ok(P5b.split_sets() == [] and sides(P5b)["val"] == 0, "a project file from before the split opens, with no split")

print("FAILED: " + "; ".join(FAILS) if FAILS else "annotator split: all passed")
sys.exit(1 if FAILS else 0)
