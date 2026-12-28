"""Large Assembly Mode (lam.py): a plainer, faster view for a big assembly.  The button on the Assembly Features ribbon, the label in the status bar, what turns it on by
itself (File > Settings > Assembly), and the six switches: flat surfaces, no floor shadow, no edge lines, coarser surfaces while the view moves, no outline under the cursor,
no planes / origin / reference geometry.  The icon (the chosen Assembly icon with five cubes, planning/design/icons/large-assembly/).   python test_large_assembly_mode.py"""
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import pm_model as pm, sk_tools as sk, gpd_app, settings, assembly, view3d, outlines, lam, icons, icon_kit, icon_set, icon_lam, settings_dialog
tmp = tempfile.mkdtemp()
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def make_part(name, kind, depth):
    d = pm.Document(); s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    if kind == "rect":
        sk.add_rect_corner(m, (0, 0), (60, 40))
    else:
        sk.add_circle(m, (0, 0), (12, 0))
    sk.solve_model(m); d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth=str(depth))); d.rebuild()
    p = os.path.join(tmp, name); open(p, "w").write(d.to_json()); return p


def fresh(**vals):
    """A new assembly window (a plate and three pins) with these settings, on top of the defaults."""
    settings.reset()
    settings.set_many(vals)
    sh = gpd_app.AppShell(); w = sh.new_assembly(); w.insert_files([pa, pb, pb, pb])
    return sh, w


pa = make_part("base.gpd", "rect", 10); pb = make_part("pin.gpd", "circle", 30)

# 1. the settings
d = settings.defaults()
ok(d["lam_auto"] is True and d["lam_count"] == 150 and all(d[k] is True for k in ("lam_flat", "lam_shadow", "lam_edges", "lam_coarse", "lam_hover", "lam_hide")),
   "the defaults: on by itself above 150 components, all six switches ticked")
ok({k for k in settings.SPEC if k.startswith("lam_")} == {"lam_auto", "lam_count", "lam_flat", "lam_shadow", "lam_edges", "lam_coarse", "lam_hover", "lam_hide"}, "the eight settings")
ok([k for k, _t, _h in lam.SWITCHES] == ["lam_flat", "lam_shadow", "lam_edges", "lam_coarse", "lam_hover", "lam_hide"], "lam.SWITCHES lists the six switches")
settings.set_many({"lam_count": 12.6}); ok(settings.get("lam_count") == 13 and isinstance(settings.get("lam_count"), int), "the count is a whole number (12.6 -> 13)")
settings.set_many({"lam_count": 1}); ok(settings.get("lam_count") == 2, "and at least 2")
settings.set_many({"lam_count": 10 ** 9}); ok(settings.get("lam_count") == 100000, "and at most 100000")
settings.set_many({"lam_count": "abc"}); ok(settings.get("lam_count") == 150, "text that is no number gives the default")
settings.set_many({"lam_count": 40, "lam_edges": False}); settings.load()
ok(settings.get("lam_count") == 40 and settings.get("lam_edges") is False, "they are kept in settings.json and come back")
settings.reset()

# 2. the button, the label, the state
sh, w = fresh()
b = w.act.get("toggle_lam")
ok(b is not None and b.isCheckable() and b.text() == "Large Assembly\nMode" and b.toolTip() == lam.TIP, "the ribbon has a Large Assembly Mode button (a switch, lit while on) with its tip")
ok(not b.icon().isNull(), "with a picture")
page = w.ribbon.widget(0).widget()
xs = {bt.text(): bt.x() for bt in page.findChildren(type(b))}
ok(xs["Large Assembly\nMode"] > xs["Reference\nGeometry"] and xs["Large Assembly\nMode"] > xs["Edit\nComponent"], "it sits after Reference Geometry on the Assembly Features tab")
ok(w.lam_on is False and not b.isChecked() and w.lam_label.isHidden(), "a small assembly starts with the mode off: button not lit, no label")
ok(w.lam_label.text() == "Large Assembly Mode" and w.lam_label.styleSheet() == lam.LABEL_CSS, "the label says Large Assembly Mode in the amber of the picture")
b.click()
ok(w.lam_on and b.isChecked() and not w.lam_label.isHidden() and w.lam_user is True, "pressing the button turns it on: lit, label shown, the person's choice")
ok("on" in w.statusBar().currentMessage() and w.lam_label.toolTip().startswith("Large Assembly Mode is on."), "the status bar says so")
b.click()
ok(not w.lam_on and not b.isChecked() and w.lam_label.isHidden() and w.lam_user is False, "and again turns it off")

# 3. on by itself
sh, w = fresh(lam_count=3)
ok(len(w.asm.components) == 4 and lam.count(w.asm) == 4 and w.lam_on and w.lam_user is None and not w.lam_label.isHidden(),
   "4 components above a limit of 3: it turned on by itself, and no choice was made")
