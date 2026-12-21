import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/home/claude/openpara"]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont, QPen, QPolygonF
from PyQt6.QtCore import Qt, QRect, QPointF
app = QApplication([])
import icon_kit
icon_kit._ensure()

# ---- the beam, measured on the picture (its own pixels): origin = front, left, bottom corner of the I
OX, OY = 73.0, 158.0            # screen position of that corner
U = (22.5, 10.5)               # one flange width, down and to the right
V = (76.5, -42.0)              # the whole length, up and to the right
H, FT = 88.0, 7.5              # height of the I, thickness of a flange
WA, WB = 0.335, 0.665          # the web, as a share of the flange width (centred)


def S(u, v, z):
    return (OX + U[0] * u + V[0] * v, OY + U[1] * u + V[1] * v - z)


def faces():
    """Visible faces, far to near.  Each is a list of screen points."""
    f = []
    f.append([S(WB, 0, FT), S(WB, 1, FT), S(WB, 1, H - FT), S(WB, 0, H - FT)])                     # web, the long face
    f.append([S(WB, 0, FT), S(1, 0, FT), S(1, 1, FT), S(WB, 1, FT)])                                # bottom flange, upper face
    f.append([S(1, 0, 0), S(1, 1, 0), S(1, 1, FT), S(1, 0, FT)])                                    # bottom flange, outer side
    f.append([S(1, 0, H - FT), S(1, 1, H - FT), S(1, 1, H), S(1, 0, H)])                            # top flange, outer side
    f.append([S(0, 0, H), S(1, 0, H), S(1, 1, H), S(0, 1, H)])                                      # top flange, upper face
    prof = [(0, 0), (1, 0), (1, FT), (WB, FT), (WB, H - FT), (1, H - FT), (1, H), (0, H), (0, H - FT), (WA, H - FT), (WA, FT), (0, FT)]
    f.append([S(u, 0, z) if False else (OX + U[0] * u + 0, OY + U[1] * u - z) for u, z in [(a, b) for a, b in prof]])
    return f


# the profile list above mixes units (u in 0..1, z in pixels) - build it properly:
def faces():
    f = []
    f.append([S(WB, 0, FT), S(WB, 1, FT), S(WB, 1, H - FT), S(WB, 0, H - FT)])
    f.append([S(WB, 0, FT), S(1, 0, FT), S(1, 1, FT), S(WB, 1, FT)])
    f.append([S(1, 0, 0), S(1, 1, 0), S(1, 1, FT), S(1, 0, FT)])
    f.append([S(1, 0, H - FT), S(1, 1, H - FT), S(1, 1, H), S(1, 0, H)])
    f.append([S(0, 0, H), S(1, 0, H), S(1, 1, H), S(0, 1, H)])
    prof = [(0, 0), (1, 0), (1, FT), (WB, FT), (WB, H - FT), (1, H - FT), (1, H), (0, H), (0, H - FT), (WA, H - FT), (WA, FT), (0, FT)]
    f.append([S(u, 0, z) for u, z in prof])
    return f


def shape(scale=21.0 / 143.0, line="0.9"):
    cx, cy = 122.5, 98.5
    out = []
    for pts in faces():
        d = "M" + "L".join(f"{12 + (x - cx) * scale:.2f} {12 + (y - cy) * scale:.2f}" for x, y in pts) + "z"
        out.append(f'<path class="p" style="stroke:none" d="{d}"/>')
        out.append(f'<path class="l" stroke-width="{line}" stroke-linejoin="round" stroke-linecap="round" d="{d}"/>')
    return "".join(out)


if __name__ == "__main__":
    icon_kit.register({"x_ib_copy": (shape(), "ana")})
    ref = QImage("/mnt/user-data/uploads/145e2a22-image.png").convertToFormat(QImage.Format.Format_ARGB32)
    # overlay: my edges (red) on the picture
    crop = QRect(62, 20, 126, 158)
    ov = ref.copy(crop).scaled(crop.width() * 4, crop.height() * 4, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    p = QPainter(ov); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(230, 20, 20), 2))
    for pts in faces():
        p.drawPolygon(QPolygonF([QPointF((x - crop.x()) * 4, (y - crop.y()) * 4) for x, y in pts]))
    p.end(); ov.save("/tmp/wear_rec/icons/b1_copy_overlay.png")
    cw, ch = 330, 215
    img = QImage(cw * 3, ch, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
    r = ref.copy(crop).scaled(150, 188, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    p.drawImage(90, 6, r)
    x = cw
    p.drawPixmap(x + 6, 6, 170, 170, icon_kit.pixmap("x_ib_copy", 170, ratio=2))
    p.drawPixmap(x + 200, 14, 72, 72, icon_kit.pixmap("x_ib_copy", 72, ratio=2))
    p.drawPixmap(x + 200, 104, 40, 40, icon_kit.pixmap("x_ib_copy", 40, ratio=2))
    p.drawPixmap(x + 250, 104, 24, 24, icon_kit.pixmap("x_ib_copy", 24, ratio=2))
    p.drawPixmap(x + 286, 104, 16, 16, icon_kit.pixmap("x_ib_copy", 16, ratio=2))
    o = ov.scaled(150, 188, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    p.drawImage(2 * cw + 90, 6, o)
    p.setPen(QColor("#10204d"))
    for i, t in enumerate(["your picture", "the copy, in the icon kit", "my edges (red) on your picture"]):
        p.drawText(QRect(i * cw + 4, 192, cw - 8, 20), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b1_ibeam_copy.png"); print("ok")
