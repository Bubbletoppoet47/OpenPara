import sys, math
sys.path[:0] = ["/tmp/wear_rec/icons"]
from sheets1 import icon_kit, INK, BODY, px, svg, QImage, QPainter, QColor, QFont, QRect, Qt
PUR = icon_kit._tone("ana")["acc"]          # #7352b2
LIL = "#e6def4"
GREY = "#808a9c"
O = f'stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"'
LW = 0.6

def line(d, w=LW, col=INK, extra=""):
    return f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round" {extra}/>'

def head(x, y, ang, s=1.5):
    """filled arrow head with its tip at (x, y) pointing along ang (degrees, 0 = right)"""
    a = math.radians(ang); c, sn = math.cos(a), math.sin(a)
    def P(u, v): return f"{x + u * c - v * sn:.3f} {y + u * sn + v * c:.3f}"
    return f'<path d="M{P(0,0)}L{P(-s,-s*0.55)}L{P(-s,s*0.55)}z" fill="{INK}" stroke="{INK}" stroke-width="0.3" stroke-linejoin="round"/>'

def step_curve(x0, y0, w, h, zeta=0.4, tmax=8.5, n=60):
    wn = 1.0; wd = wn * math.sqrt(1 - zeta ** 2)
    pts = []
    for i in range(n + 1):
        t = tmax * i / n
        y = 1 - math.exp(-zeta * wn * t) * (math.cos(wd * t) + zeta / math.sqrt(1 - zeta ** 2) * math.sin(wd * t))
        pts.append((x0 + w * i / n, y0 - h * y))
    return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts)

def panel(x0, y0, x1, y1, r=1.0, fill="#ffffff"):
    return f'<rect x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" rx="{r}" fill="{fill}" {O}/>'

# A  closed loop: summing junction -> block -> out, with feedback
cx, cy, r = 5.8, 8.5, 2.5
A = svg(
    line(f"M1.2 {cy}H{cx - r - 0.2}") + head(cx - r, cy, 0)
    + line(f"M{cx + r} {cy}H10.4") + head(10.9, cy, 0)
    + line(f"M18.4 {cy}H22.2") + head(22.8, cy, 0)
    + line(f"M20.4 {cy}V20H{cx}V{cy + r + 0.3}") + head(cx, cy + r, -90)
    + f'<circle cx="20.4" cy="{cy}" r="0.85" fill="{INK}"/>'
    + f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#ffffff" {O}/>'
    + line(f"M{cx - 1.2} {cy - 1.2}L{cx + 1.2} {cy + 1.2}M{cx + 1.2} {cy - 1.2}L{cx - 1.2} {cy + 1.2}", 0.5)
    + f'<rect x="10.9" y="4.5" width="7.5" height="8" fill="{PUR}" {O}/>'
)
# B  step response with overshoot and a dashed set value
ax0, ay0 = 5.8, 18.0
B = svg(
    panel(2.5, 3, 21.5, 21)
    + line(f"M{ax0} 5.5V{ay0}H19.5", 0.5)
    + line(f"M{ax0} 8.5H19.5", 0.4, GREY, 'stroke-dasharray="1.2 1.0"')
    + line(step_curve(ax0, ay0, 13.2, 9.5), 1.2, PUR)
)
# C  s-plane: left half tinted, poles x and a zero o
C = svg(
    f'<rect x="2.5" y="3" width="9.5" height="18" rx="0" fill="{LIL}"/>'
    + panel(2.5, 3, 21.5, 21, fill="none")
    + line("M4 12H20M12 5V19", 0.5)
    + "".join(line(f"M{x - 1.1} {y - 1.1}L{x + 1.1} {y + 1.1}M{x + 1.1} {y - 1.1}L{x - 1.1} {y + 1.1}", 1.1, PUR) for x, y in [(8, 7.8), (8, 16.2)])
    + f'<circle cx="5.6" cy="12" r="1.2" fill="#ffffff" stroke="{PUR}" stroke-width="1.0"/>'
)
# D  a block with the response inside, arrows in and out
D = svg(
    line("M1.2 12H5.8") + head(6.3, 12, 0) + line("M19.7 12H22.4") + head(22.8, 12, 0)
    + panel(6.3, 4.5, 19.7, 19.5, 0.8)
    + line("M9 8V16H17.2", 0.45)
    + line("M9 9.5H17.2", 0.35, GREY, 'stroke-dasharray="1.0 0.9"')
    + line(step_curve(9, 16, 8.2, 6.5), 1.0, PUR)
)
OPT = [("A  feedback loop", A), ("B  step response", B), ("C  poles and zero", C), ("D  block with its response", D)]
if __name__ == "__main__":
    cw = 300
    img = QImage(cw * 4, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (t, s) in enumerate(OPT):
        x = i * cw
        p.drawImage(x + 20, 10, px(s, 260, 1))
        p.drawImage(x + 90, 276, px(s, 24, 1)); p.drawImage(x + 130, 284, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b14_controls_a.png"); print("ok")
