"""Drawings (dev add-on drawings): Convert to Fractions and units on dimensions (DRW-15).  A length dimension that is exactly on a sixteenth of an inch (0.5625 = 9/16″) can say the fraction
instead of the decimal, with NO ~ (nothing is estimated): the Convert to Fractions button of the Annotation ribbon does every dimension at once, and the Replace button on the Exact row of
the Details does one.  A measured length also says its unit ("100 mm", 1.5″) unless the Sheet details say not.   python test_dr_convert.py"""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import json
import os
import sys
import tempfile

tmp = tempfile.mkdtemp(prefix="dr_convert_")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tmp
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "dev_addons", "drawings"), os.path.join(HERE, "dev_addons", "workbench"), os.path.join(HERE, "shared"), HERE]
from PyQt6.QtWidgets import QApplication

app = QApplication([])
import pm_app
pm_app.apply_theme(app)
import dr_annot as A
import dr_fraction as F
import dr_model as M
import dr_panels as PN
import dr_render as R
import dr_tab as T
import layoutprobe
import unitctl

T.DrawingTab.ASK_SHEET = False
FAILS = []
IN = 25.4


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def settle():
    for _ in range(3):
        app.processEvents()


def plate(w, h, r=8.0):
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
    m.add_circle(m.add_point(w / 2.0, h / 2.0), float(r))
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    return json.loads(d.to_json())


ok(unitctl.length_unit() == "mm", "the program starts in millimetres (a fresh settings folder)")

# ---------------------------------------------------------------------------------------------------------------------------- the maths (no window)
ok(F.clean_frac({"step": 16}) == {"step": 16} and F.clean_frac({"step": "32"}) == {"step": 32} and F.clean_frac({"step": 12}) is None and F.clean_frac("x") is None and F.clean_frac(None) is None,
   "a conversion is a step (8, 16 or 32) and nothing else")
ok(F.fraction_text(0.5625 * IN, {"step": 16}) == "9/16″", "0.5625 in is 9/16″ (no ~)")
ok(F.fraction_text(88.9, {"step": 16}) == "3 1/2″" and F.fraction_text(25.4, {"step": 16}) == "1″" and F.fraction_text(12.7, {"step": 16}) == "1/2″" and F.fraction_text(6.35, {"step": 16}) == "1/4″",
   "3 1/2″, 1″, 1/2″, 1/4″: eighths and quarters are on a sixteenth and say their reduced fraction")
ok(F.fraction_text(0.5625 * IN, {"step": 8}) is None and F.fraction_text(0.5625 * IN, {"step": 32}) == "9/16″", "9/16 is not on an eighth, and it is on a thirty-second (reduced)")
ok(F.fraction_text(84.9, {"step": 16}) is None and F.fraction_text(84.9, None) is None, "a length that is not on the step says nothing: it is not converted; no conversion, no text")
ok(F.fraction_text(0.5625 * IN, {"step": 16}, "⌀") == "⌀9/16″" and F.fraction_text(0.5625 * IN, {"step": 16}, "R") == "R9/16″", "the diameter and radius signs come first")
ok(F.is_exact(0.5625 * IN) and F.is_exact(0.5625 * IN * 1.0000000001 + 0.0) and not F.is_exact(0.5625 * IN + 0.001), "exact is the test of the Exact row of Nearest: float noise is exact, 0.001 mm off is not")
ok(F.is_exact(14.2875) == F.nearest(14.2875, 16).exact, "the same answer as Nearest's Exact row")
dia = {"type": "diameter", "refs": [{"r": 0.5625 * IN / 2}], "frac": {"step": 16}}
rad = {"type": "radius", "refs": [{"r": 0.5625 * IN}], "frac": {"step": 16}}
lin = {"type": "linear", "frac": {"step": 16}}
ok(A.text(dia) == "⌀9/16″" and A.text(rad) == "R9/16″", "a diameter of 0.5625 in says ⌀9/16″, a radius R9/16″: no ~")
ok(A.text(dict(dia, refs=[{"r": 8.0}]), unit=" mm") == "⌀16 mm", "when the model changes and it is no longer on the fraction it says what it measures (with its unit), not a wrong fraction")
ok(A.text(dict(dia, text="typed")) == "typed" and A.text(dict(dia, refs=[{"r": 42.45}], est={"step": 16, "side": "upper"}, frac=None)) == "~\u23003 3/8″", "typed text wins; an estimate still says ~")
ok(A.measured_text(dia) == "⌀14.2875" and A.measured_text(dia, unit=" mm") == "⌀14.2875 mm", "measured_text ignores the conversion")
ok(A.fraction_text({"type": "angle", "frac": {"step": 16}}) is None, "an angle has none")
ok([A.unit_mark(u) for u in ("mm", "cm", "m", "in", "ft", "", None)] == [" mm", " cm", " m", "″", "′", "", ""], "the mark after a length: ' mm', the inch and foot marks closed up, none for none")
ok(A.text(dict(dia, frac=None), None, None, None, " mm") == "⌀14.2875 mm" and A.text(dict(rad, frac=None), None, None, None, " mm") == "R14.2875 mm", "diameter and radius say the unit after the number")

