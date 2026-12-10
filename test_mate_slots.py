"""Mate panel: one labelled pick box per item of every mate type, a one-line prompt, and OK that keeps the panel open (OK with nothing picked closes it)."""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import asm_model as am, assembly, gpd_app, mate_slots, pm_model as pm, sk_tools as sk

tmp = tempfile.mkdtemp()
d = pm.Document(); s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
sk.add_rect_corner(m, (0, 0), (10, 10)); sk.solve_model(m); d.store_sketch(s["id"])
d.add(pm.new_feature("extrude", sketch=s["id"], depth="10")); d.rebuild()
pb = os.path.join(tmp, "block.gpd"); open(pb, "w").write(d.to_json())
sh = gpd_app.AppShell([pb]); w = sh.new_assembly(); w.insert_files([pb, pb, pb]); A = w.asm
c0, c1, c2 = A.components[:3]
for c in (c1, c2):
    c["pos"] = [40.0 * (1 + A.components.index(c)), 0.0, 0.0]
w.solve_all()

n_checks = 0
def check(cond, what):
    global n_checks
    n_checks += 1
    assert cond, what

def faces(c):
    fs = w.solid_of(c).faces(); k = range(len(fs))
    return max(k, key=lambda i: fs[i].center().Z), min(k, key=lambda i: fs[i].center().Z)
def fref(c, i):
    return {"c": c["id"], "k": "face", "r": am.face_ref(w.solid_of(c).faces()[i])}
def vref(c, i):
    p = w.solid_of(c).vertices()[i].center(); return {"c": c["id"], "k": "vertex", "r": {"p": [p.X, p.Y, p.Z]}}
def pref(c, name):
    return {"c": c["id"], "k": "plane", "r": {"n": name}}
def wplane(name):
    return {"c": "@", "k": "plane", "r": {"n": name}}
def pick(ref):
    w.add_mate_ref(ref, w.sel_item_from_ref(ref)); app.processEvents()
def boxes():
    return sorted(w.props.findChildren(mate_slots.SlotBox), key=lambda b: b.k)
def bars():
    return w.props.findChildren(mate_slots.PromptBar)
def prompt():
    b = [x for x in bars() if x.tone == "prompt"]; return (b[0].text.text(), b[0].step.text()) if b else None
def done_line():
    b = [x for x in bars() if x.tone == "done"]; return b[0].text.text() if b else None
def active_boxes():
    return [b.k for b in boxes() if b.active]

# ------------------------------------------------------------------------------------------------ the boxes of every type
w.mate_start(); check(w.mode == "mate", "Mate starts")
check([b.label for b in boxes()] == ["First item", "Second item"], "before a type is chosen: two boxes")
check(prompt() == ("Pick the first item", "1 of 2"), prompt())
check(active_boxes() == [0] and not any(b.filled for b in boxes()), "the first empty box waits for the pick")
check(all(b.value.text() == b.hint and b.hint for b in boxes()), "an empty box shows a hint")
for ty in am.TYPES:
    w.set_mate_type(ty); infos = mate_slots.slots_for(ty)
    check(ty in mate_slots.SLOTS, f"{ty} has its boxes defined")
    check([b.label for b in boxes()] == [i[0] for i in infos] and len(boxes()) == (3 if ty == "symmetric" else 2), (ty, [b.label for b in boxes()]))
    check(w.mate_needed() == len(infos), ty)
    check(prompt()[0] == "Pick the " + infos[0][0].lower(), (ty, prompt()))
check([b.label for b in boxes()] == ["First item", "Second item", "Mirror plane"], "Symmetric: two items, then the mirror plane")
check(boxes()[2].hint == "click a plane or flat face", "the mirror plane box says what to click")
w.set_mate_type("concentric")
check([b.label for b in boxes()] == ["First cylinder or circle", "Second cylinder or circle"], "Concentric asks for cylinders or circles")
w.set_mate_type("lock"); check([b.label for b in boxes()] == ["First component", "Second component"], "Lock asks for components")

