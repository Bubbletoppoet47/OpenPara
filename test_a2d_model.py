"""2D Assembly (dev add-on assembly2d): the model and its solver, with no window - bodies of parts seen from the Top as flat lines (hidden lines removed), the handles of the outline,
relations (coincident, point on line, parallel, perpendicular, horizontal, vertical, collinear, tangent, concentric, distance, angle, pin) and Fixed, degrees of freedom, a relation that
cannot hold is refused, a body slides along what its relations leave free, undo, the file, the copies that follow a part (stale / pulled / lost) and the 3D assembly the layout stands for.
python test_a2d_model.py"""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import json
import math
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "dev_addons", "assembly2d"), os.path.join(HERE, "dev_addons", "drawings"), os.path.join(HERE, "dev_addons", "workbench"), os.path.join(HERE, "shared"), HERE]
import numpy as np

import a2d_model as M
import dr_geom
import dr_proj as P
import wb_example as ex

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def near(a, b, tol=1e-5):
    return abs(a - b) <= tol


def plate(w=160, h=90):
    """A plate with one big hole (centre 100, 45, radius 14) and a small one (centre 20, 20, radius 3)."""
    import pm_model as pm
    import sk_tools as sk
    d = pm.Document()
    d.params = {"H": "10"}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    rc = sk.add_rect_corner(m, (0, 0), (w, h))
    m.add_con("dim_h", [("ln", rc["lns"][0])], value=float(w))
    m.add_con("dim_v", [("ln", rc["lns"][1])], value=float(h))
    m.add_circle(m.add_point(100, 45), 14.0)
    m.add_circle(m.add_point(20, 20), 3.0)
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    return json.loads(d.to_json())


bar, _s = ex.part_doc(100, 20, 10)
bar2, _s2 = ex.part_doc(130, 20, 10)
pl = plate()


def new(*models):
    a = M.Assembly2D()
    ids = [a.add_model(n, "part", d) for n, d in models]
    return a, ids


def pt(a, bid, i=None, at=None):
    """A point ref of a body: the handle (fx, fy) of its outline box."""
    pr = a.proj_of_body(a.body(bid))
    return {"body": bid, "k": "pt", "p": list(pr.outline_pt(*at)), "o": list(at)}


def side(a, bid, name):
    pr = a.proj_of_body(a.body(bid))
    p, q = pr.outline_line(name)
    return {"body": bid, "k": "line", "a": list(p), "b": list(q), "o": name}


# ------------------------------------------------------------------------------------------------------------------------------ the lines of a model
a, (mb, mp) = new(("Bar", bar), ("Plate", pl))
pr = a.proj_of(mb)
ok(all(near(x, y, 1e-6) for x, y in zip(pr.bbox, (0, 0, 100, 20))), f"the bar seen from the Top is 100 x 20 with its origin at a corner ({pr.bbox})")
ok(len(pr.pts) == M.N_OUTLINE and len(pr.lines) == 4 and not pr.circles, f"its points are the nine handles of the outline (the corners and middles of its lines are the same points): {len(pr.pts)}, {len(pr.lines)} lines")
pp = a.proj_of(mp)
ok(len(pp.circles) == 2 and len(pp.pts) > M.N_OUTLINE, f"a plate with two holes has two circles and their centres are points ({len(pp.circles)} circles, {len(pp.pts)} points)")
ok(any(near(p[0], 100) and near(p[1], 45) for p in pp.pts[M.N_OUTLINE:]), "the centre of the big hole is a point")
ok(a.view == "Top" and a.set_view("Front") == 0 and a.proj_of(mb).bbox[2] - a.proj_of(mb).bbox[0] == 100.0 and near(a.proj_of(mb).bbox[3], 10), "another view draws the lines again (the Front: 100 x 10)")
a.set_view("Top")
try:
    a.set_view("Isometric")
    ok(False, "an axonometric view is refused")
except M.A2DError:
    ok(True, "only the six sides can be a view of a 2D assembly")

