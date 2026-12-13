"""Wire mesh geometry (addons_src/fence/wiremesh.py): an area from edges or tube centre lines, the offset, the three patterns laid over it and
CUT RAW at the boundary (no wire all round the edge: the cut ends are loose, as in a real roll of mesh cut to size)."""
import os as _o, sys as _s
_s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "addons_src", "fence"))
import faulthandler; faulthandler.dump_traceback_later(200, exit=True)
import numpy as np
import wiremesh as W


def ok(c, m):
    print(("  ok   " if c else "  FAIL ") + m)
    assert c, m


def rect(x0, y0, x1, y1):
    p = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return [np.array(p[i:i + 2], float) for i in range(4)]


def areas(reg):
    return [(round(abs(W.area(o))), [round(abs(W.area(h))) for h in hs]) for o, hs in reg]


# ---- an area from the edges that were picked
reg = W.region_from_polylines(rect(0, 0, 600, 400))
ok(areas(reg) == [(240000, [])], f"four edges close up into one area: {areas(reg)}")
ok(areas(W.region_from_polylines(rect(0, 0, 600, 400) + rect(100, 100, 200, 200))) == [(240000, [10000])], "an inner outline is a hole")
ok(sorted(a for a, _h in areas(W.region_from_polylines(rect(0, 0, 600, 400) + [np.array([[300, 0], [300, 400]], float)]))) == [120000, 120000], "an edge across the outline cuts it in two")
try:
    W.region_from_polylines(rect(0, 0, 600, 400)[:3])
    ok(False, "three sides of four do not make an area")
except W.MeshError as ex:
    ok("close" in str(ex), "three sides of four do not make an area: " + str(ex))
trap = W.region_from_polylines([np.array([(0, 0), (600, 0), (600, 320), (0, 400), (0, 0)], float)])
ok(areas(trap)[0][0] == 216000, "a slanted top: 216000")

# ---- an area from the middle lines of tubes (a flat face of each, or its round face)
frame = [(np.array([0, 0.]), np.array([600, 0.]), 40.), (np.array([600, 0.]), np.array([600, 400.]), 40.),
         (np.array([600, 400.]), np.array([0, 400.]), 40.), (np.array([0, 400.]), np.array([0, 0.]), 40.)]
ok(areas(W.region_from_centrelines(frame)) == [(240000, [])], "four tubes meeting at their ends: the area between their middle lines")
a, b, wd = W.face_centreline(np.array([(0, 0), (600, 0), (600, 40), (0, 40)], float))
ok(abs(wd - 40) < 1e-9 and abs(np.linalg.norm(b - a) - 600) < 1e-9 and abs(a[1] - 20) < 1e-9 and abs(b[1] - 20) < 1e-9, f"the middle line of a 600 x 40 face: {a}..{b}, width {wd}")
a, b, wd = W.face_centreline(np.array([(0, 0), (500, 300), (490, 320), (-10, 20)], float))
dirn = np.degrees(np.arctan2(*(b - a)[::-1]))
ok(abs(dirn - np.degrees(np.arctan2(300, 500))) < 1.0 and 580 < np.hypot(*(b - a)) < 590 and 20 < wd < 24, f"the middle line of a slanted flat face follows its long side ({dirn:.1f} deg, width {wd:.1f})")

# ---- the top of a welded frame is ONE ring face: the middle line all round it, each side cut through its own tube
outer = np.array([(0, 0), (600, 0), (600, 400), (0, 400)], float)
mid = W.ring_midline(outer, np.array([(40, 40), (560, 40), (560, 360), (40, 360)], float))
ok(np.allclose(sorted(map(tuple, mid)), sorted([(20, 20), (580, 20), (580, 380), (20, 380)])), f"a frame of 40 wide tubes: the middle line is {len(mid)} corners at 20 mm in")
mid = W.ring_midline(outer, np.array([(60, 40), (560, 40), (560, 360), (60, 360)], float))
ok(np.allclose(sorted(map(tuple, mid)), sorted([(30, 20), (580, 20), (580, 380), (30, 380)])), "a left tube of 60 and the others of 40: each side through its own middle")
ok(areas(W.region_from_centrelines([], loops=[mid])) == [(550 * 360, [])], "the middle line of a ring closes up into an area")
t = np.linspace(0, 2 * np.pi, 73)[:-1]
rm = W.ring_midline(np.stack([50 * np.cos(t), 50 * np.sin(t)], 1), np.stack([30 * np.cos(t), 30 * np.sin(t)], 1))
ok(abs(np.hypot(rm[:, 0], rm[:, 1]).mean() - 40) < 0.05, "a round ring: the middle line is the circle half way between")

