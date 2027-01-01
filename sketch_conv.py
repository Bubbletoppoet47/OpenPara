"""
sketch_conv.py - Convert Entities that FOLLOW THE PART.

Convert Entities copies edges of the part into the sketch.  Each copy keeps a reference to the part edge it came from (the persistent names of naming.py),
one record per converted edge, in  m.conv :

    {"kind": "seg", "ref": edge reference, "ent": line id, "t0": float, "t1": float}   a line from the point at t0 of the edge to the point at t1
                                                                                      (a straight edge: 0 to 1; a curve seen at an angle: a few short pieces)
    {"kind": "ar",  "ref": ..., "ent": arc id}                                        an arc through the edge's start, middle and end
    {"kind": "ci",  "ref": ..., "ent": circle id}                                     a circle (its centre and radius)

Whenever the part is rebuilt (Document.load_sketch) every record is resolved again against the part as it was just before the sketch, and the copy is put
where that edge projects onto the sketch plane now - the points and the size are held (fixed), so the relations and the offsets tied to them move with it.  A
record whose edge has gone keeps its last position and the sketch reports it; a record whose line / arc / circle the user deleted is dropped, so deleting a
section leaves the rest referenced.  The converted lines, arcs and circles are ordinary sketch entities in every other way (they can be offset, patterned ...).
"""
import json
import math

import numpy as np

import sk_tools as sk
import sketch_ext

CIRCLE_SAMPLES = 25


class Lost(Exception):
    pass


def sample(edge, ts):
    """World points (N, 3) of an edge at the parameters ts (0 = start, 1 = end)."""
    return np.array([tuple(edge.position_at(float(t))) for t in ts], float)


def to_plane(tfr, W):
    """World points -> plane coordinates (N, 2) of the frame tfr."""
    o, xd, yd, _ = tfr
    return np.column_stack([(W - o) @ xd, (W - o) @ yd])


# ------------------------------------------------------------------------------------------------ what a record wants
def arc_points(a, m_, b):
    """(centre, start, end) of the counter-clockwise arc through the edge's start a, middle m_ and end b, or None when they are in a line."""
    cc = sk.circumcircle(tuple(a), tuple(m_), tuple(b))
    if cc is None:
        return None
    turn = (m_[0] - a[0]) * (b[1] - m_[1]) - (m_[1] - a[1]) * (b[0] - m_[0])
    s, e = (a, b) if turn > 0 else (b, a)                    # the model's arcs run counter-clockwise from their start point
    return cc[0], tuple(s), tuple(e)


def targets(edge, rec, tfr):
    """What the record wants now: ({role: (u, v)}, radius or None).  Raises Lost."""
    kind = rec["kind"]
    if kind == "seg":
        uv = to_plane(tfr, sample(edge, [rec["t0"], rec["t1"]]))
        if float(np.linalg.norm(uv[0] - uv[1])) < 1e-9:
            raise Lost("the edge is seen end-on from this sketch")
        return {"a": tuple(uv[0]), "b": tuple(uv[1])}, None
    if kind == "ar":
        uv = to_plane(tfr, sample(edge, [0.0, 0.5, 1.0]))
        got = arc_points(uv[0], uv[1], uv[2])
        if got is None:
            raise Lost("the arc is seen edge-on from this sketch")
        c, s, e = got
        return {"c": tuple(c), "s": s, "e": e}, None
    if kind == "ci":
        uv = to_plane(tfr, sample(edge, np.linspace(0.0, 1.0, CIRCLE_SAMPLES)))
        cc = sk.circumcircle(tuple(uv[3]), tuple(uv[10]), tuple(uv[19]))
        if cc is None:
            raise Lost("the circle is seen edge-on from this sketch")
        return {"c": tuple(cc[0])}, float(cc[1])
    raise Lost("unknown kind of record")


def alive(m, rec):
    """Does the line / arc / circle of the record still exist (the user may have deleted it)?"""
    k = {"seg": m.lns, "ar": m.ars, "ci": m.cis}.get(rec["kind"])
    return k is not None and rec["ent"] in k


def roles(m, rec):
    """{role: point id} of the record's entity."""
    e = rec["ent"]
    if rec["kind"] == "seg":
        a, b = m.lns[e]
        return {"a": a, "b": b}
    if rec["kind"] == "ar":
        ar = m.ars[e]
        return {"c": ar["c"], "s": ar["s"], "e": ar["e"]}
    return {"c": m.cis[e]["c"]}


