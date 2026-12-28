"""asm_cfg_follow.py - the choosing column of an assembly follows the configurations of the parts it uses.  No Qt, no file access: it works on the assembly's data (its `cfg` dict and
its components), whether that is a live Assembly or the JSON of one the Workbench holds.

THE ROWS OF AN ASSEMBLY'S TABLE ARE THE ASSEMBLY'S OWN (CFG-20, 28 Dec 2026).  A row is an assembly configuration the person named (Default to start with, then Compact, Heavy duty ...);
what a part is called inside it is only the CHOICE in a cell, as in a SolidWorks configuration table.  Until CFG-20 a part or truss that was inserted (or whose link was refreshed) gave one
row per configuration of its own, with the part's name, and the table listed names of parts' configurations that nobody could tell the origin of.  That is gone: nothing here makes a row.

What it does:  a component whose part has more than one configuration gets a column "c:<component id>" (every row starts on the component as it is), and a row of the assembly that has the
same name as a configuration of the part picks that one in a column that was only just added ("mix and match by name", as the Master does) - never a new row.

ONE EXCEPTION, asked for with rows=True: the assembly a GENERATOR makes (the Fencing and the Chain Generator wrap the part they take in one).  That assembly is not one the person builds, it
is the generator's output and it has the configurations of its input (a panel in every configuration), so it still gets one row per configuration of the part, as before.

  follow(cfg, components, part_cfg_of, only=None, fresh=(), rows=False)   -> the report {"added": [row names], "renamed": [(old, new)], "gone": [row names], "filled": number of cells}

  cfg            the assembly's own configuration data: {"active", "names", "cols", "cells", "ids"?, "follow"?}
  components     its components (dicts); a derived component (a pattern copy) is left alone
  part_cfg_of    function(component) -> the part's configuration data (its "cfg": {"active", "names", ...}), or None when the part cannot be read
  only           the ids of the components to look at (None: every component)
  fresh          ids of the components whose column was only just added: their cells of the rows that exist are filled with the same name too
  rows           a generator's assembly: make a row for each configuration of the part (see above); never for an assembly the person builds

Files made before CFG-20 have cfg["follow"] = {row name: {component id: {"id": the part configuration's id, "name": its name when the row last followed it, "gone": true when the part no
longer has it}}}.  Those rows stay as they are (nothing is deleted or renamed): the cell of such a row follows the part's rename, and a configuration the part loses marks the row "(no longer
in the part)".  A row the person adds or renames now is never remembered that way.  (With rows=True a row also follows the part's rename, unless it was renamed by hand, and a row deleted
by hand is not made again: cfg["skip"] = [[component id, configuration id]].)

While a sheet drives the table (cfg["src"]) nothing is added, renamed or marked: the rows are the sheet's, and cfg_link.apply says which part configurations no row uses.

Never overwritten: a cell that is already there is left as it is.  Only a missing cell is filled.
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
    """A row deleted by hand: what it followed is not made again (rows=True) and is forgotten."""
    fol = cfg.get("follow") or {}
    for cid, rec in (fol.pop(name, None) or {}).items():
        cfg.setdefault("skip", []).append([cid, rec["id"]])
    if not fol:
        cfg.pop("follow", None)


def follow(cfg, components, part_cfg_of, only=None, fresh=(), rows=False):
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
            if pid in have:                                                  # a row that follows this configuration (a generator's, or a file from before CFG-20)
                row, rec = have[pid]
                rec.pop("gone", None)
                if rec["name"] != name:                                      # the part renamed it
                    if rows and row == rec["name"] and name not in cfg["names"]:     # (a generator's row is renamed with it; the other rows keep their names, only their cells follow)
                        rename_row(cfg, row, name)
                        rep["renamed"].append((row, name))
                        row = name
                    if cfg["cells"].get(row, {}).get(key) == rec["name"]:
                        cfg["cells"][row][key] = name
                    rec["name"] = name
                continue
            if rows and (cid, pid) in skip:
                continue
            if name in cfg["names"]:                                         # a row of that name picks this configuration (mix and match by name)
                if fill:
                    cfg["cells"].setdefault(name, {})[key] = name
                    rep["filled"] += 1
            elif rows:
                _add_row(cfg, name)
                cfg["cells"][name][key] = name
                rep["added"].append(name)
            else:
                continue
            if rows:
                cfg.setdefault("follow", {}).setdefault(name, {})[cid] = {"id": pid, "name": name}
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
