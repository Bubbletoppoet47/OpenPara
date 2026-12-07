"""Drawings (dev add-on drawings): DRW-4, a dimension taken off a centerline or a center mark.  The Dimension tool picks a centerline (its axis, between the two lines it was made from)
and the cross of a center mark (the centre of its circle) along with the lines of the model, the nearer one wins; a dimension off a centerline measures to the axis, follows the
centerline when the model changes, is lost with it, goes when it is deleted (with a word about it; undo brings both back), turns with its view, and is kept in the file.
python test_dr_centerdim.py"""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import copy
import json
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "dev_addons", "drawings"), os.path.join(HERE, "dev_addons", "workbench"), os.path.join(HERE, "shared"), HERE]
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

app = QApplication([])
import pm_app
pm_app.apply_theme(app)
import dr_annot as A
import dr_model as M
import dr_tab as T

T.DrawingTab.ASK_SHEET = False
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def near(a, b, tol=1e-6):
    return abs(a - b) <= tol


def nearp(p, q, tol=1e-6):
    return abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol


def settle():
    for _ in range(3):
        app.processEvents()


def plate(w, h, r=8.0, at=(30.0, 30.0)):
    """A plate w x h x 10 with a hole of radius r at `at`; the Top view is the rectangle (0,0)-(w,h) and the circle."""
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


def line_ref(d, v, a, b):
    """The reference of the line of the view's lines that runs between a and b (either way round)."""
    for e in d.projection(v).vis:
        if e["t"] == "line" and ((nearp(e["a"], a) and nearp(e["b"], b)) or (nearp(e["a"], b) and nearp(e["b"], a))):
            return A.ref_of(e)
    raise AssertionError(f"no line {a}-{b}")


def circle_ref(d, v):
    return next(A.ref_of(e) for e in d.projection(v).vis if e["t"] == "circle")


# ---------------------------------------------------------------------------------------------------------------------------- the document
d = M.Drawing()
mid = d.add_model("Plate", "part", plate(100, 60), src="n1")
v = d.add_view(mid, "Top", (100, 100), scale=1.0)
vid = v["id"]
left, right = line_ref(d, v, (0, 0), (0, 60)), line_ref(d, v, (100, 0), (100, 60))
bottom, top = line_ref(d, v, (0, 0), (100, 0)), line_ref(d, v, (0, 60), (100, 60))
hole = circle_ref(d, v)
cl = d.add_mark(vid, [left, right])
cm = d.add_mark(vid, [hole])
ok(cl["type"] == "centerline" and cm["type"] == "center_mark", "a centerline between the left and the right edge, and a center mark on the hole")
ax = A.mark_ref(cl)
ok(ax["k"] == "line" and ax["mark"] == cl["id"] and nearp(ax["a"], (50, 0)) and nearp(ax["b"], (50, 60)), f"the reference of the centerline is its axis, x = 50 from y = 0 to 60 {ax}")
ok(A.mark_ref(cm) == {"k": "pt", "p": (30.0, 30.0)}, "the reference of a center mark is the centre of its circle (a plain point)")
ok(A.same_ref(ax, ax) and not A.same_ref(ax, dict(ax, mark="k99")) and not A.same_ref(ax, {k_: val for k_, val in ax.items() if k_ != "mark"}),
   "a centerline is not the same thing as a line of the model, nor as another centerline")

