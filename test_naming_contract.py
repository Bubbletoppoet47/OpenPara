"""The contract of persistent names (naming.py, pm_model.NAMING): EVERY kind of feature a part can have says how it names the faces it makes, and does it.

A new feature kind that is added to Document.add (or brought by an add-on) without a line in pm_model.NAMING fails here, so a feature can never again make faces that nothing can point at.  And what the
table says is checked against what the features really do on a set of parts of many kinds of geometry (naming_cases): a kind that says "none" makes no named faces, "tool" a face named by the sketch
pieces, "round" one named by its edge, "copies" one named by the copy it is on, "order" one numbered in the stored order, "weak" one that gets a weak name (<feature>/~n) unless the add-on named it."""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import inspect
import os
import re
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared"), os.path.join(HERE, "addons_src", "partgen"), os.path.join(HERE, "addons_src", "fence")]

import ext
import naming as nmg
import naming_cases as nc
import pm_model as pm

VOCAB = {"none", "tool", "round", "copies", "order", "weak"}


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    assert cond, msg


# ---------------------------------------------------------------------------------------------------------- the table covers every kind
src = inspect.getsource(pm.Document.add)
title_block = src[src.index("title = {"):src.index("}[k]")]
kinds = set(re.findall(r'"(\w+)":\s*"', title_block))
check(len(kinds) >= 18, f"the kinds a part can have, read from Document.add: {len(kinds)}")
kinds |= set(ext.KIND_ADDON)
missing = sorted(k for k in kinds if k not in pm.NAMING)
check(not missing, f"every kind of feature says how it names its faces (missing: {missing})")
extra = sorted(k for k in pm.NAMING if k not in kinds)
check(not extra, f"nothing in the table that is not a kind of feature (extra: {extra})")
check(all(v in VOCAB for v in pm.NAMING.values()), "the table uses only the words none / tool / round / copies / order / weak")
check(all(pm.NAMING[k] == "weak" for k in ext.KIND_ADDON), "a kind an add-on brings is weak (the add-on builds the shape; its faces get <feature>/~n unless it named them)")

# the kinds the rebuild itself handles are the ones in the table (a kind added to Document.build but not to Document.add would be missed above)
build_src = inspect.getsource(pm.Document)
used = set(re.findall(r'\bk == "(\w+)"', build_src)) | set(x for m in re.findall(r'\bk in \(([^)]*)\)', build_src) for x in re.findall(r'"(\w+)"', m))
used = {k for k in used if k in kinds or k.endswith(("_cut", "cut")) or k in ("extrude", "revolve", "sweep", "loft")}
check(all(k in pm.NAMING for k in used), f"every kind that Document branches on is in the table ({sorted(used - set(pm.NAMING))})")

# ---------------------------------------------------------------------------------------------------------- what the table says is what the features do
seen = {}
for name in nc.CASES:
    d = nc.build(name)
    nm = nmg.names_of(d.solid)
    check(nm is not None, f"{name}: the part's solid carries names")
    fids = {f["id"]: f["kind"] for f in d.features}
    byfid = {}
    for f in d.solid.faces():
        ns = list(nm.of(f))
        check(bool(ns), f"{name}: face at {tuple(round(x, 1) for x in (f.center().X, f.center().Y, f.center().Z))} has a name")
        for n in ns:
            byfid.setdefault(n.split("/")[0], []).append(n)
    for fid, ns in byfid.items():
        kind = fids.get(fid)
        check(kind is not None, f"{name}: the names that start with {fid} belong to a feature of the part")
        how = pm.NAMING[kind]
        seen.setdefault(kind, set()).add(how)
        check(how != "none", f"{name}: {fid} is a {kind} and the table says it makes no faces, yet {ns[:2]} are named after it")
        if how == "tool":
            check(any("/side/" in n or "/cap" in n or "/rev/" in n or "/join/" in n or "/s" in n or "/~" in n for n in ns), f"{name}: {fid} ({kind}) names its faces by the sketch pieces {ns[:3]}")
        if how == "round":
            check(all(re.match(rf"{fid}/(round|bevel|corner)/", n) or "~" in n for n in ns), f"{name}: {fid} ({kind}) names its faces by the edge it rounds {ns[:3]}")
        if how == "copies":
            check(all(re.match(rf"{fid}/(copy|mirror)", n) for n in ns), f"{name}: {fid} ({kind}) names the faces of its copies {ns[:3]}")
        if how == "order":
            check(all(re.match(rf"{fid}/face/\d+", n) for n in ns), f"{name}: {fid} ({kind}) numbers the faces of the body {ns[:3]}")

