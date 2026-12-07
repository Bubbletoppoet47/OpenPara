"""Drawings (dev add-on drawings): DRW-3, the thickness of the edges of a view.  Every view has its own Visible edges and Hidden edges (mm on paper; 0.50 and 0.25 until they are changed, so a
drawing from before looks as it did), they are set in the Details of the view (with Apply to all views), they are kept in the file, undo takes them back (a run of arrow clicks is one step),
a view projected from another starts with its parent's, and the picture - on the screen and in the PDF - has the lines that thick.   python test_dr_weights.py"""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import json
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "dev_addons", "drawings"), os.path.join(HERE, "dev_addons", "workbench"), os.path.join(HERE, "shared"), HERE]
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

app = QApplication([])
import pm_app
pm_app.apply_theme(app)
import dr_model as M
import dr_render as R
import dr_tab as T

T.DrawingTab.ASK_SHEET = False
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def near(a, b, tol=1e-9):
    return abs(a - b) <= tol


def settle():
    for _ in range(3):
        app.processEvents()


def plate(w, h, r=8.0, at=(30.0, 30.0)):
    """A plate w x h x 10 with a hole of radius r at `at` (the Front view has the hole as two hidden lines)."""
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
    m.add_circle(m.add_point(*at), r)
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    return json.loads(d.to_json())


K = 20.0                                                          # pixels to the mm in the pictures below


def picture(d):
    """The sheet as the PDF paints it (no thinnest line), K pixels to the mm."""
    w, h = d.sheet_dims()
    im = QImage(int(w * K), int(h * K), QImage.Format.Format_RGB32)
    im.fill(QColor("white"))
    p = QPainter(im)
    p.scale(K, K)
    R.Renderer(d).paint(p, min_px=None)
    p.end()
    return im


def dark(im, x, y):
    return QColor(im.pixel(x, y)).lightness() < 128


def runs(line):
    """The lengths of the runs of True in a list."""
    out, n = [], 0
    for b in line:
        if b:
            n += 1
        elif n:
            out.append(n)
            n = 0
    if n:
        out.append(n)
    return out


def visible_mm(d, v):
    """How thick the top and bottom edge of the view are (mm): a column of the picture away from the hole, the dark pixels it crosses."""
    im = picture(d)
    x0, y0, x1, y1 = d.bbox(v)
    H = d.sheet_dims()[1]
    px = int((x0 + 5.0) * K)
    col = [dark(im, px, y) for y in range(int((H - y1 - 2) * K), int((H - y0 + 2) * K))]
    r = runs(col)
    return (r[0] / K, r[-1] / K, len(r))


def hidden_mm(d, v):
    """How thick the hidden lines of the hole are: along many rows through the plate, the longest run of dark pixels between the two edges of the hole."""
    im = picture(d)
    x0, y0, x1, y1 = d.bbox(v)
    H = d.sheet_dims()[1]
    best = 0
    for y in range(int((H - y1 + 0.6) * K), int((H - y0 - 0.6) * K), 3):
        row = [dark(im, x, y) for x in range(int((x0 + 15.0) * K), int((x0 + 45.0) * K))]
        r = runs(row)
        best = max([best] + r)
    return best / K


# ---------------------------------------------------------------------------------------------------------------------------- the document
d = M.Drawing()
mid = d.add_model("Plate", "part", plate(100, 60))
v = d.add_view(mid, "Front", (100, 100), scale=1.0, style="hlv")
vid = v["id"]
ok(d.weights(v) == (0.50, 0.25) and "w_vis" not in v and "w_hid" not in v, "a view starts with 0.50 and 0.25 mm and carries nothing of its own")
ok((M.WEIGHT_VIS, M.WEIGHT_HID) == (R.VISIBLE_W, R.HIDDEN_W), "the renderer's defaults are the model's")
old_look = picture(d)
ok(d.set_weights(vid, vis=0.35) == (0.35, 0.25) and v["w_vis"] == 0.35 and "w_hid" not in v, "set_weights changes only what is given")
ok(d.set_weights(vid, hid=0.18) == (0.35, 0.18), "the hidden edges alone")
d.set_weights(vid, vis=0.50, hid=0.25)
ok("w_vis" not in v and "w_hid" not in v and d.weights(v) == (0.50, 0.25), "giving the defaults back leaves nothing in the view")
ok(picture(d) == old_look, "with the defaults the picture is the one of before")
for bad, what in ((0.04, "under"), (2.01, "over"), (-1, "negative"), ("thick", "not a number"), (float("nan"), "not a number (nan)")):
    try:
        d.set_weights(vid, vis=bad)
        ok(False, f"a thickness {what} the range is refused")
    except M.DrawingError as ex:
        ok("between" in str(ex) or "number" in str(ex), f"a thickness {what} the range is refused, and says so: {ex}")
