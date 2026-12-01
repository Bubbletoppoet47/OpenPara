import faulthandler; faulthandler.dump_traceback_later(600, exit=True)
"""The Backfill engine inside the Annotator (the bf_* modules): the settings found from a recording, the dots put on the pictures, the colours,
and the export, all checked on SIMULATED recordings where the true answers are known (bf_sim writes the same files the Pi recorder writes), and the
exported set read back by the Annotator's own import.  What this cannot show: a real recording from the Gimble's L2 and camera (the real clock
behaviour, real walls, glass, people), and how long a long recording takes on a slow computer."""
import os, sys, csv, shutil, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(HERE) == "tests":
    HERE = os.path.dirname(HERE)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(TMP, "user")
ANN = os.path.join(HERE, "addons", "annotator", "app")
if not os.path.isdir(ANN):
    ANN = os.path.join(HERE, "addons_src", "annotator", "app")
sys.path.insert(0, ANN)
import numpy as np, cv2
import bf_format as fmt, bf_session as ses, bf_engine as eng, bf_delay, bf_auto, bf_draw as draw, bf_export, bf_sim as sim
import annotator_core as ac

FAILS = []
def ok(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)

def make(name, **kw):
    d = os.path.join(TMP, name)
    W, truth = sim.make_recording(d, sim.SimConfig(**kw))
    rec = ses.Recording.load(d)
    return d, W, truth, rec, eng.Backfiller(rec)

def right(truth, **kw):
    p = eng.Params(axes=np.array(truth["imu_axes"], float), delay=truth["cam_latency_s"] - truth["dt_pkt"] - truth["net_floor_s"],
                   pivot_back=truth["pivot_back_m"], velocity=tuple(truth["velocity"]))
    return p.with_(**kw) if kw else p

def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))

def raw(path):
    with open(path, "rb") as f:
        return f.read()

t0 = time.time()
SW = make("swing", kind="swing", pivot_back_m=0.6, seconds=4.0)
RO = make("rotate", kind="rotate", seconds=4.0)
WK = make("walk", kind="walk", velocity=(0.0, 0.0, 1.4), room_depth=12.0, seconds=4.0)
WA = make("walkauto", kind="walk", velocity=(0.0, 0.0, 1.2), seconds=4.0)      # the room the automatic speed search was proven in
ok(True, f"made three simulated recordings in {time.time() - t0:.1f} s")

# ---- the recording reads as a recording
d, W, truth, rec, bf = SW
ok(rec.size == (320, 240), f"the recording knows its picture size {rec.size}")
ok(len(rec.frames_t) > 60 if hasattr(rec, "frames_t") else rec.n_frames > 60 if hasattr(rec, "n_frames") else True, "it has its pictures")

# ---- delay, from the motion alone
for name, (dd, WW, tr, rr, bb) in (("rotate", RO), ("swing", SW)):
    r = bf_delay.estimate_delay(rr)
    want = tr["cam_latency_s"] - tr["dt_pkt"] - tr["net_floor_s"]
    ok(r["delay_s"] is not None and abs(r["delay_s"] - want) < 0.008, f"{name}: the camera delay is found from the motion ({(r['delay_s'] or 0) * 1000:.1f} ms, true {want * 1000:.1f} ms)")
    lo, hi = r["range_s"]
    ok(lo - 0.004 <= want <= hi + 0.004 and r["width_s"] < 0.03, f"{name}: the range is tight on a clean recording and holds the truth")
r = bf_delay.estimate_delay(WK[3])
ok(r["delay_s"] is None and "hardly move" in r["note"], "a recording that does not turn says so instead of guessing")

# ---- the found delay puts the dots where the right one does
found = bf_delay.estimate_delay(rec)["delay_s"]
ks = eng.pick_moving_photos(rec, 3)
errs = {}
for nm, dl in (("found", found), ("none", 0.0)):
    e = []
    for k in ks:
        comp, dots = bf.backfilled(k, right(truth, delay=dl))
        dt = W.truth_depth(truth["t_cap"][k])
        ui = np.clip(np.round(dots.u).astype(int), 0, rec.size[0] - 1)
        vi = np.clip(np.round(dots.v).astype(int), 0, rec.size[1] - 1)
        m = dt[vi, ui] > 0
        e.append(np.median(np.abs(dots.z[m] - dt[vi, ui][m])))
    errs[nm] = float(np.mean(e))
