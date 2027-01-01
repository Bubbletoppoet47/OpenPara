"""Truss Generator: every member survives being saved and read back (the "4 rails in the truss, 3 in the assembly" bug).

The project is the 4 Rail truss of test_data/truss_four_rail (ten members, four of them crimped pipe rails).  A shape can be valid in memory and come back from the saved BREP
text with one edge that no longer fits its face; the part then refused to load it ("not a valid solid"), the assembly skipped the part without a word and drew 3 rails.
Checks: every member of the truss, saved and read back, is a valid solid; the repair changes the volume by a few millionths only and only where it was needed; the part loader
repairs a stored shape before it refuses it; the truss in an assembly draws all ten members; a member that cannot be saved is red in the member list, left out of the exports and told;
an assembly that cannot draw a part says "9 of 10 parts drawn" (tree, tooltip, status bar) instead of drawing 3 rails in silence."""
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
faulthandler.dump_traceback_later(400, exit=True)
from PyQt6.QtWidgets import QApplication, QMessageBox

INFO = []
QMessageBox.warning = staticmethod(lambda *a, **k: INFO.append(a[2]))
QMessageBox.information = staticmethod(lambda *a, **k: INFO.append(a[2]))
app = QApplication([])
import asm_model as am
import asm_sub
import assembly
import exchange as ex
import pm_model as pm
import truss_core as tc
import truss_tab as tt

T = tempfile.mkdtemp()
FOLDER = os.path.join(HERE, "test_data", "truss_four_rail")


def ok(cond, what):
    assert cond, what
    print("ok  ", what)


def settle():
    for _ in range(3):
        app.processEvents()


def load_project():
    p = tc.load(FOLDER)
    sk = p["sketch"]
    return p, tc.SketchSource(sk["doc"], sk["sid"])                       # (changed with the rebuilt Truss Generator: one sketch, no frame kept in the truss)


P, SRC = load_project()
IDS = [m["id"] for m in P["members"]]
ok(len(IDS) == 10, "the project has ten members (four of them crimped pipe rails)")

# 1. every member, saved and read back, is a valid solid
B = tc.Built(P, SRC, "Default")
ok(not B.errors and sorted(B.members) == sorted(IDS), "all ten members are built, none is told as an error")
bad = [mid for mid in IDS if not ex.unpack(ex.pack(B.placed(mid))).is_valid]
ok(not bad, f"every member, saved and read back, is a valid solid (not valid after reload: {bad})")
ok(all(B.placed(mid).is_valid for mid in IDS), "and every member is valid in memory too")

# 2. the repair changes nothing but what needed it, and by a few millionths
orig = tc.Member.make_storable
tc.Member.make_storable = lambda self: True                       # the old behaviour: the build as it comes
RAW = tc.Built(P, SRC, "Default")
tc.Member.make_storable = orig
raw_bad = [mid for mid in IDS if not ex.unpack(ex.pack(RAW.placed(mid))).is_valid]
print("NOTE without the repair, these members do not read back as valid solids:", raw_bad or "none (this OpenCascade does not need it)")
for mid in IDS:
    v0, v1 = RAW.placed(mid).volume, B.placed(mid).volume
    if mid in raw_bad:
        ok(abs(v1 - v0) / v0 < 1e-4, f"{mid}: repaired, the volume changed by {abs(v1 - v0) / v0 * 100:.5f} % (under 0.01 %)")
    else:
        ok(v1 == v0, f"{mid}: read back fine, so it is untouched")
    ok(len(RAW.placed(mid).faces()) == len(B.placed(mid).faces()), f"{mid}: same number of faces")

# 3. the part loader repairs a stored shape before it refuses it
for mid in raw_bad[:1]:
    d = pm.Document()
    d.add(pm.new_feature("imported", brep=ex.pack(RAW.placed(mid)), source="Truss Generator", name=mid))
    d.rebuild()
    ok(d.solid is not None and d.solid.is_valid, f"{mid}: a part holding the shape as it was saved loads, repaired")
d = pm.Document()
d.add(pm.new_feature("imported", brep="AAAA", source="x", name="x"))
d.rebuild()
ok(d.solid is None and "could not be read" in " ".join(d.status.values()), "a stored shape that cannot be read at all is still told, not made up")

