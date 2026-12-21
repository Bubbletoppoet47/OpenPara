import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from fen3 import *

def sharp(lines, w, col=WIRE):
    return f'<path d="{"".join(seg_path(l) for l in lines)}" fill="none" stroke="{col}" stroke-width="{w}" stroke-linecap="butt" stroke-linejoin="miter" stroke-miterlimit="6"/>'
HEXL = hex_lines(clipR, 12, 12.0, 2.7)          # closed hexagon outlines cut to the rectangle (joined pieces)
T0 = svg(wires(HEXL, 0.4, WIRE))                 # the thin round-ended version, for reference
T1 = svg(sharp(HEXL, 0.35)); T2 = svg(sharp(HEXL, 0.45)); T3 = svg(sharp(HEXL, 0.6))
OPT = [("1  before: round ends and corners", T0), ("2  sharp corners, wire 0.35", T1), ("3  sharp corners, wire 0.45", T2), ("4  sharp corners, wire 0.6", T3)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 2, 400, 400
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, (t, s) in enumerate(OPT):
        x = (k % cols) * cw; y = (k // cols) * rh
        open(f"/tmp/wear_rec/icons/fence_sharp_{k}.svg", "w").write(s)
        p.drawImage(x + 20, y + 5, px(s, 330, 1)); p.drawImage(x + 140, y + 350, px(s, 24, 1)); p.drawImage(x + 190, y + 358, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 375, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b19_fence_d.png"); print("ok")
