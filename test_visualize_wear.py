"""Surface wear (rust, worn paint) as a look setting of Visualize (VIS-6): the rules in material_look.py and render_scene.py (no window), then the Appearance
step of the Visualize window on a real assembly.  The wear itself is made by render_wear.py (test_render_wear.py)."""
import os, tempfile
_ud = os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()     # a fresh copy of the add-on from addons_src (the others are left out: no downloads)
open(os.path.join(_ud, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation"]}')
import addons
addons.NOT_RELEASED = ()
addons.startup()
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import json
import numpy as np
from PyQt6.QtWidgets import QApplication, QMessageBox, QDoubleSpinBox, QSlider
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


tmp = tempfile.mkdtemp()
TRI = (np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0.]]), np.array([[0, 0, 1.]] * 3), np.array([[0, 1, 2]]))


def fake(names, mats=None):
    bodies = [(n, None, (mats or {}).get(n, "Steel (generic)")) for n in names]
    return bodies, rs.new_project(bodies, [TRI] * len(bodies), "")


# ================================================================ 1. the wear as a value
ok(ml.wear(None) is None and ml.wear("rust") is None and ml.wear({}) is None and ml.wear({"kind": "moss"}) is None and ml.wear({"kind": "none"}) is None)
ok(ml.wear({"kind": "rust"}) == {"kind": "rust", "amount": 0.35, "scale": 1.0, "seed": 1, "edge": 1.0}, "a kind alone takes the usual numbers")
ok(ml.wear({"kind": "paint", "amount": 7, "scale": 0, "seed": "12", "edge": -3}) == {"kind": "paint", "amount": 1.0, "scale": 0.25, "seed": 12, "edge": 0.0})
ok(ml.wear({"kind": "rust", "amount": "abc", "seed": 1e9})["amount"] == 0.35 and ml.wear({"kind": "rust", "seed": 1e9})["seed"] == 9999)
w1 = {"kind": "rust", "amount": 0.5}
c = ml.combine({"metallic": 0.1}, {"wear": w1}, {"roughness": 0.4}, None)
ok(c == {"metallic": 0.1, "wear": w1, "roughness": 0.4} and c["wear"] is not w1, "combine carries the wear (a copy)")
ok(ml.combine({"wear": {"kind": "rust"}}, {"wear": {"kind": "paint"}})["wear"] == {"kind": "paint"}, "the later one wins")
ok(ml.explicit({"wear": {"kind": "rust", "amount": 1}, "color": [1, 0, 0]}) == {"color": [1.0, 0.0, 0.0]}, "a part's Display tab does not set wear")
ok("wear" not in ml.look_of("steel") and ml.KEYS == ("color", "roughness", "metallic") and ml.ALL_KEYS == ml.KEYS + ("wear",))

