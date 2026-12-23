"""Linked standalones (wb_linked.py): a Part or Assembly block is SAVED AS A LINKED STANDALONE (a .gpd / .gpa that its project rewrites on every save when the block changed); another project
drops the file on its workspace or inserts it into an assembly and FOLLOWS it (read-only copy kept inside, renewed when the file changes, nothing solved); to edit it the original project is
opened at the block; a chain part file -> assembly file -> project stays current with the origin projects closed; Break link makes an editable copy; a lost file or origin keeps the copy.
python test_wb_linked.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import json
import os
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
shutil.copytree(os.path.join(HERE, "dev_addons", "workbench"), os.path.join(DEV, "workbench"), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)

from PyQt6.QtWidgets import QApplication, QMessageBox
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
import gpd_app
import pm_app
import pm_model as pm
import sk_tools as sk
import wb_import
import wb_linked as wl
import wb_nodes
import wb_parts
import wb_project as wp
import wb_tab
import PyQt6.QtWidgets as qw
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
T = tempfile.mkdtemp(prefix="opara_lnk_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)
assembly.AssemblyWindow.ask_rebuild = lambda self, names: True


def box_json(rect, depth):
    d = pm.Document()
    d.params = {"H": str(depth)}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    sk.add_rect_corner(m, rect[0], rect[1])
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    return json.loads(d.to_json())


def height(w, c):
    return w.solid_of(c).bounding_box().size.Z


def new_tab():
    return shell.new_addon_tab("workbench", None)


def save_as(tab, path):
    qw.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (path, ""))
    return tab.save(True)


def edit_part(tab, node, depth):
    pe = tab.open_cell(node.id, "geometry")
    pe.doc.params["H"] = str(depth)
    pe.update_all()
    return tab.sync_editors()


def entry(win_or_obj, prefix):
    parts = win_or_obj.asm.parts if hasattr(win_or_obj, "asm") else win_or_obj["parts"]
    return next(v for v in parts.values() if v.get("name", "").startswith(prefix))


def tree_texts(w):
    out = []
    root = w.tree.topLevelItem(0)
    for i in range(root.childCount()):
        ch = root.child(i)
        if ch.text(0).startswith("Components"):
            out = [ch.child(j).text(0) for j in range(ch.childCount())]
    return out


def stamp(path):
    return os.stat(path).st_mtime_ns


# ------------------------------------------------------------------------------------------------------------------------------------ the file itself
obj0 = box_json(((0, 0), (60, 40)), 10)
fp0 = wl.fingerprint(obj0)
marked = dict(obj0)
marked[wl.MARK] = {"version": 1, "origin": {"project": "x"}, "fp": "y"}
ok(wl.fingerprint(marked) == fp0 and wl.without_marker(marked) == obj0, "the mark is not part of what a file's fingerprint is")
ok(wl.marker_of(marked)["origin"]["project"] == "x" and wl.marker_of(obj0) is None, "the mark is read; a file without it has none")
F0 = os.path.join(T, "w0", "one.gpd")
fpw = wl.write_file(F0, obj0, {"project": "p", "node": "n1", "title": "One", "kind": "part"})
raw0 = json.load(open(F0))
ok(fpw == fp0 and raw0[wl.MARK]["fp"] == fp0 and raw0[wl.MARK]["origin"]["node"] == "n1" and wl.without_marker(raw0) == obj0, "write_file keeps the object whole and adds the mark (the folder is made)")
ok(wl.is_linked_file(F0) and not wl.is_linked_file(os.path.join(T, "nothing.gpd")) and wl.kind_of_path("a.GPA") == "assembly", "a file with the mark is a linked standalone")
ok(not [f for f in os.listdir(os.path.dirname(F0)) if f.startswith(".opara-")], "no temporary file is left")
pm.Document.from_json(open(F0).read())
ok(True, "the core part loader reads a file with the mark (unknown fields are left)")
try:
    wl.read_file(os.path.join(T, "nothing.gpd"))
    ok(False, "a missing file is an error")
except wl.LinkError as ex:
    ok("could not be read" in str(ex), "a missing file is a clear error")
lk = wl.link_to(F0, os.path.join(T, "w0", "p.opara"))
ok(lk["rel"] == "one.gpd" and wl.find(lk, os.path.join(T, "w1", "p.opara")) == F0 and wl.find({"rel": "zz.gpd"}, os.path.join(T, "w0", "p.opara")) is None, "a link finds its file by the relative path, then by the full one")
ok(wl.file_token(lk) == wl.file_token(wl.link_to(F0, None)) and wl.file_token(lk).startswith("file:"), "a file's link id does not depend on the file it is written in")

# ------------------------------------------------------------------------------------------------------------------------------------ the origin project A
A = new_tab()
PA = A.project
nPlate = A.add_block("part", 60, 60, title="Plate", data={"doc": obj0})
nBlank = A.add_block("part", 60, 260, title="Blank")
LIB = os.path.join(T, "lib")
FPLATE = os.path.join(LIB, "Plate.gpd")
try:
    wl.publish(A, nPlate, FPLATE)
    ok(False, "an unsaved project cannot publish")
except wl.LinkError as ex:
    ok("Save the project first" in str(ex), "an unsaved project cannot publish: the file remembers which project it came from")
FA = os.path.join(T, "A", "projA.opara")
ok(save_as(A, FA), "project A is saved")
try:
    wl.publish(A, nBlank, os.path.join(LIB, "blank.gpd"))
    ok(False, "an empty block cannot publish")
except wl.LinkError as ex:
    ok("empty" in str(ex), "a block with nothing in it cannot be published")
ok(wl.publish(A, nPlate, FPLATE) == FPLATE and os.path.isfile(FPLATE), "the Plate block is saved as a linked standalone")
m = wl.marker_of(wl.read_file(FPLATE))
ok(m and m["origin"]["node"] == nPlate.id and m["origin"]["title"] == "Plate" and os.path.normcase(m["origin"]["project"]) == os.path.normcase(os.path.abspath(FA)), f"the file says which project and block made it ({m and m['origin']})")
ok(wl.is_published(nPlate) and wl.badge_of(nPlate) == "published", "the block says it is published")
try:
    wl.publish(A, nBlank, FPLATE)
    ok(False, "two blocks cannot write one file")
except wl.LinkError as ex:
    ok("already writes" in str(ex), "two blocks cannot write one file")
t0 = stamp(FPLATE)
time.sleep(0.05)
ok(A.save() and stamp(FPLATE) == t0, "saving again with the block unchanged does not touch the file")
ok(edit_part(A, nPlate, 25) == [nPlate.id], "the part is edited in A")
ok(stamp(FPLATE) == t0, "and the file does not change until A is saved")
time.sleep(0.05)
ok(A.save() and stamp(FPLATE) != t0, "saving A rewrites the standalone because the block changed")
f_obj = wl.read_file(FPLATE)
ok(wl.without_marker(f_obj) == nPlate.data["doc"] and wl.marker_of(f_obj)["fp"] == wl.fingerprint(f_obj), "the file holds the block's version")
ok(nPlate.data["pub"]["fp"] == wl.fingerprint(f_obj), "and the project remembers what it wrote")
raw = json.load(open(FA))
ok(raw["nodes"][0]["data"].get("pub", {}).get("file", {}).get("rel") == "../lib/Plate.gpd", f"the saved project has the link to its file ({raw['nodes'][0]['data'].get('pub')})")

# ------------------------------------------------------------------------------------------------------------------------------------ the using project B
B = new_tab()
PB = B.project
FB = os.path.join(T, "B", "projB.opara")
ok(save_as(B, FB), "project B is saved")
nB = wb_import.import_path(B, FPLATE, 60, 60)
ok(nB is not None and nB.kind == "part" and wl.is_linked_copy(nB) and wl.badge_of(nB) == "linked", "dropping the standalone on B makes a block that follows the file")
ok(nB.data["doc"] == nPlate.data["doc"] and nB.data["src"]["fp"] == wl.fingerprint(wl.read_file(FPLATE)), "the copy is inside B, and B knows which version of the file it holds")
ok(nB.data["src"]["origin"]["node"] == nPlate.id and os.path.normcase(wl.origin_project_path(B, nB)) == os.path.normcase(os.path.abspath(FA)), "B knows the origin project and block")
ok(PB.status(nB.id, "geometry") == wp.OK, f"the block is ready ({PB.status(nB.id, 'geometry')})")
ok(wl.check(B) == [], "nothing changed: nothing is pulled")
# opening the block opens the origin, not an editor
before = shell.tabs.count()
w = B.open_cell(nB.id, "geometry")
ok(w is A and shell.tabs.currentWidget() is A and shell.tabs.count() == before, "a double-click on a linked block shows the project that made it")
it = A.scene.items_by_id.get(nPlate.id)
ok(it is not None and it.isSelected(), "at that block")
ok(B.editor_of(nB.id) is None and not [n for n in PB.nodes.values() if n.id in B.editors], "no editor is opened for the linked copy")
ok("Open original project" in [a.text() for a in B.build_menu({"on": "node", "node": nB.id}).actions()] and "Save as linked standalone..." not in [a.text() for a in B.build_menu({"on": "node", "node": nB.id}).actions()], "the block's menu offers Open original project")
a_texts = [a.text() for a in A.build_menu({"on": "node", "node": nPlate.id}).actions()]
ok(any(t.startswith("Linked standalone: Plate.gpd") for t in a_texts) and "Stop saving it as a linked standalone" in a_texts, "and the origin's block shows that it is published")

# B has an assembly that takes the linked part wired in, so a change shows downstream
nAsm = B.add_block("assembly", 360, 60, title="Frame")
B.scene.make_link(nB.id, "geometry", nAsm.id, "parts")
wb_parts.choose_sources = lambda tab, its, parent=None: ("project", [i for i in its if i["name"] == "Plate"])
sw = B.open_cell(nAsm.id, "geometry")
sw.insert_dialog()
ok(len(sw.asm.components) == 1 and entry(sw, "Plate").get("link") == nB.id, "the linked part is wired into B's assembly and inserted linked to its block")
ok(abs(height(sw, sw.asm.components[0]) - 25) < 1e-6, "(it builds at the version of the file)")
B.sync_editors()
B.save()

# A edits and saves; B notices
time.sleep(0.05)
ok(edit_part(A, nPlate, 40) == [nPlate.id], "A edits the part again")
sig0 = wl.watch_sig(B)
ok(A.save(), "A is saved")
ok(wl.watch_sig(B) != sig0, "B can see from the file's time that something changed (cheap)")
ch = wl.check(B)
ok(ch == [nB.id], f"B takes the new version ({ch})")
ok(nB.data["doc"] == nPlate.data["doc"] and nB.data["src"]["fp"] == wl.fingerprint(wl.read_file(FPLATE)), "the block holds the file's new version")
ok(PB.status(nAsm.id, "parts") == wp.REFRESH, f"the assembly after it says refresh: nothing was solved ({PB.status(nAsm.id, 'parts')})")
ok(abs(height(sw, sw.asm.components[0]) - 25) < 1e-6, "the assembly still has the old copy until it is refreshed")
ok(wl.check(B) == [], "the same version is not pulled twice")
B.refresh_parts()
ok(wl.watch_sig(B) == B.link_sig, "coming back to the tab looks at the files and remembers what it saw")
B.update_project(only={nAsm.id}) if hasattr(B, "update_project") else None
sw.link_rebuild(ask=False)
ok(abs(height(sw, sw.asm.components[0]) - 40) < 1e-6, "Rebuild brings the change into the assembly")

# a plain file, and the project's own file
FPLAIN = os.path.join(T, "plain.gpd")
json.dump(obj0, open(FPLAIN, "w"))
nPlain = wb_import.import_path(B, FPLAIN, 60, 260)
ok(nPlain is not None and not wl.is_linked_copy(nPlain) and wl.badge_of(nPlain) is None, "a .gpd that no project published is imported as a plain copy, as before")
nSelf = wb_import.import_path(A, FPLATE, 60, 460)
ok(nSelf is not None and not wl.is_linked_copy(nSelf), "a project that brings in its own standalone gets a plain copy (it cannot follow a file it writes)")
A.scene.remove_nodes([nSelf.id])

# the table of a linked part cannot be driven from here
ok(isinstance(wb_nodes.adapter_for("part").refresh(B, nB, "table"), str), "a sheet cannot change a part that follows a file")

# ------------------------------------------------------------------------------------------------------------------------------------ saved and reopened; moved
B.sync_editors()
ok(B.save(), "B is saved with the linked block")
rawb = json.load(open(FB))
bn = next(n for n in rawb["nodes"] if n["id"] == nB.id)
ok(bn["data"]["src"]["file"]["rel"] == "../lib/Plate.gpd" and bn["data"]["src"]["origin"]["project"]["rel"] == "../A/projA.opara", "the links in the file are relative to the project")
shell.close_tab(shell.tabs.indexOf(B))
B2 = shell.open_path(FB)
nB2 = next(n for n in B2.project.nodes.values() if n.title == "Plate")
ok(wl.is_linked_copy(nB2) and nB2.data["doc"] == nPlate.data["doc"], "B reopens with the block still following the file")
# the file changes while B is closed: B follows it when it opens
time.sleep(0.05)
ok(edit_part(A, nPlate, 55) == [nPlate.id] and A.save(), "A changes and saves while B is closed")
shell.close_tab(shell.tabs.indexOf(B2))
B3 = shell.open_path(FB)
nB3 = next(n for n in B3.project.nodes.values() if n.title == "Plate")
ok(nB3.data["doc"] == nPlate.data["doc"] and "followed their files" in B3.line.text(), f"a project that is opened takes what the file holds now: {B3.line.text()[:110]}")
ok(B3.project.status(next(n for n in B3.project.nodes.values() if n.kind == "assembly").id, "parts") == wp.REFRESH, "and the cells after it say refresh")
B = B3
PB = B.project
nB = nB3

# ------------------------------------------------------------------------------------------------------------------------------------ an assembly standalone (the chain)
C = new_tab()
FC = os.path.join(T, "C", "projC.opara")
ok(save_as(C, FC), "project C is saved")
nAC = C.add_block("assembly", 360, 60, title="Machine")
swc = C.open_cell(nAC.id, "geometry")
ASK = {"how": "link"}
wb_parts.ask_link_or_copy = lambda win, path, title: ASK["how"]
swc.insert_files([FPLATE])
ent = entry(swc, "Plate")
ok(ent.get("file") and str(ent.get(al.LINK, "")).startswith("file:") and ent["file"]["rel"] == "../lib/Plate.gpd", f"a linked standalone inserted into an assembly follows the file ({ent.get('link')})")
ok(abs(height(swc, swc.asm.components[0]) - 55) < 1e-6, "it builds")
C.sync_editors()
ok(nAC.data["asm"]["parts"][am.embed_key(swc.asm.components[0]["path"])].get("file"), "the assembly block keeps the file's path")
swc.refresh_tree()
ok(any("Plate" in t and t.endswith("(linked)") for t in tree_texts(swc)), f"the tree says (linked) ({tree_texts(swc)})")
ASK["how"] = "copy"
swc.insert_files([FPLATE])
ok(sum(1 for v in swc.asm.parts.values() if v.get("name", "").startswith("Plate")) == 2 and any(not v.get("file") for v in swc.asm.parts.values()), "'Copy, don't link' makes a plain copy next to it")
ASK["how"] = None
n_before = len(swc.asm.components)
swc.insert_files([FPLATE])
ok(len(swc.asm.components) == n_before, "Cancel inserts nothing")
swc.snapshot()
swc.delete_component(swc.asm.components[-1]["id"])
C.sync_editors()
FASM = os.path.join(LIB, "Machine.gpa")
ok(C.save() and wl.publish(C, nAC, FASM) == FASM, "C saves its assembly as a linked standalone")
afile = wl.read_file(FASM)
pe_ = next(v for v in afile["parts"].values() if v.get("file"))
ok(pe_.get("link") is None and pe_["file"]["rel"] == "Plate.gpd", f"the assembly file keeps the part's path (from its own folder) and no block links ({pe_.get('file')})")
ok(wl.marker_of(afile)["origin"]["kind"] == "assembly", "(it is an assembly file)")

D = new_tab()
FD = os.path.join(T, "D", "projD.opara")
ok(save_as(D, FD), "project D is saved")
nD = wb_import.import_path(D, FASM, 60, 60)
ok(nD is not None and nD.kind == "assembly" and wl.is_linked_copy(nD), "the assembly standalone dropped on D follows the file")
ok(any(str(v.get(al.LINK, "")).startswith("file:") for v in nD.data["asm"]["parts"].values()), "its parts follow their files too")
dent = entry(nD.data["asm"], "Plate")
ok(dent["doc"] == nPlate.data["doc"], "and hold the part's version now")
nTop = D.add_block("assembly", 360, 60, title="Top")
D.scene.make_link(nD.id, "geometry", nTop.id, "parts")
D.save()
# the part changes at A (C and D... C stays open, then is closed): D follows through the chain with C closed
time.sleep(0.05)
ok(edit_part(A, nPlate, 70) == [nPlate.id] and A.save(), "A changes the part again")
shell.close_tab(shell.tabs.indexOf(C))
ch = wl.check(D)
ok(ch == [nD.id] and entry(nD.data["asm"], "Plate")["doc"] == nPlate.data["doc"], f"D sees the new part through the assembly file with C closed ({ch})")
ok(D.project.status(nTop.id, "parts") == wp.REFRESH, f"the assembly after it says refresh, nothing was solved ({D.project.status(nTop.id, 'parts')})")
ok(wl.has_file_entries(nD.data["asm"]), "(the chain is still there)")

# the origin of an assembly: Open original project
w = D.open_cell(nD.id, "geometry")
ok(os.path.normcase(w.path) == os.path.normcase(os.path.abspath(FC)) and w.project.nodes.get(nAC.id) is not None, "a double-click on the linked assembly opens project C at the Machine block")
C = w

# ------------------------------------------------------------------------------------------------------------------------------------ lost file, lost origin
os.rename(FPLATE, FPLATE + ".moved")
ok(wl.check(B) == [nB.id] and nB.data["src"].get("lost") and wl.badge_of(nB) == "link lost", "a file that is not there makes the link lost (and the block says so)")
ok(nB.data["doc"] is not None and PB.status(nB.id, "geometry") == wp.OK, "the block keeps its copy")
ok(wl.check(B) == [], "the loss is reported once")
swb = next((x for x in [B.editor_of(next(n for n in PB.nodes.values() if n.kind == "assembly").id)] if x is not None), None)
os.rename(FPLATE + ".moved", FPLATE)
ok(wl.check(B) == [nB.id] and not nB.data["src"].get("lost") and wl.badge_of(nB) == "linked", "the file comes back: the link follows again")
os.rename(FA, FA + ".moved")
B.say("")
ok(wl.open_origin(B, nB) is None and "was not found" in B.line.text(), f"an origin project that is not there says so and opens nothing ({B.line.text()[:90]})")
os.rename(FA + ".moved", FA)

# ------------------------------------------------------------------------------------------------------------------------------------ break link
asm_b = next(n for n in PB.nodes.values() if n.kind == "assembly")
ok(wl.break_link(B, nB) and not wl.is_linked_copy(nB) and wl.badge_of(nB) is None, "Break link makes it an ordinary block")
time.sleep(0.05)
ok(edit_part(A, nPlate, 80) == [nPlate.id] and A.save(), "A changes the part")
ok(wl.check(B) == [] or nB.id not in wl.check(B), "the broken link follows nothing")
ok(nB.data["doc"]["params"]["H"] != "80", "the copy stays as it was")
we = B.open_cell(nB.id, "geometry")
ok(isinstance(we, pm_app.MainWindow), "and a double-click now opens an editor")
nD2 = D.project.nodes[nD.id]
ok(wl.break_link(D, nD2) and not wl.has_file_entries(nD2.data["asm"]) and not any(str(v.get(al.LINK, "")).startswith("file:") for v in nD2.data["asm"]["parts"].values()), "breaking an assembly's link also makes its parts plain copies")
ok(not wl.break_link(D, nD2), "a block that follows nothing has no link to break")

# ------------------------------------------------------------------------------------------------------------------------------------ stop publishing; copies out of a project
ok(wl.unpublish(A, nPlate) and not wl.is_published(nPlate), "Stop saving as a linked standalone")
t1 = stamp(FPLATE)
time.sleep(0.05)
edit_part(A, nPlate, 90)
A.save()
ok(stamp(FPLATE) == t1, "the file is not written any more (what follows it keeps the last version)")
nPub = A.add_block("part", 300, 300, title="Pub", data={"doc": obj0})
wl.publish(A, nPub, os.path.join(LIB, "Pub.gpd"))
A.save()
FPROJ = os.path.join(T, "copy.opara")
A.project.write(FPROJ)
E = new_tab()
save_as(E, os.path.join(T, "E", "projE.opara"))
made = wb_import.import_path(E, FPROJ)
ok(made is not None and not any(wl.is_published(n) or wl.is_linked_copy(n) for n in E.project.nodes.values()), "blocks brought in from another project file are plain copies: two projects never write one file")

# ------------------------------------------------------------------------------------------------------------------------------------ Save As
nPub_path = wl.find(nPub.data["pub"]["file"], A.path)
ok(os.path.normcase(nPub_path) == os.path.normcase(os.path.join(LIB, "Pub.gpd")), "(the published block's file)")
FA2 = os.path.join(T, "A2", "projA2.opara")
ok(save_as(A, FA2), "A is saved under another name")
ok(nPub.data["pub"]["file"]["rel"] == "../lib/Pub.gpd", f"the links are worked out from the new place ({nPub.data['pub']['file']})")
mm = wl.marker_of(wl.read_file(nPub_path))
ok(os.path.normcase(mm["origin"]["project"]) == os.path.normcase(os.path.abspath(FA2)), f"the file now says it comes from the new project ({mm['origin']['project'][-12:]})")
ok("written by another project until now" in A.line.text() and "Pub.gpd" in A.line.text(), f"and the save says it took the file over: {A.line.text()[:170]}")

print()
print("FAILED" if FAILS else "all ok", len(FAILS))
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