# picking
tol = 1.0
pk = A.pick(d.projection(v), (50.2, 20), tol, marks=d.marks, s=1.0)
ok(pk is not None and pk["k"] == "line" and pk.get("mark") == cl["id"], "A.pick finds the centerline where the model has no line")
ok(A.pick(d.projection(v), (50.2, 20), tol) is None, "(and without the marks it finds nothing there, as before)")
pk = A.pick(d.projection(v), (0.3, 20), tol, marks=d.marks, s=1.0)
ok(pk == left or (pk["k"] == "line" and nearp(pk["a"], left["a"]) and "mark" not in pk), "next to the left edge the edge is picked, not a mark")
pk = A.pick(d.projection(v), (50.0, 60.0), tol, marks=d.marks, s=1.0)
ok(pk is not None and pk["k"] == "line" and "mark" not in pk, "on the top edge, where the centerline crosses it, the edge wins (it is as near)")
pk = A.pick(d.projection(v), (50.0, 60.5), tol, marks=d.marks, s=1.0)
ok(pk is not None and pk.get("mark") == cl["id"], "half a mm above the edge, on the centerline itself, the centerline is nearer and wins")
pk = A.pick(d.projection(v), (50.0, 62.0), tol, marks=d.marks, s=1.0)
ok(pk is not None and pk.get("mark") == cl["id"], "the centerline reaches 3 mm past the edges and is picked there")
pk = A.pick(d.projection(v), (50.0, 64.5), tol, marks=d.marks, s=1.0)
ok(pk is None, "but not past that")
pk = A.pick(d.projection(v), (30.0, 40.0), tol, marks=d.marks, s=1.0)
ok(pk == {"k": "pt", "p": (30.0, 30.0)}, "the arm of the center mark (between the hole and the end of the arm) picks the centre of the hole")
pk = A.pick(d.projection(v), (30.0, 40.0), tol, points=False, marks=d.marks, s=1.0)
ok(pk is None, "a type of dimension that has no use for points does not take the cross")
pk = A.pick(d.projection(v), (30.2, 30.0), tol, marks=d.marks, s=1.0)
ok(pk == {"k": "pt", "p": (30.0, 30.0)}, "on the centre itself: the centre")
pk = A.pick(d.projection(v), (38.0, 30.0), tol, marks=d.marks, s=1.0)
ok(pk is not None and pk["k"] == "circle", "on the edge of the hole, where the arm crosses it, the hole is picked, not the cross")
pm_, md = A.pick_mark(d.marks, (70, 20), 1.0, 1.0)
ok(pm_ is None and md is None, "far from every mark: none")
big = A.pick(d.projection(v), (50.0, 62.0), 1.0, marks=d.marks, s=2.0)
ok(big is None or big.get("mark") == cl["id"], "(at another scale the reach of the centerline is still 3 mm on paper)")
cl_lost = dict(cl, lost=True)
ok(A.pick_mark([cl_lost], (50.2, 20), 1.0, 1.0)[0] is None, "a lost centerline is not picked")

# the dimensions
d1 = d.add_dim(vid, [ax, A.mark_ref(cm)], "linear", "h")
ok(near(A.value(d1), 20.0), f"Horizontal: from the centerline to the centre of the hole is 20 mm ({A.value(d1):.3f})")
ok(A.text(d1) == "20", "it says 20")
d2 = d.add_dim(vid, [ax, right], "linear", "a")
ok(near(A.value(d2), 50.0), "Length / distance: from the centerline to the right edge is 50 mm")
d3 = d.add_dim(vid, [left, ax], "linear", "h")
ok(near(A.value(d3), 50.0), "from the left edge to the centerline, 50 mm (the order of the picks does not matter)")
shp = d.dim_shape(d2)
ok(len(shp["segs"]) >= 2 and "dim" in shp["kinds"] and "ext" in shp["kinds"], "it is drawn with a dimension line and extension lines")
ext = [sg for sg, k in zip(shp["segs"], shp["kinds"]) if k == "ext"]
ys = sorted(round(sg[0][0], 3) for sg in ext)
ok(any(abs(x - (v["origin"][0] + 50)) < 1e-6 for x in ys), "one extension line starts at the axis (x = 50 on the sheet)")
try:
    d.add_dim(vid, [dict(ax, mark="k99"), right], "linear", "a")
    ok(False, "a dimension off a centerline that is not there is refused")
except M.DrawingError as ex:
    ok("centerline" in str(ex), f"a dimension off a centerline that is not there is refused: {ex}")
d_ang = d.add_dim(vid, [ax, bottom], "angle", None)
ok(near(A.value(d_ang), 90.0), "an angle between the centerline and an edge: 90 degrees")
d.remove_annot(d_ang["id"])

# the model changes: the centerline moves, the dimensions follow it
d4 = copy.deepcopy(d.to_json())
d.refresh_model(mid, plate(120, 60))
cl2 = d.annot(cl["id"])
ok(not cl2["lost"] and nearp(A.mark_ref(cl2)["a"], (60, 0)), "the plate is longer: the centerline is at x = 60")
dd1, dd2, dd3 = d.annot(d1["id"]), d.annot(d2["id"]), d.annot(d3["id"])
ok(not any(x["lost"] for x in (dd1, dd2, dd3)), "none of the dimensions is lost")
ok(near(A.value(dd1), 30.0) and near(A.value(dd2), 60.0) and near(A.value(dd3), 60.0), f"they follow the centerline: 30, 60, 60 ({A.value(dd1):g}, {A.value(dd2):g}, {A.value(dd3):g})")
ok(all(r.get("mark") == cl["id"] for r in dd2["refs"] if r["k"] == "line" and r["a"][0] == r["b"][0] and abs(r["a"][0] - 60) < 1e-6), "the reference still says which centerline it is")

