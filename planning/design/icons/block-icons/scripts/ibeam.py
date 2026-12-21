import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
R = "/home/claude/openpara"
sys.path[:0] = [R]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit
icon_kit._ensure()


def beam(W=10.0, L=6.0, H=12.0, ft=2.8, tw=3.0, x0=None, ybase=None, web="a", top="p", arrow=None):
    """An I-section beam seen from above and the front-left: u runs down-right (flange width), v up-right (length), z up."""
    a, b = (W - tw) / 2, (W + tw) / 2
    if x0 is None:
        x0 = (24 - (W + L)) / 2
    if ybase is None:
        ybase = (24 - (H + 0.5 * W + 0.5 * L)) / 2 + H + 0.5 * L
    def P(u, v, z):
        return (x0 + u + v, ybase + 0.5 * u - 0.5 * v - z)
    def poly(cls, pts, extra=""):
        d = "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "z"
        return f'<path class="{cls}" d="{d}" stroke-linejoin="bevel"{extra}/>'
    el = []
    # bottom flange: its right side, then its upper face beside the web
    el.append(poly("b", [P(W, 0, 0), P(W, L, 0), P(W, L, ft), P(W, 0, ft)]))
    el.append(poly("b", [P(b, 0, ft), P(W, 0, ft), P(W, L, ft), P(b, L, ft)]))
    # the web's right face: the part the top flange does not hide
    t = H - ft - ft                                          # web height
    hide = min(W - b, t)                                     # how far the flange edge shades the web (view ray moves +1 u per +1 z)
    zc = H - ft - (W - b)                                    # lowest web height the flange overhang reaches
    pts = [P(b, 0, ft), P(b, L, ft), P(b, L, zc), P(b, (W - b), zc), P(b, 0, H - ft)]
    el.append(poly(web, pts))
    # top flange: right side, then its upper face
    el.append(poly("b", [P(W, 0, H - ft), P(W, L, H - ft), P(W, L, H), P(W, 0, H)]))
    el.append(poly(top, [P(0, 0, H), P(W, 0, H), P(W, L, H), P(0, L, H)]))
    # the I-shaped end face
    prof = [(0, 0), (W, 0), (W, ft), (b, ft), (b, H - ft), (W, H - ft), (W, H), (0, H), (0, H - ft), (a, H - ft), (a, ft), (0, ft)]
    el.append(poly("b", [P(u, 0, z) for u, z in prof]))
    s = "".join(el)
    if arrow:
        s += arrow
    return s


def arrow_at(x, ytip, length=5.0):
    return (f'<path class="n" stroke-width="2" d="M{x:.2f} {ytip - length:.2f}v{length - 3.4:.2f}"/>'
            f'<path class="a" d="M{x - 3.2:.2f} {ytip - 3.6:.2f}L{x:.2f} {ytip:.2f}l3.2 -3.6z"/>')


A = beam()
B = None
C = beam(web="b")
icon_kit.register({"x_ibeam": (A, "ana"), "x_ibeam_plain": (C, "ana")})
items = [("now: tab_solid (cube)", "tab_solid"),
         ("I-beam, web in purple", "x_ibeam"),
         ("I-beam, web in body colour", "x_ibeam_plain")]
cw, ch = 300, 215
img = QImage(cw * len(items), ch, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
for i, (label, key) in enumerate(items):
    x = i * cw
    p.drawPixmap(x + 12, 14, 128, 128, icon_kit.pixmap(key, 128, ratio=2))
    p.drawPixmap(x + 158, 20, 56, 56, icon_kit.pixmap(key, 56, ratio=2))
    p.drawPixmap(x + 158, 92, 32, 32, icon_kit.pixmap(key, 32, ratio=2))
    p.drawPixmap(x + 204, 92, 24, 24, icon_kit.pixmap(key, 24, ratio=2))
    p.drawPixmap(x + 240, 92, 16, 16, icon_kit.pixmap(key, 16, ratio=2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x + 4, 160, cw - 8, 20), Qt.AlignmentFlag.AlignHCenter, label)
p.end(); img.save("/tmp/wear_rec/icons/b1_ibeam.png")
print("ok")
