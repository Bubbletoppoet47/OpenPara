"""Visualize look groups (VIS-10): bodies that share one colour / metallic / roughness, so that changing one changes them all.
Part 1 is the rules (render_scene.py, no window); part 2 is the Appearance step of the Visualize window on a real assembly."""
import os, tempfile
_ud = os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()     # a fresh copy of the add-on from addons_src (the others are left out: no downloads)
open(os.path.join(_ud, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation"]}')
import addons
addons.NOT_RELEASED = ()
addons.startup()
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import copy, json
import numpy as np
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtTest import QTest
app = QApplication([])
MSGS = []
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
import material_look as ml
import pm_model as pm, sk_tools as sk, gpd_app
import render_scene as rs, render_studio as st

n_ok = 0


def ok(c, msg=""):
    global n_ok
    assert c, msg
    n_ok += 1


def close(a, b, t=1e-9):
    return abs(float(a) - float(b)) <= t


tmp = tempfile.mkdtemp()
TRI = (np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0.]]), np.array([[0, 0, 1.]] * 3), np.array([[0, 1, 2]]))


def fake(names, mats=None):
    """A render project over bodies with the given names (no solids: the rules do not look at them)."""
    bodies = [(n, None, (mats or {}).get(n, "Steel (generic)")) for n in names]
    return bodies, rs.new_project(bodies, [TRI] * len(bodies), "")


def members(p):
    return {g["name"]: list(g["members"]) for g in rs.groups(p)}


FENCE = [f"Truss Generator<1>/Member_{i}" for i in range(1, 11)] + ["Plastic_Plug_Round<1>", "Plastic_Plug_Round<2>", "Plastic_Plug_Round<2>[LocalLPattern21]"]

# ================================================================ 1. which bodies are copies of one part
ok(rs.part_key("Plug<2>") == "Plug" and rs.part_key("Plug") == "Plug" and rs.part_key("Plug<12>") == "Plug")
ok(rs.part_key("Plug<2>[LocalLPattern21]") == "Plug" and rs.part_key("Plug[Pat3]") == "Plug", "a pattern's tag is not part of the name")
ok(rs.part_key("Frame<1>/Rail<2>") == "Frame/Rail" and rs.part_key("Frame<2>/Rail<1>") == "Frame/Rail", "instance numbers of a sub-assembly do not matter")
ok(rs.part_key("A<1>/Rail<1>") != rs.part_key("B<1>/Rail<1>"), "a rail of another sub-assembly is another part")
ok(rs.part_base("Frame<1>/Rail<2>") == "Rail" and rs.part_base("Plug<3>") == "Plug" and rs.part_base("Member_1") == "Member_1")
ok(rs.part_key("Name <with> brackets<4>") == "Name <with> brackets", "only a trailing <number> is an instance")

# ================================================================ 2. the groups a project starts with: copies of one part, nothing else
ok(rs.auto_groups([(n, None, "x") for n in FENCE]) == [{"id": "G1", "name": "Plastic_Plug_Round", "members": FENCE[10:], "look": {}}],
   "the 3 plugs (2 and a pattern copy) are one group; the 10 members are 10 different parts")
ok(rs.auto_groups([("A<1>", None, "x")]) == [] and rs.auto_groups([]) == [], "one body is not a group")
two = rs.auto_groups([(n, None, "x") for n in ("A<1>/Plug<1>", "A<2>/Plug<1>", "B<1>/Plug<1>", "B<2>/Plug<1>")])
ok([g["name"] for g in two] == ["Plug", "Plug 2"] and [g["id"] for g in two] == ["G1", "G2"], two)
ok(rs.auto_groups([(n, None, "x") for n in FENCE], skip={FENCE[10]})[0]["members"] == FENCE[11:], "bodies named in skip stay out")
bodies, p = fake(FENCE)
ok(members(p) == {"Plastic_Plug_Round": FENCE[10:]} and p["look_seen"] == FENCE, "a new project starts with them")
ok(p["appearance"] == p["source_look"], "an empty group changes nothing on the screen")
ok(rs.group_map(p)[FENCE[10]] is rs.groups(p)[0] and FENCE[0] not in rs.group_map(p))