def repoint(m, rec, role, pid):
    """Let the record's entity use point `pid` for `role`."""
    e = rec["ent"]
    if rec["kind"] == "seg":
        a, b = m.lns[e]
        m.lns[e] = [pid, b] if role == "a" else [a, pid]
    elif rec["kind"] == "ar":
        m.ars[e][role] = pid
    else:
        m.cis[e]["c"] = pid


def hold_radius(m, cid, r):
    """Set the radius of circle `cid` and hold it there (a fixed relation on the circle). True when that is a different size than before."""
    moved = abs(m.cis[cid]["r"] - r) > 1e-9
    m.cis[cid]["r"] = r
    for c in m.cons:
        if c["type"] == "fixed" and c["refs"] == [("ci", cid)]:
            moved = moved or abs(c.get("r", -1.0) - r) > 1e-9
            c["r"] = r
            return moved
    sk.con(m, "fixed", [("ci", cid)], r=r)
    return True


# ------------------------------------------------------------------------------------------------ making records
def add_record(m, kind, ref, ent, **kw):
    """Note that the line / arc / circle `ent` of the model is a copy of the part edge `ref` (kw: t0, t1 for a line)."""
    rec = {"kind": kind, "ref": ref, "ent": ent}
    rec.update(kw)
    m.conv.append(rec)
    return rec


def hold(m, ent_kind, ent):
    """Fix the points of a just converted line / arc / circle where they are, and a circle's size (as Convert Entities always did for the points)."""
    def fix(pid):
        if pid != 0 and not any(c["type"] == "fixed" and c["refs"] == [("pt", pid)] for c in m.cons):
            sk.con(m, "fixed", [("pt", pid)], xy=tuple(m.pts[pid]))
    if ent_kind == "ln":
        for p in m.lns[ent]:
            fix(p)
    elif ent_kind == "ar":
        for p in (m.ars[ent]["c"], m.ars[ent]["s"], m.ars[ent]["e"]):
            fix(p)
    else:
        fix(m.cis[ent]["c"])
        hold_radius(m, ent, m.cis[ent]["r"])


# ------------------------------------------------------------------------------------------------ following the part
def label(rec):
    return {"seg": "line", "ar": "arc", "ci": "circle"}[rec["kind"]]


def apply(doc, fid, m):
    """Put every converted line / arc / circle of sketch `fid` where its part edge is now.
    Returns (problems as texts, True when something moved or a record was dropped - the sketch should then be stored again)."""
    if not m.conv:
        return [], False
    plane = doc.planes.get(fid)
    if plane is None:
        return [], False
    tfr = sketch_ext.frame(plane)
    solid = doc.solid_before(fid)
    keep, problems, changed, want = [], [], False, []
    for rec in m.conv:
        if not alive(m, rec):                                 # the user deleted that piece: its record goes, the others stay
            changed = True
            continue
        keep.append(rec)
        before = json.dumps(rec["ref"], sort_keys=True, default=str)
        try:
            if solid is None:
                raise Lost("there is no part before this sketch")
            try:
                edge = doc.resolve_edge(rec["ref"], solid)
            except Exception as ex:                           # noqa: BLE001  (the edge is gone, or cannot be told from its neighbours)
                raise Lost("the edge it was copied from cannot be found" if isinstance(ex, (KeyError, TypeError, ValueError)) or not str(ex) else str(ex))
            want.append((rec, targets(edge, rec, tfr)))
            rec.pop("lost", None)
        except Lost as ex:
            rec["lost"] = str(ex)
            problems.append(f"Converted {label(rec)}: {ex} (it keeps its last position).")
        if json.dumps(rec["ref"], sort_keys=True, default=str) != before:
            changed = True                                    # the reference learned the names / place it has now: keep them
    m.conv = keep
    claim = {}                                                # point id -> the first place asked for
    for rec, (pos, radius) in want:
        ids = roles(m, rec)
        for role, uv in pos.items():
            pid = ids[role]
            if pid not in claim:
                claim[pid] = uv
            elif math.hypot(claim[pid][0] - uv[0], claim[pid][1] - uv[1]) > 1e-6:      # two edges that met there do not meet any more: each gets its own point
                new = m.add_point(*uv)
                repoint(m, rec, role, new)
                claim[new] = uv
                changed = True
    for pid, uv in claim.items():
        changed = sketch_ext._fix(m, pid, uv) or changed
    for rec, (pos, radius) in want:
        if radius is not None:
            changed = hold_radius(m, rec["ent"], radius) or changed
    return problems, changed


def ent_keys(m):
    """The keys ("ln" / "ar" / "ci", id) of every converted line, arc and circle."""
    return {({"seg": "ln"}.get(r["kind"], r["kind"]), r["ent"]) for r in m.conv}