ok(d.weights(v) == (0.50, 0.25), "a thickness that was refused changed nothing")
try:
    d.set_weights(vid, vis=0.3, hid=5)
    ok(False, "one good and one bad thickness are refused")
except M.DrawingError:
    ok(d.weights(v) == (0.50, 0.25), "one good and one bad thickness: neither is taken")
d.set_weights(vid, vis=M.WEIGHT_MIN, hid=M.WEIGHT_MAX)
ok(d.weights(v) == (M.WEIGHT_MIN, M.WEIGHT_MAX), "the ends of the range are allowed")
d.set_weights(vid, vis=0.5, hid=0.25)

# ---------------------------------------------------------------------------------------------------------------------------- the picture
ok(abs(visible_mm(d, v)[0] - 0.50) < 0.1 and abs(visible_mm(d, v)[1] - 0.50) < 0.1, "default: the top and bottom edges are 0.50 mm thick on paper")
ok(abs(hidden_mm(d, v) - 0.25) < 0.1, "default: the hidden lines of the hole are 0.25 mm thick")
d.set_weights(vid, vis=0.15)
a, b, n = visible_mm(d, v)
ok(abs(a - 0.15) < 0.08 and abs(b - 0.15) < 0.08 and n == 2, f"Visible edges 0.15: the edges are {a:.2f} and {b:.2f} mm thick")
d.set_weights(vid, vis=1.20)
a, b, n = visible_mm(d, v)
ok(abs(a - 1.20) < 0.1 and abs(b - 1.20) < 0.1, f"Visible edges 1.20: the edges are {a:.2f} and {b:.2f} mm thick")
d.set_weights(vid, vis=0.50, hid=0.60)
h6 = hidden_mm(d, v)
ok(abs(h6 - 0.60) < 0.12, f"Hidden edges 0.60: the hidden lines are {h6:.2f} mm thick")
ok(abs(visible_mm(d, v)[0] - 0.50) < 0.1, "... and the visible edges did not change")
d.set_weights(vid, hid=0.10)
ok(abs(hidden_mm(d, v) - 0.10) < 0.08, "Hidden edges 0.10: thin")
# the dash follows the thickness, so a thick hidden line is not a row of dots: its dashes are as long as the thin one's
d.set_weights(vid, hid=0.25)
sh_def = picture(d)
d.set_style(vid, "wireframe")
d.set_weights(vid, vis=0.80, hid=0.10)
wf = hidden_mm(d, v)
ok(abs(wf - 0.80) < 0.12, f"a wireframe draws every edge with the visible thickness ({wf:.2f} mm), as it did with the fixed one")
d.set_style(vid, "hlv")
d.set_weights(vid, vis=0.5, hid=0.25)

# ---------------------------------------------------------------------------------------------------------------------------- views of their own
v2 = d.add_view(mid, "Top", (100, 160), scale=1.0, style="hlv")
d.set_weights(v2["id"], vis=0.30)
ok(d.weights(v)[0] == 0.50 and d.weights(v2) == (0.30, 0.25), "the thickness belongs to one view: the other did not change")
d.set_weights(vid, vis=0.40, hid=0.20)
p = d.add_projected(vid, "down", (100, 20))
ok(d.weights(p) == (0.40, 0.20), "a view projected from another starts with its parent's thickness")
d.set_weights(vid, vis=0.9)
ok(d.weights(p) == (0.40, 0.20), "... and after that it is a view of its own")
ok(d.set_weights_all(0.22, 0.11) == (0.22, 0.11) and all(d.weights(w) == (0.22, 0.11) for w in d.views), "set_weights_all gives every view the same thickness")
try:
    d.set_weights_all(9, 0.1)
    ok(False, "a bad thickness for every view is refused")
