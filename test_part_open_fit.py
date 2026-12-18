"""AUD-8: a Part window that is opened fits the part in its view.  The window is made, then shown: the first fit used the view of a window that was not on screen (100 x 30
pixels), so a wide part opened from the Workbench or from a file sat too far away or cut off.  The fit is made again the first time the window is shown and has its size.
python test_part_open_fit.py"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import pm_model as pm, sk_tools as sk, pm_app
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


def dist(w):
    pos, foc = w.plotter.camera_position[0], w.plotter.camera_position[1]
    return float(np.linalg.norm(np.array(pos) - np.array(foc)))


def edge_of(pl, lo, hi):
    """How far from the middle of the view the farthest corner of the box lo..hi is: 1.0 = at the edge of the view (the camera's own matrices; offscreen has no render window size)."""
    cam = pl.camera; M = cam.GetCompositeProjectionTransformMatrix(pl.width() / max(1.0, float(pl.height())), -1, 1); worst = 0.0
    for x in (lo[0], hi[0]):
        for y in (lo[1], hi[1]):
            for z in (lo[2], hi[2]):
                v = M.MultiplyPoint([float(x), float(y), float(z), 1.0]); worst = max(worst, abs(v[0] / v[3]), abs(v[1] / v[3]))
    return worst


for name, rect, depth in (("wide.gpd", ((0, 0), (1000, 40)), 20), ("plate.gpd", ((0, 0), (800, 600)), 20), ("cube.gpd", ((0, 0), (30, 30)), 30)):
    p = make_part(name, rect, depth)
    w = pm_app.MainWindow(p)                                 # made and not shown: what the Workbench does first
    pre = dist(w)
    ok(w.fit_wait or w.view_sized(), f"{name}: a fit made before the window had its size is marked to be made again")
    w.show()
    for _ in range(6):
        app.processEvents()
    post = dist(w)
    ok(not w.fit_wait and w.view_sized(), f"{name}: after the first show the view has its size ({w.plotter.width()} x {w.plotter.height()}) and nothing waits")
    w.fit_view(); app.processEvents()
    again = dist(w)
    ok(abs(post - again) < 1e-3 * again, f"{name}: what the window did on its own is the fit (opened {post:.0f} mm, Zoom to Fit {again:.0f} mm; before it was shown {pre:.0f} mm)")
    b = w.model_bounds(); e = edge_of(w.plotter, b[0::2], b[1::2])
    ok(0.5 < e < 1.0, f"{name}: the whole part is in the view, filling it ({e:.2f} of the half width / height at the farthest corner)")
    w.close()
# a window that was shown first and then given a bigger part: Zoom to Fit is still one fit
w = pm_app.MainWindow(None); w.resize(1200, 800); w.show(); app.processEvents(); w.fit_view(); ok(not w.fit_wait, "a window that is on screen fits at once and waits for nothing")
print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")); sys.stdout.flush(); os._exit(1 if FAILS else 0)
