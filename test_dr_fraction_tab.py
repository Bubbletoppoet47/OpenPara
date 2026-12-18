"""Drawings (dev add-on drawings): the Nearest section in the Details of a dimension (DRW-11) - in the window: it shows for a length, a diameter and a radius and not for an angle, the lower and
upper fraction at 1/8, 1/16 and 1/32 (the step is chosen in the section and kept for the next dimension and the next run), the exact case (one row), what the MODEL measures (a typed-over
text changes nothing), the unit of the program written once (millimetres, then inches after File > Units), Copy to the clipboard, the ruler.   python test_dr_fraction_tab.py"""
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
ok(F.load_step() == 16, "no step chosen yet: 1/16")

t = T.DrawingTab()
t.resize(1250, 800)
t.show()
settle()
cv, out = t.canvas, t.outline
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


# ---------------------------------------------------------------------------------------------------------------------------- between two fractions, millimetres
pick(bt_h)
ok(out.details.currentIndex() == 4 and out.cur_kind == "annot", "the Details of a dimension are the page they were")
ok(box.isVisibleTo(out), "a length has the Nearest section")
r0, r1 = box.rows
ok(r0.kind.text() == "Lower" and r0.big.text() == "3 5/16″" and r1.kind.text() == "Upper" and r1.big.text() == "3 3/8″", "84.9 mm at 1/16: Lower 3 5/16, Upper 3 3/8")
ok(r0.sub.text() == "84.14" and r0.gap.text() == MINUS + "0.76", "millimetres: the lower is 84.14, the gap -0.76")
ok(r1.sub.text() == "85.73  (3 6/16)" and r1.gap.text() == "+0.83", "millimetres: the upper is 85.73 (3 6/16), the gap +0.83")
ok(box.measures.text() == "Measures  84.9 mm" and box.gap_head.text() == "gap (mm)", "'Measures 84.9 mm' and the column says gap (mm)")
ok(" in" not in labels() and "inch" not in labels().lower(), "the program is in millimetres: no inch figure beside the fractions")
ok(box.step() == 16 and box.btn[16].isChecked() and not box.btn[8].isChecked() and not box.btn[32].isChecked(), "1/16 is the step chosen in the control")
ok(not box.near.isVisibleTo(box), "no note about neighbours when it is not exact")

# ---------------------------------------------------------------------------------------------------------------------------- the step
box.btn[8].click()
settle()
ok(out.frac_step == 8 and r0.big.text() == "3 1/4″" and r0.sub.text() == "82.55  (3 2/8)" and r1.big.text() == "3 3/8″" and r1.sub.text() == "85.73", "1/8: Lower 3 1/4 (3 2/8), Upper 3 3/8")
ok(F.load_step() == 8, "the choice is written to the preferences")
box.btn[32].click()
settle()
ok(r0.big.text() == "3 5/16″" and r0.sub.text().endswith("(3 10/32)") and r1.big.text() == "3 11/32″" and r1.gap.text() == "+0.03", "1/32: Lower 3 5/16 (3 10/32), Upper 3 11/32, gap +0.03 mm")
ok(box.btn[32].isChecked() and not box.btn[8].isChecked(), "one step is chosen at a time")
pick(bt_d)
ok(box.step() == 32 and out.frac_step == 32, "the step is kept for the next dimension picked")
pick(bt_h)
box.btn[16].click()
settle()
ok(r0.big.text() == "3 5/16″" and r1.big.text() == "3 3/8″", "back to 1/16")

# ---------------------------------------------------------------------------------------------------------------------------- Copy
r0.copy.click()
settle()
ok(QApplication.clipboard().text() == '3 5/16"', "Copy puts 3 5/16\" on the clipboard (the straight inch mark)")
ok(r0.copy.text() == "Copied", "and says so for a moment")
r1.copy.click()
ok(QApplication.clipboard().text() == '3 3/8"', "Copy of the upper row: 3 3/8\"")

# ---------------------------------------------------------------------------------------------------------------------------- what the model measures, not what is typed
n_undo = len(t.undo_stack)
t.set_dim(bt_h, text="3 1/4 TYP")
settle()
ok(out.a_value.text() == "3 1/4 TYP", "the dimension says what was typed over it")
ok(box.isVisibleTo(out) and r0.big.text() == "3 5/16″" and r1.big.text() == "3 3/8″" and box.measures.text() == "Measures  84.9 mm", "Nearest still rounds what the model measures (84.9 mm)")
t.set_dim(bt_h, text=None)
settle()

