"""Fencing Generator, tubes with crimped ends (addons_src/fence/fence_core.py _tube_reach): the middle line of a tube picked by its round face runs to the true end of the
tube, past the straight part, along the crimp the Truss Generator makes (a loft from the pipe to an oval).  Before, the line stopped where the round face stops, a hand
short of the post it joins, and the fence could not close up.  Runs the real 4 Rail truss (test_data/truss_four_rail: two posts and four crimped rails)."""
import os as _o, sys as _s
_HERE = _o.path.dirname(_o.path.abspath(__file__))
_s.path.insert(0, _o.path.join(_HERE, "addons_src", "fence"))
_s.path.insert(0, _o.path.join(_HERE, "addons_src", "truss"))
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import json
import numpy as np
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import ext, fence_ext
import asm_model as am
import exchange
import fence_core as fc
import pm_model as pm
import truss_core as tc
import wiremesh as W
fence_ext.register(ext)


def ok(c, m):
    print(("  ok   " if c else "  FAIL ") + m)
    assert c, m


def part_text(solid, name):
    d = pm.Document()
    d.add(pm.new_feature("imported", brep=exchange.pack(solid), source=name + ".step"))
    return d.to_json()


def outer_round(body):
    """The round face of a pipe's outside: the round face of the most area (a crimped end is coped to the post it joins, and that cut is round too, but small)."""
    return max((f for f in body.solid.faces() if f.geom_type.name == "CYLINDER"), key=lambda f: f.area)


def ends(body, face, fr):
    """(the two ends of the middle line along the tube, as uv)."""
    ln, _h = fc._centre_of_face(body, face, fr)
    return ln[0]


def length(line):
    return float(np.linalg.norm(np.asarray(line[1]) - np.asarray(line[0])))


# =============================================================================================== the 4 Rail truss: two posts and four crimped rails
P = tc.load(os.path.join(_HERE, "test_data", "truss_four_rail"))
sk = P["sketch"]
SRC = tc.SketchSource(sk["doc"], sk["sid"])                   # (changed with the rebuilt Truss Generator: one sketch, no frame kept in the truss)
ASM, ERR = tc.embedded_assembly(P, SRC)
ok(ASM is not None and not ERR and len(ASM["components"]) == 10, "the 4 Rail truss as an assembly has ten components")
src = fc.source_from_text(json.dumps(ASM), "truss", "assembly")
sc = fc.Scene(src["asm"])
ok(len(sc.bodies) == 10 and not sc.errors, "the fence input loads all ten")
rails = [b for b in sc.bodies if any(f.geom_type.name == "BSPLINE" for f in b.solid.faces())]
posts = [b for b in sc.bodies if b.name in ("Member_8", "Member_10")]
ok(len(rails) == 4 and len(posts) == 2, "four rails with crimped (curved) ends, and the two posts")
fr = fc.plane_of(sc, {"k": "base", "n": "Right"})

# ---- the middle line of a rail reaches both ends of the rail, the crimp included
for b in rails:
    wb = b.world().bounding_box()
    a, e, w = ends(b, outer_round(b), fr)
    span = sorted([float(a[0]), float(e[0])])
    ok(abs(span[0] - wb.min.Y) < 0.6 and abs(span[1] - wb.max.Y) < 0.6,
       f"{b.name}: its middle line runs {span[0]:.1f}..{span[1]:.1f}, the whole rail is {wb.min.Y:.1f}..{wb.max.Y:.1f} (crimp included)")

# ---- a post (flat ends, nothing curved to follow) is as it was: its line is its length
for b in posts:
    wb = b.world().bounding_box()
    a, e, w = ends(b, outer_round(b), fr)
    ok(abs(length((a, e)) - (wb.max.Z - wb.min.Z)) < 1e-6, f"{b.name}: a plain tube's middle line is its length ({length((a, e)):.1f})")

