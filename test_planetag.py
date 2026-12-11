"""
test_planetag.py - the letters F / T / R on the Front / Top / Right planes of the part window and the assembly window.

Headless: the letters are text actors whose positions are worked out from the camera, so the checks read those positions (a real GL window is
not needed).  What the letters LOOK like was checked separately in a real render.
"""
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("OPARA_USER_DIR", tempfile.mkdtemp())
os.environ.setdefault("OPARA_NO_UPDATE", "1")
import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import pyvista as pv
import planetag, viewpick, asm_refs
import pm_model as pm, sk_tools as sk, gpd_app, pm_app

FAILS = []


def ok(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


# ------------------------------------------------------------------------------------------------ 1. where the letter goes
sq = np.array([[100, 100], [200, 100], [200, 200], [100, 200]], float)
spot = planetag.screen_spot(sq, np.array([150.0, 150.0]))
ok(spot is not None and abs(spot[0] - spot[1]) < 1e-9 and 150 < spot[0] < 200, f"a square seen face on: the letter is inside the top right corner {np.round(spot, 1)}")
ok(abs(np.hypot(spot[0] - 200, spot[1] - 200) - planetag.PAD) < 1e-6, "  ... PAD pixels from the corner towards the middle")
dia = np.array([[150, 70], [230, 150], [150, 230], [70, 150]], float)           # the same square turned a quarter of a way round
spot2 = planetag.screen_spot(dia, np.array([150.0, 150.0]))
ok(spot2 is not None and (np.hypot(spot2[0] - 230, spot2[1] - 150) < 20 or np.hypot(spot2[0] - 150, spot2[1] - 230) < 20), f"  turned 45 degrees: a vertex on the upper right side {np.round(spot2, 1)}")
ok(planetag.screen_spot(sq * 0.05, np.array([7.5, 7.5])) is None, "a square drawn tiny gets no letter")
ok(planetag.screen_spot(np.full((4, 2), np.nan), np.array([0.0, 0.0])) is None, "a square behind the camera gets no letter")

# ------------------------------------------------------------------------------------------------ 2. the engine on a real plotter
class Win:
    pass


def plotter(w=900, h=700):
    pl = pv.Plotter(off_screen=True, window_size=(w, h))
    pl.render_window.SetSize(w, h)
    return pl


def planes(size=60.0):
    out = {}
    for nm, n in (("Front", (0, -1, 0)), ("Top", (0, 0, 1)), ("Right", (1, 0, 0))):
        out[nm] = pv.Plane(center=(0, 0, 0), direction=n, i_size=size, j_size=size)
    return out


def letters_in(pl):
    return sorted(str(k) for k in pl.renderer.actors if str(k).startswith("planetag_"))


def set_cam(pl, pos, up):
    cam = pl.camera
    cam.SetFocalPoint(0, 0, 0)
    cam.SetPosition(*pos)
    cam.SetViewUp(*up)
    pl.renderer.ResetCameraClippingRange()


pl = plotter()
win = Win(); win.plotter = pl
P = planes()
tags = planetag.tags_for(win)
ok(planetag.tags_for(win) is tags, "one PlaneTags per window")
tags.set([(nm, asm_refs.PLANE_COL[nm], planetag.corners_of(P[nm])) for nm in ("Front", "Top", "Right")])
ok(len(planetag.corners_of(P["Top"])) == 4, "the four corners of a plane mesh are found")
ok([it["name"] for it in tags.items] == ["Front", "Top", "Right"], "three letters")
ok(sorted(it["actor"].GetInput() for it in tags.items) == ["F", "R", "T"], f"they read F, T and R {[it['actor'].GetInput() for it in tags.items]}")
ok(letters_in(pl) == ["planetag_Front", "planetag_Right", "planetag_Top"], "three text actors in the view")
ok(not any(it["actor"].GetPickable() for it in tags.items), "the letters cannot be picked")


def world_corner_top_right(corners, cam):
    """Independent of the code under test: the corner with the largest (right + up) component of the view."""
    d = np.array(cam.GetFocalPoint()) - np.array(cam.GetPosition())
    up = np.array(cam.GetViewUp(), float)
    right = np.cross(d, up)
    right /= np.linalg.norm(right)
    up = np.cross(right, d)
    up /= np.linalg.norm(up)
    return corners[int(np.argmax(corners @ (right + up)))]


Hh = 30.0
for label, pos, up in (("seen from the front", (0, -200, 0), (0, 0, 1)), ("from above", (0, 0, 200), (0, 1, 0)), ("from the right", (200, 0, 0), (0, 0, 1)),
                       ("from above, turned a quarter", (0, 0, 200), (1, 0, 0)), ("from above, upside down", (0, 0, 200), (0, -1, 0))):
    set_cam(pl, pos, up)
    pl.renderer.InvokeEvent("StartEvent")                           # what every render does first
    dv = np.array(pl.camera.GetFocalPoint()) - np.array(pl.camera.GetPosition()); dv /= np.linalg.norm(dv)
    for it in tags.items:
        nrm = np.cross(it["corners"][1] - it["corners"][0], it["corners"][3] - it["corners"][0]); nrm /= np.linalg.norm(nrm)
        if it["spot"] is None or abs(float(nrm @ dv)) < 0.05:
            continue                                                # seen edge on, the square is a line and every corner of it is as far up as another
        want = world_corner_top_right(it["corners"], pl.camera)
        px = viewpick.project_display(pl, np.vstack([want, it["centre"]]))
        near = np.hypot(*(np.array(it["spot"]) - px[0]))
        ok(abs(near - planetag.PAD) < 1.5, f"{label}: the {it['name']} letter sits {near:.1f}px from its top right corner")
        ok(it["actor"].GetVisibility(), f"  ... and is shown")
    shown = tags.visible()
    ok(len(shown) >= 1, f"{label}: letters shown {shown}")

# the world corner that carries the letter changes as the view turns (it stays top right on the screen)
set_cam(pl, (0, 0, 200), (0, 1, 0))
c1 = world_corner_top_right(next(it for it in tags.items if it["name"] == "Top")["corners"], pl.camera)
set_cam(pl, (0, 0, 200), (-1, 0, 0))
c2 = world_corner_top_right(next(it for it in tags.items if it["name"] == "Top")["corners"], pl.camera)
ok(np.linalg.norm(c1 - c2) > 30, f"turning the view a quarter turn puts the Top letter on another corner of the plane {np.round(c1)} -> {np.round(c2)}")

# a plane seen edge on: the letters of the other two are still there
set_cam(pl, (0, 0, 200), (0, 1, 0)); pl.renderer.InvokeEvent("StartEvent")
ok(tags.visible().get("Top") == "T", "the Top letter is shown when looking down on the Top plane")

# zoomed far out the letters would be clutter: they go
set_cam(pl, (0, 0, 30000), (0, 1, 0)); pl.renderer.InvokeEvent("StartEvent")
ok(tags.visible() == {}, "a plane drawn as a speck has no letter")
set_cam(pl, (0, 0, 200), (0, 1, 0)); pl.renderer.InvokeEvent("StartEvent")
ok("Top" in tags.visible(), "... and it comes back when you zoom in")

# the part window scales the planes about the origin: the letters follow
set_cam(pl, (0, 0, 200), (0, 1, 0)); pl.renderer.InvokeEvent("StartEvent")
t = next(it for it in tags.items if it["name"] == "Top")
before = np.array(t["spot"])
tags.set_scale(1.5)
after = np.array(t["spot"])
ok(np.hypot(*(after - np.array([450, 350]))) > np.hypot(*(before - np.array([450, 350]))) * 1.2, f"scaling the planes by 1.5 moves the letter outwards {np.round(before)} -> {np.round(after)}")
tags.set_scale(1.0)

# setting again replaces the letters (no doubles); a missing plane has no letter; clearing the scene removes them all
tags.set([("Top", asm_refs.PLANE_COL["Top"], planetag.corners_of(P["Top"]))])
ok([it["name"] for it in tags.items] == ["Top"] and letters_in(pl) == ["planetag_Top"], f"only the planes that are drawn have a letter {letters_in(pl)}")
pl.clear()
ok(letters_in(pl) == [], "clearing the scene removes the letters")
tags.set([(nm, asm_refs.PLANE_COL[nm], planetag.corners_of(P[nm])) for nm in ("Front", "Top", "Right")])
ok(len(letters_in(pl)) == 3, "and they are made again for the next scene (3 text actors, not more)")
tags.set([])
ok(letters_in(pl) == [] and tags.items == [], "no planes drawn: no letters")
# names outside Front / Top / Right never get a letter (reference planes keep their names)
tags.set([("Plane1", (0.2, 0.7, 0.7), planetag.corners_of(P["Top"]))])
ok(tags.items == [], "a reference plane gets no letter")

# ------------------------------------------------------------------------------------------------ 3. the part window
w = pm_app.MainWindow()
w.resize(1000, 700); w.show()
w.plotter.render_window.SetSize(1000, 700)
w.draw()
t = w.plane_tags
ok([it["name"] for it in t.items] == ["Front", "Top", "Right"] and sorted(i["actor"].GetInput() for i in t.items) == ["F", "R", "T"], "part window: F, T and R on its three planes")
ok(t.pl is w.plotter and len(letters_in(w.plotter)) == 3, "  ... three text actors in its view")
w.plane_show["Top"] = False; w.draw()
ok([it["name"] for it in w.plane_tags.items] == ["Front", "Right"], "part window: a plane switched off in the tree loses its letter")
w.sel_plane = "Top"; w.draw()
ok([it["name"] for it in w.plane_tags.items] == ["Front", "Top", "Right"], "  ... but a selected plane is drawn, so it has its letter")
w.sel_plane = None; w.plane_show["Top"] = True
w.vis["planes"] = False; w.draw()
ok(w.plane_tags.items == [] and letters_in(w.plotter) == [], "part window: Show > Planes off: no planes, no letters")
w.vis["planes"] = True; w.draw()
ok(len(w.plane_tags.items) == 3, "  ... and back on")
w.plotter.renderer.ResetCameraClippingRange()
w.plotter.renderer.InvokeEvent("StartEvent")
shown = w.plane_tags.visible()
ok(len(shown) >= 2, f"  ... shown in the iso view {shown}")
# the planes grow with the sketch: the letters follow the scale
w.plane_drawn = 30.0; k_before = w.plane_tags.scale
w.plane_size = lambda b=None, has_solid=None: 60.0
w.rescale_planes()
ok(abs(w.plane_k - 2.0) < 1e-9 and abs(w.plane_tags.scale - 2.0) < 1e-9, "part window: the planes were scaled and the letters know it")
del w.plane_size
# a reference plane: no letter
w.sel_plane = "Top"; w.command("refplane"); w.pm_ok(); w.draw()
ok(len(w.plane_tags.items) == 3, "part window: a reference plane is drawn without a letter (still only F, T, R)")

# ------------------------------------------------------------------------------------------------ 4. the assembly window
tmp = tempfile.mkdtemp()


def make_part(name, rect, depth):
    d = pm.Document(); s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    sk.add_rect_corner(m, rect[0], rect[1]); sk.solve_model(m); d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth=str(depth))); d.rebuild()
    p = os.path.join(tmp, name); open(p, "w").write(d.to_json()); return p


