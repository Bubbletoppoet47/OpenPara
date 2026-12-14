"""Truss Generator: the profile library (families, shapes, sizes) and the picker in the profile box.

Library: every shape has sizes whose numbers fit its kind; pipe sizes are the ASME ones; every drawn section is ONE piece; the areas of the drawn W shapes, channels, IPE, tees and angles are within
a few per cent of the published ones (the drawings have no root fillets), and the T-slot sections match the published area and second moments of area of 80/20 and metric framing (within 1.5 %, the double-cell sizes 1020, 2040 and 3060 within 3.5 % in area and 6 % about the weak axis).
Truss: the new kinds (channel, I-beam, tee, T-slot) are built, and a member butts against a T-slot's outside rectangle.
Window (offscreen): family buttons, one card per shape, a size list with search, custom sizes, the numbers in boxes, and a profile that is saved and opened again with its family / shape / size."""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "truss"))
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
from PyQt6.QtWidgets import QApplication, QMessageBox

INFO = []
QMessageBox.warning = staticmethod(lambda *a, **k: INFO.append(a[2]))
QMessageBox.information = staticmethod(lambda *a, **k: INFO.append(a[2]))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
app = QApplication([])
import profile_lib as pl
import truss_core as tc
import truss_tab as tt

T = tempfile.mkdtemp()
IN2 = 25.4 ** 2


def ok(cond, what):
    assert cond, what
    print("ok  ", what)


# ------------------------------------------------------------------------------------------------------------------------------------ the library data
ok(pl.FAMILIES == ["Tube & pipe", "Solid", "Structural", "Extrusions"], "four families")
ok(all(pl.shapes_of(f) for f in pl.FAMILIES), "every family has shapes")
ok({s["kind"] for s in pl.SHAPES.values()} == set(tc.PROFILES), f"every kind of the engine has a shape, and every shape a kind ({sorted(tc.PROFILES)})")
for key, sh in pl.SHAPES.items():
    labels = [lb for lb, _p in sh["sizes"]]
    keys = set(tc.PROFILES[sh["kind"]][1])
    ok(len(set(labels)) == len(labels), f"{key}: the size names are all different ({len(labels)} sizes)")
    ok(all(set(p) == keys for _lb, p in sh["sizes"]), f"{key}: every size has exactly the numbers of the {sh['kind']} kind")
    ok(sh["default"] in labels, f"{key}: its default size is in the list ({sh['default']})")
    ok(all(isinstance(v, (int, float)) and v >= 0 for _lb, p in sh["sizes"] for v in p.values()), f"{key}: the numbers are plain, not negative")
    ok(set(pl.LABELS[sh["kind"]]) == keys, f"{key}: every box has a name")
ok(pl.ifmt(0.1875) == "3/16" and pl.ifmt(1.5) == "1 1/2" and pl.ifmt(6) == "6" and pl.ifmt(0.083) == "0.083" and pl.ifmt(0.125) == "1/8", "inch sizes read as people write them (3/16, 1 1/2, 6, 0.083)")

# pipe: ASME B36.10 (OD and wall in inches x 25.4)
pipe = dict(pl.SHAPES["pipe"]["sizes"])
ok(abs(pipe["NPS 2 - Sch 40"]["d"] - 60.325) < 1e-3 and abs(pipe["NPS 2 - Sch 40"]["t"] - 3.912) < 1e-2, "NPS 2 Sch 40: 60.325 mm outside, 3.91 mm wall")
ok(abs(pipe["NPS 4 - Sch 80"]["d"] - 114.3) < 1e-3 and abs(pipe["NPS 4 - Sch 80"]["t"] - 8.56) < 1e-2, "NPS 4 Sch 80: 114.3 mm outside, 8.56 mm wall")
ok(abs(pipe["NPS 1/2 - Sch 40"]["d"] - 21.336) < 1e-3 and len(pipe) == 26, "NPS 1/2 is 21.3 mm; 13 sizes in two schedules")

