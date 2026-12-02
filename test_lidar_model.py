import faulthandler; faulthandler.dump_traceback_later(120, exit=True)
"""lidar_model.py: the .oplm file a trained LiDAR network is kept in.  A zip of header.json (text) and weights.pt (bytes).  Written and read here with the standard library only: no
PyTorch, no numpy.  A file that is not one (a text file, a zip of something else, a header of another kind, a header that cannot be used) is answered with None and never raises, and
the Trainer's list of distance models shows the files that are and leaves out the files that are not."""
import json
import os
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(HERE) == "tests":
    HERE = os.path.dirname(HERE)
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
sys.path.insert(0, os.path.join(ADD, "trainer"))
import lidar_model as lm
import trainer_core as tc

TMP = tempfile.mkdtemp()


def ok(msg):
    print("ok:", msg, flush=True)


def raises(fn, *exc):
    try:
        fn()
    except exc:
        return True
    return False


CAM = {"image_size": [1280, 720], "camera_matrix": [[950.0, 0, 640.0], [0, 950.0, 360.0], [0, 0, 1]], "warnings": [], "consistent": True}
SC = {"dist_median_err": 0.123, "dist_within_20": 0.71, "dist_mae_m": 1.9}
BINS = [{"lo": 0, "hi": 5, "n": 100, "median_rel": 0.08}]
BASE = [{"method": "nearest dot", "keep": 1.0, "median_rel": 0.2}]
H = lm.make_header("s", (320, 180), (1280, 720), 40.0, 0.3, camera=CAM, params=1234567, scores=SC, by_range=BINS, baseline=BASE, trained={"trainer": "unit", "epochs": 5}, created=1700000000.0)
WEIGHTS = bytes(range(256)) * 40

# ---- the header
assert H["format"] == lm.FORMAT == "opara-lidar-net-v1" and H["family"] == lm.FAMILY == "lidar_net" and H["coords"] is True
assert H["input"] == [320, 180] and H["native_size"] == [1280, 720] and H["range_m"] == 40.0 and H["dmin"] == 0.3 and H["params"] == 1234567 and H["created"] == 1700000000.0
json.dumps(H)                                                       # (plain data: json can write it)
nothing = lm.make_header("n", (64, 48), (64, 48), 30, 0.3)
assert nothing["scores"] == {} and nothing["by_range"] == [] and nothing["baseline"] == [] and nothing["trained"] == {} and nothing["params"] is None and nothing["camera"] is None
ok("a header is plain data with the format, the family, the picture the network is fed, the range and the camera")

# ---- write and read
path = lm.write(os.path.join(TMP, "deep", "folder", "net" + lm.EXT), H, WEIGHTS)
assert path.endswith(".oplm") and os.path.isfile(path), "the folder that was not there is made"
assert not os.path.exists(path + ".part"), "no temporary file is left"
with zipfile.ZipFile(path) as z:
    assert sorted(z.namelist()) == ["header.json", "weights.pt"], z.namelist()
    text = z.read("header.json").decode("utf-8")
assert json.loads(text)["range_m"] == 40.0, "the header is text: readable without the weights and without torch"
assert lm.read_weights(path) == WEIGHTS, "the weights come back byte for byte"
h = lm.read_header(path)
assert h and h["size"] == "s" and h["input"] == [320, 180] and h["range_m"] == 40.0 and h["dmin"] == 0.3 and h["native_size"] == [1280, 720]
assert h["scores"] == SC and h["by_range"] == BINS and h["baseline"] == BASE and h["trained"] == {"trainer": "unit", "epochs": 5} and h["camera"]["image_size"] == [1280, 720]
assert h["id"] == "net", "the id is the file's name when the header has none"
assert set(h) == set(lm.KEYS), "only the known keys come back"
ok("a file is written whole (a folder made, no .part left), the header reads back without the weights and the weights byte for byte")

again = lm.write(path, dict(H, size="m"), b"other")
assert again == path and lm.read_header(path)["size"] == "m" and lm.read_weights(path) == b"other", "writing over a file replaces it whole"
ok("writing over an existing file replaces it")

assert raises(lambda: lm.write(os.path.join(TMP, "bad.oplm"), {"format": "something else"}, b"x"), ValueError)
assert raises(lambda: lm.write(os.path.join(TMP, "bad.oplm"), {}, b"x"), ValueError)
assert not os.path.exists(os.path.join(TMP, "bad.oplm")) and not os.path.exists(os.path.join(TMP, "bad.oplm.part")), "a refused header leaves no file"
ok("a header that is not this format is refused and leaves nothing behind")

# ---- files that are not .oplm files
open(os.path.join(TMP, "notes.oplm"), "w").write("this is text, not a zip")
open(os.path.join(TMP, "empty.oplm"), "wb").close()
with open(path, "rb") as f:
    whole = f.read()
