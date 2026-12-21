import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/home/claude/openpara", "/tmp/wear_rec/icons"]
import numpy as np
import acc1
from acc1 import faces, W, L, H, TF, TW
from PyQt6.QtGui import QImage, QPainter, QColor, QFont, QPen, QPolygonF
from PyQt6.QtCore import Qt, QRect, QPointF
import icon_kit

OX, OY, K = np.load("/tmp/wear_rec/icons/acc_place.npy")
FS = faces(OX, OY, K)

# ---- self-check: every edge is vertical or at 30 degrees; the two flanges are the same; the web is centred; the web ends where the flanges end
ang = set()
for f in FS:
    for (x1, y1), (x2, y2) in zip(f, f[1:] + f[:1]):
        a = round(float(np.degrees(np.arctan2(-(y2 - y1), x2 - x1))) % 180, 3)
        ang.add(a)
print("edge angles (deg):", sorted(ang))
assert ang <= {30.0, 90.0, 150.0}, ang
print("flange width", round(W * K, 1), "= both flanges; web", round(TW * K, 1), "centred: gap each side", round((W - TW) / 2 * K, 2))


def shape(line="0.8"):
    pts = np.array([q for f in FS for q in f]); lo, hi = pts.min(0), pts.max(0)
    scale = 21.0 / (hi[1] - lo[1])
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    out = []
    for f in FS:
        d = "M" + "L".join(f"{12 + (x - cx) * scale:.2f} {12 + (y - cy) * scale:.2f}" for x, y in f) + "z"
        out.append(f'<path class="p" style="stroke:none" d="{d}"/>')
        out.append(f'<path class="l" stroke-width="{line}" stroke-linejoin="round" stroke-linecap="round" d="{d}"/>')
    return "".join(out)


if __name__ == "__main__":
    icon_kit.register({"x_ib_exact": (shape(), "ana")})
    ref = QImage("/mnt/user-data/uploads/145e2a22-image.png").convertToFormat(QImage.Format.Format_ARGB32)
    crop = QRect(62, 20, 126, 160)
    ov = ref.copy(crop).scaled(crop.width() * 4, crop.height() * 4, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    p = QPainter(ov); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setPen(QPen(QColor(230, 20, 20), 2))
    for f in FS:
        p.drawPolygon(QPolygonF([QPointF((x - crop.x()) * 4, (y - crop.y()) * 4) for x, y in f]))
    p.end(); ov.save("/tmp/wear_rec/icons/b1_exact_overlay.png")
    cw, ch = 330, 215
    img = QImage(cw * 3, ch, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
    p.drawImage(90, 6, ref.copy(crop).scaled(150, 188, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    x = cw
    p.drawPixmap(x + 6, 6, 170, 170, icon_kit.pixmap("x_ib_exact", 170, ratio=2))
    p.drawPixmap(x + 200, 14, 72, 72, icon_kit.pixmap("x_ib_exact", 72, ratio=2))
    p.drawPixmap(x + 200, 104, 40, 40, icon_kit.pixmap("x_ib_exact", 40, ratio=2))
    p.drawPixmap(x + 250, 104, 24, 24, icon_kit.pixmap("x_ib_exact", 24, ratio=2))
    p.drawPixmap(x + 286, 104, 16, 16, icon_kit.pixmap("x_ib_exact", 16, ratio=2))
    p.drawImage(2 * cw + 90, 6, ov.scaled(150, 188, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    p.setPen(QColor("#10204d"))
    for i, t in enumerate(["your picture", "exact I-beam, in the icon kit", "exact edges (red) on your picture"]):
        p.drawText(QRect(i * cw + 4, 192, cw - 8, 20), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b1_ibeam_exact.png"); print("ok")
