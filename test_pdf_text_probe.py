"""PDF text probe and font check: Qt writes a PDF (QPdfWriter + QPainter, and QTextDocument.print_) and PyMuPDF reads it back.  The Drawings, Documents and LiDAR report tests all look for the words of a
Qt-made PDF; on the Windows machine the PDF had none (page 1: 253 words on the screen, 0 in the PDF), on Linux it has all of them.  This test says which fonts do and which do not give words,
and prints what Qt and the PDF say about each (the font file, the embedding flag of the font, how the text is stored), so that the cause is read from the result and not guessed.
   python test_pdf_text_probe.py"""
import faulthandler
faulthandler.dump_traceback_later(280, exit=True)
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
from PyQt6.QtCore import QMarginsF, QRectF, QSizeF, qVersion, PYQT_VERSION_STR
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QFontInfo, QFontMetricsF, QGuiApplication, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QRawFont, QTextDocument
from PyQt6.QtWidgets import QApplication

try:
    import pymupdf as fitz
except ImportError:                                                # an older PyMuPDF
    import fitz

app = QApplication([])
FAILS = []
INFO = []
TEXT = "Hello world 12345 Probe"


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def fs_type(font):
    """The embedding flag of the font file (the OS/2 table, bytes 8-9): 2 = no embedding, 0x200 = bitmaps only.  None when the font has no such table."""
    try:
        t = bytes(QRawFont.fromFont(font).fontTable("OS/2"))
        return int.from_bytes(t[8:10], "big") if len(t) >= 10 else None
    except Exception:                                              # noqa: BLE001 - a probe
        return None


def ink(font):
    """How many dark pixels the text has when it is drawn on a picture (0: the font draws nothing here) and how wide Qt says it is, in pixels."""
    img = QImage(400, 80, QImage.Format.Format_RGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setFont(font)
    p.setPen(QColor("black"))
    p.drawText(QRectF(4, 4, 390, 70), 0, TEXT)
    p.end()
    n = sum(1 for x in range(0, 400, 1) for y in range(0, 80, 2) if (img.pixel(x, y) & 0xFF) < 128)
    return n, QFontMetricsF(font).horizontalAdvance(TEXT)


def write(path, draw, scale=1.0):
    wr = QPdfWriter(path)
    wr.setResolution(1200 if scale != 1.0 else 300)
    wr.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.Letter), QPageLayout.Orientation.Portrait, QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter))
    p = QPainter()
    assert p.begin(wr)
    try:
        draw(p, wr)
    finally:
        p.end()


def read(path):
    d = fitz.open(path)
    pg = d[0]
    words = pg.get_text("words")
    fonts = pg.get_fonts()
    raw = b""
    try:
        raw = pg.read_contents()
    except Exception:                                              # noqa: BLE001
        pass
    tj = raw.count(b"Tj") + raw.count(b"TJ")
    paths = raw.count(b" c\n") + raw.count(b" l\n") + raw.count(b" re\n")
    f = [(x[3][:22], x[2], x[1], x[5]) for x in fonts][:2]      # base font, type, file type of the embedded font ('n/a' = not embedded), encoding
    n = len(words)
    d.close()
    return n, len(fonts), tj, paths, f


def variant(name, font, scaled=False):
    path = os.path.join(tmp, "v%d.pdf" % len(INFO))

    def draw(p, wr):
        if scaled:
            k = wr.resolution() / 25.4
            p.scale(k, k)
            p.scale(0.1, 0.1)
        p.setFont(font)
        p.drawText(QRectF(200, 400, 5000, 400) if scaled else QRectF(100, 200, 2200, 300), 0, TEXT)
    write(path, draw, 1.0 if not scaled else 2.0)
    n, nf, tj, paths, f = read(path)
    info = QFontInfo(font)
    dark, adv = ink(font)
    row = f"{name:<26} words={n:<3} fonts={nf} Tj={tj:<3} path-ops={paths:<4} ink={dark} wide={adv:.0f}px qt-family={info.family()!r} fsType={fs_type(font)} {f}"
    INFO.append(row)
    ok(n >= 4, f"{name}: the PDF has the words as text ({n} words)")
    return n


