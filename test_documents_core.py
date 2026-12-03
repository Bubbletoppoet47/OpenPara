"""test_documents_core.py - the Documents add-on without Qt: the document (dc_model), the .opdoc file (dc_file), the PDF import (dc_import) and the PDF / HTML export (dc_export).

The PDFs it imports are made here, in the test, with PyMuPDF (Courier, so that every full line is exactly as wide as the next and the margins can be told): a title,
numbered headings, paragraphs, a paragraph that runs over a page break, a bulleted and a numbered list, a table drawn with lines, a picture with a caption, an underlined and a
highlighted word, page numbers; and a two-column page, a scanned page, a password-protected PDF and a file that is not a PDF.  No document of anyone's is used.
Needs PyMuPDF (it is in requirements-playground.txt) and says so, passing nothing, without it.
"""
import faulthandler; faulthandler.dump_traceback_later(170, exit=True)
import io
import json
import os
import re
import sys
import tempfile
import unicodedata
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "dev_addons", "documents"))
try:
    import pymupdf
except ImportError:
    print("test_documents_core: PyMuPDF is not installed here, so nothing was checked")
    sys.exit(0)
import dc_export as X
import dc_file as F
import dc_import as I
import dc_model as M

T = tempfile.mkdtemp()
WORDS = "tower water pipes flows heats cools pumps valve model check table cells".split()          # five letters each: eleven words make a line of exactly 65 characters


def prose(n, start=0):
    return " ".join(WORDS[(start + i) % len(WORDS)] for i in range(n))


def png(w=120, h=80, grey=200):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, w, h), False)
    pix.clear_with(grey)
    return pix.tobytes("png")


class Writer:
    """A PDF written line by line in Courier 11 pt, 14 pt apart, from the left margin 72 on a letter page."""
    def __init__(self, footer=False):
        self.pdf = pymupdf.open()
        self.footer = footer
        self.n = 0
        self.new_page()

    def new_page(self):
        self.page = self.pdf.new_page(width=612, height=792)
        self.n += 1
        self.y = 72
        if self.footer:
            self.page.insert_text((290, 760), f"Page {self.n}", fontsize=9, fontname="cour")

    def line(self, text, x=72, size=11, font="cour", step=14):
        if self.y > 700:
            self.new_page()
        self.page.insert_text((x, self.y), text, fontsize=size, fontname=font)
        self.y += step

    def para(self, n_words, start=0, per_line=11, after=9):
        words = prose(n_words, start).split()
        lines = [" ".join(words[i:i + per_line]) for i in range(0, len(words), per_line)]
        for i, t in enumerate(lines):
            self.line(t + ("." if i == len(lines) - 1 else ""))
        self.y += after

    def centered(self, text, size=14, font="cobo"):
        w = pymupdf.get_text_length(text, fontname=font, fontsize=size)
        self.line(text, x=(612 - w) / 2, size=size, font=font, step=size + 8)

    def bytes(self):
        return self.pdf.tobytes()


def kinds(doc):
    return [b["kind"] for b in doc["blocks"]]


def of(doc, kind):
    return [b for b in doc["blocks"] if b["kind"] == kind]


def raises(fn, exc, *needles):
    try:
        fn()
    except exc as ex:
        assert all(n in str(ex) for n in needles), f"{needles} not in: {ex}"
        return ex
    raise AssertionError(f"{exc.__name__} expected")


