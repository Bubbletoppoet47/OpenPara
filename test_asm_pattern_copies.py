"""
test_asm_pattern_copies.py - the copies that a Linear / Circular Pattern or a Mirror Components makes can be worked with again.

  * A mate that picks a copy sees the copy where the pattern put it.  (It used to see every copy at the world origin: a point-to-point mate with the
    second copy of a row at x = 70 pulled the floating part to (0, 0, 0) and said "ok".)
  * A copy follows its source through the pattern, also while the mates are solved: a mate between a copy and a fixed part moves the source
    (so the whole pattern), a Symmetric mate may use a copy, and a copy is the anchor for a floating part.
  * A copy can be repeated again: a mirror of a linear row, a pattern of a mirror.  The copies of copies are built after the ones they come from and
    keep stable ids (so a file with mates on them opens right); a loop is refused.
  * Suppress and Delete take the copies, the copies of copies, their mates and their patterns along; Unsuppress brings them back.
  * A lock cannot use a mirrored copy (opposite hand) and says so.

Model level first (no window), then the window: solve_all builds the copies before it solves (a file / Undo restores mates on copies), the choose-components
list (copies can be chosen, a loop cannot, a click again removes), the highlight of the chosen components.
"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("OPARA_USER_DIR", tempfile.mkdtemp())
os.environ.setdefault("OPARA_NO_UPDATE", "1")
import numpy as np
from build123d import Box
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import asm_model as am
import asm_patterns as ap

FAILS = []


def ok(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


class W:
    """The little of a window that the pattern builder needs."""
    def __init__(self, a):
        self.asm = a
        self.derived_changed = False

    def refresh(self):
        ap.rebuild_derived(self)


parts = {"A": Box(60, 40, 10), "B": Box(10, 10, 10)}
parts["A"] = parts["A"].moved(__import__("build123d").Location((30, 20, 5)))        # base: 0..60 x 0..40 x 0..10 (corner (0, 0, 0))
parts["B"] = parts["B"].moved(__import__("build123d").Location((5, 5, 5)))          # block: 0..10 x 0..10 x 0..10 (corner (0, 0, 0))
R = lambda c, k, r=None: {"c": c if isinstance(c, str) else c["id"], "k": k, "r": r}
ORIGIN = lambda c: R(c, "origin")


def fresh():
    a = am.Assembly()
    a.solid_fn = lambda c: parts[c["path"]]
    base = a.add_component("A", fixed=True)
    b1 = a.add_component("B", pos=(-30, 10, 0))
    b2 = a.add_component("B", pos=(60, 40, 0))
    return a, W(a), base, b1, b2


def corner(a, cid):
    """World position of the component's origin (the corner (0, 0, 0) of its part), whatever kind of component it is."""
    R_, t = a.pose(a.comp(cid))
    return np.array(t)


def add_pattern(a, kind, seeds, **kw):
    p = {"id": a.next_id("P"), "type": kind, "seeds": list(seeds), "name": {"linear": "LPat", "mirror": "Mir", "circular": "CPat"}[kind]}
    if kind == "linear":
        p.update(dir1="X", n1=3, s1=50.0, two=False)
    elif kind == "mirror":
        p.update(plane="Right")
    p.update(kw)
    a.patterns.append(p)
    return p


# ------------------------------------------------------------------------------------------------ 1. a copy is where the pattern put it
a, w, base, b1, b2 = fresh()
P1 = add_pattern(a, "linear", [b1["id"]])
w.refresh()
ids = [c["id"] for c in a.components if c.get("derived")]
ok(ids == ["P1.C2.0", "P1.C2.1"], f"a linear pattern of 3 makes two copies {ids}")
c0, c1 = a.comp("P1.C2.0"), a.comp("P1.C2.1")
ok(np.allclose(corner(a, "P1.C2.0"), [20, 10, 0]) and np.allclose(corner(a, "P1.C2.1"), [70, 10, 0]), "a copy's pose is its matrix: x = 20 and 70 (the source is at -30)")
ok(c1["derived"].get("X") is not None and np.allclose(np.array(c1["derived"]["X"])[:3, 3], [100, 0, 0]), "the copy remembers the transform the pattern gave it")
ok(a.root(c1)["id"] == "C2" and a.driver("P1.C2.1") == "C2" and a.driver("C3") == "C3" and a.driver("@") == "@", "root / driver: a copy leads to its source, anything else to itself")

