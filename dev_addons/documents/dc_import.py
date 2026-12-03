"""
dc_import.py - a PDF becomes a document of flowing blocks (dc_model): titles, headings, paragraphs, list items, captions, tables, pictures.  No Qt.

    import_pdf(source, progress=None, dpi=170) -> Imported(doc, media, original, report)

`source` is a path or the bytes of a PDF.  progress(done_pages, total_pages) may return False to cancel (Cancelled is raised).  The PDF is read with PyMuPDF
(the `pymupdf` package; without it Unavailable is raised and says so).

What it does, page by page:
  * reads the text lines with their fonts, sizes and colours, and the thin rules (underlines) and coloured boxes (highlights) from the drawings
  * rebuilds tables from their cell lines (a table with no cell lines is tried from the text positions, and kept as a picture when that is not reliable)
  * keeps pictures, drawings and display equations as pictures (a PNG cropped from the page)
  * reads two-column pages left column, then right column, with full-width lines (a title, a wide figure) in between
  * a page that has no text but a picture is a scan: it is kept as one picture and the import check says that nothing was read (OCR is not part of this)
  * drops page numbers and the lines that repeat at the same place on most pages (running headers and footers)
  * builds paragraphs, headings (by bold or a section number), lists (bullets, numbers, letters) and captions; joins a paragraph that runs over a page break

Every block keeps where it was (prov: page and box) and plain sentences about what was uncertain (notes).  The report says how many blocks of each kind there are
and checks the words: how many of the PDF's words are in the document, how many sit inside pictures, and whether the order is the same.  It is a check, not a promise:
a PDF has no paragraphs, only text placed on a page, so every block here is a reading of the layout.
"""
import collections
import difflib
import re
import time
from collections import namedtuple

import dc_model as M

try:
    import pymupdf
except ImportError:                                  # an older PyMuPDF names itself fitz
    try:
        import fitz as pymupdf
    except ImportError:
        pymupdf = None

Imported = namedtuple("Imported", "doc media original report")
BOLD, ITALIC = 16, 2
MAX_PAGES = 2000
SYMMAP = {0xf0d7: "·", 0xf0b7: "•", 0xf0b1: "±", 0xf0b0: "°", 0xf0a3: "≤", 0xf0b3: "≥", 0xf0b4: "×", 0xf0ae: "→"}
BULLETS = "\u2022\u25aa\u25e6\u00b7"                                                                      # a bullet, a small square, a hollow bullet, a middle dot
MARK = re.compile(r"^(?:[" + BULLETS + r"]|\d{1,2}[.)]|[a-z][.)]|\([a-z0-9]{1,3}\))\s+")
LONE_MARK = re.compile(r"^(?:[" + BULLETS + r"]|\d{1,2}[.)]|[a-z][.)]|\([a-z0-9]{1,3}\))$")
CAP = re.compile(r"^(Table|Figure|Fig\.)\s*[A-Z]?\d+[.:)]", re.I)
SECNUM = re.compile(r"^(\d+(?:\.\d+){0,3})\s+\S")
PAGENO = re.compile(r"\s*(Page\s*)?\d+(\s*of\s*\d+)?\s*", re.I)


class Unavailable(RuntimeError):
    """PyMuPDF is not installed."""


class Cancelled(Exception):
    pass


# ---------------------------------------------------------------------------------------------------- small helpers
def fix_sym(t, unmapped=None):
    out = []
    for ch in t:
        if 0xf000 <= ord(ch) <= 0xf0ff:                              # a private-use symbol of an old Symbol font: the ones we know become what they mean
            if ord(ch) in SYMMAP:
                ch = SYMMAP[ord(ch)]
            elif unmapped is not None:
                unmapped.add(hex(ord(ch)))
        out.append(ch)
    return "".join(out)


def rect_hex(f):
    return "#%02x%02x%02x" % tuple(int(round(v * 255)) for v in f[:3])


def hexcol(c):
    return "#%06x" % c


def is_yellowish(f):
    return f is not None and f[0] > .85 and f[1] > .85 and f[2] < .6


def is_white(f):
    return f is None or (f[0] > .96 and f[1] > .96 and f[2] > .96)