# a centerline whose lines are not in the model any more is lost, and so are the dimensions taken off it; when they are found again, so are the dimensions
d.refresh_model(mid, plate(100, 60))
ok(not d.annot(cl["id"])["lost"] and near(A.value(d.annot(d1["id"])), 20.0), "back to 100 mm: the centerline and the dimension are as they were")
vv = d.view(vid)
mk = d.annot(cl["id"])
saved = copy.deepcopy(mk["refs"])
mk["refs"] = [{"k": "line", "a": (1000.0, 1000.0), "b": (1000.0, 1060.0)}, {"k": "line", "a": (1100.0, 1000.0), "b": (1100.0, 1060.0)}]      # lines that are nowhere in the view
n_lost = A.rematch(d.annots(vid), d.projection(vv), d.projection(vv).bbox())
ok(mk["lost"] and all(d.annot(x)["lost"] for x in (d1["id"], d2["id"], d3["id"])) and n_lost == 4, f"the lines of the centerline are not found: it is lost, and so are the 3 dimensions off it ({n_lost} lost)")
ok(not d.annot(cm["id"])["lost"], "(the center mark is not)")
mk["refs"] = saved
n_lost = A.rematch(d.annots(vid), d.projection(vv), d.projection(vv).bbox())
ok(n_lost == 0 and not any(a_["lost"] for a_ in d.annots(vid)), "found again: the centerline and its dimensions are not lost any more")
ok(near(A.value(d.annot(d1["id"])), 20.0), "and the dimension says what it did")

# deleting the centerline
n_dims = len(d.dims)
gone = d.remove_annot(cl["id"])
ok(sorted(gone) == sorted([d1["id"], d2["id"], d3["id"]]) and len(d.dims) == n_dims - 3 and not any(m_["id"] == cl["id"] for m_ in d.marks), "deleting the centerline deletes the dimensions taken off it")
ok(any(m_["id"] == cm["id"] for m_ in d.marks), "(the center mark stays)")

# the file
d = M.Drawing()
mid = d.add_model("Plate", "part", plate(100, 60), src="n1")
v = d.add_view(mid, "Top", (100, 100), scale=1.0)
vid = v["id"]
left, right = line_ref(d, v, (0, 0), (0, 60)), line_ref(d, v, (100, 0), (100, 60))
cl = d.add_mark(vid, [left, right])
dm = d.add_dim(vid, [A.mark_ref(cl), right], "linear", "a")
d_file = M.Drawing.from_json(d.to_json())
dm2 = d_file.annot(dm["id"])
ok(any(r.get("mark") == cl["id"] for r in dm2["refs"]) and near(A.value(dm2), 50.0) and not dm2["lost"], "the file keeps which centerline a dimension was taken off")
js = json.loads(d.to_json())
js["marks"] = []
d_bad = M.Drawing.from_json(json.dumps(js))
ok(d_bad.annot(dm["id"])["lost"], "a file without the centerline opens, with the dimension lost")

# turned
d.turn_view(vid, 1)
dmt = d.annot(dm["id"])
clt = d.annot(cl["id"])
ax_t = A.mark_ref(clt)
ok(any(r["k"] == "line" and r.get("mark") == cl["id"] and (nearp(r["a"], ax_t["a"]) and nearp(r["b"], ax_t["b"]) or nearp(r["a"], ax_t["b"]) and nearp(r["b"], ax_t["a"])) for r in dmt["refs"]),
   "a view turned a quarter: the dimension is still on the axis of the centerline (turned with it)")
ok(near(A.value(dmt), 50.0), "and still says 50")

# ---------------------------------------------------------------------------------------------------------------------------- the window
tmp = tempfile.mkdtemp(prefix="dr_centerdim_")
t = T.DrawingTab()
t.resize(1250, 800)
t.show()
settle()
cv = t.canvas
mid = t.d.add_model("Plate", "part", plate(100, 60), src="n1")
t.models_from_wires = True
t.model_panel.refresh()
t.model_panel.pick_orientation("Top")
at = lambda x, y: cv.to_screen(x, y).toPoint()
QTest.mouseMove(cv, at(100, 110))
QTest.mouseClick(cv, Qt.MouseButton.LeftButton, pos=at(100, 110))
settle()
v = t.d.views[0]
vid = v["id"]
s_, o_ = v["scale"], v["origin"]
S = lambda p: (o_[0] + s_ * p[0], o_[1] + s_ * p[1])


def click(x, y):
    QTest.mouseMove(cv, at(x, y))
    QTest.mouseClick(cv, Qt.MouseButton.LeftButton, pos=at(x, y))
    settle()


def move(x, y):
    QTest.mouseMove(cv, at(x, y))
    settle()


ok(len(t.d.views) == 1 and near(s_, 1.0) and not t.d.dims and not t.d.marks, "the Top view of the plate is on the sheet, no dimension, no mark")
t.act["centerline"].click()
settle()
click(*S((0, 45)))
click(*S((100, 15)))
t.act["center_mark"].click()
settle()
click(*S((38, 30)))
ok(len(t.d.marks) == 2, "a centerline and a center mark are made with their tools")
QTest.keyClick(cv, Qt.Key.Key_Escape)
QTest.keyClick(cv, Qt.Key.Key_Escape)
settle()
cl = next(m for m in t.d.marks if m["type"] == "centerline")
cm = next(m for m in t.d.marks if m["type"] == "center_mark")

