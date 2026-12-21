import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from ckt2 import *
CFG = ik._tone("cfg")["acc"]; print("cfg", ik._tone("cfg"))
F2 = lambda v: f"{v:.2f}"

def circ(cx, cy, r, fill="#ffffff", w=0.53):
    return f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}" stroke="{INK}" stroke-width="{w}"/>'

def half_disc(cx, cy, r, left=True, fill=CFG):
    sx = cx
    big = 0
    d = f"M{sx} {cy - r}A{r} {r} 0 0 {0 if left else 1} {sx} {cy + r}z"
    return f'<path d="{d}" fill="{fill}" stroke="none"/>'

def polar(cx, cy, r, deg):
    a = math.radians(deg); return cx + r * math.cos(a), cy + r * math.sin(a)

# M1  the original idea in the new style: round body, a bold M, shaft stubs
def M_():
    return glyph("M", 12, 12, 7.2, CFG)
M1 = svg(line("M1.5 12H4.4", 0.9) + line("M19.6 12H22.5", 0.9) + circ(12, 12, 7.6) + M_())

# M2  motor seen from the end: stator ring with six coils, a two-pole rotor
coils = ""
for k in range(6):
    x, y = polar(12, 12, 7.9, 60 * k - 90)
    coils += f'<rect x="{F2(x - 1.35)}" y="{F2(y - 1.6)}" width="2.7" height="3.2" rx="0.5" fill="{CFG}" stroke="{INK}" stroke-width="0.4" transform="rotate({60 * k} {F2(x)} {F2(y)})"/>'
M2 = svg(circ(12, 12, 10, BODY) + coils + circ(12, 12, 5.4) + half_disc(12, 12, 3.6, True) + circ(12, 12, 3.6, "none") + f'<circle cx="12" cy="12" r="0.9" fill="{INK}"/>')

# M3  motor from the side: body, flange, shaft, three phase wires
M3 = svg(
    line("M0.8 9.2H4M0.8 12H4M0.8 14.8H4", 0.6)
    + f'<rect x="4" y="6.5" width="11" height="11" rx="1" fill="{BODY}" {O}/>'
    + f'<rect x="8.2" y="6.5" width="3.2" height="11" fill="{CFG}" {O}/>'
    + f'<rect x="15" y="5.5" width="2.6" height="13" rx="0.6" fill="#ffffff" {O}/>'
    + f'<rect x="17.6" y="10.9" width="5" height="2.2" fill="#ffffff" {O}/>'
)

# M4  a magnet rotor (N / S) turning past a Hall sensor
R4x, R4y, R4 = 9.5, 13, 6.2
ax, ay = polar(R4x, R4y, 9.0, -160); bx, by = polar(R4x, R4y, 9.0, -60)
M4 = svg(
    half_disc(R4x, R4y, R4, True) + circ(R4x, R4y, R4, "none") + f'<circle cx="{R4x}" cy="{R4y}" r="0.9" fill="{INK}"/>'
    + f'<path d="M{F2(ax)} {F2(ay)}A9 9 0 0 1 {F2(bx)} {F2(by)}" fill="none" stroke="{INK}" stroke-width="0.6" stroke-linecap="round"/>' + head(bx, by, 22, 1.3)
    + line("M19.6 17.4V19.8M21.2 17.4V19.8", 0.5) + f'<rect x="18.2" y="10.8" width="4.4" height="6.6" rx="0.6" fill="{BODY}" {O}/>'
)

# M5  an encoder disc: tick ring and a pointer
ticks = ""
for k in range(24):
    x0, y0 = polar(12, 12, 8.1, 15 * k); x1, y1 = polar(12, 12, 6.6 if k % 2 else 5.8, 15 * k)
    ticks += f"M{F2(x0)} {F2(y0)}L{F2(x1)} {F2(y1)}"
x2, y2 = polar(12, 12, 6.2, -60)
M5 = svg(circ(12, 12, 9.6) + line(ticks, 0.45) + line(f"M12 12L{F2(x2)} {F2(y2)}", 1.3, CFG) + f'<circle cx="12" cy="12" r="1.6" fill="{CFG}" {O}/>')

OPT7 = [("original", None), ("M1  the M, redrawn", M1), ("M2  end view: coils and rotor", M2), ("M3  side view with wires", M3), ("M4  magnet rotor and Hall sensor", M4), ("M5  encoder disc", M5)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 3, 300, 330
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (t, s) in enumerate(OPT7):
        x = (i % cols) * cw; y = (i // cols) * rh
        if s is None:
            p.drawPixmap(x + 20, y + 10, 260, 260, ik.pixmap("wb_motor", 260, 1))
            p.drawPixmap(x + 90, y + 276, 24, 24, ik.pixmap("wb_motor", 24, 1)); p.drawPixmap(x + 130, y + 284, 16, 16, ik.pixmap("wb_motor", 16, 1))
        else:
            p.drawImage(x + 20, y + 10, px(s, 260, 1))
            p.drawImage(x + 90, y + 276, px(s, 24, 1)); p.drawImage(x + 130, y + 284, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b16_motor_a.png"); print("ok")
