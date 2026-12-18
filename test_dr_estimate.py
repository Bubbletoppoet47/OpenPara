"""Drawings (dev add-on drawings): Replace / Restore on a dimension (DRW-14) - a length, diameter or radius can be REPLACED by the fraction of an inch below or above what it measures, and then
says "~3 5/16″" instead of its number (the ~ tells an estimate from a true value); Restore brings the measured value back.  Here: the maths (no window), what the sheet says, the buttons of
the Nearest section, undo, the step kept with the dimension, an exact length, typed text, an angle, the file.   python test_dr_estimate.py"""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import json
import os
import sys
import tempfile

tmp = tempfile.mkdtemp(prefix="dr_fractab_")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tmp
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "dev_addons", "drawings"), os.path.join(HERE, "dev_addons", "workbench"), os.path.join(HERE, "shared"), HERE]
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

app = QApplication([])
import pm_app
pm_app.apply_theme(app)
import dr_annot as A
import dr_fraction as F
import dr_panels as PN
import dr_tab as T
import layoutprobe
import unitctl

T.DrawingTab.ASK_SHEET = False
FAILS = []
MINUS = F.MINUS


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def settle():
    for _ in range(3):
        app.processEvents()


def plate(w, h):
    import pm_model as pm
    import sk_tools as sk
    d = pm.Document()
    d.params = {"H": "10"}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    rc = sk.add_rect_corner(m, (0, 0), (w, h))
    m.add_con("dim_h", [("ln", rc["lns"][0])], value=float(w))
    m.add_con("dim_v", [("ln", rc["lns"][1])], value=float(h))
    m.add_circle(m.add_point(w / 2.0, h / 2.0), 8.0)
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    return json.loads(d.to_json())


ok(unitctl.length_unit() == "mm", "the program starts in millimetres (a fresh settings folder)")

# ---------------------------------------------------------------------------------------------------------------------------- the maths
ok(F.clean_est({"step": 16, "side": "lower"}) == {"step": 16, "side": "lower"} and F.clean_est({"step": "32", "side": "upper"}) == {"step": 32, "side": "upper"}, "an estimate is a step and a side")
ok(F.clean_est({"step": 12, "side": "lower"}) is None and F.clean_est({"step": 16, "side": "middle"}) is None and F.clean_est("x") is None and F.clean_est(None) is None, "anything else is not one")
ok(F.estimate_text(84.9, {"step": 16, "side": "lower"}) == "~3 5/16″" and F.estimate_text(84.9, {"step": 16, "side": "upper"}) == "~3 3/8″", "84.9 mm at 1/16: ~3 5/16″ below, ~3 3/8″ above")
ok(F.estimate_text(84.9 * 25.4, {"step": 16, "side": "lower"}) == "~84 7/8″" and F.estimate_text(84.9 * 25.4, {"step": 16, "side": "upper"}) == "~84 15/16″", "84.9 inches at 1/16: ~84 7/8″ (84 14/16) below, ~84 15/16″ above")
ok(F.estimate_text(84.9, {"step": 8, "side": "upper"}) == "~3 3/8″" and F.estimate_text(84.9, {"step": 8, "side": "lower"}) == "~3 1/4″", "1/8: ~3 1/4″ below, ~3 3/8″ above")
ok(F.estimate_text(84.9, {"step": 32, "side": "lower"}) == "~3 5/16″" and F.estimate_text(84.9, {"step": 32, "side": "upper"}) == "~3 11/32″", "1/32: ~3 5/16″ (3 10/32) below, ~3 11/32″ above")
ok(F.estimate_text(88.9, {"step": 16, "side": "lower"}) is None, "a length exactly on a fraction (3 1/2″) is true as measured: nothing is replaced")
ok(F.estimate_text(84.9, None) is None and F.estimate_text(84.9, {"step": 7, "side": "lower"}) is None, "no estimate, no text")
dia = {"type": "diameter", "refs": [{"r": 42.45}], "est": {"step": 16, "side": "upper"}}
rad = {"type": "radius", "refs": [{"r": 42.45}], "est": {"step": 16, "side": "lower"}}
ok(A.text(dia) == "~\u23003 3/8″" and A.text(rad) == "~R1 5/8″", "a diameter says ~⌀3 3/8″ (2 x 42.45 = 84.9 mm), a radius ~R1 5/8″ (the sign comes after the ~)")
ok(A.measured_text(dia) == "\u230084.9" and A.measured_text(rad) == "R42.45", "measured_text ignores the estimate")
ok(A.text(dict(dia, text="typed")) == "typed", "text typed over a dimension wins")
ok(A.text(dict(dia, refs=[{"r": 40.0}])) == "~\u23003 3/16″", "it is worked out from the model each time (a radius of 40 says ~⌀3 3/16″)")
ok(A.est_text({"type": "angle", "est": {"step": 16, "side": "lower"}}) is None, "an angle has none")

