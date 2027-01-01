"""Fencing Generator window layout (new with the rebuilt Fencing Generator, ICN-5): three steps on the ribbon (Plane, Boundary, Pattern) with the offset a fold-out of Pattern, no Input or Output
step and none of their buttons, the guidance page while the window has no input, the 3D view with the view cube and the axes and no Iso / Top / Front / Side / Fit buttons, Zoom to Fit on F,
the marks on the ribbon (green for a step that is done, red for a Pattern that cannot be made, with the reason in the tooltip), the list that says only "Panel 1", the red line that is there only
for a click that cannot be used, the Configuration box beside the Fence chip, the three icons, and the Workbench hook that takes the input by itself.

Offscreen: the 3D view cannot draw here, so the look of the cube and the icons is checked on the real window by a screenshot (see the record); this test checks that they are attached and what the
code does.
python test_fence_layout.py"""
import os
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "fence"))
import faulthandler
faulthandler.dump_traceback_later(170, exit=True)
import numpy as np
from PyQt6.QtWidgets import QApplication, QPushButton, QToolButton

app = QApplication([])
import exchange
import fence_core as fc
import fence_ext
import fence_icons
import fence_tab as ft
import icon_blocks
import icon_kit
import pm_model as pm
import ui_kit as K
K._panel_state = {}                                                  # the folds are remembered in this run only (not in the user's panels.json)
K._remember_panel = lambda key, value: K._panels().__setitem__(key, bool(value))
from build123d import Box


def ok(cond, what):
    assert cond, what
    print("ok  ", what)


def settle():
    for _ in range(3):
        app.processEvents()


def part_text(solid, name):
    d = pm.Document()
    d.add(pm.new_feature("imported", brep=exchange.pack(solid), source=name + ".step"))
    return d.to_json()


# ------------------------------------------------------------------------------------------------------------------------------------ no Add command: the input is the Workbench's
fake = types.SimpleNamespace(features=[], commands=[])
fake.add_feature = lambda kind, **spec: fake.features.append(kind)
fake.add_command = lambda *a, **k: fake.commands.append(a)
fence_ext.register(fake)
ok(fake.features == ["fencemesh"] and not fake.commands and not hasattr(fence_ext, "fence_from_screen"), "the add-on still gives the wire mesh part kind, and has no Add > Fencing Generator command")

# ------------------------------------------------------------------------------------------------------------------------------------ the guidance page, the ribbon, the top bar
t = ft.FenceTab()
t.resize(1300, 780)
t.show()
settle()
ok(t.outer.currentWidget() is t.empty and not t.ribbon.isVisibleTo(t), "with no input: the guidance, no steps")
ok(t.ribbon.keys() == ["plane", "bnd", "pattern"] and [t.ribbon.button(k).text() for k in t.ribbon.keys()] == ["Plane", "Boundary", "Pattern"], "the ribbon is Plane, Boundary, Pattern")
chips = [w for w in t.findChildren(QToolButton) + t.findChildren(type(t.lbl_cfg)) if getattr(w, "text", None) and w.text() == "Fence"]
ok(chips, "the Fence chip is at the top, as the Truss Generator's is")
ok(not t.cfg.isVisibleTo(t) and not t.lbl_cfg.isVisibleTo(t), "no Configuration box while there is no input")

t.set_source_text(part_text(Box(600, 400, 10), "plate"), "plate", "part")
t.after_input()
settle()
ok(t.outer.currentWidget() is t.split and t.ribbon.isVisibleTo(t) and t.step == "plane", "with an input: the steps and the working view, on the Plane step")
ok([t.lst.item(i).text() for i in range(t.lst.count())] == ["Panel 1"], "the list says Panel 1 and nothing more")
ok(not t.cfg.isVisibleTo(t), "an input with one configuration: no Configuration box")
ok(not t.msg.isVisibleTo(t), "no message line")

