"""Colour, Metallic and Roughness of a part / component (Display tab), their link into Visualize, the transparent default, the alpha video files, and
the ribbon of the Visualize steps (ui_kit.StepRibbon)."""
import os, tempfile
_ud = os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()     # a fresh copy of the add-on from addons_src (the others are left out: no downloads)
open(os.path.join(_ud, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation"]}')
import addons
addons.NOT_RELEASED = ()
addons.startup()
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import json, subprocess
import numpy as np
from PyQt6.QtWidgets import QApplication, QDoubleSpinBox, QMessageBox, QSlider
app = QApplication([])
MSGS = []
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
import material_look as ml
import pm_model as pm, sk_tools as sk, gpd_app, ui_kit
import render_core as rc, render_scene as rs, render_studio as st, vis_icons, icon_kit

n_ok = 0


def ok(c, msg=""):
    global n_ok
    assert c, msg
    n_ok += 1


def close(a, b, t=1e-9):
    return abs(float(a) - float(b)) <= t


tmp = tempfile.mkdtemp()


def make_part(name, rect, depth, material=None, display=None):
    d = pm.Document()
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    sk.add_rect_corner(m, rect[0], rect[1]); sk.solve_model(m); d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth=str(depth))); d.rebuild()
    if material:
        d.material = {"name": material, "density": 7800}
    if display:
        d.display.update(display)
    p = os.path.join(tmp, name); open(p, "w").write(d.to_json()); return p


# ================================================================ 1. material_look: the rules
ok(ml.look_of("AISI 304 Stainless Steel")["metallic"] == 1.0 and ml.look_of("ABS plastic")["metallic"] == 0.0)
ok(ml.look_of("")["color"] == list(ml.DEFAULT_LOOK[0]) and ml.look_of(None)["roughness"] == ml.DEFAULT_LOOK[1])
ok(ml.look_of("Stainless steel")["roughness"] == 0.30 and ml.look_of("steel")["roughness"] == 0.36, "the first word that matches wins")
ok(rs.LOOKS is ml.LOOKS and rs.default_appearance("brass") == ml.look_of("brass"), "Visualize uses the same table as the Display tab")
a = ml.look_of("brass"); a["color"][0] = 0; ok(ml.look_of("brass")["color"][0] == 0.80, "a look is a copy")
ok(ml.number(0.5) == 0.5 and ml.number("0.25") == 0.25 and ml.number(7) == 1.0 and ml.number(-3) == 0.0)
ok(ml.number(None) is None and ml.number("") is None and ml.number("abc") is None and ml.number(float("nan")) is None and ml.number(True) is None)
ok(ml.colour([2, -1, 0.5]) == [1.0, 0.0, 0.5] and ml.colour([1, 2]) is None and ml.colour("abc") is None and ml.colour(None) is None)
ok(ml.explicit({"color": None, "opacity": 1.0}) == {} and ml.explicit(None) == {} and ml.explicit({"metallic": 0.2, "roughness": None}) == {"metallic": 0.2})
ok(ml.explicit({"color": [1, 0, 0], "metallic": 1, "roughness": 0.4}) == {"color": [1.0, 0.0, 0.0], "metallic": 1.0, "roughness": 0.4})
ok(ml.combine({"metallic": 0.1, "roughness": 0.2}, {"metallic": 0.9}, None, {}) == {"metallic": 0.9, "roughness": 0.2})
r = ml.resolve("steel", {"color": [1, 0, 0]}, {"roughness": 0.9})
ok(r["color"] == [1, 0, 0] and r["roughness"] == 0.9 and r["metallic"] == 1.0, r)

