"""Truss Generator: Add member (a Butt Connect or Conform Connect that sits on two members).

The sketch is a truss peak: two chords that meet at the top and a vertical that comes up to the peak.  Butt Connect to one chord leaves the vertical poking into the other; with Add member the
end is cut by both chords.

Engine: the end is cut by both members (flat for a butt, the saddle of each for a conform on round tube), the cut list carries both angles, both faces are highlighted, it is saved with the
project and an old project without it opens as before, a second member that is wrong (itself, the first one, gone, on a miter) is dropped when the project is opened, removing either member
leaves a sound joint, and a second member with no profile yet waits.
Window (offscreen): the Add member box shows for Butt Connect and Conform Connect only, ticking it waits for a click on the sketch, the second member has its own Face and Gap, unticking
removes it, Esc / Cancel stop waiting, the first and the second member cannot be the same, it is saved and opened again."""
import json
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
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

INFO = []
QMessageBox.warning = staticmethod(lambda *a, **k: INFO.append(a[2]))
QMessageBox.information = staticmethod(lambda *a, **k: INFO.append(a[2]))
app = QApplication([])
import pm_model as pm
import sk_tools as sk
import truss_core as tc
import truss_tab as tt

T = tempfile.mkdtemp()


def ok(cond, what):
    assert cond, what
    print("ok  ", what)


def peak_doc():
    d = pm.Document()
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    a = sk.add_line(m, (-1000, 0), (0, 150))            # left chord, rising to the peak
    b = sk.add_line(m, (0, 150), (600, 0))              # right chord, falling from it (a steeper pitch than the left one, so the two cuts differ)
    v = sk.add_line(m, (0, -500), (0, 150))             # the vertical, ending at the peak
    f = sk.add_line(m, (2000, 0), (2000, 100))          # a line on its own, a fourth member to pick
    sk.solve_model(m)
    d.store_sketch(s["id"])
    return d.to_json(), s["id"], (a, b, v, f)


TEXT, SID, (LA, LB, LV, LF) = peak_doc()
SRC = tc.SketchSource(TEXT, SID)


def project(kind="rect_tube", profiles=True):
    p = tc.new_project("Peak")
    p["sketch"] = {"doc": TEXT, "sid": SID, "name": "Sketch"}
    pr = tc.add_profile(p, kind)
    tc.sync_members(p, SRC)
    by = {m["line"]: m for m in p["members"]}
    for m in p["members"]:
        m["profile"] = pr["id"] if profiles else None
    A, B, V, F = by[LA], by[LB], by[LV], by[LF]
    tc.set_end(p, A["id"], "end", "miter", other=B["id"])
    tc.set_end(p, B["id"], "start", "miter", other=A["id"])
    return p, A, B, V, F


def overlap(a, b):
    i = a & b
    return sum(x.volume for x in i.solids()) if i is not None and i.solids() else 0.0


# ------------------------------------------------------------------------------------------------------------------------------------ the engine
p, A, B, V, F = project()
tc.set_end(p, V["id"], "end", "butt", other=A["id"])
bt = tc.Built(p, SRC, "Default")
sv = bt.members[V["id"]].solid
ok(not bt.errors and overlap(sv, bt.members[A["id"]].solid) < 1e-3, "a Butt Connect to one chord alone: the vertical meets that chord")
ok(overlap(sv, bt.members[B["id"]].solid) > 100.0, f"and pokes into the other ({overlap(sv, bt.members[B['id']].solid):.0f} mm3)")