# ------------------------------------------------------------------------------------------------ picking fills the boxes in order
w.mate_cancel(quiet=True)
t0, b1 = faces(c0)[0], faces(c1)[1]
w.mate_start()
pick(fref(c0, t0))
check(boxes()[0].filled and not boxes()[1].filled and boxes()[0].text.startswith("Face<"), "the first pick fills the first box")
check(prompt() == ("Pick the second item", "2 of 2") and active_boxes() == [1], prompt())
check(w.mate_type is None, "one pick does not choose a type")
pick(fref(c1, b1))
check(all(b.filled for b in boxes()) and w.mate_type == "coincident", "two picks: both boxes full, Coincident chosen")
check(prompt() == ("Press OK to add the mate", "") and active_boxes() == [], prompt())
check([s["slot"] for s in w.mate_sel] == [0, 1], "each pick knows its box")
check(not w.mate_error and w.mate_built is not None, w.mate_error)
# a third click replaces the last box
b2 = faces(c2)[1]
pick(fref(c2, b2))
check(len(w.mate_sel) == 2 and w.mate_sel[1]["ref"]["c"] == c2["id"] and w.mate_sel[0]["ref"]["c"] == c0["id"], "a third pick replaces the last box")
# clicking a picked item again drops it
pick(fref(c2, b2))
check(len(w.mate_sel) == 1 and not boxes()[1].filled and active_boxes() == [1], "clicking a picked item again empties its box")
pick(fref(c1, b1))
# the x of a box drops its pick and the box waits for the next one
boxes()[0].drop.click(); app.processEvents()
check([b.filled for b in boxes()] == [False, True] and active_boxes() == [0], "the x empties that box and it becomes the active one")
check(w.mate_built is None and prompt() == ("Pick the first item", "1 of 2"), prompt())
pick(fref(c0, t0))
check([s["slot"] for s in w.mate_sel] == [0, 1] and w.mate_sel[0]["ref"]["c"] == c0["id"], "the next pick refills the emptied box")
# clicking a filled box makes it the one the next pick replaces
QTest.mouseClick(boxes()[0].frame, Qt.MouseButton.LeftButton); app.processEvents()
check(active_boxes() == [0] and prompt() == ("Pick the first item", "1 of 2") and boxes()[0].filled, "a click on a box makes it the active one")
alt = faces(c2)[0]
pick(fref(c2, alt))
check(w.mate_sel[0]["ref"]["c"] == c2["id"] and w.mate_sel[1]["ref"]["c"] == c1["id"], "the pick went into the box that was clicked")
w.mate_clear(); app.processEvents()
check(not w.mate_sel and not any(b.filled for b in boxes()) and w.mate_type == "coincident", "Clear picks empties the boxes and keeps the type")

