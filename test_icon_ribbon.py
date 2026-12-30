"""The ribbon icons of the Part and Assembly windows (icon_ribbon.py, planning/design/icons/ribbon-icons/): each button that was redrawn has its own drawing under a new key
(rb_<button>) that icons.ribbon_icon looks up first, so the feature tree, the tabs and every other window keep their pictures; the buttons that were kept keep theirs; the drawings
are the files of drawings/; the real buttons of both windows carry them.   python test_icon_ribbon.py"""
import faulthandler
faulthandler.dump_traceback_later(250, exit=True)
import importlib.util
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
from PyQt6.QtWidgets import QApplication, QToolButton

app = QApplication([])
import gpd_app
import icon_kit
import icon_ribbon
import icon_set
import icons
import pm_app

icon_ribbon.register()
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def px(ic, n=36):
    return ic.pixmap(n, n).toImage()


# ---- the data
L, LB = icon_ribbon.LAYERS, icon_ribbon.LABELS
ok(len(L) == 34 and all(k.startswith("rb_") for k in L), "34 drawings, every key rb_<button>")
ok(all(a in ("frag", "svg") and isinstance(t, str) and len(t) > 100 for ls in L.values() for a, t, _h in ls), "every layer is a drawing")
ok(all(h in icon_kit.HUES for ls in L.values() for a, _t, h in ls if a == "frag") and all(h is None for ls in L.values() for a, _t, h in ls if a == "svg"),
   "a frag layer names a hue of the kit, an svg layer none")
ok(set(LB.values()) == set(L) and all(icon_kit.has(k) for k in L), "every drawing has a label, and the kit has every drawing")
ok(all(k not in icon_set.FEATURE.values() and k not in icon_set.LABELS.values() for k in L), "no rb_ key is one the feature tree or the labels of the tree icons use")

gen = os.path.join(HERE, "planning", "design", "icons", "ribbon-icons", "build_icon_ribbon.py")
if os.path.exists(gen):
    spec = importlib.util.spec_from_file_location("build_icon_ribbon", gen)
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    same = all(L[k] == [(a, open(os.path.join(b.D, fn), encoding="utf-8").read().strip(), h) for a, fn, h in ls] for k, ls, _lab in b.TABLE)
    ok(same and [k for k, _l, _x in b.TABLE] == list(L), "icon_ribbon.py is what build_icon_ribbon.py writes from the saved drawings")
    ok({lab: k for k, _l, labs in b.TABLE for lab in labs} == LB, "the labels of icon_ribbon.py are the labels of the table")

# ---- the cut red
ok(icon_kit.HUES["cutb"] == "#e8392e", "the cut red of the ribbon is a hue of the kit")
cuts = {"rb_extrude_cut", "rb_revolve_cut", "rb_sweep_cut", "rb_loft_cut"}
bosses = {"rb_extrude_boss", "rb_revolve_boss", "rb_sweep_boss", "rb_loft_boss"}
ok(all({h for a, _t, h in L[k] if a == "frag"} == {"cutb"} for k in cuts) and all({h for a, _t, h in L[k] if a == "frag"} == {"feat"} for k in bosses),
   "the four cuts are drawn in the cut red, the four bosses in the blue")
t_b, t_c = icon_kit._tone("feat"), icon_kit._tone("cutb")
ok(t_c["acc"] == icon_kit._mix(icon_kit._mix(icon_kit.HUES["cutb"], icon_kit.LOOK["grey"], icon_kit.LOOK["mute_blue"]), "#000000", .08)
   and t_b["acc"] == icon_kit._mix(icon_kit._mix(icon_kit.HUES["feat"], icon_kit.LOOK["grey"], icon_kit.LOOK["mute_blue"]), "#000000", .08),
   "the red is toned with the blue's light muting, so a cut is as strong as its boss")
ok(icon_kit._tone("cut") != icon_kit._tone("cutb"), "the tree's cut red keeps its own tone")

# ---- the lookup: the new drawings for the redrawn buttons, the old ones for everything else
REDRAWN = ["Insert\nComponents", "Move\nComponent", "Mate", "Linear Component\nPattern", "Mirror\nComponents", "Edit\nComponent", "Reference\nGeometry",
           "Extruded\nBoss/Base", "Revolved\nBoss/Base", "Swept\nBoss/Base", "Lofted\nBoss/Base", "Extruded\nCut", "Revolved\nCut", "Swept\nCut", "Lofted\nCut",
           "Fillet", "Chamfer", "Linear\nPattern", "Mirror", "Part\nGenerator", "Flat\nPattern", "Tools", "Mass\nProperties", "Section\nProperties", "Measure",
           "Sketch", "Normal To", "Select", "Arc", "Slot", "Trim\nEntities", "Offset\nEntities", "Mirror\nEntities", "Move\nEntities", "Convert\nEntities", "Dimension"]
KEPT = ["Large Assembly\nMode", "Exit\nSketch", "Line", "Rectangle", "Circle", "Spline", "Polygon", "Point", "Sketch\nFillet", "Sketch\nPattern", "Construction", "Add\nRelation",
        "Preview / Render"]