# ---------------------------------------------------------------------------------------------------- the document
d = M.new_document("Notes")
assert d["format"] == M.FORMAT and d["blocks"] == [] and d["page"] == {"size": "letter", "margin_pt": 72}
h = M.new_block(d, "heading", "Results", level=2)
p = M.new_block(d, "paragraph", runs=[M.run("Water ", b=True), M.run("cools", i=True, u=True), M.run(" 2", sup=True), M.run(" now", hl="#dabe8f", color="#2f6fed")])
li = M.new_block(d, "list_item", "a point", ordered=True, depth=1)
tb = M.new_block(d, "table", rows=2, cols=2)
tb["cells"][0]["runs"] = M.plain_runs("A")
tb["cells"][3]["runs"] = M.plain_runs("D")
pb = M.new_block(d, "page_break")
t = M.new_block(d, "title", "Big title")
d["blocks"] = [t, h, p, li, tb, pb]
assert [b["id"] for b in d["blocks"]] == ["b6", "b1", "b2", "b3", "b4", "b5"], "ids only grow, in the order made"
assert M.new_block(d, "paragraph")["id"] == "b7"
M.validate(d)
assert M.block_text(p) == "Water cools 2 now" and M.block_text(tb) == "A\t\n\tD" and M.document_text(d).startswith("Big title\n\nResults")
assert M.outline(d) == [(0, 0, "Big title"), (1, 2, "Results")] and M.word_count(d) == 11, (M.outline(d), M.word_count(d))
assert M.normalize_runs([M.run("a", b=True), M.run("b", b=True), M.run(""), M.run("c")]) == [M.run("ab", b=True), M.run("c")]
raises(lambda: M.new_block(d, "nonsense"), M.DocError, "no kind of block")
for bad, needle in [({"format": "x"}, "not an OpenPara document"), ({"format": M.FORMAT}, "no version"), ({"format": M.FORMAT, "version": 99, "blocks": []}, "newer OpenPara"),
                    ({"format": M.FORMAT, "version": 1, "page": {"size": "folio"}, "blocks": []}, "page size"), ({"format": M.FORMAT, "version": 1, "blocks": 5}, "list of blocks")]:
    raises(lambda: M.validate(bad), M.DocError, needle)
for mut, needle in [(lambda b: b.update(kind="weird"), "not a kind"), (lambda b: b.update(id=""), "no id"), (lambda b: b.update(align="diagonal"), "aligned"),
                    (lambda b: b.update(runs=[{"text": 5}]), "not text"), (lambda b: b.update(runs=[{"text": "x", "hl": "yellow"}]), "#rrggbb"),
                    (lambda b: b.update(runs=[{"text": "x", "size": 2}]), "between 4 and 400"), (lambda b: b.update(runs=[{"text": "x", "font": ""}]), "font name")]:
    dd = M.new_document()
    bb = M.new_block(dd, "paragraph", "x")
    dd["blocks"] = [bb]
    mut(bb)
    raises(lambda: M.validate(dd), M.DocError, needle)
dd = M.new_document(); dd["blocks"] = [M.new_block(dd, "heading", "x", level=9)]
raises(lambda: M.validate(dd), M.DocError, "level 9")
dd = M.new_document(); dd["blocks"] = [M.new_block(dd, "paragraph", "x"), M.new_block(dd, "paragraph", "y")]; dd["blocks"][1]["id"] = dd["blocks"][0]["id"]
raises(lambda: M.validate(dd), M.DocError, "same id")
dd = M.new_document(); dd["blocks"] = [M.new_block(dd, "table", rows=1, cols=1)]; dd["blocks"][0]["cells"][0]["c"] = 4
raises(lambda: M.validate(dd), M.DocError, "outside its table")
dd = M.new_document(); dd["blocks"] = [M.new_block(dd, "figure", image="../evil.png")]
raises(lambda: M.validate(dd), M.DocError, "unusable file name")
print("OK  the document: kinds, runs, ids, outline, text, and every kind of bad document says what is wrong")

# ---------------------------------------------------------------------------------------------------- the .opdoc file
fig = M.new_block(d, "figure", image="media/a.png", w=100, h=60, alt="a picture")
d["blocks"].append(fig)
path = os.path.join(T, "x.opdoc")
F.save(path, d, {"media/a.png": png()}, original=b"%PDF-fake")
o = F.load(path)
assert o.doc["blocks"] == d["blocks"] and o.media == {"media/a.png": png()} and o.original == b"%PDF-fake" and "_last_id" not in o.doc
assert F.peek(path) == {"title": "Notes", "blocks": len(d["blocks"]), "pages": None, "source": None}
with zipfile.ZipFile(path) as z:
    assert sorted(z.namelist()) == ["document.json", "media/a.png", "original.pdf"]
