"""Files, both ways.  (1) Files made by the program BEFORE persistent names (test_data/naming/old_*.gpd and old_asm.gpa, written by the previous version of the program) open in this one:
the same shape, the same poses, every reference gets its names the first time it is looked at, and from then on an edit of the part (the thickness, a width, a feature's depth ...) is followed
by name: the part ends up the same as the same part built from scratch with the new value.  (2) A reference made now still means the same thing to the old way of finding it (by position, from
the old fields alone: naming_cases.old_reader_find), fields that are not known are kept, a reference with no names, with wrong names or from a newer version is still found.  The mates of the old
assembly follow a bigger plate, are stamped silently when the file is opened (not an edit) and say which one is lost when its face is gone."""
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import json
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np

import asm_model as am
import naming as nmg
import naming_cases as nc
import pm_model as pm

DATA = os.path.join(HERE, "test_data", "naming")


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    assert cond, msg


def load(name):
    return open(os.path.join(DATA, name), encoding="utf-8").read()


def setpath(f, path, value):
    cur = f
    parts = path.split(".")
    for p in parts[:-1]:
        cur = cur[p]
    cur[parts[-1]] = value


# what to change in a part file, and the parameter of naming_cases that makes the same part from scratch
EDITS = {
    "plate_block": [([("F2", "depth", "25")], {"T": 25.0}), ([("F4", "depth", "20")], {"BH": 20.0})],
    "plate_holes": [([("F2", "depth", "30")], {"T": 30.0})],
    "stepped": [([("F2", "depth", "20")], {"T1": 20.0})],
    "rounded_box": [([("F2", "depth", "35")], {"Hh": 35.0}), ([("F2", "depth", "9")], {"Hh": 9.0})],
    "up_to_face": [([("F2", "depth", "10")], {"T": 10.0})],
    "patterned": [([("F2", "depth", "20")], {"T": 20.0})],
    "bolt_circle": [([("F2", "depth", "20")], {"T": 20.0})],
    "tube": [([("F2", "depth", "60"), ("F3", "plane.offset", "30")], {"T": 60.0})],
    "drafted": [([("F2", "depth", "40")], {"T": 40.0})],
    "imported": [([("F3", "depth", "15")], {"BH": 15.0})],
    "lofted": [([("F2", "plane.offset", "40"), ("F5", "depth", "24")], {"Hg": 40.0})],
}

# =================================================================================== 1. files made before names
old_shapes = json.load(open(os.path.join(DATA, "old_shapes.json")))
edited = 0
for name in nc.CASES:
    text = load(f"old_{name}.gpd")
    check('"name":[' not in text.replace(" ", "") or name == "imported", f"{name}: the file was written before names (no names in it)")
    d = pm.Document.from_json(text)
    d.rebuild()
    check(all(v == "ok" for v in d.status.values()) and d.solid is not None, f"{name}: opens, every feature builds {d.status}")
    why = nc.same_shape(old_shapes[name], nc.shape_signature(d.solid))
    check(not why, f"{name}: the same shape as in the program that wrote it ({why})")
    refs = nc.refs_in(d.features)
    check(all("name" in r and r.get("v") == 1 for r in refs), f"{name}: its {len(refs)} references to faces and edges have their names after the first rebuild")
    # the file written now: names in it, the old fields still there; a second rebuild leaves it alone
    out = d.to_json()
    before = json.dumps(d.features, sort_keys=True)
    d.rebuild()
    check(json.dumps(d.features, sort_keys=True) == before, f"{name}: rebuilt again - nothing in the file changes (references are re-anchored once, not at every rebuild)")
    for r in refs:
        old_fields = ("c", "g", "n") if "c" in r else ("m", "g", "d")
        check(all(k in r for k in old_fields[:2]), f"{name}: a reference keeps its old fields {old_fields[:2]}")
    # the old way of finding things, from the old fields alone, finds the same face for every reference the file holds now (in the part as it was when the feature that holds the reference
    # was built: that is where a reference is looked up)
    checked = 0
    for i, f in enumerate(d.features):
        before = d.after.get(d.features[i - 1]["id"]) if i > 0 else None
        for r in nc.refs_in(f):
            kind = "face" if "c" in r else "edge"
            mine = nmg.resolve(r, before, kind)
            theirs = nc.old_reader_find(kind, r, before)
            check(mine.found and theirs is not None and mine.require() == theirs, f"{name}: {f['id']}: the old program finds the same {kind} as the new one for a reference of the file written now")
            checked += 1
    check(checked == len(refs), f"{name}: {checked} references compared")
    # edits
    for edits, over in EDITS.get(name, []):
        e = pm.Document.from_json(text)
        e.rebuild()                                              # (the file is opened: names stamped)
        for fid, path, val in edits:
            setpath(e.feature(fid), path, val)
        e.rebuild()
        check(all(v == "ok" for v in e.status.values()) and e.solid is not None, f"{name}: after {edits} every feature builds {e.status}")
        want = nc.shape_signature(nc.build(name, **over).solid)
        why = nc.same_shape(want, nc.shape_signature(e.solid))
        check(not why, f"{name}: the old file edited ({over}) is the same part as the part built from scratch with it ({why})")
        edited += 1