# ================================================================ 2. the Display tab of a part: typed numbers 0..1, not sliders
pa = make_part("plate.gpd", ((0, 0), (60, 20)), 40, material="Stainless steel")
sh = gpd_app.AppShell([pa]); w = sh.cur()
dp = w.disp_panel
ok([dp.table.horizontalHeaderItem(i).text() for i in range(dp.table.columnCount())] == ["", "Color", "Metallic", "Roughness", "Transparency", "Shown"])
met, rough, trans = (dp.table.cellWidget(0, c) for c in (dp.C_MET, dp.C_ROUGH, dp.C_TRANS))
ok(isinstance(met, QDoubleSpinBox) and isinstance(rough, QDoubleSpinBox) and not isinstance(met, QSlider), "typed number boxes")
ok(isinstance(trans, QSlider), "Transparency stays a slider")
ok((met.minimum(), met.maximum(), rough.minimum(), rough.maximum()) == (0.0, 1.0, 0.0, 1.0) and met.decimals() == 2)
ok(close(met.value(), 1.0) and close(rough.value(), 0.30), "not set: they show the material's values (stainless steel)")
ok("8793ad" in met.styleSheet() and "8793ad" in rough.styleSheet(), "…in grey")
ok(w.doc.display.get("metallic") is None and w.doc.display.get("roughness") is None)
n_undo = len(w.undo)
rough.setValue(0.65)
ok(close(w.doc.display["roughness"], 0.65) and w.doc.display.get("metallic") is None, "typing sets that one number only")
ok(len(w.undo) == n_undo + 1, "one undo step")
ok("8793ad" not in rough.styleSheet(), "set: no longer grey")
met.setValue(0.0)
ok(w.doc.display["metallic"] == 0.0, "0 is a value, not 'not set'")
w.doc.display["roughness"] = 1.7                                    # a file with a number out of range
w.disp_panel.refresh()
ok(close(dp.table.cellWidget(0, dp.C_ROUGH).value(), 1.0), "out of range is held to 1")
dp.unset_number(w.doc.display, "roughness")
ok(w.doc.display["roughness"] is None and close(dp.table.cellWidget(0, dp.C_ROUGH).value(), 0.30), "back to the material")
dp.pick = lambda *a: None
w.doc.display.update({"color": [0.2, 0.3, 0.4], "metallic": 0.5, "roughness": 0.6, "opacity": 0.5})
dp.reset(w.doc.display)
ok(w.doc.display == {"color": None, "opacity": 1.0, "metallic": None, "roughness": None}, w.doc.display)
w.doc.display.update({"color": [0.8, 0.1, 0.1], "metallic": 0.25, "roughness": 0.55})
w.display_changed()
back = pm.Document.from_json(w.doc.to_json())
ok(back.display["metallic"] == 0.25 and back.display["roughness"] == 0.55 and back.display["color"] == [0.8, 0.1, 0.1], "saved in the file")
oj = json.loads(w.doc.to_json()); oj["display"] = {"color": None, "opacity": 1.0}
old = pm.Document.from_json(json.dumps(oj))
ok(ml.explicit(old.display) == {}, "a file from before has no metallic / roughness: nothing is set")

