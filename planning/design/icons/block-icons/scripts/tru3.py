import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from tru2 import *

# B  thinner roof truss: lighter frame, finer webs
outerB = Pg2([(2.0, 18.0), (22.0, 18.0), (12.0, 4.8)])
fB = frame(outerB, 1.9)
ap = (12.0, 5.4)
rl, rr = (6.9, 12.2), (17.1, 12.2)
b1, b2 = (8.9, 17.2), (15.1, 17.2)
B3 = svg(build([(fB, BODY)] + webs([(ap, b1), (ap, b2), (rl, b1), (rr, b2)], 1.1, outerB)))

# D  Warren truss on supports: pin (triangle) at the left, roller (triangle + circle) at the right, ground line
top, bot = 4.5, 14.5
outerD = Pg2([(3.0, top), (21.0, top), (21.0, bot), (3.0, bot)])
chD = [(Pg2([(3.0, top), (21.0, top), (21.0, top + 1.9), (3.0, top + 1.9)]), BODY), (Pg2([(3.0, bot - 1.9), (21.0, bot - 1.9), (21.0, bot), (3.0, bot)]), BODY)]
n = 4; xs = [3.0 + 18.0 * i / n for i in range(n + 1)]
ptsD = [(xs[i], bot - 0.9 if i % 2 == 0 else top + 0.9) for i in range(n + 1)]
wD = webs([(ptsD[i], ptsD[i + 1]) for i in range(n)], 1.4, outerD)
pin = Pg2([(3.0, bot), (0.8, 19.0), (5.2, 19.0)])
roll = Pg2([(21.0, bot), (18.8, 18.2), (23.2, 18.2)])
Dsvg = build(chD + wD)
Dsvg += f'<path d="{P2(list(pin.exterior.coords))}" fill="{ACC_L if False else "#ffffff"}" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
Dsvg += f'<path d="{P2(list(roll.exterior.coords))}" fill="#ffffff" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
Dsvg += f'<circle cx="21" cy="19.4" r="1.0" fill="#ffffff" stroke="{INK}" stroke-width="0.53"/>'
Dsvg += f'<path d="M0.5 20.9H23.5" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linecap="round"/>'
D3 = svg(Dsvg)
OPT = [("original", None), ("A  Warren truss", A2), ("B  roof (Fink) truss", B3), ("C  the original shape, redrawn", C2), ("D  Warren truss on supports", D3), ("E  one member with its cuts", E_)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import wb_kit; wb_kit.ready()
    cols, cw, rh = 3, 300, 340
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i, (t, s) in enumerate(OPT):
        x = (i % cols) * cw; y = (i // cols) * rh
        if s is None:
            p.drawPixmap(x + 20, y + 10, 260, 260, icon_kit.pixmap("wb_truss", 260, 1))
            p.drawPixmap(x + 90, y + 280, 24, 24, icon_kit.pixmap("wb_truss", 24, 1)); p.drawPixmap(x + 130, y + 288, 16, 16, icon_kit.pixmap("wb_truss", 16, 1))
        else:
            p.drawImage(x + 20, y + 10, px(s, 260, 1)); p.drawImage(x + 90, y + 280, px(s, 24, 1)); p.drawImage(x + 130, y + 288, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 312, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b18_truss_c.png"); print("ok")
