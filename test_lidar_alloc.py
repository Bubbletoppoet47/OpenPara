"""lidar_data.allocate_frames: how the LiDAR network's pictures are given to training and to scoring.  Whole recordings are held out so that about a share of the pictures is held out
(closest of many seeded tries, the same seed the same choice), recordings marked by hand stay where they were marked, then each side keeps only every Nth picture of each recording
(a stride of 11 keeps one in eleven, ten left out between).  A single recording holds out its last part with a gap before it.  Never a picture on both sides, never nothing to train on.
Also: the words the window shows (allocation_text, recording_now_text) and the manifest-only listing the table of recordings is made from (listed_frames, recordings_of).
What this cannot show: the window (test_trainer_lidar_qt.py) or a real run (test_wb_trainer_supply.py)."""
import os
import sys
import random

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "addons_src", "trainer"))
import lidar_data as ld  # noqa: E402

F = ld.Frame


def ok(cond, msg):
    assert cond, msg
    print("ok:", msg, flush=True)


def make(sizes):
    out = []
    for name, n in sizes.items():
        for i in range(n):
            out.append(F(f"{name}_{i:04d}", name, i, "", "", 0, 0, 0, i % 4 == 0))
    return out


def count(assign, side, frames=None):
    return sum(1 for v in assign.values() if v == side)


SIZES = {"a": 500, "b": 300, "c": 100, "d": 50, "e": 50}
fr = make(SIZES)

# ---------------------------------------------------------------- the recordings, by share
a, info = ld.allocate_frames(fr, 0.2, 1)
ok(sorted(info["val_sessions"]) == ["c", "d", "e"] and info["share_got"] == 0.2 and count(a, "val") == 200 and count(a, "train") == 800 and not info["note"],
   "20 % of 1000: the recordings that come exactly to 200 pictures are held out whole (the closest of many tries, not the first that fits)")
ok(all(a[f.id] == ("val" if f.session in info["val_sessions"] else "train") for f in fr) and set(a) == {f.id for f in fr}, "every picture is on one side, and a recording is whole on its side")
a2, info2 = ld.allocate_frames(fr, 0.2, 1)
ok(a2 == a, "the same seed on the same data gives the same choice")
shuffled = list(fr)
random.Random(3).shuffle(shuffled)
ok(ld.allocate_frames(shuffled, 0.2, 1)[0] == a, "and the order the frames are given in does not matter")
many = make({f"r{k:02d}": 20 + 7 * (k % 5) for k in range(20)})
picks = {tuple(ld.allocate_frames(many, 0.2, s)[1]["val_sessions"]) for s in range(12)}
ok(len(picks) > 1, "another seed can hold out other recordings (when more than one way comes close)")
got = [ld.allocate_frames(many, 0.2, s)[1]["share_got"] for s in range(12)]
ok(all(abs(g - 0.2) < 0.05 for g in got), f"with many recordings it comes close to the share: {[round(g, 3) for g in got]}")
tiny_share = ld.allocate_frames(fr, 0.05, 0)[1]
ok(len(tiny_share["val_sessions"]) == 1 and tiny_share["val_sessions"][0] in ("d", "e") and not tiny_share["note"], f"5 % of 1000 is 50: a recording of 50 is held out ({tiny_share['val_sessions']})")
big = {"x": 900, "y": 60, "z": 40}
ai, ii = ld.allocate_frames(make(big), 0.01, 0)
ok(ii["val_sessions"] == ["z"] and "the smallest recording, z, is already more than the 1 % asked for" in ii["note"], f"when every recording is more than the share, the smallest is held out, and the words say so: {ii['note']}")
al, il = ld.allocate_frames(make({"x": 700, "y": 300}), 0.2, 0)
ok(il["val_sessions"] == ["y"] and "asked for 20 % held out, got 30.0 %" in il["note"], f"a share that cannot be met is said in words: {il['note']}")

# ---------------------------------------------------------------- marks by hand
ap, ip = ld.allocate_frames(fr, 0.2, 1, pins={"a": "val"})
ok(ip["val_sessions"] == ["a"] and count(ap, "val") == 500 and "got 50.0 %" in ip["note"], "a recording marked Validation is held out, and it already makes (more than) the share: nothing else is added")
at, it = ld.allocate_frames(fr, 0.2, 1, pins={"c": "train", "d": "train", "e": "train", "b": "val"})
ok(it["val_sessions"] == ["b"] and count(at, "val") == 300, "marks Training keep a recording from being picked")
auto, ia = ld.allocate_frames(fr, 0.2, 1, pins={"a": "auto", "zzz": "val", "b": "banana"})
ok(auto == a and ia["val_sessions"] == info["val_sessions"], "'auto', a name that is not there and a mark that is not a mark change nothing")
av, iv = ld.allocate_frames(fr, 0.2, 1, pins={k: "val" for k in SIZES})
ok(count(av, "train") > 0 and len(iv["val_sessions"]) == 4 and "last one trains anyway" in iv["note"], "every recording marked Validation: one trains anyway, and the words say so")
an, inn = ld.allocate_frames(fr, 0.2, 1, pins={k: "train" for k in SIZES})
ok(count(an, "val") == 0 and inn["val_sessions"] == [], "every recording marked Training: nothing is held out (the Trainer then refuses the run in words)")