# ---- the offset: the edge of the mesh moves in or out, corners stay sharp
ri, ro = W.offset_region(reg, 20, False), W.offset_region(reg, 20, True)
ok(areas(ri) == [(560 * 360, [])] and areas(ro) == [(640 * 440, [])], f"offset 20 in / out: {areas(ri)} {areas(ro)}")
ok(areas(W.offset_region(trap, 20, False))[0][0] in range(179000, 179300), "a slanted edge offset inward by 20: " + str(areas(W.offset_region(trap, 20, False))))
hole = W.region_from_polylines(rect(0, 0, 600, 400) + rect(100, 100, 200, 200))
ok(areas(W.offset_region(hole, 20, False)) == [(560 * 360, [140 * 140])], "inward: the outside moves in and the hole grows")
try:
    W.offset_region(reg, 500, False)
    ok(False, "an offset bigger than the area is refused")
except W.MeshError as ex:
    ok("larger" in str(ex), "an offset bigger than the area is refused: " + str(ex))

# ---- the patterns over 600 x 400, 25 mm mesh, 1.2 mm wire
fr = W.Frame([0, 0, 0], [0, 0, 1])
res = {p: W.make(fr, reg, p, 25.0, 1.2, 0.0) for p in ("chicken", "welded", "chain")}
st = {p: r["stats"] for p, r in res.items()}
ok(st["welded"]["pieces"] == 40 and st["welded"]["ends"] == 80 and abs(st["welded"]["length"] - 19200) < 1e-6, f"welded: 24 + 16 loose wires, {st['welded']['length']:.0f} mm of wire")
ok(st["chain"]["pieces"] == 56 and st["chain"]["ends"] == 112, f"chain link: {st['chain']['pieces']} diagonal wires, {st['chain']['ends']} loose ends")
ok(st["chicken"]["pieces"] == 1338 and st["chicken"]["ends"] == 132 and 26300 < st["chicken"]["length"] < 26500, f"chicken wire: {st['chicken']['pieces']} pieces, {st['chicken']['ends']} loose ends, {st['chicken']['length']:.0f} mm")
ok(all(abs(s["area"] - 240000) < 1e-6 for s in st.values()), "the area is that of the boundary")
m = 7850.0 * 1e-9 * np.pi / 4 * 1.2 ** 2 * st["welded"]["length"]
ok(abs(st["welded"]["mass"] - m) < 1e-9 and abs(st["welded"]["open"] + st["welded"]["solidity"] - 1) < 1e-9, f"mass from the wire volume and the density: {m * 1000:.1f} g")

# ---- RAW EDGE: nothing runs along the boundary, every wire ends at it or inside it
ring = reg[0][0]
side = np.vstack([np.linspace(ring[i], ring[(i + 1) % len(ring)], 400, endpoint=False) for i in range(len(ring))])
for name, r in res.items():
    P = r["pieces"]
    a, b = P[:, 0], P[:, 1]
    ab = b - a
    ln2 = np.maximum((ab ** 2).sum(axis=1), 1e-12)
    cover = 0
    for q in side[::4]:
        t = np.clip(((q - a) * ab).sum(axis=1) / ln2, 0, 1)
        dist = np.linalg.norm(a + ab * t[:, None] - q, axis=1)
        cover += bool(dist.min() <= 0.6 + 1e-9)
    frac = cover / len(side[::4])
    ok(frac < 0.35, f"{name}: the wire touches {100 * frac:.0f} % of the boundary (only where a cut end meets it), there is no border wire")
    inside = W.inside_rings(P.reshape(-1, 2), [ring]) | (np.abs(np.minimum.reduce([np.abs(P.reshape(-1, 2)[:, 0]), np.abs(P.reshape(-1, 2)[:, 0] - 600), np.abs(P.reshape(-1, 2)[:, 1]), np.abs(P.reshape(-1, 2)[:, 1] - 400)])) < 1e-6)
    ok(bool(inside.all()), f"{name}: every wire end is inside the boundary or on it")
