"""Drawings (dev add-on drawings): the Detail View (DRW-8) - a circle of a view shown again, clipped to the circle, at twice the scale of its view (editable), with the circle and its letter on
the parent and DETAIL A / SCALE 2:1 under it; it turns with its parent and goes when the parent looks another way; dimensions work on it like on any view (and only on what is inside
the circle); the tool (centre, a point on the circle, where it goes), the Details, the Outline, one undo step, the file (damaged detail views go), the screen and the PDF (clipped).
python test_dr_detail.py"""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import json
import math
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "dev_addons", "drawings"), os.path.join(HERE, "dev_addons", "workbench"), os.path.join(HERE, "shared"), HERE]
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

app = QApplication([])
import pm_app
pm_app.apply_theme(app)
import dr_annot as A
import dr_model as M
import dr_proj as P
import dr_render as R
import dr_tab as T

T.DrawingTab.ASK_SHEET = False
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def settle():
    for _ in range(3):
        app.processEvents()


def plate(w=160, h=90):
    """A plate with a big hole and a cluster of six small ones close to a corner (the thing a detail view is for)."""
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
    m.add_circle(m.add_point(100, 45), 14.0)
    for i in range(3):
        for j in range(2):
            m.add_circle(m.add_point(10 + 6 * i, 10 + 6 * j), 1.5)
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    return json.loads(d.to_json())


def sheet_of(vw, p3):
    """Where a point of the MODEL is on the sheet in a view."""
    _e, up, right = P.frame_of(vw["eye"], vw["up"])
    x = sum(a * b for a, b in zip(p3, right))
    y = sum(a * b for a, b in zip(p3, up))
    return (vw["origin"][0] + vw["scale"] * x, vw["origin"][1] + vw["scale"] * y)


def model_pt(vw, x, y):
    """The point of the MODEL that is at (x, y) in the frame of a view."""
    _e, up, right = P.frame_of(vw["eye"], vw["up"])
    return [float(a * x + b * y) for a, b in zip(right, up)]


def near(a, b, tol=1e-6):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


tmp = tempfile.mkdtemp(prefix="dr_detail_")
DATA = plate()

# ---------------------------------------------------------------------------------------------------------------------------- the model (no window)
d = M.Drawing()
d.set_sheet("iso_a3", True, False)
mid = d.add_model("Plate", "part", DATA, src="n1")
par = d.add_view(mid, "Top", (110, 215), scale=1.0)
pid = par["id"]
ok(near(d.frame_box(par), (0, 0, 160, 90)), "the Top view of the plate is 160 x 90 in its own frame")
det = d.add_detail(pid, (14.0, 13.0), 20.0, pos=(300.0, 95.0))
did = det["id"]
ok(det["kind"] == "detail" and det["of"] == pid and det["letter"] == "A" and det["name"] == "Detail A", "a detail view: kind, the view it is of, letter A, the name 'Detail A'")
ok(abs(det["scale"] - 2.0) < 1e-12, "it starts at twice the scale of its parent (2:1 on a 1:1 parent)")
ok(det["eye"] == par["eye"] and det["up"] == par["up"] and det["model"] == par["model"] and det["style"] == par["style"] and det["orient"] == par["orient"], "it looks the way its parent looks, with its model and style")
ok(par["scale"] == 1.0 and par["origin"] == [110.0 - 80.0, 215.0 - 45.0], "the parent was not touched")
g = d.detail_geometry(det)
ok(near(g["c"], (300.0, 95.0)) and abs(g["r"] - 40.0) < 1e-9, "the circle is where it was put on the sheet, twice as big as on the parent")
ok(near(g["pc"], (par["origin"][0] + 14.0, par["origin"][1] + 13.0)) and abs(g["pr"] - 20.0) < 1e-9, "the circle on the parent is at the centre clicked, 20 mm")
ok(d.detail_label(det) == ("DETAIL A", "SCALE 2:1"), "the label says DETAIL A / SCALE 2:1")
ok(near(d.bbox(det), (260.0, 55.0, 340.0, 135.0)), "the box of a detail view is its circle")
# the same point of the model is where it should be in both views: the detail is the parent, magnified about the circle
c3 = det["region"]["c"]
hole = [None]
for e in d.projection(par).vis:
    if e["t"] == "circle" and abs(e["c"][0] - 10) < 1e-6 and abs(e["c"][1] - 10) < 1e-6:
        hole[0] = e
