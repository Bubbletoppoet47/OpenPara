"""Typing in Visualize must be cheap.  Every letter typed in the 'File name start' box (and in every other box of the Render tab) asked the program to refresh the titles of ALL its tabs,
and that cost about 60 ms for every tab (the add-ons' manifests were read from disk again and again: 174,000 file reads for ten refreshes with six tabs open), so with a few windows open
each letter took a third of a second or more.  Now the add-on lists are remembered for two seconds (and forgotten at once when an add-on is installed or removed), and Visualize asks the
program for new titles only when its own title changed (the first letter that makes the project 'changed', a save).   python test_typing_cost.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import json
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation", "motor"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import addons
addons.NOT_RELEASED = ()
addons.startup()

from PyQt6.QtWidgets import QApplication, QMessageBox
app = QApplication([])
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard)
try:
    import pyvista, pyvistaqt
    pyvista.plotting.plotter.BasePlotter.render = lambda self, *a, **k: None
    pyvistaqt.rwi.QVTKRenderWindowInteractor.paintEvent = lambda self, ev: None
except Exception:
    pass

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


import gpd_app
import pm_model as pm, sk_tools as sk
import render_studio as st
T = tempfile.mkdtemp(prefix="opara_typing_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, T, True)


def settle():
    for _ in range(4):
        app.processEvents()


# ------------------------------------------------------------------------------------------------------------------------------ the add-on lists are remembered
calls = []
real = addons._manifest
addons._manifest = lambda folder: (calls.append(folder), real(folder))[1]
addons.invalidate()
k1 = addons.tab_kinds()
n_first = len(calls)
calls.clear()
for _ in range(20):
    k2 = addons.tab_kinds()
ok(n_first > 0 and not calls, f"the first question reads the manifests ({n_first}); twenty more read none ({len(calls)})")
ok(k1 == k2 and k1 is not k2, "the answer is the same, and a copy: a caller that changes it does not change what is remembered")
k2["nothing"] = {}
ok("nothing" not in addons.tab_kinds(), "a change made to an answer is not remembered")
addons.invalidate()
calls.clear()
addons.tab_kinds()
ok(len(calls) > 0, "invalidate() makes the next question read them again")
calls.clear()
addons.tab_kinds()
st_ = addons._read_state()
addons._write_state(st_)
addons.tab_kinds()
ok(len(calls) > 0, "writing the state of the add-ons (an install, a removal) forgets what was remembered")
addons._manifest = real

# ------------------------------------------------------------------------------------------------------------------------------ typing in Visualize
d = pm.Document()
s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
sk.add_rect_corner(m, (0, 0), (20, 20)); sk.solve_model(m); d.store_sketch(s["id"])
d.add(pm.new_feature("extrude", sketch=s["id"], depth="20")); d.rebuild()
pp = os.path.join(T, "block.gpd")
open(pp, "w").write(d.to_json())
sh = gpd_app.AppShell([])
sh.open_path(pp)
pw = sh.cur()
v = st.RenderStudio(shell=sh)
sh.add_tab(v)
settle()
ok(v.import_tab(pw) is True and v.proj is not None, "a part is in Visualize")
v.dirty = False
v.set_title()
asked = []
sh.timer.stop()                                                      # (the shell's own timer asks for the title of the tab on screen now and then, more often when the computer is busy: only what the tab asks for is counted)
real_refresh = sh.refresh_titles
sh.refresh_titles = lambda *a, **k: (asked.append(1), real_refresh(*a, **k))[1]
text = "Hall_view_final_01"
for i in range(1, len(text) + 1):
    v.o_prefix.setEditText(text[:i])
    settle()
ok(v.proj["output"]["name"] == text, f"what was typed is in the project: {v.proj['output']['name']}")
ok(len(asked) == 1, f"{len(text)} letters typed: the program was asked for new titles {len(asked)} time(s), when the project became 'changed'")
ok(v.windowTitle().startswith("* "), f"the title says the project is changed: {v.windowTitle()}")
asked.clear()
for w, val in ((v.o_exp, 1.5), (v.o_w, 1920), (v.o_spp, 64)):
    w.setValue(val)
    settle()
ok(not asked, "the other boxes of the Render tab do not ask either once the project is changed")
asked.clear()
v.dirty = False
v.set_title()
ok(len(asked) == 1 and not v.windowTitle().startswith("* "), "a save (the project is not changed any more) does ask, once")

print(f"\n{len(FAILS)} failed")
os._exit(1 if FAILS else 0)