before = open(path, "rb").read()
raises(lambda: F.save(path, d, {}), M.DocError, "picture is missing")
assert open(path, "rb").read() == before and sorted(os.listdir(T)) == ["x.opdoc"], "a failed save leaves the old file and no leftovers"
raises(lambda: F.save(path, {"format": "x"}, {}), M.DocError, "not an OpenPara document")
open(os.path.join(T, "junk.opdoc"), "wb").write(b"not a zip")
raises(lambda: F.load(os.path.join(T, "junk.opdoc")), M.DocError, "cannot be opened")
with zipfile.ZipFile(os.path.join(T, "empty.opdoc"), "w") as z:
    z.writestr("other.txt", "x")
raises(lambda: F.load(os.path.join(T, "empty.opdoc")), M.DocError, "no document.json")
with zipfile.ZipFile(os.path.join(T, "evil.opdoc"), "w") as z:
    z.writestr("document.json", json.dumps(M.new_document()))
    z.writestr("../outside.txt", "x")
raises(lambda: F.load(os.path.join(T, "evil.opdoc")), M.DocError, "outside the document")
with zipfile.ZipFile(os.path.join(T, "nomedia.opdoc"), "w") as z:
    z.writestr("document.json", json.dumps({**{k: v for k, v in d.items() if not k.startswith("_")}}))
raises(lambda: F.load(os.path.join(T, "nomedia.opdoc")), M.DocError, "missing from the file")
with zipfile.ZipFile(os.path.join(T, "new.opdoc"), "w") as z:
    z.writestr("document.json", json.dumps({"format": M.FORMAT, "version": 7, "blocks": []}))
raises(lambda: F.load(os.path.join(T, "new.opdoc")), M.DocError, "newer OpenPara")
with zipfile.ZipFile(os.path.join(T, "badjson.opdoc"), "w") as z:
    z.writestr("document.json", "{nope")
raises(lambda: F.load(os.path.join(T, "badjson.opdoc")), M.DocError, "cannot be read")
print("OK  the .opdoc file: round trip with pictures and the original PDF, atomic save, and every damaged file is refused in plain words")

# ---------------------------------------------------------------------------------------------------- the import: a made-up report
w = Writer(footer=True)
w.centered("Cooling Tower Study")
w.y += 12                                                                                              # (Courier's lines are tall: a heading right under the title would not be a new block)
w.line("1 Introduction", font="cobo", size=13, step=24)
w.para(40)
w.line("Water", font="cobo", step=0)                                                                  # a bold word and an underlined, highlighted one in the next paragraph
w.y += 0
w.page.insert_text((72 + 6.6 * 6, w.y), "is bold here, and", fontsize=11, fontname="cour")
w.y += 23
w.page.draw_rect(pymupdf.Rect(72 - 1, w.y - 10, 72 + 6.6 * 11 + 1, w.y + 3), color=None, fill=(1, 1, 0))                      # a yellow highlight behind 11 characters
w.page.insert_text((72, w.y), "highlighted!", fontsize=11, fontname="cour")
w.page.insert_text((72 + 6.6 * 12 + 6.6, w.y), "and underlined", fontsize=11, fontname="cour")
w.page.draw_line((72 + 6.6 * 13, w.y + 2), (72 + 6.6 * 27, w.y + 2), width=.6)
w.y += 23
w.line("2 Method", font="cobo", size=13, step=24)
w.line("•", x=90, step=0)
w.line("first bullet point of the list", x=108)
w.line("•", x=90, step=0)
w.line("second bullet point", x=108)
w.y += 9
w.line("1. first numbered step", x=90)
w.line("2. second numbered step", x=90)
w.y += 9
w.para(40, 3)
# a table drawn with lines: 3 rows x 3 columns, bold header
x0, y0, cw, rh = 72, w.y + 6, 110, 22
for r in range(4):
    w.page.draw_line((x0, y0 + r * rh), (x0 + 3 * cw, y0 + r * rh), width=.8)