# ------------------------------------------------------------------------------------------------ Symmetric: the third box
w.mate_cancel(quiet=True)
c0["fixed"] = False
vs = [v.center() for v in w.solid_of(c0).vertices()]
V0 = min(range(len(vs)), key=lambda i: vs[i].X + vs[i].Y + vs[i].Z); V1 = max(range(len(vs)), key=lambda i: vs[i].X + vs[i].Y + vs[i].Z)     # opposite corners
w.mate_start(); w.set_mate_type("symmetric")
pick(vref(c0, V0)); pick(vref(c0, V1))
check(prompt() == ("Pick the mirror plane", "3 of 3") and active_boxes() == [2], prompt())
check(w.mate_built is None, "two picks are not enough for Symmetric")
w.say("")
w.mate_ok()
check(w.mode == "mate" and len(A.mates) == 0 and "mirror plane" in w.statusBar().currentMessage(), "OK with a box still empty adds nothing and says what is missing")
pick(wplane("Front"))
check(all(b.filled for b in boxes()) and [s["slot"] for s in w.mate_sel] == [0, 1, 2] and not w.mate_error, w.mate_error)
check(boxes()[2].text.startswith("Front Plane<Assembly>"), boxes()[2].text)
# emptying the middle box leaves a hole: the mirror plane stays the third
boxes()[1].drop.click(); app.processEvents()
check([b.filled for b in boxes()] == [True, False, True] and active_boxes() == [1] and w.mate_built is None, "a hole in the middle: the plane stays in the third box")
pick(vref(c0, V1))
check(all(b.filled for b in boxes()) and w.mate_sel[2]["ref"]["c"] == "@", "the hole is refilled, the plane did not move")
# fewer boxes: the mirror plane goes
w.set_mate_type("coincident")
check(len(boxes()) == 2 and [s["slot"] for s in w.mate_sel] == [0, 1], "Symmetric -> Coincident: the mirror plane pick is dropped")
w.set_mate_type("symmetric")
check(len(boxes()) == 3 and [b.filled for b in boxes()] == [True, True, False] and active_boxes() == [2], "Coincident -> Symmetric: the two picks stay, the plane box waits")
pick(wplane("Front"))
pos0 = list(w.mate_pre[c0["id"]][0])            # where it was before the preview moved it
w.mate_ok()
check(len(A.mates) == 1 and A.mates[0]["type"] == "symmetric", "the symmetric mate was added")
check(max(abs(a - b) for a, b in zip(c0["pos"], pos0)) > 1.0, ("the mate moved the component", pos0, c0["pos"]))
check(w.mode == "mate" and not w.mate_sel and w.mate_type == "symmetric", "OK keeps Mate open, same type, empty boxes")
w.mate_ok()
check(w.mode is None and w.mate_sel == [] and w.mate_type is None, "OK with nothing picked closes the panel")
A.mates.clear(); c0["fixed"] = True
for i, c in enumerate((c0, c1, c2)):
    c["pos"], c["rv"] = [40.0 * (1 + i) if i else 0.0, 0.0, 0.0], [0.0, 0.0, 0.0]          # the parts back where they started
w.solve_all()

# ------------------------------------------------------------------------------------------------ OK keeps the panel open
z_before = c1["pos"][2]
w.mate_start()
pick(fref(c0, t0)); pick(fref(c1, b1))
w.mate_ok()
check(w.mode == "mate" and len(A.mates) == 1 and A.mates[0]["type"] == "coincident", "OK added the mate and Mate is still open")
check(not w.mate_sel and w.mate_type == "coincident" and not w.mate_opts, "same type, picks gone")
check(done_line() == "✔  Coincident mate added", done_line())
check(prompt() == ("Pick the first item", "1 of 2") and active_boxes() == [0] and not any(b.filled for b in boxes()), prompt())
check(w.left.currentIndex() == 1, "the panel is still the one showing")
check([b.isChecked() for b in w.props.findChildren(assembly.QPushButton) if b.text().strip() == "Coincident"] == [True], "the type button is still pressed")
check(abs(c1["pos"][2] - 10.0) < 1e-3 and abs(c1["pos"][2] - z_before) > 1.0, ("the mate placed the component", c1["pos"]))
check(w.mate_pre[c1["id"]][0][2] == c1["pos"][2], "the next mate starts from where this one left the parts")
check("Pick items for another mate" in w.statusBar().currentMessage(), w.statusBar().currentMessage())
# a second mate in the same session, on the third component
t1, b2 = faces(c1)[0], faces(c2)[1]
pick(fref(c1, t1))
check(done_line() is None, "the green line goes with the next pick")
pick(fref(c2, b2))
w.mate_ok()
check(len(A.mates) == 2 and abs(c2["pos"][2] - 20.0) < 1e-3 and w.mode == "mate", ("second mate", c2["pos"]))
check(A.mates[1]["id"] != A.mates[0]["id"], "each mate has its own id")
# OK with one pick only: nothing added, the panel stays
pick(fref(c0, t0))
w.mate_ok()
check(len(A.mates) == 2 and w.mode == "mate" and len(w.mate_sel) == 1, "OK with an incomplete mate adds nothing and stays open")
# Cancel drops only the mate being built
pick(fref(c2, b2))
w.mate_preview()
w.mate_cancel()
check(w.mode is None and len(A.mates) == 2, "Cancel closes the panel, the mates already added stay")
check(abs(c1["pos"][2] - 10.0) < 1e-3 and abs(c2["pos"][2] - 20.0) < 1e-3, "and the parts are where the added mates hold them")
# OK on an empty panel closes it
w.mate_start(); w.mate_ok()
check(w.mode is None and w.left.currentIndex() == 0, "OK with nothing picked closes the panel and shows the tree")
check(w.statusBar().currentMessage() == "Mate closed.", w.statusBar().currentMessage())
check(w.mate_pre is None and w.mate_done == "", "nothing is left over")
# undo while the panel is open takes back the last mate and closes the panel
A.mates.clear(); c1["pos"] = [40.0, 0.0, 0.0]; c2["pos"] = [80.0, 0.0, 0.0]; w.solve_all()
w.mate_start(); pick(fref(c0, t0)); pick(fref(c1, b1)); w.mate_ok()
check(w.mode == "mate" and len(w.asm.mates) == 1 and abs(c1["pos"][2] - 10.0) < 1e-3, "one mate added with the panel open")
w.do_undo(); A = w.asm; c0, c1, c2 = A.components[:3]
check(w.mode is None and len(A.mates) == 0 and not w.mate_sel and w.mate_pre is None, "Undo with the panel open: the mate is gone and the panel closes")
check(abs(c1["pos"][2]) < 1e-3 and abs(c1["pos"][0] - 40.0) < 1e-3, ("the part is back", c1["pos"]))
check(w.left.currentIndex() == 0, "and the tree shows again")

