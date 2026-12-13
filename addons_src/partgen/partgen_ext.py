"""partgen_ext.py - plugs the Part Generator into the core Part window (see core/ext.py).

The Part Generator is a panel in the left column of the Part window (partgen_panel.py).  A part type makes a solid that is added to the part (the gears); the solid
it adds is also what the view shows, faded, while the panel is open.  (The wire mesh the Part Generator used to have is now the Fencing Generator add-on: a part file that still
holds one builds without it, as it always did - the mesh was only drawn, the part is unchanged - and the panel says where it went.)"""
import json

import partgen

_TOOLS = {}                                         # the last bodies made: a rebuild and the faded preview ask for the same one


def _tool(doc, f):
    """The placed body of a gear feature (built once for the same numbers)."""
    from pm_model import ModelError
    kind = f.get("gen")
    if kind not in partgen.PART_TYPES:
        raise ModelError(f"unknown generated part type {kind!r}")
    try:
        v = partgen.numbers(kind, f.get("params") or {}, doc.num)
        pl = f.get("place") or {}
        at = (pl.get("plane", "Top"), doc.num(pl.get("ox", "0")), doc.num(pl.get("oy", "0")), doc.num(pl.get("oz", "0")))
        key = json.dumps([kind, sorted(v.items()), at], default=str)
        tool = _TOOLS.get(key)
        if tool is None:
            tool = partgen.placed(partgen.build(kind, v), *at)
            _TOOLS[key] = tool
            while len(_TOOLS) > 4:
                _TOOLS.pop(next(iter(_TOOLS)))
    except ModelError:
        raise
    except (ValueError, ZeroDivisionError) as ex:
        raise ModelError(str(ex))
    if not tool.is_valid:
        raise ModelError("the generated part is not a valid solid for these inputs")
    return tool


def build(doc, f, solid):
    """A part made by the Part Generator: ONE feature whose parameters are kept in the feature, so its panel can be opened again to change them.
    A gear adds its solid to the part.  An old wire mesh leaves the part as it is (see the top of this file)."""
    kind = f.get("gen")
    if kind in partgen.MOVED:
        doc.ext_out[f["id"]] = {"kind": kind, "moved": partgen.MOVED[kind]}
        return solid
    tool = _tool(doc, f)
    return doc.clean(tool if solid is None else solid + tool)


def tool(doc, f):
    """The body the feature adds (for the faded preview), or None for an old wire mesh (it adds nothing)."""
    if f.get("gen") in partgen.MOVED:
        return None
    return _tool(doc, f)


def edit(win, f):
    """Open the Part Generator panel to make a new part (f is None) or to change the parameters of the part feature f."""
    import pm_model as pm
    if f is None:
        win.snapshot()
        kind = "Spur gear"
        f = win.doc.add(pm.new_feature("partgen", gen=kind, params=partgen.defaults(kind), place={k: d for k, _l, d in partgen.PLACEMENT}))
        win.created_new = f["id"]
        win.pg = None
    win.sel = f["id"]
    win.left.setCurrentIndex(1)
    win.update_all()


def panel(win, form, f):
    """The Part Generator's boxes for the part feature f."""
    import partgen_panel
    partgen_panel.panel(win, form, f)


def draw(win, pl, pv):
    up = getattr(win, "pg_upd", None)               # the numbers on the panel follow the rebuilt part
    if up is not None:
        try:
            up()
        except RuntimeError:                         # the panel was replaced (its widgets are gone)
            win.pg_upd = None


def register(ext):
    ext.add_feature("partgen", build=build, edit=edit, panel=panel, tool=tool, draw=draw)
    ext.mark_present("partgen")