# ------------------------------------------------------------------------------------------------------------------------------ bodies
a, (mb, mp) = new(("Bar", bar), ("Plate", pl))
A = a.add_body(mb, 0, 0)
B = a.add_body(mb, 150, 10)
ok(a.body(A)["fixed"] and not a.body(B)["fixed"], "the first body is fixed, the next one is free")
ok(a.body(A)["name"] == "Bar 1" and a.body(B)["name"] == "Bar 2", "bodies are named after their model")
ok(a.report()["dof"] == 3 and a.report()["bodies"][B] == 3 and a.report()["bodies"][A] is None, "a free body has 3 degrees of freedom, a fixed one has none")
ok(a.body_at((50, 10), 1.0) == A and a.body_at((125, 10), 1.0) is None and a.body_at((200, 20), 1.0) == B, "a body is found by a line near the pointer, or by its box")
ok(near(a.bbox()[0], 0) and near(a.bbox()[2], 250), f"the bounds of everything ({a.bbox()})")

# ------------------------------------------------------------------------------------------------------------------------------ relations
r1 = a.add_relation("coincident", [pt(a, A, at=(1, 1)), pt(a, B, at=(0, 1))])                   # the top right of A on the top left of B
b = a.body(B)
ok(near(b["x"], 100) and near(b["y"], 0), f"a coincident of two corners puts the second body there ({b['x']:.4f}, {b['y']:.4f})")
rep = a.report()
ok(rep["dof"] == 1 and rep["bodies"][B] == 1, f"it leaves the turn about that corner ({rep['dof']} degree of freedom)")
r2 = a.add_relation("horizontal", [side(a, B, "top")])
rep = a.report()
ok(rep["dof"] == 0 and rep["bodies"][B] == 0 and near(b["rot"], 0, 1e-4), "a horizontal line takes the turn: the body is fully defined")
ok(a.status_text().startswith("2 bodies   2 relations   fully defined"), f"the status says so ({a.status_text()})")
try:
    a.add_relation("coincident", [pt(a, B, at=(1, 1)), pt(a, A, at=(0, 0))])
    ok(False, "a relation that cannot hold is refused")
except M.A2DError as ex:
    ok(True, f"a relation that cannot hold with the others is refused ({ex})")
ok(near(b["x"], 100) and near(b["y"], 0) and len(a.relations) == 2, "and nothing moved")
ok(a.report()["conflicts"] == [], "no relation is left not holding")
try:
    a.add_relation("parallel", [side(a, B, "top"), side(a, B, "bottom")])
    ok(False, "two picks on one body are refused")
except M.A2DError:
    ok(True, "two picks on the same body make no relation (a body does not change shape)")
a.add_relation("parallel", [side(a, A, "top"), side(a, B, "top")])
rep = a.report()
ok(rep["redundant"] == 1 and rep["conflicts"] == [], f"a relation that says nothing new is counted as redundant, not refused ({rep['redundant']})")
a.remove_relation(a.relations[-1]["id"])

# a point on a line: the body slides along it
a, (mb,) = new(("Bar", bar))
A = a.add_body(mb, 0, 0)
B = a.add_body(mb, 150, 80)
a.add_relation("coincident", [pt(a, B, at=(0, 0)), side(a, A, "top")])                         # its bottom left corner on the top line of A (y = 20, on and on)
b = a.body(B)
ok(near(b["y"], 20), f"a point on a line comes onto it ({b['y']:.4f})")
a.add_relation("horizontal", [side(a, B, "bottom")])
a.pull(B, (60, 90, 0))
ok(near(b["y"], 20, 1e-6) and near(b["x"], 60, 1e-4) and near(b["rot"], 0, 1e-4), f"pulled up and to the left it slides along the line and stays on it ({b['x']:.3f}, {b['y']:.3f})")
a.pull(B, (-200, 20, 0))
ok(near(b["y"], 20, 1e-6) and near(b["x"], -200, 1e-3), f"and carries on past the end of the line ({b['x']:.3f})")
rep = a.report()
ok(rep["dof"] == 1, f"one degree of freedom is left: the slide ({rep['dof']})")
a.set_fixed(B, True)
ok(a.pull(B, (0, 0, 0)) is False and near(b["x"], -200, 1e-3), "a body that is fixed does not follow a pull")
a.set_fixed(B, False)