# ---------------------------------------------------------------------------------------------------------------------------- the window
t = T.DrawingTab()
t.resize(1250, 800)
t.show()
settle()
cv, out = t.canvas, t.outline
box = out.a_near

# an exact part: 88.9 x 25.4 mm (3 1/2 in x 1 in); a part with a 9/16 in hole (radius 9/32 in: on a thirty-second but not a sixteenth) and 84.9 mm between fractions
m1 = t.d.add_model("Exact", "part", plate(88.9, 25.4), src="n1")
v1 = t.d.add_view(m1, "Top", (60, 60), scale=1.0)
m2 = t.d.add_model("Between", "part", plate(84.9, 40.0, r=0.5625 * IN / 2), src="n2")
v2 = t.d.add_view(m2, "Top", (60, 160), scale=1.0)
t.commit("views")
p1, p2 = t.d.projection(v1), t.d.projection(v2)
ex_h = t.d.add_dim(v1["id"], [A.pick(p1, (44.45, 25.4), 0.5)], "linear", "h")["id"]
t.d.place_annot(ex_h, (60, 40))
ex_v = t.d.add_dim(v1["id"], [A.pick(p1, (88.9, 12.7), 0.5)], "linear", "v")["id"]
t.d.place_annot(ex_v, (120, 60))
bt_h = t.d.add_dim(v2["id"], [A.pick(p2, (42.45, 40.0), 0.5)], "linear", "h")["id"]
t.d.place_annot(bt_h, (60, 130))
circ = A.pick(p2, (42.45 + 0.5625 * IN / 2, 20.0), 0.5)
bt_d = t.d.add_dim(v2["id"], [circ], "diameter")["id"]
t.d.place_annot(bt_d, (100, 160))
bt_r = t.d.add_dim(v2["id"], [circ], "radius")["id"]
t.d.place_annot(bt_r, (110, 170))
bt_a = t.d.add_dim(v2["id"], [A.pick(p2, (42.45, 40.0), 0.5), A.pick(p2, (84.9, 20.0), 0.5)], "angle")["id"]
t.d.place_annot(bt_a, (80, 150))
t.commit("dims")
ok(abs(A.value(t.d.annot(ex_h)) - 88.9) < 1e-9 and abs(A.value(t.d.annot(bt_d)) - 0.5625 * IN) < 1e-9 and abs(A.value(t.d.annot(bt_r)) - 0.5625 * IN / 2) < 1e-9, "the dimensions: 88.9 mm, a 9/16 in diameter, its radius, an angle")
cv.fit()
settle()


def pick(aid):
    cv.set_selected_annot(aid)
    settle()


def says(aid):
    return cv.r.text_of(t.d.annot(aid))


def darkest(b):
    """How dark the darkest pixel of a button is (its text): a greyed out button's text is light."""
    from PyQt6.QtGui import QColor
    im = b.grab().toImage()
    return min(sum(QColor(im.pixel(x, y)).getRgb()[:3]) for x in range(im.width()) for y in range(im.height()))


def dim(aid):
    return t.d.annot(aid)


