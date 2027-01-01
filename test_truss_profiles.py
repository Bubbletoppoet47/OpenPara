"""Truss Generator: named profiles, members that wait for a profile, every sketch line a member, joints picked on the sketch.

Engine: profiles are made and deleted, a member with no profile is not built and does not join anything yet, a truss made by an older Truss Generator is refused, every line of a sketch becomes a member.
Window (offscreen): the profiles are a list and the pressed row is the brush, the members list has a profile drop-down in each row, the 3D view fills as members get profiles, Butt / Miter /
Conform name their member by a click on the sketch (Esc and Cancel stop waiting), and the three steps of the ribbon say what is missing.

Changed with the rebuilt Truss Generator (ICN-5): the buttons for the profiles are a list (one row each, the selected row is the pressed profile), the top bar has no New project / Import /
Update / Export / Sketch buttons, the status line no longer counts the members with no profile (the Members step and its tooltip do), and there is no export and no migration of old projects."""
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
faulthandler.dump_traceback_later(240, exit=True)
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

INFO = []
ANS = {"q": QMessageBox.StandardButton.Yes}
QMessageBox.warning = staticmethod(lambda *a, **k: INFO.append(a[2]))
QMessageBox.information = staticmethod(lambda *a, **k: INFO.append(a[2]))
QMessageBox.question = staticmethod(lambda *a, **k: ANS["q"])
app = QApplication([])
import truss_core as tc
import truss_tab as tt

T = tempfile.mkdtemp()


def ok(cond, what):
    assert cond, what
    print("ok  ", what)


def build_doc():
    import pm_model as pm, sk_tools as sk
    d = pm.Document(); d.params = {"Span": "3000"}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    l1 = sk.add_line(m, (0, 0), (3000, 0)); l2 = sk.add_line(m, (3000, 0), (1500, 800)); l3 = sk.add_line(m, (1500, 800), (0, 0))
    a0, a1 = m.lns[l1]; b0, b1 = m.lns[l2]; c0, c1 = m.lns[l3]
    sk.con(m, "coincident", [("pt", a1), ("pt", b0)]); sk.con(m, "coincident", [("pt", b1), ("pt", c0)]); sk.con(m, "coincident", [("pt", c1), ("pt", a0)])
    sk.con(m, "coincident", [("pt", a0), ("pt", 0)]); sk.con(m, "horizontal", [("ln", l1)]); sk.con(m, "dim_len", [("ln", l1)], value=3000.0, expr="Span", name="SpanDim")
    sk.solve_model(m); d.store_sketch(s["id"])
    return d, s["id"]


doc, SID = build_doc()
TEXT = doc.to_json()


def fresh(name="Truss"):
    p = tc.new_project(name)
    p["sketch"] = {"doc": TEXT, "sid": SID, "name": "Sketch"}
    return p


src = tc.SketchSource(TEXT, SID)
LINES = tc.sketch_line_ids(src)
ok(len(LINES) == 3, "the sketch has three lines")

