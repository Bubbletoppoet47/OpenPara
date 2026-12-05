"""asm_links.py - components of an assembly that FOLLOW a part (or an assembly) that is kept somewhere else.  No Qt, no file access.

An assembly that keeps its own copy of every part (asm_embed.py) stores each copy as an entry of its "parts": {key: {"kind", "name", "doc" | "asm"}}.  An entry that is LINKED has one more
field, "link": the id the place that holds the original gives it (the Workbench: the id of the Part block).  The copy is still in the assembly file, so the file stays complete on its own;
the link only says where a newer version of that copy is to be taken from.  A "source" below is {link id: the JSON object of the part / assembly as it is now}, which the place that
holds the originals gives (only the originals that are wired to this assembly: an id that is not in `sources` is a link that is lost).

  linked(parts)              {key: link id} of every linked entry
  stale(parts, sources)      [key] of the linked entries whose original is not what the copy is
  lost(parts, sources)       [key] of the linked entries whose original is not in `sources` (deleted, or no longer wired)
  pull(parts, sources)       the copies become what the originals are now; -> [key] of the entries that changed
  strip(parts)               every link removed (a file written out on its own has no use for them)
  signature(parts, sources, keys)   a short text of what the originals of `keys` are now: the same text means nothing changed
"""
import copy
import hashlib
import json

LINK = "link"


def field_of(ent):
    """The field of an entry that holds the part's JSON: "asm" for an assembly, "doc" for a part."""
    return "asm" if ent.get("kind") == "assembly" else "doc"


def linked(parts):
    return {k: v[LINK] for k, v in parts.items() if isinstance(v, dict) and v.get(LINK)}


def stale(parts, sources):
    out = []
    for k, lid in linked(parts).items():
        if lid in sources and sources[lid] != parts[k].get(field_of(parts[k])):
            out.append(k)
    return out


def lost(parts, sources):
    return [k for k, lid in linked(parts).items() if lid not in sources]


def pull(parts, sources):
    out = []
    for k in stale(parts, sources):
        ent = parts[k]
        ent[field_of(ent)] = copy.deepcopy(sources[ent[LINK]])
        out.append(k)
    return out


def strip(parts):
    n = 0
    for v in parts.values():
        if isinstance(v, dict) and v.pop(LINK, None) is not None:
            n += 1
    return n


def signature(parts, sources, keys):
    h = hashlib.md5()
    for k in sorted(keys):
        lid = parts[k].get(LINK)
        h.update(f"{k}:{lid}:".encode())
        h.update(json.dumps(sources.get(lid), sort_keys=True).encode())
    return h.hexdigest()