# ---------------------------------------------------------------------------------------------------------------------------- units on dimensions
ok(t.d.show_units is True, "a new drawing says the unit of a length")
ok(says(ex_h) == "88.9 mm" and says(bt_h) == "84.9 mm", "a length says its unit by default: '88.9 mm'")
ok(says(bt_d) == "⌀14.29 mm" and says(bt_r) == "R7.144 mm", "a diameter and a radius too: ⌀14.29 mm, R7.144 mm (four significant digits)")
ang0 = says(bt_a)
ok(ang0.endswith("°") and "mm" not in ang0, "an angle keeps its degree sign and gets no unit: " + ang0)
t.set_dim(ex_h, dec=2)
ok(says(ex_h) == "88.90 mm", "the decimals of a dimension keep their zeros and the unit goes after them")
t.set_dim(ex_h, dec=None)
pick(ex_h)
ok(out.a_value.text() == "88.9 mm", "the Details say what the dimension says, with its unit")
out.tree.setCurrentItem(out.tree.topLevelItem(0))
settle()
ok(out.cur_kind == "sheet" and out.details.currentIndex() == 1 and out.sh_units.isChecked(), "the Sheet details have 'Show units on dimensions', ticked")
# the Sheet details
n0 = len(t.undo_stack)
out.sh_units.setChecked(False)
out.units_shown_edited()
settle()
ok(t.d.show_units is False and says(ex_h) == "88.9" and says(bt_d) == "⌀14.29" and len(t.undo_stack) == n0 + 1, "Show units off: the lengths say only their numbers, one step to undo")
t.do_undo()
settle()
ok(t.d.show_units is True and says(ex_h) == "88.9 mm", "undo: the units are back")
t.do_redo()
settle()
ok(t.d.show_units is False and says(ex_h) == "88.9", "redo")
text = t.d.to_json()
ok(json.loads(text)["units"] is False and type(t.d).from_json(text).show_units is False, "the setting is in the file and comes back")
old = json.loads(text)
old.pop("units")
ok(type(t.d).from_json(json.dumps(old)).show_units is True, "a file from before has no setting: its lengths say their unit now")
t.do_undo()
settle()
ok(t.d.show_units is True, "(units on again)")
# typed text and the unit
t.set_dim(bt_h, text="84.9 REF")
ok(says(bt_h) == "84.9 REF", "text typed over a dimension is never given a unit")
t.set_dim(bt_h, text=None)
ok(says(bt_h) == "84.9 mm", "and it says what it measures, with its unit, again")
# the unit follows File > Units
ok(unitctl.set_units(new_system="US (in, lbf, psi)"), "File > Units: US (in, lbf, psi)")
settle()
ok(says(ex_h) == "3.5″" and says(bt_d) == "⌀0.5625″", "in inches the mark closes up: 3.5″, ⌀0.5625″")
unitctl.set_units(new_system="Metric (mm, kg, N, s, MPa)")
settle()
ok(says(ex_h) == "88.9 mm", "back in millimetres: 88.9 mm")

# ---------------------------------------------------------------------------------------------------------------------------- the Convert to Fractions button
ok("fractions" in t.act and t.act["fractions"].isEnabled(), "the Annotation ribbon has the button")
ok(t.ribbon.tabText(1) == "Annotation" and t.ribbon.widget(1).findChildren(type(t.act["fractions"])) and t.act["fractions"].text().replace("\n", " ") == "Convert to Fractions", "on the Annotation page, named Convert to Fractions")
n0 = len(t.undo_stack)
t.act["fractions"].click()
settle()
ok(says(ex_h) == "3 1/2″" and says(ex_v) == "1″", "the lengths that are exactly on a sixteenth say their fraction: 3 1/2″, 1″")
ok(says(bt_d) == "⌀9/16″", "the diameter of 0.5625 in says ⌀9/16″")
ok("~" not in says(ex_h) + says(ex_v) + says(bt_d), "none of them has a ~: nothing was estimated")
ok(says(bt_h) == "84.9 mm" and says(bt_r) == "R7.144 mm", "the ones that are not on a sixteenth stay as they were (84.9 mm; the radius 9/32 in is on a thirty-second only)")
ok(says(bt_a) == ang0, "the angle is left alone: " + says(bt_a))
ok(dim(ex_h)["frac"] == {"step": 16} and "frac" not in dim(bt_h) and "frac" not in dim(bt_a) and "est" not in dim(ex_h), "they keep a conversion, the others none")
ok(len(t.undo_stack) == n0 + 1, "one step to undo")
msg = t.status.text() if hasattr(t.status, "text") else ""
ok("Converted 3 dimensions to fractions" in msg and "2 are not on a sixteenth" in msg, "the status line says what was done and what was left: " + msg)
n1 = len(t.undo_stack)
t.act["fractions"].click()
settle()
ok(len(t.undo_stack) == n1 and "already" in t.status.text(), "pressed again: nothing new to convert, nothing to undo: " + t.status.text())
t.do_undo()
settle()
ok(says(ex_h) == "88.9 mm" and says(bt_d) == "⌀14.29 mm" and "frac" not in dim(ex_h), "undo: back to the decimals")
t.do_redo()
settle()
ok(says(ex_h) == "3 1/2″" and says(bt_d) == "⌀9/16″", "redo")
# the rest are estimated with the existing Replace
pick(bt_h)
box.rows[0].replace.click()
settle()
ok(says(bt_h) == "~3 5/16″" and says(ex_h) == "3 1/2″" and says(bt_d) == "⌀9/16″", "an inexact one is estimated with Replace (~3 5/16″); the converted ones are as they were")
# the Details of a converted dimension
pick(ex_h)
visible = [r for r in box.rows if r.isVisibleTo(box)]
ok(len(visible) == 1 and visible[0].side == "exact" and visible[0].replace.isVisibleTo(box) and not visible[0].replace.isEnabled(), "its Exact row has Replace, greyed out: the sheet says this fraction now")
ok(box.restore.isEnabled() and "no ~" in box.says.text() and "3 1/2" in box.says.text(), "Restore is on and the note says what the sheet says: " + box.says.text())
box.restore.click()
settle()
ok(says(ex_h) == "88.9 mm" and "frac" not in dim(ex_h) and not box.restore.isEnabled(), "Restore brings the decimal back (88.9 mm) and the conversion is gone")
t.do_undo()
settle()
ok(says(ex_h) == "3 1/2″", "undo of the Restore")
t.do_undo()
t.do_undo()
settle()
ok(says(ex_h) == "88.9 mm" and says(bt_h) == "84.9 mm" and says(bt_d) == "⌀14.29 mm", "(everything back to measured)")