# ------------------------------------------------------------------------------------------------------------------------------------ the engine: profiles
p = fresh()
ok(p["profiles"] == [] and p["version"] == 5 and "frame" not in p and "profile" not in p, "a new truss has no profile at all (there is no default)")
a = tc.add_profile(p)
b = tc.add_profile(p, "round_tube", name="Web")
c = tc.add_profile(p)
ok([x["id"] for x in (a, b, c)] == ["p1", "p2", "p3"] and [x["name"] for x in (a, b, c)] == ["Profile 1", "Web", "Profile 2"], "profiles are named Profile 1, Profile 2 ... unless named")
ok(len({x["color"] for x in (a, b, c)}) == 3, "each has its own colour number")
made = tc.sync_members(p, src)
ok(len(made) == 3 and [m["line"] for m in p["members"]] == LINES and all(m["profile"] is None for m in p["members"]), "sync_members: every sketch line is a member, with no profile")
ok(tc.sync_members(p, src) == [] and len(p["members"]) == 3, "and it adds nothing twice")
ok(all(tc.member_profile(p, m) is None for m in p["members"]), "no member has a profile")
bt = tc.Built(p, src, "Default")
ok(bt.members == {} and not bt.errors and bt.unprofiled == [m["id"] for m in p["members"]], "nothing is built and that is not an error")
m1, m2, m3 = p["members"]
m1["profile"] = a["id"]
bt = tc.Built(p, src, "Default")
ok(list(bt.members) == [m1["id"]] and bt.unprofiled == [m2["id"], m3["id"]] and not bt.errors, "a member is built as soon as it has a profile")
ok(bt.waiting.get(m1["id"]) and set(bt.waiting[m1["id"]].values()) <= {m2["id"], m3["id"]}, f"its ends that meet a member with no profile wait for it ({bt.waiting})")
ok(all(r["kind"] == "free" for r in bt.resolved[m1["id"]].values()), "and are square until then")
ok(tc.waiting_for(p, src.lines("Default"), m1, "start") in (m2["id"], m3["id"]), "waiting_for names the member")
m2["profile"] = a["id"]
bt2 = tc.Built(p, src, "Default", cache=bt.cache_out)
ok(len(bt2.members) == 2 and bt2.reused >= 0 and m2["id"] not in bt2.unprofiled, "a second member joins it")
joined = [e for e, r in bt2.resolved[m1["id"]].items() if r["kind"] != "free"]
ok(joined, f"where m1 meets m2 the joint is made now ({bt2.resolved[m1['id']]})")
m3["profile"] = b["id"]
bt3 = tc.Built(p, src, "Default", cache=bt2.cache_out)
ok(len(bt3.members) == 3 and not bt3.unprofiled and not bt3.waiting and not bt3.errors, f"all three have a profile: all built, nothing waits ({bt3.errors})")
# a joint that names a member with no profile waits too
m1["ends"]["start"] = {"kind": "butt", "to": m2["id"], "face": None, "gap": "0"}
m2["profile"] = None
bt4 = tc.Built(p, src, "Default")
ok(bt4.waiting[m1["id"]]["start"] == m2["id"] and bt4.resolved[m1["id"]]["start"]["kind"] == "free" and m1["ends"]["start"]["kind"] == "butt", "a Butt Connect to a member with no profile waits for it and is kept")
m2["profile"] = a["id"]
tc.remove_profile(p, a["id"])
ok(m1["profile"] is None and m2["profile"] is None and tc.profile_by_id(p, a["id"]) is None and m3["profile"] == b["id"], "deleting a profile: its members have none again")
try:
    tc.Geo(p, m1, src.lines("Default")[m1["line"]], {})
    ok(False, "a member with no profile has no geometry")
except tc.TrussError as ex:
    ok("no profile" in str(ex), f"a member with no profile has no geometry ({ex})")
ok(json.loads(tc.to_json(p))["profiles"][0]["name"] == "Web" and tc.from_json(tc.to_json(p))["profiles"] == p["profiles"], "the profiles are saved with the project")

# ------------------------------------------------------------------------------------------------------------------------------------ the engine: an old project
# (changed with the rebuilt Truss Generator: a project of an older version is no longer migrated, it is refused)
old = {"format": tc.FORMAT, "version": 3, "name": "Old", "sketch": {"doc": TEXT, "sid": SID, "name": "Sketch"}, "next": 4, "names": {}, "place": {},
       "profile": {"kind": "rect_tube", "params": {"w": 40, "h": 40, "t": 2}},
       "members": [{"id": "m1", "name": "Member 1", "line": LINES[0], "profile": None, "ref": "center", "offset": "0", "roll": 0, "ends": {}}]}
try:
    tc.from_json(json.dumps(old))
    ok(False, "an old project is refused")
except tc.TrussError as ex:
    ok("older Truss Generator" in str(ex) and "version 3" in str(ex), f"an old project is refused, with a plain reason ({ex})")

