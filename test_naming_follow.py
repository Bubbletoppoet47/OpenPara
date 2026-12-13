"""Mates follow a part that is resized (naming.py, assembly.py): the acceptance table of the design (planning/design/naming/README.md section 2.2) on a REAL assembly window with real mates made
through the mate panel, the Rebuild button, Undo, an old file, a face that is gone and picking it again.

A plate 60 x 40 x 10 and a 10 mm block on it, held by a Coincident mate (the block's bottom on the plate's top) and two Distance mates (the blocks's two side faces against the plate's).  The plate is changed
the way the part window changes it (a depth typed in, the width and depth of its sketch) and the Rebuild button of the assembly is pressed.  Every row is compared with
 (1) the position worked out by hand from the new size (the block sits on the top: z = the thickness; its distances from the sides stay what they were), and
 (2) the same three mates made again from scratch on the new plate, each face picked by what it is (the top face, the +X face ...), solved from where the parts were.
Also: the thickness of 3, 5, 20, 50, 100 mm, three steps of +1 mm in a row, up and down again, with no Rebuild at all (the mates find their faces by name every time they are solved), Undo and Redo of the
Rebuild, a file made before names, a hole that is gone (the status line says which mate lost its face) and picking the face again in the mate editor.
What this cannot show: the real GPU window and a person's hands (the picks are made by the same functions, but not by a click on the screen)."""
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import json
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np

import asm_model as am
import gpd_app
import naming_cases as nc
from naming_rig import Rig, same_pose


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    assert cond, msg


MATES = [{"type": "coincident", "a": nc.role_top, "b": nc.role_bottom},
         {"type": "distance", "a": lambda s: nc.role_side(s, 0, 1), "b": lambda s: nc.role_side(s, 0, 1), "value": 15.0},
         {"type": "distance", "a": lambda s: nc.role_side(s, 1, 1), "b": lambda s: nc.role_side(s, 1, 1), "value": 8.0}]

# ==================================================================================== 1. the table, on the plate and the block
r = Rig(nc.build("plate"), nc.block(), MATES, case="plate")
P0 = r.poses()[r.cb["id"]][0]
check(np.allclose(P0, [40, 7, 10], atol=1e-4) and all(v == 0 for v in r.w.asm.dof.values()) and all(v == "ok" for v in r.w.asm.status.values()), f"three mates hold the block at {np.round(P0, 3)} (fully defined)")
dx, dy = P0[0] - 30.0, P0[1] - 20.0                        # how far the block's middle is from the plate's sides: kept by the Distance mates


def expect(W=60.0, H=40.0, T=10.0):
    return np.array([W / 2 + dx, H / 2 + dy, T])


def settle(what, W=60.0, H=40.0, T=10.0, spin=False):
    msg = r.rebuild()
    got = r.poses()[r.cb["id"]][0]
    ok, exp, _ = r.expected()
    check(np.allclose(got, expect(W, H, T), atol=1e-3), f"{what}: the block is at {np.round(got, 3)} (worked out by hand {np.round(expect(W, H, T), 3)})")
    check(ok and same_pose(r.poses(), exp), f"{what}: the same pose as the three mates made again from scratch on the new plate")
    rep = r.w.follow_report
    check(rep["mates"] == 3 and rep["followed"] == 3 and not rep["lost"] and not rep["ambiguous"], f"{what}: {msg!r} - no mate lost")
    check("3 mates followed" in msg and "could not" not in msg, f"{what}: the status line says so")
    check(r.undo_steps <= 1, f"{what}: the Rebuild is one undo step ({r.undo_steps})")
    check(all(v == "ok" for v in r.w.asm.status.values()), f"{what}: every mate is satisfied")
    return got


# thickness: the acceptance table (+0.5 ... +100 mm) and down
for T in (10.1, 10.5, 11, 12, 13, 15, 20, 30, 60, 110):
    r.set_feature("F2", "depth", str(T))
    settle(f"the plate {T} thick", T=T)
