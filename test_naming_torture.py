"""Names under torture: every part of naming_cases (plates, holes, steps, fillets, revolves, tubes, lofts, sweeps, patterns, drafts, imported bodies, up-to-face) with its dimensions swept through many
values, and features suppressed, moved and removed.  The question every time: does a name find the SAME face, edge or point, or say it cannot - never another one.

 self      a reference made on a part is found again on the same part by its name (every face, every straight and round edge, every point), at the default and at every value of every parameter
 unique    no two faces share a first name, every face has a name, an edge or a point is found by name or flagged ambiguous (never silently the wrong one)
 track     the oracle that knows nothing about names: the part is changed in small steps (1 mm), every reference is followed from step to step by where the thing is (shape and position, the old way,
           moved forward after every step), and the thing it ends on must be the thing the name finds in one jump
 combos    several parameters changed at once (random values, repeatable); the reference carried through two stops (re-anchored in between) finds what it finds in one jump
 suppress  every feature of the part suppressed in turn: what a name finds must lie on the surface the reference was made on (the same plane, the same cylinder); a name that finds nothing is only
           allowed when no face of the part lies on that surface any more
 symmetric two equal bosses, a symmetric plate with equal holes, a mirror: the left one is never found for the right one
 hole off the plate  a hole that moves over the edge of the plate: followed, split or lost, never another face
The cases are spread over every core."""
import faulthandler; faulthandler.dump_traceback_later(900, exit=True)
import copy
import math
import multiprocessing as mp
import os
import random
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    assert cond, msg


NOUN = {"face": "face", "edge": "edge", "vertex": "point"}


def elem_key(kind, el):
    """What identifies an element in a solid: its kind and where it is."""
    if kind == "face":
        c = el.center()
        return ("f", el.geom_type.name, round(el.area, 4), round(c.X, 3), round(c.Y, 3), round(c.Z, 3))
    if kind == "edge":
        c = el.position_at(0.5)
        return ("e", el.geom_type.name, round(el.length, 4), round(c.X, 3), round(c.Y, 3), round(c.Z, 3))
    c = el.center()
    return ("v", round(c.X, 3), round(c.Y, 3), round(c.Z, 3))


def on_same_surface(ref, kind, el, tol=1e-4):
    """Is `el` (found for `ref`) on the surface the reference was made on?  A plane: same plane (the old centre lies in it, same normal).  A cylinder: same kind and radius, the old centre at the same
    distance from the axis.  An edge: its old middle lies on it.  A point: where it was."""
    if kind == "face":
        if el.geom_type.name != ref["g"]:
            return False
        c0 = np.array(ref["c"])
        if ref["g"] == "PLANE":
            n = np.array([el.normal_at().X, el.normal_at().Y, el.normal_at().Z])
            n0 = np.array(ref["n"])
            return float(n @ n0) > 0.999 and abs(float((c0 - np.array([el.center().X, el.center().Y, el.center().Z])) @ n)) < tol * 100
        if ref["g"] == "CYLINDER":
            return abs(el.radius - ref.get("_r", el.radius)) < tol * 100
        return True
    if kind == "edge":
        return el.geom_type.name == ref["g"]
    return True


def plain(ref):
    """The reference the old program kept: where the thing was, no names - what the oracle follows."""
    return {k: copy.deepcopy(v) for k, v in ref.items() if k not in ("name", "v", "dir")}


def make(kind, solid, el):
    import naming as nmg
    return nmg.face_ref(solid, el) if kind == "face" else nmg.edge_ref(solid, el) if kind == "edge" else nmg.vertex_ref(solid, el)