# ================================================================ 3. making a group: the first body's look goes to the others
ms = [f"Truss Generator<1>/Member_{i}" for i in range(1, 11)]
bodies, p = fake(FENCE, {FENCE[1]: "Brass"})
rs.set_override(p, ms[0], "color", [0.5, 0.2, 0.1]); rs.set_override(p, ms[0], "roughness", 0.8)
rs.set_override(p, ms[1], "metallic", 0.0)                         # a look of its own that the group will replace
gid = rs.make_group(p, ms)
ok(gid == "G2" and members(p)["Truss Generator"] == ms, "the name is the sub-assembly they share")
want = {"color": [0.5, 0.2, 0.1], "roughness": 0.8, "metallic": ml.look_of("Steel (generic)")["metallic"]}
ok(all(p["appearance"][n] == want for n in ms), "every member has the look the first one had (colour, metallic and roughness)")
ok(all(n not in p["look_over"] for n in ms), "what the members had of their own is gone")
ok(rs.group_by_id(p, gid)["look"] == want, rs.group_by_id(p, gid)["look"])
ok(p["appearance"][FENCE[10]] == p["source_look"][FENCE[10]], "bodies outside the group are as they were")
ok(rs.make_group(p, [ms[0]]) is None and rs.make_group(p, []) is None and rs.make_group(p, [ms[0], ms[0]]) is None, "two bodies at least")
ok(rs.make_group(p, ["nothing", ms[0]]) is None, "a name that is not a body is left out")
ok(rs.make_group(p, [ms[0], ms[1]], name="Rails") is not None and "Rails" in members(p), "a name can be given")
# default names: the part when all are copies, the shared sub-assembly, else Group; names stay different
b2, p2 = fake(["A", "B", "C", "D"])
g1 = rs.make_group(p2, ["A", "B"]); g2 = rs.make_group(p2, ["C", "D"])
ok([g["name"] for g in rs.groups(p2)] == ["Group", "Group 2"] and g1 == "G1" and g2 == "G2")
b3, p3 = fake(["Plug<1>", "Plug<2>"] * 1)
ok(members(p3) == {"Plug": ["Plug<1>", "Plug<2>"]} and rs.make_group(p3, ["Plug<2>", "Plug<1>"]) == "G1" and members(p3) == {"Plug": ["Plug<2>", "Plug<1>"]},
   "the copies start as a group; making a group of the same two puts the old one away, not beside it")

# ================================================================ 4. changing one member changes the group
bodies, p = fake(FENCE)
rs.make_group(p, ms)
rs.set_override(p, ms[7], "color", [0, 0, 1])
ok(all(p["appearance"][n]["color"] == [0, 0, 1] for n in ms), "set on one, every member follows")
ok(p["look_over"] == {} and rs.group_by_id(p, "G2")["look"]["color"] == [0, 0, 1], "it is the group that holds it")
ok(rs.overridden(p, ms[3]) == ["color", "metallic", "roughness"], rs.overridden(p, ms[3]))
rs.set_override(p, ms[2], "metallic", 0.3)
ok(all(close(p["appearance"][n]["metallic"], 0.3) for n in ms) and p["appearance"][FENCE[10]]["metallic"] != 0.3)
ok(not rs.set_override(p, ms[2], "metallic", "x") and not rs.set_override(p, ms[2], "shine", 1), "nonsense is ignored for a group too")
rs.clear_override(p, ms[5], "metallic")
ok(all(p["appearance"][n]["metallic"] == p["source_look"][n]["metallic"] for n in ms) and rs.overridden(p, ms[0]) == ["color", "roughness"], "one key back to the parts' own")
rs.clear_override(p, ms[1])
ok(all(p["appearance"][n] == p["source_look"][n] for n in ms) and members(p)["Truss Generator"] == ms, "all back to the parts' own, still a group")
ok(rs.overridden(p, ms[0]) == [] and rs.overridden(p, FENCE[11]) == [], "nothing set")
# a key the group does not set comes from each body's own part (bodies of different materials)
bodies, p = fake(["A", "B"], {"A": "Brass", "B": "ABS plastic"})
rs.make_group(p, ["A", "B"]); rs.clear_override(p, "A")
rs.set_override(p, "A", "color", [1, 0, 0])
ok(p["appearance"]["A"]["color"] == p["appearance"]["B"]["color"] == [1, 0, 0] and p["appearance"]["A"]["metallic"] == 1.0 and p["appearance"]["B"]["metallic"] == 0.0,
   "colour is shared, metallic stays each one's own")
