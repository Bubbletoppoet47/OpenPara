"""wb_partsheet.py - a Sheets block drives the configuration table of a Part block (parts only, feed-forward).  No window in it: the Part block's "Sheets table" cell (wb_parts.PartAdapter)
and the Sheets ribbon (later) call it.

    A Sheets block is wired into the Sheets table cell of a Part block.  The sheet holds one or more TABLE SECTIONS (sh_partlink.py: a block of cells with the declaration of every
    column above the values and one row per configuration); the part takes the one it is told to (node.data["table"]["section"]; the only one when the sheet has just one), through
    cfg_link.py, which matches the configurations by their stable id, checks every value against its declaration and refuses what does not fit, with the reason.  The sheet wins: the
    values it holds overwrite the part's; the part keeps VALUES ONLY (never a formula) and the declarations, so a part saved on its own still opens, and still has its configurations.

    pull(tab, node, adapter)           the Part's Sheets table cell is refreshed: -> None when done, else the text of what went wrong (the cell then says failed)
    populate(tab, sheets, part, name)  the sheet is filled from the part (a new sheet, or one that lost its table): the table section is written from the part's configurations
    choose(part_node, name)            which section the part pulls
    relink_part(tab, node, adapter)    the wire was removed: the part owns its table again, with the last values
    sections_of(tab, sheets_node)      {name: section} of the part tables in a Sheets block
"""
import contextlib
import copy
import json
import os
import shutil

import wb_nodes as nodes
import wb_project as wp

CELL = "table"


def sheets_blocks(tab, node):
    """The Sheets blocks wired into the Sheets table cell of a Part block."""
    prj = tab.project
    out = []
    for k in prj.incoming_all(node.id, CELL):
        n = prj.nodes.get(k.a)
        if n is not None and n.kind == "sheets" and n not in out:
            out.append(n)
    return out


def choose(node, name):
    """The part pulls the table section called `name` (None: the only one there is)."""
    node.data["table"] = {"section": name} if name else {}


def _modules():
    import cfg_link
    import sh_book
    import sh_partlink
    return cfg_link, sh_book, sh_partlink


class _Book:
    def __init__(self, wb, path):
        self.wb, self.path = wb, path


@contextlib.contextmanager
def _book(tab, n, make=False):
    """The workbook of a Sheets block, read from the file the block keeps (what is open in its window is read back first).  Yields None when the block holds nothing yet (and
    `make` is False); with make a new empty workbook."""
    _cl, sh_book, _pl = _modules()
    blob = n.data.get("file")
    folder = os.path.join(nodes.workspace_of(tab, n), "partlink")
    shutil.rmtree(folder, ignore_errors=True)
    try:
        if blob:
            p = wp.unpack_file(blob, folder, "partlink.opsheet")
            yield _Book(sh_book.Workbook.load(p), p)
        elif make:
            os.makedirs(folder, exist_ok=True)
            yield _Book(sh_book.Workbook(), os.path.join(folder, "partlink.opsheet"))
        else:
            yield None
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _store(tab, n, bk):
    """The workbook goes back into the Sheets block; the block's Sheets cell has changed."""
    bk.wb.save(bk.path)
    old = n.data.get("file") or {}
    blob = wp.pack_file(bk.path)
    blob["name"] = old.get("name") or (nodes.safe_stem(n.title) + ".opsheet")
    n.data["file"] = blob
    tab.project.set_ready(n.id, "document", True)
    tab.project.touch(n.id, "document")


def sections_of(tab, n):
    """{section name: section} of the part tables in a Sheets block ({} when it has none or the Sheets add-on is not here)."""
    try:
        _cl, _sb, pl = _modules()
    except ImportError:
        return {}
    out = {}
    with _book(tab, n) as bk:
        if bk is not None:
            for dn in pl.find_sections(bk.wb):
                sec = pl.read_section(bk.wb, dn)
                if sec:
                    out[sec["name"]] = sec
    return out