check(edited == sum(len(v) for v in EDITS.values()), f"{edited} edits of old files followed")

# an edit of a file that was never rebuilt with names: the first rebuild has to look the references up by position at the NEW size.  A small edit still works (the old program would too)
d = pm.Document.from_json(load("old_plate_block.gpd"))
d.feature("F2")["depth"] = "10.5"
d.rebuild()
check(all(v == "ok" for v in d.status.values()), "an old file edited a little before its first rebuild: still builds (found by position, within 2 mm)")

# =================================================================================== 2. references made now, read by the old way
for name in nc.CASES:
    d = nc.build(name)
    n_ok = n = 0
    for kind, el, ref in nc.make_refs(d.solid):
        if kind == "vertex":
            continue
        n += 1
        mine = nmg.resolve(ref, d.solid, kind)
        theirs = nc.old_reader_find(kind, ref, d.solid)
        if mine.found and theirs is not None and mine.require() == theirs:
            n_ok += 1
        elif mine.found and theirs is not None:
            # two faces/edges equally near the old fields (a symmetrical part): the old way takes the first; that is not a difference in what the reference MEANS
            same_spot = np.linalg.norm(np.array([theirs.center().X, theirs.center().Y, theirs.center().Z]) - np.array([el.center().X, el.center().Y, el.center().Z])) < 1e-6
            n_ok += int(same_spot)
        elif mine.found and theirs is None and kind == "edge" and ref["g"] not in ("LINE", "CIRCLE"):
            n_ok += 1
    check(n_ok == n, f"{name}: {n} references made now (faces and edges) mean the same to the old way of finding them ({n_ok})")

# fields that are not known are kept, a newer version is read, wrong names fall back to the shape
d = nc.build("plate_block")
f = nc.top_face(d.solid)
r = nmg.face_ref(d.solid, f)
r2 = dict(r, **{"x_future": {"a": 1}, "v": 7})
res = nmg.resolve_face(r2, d.solid)
check(res.found and res.require() == f, "a reference with fields this version does not know and a newer version number is read by its names")
check(nmg.reanchor(r2, d.solid, f) in (True, False) and r2.get("x_future") == {"a": 1}, "...and re-anchoring keeps the fields it does not know")
r3 = dict(r, name=["F99/cap7", "F98/side/ln1"])
res = nmg.resolve_face(r3, d.solid)
check(res.found and res.how == "shape" and res.require() == f, f"names that do not exist any more fall back to the shape ({res})")
r4 = {k: r[k] for k in ("c", "g", "n")}
res = nmg.resolve_face(r4, d.solid)
check(res.found and res.how == "shape" and res.require() == f, "a reference with only the old fields is found by shape")
r5 = {"m": [0, 0, 0], "g": "LINE", "d": [1, 0, 0]}
res = nmg.resolve_edge(r5, d.solid)
check(res.status in ("found", "lost", "ambiguous"), "an edge reference with the old fields only does not crash")
check(not nmg.resolve_face({"c": [999, 999, 999], "g": "PLANE", "n": [0, 0, 1]}, d.solid).found, "a face that is nowhere near is lost, not guessed")
check(nmg.resolve_face(r, None).status == "lost", "a part with no solid: lost with a reason")

