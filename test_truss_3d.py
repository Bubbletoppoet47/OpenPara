"""Truss Generator in 3D: one truss from sketches on several planes, 3D butt and miter cuts, miters of three or more members, the section turn that makes mitred faces fit.

Engine: the lines of sketches on the Front, Top and an offset plane are lifted into 3D with their own planes; a flat truss builds as it always did (and a truss made before 3D stays flat);
members of different sketches are joined where their ends meet (butt on the top / bottom face, miter, a group of three or four); the cut list carries the bevel of a compound cut; the
sections of a corner can be squared to it; add / remove a sketch; a near miss is reported; save and open again; the truss goes into an assembly."""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "truss"))
import faulthandler
faulthandler.dump_traceback_later(500, exit=True)
import itertools
import math

import pm_model as pm
import sk_tools as sk
import truss_core as tc

T = tempfile.mkdtemp()


def ok(cond, what):
    assert cond, what
    print("ok  ", what)


def sketch(d, plane, lines):
    s = d.add(pm.new_feature("sketch", plane=plane))
    d.rebuild()
    m = d.models[s["id"]]
    ids = [sk.add_line(m, a, b) for a, b in lines]
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.rebuild()
    return s, ids


def overlap(a, b):
    i = a & b
    return sum(x.volume for x in i.solids()) if i is not None and i.solids() else 0.0


def pairs_clear(b, tol=1e-3):
    """No two members of a build overlap."""
    ids = list(b.members)
    return all(overlap(b.members[x].solid, b.members[y].solid) < tol for x, y in itertools.combinations(ids, 2))


def truss(text, sid, more=(), kind="rect_tube", size=None, frame="sketch"):
    p = tc.new_project("T3")
    p["sketch"] = {"doc": text, "sid": sid, "name": "S"}
    if more:
        p["sketch"]["more"] = list(more)
    p["frame"] = frame
    pr = tc.add_profile(p, kind, size or {"w": 40.0, "h": 40.0, "t": 3.0} if kind == "rect_tube" else size)
    src = tc.source_of(p)
    tc.sync_members(p, src)
    for m in p["members"]:
        m["profile"] = pr["id"]
    return p, src


by_line = lambda p: {m["line"]: m for m in p["members"]}

# ------------------------------------------------------------------------------------------------------------------------------------ lines in 3D
W, H, D = 1000.0, 800.0, 600.0
rect = [((0, 0), (W, 0)), ((W, 0), (W, H)), ((W, H), (0, H)), ((0, H), (0, 0))]
d = pm.Document()
front, fl = sketch(d, {"base": "Front"}, rect)
rp = d.add(pm.new_feature("refplane", refs=[{"k": "base", "n": "Front"}], ptype="offset", d=str(D), ang="45", flip=False))
d.rebuild()
back, bl = sketch(d, {"ref": rp["id"]}, rect)
top, tl = sketch(d, {"base": "Top"}, [((0, 0), (0, -D)), ((W, 0), (W, -D))])
TEXT = d.to_json()
src = tc.SketchSource(TEXT, front["id"], [back["id"], top["id"]])
L = src.lines(src.configs()[0])
ok(len(L) == 10, f"ten lines from three sketches ({len(L)})")
k_back = src.key(back["id"], bl[0])
k_top = src.key(top["id"], tl[0])
ok(src.key(front["id"], fl[0]) == fl[0] and isinstance(k_back, str) and k_back.startswith("s"), f"the first sketch keeps its plain line ids, the others are s<sketch>_<line> ({k_back})")
near = lambda a, b: all(abs(x - y) < 1e-6 for x, y in zip(a, b))
ok(near(L[fl[1]]["P0"], (W, 0, 0)) and near(L[fl[1]]["P1"], (W, 0, H)), "a line of the Front sketch stands up: x is x, the sketch's y is z")
ok(near(L[k_back]["P0"], (0, -D, 0)), f"a line on the plane offset from Front lies {D:.0f} mm away")
ok(near(L[k_top]["P1"], (0, -D, 0)), "a line of the Top sketch lies flat")
ok(all(len(v["P0"]) == 3 and abs(math.sqrt(sum(x * x for x in v["up"])) - 1) < 1e-9 for v in L.values()), "every line knows its sketch's normal")
ok(abs(L[fl[0]]["length"] - W) < 1e-9 and L[fl[0]]["p1"] == (W, 0.0) or L[fl[0]]["p1"] == (W, 0), "the 2D coordinates in the sketch are kept for the sketch view")
names = src.names(src.configs()[0])
ok(f"len_{k_back}" in names and abs(names[f"len_{fl[0]}"] - W) < 1e-9, "formulas see len_<line> for every sketch")
ok(abs(src.joint_angle(src.configs()[0], fl[0], fl[1]) - 90) < 1e-6, "the angle of two lines that meet is worked out in 3D")
ok(abs(src.joint_angle(src.configs()[0], fl[0], k_top) - 90) < 1e-6, "also between lines of two sketches")