for T in (9.5, 9.0, 8.0, 5.0, 3.0, 10.0):
    r.set_feature("F2", "depth", str(T))
    settle(f"the plate {T} thick (back down)", T=T)
# width and depth (the sketch's rectangle)
for W in (59.0, 61.0, 65.0, 110.0, 30.0, 60.0):
    r.edit(W=W)
    settle(f"the plate {W} wide", W=W)
for H in (39.0, 41.0, 45.0, 90.0, 20.0, 40.0):
    r.edit(H=H)
    settle(f"the plate {H} deep", H=H)
# all three at once, and back
r.edit(T=25.0, W=90.0, H=70.0)
settle("thickness, width and depth at once", W=90.0, H=70.0, T=25.0)
r.edit(T=10.0, W=60.0, H=40.0)
settle("and all three back", T=10.0)

# three steps of +1 mm in a row, a Rebuild after each
for k in (1, 2, 3):
    r.edit(T=10.0 + k)
    settle(f"step {k} of three +1 mm steps", T=10.0 + k)
for T in (30.0, 5.0, 50.0, 10.0):
    r.edit(T=T)
    settle(f"up and down: {T}", T=T)

# ==================================================================================== 2. no Rebuild button: the mates find their faces by name every time they are solved
r.edit(T=10.0)
r.rebuild()
for T in (14.0, 60.0, 100.0):
    r.edit(T=T)
    r.w.refresh_parts()                                       # coming back to the tab (no button)
    got = r.poses()[r.cb["id"]][0]
    check(abs(got[2] - T) < 1e-3, f"coming back to the tab with the plate {T} thick (no Rebuild): the block is at z = {got[2]:.3f}")
msg = r.rebuild()
check("3 mates followed" in msg and abs(r.poses()[r.cb["id"]][0][2] - 100.0) < 1e-3, f"the Rebuild after a jump of 90 mm: {msg!r}")

# ==================================================================================== 3. Undo and Redo of the Rebuild
r.edit(T=10.0)
r.rebuild()
r.edit(T=40.0)
before_undo = r.poses()
n_undo = len(r.w.undo)
msg = r.rebuild()
check(r.undo_steps == 1 and len(r.w.undo) == n_undo + 1, "a Rebuild that moved references is exactly one undo step")
after = r.poses()
r.w.do_undo()
check(abs(r.poses()[r.cb["id"]][0][2] - 40.0) < 1e-3 and all(v == "ok" for v in r.w.asm.status.values()), "Undo: the mates still hold (they find their faces by name; the part itself is not undone by it)")
ref_after_undo = r.w.asm.mates[0]["refs"][0]["r"]
check("name" in ref_after_undo, "...and the references still have their names")
r.w.do_redo()
check(same_pose(r.poses(), after), "Redo: the same poses as after the Rebuild")
r.edit(T=10.0)
msg = r.rebuild()
check(abs(r.poses()[r.cb["id"]][0][2] - 10.0) < 1e-3, "and on from there")

# a Rebuild with nothing changed: nothing to follow, no new undo step, no fuss
n_undo = len(r.w.undo)
msg = r.rebuild()
check(len(r.w.undo) == n_undo and "3 mates followed" in msg, f"a Rebuild when nothing changed adds no undo step ({msg!r})")
r.close()

# ==================================================================================== 4. a file made before names
DATA = os.path.join(HERE, "test_data", "naming")
exp = json.load(open(os.path.join(DATA, "old_asm_expected.json")))
sh = gpd_app.AppShell([])
w = sh.new_assembly()
said = []
w.say = lambda t, *a, **k: said.append(t)
w.open_file(os.path.join(DATA, "old_asm.gpa"))
check(len(w.asm.components) == 3 and len(w.asm.mates) == 5, "the old assembly opens with its 3 components and 5 mates")
for c in w.asm.components:
    check(np.allclose(c["pos"], exp["poses"][c["id"]]["pos"], atol=1e-3), f"{c['id']}: where the program that wrote the file put it ({np.round(c['pos'], 3)})")
