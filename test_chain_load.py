"""The Chain Generator as an add-on (addons_src/chain) and how its input is loaded (chain_core.py, chain_tab.py).

Loading the input assembly used to take seconds on the window's own thread (every part rebuilt, every face meshed, and the bounding box of the whole solid measured again for every face).  Now:
the bounding box is measured once per body, the last few loaded inputs are kept, and a new input is loaded on a thread of its own: the window is there at once, says that the input is loading,
keeps Solve off until it is there, and never uses the answer of an input that has been replaced meanwhile.  Where no thread can be used the input is loaded on the window's thread.
It also checks that the Chain Generator is a real add-on: its manifest and its catalog entry are the same, it is not in a normal release, and a Playground build carries it.
python test_chain_load.py"""
import faulthandler
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import zipfile

faulthandler.dump_traceback_later(280, exit=True)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "chain"))
sys.path.insert(0, os.path.join(HERE, "tools"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("OPARA_NO_UPDATE", "1")
os.environ.pop("OPARA_CHAIN_SYNC_LOAD", None)
os.environ["OPARA_CHAIN_NO_TIMER"] = "1"

import numpy as np
from PyQt6.QtWidgets import QApplication, QMessageBox

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.information = staticmethod(lambda *a, **k: None)
app = QApplication.instance() or QApplication([])

import addons
import chain_core as cc
import chain_tab as ct
import exchange
import pm_model as pm
import asm_model as am
from build123d import Box, Cylinder, Pos


def asm_of(solid, name="Plate"):
    """An input assembly with one part (the solid is kept inside it)."""
    d = pm.Document()
    d.add(pm.new_feature("imported", brep=exchange.pack(solid), source="x.step"))
    a = am.Assembly()
    path = a.embed_part(name, "part", json.loads(d.to_json()))
    a.add_component(path, name, pos=(0, 0, 0), fixed=True)
    return a.to_json()


def plate(n, pitch=12.0):
    """A plate with n x n holes: many faces (the case that was slow)."""
    w = n * pitch + 20
    p = Box(w, w, 10)
    for i in range(n):
        for j in range(n):
            p = p - Pos(-w / 2 + 20 + i * pitch, -w / 2 + 20 + j * pitch, 0) * Cylinder(3, 20)
    return p


def settle(ms=0):
    t0 = time.time()
    while True:
        app.processEvents()
        if (time.time() - t0) * 1000 >= ms:
            return


# ------------------------------------------------------------------------------------------------------------------------------------ 1. the add-on
man = json.load(open(os.path.join(HERE, "addons_src", "chain", "addon.json")))
ok(man["id"] == "chain" and man["name"] == "Chain Generator" and man["tabs"][0]["kind"] == "chain" and man["tabs"][0]["file_types"] == [".chain"], "addons_src/chain/addon.json is the manifest of the add-on 'chain'")
ok(addons.CATALOG["chain"]["name"] == man["name"] and addons.CATALOG["chain"]["description"] == man["description"], "the catalog says the same as the manifest")
ok(addons.CATALOG["chain"]["project_marker"] == man["tabs"][0]["project_folder"], "and knows its project folders")
ok("chain" in addons.shipped() and "chain" in addons.NOT_RELEASED and not addons.offered("chain"), "it ships with the Playground but is not in a normal OpenPara yet (addons.NOT_RELEASED)")
ok(not os.path.exists(os.path.join(HERE, "dev_addons", "chain")), "and it is not in dev_addons/ any more")
import build_addons
out = tempfile.mkdtemp(prefix="opara_dist_")
idx = build_addons.build(os.path.join(out, "release"), release=True)
idx2 = build_addons.build(os.path.join(out, "playground"))
ok("chain" not in idx["addons"] and not os.path.exists(os.path.join(out, "release", "addon-chain.zip")), "a release does not carry it")
names = zipfile.ZipFile(os.path.join(out, "playground", "addon-chain.zip")).namelist() if "chain" in idx2["addons"] else []
ok(all(f in names for f in ("addon.json", "chain_core.py", "chain_tab.py", "chain_view.py", "chain_solver.py", "chain_icons.py", "chain_scenes.py")), f"a Playground build carries it with all its files ({len(names)} files)")
ok("addon-chain.zip" in open(os.path.join(HERE, ".github", "workflows", "release.yml"), encoding="utf-8").read(), "the release workflow checks that it is not in the release")
ok("addons.install('chain')" in open(os.path.join(HERE, ".github", "workflows", "playground.yml"), encoding="utf-8").read(), "and the Playground workflow installs it in its smoke test")
shutil.rmtree(out, ignore_errors=True)

# ------------------------------------------------------------------------------------------------------------------------------------ 2. the bounding box is measured once per body
text_small = asm_of(Box(40, 40, 40), "Cube")
sc = cc.Scene(text_small)
b = sc.bodies[0]
# the look the assembly window gives a component: its colour (None: the program's part colour) and opacity, the face of each triangle, and the edge lines
V0, F0 = b.mesh()
ids = b.face_ids()
ok(b.color is None and abs(b.opacity - 1.0) < 1e-9, f"a body has its component's colour (none set: the program's part colour) and opacity ({b.color}, {b.opacity})")
ok(len(ids) == len(F0) and len(set(ids.tolist())) == 6, f"every triangle knows its face: {len(ids)} triangles on {len(set(ids.tolist()))} faces of the cube")
polys0, sharp0 = b.edges()
ok(len(polys0) == 12 and sharp0 is not None and bool(np.all(sharp0)), f"the 12 edges of the cube, all sharp ({len(polys0)} lines)")
ok(all(np.all(np.abs(q) <= 20.0 + 1e-6) for q in polys0), "and they lie on the cube, where the assembly puts it")
ok(b.edges() is b.edges(), "the edges are found once per body")


class Counting:
    """The solid, counting how often its bounding box is asked for."""

    def __init__(self, s):
        self.s, self.n = s, 0

    def bounding_box(self):
        self.n += 1
        return self.s.bounding_box()

    def __getattr__(self, k):
        return getattr(self.s, k)


b.solid = Counting(b.solid)
b._mesh = b._size = None
V, F = b.mesh()
ok(len(F) >= 12 and b.solid.n == 1, f"a cube of {len(F)} triangles: its bounding box was measured once, not once per face ({b.solid.n})")
b.mesh()
b.size()
ok(b.solid.n == 1 and abs(b.size() - 40.0) < 1e-6, "and never again (size 40)")

# ------------------------------------------------------------------------------------------------------------------------------------ 3. the kept inputs
text_big = asm_of(plate(12))
t = time.time()
sync = cc.load_scene(text_big, cache=False)
T_SYNC = time.time() - t
nfaces = sum(len(bd.solid.faces()) for bd in sync.bodies)
print(f"     (a plate with {nfaces} faces: {T_SYNC:.2f} s to load on one thread)", flush=True)
ok(len(sync.bodies) == 1 and all(len(bd._mesh[1]) > 0 for bd in sync.bodies), "a loaded input has its meshes made already (what the window draws)")
cc.clear_cache()
ok(cc.cached_scene(text_big) is None, "nothing is kept at first")
a1 = cc.load_scene(text_big)
t = time.time()
a2 = cc.load_scene(text_big)
T_HIT = time.time() - t
ok(a1 is a2 and cc.cached_scene(text_big) is a1 and T_HIT < 0.05, f"the same input again is the same Scene, at once ({T_HIT * 1000:.1f} ms)")
ok(a1.bodies[0].mesh()[0].shape == sync.bodies[0].mesh()[0].shape and np.allclose(a1.bounds()[0], sync.bounds()[0]) and np.allclose(a1.bounds()[1], sync.bounds()[1]), "and it is the same as one loaded without the cache")
for k in range(4):
    cc.load_scene(asm_of(Box(10 + k, 20, 30), f"Box{k}"))
ok(cc.cached_scene(text_big) is None and len(cc._CACHE) == cc.CACHE_SIZE, f"only the last {cc.CACHE_SIZE} inputs are kept")
ok(hasattr(exchange, "_MESH_LOCK"), "the mesh cache of exchange.py has a lock (two threads rebuild parts)")

# ------------------------------------------------------------------------------------------------------------------------------------ 4. the window loads the input on a thread
cc.clear_cache()
tab = ct.make_tab()
tab.resize(1100, 700)
tab.show()
settle()
beats = []
last = [time.time()]


def beat():
    now = time.time()
    beats.append(now - last[0])
    last[0] = now


from PyQt6.QtCore import QTimer
hb = QTimer()
hb.setInterval(10)
hb.timeout.connect(beat)
hb.start()
tab.p["source"] = cc.source_from_text(text_big, "Perforated plate", "assembly")
tab.p["path"] = {"mode": "line", "points": [[-90, 0, 40], [90, 0, 40]]}
t = time.time()
tab.load_scene()
T_CALL = time.time() - t
ok(tab.loader is not None and tab.scene is None, f"loading starts and the call comes back at once ({T_CALL * 1000:.0f} ms, loading on its own takes {T_SYNC:.2f} s)")
ok(T_CALL < 0.5 * T_SYNC and T_CALL < 1.0, "this window's thread was not the one that loaded")
ok("loading" in tab.lbl_scene.text().lower(), f"the window says so ('{tab.lbl_scene.text()}')")
tab.sync_sim()
ok(tab.sim is None and not tab.btn_settle.isEnabled() and not tab.btn_lock.isEnabled(), "the live chain waits for it (a chain started before the plate is there would fall through it)")
last[0] = time.time()
ok(tab.wait_input(), "wait_input() waits until it is there")
hb.stop()
gap = max(beats) if beats else 0.0
print(f"     (the window's longest pause while the input loaded: {gap * 1000:.0f} ms; {len(beats)} beats)", flush=True)
ok(tab.scene is not None and tab.loader is None and len(tab.scene.bodies) == 1, "the input is there")
ok(tab.scene.bodies[0].mesh()[0].shape == sync.bodies[0].mesh()[0].shape and np.allclose(tab.scene.bounds()[1], sync.bounds()[1]), "and it is what loading it on one thread gives")
ok(tab.lbl_scene.text() == "" and tab.sim is not None and tab.btn_settle.isEnabled(), f"the loading line is gone once the parts are there ('{tab.lbl_scene.text()}'), and the live chain starts over it")
ok(tab.lst_bodies.count() == 1 and tab.lst_bodies.isEnabled(), "the part is listed")
t = time.time()
tab.load_scene()
ok(tab.loader is None and tab.scene is cc.cached_scene(text_big) and time.time() - t < 0.3, f"opened again it is there at once ({(time.time() - t) * 1000:.0f} ms)")

# ------------------------------------------------------------------------------------------------------------------------------------ 5. an input that is replaced while it loads
cc.clear_cache()
tab.p["source"] = cc.source_from_text(text_big, "Perforated plate", "assembly")
tab.load_scene()
first = tab.loader
g1 = tab.gen
text_b = asm_of(Box(30, 30, 30), "Cube B")
tab.p["source"] = cc.source_from_text(text_b, "Cube B", "assembly")
tab.load_scene()
ok(tab.gen == g1 + 1 and tab.loader is not first and first in tab.old_loaders, "a second input while the first loads: the first is let go")
tab.wait_input()
for j in list(tab.old_loaders):
    j.wait(60000)
settle(50)
ok(tab.scene is not None and [b.name for b in tab.scene.bodies] == ["Cube B"], f"when the first one is done its answer is not used ({[b.name for b in tab.scene.bodies]})")
ok(not tab.old_loaders and cc.cached_scene(text_big) is not None, "the thread is gone, and its work is kept for the next time")
tab.remove_source()
ok(tab.scene is None and tab.loader is None, "removing the input leaves nothing loading")

# ------------------------------------------------------------------------------------------------------------------------------------ 6. an input that cannot be loaded, and no thread to use
bad = {"asm": "this is not an assembly", "name": "Broken", "origin": "assembly", "from": "x"}
tab.p["source"] = bad
tab.load_scene()
tab.wait_input()
settle(50)
ok(tab.scene is None and tab.loader is None and "could not be loaded" in tab.msg.text(), f"an input that cannot be loaded says why ('{tab.msg.text()[:60]}')")

cc.clear_cache()
tab.p["source"] = cc.source_from_text(text_b, "Cube B", "assembly")
os.environ["OPARA_CHAIN_SYNC_LOAD"] = "1"
tab.load_scene()
ok(tab.loader is None and tab.scene is not None and len(tab.scene.bodies) == 1, "OPARA_CHAIN_SYNC_LOAD=1: loaded on the window's thread, as before")
del os.environ["OPARA_CHAIN_SYNC_LOAD"]

cc.clear_cache()
tab.start_loader = lambda text: False
tab.load_scene()
ok(tab.loader is None and tab.scene is not None, "a thread that cannot be started: loaded on the window's thread")
del tab.start_loader

cc.clear_cache()
real_load = cc.load_scene
main = threading.main_thread()


def only_here(text, cache=True):
    if threading.current_thread() is not main:
        raise RuntimeError("no OpenCascade on a thread here")
    return real_load(text, cache)


cc.load_scene = only_here
tab.load_scene()
tab.wait_input()
settle(50)
cc.load_scene = real_load
ok(tab.scene is not None and len(tab.scene.bodies) == 1 and tab.loader is None, "a thread that fails: the input is loaded on the window's thread, and the window works")

# ------------------------------------------------------------------------------------------------------------------------------------ 7. the live chain waits for the input; closing waits for the thread
cc.clear_cache()
ex = cc.example_project()
tab.p = ex
tab.reset_state()
tab.load_scene()
tab.sync_sim()
ok(tab.loader is not None and tab.sim is None, "the live chain is not started while the input loads")
tab.wait_input()
tab.sync_sim()
ok(tab.sim is not None and tab.scene is not None and len(tab.scene.bodies) == 3, "and when the input is there it starts, with the input's three bodies to touch")

cc.clear_cache()
tab.p["source"] = cc.source_from_text(text_big, "Perforated plate", "assembly")
tab.load_scene()
j = tab.loader
t = time.time()
tab.shutdown()
ok(not j.isRunning() and tab.loader is None and not tab.old_loaders, f"closing the window waits for the thread to end ({time.time() - t:.2f} s)")
settle(50)
tab.deleteLater()
settle(50)

# ------------------------------------------------------------------------------------------------------------------------------------ 8. a window that opens a saved project with an input
cc.clear_cache()
folder = os.path.join(tempfile.mkdtemp(prefix="opara_chain_"), "Saved.chain")
p = cc.example_project("Saved")
cc.save(p, folder)
t = time.time()
t2 = ct.make_tab(None, folder)
T_OPEN = time.time() - t
ok(t2.loader is not None or t2.scene is not None, f"a saved chain opens ({T_OPEN * 1000:.0f} ms) and its input loads")
t2.wait_input()
ok(len(t2.scene.bodies) == 3 and t2.lst_bodies.count() == 3, "with its three parts, listed in the Scene")
t2.shutdown()
shutil.rmtree(os.path.dirname(folder), ignore_errors=True)

if FAILS:
    print(f"\n{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("\nall ok")
print("OK chain load")
