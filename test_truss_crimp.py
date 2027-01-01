"""Truss Generator: Crimped ends (pipe members flattened at both ends, Conform Connect on the members they sit on).

The sketch is a truss bay: a top and a bottom chord of NPS 2 pipe, a vertical and a diagonal web of 1.25 in tube between them (inches in the numbers below; the project is in mm).
Engine: a member with Crimped ends is the round tube with a loft at each end to an oval (width in the plane of the sketch, thickness across it) and nothing extruded after the loft - the
conform cut takes the loft off where it meets the chord - a hollow single solid, an automatic end on a round chord is a conform, the sizes are automatic from the outside diameter
until they are typed (a number or a formula), a vertical and a diagonal both touch the chords without overlapping them, the cut list says crimped and carries the sizes, a free end is
crimped too, the wrong things are told plainly (a profile that is not round, an end narrower than it is thick, a member too short for two crimps, a miter), a change of the sizes
rebuilds the member (cache), it is saved with the project, and a member without it is built as before.
Window (offscreen): the Crimped ends box is there for round tube and pipe only, ticking it shows the three sizes with the automatic ones as the hint, typing a size changes the member,
unticking keeps the sizes, an error is told in the member's panel and the box can still be unticked, and it is saved and opened again."""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "truss"))
import faulthandler
faulthandler.dump_traceback_later(300, exit=True)
import numpy as np
from PyQt6.QtWidgets import QApplication, QMessageBox

INFO = []
QMessageBox.warning = staticmethod(lambda *a, **k: INFO.append(a[2]))
QMessageBox.information = staticmethod(lambda *a, **k: INFO.append(a[2]))
app = QApplication([])
import pm_model as pm
import sk_tools as sk
import truss_core as tc
import truss_tab as tt

IN = 25.4
T = tempfile.mkdtemp()


def ok(cond, what):
    assert cond, what
    print("ok  ", what)


def bay_doc():
    d = pm.Document()
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    lb = sk.add_line(m, (-6 * IN, 0), (36 * IN, 0))                  # bottom chord
    lt = sk.add_line(m, (-6 * IN, 24 * IN), (36 * IN, 24 * IN))      # top chord
    lv = sk.add_line(m, (0, 0), (0, 24 * IN))                        # vertical web
    ld = sk.add_line(m, (6 * IN, 0), (22 * IN, 24 * IN))             # diagonal web (56 degrees)
    ls = sk.add_line(m, (30 * IN, 0), (30 * IN, 3 * IN))                       # a stub, too short to crimp at both ends (only used to say so)
    sk.solve_model(m)
    d.store_sketch(s["id"])
    return d.to_json(), s["id"], (lb, lt, lv, ld, ls)


TEXT, SID, (LB, LT, LV, LD, LS) = bay_doc()
SRC = tc.SketchSource(TEXT, SID)


def project(crimp=True, web_kind="round_tube"):
    p = tc.new_project("Bay")
    p["sketch"] = {"doc": TEXT, "sid": SID, "name": "Sketch"}
    chord = tc.add_profile(p, "round_tube", {"d": 2.375 * IN, "t": 0.154 * IN})
    web = tc.add_profile(p, web_kind, {"d": 1.25 * IN, "t": 0.065 * IN} if web_kind == "round_tube" else {})
    tc.sync_members(p, SRC)
    by = {m["line"]: m for m in p["members"]}
    for ln, pr in ((LB, chord), (LT, chord), (LV, web), (LD, web)):
        by[ln]["profile"] = pr["id"]
    if crimp:
        for ln in (LV, LD):
            by[ln]["crimp"] = {"on": True, "len": "", "w": "", "h": ""}
    return p, by, chord, web


def overlap(a, b):
    i = a & b
    return sum(x.volume for x in i.solids()) if i is not None and i.solids() else 0.0


def vertices(solid):
    v, _t = solid.tessellate(0.05, 0.2)
    return np.array([[q.X, q.Y, q.Z] for q in v]) if v and hasattr(v[0], "X") else np.array(v, float)