# ================================================================ 3. the link: what Visualize gets from a part
w.doc.rebuild()
bodies = rs.bodies_from_widget(w)
ok(isinstance(bodies, rs.Bodies) and len(bodies) == 1 and len(bodies[0]) == 3 and bodies[0][2] == "Stainless steel", "the usual triples: name, solid, material")
name = bodies[0][0]
ok(bodies.looks[name] == {"color": [0.8, 0.1, 0.1], "metallic": 0.25, "roughness": 0.55}, bodies.looks)
meshes = [rs.mesh_of(b[1]) for b in bodies]
proj = rs.new_project(bodies, meshes, "")
ok(proj["appearance"][name] == {"color": [0.8, 0.1, 0.1], "roughness": 0.55, "metallic": 0.25}, "the part's own look is drawn")
ok(proj["source_look"][name] == proj["appearance"][name] and proj["look_over"] == {})
w.doc.display.update({"color": None, "metallic": None, "roughness": 0.9})
b2 = rs.bodies_from_widget(w); p2 = rs.new_project(b2, meshes, "")
ok(p2["appearance"][name] == {"color": list(ml.look_of("Stainless steel")["color"]), "roughness": 0.9, "metallic": 1.0}, "colour and metallic from the material, roughness from the part")
# Visualize's own settings win and can be taken back
ok(rs.set_override(p2, name, "metallic", 0.0) and rs.set_override(p2, name, "color", [0, 0, 1]))
ok(p2["appearance"][name] == {"color": [0, 0, 1], "roughness": 0.9, "metallic": 0.0} and rs.overridden(p2, name) == ["color", "metallic"])
ok(not rs.set_override(p2, name, "metallic", "x") and not rs.set_override(p2, name, "shine", 1) and rs.overridden(p2, name) == ["color", "metallic"], "nonsense is ignored")
ok(rs.set_override(p2, name, "roughness", 5) and p2["appearance"][name]["roughness"] == 1.0, "held to 0..1")
rs.clear_override(p2, name, "metallic")
ok(p2["appearance"][name]["metallic"] == 1.0 and rs.overridden(p2, name) == ["color", "roughness"])
rs.clear_override(p2, name)
ok(p2["appearance"][name] == p2["source_look"][name] and p2["look_over"] == {}, "back to the part's look")
# an old project that kept only whole looks: what differs from the material counts as set in Visualize
sl = ml.look_of("Stainless steel")
leg = {"appearance": {name: {"color": list(sl["color"]), "roughness": 0.77, "metallic": sl["metallic"]}}}
lo = rs.legacy_overrides(leg["appearance"], [(name, None, "Stainless steel")])
ok(lo == {name: {"roughness": 0.77}}, lo)
ok(rs.legacy_overrides(leg["appearance"], [(name, None, "Brass")]) == {name: {"color": list(sl["color"]), "roughness": 0.77}}, "brass is as metallic as steel: only colour and roughness differ")
ok(rs.legacy_overrides({}, [(name, None, "x")]) == {} and rs.legacy_overrides(None, [(name, None, "x")]) == {})
fresh = rs.new_project(b2, meshes, "")
rs.carry_looks(fresh, leg, b2)
ok(fresh["look_over"] == {name: {"roughness": 0.77}} and close(fresh["appearance"][name]["roughness"], 0.77), "legacy project carried")
gone = {"look_over": {"vanished": {"metallic": 0.1}, name: {"metallic": 0.3}}}
rs.carry_looks(fresh, gone, b2)
ok(fresh["look_over"] == {name: {"metallic": 0.3}}, "only bodies that are still there")

# ================================================================ 4. an assembly: the component over the part; a sub-assembly over what is inside
pb = make_part("block.gpd", ((0, 0), (10, 10)), 10, material="ABS", display={"color": [0.1, 0.6, 0.2], "roughness": 0.35})
pc = make_part("cap.gpd", ((0, 0), (10, 10)), 5, material="Brass")
sh2 = gpd_app.AppShell([]); aw = sh2.new_assembly(); aw.insert_files([pb, pc]); A = aw.asm
c0, c1 = A.components[:2]
looks = aw.disp_panel and rs.bodies_from_widget(aw).looks
ok(looks[c0["name"]] == {"color": [0.1, 0.6, 0.2], "roughness": 0.35}, looks)
ok(looks[c1["name"]] == {}, "a part that sets nothing leaves everything to its material")
c0["metallic"] = 0.7; c1["color"] = [1, 1, 0]; c1["roughness"] = 0.05
looks = rs.bodies_from_widget(aw).looks
ok(looks[c0["name"]] == {"color": [0.1, 0.6, 0.2], "roughness": 0.35, "metallic": 0.7}, "the component adds to the part's look")
ok(looks[c1["name"]] == {"color": [1.0, 1.0, 0.0], "roughness": 0.05}, "…and wins over it")
c0["roughness"] = 0.9
ok(rs.bodies_from_widget(aw).looks[c0["name"]]["roughness"] == 0.9, "the component's number wins over the part's")
aw.display_changed()
items = aw.display_items()
ok(len(items) == 2 and len(items[0]) == 5 and close(items[0][4]["roughness"], 0.35) and close(items[1][4]["metallic"], 1.0), [i[4] for i in items])
ok(aw.disp_panel.table.columnCount() == 6 and close(aw.disp_panel.table.cellWidget(1, aw.disp_panel.C_MET).value(), 1.0))
pr = rs.new_project(rs.bodies_from_widget(aw), [rs.mesh_of(b[1]) for b in rs.bodies_from_widget(aw)], "")
ok(pr["appearance"][c1["name"]] == {"color": [1.0, 1.0, 0.0], "roughness": 0.05, "metallic": 1.0}, pr["appearance"])
apath = os.path.join(tmp, "two.gpa"); aw.path = apath; aw.save()
bl = rs.load_bodies(apath)
ok(isinstance(bl, rs.Bodies) and bl.looks[c0["name"]]["metallic"] == 0.7 and bl.looks[c1["name"]]["roughness"] == 0.05, "read from a file too")
ok(rs.load_bodies(pb).looks == {"block": {"color": [0.1, 0.6, 0.2], "roughness": 0.35}}, "…and from a part file")
# a sub-assembly: the looks inside it come through; the component's own setting is laid over all of them
sh3 = gpd_app.AppShell([]); top = sh3.new_assembly(); top.insert_files([apath]); sub = top.asm.components[0]
lk = rs.bodies_from_widget(top).looks
ok(lk[f"{sub['name']}/{c0['name']}"] == {"color": [0.1, 0.6, 0.2], "roughness": 0.9, "metallic": 0.7}, lk)
sub["metallic"] = 0.0
lk = rs.bodies_from_widget(top).looks
ok(all(v["metallic"] == 0.0 for v in lk.values()) and len(lk) == 2, "a sub-assembly component's setting reaches everything inside it")