refs = [x for m in w.asm.mates for x in m["refs"] if x["k"] in ("face", "edge", "vertex")]
check(refs and all("name" in x["r"] for x in refs), f"opened: the {len(refs)} references already have names (stamped when the file was opened)")
check(not w.is_dirty(), "...and that does not count as an edit (nothing to save yet)")
plate_key = am.embed_key(w.asm.components[0]["path"])
new_plate = nc.build("plate_holes", T=30.0, W=100.0)
w.asm.parts[plate_key]["doc"] = json.loads(new_plate.to_json())        # the plate edited (30 thick, 100 wide): a new copy of the embedded part
said.clear()
w.refresh_parts(manual=True)
pb, pn = w.asm.components[1]["pos"], w.asm.components[2]["pos"]
check(abs(pb[2] - 30.0) < 1e-3 and abs(pb[0] - (50.0 - 18.0)) < 1e-3 and abs(pb[1] - 9.0) < 1e-3, f"the old file's block follows the plate 30 thick and 100 wide: {np.round(pb, 3)} (worked out: 32, 9, 30)")
check(abs(pn[0] - 40.0) < 1e-3 and abs(pn[1] - 15.0) < 1e-3 and abs(pn[2]) < 1e-3, f"...and the pin is in its hole, which moved to x = 40: {np.round(pn, 3)}")
check(said and "5 mates followed" in said[-1], f"the status line: {said[-1] if said else None!r}")
check(w.is_dirty(), "the file is changed now (the poses moved), and saved it carries the names")
saved = w.asm.to_json()
check('"name"' in saved, "saved: names in the file")

# ==================================================================================== 5. a hole that is gone, and picking it again
d2 = nc.plate(100.0, 50.0, 30.0)
nc.mk(d2, {"base": "Top"}, nc.circle(2.0, -30.0, 0.0))                      # a sketch (F3) nobody uses ...
nc.cut(d2, nc.mk(d2, {"base": "Top"}, nc.circle(3.0, 0.0, 0.0)))             # ... the hole is now made by F5, drawn in F4: the hole F4/F3 of the old part is gone
w.asm.parts[plate_key]["doc"] = json.loads(d2.to_json())
said.clear()
w.refresh_parts(manual=True)
rep = w.follow_report
check(rep["mates"] == 5 and rep["followed"] == 4 and len(rep["lost"]) == 1, f"the plate without the hole: 4 of 5 mates follow, 1 is lost ({rep['followed']} / {rep['lost']})")
check("4 mates followed" in said[-1] and "could not find" in said[-1] and "Concentric" in said[-1] and "pick" in said[-1], f"the status line names the mate and says what to do: {said[-1]!r}")
mid = next(m["id"] for m in w.asm.mates if m["type"] == "concentric")
w.mate_edit_start(mid)
check(len(w.mate_sel) == 1, "the mate editor opens with the lost pick's box empty (the other pick is shown)")
pin_c = w.asm.components[2]
plate_c = w.asm.components[0]
solid = w.solid_of(plate_c)
hole = nc.role_holes(solid)[0]
idx = next(i for i, f in enumerate(solid.faces()) if f == hole)
item = {"cid": plate_c["id"], "kind": "face", "idx": idx, "pt": None, "ref": {"c": plate_c["id"], "k": "face", "r": am.face_ref(hole, solid)}, "label": "Cylindrical face"}
w.add_mate_ref(item["ref"], item)
w.mate_preview()
check(not w.mate_error and len(w.mate_sel) == 2, f"picked the new hole again ({w.mate_error!r})")
w.mate_ok()
check(all(v == "ok" for v in w.asm.status.values()), f"the mate holds again: {w.asm.status}")
check(abs(w.asm.components[2]["pos"][0]) < 1e-3 and abs(w.asm.components[2]["pos"][1]) < 1e-3, f"the pin is in the new hole at the middle: {np.round(w.asm.components[2]['pos'], 3)}")
rep = w.asm.follow_refs(True)
check(rep["followed"] == 5 and not rep["lost"], "and every mate finds its face again now")
print("OK naming follow")
