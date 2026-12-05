"""Components of an assembly that FOLLOW a part kept somewhere else (asm_links.py, assembly.py): a copy stored in the assembly can carry a link; what changed and what is lost is
found from the originals; coming back to the assembly's tab asks "Rebuild?" (Not now is remembered for the same change), the Rebuild button renews without asking, a rebuild is ONE undo
step, the tree says linked / part changed / link lost, a plain copy and a linked copy of the same part are two things, and the links survive saving and reading the file.
What this cannot show: the Workbench that holds the originals (test_wb_asm_link.py).   python test_asm_links.py"""
import faulthandler
faulthandler.dump_traceback_later(250, exit=True)
import copy
import json
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtWidgets import QApplication, QMessageBox
app = QApplication([])
MSGS = []
QMessageBox.information = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.warning = staticmethod(lambda *a, **k: MSGS.append(a[2] if len(a) > 2 else ""))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
import asm_links as al
import asm_model as am
import gpd_app
import pm_model as pm
import sk_tools as sk

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def part(depth, w=60):
    d = pm.Document()
    d.params = {"H": str(depth)}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    sk.add_rect_corner(m, (0, 0), (w, 40))
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="H"))
    d.rebuild()
    return json.loads(d.to_json())


def height(w, c):
    return w.solid_of(c).bounding_box().size.Z


# ------------------------------------------------------------------------------------------------------------------------------------ the functions
P10, P25 = part(10), part(25)
parts = {"P1": {"kind": "part", "name": "Bar", "doc": copy.deepcopy(P10), "link": "n1"},
         "P2": {"kind": "part", "name": "Plain", "doc": copy.deepcopy(P10)},
         "P3": {"kind": "assembly", "name": "Sub", "asm": {"version": 1, "components": []}, "link": "n3"}}
ok(al.linked(parts) == {"P1": "n1", "P3": "n3"}, "linked: only the entries with a link (a plain copy has none)")
ok(al.stale(parts, {"n1": P10, "n3": parts["P3"]["asm"]}) == [] and al.lost(parts, {"n1": P10, "n3": parts["P3"]["asm"]}) == [], "nothing changed, nothing lost")
ok(al.stale(parts, {"n1": P25, "n3": parts["P3"]["asm"]}) == ["P1"], "a changed original makes its copy stale (and not the plain one, which has no link)")
ok(al.lost(parts, {"n1": P10}) == ["P3"], "an original that is not among the sources is a lost link")
ok(al.stale(parts, {}) == [], "a lost link is not stale (there is nothing to take)")
sg1 = al.signature(parts, {"n1": P25}, ["P1"])
ok(sg1 == al.signature(parts, {"n1": copy.deepcopy(P25)}, ["P1"]) and sg1 != al.signature(parts, {"n1": part(30)}, ["P1"]), "the signature is the same for the same change and another for another")
src = {"n1": P25, "n3": parts["P3"]["asm"]}
done = al.pull(parts, src)
ok(done == ["P1"] and parts["P1"]["doc"] == P25 and parts["P1"]["doc"] is not src["n1"], "pull takes the original's content (a copy of it, not the same object)")
ok(parts["P2"]["doc"] == P10, "the plain copy is not touched")
ok(al.pull(parts, src) == [], "and pulling again changes nothing")
c = copy.deepcopy(parts)
ok(al.strip(c) == 2 and al.linked(c) == {} and c["P1"]["doc"] == P25, "strip removes every link and keeps the content")

# ------------------------------------------------------------------------------------------------------------------------------------ the model
a = am.Assembly()
v_link = a.embed_part("Bar", "part", P10, link="n1")
v_plain = a.embed_part("Bar", "part", P10)
v_link2 = a.embed_part("Bar", "part", copy.deepcopy(P10), link="n1")
v_other = a.embed_part("Bar", "part", P10, link="n2")
ok(v_link != v_plain and v_link == v_link2 and v_other not in (v_link, v_plain), "a linked and a plain copy of the same part are two copies; the same link is shared; another link is another copy")
ok(a.parts["P1"].get("link") == "n1" and "link" not in a.parts[am.embed_key(v_plain)], "only the linked one has the field")
for v in (v_link, v_plain, v_other):
    a.add_component(v)
b = am.Assembly.from_json(a.to_json())
ok(al.linked(b.parts) == {am.embed_key(v_link): "n1", am.embed_key(v_other): "n2"}, "the links are written to the file and read back")

# ------------------------------------------------------------------------------------------------------------------------------------ the assembly window with a place that holds the originals
class Hook:
    def __init__(self):
        self.src, self.pulled_n, self.edited, self.fresh_calls = {}, 0, [], 0

    def sources(self, win, fresh=True):
        self.fresh_calls += 1 if fresh else 0
        return dict(self.src)

    def edit(self, win, lid):
        self.edited.append(lid)
        return "an editor"

    def describe(self, win, lid):
        return f"Block {lid}"

    def pulled(self, win):
        self.pulled_n += 1


sh = gpd_app.AppShell([])
w = sh.new_assembly()
w.embed = True
hook = Hook()
hook.src = {"n1": P10}
w.link_hook = hook
ASKED = []
ANSWER = {"yes": True}
w.ask_rebuild = lambda names: (ASKED.append(list(names)), ANSWER["yes"])[1]
w.insert_files([{"name": "Bar", "kind": "part", "text": json.dumps(P10), "link": "n1"}, {"name": "Bar", "kind": "part", "text": json.dumps(P10)}])
cl, cp = w.asm.components
ok(len(w.asm.parts) == 2 and w.asm.parts[am.embed_key(cl["path"])].get("link") == "n1" and "link" not in w.asm.parts[am.embed_key(cp["path"])], "inserting with a link makes a linked copy; without, a plain one")
ok(abs(height(w, cl) - 10) < 1e-6 and abs(height(w, cp) - 10) < 1e-6, "both build (height 10)")