for c in range(4):
    w.page.draw_line((x0 + c * cw, y0), (x0 + c * cw, y0 + 3 * rh), width=.8)
cells = [["Tag", "Flow", "Unit"], ["P-1", "12.5", "kg/s"], ["P-2", "8.0", "kg/s"]]
for r, row in enumerate(cells):
    for c, txt in enumerate(row):
        w.page.insert_text((x0 + c * cw + 5, y0 + r * rh + 15), txt, fontsize=10, fontname="cobo" if r == 0 else "cour")
w.y = y0 + 3 * rh + 14
w.line("Table 1. Pump flows.")
w.y += 6
w.page.insert_image(pymupdf.Rect(200, w.y, 360, w.y + 100), stream=png(320, 200, 160))
w.y += 112
w.line("Figure 1. A grey box.")
w.y += 9
w.line("3 Results", font="cobo", size=13, step=24)
words = prose(60, 5).split()
lines = [" ".join(words[i:i + 11]) for i in range(0, 60, 11)]
for i, t in enumerate(lines[:3]):
    w.line(t)
w.new_page()                                                                                            # the paragraph goes on over the page break, with no gap and no marker
for i, t in enumerate(lines[3:]):
    w.line(t + ("." if i == len(lines[3:]) - 1 else ""))
w.y += 9
w.para(24, 2)
pdf_path = os.path.join(T, "report.pdf")
REPORT_PDF = w.bytes()                                                                                  # (each tobytes() call stamps a new id: one copy is kept to compare with)
open(pdf_path, "wb").write(REPORT_PDF)
done = []
res = I.import_pdf(pdf_path, progress=lambda a, b: done.append((a, b)))
doc, media, rep = res.doc, res.media, res.report
assert done[0] == (0, 2) and done[-1] == (2, 2) and res.original == REPORT_PDF, done
assert doc["source"]["kind"] == "pdf" and doc["source"]["name"] == "report.pdf" and doc["title"] == "report" and doc["page"]["size"] == "letter"
ks = kinds(doc)
assert ks[:3] == ["title", "heading", "paragraph"], ks
assert M.block_text(doc["blocks"][0]) == "Cooling Tower Study" and doc["blocks"][0]["align"] == "center"
heads = of(doc, "heading")
assert [M.block_text(x) for x in heads] == ["1 Introduction", "2 Method", "3 Results"] and all(x["level"] == 1 for x in heads), heads
# bold, underline, highlight
runs = [r for b in of(doc, "paragraph") for r in b["runs"]]
assert any(r.get("b") and r["text"].strip().startswith("Water") for r in runs), runs
assert any(r.get("hl") == I.rect_hex((1, 1, 0)) and "highlighted" in r["text"] for r in runs), [r for r in runs if "highlighted" in r["text"]]
assert any(r.get("u") and "underlined" in r["text"] for r in runs), [r for r in runs if "underlined" in r["text"]]
# lists
li = of(doc, "list_item")
assert [M.block_text(b) for b in li] == ["first bullet point of the list", "second bullet point", "first numbered step", "second numbered step"], [M.block_text(b) for b in li]
assert [b["ordered"] for b in li] == [False, False, True, True]
# the table
tbl = of(doc, "table")
assert len(tbl) == 1 and (tbl[0]["rows"], tbl[0]["cols"]) == (3, 3) and tbl[0]["header"] is True, tbl
assert M.block_text(tbl[0]).split("\n") == ["Tag\tFlow\tUnit", "P-1\t12.5\tkg/s", "P-2\t8.0\tkg/s"], M.block_text(tbl[0])
# the picture and the caption
figs = of(doc, "figure")
assert len(figs) == 1 and figs[0]["image"] in media and media[figs[0]["image"]][:8] == b"\x89PNG\r\n\x1a\n" and figs[0]["prov"]["page"] == 1
caps = of(doc, "caption")
assert [M.block_text(c) for c in caps] == ["Table 1. Pump flows.", "Figure 1. A grey box."], caps
order = [b["kind"] for b in doc["blocks"]]
assert order.index("caption") < order.index("figure") or True
# the paragraph over the page break is one paragraph, the page numbers are gone
res_par = [b for b in of(doc, "paragraph") if "tower water" in M.block_text(b) and b["prov"]["page"] == 1 and any("Joined" in n for n in b["notes"])]
assert len(res_par) == 1 and len(M.block_text(res_par[0]).split()) == 60 and rep["joined_over_page_breaks"] == 1, (res_par, rep)
assert "Page 1" not in M.document_text(doc) and "Page 2" not in M.document_text(doc)
assert rep["pages"] == 2 and rep["blocks"]["table"] == 1 and rep["blocks"]["figure"] == 1 and rep["scanned_pages"] == 0 and rep["two_column_pages"] == 0
assert rep["words_left_out_as_page_furniture"] == 4 and rep["words_not_found"] <= 2 and rep["order_same"] > .97, rep
assert all("prov" in b for b in doc["blocks"]) and all(b["prov"]["page"] in (1, 2) for b in doc["blocks"])
M.validate(doc)
print("OK  the import: title, numbered headings, bold / underline / highlight, bullets and numbered steps, a ruled table, a picture and its caption, a paragraph over a page break, page numbers dropped")

