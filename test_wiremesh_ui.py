"""Wire mesh in the Part window: the Part Generator panel, the plane and boundary picks in the view, the offset, the tube centre of a frame, the mesh
drawn in the view (raw at its edge), Undo / Cancel / OK, save and load."""
import os as _o, sys as _s
_s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "addons_src", "partgen"))
import ext, partgen_ext; partgen_ext.register(ext)          # the Part Generator add-on, straight from its source folder
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import numpy as np
from PyQt6.QtWidgets import QApplication, QComboBox, QFormLayout, QLabel, QPushButton
app = QApplication([])
import pyvista as pv
import partgen, partgen_panel, pm_app, pm_model as pm, part_preview as pp, settings, wiremesh_feature as wf, wiremesh as W


def ok(c, m):
    print(("  ok   " if c else "  FAIL ") + m)
    assert c, m


w = pm_app.MainWindow(); ed = w.ed; d = w.doc               # the demo part: a 60 x 40 x 15 box
w.resize(1300, 800); w.show()
for _ in range(3):
    app.processEvents()
ed.size_fn = lambda: (float(w.plotter.width()), float(w.plotter.height()))


def px_of(p):
    return tuple(ed.to_screen(np.array([p], float))[0])


def mid_of(edge):
    pts = np.array([tuple(p) for p in settings.edge_points(edge)])
    return pts[0] * 0.5 + pts[-1] * 0.5 if len(pts) == 2 else pts[len(pts) // 2]


def forms():
    return w.props.findChildren(QFormLayout)


def field(label):
    best = None
    for lay in forms():
        for i in range(lay.rowCount()):
            li, fi = lay.itemAt(i, QFormLayout.ItemRole.LabelRole), lay.itemAt(i, QFormLayout.ItemRole.FieldRole)
            if li is None or fi is None or not isinstance(li.widget(), QLabel):
                continue
            t = li.widget().text()
            if t == label:
                return fi.widget()
            if best is None and t.startswith(label + " ("):
                best = fi.widget()
    return best


def reads():
    out = {}
    for lay in forms():
        for i in range(lay.rowCount()):
            li, fi = lay.itemAt(i, QFormLayout.ItemRole.LabelRole), lay.itemAt(i, QFormLayout.ItemRole.FieldRole)
            if li is not None and fi is not None and isinstance(li.widget(), QLabel) and isinstance(fi.widget(), QLabel):
                out[li.widget().text()] = fi.widget().text()
    return out


def put(label, text):
    e = field(label)
    e.setText(text)
    e.textEdited.emit(text)
    e.editingFinished.emit()


def seg(label, value):
    """Press the button of a row of buttons (Boundary from, Offset goes, Pattern)."""
    row = field(label)
    for b in row.findChildren(QPushButton):
        if b.property("value") == value:
            b.click()
            return
    raise AssertionError((label, value))


def pick_type(name):
    cb = field("Part type")
    i = cb.findData(name)
    cb.setCurrentIndex(i)
    cb.activated.emit(i)


def prompt():
    from mate_slots import PromptBar
    bars = w.props.findChildren(PromptBar)
    return bars[0].text.text() if bars else ""


def stats():
    return wf.stats(w.doc, w.doc.feature(w.created_new or w.sel))


def top_face(doc):
    return max(doc.solid.faces(), key=lambda fc: fc.center().Z)


# =============================================================================================== outline mode on the box
d0 = w.doc
V0 = d0.solid.volume
n0 = len(d0.features)
w.command("partgen")
d = w.doc
f = d.feature(w.sel)
fid = f["id"]
pick_type("Wire mesh")
f = d.feature(fid)
ok(f["gen"] == "Wire mesh" and f["name"] == "Wire-mesh1" and f["params"]["pattern"] == "chicken", "the Part type box makes it a Wire mesh (name follows)")
ok(w.pg == {"fid": fid, "slot": "plane"} and "plane" in prompt().lower() and d.status[fid] == "ok", f"it waits for the plane: '{prompt()}'")
ok(fid in d.ext_out and d.ext_out[fid].get("waiting") and "mesh" not in d.ext_out[fid], "nothing is made until the plane and the boundary are picked")
info = w.preview_info()
ok(info is not None and info["parts"] == [] and w.shown_solid() is not None and abs(w.shown_solid().volume - V0) < 1e-6, "no solid is previewed; the part is as it was")
ok(not any(b.text().startswith("Gear systems") for b in w.props.findChildren(QPushButton)), "no Gear systems button on a wire mesh")

ok(w.mini_pick(("plane", "Front")) and wf.picks_of(d.feature(fid))["plane"] == {"k": "base", "n": "Front"} and w.pg["slot"] == "bnd", "a click on the Front plane in the small tree picks it as the plane")
ok(not w.mini_pick(("plane", "Top")), "the boundary box does not take a plane from the tree")
w.pg["slot"] = "plane"
ok(w.mini_pick(("plane", "Right")) and wf.picks_of(d.feature(fid))["plane"]["n"] == "Right", "and again: the plane box takes the next one")
w.do_undo()
d = w.doc
ok(wf.picks_of(d.feature(fid))["plane"] == {"k": "base", "n": "Front"}, "the plane pick is a step of Undo")
wf.picks_of(d.feature(fid))["plane"] = None
w.pg = {"fid": fid, "slot": "plane"}
w.update_all()
f = d.feature(fid)
top = top_face(d)
c = top.center()
w.pick_model(*px_of([c.X, c.Y, c.Z]))
pk = wf.picks_of(d.feature(fid))
ok(pk["plane"] is not None and pk["plane"]["k"] == "face" and w.pg["slot"] == "bnd", "a click on the top face picks the plane and moves on to the boundary")
ok("boundary" in prompt().lower(), f"prompt: '{prompt()}'")
edges = top.edges()
w.pick_model(*px_of(mid_of(edges[0])))
ok(len(pk["bnd"]) == 1 and pk["bnd"][0]["k"] == "edge" and d.status[fid].startswith("error") and "close" in d.status[fid], "one edge: the status says to pick the whole outline")
for e in edges[1:]:
    w.pick_model(*px_of(mid_of(e)))
ok(len(pk["bnd"]) == 4 and d.status[fid] == "ok", "four edges close up: the mesh is made")
s = stats()
ok(abs(s["area"] - 2400) < 1e-6 and s["pieces"] > 0, f"mesh area 60 x 40 = {s['area']:.0f}; {s['pieces']} wires")
ok(reads()["Mesh area"].startswith("2400") and reads()["Loose cut ends"] == f"{s['ends']:,}" and "Mass" in reads(), f"the panel shows the numbers worked out: {reads()}")
w.pick_model(*px_of(mid_of(edges[3])))
ok(len(pk["bnd"]) == 3 and d.status[fid].startswith("error"), "clicking an edge again takes it out")
w.pick_model(*px_of(mid_of(edges[3])))
ok(len(pk["bnd"]) == 4 and d.status[fid] == "ok", "and again puts it back")
w.do_undo()
ok(len(wf.picks_of(w.doc.feature(fid))["bnd"]) == 3, "each pick is one step of Undo")
w.do_redo() if w.redo else None
d = w.doc
f = d.feature(fid)
pk = wf.picks_of(f)
if len(pk["bnd"]) != 4:
    w.pick_model(*px_of(mid_of(edges[3])))
    pk = wf.picks_of(w.doc.feature(fid))
d = w.doc
ok(d.status[fid] == "ok", "four edges again")

# ---- the numbers: mesh size, wire, pattern, offset (in and out)
put("Mesh size", "6")
put("Wire diameter", "0.6")
s = stats()
ok(s["pieces"] > 100 and abs(s["area"] - 2400) < 1e-6, f"a finer mesh gives more wire: {s['pieces']} pieces")
chick = s["pieces"]
seg("Pattern", "welded")
s = stats()
ok(d.feature(fid)["params"]["pattern"] == "welded" and s["ends"] == 2 * s["pieces"], f"welded mesh: every wire is a stick cut at both ends ({s['pieces']} sticks)")
seg("Pattern", "chain")
ok(stats()["pieces"] > 0 and d.feature(fid)["params"]["pattern"] == "chain", "chain link")
seg("Pattern", "chicken")
ok(stats()["pieces"] == chick, "back to chicken wire: the same mesh")
put("Offset", "3")
ok(abs(stats()["area"] - 54 * 34) < 1e-6, f"offset 3 inward: {stats()['area']:.0f} = 54 x 34")
seg("Offset goes", "out")
ok(abs(stats()["area"] - 66 * 46) < 1e-6, f"offset 3 outward: {stats()['area']:.0f} = 66 x 46")
put("Offset", "-3")
ok(abs(stats()["area"] - 54 * 34) < 1e-6, "a negative offset goes the other way")
seg("Offset goes", "in")
put("Offset", "40")
ok(d.status[fid].startswith("error") and "larger" in d.status[fid], "an offset that eats the area is reported: " + d.status[fid][:60])
seg("Offset goes", "in")
put("Offset", "0")
ok(d.status[fid] == "ok" and abs(stats()["area"] - 2400) < 1e-6, "offset 0 on the boundary")
put("Mesh size", "0")
ok(d.status[fid].startswith("error") and "mesh size" in d.status[fid], "mesh size 0 is refused: " + d.status[fid])
put("Mesh size", "6")
put("Turn the pattern by", "45")
seg("Pattern", "welded")
P = d.ext_out[fid]["mesh"]["pieces"]
dd = P[:, 1] - P[:, 0]
ok(sorted(set(np.round(np.degrees(np.arctan2(dd[:, 1], dd[:, 0])) % 180, 2))) == [45.0, 135.0], "the pattern turned by 45 degrees")
put("Turn the pattern by", "0")
seg("Pattern", "chicken")

# ---- RAW EDGE in what is drawn: no wire round the boundary, the cut ends are loose
out = d.ext_out[fid]
ring = out["region"][0][0]
P = out["mesh"]["pieces"].reshape(-1, 2)
x0, x1, y0, y1 = ring[:, 0].min(), ring[:, 0].max(), ring[:, 1].min(), ring[:, 1].max()
inside = (P[:, 0] >= x0 - 1e-6) & (P[:, 0] <= x1 + 1e-6) & (P[:, 1] >= y0 - 1e-6) & (P[:, 1] <= y1 + 1e-6)
ok(bool(inside.all()), "every wire ends inside the boundary or on it")
along = [(np.abs(a[0] - b[0]) < 1e-9 and (np.isclose(a[0], x0) or np.isclose(a[0], x1))) or (np.abs(a[1] - b[1]) < 1e-9 and (np.isclose(a[1], y0) or np.isclose(a[1], y1)))
         for a, b in out["mesh"]["pieces"]]
ok(not any(along), "no wire lies along the boundary: it is cut, not framed")
ok(out["mesh"]["stats"]["ends"] > 20, f"{out['mesh']['stats']['ends']} loose ends at the cut")

# ---- drawn in the view: blue while the panel is the one being made, steel afterwards; the picks and the area are marked
pl = pv.Plotter(off_screen=True, window_size=(500, 400))
before = len(pl.renderer.actors)
w.draw_partgen(pl, pv)
cols = [tuple(round(x, 2) for x in a.GetProperty().GetColor()) for a in list(pl.renderer.actors.values())[before:]]
ok(any(abs(c_[2] - 0.95) < 0.02 and abs(c_[0] - 0.20) < 0.02 for c_ in cols) and len(cols) >= 4, f"the wires are blue while it is being made, with the picks and the area marked ({len(cols)} things)")
pl.close()

# ---- OK: the part is as it was (the solid is not changed), the mesh stays
w.pm_ok()
ok(w.left.currentIndex() == 0 and w.pg is None and w.created_new is None, "OK closes the panel")
ok(abs(w.doc.solid.volume - V0) < 1e-6 and len(w.doc.features) == n0 + 1, "a wire mesh adds nothing to the solid")
pl = pv.Plotter(off_screen=True, window_size=(500, 400))
w.draw_partgen(pl, pv)
cols = [tuple(round(x, 2) for x in a.GetProperty().GetColor()) for a in pl.renderer.actors.values()]
ok(len(cols) == 1 and cols[0][2] > 0.8 and cols[0][0] > 0.6, f"closed: only the mesh is drawn, in steel {cols}")
pl.close()

# ---- save / load keeps it
back = pm.Document.from_json(w.doc.to_json()); back.rebuild()
ok(back.status[fid] == "ok" and back.ext_out[fid]["mesh"]["stats"] == w.doc.ext_out[fid]["mesh"]["stats"], "file round trip: the same mesh")

# ---- reopening: the picks are there, nothing waits for a click, a change is live
d = w.doc
w.tree_double(w.tree.findItems(d.feature(fid)["name"], 0x1 | 0x40 if False else pm_app.Qt.MatchFlag.MatchContains | pm_app.Qt.MatchFlag.MatchRecursive)[0], 0)
ok(w.left.currentIndex() == 1 and w.pg["slot"] is None and "Press OK" in prompt() and not field("Part type").isEnabled(), f"reopened: '{prompt()}'")
put("Offset", "2")
ok(abs(stats_ := wf.stats(w.doc, w.doc.feature(fid))["area"] - 56 * 36) < 1e-6, "a change on the reopened part is applied")
w.pm_cancel()
ok(w.doc.feature(fid) is not None and w.left.currentIndex() == 0, "Cancel on a part that was already there keeps it")

# ---- Cancel on a new mesh takes it fully back, even after picks
n1 = len(w.doc.features)
w.command("partgen")
pick_type("Wire mesh")
w.pick_model(*px_of([c.X, c.Y, c.Z]))
w.pick_model(*px_of(mid_of(edges[0])))
ok(len(w.doc.features) == n1 + 1, "a second mesh with a pick in it")
w.pm_cancel()
ok(len(w.doc.features) == n1 and w.pg is None, "Cancel takes the new mesh back")

# =============================================================================================== tube centre: the top of a welded frame (one ring face)
from build123d import Align, Box, Cylinder, Pos, Rot
import exchange as ex
MIN = (Align.MIN, Align.MIN, Align.MIN)
frame = (Box(600, 400, 40, align=MIN) - Pos(40, 40, -1) * Box(520, 320, 42, align=MIN)).solids()[0]
dj = pm.Document()
dj.add(pm.new_feature("imported", brep=ex.pack(frame), source="frame", name="Frame"))
dj.rebuild()
w.restore(dj.to_json(), None)
d = w.doc
ok(abs(d.solid.volume - (600 * 400 - 520 * 320) * 40) < 1, "a frame of four 40 mm square tubes, welded: its top is one ring-shaped face")
w.command("partgen")
fid = w.sel
pick_type("Wire mesh")
ftop = top_face(w.doc)
cc = ftop.center()
w.pick_model(*px_of([cc.X, cc.Y, cc.Z]) if False else px_of([300, 20, 40]))                  # the plane: the top of a tube
pk = wf.picks_of(w.doc.feature(fid))
ok(pk["plane"] is not None, "the plane is the top of the frame")
seg("Boundary from", "centre")
ok(w.pg["slot"] == "bnd" and wf.picks_of(w.doc.feature(fid))["bnd"] == [], "changing to Tube centre empties the boundary and waits for the tubes")
w.pick_model(*px_of([300, 20, 40]))
d = w.doc
ok(d.status[fid] == "ok" and abs(stats()["area"] - 560 * 360) < 1e-3, f"the mesh spans the middle lines of the tubes: {stats()['area']:.0f} = 560 x 360")
put("Offset", "20")
ok(abs(stats()["area"] - 520 * 320) < 1e-3, "tube centre + 20 inward: the opening between the tubes (520 x 320)")
seg("Offset goes", "out")
ok(abs(stats()["area"] - 600 * 400) < 1e-3, "tube centre + 20 outward: out to the outside of the tubes (600 x 400)")
seg("Offset goes", "in")
put("Offset", "0")
w.pm_ok()

# ---- round tubes: the middle line is the axis; a frame of four round tubes, axes in the Top plane
R = 20.0
tubes = (Pos(0, 0, 0) * Rot(0, 90, 0) * Cylinder(R, 600, align=(Align.CENTER, Align.CENTER, Align.MIN)))
tubes = Pos(0, 0, 0) * (Rot(0, 90, 0) * Cylinder(R, 600, align=(Align.CENTER, Align.CENTER, Align.MIN)))
x_tube = lambda y: Pos(0, y, 0) * Rot(0, 90, 0) * Cylinder(R, 600, align=(Align.CENTER, Align.CENTER, Align.MIN))
y_tube = lambda x: Pos(x, 0, 0) * Rot(-90, 0, 0) * Cylinder(R, 400, align=(Align.CENTER, Align.CENTER, Align.MIN))
rf = x_tube(0) + x_tube(400) + y_tube(0) + y_tube(600)
rf = rf.solids()[0] if hasattr(rf, "solids") else rf
dj = pm.Document()
dj.add(pm.new_feature("imported", brep=ex.pack(rf), source="round frame", name="Round frame"))
dj.rebuild()
w.restore(dj.to_json(), None)
d = w.doc
w.command("partgen")
fid = w.sel
pick_type("Wire mesh")
f = d.feature(fid)
wf.picks_of(f)["plane"] = {"k": "base", "n": "Top"}
f["params"]["src"] = "centre"
wf.picks_of(f)["bnd"] = [wf._flat_or_cyl(d, fc) for fc in d.solid.faces() if fc.geom_type.name == "CYLINDER"]
w.update_all()
ok(len(wf.picks_of(f)["bnd"]) >= 4, f"{len(wf.picks_of(f)['bnd'])} round faces picked")
ok(w.doc.status[fid] == "ok" and abs(stats()["area"] - 600 * 400) < 1.0, f"four round tubes: the mesh spans their axes, {stats()['area']:.0f} = 600 x 400 ({w.doc.status[fid]})")
put("Offset", "R" if False else "20")
ok(abs(stats()["area"] - 560 * 360) < 1.0, "the tube radius as an offset (inward): the opening between the tubes' surfaces")
w.pm_cancel()

# =============================================================================================== a tube that stands across the plane, nonsense picks
w.restore(pm.Document.from_json(d0.to_json()).to_json(), None)
w.command("partgen")
fid = w.sel
pick_type("Wire mesh")
f = w.doc.feature(fid)
top = top_face(w.doc)
c = top.center()
w.pick_model(*px_of([c.X, c.Y, c.Z]))
seg("Boundary from", "centre")
side = [fc for fc in w.doc.solid.faces() if abs(fc.normal_at().Z) < 0.1][0]
wf.picks_of(w.doc.feature(fid))["bnd"] = [wf._flat_or_cyl(w.doc, side)]
w.update_all()
ok(w.doc.status[fid].startswith("error") and "across" in w.doc.status[fid], "a face standing across the plane is not a tube lying along it: " + w.doc.status[fid][:70])
w.pm_cancel()

# =============================================================================================== a gear is unaffected
w.command("partgen")
gid = w.sel
ok(w.doc.feature(gid)["gen"] == "Spur gear" and w.doc.status[gid] == "ok" and w.preview_info() is not None and len(w.preview_info()["parts"]) == 1, "the Part Generator still starts on a spur gear, previewed")
w.pm_cancel()
print("\nOK wiremesh ui")