ok(hole[0] is not None, "the projection has the small hole at (10, 10) in the frame of the view")
hp, dp = (par["origin"][0] + 10.0, par["origin"][1] + 10.0), (det["origin"][0] + 2 * 10.0, det["origin"][1] + 2 * 10.0)
ok(near((dp[0] - g["c"][0], dp[1] - g["c"][1]), (2 * (hp[0] - g["pc"][0]), 2 * (hp[1] - g["pc"][1]))), "a point of the model is at twice its distance from the centre of the circle in the detail")
ok(near(d.clip_of(det), (14.0, 13.0, 20.0)) and d.clip_of(par) is None, "clip_of: the circle in the view's frame; none for an ordinary view")
ok(d.details_of(pid) == [det] and d.details_of(did) == [], "details_of")

# what is refused
for fn, text in ((lambda: d.add_detail(did, (0, 0), 5), "a detail of a detail"), (lambda: d.add_detail(pid, (0, 0), 0), "a circle without a radius"), (lambda: d.add_detail(pid, (0, 0), -3), "a negative radius"),
                 (lambda: d.add_detail(pid, (0, 0), 5, scale=0), "a scale of zero"), (lambda: d.turn_view(did, 1), "turning a detail view by itself"),
                 (lambda: d.set_orient(did, "Front"), "another orientation for a detail view"), (lambda: d.add_projected(did, "right", (200, 100)), "a view projected from a detail view"),
                 (lambda: d.set_detail(pid, letter="B"), "a letter for a view that is not a detail")):
    try:
        fn()
        ok(False, f"{text} is refused")
    except M.DrawingError:
        ok(True, f"{text} is refused")

# letters, radius, scale
d2 = d.add_detail(pid, (100, 45), 15, pos=(300, 220))
ok(d2["letter"] == "B" and d2["name"] == "Detail B", "the next detail is B")
d.remove_view(d2["id"])
d2 = d.add_detail(pid, (100, 45), 15, pos=(300, 220))
ok(d2["letter"] == "B", "(its id changes, the letter is the next one that is free)")
d.set_detail(did, letter="c")
ok(det["letter"] == "C" and det["name"] == "Detail C" and d.detail_label(det)[0] == "DETAIL C", "a letter can be changed (capitals; the name that was the default follows)")
det["name"] = "My detail"
d.set_detail(did, letter="A")
ok(det["letter"] == "A" and det["name"] == "My detail", "a name a person gave stays")
det["name"] = "Detail A"
for bad in ("B", "", "ABCD", "a b", "1-2"):
    try:
        d.set_detail(did, letter=bad)
        ok(False, f"the letter {bad!r} is refused")
    except M.DrawingError:
        ok(True, f"the letter {bad!r} is refused")
for bad in (0, -1, float("inf")):
    try:
        d.set_detail(did, radius=bad)
        ok(False, f"the radius {bad!r} is refused")
    except M.DrawingError:
        ok(True, f"the radius {bad!r} is refused")
d.remove_view(d2["id"])
d.set_detail(did, radius=10.0)
g = d.detail_geometry(det)
ok(abs(g["r"] - 20.0) < 1e-9 and abs(g["pr"] - 10.0) < 1e-9 and near(g["c"], (300, 95)), "a new radius changes the circle on both views, its centre stays")
d.set_detail(did, radius=20.0)
d.set_scale(did, 4.0)
g = d.detail_geometry(det)
ok(near(g["c"], (300, 95)) and abs(g["r"] - 80.0) < 1e-9 and d.detail_label(det)[1] == "SCALE 4:1", "a new scale keeps the middle of the circle: it grows round it, the label follows")
d.set_scale(did, "5:2")
ok(abs(det["scale"] - 2.5) < 1e-12 and near(d.detail_geometry(det)["c"], (300, 95)), "a scale can be typed")
ok(d.detail_label(det)[1] == "SCALE 2.5:1", "(an odd scale is written as it is)")
d.set_scale(did, 2.0)

# a dimension on the detail: the number is the model's; the placement is round the circle
pr = d.projection(det)
ref = A.pick(pr, (10 + 1.5, 10), 0.3, edges=True, points=False, clip=d.clip_of(det))
dim = d.add_dim(did, [ref], "diameter")
ok(A.text(dim) == "⌀3" and abs(A.value(dim) - 3.0) < 1e-9, "a diameter on the detail says ⌀3: the model's number, whatever the scale")
ok(near(dim["bb"], (14 - 20, 13 - 20, 14 + 20, 13 + 20)), "it is placed against the circle (its box), not the whole part")
d.set_scale(did, 8.0)
ok(A.text(dim) == "⌀3", "(still ⌀3 at 8:1)")
d.set_scale(did, 2.0)