def labels():
    out = {}
    root = w.tree.topLevelItem(0)
    for i in range(root.childCount()):
        ch = root.child(i)
        if ch.text(0).startswith("Components"):
            for j in range(ch.childCount()):
                out[ch.child(j).text(0)] = ch.child(j)
    return out


w.refresh_tree()
lab = labels()
ok(any(k.endswith("(linked)") for k in lab) and any(not k.endswith(")") or "(linked" not in k for k in lab), f"the tree says (linked) on the linked component only ({list(lab)})")
linked_item = next(v for k, v in lab.items() if "(linked)" in k)
ok("Follows Block n1" in linked_item.toolTip(0), f"and its tooltip says what it follows ({linked_item.toolTip(0)})")

ok(w.refresh_parts() is None and ASKED == [], "coming back to the tab with nothing changed asks nothing")

# a part changed: coming back to the tab asks
hook.src = {"n1": P25}
w.refresh_tree()
ok(any("(linked, part changed)" in k for k in labels()), "the tree says the part changed")
ANSWER["yes"] = False
w.refresh_parts()
ok(ASKED == [["Bar"]] and abs(height(w, cl) - 10) < 1e-6, f"coming back to the tab asks 'Rebuild?' with the part's name ({ASKED}), and Not now leaves the assembly as it was")
w.refresh_parts()
ok(len(ASKED) == 1, "the same change is not asked about again")
ok(hook.pulled_n == 0, "nothing was pulled")

# the Rebuild button renews without asking, as one undo step
n_undo = len(w.undo)
w.refresh_parts(manual=True)
ok(len(ASKED) == 1 and abs(height(w, cl) - 25) < 1e-6 and abs(height(w, cp) - 10) < 1e-6, "the Rebuild button renews the linked copy without asking (height 25) and not the plain one (10)")
ok(len(w.undo) == n_undo + 1 and hook.pulled_n == 1, "as one undo step, and the place that holds the originals is told")
w.refresh_tree()
ok(not any("part changed" in k for k in labels()), "the tree no longer says the part changed")
w.do_undo()
ok(abs(height(w, w.asm.components[0]) - 10) < 1e-6, "one Undo brings the old version back")
ok(al.linked(w.asm.parts) != {}, "and the link is still there")

# Yes in the question renews, and a new change after Not now is asked again
hook.src = {"n1": P25}
ANSWER["yes"] = True
ASKED.clear()
w.refresh_parts()
ok(ASKED == [["Bar"]] and abs(height(w, w.asm.components[0]) - 25) < 1e-6, "answering Rebuild renews the copy")
hook.src = {"n1": part(30)}
ANSWER["yes"] = False
w.refresh_parts()
hook.src = {"n1": part(40)}
w.refresh_parts()
ok(len(ASKED) == 3, f"after Not now, a different change is asked about again ({len(ASKED)} questions)")

# a link that is lost
hook.src = {}
w.refresh_tree()
lab = labels()
ok(any("(link lost)" in k for k in lab), f"an original that is not wired any more: the tree says (link lost) ({list(lab)})")
ASKED.clear()
w.refresh_parts()
w.refresh_parts(manual=True)
ok(ASKED == [] and abs(height(w, w.asm.components[0]) - 25) < 1e-6, "a lost link asks nothing and keeps the last copy")

# edit: the original when it is there, else the copy
hook.src = {"n1": P25}
w.sel_comp = w.asm.components[0]["id"]
r = w.edit_component()
ok(hook.edited == ["n1"] and r == "an editor", "Edit Component on a linked component opens the original's own editor")
ok(not w.embed_edit, "and does not make a copy to edit")
w.sel_comp = w.asm.components[1]["id"]
r2 = w.edit_component()
ok(hook.edited == ["n1"] and r2 is not None and len(w.embed_edit) == 1, "on a plain copy it edits the copy, as it always did")
hook.src = {}
w.sel_comp = w.asm.components[0]["id"]
r3 = w.edit_component()
ok(hook.edited == ["n1"] and r3 is not None and len(w.embed_edit) == 2, "on a lost link it edits the copy (and says so)")

# an assembly with no hook: a stored link means nothing, nothing is asked
w2 = sh.new_assembly()
w2.embed = True
w2.asm = am.Assembly.from_json(w.asm.to_json())
w2.wire(w2.asm)
w2.ask_rebuild = lambda names: (_ for _ in ()).throw(AssertionError("asked"))
w2.refresh_tree()
w2.refresh_tree()
txt = []


def walk(it):
    txt.append(it.text(0))
    for i in range(it.childCount()):
        walk(it.child(i))


walk(w2.tree.topLevelItem(0))
ok(not any("link" in t for t in txt) and w2.refresh_parts() is None, "an assembly that is not in a Workbench says nothing about links and asks nothing")

# saved and read back
fp = os.path.join(tempfile.mkdtemp(prefix="opara_lnk_"), "frame.gpa")
w.path = fp
w.save()
w3 = sh.new_assembly()
w3.embed = True
w3.open_file(fp)
ok(al.linked(w3.asm.parts) == al.linked(w.asm.parts) and al.linked(w3.asm.parts), "the links are in the saved file")

print("FAILED: " + "; ".join(FAILS) if FAILS else "linked components: all passed")
sys.exit(1 if FAILS else 0)
