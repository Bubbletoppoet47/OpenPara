import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from sheets1 import icon_kit, INK, BODY, px, svg, QImage, QPainter, QColor, QFont, QRect, Qt
RED = icon_kit._tone("cut")["acc"]
print("red", RED)
FLAPG = "#dfe5ee"
O = f'stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"'


def page(x0, y0, w, h, f, fill="#ffffff", flap=FLAPG):
    x1, y1 = x0 + w, y0 + h
    body = f"M{x0} {y0}H{x1 - f}L{x1} {y0 + f}V{y1}H{x0}z"
    fl = f"M{x1 - f} {y0}V{y0 + f}H{x1}z"
    return f'<path d="{body}" fill="{fill}" stroke="none"/><path d="{fl}" fill="{flap}" {O}/><path d="{body}" fill="none" {O}/>', (x0, y0, x1, y1)


def lines(x0, x1, ys, wlast=None):
    d = ""
    for i, y in enumerate(ys):
        xe = x1 if not (wlast and i == len(ys) - 1) else x0 + (x1 - x0) * wlast
        d += f"M{x0} {y}H{xe}"
    return f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="0.5" stroke-linecap="round"/>'


def letters(cx, cy, h=3.0, sw=0.7, col="#ffffff"):
    """P D F drawn with strokes, centred on (cx, cy), total width about 3 letters of 2.1 plus gaps"""
    wl, gap = 2.1, 0.9
    total = 3 * wl + 2 * gap
    x = cx - total / 2; y0 = cy - h / 2; y1 = cy + h / 2
    P = f"M{x} {y1}V{y0}H{x + 1.3}Q{x + wl} {y0} {x + wl} {y0 + h * 0.3}Q{x + wl} {y0 + h * 0.6} {x + 1.3} {y0 + h * 0.6}H{x}"
    x2 = x + wl + gap
    D = f"M{x2} {y0}V{y1}H{x2 + 0.8}Q{x2 + wl} {y1} {x2 + wl} {cy}Q{x2 + wl} {y0} {x2 + 0.8} {y0}z"
    x3 = x2 + wl + gap
    F = f"M{x3} {y1}V{y0}H{x3 + wl}M{x3} {cy - 0.1}H{x3 + wl * 0.85}"
    return f'<path d="{P}{D}{F}" fill="none" stroke="{col}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"/>'


def band(x0, x1, y0, y1):
    return f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" fill="{RED}" {O}/>'


# A: one page, text lines, red PDF band at the bottom
pg, (px0, py0, px1, py1) = page(4.5, 2.0, 15.0, 20.0, 5.0)
A = svg(pg + lines(7, 14, [8.5, 11.0], 0.6) + band(4.5, 19.5, 14.0, 19.0) + letters(12, 16.5))
# B: two pages, the front one with the band across the top (a stack: combine / split)
pgb, _ = page(7.5, 2.0, 13.0, 18.0, 4.5)
pgf, _ = page(3.5, 5.0, 13.0, 18.0, 4.5)
B = svg(pgb + pgf + band(3.5, 16.5, 11.0, 15.5) + letters(10, 13.25, 2.6, 0.65) + lines(6, 13.5, [18.0, 20.3], 0.6))
# C: a page cut in two along a dashed line (split), red band on the top half
top = f'<path d="M4.5 2H14.5L19.5 7V11.5H4.5z" fill="#ffffff" {O}/><path d="M14.5 2V7H19.5z" fill="{FLAPG}" {O}/>'
bot = f'<path d="M4.5 13.5H19.5V22H4.5z" fill="#ffffff" {O}/>'
C = svg(top + bot + band(4.5, 19.5, 6.8, 11.5) .replace('<rect', '<rect') + letters(11.5, 9.15, 2.6, 0.65) + lines(7, 16.5, [16.3, 19.0], 0.6) + f'<path d="M3 12.5H21" fill="none" stroke="{INK}" stroke-width="0.5" stroke-dasharray="1.4 1.2" stroke-linecap="round"/>')
OPT = [("A  page with a PDF band", A), ("B  a stack of pages", B), ("C  a page split in two", C)]
if __name__ == "__main__":
    cw = 300
    img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (t, s) in enumerate(OPT):
        x = i * cw
        p.drawImage(x + 20, 10, px(s, 260, 1))
        p.drawImage(x + 90, 276, px(s, 24, 1)); p.drawImage(x + 130, 284, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b13_pdf_a.png"); print("ok")