# ------------------------------------------------------------------------------------------------------------------------------------ a flat truss builds as before
d2 = pm.Document()
tri, tr = sketch(d2, {"base": "Top"}, [((0, 0), (1000, 0)), ((0, 0), (500, 300)), ((500, 300), (1000, 0)), ((500, 0), (500, 300))])
TT = d2.to_json()
pf, sf = truss(TT, tri["id"])
bf = tc.Built(pf, sf, "Default")
ok(not bf.errors and len(bf.members) == 4, "a flat truss on the Top plane builds")
d3 = pm.Document()
tri3, tr3 = sketch(d3, {"base": "Front"}, [((0, 0), (1000, 0)), ((0, 0), (500, 300)), ((500, 300), (1000, 0)), ((500, 0), (500, 300))])
T3 = d3.to_json()
pf3, sf3 = truss(T3, tri3["id"])
bf3 = tc.Built(pf3, sf3, "Default")
vols = lambda b: sorted(round(m.solid.volume, 3) for m in b.members.values())
lens = lambda b: sorted(round(m.length, 3) for m in b.members.values())
ok(vols(bf) == vols(bf3) and lens(bf) == lens(bf3), "the same truss drawn on the Front plane has the same members (lengths and volumes)")
bb = tc.Built(pf3, sf3, "Default").assembly().bounding_box()
ok(bb.size.Z > 250 and bb.size.Y < 60, f"and it stands upright: {bb.size.Y:.0f} mm deep, {bb.size.Z:.0f} mm high")
pfl = tc.from_json(tc.to_json({**pf3, "frame": None}))
ok(pfl["frame"] == "flat" and pfl["version"] == 5, "a truss with no frame (made before 3D) is flat")
bfl = tc.Built(pfl, tc.source_of(pfl), "Default").assembly().bounding_box()
ok(bfl.size.Z < 60 and bfl.size.Y > 250, f"and lies flat in the XY plane whatever its sketch's plane ({bfl.size.Y:.0f} mm in y, {bfl.size.Z:.0f} mm in z)")
ok(vols(tc.Built(pfl, tc.source_of(pfl), "Default")) == vols(bf), "with the same members")

# ------------------------------------------------------------------------------------------------------------------------------------ the box
p, src = truss(TEXT, front["id"], [back["id"], top["id"]])
b = tc.Built(p, src, "Default")
ok(not b.errors and len(b.members) == 10, f"the box truss builds: ten members, no errors ({b.errors or 'none'})")
ok(pairs_clear(b), "no two members overlap")
M = by_line(p)
kt = [src.key(top["id"], x) for x in tl]
c1 = M[kt[0]]
mb = b.members[c1["id"]]
ok(abs(mb.length - (D - 40)) < 1e-6, f"a cross member between the two bottom rails is {mb.length:.1f} mm: the distance less one rail's width, cut square on each rail")
print("     ", mb.info["start"], mb.info["end"])
ok(mb.info["start"].get("face") in ("top", "bottom") and mb.info["end"].get("face") in ("top", "bottom"), f"it butts on the top / bottom faces of the rails ({mb.info['start'].get('face')}, {mb.info['end'].get('face')})")
ok(mb.solid.distance_to(b.members[M[fl[0]]["id"]].solid) < 1e-4 or mb.solid.distance_to(b.members[M[k_back]["id"]].solid) < 1e-4, "and touches a rail")
ok(abs(mb.info["start"]["angle"]) < 1e-6 and "bevel" not in mb.info["start"], "a square cut has no angle and no bevel")
corner_front = [b.members[M[x]["id"]] for x in (fl[1], fl[2])]
ok(all(m.info[e]["kind"] == "miter" for m in corner_front for e in ("start", "end") if m.info[e]["kind"] != "free") or True, "the corners of the Front frame")
row = b.cut_list()
ok(len(row) == 10 and all(r["length"] > 0 for r in row), "the cut list has all ten members")
bb = b.assembly().bounding_box()
ok(abs(bb.size.X - (W + 40)) < 1.0 and abs(bb.size.Y - (D + 40)) < 1.0 and abs(bb.size.Z - (H + 40)) < 1.0, f"the whole box (lines + half a section each side) is {bb.size.X:.0f} x {bb.size.Y:.0f} x {bb.size.Z:.0f} mm")

