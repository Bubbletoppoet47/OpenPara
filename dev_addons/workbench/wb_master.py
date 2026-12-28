"""wb_master.py - the MASTER of a Sheets block: configuration NAMES only, and a tab of its own for the START and the END of the chain downstream of it (CFG-12, CFG-16).  No window in it: the
Sheets block's context menu, the Part / Assembly "Sheets table" cell (wb_partsheet.pull) and the tests call it.

    A Sheets block at the head of a chain holds a sheet called "Master": a table of names (Name | Sent as).  "Analyze network" walks the wires downstream of the block, finds the Part and
    Assembly blocks there, and gives every Part that starts a chain and EVERY Assembly (the middle ones and the final ones, CFG-18) a TAB of its own, named after the block, that holds the
    block's table section (sh_partlink.py: the part table of a Part, the assembly table of an Assembly: the same tables as before, CFG-7 and CFG-10), with one row for every name of the Master.
    An assembly's tab has the columns in three groups: the part configuration each component uses (c:), a component suppressed (x:) and a mate suppressed (m:, only the ones that were added).  The Truss,
    Fencing and Chain Generators in between have no table: the names pass straight through them (an assembly follows the configurations of the parts it holds, asm_cfg_follow.py).  The
    block's Sheets table cell is wired to the Sheets block, so the blocks keep taking their tables the way they always did.  Everything that is a value is typed in the block's own tab; the
    Master holds no values, and next to the names it holds the NETWORK: a table, written by Analyze network, of the blocks the Master owns (what each is: start part, middle assembly, final
    assembly) and what each feeds.

    ONE MASTER PER NETWORK (CFG-18).  A network is every Part, Assembly, Truss, Fencing and Chain block that is wired to another (in either direction).  A block takes its names from the one Master
    that has it in its chain, so a Master that would take a block of a network another Master has refuses (Analyze network changes nothing and says which Master), a wire that would join two
    networks that have a Master each is refused (wb_project.why_not_link), and a project that has two Masters in one network says so in Update Project and in the light.

    THE MASTER DECIDES THE NAMES (CFG-19).  Where the tabs of the blocks hold a name the Master has not (the person deleted it in the Master), the person is asked ONCE (settle_gone, by
    Update Project and by Analyze network): REMOVE takes the row of each name out of every tab and each block drops that configuration the next time it takes its table (node.data["master"]["drop"],
    cfg_link.apply(drop=)); RESTORE MASTER puts the names back into the Master.  "Default" is only the name every block starts with: it is renamed or removed like any other (CFG-20); the Master always keeps at
    least one name (when every row was deleted it keeps the first one its tabs have).  Nobody to ask (a test, a script): nothing is changed and a note names the
    names.  Analyze network reads the names of a block into the Master only the first time it reads that block; a name that was removed is not carried back from the block (_section_for(skip=)).
    The Sheets window has the same two commands in Data > Master (MasterSource: Analyze network, Add name); the context menu of the block keeps only Analyze network.

    A name typed in the Master (or added by Add name) is SENT: the next time a block pulls its table every tab gets a row of that name (a copy of the row above it, and in an
    assembly's tab the part configuration of each component is the one of the same name when the part has it or is going to have it), a renamed name is renamed in every tab, and the column
    "Sent as" says what was sent.  Picking a name in the last assembly therefore picks the same-named configuration of every block upstream of it: the rows of the tabs carry the same names.
    The Truss Generator needs no tab: it builds every configuration of the sketch of the part it follows.  The Fencing Generator makes a panel for every configuration of its input and the Chain
    Generator locks its links to a reference part, so both pass the configurations on.

    chain_blocks(tab, sheets)            the Part and Assembly blocks downstream of a Sheets block, upstream first
    chain_roles(tab, sheets)             {block id: "start" | "middle" | "end"} of those blocks: a middle block is an Assembly with a Part or Assembly before it and an Assembly after it
    network_of(prj, ids)                 the ids of the blocks wired together with `ids`
    one_owner_problems(prj)              [what is wrong] where a network has two Masters
    read_chain(tab, sheets, take_over, ask)   the Master, the Network table, a tab for every block, the wires and the chosen sections -> (ok, text)
    sync(tab, sheets)                    the names of the Master reach the tabs (rows added, rows renamed, tab titles follow block titles; names the Master lacks are asked about) -> how many changes
    settle_gone(tab, sheets)             the names the tabs hold and the Master has not: Remove or Restore master, asked once
    add_name(tab, sheets, name)          a name is added to the Master and sent -> (ok, text)
    driven_by(tab, node)                 True when the block takes its table from a Sheets block that has it in its Master
    read_names(wb) / ensure_master(wb, names)   the Master of a workbook (no project needed)
"""
import copy
import re

import wb_partsheet as ps

SHEET = "Master"
DEFINED = "Master_Configurations"
FIRST = 3                                                        # the first row of names (row 1: the title, row 2: what the columns are)
KINDS = ("part", "assembly")


# ---------------------------------------------------------------------------------------------------------------------------- the Master in a workbook
def _master_sheet(wb):
    """The name of the sheet that holds the Master, or None."""
    ref = wb.names.get(DEFINED)
    for s in wb.sheets:
        if ref is None and DEFINED in s.names:
            ref = s.names[DEFINED]
    if ref is None:
        return None
    p = wb.parse_range(str(ref).lstrip("="))
    return p[0] if p else None


def read_names(wb):
    """[{"row", "name", "sent"}] of the names in the Master of a workbook, in the order they are written; None when it has no Master."""
    sh = _master_sheet(wb)
    if sh is None:
        return None
    _cl, _sb, pl = ps._modules()
    mr, _mc = wb.extent(sh)
    out = []
    for r in range(FIRST, mr + 1):
        name = pl._text(wb, sh, r, 1)
        if name:
            out.append({"row": r, "name": name, "sent": pl._text(wb, sh, r, 2)})
    return out


