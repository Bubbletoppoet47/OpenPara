"""Truss Generator window, 3D: the sketches of the part in the truss, one sketch at a time in the picture, the member list's Sketch column, Place by the sketch planes,
Miter Connect with Add member (as many as the corner has), picking a member in the list / the 3D view, the faces a member of another plane can be met on, and Square the sections to the corner.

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


def make(text, sid, folder, kind="rect_tube", more=()):
    p = tc.new_project("T3")
    p["sketch"] = {"doc": text, "sid": sid, "name": "S"}
    if more:
        p["sketch"]["more"] = list(more)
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
rp = d.add(pm.new_feature("refplane", refs=[{"k": "base", "n": "Front"}], ptype="offset", d=str(D), ang="45", flip=False))
d.rebuild()
back, bl = sketch(d, {"ref": rp["id"]}, rect)
top, tl = sketch(d, {"base": "Top"}, [((0, 0), (0, -D)), ((W, 0), (W, -D))])
BOX = d.to_json()

# ------------------------------------------------------------------------------------------------------------------------------------ the sketches panel
folder = os.path.join(T, "box.truss")
make(BOX, front, folder)
t = open_tab(folder)
ok(t.sk_box.isVisibleTo(t) and t.sk_list.count() == 3, "the panel lists the three sketches of the part")
ok(t.sk_list.item(0).checkState() == Qt.CheckState.Checked and t.sk_list.item(1).checkState() == Qt.CheckState.Unchecked, "the first sketch is ticked, the others are not")
ok(not (t.sk_list.item(0).flags() & Qt.ItemFlag.ItemIsUserCheckable) and "first sketch" in t.sk_list.item(0).text(), "the first sketch cannot be unticked")
ok(len(t.p["members"]) == 4 and not t.sk_view.isVisibleTo(t) and t.mtable.isColumnHidden(2), "one sketch: four members, no sketch chooser, no Sketch column")
ok(t.chk_frame.isChecked() and t.chk_frame.isEnabled(), "Place by the sketch planes is on")
bb = t.built.assembly().bounding_box()
ok(bb.size.Y < 60 and bb.size.Z > 700, f"the Front sketch stands upright in the 3D view ({bb.size.Y:.0f} deep, {bb.size.Z:.0f} high)")
t.chk_frame.setChecked(False)
settle()
bb = t.built.assembly().bounding_box()
ok(t.p["frame"] == "flat" and bb.size.Z < 60 and bb.size.Y > 700, f"unticked, it lies in the XY plane as a truss made before 3D ({bb.size.Y:.0f} in y, {bb.size.Z:.0f} in z)")
t.chk_frame.setChecked(True)
settle()
ok(t.p["frame"] == "sketch" and t.built.assembly().bounding_box().size.Z > 700, "ticked again, it stands on its plane")

it = t.sk_list.item(1)
it.setCheckState(Qt.CheckState.Checked)
settle()
ok(tc.project_more(t.p) == [back] and len(t.p["members"]) == 8, "ticking a sketch makes members of its four lines")
ok(t.sk_view.isVisibleTo(t) and t.sk_view.count() == 2 and not t.mtable.isColumnHidden(2), "the sketch chooser and the Sketch column appear")
ok(t.view_sid == back and set(t.canvas.lines) == {ln for ln, v in t.lines().items() if v["sid"] == back}, "the picture shows the sketch that was added, and only it")
ok(not t.chk_frame.isEnabled() and "+ 1 more" in t.lbl_sketch.text(), "a truss of several sketches is always on the planes")
names = {t.mtable.item(i, 2).text() for i in range(t.mtable.rowCount())}
ok(len(names) == 2, f"the Sketch column names the sketch of each member ({sorted(names)})")
first = t.p["members"][0]
t.select_member(first["id"])
settle()
ok(t.view_sid == front and set(t.canvas.lines) == {ln for ln, v in t.lines().items() if v["sid"] == front}, "selecting a member of the other sketch shows that sketch")
ok(not t.canvas.armed, "no click waits")
t.sk_view.setCurrentIndex(t.sk_view.findData(back))
settle()
ok(t.view_sid == back and all(v["sid"] == back for v in t.canvas.lines.values()), "the chooser changes the picture")
ok(len(t.built.members) == 4 and len(t.built.unprofiled) == 4 and "no profile yet" in t.msg.text(), f"the new members wait for a profile ({t.msg.text()})")
for m_ in t.p["members"]:
    m_["profile"] = t.p["profiles"][0]["id"]
t.refresh_all()
settle()
ok(len(t.built.members) == 8 and not t.built.errors, "given the profile, the 3D view has the members of both")
t.sk_list.item(2).setCheckState(Qt.CheckState.Checked)
settle()
for m_ in t.p["members"]:
    m_["profile"] = t.p["profiles"][0]["id"]
t.refresh_all()
settle()
ok(len(t.p["members"]) == 10 and len(t.built.members) == 10 and not t.built.errors and not t.built.warnings, f"the Top sketch makes the box ten members, no errors, no warnings ({t.built.warnings or 'none'})")
ASKED.clear()
t.sk_list.item(2).setCheckState(Qt.CheckState.Unchecked)
settle()
ok(len(t.p["members"]) == 8 and ASKED and "2 members" in ASKED[0], f"unticking asks first, and takes the members out ({ASKED[0] if ASKED else ''})")
t.save()
t2 = open_tab(folder)
ok(tc.project_more(t2.p) == [back] and t2.sk_view.count() == 2, "saved and opened again, the sketches are kept")
t2.deleteLater()
t.deleteLater()

# ------------------------------------------------------------------------------------------------------------------------------------ a corner of three: Miter Connect with Add member
d4 = pm.Document()
sx, lx = sketch(d4, {"base": "Top"}, [((0, 0), (500, 0)), ((0, 0), (0, 500))])
sz, lz = sketch(d4, {"base": "Front"}, [((0, 0), (0, 500))])
CORNER = d4.to_json()
folder = os.path.join(T, "corner.truss")
make(CORNER, sx, folder, more=[sz])
t = open_tab(folder)
src = t.src
kx, ky, kz = lx[0], lx[1], src.key(sz, lz[0])
mem = {m["line"]: m["id"] for m in t.p["members"]}
X, Y, Z = mem[kx], mem[ky], mem[kz]
t.select_member(X)
settle()
se = t.end_ed["start"]
ok(se.face.findData("top") >= 0 and se.face.findData("bottom") >= 0, "in a 3D truss a joint can be met on a member's top or bottom face")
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

# ------------------------------------------------------------------------------------------------------------------------------------ two members of two planes: fit warning and Square the sections
d6 = pm.Document()
sa, la = sketch(d6, {"base": "Top"}, [((0, 0), (600, 0))])
sb, lb = sketch(d6, {"base": "Right"}, [((0, 0), (600, 500))])
folder = os.path.join(T, "skew.truss")
p6 = make(d6.to_json(), sa, folder, more=[sb])
ids6 = {m["line"]: m["id"] for m in p6["members"]}
A6, B6 = ids6[la[0]], ids6[tc.source_of(p6).key(sb, lb[0])]
tc.set_end(p6, A6, "start", "miter", other=B6)
tc.set_end(p6, B6, "start", "miter", other=A6)
tc.save(p6, folder)
t = open_tab(folder)
t.select_member(A6)
settle()
se = t.end_ed["start"]
ok(t.built.warnings.get(A6) and "line up" in t.built.warnings[A6] and "line up" in se.result.text(), f"the joint warns that the faces do not line up ({t.built.warnings.get(A6, '')[:60]}...)")
ok(se.btn_fix.isVisibleTo(se), "and offers Square the sections to the corner")
se.btn_fix.click()
settle()
ok(not t.built.warnings and all(v > 99.5 for v in t.built.fit.values()), f"pressed: the faces fit ({[round(v) for v in t.built.fit.values()]} %), no warning")
ok(not se.btn_fix.isVisibleTo(se) and "Turned" in t.msg.text(), f"the button goes and the message says what was turned ({t.msg.text()})")
ok(float(t.mroll.text()) != 0.0 or tc.member(t.p, B6)["roll"] != 0.0, "the Turn field of the members changed")
t.deleteLater()

# ------------------------------------------------------------------------------------------------------------------------------------ a flat truss keeps its look
d8 = pm.Document()
s8, l8 = sketch(d8, {"base": "Top"}, [((0, 0), (1000, 0)), ((0, 0), (500, 300)), ((500, 300), (1000, 0))])
folder = os.path.join(T, "flat.truss")
p8 = make(d8.to_json(), s8, folder)
p8["frame"] = "flat"
tc.save(p8, folder)
t = open_tab(folder)
t.select_member(t.p["members"][0]["id"])
settle()
ok(not t.chk_frame.isChecked() and t.end_ed["end"].face.findData("top") < 0, "a flat truss: Place by the sketch planes is off and there is no Top face to choose")
ok(not t.sk_view.isVisibleTo(t) and t.mtable.isColumnHidden(2), "and no sketch chooser")
t.deleteLater()

shutil.rmtree(T, ignore_errors=True)
print("OK truss 3D window")
os._exit(0)
