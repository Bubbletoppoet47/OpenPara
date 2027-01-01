"""A Truss Generator block gives the truss in two placements (wb_tools.truss_assembly, wb_parts.block_object): standing on the plane of its sketch for a 3D Assembly, the Fence and Chain
blocks and for anything that asks without saying who takes it, and laid flat in the XY plane for a 2D Assembly.  Only the placement differs: the same members, lengths and volumes.
(New with the rebuilt Truss Generator, ICN-5.  Linking a flat truss into the 2D simulations is separate work and not tested here.)
python test_wb_truss_flat.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(250, exit=True)
import json
import os
import shutil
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

from PyQt6.QtWidgets import QApplication, QMessageBox
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.information = staticmethod(lambda *a, **k: None)
import addons
import ext
addons.startup()
addons.register_extensions(ext)

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


import asm_model as am
import gpd_app
import pm_model as pm
import sk_tools as sk
import truss_core as tc
import wb_parts
import wb_tools
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
P = W.project
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)


def front_doc():
    """A part with one sketch of a triangle on the FRONT plane (it stands up: its lines have z)."""
    d = pm.Document()
    s = d.add(pm.new_feature("sketch", plane={"base": "Front"}))
    d.rebuild()
    m = d.models[s["id"]]
    l1 = sk.add_line(m, (0, 0), (3000, 0))
    l2 = sk.add_line(m, (3000, 0), (1500, 800))
    l3 = sk.add_line(m, (1500, 800), (0, 0))
    a0, a1 = m.lns[l1]
    b0, b1 = m.lns[l2]
    c0, c1 = m.lns[l3]
    sk.con(m, "coincident", [("pt", a1), ("pt", b0)])
    sk.con(m, "coincident", [("pt", b1), ("pt", c0)])
    sk.con(m, "coincident", [("pt", c1), ("pt", a0)])
    sk.solve_model(m)
    d.store_sketch(s["id"])
    return json.loads(d.to_json())


nP = W.add_block("part", 60, 60, title="Frame sketch", data={"doc": front_doc()})
nT = W.add_block("truss", 360, 60, title="Roof truss")
n3 = W.add_block("assembly", 700, 60, title="Hall")
n2 = W.add_block("assembly2d", 700, 260, title="Hall 2D")
ok(W.scene.make_link(nP.id, "geometry", nT.id, "sketch") is not None, "a Part on the Front plane is wired into the truss block")
tw = W.open_cell(nT.id, "document")
ok(tw is not None and len(tw.p["members"]) == 3, "the truss window has its three members by itself")
ok(wb_tools.truss_assembly(W, nT) is None, "with no profile on any member the truss gives nothing")
tw.new_profile()
for lid in list(tw.lines()):
    tw.line_picked(lid)
ok(W.sync_editors() == [nT.id], "the project takes the truss")


up = wb_tools.truss_assembly(W, nT)
flat = wb_tools.truss_assembly(W, nT, flat=True)
ok(up is not None and flat is not None and len(up["components"]) == 3 and len(flat["components"]) == 3, "the truss gives its three members standing up and laid flat")
ok(up != flat, "and the two are not the same: only the placement differs")
ok(wb_tools.truss_assembly(W, nT) is up or wb_tools.truss_assembly(W, nT) == up, "asked again, the standing truss is the same (it is kept in the block)")
ok(wb_tools.truss_assembly(W, nT, flat=True) == flat, "and so is the flat one")
ok(up["components"] == flat["components"] and sorted(up["parts"]) == sorted(flat["parts"]) and up["parts"] != flat["parts"], "the same components and the same member parts, the placement is in the parts")

# the same through the block that takes it
o3, k3 = wb_parts.block_object(W, nT, into=n3)
o2, k2 = wb_parts.block_object(W, nT, into=n2)
o0, k0 = wb_parts.block_object(W, nT)
ok(k3 == k2 == k0 == "assembly", "a truss is given as an assembly to every block")
ok(o3 == up and o0 == up and o2 == flat, "a 3D Assembly and a call with no consumer get it standing, a 2D Assembly gets it flat")

# what an assembly that has the truss wired into its Parts cell is given
k1 = W.scene.make_link(nT.id, "document", n3.id, "parts")
ok(k1 is not None and wb_parts.link_sources_of(W, n3)[nT.id] == up, "link_sources_of gives the 3D Assembly the standing truss")
k2_ = W.scene.make_link(nT.id, "document", n2.id, "parts")
if k2_ is not None:
    ok(wb_parts.link_sources_of(W, n2)[nT.id] == flat, "and a 2D Assembly the flat one")
else:
    print("     (the 2D Assembly block takes no truss in its Parts cell: the placement is tested through block_object only)")
items = wb_parts.project_sources(W, exclude=n3.id)
ok([i["name"] for i in items if i["what"] == "truss"] == ["Roof truss"], "the chooser of Insert Component offers the truss")

# the placement itself: the members of the flat one lie in the XY plane, those of the standing one stand on the Front plane
import truss_core as tc2
folder = os.path.join(tempfile.mkdtemp(prefix="opara_flat_"), "x.truss")
import wb_project as wp
wp.unpack_folder(nT.data["files"], folder)
pj = tc2.load(folder)
bb_up = tc2.Built(pj, tc2.source_of(pj), "Default").assembly().bounding_box()
bb_fl = tc2.Built(pj, tc2.source_of(pj, "flat"), "Default").assembly().bounding_box()
ok(bb_up.size.Z > 700 and bb_up.size.Y < 80, f"standing on the Front plane: {bb_up.size.Y:.0f} deep, {bb_up.size.Z:.0f} high")
ok(bb_fl.size.Z < 80 and bb_fl.size.Y > 700, f"laid flat: {bb_fl.size.Y:.0f} in y, {bb_fl.size.Z:.0f} in z")
ok(abs(bb_up.size.X - bb_fl.size.X) < 1e-3, "the same length either way")
shutil.rmtree(os.path.dirname(folder), ignore_errors=True)

print("\nFAILED: " + "; ".join(FAILS) if FAILS else "\nALL OK")
os._exit(1 if FAILS else 0)