# ------------------------------------------------------------------------------------------------ 2. a mate to a copy places the part ON the copy
m = a.add_mate("coincident", [ORIGIN(c1), ORIGIN(b2)])
a.prepare(m)
ok(a.solve() and a.status[m["id"]] == "ok", f"coincident: a point of the second copy with a point of the floating block: {a.status}")
w.refresh()
ok(np.allclose(corner(a, "C3"), corner(a, "P1.C2.1"), atol=1e-4) and np.linalg.norm(corner(a, "C3")) > 10,
   f"both float: the block and the copy meet (the source and so the row moved too), not at the world origin {np.round(corner(a, 'C3'), 3)}")
b1["fixed"] = True
b1["pos"] = [-30, 10, 0]
w.refresh()
a.solve()
ok(np.allclose(corner(a, "C3"), [70, 10, 0], atol=1e-4), f"the source fixed: the floating block went to the COPY (70, 10, 0), not to the origin {np.round(corner(a, 'C3'), 3)}")
b1["pos"] = [-30, 30, 0]
w.refresh()
a.solve()
ok(np.allclose(corner(a, "C3"), [70, 30, 0], atol=1e-4), f"the source moved: the copy moved and the block stayed on it {np.round(corner(a, 'C3'), 3)}")

# ------------------------------------------------------------------------------------------------ 3. a mate between a copy and a fixed part moves the SOURCE
a, w, base, b1, b2 = fresh()
add_pattern(a, "linear", [b1["id"]])
w.refresh()
m = a.add_mate("coincident", [ORIGIN("P1.C2.1"), R(base, "origin")])           # the second copy's corner onto the base's corner (0, 0, 0)
a.prepare(m)
ok(a.solve(), f"coincident: a copy with a fixed part {a.status}")
ok(np.allclose(corner(a, "C2"), [-100, 0, 0], atol=1e-4), f"... the source moved so that the copy sits there (source at x = -100) {np.round(corner(a, 'C2'), 3)}")
w.refresh()
ok(np.allclose(corner(a, "P1.C2.1"), [0, 0, 0], atol=1e-4) and np.allclose(corner(a, "P1.C2.0"), [-50, 0, 0], atol=1e-4), "... and the whole row followed")
ok(a.drv_ids(m) == {"C2", "C1"}, "the mate moves the source, not the copy")
ok(a.dof.get("C2") is not None and a.dof["C2"] < 6, f"the source's degrees of freedom count the mate on its copy ({a.dof.get('C2')})")

# ------------------------------------------------------------------------------------------------ 4. Symmetric on a copy (the Symmetric mate itself is unchanged)
a, w, base, b1, b2 = fresh()
b1["fixed"] = True
add_pattern(a, "linear", [b1["id"]])
w.refresh()
m = a.add_mate("symmetric", [ORIGIN("P1.C2.0"), ORIGIN(b2), {"c": "@", "k": "plane", "r": {"n": "Right"}}])
a.prepare(m)
ok(a.solve(), f"symmetric: a point of a copy and a point of the floating block about the Right plane {a.status}")
ok(np.allclose(corner(a, "C3"), [-20, 10, 0], atol=1e-4), f"... the block went to the mirror of the copy (copy at x = 20 -> block at x = -20) {np.round(corner(a, 'C3'), 3)}")

