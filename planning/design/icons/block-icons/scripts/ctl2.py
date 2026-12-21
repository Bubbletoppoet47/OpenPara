import sys, math
sys.path[:0] = ["/tmp/wear_rec/icons"]
from ctl1 import *
import pdf2
INTER = pdf2.FONTS[0]

def glyph(s, cx, cy, cap, col="#ffffff"):
    return pdf2.text_path(INTER[1], INTER[2], s, cx, cy, cap, 0.0, col)[0]

def junction(cx, cy, r, filled=False):
    if filled:
        return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{PUR}" {O}/>'
                + line(f"M{cx - r*0.48} {cy - r*0.48}L{cx + r*0.48} {cy + r*0.48}M{cx + r*0.48} {cy - r*0.48}L{cx - r*0.48} {cy + r*0.48}", 0.55, "#ffffff"))
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#ffffff" {O}/>'
            + line(f"M{cx - r*0.48} {cy - r*0.48}L{cx + r*0.48} {cy + r*0.48}M{cx + r*0.48} {cy - r*0.48}L{cx - r*0.48} {cy + r*0.48}", 0.5))

GRAD = f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{PUR}"/><stop offset="1" stop-color="{INK}"/></linearGradient></defs>'

def rloop(x_dot, y_top, y_bot, x_j, r=1.8):
    """feedback path with rounded corners: dot -> down -> left -> up to the junction"""
    return line(f"M{x_dot} {y_top}V{y_bot - r}Q{x_dot} {y_bot} {x_dot - r} {y_bot}H{x_j + r}Q{x_j} {y_bot} {x_j} {y_bot - r}V{y_top + 2.9}")

def base(cx=5.8, cy=8.5, r=2.5, bx0=10.9, bx1=18.4, xd=20.4, yb=20, rounded=False, hs=1.5):
    s = line(f"M1.2 {cy}H{cx - r - 0.2}") + head(cx - r, cy, 0, hs)
    s += line(f"M{cx + r} {cy}H{bx0 - 0.5}") + head(bx0, cy, 0, hs)
    s += line(f"M{bx1} {cy}H22.2") + head(22.8, cy, 0, hs)
    if rounded:
        s += rloop(xd, cy, yb, cx) + head(cx, cy + r, -90, hs)
    else:
        s += line(f"M{xd} {cy}V{yb}H{cx}V{cy + r + 0.3}") + head(cx, cy + r, -90, hs)
    s += f'<circle cx="{xd}" cy="{cy}" r="0.85" fill="{INK}"/>'
    return s

cx, cy = 5.8, 8.5
# 1  current A
V1 = svg(base() + junction(cx, cy, 2.5) + f'<rect x="10.9" y="4.5" width="7.5" height="8" fill="{PUR}" {O}/>')
# 2  purple junction, white block with a G
V2 = svg(base() + junction(cx, cy, 2.5, True) + f'<rect x="10.9" y="4.5" width="7.5" height="8" fill="#ffffff" {O}/>' + glyph("G", 14.65, 8.5, 4.4, PUR))
# 3  controller and plant: two blocks in the loop
b3 = (line("M1.2 8.5H2.4") + head(2.7, 8.5, 0, 1.3))
V3 = svg(
    line("M1.2 8.5H2.5") + head(2.9, 8.5, 0, 1.3)
    + line("M7.0 8.5H8.0") + head(8.4, 8.5, 0, 1.3)
    + line("M13 8.5H14") + head(14.4, 8.5, 0, 1.3)
    + line("M19 8.5H22.3") + head(22.8, 8.5, 0, 1.3)
    + line("M20.6 8.5V20H4.9V11.1") + head(4.9, 10.7, -90, 1.3)
    + f'<circle cx="20.6" cy="8.5" r="0.8" fill="{INK}"/>'
    + junction(4.9, 8.5, 2.1)
    + f'<rect x="8.4" y="5.5" width="4.6" height="6" fill="#ffffff" {O}/>'
    + f'<rect x="14.4" y="5.5" width="4.6" height="6" fill="{PUR}" {O}/>'
)
# 4  purple junction, block shows the response
curve4 = line(step_curve(12.3, 11.3, 5.0, 4.6, tmax=8.5), 0.8, PUR)
V4 = svg(base() + junction(cx, cy, 2.5, True) + f'<rect x="10.9" y="4.5" width="7.5" height="8" fill="#ffffff" {O}/>'
         + line("M12.0 6.2V11.3H17.4", 0.35) + curve4)
# 5  a block in the feedback path too
V5 = svg(
    line("M1.2 8.5H3.4") + head(3.6, 8.5, 0) + line("M8.3 8.5H10.4") + head(10.9, 8.5, 0) + line("M18.4 8.5H22.2") + head(22.8, 8.5, 0)
    + line("M20.4 8.5V18H17.2") + line("M10.4 18H5.8V11.3") + head(5.8, 11.0, -90)
    + f'<circle cx="20.4" cy="8.5" r="0.85" fill="{INK}"/>'
    + junction(5.8, 8.5, 2.5)
    + f'<rect x="10.9" y="4.5" width="7.5" height="8" fill="{PUR}" {O}/>'
    + f'<rect x="10.4" y="15.3" width="6.8" height="5.4" fill="{BODY}" {O}/>'
)
# 6  rounded loop, larger block
V6 = svg(base(rounded=True, bx0=10.9, bx1=18.4) + junction(cx, cy, 2.5) + f'<rect x="10.9" y="4" width="7.5" height="9" rx="1.2" fill="{PUR}" {O}/>')
# 7  gradient block (purple to navy)
V7 = svg(GRAD + base() + junction(cx, cy, 2.5) + f'<rect x="10.9" y="4.5" width="7.5" height="8" fill="url(#g)" {O}/>')
# 8  purple junction, purple block, rounded loop
V8 = svg(base(rounded=True) + junction(cx, cy, 2.5, True) + f'<rect x="10.9" y="4.5" width="7.5" height="8" rx="1.0" fill="{PUR}" {O}/>' + glyph("G", 14.65, 8.5, 4.4, "#ffffff"))
OPT = [("1  current A", V1), ("2  purple junction, G block", V2), ("3  two blocks in the loop", V3), ("4  block shows the response", V4),
       ("5  block in the feedback path", V5), ("6  rounded loop, rounded block", V6), ("7  gradient block", V7), ("8  rounded, purple, G", V8)]
if __name__ == "__main__":
    cols, cw, rh = 4, 300, 330
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (t, s) in enumerate(OPT):
        x = (i % cols) * cw; y = (i // cols) * rh
        p.drawImage(x + 20, y + 10, px(s, 260, 1))
        p.drawImage(x + 90, y + 276, px(s, 24, 1)); p.drawImage(x + 130, y + 284, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b14_controls_b.png"); print("ok")
