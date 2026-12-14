"""Save As takes over Export (save_as.py, pm_app.py, assembly.py, gpd_app.py): the file box offers the document's own type, STEP and STL; a STEP / STL file is written for the
configuration on screen, for the ones that are ticked or for all of them (one file each, <name>_<configuration>), built from a copy so the window stays as it is; characters
that a file name cannot hold are cleaned; a configuration without a solid is left out and said; File > Export is gone; in the editor of a Workbench block Save As writes a copy
that is not linked to anything and leaves the block alone.  python test_save_as_types.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(290, exit=True)
import json
import os
import shutil
import struct
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
shutil.copytree(os.path.join(HERE, "dev_addons", "workbench"), os.path.join(DEV, "workbench"), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

import numpy as np
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
MSGS = []
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
import addons
import ext
addons.startup()
addons.register_extensions(ext)

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


import asm_links as al
import asm_model as am
import assembly
import exchange as ex
import gpd_app
import pm_model as pm
import save_as
import sk_tools as sk
import wb_tab
app = QApplication([])
T = tempfile.mkdtemp(prefix="opara_sat_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)
vol = lambda s: sum(x.volume for x in s.solids())


def part_doc(L=20, names=(("Short", 10), ("Long", 40)), with_empty=False):
    """A 20 x 20 mm block L long (volume 400 L) with the configurations Default (L), Short, Long (and Empty: its extrude suppressed -> no solid)."""
    d = pm.Document()
    d.params = {"L": str(L)}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    sk.add_rect_corner(m, (0, 0), (20, 20))
    sk.solve_model(m)
    d.store_sketch(s["id"])
    e = d.add(pm.new_feature("extrude", sketch=s["id"], depth="L"))
    d.rebuild()
    d.cfg_add_col("g:L")
    for n, v in names:
        d.cfg_add(n)
        d.cfg_set_cell(n, "g:L", str(v))
    if with_empty:
        d.cfg_add_col(f"s:{e['id']}")
        d.cfg_add("Empty")
        d.cfg_set_cell("Empty", f"s:{e['id']}", True)
    d.cfg_apply("Default")
    d.rebuild()
    return d


def stl_x_size(path):
    b = open(path, "rb").read()
    n = struct.unpack("<I", b[80:84])[0]
    a = np.frombuffer(b[84:], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), count=n)
    xs = a["v"][:, :, 0]
    return float(xs.max() - xs.min()), n


class Options:
    """Stands in for the options box: ask_options returns what the test says."""
    answer = None
    asked = []


def fake_options(win, step):
    Options.asked.append(step)
    return None if Options.answer is None else dict(Options.answer, step=step)


save_as.ask_options = fake_options


def answer(path, flt=""):
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (path, flt))


# ------------------------------------------------------------------------------------------------------------------------------------ names
ok(save_as.kind_of("a.step") == "step" and save_as.kind_of("a.STP") == "step" and save_as.kind_of("a.stl") == "stl" and save_as.kind_of("a.gpd") == "native" and save_as.kind_of("a.gpa") == "native",
   "the extension says what a file is")
ok(save_as.kind_of("a", "STEP, exact solid (*.step *.stp)") == "step" and save_as.kind_of("a", "STL, triangle mesh (*.stl)") == "stl" and save_as.kind_of("a", "Part (*.gpd)") == "native",
   "a name with no extension follows the type the box had selected")
ok(save_as.kind_of("a.step", "STL, triangle mesh (*.stl)") == "step", "a typed extension wins over the selected type")
cn = save_as.clean_name
ok(cn('Tall/Wide: 3"?') == "Tall_Wide_ 3_" and cn("a<b>c|d*e") == "a_b_c_d_e" and cn("x\\y") == "x_y", f"the characters a file name cannot hold become _ ({cn('Tall/Wide: 3?')!r})")
ok(cn("") == "config" and cn("...") == "config" and cn("  ") == "config" and cn("Wide.") == "Wide" and cn("CON") == "CON_" and cn("nul.x") == "nul.x_", "empty, only dots, a trailing dot, a device name")
ok(cn("Wide") == "Wide" and cn("Über 2 (long)") == "Über 2 (long)", "an ordinary name stays as it is")
ok(save_as.file_for(os.path.join("d", "Hall.step"), "Wide") == os.path.join("d", "Hall_Wide.step") and save_as.file_for("Hall.stl", "A/B") == "Hall_A_B.stl", "<name>_<configuration><extension>")
ok(save_as.folder_for("x/Hall.stl") == "x/Hall" and save_as.folder_for("x/Hall.stl", "Wide") == "x/Hall_Wide", "the folder of the STL files of one component each")

# ------------------------------------------------------------------------------------------------------------------------------------ the File menu
sh = gpd_app.AppShell([])
acts = [a.text() for a in sh.menuBar().actions()[0].menu().actions()]
ok("Import STEP..." in acts and "Save As..." not in acts and sh.acts["save_as"] in sh.actions() and sh.top_block.save_btn.menu().actions()[1].text().startswith("Save As"),
   "Save As... is in the Save ▾ of the block and on Ctrl+Shift+S, not in the File menu; Import STEP... is there")
ok(not any("Export" in t for t in acts) and "export" not in sh.acts and not hasattr(sh, "export_file"), "File > Export is gone")

# ------------------------------------------------------------------------------------------------------------------------------------ a part with three configurations
pp = os.path.join(T, "block.gpd")
open(pp, "w").write(part_doc(with_empty=True).to_json())
sh.open_path(pp)
pw = sh.cur()
SAID = []
pw.say = lambda t, *a, **k: SAID.append(str(t))
ok(hasattr(pw, "doc") and pw.doc.cfg["names"] == ["Default", "Short", "Long", "Empty"], f"the part is open with four configurations ({pw.doc.cfg['names']})")
before = pw.doc.to_json()
nundo = len(pw.undo)
ok(abs(vol(pw.doc.solid) - 8000) < 1e-3, "the active configuration is Default (8000 mm3)")
# --- the file box, type STEP, the options box answers: the configuration on screen
answer(os.path.join(T, "now.step"), "STEP, exact solid (*.step *.stp)")
Options.answer, Options.asked = {"fuse": False, "each": False, "tol": 0.02, "ang": 0.2, "configs": None}, []
r = sh.save_now(True)
back = ex.read_step(os.path.join(T, "now.step"))
ok(r is not False and Options.asked == [True] and len(back) == 1 and abs(vol(back[0][1]) - 8000) < 1e-3, f"Save As, type STEP, the configuration on screen: one file, the same solid (asked {Options.asked})")
ok(pw.path == pp and not pw.is_dirty(), "the part keeps its file name and is not 'changed' by an export")
ok(pw.__dict__.get("_copy_only") is None, "the 'nothing was saved' mark is taken off again")
# --- all configurations, STEP
answer(os.path.join(T, "all.step"), "STEP, exact solid (*.step *.stp)")
Options.answer = {"fuse": False, "each": False, "tol": 0.02, "ang": 0.2, "configs": ["Default", "Short", "Long", "Empty"]}
MSGS.clear()
sh.save_now(True)
files = sorted(f for f in os.listdir(T) if f.startswith("all_"))
ok(files == ["all_Default.step", "all_Long.step", "all_Short.step"], f"all four configurations: three STEP files, one per configuration with a solid ({files})")
vs = {n: vol(ex.read_step(os.path.join(T, f"all_{n}.step"))[0][1]) for n in ("Default", "Short", "Long")}
ok(abs(vs["Default"] - 8000) < 1e-3 and abs(vs["Short"] - 4000) < 1e-3 and abs(vs["Long"] - 16000) < 1e-3, f"each file holds the solid of its configuration ({vs})")
ok(not os.path.exists(os.path.join(T, "all.step")) and not os.path.exists(os.path.join(T, "all_Empty.step")), "no file with the bare name, none for the configuration that has no solid")
ok(any("Empty" in m and "no solid" in m for m in SAID), f"the status line names the configuration that was left out ({SAID[-1:]})")
ok(pw.doc.to_json() == before and pw.doc.cfg["active"] == "Default" and len(pw.undo) == nundo, "the window, its document, its active configuration and its undo history are as they were")
ok(not pw.is_dirty(), "and it does not look changed")
# --- one ticked configuration
answer(os.path.join(T, "one.step"), "STEP, exact solid (*.step *.stp)")
Options.answer = {"fuse": False, "each": False, "tol": 0.02, "ang": 0.2, "configs": ["Long"]}
sh.save_now(True)
ok(sorted(f for f in os.listdir(T) if f.startswith("one")) == ["one_Long.step"], "one ticked configuration: one file, named after it")
# --- STL of two configurations, the lengths come out
answer(os.path.join(T, "m.stl"), "STL, triangle mesh (*.stl)")
Options.answer = {"fuse": False, "each": False, "tol": 0.02, "ang": 0.2, "configs": ["Short", "Long"]}
sh.save_now(True)
sx, n1 = stl_x_size(os.path.join(T, "m_Short.stl"))
lx, n2 = stl_x_size(os.path.join(T, "m_Long.stl"))
ok(n1 >= 12 and n2 >= 12 and abs(sx - 20) < 1e-3 and os.path.exists(os.path.join(T, "m_Long.stl")), f"STL, two configurations: two valid files ({n1}, {n2} triangles)")
ok(Options.asked[-1] is False, "the STL options box was asked for an STL")
# --- cancelled in either box: nothing is written and the part is untouched
n_files = len(os.listdir(T))
Options.answer = None
answer(os.path.join(T, "never.step"), "STEP, exact solid (*.step *.stp)")
ok(sh.save_now(True) is False and len(os.listdir(T)) == n_files, "the options box cancelled: nothing written, Save As says it did not save")
answer("")
ok(sh.save_now(True) is False and len(os.listdir(T)) == n_files, "the file box cancelled: nothing written")
# --- a name with characters a file name cannot hold
d2 = part_doc(names=(("Tall/Wide: 3\"?", 30),))
p2 = os.path.join(T, "odd.gpd")
open(p2, "w").write(d2.to_json())
sh.open_path(p2)
w2 = sh.cur()
answer(os.path.join(T, "odd.step"), "STEP, exact solid (*.step *.stp)")
Options.answer = {"fuse": False, "each": False, "tol": 0.02, "ang": 0.2, "configs": ["Tall/Wide: 3\"?"]}
sh.save_now(True)
odd = [f for f in os.listdir(T) if f.startswith("odd_")]
ok(odd == ["odd_Tall_Wide_ 3_.step"], f"the configuration's characters are cleaned in the file name ({odd})")
# --- the typed name has no extension: the type's is added
answer(os.path.join(T, "bare"), "STL, triangle mesh (*.stl)")
Options.answer = {"fuse": False, "each": False, "tol": 0.02, "ang": 0.2, "configs": None}
sh.save_now(True)
ok(os.path.exists(os.path.join(T, "bare.stl")), "a name typed without an extension gets the one of the selected type")
# --- Save As, the part's own type: the part moves to the new file (what it always did)
w2.doc.params["L"] = "21"
answer(os.path.join(T, "moved"), "Part (*.gpd)")
Options.asked = []
r = sh.save_now(True)
ok(r is not False and w2.path == os.path.join(T, "moved.gpd") and os.path.isfile(w2.path) and Options.asked == [], "Save As, type Part: the part is saved under the new name, no options box")
ok(not w2.is_dirty(), "and it is saved")
# --- the first Save of a part with no file: only its own type
sh.new_part()
nw = sh.cur()
seen = []
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (seen.append(a[3]), (os.path.join(T, "first.gpd"), ""))[1])
sh.save_now()
ok(seen == ["Part (*.gpd)"] and nw.path == os.path.join(T, "first.gpd"), f"Save on a part with no file offers the part type only ({seen})")
seen.clear()
nw.doc.params["Z"] = "1"
sh.save_now(True)
ok(seen and seen[0].count(";;") == 2 and "STEP" in seen[0] and "STL" in seen[0], f"Save As offers the part type, STEP and STL ({seen})")

# ------------------------------------------------------------------------------------------------------------------------------------ an assembly: two blocks, each in its own configuration
ap1 = os.path.join(T, "pa.gpd")
open(ap1, "w").write(part_doc(names=(("Short", 10), ("Long", 40))).to_json())
sh2 = gpd_app.AppShell([])
aw = sh2.new_assembly()
aw.embed = True
aw.insert_files([ap1, ap1])
A = aw.asm
c0, c1 = A.components[:2]
for c in (c0, c1):
    A.cfg_add_col(f"c:{c['id']}")
A.cfg_add("Tiny")
A.cfg_set_cell("Tiny", f"c:{c0['id']}", "Short")
A.cfg_set_cell("Tiny", f"c:{c1['id']}", "Short")
A.cfg_add("Huge")
A.cfg_set_cell("Huge", f"c:{c0['id']}", "Long")
A.cfg_set_cell("Huge", f"c:{c1['id']}", "Long")
aw.config_changed()
ok({"Default", "Tiny", "Huge"} <= set(A.cfg["names"]) and A.cfg["active"] == "Default", f"the assembly has Default, Tiny and Huge ({A.cfg['names']})")
tot = lambda items: sum(vol(s) for _n, s in items)
ok(abs(tot(save_as.items_in(aw, "Tiny")) - 2 * 4000) < 1e-3 and abs(tot(save_as.items_in(aw, "Huge")) - 2 * 16000) < 1e-3 and abs(tot(save_as.items_in(aw, "Default")) - 2 * 8000) < 1e-3,
   "items_in: the two blocks in each configuration (8000 / 16000 / 32000 mm3 together)")
ok(A.cfg["active"] == "Default" and aw.solid_of(aw.asm.components[0]) is not None and abs(vol(aw.solid_of(aw.asm.components[0])) - 8000) < 1e-3, "the window is still in Default, and its component still builds as Default")
abefore, dirty0 = aw.asm.to_json(), aw.is_dirty()
answer(os.path.join(T, "hall.step"), "STEP, exact solid (*.step *.stp)")
Options.answer = {"fuse": False, "each": False, "tol": 0.02, "ang": 0.2, "configs": ["Tiny", "Huge"]}
sh2.save_now(True)
ok(sorted(f for f in os.listdir(T) if f.startswith("hall_")) == ["hall_Huge.step", "hall_Tiny.step"], "an assembly, two configurations: two STEP files")
hv = {n: [round(vol(s)) for _x, s in ex.read_step(os.path.join(T, f"hall_{n}.step"))] for n in ("Tiny", "Huge")}
ok(hv == {"Tiny": [4000, 4000], "Huge": [16000, 16000]}, f"each holds the two solids of its configuration ({hv})")
ok(aw.asm.to_json() == abefore and aw.is_dirty() == dirty0 and not aw.path, f"the assembly is as it was (same data, same 'changed' state, no file name taken: {aw.path!r})")
answer(os.path.join(T, "each.stl"), "STL, triangle mesh (*.stl)")
Options.answer = {"fuse": False, "each": True, "tol": 0.02, "ang": 0.2, "configs": ["Tiny", "Huge"]}
sh2.save_now(True)
ft, fh = sorted(os.listdir(os.path.join(T, "each_Tiny"))), sorted(os.listdir(os.path.join(T, "each_Huge")))
ok(len(ft) == 2 and len(fh) == 2 and all(f.endswith(".stl") for f in ft + fh), f"STL, one file per component, two configurations: a folder for each with a file per component ({ft})")
ok(abs(stl_x_size(os.path.join(T, "each_Tiny", ft[0]))[0] - 20) < 1e-3 and abs(stl_x_size(os.path.join(T, "each_Huge", fh[0]))[0] - 20) < 1e-3, "(and they are meshes)")
answer(os.path.join(T, "hall2.gpa"), "Assembly (*.gpa)")
Options.asked = []
r = sh2.save_now(True)
ok(r is not False and aw.path == os.path.join(T, "hall2.gpa") and os.path.isfile(aw.path) and Options.asked == [], "Save As, type Assembly: the assembly moves to the new file")

# ------------------------------------------------------------------------------------------------------------------------------------ a block of a Workbench project: Save As is a copy with no links
W = sh2.tabs.widget(0) if hasattr(sh2.tabs.widget(0), "project") else None
if W is None:
    for fn in ext.hooks("shell.start"):
        fn(sh2)
    W = next((sh2.tabs.widget(i) for i in range(sh2.tabs.count()) if hasattr(sh2.tabs.widget(i), "project")), None)
ok(W is not None, "a Workbench project is open")
nP = W.add_block("part", 60, 60, title="Rod", data={"doc": json.loads(part_doc(names=(("Short", 10), ("Long", 40))).to_json())})
nA = W.add_block("assembly", 400, 60, title="Hall")
ok(W.scene.make_link(nP.id, "geometry", nA.id, "parts") is not None, "the part is wired into the assembly's Parts cell")
import wb_parts
bw = W.open_cell(nA.id, "geometry")
wb_parts.choose_sources = lambda tab, its, parent=None: ("project", [i for i in its if i["name"] == "Rod"])
bw.insert_dialog()
ok(len(bw.asm.components) == 1 and any(v.get("link") for v in bw.asm.parts.values()), "the assembly in the block holds a component that is linked to the part")
ok(getattr(bw, "in_block", False) and bw.path, f"its editor is a block editor with the workspace file ({bw.path})")
blk_path = bw.path
blk_before = bw.asm.to_json()
blk_file = open(blk_path, encoding="utf-8").read()
tabs_before = sh2.tabs.count()
cpath = os.path.join(T, "copy_of_hall.gpa")
sh2.tabs.setCurrentWidget(bw)
answer(cpath, "Assembly on its own, no links (*.gpa)")
seen = []
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (seen.append(a[3]), (cpath, ""))[1])
r = sh2.save_now(True)
ok(r is not False and os.path.isfile(cpath), "Save As in a block: the copy is written")
ok(seen and "no links" in seen[0] and "STEP" in seen[0] and "STL" in seen[0], f"the box names the type 'Assembly on its own, no links' and still offers STEP and STL ({seen})")
cobj = json.loads(open(cpath, encoding="utf-8").read())
ok(cobj["components"] and cobj["parts"] and not any(isinstance(v, dict) and v.get("link") for v in cobj["parts"].values()), "the copy has the components and their parts inside, and no link")
ok(any(v.get("link") for v in bw.asm.parts.values()), "the block's own assembly still has its link")
ok(bw.path == blk_path and bw.asm.to_json() == blk_before and open(blk_path, encoding="utf-8").read() == blk_file, "the tab stays on the block's file; the block and its file are as they were")
ok(sh2.tabs.count() == tabs_before and not bw.__dict__.get("_copy_only"), "no tab was opened or closed; the mark is off")
ok(al.linked(am.Assembly.from_json(open(cpath, encoding="utf-8").read()).parts) == {}, "the copy opened as an assembly has nothing linked")
answer(os.path.join(T, "hall_blk.step"), "STEP, exact solid (*.step *.stp)")
Options.answer = {"fuse": False, "each": False, "tol": 0.02, "ang": 0.2, "configs": ["Default"]}
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (os.path.join(T, "hall_blk.step"), "STEP, exact solid (*.step *.stp)"))
sh2.save_now(True)
ok(os.path.exists(os.path.join(T, "hall_blk_Default.step")) and bw.path == blk_path, "Save As, STEP, in a block: exported, the block's file untouched")
# a part opened from a block: also a copy
pwb = W.open_cell(nP.id, "geometry")
ok(pwb is not None and getattr(pwb, "in_block", False), "the part block's editor is open")
pb_path = pwb.path
pcopy = os.path.join(T, "rod_copy.gpd")
sh2.tabs.setCurrentWidget(pwb)
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (pcopy, "Part on its own (*.gpd)"))
r = sh2.save_now(True)
ok(r is not False and os.path.isfile(pcopy) and pwb.path == pb_path, "Save As in a part block: a copy is written, the tab stays on the block's file")
dc = pm.Document.from_json(open(pcopy, encoding="utf-8").read())
dc.rebuild()
ok(dc.cfg["names"] == pwb.doc.cfg["names"] and abs(vol(dc.solid) - 8000) < 1e-3, "the copy keeps the part's configurations and its solid")

print()
print("FAILED:" if FAILS else "all passed", *FAILS, sep="\n" if FAILS else " ")
os._exit(1 if FAILS else 0)