# distance and angle
a, (mb,) = new(("Bar", bar))
A = a.add_body(mb, 0, 0)
B = a.add_body(mb, 0, 55)
rd = a.add_relation("distance", [side(a, A, "top"), side(a, B, "bottom")])
rel = a.relation(rd)
ok(near(rel["value"], 35) and near(a.body(B)["y"], 55), f"a distance between two lines takes what they measure now ({rel['value']:.4f})")
a.set_relation_value(rd, 50)
ok(near(a.body(B)["y"], 70, 1e-5) and near(a.body(B)["rot"], 0, 1e-4), f"typing 50 moves the body ({a.body(B)['y']:.4f})")
try:
    a.set_relation_value(rd, -3)
    ok(False, "a negative distance is refused")
except M.A2DError:
    ok(True, "a distance cannot be negative")
ok(near(a.body(B)["y"], 70, 1e-5), "and nothing changed")
C = a.add_body(mb, 300, 0)
ra = a.add_relation("angle", [side(a, A, "bottom"), side(a, C, "bottom")])
ok(near(a.relation(ra)["value"], 0, 1e-6), "an angle takes what the lines make now (0)")
a.set_relation_value(ra, 30)
ok(near(a.body(C)["rot"], 30, 1e-4), f"typing 30 turns the body ({a.body(C)['rot']:.4f})")
D = a.add_body(mb, 400, 0)
a.add_relation("perpendicular", [side(a, A, "bottom"), side(a, D, "bottom")])
ok(near(abs(a.body(D)["rot"]), 90, 1e-3), f"perpendicular turns it a quarter ({a.body(D)['rot']:.4f})")

# circles: concentric, tangent, a pinned point
a, (mp,) = new(("Plate", pl))
A = a.add_body(mp, 0, 0)
B = a.add_body(mp, 300, 100)
pa, pb = a.proj_of_body(a.body(A)), a.proj_of_body(a.body(B))
big = [e for e in pa.circles if near(e["r"], 14)][0]
ca = {"body": A, "k": "circle", "c": list(big["c"]), "r": 14.0}
cb = {"body": B, "k": "circle", "c": list(big["c"]), "r": 14.0}
a.add_relation("concentric", [ca, cb])
ok(near(a.body(B)["x"], 0, 1e-4) and near(a.body(B)["y"], 0, 1e-4), f"two holes made concentric put the plates on each other ({a.body(B)['x']:.4f}, {a.body(B)['y']:.4f})")
a.remove_relation(a.relations[-1]["id"])
a.body(B)["x"], a.body(B)["y"] = 300, 100
a.add_relation("tangent", [ca, cb])
w1, w2 = a.ref_world(ca), a.ref_world(cb)
ok(near(math.hypot(w1[1][0] - w2[1][0], w1[1][1] - w2[1][1]), 28, 1e-4), f"two circles made tangent touch from outside (centres {math.hypot(w1[1][0] - w2[1][0], w1[1][1] - w2[1][1]):.4f} apart)")
a.remove_relation(a.relations[-1]["id"])
rp = a.add_relation("pin", [{"body": B, "k": "pt", "p": [0.0, 0.0], "o": [0.0, 0.0]}])
x0, y0 = a.body(B)["x"], a.body(B)["y"]
a.pull(B, (x0 + 50, y0 + 40, 0))
ok(near(a.body(B)["x"], x0, 1e-5) and near(a.body(B)["y"], y0, 1e-5), "a pinned point does not move when the body is pulled")
a.pull(B, (x0, y0, 60), (1, 1, 1))
ok(near(a.body(B)["rot"], 60, 1e-3) and near(a.body(B)["x"], x0, 1e-4), f"but the body turns about it ({a.body(B)['rot']:.3f})")

