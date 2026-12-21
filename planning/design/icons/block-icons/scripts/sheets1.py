import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from asm2 import icon_kit, INK, BODY, PALE, TEAL, LIGHT, px, QImage, QPainter, QColor, QFont, QRect, Qt
GREEN = icon_kit._tone("dat")["acc"]
BLUE = icon_kit._tone("feat")["acc"]
print("green", GREEN, "blue", BLUE)
X0, Y0, W_, H_, NC, NR = 3.0, 4.0, 18.0, 16.0, 4, 4


def grid(header_fill, first_col_fill=None, cells=None, inner=0.3, wash=None):
    cw, rh = W_ / NC, H_ / NR
    s = f'<rect x="{X0}" y="{Y0}" width="{W_}" height="{H_}" fill="#ffffff" stroke="none"/>'
    if wash:
        for (c, r, col) in wash:
            s += f'<rect x="{X0 + c * cw}" y="{Y0 + r * rh}" width="{cw}" height="{rh}" fill="{col}" stroke="none"/>'
    s += f'<rect x="{X0}" y="{Y0}" width="{W_}" height="{rh}" fill="{header_fill}" stroke="none"/>'
    if first_col_fill:
        s += f'<rect x="{X0}" y="{Y0 + rh}" width="{cw}" height="{H_ - rh}" fill="{first_col_fill}" stroke="none"/>'
    d = "".join(f"M{X0 + i * cw} {Y0}V{Y0 + H_}" for i in range(1, NC)) + "".join(f"M{X0} {Y0 + j * rh}H{X0 + W_}" for j in range(1, NR))
    s += f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="{inner}" stroke-linecap="round"/>'
    s += f'<rect x="{X0}" y="{Y0}" width="{W_}" height="{H_}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
    return s


def svg(inner):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">{inner}</svg>'


cw_, rh_ = W_ / NC, H_ / NR
A = svg(grid(GREEN))
B = svg(grid(GREEN, first_col_fill=BODY) + f'<rect x="{X0 + 2 * cw_}" y="{Y0 + 2 * rh_}" width="{cw_}" height="{rh_}" fill="none" stroke="{BLUE}" stroke-width="0.9"/>')
C = svg(grid(GREEN, wash=[(1, 1, "#d6efe2"), (2, 1, "#a9dcc3"), (3, 1, "#7cc8a4"), (1, 2, "#a9dcc3"), (2, 2, "#7cc8a4"), (3, 2, "#4fb085"), (1, 3, "#7cc8a4"), (2, 3, "#4fb085"), (3, 3, "#2f9a6c")]))
OPT = [("A  sheet, green header", A), ("B  header, row labels, chosen cell", B), ("C  cells coloured by value", C)]
if __name__ == "__main__":
    cw = 300
    img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (t, s) in enumerate(OPT):
        x = i * cw
        p.drawImage(x + 20, 10, px(s, 260, 1))
        p.drawImage(x + 90, 276, px(s, 24, 1)); p.drawImage(x + 130, 284, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b12_sheets_a.png"); print("ok")