ok(st["welded"]["ends"] == 2 * st["welded"]["pieces"], "welded: every wire is a stick cut at both ends - to tack on one by one")

# ---- the pattern turns with the angle; a different place changes nothing but the cut
r45 = W.make(fr, reg, "welded", 25.0, 1.2, 45.0)
d = r45["pieces"][:, 1] - r45["pieces"][:, 0]
ang = sorted(set(np.round(np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 180, 3)))
ok(ang == [45.0, 135.0], f"welded turned 45 degrees: wires at {ang}")

# ---- a tilted plane: the mesh lies in it
n = np.array([1.0, 1.0, 1.0]) / np.sqrt(3)
ft = W.Frame([10, 20, 30], n)
uv = np.array([[3.0, 4.0], [-2.0, 7.0]])
xyz = ft.xyz(uv, 0.0)
ok(np.allclose(ft.uv(xyz), uv) and abs(float((xyz[0] - np.array([10, 20, 30])) @ n)) < 1e-12, "uv <-> xyz on a tilted plane, and the points lie in it")

# ---- refusals say what to change
for args, word in (((0.0, 1.2), "mesh"), ((25.0, 0.0), "wire"), ((25.0, 30.0), "opening")):
    try:
        W.make(fr, reg, "welded", args[0], args[1], 0.0)
        ok(False, f"refused: {args}")
    except W.MeshError as ex:
        ok(word in str(ex), f"{args}: {ex}")
tiny = W.region_from_polylines(rect(0, 0, 3, 3))
try:
    W.make(fr, tiny, "welded", 25.0, 1.2, 0.0)
    ok(False, "an area smaller than one mesh")
except W.MeshError as ex:
    ok(True, "an area smaller than one mesh is refused: " + str(ex))

