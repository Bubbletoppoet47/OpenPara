import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from mot3 import *
from PyQt6.QtGui import QPen, QPolygonF
from PyQt6.QtCore import QPointF
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
x = np.load("/tmp/wear_rec/icons/mot3fit.npy"); cx, cy, rpx, L, ph, tip, rp = x
pf = dict(P, shaft_tip=tip)
cam_photo = CamR(rpx, cx, cy)
sil = silhouette(cam_photo, pf)
photo = QImage("/mnt/user-data/uploads/df0ada96-image.png").convertToFormat(QImage.Format.Format_ARGB32)
K = 360 / photo.height()
ph_img = photo.scaled(int(photo.width() * K), 360, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
over = ph_img.copy(); q = QPainter(over); q.setRenderHint(QPainter.RenderHint.Antialiasing)
q.setPen(QPen(QColor("#00d0ff"), 2)); q.drawPolygon(QPolygonF([QPointF(a * K, b * K) for a, b in sil.exterior.coords]))
# the plate and marker outlines too
for r_, v0 in ((pf["plate_r"], -pf["plate_h"]),):
    q.setPen(QPen(QColor("#ffd000"), 1.5)); q.drawPolygon(QPolygonF([QPointF(a * K, b * K) for a, b in ring_pts(cam_photo, r_, v0)]))
q.end()
VAR = [("a  dark body (closest to the photo)", icon("#39445f", p=pf)), ("b  light body (like the beam)", icon(BODY, p=pf)), ("c  mid grey-blue", icon(MID, p=pf))]
W_, H_ = 1230, 720
img = QImage(W_, H_, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
p.drawImage(20, 10, ph_img); p.drawImage(20 + 340, 10, over)
p.drawImage(20 + 340 * 2 + 20, 10, px(VAR[0][1], 360, 1))
p.setPen(QColor("#10204d"))
p.drawText(QRect(20, 374, 330, 24), Qt.AlignmentFlag.AlignHCenter, "your photo")
p.drawText(QRect(360, 374, 330, 24), Qt.AlignmentFlag.AlignHCenter, "outline of my model on the photo")
p.drawText(QRect(720, 374, 400, 24), Qt.AlignmentFlag.AlignHCenter, VAR[0][0])
p.drawImage(1090, 20, px(VAR[0][1], 48, 1)); p.drawImage(1090, 80, px(VAR[0][1], 24, 1)); p.drawImage(1130, 88, px(VAR[0][1], 16, 1))
for i, (t, s) in enumerate(VAR[1:]):
    x0 = 20 + i * 400
    p.drawImage(x0 + 40, 410, px(s, 260, 1)); p.drawImage(x0 + 320, 420, px(s, 48, 1)); p.drawImage(x0 + 320, 480, px(s, 24, 1)); p.drawImage(x0 + 360, 488, px(s, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x0, 680, 380, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b16_motor_f.png"); print("ok")