t = T.DrawingTab()
t.resize(1250, 800)
t.show()
settle()
cv, out = t.canvas, t.outline
t.d.set_show_units(False)                 # (this test is about estimates; the unit after a length is in test_dr_convert.py)
box = out.a_near
ok(out.frac_step == 16 and box.step() == 16, "the panel starts on 1/16")

# two parts: 88.9 x 25.4 mm (3 1/2 in x 1 in: exactly on a fraction) and 84.9 x 40 mm (between fractions)
m1 = t.d.add_model("Exact", "part", plate(88.9, 25.4), src="n1")
v1 = t.d.add_view(m1, "Top", (60, 60), scale=1.0)
m2 = t.d.add_model("Between", "part", plate(84.9, 40.0), src="n2")
v2 = t.d.add_view(m2, "Top", (60, 160), scale=1.0)
t.commit("views")
p1, p2 = t.d.projection(v1), t.d.projection(v2)
ex_h = t.d.add_dim(v1["id"], [A.pick(p1, (44.45, 25.4), 0.5)], "linear", "h")["id"]
t.d.place_annot(ex_h, (60, 40))
ex_v = t.d.add_dim(v1["id"], [A.pick(p1, (88.9, 12.7), 0.5)], "linear", "v")["id"]
t.d.place_annot(ex_v, (120, 60))
bt_h = t.d.add_dim(v2["id"], [A.pick(p2, (42.45, 40.0), 0.5)], "linear", "h")["id"]
t.d.place_annot(bt_h, (60, 130))
circ = A.pick(p2, (42.45 + 8.0, 20.0), 0.5)
bt_d = t.d.add_dim(v2["id"], [circ], "diameter")["id"]
t.d.place_annot(bt_d, (100, 160))
bt_r = t.d.add_dim(v2["id"], [circ], "radius")["id"]
t.d.place_annot(bt_r, (110, 170))
bt_a = t.d.add_dim(v2["id"], [A.pick(p2, (42.45, 40.0), 0.5), A.pick(p2, (84.9, 20.0), 0.5)], "angle")["id"]
t.d.place_annot(bt_a, (80, 150))
t.commit("dims")
ok(abs(A.value(t.d.annot(ex_h)) - 88.9) < 1e-9 and abs(A.value(t.d.annot(bt_h)) - 84.9) < 1e-9 and t.d.annot(bt_a)["type"] == "angle" and t.d.annot(bt_r)["type"] == "radius",
   "the dimensions: 88.9 and 84.9 mm long, a diameter, a radius, an angle")
cv.fit()
settle()


def pick(aid):
    cv.set_selected_annot(aid)
    settle()


def labels():
    """What the section writes next to the fractions (not the note under it)."""
    return " | ".join([box.measures.text(), box.gap_head.text()] + [r.sub.text() + " " + r.gap.text() for r in box.rows if r.isVisibleTo(box)])



def pick(aid):
    cv.set_selected_annot(aid)
    settle()


def says(aid):
    return cv.r.text_of(t.d.annot(aid))


