"""
pm_model.py - the document of the parametric modeller: an ordered FEATURE TREE per part, rebuilt from the top (SolidWorks style).

    Document
      params   {name: expression}          global equations ("Globals"), e.g. {"W": "40", "H": "W/2"}
      features [Feature, ...]              sketch / extrude / fillet / chamfer, in order
      rollback index of the last feature that is built (None = all)

Every number in a feature is an EXPRESSION (a string such as "H*2+1") that may use the globals.  rebuild() runs the features in order on the
OpenCascade kernel (build123d); a feature that fails is marked with its error and the ones after it are not built (as in SolidWorks).

References to faces and edges are not numbers ("Face7" breaks when the model changes): a face is stored as the point + normal where you
clicked it, an edge as its midpoint + direction; on every rebuild they are matched to the closest face / edge of the new solid.
"""
import copy
import json
import math

import numpy as np
from build123d import Align, Axis, Box, Compound, Edge, Face, Location, Matrix, Plane, PositionMode, Transition, Vector, Wire, extrude, loft, revolve, sweep
from OCP.gp import gp_Trsf

import cfg_ids
import diag
import naming as nmg
import naming_tool as nmt
import refgeo
import settings
import sketch_conv
import sketch_ext
import sk_tools as sk
import sketcher_core as sc

BASE_PLANES = {"Front": Plane.XZ, "Top": Plane.XY, "Right": Plane.YZ}     # normals: -Y (to the viewer in front), +Z, +X
FUNCS = {k: getattr(math, k) for k in ("sin", "cos", "tan", "atan", "sqrt", "pi", "radians", "degrees", "floor", "ceil")}
FUNCS.update({"abs": abs, "min": min, "max": max, "round": round})


# features that add or remove a shape and so can be repeated by a pattern / mirror
SOLID_FEATURES = ("extrude", "cut", "revolve", "revolve_cut", "sweep", "sweep_cut", "loft", "loft_cut", "weld")

class ModelError(Exception):
    pass


def new_feature(kind, **kw):
    return {"id": None, "name": None, "kind": kind, "suppressed": False, **kw}


# How each kind of feature names the faces it makes (naming.py).  Every kind must be here (test_naming_contract.py): "none" = it makes no faces; "tool" = the faces of its tool are named
# by the sketch pieces (naming_tool.py) and carried through the Boolean; "round" = a blend face is named by its edge; "copies" = the copy of a named face is <feature>/copyK/<name>;
# "order" = the faces of a body brought in are numbered in the stored order; "weak" = the add-on builds the shape, faces it did not name get weak names (<feature>/~n).
NAMING = {"sketch": "none", "refplane": "none", "refaxis": "none", "refpoint": "none",
          "extrude": "tool", "cut": "tool", "revolve": "tool", "revolve_cut": "tool", "sweep": "tool", "sweep_cut": "tool", "loft": "tool", "loft_cut": "tool",
          "fillet": "round", "chamfer": "round", "pattern": "copies", "mirror": "copies", "imported": "order",
          "partgen": "weak", "fencemesh": "weak", "flatten": "weak", "weld": "weak"}


WELD_WAITING = "pick the edge the weld goes along"
FLAT_WAITING = "pick the face that stays in place: click the biggest flat face of the sheet"       # (the panel shows this as a hint, not as an error)


class _Both:
    """A method that can be called on the class (old callers, no document) and on a document (which knows its own part)."""
    def __init__(self, fn):
        self.fn = fn

    def __get__(self, obj, cls=None):
        fn = self.fn
        return lambda *a, **k: fn(obj, *a, **k)


