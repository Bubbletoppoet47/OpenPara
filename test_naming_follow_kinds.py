"""Mates follow a part that is resized, for every kind of geometry and every kind of mate (the real assembly window, mates made through the mate panel, the Rebuild button):

  plate + block        Coincident (face on face), Distance, an edge on an edge, a point on a point, Angle, Tangent (a pin lying on the plate)
  plate with holes     Concentric with a hole that MOVES (the edge distance changes), gets bigger, and a plate that is thicker or wider
  rounded box          Concentric with a rounded corner (a fillet face: F3/round/<edge>), the radius changing, the chamfered top
  stepped shaft        Coincident with the shoulder of a revolve while the shaft gets longer, fatter, thinner
  patterned plate      Concentric with the THIRD hole of a linear pattern while the spacing changes (a face of a copy: F5/copy2/...)
  loft                 Coincident with the top of a loft while its height and its sections change
  swept bar            Coincident with the end of a swept bar (a face made by a sweep along a bent path)

Each step: part A is changed the way the part window changes it, the Rebuild button is pressed, and the block / pin must be (1) where it is worked out by hand where that is easy, and (2) where the same mates
made again from scratch on the new part, each face picked by what it IS, put it.  A mate that cannot find its face must say so; none may be wrong."""
import faulthandler; faulthandler.dump_traceback_later(290, exit=True)
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np

import naming_cases as nc
from naming_rig import Rig, same_pose


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    assert cond, msg


R = nc
top, bottom = R.role_top, R.role_bottom
sx = lambda sign: (lambda s: R.role_side(s, 0, sign))
sy = lambda sign: (lambda s: R.role_side(s, 1, sign))
top_of_pin = lambda s: max(R.faces_where(s, "PLANE", (0, 0, 1)), key=lambda f: f.center().Z)
n_steps = 0
unsolved = []


def run(title, case, b_doc, mates, edits, hand=None, spin=False, params=None, probe=None):
    """edits: [{param: value}] tried one after the other (each from the case's default, then back).  hand(p) -> the position of component B worked out by hand from the parameters p, or None."""
    global n_steps
    r = Rig(R.build(case, **(params or {})), b_doc, mates, case=case, params=params)
    default = dict(R.DEFAULT[case], **(params or {}))
    base_pose = r.poses()[r.cb["id"]][0]
    check(all(v == "ok" for v in r.w.asm.status.values()), f"{title}: the mates hold at the start ({np.round(base_pose, 3)})")
    for ed in edits + [dict(default)]:
        p = dict(default, **ed)
        r.edit(**p)                                                     # (every step is the default part with these values changed)
        msg = r.rebuild()
        rep = r.w.follow_report
        label = f"{title}: {ed}"
        check(rep["mates"] == len(mates) and rep["followed"] == len(mates) and not rep["lost"] and not rep["ambiguous"], f"{label} -> {msg!r}")
        ok, exp, _ = r.expected()
        got = r.poses()
        win_ok = all(v == "ok" for v in r.w.asm.status.values())
        check(same_pose(got, exp, atol=2e-3, spin=spin) and ok == win_ok, f"{label}: the same pose as the mates made again from scratch (B at {np.round(got[r.cb['id']][0], 3)})")
        if not ok:                                                     # the solver (not the names) could not hold the mate from where the part was: the window says so, as the fresh mates do
            unsolved.append(label)
            continue
        if hand is not None:
            want = np.array(hand(p, base_pose), float)
            check(np.allclose(got[r.cb["id"]][0], want, atol=2e-3), f"{label}: where it is worked out by hand {np.round(want, 3)}")
        if probe is not None:
            got_pt, want_pt = probe(r, p)
            check(np.allclose(got_pt, want_pt, atol=2e-3), f"{label}: the picks are where they should be: {np.round(got_pt, 3)} / {np.round(want_pt, 3)}")
        check(win_ok, f"{label}: every mate is satisfied")
        n_steps += 1
    r.close()


# ---------------------------------------------------------------------------------------------------------------- plate + block
plate_mates = [{"type": "coincident", "a": top, "b": bottom}]
run("plate+block, face on face (Coincident)", "plate", R.block(), plate_mates,
    [{"T": 10.5}, {"T": 12.0}, {"T": 20.0}, {"T": 50.0}, {"T": 100.0}, {"T": 3.0}, {"W": 110.0}, {"H": 20.0}, {"T": 30.0, "W": 90.0, "H": 70.0}],
    hand=lambda p, b0: [b0[0], b0[1], p["T"]])