# ================================================================ 2. in a project
names = ["Rail<1>", "Rail<2>", "Post<1>"]
bodies, p = fake(names)
ok(rs.wear_of(p, "Post<1>") is None and "wear" not in p["appearance"]["Post<1>"], "none to begin with")
ok(not rs.set_override(p, "Post<1>", "wear", {"kind": "moss"}) and not rs.set_override(p, "Post<1>", "wear", None) and not rs.set_override(p, "Post<1>", "wear", "rust"), "not valid: ignored")
ok(not rs.set_wear_field(p, "Post<1>", "kind", "none") and not rs.set_wear_field(p, "Post<1>", "amount", 0.5), "nothing to change when there is no wear")
ok(rs.set_wear_field(p, "Post<1>", "kind", "rust") and rs.wear_of(p, "Post<1>") == ml.WEAR_DEFAULT, rs.wear_of(p, "Post<1>"))
ok(rs.overridden(p, "Post<1>") == ["wear"] and p["look_over"]["Post<1>"]["wear"]["kind"] == "rust")
ok(rs.set_wear_field(p, "Post<1>", "amount", 0.8) and rs.wear_of(p, "Post<1>")["amount"] == 0.8)
ok(not rs.set_wear_field(p, "Post<1>", "amount", 0.8), "the same value is not a change")
ok(rs.set_wear_field(p, "Post<1>", "amount", 9) and rs.wear_of(p, "Post<1>")["amount"] == 1.0, "clamped")
ok(rs.set_wear_field(p, "Post<1>", "seed", 5) and rs.set_wear_field(p, "Post<1>", "scale", 2) and rs.set_wear_field(p, "Post<1>", "edge", 2.5))
ok(rs.set_wear_field(p, "Post<1>", "kind", "paint") and rs.wear_of(p, "Post<1>") == {"kind": "paint", "amount": 1.0, "scale": 2.0, "seed": 5, "edge": 2.5}, "another kind keeps the numbers")
ok(not rs.set_wear_field(p, "Post<1>", "kind", "paint") and not rs.set_wear_field(p, "Post<1>", "kind", "moss") and not rs.set_wear_field(p, "Post<1>", "colour", 1))
rs.set_override(p, "Post<1>", "metallic", 0.3)
ok(rs.overridden(p, "Post<1>") == ["metallic", "wear"], "wear is named after the look numbers")
rs.clear_override(p, "Post<1>", "wear")
ok(rs.wear_of(p, "Post<1>") is None and rs.overridden(p, "Post<1>") == ["metallic"], "taken away on its own")
rs.set_wear_field(p, "Post<1>", "kind", "rust")
ok(rs.set_wear_field(p, "Post<1>", "kind", "none") and rs.wear_of(p, "Post<1>") is None, "'none' takes it away")
rs.set_wear_field(p, "Post<1>", "kind", "rust")
rs.clear_override(p, "Post<1>")
ok(rs.wear_of(p, "Post<1>") is None and rs.overridden(p, "Post<1>") == [], "Restore original takes the wear too")
# the old look-of-a-project conversion knows nothing of wear and must not trip over it
old = {"Post<1>": {"color": [0.1, 0.2, 0.3], "roughness": 0.5, "metallic": 0.5, "wear": {"kind": "rust", "amount": 0.5}}}
ok("wear" not in rs.legacy_overrides(old, [("Post<1>", None, "Steel (generic)")]).get("Post<1>", {}))

# a look group wears as one; making a group takes the first body's wear
bodies, p = fake(names)
rs.set_wear_field(p, "Rail<1>", "kind", "paint"); rs.set_wear_field(p, "Rail<1>", "amount", 0.6)
gid = rs.make_group(p, ["Rail<1>", "Rail<2>"])
ok(rs.wear_of(p, "Rail<2>") == rs.wear_of(p, "Rail<1>") and rs.wear_of(p, "Rail<2>")["amount"] == 0.6, "the group took the first body's wear")
ok(rs.groups(p)[0]["look"]["wear"] is not p["look_over"].get("Rail<1>", {}).get("wear"), "a copy")
ok(rs.set_wear_field(p, "Rail<2>", "amount", 0.2) and rs.wear_of(p, "Rail<1>")["amount"] == 0.2, "changing one member changes the group")
ok(rs.overridden(p, "Rail<1>")[-1] == "wear", rs.overridden(p, "Rail<1>"))
ok(rs.set_wear_field(p, "Rail<1>", "kind", "none") and rs.wear_of(p, "Rail<2>") is None, "…and so does taking it away")
rs.set_wear_field(p, "Rail<1>", "kind", "rust")
rs.take_out(p, ["Rail<2>"])
ok(rs.wear_of(p, "Rail<2>") is not None and rs.wear_of(p, "Rail<2>") == rs.wear_of(p, "Rail<1>"), "taken out of its group a body keeps the look it had")
rs.set_wear_field(p, "Rail<2>", "amount", 0.9)
ok(rs.wear_of(p, "Rail<1>")["amount"] != 0.9, "on its own now")

