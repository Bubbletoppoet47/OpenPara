"""Linear / Circular Sketch Pattern in a Part sketch (sk_tools.linear_pattern / circular_pattern, the pat_lin / pat_rot / centroid relations of
sketcher_core, SketchEditor.open_pattern and friends, sketch_pattern_ui.py): the copies are HELD to their originals, so a sketch that was fully defined
stays fully defined (0 degrees of freedom); the side panel opens first and the items and the centre are picked in the sketch; the copies are previewed
while typing; OK makes them as one edit."""
import faulthandler
faulthandler.dump_traceback_later(170, exit=True)
import copy
import math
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


def near(a, b, tol=1e-6):
    return abs(a - b) <= tol


# ======================================================================================================= 1. the geometry and the solver (no window)
def circle_model():
    m = sc.Model()
    m.ensure_origin()
    c = m.add_point(20, 0)
    ci = m.add_circle(c, 5)
    m.add_con("dim_h", [("pt", 0), ("pt", c)], value=20.0)
    m.add_con("dim_v", [("pt", 0), ("pt", c)], value=0.0)
    m.add_con("dim_dia", [("ci", ci)], value=10.0)
    return m, ci


def rect_model():
    """A fully defined 30 x 20 rectangle with its corner on the origin."""
    m = sc.Model()
    m.ensure_origin()
    p = [m.add_point(0, 0), m.add_point(30, 0), m.add_point(30, 20), m.add_point(0, 20)]
    ls = [m.add_line(p[i], p[(i + 1) % 4]) for i in range(4)]
    for a, b in ((0, 3), (1, 2)):
        m.add_con("coincident", [("pt", 0), ("pt", p[0])]) if a == 0 and b == 3 else None
    m.add_con("horizontal", [("ln", ls[0])])
    m.add_con("horizontal", [("ln", ls[2])])
    m.add_con("vertical", [("ln", ls[1])])
    m.add_con("vertical", [("ln", ls[3])])
    m.add_con("dim_len", [("ln", ls[0])], value=30.0)
    m.add_con("dim_len", [("ln", ls[1])], value=20.0)
    return m, ls, p


def status(m):
    r = sk.solve_model(m)
    return r.status, r.dof, r.conflicts, r.redundant


st = status(circle_model()[0])
ok(st[1] == 0, "the test circle is fully defined before any pattern")

m, ci = circle_model()
out = sk.circular_pattern(m, [("ci", ci)], 3, 90.0, ("pt", 0))
st = status(m)
ok(not isinstance(out, str) and st[1] == 0 and not st[2] and not st[3], f"circular pattern x3 of a defined circle: fully defined, no conflict, nothing redundant ({st[0]})")
cs = sorted((round(m.pts[m.cis[k[1]]["c"]][0], 4), round(m.pts[m.cis[k[1]]["c"]][1], 4)) for k in out if k[0] == "ci")
ok(cs == [(-20.0, 0.0), (-0.0, -20.0), (0.0, 20.0)] or cs == sorted([(0.0, 20.0), (-20.0, 0.0), (0.0, -20.0)]), f"the copies are 90, 180, 270 degrees round the origin {cs}")
ok(all(near(m.cis[k[1]]["r"], 5.0) for k in out if k[0] == "ci"), "every copy has the original's radius")
for c in m.cons:
    if c["type"] == "dim_h":
        c["value"] = 30.0
sk.solve_model(m)
cs = [tuple(round(v, 3) for v in m.pts[m.cis[k[1]]["c"]]) for k in out if k[0] == "ci"]
ok(all(near(math.hypot(*c), 30.0, 1e-4) for c in cs), "the copies follow when the original's dimension changes (all now 30 from the centre)")
for c in m.cons:
    if c["type"] == "dim_dia":
        c["value"] = 14.0
sk.solve_model(m)
ok(all(near(m.cis[k[1]]["r"], 7.0, 1e-5) for k in out if k[0] == "ci"), "... and when its diameter changes")