# ---------------------------------------------------------------------------------------------------------------------------- exactly on a fraction
pick(ex_h)
ok(box.isVisibleTo(out) and r0.isVisibleTo(box) and not r1.isVisibleTo(box), "88.9 mm is exactly 3 1/2: one row")
ok(r0.kind.text() == "Exact" and r0.big.text() == "3 1/2″" and r0.sub.text() == "88.90  (3 8/16)" and r0.gap.text() == "0.00", "Exact 3 1/2 (3 8/16), gap 0.00")
ok(box.near.isVisibleTo(box) and box.near.text() == "One step down is 3 7/16″, one step up is 3 9/16″.", "the neighbours one step down and up are named")
ok(box.ruler.res.exact and box.ruler.res.marker == 0.5, "the ruler has the marker on the middle tick")
pick(ex_v)
ok(r0.kind.text() == "Exact" and r0.big.text() == "1″" and r0.sub.text() == "25.40" and box.near.text().startswith("One step down is 15/16"), "25.4 mm is exactly 1 in: a whole number, neighbours 15/16 and 1 1/16")
ok(box.measures.text() == "Measures  25.4 mm", "'Measures 25.4 mm'")

# ---------------------------------------------------------------------------------------------------------------------------- a diameter, a radius, an angle
pick(bt_d)
box.btn[16].click()
settle()
ok(box.isVisibleTo(out) and r0.big.text() == "5/8″" and r0.sub.text() == "15.88  (10/16)" and r1.big.text() == "11/16″", "diameter 16 mm: Lower 5/8 (10/16), Upper 11/16 (no whole number under an inch)")
ok(box.measures.text() == "Measures  16 mm", "it measures the diameter: 16 mm")
pick(bt_r)
ok(box.isVisibleTo(out) and r0.big.text() == "5/16″" and r1.big.text() == "3/8″" and box.measures.text() == "Measures  8 mm", "radius 8 mm: Lower 5/16, Upper 3/8")
pick(bt_a)
ok(out.details.currentIndex() == 4 and not box.isVisibleTo(out), "an angle has no Nearest section")
ok(out.a_value.text().endswith("°"), "(the angle page is the same page, its value in degrees)")
pick(bt_h)
ok(box.isVisibleTo(out), "a length again: the section is back")

# ---------------------------------------------------------------------------------------------------------------------------- the units of the program
ok(unitctl.set_units(new_system="US (in, lbf, psi)"), "File > Units: US (in, lbf, psi)")
settle()
ok(r0.big.text() == "3 5/16″" and r0.sub.text() == "3.3125" and r0.gap.text() == MINUS + "0.0300", "inches: the same fractions, the lower is 3.3125, the gap -0.0300")
ok(r1.sub.text() == "3.3750  (3 6/16)" and r1.gap.text() == "+0.0325", "inches: the upper is 3.3750 (3 6/16), the gap +0.0325")
ok(box.measures.text() == "Measures  3.3425 in" and box.gap_head.text() == "gap (in)", "'Measures 3.3425 in' and gap (in): the unit once")
ok("mm" not in labels(), "the program is in inches: no millimetre figure beside the fractions")
pick(ex_h)
ok(r0.sub.text() == "3.5000  (3 8/16)" and r0.gap.text() == "0.0000" and box.measures.text() == "Measures  3.5 in", "exact, in inches: 3.5000, gap 0.0000")
pick(bt_d)
ok(r0.big.text() == "5/8″" and r0.sub.text() == "0.6250  (10/16)" and r0.gap.text() == MINUS + "0.0049", "diameter in inches: 5/8 (0.6250), gap -0.0049")
unitctl.set_units(new_system="Metric (mm, kg, N, s, MPa)")
settle()
ok(box.gap_head.text() == "gap (mm)" and r0.sub.text() == "15.88  (10/16)", "back to millimetres: the numbers follow at once")

# ---------------------------------------------------------------------------------------------------------------------------- the step is kept
box.btn[8].click()
settle()
ok(F.load_step() == 8, "1/8 chosen and written")
t2 = T.DrawingTab()
t2.resize(900, 700)
t2.show()
settle()
ok(t2.outline.frac_step == 8 and t2.outline.a_near.step() == 8, "a new Drawing opens on the step chosen last (1/8)")
t2.close()

# ---------------------------------------------------------------------------------------------------------------------------- the picture
out.details.setMinimumHeight(0)
pick(bt_h)
box.btn[16].click()
settle()
img = box.ruler.grab().toImage()
sel = QColor(PN.SEL)
dots = sum(1 for x in range(img.width()) for y in range(img.height()) if QColor(img.pixel(x, y)).rgb() == sel.rgb())
ok(dots > 20, f"the ruler draws the marker dot ({dots} pixels)")
shot = os.path.join(tmp, "nearest.png")
out.details.grab().save(shot)
ok(os.path.getsize(shot) > 2000, "the Details page can be drawn")
print("picture:", shot)

# a narrow panel: nothing is cut off sideways (the page scrolls up and down only)
out.resize(260, 700)
settle()
page = out.details.widget(4)
ok(page.horizontalScrollBar().maximum() == 0, "in a narrow panel the page has no sideways scroll (" + layoutprobe.report(page.widget(), 150) + ")")
ok(box.width() <= page.viewport().width(), f"the section fits the width of the panel ({box.width()} <= {page.viewport().width()}; page asks {page.widget().minimumSizeHint().width()})")

t.close()
print("\nALL OK" if not FAILS else f"\n{len(FAILS)} FAILED")
sys.exit(1 if FAILS else 0)