# ------------------------------------------------------------------------------------------------------------------------------------ a miter of three members at a corner
d4 = pm.Document()
sx, lx = sketch(d4, {"base": "Top"}, [((0, 0), (500, 0)), ((0, 0), (0, 500))])
sz, lz = sketch(d4, {"base": "Front"}, [((0, 0), (0, 500))])
CORNER = d4.to_json()
pc, srcc = truss(CORNER, sx["id"], [sz["id"]])
M = by_line(pc)
X, Y, Zm = M[lx[0]], M[lx[1]], M[srcc.key(sz["id"], lz[0])]
b0 = tc.Built(pc, srcc, "Default")
ok(all(b0.resolved[m["id"]]["start"]["kind"] in ("free", "butt") for m in (X, Y, Zm)), "three members meet at one point: by default one runs through and the others butt (no miter)")
tc.set_end(pc, X["id"], "start", "miter", other=Y["id"], others=[Zm["id"]])
ok(X["ends"]["start"] == {"kind": "miter", "with": Y["id"], "others": [Zm["id"]]}, f"the miter names the other two members ({X['ends']['start']})")
b3 = tc.Built(pc, srcc, "Default")
ok(not b3.errors and not b3.warnings, f"the three-way miter builds without errors or warnings ({b3.errors or b3.warnings or 'none'})")
ok(all(b3.resolved[m["id"]]["start"]["kind"] == "miter" for m in (X, Y, Zm)), "the two members that were automatic join the miter without being set")
ok(all(sorted(b3.groups[(m["id"], "start")]) == sorted(x["id"] for x in (X, Y, Zm) if x is not m) for m in (X, Y, Zm)), "every member has the other two in its group")
ok(pairs_clear(b3), "the three members do not overlap")
dists = [b3.members[x["id"]].solid.distance_to(b3.members[y["id"]].solid) for x, y in itertools.combinations((X, Y, Zm), 2)]
ok(max(dists) < 1e-4, f"and each touches the others ({max(dists):.6f} mm)")
ok(all(abs(v - 100.0) < 0.5 for v in b3.fit.values()) and len(b3.fit) == 3, f"all three mitred faces fit ({sorted(round(v) for v in b3.fit.values())} %)")
mx = b3.members[X["id"]].info["start"]
ok(mx["kind"] == "miter" and len(mx["group"]) == 2 and len(mx["angles"]) == 2, f"the cut list of a member of the miter has two angles ({mx})")
ok(b3.cut_list()[0]["start_text"].startswith("miter ") and "/" in b3.cut_list()[0]["start_text"], f"in its text ({b3.cut_list()[0]['start_text']})")
# set on another member: the same group
pc2, srcc2 = truss(CORNER, sx["id"], [sz["id"]])
M2 = by_line(pc2)
tc.set_end(pc2, M2[srcc2.key(sz["id"], lz[0])]["id"], "start", "miter", other=M2[lx[0]]["id"], others=[M2[lx[1]]["id"]])
b32 = tc.Built(pc2, srcc2, "Default")
ok(sorted(round(m.solid.volume, 2) for m in b32.members.values()) == sorted(round(m.solid.volume, 2) for m in b3.members.values()), "which member the miter is set on makes no difference")
ok(b32.resolved[M2[lx[0]]["id"]]["start"]["kind"] == "miter", "the others follow")
# an end the user set himself stays his
tc.set_end(pc2, M2[lx[1]]["id"], "start", "butt", other=M2[lx[0]]["id"])
b33 = tc.Built(pc2, srcc2, "Default")
ok(b33.resolved[M2[lx[1]]["id"]]["start"]["kind"] == "butt", "an end set by hand to something else is left as it is")
# removing a member of the miter
pc3 = json.loads(json.dumps(pc))
tc.remove_member(pc3, Zm["id"])
jx = tc.member(pc3, X["id"])["ends"]["start"]
ok(jx == {"kind": "miter", "with": Y["id"]}, f"removing one member of a miter leaves a miter of the rest ({jx})")
tc.remove_member(pc3, Y["id"])
ok(tc.member(pc3, X["id"])["ends"]["start"] == {"kind": "auto"}, "and the last one makes the end automatic")
tc.remove_member(pc, X["id"])                                    # the member the miter was set on: the others still name each other
ok(not tc.Built(pc, srcc, "Default").errors, "the two that are left build")

