"""Copy and paste of an ANALYSIS block in the Workbench (wb_clip.py): a 3D Static Structural block that has its part wired in, a setup made in its open window and a solution is copied as it
stands now.  The copy holds its own setup and its own folder, opens in a window of its own, and (having no wires) says incomplete until a part is wired into it; then Update gives the same answer
and the original is untouched.
python test_wb_clip_analysis.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(290, exit=True)
import json
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "parametric", "render", "motor"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
for name in ("workbench", "solid_fea", "thermal3d", "thermal2d"):
    shutil.copytree(os.path.join(HERE, "dev_addons", name), os.path.join(DEV, name), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

import numpy as np
from PyQt6.QtWidgets import QApplication, QMessageBox
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.information = staticmethod(lambda *a, **k: None)
import addons
import ext
addons.startup()
addons.register_extensions(ext)

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


import gpd_app
import pm_model as pm
import sk_tools as sk
import wb_clip as clip
import wb_project as wp
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
clip.pointer_scene = lambda tab: None
KEYS = ("geometry", "setup", "solution", "results")


def bar_json(depth):
    """A bar 100 x 10 (a rectangle on the top plane) extruded by the parameter H."""
    d = pm.Document()
    d.params = {"H": str(depth)}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    r = sk.add_rect_corner(m, (0, 0), (100, 10))
    m.add_con("dim_h", [("ln", r["lns"][0])], value=100.0)
    m.add_con("dim_v", [("ln", r["lns"][1])], value=10.0)
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    return json.loads(d.to_json())


def face(win, n):
    return next(f["id"] for f in win.geom["faces"] if np.dot(f["normal"], n) > 0.99)


def state(n):
    return json.loads(n.data["files"]["state.sim"]["text"])["setup"]


def select(*nodes):
    W.scene.clearSelection()
    for n in nodes:
        W.scene.items_by_id[n.id].setSelected(True)


nBar = W.add_block("part", 40, 60, title="Bar", data={"doc": bar_json(10)})
nA = W.add_block("solid", 400, 60, title="Bar analysis")
W.scene.make_link(nBar.id, "geometry", nA.id, "geometry")
done, failed = W.refresh_project()
ok(done == 1 and not failed, f"(the part is wired into the analysis and refreshed: {failed})")
w = W.open_cell(nA.id, "setup")
left, right = face(w, [-1, 0, 0]), face(w, [1, 0, 0])
w.select_faces([left])
w.add_support("fixed")
w.select_faces([right])
w.add_load("force", {"f": [1000.0, 0.0, 0.0]})
w.set_size("6")
w.inputs_changed()
W.sync_editors()
done, failed = W.update_project()
ok(done == 1 and not failed and all(P.status(nA.id, k) == wp.OK for k in KEYS), f"(it is solved: every cell is ok; {failed})")
umax = w.result["umax"]
ok(abs(umax - 0.005) / 0.005 < 0.03, f"(u = F L / (A E) = 0.005 mm: {umax})")

# a second load is added in the open window and not read back yet: the copy has it
top = face(w, [0, 0, 1]) if any(np.dot(f["normal"], [0, 0, 1]) > 0.99 for f in w.geom["faces"]) else face(w, [0, 1, 0])
w.select_faces([top])
w.add_load("force", {"f": [0.0, 0.0, -1.0]})
w.inputs_changed()
ok(len(state(nA)["loads"]) == 1, "(the block still holds one load: the second is only in the window)")
select(nA)
ok(clip.copy_blocks(W) == 1, "Copy on the analysis")
ok(len(state(nA)["loads"]) == 2, "copying read the window back first")
nl = len(P.links)
made = clip.paste_blocks(W)
c = made[0]
ok(len(made) == 1 and c.kind == "solid" and c.title == "Bar analysis copy" and len(P.links) == nl, f"Paste adds a 3D Static Structural block with no wire ({c.title})")
ok(len(state(c)["loads"]) == 2 and len(state(c)["supports"]) == 1, f"the copy has the supports and both loads ({len(state(c)['supports'])}, {len(state(c)['loads'])})")
ok(any(k.startswith("source/") for k in c.data["files"]) and c.data["files"] is not nA.data["files"], "and a folder of its own with the part in it")
ok(all(P.status(c.id, k) == wp.INCOMPLETE for k in KEYS), f"with no wire every cell says incomplete ({[P.status(c.id, k) for k in KEYS]})")
ok("wire it again" in W.line.text(), f"and the status line says it takes its data from a wire ({W.line.text()[-70:]})")
ok(P.status(nA.id, "geometry") == wp.OK and P.status(nA.id, "setup") == wp.OK and P.incoming(nA.id, "geometry") is not None, f"the original keeps its wire and its geometry and setup are ok ({[P.status(nA.id, k) for k in KEYS]}; its solution says update because of the second load)")

# the copy opens in a window of its own, with the setup
w2 = W.open_cell(c.id, "setup")
ok(w2 is not None and w2 is not w and w2.geom is not None, "the copy opens in a window of its own with the part in it")
ok(len(w2.setup["supports"]) == 1 and len(w2.setup["loads"]) == 2, f"showing its supports and loads ({len(w2.setup['supports'])}, {len(w2.setup['loads'])})")
W.sync_editors()
ok(len(state(nA)["loads"]) == 2 and len(state(c)["loads"]) == 2, "each block keeps its own state")

# wire the part into the copy: Update gives the answer, the original keeps its result
W.scene.make_link(nBar.id, "geometry", c.id, "geometry")
done, failed = W.update_project(only={c.id})
ok(not failed and all(P.status(c.id, k) == wp.OK for k in KEYS), f"with the part wired in, Update makes every cell of the copy ok ({[P.status(c.id, k) for k in KEYS]}, {failed})")
wc = W.editor_of(c.id)
ok(len(state(c)["loads"]) == 2 and len(state(c)["supports"]) == 1, "the setup of the copy came through the refresh")
done, failed = W.update_project(only={nA.id})
ok(not failed and all(P.status(nA.id, k) == wp.OK for k in KEYS), f"the original is solved with its two loads too ({failed})")
wo = W.editor_of(nA.id)
ok(wc is not None and wc.result is not None and wo.result is not None and abs(wc.result["umax"] - wo.result["umax"]) < 1e-9 * max(1.0, abs(wo.result["umax"])) + 1e-12,
   f"and the copy gives the answer of the original ({wc.result['umax'] if wc and wc.result else None} and {wo.result['umax'] if wo.result else None}; one load gave {umax})")

print("\nFAILED: %d" % len(FAILS) if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
