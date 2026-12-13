"""
naming_rig.py - an assembly window with two parts and mates made the way a person makes them, for the tests of persistent names (test_naming_follow*.py).  Not a test itself.

Rig(spec) opens part A in a tab of the shell (so its Document is the live one: an edit of it is what an edit in the part window is), inserts A and B into a new assembly window, and makes the
mates of spec["mates"] through the mate panel (mate_start, set_mate_type, add_mate_ref, mate_ok).  edit(...) changes part A the way the part window does (a feature's depth, or the whole
parameter set of a naming_cases part), rebuild() is the Rebuild button.  expected() makes the same mates again from scratch on the part as it is now, picking each face by what it IS
(naming_cases.role_*), and solves them from where the parts were: what the mates must give when they have followed.

A mate in spec["mates"]:  {"type": "coincident", "a": role(solid) -> element, "b": role(solid) -> element, "value": number or None, "kind": "face" | "edge" | "vertex"}
"""
import copy
import os
import tempfile

import numpy as np
from PyQt6.QtWidgets import QApplication, QMessageBox

import asm_model as am
import gpd_app
import naming_cases as nc

app = QApplication.instance() or QApplication([])
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)


def ref_of(solid, kind, el):
    return {"face": am.face_ref, "edge": am.edge_ref, "vertex": am.vertex_ref}[kind](el, solid)


class Rig:
    def __init__(self, a_doc, b_doc, mates, case=None, params=None, tmp=None):
        self.tmp = tmp or tempfile.mkdtemp(prefix="opara_rig_")
        self.case, self.params = case, dict(params or {})
        self.mates = mates
        self.pa, self.pb = os.path.join(self.tmp, "partA.gpd"), os.path.join(self.tmp, "partB.gpd")
        open(self.pa, "w", encoding="utf-8").write(a_doc.to_json())
        open(self.pb, "w", encoding="utf-8").write(b_doc.to_json())
        self.sh = gpd_app.AppShell([self.pa])
        self.w = self.sh.new_assembly()
        self.said = []
        orig = self.w.say
        self.w.say = lambda t, *a, **k: (self.said.append(t), orig(t, *a, **k))[1]
        self.w.insert_files([self.pa, self.pb])
        self.ca, self.cb = self.w.asm.components[:2]
        self.make_mates()

    # ------------------------------------------------------------------ making mates (the mate panel)
    def item(self, c, kind, el):
        solid = self.w.solid_of(c)
        pool = {"face": solid.faces(), "edge": solid.edges(), "vertex": solid.vertices()}[kind]
        idx = next(i for i, x in enumerate(pool) if x == el)
        pt = None
        if kind == "vertex":
            q = el.center()
            pt = [q.X, q.Y, q.Z]
        return {"cid": c["id"], "kind": kind, "idx": idx, "pt": pt, "ref": {"c": c["id"], "k": kind, "r": ref_of(solid, kind, el)}, "label": kind.title()}

    def make_mates(self):
        w = self.w
        w.mate_start()
        for m in self.mates:
            w.set_mate_type(m["type"])
            kind = m.get("kind", "face")
            for c, role in ((self.ca, m["a"]), (self.cb, m["b"])):
                it = self.item(c, kind, role(w.solid_of(c)))
                w.add_mate_ref(it["ref"], it)
            if m.get("value") is not None:
                w.mate_opts["value"] = m["value"]
            w.mate_preview()
            assert not w.mate_error, w.mate_error
            w.mate_ok()
        w.mate_ok()                                              # (OK with nothing picked closes the panel)
        assert len(w.asm.mates) == len(self.mates), (len(w.asm.mates), w.said[-2:])

    # ------------------------------------------------------------------ editing part A the way the part window does
    @property
    def doc(self):
        return self.sh.part_doc(self.pa)

    def edit(self, **params):
        """Change the parameters of part A (naming_cases.build(case, **params)): same feature ids, same sketch pieces."""
        self.params.update(params)
        new = nc.build(self.case, **self.params)
        d = self.doc
        d.features, d.counter, d.params = copy.deepcopy(new.features), dict(new.counter), dict(new.params)
        d.rebuild()
        assert all(v == "ok" for v in d.status.values()), d.status

    def set_feature(self, fid, key, value):
        """What the window of the part does when a depth is typed: the feature's field, then rebuild."""
        d = self.doc
        f = d.feature(fid)
        cur = f
        parts = key.split(".")
        for p in parts[:-1]:
            cur = cur[p]
        cur[parts[-1]] = value
        d.rebuild()
        assert all(v == "ok" for v in d.status.values()), d.status

    # ------------------------------------------------------------------ the Rebuild button
    def rebuild(self):
        """The Rebuild button of the assembly window.  -> the status line it says."""
        self.pre_json = self.w.asm.to_json()
        n0 = len(self.w.undo)
        self.said.clear()
        self.w.refresh_parts(manual=True)
        self.undo_steps = len(self.w.undo) - n0
        return self.said[-1] if self.said else ""

    def poses(self, w=None):
        w = w or self.w
        out = {}
        for c in w.asm.components:
            R, t = w.asm.pose(c)
            out[c["id"]] = (np.array(t, float), np.array(R, float))
        return out

    # ------------------------------------------------------------------ what the mates must give
    def expected(self):
        """The mates made again from scratch on part A and B as they are now (each face picked by its role), solved from the poses the parts had before the Rebuild (self.pre_json)."""
        A = am.Assembly.from_json(self.pre_json)
        A.solid_fn = lambda c: self.w.solid_of(c)
        for mt, spec in zip(A.mates, self.mates):
            kind = spec.get("kind", "face")
            for r, c, role in zip(mt["refs"], (self.ca, self.cb), (spec["a"], spec["b"])):
                solid = self.w.solid_of(c)
                r["r"] = ref_of(solid, kind, role(solid))
        ok = A.solve()
        out = {}
        for c in A.components:
            R, t = A.pose(c)
            out[c["id"]] = (np.array(t, float), np.array(R, float))
        return ok, out, A

    def close(self):
        try:
            self.w.close()
            self.sh.close()
        except Exception:                                        # noqa: BLE001
            pass


def same_pose(p, q, atol=1e-3, spin=False):
    """Two poses {id: (t, R)} are the same.  spin=True: a rotation about the axis of a pin is free, so only its axis (the third column of R) is compared."""
    for k in p:
        t1, R1 = p[k]
        t2, R2 = q[k]
        if spin:
            if not (np.allclose(R1[:, 2], R2[:, 2], atol=atol) and np.allclose(t1, t2, atol=atol)):
                return False
            continue
        elif not (np.allclose(t1, t2, atol=atol) and np.allclose(R1, R2, atol=atol)):
            return False
    return True