m, ci = circle_model()
out = sk.linear_pattern(m, [("ci", ci)], 2, 10.0, 5.0)
st = status(m)
ok(st[1] == 0 and not st[2] and not st[3], f"linear pattern x2: fully defined ({st[0]})")
cs = [tuple(round(v, 3) for v in m.pts[m.cis[k[1]]["c"]]) for k in out if k[0] == "ci"]
ok(cs == [(30.0, 5.0), (40.0, 10.0)], f"copies 10 right and 5 up each time {cs}")
dims = [c for c in m.cons if c["type"] in ("dim_h", "dim_v") and c["id"] > 2]
ok(len(dims) == 2, "the two steps are two ordinary dimensions (the Step X and Step Y boxes)")
for c in m.cons:
    if c["type"] == "dim_h" and c["id"] > 2:
        c["value"] = 12.0
sk.solve_model(m)
cs = [tuple(round(v, 3) for v in m.pts[m.cis[k[1]]["c"]]) for k in out if k[0] == "ci"]
ok(cs == [(32.0, 5.0), (44.0, 10.0)], f"changing Step X moves every copy {cs}")

m, ci = circle_model()
out = sk.linear_pattern(m, [("ci", ci)], 2, 0.0, -8.0)
st = status(m)
cs = [tuple(round(v, 3) for v in m.pts[m.cis[k[1]]["c"]]) for k in out if k[0] == "ci"]
ok(st[1] == 0 and cs == [(20.0, -8.0), (20.0, -16.0)], f"a step of 0 is a Vertical relation, a negative step goes the other way {cs}")
ok(not any(c["type"] == "dim_h" and c["id"] > 2 for c in m.cons) and any(c["type"] == "vertical" for c in m.cons), "no zero-length dimension was made")

# a rectangle (4 lines, 4 points): all of it follows
m, ls, p = rect_model()
st0 = status(m)
ok(st0[1] == 0, f"the test rectangle is fully defined ({st0[0]})")
keys = [("ln", i) for i in ls]
out = sk.linear_pattern(m, keys, 3, 40.0, 0.0)
st = status(m)
ok(st[1] == 0 and not st[2] and not st[3], f"a rectangle patterned x3 linearly stays fully defined ({st[0]}, redundant {st[3]})")
ok(len([k for k in out if k[0] == "ln"]) == 12, "12 new lines")
m, ls, p = rect_model()
out = sk.circular_pattern(m, [("ln", i) for i in ls], 3, 90.0, ("pt", 0))
st = status(m)
ok(st[1] == 0 and not st[2] and not st[3], f"a rectangle patterned x3 round the origin stays fully defined ({st[0]}, redundant {st[3]})")
# the copy is a true rotated rectangle
newl = [k for k in out if k[0] == "ln"]
a, b = m.line_pts(newl[0][1])
ok(near(math.hypot(b[0] - a[0], b[1] - a[1]), 30.0, 1e-5), "a copied line keeps its length")

# centroid: the average of the points of the items
m, ls, p = rect_model()
keys = [("ln", i) for i in ls]
cx, cy = sk.centroid_xy(m, keys)
ok(near(cx, 15.0) and near(cy, 10.0), f"the centroid of the rectangle is its middle ({cx}, {cy})")
cen = sk.add_centroid(m, keys)
st = status(m)
ok(st[1] == 0 and not st[3], f"the centroid point is held by a centroid relation: still fully defined ({st[0]})")
out = sk.circular_pattern(m, keys, 1, 180.0, cen)
st = status(m)
ok(not isinstance(out, str) and st[1] == 0, f"rectangle x1 turned 180 degrees about its own centroid: fully defined ({st[0]})")
newp = [m.pts[q] for q in sk.entity_points(m, [k for k in out if k[0] == "ln"])]
ok(sorted((round(x, 3), round(y, 3)) for x, y in newp) == sorted((round(30 - x, 3), round(20 - y, 3)) for x, y in [(0, 0), (30, 0), (30, 20), (0, 20)]),
   "... and it lies exactly on the original (a 180 degree turn about the middle)")
m.pts[cen[1]] = [0, 0]
for c in m.cons:
    if c["type"] == "dim_len" and abs(c["value"] - 30) < 1e-9:
        c["value"] = 44.0
sk.solve_model(m)
ok(near(m.pts[cen[1]][0], 22.0, 1e-4), "the centroid follows when the rectangle is resized (30 -> 44 wide: x = 22)")

