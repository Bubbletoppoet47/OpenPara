"""wb_partsheet.py - a Sheets block drives the configuration table of a Part block or of an Assembly block (feed-forward only).  No window in it: the block's "Sheets table" cell
(wb_parts.PartAdapter, wb_parts.AssemblyAdapter) and the Sheets ribbon call it.

    A Sheets block is wired into the Sheets table cell of a Part block, or of an Assembly block (a sheet of its own: the sheet of a part never drives the assembly that uses the part).  The
    sheet holds one or more TABLE SECTIONS (sh_partlink.py: a block of cells with the declaration of every column above the values and one row per configuration); a Part takes the part
    tables, an Assembly the assembly tables, the one it is told to (node.data["table"]["section"]; the only one when the sheet has just one), through cfg_link.py, which matches the
    configurations by their stable id, checks every value against its declaration and refuses what does not fit, with the reason.  The sheet wins: the values it holds overwrite the
    block's; the block keeps VALUES ONLY (never a formula) and the declarations, so a part or assembly saved on its own still opens, and still has its configurations.  An assembly's
    sheet only picks part configurations and sets suppression of parts and mates (cfg_link.ASM_KEYS).

    pull(tab, node, adapter)           the block's Sheets table cell is refreshed: -> None when done, else the text of what went wrong (the cell then says failed)
    populate(tab, sheets, node, name)  the sheet is filled from the part / assembly (a new sheet, or one that lost its table): the table section is written from its configurations
    choose(node, name)                 which section the block pulls
    relink_part(tab, node, adapter)    the wire was removed: the block owns its table again, with the last values
    sections_of(tab, sheets_node, target)   {name: section} of the tables of that kind ("part" / "assembly"; None = all) in a Sheets block
    PartSource(tab, sheets_node)       what the Sheets window of the block knows about the Part / Assembly blocks it is wired into (the ribbon group Data > Part table / Assembly table)

    A part, an assembly or a Sheets block that is OPEN in its tab is worked on in its window: the block takes the table as one undo step of its window, the table is written into the open
    workbook as one undo step of the sheet.  Nothing has to be closed first.  A closed assembly takes the choices in its data (its mates are solved when it is opened).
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


def target_of(node):
    """"assembly" for an Assembly block, else "part"."""
    return "assembly" if node.kind == "assembly" else "part"


def _field(node):
    """The field of node.data that holds the block's JSON object: "asm" for an assembly, "doc" for a part."""
    return "asm" if node.kind == "assembly" else "doc"


def _modules():
    import cfg_link
    import sh_book
    import sh_partlink
    return cfg_link, sh_book, sh_partlink


def length_unit():
    """The length unit a table is written in: the one of File > Units (the part keeps millimetres; a table in inches is read back into mm when it is applied)."""
    try:
        import unitctl
        return unitctl.length_unit()
    except Exception:                                                  # noqa: BLE001 - no unit setting here: millimetres
        return "mm"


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


def sections_of(tab, n, target=None):
    """{section name: section} of the tables in a Sheets block that drive a `target` ("part" / "assembly"; None: every kind) ({} when it has none or the Sheets add-on is not here)."""
    try:
        _cl, _sb, pl = _modules()
    except ImportError:
        return {}
    out = {}

    def read(wb):
        for dn in pl.find_sections(wb):
            sec = pl.read_section(wb, dn)
            if sec and (target is None or (sec.get("target") or "part") == target):
                out[sec["name"]] = sec
    live = _live_workbook(tab, n)
    if live is not None:
        read(live)                                                    # the window of the block is open: what is in it now
        return out
    with _book(tab, n) as bk:
        if bk is not None:
            read(bk.wb)
    return out


def _live_workbook(tab, n):
    """The workbook in the open Sheets window of the block, or None when the block is not open."""
    w = tab.editor_of(n.id)
    return getattr(w, "wb", None) if w is not None else None


def part_doc(tab, node):
    """The Document of a Part block, or the Assembly of an Assembly block: the open window's own, or one made from the block's data (None when the block is empty)."""
    w = tab.editor_of(node.id)
    if node.kind == "assembly":
        if w is not None and getattr(w, "asm", None) is not None:
            return w.asm
        obj = node.data.get("asm")
        if obj is None:
            return None
        import asm_model as am
        return am.Assembly.from_json(json.dumps(obj))
    if w is not None and getattr(w, "doc", None) is not None:
        return w.doc
    obj = node.data.get("doc")
    if obj is None:
        return None
    import pm_model as pm
    return pm.Document.from_json(json.dumps(obj))


model_of = part_doc


