import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from sheets1 import *
RAMP = ["#d6efe2", "#a9dcc3", "#7cc8a4", "#4fb085", "#2f9a6c"]     # light -> dark
wash = [(c, r, RAMP[4 - ((c - 1) + (r - 1))]) for c in (1, 2, 3) for r in (1, 2, 3)]     # reversed: darkest at the top left
C2 = svg(grid(GREEN, wash=wash))
cw = 330
img = QImage(cw * 2, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (t, s) in enumerate([("C as sent (light to dark)", C), ("C reversed (dark to light)", C2)]):
    x = i * cw
    p.drawImage(x + 35, 10, px(s, 260, 1))
    p.drawImage(x + 110, 276, px(s, 24, 1)); p.drawImage(x + 150, 284, px(s, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b12_sheets_b.png"); print("ok")
open("/tmp/wear_rec/icons/sheets_C_reversed.svg", "w").write(C2)
