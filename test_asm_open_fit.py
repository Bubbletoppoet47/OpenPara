"""AUD-5: an assembly that is opened is drawn and fitted.  A window made empty and given its file afterwards (the Workbench does that for an Assembly block) kept the
view of its empty scene: the frame was cut off at the edges (the camera sat at 334 mm, the fit is 804 mm).  open_file now ends with the fit, and a window made with a
path draws once (not twice).   python test_asm_open_fit.py"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import pm_model as pm, sk_tools as sk, gpd_app, assembly
tmp = tempfile.mkdtemp()
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def make_part(name, rect, depth):
    d = pm.Document(); s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    sk.add_rect_corner(m, rect[0], rect[1]); sk.solve_model(m); d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth=str(depth))); d.rebuild()
    p = os.path.join(tmp, name); open(p, "w").write(d.to_json()); return p


def assembly_file(name, part, n, step):
    sh = gpd_app.AppShell(); w = sh.new_assembly(); w.insert_files([part] * n)
    for i, c in enumerate(w.asm.components):
        c["fixed"] = False; c["pos"] = [i * step, 0.0, 0.0]
    p = os.path.join(tmp, name); w.path = p; w.save(); return p


def edge_of(pl, lo, hi):
    """How far from the middle of the view the farthest corner of the box lo..hi is: 1.0 = at the edge of the view (the camera's own matrices; offscreen has no render window size)."""
    cam = pl.camera; M = cam.GetCompositeProjectionTransformMatrix(pl.width() / max(1.0, float(pl.height())), -1, 1); worst = 0.0
    for x in (lo[0], hi[0]):
        for y in (lo[1], hi[1]):
            for z in (lo[2], hi[2]):
                v = M.MultiplyPoint([float(x), float(y), float(z), 1.0]); worst = max(worst, abs(v[0] / v[3]), abs(v[1] / v[3]))
    return worst


def dist(w):
    pos, foc = w.plotter.camera_position[0], w.plotter.camera_position[1]
    return float(np.linalg.norm(np.array(pos) - np.array(foc)))


small = assembly_file("small.gpa", make_part("bar.gpd", ((0, 0), (100, 25)), 25), 2, 120)
big = assembly_file("big.gpa", make_part("plate.gpd", ((0, 0), (800, 600)), 20), 3, 900)
sh = gpd_app.AppShell()
direct = assembly.AssemblyWindow(small, shell=sh)
later = assembly.AssemblyWindow(None, shell=sh)
d_empty = dist(later)
later.open_file(small)
ok(len(later.entries) == 2 and len(direct.entries) == 2, "both windows have the two components in the scene")
ok(abs(dist(later) - dist(direct)) < 1e-6 * dist(direct), "made empty and given its file: the same fit as a window made with the file (%.0f and %.0f mm)" % (dist(later), dist(direct)))
ok(abs(dist(later) - d_empty) > 0.05 * d_empty, "the view is no longer the one of the empty scene (%.0f mm, it was %.0f)" % (dist(later), d_empty))
later.open_file(big)
ok(len(later.entries) == 3 and dist(later) > 3 * dist(direct), "a bigger file opened in the same window is fitted again (%.0f mm)" % dist(later))
# the camera is looking at the middle of the components (AUD-8: not of the planes and axes round the origin)
import asm_refs
pl = later.plotter; lo, hi = asm_refs.model_bounds(later)
ok(np.allclose(pl.camera_position[1], (lo + hi) / 2, atol=1e-6 * max(1.0, float(hi.max()))), "the camera looks at the middle of the components")
# AUD-8: the planes are 1.2 times the largest side of the box round the components and the origin; the axes are 0.3 of that
lo0, hi0 = np.minimum(lo, 0.0), np.maximum(hi, 0.0)
want = max(40.0, 1.2 * float((hi0 - lo0).max()))
ok(abs(asm_refs.scene_size(later) - want) < 1e-9, "the planes are %.0f mm for a box %.0f mm long (1.2 times)" % (asm_refs.scene_size(later), float((hi0 - lo0).max())))
one = assembly.AssemblyWindow(assembly_file("one.gpa", make_part("bar2.gpd", ((0, 0), (100, 25)), 25), 1, 0), shell=sh)
lo1, hi1 = asm_refs.model_bounds(one)
ok(abs(float((np.maximum(hi1, 0) - np.minimum(lo1, 0)).max()) - 100.0) < 1e-6 and abs(asm_refs.scene_size(one) - 120.0) < 1e-6, "a bar 100 mm long with its corner at the origin: planes 120 mm (they were 240)")
# the whole of the components is in the view from where the camera is (not cut off at the edges)
ok(one.fit_wait, "a fit made before the window had its size waits to be made again")
one.show(); app.processEvents(); app.processEvents(); ok(not one.fit_wait and one.view_sized(), "after the first show it was made again (the view is %d x %d)" % (one.plotter.width(), one.plotter.height()))
one.zoom_fit(); app.processEvents(); lo_, hi_ = asm_refs.model_bounds(one); w1 = edge_of(one.plotter, lo_, hi_)
ok(0.6 < w1 < 0.95, "Zoom to Fit: the components fill the view without being cut off (the farthest corner is at %.2f of the half width / height)" % w1)
print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")); sys.stdout.flush(); os._exit(1 if FAILS else 0)
