"""Drawings (dev add-on drawings): a dimension and its number stay joined (DRW-9) - a linear dimension (horizontal, vertical, along an edge) whose number was moved past an extension line gets
its dimension line run on to under the number (right or left, also when the gap is too narrow for the arrows); the number of an angle slides along the arc (past the lines too, where the arc
runs on under it), held by its number the quadrant stays, held by the arc it takes the quadrant the pointer is in; the lines are picked, painted and in the PDF, and kept in the file, in undo and
when the view is turned.   python test_dr_lead.py"""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import copy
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
import numpy as np
import dr_annot as A
import dr_model as M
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


def near(a, c, tol=1e-6):
    return abs(a - c) <= tol


def nearp(p, q, tol=1e-6):
    return abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol


def line(a, c):
    return {"t": "line", "a": a, "b": c, "pts": [a, c], "n": 0}


def pt(x, y):
    return {"k": "pt", "p": (x, y)}


def leads(shp):
    return [sg for sg, k in zip(shp["segs"], shp["kinds"]) if k == "lead"]


def wedge():
    """A triangle (0,0) (60,0) (60,60): a 45 degree corner at the origin."""
    import pm_model as pm
    import sk_tools as sk
    d = pm.Document()
    d.params = {"H": "10"}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    sk._loop(m, [(0, 0), (60, 0), (60, 60)])
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    return json.loads(d.to_json())


tmp = tempfile.mkdtemp(prefix="dr_lead_")
DATA = wedge()
W_DEF = A.TEXT_W                                                  # (the width of one character the shape guesses with when it is not told)

# ---------------------------------------------------------------------------------------------------------------------------- a horizontal dimension (no window)
dh = A.new_dim([pt(0, 0), pt(30, 0)], (0, 0, 30, 0), "linear", "h")
s0 = A.shape(dh, 1.0, (0.0, 0.0))
ok(len(s0["segs"]) == len(s0["kinds"]) and not leads(s0), "a number in the middle: nothing runs on")
dh["t"] = 14.0
ok(not leads(A.shape(dh, 1.0, (0.0, 0.0))), "a number that is still between the extension lines (14 mm along the line: 29 of 30): nothing runs on")
dh["t"] = 20.0
sh = A.shape(dh, 1.0, (0.0, 0.0))
ld = leads(sh)
w2 = W_DEF * len("30")
ok(len(ld) == 1 and nearp(ld[0][0], (30.0, 8.0)) and nearp(ld[0][1], (35.0 + w2 / 2 + A.LEAD_PAD, 8.0)), f"the number past the right extension line: the dimension line runs on from its end to just past the number ({ld[0].tolist() if ld else None})")
ok(sh["kinds"].count("dim") == 1 and sh["kinds"].count("ext") == 2 and len(sh["heads"]) == 2, "the dimension line, the two extension lines and the two arrows are as they were")
ok(near(sh["at"][0], 35.0) and near(sh["at"][1], 8.0 + A.TEXT_LIFT + A.TEXT_H / 2.0), "the number stays where it was put: over the line it runs on on")
shw = A.shape(dh, 1.0, (0.0, 0.0), 12.0)
ok(nearp(leads(shw)[0][1], (35.0 + 6.0 + A.LEAD_PAD, 8.0)), "told how wide the number is (the renderer measures it with the font) the line runs to just past the real width")
dh["t"] = -20.0
sl = A.shape(dh, 1.0, (0.0, 0.0))
ok(len(leads(sl)) == 1 and nearp(leads(sl)[0][0], (0.0, 8.0)) and nearp(leads(sl)[0][1], (-5.0 - w2 / 2 - A.LEAD_PAD, 8.0)), "the number past the left extension line: it runs on to the left")
dh["t"] = 15.5
ok(nearp(leads(A.shape(dh, 1.0, (0.0, 0.0)))[0][1], (30.5 + w2 / 2 + A.LEAD_PAD, 8.0)), "a number just past the line: it runs a little way")
dh["t"] = 20.0
mid_lead = tuple((np.array(ld[0][0]) + np.array(ld[0][1])) / 2)
ok(A.distance(sh, mid_lead) < 1e-9 and A.distance(A.shape(dh, 1.0, (0.0, 0.0)), mid_lead, 8.4) < 1e-9, "the line that runs on is part of the dimension for picking")
dh["t"] = 0.0
ok(A.distance(A.shape(dh, 1.0, (0.0, 0.0)), (36.0, 8.0)) > 3.0, "(with the number in the middle that place is empty)")
dh["t"] = 20.0
dh["t"] = 40.0                                                    # (the places along the line are paper mm: at twice the scale the line is 60 mm long)
sh2 = A.shape(dh, 2.0, (10.0, 10.0))
ok(nearp(leads(sh2)[0][0], (10.0 + 2.0 * 30.0, 10.0 + 8.0)), "on a view of twice the scale the dimension line is at the same distance on paper and the line runs on from its end")

