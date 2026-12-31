"""wb_clip.py - COPY and PASTE of blocks in the Workbench (WB-14).

Ctrl+C or Copy in the right-click menu of a block takes the selected blocks (one or several); Ctrl+V or Paste in the menu of the empty workspace puts independent copies of them on the
schematic of the project that is open: the same one or another Workbench tab of this run.  The clipboard is the program's own (it is not the system clipboard) and it holds what the
blocks held when they were copied: what is open in a block's editor is read back first (sync_editors), so the copy has the latest edit and not the last saved one.

A copy is a block of its own and has NO WIRES, not even the ones its original had.  It keeps what is inside (the part, the assembly, the table, the setup ...), its notes and the
relative places of the blocks of one copy.  What it does not keep:
  - the state of its cells: a pasted block looks at its content as a new block does (a part with a feature is ready), and a cell that computes says update until it is updated;
  - what ties a block to a file: a block that FOLLOWS a file, or that PUBLISHES one, becomes a plain copy (two blocks never write one file, and the copy of a follower is editable);
  - the Master of a Sheets block: it names blocks of the project it was made in, and a network has one Master.

  copy_blocks(tab)               the selected blocks go on the clipboard                    -> how many
  paste_blocks(tab, at=None)     the clipboard is pasted (at a scene point, else where the pointer is, else where the blocks were) -> the nodes made
  has_clip()  count()            what the clipboard holds
"""
import copy
import re
import types

import wb_linked as wl

_CLIP = {"blocks": [], "from": ""}                         # the clipboard of the program: shared by every Workbench tab of this run
_COPY_WORD = " copy"
_TAIL = re.compile(r"^(.*?)(?: copy(?: (\d+))?)$")


def has_clip():
    return bool(_CLIP["blocks"])


def count():
    return len(_CLIP["blocks"])


def clear():
    _CLIP["blocks"] = []
    _CLIP["from"] = ""


def copy_title(title, taken):
    """The name of a pasted block: its own name while no block of the project has it, else 'X copy', 'X copy 2' ... (a copy of a copy is 'X copy 2', not 'X copy copy')."""
    if title not in taken:
        return title
    m = _TAIL.match(title)
    base = m.group(1) if m else title
    t = base + _COPY_WORD
    i = 2
    while t in taken:
        t = f"{base}{_COPY_WORD} {i}"
        i += 1
    return t


def plain_data(kind, data):
    """A deep copy of what a block holds, made plain: -> (data, [what was left behind])."""
    d = copy.deepcopy(data)
    left = []
    ghost = types.SimpleNamespace(kind=kind, data=d)
    followed = isinstance(d.get("src"), dict)
    published = isinstance(d.get("pub"), dict)
    wl.make_plain(ghost)
    if followed:
        left.append("it no longer follows its file")
    if published:
        left.append("it does not publish a file")
    if kind == "sheets" and d.pop("master", None):
        left.append("its Master is not copied (it names the blocks of the first project)")
    return d, left


def _sentence(text):
    """The first letter a capital; the rest as it is (a program word like Master keeps its capital)."""
    return text[:1].upper() + text[1:]


def copy_blocks(tab):
    """The selected blocks go on the clipboard.  -> how many (0 when nothing that can be copied is selected)."""
    ns = tab.selected_nodes()
    if not ns:
        tab.say("Nothing is selected: click a block (or drag a box round several), then copy.")
        return 0
    odd = [n for n in ns if n.spec is None]
    ns = [n for n in ns if n.spec is not None]
    if not ns:
        tab.say("That block is of a kind this program does not know, so it cannot be copied.")
        return 0
    made_order = {nid: i for i, nid in enumerate(tab.project.nodes)}
    ns.sort(key=lambda n: made_order.get(n.id, 0))           # (in the order the blocks were made, not the order they were picked: the letters of the copies follow it)
    tab.sync_editors()                                      # (what is open in an editor goes back into the block first: the copy has the latest edit)
    _CLIP["blocks"] = [{"kind": n.kind, "title": n.title, "pos": list(n.pos), "notes": n.notes, "data": copy.deepcopy(n.data)} for n in ns]
    _CLIP["from"] = getattr(tab.project, "name", "")
    names = ", ".join(f"{n.label} {n.title}" for n in ns[:4]) + (f" and {len(ns) - 4} more" if len(ns) > 4 else "")
    tab.say(f"Copied {names}. Paste puts a copy without wires on the schematic (Ctrl+V, or Paste in the menu of the empty workspace)." + (f" {len(odd)} block(s) of an unknown kind were left out." if odd else ""))
    return len(ns)


def pointer_scene(tab):
    """The scene point under the mouse pointer when it is over the schematic, else None."""
    try:
        from PyQt6.QtGui import QCursor
        v = tab.view
        p = v.viewport().mapFromGlobal(QCursor.pos())
        if v.viewport().rect().contains(p):
            return v.mapToScene(p)
    except Exception:                                      # noqa: BLE001
        pass
    return None


def anchor(tab, blocks, at):
    """Where the top-left of the pasted group goes: `at`, else under the pointer when it is over the schematic, else where the blocks were."""
    if at is None:
        at = pointer_scene(tab)
    if at is not None:
        return at.x(), at.y()
    return min(b["pos"][0] for b in blocks), min(b["pos"][1] for b in blocks)


def paste_blocks(tab, at=None):
    """The blocks on the clipboard are added to the open project as copies with no wires, and selected.  -> the nodes made."""
    blocks = _CLIP["blocks"]
    if not blocks:
        tab.say("There is nothing to paste: copy a block first (select it, then Ctrl+C or Copy in its menu).")
        return []
    ax, ay = anchor(tab, blocks, at)
    x0 = min(b["pos"][0] for b in blocks)
    y0 = min(b["pos"][1] for b in blocks)
    taken = {n.title for n in tab.project.nodes.values()}
    made, left = [], []
    for b in blocks:
        data, gone = plain_data(b["kind"], b["data"])
        title = copy_title(b["title"], taken)
        n = tab.add_block(b["kind"], ax + (b["pos"][0] - x0), ay + (b["pos"][1] - y0), title=title, data=data)
        if n is None:
            continue
        n.notes = b["notes"]
        taken.add(n.title)
        made.append(n)
        for g in gone:
            if g not in left:
                left.append(g)
    if not made:
        return []
    sc = tab.scene
    sc.clearSelection()
    for n in made:
        it = sc.items_by_id.get(n.id)
        if it is not None:
            it.setSelected(True)
    sc.refresh()
    names = ", ".join(f"{n.label} {n.title}" for n in made[:4]) + (f" and {len(made) - 4} more" if len(made) > 4 else "")
    needs = [n for n in made if any(c.role == "import" and c.needs_link for c in n.spec.cells)]
    more = ""
    if needs:
        more = " " + ", ".join(f"{n.label} {n.title}" for n in needs[:3]) + (f" and {len(needs) - 3} more" if len(needs) > 3 else "") + (" takes" if len(needs) == 1 else " take") + " its data from a wire: wire it again."
    tab.say(f"Pasted {names}: a copy of what was copied, with no wires." + (" " + _sentence("; ".join(left)) + "." if left else "") + more)
    return made
