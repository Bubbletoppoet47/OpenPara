"""The Fencing window: the input in the 3D view, clicks that pick the plane and the boundary (a face, edges, the tubes of a frame), the boxes of a panel, several panels,
Undo-free editing, the output assembly saved as a file, the project folder saved and opened again."""
import os as _o, sys as _s
_s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "addons_src", "fence"))
import faulthandler; faulthandler.dump_traceback_later(60, exit=True)
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import json, tempfile
import numpy as np
from PyQt6.QtWidgets import QApplication, QLineEdit, QPushButton
app = QApplication([])
import ext, fence_ext, fence_core as fc, fence_tab as ft
import asm_model as am
import exchange
import pm_model as pm
fence_ext.register(ext)


def ok(c, m):
    print(("  ok   " if c else "  FAIL ") + m)
    assert c, m


def part_text(solid, name):
    d = pm.Document()
    d.add(pm.new_feature("imported", brep=exchange.pack(solid), source=name + ".step"))
    return d.to_json()


def seg_click(tab, label, value):
    for b in tab.box.findChildren(QPushButton):
        if b.property("value") == value:
            b.click()
            return
    raise AssertionError((label, value))


def edit(tab, key, text):
    for e in tab.box.findChildren(QLineEdit):
        if e.property("key") == key:
            e.setText(text)
            e.editingFinished.emit()
            return
    raise AssertionError(key)


from build123d import Box
t = ft.FenceTab()
ok(t.scene is None and not t.btn_add.isEnabled() and "No input" in t.lbl_input.text(), "a new window asks for the input first")
ok(t.pick_at((0, 0, 5)) is False, "a click does nothing without an input")
t.set_source_text(part_text(Box(600, 400, 10), "plate"), "plate", "part")
ok(t.scene is not None and len(t.scene.bodies) == 1 and "plate" in t.lbl_input.text() and t.btn_add.isEnabled(), f"the input is loaded: '{t.lbl_input.text()}'")
pn = t.add_panel()
ok(t.slot == "plane" and t.sel == pn["id"] and t.lst.count() == 1, "adding a panel makes the Plane box wait for a click")
ok(t.view.plotter is not None, "the 3D view started")
ok(t.pick_at((0, 0, 5)) and pn["pick"]["plane"]["k"] == "face" and t.slot == "bnd", "a click on the top face picks the plane")
ok(t.pick_at((0, 0, -5)) is True and len(pn["pick"]["bnd"]) == 1, "the next click (on the bottom face) is a boundary pick")
pn["pick"]["bnd"] = []
for pt in ((299.5, 0, 5), (-299.5, 0, 5), (0, 199.5, 5)):
    t.pick_at(pt)