# the gap is too narrow for the arrows between the extension lines: they point in from outside, the line is longer than the gap already
dn_ = A.new_dim([pt(0, 0), pt(4, 0)], (0, 0, 4, 0), "linear", "h")
dn_["t"] = 12.0
sn_ = A.shape(dn_, 1.0, (0.0, 0.0))
wn = W_DEF * len("4")
ok(nearp(leads(sn_)[0][0], (4 + 2.2 * A.ARROW, 8.0)) and nearp(leads(sn_)[0][1], (14.0 + wn / 2 + A.LEAD_PAD, 8.0)), "a narrow gap: it runs on from the end of the line that already goes past the arrow")
dn_["t"] = 3.0
ok(not leads(A.shape(dn_, 1.0, (0.0, 0.0))), "a number that is past the extension line but over the line that is already there needs nothing more")
dn_["t"] = -12.0
sn2 = A.shape(dn_, 1.0, (0.0, 0.0))
ok(nearp(leads(sn2)[0][0], (-2.2 * A.ARROW, 8.0)) and nearp(leads(sn2)[0][1], (-10.0 - wn / 2 - A.LEAD_PAD, 8.0)), "a narrow gap, the number to the left")

# ---------------------------------------------------------------------------------------------------------------------------- vertical and along an edge
dv = A.new_dim([pt(0, 0), pt(0, 30)], (0, 0, 0, 30), "linear", "v")
dv["t"] = 20.0
sv = A.shape(dv, 1.0, (0.0, 0.0))
lv = leads(sv)
ok(len(lv) == 1 and abs(lv[0][0][0] - lv[0][1][0]) < 1e-9 and nearp(lv[0][0], (-8.0, 30.0)) and nearp(lv[0][1], (-8.0, 35.0 + w2 / 2 + A.LEAD_PAD)), "vertical: the line runs on upwards from the top, on the same vertical")
ok(near(sv["ang"], math.pi / 2) and near(sv["at"][1], 35.0), "(the number reads upwards, at its place along the line)")
dv["t"] = -20.0
lv2 = leads(A.shape(dv, 1.0, (0.0, 0.0)))
ok(len(lv2) == 1 and nearp(lv2[0][0], (-8.0, 0.0)) and lv2[0][1][1] < -5.0 - w2 / 2, "vertical, past the bottom: it runs on downwards")
da = A.new_dim([pt(0, 0), pt(30, 40)], (0, 0, 30, 40), "linear", "a")
da["t"] = 40.0
sa = A.shape(da, 1.0, (0.0, 0.0))
la = leads(sa)
u = (0.6, 0.8)
dseg = [sg for sg, k in zip(sa["segs"], sa["kinds"]) if k == "dim"][0]
d_ = np.array(la[0][1]) - np.array(la[0][0])
ok(len(la) == 1 and abs(d_[0] * u[1] - d_[1] * u[0]) < 1e-9 and d_[0] * u[0] + d_[1] * u[1] > 0, "along an edge: the line runs on in the direction of the dimension line")
cr = (np.array(la[0][0]) - np.array(dseg[0]))
ok(abs(cr[0] * u[1] - cr[1] * u[0]) < 1e-9 and near(np.linalg.norm(d_), (65.0 + w2 / 2 + A.LEAD_PAD) - 50.0, 1e-9), "on the same line as the dimension line, from its end to just past the number")
ok(near(math.hypot(*(np.array(la[0][0]) - np.array(dseg[1]))), 0.0, 1e-9), "it starts where the dimension line ends (the arrow's tip)")
# a dimension of an edge: the line it measures sets the side; the number past the end of the edge is joined as well
de = A.new_dim([A.ref_of(line((0, 0), (30, 0))), pt(10, 10)], (0, 0, 30, 10), "linear", "a")
de["t"] = 25.0
ok(len(leads(A.shape(de, 1.0, (0.0, 0.0)))) == 1, "a distance from an edge to a point: the same")

