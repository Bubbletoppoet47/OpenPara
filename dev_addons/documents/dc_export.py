"""
dc_export.py - a document (dc_model) as a PDF, and as HTML.  No Qt.

    to_html(doc, media_prefix="")     the document as one HTML string (what the PDF is made from); pictures are <img src="media/...">
    to_pdf(doc, media, path=None)     -> the PDF bytes (also written to `path` when it is given).  Letter or A4 by doc["page"], margins from doc["page"]["margin_pt"].

This is the older, model-only route (no Qt).  The Documents tab's "Save as PDF" no longer uses it: it prints the page's own layout (dc_qtpdf), so that the PDF has the pages of the screen;
this one lays the text out again with PyMuPDF's Story, which breaks lines and pages in its own way.  It stays for what has no page open.
The PDF is laid out by PyMuPDF's Story (flowing text over as many pages as it takes).  It keeps headings, bold, italic, underline, super- and subscript, colours, highlights,
alignment, bullet and numbered lists (nested), tables with their borders and cell fills, pictures and page breaks.  Fonts are the PDF base fonts (Helvetica-like) unless the
system has a better match for what a run says.  The PDF has a title, and the headings become its outline (bookmarks).
"""
import html as _html
import io

import dc_model as M

try:
    import pymupdf
except ImportError:
    try:
        import fitz as pymupdf
    except ImportError:
        pymupdf = None

CSS = """
body { font-family: Helvetica, Arial, sans-serif; font-size: 11pt; line-height: 1.25; color: black; }
p { margin: 0 0 6pt 0; }
h1 { font-size: 18pt; margin: 14pt 0 6pt 0; } h2 { font-size: 14pt; margin: 12pt 0 5pt 0; } h3 { font-size: 12pt; margin: 10pt 0 4pt 0; }
h4 { font-size: 11pt; margin: 8pt 0 3pt 0; } h5 { font-size: 11pt; font-style: italic; margin: 8pt 0 3pt 0; } h6 { font-size: 10pt; margin: 8pt 0 3pt 0; }
p.title { font-size: 22pt; font-weight: bold; margin: 0 0 12pt 0; }
p.caption { font-size: 10pt; margin: 3pt 0 9pt 0; }
li { margin: 0 0 3pt 0; }
table { border-collapse: collapse; margin: 6pt 0 9pt 0; }
td, th { border: 0.6pt solid black; padding: 2pt 4pt; font-size: 10pt; }
th { font-weight: bold; }
div.fig { margin: 6pt 0; }
"""


def _esc(t):
    return _html.escape(t, quote=False).replace("\n", "<br>")


def run_html(r):
    t = _esc(r.get("text", ""))
    if r.get("sup"):
        t = f"<sup>{t}</sup>"
    elif r.get("sub"):
        t = f"<sub>{t}</sub>"
    if r.get("b"):
        t = f"<b>{t}</b>"
    if r.get("i"):
        t = f"<i>{t}</i>"
    if r.get("u"):
        t = f"<u>{t}</u>"
    st = []
    if r.get("color"):
        st.append(f"color:{r['color']}")
    if r.get("hl"):
        st.append(f"background-color:{r['hl']}")
    if r.get("font"):
        st.append(f"font-family:'{r['font']}'")
    if r.get("size"):
        st.append(f"font-size:{float(r['size']):g}pt")
    return f'<span style="{";".join(st)}">{t}</span>' if st else t


def runs_html(runs):
    return "".join(run_html(r) for r in runs or [])


def _style(b):
    st = []
    if b.get("align", "left") != "left":
        st.append(f"text-align:{b['align']}")
    if b.get("indent"):
        st.append(f"text-indent:{float(b['indent']):.0f}pt")
    if b.get("line") and abs(float(b["line"]) - 1.0) > 0.004:
        st.append(f"line-height:{1.25 * float(b['line']):g}")                  # (single spacing is the body's 1.25)
    return f' style="{";".join(st)}"' if st else ""


def table_html(b):
    grid = {(c["r"], c["c"]): c for c in b.get("cells", [])}
    covered = set()
    for c in b.get("cells", []):
        for rr in range(c["r"], c["r"] + c.get("rs", 1)):
            for cc in range(c["c"], c["c"] + c.get("cs", 1)):
                if (rr, cc) != (c["r"], c["c"]):
                    covered.add((rr, cc))
    rows = []
    for r in range(b["rows"]):
        tds = []
        for c in range(b["cols"]):
            if (r, c) in covered:
                continue
            cell = grid.get((r, c))
            tag = "th" if (b.get("header") and r == 0) else "td"
            if not cell:
                tds.append(f"<{tag}></{tag}>")
                continue
            st = f"text-align:{cell.get('align', 'left')}" + (f";background-color:{cell['fill']}" if cell.get("fill") else "")
            span = (f' rowspan="{cell["rs"]}"' if cell.get("rs", 1) > 1 else "") + (f' colspan="{cell["cs"]}"' if cell.get("cs", 1) > 1 else "")
            tds.append(f'<{tag}{span} style="{st}">{runs_html(cell.get("runs")) or "&nbsp;"}</{tag}>')
        rows.append("<tr>" + "".join(tds) + "</tr>")
    return "<table>" + "".join(rows) + "</table>"