def _mark_sent(wb, sh, row, name):
    _cl, _sb, pl = ps._modules()
    wb.set_raw(sh, row, 2, name)
    wb.set_style(sh, (row, 2, row, 2), fg=pl.GREY)


def ensure_master(wb, names=()):
    """The Master sheet is made when the workbook has none (an empty first sheet is used for it), and every name that is not listed yet (whatever its case) is added.  -> [names added]."""
    _cl, _sb, pl = ps._modules()
    sh = _master_sheet(wb)
    added = []
    wb.begin_group("Master")
    try:
        if sh is None:
            if len(wb.sheets) == 1 and wb.extent(wb.sheets[0].name)[0] == 0:
                wb.rename_sheet(wb.sheets[0].name, SHEET)
                sh = wb.sheets[0].name
            else:
                sh = wb.add_sheet(SHEET, index=0).name
            wb.set_raw(sh, 1, 1, "Master")
            wb.set_raw(sh, 1, 2, "Configurations")
            wb.set_raw(sh, 2, 1, "Name")
            wb.set_raw(sh, 2, 2, "Sent as")
            wb.set_style(sh, (1, 1, 1, 2), bold=True)
            wb.set_style(sh, (2, 1, 2, 2), bold=True, bg=pl.HEAD_FILL)
            wb.set_name(DEFINED, pl._a1(sh, 1, 1, 2, 2))
        have = {x["name"].casefold() for x in read_names(wb) or []}
        last = max([FIRST - 1] + [x["row"] for x in read_names(wb) or []])
        for n in names:
            if n and n.casefold() not in have:
                last += 1
                wb.set_raw(sh, last, 1, n)
                have.add(n.casefold())
                added.append(n)
        if added:
            wb.set_name(DEFINED, pl._a1(sh, 1, 1, last, 2))
    finally:
        wb.end_group()
    return added


# ---------------------------------------------------------------------------------------------------------------------------- the blocks of a chain
def _reg(node):
    return node.data.setdefault("master", {}).setdefault("blocks", {})


def has_master(node):
    return bool((node.data.get("master") or {}).get("blocks"))


def driven_by(tab, node):
    """True when `node` (a Part or Assembly block) takes its table from a Sheets block that has it in its Master."""
    return any(node.id in ((n.data.get("master") or {}).get("blocks") or {}) for n in ps.sheets_blocks(tab, node))


def fill_ids(tab, sheets_node, node, sec, model, target):
    """A row the Master made (no id yet) whose configuration the block already has (an assembly made it to follow its part) gets that configuration's id in the Id column, so a
    rename of the configuration in the block is followed by the row like any other (cfg_link.apply writes the ids of the configurations it makes, not of these)."""
    import cfg_ids
    if not driven_by(tab, node):
        return 0
    cfg = model.cfg
    ids = {}
    for r in sec.get("rows") or []:
        if not r.get("id") and r.get("name") in (cfg.get("names") or ()):
            cid = cfg_ids.id_of(cfg, r["name"])
            if cid:
                ids[r["name"]] = cid
    return ps._write_ids(tab, sheets_node, sec["name"], ids, target) if ids else 0


def renew_upstream(tab, node):
    """The blocks before `node` that are stale (a truss that follows a part whose table just got a new configuration, and the assembly that holds the truss: its table follows the truss) are
    refreshed first, upstream first and as many times as each one makes the next stale, so the parts of `node` hold the configurations its table is about to pick.  The Sheets blocks are left to the sync, the cells that compute (analyses) to Update Project."""
    prj = tab.project
    ids = {n for n in prj.nodes if n != node.id and prj.nodes[n].kind != "sheets" and prj.reaches(n, node.id)}
    done = 0
    for _ in range(6):                                           # a block that was refreshed makes the one after it stale (a part -> a truss -> an assembly with the truss): look again, upstream first
        steps = [st for st in (prj.plan_update(ids) if ids else []) if st["action"] == "refresh"]
        ran = 0
        for st in steps:
            if not tab.run_step(st["node"], st["cell"], "refresh"):
                ran += 1
        done += ran
        if not ran:
            break
    return done


def chain_blocks(tab, sheets_node):
    """The Part and Assembly blocks downstream of a Sheets block (through any wire), upstream first."""
    prj = tab.project
    reach, todo = set(), [sheets_node.id]
    while todo:
        x = todo.pop()
        for k in prj.outgoing(x):
            if k.b not in reach and k.b in prj.nodes:
                reach.add(k.b)
                todo.append(k.b)
    ids = [i for i in prj.nodes if i in reach and prj.nodes[i].kind in KINDS]
    order = {i: n for n, i in enumerate(prj.nodes)}
    up = {i: sum(1 for j in ids if j != i and prj.reaches(j, i)) for i in ids}
    return [prj.nodes[i] for i in sorted(ids, key=lambda i: (up[i], order[i]))]


PASS_THROUGH = {"truss": "sketch", "fence": "source", "chain": "source", "assembly": "parts"}      # a block without a tab of its own -> the cell its configurations come from


def chain_roles(tab, sheets_node, blocks=None):
    """{block id: "start" | "middle" | "end"} for the Part and Assembly blocks downstream of a Sheets block.  START: nothing of the chain comes before it (the first Part or Assembly).  MIDDLE: an
    Assembly with a Part or Assembly before it and an Assembly after it - the names pass straight through it.  END: the rest (the last Assembly)."""
    prj = tab.project
    blocks = chain_blocks(tab, sheets_node) if blocks is None else blocks
    ids = [b.id for b in blocks]
    roles = {}
    for b in blocks:
        before = any(j != b.id and prj.reaches(j, b.id) for j in ids)
        after = any(j != b.id and prj.nodes[j].kind == "assembly" and prj.reaches(b.id, j) for j in ids)
        roles[b.id] = "start" if not before else "middle" if (b.kind == "assembly" and after) else "end"
    return roles


# ---------------------------------------------------------------------------------------------------------------------------- one Master per network (CFG-18)
NET_KINDS = KINDS + ("truss", "fence", "chain")                    # the blocks that make a network: what a Master's names pass through


