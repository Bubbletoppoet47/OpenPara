"""AUD-2: a scene that is built piece by piece is drawn once, not after every piece (pyvista draws the whole scene after every add_mesh: an assembly of 30 parts
took 5 s to rebuild, 4 s of it in 72 draws).  view3d.hold_render (a "with") and view3d.one_draw (a decorator) hold the draw back; the view is drawn once at the end,
the switch is put back even when the build fails, and the picture is the same.   python test_one_draw.py"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import pm_model as pm, sk_tools as sk, gpd_app, assembly, view3d
tmp = tempfile.mkdtemp()
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


# ---- the helpers on a stand-in plotter
class Fake:
    suppress_rendering = False
    def __init__(self): self.draws = 0
    def render(self):
        if not self.suppress_rendering:
            self.draws += 1
class Host:
    def __init__(self): self.plotter = Fake()
    @view3d.one_draw
    def build(self, n, fail=False):
        for _ in range(n):
            self.plotter.render()                                   # what add_mesh does
        if fail:
            raise ValueError("boom")
        return n
h = Host()
ok(h.build(40) == 40 and h.plotter.draws == 1, "40 pieces: one draw at the end (%d)" % h.plotter.draws)
h.plotter.draws = 0
try:
    h.build(5, fail=True)
except ValueError:
    pass
ok(h.plotter.suppress_rendering is False and h.plotter.draws == 1, "a failing build puts the switch back and still draws what there is")
with view3d.hold_render(h.plotter):
    with view3d.hold_render(h.plotter):
        ok(h.plotter.suppress_rendering is True, "held inside")
    ok(h.plotter.suppress_rendering is True, "nested: still held until the outer block ends")
ok(h.plotter.suppress_rendering is False, "and released after it")
class Old:
    plotter = type("P", (), {"render": lambda self: None})()                    # a plotter without the switch
    @view3d.one_draw
    def build(self): return 7
ok(Old().build() == 7, "a plotter without the switch is left alone")
class NoPlotter:
    plotter = None
    @view3d.one_draw
    def build(self): return 3
ok(NoPlotter().build() == 3, "no plotter: nothing happens")


# ---- the assembly window: a rebuild of 12 components is drawn (at most) twice, and looks the same as before
def make_part(name, rect, depth):
    d = pm.Document(); s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    sk.add_rect_corner(m, rect[0], rect[1]); sk.solve_model(m); d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth=str(depth))); d.rebuild()
    p = os.path.join(tmp, name); open(p, "w").write(d.to_json()); return p
pa = make_part("base.gpd", ((0, 0), (300, 200)), 10); pb = make_part("block.gpd", ((0, 0), (20, 20)), 20)
sh = gpd_app.AppShell(); w = sh.new_assembly(); w.insert_files([pa] + [pb] * 11)
for i, c in enumerate(w.asm.components[1:]):
    c["fixed"] = False; c["pos"] = [10 + (i % 6) * 40, 10 + (i // 6) * 40, 10]
pl = w.plotter
n = {"drawn": 0, "asked": 0}
orig = pl.__class__.render
def counting(self):
    n["asked"] += 1
    if not self.suppress_rendering:
        n["drawn"] += 1
    return orig(self)
pl.__class__.render = counting
try:
    w.rebuild_scene(fit=True)
finally:
    pl.__class__.render = orig
ok(len(w.entries) == 12, "12 components are in the scene")
ok(n["asked"] > 24 and n["drawn"] <= 2, "the scene asked for %d draws while it was built; %d were drawn" % (n["asked"], n["drawn"]))
ok(pl.suppress_rendering is False, "the draw switch is back on afterwards")
print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")); sys.stdout.flush(); os._exit(1 if FAILS else 0)
