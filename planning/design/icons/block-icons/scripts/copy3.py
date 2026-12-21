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
P = np.load("/tmp/wear_rec/icons/fit_bw.npy")


def faces_of(p=P):
    OX, OY, Ux, Uy, Vx, Vy, H, FTt, FTb, WA, WB, SB, BL, BR = p
    S = lambda u, v, z: (OX + Ux * u + Vx * v, OY + Uy * u + Vy * v - z)
    vw = 1 - SB
    return [
        [S(WB, 0, FTb), S(WB, vw, FTb), S(WB, vw, H - FTt), S(WB, 0, H - FTt)],                    # web, the long face
        [S(WB, 0, FTb), S(BR, 0, FTb), S(BR, 1, FTb), S(WB, 1, FTb)],                              # bottom flange, upper face
        [S(BR, 0, 0), S(BR, 1, 0), S(BR, 1, FTb), S(BR, 0, FTb)],                                  # bottom flange, outer side
        [S(1, 0, H - FTt), S(1, 1, H - FTt), S(1, 1, H), S(1, 0, H)],                              # top flange, outer side
        [S(0, 0, H), S(1, 0, H), S(1, 1, H), S(0, 1, H)],                                          # top flange, upper face
        [S(u, 0, z) for u, z in [(BL, 0), (BR, 0), (BR, FTb), (WB, FTb), (WB, H - FTt), (1, H - FTt), (1, H), (0, H), (0, H - FTt), (WA, H - FTt), (WA, FTb), (BL, FTb)]],   # the I
    ]


def shape(line="0.8", p=P):
    fs = faces_of(p)
    pts = np.array([q for f in fs for q in f]); lo, hi = pts.min(0), pts.max(0)
    scale = 21.0 / (hi[1] - lo[1])
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    out = []
    for f in fs:
        d = "M" + "L".join(f"{12 + (x - cx) * scale:.2f} {12 + (y - cy) * scale:.2f}" for x, y in f) + "z"
        out.append(f'<path class="p" style="stroke:none" d="{d}"/>')
        out.append(f'<path class="l" stroke-width="{line}" stroke-linejoin="round" stroke-linecap="round" d="{d}"/>')
    return "".join(out)


if __name__ == "__main__":
    icon_kit.register({"x_ib_copy": (shape(), "ana")})
    ref = QImage("/mnt/user-data/uploads/145e2a22-image.png").convertToFormat(QImage.Format.Format_ARGB32)
    crop = QRect(62, 20, 126, 160)
    ov = ref.copy(crop).scaled(crop.width() * 4, crop.height() * 4, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    p = QPainter(ov); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setPen(QPen(QColor(230, 20, 20), 2))
    for f in faces_of():
        p.drawPolygon(QPolygonF([QPointF((x - crop.x()) * 4, (y - crop.y()) * 4) for x, y in f]))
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