# a stale look of its own on a member (a file edited by hand) never hides the group's look
p["look_over"]["B"] = {"color": [0, 1, 0]}
rs.refresh_appearance(p)
ok(p["appearance"]["B"]["color"] == [1, 0, 0], "the group's look is drawn")

# ================================================================ 5. adding, taking out, taking apart
bodies, p = fake(["A", "B", "C", "D", "E"])
rs.set_override(p, "C", "color", [0, 1, 0])
g = rs.make_group(p, ["A", "B"])
rs.set_override(p, "A", "color", [1, 0, 0])
ok(rs.add_to_group(p, g, ["C", "D"]) and members(p)["Group"] == ["A", "B", "C", "D"], "added in the order given")
ok(all(p["appearance"][n]["color"] == [1, 0, 0] for n in "ABCD") and "C" not in p["look_over"], "they take the group's look; C's own colour is gone")
ok(rs.add_to_group(p, g, ["C", "E", "nothing"]) and members(p)["Group"] == ["A", "B", "C", "D", "E"], "one that is in it already, or is not a body, changes nothing")
ok(not rs.add_to_group(p, "G99", ["E"]), "a group that is not there")
rs.set_override(p, "A", "metallic", 0.25)
ok(rs.take_out(p, ["B", "E"]) == 2 and members(p)["Group"] == ["A", "C", "D"], "two taken out")
ok(p["look_over"]["B"]["color"] == [1, 0, 0] and close(p["look_over"]["B"]["metallic"], 0.25) and set(p["look_over"]["B"]) == {"color", "metallic", "roughness"}
   and p["look_over"]["E"] == p["look_over"]["B"], "each keeps the look it had (what the group had set)")
ok(p["appearance"]["B"]["color"] == [1, 0, 0] and close(p["appearance"]["B"]["metallic"], 0.25), "…on the screen too")
rs.set_override(p, "B", "color", [0, 0, 1])
ok(p["appearance"]["A"]["color"] == [1, 0, 0] and p["appearance"]["C"]["color"] == [1, 0, 0] and p["appearance"]["B"]["color"] == [0, 0, 1], "B is on its own now")
ok(rs.take_out(p, ["B", "nothing"]) == 0, "a body in no group: nothing to do")
ok(rs.take_out(p, ["A"]) == 1 and members(p) == {"Group": ["C", "D"]}, "down to two")
ok(rs.take_out(p, ["C"]) == 1 and rs.groups(p) == [], "a group of one is not a group: it is taken apart")
ok(all(p["appearance"][n]["color"] == [1, 0, 0] and close(p["appearance"][n]["metallic"], 0.25) for n in "ACD"), "C, D and A all keep the look")
# moving a body from one group to another
bodies, p = fake(["A", "B", "C", "D", "E", "F"])
g1 = rs.make_group(p, ["A", "B", "C"]); rs.set_override(p, "A", "color", [1, 0, 0])
g2 = rs.make_group(p, ["D", "E"]); rs.set_override(p, "D", "color", [0, 1, 0])
rs.add_to_group(p, g2, ["C"])
ok(members(p) == {"Group": ["A", "B"], "Group 2": ["D", "E", "C"]} and p["appearance"]["C"]["color"] == [0, 1, 0], "C left the first group for the second")
rs.make_group(p, ["B", "D"], name="New")
ok(members(p) == {"New": ["B", "D"], "Group 2": ["E", "C"]} and rs.group_by_id(p, g1) is None, "a group that is left with one body is gone, its last body keeps the look")
ok(p["appearance"]["A"]["color"] == [1, 0, 0] and p["appearance"]["B"]["color"] == [1, 0, 0] and p["appearance"]["D"]["color"] == [1, 0, 0], "New took B's look (the first)")
ok(rs.dissolve(p, "G2") and len(rs.groups(p)) == 1 and not rs.dissolve(p, "G99"))
ok(rs.dissolve(p, "G3") and rs.groups(p) == [])
ok(p["appearance"]["C"]["color"] == [0, 1, 0] and p["appearance"]["E"]["color"] == [0, 1, 0] and p["appearance"]["B"]["color"] == [1, 0, 0], "taken apart: every body keeps its look")
ok(rs.rename_group(p, "nope", "x") is False)
bodies, p = fake(["A", "B"]); gid = rs.make_group(p, ["A", "B"])
ok(rs.rename_group(p, gid, "  Cedar  ") and rs.groups(p)[0]["name"] == "Cedar" and not rs.rename_group(p, gid, "   "), "renamed; an empty name is refused")

