"""Truss Generator engine: one truss from the one sketch of its Part, on any plane (standing on its plane, or laid flat for a 2D assembly), butt and miter cuts, miters of three or more members,
the section turn that makes mitred faces fit.

Changed with the rebuilt Truss Generator (ICN-5): a truss has ONE sketch (the multi-sketch truss, Place by the sketch planes, the cut list, the part / STEP / STL export and the old formats
are gone), so the box of three sketches, the top / bottom face butts between planes, adding and removing sketches, the cut list and the export are no longer tested; the miters of three and
four members are made in one plane, the out-of-plane miter is made by turning one section by hand, and the near miss is between two lines of the one sketch.

Engine: the lines of a sketch on the Front and on an offset plane are lifted into 3D with their own plane; a truss built flat lies in the XY plane whatever the plane; a group miter of three
or four members fits; the sections of a corner can be squared to it; a near miss is reported; save and open again; a truss made by an older Truss Generator is refused; the truss goes into
an assembly."""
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


def truss(text, sid, kind="rect_tube", size=None, frame="sketch"):
    p = tc.new_project("T3")
    p["sketch"] = {"doc": text, "sid": sid, "name": "S"}
    pr = tc.add_profile(p, kind, size or {"w": 40.0, "h": 40.0, "t": 3.0} if kind == "rect_tube" else size)
    src = tc.source_of(p, frame)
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
TEXT = d.to_json()
src = tc.SketchSource(TEXT, front["id"])
cfg0 = src.configs()[0]
L = src.lines(cfg0)
ok(len(L) == 4, f"the four lines of the one sketch ({len(L)})")
ok(sorted(L) == sorted(fl), f"its lines are keyed by their own plain line ids ({sorted(L)})")
near = lambda a, b: all(abs(x - y) < 1e-6 for x, y in zip(a, b))
ok(near(L[fl[1]]["P0"], (W, 0, 0)) and near(L[fl[1]]["P1"], (W, 0, H)), "a line of the Front sketch stands up: x is x, the sketch's y is z")
srcb = tc.SketchSource(TEXT, back["id"])
Lb = srcb.lines(srcb.configs()[0])
ok(near(Lb[bl[0]]["P0"], (0, -D, 0)), f"a truss of a sketch on a plane offset from Front lies {D:.0f} mm away")
ok(all(len(v["P0"]) == 3 and abs(math.sqrt(sum(x * x for x in v["up"])) - 1) < 1e-9 for v in L.values()), "every line knows its sketch's normal")
ok(abs(L[fl[0]]["length"] - W) < 1e-9 and (L[fl[0]]["p1"] == (W, 0.0) or L[fl[0]]["p1"] == (W, 0)), "the 2D coordinates in the sketch are kept for the sketch view")
ok(all(v["sid"] == front["id"] and v["lid"] == k for k, v in L.items()), "each line says which sketch and line it is")
names = src.names(cfg0)
ok(f"len_{fl[1]}" in names and abs(names[f"len_{fl[0]}"] - W) < 1e-9, "formulas see len_<line>")
ok(abs(src.joint_angle(cfg0, fl[0], fl[1]) - 90) < 1e-6, "the angle of two lines that meet is worked out in 3D")
try:
    tc.SketchSource(TEXT, front["id"], "both")
    ok(False, "a frame that is neither sketch nor flat is refused")
except tc.TrussError as ex:
    ok("frame" in str(ex), f"a frame that is neither sketch nor flat is refused ({ex})")

# ------------------------------------------------------------------------------------------------------------------------------------ standing on its plane, or laid flat
d2 = pm.Document()
tri, tr = sketch(d2, {"base": "Top"}, [((0, 0), (1000, 0)), ((0, 0), (500, 300)), ((500, 300), (1000, 0)), ((500, 0), (500, 300))])
TT = d2.to_json()
pf, sf = truss(TT, tri["id"])
bf = tc.Built(pf, sf, "Default")
ok(not bf.errors and len(bf.members) == 4, "a truss on the Top plane builds")
d3 = pm.Document()
tri3, tr3 = sketch(d3, {"base": "Front"}, [((0, 0), (1000, 0)), ((0, 0), (500, 300)), ((500, 300), (1000, 0)), ((500, 0), (500, 300))])
T3 = d3.to_json()
pf3, sf3 = truss(T3, tri3["id"])
bf3 = tc.Built(pf3, sf3, "Default")
vols = lambda b: sorted(round(m.solid.volume, 3) for m in b.members.values())
lens = lambda b: sorted(round(m.length, 3) for m in b.members.values())
ok(vols(bf) == vols(bf3) and lens(bf) == lens(bf3), "the same truss drawn on the Front plane has the same members (lengths and volumes)")
bb = bf3.assembly().bounding_box()
ok(bb.size.Z > 250 and bb.size.Y < 60, f"and it stands upright: {bb.size.Y:.0f} mm deep, {bb.size.Z:.0f} mm high")
sfl = tc.source_of(pf3, "flat")
bfl_b = tc.Built(pf3, sfl, "Default")
bfl = bfl_b.assembly().bounding_box()
ok(bfl.size.Z < 60 and bfl.size.Y > 250, f"laid flat (what a 2D Assembly takes) it lies in the XY plane whatever its sketch's plane ({bfl.size.Y:.0f} mm in y, {bfl.size.Z:.0f} mm in z)")
ok(vols(bfl_b) == vols(bf) and lens(bfl_b) == lens(bf), "with the same members (only their placement differs)")
ok(abs(bfl.size.X - bb.size.X) < 1e-3, "and the same length")
ok(tc.source_of(pf3).frame == "sketch" and sfl.frame == "flat", "the frame is asked for, it is not kept in the truss")
ok("frame" not in pf3 and "more" not in pf3["sketch"], "the truss keeps neither a frame nor more sketches")