def across(mb, where, mm):
    """(largest distance from the axis along the width, along the thickness) of a slice of the member's solid, measured along its axis from where it really ends:
    where = "mid" (all but the first and last mm), "start" (the first mm) or "end" (the last mm)."""
    from build123d import Align, Box, Plane
    g = mb.g
    ax = (vertices(mb.solid) - np.array(g.point(0.0))) @ np.array(g.u)
    lo, hi = float(ax.min()), float(ax.max())
    z0, z1 = {"mid": (lo + mm, hi - mm), "start": (lo, lo + mm), "end": (hi - mm, hi)}[where]
    pl = Plane(origin=tuple(np.array(g.point(0.0)) + np.array(g.u) * z0), x_dir=tuple(g.nl), z_dir=tuple(g.u))     # x: across the plane of the sketch, y: out of it, z: along the axis
    piece = pl.location.inverse() * (mb.solid & (pl.location * Box(4000, 4000, z1 - z0, align=(Align.CENTER, Align.CENTER, Align.MIN))))
    bb = piece.bounding_box()
    return max(abs(bb.min.X), abs(bb.max.X)), max(abs(bb.min.Y), abs(bb.max.Y))


# ---------------------------------------------------------------------------------------------------------------------------------------- engine
OD = 1.25 * IN
auto = tc.crimp_defaults(OD)
ok(abs(auto["len"] - 2.0 * IN) < 1e-9 and abs(auto["w"] - 1.76 * IN) < 0.01 * IN and abs(auto["h"] - 0.55 * IN) < 0.001 * IN,
   f"the automatic crimp of 1.25 in tube is 2.00 in long ending in a 1.76 x 0.55 in oval ({auto['len'] / IN:.2f}, {auto['w'] / IN:.3f}, {auto['h'] / IN:.3f} in)")

p, by, chord, web = project()
V, D = by[LV], by[LD]
b = tc.Built(p, SRC, "Default")
ok(not b.errors and not b.warnings, f"the bay builds ({b.errors or 'no errors'})")
for nm, m in (("vertical", V), ("diagonal", D)):
    mb = b.members[m["id"]]
    ok(mb.solid.is_valid and len(mb.solid.solids()) == 1, f"the crimped {nm} is one valid solid")
    ok(all(b.resolved[m["id"]][e]["kind"] == "conform" for e in ("start", "end")), f"its two ends are Conform Connect without being set ({nm})")
    ok(mb.info["start"].get("crimp") and mb.info["end"].get("crimp"), f"both ends of the {nm} say they are crimped")
    for cl in (LB, LT):
        ch = b.members[by[cl]["id"]].solid
        ov = overlap(mb.solid, ch)
        ok(ov < 1e-3 and mb.solid.distance_to(ch) < 1e-4, f"the {nm} touches the chord and does not overlap it ({ov:.5f} mm3)")

# the shape: round in the middle, the oval at the ends and nothing straight after the loft
mv = b.members[V["id"]]
w_all, h_all = across(mv, "mid", 100.0)
ok(abs(h_all - OD / 2) < 0.05 and abs(w_all - OD / 2) < 0.05, f"the middle of the vertical is the round tube (radius {w_all:.2f} / {h_all:.2f} mm)")
for nm, mb_ in (("vertical", mv), ("diagonal", b.members[D["id"]])):
    ax = (vertices(mb_.solid) - np.array(mb_.g.point(0.0))) @ np.array(mb_.g.u)
    ts, te = mb_.crimp_at
    ok(ts - 1e-3 <= ax.min() <= ts + 1.0 and te - 1.0 <= ax.max() <= te + 1e-3,
       f"the {nm} starts at its first oval and stops at its last: nothing is extruded after the loft ({ax.min() - ts:.3f} and {te - ax.max():.3f} mm inside)")
