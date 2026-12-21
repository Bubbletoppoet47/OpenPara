import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from pdf1 import *
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.varLib import instancer

G = "/usr/share/fonts/truetype/google-fonts/"
FONTS = [
    ("Inter Bold", "/usr/share/fonts/opentype/inter/Inter-Bold.otf", None),
    ("Archivo Black", G + "ofl/archivoblack/ArchivoBlack-Regular.ttf", None),
    ("Montserrat ExtraBold", G + "ofl/montserrat/Montserrat[wght].ttf", {"wght": 800}),
    ("Poppins Bold", G + "Poppins-Bold.ttf", None),
    ("Arial-like (Liberation Sans Bold)", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", None),
    ("Fira Sans Bold", G + "ofl/firasans/FiraSans-Bold.ttf", None),
    ("Anton (condensed)", G + "ofl/anton/Anton-Regular.ttf", None),
    ("Roboto Black", G + "ofl/roboto/Roboto[wdth,wght].ttf", {"wght": 900, "wdth": 100}),
]
_cache = {}
def load(path, axes):
    k = (path, tuple(sorted((axes or {}).items())))
    if k not in _cache:
        f = TTFont(path)
        if axes:
            f = instancer.instantiateVariableFont(f, axes)
        _cache[k] = f
    return _cache[k]

def text_path(path, axes, s, cx, cy, cap, track=0.0, col="#ffffff"):
    f = load(path, axes); gs = f.getGlyphSet(); cmap = f.getBestCmap()
    upm = f["head"].unitsPerEm
    capH = getattr(f["OS/2"], "sCapHeight", 0) or 0.7 * upm
    k = cap / capH
    names = [cmap[ord(c)] for c in s]
    adv = [gs[n].width for n in names]
    total = sum(adv) * k + track * (len(s) - 1)
    # tight bounds: left bearing of first and right bearing of last
    from fontTools.pens.boundsPen import BoundsPen
    bp0 = BoundsPen(gs); gs[names[0]].draw(bp0); lsb = bp0.bounds[0] * k
    bp1 = BoundsPen(gs); gs[names[-1]].draw(bp1); rsb = (adv[-1] - bp1.bounds[2]) * k
    ink = total - lsb - rsb
    x = cx - ink / 2 - lsb
    d = ""
    for n, a in zip(names, adv):
        pen = SVGPathPen(gs)
        tp = TransformPen(pen, (k, 0, 0, -k, x, cy + cap / 2))
        gs[n].draw(tp)
        d += pen.getCommands()
        x += a * k + track
    return f'<path d="{d}" fill="{col}" stroke="none"/>', ink

def make(font, cap=3.4, track=0.0):
    name, path, axes = font
    t, ink = text_path(path, axes, "PDF", 12, 16.5, cap, track)
    pg, _ = page(4.5, 2.0, 15.0, 20.0, 5.0)
    return svg(pg + lines(7, 14, [8.5, 11.0], 0.6) + band(4.5, 19.5, 14.0, 19.0) + t), ink

if __name__ == "__main__":
    cols, cw, rh = 4, 230, 330
    rows = (len(FONTS) + cols - 1) // cols
    img = QImage(cw * cols, rh * rows, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
    for i, fnt in enumerate(FONTS):
        s, ink = make(fnt)
        print(fnt[0], "ink width", round(ink, 2))
        x = (i % cols) * cw; y = (i // cols) * rh
        p.drawImage(x + 15, y + 8, px(s, 200, 1))
        p.drawImage(x + 60, y + 238, px(s, 24, 1)); p.drawImage(x + 110, y + 246, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 278, cw, 40), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, f"{i + 1}  {fnt[0]}")
    p.end(); img.save("/tmp/wear_rec/icons/b13_pdf_fonts.png"); print("ok")