# ---------------------------------------------------------------------------------------------------------------------------- Replace and Restore
pick(bt_h)
r0, r1 = box.rows
ok(r0.replace.isVisibleTo(box) and r1.replace.isVisibleTo(box) and r0.replace.isEnabled() and r1.replace.isEnabled(), "a length between two fractions: Replace on the Lower and on the Upper row")
ok(not box.restore.isEnabled() and not box.says.isVisibleTo(box), "nothing is replaced yet: Restore is greyed out, no line about the sheet")
ok(says(bt_h) == "84.9", "the sheet says what it measures")
n0 = len(t.undo_stack)
r0.replace.click()
settle()
ok(says(bt_h) == "~3 5/16″" and t.d.annot(bt_h)["est"] == {"step": 16, "side": "lower"}, "Replace on Lower: the sheet says ~3 5/16″ (84.9 mm)")
ok(len(t.undo_stack) == n0 + 1, "one step to undo")
ok(out.a_value.text() == "~3 5/16″", "the Says box of the Details says it too")
ok(box.restore.isEnabled() and box.says.isVisibleTo(box) and "~3 5/16″" in box.says.text(), "Restore is on and the section says what the sheet says: " + box.says.text())
r0, r1 = box.rows
ok(r0.replace.text() == "Replace" and not r0.replace.isEnabled() and r1.replace.text() == "Replace" and r1.replace.isEnabled(), "the Lower row is the one on the sheet: its Replace is greyed out, the Upper one can still be pressed")
ok(box.measures.text() == "Measures  84.9 mm", "the section still says what the model measures")
r1.replace.click()
settle()
ok(says(bt_h) == "~3 3/8″" and t.d.annot(bt_h)["est"]["side"] == "upper", "Replace on Upper: ~3 3/8″")
box.restore.click()
settle()
ok(says(bt_h) == "84.9" and "est" not in t.d.annot(bt_h) and not box.restore.isEnabled(), "Restore: it says 84.9 again and the estimate is gone")
n1 = len(t.undo_stack)
t.set_dim(bt_h, est=None)
ok(len(t.undo_stack) == n1, "Restore on a dimension that is not replaced is nothing to undo")
t.do_undo()
settle()
ok(says(bt_h) == "~3 3/8″", "undo takes the Restore back")
t.do_undo()
t.do_undo()
settle()
ok(says(bt_h) == "84.9" and "est" not in t.d.annot(bt_h), "undo takes the Replaces back")

# ---------------------------------------------------------------------------------------------------------------------------- the step is kept with the dimension
pick(bt_h)
box.btn[32].click()
settle()
box.rows[1].replace.click()
settle()
ok(says(bt_h) == "~3 11/32″" and t.d.annot(bt_h)["est"] == {"step": 32, "side": "upper"}, "replaced at 1/32 (Upper): ~3 11/32″, and the step is stored with the dimension")
box.btn[8].click()
settle()
ok(says(bt_h) == "~3 11/32″", "another step picked later does not change a dimension that is replaced")
ok(all(r.replace.isEnabled() for r in box.rows if r.isVisibleTo(box)), "its rows are not greyed out while the section shows another step")
box.btn[32].click()
settle()
ok(not box.rows[1].replace.isEnabled() and box.rows[0].replace.isEnabled(), "back on 1/32 the Upper row is greyed out again")
pick(bt_d)
ok(says(bt_d) == "\u230016", "another dimension is not touched")
box.btn[16].click()
settle()

# ---------------------------------------------------------------------------------------------------------------------------- diameter, radius, exact, angle
pick(bt_d)
box.rows[1].replace.click()
settle()
ok(says(bt_d) == "~\u230011/16″", "a diameter of 16 mm, Upper at 1/16: ~⌀11/16″ (" + says(bt_d) + ")")
pick(bt_r)
box.rows[0].replace.click()
settle()
ok(says(bt_r) == "~R5/16″", "a radius of 8 mm, Lower at 1/16: ~R5/16″ (" + says(bt_r) + ")")
pick(ex_h)
ok(len([r for r in box.rows if r.isVisibleTo(box)]) == 1 and box.rows[0].replace.isVisibleTo(box) and box.rows[0].replace.isEnabled(), "a length exactly on a fraction has one row (Exact); its Replace says the fraction with no ~ (DRW-15, test_dr_convert.py)")
ok(not box.restore.isEnabled(), "and nothing to restore")
ok(says(ex_h) == "88.9", "it says what it measures")
t.set_dim(ex_h, est={"step": 16, "side": "lower"})
settle()
ok(says(ex_h) == "88.9", "a replace that is forced on an exact length still says the true value (no ~)")
t.set_dim(ex_h, est=None)
pick(bt_a)
ok(not box.isVisibleTo(out), "an angle has no Nearest section, so no Replace")
n2 = len(t.undo_stack)
t.set_dim(bt_a, est={"step": 16, "side": "lower"})
ok("est" not in t.d.annot(bt_a) and len(t.undo_stack) == n2, "and an estimate is refused on it")
t.set_dim(bt_h, est={"step": 12, "side": "lower"})
ok("est" not in t.d.annot(bt_h) or t.d.annot(bt_h)["est"]["step"] != 12, "a step that is not 8, 16 or 32 is refused")