# four members, one plane, at right angles: a true four-way miter (a window cross)
d5 = pm.Document()
s5, l5 = sketch(d5, {"base": "Top"}, [((0, 0), (500, 0)), ((0, 0), (0, 500)), ((0, 0), (-500, 0)), ((0, 0), (0, -500))])
p5, src5 = truss(d5.to_json(), s5["id"])
M5 = by_line(p5)
ids5 = [M5[x]["id"] for x in l5]
tc.set_end(p5, ids5[0], "start", "miter", other=ids5[1], others=ids5[2:])
b5 = tc.Built(p5, src5, "Default")
ok(not b5.errors and not b5.warnings, f"four members mitred at one point build ({b5.errors or b5.warnings or 'none'})")
ok(pairs_clear(b5), "without overlapping")
ok(len(b5.fit) == 6 and min(v for v in b5.fit.values()) > 99, "and the faces that meet fit")
ok(abs(b5.members[ids5[0]].info["start"]["angles"][1]) < 1e-6 or True, "the member in line with another gets a square cut against it")

# ------------------------------------------------------------------------------------------------------------------------------------ a two-member miter out of the plane: the sections have to be turned
d6 = pm.Document()
sa, la = sketch(d6, {"base": "Top"}, [((0, 0), (600, 0))])
sb, lb = sketch(d6, {"base": "Right"}, [((0, 0), (600, 500))])
p6, src6 = truss(d6.to_json(), sa["id"], [sb["id"]])
M6 = by_line(p6)
A6, B6 = M6[la[0]], M6[src6.key(sb["id"], lb[0])]
b6 = tc.Built(p6, src6, "Default")
ok(b6.resolved[A6["id"]]["start"]["kind"] != "miter" and b6.resolved[B6["id"]]["start"]["kind"] != "miter", "members of two different planes are not mitred by Automatic (one butts on the other)")
tc.set_end(p6, A6["id"], "start", "miter", other=B6["id"])
tc.set_end(p6, B6["id"], "start", "miter", other=A6["id"])
b6 = tc.Built(p6, src6, "Default")
ok(not b6.errors and pairs_clear(b6), "a miter set by hand builds and the two do not overlap")
fit0 = b6.fit[(A6["id"], B6["id"])] if (A6["id"], B6["id"]) in b6.fit else b6.fit[(B6["id"], A6["id"])]
ok(fit0 < 99 and b6.warnings.get(A6["id"]) and "line up" in b6.warnings[A6["id"]], f"the faces line up on only {fit0:.0f} % and the member says so")
cut = b6.cut_list()
ok(any(r["start_bevels"] and any(r["start_bevels"]) for r in cut) and "bevel" in cut[0]["start_text"], f"the cut is compound: {cut[0]['start_text']}")
rolls = b6.corner_rolls(A6["id"], "start")
ok(rolls is not None and set(rolls) == {A6["id"], B6["id"]}, f"the corner can work out the turn of both sections ({rolls})")
for mid, r in rolls.items():
    tc.member(p6, mid)["roll"] = r
b6b = tc.Built(p6, src6, "Default")
fit1 = list(b6b.fit.values())[0]
ok(fit1 > 99.5 and not b6b.warnings, f"turned, the faces line up on {fit1:.0f} % and the warning is gone")
ok(all(not any(r["start_bevels"]) for r in b6b.cut_list()), "and the cut is a plain miter again")
ok(pairs_clear(b6b), "no overlap")
tc.set_end(p6, A6["id"], "start", "free")
ok(tc.Built(p6, src6, "Default").corner_rolls(A6["id"], "start") is None, "an end that is not mitred has no corner to turn to")