# the shape of a profile: what it remembers, or what its kind says
ok(pl.shape_of({"kind": "rect_tube", "params": {}}) == "rect_tube" and pl.shape_of({"kind": "tslot"}) == "tslot_m" and pl.shape_of({"kind": "round_tube", "lib": {"shape": "pipe"}}) == "pipe", "a profile without lib has the first shape of its kind; with lib, the one it was picked from")
ok(pl.shape_of({"kind": "angle", "lib": {"shape": "pipe"}}) == "angle", "a lib that does not fit the kind is ignored")
ok(pl.size_of("tslot_m", pl.size_params("tslot_m", "3060 - 30 x 60 mm")) == "3060 - 30 x 60 mm" and pl.size_of("tslot_m", {"w": 21, "h": 20}) is None, "a size is found by its numbers; others are custom")

# ------------------------------------------------------------------------------------------------------------------------------------ the drawn sections
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps


def face(kind, p, filled=False):
    return tc._face({"kind": kind, "params": p}, {}, filled)


def section(kind, p):
    """(area, I about the in-plane axis, I about the out-of-plane axis) of the drawn section, mm and mm4."""
    f = face(kind, p)
    g = GProp_GProps()
    BRepGProp.SurfaceProperties_s(f.wrapped, g)
    m = g.MatrixOfInertia()
    return f.area, m.Value(2, 2), m.Value(3, 3)          # the face lies in YZ: the first is the sum over z squared (local y), the second over y squared (local x)


n_sizes = 0
for key, sh in pl.SHAPES.items():
    for lb, p in sh["sizes"]:
        f = face(sh["kind"], p)
        assert f.area > 0 and len(f.faces()) == 1, f"{key} {lb}: not one piece ({len(f.faces())})"
        n_sizes += 1
ok(n_sizes == sum(len(s["sizes"]) for s in pl.SHAPES.values()) and n_sizes > 300, f"all {n_sizes} sizes draw as ONE face")


def err(a, b):
    return 100.0 * (a - b) / b


worst = {}
for n, d, b, tw, tf, A in pl.W_SHAPES:
    worst.setdefault("W", []).append(err(face("ibeam", pl.size_params("ibeam", n)).area / IN2, A))
for n, d, b, tw, tf, A in pl.C_SHAPES:
    worst.setdefault("C", []).append(err(face("channel", pl.size_params("channel", n)).area / IN2, A))
for n, h, b, tw, tf, A in pl.IPE:
    worst.setdefault("IPE", []).append(err(face("ibeam", pl.size_params("ibeam", n)).area / 100, A))
for (n, d, b, tw, tf, A), (lb, p) in zip(pl.W_SHAPES, pl.SHAPES["tee"]["sizes"]):
    worst.setdefault("WT", []).append(err(face("tee", p).area / IN2, A / 2))
ANGLE = {"L2x2x1/8": 0.48, "L2x2x3/16": 0.72, "L2x2x1/4": 0.94, "L2 1/2x2 1/2x1/4": 1.19, "L3x3x1/4": 1.44, "L3x3x3/8": 2.11, "L4x4x1/4": 1.9, "L4x4x3/8": 2.9, "L4x4x1/2": 3.8,
         "L3x2x1/4": 1.19, "L4x3x1/4": 1.69, "L5x3x1/4": 1.94}
for lb, A in ANGLE.items():
    worst.setdefault("L", []).append(err(face("angle", pl.size_params("angle", lb)).area / IN2, A))
LIMIT = {"W": 3.0, "C": 3.0, "IPE": 5.5, "WT": 3.0, "L": 2.5}
for k, v in worst.items():
    ok(max(abs(x) for x in v) <= LIMIT[k], f"{k}: the drawn area is within {LIMIT[k]} % of the published ({len(v)} sizes, worst {max(v, key=abs):+.1f} %)")
ok(all(abs(x) < 6 for x in worst["IPE"]) and all(x < 0.1 for x in worst["W"] + worst["C"] + worst["IPE"]), "rolled shapes are drawn without root fillets, so the area is never above the published one")

# T-slot: the published area and second moments of area (mm, mm4) of the 80/20 pages (A, I about the strong axis, I about the weak one).  1010 is the 1010-S page, whose dimensioned drawing the
# section is drawn from; 3030 the 30-3030 page.  The single sizes, 1530 and 4080 match within 1.5 %; the three double sizes with a chamber (1020, 2040, 3060) within 3.5 % in area and 6 % about the weak axis.
TSLOT = {"2020": (159.1, 6826, 6826), "2040": (275.0, 45357, 12133), "3030": (314.4, 27221, 27221), "3060": (582.66, 196933, 54332), "4040": (874.2, 137870, 137870), "4080": (1533.2, 976617, 252917),
         "4545": (758.7, 139604, 139604), "1010": (281.9, 19272, 19272), "1020": (507.7, 128114, 34670), "1515": (743.2, 105800, 105800), "1530": (1340.0, 750950, 200780)}