# ================================================================ 5. Visualize: the window
w2 = st.RenderStudio(); w2.open_any(pa)
ok(w2.proj["render"]["background"] == "transparent" and w2.proj["floor"]["on"] is False, "a picture is the model alone, by default")
w2.show_step("render")
ok(w2.o_bg.currentIndex() == 2 and not w2.o_bgc.isVisibleTo(w2) and "Nothing behind" in w2.bg_note.text() and w2.bg_note.isVisibleTo(w2))
ok(w2.o_bg.itemText(2).startswith("Transparent") and w2.s_app.isEnabled())
name = w2.bodies[0][0]
ctl = w2.app_ctrl[name]
ok(isinstance(ctl["metallic"], QDoubleSpinBox) and isinstance(ctl["roughness"], QDoubleSpinBox) and not any(isinstance(x, QSlider) for x in w2.s_app.findChildren(QSlider)), "typed numbers here too")
ok(ctl["reset"].text() == "Restore original" and not ctl["reset"].isEnabled() and "All from the part" in ctl["reset"].toolTip().split("\n")[0], "no gray note under the boxes: the button's tip says where the look comes from")
ok(close(ctl["metallic"].value(), 1.0) and close(ctl["roughness"].value(), 0.30), "the material's look, the part set nothing")
ctl["metallic"].setValue(0.4)
ok(rs.overridden(w2.proj, name) == ["metallic"] and close(w2.proj["appearance"][name]["metallic"], 0.4) and w2.dirty)
tip = ctl["reset"].toolTip().split("\n")[0]
ok(ctl["reset"].isEnabled() and "metallic" in tip and "roughness" not in tip)
# (the colour dialog is a modal window: its result goes in through set_override, as the button does)
rs.set_override(w2.proj, name, "color", [0, 0, 1]); w2.fill_appearance()
ok(rs.overridden(w2.proj, name) == ["color", "metallic"], "refilled from the project")
# the part changes (colour set in its Display tab): Update from original brings it in, what was set here stays
w.doc.display.update({"color": [0.9, 0.9, 0.0], "metallic": None, "roughness": 0.15}); w.doc.rebuild()
w2.src_tab = w
w2.refresh_model()
ok(w2.proj["source_look"][name]["color"] == [0.9, 0.9, 0.0] and close(w2.proj["source_look"][name]["roughness"], 0.15), "the part's new look came in")
ok(w2.proj["appearance"][name]["color"] == [0, 0, 1] and close(w2.proj["appearance"][name]["metallic"], 0.4), "what was set in Visualize stays")
ok(close(w2.proj["appearance"][name]["roughness"], 0.15), "the rest follows the part")
w2.app_ctrl[name]["reset"].click()
ok(w2.proj["look_over"] == {} and w2.proj["appearance"][name]["color"] == [0.9, 0.9, 0.0] and close(w2.app_ctrl[name]["metallic"].value(), 1.0), "Restore original")
ok(w2.app_ctrl[name]["color"].styleSheet().lower().count("#e6e600") == 1, w2.app_ctrl[name]["color"].styleSheet())
# a saved project keeps both layers
rs.set_override(w2.proj, name, "roughness", 0.8); w2.fill_appearance()
dumped = json.loads(json.dumps(w2.proj))
ok(set(dumped) >= {"source_look", "look_over", "appearance"} and dumped["look_over"] == {name: {"roughness": 0.8}})