# ================================================================ 6. the same model read again (Update from original, a configuration, a saved project)
def reread(old, names, mats=None):
    new_bodies, new = fake(names, mats)
    rs.carry_looks(new, old, new_bodies)
    return new
bodies, p = fake(FENCE)
rs.make_group(p, ms); rs.set_override(p, ms[0], "color", [0.4, 0.1, 0.1])
rs.set_override(p, FENCE[10], "metallic", 0.45)                    # the plugs' group
q = reread(copy.deepcopy(p), FENCE)
ok(members(q) == members(p) and q["look_seen"] == FENCE, "the groups come through")
ok(all(q["appearance"][n]["color"] == [0.4, 0.1, 0.1] for n in ms) and close(q["appearance"][FENCE[11]]["metallic"], 0.45), "…with their looks")
ok(q["look_over"] == {}, "members have no look of their own")
q = json.loads(json.dumps(q)); ok(q == json.loads(json.dumps(q)))
# a body is gone (another configuration): it waits in its group
gone = [n for n in FENCE if n != ms[3]]
q = reread(copy.deepcopy(p), gone)
ok(members(q)["Truss Generator"] == ms, "still a member")
ok(ms[3] not in q["appearance"] and q["appearance"][ms[0]]["color"] == [0.4, 0.1, 0.1])
q2 = reread(copy.deepcopy(q), FENCE)
ok(q2["appearance"][ms[3]]["color"] == [0.4, 0.1, 0.1], "and when it is back it has the group's look")
# a new copy of a part joins the group of its copies
more = FENCE + ["Plastic_Plug_Round<3>"]
q = reread(copy.deepcopy(p), more)
ok(q["look_groups"][0]["members"][-1] == "Plastic_Plug_Round<3>" or "Plastic_Plug_Round<3>" in members(q)["Plastic_Plug_Round"], members(q))
ok(close(q["appearance"]["Plastic_Plug_Round<3>"]["metallic"], 0.45), "it has the group's look at once")
# a new body with no copy is on its own; two new copies make a group; one new copy of an old loose body makes one too
q = reread(copy.deepcopy(p), FENCE + ["Hinge<1>"])
ok("Hinge<1>" not in rs.group_map(q))
q = reread(copy.deepcopy(p), FENCE + ["Hinge<1>", "Hinge<2>"])
ok(members(q)["Hinge"] == ["Hinge<1>", "Hinge<2>"] and q["look_groups"][-1]["look"] == {}, "two new copies: a group")
bodies, p1 = fake(["Cap<1>", "Pin"])
q = reread(copy.deepcopy(p1), ["Cap<1>", "Pin", "Cap<2>"])
ok(members(q) == {"Cap": ["Cap<1>", "Cap<2>"]}, "a new copy of a body that was on its own: they form a group")
# a body that was taken out on purpose does not go back by itself
bodies, p = fake(FENCE)
rs.take_out(p, ["Plastic_Plug_Round<1>"])
ok(members(p) == {"Plastic_Plug_Round": FENCE[11:]}, "two left: still a group")
rs.take_out(p, [FENCE[11]])
ok(rs.groups(p) == [], "…the group is gone")
q = reread(copy.deepcopy(p), FENCE)
ok(rs.groups(q) == [] and members(q) == {}, "all seen before: none of them is grouped again")
q = reread(copy.deepcopy(p), FENCE + ["Plastic_Plug_Round<4>"])
ok(members(q) == {"Plastic_Plug_Round": FENCE[10:] + ["Plastic_Plug_Round<4>"]}, "a new copy of bodies that are all on their own, with nothing set on them: they form a group (nothing changes on the screen)")
ok(q["appearance"] == q["source_look"])
# a project saved before look groups existed: the copies start in a group, a body with a look of its own stays out
old = {"source_look": {}, "look_over": {FENCE[10]: {"color": [1, 0, 0]}}, "appearance": {}}
q = reread(old, FENCE)
ok(members(q) == {"Plastic_Plug_Round": FENCE[11:]}, "Plug<1> has a look of its own: it stays out")
ok(q["look_over"][FENCE[10]] == {"color": [1, 0, 0]} and q["appearance"][FENCE[10]]["color"] == [1, 0, 0])
old = {"appearance": {FENCE[11]: dict(ml.look_of("Steel (generic)"), roughness=0.77)}}             # from before look_over: whole looks
q = reread(old, FENCE)
ok(FENCE[11] not in rs.group_map(q) and close(q["appearance"][FENCE[11]]["roughness"], 0.77), "…and so does one whose whole look differs from its material's")
b0, fresh = fake(FENCE); fresh["look_groups"] = []
rs.carry_looks(fresh, {}, b0)
ok(members(fresh) == {"Plastic_Plug_Round": FENCE[10:]}, "an old project with no looks at all: the copies are grouped")

