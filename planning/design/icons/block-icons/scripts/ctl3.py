import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from ctl2 import *

def loop5(jx, jy, jr, dot, bx0, bx1, fy0, fy1, bot, fb0, fb1, fbh=None, hs=1.4):
    """forward block bx0..bx1 x fy0..fy1 (purple); feedback block fb0..fb1 x (bot-h/2 .. bot+h/2) body colour"""
    jyc = jy
    s = line(f"M1.0 {jyc}H{jx - jr - 0.2}") + head(jx - jr, jyc, 0, hs)
    s += line(f"M{jx + jr} {jyc}H{bx0 - 0.5}") + head(bx0, jyc, 0, hs)
    s += line(f"M{bx1} {jyc}H22.2") + head(22.9, jyc, 0, hs)
    s += line(f"M{dot} {jyc}V{bot}H{fb1}") + line(f"M{fb0} {bot}H{jx}V{jyc + jr + 0.3}") + head(jx, jyc + jr, -90, hs)
    s += f'<circle cx="{dot}" cy="{jyc}" r="0.85" fill="{INK}"/>'
    s += junction(jx, jyc, jr)
    s += f'<rect x="{bx0}" y="{fy0}" width="{bx1 - bx0}" height="{fy1 - fy0}" fill="{PUR}" {O}/>'
    h = fbh
    s += f'<rect x="{fb0}" y="{bot - h / 2}" width="{fb1 - fb0}" height="{h}" fill="{BODY}" {O}/>'
    return s

# reference: option 5 as shown
R = V5
# E1: only the feedback block moved to the middle of the bottom run (loop 5.8 .. 20.4, middle 13.1)
E1 = svg(loop5(5.8, 8.5, 2.5, 20.4, 10.9, 18.4, 4.5, 12.5, 18.0, 13.1 - 3.4, 13.1 + 3.4, 5.4))
# E2: everything on one centre line (x = 13.0): loop, forward block, feedback block
E2 = svg(loop5(5.4, 8.5, 2.4, 20.6, 9.8, 16.2, 4.8, 12.2, 18.0, 13.0 - 2.6, 13.0 + 2.6, 5.2))
# E3: same, the feedback block the same size as the forward block, whole icon centred up/down
E3 = svg(loop5(5.4, 7.5, 2.4, 20.6, 9.8, 16.2, 4.0, 11.0, 17.5, 9.8, 16.2, 7.0))
OPT3 = [("5  as it is now", R), ("E1  feedback block centred", E1), ("E2  all on one centre line", E2), ("E3  same size blocks", E3)]
if __name__ == "__main__":
    cw = 300
    img = QImage(cw * 4, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (t, s) in enumerate(OPT3):
        x = i * cw
        p.drawImage(x + 20, 10, px(s, 260, 1))
        p.drawImage(x + 90, 276, px(s, 24, 1)); p.drawImage(x + 130, 284, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b14_controls_c.png"); print("ok")
