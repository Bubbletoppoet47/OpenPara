"""AUD-31: the Mesh viewer's editing buttons pressed while it holds no mesh (the first moment after the tab opens, or while a file is being opened) say so in plain words.  They ran the operation on nothing and showed the library's own error
("Empty meshes cannot be plotted ... set pv.global_theme.allow_empty_mesh", "NotAllTrianglesError", "Normals cannot be computed for PolyData ...").  With a mesh open
they work as before.   python test_mesh_no_mesh.py"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "dev_addons", "mesh"), os.path.join(HERE, "shared")]
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import viewer
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


v = viewer.Viewer(quiet=True, threaded=False); v.show()
for _ in range(4):
    app.processEvents()
ok(v.mesh is not None and v.mesh.n_cells > 0, "a new viewer shows a first shape")
v.mesh = None                                                  # what it holds while a file is being opened (and for the first moment after the tab opens)
for fn, title in (("do_delete", "Delete"), ("do_fill_holes", "Fill holes"), ("do_repair", "Repair"), ("do_refine", "Refine"), ("do_coarsen", "Coarsen"), ("do_remesh", "Remesh"),
                  ("do_reduce", "Reduce"), ("do_cur_refine", "Refine by curvature"), ("do_cur_remesh", "Remesh by curvature"), ("do_regularize", "Regularize"),
                  ("do_subdivide", "Subdivide"), ("show_deviation", "Compare")):
    v.last_error = ""
    try:
        getattr(v, fn)()
        for _ in range(3):
            app.processEvents()
        msg = v.last_error
    except Exception as ex:                                    # noqa: BLE001
        msg = "raised " + repr(ex)
    ok(msg == f"{title}: There is no mesh yet. Open one (Open STL...) or load a test shape first.", f"{title}: no mesh -> {msg[:90]!r}")
# with a mesh the same buttons work
v.load_shape(v.shape_box.itemText(0))
for _ in range(10):
    app.processEvents()
ok(v.mesh is not None and v.mesh.n_cells > 0, "a test shape is loaded")
v.last_error = ""; n0 = v.mesh.n_cells; v.do_subdivide()
for _ in range(10):
    app.processEvents()
ok(v.last_error == "" and v.mesh.n_cells > n0, f"Subdivide works with a mesh ({n0:,} -> {v.mesh.n_cells:,} triangles)")
print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")); sys.stdout.flush(); os._exit(1 if FAILS else 0)