# ================================================================ 7. what is rendered: the appearance, groups included
bodies, p = fake(["A", "B", "C"])
rs.make_group(p, ["A", "B"]); rs.set_override(p, "A", "color", [0.2, 0.4, 0.6]); rs.set_override(p, "A", "roughness", 0.9)
sc = rs.scene_for_render(p, bodies, [TRI] * 3, os.path.join(tmp, "scene"))
by = {b["name"]: b for b in sc["bodies"]}
ok(by["A"]["color"] == by["B"]["color"] == [0.2, 0.4, 0.6] and close(by["B"]["roughness"], 0.9) and by["C"]["color"] != [0.2, 0.4, 0.6], "the render scene has the group's look")

# ================================================================ 8. the Visualize window: the Appearance step on a real assembly
def make_part(name, rect, depth, material=None):
    d = pm.Document()
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    sk.add_rect_corner(m, rect[0], rect[1]); sk.solve_model(m); d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth=str(depth))); d.rebuild()
    if material:
        d.material = {"name": material, "density": 7800}
    p = os.path.join(tmp, name); open(p, "w").write(d.to_json()); return p


rail = make_part("rail.gpd", ((0, 0), (80, 10)), 10, "Steel")
post = make_part("post.gpd", ((0, 0), (10, 10)), 60, "Steel")
plug = make_part("plug.gpd", ((0, 0), (6, 6)), 6, "ABS plastic")
longname = "a_very_long_part_name_" + "x" * 90 + ".gpd"
lng = make_part(longname, ((0, 0), (10, 10)), 5, "Steel")
sh = gpd_app.AppShell([])
aw = sh.new_assembly(); aw.insert_files([rail, rail, post, plug, lng])
w = st.RenderStudio(shell=sh, src_widget=aw); sh.add_tab(w)
for _ in range(6):
    app.processEvents()
