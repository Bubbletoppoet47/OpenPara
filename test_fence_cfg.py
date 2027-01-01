"""Fencing Generator and configurations (CFG-16): an input with several configurations gets a panel that has a configuration of each name, made on the input in that configuration
(its own plane and area), picked by the output's table; a panel that could not be made in one configuration is suppressed there and says why.  python test_fence_cfg.py"""
import os as _o, sys as _s
_s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "addons_src", "fence"))
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import json
import numpy as np
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import ext, fence_ext
import asm_model as am
import cfg_model
import fence_core as fc
import pm_model as pm
import sk_tools as sk
fence_ext.register(ext)


def ok(c, m):
    print(("  ok   " if c else "  FAIL ") + m)
    assert c, m


def block_part():
    """A 20 x 20 mm block L high (L = 20 in Default, 10 in Short, 40 in Long): a part with three configurations."""
    d = pm.Document()
    d.params = {"L": "20"}
    s = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[s["id"]]
    sk.add_rect_corner(m, (0, 0), (20, 20))
    sk.solve_model(m)
    d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth="L"))
    d.rebuild()
    d.cfg_add_col("g:L")
    for n, v in (("Short", 10), ("Long", 40)):
        d.cfg_add(n)
        d.cfg_set_cell(n, "g:L", str(v))
    d.cfg_apply("Default")
    d.rebuild()
    return json.loads(d.to_json())


def frame_assembly(two=False):
    """The input: the block (one or two of them, the second 100 mm along X), with the rows Default (Default), Tiny (Short) and Huge (Long)."""
    a = am.Assembly()
    path = a.embed_part("Block", "part", block_part())
    c0 = a.add_component(path, "Block A", pos=(0, 0, 0), fixed=True)
    cs = [c0]
    if two:
        cs.append(a.add_component(path, "Block B", pos=(100, 0, 0), fixed=True))
    for c in cs:
        a.cfg_add_col(f"c:{c['id']}")
    for nm, pc in (("Tiny", "Short"), ("Huge", "Long")):
        a.cfg_add(nm)
        for c in cs:
            a.cfg_set_cell(nm, f"c:{c['id']}", pc)
    a.cfg_apply("Default")
    return a, cs


def top_of(text, name, cid):
    """The top face of the component cid in the configuration `name` of the assembly text: (scene, body, face)."""
    sc = fc.Scene(text, cfg_model.spec_of(am.Assembly.from_json(text), name))
    b = sc.body(cid)
    return sc, b, max(b.solid.faces(), key=lambda f: f.center().Z)


def z_range(text, name, comp_name):
    """(low, high, volume) of the component in the configuration `name` of the (output) assembly."""
    sc = fc.Scene(text, cfg_model.spec_of(am.Assembly.from_json(text), name))
    b = next((b for b in sc.bodies if b.comp["name"] == comp_name), None)
    if b is None:
        return None
    bb = b.solid.bounding_box()
    return round(bb.min.Z, 1), round(bb.max.Z, 1), b.solid.volume


# =============================================================================================== one panel on a frame with three configurations
A, (cA,) = frame_assembly()
TEXT = A.to_json()
ok(A.cfg["names"] == ["Default", "Tiny", "Huge"], f"the input's table: {A.cfg['names']}")
tops = {n: top_of(TEXT, n, cA["id"])[2].center().Z for n in A.cfg["names"]}
ok([round(tops[n]) for n in A.cfg["names"]] == [20, 10, 40], f"the block is 20, 10 and 40 high in the three rows: {tops}")

huge = cfg_model.spec_of(A, "Huge")
scH, bH, tfH = top_of(TEXT, "Huge", cA["id"])
pj = fc.new_project("Cfg")
pj["source"] = {"name": "frame", "origin": "assembly", "asm": TEXT, "config": huge}
pn = fc.add_panel(pj, {"pattern": "welded", "mesh": "5", "wire": "1"})
pn["pick"]["plane"] = fc.face_pick(bH, tfH)
pn["pick"]["bnd"] = [fc.edge_pick(bH, e) for e in tfH.edges()]
names, shown, res = fc.build_each(pj, scH)
ok(names == ["Default", "Tiny", "Huge"] and shown == "Huge", f"built for every configuration of the input, the project is on {shown}")
ok(all(isinstance(res["Panel 1"][n], dict) for n in names), "the panel could be made in each")
ok([round(res["Panel 1"][n]["frame"].o[2]) for n in names] == [20, 10, 40], f"each with its own plane: z = {[round(res['Panel 1'][n]['frame'].o[2]) for n in names]}")
ok(all(abs(res["Panel 1"][n]["mesh"]["stats"]["area"] - 400) < 1e-3 for n in names), "the same 20 x 20 mm of mesh in each")