ok(len(pn["pick"]["bnd"]) == 3 and all(s["k"] == "edge" for s in pn["pick"]["bnd"]) and t.errors.get(pn["id"]), f"three edges picked: {t.errors.get(pn['id'])}")
t.pick_at((0, 199.5, 5))
ok(len(pn["pick"]["bnd"]) == 2, "a click on a picked edge again takes it out")
t.pick_at((0, 199.5, 5))
t.pick_at((0, -199.5, 5))
ok(len(pn["pick"]["bnd"]) == 4 and pn["id"] not in t.errors and abs(t.built[pn["id"]]["mesh"]["stats"]["area"] - 240000) < 1e-3, "four edges close up: the mesh is made")
ok("wires" in t.lst.item(0).text() and "Mesh area" in "".join(l.text() for l in t.calc.parent().findChildren(__import__("PyQt6.QtWidgets", fromlist=["QLabel"]).QLabel)), "the list and the Calculated box show the numbers")
edit(t, "mesh", "50"); edit(t, "wire", "3")
seg_click(t, "Pattern", "welded")
ok(pn["params"]["pattern"] == "welded" and pn["params"]["mesh"] == "50" and t.built[pn["id"]]["mesh"]["stats"]["pieces"] == 20, f"welded 50 mm: {t.built[pn['id']]['mesh']['stats']['pieces']} wires (a 600 x 400 panel)")
edit(t, "offset", "20")
ok(abs(t.built[pn["id"]]["mesh"]["stats"]["area"] - 560 * 360) < 1e-3, "an offset of 20 inward")
edit(t, "offset", "0")
edit(t, "mesh", "0")
ok(pn["id"] in t.errors and "mesh size" in t.errors[pn["id"]] and t.built[pn["id"]] is None, "a mesh size of 0 is reported: " + t.errors[pn["id"]])
edit(t, "mesh", "50")
ok(pn["id"] not in t.errors, "and put right again")
# a plane of the assembly, a second panel
t.pick_base_plane("Front")
ok(pn["pick"]["plane"] == {"k": "base", "n": "Front"} and pn["id"] in t.errors, "the plane can be a plane of the assembly (the edges no longer lie in it, so the area does not close)")
pn["pick"]["plane"] = fc.face_pick(t.scene.bodies[0], max(t.scene.bodies[0].solid.faces(), key=lambda f: f.center().Z))
t.changed(structural=True)
p2 = t.add_panel()
ok(t.sel == p2["id"] and t.slot == "plane" and t.lst.count() == 2 and fc.waiting(p2), "a second panel waits for its picks")
t.pick_at((0, 0, 5)); t.pick_at((0, 0, 5))
ok(len(p2["pick"]["bnd"]) == 1 and p2["pick"]["bnd"][0]["k"] == "face" and abs(t.built[p2["id"]]["mesh"]["stats"]["area"] - 240000) < 1e-3, "a click on the flat face itself is the boundary")
t.lst.setCurrentRow(0)
ok(t.sel == pn["id"], "choosing a panel in the list selects it")
t.remove_panel()
ok(t.sel == p2["id"] and len(t.p["panels"]) == 1 and pn["id"] not in t.built, "a panel can be removed")
t.pick_at((0, 0, 5))
# ---- the output
seg_click(t, "Output", "only")
ok(t.p["output"]["fence_only"] is True, "Output: fence only")
seg_click(t, "Output", "with")
tmp = tempfile.mkdtemp()
p_out = os.path.join(tmp, "out.gpa")
ok(t.save_assembly(p_out) and os.path.isfile(p_out), "Save assembly writes the output")
oa = am.Assembly.from_json(open(p_out).read())
ok(len(oa.components) == 2 and all(am.is_embedded(c["path"]) for c in oa.components), f"the output has the plate and the panel, everything inside: {[c['name'] for c in oa.components]}")
# ---- the project folder
proj = os.path.join(tmp, "Test.fence")
t.path = proj
ok(t.save() and os.path.isfile(os.path.join(proj, "project.json")), "the project is saved in its folder")
t2 = ft.FenceTab(None, proj)
ok(t2.scene is not None and len(t2.p["panels"]) == 1 and t2.p["panels"][0]["pick"] == t.p["panels"][0]["pick"] and t2.built, "and opened again with its picks")
ok(ft.make_tab(None, proj).title() == "Test", "the tab is named after the folder")
# ---- a frame of tubes: pick the tubes' flat faces (Tube centre)
a = am.Assembly()
for nm, s_, pos in (("T1", Box(600, 40, 40), (300, 20, 20)), ("T2", Box(600, 40, 40), (300, 380, 20)), ("T3", Box(40, 320, 40), (20, 200, 20)), ("T4", Box(40, 320, 40), (580, 200, 20))):
    a.add_component(a.embed_part(nm, "part", json.loads(part_text(s_, nm))), nm, pos=pos, fixed=True)
t3 = ft.FenceTab()
t3.set_source_text(a.to_json(), "frame", "assembly")
q = t3.add_panel()
t3.pick_at((300, 20, 40))
change = t3.change_src
change("centre")
t3.slot = "bnd"
for pt in ((300, 20, 40), (300, 380, 40), (20, 200, 40), (580, 200, 40)):
    t3.pick_at(pt)
ok(len(q["pick"]["bnd"]) == 4 and abs(t3.built[q["id"]]["mesh"]["stats"]["area"] - 560 * 360) < 1.0, f"Tube centre: four tubes' top faces: {t3.built[q['id']]['mesh']['stats']['area']:.0f} = 560 x 360")
ok(not getattr(t3, "last_view_error", None), "the view drew everything: " + str(getattr(t3, "last_view_error", "")))
print("fence tab ok")
