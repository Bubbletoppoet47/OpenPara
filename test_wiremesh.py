"""Wire mesh geometry (addons_src/partgen/wiremesh.py): an area from edges or tube centre lines, the offset, the three patterns laid over it and
CUT RAW at the boundary (no wire all round the edge: the cut ends are loose, as in a real roll of mesh cut to size)."""
import os as _o, sys as _s
_s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "addons_src", "partgen"))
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
print("\nOK wiremesh")