def ov(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(w, 0) * max(h, 0)


def inside(pt, r, pad=1.5):
    return r[0] - pad <= pt[0] <= r[2] + pad and r[1] - pad <= pt[1] <= r[3] + pad


def mid(l):
    return ((l.x0 + l.x1) / 2, (l.y0 + l.y1) / 2)


class Line:
    def __init__(self, bbox, spans):
        self.bbox = tuple(bbox)
        self.spans = spans
        self.text = "".join(s["text"] for s in spans)
        self.x0, self.y0, self.x1, self.y1 = self.bbox
        self.size = max((s["size"] for s in spans if s["text"].strip()), default=11)

    @property
    def blank(self):
        return not self.text.strip()

    @property
    def all_bold(self):
        ss = [s for s in self.spans if s["text"].strip() and not re.fullmatch(r"\d+(\.\d+)*[.)]?", s["text"].strip())]       # a heading's number need not be bold
        return bool(ss) and all(s["flags"] & BOLD or "Bold" in s["font"] for s in ss)


def read_lines(page):
    out, imgs = [], []
    for b in page.get_text("dict")["blocks"]:
        if b["type"] == 1:
            imgs.append(tuple(b["bbox"]))
            continue
        for ln in b["lines"]:
            if ln["spans"]:
                out.append(Line(ln["bbox"], ln["spans"]))
    return join_markers(out), imgs


def join_markers(lines):
    """A bullet or a number that the PDF wrote as a line of its own, with the text of its item as another line on the same baseline, becomes one line (as it reads)."""
    marks = [ln for ln in lines if LONE_MARK.match(ln.text.strip())]
    if not marks:
        return lines
    gone, extra = set(), []
    for m in marks:
        nxt = [n for n in lines if n is not m and id(n) not in gone and abs(n.y0 - m.y0) < 3 and 0 < n.x0 - m.x1 < 40 and not LONE_MARK.match(n.text.strip())]
        if not nxt:
            continue
        n = min(nxt, key=lambda q: q.x0)
        sp = [dict(s) for s in m.spans]
        if not m.text.strip()[:1] in BULLETS:
            sp[-1]["text"] = sp[-1]["text"].rstrip() + " "                                       # "1." and "first step" read as "1. first step"
        gone |= {id(m), id(n)}
        extra.append(Line((min(m.x0, n.x0), min(m.y0, n.y0), max(m.x1, n.x1), max(m.y1, n.y1)), sp + n.spans))
    return [ln for ln in lines if id(ln) not in gone] + extra


def thin_rules(page):
    """Thin filled rectangles or strokes (underlines, table rules) and coloured boxes (highlights, cell fills) from the drawings."""
    rules, fills = [], []
    for d in page.get_drawings():
        r = d["rect"]
        f, c = d.get("fill"), d.get("color")
        if r.height <= 1.6 and r.width > 4:
            rules.append((r.x0, r.y0, r.x1, r.y1, f or c))
        elif f is not None and r.height >= 4 and r.width >= 4 and not is_white(f):
            fills.append((r.x0, r.y0, r.x1, r.y1, f))
    return rules, fills


def runs_of(lines, rules, fills, sep=" ", unmapped=None):
    """The spans of some lines as style runs (dc_model.run), with underline and highlight read from the drawings."""
    runs = []
    for ln in lines:
        for s in ln.spans:
            t = fix_sym(s["text"], unmapped)
            if not t:
                continue
            bb, flags, font = s["bbox"], s["flags"], s["font"]
            st = {"b": bool(flags & BOLD or "Bold" in font), "i": bool(flags & ITALIC or "Italic" in font or "Obli" in font), "u": False, "hl": None,
                  "color": hexcol(s["color"]) if s["color"] not in (0, None) else None, "sup": False, "math": "Math" in font}
            if s["size"] < ln.size * .8 and bb[3] < ln.bbox[3] - 1.5:                       # smaller than its line and raised: a superscript
                st["sup"] = True
            if t.strip():
                for r in rules:                                                             # an underline: a thin rule just under the baseline, under most of the span
                    if bb[3] - 4 <= r[1] <= bb[3] + 2 and min(bb[2], r[2]) - max(bb[0], r[0]) >= .6 * (bb[2] - bb[0]):
                        st["u"] = True
                        break
                for f in fills:                                                             # a highlight: a yellow box behind the span
                    if is_yellowish(f[4]) and ov(bb, f[:4]) >= .6 * (bb[2] - bb[0]) * (bb[3] - bb[1]):
                        st["hl"] = rect_hex(f[4])
                        break
            if runs and all(runs[-1][k] == st[k] for k in st):
                runs[-1]["text"] += t
            else:
                runs.append(dict(text=t, **st))
        if runs and sep == "\n":
            runs[-1]["text"] = runs[-1]["text"].rstrip() + sep
        elif runs and not runs[-1]["text"].endswith(" "):
            runs[-1]["text"] += ("" if runs[-1]["text"].endswith("-") and sep == " " and not runs[-1]["text"].endswith(" -") else sep)
    if runs:
        runs[-1]["text"] = runs[-1]["text"].rstrip()
        runs[0]["text"] = runs[0]["text"].lstrip()
    return [M.run(r["text"], b=r["b"], i=r["i"], u=r["u"], sup=r["sup"], math=r["math"], hl=r["hl"], color=r["color"]) for r in runs if r["text"]]


# ---------------------------------------------------------------------------------------------------- tables
def table_model(tab, lines, fills, unmapped):
    cells = [c for c in tab.cells if c and (c[2] - c[0]) >= 8 and (c[3] - c[1]) >= 6]              # the borders are drawn as 5 pt boxes: they are not cells
    xs = sorted({round(c[0], 0) for c in cells} | {round(c[2], 0) for c in cells})
    ys = sorted({round(c[1], 0) for c in cells} | {round(c[3], 0) for c in cells})

    def merge(v):
        out = []
        for a in v:
            if not out or a - out[-1] > 8:
                out.append(a)
        return out
    xs, ys = merge(xs), merge(ys)

    def idx(v, edges):
        return min(range(len(edges)), key=lambda i: abs(edges[i] - v))
    grid = []
    for c in sorted(cells, key=lambda c: (round(c[1]), c[0])):
        c0, c1, r0, r1 = idx(c[0], xs), idx(c[2], xs), idx(c[1], ys), idx(c[3], ys)
        if c1 <= c0 or r1 <= r0:
            continue
        mine = sorted([ln for ln in lines if inside(mid(ln), c, 1)], key=lambda ln: (round(ln.y0), ln.x0))
        best = None
        for f in fills:
            a = ov(c, f[:4])
            if a >= .25 * (c[2] - c[0]) * (c[3] - c[1]) and (best is None or (f[2] - f[0]) * (f[3] - f[1]) < best[0]):
                best = ((f[2] - f[0]) * (f[3] - f[1]), rect_hex(f[4]))
        align = "center"
        if mine:
            cx, lx, rx = (c[0] + c[2]) / 2, min(ln.x0 for ln in mine), max(ln.x1 for ln in mine)
            align = "left" if lx - c[0] < 4 and (c[2] - rx) > 8 else ("center" if abs((lx + rx) / 2 - cx) < 6 else "right")
        grid.append({"r": r0, "c": c0, "rs": r1 - r0, "cs": c1 - c0, "runs": runs_of(mine, [], fills, unmapped=unmapped), "fill": best[1] if best else None, "align": align})
    used = [ln for ln in lines if any(inside(mid(ln), c, 1) for c in cells)]
    return {"rows": len(ys) - 1, "cols": len(xs) - 1, "cells": grid}, used


# ---------------------------------------------------------------------------------------------------- paragraphs
def para_blocks(page_no, lines, left, right, centre_w, carry=None):
    """The text lines of one page (or one column of it), without tables and pictures -> raw blocks (dicts that still hold their lines)."""
    blocks, cur = [], None
    lines = [ln for ln in lines if not ln.blank]
    lines.sort(key=lambda ln: (round(ln.y0, 0), ln.x0))

    def close():
        nonlocal cur
        if cur:
            blocks.append(cur)
            cur = None

    prev = None
    if carry and lines:
        f0 = lines[0]
        t0 = f0.text.strip()
        if not MARK.match(t0) and not CAP.match(t0) and not f0.all_bold and not f0.spans[0]["font"].startswith("Symbol"):
            if carry["t"] == "li" and abs(f0.x0 - carry["text_x"]) <= 4:
                cur = dict(t="li", cont=True, page=page_no, lines=[f0], marker=carry["marker"], depth_x=carry["depth_x"], text_x=carry["text_x"], align="left")
                prev, lines = f0, lines[1:]
            elif carry["t"] == "p" and f0.x0 - left < 6:
                cur = dict(t="p", cont=True, page=page_no, lines=[f0], align="left", indent=0)
                prev, lines = f0, lines[1:]
    for ln in lines:
        txt = ln.text.strip()
        centered = abs((ln.x0 + ln.x1) / 2 - centre_w / 2) < 8 and ln.x0 > left + 8 and ln.x1 < right - 8
        gap = (ln.y0 - prev.y1) if prev else 99
        is_cap = bool(CAP.match(txt))
        m = MARK.match(txt)
        first = ln.spans[0]
        bullet = first["font"].startswith(("Symbol", "Wingdings")) or txt[:1] in BULLETS
        if bullet or (m and ln.x0 > left + 8 and not txt[:2].isalpha()):
            body = [s for s in ln.spans if s["text"].strip()][1:] if bullet else None
            tx = body[0]["bbox"][0] if body else ln.x0 + 18
            close()
            if bullet and len(ln.spans) > 1:
                ln = Line(ln.bbox, ln.spans[1:])
            cur = dict(t="li", page=page_no, lines=[ln], marker=("•" if bullet else m.group(0).strip()), depth_x=ln.x0 if not bullet else first["bbox"][0], text_x=tx, align="left")
            prev = ln
            continue
        if is_cap:
            close()
            cur = dict(t="caption", page=page_no, lines=[ln], align="center" if centered else "left")
            prev = ln
            continue
        if cur and cur["t"] == "li" and abs(ln.x0 - cur["text_x"]) <= 4 and gap < ln.size * .7 and not m and not bullet:
            cur["lines"].append(ln)
            prev = ln
            continue
        starts_new = prev is None or gap > ln.size * .45
        head = ln.all_bold and len(txt) <= 90 and not txt.endswith((".", ",")) and not is_cap and starts_new
        if head or (centered and ln.all_bold and starts_new) or (centered and ln.all_bold and cur and cur["t"] == "title"):
            kind = "title" if (centered and ln.all_bold) else "h"
            if cur and cur["t"] == kind == "title" and gap < ln.size * .5:
                cur["lines"].append(ln)
            else:
                close()
                cur = dict(t=kind, page=page_no, lines=[ln], align="center" if centered else "left", level=(1 if ln.size >= 13.5 else 2 if ln.size >= 11.5 else 3) if kind == "h" else 0)
                sec = SECNUM.match(txt)
                if sec and kind == "h":
                    cur["level"] = min(sec.group(1).count(".") + 1, 3)
            prev = ln
            continue
        if cur and cur["t"] == "li":
            if abs(ln.x0 - cur["text_x"]) <= 4 and gap < ln.size * .7:
                cur["lines"].append(ln)
                prev = ln
                continue
            close()
        if cur and cur["t"] in ("h", "title"):
            close()
        if cur and cur["t"] == "caption":
            if gap < ln.size * .5 and abs(ln.x0 - cur["lines"][-1].x0) < 12:
                cur["lines"].append(ln)
                prev = ln
                continue
            close()
        indent = ln.x0 - left
        new = (cur is None) or gap > ln.size * .45 or (6 <= indent <= 40 and cur["t"] == "p")
        if centered and not new and cur["align"] != "center":
            new = True
        if new:
            close()
            cur = dict(t="p", page=page_no, lines=[ln], align="center" if centered else "left", indent=max(0, indent) if indent > 6 else 0)
        else:
            cur["lines"].append(ln)
        prev = ln
    close()
    for b in blocks:                                                                      # justified: most lines but the last reach the right margin
        if b["t"] == "p" and b["align"] == "left" and len(b["lines"]) >= 2:
            body = b["lines"][:-1]
            if sum(1 for ln in body if ln.x1 >= right - 4) >= .7 * len(body):
                b["align"] = "justify"
    return blocks


# ---------------------------------------------------------------------------------------------------- columns, headers and footers
def find_gutter(lines, page_w):
    """The x of the empty strip between two text columns, or None.  Lines wider than 60 % of the page do not count against it, and neither do a few narrow ones
    that cross it (a short centred title)."""
    narrow = [ln for ln in lines if not ln.blank and (ln.x1 - ln.x0) < .6 * page_w]
    if len(narrow) < 16:
        return None
    allow = max(2, int(.04 * len(narrow)))
    best = None
    x = .3 * page_w
    while x <= .7 * page_w:
        crossing = [ln for ln in narrow if ln.x0 < x < ln.x1]
        if len(crossing) <= allow:
            side = [ln for ln in narrow if ln not in crossing]
            lefts, rights = [ln for ln in side if ln.x1 <= x], [ln for ln in side if ln.x0 >= x]
            if len(lefts) >= 8 and len(rights) >= 8 and len(lefts) >= .25 * len(narrow) and len(rights) >= .25 * len(narrow):
                gap_l, gap_r = max(ln.x1 for ln in lefts), min(ln.x0 for ln in rights)
                if gap_r - gap_l >= 6 and (best is None or gap_r - gap_l > best[1]):
                    best = ((gap_l + gap_r) / 2, gap_r - gap_l)
        x += 2
    return best[0] if best else None


def running_text(doc, n_pages):
    """Texts that repeat at the same height on at least half of the pages (and on three or more): running headers, footers, page numbers.  -> {(text, y)}"""
    if n_pages < 3:
        return set()
    seen = collections.defaultdict(set)
    for pn, pg in enumerate(doc, 1):
        h = pg.rect.height
        for ln in read_lines(pg)[0]:
            if ln.y0 < 60 or ln.y1 > h - 60:
                key = (re.sub(r"\d+", "#", ln.text.strip()), round(ln.y0 / 4))
                if key[0]:
                    seen[key].add(pn)
    need = max(3, (n_pages + 1) // 2)
    return {k for k, v in seen.items() if len(v) >= need}


# ---------------------------------------------------------------------------------------------------- the document
def _words(s):
    return re.findall(r"\w+", s.lower())


def import_pdf(source, progress=None, dpi=170):
    if pymupdf is None:
        raise Unavailable("Importing a PDF needs the PyMuPDF package (pymupdf), which is not installed here.")
    if isinstance(source, (bytes, bytearray)):
        data, name = bytes(source), "document.pdf"
    else:
        import os
        name = os.path.basename(str(source))
        with open(source, "rb") as f:
            data = f.read()
    try:
        pdf = pymupdf.open(stream=data, filetype="pdf")
    except Exception as ex:                                                                          # noqa: BLE001 - PyMuPDF has several error types for a file that is not a PDF
        raise M.DocError(f"{name} cannot be read as a PDF ({str(ex).splitlines()[0] if str(ex) else type(ex).__name__}).")
    if pdf.needs_pass:
        raise M.DocError("This PDF is protected with a password; it cannot be imported.")
    n_pages = len(pdf)
    if n_pages == 0 or n_pages > MAX_PAGES:
        raise M.DocError("This PDF has no pages." if n_pages == 0 else f"This PDF has {n_pages} pages; the import takes up to {MAX_PAGES}.")
    t_all = time.time()
    doc = M.new_document(name.rsplit(".", 1)[0])
    media, notes, unmapped = {}, [], set()
    if pdf[0].rect.width < 600 and pdf[0].rect.height > 830:
        doc["page"]["size"] = "a4"
    # body margins from the lines of the whole document
    xs0, xs1 = [], []
    for pg in pdf:
        for ln in read_lines(pg)[0]:
            if len(ln.text.strip()) > 40:
                xs0.append(round(ln.x0))
                xs1.append(round(ln.x1))
    left = min(xs0) if xs0 else 72
    right = max(set(xs1), key=xs1.count) if xs1 else pdf[0].rect.width - 72
    repeating = running_text(pdf, n_pages)
    all_blocks, carry = [], None
    pic_words = run_words = 0
    n_scan = n_cols = 0
    for pn, pg in enumerate(pdf, 1):
        if progress and progress(pn - 1, n_pages) is False:
            raise Cancelled("cancelled")
        lines, imgs = read_lines(pg)
        rules, fills = thin_rules(pg)
        ph = pg.rect.height
        keep = [ln for ln in lines if not ((re.sub(r"\d+", "#", ln.text.strip()), round(ln.y0 / 4)) in repeating
                                           or (PAGENO.fullmatch(ln.text) and (ln.y0 < 50 or ln.y0 > ph - 50)))]
        run_words += sum(len(_words(ln.text)) for ln in lines if ln not in keep)                      # page numbers, running headers and footers: left out on purpose
        lines = keep
        # --- tables
        tabs = []
        try:
            for tb in pg.find_tables().tables:
                if tb.row_count >= 2 and tb.col_count >= 2 and len([c for c in tb.cells if c]) >= 4:
                    tabs.append(tb)
        except Exception as ex:                                                                     # noqa: BLE001 - a page that cannot be searched for tables still has its text
            notes.append(f"Page {pn}: looking for tables failed ({ex}); the page was read as text.")
        fixed, as_pic = [], []
        for tb in tabs:
            worst = max((sum(1 for ln in lines if inside(mid(ln), c, 1)) for c in tb.cells if c), default=0)
            if worst >= 6:
                try:
                    alt = [t for t in pg.find_tables(clip=tb.bbox, strategy="text").tables if t.row_count >= 3 and t.col_count >= 2]
                except Exception:                                                                   # noqa: BLE001
                    alt = []
                if alt:
                    t2 = max(alt, key=lambda t: t.row_count * t.col_count)
                    cs = [c for c in t2.cells if c]
                    loose = [ln for ln in lines if inside(mid(ln), tb.bbox, 1) and not any(inside(mid(ln), c, 1) for c in cs)]
                    if not loose:
                        t2._rebuilt = True
                        fixed.append(t2)
                        continue
                notes.append(f"Page {pn}: a table without cell lines could not be rebuilt reliably; it is kept as a picture.")
                as_pic.append(list(tb.bbox))
                continue
            fixed.append(tb)
        tabs = fixed
        # --- pictures and drawings that are not table lines or underlines
        figs = [list(r) for r in imgs] + as_pic
        tb_boxes = [tuple(t.bbox) for t in tabs]
        for r in pg.cluster_drawings():
            rr = tuple(r)
            if (rr[2] - rr[0]) < 40 or (rr[3] - rr[1]) < 25:
                continue
            if any(ov(rr, tbb) > .5 * (rr[2] - rr[0]) * (rr[3] - rr[1]) for tbb in tb_boxes):
                continue
            figs.append(list(rr))
        merged = True
        while merged:
            merged = False
            for i in range(len(figs)):
                for j in range(i + 1, len(figs)):
                    if ov(figs[i], figs[j]) > 0:
                        a, b = figs[i], figs[j]
                        figs[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                        del figs[j]
                        merged = True
                        break
                if merged:
                    break
        used = set()
        page_blocks = []
        for tb in tabs:
            tm, ul = table_model(tb, lines, fills, unmapped)
            used |= {id(ln) for ln in ul}
            first = [c for c in tm["cells"] if c["r"] == 0]
            hdr = bool(first) and all(c["runs"] and all(r.get("b") for r in c["runs"]) for c in first if c["runs"]) and any(c["runs"] for c in first)
            b = M.new_block(doc, "table", rows=max(tm["rows"], 1), cols=max(tm["cols"], 1), header=hdr, cells=tm["cells"])
            b["prov"] = {"page": pn, "bbox": [round(v, 1) for v in tb.bbox]}
            b["notes"] = ["Table rebuilt from the text positions (it has no vertical lines); check it." if getattr(tb, "_rebuilt", False) else "Table rebuilt from its lines."]
            page_blocks.append(b)
        for k, f in enumerate(figs):
            ins = [ln for ln in lines if inside(mid(ln), f, 2)]
            used |= {id(ln) for ln in ins}
            pic_words += sum(len(_words(ln.text)) for ln in ins)
            top = f[1] + .5 if f in as_pic else f[1] - 2                                          # a table cut out of the page starts under its caption
            clip = pymupdf.Rect(f[0] - 2, top, f[2] + 2, f[3] + 2) & pg.rect
            if clip.is_empty:
                continue
            iname = f"media/p{pn:03d}_fig{k + 1}.png"
            media[iname] = pg.get_pixmap(dpi=dpi, clip=clip).tobytes("png")
            nt = ["Kept as a picture" + (f" ({len(ins)} text lines are inside it)." if ins else ".")]
            if f in as_pic:
                nt = ["A table without cell lines: kept as a picture; rebuild it by hand."]
            side = [ln for ln in lines if id(ln) not in used and f[1] - 4 < ln.y0 < f[3] and (ln.x1 < f[0] + 4 or ln.x0 > f[2] - 4)]
            if len(side) >= 3:
                nt.append("Text was wrapped round it; here it sits between paragraphs.")
            b = M.new_block(doc, "figure", image=iname, w=round(f[2] - f[0], 1), h=round(f[3] - f[1], 1))
            b["prov"] = {"page": pn, "bbox": [round(v, 1) for v in f]}
            b["notes"] = nt
            b["_wrapped"] = len(side) >= 3
            page_blocks.append(b)

        def mathy(ln):
            ch = [(len(sp["text"].strip()), "Math" in sp["font"]) for sp in ln.spans if sp["text"].strip()]
            tot = sum(n for n, _ in ch)
            return tot > 0 and sum(n for n, m_ in ch if m_) >= .5 * tot and (ln.x1 - ln.x0) < .75 * (right - left)
        zones = []
        for ln in sorted([x for x in lines if id(x) not in used and mathy(x)], key=lambda x: x.y0):
            if zones and ln.y0 - zones[-1][3] < 16:
                z = zones[-1]
                z[0], z[1], z[2], z[3] = min(z[0], ln.x0), min(z[1], ln.y0), max(z[2], ln.x1), max(z[3], ln.y1)
            else:
                zones.append([ln.x0, ln.y0, ln.x1, ln.y1])
        for z in zones:
            z = [min(z[0], left + 20), z[1] - 2, max(z[2], right - 20), z[3] + 2]                    # the whole line width, so the equation keeps its place
            inz = [ln for ln in lines if id(ln) not in used and inside(mid(ln), z, 0)]
            if len(inz) < 2 and not any(mathy(ln) for ln in inz):
                continue
            used |= {id(ln) for ln in inz}
            pic_words += sum(len(_words(ln.text)) for ln in inz)
            iname = f"media/p{pn:03d}_eq{sum(1 for b in page_blocks if b['kind'] == 'figure') + 1}.png"
            media[iname] = pg.get_pixmap(dpi=dpi, clip=pymupdf.Rect(*z) & pg.rect).tobytes("png")
            b = M.new_block(doc, "figure", image=iname, w=round(z[2] - z[0], 1), h=round(z[3] - z[1], 1), eq=True)
            b["prov"] = {"page": pn, "bbox": [round(v, 1) for v in z]}
            b["notes"] = [f"Display maths ({len(inz)} text lines): kept as a picture."]
            page_blocks.append(b)
        rest = [ln for ln in lines if id(ln) not in used]
        # --- a scan: no text at all, but a picture
        if not lines and (imgs or figs):
            n_scan += 1
            notes.append(f"Page {pn} has no text, only a picture (a scan?). It is kept as a picture; the text was not read.")
        # --- reading order: one column, or two with full-width things (a title, a wide figure or table) between them
        gx = find_gutter(rest, pg.rect.width)
        seps = []                                                                                     # full-width things, top to bottom: {"y0", "y1", "lines": [...] or None, "block": ...}
        if gx is not None:
            n_cols += 1
            for ln in sorted([x for x in rest if x.x0 < gx < x.x1], key=lambda x: x.y0):
                if seps and seps[-1]["lines"] is not None and ln.y0 - seps[-1]["y1"] < ln.size:       # lines of one title stay together
                    seps[-1]["lines"].append(ln)
                    seps[-1]["y1"] = max(seps[-1]["y1"], ln.y1)
                else:
                    seps.append({"y0": ln.y0, "y1": ln.y1, "lines": [ln], "block": None})
            for b in page_blocks:
                bx = b["prov"]["bbox"]
                if bx[0] < gx < bx[2]:
                    seps.append({"y0": bx[1], "y1": bx[3], "lines": None, "block": b})
            seps.sort(key=lambda sp: sp["y0"])
        def band_of(y0):
            return sum(1 for sp in seps if sp["y1"] <= y0 + 1)
        groups = []                                                                                   # (key, lines, left, right, centre width); keys sort in reading order
        if gx is None:
            groups.append(((0, 0), rest, left, right, pg.rect.width))
        else:
            in_cols = [ln for ln in rest if not (ln.x0 < gx < ln.x1)]
            for k in range(len(seps) + 1):
                y_lo = seps[k - 1]["y1"] if k else -1e9
                y_hi = seps[k]["y0"] if k < len(seps) else 1e9
                for side in (0, 1):
                    part = [ln for ln in in_cols if y_lo - 1 <= ln.y0 < y_hi - 1 and ((ln.x1 <= gx) == (side == 0))]
                    if part:
                        groups.append(((k, side), part, min(ln.x0 for ln in part), max(ln.x1 for ln in part), min(ln.x0 for ln in part) + max(ln.x1 for ln in part)))
                if k < len(seps):
                    seps[k]["key"] = (k, 2)
                    if seps[k]["lines"]:
                        groups.append(((k, 2), seps[k]["lines"], left, right, pg.rect.width))
        raw_all = []
        for key, grp, gl, gr, cw in groups:
            for b in para_blocks(pn, grp, gl, gr, cw, carry if key == groups[0][0] else None):
                b["_key"] = key
                raw_all.append(b)
            if key == groups[0][0]:
                carry = None
        for b in raw_all:
            ls = b.pop("lines")
            bbox = [round(min(ln.x0 for ln in ls), 1), round(min(ln.y0 for ln in ls), 1), round(max(ln.x1 for ln in ls), 1), round(max(ln.y1 for ln in ls), 1)]
            runs = runs_of(ls, rules, fills, sep="\n" if b["t"] == "title" else " ", unmapped=unmapped)
            if b["t"] == "li" and runs:
                mk = b["marker"]
                if runs[0]["text"].lstrip().startswith(mk):
                    runs[0]["text"] = runs[0]["text"].lstrip()[len(mk):].lstrip()
            kind = {"p": "paragraph", "h": "heading", "title": "title", "li": "list_item", "caption": "caption"}[b["t"]]
            kw = {"runs": [r for r in runs if r["text"]], "align": b.get("align", "left")}
            if kind == "heading":
                kw["level"] = b.get("level", 1)
            if kind == "list_item":
                kw["ordered"] = b["marker"] != "\u2022"
                kw["depth"] = max(0, min(M.MAX_DEPTH, int((b["depth_x"] - left) // 20)))
            nb = M.new_block(doc, kind, **kw)
            if kind == "paragraph" and b.get("indent"):
                nb["indent"] = round(b["indent"], 1)
            nb["prov"] = {"page": b["page"], "bbox": bbox}
            nb["notes"] = ["Maths is kept as text characters."] if any(r.get("math") for r in runs) else []
            nb["_cont"] = bool(b.get("cont"))
            nb["_y"] = (*b["_key"], bbox[1], bbox[0])
            nb["_ll"] = ls[-1]
            page_blocks.append(nb)
        for b in page_blocks:                                                                          # tables and pictures: their place among the columns
            if "_y" in b:
                continue
            bx = b["prov"]["bbox"]
            if gx is None:
                b["_y"] = (0, 0, bx[1], bx[0])
            else:
                sp = next((q for q in seps if q["block"] is b), None)
                key = sp["key"] if sp else (band_of(bx[1]), 0 if (bx[0] + bx[2]) / 2 < gx else 1)
                b["_y"] = (*key, bx[1], bx[0])
        for b in page_blocks:                                                                          # a picture the text wrapped round stays right after the paragraph it floated in
            if b.get("_wrapped"):
                host = [q for q in page_blocks if q["kind"] in ("paragraph", "list_item") and "_ll" in q and q["prov"]["bbox"][1] <= b["prov"]["bbox"][1] <= q["prov"]["bbox"][3]]
                if host:
                    b["_y"] = (host[0]["_y"][0], host[0]["_y"][1], host[0]["prov"]["bbox"][3] + .01, b["prov"]["bbox"][0])
                    b["notes"].append("Floating: it stays right after the paragraph it sat in.")
        page_blocks.sort(key=lambda b: (b["_y"][0], b["_y"][1], round(b["_y"][2]), b["_y"][3]))
        # --- does the last paragraph go on over the page break?
        carry = None
        texty = [b for b in page_blocks if b["kind"] in ("paragraph", "list_item")]
        if texty and page_blocks[-1] is texty[-1]:
            ll = texty[-1]["_ll"]
            if ll.x1 >= right - 6 and not ll.text.strip().endswith((".", ":", "?", "!")):
                kind = texty[-1]["kind"]
                carry = dict(t="li" if kind == "list_item" else "p", text_x=ll.x0, marker="•" if not texty[-1].get("ordered") else "1.", depth_x=ll.x0)
        all_blocks.extend(page_blocks)
    if progress:
        progress(n_pages, n_pages)
    # --- a paragraph that runs over a page break is one paragraph
    out, joined = [], 0
    for b in all_blocks:
        p = out[-1] if out else None
        if b.get("_cont") and p and p["kind"] == b["kind"] and p["kind"] in ("paragraph", "list_item"):
            p["runs"][-1]["text"] += " "
            p["runs"].extend(b["runs"])
            p["notes"].append(f"Joined over the page break (pages {p['prov']['page']} and {b['prov']['page']}).")
            joined += 1
            continue
        out.append(b)
    for b in out:
        for k in [k for k in b if k.startswith("_")]:
            del b[k]
        if "runs" in b:
            b["runs"] = M.normalize_runs(b["runs"])
    doc["blocks"] = out
    doc.pop("_last_id", None)
    # --- the check: do the PDF's words come back?
    orig = []
    for pg in pdf:
        orig += _words(pg.get_text())
    got = []
    for b in out:
        if b["kind"] in M.TEXT_KINDS or b["kind"] == "table":
            got += _words(M.block_text(b))
    cnt = collections.Counter(orig)
    cnt.subtract(collections.Counter(got))
    lost = sum(v for v in cnt.values() if v > 0)
    extra = -sum(v for v in cnt.values() if v < 0)
    n_cmp = min(len(orig), len(got), 20000)
    ratio = difflib.SequenceMatcher(None, orig[:n_cmp], got[:n_cmp], autojunk=False).ratio() if n_cmp else 1.0
    kinds = {k: sum(1 for b in out if b["kind"] == k) for k in M.KINDS}
    if unmapped:
        notes.append("Some symbols of an old font could not be translated (" + ", ".join(sorted(unmapped)[:6]) + "); they may show as odd characters.")
    report = {"pages": n_pages, "seconds": round(time.time() - t_all, 1), "blocks": kinds, "joined_over_page_breaks": joined, "scanned_pages": n_scan, "two_column_pages": n_cols,
              "words_in_pdf": len(orig), "words_in_document": len(got), "words_in_pictures": pic_words, "words_left_out_as_page_furniture": run_words, "words_not_found": max(0, lost - pic_words - run_words),
              "words_extra": extra, "order_same": round(ratio, 3), "order_checked_words": n_cmp, "notes": notes}
    doc["source"] = {"kind": "pdf", "name": name, "pages": n_pages, "imported": M.now_text(), "report": report}
    M.validate(doc)
    return Imported(doc, media, data, report)