# ---------------------------------------------------------------------------------------------------------------------------- Replace on the Exact row: one dimension
pick(ex_h)
visible = [r for r in box.rows if r.isVisibleTo(box)]
ok(len(visible) == 1 and visible[0].side == "exact" and visible[0].replace.isVisibleTo(box) and visible[0].replace.isEnabled(), "a length exactly on a fraction: one Exact row and its Replace works")
ok("no ~" in visible[0].replace.toolTip() or "There is no ~" in visible[0].replace.toolTip(), "its tooltip says there is no ~ in front")
n0 = len(t.undo_stack)
visible[0].replace.click()
settle()
ok(says(ex_h) == "3 1/2″" and dim(ex_h)["frac"] == {"step": 16} and len(t.undo_stack) == n0 + 1, "Replace on the Exact row: it says 3 1/2″, one step to undo")
ok(says(ex_v) == "25.4 mm", "another dimension is not touched")
row = [r for r in box.rows if r.isVisibleTo(box)][0]
ok(not row.replace.isEnabled() and box.restore.isEnabled(), "Replace is greyed out now, Restore is on")
ok(darkest(row.replace) > darkest(row.copy) + 100 and darkest(box.restore) < darkest(row.replace), "and it LOOKS grey (the theme gives every widget the same text colour: the button has its own rule), Restore does not")
t.set_dim(ex_h, est={"step": 16, "side": "lower"})
ok("frac" not in dim(ex_h) and says(ex_h) == "88.9 mm", "an estimate over a conversion takes it off; the length is exactly on a fraction, so it says its true value, with no ~")
t.set_dim(ex_h, est=None)
ok("frac" not in dim(ex_h) and "est" not in dim(ex_h) and says(ex_h) == "88.9 mm", "(back to measured)")
# a conversion and an estimate: the last one wins
t.set_dim(bt_h, est={"step": 16, "side": "upper"})
ok("est" in dim(bt_h) and "frac" not in dim(bt_h), "an estimate on a dimension")
t.set_dim(bt_h, frac={"step": 16})
ok("frac" in dim(bt_h) and "est" not in dim(bt_h), "a conversion takes the estimate off (the last one wins)")
ok(says(bt_h) == "84.9 mm", "it is not on a fraction, so it says what it measures (84.9 mm)")
pick(bt_h)
ok("no longer exactly" in box.says.text(), "and the Details say why: " + box.says.text())
t.set_dim(bt_h, frac=None)
t.set_dim(bt_h, est={"step": 16, "side": "upper"})
ok("est" in dim(bt_h) and "frac" not in dim(bt_h), "and an estimate takes a conversion off")
t.set_dim(bt_h, est=None)
# the model changes under a converted dimension
t.set_dim(bt_d, frac={"step": 16})
ok(says(bt_d) == "⌀9/16″", "a converted diameter says ⌀9/16″")
dim(bt_d)["refs"][0]["r"] = 8.0
ok(says(bt_d) == "⌀16 mm" and dim(bt_d)["frac"] == {"step": 16}, "the model changed: it says what it measures now (⌀16 mm), not a wrong fraction")
dim(bt_d)["refs"][0]["r"] = 0.5625 * IN / 2
ok(says(bt_d) == "⌀9/16″", "and the fraction again when the length is back on it")
t.set_dim(bt_d, frac=None)