tmp = tempfile.mkdtemp(prefix="opara_pdfprobe_")
print("-- Qt", qVersion(), "PyQt", PYQT_VERSION_STR, "platform", QGuiApplication.platformName(), "PyMuPDF", getattr(fitz, "VersionBind", "?"), "python", sys.version.split()[0])
fams = QFontDatabase.families()
default = QFont()
real = [f for f in fams if f not in ("Monospace", "Sans Serif", "Serif", "Sans", "Courier", "Helvetica", "Times")]
ok(len(real) >= 1, f"Qt has real fonts here ({len(real)} families; without them every letter is a box one em wide, a PDF has no words and a label is half as wide again as it is; the offscreen platform "
   "on Windows reads its fonts from the folder QT_QPA_FONTDIR names, and the test runner sets it)")
print("-- families:", len(fams), "default:", default.family(), default.pointSizeF(), "->", QFontInfo(default).family(), "exact", QFontInfo(default).exactMatch(), "| raw font valid", QRawFont.fromFont(default).isValid(),
      "| fonts dir env:", os.environ.get("QT_QPA_FONTDIR"))
print("-- some families:", fams[:6], "| Segoe UI", "Segoe UI" in fams, "Arial", "Arial" in fams, "| style", app.style().objectName())

variant("default (app font)", QFont())
f = QFont()
f.setPointSizeF(12)
variant("default 12 pt (explicit)", f)
px = QFont()
px.setPixelSize(100)
variant("default 100 px, scaled 0.1", px, scaled=True)
f2 = QFont()
f2.setPixelSize(100)
for tag in ("calt", "case"):
    try:
        f2.setFeature(QFont.Tag(tag), 0)
    except (AttributeError, TypeError):
        break
variant("default + features off", f2, scaled=True)
for fam in ("Arial", "Segoe UI", "Times New Roman", "Calibri", "Courier New", "Tahoma", "Verdana", "DejaVu Sans", "Liberation Sans"):
    if fam in fams:
        ff = QFont(fam)
        ff.setPointSizeF(12)
        variant(f"family {fam}", ff)
for fn in ("Lora-Variable.ttf",):
    fid = QFontDatabase.addApplicationFont(os.path.join(HERE, "assets", "fonts", fn))
    fa = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
    if fa:
        ff = QFont(fa[0])
        ff.setPointSizeF(12)
        variant(f"app font {fn[:14]}", ff)

# the text document, the way the Documents add-on and the report print it
doc = QTextDocument()
doc.setHtml(f"<p>{TEXT}</p><p>second paragraph with more words in it</p>")
path = os.path.join(tmp, "doc.pdf")
wr = QPdfWriter(path)
wr.setPageSize(QPageSize(QPageSize.PageSizeId.Letter))
getattr(doc, "print_", None) and doc.print_(wr) or (not hasattr(doc, "print_") and doc.print(wr))
n, nf, tj, paths, f = read(path)
INFO.append(f"{'QTextDocument.print_':<26} words={n:<3} fonts={nf} Tj={tj:<3} path-ops={paths:<4} {f}")
ok(n >= 4, f"QTextDocument.print_: the PDF has the words as text ({n} words)")

print("== the probe's table: one line for each way of writing the text (words = what PyMuPDF reads back; Tj = text operators in the page; path-ops = lines and curves)")
for row in INFO:
    print("   " + row)
print("== " + (f"{len(FAILS)} FAILED: {FAILS}" if FAILS else "ALL OK"))
for fn in os.listdir(tmp):
    try:
        os.remove(os.path.join(tmp, fn))
    except OSError:
        pass
try:
    os.rmdir(tmp)
except OSError:
    pass
sys.exit(1 if FAILS else 0)