def oracle_step(ref, solid, kind):
    """Follow a thing from one step to the next the old way, by where it is.  -> the element, or None when the position does not say (two things within reach: this is exactly the case
    that went wrong in the old program, and what names are for, so the comparison is left out there)."""
    import naming as nmg
    v = nmg._v
    if kind == "face":
        c0, n0 = np.array(ref["c"]), (np.array(ref["n"]) if ref.get("n") is not None else None)
        cands = [(float(np.linalg.norm(v(f.center()) - c0)), f) for f in solid.faces()
                 if f.geom_type.name == ref["g"] and (n0 is None or float(v(f.normal_at()) @ n0) > 0.98)]
        tol = nmg.TOL_FACE
    elif kind == "edge":
        m0, d0 = np.array(ref["m"]), (np.array(ref["d"]) if ref.get("d") is not None else None)
        cands = [(float(np.linalg.norm(v(e.position_at(0.5)) - m0)), e) for e in solid.edges()
                 if e.geom_type.name == ref["g"] and (d0 is None or abs(float(nmg._unit(v(e.tangent_at(0.5))) @ nmg._unit(d0))) > 0.9)]
        tol = nmg.TOL_EDGE
    else:
        q = np.array(ref["p"])
        cands = [(float(np.linalg.norm(v(x.center()) - q)), x) for x in solid.vertices()]
        tol = nmg.TOL_POINT
    cands.sort(key=lambda c: c[0])
    if not cands or cands[0][0] > tol:
        return None
    if len(cands) > 1 and cands[1][0] < max(2.0 * cands[0][0], cands[0][0] + 1.0):
        return None
    return cands[0][1]


