"""
dc_model.py - the document of the Documents add-on as plain data.  No Qt in here, so it can be tested on its own.

A document is one dict (this is what goes into document.json inside an .opdoc file):

    {"format": "openpara-document", "version": 1, "title": "...",
     "page": {"size": "letter" | "a4", "margin_pt": 72},
     "blocks": [block, ...],
     "source": None | {"kind": "pdf", "name": "x.pdf", "pages": 12, "imported": "2026-12-02T10:00:00", "report": {...}}}

A block is a dict with an "id" ("b1", "b2" ... never reused inside a document) and a "kind":

    title | heading (level 1-6) | paragraph | caption      "runs": [run], "align": left | center | right | justify, "line": line spacing as a multiple of single (1.0 when absent;
                                                           1.5 and 2.0 are the usual others; 0.5 to 3.0 is accepted)
    list_item                                              "runs", "ordered": bool, "depth": 0-5   (paragraphs may also have "indent": first-line indent in points)
    table                                                  "rows", "cols", "header": bool, "cells": [{"r", "c", "rs", "cs", "runs", "fill", "align"}]
    figure                                                 "image": "media/<name>.png", "w", "h" (points), "alt", "eq": bool (a picture of an equation)
    page_break

and, when the block came from a PDF, "prov": {"page": n, "bbox": [x0, y0, x1, y1]} (where it was on that page) and "notes": [plain sentences about what
the import was unsure of, shown in the import check).  A table or figure that follows a Sheets block of the Workbench (dc_link.py) has "link": {"from": the Sheets block's id,
"kind": "table" | "chart", "key": the named range or "Sheet!chart", "sig": a fingerprint of what the block was last made from, "title": what to call it}.  A run is {"text": "...", plus only what differs from plain text:
"b", "i", "u", "sup", "sub", "math": True, "hl": "#rrggbb" (highlight), "color": "#rrggbb", "font": "Arial", "size": 11.0 (points)}.

Everything that reads or changes a document goes through here, so the tab, the importer, the exporter and the tests agree on what a valid document is.
"""
import copy
import datetime
import re

FORMAT = "openpara-document"
VERSION = 1

TEXT_KINDS = ("title", "heading", "paragraph", "caption", "list_item")
KINDS = TEXT_KINDS + ("table", "figure", "page_break")
ALIGNS = ("left", "center", "right", "justify")
LINE_MIN, LINE_MAX = 0.5, 3.0                                       # line spacing as a multiple of single spacing
RUN_FLAGS = ("b", "i", "u", "sup", "sub", "math")
RUN_COLOURS = ("hl", "color")
RUN_VALUES = RUN_COLOURS + ("font", "size")
PAGE_SIZES = {"letter": (612.0, 792.0), "a4": (595.28, 841.89)}
MAX_LEVEL, MAX_DEPTH = 6, 5
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
MEDIA = re.compile(r"^media/[A-Za-z0-9_.-]{1,80}\.(png|jpg|jpeg)$")


class DocError(ValueError):
    """A document that cannot be used; the message says what is wrong in plain words."""


# ---------------------------------------------------------------------------------------------------- building
def new_document(title=""):
    return {"format": FORMAT, "version": VERSION, "title": title, "page": {"size": "letter", "margin_pt": 72}, "blocks": [], "source": None}


def now_text():
    return datetime.datetime.now().replace(microsecond=0).isoformat()


def run(text, **fmt):
    """One run of text; only the formats that are on are stored."""
    r = {"text": str(text)}
    for k in RUN_FLAGS:
        if fmt.get(k):
            r[k] = True
    for k in RUN_VALUES:
        if fmt.get(k):
            r[k] = fmt[k]
    return r


def plain_runs(text):
    return [run(text)] if text else []


def next_id(doc):
    """A block id that no block of this document has (and that no earlier block had: ids only grow)."""
    top = 0
    for b in doc.get("blocks", []):
        m = re.fullmatch(r"b(\d+)", str(b.get("id", "")))
        if m:
            top = max(top, int(m.group(1)))
    top = max(top, int(doc.get("_last_id", 0)))
    doc["_last_id"] = top + 1
    return f"b{top + 1}"


