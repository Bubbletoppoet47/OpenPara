"""AUD-53: the Mesh viewer: select every facet and press Delete (Invert on nothing selected does it in one click) left an EMPTY mesh in the window and showed the library's text ("Empty meshes cannot
be plotted ... allow_empty_mesh"); every button after that failed with more library text (NotAllTrianglesError, "Normals cannot be computed for PolyData containing only vertex cells").
Now Delete says that nothing would be left, a job whose result has no facets keeps the mesh and says so, and the buttons say plainly when the mesh holds no facets.   python test_mesh_empty.py"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "dev_addons", "mesh"), os.path.join(HERE, "shared")]
import numpy as np
import pyvista as pv
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import viewer
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def spin(n=10):
    for _ in range(n):
        app.processEvents()


v = viewer.Viewer(quiet=True, threaded=False); v.show()
spin(4)
v.load_shape(v.shape_box.itemText(0)); spin()
m0 = v.mesh
n0 = m0.n_cells
ok(m0 is not None and n0 > 0, f"a test shape is loaded ({n0:,} triangles)")

# 1. everything selected, Delete
v.sel = np.ones(n0, bool); v.last_error = ""
v.do_delete(); spin()
ok(v.last_error.startswith("Delete: Every facet is selected: nothing would be left") and v.mesh is m0 and v.mesh.n_cells == n0, f"Delete with every facet selected: {v.last_error[:70]!r}, the mesh is the same one")
ok("pv.global_theme" not in v.last_error and "allow_empty_mesh" not in v.last_error, "no library text")
# Invert on nothing selected is how a person gets there
v.sel = np.zeros(n0, bool); v.sel_invert() if hasattr(v, "sel_invert") else None; spin()
if v.sel.all():
    v.last_error = ""; v.do_delete(); spin()
    ok(v.last_error.startswith("Delete: Every facet is selected") and v.mesh.n_cells == n0, "Invert, Delete: the same message, the mesh stays")
else:
    print("(the Invert button is not called sel_invert here: the direct check above stands)")

# 2. part of it: works as before
v.sel = np.zeros(n0, bool); v.sel[:100] = True; v.last_error = ""
v.do_delete(); spin()
ok(v.last_error == "" and 0 < v.mesh.n_cells < n0, f"deleting 100 facets works ({n0:,} -> {v.mesh.n_cells:,})")
v.load_shape(v.shape_box.itemText(0)); spin()

# 3. a job whose result has no facets
before = v.mesh
v.last_error = ""
v.mesh_job("Test operation", lambda: (lambda cb: pv.PolyData()))
spin()
ok(v.last_error == "Test operation: Nothing would be left: the result has no facets. The mesh is unchanged." and v.mesh is before, f"an operation that leaves nothing: {v.last_error!r}, the mesh is kept")

# 4. a mesh without facets in the window (nothing at all, or only points, which is what a scan shows): every button says so
pts = pv.PolyData(np.random.default_rng(1).random((20, 3)))
ok(pts.n_cells == 20 and pts.n_points == 20 and len(pts.faces) == 0, "(a points-only mesh has 20 vertex cells and no facets)")
for what, mesh in (("empty", pv.PolyData()), ("points only", pts)):
    v.mesh = mesh
    for fn, title in (("do_delete", "Delete"), ("do_fill_holes", "Fill holes"), ("do_repair", "Repair"), ("do_refine", "Refine"), ("do_coarsen", "Coarsen"), ("do_remesh", "Remesh"),
                      ("do_reduce", "Reduce"), ("do_cur_refine", "Refine by curvature"), ("do_cur_remesh", "Remesh by curvature"), ("do_regularize", "Regularize"),
                      ("do_subdivide", "Subdivide"), ("show_deviation", "Compare")):
        v.last_error = ""
        try:
            getattr(v, fn)(); spin(3)
            msg = v.last_error
        except Exception as ex:                                    # noqa: BLE001
            msg = "raised " + repr(ex)
        ok(msg == f"{title}: The mesh has no facets. Press Undo to bring the last version back, or open another mesh.", f"{title}: {what} mesh -> {msg[:80]!r}")

# 5. and the normal case still works
v.load_shape(v.shape_box.itemText(0)); spin()
v.last_error = ""; n1 = v.mesh.n_cells; v.do_subdivide(); spin()
ok(v.last_error == "" and v.mesh.n_cells > n1, f"Subdivide with a mesh ({n1:,} -> {v.mesh.n_cells:,})")
print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")); sys.stdout.flush(); os._exit(1 if FAILS else 0)