LOOSE = {"1020", "2040", "3060"}
sizes = dict(pl.SHAPES["tslot_m"]["sizes"] + pl.SHAPES["tslot_i"]["sizes"])
for nm, (A, Is, Iw) in TSLOT.items():
    lb = next(x for x in sizes if x.startswith(nm + " "))
    a, i1, i2 = section("tslot", sizes[lb])
    e = (err(a, A), err(i1, Is), err(i2, Iw))
    lim = (3.5, 1.5, 6.0) if nm in LOOSE else (1.5, 1.5, 1.5)
    ok(all(abs(x) <= m for x, m in zip(e, lim)), f"{lb}: area {e[0]:+.2f} %, I strong {e[1]:+.2f} %, I weak {e[2]:+.2f} % of the published values")
for lb in ("2040 - 20 x 40 mm", "3060 - 30 x 60 mm", "4080 - 40 x 80 mm", "1020 - 1 x 2 in", "1530 - 1 1/2 x 3 in"):    # the chamber between the cells leaves the webs whole: one face, and a bore in each cell
    ok(len(face("tslot", sizes[lb]).faces()) == 1, f"{lb}: one piece")

# the walls: the webs run at 45 degrees with one thickness, nothing is thinner than 0.8 of it, and every section is symmetric (its middle is the middle of the cell)
import math


def seg_dist(p, a, b):
    ax, ay, bx, by = b[0] - a[0], b[1] - a[1], p[0] - a[0], p[1] - a[1]
    t = max(0.0, min(1.0, (ax * bx + ay * by) / max(ax * ax + ay * ay, 1e-12)))
    return math.hypot(p[0] - a[0] - t * ax, p[1] - a[1] - t * ay)


for nm in TSLOT:
    lb = next(x for x in sizes if x.startswith(nm + " "))
    p_ = sizes[lb]
    ops_ = pl.ops("tslot", p_)
    outer = ops_[0][2]
    ring = list(zip(outer, outer[1:] + outer[:1]))
    thin = 1e9
    for o in ops_[1:]:                                                          # the chamber and the corner cavity against the outline: the wall between them
        pts = o[2] if o[1] == "poly" else None
        if pts is None:
            continue
        for q in pts:
            thin = min(thin, min(seg_dist(q, a, b) for a, b in ring))
        hole = list(zip(pts, pts[1:] + pts[:1]))
        for q in outer:
            thin = min(thin, min(seg_dist(q, a, b) for a, b in hole))
    if thin < 1e8:
        ok(thin >= 0.8 * p_["web"], f"{lb}: the chamber keeps {thin:.2f} mm of wall to the pockets (web {p_['web']:.2f})")
    f_ = face("tslot", p_)
    c = f_.center()
    ok(abs(c.Y) < 2e-3 and abs(c.Z) < 2e-3, f"{lb}: the middle of the section is the middle of the cell ({c.Y:.4f}, {c.Z:.4f})")
# the T-slot has the same numbers whatever its size: 3030 is a plain 30 mm cell with the drawing's numbers
p30 = sizes["3030 - 30 x 30 mm"]
ok(abs(p30["slot"] - 8.2) < 1e-9 and abs(p30["pocket"] - 16.5) < 1e-9 and abs(p30["bore"] - 6.8) < 1e-9, "3030: the slot, pocket and bore of its drawing")
p10 = sizes["1010 - 1 x 1 in"]
ok(abs(p10["slot"] - 6.35) < 1e-9 and abs(p10["pocket"] - 14.83) < 1e-9 and abs(p10["lip"] - 2.21) < 1e-9 and abs(p10["bore"] - 5.21) < 1e-9, "1010: the slot, pocket, lip and centre bore (5.21 mm) of its drawing")
# the pocket walls are the faces of the webs: the web is the width between two parallel lines at 45 degrees (the pocket wall of the next face is perpendicular to it)
ops10 = pl.ops("tslot", p10)
ptsq = ops10[0][2]
ok(all(abs(x) <= 12.7 + 1e-6 and abs(y) <= 12.7 + 1e-6 for x, y in ptsq) and max(x for x, _ in ptsq) > 12.69, "1010: the outline stays inside the 25.4 square and reaches its faces")
d45 = [(a, b) for a, b in zip(ptsq, ptsq[1:] + ptsq[:1]) if math.hypot(b[0] - a[0], b[1] - a[1]) > 3.0 and abs(abs(b[0] - a[0]) - abs(b[1] - a[1])) < 1e-3]
ok(len(d45) == 8, f"1010: eight straight pocket walls at 45 degrees ({len(d45)})")
web_w = []
for (a1, b1) in d45:                                                            # the distance from each 45-degree wall to the wall across the web that runs the other way round the corner
    mx, my = (a1[0] + b1[0]) / 2, (a1[1] + b1[1]) / 2
    best = min(seg_dist((mx, my), a2, b2) for (a2, b2) in d45 if (a2, b2) != (a1, b1))
    web_w.append(best)