# ================================================================ 6. the video files
ok(rc.video_formats("transparent") == ["prores", "webm", "png"] and rc.video_formats("color")[0] == "mp4" and "mp4" in rc.video_formats("sky"))
ok("mp4" not in rc.video_formats("transparent"), "an MP4 has no transparency")
ok(rc.pick_video_format("transparent", "mp4") == "prores" and rc.pick_video_format("color", "webm") == "webm" and rc.pick_video_format("color", None) == "mp4")
ok(rc.video_name("a_video", "prores") == "a_video.mov" and rc.video_name("a", "webm") == "a.webm" and rc.video_name("a", "mp4") == "a.mp4" and rc.video_name("a", "png") == "a")
cmd = rc.video_command("ffmpeg", "prores", 30, "f_%05d.png", "o.mov", True)
ok("prores_ks" in cmd and "yuva444p10le" in cmd and "4444" in cmd)
ok("yuv444p10le" in rc.video_command("ffmpeg", "prores", 30, "f", "o.mov", False) and "yuva444p10le" not in rc.video_command("ffmpeg", "prores", 30, "f", "o.mov", False))
cmd = rc.video_command("ffmpeg", "webm", 24, "f_%05d.png", "o.webm", True)
ok("libvpx-vp9" in cmd and "yuva420p" in cmd and "-auto-alt-ref" in cmd and "24" in cmd)
ok("yuva420p" not in rc.video_command("ffmpeg", "webm", 24, "f", "o.webm", False))
ok("libx264" in rc.video_command("ffmpeg", "mp4", 30, "f", "o.mp4", False))
try:
    rc.video_command("ffmpeg", "gif", 30, "f", "o.gif", False); ok(False, "an unknown format must raise")
except ValueError:
    ok(True)
ok(os.path.basename(rc.unused_folder(tmp, "nothing_here")) == "nothing_here")
os.makedirs(os.path.join(tmp, "seq")); os.makedirs(os.path.join(tmp, "seq (2)"))
ok(os.path.basename(rc.unused_folder(tmp, "seq")) == "seq (3)", "an earlier sequence is never replaced")
# the Video file box follows the background
w2.o_bg.setCurrentIndex(2)
keys = [w2.o_vfmt.itemData(i) for i in range(w2.o_vfmt.count())]
ok("mp4" not in keys and keys[-1] == "png" and keys[0] in ("prores", "webm"), keys)
w2.o_bg.setCurrentIndex(1)
keys1 = [w2.o_vfmt.itemData(i) for i in range(w2.o_vfmt.count())]
ok(keys1[0] == "mp4" and "png" in keys1, keys1)
ok(w2.o_bgc.isVisibleTo(w2), "the colour swatch shows for a solid colour")
w2.o_bg.setCurrentIndex(2)
w2.o_vfmt.setCurrentIndex(w2.o_vfmt.findData("png")); w2.pull_from_controls()
ok(w2.proj["render"]["video_format"] == "png")
w2.o_bg.setCurrentIndex(1); w2.o_bg.setCurrentIndex(2)
ok(w2.o_vfmt.currentData() == "png", "the kind in use stays while it still fits")

# real ffmpeg: frames with a transparent corner become videos that keep it
exe = None
try:
    import imageio_ffmpeg
    exe = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    pass