tc.set_end(p, V["id"], "end", "butt", other=A["id"], also={"to": B["id"]})
j = V["ends"]["end"]
ok(j == {"kind": "butt", "to": A["id"], "face": None, "gap": "0", "also": {"to": B["id"], "face": None, "gap": "0"}}, f"Add member is stored as one extra entry in the joint ({j})")
bt = tc.Built(p, SRC, "Default")
mv = bt.members[V["id"]]
ok(not bt.errors and not bt.warnings, f"the vertical builds on both chords without a warning ({bt.errors or bt.warnings or 'none'})")
oa, ob = overlap(mv.solid, bt.members[A["id"]].solid), overlap(mv.solid, bt.members[B["id"]].solid)
ok(oa < 1e-3 and ob < 1e-3, f"it overlaps neither chord ({oa:.4f}, {ob:.4f} mm3)")
da, db = mv.solid.distance_to(bt.members[A["id"]].solid), mv.solid.distance_to(bt.members[B["id"]].solid)
ok(da < 1e-4 and db < 1e-4, f"and touches both ({da:.6f}, {db:.6f} mm)")
inf = mv.info["end"]
ok(inf["kind"] == "butt" and inf["to"] == A["id"] and inf["also"]["to"] == B["id"] and inf["also"]["shape"] == "flat" and not inf["saddle"], f"the cut list knows both members ({inf})")
ok(abs(inf["angle"] - 8.531) < 0.01 and abs(inf["also"]["angle"] - 14.036) < 0.01, f"each cut has the angle of its own chord ({inf['angle']}, {inf['also']['angle']})")
# (changed with the rebuilt Truss Generator: there is no cut list any more, so the cut row and its text are not tested; both angles are in the joint info asserted above)
ok(mv.info["start"]["kind"] != "butt" and inf["also"]["to"] == B["id"] and inf["angle"] != inf["also"]["angle"], "the end carries both members and both angles, the other end has neither")
ok(len(bt.joint_highlights(V["id"])) == 2, "both faces are highlighted")
ok(bt.resolved[V["id"]]["end"]["also"]["to"] == B["id"], "the resolved joint carries it")
# the longer end: it runs out to the farther of the two faces
solo = project()[0]
tc.set_end(solo, solo["members"][2]["id"], "end", "butt", other=A["id"])
L1 = tc.Built(solo, SRC, "Default").members[V["id"]].length
ok(abs(mv.length - L1) < 200.0 and mv.length > 0, f"the stock length stays sensible ({mv.length:.2f} against {L1:.2f} on one chord)")

# a face and a gap of the second member are its own
tc.set_end(p, V["id"], "end", "butt", other=A["id"], also={"to": B["id"], "face": "right", "gap": "2"})
ok(tc.Built(p, SRC, "Default").members[V["id"]].info["end"]["also"]["face"] == "right", "the second member has a face of its own")
tc.set_end(p, V["id"], "end", "butt", other=A["id"], also={"to": B["id"]})

# the cache: changing only the second member rebuilds the vertical
c1 = tc.Built(p, SRC, "Default")
tc.set_end(p, V["id"], "end", "butt", other=A["id"], also={"to": F["id"]})
c2 = tc.Built(p, SRC, "Default", cache=c1.cache_out)
ok(V["id"] in c2.errors or c2.members[V["id"]].info["end"]["also"]["to"] == F["id"], f"another second member is not taken from the cache ({c2.errors.get(V['id'])})")
tc.set_end(p, V["id"], "end", "butt", other=A["id"], also={"to": B["id"]})

# a second member that makes no sense is not stored
tc.set_end(p, V["id"], "end", "butt", other=A["id"], also={"to": A["id"]})
ok("also" not in V["ends"]["end"], "the same member twice is not stored")
tc.set_end(p, V["id"], "end", "butt", other=A["id"], also={"to": V["id"]})
ok("also" not in V["ends"]["end"], "nor the member itself")
tc.set_end(p, V["id"], "end", "miter", other=A["id"], also={"to": B["id"]})
ok(V["ends"]["end"] == {"kind": "miter", "with": A["id"]}, "a miter does not take a second member")
tc.set_end(p, V["id"], "end", "free", also={"to": B["id"]})
ok(V["ends"]["end"] == {"kind": "free"}, "nor a square end")
tc.set_end(p, V["id"], "end", "butt", other=A["id"], also={"to": B["id"]})

# saved and opened again
txt = tc.to_json(p)
q = tc.from_json(txt)
qv = tc.member(q, V["id"])
ok(qv["ends"]["end"] == V["ends"]["end"] and qv["ends"]["end"]["also"]["to"] == B["id"], "saved with the project and read back the same")
bq = tc.Built(q, SRC, "Default")
ok(abs(bq.members[V["id"]].solid.volume - mv.solid.volume) < 1e-3, "and builds the same")

# an old project: no second member anywhere, nothing changes
old = json.loads(txt)
for m in old["members"]:
    for jj in m["ends"].values():
        jj.pop("also", None)
