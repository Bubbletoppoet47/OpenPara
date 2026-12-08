"""
dc_gate_tools.py - what the tools of the door (dc_gate_specs) do to the Documents tabs that are open, and the controller that opens and shuts the door.

    GATE                      the one controller of the program: GATE.set_access(tab, "off" | "read" | "edit"), GATE.access(tab), GATE.status(), GATE.configure(port=, token_path=, discovery_path=)
                              The server (dc_gate.Gate) runs only while at least one tab is set to read or edit; a tab that closes is taken off.
                              The door has two kinds of tab: documents (this file) and workbooks (the Sheets add-on, sh_gate.py: it registers itself with GATE.register_kind("workbook", ...) and
                              opens a tab with GATE.set_access(tab, level, "workbook")).  One door, one token, one list_documents.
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
from PyQt6.QtGui import QBrush, QColor, QFont, QFontDatabase, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument, QTextListFormat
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


RUN_FLAGS = ("b", "i", "u", "sup", "sub", "math")
CLIP = 70


def run_tag(r):
    """{b, i, size=14, color=#d6453d}: what a run has beyond plain text, in the names the 'format' edit uses; "" for plain text."""
    bits = [k for k in RUN_FLAGS if r.get(k)]
    for k in ("font", "size", "color", "hl"):
        v = r.get(k)
        if v not in (None, ""):
            bits.append(f"{k}={v:g}" if k == "size" else f"{k}={v}")
    return "{" + ", ".join(bits) + "}" if bits else ""


def _clip(text):
    text = text.replace("\n", " ")
    return text if len(text) <= CLIP else text[:CLIP - 1] + "\u2026"


def formatted_runs(runs, limit=12):
    """'"The bracket" {b}; "steel" {i, color=#d6453d}' for the runs that are not plain text ('' when all are plain)."""
    parts = [f'"{_clip(r["text"])}" {run_tag(r)}' for r in runs or [] if run_tag(r) and r.get("text", "").strip()]
    if len(parts) > limit:
        parts = parts[:limit] + [f"(and {len(parts) - limit} more)"]
    return "; ".join(parts)


def look_lines(b):
    """The extra lines of read_document(formats=true) for one block: alignment, indent, line spacing, formatted text, table cells with a fill, an alignment or formatted text."""
    out = []
    if b["kind"] in M.TEXT_KINDS:
        default = "center" if b["kind"] == "title" else "left"
        bits = []
        if b.get("align", default) != default:
            bits.append(f"align {b['align']}")
        if b.get("indent"):
            bits.append(f"indent {b['indent']:g} pt")
        if abs(float(b.get("line", 1.0)) - 1.0) > 0.004:
            bits.append(f"line spacing {b['line']:g}")
        fr = formatted_runs(b.get("runs"))
        if bits:
            out.append("     look: " + ", ".join(bits))
        if fr:
            out.append("     formatted: " + fr)
    elif b["kind"] == "table":
        for c in b.get("cells", []):
            bits = []
            if c.get("fill"):
                bits.append(f"fill {c['fill']}")
            if c.get("align", "left") != "left":
                bits.append(f"align {c['align']}")
            fr = formatted_runs(c.get("runs"), 4)
            if b.get("header") and c["r"] == 0:
                fr = ""                                                 # (the header row is bold by the table's own setting)
            if bits or fr:
                out.append(f"     r{c['r']}c{c['c']}: " + ", ".join(bits) + ("; " if bits and fr else "") + fr)
        if len(out) > 40:
            out = out[:40] + [f"     (and {len(out) - 40} more cells with their own look)"]
    return out


def page_line(snap):
    pg = snap.model.get("page", {})
    return (f"Page: {str(pg.get('size', 'letter')).upper()}, margins {float(pg.get('margin_pt', 72)):g} pt. Text is Arial 11 pt unless a piece says otherwise (the title is 22 pt, headings 18/14/12/11/11/10, "
            f"captions 10, table cells 10); the title and headings are bold by their style.")


def render(tab, snap, start=1, max_chars=60000, formats=False):
    """-> (the text of the document from block number `start`, the number of the first block left out or None).  formats=True adds how it looks (see look_lines)."""
    mode = GATE.access(tab)
    words = M.word_count(snap.model)
    pages = max(1, tab.qdoc.pageCount())
    head = (f"Document {GATE.id_of(tab)}: \"{tab.title()}\"  -  version {snap.rev}, {len(snap.blocks)} blocks, {words} words, {pages} page{'s' if pages != 1 else ''}, "
            f"{'has unsaved changes' if tab.is_dirty() else 'saved'}.  Your access: {LABELS.get(mode, mode).lower()}.")
    lines, used, nxt = [head, ""], len(head), None
    if formats:
        lines.insert(1, page_line(snap))
        used += len(lines[1])
    base = len(lines)                                               # (the lines before the first block: a block is never left out when it would be the first)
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
        if formats:
            extra = look_lines(b)
            if extra:
                body += "\n" + "\n".join(extra)
        if used + len(body) > max_chars and len(lines) > base:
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
INSERT_KINDS = ("paragraph", "heading", "title", "caption", "list_item")          # what set_kind can make
INSERT_KINDS_NEW = INSERT_KINDS + ("page_break",)                                  # what insert can add
BOOL_KEYS = ("b", "i", "u", "sup", "sub")
COLOUR_KEYS = ("color", "hl")
FORMAT_KEYS = BOOL_KEYS + COLOUR_KEYS + ("font", "size")
MAX_NEW_ROWS, MAX_NEW_COLS = 200, 30
TABLE_OPS = ("add_rows", "delete_rows", "add_cols", "delete_cols")
CELL_PT = 10.0                                                                     # the size of text in table cells (dc_qt)
_FAMILIES = {}


def _text_arg(e, key, where, required=True):
    v = e.get(key)
    if v is None:
        if required:
            raise Refuse(f"{where}: '{key}' is missing.")
        return None
    if not isinstance(v, str):
        raise Refuse(f"{where}: '{key}' must be text.")
    if "\n" in v or "\r" in v or " " in v or " " in v:
        raise Refuse(f"{where}: '{key}' has a line break. One block holds one paragraph: use one 'insert' edit for each paragraph.")
    return v


def _int_arg(e, key, where, lo, hi, default=None):
    v = e.get(key, default)
    if v is None:
        raise Refuse(f"{where}: '{key}' is missing.")
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise Refuse(f"{where}: '{key}' must be a whole number from {lo} to {hi}.")
    return v


def format_props(e, where, need=False):
    """{'b': True, 'color': '#d6453d' or None (= none), 'size': 14.0, ...}: the look an edit asks for, checked.  Raises Refuse."""
    props = {}
    for k in BOOL_KEYS:
        if k in e:
            if not isinstance(e[k], bool):
                raise Refuse(f"{where}: '{k}' must be true or false.")
            props[k] = e[k]
    for k in COLOUR_KEYS:
        if k in e:
            v = e[k]
            if v is None or (isinstance(v, str) and v.strip().lower() == "none"):
                props[k] = None
            elif isinstance(v, str) and M.HEX.match(v.strip()):
                props[k] = v.strip().lower()
            else:
                raise Refuse(f"{where}: '{k}' must be a colour like '#d6453d', or 'none'.")
    if "font" in e:
        v = e["font"]
        if not (isinstance(v, str) and 0 < len(v.strip()) <= 80 and v.strip().isprintable()):
            raise Refuse(f"{where}: 'font' must be the name of a font, like 'Times New Roman'.")
        props["font"] = v.strip()
    if "size" in e:
        v = e["size"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 4 <= v <= 400:
            raise Refuse(f"{where}: 'size' must be a number of points from 4 to 400.")
        props["size"] = float(v)
    if props.get("sup") and props.get("sub"):
        raise Refuse(f"{where}: text cannot be a superscript and a subscript at once.")
    if need and not props:
        raise Refuse(f"{where}: give at least one of {', '.join(FORMAT_KEYS)}.")
    return props


def _line_arg(e, where):
    """'line' of an edit: the line spacing as a multiple of single spacing (1 = single, 1.5, 2 = double)."""
    v = e.get("line")
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not M.LINE_MIN <= v <= M.LINE_MAX:
        raise Refuse(f"{where}: 'line' must be the line spacing as a number from {M.LINE_MIN:g} to {M.LINE_MAX:g} (1 is single spacing, 1.5, 2 is double).")
    return float(v)


def _dims(snap, cache, bid):
    """[rows, cols, has merged cells] of a table as the edits of this call have left it so far."""
    if bid not in cache:
        b = snap.by_id[bid][0]
        cache[bid] = [b["rows"], b["cols"], any(c.get("rs", 1) > 1 or c.get("cs", 1) > 1 for c in b.get("cells", []))]
    return cache[bid]


def check_edits(snap, edits):
    """The static checks, before anything is touched: the ids exist, the kinds fit, the sizes are sane.  Raises Refuse."""
    if not isinstance(edits, list) or not edits:
        raise Refuse("'edits' must be a list with at least one edit.")
    if len(edits) > 200:
        raise Refuse("At most 200 edits in one call.")
    total, gone, dims = 0, set(), {}
    for i, e in enumerate(edits, 1):
        where = f"Edit {i}"
        if not isinstance(e, dict) or e.get("op") not in S.EDIT_OPS:
            raise Refuse(f"{where}: 'op' must be one of {', '.join(S.EDIT_OPS)}.")
        op = e["op"]
        for k in ("text", "find", "with"):
            if isinstance(e.get(k), str):
                total += len(e[k])
        if op == "insert_table" and isinstance(e.get("cells"), list):
            total += sum(len(t) for row in e["cells"] if isinstance(row, list) for t in row if isinstance(t, str))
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

        def cell_args(b, required=False):
            """row / col of a table edit (both, one of them or neither), against the size the table has at this point of the call."""
            rows, cols, _m = _dims(snap, dims, e["block"])
            r, c = e.get("row"), e.get("col")
            for key, v, n in (("row", r, rows), ("col", c, cols)):
                if v is not None and not (isinstance(v, int) and not isinstance(v, bool) and 0 <= v < n):
                    raise Refuse(f"{where}: the table {e['block']} has rows 0..{rows - 1} and columns 0..{cols - 1} ('{key}' is {v!r}).")
            if required and (r is None or c is None):
                raise Refuse(f"{where}: give both 'row' and 'col'.")
            return r, c

        def level_check():
            if e["kind"] == "heading" and not 1 <= int(e.get("level", 1)) <= M.MAX_LEVEL:
                raise Refuse(f"{where}: a heading's level is 1 to {M.MAX_LEVEL}.")
            if e["kind"] == "list_item" and not 0 <= int(e.get("depth", 0)) <= M.MAX_DEPTH:
                raise Refuse(f"{where}: a list item's depth is 0 to {M.MAX_DEPTH}.")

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
            if e.get("kind") not in INSERT_KINDS_NEW:
                raise Refuse(f"{where}: 'kind' must be one of {', '.join(INSERT_KINDS_NEW)}.")
            if e["kind"] == "page_break":
                if e.get("text"):
                    raise Refuse(f"{where}: a page break has no text.")
            else:
                _text_arg(e, "text", where)
            level_check()
            if "align" in e and e["align"] not in S.ALIGNS:
                raise Refuse(f"{where}: 'align' must be one of {', '.join(S.ALIGNS)}.")
            if "line" in e:
                if e["kind"] == "page_break":
                    raise Refuse(f"{where}: a page break has no lines to space.")
                _line_arg(e, where)
            props = format_props(e, where)
            if props and e["kind"] == "page_break":
                raise Refuse(f"{where}: a page break has no text to format.")
        elif op == "delete":
            b = need(kinds=TEXT_OK + ("figure", "page_break"))
            gone.add(e["block"])
        elif op == "set_cell":
            b = need(kinds=("table",))
            r, c = cell_args(b, required=True)
            _text_arg(e, "text", where)
        elif op == "set_kind":
            need(kinds=TEXT_OK)
            if e.get("kind") not in INSERT_KINDS:
                raise Refuse(f"{where}: 'kind' must be one of {', '.join(INSERT_KINDS)}.")
            level_check()
        elif op == "format":
            props = format_props(e, where, need=True)
            if e.get("find") is not None:
                _text_arg(e, "find", where)
                if not e["find"]:
                    raise Refuse(f"{where}: 'find' must be some text.")
                if e.get("block") is not None:
                    b = need(kinds=TEXT_OK + ("table",))
                    if b["kind"] == "table":
                        cell_args(b)
                    elif e.get("row") is not None or e.get("col") is not None:
                        raise Refuse(f"{where}: 'row' and 'col' are for tables; block {e['block']} is a {kind_label(b)}.")
                elif e.get("row") is not None or e.get("col") is not None:
                    raise Refuse(f"{where}: 'row' and 'col' need the 'block' of a table.")
            else:
                b = need(kinds=TEXT_OK + ("table",))
                if b["kind"] == "table":
                    cell_args(b)
                elif e.get("row") is not None or e.get("col") is not None:
                    raise Refuse(f"{where}: 'row' and 'col' are for tables; block {e['block']} is a {kind_label(b)}.")
        elif op == "align":
            b = need(kinds=TEXT_OK + ("table",))
            if e.get("align") not in S.ALIGNS:
                raise Refuse(f"{where}: 'align' must be one of {', '.join(S.ALIGNS)}.")
            if b["kind"] == "table":
                cell_args(b)
            elif e.get("row") is not None or e.get("col") is not None:
                raise Refuse(f"{where}: 'row' and 'col' are for tables; block {e['block']} is a {kind_label(b)}.")
        elif op == "line_spacing":
            need(kinds=TEXT_OK)
            _line_arg(e, where)
        elif op == "indent":
            need(kinds=("paragraph",))
            v = e.get("points")
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 108:
                raise Refuse(f"{where}: 'points' must be from 0 to 108 (the first-line indent of a paragraph).")
        elif op == "set_list":
            need(kinds=("paragraph", "list_item"))
            if "ordered" in e and not isinstance(e["ordered"], bool):
                raise Refuse(f"{where}: 'ordered' must be true or false.")
            if "depth" in e:
                _int_arg(e, "depth", where, 0, M.MAX_DEPTH)
        elif op == "insert_table":
            if e.get("after") != "start":
                b = need("after")
                if b["kind"] == "table":
                    raise Refuse(f"{where}: a table cannot follow a table directly. Insert a paragraph after {e['after']} first, then the table after that paragraph.")
            rows = _int_arg(e, "rows", where, 1, MAX_NEW_ROWS)
            cols = _int_arg(e, "cols", where, 1, MAX_NEW_COLS)
            if "header" in e and not isinstance(e["header"], bool):
                raise Refuse(f"{where}: 'header' must be true or false.")
            cells = e.get("cells")
            if cells is not None:
                if not isinstance(cells, list) or len(cells) > rows or not all(isinstance(r, list) and len(r) <= cols and all(isinstance(t, str) for t in r) for r in cells):
                    raise Refuse(f"{where}: 'cells' must be a list of at most {rows} rows, each a list of at most {cols} texts.")
                for r in cells:
                    for t in r:
                        _text_arg({"t": t}, "t", where + " (a cell)")
        elif op in TABLE_OPS:
            b = need(kinds=("table",))
            rows, cols, merged = _dims(snap, dims, e["block"])
            if merged:
                raise Refuse(f"{where}: the table {e['block']} has merged cells, which keep their shape here: add or delete its rows and columns in OpenPara.")
            by_rows = op.endswith("rows")
            n_now, n_max = (rows, 500) if by_rows else (cols, 60)
            what = "row" if by_rows else "column"
            count = _int_arg(e, "count", where, 1, 100, default=1)
            if op.startswith("add"):
                at = _int_arg(e, "at", where, 0, n_now, default=n_now)
                if n_now + count > n_max:
                    raise Refuse(f"{where}: a table has at most {n_max} {what}s.")
                dims[e["block"]][0 if by_rows else 1] = n_now + count
            else:
                at = _int_arg(e, "at", where, 0, n_now - 1)
                if at + count > n_now:
                    raise Refuse(f"{where}: the table {e['block']} has {what}s 0..{n_now - 1}; {count} from {at} goes past the end.")
                if count >= n_now:
                    raise Refuse(f"{where}: a table keeps at least one {what}.")
                dims[e["block"]][0 if by_rows else 1] = n_now - count
        elif op == "fill":
            b = need(kinds=("table",))
            cell_args(b)
            if "color" not in e:
                raise Refuse(f"{where}: 'color' is missing ('#rrggbb', or 'none' to remove the fill).")
            format_props({"color": e["color"]}, where)
        elif op == "header":
            need(kinds=("table",))
            if not isinstance(e.get("header"), bool):
                raise Refuse(f"{where}: 'header' must be true or false.")
        elif op == "set_page":
            if "page_size" not in e and "margin_pt" not in e:
                raise Refuse(f"{where}: give 'page_size' (letter or a4), 'margin_pt' (18 to 144), or both.")
            if "page_size" in e and e["page_size"] not in S.PAGE_SIZES:
                raise Refuse(f"{where}: 'page_size' must be one of {', '.join(S.PAGE_SIZES)}.")
            if "margin_pt" in e:
                v = e["margin_pt"]
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not 18 <= v <= 144:
                    raise Refuse(f"{where}: 'margin_pt' must be from 18 to 144 points.")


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


def _apply_set_text(tab, snap, e, where, touched, notes):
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


def _apply_replace(tab, snap, e, where, touched, notes):
    qdoc = tab.qdoc
    if e.get("block") is not None:
        pos0, pos1 = _scope(_live_unit(snap.by_id[e["block"]][1], where))
        scope = f"block {e['block']}"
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


def _apply_insert(tab, snap, e, where, touched, notes):
    qdoc = tab.qdoc
    kind, level, text = e["kind"], int(e.get("level", 1)), e.get("text", "")
    st = Q.style_of(kind, level)
    spec = {"kind": kind, "level": level, "id": M.next_id(tab.doc)}      # (stamped, so that the block keeps this id when the page is read again)
    if "align" in e:
        spec["align"] = e["align"]
    if "line" in e:
        spec["line"] = float(e["line"])
    bf = Q.block_format(spec, st)
    if kind == "page_break":                                         # (the grey line of the Insert tab's Page break: dc_qt.load_into draws it the same way)
        text = Q.BREAK_TEXT
        cf = QTextCharFormat()
        cf.setFontPointSize(st.size)
        cf.setForeground(QBrush(QColor("#7a869c")))
    else:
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
    props = format_props(e, where) if kind != "page_break" else {}
    if props:
        _locked(newb, props, where)
        look = char_format_of(props)
        c = QTextCursor(newb)
        if text:
            c.setPosition(newb.position())
            c.setPosition(newb.position() + len(text), QTextCursor.MoveMode.KeepAnchor)
            c.mergeCharFormat(look)
        else:
            c.mergeBlockCharFormat(look)
        if "font" in props:
            _font_note(props["font"], notes)
    touched.append(QTextCursor(newb))


def _apply_delete(tab, snap, e, where, touched, notes):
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


def _apply_set_cell(tab, snap, e, where, touched, notes):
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


def _apply_set_kind(tab, snap, e, where, touched, notes):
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


# ---------------------------------------------------------------------------------------------------- looks: the Qt side of 'format', 'align', 'indent', 'set_list', the tables and the page
def _scope(unit):
    """(first position, last position) of the text of a Qt block or table."""
    if isinstance(unit, QTextTable):
        return unit.firstPosition(), unit.lastPosition()
    return unit.position(), unit.position() + unit.length() - 1


def _cells_of(table, row, col):
    """The cells of a table that a row / col pair names: one cell, a whole row, a whole column or (neither) all of them; a merged cell once."""
    out, seen = [], set()
    for r in (range(table.rows()) if row is None else [row]):
        for c in (range(table.columns()) if col is None else [col]):
            cell = table.cellAt(r, c)
            key = (cell.row(), cell.column())
            if cell.isValid() and key not in seen:
                seen.add(key)
                out.append(cell)
    return out


def _installed(name):
    if not _FAMILIES:
        _FAMILIES.update({f.lower(): f for f in QFontDatabase.families()})
        _FAMILIES.setdefault("", "")
    return name.lower() in _FAMILIES


def _font_note(name, notes):
    if not _installed(name):
        note = f"The font '{name}' is not installed on this computer: OpenPara shows a similar one until it is."
        if note not in notes:
            notes.append(note)


def char_format_of(props):
    """The QTextCharFormat that carries only what `props` (see format_props) sets: merged into text, it changes that and nothing else."""
    f = QTextCharFormat()
    if "b" in props:
        f.setFontWeight(QFont.Weight.Bold if props["b"] else QFont.Weight.Normal)
    if "i" in props:
        f.setFontItalic(props["i"])
    if "u" in props:
        f.setFontUnderline(props["u"])
    if "sup" in props or "sub" in props:
        va = QTextCharFormat.VerticalAlignment
        f.setVerticalAlignment(va.AlignSuperScript if props.get("sup") else va.AlignSubScript if props.get("sub") else va.AlignNormal)
    if "color" in props:
        f.setForeground(QBrush(QColor(props["color"]) if props["color"] else QColor(Qt.GlobalColor.black)))                 # (black is what the model calls "no colour")
    if "hl" in props:
        f.setBackground(QBrush(QColor(props["hl"])) if props["hl"] else QBrush(Qt.BrushStyle.NoBrush))
    if "font" in props:
        f.setFontFamilies([props["font"]])
    if "size" in props:
        f.setFontPointSize(props["size"])
    return f


def _locked(block, props, where):
    """Refuses a look that the document cannot keep: bold off in a title, a heading or the header row of a table (all bold by style), italic off in a heading 5."""
    if props.get("b") is False or props.get("i") is False:
        kind, level = Q.kind_of_block(block)
        st = Q.style_of(kind, level) if kind in ("title", "heading") else None
        if st is not None and ((props.get("b") is False and st.bold) or (props.get("i") is False and st.italic)):
            raise Refuse(f"{where}: a {kind} is {'bold' if props.get('b') is False else 'italic'} by its style. Make it a paragraph first (set_kind), then change the text.")
        t = QTextCursor(block).currentTable()
        if props.get("b") is False and t is not None and t.format().property(Q.P_HEADER) and t.cellAt(QTextCursor(block)).row() == 0:
            raise Refuse(f"{where}: the first row of this table is a header row, which is bold. Use {{op:'header', header:false}} first.")


def _apply_format(tab, snap, e, where, touched, notes):
    props = format_props(e, where, need=True)
    fmt = char_format_of(props)
    qdoc = tab.qdoc
    ranges = []
    if e.get("find") is not None:
        unit = None
        if e.get("block") is not None:
            unit = _live_unit(snap.by_id[e["block"]][1], where)
            pos0, pos1 = _scope(unit)
            scope = f"block {e['block']}"
        else:
            pos0, pos1, scope = 0, qdoc.characterCount() - 1, "the document"
        hits = _hits(qdoc, e["find"], pos0, pos1, e.get("match_case", True) is not False)
        if isinstance(unit, QTextTable) and (e.get("row") is not None or e.get("col") is not None):
            inside = [(c.firstCursorPosition().position(), c.lastCursorPosition().position()) for c in _cells_of(unit, e.get("row"), e.get("col"))]
            hits = [h for h in hits if any(a <= h.selectionStart() and h.selectionEnd() <= b for a, b in inside)]
            scope = f"that part of table {e['block']}"
        if not hits:
            raise Refuse(f"{where}: '{e['find']}' is not in {scope}.")
        if len(hits) > 1 and not e.get("all"):
            raise Refuse(f"{where}: '{e['find']}' occurs {len(hits)} times in {scope}. Name the block, make the text longer so that it is unique, or set all=true.")
        ranges = [(h.selectionStart(), h.selectionEnd()) for h in hits]
    else:
        unit = _live_unit(snap.by_id[e["block"]][1], where)
        if isinstance(unit, QTextTable):
            for cell in _cells_of(unit, e.get("row"), e.get("col")):
                a, b = cell.firstCursorPosition().position(), cell.lastCursorPosition().position()
                if b > a:
                    ranges.append((a, b))
        else:
            a, b = _scope(unit)
            if b <= a:
                raise Refuse(f"{where}: block {e['block']} has no text to format.")
            ranges.append((a, b))
        if not ranges:
            raise Refuse(f"{where}: there is no text in that part of the table to format (set_cell puts text in).")
    for a, b in ranges:
        _locked(qdoc.findBlock(a), props, where)
    for a, b in ranges:
        c = QTextCursor(qdoc)
        c.setPosition(a)
        c.setPosition(b, QTextCursor.MoveMode.KeepAnchor)
        c.mergeCharFormat(fmt)
    if "font" in props:
        _font_note(props["font"], notes)
    touched.append(QTextCursor(qdoc.findBlock(ranges[0][0])))


def _live_unit(unit, where):
    if isinstance(unit, QTextTable):
        return unit
    return _live(unit, where)


def _blocks_of(unit, row, col):
    """The Qt blocks that an alignment edit touches: the block itself, or every block of the cells that row / col name."""
    if not isinstance(unit, QTextTable):
        return [unit]
    out = []
    for cell in _cells_of(unit, row, col):
        out += [blk for blk, nested in Q._cell_blocks(unit, cell) if not nested]
    return out


def _apply_align(tab, snap, e, where, touched, notes):
    unit = _live_unit(snap.by_id[e["block"]][1], where)
    blocks = _blocks_of(unit, e.get("row"), e.get("col"))
    bf = QTextBlockFormat()
    bf.setAlignment(Q.ALIGN_TO_QT[e["align"]])
    for blk in blocks:
        QTextCursor(blk).mergeBlockFormat(bf)
    touched.append(QTextCursor(blocks[0]) if blocks else None)


def _apply_line_spacing(tab, snap, e, where, touched, notes):
    block = _live(snap.by_id[e["block"]][1], where)
    c = QTextCursor(block)
    bf = c.blockFormat()
    Q.set_line(bf, float(e["line"]))
    c.setBlockFormat(bf)
    touched.append(QTextCursor(block))


def _apply_indent(tab, snap, e, where, touched, notes):
    block = _live(snap.by_id[e["block"]][1], where)
    c = QTextCursor(block)
    bf = c.blockFormat()
    bf.setTextIndent(float(e["points"]) * Q.PX)
    c.setBlockFormat(bf)
    touched.append(QTextCursor(block))


def make_list_item(block, ordered, depth):
    """`block` becomes a list item of this kind at this depth, joining the list just above it when that is the same kind of list at the same depth (so numbering goes on)."""
    lst = block.textList()
    if lst is not None:
        lst.remove(block)
    level = depth + 1
    prev, target = block.previous(), None
    while prev.isValid() and prev.textList() is not None and prev.textList().format().indent() >= level:
        pl = prev.textList()
        if pl.format().indent() == level and (pl.format().style() in Q.ORDERED_STYLES) == ordered:
            target = pl
            break
        prev = prev.previous()
    if target is None:                                              # (nothing above to join: the list that starts right below, when it is the same kind, takes this item in front)
        nxt = block.next()
        nl = nxt.textList() if nxt.isValid() else None
        if nl is not None and nl.format().indent() == level and (nl.format().style() in Q.ORDERED_STYLES) == ordered:
            target = nl
    if target is not None:
        target.add(block)
    else:
        lf = QTextListFormat()
        lf.setStyle(QTextListFormat.Style.ListDecimal if ordered else QTextListFormat.Style.ListDisc)
        lf.setIndent(level)
        QTextCursor(block).createList(lf)
    c = QTextCursor(block)
    bf = c.blockFormat()
    bf.setProperty(Q.P_KIND, "list_item")
    c.setBlockFormat(bf)


def _apply_set_list(tab, snap, e, where, touched, notes):
    block = _live(snap.by_id[e["block"]][1], where)
    lst = block.textList()
    now_ordered = lst is not None and lst.format().style() in Q.ORDERED_STYLES
    now_depth = max(0, lst.format().indent() - 1) if lst is not None else 0
    make_list_item(block, bool(e.get("ordered", now_ordered)), int(e.get("depth", now_depth)))
    touched.append(QTextCursor(block))


def _tidy_cells(table, cells):
    """New cells get what the cells of a loaded table have (10 pt Arial, header row bold), so that text typed into them looks like the rest."""
    header = bool(table.format().property(Q.P_HEADER))
    for cell in cells:
        cf = QTextCharFormat()
        cf.setFontFamilies([Q.DEFAULT_FONT])
        cf.setFontPointSize(CELL_PT)
        cf.setFontWeight(QFont.Weight.Bold if header and cell.row() == 0 else QFont.Weight.Normal)
        cell.firstCursorPosition().setBlockCharFormat(cf)


def _apply_insert_table(tab, snap, e, where, touched, notes):
    qdoc = tab.qdoc
    rows, cols = e["rows"], e["cols"]
    grid = e.get("cells") or []
    cells = [{"r": r, "c": c, "rs": 1, "cs": 1, "runs": M.plain_runs(grid[r][c] if r < len(grid) and c < len(grid[r]) else ""), "fill": None, "align": "left"}
             for r in range(rows) for c in range(cols)]
    spec = {"rows": rows, "cols": cols, "header": bool(e.get("header", True)), "cells": cells, "id": M.next_id(tab.doc)}
    if e["after"] == "start":
        first = qdoc.begin()
        old_bf, old_cf = first.blockFormat(), first.charFormat()
        QTextCursor(first).insertBlock(old_bf, old_cf)                  # the old first block moves down; the empty one that is left is marked "gap" (Qt keeps it in front of the table; the model skips it)
        gap = QTextBlockFormat()
        gap.setProperty(Q.P_KIND, "gap")
        c = QTextCursor(qdoc.begin())
        c.setBlockFormat(gap)
        c.setBlockCharFormat(QTextCharFormat())
    else:
        c = QTextCursor(_live_unit(snap.by_id[e["after"]][1], where))
        c.movePosition(QTextCursor.MoveOperation.EndOfBlock)
    table = Q._insert_table(c, qdoc, spec)
    if table is None:
        raise Refuse(f"{where}: the table could not be inserted there.")
    _tidy_cells(table, [table.cellAt(r, k) for r in range(rows) for k in range(cols)])
    touched.append(QTextCursor(table.cellAt(0, 0).firstCursorPosition()))


def _apply_table_shape(tab, snap, e, where, touched, notes):
    table = _live_unit(snap.by_id[e["block"]][1], where)
    op = e["op"]
    by_rows = op.endswith("rows")
    n_now = table.rows() if by_rows else table.columns()
    count = e.get("count", 1)
    if op.startswith("add"):
        at = e.get("at", n_now)
        if by_rows:
            table.insertRows(at, count)
            new = [table.cellAt(r, k) for r in range(at, at + count) for k in range(table.columns())]
        else:
            table.insertColumns(at, count)
            new = [table.cellAt(r, k) for r in range(table.rows()) for k in range(at, at + count)]
        _tidy_cells(table, new)
    else:
        at = e["at"]
        table.removeRows(at, count) if by_rows else table.removeColumns(at, count)
    touched.append(QTextCursor(table.cellAt(0, 0).firstCursorPosition()))


def _apply_fill(tab, snap, e, where, touched, notes):
    table = _live_unit(snap.by_id[e["block"]][1], where)
    colour = format_props({"color": e["color"]}, where)["color"]
    for cell in _cells_of(table, e.get("row"), e.get("col")):
        cf = cell.format().toTableCellFormat()
        if colour:
            cf.setBackground(QBrush(QColor(colour)))
        else:
            cf.clearBackground()
        cell.setFormat(cf)
    touched.append(QTextCursor(table.cellAt(0, 0).firstCursorPosition()))


def _apply_header(tab, snap, e, where, touched, notes):
    table = _live_unit(snap.by_id[e["block"]][1], where)
    tf = table.format()
    tf.setProperty(Q.P_HEADER, bool(e["header"]))
    table.setFormat(tf)
    bold = char_format_of({"b": bool(e["header"])})
    for cell in _cells_of(table, 0, None):
        c = QTextCursor(tab.qdoc)
        c.setPosition(cell.firstCursorPosition().position())
        c.setPosition(cell.lastCursorPosition().position(), QTextCursor.MoveMode.KeepAnchor)
        c.mergeCharFormat(bold)
    touched.append(QTextCursor(table.cellAt(0, 0).firstCursorPosition()))


def _apply_set_page(tab, e):
    """The page setup of the whole document (it is not in the text document, so it is not in the undo step either)."""
    pg = dict(tab.doc.get("page", {"size": "letter", "margin_pt": 72}))
    if "page_size" in e:
        pg["size"] = e["page_size"]
    if "margin_pt" in e:
        pg["margin_pt"] = float(e["margin_pt"])
    tab.doc["page"] = pg
    tab.apply_page()
    tab.sync_page_controls()
    tab.qdoc.setModified(True)
    tab.version += 1


APPLY = {"set_text": _apply_set_text, "replace": _apply_replace, "insert": _apply_insert, "delete": _apply_delete, "set_cell": _apply_set_cell, "set_kind": _apply_set_kind,
         "format": _apply_format, "align": _apply_align, "line_spacing": _apply_line_spacing, "indent": _apply_indent, "set_list": _apply_set_list, "insert_table": _apply_insert_table,
         "add_rows": _apply_table_shape, "delete_rows": _apply_table_shape, "add_cols": _apply_table_shape, "delete_cols": _apply_table_shape,
         "fill": _apply_fill, "header": _apply_header}


def edit(tab, snap, edits, notes=None):
    """Applies the edits as one undo step.  -> [touched QTextCursors (None for a deleted block)].  Raises Refuse (and leaves the page as it was).
    `notes` (a list) gets the things the person should be told besides "done" (a font this computer does not have).
    The page setup ('set_page') is not in the text document, so Ctrl+Z does not take it back (the margin is changed inside the same edit block only so that the call stays ONE step: Qt
    records a changed margin as a step of its own, and a step of its own would be a Ctrl+Z that seems to do nothing).  It is made last, after every other edit has worked."""
    try:
        check_edits(snap, edits)
    except (TypeError, ValueError, AttributeError, KeyError) as ex:
        raise Refuse(f"The edits are not in the right shape ({type(ex).__name__}: {ex}).")
    notes = notes if notes is not None else []
    qdoc = tab.qdoc
    touched = []
    pages = [e for e in edits if e["op"] == "set_page"]
    old_page = dict(tab.doc.get("page", {"size": "letter", "margin_pt": 72}))
    guard = QTextCursor(qdoc)
    steps = qdoc.availableUndoSteps()                               # (an edit block that changed nothing still says "contents changed", so the undo steps are counted, not the signals)
    guard.beginEditBlock()
    try:
        for i, e in enumerate(edits, 1):
            if e["op"] != "set_page":
                APPLY[e["op"]](tab, snap, e, f"Edit {i}", touched, notes)
        for e in pages:
            _apply_set_page(tab, e)
    except Exception as ex:                                         # noqa: BLE001
        guard.endEditBlock()
        if qdoc.availableUndoSteps() > steps:
            qdoc.undo()
            qdoc.clearUndoRedoStacks(QTextDocument.Stacks.RedoStack)
        if tab.doc.get("page") != old_page:
            tab.doc["page"] = old_page
            tab.apply_page()
            tab.sync_page_controls()
        if isinstance(ex, Refuse):
            raise
        raise Refuse(f"An edit could not be applied ({type(ex).__name__}: {ex}); nothing was changed.")
    guard.endEditBlock()
    if pages:
        tab.fit_height()                                            # (the height of the sheet follows the text and the margin: the layout is only up to date now)
        notes.append("The page setup (size, margins) is not part of the undo step: Ctrl+Z does not take it back; the Page group of the ribbon does.")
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
        if name in ("read_workbook", "edit_workbook"):
            handler = self.ctl.kinds.get("workbook")
            if handler is None:
                raise G.ToolError("No workbook is open to you. In OpenPara, set the 'Claude may' box of a Sheets tab (its Claude tab) to 'Can read' or 'Can read and edit'.")
            return handler.call(name, args)
        raise G.ToolError(f"There is no tool called {name!r}.")

    def list_documents(self):
        rows, lines = [], []
        for did, tab, mode in self.ctl.shared():
            snap = snapshot(tab)
            rows.append({"id": did, "title": tab.title(), "where": self.ctl.where(tab), "blocks": len(snap.blocks), "words": M.word_count(snap.model), "version": snap.rev,
                         "unsaved": bool(tab.is_dirty()), "access": mode})
        lines = [f"{r['id']}: \"{r['title']}\" ({r['where']}), {r['blocks']} blocks, {r['words']} words, version {r['version']}, "
                 f"{'unsaved changes' if r['unsaved'] else 'saved'}, access: {r['access']}" for r in rows]
        extra = {}
        for kind, handler in self.ctl.kinds.items():
            krows, klines = handler.list_rows()
            if krows:
                extra[handler.key] = krows
                lines += klines
        if not rows and not extra:
            return G.ToolResult("No document is open to you. In OpenPara, open the Claude group of a document's File tab (or the Claude tab of a workbook) and set its access to 'Can read' or 'Can read and edit'.",
                                {"documents": []})
        return G.ToolResult("\n".join(lines), {"documents": rows, **extra})

    def read_document(self, args):
        tab, mode = self.ctl.resolve(args.get("document"))
        start = args.get("start", 1)
        mx = args.get("max_chars", 60000)
        formats = args.get("formats", False)
        if not isinstance(start, int) or start < 1 or not isinstance(mx, int) or mx < 1000:
            raise G.ToolError("'start' must be a block number (1 or more) and 'max_chars' at least 1000.")
        if not isinstance(formats, bool):
            raise G.ToolError("'formats' must be true or false.")
        snap = snapshot(tab)
        text, nxt = render(tab, snap, start, min(mx, 200000), formats=formats)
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
        notes = []
        try:
            touched = edit(tab, snap, args.get("edits"), notes)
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
        page = any(e.get("op") == "set_page" for e in args["edits"])
        self.ctl.note(tab, f"Claude made {n} change{'s' if n != 1 else ''} to this document (one undo step: Ctrl+Z takes " + ("the changes to the text back, not the page setup" if page else "them all back") + ").", warn=True)
        msg = (f"Applied {n} edit{'s' if n != 1 else ''} as one undo step. The document is now at version {new.rev} and has {len(new.blocks)} blocks."
               + (f" Blocks changed or added: {', '.join(ids)}." if ids else "") + (f" {deleted} block{'s' if deleted != 1 else ''} removed." if deleted else "")
               + (" " + " ".join(notes) if notes else "")
               + " The version changed: read the document again before the next edit.")
        return G.ToolResult(msg, {"version": new.rev, "blocks": len(new.blocks), "touched": ids, "deleted": deleted, "notes": notes})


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
        self.tabs = {}                                              # id -> [weakref to the tab, level, kind]  (kind: "document" or "workbook")
        self.counter = 0
        self.book_counter = 0
        self.kinds = {}                                             # kind -> the handler of the other kinds of tab (the Sheets add-on registers "workbook")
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
    def register_kind(self, kind, handler):
        """Another add-on's kind of tab (the Sheets add-on: "workbook").  The handler has: key (the name of its list in list_documents' data), list_rows() -> (rows, text lines),
        call(tool name, arguments), clear_flash(tab), where(tab)."""
        self.kinds[kind] = handler

    def id_of(self, tab):
        for did, ent in self.tabs.items():
            if ent[0]() is tab:
                return did
        return ""

    def access(self, tab):
        for did, ent in self.tabs.items():
            if ent[0]() is tab:
                return ent[1]
        return "off"

    def kind_of(self, tab):
        for did, ent in self.tabs.items():
            if ent[0]() is tab:
                return ent[2]
        return ""

    def shared_all(self):
        """[(id, tab, level, kind)] of every tab that is open to Claude, whatever it is (a tab that has been deleted is forgotten)."""
        out = []
        for did in list(self.tabs):
            ref, lv, kind = self.tabs[did]
            t = ref()
            if t is None or sip.isdeleted(t):
                del self.tabs[did]
                continue
            out.append((did, t, lv, kind))
        return out

    def shared(self, kind="document"):
        """[(id, tab, level)] of the tabs of one kind that are open to Claude (documents unless another kind is asked for)."""
        return [(d, t, lv) for d, t, lv, k in self.shared_all() if k == kind]

    def forget(self, *_args):
        """A tab that is deleted (without being shut first) leaves the door; the door shuts with the last one."""
        self.shared_all()
        self.reconcile()

    def resolve(self, did, kind="document"):
        for d, t, lv in self.shared(kind):
            if d == did:
                return t, lv
        for d, t, lv, k in self.shared_all():
            if d == did:                                                # (a workbook asked for as a document, or the other way round)
                if kind == "document":
                    raise G.ToolError(f"{did} is a workbook, not a document: use read_workbook and edit_workbook for it.")
                raise G.ToolError(f"{did} is a document, not a workbook: use read_document and edit_document for it.")
        known = ", ".join(d for d, _t, _l in self.shared(kind)) or "none"
        what = "document" if kind == "document" else "workbook"
        raise G.ToolError(f"There is no {what} '{did}' open to you (open to you now: {known}). list_documents shows them.")

    def where(self, tab):
        k = self.kinds.get(self.kind_of(tab))
        if k is not None:
            return k.where(tab)
        bf = getattr(tab, "block_file", None)
        if bf:
            return f"the block '{os.path.splitext(os.path.basename(bf))[0]}' of a Workbench project"
        return os.path.basename(tab.path) if tab.path else "not saved yet"

    def set_access(self, tab, level, kind="document"):
        if level not in LEVELS:
            raise ValueError(level)
        did = self.id_of(tab)
        if level == "off":
            kind = self.kind_of(tab) or kind
            if did:
                del self.tabs[did]
                tab._gate_snap = None
            if kind in self.kinds:
                self.kinds[kind].clear_flash(tab)
            else:
                self.clear_flash(tab)
        else:
            if not did:
                if kind == "workbook":
                    self.book_counter += 1
                    did = f"book{self.book_counter}"
                else:
                    self.counter += 1
                    did = f"doc{self.counter}"
            self.tabs[did] = [weakref.ref(tab), level, kind]
            if not getattr(tab, "_gate_hooked", False):
                tab._gate_hooked = True
                tab.destroyed.connect(self.forget)
        self.reconcile()
        return level

    def status(self):
        n = len(self.shared_all())
        return {"running": self.gate is not None and self.gate.running(), "url": self.gate.url if self.gate else "", "documents": n,
                "calls": self.gate.calls if self.gate else 0}

    # ---------------------------------------------------------------------------------------- the door
    def reconcile(self):
        """The door is open exactly while a document is open to Claude."""
        want = bool(self.shared_all())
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
            self.tabs.pop(did)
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