if exe:
    sup = rc.video_support(exe)
    ok(sup["png"] is True and set(sup) == {"prores", "webm", "mp4", "png"}, sup)
    fd = os.path.join(tmp, "frames"); os.makedirs(fd)
    for i in range(3):
        img = np.zeros((40, 64, 4), np.uint8); img[10:30, 16:48] = (200, 40, 40, 255); img[..., 0][12:28, 20:44] += i * 10
        rc._write_png(os.path.join(fd, f"frame_{i:05d}.png"), img)
    for fmt in ("prores", "webm"):
        if not sup[fmt]:
            print("(no encoder for", fmt, "in this ffmpeg: skipped)")
            continue
        out = os.path.join(tmp, rc.video_name("t", fmt))
        res = subprocess.run(rc.video_command(exe, fmt, 10, os.path.join(fd, "frame_%05d.png"), out, True), capture_output=True, text=True)
        ok(res.returncode == 0 and os.path.getsize(out) > 0, res.stderr[-400:])
        info = subprocess.run([exe, "-hide_banner", "-i", out], capture_output=True, text=True).stderr
        ok("yuva" in info or "alpha_mode" in info.lower() or "ALPHA_MODE" in info, f"{fmt} keeps the alpha channel: {info[-600:]}")
        dec = ["-c:v", "libvpx-vp9"] if fmt == "webm" else []              # (ffmpeg's own VP9 decoder drops the alpha of a WebM; the libvpx one reads it)
        px = subprocess.run([exe, "-v", "error"] + dec + ["-i", out, "-frames:v", "1", "-pix_fmt", "rgba", "-f", "rawvideo", "-"], capture_output=True).stdout
        a = np.frombuffer(px, np.uint8).reshape(-1, 4)
        ok(a[:, 3].min() == 0 and a[:, 3].max() == 255, f"{fmt}: the corner is clear, the box is solid ({a[:, 3].min()}..{a[:, 3].max()})")
    if sup["mp4"]:
        out = os.path.join(tmp, "t.mp4")
        res = subprocess.run(rc.video_command(exe, "mp4", 10, os.path.join(fd, "frame_%05d.png"), out, False), capture_output=True, text=True)
        ok(res.returncode == 0 and os.path.getsize(out) > 0, res.stderr[-400:])
else:
    print("(no ffmpeg here: the video files were not tried)")

# ================================================================ 7. the picture: transparency is kept, the sky stays as light only
img = np.zeros((6, 8, 4), np.float32); img[2:5, 2:6] = (0.5, 0.25, 0.1, 1.0); img[0, 0] = (0.0, 0.0, 0.0, 0.0)
sc = {"render": {"background": "transparent", "exposure": 0.0, "fireflies": False, "denoise": False}}
o = rc.finish_image(sc, img, None, print)
ok(o.shape == (6, 8, 4) and o[0, 0, 3] == 0 and o[3, 3, 3] == 255, "RGBA with a clear background")
sc["render"]["background"] = "color"; sc["render"]["bg_color"] = [1, 1, 1]
o = rc.finish_image(sc, img, None, print)
ok(o.shape == (6, 8, 3) and tuple(o[0, 0]) == (255, 255, 255), "a solid colour has no alpha")
sc["render"]["background"] = "transparent"
png = os.path.join(tmp, "t.png"); rc._write_png(png, rc.finish_image(sc, img, None, print))
head = open(png, "rb").read(33)
ok(head[25] == 6, "colour type 6: RGBA")

# ================================================================ 8. the ribbon of the steps
rib = ui_kit.StepRibbon(arrows=True); got = []
rib.picked.connect(got.append)
for i, k in enumerate("abc", 1):
    rib.add(k, k.upper(), None, "tip " + k, i)