qo = tc.from_json(json.dumps(old))
ok(all("also" not in jj for m in qo["members"] for jj in m["ends"].values()), "a project made before this has no second member")
bo = tc.Built(qo, SRC, "Default")
one = project()[0]
tc.set_end(one, V["id"], "end", "butt", other=A["id"])
vo, v1 = bo.members[V["id"]].solid.volume, tc.Built(one, SRC, "Default").members[V["id"]].solid.volume
ok(not bo.errors and abs(vo - v1) < 1e-6, f"and builds the vertical on the first chord alone, as before ({vo:.3f} = {v1:.3f} mm3)")
v_one = tc.member(qo, V["id"])["ends"]["end"]
ok(set(v_one) == {"kind", "to", "face", "gap"}, f"its butt joint keeps the fields it had ({sorted(v_one)})")

# bad second members are dropped when a project is opened
for label, bad in (("itself", {"to": V["id"]}), ("the first member", {"to": A["id"]}), ("a member that is gone", {"to": "m99"}), ("something that is not a joint", "m2")):
    w = json.loads(txt)
    next(m for m in w["members"] if m["id"] == V["id"])["ends"]["end"]["also"] = bad
    qw = tc.from_json(json.dumps(w))
    ok("also" not in tc.member(qw, V["id"])["ends"]["end"], f"a second member that is {label} is dropped on opening")
w = json.loads(txt)
next(m for m in w["members"] if m["id"] == V["id"])["ends"]["end"]["kind"] = "miter"
next(m for m in w["members"] if m["id"] == V["id"])["ends"]["end"]["with"] = A["id"]
qw = tc.from_json(json.dumps(w))
ok("also" not in tc.member(qw, V["id"])["ends"]["end"], "and on a miter")
w = json.loads(txt)
next(m for m in w["members"] if m["id"] == V["id"])["ends"]["end"]["also"].pop("gap")
qw = tc.from_json(json.dumps(w))
ok(tc.member(qw, V["id"])["ends"]["end"]["also"] == {"to": B["id"], "face": None, "gap": "0"}, "a second member missing its face and gap gets the defaults")

# removing a member
pr = tc.from_json(txt)
tc.remove_member(pr, B["id"])
ok(tc.member(pr, V["id"])["ends"]["end"] == {"kind": "butt", "to": A["id"], "face": None, "gap": "0"}, "remove the second member: the vertical keeps its first")
pr = tc.from_json(txt)
tc.remove_member(pr, A["id"])
ok(tc.member(pr, V["id"])["ends"]["end"] == {"kind": "auto"}, "remove the first member: the end is automatic again (and the second goes with it)")
ok(not tc.Built(pr, SRC, "Default").errors, "and the truss builds")

# a second member with no profile waits
pw = tc.from_json(txt)
tc.member(pw, B["id"])["profile"] = None
bw = tc.Built(pw, SRC, "Default")
rw = bw.resolved[V["id"]]["end"]
ok(not bw.errors and rw["kind"] == "butt" and rw["to"] == A["id"] and "also" not in rw, "a second member with no profile: the end sits on the first until it has one")
ok(bw.waiting[V["id"]]["end"] == B["id"], f"and says it waits for it ({bw.waiting.get(V['id'])})")
ok(tc.Built(tc.from_json(txt), SRC, "Default").waiting.get(V["id"]) is None, "and nothing waits once it has a profile")

# Conform Connect on round tube: each chord is a saddle
pc, A, B, V, F = project("round_tube")
tc.set_end(pc, V["id"], "end", "conform", other=A["id"], also={"to": B["id"]})
bc = tc.Built(pc, SRC, "Default")
ic = bc.members[V["id"]].info["end"]
ok(not bc.errors, f"Conform Connect on two round chords builds ({bc.errors or 'no errors'})")
ok(ic["kind"] == "conform" and ic["saddle"] and ic["also"]["saddle"] and ic["also"]["shape"] == "cope", f"each is a saddle ({ic})")
sc = bc.members[V["id"]].solid
oca, ocb = overlap(sc, bc.members[A["id"]].solid), overlap(sc, bc.members[B["id"]].solid)
ok(oca < 1e-3 and ocb < 1e-3, f"the vertical overlaps neither round chord ({oca:.4f}, {ocb:.4f} mm3)")
ok(sc.distance_to(bc.members[A["id"]].solid) < 1e-4 and sc.distance_to(bc.members[B["id"]].solid) < 1e-4, "and touches both")
tc.set_end(pc, V["id"], "end", "conform", other=A["id"])
ob1 = overlap(tc.Built(pc, SRC, "Default").members[V["id"]].solid, bc.members[B["id"]].solid)
ok(ob1 > 1.0, f"without Add member the vertical sticks into the second round chord ({ob1:.1f} mm3)")
# the start end works the same way (a vertical standing on two chords)
tc.set_end(pc, V["id"], "end", "auto")
tc.set_end(pc, V["id"], "start", "conform", other=A["id"], also={"to": B["id"]})
bs = tc.Built(pc, SRC, "Default")
ok(not bs.errors and "also" in bs.members[V["id"]].info["start"], "the start end can have a second member too")
ok(bs.members[V["id"]].info["start"]["also"]["to"] == B["id"] or bs.members[V["id"]].info["start"]["saddle"], "and says so in the joint info (the cut list is gone)")

