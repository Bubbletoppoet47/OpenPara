import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from s2d2 import *

# the colours of the OpenPara logo (assets/openpara-logo.svg)
TEAL, NAVY, P_FILL, MESH_LT, PALE = "#12b5b0", "#0a2f55", "#0f4a6e", "#8fd3f4", "#f3fbff"


def svg2(fill, md, mesh_col, mesh_op, defs=""):
    out = f"<defs>{defs}</defs>"
    out += f'<path d="{OD}" fill="{fill}" stroke="none"/>'
    out += f'<path d="{md}" fill="none" stroke="{mesh_col}" stroke-opacity="{mesh_op}" stroke-width="0.3" stroke-linecap="round"/>'
    out += f'<path d="{OD}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">{out}</svg>'


M1 = mesh("tri", UNI)
LOGO_G = grad([(0, TEAL), (1, NAVY)])
OPT = [
 ("purple M1 (as before)", svg(PUR, M1)),
 ("L1  logo blue, light mesh", svg2(P_FILL, M1, MESH_LT, 0.95)),
 ("L2  logo teal to navy", svg2("url(#g)", M1, PALE, 0.8, LOGO_G)),
 ("L3  light blue, dark mesh", svg2(MESH_LT, M1, P_FILL, 0.9)),
]
if __name__ == "__main__":
    cw = 230
    img = QImage(cw * 4, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
    for i, (t, s) in enumerate(OPT):
        x = i * cw
        p.drawImage(x + 10, 0, px(s, 250, 1))
        p.drawImage(x + 80, 252, px(s, 24, 1)); p.drawImage(x + 120, 260, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 304, cw, 30), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, t)
    p.end(); img.save("/tmp/wear_rec/icons/b4_static2d_c.png"); print("ok")