def _write_ids(tab, n, name, ids, target=None):
    """The ids the part made for new configurations go into the sheet's Id column (in the open window when the block is open).  The other blocks that take a table of the same sheet and
    were up to date still are: only the ids of this block's own rows were written, which they do not read (CFG-12: several blocks share one sheet)."""
    prj = tab.project
    fresh = [k.b for k in prj.outgoing(n.id, "document") if k.b_cell == CELL and prj.status(k.b, CELL) == wp.OK]
    done = False
    _cl, _sb, pl = _modules()
    live = _live_workbook(tab, n)
    if live is not None:
        done = bool(pl.set_ids(live, name, ids, target))
    else:
        with _book(tab, n) as bk:
            if bk is not None and pl.set_ids(bk.wb, name, ids, target):
                _store(tab, n, bk)
                done = True
    if done:
        for b in fresh:
            if prj.status(b, CELL) != wp.OK:
                prj.mark_refreshed(b, CELL)
    return done


# ---------------------------------------------------------------------------------------------------------------------------- the block's Sheets table cell
def pull(tab, node, adapter):
    """The Sheets table cell of a Part or Assembly block takes the table section of the wired sheet.  -> None when done, else the text of what went wrong."""
    srcs = sheets_blocks(tab, node)
    if not srcs:
        return None
    try:
        cfg_link, _sb, pl = _modules()
    except ImportError:
        return "The Sheets add-on is not available here, so the block cannot take its table from the sheet."
    target, field = target_of(node), _field(node)
    noun = target
    import wb_master
    for n in srcs:                                                     # a Master: its new and renamed names reach the tabs before any block reads its table (CFG-12)
        wb_master.sync(tab, n)
    if target == "assembly" and wb_master.driven_by(tab, node):        # the blocks before it and its parts are renewed first: a configuration the Master just named is in them when the table picks it
        wb_master.renew_upstream(tab, node)
        adapter.refresh(tab, node, "parts")
    w = tab.editor_of(node.id)
    tab.sync_editors(skip={node.id})
    if w is None and node.data.get(field) is None:
        return f"'{node.title}' has nothing in it yet."
    want = (node.data.get("table") or {}).get("section")
    found = []                                                         # [(sheets block, section)]
    for n in srcs:
        for name, sec in sections_of(tab, n, target).items():
            found.append((n, sec))
    if want:
        found = [(n, s) for n, s in found if s["name"].casefold() == str(want).casefold()]
        if not found:
            return f"The wired sheet has no table called '{want}' for a {noun}."
    if not found:
        other = [n.title for n in srcs if sections_of(tab, n, "assembly" if target == "part" else "part")]
        more = f" ({', '.join(other)} has {'an assembly' if target == 'part' else 'a part'} table: that is for {'an assembly' if target == 'part' else 'a part'}.)" if other else ""
        return f"The wired sheet has no {noun} table yet: put one in it first (the Sheets ribbon: Data > Table > New table).{more}"
    if len(found) > 1:
        return f"The wired sheets hold several {noun} tables (" + ", ".join(sorted({s['name'] for _n, s in found})) + f"): choose which one this {noun} takes."
    n, sec = found[0]
    if w is not None:                                                  # open in its tab: the table goes into the window, as one undo step of the block
        if target == "part":
            ed = getattr(w, "ed", None)
            if ed is not None and getattr(ed, "active", False):
                return f"'{node.title}' is in the middle of a sketch: leave the sketch (Exit Sketch), then refresh again."
            model = w.doc
        else:
            model = w.asm
        model.cfg_capture()
        before = copy.deepcopy(model.cfg)
        w.snapshot()
        try:
            rep = cfg_link.apply(model, sec, source=wb_master.source_of(n, node), drop=wb_master.drops_for(srcs, node))
        except cfg_link.LinkError as ex:
            w.undo_pop()
            return str(ex)
        wb_master.drop_done(srcs, node)
        if rep.new_ids:
            _write_ids(tab, n, sec["name"], rep.new_ids, target)
        wb_master.fill_ids(tab, n, node, sec, model, target)
        if not want:
            choose(node, sec["name"])
        if model.cfg == before:
            w.undo_pop()                                               # nothing changed: nothing to undo
            text = ""
        else:
            w.config_changed()
            text = f"Table '{sec['name']}' from {n.title}: {rep.text()}"
            if target == "assembly" and any(str(v).startswith("error") for v in (model.status or {}).values()):
                text += f"; the mates do not solve in {model.cfg['active']}"
                rep.notes.append(f"the mates do not solve in {model.cfg['active']}")
            w.say(text)
        if not rep.clean:
            tab.note(f"{node.label} {node.title}: {rep.text()}")
        if target == "assembly":
            note_missing(tab, node, model)
        return None
    obj = node.data.get(field)
    model = part_doc(tab, node)
    try:
        rep = cfg_link.apply(model, sec, source=wb_master.source_of(n, node), drop=wb_master.drops_for(srcs, node))
    except cfg_link.LinkError as ex:
        return str(ex)
    wb_master.drop_done(srcs, node)
    new = json.loads(model.to_json())
    if rep.new_ids:                                                    # the configurations the sheet made get their ids written into the sheet's Id column
        _write_ids(tab, n, sec["name"], rep.new_ids, target)
    wb_master.fill_ids(tab, n, node, sec, model, target)
    if not want:
        choose(node, sec["name"])
    if target == "assembly":                                           # only what the table changes (its rows, the parts' choices, what is suppressed): nothing else is read back and rewritten
        changed = False
        for k in ("cfg", "components", "mates"):
            if new.get(k) != obj.get(k):
                obj[k] = new[k]
                changed = True
        new = obj
    else:
        changed = new != obj
        if changed:
            node.data[field] = new
    if changed:
        st = tab.node_state.get(node.id)
        if st and "base" in st:                                        # it was opened once: its file and the state it was read at are what the data is now
            adapter.materialize(tab, node)
            st["base"] = copy.deepcopy(node.data[field])
        tab.project.touch(node.id, "geometry")
        tab.project.set_ready(node.id, "geometry", bool(adapter.ready_of(tab, node, None, node.data[field])))
    if not rep.clean:
        tab.note(f"{node.label} {node.title}: {rep.text()}")
    if target == "assembly":
        note_missing(tab, node, model)
    return None