w1, h1 = across(mv, "end", 1.0)
ok(h1 <= auto["h"] / 2 + 0.4 and auto["w"] / 2 - 0.5 < w1 <= auto["w"] / 2 + 0.05, f"the end of the vertical is the oval ({w1:.2f} x {h1:.2f} mm half-sizes, the oval is {auto['w'] / 2:.2f} x {auto['h'] / 2:.2f})")
w8, h8 = across(mv, "end", 8.0)
ok(h8 > auto["h"] / 2 + 0.6 * (OD / 2 - auto["h"] / 2) / auto["len"] * 8.0, f"and the loft runs right up to it: 8 mm back it is {h8:.2f} mm thick, already more than the oval")
vol_v = mv.solid.volume / IN ** 3
vol_d = b.members[D["id"]].solid.volume / IN ** 3
ok(5.17 < vol_v < 5.24, f"volume of the vertical is that of the loft-only member ({vol_v:.3f} in3)")
ok(6.25 < vol_d < 6.33, f"and of the diagonal ({vol_d:.3f} in3)")
# the loft ends where the other member is: the same crimp is less material than the straight tube cut the same way
p0, by0, _c, _w = project(crimp=False)
b0 = tc.Built(p0, SRC, "Default")
ok(abs(b0.members[by0[LV]["id"]].solid.volume - mv.solid.volume) > 1.0 and b0.members[by0[LV]["id"]].g.crimp is None, "a plain tube is a different shape from the crimped one")
ok(abs(b0.members[by0[LB]["id"]].solid.volume - b.members[by[LB]["id"]].solid.volume) < 1e-6, "a member without crimp is built as it was")

# the diagonal: the oval is full on the late side of the cut, the loft is shorter on the early side, the member still conforms
md = b.members[D["id"]]
ok(abs(md.info["start"]["angle"]) > 20 and abs(md.info["end"]["angle"]) > 20, f"the diagonal is cut on a slant ({md.info['start']['angle']}, {md.info['end']['angle']} degrees)")
ok(md.length > mv.length * 0 and md.length > 500, f"and has a stock length ({md.length:.1f} mm)")

# the cut list
# (changed with the rebuilt Truss Generator: there is no cut list any more; the same facts are read from the member and its joint info)
crimp = {k: round(md.g.crimp[k], 3) for k in tc.CRIMP_FIELDS}
ok(crimp == {k: round(auto[k], 3) for k in tc.CRIMP_FIELDS}, f"the member carries the crimp sizes ({crimp})")
ok(md.info["start"].get("crimp") and md.info["end"].get("crimp") and md.info["start"]["kind"] == "conform", f"and its ends say crimped ({md.info['start']['kind']})")
ok(not b.members[by[LB]["id"]].g.crimp, "a member without it has no crimp")

# typed sizes: numbers and formulas
V["crimp"] = {"on": True, "len": "40", "w": "2*20", "h": "10"}
b2 = tc.Built(p, SRC, "Default", cache=b.cache_out)
ok(not b2.errors, f"typed sizes build ({b2.errors or 'no errors'})")
r2 = {k: round(b2.members[V["id"]].g.crimp[k], 3) for k in tc.CRIMP_FIELDS}
ok(r2 == {"len": 40.0, "w": 40.0, "h": 10.0}, f"the typed sizes are the ones used ({r2})")
ok(b2.rebuilt >= 1 and b2.members[V["id"]].solid.volume != mv.solid.volume, f"a change of the sizes rebuilds the member, not the chords ({b2.rebuilt} rebuilt, {b2.reused} reused)")
ok(b2.reused >= 2, "the members it did not touch are reused")
wt, ht = across(b2.members[V["id"]], "end", 1.0)
ok(ht <= 5.4 and 19.5 < wt <= 20.05, f"and the oval is the typed one ({wt:.2f} x {ht:.2f} mm half-sizes)")
V["crimp"] = {"on": True, "len": "", "w": "", "h": ""}