# ---------------------------------------------------------------------------------------------------------------------------- the Part's Sheets table cell
def pull(tab, node, adapter):
    """The Sheets table cell of a Part block takes the table section of the wired sheet.  -> None when done, else the text of what went wrong."""
    srcs = sheets_blocks(tab, node)
    if not srcs:
        return None
    try:
        cfg_link, _sb, pl = _modules()
    except ImportError:
        return "The Sheets add-on is not available here, so the part cannot take its table from the sheet."
    if tab.editor_of(node.id) is not None:
        return f"'{node.title}' is open in its tab: close it (its changes are kept), then refresh again."
    tab.sync_editors(skip={node.id})
    obj = node.data.get("doc")
    if obj is None:
        return f"'{node.title}' has nothing in it yet."
    want = (node.data.get("table") or {}).get("section")
    found = []                                                         # [(sheets block, section)]
    for n in srcs:
        for name, sec in sections_of(tab, n).items():
            found.append((n, sec))
    if want:
        found = [(n, s) for n, s in found if s["name"].casefold() == str(want).casefold()]
        if not found:
            return f"The wired sheet has no table called '{want}'."
    if not found:
        return "The wired sheet has no part table yet: put one in it first (the Sheets ribbon: Part table)."
    if len(found) > 1:
        return "The wired sheets hold several part tables (" + ", ".join(sorted({s['name'] for _n, s in found})) + "): choose which one this part takes."
    n, sec = found[0]
    import pm_model as pm
    doc = pm.Document.from_json(json.dumps(obj))
    rep = cfg_link.apply(doc, sec, source={"block": n.title})
    new = json.loads(doc.to_json())
    if rep.new_ids and tab.editor_of(n.id) is None:                    # the configurations the sheet made get their ids written into the sheet's Id column
        with _book(tab, n) as bk:
            if bk is not None and pl.set_ids(bk.wb, sec["name"], rep.new_ids):
                _store(tab, n, bk)
    if not want:
        choose(node, sec["name"])
    if new != obj:
        node.data["doc"] = new
        st = tab.node_state.get(node.id)
        if st and "base" in st:                                        # it was opened once: its file and the state it was read at are what the data is now
            adapter.materialize(tab, node)
            st["base"] = copy.deepcopy(new)
        tab.project.touch(node.id, "geometry")
        tab.project.set_ready(node.id, "geometry", bool(adapter.ready_of(tab, node, None, new)))
    if not rep.clean:
        tab.note(f"{node.label} {node.title}: {rep.text()}")
    return None


def relink_part(tab, node, adapter):
    """A wire was made or removed: a part that no sheet is wired into any more owns its table again (the last values and the declarations stay)."""
    obj = node.data.get("doc")
    if not obj or not (obj.get("cfg") or {}).get("src") or sheets_blocks(tab, node):
        return False
    if tab.editor_of(node.id) is not None:
        return False
    import cfg_link
    import pm_model as pm
    doc = pm.Document.from_json(json.dumps(obj))
    cfg_link.release(doc)
    node.data["doc"] = json.loads(doc.to_json())
    st = tab.node_state.get(node.id)
    if st and "base" in st:
        adapter.materialize(tab, node)
        st["base"] = copy.deepcopy(node.data["doc"])
    tab.project.touch(node.id, "geometry")
    return True


# ---------------------------------------------------------------------------------------------------------------------------- the sheet filled from the part
def populate(tab, sheets_node, part_node, name=None, merge=True, keys=None):
    """The table section of a part is written into a Sheets block from the part's own configurations (a new sheet, or a sheet that lost its table): the same configurations by stable id,
    the same values, and the declaration of every column.  merge=True keeps what is typed in a table that is there already.  -> (ok, text of what was done or went wrong)."""
    try:
        cfg_link, _sb, pl = _modules()
    except ImportError:
        return False, "The Sheets add-on is not available here."
    if sheets_node.kind != "sheets" or part_node.kind != "part":
        return False, "A part table goes from a Part block into a Sheets block."
    if tab.editor_of(sheets_node.id) is not None:
        return False, f"'{sheets_node.title}' is open in its tab: close it (its changes are kept), then fill it from the part."
    tab.sync_editors(skip={sheets_node.id})
    obj = part_node.data.get("doc")
    if obj is None:
        return False, f"'{part_node.title}' has nothing in it yet."
    name = name or (part_node.data.get("table") or {}).get("section") or cfg_link.DEFAULT_NAME
    import pm_model as pm
    doc = pm.Document.from_json(json.dumps(obj))
    section = cfg_link.make_section(doc, name, keys)
    try:
        with _book(tab, sheets_node, make=True) as bk:
            blk = pl.write_section(bk.wb, section, merge=merge)
            _store(tab, sheets_node, bk)
    except pl.PlaceError as ex:
        return False, str(ex)
    choose(part_node, name)
    return True, f"Table '{name}' written in {sheets_node.title} ({blk.sheet}, {len(section['rows'])} configuration(s), {len(section['cols'])} column(s))."