def new_block(doc, kind, text="", **kw):
    """A block of this kind appended to nothing yet (the caller inserts it); text becomes one plain run."""
    if kind not in KINDS:
        raise DocError(f"There is no kind of block called {kind!r}.")
    b = {"id": next_id(doc), "kind": kind}
    if kind in TEXT_KINDS:
        b["runs"] = kw.pop("runs", None) or plain_runs(text)
        b["align"] = kw.pop("align", "center" if kind == "title" else "left")
        if kind == "heading":
            b["level"] = int(kw.pop("level", 1))
        if kind == "list_item":
            b["ordered"] = bool(kw.pop("ordered", False))
            b["depth"] = int(kw.pop("depth", 0))
    elif kind == "table":
        rows, cols = int(kw.pop("rows", 2)), int(kw.pop("cols", 2))
        b.update(rows=rows, cols=cols, header=bool(kw.pop("header", True)),
                 cells=kw.pop("cells", None) or [{"r": r, "c": c, "rs": 1, "cs": 1, "runs": [], "fill": None, "align": "left"} for r in range(rows) for c in range(cols)])
    elif kind == "figure":
        b.update(image=kw.pop("image"), w=float(kw.pop("w", 200)), h=float(kw.pop("h", 150)), alt=kw.pop("alt", ""), eq=bool(kw.pop("eq", False)))
    b.update(kw)
    return b


# ---------------------------------------------------------------------------------------------------- reading
def runs_text(runs):
    return "".join(r.get("text", "") for r in runs or [])


def block_text(b):
    """The text of a block, as one string (a table: its cells row by row, separated by tabs and line breaks)."""
    k = b.get("kind")
    if k in TEXT_KINDS:
        return runs_text(b.get("runs"))
    if k == "table":
        grid = {}
        for c in b.get("cells", []):
            grid[(c["r"], c["c"])] = runs_text(c.get("runs"))
        return "\n".join("\t".join(grid.get((r, c), "") for c in range(b.get("cols", 0))) for r in range(b.get("rows", 0)))
    if k == "figure":
        return b.get("alt", "")
    return ""


def document_text(doc):
    return "\n\n".join(t for t in (block_text(b) for b in doc.get("blocks", [])) if t)


def words(text):
    return re.findall(r"\w+", text.lower())


def word_count(doc):
    return len(words(document_text(doc)))


def outline(doc):
    """[(block index, level, text)] for the headings and the title: what the navigation pane lists."""
    out = []
    for i, b in enumerate(doc.get("blocks", [])):
        if b.get("kind") == "title":
            out.append((i, 0, block_text(b).replace("\n", " ")))
        elif b.get("kind") == "heading":
            out.append((i, int(b.get("level", 1)), block_text(b)))
    return out


def normalize_runs(runs):
    """Neighbouring runs with the same format become one; empty runs go."""
    out = []
    for r in runs or []:
        if not r.get("text"):
            continue
        if out and all(out[-1].get(k) == r.get(k) for k in RUN_FLAGS + RUN_VALUES):
            out[-1]["text"] += r["text"]
        else:
            out.append(dict(r))
    return out


def media_used(doc):
    """The media names (media/...) that the blocks point at."""
    return {b["image"] for b in doc.get("blocks", []) if b.get("kind") == "figure" and b.get("image")}


