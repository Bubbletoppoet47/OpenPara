import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/home/claude/openpara"]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit
icon_kit._ensure()


def oblique(W=12.0, H=14.0, ft=3.2, tw=3.6, L=5.0, kx=1.0, ky=0.7, x0=None, ybot=None, web="a", top="p", side="b"):
    """An I-section beam, front face in true shape, its length running up and to the right."""
    a, b = (W - tw) / 2, (W + tw) / 2
    dx, dy = kx * L, ky * L
    if x0 is None:
        x0 = (24 - (W + dx)) / 2
    if ybot is None:
        ybot = (24 - (H + dy)) / 2 + H + dy
    def P(x, t, z):
        return (x0 + x + kx * t, ybot - z - ky * t)
    def poly(cls, pts):
        return f'<path class="{cls}" d="M' + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + 'z" stroke-linejoin="bevel"/>'
    el = []
    el.append(poly(web, [P(b, 0, ft), P(b, L, ft), P(b, L, H - ft), P(b, 0, H - ft)]))           # the web's right face
    el.append(poly("b", [P(b, 0, ft), P(W, 0, ft), P(W, L, ft), P(b, L, ft)]))                    # bottom flange, upper face
    el.append(poly(side, [P(W, 0, 0), P(W, L, 0), P(W, L, ft), P(W, 0, ft)]))                     # bottom flange, right side
    el.append(poly(side, [P(W, 0, H - ft), P(W, L, H - ft), P(W, L, H), P(W, 0, H)]))             # top flange, right side
    el.append(poly(top, [P(0, 0, H), P(W, 0, H), P(W, L, H), P(0, L, H)]))                        # top flange, upper face
    prof = [(0, 0), (W, 0), (W, ft), (b, ft), (b, H - ft), (W, H - ft), (W, H), (0, H), (0, H - ft), (a, H - ft), (a, ft), (0, ft)]
    el.append(poly("b", [P(x, 0, z) for x, z in prof]))                                           # the I-shaped front
    return "".join(el)

if __name__ == "__main__":
    shapes = {"x_ob_purple": (oblique(web="a"), "ana"), "x_ob_plain": (oblique(web="b"), "ana"),
              "x_ob_deep": (oblique(L=7.0, kx=1.0, ky=0.5, W=11.0, H=13.0, ft=3.0, tw=3.4, web="a"), "ana")}
    icon_kit.register(shapes)
    keys = list(shapes)
    cw = 300; ch = 215
    img = QImage(cw * 3, ch, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
    for i, k in enumerate(keys):
        x = i * cw
        p.drawPixmap(x + 12, 14, 128, 128, icon_kit.pixmap(k, 128, ratio=2))
        p.drawPixmap(x + 158, 20, 56, 56, icon_kit.pixmap(k, 56, ratio=2))
        p.drawPixmap(x + 158, 92, 32, 32, icon_kit.pixmap(k, 32, ratio=2))
        p.drawPixmap(x + 204, 92, 24, 24, icon_kit.pixmap(k, 24, ratio=2))
        p.drawPixmap(x + 240, 92, 16, 16, icon_kit.pixmap(k, 16, ratio=2))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x + 4, 160, cw - 8, 20), Qt.AlignmentFlag.AlignHCenter, k)
    p.end(); img.save("/tmp/wear_rec/icons/b1_oblique_try.png")
    img2 = QImage(1180, 380, QImage.Format.Format_ARGB32); img2.fill(QColor("#ffffff"))
    p = QPainter(img2); x = 10
    for k in keys[:2]:
        p.drawPixmap(x, 10, 360, 360, icon_kit.pixmap(k, 360, ratio=1)); x += 380
        for s in (24, 16):
            im = icon_kit.image(k, s, 1).scaled(s * 8, s * 8, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
            p.drawImage(x, 10 if s == 24 else 214, im)
        x += 200
    p.end(); img2.save("/tmp/wear_rec/icons/b1_oblique_zoom.png"); print("ok")