# ------------------------------------------------------------------------------------------------------------------------------------ the window
folder = os.path.join(T, "P.truss")
pw, A, B, V, F = project("rect_tube")
tc.set_end(pw, A["id"], "end", "auto")
tc.set_end(pw, B["id"], "start", "auto")
tc.save(pw, folder)
t = tt.TrussTab(None, folder)
t.resize(1300, 800)
t.show()
app.processEvents()


def settle():
    for _ in range(3):
        app.processEvents()


def click_line(lid):
    pt = t.canvas._map()
    a0, a1 = t.canvas.lines[lid]["p0"], t.canvas.lines[lid]["p1"]
    mid = pt(((a0[0] + a1[0]) / 2, (a0[1] + a1[1]) / 2))
    QTest.mouseClick(t.canvas, Qt.MouseButton.LeftButton, pos=QPoint(int(mid.x()), int(mid.y())))
    settle()


def stored(end="end"):
    return tc.member(t.p, V["id"])["ends"][end]


t.line_picked(LV)
ee = t.end_ed["end"]
se = t.end_ed["start"]
ok(t.sel_member == V["id"] and not ee.chk.isVisibleTo(ee), "the vertical is selected; Add member is not there for an Automatic end")
ee.kind.setCurrentIndex(ee.kind.findData("free"))
ok(not ee.chk.isVisibleTo(ee), "Add member is not shown for No Cut")
ee.kind.setCurrentIndex(ee.kind.findData("miter"))
ok(t.armed == "end" and not ee.chk.isVisibleTo(ee), "Add member is not shown for Miter Connect")
t.escape()
ee.kind.setCurrentIndex(ee.kind.findData("butt"))
ok(t.armed == "end" and not ee.chk.isVisibleTo(ee), "choosing Butt Connect first waits for the first member: no Add member yet")
click_line(LA)
ok(stored() == {"kind": "butt", "to": A["id"], "face": None, "gap": "0"} and ee.chk.isVisibleTo(ee) and not ee.chk.isChecked(), "once the first member is placed, Add member shows, unticked")
ok(ee.chk.text() == "Add member", "it says Add member")
ok(not ee.face2.isVisibleTo(ee) and not ee.gap2.isVisibleTo(ee) and not ee.btn2.isVisibleTo(ee), "with no second member there is no second Face and Gap")
ok(not se.chk.isVisibleTo(se), "and the other end has none")