ok("more than 3 components" in w.lam_label.toolTip(), "the label's tip says why")
w.lam_set(False)
w.rebuild_scene()
ok(not w.lam_on, "after the button turned it off the count no longer decides (a rebuild keeps it off)")
sh, w = fresh()
settings.set_many({"lam_count": 4}); ok(not w.lam_on, "4 components is not more than 4: a change of the limit turns it off again")
settings.set_many({"lam_count": 3}); ok(w.lam_on, "and a limit of 3 turns it on, at once, with no button")
settings.set_many({"lam_auto": False}); ok(not w.lam_on, "unticking 'on by itself' turns that off too")
w.comp_hidden = None
c0 = w.asm.components[0]; c0["hidden"] = True
settings.set_many({"lam_auto": True}); ok(lam.count(w.asm) == 3 and not w.lam_on, "a hidden component is not counted (3 drawn, limit 3)")
c0["hidden"] = False
settings.reset()

# 4. the switches
sh, w = fresh(shading=True, shadow=True, hover=True, lam_auto=False)
amb_off = [e["actor"].prop.ambient for e in w.entries.values()]
ok(all(abs(a - view3d.SHADING_ON["ambient"]) < 1e-6 for a in amb_off), "with the mode off the shaded look is drawn (Shading and lighting is ticked)")
ok(w.shadow.actor is not None, "and the floor shadow")
ok(all(e["edges"] is not None for e in w.entries.values()) and len(w.outlines.items) == 4, "and the edge lines and the outline picture")
ok(len(w.world_geo) >= 4, "and the planes and the origin (%d)" % len(w.world_geo))
w.lam_set(True)
ok(all(abs(e["actor"].prop.ambient - view3d.SHADING["ambient"]) < 1e-6 for e in w.entries.values()), "with the mode on the surfaces are flat, though Shading and lighting is ticked")
ok(settings.get("shading") is True and view3d.shading_on() is True, "(the setting itself is left alone, and read as ticked outside the window)")
ok(w.shadow.actor is None, "no floor shadow")
ok(all(e["edges"] is None for e in w.entries.values()) and len(w.outlines.items) == 0 and w.outline_cids == [], "no edge lines and no outline picture")
ok(w.world_geo == [], "no planes, origin or reference geometry")
ok(w.pixel_view() is None, "(a pick then asks the rays, as when the picture is not ready)")
w.lam_set(False)
ok(w.shadow.actor is not None and all(e["edges"] is not None for e in w.entries.values()) and len(w.world_geo) >= 4 and len(w.outlines.items) == 4,
   "turned off again: shadow, lines, outline picture and planes are back")

for key, what in (("lam_flat", "flat surfaces"), ("lam_shadow", "no shadow"), ("lam_edges", "no edge lines"), ("lam_hide", "no planes")):
    settings.set_many({key: False})
    w.lam_set(True)
    effect = {"lam_flat": all(abs(e["actor"].prop.ambient - view3d.SHADING["ambient"]) < 1e-6 for e in w.entries.values()),     # is the mode doing this one now?
              "lam_shadow": w.shadow.actor is None,
              "lam_edges": all(e["edges"] is None for e in w.entries.values()),
              "lam_hide": w.world_geo == []}
    ok(not effect[key], "with %s unticked the mode leaves that alone" % what)
    ok(all(v for k, v in effect.items() if k != key), "and still does the other three")
    w.lam_set(False)
    settings.set_many({key: True})
settings.reset()

# hover
sh, w = fresh(lam_auto=False)
cid = w.asm.components[1]["id"]
w.hover_item = lambda x, y: {"cid": cid, "kind": "body", "idx": 0}
w.on_hover(5, 5); ok(w.hover_actor is not None, "the outline under the cursor is drawn with the mode off")
w.lam_set(True)
w.on_hover(5, 5); ok(w.hover_actor is None and w.hover_key is None, "and not with it on (an outline already there goes at once)")
settings.set_many({"lam_hover": False})
w.hover_key = None
w.on_hover(5, 5); ok(w.hover_actor is not None, "unticked in Settings, the mode leaves the outline alone")
settings.reset()

