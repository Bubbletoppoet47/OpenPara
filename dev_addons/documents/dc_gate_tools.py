"""
dc_gate_tools.py - what the three tools of the door (dc_gate_specs) do to the Documents tabs that are open, and the controller that opens and shuts the door.

    GATE                      the one controller of the program: GATE.set_access(tab, "off" | "read" | "edit"), GATE.access(tab), GATE.status(), GATE.configure(port=, token_path=, discovery_path=)
                              The server (dc_gate.Gate) runs only while at least one tab is set to read or edit; a tab that closes is taken off.
    snapshot(tab) / render(snap, ...) / edit(tab, snap, edits)     the pieces, for the tests

How a document is addressed.  read_document reads the live page (dc_qt.to_model with `units`, so that every model block is paired with its Qt block or table) and remembers that snapshot with the
tab's version number (DocumentsTab.version: every change of the page moves it on, a typed letter included, and no number is ever used twice; QTextDocument.revision is the undo position and
cannot be used for this).  That number is the "version" the client passes back to edit_document: if the page moved on, the edit is refused ("read it again"), so Claude never edits a page it
has not seen.  The edit itself is checked first (ids, kinds, sizes), then applied by QTextCursors inside ONE edit block (= one undo step; a failure half way is rolled back by undoing that
step), and the touched blocks are shown with a light background for a few seconds (display only, not in the document).
The tools run on the program's main thread (the server's threads hand them over; see Controller.run_on_main).
"""
import os
import threading
import weakref

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument
from PyQt6 import sip
from PyQt6.QtWidgets import QApplication, QTextEdit

import dc_gate as G
import dc_gate_specs as S
import dc_model as M
import dc_qt as Q
import ui_kit
from PyQt6.QtGui import QTextTable

LEVELS = ("off", "read", "edit")
LABELS = {"off": "Off", "read": "Can read", "edit": "Can read and edit"}
MAX_EDIT_CHARS = 1_000_000
FLASH_MS = 8000


class Refuse(Exception):
    """An edit that cannot be applied: the whole call is undone and the reason goes back to the model."""


# ---------------------------------------------------------------------------------------------------- reading
class Snap:
    """The page as the model sees it, at one version of the tab, with the Qt object of every block."""

    def __init__(self, tab):
        self.rev = tab.version
        self.units = []
        self.model = Q.to_model(tab.qdoc, tab.doc, units=self.units)
        self.blocks = self.model["blocks"]
        self.by_id = {b["id"]: (b, u) for b, u in zip(self.blocks, self.units)}


def snapshot(tab):
    """The page as it is now.  While the page has not changed (tab.version, which every change moves on and nothing ever reuses) the same snapshot is given back, so the ids that
    were read stay the ids that an edit is checked against."""
    s = getattr(tab, "_gate_snap", None)
    if s is not None and s.rev == tab.version:
        return s
    s = Snap(tab)
    tab._gate_snap = s
    return s


def kind_label(b):
    k = b["kind"]
    if k == "heading":
        return f"heading {b.get('level', 1)}"
    if k == "list_item":
        return f"list item ({'numbered' if b.get('ordered') else 'bullet'}, depth {b.get('depth', 0)})"
    if k == "figure":
        return "picture (an equation)" if b.get("eq") else "picture"
    if k == "table":
        return "table"
    return k.replace("_", " ")


def render(tab, snap, start=1, max_chars=60000):
    """-> (the text of the document from block number `start`, the number of the first block left out or None)."""
    mode = GATE.access(tab)
    words = M.word_count(snap.model)
    head = (f"Document {GATE.id_of(tab)}: \"{tab.title()}\"  -  version {snap.rev}, {len(snap.blocks)} blocks, {words} words, "
            f"{'has unsaved changes' if tab.is_dirty() else 'saved'}.  Your access: {LABELS.get(mode, mode).lower()}.")
    lines, used, nxt = [head, ""], len(head), None
    for n, b in enumerate(snap.blocks, 1):
        if n < start:
            continue
        if b["kind"] == "table":
            rows = M.block_text(b).split("\n")
            body = f"{n}. [{b['id']}] table {b['rows']} rows x {b['cols']} columns" + (" (the first row is a header)" if b.get("header") else "") + "\n" + \
                   "\n".join(f"     r{i}: " + " | ".join(r.split("\t")).replace("\n", " ") for i, r in enumerate(rows))
        elif b["kind"] in M.TEXT_KINDS:
            body = f"{n}. [{b['id']}] {kind_label(b)}: {M.block_text(b)}"
        elif b["kind"] == "figure":
            body = f"{n}. [{b['id']}] {kind_label(b)}" + (f": {b.get('alt')}" if b.get("alt") else "")
        else:
            body = f"{n}. [{b['id']}] {kind_label(b)}"
        if used + len(body) > max_chars and lines[2:]:
            nxt = n
            break
        lines.append(body)
        used += len(body) + 1
    if nxt:
        lines += ["", f"(Stopped before block {nxt}: call read_document again with start={nxt} to read on.)"]
    elif len(snap.blocks) == 0:
        lines.append("(The document has no blocks.)")
    return "\n".join(lines), nxt