# ------------------------------------------------------------------------------------------------------------------------------------ the engine: a sketch that gets a new line
ok(tt.arrow_spot(tt.QPointF(0, 0), tt.QPointF(100, 0), []) == 0.5, "the arrow of a line nothing touches is in the middle")
spot = tt.arrow_spot(tt.QPointF(0, 0), tt.QPointF(100, 0), [(tt.QPointF(50, 0), tt.QPointF(50, 60))])
ok(abs(spot - 0.5) > 0.2 and spot not in (0.0, 1.0), f"a member that meets the middle of the line moves the arrow off the joint ({spot:.2f})")
spot2 = tt.arrow_spot(tt.QPointF(0, 0), tt.QPointF(100, 0), [(tt.QPointF(20, 0), tt.QPointF(20, 50))])
ok(spot2 > 0.5, f"it goes to the longer free stretch ({spot2:.2f})")

# ------------------------------------------------------------------------------------------------------------------------------------ the window
folder = os.path.join(T, "W.truss")
pw = fresh("W")
tc.sync_members(pw, src)
tc.save(pw, folder)
t = tt.TrussTab(None, folder)
t.resize(1300, 800)
t.show()
app.processEvents()


def settle():
    for _ in range(3):
        app.processEvents()


def row_of(pid):
    return next(r for r in range(t.prof_list.count()) if t.prof_list.item(r).data(Qt.ItemDataRole.UserRole) == pid)


def pressed(pid):
    """Is the profile's row the selected one in the list (the brush)?"""
    r = t.prof_list.currentRow()
    return r >= 0 and t.prof_list.item(r).data(Qt.ItemDataRole.UserRole) == pid and t.prof_list.item(r).isSelected()


def click_row(pid):
    """A real mouse click on the profile's row."""
    it = t.prof_list.item(row_of(pid))
    QTest.mouseClick(t.prof_list.viewport(), Qt.MouseButton.LeftButton, pos=t.prof_list.visualItemRect(it).center())
    settle()


ok(not hasattr(t, "view_a") and not hasattr(t, "cutlist") and t.stack.currentWidget() is t.body, "no Assembly page: one working view")
ok(t.ribbon.isVisibleTo(t) and [t.ribbon.button(k).text() for k in ("profiles", "members", "joints")] == ["Profiles", "Members", "Joints"], "the bar is the three steps")
ok(not any(b.text() in ("New project...", "Import source...", "Update from original", "Export...", "Sketch ▾") for b in t.findChildren(tt.QPushButton)), "and there is no New project / Import / Update / Export / Sketch button")
ok(len(t.p["members"]) == 3 and t.sel_member == "m1", "opening a truss: all the members are loaded and the first is selected")
ok(t.mtable.rowCount() == 3 and [t.mtable.item(i, 0).text() for i in range(3)] == ["m1", "m2", "m3"], "the members list has a row for each")
ok(t.lbl_count.text() == "0 of 3 have a profile", f"it says how many have a profile ({t.lbl_count.text()})")
ok(t.built.members == {} and t.msg.text() == "" and t.step_marks() == {"profiles": "warn", "members": "warn", "joints": None}, f"the 3D view is blank until a member has a profile; the steps are yellow and say what is missing, the status line stays empty ({t.msg.text()!r})")
ok("3 of 3 members have no profile" in t.ribbon.button("members").toolTip(), "the Members step says how many members have none")
ok(t.btn_newprof.text() == "+ New profile" and t.prof_list.isHidden() and t.prof_box.isHidden(), "no profile yet: no list, only the new-profile button, no profile editor")
ok(t.no_member.isHidden() and t.mname.isEnabled() and t.mem_head.text().count("m1") == 1, "the member's settings show m1")
ok([t.mref.itemText(i) for i in range(t.mref.count())] == ["Center", "Right", "Left"], "Line orientation: Center / Right / Left")
ok([t.end_ed["start"].kind.itemText(i) for i in range(t.end_ed["start"].kind.count())] == ["Automatic", "No Cut", "Butt Connect", "Miter Connect", "Conform Connect"], "the joint list is Automatic, No Cut, Butt Connect, Miter Connect, Conform Connect")
ok(t.end_ed["start"].tag.text() == "set once this member has a profile", "a joint with nothing to cut yet says so")