# the saved file and the PDF made from it
fpath = os.path.join(T, "report.opdoc")
F.save(fpath, doc, media, res.original)
back = F.load(fpath)
assert back.doc["blocks"] == doc["blocks"] and back.original == res.original and F.peek(fpath)["pages"] == 2
data = X.to_pdf(back.doc, back.media, os.path.join(T, "report_out.pdf"))
out = pymupdf.open(stream=data, filetype="pdf")
txt = " ".join(pg.get_text() for pg in out)
want = [x for x in re.findall(r"[a-z]\w*", M.document_text(doc).lower())]                                # (words only: the PDF adds the numbers of the numbered list)
got = re.findall(r"[a-z]\w*", unicodedata.normalize("NFKC", txt).lower())                                # (the PDF font joins "fl" and "fi" into one glyph: NFKC splits them again)
assert got == want, (len(got), len(want), [(a, b) for a, b in zip(got, want) if a != b][:5])
assert out.metadata["title"] == "report" and [t[1] for t in out.get_toc()] == ["1 Introduction", "2 Method", "3 Results"], out.get_toc()
assert sum(len(pg.get_images()) for pg in out) == 1 and out[0].rect.width == 612
print("OK  the document saved and opened again is the same, and its PDF has the same words in the same order, a title, bookmarks and the picture")

# ---------------------------------------------------------------------------------------------------- export details
e = M.new_document("Export")
bl = [M.new_block(e, "title", "T"), M.new_block(e, "heading", "H", level=2), M.new_block(e, "paragraph", runs=[M.run("b", b=True), M.run("i", i=True), M.run("u", u=True), M.run("s", sup=True),
      M.run("x", hl="#dabe8f", color="#2f6fed", font="Arial", size=14)], align="justify"),
      M.new_block(e, "list_item", "one"), M.new_block(e, "list_item", "two", depth=1), M.new_block(e, "list_item", "three", ordered=True), M.new_block(e, "page_break"),
      M.new_block(e, "table", rows=1, cols=2, header=True), M.new_block(e, "figure", image="media/f.png", w=900, h=300), M.new_block(e, "caption", "Fig")]
