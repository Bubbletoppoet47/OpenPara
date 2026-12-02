import faulthandler; faulthandler.dump_traceback_later(240, exit=True)
"""The dataset zip with EVERYTHING in it: pictures nobody has annotated yet go in (with their depth image, with no boxes), so a whole recorded dataset can be saved or
moved before it is annotated.  No Qt here (the window's choice is in test_annotator_export_all_qt.py); Pillow and numpy only.

What it checks, on three made-up recordings imported into a real project (10 + 8 pictures, one without a depth image; three annotated, one an unreviewed AI draft):
the zip of annotated pictures only is as it always was (the old format, no "annotated" key in an entry); the zip of everything has all 18 pictures, 17 depth images, the
new format, entries with "annotated": false, the state "none" and no boxes (the AI draft's boxes stay home); importing it into an empty project gives 18 pictures of which
exactly 3 are annotated, the others in the to-do list with their depth, the recordings' names and sample numbers kept, and the Trainer's frames_of sees the 17 with depth; importing it again adds
nothing; a thinned project's zip and the full zip carry the same ids, so both together never double a picture; a picture you annotated is never made 'not annotated' by a zip that
holds it without annotations; the same pictures imported from the recordings (no ids yet) are matched by their bytes; a program that only knows the old format refuses the new
zip and still reads the old one; Publish to the shared folder still sends annotated pictures only; too little room refuses before anything is written; an error half way leaves
no half-made zip; the progress callback is called about 200 times at most and ends on the last picture.
python test_annotator_export_all.py"""
import json
import os
import shutil
import sys
import tempfile
import types
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ADD = os.path.join(HERE, "addons_src")
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
for p in (HERE, os.path.join(ADD, "trainer"), os.path.join(ADD, "annotator", "app")):
    sys.path.insert(0, p)
import numpy as np
from PIL import Image

import annotator_core as ac
import dataset_zip as dz
import share_zip as sz
import lidar_data as ld

FAILS = []
ME = {"id": "ian1", "name": "Ian"}
W, H = 64, 48


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def make_session(name, n, seed):
    folder = os.path.join(TMP, "raw", name)
    os.makedirs(os.path.join(folder, "images"))
    os.makedirs(os.path.join(folder, "depth"))
    g = np.random.default_rng(seed)
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(n):
        img = g.integers(0, 255, (H, W, 3)).astype(np.uint8)
        depth = np.zeros((H, W), np.uint16)
        v, u = np.nonzero(g.random((H, W)) < 0.1)
        depth[v, u] = g.integers(500, 20000, len(v)).astype(np.uint16)
        Image.fromarray(img).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=92)
        Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,{len(v)},{len(v)},1.0")
    with open(os.path.join(folder, "index.csv"), "w") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(folder, "meta.json"), "w") as f:
        json.dump({"image_size": [W, H], "camera_matrix": [[60, 0, W / 2], [0, 60, H / 2], [0, 0, 1]]}, f)
    return folder


def new_project(name):
    P = ac.Project(os.path.join(TMP, name))
    P.add_class("person")
    P.editor_id = ME["id"]
    return P


S1, S2 = "20261202_100000", "20261202_110000"
RAW1, RAW2 = make_session(S1, 10, 1), make_session(S2, 8, 2)
A = new_project("A.annotator")
A.import_gimble_session(RAW1)
A.import_gimble_session(RAW2)
gid = lambda s, k: f"gim_{s}_{k:06d}"
for k in (0, 1, 2):
    A.set_boxes(gid(S1, k), [(0, 0.5, 0.5, 0.2, 0.3)])
A.set_ai_predicted_boxes(gid(S1, 5), [(0, 0.4, 0.4, 0.1, 0.1)])
nodepth = gid(S2, 3)
os.remove(A.depth_path(nodepth))
A.manifest["images"][nodepth]["has_depth"] = False
A.save_manifest()
ok(len(A.manifest["images"]) == 18 and sum(A.is_annotated(i) for i in A.manifest["images"]) == 3 and A.is_ai_pending(gid(S1, 5)) and not A.is_annotated(gid(S1, 5)), "the made-up project: 18 pictures, 3 annotated, 1 AI draft, 1 without depth")
ok(len(sz.shareable_ids(A)) == 3 and len(sz.exportable_ids(A)) == 18 and all(sz.is_confirmed(A, i) for i in sz.shareable_ids(A)) and not sz.is_confirmed(A, gid(S1, 5)),
   "shareable = the 3 annotated ones; exportable = all 18; an AI draft is not confirmed")