pa = make_part("base.gpd", ((0, 0), (60, 40)), 10); pb = make_part("block.gpd", ((0, 0), (10, 10)), 10)
sh = gpd_app.AppShell(); sh.new_assembly()
A = sh.tabs.currentWidget(); A.resize(1200, 800); A.show()
A.insert_files([pa, pb]); A.update_all(fit=True)
app.processEvents()
tg = A.plane_tags
ok([it["name"] for it in tg.items] == ["Front", "Top", "Right"] and sorted(i["actor"].GetInput() for i in tg.items) == ["F", "R", "T"], "assembly: F, T and R on the three planes")
A.plotter.render_window.SetSize(1200, 800); A.plotter.renderer.ResetCameraClippingRange(); A.plotter.renderer.InvokeEvent("StartEvent")
ok(len(A.plane_tags.visible()) >= 2, f"  ... shown {A.plane_tags.visible()}")
root = A.tree.topLevelItem(0)
top_row = next(root.child(i) for i in range(root.childCount()) if (root.child(i).data(0, Qt.ItemDataRole.UserRole) or ("",))[0] == "wplane" and root.child(i).data(0, Qt.ItemDataRole.UserRole)[1] == "Top")
top_row.setCheckState(0, Qt.CheckState.Unchecked); app.processEvents(); app.processEvents()
ok([it["name"] for it in A.plane_tags.items] == ["Front", "Right"], "assembly: a plane unticked in the tree loses its letter")
top_row = next(root.child(i) for i in range(root.childCount()) if (root.child(i).data(0, Qt.ItemDataRole.UserRole) or ("",))[0] == "wplane" and root.child(i).data(0, Qt.ItemDataRole.UserRole)[1] == "Top")
top_row.setCheckState(0, Qt.CheckState.Checked); app.processEvents(); app.processEvents()
ok(len(A.plane_tags.items) == 3, "  ... and ticked again")
asm_refs.set_show(A, "planes", False)
ok(A.plane_tags.items == [] and letters_in(A.plotter) == [], "assembly: Show > Planes off: no letters")
asm_refs.set_show(A, "planes", True)
ok(len(A.plane_tags.items) == 3, "  ... and back on")
# an assembly reference plane is drawn but gets no letter
mt = A.mini


def find(kind, key=None):
    stack = [mt.tree.topLevelItem(0)]
    while stack:
        it = stack.pop(); dt = it.data(0, Qt.ItemDataRole.UserRole)
        if dt and dt[0] == kind and (key is None or dt[1] == key):
            return it
        stack += [it.child(i) for i in range(it.childCount())]


asm_refs.start(A, "refplane"); mt.clicked(find("wplane", "Front")); A.rg["d"] = "25"; asm_refs.refresh(A); asm_refs.ok(A)
ok(len(A.asm.refs) == 1 and any(g["type"] == "plane" and g["label"] == A.asm.refs[0]["name"] for g in A.world_geo), "assembly: a reference plane exists and is drawn")
ok([it["name"] for it in A.plane_tags.items] == ["Front", "Top", "Right"], "  ... with no letter of its own")

print()
if FAILS:
    print("FAILED:", len(FAILS))
    for f in FAILS:
        print("  -", f)
    sys.stdout.flush()
    os._exit(1)
print("PASS test_planetag")
sys.stdout.flush()
os._exit(0)