except M.DrawingError:
    ok(all(d.weights(w) == (0.22, 0.11) for w in d.views), "a bad thickness for every view changes none")
try:
    M.Drawing().set_weights_all(0.3, 0.2)
    ok(False, "no view to give a thickness to")
except M.DrawingError as ex:
    ok("no view" in str(ex).lower(), "a drawing with no view says so")

# ---------------------------------------------------------------------------------------------------------------------------- the file
d.set_weights(vid, vis=0.33, hid=0.12)
d2 = M.Drawing.from_json(d.to_json())
ok(all(d2.weights(a) == d.weights(b) for a, b in zip(d2.views, d.views)), "every view keeps its own thickness in the file")
ok(picture(d2) == picture(d), "... and the reopened drawing looks the same")
old = json.loads(d.to_json())
for w in old["views"]:
    w.pop("w_vis", None)
    w.pop("w_hid", None)
d3 = M.Drawing.from_json(json.dumps(old))
ok(all(d3.weights(w) == (0.50, 0.25) for w in d3.views), "a file from before has no thickness: every view has the defaults")
old["views"][0]["w_vis"] = "fat"
old["views"][0]["w_hid"] = 99
old["views"][1]["w_vis"] = float("nan") if False else -3
d4 = M.Drawing.from_json(json.dumps(old))
ok(d4.weights(d4.views[0]) == (0.50, 0.25) and d4.weights(d4.views[1]) == (0.50, 0.25), "a damaged thickness in a file is not used: the view has the defaults and the drawing opens")

# ---------------------------------------------------------------------------------------------------------------------------- the window
t = T.DrawingTab()
t.resize(1250, 800)
t.show()
settle()
mid = t.d.add_model("Plate", "part", plate(100, 60), src="n1")
t.models_from_wires = True
t.model_panel.refresh()
a1 = t.d.add_view(mid, "Front", (100, 120), scale=1.0, style="hlv")
a2 = t.d.add_view(mid, "Top", (100, 40), scale=1.0, style="hlv")
t.after_change()
t.state = t.d.snapshot()
t.undo_stack.clear()
t.redo_stack.clear()
t.version = t.saved_version = 0
o = t.outline
o.tree.setCurrentItem(o.items[a1["id"]])
settle()
ok(o.cur_kind == "view" and o.cur_id == a1["id"], "the Front view is picked in the outline")
ok(near(o.v_wvis.value(), 0.50) and near(o.v_whid.value(), 0.25), "Details: Visible edges 0.50 mm and Hidden edges 0.25 mm")
ok(o.v_wvis.suffix().strip() == "mm" and near(o.v_wvis.minimum(), 0.05) and near(o.v_wvis.maximum(), 2.0), "the field is in mm and goes from 0.05 to 2")
labels = [o.v_form.itemAt(i, o.v_form.ItemRole.LabelRole).widget().text() for i in range(o.v_form.rowCount()) if o.v_form.itemAt(i, o.v_form.ItemRole.LabelRole) is not None
          and o.v_form.itemAt(i, o.v_form.ItemRole.LabelRole).widget() is not None]
ok("Visible edges" in labels and "Hidden edges" in labels, "the labels read Visible edges and Hidden edges (sentence case)")
ok(o.v_wall.text() == "Apply to all views", "the button reads Apply to all views")

o.v_wvis.setValue(0.30)
settle()
ok(t.d.weights(t.d.view(a1['id'])) == (0.30, 0.25) and t.d.weights(t.d.view(a2['id'])) == (0.50, 0.25), "typing 0.30 in Visible edges changes this view only")
ok(len(t.undo_stack) == 1 and t.is_dirty(), "one step to undo, and the drawing is changed")
o.v_wvis.setValue(0.31)
o.v_wvis.setValue(0.32)
o.v_wvis.setValue(0.33)
settle()
ok(len(t.undo_stack) == 1 and near(t.d.weights(t.d.view(a1['id']))[0], 0.33), "a run of clicks on the arrows is still one step to undo")
o.v_whid.setValue(0.15)
settle()
ok(len(t.undo_stack) == 2 and t.d.weights(t.d.view(a1['id'])) == (0.33, 0.15), "the other field is a step of its own")
t.do_undo()
settle()
ok(t.d.weights(t.d.view(a1['id'])) == (0.33, 0.25) and near(o.v_whid.value(), 0.25), "undo takes the Hidden edges back, and the field shows it")
t.do_undo()
settle()
ok(t.d.weights(t.d.view(a1['id'])) == (0.50, 0.25) and near(o.v_wvis.value(), 0.50), "undo again: every click of the run went back at once")
t.do_redo()
settle()
ok(t.d.weights(t.d.view(a1['id'])) == (0.33, 0.25), "redo gives them back")