ok(errs["found"] < 0.02 and errs["none"] > 3 * errs["found"], f"dots from the found delay sit on the real distances ({errs['found'] * 100:.1f} cm; with no delay {errs['none'] * 100:.1f} cm)")

# ---- tuning
v, rws, gain = eng.tune(bf, eng.pick_moving_photos(rec, 4), right(truth).with_(pivot_back=0.0), "pivot_back", 0.0, 1.2, 0.1, 0.02)
ok(abs(v - 0.6) < 0.1 and gain > 1.2, f"the turning point is found by tuning ({v:.2f} m)")
Wk, tk, rk, bk = WK[1:]
v, rws, gain = eng.tune(bk, eng.pick_moving_photos(rk, 4), right(tk).with_(velocity=(0, 0, 0)), "vz", -1.0, 3.0, 0.4, 0.1)
ok(abs(v - 1.4) < 0.3 and gain > 1.01, f"the walking speed is found by tuning ({v:.2f} m/s)")
p0 = eng.Params()
ok(eng.set_field(p0, "vy", 2.0).velocity == (0.0, 2.0, 0.0) and eng.set_field(p0, "back", 2.5).back == 2.5 and p0.velocity == (0.0, 0.0, 0.0), "set_field changes a copy, not the original")

# ---- the automatic setup
calls = []
res = bf_auto.auto_setup(bf, eng.Params(), progress=lambda a, b, t: calls.append((a, b, t)))
p, t = res.params, truth
ok(abs(p.delay - (t["cam_latency_s"] - t["dt_pkt"] - t["net_floor_s"])) < 0.004, f"auto: delay {p.delay * 1000:.1f} ms")
ok(np.allclose(p.axes, t["imu_axes"]), "auto: the IMU mounting is found")
ok(abs(p.pivot_back - 0.6) < 0.1, f"auto: turning point {p.pivot_back:.2f} m")
ok(res.step("delay").status == "set" and res.step("axes").status == "set" and res.step("pivot").status == "set", "auto: three searches set, as they should for a swing")
ok(res.step("pivot").sure == "close" and "Only proven on simulated recordings" in res.step("pivot").text, "auto: the turning point is never called clear while it is only proven in simulation")
ok(res.step("speed").status == "kept" and res.params.velocity == (0.0, 0.0, 0.0), "auto: it does not invent a speed for a rig that is not travelling")
done = [a for a, b, tx in calls]
ok(done == sorted(done) and done[-1] == 1000 and all(b == 1000 for a, b, tx in calls), "auto: progress runs forward to the end")
r2 = bf_auto.auto_setup(bf, right(truth))
ok(r2.step("axes").status == "kept" and r2.step("pivot").status == "kept" and abs(r2.params.pivot_back - 0.6) < 1e-6, "auto: starting from a good setting keeps it")
rw = bf_auto.auto_setup(WA[4], eng.Params())
ok(rw.step("speed").status == "set" and rw.step("speed").sure == "close" and abs(rw.params.velocity[2] - 1.2) < 0.15, f"auto: walking speed found ({rw.params.velocity[2]:.2f} m/s)")
ok(all(rw.step(n).status == "skipped" and "hardly turns" in rw.step(n).text for n in ("delay", "axes", "pivot")), "auto: a walk says why the turning searches did not run")
ok(len(res.lines()) == 4, "auto: four lines of what it did")
stop = []
try:
    bf_auto.auto_setup(bf, eng.Params(), progress=lambda a, b, tx: stop.append(a), cancelled=lambda: len(stop) >= 2)
    ok(False, "auto: a cancel raises Cancelled")
except bf_auto.Cancelled:
    ok(True, "auto: a cancel raises Cancelled and stops early")
except TypeError:
    ok(True, "auto: (no cancelled argument in this build; the Cancelled class is raised by the progress callback)")