# 5. coarser surfaces while the view moves
sh, w = fresh(lam_auto=False)
ok(all("lod" not in e for e in w.entries.values()) and w.lam_coarse.queue == [], "mode off: no coarse twins and nothing queued")
ok(abs(lam.coarse_gap() - 0.4) < 1e-9, "the coarse surface accuracy is 8 times the Settings value (0.05 -> 0.4)")
settings.set_many({"surf_gap": 0.5}); ok(lam.coarse_gap() == 1.0, "and never more than the largest Settings value"); settings.set_many({"surf_gap": 0.05})
w.lam_set(True)
ok(len(w.lam_coarse.queue) == 4 and all("lod" not in e for e in w.entries.values()), "mode on: the parts are queued, to be made between events (none yet)")
w.lam_coarse.make_all()
ok(w.lam_coarse.queue == [], "made")
tw = {cid: e["lod"] for cid, e in w.entries.items()}
ok(tw[w.asm.components[0]["id"]] is False, "the plate (flat faces only) gains nothing from a coarser mesh: it keeps one actor")
pins = [e for cid, e in w.entries.items() if isinstance(e["lod"], dict)]
ok(len(pins) == 3, "the three round pins have a coarse twin")
p0 = pins[0]
ok(p0["lod"]["tint"].n_cells * 2 < p0["mesh"].n_cells, "with far fewer triangles (%d against %d)" % (p0["lod"]["tint"].n_cells, p0["mesh"].n_cells))
ok(not p0["lod"]["actor"].GetVisibility() and p0["actor"].GetVisibility(), "at rest the fine surface is on show and the twin is hidden")
ok(not p0["lod"]["actor"].GetPickable() and p0["actor"].GetPickable(), "a click can land only on the fine surface")
ok(np.array_equal(np.asarray(p0["lod"]["tint"].cell_data["rgb"])[0], np.asarray(p0["tint"].cell_data["rgb"])[0]), "the twin has the colour of its part")
ok("Normals" not in p0["lod"]["tint"].point_data, "(flat look: no normals made)")
sel = w.asm.components[1]["id"]
w.sel_comp = sel; w.set_selected_color()
e1 = w.entries[sel]
ok(np.array_equal(np.asarray(e1["lod"]["tint"].cell_data["rgb"])[0], np.asarray(e1["tint"].cell_data["rgb"])[0]) and
   (np.asarray(e1["lod"]["tint"].cell_data["rgb"])[0] == w.rgb255(view3d.select_rgb())).all(), "selecting a part recolours its twin as well")
w.sel_comp = None; w.set_selected_color()
w.asm.components[1]["pos"] = [50.0, 20.0, 5.0]; w.update_poses(render=False)
ok(np.allclose(np.asarray(e1["lod"]["actor"].user_matrix), np.asarray(e1["actor"].user_matrix)), "a moved part takes its twin with it")
w.display_live()
ok(abs(e1["lod"]["actor"].prop.opacity - e1["actor"].prop.opacity) < 1e-9, "and a change of see-through reaches the twin")

pl, cam = w.plotter, w.plotter.camera
ok(w.lam_coarse.seen is not None and w.lam_coarse.state == "fine", "after the scene was drawn the camera as it stands counts as still")
w.lam_coarse._start()
ok(w.lam_coarse.state == "fine", "a frame of the same view is not a move")
cam.position = tuple(np.array(cam.position) + np.array([7.0, 3.0, 1.0]))
w.lam_coarse._start()
ok(w.lam_coarse.state == "coarse" and e1["lod"]["actor"].GetVisibility() and not e1["actor"].GetVisibility(), "a frame with the camera somewhere else: the coarse surfaces are shown")
ok(w.entries[w.asm.components[0]["id"]]["actor"].GetVisibility(), "(the plate has no twin: it stays)")
ok(w.lam_coarse.timer.isActive(), "and the fine ones are due when the camera has stood still")
w.lam_coarse._start()
ok(w.lam_coarse.state == "coarse", "a second frame of the same moved view keeps it coarse")
w.lam_coarse.settle()
ok(w.lam_coarse.state == "fine" and e1["actor"].GetVisibility() and not e1["lod"]["actor"].GetVisibility(), "when it stands still the fine surfaces come back")
cam.position = tuple(np.array(cam.position) + np.array([0.0, 5.0, 0.0])); w.lam_coarse._start()
seen = []
w.lam_exact(); seen.append(w.lam_coarse.state)
ok(seen == ["fine"] and e1["actor"].GetVisibility(), "a pick that needs cell numbers puts the fine surfaces on show first")
calls = []
orig = w.lam_exact; w.lam_exact = lambda: (calls.append(1), orig())
w.pixel_view = lambda: None
w.surface_hit(10, 10)
ok(calls, "and surface_hit does ask for them before it picks with a ray")
del w.lam_exact
w.rebuild_scene()
ok(w.lam_coarse.state == "fine" and w.lam_coarse.seen is not None and not any(isinstance(e.get("lod"), dict) and e["lod"]["actor"].GetVisibility() for e in w.entries.values()),
   "drawing the scene again starts at rest, and the twins are made again")