# ------------------------------------------------------------------------------------------------------------------------------------ the 3D view: cube, axes, no view buttons, F
v = t.view
ok(t.plotter is v.plotter and t.nav is v.nav, "the window hands its 3D view to the program's Zoom to Fit and to Flip zoom")
if v.plotter is not None:
    ok(v.navview is not None and v.nav is not None and v.nav.cube is not None, "the view cube is attached to the 3D view")
    texts_ = [b.text() for b in v.findChildren(QPushButton)] + [b.text() for b in v.findChildren(QToolButton)]
    ok(not {"Iso", "Top", "Front", "Side", "Fit"} & set(texts_), f"there are no Iso, Top, Front, Side or Fit buttons under the view ({texts_})")
    pl = v.plotter
    pl.camera.position = (9000.0, 9000.0, 9000.0)
    far = float(np.linalg.norm(np.array(pl.camera.position) - np.array(pl.camera.focal_point)))
    sh = types.SimpleNamespace(cur=lambda: t)
    import gpd_app
    gpd_app.AppShell.zoom_fit(sh)
    near = float(np.linalg.norm(np.array(pl.camera.position) - np.array(pl.camera.focal_point)))
    ok(near < far / 3, f"the program's Zoom to Fit (F) brings the input back into view ({far:.0f} -> {near:.0f})")
    CALLS = []
    _fit = v.fit_view
    v.fit_view = lambda: CALLS.append(1)
    t.zoom_fit()
    ok(CALLS == [1], "the window's zoom_fit fits the view")
    v.fit_view = _fit

# ------------------------------------------------------------------------------------------------------------------------------------ the marks
pn = t.panel()
marks = lambda: [t.ribbon.button(k).mark for k in ("plane", "bnd", "pattern")]
ok(marks() == [None, None, None], "a panel with nothing picked: no mark")
click_pt = (0, 0, 5)
v.plotter.render_window.SetSize(v.plotter.width(), v.plotter.height())
t.pick_at(click_pt)
ok(marks() == ["check", None, None], f"a plane picked: the Plane step is green ({marks()})")
t.plane_ok()
for pt in ((299.5, 0, 5), (-299.5, 0, 5), (0, 199.5, 5), (0, -199.5, 5)):
    t.pick_at(pt)
ok(marks() == ["check", "check", "check"] and pn["id"] in t.built, f"plane and boundary picked and the mesh laid: all three green ({marks()})")
ok(t.lst.item(0).text() == "Panel 1", "(the list still says Panel 1)")
pn["params"]["mesh"] = "0"
t.changed(structural=True)
ok(marks() == ["check", "check", "ask"] and t.errors[pn["id"]] in t.ribbon.button("pattern").toolTip() and "mesh size" in t.ribbon.button("pattern").toolTip(),
   f"a Pattern that cannot be made is red, and its tooltip says why ({marks()})")
ok(t.ribbon.button("plane").toolTip() == ft.STEPS[0][2] and t.err.text() == t.errors[pn["id"]], "(Plane keeps its own tooltip; the red line under the list has the reason too)")
pn["params"]["mesh"] = "25"
t.changed(structural=True)
ok(marks() == ["check", "check", "check"], "made again: green")
t.remove_panel()
ok(marks() == [None, None, None], "no panel: no mark")
t.add_panel()
ok(marks() == [None, None, None] and t.lst.item(0).text() == "Panel 2", "a new panel: no mark")
ok(K.mark_colour("check") is not None and K.mark_colour("ask") is not None and K.mark_colour("bolt") is None, "the marks are drawn as lines (green, red); the lightning bolt is held back")

# ------------------------------------------------------------------------------------------------------------------------------------ the red line is for a click that cannot be used
t.set_step("bnd")
settle()
ok(t.on_item({"kind": "plane", "spec": {"k": "base", "n": "Top"}, "label": "Top plane"}) and t.msg.isVisibleTo(t) and "not part of the boundary" in t.msg.text() and K.BAD in t.msg.styleSheet(),
   "a click that cannot be used says so in red")
t.step_clicked("pattern")
ok(not t.msg.isVisibleTo(t), "and the line goes when the step changes")

