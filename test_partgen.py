"""Part Generator: the panel in the left column of the Part window, the single feature it makes, reopening it to edit, Cancel, save / load."""
import os as _o, sys as _s
_s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "addons_src", "partgen"))
import ext, partgen_ext; partgen_ext.register(ext)          # the Part Generator add-on, straight from its source folder
import faulthandler; faulthandler.dump_traceback_later(240, exit=True)
import math
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtWidgets import QApplication, QComboBox, QFormLayout, QLabel, QPushButton, QToolButton
app = QApplication([])
import gears, partgen, partgen_panel, pm_app, pm_model as pm, part_preview as pp


def ok(c, m):
    print(("  ok   " if c else "  FAIL ") + m)
    assert c, m


w = pm_app.MainWindow(); w.new_doc(); d = w.doc
tools = next((b for b in w.ribbon.findChildren(QToolButton) if b.text().strip() == "Tools"), None)
ok(tools is not None and tools.menu() is not None and "Part Generator" in [a.text() for a in tools.menu().actions()], "Part Generator is an entry of the Tools drop-down of the ribbon")


def forms():
    return w.props.findChildren(QFormLayout)


def field(label):
    """The box of the panel that has this label (the whole label, or - for a length, which shows its unit - the start of it)."""
    best = None
    for lay in forms():
        for i in range(lay.rowCount()):
            li, fi = lay.itemAt(i, QFormLayout.ItemRole.LabelRole), lay.itemAt(i, QFormLayout.ItemRole.FieldRole)
            if li is None or fi is None or not isinstance(li.widget(), QLabel):
                continue
            t = li.widget().text()
            if t == label:
                return fi.widget()
            if best is None and t.startswith(label + " ("):
                best = fi.widget()
    return best


def reads():
    """{label: text} of the numbers worked out (the labels of the Calculated block)."""
    out = {}
    for lay in forms():
        for i in range(lay.rowCount()):
            li, fi = lay.itemAt(i, QFormLayout.ItemRole.LabelRole), lay.itemAt(i, QFormLayout.ItemRole.FieldRole)
            if li is not None and fi is not None and isinstance(li.widget(), QLabel) and isinstance(fi.widget(), QLabel):
                out[li.widget().text()] = fi.widget().text()
    return out


def put(label, text):
    e = field(label)
    e.setText(text)
    e.textEdited.emit(text)
    e.editingFinished.emit()


def pick_combo(label, data):
    cb = field(label)
    i = cb.findData(data)
    assert i >= 0, (label, data)
    cb.setCurrentIndex(i)
    cb.activated.emit(i)


def note():
    return " | ".join(lb.text() for lb in w.props.findChildren(QLabel) if lb.text())


def feat():
    return w.doc.feature(w.sel)


# ---- the catalogue
names = list(partgen.PART_TYPES)
ok(names == ["Spur gear", "Helical gear", "Herringbone gear", "Ring gear"], f"catalogue: {names}")
ok("Wire mesh" in partgen.MOVED and "Wire mesh" not in partgen.PART_TYPES, "the wire mesh moved to the Fencing Generator add-on")

# ---- the Part Generator button opens a panel, not a window: a new Spur gear is added and its panel shown
n0 = len(d.features)
w.command("partgen")
d = w.doc
f = feat()
ok(len(d.features) == n0 + 1 and f["kind"] == "partgen" and f["gen"] == "Spur gear" and w.created_new == f["id"], "the button adds one feature, a Spur gear, and marks it new")
ok(w.left.currentIndex() == 1 and w.props_title.text().startswith(f["name"]), "its panel is open in the left column")
cb = field("Part type")
ok(isinstance(cb, QComboBox) and cb.isEnabled() and [cb.itemData(i) for i in range(cb.count()) if cb.itemData(i)] == names, "the Part type box lists every type and works while the part is new")
ok(any(b.text().startswith("Gear systems") for b in w.props.findChildren(QPushButton)), "the Gear systems button is offered while the part is new")
ok(d.status[f["id"]] == "ok" and abs(d.solid.volume - gears.spur_gear({"module": 2, "teeth": 20, "pressure": 20, "width": 10, "bore": 8}).volume) < 1e-6, "the default spur gear is built")
r = reads()
ok(r["Pitch diameter"].startswith("40.0000") and r["Outside diameter"].startswith("44.0000") and r["Root diameter"].startswith("35.0000")
   and r["Base diameter"].startswith("37.58"), f"read-outs {r}")
