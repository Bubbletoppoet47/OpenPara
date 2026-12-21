import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from tru4 import *

def lines_truss(pitch, tf=1.2, tw=0.9, x0=2.0, x1=22.0, tint=True, ycen=12.0, web="#3369d3", outline_ring=False):
    cx = (x0 + x1) / 2; W = (x1 - x0) / 2; h = pitch * W
    A = (x0, ycen + h / 2); B = (x1, ycen + h / 2); C = (cx, ycen - h / 2); yb = A[1]
    def ry(x): return C[1] + (yb - C[1]) * abs(x - cx) / W
    mem = []
    for k in (1, 2):
        for sg in (-1, 1):
            x = cx + sg * W * k / 3; mem.append(((x, ry(x)), (x, yb)))
    mem.append((C, (cx, yb)))
    for sg in (-1, 1):
        xi = cx + sg * W / 3; xo = cx + sg * 2 * W / 3
        mem.append(((xi, ry(xi)), (cx, yb))); mem.append(((xo, ry(xo)), (xi, yb)))
    s = ""
    tri = f"M{A[0]:.2f} {A[1]:.2f}L{B[0]:.2f} {B[1]:.2f}L{C[0]:.2f} {C[1]:.2f}Z"
    if tint: s += f'<path d="{tri}" fill="{BODY}" stroke="none"/>'
    for a, b in mem:
        s += f'<path d="M{a[0]:.2f} {a[1]:.2f}L{b[0]:.2f} {b[1]:.2f}" fill="none" stroke="{web}" stroke-width="{tw}" stroke-linecap="butt"/>'
    s += f'<path d="{tri}" fill="none" stroke="{INK}" stroke-width="{tf}" stroke-linejoin="round"/>'
    return svg(s)

if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    pitches = [(0.57, "same pitch as your photo"), (0.75, "pitch 0.75"), (1.0, "pitch 1.0")]
    cols, cw, rh = 3, 300, 330
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    n = 0
    for row, tint in enumerate([True, False]):
        for i, (pr, lab) in enumerate(pitches):
            s = lines_truss(pr, tint=tint)
            open(f"/tmp/wear_rec/icons/truss_L_{row}_{int(pr*100)}.svg", "w").write(s)
            x = i * cw; y = row * rh
            p.drawImage(x + 20, y + 5, px(s, 260, 1)); p.drawImage(x + 90, y + 270, px(s, 24, 1)); p.drawImage(x + 130, y + 278, px(s, 16, 1))
            n += 1
            p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 300, cw, 24), Qt.AlignmentFlag.AlignHCenter, f"{n}  {lab}" + ("  (tinted cells)" if tint else "  (open cells)"))
    p.end(); img.save("/tmp/wear_rec/icons/b18_truss_g.png"); print("ok")