out, errs = fc.make_output(pj, scH)
ok(out is not None and not errs, f"the output assembly, nothing left out: {errs}")
OT = json.dumps(out)
ok(out["cfg"]["names"] == ["Default", "Tiny", "Huge"] and out["cfg"]["active"] == "Huge", f"its table is the input's: {out['cfg']['names']}, on {out['cfg']['active']}")
oa = am.Assembly.from_json(OT)
pc = next(c for c in oa.components if c["name"] == "Panel 1")
ok(f"c:{pc['id']}" in oa.cfg["cols"] and [oa.cfg["cells"][n][f"c:{pc['id']}"] for n in oa.cfg["names"]] == ["Default", "Tiny", "Huge"], "a column picks the panel's configuration, the same name in each row")
for n, want in (("Default", 20), ("Tiny", 10), ("Huge", 40)):
    zr = z_range(OT, n, "Panel 1")
    ok(zr is not None and abs(zr[0] - want) < 2.0 and abs(zr[1] - want) < 2.0, f"in {n} the panel lies on the top of the block (z = {want}): {zr[:2] if zr else None}")
    zb = z_range(OT, n, "Block A")
    ok(zb is not None and abs(zb[1] - want) < 1e-6, f"(and the block is {want} high there)")

# the panel's part: a configuration for each name, and its feature follows the one it is in
part = oa.parts[am.embed_key(pc["path"])]
d = pm.Document.from_json(json.dumps(part["doc"]))
ok(d.cfg["names"] == ["Default", "Tiny", "Huge"], f"the panel's part has the configurations {d.cfg['names']}")
for n, want in (("Tiny", 10), ("Default", 20)):
    d2 = cfg_model.part_in(d, n)
    bb = d2.solid.bounding_box()
    ok(abs(bb.max.Z - want) < 2.0, f"the part in {n}: the wires are at z = {want} ({bb.max.Z:.1f})")

# a project saved before ICN-5 may say "fence only": the output is the input and the panels all the same (there is no such choice any more)
pj2 = json.loads(json.dumps(pj))
pj2["output"] = {"fence_only": True}
fo, ferr = fc.make_output(pj2, scH)
fa = am.Assembly.from_json(json.dumps(fo))
fb = am.Assembly.from_json(json.dumps(fc.make_output(pj, scH)[0]))
ok(not ferr and fa.cfg["names"] == ["Default", "Tiny", "Huge"] and [c["name"] for c in fa.components] == [c["name"] for c in fb.components] and len(fa.components) == len(A.components) + 1,
   f"the old fence-only choice is ignored: the input and the panel, the same three rows {fa.cfg['names']}")
fz = {n: z_range(json.dumps(fo), n, "Panel 1") for n in fa.cfg["names"]}
ok([round((fz[n][0] + fz[n][1]) / 2) for n in fa.cfg["names"]] == [20, 10, 40], f"and the panel follows the row: {[fz[n][:2] for n in fa.cfg['names']]}")

# =============================================================================================== a panel that cannot be made in one configuration
A2, (b1, b2) = frame_assembly(two=True)
A2.cfg_add_col(f"x:{b2['id']}")
for n in A2.cfg["names"]:
    A2.cfg_set_cell(n, f"x:{b2['id']}", n == "Tiny")             # Block B is suppressed in Tiny
A2.cfg_apply("Default")
T2 = A2.to_json()
scD, bD1, tfD1 = top_of(T2, "Default", b1["id"])
bD2 = scD.body(b2["id"])
tfD2 = max(bD2.solid.faces(), key=lambda f: f.center().Z)
pj3 = fc.new_project("Cfg2")
pj3["source"] = {"name": "frame", "origin": "assembly", "asm": T2, "config": cfg_model.spec_of(A2, "Default")}
q1 = fc.add_panel(pj3, {"pattern": "welded", "mesh": "5", "wire": "1"})
q1["pick"]["plane"], q1["pick"]["bnd"] = fc.face_pick(bD1, tfD1), [fc.edge_pick(bD1, e) for e in tfD1.edges()]
q2 = fc.add_panel(pj3, {"pattern": "welded", "mesh": "5", "wire": "1"})
q2["pick"]["plane"], q2["pick"]["bnd"] = fc.face_pick(bD2, tfD2), [fc.edge_pick(bD2, e) for e in tfD2.edges()]
out3, errs3 = fc.make_output(pj3, scD)
ok(out3 is not None and list(errs3) == ["Panel 2 (Tiny)"], f"the panel that cannot be made in Tiny is reported by panel and configuration: {errs3}")
ok("no longer in the assembly" in errs3["Panel 2 (Tiny)"], "and it says why: " + errs3["Panel 2 (Tiny)"])
O3 = json.dumps(out3)
oa3 = am.Assembly.from_json(O3)
ok(len(oa3.components) == 4, f"both panels are in the output: {[c['name'] for c in oa3.components]}")
ok(z_range(O3, "Tiny", "Panel 2") is None and z_range(O3, "Default", "Panel 2") is not None and z_range(O3, "Huge", "Panel 2") is not None,
   "Panel 2 is suppressed in Tiny and there in Default and Huge")