# what picks and snaps
a, (mb, mp) = new(("Bar", bar), ("Plate", pl))
A = a.add_body(mb, 0, 0)
B = a.add_body(mp, 200, 0)
got = a.pick((99.2, 19.4), 2.0, 2.0)
ok(got and got["kind"] == "pt" and got["body"] == A and got["outline"] and near(got["at"][0], 100) and near(got["at"][1], 20), "a pointer near a corner picks the corner (a handle of the outline)")
got = a.pick((30, 19.2), 2.0, 2.0)
ok(got and got["kind"] == "line" and got["body"] == A, "near a line, not a point, it picks the line")
got = a.pick((30, 10), 2.0, 2.0)
ok(got is None, "away from everything it picks nothing")
got = a.pick((300 - 0.0, 45), 2.0, 2.0)
ok(got and got["kind"] == "pt" and got["body"] == B and not got["outline"], f"the centre of a hole is a point of its own ({got and got['kind']})")
got = a.pick((200 + 100 + 14.5, 45), 1.0, 1.0)
ok(got and got["kind"] == "circle" and got["body"] == B, "near the edge of a hole it picks the circle")
delta, snap = a.snap_move(A, (50.0, 3.0), 6.0)
ok(snap is None, "nothing near: the drag goes as it was")
delta, snap = a.snap_move(A, (98.0, 0.5), 6.0)
ok(snap is not None and snap["kind"] == "pt" and near(delta[0], 100) and near(delta[1], 0), f"a corner dragged near the corner of another body jumps onto it ({delta})")
ok(snap["mine"]["body"] == A and snap["other"]["body"] == B, "and says which two points met")
delta, snap = a.snap_move(A, (97.0, 60.0), 6.0)                                                  # the right side of A at x = 197, y 60..80: near the left side of the plate (x = 200, y 0..90), no point of it near
ok(snap is not None and snap["kind"] == "on" and near(delta[0], 100, 1e-6) and near(delta[1], 60.0), f"a side near a line of another body is put on it ({snap and snap['kind']}, {delta})")
rid = a.add_relation("coincident", [snap["mine"], snap["other"]], auto=True)
ok(a.relation(rid)["auto"] is True, "the relation a snap makes is marked automatic")

# undo
a, (mb,) = new(("Bar", bar))
A = a.add_body(mb, 0, 0)
B = a.add_body(mb, 150, 10)
s0 = a.snapshot()
a.add_relation("coincident", [pt(a, A, at=(1, 1)), pt(a, B, at=(0, 1))])
s1 = a.snapshot()
ok(len(a.relations) == 1 and near(a.body(B)["x"], 100), "a relation is made")
a.restore(s0)
ok(len(a.relations) == 0 and near(a.body(B)["x"], 150) and a.report()["dof"] == 3, "undo takes it back, and the bodies where they were")
a.restore(s1)
ok(len(a.relations) == 1 and near(a.body(B)["x"], 100), "redo brings it back")

# the file
a2 = M.Assembly2D.from_json(a.to_json())
ok(len(a2.bodies) == 2 and len(a2.relations) == 1 and a2.view == "Top" and near(a2.body(B)["x"], 100), "the file keeps the bodies, the relations and the view")
ok(not a2.shapes and (a2.models[0]["id"], "Top") in a2.projs, "and the lines of the models, so opening it needs no CAD kernel")
ok(a2.report()["dof"] == a.report()["dof"] and a2.conflicts() == [], "a file read again says the same")
a2.add_relation("horizontal", [side(a2, B, "top")])
ok(a2.report()["dof"] == 0, "and can be worked on")
try:
    M.Assembly2D.from_json("{}")
    ok(False, "something that is not a 2D assembly is refused")
except M.A2DError:
    ok(True, "a file that is not a 2D assembly is refused")
dmg = json.loads(a.to_json())
dmg["bodies"].append({"id": "b99", "model": "m999", "name": "x", "x": 0, "y": 0, "rot": 0, "fixed": False})
dmg["relations"].append({"id": "r99", "type": "coincident", "refs": [{"body": "b99", "k": "pt", "p": [0, 0]}]})
a3 = M.Assembly2D.from_json(json.dumps(dmg))
ok(len(a3.bodies) == 2 and len(a3.relations) == 1, "a body of a model that is not there, and what is tied to it, are left out of a damaged file")