# ---------------------------------------------------------------------------------------------------------------------------- typed text, an angle, a bad step
n0 = len(t.undo_stack)
t.set_dim(ex_v, text="1 REF")
t.set_dim(ex_v, frac={"step": 16})
ok("frac" not in dim(ex_v) and says(ex_v) == "1 REF" and len(t.undo_stack) == n0 + 1, "a conversion cannot be forced over typed text")
t.act["fractions"].click()
settle()
ok(says(ex_v) == "1 REF" and "text typed over" in t.status.text(), "the button leaves text that was typed over a dimension alone and says so: " + t.status.text())
ok(says(ex_h) == "3 1/2″" and says(bt_d) == "⌀9/16″", "and still converts the others")
t.set_dim(ex_v, text=None)
t.set_dim(bt_a, frac={"step": 16})
ok("frac" not in dim(bt_a), "an angle cannot be converted")
n0 = len(t.undo_stack)
t.set_dim(ex_h, frac={"step": 5})
ok(len(t.undo_stack) == n0, "a step that is not 8, 16 or 32 is refused")
try:
    t.d.set_dim(ex_h, frac={"step": 5})
    ok(False, "the model refuses a bad step")
except M.DrawingError:
    ok(True, "the model refuses a bad step")
try:
    t.d.set_dim(bt_a, frac={"step": 16})
    ok(False, "the model refuses an angle")
except M.DrawingError:
    ok(True, "the model refuses an angle")
ok(t.d.convert_fractions(32)["converted"] >= 1 and says(bt_r) == "R9/32″", "at thirty-seconds the radius of 9/32 in converts too (the model's call): " + says(bt_r))
t.d.convert_fractions(16)

# ---------------------------------------------------------------------------------------------------------------------------- a sheet with nothing to convert
t2 = T.DrawingTab()
t2.show()
settle()
u0 = len(t2.undo_stack)
t2.act["fractions"].click()
settle()
ok("no dimensions" in t2.status.text().lower() and len(t2.undo_stack) == u0, "an empty sheet: the button says there is nothing to convert and changes nothing: " + t2.status.text())

# ---------------------------------------------------------------------------------------------------------------------------- the file
text = t.d.to_json()
d2 = type(t.d).from_json(text)
ok(d2.annot(ex_h)["frac"] == {"step": 16} and A.text(d2.annot(ex_h)) == "3 1/2″", "a conversion is in the file, and the sheet says it again when it opens")
data = json.loads(text)
for dm in data["dims"]:
    if dm["id"] == ex_h:
        dm["frac"] = {"step": 5}
    if dm["id"] == bt_a:
        dm["frac"] = {"step": 16}
    if dm["id"] == bt_d:
        dm["frac"] = "junk"
    if dm["id"] == ex_v:
        dm["text"] = "typed"
        dm["frac"] = {"step": 16}
d3 = type(t.d).from_json(json.dumps(data))
ok("frac" not in d3.annot(ex_h) and "frac" not in d3.annot(bt_a) and "frac" not in d3.annot(bt_d) and "frac" not in d3.annot(ex_v), "a damaged conversion, one on an angle and one under typed text go when the file opens")
ok(d3.annot(ex_v)["text"] == "typed" and len(d3.dims) == len(t.d.dims), "the dimensions stay")

# ---------------------------------------------------------------------------------------------------------------------------- the pictures
pick(ex_h)
out.resize(330, 760)
settle()
shot = os.path.join(tmp, "convert_details.png")
out.details.grab().save(shot)
ok(os.path.getsize(shot) > 2000, "the Details page of a converted dimension can be drawn")
page = out.details.widget(4)
ok(page.horizontalScrollBar().maximum() == 0, "in a narrow panel the page still has no sideways scroll (" + layoutprobe.report(page.widget(), 150) + ")")
cv.set_selected_annot(None)
t.set_dim(ex_h, frac=None)
n_before = len(t.d.dims)
img = cv.grab()
sheet_shot = os.path.join(tmp, "convert_sheet.png")
img.save(sheet_shot)
ok(os.path.getsize(sheet_shot) > 5000 and len(t.d.dims) == n_before, "the sheet with converted dimensions can be drawn")
print("pictures:", shot, sheet_shot)

print()
if FAILS:
    print(len(FAILS), "FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALL OK")
