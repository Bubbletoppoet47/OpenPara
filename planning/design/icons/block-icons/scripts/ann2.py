import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from ann1 import *
TEAL, NAVY, DBLUE, LBLUE, PALE = "#12b5b0", "#0a2f55", "#0f4a6e", "#8fd3f4", "#f3fbff"

def scene(frame_fill, frame_stroke, o1, o2, b1, b2, sw=0.6, brackets=False, defs="", ostroke=None):
    ostroke = ostroke or frame_stroke
    s = defs + rr(2.5, 4.0, 19.0, 16.0, 1.5, frame_fill, stroke=frame_stroke)
    s += rr(5.7, 8.6, 4.4, 6.8, 1.0, o1, stroke=ostroke, sw=0.4) + rr(14.0, 10.4, 4.4, 5.0, 1.0, o2, stroke=ostroke, sw=0.4)
    for (x0, y0, x1, y1, col) in [(4.5, 7.4, 11.3, 16.6, b1), (12.8, 9.2, 19.6, 16.6, b2)]:
        if not brackets:
            s += f'<rect x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" fill="none" stroke="{col}" stroke-width="{sw}" stroke-linejoin="miter"/>'
        else:
            k = 2.0
            for (x, y, dx, dy) in [(x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)]:
                s += f'<path d="M{x+dx*k} {y}H{x}V{y+dy*k}" fill="none" stroke="{col}" stroke-width="{sw}" stroke-linejoin="miter" stroke-linecap="butt"/>'
    return svg(s)
grad = f'<defs><linearGradient id="pg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{PALE}"/><stop offset="1" stop-color="{LBLUE}"/></linearGradient></defs>'
V1 = scene(PALE, NAVY, LBLUE, DBLUE, TEAL, NAVY)
V2 = scene("url(#pg)", NAVY, DBLUE, DBLUE, TEAL, TEAL, defs=grad)
V3 = scene(DBLUE, NAVY, LBLUE, PALE, TEAL, TEAL, ostroke=NAVY)
V4 = scene(PALE, NAVY, LBLUE, DBLUE, TEAL, NAVY, sw=0.8, brackets=True)
OPT = [("1  pale photo, teal and navy boxes", V1), ("2  gradient photo, teal boxes", V2), ("3  dark photo, teal boxes", V3), ("4  corner-bracket boxes", V4)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 2, 400, 400
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, (t_, s) in enumerate(OPT):
        x = (k % cols) * cw; y = (k // cols) * rh
        open(f"/tmp/wear_rec/icons/annot_c_{k+1}.svg", "w").write(s)
        p.drawImage(x + 20, y + 5, px(s, 330, 1)); p.drawImage(x + 140, y + 350, px(s, 24, 1)); p.drawImage(x + 190, y + 358, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 375, cw, 24), Qt.AlignmentFlag.AlignHCenter, t_)
    p.end(); img.save("/tmp/wear_rec/icons/b21_annotator_d.png"); print("ok")
