"""asm_cfg_follow.py - the configuration table of an assembly follows the configurations of the parts it uses.  No Qt, no file access: it works on the assembly's data (its `cfg`
dict and its components), whether that is a live Assembly or the JSON of one the Workbench holds.

The assembly gets ONE configuration row per configuration of a part (or of a sub-assembly, or of a truss: the Truss Generator's sub-assembly has the sketch's configurations), with the
same name.  The row sets that component's configuration column, "c:<component id>", to the same name, so picking the row in the assembly puts every component in the
configuration of that name.  A configuration is the same configuration when it has the same id (cfg_ids.py), whatever it is called.

  follow(cfg, components, part_cfg_of, only=None, fresh=())   -> the report {"added": [row names], "renamed": [(old, new)], "gone": [row names], "filled": number of cells}

  cfg            the assembly's own configuration data: {"active", "names", "cols", "cells", "ids"?, "follow"?, "skip"?}
  components     its components (dicts); a derived component (a pattern copy) is left alone
  part_cfg_of    function(component) -> the part's configuration data (its "cfg": {"active", "names", ...}), or None when the part cannot be read
  only           the ids of the components to look at (None: every component)
  fresh          ids of the components whose column was only just added: their cells of the rows that exist are filled with the same name too

What it remembers, in cfg["follow"] = {row name: {component id: {"id": the part configuration's id, "name": its name when the row last followed it, "gone": true when the part
no longer has it}}}:  a row that follows a configuration is renamed with it, unless the row was renamed by hand in the assembly (then only the memory of the name changes); a row of a
configuration the part no longer has stays, marked gone; nothing is deleted.  A row that was deleted by hand is not made again: cfg["skip"] = [[component id, configuration id]].

While a sheet drives the table (cfg["src"]) nothing is added, renamed or marked: the rows are the sheet's, and cfg_link.apply says which part configurations no row uses.

Never overwritten: a row or a cell that is already there is left as it is.  Only a missing row (a copy of the active row, with this component's cell set) and a missing cell are filled.
"""
import copy

import cfg_ids


def _records(cfg, cid):
    """{part configuration id: (row name, record)} of the rows that follow a configuration of component cid."""
    out = {}
    for row, d in (cfg.get("follow") or {}).items():
        rec = d.get(cid)
        if rec is not None:
            out[rec["id"]] = (row, rec)
    return out


def _add_row(cfg, name):
    cfg["names"].append(name)
    cfg_ids.add(cfg, name)
    cfg["cells"][name] = dict(cfg["cells"].get(cfg["active"], {}))


def rename_row(cfg, old, new):
    """A row of the table renamed (the part of Assembly.cfg_rename that is data); the memory of what it follows goes with it."""
    cfg_ids.move(cfg, old, new)
    cfg["names"][cfg["names"].index(old)] = new
    cfg["cells"][new] = cfg["cells"].pop(old, {})
    if cfg["active"] == old:
        cfg["active"] = new
    fol = cfg.get("follow")
    if fol and old in fol:
        fol[new] = fol.pop(old)


def drop_row(cfg, name):
    """A row deleted by hand: what it followed is not made again."""
    fol = cfg.get("follow") or {}
    for cid, rec in (fol.pop(name, None) or {}).items():
        cfg.setdefault("skip", []).append([cid, rec["id"]])
    if not fol:
        cfg.pop("follow", None)


def follow(cfg, components, part_cfg_of, only=None, fresh=()):
    rep = {"added": [], "renamed": [], "gone": [], "filled": 0}
    if cfg.get("src"):                                                       # a sheet drives the table (cfg_link.py): its rows are the sheet's, no row is made for a part's configuration
        return rep
    for comp in components:
        cid = comp.get("id")
        if comp.get("derived") or (only is not None and cid not in only):
            continue
        pc = part_cfg_of(comp)
        if not pc or not pc.get("names"):
            continue
        ids = cfg_ids.ids_of(pc)
        key = f"c:{cid}"
        if len(pc["names"]) < 2 and key not in cfg["cols"]:                  # a part with one configuration has nothing to pick
            continue
        is_new = key not in cfg["cols"]
        if is_new:                                                           # the column that picks the component's configuration (every row starts on the component as it is)
            v = comp.get("config") or pc.get("active")
            cfg["cols"].append(key)
            for n in cfg["names"]:
                cfg["cells"].setdefault(n, {})[key] = v
        fill = is_new or cid in fresh
        have = _records(cfg, cid)
        skip = {tuple(x) for x in (cfg.get("skip") or [])}
        for name in pc["names"]:
            pid = ids[name]
            if pid in have:                                                  # a row that follows this configuration already
                row, rec = have[pid]
                rec.pop("gone", None)
                if rec["name"] != name:                                      # the part renamed it
                    if row == rec["name"] and name not in cfg["names"]:      # (a row that was renamed by hand keeps its own name)
                        rename_row(cfg, row, name)
                        rep["renamed"].append((row, name))
                        row = name
                    if cfg["cells"].get(row, {}).get(key) == rec["name"]:
                        cfg["cells"][row][key] = name
                    rec["name"] = name
                continue
            if (cid, pid) in skip:
                continue
            if name in cfg["names"]:                                         # a row of that name is the row of this configuration (made by hand, or for another component)
                row = name
                if fill:
                    cfg["cells"].setdefault(row, {})[key] = name
                    rep["filled"] += 1
            else:
                _add_row(cfg, name)
                cfg["cells"][name][key] = name
                rep["added"].append(name)
                row = name
            cfg.setdefault("follow", {}).setdefault(row, {})[cid] = {"id": pid, "name": name}
        now = set(ids.values())
        for row, d in (cfg.get("follow") or {}).items():                    # the part no longer has it: the row stays, marked
            rec = d.get(cid)
            if rec is not None and rec["id"] not in now and not rec.get("gone"):
                rec["gone"] = True
                rep["gone"].append(row)
    return rep


def gone_rows(cfg):
    """{row name: [component ids]} of the rows whose configuration is no longer in its part."""
    out = {}
    for row, d in (cfg.get("follow") or {}).items():
        g = [cid for cid, rec in d.items() if rec.get("gone")]
        if g:
            out[row] = g
    return out


def changed(before, after):
    return copy.deepcopy(before) != after