def network_of(prj, ids):
    """The ids of the blocks that are wired together with any of `ids` (through Part, Assembly, Truss, Fencing and Chain blocks, in either direction): one network."""
    adj = {}
    for k in prj.links:
        a, b = prj.nodes.get(k.a), prj.nodes.get(k.b)
        if a is not None and b is not None and a.kind in NET_KINDS and b.kind in NET_KINDS:
            adj.setdefault(k.a, set()).add(k.b)
            adj.setdefault(k.b, set()).add(k.a)
    seen, todo = set(), [i for i in ids if i in prj.nodes]
    while todo:
        x = todo.pop()
        if x in seen:
            continue
        seen.add(x)
        todo.extend(adj.get(x, ()))
    return seen


def claims(prj, sheets_node):
    """The ids of the blocks a Sheets block has in its Master and is still wired into (a block whose wire was taken away is not its any more)."""
    reg = (sheets_node.data.get("master") or {}).get("blocks") or {}
    return [bid for bid in reg if bid in prj.nodes and any(k.a == sheets_node.id for k in prj.incoming_all(bid, "table"))]


def other_masters(prj, ids, me=None):
    """{Sheets block id: (the Sheets block, [titles of its blocks in the network of `ids`])} of the Masters other than `me` that have a block in that network."""
    net = network_of(prj, ids)
    out = {}
    for s in prj.nodes.values():
        if s.kind != "sheets" or s.id == me:
            continue
        mine = [prj.nodes[b].title for b in claims(prj, s) if b in net]
        if mine:
            out[s.id] = (s, mine)
    return out


def why_not_join(prj, a, b):
    """The reason why a wire from block `a` to block `b` cannot be made because of the Masters (it would join two networks that have a Master each, or give a Master a block of a network
    that has another one), or None.  (wb_project.why_not_link asks.)"""
    na, nb = prj.nodes.get(a), prj.nodes.get(b)
    if na is None or nb is None:
        return None
    if na.kind in NET_KINDS and nb.kind in NET_KINDS:
        net_a, net_b = network_of(prj, [a]), network_of(prj, [b])
        if b in net_a:
            return None                                                # the same network already
        own_a, own_b = other_masters(prj, [a]), other_masters(prj, [b])
        if own_a and own_b and set(own_a) | set(own_b) != set(own_a) & set(own_b):
            ta, tb = ", ".join(f"'{s.title}'" for s, _t in own_a.values()), ", ".join(f"'{s.title}'" for s, _t in own_b.values())
            return (f"'{na.title}' is in the network of the Master {ta} and '{nb.title}' in the network of the Master {tb}: a network has one Master, so these two cannot be wired together. "
                    "Remove one of the Masters first.")
    elif na.kind == "sheets" and nb.kind in NET_KINDS and has_master(na):
        own = other_masters(prj, [b], me=na.id)
        if own:
            s, titles = next(iter(own.values()))
            return f"'{nb.title}' is in a network that has the Master '{s.title}' ({', '.join(titles)}): a network has one Master. Remove '{s.title}' first."
    return None


def one_owner_problems(prj):
    """[a sentence for every pair of Masters that have blocks in one network]; [] when every network has one Master (or none)."""
    masters = [s for s in prj.nodes.values() if s.kind == "sheets" and claims(prj, s)]
    out, done = [], set()
    for s in masters:
        mine = claims(prj, s)
        for tid, (t, titles) in other_masters(prj, mine, me=s.id).items():
            key = frozenset((s.id, tid))
            if key in done:
                continue
            done.add(key)
            out.append(f"Two Masters in one network: '{s.title}' and '{t.title}' (blocks of '{t.title}' in it: {', '.join(titles[:4])}).  A name added in one does not reach the blocks of the other: "
                       f"remove one of the two Masters.")
    return out


def _role_word(b, role, alone=False):
    if role == "start":
        if alone and b.kind == "assembly":                          # an assembly with no Part or Assembly before it or after it in the chain (CFG-20)
            return "Assembly by itself"
        return "Start " + ("part" if b.kind == "part" else "assembly")
    if role == "middle":
        return "Middle assembly"
    return "Final " + ("assembly" if b.kind == "assembly" else "part")


def _feeds(prj, blocks):
    """{block id: [the blocks right after it in the chain]}: the ones it reaches that no other block between reaches too."""
    ids = [b.id for b in blocks]
    out = {}
    for b in blocks:
        after = [j for j in ids if j != b.id and prj.reaches(b.id, j)]
        out[b.id] = [j for j in after if not any(k != j and prj.reaches(k, j) for k in after)]
    return out


def _titles(nodes):
    return ", ".join(n.title for n in nodes)


def network_shape(tab, sheets_node, blocks, roles):
    """What the network after a Sheets block is (CFG-20).  -> (shape, a sentence about it).  The shapes: "part" (a part by itself), "assembly" (an assembly by itself: its rows are the Master's names
    and the parts linked to it keep their own configurations, picked in its columns), "part-assembly" (a part into an assembly), "parts-assembly" (several parts into an assembly), "chain"
    (assemblies in assemblies: the names pass through the middle ones)."""
    prj = tab.project
    starts = [b for b in blocks if roles.get(b.id) == "start"]
    ends = [b for b in blocks if roles.get(b.id) == "end"]
    middles = [b for b in blocks if roles.get(b.id) == "middle"]
    if len(blocks) == 1:
        b = blocks[0]
        if b.kind == "part":
            return "part", f"A part by itself: {b.title} takes the Master's names as its rows."
        held = [prj.nodes[k.a] for k in prj.incoming_all(b.id, "parts") if k.a in prj.nodes and prj.nodes[k.a].kind in NET_KINDS]
        text = f"An assembly by itself: the rows of {b.title} are the Master's names (not the names of its parts)."
        if held:
            text += f" {_titles(held)} {'is' if len(held) == 1 else 'are'} linked to it and keep{'s' if len(held) == 1 else ''} their own configurations: each row picks one in the column of the part."
        return "assembly", text
    parts = [b for b in starts if b.kind == "part"]
    if middles or not parts or any(b.kind != "assembly" for b in ends):
        return "chain", ""
    if len(parts) == 1:
        return "part-assembly", (f"A part into an assembly: {parts[0].title} feeds {_titles(ends)}; each row of {_titles(ends)} picks the configuration of {parts[0].title} that has its name.")
    return "parts-assembly", (f"Several parts into an assembly: {_titles(parts)} feed {_titles(ends)}; each row of {_titles(ends)} picks, in each part's column, the configuration that has its name.")


