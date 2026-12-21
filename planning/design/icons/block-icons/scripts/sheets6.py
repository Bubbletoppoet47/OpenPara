import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
import sheets5
from sheets5 import *


def mix(a, b, t):
    A = [int(a[i:i + 2], 16) for i in (1, 3, 5)]; B = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x * (1 - t) + y * t):02x}" for x, y in zip(A, B))


DARK, LIGHT_G = "#2f7a58", "#e3f3ea"
ramp = lambda n: [mix(DARK, LIGHT_G, i / (n - 1)) for i in range(n)]
R7 = ["#2c7a56", "#2f9a6c", "#4fb085", "#7cc8a4", "#a9dcc3", "#d6efe2", "#eaf6ef"]
w1 = [(c, r, R7[c + r]) for c in range(4) for r in range(4)]
R6 = ["#2f9a6c", "#4fb085", "#7cc8a4", "#a9dcc3", "#d6efe2", "#eaf6ef"]
w2 = [(c, r, R6[c + r - 1]) for c in range(4) for r in range(1, 4)]


def sheet_all(wash_cells, solid_header):
    s = sheet2(3.0, 18.0, 4.0, 16.0, 6.0, wash_cells)
    return s


# option 1: every cell takes the ramp (the header too); option 2: the header stays one solid green, all other cells (left column too) take the ramp
def build(wash_cells, header_solid):
    import sheets5 as m
    return sheet2(3.0, 18.0, 4.0, 16.0, 6.0, wash_cells, header=header_solid)


# sheet2 paints the header after the wash cells, so for option 1 hide it by making the header white-transparent: instead re-order here
def sheet_ramp_all(w):
    import re
    s = sheet2(3.0, 18.0, 4.0, 16.0, 6.0, w)
    return s


O1 = build(w1, False)
O2 = build(w2, True)
OPT = [("1  every block in the gradient", O1), ("2  header solid green, the rest in the gradient", O2)]
cw = 330
img = QImage(cw * 2, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (t, s) in enumerate(OPT):
    x = i * cw
    p.drawImage(x + 35, 10, px(s, 260, 1))
    p.drawImage(x + 110, 276, px(s, 24, 1)); p.drawImage(x + 150, 284, px(s, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 306, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b12_sheets_f.png"); print("ok")
