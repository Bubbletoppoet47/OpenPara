"""Mates follow a member that is another shape in another size (MATE-1, naming.py, asm_model.py, assembly.py).

A sub-assembly such as the Fencing Generator's panel keeps ONE stored shape for each size of each of its members (the Truss Generator makes the member's feature F1 for one size and F2
for the next; only the one of the size that is on is in the shape).  So the face "C2/F1/face/2" of the right post in one size is "C2/F2/face/2" in the other, and the post is somewhere else
in the other size too.  A mate made in one size pointed at names that the other size does not have, and the place it was seen at was not where the post is now: it said "the edge it refers
to no longer exists" and the plug mated to the post stayed where it was, in the air (Large_Livestock_Combo.opara: Default 1289 mm, Small 762 mm).

What this test makes (no part files, the shapes are made here, named the way the truss member names its faces):
  a left post that never moves (member C1) and a right post (member C2) that is 1000 mm from it in size "Default" (feature F1) and 600 mm in size "Small" (feature F2);
  a plug on top of the right post, held by a Coincident mate (its bottom on the post's top face) and a Concentric mate (its bottom circle on the post's top circle), both made in "Default".
It checks
  1  made in Default: the plug sits on the right post, 1000 mm out; every name is of feature F1
  2  switched to Small: both mates find their face and edge (under F2), the plug follows to 600 mm, and the references have learned the F2 names (first name kept)
  3  back to Default, to Small, to Default: by name every time (no name is added twice), the plug goes 1000, 600, 1000
  4  the control: the same switch with the translation switched off is what used to happen (both mates lost, the plug left at 1000)
  5  a size in which the post is another kind of thing (a square post, feature F3): the mates say so in words and nothing is guessed
  6  a member that has two features keeps the names it has (nothing is turned)
  7  the Assembly window: the status line and the stoplight say which mate cannot find what, and in which configuration, and are quiet again when it is found
"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from build123d import Compound, Location, Solid

import asm_model as am
import naming as nmg


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    assert cond, msg


H, R = 500.0, 20.0                          # a post: 500 mm tall, 40 mm round
SIZES = {"Default": (1, 1000.0), "Small": (2, 600.0)}          # the feature that made the member in this size, and where the right post stands


def named(solid, fid, first=()):
    """`solid` with its faces named F<fid>/face/<index>, the way the truss member names the faces of one stored shape.  `first`: tests that put the faces they pick at index 0, 1 ... (the
    order of the faces of a shape is whatever its maker gives; a square post given the indices of the round one is a member that changed its shape between sizes)."""
    faces = list(solid.faces())
    order = [next(f for f in faces if t(f)) for t in first]
    faces = order + [f for f in faces if f not in order]
    return nmg.attach(solid, nmg.Names({f: (f"F{fid}/face/{i}",) for i, f in enumerate(faces)}))


def member(cid, x, fid, round_post=True):
    if round_post:
        src = named(Solid.make_cylinder(R, H), fid)
    else:                                   # the same indices for the top (1) and for a side (0), as the round post has them: the edge "0+1" is a straight edge here
        src = named(Solid.make_box(2 * R, 2 * R, H), fid, first=[lambda f: f.geom_type.name == "PLANE" and f.normal_at().X > 0.9, lambda f: f.geom_type.name == "PLANE" and f.normal_at().Z > 0.9])
    dst = src.moved(Location((x, 0, 0)))
    return nmg.moved(src, dst, cid)


def panel(size, shape=None):
    """The panel as a sub-assembly gives its solid in `size`: member C1 and member C2, the names of each with the member's prefix in front."""
    fid, x2 = SIZES[size]
    if shape == "square":
        fid = 3
    parts = [member("C1", 0.0, fid, shape != "square"), member("C2", x2, fid, shape != "square")]
    return nmg.union(parts, Compound(parts))


def plug():
    return named(Solid.make_cylinder(R, 30.0), 1)


STATE = {"size": "Default", "shape": None}