# ---------------------------------------------------------------------------------------------------- editing
TEXT_OK = M.TEXT_KINDS
INSERT_KINDS = ("paragraph", "heading", "title", "caption", "list_item")


def _text_arg(e, key, where, required=True):
    v = e.get(key)
    if v is None:
        if required:
            raise Refuse(f"{where}: '{key}' is missing.")
        return None
    if not isinstance(v, str):
        raise Refuse(f"{where}: '{key}' must be text.")
    if "\n" in v or "\r" in v or "\u2028" in v or "\u2029" in v:
        raise Refuse(f"{where}: '{key}' has a line break. One block holds one paragraph: use one 'insert' edit for each paragraph.")
    return v


def check_edits(snap, edits):
    """The static checks, before anything is touched: the ids exist, the kinds fit, the sizes are sane.  Raises Refuse."""
    if not isinstance(edits, list) or not edits:
        raise Refuse("'edits' must be a list with at least one edit.")
    if len(edits) > 200:
        raise Refuse("At most 200 edits in one call.")
    total, gone = 0, set()
    for i, e in enumerate(edits, 1):
        where = f"Edit {i}"
        if not isinstance(e, dict) or e.get("op") not in S.EDIT_OPS:
            raise Refuse(f"{where}: 'op' must be one of {', '.join(S.EDIT_OPS)}.")
        op = e["op"]
        for k in ("text", "find", "with"):
            if isinstance(e.get(k), str):
                total += len(e[k])
        if total > MAX_EDIT_CHARS:
            raise Refuse("The edits carry more than a million characters.")

        def need(key="block", kinds=None):
            bid = e.get(key)
            if not isinstance(bid, str) or bid not in snap.by_id:
                raise Refuse(f"{where}: there is no block '{bid}' in the version you read (ids come from read_document).")
            if bid in gone:
                raise Refuse(f"{where}: block {bid} was deleted by an earlier edit of this call.")
            b = snap.by_id[bid][0]
            if kinds is not None and b["kind"] not in kinds:
                raise Refuse(f"{where}: block {bid} is a {kind_label(b)}, and '{op}' works on {'/'.join(kinds)}.")
            return b
        if op == "set_text":
            need(kinds=TEXT_OK)
            _text_arg(e, "text", where)
        elif op == "replace":
            if not isinstance(e.get("find"), str) or not e["find"]:
                raise Refuse(f"{where}: 'find' must be some text.")
            _text_arg(e, "find", where)
            _text_arg(e, "with", where)
            if e.get("block") is not None:
                need()
        elif op == "insert":
            if e.get("after") != "start":
                need("after")
            if e.get("kind") not in INSERT_KINDS:
                raise Refuse(f"{where}: 'kind' must be one of {', '.join(INSERT_KINDS)}.")
            _text_arg(e, "text", where)
            if e["kind"] == "heading" and not 1 <= int(e.get("level", 1)) <= M.MAX_LEVEL:
                raise Refuse(f"{where}: a heading's level is 1 to {M.MAX_LEVEL}.")
            if e["kind"] == "list_item" and not 0 <= int(e.get("depth", 0)) <= M.MAX_DEPTH:
                raise Refuse(f"{where}: a list item's depth is 0 to {M.MAX_DEPTH}.")
        elif op == "delete":
            b = need(kinds=TEXT_OK + ("figure", "page_break"))
            gone.add(e["block"])
        elif op == "set_cell":
            b = need(kinds=("table",))
            r, c = e.get("row"), e.get("col")
            if not (isinstance(r, int) and isinstance(c, int) and 0 <= r < b["rows"] and 0 <= c < b["cols"]):
                raise Refuse(f"{where}: the table {e['block']} has rows 0..{b['rows'] - 1} and columns 0..{b['cols'] - 1}.")
            _text_arg(e, "text", where)
        elif op == "set_kind":
            need(kinds=TEXT_OK)
            if e.get("kind") not in INSERT_KINDS:
                raise Refuse(f"{where}: 'kind' must be one of {', '.join(INSERT_KINDS)}.")
            if e["kind"] == "heading" and not 1 <= int(e.get("level", 1)) <= M.MAX_LEVEL:
                raise Refuse(f"{where}: a heading's level is 1 to {M.MAX_LEVEL}.")