ok(rib.keys() == ["a", "b", "c"] and rib.current() is None and len(rib.arrows) == 2, "an arrow between steps when asked for (arrows=True)")
rib.button("b").click()
ok(got == ["b"] and rib.current() == "b" and rib.button("b").isChecked() and not rib.button("a").isChecked())
rib.select("c", emit=False)
ok(got == ["b"] and rib.current() == "c" and rib.button("c").isChecked() and not rib.button("b").isChecked())
rib.select("zzz"); ok(rib.current() == "c")
rib.set_mark("a", "check"); ok(rib.button("a").mark == "check"); rib.set_mark("a", None); ok(rib.button("a").mark is None)
rib.set_step_visible("a", False)
ok(rib.button("a").isHidden() and rib.arrows["b"].isHidden() and not rib.arrows["c"].isHidden(), "the first step shown has no arrow before it")
rib.set_step_visible("a", True)
rib.set_step_enabled("b", False); ok(not rib.button("b").isEnabled())
# a ribbon without arrows or numbers, with a divider and two mode buttons (Visualize: Previs / Preview)
rb = ui_kit.StepRibbon(arrows=False); got_s, got_m = [], []
rb.picked.connect(got_s.append); rb.moded.connect(got_m.append)
rb.add("a", "A"); rb.add("b", "B"); rb.add_gap(); mp = rb.add_mode("p", "P"); mq = rb.add_mode("q", "Q"); rb.add_gap(); rb.add("c", "C")
ok(rb.keys() == ["a", "b", "c"] and not rb.arrows and all(rb.button(k).number is None for k in "abc"), "no arrows, no numbers")
ok(list(rb.modes) == ["p", "q"] and rb.modes["p"] is mp and mp.isCheckable() and "0e7f86" in mp.styleSheet().lower(), "mode buttons are teal when lit")
mp.click(); ok(got_m == ["p"] and got_s == [], "a mode button sends moded, not picked")
rb.set_mode_lit("q"); ok(mq.isChecked() and not mp.isChecked())
rb.set_mode_lit("p"); ok(mp.isChecked() and not mq.isChecked(), "one lit at a time")
rb.button("b").click(); ok(got_s == ["b"] and rb.current() == "b" and mp.isChecked(), "a step does not put a mode out")
rb.clear(); ok(rb.current() is None and not any(rb.button(k).isChecked() for k in "abc") and mp.isChecked())
rb.set_step_visible("a", False); ok(rb.button("a").isHidden() and not rb.arrows)
# the fold: a heading that opens and closes a small form
fd = ui_kit.Fold("Details"); fd.form.addRow("x", ui_kit.QLabel("y")); seen = []; fd.toggled.connect(seen.append)
fd.show(); app.processEvents()
ok(not fd.is_open() and fd.body.isHidden(), "closed to begin with")
fd.btn.click(); ok(fd.is_open() and not fd.body.isHidden() and seen == [True])
fd.set_open(False); ok(not fd.is_open() and fd.body.isHidden() and seen == [True, False])
ok(ui_kit.Fold("Open", True).is_open())
st_ = ui_kit.StepStack()
p1, p2 = ui_kit.StepPage("One", 1, "first"), ui_kit.StepPage("Two", 2)
for i in range(30):
    p2.form.addRow(f"row {i}", ui_kit.QLabel("x"))
st_.add_page("one", p1); st_.add_page("two", p2)
st_.show_key("one"); st_.show(); app.processEvents()
h1 = st_.sizeHint().height()
st_.show_key("two"); app.processEvents()
h2 = st_.sizeHint().height()
ok(h2 > h1 + 200, f"the stack is as tall as the page shown, not the tallest ({h1} then {h2})")
st_.show_key("one"); app.processEvents()
ok(st_.sizeHint().height() == h1 and st_.current_key() == "one")

# ================================================================ 9. the icons of the steps
ok([k for _s, k in vis_icons.STEPS] == [f"vz_{s}" for s in ("scene", "appearance", "sun", "spot", "cameras", "previs", "preview", "render")], "the floor is a fold of Scene: no step, no icon")
vis_icons.register()
ok(all(icon_kit.has(k) for _s, k in vis_icons.STEPS))
ok(all(vis_icons.icon(s) is not None and not vis_icons.icon(s).isNull() for s, _k in vis_icons.STEPS))
ok(all((w2.ribbon.modes[s] if s in w2.ribbon.modes else w2.ribbon.button(s)).icon().isNull() is False for s, _k in vis_icons.STEPS))
ok(w2.step_bar.isVisibleTo(w2), "the ribbon is there once a model is open")
empty = st.RenderStudio()
ok(not empty.step_bar.isVisibleTo(empty) and not empty.props_dock.isVisibleTo(empty), "no ribbon of steps while there is nothing to set")

print("ALL OK", n_ok, "checks;", MSGS[:3])