# ------------------------------------------------------------------------------------------------ 5. a copy of a copy
a, w, base, b1, b2 = fresh()
P1 = add_pattern(a, "linear", [b1["id"]])                                       # P1: copies at x = 20, 70
P2 = add_pattern(a, "mirror", ["C2", "P1.C2.0", "P1.C2.1"])                     # P2: the source and both copies mirrored about the Right plane
w.refresh()
ids = sorted(c["id"] for c in a.components if c.get("derived"))
ok(ids == ["P1.C2.0", "P1.C2.1", "P2.C2.0", "P2.P1.C2.0.0", "P2.P1.C2.1.0"], f"a mirror of a source and the copies of a row: copies of copies are made {ids}")
mm = np.array(a.comp("P2.P1.C2.1.0")["M"])
ok(np.allclose(mm[:3, :3], np.diag([-1, 1, 1])) and np.allclose(mm[:3, 3], [-70, 10, 0]), "the mirror of the second copy is the reflection of it (x = -70, a reflection)")
ok(a.root(a.comp("P2.P1.C2.1.0"))["id"] == "C2" and a.driver("P2.P1.C2.1.0") == "C2", "a copy of a copy leads back to the first source")
order = [c["id"] for c in a.components if c.get("derived")]
ok(order.index("P1.C2.1") < order.index("P2.P1.C2.1.0"), "the row is built before its mirror")
# the order patterns are listed in does not matter
a.patterns.reverse()
w.refresh()
ok(sorted(c["id"] for c in a.components if c.get("derived")) == ids, "the same copies when the mirror comes before the row in the list")
# a source that moves carries both generations
b1["pos"] = [-25, 10, 0]
w.refresh()
ok(np.allclose(corner(a, "P2.P1.C2.1.0"), [-75, 10, 0]) and np.allclose(corner(a, "P2.C2.0"), [25, 10, 0]), "the source moved 5: the copies of copies moved with it")
# a mate on a copy of a copy
b2["fixed"] = False
b1["fixed"] = True
m = a.add_mate("coincident", [ORIGIN("P2.P1.C2.1.0"), ORIGIN(b2)])
a.prepare(m)
ok(a.solve() and a.status[m["id"]] == "ok" and np.allclose(corner(a, "C3"), [-75, 10, 0], atol=1e-4), f"a mate with a copy of a copy puts the block there {np.round(corner(a, 'C3'), 3)}")
# a lock needs the same hand
b3 = a.add_component("B", pos=(0, 80, 0))
try:
    a.prepare({"id": "x", "type": "lock", "refs": [ORIGIN(b3), ORIGIN("P2.P1.C2.1.0")]})
    ok(False, "a lock with a mirrored copy is refused")
except am.MateError as ex:
    ok("mirrored" in str(ex), f"a lock with a mirrored copy is refused: {ex}")
mlock = a.add_mate("lock", [ORIGIN(b3), ORIGIN("P1.C2.1")])
a.prepare(mlock)
ok(a.solve(), "a lock with a copy of a row (not mirrored) works")
a.mates.remove(mlock)
# a loop: P1 repeating a copy of P2, which is built on P1 - nothing is made for the loop (the editor refuses to build one: see below)
P1["seeds"] = ["C2", "P2.C2.0"]
w.refresh()
ok(not any(c["id"].startswith(("P1.", "P2.")) for c in a.components if c.get("derived")), "a loop between two patterns makes no copies (and does not hang)")
P1["seeds"] = ["C2"]
w.refresh()
ok(len([c for c in a.components if c.get("derived")]) == 5, "... and the loop gone, they are back")