def _first_format(block):
    it = block.begin()
    while not it.atEnd():
        f = it.fragment()
        if f.isValid():
            return f.charFormat()
        it += 1
    return block.charFormat()


def _live(block, where):
    if not block.isValid():
        raise Refuse(f"{where}: the block is gone.")
    return block


def _hits(qdoc, find, pos0, pos1, match_case):
    flags = QTextDocument.FindFlag.FindCaseSensitively if match_case else QTextDocument.FindFlag(0)
    out, cur = [], QTextCursor(qdoc)
    cur.setPosition(pos0)
    while True:
        cur = qdoc.find(find, cur, flags)
        if cur.isNull() or cur.selectionEnd() > pos1:
            break
        out.append(QTextCursor(cur))
        nxt = QTextCursor(qdoc)
        nxt.setPosition(cur.selectionEnd())
        cur = nxt
    return out


def _apply_set_text(tab, snap, e, where, touched):
    block = _live(snap.by_id[e["block"]][1], where)
    fmt = _first_format(block)
    c = QTextCursor(block)
    c.movePosition(QTextCursor.MoveOperation.StartOfBlock)
    c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
    if e["text"]:
        c.insertText(e["text"], fmt)
    else:
        c.removeSelectedText()
    touched.append(QTextCursor(block))


def _apply_replace(tab, snap, e, where, touched):
    qdoc = tab.qdoc
    if e.get("block") is not None:
        block = _live(snap.by_id[e["block"]][1], where)
        pos0, pos1, scope = block.position(), block.position() + block.length() - 1, f"block {e['block']}"
    else:
        pos0, pos1, scope = 0, qdoc.characterCount() - 1, "the document"
    hits = _hits(qdoc, e["find"], pos0, pos1, e.get("match_case", True) is not False)
    if not hits:
        raise Refuse(f"{where}: '{e['find']}' is not in {scope}.")
    if len(hits) > 1 and not e.get("all"):
        raise Refuse(f"{where}: '{e['find']}' occurs {len(hits)} times in {scope}. Name the block, make the text longer so that it is unique, or set all=true.")
    for h in reversed(hits):
        probe = QTextCursor(qdoc)
        probe.setPosition(h.selectionStart() + 1)
        fmt = probe.charFormat()
        h.insertText(e["with"], fmt) if e["with"] else h.removeSelectedText()
        touched.append(QTextCursor(h))


