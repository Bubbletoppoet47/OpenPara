"""Truss Generator window: the three steps (Profiles, Members, Joints) and their marks on a truss of one sketch, Miter Connect with Add member (as many as the corner has), picking a member in
the list / the 3D view, and Square the sections to the corner.

Changed with the rebuilt Truss Generator (ICN-5): there is no Sketches panel, sketch chooser, Sketch column or Place by the sketch planes box (a truss has ONE sketch and always stands on
its plane), so the three-sketch box, the top / bottom faces and the flat-truss look are not tested here; the corner of three is a flat Y (one plane) and the fit warning is made by turning
one section by hand.

Offscreen: nothing here needs a screen, the clicks are sent to the widgets."""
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
faulthandler.dump_traceback_later(400, exit=True)
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMessageBox

INFO, ASKED = [], []
QMessageBox.warning = staticmethod(lambda *a, **k: INFO.append(a[2]))
QMessageBox.information = staticmethod(lambda *a, **k: INFO.append(a[2]))
QMessageBox.question = staticmethod(lambda *a, **k: (ASKED.append(a[2]), QMessageBox.StandardButton.Yes)[1])
app = QApplication([])
import pm_model as pm
import sk_tools as sk
import truss_core as tc
import truss_tab as tt

T = tempfile.mkdtemp()


def ok(cond, what):
    assert cond, what
    print("ok  ", what)


def settle():
    for _ in range(3):
        app.processEvents()


def sketch(d, plane, lines):
    s = d.add(pm.new_feature("sketch", plane=plane))
    d.rebuild()
    m = d.models[s["id"]]
    ids = [sk.add_line(m, a, b) for a, b in lines]
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.rebuild()
    return s["id"], ids


def make(text, sid, folder, kind="rect_tube"):
    p = tc.new_project("T3")
    p["sketch"] = {"doc": text, "sid": sid, "name": "S"}
    pr = tc.add_profile(p, kind) if kind == "rect_tube" else tc.add_profile(p, kind, {"d": 40.0, "t": 3.0})
    tc.sync_members(p, tc.source_of(p))
    for m in p["members"]:
        m["profile"] = pr["id"]
    tc.save(p, folder)
    return p


def open_tab(folder):
    t = tt.TrussTab(None, folder)
    t.resize(1400, 850)
    t.show()
    settle()
    return t


W, H, D = 1000.0, 800.0, 600.0
rect = [((0, 0), (W, 0)), ((W, 0), (W, H)), ((W, H), (0, H)), ((0, H), (0, 0))]
d = pm.Document()
front, fl = sketch(d, {"base": "Front"}, rect)
FRAME = d.to_json()

# ------------------------------------------------------------------------------------------------------------------------------------ the steps of a truss of one sketch
folder = os.path.join(T, "frame.truss")
make(FRAME, front, folder)
t = open_tab(folder)
ok([k for k, _n, _t in tt.STEPS] == ["profiles", "members", "joints"] and all(t.ribbon.button(k) is not None for k in ("profiles", "members", "joints")), "the ribbon has the three steps: Profiles, Members, Joints")
ok(not any(hasattr(t, n) for n in ("sk_box", "sk_list", "sk_view", "chk_frame", "lbl_sketch", "btn_fit", "btn_import", "btn_new", "btn_export", "name_edit", "view_sid")), "and none of the controls that were taken away")
ok(t.pages.current_key() == "profiles" and t.ribbon.isVisibleTo(t) and t.stack.currentWidget() is t.body, "the window opens on the Profiles page, with the steps showing")
ok(len(t.p["members"]) == 4 and len(t.p["profiles"]) == 1, "a truss of the one sketch: four members and one profile")
bb = t.built.assembly().bounding_box()
ok(bb.size.Y < 60 and bb.size.Z > 700, f"the Front sketch stands upright in the 3D view ({bb.size.Y:.0f} deep, {bb.size.Z:.0f} high)")
marks = t.step_marks()
ok(marks == {"profiles": "check", "members": "check", "joints": "check"}, f"every step is done: {marks}")
ok(all("done" in t.ribbon.button(k).toolTip() for k in ("profiles", "members", "joints")), "and each says so in its tooltip")
t.ribbon.select("members")
settle()
ok(t.pages.current_key() == "members" and t.mtable.rowCount() == 4 and t.mtable.columnCount() == 2, "the Members step lists the four members with their profile")
t.ribbon.select("joints")
settle()
ok(t.pages.current_key() == "joints", "and the Joints step shows the joints of the selected member")
t.deleteLater()