def missing_names(model):
    """{configuration name: [components whose part has it]} of the configurations that the parts of an assembly have and the assembly has not: its table cannot pick them (CFG-18)."""
    if not (hasattr(model, "components") and hasattr(model, "cfg_part_names")):
        return {}
    have = {str(n).casefold() for n in (model.cfg.get("names") or ())}
    out = {}
    for c in model.components:
        if c.get("derived"):
            continue
        for n in model.cfg_part_names(c):
            if str(n).casefold() not in have:
                out.setdefault(str(n), []).append(c.get("name") or c["id"])
    return out


def note_missing(tab, node, model):
    """An assembly whose sheet has no row for a configuration its parts have says so (it used to be silent: the row was just not there)."""
    miss = missing_names(model)
    if miss:
        names = list(miss)
        who = sorted({x for v in miss.values() for x in v})
        tab.note(f"{node.label} {node.title} has no configuration called {', '.join(names[:4])}{' ...' if len(names) > 4 else ''}, which {', '.join(who[:3])} "
                 f"{'has' if len(who) == 1 else 'have'}: add a row of that name to the table it takes from its sheet.")


def relink_part(tab, node, adapter):
    """A wire was made or removed: a part or assembly that no sheet is wired into any more owns its table again (the last values and the declarations stay)."""
    field = _field(node)
    obj = node.data.get(field)
    if not obj or not (obj.get("cfg") or {}).get("src") or sheets_blocks(tab, node):
        return False
    if tab.editor_of(node.id) is not None:
        return False
    obj["cfg"].pop("src", None)                                        # (cfg_link.release, on the block's data)
    st = tab.node_state.get(node.id)
    if st and "base" in st:
        adapter.materialize(tab, node)
        st["base"] = copy.deepcopy(obj)
    tab.project.touch(node.id, "geometry")
    return True


# ---------------------------------------------------------------------------------------------------------------------------- the sheet filled from the part
def populate(tab, sheets_node, part_node, name=None, merge=True, keys=None):
    """The table section of a part is written into a Sheets block from the part's own configurations (a new sheet, or a sheet that lost its table): the same configurations by stable id,
    the same values, and the declaration of every column.  merge=True keeps what is typed in a table that is there already.  A block that is open is written in its window (one undo step
    of the sheet).  -> (ok, text of what was done or went wrong)."""
    try:
        cfg_link, _sb, pl = _modules()
    except ImportError:
        return False, "The Sheets add-on is not available here."
    if sheets_node.kind != "sheets" or part_node.kind not in ("part", "assembly"):
        return False, "A part table goes from a Part block into a Sheets block (an assembly table from an Assembly block)."
    tab.sync_editors(skip={sheets_node.id})
    doc = part_doc(tab, part_node)
    if doc is None:
        return False, f"'{part_node.title}' has nothing in it yet."
    name = name or (part_node.data.get("table") or {}).get("section") or cfg_link.DEFAULT_NAME
    section = cfg_link.make_section(doc, name, keys, unit=length_unit())
    try:
        live = _live_workbook(tab, sheets_node)
        if live is not None:
            blk = pl.write_section(live, section, merge=merge)
        else:
            with _book(tab, sheets_node, make=True) as bk:
                blk = pl.write_section(bk.wb, section, merge=merge)
                _store(tab, sheets_node, bk)
    except pl.PlaceError as ex:
        return False, str(ex)
    choose(part_node, name)
    return True, f"Table '{name}' written in {sheets_node.title} ({blk.sheet}, {len(section['rows'])} configuration(s), {len(section['cols'])} column(s))."


