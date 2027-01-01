"""Convert Entities follows the part (sketch_conv.py): every converted line / arc / circle keeps a reference to the part edge it came from (one record per
edge, m.conv), and whenever the part is rebuilt the copy is put where that edge projects onto the sketch plane now - so an offset held to it (the offset
dimension of Offset Entities) moves too, a hole's size follows, a deleted section leaves the rest referenced, an edge that has gone keeps its last position and
is reported, and all of it survives saving."""
import faulthandler
faulthandler.dump_traceback_later(170, exit=True)
import math
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from PyQt6.QtWidgets import QApplication

app = QApplication([])
import pm_app
import pm_model as pm
import sketch_conv
import sketch_ext
import sketcher_offset as skoff
import sketcher_core as sc
import sk_tools as sk

BAD = []


def ok(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        BAD.append(what)


def near(a, b, tol=1e-6):
    return abs(a - b) <= tol


def make_part(with_hole=False, slot=False):
    """A base sketch on Top (40 x 30 rectangle, or a slot), an extrude of 10; returns (document, base sketch id)."""
    d = pm.Document()
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    if slot:
        sk.add_slot_straight(m, (0, 0), (40, 0), (20, 6))
    else:
        sk.add_rect_corner(m, (0, 0), (40, 30))
    if with_hole:
        sk.add_circle(m, (20, 15), (25, 15))
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="10"))
    d.rebuild()
    return d, s["id"]


def top_face(d):
    fs = d.solid.faces()
    return max(range(len(fs)), key=lambda i: fs[i].center().Z)


def frame_of(d, sid):
    return sketch_ext.frame(d.planes[sid])


def world(d, sid, uv):
    return sketch_ext.lift(frame_of(d, sid), uv)


def edit_base(d, base, fn):
    m = d.models[base]
    fn(m)
    sk.solve_model(m)
    d.store_sketch(base)
    d.rebuild()


def move_right_side(dx):
    def fn(m):
        for p, q in m.pts.items():
            if q[0] > 30:
                q[0] += dx
    return fn


w = pm_app.MainWindow()
ed = w.ed
ed.size_fn = lambda: (1000.0, 700.0)
MSG = []
w.say = lambda t: MSG.append(t)


def open_sketch_on_top(d, base):
    w.doc = d
    w.sel = None
    w.update_all(fit=True)
    w.sel_edges = []
    w.sel_face = {"ref": d.face_ref(d.solid.faces()[top_face(d)]), "index": top_face(d)}
    w.command("sketch")
    return w.sel


# ======================================================================================================= 1. a rectangle: the copies and an offset follow
d, base = make_part()
sid = open_sketch_on_top(d, base)
ok(ed.active and ed.sk_id == sid, "a sketch on the top face is open")
ed.command_convert()
m = ed.m
ok(len(m.lns) == 4 and len(m.conv) == 4 and all(r["kind"] == "seg" for r in m.conv), f"four edges converted: four records, one per edge ({len(m.conv)})")
ok(any("follow the part" in t for t in MSG), "the message says they follow the part")
ok(all(r["ref"] is not None and r["ent"] in m.lns for r in m.conv), "each record has a reference to its part edge and the line that is its copy")
top_z = d.solid.bounding_box().max.Z
corners = sorted(tuple(round(float(x), 6) for x in world(d, sid, m.pts[p])) for p in sk.entity_points(m, [("ln", i) for i in m.lns]))
ok(all(near(c[2], top_z) for c in corners) and near(max(c[0] for c in corners), 40) and near(max(c[1] for c in corners), 30), "they lie on the top face outline")

chn = skoff.find_chains(m, [("ln", i) for i in m.lns])
ok(len(chn) == 1 and chn[0]["closed"], "the four copies share their corners: one closed outline, as they always did")
ok(len(ed.offset_extend([("ln", sorted(m.lns)[0])])) == 4, "so Offset's Auto closed loop takes the whole outline from one click on one of them")