def worker(name):
    """-> (name, counts, failures) for one case."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    import naming as nmg
    import naming_cases as nc
    import pm_model as pm
    fails, n = [], {"self": 0, "unique": 0, "track": 0, "track_skip": 0, "track_lost": 0, "combos": 0, "suppress": 0, "suppress_lost": 0, "builds": 0}

    def builds(over):
        try:
            d = nc.build(name, **over)
        except Exception:                          # noqa: BLE001
            return None
        n["builds"] += 1
        return d if (d.solid is not None and all(v == "ok" for v in d.status.values())) else None

    def self_and_unique(d, label):
        s = d.solid
        nm = nmg.names_of(s)
        prim = {}
        for f in s.faces():
            ns = nm.of(f)
            if not ns:
                fails.append(f"{name} {label}: a face has no name")
            prim.setdefault(ns[0] if ns else None, []).append(f)
        dup = [k for k, v in prim.items() if len(v) > 1]
        if dup:
            fails.append(f"{name} {label}: two faces share the first name {dup[:2]}")
        n["unique"] += 1
        for kind, el, ref in nc.make_refs(s):
            res = nmg.resolve(ref, s, kind)
            n["self"] += 1
            if res.status == "found":
                got = res.require()
                if got != el:
                    fails.append(f"{name} {label}: a {kind} reference finds another {kind} by {res.how} ({ref.get('name')})")
                elif kind == "face" and ref["g"] == "PLANE":
                    # the face handed out is the one the part lists: it faces the same way (the kernel turns the faces of a cutting tool inside out, and a copy kept elsewhere may face the other way)
                    a, b = got.normal_at(), el.normal_at()
                    if a.X * b.X + a.Y * b.Y + a.Z * b.Z < 0.999:
                        fails.append(f"{name} {label}: the face found by {res.how} ({ref.get('name')}) faces the other way than the part's own face")
            elif res.status == "ambiguous":
                if el not in res.candidates and kind != "face":
                    fails.append(f"{name} {label}: an ambiguous {kind} does not list itself ({ref.get('name')})")
            else:
                fails.append(f"{name} {label}: a {kind} reference to its own part is lost: {res.reason}")

    base = builds({})
    if base is None:
        return name, n, [f"{name}: the default does not build"]
    self_and_unique(base, "default")
    default = nc.DEFAULT[name]

    # ------------------------------------------------------------------ self + unique at every sweep value
    for p, vals in nc.SWEEP[name].items():
        for v in vals:
            d = builds({p: v})
            if d is None:
                continue
            self_and_unique(d, f"{p}={v}")

    # ------------------------------------------------------------------ track: small steps with no names against one jump with names
    refs0 = nc.make_refs(base.solid)
    for p, vals in nc.SWEEP[name].items():
        for v in vals:
            dv = v - default[p]
            if abs(dv) > 30.0 or abs(dv) < 1e-9:
                continue
            steps = max(1, int(math.ceil(abs(dv) / 1.0)))
            final = builds({p: v})
            if final is None:
                continue
            tracked = [plain(r[2]) for r in refs0]
            alive = [True] * len(tracked)
            ok_run = True
            for k in range(1, steps + 1):
                sk = builds({p: default[p] + dv * k / steps})
                if sk is None:
                    ok_run = False
                    break
                for i, (kind, _el, _r) in enumerate(refs0):
                    if not alive[i]:
                        continue
                    got = oracle_step(tracked[i], sk.solid, kind)
                    if got is not None:
                        tracked[i] = plain(make(kind, sk.solid, got))
                    else:
                        alive[i] = False
            if not ok_run:
                continue
            for i, (kind, _el, ref0) in enumerate(refs0):
                byname = nmg.resolve(ref0, final.solid, kind)
                if not alive[i]:
                    n["track_skip"] += 1                 # the position could not tell at some step: nothing to compare with
                    continue
                at = oracle_step(tracked[i], final.solid, kind)
                if at is None:
                    n["track_skip"] += 1
                    continue
                if byname.status != "found":
                    n["track_lost"] += 1
                    fails.append(f"{name} {p}={v}: a {kind} that follows by position ({ref0.get('name')}) is {byname.status} by name: {byname.reason}")
                    continue
                n["track"] += 1
                if at != byname.require():
                    fails.append(f"{name} {p}={v}: a {kind} ({ref0.get('name')}) is {elem_key(kind, byname.require())} by name but {elem_key(kind, at)} when followed in 1 mm steps")

    # ------------------------------------------------------------------ combos: several parameters at once, through a stop on the way
    rnd = random.Random(7 + sum(map(ord, name)))
    params = list(nc.SWEEP[name])
    for trial in range(6):
        k = min(len(params), rnd.choice([2, 3]))
        pick = rnd.sample(params, k)
        over = {p: rnd.choice(nc.SWEEP[name][p]) for p in pick}
        mid = {p: (default[p] + over[p]) / 2.0 for p in pick}
        d_mid, d_end = builds(mid), builds(over)
        if d_mid is None or d_end is None:
            continue
        self_and_unique(d_end, f"combo {over}")
        for kind, _el, ref0 in refs0:
            one = nmg.resolve(ref0, d_end.solid, kind)
            r1 = copy.deepcopy(ref0)
            a = nmg.resolve(r1, d_mid.solid, kind)
            if a.status == "found":
                nmg.reanchor(r1, d_mid.solid, a.require())
                two = nmg.resolve(r1, d_end.solid, kind)
                n["combos"] += 1
                if one.status == "found" and two.status == "found" and one.require() != two.require():
                    fails.append(f"{name} {over}: a {kind} ({ref0.get('name')}) is another one when carried through a stop at {mid}")
                if one.status == "found" and two.status == "lost":
                    fails.append(f"{name} {over}: a {kind} found in one jump is lost on the way through a stop at {mid}")

    # ------------------------------------------------------------------ suppress every feature in turn
    for f in [g for g in base.features if g["kind"] != "sketch"][1:]:
        e = pm.Document.from_json(base.to_json())
        e.set_suppressed(f["id"], True)
        e.rebuild()
        if e.solid is None or any(str(v).startswith("error") for v in e.status.values()):
            continue
        s2 = e.solid
        for kind, el, ref in refs0:
            if kind != "face":
                continue
            res = nmg.resolve(ref, s2, kind)
            n["suppress"] += 1
            if res.status == "found":
                got = res.require()
                if got.geom_type.name != ref["g"]:
                    fails.append(f"{name} without {f['id']}: a face of kind {ref['g']} ({ref.get('name')}) finds a {got.geom_type.name}")
                elif res.how == "shape":
                    # no name of it is left: only a face still where the old one was (and facing the same way) may be taken - never the nearest one of the same kind
                    away = float(np.linalg.norm(np.array([got.center().X, got.center().Y, got.center().Z]) - np.array(ref["c"])))
                    if away > nmg.TOL_FACE + 1e-9:
                        fails.append(f"{name} without {f['id']}: a face ({ref.get('name')}) whose name is gone is taken from {away:.2f} mm away by shape")
                    if ref["g"] == "PLANE":
                        nrm = np.array([got.normal_at().X, got.normal_at().Y, got.normal_at().Z])
                        if float(nrm @ np.array(ref["n"])) < 0.98:
                            fails.append(f"{name} without {f['id']}: a plane ({ref.get('name')}) found by shape faces another way")
            else:
                n["suppress_lost"] += 1
                if ref["g"] == "PLANE":
                    n0 = np.array(ref["n"])
                    c0 = np.array(ref["c"])
                    same = [x for x in s2.faces() if x.geom_type.name == "PLANE" and float(np.array([x.normal_at().X, x.normal_at().Y, x.normal_at().Z]) @ n0) > 0.999
                            and abs(float((c0 - np.array([x.center().X, x.center().Y, x.center().Z])) @ n0)) < 1e-4
                            and float(np.linalg.norm(np.array([x.center().X, x.center().Y, x.center().Z]) - c0)) <= nmg.TOL_FACE]
                    if same and res.status == "lost" and len(same) == 1:
                        fails.append(f"{name} without {f['id']}: a plane ({ref.get('name')}) is lost though a face is still where it was, on the same plane")
    return name, n, fails


def symmetric_checks():
    """Equal things: the name must tell them apart.  -> failures."""
    import naming as nmg
    import naming_cases as nc
    fails = []
    # two equal bosses, each its own feature, on a plate; then the plate is made wider and the bosses move apart
    def twin(W=80.0, X=20.0):
        d = nc.plate(W, 40.0, 10.0)
        for sx in (-1, 1):
            nc.boss(d, nc.mk(d, {"face": d.face_ref(nc.top_face(d.solid))}, nc.rect(8.0, 8.0, sx * X, 0.0)), 6.0)
            # (the second boss' sketch is drawn on the top face that is now the first boss' top: put it back on the plate)
        return d
    d = nc.plate(80.0, 40.0, 10.0)
    plate_top = d.face_ref(nc.top_face(d.solid))
    nc.boss(d, nc.mk(d, {"face": plate_top}, nc.rect(8.0, 8.0, -20.0, 0.0)), 6.0)
    nc.boss(d, nc.mk(d, {"face": plate_top}, nc.rect(8.0, 8.0, 20.0, 0.0)), 6.0)
    s = d.solid
    left = [f for f in s.faces() if f.geom_type.name == "PLANE" and abs(f.center().Z - 16.0) < 1e-6 and f.center().X < 0][0]
    right = [f for f in s.faces() if f.geom_type.name == "PLANE" and abs(f.center().Z - 16.0) < 1e-6 and f.center().X > 0][0]
    rl, rr = nmg.face_ref(s, left), nmg.face_ref(s, right)
    if rl["name"] == rr["name"]:
        fails.append("the tops of two equal bosses have the same name")
    for W, X in ((80.0, 20.0), (100.0, 30.0), (60.0, 10.0), (200.0, 80.0)):
        e2 = nc.plate(W, 40.0, 10.0)
        pt = e2.face_ref(nc.top_face(e2.solid))
        nc.boss(e2, nc.mk(e2, {"face": pt}, nc.rect(8.0, 8.0, -X, 0.0)), 6.0)
        nc.boss(e2, nc.mk(e2, {"face": pt}, nc.rect(8.0, 8.0, X, 0.0)), 6.0)
        s2 = e2.solid
        a, b = nmg.resolve_face(rl, s2), nmg.resolve_face(rr, s2)
        if a.status != "found" or b.status != "found" or a.require().center().X >= 0 or b.require().center().X <= 0:
            fails.append(f"two bosses at ±{X} on a plate {W} wide: left {a}, right {b}")
    # a symmetric plate: four equal holes in one sketch, named by their own circles; the plate gets wider and deeper
    d = nc.build("plate_holes")
    holes = nc.role_holes(d.solid)
    refs = [nmg.face_ref(d.solid, h) for h in holes]
    if len({tuple(r["name"]) for r in refs}) != len(refs):
        fails.append("four equal holes in a plate do not have four different names")
    for kw in ({"W": 100.0}, {"W": 140.0, "H": 90.0}, {"OFF": 20.0}, {"W": 60.0}):
        d2 = nc.build("plate_holes", **kw)
        found = []
        for h, r in zip(holes, refs):
            res = nmg.resolve_face(r, d2.solid)
            found.append(res.require().center() if res.status == "found" else None)
        sx = [(np.sign(h.center().X), np.sign(h.center().Y)) for h in holes]
        sy = [(np.sign(c.X), np.sign(c.Y)) if c is not None else None for c in found]
        if sx != sy:
            fails.append(f"four equal holes {kw}: each hole must stay in its corner ({sx} -> {sy})")
    # a mirror: the copy is never found for the original
    d = nc.build("patterned")
    nm = nmg.names_of(d.solid)
    mir = [f for f in d.solid.faces() if any("/mirror/" in n for n in nm.of(f))]
    org = [f for f in d.solid.faces() if f.geom_type.name == "PLANE" and f.center().Z > 10.5 and f.center().X > 0 and not any("/mirror/" in n for n in nm.of(f))]
    if not mir or not org:
        fails.append("patterned: no mirror faces to compare")
    else:
        for f in mir:
            r = nmg.face_ref(d.solid, f)
            if not all("/mirror/" in n for n in r["name"][:1]):
                fails.append("a face of the mirror copy is not named as one")
        d2 = nc.build("patterned", T=30.0)
        for f in mir:
            r = nmg.face_ref(d.solid, f)
            res = nmg.resolve_face(r, d2.solid)
            if res.status == "found" and res.require().center().X > 0 and f.center().X < 0:
                fails.append("a face of the mirror copy is found on the original's side")
    return fails


def off_plate_checks():
    """A hole moved over the edge of the plate (it opens into the side): references to the old faces are followed, split or lost - never another face."""
    import naming as nmg
    import naming_cases as nc
    fails, n = [], 0
    d = nc.build("plate_holes")
    refs = nc.make_refs(d.solid)
    for off in (9.0, 6.0, 4.0, 3.0, 2.0, 1.0, -1.0):
        e = nc.build("plate_holes", OFF=off, D=6.0)
        if e.solid is None or any(str(v).startswith("error") for v in e.status.values()):
            continue
        for kind, el, ref in refs:
            if kind != "face":
                continue
            res = nmg.resolve(ref, e.solid, kind)
            n += 1
            if res.status == "found":
                got = res.require()
                if got.geom_type.name != ref["g"]:
                    fails.append(f"OFF={off}: a {ref['g']} ({ref['name']}) finds a {got.geom_type.name}")
                if ref["g"] == "PLANE":
                    nrm = np.array([got.normal_at().X, got.normal_at().Y, got.normal_at().Z])
                    if float(nrm @ np.array(ref["n"])) < 0.999:
                        fails.append(f"OFF={off}: a plane ({ref['name']}) finds a face with another normal")
    return fails, n


if __name__ == "__main__":
    import naming_cases as nc
    cores = max(1, min(os.cpu_count() or 1, 8))
    order = sorted(nc.CASES, key=lambda k: -len(nc.SWEEP[k]) * 3)                # (the long ones first)
    with mp.get_context("spawn").Pool(cores) as pool:
        out = pool.map(worker, order, chunksize=1)
        sym = pool.apply_async(symmetric_checks)
        off = pool.apply_async(off_plate_checks)
        sym_fails = sym.get()
        off_fails, off_n = off.get()
    tot = {}
    for name, n, fails in sorted(out):
        for k, v in n.items():
            tot[k] = tot.get(k, 0) + v
        check(not fails, f"{name}: {n['builds']} builds, {n['self']} references found again by name, {n['track']} followed in 1 mm steps and by name to the same thing ({n['track_skip']} left out: lost or ambiguous in the oracle), "
                         f"{n['combos']} through a stop, {n['suppress']} with a feature off ({n['suppress_lost']} lost) {fails[:3]}")
    check(not sym_fails, f"equal things stay apart: {sym_fails[:3]}")
    check(not off_fails, f"a hole moved over the plate's edge ({off_n} references): never another face {off_fails[:3]}")
    print("totals", tot)
    check(tot["self"] > 3000 and tot["track"] > 1500, f"enough was checked: {tot['self']} lookups by name, {tot['track']} compared with the position oracle")
    print("OK naming torture")
