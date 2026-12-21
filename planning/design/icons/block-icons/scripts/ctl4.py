import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from ctl2 import *

def v5(bx1=18.4, dot=20.4, hs_out=1.5, tip=22.8, fb0=10.4, fb1=17.2):
    cx, cy = 5.8, 8.5
    s = (line("M1.2 8.5H3.4") + head(3.6, 8.5, 0) + line("M8.3 8.5H10.4") + head(10.9, 8.5, 0)
         + line(f"M{bx1} 8.5H{tip - 0.6}") + head(tip, 8.5, 0, hs_out)
         + line(f"M{dot} 8.5V18H{fb1}") + line(f"M{fb0} 18H5.8V11.3") + head(5.8, 11.0, -90)
         + f'<circle cx="{dot}" cy="8.5" r="0.85" fill="{INK}"/>'
         + junction(5.8, 8.5, 2.5)
         + f'<rect x="10.9" y="4.5" width="{bx1 - 10.9}" height="8" fill="{PUR}" {O}/>'
         + f'<rect x="{fb0}" y="15.3" width="{fb1 - fb0}" height="5.4" fill="{BODY}" {O}/>')
    return svg(s)

R = v5()
# N1: node centred between the block edge (18.4) and the base of the arrow head (22.8 - 1.5 = 21.3)
N1 = v5(dot=(18.4 + 21.3) / 2)
# N2: block 0.5 narrower, so the output line is longer; node centred on it
N2 = v5(bx1=17.9, dot=(17.9 + 21.3) / 2)
# N3: smaller output arrow head (1.1), node centred on what is left
N3 = v5(hs_out=1.1, dot=(18.4 + (22.8 - 1.1)) / 2)
OPT4 = [("5  as it is now", R), ("N1  node centred", N1), ("N2  narrower block, node centred", N2), ("N3  smaller head, node centred", N3)]
if __name__ == "__main__":
    cw = 300
    img = QImage(cw * 4, 560, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (t, s) in enumerate(OPT4):
        x = i * cw
        p.drawImage(x + 20, 10, px(s, 260, 1))
        big = px(s, 1040, 1)                     # node close-up: grid x 15..24, y 4..13
        crop = big.copy(int(15 * 1040 / 24), int(4 * 1040 / 24), int(9 * 1040 / 24), int(9 * 1040 / 24)).scaled(260, 260, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        p.drawImage(x + 20, 272, crop)
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 536, cw, 22), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b14_controls_d.png"); print("ok")