# picking: only what the circle shows
tolm = 0.3
clip = d.clip_of(det)
ok(A.pick(pr, (10.0, 10.0), tolm, clip=clip) == {"k": "pt", "p": (10.0, 10.0)}, "the centre of a hole inside the circle can be picked")
ok(A.pick(pr, (0.0, 0.0), tolm, clip=clip) is not None, "(the corner of the plate is inside the circle too)")
ok(A.pick(pr, (0.0, 90.0), tolm, clip=clip) is None and A.pick(pr, (0.0, 90.0), tolm) is not None, "a corner far outside the circle cannot be picked (it can on an ordinary view)")
tiny = (13.0, 13.0, 6.0)
ok(A.pick(pr, (19.5, 10.0), 1.2, clip=tiny) is None, "the hole at (22, 10) is outside a small circle: its edge is not picked, though the pointer is inside the circle and within reach of the edge")
ok(A.pick(pr, (19.5, 10.0), 1.2) is not None, "(without the circle it is)")
ok(A.pick(pr, (16.0, 16.0), 1.0, clip=tiny)["k"] in ("pt", "circle"), "one that is inside it is")

# turning the parent: the detail turns with it
p3 = model_pt(par, 10.0, 10.0)                                                 # the small hole, as a point of the model (what it is whatever the view does)
d.turn_view(pid, 1)
ok(par["turn"] == 1 and det["turn"] == 1 and det["up"] == par["up"] and det["eye"] == par["eye"], "turning the parent turns its detail view with it (same direction, same turn)")
ok(near(d.detail_geometry(det)["c"], (300, 95)), "the circle of the detail stays where it is on the sheet")
g = d.detail_geometry(det)
found = [e for e in d.projection(par).vis if e["t"] == "circle" and near(e["c"], M.Drawing._frame_point(par, p3), 1e-6)]
ok(len(found) == 1, "after the turn the small hole is where the model's point says it is in the projection of the parent (right / up are the projection's axes)")
hp, dp = sheet_of(par, p3), sheet_of(det, p3)
ok(near((dp[0] - g["c"][0], dp[1] - g["c"][1]), (2 * (hp[0] - g["pc"][0]), 2 * (hp[1] - g["pc"][1]))), "and it is still at twice its distance from the centre of the circle in the detail")
ok(not d.lost_annots() and A.text(d.annot(dim["id"])) == "⌀3", "the dimension of the detail turned with it, it is not lost")
d.turn_view(pid, -1)
ok(par["turn"] == 0 and det["turn"] == 0 and not d.lost_annots(), "and back")

# a parent that looks another way: its detail has nothing to show, and goes (with what was on it); the same direction keeps it
snap = d.snapshot()
d.set_orient(pid, "Top")
ok([v["id"] for v in d.views] == [pid, did] and len(d.dims) == 1, "the same orientation again changes nothing: the detail stays")
d.set_orient(pid, "Front")
ok([v["id"] for v in d.views] == [pid] and not d.dims, "another orientation: the detail view goes, and its dimension with it")
d.restore(snap)
ok([v["id"] for v in d.views] == [pid, did] and len(d.dims) == 1 and d.view(did)["kind"] == "detail", "(undo brings it back with its dimension)")
par, det = d.view(pid), d.view(did)

# removing
snap = d.snapshot()
d.remove_view(did)
ok([v["id"] for v in d.views] == [pid] and not d.dims, "a detail view can be deleted: its parent stays, its dimension goes")
d.restore(snap)
d.remove_view(pid)
ok(not d.views and not d.dims, "the parent deleted: its detail views go too, with what was on them")
d.restore(snap)
d.remove_model(mid)
ok(not d.views and not d.models, "the model removed: every view of it, detail views too")
d.restore(snap)
mid = d.models[0]["id"]

# the model changes: the detail is drawn again with its parent
ids = d.refresh_model(mid, plate(170, 90), name="Plate")
ok(ids == [pid, did], f"a model that changed: the views drawn again are the parent and its detail ({ids})")
ok(near(d.frame_box(d.view(pid)), (0, 0, 170, 90)) and d.view(did)["kind"] == "detail", "the parent shows the new plate, the detail is still a detail")
d.refresh_model(mid, DATA, name="Plate")
par, det = d.view(pid), d.view(did)

