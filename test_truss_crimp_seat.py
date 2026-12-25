"""Truss Generator: a crimped end on a round chord is always a valid solid, and a shape that is not a solid is never stored as one.

What went wrong: the oval at the end of a crimped web touches the chord at one point (its last edge), and the member was built to end exactly there, so the cut that takes the loft
off the chord was a boolean of two surfaces that only just touch.  For some lengths and not for the next, OpenCascade returned an invalid solid there; the repair (ShapeFix) turned it
into a shell with no volume and `exchange.storable` accepted that, so the truss stored it - one loose face with a negative area - and the Assembly, which meshes face by face, died on it
("'NoneType' object has no attribute 'NbNodes'") the moment a configuration with that length was shown.
Engine: a crimped end on another member is built CRIMP_SEAT (a hair) past its oval so the two surfaces cross, and the cut leaves the same member; a free end is not extended.  For
every length of a bay of the sizes of the Small Livestock Panel (41.275 mm chords, 31.75 mm crimped webs) the web and the diagonal are one valid solid, the volume of the web follows
the length (the wall area times the extra length, to a cubic millimetre), it is as it was without the seat to within 5 mm3 (two thousandths of a percent), and it is a shape that reads back from its saved
BREP.  Of the lengths below, three (1387.5, 1416.0 and 1426.5 mm) came out as a shell without the seat.
Repair: `exchange.healed` gives back a solid or nothing - a repair that leaves a shell or loose faces is no repair - so `exchange.storable` says no to a solid that cannot be made whole
and the truss tells it in the member's message instead of keeping the broken shape."""
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "truss"))
import faulthandler
faulthandler.dump_traceback_later(300, exit=True)
from PyQt6.QtWidgets import QApplication

app = QApplication([])
import exchange as ex
import pm_model as pm
import sk_tools as sk
import truss_core as tc
from build123d import Box, Shell, Solid
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps

IN = 25.4


def ok(cond, what):
    assert cond, what
    print("ok  ", what)


def volume(s):
    """The volume to a millionth: the default of the volume of a ruled loft is good to a few hundred cubic millimetres only."""
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(s.wrapped, g, 1e-6, False, False)
    return g.Mass()


# ---------------------------------------------------------------------------------------------------------------------------------------- the repair
faces = list(Box(10, 10, 10).faces())[:-1]                    # a box with one face missing: a "solid" that is open
ms = BRepBuilderAPI_MakeSolid()
ms.Add(Shell(faces).wrapped)
open_solid = Solid(ms.Solid())
ok(isinstance(open_solid, Solid) and not open_solid.is_valid, "an open shell made into a solid is not a valid solid")
ok(ex.healed(open_solid) is None, "the repair of it is nothing, not a shell with no volume")
ok(ex.storable(open_solid)[1] is False, "and it is not storable")
box = Box(10, 10, 10).solids()[0]
kept, good = ex.storable(box)
ok(good and kept is box, "a sound solid is stored as it is")

# ---------------------------------------------------------------------------------------------------------------------------------------- the engine


def bay(h):
    """A bay of the Small Livestock Panel: two chords (41.275 mm tube) and between them a vertical web and a diagonal web of 31.75 mm tube, both crimped, h mm apart."""
    d = pm.Document()
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    lb = sk.add_line(m, (-6 * IN, 0), (36 * IN, 0))
    lt = sk.add_line(m, (-6 * IN, h), (36 * IN, h))
    lv = sk.add_line(m, (0, 0), (0, h))
    ld = sk.add_line(m, (6 * IN, 0), (22 * IN, h))
    sk.solve_model(m)
    d.store_sketch(s["id"])
    text, sid = d.to_json(), s["id"]
    src = tc.SketchSource(text, sid)
    p = tc.new_project("Bay")
    p["sketch"] = {"doc": text, "sid": sid, "name": "Sketch"}
    chord = tc.add_profile(p, "round_tube", {"d": 41.275, "t": 1.79578})
    web = tc.add_profile(p, "round_tube", {"d": 31.75, "t": 1.79578})
    tc.sync_members(p, src)
    by = {m_["line"]: m_ for m_ in p["members"]}
    for ln, pr in ((lb, chord), (lt, chord), (lv, web), (ld, web)):
        by[ln]["profile"] = pr["id"]
    for ln in (lv, ld):
        by[ln]["crimp"] = {"on": True, "len": "", "w": "", "h": ""}
    return p, src, by[lv]["id"], by[ld]["id"]