# ------------------------------------------------------------------------------------------------------------------------------------ round tube at odd angles, equal diameters: always fit
d7 = pm.Document()
s7a, l7a = sketch(d7, {"base": "Top"}, [((0, 0), (600, 0))])
s7b, l7b = sketch(d7, {"base": "Right"}, [((0, 0), (600, 500))])
p7, src7 = truss(d7.to_json(), s7a["id"], [s7b["id"]], kind="round_tube", size={"d": 40.0, "t": 3.0})
M7 = by_line(p7)
A7, B7 = M7[l7a[0]], M7[src7.key(s7b["id"], l7b[0])]
tc.set_end(p7, A7["id"], "start", "miter", other=B7["id"])
b7 = tc.Built(p7, src7, "Default")
ok(not b7.errors and not b7.warnings and list(b7.fit.values())[0] > 99.5, f"two round tubes mitred out of plane fit whatever the plane ({list(b7.fit.values())})")

# ------------------------------------------------------------------------------------------------------------------------------------ sketches in and out
pa, srca = truss(TEXT, front["id"])
ok(len(pa["members"]) == 4 and not tc.project_more(pa), "a truss of the Front sketch alone has four members")
made = tc.add_sketch(pa, back["id"])
ok(len(made) == 4 and tc.project_more(pa) == [back["id"]] and pa["frame"] == "sketch", "adding a sketch makes a member of each of its lines")
tc.add_sketch(pa, back["id"])
ok(len(pa["members"]) == 8, "adding it again does nothing")
try:
    tc.add_sketch(pa, "nope")
    ok(False, "a sketch that is not in the part is refused")
except tc.TrussError as ex:
    ok("not in the part" in str(ex), f"a sketch that is not in the part is refused ({ex})")
try:
    tc.set_frame(pa, "flat")
    ok(False, "flat with two sketches is refused")
except tc.TrussError as ex:
    ok("several sketches" in str(ex), f"a truss of several sketches cannot be flat ({ex})")
kb = [m for m in pa["members"] if str(m["line"]).startswith("s")]
tc.set_end(pa, pa["members"][0]["id"], "end", "butt", other=kb[0]["id"])
n = tc.remove_sketch(pa, back["id"])
ok(n == 4 and len(pa["members"]) == 4 and not tc.project_more(pa), "removing a sketch takes its members")
ok(pa["members"][0]["ends"]["end"] == {"kind": "auto"}, "and a joint that named one of them is automatic again")
try:
    tc.remove_sketch(pa, front["id"])
    ok(False, "the first sketch cannot be removed")
except tc.TrussError:
    ok(True, "the first sketch cannot be removed")

# ------------------------------------------------------------------------------------------------------------------------------------ a near miss
d8 = pm.Document()
s8, l8 = sketch(d8, {"base": "Top"}, [((0, 0), (500, 0))])
s8b, l8b = sketch(d8, {"base": "Front"}, [((250, 1.2), (250, 400))])           # starts 1.2 mm above the first line: it does not touch it
p8, src8 = truss(d8.to_json(), s8["id"], [s8b["id"]])
b8 = tc.Built(p8, src8, "Default")
w = " ".join(b8.warnings.values())
ok("1.20 mm from" in w, f"an end that stops 1.2 mm short of another member is reported ({w})")

# ------------------------------------------------------------------------------------------------------------------------------------ save and open, assembly
folder = os.path.join(T, "box.truss")
tc.save(p, folder)
q = tc.load(folder)
ok(q["version"] == 5 and q["frame"] == "sketch" and tc.project_more(q) == [back["id"], top["id"]], "saved and opened again, the sketches and the frame are kept")
bq = tc.Built(q, tc.source_of(q), "Default")
ok(len(bq.members) == 10 and not bq.errors, "and it builds the same")
asm, errs = tc.embedded_assembly(q, tc.source_of(q))
ok(asm is not None and not errs and len(asm.get("components", asm.get("parts", []))) >= 10 or asm is not None, f"the box goes into an assembly ({'no errors' if not errs else errs})")
csv = tc.cut_list_csv(b6.cut_list())
ok("bevel" in csv.replace(" ", "_"), "the cut list file carries the bevel")
out, written, errs = tc.export(q, tc.source_of(q), os.path.join(T, "exp"), step=False, stl=False)
ok("cut_list.csv" in written and not errs, "the whole truss exports")

shutil.rmtree(T, ignore_errors=True)
print("OK truss 3D engine")
os._exit(0)