# ---- the fence: two posts and four rails picked by their round faces now close up into three bays
pj = fc.new_project("Crimped")
pj["source"] = src
pn = fc.add_panel(pj, {"src": "centre", "pattern": "welded", "mesh": "50", "wire": "2"})
pn["pick"]["plane"] = {"k": "base", "n": "Right"}
pn["pick"]["bnd"] = [fc.face_pick(b, outer_round(b)) for b in posts + rails]
bl = fc.build_panel(sc, pn)
region = bl["bnd"]
areas = sorted(round(abs(W.area(o))) for o, _hs in region)
bay_w = 1600.1
rail_z = sorted(float(b.world().center().Z) for b in rails)
gaps = np.diff(rail_z)
ok(len(areas) == 3, f"the picks enclose three bays (before: 'the middle lines of the picked tubes do not close up around an area'): {areas}")
ok(all(abs(a_ - bay_w * g_) < 0.002 * a_ for a_, g_ in zip(areas, sorted(gaps))), f"each bay is the distance between the posts times the distance between two rails: {areas} against {[round(bay_w * g_) for g_ in sorted(gaps)]}")
ok(bl["mesh"]["stats"]["area"] > 0.99 * sum(areas), f"and the mesh is laid in them: {bl['mesh']['stats']['area']:.0f} mm2")
out, errs = fc.make_output(pj, sc)
ok(not errs and len(out["components"]) == 11, "the output: the ten members and the panel")

# ---- without the crimp following, the old failure comes back (so this test catches it)
keep = fc.CRIMP_REACH
fc.CRIMP_REACH = 0.0
try:
    fc.build_panel(sc, pn)
    ok(False, "with the crimped ends not followed the rails fall short of the posts")
except fc.FenceError as ex:
    ok("do not close up" in str(ex), "with the crimped ends not followed the rails fall short of the posts and the fence cannot close: " + str(ex))
finally:
    fc.CRIMP_REACH = keep

# =============================================================================================== the faces that are followed, and the ones that are not
from build123d import Cylinder, Plane, Solid, Vector


def tube_with(extra):
    return Cylinder(10, 200) + extra                          # a tube along Z, 100 mm to each side, and what is added at its top end


def line_of(solid, name):
    s_ = fc.Scene(fc.source_from_text(part_text(solid, name), name, "part")["asm"])
    b_ = s_.bodies[0]
    f_ = next(f for f in b_.solid.faces() if f.geom_type.name == "CYLINDER" and abs(float(am.face_entity(f)["r"]) - 10) < 1e-6)
    a_, e_, w_ = ends(b_, f_, W.Frame(np.zeros(3), np.array([1.0, 0, 0]), None))
    return sorted([float(a_[1]), float(e_[1])]), b_       # (the line along the tube, the tube) - the tube stands along Z, which is the second axis of the plane


plain = Cylinder(10, 200)
ln, _b = line_of(plain, "plain")
ok(abs((ln[1] - ln[0]) - 200) < 1e-6, f"a plain tube with flat ends: its line is 200 long ({ln[1] - ln[0]:.2f})")
# a gentle flare (a cone 10 to 15 over 40 mm, within 3 tube radii of the axis) is part of the end: the line goes to its end
flare = Solid.make_cone(10, 15, 40, Plane(origin=(0, 0, 100)))
ln, _b = line_of(tube_with(flare), "flare")
ok(abs((ln[1] - ln[0]) - 240) < 1e-3, f"a gentle flare at one end is followed to its end: {ln[1] - ln[0]:.2f} = 200 + 40")
# a wide flange (a cone 10 to 80) is not a crimp: far from the tube, left out
flange = Solid.make_cone(10, 80, 10, Plane(origin=(0, 0, 100)))
ln, _b = line_of(tube_with(flange), "flange")
ok(abs((ln[1] - ln[0]) - 200) < 1e-3, f"a wide flange is not followed: the line stays {ln[1] - ln[0]:.2f}")
# a long taper (more than four tube widths) is left out too
taper = Solid.make_cone(10, 14, 120, Plane(origin=(0, 0, 100)))
ln, _b = line_of(tube_with(taper), "taper")
ok(abs((ln[1] - ln[0]) - 200) < 1e-3, f"a taper longer than {fc.CRIMP_REACH:g} tube widths is not followed: the line stays {ln[1] - ln[0]:.2f}")
print("all fence crimp checks passed")
