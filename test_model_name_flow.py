"""The name a person types in the Trainer's "Model name" box goes with the model: into the .json next to a box model, into the header of a LiDAR network and of a distance model, and the
Workbench's Trained models and Model testing lists show it as the model's Name (they showed the file's name, and the typed name only under "Made by").  A model with no typed name
keeps the file's name, a name given by Rename model wins over both, and a model trained before this has nothing to show but its file's name.
What this cannot show: a real training run end to end (the jobs are not run here; the Trainer tests look at the job each run is given)."""
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
ANN = os.path.join(HERE, "addons_src", "annotator", "app")
TRN = os.path.join(HERE, "addons_src", "trainer")
for p in (HERE, os.path.join(HERE, "dev_addons", "workbench"), TRN, os.path.dirname(ANN), ANN):
    sys.path.insert(0, p)
import model_library as ml  # noqa: E402
import lidar_model as lm  # noqa: E402
import wb_models  # noqa: E402

T = tempfile.mkdtemp(prefix="opara_name_")

# ---------------------------------------------------------------- a box model: the name is in its .json
src = os.path.join(T, "best.pt")
open(src, "wb").write(b"weights")
models = os.path.join(T, "Models")
os.makedirs(os.path.join(models, "Assist"))
named = ml.save_version(models, "assist", src, "s", "Ian", classes=["cup"], scores=None, based_on=None, ts=time.time(), name="Walk 3 strided")
plain = ml.save_version(models, "assist", src, "s", "Ian", classes=["cup"], scores=None, based_on=None, ts=time.time() + 100)
assert ml.read_info(named)["name"] == "Walk 3 strided" and ml.read_info(named)["trainer"] == "Ian", "the name is kept apart from who trained it"
assert "name" not in ml.read_info(plain), "no typed name: nothing is written"
e_named = {"file": os.path.basename(named), "key": "assist", "info": wb_models.info_of(named, "assist")}
e_plain = {"file": os.path.basename(plain), "key": "assist", "info": wb_models.info_of(plain, "assist")}
assert wb_models.describe(e_named)["name"] == "Walk 3 strided", "the list shows the name that was typed"
assert wb_models.describe(e_named)["trainer"] == "Ian"
assert wb_models.describe(e_plain)["name"] == os.path.splitext(os.path.basename(plain))[0], "no typed name: the file's name, as before"
e_renamed = dict(e_named, name="Renamed in the list")
assert wb_models.describe(e_renamed)["name"] == "Renamed in the list", "Rename model wins"
e_old = {"file": "Small_2026-10-01_1200_Ian.pt", "key": "assist", "info": {"trainer": "Ian", "size": "s"}}
assert wb_models.describe(e_old)["name"] == "Small_2026-10-01_1200_Ian", "a model made before this has only its file's name"
assert wb_models.describe({"file": "x.pt", "key": "assist"})["name"] == "x", "an entry with no info at all does not fail"

# ---------------------------------------------------------------- a LiDAR network: the name is in its header
h = lm.make_header("s", (64, 48), (320, 240), 30.0, 0.3, params=1234, trained={"trainer": "Ian", "name": "Stride 11, train 10 : val 1", "epochs": 3}, created=time.time())
f = lm.write(os.path.join(T, "lidar_s_2026-12-03_1022.oplm"), h, b"w")
info = wb_models.info_of(f, "distance")
assert info["name"] == "Stride 11, train 10 : val 1" and info["trainer"] == "Ian"
row = wb_models.describe({"file": os.path.basename(f), "key": "distance", "info": info})
assert row["name"] == "Stride 11, train 10 : val 1" and row["trainer"] == "Ian"
h2 = lm.make_header("s", (64, 48), (320, 240), 30.0, 0.3, params=1234, trained={"trainer": "Ian", "name": None, "epochs": 3}, created=time.time())
f2 = lm.write(os.path.join(T, "lidar_s_2026-12-03_1023.oplm"), h2, b"w")
row2 = wb_models.describe({"file": os.path.basename(f2), "key": "distance", "info": wb_models.info_of(f2, "distance")})
assert row2["name"] == "lidar_s_2026-12-03_1023", "no typed name: the file's name"

# ---------------------------------------------------------------- the jobs are given the typed name, apart from "trainer"
for fn, needle in (("train_lidar_job.py", '"name": job.get("model_name") or None'), ("train_classical_job.py", '"name": job.get("model_name") or None'),
                   ("train_nn_job.py", '"name": job.get("model_name") or None')):
    assert needle in open(os.path.join(TRN, fn), encoding="utf-8").read(), fn + " writes the typed name into the model it saves"
assert 'name=job.get("model_name") or None' in open(os.path.join(TRN, "job_common.py"), encoding="utf-8").read()
core = open(os.path.join(TRN, "trainer_core.py"), encoding="utf-8").read()
assert core.count('"model_name": (m.get("name") or "").strip()') == 2, "both kinds of run (boxes and LiDAR) put the typed name in the job"

shutil.rmtree(T, True)
shutil.rmtree(UD, True)
print("OK test_model_name_flow", flush=True)