# ------------------------------------------------------------------------------------------------------------------------------------ a corner of three: Miter Connect with Add member
d4 = pm.Document()
sx, lx = sketch(d4, {"base": "Top"}, [((0, 0), (500, 0)), ((0, 0), (-250, 433.0127)), ((0, 0), (-250, -433.0127))])
CORNER = d4.to_json()
folder = os.path.join(T, "corner.truss")
make(CORNER, sx, folder)
t = open_tab(folder)
src = t.src
kx, ky, kz = lx[0], lx[1], lx[2]
mem = {m["line"]: m["id"] for m in t.p["members"]}
X, Y, Z = mem[kx], mem[ky], mem[kz]
t.ribbon.select("joints")
t.select_member(X)
settle()
se = t.end_ed["start"]
ok(se.face.findData("top") < 0 and se.face.findData("bottom") < 0 and se.face.findData("left") >= 0, "a joint can be met on a member's left or right face (no top / bottom: one sketch, one plane)")
se.kind.setCurrentIndex(se.kind.findData("miter"))
settle()
ok(t.armed == "start" and not se.btn_addm.isVisibleTo(se), "Miter Connect waits for the first member; Add member is not there yet")
tt_row = [i for i in range(t.mtable.rowCount()) if t.mtable.item(i, 0).text() == Y][0]
t.mtable.setCurrentCell(tt_row, 0)
settle()
j = tc.member(t.p, X)["ends"]["start"]
ok(j == {"kind": "miter", "with": Y} and t.armed is None, f"a click on the member list names the member ({j})")
ok(se.btn_addm.isVisibleTo(se) and se.btn_addm.text() == "Add member" and not se.r_grp.isVisibleTo(se), "now Add member shows")
se.btn_addm.click()
settle()
ok(t.armed == "start" and se.armed3 and se.btn_addm.text() == "Cancel" and "one more member" in t.banner.text(), "Add member waits for one more member")
t.escape()
ok(t.armed is None and not se.armed3, "Esc stops waiting")
se.btn_addm.click()
settle()
t.target_member(tc.member(t.p, Y))
ok(se.armed3 and "already in this miter" in t.msg.text(), f"a member that is already in the miter is refused ({t.msg.text()})")
t.target_member(tc.member(t.p, X))
ok("itself" in t.msg.text(), "the member itself is refused")
g = t.built.members[Z].g
mid = g.point(g.L0 / 2)
t.pick_3d(tuple(mid))
settle()
j = tc.member(t.p, X)["ends"]["start"]
ok(j == {"kind": "miter", "with": Y, "others": [Z]}, f"a click on the member in the 3D view adds it ({j})")
ok(se.r_grp.isVisibleTo(se) and Z in se.others and not se.armed3, "the added member is listed with Remove")
b = t.built
ok(not b.errors and not b.warnings and all(b.resolved[m]["start"]["kind"] == "miter" for m in (X, Y, Z)), "the three members are mitred together, without warning")
ok(all(v > 99.5 for v in b.fit.values()) and len(b.fit) == 3, f"and the faces fit ({[round(v) for v in b.fit.values()]} %)")
ok("mitred with" in se.result.text() and Y in se.result.text() and Z in se.result.text(), f"the joint says which members ({se.result.text().splitlines()[0]})")
t.select_member(Z)
settle()
sz_ = t.end_ed["start"]
ok(sz_.kind.currentData() == "auto" and "miter with" in sz_.tag.text() and X in sz_.tag.text() and Y in sz_.tag.text(), f"another member of the corner is Automatic and says it is mitred with the others ({sz_.tag.text()})")
t.select_member(X)
settle()
# remove
btns = [b_ for b_ in se.grp_box.findChildren(tt.QPushButton) if b_.text() == "Remove"]
ok(len(btns) == 1, "one Remove button for the added member")
btns[0].click()
settle()
ok(tc.member(t.p, X)["ends"]["start"] == {"kind": "miter", "with": Y} and not se.r_grp.isVisibleTo(se), "Remove takes it out of the miter")
# a fourth
t.save()
t.deleteLater()

# ------------------------------------------------------------------------------------------------------------------------------------ two members, one section turned: fit warning and Square the sections
d6 = pm.Document()
sa, la = sketch(d6, {"base": "Top"}, [((0, 0), (600, 0)), ((0, 0), (300, 500))])
folder = os.path.join(T, "skew.truss")
p6 = make(d6.to_json(), sa, folder)
ids6 = {m["line"]: m["id"] for m in p6["members"]}
A6, B6 = ids6[la[0]], ids6[la[1]]
tc.set_end(p6, A6, "start", "miter", other=B6)
tc.set_end(p6, B6, "start", "miter", other=A6)
tc.member(p6, B6)["roll"] = 30.0
tc.save(p6, folder)
t = open_tab(folder)
t.ribbon.select("joints")
t.select_member(A6)
settle()
se = t.end_ed["start"]
ok(t.step_marks()["joints"] == "warn" and "line up" in t.ribbon.button("joints").toolTip(), "the Joints step is yellow (a warning, not an error) and its tooltip says why")
ok(t.built.warnings.get(A6) and "line up" in t.built.warnings[A6] and "line up" in se.result.text(), f"the joint warns that the faces do not line up ({t.built.warnings.get(A6, '')[:60]}...)")
ok(se.btn_fix.isVisibleTo(se), "and offers Square the sections to the corner")
se.btn_fix.click()
settle()
ok(not t.built.warnings and all(v > 99.5 for v in t.built.fit.values()), f"pressed: the faces fit ({[round(v) for v in t.built.fit.values()]} %), no warning")
ok(not se.btn_fix.isVisibleTo(se) and "Turned" in t.msg.text(), f"the button goes and the message says what was turned ({t.msg.text()})")
ok(tc.member(t.p, B6)["roll"] != 30.0 or tc.member(t.p, A6)["roll"] != 0.0, "the Turn field of the members changed")
ok(t.step_marks()["joints"] == "check", "and the Joints step is done")
t.deleteLater()

shutil.rmtree(T, ignore_errors=True)
print("OK truss window")
os._exit(0)
