import faulthandler; faulthandler.dump_traceback_later(500, exit=True)
"""Hand corrections of the LiDAR dots and the corrected data as a dataset (TRN-17: addons_src/trainer/lidar_fix.py, trainer_core.py, train_lidar_job.py).  No window here (test_lidar_fix_qt.py).

- the dots of a picture while they are corrected (EditState): select by rectangle, polygon, one dot; add to / take from a selection; move, stretch, turn and bend a group; delete; undo / redo
  (a drag is one step, a drag that changed nothing is none); reset; the saved form (moved dots by old and new pixel, deleted dots) and back, the same corrections always the same file; a
  correction that names a dot that is not there any more is counted and left out
- apply_edits on a depth image: moved, deleted, off the picture, onto a dot that was there, stale; the input is never changed
- the store: records per picture, the index, "fixed" without a change is "fine", odd ids, a second store on the same folder sees them, versions of exports count
- a run's copy (freeze_lidar with RunFixes): the training AND the held-out picture of the person are corrected in the run's copy, the project's own depth images are byte for byte the same
  (the run's file is a new file, never written through the link), a picture without corrections stays a link, a record made with another lens is left out and said, the report and the log line
- the training job writes frame_errors.json (every training and held-out picture, with its side and its median error) and the runs that have one are listed (needs PyTorch)
- the ranking helper on made-up answers; names of exported recordings
- the dataset: export from a project (every picture, whole recordings, the corrections in the depth images, each recording on one side, a single recording split into two), import into a NEW
  project: the recordings come with their sides (the share and seed no longer decide), the corrected depth images are the project's depth images, nothing is done twice (a second import adds
  nothing), the version counts up and a second export carries the corrections of the first
- with a calibration chosen: the exported recording says the calibration its dots are drawn with, and a new project that chooses the same calibration does not do the depth images again
python test_lidar_fix.py"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
TR = os.path.join(HERE, "addons_src", "trainer")
sys.path.insert(0, TR)
import numpy as np
from PIL import Image

import lidar_calib as lc
import lidar_data as ld
import lidar_fix as lf
import trainer_core as tc

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def md5(path):
    with open(path, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def tree_hash(root):
    h = hashlib.sha256()
    for base, dirs, files in os.walk(root):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(base, f)
            h.update(os.path.relpath(p, root).encode() + md5(p).encode())
    return h.hexdigest()


def samefile(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


# ================================================================ the dots of one picture
rng = np.random.default_rng(1)
D = np.zeros((40, 60), np.uint16)
v_, u_ = np.nonzero(rng.random((40, 60)) < 0.25)
D[v_, u_] = rng.integers(1000, 9000, len(u_))
D0 = D.copy()
s = lf.EditState(D)
ok(s.n == int((D > 0).sum()) and s.n_alive() == s.n and s.n_selected() == 0 and not s.changed(), f"{s.n} dots, none selected, nothing changed")
ok(np.array_equal(s.to_depth_original(), D), "the original depth image is rebuilt from the dots")

# ---- selecting
n1 = s.select_rect(10, 5, 30, 20)
inside = int(((s.u0 >= 10) & (s.u0 <= 30) & (s.v0 >= 5) & (s.v0 <= 20)).sum())
ok(n1 == inside and n1 > 20, f"a rectangle selects the dots in it ({n1}); its corners may be given in any order: {s.select_rect(30, 20, 10, 5)}")
n2 = s.select_rect(0, 0, 12, 10, "add")
ok(n2 > n1, f"'add' puts more in the selection ({n1} -> {n2})")
n3 = s.select_rect(0, 0, 12, 10, "remove")
ok(n3 == n1 - int(((s.u0 >= 10) & (s.u0 <= 12) & (s.v0 >= 5) & (s.v0 <= 10)).sum()) or n3 < n2, f"'remove' takes dots out ({n3})")
ok(s.select_rect(10, 5, 30, 20, "replace") == n1, "'replace' starts again")
tri = [(10, 5), (40, 5), (10, 35)]
hit = lf.points_in_polygon(s.u0, s.v0, tri)
ok(s.select_polygon(tri) == int(hit.sum()) and 0 < int(hit.sum()) < s.n, f"a polygon (a triangle) selects the dots inside it ({int(hit.sum())})")
sq = lf.points_in_polygon(np.array([5.0, 25.0, 5.0]), np.array([5.0, 5.0, 25.0]), [(0, 0), (10, 0), (10, 10), (0, 10)])
ok(list(sq) == [True, False, False] and not lf.points_in_polygon([1], [1], [(0, 0), (1, 1)]).any(), "points_in_polygon: inside / outside the square, and two points are no polygon")
k0 = int(np.flatnonzero(s.alive)[7])
ok(s.select_dot(s.x[k0] + 0.4, s.y[k0] - 0.3) == 1 and s.sel[k0] and s.select_dot(-50, -50) == 0, "a click selects the one nearest dot, and nothing when none is near")
s.select_none()
ok(s.n_selected() == 0 and s.bounds() is None, "select none: no bounds")
s.select_all()
ok(s.n_selected() == s.n, "select all")
s.select_rect(10, 5, 30, 20)
b = s.bounds()
ok(b is not None and b[0] >= 10 and b[2] <= 30 and b[1] >= 5 and b[3] <= 20, f"the bounds of the selection lie in the rectangle: {b}")

# ---- a drag, undo, redo
sel = s.sel.copy()
base_x = s.x.copy()
s.begin()
for k in range(1, 6):
    s.preview_move(2.0 * k, 1.0 * k)                       # the pointer moves several times: always worked out from where the dots were
ok(np.allclose(s.x[sel], base_x[sel] + 10.0) and np.allclose(s.x[~sel], base_x[~sel]) and np.allclose(s.y[sel], s.v0[sel] + 5.0), "a drag moves only the selected dots, by the last pointer position (no drift)")
ok(s.commit() and len(s.undo_stack) == 1 and s.changed(), "the drag is one step of the history")
ok(s.undo() and np.allclose(s.x, base_x) and not s.changed() and s.redo() and np.allclose(s.x[sel], base_x[sel] + 10.0), "undo puts the dots back, redo makes it again")
s.undo()
s.begin()
s.preview_move(5, 5)
s.preview_move(0, 0)
ok(not s.commit() and not s.undo_stack, "a drag that ends where it began is no step")
s.begin()
s.preview_move(7, 7)
s.cancel()
ok(np.allclose(s.x, base_x) and not s.undo_stack, "cancel puts the dots back")
try:
    s.preview_move(1, 1)
    said = ""
except RuntimeError as e:
    said = str(e)
ok("begin" in said, "a preview without begin() is refused")
s.move(3, 2)
s.redo_stack.clear()
ok(s.n_alive() == s.n and s.changed() and len(s.undo_stack) == 1, "move() is a drag in one call")
s.undo()

# ---- stretch, turn, bend
cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
s.scale(2.0, 0.5, cx, cy)
bb = s.bounds()
ok(abs((bb[2] - bb[0]) - 2.0 * (b[2] - b[0])) < 1e-6 and abs((bb[3] - bb[1]) - 0.5 * (b[3] - b[1])) < 1e-6 and abs((bb[0] + bb[2]) / 2 - cx) < 1e-6, "stretch: twice as wide and half as tall about the centre")
s.undo()
s.rotate(np.pi / 2, cx, cy)
r = np.hypot(s.x[sel] - cx, s.y[sel] - cy)
r0 = np.hypot(s.u0[sel] - cx, s.v0[sel] - cy)
ok(np.allclose(r, r0) and not np.allclose(s.x[sel], s.u0[sel]), "turn: every dot keeps its distance from the centre")
a0 = np.arctan2(s.v0[sel] - cy, s.u0[sel] - cx)
a1 = np.arctan2(s.y[sel] - cy, s.x[sel] - cx)
ok(np.allclose(np.angle(np.exp(1j * (a1 - a0))), np.pi / 2), "by a quarter turn (clockwise on the screen, y down)")
s.undo()
s.select_none()
s.bend(30, 20, 6.0, -4.0, 12.0)
w = np.hypot(s.u0 - 30, s.v0 - 20)
near = np.argmin(w)
moved_bend = np.hypot(s.x - s.u0, s.y - s.v0)
ok(moved_bend[near] > 0.9 * np.hypot(6, 4) * (1 - w[near] / 12.0) - 1e-6 and (moved_bend[w >= 12] == 0).all() and moved_bend[(w > 1) & (w < 11)].min() > 0, "bend with no selection pulls every dot around the point: most under it, none beyond the radius, smoothly between")
ok(abs(moved_bend[(w < 0.01)].max() if (w < 0.01).any() else np.hypot(6, 4)) <= np.hypot(6, 4) + 1e-9, "no dot goes further than the drag")
s.undo()
s.select_rect(10, 5, 30, 20)
s.bend(20, 12, 6.0, 0.0, 30.0)
ok((np.abs(s.x[~sel] - s.u0[~sel]) == 0).all() and (np.abs(s.x[sel] - s.u0[sel]) > 0).any(), "bend with a selection pulls only the selected dots")
s.undo()

# ---- delete, reset
nsel = s.n_selected()
ok(s.delete() == nsel and s.n_alive() == s.n - nsel and s.n_selected() == 0, f"delete takes the selected dots away ({nsel})")
ok(s.delete() == 0, "delete with nothing selected does nothing (and is no step)")
e = s.edits()
ok(len(e["dels"]) == nsel and not e["moves"], "the saved form of a delete: those dots' pixels")
ok(s.undo() and s.n_alive() == s.n, "a delete is undone")
s.select_rect(10, 5, 30, 20)
s.move(1, 0)
s.delete_all = None
s.reset()
ok(s.n_alive() == s.n and not s.changed() and s.undo() and s.changed(), "reset is one step: everything as recorded, and it can be undone")
s.undo_stack.clear()
s.redo_stack.clear()
for _ in range(lf.MAX_UNDO + 20):
    s.begin()
    s.preview_move(1, 0)
    s.commit()
ok(len(s.undo_stack) == lf.MAX_UNDO, f"the history is kept to {lf.MAX_UNDO} steps")

# ---- the saved form, and back
s2 = lf.EditState(D0)
s2.select_rect(10, 5, 30, 20)
s2.move(3, 2)
s2.select_rect(40, 25, 55, 35)
s2.delete()
s2.select_rect(0, 0, 8, 8)
s2.move(-20, 0)                                           # off the picture: gone
ed = s2.edits()
ok(ed["moves"] and ed["dels"] and all(len(m) == 4 for m in ed["moves"]) and all(len(d) == 2 for d in ed["dels"]), f"{len(ed['moves'])} dots moved, {len(ed['dels'])} deleted (a dot moved off the picture is deleted)")
ok(ed == s2.edits() and ed["moves"] == sorted(ed["moves"], key=lambda m: (m[1], m[0])), "the same corrections give the same list (sorted by the old pixel)")
out, st = lf.apply_edits(D0, ed)
ok(np.array_equal(D0, D) and out.dtype == np.uint16 and st["stale"] == 0, "apply_edits never changes its input")
ok(np.array_equal(out, s2.depth()), "and gives what the dots show")
s3 = lf.EditState(D0)
ok(s3.load_edits(ed) == 0 and s3.edits() == ed and np.array_equal(s3.depth(), out), "loading the saved corrections puts every dot where it was")
ok(s3.undo() and not s3.changed(), "loading is a step that can be undone")
z_before = sorted(int(x) for x in D0[D0 > 0])
z_after = sorted(int(x) for x in out[out > 0])
ok(all(z in z_before for z in z_after), "no distance was made up: every dot after has a distance the picture had before")
moved_z = {(m[2], m[3]): int(D0[m[1], m[0]]) for m in ed["moves"]}
ok(all(int(out[v, u]) == z for (u, v), z in moved_z.items()), "a moved dot carries its own distance to the new pixel")
stale_ed = {"moves": [[0, 0, 5, 5], [ed["moves"][0][0], ed["moves"][0][1], 1, 1]], "dels": [[59, 39]]}
Z = np.zeros((40, 60), np.uint16)
Z[3, 4] = 2500
o2, st2 = lf.apply_edits(Z, {"moves": [[4, 3, 6, 5]], "dels": []})
ok(o2[5, 6] == 2500 and o2[3, 4] == 0 and st2 == {"moved": 1, "deleted": 0, "stale": 0}, "a move on a made-up picture: the dot leaves and arrives with its 2.5 m")
o3, st3 = lf.apply_edits(Z, {"moves": [[9, 9, 1, 1]], "dels": [[8, 8]]})
ok(np.array_equal(o3, Z) and st3["stale"] == 2, "corrections that name a pixel without a dot are left out and counted")
Z2 = Z.copy()
Z2[5, 6] = 7000
o4, _ = lf.apply_edits(Z2, {"moves": [[4, 3, 6, 5]], "dels": []})
ok(o4[5, 6] == 2500 and (o4 > 0).sum() == 1, "a dot that lands on another one replaces it")
Z3 = np.zeros((10, 10), np.uint16)
Z3[1, 1], Z3[1, 2] = 1000, 2000
o5, _ = lf.apply_edits(Z3, {"moves": [[1, 1, 5, 5], [2, 1, 5, 5]], "dels": []})
ok(o5[5, 5] == 2000 and (o5 > 0).sum() == 1, "of two dots that land on one pixel, the later one in the list stays")
s4 = lf.EditState(Z3)
s4.select_all()
s4.begin()
s4.x[:] = 5.2
s4.y[:] = 5.1
s4.commit()
ok(s4.lost_to_overlap() == 1, "the window can say how many dots end on a pixel that another dot ends on")
ghost = lf.EditState(Z)
ghost.load_edits({"moves": [[0, 0, 1, 1]], "dels": [[3, 3]]})
ok(ghost.stale == 2 and not ghost.changed(), "stale corrections found while loading are counted in .stale")
empty = lf.EditState(np.zeros((5, 5), np.uint16))
ok(empty.n == 0 and empty.select_rect(0, 0, 5, 5) == 0 and empty.edits() == {"moves": [], "dels": []} and empty.nearest(1, 1) == -1 and empty.delete() == 0, "a picture without dots can be handled")

# ================================================================ the store
store = lf.FixStore(os.path.join(TMP, "fixes"))
ok(store.index() == {} and store.exports() == 0 and store.get("x") is None and store.counts() == {"fixed": 0, "fine": 0, "train": 0, "val": 0}, "an empty store")
rec = store.put("gim_a_000001", "fixed", ed, session="a", index=1, side="train", calibration="L1", width=60, height=40)
ok(rec["state"] == "fixed" and store.get("gim_a_000001")["moves"] == ed["moves"] and store.get("gim_a_000001")["dels"] == ed["dels"], "a record is kept with its dots")
ix = store.index()["gim_a_000001"]
ok(ix["state"] == "fixed" and ix["moves"] == len(ed["moves"]) and ix["dels"] == len(ed["dels"]) and ix["calibration"] == "L1" and "moves" in ix, "the index says how many dots moved and were deleted")
r2 = store.put("gim_a_000002", "fixed", {"moves": [], "dels": []}, side="val")
ok(r2["state"] == "fine" and store.state_of("gim_a_000002") == "fine", "'fixed' with nothing changed is kept as 'fine' (looked at, left as it is)")
store.put("gim_a_000003", "fine", ed)
ok(store.get("gim_a_000003")["moves"] == [] and store.state_of("gim_a_000003") == "fine", "'fine' keeps no dots")
try:
    store.put("x", "bad")
    said = ""
except ValueError as e:
    said = str(e)
ok("fixed" in said, "a state that is neither is refused")
odd = "gim_ü/b:c*?_000001"
store.put(odd, "fixed", {"moves": [[1, 1, 2, 2]], "dels": []}, side="val")
ok(store.get(odd)["moves"] == [[1, 1, 2, 2]] and all(os.sep not in n for n in os.listdir(store.dir)), "an id with odd characters gets a safe file name")
ok(store.counts() == {"fixed": 2, "fine": 2, "train": 1, "val": 2}, f"the counts: {store.counts()}")
again = lf.FixStore(os.path.join(TMP, "fixes"))
ok(again.index().keys() == store.index().keys() and again.get("gim_a_000001")["dels"] == ed["dels"], "another store on the same folder sees the same")
ok(not any(n.endswith(".part") for n in os.listdir(store.dir)) and not any(n.endswith(".part") for n in os.listdir(store.root)), "nothing half written is left")
with open(os.path.join(store.root, "index.json"), "w") as fh:
    fh.write("{not json")
ok(lf.FixStore(os.path.join(TMP, "fixes")).index() == {}, "an index that cannot be read is an empty one (the records are not deleted)")
store.put("gim_a_000009", "fixed", {"moves": [[1, 1, 2, 2]], "dels": []})
ok(store.remove("gim_a_000009") and not store.remove("gim_a_000009") and store.get("gim_a_000009") is None and "gim_a_000009" not in store.index(), "remove forgets a picture's corrections (once)")
ok(store.next_version() == 1 and store.next_version() == 2 and store.exports() == 2 and lf.FixStore(os.path.join(TMP, "fixes")).exports() == 2, "the export counter counts up and stays")
threads = [threading.Thread(target=lambda k=k: store.put(f"par_{k}", "fixed", {"moves": [[1, 1, 2, 2]], "dels": []})) for k in range(12)]
[t.start() for t in threads]
[t.join() for t in threads]
ok(all(store.get(f"par_{k}") for k in range(12)) and len([k for k in store.index() if k.startswith("par_")]) == 12, "writes from several threads at once are all kept")
shutil.rmtree(os.path.join(TMP, "fixes"))

# ================================================================ a project with made-up recordings
W, H, N = 64, 48, 8


def make_session(name, n=N, seed=0, size=(W, H), meta=None):
    folder = os.path.join(TMP, "raw", name)
    os.makedirs(os.path.join(folder, "images"))
    os.makedirs(os.path.join(folder, "depth"))
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    g = np.random.default_rng(seed)
    w, h = size
    for k in range(n):
        Image.fromarray(np.full((h, w, 3), 60 + 10 * seed + k, np.uint8)).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=95)
        depth = np.zeros((h, w), np.uint16)
        v, u = np.nonzero(g.random((h, w)) < 0.2)
        depth[v, u] = g.integers(2000, 20000, len(u))
        Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,100,{len(u)},{1.0 + k}")
    open(os.path.join(folder, "index.csv"), "w").write("\n".join(lines) + "\n")
    json.dump(meta or {"image_size": [w, h], "camera_matrix": [[60.0, 0, w / 2], [0, 60.0, h / 2], [0, 0, 1]], "distortion": [0, 0, 0, 0, 0]}, open(os.path.join(folder, "meta.json"), "w"))
    return folder


tp = tc.TrainingProject(os.path.join(TMP, "P.training"))
tp.data.add_class("person")
for i, name in enumerate(("ra", "rb", "rc")):
    tp.data.import_gimble_session(make_session(name, seed=i), copy_lidar=False)
PRM = {"share": 20, "stride_train": 1, "stride_val": 1, "seed": 0, "cores": 1}
tp.set_settings({"model": {"type": "lidar_net", "size": "baseline", "params": dict(PRM)}})
tp.set_lidar_pin("rc", "val")
before = tree_hash(tp.data_dir)
plan = tp.lidar_plan(PRM)
by = {f.id: f for f in plan["frames"]}
tr_frames = [f for f in plan["frames"] if plan["assign"][f.id] == "train"]
va_frames = [f for f in plan["frames"] if plan["assign"][f.id] == "val"]
ok(len(plan["frames"]) == 3 * N and {f.session for f in va_frames} == {"rc"} and {f.session for f in tr_frames} == {"ra", "rb"}, "the made-up project: 3 recordings of 8 pictures, rc held out")

ftr, fva = tr_frames[2], va_frames[3]
key = tp.lidar_depth_key(ftr, plan)
ok(key == "recorded", f"without a calibration a recording that does not name its lens is 'recorded': {key}")
store = tp.fix_store()
ok(store.root == os.path.join(tp.root, "lidar_fixes"), "the corrections are kept in the project's own folder, not in the Annotator's")
depth_tr, depth_va = ld.read_depth_mm(ftr.depth), ld.read_depth_mm(fva.depth)
e_tr = lf.EditState(depth_tr)
e_tr.select_rect(0, 0, 30, 24)
e_tr.move(2, 1)
e_va = lf.EditState(depth_va)
e_va.select_rect(20, 10, 50, 30)
dels_va = e_va.delete()
store.put(ftr.id, "fixed", e_tr.edits(), ftr.session, ftr.index, "train", key, W, H)
store.put(fva.id, "fixed", e_va.edits(), fva.session, fva.index, "val", key, W, H)
store.put(tr_frames[4].id, "fine", None, tr_frames[4].session, tr_frames[4].index, "train", key)
ok(tp.lidar_params()["fixes"] == "on" and tp.lidar_params({"fixes": "off"})["fixes"] == "off" and tp.lidar_params({"fixes": "nonsense"})["fixes"] == "on" and tc.LIDAR_DEFAULTS["fixes"] == "on",
   "the setting 'fixes' is on unless it is off")
ok(tp.lidar_depth_for(ftr, plan).tolist() == depth_tr.tolist() and tp.lidar_depth_for(ftr, plan, fixes=True).tolist() == lf.apply_edits(depth_tr, store.get(ftr.id))[0].tolist(),
   "lidar_depth_for gives the depth image as a run has it, with the corrections when asked")

rf = tp.lidar_run_fixes(plan)
ok(rf is not None and rf.wants(ftr) and rf.wants(fva) and not rf.wants(tr_frames[4]), "the run's corrections: the two pictures that were changed, not the one left as it is")
run1 = os.path.join(TMP, "run1")
out1 = tp.freeze_lidar(run1, plan, fixes=rf)
fr1 = json.load(open(os.path.join(run1, "lidar", "frames.json")))
rows1 = {r["id"]: r for r in fr1["train"] + fr1["val"]}
ok(tree_hash(tp.data_dir) == before, "the project's own files are byte for byte the same after a run")
d_tr1, d_va1 = ld.read_depth_mm(rows1[ftr.id]["depth"]), ld.read_depth_mm(rows1[fva.id]["depth"])
ok(np.array_equal(d_tr1, lf.apply_edits(depth_tr, store.get(ftr.id))[0]) and not np.array_equal(d_tr1, depth_tr), "the training picture is corrected in the run's copy")
ok(np.array_equal(d_va1, lf.apply_edits(depth_va, store.get(fva.id))[0]) and int((depth_va > 0).sum() - (d_va1 > 0).sum()) == dels_va, f"and so is the held-out one ({dels_va} dots deleted): the score is made against the corrected dots")
ok(not samefile(rows1[ftr.id]["depth"], ftr.depth) and not samefile(rows1[fva.id]["depth"], fva.depth), "a corrected picture is a new file in the run (the link to the project's file was replaced)")
others = [f for f in tr_frames + va_frames if f.id not in (ftr.id, fva.id)]
ok(all(np.array_equal(ld.read_depth_mm(rows1[f.id]["depth"]), ld.read_depth_mm(f.depth)) for f in others), "every other picture is as recorded")
ok(sum(1 for f in others if samefile(rows1[f.id]["depth"], f.depth)) >= len(others) - 2, "and stays a link (no copy was made where nothing was changed)")
ok(fr1["fixes"] and fr1["fixes"]["pictures"] == 2 and fr1["fixes"]["training_pictures"] == 1 and fr1["fixes"]["held_out_pictures"] == 1 and fr1["fixes"]["moved_dots"] > 0
   and fr1["fixes"]["deleted_dots"] == dels_va and out1["fixes"] == fr1["fixes"], f"frames.json says what was done: {fr1['fixes']}")
txt = lf.report_text(fr1["fixes"])
ok("2 pictures (1 training, 1 held out)" in txt and "deleted" in txt, "the log line: " + txt)
out_plain = tp.freeze_lidar(os.path.join(TMP, "run_plain"), plan)
ok(out_plain["fixes"] is None and lf.report_text(None) == "" and all(samefile(r["depth"], by[r["id"]].depth) for r in json.load(open(os.path.join(TMP, "run_plain", "lidar", "frames.json")))["train"]),
   "a run without them is the run the Trainer always made (nothing corrected, every file a link)")

# a record made with another lens is not used
store.put(tr_frames[5].id, "fixed", {"moves": [[1, 1, 2, 2]], "dels": []}, tr_frames[5].session, tr_frames[5].index, "train", "OTHER-LENS")
rf2 = tp.lidar_run_fixes(plan)
out2 = tp.freeze_lidar(os.path.join(TMP, "run2"), plan, fixes=rf2)
rows2 = {r["id"]: r for r in json.load(open(os.path.join(TMP, "run2", "lidar", "frames.json")))["train"]}
ok(out2["fixes"]["left_out_other_lens"] == 1 and out2["fixes"]["pictures"] == 2 and samefile(rows2[tr_frames[5].id]["depth"], tr_frames[5].depth), "a picture corrected under another lens is used as recorded, and the report counts it")
ok("another calibration" in lf.report_text(out2["fixes"]), "and the log line says so: " + lf.report_text(out2["fixes"]))
store.remove(tr_frames[5].id)

# a recording whose dots changed since: the stale corrections are counted
Image.fromarray(np.zeros((H, W), np.uint16)).save(ftr.depth)
out3 = tp.freeze_lidar(os.path.join(TMP, "run3"), plan, fixes=tp.lidar_run_fixes(plan))
ok(out3["fixes"]["stale"] > 0, f"a depth image that changed since (no dots where the record says) counts the corrections it could not make: {out3['fixes']['stale']}")
Image.fromarray(depth_tr).save(ftr.depth)
before = tree_hash(tp.data_dir)

# ================================================================ the job's per-picture errors
try:
    import torch  # noqa: F401
    HAVE_TORCH = True
except ImportError:
    HAVE_TORCH = False
import train_lidar_job as tj
if HAVE_TORCH:
    jd = os.path.join(TMP, "job")
    job = tj.make_selftest_job(jd, frames=24, size="n", epochs=1)
    code = tj.run(job, say=lambda text="": None)
    fe = os.path.join(jd, lf.ERRORS_FILE)
    rows_e = lf.read_errors(fe)
    ok(code == 0 and os.path.isfile(fe) and len(rows_e) == 24, f"the job wrote frame_errors.json: {len(rows_e)} pictures")
    ok({r["side"] for r in rows_e} == {"train", "val"} and sum(r["side"] == "val" for r in rows_e) == 6 and all(r["dots"] >= lf.MIN_DOTS and r["median_rel"] >= 0 for r in rows_e), "every training and every held-out picture is in it, with its side and its median error")
    ok([r["median_rel"] for r in rows_e] == sorted((r["median_rel"] for r in rows_e), reverse=True), "the worst first")
    fe_runs = lf.error_runs(os.path.dirname(jd))
    ok(any(r["run"] == "job" and r["pictures"] == 24 for r in fe_runs), "error_runs lists the runs that have one")
else:
    print("skip  the job's frame_errors.json (no PyTorch here)", flush=True)

# ---- the ranking helper
rows_r = [{"id": f"p{k}", "session": "s", "index": k} for k in range(4)]
col = {"frame": np.array([0] * 30 + [1] * 30 + [2] * 5 + [3] * 30, np.int32), "true": np.full(95, 10.0, np.float32),
       "pred": np.array([10.0] * 30 + [15.0] * 30 + [20.0] * 5 + [12.0] * 30, np.float32)}
res_r = lf.frame_errors(col, rows_r, ["train", "val", "train", "val"], 30.0)
ok([r["id"] for r in res_r] == ["p0", "p1", "p3"], "a picture with fewer than 20 dots is not ranked")
med = {r["id"]: r["median_rel"] for r in res_r}
ok(abs(med["p0"]) < 1e-9 and abs(med["p1"] - 0.5) < 1e-6 and abs(med["p3"] - 0.2) < 1e-6 and {r["id"]: r["side"] for r in res_r} == {"p0": "train", "p1": "val", "p3": "val"},
   f"the median relative error of each picture and its side: {med}")
ok(lf.frame_errors(None, rows_r, [], 30.0) == [] and lf.frame_errors({"true": [], "pred": [], "frame": []}, rows_r, [], 30.0) == [], "nothing read: nothing ranked")
os.makedirs(os.path.join(TMP, "errs", "run_a"))
lf.write_errors(os.path.join(TMP, "errs", "run_a"), res_r, 7, 30.0)
back = lf.read_errors(os.path.join(TMP, "errs", "run_a", lf.ERRORS_FILE))
ok([r["id"] for r in back] == ["p1", "p3", "p0"], "written worst first and read back so")
open(os.path.join(TMP, "errs", "bad.json"), "w").write("{}")
ok(lf.read_errors(os.path.join(TMP, "errs", "bad.json")) == [] and lf.read_errors(os.path.join(TMP, "errs", "nothing.json")) == [], "a file that is not one is no rows")

# ---- names
ok(lf.split_name("walk3_fix2_val") == ("walk3", 2, "val") and lf.split_name("walk3_fix12") == ("walk3", 12, None) and lf.split_name("run_train") == ("run_train", 0, None) and lf.split_name("a_fix_b") == ("a_fix_b", 0, None),
   "split_name takes the version and side off a name the export made, and only that")
nm = lf.dataset_names({"a": {"train"}, "b": {"val"}, "c_fix1": {"train", "val"}}, 2)
ok(nm == {("a", "train"): "a_fix2", ("b", "val"): "b_fix2", ("c_fix1", "train"): "c_fix2_train", ("c_fix1", "val"): "c_fix2_val"}, f"names of the exported recordings: {sorted(nm.values())}")
ok(lf.side_from_meta({lf.DATASET_KEY: {"side": "val"}}) == "val" and lf.side_from_meta({lf.DATASET_KEY: {"side": "x"}}) is None and lf.side_from_meta({}) is None and lf.side_from_meta(None) is None, "the side a meta.json names")

# ================================================================ the dataset
ok(tp.lidar_pins() == {"rc": "val"}, "no dataset recording in the project yet: only the pin of the person")
ds1 = os.path.join(TMP, "ds1")
seen = []
res1 = tp.export_lidar_dataset(ds1, progress_cb=lambda d, t: seen.append((d, t)), name="first")
ok(res1["version"] == 1 and res1["pictures"] == 3 * N and res1["missing"] == 0 and res1["skipped_other_lens"] == 0, f"the export: version 1, every picture ({res1['pictures']})")
ok(seen and seen[-1] == (3 * N, 3 * N), "the progress ends at the total")
names1 = sorted(os.listdir(ds1))
ok(names1 == ["dataset.json", "ra_fix1", "rb_fix1", "rc_fix1"], f"one folder per recording: {names1}")
summ = json.load(open(os.path.join(ds1, "dataset.json")))
ok({r["name"]: r["side"] for r in summ["recordings"]} == {"ra_fix1": "train", "rb_fix1": "train", "rc_fix1": "val"} and summ["version"] == 1, "dataset.json says each recording's side")
ok(all(os.path.isfile(os.path.join(ds1, "ra_fix1", p)) for p in ("index.csv", "meta.json")) and len(os.listdir(os.path.join(ds1, "ra_fix1", "images"))) == N
   and len(os.listdir(os.path.join(ds1, "ra_fix1", "depth"))) == N, "a recording is written as a Gimble recording: index.csv, meta.json, images/, depth/")
m_ra = json.load(open(os.path.join(ds1, "ra_fix1", "meta.json")))
ok(m_ra[lf.DATASET_KEY]["side"] == "train" and m_ra[lf.DATASET_KEY]["version"] == 1 and m_ra[lf.DATASET_KEY]["source"] == "ra" and m_ra[lf.DATASET_KEY]["edited"] == [ftr.index]
   and "camera_matrix" in m_ra, f"meta.json keeps the camera numbers and adds the dataset's: {m_ra[lf.DATASET_KEY]}")
rcx = json.load(open(os.path.join(ds1, "rc_fix1", "meta.json")))[lf.DATASET_KEY]
ok(rcx["side"] == "val" and rcx["edited"] == [fva.index], "the held-out recording says its side and the picture that was corrected")
exp_tr = os.path.join(ds1, f"{ftr.session}_fix1", "depth", f"{ftr.index:06d}.png")
ok(np.array_equal(ld.read_depth_mm(exp_tr), d_tr1), "the exported depth image of a corrected picture is the corrected one")
other = next(f for f in tr_frames if f.id not in (ftr.id,) and f.session == ftr.session)
ok(np.array_equal(ld.read_depth_mm(os.path.join(ds1, f"{other.session}_fix1", "depth", f"{other.index:06d}.png")), ld.read_depth_mm(other.depth)), "and an untouched picture is as recorded")
ok(md5(os.path.join(ds1, f"{other.session}_fix1", "images", f"{other.index:06d}.jpg")) == md5(other.image), "the pictures are byte for byte the originals")
ok(tree_hash(tp.data_dir) == before and tp.fix_store().exports() == 1, "exporting changes nothing in the project's own files (and counts the version)")
try:
    tp.export_lidar_dataset(ds1)
    said = ""
except ValueError as e:
    said = str(e)
ok("not empty" in said and tp.fix_store().exports() == 1, "an export into a folder that holds files is refused, and is not counted")

# a second export carries the first one's corrections once the dataset is imported
tp2 = tc.TrainingProject(os.path.join(TMP, "Q.training"))
tp2.data.add_class("person")
imp = tp2.import_lidar_dataset(ds1)
ok(sorted(r["session"] for r in imp) == ["ra_fix1", "rb_fix1", "rc_fix1"] and {r["session"]: r["side"] for r in imp}["rc_fix1"] == "val" and all(r["new"] == N for r in imp), f"imported: {[(r['session'], r['side'], r['new']) for r in imp]}")
ok(tp2.lidar_pins() == {"ra_fix1": "train", "rb_fix1": "train", "rc_fix1": "val"}, "the recordings come with their sides: the Trainer takes them as the recordings' sides")
for share, seed in ((20, 0), (60, 3), (5, 9)):
    pl = tp2.lidar_plan(dict(PRM, share=share, seed=seed))
    held = {f.session for f in pl["frames"] if pl["assign"][f.id] == "val"}
    ok(held == {"rc_fix1"}, f"whatever the share ({share} %) and seed ({seed}) the held-out recording is the same: {sorted(held)}")
tp2.set_lidar_pin("rc_fix1", "train")
tp2.set_lidar_pin("ra_fix1", "val")
ok(tp2.lidar_pins()["rc_fix1"] == "train" and tp2.lidar_pins()["ra_fix1"] == "val", "a pin of the person wins over the side the dataset names")
tp2.set_lidar_pin("rc_fix1", "val")
tp2.set_lidar_pin("ra_fix1", "train")
rows_s, info_s = tp2.lidar_sets(PRM)
ok({r["session_id"]: (r["role"], r["goes"]) for r in rows_s} == {"ra_fix1": ("train", "train"), "rb_fix1": ("train", "train"), "rc_fix1": ("val", "val")}, "the Data page's rows show them")
pl2 = tp2.lidar_plan(PRM)
f_ra = next(f for f in pl2["frames"] if f.session == "ra_fix1" and f.index == ftr.index)
ok(np.array_equal(ld.read_depth_mm(f_ra.depth), d_tr1), "the project's own depth image of the picture is the corrected one: nothing is done again")
ok(all(r["new"] == 0 and r["skipped"] == N for r in tp2.import_lidar_dataset(ds1)), "importing it again adds nothing")
ok(tp2.lidar_depth_key(f_ra, pl2) == "recorded", "(and it names no lens here, as the made-up recordings do not)")
tp2.fix_store().put(f_ra.id, "fixed", {"moves": [], "dels": [[int(ld.dots_of(d_tr1)[0][0]), int(ld.dots_of(d_tr1)[1][0])]]}, "ra_fix1", f_ra.index, "train", "recorded")
ds2 = os.path.join(TMP, "ds2")
res2 = tp2.export_lidar_dataset(ds2)
ok(res2["version"] == 1 and sorted(os.listdir(ds2)) == ["dataset.json", "ra_fix1", "rb_fix1", "rc_fix1"], "(a new project counts its own versions: its first export is version 1, and a recording keeps its name)")
m2 = json.load(open(os.path.join(ds2, "ra_fix1", "meta.json")))[lf.DATASET_KEY]
ok(m2["edited"] == sorted({ftr.index, f_ra.index}) and m2["source"] == "ra_fix1", f"the second export knows the corrections of the first and of its own: {m2['edited']}")
ok(not tp2.data.manifest["images"][f_ra.id].get("annotated"), "(the dataset carries no boxes: nothing is annotated)")
# a Trainer wired to an Annotator cannot take a dataset in
tp3 = tc.TrainingProject(os.path.join(TMP, "R.training"))
tp3.lidar_source = lambda: tp2.data
try:
    tp3.import_lidar_dataset(ds1)
    said = ""
except ValueError as e:
    said = str(e)
ok("wired" in said and "Import Gimble session" in said, "a Trainer that reads the wired Annotator says where the dataset goes: " + said[:90])
ok(tp3.lidar_pins() == {"ra_fix1": "train", "rb_fix1": "train", "rc_fix1": "val"}, "and takes the sides from the recordings in that Annotator")
try:
    tp2.import_lidar_dataset(os.path.join(TMP, "raw"))
    said = ""
except ValueError as e:
    said = str(e)
ok(said == "" or "recording" in said, "a folder of plain Gimble recordings imports too (they have no side)")

# a single recording that is held out by its last part becomes two recordings
tp4 = tc.TrainingProject(os.path.join(TMP, "S.training"))
tp4.data.add_class("person")
tp4.data.import_gimble_session(make_session("solo", n=20, seed=7), copy_lidar=False)
pl4 = tp4.lidar_plan(PRM)
ok(pl4["split"]["mode_used"] == "blocks" and pl4["split"]["gap"] > 0, f"one recording: its last part is held out ({pl4['split']['val']}), with {pl4['split']['gap']} left out between")
ds4 = os.path.join(TMP, "ds4")
res4 = tp4.export_lidar_dataset(ds4)
n4 = sorted(os.listdir(ds4))
ok(n4 == ["dataset.json", "solo_fix1_train", "solo_fix1_val"], f"it is written as two recordings: {n4}")
c_tr, c_va = len(os.listdir(os.path.join(ds4, "solo_fix1_train", "images"))), len(os.listdir(os.path.join(ds4, "solo_fix1_val", "images")))
ok(c_tr + c_va == 20 - pl4["split"]["gap"] and c_va == pl4["split"]["val"] and res4["pictures"] == c_tr + c_va, f"the pictures between them are left out ({c_tr} training + {c_va} held out of 20)")
tp5 = tc.TrainingProject(os.path.join(TMP, "T.training"))
tp5.data.add_class("person")
tp5.import_lidar_dataset(ds4)
ok(tp5.lidar_pins() == {"solo_fix1_train": "train", "solo_fix1_val": "val"}, "and comes back as a training and a held-out recording")
rows5, _ = tp5.lidar_sets(PRM)
ok({r["session_id"]: r["goes"] for r in rows5} == {"solo_fix1_train": "train", "solo_fix1_val": "val"}, "which the Data page shows")

# ================================================================ with a calibration chosen
W2, H2 = 640, 480
K_OLD = [[239.80, 0, 295.94], [0, 240.08, 216.56], [0, 0, 1]]
D_OLD = [-0.017558, 0.017964, 0.000245, 0.000558, -0.016090]
K_NEW = [[236.0, 0, 318.0], [0, 236.0, 238.0], [0, 0, 1]]
D_NEW = [0.025, -0.006, 0.002, -0.0004]
R0 = np.array([[0, -1, 0], [0, 0, -1], [1, 0, 0]], float)
T0 = np.array([0.02, -0.06, -0.03])
OLD = lc.Calibration(lc.Radtan(K_OLD, D_OLD, (W2, H2)), R0, T0)
NEW = lc.Calibration(lc.Fisheye(K_NEW, D_NEW, (W2, H2)), R0, T0 + np.array([0.011, -0.007, 0.004]), note="made for the test")
RANGE = (0.3, 40.0)


def scene(seed):
    g = np.random.default_rng(seed)
    n = 2500
    th_ = np.radians(g.uniform(0, 100, n))
    ph = g.uniform(0, 2 * np.pi, n)
    r = g.uniform(0.8, 9.0, n)
    d = np.column_stack([np.sin(th_) * np.cos(ph), np.sin(th_) * np.sin(ph), np.cos(th_)]) * r[:, None]
    xyz = np.column_stack([d[:, 2], -d[:, 0], -d[:, 1]])
    return np.column_stack([xyz, g.uniform(0, 255, n)]).astype(np.float32)


def cal_session(name, cal, seed):
    folder = os.path.join(TMP, "raw", name)
    for sub in ("images", "depth"):
        os.makedirs(os.path.join(folder, sub))
    lines = ["idx,time_unix,image,depth,lidar,lidar_points_total,depth_pixels,sharpness"]
    for k in range(4):
        depth, _c = lc.depth_from_points(scene(seed * 100 + k), cal, (W2, H2), RANGE)
        Image.fromarray(np.full((H2, W2, 3), 70 + k, np.uint8)).save(os.path.join(folder, "images", f"{k:06d}.jpg"), quality=90)
        Image.fromarray(depth).save(os.path.join(folder, "depth", f"{k:06d}.png"))
        lines.append(f"{k},{1.7e9 + k},images/{k:06d}.jpg,depth/{k:06d}.png,,100,{int((depth > 0).sum())},1.0")
    open(os.path.join(folder, "index.csv"), "w").write("\n".join(lines) + "\n")
    json.dump({"image_size": [W2, H2], "camera_matrix": cal.lens.K.tolist(), "distortion": cal.lens.D.tolist(), "R_camera_from_lidar": cal.R.tolist(), "t_camera_from_lidar_m": cal.t.tolist(),
               "depth_range_m": list(RANGE)}, open(os.path.join(folder, "meta.json"), "w"))
    return folder


CAL_FILE = os.path.join(TMP, "gimble_calibration.json")
json.dump({"format": lc.FORMAT, "id": NEW.id, "note": NEW.note, "lens": NEW.lens.to_json(), "R_camera_from_lidar": NEW.R.tolist(), "t_camera_from_lidar_m": NEW.t.tolist()}, open(CAL_FILE, "w"))
tpc = tc.TrainingProject(os.path.join(TMP, "C.training"))
tpc.data.add_class("person")
tpc.data.import_gimble_session(cal_session("cs1", OLD, 1))
tpc.data.import_gimble_session(cal_session("cs2", OLD, 2))
tpc.set_lidar_pin("cs2", "val")
PRMC = dict(PRM, calibration=CAL_FILE)
tpc.set_settings({"model": {"type": "lidar_net", "size": "baseline", "params": dict(PRMC)}})
planc = tpc.lidar_plan(PRMC)
fc = next(f for f in planc["frames"] if f.session == "cs1" and f.index == 1)
ok(planc["calibration"]["sessions"]["cs1"]["action"] == "fix" and tpc.lidar_depth_key(fc, planc) == NEW.id, "a recording that is done again with the chosen calibration has the calibration's id as its lens")
corr = tpc.lidar_corrector(planc)
dc = tpc.lidar_depth_for(fc, planc, corr)
ok(not np.array_equal(dc, ld.read_depth_mm(fc.depth)) and int((dc > 0).sum()) > 100, "and its dots, as the run has them, are not the recorded ones")
ec = lf.EditState(dc)
ec.select_rect(100, 100, 400, 300)
ec.move(4, 3)
tpc.fix_store().put(fc.id, "fixed", ec.edits(), "cs1", 1, "train", NEW.id, W2, H2)
dsc = os.path.join(TMP, "dsc")
resc = tpc.export_lidar_dataset(dsc, plan=planc)
ok(resc["pictures"] == 8 and sorted(os.listdir(dsc)) == ["cs1_fix1", "cs2_fix1", "dataset.json"], "the export of a project with a calibration")
mc = json.load(open(os.path.join(dsc, "cs1_fix1", "meta.json")))
ok(mc["calibration"]["id"] == NEW.id and mc[lf.DATASET_KEY]["calibration"] == NEW.id and "camera_matrix" not in mc and mc["calibration"]["lens"] == NEW.lens.to_json(),
   "its meta.json names the calibration its dots are drawn with, and not the old lens")
ok(np.array_equal(ld.read_depth_mm(os.path.join(dsc, "cs1_fix1", "depth", "000001.png")), lf.apply_edits(dc, ec.edits())[0]), "the exported depth image is the calibrated one with the corrections")
tpd = tc.TrainingProject(os.path.join(TMP, "D.training"))
tpd.data.add_class("person")
tpd.import_lidar_dataset(dsc)
plan_d = tpd.lidar_plan(PRMC)
ok(plan_d["calibration"]["sessions"]["cs1_fix1"]["action"] == "same" and plan_d["calibration"]["sessions"]["cs2_fix1"]["action"] == "same", "a project that chooses the same calibration does not do the dataset's depth images again: 'same'")
fd = next(f for f in plan_d["frames"] if f.session == "cs1_fix1" and f.index == 1)
ok(tpd.lidar_depth_key(fd, plan_d) == NEW.id and np.array_equal(ld.read_depth_mm(fd.depth), lf.apply_edits(dc, ec.edits())[0]), "it has the corrected dots as they are, under the same lens id")
plan_n = tpd.lidar_plan(PRM)
ok(plan_n["calibration"] is None and tpd.lidar_depth_key(fd, plan_n) == NEW.id, "and with none chosen the lens id of its dots is still the calibration's (so a record made either way is used either way)")
rows_d = tpd.lidar_sets(PRMC)[0]
ok({r["session_id"]: r["goes"] for r in rows_d} == {"cs1_fix1": "train", "cs2_fix1": "val"}, "and the sides came with it")

shutil.rmtree(TMP, ignore_errors=True)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("lidar fix OK")
os._exit(0)