# ---------------------------------------------------------------- annotated only: as it always was
z_ann = os.path.join(TMP, "ann.zip")
r = dz.export_zip(A, z_ann, ME)
idx = json.loads(zipfile.ZipFile(z_ann).read("index.json"))
ok(r["count"] == 3 and r["annotated"] == 3 and r["unannotated"] == 0 and r["with_depth"] == 3, f"annotated only: 3 pictures ({r})")
ok(idx["format"] == sz.FORMAT == "gimble-folder-v1" and all("annotated" not in e for e in idx["images"]), "annotated only: the old format, and no 'annotated' key in an entry (older programs read it as before)")

# ---------------------------------------------------------------- everything
z_all = os.path.join(TMP, "all.zip")
progress = []
r = dz.export_zip(A, z_all, ME, progress_cb=lambda d, t: progress.append((d, t)), everything=True)
zf = zipfile.ZipFile(z_all)
idx = json.loads(zf.read("index.json"))
names = zf.namelist()
ok(r["count"] == 18 and r["annotated"] == 3 and r["unannotated"] == 15 and r["with_depth"] == 17, f"everything: 18 pictures, 3 annotated, 15 not, 17 with depth ({r})")
ok(sum(n.startswith("images/") for n in names) == 18 and sum(n.startswith("depth/") for n in names) == 17 and "index.json" in names and not any(".part" in n for n in names), "the zip holds 18 pictures and 17 depth images")
ok(idx["format"] == sz.FORMAT_ALL == "gimble-folder-v2" and sz.FORMAT_ALL != sz.FORMAT, "a zip with pictures that are not annotated has the new format")
plain = [e for e in idx["images"] if e.get("annotated") is False]
real = [e for e in idx["images"] if "annotated" not in e]
ok(len(plain) == 15 and len(real) == 3 and all(e["state"] == sz.NONE_STATE and e["boxes"] == [] and e["distances"] == [] for e in plain), "15 entries say annotated false, state none, no boxes, no distances; the 3 others are ordinary entries")
ok(all(len(e["boxes"]) == 1 and e["state"] != sz.NONE_STATE for e in real), "the annotated entries keep their boxes and a real state")
draft = next(e for e in idx["images"] if e["sample_index"] == 5 and e["set"] == S1)
ok(draft["annotated"] is False and draft["boxes"] == [] and A.is_ai_pending(gid(S1, 5)) and A.get_boxes(gid(S1, 5)), "the AI draft goes in as a picture with no boxes; its draft stays in the project")
ok([(e["set"], e["sample_index"]) for e in idx["images"]] == sorted((e["set"], e["sample_index"]) for e in idx["images"]), "the entries are in the order of recording and sample")
ok(len({e["uid"] for e in idx["images"]}) == 18 and all(A.manifest["images"][i].get("uid") for i in A.manifest["images"]), "every picture has its own id (kept in the project, so the next export has the same ids)")

# ---------------------------------------------------------------- into an empty project
B = new_project("B.annotator")
plan = dz.plan_zip(B, z_all, tempfile.mkdtemp(), ME)
ok(len(plan["new"]) == 18 and not plan["conflicts"] and not plan["update"] and plan["new_classes"] == [], "the plan: 18 new pictures, nothing to ask")
rep = dz.apply_zip(B, plan, None, ME)
ok(rep["new"] == 18 and rep["new_unannotated"] == 15, f"imported: 18 new, 15 of them without boxes ({rep['new']}, {rep['new_unannotated']})")
ann_b = [i for i in B.manifest["images"] if B.is_annotated(i)]
ok(len(B.manifest["images"]) == 18 and len(ann_b) == 3 and all(len(B.get_boxes(i)) == 1 for i in ann_b), "18 pictures; exactly the 3 annotated ones are annotated, with their boxes")
un_b = [i for i in B.manifest["images"] if not B.is_annotated(i)]
ok(len(un_b) == 15 and all(not B.is_ai_pending(i) and B.get_boxes(i) == [] for i in un_b), "the other 15 are not annotated, no AI draft, no boxes (not 'confirmed, nothing in it')")
ok(all(os.path.exists(B.image_path(i)) and os.sep + "unannotated" + os.sep in B.image_path(i) for i in un_b) and all(os.sep + "annotated" + os.sep in B.image_path(i) for i in ann_b), "not-annotated pictures sit in images/unannotated, annotated ones in images/annotated")
ok(sum(B.has_depth(i) for i in B.manifest["images"]) == 17 and sum(1 for i in un_b if B.has_depth(i)) == 14, "17 pictures have their depth image again (14 of the not-annotated ones)")
ok({B.manifest["images"][i]["session_id"] for i in B.manifest["images"]} == {S1, S2}, "the recordings keep their names")
ok(sorted((B.manifest["images"][i]["session_id"], B.manifest["images"][i]["sample_index"]) for i in B.manifest["images"]) == [(S1, k) for k in range(10)] + [(S2, k) for k in range(8)], "and every picture its sample number")
same_bytes = all(open(B.image_path(next(j for j, m in B.manifest["images"].items() if m["session_id"] == info["session_id"] and m["sample_index"] == info["sample_index"])), "rb").read() == open(A.image_path(i), "rb").read()
                 for i, info in A.manifest["images"].items())