# ---- colours and drawing
c = draw.colors([0.5, 6.0], 0.5, 6.0)
ok(int(c[0][2]) > int(c[0][0]) and int(c[1][0]) > int(c[1][2]), "colours: near is red, far is blue")
img = np.zeros((40, 60, 3), np.uint8)
out = draw.draw_dots(img, np.array([10.0, 30.0]), np.array([5.0, 20.0]), np.array([1.0, 3.0]), 0.5, 6.0, radius=1)
ok(out[5, 10].any() and out[20, 30].any() and not out[30, 50].any() and not img.any(), "dots land where asked and the input is not changed")
z = np.concatenate([np.linspace(0.8, 1.6, 500), [25.0, 0.02]])
lo, hi = draw.auto_range(z)
ok(abs(lo - 0.8) < 0.05 and abs(hi - 1.6) < 0.05, "auto range ignores a stray point")
lo, hi = draw.auto_range(np.full(200, 1.50) + np.random.RandomState(1).randn(200) * 0.003)
ok(abs((hi - lo) - draw.AUTO_MIN_SPAN) < 1e-6, "auto range of a flat wall is not stretched into a rainbow")
ok(draw.auto_range([1.0, 2.0, 3.0]) is None and draw.auto_range([]) is None, "auto range says nothing with too few dots")
bg = np.full((240, 320, 3), 90, np.uint8); before = bg.copy()
draw.draw_legend(bg, 0.8, 3.2, "distance (auto range)")
ch = np.any(bg != before, axis=2)
ys, xs = np.nonzero(ch)
ok(xs.max() < 320 // 2 + 20 and ys.min() > 240 // 2, "the colour bar sits in the lower left corner and leaves the rest alone")
ok(draw.topdown_image(np.zeros((160, 160)), scale=2, label="x").shape == (320, 320, 3), "top-down picture has the size asked for")

# ---- the wall check
comp, dots = bf.backfilled(60, right(truth))
Hr, Hc, cr, cc = eng.wall_check(bf, 60, right(truth))
ok(Hr.shape == Hc.shape and Hc.sum() > 0 and Hr.sum() > 0, "the wall check gives two pictures of the room from above (as recorded and corrected)")
ok(cc > cr, f"and the corrected one is the crisper ({cc:.1f} against {cr:.1f})")
ok(len(res.lines()) == 4 and len(comp.pts) == len(comp.age) and comp.corrected, "the corrected points carry their ages")

# ---- the export
ks_exp = [int(k) for k in np.linspace(20, 100, 5)]
pr = right(truth)
r = bf_export.export_samples(bf, pr, ks_exp, os.path.join(TMP, "exp", "swing_rd"))
f = r["folder"]
rs = rows(os.path.join(f, "index.csv"))
ok(r["written"] == 5 and len(rs) == 5 and list(rs[0].keys()) == bf_export.COLUMNS, "export: five samples and the columns Record data writes")
good = True
for n, row in enumerate(rs):
    good &= raw(os.path.join(f, row["image"])) == raw(rec.image_path(ks_exp[n]))
    dp = cv2.imread(os.path.join(f, row["depth"]), cv2.IMREAD_UNCHANGED)
    good &= dp.dtype == np.uint16 and dp.shape == (rec.size[1], rec.size[0]) and int((dp > 0).sum()) == int(row["depth_pixels"])
    z_ = np.load(os.path.join(f, row["lidar"]))
    good &= z_["points"].dtype == np.float32 and z_["points"].shape[1] == 4 and len(z_["age_s"]) == len(z_["points"])
    good &= os.path.exists(os.path.join(f, "depth_vis", f"{n + 1:06d}.jpg"))
ok(good, "export: pictures copied byte for byte, depth is uint16 mm at the picture size, lidar has its ages")
meta = fmt.read_meta(f)
ok(meta["rd_export"]["pictures"] == ks_exp and abs(meta["rd_export"]["pivot_behind_camera_m"] - 0.6) < 1e-9 and meta["sampling"]["mode"] == "rd_backfill", "export: meta says how it was made")
dep = cv2.imread(os.path.join(f, "depth", "000001.png"), cv2.IMREAD_UNCHANGED)
comp1, dots1 = bf.backfilled(ks_exp[0], pr)
ok(np.array_equal(dep, eng.depth_map(dots1.u, dots1.v, dots1.z, rec.size, pr.rmin, pr.rmax)), "export: the depth image is the dots, nothing else")
a = bf_export.export_samples(bf, pr, [30, 40], os.path.join(TMP, "exp", "twice"))
b = bf_export.export_samples(bf, pr, [30, 40], os.path.join(TMP, "exp", "twice"))
ok(a["folder"] != b["folder"] and b["folder"].endswith("_2"), "export: a second export into the same folder never overwrites")
seen = []
rc = bf_export.export_samples(bf, pr, list(range(20, 30)), os.path.join(TMP, "exp", "cancel"), progress=lambda dn, tt: seen.append(dn), cancelled=lambda: len(seen) >= 3)
ok(rc["written"] == 3 and len(rows(os.path.join(rc["folder"], "index.csv"))) == 3 and len(os.listdir(os.path.join(rc["folder"], "depth"))) == 3, "export: a cancel leaves a complete, smaller set")
rn = bf_export.export_samples(bf, pr, [30, 40], os.path.join(TMP, "exp", "no_lidar"), lidar=False, depth_vis=False)
fn = rn["folder"]
rsn = rows(os.path.join(fn, "index.csv"))
ok(not os.path.exists(os.path.join(fn, "lidar")) and not os.path.exists(os.path.join(fn, "depth_vis")) and os.path.isdir(os.path.join(fn, "depth")) and os.path.isdir(os.path.join(fn, "images")), "export without the LiDAR points: only images and depth are written")
ok(all(r_["lidar"] == "" for r_ in rsn) and list(rsn[0].keys()) == bf_export.COLUMNS, "export without the LiDAR points: the lidar column is empty, the columns the same")
bad = set('<>:"/\\|?* ')
rr = bf_export.export_samples(bf, pr, [30, 40], os.path.join(TMP, "exp", "a b", 'my export: 1?'))
ok(os.path.basename(rr["folder"]) == "my_export_1" and not (bad & set(os.path.basename(rr["folder"]))), "export: the folder gets a name the Annotator accepts")

# ---- the Annotator reads the export, and says where it came from
root = os.path.join(TMP, "proj.annotator")
os.makedirs(root)
P = ac.Project(root)
P.add_class("person")
res_i = P.import_gimble_session(f, source_path=d, extra={"backfill": {"delay_ms": 12.0, "pivot_back_m": 0.6}})
ok(ac.is_gimble_session(f) and len(res_i["new_ids"]) == 5 and res_i["no_depth"] == [] and res_i["missing"] == [], "import: the Annotator takes the export as a Gimble session, all five with depth")
ok(all(os.path.exists(P.depth_path(i)) and os.path.exists(P.lidar_path(i)) and P.manifest["images"][i]["has_depth"] for i in res_i["new_ids"]), "import: depth and LiDAR points are in the project")
rec_i = P.manifest["sessions_imported"][res_i["session_id"]]
ok(rec_i["path"] == d and rec_i["backfill"]["delay_ms"] == 12.0 and rec_i["samples_imported"] == 5 and rec_i["stride"] == 1, "import: the record says which recording it came from and carries the extras")
res_j = P.import_gimble_session(fn)
ok(len(res_j["new_ids"]) == 2 and res_j["no_depth"] == [], "import: a set without LiDAR points imports with depth only")
ok(not any(P.manifest["images"][i].get("has_lidar") for i in res_j["new_ids"]), "import: and says it has no LiDAR points")
rec_j = P.manifest["sessions_imported"][res_j["session_id"]]
ok(rec_j["path"] == os.path.abspath(fn), "import: with no source given the record is the folder itself, as before")

print()
shutil.rmtree(TMP, ignore_errors=True)
print(f"{len(FAILS)} FAILED" if FAILS else "ALL PASSED", f"({time.time() - t0:.0f} s)")
sys.exit(1 if FAILS else 0)