ok(all(abs(w_ - p10["web"]) < 0.05 for w_ in web_w), f"1010: the web is {min(web_w):.2f} to {max(web_w):.2f} thick all along (drawing: {p10['web']})")
# an old project's T-slot (its numbers have a corner and no web) keeps its drawing; its numbers migrate to the new series for the editor
old_p = {"w": 20.0, "h": 40.0, "pitch": 20.0, "slot": 6.0, "lip": 1.62, "pocket": 10.11, "depth": 6.88, "bore": 4.2, "corner": 2.93, "cav_w": 15.72, "cav_e": 8.59, "cav_h": 12.06}
a_old = face("tslot", old_p).area
ok(abs(a_old - 275.0) / 275.0 < 0.015, f"a project made before keeps its old drawing ({a_old:.1f} mm2)")
mg = pl.migrate_params("tslot", old_p)
ok(mg["web"] > 0 and mg["h"] == 40.0 and mg["slot"] == 6.0 and mg["bore"] == 4.2 and "corner" not in mg and pl.size_of("tslot_m", mg) == "2040 - 20 x 40 mm", "its numbers migrate to the 2040 of the new series")
ok(pl.migrate_params("tslot", dict(sizes["2040 - 20 x 40 mm"])) == dict(sizes["2040 - 20 x 40 mm"]) and pl.migrate_params("rect_tube", {"w": 1})["w"] == 1, "new numbers and other kinds are left as they are")
old1010 = dict(old_p, w=25.4, h=25.4, pitch=25.4, slot=6.5, bore=4.2)
ok(abs(pl.migrate_params("tslot", old1010)["bore"] - 5.21) < 1e-9, "an old 1010 migrates with the centre bore of the drawing (5.21), not the old 4.2")
# the card pictures draw circles as circles: the bore is a smooth ring of many points, not a polygon of ten
pb = tt.section_path("tslot", sizes["2020 - 20 x 20 mm"])
ok(pb.elementCount() > 250, f"the picture of a T-slot has {pb.elementCount()} points: its curves are drawn smooth")

# the outline another member butts against
ok(abs(face("tslot", sizes["2040 - 20 x 40 mm"], True).area - 20 * 40) < 1e-6, "T-slot: the butt target is the outside rectangle")
wf = pl.size_params("ibeam", "W8x31")
ok(abs(face("ibeam", wf, True).area - wf["h"] * wf["b"]) < 1e-6 and abs(face("channel", pl.size_params("channel", "C6x8.2"), True).area - 152.4 * 48.768) < 1e-3, "I-beam and channel: the outside rectangle")
tp = pl.size_params("tee", pl.SHAPES["tee"]["default"])
ok(abs(face("tee", tp, True).area - face("tee", tp).area) < 1e-6, "tee: its own shape")
ok(tc.profile_extent({"kind": "ibeam", "params": wf}) == (wf["h"], wf["b"]) and tc.profile_extent({"kind": "tslot", "params": sizes["2040 - 20 x 40 mm"]}) == (20.0, 40.0), "extent: depth and flange width, width and height")