def solid_of(c):
    return plug() if c["path"] == "plug" else panel(STATE["size"], STATE["shape"])


def pick(solid, kind, test):
    return next(e for e in (solid.faces() if kind == "face" else solid.edges()) if test(e))


def make_assembly():
    """The assembly of the panel and the plug, with both mates made in size Default."""
    STATE.update(size="Default", shape=None)
    A = am.Assembly()
    A.solid_fn = solid_of
    A.part_cfg_fn = None
    post = A.add_component("panel", name="Panel<1>", fixed=True)
    plg = A.add_component("plug", name="Plug<1>", pos=(900.0, 60.0, 700.0), fixed=False)
    ps, gs = solid_of(post), solid_of(plg)
    # the right post is the part of the panel that stands at x = 1000: its top is the face looking up with its centre at x = 1000, its circle is that face's edge
    top = pick(ps, "face", lambda f: f.geom_type.name == "PLANE" and abs(f.center().X - 1000.0) < 1 and f.normal_at().Z > 0.9)
    bot = pick(gs, "face", lambda f: f.geom_type.name == "PLANE" and f.normal_at().Z < -0.9)
    ptop = pick(ps, "edge", lambda e: e.geom_type.name == "CIRCLE" and abs(e.position_at(0.5).X - 1000.0) < R + 1 and abs(e.position_at(0.5).Z - H) < 1)
    pbot = pick(gs, "edge", lambda e: e.geom_type.name == "CIRCLE" and abs(e.position_at(0.5).Z) < 1)
    m1 = A.add_mate("coincident", [{"c": plg["id"], "k": "face", "r": am.face_ref(bot, gs)}, {"c": post["id"], "k": "face", "r": am.face_ref(top, ps)}])
    m2 = A.add_mate("concentric", [{"c": plg["id"], "k": "edge", "r": am.edge_ref(pbot, gs)}, {"c": post["id"], "k": "edge", "r": am.edge_ref(ptop, ps)}])
    for m in (m1, m2):
        A.prepare(m)
    assert A.solve(), A.status
    return A, post, plg


def switch(A, size, shape=None):
    """What a configuration change does: the shapes are the ones of the other size, then every mate looks its things up again and the assembly is solved."""
    STATE.update(size=size, shape=shape)
    A._cache.clear()
    rep = A.follow_refs(True)
    try:
        A.solve()
    except am.MateError:
        pass
    return rep


def post_names(A):
    return [r["r"].get("name") for m in A.mates for r in m["refs"] if r["c"] == "C1"]


# ===================================================================================== 1. made in Default
A, post, plg = make_assembly()
check(abs(plg["pos"][0] - 1000.0) < 1e-3 and abs(plg["pos"][2] - H) < 1e-3, f"the plug sits on the right post: {np.round(plg['pos'], 3)}")
check(all(v == "ok" for v in A.status.values()), f"both mates hold: {A.status}")
names0 = [r["r"]["name"] for m in A.mates for r in m["refs"] if r["c"] == post["id"]]
check(names0 and all(n.startswith("C2/F1/") or "+C2/F1/" in n for ns in names0 for n in ns), f"every name of what the mates point at on the post is of feature F1: {names0}")

# ===================================================================================== 2. switched to Small
rep = switch(A, "Small")
check(rep["mates"] == 2 and rep["followed"] == 2 and not rep["lost"] and not rep["ambiguous"] and not rep["problems"], f"both mates find what they point at in Small: {rep['mates']} {rep['followed']} {rep['lost']}")
check(abs(plg["pos"][0] - 600.0) < 1e-3 and abs(plg["pos"][2] - H) < 1e-3 and all(v == "ok" for v in A.status.values()), f"the plug follows the post to {np.round(plg['pos'], 3)}; {A.status}")
learned = [r["r"]["name"] for m in A.mates for r in m["refs"] if r["c"] == post["id"]]
check(all(len(ns) == 2 and ns[0] == o[0] and ns[1].replace("F2", "F1") == o[0] for ns, o in zip(learned, names0)), f"the references kept their first name and learned the F2 one: {learned}")