# an offset held to the converted outline (the Offset Entities panel)
ed.sel = []
ed.command_offset()
ok(ed.off is not None and len(ed.off["items"]) == 0, "the Offset panel opens")
ed.off["items"] = [("ln", i) for i in sorted(m.lns)]
ed.offset_set("2")
ok(ed.offset_ok(), "offset 2 mm outward of the converted outline")
offs = [c for c in m.cons if c["type"] == "dim_off"]
ok(len(offs) == 4, "the offset is held by offset dimensions")
w.leave_sketch()


def sketch_world_extent(d, sid, keys):
    mm = d.models[sid]
    pts = np.array([world(d, sid, mm.pts[p]) for p in sk.entity_points(mm, keys)])
    return pts.min(axis=0), pts.max(axis=0)


def conv_lines(d, sid):
    mm = d.models[sid]
    ids = {r["ent"] for r in mm.conv}
    return [("ln", i) for i in mm.lns if i in ids], [("ln", i) for i in mm.lns if i not in ids]


a, b = conv_lines(d, sid)
lo, hi = sketch_world_extent(d, sid, a)
olo, ohi = sketch_world_extent(d, sid, b)
ok(near(hi[0] - lo[0], 40) and near(hi[1] - lo[1], 30) and near(ohi[0] - olo[0], 44) and near(ohi[1] - olo[1], 34), "before the change: outline 40 x 30, offset outline 44 x 34")

# ---- the part changes: the base rectangle is 15 mm longer
edit_base(d, base, move_right_side(15.0))
ok(near(d.solid.bounding_box().max.X - d.solid.bounding_box().min.X, 55), "the part is now 55 long")
a, b = conv_lines(d, sid)
lo, hi = sketch_world_extent(d, sid, a)
olo, ohi = sketch_world_extent(d, sid, b)
ok(near(hi[0] - lo[0], 55) and near(hi[1] - lo[1], 30), f"the converted outline follows the part: {hi[0] - lo[0]:.3f} x {hi[1] - lo[1]:.3f}")
ok(near(ohi[0] - olo[0], 59) and near(ohi[1] - olo[1], 34), f"and the offset held to it follows: {ohi[0] - olo[0]:.3f} x {ohi[1] - olo[1]:.3f}")
ok(near(lo[0], d.solid.bounding_box().min.X) and near(hi[0], d.solid.bounding_box().max.X), "the copies lie exactly on the part's edges")
ok(not any(r.get("lost") for r in d.models[sid].conv), "nothing is reported lost")
chn = skoff.find_chains(d.models[sid], a)
ok(len(chn) == 1 and chn[0]["closed"], "the converted outline is still one closed outline after the change (the corners stayed shared)")

# ---- a section is deleted: the rest stays referenced
mm = d.models[sid]
gone = mm.conv[0]["ent"]
keep = [r["ent"] for r in mm.conv[1:]]
mm.delete([("ln", gone)])
sk.solve_model(mm)
d.store_sketch(sid)
d.rebuild()
mm = d.models[sid]
ok(len(mm.conv) == 3 and [r["ent"] for r in mm.conv] == keep, "deleting one converted line drops only its record; the other three stay")
edit_base(d, base, move_right_side(-5.0))
mm = d.models[sid]
a, b = conv_lines(d, sid)
lo, hi = sketch_world_extent(d, sid, [k for k in a if k[1] != gone])
ok(near(hi[0], d.solid.bounding_box().max.X) and near(lo[0], d.solid.bounding_box().min.X), "the three that are left still follow the part")

# ---- save and load keep the references
d2 = pm.Document.from_json(d.to_json())
d2.rebuild()
ok(len(d2.models[sid].conv) == 3, "saved and reopened: the records are still there")
edit_base(d2, base, move_right_side(8.0))
lo2, hi2 = sketch_world_extent(d2, sid, [("ln", r["ent"]) for r in d2.models[sid].conv])
ok(near(hi2[0], d2.solid.bounding_box().max.X), "... and they still follow")