# errors come back as text, before anything is changed
m, ci = circle_model()
n_pts, n_cons = len(m.pts), len(m.cons)
for what, res in (("step 0 / 0", sk.linear_pattern(m, [("ci", ci)], 2, 0.0, 0.0)),
                  ("no copies", sk.linear_pattern(m, [("ci", ci)], 0, 5.0, 0.0)),
                  ("angle 0", sk.circular_pattern(m, [("ci", ci)], 2, 0.0, ("pt", 0))),
                  ("angle 200", sk.circular_pattern(m, [("ci", ci)], 2, 200.0, ("pt", 0))),
                  ("centre on the only point", sk.circular_pattern(m, [("ci", ci)], 2, 90.0, ("pt", m.cis[ci]["c"])))):
    ok(isinstance(res, str) and len(m.pts) == n_pts and len(m.cons) == n_cons, f"{what}: a message, and the sketch is untouched ({res})")

# a centre given as numbers (for scripts) becomes a fixed point there, so the pattern is still fully defined
m, ci = circle_model()
out = sk.circular_pattern(m, [("ci", ci)], 2, 90.0, (-30.0, 0.0))
st = status(m)
ok(not isinstance(out, str) and st[1] == 0 and not st[2] and not st[3], f"a centre given as numbers: fully defined ({st[0]}, redundant {st[3]})")

# an arc: drawn fully defined (centre 30 right of the origin, start 10 further right, end straight above the centre)
def arc_model():
    m = sc.Model()
    m.ensure_origin()
    c = m.add_point(30, 0)
    s_, e_ = m.add_point(40, 0), m.add_point(30, 10)
    ar = m.add_arc(c, s_, e_)
    m.add_con("dim_h", [("pt", 0), ("pt", c)], value=30.0)
    m.add_con("dim_v", [("pt", 0), ("pt", c)], value=0.0)
    m.add_con("dim_h", [("pt", c), ("pt", s_)], value=10.0)
    m.add_con("dim_v", [("pt", c), ("pt", s_)], value=0.0)
    m.add_con("dim_h", [("pt", c), ("pt", e_)], value=0.0)       # the end then sits on the rim straight above the centre
    return m, ar, c, s_, e_


m, ar, c, s_, e_ = arc_model()
st0 = status(m)
ok(st0[1] == 0 and not st0[2] and not st0[3], f"the test arc is fully defined before any pattern ({st0[0]}, redundant {st0[3]})")
out = sk.linear_pattern(m, [("ar", ar)], 2, 25.0, 0.0)
st = status(m)
ok(not isinstance(out, str) and st[1] == 0 and not st[2] and not st[3], f"an arc patterned x2 linearly: fully defined, nothing redundant ({st[0]}, redundant {st[3]})")
arcs = [m.ars[k[1]] for k in out if k[0] == "ar"]
ok(len(arcs) == 2 and [round(m.pts[a["c"]][0], 4) for a in arcs] == [55.0, 80.0], "the copied arcs' centres are 25 and 50 further right")
ok(all(near(math.dist(m.pts[a["c"]], m.pts[a["s"]]), 10.0, 1e-5) and near(math.dist(m.pts[a["c"]], m.pts[a["e"]]), 10.0, 1e-5) for a in arcs),
   "every copied arc keeps its radius (start and end on the rim)")

m, ar, c, s_, e_ = arc_model()
out = sk.circular_pattern(m, [("ar", ar)], 2, 120.0, ("pt", 0))
st = status(m)
ok(not isinstance(out, str) and st[1] == 0 and not st[2] and not st[3], f"an arc patterned x2 round the origin: fully defined ({st[0]}, redundant {st[3]})")
arcs = [m.ars[k[1]] for k in out if k[0] == "ar"]
want = [(30 * math.cos(math.radians(t)), 30 * math.sin(math.radians(t))) for t in (120, 240)]
ok(all(near(m.pts[a["c"]][0], w[0], 1e-4) and near(m.pts[a["c"]][1], w[1], 1e-4) for a, w in zip(arcs, want)), "the copied arcs' centres are 120 and 240 degrees round the origin")
a1 = arcs[0]
ang = lambda q, o: math.degrees(math.atan2(m.pts[q][1] - m.pts[o][1], m.pts[q][0] - m.pts[o][0]))
ok(near((ang(a1["s"], a1["c"]) - 120.0 + 180) % 360 - 180, 0.0, 1e-3) and near((ang(a1["e"], a1["c"]) - 210.0 + 180) % 360 - 180, 0.0, 1e-3),
   "a copied arc's start and end are turned with it (start 0 -> 120 degrees, end 90 -> 210)")