# the file
txt = d.to_json()
dfile = M.Drawing.from_json(txt)
fd = dfile.view(did)
ok(fd["kind"] == "detail" and fd["of"] == pid and fd["letter"] == "A" and near(fd["region"]["c"], det["region"]["c"]) and fd["region"]["r"] == 20.0 and abs(fd["scale"] - 2.0) < 1e-12, "a detail view is in the file: the view it is of, the letter, the circle, the scale")
ok(near(dfile.detail_geometry(fd)["c"], d.detail_geometry(det)["c"]) and len(dfile.dims) == 1 and not dfile.lost_annots(), "and opens where it was, with its dimension")
raw = json.loads(txt)
for what, edit in (("no circle", lambda v: v.pop("region")), ("a circle without a radius", lambda v: v["region"].update(r=0)), ("a circle with a centre of two numbers", lambda v: v["region"].update(c=[1, 2])),
                   ("no letter", lambda v: v.update(letter="")), ("no parent", lambda v: v.update(of="v99")), ("a parent that is the detail itself", lambda v: v.update(of=v["id"])),
                   ("a scale of zero", lambda v: v.update(scale=0))):
    r2 = json.loads(txt)
    edit(next(v for v in r2["views"] if v["id"] == did))
    got = M.Drawing.from_json(json.dumps(r2))
    ok([v["id"] for v in got.views] == [pid] and not got.dims, f"a damaged file ({what}): the detail view goes with what was on it, the rest opens")

# ---------------------------------------------------------------------------------------------------------------------------- what is painted (no window)
dr = M.Drawing()
dr.set_sheet("iso_a3", True, False)
m2 = dr.add_model("Plate", "part", DATA, src="n1")
pv = dr.add_view(m2, "Top", (110, 215), scale=1.0)
dv = dr.add_detail(pv["id"], (14.0, 13.0), 20.0, pos=(300.0, 95.0))
W, H = dr.sheet_dims()
PXMM = 4.0