info = w.preview_info()
ok(info is not None and [c for _s_, c in info["parts"]] == [pp.ADD_COL] and w.shown_solid() is None, "the gear shows faded blue in the view while the panel is open (as an extrude does)")

# ---- typing in the boxes works the part live
put("Number of teeth", "10")
ok(d.status[f["id"]] == "ok" and "undercut" in note(), "warning for 10 teeth: " + note()[-120:])
put("Number of teeth", "2")
ok(d.status[f["id"]].startswith("error") and "3 teeth" in note(), "2 teeth is refused, in red on the panel")
put("Number of teeth", "xyz")
ok(d.status[f["id"]].startswith("error") and "xyz" in note(), "nonsense input is reported")
put("Number of teeth", "30")
ok(d.status[f["id"]] == "ok", "30 teeth is fine again")
pick_combo("Size given as", "outside")
put("Size", "64")
r = reads()
ok(r["Module (normal)"].startswith("2 ") and r["Outside diameter"].startswith("64.0000"), f"outside-diameter mode gives module 2: {r['Module (normal)']}")

# ---- another type: the boxes change, what was typed for the first is kept, the name follows
pick_combo("Part type", "Herringbone gear")
f = feat()
ok(f["gen"] == "Herringbone gear" and f["name"] == "Herringbone-gear1", f"the type changed and the name followed: {f['name']}")
ok(all(field(x) is not None for x in ("Helix angle (deg)", "Hand", "Centre groove")), "a herringbone gear has helix, hand and groove boxes")
ok(w.pg_raw[f["id"]]["Spur gear"]["teeth"] == "30", "values typed for one type are kept while switching")
pick_combo("Part type", "Spur gear")
ok(field("Number of teeth").text() == "30" and feat()["name"] == "Spur-gear1", "back on the first type: its values are still there")

# ---- adding a part: choose Helical, 24 teeth, 15 degrees, OK
pick_combo("Part type", "Helical gear")
put("Number of teeth", "24")
put("Helix angle (deg)", "15")
pick_combo("Size given as", "module")
put("Size", "2")
f = feat()
ok(len(d.features) == n0 + 1, "still exactly one feature")
ok(f["kind"] == "partgen" and f["gen"] == "Helical gear" and f["params"]["teeth"] == "24" and f["params"]["helix"] == "15", f"feature keeps its parameters: {f['name']}")
ok(d.status[f["id"]] == "ok" and len(d.solid.solids()) == 1, "one solid built")
D = gears.dims({"module": 2, "teeth": 24, "pressure": 20, "width": 10, "helix": 15})
ok(abs(d.solid.bounding_box().max.X - D["ra"]) < 0.01, f"outside radius {D['ra']:.3f}")
v1 = d.solid.volume
w.pm_ok()
ok(w.left.currentIndex() == 0 and w.created_new is None and w.preview_info() is None and w.shown_solid() is not None, "OK closes the panel; the gear is part of the part")

# ---- reopening edits it (double click in the tree) and keeps the same feature
w.tree_double(w.tree.findItems(f["name"], 0x1 | 0x40 if False else pm_app.Qt.MatchFlag.MatchContains | pm_app.Qt.MatchFlag.MatchRecursive)[0], 0)
ok(w.left.currentIndex() == 1 and w.sel == f["id"], "double click opens the panel on that part")
ok(not field("Part type").isEnabled() and field("Number of teeth").text() == "24", "it reopens on the saved values; a part keeps its type")
ok(not any(b.text().startswith("Gear systems") for b in w.props.findChildren(QPushButton)), "the Gear systems button is for new parts only")
put("Number of teeth", "36")
f2 = d.feature(f["id"])
ok(len(d.features) == n0 + 1 and f2["params"]["teeth"] == "36" and d.solid.volume > v1, "same feature, now 36 teeth")
w.pm_cancel()
ok(d.feature(f["id"]) is not None and w.left.currentIndex() == 0, "Cancel on a part that was already there closes the panel and keeps the part")
w.do_undo()
ok(w.doc.feature(f["id"])["params"]["teeth"] == "24", "the change to 36 teeth is one step of Undo")
d = w.doc

# ---- Cancel on a new part takes the whole part back, however much was typed
n1 = len(d.features)
w.command("partgen")
pick_combo("Part type", "Helical gear")
put("Number of teeth", "40")
put("Helix angle (deg)", "10")
ok(len(w.doc.features) == n1 + 1, "a second part is being made")
w.pm_cancel()
ok(len(w.doc.features) == n1 and w.created_new is None and w.left.currentIndex() == 0, "Cancel removes the new part after several edits")
d = w.doc