# ------------------------------------------------------------------------------------------------------------------------------------ a truss of the new kinds
import pm_model as pm
import sk_tools as sk
d = pm.Document()
d.params = {"Span": "3000"}
s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
d.rebuild()
m = d.models[s["id"]]
l1 = sk.add_line(m, (0, 0), (3000, 0))
l2 = sk.add_line(m, (3000, 0), (1500, 800))
l3 = sk.add_line(m, (1500, 800), (0, 0))
a0, a1 = m.lns[l1]
b0, b1 = m.lns[l2]
c0, c1 = m.lns[l3]
sk.con(m, "coincident", [("pt", a1), ("pt", b0)])
sk.con(m, "coincident", [("pt", b1), ("pt", c0)])
sk.con(m, "coincident", [("pt", c1), ("pt", a0)])
sk.con(m, "coincident", [("pt", a0), ("pt", 0)])
sk.con(m, "horizontal", [("ln", l1)])
sk.solve_model(m)
d.store_sketch(s["id"])
TEXT, SID = d.to_json(), s["id"]
src = tc.SketchSource(TEXT, SID)


def project(kinds):
    p = tc.new_project("Lib")
    p["sketch"] = {"doc": TEXT, "sid": SID, "name": "Sketch"}
    tc.sync_members(p, src)
    for mem, (shape, label) in zip(p["members"], kinds):
        sh = pl.SHAPES[shape]
        pr = tc.add_profile(p, sh["kind"], pl.size_params(shape, label), name=label)
        pr["lib"] = {"shape": shape, "size": label}
        mem["profile"] = pr["id"]
    return p


p = project([("tslot_m", "4040 - 40 x 40 mm"), ("ibeam", "W8x18"), ("channel", "C6x8.2")])
bt = tc.Built(p, src, "Default")
ok(not bt.errors and len(bt.members) == 3, f"a T-slot, an I-beam and a channel member are built ({bt.errors})")
for mem in p["members"]:
    g = bt.members[mem["id"]]
    ok(len(g.solid.solids()) == 1 and g.solid.volume > 0, f"{mem['name']}: one solid ({g.solid.volume / 1000:.0f} cm3)")
# the volume of a straight member is its section times its length: the T-slot chord is 3000 long, trimmed a little at its ends by the butts
A40 = section("tslot", sizes["4040 - 40 x 40 mm"])[0]
vol = bt.members["m1"].solid.volume
ok(0.85 * A40 * 3000 < vol < 1.02 * A40 * 3000, f"the T-slot chord has about section x length of material ({vol / (A40 * 3000):.3f} of it)")
js = json.loads(tc.to_json(p))
ok(js["profiles"][0]["lib"] == {"shape": "tslot_m", "size": "4040 - 40 x 40 mm"} and tc.from_json(tc.to_json(p))["profiles"] == p["profiles"], "the profiles keep their lib (shape and size name) through save and open")
q = tc.from_json(json.dumps({**js, "profiles": [{k: v for k, v in x.items() if k != "lib"} for x in js["profiles"]]}))
ok(len(tc.Built(q, src, "Default").members) == 3, "a project without lib (made before the library) builds the same")
# a butt on a T-slot: the vertical stops on the outside rectangle, not in the slot
p2 = project([("tslot_m", "2040 - 20 x 40 mm"), ("rect_tube", "2 x 2 x 3/16 in"), ("rect_tube", "2 x 2 x 3/16 in")])
bt2 = tc.Built(p2, src, "Default")
ok(not bt2.errors and all(len(g.solid.solids()) == 1 for g in bt2.members.values()), f"tubes that meet a T-slot member are built ({bt2.errors})")

# ------------------------------------------------------------------------------------------------------------------------------------ the picker
import unitctl
folder = os.path.join(T, "L.truss")
pw = tc.new_project("L")
pw["sketch"] = {"doc": TEXT, "sid": SID, "name": "Sketch"}
tc.sync_members(pw, src)
tc.save(pw, folder)
t = tt.TrussTab(None, folder)
t.resize(1400, 860)
t.show()


def settle():
    for _ in range(4):
        app.processEvents()


settle()
ed = t.prof
ok(not ed.cards["tslot_m"].isVisible() and ed.name is not None and set(ed.fam_btns) == set(pl.FAMILIES), "the editor has a button for each family")
# every card has a picture
for key in pl.SHAPES:
    img = tt.section_pixmap(key, 88, 48).toImage()
    ok(img.width() > 0 and any(img.pixelColor(x, y).alpha() > 0 for x in range(0, img.width(), 3) for y in range(0, img.height(), 3)), f"the card of {key} has a picture")
