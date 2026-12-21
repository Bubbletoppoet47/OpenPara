import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
import numpy as np
import partnow2 as pn
import thermal3 as t3
import light2
from light2 import unit, FILL
from light import f_tone
from thermal3 import KEY4
icon_kit = pn.icon_kit
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect

k, f = unit(KEY4), unit(FILL)
br = lambda n, amb=0.15, wk=0.75, wf=0.15: amb + wk * max(0, float(np.dot(n, k))) + wf * max(0, float(np.dot(n, f)))
B_TOP, B_SIDE, B_FRONT = br((0, 0, 1)), br((1, 0, 0)), br((0, -1, 0))
print("brightness top %.2f  right(side) %.2f  left(front) %.2f" % (B_TOP, B_SIDE, B_FRONT))
TOP = "M12 3L20 7.5L12 12L4 7.5z"
LEFT = "M4 7.5L12 12V21L4 16.5z"      # faces front-left: the beam's front (normal -v)
RIGHT = "M12 12L20 7.5V16.5L12 21z"   # faces front-right: the beam's outer sides (normal +u)
HEX = "M12 3l8 4.5v9L12 21l-8-4.5v-9z"; INNER = "M4 7.5l8 4.5 8-4.5M12 12v9"
LW = 'stroke-width="0.8" stroke-linejoin="round" stroke-linecap="round"'


def face(cls, d, brightness, b0=0.5):
    s = f'<path class="{cls}" style="stroke:none" d="{d}"/>'
    kind, op = f_tone(brightness, b0)
    if op > 0.004: s += f'<path class="{kind}" style="stroke:none;opacity:{op}" d="{d}"/>'
    return s


def cube(top_white=True):
    top = face("p", TOP, B_TOP, B_TOP) if top_white else face("b", TOP, B_TOP)
    return top + face("b", LEFT, B_FRONT) + face("b", RIGHT, B_SIDE) + f'<path class="l" {LW} fill="none" d="{INNER}"/><path class="l" {LW} fill="none" d="{HEX}"/>'


OPT = [("flat (as sent)", "pc2"), ("shaded like the beam, top white", "ps1"), ("shaded, top light grey-blue", "ps2")]
icon_kit.register({"ps1": (cube(True), "feat"), "ps2": (cube(False), "feat")})
cw = 300
img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (t, key) in enumerate(OPT):
    x = i * cw
    p.drawPixmap(x + 20, 10, 260, 260, icon_kit.pixmap(key, 260, 2))
    p.drawPixmap(x + 90, 276, 24, 24, icon_kit.pixmap(key, 24, 2)); p.drawPixmap(x + 130, 284, 16, 16, icon_kit.pixmap(key, 16, 2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b9_part_d.png"); print("ok")