WALL = math.pi * 1.79578 * (31.75 - 1.79578)                  # the wall area of the web: what one more millimetre of length adds
FAILED = [1387.5, 1416.0, 1426.5]                              # lengths that came out as a shell before the seat
HEIGHTS = sorted(set(FAILED + [1380.0 + 3.5 * k for k in range(17)]))
vols = {}
for h in HEIGHTS:
    p, src, V, D = bay(h)
    b = tc.Built(p, src, "Default")
    ok(not b.errors, f"bay of {h:.1f} mm builds ({b.errors or 'no errors'})")
    for nm, mid in (("web", V), ("diagonal", D)):
        s = b.members[mid].solid
        ok(type(s).__name__ == "Solid" and len(s.solids()) == 1 and s.is_valid and volume(s) > 1e5, f"  the {nm} is one valid solid with a volume ({type(s).__name__}, {volume(s):.0f} mm3)")
        ok(ex.reads_back(s), f"  and reads back from its saved BREP")
    vols[h] = volume(b.members[V].solid)
h0 = HEIGHTS[0]
worst = max(abs(vols[h] - vols[h0] - WALL * (h - h0)) for h in HEIGHTS)
ok(worst < 1.0, f"the volume of the web follows its length, the wall area ({WALL:.2f} mm2) times the extra length, to {worst:.3f} mm3 over {len(HEIGHTS)} lengths")

# the seat changes the member by a few cubic millimetres of 233000 (about 1 mm3 at this length), and a free end is not extended
h = 1400.0
p, src, V, D = bay(h)
with_seat = tc.Built(p, src, "Default").members[V]
seat = tc.CRIMP_SEAT
try:
    tc.CRIMP_SEAT = 0.0
    without = tc.Built(p, src, "Default").members[V]
finally:
    tc.CRIMP_SEAT = seat
ok(without.solid.is_valid and abs(volume(with_seat.solid) - volume(without.solid)) < 5.0,
   f"the same member with and without the seat (a length where both are sound) to {abs(volume(with_seat.solid) - volume(without.solid)):.3f} mm3")
ok(with_seat.crimp_at == without.crimp_at, "and the ovals are where they were (the cut list is the same)")
tc.set_end(p, V, "end", "free")
mf = tc.Built(p, src, "Default").members[V]
bb = (mf.g.loc.inverse() * mf.solid).bounding_box()
ok(abs(bb.max.X - mf.crimp_at[1]) < 1e-3, f"a free end stops at its oval, nothing is added to it ({bb.max.X - mf.crimp_at[1]:+.4f} mm)")

# ---------------------------------------------------------------------------------------------------------------------------------------- a shape that is not a solid is not stored
orig = tc.Member.build


def broken_build(self):
    solid = orig(self)
    self.solid = Solid(ms.Solid())                              # what OpenCascade gave for those lengths: an invalid solid
    return self.solid


try:
    tc.Member.build = broken_build
    p, src, V, D = bay(1400.0)
    bb_ = tc.Built(p, src, "Default")
finally:
    tc.Member.build = orig
ok(V in bb_.errors and "cannot be saved" in bb_.errors[V] and V not in bb_.members, f"a member that comes out as an invalid solid is told, not kept ({bb_.errors.get(V, '')[:60]!r})")
print("all ok")