# ---- formulas from the Globals, error shown on the feature, save / load
w.sel = f["id"]
d.params["Teeth"] = "28"
d.feature(f["id"])["params"]["teeth"] = "Teeth"
d.rebuild()
ok(d.status[f["id"]] == "ok" and abs(gears.dims({"module": 2, "teeth": 28, "pressure": 20, "width": 10, "helix": 15})["da"] / 2 - d.solid.bounding_box().max.X) < 0.01, "teeth driven by a Global")
d.feature(f["id"])["params"]["bore"] = "500"
d.rebuild()
ok(d.status[f["id"]].startswith("error") and "bore" in d.status[f["id"]], "bad value -> red error: " + d.status[f["id"]])
d.feature(f["id"])["params"]["bore"] = "8"
d.rebuild()
back = pm.Document.from_json(d.to_json()); back.rebuild()
ok(abs(back.solid.volume - d.solid.volume) < 1e-6 and back.feature(f["id"])["params"] == d.feature(f["id"])["params"], "file round trip keeps the parameters")

# ---- placement
d2 = pm.Document()
g = d2.add(pm.new_feature("partgen", gen="Spur gear", params=partgen.defaults("Spur gear"), place={"plane": "Right", "ox": "5", "oy": "0", "oz": "3"}))
d2.rebuild()
bb = d2.solid.bounding_box()
ok(d2.status[g["id"]] == "ok" and abs(bb.min.X - 3) < 1e-6 and abs(bb.max.X - 13) < 1e-6, "gear axis along X, offset 3 along the axis")
# ---- Gear systems: a window from a button; when it made the parts, the empty part it was opened from goes
import partgen_dialog
calls = []


def fake_exec(self):
    calls.append(1)
    self.systems_done = len(calls) == 2
    return 0


partgen_dialog.GearSystemsDialog.exec = fake_exec
w.restore(d.to_json(), None)
d = w.doc
n2 = len(d.features)
w.command("partgen")
btn = next(b for b in w.props.findChildren(QPushButton) if b.text().startswith("Gear systems"))
btn.click()
ok(len(calls) == 1 and len(w.doc.features) == n2 + 1 and w.left.currentIndex() == 1, "the Gear systems window was closed without making parts: the new part and its panel stay")
btn = next(b for b in w.props.findChildren(QPushButton) if b.text().startswith("Gear systems"))
btn.click()
ok(len(calls) == 2 and len(w.doc.features) == n2 and w.left.currentIndex() == 0 and w.created_new is None, "the parts were made: the empty part it was opened from is gone")
# ---- a part file made when the Part Generator still had a wire mesh: it opens, builds as it always did (the mesh was only drawn) and says where the mesh went
d3 = pm.Document()
d3.add(pm.new_feature("partgen", gen="Spur gear", params=partgen.defaults("Spur gear"), place={"plane": "Top", "ox": "0", "oy": "0", "oz": "0"}))
old = d3.add(pm.new_feature("partgen", gen="Wire mesh", params={"pattern": "chicken", "mesh": "25", "wire": "1.2", "src": "outline", "offset": "0", "side": "in", "angle": "0"},
                            pick={"plane": {"k": "base", "n": "Top"}, "bnd": []}))
d3.rebuild()
vol = d3.solid.volume
ok(d3.status[old["id"]] == "ok" and abs(vol - gears.spur_gear({"module": 2, "teeth": 20, "pressure": 20, "width": 10, "bore": 8}).volume) < 1e-6, "an old Wire mesh feature builds and leaves the part as it was")
ok(d3.ext_out[old["id"]]["moved"] == "Fencing Generator" and "Wire mesh" in d3.to_json(), "it knows where it went and keeps its settings in the file")
w.restore(d3.to_json(), None)
w.sel = old["id"]
w.left.setCurrentIndex(1)
w.update_all()
txt = " | ".join(lb.text() for lb in w.props.findChildren(QLabel) if lb.text())
ok("Fencing Generator" in txt and "not made in the Part Generator" in txt and not any(isinstance(c, QComboBox) for c in w.props.findChildren(QComboBox) if c.itemData(1) == "Helical gear"), f"its panel says the mesh moved: {txt[:90]}")
print("\nOK")