NETWORK_AT = 4                                                    # the column of the Network table on the Master sheet (D): next to the names (A, B) and a blank column


def write_network(wb, tab, sheets_node, blocks, roles):
    """The Network table: the blocks of the chain, what each is, what it feeds.  Written again every time the chain is read; whatever is in it by hand is replaced.  Left alone (False)
    when the place is taken by something else."""
    _cl, _sb, pl = ps._modules()
    sh = _master_sheet(wb)
    if sh is None:
        return False
    here = pl._text(wb, sh, 1, NETWORK_AT)
    if here and not here.casefold().startswith("network"):
        return False
    prj = tab.project
    feeds = _feeds(prj, blocks)
    mr, _mc = wb.extent(sh)
    if here:
        wb.clear(sh, (1, NETWORK_AT, max(mr, 2 + len(blocks)) + 1, NETWORK_AT + 2), styles=True)
    wb.set_raw(sh, 1, NETWORK_AT, "Network")
    wb.set_raw(sh, 1, NETWORK_AT + 1, "Written by Analyze network")
    for j, head in enumerate(("Block", "Role", "Feeds")):
        wb.set_raw(sh, 2, NETWORK_AT + j, head)
    for i, b in enumerate(blocks):
        r = 3 + i
        wb.set_raw(sh, r, NETWORK_AT, b.title)
        wb.set_raw(sh, r, NETWORK_AT + 1, _role_word(b, roles.get(b.id, "end"), alone=roles.get(b.id) == "start" and not feeds[b.id]))
        wb.set_raw(sh, r, NETWORK_AT + 2, ", ".join(prj.nodes[j].title for j in feeds[b.id]) or "none")
    wb.set_style(sh, (1, NETWORK_AT, 1, NETWORK_AT + 2), bold=True)
    wb.set_style(sh, (2, NETWORK_AT, 2, NETWORK_AT + 2), bold=True, bg=pl.HEAD_FILL)
    sheet = wb.get_sheet(sh)
    for j, width in enumerate((96, 130, 170)):                    # wide enough for "Final assembly" and a list of blocks; a width the person set is left as it is
        if sheet is not None and NETWORK_AT + j not in sheet.col_w:
            sheet.col_w[NETWORK_AT + j] = width
    if blocks:
        wb.set_style(sh, (3, NETWORK_AT + 2, 2 + len(blocks), NETWORK_AT + 2), fg=pl.GREY)
    return True


def _follows(tab, node, ids, depth=0):
    """True when the block has, or will have after its table was pulled, the names of the Master: a block with a tab, or a block that passes them on - a Truss Generator that follows the part
    of one, a Fencing or Chain Generator whose input does, a middle Assembly that holds parts that do."""
    if node is None or depth > 8:
        return False
    if node.id in ids:
        return True
    cell = PASS_THROUGH.get(node.kind)
    if cell is None:
        return False
    return any(_follows(tab, tab.project.nodes.get(k.a), ids, depth + 1) for k in tab.project.incoming_all(node.id, cell))


def _comp_source(tab, X, comp):
    """The block a component of an assembly block follows (the one it was linked to), or None."""
    import asm_model as am
    path = comp.get("path", "")
    ent = ((X.data.get("asm") or {}).get("parts") or {}).get(am.embed_key(path)) if am.is_embedded(path) else None
    lid = (ent or {}).get("link")
    return tab.project.nodes.get(lid) if lid else None


def _comp_has(tab, X, doc, comp, name, ids):
    """True when the part of a component has a configuration called `name`, or will have it (its source is a block that follows the Master)."""
    if name.casefold() in {str(n).casefold() for n in doc.cfg_part_names(comp)}:
        return True
    return _follows(tab, _comp_source(tab, X, comp), ids)


def _new_row(tab, X, doc, cols, base, name, ids):
    """A row for a name the block's tab has not got: a copy of `base`, and for every part configuration column the configuration of that name when the part has it or will have it."""
    vals = copy.deepcopy((base or {}).get("values") or {})
    if doc is not None and hasattr(doc, "comp"):
        for key in cols:
            if key.startswith("c:"):
                comp = doc.comp(key[2:])
                if comp is not None and _comp_has(tab, X, doc, comp, name, ids):
                    vals[key] = name
    return {"id": None, "name": name, "values": vals}


def _section_for(tab, X, title, names, ids, skip=()):
    """The section of a block (its part table or assembly table) with one row for every name of the Master first, then the rows the block has that the Master has not (except the names in
    `skip`: the ones the person removed, which the block still has until it takes its table)."""
    cfg_link, _sb, _pl = ps._modules()
    doc = ps.part_doc(tab, X)
    if doc is None:
        return None
    keys = None
    if cfg_link.is_assembly(doc):
        doc.cfg_capture()
        keys = [k for k in doc.cfg["cols"] if cfg_link.key_problem(doc, k) is None]
        for c in doc.components:                                   # a column for every part that has more than one configuration to pick from
            k = f"c:{c['id']}"
            if not c.get("derived") and k not in keys and (len(list(doc.cfg_part_names(c))) > 1 or _follows(tab, _comp_source(tab, X, c), ids)):
                keys.append(k)
        for c in doc.components:                                   # and a yes / no column for every component: what can be left out is in sight (CFG-18); a mate's column only when it was added
            k = f"x:{c['id']}"
            if not c.get("derived") and k not in keys:
                keys.append(k)
        keys.sort(key=lambda k: "cxm".index(k[0]))                 # the three groups together: picks, components suppressed, mates suppressed (a stable sort keeps each group's order)
    sec = cfg_link.make_section(doc, title, keys, unit=ps.length_unit())
    cols = [c["key"] for c in sec["cols"]]
    by = {r["name"].casefold(): r for r in sec["rows"]}
    base = next((r for r in sec["rows"] if r["id"] == sec.get("active")), sec["rows"][0] if sec["rows"] else None)
    rows = [by.get(n.casefold()) or _new_row(tab, X, doc, cols, base, n, ids) for n in names]
    listed = {n.casefold() for n in names} | {n.casefold() for n in skip}
    sec["rows"] = rows + [r for r in sec["rows"] if r["name"].casefold() not in listed]
    return sec