def _apply_insert(tab, snap, e, where, touched):
    qdoc = tab.qdoc
    kind, level, text = e["kind"], int(e.get("level", 1)), e["text"]
    st = Q.style_of(kind, level)
    spec = {"kind": kind, "level": level, "id": M.next_id(tab.doc)}      # (stamped, so that the block keeps this id when the page is read again)
    bf = Q.block_format(spec, st)
    cf = Q.char_format({"text": text}, st)
    after = e["after"]
    prev = None                                                     # the block the new one follows (a list item continues its list)
    if after == "start":
        first = qdoc.begin()
        c = QTextCursor(first)
        old_bf, old_cf = first.blockFormat(), first.charFormat()
        c.insertText(text, cf)                                      # (Qt splits to the RIGHT: the new text goes first, then the old block's format is given back to the old text)
        c.insertBlock(old_bf, old_cf)
        newb = qdoc.begin()
        QTextCursor(newb).setBlockFormat(bf)
    else:
        unit = snap.by_id[after][1]
        if isinstance(unit, QTextTable):
            pos = unit.lastPosition() + 1
            nb = qdoc.findBlock(pos)
            if nb.isValid() and nb.text() == "" and not nb.next().isValid():
                c = QTextCursor(nb)                                  # the empty block that Qt keeps after a table at the end: it becomes the new block
                c.setBlockFormat(bf)
                c.insertText(text, cf)
            else:
                start = nb.position()
                c = QTextCursor(nb)
                old_bf, old_cf = nb.blockFormat(), nb.charFormat()
                c.insertText(text, cf)
                c.insertBlock(old_bf, old_cf)
                QTextCursor(qdoc.findBlock(start)).setBlockFormat(bf)
            newb = qdoc.findBlock(pos)
        else:
            block = _live(unit, where)
            prev = block
            c = QTextCursor(block)
            c.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            c.insertBlock(bf, cf)
            c.insertText(text, cf)
            newb = c.block()
    if kind == "list_item":
        from PyQt6.QtGui import QTextListFormat
        ordered, depth = bool(e.get("ordered", False)), int(e.get("depth", 0))
        lst = prev.textList() if prev is not None and prev.isValid() else None
        if lst is not None and lst.format().indent() == depth + 1 and (lst.format().style() in Q.ORDERED_STYLES) == ordered:
            lst.add(newb)
        else:
            lf = QTextListFormat()
            lf.setStyle(QTextListFormat.Style.ListDecimal if ordered else QTextListFormat.Style.ListDisc)
            lf.setIndent(depth + 1)
            QTextCursor(newb).createList(lf)
    touched.append(QTextCursor(newb))


def _apply_delete(tab, snap, e, where, touched):
    block = _live(snap.by_id[e["block"]][1], where)
    nxt, prv = block.next(), block.previous()
    after_table_end = not nxt.isValid() and prv.isValid() and QTextCursor(prv).currentTable() is not None
    if not after_table_end and ((nxt.isValid() and QTextCursor(nxt).currentTable() is not None) or (prv.isValid() and QTextCursor(prv).currentTable() is not None)):
        raise Refuse(f"{where}: block {e['block']} sits next to a table, and Qt must keep a block there; empty it with set_text instead.")
    lst = block.textList()
    if lst is not None:
        lst.remove(block)
    c = QTextCursor(block)
    if not nxt.isValid() and prv.isValid() and QTextCursor(prv).currentTable() is not None:
        c.movePosition(QTextCursor.MoveOperation.StartOfBlock)             # the last block, right after a table: Qt must keep one there, so it is emptied and given back the plain format
        c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)       # that the model reads as "nothing here"
        c.removeSelectedText()
        c.setBlockFormat(QTextBlockFormat())
        c.setBlockCharFormat(QTextCharFormat())
        touched.append(None)
        return
    if nxt.isValid():
        c.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        c.movePosition(QTextCursor.MoveOperation.NextBlock, QTextCursor.MoveMode.KeepAnchor)
        c.removeSelectedText()
    elif prv.isValid():
        c.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        c.movePosition(QTextCursor.MoveOperation.PreviousCharacter, QTextCursor.MoveMode.KeepAnchor)
        c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        c.removeSelectedText()
    else:
        c.select(QTextCursor.SelectionType.BlockUnderCursor)
        c.removeSelectedText()
    touched.append(None)


def _apply_set_cell(tab, snap, e, where, touched):
    table = snap.by_id[e["block"]][1]
    cell = table.cellAt(e["row"], e["col"])
    if not cell.isValid():
        raise Refuse(f"{where}: the cell is gone.")
    first, last = cell.firstCursorPosition(), cell.lastCursorPosition()
    fmt = _first_format(first.block())
    if table.format().property(Q.P_HEADER) and e["row"] == 0:
        from PyQt6.QtGui import QFont
        fmt.setFontWeight(QFont.Weight.Bold)
    c = QTextCursor(tab.qdoc)
    c.setPosition(first.position())
    c.setPosition(last.position(), QTextCursor.MoveMode.KeepAnchor)
    c.insertText(e["text"], fmt) if e["text"] else c.removeSelectedText()
    touched.append(QTextCursor(first))


def _apply_set_kind(tab, snap, e, where, touched):
    block = _live(snap.by_id[e["block"]][1], where)
    kind, level = e["kind"], int(e.get("level", 1))
    now, _ = Q.kind_of_block(block)
    if kind == "list_item":
        if now != "list_item":
            Q.toggle_list(QTextCursor(block), bool(e.get("ordered", False)))
    else:
        if now == "list_item":
            Q.toggle_list(QTextCursor(block), Q.list_kind(QTextCursor(block)) == "number")
        Q.apply_style(QTextCursor(block), kind, level)
    touched.append(QTextCursor(block))