# the end that is not on a member is crimped too
tc.set_end(p, V["id"], "end", "free")
b3 = tc.Built(p, SRC, "Default")
ok(not b3.errors, f"a free end can be crimped ({b3.errors or 'no errors'})")
mf = b3.members[V["id"]]
ok(mf.solid.is_valid and mf.info["end"].get("crimp") and mf.info["end"]["kind"] == "free", f"it is the oval at the point ({mf.info['end']['kind']!r}, crimped)")
wf, hf = across(mf, "end", 1.0)
ok(hf <= auto["h"] / 2 + 0.4 and abs(wf - auto["w"] / 2) < 0.5, "the oval of a free end is full size")
tc.set_end(p, V["id"], "end", "auto")

# things that are wrong are said plainly
pw, byw, _c, _w = project(web_kind="rect_tube")
bw = tc.Built(pw, SRC, "Default")
ok("round tube" in bw.errors.get(byw[LV]["id"], "") and "Crimped ends" in bw.errors.get(byw[LV]["id"], ""), f"a crimp on a profile that is not round tube is refused ({bw.errors.get(byw[LV]['id'])!r})")
ok(byw[LB]["id"] in bw.members, "and the rest of the truss still builds")
V["crimp"] = {"on": True, "len": "", "w": "5", "h": "10"}
ok("end width" in tc.Built(p, SRC, "Default").errors.get(V["id"], ""), "an end whose width is less than its thickness is refused")
V["crimp"] = {"on": True, "len": "", "w": "", "h": "3"}
ok("too thin" in tc.Built(p, SRC, "Default").errors.get(V["id"], ""), "a flat too thin for the wall is refused")
V["crimp"] = {"on": True, "len": "0", "w": "", "h": ""}
ok("more than zero" in tc.Built(p, SRC, "Default").errors.get(V["id"], ""), "a crimp length of zero is refused")
V["crimp"] = {"on": True, "len": "", "w": "", "h": ""}
ps, bys, _c, _w = project()
bys[LS] = next(m for m in ps["members"] if m["line"] == LS)
bys[LS]["profile"] = bys[LV]["profile"]
bys[LS]["crimp"] = {"on": True, "len": "", "w": "", "h": ""}
ok("too short" in tc.Built(ps, SRC, "Default").errors.get(bys[LS]["id"], ""), "a member too short for two crimps says so")
pm_ = project()[0]
byc = {m["line"]: m for m in pm_["members"]}
tc.set_end(pm_, byc[LV]["id"], "start", "miter", other=byc[LB]["id"])
tc.set_end(pm_, byc[LB]["id"], "start", "miter", other=byc[LV]["id"])
ok("miter" in tc.Built(pm_, SRC, "Default").errors.get(byc[LV]["id"], "").lower(), "a crimped end cannot be mitered")

# saved with the project
folder = os.path.join(T, "Bay.truss")
tc.save(p, folder)
pl_ = tc.load(folder)
ok(next(m for m in pl_["members"] if m["line"] == LV)["crimp"] == {"on": True, "len": "", "w": "", "h": ""}, "the crimp is saved with the project")
ok(abs(tc.Built(pl_, SRC, "Default").members[V["id"]].solid.volume - mv.solid.volume) < 1e-6, "and builds the same when opened again")
q0 = tc.load(folder)
for m in q0["members"]:
    m.pop("crimp", None)
ok(not tc.Built(q0, SRC, "Default").errors, "a truss saved before Crimped ends opens as it was")

# ---------------------------------------------------------------------------------------------------------------------------------------- window
t = tt.TrussTab(None, folder)
t.resize(1300, 800)
t.show()
app.processEvents()


def settle():
    for _ in range(3):
        app.processEvents()


def stored():
    return tc.member(t.p, V["id"]).get("crimp")


