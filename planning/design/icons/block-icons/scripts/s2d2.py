import os, sys, math
os.environ["QT_QPA_PLATFORM"] = "offscreen"
R = "/home/claude/openpara"
sys.path[:0] = [R, "/tmp/wear_rec/icons"]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect, QByteArray
from PyQt6.QtSvg import QSvgRenderer
app = QApplication([])
import icon_kit

INK = icon_kit.LOOK["ink"]; BODY = icon_kit.LOOK["body"]
PUR = icon_kit._tone("ana")["acc"]
H = 21.0; W = H * 24.5 / 89.7; TF = H * 6.2 / 89.7; TW = H * 6.8 / 89.7       # the 3D beam's own proportions
CX, CY = 12.0, 12.0
X0, X1, Y0, Y1 = CX - W / 2, CX + W / 2, CY - H / 2, CY + H / 2
A, B = CX - TW / 2, CX + TW / 2
print("section  W %.2f  H %.1f  flange %.2f  web %.2f  fill %s" % (W, H, TF, TW, PUR))
OUTLINE = [(X0, Y0), (X1, Y0), (X1, Y0 + TF), (B, Y0 + TF), (B, Y1 - TF), (X1, Y1 - TF), (X1, Y1), (X0, Y1), (X0, Y1 - TF), (A, Y1 - TF), (A, Y0 + TF), (X0, Y0 + TF)]
OD = "M" + "L".join(f"{x:.3f} {y:.3f}" for x, y in OUTLINE) + "z"


def cells(xs, ys, mode):
    d = ""
    for x in xs: d += f"M{x:.3f} {ys[0]:.3f}V{ys[-1]:.3f}"
    for y in ys: d += f"M{xs[0]:.3f} {y:.3f}H{xs[-1]:.3f}"
    if mode == "quad": return d
    n = 0
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            xa, xb, ya, yb = xs[i], xs[i + 1], ys[j], ys[j + 1]
            if mode == "cross":
                d += f"M{xa:.3f} {ya:.3f}L{xb:.3f} {yb:.3f}M{xb:.3f} {ya:.3f}L{xa:.3f} {yb:.3f}"
            else:
                if (i + j) % 2 == 0: d += f"M{xa:.3f} {ya:.3f}L{xb:.3f} {yb:.3f}"
                else: d += f"M{xb:.3f} {ya:.3f}L{xa:.3f} {yb:.3f}"
    return d


def mesh(mode, levels, nxf=2):
    xf = [X0 + W * i / nxf for i in range(nxf + 1)]
    yw = [Y0 + TF + (H - 2 * TF) * f for f in levels]
    d = cells(xf, [Y0, Y0 + TF], mode) + cells(xf, [Y1 - TF, Y1], mode)
    d += cells([A, B], yw, mode)
    return d


UNI = [i / 7 for i in range(8)]
GRD = [0, .06, .14, .26, .42, .58, .74, .86, .94, 1]


def grad(stops, gid="g"):
    s = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in stops)
    return f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="0" y1="{Y0}" x2="0" y2="{Y1}">{s}</linearGradient>'


def svg(fill, md, defs="", flange_fill=None):
    out = f"<defs>{defs}</defs>"
    out += f'<path d="{OD}" fill="{fill}" stroke="none"/>'
    if flange_fill:
        out += (f'<rect x="{X0:.3f}" y="{Y0:.3f}" width="{W:.3f}" height="{TF:.3f}" fill="{flange_fill}"/>'
                f'<rect x="{X0:.3f}" y="{Y1 - TF:.3f}" width="{W:.3f}" height="{TF:.3f}" fill="{flange_fill}"/>')
    out += f'<path d="{md}" fill="none" stroke="{INK}" stroke-opacity="0.7" stroke-width="0.3" stroke-linecap="round"/>'
    out += f'<path d="{OD}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">{out}</svg>'


def px(s, size, ratio):
    n = int(size * ratio)
    img = QImage(n, n, QImage.Format.Format_ARGB32_Premultiplied); img.fill(0)
    p = QPainter(img); p.setRenderHint(QPainter.RenderHint.Antialiasing); QSvgRenderer(QByteArray(s.encode())).render(p); p.end()
    img.setDevicePixelRatio(ratio); return img


LIGHT = "#d9cdf3"; DEEP = "#5a30ad"
PURPLE_G = grad([(0, DEEP), (.5, LIGHT), (1, DEEP)])
STRESS = grad([(0, "#d6453d"), (.17, "#e0a21f"), (.34, "#4aa36a"), (.5, "#3369d3"), (.66, "#4aa36a"), (.83, "#e0a21f"), (1, "#d6453d")])
OPT = [
 ("M1  uniform triangles", svg(PUR, mesh("tri", UNI))),
 ("M2  criss-cross cells", svg(PUR, mesh("cross", UNI))),
 ("M3  finer at the flanges", svg(PUR, mesh("tri", GRD))),
 ("C1  web purple, flanges grey", svg(PUR, mesh("tri", GRD), flange_fill=BODY)),
 ("C2  purple shaded by stress", svg("url(#g)", mesh("tri", GRD), PURPLE_G)),
 ("C3  stress colours", svg("url(#g)", mesh("tri", GRD), STRESS)),
]
if __name__ == "__main__":
    cw = 170
    img = QImage(cw * 6, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
    for i, (t, s) in enumerate(OPT):
        x = i * cw
        p.drawImage(x + 5, 8, px(s, 160, 2).scaled(320, 320, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)) if False else None
        big = px(s, 250, 1)
        p.drawImage(x + 10, 0, big)
        p.drawImage(x + 40, 252, px(s, 24, 1)); p.drawImage(x + 80, 260, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 304, cw, 30), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, t)
    p.end(); img.save("/tmp/wear_rec/icons/b4_static2d_b.png"); print("ok")