# a section path of the card's picture is the drawing (holes in the tube, the slot cut into the T-slot)
pp = tt.section_path("rect_tube", {"w": 50.0, "h": 50.0, "t": 5.0})
ok(abs(pp.boundingRect().width() - 50) < 1e-6 and not pp.contains(tt.QPointF(0, 0)) and pp.contains(tt.QPointF(22.5, 0)), "the picture of a tube has its hollow")

t.new_profile()
settle()
ok(t.brush == "p1" and ed.family == "Tube & pipe" and ed.shape == "rect_tube" and ed.fam_btns["Tube & pipe"].isChecked() and ed.cards["rect_tube"].on, "a new profile: Tube & pipe, the square / rectangular tube card picked")
ok([k for k, c in ed.cards.items() if not c.isHidden()] == pl.shapes_of("Tube & pipe"), "only the cards of that family show")
ok(ed.size.currentText() == "Custom size" and list(ed.fields) == ["w", "h", "t"], "its numbers (50.8 x 50.8 x 3) are not a list size: Custom size, and three boxes (Width, Height, Wall)")
# a family button shows its shapes and changes nothing
ed.fam_btns["Extrusions"].click()
settle()
ok(ed.family == "Extrusions" and [k for k, c in ed.cards.items() if not c.isHidden()] == ["tslot_m", "tslot_i"] and t.p["profiles"][0]["kind"] == "rect_tube", "the Extrusions button shows the T-slot cards; the profile has not changed")
ed.cards["tslot_m"].clicked.emit("tslot_m")
settle()
pr = t.p["profiles"][0]
ok(pr["kind"] == "tslot" and pr["lib"] == {"shape": "tslot_m", "size": "2020 - 20 x 20 mm"} and ed.size.currentText() == "2020 - 20 x 20 mm", f"a card picks the shape in its usual size ({pr['lib']})")
ok(float(pr["params"]["w"]) == 20.0 and float(pr["params"]["pitch"]) == 20.0, "with its numbers")
labels = [ed.size.itemText(i) for i in range(ed.size.count())]
ok(labels[:7] == ["2020 - 20 x 20 mm", "2040 - 20 x 40 mm", "3030 - 30 x 30 mm", "3060 - 30 x 60 mm", "4040 - 40 x 40 mm", "4080 - 40 x 80 mm", "4545 - 45 x 45 mm"] and labels[-1] == "Custom size...", "the size list: the metric T-slots, then Custom size...")
ok(set(ed.fields) >= {"w", "h", "slot", "bore"} and not ed.fields["pitch"].isVisible() and ed.more.isVisible(), "the section detail is behind a button; width, height, slot and bore show")
ed.more.setChecked(True)
settle()
ok(all(ed.fields[k].isVisible() for k in ("pitch", "lip", "pocket", "depth", "web", "rc", "rt", "ri", "cc", "ccw", "ccr", "idepth", "iwidth")), "the button shows the rest")
# members with this profile are built; a size from the list
lid = [m_["line"] for m_ in t.p["members"]]
t.line_picked(lid[0])
settle()
ok(t.p["members"][0]["profile"] == "p1" and "m1" in t.built.members and not t.built.errors, "a member with the T-slot profile is built")
ed._size_text("2040 - 20 x 40 mm")
settle()
pr = t.p["profiles"][0]
ok(float(pr["params"]["h"]) == 40.0 and abs(float(pr["params"]["iwidth"]) - 15.47) < 1e-9 and pr["lib"]["size"] == "2040 - 20 x 40 mm" and not t.built.errors, f"a size from the list sets all its numbers ({pr['lib']})")
ok(ed.fields["h"].text() == "40" and tc.profile_extent(pr) == (20.0, 40.0), "the boxes follow and the engine sees 20 x 40")
# typing a size name in full picks it; the completer narrows the list by what is typed
ed.size.setEditText("3060 - 30 x 60 mm")
ed._size_typed()
settle()
ok(t.p["profiles"][0]["lib"]["size"] == "3060 - 30 x 60 mm" and float(t.p["profiles"][0]["params"]["w"]) == 30.0, "a size typed out in full is picked")
cm = ed.size.completer()
cm.setCompletionPrefix("4080")
ok(cm.completionCount() == 1, "typing in the size box narrows the list (4080 -> one size)")
cm.setCompletionPrefix("x 40")
ok(cm.completionCount() == 2, f"... anywhere in the name ('x 40' -> 2040 and 4040: {cm.completionCount()})")
# a typed number: custom size, and back to the list size when the numbers are a list size again
ed.fields["w"].setText("32")
ed.fields["w"].editingFinished.emit()
settle()
ok(ed.size.currentText() == "Custom size" and t.p["profiles"][0]["lib"]["size"] == "" and t.p["profiles"][0]["params"]["w"] == "32", "a number typed by hand: Custom size, kept")
ed.fields["w"].setText("30")
ed.fields["w"].editingFinished.emit()
settle()
ok(ed.size.currentText() == "3060 - 30 x 60 mm", "and typed back to a list size, the list size shows again")
n_before = len(t.p["profiles"])
ed._size_text("Custom size...")
settle()
ok(ed.size.currentText() == "Custom size" and t.p["profiles"][0]["params"]["w"] == "30" and len(t.p["profiles"]) == n_before, "Custom size... keeps the numbers as they are")
# every family: a card, then the size list
for key, sh in pl.SHAPES.items():
    ed.pick_shape(key)
    settle()
    pr = t.p["profiles"][0]
    assert pr["kind"] == sh["kind"] and pr["lib"] == {"shape": key, "size": sh["default"]} and ed.family == sh["family"] and ed.cards[key].on, key
    assert [ed.size.itemText(i) for i in range(ed.size.count() - 1)] == [lb for lb, _p in sh["sizes"]], key
    assert not t.built.errors, (key, t.built.errors)