ok(len(REDRAWN) == 36 and {lab.lower().replace("\n", " ") for lab in REDRAWN} == set(LB), "the 36 redrawn buttons are the labels of icon_ribbon.py")
bad = [lab for lab in REDRAWN if icons.ribbon_icon(lab) is None or icons.ribbon_icon(lab).isNull()]
ok(not bad, f"every redrawn button has a picture {bad}")
same_as_tree = [lab for lab in REDRAWN if icons.icon(lab) is not None and px(icons.icon(lab)) == px(icons.ribbon_icon(lab))]
ok(not same_as_tree, f"each differs from the picture icons.icon gives (the tree's, or the old one) {same_as_tree}")
ok(all(icons.ribbon_icon(lab) is icons.icon(lab) for lab in KEPT), "the kept buttons get exactly what icons.icon gives")
ok(icons.ribbon_icon("not a button") is None and icons.icon("not a button") is None, "a name that is no button has no picture")
ok(icons.ribbon_icon("extruded\nboss/base", 36) is icons.ribbon_icon("Extruded Boss/Base", 36), "a label is read in lower case with its line break as a space")
ok(px(icons.ribbon_icon("Linear\nPattern")) == px(icons.ribbon_icon("Linear Component\nPattern")), "Part and Assembly patterns share one drawing")
ok(px(icons.ribbon_icon("Mirror")) == px(icons.ribbon_icon("Mirror\nComponents")) and px(icons.ribbon_icon("Reference\nGeometry")) != px(icons.icon("Reference\nGeometry")),
   "Part and Assembly mirrors share one drawing; the reference geometry is the new one")
ok(icons.ribbon_icon("Sketch\nPattern") is icons.icon("Sketch\nPattern") and icons.ribbon_icon("Dimension") is not icons.icon("Dimension"), "Sketch Pattern is the old one, Dimension the new one")

# ---- the feature tree keeps its pictures
tree = {kind: icon_set.for_feature(kind) for kind in icon_set.FEATURE}
ok(all(ic is not None for ic in tree.values()) and all(not v.startswith("rb_") for v in icon_set.FEATURE.values()), "every feature of the tree still has its own drawing")
ok(px(icon_set.for_feature("extrude")) != px(icons.ribbon_icon("Extruded\nBoss/Base")), "the tree's extrude is not the ribbon's")
ok(all(not icon_kit.has(v) or not v.startswith("rb_") for v in icon_set.TAB_KIND.values()), "the tab icons are not the ribbon's")

# ---- the kit draws every one, at the sizes of the ribbon and of the menus


def drawn(img):
    n = 0
    for y in range(img.height()):
        for x in range(img.width()):
            if (img.pixel(x, y) >> 24) & 255:
                n += 1
    return n


small = [k for k in L if min(drawn(icon_kit.image(k, 36, 1)), drawn(icon_kit.image(k, 36, 2))) < 40]
ok(not small, f"each icon has pixels at 36 px on a 1x and a 2x screen {small}")
ok(all(drawn(icon_kit.image(k, 18, 1)) > 10 for k in L), "and at 18 px")

# ---- the real windows: every ribbon button carries its picture
sh = gpd_app.AppShell()
pw = pm_app.MainWindow()
pw.show()
aw = sh.new_assembly()
aw.show()
for _ in range(3):
    app.processEvents()


def buttons(win):
    out = {}
    for i in range(win.ribbon.count()):
        for bt in win.ribbon.widget(i).findChildren(QToolButton):
            t = bt.text().replace("\n", " ").strip()
            if t:
                out[t] = bt
    return out


PB, AB = buttons(pw), buttons(aw)
part_labels = ["Extruded Boss/Base", "Revolved Boss/Base", "Swept Boss/Base", "Lofted Boss/Base", "Extruded Cut", "Revolved Cut", "Swept Cut", "Lofted Cut", "Fillet", "Chamfer",
               "Linear Pattern", "Mirror", "Reference Geometry", "Tools", "Sketch", "Normal To", "Select", "Arc", "Slot", "Trim Entities", "Offset Entities", "Mirror Entities",
               "Move Entities", "Convert Entities", "Dimension", "Mass Properties", "Section Properties", "Measure"]
asm_labels = ["Insert Components", "Move Component", "Mate", "Linear Component Pattern", "Mirror Components", "Edit Component", "Reference Geometry", "Mass Properties", "Measure"]
missing = [t for t in part_labels if t not in PB] + [t for t in asm_labels if t not in AB]
ok(not missing, f"the buttons are in the windows {missing}")
wrong = [t for t in part_labels if t in PB and px(PB[t].icon(), 36) != px(icons.ribbon_icon(t, 36), 36)]
ok(not wrong, f"the Part window's buttons show the ribbon drawings {wrong}")
wrong = [t for t in asm_labels if t in AB and px(AB[t].icon(), 36) != px(icons.ribbon_icon(t, 36), 36)]
ok(not wrong, f"the Assembly window's buttons show the ribbon drawings {wrong}")
kept_w = [t for t in ("Large Assembly Mode",) if t in AB and px(AB[t].icon(), 36) != px(icons.icon(t, 36), 36)] + \
         [t for t in ("Line", "Rectangle", "Circle", "Spline", "Polygon", "Point", "Sketch Fillet", "Sketch Pattern", "Construction", "Add Relation", "Exit Sketch") if t in PB and px(PB[t].icon(), 36) != px(icons.icon(t, 36), 36)]
ok(not kept_w, f"the kept buttons still show their own pictures {kept_w}")
tree_icons_same = px(pw.left.tabIcon(0), 26) == px(icons.icon("tab tree", 26), 26)
ok(tree_icons_same, "the tab icons of the window are unchanged")

print(f"\n{len(FAILS)} failure(s)" if FAILS else "\nall ok")
os._exit(1 if FAILS else 0)