# saved and read again
bodies, p = fake(names)
rs.set_wear_field(p, "Post<1>", "kind", "rust"); rs.set_wear_field(p, "Post<1>", "seed", 42)
rs.make_group(p, ["Rail<1>", "Rail<2>"]); rs.set_wear_field(p, "Rail<1>", "kind", "paint"); rs.set_wear_field(p, "Rail<1>", "edge", 2)
path = os.path.join(tmp, "proj.json")
rs.save_project(p, path)
q = rs.load_project(path)
ok(rs.wear_of(q, "Post<1>")["seed"] == 42 and rs.wear_of(q, "Rail<2>") == {"kind": "paint", "amount": 0.35, "scale": 1.0, "seed": 1, "edge": 2.0}, "saved and read again")
nb, np_ = fake(names)
rs.carry_looks(np_, q, nb)
ok(rs.wear_of(np_, "Post<1>")["seed"] == 42 and rs.wear_of(np_, "Rail<1>")["kind"] == "paint", "carried into a project made again from the same model")

# the scene the renderer reads
bodies, p = fake(names)
rs.set_wear_field(p, "Post<1>", "kind", "rust")
rs.make_group(p, ["Rail<1>", "Rail<2>"]); rs.set_wear_field(p, "Rail<1>", "kind", "paint")
sc = rs.scene_for_render(p, bodies, [TRI] * 3, os.path.join(tmp, "sc"))
by = {b["name"]: b for b in sc["bodies"]}
ok(by["Post<1>"]["wear"]["kind"] == "rust" and by["Post<1>"]["wear_group"] == "Post<1>", "a body on its own is its own group")
ok(by["Rail<1>"]["wear"]["kind"] == "paint" and by["Rail<1>"]["wear_group"] == by["Rail<2>"]["wear_group"] == rs.groups(p)[0]["id"], "a group's bodies share one")
rs.set_wear_field(p, "Post<1>", "amount", 0.0)
sc = rs.scene_for_render(p, bodies, [TRI] * 3, os.path.join(tmp, "sc2"))
ok("wear" not in {b["name"]: b for b in sc["bodies"]}["Post<1>"], "amount 0: no wear in the scene, so the render is exactly as before")
bodies, p = fake(names)
sc = rs.scene_for_render(p, bodies, [TRI] * 3, os.path.join(tmp, "sc3"))
ok(all("wear" not in b and "wear_group" not in b for b in sc["bodies"]), "no wear set: the scene is as it was")
json.dumps(sc)

# ================================================================ 3. the Appearance step
def make_part(name, rect, depth, material=None):
    d = pm.Document()
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    sk.add_rect_corner(m, rect[0], rect[1]); sk.solve_model(m); d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth=str(depth))); d.rebuild()
    if material:
        d.material = {"name": material, "density": 7800}
    p_ = os.path.join(tmp, name); open(p_, "w").write(d.to_json()); return p_


rail = make_part("rail.gpd", ((0, 0), (80, 10)), 10, "Steel")
post = make_part("post.gpd", ((0, 0), (10, 10)), 60, "Steel")
sh = gpd_app.AppShell([])
aw = sh.new_assembly(); aw.insert_files([rail, rail, post])
w = st.RenderStudio(shell=sh, src_widget=aw); sh.add_tab(w)
for _ in range(6):
    app.processEvents()
nm = [b[0] for b in w.bodies]
ok(len(nm) == 3, nm)
asked = []
orig_want = w.want_redraw
w.want_redraw = lambda kind="scene": (asked.append(kind), orig_want(kind))[1]
w.show_step("appearance")
solo, grp = w.app_ctrl[nm[2]], w.app_ctrl[nm[0]]
ok(grp is w.app_ctrl[nm[1]] and solo is not grp, "a group's boxes are shared by its members")
for c in (solo, grp):
    ok(c["wear_kind"].currentData() == "none" and [c["wear_kind"].itemData(i) for i in range(c["wear_kind"].count())] == ["none", "rust", "paint"], "starts with none")
    ok(all(not wd.isVisibleTo(c["wear_kind"].parentWidget()) for _lab, wd in c["wear_rows"]), "no wear: Amount, Pattern size, Seed and Edge wear are hidden")