class Document:
    def __init__(self):
        self.driven_drift = []               # labels of the sheet-driven values that were edited in the part at the last cfg_capture (the sheet sets them back at its next refresh)
        self.scale_set = False               # True once the first dimension of the part has set the scale of its sketches (never goes back)
        self.dimvals = {}                    # values of the dimensions the user gave a name, for formulas (filled by rebuild)
        self.params = {}
        self.param_kinds = {}                # {global name: 'number' | 'angle'}; anything else is a length (units follow File > Units)
        self.sims = []                       # linked simulation files (sim_links.py)
        self.renders = []                    # linked render projects (.gpr)
        self.material = {"name": "Steel (generic)", "density": 7850.0, "E_MPa": 200000.0, "nu": 0.30, "Sy_MPa": 250.0, "Su_MPa": 400.0}   # density kg/m3, see mat_lib.py
        self.display = {"color": None, "opacity": 1.0}                      # how the part is drawn (Display tab)
        self.cfg = {"active": "Default", "names": ["Default"], "cols": [], "cells": {"Default": {}}}
        self.features = []
        self.rollback = None            # index of the last built feature (None = the end)
        self.counter = {}
        self.values = {}                # evaluated globals
        self.solid = None               # the part after the last built feature
        self.status = {}                # feature id -> "ok" | "error: ..." | "not built" | "suppressed"
        self.planes = {}                # sketch id -> build123d Plane (where it ended up)
        self.refgeo = {}                # reference plane / axis feature id -> entity (see refgeo.py)
        self.ext_out = {}               # add-on feature id -> what that add-on's build left besides the solid (the Fencing Generator add-on's mesh, for its read-outs)
        self.after = {}                 # feature id -> the solid after that feature (for rollback and picking)
        self.names = {}                 # feature id -> the names of the faces of the solid after that feature (naming.py); derived on every rebuild, not saved
        self.models = {}                # sketch id -> its solved sketcher_core.Model (live: the sketch editor works on it)
        self.reports = {}               # sketch id -> the solver report (degrees of freedom, conflicts)

    # ------------------------------------------------------------------ editing
    def add(self, feat):
        k = feat["kind"]
        self.counter[k] = self.counter.get(k, 0) + 1
        title = {"sketch": "Sketch", "extrude": "Boss-Extrude", "cut": "Cut-Extrude", "fillet": "Fillet", "chamfer": "Chamfer",
                 "revolve": "Boss-Revolve", "revolve_cut": "Cut-Revolve", "sweep": "Boss-Sweep", "sweep_cut": "Cut-Sweep",
                 "loft": "Boss-Loft", "loft_cut": "Cut-Loft", "pattern": "Pattern", "mirror": "Mirror",
                 "refplane": "Plane", "refaxis": "Axis", "refpoint": "Point", "partgen": "Part", "imported": "Imported", "flatten": "Flat-Pattern", "weld": "Weld"}[k]
        if k == "partgen":
            title = (feat.get("gen") or "Part").replace(" ", "-")
        if k == "pattern":
            title = "LPattern" if feat.get("ptype") == "linear" else "CirPattern"
        feat["name"] = feat["name"] or f"{title}{self.counter[k]}"
        feat["id"] = f"F{sum(self.counter.values())}"
        i = len(self.features) if self.rollback is None else self.rollback + 1     # a new feature goes after the rollback bar
        self.features.insert(i, feat)
        if self.rollback is not None:
            self.rollback = i
        return feat

    def feature(self, fid):
        return next((f for f in self.features if f["id"] == fid), None)

    def remove(self, fid):
        self.features = [f for f in self.features if f["id"] != fid]
        if self.rollback is not None:
            self.rollback = min(self.rollback, len(self.features) - 1)

    # ------------------------------------------------------------------ suppressing (a feature and everything that depends on it)
    def suppress_closure(self, fid):
        """Ids of the features that cannot be built once feature `fid` is suppressed (they use its sketch, its faces or edges, its plane / axis, or
        repeat it), in tree order.  Found by trying it on a copy: suppress, rebuild, take the first feature that now fails, suppress that too, and so
        on - so exactly the features that really depend on it follow, and independent features after it stay."""
        if self.feature(fid) is None:
            return []
        base = {i for i, st in self.status.items() if str(st).startswith("error")}
        try:
            trial = Document.from_json(self.to_json())
        except Exception:
            return []
        trial.rollback = None
        t0 = trial.feature(fid)
        if t0 is None:
            return []
        t0["suppressed"] = True
        found = []
        for _ in range(len(trial.features) + 1):
            trial.rebuild()
            bad = [g for g in trial.features if str(trial.status.get(g["id"], "")).startswith("error") and g["id"] not in base and g["id"] not in found]
            if not bad:
                break
            found.append(bad[0]["id"])
            bad[0]["suppressed"] = True
        order = {g["id"]: i for i, g in enumerate(self.features)}
        return sorted((i for i in found if i in order and not self.feature(i).get("suppressed")), key=lambda i: order[i])

    def set_suppressed(self, fid, flag):
        """Suppress / unsuppress a feature.  Suppressing also suppresses its dependents (marked "sup_by", so unsuppressing the feature brings back
        exactly those and not the ones you suppressed yourself).  Returns the ids of the dependents that changed."""
        f = self.feature(fid)
        if f is None:
            return []
        if flag:
            deps = self.suppress_closure(fid)
            f["suppressed"] = True
            f.pop("sup_by", None)
            for i in deps:
                g = self.feature(i)
                g["suppressed"], g["sup_by"] = True, fid
            return deps
        f["suppressed"] = False
        f.pop("sup_by", None)
        back = [g["id"] for g in self.features if g.get("sup_by") == fid]
        for i in back:
            g = self.feature(i)
            g["suppressed"] = False
            g.pop("sup_by", None)
        return back

    def index_of(self, fid):
        return next((i for i, f in enumerate(self.features) if f["id"] == fid), None)

    def move_blocker(self, fid, after_fid):
        """Why sketch `fid` cannot be moved to just after feature `after_fid` in the tree (a text), or None when it can."""
        i, j = self.index_of(fid), self.index_of(after_fid)
        if i is None or j is None:
            return "feature not found"
        f = self.features[i]
        if j < i:
            return None
        if f["kind"] != "sketch":
            return "only sketches can be moved"
        pl = f.get("plane") or {}
        if "face" in pl:
            return "it is drawn on a face of the part, which would not exist yet"
        if "ref" in pl and (self.index_of(pl["ref"]) is None or self.index_of(pl["ref"]) > j):
            return "its reference plane comes later"
        key = json.dumps(fid)
        for g in self.features[i + 1:j + 1]:
            if key in json.dumps(g):
                return f"'{g['name']}' uses it"
        return None

    def move_after(self, fid, after_fid):
        """Move feature `fid` to just after `after_fid` (a sketch that has to be built first). Check move_blocker first."""
        i = self.index_of(fid)
        f = self.features.pop(i)
        j = self.index_of(after_fid)
        self.features.insert(j + 1, f)
        if self.rollback is not None:
            self.rollback = min(max(self.rollback, j + 1), len(self.features) - 1)

    # ------------------------------------------------------------------ expressions
    def evaluate_params(self):
        """Resolve the globals (they may use each other, in any order)."""
        vals, pending = {}, dict(self.params)
        for _ in range(len(pending) + 1):
            for k, e in list(pending.items()):
                try:
                    vals[k] = float(eval(str(e), {"__builtins__": {}}, {**FUNCS, **vals}))
                    del pending[k]
                except NameError:
                    pass
                except Exception as ex:
                    raise ModelError(f"global '{k}' = {e}: {ex}")
        if pending:
            raise ModelError("globals cannot be resolved (a loop or an unknown name): " + ", ".join(pending))
        self.values = vals

    def num(self, expr):
        try:
            return float(eval(str(expr), {"__builtins__": {}}, {**FUNCS, **self.dimvals, **self.values}))
        except Exception as ex:
            raise ModelError(f"'{expr}': {ex}")

    # ------------------------------------------------------------------ rebuild
    def rebuild(self):
        """Run the features in order.  Fills self.solid, self.status, self.planes."""
        self.status, self.planes, self.after, self.models, self.reports = {}, {}, {}, {}, {}
        self.names = {}
        self.refgeo = {}
        self.ext_out = {}
        try:
            self.prune_cfg()
        except Exception:
            pass
        self.dimvals = {}
        solid = None
        try:
            self.evaluate_params()
        except ModelError as ex:
            self.solid = None
            for f in self.features:
                self.status[f["id"]] = "error: " + str(ex) if f is self.features[0] else "not built"
            return
        last = len(self.features) - 1 if self.rollback is None else self.rollback
        failed = False
        for i, f in enumerate(self.features):
            if i > last:
                self.status[f["id"]] = "rolled back"
                continue
            if failed:
                self.status[f["id"]] = "not built"
                continue
            if f["suppressed"]:
                self.status[f["id"]] = "suppressed"
                self.after[f["id"]] = solid
                self.names[f["id"]] = nmg.names_of(solid)
                continue
            try:
                before = solid
                with diag.timed("Part feature: " + str(f["kind"]), slow=0.5, detail=str(f.get("name") or f["id"])):
                    solid = self.run(f, solid)
                if solid is not None and solid is not before:
                    nmg.finish(solid, [before], f["id"])             # every face has a name after every feature (those no feature kind named are named by what they look like)
                self.status[f["id"]] = "ok"
            except Exception as ex:
                self.status[f["id"]] = "error: " + (str(ex) or type(ex).__name__)
                failed = True
            self.after[f["id"]] = solid
            self.names[f["id"]] = nmg.names_of(solid)
        self.solid = solid

    def run(self, f, solid):
        k = f["kind"]
        if k == "sketch":
            self.planes[f["id"]] = self.resolve_plane(f["plane"], solid)
            self.load_sketch(f)
            return solid
        if k in ("refplane", "refaxis", "refpoint"):
            return self.run_refgeo(f, solid)
        if k in ("extrude", "cut"):
            return self.run_extrude(f, solid)
        if k in ("revolve", "revolve_cut"):
            return self.run_revolve(f, solid)
        if k == "partgen":
            return self.run_partgen(f, solid)
        if k == "flatten":
            return self.run_flatten(f, solid)
        if k == "weld":
            return self.run_weld(f, solid)
        if k == "imported":
            return self.run_imported(f, solid)
        if k in ("sweep", "sweep_cut"):
            return self.run_sweep(f, solid)
        if k in ("loft", "loft_cut"):
            return self.run_loft(f, solid)
        if k == "pattern":
            return self.run_pattern(f, solid)
        if k == "mirror":
            return self.run_mirror(f, solid)
        if k in ("fillet", "chamfer"):
            if solid is None:
                raise ModelError("nothing to round yet")
            if not f["edges"]:
                raise ModelError("no edges selected")
            r = self.num(f["size"])
            if r <= 0:
                raise ModelError("the size must be positive")
            bodies = solid.solids()
            if not bodies:
                raise ModelError("nothing to round yet")
            done, used = [], 0
            for b in bodies:                                   # each body gets the edges that belong to it
                nmg.carry(solid, b)
                es = []
                for ref in f["edges"]:
                    try:
                        es.append(self.resolve_edge(ref, b))
                    except ModelError:
                        pass
                if es:
                    used += len(es)
                    rounded = b.fillet(r, es) if k == "fillet" else b.chamfer(r, None, es)
                    nmg.after_round(rounded, b, f["id"], es, "round" if k == "fillet" else "bevel")
                    done.append(rounded)
                else:
                    done.append(b)
            if not used:
                raise ModelError("an edge it refers to no longer exists")
            out = done[0] if len(done) == 1 else nmg.union(done, Compound(done))
            return self.clean(out)
        import ext
        if k in ext.KIND_ADDON:                                  # a kind an add-on brought (the Fencing Generator add-on's wire mesh panel): the add-on builds it
            spec = ext.feature(k)
            if spec is None:
                raise ModelError(f"this feature was made by the {ext.label(ext.KIND_ADDON[k])} add-on, which is not installed (File > Add-ons)")
            return spec["build"](self, f, solid)
        raise ModelError(f"unknown feature kind {k}")

    @staticmethod
    def clean(shape):
        solids = shape.solids() if hasattr(shape, "solids") else []
        if not solids:
            raise ModelError("the result has no volume")
        return nmg.carry(shape, solids[0]) if len(solids) == 1 else shape

    # ------------------------------------------------------------------ sketches
    # ------------------------------------------------------------------ the sketch model
    def load_sketch(self, f):
        """Make the live Model of a sketch feature: from its saved text (or from the old entity list), with the globals added as symbols,
        solved.  Dimensions that use a global (e.g. 'Width/2') follow it."""
        if not f.get("model"):
            f["model"] = self.legacy_model(f)
            f.pop("entities", None)
        m = sc.Model()
        m.from_json(f["model"])
        for k, e in self.params.items():
            m.params[k] = {"vals": [0.0] * len(m.configs), "input": False, "expr": str(e), "doc": True}
        for k, v in self.dimvals.items():                      # named dimensions of the sketches before this one
            if k not in m.params:
                m.params[k] = {"vals": [float(v)] * len(m.configs), "input": False, "expr": repr(float(v)), "doc": True}
        problems, moved = sketch_ext.apply(self, f["id"], m)    # points that follow geometry of earlier sketches
        p2, moved2 = sketch_conv.apply(self, f["id"], m)        # converted edges that follow the part
        problems, moved = problems + p2, moved or moved2
        self.reports[f["id"]] = sk.solve_model(m)
        self.reports[f["id"]].messages.extend(problems + list(m.tmsg))
        self.models[f["id"]] = m
        if moved:                                               # keep where they are now (a missing source then leaves them where they were)
            self.store_sketch(f["id"])
        for c in m.cons:                                      # and this one's, for the features and sketches after it
            if c["type"] in sc.DIMENSIONS and c.get("user_name") and c.get("name"):
                self.dimvals[c["name"]] = float(c["value"])
        return m

    def solid_before(self, fid):
        """The part as it was just before feature `fid` was built (None for the first feature, or when that was not built)."""
        for i, f in enumerate(self.features):
            if f["id"] == fid:
                return self.after.get(self.features[i - 1]["id"]) if i > 0 else None
        return None

    def rebuild_sketch(self, sid):
        """Rebuild only one sketch (its model and solve), leaving the other features as the last full rebuild made them.  Used while that
        sketch is being edited; the full rebuild follows when it is left."""
        f = self.feature(sid)
        if f is None or f["kind"] != "sketch":
            return None
        try:
            self.evaluate_params()
        except ModelError:
            pass
        return self.load_sketch(f)

    # ------------------------------------------------------------------ named dimensions
    def dim_name_taken(self, name, ignore=None):
        """Why `name` cannot be a dimension name (a text), or None.  Names are unique over the globals and the named dimensions."""
        if not name.isidentifier() or name.startswith("__"):
            return "a name uses letters, digits and _ and does not start with a digit"
        if name in FUNCS or name in ("e", "pi", "True", "False", "None"):
            return f"'{name}' is a function / constant name"
        if name in self.params:
            return f"'{name}' is already a global"
        for f in self.features:
            if f["kind"] != "sketch":
                continue
            m = self.sketch_model_raw(f)
            for c in m.cons:
                if c["type"] in sc.DIMENSIONS and c.get("name") == name and (f["id"], c["id"]) != ignore:
                    if c.get("user_name") or f["id"] == (ignore or (None,))[0]:
                        return f"'{name}' is already used by a dimension of {f['name']}"
            if f["id"] == (ignore or (None,))[0] and name in m.params:
                return f"'{name}' is already a symbol of this sketch"
        return None

    def rename_dimension(self, fid, cid, new):
        """Give a sketch dimension a name of your choice (unique in the part, usable in formulas).  Raises ModelError."""
        import re
        new = new.strip()
        f = self.feature(fid)
        if f is None or f["kind"] != "sketch":
            raise ModelError("no such sketch")
        m = self.sketch_model_raw(f)
        c = m.con_by_id(int(cid) if str(cid).isdigit() else cid)
        if not c or c["type"] not in sc.DIMENSIONS:
            raise ModelError("no such dimension")
        old = c.get("name")
        if new == old:
            return
        why = self.dim_name_taken(new, ignore=(fid, c["id"]))
        if why:
            raise ModelError(why)
        sym = c.get("expr") == old and old in m.params and not m.params[old].get("doc")
        if sym:                                               # the dimension is a named symbol: the symbol is renamed everywhere
            pat = re.compile(r"\b" + re.escape(old) + r"\b")
            m.params[new] = m.params.pop(old)
            for k in m.cons:
                if k.get("expr"):
                    k["expr"] = pat.sub(new, str(k["expr"]))
                if k.get("name") == old:
                    k["name"] = new
            for p in m.params.values():
                if p.get("expr"):
                    p["expr"] = pat.sub(new, str(p["expr"]))
        else:
            c["name"] = new
        c["user_name"] = True
        f["model"] = m.to_json()
        self.rename_refs(old, new, skip=fid)                  # later features / sketches / globals that used the name follow

    # ------------------------------------------------------------------ renames that follow everywhere
    FORMULA_KEYS = ("depth", "depth2", "draft", "thickness", "angle", "size", "count", "spacing", "count2", "spacing2", "d", "ang", "offset", "twist")

    def rename_refs(self, old, new, skip=None):
        """Every formula that uses the name `old` (whole word) now uses `new`: globals, feature values, sketch dimensions / symbols, and the
        cells of the Configurations table.  `skip` = a sketch id that was already rewritten."""
        import re
        if not old or old == new:
            return
        pat = re.compile(r"(?<![\w.])" + re.escape(old) + r"\b")

        def sub(t):
            return pat.sub(new, t) if isinstance(t, str) else t
        self.params = {k: sub(v) for k, v in self.params.items()}
        for f in self.features:
            for key in self.FORMULA_KEYS:
                if key in f and isinstance(f[key], str):
                    f[key] = sub(f[key])
            pl = f.get("plane")
            if isinstance(pl, dict) and isinstance(pl.get("offset"), str):
                pl["offset"] = sub(pl["offset"])
            if f["kind"] == "sketch" and f["id"] != skip:
                try:
                    m = self.sketch_model_raw(f)
                except Exception:
                    continue
                changed = False
                for c in m.cons:
                    if isinstance(c.get("expr"), str) and sub(c["expr"]) != c["expr"]:
                        c["expr"] = sub(c["expr"])
                        changed = True
                for p_ in m.params.values():
                    if isinstance(p_.get("expr"), str) and sub(p_["expr"]) != p_["expr"]:
                        p_["expr"] = sub(p_["expr"])
                        changed = True
                if changed:
                    f["model"] = m.to_json()
        for row in self.cfg.get("cells", {}).values():
            for k, v in list(row.items()):
                if isinstance(v, str):
                    row[k] = sub(v)
        self.models = {}

    def uses_name(self, name, skip_sketch=None):
        """Where else a name (a global or a named dimension) is used in a formula: a list of short descriptions, empty when nowhere."""
        import re
        pat = re.compile(r"(?<![\w.])" + re.escape(name) + r"\b")
        out = []
        for k, v in self.params.items():
            if k != name and pat.search(str(v)):
                out.append(f"global {k}")
        for f in self.features:
            for key in self.FORMULA_KEYS:
                if isinstance(f.get(key), str) and pat.search(f[key]):
                    out.append(f"{key} of {f['name']}")
            if f["kind"] == "sketch" and f["id"] != skip_sketch:
                try:
                    m = self.sketch_model_raw(f)
                except Exception:
                    continue
                if any(isinstance(c.get("expr"), str) and pat.search(c["expr"]) for c in m.cons):
                    out.append(f"a dimension of {f['name']}")
        for cn, row in self.cfg.get("cells", {}).items():
            if any(isinstance(v, str) and pat.search(v) for v in row.values()):
                out.append(f"configuration {cn}")
        return out

    def prune_cfg(self):
        """Drop Configurations columns of sketch dimensions that no longer exist."""
        cols = self.cfg.get("cols", [])
        keep = []
        for k in cols:
            if k[:2] in ("s:", "f:") and self.feature(k.split(":")[1]) is None:      # a suppress / value column of a feature that was deleted
                for row in self.cfg.get("cells", {}).values():
                    row.pop(k, None)
                continue
            if k.startswith("d:"):
                _, fid, cid = k.split(":", 2)
                f = self.feature(fid)
                try:
                    m = self.sketch_model_raw(f) if f is not None and f["kind"] == "sketch" else None
                except Exception:
                    m = None
                if m is None or m.con_by_id(int(cid) if cid.isdigit() else cid) is None:
                    for row in self.cfg.get("cells", {}).values():
                        row.pop(k, None)
                    continue
            keep.append(k)
        if len(keep) != len(cols):
            self.cfg["cols"] = keep

    def rename_global(self, old, new):
        """Rename a global.  Every formula that used it, and its column in the Configurations table, follow.  Raises ModelError."""
        new = new.strip()
        if old not in self.params:
            raise ModelError(f"no global called {old}")
        if new == old:
            return
        why = self.dim_name_taken(new)
        if why:
            raise ModelError(why)
        self.params = {(new if k == old else k): v for k, v in self.params.items()}
        if old in self.param_kinds:
            self.param_kinds[new] = self.param_kinds.pop(old)
        cfg = self.cfg
        cfg["cols"] = [f"g:{new}" if k == f"g:{old}" else k for k in cfg.get("cols", [])]
        for row in cfg.get("cells", {}).values():
            if f"g:{old}" in row:
                row[f"g:{new}"] = row.pop(f"g:{old}")
        self.rename_refs(old, new)

    def rename_feature(self, fid, new):
        """Give a feature (sketch, extrude, plane ...) a new name, unique among the features.  Raises ModelError."""
        new = new.strip()
        f = self.feature(fid)
        if f is None:
            raise ModelError("no such feature")
        if not new:
            raise ModelError("the name is empty")
        if new in ("Front", "Top", "Right") or any(g["name"].lower() == new.lower() for g in self.features if g["id"] != fid):
            raise ModelError(f"'{new}' is already used")
        f["name"] = new

    def has_dimensions(self):
        """True when the part already has a dimension (a driving one) in any sketch, or its scale was set before."""
        if self.scale_set:
            return True
        return any(c["type"] in sc.DIMENSIONS and not c.get("driven") for m in self.models.values() for c in m.cons)

    def store_sketch(self, fid):
        """Write the live Model of sketch `fid` back into its feature (without the globals)."""
        f, m = self.feature(fid), self.models[fid]
        keep = m.params
        m.params = {k: v for k, v in keep.items() if not v.get("doc")}
        try:
            f["model"] = m.to_json()
        finally:
            m.params = keep

    def legacy_model(self, f):
        """Sketch given as a list of rectangles / circles / lines (older files, tests) -> Model text."""
        m = sk.new_model()
        for e in f.get("entities", []):
            try:
                if e["kind"] == "rect":
                    cx, cy, w, h = (self.num(e.get(x, 0)) for x in ("cx", "cy", "w", "h"))
                    r = sk.add_rect_corner(m, (cx - w / 2, cy - h / 2), (cx + w / 2, cy + h / 2))
                    for t, ln, ex in (("dim_h", r["lns"][0], e["w"]), ("dim_v", r["lns"][1], e["h"])):
                        m.add_con(t, [("ln", ln)], value=self.num(ex), sign=1, **({"expr": str(ex)} if not _is_number(ex) else {}))
                elif e["kind"] == "circle":
                    cx, cy, d = (self.num(e.get(x, 0)) for x in ("cx", "cy", "d"))
                    cid = sk.add_circle(m, (cx, cy), (cx + d / 2, cy))
                    m.add_con("dim_dia", [("ci", cid)], value=d, **({"expr": str(e["d"])} if not _is_number(e["d"]) else {}))
                elif e["kind"] == "line":
                    ends = []
                    for q in ((self.num(e["x1"]), self.num(e["y1"])), (self.num(e["x2"]), self.num(e["y2"]))):
                        hit = next((i for i, p in m.pts.items() if abs(p[0] - q[0]) < 1e-9 and abs(p[1] - q[1]) < 1e-9), None)
                        ends.append(("pt", hit) if hit is not None else q)
                    sk.add_line(m, ends[0], ends[1], auto=False)
            except Exception:
                pass
        return m.to_json()

    # ------------------------------------------------------------------ extrude / cut
    @staticmethod
    def end_condition(f, which=1):
        """('blind' | 'mid' | 'through' | 'face', ...) of end 1 (older files kept 'through' / 'midplane' flags)."""
        if which == 1:
            return f.get("end1") or ("through" if f.get("through") else "mid" if f.get("midplane") else "blind")
        return f.get("end2") or "blind"

    def run_extrude(self, f, solid, tool_only=False):
        k = f["kind"]
        sk_ = self.feature(f["sketch"])
        if sk_ is None or sk_["id"] not in self.planes:
            raise ModelError("its sketch is missing or suppressed")
        if k == "cut" and solid is None:
            raise ModelError("nothing to cut yet")
        faces = self.profile(sk_, f.get("pts") or None)
        regs = self.profile_regions(sk_, f.get("pts") or None, thin=bool(f.get("thin")))      # which sketch piece made which face (names, naming_tool.py)
        plane = self.planes[sk_["id"]]
        zdir = np.array(tuple(plane.z_dir))
        diag = 200.0
        if solid is not None:
            b = solid.bounding_box()
            diag = 2.0 * float(np.linalg.norm([b.size.X, b.size.Y, b.size.Z])) + 10.0
        e1, e2 = self.end_condition(f, 1), self.end_condition(f, 2)
        d1 = self.num(f.get("depth", "10")) if e1 in ("blind", "mid") else diag
        if e1 in ("blind", "mid") and d1 <= 0:
            raise ModelError("the depth must be positive")
        two = bool(f.get("dir2"))
        d2 = (self.num(f.get("depth2", "10")) if e2 == "blind" else diag) if two else 0.0
        if two and e2 == "blind" and d2 <= 0:
            raise ModelError("the depth of direction 2 must be positive")
        taper = self.num(f.get("draft", "0")) if f.get("draft_on") else 0.0
        if taper and f.get("draft_out"):
            taper = -taper
        thin_offsets = None
        if f.get("thin"):
            t = self.num(f.get("thickness", "1"))
            if t <= 0:
                raise ModelError("the wall thickness must be positive")
            faces = [self.thin_face(p, t, f.get("thin_side", "inside")) for p in faces]
            thin_offsets = [("0", 0.0), ("+1", t), ("-1", -t), ("+h", t / 2.0), ("-h", -t / 2.0)]

        def named(tool, direction):
            return nmt.extrude(tool, f["id"], regs, np.array(tuple(plane.origin)), direction, thin_offsets)

        def prism(direction, amount, tp, only_to=None):
            tool = None
            for prof in faces:
                try:
                    t_ = extrude(prof, amount=amount, dir=Vector(*direction), taper=tp)
                except Exception as ex:
                    raise ModelError("the draft angle is too large for this depth" if tp else f"cannot extrude this profile ({ex})")
                tool = t_ if tool is None else tool + t_
            if only_to is not None:
                tool = self.stop_at_face(tool, only_to, direction)
            return tool

        face_ref = None
        if e1 == "face" or (two and e2 == "face"):
            if solid is None or not f.get("to_face"):
                raise ModelError("pick the face to extrude up to")
            face_ref = self.resolve_face(f["to_face"], solid)

        def build(sign):
            direction = zdir * sign
            if e1 == "mid":
                tool = prism(direction, d1 / 2.0, taper) + prism(-direction, d1 / 2.0, taper)
            else:
                tool = prism(direction, d1, taper, face_ref if e1 == "face" else None)
            if two:
                tool = tool + prism(-direction, d2, taper, face_ref if e2 == "face" else None)
            return tool

        rev = -1.0 if f.get("reverse") else 1.0
        if k == "extrude":
            tool = named(build(rev), zdir * rev)
            if tool_only:
                return tool
            return self.clean(tool if solid is None else self.join_add(f, solid, tool))
        # cut: the first time, go the way that removes material; the choice is kept so that the cut does not jump around later
        if f.get("dir") not in (1, -1):
            best, bv = 1, -1.0
            for sg in (1, -1):
                try:
                    v = (solid & build(float(sg))).volume
                except Exception:
                    v = 0.0
                if v > bv + 1e-9:
                    best, bv = sg, v
            f["dir"] = best
        tool = named(build(float(f["dir"]) * rev), zdir * float(f["dir"]) * rev)
        if tool_only:
            return tool
        out = self.join_common(f, solid, tool) if f.get("flip_side") else self.join_cut(f, solid, tool)
        before = sum(x.volume for x in solid.solids())
        after = sum(x.volume for x in out.solids()) if out.solids() else 0.0
        if abs(before - after) < 1e-9 * max(1.0, before) and not f.get("flip_side"):
            raise ModelError("the cut does not touch the part (try Reverse direction, or check the sketch position)")
        return self.clean(out)

    # ------------------------------------------------------------------ joining a tool to the part, with the names (naming.py) carried through
    def join_add(self, f, solid, tool):
        """The part with `tool` added (merged into one body, or kept as a second body when the feature says "merge" is off)."""
        if f.get("merge", True):
            with diag.timed("Part: boolean union", slow=0.5, detail=lambda: f"{len(solid.faces())} + {len(tool.faces())} faces"):
                out = solid + tool
            nmg.after_op(out, [solid, tool], f["id"])
            return out
        out = Compound(solid.solids() + tool.solids())
        return nmg.union([solid, tool], out)

    def join_cut(self, f, solid, tool):
        with diag.timed("Part: boolean cut", slow=0.5, detail=lambda: f"{len(solid.faces())} - {len(tool.faces())} faces"):
            out = solid - tool
        nmg.after_op(out, [solid, tool], f["id"])
        return out

    def join_common(self, f, solid, tool):
        out = solid & tool
        if out is not None:
            nmg.after_op(out, [solid, tool], f["id"])
        return out

    # ------------------------------------------------------------------ which piece of a sketch made which face (the names of the faces of a tool, naming_tool.py)
    def piece_mid(self, m, plane, kind, i):
        """A point in the middle of a sketch piece, in space (a point the profile's face has an edge through)."""
        o, xd, yd = self.sketch_frame(plane)
        if kind == "ci":
            c = m.pts[m.cis[i]["c"]]
            r = m.cis[i]["r"]
            ang = 2.356                                         # 135 degrees: away from where the circle starts, so the point is never on the seam
            return o + c[0] * xd + c[1] * yd + r * (math.cos(ang) * xd + math.sin(ang) * yd)
        if kind == "tx":                                        # a letter outline: one of its corners (the face has an edge through it)
            q = m.tl[i][len(m.tl[i]) // 3]
            return o + q[0] * xd + q[1] * yd
        p = self.piece_edge(m, plane, kind, i).position_at(0.5)
        return np.array([p.X, p.Y, p.Z])

    def profile_regions(self, sketch, pts=None, thin=False):
        """[{"key": the name of the region, "pieces": [(token, middle point, outward normal in the sketch plane or None)]}] of the closed regions of a sketch, the same
        regions and order as profile() gives faces.  A token is the kind and the permanent id of a piece ("ln7").  The region's key is its first piece."""
        m = self.models.get(sketch["id"])
        plane = self.planes.get(sketch["id"])
        if m is None or plane is None:
            return []
        o, xd, yd = self.sketch_frame(plane)
        zd = np.array(tuple(plane.z_dir))
        polys = self.region_polys(sketch) if (pts or thin) else None
        order = lambda t: (t[:2], int(t[2:]))
        out = []
        for n, reg in enumerate(sk.regions(m)):
            if pts and not any(_inside(p, polys[n][0], polys[n][1]) for p in pts):
                continue
            pieces, outer_toks = [], []
            for loop, is_outer in [(reg["outer"], True)] + [(h, False) for h in reg["holes"]]:
                for it in loop:
                    kind, i = it[0], it[1]
                    tok = f"{kind}{i}"
                    if is_outer:
                        outer_toks.append(tok)
                    mid = self.piece_mid(m, plane, kind, i)
                    nrm = None
                    if thin and is_outer:
                        nrm = self.piece_normal(m, plane, kind, i, mid, zd, polys[n])
                    pieces.append((tok, mid, nrm))
            out.append({"key": min(outer_toks, key=order) if outer_toks else f"r{n}", "pieces": pieces})
        return out

    def piece_normal(self, m, plane, kind, i, mid, zd, poly):
        """The unit normal of a piece in the sketch plane that points away from the region (outward)."""
        o, xd, yd = self.sketch_frame(plane)
        if kind == "ci":
            c = m.pts[m.cis[i]["c"]]
            v = mid - (o + c[0] * xd + c[1] * yd)
            return v / max(np.linalg.norm(v), 1e-300)
        if kind == "tx":                                        # at the corner piece_mid gave: across the outline, away from the region
            q = m.tl[i]
            k = len(q) // 3
            t2 = q[(k + 1) % len(q)] - q[k - 1]
            n2 = np.array([t2[1], -t2[0]], float)
            n2 = n2 / max(float(np.linalg.norm(n2)), 1e-300)
            uv = (q[k][0] + n2[0] * 1e-3, q[k][1] + n2[1] * 1e-3)
            if _inside(uv, poly[0], poly[1]):
                n2 = -n2
            return n2[0] * xd + n2[1] * yd
        t = self.piece_edge(m, plane, kind, i).tangent_at(0.5)
        n = np.cross(zd, np.array([t.X, t.Y, t.Z]))
        n = n / max(np.linalg.norm(n), 1e-300)
        d = 1e-3
        q = mid + n * d
        uv = ((q - o) @ xd, (q - o) @ yd)
        return -n if _inside(uv, poly[0], poly[1]) else n

    @staticmethod
    def stop_at_face(tool, face, direction):
        """Keep the part of `tool` that lies on the near side of the plane of `face` (seen from the sketch)."""
        n = face.normal_at()
        n = np.array([n.X, n.Y, n.Z])
        c = face.center()
        big = 1.0e5
        side = Plane(origin=c, z_dir=Vector(*(n if float(n @ np.array(direction)) > 0 else -n)))
        box = side.location * Box(big, big, big, align=(Align.CENTER, Align.CENTER, Align.MAX))
        out = tool & box
        if not out.solids():
            raise ModelError("the face it extrudes up to is behind the sketch")
        return out

    @staticmethod
    def thin_face(face, t, side):
        """A closed profile -> the ring of wall thickness t inside / outside / half each side of its outline."""
        w = face.outer_wire()
        def off(dist):
            r = w.offset_2d(dist)
            return r if isinstance(r, Wire) else Wire(r)
        a1, a2 = Face(off(t)).area, Face(off(-t)).area
        out_d = t if a1 > a2 else -t                    # the sign that makes the outline bigger
        if side == "outside":
            outer, inner = off(out_d), w
        elif side == "mid":
            outer, inner = off(out_d / 2.0), off(-out_d / 2.0)
        else:
            outer, inner = w, off(-out_d)
        return Face(outer, [inner])

    def region_info(self, sketch):
        """[(area, interior point (u, v))] of the closed regions of a sketch (for the contour list of an extrude)."""
        m = self.models.get(sketch["id"])
        out = []
        if m is None:
            return out
        for outer, holes in self.region_polys(sketch):
            area = abs(_area(outer)) - sum(abs(_area(h)) for h in holes)
            out.append((area, _interior(outer, holes)))
        return out

    def region_polys(self, sketch):
        m = self.models[sketch["id"]]
        return [(self.loop_poly(m, r["outer"]), [self.loop_poly(m, h) for h in r["holes"]]) for r in sk.regions(m)]

    @staticmethod
    def loop_poly(m, loop):
        pts = []
        for item in loop:
            kind, i = item[0], item[1]
            fwd = item[2] if len(item) > 2 else True
            p = sk.polyline(m, (kind, i), 48)
            pts.extend(p if fwd else p[::-1])
        return np.array(pts)

    # ------------------------------------------------------------------ revolve
    def sketch_axis(self, sketch, spec):
        """Axis (3D) from a sketch axis spec: "sx" / "sy" (the sketch axes), ("ln", id) / {"ln": id} (a line of the sketch) or "auto"."""
        plane = self.planes[sketch["id"]]
        o = np.array(tuple(plane.origin))
        xd, yd = np.array(tuple(plane.x_dir)), np.array(tuple(plane.y_dir))
        m = self.models[sketch["id"]]
        if spec in (None, "auto"):
            cl = [i for i in m.lns if ("ln", i) in m.constr]
            spec = {"ln": cl[0]} if cl else "sy"
        if spec == "sx":
            return Axis(Vector(*o), Vector(*xd))
        if spec == "sy":
            return Axis(Vector(*o), Vector(*yd))
        lid = spec["ln"] if isinstance(spec, dict) else spec[1]
        if lid not in m.lns:
            raise ModelError("the axis line it revolves about no longer exists")
        a, b = m.line_pts(lid)
        d = (b[0] - a[0], b[1] - a[1])
        if math.hypot(*d) < 1e-9:
            raise ModelError("the axis line has no length")
        return Axis(Vector(*(o + a[0] * xd + a[1] * yd)), Vector(*(d[0] * xd + d[1] * yd)))

    def revolve_axis(self, f, solid, sk_):
        """The axis a revolve spins about: a line of its sketch, a sketch axis, a reference axis ({"ref": id}) or a straight edge of the part
        ({"edge": ref}); turned round when 'Reverse direction' is on."""
        spec = f.get("axis")
        if isinstance(spec, dict) and "ref" in spec:
            e = self.refgeo.get(spec["ref"])
            if e is None or "d" not in e:
                raise ModelError("the reference axis it revolves about is missing or not built")
            axis = Axis(Vector(*e["p"]), Vector(*e["d"]))
        elif isinstance(spec, dict) and "edge" in spec:
            if solid is None:
                raise ModelError("the edge it revolves about does not exist yet")
            import asm_model as am
            try:
                e = self.edge_entity_of(spec["edge"], solid)
            except am.MateError as ex:
                raise ModelError(str(ex))
            if e["t"] != "line":
                raise ModelError("pick a straight edge as the axis")
            axis = Axis(Vector(*e["p"]), Vector(*e["d"]))
        else:
            axis = self.sketch_axis(sk_, spec)
        if f.get("reverse"):
            axis = Axis(axis.position, -axis.direction)
        return axis

    def run_revolve(self, f, solid, tool_only=False):
        k = f["kind"]
        sk_ = self.feature(f["sketch"])
        if sk_ is None or sk_["id"] not in self.planes:
            raise ModelError("its sketch is missing or suppressed")
        if k == "revolve_cut" and solid is None:
            raise ModelError("nothing to cut yet")
        faces = self.profile(sk_, f.get("pts") or None)
        axis = self.revolve_axis(f, solid, sk_)
        ang = self.num(f.get("angle", "360"))
        if not 0 < ang <= 360:
            raise ModelError("the angle must be between 0 and 360 degrees")
        tool = None
        for prof in faces:
            try:
                t_ = revolve(prof, axis=axis, revolution_arc=ang)
            except Exception as ex:
                raise ModelError(f"cannot revolve this profile ({ex}); it must not cross the axis")
            tool = t_ if tool is None else tool + t_
        pl = self.planes[sk_["id"]]
        tool = nmt.revolve(tool, f["id"], self.profile_regions(sk_, f.get("pts") or None), np.array(tuple(pl.origin)), np.array(tuple(pl.z_dir)),
                           np.array([axis.position.X, axis.position.Y, axis.position.Z]), np.array([axis.direction.X, axis.direction.Y, axis.direction.Z]))
        if tool_only:
            return tool
        if k == "revolve":
            return self.clean(tool if solid is None else self.join_add(f, solid, tool))
        out = self.join_cut(f, solid, tool)
        before = sum(x.volume for x in solid.solids())
        after = sum(x.volume for x in out.solids()) if out.solids() else 0.0
        if abs(before - after) < 1e-9 * max(1.0, before):
            raise ModelError("the cut does not touch the part")
        if after > before * (1 + 1e-9) + 1e-9:
            raise ModelError("the cut would add material - check the sketch and the axis")
        return self.clean(out)

    # ------------------------------------------------------------------ sweep and loft
    def add_or_cut(self, f, solid, tool, cut):
        """Join `tool` to the part (boss) or remove it from the part (cut); the same rules as extrudes and revolves."""
        if not cut:
            return self.clean(tool if solid is None else self.join_add(f, solid, tool))
        out = self.join_common(f, solid, tool) if f.get("flip_side") else self.join_cut(f, solid, tool)
        before = sum(x.volume for x in solid.solids())
        after = sum(x.volume for x in out.solids()) if out.solids() else 0.0
        if abs(before - after) < 1e-9 * max(1.0, before) and not f.get("flip_side"):
            raise ModelError("the cut does not touch the part")
        return self.clean(out)

    @staticmethod
    def path_smooth(path, tol_deg=1.0):
        """True when the tangent of the path is continuous (no sharp corner)."""
        edges = path.edges()
        for a, b in zip(edges, edges[1:]):
            ta, tb = a.tangent_at(1.0), b.tangent_at(0.0)
            va, vb = np.array([ta.X, ta.Y, ta.Z]), np.array([tb.X, tb.Y, tb.Z])
            if float(va @ vb) / (np.linalg.norm(va) * np.linalg.norm(vb)) < math.cos(math.radians(tol_deg)):
                return False
        return True

    @staticmethod
    def twisted_sections(prof, path, twist_deg, n):
        """Copies of the profile along the path, each turned a little more about the path (right-handed about the direction of travel).
        The profile keeps its place relative to the path start; between the sections it is carried along with a rotation-minimising frame."""
        L = path.length
        pts, tans = [], []
        for i in range(n + 1):
            s = L * i / n
            p, t_ = path.position_at(s, position_mode=PositionMode.LENGTH), path.tangent_at(s, position_mode=PositionMode.LENGTH)
            pts.append(np.array([p.X, p.Y, p.Z]))
            v = np.array([t_.X, t_.Y, t_.Z])
            tans.append(v / np.linalg.norm(v))

        def rot(axis, ang):
            a = axis / max(np.linalg.norm(axis), 1e-30)
            K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
            return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * (K @ K)

        def between(u, v):
            c = np.cross(u, v)
            s = np.linalg.norm(c)
            d = float(u @ v)
            if s < 1e-12:
                return np.eye(3) if d > 0 else rot(np.cross(u, [1, 0, 0]) if abs(u[0]) < 0.9 else np.cross(u, [0, 1, 0]), math.pi)
            return rot(c, math.atan2(s, d))
        out, R = [], np.eye(3)
        for i in range(n + 1):
            if i:
                R = between(tans[i - 1], tans[i]) @ R
            Rt = rot(tans[i], math.radians(twist_deg) * i / n) @ R
            M = np.eye(4)
            M[:3, :3] = Rt
            M[:3, 3] = pts[i] - Rt @ pts[0]
            t_ = gp_Trsf()
            t_.SetValues(*M[:3].flatten().tolist())
            out.append(prof.moved(Location(t_)))
        return out

    def run_imported(self, f, solid):
        """A body brought in from a STEP file: the shape is kept inside the feature (compressed BREP text), so the part does not depend on the file.  A mesh body (an STL) keeps its
        triangles instead (`mesh`, much smaller) and the solid is made from them when the part is built."""
        import exchange
        memo = self.__dict__.setdefault("_imported_memo", {})
        text = f.get("brep") or ""
        mesh = f.get("mesh") or ""                              # a mesh body (an STL): the triangles are kept, the solid with a flat face for each is made from them
        if not text and not mesh:
            raise ModelError("this imported body holds no shape")
        key = hash(text or mesh)
        tool = memo.get(key)
        if tool is None:
            try:
                tool = exchange.unpack(text) if text else exchange.mesh_solid(mesh)
            except Exception as ex:
                raise ModelError(f"the stored shape could not be read: {ex}")
            if not tool.is_valid:                               # a saved shape can come back with an edge that no longer fits its face: repair it before refusing it
                fixed = exchange.healed(tool)
                if fixed is None or not fixed.is_valid:
                    raise ModelError("the imported shape is not a valid solid")
                tool = fixed
            memo[key] = tool
        if nmg.names_of(tool) is None:
            nmt.by_order(tool, f["id"])
        if solid is None:
            return tool
        out = solid + tool
        nmg.after_op(out, [solid, tool], f["id"])
        return self.clean(out)

    def run_flatten(self, f, solid):
        """Flat Pattern: lay the sheet-metal part flat, the face f["face"] staying in place (flatten.py).  What the panel shows (thickness, bends, size, bend lines,
        the faces that stopped it) is left in ext_out[f["id"]]."""
        import flatten
        out = self.ext_out[f["id"]] = {}
        if solid is None:
            raise ModelError("there is nothing to flatten yet: make the sheet-metal part first")
        if not f.get("face"):
            raise ModelError(FLAT_WAITING)
        face = self.resolve_face(f["face"], solid)
        try:
            k = float(self.num(f.get("kfactor", "0.44")))
            res = flatten.unfold(solid, face, k)
        except flatten.FlattenError as ex:
            out["marks"] = [self.face_ref(m, solid) for m in ex.marks]
            raise ModelError(str(ex))
        out.update(thickness=res.thickness, k=res.k, size=res.size, area=res.area, bends=[{"angle": b.angle, "r_in": b.r_in, "length": b.length, "width": b.width, "line": b.line} for b in res.bends])
        return self.clean(res.solid)

    # ------------------------------------------------------------------ Weld (weld.py): a bead along an edge, with its ripple
    def weld_spec(self, f):
        n = self.num
        spec = {"profile": f.get("profile", "Concave fillet"), "a": n(f.get("a", "4")), "b": n(f.get("b", "4")), "wave": f.get("wave", "Sine"), "pitch": n(f.get("pitch", "2")),
                "depth": n(f.get("depth", "0.5")), "sharp": n(f.get("sharp", "0")), "skew": n(f.get("skew", "0")), "bow": n(f.get("bow", "0.6")),
                "taper0": bool(f.get("taper0", True)), "taper1": bool(f.get("taper1", True)), "taper_len": n(f.get("taper_len", "3"))}
        return spec

    def weld_splits(self, f, body):
        """{"points": [xyz], "planes": [(origin, normal)], "equal": n} of a weld's splits, as they are in `body`."""
        out = {"points": [], "planes": [], "equal": 0}
        mode = f.get("split_mode", "point")
        if mode == "equal":
            out["equal"] = int(round(self.num(f.get("equal", "2"))))
            if out["equal"] < 2:
                raise ModelError("split the weld into at least 2 equal parts")
            return out
        for it in f.get("splits") or []:
            if it.get("k") == "plane":
                pl = self.resolve_plane(it["spec"], body)
                out["planes"].append((np.array(tuple(pl.origin)), np.array(tuple(pl.z_dir))))
            elif it.get("k") == "refpoint":
                e = self.refgeo.get(it["ref"])
                if e is None:
                    raise ModelError("the point it splits at is not built")
                out["points"].append(np.array(e["p"], float))
            else:
                v = Document._resolved(it["r"], body, "vertex")
                c = v.center()
                out["points"].append(np.array([c.X, c.Y, c.Z]))
        return out

    def weld_direction(self, f, body):
        """The direction the beads travel towards (the Reference of the panel: an edge, an axis or a plane's normal), or None = the direction of the edge."""
        rd = f.get("refdir")
        if not rd:
            return None
        if rd.get("k") == "edge":
            return self.edge_vec(rd["r"], body)
        if rd.get("k") == "axis":
            e = self.refgeo.get(rd["ref"])
            if e is None:
                raise ModelError("the axis it follows is not built")
            return np.array(e["d"], float)
        pl = self.resolve_plane(rd["spec"], body)
        return np.array(tuple(pl.z_dir), float)

    def run_weld(self, f, solid, tool_only=False):
        """Weld: a bead (or, past 180 degrees, a round) along the picked edges (weld.py).  What the panel shows (the runs, the angle between the faces) is left in ext_out[f["id"]].
        tool_only: (the solids of the bead, "add" | "cut") for a pattern or a mirror."""
        import weld
        out = self.ext_out[f["id"]] = {}
        if solid is None:
            raise ModelError("there is nothing to weld yet")
        if not f.get("edges"):
            raise ModelError(WELD_WAITING)
        spec = self.weld_spec(f)
        tools, mode, runs, phi, segs, length, arrows = [], None, 0, None, 0, 0.0, []
        for b in solid.solids():
            nmg.carry(solid, b)
            es = []
            for ref in f["edges"]:
                try:
                    es.append(self.resolve_edge(ref, b))
                except ModelError:
                    pass
            if not es:
                continue
            f1 = self.resolve_face(f["face1"], b) if f.get("face1") else None
            f2 = self.resolve_face(f["face2"], b) if f.get("face2") else None
            try:
                ts, md, info = weld.make(b, es, spec, bool(f.get("auto", True)), f1, f2, self.weld_splits(f, b), self.weld_direction(f, b), bool(f.get("reverse")))
            except weld.WeldError as ex:
                raise ModelError(str(ex))
            if mode not in (None, md):
                raise ModelError("a bead and a round cannot be one weld: pick them separately")
            mode = md
            tools += ts
            runs += len(info["runs"]) or len(ts)
            segs += info["segments"]
            length += info["length"]
            arrows += info["arrows"]
            phi = info["phi"] if phi is None else (min(phi[0], info["phi"][0]), max(phi[1], info["phi"][1]))
        if not tools:
            raise ModelError("an edge it refers to no longer exists")
        out.update(runs=runs, phi=phi, kind="bead" if mode == "add" else "round", segments=segs, length=length, arrows=arrows)
        if tool_only:
            return tools, mode
        res = solid
        for t in tools:
            res = self.join_add(f, res, t) if mode == "add" else self.join_cut(f, res, t)
        bad = weld.check_join(solid, res, tools, mode)
        if bad:
            raise ModelError(bad)
        return self.clean(res)

    def run_partgen(self, f, solid):
        """A part made by the Part Generator add-on: the add-on builds it; without the add-on the feature keeps its data and reports it."""
        import ext
        spec = ext.feature("partgen")
        if spec is None:
            raise ModelError("this part was made with the Part Generator: it " + ext.need_text("partgen"))
        return spec["build"](self, f, solid)

    def run_sweep(self, f, solid, tool_only=False):
        cut = f["kind"] == "sweep_cut"
        sk_, ps = self.feature(f.get("sketch")), self.feature(f.get("path"))
        if sk_ is None or sk_["id"] not in self.planes:
            raise ModelError("its profile sketch is missing or suppressed")
        if ps is None or ps["id"] not in self.planes:
            raise ModelError("pick the sketch that holds the path")
        if ps["id"] == sk_["id"]:
            raise ModelError("the profile and the path must be in two different sketches")
        if cut and solid is None:
            raise ModelError("nothing to cut yet")
        faces = self.profile(sk_, f.get("pts") or None)
        path = self.path_wire(ps, bool(f.get("reverse")))
        twist = self.num(f.get("twist", "0")) if f.get("twist_on") else 0.0
        trans = Transition.RIGHT   # corners are always mitred (use a fillet to round them); an old "round" setting is ignored
        if twist and not self.path_smooth(path):
            raise ModelError("a twisted sweep needs a smooth path (no sharp corners); round the corners of the path sketch")
        tool = None
        for prof in faces:
            try:
                if twist:
                    n = int(min(60, max(8, math.ceil(abs(twist) / 10.0), math.ceil(path.length / max(prof.bounding_box().diagonal, 1e-6) * 2))))
                    t_ = sweep(self.twisted_sections(prof, path, twist, n), path, multisection=True, transition=trans)
                else:
                    t_ = sweep(prof, path, transition=trans, is_frenet=f.get("orient") == "frenet")
            except ModelError:
                raise
            except Exception as ex:
                raise ModelError(f"cannot sweep this profile along this path ({ex or type(ex).__name__})")
            if not t_.solids() or t_.volume < 1e-9:
                raise ModelError("the sweep has no volume - check that the profile is not flat against the path direction")
            tool = t_ if tool is None else tool + t_
        pl = self.planes[sk_["id"]]
        tool = nmt.strip(tool, f["id"], self.profile_regions(sk_, f.get("pts") or None), np.array(tuple(pl.origin)), np.array(tuple(pl.z_dir)),
                         [float(p.area) for p in faces])
        if tool_only:
            return tool
        return self.add_or_cut(f, solid, tool, cut)

    def loft_loops(self, f):
        """[(sketch, loop, polygon)] of the sections of a loft: each sketch must hold exactly one closed region without holes."""
        ids = f.get("sections") or []
        if len(ids) < 2:
            raise ModelError("pick at least two section sketches")
        out = []
        for sid in ids:
            s_ = self.feature(sid)
            if s_ is None or s_["id"] not in self.planes or s_["id"] not in self.models:
                raise ModelError("a section sketch is missing or suppressed")
            regs = sk.regions(self.models[sid])
            if not regs:
                raise ModelError(f"{s_['name']} has no closed profile")
            if len(regs) > 1:
                raise ModelError(f"{s_['name']} has {len(regs)} closed regions - a loft section is one closed profile (make the other lines construction geometry)")
            if regs[0]["holes"]:
                raise ModelError(f"{s_['name']} has a hole inside the profile - a loft section is one closed outline")
            out.append((s_, regs[0]["outer"], self.loop_poly(self.models[sid], regs[0]["outer"])))
        return out

    def run_loft(self, f, solid, tool_only=False):
        cut = f["kind"] == "loft_cut"
        if cut and solid is None:
            raise ModelError("nothing to cut yet")
        secs = self.loft_loops(f)
        cents, normals, areas = [], [], []
        for s_, loop, poly in secs:
            plane = self.planes[s_["id"]]
            o, xd, yd = self.sketch_frame(plane)
            c = poly.mean(axis=0)
            cents.append(o + c[0] * xd + c[1] * yd)
            normals.append(np.array(tuple(plane.z_dir)))
            areas.append(_area(poly))
        n = len(secs)
        for i in range(n):
            if np.linalg.norm(cents[min(i + 1, n - 1)] - cents[max(i - 1, 0)]) < 1e-9 and n == 2:
                raise ModelError("the section sketches are at the same place")
        # every outline must turn the same way as seen along the loft: reverse the ones that do not
        hand = []
        for i, (s_, loop, poly) in enumerate(secs):
            d = cents[min(i + 1, n - 1)] - cents[max(i - 1, 0)]
            q = float(np.sign(np.dot(normals[i], d) * np.sign(areas[i] if areas[i] else 1.0)))
            if q == 0:
                raise ModelError(f"{s_['name']} lies along the direction of the loft - its sketch plane must cross the loft, not contain it")
            hand.append(q)
        loops = []
        for (s_, loop, poly), q in zip(secs, hand):
            rev = q != hand[0]
            loops.append((s_, loop, rev))
        # start each outline at the corner nearest to the start of the one before it, so the loft does not twist
        wires, start = [], None
        for s_, loop, rev in loops:
            m, plane = self.models[s_["id"]], self.planes[s_["id"]]
            o, xd, yd = self.sketch_frame(plane)
            if len(loop) > 1:
                pieces = [(k_, i_, not fw) for k_, i_, fw in reversed(loop)] if rev else list(loop)
                pts3 = []
                for kind, i, fwd in pieces:
                    e = self.piece_edge(m, plane, kind, i, fwd)
                    p = e.start_point()
                    pts3.append(np.array([p.X, p.Y, p.Z]))
                if start is not None:
                    k0 = int(np.argmin([np.linalg.norm(p - start) for p in pts3]))
                    pieces = pieces[k0:] + pieces[:k0]
                    pts3 = pts3[k0:] + pts3[:k0]
                wire = Wire([self.piece_edge(m, plane, kind, i, fwd) for kind, i, fwd in pieces])
                start = pts3[0]
            else:
                wire = self.loop_wire(m, plane, loop, rev)
                p = wire.start_point()
                start = np.array([p.X, p.Y, p.Z]) if start is None else start
            wires.append(wire)
        try:
            tool = loft([Face(w) for w in wires], ruled=bool(f.get("ruled")))
        except Exception as ex:
            raise ModelError(f"cannot loft these sections ({ex or type(ex).__name__})")
        if not tool.solids() or tool.volume < 1e-9:
            raise ModelError("the loft has no volume")
        p0, pn = self.planes[secs[0][0]["id"]], self.planes[secs[-1][0]["id"]]
        tool = nmt.strip(tool, f["id"], self.profile_regions(secs[0][0], None), np.array(tuple(p0.origin)), np.array(tuple(p0.z_dir)), [],
                         last=(np.array(tuple(pn.origin)), np.array(tuple(pn.z_dir))))
        if tool_only:
            return tool
        return self.add_or_cut(f, solid, tool, cut)

    def feature_sketches(self, f):
        """The ids of every sketch a feature uses (profile, path, loft sections)."""
        ids = [f["sketch"]] if f.get("sketch") else []
        if f.get("path"):
            ids.append(f["path"])
        ids += list(f.get("sections") or [])
        return ids

    # ------------------------------------------------------------------ patterns and mirror of features
    def feature_tool(self, g, solid_before):
        """(tool shape, 'add' | 'cut') of an extrude / cut / revolve feature, for patterning it."""
        k = g["kind"]
        if k == "extrude":
            return self.run_extrude(g, solid_before, tool_only=True), "add"
        if k == "cut":
            return self.run_extrude(g, solid_before, tool_only=True), "cut"
        if k == "revolve":
            return self.run_revolve(g, solid_before, tool_only=True), "add"
        if k == "revolve_cut":
            return self.run_revolve(g, solid_before, tool_only=True), "cut"
        if k == "sweep":
            return self.run_sweep(g, solid_before, tool_only=True), "add"
        if k == "sweep_cut":
            return self.run_sweep(g, solid_before, tool_only=True), "cut"
        if k == "loft":
            return self.run_loft(g, solid_before, tool_only=True), "add"
        if k == "loft_cut":
            return self.run_loft(g, solid_before, tool_only=True), "cut"
        if k == "weld":
            return self.run_weld(g, solid_before, tool_only=True)
        raise ModelError(f"{g['name']} cannot be patterned (only extrudes, cuts, revolves, sweeps, lofts and welds)")

    def source_tools(self, f, solid):
        """[(tool, mode)] of the features listed in f['features'] (each rebuilt from the part before it)."""
        out = []
        for gid in f.get("features", []):
            g = self.feature(gid)
            if g is None:
                raise ModelError("a feature it repeats no longer exists")
            i = self.features.index(g)
            if self.features.index(f) <= i:
                raise ModelError("it can only repeat features that come before it")
            before = self.after.get(self.features[i - 1]["id"]) if i > 0 else None
            if self.status.get(g["id"]) != "ok":
                raise ModelError(f"{g['name']} is not built")
            out.append(self.feature_tool(g, before))
        if not out:
            raise ModelError("pick the features to repeat (or the whole body)")
        return out

    @staticmethod
    def global_dir(spec):
        return {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}[spec]

    def edge_entity_of(self, ref, solid):
        """The geometry of the edge a reference points at, with its direction the way it pointed when the reference was made (the kernel may turn an edge round in a rebuild)."""
        import asm_model as am
        e = am.edge_entity(self.resolve_edge(ref, solid))
        if "d" in e:
            e["d"] = e["d"] * nmg.turn_to(e["d"], ref)
        return e

    def edge_vec(self, ref, solid):
        e = self.resolve_edge(ref, solid)
        t = e.tangent_at(0.5)
        v = np.array([t.X, t.Y, t.Z])
        return v * nmg.turn_to(v, ref)

    def pattern_moves(self, f, solid):
        """[function(shape) -> moved copy] for every copy of a pattern (not the original)."""
        moves = []
        if f.get("ptype") == "linear":
            n1 = int(round(self.num(f.get("count", "3"))))
            s1 = self.num(f.get("spacing", "10"))
            if n1 < 1:
                raise ModelError("the number of copies must be at least 1")
            if f.get("dir1") == "edge":
                if not f.get("edge1"):
                    raise ModelError("pick the edge that gives the direction")
                d1 = self.edge_vec(f["edge1"], solid)
            else:
                d1 = np.array(self.global_dir(f.get("dir1", "X")), float)
            d1 = d1 / np.linalg.norm(d1) * (-1.0 if f.get("reverse") else 1.0)
            two = bool(f.get("dir2_on"))
            n2 = int(round(self.num(f.get("count2", "2")))) if two else 1
            s2 = self.num(f.get("spacing2", "10")) if two else 0.0
            d2 = np.array(self.global_dir(f.get("dir2", "Y")), float)
            for i in range(n1):
                for j in range(n2):
                    if i == 0 and j == 0:
                        continue
                    v = d1 * s1 * i + d2 * s2 * j
                    mv = lambda sh, v=v: sh.moved(Location(tuple(v)))
                    mv.tag = f"{i}_{j}" if two else f"{i}"
                    moves.append(mv)
            return moves
        n = int(round(self.num(f.get("count", "4"))))
        total = self.num(f.get("angle", "360"))
        if n < 2:
            raise ModelError("the number of copies must be at least 2")
        if f.get("axis") == "edge":
            if not f.get("edge1"):
                raise ModelError("pick the edge that gives the axis")
            e = self.resolve_edge(f["edge1"], solid)
            if e.geom_type.name == "CIRCLE":
                c = e.arc_center
                nrm = e.normal()
                sg = nmg.turn_to([nrm.X, nrm.Y, nrm.Z], f["edge1"])
                axis = Axis(Vector(c.X, c.Y, c.Z), Vector(nrm.X * sg, nrm.Y * sg, nrm.Z * sg))
            else:
                p, t = e.position_at(0.5), e.tangent_at(0.5)
                sg = nmg.turn_to([t.X, t.Y, t.Z], f["edge1"])
                axis = Axis(Vector(p.X, p.Y, p.Z), Vector(t.X * sg, t.Y * sg, t.Z * sg))
        else:
            axis = Axis(Vector(0, 0, 0), Vector(*self.global_dir(f.get("axis", "Z"))))
        step = total / n if abs(total - 360.0) < 1e-9 else total / (n - 1)
        if f.get("reverse"):
            step = -step
        for i in range(1, n):
            mv = lambda sh, a=step * i: sh.rotate(axis, a)
            mv.tag = f"{i}"
            moves.append(mv)
        return moves

    def apply_copies(self, f, solid, moves):
        """Add / cut the moved copies of the chosen features (or of the whole body)."""
        if solid is None:
            raise ModelError("nothing to repeat yet")
        fid = f["id"]
        tag = lambda mv, i: getattr(mv, "tag", None) or str(i)            # which copy: by its place in the pattern (copy2, copy1_3), not by a running number
        pre = lambda mv, i: f"{fid}/mirror" if tag(mv, i) == "mirror" else f"{fid}/copy{tag(mv, i)}"
        if f.get("source") == "body":
            out = solid
            for i, mv in enumerate(moves, 1):
                cp = nmg.moved(solid, mv(solid), pre(mv, i))
                r = out + cp
                nmg.after_op(r, [out, cp], fid)
                out = r
            return self.clean(out)
        out = solid
        for tool, mode in self.source_tools(f, solid):
            parts = list(tool) if isinstance(tool, (list, tuple)) else [tool]            # (a weld is several runs)
            for i, mv in enumerate(moves, 1):
                for j, part in enumerate(parts):
                    t = nmg.moved(part, mv(part), pre(mv, i))
                    r = out + t if mode == "add" else out - t
                    if not r.solids() or not r.is_valid:
                        raise ModelError("a copy does not fit the part it lands on")
                    nmg.after_op(r, [out, t], fid)
                    out = r
        return self.clean(out)

    def run_pattern(self, f, solid):
        return self.apply_copies(f, solid, self.pattern_moves(f, solid))

    def mirror_plane(self, f, solid):
        spec = f.get("plane") or {"base": "Front"}
        if "ref" in spec:
            return self.ref_plane(spec["ref"])
        if "base" in spec:
            return BASE_PLANES[spec["base"]]
        if solid is None:
            raise ModelError("the face it mirrors about does not exist yet")
        return Plane(self.resolve_face(spec["face"], solid))

    def run_mirror(self, f, solid):
        pl = self.mirror_plane(f, solid)
        mv = lambda sh: sh.mirror(pl)
        mv.tag = "mirror"
        return self.apply_copies(f, solid, [mv])

    # ------------------------------------------------------------------ sketches -> faces
    def profile(self, sketch, pts=None):
        """The closed regions of a sketch as faces in 3D (a list); regions inside regions become holes.  `pts` [(u, v)]: only the regions
        that contain one of these points."""
        m = self.models.get(sketch["id"])
        if m is None:
            raise ModelError("the sketch is not built")
        plane = self.planes[sketch["id"]]
        o = np.array(tuple(plane.origin))
        xd, yd = np.array(tuple(plane.x_dir)), np.array(tuple(plane.y_dir))
        wire = lambda loop: self.loop_wire(m, plane, loop)
        faces = []
        polys = self.region_polys(sketch) if pts else None
        for n, reg in enumerate(sk.regions(m)):
            if pts and not any(_inside(p, polys[n][0], polys[n][1]) for p in pts):
                continue
            try:
                outer = wire(reg["outer"])
                inner = [wire(h) for h in reg["holes"]]
                faces.extend(self.region_faces(outer, inner))
            except Exception as ex:
                raise ModelError(f"{sketch['name']}: cannot make a face ({ex})")
        if not faces:
            raise ModelError(f"{sketch['name']} has no closed profile")
        return faces

    @staticmethod
    def region_faces(outer, inner):
        """The face of a region: its outline with its holes.  Letters set on a curve touch the outline they follow (text inside a circle stands on it), and a hole that
        touches the outline cannot be a hole of one face: then the letters are cut out of the face instead, and what is left are the faces of the region."""
        if not inner:
            return [Face(outer)]
        try:
            f = Face(outer, inner)
            if f.is_valid:
                return [f]
        except Exception:
            pass
        g = Face(outer)
        for w in inner:
            g = g - Face(w)
        faces = list(g.faces())
        if not faces:
            raise ModelError("the holes leave nothing of the region")
        return faces

    # ------------------------------------------------------------------ wires of sketch loops and chains (profiles, sweep paths, loft sections)
    @staticmethod
    def sketch_frame(plane):
        o = np.array(tuple(plane.origin))
        return o, np.array(tuple(plane.x_dir)), np.array(tuple(plane.y_dir))

    @staticmethod
    def piece_edge(m, plane, kind, i, fwd=True):
        """One line or arc of a sketch as a 3D edge (reversed when fwd is False)."""
        o, xd, yd = Document.sketch_frame(plane)
        w3 = lambda p: Vector(*(o + p[0] * xd + p[1] * yd))
        P = m.pts
        if kind == "ln":
            a, b = m.lns[i]
            a, b = (a, b) if fwd else (b, a)
            return Edge.make_line(w3(P[a]), w3(P[b]))
        if kind == "sp":
            pts = [m.pts[p] for p in m.sps[i]["pts"]]
            if not fwd:
                pts = pts[::-1]
            dense = sk.sc.spline_curve(pts, 8)                  # the same curve the sketch draws, through enough points for one smooth edge
            return Edge.make_spline([w3(q) for q in dense])
        c, r, t0, sw = sk.arc_span(m, i)
        ar = m.ars[i]
        mid = (c[0] + r * math.cos(t0 + sw / 2), c[1] + r * math.sin(t0 + sw / 2))
        s, e = P[ar["s"]], P[ar["e"]]
        s, e = (s, e) if fwd else (e, s)
        return Edge.make_three_point_arc(w3(s), w3(mid), w3(e))

    @staticmethod
    def loop_wire(m, plane, loop, reverse=False):
        """The wire of a closed loop of a sketch (a list of pieces, or one circle); reverse = the other way round."""
        o, xd, yd = Document.sketch_frame(plane)
        if len(loop) == 1 and loop[0][0] == "ci":
            c = m.pts[m.cis[loop[0][1]]["c"]]
            r = m.cis[loop[0][1]]["r"]
            pl = Plane(origin=Vector(*(o + c[0] * xd + c[1] * yd)), x_dir=plane.x_dir, z_dir=(-plane.z_dir if reverse else plane.z_dir))
            return Wire([Edge.make_circle(r, plane=pl)])
        if len(loop) == 1 and loop[0][0] == "tx":                                  # the outline of a letter: straight edges between its corners
            q = m.tl[loop[0][1]]
            q = q[::-1] if reverse else q
            p3 = [Vector(*(o + p[0] * xd + p[1] * yd)) for p in q]
            return Wire([Edge.make_line(p3[k], p3[(k + 1) % len(p3)]) for k in range(len(p3))])
        pieces = [(k_, i_, not fw) for k_, i_, fw in reversed(loop)] if reverse else loop
        return Wire([Document.piece_edge(m, plane, kind, i, fwd) for kind, i, fwd in pieces])

    @staticmethod
    def sketch_unions(m):
        """Union-find over the points of a sketch, joining points that a 'coincident' relation ties together."""
        parent = {p: p for p in m.pts}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        for c in m.cons:
            if c["type"] == "coincident" and all(k == "pt" for k, _ in c["refs"]):
                a, b = find(c["refs"][0][1]), find(c["refs"][1][1])
                if a != b:
                    parent[a] = b
        return find

    def path_wire(self, sketch, reverse=False):
        """The sweep path of a sketch: its lines and arcs (construction geometry left out) as ONE connected chain, open or closed;
        or a single circle.  reverse = start at the other end."""
        m = self.models.get(sketch["id"])
        if m is None or sketch["id"] not in self.planes:
            raise ModelError("the path sketch is not built")
        plane = self.planes[sketch["id"]]
        find = self.sketch_unions(m)
        segs = [(("ln", i), find(a), find(b)) for i, (a, b) in m.lns.items() if ("ln", i) not in m.constr]
        segs += [(("ar", i), find(a["s"]), find(a["e"])) for i, a in m.ars.items() if ("ar", i) not in m.constr]
        segs += [(("sp", i), find(a["pts"][0]), find(a["pts"][-1])) for i, a in m.sps.items() if ("sp", i) not in m.constr]
        circles = [i for i in m.cis if ("ci", i) not in m.constr]
        if not segs and len(circles) == 1:
            return self.loop_wire(m, plane, [("ci", circles[0])], reverse)
        if circles:
            raise ModelError(f"{sketch['name']}: a path is one chain of lines and arcs, or a single circle (make the others construction geometry)")
        if not segs:
            raise ModelError(f"{sketch['name']} has no path (draw lines or arcs)")
        adj = {}
        for s in segs:
            adj.setdefault(s[1], []).append(s)
            adj.setdefault(s[2], []).append(s)
        if any(len(v) > 2 for v in adj.values()):
            raise ModelError(f"{sketch['name']}: the path branches - a sweep path is one chain with no forks")
        ends = [n for n, v in adj.items() if len(v) == 1]
        if len(ends) not in (0, 2):
            raise ModelError(f"{sketch['name']}: the path is not one connected chain")
        node = ends[0] if ends else segs[0][1]
        chain, cur, used = [], None, set()
        while True:
            nxt = [s for s in adj.get(node, []) if s[0] not in used]
            if not nxt:
                break
            cur = nxt[0]
            fwd = cur[1] == node
            chain.append((cur[0][0], cur[0][1], fwd))
            used.add(cur[0])
            node = cur[2] if fwd else cur[1]
        if len(chain) != len(segs):
            raise ModelError(f"{sketch['name']}: the path is not one connected chain")
        if reverse:
            chain = [(k_, i_, not fw) for k_, i_, fw in reversed(chain)]
        return Wire([self.piece_edge(m, plane, k_, i_, fw) for k_, i_, fw in chain])

    # ------------------------------------------------------------------ reference planes and axes
    def spec_entity(self, spec, solid):
        """The geometry (refgeo entity) that a reference of a plane / axis feature points at."""
        import asm_model as am
        k = spec["k"]
        if k == "base":
            pl = BASE_PLANES[spec["n"]]
            return {"t": "plane", "p": np.zeros(3), "n": np.array(tuple(pl.z_dir)), "x": np.array(tuple(pl.x_dir))}
        if k == "origin":
            return {"t": "point", "p": np.zeros(3)}
        if k == "ref":
            e = self.refgeo.get(spec["id"])
            if e is None:
                raise ModelError("it refers to a plane / axis that is not built (yet)")
            return e
        if solid is None:
            raise ModelError("the geometry it refers to does not exist yet")
        r = spec["r"]
        try:
            if k == "face":
                if r.get("g", "PLANE") == "PLANE":
                    f = self.resolve_face(r, solid)
                    pl = Plane(f)
                    return {"t": "plane", "p": np.array(tuple(pl.origin)), "n": np.array(tuple(pl.z_dir)), "x": np.array(tuple(pl.x_dir))}
                best = Document._resolved(r, solid, "face")
                return am.face_entity(best)
            if k == "edge":
                return self.edge_entity_of(r, solid)
            if k == "vertex":
                v = Document._resolved(r, solid, "vertex")
                c = v.center()
                best = np.array([c.X, c.Y, c.Z])
                return {"t": "point", "p": best}
        except am.MateError as ex:
            raise ModelError(str(ex))
        raise ModelError(f"unknown reference {k}")

    def run_refgeo(self, f, solid):
        ents = [self.spec_entity(s, solid) for s in f.get("refs", [])]
        try:
            if f["kind"] == "refplane":
                e = refgeo.compute_plane(f.get("ptype"), ents, self.num(f.get("d", "10")), self.num(f.get("ang", "45")), bool(f.get("flip")))
            elif f["kind"] == "refpoint":
                e = refgeo.compute_point(f.get("ptype"), ents)
            else:
                e = refgeo.compute_axis(f.get("ptype"), ents)
        except refgeo.RefError as ex:
            raise ModelError(str(ex))
        self.refgeo[f["id"]] = e
        return solid

    def ref_plane(self, fid):
        e = self.refgeo.get(fid)
        if e is None:
            raise ModelError("the plane it refers to is not built")
        return Plane(origin=Vector(*e["p"]), x_dir=Vector(*e["x"]), z_dir=Vector(*e["n"]))

    def resolve_plane(self, spec, solid):
        if "ref" in spec:
            return self.ref_plane(spec["ref"])
        if "base" in spec:
            p = BASE_PLANES[spec["base"]]
            off = self.num(spec.get("offset", 0))
            return p.offset(off) if off else p
        if solid is None:
            raise ModelError("the face it was drawn on does not exist yet")
        face = self.resolve_face(spec["face"], solid)
        return Plane(face)

    # ------------------------------------------------------------------ references that survive a rebuild (the names of naming.py; the old position fields stay as the second tier)
    @staticmethod
    def _ref_solid(doc, solid):
        return solid if solid is not None else (doc.solid if doc is not None else None)

    @_Both
    def face_ref(self, face, solid=None):
        """A reference to a face of `solid` (this document's part when not given): its names, its direction and the old position fields."""
        solid = Document._ref_solid(self, solid)
        if solid is not None and nmg.has_names(solid):
            return nmg.face_ref(solid, face)
        c, n = face.center(), face.normal_at()
        return {"c": [c.X, c.Y, c.Z], "n": [n.X, n.Y, n.Z]}

    @_Both
    def edge_ref(self, edge, solid=None):
        solid = Document._ref_solid(self, solid)
        if solid is not None and nmg.has_names(solid):
            return nmg.edge_ref(solid, edge)
        m, t = edge.position_at(0.5), edge.tangent_at(0.5)
        return {"m": [m.X, m.Y, m.Z], "d": [t.X, t.Y, t.Z]}

    @_Both
    def vertex_ref(self, q, solid=None):
        """A reference to the point `q` (the vertex of `solid` nearest to it): its names and its position."""
        solid = Document._ref_solid(self, solid)
        q = [float(v) for v in q]
        if solid is not None and nmg.has_names(solid):
            near = min(solid.vertices(), key=lambda v: (v.center().X - q[0]) ** 2 + (v.center().Y - q[1]) ** 2 + (v.center().Z - q[2]) ** 2, default=None)
            if near is not None and (near.center().X - q[0]) ** 2 + (near.center().Y - q[1]) ** 2 + (near.center().Z - q[2]) ** 2 < 0.25:
                return nmg.vertex_ref(solid, near)
        return {"p": q}

    @staticmethod
    def _resolved(ref, solid, kind):
        if solid is None:
            raise ModelError(f"the {kind} it refers to has no part to be in")
        eff = ref
        if kind == "face" and not ref.get("g") and "name" not in ref:
            eff = dict(ref, g="PLANE")                          # the old references were to flat faces only
        el = nmg.resolve(eff, solid, kind).require(ModelError)
        if nmg.has_names(solid):
            try:
                nmg.reanchor(ref, solid, el)                    # names it has gained, and where it is now (the next rebuild starts from here)
            except Exception:                                   # noqa: BLE001
                pass
        return el

    @_Both
    def resolve_face(self, ref, solid):
        return Document._resolved(ref, solid, "face")

    @_Both
    def resolve_edge(self, ref, solid):
        return Document._resolved(ref, solid, "edge")

    # ------------------------------------------------------------------ geometry for the viewer
    def mesh(self, solid=None, tol=None):
        """[(face index, vertices Nx3, triangles Mx3)] of a solid; tol (mm) defaults to File > Settings > Surface accuracy."""
        tol = settings.get("surf_gap") if tol is None else tol
        out = []
        solid = solid or self.solid
        if solid is None:
            return out
        for i, f in enumerate(solid.faces()):
            v, t = f.tessellate(tol, settings.surface_angle(tol))
            if v and t:
                out.append((i, np.array([[p.X, p.Y, p.Z] for p in v]), np.array(t, dtype=np.int64)))
        return out

    def edge_lines(self, solid=None, gap=None):
        """One polyline per edge; a curve is cut into straight pieces so that none lies further than `gap` mm (File > Settings >
        Curve accuracy) from the true curve."""
        solid = solid or self.solid
        out = []
        if solid is None:
            return out
        for e in solid.edges():
            out.append(np.array(settings.edge_points(e, gap)))
        return out

    def sketch_lines(self, sketch, n=48):
        """Outline of a sketch in 3D (for drawing it in the view): a list of (N, 3) arrays."""
        m = self.models.get(sketch["id"])
        if m is None or sketch["id"] not in self.planes:
            return []
        plane = self.planes[sketch["id"]]
        o = np.array(tuple(plane.origin))
        xd, yd = np.array(tuple(plane.x_dir)), np.array(tuple(plane.y_dir))
        out = []
        for key in sk.all_keys(m):
            if key in m.constr:
                continue
            p = sk.polyline(m, key, n)
            out.append(o + p[:, :1] * xd + p[:, 1:2] * yd)
        for lid in sorted(m.tl):                                  # the letters of the texts
            p = sk.polyline(m, ("tx", lid))
            out.append(o + p[:, :1] * xd + p[:, 1:2] * yd)
        return out

    # ------------------------------------------------------------------ files
    def to_json(self, compact=False):
        """The part file's text.  compact=True (the recovery copy) leaves out the indentation: the same data, about six times faster to make."""
        d = {"version": 1, "params": self.params, "kinds": self.param_kinds, "features": self.features, "rollback": self.rollback,
             "counter": self.counter, "material": self.material, "sims": self.sims, "renders": self.renders,
             "display": self.display, "cfg": self.cfg_snapshot(), "scale_set": self.scale_set}
        return json.dumps(d, separators=(",", ":")) if compact else json.dumps(d, indent=1)

    @classmethod
    def from_json(cls, text):
        import legacy
        d = legacy.flatten(json.loads(text))
        doc = cls()
        doc.params, doc.features, doc.rollback, doc.counter = d["params"], d["features"], d.get("rollback"), d.get("counter", {})
        doc.param_kinds = d.get("kinds") or {}
        doc.material = d.get("material") or doc.material
        doc.sims = d.get("sims") or []
        doc.renders = d.get("renders") or []
        doc.display = d.get("display") or doc.display
        doc.cfg = d.get("cfg") or doc.cfg
        doc.scale_set = bool(d.get("scale_set"))
        return doc

    def copy(self):
        return Document.from_json(self.to_json())

    # ------------------------------------------------------------------ configurations
    # A configuration is a named set of values for the columns of the configuration table:
    #   "g:<global>"            the equation of a global variable
    #   "d:<sketch id>:<con>"   one sketch dimension (a number or an equation)
    #   "s:<feature id>"        True = that feature is suppressed
    # The document always holds the values of the ACTIVE configuration; the table keeps one row of values per configuration.
    def cfg_read(self, key):
        kind, _, rest = key.partition(":")
        if kind == "g":
            return self.params.get(rest)
        if kind == "s":
            f = self.feature(rest)
            return None if f is None else bool(f.get("suppressed"))
        if kind == "d":
            fid, _, cid = rest.partition(":")
            f = self.feature(fid)
            if f is None or f["kind"] != "sketch":
                return None
            m = self.sketch_model_raw(f)
            c = m.con_by_id(int(cid)) if cid.isdigit() else m.con_by_id(cid)
            if not c:
                return None
            sym = self.dim_symbol(m, c)
            if sym:                                            # a dimension driven by a named symbol: the column holds the symbol's number
                return float(m.params[sym]["vals"][m.active if 0 <= m.active < len(m.params[sym]["vals"]) else 0])
            return str(c["expr"]) if c.get("expr") else float(c["value"])
        if kind == "f":
            fid, _, field = rest.partition(":")
            f = self.feature(fid)
            if f is None:
                return None
            if field == "offset":
                v = (f.get("plane") or {}).get("offset")
            else:
                v = f.get(field)
            return None if v is None else str(v)
        return None

    @staticmethod
    def dim_symbol(m, c):
        """The name of the plain symbol (a number you can change) that drives dimension c, or None."""
        e = c.get("expr")
        if e and str(e).isidentifier() and e in m.params:
            p = m.params[e]
            if not p.get("expr") and not p.get("doc"):
                return e
        return None

    def cfg_write(self, key, val):
        kind, _, rest = key.partition(":")
        if val is None:
            return
        if kind == "g":
            if rest in self.params:
                self.params[rest] = str(val)
        elif kind == "s":
            f = self.feature(rest)
            if f is not None:
                f["suppressed"] = bool(val)
        elif kind == "d":
            fid, _, cid = rest.partition(":")
            f = self.feature(fid)
            if f is None or f["kind"] != "sketch":
                return
            m = self.sketch_model_raw(f)
            c = m.con_by_id(int(cid)) if cid.isdigit() else m.con_by_id(cid)
            if not c:
                return
            sym = self.dim_symbol(m, c)
            if sym and val == sym:
                return                                          # an older file stored the symbol's name here: keep the symbol's number
            if sym and (isinstance(val, (int, float)) or _is_number(val)):
                p = m.params[sym]
                p["vals"] = [float(val)] * len(p["vals"]) if len(p["vals"]) < 2 else [float(val) if i == m.active else v for i, v in enumerate(p["vals"])]
                c["value"] = float(val)
            elif isinstance(val, (int, float)) or _is_number(val):
                c["value"] = float(val)
                c.pop("expr", None)
            else:
                c["expr"] = str(val)
                try:
                    c["value"] = float(self.num(str(val)))
                except Exception:
                    pass
            f["model"] = m.to_json()
        elif kind == "f":
            fid, _, field = rest.partition(":")
            f = self.feature(fid)
            if f is None:
                return
            if field == "offset":
                if "plane" in f:
                    f["plane"]["offset"] = str(val)
            else:
                f[field] = str(val)

    # the numbers of a feature that a configuration can change:  (field, label, kind)  kind = length | number | angle
    def feature_fields(self, f):
        k = f["kind"]
        out = []
        if k in ("extrude", "cut"):
            if self.end_condition(f, 1) in ("blind", "mid") and "depth" in f:
                out.append(("depth", "Depth", "length"))
            if f.get("dir2") and self.end_condition(f, 1) != "mid" and self.end_condition(f, 2) == "blind" and "depth2" in f:
                out.append(("depth2", "Depth2", "length"))
            if f.get("draft_on") and "draft" in f:
                out.append(("draft", "Draft", "angle"))
            if f.get("thin") and "thickness" in f:
                out.append(("thickness", "Wall", "length"))
        elif k in ("revolve", "revolve_cut"):
            out.append(("angle", "Angle", "angle"))
        elif k in ("sweep", "sweep_cut"):
            if "twist" in f:
                out.append(("twist", "Twist", "angle"))
        elif k in ("fillet", "chamfer"):
            out.append(("size", "Radius" if k == "fillet" else "Distance", "length"))
        elif k == "pattern":
            if f.get("ptype") == "linear":
                out += [("count", "Copies", "number"), ("spacing", "Spacing", "length")]
                if f.get("dir2_on"):
                    out += [("count2", "Copies2", "number"), ("spacing2", "Spacing2", "length")]
            else:
                out += [("count", "Copies", "number"), ("angle", "Angle", "angle")]
        elif k == "flatten":
            out.append(("kfactor", "K-factor", "number"))
        elif k == "weld":
            out += [("a", "Width", "length"), ("b", "Height", "length"), ("pitch", "Pitch", "length"), ("depth", "Depth", "length")]
        elif k == "refplane":
            if f.get("ptype") == "offset" and "d" in f:
                out.append(("d", "Distance", "length"))
            if f.get("ptype") == "angle" and "ang" in f:
                out.append(("ang", "Angle", "angle"))
        elif k == "sketch":
            if "base" in (f.get("plane") or {}) and "offset" in f["plane"]:
                out.append(("offset", "Offset", "length"))
        return out

    def cfg_kind(self, key):
        """'length' | 'number' | 'angle' for a feature-value column, else None."""
        kind, _, rest = key.partition(":")
        if kind != "f":
            return None
        fid, _, field = rest.partition(":")
        f = self.feature(fid)
        if f is None:
            return None
        return next((kd for fl, _l, kd in self.feature_fields(f) if fl == field), "length" if field in ("depth", "depth2", "thickness", "size", "spacing", "spacing2", "d", "offset") else "number")

    def sketch_model_raw(self, f):
        """The Model of a sketch straight from its saved text (no globals added)."""
        if not f.get("model"):
            f["model"] = self.legacy_model(f)
            f.pop("entities", None)
        m = sc.Model()
        m.from_json(f["model"])
        return m

    # Where the labels of the sketch dimensions were put is kept per configuration as well: cfg["offs"][configuration]["<sketch id>:<con id>"]
    # = {"off": ..., "aoff": ...}.  A new configuration starts as a copy of the one it was made from.
    LABEL_KEYS = ("off", "aoff")

    def label_offsets(self):
        """{"<sketch id>:<con id>": {"off": .., "aoff": ..}} of the labels moved in the document right now."""
        out = {}
        for f in self.features:
            if f["kind"] != "sketch" or not f.get("model"):
                continue
            try:
                m = self.sketch_model_raw(f)
            except Exception:
                continue
            for c in m.cons:
                if c["type"] in sc.DIMENSIONS:
                    e = {k: c[k] for k in self.LABEL_KEYS if c.get(k)}
                    if e:
                        out[f"{f['id']}:{c['id']}"] = e
        return out

    def apply_label_offsets(self, row):
        """Put the saved label positions of a configuration into the sketches (a label not in `row` goes back to its automatic place)."""
        for f in self.features:
            if f["kind"] != "sketch" or not f.get("model"):
                continue
            try:
                m = self.sketch_model_raw(f)
            except Exception:
                continue
            changed = False
            for c in m.cons:
                if c["type"] not in sc.DIMENSIONS:
                    continue
                want = row.get(f"{f['id']}:{c['id']}", {})
                for k in self.LABEL_KEYS:
                    if want.get(k):
                        if c.get(k) != want[k]:
                            c[k] = want[k]
                            changed = True
                    elif k in c:
                        c.pop(k)
                        changed = True
            if changed:
                f["model"] = m.to_json()

    def cfg_capture(self):
        """Copy the document's current values into the row of the active configuration."""
        c = self.cfg
        row = c["cells"].setdefault(c["active"], {})
        src = c.get("src")
        drift = []
        for key in c["cols"]:
            v = self.cfg_read(key)
            if v is not None:
                if src and key in (src.get("keys") or ()) and key in row and not getattr(self, "_link_writing", False) and not _same_value(v, row[key]):
                    drift.append(self.cfg_label(key))               # edited here, in the part, though a sheet drives it: the sheet sets it back at the next refresh
                row[key] = v
        self.driven_drift = drift
        c.setdefault("offs", {})[c["active"]] = self.label_offsets()

    def cfg_snapshot(self):
        self.cfg_capture()
        return self.cfg

    def cfg_apply(self, name):
        """Make `name` the active configuration: write its values into the document."""
        if name not in self.cfg["names"]:
            raise ModelError(f"no configuration called {name}")
        self.cfg_capture()
        self.cfg["active"] = name
        row = self.cfg["cells"].get(name, {})
        for key in self.cfg["cols"]:
            if key in row:
                self.cfg_write(key, row[key])
        offs = self.cfg.get("offs", {})
        if name in offs:                                     # (a file from before this was kept leaves the labels where they are)
            self.apply_label_offsets(offs[name])

    def cfg_ids(self):
        """{configuration name: its stable id} (cfg_ids.py)."""
        return cfg_ids.ids_of(self.cfg)

    def _driven_guard(self, key=None, name=None):
        """A table that a sheet drives (cfg_link.py: cfg["src"]) cannot be edited here: the item is changed in the sheet.  (cfg_link itself writes with _link_writing on.)"""
        src = self.cfg.get("src")
        if not src or getattr(self, "_link_writing", False):
            return
        what = src.get("section") or "the sheet"
        if key is not None and key in (src.get("keys") or ()):
            raise ModelError(f"{self.cfg_label(key)} is driven by the sheet table '{what}': change it there")
        if name is not None and cfg_ids.id_of(self.cfg, name) in (src.get("ids") or ()):
            raise ModelError(f"the configuration {name} comes from the sheet table '{what}': change it there")

    def cfg_add(self, name, copy_of=None):
        name = name.strip()
        if not name or name in self.cfg["names"]:
            raise ModelError("that configuration name is empty or already used")
        self.cfg_capture()
        src = copy_of or self.cfg["active"]
        self.cfg["names"].append(name)
        cfg_ids.add(self.cfg, name)                          # a new configuration has an id of its own (a copy of one is not the same configuration)
        self.cfg["cells"][name] = dict(self.cfg["cells"].get(src, {}))
        offs = self.cfg.setdefault("offs", {})
        offs[name] = copy.deepcopy(offs.get(src, {}))

    def cfg_delete(self, name):
        self._driven_guard(name=name)
        if len(self.cfg["names"]) < 2:
            raise ModelError("a part needs at least one configuration")
        if name == self.cfg["active"]:
            self.cfg_apply(next(n for n in self.cfg["names"] if n != name))
        cfg_ids.drop(self.cfg, name)
        self.cfg["names"].remove(name)
        self.cfg["cells"].pop(name, None)
        self.cfg.get("offs", {}).pop(name, None)

    def cfg_rename(self, name, new):
        self._driven_guard(name=name)
        new = new.strip()
        if not new or (new in self.cfg["names"] and new != name):
            raise ModelError("that configuration name is empty or already used")
        i = self.cfg["names"].index(name)
        if new != name:
            cfg_ids.move(self.cfg, name, new)                # the id stays: whatever follows this configuration follows the new name
        self.cfg["names"][i] = new
        self.cfg["cells"][new] = self.cfg["cells"].pop(name, {})
        if "offs" in self.cfg:
            self.cfg["offs"][new] = self.cfg["offs"].pop(name, {})
        if self.cfg["active"] == name:
            self.cfg["active"] = new

    def cfg_add_col(self, key):
        if key in self.cfg["cols"]:
            return
        self.cfg_capture()
        v = self.cfg_read(key)
        if v is None:
            raise ModelError("that item cannot be put in the table")
        self.cfg["cols"].append(key)
        for n in self.cfg["names"]:
            self.cfg["cells"].setdefault(n, {})[key] = v

    def cfg_del_col(self, key):
        self._driven_guard(key=key)
        if key in self.cfg["cols"]:
            self.cfg["cols"].remove(key)
            for row in self.cfg["cells"].values():
                row.pop(key, None)

    def cfg_set_cell(self, name, key, val):
        self._driven_guard(key=key)
        self.cfg["cells"].setdefault(name, {})[key] = val
        if name == self.cfg["active"]:
            self.cfg_write(key, val)

    def cfg_label(self, key):
        kind, _, rest = key.partition(":")
        if kind == "g":
            return rest
        if kind == "s":
            f = self.feature(rest)
            return f"$SUPPRESS@{f['name']}" if f else key
        if kind == "f":
            fid, _, field = rest.partition(":")
            f = self.feature(fid)
            if f is None:
                return key
            lab = next((l for fl, l, _k in self.feature_fields(f) if fl == field), field.capitalize())
            return f"{lab}@{f['name']}"
        fid, _, cid = rest.partition(":")
        f = self.feature(fid)
        if f is None:
            return key
        m = self.sketch_model_raw(f)
        dims = [c for c in m.cons if c["type"] in sc.DIMENSIONS]
        for i, c in enumerate(dims):
            if str(c["id"]) == cid:
                return f"{self.dim_label(m, c, i)}@{f['name']}"
        return key

    def dim_label(self, m, c, i):
        """What a dimension is called: the name you gave it, the symbol that drives it, else D<number>."""
        sym = self.dim_symbol(m, c)
        if c.get("user_name") or sym:
            return sym or c["name"]
        return f"D{i + 1}"

    def cfg_candidates(self):
        """[(key, label, current value)] of everything that can be a column."""
        out = [(f"g:{k}", k, e) for k, e in self.params.items()]
        for f in self.features:
            if f["kind"] == "sketch":
                try:
                    m = self.sketch_model_raw(f)
                except Exception:
                    continue
                dims = [c for c in m.cons if c["type"] in sc.DIMENSIONS]
                for i, c in enumerate(dims):
                    out.append((f"d:{f['id']}:{c['id']}", f"{self.dim_label(m, c, i)}@{f['name']}", self.cfg_read(f"d:{f['id']}:{c['id']}")))
            else:
                out.append((f"s:{f['id']}", f"$SUPPRESS@{f['name']}", bool(f.get("suppressed"))))
            for fl, lab, _kd in self.feature_fields(f):
                key = f"f:{f['id']}:{fl}"
                out.append((key, f"{lab}@{f['name']}", self.cfg_read(key)))
        return out


def _same_value(a, b):
    try:
        return abs(float(a) - float(b)) <= 1e-12 * max(1.0, abs(float(a)), abs(float(b)))
    except (TypeError, ValueError):
        return a == b


def _is_number(x):
    try:
        float(x)
        return True
    except (TypeError, ValueError):
        return False


def _area(p):
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _in_poly(pt, poly):
    x, y = pt
    px, py = poly[:, 0], poly[:, 1]
    qx, qy = np.roll(px, -1), np.roll(py, -1)
    cond = (py > y) != (qy > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        xi = (qx - px) * (y - py) / (qy - py) + px
    return bool(np.sum(cond & (x < xi)) % 2)


def _inside(pt, outer, holes):
    return _in_poly(pt, outer) and not any(_in_poly(pt, h) for h in holes)


def _interior(outer, holes):
    """A point well inside a region (grid search for the one farthest from the outline)."""
    lo, hi = outer.min(axis=0), outer.max(axis=0)
    allp = np.vstack([outer] + list(holes))
    best, bs = (float(outer[:, 0].mean()), float(outer[:, 1].mean())), -1.0
    for u in np.linspace(lo[0], hi[0], 27)[1:-1]:
        for v in np.linspace(lo[1], hi[1], 27)[1:-1]:
            if _inside((u, v), outer, holes):
                sc_ = float(np.min(np.hypot(allp[:, 0] - u, allp[:, 1] - v)))
                if sc_ > bs:
                    best, bs = (float(u), float(v)), sc_
    return best