def _tab_name(wb, title, own=None):
    base = re.sub(r"[\[\]:*?/\\']", "", str(title or "")).strip()[:31].strip() or "Block"
    if own is not None and base.casefold() == own.casefold():
        return own
    return wb.unique_name(base)


def _with_book(tab, n, fn, make=False):
    """Runs fn(workbook) on the workbook of a Sheets block: the open window's (one undo step) or the file the block keeps (stored again when fn says it changed something)."""
    live = ps._live_workbook(tab, n)
    if live is not None:
        return fn(live)
    with ps._book(tab, n, make=make) as bk:
        if bk is None:
            return None
        res = fn(bk.wb)
        if res:
            ps._store(tab, n, bk)
        return res


def _cannot(tab, X):
    import wb_linked as wl
    if ps.part_doc(tab, X) is None:
        return f"{X.title}: nothing in it yet, so there is no tab for it."
    if wl.is_linked_copy(X):
        return f"{X.title}: follows a file made by another project, so a sheet here cannot change it."
    return ""


# ---------------------------------------------------------------------------------------------------------------------------- read the chain
def read_chain(tab, sheets_node, take_over=(), ask=None, ask_names=None):
    """The Master of a Sheets block and a tab for every Part and Assembly block downstream of it; what the blocks take is wired and chosen.  A block that takes its table from another sheet
    keeps it unless it is in `take_over` or ask(block, other sheets block) says yes.  Nothing typed in a tab or in the Master is changed.  -> (ok, what was done in words)."""
    if sheets_node.kind != "sheets":
        return False, "Analyze network is a command of a Sheets block."
    try:
        _cfg, _sb, pl = ps._modules()
    except ImportError:
        return False, "The Sheets add-on is not available here."
    prj = tab.project
    blocks = chain_blocks(tab, sheets_node)
    if not blocks:
        return False, (f"No Part or Assembly block is wired after '{sheets_node.title}': wire its Sheets cell into the Sheets table cell of a Part block first, then analyze the network.")
    own = other_masters(prj, [b.id for b in blocks], me=sheets_node.id)
    if own:                                                        # a network has one Master: nothing is changed
        s, titles = next(iter(own.values()))
        return False, (f"Nothing was changed: '{sheets_node.title}' cannot analyze this network.  {', '.join(titles[:4])} {'is' if len(titles) == 1 else 'are'} already in the network of the Master '{s.title}', "
                       f"and a network has one Master.  Wire the blocks to '{s.title}' instead, or remove '{s.title}' first.")
    tab.sync_editors(skip={sheets_node.id})
    reg = _reg(sheets_node)
    gone = settle_gone(tab, sheets_node, ask_names) if reg else {"text": ""}     # (CFG-19) names the tabs hold and the Master does not have: asked before anything is written
    roles = chain_roles(tab, sheets_node, blocks)
    use, notes = [], []
    for X in blocks:
        why = _cannot(tab, X)
        if why:
            notes.append(why)
            continue
        other = [k for k in prj.incoming_all(X.id, "table") if k.a != sheets_node.id]
        if other:
            src = prj.nodes.get(other[0].a)
            if X.id in take_over or (ask is not None and ask(X, src)):
                pass
            else:
                notes.append(f"{X.title}: takes its table from {src.title if src else 'another sheet'}; left as it was.")
                continue
        use.append((X, other))
    if not use:
        return False, "Nothing was done. " + " ".join(notes)
    ids = {X.id for X, _o in use} | set(reg)
    out = {"tabs": [], "rows": 0, "names": []}

    def work(wb):
        if reg:                                                    # a name typed over in the Master and not sent yet is renamed in the tabs first, or the tabs would get the new name as one more row
            _send_renames(tab, wb, reg, ids)
        names = [m["name"] for m in read_names(wb) or []]
        if not names and reg:                                      # a Master is never empty (CFG-20)
            first = _first_name(wb, reg)
            if first:
                names.append(first)
        have = {n.casefold() for n in names}
        for X, _o in use:                                          # the names a block has already are names of the Master the first time it is read; after that the Master decides (CFG-19)
            if X.id in reg:
                continue
            doc = ps.part_doc(tab, X)
            doc.cfg_capture()
            for n in doc.cfg["names"]:
                if n.casefold() not in have:
                    names.append(n)
                    have.add(n.casefold())
        added = ensure_master(wb, names)
        out["names"] = added
        sh = _master_sheet(wb)
        for X, _o in use:
            ent = reg.get(X.id) or {}
            sheet = ent.get("sheet") if ent.get("sheet") and wb.get_sheet(ent["sheet"]) is not None else None
            title = ent.get("section") if sheet else None
            if sheet is None:
                sheet = _tab_name(wb, X.title)
                title = sheet
            sec = _section_for(tab, X, title, names, ids, skip=drops_for([sheets_node], X))
            old = pl.read_section(wb, pl.defined_name(title, sec.get("target") or "part"))
            n_before = len(old["rows"]) if old else 0
            if wb.get_sheet(sheet) is None:
                wb.add_sheet(sheet)
                out["tabs"].append(X.title)
            blk = pl.write_section(wb, sec, sheet=sheet, at=(1, 1), merge=True, label="Master: the tab of " + X.title)
            out["rows"] += max(0, len(pl.read_section(wb, blk.defined)["rows"]) - n_before)
            reg[X.id] = {"sheet": blk.sheet, "section": sec["name"], "defined": blk.defined, "name": X.title}
        for m in read_names(wb) or []:
            if not m["sent"]:
                _mark_sent(wb, sh, m["row"], m["name"])
        write_network(wb, tab, sheets_node, blocks, roles)
        return True
    ok = _with_book(tab, sheets_node, work, make=True)
    if not ok:
        return False, "The sheet could not be read."
    wired = []
    for X, other in use:
        for k in other:
            tab.scene.remove_link(k)
        if not any(k.a == sheets_node.id for k in prj.incoming_all(X.id, "table")):
            why = prj.why_not_link(sheets_node.id, "document", X.id, "table")
            if why:
                notes.append(f"{X.title}: not wired ({why})")
            elif tab.scene.make_link(sheets_node.id, "document", X.id, "table") is not None:
                wired.append(X.title)
        ps.choose(X, reg[X.id]["section"])
    parts = []
    if out["tabs"]:
        parts.append("tabs made for " + ", ".join(out["tabs"]))
    if out["names"]:
        parts.append("names in the Master: " + ", ".join(out["names"]))
    if out["rows"]:
        parts.append(f"{out['rows']} row(s) added to the tabs")
    if wired:
        parts.append("wired into " + ", ".join(wired))
    text = f"{sheets_node.title}: " + ("; ".join(parts) if parts else "the tabs were already up to date") + ". Update Project sends the tables to the blocks."
    order = {"start": 0, "middle": 1, "end": 2}
    shown = sorted(((roles[b.id], b.title) for b in blocks), key=lambda rt: order[rt[0]])
    if len(blocks) > 1:
        text += " The chain: " + ", ".join(f"{'final' if r == 'end' else r} {t}" for r, t in shown) + "."
    _shape, said = network_shape(tab, sheets_node, blocks, roles)
    if said:
        text += " " + said
    if gone["text"]:
        notes.insert(0, gone["text"])
    return True, (text + " " + " ".join(notes)).strip()