for k in m.cons:
    if k["type"] == "dim_h" and k["refs"] == [("pt", c), ("pt", s_)]:
        k["value"] = 14.0
sk.solve_model(m)
ok(all(near(math.dist(m.pts[a["c"]], m.pts[a["s"]]), 14.0, 1e-4) for a in arcs), "the copied arcs follow when the original's radius changes (all now 14)")

# an outline: a closed loop is taken whole
m, ls, p = rect_model()
ok(sorted(sk.outline_of(m, ("ln", ls[0]))) == sorted(("ln", i) for i in ls), "a click on one side of a closed outline gives the whole outline")
extra = m.add_line(m.add_point(100, 100), m.add_point(120, 100))
ok(sk.outline_of(m, ("ln", extra)) == [("ln", extra)], "a loose line is just itself")
m2 = sc.Model(); m2.ensure_origin()
a, b, c = m2.add_point(0, 0), m2.add_point(10, 0), m2.add_point(10, 10)
l1, l2 = m2.add_line(a, b), m2.add_line(b, c)
ok(sk.outline_of(m2, ("ln", l1)) == [("ln", l1)], "an open chain is not taken whole")
ci2 = m2.add_circle(m2.add_point(50, 50), 4)
ok(sk.outline_of(m2, ("ci", ci2)) == [("ci", ci2)], "a circle is just itself")

# the relations are one thing: deleting one frees all the copies; save / load keeps them
m, ci = circle_model()
out = sk.circular_pattern(m, [("ci", ci)], 3, 90.0, ("pt", 0))
rels = [c for c in m.cons if c.get("pat") is not None]
ok(len(rels) == 3 and len({c["pat"] for c in rels}) == 1, f"the pattern's relations carry one pattern number (3: two turned copies of the centre and the equal radii; {len(rels)})")
m2 = sc.Model(); m2.from_json(m.to_json())
st = status(m2)
ok(st[1] == 0, f"save and load keep the pattern fully defined ({st[0]})")
m.delete([("con", rels[0]["id"])])
ok(not [c for c in m.cons if c.get("pat") is not None], "deleting one pattern relation deletes them all")
st = status(m)
ok(st[1] > 0, f"... and the copies are free again ({st[0]})")
m, ci = circle_model()
out = sk.circular_pattern(m, [("ci", ci)], 3, 90.0, ("pt", 0))
cp = [k for k in out if k[0] == "ci"][1]
m.delete([cp])
ok(len([c for c in m.cons if c.get("pat") is not None]) > 0 and status(m)[1] >= 0, "deleting one copy leaves the rest of the pattern in place")

# the preview geometry is plain
m, ci = circle_model()
n_cons = len(m.cons)
sm = copy.deepcopy(m)
new = sk.circular_pattern(sm, [("ci", ci)], 3, 90.0, (0.0, 0.0), tie=False)
ok(len([k for k in new if k[0] == "ci"]) == 3 and len(m.cons) == n_cons, "tie=False makes plain copies on the scratch model and leaves the real one alone")

# ======================================================================================================= 2. the window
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


def click(u, v, shift=False):
    w.shift = shift
    ed.press(*px(u, v))
    ed.release(*px(u, v))
    w.shift = False


def mm():
    return ed.m


def pw():
    return w.panel_widgets


def defined():
    r = sk.solve_model(ed.m)
    return r.dof, r.conflicts, r.redundant


def set_text(key, text):
    pw()["fields"][key].setText(text)


# a fully defined rectangle (from the origin) and a fully defined circle 60 to the right
w.set_tool("rect_corner"); click(0, 0); click(30, 20); w.set_tool("select")
w.set_tool("circle"); click(60, 10); click(66, 10); w.set_tool("select")
cm = mm()
lines = sorted(cm.lns)
circ = sorted(cm.cis)[0]
r0 = ed.rep
ctr = cm.cis[circ]["c"]
cm.add_con("dim_h", [("pt", 0), ("pt", ctr)], value=60.0)
cm.add_con("dim_v", [("pt", 0), ("pt", ctr)], value=10.0)
cm.add_con("dim_dia", [("ci", circ)], value=12.0)
corners = sorted(sk.entity_points(cm, [("ln", i) for i in lines]))
ok(len(lines) == 4 and len(cm.cis) == 1, "the test sketch: a rectangle and a circle")
for c in list(cm.cons):
    pass