# 4. the truss in an assembly draws all ten members
ASM, ERR = tc.embedded_assembly(P, SRC)
ok(ASM is not None and not ERR and len(ASM["components"]) == 10, "the truss as an assembly has ten components")


def outer(asm_dict, name):
    a = am.Assembly()
    path = a.embed_part("Truss", "assembly", asm_dict)
    a.add_component(path, name="Truss", fixed=True)
    f = os.path.join(T, name + ".gpa")
    with open(f, "w", encoding="utf-8") as h:
        h.write(a.to_json())
    return f


def window(f):
    w = assembly.AssemblyWindow(path=f)
    w.resize(1200, 800)
    w.show()
    settle()
    w.update_all(True)
    settle()
    return w


def tree_text(w):
    out = []

    def walk(it):
        out.append(it.text(0))
        for i in range(it.childCount()):
            walk(it.child(i))
    for i in range(w.tree.topLevelItemCount()):
        walk(w.tree.topLevelItem(i))
    return out


w = window(outer(ASM, "whole"))
c = w.asm.components[0]
sub = w.part_doc(c)
ok(getattr(sub, "total", 0) == 10 and not sub.missing and len(sub.leaf_names) == 10, "the sub-assembly draws 10 of 10 members")
ok(not any("✖" in t for t in tree_text(w)), "nothing is marked in the tree")
ok(len(sub.leaf_bodies) == 10, "and holds ten bodies")
for mid in ("m4", "m5", "m6", "m7"):                                # the four rails: each is drawn, with the volume it has in the truss
    nm = f"Member_{mid[1:]}"
    body = next((s_ for n, s_, _m in sub.leaf_bodies if n == nm), None)
    ok(body is not None and abs(body.volume - B.placed(mid).volume) / B.placed(mid).volume < 1e-4, f"rail {nm} is drawn, with its volume")
w.close()

# 5. an assembly that cannot draw a part says so
broken = json.loads(json.dumps(ASM))
victim = next(k for k, v in broken["parts"].items() if v.get("kind") == "part" and v["name"] == "Member_5")
for f_ in broken["parts"][victim]["doc"]["features"]:
    if f_.get("kind") == "imported":
        f_["brep"] = "AAAA"
w2 = window(outer(broken, "broken"))
c2 = w2.asm.components[0]
sub2 = w2.part_doc(c2)
ok(sub2.total == 10 and len(sub2.missing) == 1 and sub2.missing[0][0] == "Member_5", "the sub-assembly knows that Member_5 has no shape")
ok("could not be read" in sub2.missing[0][1], f"and why: {sub2.missing[0][1][:70]}")
ok(len(sub2.leaf_names) == 9, "nine are drawn")
texts = tree_text(w2)
ok(any("9 of 10 parts drawn" in t for t in texts), "the tree says 9 of 10 parts drawn at the sub-assembly")
ok(any("Member_5" in t and "no shape" in t for t in texts), "and names Member_5 under Parts inside")
ok("9 of 10" in w2.statusBar().currentMessage(), f"the status bar says it: {w2.statusBar().currentMessage()[:90]}")
w2.close()

# 6. a member that cannot be saved is red, left out of the exports and told
m5 = "m5"
orig = tc.Member.make_storable
tc.Member.make_storable = lambda self: False if self.m["id"] == m5 else orig(self)
try:
    B6 = tc.Built(P, SRC, "Default")
    ok(m5 in B6.errors and "cannot be saved" in B6.errors[m5] and m5 not in B6.members and len(B6.members) == 9, "the member is told as an error and not built: " + B6.errors.get(m5, "")[:60])
    asm6, err6 = tc.embedded_assembly(P, SRC)
    ok(len(asm6["components"]) == 9 and any(m5 in k for k in err6), "the assembly made from the truss has nine components and tells the missing one")
    folder = os.path.join(T, "proj")
    shutil.copytree(FOLDER, folder)
    t = tt.TrussTab(None, folder)
    settle()
    i = next(i for i, m in enumerate(t.p["members"]) if m["id"] == m5)
    ok(t.mtable.item(i, 0).foreground().color().name() == "#c92a2a", "the member is red in the member list")
    ok("cannot be saved" in t.mtable.item(i, 0).toolTip(), "with the reason as its tooltip")
finally:
    tc.Member.make_storable = orig

shutil.rmtree(T, ignore_errors=True)
print("all ok")