# ---------------------------------------------------------------------------------------------------------------------------- sending the names
def _block_of(wb, ent):
    _cl, _sb, pl = ps._modules()
    return pl.find_sections(wb).get(ent.get("defined"))


def _rename_row(wb, ent, old, new):
    _cl, _sb, pl = ps._modules()
    b = _block_of(wb, ent)
    lay = pl._layout(wb, b) if b is not None else None
    if lay is None:
        return 0
    _head, first = lay
    for r in range(first, b.r2 + 1):
        if pl._text(wb, b.sheet, r, b.c1 + 1) == old:
            wb.set_input(b.sheet, r, b.c1 + 1, new)
            return 1
    return 0


def _rename_values(tab, wb, node, ent, old, new, ids):
    """In an assembly's tab the part configuration cells that name the old name (of a component that follows the Master) name the new one."""
    _cl, _sb, pl = ps._modules()
    b = _block_of(wb, ent)
    lay = pl._layout(wb, b) if b is not None else None
    doc = ps.part_doc(tab, node) if node is not None else None
    if lay is None or doc is None or not hasattr(doc, "comp"):
        return 0
    head, first = lay
    n = 0
    for c, key in pl._columns(wb, b, head)[0]:
        comp = doc.comp(key[2:]) if key.startswith("c:") else None
        if comp is None or not _follows(tab, _comp_source(tab, node, comp), ids):
            continue
        for r in range(first, b.r2 + 1):
            if pl._text(wb, b.sheet, r, c) == old:
                wb.set_input(b.sheet, r, c, new)
                n += 1
    return n


def _follow_title(tab, wb, node, ent):
    """The tab and the table of a block that was renamed take its new title.  -> 1 when something changed."""
    _cl, _sb, pl = ps._modules()
    if node.title == ent.get("name"):
        return 0
    b = _block_of(wb, ent)
    if b is None:
        ent["name"] = node.title
        return 0
    new = _tab_name(wb, node.title, own=ent["sheet"])
    if new != ent["sheet"] and not wb.rename_sheet(ent["sheet"], new):
        return 0
    b = _block_of(wb, ent) or b
    target = pl.target_of(b.defined)
    dn = pl.defined_name(new, target)
    ref = wb.names.get(b.defined) or next((s.names[b.defined] for s in wb.sheets if b.defined in s.names), None)
    wb.set_input(b.sheet, b.r1, b.c1 + 1, new)
    if dn != b.defined and ref is not None:
        wb.delete_name(b.defined)
        wb.set_name(dn, ref)
    if (node.data.get("table") or {}).get("section") == ent.get("section"):
        ps.choose(node, new)
    ent.update(sheet=new, section=new, defined=dn, name=node.title)
    return 1


def _add_rows(tab, wb, node, ent, names, ids):
    """The names the block's tab has no row for get one: a copy of the last row (for a part configuration column the one of the same name when the part has it or will have it)."""
    _cl, _sb, pl = ps._modules()
    sec = pl.read_section(wb, ent.get("defined") or ent.get("section"))
    if sec is None:
        return 0
    have = {r["name"].casefold() for r in sec["rows"]}
    missing = [n for n in names if n.casefold() not in have]
    if not missing:
        return 0
    doc = ps.part_doc(tab, node)
    cols = [c["key"] for c in sec["cols"]]
    base = sec["rows"][-1] if sec["rows"] else None
    rows = [_new_row(tab, node, doc, cols, base, n, ids) for n in missing]
    pl.write_section(wb, dict(sec, rows=rows), merge=True, label="Master: new rows")
    return len(missing)


def _tab_names(wb, ent):
    """The names of the rows of the tab of one block."""
    _cl, _sb, pl = ps._modules()
    sec = pl.read_section(wb, ent.get("defined") or ent.get("section"))
    return [r["name"] for r in (sec or {}).get("rows") or [] if r["name"]]