# tick: the sketch waits for the second member
ee.chk.setChecked(True)
ok(t.armed == "end" and ee.armed2 and not ee.armed and not t.banner.isHidden() and t.canvas.armed, "ticking Add member waits for a click on the sketch")
ok("second member" in t.banner.text() and "Add member" in t.banner.text(), f"the banner says what to click ({t.banner.text()})")
ok("Click a member on the sketch" in ee.tag2.text() and ee.btn2.text() == "Cancel" and ee.btn2.isVisibleTo(ee), "the row says what to do and offers Cancel")
ok("also" not in stored(), "nothing is stored until a member is clicked")
t.line_target(LV)
ok(ee.armed2 and "this member itself" in t.msg.text(), f"the member itself is refused ({t.msg.text()})")
t.line_target(LA)
ok(ee.armed2 and "already" in t.msg.text() and "also" not in stored(), f"the first member is refused as the second ({t.msg.text()})")
# Esc and Cancel
t.escape()
ok(t.armed is None and not ee.armed2 and not ee.chk.isChecked() and "also" not in stored() and t.banner.isHidden(), "Esc stops waiting and unticks the box")
ee.chk.setChecked(True)
ee.btn2.click()
ok(t.armed is None and not ee.armed2 and not ee.chk.isChecked() and "also" not in stored(), "Cancel does the same")
# a real click on the second chord
ee.chk.setChecked(True)
click_line(LB)
ok(t.armed is None and t.banner.isHidden() and not t.canvas.armed, "a click on the second member stops waiting")
ok(stored() == {"kind": "butt", "to": A["id"], "face": None, "gap": "0", "also": {"to": B["id"], "face": None, "gap": "0"}}, f"and stores it with the joint ({stored()})")
ee = t.end_ed["end"]
ok(ee.chk.isChecked() and ee.tag2.text() == f"<b>{B['id']}</b>" and ee.btn2.text() == "Change", "the row names the second member, with Change")
ok(ee.face2.isVisibleTo(ee) and ee.gap2.isVisibleTo(ee) and ee.face2.currentData() == "auto", "and it has its own Face and Gap")
ok(ee.face.isVisibleTo(ee) and ee.tag.text() == f"<b>{A['id']}</b>", "the first member keeps its own")
ok(f"{A['id']} and on" in ee.result.text() and B["id"] in ee.result.text() and "butts on" in ee.result.text(), f"the result says it butts on both ({ee.result.text()})")
ok(t.built and not t.built.errors and t.built.members[V["id"]].info["end"]["also"]["to"] == B["id"], "the 3D model is cut by both")
ok(len(t.built.joint_highlights(V["id"])) == 2, "and both faces are lit")
# the second member's face and gap
ee.face2.setCurrentIndex(ee.face2.findData("right"))
ok(stored()["also"]["face"] == "right" and stored()["face"] is None, "a face for the second member is stored on its own")
ee.face2.setCurrentIndex(ee.face2.findData("auto"))
ok(stored()["also"]["face"] is None, "Nearest (automatic) is no face chosen")
ee.gap2.setText("3")
ee.gap2.editingFinished.emit()
ok(stored()["also"]["gap"] == "3" and stored()["gap"] == "0", "its gap is its own")
ee.gap.setText("1")
ee.gap.editingFinished.emit()
ok(stored()["gap"] == "1" and stored()["also"]["gap"] == "3", "and the first member's gap is not touched by it")
ee.gap.setText("0")
ee.gap.editingFinished.emit()
ee.gap2.setText("0")
ee.gap2.editingFinished.emit()
# Change the second member
ee.btn2.click()
ok(t.armed == "end" and ee.armed2 and ee.btn2.text() == "Cancel" and ee.chk.isChecked(), "Change waits for another click")
ee.btn2.click()
ok(t.armed is None and not ee.armed2 and ee.chk.isChecked() and stored()["also"]["to"] == B["id"], "Cancel keeps the second member as it was")
ee.btn2.click()
click_line(LF)
ok(stored()["also"]["to"] == F["id"] and stored()["to"] == A["id"], "a click on another member changes the second one")
# the first member cannot be changed to the second
ee.btn.click()
ok(t.armed == "end" and ee.armed and not ee.armed2, "Change on the first member waits for a click")
t.line_target(LF)
ok(ee.armed and stored()["to"] == A["id"] and "added member" in t.msg.text(), f"the added member is refused as the first ({t.msg.text()})")
t.line_target(LB)
ok(stored()["to"] == B["id"] and stored()["also"]["to"] == F["id"], "another member becomes the first one and the second is kept")
ee.btn.click()
t.line_target(LA)
ee.btn2.click()
ok(ee.armed2 and not ee.armed, "Change on the second member while the first is waiting: one pick at a time")
t.escape()
# the first and second pick are not both waiting
ee.btn2.click()
ee.btn.click()
ok(ee.armed and not ee.armed2 and t.armed == "end", "Change on the first member while the second is waiting: the first is asked for")
t.escape()
# put it back to the vertical and the chords
ee.btn2.click()
click_line(LB)
ok(stored()["to"] == A["id"] and stored()["also"]["to"] == B["id"], "the peak joint is set again")

# the box is per end
st = t.end_ed["start"]
ok(not st.chk.isVisibleTo(st) and "also" not in stored("start"), "the start end of the vertical has nothing")