open(os.path.join(TMP, "cut.oplm"), "wb").write(whole[: len(whole) // 2])


def zip_of(name, members):
    p = os.path.join(TMP, name)
    with zipfile.ZipFile(p, "w") as z:
        for k, v in members.items():
            z.writestr(k, v)
    return p


cases = {
    "a text file": os.path.join(TMP, "notes.oplm"), "an empty file": os.path.join(TMP, "empty.oplm"), "a file cut in half": os.path.join(TMP, "cut.oplm"),
    "a file that is not there": os.path.join(TMP, "gone.oplm"), "a folder": TMP,
    "a zip without a header": zip_of("nohead.oplm", {"weights.pt": b"x"}),
    "a zip without weights": zip_of("noweights.oplm", {"header.json": json.dumps(H)}),
    "a header that is not json": zip_of("badjson.oplm", {"header.json": "{not json", "weights.pt": b"x"}),
    "a header that is a list": zip_of("list.oplm", {"header.json": "[1, 2]", "weights.pt": b"x"}),
    "a header in another format": zip_of("other.oplm", {"header.json": json.dumps(dict(H, format="opara-distance-model-v1")), "weights.pt": b"x"}),
    "a header with no range": zip_of("norange.oplm", {"header.json": json.dumps({k: v for k, v in H.items() if k != "range_m"}), "weights.pt": b"x"}),
    "a header with a range of zero": zip_of("zero.oplm", {"header.json": json.dumps(dict(H, range_m=0)), "weights.pt": b"x"}),
    "a header with a range that is a word": zip_of("word.oplm", {"header.json": json.dumps(dict(H, range_m="far")), "weights.pt": b"x"}),
    "a header whose input is one number": zip_of("input.oplm", {"header.json": json.dumps(dict(H, input=[320])), "weights.pt": b"x"}),
    "a header that is not utf-8": zip_of("bytes.oplm", {"header.json": b"\xff\xfe\x00bad", "weights.pt": b"x"}),
}
for what, p in cases.items():
    assert lm.read_header(p) is None, f"{what} is not a LiDAR network"
ok(f"{len(cases)} kinds of file that are not LiDAR networks are answered with None and never raise")

assert lm.describe(None) == "" and lm.describe({}) == ""
line = lm.describe(h)
assert "Small" in line and "320 x 180" in line and "40 m" in line and "12.3 %" in line, line
line = lm.describe(lm.read_header(lm.write(os.path.join(TMP, "n.oplm"), nothing, b"w")))
assert "Nano" in line and "30 m" in line and "median error" not in line, "a network with no scores does not claim an error: " + line
assert lm.camera_text(h) == "1280 x 720 pixels, focal length about 950 pixels", lm.camera_text(h)
assert lm.camera_text(nothing) == "64 x 48 pixels, camera matrix not recorded", lm.camera_text(nothing)
assert lm.camera_text(None) == "an unknown picture size, camera matrix not recorded", lm.camera_text(None)
ok("describe and camera_text say what a network is in a line, and claim no error that was never measured")

# ---- the head: what the network answers with
assert H["head"] is None and nothing["head"] is None, "a header made without a head says the network answers with one number per cell"
bins_head = {"type": "bins", "bins": 48, "softness": 0.15}
Hb = lm.make_header("s", (320, 180), (1280, 720), 40.0, 0.3, scores=SC, head=bins_head)
assert Hb["head"] == bins_head
json.dumps(Hb)
pb = lm.write(os.path.join(TMP, "bins.oplm"), Hb, b"w")
assert lm.read_header(pb)["head"] == bins_head, "the head is kept in the file and read back without the weights"
assert lm.read_header(path)["head"] is None
old_header = {k: v for k, v in H.items() if k != "head"}                              # a file made before the head existed has no such key at all
assert "head" not in old_header
po = lm.write(os.path.join(TMP, "old_style.oplm"), old_header, b"w")
ho = lm.read_header(po)
assert ho is not None and ho["head"] is None and set(ho) == set(lm.KEYS) and ho["size"] == "s" and ho["range_m"] == 40.0, "an old file is still a network file, with one number per cell"
assert "distance ranges" not in lm.describe(ho) and "answers with 48 distance ranges" in lm.describe(lm.read_header(pb)), (lm.describe(ho), lm.describe(lm.read_header(pb)))
ok("the head is None for every file made before it existed, and a bins head is kept in the file and named in the one-line description")

# ---- the Trainer's list of distance models
models = os.path.join(TMP, "models")
dist = os.path.join(models, "Distance")
os.makedirs(dist)
lm.write(os.path.join(dist, "old.oplm"), dict(H, created=1700000000.0), b"a")
lm.write(os.path.join(dist, "new.oplm"), dict(H, size="l", created=1800000000.0, trained={"trainer": "me"}), b"b")
open(os.path.join(dist, "junk.oplm"), "w").write("not a zip")
open(os.path.join(dist, "readme.txt"), "w").write("not a model")
vs = tc.list_distance_versions(models)
assert [v["file"] for v in vs] == ["new.oplm", "old.oplm"], [v["file"] for v in vs]
v = vs[0]
assert v["family"] == "lidar_net" and v["size"] == "l" and v["pickled"] is False and v["classes"] is None and v["bands"] is None and v["kind"] == "distance" and v["trainer"] == "me"
assert v["info"]["range_m"] == 40.0 and v["info"]["input"] == [320, 180] and v["scores"] == SC and v["header"]["format"] == lm.FORMAT
assert tc.is_distance_file("x/Net.OPLM") and tc.is_distance_file("a.opdm") and not tc.is_distance_file("a.pt") and not tc.is_distance_file("a.oplm.txt")
assert tc.read_distance_header(os.path.join(dist, "new.oplm"))["size"] == "l" and tc.read_distance_header(os.path.join(dist, "junk.oplm")) is None
ok("the Trainer lists .oplm files with .opdm files, newest first, leaves out the files that are not models and never calls a network pickled")
print("lidar model ok")
