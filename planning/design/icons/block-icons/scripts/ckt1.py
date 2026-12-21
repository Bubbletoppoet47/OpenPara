import sys, math
sys.path[:0] = ["/tmp/wear_rec/icons"]
from ctl2 import *
TEAL = icon_kit._tone("asm")["acc"]
print("teal", TEAL)
TW = 1.2

def zig(x0, x1, y, amp, n=6, col=None, w=TW):
    col = col or TEAL
    step = (x1 - x0) / n
    pts = [(x0, y)] + [(x0 + step * (i + 0.5), y + (-amp if i % 2 == 0 else amp)) for i in range(n)] + [(x1, y)]
    return line("M" + "L".join(f"{a:.2f} {b:.2f}" for a, b in pts), w, col)

def term(x, y, r=0.95):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="#ffffff" {O}/>'

def batt_left(x, yc, lg=2.4, sh=1.4):
    """battery on a vertical wire: long plate above (ink), short plate below (teal, heavier); returns svg and the two wire ends"""
    ya, yb = yc - 1.2, yc + 1.2
    return (line(f"M{x - lg} {ya}H{x + lg}", 0.8) + line(f"M{x - sh} {yb}H{x + sh}", 1.6, TEAL)), ya, yb

# 1  resistor on a plate
O1 = svg(panel(2.5, 5, 21.5, 19) + line("M4.8 12H7", LW) + zig(7, 17, 12, 3.2) + line("M17 12H19.2", LW) + term(4.8, 12, 0.9) + term(19.2, 12, 0.9))

# 2  loop: battery on the left, resistor on top
bs, ya, yb = batt_left(4.5, 12)
O2 = svg(line(f"M4.5 {ya}V5.5H8.5") + zig(8.5, 17, 5.5, 2.4, 5) + line(f"M17 5.5H21V18.5H4.5V{yb}") + bs)

# 3  loop: battery on the left, LED on top that glows
bs, ya, yb = batt_left(4.5, 14.25)
tri = f'<path d="M10.4 6.6V11.4L14.6 9z" fill="{TEAL}" {O}/>'
O3 = svg(line(f"M4.5 {ya}V9H10.4") + line("M15.4 9H21V19.5H4.5V" + str(yb)) + bs + tri
         + line("M15.1 6.9V11.1", 0.9)
         + line("M12.3 5.3L14.9 2.7", 0.5) + head(15.3, 2.3, -45, 1.1) + line("M15.2 5.5L17.8 2.9", 0.5) + head(18.2, 2.5, -45, 1.1))

# 4  oscilloscope screen with a sine trace
pts = []
for i in range(81):
    x = 4.2 + 15.6 * i / 80
    pts.append((x, 12 - 5.3 * math.sin(2 * math.pi * 2 * i / 80)))
sine = "M" + "L".join(f"{a:.2f} {b:.2f}" for a, b in pts)
grid4 = line("M8.25 3.5V20.5M12 3.5V20.5M15.75 3.5V20.5M2.5 8.2H21.5M2.5 12H21.5M2.5 15.8H21.5", 0.25, GREY)
O4 = svg(panel(2.5, 3.5, 21.5, 20.5) + grid4 + line(sine, 1.2, TEAL))

# 5  a big LED symbol with its light
O5 = svg(
    line("M1.5 15H7.6") + line("M16 15H22.5") + f'<path d="M7.6 10.8V19.2L15.3 15z" fill="{TEAL}" {O}/>' + line("M15.7 10.4V19.6", 1.0)
    + line("M10.4 7.6L13.2 4.8", 0.55) + head(13.6, 4.4, -45, 1.3) + line("M13.8 8.8L16.6 6", 0.55) + head(17.0, 5.6, -45, 1.3)
)

# 6  R then C to ground (an RC filter)
O6 = svg(
    line("M1.5 7H5") + zig(5, 13.5, 7, 2.5, 5) + line("M13.5 7H21.2") + f'<circle cx="17" cy="7" r="0.9" fill="{INK}"/>' + term(22.0, 7, 0.9)
    + line("M17 7V11.5") + line("M14.4 11.5H19.6", 0.8) + line("M14.4 13.9H19.6", 1.6, TEAL) + line("M17 13.9V17.2")
    + line("M14.0 17.2H20", 0.6) + line("M15.0 18.9H19", 0.6) + line("M16.0 20.6H18", 0.6)
)
OPT5 = [("1  resistor on a plate", O1), ("2  loop: battery and resistor", O2), ("3  loop: battery and glowing LED", O3),
        ("4  oscilloscope trace", O4), ("5  LED symbol", O5), ("6  RC filter to ground", O6)]
if __name__ == "__main__":
    cols, cw, rh = 3, 300, 330
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (t, s) in enumerate(OPT5):
        x = (i % cols) * cw; y = (i // cols) * rh
        p.drawImage(x + 20, y + 10, px(s, 260, 1))
        p.drawImage(x + 90, y + 276, px(s, 24, 1)); p.drawImage(x + 130, y + 284, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b15_circuits_a.png"); print("ok")