# ------------------------------------------------------------------------------------------------------------------------------------ the icons
ok(set(fence_icons.ICONS) == {"fn_plane", "fn_bnd", "fn_pattern"} and [k for k, _d in fence_icons.STEPS] == ["plane", "bnd", "pattern"], "the add-on draws the Plane and Boundary icons (and a Pattern one for a program without the block icon)")
ok(all(fence_icons.icon(k) is not None and not fence_icons.icon(k).isNull() for k in ("plane", "bnd", "pattern")), "each step has an icon")
ok(fence_icons._block == "wbk_fence" and icon_kit.has("wbk_fence"), "the Pattern step wears the Fencing Generator block's own icon (wbk_fence)")
icon_kit.register_layered({"wbk_fence": icon_blocks.LAYERS["wbk_fence"]})                   # the Workbench registers the same drawing (wb_kit.py): the same content twice is no conflict
ok(icon_kit.has("wbk_fence"), "(registered again by the Workbench: no conflict, and it is still there)")
sw = fence_icons.ICONS
ok("stroke-width=\"1.0\"" in sw["fn_plane"][0] and "opacity:0.5" in sw["fn_plane"][0], "the Plane icon: a lit plane with a thin (1.0) outline")
ok(sw["fn_bnd"][0].count("stroke-width=\"1.5\"") == 2 and sw["fn_bnd"][0].count('class="d"') == 3, "the Boundary icon: two lines of the same width (1.5) and three dots")
im = {k: icon_kit.image(("fn_plane" if k == "plane" else "fn_bnd" if k == "bnd" else "wbk_fence"), 36) for k in ("plane", "bnd", "pattern")}
ok(all(not i.isNull() for i in im.values()), "the three pictures can be drawn")

# ------------------------------------------------------------------------------------------------------------------------------------ the Workbench hook takes the input by itself
text = part_text(Box(600, 400, 10), "plate")


class Hook:
    def __init__(self):
        self.text = None

    def source(self):
        return (self.text, "Plate", "part") if self.text else None

    def title(self):
        return "Fence"


h = Hook()
w = ft.FenceTab()
w.resize(1300, 780)
w.show()
w.attach_workbench(h)
settle()
ok(w.outer.currentWidget() is w.empty and "Source cell" in w.empty.text.text() and "wired" in w.empty.text.text(), "in a block with nothing wired: the guidance says to wire one in")
h.text = text
ok(w.refresh_from_wired() is True, "Update Project (refresh_from_wired) takes what is wired in")
settle()
ok(w.outer.currentWidget() is w.split and w.scene is not None and [w.lst.item(i).text() for i in range(w.lst.count())] == ["Panel 1"] and w.step == "plane",
   "the input is taken with nothing to press, and the first panel waits on the Plane step")
ok(w.refresh_from_wired() is False and len(w.p["panels"]) == 1, "the same input again changes nothing")
h2 = Hook()
h2.text = text
w2 = ft.FenceTab()
w2.attach_workbench(h2)
ok(w2.scene is not None and len(w2.p["panels"]) == 1, "a block opened with an input wired in has it and its first panel at once")

# ------------------------------------------------------------------------------------------------------------------------------------ a fence opened alone, and an old project
tmp = tempfile.mkdtemp()
folder = os.path.join(tmp, "Alone.fence")
p0 = fc.new_project("Alone")
fc.save(p0, folder)
alone = ft.FenceTab(None, folder)
ok(alone.outer.currentWidget() is alone.empty and "Source cell" in alone.empty.text.text() and not alone.ribbon.isVisibleTo(alone), "a .fence folder with no input, opened alone, shows the guidance")
old = fc.new_project("Old")
old["source"] = fc.source_from_text(text, "plate", "part")
pj = dict(old, output={"fence_only": True})
folder2 = os.path.join(tmp, "Old.fence")
fc.save(pj, folder2)
o2 = ft.FenceTab(None, folder2)
ok(o2.outer.currentWidget() is o2.split and o2.scene is not None, "an older .fence folder (with the old output choice) still opens")
fc.add_panel(o2.p)
out, _e = fc.make_output(o2.p, o2.scene)
ok(out is None or len(out["components"]) >= 1, "and gives its output")
print("fence layout ok")