# ------------------------------------------------------------------------------------------------ Distance and Angle: the value stays under the boxes
w.mate_start(); w.set_mate_type("distance")
pick(fref(c0, faces(c0)[0])); pick(fref(c1, faces(c1)[1]))
check(prompt() == ("Set the distance, then press OK", ""), prompt())
check(len(boxes()) == 2 and w.props.findChildren(assembly.QLineEdit), "Distance: two boxes and the number box")
w.mate_opts["value"] = 5.0; w.mate_preview()
w.mate_ok()
check(w.mode == "mate" and len(A.mates) == 1 and A.mates[0]["type"] == "distance" and abs(A.mates[0]["value"] - 5.0) < 1e-6, "a Distance mate added from the panel")
check(w.mate_opts == {}, "the next mate starts without the old value")
w.set_mate_type("angle")
pick(fref(c0, faces(c0)[0])); pick(fref(c2, faces(c2)[1]))
check(prompt() == ("Set the angle, then press OK", ""), prompt())
w.mate_cancel(quiet=True)

# ------------------------------------------------------------------------------------------------ editing a mate: boxes filled, OK saves and closes
mid = A.mates[0]["id"]
w.mate_edit_start(mid)
check(w.mode == "mate" and len(boxes()) == 2 and all(b.filled for b in boxes()) and w.mate_type == "distance", "Edit: the boxes hold the mate's picks")
check([s["slot"] for s in w.mate_sel] == [0, 1] and active_boxes() == [], "Edit: nothing waits for a pick")
w.mate_ok()
check(w.mode is None and len(A.mates) == 1 and A.mates[0]["id"] == mid, "Edit: OK saves and closes the panel")
w.mate_edit_start(mid); boxes()[1].drop.click(); app.processEvents()
check(w.mate_built is None and active_boxes() == [1], "Edit: dropping a pick leaves its box waiting")
w.mate_ok()
check(w.mode == "mate" and len(A.mates) == 0, "Edit with a box empty: OK does not close, the mate is still out of the list")
w.mate_cancel(quiet=True)
check(len(A.mates) == 1 and A.mates[0]["id"] == mid, "Edit cancelled: the mate is back")

# ------------------------------------------------------------------------------------------------ the buttons say what they do
w.mate_start()
tips = {b.text().strip(): b.toolTip() for b in w.props.findChildren(assembly.QPushButton)}
ok_tip = [t for k, t in tips.items() if k.endswith("OK")][0]
check("closes the panel" in ok_tip and "keep picking" in ok_tip, tips)
w.mate_cancel(quiet=True)

print(f"OK mate slots ({n_checks} checks)")
os._exit(0)
