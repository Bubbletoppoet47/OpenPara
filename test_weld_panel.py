"""Weld in the Part window: Tools > Weld, the panel (the UI standard: pick boxes, typed numbers, names-only dropdowns, ticks), the picks that fill it, the travel arrow, the tree icon,
OK and Cancel.  The bead itself is test_weld.py."""
import faulthandler; faulthandler.dump_traceback_later(240, exit=True)
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_NO_UPDATE"] = "1"

from build123d import Box, Pos
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QCheckBox, QComboBox, QLabel, QLineEdit, QPushButton, QSlider, QToolButton

app = QApplication.instance() or QApplication([])
import exchange as ex
import mate_slots
import part_weld
import pm_app
import pm_model as pm
import weld

FAILS = []


def ok(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


def panel(w):
    w.show_props()
    app.processEvents()
    return w.props_lay.parentWidget()


def boxes(pw):
    return [b for b in pw.findChildren(mate_slots.SlotBox)]


def labels(pw):
    return [x.text() for x in pw.findChildren(QLabel)]


w = pm_app.MainWindow()
w.new_doc()
d = w.doc
S = Pos(0, 0, -5) * Box(120, 120, 10) + Pos(0, 0, 25) * Box(10, 60, 50)
d.add(pm.new_feature("imported", brep=ex.pack(S), source="t.step", name="T"))
d.rebuild()
w.update_all()

print("the entry: Tools > Weld, with its icon; the row in the tree has one too")
tools = next(b for b in w.ribbon.findChildren(QToolButton) if b.text().replace("\n", " ").strip() == "Tools" and b.menu() is not None)
acts = tools.menu().actions()
ok("Weld" in [a.text() for a in acts], f"the Tools menu: {[a.text() for a in acts]}")
ok(not next(a for a in acts if a.text() == "Weld").icon().isNull(), "the Weld entry has its icon")
import icon_set
ok(icon_set.for_feature("weld") is not None and not icon_set.for_feature("weld").isNull(), "the weld has a tree icon")

print("Tools > Weld adds the feature and waits for the edge")
w.command("weld")
f = d.features[-1]
ok(f["kind"] == "weld" and f["name"] == "Weld1", f"the feature is {f['name']}")
ok(w.weld_slot == "edge" and w.left.currentIndex() == 1, "the edge box waits for the click; the panel is open")
ok(part_weld.waiting(d.status[f["id"]]), f"not an error, a hint: {d.status[f['id']]}")
pw = panel(w)
bs = boxes(pw)
ok([b.k for b in bs] == ["edge", "face1", "face2", "split", "ref"], f"the pick boxes: {[b.k for b in bs]}")
ok("Click the edge the weld goes along" in " ".join(labels(pw)) and "1 of 3" in labels(pw), "the prompt line and the step")
ok(not any("c00000" in (x.styleSheet() or "") for x in pw.findChildren(QLabel)), "no red error before the edge is picked")

print("give it an edge: the bead builds, the faces and the angle are filled in from the edge")
s0 = w.pick_solid()
e = next(x for x in s0.edges() if abs(x.center().Z) < 1e-6 and x.length > 50 and abs(x.center().X - 5) < 1e-6)
f["edges"] = [d.edge_ref(e, s0)]
f["auto"] = False
w.update_all(keep_props=True)
ok(d.status[f["id"]] == "ok", f"built: {d.status[f['id']]}")
pw = panel(w)
ok(any(t.startswith("Angle between the faces: 90") for t in labels(pw)), "the angle between the faces is shown")
ok(all(b.filled for b in boxes(pw) if b.k in ("edge", "face1", "face2")), "edge, face 1 and face 2 are filled")
ok(not pw.findChildren(QSlider), "no sliders: the numbers are typed")
combos = {c.currentText(): [c.itemText(i) for i in range(c.count())] for c in pw.findChildren(QComboBox)}
ok(weld.PROFILES in combos.values() and weld.WAVE_NAMES in combos.values(), "the profile and the waveform are dropdowns of names only")
ticks = [c.text() for c in pw.findChildren(QCheckBox)]
ok(ticks == ["Auto closed loop", "Taper start", "Taper end", "Reverse direction"], f"the ticks: {ticks}")

print("the numbers are applied when the box is left, not while typing")
pitch = next(x for x in pw.findChildren(QLineEdit) if x.text() == "2")
pitch.setText("3")
pitch.textEdited.emit("3")
app.processEvents()
ok(f["pitch"] == "2", "typing alone changes nothing (a weld takes seconds to build)")
pitch.editingFinished.emit()
app.processEvents()
ok(f["pitch"] == "3" and d.status[f["id"]] == "ok", "leaving the box applies it")

print("Reverse direction turns the travel arrow")
a0 = d.ext_out[f["id"]]["arrows"][0][1]
rev = next(c for c in panel(w).findChildren(QCheckBox) if c.text() == "Reverse direction")
rev.setChecked(True)
app.processEvents()
a1 = d.ext_out[f["id"]]["arrows"][0][1]
ok(f["reverse"] is True and abs(a0[1] + a1[1]) < 1e-9 and abs(a0[1]) > 0.5, f"the arrow turned round {tuple(round(v, 2) for v in a0)} -> {tuple(round(v, 2) for v in a1)}")
next(c for c in panel(w).findChildren(QCheckBox) if c.text() == "Reverse direction").setChecked(False)

print("the split: Point, Plane, Equal parts")
seg = {b.text(): b for b in panel(w).findChildren(QPushButton)}
ok(set(["Point", "Plane", "Equal parts"]) <= set(seg), "three modes")
seg["Equal parts"].click()
app.processEvents()
ok(f["split_mode"] == "equal", "equal parts")
eq = next(x for x in panel(w).findChildren(QLineEdit) if x.text() == "2")
eq.setText("3")
eq.editingFinished.emit()
app.processEvents()
ok(d.status[f["id"]] == "ok" and d.ext_out[f["id"]]["segments"] == 3, f"3 runs: {d.ext_out[f['id']]['segments']}")
ok(any(t.startswith("3 runs, about 20.0") for t in labels(panel(w))), "the caption says so")
{b.text(): b for b in panel(w).findChildren(QPushButton)}["Plane"].click()
app.processEvents()
w.weld_slot = "split"
ok(w.weld_pick_tree("plane", "Front") is True and f["splits"] and f["splits"][-1]["k"] == "plane", "a base plane from the small tree is a split")
f["splits"] = []
f["split_mode"] = "point"
w.update_all(keep_props=True)

print("the reference takes a plane from the small tree, then the slot goes back to the edge")
w.weld_slot = "ref"
ok(w.weld_pick_tree("plane", "Right") is True and f["refdir"] == {"k": "plane", "spec": {"base": "Right"}}, "a plane is the reference")
ok(w.weld_slot == "edge", "back to the edge box")
ok(d.status[f["id"]] == "ok", "still builds")
w.weld_slot = "edge"
ok(w.weld_pick_tree("plane", "Right") is False, "the edge box does not take a plane")
f["refdir"] = None

print("the wave window draws every waveform, reversed or not, with and without the tapers")
for name in weld.WAVE_NAMES:
    for rv in (False, True):
        f["wave"], f["reverse"] = name, rv
        win = part_weld.WaveWindow(f, d.num)
        win.resize(280, win.HEIGHT)
        img = win.grab().toImage()
        ok(not img.isNull() and img.width() >= 200, f"{name}{' (reversed)' if rv else ''}")
f["wave"], f["reverse"] = "Sine", False

print("a round (past 180 degrees) has no ripple and says so")
d2 = pm.Document()
d2.add(pm.new_feature("imported", brep=ex.pack(Box(60, 60, 40)), source="b.step", name="B"))
d2.rebuild()
w.doc = d2
w.update_all()
w.command("weld")
g = d2.features[-1]
b0 = w.pick_solid()
oe = next(x for x in b0.edges() if abs(x.center().X - 30) < 1e-6 and abs(x.center().Y - 30) < 1e-6)
g["edges"] = [d2.edge_ref(oe, b0)]
g["auto"] = False
w.update_all(keep_props=True)
pw2 = panel(w)
ok(d2.status[g["id"]] == "ok" and d2.ext_out[g["id"]]["kind"] == "round", f"an outside corner: {d2.status[g['id']]}")
ok(any("past 180" in t for t in labels(pw2)), "the angle line says it is a round")
cb = [c for c in pw2.findChildren(QComboBox)]
ok(any(c.count() == 1 and c.itemText(0) == part_weld.ROUND_NAME and not c.isEnabled() for c in cb), "the profile reads Round (corner), greyed")
ok("Ripple" not in labels(pw2), "no ripple settings")

print("OK keeps the weld, Cancel takes it back")
w.pm_ok()
ok(w.left.currentIndex() == 0 and any(x["kind"] == "weld" for x in d2.features), "OK")
w.command("weld")
n = len(w.doc.features)
w.pm_cancel()
ok(len(w.doc.features) == n - 1 and w.left.currentIndex() == 0, "Cancel: the new weld is gone")

print("\n" + ("ALL OK" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}"))
raise SystemExit(1 if FAILS else 0)
