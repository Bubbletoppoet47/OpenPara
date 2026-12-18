"""Visualize's Picture size list goes up to 20K (AUD-45; Ian: 'all the way up, whatever my setup can run'; 14K gave no available memory).  The presets, the boxes they fill, the project
that keeps the numbers (and shows the same preset again), and the note under the list: how much memory the computer needs and, from 8K up, that the picture is drawn in strips.
python test_visualize_sizes.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(250, exit=True)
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
import render_core as rc
import render_studio as st
T = tempfile.mkdtemp(prefix="opara_sizes_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, T, True)


def settle():
    for _ in range(4):
        app.processEvents()


names = [t for t, _w, _h in st.SIZES]
ok(names[-1] == "Custom" and st.SIZES[-1][1:] == (0, 0), "Custom is still the last entry")
ok(all(w >= 1 and h >= 1 for _t, w, h in st.SIZES[:-1]) and len({(w, h) for _t, w, h in st.SIZES}) == len(st.SIZES), "every preset has a size, none twice")
for label, w, h in (("8K", 7680, 4320), ("12K", 11520, 6480), ("14K", 13440, 7560), ("16K", 15360, 8640), ("20K", 19200, 10800)):
    ok((f"{w} x {h} ({label})", w, h) in st.SIZES, f"the list has {label}: {w} x {h}")
ok(all(abs(w / h - 16 / 9) < 1e-3 for _t, w, h in st.SIZES if "K)" in _t), "the K sizes are all 16:9")
ok([w for _t, w, h in st.SIZES if "K)" in _t] == sorted(w for _t, w, h in st.SIZES if "K)" in _t), "listed from small to big")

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

for label, w, h in (("8K", 7680, 4320), ("12K", 11520, 6480), ("14K", 13440, 7560), ("20K", 19200, 10800)):
    i = names.index(f"{w} x {h} ({label})")
    v.o_size.setCurrentIndex(i)
    settle()
    ok((v.o_w.value(), v.o_h.value()) == (w, h) and not v.o_w.isEnabled(), f"{label}: the boxes say {w} x {h} and are locked")
    ok((v.proj["render"]["width"], v.proj["render"]["height"]) == (w, h), f"{label}: the project has it")
    txt = v.o_mem.text()
    need = rc.host_memory(w, h)
    ok(not v.o_mem.isHidden() and f"{need / 1e9:.1f} GB" in txt, f"{label}: the note says {need / 1e9:.1f} GB of the computer's memory: {txt}")
    strips = len(rc.strips(w, h))
    ok((f"{strips} strips" in txt) == (strips > 1), f"{label}: {strips} strip(s) and the note {'says so' if strips > 1 else 'says nothing about strips'}")
ok(rc.host_memory(13440, 7560) < 4e9 and rc.host_memory(19200, 10800) < 7e9, f"14K needs {rc.host_memory(13440, 7560) / 1e9:.1f} GB and 20K {rc.host_memory(19200, 10800) / 1e9:.1f} GB (the old finishing step alone needed 8 GB at 14K)")
ok(rc.host_memory(13440, 7560, True) > rc.host_memory(13440, 7560) + 3e9, "the denoiser needs the whole picture at once: more")
v.o_den.setChecked(True)
settle()
ok("denoiser" in v.o_mem.text() and f"{rc.host_memory(19200, 10800, True) / 1e9:.1f} GB" in v.o_mem.text(), "ticking the denoiser changes the note at once: " + v.o_mem.text())
v.o_den.setChecked(False)
v.o_size.setCurrentIndex(names.index("1920 x 1080"))
settle()
ok(v.o_mem.isHidden(), "a small picture has no memory note")

# the project keeps the numbers, and the list shows the same preset again
v.o_size.setCurrentIndex(names.index("15360 x 8640 (16K)"))
settle()
ok(v.proj["render"]["width"] == 15360, "16K is in the project")
v.o_size.setCurrentIndex(names.index("1920 x 1080"))
settle()
v.proj["render"]["width"], v.proj["render"]["height"] = 15360, 8640            # what a saved project holds
v.push_to_controls()
settle()
ok(names[v.o_size.currentIndex()] == "15360 x 8640 (16K)" and not v.o_w.isEnabled(), "a project with 16K opens on the 16K entry")
v.proj["render"]["width"], v.proj["render"]["height"] = 1280, 720               # a project from before the new entries
v.push_to_controls()
settle()
ok(names[v.o_size.currentIndex()] == "1280 x 720", "an old project at 1280 x 720 shows its own entry")
v.proj["render"]["width"], v.proj["render"]["height"] = 5000, 3000
v.push_to_controls()
settle()
ok(names[v.o_size.currentIndex()] == "Custom" and v.o_w.isEnabled() and v.o_w.value() == 5000, "any other size shows Custom with its numbers")
v.o_size.setCurrentIndex(names.index("Custom"))
settle()
v.o_w.setValue(12000); v.o_h.setValue(5000)
settle()
ok((v.proj["render"]["width"], v.proj["render"]["height"]) == (12000, 5000) and v.o_w.isEnabled(), "Custom takes any size (12000 x 5000)")
print(f"\n{len(FAILS)} failed")
os._exit(1 if FAILS else 0)