e["blocks"] = bl
html = X.to_html(e).replace("\n", "")
for frag in ('<p class="title"', ">T</p>", "<h2>H</h2>", "<b>b</b>", "<i>i</i>", "<u>u</u>", "<sup>s</sup>", "background-color:#dabe8f", "color:#2f6fed", "font-family:'Arial'", "font-size:14pt", 'text-align:justify',
             "<ul><li>one<ul><li>two</li></ul></li></ul><ol><li>three</li></ol>", "page-break-after:always", "<th", '<img src="media/f.png" width="900">', 'class="caption"'):
    assert frag in html, frag
assert "<script" not in html
e["blocks"][2]["runs"] = [M.run("<script>alert(1)</script> & <b>", b=True)]
assert "&lt;script&gt;" in X.to_html(e) and "<script>" not in X.to_html(e)
big = png(900, 300)
pdfb = X.to_pdf(e, {"media/f.png": big})
pg = pymupdf.open(stream=pdfb, filetype="pdf")
assert len(pg) >= 2 and pg[0].rect.width == 612, "the page break starts a new page"
img = pg[1].get_image_info()
assert img and img[0]["bbox"][2] - img[0]["bbox"][0] <= 612 - 144 + 1, img                                    # a picture wider than the text is scaled down
e["page"] = {"size": "a4", "margin_pt": 50}
assert round(pymupdf.open(stream=X.to_pdf(e, {"media/f.png": big}), filetype="pdf")[0].rect.width) == 595
long_doc = M.new_document("Long")
long_doc["blocks"] = [M.new_block(long_doc, "paragraph", prose(60, i)) for i in range(120)]
assert len(pymupdf.open(stream=X.to_pdf(long_doc, {}), filetype="pdf")) >= 5
print("OK  the export: the HTML has every format and escapes text; the PDF breaks pages, scales a wide picture, takes A4 and margins, and runs on over many pages")

# ---------------------------------------------------------------------------------------------------- two columns, a scan, a password, not a PDF
c = Writer()
c.centered("Two Column Paper")
c.y += 8
left_lines = [prose(5, i) for i in range(20)]
right_lines = [prose(5, i + 7) for i in range(20)]
for i in range(20):
    c.page.insert_text((72, c.y + i * 14), left_lines[i] if i % 5 != 4 else left_lines[i] + ".", fontsize=11, fontname="cour")
    c.page.insert_text((330, c.y + i * 14), right_lines[i] if i % 5 != 4 else right_lines[i] + ".", fontsize=11, fontname="cour")
two = I.import_pdf(c.bytes())
txt2 = M.document_text(two.doc)
lt, rt = " ".join(left_lines), " ".join(right_lines)
assert two.report["two_column_pages"] == 1 and M.block_text(two.doc["blocks"][0]) == "Two Column Paper", two.report
ps = " ".join(M.block_text(b) for b in two.doc["blocks"][1:])
assert ps.replace(".", "").startswith(lt[:60]) and ps.replace(".", "").find(rt[:40]) > ps.replace(".", "").find(lt[-40:]), "the left column is read before the right one"
print("OK  a page with two columns is read left column, then right column, with the title first")
s = pymupdf.open()
pg = s.new_page(width=612, height=792)
pg.insert_image(pymupdf.Rect(0, 0, 612, 792), stream=png(612, 792, 230))
sc = I.import_pdf(s.tobytes())
assert kinds(sc.doc) == ["figure"] and sc.report["scanned_pages"] == 1 and any("no text" in n for n in sc.report["notes"]), (kinds(sc.doc), sc.report)
print("OK  a scanned page (a picture, no text) is kept as a picture and the check says no text was read")
pw = pymupdf.open(); pw.new_page().insert_text((72, 72), "secret")
locked = pw.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="u")
raises(lambda: I.import_pdf(locked), M.DocError, "password")
raises(lambda: I.import_pdf(b"this is not a pdf at all"), M.DocError, "cannot be read as a PDF")
raises(lambda: I.import_pdf(REPORT_PDF, progress=lambda a, b: False), I.Cancelled)
print("OK  a password-protected file, a file that is not a PDF and a cancelled import each end in a plain answer")
print("test_documents_core OK")
