import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from sheets2 import *
X1, Y1 = X0 + W_, Y0 + H_
rh, cw_ = H_ / NR, W_ / NC
FLAP = "#cfe7da"


def sheet(f, wash_cells, inner=0.3, flap=FLAP):
    poly = f"M{X0} {Y0}H{X1 - f}L{X1} {Y0 + f}V{Y1}H{X0}z"
    s = f'<path d="{poly}" fill="#ffffff" stroke="none"/>'
    for (c, r, col) in wash_cells:
        s += f'<rect x="{X0 + c * cw_}" y="{Y0 + r * rh}" width="{cw_}" height="{rh}" fill="{col}" stroke="none"/>'
    hdr = f"M{X0} {Y0}H{X1 - f}L{X1} {Y0 + f}V{Y0 + rh}H{X0}z"
    s += f'<path d="{hdr}" fill="{GREEN}" stroke="none"/>'
    d = "".join(f"M{X0 + i * cw_} {Y0}V{Y1}" for i in range(1, NC)) + "".join(f"M{X0} {Y0 + j * rh}H{X1}" for j in range(1, NR))
    s += f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="{inner}" stroke-linecap="round"/>'
    fl = f"M{X1 - f} {Y0}V{Y0 + f}H{X1}z"
    s += f'<path d="{fl}" fill="{flap}" stroke="{INK}" stroke-width="0.4" stroke-linejoin="round"/>'
    s += f'<path d="{poly}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
    return svg(s)


OPT = [("fold 2.5", 2.5), ("fold 3.25", 3.25), ("fold 4 (the header's height)", 4.0)]
cw = 300
img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
res = []
for i, (t, f) in enumerate(OPT):
    s = sheet(f, wash); res.append((t, f, s)); x = i * cw
    p.drawImage(x + 20, 10, px(s, 260, 1))
    p.drawImage(x + 90, 276, px(s, 24, 1)); p.drawImage(x + 130, 284, px(s, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b12_sheets_d.png"); print("ok")
import pickle; pickle.dump(res, open("/tmp/wear_rec/icons/sheets_d_res.pkl", "wb"))