# ------------------------------------------------------------------------------------------------ 6. file round trip: ids are stable
a, w, base, b1, b2 = fresh()
b1["fixed"] = True
add_pattern(a, "linear", [b1["id"]])
add_pattern(a, "mirror", ["C2", "P1.C2.1"])
w.refresh()
m = a.add_mate("coincident", [ORIGIN("P2.P1.C2.1.0"), ORIGIN(b2)])
a.prepare(m)
a.solve()
want = corner(a, "C3")
js = a.to_json()
ok('"derived"' not in js, "the copies are not in the file (they are made from the patterns)")
a2 = am.Assembly.from_json(js)
a2.solid_fn = lambda c: parts[c["path"]]
w2 = W(a2)
w2.refresh()                                                                    # what solve_all does first
ok(a2.comp("P2.P1.C2.1.0") is not None and a2.solve() and all(v == "ok" for v in a2.status.values()), f"opened again: the copies are made and the mate on one holds {a2.status}")
ok(np.allclose(corner(a2, "C3"), want, atol=1e-4), "... the block is where it was")

# ------------------------------------------------------------------------------------------------ 7. suppress and delete take the copies along
a, w, base, b1, b2 = fresh()
b1["fixed"] = True
add_pattern(a, "linear", [b1["id"]])
add_pattern(a, "mirror", ["C2", "P1.C2.1"])
w.refresh()
m = a.add_mate("coincident", [ORIGIN("P1.C2.1"), ORIGIN(b2)])
m2 = a.add_mate("coincident", [ORIGIN("P2.P1.C2.1.0"), ORIGIN(a.add_component("B", pos=(0, 80, 0)))])
a.prepare(m); a.prepare(m2)
dep = a.suppress_closure("pattern", "P1")
ok(("mate", m["id"]) in dep and ("mate", m2["id"]) in dep and ("pattern", "P2") not in dep, f"suppressing the row suppresses the mates on its copies and on the mirror of one (the mirror keeps its other source) {dep}")
dep = a.suppress_closure("comp", "C2")
ok(("pattern", "P1") in dep and ("mate", m["id"]) in dep and ("mate", m2["id"]) in dep, f"suppressing the source suppresses its patterns and the mates on their copies {dep}")
a.set_suppressed("pattern", "P1", True)
w.refresh()
ok(sorted(c["id"] for c in a.components if c.get("derived")) == ["P2.C2.0"], f"with the row suppressed only the mirror of the source is left {[c['id'] for c in a.components if c.get('derived')]}")
ok(a.mate(m["id"])["suppressed"] and a.mate(m2["id"])["suppressed"], "... and the mates on the row's copies are suppressed")
a.set_suppressed("pattern", "P1", False)
w.refresh()
ok(len([c for c in a.components if c.get("derived")]) == 4 and not a.mate(m["id"])["suppressed"], "unsuppressed: the copies and the mates are back")
a.remove_component("C2")
w.refresh()
ok(not [c for c in a.components if c.get("derived")] and a.patterns == [] and a.mates == [], f"deleting the source removes both patterns, all copies and the mates on them ({len(a.patterns)} patterns, {len(a.mates)} mates)")

# ------------------------------------------------------------------------------------------------ 8. the window
import pm_model as pm, sk_tools as sk, gpd_app
tmp = tempfile.mkdtemp()


def make_part(name, rect, depth):
    d = pm.Document(); s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); mdl = d.models[s["id"]]
    sk.add_rect_corner(mdl, rect[0], rect[1]); sk.solve_model(mdl); d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth=str(depth))); d.rebuild()
    p = os.path.join(tmp, name); open(p, "w").write(d.to_json()); return p


