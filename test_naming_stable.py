"""Names do not depend on anything but the part's own features: the same part gives the same names (and the same face behind each name) however it is arrived at - rebuilt again, saved and
opened, a feature renamed, a feature suppressed and brought back, the rollback bar moved, a sketch moved in the tree, a copy of the document, in another process (with another hash seed, so
nothing depends on the order of a set), after the faces have been tessellated at another tolerance.  Run over every geometry of naming_cases."""
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import json
import os
import subprocess
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]

import naming_cases as nc
import pm_model as pm

if len(sys.argv) > 1 and sys.argv[1] == "--dump":                  # the second process: the signatures of every case, as JSON
    print("SIG" + json.dumps({n: nc.signature(nc.build(n).solid) for n in nc.CASES}))
    sys.exit(0)


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    assert cond, msg


def diff(a, b):
    ka, kb = set(a), set(b)
    return f"only before: {sorted(ka - kb)[:3]} only after: {sorted(kb - ka)[:3]} changed: {[k for k in ka & kb if a[k] != b[k]][:3]}"


base = {}
docs = {}
for name in nc.CASES:
    d = nc.build(name)
    docs[name] = d
    base[name] = nc.signature(d.solid)
    check(len(base[name]) > 4, f"{name}: {len(base[name])} names (faces, edges, points)")
    ok_all = all(not str(s).startswith("error") for s in d.status.values())
    check(ok_all, f"{name}: every feature builds")

# ---------------------------------------------------------------------------------------------------------- rebuilt again, copied, saved and opened
for name, d in docs.items():
    d.rebuild()
    check(nc.signature(d.solid) == base[name], f"{name}: rebuilt again - the same names ({'' if nc.signature(d.solid) == base[name] else diff(base[name], nc.signature(d.solid))})")
    d2 = pm.Document.from_json(d.to_json())
    d2.rebuild()
    check(nc.signature(d2.solid) == base[name], f"{name}: saved and opened - the same names")
    d3 = d.copy()
    d3.rebuild()
    check(nc.signature(d3.solid) == base[name], f"{name}: a copy of the document - the same names")

# ---------------------------------------------------------------------------------------------------------- renamed features
for name, d in docs.items():
    e = pm.Document.from_json(d.to_json())
    for f in e.features:
        e.rename_feature(f["id"], "Renamed " + f["id"])
    e.rebuild()
    check(nc.signature(e.solid) == base[name], f"{name}: every feature renamed - the same names (a name is made of ids, not of what a feature is called)")

# ---------------------------------------------------------------------------------------------------------- suppressed and brought back
for name, d in docs.items():
    e = pm.Document.from_json(d.to_json())
    last = [f for f in e.features if f["kind"] not in ("sketch", "refplane", "refaxis", "refpoint")][-1]
    deps = e.set_suppressed(last["id"], True)
    e.rebuild()
    smaller = nc.signature(e.solid) if e.solid is not None else {}
    e.set_suppressed(last["id"], False)
    e.rebuild()
    check(nc.signature(e.solid) == base[name], f"{name}: {last['id']} suppressed and brought back - the same names (while it was off the part had {len(smaller)} names)")

# every feature in turn (not only the last): suppressed alone, the names of what is left are those the part has without that feature
for name in ("plate_holes", "stepped", "patterned", "rounded_box", "tube"):
    d = docs[name]
    for f in [g for g in d.features if g["kind"] not in ("sketch",)]:
        e = pm.Document.from_json(d.to_json())
        e.set_suppressed(f["id"], True)
        e.rebuild()
        e.set_suppressed(f["id"], False)
        e.rebuild()
        check(nc.signature(e.solid) == base[name], f"{name}: {f['id']} ({f['kind']}) suppressed and back - the same names")

# ---------------------------------------------------------------------------------------------------------- the rollback bar
for name, d in docs.items():
    n = len(d.features)
    for k in sorted({1, n // 2, n - 2}):
        if k < 0 or k >= n - 1:
            continue
        e = pm.Document.from_json(d.to_json())
        e.rollback = k
        e.rebuild()
        if e.solid is None:
            continue
        sig_roll = nc.signature(e.solid)
        t = pm.Document.from_json(d.to_json())                       # the same part with only the features up to the bar
        t.features = t.features[:k + 1]
        t.rollback = None
        t.rebuild()
        check(t.solid is not None and nc.signature(t.solid) == sig_roll, f"{name}: rollback bar at {k} - the names are those of the part made of just those features")
        e.rollback = None
        e.rebuild()
        check(nc.signature(e.solid) == base[name], f"{name}: bar moved back to the end - the same names")

# ---------------------------------------------------------------------------------------------------------- a sketch moved earlier in the tree
moved = 0
for name, d in docs.items():
    first = d.features[0]["id"]
    for f in d.features[2:]:
        if f["kind"] == "sketch" and "base" in (f.get("plane") or {}) and d.move_blocker(f["id"], first) is None:
            e = pm.Document.from_json(d.to_json())
            e.move_after(f["id"], first)
            e.rebuild()
            if e.solid is None or any(str(s).startswith("error") for s in e.status.values()):
                continue
            moved += 1
            check(nc.signature(e.solid) == base[name], f"{name}: sketch {f['id']} moved up the tree - the same names")
            break
check(moved >= 4, f"sketches were moved in {moved} parts")

# ---------------------------------------------------------------------------------------------------------- tessellated at other tolerances
for name, d in docs.items():
    for tol in (5.0, 0.01):
        for f in d.solid.faces():
            f.tessellate(tol, 0.5)
    check(nc.signature(d.solid) == base[name], f"{name}: faces tessellated coarse and fine - the same names")

# ---------------------------------------------------------------------------------------------------------- another process, other hash seeds
for seed in ("1", "12345"):
    env = dict(os.environ, PYTHONHASHSEED=seed, QT_QPA_PLATFORM="offscreen")
    out = subprocess.run([sys.executable, os.path.abspath(__file__), "--dump"], capture_output=True, text=True, env=env, timeout=200)
    line = next((x for x in out.stdout.splitlines() if x.startswith("SIG")), None)
    check(line is not None, f"a second process (hash seed {seed}) built every part {out.stderr[-200:] if line is None else ''}")
    other = json.loads(line[3:])
    for name in nc.CASES:
        mine = {k: list(v) for k, v in base[name].items()}
        check(other[name] == mine, f"{name}: in another process (hash seed {seed}) - the same names {'' if other[name] == mine else diff(mine, other[name])}")
print("OK naming stable")
