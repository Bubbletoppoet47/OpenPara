"""Offset Entities in a Part sketch (sketch_offset_panel.py, sketch_offset_ui.py, sketcher_offset.py): the button opens a side panel in the format of the Sketch
Pattern panel (no pop-up form); the entities are clicked (a closed outline as a whole with Auto closed loop, Shift+click just that piece) or were selected
already; the distance may be a number, a global or a formula; Reverse direction turns it round (outward is the default); Both sides makes two copies; a light
preview is drawn; OK makes one undoable edit and closes.  The offset is ALWAYS held to its originals by an offset dimension - there is no switch for that - so
when the originals change the offset follows."""
import faulthandler
faulthandler.dump_traceback_later(170, exit=True)
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
from PyQt6.QtWidgets import QApplication

app = QApplication([])
import mate_slots
import pm_app
import pm_model as pm
import sketch_edit as se
import sketcher_core as sc
import sk_tools as sk

BAD = []


def ok(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        BAD.append(what)


w = pm_app.MainWindow()
ed = w.ed
ed.size_fn = lambda: (1000.0, 700.0)
MSG = []
w.say = lambda t: MSG.append(t)
w.doc = pm.Document()
w.doc.params = {"Gap": "12", "Half": "Gap/2"}
w.sel = None
w.update_all(fit=True)
w.sel_plane = "Front"
w.command("sketch")


def px(u, v):
    return tuple(ed.to_screen(ed.to_world((u, v)))[0])


def click(u, v, shift=False):
    w.shift = shift
    ed.press(*px(u, v))
    ed.release(*px(u, v))
    w.shift = False


def pw():
    return w.panel_widgets


def extent_of(keys):
    pts = [ed.m.pts[q] for q in sk.entity_points(ed.m, keys)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), max(xs), min(ys), max(ys)


def line_keys():
    return [("ln", i) for i in sorted(ed.m.lns)]


# a rectangle 40 x 20 and a circle of radius 6 to its right
w.set_tool("rect_corner")
click(0, 0)
click(40, 20)
w.set_tool("select")
w.set_tool("circle")
click(70, 10)
click(76, 10)
w.set_tool("select")
rect = line_keys()
circ = [("ci", i) for i in sorted(ed.m.cis)]
ok(len(rect) == 4 and len(circ) == 1, "the test sketch: a rectangle and a circle")

# ---- the button opens a panel, not a pop-up form
_asked = []
se.ask_form = lambda *a, **k: _asked.append(a) or None
ed.sel = []
ed.command_offset()
ok(not _asked, "Offset Entities does not open the old pop-up form")
ok(ed.off is not None and ed.tool == "offset", "it opens the Offset panel and waits (tool 'offset')")
ok(w.left.currentIndex() == 1 and w.props_title.text() == "Offset Entities", "in the left Properties tab, titled Offset Entities")
ok(w.b_ok.isHidden() and w.b_cancel.isHidden(), "the tab's own OK / Cancel are out of the way")
ok(w.act["tool_offset"].isChecked(), "the ribbon button is lit while the panel is open")
pn = pw()
ok(isinstance(pn["items"], mate_slots.SlotBox) and not pn["items"].filled, "an empty 'Entities to offset' box")
ok(set(pn["ticks"]) == {"reverse", "both", "auto"}, "three ticks only: Reverse direction, Both sides, Auto closed loop (no 'keep linked' tick)")
ok([pn["ticks"][k].text() for k in ("reverse", "both", "auto")] == ["Reverse direction", "Both sides", "Auto closed loop"], "the tick names")
ok(pn["ticks"]["auto"].isChecked() and not pn["ticks"]["reverse"].isChecked() and not pn["ticks"]["both"].isChecked(), "Auto closed loop starts on; the other two off")
ok(not pn["ok"].isEnabled(), "OK waits for the entities")
ok(ed.offset_prompt()[0].startswith("Click the lines, arcs or circles to offset") and ed.offset_prompt()[1] == "1 of 2", "prompt: click the entities (step 1 of 2)")
ok(w.props_lay is not None and ed.offset_info()["dist"] not in ("", None), "a sensible distance is already in the box")

# ---- picking
n_cons0 = len(ed.m.cons)
click(20, 0)
ok(len(ed.off["items"]) == 4, "a click on one side of the rectangle takes the whole outline (Auto closed loop)")
ok(pw()["items"].filled and "4 lines" in pw()["items"].text and "closed loop" in pw()["items"].text, f"the box says so ({pw()['items'].text})")
ok(ed.offset_prompt()[0] == "Set the distance, then press OK" and ed.offset_prompt()[1] == "2 of 2", "prompt: set the distance (step 2 of 2)")
ok(pw()["ok"].isEnabled() and len(ed.picks) == 4 and not ed.sel, "OK is on; the entities are lit as picks, not selected")
click(20, 0)
ok(ed.off["items"] == [], "a second click on the outline drops it")
click(20, 0, shift=True)
ok(len(ed.off["items"]) == 1, "Shift+click takes just that piece")
pw()["ticks"]["auto"].setChecked(True)
ok(pw()["ticks"]["auto"].isChecked(), "Auto closed loop still on")
ed.offset_toggle("auto", False)
ed.offset_toggle("auto", True)
ok(len(ed.off["items"]) == 4, "turning Auto closed loop on completes the outline that was started")
ed.offset_toggle("auto", False)
ed.offset_drop_items()
click(20, 0)
ok(len(ed.off["items"]) == 1, "with Auto closed loop off a plain click takes one piece")
click(40, 10)
ok(len(ed.off["items"]) == 2, "... and the next piece joins it")
ed.offset_toggle("auto", True)
ok(len(ed.off["items"]) == 4, "turning Auto on takes the rest of the loop")
click(76, 10)                                  # the circle
ok(("ci", sorted(ed.m.cis)[0]) in ed.off["items"] and len(ed.off["items"]) == 5, "a circle is clicked in too")
click(76, 10)
ok(len(ed.off["items"]) == 4, "and out again")

# ---- the distance and the preview
pw()["dist"].setText("3")
ed.redraw()
ok(ed.off["prev"] and len(ed.off["prev"]) >= 4, "a light preview of the copies is drawn on the sketch")
ok(ed.off["prev_key"] is not None, "the preview is cached, so moving the mouse does not plan it again")
pw()["dist"].setText("0")
ok(bool(pw()["error"].text()) and not pw()["ok"].isEnabled(), "distance 0 is refused with a message and OK waits")
pw()["dist"].setText("")
ok("distance" in pw()["error"].text().lower() and not pw()["ok"].isEnabled(), "an empty distance: a message, OK waits")
pw()["dist"].setText("Nope*2")
ok("Unknown" in pw()["error"].text(), "an unknown name is reported")
pw()["dist"].setText("3")
ok(not pw()["error"].text() and pw()["ok"].isEnabled(), "a good distance clears the message")

# ---- OK: outward by default, held to the originals, one undo step
x0, x1, y0, y1 = extent_of(rect)
undo0 = len(w.undo)
cons0 = len(ed.m.cons)
ed.offset_ok()
ok(ed.off is None and ed.tool == "select", "OK closes the panel and goes back to the select tool")
ok(not w.act["tool_offset"].isChecked(), "the ribbon button is no longer lit")
ok(len(w.undo) == undo0 + 1, "OK is ONE undoable edit")
new_lines = [k for k in line_keys() if k not in rect]
ok(len(new_lines) == 4, "four new lines")
nx0, nx1, ny0, ny1 = extent_of(new_lines)
ok(abs(nx0 - (x0 - 3)) < 1e-6 and abs(nx1 - (x1 + 3)) < 1e-6 and abs(ny0 - (y0 - 3)) < 1e-6 and abs(ny1 - (y1 + 3)) < 1e-6, "outward by default: the copy is 3 mm outside on every side")
offs = [c for c in ed.m.cons if c["type"] == "dim_off"]
ok(len(offs) == 4 and len({c.get("grp") for c in offs}) == 1, "the copies are ALWAYS held by offset dimensions (4 of them, one shared symbol)")
names = {c["name"] for c in offs}
ok(len(names) == 1 and abs(ed.m.param_values()[next(iter(names))] - 3) < 1e-9, "they share one symbol whose value is the distance")

# ---- the offset follows the originals: pin the rectangle's corners, then move its right side 10 mm and solve
corner_ids = sk.entity_points(ed.m, rect)
for q in corner_ids:
    if not any(c["type"] == "fixed" and c["refs"] == [("pt", q)] for c in ed.m.cons):
        ed.m.add_con("fixed", [("pt", q)], xy=tuple(ed.m.pts[q]))
for c in ed.m.cons:
    if c["type"] == "fixed" and c["refs"][0][1] in corner_ids and c["xy"][0] > 30:
        c["xy"] = (c["xy"][0] + 10.0, c["xy"][1])
sk.solve_model(ed.m)
nx0, nx1, ny0, ny1 = extent_of(new_lines)
ok(abs(nx1 - (50 + 3)) < 1e-6 and abs(nx0 - (0 - 3)) < 1e-6, f"the rectangle grew by 10 and the offset followed it (its right side is now at {nx1:.3f})")

# ---- Reverse direction = inward; Both sides = two copies; a formula stays linked to its global
ed.sel = []
ed.command_offset()
ok(ed.off["dist"] == "3", "the panel starts from the distance typed last time")
click(20, 0)
pw()["ticks"]["reverse"].setChecked(True)
pw()["dist"].setText("Half")
ed.redraw()
ok(ed.off["reverse"] and not pw()["error"].text(), "Reverse direction ticked; a global name is accepted as the distance")
lines_before = set(line_keys())
ed.offset_ok()
inner = [k for k in line_keys() if k not in lines_before]
ok(len(inner) == 4, "four inner lines")
ix0, ix1, iy0, iy1 = extent_of(inner)
ok(abs(ix0 - (0 + 6)) < 1e-6 and abs(ix1 - (50 - 6)) < 1e-6, f"Reverse direction goes inward by Half = 6 mm (x {ix0:.3f} .. {ix1:.3f})")
hn = [n for n, p in ed.m.params.items() if p.get("expr") == "Half"]
ok(len(hn) == 1, "the offset symbol is the global Half, so it follows it")
w.doc.params["Gap"] = "20"
w.doc.rebuild()
ed.m.params[hn[0]]["expr"] = "Half"
ok(abs(ed.m.param_values()[hn[0]] - 10.0) < 1e-9, "changing the global Gap to 20 makes the offset 10")

ed.sel = []
ed.command_offset()
ed.offset_toggle("both", True)
ed.offset_toggle("reverse", False)
pw()["dist"].setText("2")
click(76, 10)
before = set(line_keys()) | set(("ci", i) for i in ed.m.cis)
ed.offset_ok()
after_ci = [i for i in ed.m.cis]
ok(len(after_ci) == 3, "Both sides on a circle: two new circles (one each side)")
radii = sorted(round(ed.m.cis[i]["r"], 6) for i in after_ci)
ok(radii == [4.0, 6.0, 8.0], f"radii 4, 6 and 8 ({radii})")

# ---- select first: what was selected goes straight in; Esc and Cancel; another tool closes the panel
ed.reset_tool("select")
ed.sel = list(rect[:2])
ed.command_offset()
ok(ed.off is not None and len(ed.off["items"]) == 4, "select-first: two selected sides of the rectangle go in, completed to the whole loop")
ok(len(ed.picks) == 4 and not ed.sel, "they are lit as picks and the selection is cleared")
ed.cancel()
ok(ed.off is not None and ed.off["items"] == [], "Esc drops what was picked first")
ed.cancel()
ok(ed.off is None and ed.tool == "select", "a second Esc closes the panel")
n_lines = len(ed.m.lns)
ed.command_offset()
click(20, 0)
ed.offset_cancel()
ok(ed.off is None and len(ed.m.lns) == n_lines, "Cancel closes the panel and makes nothing")
ed.command_offset()
w.set_tool("line")
ok(ed.off is None, "choosing another tool closes the panel")
w.set_tool("select")

# ---- nothing to make: the panel comes back with the message
ed.command_offset()
ok(not ed.off["reverse"] and not ed.off["both"] and ed.off["auto"], "a new panel starts with Reverse and Both sides off and Auto closed loop on, whatever was set before")
click(76, 10)
pw()["dist"].setText("500")
ed.offset_toggle("reverse", True)
pw()["dist"].setText("500")
ed.offset_ok()
ok(ed.off is not None and any("collapses" in m for m in MSG), "an offset that collapses everything says so and keeps the panel open")
ed.cancel()
ed.cancel()

# ---- the panel is only in the Part sketch: the assembly ribbon has no Offset button
ok(all("tool_offset" not in k for k in getattr(w, "asm_act", {})), "the assembly sketch ribbon does not carry the Offset button")

print("\n" + ("ALL OK" if not BAD else f"{len(BAD)} FAILED: {BAD}"))
sys.exit(1 if BAD else 0)