names = [b[0] for b in w.bodies]
ok(len(names) == 5 and names[0].startswith("rail") and names[1].startswith("rail"), names)
asked = []
orig_want = w.want_redraw
w.want_redraw = lambda kind="scene": (asked.append(kind), orig_want(kind))[1]
w.show_step("appearance")
ok(members(w.proj) == {"rail": names[:2]}, "the two rails start as a group")
ok(w.app_list.count() == 5 and [w.app_list.item(i).data(0x0100) for i in range(5)] == names, "every body is in the list")
ok("[rail]" in w.app_list.item(0).text() and "[rail]" in w.app_list.item(1).text() and "[" not in w.app_list.item(2).text(), "the list says which group")
ok(w.app_ctrl[names[0]] is w.app_ctrl[names[1]] and w.app_ctrl[names[2]] is not w.app_ctrl[names[3]], "one set of boxes for the group, one for each other body")
ok("ungroup" in w.app_ctrl[names[0]] and "ungroup" not in w.app_ctrl[names[2]])
ok(not w.b_link.isEnabled() and not w.b_out.isEnabled() and not w.b_add.isEnabled(), "nothing selected: nothing to do")
# change the group's look through its own boxes
ctl = w.app_ctrl[names[0]]
asked.clear()
ctl["metallic"].setValue(0.35)
ok(all(close(w.proj["appearance"][n]["metallic"], 0.35) for n in names[:2]) and close(w.proj["appearance"][names[2]]["metallic"], 1.0), "one box, both rails")
ok("scene" in asked, "the 3D view is asked to draw everything again")
ok(rs.overridden(w.proj, names[1]) == ["metallic"] and "Set for the group: metallic" in ctl["reset"].toolTip(), ctl["reset"].toolTip())
rs.set_override(w.proj, names[0], "color", [0.1, 0.5, 0.2]); w.fill_appearance()                 # what the colour button does
ok(w.proj["appearance"][names[1]]["color"] == [0.1, 0.5, 0.2] and rs.overridden(w.proj, names[0]) == ["color", "metallic"])
ctl = w.app_ctrl[names[0]]
ctl["reset"].click()
ok(w.proj["appearance"][names[0]] == w.proj["source_look"][names[0]] and members(w.proj) == {"rail": names[:2]}, "Restore original: the parts' own looks, still a group")
# link the post and the plug: pick them in the list, then Link selected
def pick(*ns):
    w.app_list.clearSelection()
    for i in range(w.app_list.count()):
        if w.app_list.item(i).data(0x0100) in ns:
            w.app_list.item(i).setSelected(True)
    app.processEvents()
pick(names[2])
ok(not w.b_link.isEnabled() and w.b_add.isEnabled() and not w.b_out.isEnabled(), "one body picked: it can be added to a group")
pick(names[2], names[3])
ok(w.b_link.isEnabled(), "two picked: Link")
rs.set_override(w.proj, names[2], "color", [0.9, 0.1, 0.1]); w.fill_appearance(); pick(names[2], names[3])
asked.clear()
w.b_link.click()
ok(members(w.proj) == {"rail": names[:2], "Group": names[2:4]}, members(w.proj))
ok(w.proj["appearance"][names[3]]["color"] == [0.9, 0.1, 0.1], "the plug took the post's look (the first one picked)")
ok("scene" in asked and w.app_selected() == [names[2], names[3]], "drawn again; the two are still picked")
ok(w.app_ctrl[names[2]] is w.app_ctrl[names[3]])
ok(w.app_focus is not None and w.app_focus in w.app_boxes, "the panel is to scroll to the new group's boxes")
QTest.qWait(80)
ok(w.app_focus is None, "…and has been told to")
# Add to group: the menu lists the groups
acts = [a.text() for a in w.b_add.menu().actions()]
ok(acts == ["rail", "Group"], acts)
pick(names[4])
w.b_add.menu().actions()[1].trigger()
ok(members(w.proj)["Group"] == names[2:5] and w.proj["appearance"][names[4]]["color"] == [0.9, 0.1, 0.1], "added through the menu")
# Take out
pick(names[4])
ok(w.b_out.isEnabled())
w.b_out.click()
ok(members(w.proj)["Group"] == names[2:4] and w.proj["look_over"][names[4]]["color"] == [0.9, 0.1, 0.1], "taken out, keeps the colour")
w.app_ctrl[names[4]]["metallic"].setValue(0.1)
ok(close(w.proj["appearance"][names[2]]["metallic"], 1.0) or w.proj["appearance"][names[2]]["metallic"] != 0.1, "it is on its own: the others do not follow")
# rename
gname = [x for x in w.app_host.findChildren(st.QLineEdit) if x.text() == "Group"][0]
gname.setText("Posts"); gname.editingFinished.emit()
ok(members(w.proj) == {"rail": names[:2], "Posts": names[2:4]} and "[Posts]" in w.app_list.item(2).text(), "renamed, and the list says so")
# the search box
w.app_find.setText("rail")
shown = [i for i in range(w.app_list.count()) if not w.app_list.item(i).isHidden()]
ok(shown == [0, 1], shown)
w.app_list.selectAll(); app.processEvents()
ok(w.app_selected() == names[:2], "a body the search hides is never taken, even when everything was selected")
w.app_list.clearSelection(); w.app_select_shown()
ok(w.app_selected() == names[:2], "Select shown")
w.app_find.setText("")
ok(not any(w.app_list.item(i).isHidden() for i in range(5)))
# Ungroup
ung = w.app_ctrl[names[2]]["ungroup"]
asked.clear(); ung.click()
ok(rs.groups(w.proj)[0]["name"] == "rail" and len(rs.groups(w.proj)) == 1 and w.proj["appearance"][names[3]]["color"] == [0.9, 0.1, 0.1] and "scene" in asked, "taken apart, every body keeps its look")
ok(len(set(id(w.app_ctrl[n]) for n in names)) == 4, "a box for each of the 4 other bodies")
# the panel does not get wide with a long part name (the title wraps, the list elides)
sh.resize(1500, 900); sh.show(); w.show_step("appearance")
QTest.qWait(500)
pg = w.steps.pages["appearance"]
others = max(p_.minimumSizeHint().width() for k, p_ in w.steps.pages.items() if k != "appearance")
ok(pg.minimumSizeHint().width() <= others, "the Appearance page asks for %d px with a %d-character part name; the widest of the others %d" % (pg.minimumSizeHint().width(), len(names[4]), others))
ok(w.props_host.minimumSizeHint().width() <= others + 4, "so the panel is not made wider by the names")
ok(w.app_list.horizontalScrollBarPolicy() == st.Qt.ScrollBarPolicy.ScrollBarAlwaysOff and not w.app_list.wordWrap())