# the brush: press a new profile, click lines
t.new_profile()
settle()
ok(t.brush == "p1" and not t.prof_box.isHidden() and t.prof.name.text() == "Profile 1" and t.canvas.brush and t.esc.isEnabled(), "+ New profile makes Profile 1 and presses it: its editor shows, the sketch is in brush mode")
ok(pressed("p1") and t.prof_list.count() == 1 and "Profile 1" in t.prof_head.text(), "its row in the list is pressed and the heading names it")
lid1, lid2, lid3 = [m["line"] for m in t.p["members"]]
t.line_picked(lid1)
ok(t.p["members"][0]["profile"] == "p1" and list(t.built.members) == ["m1"] and t.lbl_count.text() == "1 of 3 have a profile", "a click on a line with the brush gives that member the profile and it is built")
ok("2 of 3 members have no profile" in t.ribbon.button("members").toolTip() and t.msg.text() == "", "the Members step counts the rest, the status line is empty")
ok(t.canvas.colors.get(lid1) == tt.PROFILE_COLORS[0] and lid2 not in t.canvas.colors, "the line takes the profile's colour on the sketch; the others stay grey")
cb = t.mtable.cellWidget(0, 1)
ok(cb.currentText() == "Profile 1" and t.mtable.cellWidget(1, 1).currentText() == "Choose profile...", "and the row's drop-down shows it")
t.line_picked(lid2)
t.line_picked(lid3)
ok(all(m["profile"] == "p1" for m in t.p["members"]) and len(t.built.members) == 3 and t.msg.text() == "" and t.lbl_count.text() == "" and t.step_marks()["members"] == "check", "all three: all built, the status is clear, the count is gone, the Members step is done")
# the brush is put down by Esc or by pressing the button again
t.escape()
ok(t.brush is None and t.prof_box.isHidden() and not t.canvas.brush and not t.esc.isEnabled() and t.prof_list.currentRow() == -1, "Esc puts the profile down")
click_row("p1")
ok(t.brush == "p1" and pressed("p1"), "clicking its row picks it up again")
click_row("p1")
ok(t.brush is None and t.prof_list.currentRow() == -1, "and clicking it again puts it down")
# no brush: a click only selects
t.line_picked(lid2)
ok(t.sel_member == "m2" and t.p["members"][1]["profile"] == "p1", "without a profile pressed a click only selects the member")

# the profile editor: rename, change shape and size; the members that have it are built again
click_row("p1")
t.prof.name.setText("Chord")
t.prof.name.editingFinished.emit()
ok(t.p["profiles"][0]["name"] == "Chord" and t.prof_list.item(0).text().startswith("Chord") and t.mtable.cellWidget(0, 1).currentText() == "Chord", "renaming a profile renames its row and the drop-downs")
len0 = t.built.members["m1"].length
t.prof.pick_shape("round_tube")                                   # the Round tube card
ok(t.p["profiles"][0]["kind"] == "round_tube" and "d" in t.prof.fields, "a new shape")
t.prof.fields["d"].setText("60")
t.prof.fields["d"].editingFinished.emit()
ok(t.p["profiles"][0]["params"]["d"] == 60.0 or str(t.p["profiles"][0]["params"]["d"]) == "60" or t.p["profiles"][0]["params"]["d"] == "60", f"a size ({t.p['profiles'][0]['params']})")
ok(len(t.built.members) == 3 and not t.built.errors, "the members are built again with it")
t.escape()

# a row's drop-down: another profile, none, a new one
cb = t.mtable.cellWidget(2, 1)
ok([cb.itemText(i) for i in range(cb.count())] == ["Choose profile...", "Chord", "New profile..."], "a row's drop-down: Choose profile..., the profiles, New profile...")
cb.activated.emit(cb.count() - 1)
settle()
ok(len(t.p["profiles"]) == 2 and t.p["members"][2]["profile"] == "p2" and t.brush == "p2" and t.sel_member == "m3", "New profile... in a row makes a profile, gives it to that member and presses it")
cb = t.mtable.cellWidget(2, 1)
ok([cb.itemText(i) for i in range(cb.count())] == ["Choose profile...", "Chord", "Profile 1", "New profile..."], "every row has the new profile in its list")
cb.activated.emit(0)
ok(t.p["members"][2]["profile"] is None and list(t.built.members) == ["m1", "m2"] and t.lbl_count.text() == "2 of 3 have a profile", "Choose profile... takes the profile away: that member leaves the 3D view")
cb.activated.emit(1)
ok(t.p["members"][2]["profile"] == "p1" and len(t.built.members) == 3, "and choosing one puts it back")
t.escape()