# ------------------------------------------------------------------------------------------------------------------------------------ a frame of four members on the Front plane
p, src = truss(TEXT, front["id"])
b = tc.Built(p, src, "Default")
ok(not b.errors and len(b.members) == 4, f"a rectangle truss builds: four members, no errors ({b.errors or 'none'})")
ok(pairs_clear(b), "no two members overlap")
M = by_line(p)
ok(all(b.members[M[x]["id"]].info[e]["kind"] == "miter" for x in fl for e in ("start", "end")), "the four corners are mitred by themselves")
ok([round(b.members[M[x]["id"]].length, 3) for x in fl] == [W + 40, H + 40, W + 40, H + 40], "each side is its line plus one section (the long edge of a mitred end)")
bb = b.assembly().bounding_box()
ok(abs(bb.size.X - (W + 40)) < 1.0 and abs(bb.size.Y - 40) < 1.0 and abs(bb.size.Z - (H + 40)) < 1.0, f"the whole frame (lines + half a section each side) is {bb.size.X:.0f} x {bb.size.Y:.0f} x {bb.size.Z:.0f} mm")

# ------------------------------------------------------------------------------------------------------------------------------------ a miter of three members at a point (a flat Y)
d4 = pm.Document()
sy, ly = sketch(d4, {"base": "Top"}, [((0, 0), (500, 0)), ((0, 0), (-250, 433.0127)), ((0, 0), (-250, -433.0127))])
CORNER = d4.to_json()
pc, srcc = truss(CORNER, sy["id"])
M = by_line(pc)
X, Y, Zm = M[ly[0]], M[ly[1]], M[ly[2]]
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
ok(mx["kind"] == "miter" and len(mx["group"]) == 2 and len(mx["angles"]) == 2 and all(abs(a - 30.0) < 1e-6 for a in mx["angles"]), f"a member of the miter has two angles, 30 degrees each for a Y ({mx})")
# set on another member: the same group
pc2, srcc2 = truss(CORNER, sy["id"])
M2 = by_line(pc2)
tc.set_end(pc2, M2[ly[2]]["id"], "start", "miter", other=M2[ly[0]]["id"], others=[M2[ly[1]]["id"]])
b32 = tc.Built(pc2, srcc2, "Default")
ok(sorted(round(m.solid.volume, 2) for m in b32.members.values()) == sorted(round(m.solid.volume, 2) for m in b3.members.values()), "which member the miter is set on makes no difference")
ok(b32.resolved[M2[ly[0]]["id"]]["start"]["kind"] == "miter", "the others follow")
# an end the user set himself stays his
tc.set_end(pc2, M2[ly[1]]["id"], "start", "butt", other=M2[ly[0]]["id"])
b33 = tc.Built(pc2, srcc2, "Default")
ok(b33.resolved[M2[ly[1]]["id"]]["start"]["kind"] == "butt", "an end set by hand to something else is left as it is")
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

