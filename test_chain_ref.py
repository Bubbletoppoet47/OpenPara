"""Chain Generator and configurations (CFG-16): the reference part.  The output holds the links as ONE rigid component "Chain" locked to a part of the input by ONE Lock mate, so the chain
follows that part from one configuration of the input to the next (it is not solved again, and it does not stay where it was solved); switched off where the part is; no reference (or one
that is gone, or the chain alone): the links are placed where they were solved, as before.  python test_chain_ref.py"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "chain"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("OPARA_NO_UPDATE", "1")
import json
import numpy as np
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import asm_model as am
import chain_core as cc
import exchange
import pm_model as pm
from build123d import Box


def ok(c, m):
    print(("  ok   " if c else "  FAIL ") + m)
    assert c, m


def part(solid, name):
    d = pm.Document()
    d.add(pm.new_feature("imported", brep=exchange.pack(solid), source=name + ".step"))
    return json.loads(d.to_json())


# the input: a frame; a post that sits at the height the table says (a distance mate to the Top plane: 10 in Default, 30 in TallFrame); in NoPost the post is switched off
A = am.Assembly()
frame = A.add_component(A.embed_part("Frame", "part", part(Box(60, 40, 10), "frame")), "Frame", pos=(0, 0, 0), fixed=True)
post = A.add_component(A.embed_part("Post", "part", part(Box(10, 10, 10), "post")), "Post", pos=(30, 20, 10), fixed=False)
m1 = A.add_mate("distance", [{"c": "@", "k": "plane", "r": {"n": "Top"}}, {"c": post["id"], "k": "plane", "r": {"n": "Top"}}], value=10.0, al="aligned", sgn=1.0)
A.cfg_add_col(f"v:{m1['id']}")
A.cfg_add_col(f"x:{post['id']}")
for nm, h, off in (("TallFrame", "30", False), ("NoPost", "10", True)):
    A.cfg_add(nm)
    A.cfg_set_cell(nm, f"v:{m1['id']}", h)
    A.cfg_set_cell(nm, f"x:{post['id']}", off)
A.cfg_set_cell("Default", f"x:{post['id']}", False)
A.cfg_apply("Default")
A.solve()
ok(A.cfg["names"] == ["Default", "TallFrame", "NoPost"] and abs(A.comp(post["id"])["pos"][2] - 10) < 1e-6, f"the input: rows {A.cfg['names']}, the post at z = {A.comp(post['id'])['pos'][2]:.1f}")
TEXT = A.to_json()


def project(ref=True):
    p = cc.new_project("ref")
    p["source"] = {"name": "frame", "origin": "assembly", "asm": TEXT}
    p["lock"] = {"links": [{"pos": [24.0 + 6 * i, 20.0, 25.0], "rv": [0.0, 0.0, 0.0]} for i in range(3)], "count": 3, "inputs": {}, "sig": "", "check": {}}
    if ref:
        p["ref"] = {"c": post["id"], "name": "Post"}
    return p


def in_config(out, name):
    """(assembly, the chain component) of the output in the configuration `name`, solved."""
    _L, a = cc.solved_assembly(json.dumps(out))
    a.cfg_apply(name)
    a.solve()
    return a, next((c for c in a.components if c["name"] == "Chain"), None)


# =============================================================================================== without a reference: as before
p0 = project(ref=False)
out0, err0 = cc.make_output(p0)
n0 = [c["name"] for c in out0["components"]]
ok(not err0 and n0 == ["Frame", "Post", "Link 1", "Link 2", "Link 3"], f"no reference: the links are components of the output as they always were: {n0}")
ok(not out0["mates"] or all(m["type"] != "lock" for m in out0["mates"]), "and no lock mate")
ok(cc.from_json(cc.to_json(p0))["ref"] is None, "a project writes and reads its (empty) reference")
old = json.loads(cc.to_json(p0))
old.pop("ref")
ok(cc.from_json(json.dumps(old))["ref"] is None, "a project file from before has no reference")

# =============================================================================================== with a reference
p1 = project()
out1, err1 = cc.make_output(p1)
names1 = [c["name"] for c in out1["components"]]
ok(names1 == ["Frame", "Post", "Chain"], f"with the post as the reference the links are ONE component of the output: {names1} (left out: {err1})")
locks = [m for m in out1["mates"] if m["type"] == "lock"]
ok(len(locks) == 1 and {r["c"] for r in locks[0]["refs"]} == {post["id"], next(c["id"] for c in out1["components"] if c["name"] == "Chain")}, "joined to the post by ONE Lock mate")
chain_entry = next(v for v in out1["parts"].values() if v["kind"] == "assembly")
sub = am.Assembly.from_json(json.dumps(chain_entry["asm"]))
ok([c["name"] for c in sub.components] == ["Link 1", "Link 2", "Link 3"] and all(c["fixed"] for c in sub.components), "the chain is an assembly of the three links, rigid")
ok(all(np.allclose(c["pos"], [24.0 + 6 * i, 20.0, 25.0]) for i, c in enumerate(sub.components)), "with the links where they were solved")
ok(["x:" + c["id"] for c in out1["components"] if c["name"] == "Chain"][0] in out1["cfg"]["cols"], "the chain is switched off in the configuration that switches the post off (a column for it)")
ok("NoPost" in err1.get("chain", ""), "and the report says where: " + err1.get("chain", ""))

for name, post_z, shift in (("Default", 10.0, 0.0), ("TallFrame", 30.0, 20.0), ("Default", 10.0, 0.0)):
    a, ch = in_config(out1, name)
    pz = a.comp(post["id"])["pos"][2]
    ok(abs(pz - post_z) < 1e-6 and ch is not None and abs(ch["pos"][2] - shift) < 1e-4 and not ch.get("suppressed"), f"{name}: the post is at z = {pz:.1f} and the chain has moved by {ch['pos'][2]:.2f} (it moves with the post: {shift})")
    ok(abs(ch["pos"][0]) < 1e-4 and abs(ch["pos"][1]) < 1e-4 and np.allclose(ch.get("rv") or [0, 0, 0], 0, atol=1e-6), f"{name}: and has not turned or slid sideways")
a, ch = in_config(out1, "NoPost")
ok(ch is not None and ch.get("suppressed") and a.comp(post["id"]).get("suppressed"), "NoPost: the post is switched off and so is the chain")

# =============================================================================================== a reference that is gone, and the chain alone
p2 = project()
p2["ref"] = {"c": "C99", "name": "Old post"}
out2, err2 = cc.make_output(p2)
ok(out2 is not None and [c["name"] for c in out2["components"]] == ["Frame", "Post", "Link 1", "Link 2", "Link 3"] and "no longer in the input" in err2["reference"],
   f"a reference that is no longer in the input: the links are placed where they were solved, and it says so: {err2}")
p3 = project()
p3["output"]["chain_only"] = True
out3, err3 = cc.make_output(p3)
ok([c["name"] for c in out3["components"]] == ["Link 1", "Link 2", "Link 3"] and "nothing to be locked to" in err3["reference"], f"the chain alone has nothing to lock to: {err3}")

# =============================================================================================== the reference as the project keeps it
ok(cc.from_json(cc.to_json(p1))["ref"] == {"c": post["id"], "name": "Post"}, "the reference is written to the project file and read back")
p1["lock"]["inputs"], p1["lock"]["sig"] = cc.inputs_of(p1), cc.signature(p1)
ok(cc.status(p1)[0] == "locked", "a chain locked with the reference is up to date")
p1["ref"] = None
ok(cc.status(p1)[0] == "locked", "taking the reference away does not make the lock out of date (it is only how the output holds the links)")

# =============================================================================================== a part with configurations wired straight into the Source cell
d_ = pm.Document()
d_.params = {"H": "10"}
d_.cfg_add_col("g:H")
d_.cfg_add("Tall")
d_.cfg_set_cell("Tall", "g:H", "30")
w_ = am.Assembly.from_json(cc.source_from_text(d_.to_json(), "Post", "part")["asm"])
ok(w_.cfg["names"] == ["Default", "Tall"] and [w_.cfg["cells"][n][f"c:{w_.components[0]['id']}"] for n in w_.cfg["names"]] == ["Default", "Tall"], f"a part with two configurations is an assembly with a row for each, picking its own ({w_.cfg['names']})")
e_ = am.Assembly.from_json(cc.source_from_text(pm.Document().to_json(), "Plain", "part")["asm"])
ok(e_.cfg["names"] == ["Default"] and not [c for c in e_.cfg["cols"] if c.startswith("c:")], "a part with one configuration: one row, no column, as before")

print("chain ref ok")