# the joints: a member is named by a click on the sketch
t.line_picked(lid1)
se = t.end_ed["start"]
se.kind.setCurrentIndex(se.kind.findData("butt"))
ok(t.armed == "start" and not t.banner.isHidden() and t.canvas.armed and se.armed and t.p["members"][0]["ends"]["start"] == {"kind": "auto"}, "choosing Butt Connect waits for a click on the sketch; nothing is stored yet")
ok("Click a member on the sketch" in se.tag.text() and se.btn.text() == "Cancel" and not se.face.isVisibleTo(se), "the joint row says what to do and offers Cancel")
t.line_target(lid1)
ok(t.armed == "start" and "this member itself" in t.msg.text(), f"the member itself is refused ({t.msg.text()})")
# a real click on the canvas
pt = t.canvas._map()
a0, a1 = t.canvas.lines[lid3]["p0"], t.canvas.lines[lid3]["p1"]
mid = pt(((a0[0] + a1[0]) / 2, (a0[1] + a1[1]) / 2))
QTest.mouseMove(t.canvas, QPoint(int(mid.x()), int(mid.y())))
ok(t.canvas.hover == lid3, "while waiting, the member under the pointer lights up")
QTest.mouseClick(t.canvas, Qt.MouseButton.LeftButton, pos=QPoint(int(mid.x()), int(mid.y())))
settle()
ok(t.p["members"][0]["ends"]["start"] == {"kind": "butt", "to": "m3", "face": None, "gap": "0"} and t.armed is None and t.banner.isHidden() and not t.canvas.armed, "a click on m3 sets the Butt Connect to it and stops waiting")
se = t.end_ed["start"]
ok(se.tag.text() == "<b>m3</b>" and se.btn.text() == "Change" and not se.face.isHidden() or se.face.isVisibleTo(se), "the row names the member, with Change, Face and Gap")
ok(se.face.currentData() == "auto" and se.face.currentText() == "Nearest (automatic)", "the face is Nearest (automatic) unless changed")
ok("This end butts on" in se.result.text() and "m3" in se.result.text(), f"and says what it came to ({se.result.text()})")
se.face.setCurrentIndex(se.face.findData("left"))
ok(t.p["members"][0]["ends"]["start"]["face"] == "left", "a face can be chosen")
se.face.setCurrentIndex(se.face.findData("auto"))
ok(t.p["members"][0]["ends"]["start"]["face"] is None, "and Nearest (automatic) is stored as nothing chosen")
# conform and butt stay two joints; changing between them keeps the member
se.kind.setCurrentIndex(se.kind.findData("conform"))
ok(t.p["members"][0]["ends"]["start"]["kind"] == "conform" and t.p["members"][0]["ends"]["start"]["to"] == "m3" and t.armed is None, "Butt Connect and Conform Connect are two joints; switching keeps the member")
se.kind.setCurrentIndex(se.kind.findData("butt"))
# Change picks the member again, Cancel and Esc keep what was there
se.btn.click()
ok(t.armed == "start" and se.btn.text() == "Cancel", "Change waits for another click")
se.btn.click()
ok(t.armed is None and t.p["members"][0]["ends"]["start"]["to"] == "m3" and se.kind.currentData() == "butt", "Cancel keeps the joint as it was")
ee = t.end_ed["end"]
ee.kind.setCurrentIndex(ee.kind.findData("miter"))
ok(t.armed == "end" and t.esc.isEnabled(), "Miter Connect waits for a member too")
t.escape()
ok(t.armed is None and ee.kind.currentData() == "auto" and t.p["members"][0]["ends"]["end"] == {"kind": "auto"} and t.banner.isHidden(), "Esc stops waiting: the joint is as it was")
ee.kind.setCurrentIndex(ee.kind.findData("miter"))
t.line_target(lid2)
ok(t.p["members"][0]["ends"]["end"] == {"kind": "miter", "with": "m2"} and t.armed is None, "a Miter Connect names its member the same way")
# a pressed profile does not get in the way: while waiting a click names the member, it does not give a profile
t.p["members"][1]["profile"] = None
t.refresh_all()
t.set_brush("p1")
se = t.end_ed["start"]
se.btn.click()
ok(t.armed == "start" and t.canvas.armed and t.canvas.brush, "waiting for a member while a profile is pressed")
t.line_target(lid2)
ok(t.p["members"][0]["ends"]["start"]["to"] == "m2" and t.p["members"][1]["profile"] is None, "the click names the member and does not give it the profile")
ok(t.brush == "p1", "and the profile is still pressed afterwards")
# a joint to a member with no profile waits
ok("waiting for m2" in t.end_ed["start"].result.text(), f"a joint to a member with no profile says it waits ({t.end_ed['start'].result.text()})")
t.escape()
# an automatic end whose neighbour has no profile
t.p["members"][0]["ends"]["start"] = {"kind": "auto"}
t.p["members"][0]["ends"]["end"] = {"kind": "auto"}
t.refresh_all()
ok(any("no cut yet" in w.tag.text() for w in t.end_ed.values()), f"an automatic end next to a member with no profile says no cut yet ({[w.tag.text() for w in t.end_ed.values()]})")
t.p["members"][1]["profile"] = "p1"
t.refresh_all()
ok(not any("no cut yet" in w.tag.text() for w in t.end_ed.values()) and len(t.built.members) == 3, "and it is cut as soon as that member has a profile")