# ---------------------------------------------------------------- the strides
a11, i11 = ld.allocate_frames(fr, 0.2, 1, 11, 11)
exp_val = sum(-(-SIZES[s] // 11) for s in i11["val_sessions"])
exp_train = sum(-(-SIZES[s] // 11) for s in SIZES if s not in i11["val_sessions"])
ok(i11["train"] == exp_train == 46 + 28 and i11["val"] == exp_val == 10 + 5 + 5 and i11["skip"] == 1000 - exp_train - exp_val, f"one in 11: {i11['train']} train, {i11['val']} score, {i11['skip']} left out")
used = sorted(int(f.id.split("_")[1]) for f in fr if f.session == "a" and a11[f.id] == "train")
ok(used == list(range(0, 500, 11)), "of a recording the 1st picture, then every 11th (in the order they were recorded)")
as_, is_ = ld.allocate_frames(fr, 0.2, 1, 11, 2)
ok(is_["train"] == 74 and is_["val"] == 25 + 25 + 50 and is_["val_stride"] == 2, "the two sides have a stride each (training 1 in 11, scoring 1 in 2)")
ok(not {k for k, v in a11.items() if v in ("train", "val")} & {k for k, v in a11.items() if v == "skip"}, "a picture left out by the stride is on neither side")
a1, i1 = ld.allocate_frames(fr, 0.2, 1, 1, 1)
ok(i1["skip"] == 0 and a1 == a, "a stride of 1 uses every picture: nothing changes")
for bad in (0, -4, None, "x", 0.2):
    ab, ib = ld.allocate_frames(fr, 0.2, 1, bad, bad)
    ok(ib["train_stride"] == 1 and ib["val_stride"] == 1 and ab == a, f"a stride of {bad!r} is 1")
ok(ld.stride_of(2.6) == 3 and ld.stride_of("7") == 7 and ld.stride_of(10 ** 9) == 100000, "a stride is a whole number from 1 to 100,000")
huge, ih = ld.allocate_frames(fr, 0.2, 1, 5000, 5000)
ok(ih["train"] == 2 and ih["val"] == 3, "a stride longer than a recording keeps its first picture (one per recording)")

# ---------------------------------------------------------------- one recording
a1r, i1r = ld.allocate_frames(make({"only": 100}), 0.2, 0)
ok(i1r["mode_used"] == "blocks" and count(a1r, "val") == 20 and count(a1r, "gap") == 10 and count(a1r, "train") == 70 and "only one recording" in i1r["note"], f"one recording: its last 20 are held out, 10 left out before them: {i1r['note']}")
ids = [f"only_{i:04d}" for i in range(100)]
ok([a1r[i] for i in ids[:70]] == ["train"] * 70 and [a1r[i] for i in ids[70:80]] == ["gap"] * 10 and [a1r[i] for i in ids[80:]] == ["val"] * 20, "the order is training, the gap, then the held-out part")
a1s, i1s = ld.allocate_frames(make({"only": 100}), 0.2, 0, 5, 5)
ok(i1s["train"] == 14 and i1s["val"] == 4 and i1s["gap"] == 10, "the strides apply to the two parts of it")
ok(ld.allocate_frames(make({"only": 1}), 0.2, 0)[1]["val"] == 0 and count(ld.allocate_frames(make({"only": 1}), 0.2, 0)[0], "train") == 1, "one picture: it trains")
two = ld.allocate_frames(make({"only": 2}), 0.5, 0)[0]
ok(sorted(two.values()) == ["train", "val"], "two pictures: one trains, one is held out")
sm = ld.allocate_frames(make({"only": 12}), 0.2, 0)[0]
ok(count(sm, "train") >= 1 and count(sm, "val") >= 1, "a short recording keeps something on each side (the gap does not eat the training side)")
ok(ld.allocate_frames([], 0.2, 0) == ({}, ld.allocate_frames([], 0.2, 0)[1]) and ld.allocate_frames([], 0.2, 0)[1]["train"] == 0, "no frames: nothing")

# ---------------------------------------------------------------- the words
t = ld.allocation_text(i11)
ok("recordings held out (" in t and "Used: 74 to train on (one picture in 11) and 20 to score on (one picture in 11)." in t, f"the words: {t}")
ok("every picture" in ld.allocation_text(info) and ld.allocation_text({}) == "" and ld.allocation_text({"frames": 0}) == "", "stride 1 reads 'every picture'; nothing to say for nothing")
ok("only one recording" in ld.allocation_text(i1r) and "left out between them" in ld.allocation_text(i1r), "a single recording's note and gap are in the words")
rows = [{"session_id": "a", "samples": 500, "goes": "train"}, {"session_id": "c", "samples": 100, "goes": "val"}]
ok(ld.recording_now_text(rows[0], i11) == "Training: 46 used" and ld.recording_now_text(rows[1], is_) == "Validation: 50 used" and ld.recording_now_text(rows[0], i1r).startswith("Trains"), "what a recording comes to, for the table")

# ---------------------------------------------------------------- the manifest-only listing
class Data:
    manifest = {"images": {
        "s1_0": {"session_id": "s1", "sample_index": 1, "has_depth": True, "annotated": True, "width": 8, "height": 6},
        "s1_1": {"session_id": "s1", "sample_index": 0, "has_depth": True},
        "s1_2": {"session_id": "s1", "sample_index": 2, "has_depth": False},                     # no depth image: not a LiDAR frame
        "s2_0": {"source_name": "named", "sample_index": 0, "has_depth": True, "quarter_turns_cw": 1},
    }}
lf = ld.listed_frames(Data)
ok([f.id for f in lf] == ["s2_0", "s1_1", "s1_0"], f"listed in the order of (recording, number), the recording being its session or else its source name: {[f.id for f in lf]}")
ok(all(f.image == "" and f.depth == "" for f in lf) and lf[2].annotated and lf[0].turns == 1 and lf[2].width == 8, "no file is looked for: the paths are empty; the flags and sizes are the manifest's")
rec = ld.recordings_of(lf)
ok(rec == [{"session": "named", "frames": 1, "annotated": 0}, {"session": "s1", "frames": 2, "annotated": 1}], f"one row per recording: {rec}")
print("OK test_lidar_alloc", flush=True)