# ---- an edge that has gone: it keeps its last position and the sketch says so
d3, base3 = make_part()
sid3 = open_sketch_on_top(d3, base3)
ed.command_convert()
w.leave_sketch()
mm = d3.models[sid3]
rec = mm.conv[0]
was = [list(mm.pts[p]) for p in mm.lns[rec["ent"]]]
rec["ref"] = {"c": [900.0, 900.0, 900.0], "n": [0.0, 0.0, 1.0]}
d3.store_sketch(sid3)
d3.rebuild()
rep = d3.reports[sid3]
now = [list(d3.models[sid3].pts[p]) for p in d3.models[sid3].lns[rec["ent"]]]
ok(now == was, "a reference that cannot be found leaves its line where it was")
ok(d3.models[sid3].conv[0].get("lost") and any("Converted line" in t for t in rep.messages), f"and the sketch reports it ({[t for t in rep.messages][:1]})")

# ======================================================================================================= 2. a hole: its size follows, and an offset of it
d4, base4 = make_part(with_hole=True)
sid4 = open_sketch_on_top(d4, base4)
ed.command_convert()
m4 = ed.m
circ = [r for r in m4.conv if r["kind"] == "ci"]
ok(len(circ) == 1 and len(m4.cis) == 1, "a hole converts to a circle with its own record")
cid = circ[0]["ent"]
ok(any(c["type"] == "fixed" and c["refs"] == [("ci", cid)] for c in m4.cons), "its size is held (a fixed relation on the circle)")
r = sk.solve_model(m4)
ok(r.dof == 0 and not r.conflicts, f"the converted sketch is fully defined ({r.dof} degrees of freedom)")
ed.sel = []
ed.command_offset()
ed.off["items"] = [("ci", cid)]
ed.offset_set("3")
ed.offset_ok()
ok(len(m4.cis) == 2, "a circle offset made")
w.leave_sketch()


def radii(d, sid):
    return sorted(round(c["r"], 6) for c in d.models[sid].cis.values())


ok(radii(d4, sid4) == [5.0, 8.0], f"radii before: {radii(d4, sid4)}")
edit_base(d4, base4, lambda m: [c.__setitem__("r", 7.0) for c in m.cis.values()])
ok(radii(d4, sid4) == [7.0, 10.0], f"the hole grows to 7: the converted circle is 7 and the offset held to it is 10 ({radii(d4, sid4)})")
cen = d4.models[sid4].pts[d4.models[sid4].cis[cid]["c"]]
ok(near(float(world(d4, sid4, cen)[0]), 20.0) and near(float(world(d4, sid4, cen)[1]), 15.0), "and it is still centred on the hole")

# ======================================================================================================= 3. a slot: its arcs follow
d5, base5 = make_part(slot=True)
sid5 = open_sketch_on_top(d5, base5)
ed.command_convert()
m5 = ed.m
kinds = sorted(r["kind"] for r in m5.conv)
ok(kinds == ["ar", "ar", "seg", "seg"], f"a slot converts to two lines and two arcs, each with a record ({kinds})")
sk.solve_model(m5)
w.leave_sketch()


def longer_slot(m):
    for p, q in m.pts.items():
        if q[0] > 30:
            q[0] += 12.0


def extent_x(d, sid):
    mm = d.models[sid]
    pts = np.array([world(d, sid, mm.pts[p]) for p in sk.entity_points(mm, [("ln", i) for i in mm.lns] + [("ar", i) for i in mm.ars])])
    return float(pts[:, 0].min()), float(pts[:, 0].max())


x0, x1 = extent_x(d5, sid5)
ok(near(x1 - x0, 40.0), f"the slot outline's corners span {x1 - x0:.3f} before")
edit_base(d5, base5, longer_slot)
x0, x1 = extent_x(d5, sid5)
bb = d5.solid.bounding_box()
ok(near(x1 - x0, 52.0), f"after making the base slot 12 longer the converted lines and arcs span {x1 - x0:.3f}")
arc_ok = all(near(math.hypot(*(np.array(d5.models[sid5].pts[a["s"]]) - np.array(d5.models[sid5].pts[a["c"]]))),
                  math.hypot(*(np.array(d5.models[sid5].pts[a["e"]]) - np.array(d5.models[sid5].pts[a["c"]]))), 1e-6) for a in d5.models[sid5].ars.values())
ok(arc_ok and len(d5.models[sid5].ars) == 2, "the arcs are still true arcs (start and end on the same circle about the centre)")

