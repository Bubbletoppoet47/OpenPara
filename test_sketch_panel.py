"""The Add Relation / Dimension side panel of a Part sketch (sketch_rel.py, sketch_rel_ui.py, SketchEditor.panel_*, the two ribbon buttons):
two plain ribbon buttons without drop-downs open the panel on the left; the panel works like the Mate panel of an assembly (a prompt line, one labelled box per
pick, OK / Cancel / Clear picks, the types as buttons with icons); OK adds and keeps the panel open, OK with nothing picked closes it; a dimension's value is typed
in the panel."""
import faulthandler
faulthandler.dump_traceback_later(170, exit=True)
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
from PyQt6.QtWidgets import QApplication, QToolButton

app = QApplication([])
import icon_kit
import mate_slots
import pm_app
import pm_model as pm
import sketch_edit as se
import sketch_rel as sr
import sketch_rel_icons
import sk_tools as sk

BAD = []


def ok(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        BAD.append(what)


# ======================================================================================================= 1. the rules (no window)
ok(len(sr.REL_TYPES) == 12 and len(sr.DIM_TYPES) == 6 and set(sr.NAMES) == set(sr.REL_TYPES) | set(sr.DIM_TYPES), "12 relation types and 6 dimension types, each with a name")
ok(set(sr.HELP) == set(sr.NAMES), "every type has a tool tip")
PT, LN, CI, AR = ("pt", 1), ("ln", 1), ("ci", 1), ("ar", 1)
L1, L2, L3, C1, C2, P1, P2 = ("ln", 1), ("ln", 2), ("ln", 3), ("ci", 1), ("ci", 2), ("pt", 1), ("pt", 2)
ok(sr.slot_count("horizontal", []) == 2 and sr.slot_count("horizontal", [L1]) == 1 and sr.slot_count("horizontal", [P1]) == 2, "Horizontal: a line fills its one box, a point asks for a second")
ok(sr.slot_count("fixed", []) == 1 and sr.slot_count("dim_rad", []) == 1 and sr.slot_count("dim_dia", []) == 1, "Fix, Radius, Diameter take one pick")
ok([sr.slot_count(t, []) for t in ("parallel", "perpendicular", "collinear", "coincident", "concentric", "tangent", "midpoint", "pierce", "dim_ang")] == [2] * 9, "the others take two")
ok([sr.slot_count("equal", p) for p in ([], [L1], [L1, L2], [L1, L2, L3])] == [2, 2, 3, 4], "Equal: a new empty box after each pick")
ok(sr.slot_count(None, []) == 2 and sr.slot_count(None, [L1, L2, L3]) == 3, "no type chosen: two boxes, more when more are picked")
for t in sr.NAMES:
    sl = sr.slots(t, [])
    ok(all(len(x) == 3 and all(x) for x in sl) and len(sl) == sr.slot_count(t, []), f"{t}: every box has a label, a hint and a prompt")
ok(sr.slots("parallel", [])[0][0] == "First line" and sr.slots("midpoint", [])[1][0] == "Second item" and sr.slots("fixed", [])[0][0] == "Point", "box labels")
ok(sr.slots("equal", [L1, L2])[2][0] == "Item 3", "Equal: the third box is Item 3")
ok(sr.make_constraint("parallel", [L1, L2]) == [L1, L2] and sr.make_constraint("parallel", [L1]) == "more" and sr.make_constraint("parallel", [L1, C1]) is None, "make_constraint (the old rules moved here)")
ok(se.make_constraint is sr.make_constraint, "the editor still offers make_constraint")
ok(sr.make_constraint("pierce", [P1, L1]) == [P1, L1] and sr.make_constraint("pierce", [P1]) == "more", "Pierce takes a point and one more item")
ok(sr.make_constraint("equal", [L1, L2, L3]) == [L1, L2, L3] and sr.make_constraint("equal", [L1, C1]) is None and sr.make_constraint("equal", [C1, ("ar", 3), C2]) is not None, "Equal: any number of lines, or of circles / arcs")
ok(sr.fits("dim_ang", [L1, L2]) and not sr.fits("dim_ang", [C1]) and not sr.fits("dim_rad", [L1]) and sr.fits("dim_len", [P1, P2]), "fits()")
ok(sr.fits_any("rel", [L1, L2]) and not sr.fits_any("rel", [L1, C1, P1]), "fits_any(): something takes two lines; nothing takes a line, a circle and a point")
ok(sr.types_for("dim", [C1]) == ["dim_rad", "dim_dia"] and set(sr.types_for("rel", [])) == set(sr.REL_TYPES), "types_for()")
ok(sr.trim_for("horizontal", [L1, L2]) == ([L1], 1) and sr.trim_for("fixed", [L1]) == ([], 1) and sr.trim_for("equal", [L1, L2, L3]) == ([L1, L2, L3], 0), "trim_for keeps the longest start the type takes")
# a click
new, note = sr.add_pick("parallel", "rel", [L1], L2)
ok(new == [L1, L2] and not note, "add_pick appends")
new, note = sr.add_pick("parallel", "rel", [L1, L2], L1)
ok(new == [L2] and note, "add_pick: an item picked again is taken back")
new, note = sr.add_pick("parallel", "rel", [L1], C1)
ok(new is None and "Parallel" in note and "line" in note, "add_pick: a circle is refused for Parallel, and the note says what to pick")
new, note = sr.add_pick("parallel", "rel", [L1, L2], L3)
ok(new is None and "full" in note, "add_pick: with the boxes full the click is refused and the note says what to do")
new, note = sr.add_pick("parallel", "rel", [L1, L2], L3, at=1)
ok(new == [L1, L3], "add_pick: a click after a click on box 2 replaces box 2")
new, note = sr.add_pick("parallel", "rel", [L1, L2], C1, at=0)
ok(new is None, "add_pick: a replacement that fits nothing is refused")
new, note = sr.add_pick("midpoint", "rel", [P1, L1], ("ln", 9), at=0)
ok(new == [("ln", 9)] and note, "add_pick: replacing box 1 so that box 2 no longer fits drops box 2 and says so")
new, note = sr.add_pick(None, "rel", [], L1)
ok(new == [L1], "add_pick with no type picks anything")
new, note = sr.add_pick(None, "rel", [L1, C1], P1)
ok(new is None and "No relation" in note, "add_pick with no type: refused when nothing could take it")
ok(sr.prompt(None, "rel", [])[0].startswith("Choose a relation") and sr.prompt(None, "dim", [])[0].startswith("Choose a dimension"), "prompt: choose a type")
ok(sr.prompt("parallel", "rel", [])[1] == "1 of 2" and sr.prompt("parallel", "rel", [L1])[1] == "2 of 2", "prompt: the step")
ok(sr.prompt("parallel", "rel", [L1, L2])[0].startswith("Press OK") and sr.prompt("dim_h", "dim", [L1])[0].startswith("Check the value"), "prompt: ready")
ok(sr.prompt("equal", "rel", [L1, L2])[1] == "2 picked", "prompt: Equal counts the picks")

# ======================================================================================================= 2. the icons
for t in sr.REL_TYPES + sr.DIM_TYPES:
    ok(icon_kit.has("sr_" + t) and not sketch_rel_icons.icon(t).isNull() and sketch_rel_icons.pixmap(t, 24, 1).width() == 24, f"icon of {t}")
ok(set(sketch_rel_icons.NAMES) == set(sr.REL_TYPES) | set(sr.DIM_TYPES), "an icon for each type and no other")

# ======================================================================================================= 3. the window
w = pm_app.MainWindow()
ed = w.ed
ed.size_fn = lambda: (1000.0, 700.0)
MSG = []
w.say = lambda t: MSG.append(t)
w.doc = pm.Document()
w.sel = None
w.update_all(fit=True)
w.sel_plane = "Front"
w.command("sketch")


def px(u, v):
    return tuple(ed.to_screen(ed.to_world((u, v)))[0])


def click(u, v):
    ed.press(*px(u, v))
    ed.release(*px(u, v))


def m():
    return ed.m


def cons(kind):
    return [c for c in m().cons if c["type"] == kind]


# lines that are not near horizontal or vertical (so no relation is added by itself), two circles, a few free points
w.set_tool("line"); click(5, 5); click(35, 15); w.set_tool("select")
w.set_tool("line"); click(5, 25); click(35, 37); w.set_tool("select")
w.set_tool("line"); click(-20, -30); click(10, -25); w.set_tool("select")
w.set_tool("circle"); click(-40, 30); click(-30, 30); w.set_tool("select")
w.set_tool("circle"); click(-40, -20); click(-33, -20); w.set_tool("select")
base = set(m().pts)
for xy in ((50, -40), (70, -48), (55, 40), (75, 52), (-60, -5), (-60, -30), (-70, 10)):          # seven free points, away from everything else
    w.set_tool("point"); click(*xy); w.set_tool("select")
fp = sorted(set(m().pts) - base)
lines = sorted(m().lns)
circles = sorted(m().cis)
ok(len(lines) == 3 and len(circles) == 2 and len(fp) == 7 and not cons("horizontal") and not cons("parallel"), "the test sketch: 3 free lines, 2 circles, 7 free points")
Ls = [("ln", i) for i in lines]
Cs = [("ci", i) for i in circles]
ends = [m().lns[i] for i in lines]

# ---- the ribbon: two plain buttons, no drop-downs
rel_b, dim_b = w.act["panel_rel"], w.act["panel_dim"]
ok(isinstance(rel_b, QToolButton) and isinstance(dim_b, QToolButton) and rel_b.menu() is None and dim_b.menu() is None, "Add Relation and Dimension are plain buttons: no drop-down menu")
ok(rel_b.popupMode() != QToolButton.ToolButtonPopupMode.MenuButtonPopup and dim_b.popupMode() != QToolButton.ToolButtonPopupMode.MenuButtonPopup, "and no drop-down arrow")
ok(rel_b not in w.menu_btns and dim_b not in w.menu_btns, "neither is a menu button")
ok(not rel_b.isChecked() and not dim_b.isChecked() and ed.panel is None, "closed at first")

# ---- opening
n_snap = len(w.undo)
rel_b.click()
ok(ed.panel is not None and ed.panel["group"] == "rel" and ed.panel["type"] is None and ed.tool == "relation", "Add Relation opens the panel with no type chosen")
ok(w.left.currentIndex() == 1 and w.props_title.text() == "Add Relation", "it is the left side panel, titled Add Relation")
ok(rel_b.isChecked() and not dim_b.isChecked(), "the button is lit while the panel is open")
ok(w.b_ok.isHidden() and w.b_cancel.isHidden(), "the Properties tab's own OK / Cancel are out of the way")
pw = w.panel_widgets
ok(len(pw["boxes"]) == 2 and all(isinstance(b, mate_slots.SlotBox) for b in pw["boxes"]), "two pick boxes, the Mate panel's SlotBox")
ok(len(pw["types"]) == 12 and not any(b.isChecked() for b in pw["types"].values()), "twelve relation buttons, none pressed")
ok(all(not b.icon().isNull() for b in pw["types"].values()), "each with its icon")
ok(pw["boxes"][0].active and not pw["boxes"][1].active, "the first box is the one waiting")
ok(pw.get("value") is None, "no value box for a relation")
rel_b.click()
ok(ed.panel is not None and w.props_title.text() == "Add Relation", "pressing it again leaves the panel as it is")
before = len(m().cons)
ok(not ed.panel_ok() is True and len(m().cons) == before, "OK with nothing picked adds nothing")
ok(ed.panel is None and w.b_ok.isHidden() is False and not rel_b.isChecked(), "... and closes the panel; the sketch's own panel is back")
ok(w.props_title.text() != "Add Relation", "the Properties title is not Add Relation any more")

# ---- Parallel: the type first, then the lines (clicks on the sketch)
rel_b.click()
pw = w.panel_widgets
pw["types"]["parallel"].click()
ok(ed.panel["type"] == "parallel" and ed.tool == "parallel" and w.panel_widgets["types"]["parallel"].isChecked(), "choosing Parallel presses its button")
info = ed.panel_info()
ok([b["label"] for b in info["boxes"]] == ["First line", "Second line"] and info["step"] == "1 of 2", "boxes: First line, Second line; step 1 of 2")
mid = lambda i: ((m().pts[m().lns[i][0]][0] + m().pts[m().lns[i][1]][0]) / 2, (m().pts[m().lns[i][0]][1] + m().pts[m().lns[i][1]][1]) / 2)
click(*mid(lines[0]))
ok(ed.picks == [Ls[0]] and ed.panel_info()["boxes"][0]["text"].startswith("Line") and ed.panel_info()["step"] == "2 of 2", "a click puts the line into box 1 (nothing is made yet)")
ok(not cons("parallel"), "no relation is added by the click")
ok(Ls[0] in ed._lit, "the picked line is lit in the sketch")
click(-40, 40)                                                        # a circle: refused
ok(ed.picks == [Ls[0]] and "does not take a circle" in ed.panel["error"], "a circle is refused with the reason: " + ed.panel["error"])
click(*mid(lines[1]))
ok(ed.picks == [Ls[0], Ls[1]] and ed.panel_info()["ready"], "the second line fills box 2; ready")
n_dof = ed.rep.dof
click(*mid(lines[2]))
ok(ed.picks == [Ls[0], Ls[1]] and "full" in ed.panel["error"], "a third click on a full Parallel is refused: " + ed.panel["error"])
w.panel_widgets["ok"].click()
ok(len(cons("parallel")) == 1 and ed.rep.dof == n_dof - 1, "OK adds the relation (one degree of freedom less)")
ok(ed.panel is not None and ed.panel["type"] == "parallel" and not ed.picks, "the panel stays open, same type, empty boxes")
ok(ed.panel["done"] == "Parallel relation added" and w.panel_widgets["boxes"][0].text == "", "with the green 'added' line")
ok(len(w.undo) == n_snap + 1, "one undo step for it")
w.do_undo()
ok(not cons("parallel") and ed.active, "Undo takes it back")
w.relation_command("parallel")
ed.panel_pick(Ls[0]); ed.panel_pick(Ls[1]); ed.panel_ok()
ok(len(cons("parallel")) == 1, "(and the panel can add it again)")
# ---- re-pick, drop, clear
ed.panel_pick(Ls[0]); ed.panel_pick(Ls[2])
ok(ed.picks == [Ls[0], Ls[2]], "picks in")
ed.panel_repick(1)
ok(ed.panel["target"] == 1 and w.panel_widgets["boxes"][1].active, "a click on box 2 makes it the one waiting")
ed.panel_pick(Ls[1])
ok(ed.picks == [Ls[0], Ls[1]] and ed.panel["target"] is None, "the next click replaces what was in box 2")
ed.panel_drop(0)
ok(ed.picks == [Ls[1]], "the cross of box 1 drops that pick; the other moves up")
ed.panel_pick(Ls[1])
ok(ed.picks == [] and "Dropped" in ed.panel["error"], "clicking a picked item again takes it back")
ed.panel_pick(Ls[0]); ed.panel_pick(Ls[1])
ed.panel_clear()
ok(ed.picks == [] and ed.panel["type"] == "parallel", "Clear picks empties the boxes and keeps the type")
ed.panel_pick(Ls[0])
box = w.panel_widgets["boxes"][0]
ok(box.drop is not None, "a filled box has its cross")
box.drop.click()
ok(ed.picks == [], "pressing the cross drops it")

# ---- type switching keeps what still fits
ed.panel_pick(Ls[0]); ed.panel_pick(Ls[1])
ed.panel_set_type("perpendicular")
ok(ed.picks == [Ls[0], Ls[1]] and ed.tool == "perpendicular", "switching to Perpendicular keeps the two lines")
ed.panel_set_type("fixed")
ok(ed.picks == [] and "dropped" in ed.panel["error"], "switching to Fix (a point) drops what does not fit and says so: " + ed.panel["error"])
ed.panel_set_type("horizontal")
ed.panel_pick(Ls[0])
ok(ed.panel_info()["boxes"][0]["label"] == "Line or first point" and len(ed.panel_info()["boxes"]) == 1 and ed.panel_info()["ready"], "Horizontal with a line: one box, ready")
ed.panel_clear()
pts = fp
ed.panel_pick(("pt", pts[0]))
ok(len(ed.panel_info()["boxes"]) == 2 and not ed.panel_info()["ready"] and ed.panel_info()["step"] == "2 of 2", "Horizontal with a point asks for a second point")
ed.panel_pick(("pt", pts[1]))
ok(ed.panel_info()["ready"], "two points: ready")
y0 = (m().pts[pts[0]][1], m().pts[pts[1]][1])
ok(abs(y0[0] - y0[1]) > 1e-3, "(the two points are at different heights)")
ed.panel_ok()
ok(len(cons("horizontal")) == 1 and abs(m().pts[pts[0]][1] - m().pts[pts[1]][1]) < 1e-6, "OK: Horizontal on two points puts them at the same height")
ed.panel_cancel()
ok(ed.panel is None and ed.tool == "select", "Cancel closes the panel; what was added stays")
ok(len(cons("horizontal")) == 1, "the relation is still there")

# ---- Equal: as many as you like
w.relation_command("equal")
ed.panel_pick(Ls[0])
ok(len(ed.panel_info()["boxes"]) == 2 and not ed.panel_info()["ready"], "Equal: one line picked, two boxes, not ready")
ed.panel_pick(Ls[1])
ok(len(ed.panel_info()["boxes"]) == 3 and ed.panel_info()["ready"], "two lines: ready, and a third box waits")
ed.panel_pick(Ls[2])
ok(len(ed.panel_info()["boxes"]) == 4 and ed.panel_info()["boxes"][3]["active"], "three lines: a fourth box")
ed.panel_pick(Cs[0])
ok(ed.picks == Ls and "does not take" in ed.panel["error"], "a circle cannot join three lines")
ed.panel_ok()
eq = cons("equal")
ok(len(eq) >= 1 and {tuple(r) for c in eq for r in c["refs"]} == set(Ls), "OK: one Equal relation over the three lines")
ed.panel_pick(Cs[0]); ed.panel_pick(Cs[1]); ed.panel_ok()
ok(abs(m().cis[circles[0]]["r"] - m().cis[circles[1]]["r"]) < 1e-6, "Equal on two circles makes their radii the same")
ed.panel_escape()
ok(ed.panel is None, "Esc with nothing picked closes the panel")

# ---- Fix, Midpoint, Concentric, Coincident, Tangent, Collinear, Vertical
w.relation_command("fixed")
ok(len(ed.panel_info()["boxes"]) == 1, "Fix: one box")
n_fixed = len(cons("fixed"))
ed.panel_pick(("pt", pts[2])); ed.panel_ok()
ok(len(cons("fixed")) == n_fixed + 1, "Fix adds a fixed point")
ed.panel_set_type("midpoint")
ed.panel_pick(("pt", pts[3])); ed.panel_pick(Ls[0])
ok(ed.panel_info()["ready"], "Midpoint: a point and a line")
ed.panel_ok()
ok(len(cons("midpoint")) == 1, "Midpoint added")
ed.panel_set_type("concentric")
ed.panel_pick(Cs[0]); ed.panel_pick(Cs[1]); ed.panel_ok()
ok(len(cons("concentric")) == 1, "Concentric added")
ed.panel_set_type("vertical")
ed.panel_pick(Ls[2]); ed.panel_ok()
ok(len(cons("vertical")) == 1, "Vertical on a line")
ed.panel_set_type("collinear")
ed.panel_pick(Ls[0]); ed.panel_pick(Ls[1]); ed.panel_ok()
ed.panel_set_type("tangent")
ed.panel_pick(Ls[0]); ed.panel_pick(Cs[0])
ok(ed.panel_info()["ready"], "Tangent: a line and a circle")
ed.panel_clear()
ed.panel_set_type("coincident")
ed.panel_pick(("pt", pts[4])); ed.panel_pick(Ls[1])
ok(ed.panel_info()["ready"], "Coincident: a point and a line")
ed.panel_clear()
ed.panel_pick(Ls[0]); ed.panel_pick(Ls[1])
ok(not ed.panel_info()["ready"] and ed.picks == [Ls[0]] and ed.panel["error"], "Coincident refuses two lines (needs a point): " + ed.panel["error"])
ed.panel_ok()
ok("Pick" in ed.panel["error"] or "pick" in ed.panel["error"], "OK before it is complete says what is missing: " + ed.panel["error"])
ed.panel_cancel()

# ---- a relation that conflicts is added but the panel says so
w.relation_command("horizontal"); ed.panel_pick(Ls[2]); ed.panel_ok()
print("note:", ed.panel["note"])
ok(ed.panel["done"].startswith("Horizontal") and "conflict" in ed.panel["note"], "a Horizontal on a line that is already vertical is added and reported in the panel: " + ed.panel["note"])
ed.panel_cancel()

# ---- selecting first, then pressing the button: the selection fills the boxes
w.set_tool("select")
ed.sel = [Ls[0], Ls[1]]
rel_b.click()
ok(ed.picks == [Ls[0], Ls[1]] and ed.sel == [], "entities selected before pressing Add Relation go into the boxes")
ok(w.panel_widgets["boxes"][0].text and w.panel_widgets["boxes"][1].text, "both boxes show them")
ed.panel_set_type("parallel")
ok(ed.picks == [Ls[0], Ls[1]], "and choosing a type that takes them keeps them")
ed.panel_cancel()
ed.sel = [Ls[0], Cs[0], ("pt", pts[0])]
rel_b.click()
ok(len(ed.picks) < 3 and "left out" in ed.panel["error"], "a selection that cannot all go in: the items that fit are used, the rest are left out and it says so: " + ed.panel["error"])
ed.panel_cancel()

# ---- any other tool closes the panel
rel_b.click()
w.set_tool("line")
ok(ed.panel is None and w.props_title.text() != "Add Relation" and not rel_b.isChecked() and not w.b_ok.isHidden(), "choosing another tool closes the panel and brings the sketch panel back")
w.set_tool("select")
# ---- switching from Add Relation to Dimension keeps picks that fit
rel_b.click(); ed.panel_pick(Ls[0])
dim_b.click()
ok(ed.panel["group"] == "dim" and ed.picks == [Ls[0]] and dim_b.isChecked() and not rel_b.isChecked() and w.props_title.text() == "Dimension", "Dimension while Add Relation is open: the panel changes, the pick stays")
ed.panel_cancel()

# ======================================================================================================= 4. dimensions
pws = []
dim_b.click()
pw = w.panel_widgets
ok(len(pw["types"]) == 6 and w.props_title.text() == "Dimension" and pw["value"] is None, "Dimension: six type buttons, and the value box comes with the type")
pw["types"]["dim_len"].click()
ok(w.panel_widgets["value"] is not None and not w.panel_widgets["value"].isEnabled(), "a type chosen: the value box is there and waits for the picks")
ed.panel_pick(Ls[0])
pw = w.panel_widgets
cur = ed.panel_info()["dim"]
ok(cur["ready"] and cur["text"] and pw["value"].isEnabled() and pw["value"].text() == cur["text"], "a line picked: the value box shows what it measures now (" + cur["text"] + ")")
ok("Now measures" in cur["measured"], "and says so: " + cur["measured"])
ok("mm" in cur["label"], "the label has the unit: " + cur["label"])
pw["value"].setText("45")
n = len(cons("dim_len"))
pw["ok"].click()
d = cons("dim_len")
ok(len(d) == n + 1 and abs(d[-1]["value"] - 45.0) < 1e-6 and not d[-1].get("driven"), "typed 45, OK: the length is 45")
ok(ed.panel is not None and ed.panel["done"] == "Length / distance dimension added", "the panel stays open")
ed.panel_pick(Ls[1])
d0 = ed.panel_info()["dim"]
ed.panel_set_value("Span")
ed.panel_ok()
d = cons("dim_len")[-1]
ok(d.get("expr") == "Span" and d["name"] == "Span" and "Span" in m().params, "a new name makes a symbol")
ed.panel_pick(Ls[2]); ed.panel_set_value("Span/2"); ed.panel_ok()
d = cons("dim_len")[-1]
ok(d.get("expr") == "Span/2" and abs(d["value"] - d["value"]) < 1e-9, "a formula using it is kept as the equation")
ed.panel_pick(Ls[0]); ed.panel_set_value("nonsense + ("); ed.panel_ok()
ok(ed.panel["error"] and ed.picks == [Ls[0]] and len(cons("dim_len")) == 3, "a formula that cannot be read adds nothing and says why: " + ed.panel["error"])
ed.panel_set_value("30")
before_n = len(cons("dim_len"))
ed.panel_set_driven(True)
info = ed.panel_info()["dim"]
ok(info["driven"] and info["label"].startswith("Name") and info["text"] == info["name"], "Driven turns the value box into the name box")
ed.panel_set_value("Measured")
ed.panel_ok()
d = cons("dim_len")[-1]
ok(len(cons("dim_len")) == before_n + 1 and d.get("driven") and d["name"] == "Measured", "a driven dimension only measures")
ok(ed.panel["driven"] is False, "Driven is ticked off again for the next one")
# radius, diameter (the two circles were made equal above: take that away first)
ed.commit(lambda mm: mm.delete([("con", c["id"]) for c in cons("equal") if c["refs"][0][0] == "ci"]))
ed.panel_set_type("dim_rad")
ed.panel_pick(Cs[0])
ok(len(ed.panel_info()["boxes"]) == 1 and ed.panel_info()["boxes"][0]["label"] == "Circle or arc" and ed.panel_info()["dim"]["ready"], "Radius: one box, ready")
r0 = m().cis[circles[0]]["r"]
ok(abs(float(ed.panel_info()["dim"]["text"]) - r0) < 1e-6, "its value is the radius now")
ed.panel_set_value("12"); ed.panel_ok()
ok(abs(m().cis[circles[0]]["r"] - 12.0) < 1e-6, "typed 12: the radius is 12")
ed.panel_set_type("dim_dia")
ed.panel_pick(Cs[1]); ed.panel_set_value("30"); ed.panel_ok()
ok(abs(m().cis[circles[1]]["r"] - 15.0) < 1e-6, "typed 30: the diameter is 30")
ed.panel_pick(Ls[0])
ok(ed.picks == [] and "does not take a line" in ed.panel["error"], "a line is refused for Diameter: " + ed.panel["error"])
# horizontal / vertical dimension on two points
ed.panel_set_type("dim_h")
ed.panel_pick(("pt", pts[5])); ed.panel_pick(("pt", pts[6]))
ok(ed.panel_info()["ready"], "Horizontal dimension on two points")
ed.panel_set_value("25"); ed.panel_ok()
ok(abs(abs(m().pts[pts[5]][0] - m().pts[pts[6]][0]) - 25.0) < 1e-6, "the two points are 25 apart horizontally")
ed.panel_set_type("dim_v")
ed.panel_pick(Ls[2])
ok(ed.panel_info()["ready"] and len(ed.panel_info()["boxes"]) == 1, "Vertical dimension on a line")
ed.panel_clear()
# angle: L0 and L2 cross (L1 is parallel to L0)
ed.panel_set_type("dim_ang")
ed.panel_pick(Ls[0]); ed.panel_pick(Ls[1])
ad = ed.panel_info()["dim"]
ok(ad["ready"] and "Angle" in ad["label"] and ad["angle"] is None and w.panel_widgets["angle"] == {}, "two parallel lines: one angle, no choice offered")
ed.panel_clear()
ed.panel_pick(Ls[0]); ed.panel_pick(Ls[2])
ad = ed.panel_info()["dim"]
ok(ad["ready"] and ad["angle"] is not None, "two lines that cross: the panel offers the two angles")
ok(abs(ad["angle"]["acute"] + ad["angle"]["obtuse"] - 180.0) < 1e-9 and ad["angle"]["acute"] < 90.0 < ad["angle"]["obtuse"], "acute + obtuse = 180")
ok({"acute", "obtuse"} == set(w.panel_widgets["angle"]), "as two radio buttons")
ok(w.panel_widgets["angle"][ad["angle"]["kind"]].isChecked(), "the one under the cursor is the suggestion")
kind = "obtuse" if ad["angle"]["kind"] == "acute" else "acute"
w.panel_widgets["angle"][kind].click()
ok(ed.panel["angle"] == kind and ed.angle_prev is not None, "choosing one lights its sector in the sketch")
v = ed.panel_info()["dim"]
ok(abs(float(v["text"]) - ad["angle"][kind]) < 1e-6, "and the value box shows that sector's angle")
want = ad["angle"][kind]
ed.panel_ok()
a = cons("dim_ang")[-1]
ok(abs(a["value"] - want) < 1e-6, "the dimension has the angle that was chosen")
ok(ed.angle_prev is None, "the sector light goes out after OK")
ed.panel_pick(Ls[0]); ed.panel_pick(Ls[2])
ed.panel_set_angle("acute")
acute = ed.panel_info()["dim"]["angle"]["acute"]
ed.panel_set_value("40"); ed.panel_ok()
ok(abs(cons("dim_ang")[-1]["value"] - 40.0) < 1e-6 or ed.panel["note"], "an angle can be typed too")
ed.panel_cancel()
ok(ed.panel is None, "closed")

# ---- the panel survives the sketch being rebuilt (every OK, every pick does it) and the tables come back afterwards
dim_b.click()
ed.panel_set_type("dim_len"); ed.panel_pick(Ls[1])
w.update_all(keep_props=False, light=True)
ok(ed.panel is not None and ed.picks == [Ls[1]] and w.props_title.text() == "Dimension" and w.panel_widgets["boxes"][0].text, "a rebuild of the sketch redraws the panel with the picks in it")
ed.panel_cancel()
ok(hasattr(w, "sk_tables") and w.sk_tables["sid"] == ed.sk_id, "after closing the sketch's tables are back")

# ---- leaving the sketch with the panel open
rel_b.click()
w.leave_sketch()
ok(ed.panel is None and not rel_b.isChecked() and not w.b_ok.isHidden(), "leaving the sketch closes the panel")

print("FAILED:" if BAD else "ALL OK", BAD)
os._exit(1 if BAD else 0)