# ===================================================================================== 3. back and forth
for size, x in (("Default", 1000.0), ("Small", 600.0), ("Default", 1000.0), ("Small", 600.0)):
    rep = switch(A, size)
    check(not rep["problems"] and abs(plg["pos"][0] - x) < 1e-3 and all(v == "ok" for v in A.status.values()), f"{size}: the plug is at x = {plg['pos'][0]:.3f}")
after = [r["r"]["name"] for m in A.mates for r in m["refs"] if r["c"] == post["id"]]
check(after == learned, "no name was added twice in four more switches")
check(switch(A, "Default")["changed"] >= 0 and all(r["r"].get("v") == 1 for m in A.mates for r in m["refs"]), "the references are still names-first references (v 1)")

# ===================================================================================== 4. the control: without the translation it is what the file did
A2, post2, plg2 = make_assembly()
real = nmg.own_feature_names
nmg.own_feature_names = lambda names, shape: None
try:
    rep = switch(A2, "Small")
finally:
    nmg.own_feature_names = real
check(rep["followed"] == 0 and len(rep["lost"]) == 2, f"control (translation off): both mates are lost in Small, as in the file: {rep['lost']}")
check(abs(plg2["pos"][0] - 1000.0) < 1e-3, f"control: the plug is left 400 mm from the post, at x = {plg2['pos'][0]:.1f}")
check(all(v.startswith("error") for v in A2.status.values()), f"control: the mates say error: {list(A2.status.values())[0][:90]}")

# ===================================================================================== 5. a size where the post is another kind of thing
A3, post3, plg3 = make_assembly()
before = [dict(r["r"]) for m in A3.mates for r in m["refs"]]              # [plug face, post face, plug edge, post edge]
rep = switch(A3, "Small", shape="square")
why = {p["kind"]: p["why"] for p in rep["problems"]}
check(set(why) == {"edge"}, f"a square post (feature F3): its top is still a flat face that looks up, so that mate follows; the round edge is the one that is not found ({list(why)})")
check("is not the same in this size" in why["edge"] and "line" in why["edge"] and "circle" in why["edge"], f"...and it says so in words: {why['edge']}")
check(rep["followed"] == 1 and rep["mates"] == 2, f"...so one mate of two is followed ({rep['followed']} of {rep['mates']})")
after = [dict(r["r"]) for m in A3.mates for r in m["refs"]]
check(after[3] == before[3], "the reference that was not found is left as it was (nothing guessed, nothing rewritten)")
rep = switch(A3, "Default")
check(not rep["problems"] and abs(plg3["pos"][0] - 1000.0) < 1e-3, "and back in Default every mate is found again, the plug is back on the post")

# ===================================================================================== 6. only a member that has ONE feature is turned
P = panel("Default")
check(nmg.own_feature_names(["C2/F1/face/1"], P) is None, "the names of a feature that is in the member are not turned")
check(nmg.own_feature_names(["C2/F2/face/1"], P) == ["C2/F1/face/1"], "a name of another feature is turned to the member's own (C2/F2 -> C2/F1)")
joined = nmg.own_feature_names(["C2/F2/face/0+C2/F2/face/1", "C1/F2/face/0"], P)
check(joined == ["C2/F1/face/0+C2/F1/face/1", "C1/F1/face/0"], f"an edge name (A+B) is turned part by part, each member by its own prefix: {joined}")
check(nmg.own_feature_names(["F1/face/0+F1/face/3"], P) is None, "a name of a member that is not in the shape is left alone")
check(nmg.own_feature_names(["F9/copy2/F3/cap1"], P) is None, "a name with a feature inside it (a pattern copy) is left alone")
nm = nmg.names_of(P)
two = nmg.Names(dict(nm.m))
f2 = next(f for f, ns in nm.m.items() if ns[0].startswith("C2/"))
two.m[f2] = tuple(nm.m[f2]) + ("C2/F7/face/9",)
nmg.attach(P, two)
check(nmg.own_feature_names(["C2/F2/face/1"], P) is None, "a member that has two features (F1 and F7) keeps the names it has: nothing is turned")
check(nmg.own_feature_names(["C1/F2/face/1"], P) == ["C1/F1/face/1"], "...and the other member, which has one, is still turned")
check(nmg.own_feature_names(["C2/F2/side/ln6", "C2/F2/cap1", "C2/F2/round/F1/face/0"], P) is None, "only the names of a stored body (F<n>/face/<i>) are turned: not a side of a sketch, an end or a blend")
nm = nmg.names_of(P)
mixed = nmg.Names(dict(nm.m))
f1 = next(f for f, ns in nm.m.items() if ns[0].startswith("C1/"))
mixed.m[f1] = tuple(nm.m[f1]) + ("C1/F5/cap1",)
nmg.attach(P, mixed)
check(nmg.own_feature_names(["C1/F2/face/1"], P) is None, "a member that also has a feature of another kind (an end made by a sketch, F5) is not one stored shape: nothing is turned")