def to_html(doc):
    out, lists = [], []                                   # lists: the open <ul>/<ol> tags, outermost first; the <li> of every level is open

    def close_lists():
        while lists:
            out.append(f"</li></{lists.pop()}>")

    def add_item(depth, tag, inner):
        depth += 1
        while len(lists) > depth:
            out.append(f"</li></{lists.pop()}>")
        if len(lists) == depth:
            if lists[-1] == tag:
                out.append("</li>")
            else:                                         # a bulleted item after a numbered one (or the other way round) at the same level starts a new list
                out.append(f"</li></{lists.pop()}><{tag}>")
                lists.append(tag)
        while len(lists) < depth:
            lists.append(tag)
            out.append(f"<{tag}>")
            if len(lists) < depth:
                out.append("<li>")                        # a list nested two deep in one step: an empty item holds the first
        out.append("<li>" + inner)
    for b in doc.get("blocks", []):
        k = b.get("kind")
        if k != "list_item":
            close_lists()
        if k == "title":
            out.append(f'<p class="title"{_style(b)}>{runs_html(b.get("runs"))}</p>')
        elif k == "heading":
            n = min(max(int(b.get("level", 1)), 1), 6)
            out.append(f"<h{n}{_style(b)}>{runs_html(b.get('runs'))}</h{n}>")
        elif k == "paragraph":
            out.append(f"<p{_style(b)}>{runs_html(b.get('runs')) or '&nbsp;'}</p>")
        elif k == "caption":
            out.append(f'<p class="caption"{_style(b)}>{runs_html(b.get("runs"))}</p>')
        elif k == "list_item":
            add_item(int(b.get("depth", 0)), "ol" if b.get("ordered") else "ul", runs_html(b.get("runs")))
        elif k == "table":
            out.append(table_html(b))
        elif k == "figure":
            w = max(10.0, float(b.get("w", 200)))
            out.append(f'<div class="fig" style="text-align:center"><img src="{_html.escape(b["image"])}" width="{w:.0f}"></div>')
        elif k == "page_break":
            out.append('<p style="page-break-after:always;margin:0">&nbsp;</p>')
    close_lists()
    return f"<html><head><style>{CSS}</style></head><body>" + "\n".join(out) + "</body></html>"


def to_pdf(doc, media, path=None):
    """The document as PDF bytes.  Pictures that are wider than the page are scaled down to fit."""
    if pymupdf is None:
        raise RuntimeError("Saving as PDF needs the PyMuPDF package (pymupdf), which is not installed here.")
    M.validate(doc)
    page = doc.get("page", {})
    size = page.get("size", "letter")
    margin = float(page.get("margin_pt", 72))
    mediabox = pymupdf.paper_rect(size)
    where = mediabox + (margin, margin, -margin, -margin)
    avail = where.width
    fitted = M.copy_document(doc)
    for b in fitted["blocks"]:
        if b.get("kind") == "figure" and b.get("w", 0) > avail:
            b["h"] = b["h"] * avail / b["w"]
            b["w"] = avail
    arch = pymupdf.Archive()
    for name, data in media.items():
        arch.add(data, name)
    story = pymupdf.Story(html=to_html(fitted), archive=arch)
    bio = io.BytesIO()
    out = pymupdf.DocumentWriter(bio)
    more = 1
    pages = 0
    while more:
        dev = out.begin_page(mediabox)
        more, _filled = story.place(where)
        story.draw(dev)
        out.end_page()
        pages += 1
        if pages > 5000:
            raise RuntimeError("The document is far too long to save as a PDF.")
    out.close()
    data = bio.getvalue()
    # a title and the headings as bookmarks
    pdf = pymupdf.open(stream=data, filetype="pdf")
    pdf.set_metadata({"title": doc.get("title", ""), "producer": "OpenPara Documents"})
    toc = _toc(fitted, pdf)
    if toc:
        pdf.set_toc(toc)
    data = pdf.tobytes(garbage=3, deflate=True)
    pdf.close()
    if path:
        with open(path, "wb") as f:
            f.write(data)
    return data


def _toc(doc, pdf):
    """[[level, title, page]] for the headings: the page is found by searching for the heading's text from the page the last one was on."""
    toc, page = [], 0
    last = 0
    for b in doc.get("blocks", []):
        if b.get("kind") != "heading":
            continue
        text = M.block_text(b).strip()
        if not text:
            continue
        for pn in range(page, len(pdf)):
            if pdf[pn].search_for(text[:60]):
                page = pn
                break
        lvl = min(int(b.get("level", 1)), last + 1) if toc else 1
        toc.append([lvl, text[:120], page + 1])
        last = lvl
    return toc
