import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/home/claude/openpara"]
import numpy as np
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont, QPen, QPolygonF
from PyQt6.QtCore import Qt, QRect, QPointF
app = QApplication([])
import icon_kit
icon_kit._ensure()

# the beam as measured on the picture (its own pixels), fitted to its lines
OX, OY, Ux, Uy, Vx, Vy, H, FT, WA, WB, SB = np.load("/tmp/wear_rec/icons/fit_sb.npy")


def S(u, v, z):
    return (OX + Ux * u + Vx * v, OY + Uy * u + Vy * v - z)


def faces(setback=True):
    vw = 1 - (SB if setback else 0)
    return [
        [S(WB, 0, FT), S(WB, vw, FT), S(WB, vw, H - FT), S(WB, 0, H - FT)],                       # web, the long face
        [S(WB, 0, FT), S(1, 0, FT), S(1, 1, FT), S(WB, 1, FT)],                                   # bottom flange, upper face
        [S(1, 0, 0), S(1, 1, 0), S(1, 1, FT), S(1, 0, FT)],                                       # bottom flange, outer side
        [S(1, 0, H - FT), S(1, 1, H - FT), S(1, 1, H), S(1, 0, H)],                               # top flange, outer side
        [S(0, 0, H), S(1, 0, H), S(1, 1, H), S(0, 1, H)],                                         # top flange, upper face
        [S(u, 0, z) for u, z in [(0, 0), (1, 0), (1, FT), (WB, FT), (WB, H - FT), (1, H - FT), (1, H), (0, H), (0, H - FT), (WA, H - FT), (WA, FT), (0, FT)]],   # the I
    ]


def bbox(fs):
    pts = np.array([p for f in fs for p in f]); return pts.min(0), pts.max(0)


def shape(setback=True, line="0.8"):
    fs = faces(setback)
    lo, hi = bbox(fs)
    scale = 21.0 / (hi[1] - lo[1])
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    out = []
    for pts in fs:
        d = "M" + "L".join(f"{12 + (x - cx) * scale:.2f} {12 + (y - cy) * scale:.2f}" for x, y in pts) + "z"
        out.append(f'<path class="p" style="stroke:none" d="{d}"/>')
        out.append(f'<path class="l" stroke-width="{line}" stroke-linejoin="round" stroke-linecap="round" d="{d}"/>')
    return "".join(out)


if __name__ == "__main__":
    icon_kit.register({"x_ib_copy": (shape(), "ana")})
    ref = QImage("/mnt/user-data/uploads/145e2a22-image.png").convertToFormat(QImage.Format.Format_ARGB32)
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
    p.drawImage(90, 6, ref.copy(crop).scaled(150, 188, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    x = cw
    p.drawPixmap(x + 6, 6, 170, 170, icon_kit.pixmap("x_ib_copy", 170, ratio=2))
    p.drawPixmap(x + 200, 14, 72, 72, icon_kit.pixmap("x_ib_copy", 72, ratio=2))
    p.drawPixmap(x + 200, 104, 40, 40, icon_kit.pixmap("x_ib_copy", 40, ratio=2))
    p.drawPixmap(x + 250, 104, 24, 24, icon_kit.pixmap("x_ib_copy", 24, ratio=2))
    p.drawPixmap(x + 286, 104, 16, 16, icon_kit.pixmap("x_ib_copy", 16, ratio=2))
    p.drawImage(2 * cw + 90, 6, ov.scaled(150, 188, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    p.setPen(QColor("#10204d"))
    for i, t in enumerate(["your picture", "the copy, in the icon kit", "my edges (red) on your picture"]):
        p.drawText(QRect(i * cw + 4, 192, cw - 8, 20), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b1_ibeam_copy.png"); print("ok")