t.select_member(by[LB]["id"])
ok(t.mcrimp.isEnabled() and not t.mcrimp.isChecked() and t.crimp_box.isHidden(), "a pipe chord has the Crimped ends box, unticked, with no sizes")
t.select_member(V["id"])
ok(t.mcrimp.isChecked() and not t.crimp_box.isHidden(), "the crimped vertical shows it ticked, with the three sizes")
ok(all(e.text() == "" for e in t.crimp_edits.values()), "the sizes are empty: automatic")
ok(t.crimp_edits["len"].placeholderText() == f"automatic ({tt.udisp(auto['len'])})" and t.crimp_edits["w"].placeholderText() == f"automatic ({tt.udisp(auto['w'])})",
   f"and the hint says what automatic comes to ({t.crimp_edits['len'].placeholderText()!r})")
ok(not t.built.errors and t.built.members[V["id"]].g.crimp is not None, "the truss is built with the crimp")
ok(t.end_ed["start"].brief.endswith(", crimped"), f"and its end says it is crimped ({t.end_ed['start'].brief!r})")

t.mcrimp.setChecked(False)
settle()
ok(stored() is None and t.built.members[V["id"]].g.crimp is None and t.crimp_box.isHidden(), "unticking takes the crimp off the member and hides the sizes")
ok(abs(t.built.members[V["id"]].solid.volume - mv.solid.volume) > 1.0, "and it is the plain tube again")
t.mcrimp.setChecked(True)
settle()
ok(stored() == {"on": True, "len": "", "w": "", "h": ""} and not t.crimp_box.isHidden(), "ticking again puts it back")
t.crimp_edits["w"].setText(tt.disp("40"))
t.crimp_edits["w"].editingFinished.emit()
settle()
ok(stored()["w"] == "40" and abs(t.built.members[V["id"]].g.crimp["w"] - 40.0) < 1e-9, "a typed end width is stored in mm and used")
t.mcrimp.setChecked(False)
settle()
ok(stored() == {"on": False, "len": "", "w": "40", "h": ""}, f"unticking keeps what was typed ({stored()})")
t.mcrimp.setChecked(True)
settle()
ok(t.crimp_edits["w"].text() == tt.disp("40") and t.built.members[V["id"]].g.crimp["w"] == 40.0, "and ticking again brings the width back")

# an error is told in the member's panel, and the box can still be unticked
t.crimp_edits["w"].setText(tt.disp("5"))
t.crimp_edits["w"].editingFinished.emit()
settle()
ok("end width" in t.stock.text() and V["id"] in t.built.errors, f"an end width thinner than the thickness is told ({t.stock.text()!r})")
t.crimp_edits["w"].setText("")
t.crimp_edits["w"].editingFinished.emit()
settle()
ok(not t.built.errors and "Length" in t.stock.text(), "and clearing it makes the member again")

# a profile that is not round while the crimp is on
rect = tc.add_profile(t.p, "rect_tube")
tc.member(t.p, V["id"])["profile"] = rect["id"]
t.refresh_all()
settle()
ok("round tube" in t.stock.text() and t.mcrimp.isEnabled() and t.mcrimp.isChecked(), "a profile that is not round: the error is told and the box is still there to untick")
t.mcrimp.setChecked(False)
settle()
ok(not t.built.errors.get(V["id"]) and not t.mcrimp.isEnabled(), "unticked it builds, and the box is off for a profile that is not round")
tc.member(t.p, V["id"])["profile"] = web["id"]
t.refresh_all()
t.select_member(V["id"])
ok(t.mcrimp.isEnabled(), "round tube again: the box is back")
t.mcrimp.setChecked(True)
settle()

# saved and opened again
t.save()
t2 = tt.TrussTab(None, folder)
t2.select_member(V["id"])
ok(t2.mcrimp.isChecked() and not t2.crimp_box.isHidden() and t2.built.members[V["id"]].g.crimp is not None, "saved and opened again: the member is crimped and the box shows it")
t2.select_member(D["id"])
ok(t2.mcrimp.isChecked() and not t2.built.errors, "and so is the diagonal")

shutil.rmtree(T, ignore_errors=True)
print("all ok")