def edge_probe(r, p):
    """Where the middle of block B's edge is in the world, and where the middle of plate A's edge is."""
    sa, sb = r.w.solid_of(r.ca), r.w.solid_of(r.cb)
    ea, eb = R.role_edge(sa, 1, 1, 1), R.role_edge(sb, 1, 1, -1)
    Rb, tb = r.w.asm.pose(r.cb)
    mb = eb.position_at(0.5)
    ma = ea.position_at(0.5)
    return Rb @ np.array([mb.X, mb.Y, mb.Z]) + tb, np.array([ma.X, ma.Y, ma.Z])


run("plate+block, an edge on an edge (Coincident)", "plate", R.block(),
    [{"type": "coincident", "kind": "edge", "a": lambda s: R.role_edge(s, 1, 1, 1), "b": lambda s: R.role_edge(s, 1, 1, -1)}],
    [{"T": 11.0}, {"T": 40.0}, {"W": 59.0}, {"W": 100.0}, {"W": 30.0, "T": 70.0}], probe=edge_probe)
def point_probe(r, p):
    """How far block B's corner is from plate A's corner in the world (the Distance mate says 7), against 7."""
    va = R.role_corner_point(r.w.solid_of(r.ca), 1, 1, 1).center()
    vb = R.role_corner_point(r.w.solid_of(r.cb), -1, -1, -1).center()
    Rb, tb = r.w.asm.pose(r.cb)
    q = Rb @ np.array([vb.X, vb.Y, vb.Z]) + tb
    return [float(np.linalg.norm(q - np.array([va.X, va.Y, va.Z])))], [7.0]


run("plate+block, a corner 7 mm from a corner (Distance between points)", "plate", R.block(),
    [{"type": "distance", "value": 7.0, "kind": "vertex", "a": lambda s: R.role_corner_point(s, 1, 1, 1), "b": lambda s: R.role_corner_point(s, -1, -1, -1)}],
    [{"T": 11.0}, {"T": 60.0}, {"W": 61.0}, {"H": 90.0}, {"T": 25.0, "W": 100.0, "H": 80.0}], probe=point_probe)
run("plate+block, Angle between the side faces", "plate", R.block(),
    [{"type": "coincident", "a": top, "b": bottom}, {"type": "angle", "a": sx(1), "b": sx(1), "value": 30.0}],
    [{"T": 15.0}, {"T": 100.0}, {"W": 100.0}, {"H": 50.0}], hand=None)
run("plate+pin, Tangent (a pin lying against the plate, from below)", "plate", R.pin(3.0, 20.0),
    [{"type": "tangent", "a": top, "b": R.role_cyl}],
    [{"T": 11.0}, {"T": 30.0}, {"T": 100.0}, {"W": 90.0}], hand=lambda p, b0: [b0[0], b0[1], p["T"] - 3.0], spin=True)

# ---------------------------------------------------------------------------------------------------------------- the plate with holes
hole_mates = [{"type": "concentric", "a": lambda s: R.role_holes(s)[-1], "b": R.role_cyl}, {"type": "coincident", "a": top, "b": bottom}]
hand_hole = lambda p, b0: [p["W"] / 2 - p["OFF"], p["H"] / 2 - p["OFF"], p["T"]]
run("holes: the pin in a hole that moves, grows, and a plate that is bigger", "plate_holes", R.pin(2.0, 20.0), hole_mates,
    [{"T": 13.0}, {"T": 60.0}, {"OFF": 6.0}, {"OFF": 9.0}, {"OFF": 14.0}, {"D": 3.0}, {"D": 9.0}, {"W": 60.0}, {"W": 100.0}, {"W": 200.0}, {"OFF": 14.0, "D": 4.0, "T": 30.0, "W": 120.0}],
    hand=hand_hole, spin=True)

# a face made by a CUTTING tool (the floor of a counterbore faces up, but the tool that made it faces down: the face a name finds must face the way the part's own does)
cb_floor = lambda s: max((f for f in R.faces_where(s, "PLANE", (0, 0, 1)) if f.center().Z < max(g.center().Z for g in R.faces_where(s, "PLANE", (0, 0, 1))) - 1e-6),
                         key=lambda f: f.center().X + f.center().Y)
run("holes: the pin stands on a counterbore floor (a face the cutting tool made)", "plate_holes", R.pin(2.0, 20.0),
    [{"type": "concentric", "a": lambda s: R.role_holes(s)[-1], "b": R.role_cyl}, {"type": "coincident", "a": cb_floor, "b": bottom}],
    [{"T": 16.0}, {"CB": 5.0}, {"CB": 1.0}, {"OFF": 6.0}, {"W": 100.0, "H": 70.0}, {"T": 30.0, "CB": 8.0, "OFF": 12.0}],
    hand=lambda p, b0: [p["W"] / 2 - p["OFF"], p["H"] / 2 - p["OFF"], p["T"] - p["CB"]], spin=True)