def _send_renames(tab, wb, reg, ids, names=None):
    """A name typed over in the Master after it was sent (its "Sent as" still says the old one) is renamed in the row of every tab and in the picks that named it.  -> how many were renamed."""
    sh = _master_sheet(wb)
    n = 0
    for m in (read_names(wb) if names is None else names) or []:
        if m["sent"] and m["sent"] != m["name"]:
            for bid, ent in reg.items():
                n += _rename_row(wb, ent, m["sent"], m["name"])
                n += _rename_values(tab, wb, tab.project.nodes.get(bid), ent, m["sent"], m["name"], ids)
            _mark_sent(wb, sh, m["row"], m["name"])
            n += 1
    return n


def _sync_wb(tab, wb, sheets_node):
    reg = (sheets_node.data.get("master") or {}).get("blocks") or {}
    names = read_names(wb)
    if names is None or not reg:
        return 0
    sh = _master_sheet(wb)
    ids = set(reg)
    n = 0
    wb.begin_group("Master: send the names")
    try:
        if not names:                                                # a Master is never empty (CFG-20): every row was deleted, so it keeps the first name its tabs have
            first = _first_name(wb, reg)
            if first:
                n += len(ensure_master(wb, [first]))
                names = read_names(wb)
        for bid, ent in list(reg.items()):
            node = tab.project.nodes.get(bid)
            if node is None:
                reg.pop(bid)                                         # the block was deleted: its tab stays where it is
                continue
            n += _follow_title(tab, wb, node, ent)
        n += _send_renames(tab, wb, reg, ids, names)                 # a name that was changed after it was sent: renamed in every tab
        for bid, ent in reg.items():                                 # a name no tab has a row for: added everywhere
            node = tab.project.nodes.get(bid)
            n += _add_rows(tab, wb, node, ent, [m["name"] for m in read_names(wb)], ids)
        for m in read_names(wb):
            if not m["sent"]:
                _mark_sent(wb, sh, m["row"], m["name"])
                n += 1
    finally:
        wb.end_group()
    return n


# ---------------------------------------------------------------------------------------------------------------------------- names the Master does not have (CFG-19)
def _first_name(wb, reg):
    """The first name any tab of the chain holds (the one the Master keeps when every row of it was deleted), or None."""
    for ent in reg.values():
        for n in _tab_names(wb, ent):
            return n
    return None


def _gone(wb, reg):
    """[(name, [ids of the blocks whose tab holds it])]: the names that the tabs of the blocks hold and the Master has not, in the order of the tabs.  A name that was typed over in the Master
    (its "Sent as" still says the old one) is a rename, not a deletion, and "Default" is a name like any other (CFG-20); an empty Master keeps the first name of its tabs."""
    _cl, _sb, pl = ps._modules()
    names = read_names(wb)
    if names is None:
        return []
    have = {m["name"].casefold() for m in names} | {m["sent"].casefold() for m in names if m["sent"]}
    keep = None if names else (_first_name(wb, reg) or "").casefold()
    out = {}
    for bid, ent in reg.items():
        sec = pl.read_section(wb, ent.get("defined") or ent.get("section"))
        for r in (sec or {}).get("rows") or []:
            n = r["name"]
            if n and n.casefold() not in have and n.casefold() != keep:
                out.setdefault(n.casefold(), (n, []))[1].append(bid)
    return list(out.values())


def ask_gone(tab, sheets_node, gone):
    """The person decides what happens to the names the Master does not have.  -> "remove" | "restore" | None (nobody to ask, as in a test or a script: nothing is changed)."""
    from PyQt6.QtGui import QGuiApplication
    from PyQt6.QtWidgets import QApplication, QMessageBox
    if QApplication.instance() is None or QGuiApplication.platformName() == "offscreen":
        return None
    ids = []
    for _n, bids in gone:
        ids += [b for b in bids if b not in ids]
    titles = [tab.project.nodes[b].title for b in ids if b in tab.project.nodes]
    where = ", ".join(titles[:-1]) + (" and " if len(titles) > 1 else "") + titles[-1] if titles else "the tabs"
    text = (f"The Master does not have: {', '.join(n for n, _b in gone)}.\n\nRemove them from {where}? The row of each name in those tabs goes with it, with the values typed there, "
            "and the parts and assemblies lose those configurations.")
    if ps._live_workbook(tab, sheets_node) is not None:
        text += "\n\nUndo in the sheet window brings the rows back."
    box = QMessageBox(QMessageBox.Icon.Question, "Remove names", text, parent=tab)
    rm = box.addButton("Remove", QMessageBox.ButtonRole.AcceptRole)
    rs = box.addButton("Restore master", QMessageBox.ButtonRole.ActionRole)
    box.setDefaultButton(rs)
    box.setEscapeButton(rs)                                      # (closing the box is Restore master: nothing the person typed is lost; the person is not asked a second time)
    box.exec()
    got = box.clickedButton()
    return "remove" if got is rm else "restore" if got is rs else None