# every kind that has a real behaviour above has been seen on at least one case (the rest is covered below or says "none")
tested = set(seen)
untested = sorted(k for k in pm.NAMING if pm.NAMING[k] not in ("none", "weak") and k not in tested)
check(untested in ([], ["revolve_cut", "loft_cut", "sweep_cut"], ["loft_cut", "sweep_cut", "revolve_cut"]) or all(k.endswith("_cut") for k in untested), f"the cases make every kind of feature that names faces (not seen: {untested})")

# ---------------------------------------------------------------------------------------------------------- the cut kinds: a revolve cut, a sweep cut and a loft cut on a plate
import sk_tools as sk
d = nc.plate(60.0, 40.0, 20.0)
s = nc.mk(d, {"base": "Front"}, nc.circle(3.0, 10.0, 10.0))
nc.feat(d, "revolve_cut", sketch=s["id"], angle="360", axis="sy")
check(not str(d.status.get(d.features[-1]["id"], "")).startswith("error"), f"a revolve cut builds ({d.status.get(d.features[-1]['id'])})")
nm = nmg.names_of(d.solid)
check(all(nm.of(f) for f in d.solid.faces()), "a revolve cut: every face of the part is named")
check(any(n.startswith(d.features[-1]["id"] + "/") for f in d.solid.faces() for n in nm.of(f)), "...and the faces the revolve cut made carry its feature id")

d = nc.plate(60.0, 40.0, 20.0)
prof = nc.mk(d, {"face": d.face_ref(nc.top_face(d.solid))}, nc.rect(6.0, 6.0))
path = nc.mk(d, {"base": "Front"}, (sk.add_line, ((0, 0), (0, 12))))
nc.feat(d, "sweep_cut", sketch=prof["id"], path=path["id"])
st = d.status.get(d.features[-1]["id"])
check(not str(st).startswith("error"), f"a sweep cut builds ({st})")
nm = nmg.names_of(d.solid)
check(all(nm.of(f) for f in d.solid.faces()), "a sweep cut: every face of the part is named")

d = nc.plate(60.0, 40.0, 20.0)
s0 = nc.mk(d, {"face": d.face_ref(nc.top_face(d.solid))}, nc.rect(12.0, 12.0))
s1 = nc.mk(d, {"base": "Top", "offset": "10"}, nc.circle(3.0))
nc.feat(d, "loft_cut", sections=[s0["id"], s1["id"]])
st = d.status.get(d.features[-1]["id"])
check(not str(st).startswith("error"), f"a loft cut builds ({st})")
nm = nmg.names_of(d.solid)
check(all(nm.of(f) for f in d.solid.faces()), "a loft cut: every face of the part is named")

# ---------------------------------------------------------------------------------------------------------- the kinds the add-ons bring (weak)
import addons
addons.startup()
addons.register_extensions(ext)
if ext.present("partgen"):
    import partgen
    kind = next(iter(partgen.PART_TYPES))
    d = pm.Document()
    f = d.add(pm.new_feature("partgen", gen=kind, params={}, place={"plane": "Top"}))
    d.rebuild()
    check(d.solid is not None and not str(d.status.get(f["id"])).startswith("error"), f"a Part Generator feature builds ({d.status.get(f['id'])})")
    nm = nmg.names_of(d.solid)
    check(nm is not None and all(nm.of(x) for x in d.solid.faces()), "a Part Generator part: every face has a name")
    check(all(n.startswith(f["id"] + "/") for x in d.solid.faces() for n in nm.of(x)), "...all of them after the feature (weak names)")
    # a face of a weak part can still be pointed at and found again by name, and the same part rebuilt gives the same names
    fc = d.solid.faces()[0]
    ref = d.face_ref(fc, d.solid)
    check("name" in ref, "a reference to a face of an add-on part carries its (weak) name")
    d.rebuild()
    r = nmg.resolve_face(ref, d.solid)
    check(r.found and r.how in ("name", "alias"), f"...and is found again after a rebuild by that name ({r})")
else:
    print("  skip the Part Generator add-on is not here")
print("OK naming contract")
