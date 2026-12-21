import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from ckt1 import *
R_ = "/home/claude/openpara"
sys.path[:0] = [R_, os.path.join(R_, "dev_addons/workbench")]
import icon_kit as ik, icon_set, wb_kit
print("ready", wb_kit.ready()); T = ik._tone("asm"); print("tone", T)
LW0 = 2 / 1.5            # the original line: stroke-width 2 in 1.5-line units
DOT = T["dot"]

def wave(x0, x1, per, amp, y=12, n=120):
    pts = [(x0 + (x1 - x0) * i / n, y - amp * math.sin(2 * math.pi * per * i / n)) for i in range(n + 1)]
    return "M" + "L".join(f"{a:.2f} {b:.2f}" for a, b in pts)

def ring(x, y=12, r=1.55):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{DOT}" stroke="{INK}" stroke-width="0.7"/>'

def wl(d, w=LW0):
    return f'<path d="{d}" fill="none" stroke="{TEAL}" stroke-width="{w}" stroke-linecap="butt" stroke-linejoin="round"/>'

S1 = svg(wl(wave(3, 21, 1.5, 5)) + ring(3) + ring(21))
S2 = svg(wl("M3 12H6") + wl(wave(6, 18, 1.5, 5)) + wl("M18 12H21") + ring(3) + ring(21))
S3 = svg(wl(wave(3, 21, 2, 5)) + ring(3) + ring(21))
S4 = svg(wl("M3 12H6.5") + wl(wave(6.5, 17.5, 1, 6)) + wl("M17.5 12H21") + ring(3) + ring(21))
ORIG = None
S5 = svg(wl(wave(3, 21, 1, 5.5)) + ring(3) + ring(21))
S6 = svg(wl(wave(3, 21, 1.5, 6.5)) + ring(3) + ring(21))
OPT6 = [("original", None), ("S1  1.5 waves", S1), ("S3  2 waves", S3), ("S5  1 wave", S5), ("S6  1.5 waves, taller", S6)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cw = 260
    img = QImage(cw * 5, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (t, s) in enumerate(OPT6):
        x = i * cw
        if s is None:
            p.drawPixmap(x + 15, 10, 230, 230, ik.pixmap("wb_circuits", 230, 1))
            p.drawPixmap(x + 70, 250, 24, 24, ik.pixmap("wb_circuits", 24, 1)); p.drawPixmap(x + 110, 258, 16, 16, ik.pixmap("wb_circuits", 16, 1))
        else:
            p.drawImage(x + 15, 10, px(s, 230, 1))
            p.drawImage(x + 70, 250, px(s, 24, 1)); p.drawImage(x + 110, 258, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 290, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b15_circuits_c.png"); print("ok")