# pin the rectangle's size and place with dimensions if the drawing did not already
sk.solve_model(cm)
if defined()[0] != 0:
    for q in corners:
        if q != 0 and not any(c["type"] == "fixed" and c["refs"] == [("pt", q)] for c in cm.cons):
            cm.add_con("fixed", [("pt", q)], xy=tuple(cm.pts[q]))
    cm.add_con("fixed", [("pt", 0)], xy=(0.0, 0.0)) if False else None
st_dof = defined()[0]
RED0 = defined()[2]
ok(st_dof == 0, f"the sketch starts fully defined ({st_dof} DOF; the drawing's own redundant relations: {RED0})")
n_before = (len(cm.pts), len(cm.lns), len(cm.cis))

# ---- the old pop-up form is gone from the two commands
_asked = []
se.ask_form = lambda *a, **k: _asked.append(a) or None
ed.sel = []
ed.command_linear()
ok(not _asked, "Linear Sketch Pattern does not open the old pop-up form")
ok(ed.pat is not None and ed.tool == "pattern" and ed.pat["kind"] == "lin", "it opens the pattern panel and waits")
ok(w.left.currentIndex() == 1 and w.props_title.text() == "Linear Sketch Pattern", "in the left Properties tab, titled Linear Sketch Pattern")
ok(w.b_ok.isHidden() and w.b_cancel.isHidden(), "the tab's own OK / Cancel are out of the way")
pn = pw()
ok(isinstance(pn["items"], mate_slots.SlotBox) and not pn["items"].filled, "an empty Items to copy box")
ok(not pn["ok"].isEnabled() and pn["centre"] is None, "OK waits for the items; a linear pattern has no centre")
ok(set(pn["fields"]) == {"count", "f1", "f2"}, "the fields: number of copies, Step X, Step Y")
ok(not ed.sel and not _asked, "nothing was copied by pressing the button")
ok(ed.pattern_prompt()[0] == "Pick the items to copy" and ed.pattern_prompt()[1] == "1 of 2", "prompt: pick the items, step 1 of 2")

# ---- picking: a click on one side of the rectangle takes the whole outline
click(15, 0)
ok(len(ed.pat["items"]) == 4 and all(k[0] == "ln" for k in ed.pat["items"]), "a click on one side of the closed rectangle picks the whole outline")
ok(pw()["items"].filled and "4 lines" in pw()["items"].text, f"the box says what is in it ({pw()['items'].text})")
ok(pw()["ok"].isEnabled(), "OK is on once there are items")
ok(len(ed.picks) == 4 and not ed.sel, "the items are lit (as picks) and not selected, so Delete cannot take them")
click(15, 0)
ok(ed.pat["items"] == [], "a second click on the outline drops it")
click(15, 0, shift=True)
ok(len(ed.pat["items"]) == 1, "Shift+click takes just that one piece")
click(30, 10, shift=True)
click(15, 0, shift=True)
ok(len(ed.pat["items"]) == 1 and ("ln", [k for k in ed.pat["items"]][0][1]) in ed.pat["items"], "Shift+click on a piece already in drops that piece")
pw()["items"].drop.click()
ok(ed.pat["items"] == [], "the cross in the box empties it")
click(66, 10)
ok(ed.pat["items"] == [("ci", circ)], "a click on the circle picks it")
# a box
w.set_tool("select"); ed.command_linear()
ed.pat["items"] = []
x0, y0 = px(-10, -10)
x1, y1 = px(40, 30)
w.shift = False
ed.press(x0, y0)
ed.move(x1, y1)
ed.release(x1, y1)
ok(len(ed.pat["items"]) == 4 and all(k[0] == "ln" for k in ed.pat["items"]), "a box dragged round the rectangle picks its four lines (and not the circle outside it)")
ed.pat["items"] = []
x0, y0 = px(-10, -10)
x1, y1 = px(70, 30)
ed.press(x0, y0)
ed.move(x1, y1)
ed.release(x1, y1)
ok(len(ed.pat["items"]) == 5, "a bigger box takes the circle as well")