# ------------------------------------------------------------------------------------------------------------------------------ the copies that follow a part
a = M.Assembly2D()
m1 = a.add_model("Bar", "part", bar, src="blk1")
m2 = a.add_model("Plate", "part", pl)
ok(a.add_model("Bar", "part", bar, src="blk1") == m1, "a model that follows a block is used again, not made twice")
A = a.add_body(m1, 0, 0)
B = a.add_body(m1, 150, 10)
a.add_body(m2, 0, 200)
a.add_relation("coincident", [pt(a, A, at=(1, 1)), pt(a, B, at=(0, 1))])
stale, lost = a.link_state({"blk1": bar})
ok(stale == [] and lost == [], "a copy that is what its original is has nothing to say")
stale, lost = a.link_state({"blk1": bar2})
ok(stale == [m1] and lost == [], "a copy whose original changed is stale")
stale, lost = a.link_state({})
ok(stale == [] and lost == [m1], "a copy whose block is not wired any more is lost (a plain copy never is)")
out = a.pull_links({"blk1": bar2})
ok(out["refreshed"] == ["Bar"] and not out["failed"] and out["lost"] == 0, f"pulling draws the copy again ({out})")
ok(near(a.proj_of(m1).bbox[2], 130) and near(a.body(B)["x"], 100), "the lines are the new ones, the bodies are where they were")
ok(not any(r.get("lost") for r in a.relations), "the relation on the handles of the outline is not lost: the handles follow the new box")
a.solve()
ok(near(a.body(B)["x"], 130) and a.conflicts() == [], f"and holding it moves the body to the new corner ({a.body(B)['x']:.4f})")
# a relation on a circle of the part is lost when the circle is not there any more (the hole became another size)
b3 = M.Assembly2D()
mp3 = b3.add_model("Plate", "part", pl, src="blkP")
P1 = b3.add_body(mp3, 0, 0)
P2 = b3.add_body(mp3, 250, 0)
big = [e for e in b3.proj_of(mp3).circles if near(e["r"], 14)][0]
b3.add_relation("concentric", [{"body": P1, "k": "circle", "c": list(big["c"]), "r": 14.0}, {"body": P2, "k": "circle", "c": list(big["c"]), "r": 14.0}])
out = b3.pull_links({"blkP": pl})
ok(out["refreshed"] == [] and out["lost"] == 0, "nothing is pulled when nothing changed")
pl2 = json.loads(json.dumps(pl).replace("14.0", "15.0").replace('"R14"', '"R15"').replace('"14"', '"15"'))
st, _l = b3.link_state({"blkP": pl2})
ok(st == [mp3] or pl2 == pl, "(a part with a hole of another size is another part)")
if pl2 != pl:
    out = b3.pull_links({"blkP": pl2})
    ok(out["refreshed"] == ["Plate"] and out["lost"] == 1 and b3.relations[0]["lost"] and b3.conflicts() == [], f"a relation on a circle that is not there any more is lost and holds nothing ({out})")
    ok("(lost)" in b3.label(b3.relations[0]) and b3.report()["lost"] == [b3.relations[0]["id"]], "and it says so in its name and in the report")

# ------------------------------------------------------------------------------------------------------------------------------ the 3D assembly the layout stands for
a = M.Assembly2D()
mb = a.add_model("Bar", "part", bar)
mp = a.add_model("Plate", "part", pl)
A = a.add_body(mb, 10, 20, 0)
B = a.add_body(mb, 150, 60, 30)
C = a.add_body(mp, -200, -50, -90)
asm = a.to_assembly()
ok(len(asm["components"]) == 3 and len(asm["parts"]) == 2, f"every body is a component, a part that is used twice is kept once ({len(asm['components'])} components, {len(asm['parts'])} parts)")
ok(all(c["fixed"] for c in asm["components"]) and not asm.get("mates"), "they are fixed where they are put, with no mates")
shape = dr_geom.shape_of("assembly", asm)
eye, up, _r = P.view_axes("Top")
pr3 = P.project_axes(shape, eye, up, "Top", hidden=False)
b3d = pr3.bbox()
w = a.bbox()
ok(all(near(x, y, 1e-3) for x, y in zip(b3d, w)), f"the Top view of the 3D assembly has the bounds of the 2D layout ({tuple(round(v, 3) for v in b3d)} and {tuple(round(v, 3) for v in w)})")
for view in ("Front", "Right"):
    a.view = view
    a.projs.clear()
    asm = a.to_assembly()
    e2, u2, _r2 = P.view_axes(view)
    pr3 = P.project_axes(dr_geom.shape_of("assembly", asm), e2, u2, view, hidden=False)
    ok(all(near(x, y, 1e-3) for x, y in zip(pr3.bbox(), a.bbox())), f"and so does the {view} view of an assembly made from the {view}")
a.view = "Top"
a.projs.clear()

print()
print("ALL OK" if not FAILS else f"{len(FAILS)} FAILED")
sys.exit(1 if FAILS else 0)