# ---------------------------------------------------------------------------------------------------------------------------- typed text
pick(bt_h)
t.set_dim(bt_h, est={"step": 16, "side": "lower"})
settle()
t.set_dim(bt_h, text="84.9 +0.1")
settle()
ok(says(bt_h) == "84.9 +0.1" and "est" not in t.d.annot(bt_h), "typing over a replaced dimension: what was typed is what it says, and the estimate is gone")
pick(bt_h)
ok(all(not r.replace.isEnabled() for r in box.rows if r.isVisibleTo(box)), "while text is typed over a dimension Replace is greyed out")
ok("Reset to measured" in box.rows[0].replace.toolTip(), "and says why: " + box.rows[0].replace.toolTip())
n3 = len(t.undo_stack)
t.set_dim(bt_h, est={"step": 16, "side": "lower"})
ok("est" not in t.d.annot(bt_h) and len(t.undo_stack) == n3, "an estimate cannot be forced over typed text")
t.set_dim(bt_h, text=None)
settle()
pick(bt_h)
ok(says(bt_h) == "84.9" and all(r.replace.isEnabled() for r in box.rows if r.isVisibleTo(box)), "Reset to measured, and Replace works again")

# the Says box and the dimension's dialog leave an estimate as it is
t.set_dim(bt_h, est={"step": 16, "side": "lower"})
settle()
pick(bt_h)
out.a_value.setFocus()
out.dim_text_edited()
ok(t.d.annot(bt_h).get("est") == {"step": 16, "side": "lower"} and "text" not in t.d.annot(bt_h), "the Says box left as it was does not freeze the estimate as typed text: it is still an estimate")
t.ask_dim = lambda a: (cv.r.text_of(a), a.get("dec"))
t.edit_item_text(bt_h)
ok(t.d.annot(bt_h).get("est") == {"step": 16, "side": "lower"} and "text" not in t.d.annot(bt_h), "the dimension's dialog closed with OK, nothing changed: still an estimate")
t.ask_dim = lambda a: ("about 85", None)
t.edit_item_text(bt_h)
ok(says(bt_h) == "about 85" and "est" not in t.d.annot(bt_h), "text typed in the dialog replaces it")
t.set_dim(bt_h, text=None)

# ---------------------------------------------------------------------------------------------------------------------------- the picture
t.set_dim(bt_h, est={"step": 16, "side": "lower"})
pick(bt_h)
out.resize(330, 760)
settle()
shot = os.path.join(tmp, "estimate.png")
out.details.grab().save(shot)
ok(os.path.getsize(shot) > 2000, "the Details page with an estimate can be drawn")
print("picture:", shot)
page = out.details.widget(4)
ok(page.horizontalScrollBar().maximum() == 0, "in a narrow panel the page still has no sideways scroll (" + layoutprobe.report(page.widget(), 150) + ")")

# ---------------------------------------------------------------------------------------------------------------------------- the file
t.set_dim(bt_h, est={"step": 8, "side": "upper"})
t.set_dim(bt_d, est={"step": 16, "side": "upper"})
text = t.d.to_json()
d2 = type(t.d).from_json(text)
ok(d2.annot(bt_h)["est"] == {"step": 8, "side": "upper"} and d2.annot(bt_d)["est"] == {"step": 16, "side": "upper"}, "the estimates are in the file and come back")
ok(A.text(d2.annot(bt_h)).startswith("~"), "and the sheet says them again: " + A.text(d2.annot(bt_h)))
data = json.loads(text)
for dm in data["dims"]:
    if dm["id"] == bt_h:
        dm["est"] = {"step": 5, "side": "lower"}
    if dm["id"] == bt_a:
        dm["est"] = {"step": 16, "side": "lower"}
    if dm["id"] == bt_r:
        dm["est"] = "junk"
d3 = type(t.d).from_json(json.dumps(data))
ok("est" not in d3.annot(bt_h) and "est" not in d3.annot(bt_a) and "est" not in d3.annot(bt_r), "a damaged estimate, or one on an angle, is dropped when the file opens; the dimensions stay")
ok(d3.annot(bt_h)["type"] == "linear" and A.text(d3.annot(bt_h)) == "84.9", "... and say what they measure")

t.close()
print("\nALL OK" if not FAILS else f"\n{len(FAILS)} FAILED")
sys.exit(1 if FAILS else 0)
