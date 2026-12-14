"""cfg_ids.py - stable ids of configurations.  No Qt, no file access.

A configuration of a part or an assembly is named, and the name is only its label.  Each configuration also has an id that never changes, so a rename in the part can be followed
through the Truss Generator and the assembly (a configuration that was only known by its name was lost on a rename).

The configuration data of a document, `cfg = {"active", "names", "cols", "cells", ...}`, keeps every name key as it always was and gains one optional map `"ids": {name: id}`.  A
name that is not in the map has the id "legacy:<name>", worked out the same way in every copy of a file (the part, the truss's copy of the sketch, the assembly's embedded copy, a file
on its own), so a file written before ids existed needs no change and two copies of it agree.  Only the ids that differ from that are stored: a configuration made after ids exist
(a random id), and a legacy configuration that was renamed (it keeps its old id).

  legacy_id(name)               "legacy:<name>"
  new_id()                      a random id for a new configuration
  ids_of(cfg)                   {name: id} of every configuration of cfg, without changing it
  id_of(cfg, name)              the id of one configuration (None when there is no such name)
  name_of(cfg, cid)             the name of the configuration that has this id (None when none has)
  add(cfg, name)                name is a new configuration: it gets a new id
  drop(cfg, name)               the configuration is gone: its id is forgotten
  move(cfg, old, new)           the configuration was renamed: it keeps its id (call it while `old` is still in cfg["names"])
  set_ids(cfg, ids)             take these ids ({name: id}) for the configurations of cfg that are named in `ids`
  renames(old_cfg, new_cfg)     {old name: new name} of the configurations that kept their id and changed their name from old_cfg to new_cfg
  rename_keys(d, renames)       a copy of the dict d whose keys that are renamed are renamed (the other keys keep their place)
"""
import uuid

LEGACY = "legacy:"


def legacy_id(name):
    return LEGACY + str(name)


def new_id():
    return "c" + uuid.uuid4().hex[:10]


def ids_of(cfg):
    have = (cfg or {}).get("ids") or {}
    out, used = {}, set()
    for n in (cfg or {}).get("names", []):
        i = have.get(n) or legacy_id(n)
        if i in used:                                        # two configurations with one id (a hand-edited file): the later one is told apart, the same way every time
            i = legacy_id(n)
            if i in used:
                i = new_id()
        used.add(i)
        out[n] = i
    return out


def id_of(cfg, name):
    return ids_of(cfg).get(name)


def name_of(cfg, cid):
    for n, i in ids_of(cfg).items():
        if i == cid:
            return n
    return None


def _store(cfg, ids):
    slim = {n: i for n, i in ids.items() if i != legacy_id(n)}
    if slim:
        cfg["ids"] = slim
    else:
        cfg.pop("ids", None)


def add(cfg, name):
    ids = ids_of(cfg)
    ids[name] = new_id()
    _store(cfg, ids)


def drop(cfg, name):
    ids = ids_of(cfg)
    ids.pop(name, None)
    _store(cfg, ids)


def move(cfg, old, new):
    ids = ids_of(cfg)
    ids[new] = ids.pop(old, None) or legacy_id(old)
    _store(cfg, ids)


def set_ids(cfg, ids):
    cur = ids_of(cfg)
    for n, i in (ids or {}).items():
        if n in cur and i:
            cur[n] = i
    _store(cfg, cur)


def renames(old_cfg, new_cfg):
    old, new = ids_of(old_cfg), ids_of(new_cfg)
    by_id = {i: n for n, i in new.items()}
    return {n: by_id[i] for n, i in old.items() if n not in new and i in by_id}


def rename_keys(d, ren):
    return {ren.get(k, k): v for k, v in d.items()}