# ---------------------------------------------------------------------------------------------------------------------------- the Sheets window: Data > Part table
_GROUPS = {"g": "Globals", "d": "Sketch dimensions", "f": "Feature values", "s": "Suppress switches"}
_ASM_GROUPS = {"c": "Part configurations", "x": "Suppressed parts", "m": "Suppressed mates"}


class PartSource:
    """What the Sheets window of a block knows about the Part and Assembly blocks its document cell is wired into (Sheets table cell of each).  The window writes into ITS OWN workbook
    (so one undo step of the sheet); this only says which blocks there are, what they hold, and which table each one takes."""

    def __init__(self, tab, node):
        self.tab, self.node = tab, node

    def nodes(self):
        prj = self.tab.project
        out = []
        for k in prj.outgoing(self.node.id, "document"):
            n = prj.nodes.get(k.b)
            if k.b_cell == CELL and n is not None and n.kind in ("part", "assembly") and n not in out:
                out.append(n)
        return out

    def parts(self):
        """[(block id, title)] of the Part and Assembly blocks this sheet is wired into."""
        return [(n.id, n.title) for n in self.nodes()]

    def node_of(self, pid):
        return next((n for n in self.nodes() if n.id == pid), None)

    def noun(self):
        """"assembly" when every block this sheet is wired into is an Assembly, else "part" (the words of the ribbon group)."""
        ns = self.nodes()
        return "assembly" if ns and all(n.kind == "assembly" for n in ns) else "part"

    def kind_of(self, pid):
        n = self.node_of(pid)
        return target_of(n) if n is not None else "part"

    def names(self):
        """The names an equation in a table may use: the globals, named dimensions and functions of every wired part (an assembly's table has no equations)."""
        import cfg_link
        out = set()
        for n in self.nodes():
            if n.kind != "part":
                continue
            doc = part_doc(self.tab, n)
            if doc is not None:
                out |= cfg_link.known_names(doc)
        return out

    def live_choices(self):
        """{column key: the configuration names the part has NOW} of the c: columns of the wired Assembly blocks: what the guide and the red marks of an assembly table check against."""
        out = {}
        for n in self.nodes():
            if n.kind != "assembly":
                continue
            asm = part_doc(self.tab, n)
            if asm is None:
                continue
            for c in asm.components:
                if not c.get("derived"):
                    key = f"c:{c['id']}"
                    mine = out.setdefault(key, [])
                    mine.extend(x for x in asm.cfg_part_names(c) if x not in mine)       # (in the part's own order)
        return out

    def nothing_wired(self):
        return ("No Part or Assembly block is wired to this sheet. In the Workbench, wire this block's Sheets cell into the Sheets table cell of a Part block "
                "(or of an Assembly block, for a table of its own).")

    def chosen(self, pid):
        n = self.node_of(pid)
        return (n.data.get("table") or {}).get("section") if n is not None else None

    def choose(self, pid, name):
        n = self.node_of(pid)
        if n is not None:
            choose(n, name)

    def part_for(self, name, target=None):
        """The id of the block that takes the table called `name`; the only one when just one is wired (of the kind `target`, when given); else None."""
        ns = [n for n in self.nodes() if target is None or target_of(n) == target]
        for n in ns:
            if name and str((n.data.get("table") or {}).get("section") or "").casefold() == str(name).casefold():
                return n.id
        return ns[0].id if len(ns) == 1 else None

    def section(self, pid, name, keys=None):
        """The section of the block as it is now (cfg_link.make_section), or None when it is empty."""
        n = self.node_of(pid)
        doc = part_doc(self.tab, n) if n is not None else None
        if doc is None:
            return None
        import cfg_link
        return cfg_link.make_section(doc, name or cfg_link.DEFAULT_NAME, keys, unit=length_unit())

    def candidates(self, pid, exclude=()):
        """[(key, label, group)] of what the block could put in a table column and the table does not have yet."""
        n = self.node_of(pid)
        doc = part_doc(self.tab, n) if n is not None else None
        if doc is None:
            return []
        import cfg_link
        out = []
        for key, label, _v in doc.cfg_candidates():
            if key in exclude or cfg_link.key_problem(doc, key):
                continue
            if n.kind == "assembly":
                if key.startswith("c:") and len(doc.cfg_part_names(doc.comp(key[2:]))) < 2:
                    continue                                           # a part with one configuration has nothing to pick
                out.append((key, label, _ASM_GROUPS.get(key.split(":", 1)[0], "Other")))
            else:
                out.append((key, label, _GROUPS.get(key.split(":", 1)[0], "Other")))
        return out