ok(z_range(O3, "Tiny", "Panel 1") is not None, "Panel 1 is in every configuration")
ok(abs(z_range(O3, "Huge", "Panel 2")[0] - 40) < 2.0, "Panel 2 follows the block in Huge too (z = 40)")

# =============================================================================================== an input with one configuration is made as it always was
a1 = am.Assembly()
d1 = pm.Document()
s1 = d1.add(pm.new_feature("sketch", plane={"base": "Top"}))
d1.rebuild()
m1 = d1.models[s1["id"]]
sk.add_rect_corner(m1, (0, 0), (20, 20))
sk.solve_model(m1)
d1.store_sketch(s1["id"])
d1.add(pm.new_feature("extrude", sketch=s1["id"], depth="20"))
d1.rebuild()
a1.add_component(a1.embed_part("Plate", "part", json.loads(d1.to_json())), "Plate", fixed=True)
t1 = a1.to_json()
sc1 = fc.Scene(t1)
b1_ = sc1.bodies[0]
tf1 = max(b1_.solid.faces(), key=lambda f: f.center().Z)
pj4 = fc.new_project("One")
pj4["source"] = {"name": "plate", "origin": "assembly", "asm": t1}
q = fc.add_panel(pj4, {"pattern": "welded", "mesh": "5", "wire": "1"})
q["pick"]["plane"], q["pick"]["bnd"] = fc.face_pick(b1_, tf1), [fc.edge_pick(b1_, e) for e in tf1.edges()]
out4, errs4 = fc.make_output(pj4, sc1)
oa4 = am.Assembly.from_json(json.dumps(out4))
part4 = oa4.parts[am.embed_key(next(c for c in oa4.components if c["name"] == "Panel 1")["path"])]
rec4 = part4["doc"]["features"][0]["recipe"]
ok(not errs4 and "by_cfg" not in rec4 and len(oa4.cfg["names"]) == 1, "one configuration: the panel's part has no configurations of its own, the table no new rows")

# =============================================================================================== a part with configurations wired straight into the Source cell
wrapped = fc.source_from_text(json.dumps(block_part()), "Block", "part")
wa = am.Assembly.from_json(wrapped["asm"])
ok(wa.cfg["names"] == ["Default", "Short", "Long"], f"a part with three configurations is an assembly with a row for each ({wa.cfg['names']})")
wc = wa.components[0]
ok([wa.cfg["cells"][n][f"c:{wc['id']}"] for n in wa.cfg["names"]] == ["Default", "Short", "Long"], "each row picks the configuration of the same name")
wsc = fc.Scene(wrapped["asm"])
wb_ = wsc.bodies[0]
wtf = max(wb_.solid.faces(), key=lambda f: f.center().Z)
pj5 = fc.new_project("Wrapped")
pj5["source"] = wrapped
q = fc.add_panel(pj5, {"pattern": "welded", "mesh": "5", "wire": "1"})
q["pick"]["plane"], q["pick"]["bnd"] = fc.face_pick(wb_, wtf), [fc.edge_pick(wb_, e) for e in wtf.edges()]
out5, errs5 = fc.make_output(pj5, wsc)
oz = {n: z_range(json.dumps(out5), n, "Panel 1") for n in wa.cfg["names"]}
ok(not errs5 and [round((oz[n][0] + oz[n][1]) / 2) for n in wa.cfg["names"]] == [20, 10, 40], f"the panel lies on the top of the part in each of its configurations: {errs5} {[oz[n][:2] for n in wa.cfg['names']]}")
one = fc.source_from_text(pm.Document().to_json(), "Empty", "part")
oa_ = am.Assembly.from_json(one["asm"])
ok(oa_.cfg["names"] == ["Default"] and not [c for c in oa_.cfg["cols"] if c.startswith("c:")], "a part with one configuration is an assembly with one row and no column, as before")

print("fence cfg ok")
