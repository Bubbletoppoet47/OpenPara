import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
import asm3
from asm3 import *
cubes = [(0, 0, 0, "x"), (1, 0, 0, "y"), (0, 0, 1, "z")]      # back-left, front-right, top
TEALC, GREY, WHITE = (TEAL, "shade"), (BODY, "white"), (PALE, "white")
ARR = [("teal on top, grey left, white right", {"z": TEALC, "x": GREY, "y": WHITE}),
       ("teal on top, white left, grey right", {"z": TEALC, "x": WHITE, "y": GREY}),
       ("grey on top, white left, teal right", {"z": GREY, "x": WHITE, "y": TEALC})]
cw = 300
img = QImage(cw * 3, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
res = []
for i, (nm, cols) in enumerate(ARR):
    s = scene_raw(cubes, 0.62, cols); res.append((nm, s)); x = i * cw
    p.drawImage(x + 20, 5, px(s, 260, 1))
    p.drawImage(x + 90, 275, px(s, 24, 1)); p.drawImage(x + 130, 283, px(s, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 308, cw, 24), Qt.AlignmentFlag.AlignHCenter, nm)
p.end(); img.save("/tmp/wear_rec/icons/b10_assembly_d.png"); print("ok")
import pickle; pickle.dump(res, open("/tmp/wear_rec/icons/asm_d_res.pkl", "wb"))