APPLY = {"set_text": _apply_set_text, "replace": _apply_replace, "insert": _apply_insert, "delete": _apply_delete, "set_cell": _apply_set_cell, "set_kind": _apply_set_kind}


def edit(tab, snap, edits):
    """Applies the edits as one undo step.  -> [touched QTextCursors (None for a deleted block)].  Raises Refuse (and leaves the page as it was)."""
    try:
        check_edits(snap, edits)
    except (TypeError, ValueError, AttributeError, KeyError) as ex:
        raise Refuse(f"The edits are not in the right shape ({type(ex).__name__}: {ex}).")
    qdoc = tab.qdoc
    touched = []
    guard = QTextCursor(qdoc)
    steps = qdoc.availableUndoSteps()                               # (an edit block that changed nothing still says "contents changed", so the undo steps are counted, not the signals)
    guard.beginEditBlock()
    try:
        for i, e in enumerate(edits, 1):
            APPLY[e["op"]](tab, snap, e, f"Edit {i}", touched)
    except Exception as ex:                                         # noqa: BLE001
        guard.endEditBlock()
        if qdoc.availableUndoSteps() > steps:
            qdoc.undo()
            qdoc.clearUndoRedoStacks(QTextDocument.Stacks.RedoStack)
        if isinstance(ex, Refuse):
            raise
        raise Refuse(f"An edit could not be applied ({type(ex).__name__}: {ex}); nothing was changed.")
    guard.endEditBlock()
    return touched


# ---------------------------------------------------------------------------------------------------- the tools
class DocTools:
    instructions = S.INSTRUCTIONS

    def __init__(self, ctl):
        self.ctl = ctl

    def specs(self):
        return S.TOOLS

    def call(self, name, args):
        if name == "list_documents":
            return self.list_documents()
        if name == "read_document":
            return self.read_document(args)
        if name == "edit_document":
            return self.edit_document(args)
        raise G.ToolError(f"There is no tool called {name!r}.")

    def list_documents(self):
        rows = []
        for did, tab, mode in self.ctl.shared():
            snap = snapshot(tab)
            rows.append({"id": did, "title": tab.title(), "where": self.ctl.where(tab), "blocks": len(snap.blocks), "words": M.word_count(snap.model), "version": snap.rev,
                         "unsaved": bool(tab.is_dirty()), "access": mode})
        if not rows:
            return G.ToolResult("No document is open to you. In OpenPara, open the Claude group of a document's File tab and set its access to 'Can read' or 'Can read and edit'.", {"documents": []})
        lines = [f"{r['id']}: \"{r['title']}\" ({r['where']}), {r['blocks']} blocks, {r['words']} words, version {r['version']}, "
                 f"{'unsaved changes' if r['unsaved'] else 'saved'}, access: {r['access']}" for r in rows]
        return G.ToolResult("\n".join(lines), {"documents": rows})

    def read_document(self, args):
        tab, mode = self.ctl.resolve(args.get("document"))
        start = args.get("start", 1)
        mx = args.get("max_chars", 60000)
        if not isinstance(start, int) or start < 1 or not isinstance(mx, int) or mx < 1000:
            raise G.ToolError("'start' must be a block number (1 or more) and 'max_chars' at least 1000.")
        snap = snapshot(tab)
        text, nxt = render(tab, snap, start, min(mx, 200000))
        self.ctl.note(tab, f"Claude read this document (version {snap.rev}).")
        return G.ToolResult(text, {"document": self.ctl.id_of(tab), "version": snap.rev, "blocks": len(snap.blocks), "next_start": nxt})

    def edit_document(self, args):
        tab, mode = self.ctl.resolve(args.get("document"))
        if mode != "edit":
            raise G.ToolError(f"{self.ctl.id_of(tab)} is open to you for reading only. Ask the person to set it to 'Can read and edit' (File tab, Claude group) in OpenPara.")
        ver = args.get("version")
        snap = getattr(tab, "_gate_snap", None)
        if not isinstance(ver, int):
            raise G.ToolError("'version' must be the version number that read_document gave.")
        if tab.version != ver or snap is None or snap.rev != ver:
            raise G.ToolError(f"The document changed since version {ver} (it is at version {tab.version} now: the person is typing, or it was changed in OpenPara). "
                              "Nothing was changed. Read it again with read_document and make the edits from that.")
        try:
            touched = edit(tab, snap, args.get("edits"))
        except Refuse as ex:
            if tab.version != ver:
                raise G.ToolError(f"{ex} Nothing was changed (the edits that had been made were undone). Read the document again before the next edit.")
            raise G.ToolError(f"{ex} Nothing was changed.")
        new = snapshot(tab)
        pos = {}
        for b, u in zip(new.blocks, new.units):
            pos[u.firstPosition() if isinstance(u, QTextTable) else u.position()] = b["id"]
        ids = []
        for c in touched:
            if c is None:
                continue
            blk = c.block()
            t = c.currentTable()
            key = t.firstPosition() if t is not None and t.format().property(Q.P_KIND) == "table" and t.firstPosition() in pos else blk.position()
            if key in pos and pos[key] not in ids:
                ids.append(pos[key])
        self.ctl.flash(tab, new, ids)
        n = len(args["edits"])
        deleted = sum(1 for c in touched if c is None)
        self.ctl.note(tab, f"Claude made {n} change{'s' if n != 1 else ''} to this document (one undo step: Ctrl+Z takes them all back).", warn=True)
        msg = (f"Applied {n} edit{'s' if n != 1 else ''} as one undo step. The document is now at version {new.rev} and has {len(new.blocks)} blocks."
               + (f" Blocks changed or added: {', '.join(ids)}." if ids else "") + (f" {deleted} block{'s' if deleted != 1 else ''} removed." if deleted else "")
               + " The version changed: read the document again before the next edit.")
        return G.ToolResult(msg, {"version": new.rev, "blocks": len(new.blocks), "touched": ids, "deleted": deleted})


