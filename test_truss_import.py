"""Truss Generator: the sketch comes from the Part wired into the block's Sketch cell, by itself.

Changed with the rebuilt Truss Generator (ICN-5), this test used to drive Import source / New project / Update from original / Clear sketch / Open sketch for editing, which are gone:
a truss takes the first sketch of the Part wired into its block when the block is opened (nothing to press), the Workbench's Update Project reads it again (members, joints and profiles
stay), nothing is read silently in between, the truss is named after its block, a truss with no wired Part shows where its sketch comes from, and a truss folder made by an older Truss
Generator is refused and not written over.  (The Workbench side of it is in test_wb_truss_link.py, test_cfg_ids.py and test_wb_project_save.py.)"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()
os.environ["OPARA_NO_UPDATE"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "truss"))
import faulthandler
faulthandler.dump_traceback_later(200, exit=True)
from PyQt6.QtWidgets import QApplication, QMessageBox, QFileDialog

INFO = []
QMessageBox.warning = staticmethod(lambda *a, **k: INFO.append(a[2]))
QMessageBox.information = staticmethod(lambda *a, **k: INFO.append(a[2]))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
DIALOGS = []
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (DIALOGS.append(a) or "", ""))
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (DIALOGS.append(a) or "", ""))
app = QApplication([])
import pm_model as pm
import sk_tools as sk
import truss_core as tc
import truss_tab as tt

T = tempfile.mkdtemp()


def ok(cond, what):
    assert cond, what
    print("ok  ", what)


def build_doc(extra=None):
    d = pm.Document(); d.params = {"Span": "3000"}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    l1 = sk.add_line(m, (0, 0), (3000, 0)); l2 = sk.add_line(m, (3000, 0), (1500, 800)); l3 = sk.add_line(m, (1500, 800), (0, 0))
    a0, a1 = m.lns[l1]; b0, b1 = m.lns[l2]; c0, c1 = m.lns[l3]
    sk.con(m, "coincident", [("pt", a1), ("pt", b0)]); sk.con(m, "coincident", [("pt", b1), ("pt", c0)]); sk.con(m, "coincident", [("pt", c1), ("pt", a0)])
    sk.con(m, "coincident", [("pt", a0), ("pt", 0)]); sk.con(m, "horizontal", [("ln", l1)]); sk.con(m, "dim_len", [("ln", l1)], value=3000.0, expr="Span", name="SpanDim")
    sk.solve_model(m); d.store_sketch(s["id"]); d.cfg_add_col("g:Span"); d.cfg_add("Wide"); d.cfg_set_cell("Wide", "g:Span", "4000"); d.cfg_apply("Default")
    if extra:
        d.cfg_add(extra)
    return d.to_json()


class Hook:
    """What a Workbench block gives its Truss Generator window."""
    def __init__(self, text, title="Roof truss"):
        self.text, self.name, self.taken = text, title, 0

    def take_text(self):
        self.taken += 1
        return self.text

    def title(self):
        return self.name


# ------------------------------------------------------------------------------------------------------------------------------------ nothing wired
t0 = tt.TrussTab()
h0 = Hook(None)
t0.attach_workbench(h0)
ok(h0.taken == 1 and t0.stack.currentWidget() is t0.empty and not t0.ribbon.isVisibleTo(t0) and "Sketch cell" in t0.empty.text.text(), "with no Part wired, the first screen says which cell to wire and there are no steps")
ok(t0.p["name"] == "Roof truss" and t0.p["members"] == [] and not DIALOGS, "the truss is named after its block, has no members, and nothing was asked")
ok(not any(hasattr(t0, n) for n in ("import_menu", "import_linked", "new_project", "refresh_from_sketch", "clear_sketch", "open_sketch_for_editing", "export_dialog", "rename_project", "lbl_sketch", "name_edit")),
   "and the Import / New project / Update / Clear / Open sketch / Export / name controls do not exist")

# ------------------------------------------------------------------------------------------------------------------------------------ a wired Part: taken when the block is opened
TEXT = build_doc()
folder = os.path.join(T, "Roof.truss")
tc.save(tc.new_project("Roof truss"), folder)
t = tt.TrussTab(None, folder)
h = Hook(TEXT)
t.attach_workbench(h)
ok(t.stack.currentWidget() is t.body and t.ribbon.isVisibleTo(t) and len(t.lines()) == 3 and len(t.p["members"]) == 3, "the window has the sketch of the wired Part at once: three lines, three members")
ok(all(m["profile"] is None for m in t.p["members"]) and t.sel_member == t.p["members"][0]["id"], "no member has a profile yet, and the first is selected")
ok(t.cfg.count() == 2 and t.cfg.isVisibleTo(t) and t.lbl_cfg.isVisibleTo(t), "two configurations: the chooser shows")
ok(os.path.isfile(os.path.join(folder, tc.SKETCH_FILE)) and not t.dirty and len(tc.load(folder)["members"]) == 3, "and the block's folder holds the sketch and the members already")
ok("taken from the wired part" in t.msg.text(), f"the status line says where it came from ({t.msg.text()})")
ok(t.step_marks() == {"profiles": "warn", "members": "warn", "joints": None}, f"the Profiles and Members steps are yellow, started and not finished: there is no profile yet ({t.step_marks()})")

# ------------------------------------------------------------------------------------------------------------------------------------ nothing is read again silently; Update Project reads it
t.new_profile()
for lid in list(t.lines()):
    t.line_picked(lid)
t.save()
t.config = "Wide"
t.load_source()
h2 = Hook(build_doc("Extra"))
t.attach_workbench(h2)                                           # the block is opened again: the truss already has its sketch
ok(h2.taken == 0 and t.cfg.count() == 2, "a truss that has its sketch does not read the wired Part again when it is opened")
rep = t.refresh_from_wired(h2.take_text())                        # Update Project
ok(rep is not None and not rep.get("first") and t.cfg.count() == 3 and "Extra" in [t.cfg.itemText(i) for i in range(t.cfg.count())], "Update Project reads it: the new configuration is there")
ok(len(t.p["members"]) == 3 and all(m["profile"] for m in t.p["members"]) and t.config == "Wide", "the members, their profiles and the configuration that was shown stay")
ok("new configurations: Extra" in t.msg.text(), f"and it says what changed ({t.msg.text()})")
ok(len(tc.load(folder)["members"]) == 3 and "Extra" in tc.source_of(tc.load(folder)).configs(), "and the folder has it")

# ------------------------------------------------------------------------------------------------------------------------------------ a truss folder of an older Truss Generator is refused, and not written over
old_folder = os.path.join(T, "Old.truss")
tc.save(tc.new_project("Old"), old_folder)
pj = json.load(open(os.path.join(old_folder, "project.json")))
pj["version"] = 3
open(os.path.join(old_folder, "project.json"), "w").write(json.dumps(pj))
before = open(os.path.join(old_folder, "project.json")).read()
to = tt.TrussTab(None, old_folder)
ok(to.load_error and "older Truss Generator" in to.load_error and to.stack.currentWidget() is to.empty and to.p["members"] == [], f"an old truss is not opened: {to.load_error}")
ok(to.save() is False and open(os.path.join(old_folder, "project.json")).read() == before, "and saving does not write over it")
to.attach_workbench(Hook(TEXT, "Old roof"))
ok(not to.load_error and len(to.p["members"]) == 3 and to.p["name"] == "Old roof" and "older Truss Generator" in to.msg.text(), "in a Workbench block the wired Part makes a new truss in its place, and the status line says the old one could not be opened")
ok(json.load(open(os.path.join(old_folder, "project.json")))["version"] == tc.VERSION, "which is saved in the current format")

shutil.rmtree(T, ignore_errors=True)
print("OK truss import")
os._exit(0)