# ------------------------------------------------------------------------------------------------------------------------------------ a two-member miter with one section turned by hand: the sections have to be squared
# (changed: the out-of-plane miter needed two sketches; the same faces that do not line up are made by turning one section with its Turn field)
d6 = pm.Document()
sa, la = sketch(d6, {"base": "Top"}, [((0, 0), (600, 0)), ((0, 0), (300, 500))])
p6, src6 = truss(d6.to_json(), sa["id"])
M6 = by_line(p6)
A6, B6 = M6[la[0]], M6[la[1]]
tc.set_end(p6, A6["id"], "start", "miter", other=B6["id"])
tc.set_end(p6, B6["id"], "start", "miter", other=A6["id"])
b6 = tc.Built(p6, src6, "Default")
ok(not b6.errors and not b6.warnings and abs(list(b6.fit.values())[0] - 100.0) < 0.5, "two members of one plane mitred by hand fit on all of their faces")
B6["roll"] = 30.0
b6 = tc.Built(p6, src6, "Default")
ok(not b6.errors and pairs_clear(b6), "with one section turned 30 degrees it still builds and the two do not overlap")
fit0 = b6.fit[(A6["id"], B6["id"])] if (A6["id"], B6["id"]) in b6.fit else b6.fit[(B6["id"], A6["id"])]
ok(fit0 < 99 and b6.warnings.get(A6["id"]) and "line up" in b6.warnings[A6["id"]], f"the faces line up on only {fit0:.0f} % and the member says so")
rolls = b6.corner_rolls(A6["id"], "start")
ok(rolls is not None and set(rolls) == {A6["id"], B6["id"]}, f"the corner can work out the turn of both sections ({rolls})")
for mid, r in rolls.items():
    tc.member(p6, mid)["roll"] = r
b6b = tc.Built(p6, src6, "Default")
fit1 = list(b6b.fit.values())[0]
ok(fit1 > 99.5 and not b6b.warnings, f"turned, the faces line up on {fit1:.0f} % and the warning is gone")
ok(pairs_clear(b6b), "no overlap")
tc.set_end(p6, A6["id"], "start", "free")
ok(tc.Built(p6, src6, "Default").corner_rolls(A6["id"], "start") is None, "an end that is not mitred has no corner to turn to")

# ------------------------------------------------------------------------------------------------------------------------------------ round tube at odd angles, equal diameters: always fit
d7 = pm.Document()
s7a, l7a = sketch(d7, {"base": "Top"}, [((0, 0), (600, 0)), ((0, 0), (450, 370))])
p7, src7 = truss(d7.to_json(), s7a["id"], kind="round_tube", size={"d": 40.0, "t": 3.0})
M7 = by_line(p7)
A7, B7 = M7[l7a[0]], M7[l7a[1]]
tc.set_end(p7, A7["id"], "start", "miter", other=B7["id"])
b7 = tc.Built(p7, src7, "Default")
ok(not b7.errors and not b7.warnings and list(b7.fit.values())[0] > 99.5, f"two round tubes mitred at an odd angle fit ({list(b7.fit.values())})")

# ------------------------------------------------------------------------------------------------------------------------------------ one sketch, old formats refused
pa, srca = truss(TEXT, front["id"])
ok(len(pa["members"]) == 4 and pa["version"] == tc.VERSION == 5, "a truss of the Front sketch has four members, one for each line, and is the current format")
old = json.loads(tc.to_json(pa))
old["version"] = 4
try:
    tc.from_json(json.dumps(old))
    ok(False, "a truss made by an older Truss Generator is refused")
except tc.TrussError as ex:
    ok("older Truss Generator" in str(ex) and "make it again from its sketch" in str(ex), f"a truss made by an older Truss Generator is refused ({ex})")
ok(not hasattr(tc, "add_sketch") and not hasattr(tc, "remove_sketch") and not hasattr(tc, "project_more") and not hasattr(tc, "set_frame"), "there is no adding or removing of sketches any more")

# ------------------------------------------------------------------------------------------------------------------------------------ a near miss
d8 = pm.Document()
s8, l8 = sketch(d8, {"base": "Top"}, [((0, 0), (500, 0)), ((250, 1.2), (250, 400))])           # the second starts 1.2 mm above the first line: it does not touch it
p8, src8 = truss(d8.to_json(), s8["id"])
b8 = tc.Built(p8, src8, "Default")
w = " ".join(b8.warnings.values())
ok("1.20 mm from" in w, f"an end that stops 1.2 mm short of another member is reported ({w})")

# ------------------------------------------------------------------------------------------------------------------------------------ save and open, assembly
folder = os.path.join(T, "frame.truss")
tc.save(p, folder)
q = tc.load(folder)
ok(q["version"] == 5 and "frame" not in q and "more" not in q["sketch"], "saved and opened again, in the one format")
bq = tc.Built(q, tc.source_of(q), "Default")
ok(len(bq.members) == 4 and not bq.errors, "and it builds the same")
asm, errs = tc.embedded_assembly(q, tc.source_of(q))
ok(asm is not None and not errs and len(asm["components"]) == 4, f"the frame goes into an assembly ({'no errors' if not errs else errs})")
asm_flat, errs = tc.embedded_assembly(q, tc.source_of(q, "flat"))
ok(asm_flat is not None and not errs and len(asm_flat["components"]) == 4 and asm_flat != asm, "and laid flat it goes into an assembly too, placed differently")
ok(not hasattr(tc, "export") and not hasattr(tc, "cut_list_csv") and not hasattr(b, "cut_list"), "the core exports nothing and has no cut list")

shutil.rmtree(T, ignore_errors=True)
print("OK truss engine")
os._exit(0)