# ---------------------------------------------------------------------------------------------------- the controller
class _Main(QObject):
    """Lives in the main thread: the server's threads send it a job, it runs the job there."""
    job = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.job.connect(self.run)

    @pyqtSlot(object)
    def run(self, fn):
        fn()


class Controller:
    def __init__(self):
        self.tabs = {}                                              # id -> [weakref to the tab, level]
        self.counter = 0
        self.gate = None
        self.main = None
        self.port = G.DEFAULT_PORT
        self.token_path = None
        self.discovery_path = None
        self.token = None
        self.tools = DocTools(self)
        self.flashing = {}

    # ---------------------------------------------------------------------------------------- setup
    def configure(self, port=None, token_path=None, discovery_path=None):
        if port is not None:
            self.port = port
        if token_path is not None:
            self.token_path, self.token = token_path, None
        if discovery_path is not None:
            self.discovery_path = discovery_path

    def paths(self):
        if self.token_path is None or self.discovery_path is None:
            import paths
            self.token_path = self.token_path or paths.user_file("documents_gate.json", seed=False)
            self.discovery_path = self.discovery_path or paths.user_file("documents_gate_live.json", seed=False)
        return self.token_path, self.discovery_path

    def get_token(self):
        tp, _ = self.paths()
        if self.token is None:
            self.token = G.load_token(tp)
        return self.token

    def new_token(self):
        """A new secret: every client that had the old one is shut out (a running door takes the new one at once)."""
        tp, _ = self.paths()
        self.token = G.new_token(tp)
        if self.gate is not None:
            self.gate.token = self.token
            G.write_discovery(self.discovery_path, self.gate.url, self.token)
        return self.token

    # ---------------------------------------------------------------------------------------- who is open
    def id_of(self, tab):
        for did, (ref, _lv) in self.tabs.items():
            if ref() is tab:
                return did
        return ""

    def access(self, tab):
        for did, (ref, lv) in self.tabs.items():
            if ref() is tab:
                return lv
        return "off"

    def shared(self):
        """[(id, tab, level)] of the tabs that are open to Claude (a tab that has been deleted is forgotten)."""
        out = []
        for did in list(self.tabs):
            ref, lv = self.tabs[did]
            t = ref()
            if t is None or sip.isdeleted(t):
                del self.tabs[did]
                continue
            out.append((did, t, lv))
        return out

    def forget(self, *_args):
        """A tab that is deleted (without being shut first) leaves the door; the door shuts with the last one."""
        self.shared()
        self.reconcile()

    def resolve(self, did):
        for d, t, lv in self.shared():
            if d == did:
                return t, lv
        known = ", ".join(d for d, _t, _l in self.shared()) or "none"
        raise G.ToolError(f"There is no document '{did}' open to you (open to you now: {known}). list_documents shows them.")

    def where(self, tab):
        bf = getattr(tab, "block_file", None)
        if bf:
            return f"the block '{os.path.splitext(os.path.basename(bf))[0]}' of a Workbench project"
        return os.path.basename(tab.path) if tab.path else "not saved yet"

    def set_access(self, tab, level):
        if level not in LEVELS:
            raise ValueError(level)
        did = self.id_of(tab)
        if level == "off":
            if did:
                del self.tabs[did]
                tab._gate_snap = None
            self.clear_flash(tab)
        else:
            if not did:
                self.counter += 1
                did = f"doc{self.counter}"
            self.tabs[did] = [weakref.ref(tab), level]
            if not getattr(tab, "_gate_hooked", False):
                tab._gate_hooked = True
                tab.destroyed.connect(self.forget)
        self.reconcile()
        return level

    def status(self):
        n = len(self.shared())
        return {"running": self.gate is not None and self.gate.running(), "url": self.gate.url if self.gate else "", "documents": n,
                "calls": self.gate.calls if self.gate else 0}

    # ---------------------------------------------------------------------------------------- the door
    def reconcile(self):
        """The door is open exactly while a document is open to Claude."""
        want = bool(self.shared())
        if want and self.gate is None:
            self.start()
        elif not want and self.gate is not None:
            self.stop()

    def start(self):
        if self.main is None:
            self.main = _Main()
        g = G.Gate(self.tools, self.get_token(), self.port, self.run_on_main)
        g.start()
        self.gate = g
        G.write_discovery(self.paths()[1], g.url, g.token)

    def stop(self):
        g, self.gate = self.gate, None
        if g is not None:
            g.stop()
        G.remove_discovery(self.paths()[1])

    def shutdown(self):
        for did in list(self.tabs):
            ref, _ = self.tabs.pop(did)
        self.stop()

    def run_on_main(self, fn):
        """Runs fn in the main thread (the caller waits).  TimeoutError when the program does not get to it (a dialog is open, or it is busy)."""
        if threading.current_thread() is threading.main_thread():
            fn()
            return
        done, box = threading.Event(), {}

        def job():
            if box.get("abandoned"):
                return
            try:
                if QApplication.activeModalWidget() is not None:
                    box["busy"] = True
                else:
                    fn()
            finally:
                done.set()
        self.main.job.emit(job)
        if not done.wait(G.CALL_SECONDS):
            box["abandoned"] = True
            raise TimeoutError()
        if box.get("busy"):
            raise TimeoutError()

    # ---------------------------------------------------------------------------------------- what the person sees
    def note(self, tab, text, warn=False):
        try:
            tab.status.say(text, "warn" if warn else "good")
        except Exception:                                           # noqa: BLE001
            pass

    def flash(self, tab, snap, ids):
        """The touched blocks get a light background for a few seconds: display only, nothing in the document."""
        col = QColor(ui_kit.ACCENT)
        col.setAlpha(46)
        sels = []
        for bid in ids:
            u = snap.by_id[bid][1]
            c = QTextCursor(tab.qdoc)
            if isinstance(u, QTextTable):
                c.setPosition(u.firstPosition())
                c.setPosition(u.lastPosition(), QTextCursor.MoveMode.KeepAnchor)
            else:
                c.setPosition(u.position())
                c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            s = QTextEdit.ExtraSelection()
            s.cursor = c
            s.format.setBackground(col)
            sels.append(s)
        tab.edit.setExtraSelections(sels)
        t = self.flashing.get(id(tab))
        if t is None:
            t = QTimer()
            t.setSingleShot(True)
            self.flashing[id(tab)] = t
        try:
            t.timeout.disconnect()
        except TypeError:
            pass
        ref = weakref.ref(tab)
        t.timeout.connect(lambda: self.clear_flash(ref()))
        t.start(FLASH_MS)

    def clear_flash(self, tab):
        if tab is None:
            return
        t = self.flashing.pop(id(tab), None)
        if t is not None:
            t.stop()
        try:
            tab.edit.setExtraSelections([])
        except RuntimeError:                                        # (the tab is gone)
            pass


GATE = Controller()
