import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/home/claude/openpara", "/tmp/wear_rec/icons"]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit, iso2
kw = dict(W=5.0, L=10.4, H=12.4, ft=2.1, tw=2.0)
icon_kit.register({"x_ib_plain": (iso2.beam(**kw), "ana"), "x_ib_purple": (iso2.beam(web="a", **kw), "ana")})
ref = QImage("/mnt/user-data/uploads/145e2a22-image.png").copy(QRect(62, 22, 130, 160))
cw, ch = 330, 215
items = [("your picture", None), ("1: web in body colour", "x_ib_plain"), ("2: web in purple", "x_ib_purple")]
img = QImage(cw * 3, ch, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
for i, (label, key) in enumerate(items):
    x = i * cw
    if key is None:
        r = ref.scaled(150, 185, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        p.drawImage(x + 90, 6, r)
    else:
        p.drawPixmap(x + 14, 14, 140, 140, icon_kit.pixmap(key, 140, ratio=2))
        p.drawPixmap(x + 176, 18, 64, 64, icon_kit.pixmap(key, 64, ratio=2))
        p.drawPixmap(x + 176, 100, 40, 40, icon_kit.pixmap(key, 40, ratio=2))
        p.drawPixmap(x + 226, 100, 24, 24, icon_kit.pixmap(key, 24, ratio=2))
        p.drawPixmap(x + 262, 100, 16, 16, icon_kit.pixmap(key, 16, ratio=2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x + 4, 192, cw - 8, 20), Qt.AlignmentFlag.AlignHCenter, label)
p.end(); img.save("/tmp/wear_rec/icons/b1_ibeam_closer.png"); print("ok")