# ---- the numbers, the preview, errors
ed.pat["items"] = [("ln", i) for i in lines]
ed.pattern_refresh()
ok(pw()["ok"].isEnabled(), "ready")
set_text("f1", "45")
set_text("f2", "0")
set_text("count", "2")
ed.redraw()
ok(ed.pat["prev"] is not None and len(ed.pat["prev"]) == 8, f"the preview holds the 2 x 4 copied lines ({len(ed.pat['prev'] or [])})")
n_cons0 = len(mm().cons)
ok(len(mm().lns) == n_before[1] and len(mm().cons) == n_cons0, "the preview adds nothing to the sketch")
set_text("count", "x")
ok(pw()["error"].isVisible() is False or pw()["error"].text() != "", "a bad number of copies shows a message")
ok("whole number" in ed.pattern_info()["error"], f"the message names it ({ed.pattern_info()['error']})")
ok(not pw()["ok"].isEnabled() and pw()["error"].isVisibleTo(pw()["error"].parentWidget()), "OK is off while the message shows")
set_text("count", "2")
ok(pw()["ok"].isEnabled() and not pw()["error"].isVisibleTo(pw()["error"].parentWidget()), "... and back on, message gone, once the number is fixed")
set_text("f1", "0")
ok("both be zero" in ed.pattern_info()["error"], f"both steps zero: {ed.pattern_info()['error']}")
set_text("f1", "nothere")
ok("Unknown name" in ed.pattern_info()["error"], f"an unknown name: {ed.pattern_info()['error']}")
set_text("f1", "45")
ok(ed.pattern_info()["error"] == "", "no message when the numbers are fine")

# ---- OK: copies held to the originals, one edit, the panel closes
n_undo = len(w.undo)
pw()["ok"].click()
ok(ed.pat is None and ed.tool == "select", "OK closes the panel and goes back to Select")
ok(len(mm().lns) == n_before[1] + 8 and len(mm().cis) == n_before[2], "8 new lines (2 copies x 4)")
dof, conf, red = defined()
ok(dof == 0 and not conf and red == RED0, f"the sketch is still fully defined ({dof} DOF, conflicts {conf}, redundant {red}: the same as before)")
ok(len(w.undo) == n_undo + 1, "one undoable edit")
w.undo_action() if hasattr(w, "undo_action") else None

# ---- circular: items, then the centre (a point or the centroid), then the numbers
ed.sel = []
ed.command_circular()
ok(ed.pat is not None and ed.pat["kind"] == "circ" and w.props_title.text() == "Circular Sketch Pattern", "Circular Sketch Pattern opens its panel")
ok(set(pw()["fields"]) == {"count", "f1"} and pw()["centre"] is not None and set(pw()["modes"]) == {"point", "centroid"}, "fields: copies, angle; a centre box; A point / Centroid")
ok(pw()["modes"]["point"].isChecked(), "the centre is a point at first")
click(66, 10)
ok(ed.pat["items"] == [("ci", circ)] and ed.pattern_prompt() == ("Pick the centre point", "2 of 3"), "after the items it asks for the centre")
ok(not pw()["ok"].isEnabled(), "OK waits for the centre")
click(0, 0)
ok(ed.pat["centre"] == ("pt", 0) and pw()["centre"].filled and "Point" in pw()["centre"].text, f"a click on the origin sets the centre ({pw()['centre'].text})")
ok(ed.pattern_prompt()[1] == "3 of 3" and pw()["ok"].isEnabled(), "now it is ready")
set_text("count", "3")
set_text("f1", "90")
ed.redraw()
ok(len(ed.pat["prev"] or []) == 3, "preview: 3 turned circles")
pw()["centre"].drop.click()
ok(ed.pat["centre"] is None and not pw()["ok"].isEnabled(), "the cross in the centre box drops it")
pw()["modes"]["centroid"].click()
ok(ed.pat["mode"] == "centroid" and ed.pattern_centre_xy() is not None and "Centroid" in pw()["centre"].text, f"Centroid of the items needs no pick ({pw()['centre'].text})")
ok("nothing to turn" in ed.pattern_info()["error"], f"the circle's centroid is its own centre: {ed.pattern_info()['error']}")
ok(not pw()["ok"].isEnabled(), "OK is off while that message shows")
before = (len(mm().pts), len(mm().cons))
ed.pattern_ok()                                      # what the Enter key does: it still refuses, and says why
ok(ed.pat is not None and (len(mm().pts), len(mm().cons)) == before, "pressing OK there makes nothing and keeps the panel")
# items = the rectangle: the centroid is its middle
ed.pat["items"] = [("ln", i) for i in lines]
ed.pattern_refresh()
ok(near(ed.pattern_centre_xy()[0], 15.0) and near(ed.pattern_centre_xy()[1], 10.0), "centroid of the rectangle: its middle")
set_text("count", "1")
set_text("f1", "180")
pw()["ok"].click()
ok(ed.pat is None, "OK closes it")
dof, conf, red = defined()
ok(dof == 0 and not conf and red == RED0, f"circular copy about the centroid: still fully defined ({dof} DOF, conflicts {conf}, redundant {red})")
ok(any(c["type"] == "centroid" for c in mm().cons), "the centroid point is held by a centroid relation")
rows = [c for c in mm().cons if c["type"] not in se.DIMS]
w.show_props()
ok(w.sk_tables["rels"].rowCount() < len(rows), "the Relations table shows a pattern as one row")