# ---- the picture
V, F = W.picture(res["chicken"], fr)
V2, F2 = W.picture(res["chicken"], fr, True)
ok(len(V) > 1000 and F.shape[1] == 3 and F.max() < len(V) and len(V2) > len(V), f"a light picture ({len(V)} points) and one with the twists drawn as strands ({len(V2)})")
Vw, Fw = W.picture(res["welded"], fr)
ok(abs(float(Vw[:, 2].min()) + 0.6) < 0.7 and abs(float(Vw[:, 2].max()) - 0.6) < 0.7, "the welded wires are thick as drawn: they stand out of the plane by their radius")
# ---- the width and the height of one opening (welded mesh and chain link)
reg6 = W.region_from_polylines(rect(0, 0, 600, 400))
ow = W.make(fr, reg6, "welded", 50.0, 2.0, 0.0, 1.5)
ow2 = W.make(fr, reg6, "welded", 50.0, 2.0, 0.0, 1.5, opening=(50.0, 50.0))
ok(ow["stats"]["pieces"] == ow2["stats"]["pieces"] == 20 and np.allclose(ow["pieces"], ow2["pieces"]), "a welded mesh with the opening left out is 50 x 50: the same wires as before")
o3 = W.make(fr, reg6, "welded", 50.0, 2.0, 0.0, 1.5, opening=(60.0, 25.0))
dx = np.abs(o3["pieces"][:, 1, 0] - o3["pieces"][:, 0, 0])
vert = o3["pieces"][dx < 1e-6]
hor = o3["pieces"][dx >= 1e-6]
ok(len(vert) == 10 and len(hor) == 16, f"welded 60 wide x 25 high: 10 vertical wires and 16 horizontal ones ({len(vert)}, {len(hor)})")
xs = np.unique(np.round(vert[:, 0, 0], 6))
ys = np.unique(np.round(hor[:, 0, 1], 6))
ok(np.allclose(np.diff(xs), 60.0) and np.allclose(np.diff(ys), 25.0), "the vertical wires are 60 apart, the horizontal ones 25 apart")
ch0 = W.make(fr, reg6, "chain", 50.0, 2.0, 0.0, 1.5)
ch1 = W.make(fr, reg6, "chain", 50.0, 2.0, 0.0, 1.5, opening=(50 * 2 ** 0.5, 50 * 2 ** 0.5))
ok(ch0["stats"]["pieces"] == ch1["stats"]["pieces"] and abs(ch0["stats"]["length"] - ch1["stats"]["length"]) < 1e-6, "a chain link with the opening left out is the diamond the mesh size always made")
ch2 = W.make(fr, reg6, "chain", 50.0, 2.0, 0.0, 1.5, opening=(80.0, 40.0))
d2 = ch2["pieces"][:, 1] - ch2["pieces"][:, 0]
angs = np.unique(np.round(np.degrees(np.arctan2(d2[:, 1], d2[:, 0])) % 180.0, 3))
ok(len(angs) == 2 and abs(angs[0] - np.degrees(np.arctan2(40, 80))) < 1e-2 and abs(angs[1] - (180 - np.degrees(np.arctan2(40, 80)))) < 1e-2, f"a chain link diamond 80 wide x 40 high: the wires run along its diagonals ({angs})")
# the spacing of the wires of one family: a diamond's flat distance is W*H/hypot(W,H)
th = np.arctan2(40, 80)
ang_each = np.degrees(np.arctan2(d2[:, 1], d2[:, 0])) % 180.0
f0 = ch2["pieces"][np.abs(ang_each - np.degrees(th)) < 0.01]
mid = f0.mean(axis=1)
pos = np.unique(np.round(mid @ np.array([-np.sin(th), np.cos(th)]), 3))
ok(len(pos) > 3 and np.allclose(np.diff(pos), 80 * 40 / np.hypot(80, 40), atol=2e-3), f"the wires of a family are {80 * 40 / np.hypot(80, 40):.3f} apart ({np.round(np.diff(pos)[:4], 3)})")
for bad, word in (((0.0, 30.0), None), ((30.0, 0.0), None)):
    try:
        W.make(fr, reg6, "welded", 50.0, 2.0, 0.0, 1.5, opening=bad)
    except W.MeshError:
        ok(False, f"an opening of {bad} (a zero stands for the mesh size)")
ok(W.openings("welded", 40.0, (None, None)) == (40.0, 40.0) and np.allclose(W.openings("chain", 40.0, None), (40 * 2 ** 0.5, 40 * 2 ** 0.5)) and W.openings("welded", 40.0, (70, None)) == (70.0, 40.0),
   "openings(): the mesh size stands in for what is not given")
try:
    W.make(fr, reg6, "welded", 50.0, 30.0, 0.0, 1.5, opening=(60.0, 25.0))
    ok(False, "a wire thicker than the spacing of the closer wires")
except W.MeshError as ex:
    ok("wire" in str(ex), "a wire thicker than the narrower spacing is refused: " + str(ex))

# ---- an offset of its own for each edge
reg7 = W.region_from_polylines(rect(0, 0, 600, 400))
polys7 = rect(0, 0, 600, 400)
own7 = W.segment_owners(reg7, polys7, [0, 1, 2, 3])
ok(len(own7) == 1 and sorted(own7[0][0].tolist()) == [0, 1, 2, 3], f"every edge of the area knows which pick it came from: {own7[0][0].tolist()}")
ins = [(np.array([float({0: 10, 1: 20, 2: 30, 3: 0}[int(o)]) for o in own7[0][0]]), [])]
each = W.offset_region_each(reg7, ins)
ok(areas(each) == [(round((600 - 20 - 0) * (400 - 10 - 30)), [])] or abs(areas(each)[0][0] - (600 - 20 - 0) * (400 - 10 - 30)) <= 1, f"each side moves by its own distance: {areas(each)}")
same = W.offset_region_each(reg7, [(np.full(4, 15.0), [])])
ok(abs(abs(W.area(same[0][0])) - 570 * 370) < 1e-6 and abs(abs(W.area(W.offset_region(reg7, 15.0, False)[0][0])) - 570 * 370) < 1e-6, "the same distance on every edge is what the one offset gives")
out_ = W.offset_region_each(reg7, [(np.full(4, -10.0), [])])
ok(abs(abs(W.area(out_[0][0])) - 620 * 420) < 1e-6, "a negative distance moves the edge out of the area")
try:
    W.offset_region_each(reg7, [(np.full(4, 400.0), [])])
    ok(False, "offsets that eat the area")
