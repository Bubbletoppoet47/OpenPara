import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/home/claude/openpara"]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit
icon_kit._ensure()


def beam(W=5.0, L=10.0, H=12.0, ft=2.3, tw=2.4, m=0.55, web="b", top="p", side="b", front="b"):
    """Long I-beam as in the reference: the I-shaped end at the lower left, the beam running up and to the right.
    u runs down-right (flange width), v up-right (length), z up; m is the slope of both axes."""
    a, b = (W - tw) / 2, (W + tw) / 2
    x0 = (24 - (W + L)) / 2
    ybase = (24 - (H + m * (L + W))) / 2 + H + m * L
    def P(u, v, z):
        return (x0 + u + v, ybase + m * (u - v) - z)
    def poly(cls, pts):
        return f'<path class="{cls}" d="M' + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + 'z" stroke-linejoin="bevel"/>'
    el = []
    el.append(poly(web, [P(b, 0, ft), P(b, L, ft), P(b, L, H - ft), P(b, 0, H - ft)]))           # web, the long face you see
    el.append(poly("b", [P(b, 0, ft), P(W, 0, ft), P(W, L, ft), P(b, L, ft)]))                    # bottom flange, upper face
    el.append(poly(side, [P(W, 0, 0), P(W, L, 0), P(W, L, ft), P(W, 0, ft)]))                     # bottom flange, outer side
    el.append(poly(side, [P(W, 0, H - ft), P(W, L, H - ft), P(W, L, H), P(W, 0, H)]))             # top flange, outer side
    el.append(poly(top, [P(0, 0, H), P(W, 0, H), P(W, L, H), P(0, L, H)]))                        # top flange, upper face
    prof = [(0, 0), (W, 0), (W, ft), (b, ft), (b, H - ft), (W, H - ft), (W, H), (0, H), (0, H - ft), (a, H - ft), (a, ft), (0, ft)]
    el.append(poly(front, [P(u, 0, z) for u, z in prof]))                                         # the I at the near end
    return "".join(el)


def sheet(items, path, size=300):
    cw, ch = size, 215
    img = QImage(cw * len(items), ch, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
    for i, (label, key) in enumerate(items):
        x = i * cw
        p.drawPixmap(x + 8, 10, 140, 140, icon_kit.pixmap(key, 140, ratio=2))
        p.drawPixmap(x + 168, 14, 64, 64, icon_kit.pixmap(key, 64, ratio=2))
        p.drawPixmap(x + 168, 96, 40, 40, icon_kit.pixmap(key, 40, ratio=2))
        p.drawPixmap(x + 218, 96, 24, 24, icon_kit.pixmap(key, 24, ratio=2))
        p.drawPixmap(x + 254, 96, 16, 16, icon_kit.pixmap(key, 16, ratio=2))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x + 4, 168, cw - 8, 20), Qt.AlignmentFlag.AlignHCenter, label)
    p.end(); img.save(path)


if __name__ == "__main__":
    v = {
        "x_i1": (beam(), "ana"),
        "x_i2": (beam(web="a"), "ana"),
        "x_i3": (beam(W=5.6, L=9.6, H=12.4, ft=2.0, tw=2.0), "ana"),
        "x_i4": (beam(W=5.6, L=9.6, H=12.4, ft=2.0, tw=2.0, web="a"), "ana"),
    }
    icon_kit.register(v)
    sheet([("1 plain web", "x_i1"), ("2 purple web", "x_i2"), ("3 thinner, plain", "x_i3"), ("4 thinner, purple", "x_i4")], "/tmp/wear_rec/icons/b1_closer_try.png")
    print("ok")