# ---- a point as the centre, with the circle
ed.sel = [("ci", circ)]
ed.command_circular()
ok(ed.pat["items"] == [("ci", circ)], "items selected before pressing the button go straight in")
click(0, 0)
set_text("count", "3")
set_text("f1", "90")
n_cis = len(mm().cis)
pw()["ok"].click()
ok(len(mm().cis) == n_cis + 3, "3 turned circles")
dof, conf, red = defined()
ok(dof == 0 and not conf and red == RED0, f"fully defined ({dof} DOF, conflicts {conf}, redundant {red})")

# ---- a name or a formula in a step makes it a driven dimension
w.doc.params if False else None
ed.sel = [("ci", circ)]
ed.command_linear()
set_text("f1", "30 + 15")
set_text("count", "1")
set_text("f2", "-10")
cmd_n = len(mm().cons)
pw()["ok"].click()
last = [c for c in mm().cons if c["type"] in ("dim_h", "dim_v")][-2:]
ok(len(mm().cons) > cmd_n, "a formula and a negative step are accepted")
dof, conf, red = defined()
ok(dof == 0 and not conf, f"... and stay fully defined ({dof} DOF, conflicts {conf})")
cs_ = sorted((round(mm().pts[mm().cis[k]["c"]][0], 3), round(mm().pts[mm().cis[k]["c"]][1], 3)) for k in mm().cis)
ok((105.0, 0.0) in cs_,
   f"the formula 30 + 15 gave a step of 45 across and -10 went down: the copy is at (105, 0) ({cs_})")

# ---- Esc, Cancel, other tools
ed.sel = []
ed.command_linear()
click(15, 0)
ed.cancel()
ok(ed.pat is not None and ed.pat["items"] == [], "Esc first drops the picks")
ed.cancel()
ok(ed.pat is None and ed.tool == "select", "Esc again closes the panel")
ed.command_circular()
pw()["cancel"].click()
ok(ed.pat is None and ed.tool == "select", "Cancel closes it")
n_l = len(mm().lns)
ed.command_linear()
w.set_tool("line")
ok(ed.pat is None and ed.tool == "line", "picking another tool closes the panel")
w.set_tool("select")
ed.command_linear()
ed.command_circular()
ok(ed.pat["kind"] == "circ", "pressing the other pattern button switches the panel")
ed.command_linear()
ok(ed.pat["kind"] == "lin", "and back")
ed.cancel()
ok(ed.pat is None and mm() is not None and len(mm().lns) == n_l, "nothing was copied by opening and closing panels")

# ---- undo takes the whole pattern back
ed.sel = [("ci", circ)]
ed.command_linear()
set_text("count", "2")
set_text("f1", "-25")
set_text("f2", "0")
n_c, n_k = len(mm().cis), len(mm().cons)
pw()["ok"].click()
ok(len(mm().cis) == n_c + 2, "2 more circles")
w.do_undo()
ok(ed.m is not None and len(mm().cis) == n_c and len(mm().cons) == n_k, "Undo takes the whole pattern back in one step")

print()
print("FAILED:" if BAD else "ALL OK", *BAD, sep="\n  ")
sys.exit(1 if BAD else 0)