except W.MeshError as ex:
    ok("larger than the area" in str(ex), "offsets larger than the area are refused: " + str(ex))
# an L shape (a reflex corner), the long edges moved 10 and the rest 0
L = [(0, 0), (400, 0), (400, 200), (200, 200), (200, 400), (0, 400), (0, 0)]
Lp = [np.array(L[i:i + 2], float) for i in range(6)]
regL = W.region_from_polylines(Lp)
ownL = W.segment_owners(regL, Lp, list(range(6)))
insL = [(np.array([10.0 if int(o) == 0 else 0.0 for o in ownL[0][0]]), [])]
eL = W.offset_region_each(regL, insL)
ok(abs(abs(W.area(eL[0][0])) - (W.area(regL[0][0]) if W.area(regL[0][0]) > 0 else -W.area(regL[0][0])) + 400 * 10) < 1e-6, f"an L shape: the bottom edge moved in by 10 takes 400 x 10 off the area ({abs(W.area(eL[0][0])):.1f})")
# a mesh laid over an area with edges of their own offsets stays inside it
res8 = W.make(fr, each, "welded", 50.0, 2.0, 0.0, 1.5)
pts8 = res8["pieces"].reshape(-1, 2)
ok(pts8[:, 0].min() >= 0 - 1e-6 and pts8[:, 0].max() <= 580 + 1e-6 and pts8[:, 1].min() >= 10 - 1e-6 and pts8[:, 1].max() <= 400 - 30 + 1e-6, "the wires stay inside the moved edges")

# ---- the picture: the wire runs on smoothly from the plain wire into the twist and out again
tp = W.twist_profile(np.array([0.0, 0.05, 0.1, 0.2, 0.5, 0.8, 0.9, 0.95, 1.0]))
ok(abs(tp[0]) < 1e-12 and abs(tp[-1]) < 1e-12 and abs(tp[4] - 1.0) < 1e-12 and np.all(np.diff(tp[:4]) >= 0) and np.all(np.diff(tp[5:]) <= 0) and abs(tp[3] - 1.0) < 1e-12,
   f"the strands start on the line of the side, spread to the twist over the first fifth of it and come back at the other end: {np.round(tp, 3)}")
d_ = 1e-4
ok(abs(float(W.twist_profile(np.array([d_]))[0])) < 1e-6 and abs(float(W.twist_profile(np.array([0.2 - d_]))[0]) - 1.0) < 1e-6, "with no step at either end of the ramp (the slope is zero there)")
regc = W.region_from_polylines(rect(0, 0, 160, 110))
rc = W.make(fr, regc, "chicken", 25.0, 2.0, 0.0, 1.5)
jt = W.joints(rc["pieces"], 0.05)
ok(len(jt) > 20, f"chicken wire has bends where three wires meet ({len(jt)})")
import pyvista as pv
for full in (False, True):
    Vc, Fc = W.picture(rc, fr, full)
    ok(np.isfinite(Vc).all() and Fc.max() < len(Vc), f"the picture ({'strands' if full else 'light'}) has no broken numbers")
    ball = 0
    for j in jt[:25]:
        d = np.linalg.norm(Vc[:, :2] - j, axis=1)
        ball += int((d < 1.05).sum() > 20)
    ok(ball == min(25, len(jt)), f"({'strands' if full else 'light'}) every bend has its rounded joint: wire all round it, no gap")
rw = W.make(fr, regc, "welded", 25.0, 2.0, 0.0, 1.5, opening=(25.0, 40.0))
Vw2, Fw2 = W.picture(rw, fr)
ok(len(Vw2) > 0 and np.isfinite(Vw2).all(), "welded and chain pictures with their own openings are made")

print("\nOK wiremesh")