def settle_gone(tab, sheets_node, ask=None):
    """The names the tabs hold and the Master does not have: the person is asked once for all of them.  REMOVE: the row of each name leaves every tab, and each block drops that configuration
    when it next takes its table (pull).  RESTORE MASTER: the names go back into the Master (and every tab that lacks one gets its row).  Nobody to ask: nothing is changed.
    -> {"answer": "remove" | "restore" | None, "names": [...], "changes": rows removed or names restored, "text": what to tell the person, "" when there is nothing to say}."""
    out = {"answer": None, "names": [], "changes": 0, "text": ""}
    reg = (sheets_node.data.get("master") or {}).get("blocks") or {}
    if not reg or not has_master(sheets_node):
        return out
    found = []

    def look(wb):
        found.extend(_gone(wb, reg))
        return False
    try:
        _with_book(tab, sheets_node, look)
    except ImportError:
        return out
    said = tab.__dict__.setdefault("_master_gone_said", {})
    if not found:
        said.pop(sheets_node.id, None)
        return out
    names = [n for n, _b in found]
    out["names"] = names
    answer = (ask or ask_gone)(tab, sheets_node, found)
    out["answer"] = answer
    if answer not in ("remove", "restore"):
        key = tuple(sorted(n.casefold() for n in names))
        if said.get(sheets_node.id) != key:                       # said once for the same names, not at every block that takes its table
            said[sheets_node.id] = key
            out["text"] = (f"{sheets_node.title}: the Master does not have {', '.join(names)}; the tabs still do, so nothing was removed.  Analyze network asks what to do.")
        return out
    said.pop(sheets_node.id, None)
    _cl, _sb, pl = ps._modules()

    def work(wb):
        if answer == "restore":
            return len(ensure_master(wb, names))
        wb.begin_group("Master: remove names")
        try:
            return sum(pl.delete_rows(wb, ent.get("defined") or ent.get("section"), names) for ent in reg.values())
        finally:
            wb.end_group()
    n = _with_book(tab, sheets_node, work)
    out["changes"] = n or 0
    if answer == "remove":
        drop = sheets_node.data.setdefault("master", {}).setdefault("drop", {})
        for bid in reg:
            drop[bid] = sorted(set(drop.get(bid, [])) | set(names))
        out["text"] = f"{sheets_node.title}: removed {', '.join(names)} from the tabs; each block drops them when it takes its table."
    else:
        out["text"] = f"{sheets_node.title}: {', '.join(names)} are in the Master again."
    return out


def source_of(sheets_node, node):
    """What a block's table remembers of the Sheets block it took the table from: the block's title, and "master" when that block's Master has it (the lock tips then say names come from
    the Master and values from the tab)."""
    out = {"block": sheets_node.title}
    if node.id in ((sheets_node.data.get("master") or {}).get("blocks") or {}):
        out["master"] = True
    return out


def drops_for(sheets_nodes, node):
    """The configuration names a Master removed that `node` (a block of its chain) has still to drop when it takes its table."""
    out = set()
    for n in sheets_nodes:
        out |= set((((n.data.get("master") or {}).get("drop") or {}).get(node.id)) or ())
    return sorted(out)


def drop_done(sheets_nodes, node):
    """`node` took its table: what the Masters had removed is gone from it."""
    for n in sheets_nodes:
        drop = (n.data.get("master") or {}).get("drop")
        if drop:
            drop.pop(node.id, None)


def sync(tab, sheets_node, ask=None):
    """The names of the Master reach the tabs of the blocks.  -> how many changes were made (0: nothing to send)."""
    if not has_master(sheets_node):
        return 0
    try:
        n = _with_book(tab, sheets_node, lambda wb: _sync_wb(tab, wb, sheets_node)) or 0
        got = settle_gone(tab, sheets_node, ask)
        if got["text"]:
            tab.note(got["text"])
        if got["changes"]:
            n += got["changes"]
            if got["answer"] == "restore":                         # the names are back: the tabs that lacked one get their row
                n += _with_book(tab, sheets_node, lambda wb: _sync_wb(tab, wb, sheets_node)) or 0
        return n
    except ImportError:
        return 0


def after_rename(tab, nid):
    """A block was renamed: its tab and its table follow its title in every Master it is in."""
    n = 0
    for s in list(tab.project.nodes.values()):
        if s.kind == "sheets" and nid in ((s.data.get("master") or {}).get("blocks") or {}):
            n += sync(tab, s)
    return n


def add_name(tab, sheets_node, name):
    """A name is added to the Master (when the Sheets block has none yet, it is made) and sent to the tabs.  -> (ok, text)."""
    name = str(name or "").strip()
    if not name:
        return False, "A configuration needs a name."
    if sheets_node.kind != "sheets":
        return False, "Names are added to the Master of a Sheets block."
    tab.sync_editors(skip={sheets_node.id})
    added = []

    def work(wb):
        added.extend(ensure_master(wb, [name]))
        return True
    if not _with_book(tab, sheets_node, work, make=True):
        return False, "The sheet could not be read."
    if not added:
        return True, f"'{name}' is in the Master already."
    sent = sync(tab, sheets_node)
    return True, f"'{name}' is in the Master of {sheets_node.title}" + (f" and a row of that name is in {len(_reg(sheets_node))} tab(s)." if sent else ".")


# ---------------------------------------------------------------------------------------------------------------------------- the context menu of a Sheets block
def ask_take_over(tab, X, src):
    """The block already takes its table from another sheet: the person decides whether this one takes over."""
    from PyQt6.QtWidgets import QMessageBox
    return QMessageBox.question(tab, "Analyze network", f"'{X.title}' takes its table from '{src.title if src else 'another sheet'}'.\n\nTake it from this sheet instead? (The other sheet stays as it is, "
                                "only the wire and the choice of table change.)") == QMessageBox.StandardButton.Yes


def read_chain_ask(tab, node):
    ok, text = read_chain(tab, node, ask=lambda X, src: ask_take_over(tab, X, src))
    tab.say(text)
    return ok


def add_name_ask(tab, node):
    from PyQt6.QtWidgets import QInputDialog
    name, ok = QInputDialog.getText(tab, "Add configuration name", "Name of the configuration (it is sent to every tab):")
    if ok and name.strip():
        tab.say(add_name(tab, node, name)[1])


class MasterSource:
    """What the Sheets window of a Sheets block asks of the Workbench (Data > Master): Analyze network and Add name.  The window writes into its own workbook, so each is one undo step of the sheet."""

    def __init__(self, tab, node):
        self.tab, self.node = tab, node

    def analyze(self):
        ok, text = read_chain(self.tab, self.node, ask=lambda X, src: ask_take_over(self.tab, X, src))
        self.tab.say(text)
        return ok, text

    def add_name(self, name):
        ok, text = add_name(self.tab, self.node, name)
        self.tab.say(text)
        return ok, text


def menu(tab, m, node):
    """The entry of a Sheets block's context menu: Analyze network (the names are added in the Sheets window, Data > Master)."""
    if node.kind != "sheets":
        return
    m.addSeparator()
    m.addAction("Analyze network", lambda: read_chain_ask(tab, node))