o.v_wvis.setValue(0.25)
o.v_whid.setValue(0.12)
settle()
before = len(t.undo_stack)
o.v_wall.click()
settle()
ok(all(t.d.weights(w) == (0.25, 0.12) for w in t.d.views) and len(t.undo_stack) == before + 1, "Apply to all views: every view has the two thicknesses, in one step")
o.v_wall.click()
settle()
ok(len(t.undo_stack) == before + 1, "pressing it again changes nothing, so it adds no step")
t.do_undo()
settle()
ok(t.d.weights(t.d.view(a1['id'])) == (0.25, 0.12) and t.d.weights(t.d.view(a2['id'])) == (0.50, 0.25), "undo gives the other view its own thickness back")

o.tree.setCurrentItem(o.items[a2["id"]])
settle()
ok(near(o.v_wvis.value(), 0.50) and near(o.v_whid.value(), 0.25), "the other view shows its own thickness")
n0 = len(t.undo_stack)
t.set_view_weights(a2["id"], 5.0, None)
settle()
ok(t.d.weights(t.d.view(a2['id'])) == (0.50, 0.25) and len(t.undo_stack) == n0, "a thickness out of the range says what is wrong and changes nothing")
ok("between 0.05 and 2" in t.status.text(), "... and the status line says what the range is")

# the Details page of the sheet does not offer them
o.tree.setCurrentItem(o.tree.topLevelItem(0))
settle()
ok(o.details.currentIndex() == 1, "the sheet's Details has no thickness")

# saved and reopened
tmp = tempfile.mkdtemp(prefix="dr_weights_")
path = os.path.join(tmp, "w.opdraw")
t.d.set_weights(a2["id"], vis=0.7)
open(path, "w", encoding="utf-8").write(t.d.to_json())
d5 = M.Drawing.from_json(open(path, encoding="utf-8").read())
ok([d5.weights(w) for w in d5.views] == [t.d.weights(w) for w in t.d.views], "the saved file reopens with every view's thickness")

# ---------------------------------------------------------------------------------------------------------------------------- the PDF
import fitz
from dr_pdf import export_pdf


def pdf_widths(drawing, name):
    f = os.path.join(tmp, name)
    export_pdf(drawing, f)
    page = fitz.open(f)[0]
    out = []
    for dr in page.get_drawings():
        if dr.get("width") and dr.get("stroke_opacity", 1) != 0 and dr.get("color") is not None:
            out.append(round(dr["width"] * 25.4 / 72.0, 3))                         # points -> mm
    return sorted(set(out))


pd = M.Drawing()
pm_ = pd.add_model("Plate", "part", plate(100, 60))
pv = pd.add_view(pm_, "Front", (100, 100), scale=1.0, style="hlv")
w_def = pdf_widths(pd, "default.pdf")
ok(any(abs(x - 0.50) < 0.02 for x in w_def) and any(abs(x - 0.25) < 0.02 for x in w_def), f"the PDF of a drawing with the defaults draws 0.50 and 0.25 mm lines {w_def}")
pd.set_weights(pv["id"], vis=0.18, hid=0.09)
w_thin = pdf_widths(pd, "thin.pdf")
ok(any(abs(x - 0.18) < 0.02 for x in w_thin) and any(abs(x - 0.09) < 0.02 for x in w_thin) and not any(abs(x - 0.50) < 0.02 for x in w_thin), f"after Visible edges 0.18 and Hidden edges 0.09 the PDF draws those {w_thin}")

print("\nALL OK" if not FAILS else f"\n{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
