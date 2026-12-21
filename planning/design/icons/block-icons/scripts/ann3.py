import sys, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from ann2 import *
W1 = scene(PALE, NAVY, LBLUE, DBLUE, TEAL, TEAL)
W2 = scene(PALE, NAVY, LBLUE, DBLUE, NAVY, NAVY)
W3 = scene(PALE, NAVY, LBLUE, DBLUE, DBLUE, DBLUE)
OPT = [("1  both teal", W1), ("2  both navy", W2), ("3  both dark blue", W3)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 3, 330, 380
    img = QImage(cw * cols, rh, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, (t_, s) in enumerate(OPT):
        x = k * cw
        open(f"/tmp/wear_rec/icons/annot_d_{k+1}.svg", "w").write(s)
        p.drawImage(x + 15, 5, px(s, 300, 1)); p.drawImage(x + 115, 315, px(s, 24, 1)); p.drawImage(x + 160, 323, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 350, cw, 24), Qt.AlignmentFlag.AlignHCenter, t_)
    p.end(); img.save("/tmp/wear_rec/icons/b21_annotator_e.png"); print("ok")