def render(drawing, selected=(), px=PXMM):
    r = R.Renderer(drawing)
    img = QImage(int(W * px), int(H * px), QImage.Format.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(px, px)
    r.paint(p, min_px=None, selected=selected)
    p.end()
    return img, r


def dark(img, x, y, px=PXMM):
    """Is the pixel of the sheet point (x, y up, mm) dark?"""
    c = img.pixelColor(int(round(x * px)), int(round((H - y) * px)))
    return c.red() < 140 and c.green() < 140 and c.blue() < 140


def ring(img, cx, cy, r0, r1, a0, a1, px=PXMM):
    """How many dark pixels there are in a ring part (radii r0..r1 mm, angles a0..a1 degrees, y up)."""
    n = 0
    rr = r0
    while rr <= r1:
        a = a0
        while a <= a1:
            n += 1 if dark(img, cx + rr * math.cos(math.radians(a)), cy + rr * math.sin(math.radians(a)), px) else 0
            a += 0.5
        rr += 0.25
    return n


img, rend = render(dr)
c = dr.detail_geometry(dv)["c"]
rad = dr.detail_geometry(dv)["r"]
ok(ring(img, c[0], c[1], 0, rad - 2.0, 0, 360) > 300, "inside the circle of the detail view the lines are drawn (the corner, the holes)")
ok(ring(img, c[0], c[1], rad + 1.5, rad + 6.0, 0, 180) == 0, "and outside it, above the centre, nothing is: the lines of the plate that go on are cut at the circle")
ok(ring(img, c[0], c[1], rad - 0.2, rad + 0.2, 0, 360) > 150, "the circle round the detail is drawn")
pc, pr_ = dr.detail_geometry(dv)["pc"], dr.detail_geometry(dv)["pr"]
ok(ring(img, pc[0], pc[1], pr_ - 0.15, pr_ + 0.15, 0, 360) > 20, "the circle the detail came from is drawn on the parent")
lx = (c[0] - 12, c[0] + 12)
ok(sum(1 for i in range(96) for j in range(48) if dark(img, lx[0] + i * 0.25, c[1] - rad - 15 + j * 0.25)) > 30, "DETAIL A and SCALE 2:1 are written under the circle")
sel_img, _ = render(dr, selected=(dv["id"],))
best = max((sel_img.pixelColor(int(round((c[0] + rad + dx * 0.25) * PXMM)), int(round((H - c[1]) * PXMM))) for dx in range(-8, 9)), key=lambda q: q.blue() - q.red())
ok(best.blue() > best.red() + 60, "a selected detail view is blue")
# hit testing: inside the circle near a line, on the circle, outside it
hv = rend.hit_view
line_x = dr.view(dv["id"])["origin"][0] + 2.0 * 0.0                         # the left edge of the plate (x = 0)
ok(hv(line_x, c[1], 0.5) == dv["id"], "a click on a line inside the circle finds the detail view")
ok(hv(c[0] + rad, c[1], 0.5) == dv["id"], "a click on its circle finds it")
ok(hv(c[0] + rad + 5.0, c[1] + 5.0, 0.5) is None, "a click outside its circle finds nothing (the lines that are cut are not there)")
ok(hv(line_x, c[1] + rad + 10.0, 0.5) is None, "not even on the line that goes on above the circle")
ok(hv(pv["origin"][0] + 80.0, pv["origin"][1] + 45.0, 0.5) == pv["id"], "the parent is found where the detail is not")
ok(near(rend.view_box(dv), (c[0] - rad, c[1] - rad, c[0] + rad, c[1] + rad)), "the box of a detail view is its circle")
# a style that shows a surface is clipped too
dr.set_style(dv["id"], "shaded_edges")
img2, _ = render(dr)
ok(ring(img2, c[0], c[1], rad + 1.5, rad + 6.0, 0, 180) == 0 and ring(img2, c[0], c[1], 0, rad - 2.0, 0, 360) > 300, "Shaded With Edges: the picture of the surface is cut at the circle as well")
dr.set_style(dv["id"], "hlv")
# DRW-10: what the Dimension tool picked is coloured only inside the circle (the whole edge of the model runs on beyond it)
blue_img = QImage(int(W * PXMM), int(H * PXMM), QImage.Format.Format_ARGB32)
blue_img.fill(QColor("white"))
bp = QPainter(blue_img)
bp.setRenderHint(QPainter.RenderHint.Antialiasing)
bp.scale(PXMM, PXMM)
rend.paint_ref(bp, dv["id"], {"k": "line", "a": (0.0, 0.0), "b": (0.0, 90.0)}, QColor(0, 0, 255), 0.9)
bp.end()
isblue = lambda x, y: (lambda q: q.blue() > 150 and q.red() < 110)(blue_img.pixelColor(int(round(x * PXMM)), int(round((H - y) * PXMM))))
half = math.sqrt(rad ** 2 - (c[0] - line_x) ** 2)                             # how far the circle reaches along the edge, up and down from the middle
ok(isblue(line_x, c[1]) and isblue(line_x, c[1] + half - 3.0), "a picked edge of the detail view is coloured inside the circle")
ok(not isblue(line_x, c[1] + half + 3.0) and not isblue(line_x, c[1] + rad + 40.0), "and not outside it (the edge of the plate runs on above the circle: the colour does not)")

# the PDF: vector, clipped, with the text
import dr_pdf
pdf0 = os.path.join(tmp, "detail0.pdf")
dr_pdf.export_pdf(dr, pdf0)
import fitz
page = fitz.open(pdf0)[0]
words = page.get_text()
ok("DETAIL A" in words and "SCALE 2:1" in words, f"the PDF has DETAIL A and SCALE 2:1 as text ({words.split()[:6]})")
ok(any(w[4] == "A" for w in page.get_text("words")), "and the letter A beside the circle on the parent")
dpi = 150
pix = page.get_pixmap(dpi=dpi)
k = dpi / 25.4


def pdark(x, y):
    px_, py_ = int(round(x * k)), int(round((H - y) * k))
    if not (0 <= px_ < pix.width and 0 <= py_ < pix.height):
        return False
    r_, g_, b_ = pix.pixel(px_, py_)[:3]
    return r_ < 140 and g_ < 140 and b_ < 140


def pring(r0, r1, a0, a1):
    n, rr = 0, r0
    while rr <= r1:
        a = a0
        while a <= a1:
            n += 1 if pdark(c[0] + rr * math.cos(math.radians(a)), c[1] + rr * math.sin(math.radians(a))) else 0
            a += 0.5
        rr += 0.25
    return n


ok(pring(0, rad - 2.0, 0, 360) > 300 and pring(rad + 1.5, rad + 6.0, 0, 180) == 0, "in the PDF the lines are cut at the circle too")

# ---------------------------------------------------------------------------------------------------------------------------- the window: the tool
t = T.DrawingTab()
t.resize(1300, 820)
t.show()
settle()
t.d.set_sheet("iso_a3", True, False)
cv, out = t.canvas, t.outline
mid = t.d.add_model("Plate", "part", DATA, src="n1")
par = t.d.add_view(mid, "Top", (110, 215), scale=1.0)
PID = par["id"]
t.commit("view")
cv.fit()
settle()
at = lambda x, y: cv.to_screen(x, y).toPoint()
S = lambda p: (par["origin"][0] + par["scale"] * p[0], par["origin"][1] + par["scale"] * p[1])


def click(x, y):
    QTest.mouseMove(cv, at(x, y))
    QTest.mouseClick(cv, Qt.MouseButton.LeftButton, pos=at(x, y))
    settle()


def move(x, y):
    QTest.mouseMove(cv, at(x, y))
    settle()


ok("detail" in t.act and t.act["detail"].text().replace("\n", " ") == "Detail View" and not t.act["detail"].isChecked(), "the ribbon has a Detail View button")
ok("detail" in T.TOOL_KEYS and "detail" in T.NEEDS_VIEW, "it is a tool that picks on a view")
nviews, nundo = len(t.d.views), len(t.undo_stack)
t.act["detail"].click()
settle()
ok(cv.tool == "detail" and t.act["detail"].isChecked() and not t.act["select"].isChecked(), "the button opens the Detail View tool")
ok(t.props.currentWidget() is t.tool_panel and t.tool_panel.title.text() == "Detail View", "its panel says what to click")

# a click that is not on a view
click(300, 40)
ok(cv.detail is None, "a click that is on no view does nothing")
# the centre: it snaps to the centre of a hole near the click
x0, y0 = S((10.0, 10.0))
click(x0 + 0.5, y0 + 0.4)
ok(cv.detail is not None and cv.detail["par"] == PID and near(cv.detail["c"], (10.0, 10.0), 1e-9), "the centre snaps to the middle of the hole that is near the click")
ok("Click a point on the circle" in cv._tool_hint("detail"), "the hint asks for a point on the circle")
# a radius that is too small
click(x0 + 0.5, y0 + 0.4)
ok(cv.detail is not None and cv.detail["float"] is None and len(t.d.views) == nviews, "a point that is too near the centre makes no circle")
# the radius: 22 mm on the sheet (22 mm on a 1:1 view)
click(x0 + 22.0, y0)
ok(cv.detail["float"] is not None and len(t.d.views) == nviews + 1, "the second click makes the circle; the detail view follows the pointer")
fl = t.d.view(cv.detail["float"])
ok(fl["kind"] == "detail" and abs(fl["region"]["r"] - 22.0) < 0.6 and near(fl["region"]["c"], model_pt(par, 10.0, 10.0), 1e-6), "the circle is 22 mm (to the pixel) round the hole")
move(300, 90)
ok(near(t.d.detail_geometry(t.d.view(fl["id"]))["c"], (300.0, 90.0), 0.6), "the detail view follows the pointer by the middle of its circle")
ok(len(t.undo_stack) == nundo, "nothing is in the undo list yet")
# Esc takes it back, a second Esc ends the tool
QTest.keyClick(cv, Qt.Key.Key_Escape)
settle()
ok(cv.detail is None and len(t.d.views) == nviews and cv.tool == "detail", "Esc takes the detail view away (the tool is still open)")
QTest.keyClick(cv, Qt.Key.Key_Escape)
settle()
ok(cv.tool is None and len(t.d.views) == nviews and len(t.undo_stack) == nundo and t.act["select"].isChecked(), "Esc again ends the tool; nothing was added")
# the whole thing, then put it down
t.act["detail"].click()
settle()
click(x0 + 0.5, y0 + 0.4)
click(x0 + 22.0, y0)
move(300, 90)
click(300, 90)
dets = [v for v in t.d.views if v["kind"] == "detail"]
ok(len(dets) == 1 and cv.tool is None and cv.detail is None, "the third click puts it down and ends the tool")
DID = dets[0]["id"]
DET = lambda: t.d.view(DID)
R0 = DET()["region"]["r"]
ok(near(t.d.detail_geometry(DET())["c"], (300.0, 90.0), 0.6) and abs(DET()["scale"] - 2.0) < 1e-12 and DET()["letter"] == "A", "it is where it was put, at 2:1, called A")
ok(len(t.undo_stack) == nundo + 1 and cv.sel == DID, "one step to undo, and it is the selected view")
t.do_undo()
settle()
ok(not [v for v in t.d.views if v["kind"] == "detail"] and len(t.d.views) == nviews, "undo takes the detail view away")
t.do_redo()
settle()
ok(len([v for v in t.d.views if v["kind"] == "detail"]) == 1 and DET()["letter"] == "A" and DET()["region"]["r"] == R0, "redo brings it back")
cv.set_selected(DID)
settle()
ok(out.cur_kind == "view" and out.details.currentIndex() == 3 and out.v_det_of.isVisibleTo(out) and out.v_det_letter.text() == "A" and abs(out.v_det_r.value() - R0) < 0.006,
   "its Details show the view it is of, the letter and the radius")
ok(not out.v_orient.isEnabled() and not out.v_turn_l.isEnabled() and not out.v_turn_r.isEnabled() and not t.act["turn_left"].isEnabled(), "its orientation and turn are the parent's: not offered")
item = out.items[DID]
ok(item.text(0).startswith("Detail A") and "of Drawing View1" in item.text(0) and "2:1" in item.text(0), f"the Outline lists it ({item.text(0)!r})")
ok(t.sheet_lbl.text().endswith("Detail A  2:1"), "the strip under the sheet says Detail A 2:1")

# the Details edit it
n = len(t.undo_stack)
c_before = t.d.detail_geometry(DET())["c"]
out.v_scale.setCurrentText("4:1")
out.scale_edited()
settle()
ok(abs(DET()["scale"] - 4.0) < 1e-12 and near(t.d.detail_geometry(DET())["c"], c_before, 1e-9) and len(t.undo_stack) == n + 1, "the Scale changes it round the middle of the circle, one step")
out.v_det_letter.setText("b")
out.v_det_letter.editingFinished.emit()
settle()
ok(DET()["letter"] == "B" and out.v_det_letter.text() == "B" and len(t.undo_stack) == n + 2, "the letter can be changed (B)")
out.v_det_letter.setText("zzzz")
out.v_det_letter.editingFinished.emit()
settle()
ok(DET()["letter"] == "ZZZ", "a letter that is too long is cut to what the box takes (three)")
out.v_det_letter.setText("A")
out.v_det_letter.editingFinished.emit()
settle()
out.v_det_r.setValue(10.0)
settle()
ok(abs(DET()["region"]["r"] - 10.0) < 1e-9 and abs(t.d.detail_geometry(DET())["r"] - 40.0) < 1e-9, "the radius of the circle can be changed")
t.do_undo()
settle()
ok(abs(DET()["region"]["r"] - R0) < 1e-9, "(undo)")
t.set_view_scale(DID, "2:1")
settle()

# a dimension on it, with the Dimension tool: only what the circle shows can be picked
cv.set_selected(None)
dc = t.d.detail_geometry(DET())["c"]
hx, hy = dc[0], dc[1]                                                          # the centre of the circle is the centre of the hole at (10, 10)
t.start_tool("dim", "dia")
settle()
sx, sy = hx + 2.0 * 1.5, hy                                                    # the edge of the hole: radius 1.5 at 2:1
hit = cv.pick_at(sx, sy)
ok(hit is not None and hit[0] == DID and hit[1]["k"] == "circle", "the Dimension tool picks the edge of a hole of the detail view")
far = (dc[0] + t.d.detail_geometry(DET())["r"] + 6.0, dc[1])
ok(cv.pick_at(*far) is None, "and nothing outside its circle")
click(sx, sy)
ok(cv.float_annot is not None, "a diameter follows the pointer")
click(hx - 30, hy - 25)
dm = t.d.dims[0]
ok(dm["view"] == DID and A.text(dm) == "⌀3" and cv.float_annot is None, "put down: ⌀3 on the detail view (the model's number at 2:1)")
cv.tool_end()
settle()
ok(any("⌀3" in out.items[DID].child(i).text(0) for i in range(out.items[DID].childCount())), "the Outline lists it under the detail view")

# DRW-10: Horizontal, from the centre of a hole to the long edge of the plate, in the detail view: the dimension line goes where the pointer is, anywhere in the circle
nu = len(t.undo_stack)
t.start_tool("dim", "h")
settle()
edge_x = t.d.view(DID)["origin"][0]                                            # the left edge of the plate (x = 0) on the sheet
click(hx, hy)
click(edge_x, hy + 14.0)
dm2 = t.d.annot(cv.float_annot) if cv.float_annot else None
ok(dm2 is not None and dm2["type"] == "linear" and dm2["mode"] == "h" and [r["k"] for r in dm2["refs"]] == ["pt", "line"], "a hole centre and the edge of the plate: a Horizontal dimension follows the pointer")
ok(dm2 is not None and abs(math.hypot(*(dm2["refs"][1]["b"][i] - dm2["refs"][1]["a"][i] for i in (0, 1)))) > 80.0, "(the edge it holds is the whole edge of the model, much longer than the circle shows)")
yline = lambda: [sg for sg, k in zip(t.d.dim_shape(t.d.annot(cv.float_annot))["segs"], t.d.dim_shape(t.d.annot(cv.float_annot))["kinds"]) if k == "dim"][0]
res = []
for dy in (-30.0, -15.0, 0.0, 12.0, 25.0, 38.0):
    move(hx - 8.0, hy + dy)
    seg = yline()
    px_tol = 1.5 / cv.k                                                        # (the mouse is on whole pixels: the pointer is where the pixel is)
    res.append(abs(float(seg[0][1]) - (hy + dy)) < px_tol and abs(float(seg[1][1]) - (hy + dy)) < px_tol)
ok(all(res), f"the pointer anywhere inside the circle (above, level with, below the hole): the dimension line is at the pointer's height ({res})")
move(hx - 8.0, hy + 12.0)
click(hx - 8.0, hy + 12.0)
dd = t.d.dims[-1]
ok(cv.float_annot is None and dd["view"] == DID and len(t.d.dims) == 2, "a click puts it down there")
q0 = t.d.dim_shape(dd)["q"]
r_before = t.d.view(DID)["region"]["r"]
t.d.set_detail(DID, radius=r_before * 0.5)
ok(abs(t.d.dim_shape(dd)["q"] - q0) < 1e-9, "a smaller circle for the detail view does not move the dimension")
t.d.set_detail(DID, radius=r_before)
cv.tool_end()
t.do_undo()
settle()
ok(len(t.d.dims) == 1 and len(t.undo_stack) == nu, "(undo takes it away again)")

# the parent turns, the detail with it; the parent's Details do not offer detail rows
cv.set_selected(PID)
settle()
ok(not out.v_det_of.isVisibleTo(out) and out.v_orient.isEnabled(), "the Details of an ordinary view have no detail rows")
n = len(t.undo_stack)
t.turn_selected(1)
settle()
ok(t.d.view(PID)["turn"] == 1 and DET()["turn"] == 1 and not t.d.lost_annots() and len(t.undo_stack) == n + 1, "the Turn buttons of the parent turn its detail view with it (one step)")
t.do_undo()
settle()
ok(t.d.view(PID)["turn"] == 0 and DET()["turn"] == 0, "(undo)")
# another orientation of the parent: the detail goes, with a word about it
t.set_view_orient(PID, "Front")
settle()
ok(not [v for v in t.d.views if v["kind"] == "detail"] and not t.d.dims, "another orientation of the parent: the detail view and its dimension go")
t.do_undo()
settle()
ok(len([v for v in t.d.views if v["kind"] == "detail"]) == 1 and len(t.d.dims) == 1, "(undo brings them back)")
# Refresh Views draws it again with its parent
t.refresh_views()
settle()
ok(len([v for v in t.d.views if v["kind"] == "detail"]) == 1 and not t.d.lost_annots(), "Refresh Views draws the parent and its detail again; the dimension is still found")
# delete the detail view: its dimension goes, the parent stays; undo; delete the parent: both go
cv.set_selected(DID)
settle()
n = len(t.undo_stack)
t.delete_selected()
settle()
ok([v["id"] for v in t.d.views] == [PID] and not t.d.dims and len(t.undo_stack) == n + 1, "Delete on the detail view: it goes with its dimension, the parent stays")
t.do_undo()
settle()
ok(len(t.d.views) == 2 and len(t.d.dims) == 1, "(undo)")
cv.set_selected(PID)
t.delete_selected()
settle()
ok(not t.d.views and not t.d.dims, "Delete on the parent: its detail view goes with it")
t.do_undo()
settle()
ok(len(t.d.views) == 2, "(undo)")

# the file and the PDF
path = os.path.join(tmp, "detail.opdraw")
ok(t.save_to(path), "saved")
d5 = M.Drawing.from_json(open(path, encoding="utf-8").read())
ok(len([v for v in d5.views if v["kind"] == "detail"]) == 1, "and opened again with its detail view")
pdf = os.path.join(tmp, "detail.pdf")
ok(t.export_pdf(pdf) == pdf and "DETAIL A" in fitz.open(pdf)[0].get_text(), "exported: DETAIL A is text in the PDF")

# saving while a detail view still follows the pointer: the file does not have it
t.act["detail"].click()
settle()
bx, by = S((100.0, 45.0))
click(bx, by)
click(bx + 10.0, by)
ok(cv.detail is not None and cv.detail["float"] is not None and len([v for v in t.d.views if v["kind"] == "detail"]) == 2, "a second detail follows the pointer (B)")
path2 = os.path.join(tmp, "detail_half.opdraw")
ok(t.save_to(path2), "saved while it follows the pointer")
saved = M.Drawing.from_json(open(path2, encoding="utf-8").read())
ok(len(saved.views) == 2 and [v["letter"] for v in saved.views if v["kind"] == "detail"] == ["A"], "the file has the detail view that was put down, not the one that follows the pointer")
ok(cv.detail is None and len(t.d.views) == 2 and cv.tool == "detail", "and the half-made one is taken back (the tool is still open)")
cv.tool_end()
settle()

# a tool that is clicked on a detail view, or when there is no view
t.act["detail"].click()
settle()
dc = t.d.detail_geometry(t.d.views[-1])["c"] if t.d.views[-1]["kind"] == "detail" else None
if dc is not None:
    click(dc[0], dc[1])
    ok(cv.detail is None, "a detail view of a detail view is not made (the click on a detail view does nothing)")
cv.tool_end()
settle()
t2 = T.DrawingTab()
t2.show()
settle()
t2.start_tool("detail")
settle()
ok(cv.tool is None and t2.canvas.tool == "detail", "(a drawing with no view: the tool opens, and says there is nothing to pick on)")
t2.canvas.tool_end()

print()
print("ALL OK" if not FAILS else f"{len(FAILS)} FAILED: " + "; ".join(FAILS))
sys.exit(1 if FAILS else 0)