# ---------------------------------------------------------------------------------------------------------------------------- an angle (no window)
L1, L2 = A.ref_of(line((0, 0), (30, 0))), A.ref_of(line((0, 0), (30, 30)))
an = A.new_dim([L1, L2], (0, 0, 30, 30))
ok(an["t"] == 0.0, "a new angle keeps where its number is along the arc: 0 (the middle)")
A.place(an, 1.0, (0.0, 0.0), (14.0 * math.cos(math.radians(22.5)), 14.0 * math.sin(math.radians(22.5))))
ok(near(an["rho"], 14.0) and (an["s1"], an["s2"]) == (1, 1) and near(A.value(an), 45.0), "placed in the 45 degree corner")
sa0 = A.shape(an, 1.0, (0.0, 0.0))
th0 = math.radians(22.5)
w3 = W_DEF * len("45°")
rr0 = 14.0 + A.TEXT_LIFT + abs(math.cos(th0)) * w3 / 2 + abs(math.sin(th0)) * A.TEXT_H / 2
ok(not leads(sa0) and nearp(sa0["at"], (rr0 * math.cos(th0), rr0 * math.sin(th0))) and nearp(sa0["ref"], (14.0 * math.cos(th0), 14.0 * math.sin(th0))), "in the middle: as before, the number outside the arc, nothing runs on")
old = copy.deepcopy(an)
del old["t"]
ok(nearp(A.shape(old, 1.0, (0.0, 0.0))["at"], sa0["at"]) and not leads(A.shape(old, 1.0, (0.0, 0.0))), "an angle from a file made before (no place for its number) has it in the middle")
an["t"] = -0.25                                                    # still inside the 45 degrees (the middle is 22.5; this is 8.2)
th1 = th0 - 0.25
si = A.shape(an, 1.0, (0.0, 0.0))
rr1 = 14.0 + A.TEXT_LIFT + abs(math.cos(th1)) * w3 / 2 + abs(math.sin(th1)) * A.TEXT_H / 2
ok(not leads(si) and nearp(si["at"], (rr1 * math.cos(th1), rr1 * math.sin(th1))) and nearp(si["ref"], (14.0 * math.cos(th1), 14.0 * math.sin(th1))), "slid inside the corner: the number moves round the arc and keeps its place just outside it")
hw_, hh_ = w3 / 2, A.TEXT_H / 2
ok(not any(abs(p[0] - si["at"][0]) < hw_ and abs(p[1] - si["at"][1]) < hh_ for p in si["segs"][0]), "and the box of the number does not touch the arc")
an["t"] = 0.75
su = A.shape(an, 1.0, (0.0, 0.0))
lu = leads(su)
th2 = th0 + 0.75
half2 = (abs(math.sin(th2)) * w3 / 2 + abs(math.cos(th2)) * A.TEXT_H / 2 + A.LEAD_PAD) / 14.0
ok(len(lu) == 1 and all(abs(math.hypot(p[0], p[1]) - 14.0) < 1e-9 for p in lu[0]), "past the upper line: the arc runs on (same radius)")
ok(nearp(lu[0][0], (14.0 * math.cos(math.radians(45)), 14.0 * math.sin(math.radians(45)))) and nearp(lu[0][0], su["segs"][0][-1]), "from where the arc ends (the arrow's tip on the upper line)")
ang_end = math.atan2(lu[0][-1][1], lu[0][-1][0])
ok(near(ang_end, th2 + half2, 1e-9) and ang_end > th2, f"to just past the number ({math.degrees(ang_end):.1f} degrees, the number is at {math.degrees(th2):.1f})")
ok(nearp(su["ref"], (14.0 * math.cos(th2), 14.0 * math.sin(th2))) and su["kinds"].count("dim") == 1, "the point of the arc the number is at moves with it")
an["t"] = -0.75
sdn = A.shape(an, 1.0, (0.0, 0.0))
ld2 = leads(sdn)
th3 = th0 - 0.75
half3 = (abs(math.sin(th3)) * w3 / 2 + abs(math.cos(th3)) * A.TEXT_H / 2 + A.LEAD_PAD) / 14.0
ok(len(ld2) == 1 and nearp(ld2[0][0], (14.0, 0.0)) and near(math.atan2(ld2[0][-1][1], ld2[0][-1][0]), th3 - half3, 1e-9), "past the lower line: it runs on down from the other end")
shw2 = A.shape(an, 1.0, (0.0, 0.0), 20.0)
half4 = (abs(math.sin(th3)) * 10.0 + abs(math.cos(th3)) * A.TEXT_H / 2 + A.LEAD_PAD) / 14.0
ok(near(math.atan2(leads(shw2)[0][-1][1], leads(shw2)[0][-1][0]), th3 - half4, 1e-9), "told the real width of the number it runs on to just past that")
ok(A.distance(sdn, tuple(ld2[0][len(ld2[0]) // 2])) < 1e-9, "the arc that runs on is picked with the dimension")
for t_ in (-3.0, -1.5, -0.4, 0.0, 0.4, 1.5, 3.0):                  # wherever the number is, its box clears the arc
    an["t"] = t_
    sb = A.shape(an, 1.0, (0.0, 0.0))
    segs_ = [p for sg in sb["segs"][:1] + leads(sb) for p in sg]
    ok(not any(abs(p[0] - sb["at"][0]) < hw_ and abs(p[1] - sb["at"][1]) < hh_ for p in segs_), f"t = {t_:+.1f}: the number clears the arc")

# ---------------------------------------------------------------------------------------------------------------------------- placing an angle with the pointer
an["t"] = 0.0
A.place(an, 1.0, (0.0, 0.0), (20.0 * math.cos(math.radians(100)), 20.0 * math.sin(math.radians(100))), number=True)
ok((an["s1"], an["s2"]) == (1, 1) and near(A.value(an), 45.0) and near(an["rho"], 20.0), "held by its number the quadrant stays (a pointer in the other quadrant does not change what is measured)")
ok(near(an["t"], math.radians(100 - 22.5), 1e-9), f"the number is where the pointer is round the corner: {math.degrees(an['t']):.1f} degrees from the middle")
A.place(an, 1.0, (0.0, 0.0), (9.0 * math.cos(math.radians(-30)), 9.0 * math.sin(math.radians(-30))), number=True)
ok(near(an["t"], math.radians(-52.5), 1e-9) and near(an["rho"], 9.0), "and its distance from the corner sets the radius of the arc (9)")
A.place(an, 1.0, (0.0, 0.0), (15.0 * math.cos(math.radians(-170)), 15.0 * math.sin(math.radians(-170))), number=True)
ok(-math.pi < an["t"] <= math.pi and near(an["t"], math.radians(167.5), 1e-9), "round the back of the corner it takes the short way (the number never goes more than half a turn from the middle)")
A.place(an, 1.0, (0.0, 0.0), (0.0, 0.0), number=True)
ok(near(an["rho"], 2.0) and -math.pi < an["t"] <= math.pi, "the pointer on the corner itself: the smallest arc, nothing breaks")
an["t"] = 0.2
A.place(an, 1.0, (0.0, 0.0), (18.0 * math.cos(math.radians(30)), 18.0 * math.sin(math.radians(30))))
ok(near(an["t"], 0.2) and near(an["rho"], 18.0) and (an["s1"], an["s2"]) == (1, 1), "held by the arc in the same quadrant: the arc moves, the number keeps its place along it")
A.place(an, 1.0, (0.0, 0.0), (20.0 * math.cos(math.radians(100)), 20.0 * math.sin(math.radians(100))))
ok((an["s1"], an["s2"]) != (1, 1) and near(A.value(an), 135.0) and an["t"] == 0.0, "held by the arc, a pointer in the other quadrant takes it (135 degrees) and the number goes back to the middle")
# the number does not change the quadrant of a different angle either (the 2nd quadrant, 135 degrees, held by its number)
A.place(an, 1.0, (0.0, 0.0), (20.0 * math.cos(math.radians(10)), 20.0 * math.sin(math.radians(10))), number=True)
ok(near(A.value(an), 135.0), "(held by its number in the 135 degree quadrant: still 135)")
ok(abs(an["t"]) > math.radians(67.5), "(the pointer is outside that corner, past its end ...)")
ok(len(leads(A.shape(an, 1.0, (0.0, 0.0)))) == 1, "(... so the arc runs on to the number)")

# turning the view a quarter: the corner and the lines turn, the number stays where it was along the arc
at_ = A.new_dim([L1, L2], (0, 0, 30, 30))
A.place(at_, 1.0, (0.0, 0.0), (14.0 * math.cos(math.radians(22.5)), 14.0 * math.sin(math.radians(22.5))))
at_["t"] = 0.75
before = A.shape(at_, 1.0, (0.0, 0.0))
A.turn_annot(at_, +1)
after = A.shape(at_, 1.0, (0.0, 0.0))
ok(near(at_["t"], 0.75) and nearp(after["ref"], (-before["ref"][1], before["ref"][0]), 1e-9), "turning the view: the number turns with the corner and keeps its place along the arc")
ok(len(leads(after)) == 1 and nearp(leads(after)[0][0], (-leads(before)[0][0][1], leads(before)[0][0][0]), 1e-9), "and so does the arc that runs on")

# ---------------------------------------------------------------------------------------------------------------------------- the drawing: file, undo
d = M.Drawing()
d.set_sheet("iso_a3", True, False)
mid = d.add_model("Wedge", "part", DATA, src="n1")
v = d.add_view(mid, "Top", (110, 150), scale=1.5)
vid = v["id"]
pr = d.projection(v)
e1 = A.pick(pr, (30.0, 0.0), 0.4, edges=True, points=False)
e2 = A.pick(pr, (30.0, 30.0), 0.4, edges=True, points=False)
ok(e1 and e2 and e1["k"] == "line" and e2["k"] == "line", "(the wedge has its two edges to take an angle from)")
dang = d.add_dim(vid, [e1, e2], "angle")
dlin = d.add_dim(vid, [pt(0.0, 0.0), pt(60.0, 0.0)], "linear", "h")
O, S_ = v["origin"], v["scale"]
d.place_annot(dang["id"], (O[0] + 16.0 * math.cos(math.radians(22.5)), O[1] + 16.0 * math.sin(math.radians(22.5))))
d.place_annot(dlin["id"], (O[0] + S_ * 30.0, O[1] - 9.0))
ok(near(A.value(dang), 45.0) and dang["rho"] > 15.9, f"the angle is placed ({A.value(dang):.1f}, radius {dang['rho']:.1f})")
d.place_annot(dang["id"], (O[0] + 18.0 * math.cos(math.radians(-30)), O[1] + 18.0 * math.sin(math.radians(-30))), number=True)
ok(dang["t"] < -math.radians(22.5) - 0.1 and near(A.value(dang), 45.0), f"Drawing.place_annot(number=True) slides the number of the angle ({dang['t']:.2f})")
d.place_annot(dlin["id"], (O[0] + S_ * 60.0 + 25.0, O[1] - 9.0))
ok(near(dlin["t"], 25.0 + S_ * 30.0, 1e-6), f"and the pointer far to the right moves the number of the linear one along its line ({dlin['t']:.1f})")
td, tl = dang["t"], dlin["t"]
snap = d.snapshot()
d.place_annot(dang["id"], (O[0] + 18.0 * math.cos(math.radians(80)), O[1] + 18.0 * math.sin(math.radians(80))), number=True)
d.restore(snap)
ok(next(x for x in d.dims if x["id"] == dang["id"])["t"] == td and next(x for x in d.dims if x["id"] == dlin["id"])["t"] == tl, "undo (snapshot) brings the places of the numbers back")
d2 = M.Drawing.from_json(d.to_json())
ok(next(x for x in d2.dims if x["id"] == dang["id"])["t"] == td and next(x for x in d2.dims if x["id"] == dlin["id"])["t"] == tl, "the file keeps them")
js = json.loads(d.to_json())
for x in js["dims"]:
    if x["type"] == "angle":
        x.pop("t", None)
d3 = M.Drawing.from_json(json.dumps(js))
a3 = next(x for x in d3.dims if x["type"] == "angle")
ok(A.shape(a3, S_, O)["kinds"].count("lead") == 0 and a3.get("t", 0.0) == 0.0, "a file from before: the number of an angle is in the middle")

# ---------------------------------------------------------------------------------------------------------------------------- the screen and the PDF
W, H = d.sheet_dims()
PXMM = 4.0


def render(drawing, selected=(), px=PXMM, sel_annot=None):
    r = R.Renderer(drawing)
    img = QImage(int(W * px), int(H * px), QImage.Format.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(px, px)
    r.paint(p, min_px=None, selected=selected, sel_annot=sel_annot)
    p.end()
    return img, r


def dark_near(img, x, y, px=PXMM):
    """Is there a dark pixel next to the sheet point (x, y up, mm)?"""
    cx, cy = int(round(x * px)), int(round((H - y) * px))
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if 0 <= cx + dx < img.width() and 0 <= cy + dy < img.height():
                c = img.pixelColor(cx + dx, cy + dy)
                if c.red() < 140 and c.green() < 140 and c.blue() < 140:
                    return True
    return False


def samples(seg, n=7):
    a, b = np.array(seg[0]), np.array(seg[-1])
    if len(seg) > 2:
        idx = [int(round(i * (len(seg) - 1) / (n + 1))) for i in range(1, n + 1)]
        return [tuple(seg[i]) for i in idx]
    return [tuple(a + (b - a) * (i / (n + 1))) for i in range(1, n + 1)]


img, rend = render(d)
sa_ = rend.dim_shape(next(x for x in d.dims if x["id"] == dang["id"]))
sl_ = rend.dim_shape(next(x for x in d.dims if x["id"] == dlin["id"]))
la_, ll_ = leads(sa_), leads(sl_)
ok(len(la_) == 1 and len(ll_) == 1, "(the renderer's shapes have the lines that run on)")
ok(all(dark_near(img, x, y) for x, y in samples(la_[0])), "the arc that runs on is painted")
ok(all(dark_near(img, x, y) for x, y in samples(ll_[0])), "the dimension line that runs on is painted")
base = M.Drawing.from_json(d.to_json())
for x in base.dims:
    x["t"] = 0.0
img0, _ = render(base)
ok(not any(dark_near(img0, x, y) for x, y in samples(ll_[0])), "(with the numbers in the middle those places are empty)")
ok(rend.hit_annot(*samples(ll_[0])[3], 0.5) == dlin["id"] and rend.hit_annot(*samples(la_[0])[3], 0.5) == dang["id"], "a click on either selects its dimension")
ok(rend.hit_annot(*samples(ll_[0])[3], 0.5) != dang["id"], "(not the other one)")
sel_img, _ = render(d, sel_annot=dlin["id"])
best = max((sel_img.pixelColor(int(round(x * PXMM)) + dx, int(round((H - y) * PXMM)) + dy) for x, y in samples(ll_[0]) for dx in (-1, 0, 1) for dy in (-1, 0, 1)), key=lambda q: q.blue() - q.red())
ok(best.blue() > best.red() + 60, "a selected dimension has it blue too")

import dr_pdf
pdf0 = os.path.join(tmp, "lead.pdf")
dr_pdf.export_pdf(d, pdf0)
import fitz
page = fitz.open(pdf0)[0]
txt = page.get_text()
ok("45" in txt and "60" in txt, f"the PDF has the numbers as text ({txt.split()[:4]})")
dpi = 150
pix = page.get_pixmap(dpi=dpi)
k = dpi / 25.4


def pdark(x, y):
    cx, cy = int(round(x * k)), int(round((H - y) * k))
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if 0 <= cx + dx < pix.width and 0 <= cy + dy < pix.height:
                r_, g_, b_ = pix.pixel(cx + dx, cy + dy)[:3]
                if r_ < 140 and g_ < 140 and b_ < 140:
                    return True
    return False


ok(all(pdark(x, y) for x, y in samples(la_[0])) and all(pdark(x, y) for x, y in samples(ll_[0])), "and both lines are in the PDF")

# ---------------------------------------------------------------------------------------------------------------------------- the window: dragging
t = T.DrawingTab()
t.resize(1300, 820)
t.show()
settle()
t.d.set_sheet("iso_a3", True, False)
cv = t.canvas
mid = t.d.add_model("Wedge", "part", DATA, src="n1")
v = t.d.add_view(mid, "Top", (110, 150), scale=1.5)
pr = t.d.projection(v)
a_ = t.d.add_dim(v["id"], [A.pick(pr, (30.0, 0.0), 0.4, edges=True, points=False), A.pick(pr, (30.0, 30.0), 0.4, edges=True, points=False)], "angle")
l_ = t.d.add_dim(v["id"], [pt(0.0, 0.0), pt(60.0, 0.0)], "linear", "h")
O, S_ = v["origin"], v["scale"]
t.d.place_annot(a_["id"], (O[0] + 22.0 * math.cos(math.radians(22.5)), O[1] + 22.0 * math.sin(math.radians(22.5))))
t.d.place_annot(l_["id"], (O[0] + S_ * 30.0, O[1] - 12.0))
t.commit("dim")
cv.fit()
settle()
at = lambda x, y: cv.to_screen(x, y).toPoint()
dim = lambda i: next(x for x in t.d.dims if x["id"] == i)


def drag(path):
    """Press at path[0], move through the rest, release at the last (sheet mm)."""
    QTest.mouseMove(cv, at(*path[0]))
    QTest.mousePress(cv, Qt.MouseButton.LeftButton, pos=at(*path[0]))
    for p in path[1:]:
        QTest.mouseMove(cv, at(*p))
    QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, pos=at(*path[-1]))
    settle()


cv.set_selected_annot(None)
sh0 = cv.r.dim_shape(dim(a_["id"]))
num0 = sh0["at"]
ok(cv._on_number(dim(a_["id"]), *num0), "the number of the angle is under the pointer where it is drawn")
rho0 = dim(a_["id"])["rho"]
q0 = (dim(a_["id"])["s1"], dim(a_["id"])["s2"])
n0 = len(t.undo_stack)
ref0 = sh0["ref"]
corner = sh0["corner"]
target = (corner[0] + 30.0 * math.cos(math.radians(-35)), corner[1] + 30.0 * math.sin(math.radians(-35)))      # below the lower line of the corner
mids = [(num0[0] + (target[0] - num0[0]) * f, num0[1] + (target[1] - num0[1]) * f) for f in (0.25, 0.5, 0.75, 1.0)]
drag([num0] + mids)
da_ = dim(a_["id"])
gx, gy = ref0[0] - num0[0], ref0[1] - num0[1]
exp_rho = math.hypot(target[0] + gx - corner[0], target[1] + gy - corner[1])
ok((da_["s1"], da_["s2"]) == q0 and near(A.value(da_), 45.0), "dragged by its number past the lower line: still the 45 degree corner")
ok(da_["t"] < -math.radians(22.5) and abs(da_["rho"] - exp_rho) < 1.0, f"the number slid round the corner, past the line (t {math.degrees(da_['t']):.0f} degrees) and the arc follows its distance ({da_['rho']:.1f} of {exp_rho:.1f})")
ok(len(t.undo_stack) == n0 + 1, "one undo step")
ok(len(leads(cv.r.dim_shape(da_))) == 1, "and the arc runs on to it")
t.do_undo()
settle()
ok(near(dim(a_["id"])["t"], 0.0) and near(dim(a_["id"])["rho"], rho0, 1e-9), "undo puts the number and the arc back")
t.do_redo()
settle()
ok(dim(a_["id"])["t"] < -math.radians(22.5), "redo slides it again")

# grabbed by the arc: another quadrant is taken and the number goes back to the middle
t.d.place_annot(a_["id"], (corner[0] + 22.0 * math.cos(math.radians(22.5)), corner[1] + 22.0 * math.sin(math.radians(22.5))))
dim(a_["id"])["t"] = 0.3
t.commit("dim")
sh1 = cv.r.dim_shape(dim(a_["id"]))
rho1 = dim(a_["id"])["rho"]
grab = (corner[0] + rho1 * math.cos(math.radians(5)), corner[1] + rho1 * math.sin(math.radians(5)))             # a point on the arc, not on the number
ok(not cv._on_number(dim(a_["id"]), *grab) and cv.r.hit_annot(grab[0], grab[1], 0.6) == a_["id"], "(a point of the arc away from the number: it is the arc that is held)")
n1 = len(t.undo_stack)
tgt = (corner[0] + 24.0 * math.cos(math.radians(100)), corner[1] + 24.0 * math.sin(math.radians(100)))
drag([grab] + [(grab[0] + (tgt[0] - grab[0]) * f, grab[1] + (tgt[1] - grab[1]) * f) for f in (0.3, 0.6, 1.0)])
d_ = dim(a_["id"])
ok(near(A.value(d_), 135.0, 1e-6) and d_["t"] == 0.0 and len(t.undo_stack) == n1 + 1, f"dragged by the arc into the other quadrant: 135 degrees, number in the middle, one undo step ({A.value(d_):.1f})")
t.do_undo()
settle()
ok(near(A.value(dim(a_["id"])), 45.0) and near(dim(a_["id"])["t"], 0.3), "undo: 45 again, the number where it was")

# the linear dimension: dragged by its number to the right of the line
ls = cv.r.dim_shape(dim(l_["id"]))
lnum = ls["at"]
n2 = len(t.undo_stack)
dim_dist = dim(l_["id"])["dist"]
drag([lnum, (lnum[0] + 15, lnum[1]), (lnum[0] + 30, lnum[1]), (lnum[0] + 60, lnum[1])])
dl = dim(l_["id"])
sl2 = cv.r.dim_shape(dl)
ok(len(leads(sl2)) == 1 and len(t.undo_stack) == n2 + 1, f"the linear number dragged past the end: the line runs on to it, one undo step (t {dl['t']:.1f})")
lead_mid = tuple((np.array(leads(sl2)[0][0]) + np.array(leads(sl2)[0][1])) / 2)
ok(cv.r.hit_annot(lead_mid[0], lead_mid[1], 0.5) == l_["id"], "a click on the line that runs on selects the dimension")
cv.set_selected_annot(None)
settle()
cv.set_selected_annot(l_["id"])
settle()
im = cv.grab().toImage()
px_ = cv.to_screen(*lead_mid)
c = im.pixelColor(int(round(px_.x())), int(round(px_.y())))
ok(max(c.red(), c.green(), c.blue()) < 235 or any(im.pixelColor(int(round(px_.x())) + dx, int(round(px_.y())) + dy).blue() > 150 for dx in (-1, 0, 1) for dy in (-1, 0, 1)), "it is drawn in the window")

print()
print("FAILED: " + str(len(FAILS)) if FAILS else "ALL OK")
sys.exit(1 if FAILS else 0)