# choose Rust for the post
asked.clear()
i_rust = solo["wear_kind"].findData("rust")
solo["wear_kind"].setCurrentIndex(i_rust)
ok(rs.wear_of(w.proj, nm[2]) == ml.WEAR_DEFAULT, rs.wear_of(w.proj, nm[2]))
ok(w.dirty and "scene" not in asked and "lights" not in asked, "the project is changed; the live view is not drawn again (wear is made when a picture is rendered)")
shown = [wd.isVisibleTo(solo["wear_kind"].parentWidget()) for _lab, wd in solo["wear_rows"]]
ok(shown == [True, True, True, False], f"Amount, Pattern size and Seed show for rust, Edge wear does not: {shown}")
ok(solo["wear_amount"].value() == 35 and solo["wear_amount"].suffix() == " %" and isinstance(solo["wear_amount"], QDoubleSpinBox), "Amount is a typed number in per cent, as Metallic and Roughness are typed numbers")
ok(not any(isinstance(x, QSlider) for x in w.s_app.findChildren(QSlider)), "no slider in the Appearance step")
solo["wear_amount"].setValue(70)
ok(abs(rs.wear_of(w.proj, nm[2])["amount"] - 0.7) < 1e-9, "the box sets the amount")
ok(solo["wear_amount"].maximum() == 100 and solo["wear_amount"].minimum() == 0 and solo["wear_amount"].decimals() == 0, "0 to 100 per cent, whole numbers")
solo["wear_scale"].setValue(2.0); solo["wear_seed"].setValue(9)
ok(rs.wear_of(w.proj, nm[2])["scale"] == 2.0 and rs.wear_of(w.proj, nm[2])["seed"] == 9)
ok("surface wear" in solo["reset"].toolTip(), solo["reset"].toolTip())
solo["wear_kind"].setCurrentIndex(solo["wear_kind"].findData("paint"))
shown = [wd.isVisibleTo(solo["wear_kind"].parentWidget()) for _lab, wd in solo["wear_rows"]]
ok(shown == [True, True, True, True] and rs.wear_of(w.proj, nm[2])["amount"] == 0.7 and rs.wear_of(w.proj, nm[2])["seed"] == 9, "paint shows Edge wear; the numbers stay")
solo["wear_edge"].setValue(2.0)
ok(rs.wear_of(w.proj, nm[2])["edge"] == 2.0)
# the group: one set of controls, every member follows
grp["wear_kind"].setCurrentIndex(grp["wear_kind"].findData("rust"))
grp["wear_amount"].setValue(55)
ok(all(abs(rs.wear_of(w.proj, n)["amount"] - 0.55) < 1e-9 and rs.wear_of(w.proj, n)["kind"] == "rust" for n in nm[:2]), "both rails follow")
ok(rs.wear_of(w.proj, nm[2])["kind"] == "paint", "the post is its own")
# the scene the window would render
sc = rs.scene_for_render(w.proj, w.bodies, w.meshes, os.path.join(tmp, "win"))
by = {b["name"]: b for b in sc["bodies"]}
ok(by[nm[0]]["wear_group"] == by[nm[1]]["wear_group"] != by[nm[2]]["wear_group"] and by[nm[2]]["wear"]["kind"] == "paint")
# the boxes made again (a group changed) show what the project says
w.fill_appearance()
solo, grp = w.app_ctrl[nm[2]], w.app_ctrl[nm[0]]
ok(solo["wear_kind"].currentData() == "paint" and solo["wear_amount"].value() == 70 and solo["wear_seed"].value() == 9 and solo["wear_edge"].value() == 2.0, "shown again")
ok(grp["wear_kind"].currentData() == "rust" and grp["wear_amount"].value() == 55)
# Restore original
solo["reset"].click()
ok(rs.wear_of(w.proj, nm[2]) is None and solo["wear_kind"].currentData() == "none", "Restore original takes the wear away and the controls follow")
ok(all(not wd.isVisibleTo(solo["wear_kind"].parentWidget()) for _lab, wd in solo["wear_rows"]))
grp["wear_kind"].setCurrentIndex(grp["wear_kind"].findData("none"))
ok(rs.wear_of(w.proj, nm[0]) is None and rs.wear_of(w.proj, nm[1]) is None, "None for the group")
print(f"visualize wear ok ({n_ok} checks)")