# conform keeps it, a miter and a square end do not
ee.kind.setCurrentIndex(ee.kind.findData("conform"))
ok(stored()["kind"] == "conform" and stored()["also"]["to"] == B["id"] and ee.chk.isChecked(), "Butt Connect to Conform Connect keeps the second member")
ee.kind.setCurrentIndex(ee.kind.findData("butt"))
ok(stored()["kind"] == "butt" and stored()["also"]["to"] == B["id"], "and back")
ee.kind.setCurrentIndex(ee.kind.findData("free"))
ok(stored() == {"kind": "free"} and not ee.chk.isChecked() and not ee.chk.isVisibleTo(ee), "No Cut leaves no second member")
ee.kind.setCurrentIndex(ee.kind.findData("butt"))
ok(t.armed == "end", "Butt Connect again asks for the first member (nothing is kept from before)")
t.line_target(LA)
ok(stored() == {"kind": "butt", "to": A["id"], "face": None, "gap": "0"} and not ee.chk.isChecked(), "and starts with no second one")
# leaving the kind while the second pick waits
ee.chk.setChecked(True)
ok(ee.armed2 and t.armed == "end", "waiting for the second member")
ee.kind.setCurrentIndex(ee.kind.findData("free"))
ok(t.armed is None and not ee.armed2 and not ee.chk.isChecked() and stored() == {"kind": "free"} and t.banner.isHidden(), "choosing another joint stops waiting")
ee.kind.setCurrentIndex(ee.kind.findData("butt"))
t.line_target(LA)
ee.chk.setChecked(True)
click_line(LB)
ok(stored()["also"]["to"] == B["id"], "set again")

# untick removes it
ee.chk.setChecked(False)
ok("also" not in stored() and not ee.face2.isVisibleTo(ee) and not ee.btn2.isVisibleTo(ee) and ee.tag2.text() == "", "unticking removes the second member")
ok("also" not in t.built.members[V["id"]].info["end"], "and the 3D model is cut by the first one only")
ee.chk.setChecked(True)
click_line(LB)
ok(stored()["also"]["to"] == B["id"], "tick again and click: back")

# selecting another member and coming back
t.line_picked(LA)
ok(t.sel_member == A["id"] and not t.end_ed["end"].chk.isVisibleTo(t.end_ed["end"]), "another member does not show it")
t.line_picked(LV)
ee = t.end_ed["end"]
ok(ee.chk.isChecked() and ee.target2 == B["id"] and ee.tag2.text() == f"<b>{B['id']}</b>", "coming back, the vertical shows its second member")
# while waiting, selecting something else stops waiting
ee.btn2.click()
ok(t.armed == "end", "waiting for a click")
t.select_member(A["id"])
ok(t.armed is None and t.banner.isHidden(), "selecting another member stops waiting")
t.select_member(V["id"])
ee = t.end_ed["end"]
ok(stored()["also"]["to"] == B["id"] and ee.chk.isChecked(), "and the joint is as it was")

# save and open again
t.save()
t2 = tt.TrussTab(None, folder)
t2.select_member(V["id"])
e2 = t2.end_ed["end"]
ok(e2.chk.isChecked() and e2.target2 == B["id"] and e2.target == A["id"], "saved and opened again: the joint shows both members")
ok(t2.built.members[V["id"]].info["end"]["also"]["to"] == B["id"], "and is cut by both")
# an old project opens as before
oldp = json.loads(open(os.path.join(folder, "project.json")).read()) if os.path.isfile(os.path.join(folder, "project.json")) else None
if oldp:
    for m in oldp["members"]:
        for jj in m["ends"].values():
            jj.pop("also", None)
    of = os.path.join(T, "Old.truss")
    shutil.copytree(folder, of)
    with open(os.path.join(of, "project.json"), "w") as f:
        json.dump(oldp, f)
    t3 = tt.TrussTab(None, of)
    t3.select_member(V["id"])
    e3 = t3.end_ed["end"]
    ok(e3.kind.currentData() == "butt" and not e3.chk.isChecked() and e3.chk.isVisibleTo(e3) and not t3.built.errors, "a truss saved before Add member opens with the box unticked")

# deleting the second member in the window
t.select_member(B["id"])
t.remove_member()
t.select_member(V["id"])
ee = t.end_ed["end"]
ok(stored() == {"kind": "butt", "to": A["id"], "face": None, "gap": "0"} and not ee.chk.isChecked() and ee.kind.currentData() == "butt", "deleting the second member: the vertical keeps its first")
ok(not t.built.errors, "and the truss builds")

# the second member has no profile yet
t.select_member(V["id"])
ee.chk.setChecked(True)
t.line_target(LF)
ok(stored()["also"]["to"] == F["id"], "a second member can be picked")
tc.member(t.p, F["id"])["profile"] = None
t.refresh_all()
ee = t.end_ed["end"]
ok(F["id"] in ee.result.text() and "once that has a profile" in ee.result.text(), f"a second member with no profile says it waits ({ee.result.text()})")

print("OK truss add member")
os._exit(0)