ok(same_bytes, "every picture is byte for byte the one that went in")
fr = ld.frames_of(B)
ok(len(fr) == 17 and sum(f.annotated for f in fr) == 3 and {f.session for f in fr} == {S1, S2}, f"the LiDAR network's frames: the 17 with depth, annotated or not ({len(fr)})")
plan2 = dz.plan_zip(B, z_all, tempfile.mkdtemp(), ME)
rep2 = dz.apply_zip(B, plan2, None, ME)
ok(not plan2["new"] and rep2["new"] == 0 and rep2["same"] == 18 and len(B.manifest["images"]) == 18 and sum(B.is_annotated(i) for i in B.manifest["images"]) == 3, "importing it again adds nothing: 18 identical")

# ---------------------------------------------------------------- the Trainer's own route
try:
    import trainer_core as tc
    tp = tc.TrainingProject(os.path.join(TMP, "T.training"))
    p = tp.plan_import(z_all, ME)
    tp.apply_import(p, None, ME)
    frt = ld.frames_of(tp.data)
    ok(len(tp.data.manifest["images"]) == 18 and len(frt) == 17 and len(tp.annotated_ids()) == 3, f"the Trainer merges the zip the same way: 18 pictures, 17 frames, only 3 annotated ({len(frt)}, {len(tp.annotated_ids())})")
except ImportError as e:
    ok(True, f"(the Trainer's core could not be imported here: {e})")

# ---------------------------------------------------------------- a thinned project's zip and the full zip carry the same ids
for s in (S1, S2):
    pl = A.plan_thin(s, every_n=2)
    A.thin_session(s, pl["remove"])
ok(len(A.manifest["images"]) == 10, f"thinned: 10 pictures are left (every second of each recording, and the 3 annotated ones stay) ({len(A.manifest['images'])})")
z_thin = os.path.join(TMP, "thin.zip")
r = dz.export_zip(A, z_thin, ME, everything=True)
idx_thin = json.loads(zipfile.ZipFile(z_thin).read("index.json"))
uids_all = {e["uid"] for e in idx["images"]}
uids_thin = {e["uid"] for e in idx_thin["images"]}
ok(r["count"] == 10 and r["annotated"] == 3 and uids_thin < uids_all, "the thin zip: 10 pictures, all with ids that are in the full zip")
C = new_project("C.annotator")
for z in (z_thin, z_all):
    pl = dz.plan_zip(C, z, tempfile.mkdtemp(), ME)
    rp = dz.apply_zip(C, pl, None, ME)
ok(len(C.manifest["images"]) == 18 and rp["new"] == 8 and rp["same"] == 10, f"the thin zip, then the full one: 18 pictures, the second adds only the 8 that were missing ({rp['new']} new, {rp['same']} same)")
pl = dz.plan_zip(B, z_thin, tempfile.mkdtemp(), ME)
ok(not pl["new"] and not pl["conflicts"] and pl["same"] == 10, "the thin zip into the project that has everything: nothing new")

# ---------------------------------------------------------------- a picture you annotated is never made 'not annotated'
B.set_boxes(un_b[0], [(0, 0.3, 0.3, 0.1, 0.1)])
pl = dz.plan_zip(B, z_all, tempfile.mkdtemp(), ME)
rp = dz.apply_zip(B, pl, None, ME)
ok(not pl["conflicts"] and not pl["update"] and rp["kept_local"] >= 1 and B.is_annotated(un_b[0]) and len(B.get_boxes(un_b[0])) == 1, "a zip that has the picture without annotations leaves your annotation alone (no question, no change)")
ok(len(B.manifest["images"]) == 18 and sum(B.is_annotated(i) for i in B.manifest["images"]) == 4, "and nothing else changed (18 pictures, 4 annotated)")