ok(True, "each of the 13 cards: picks its kind in its default size, shows its family, lists its sizes, and the member still builds")
# pipe is a round tube picked as pipe
ed.pick_shape("pipe")
ed._size_text("NPS 3 - Sch 80")
settle()
pr = t.p["profiles"][0]
ok(pr["kind"] == "round_tube" and pr["lib"] == {"shape": "pipe", "size": "NPS 3 - Sch 80"} and abs(float(pr["params"]["d"]) - 88.9) < 1e-3 and abs(float(pr["params"]["t"]) - 7.62) < 1e-3, f"NPS 3 Sch 80: 88.9 x 7.62 mm ({pr['params']})")
ok(ed.cards["pipe"].on and not ed.cards["round_tube"].on, "and the Pipe card is the one picked, not Round tube")

# saved, and opened again: the editor shows what was picked
ed.pick_shape("ibeam")
ed._size_text("IPE 200")
settle()
t.save()
t2 = tt.TrussTab(None, folder)
t2.resize(1400, 860)
t2.show()
settle()
t2.set_brush("p1")
settle()
e2 = t2.prof
ok(e2.family == "Structural" and e2.shape == "ibeam" and e2.cards["ibeam"].on and e2.size.currentText() == "IPE 200" and e2.fam_btns["Structural"].isChecked(), "opened again: Structural, I-beam, IPE 200")
ok(t2.p["profiles"][0]["lib"] == {"shape": "ibeam", "size": "IPE 200"} and e2.value()["params"]["h"] == "200", "and the project holds the same")
# a profile from before the library (no lib): the shape is its kind's
old = t2.p["profiles"][0]
old.pop("lib")
old["kind"], old["params"] = "angle", {"a": 50.8, "b": 50.8, "t": 4.8}
t2.load_profile_panel(force=True)
settle()
ok(e2.family == "Structural" and e2.shape == "angle" and e2.size.currentText() == "Custom size", "a profile with no lib: its kind's shape and family, Custom size")
old["kind"], old["params"] = "round_bar", {"d": "25.4"}
t2.load_profile_panel(force=True)
settle()
ok(e2.shape == "round_bar" and e2.family == "Solid" and e2.size.currentText() == "1 in", "1 in round bar is found in the list by its numbers")
# a length by formula (a sketch variable) stays a formula
e2.fields["d"].setText("Span / 100")
e2.fields["d"].editingFinished.emit()
settle()
ok(t2.p["profiles"][0]["params"]["d"] == "Span / 100" and e2.size.currentText() == "Custom size", "a formula in a box is kept as it is: Custom size")
print("OK truss library")
os._exit(0)