pa = make_part("base.gpd", ((0, 0), (60, 40)), 10); pb = make_part("block.gpd", ((0, 0), (10, 10)), 10)
sh = gpd_app.AppShell(); sh.new_assembly()
A = sh.tabs.currentWidget(); A.resize(1200, 800); A.show()
A.insert_files([pa, pb, pb]); A.update_all(fit=True)
app.processEvents()
asm = A.asm
c1_, c2_ = asm.components[1], asm.components[2]
c1_["pos"] = [-30.0, 10.0, 0.0]; c2_["pos"] = [60.0, 40.0, 0.0]; c1_["fixed"] = True
A.sel_comp = c1_["id"]
ap.start(A, "linear")
ok(A.pat["data"]["seeds"] == [c1_["id"]], "Linear Pattern starts with the selected component chosen")
ap.ok(A)
cp = [c["id"] for c in asm.components if c.get("derived")]
ok(len(cp) == 2, f"window: a linear pattern made {cp}")
# a Mirror: choose several components, including a copy, by clicks; a second click removes one
A.sel_comp = None
ap.start(A, "mirror")
ok(A.pat["data"]["seeds"] == [], "Mirror Components starts with nothing chosen when nothing was selected")
A.pat_toggle_comp(c1_["id"]); A.pat_toggle_comp(c2_["id"]); A.pat_toggle_comp(cp[0]); A.pat_toggle_comp(cp[1])
ok(A.pat["data"]["seeds"] == [c1_["id"], c2_["id"], cp[0], cp[1]], f"window: two components and two copies can all be chosen {A.pat['data']['seeds']}")
ok(all(A.pat_marked(x) for x in (c1_["id"], c2_["id"], cp[0], cp[1])) and not A.pat_marked(asm.components[0]["id"]), "the chosen ones are marked (drawn in the selection colour), the others are not")
A.pat_toggle_comp(c2_["id"])
ok(c2_["id"] not in A.pat["data"]["seeds"] and not A.pat_marked(c2_["id"]), "a second click on a chosen component takes it out again")
ok(len([c for c in asm.components if c.get("derived") and c["derived"]["pat"] == A.pat["data"]["id"]]) == 3, "the preview shows the mirror of the three chosen")
# a loop is refused: the row cannot repeat the mirror of its own copy
ap.ok(A)
mid = asm.patterns[1]["id"]
mcopy = next(c["id"] for c in asm.components if c.get("derived") and c["derived"]["pat"] == mid)
ap.edit(A, asm.patterns[0]["id"])
A.pat_toggle_comp(mcopy)
ok(mcopy not in A.pat["data"]["seeds"], "the row cannot repeat a copy of the mirror that is built on the row (a loop): refused")
A.pat_toggle_comp(cp[0])
ok(cp[0] not in A.pat["data"]["seeds"], "... nor its own copy")
ap.cancel(A, quiet=True)
# a mate on a copy, made in the window; Undo and reopening keep it working
A.mate_start()
A.mate_type = "coincident"
ref1 = {"c": cp[1], "k": "origin", "r": None}
ref2 = {"c": c2_["id"], "k": "origin", "r": None}
A.mate_sel = [{"cid": cp[1], "kind": "origin", "label": "Origin", "ref": ref1, "slot": 0}, {"cid": c2_["id"], "kind": "origin", "label": "Origin", "ref": ref2, "slot": 1}]
A.mate_preview()
ok(A.mate_built is not None and not A.mate_error, f"the Mate panel accepts a pick on a copy {A.mate_error!r}")
A.mate_ok()
ok(asm.mates and all(v == "ok" for v in asm.status.values()), f"the mate holds {asm.status}")
ok(np.allclose(asm.pose(asm.comp(c2_["id"]))[1], asm.pose(asm.comp(cp[1]))[1], atol=1e-3), "the block sits on the copy")
ok("fixed, so nothing moves" not in (A.status_text() if hasattr(A, "status_text") else ""), "no 'every component is fixed' warning for a mate with a copy of a movable source")
js = asm.to_json()
A.restore(js, None)
asm = A.asm
ok(all(v == "ok" for v in asm.status.values()) and np.allclose(asm.pose(asm.comp(c2_["id"]))[1], asm.pose(asm.comp(cp[1]))[1], atol=1e-3),
   f"after Undo / reopening the copies are made before the mates are solved: the mate on a copy still holds {asm.status}")

print()
if FAILS:
    print("FAILED:", len(FAILS))
    for f in FAILS:
        print("  -", f)
    sys.stdout.flush()
    os._exit(1)
print("PASS test_asm_pattern_copies")
sys.stdout.flush()
os._exit(0)