# ---------------------------------------------------------------- the same pictures imported from the recordings (no ids yet)
E = new_project("E.annotator")
E.import_gimble_session(RAW1)
E.import_gimble_session(RAW2)
E.set_boxes(gid(S1, 4), [(0, 0.6, 0.6, 0.2, 0.2)])
z_full2 = os.path.join(TMP, "all2.zip")
dz.export_zip(B, z_full2, ME, everything=True)                      # B was made from the zip, so its pictures are the same bytes as the recordings'
pl = dz.plan_zip(E, z_full2, tempfile.mkdtemp(), ME)
rp = dz.apply_zip(E, pl, None, ME)
ok(len(E.manifest["images"]) == 18 and rp["new"] == 0 and rp["duplicates"] == 0, f"pictures that match by their bytes are one picture, not two (18 in the project, {rp['new']} new, {rp['duplicates']} duplicates)")
ok(E.is_annotated(gid(S1, 4)) and len(E.get_boxes(gid(S1, 4))) == 1, "and the picture you annotated there is still annotated")

# ---------------------------------------------------------------- older programs
old = sz.FORMATS
try:
    sz.FORMATS = (sz.FORMAT,)
    refused = False
    try:
        dz.read_zip(z_all, tempfile.mkdtemp())
    except ValueError as e:
        refused = "different program version" in str(e)
    ok(refused, "a program that knows only the old format refuses the zip with everything in it (it would read the pictures as 'confirmed, nothing in it')")
    okold = dz.read_zip(z_ann, tempfile.mkdtemp())
    ok(len(okold[0]["index"]["images"]) == 3, "and still reads the annotated-only zip")
finally:
    sz.FORMATS = old

# ---------------------------------------------------------------- Publish stays as it was
shared = os.path.join(TMP, "shared")
os.makedirs(shared)
pub = sz.publish(B, shared, ME)
fi = json.load(open(os.path.join(sz.person_dir(shared, ME), "index.json")))
ok(pub["count"] == 4 and fi["format"] == sz.FORMAT and len(fi["images"]) == 4 and all("annotated" not in e for e in fi["images"]), f"Publish to the shared folder sends the 4 annotated pictures only, in the old format ({pub['count']})")

# ---------------------------------------------------------------- too little room, an error half way, the progress
real_du = shutil.disk_usage
shutil.disk_usage = lambda p: types.SimpleNamespace(total=10, used=9, free=1000)
z_room = os.path.join(TMP, "room.zip")
msg = ""
try:
    dz.export_zip(B, z_room, ME, everything=True)
except ValueError as e:
    msg = str(e)
finally:
    shutil.disk_usage = real_du
ok(("MB" in msg or "GB" in msg) and "free" in msg and not os.path.exists(z_room) and not os.path.exists(z_room + ".part"), f"too little room: refused in words before anything is written ({msg.splitlines()[0] if msg else ''})")

orig_write = zipfile.ZipFile.write
calls = []
def flaky(self, *a, **k):
    calls.append(1)
    if len(calls) == 4:
        raise OSError("disk full")
    return orig_write(self, *a, **k)
zipfile.ZipFile.write = flaky
z_bad = os.path.join(TMP, "bad.zip")
err = ""
try:
    dz.export_zip(B, z_bad, ME, everything=True)
except OSError as e:
    err = str(e)
finally:
    zipfile.ZipFile.write = orig_write
ok(err == "disk full" and not os.path.exists(z_bad) and not os.path.exists(z_bad + ".part"), "an error half way: the error comes up and no half-made zip is left")

ok(progress[-1] == (18, 18) and len(progress) == 18, "progress: called for each of 18 pictures (a small project), ending on 18 of 18")
dz.PROGRESS_STEPS = 4
seen = []
dz.export_zip(B, os.path.join(TMP, "p.zip"), ME, progress_cb=lambda d, t: seen.append(d), everything=True)
dz.PROGRESS_STEPS = 200
ok(seen == [4, 8, 12, 16, 18], f"progress is thinned out for big projects: every 4th of 18 and the last ({seen})")

# ---------------------------------------------------------------- a picture whose file is gone
os.remove(B.image_path(un_b[1]))
ok(len(sz.exportable_ids(B)) == 17, "a picture whose file is gone is not in the list to export")
r = dz.export_zip(B, os.path.join(TMP, "gone.zip"), ME, everything=True)
ok(r["count"] == 17, f"and the zip is made without it ({r['count']})")

print("FAILED: " + "; ".join(FAILS) if FAILS else "export everything: all passed")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if FAILS else 0)
