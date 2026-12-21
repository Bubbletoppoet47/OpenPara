import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
import asm2
from asm2 import *


def tone_ink(d, br, b0=0.5):
    kind, op = f_tone(br, b0)
    if op <= 0.004: return ""
    return f'<path d="{d}" fill="{"#ffffff" if kind == "p" else INK}" fill-opacity="{op}" stroke="none"/>'


asm2.tone = tone_ink            # the shadow is the family's navy ink at the same strength, as in the Part cube
name, cubes, t = LAYOUTS[1]
res = [(pt, scene_raw(cubes, t, cols)) for pt, cols in PAL]
cw = 330
img = QImage(cw * 2, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (pt, s) in enumerate(res):
    x = i * cw
    p.drawImage(x + 30, 5, px(s, 260, 1))
    p.drawImage(x + 110, 275, px(s, 24, 1)); p.drawImage(x + 150, 283, px(s, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 308, cw, 24), Qt.AlignmentFlag.AlignHCenter, "B  " + pt)
p.end(); img.save("/tmp/wear_rec/icons/b10_assembly_c.png"); print("ok")
import pickle; pickle.dump(res, open("/tmp/wear_rec/icons/asm_B_res.pkl", "wb"))