ok(len(w.lam_coarse.queue) == 4, "(queued: %d)" % len(w.lam_coarse.queue))
settings.set_many({"lam_coarse": False})
w.rebuild_scene(); ok(w.lam_coarse.queue == [] and all("lod" not in e for e in w.entries.values()), "with 'coarser surfaces' unticked there are no twins")
w.lam_coarse._start(); ok(w.lam_coarse.state == "fine", "and the camera watch does nothing")
sh, w = fresh(lam_auto=False, shading=True); w.lam_set(True); settings.set_many({"lam_flat": False}); w.lam_coarse.make_all()
tw = [e["lod"] for e in w.entries.values() if isinstance(e.get("lod"), dict)]
ok(tw and all("Normals" in t["tint"].point_data for t in tw), "with the flat look unticked the twins are shaded (normals made)")
settings.reset()

# 6. the surface accuracy changing drops the coarse meshes
sh, w = fresh(lam_auto=False); w.lam_set(True); w.lam_coarse.make_all()
n0 = [e["lod"]["tint"].n_cells for e in w.entries.values() if isinstance(e.get("lod"), dict)]
settings.set_many({"surf_gap": 0.3}); w.lam_coarse.make_all()
n1 = [e["lod"]["tint"].n_cells for e in w.entries.values() if isinstance(e.get("lod"), dict)]
ok(n0 and (not n1 or max(n1) <= max(n0)) and w.lod_cache is not None, "a new surface accuracy makes new coarse meshes (%s -> %s)" % (n0[:1], n1[:1]))
settings.reset()

# 7. the icon
ic = icons.icon("Large Assembly\nMode")
ok(ic is not None and icon_kit.has("large_assembly") and icon_set.LABELS["large assembly mode"] == "large_assembly", "the button's picture is the kit's large_assembly icon")
svg_file = os.path.join(HERE, "planning", "design", "icons", "large-assembly", "large_assembly_c.svg")
if os.path.exists(svg_file):
    ok(open(svg_file, encoding="utf-8").read() == icon_lam.LAYERS["large_assembly"][0][1], "icon_lam.py holds the drawing in planning/design/icons/large-assembly/ (arrangement C)")
svg = icon_lam.LAYERS["large_assembly"][0][1]
ok(svg.count('stroke-width="0.53" stroke-linejoin="round"/>') == 5 and svg.count('fill="#10204d" fill-opacity="0.26"') == 5 and svg.count('fill="#12b5b0"') == 3,
   "it is drawn with five cubes (five outlines, five shaded right faces) and one of them teal")
img = icon_kit.pixmap("large_assembly", 48).toImage()
cols = {(img.pixelColor(x, y).red(), img.pixelColor(x, y).green(), img.pixelColor(x, y).blue()) for x in range(48) for y in range(48) if img.pixelColor(x, y).alpha() > 200}
ok(any(g - r > 50 and bl - r > 50 for r, g, bl in cols), "the picture has the teal of the top cube")
ok(not icon_kit.pixmap("large_assembly", 48, enabled=False).isNull(), "and a greyed version")

# 8. File > Settings > Assembly
settings.reset()
dlg = settings_dialog.SettingsDialog(None)
names = [dlg.sections.item(i).text() for i in range(dlg.sections.count())]
i = names.index("Assembly"); dlg.sections.setCurrentRow(i)
ok(dlg.lam_auto.text() == "Turn it on by itself when an assembly has more than" and dlg.lam_count.suffix() == " components" and dlg.lam_count.value() == 150
   and dlg.lam_auto.isChecked(), "the Assembly page has the group: on by itself above 150 components")
ok(list(dlg.lam_boxes) == [k for k, _t, _h in lam.SWITCHES] and [c.text() for c in dlg.lam_boxes.values()] == [t for _k, t, _h in lam.SWITCHES] and all(c.isChecked() for c in dlg.lam_boxes.values()),
   "with the six switches, ticked, in the words of lam.SWITCHES")
dlg.lam_auto.setChecked(False); ok(not dlg.lam_count.isEnabled(), "unticking 'by itself' greys the number")
dlg.lam_auto.setChecked(True); dlg.lam_count.setValue(77); dlg.lam_boxes["lam_edges"].setChecked(False)
v = dlg.values(); ok(v["lam_count"] == 77 and v["lam_edges"] is False and v["lam_auto"] is True and v["lam_flat"] is True, "values() carries them")
dlg.apply(); ok(settings.get("lam_count") == 77 and settings.get("lam_edges") is False, "Apply keeps them")
dlg.reset_defaults(); v = dlg.values(); ok(v["lam_count"] == 150 and v["lam_edges"] is True, "Reset to defaults puts them back")
settings.reset()

print("PASS" if not FAILS else "FAILED %d: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