# ---------------------------------------------------------------------------------------------------------------- a rounded box
run("rounded box: the pin on a rounded corner (a face the fillet made)", "rounded_box", R.pin(1.5, 10.0),
    [{"type": "concentric", "a": R.role_corner_cyl, "b": R.role_cyl}, {"type": "coincident", "a": top, "b": bottom}],
    [{"Hh": 21.0}, {"Hh": 70.0}, {"L": 51.0}, {"L": 100.0}, {"R": 2.0}, {"R": 3.0}, {"R": 7.0}, {"C": 2.0}, {"Wd": 45.0}, {"L": 80.0, "Wd": 60.0, "R": 6.0, "Hh": 40.0}],
    hand=lambda p, b0: [p["L"] / 2 - p["R"], p["Wd"] / 2 - p["R"], p["Hh"]], spin=True)

# ---------------------------------------------------------------------------------------------------------------- a stepped shaft (revolve)
run("shaft: the disc on the shoulder of a revolve", "shaft", R.pin(10.0, 5.0),
    [{"type": "coincident", "a": R.role_shoulder, "b": bottom}],
    [{"L1": 31.0}, {"L1": 80.0}, {"L1": 15.0}, {"R1": 15.0}, {"R1": 11.0}, {"R2": 6.0}, {"R2": 10.0}, {"L2": 40.0}, {"L1": 45.0, "R1": 14.0, "L2": 35.0}],
    hand=lambda p, b0: [b0[0], b0[1], p["L1"]])

# ---------------------------------------------------------------------------------------------------------------- the third hole of a pattern
run("pattern: the pin in the THIRD hole of a linear pattern (a face of a copy)", "patterned", R.pin(2.0, 10.0),
    [{"type": "concentric", "a": lambda s: R.role_holes(s)[2], "b": R.role_cyl}, {"type": "coincident", "a": bottom, "b": top_of_pin}],
    [{"S": 10.0}, {"S": 14.0}, {"S": 16.0}, {"S": 20.0}, {"T": 20.0}, {"T": 60.0}, {"S": 17.0, "T": 25.0}],
    hand=lambda p, b0: [-30.0 + 2 * p["S"], 0.0, b0[2]], spin=True)
run("circular pattern: the pin in the second hole of the bolt circle", "bolt_circle", R.pin(2.0, 10.0),
    [{"type": "concentric", "a": lambda s: sorted((f for f in s.faces() if f.geom_type.name == "CYLINDER" and abs(f.radius - 3.0) < 1e-6), key=lambda f: (round(f.center().X, 4), round(f.center().Y, 4)))[-1], "b": R.role_cyl}],
    [{"RB": 24.0}, {"RB": 30.0}, {"T": 20.0}, {"N": 6}], spin=True)

# ---------------------------------------------------------------------------------------------------------------- loft and sweep
run("loft: the block on the top of a loft", "lofted", R.block(),
    [{"type": "coincident", "a": top, "b": bottom}],
    [{"Hg": 26.0}, {"Hg": 75.0}, {"Hg": 15.0}, {"A": 40.0}, {"A": 25.0}, {"B": 16.0}, {"D": 3.0}], hand=lambda p, b0: [b0[0], b0[1], p["Hg"]])
run("sweep: the block on the end of a swept bar", "swept", R.block(),
    [{"type": "coincident", "a": R.role_far_plane, "b": bottom}],
    [{"L1": 21.0}, {"L1": 70.0}, {"L1": 10.0}, {"BEND": 14.0}, {"BEND": 8.0}, {"R": 4.0}, {"R": 2.0}])
run("drafted extrude: the block on the top", "drafted", R.block(),
    [{"type": "coincident", "a": top, "b": bottom}],
    [{"T": 21.0}, {"T": 70.0}, {"DR": 8.0}, {"W": 60.0}], hand=lambda p, b0: [b0[0], b0[1], p["T"] / 2.0])
run("tube: the block on the end of a thin-walled tube", "tube", R.block(),
    [{"type": "coincident", "a": top, "b": bottom}],
    [{"T": 41.0}, {"T": 90.0}, {"WALL": 4.0}, {"W": 60.0}])
run("stepped part: the block on the step", "stepped", R.block(),
    [{"type": "coincident", "a": top, "b": bottom}],
    [{"T1": 9.0}, {"T1": 20.0}, {"T2": 20.0}, {"T2": 60.0}, {"W": 69.0}, {"W": 60.0}], hand=lambda p, b0: [b0[0], b0[1], p["T1"] + p["T2"]])
check(n_steps >= 90, f"{n_steps} Rebuilds checked")
check(len(unsolved) <= 3, f"the solver could not hold the mates from where the part was in {len(unsolved)} steps (same as the mates made again): {unsolved}")
print("OK naming follow kinds")
