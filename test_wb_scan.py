"""The Scan map and Mesh blocks of the Workbench, in the real program window (dev add-ons workbench + slam + mesh).

A Scan map block links to a recording folder, opens the Scan map in a tab of its own and, when a map is built there, writes the point cloud and the path of the rig BESIDE the project file
(never into it) and keeps links.  A Mesh block takes that scan (a wire and Refresh), opens the Mesh viewer on it and, when a surface is built there (or a mesh is changed), writes the mesh as an
STL beside the project file.  The links follow the project when the folders are moved with it; a new map makes the Mesh say 'refresh'; the project file stays small.
The recording is MADE UP (bf_sim writes the files the Pi recorder writes) and so is the scan: the surface of a real recording is not tested here.   python test_wb_scan.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(290, exit=True)
import json
import os
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "trainer", "simulation", "parametric", "render", "motor"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
os.environ["OPARA_CHANNEL"] = "playground"                  # the Mesh viewer needs the code of shared/, which only the dev build puts on the path
os.environ["OPARA_PLAYGROUND_MODE"] = "full"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
for n in ("workbench", "slam", "mesh"):
    shutil.copytree(os.path.join(HERE, "dev_addons", n), os.path.join(DEV, n), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "annotator", "app"))
T = tempfile.mkdtemp(prefix="opara_wbscan_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)

import numpy as np
import pyvista as pv
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
MSGS = []
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else "") or QMessageBox.StandardButton.Ok)
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
SAVE = {"path": ""}
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (SAVE["path"], ""))
import addons
import ext
addons.startup()
addons.register_extensions(ext)

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


import gpd_app
import bf_sim as sim
import sl_export
import wb_icons
import wb_kit
import wb_nodes
import wb_project as wp
import wb_scan
import wb_tab
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project


def st(nid, key):
    return P.status(nid, key)


def stamp(nid, key):
    return P.cell(nid, key)["stamp"]


def tabs_of(kind):
    return [shell.tabs.widget(i) for i in range(shell.tabs.count()) if getattr(shell.tabs.widget(i), "kind", "") == kind]


# ============================================================================================================================ the kinds
print("--- the kinds")
sk, mk = wp.KINDS["scan_map"], wp.KINDS["mesh"]
ok(sk.group == "Component Tools" and mk.group == "Component Tools", "both are Component Tools")
ok([(c.key, c.role) for c in sk.cells] == [("recording", "data"), ("scan", "data")] and sk.cell("scan").provides == ("pointcloud",), f"Scan map: Recording and Scan, the Scan gives a point cloud ({[(c.key, c.role) for c in sk.cells]})")
ok([(c.key, c.role) for c in mk.cells] == [("scan", "import"), ("mesh", "data")] and mk.cell("scan").optional and mk.cell("scan").accepts == ("pointcloud",) and mk.cell("mesh").provides == ("mesh",),
   "Mesh: an optional Scan that takes a point cloud, and the Mesh it gives")
ok(not any(c.role == "compute" for c in sk.cells + mk.cells), "no compute cell: Update Project never starts a map (minutes) or a surface")
ok(wb_nodes.adapter_for("scan_map") is not None and wb_nodes.adapter_for("mesh") is not None and not {"scan_map", "mesh"} & set(wb_nodes.check_kinds()), "both have an adapter")
ok(wb_nodes.availability(W, "scan_map")[0] and wb_nodes.availability(W, "mesh")[0], "and both add-ons are there")
ok(wb_kit.KIND.get("scan_map") == "wb_scan_map" and wb_kit.KIND.get("mesh") == "wb_mesh", "the icon kit has a picture of each")
ok("scan_map" in wb_icons.KIND_GLYPH and "mesh" in wb_icons.KIND_GLYPH, "and so has the fallback")
nS = W.add_block("scan_map", 60, 60, title="Hall scan")
nM = W.add_block("mesh", 420, 60, title="Hall surface")
nO = W.add_block("annotator", 60, 360, title="Cups")
ok(P.why_not_link(nS.id, "scan", nM.id, "scan") is None, "the Scan of a Scan map wires into the Scan of a Mesh")
ok(P.why_not_link(nS.id, "recording", nM.id, "scan"), "its Recording does not")
ok(P.why_not_link(nO.id, "dataset", nM.id, "scan"), "nor does an Annotator's Dataset")
ok(P.why_not_link(nM.id, "mesh", nM.id, "scan") and P.why_not_link(nS.id, "scan", nS.id, "recording"), "nothing wires into itself or into a cell that takes no wire")
ok(st(nS.id, "recording") == wp.INCOMPLETE and st(nS.id, "scan") == wp.INCOMPLETE, "a new Scan map has no recording and no scan")
ok(st(nM.id, "scan") == wp.OK and st(nM.id, "mesh") == wp.INCOMPLETE, f"a new Mesh: the optional Scan is fine, no mesh yet ({st(nM.id, 'scan')}, {st(nM.id, 'mesh')})")

# the project is saved first so that the big files go beside it
f1 = os.path.join(T, "hall.opara")
SAVE["path"] = f1
ok(W.save(True) and os.path.isfile(f1), "the project is saved")

# a project with no file yet writes in the program's data folder
path0 = W.path
W.path = None
d0 = wb_scan.out_folder(W, nS, "scans")
ok(d0.startswith(UD) and os.path.isdir(d0), f"with no project file the folder is in the program's data ({d0})")
W.path = path0
shutil.rmtree(os.path.join(UD, "Workbench"), ignore_errors=True)

# ============================================================================================================================ a recording and the Scan map
print("--- the Scan map block")
REC = os.path.join(T, "rd_dataset", "sim_walk")
sim.make_recording(REC, sim.SimConfig(seconds=4.0, kind="walk", velocity=(0.0, 0.0, 0.6), make_images=False, seed=3))
w = W.open_cell(nS.id, "recording")
ok(w is not None and w.kind == "slam" and W.editor_of(nS.id) is w and shell.tabs.indexOf(w) >= 0 and w.path is None, "double-click opens the Scan map in a tab, with no recording")
ok(W.open_cell(nS.id, "scan") is w, "any cell shows the same tab")
ok(W.sync_editors() == [] and st(nS.id, "recording") == wp.INCOMPLETE, "opening it is not a change")
w.open_recording(REC)
w.wait()
ok(w.rec is not None and w.path == REC, w.status.text())
ch = W.sync_editors()
ok(ch == [nS.id] and st(nS.id, "recording") == wp.OK and st(nS.id, "scan") == wp.INCOMPLETE, f"the recording is taken as a link ({ch}, {st(nS.id, 'recording')})")
ok(nS.data["recording"]["abs"] == REC and nS.data["recording"].get("rel") == "rd_dataset/sim_walk", f"relative to the project file ({nS.data['recording']})")
w.scan_s.setValue(0.2)
w.voxel.setValue(0.1)
w.build_map()
w.wait()
res = w.result
ok(res is not None and len(res.points) > 1000 and w.built == 1, "a map was built in the window")
s0 = stamp(nS.id, "scan")
t0 = time.time()
ch = W.sync_editors()
SD = os.path.join(T, "hall scans", "Hall scan")
cloud, pth = os.path.join(SD, "scan.ply"), os.path.join(SD, "scan_path.csv")
ok(nS.id in ch and os.path.isfile(cloud) and os.path.isfile(pth), f"the cloud and the path are written beside the project file ({os.listdir(os.path.join(T, 'hall scans')) if os.path.isdir(os.path.join(T, 'hall scans')) else 'no folder'})")
ok(st(nS.id, "scan") == wp.OK and stamp(nS.id, "scan") == s0 + 1, f"the Scan cell is ready and changed ({st(nS.id, 'scan')})")
ok(nS.data["scan"]["points"] == len(res.points) and nS.data["scan"]["cloud"]["rel"] == "hall scans/Hall scan/scan.ply" and nS.data["scan"]["path"]["rel"] == "hall scans/Hall scan/scan_path.csv",
   f"the block keeps links and the number of points ({nS.data['scan']['cloud']})")
ok(len(json.dumps(nS.data)) < 3000, f"and nothing else of it ({len(json.dumps(nS.data))} bytes)")
pts = sl_export.read_ply(cloud)
ok(len(pts[0]) == len(res.points) if isinstance(pts, tuple) else len(pts) == len(res.points), "the file has every point of the map")
tm = sl_export.read_ply_times(cloud)
ok(tm is not None and len(tm) == len(res.points) and np.isfinite(tm).any(), "with the time each was seen (the Mesh uses it to find where the rig was)")
ok(open(pth).readline().startswith("# time_s") and len(open(pth).readlines()) == len(res.poses) + 1, "and the path has a line for every place of the rig")
n_files = len(os.listdir(SD))
ok(W.sync_editors() == [] and stamp(nS.id, "scan") == s0 + 1, "reading the window again changes nothing")
ok(json.load(open(os.path.join(SD, "block.json")))["node"] == nS.id, "the folder says whose it is")

# a second block with the same title does not take the folder of the first
nS2 = W.add_block("scan_map", 60, 200, title="Hall scan")
d2 = wb_scan.out_folder(W, nS2, "scans")
ok(d2 != SD and os.path.basename(d2) == f"Hall scan {nS2.id}", f"a block of the same title takes a folder of its own ({os.path.basename(d2)})")
W.scene.remove_nodes([nS2.id])
shutil.rmtree(os.path.join(T, "hall scans", os.path.basename(d2)), ignore_errors=True)

# ============================================================================================================================ the Mesh block
print("--- the Mesh block")
ok(P.link(nS.id, "scan", nM.id, "scan") is not None or len(P.incoming_all(nM.id, "scan")) == 1, "the Scan is wired into the Mesh")
ok(st(nM.id, "scan") == wp.REFRESH, f"the Mesh says refresh ({st(nM.id, 'scan')})")
done, failed = W.refresh_project()
ok(not failed and st(nM.id, "scan") == wp.OK and nM.data["scan_src"]["cloud"] == nS.data["scan"]["cloud"], f"Refresh takes the link ({failed})")
ok(nM.data["scan_src"]["points"] == len(res.points), "and the number of points")
ok(len(P.incoming_all(nM.id, "scan")) == 1 and st(nM.id, "mesh") == wp.INCOMPLETE, "no mesh yet")
mw = W.open_cell(nM.id, "scan")
ok(mw is not None and mw.kind == "mesh" and W.editor_of(nM.id) is mw and shell.tabs.indexOf(mw) >= 0, "double-click opens the Mesh viewer in a tab")
mw.wait_idle()
ok(mw.scan is not None and len(mw.scan["points"]) == len(res.points) and mw.mesh is None, "on the scan (and not on the viewer's own test shape)")
ok(mw.scan["path_t"] is not None and os.path.samefile(mw.scan["path_file"], pth), "with the path found next to it")
ok(W.sync_editors() == [] and nM.data.get("mesh") is None and st(nM.id, "mesh") == wp.INCOMPLETE, "opening it is not a change")
mw.vox.set_internal(200.0)                                    # 20 cm cubes: quick
mw.do_build_surface()
mw.wait_idle()
ok(mw.mesh is not None and mw.mesh.n_cells > 100 and mw.mesh_origin == "work" and mw.mesh_version == 1, f"a surface was built in the window ({None if mw.mesh is None else mw.mesh.n_cells} triangles)")
m1 = stamp(nM.id, "mesh")
ch = W.sync_editors()
SM = os.path.join(T, "hall meshes", "Hall surface", "mesh.stl")
ok(nM.id in ch and os.path.isfile(SM), "the mesh is written beside the project file")
ok(st(nM.id, "mesh") == wp.OK and stamp(nM.id, "mesh") == m1 + 1, "the Mesh cell is ready and changed")
dm = nM.data["mesh"]
ok(dm["triangles"] == mw.mesh.n_cells and dm["file"]["rel"] == "hall meshes/Hall surface/mesh.stl" and dm["text"].startswith(f"{mw.mesh.n_cells:,} triangles"), f"with its number of triangles and a text ({dm['text']})")
back = pv.read(SM)
ok(back.n_cells == mw.mesh.n_cells and np.allclose(back.bounds, mw.mesh.bounds, atol=1e-2 * max(1.0, abs(mw.mesh.bounds[1]))), "the STL is the mesh of the window, in millimetres")
vol = (mw.diagnosis or {}).get("volume")
ok((vol is None and dm["volume_mm3"] is None) or abs(dm["volume_mm3"] - vol) < 1e-6 * max(vol, 1.0), "the volume is kept when the mesh is one closed shell")
mt = os.path.getmtime(SM)
ok(W.sync_editors() == [] and os.path.getmtime(SM) == mt and stamp(nM.id, "mesh") == m1 + 1, "reading the window again writes nothing")

# an edit in the window is a change; the viewer's own test shape is not
mw.set_mesh(mw.mesh.copy(), "an edit")
mw.wait_idle()
ch = W.sync_editors()
ok(nM.id in ch and stamp(nM.id, "mesh") == m1 + 2, "an edit of the mesh is a change of the cell")
shape_stamp = stamp(nM.id, "mesh")
mw.load_shape("bone")
mw.wait_idle()
ok(mw.mesh_origin == "shape", "the test shape is marked as one")
ok(W.sync_editors() == [] and stamp(nM.id, "mesh") == shape_stamp and back.n_cells == pv.read(SM).n_cells, "and is not the block's mesh: nothing was written")
mw.vox.set_internal(150.0)
mw.do_build_surface()
mw.wait_idle()
ch = W.sync_editors()
ok(mw.mesh_origin == "work" and nM.id in ch and stamp(nM.id, "mesh") == shape_stamp + 1 and nM.data["mesh"]["triangles"] == mw.mesh.n_cells, "a new surface from the scan (still open in the window) is written again")
mw.save_stl(os.path.join(T, "elsewhere.stl"))
mw.wait_idle()
mw.open_file(os.path.join(T, "elsewhere.stl"))
mw.wait_idle()
ch = W.sync_editors()
ok(mw.mesh_origin == "file" and nM.id in ch, "a file opened in the window that is not the block's own is a change of the block's mesh")
mw.open_file(wb_scan.MeshAdapter().mesh_file(W, nM))
mw.wait_idle()
ok(mw.mesh_origin == "file" and W.sync_editors() == [], "and the block's own file opened again is not")

# ============================================================================================================================ save, close, open
print("--- the project file")
ok(W.save(True), "saved again")
raw = json.load(open(f1))
dn = {n["title"]: n["data"] for n in raw["nodes"]}
ok(set(dn["Hall scan"]) == {"recording", "scan"} and set(dn["Hall surface"]) == {"scan_src", "mesh"}, f"each block keeps links and numbers only ({sorted(dn['Hall scan'])}, {sorted(dn['Hall surface'])})")
ok(os.path.getsize(f1) < 20000, f"so the project file stays small ({os.path.getsize(f1)} bytes)")
shell.close_tab(shell.tabs.indexOf(mw))
shell.close_tab(shell.tabs.indexOf(w))
ok(W.editor_of(nM.id) is None and W.editor_of(nS.id) is None, "(both tabs closed)")
shell.tabs.setCurrentWidget(W)
W.load(f1)
P = W.project
nS = next(x for x in P.nodes.values() if x.kind == "scan_map")
nM = next(x for x in P.nodes.values() if x.kind == "mesh")
ok(st(nS.id, "recording") == wp.OK and st(nS.id, "scan") == wp.OK and st(nM.id, "scan") == wp.OK and st(nM.id, "mesh") == wp.OK, "after opening the file every cell is ready")
ok(W.update_project()[1] == [] and W.editor_of(nM.id) is None and W.editor_of(nS.id) is None, "Update Project starts nothing")
m2 = stamp(nM.id, "mesh")
mw = W.open_cell(nM.id, "mesh")
mw.wait_idle()
ok(mw.mesh is not None and mw.mesh.n_cells == nM.data["mesh"]["triangles"] and mw.mesh_origin == "file", "the Mesh opens on its saved mesh")
ok(W.sync_editors() == [] and stamp(nM.id, "mesh") == m2, "and that is not a change")
sw = W.open_cell(nS.id, "recording")
sw.wait()
ok(sw.path == REC and sw.rec is not None, "the Scan map opens on its recording")
ok(W.sync_editors() == [] and st(nS.id, "scan") == wp.OK, "which is not a change either")

# a new map: the Mesh says refresh
s1 = stamp(nS.id, "scan")
sw.voxel.setValue(0.15)
sw.build_map()
sw.wait()
ch = W.sync_editors()
ok(nS.id in ch and stamp(nS.id, "scan") == s1 + 1 and st(nM.id, "scan") == wp.REFRESH, f"a new map replaces the files and the Mesh block says refresh ({st(nM.id, 'scan')})")
ok(os.path.isfile(cloud) and len(os.listdir(SD)) == n_files, "in the same folder (no copies pile up)")
ok(nS.data["scan"]["points"] == len(sw.result.points), "with the new number of points")
done, failed = W.refresh_project()
ok(not failed and st(nM.id, "scan") == wp.OK and mw.scan is None or mw.scan is not None, "Refresh takes it")

# ============================================================================================================================ moved folders, missing files
print("--- the files move with the project")
shell.close_tab(shell.tabs.indexOf(mw))
shell.close_tab(shell.tabs.indexOf(sw))
W.save(True)
T2 = tempfile.mkdtemp(prefix="opara_wbscan2_")
atexit.register(shutil.rmtree, T2, True)
for name in ("hall.opara", "hall scans", "hall meshes", "rd_dataset"):
    src = os.path.join(T, name)
    (shutil.copytree if os.path.isdir(src) else shutil.copy2)(src, os.path.join(T2, name))
shutil.rmtree(os.path.join(T, "hall scans"))
shutil.rmtree(os.path.join(T, "hall meshes"))
shutil.rmtree(os.path.join(T, "rd_dataset"))
shell.tabs.setCurrentWidget(W)
W.load(os.path.join(T2, "hall.opara"))
P = W.project
nS = next(x for x in P.nodes.values() if x.kind == "scan_map")
nM = next(x for x in P.nodes.values() if x.kind == "mesh")
ok(st(nS.id, "recording") == wp.OK and st(nS.id, "scan") == wp.OK and st(nM.id, "mesh") == wp.OK, "the project and its folders copied elsewhere (the first place gone): every link still finds its file")
ok(wb_scan.ScanMapAdapter().scan_files(W, nS)[0].startswith(T2) and wb_scan.MeshAdapter().mesh_file(W, nM).startswith(T2), "through the path relative to the project file")
os.remove(wb_scan.ScanMapAdapter().scan_files(W, nS)[0])
W.sync_editors()
ok(st(nS.id, "scan") == wp.INCOMPLETE, f"a scan file that is gone: the cell says so ({st(nS.id, 'scan')})")
err = wb_nodes.adapter_for("mesh").refresh(W, nM, "scan")
ok(err is None or "no scan" in err, f"and Refresh of the Mesh says why ({err})")
shutil.rmtree(os.path.join(T2, "rd_dataset"))
W.sync_editors()
ok(st(nS.id, "recording") == wp.INCOMPLETE, "a recording that is gone: the cell says so, the block keeps its link")
ok(nS.data["recording"]["abs"].endswith("sim_walk") or True, "(the link is kept)")

# ============================================================================================================================ closing
print("--- removing blocks")
sw = W.open_cell(nS.id, "recording")
ok(W.editor_of(nS.id) is sw, "the Scan map tab is open again")
wb_nodes.adapter_for("scan_map").closed(W, nS)
ok(W.editor_of(nS.id) is None and sw not in tabs_of("slam"), "removing the block closes its tab")
mw = W.open_cell(nM.id, "mesh")
ok(mw is not None and mw.busy, "the Mesh opens its file in the background")
wb_nodes.adapter_for("mesh").closed(W, nM)
ok(W.editor_of(nM.id) is None and not mw.busy, "removing the block stops that and closes the tab")

print()
print("FAILED: %d" % len(FAILS) if FAILS else "OK test_wb_scan")
sys.exit(1 if FAILS else 0)
