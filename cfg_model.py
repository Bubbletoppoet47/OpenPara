"""cfg_model.py - a part or an assembly in one of its configurations, found by the configuration's id (CFG-4).  One place for everything that shows or writes a model "in configuration X"
without touching the window or the file it came from: Save As (STEP / STL per configuration), Visualize, and the pickers of Fence and Drawing.

  clean_name(text)                  a configuration name as part of a file name
  configs(model)                    ([(id, name)], active name) of a Document or an Assembly
  spec_of(model, name)              {"id", "name"}: how a choice is stored (the id is what is looked for; the name is the fallback and what a person reads)
  resolve(model, spec)              the name of the configuration the spec means in this model: found by its id first (a rename leaves it), then by its name; None when it is gone
  part_in(doc, name)                a built COPY of the part in that configuration (the part itself is not touched)
  assembly_in(win, name)            (loader, assembly): a solved COPY of the assembly in that configuration, and a stand-in for a window that can say which solid a component has
                                    (asm_sub.Loader); `win` is an assembly window, or anything that has .asm, .path, .shell and the lookups of one (an asm_sub.Loader)
"""
import re

import cfg_ids

_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}


def clean_name(text):
    """A configuration name as part of a file name: the characters Windows does not allow become _, no trailing dots or spaces, never a device name (CON, NUL ...)."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(text)).strip().rstrip(". ")
    if not s:
        return "config"
    return s + "_" if s.split(".")[0].upper() in _RESERVED else s


def model_of(w):
    """The Document or Assembly of a part / assembly window (or the model itself)."""
    return getattr(w, "asm", None) or getattr(w, "doc", None) or w


def configs(model):
    cfg = model.cfg
    ids = cfg_ids.ids_of(cfg)
    return [(ids[n], n) for n in cfg["names"]], cfg["active"]


def spec_of(model, name):
    return {"id": cfg_ids.id_of(model.cfg, name), "name": name}


def resolve(model, spec):
    if not spec:
        return None
    cfg = model.cfg
    n = cfg_ids.name_of(cfg, spec.get("id")) if spec.get("id") else None
    if n is None and spec.get("name") in cfg["names"]:
        n = spec["name"]
    return n


def part_in(doc, name):
    d = doc.copy()
    if name != d.cfg["active"]:
        d.cfg_apply(name)
    d.rebuild()
    return d


def assembly_in(win, name):
    import asm_model as am
    import asm_patterns
    import asm_sub
    if hasattr(win, "sync_embedded"):
        win.sync_embedded()
    a = am.Assembly.from_json(win.asm.to_json())
    path = getattr(win, "path", None)
    L = asm_sub.Loader(path, getattr(win, "shell", None), (asm_sub._ident(path),) if path else ())
    L.asm = a
    L.wire(a)
    if name != a.cfg["active"]:
        a.cfg_apply(name)
    try:
        asm_patterns.rebuild_derived(L)
        a.solve()
        asm_patterns.rebuild_derived(L)
    except am.MateError:
        pass
    return L, a