# ======================================================================================================= 4. a curve seen at an angle: short pieces that follow too
from build123d import Edge, Plane, Vector


class FakeDoc:
    """Just enough of the document for sketch_conv.apply: a plane for the sketch, the part before it, and edge resolution."""
    def __init__(self, plane, edge):
        self.planes = {"s1": plane}
        self.edge = edge

    def solid_before(self, fid):
        return object()

    def resolve_edge(self, ref, solid):
        return self.edge


circle_edge = Edge.make_circle(10.0)                        # in the XY plane
tilt = Plane(origin=(0, 0, 0), x_dir=(1, 0, 0), z_dir=(0, math.sin(math.radians(60)), math.cos(math.radians(60))))
sm = sc.Model()
sm.ensure_origin()
fd = FakeDoc(tilt, circle_edge)
tfr = sketch_ext.frame(tilt)
ts = np.linspace(0.0, 1.0, 25)
uv = sketch_conv.to_plane(tfr, sketch_conv.sample(circle_edge, ts))
ok(sk.circumcircle(tuple(uv[3]), tuple(uv[10]), tuple(uv[19])) is not None and np.max(np.abs(np.hypot(uv[:, 0], uv[:, 1]) - 10.0)) > 1.0, "an ellipse: seen at 60 degrees the circle does not stay a circle")
for i in range(24):
    a_, b_ = sm.add_point(*uv[i]), sm.add_point(*uv[i + 1])
    lid = sm.add_line(a_, b_)
    sketch_conv.hold(sm, "ln", lid)
    sketch_conv.add_record(sm, "seg", {"c": [0, 0, 0]}, lid, t0=float(ts[i]), t1=float(ts[i + 1]))
big = Edge.make_ellipse(20.0, 10.0)
fd.edge = big                                               # the part changes: the edge is now an ellipse of 20 x 10 in the XY plane
prob, changed = sketch_conv.apply(fd, "s1", sm)
now = np.array([sm.pts[p] for lid in sm.lns for p in sm.lns[lid]])
want = sketch_conv.to_plane(tfr, sketch_conv.sample(big, ts))
first = np.array(sm.pts[sm.lns[sm.conv[0]["ent"]][0]])
ok(changed and not prob and np.linalg.norm(first - want[0]) < 1e-6, "the short pieces of a curve seen at an angle follow the edge (24 pieces)")
last = np.array(sm.pts[sm.lns[sm.conv[23]["ent"]][1]])
ok(np.linalg.norm(last - want[24]) < 1e-6 and len(sm.lns) == 24, "all 24 pieces are where the edge is now")

# a shared corner that comes apart: the two pieces that met there each get their own point
sm2 = sc.Model()
sm2.ensure_origin()
pa, pb, pc = sm2.add_point(0, 0), sm2.add_point(10, 0), sm2.add_point(10, 10)
l1, l2 = sm2.add_line(pa, pb), sm2.add_line(pb, pc)
for lid in (l1, l2):
    sketch_conv.hold(sm2, "ln", lid)
sketch_conv.add_record(sm2, "seg", {"r": 1}, l1, t0=0.0, t1=1.0)
sketch_conv.add_record(sm2, "seg", {"r": 2}, l2, t0=0.0, t1=1.0)
e1, e2 = Edge.make_line((0, 0, 0), (12, 0, 0)), Edge.make_line((10, 1, 0), (10, 10, 0))
fd2 = FakeDoc(Plane.XY, None)
fd2.resolve_edge = lambda ref, solid: e1 if ref == {"r": 1} else e2
prob, changed = sketch_conv.apply(fd2, "s1", sm2)
ok(sm2.lns[l1][1] != sm2.lns[l2][0], "two edges that met at a corner and no longer do: the corner splits into two points")
ok(near(sm2.pts[sm2.lns[l1][1]][0], 12.0) and near(sm2.pts[sm2.lns[l2][0]][1], 1.0), "each end is where its own edge ends now")

print("\n" + ("ALL OK" if not BAD else f"{len(BAD)} FAILED: {BAD}"))
sys.exit(1 if BAD else 0)