# ===================================================================================== 7. the window: the status line and the stoplight
from PyQt6.QtWidgets import QApplication, QMessageBox
import gpd_app
import naming_cases as nc
app = QApplication.instance() or QApplication([])
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
tmp = tempfile.mkdtemp(prefix="opara_ms_")
pa, pb = os.path.join(tmp, "partA.gpd"), os.path.join(tmp, "partB.gpd")
open(pa, "w", encoding="utf-8").write(nc.build("plate").to_json())
open(pb, "w", encoding="utf-8").write(nc.block().to_json())
sh = gpd_app.AppShell([pa])
w = sh.new_assembly()
w.insert_files([pa, pb])
STATE.update(size="Default", shape=None)
cpost, cplug = w.asm.components[:2]
cpost["fixed"], cplug["fixed"] = True, False
cpost["path"], cplug["path"] = "panel", "plug"
cpost["name"], cplug["name"] = "Panel<1>", "Plug<1>"
w.asm.solid_fn = solid_of
ps, gs = solid_of(cpost), solid_of(cplug)
ptop = pick(ps, "edge", lambda e: e.geom_type.name == "CIRCLE" and abs(e.position_at(0.5).X - 1000.0) < R + 1 and abs(e.position_at(0.5).Z - H) < 1)
pbot = pick(gs, "edge", lambda e: e.geom_type.name == "CIRCLE" and abs(e.position_at(0.5).Z) < 1)
w.asm.mates.clear()
cplug["pos"] = [900.0, 60.0, 700.0]
m = w.asm.add_mate("concentric", [{"c": cplug["id"], "k": "edge", "r": am.edge_ref(pbot, gs)}, {"c": cpost["id"], "k": "edge", "r": am.edge_ref(ptop, ps)}])
w.asm.prepare(m)
w.solve_all()
check(not w.mate_lost and w.block_light()[0] != "failed", f"all found: no message, the light is {w.block_light()[0]}")
STATE.update(size="Small", shape="square")
w.config_changed()
check(len(w.mate_lost) == 1 and "cannot find its edge in Panel<1>" in w.mate_lost[0], f"the window names the mate, what it cannot find and the component: {w.mate_lost}")
st, tip = w.block_light()
check(st == "failed" and tip.startswith("A mate is not holding") and "Concentric" in tip, f"the stoplight is red and says so: {tip[:130]}")
check("A mate is not holding" in w.statusBar().currentMessage(), "the status line says it too")
STATE.update(size="Small", shape=None)
w.config_changed()
check(not w.mate_lost and w.block_light()[0] != "failed", f"a size where it is found: quiet again ({w.block_light()[0]})")
check(abs(cplug["pos"][0] - 600.0) < 1e-3, f"and the plug is on the post, at x = {cplug['pos'][0]:.2f}")
print("OK mate sizes")