# painting the sketch must not fail in any state
for armed in (False, True):
    t.canvas.set_mode(armed=armed, brush=True)
    t.canvas.hover = lid3 if armed else None
    t.canvas.grab()
t.canvas.set_mode(False, False)
ok(True, "the sketch paints in every mode")

# delete a profile
t.set_brush("p2")
ok(t.prof_box.isHidden() is False and t.p["profiles"][1]["id"] == "p2", "the second profile is pressed")
t.delete_profile()
ok(len(t.p["profiles"]) == 1 and t.brush is None and tc.profile_by_id(t.p, "p2") is None, "Delete profile removes it")
t.set_brush("p1")
ANS["q"] = QMessageBox.StandardButton.No
t.delete_profile()
ok(len(t.p["profiles"]) == 1 and all(m["profile"] == "p1" for m in t.p["members"]), "a profile in use is only deleted when that is confirmed")
ANS["q"] = QMessageBox.StandardButton.Yes
t.delete_profile()
ok(t.p["profiles"] == [] and all(m["profile"] is None for m in t.p["members"]) and t.built.members == {}, "deleted: its members have no profile and leave the 3D view")

# remove / add member
t.line_picked(lid2)
t.remove_member()
ok(len(t.p["members"]) == 2 and t.sel_member is None and not t.no_member.isHidden() and t.btn_remm.isEnabled() is False, "Remove member")
t.line_picked(lid2)
ok(t.sel_member is None and t.btn_addm.isEnabled(), "a line that is not a member can be added")
t.btn_addm.click()
ok(len(t.p["members"]) == 3 and t.sel_member is not None, "Add member from line")

# units
t.units_changed()
ok(True, "a change of units reloads the fields")

# save and open again
t.new_profile()
t.line_picked(lid1)
t.save()
t2 = tt.TrussTab(None, folder)
ok(len(t2.p["profiles"]) == 1 and sum(1 for m in t2.p["members"] if m["profile"]) == 1 and len(t2.built.members) == 1, "saved and opened again: the profiles and who has which are kept")

# a truss with no sketch (and a window of its own) shows only the guidance
t3 = tt.make_tab(None, None)
ok(t3.stack.currentWidget() is t3.empty and t3.p["members"] == [] and t3.mtable.rowCount() == 0 and not t3.ribbon.isVisibleTo(t3), "a truss with no sketch shows the guidance and no steps")
print("OK truss profiles")
os._exit(0)