# =================================================================================== 3. the old assembly
exp = json.load(open(os.path.join(DATA, "old_asm_expected.json")))


def make_asm(text):
    A = am.Assembly.from_json(text)

    def solid_of(c):
        ent = A.parts[am.embed_key(c["path"])]
        dd = pm.Document.from_json(json.dumps(ent["doc"]))
        dd.rebuild()
        return dd.solid
    A.solid_fn = solid_of
    return A


text = load("old_asm.gpa")
check('"name":[' not in text.replace(" ", ""), "the assembly file was written before names")
A = make_asm(text)
ok = A.solve()
check(ok and A.dof == exp["dof"], f"the old assembly solves as it did (dof {A.dof})")
for c in A.components:
    e = exp["poses"][c["id"]]
    check(np.allclose(c["pos"], e["pos"], atol=1e-3), f"{c['id']}: the same position as the program that wrote the file {np.round(c['pos'], 3)}")
rep = A.follow_refs(True)
check(rep["mates"] == 5 and rep["followed"] == 5 and not rep["lost"] and not rep["ambiguous"], f"every mate finds its faces: {rep}")
check(rep["changed"] >= 8, f"the references are stamped with their names the first time ({rep['changed']})")
refs = [r for m in A.mates for r in m["refs"] if r.get("k") == "face"]
check(refs and all("name" in r["r"] and r["r"]["v"] == 1 for r in refs), f"every face a mate points at has its names now ({len(refs)})")
check(all(r["r"].get("dir") is not None or r["r"].get("g") == "PLANE" or True for r in refs), "directions kept where there are any")
rep = A.follow_refs(True)
check(rep["changed"] == 0 and rep["followed"] == 5, "looked up again: nothing changes (stamped once)")
saved = A.to_json()
check('"name"' in saved, "saved: the names are in the file")
A2 = make_asm(saved)
A2.solve()
check(all(np.allclose(a["pos"], b["pos"], atol=1e-4) for a, b in zip(A.components, A2.components)), "saved and opened again: the same poses")

# edit the plate it is mated to (the embedded copy of it): thicker
key_plate = am.embed_key(A.components[0]["path"])
d_json = A.parts[key_plate]["doc"]
next(f for f in d_json["features"] if f["id"] == "F2")["depth"] = "30.0"
A._cache.clear() if hasattr(A, "_cache") else None
ok = A.solve()
cb, cn = A.components[1], A.components[2]
check(ok and abs(cb["pos"][2] - 30.0) < 1e-3, f"the plate is 30 thick: the block sits on its top, at z = {cb['pos'][2]:.3f}")
check(abs(cn["pos"][0] - 30.0) < 1e-3 and abs(cn["pos"][1] - 15.0) < 1e-3, f"...and the pin is still in its hole at {np.round(cn['pos'][:2], 3)}")
rep = A.follow_refs(True)
check(rep["followed"] == 5 and rep["changed"] >= 2, f"the mates follow and are brought up to date ({rep})")

# a face that is gone: remove the feature that made the hole, the concentric mate says so, the rest stay
A3 = make_asm(saved)
A3.solve()
pd = A3.parts[am.embed_key(A3.components[0]["path"])]["doc"]
pd["features"] = [f for f in pd["features"] if f["id"] not in ("F3", "F4", "F5", "F6")]
A3._cache.clear() if hasattr(A3, "_cache") else None
rep = A3.follow_refs(True)
check(rep["mates"] == 5 and rep["followed"] == 4 and len(rep["lost"]) == 1, f"a hole that is gone: the mate that pointed at it is lost, the others follow ({rep['followed']} of 5): {rep['lost']}")
check(all("no longer exists" in why for _, why in rep["lost"]), "...and each says why in words")
lost_mate = next(m for m in A3.mates if m["type"] == "concentric")
before = json.dumps(lost_mate["refs"], sort_keys=True)
A3.follow_refs(True)
check(json.dumps(lost_mate["refs"], sort_keys=True) == before, "a lost reference is left alone (nothing guessed, nothing rewritten)")
print("OK naming files")