# ---------------------------------------------------------------------------------------------------- checking
def validate(doc):
    """Raises DocError, in plain words, when the document is not one this add-on can use.  A document that passes can be shown, saved and exported."""
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise DocError("This is not an OpenPara document (document.json does not say it is).")
    v = doc.get("version")
    if not isinstance(v, int) or v < 1:
        raise DocError("The document has no version number.")
    if v > VERSION:
        raise DocError(f"This document was made by a newer OpenPara (document version {v}; this one reads up to {VERSION}). Update OpenPara to open it.")
    pg = doc.get("page", {})
    if pg.get("size", "letter") not in PAGE_SIZES:
        raise DocError(f"The page size {pg.get('size')!r} is not known (letter or a4).")
    if not isinstance(doc.get("blocks"), list):
        raise DocError("The document has no list of blocks.")
    seen = set()
    for n, b in enumerate(doc["blocks"], 1):
        where = f"Block {n}"
        if not isinstance(b, dict) or b.get("kind") not in KINDS:
            raise DocError(f"{where} is not a kind of block this add-on knows ({b.get('kind') if isinstance(b, dict) else b!r}).")
        bid = b.get("id")
        if not isinstance(bid, str) or not bid or bid in seen:
            raise DocError(f"{where} has no id, or the same id as another block.")
        seen.add(bid)
        k = b["kind"]
        if k in TEXT_KINDS:
            _check_runs(b.get("runs"), where)
            if b.get("align", "left") not in ALIGNS:
                raise DocError(f"{where} is aligned {b.get('align')!r} (left, center, right or justify).")
            if "line" in b and not (isinstance(b["line"], (int, float)) and not isinstance(b["line"], bool) and LINE_MIN <= b["line"] <= LINE_MAX):
                raise DocError(f"{where} has line spacing {b.get('line')!r} (a multiple of single spacing, {LINE_MIN:g} to {LINE_MAX:g}).")
            if k == "heading" and not 1 <= int(b.get("level", 0)) <= MAX_LEVEL:
                raise DocError(f"{where} is a heading of level {b.get('level')!r} (1 to {MAX_LEVEL}).")
            if k == "list_item" and not 0 <= int(b.get("depth", 0)) <= MAX_DEPTH:
                raise DocError(f"{where} is a list item nested {b.get('depth')!r} deep (0 to {MAX_DEPTH}).")
        elif k == "table":
            rows, cols = b.get("rows"), b.get("cols")
            if not (isinstance(rows, int) and isinstance(cols, int) and 1 <= rows <= 500 and 1 <= cols <= 60):
                raise DocError(f"{where} is a table of {rows!r} rows and {cols!r} columns (1 to 500 rows, 1 to 60 columns).")
            for c in b.get("cells", []):
                if not (0 <= c.get("r", -1) < rows and 0 <= c.get("c", -1) < cols and c.get("r", 0) + c.get("rs", 1) <= rows and c.get("c", 0) + c.get("cs", 1) <= cols):
                    raise DocError(f"{where} has a cell outside its table.")
                _check_runs(c.get("runs"), where + " (a cell)")
            _check_link(b, where)
        elif k == "figure":
            if not MEDIA.match(str(b.get("image", ""))):
                raise DocError(f"{where} is a picture with an unusable file name ({b.get('image')!r}).")
            _check_link(b, where)
    return doc


def _check_link(b, where):
    """A table or picture that follows a Sheets block of the Workbench has "link": {"from": block id, "kind": "table" | "chart", "key": name or chart, "sig": what it was made from}."""
    lk = b.get("link")
    if lk is None:
        return
    if not (isinstance(lk, dict) and lk.get("kind") in ("table", "chart") and all(isinstance(lk.get(k), str) and lk[k] for k in ("from", "key")) and isinstance(lk.get("sig", ""), str)):
        raise DocError(f"{where} has a link to a Sheets block that cannot be read.")


def _check_runs(runs, where):
    if not isinstance(runs, list):
        raise DocError(f"{where} has no text (runs).")
    for r in runs:
        if not isinstance(r, dict) or not isinstance(r.get("text"), str):
            raise DocError(f"{where} has a piece of text that is not text.")
        for k in RUN_COLOURS:
            if r.get(k) is not None and not HEX.match(str(r[k])):
                raise DocError(f"{where} has a colour that is not #rrggbb ({r[k]!r}).")
        if r.get("font") is not None and not (isinstance(r["font"], str) and 0 < len(r["font"]) <= 80):
            raise DocError(f"{where} has a font name that cannot be used ({r['font']!r}).")
        if r.get("size") is not None and not (isinstance(r["size"], (int, float)) and not isinstance(r["size"], bool) and 4 <= r["size"] <= 400):
            raise DocError(f"{where} has a text size that is not between 4 and 400 points ({r['size']!r}).")


def copy_document(doc):
    return copy.deepcopy(doc)