# the Dimension tool, Horizontal: the centerline, then the middle of the hole by its cross
t.start_tool("dim")
cv.set_dim_type("h") if hasattr(cv, "set_dim_type") else setattr(cv, "dim_type", "h")
settle()
move(*S((50, 20)))
ok(cv.hover_pick is not None and cv.hover_pick[1].get("mark") == cl["id"], "the pointer on the centerline: the tool offers it (it is highlighted)")
n0 = len(t.undo_stack)
click(*S((50, 20)))
ok(len(cv.picks) == 1 and cv.picks[0][1].get("mark") == cl["id"], "a click on the centerline picks it")
click(*S((30, 40)))
ok(cv.float_annot is not None and len(t.d.dims) == 1, "then a click on the arm of the center mark: a Horizontal dimension follows the pointer")
dim = t.d.dims[0]
ok(near(A.value(dim), 20.0), f"from the centerline to the middle of the hole it is 20 ({A.value(dim):g})")
click(*S((40, 80)))
ok(cv.float_annot is None and len(t.undo_stack) == n0 + 1, "a click puts it down: one step to undo")
ok(A.text(dim, t.canvas.r.fmt) == "20", "it says 20")

# a second one: the centerline to the right edge, Length / distance
t.start_tool("dim")
setattr(cv, "dim_type", "a")
settle()
click(*S((50, 40)))
click(*S((100, 20)))
ok(cv.float_annot is not None, "the centerline, then the right edge")
click(*S((75, 75)))
dim2 = t.d.dims[-1]
ok(len(t.d.dims) == 2 and near(A.value(dim2), 50.0), "a second dimension: 50 from the centerline to the right edge")

# the same thing the other way: from the edge to the centerline in a window of the Dimension tool
t.start_tool("dim")
setattr(cv, "dim_type", "dia")
settle()
click(*S((50, 20)))
ok(not cv.picks, "a Diameter does not take a centerline (nothing was picked: a diameter is on a circle)")
ok(cv.pick_at(*S((38.2, 30)))[1]["k"] == "circle", "(and on the hole, where the cross is, it takes the hole)")
QTest.keyClick(cv, Qt.Key.Key_Escape)
QTest.keyClick(cv, Qt.Key.Key_Escape)
settle()

# select, then delete the centerline: the dimensions off it go with it, and say so
click(*S((50, 5)))
ok(cv.sel_annot == cl["id"], "a click on the centerline (no tool) selects it")
n_undo = len(t.undo_stack)
t.delete_annot(cl["id"])
settle()
ok(not t.d.dims and not any(m["id"] == cl["id"] for m in t.d.marks), "Delete: the centerline and both dimensions are gone")
ok("2 dimensions" in t.status.text() and "Undo" in t.status.text(), f"and the status line says so: {t.status.text()}")
ok(len(t.undo_stack) == n_undo + 1, "in one step")
t.do_undo()
settle()
ok(len(t.d.dims) == 2 and any(m["id"] == cl["id"] for m in t.d.marks) and all(not x["lost"] for x in t.d.dims), "undo brings the centerline and the dimensions back")
ok(near(A.value(t.d.dims[0]), 20.0) and near(A.value(t.d.dims[1]), 50.0), "with their numbers")

# the Delete key does the same, and says so in the hint
t.canvas.set_selected_annot(cl["id"])
QTest.keyClick(cv, Qt.Key.Key_Delete)
settle()
ok(not t.d.dims and "2 dimensions" in t.hint_lbl.text(), f"the Delete key: the same, and the hint says so: {t.hint_lbl.text()}")
t.do_undo()
settle()

# deleting a dimension leaves the centerline
t.delete_annot(t.d.dims[0]["id"])
settle()
ok(len(t.d.dims) == 1 and any(m["id"] == cl["id"] for m in t.d.marks), "deleting a dimension leaves the centerline")
t.do_undo()
settle()

# the PDF has the numbers
import fitz
pdf = os.path.join(tmp, "centerdim.pdf")
ok(t.export_pdf(pdf) == pdf and os.path.getsize(pdf) > 0, "exported")
txt = fitz.open(pdf)[0].get_text()
ok("20" in txt.split() and "50" in txt.split(), f"the PDF says 20 and 50 {txt.split()}")

# the saved file
path = os.path.join(tmp, "c.opdraw")
open(path, "w", encoding="utf-8").write(t.d.to_json())
dr = M.Drawing.from_json(open(path, encoding="utf-8").read())
ok([round(A.value(x), 6) for x in dr.dims] == [20.0, 50.0] and not any(x["lost"] for x in dr.dims), "the saved file reopens with both dimensions")

print("\nALL OK" if not FAILS else f"\n{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