# ---- saved, closed and opened again
pick(names[2], names[3]); w.b_link.click(); rs.rename_group(w.proj, rs.groups(w.proj)[-1]["id"], "Posts")
ctl = w.app_ctrl[names[2]]; ctl["roughness"].setValue(0.66)
fd = os.path.join(tmp, "fence.gpv")
st.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (fd, ""))
ok(w.save_project() and os.path.isfile(os.path.join(fd, "visualize.json")))
saved = json.load(open(os.path.join(fd, "visualize.json")))
ok([g["name"] for g in saved["look_groups"]] == ["rail", "Posts"] and saved["look_groups"][1]["look"]["roughness"] == 0.66 and saved["look_seen"] == names, saved["look_groups"])
w2 = st.RenderStudio(); w2.open_any(fd)
for _ in range(4):
    app.processEvents()
ok(members(w2.proj) == members(w.proj) and close(w2.proj["appearance"][names[3]]["roughness"], 0.66), "the groups and their looks come back")
ok(w2.app_ctrl[names[2]] is w2.app_ctrl[names[3]] and "[Posts]" in w2.app_list.item(2).text())
# a project from before look groups: the copies are grouped when it is opened, nothing changes on the screen
for k in ("look_groups", "look_seen"):
    saved.pop(k)
saved["look_over"] = {}
json.dump(saved, open(os.path.join(fd, "visualize.json"), "w"))
w3 = st.RenderStudio(); w3.open_any(fd)
ok(members(w3.proj) == {"rail": names[:2]} and w3.proj["look_seen"] == names, members(w3.proj))
ok(w3.proj["appearance"] == w3.proj["source_look"], "nothing changed on the screen")
# Update from original: a third rail is added to the assembly and joins the rail group
rs.set_override(w.proj, names[0], "color", [0.3, 0.3, 0.9]); w.fill_appearance()
aw.insert_files([rail])
w.src_tab = aw
w.refresh_model()
for _ in range(4):
    app.processEvents()
n2 = [b[0] for b in w.bodies]
ok(len(n2) == 6 and members(w.proj)["rail"] == names[:2] + [n for n in n2 if n not in names], members(w.proj))
new = [n for n in n2 if n not in names][0]
ok(w.proj["appearance"][new]["color"] == [0.3, 0.3, 0.9], "the new copy has the group's colour")
ok(w.app_ctrl[new] is w.app_ctrl[names[0]], "…and is in the group's boxes")
w.shutdown(); w2.shutdown(); w3.shutdown()
print("visualize groups OK:", n_ok, "checks")
