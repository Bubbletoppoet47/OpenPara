import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from mot3 import *
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
pf = dict(P, shaft_tip=1.33)
PAL = dict(teal="#12b5b0", navy="#0a2f55", dblue="#0f4a6e", lblue="#8fd3f4", pale="#f3fbff")
SH = PAL["pale"]
V = [("1  navy body", icon(PAL["navy"], shaft=SH, p=pf)), ("2  dark blue body", icon(PAL["dblue"], shaft=SH, p=pf)), ("3  teal body", icon(PAL["teal"], shaft=SH, p=pf)),
     ("4  light blue body", icon(PAL["lblue"], shaft=SH, p=pf)), ("5  pale body", icon(PAL["pale"], shaft=BODY, p=pf))]
if __name__ == "__main__":
    cols, cw, rh = 3, 400, 380
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i, (t, s) in enumerate(V):
        x = (i % cols) * cw; y = (i // cols) * rh
        p.drawImage(x + 20, y + 10, px(s, 300, 1)); p.drawImage(x + 335, y + 20, px(s, 48, 1)); p.drawImage(x + 335, y + 80, px(s, 24, 1)); p.drawImage(x + 372, y + 86, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 330, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b16_motor_g.png"); print("ok")
