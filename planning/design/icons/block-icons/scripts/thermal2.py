import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
R = "/home/claude/openpara"
sys.path[:0] = [R, "/tmp/wear_rec/icons", os.path.join(R, "dev_addons/workbench")]
import numpy as np
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont, QPixmap
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit, light2

KEY4 = (-0.25, -0.80, 0.55)
LW = 'stroke-width="0.8" stroke-linejoin="round" stroke-linecap="round"'


def thermometer(cx=18.4, a=1.8, top=2.3, bulb_cy=18.3, R_=3.1, level=6.9, s=0.27):
    """A thermometer like the picture: a round-topped tube and a big bulb, fluid up to a rounded level, an empty top part, a small highlight.  No tick marks."""
    cy_top = top + a
    yj = bulb_cy - np.sqrt(R_ ** 2 - a ** 2)
    outer = (f"M{cx - a:.2f} {yj:.2f}V{cy_top:.2f}A{a} {a} 0 0 1 {cx + a:.2f} {cy_top:.2f}V{yj:.2f}"
             f"A{R_} {R_} 0 1 1 {cx - a:.2f} {yj:.2f}z")
    a2, R2 = a - s, R_ - s
    yj2 = bulb_cy - np.sqrt(R2 ** 2 - a2 ** 2)
    fluid = (f"M{cx - a2:.2f} {yj2:.2f}V{level + a2:.2f}A{a2:.2f} {a2:.2f} 0 0 1 {cx + a2:.2f} {level + a2:.2f}V{yj2:.2f}"
             f"A{R2:.2f} {R2:.2f} 0 1 1 {cx - a2:.2f} {yj2:.2f}z")
    return (f'<path class="b" style="stroke:none" d="{outer}"/>'                                   # the empty part: the family's blue-grey
            f'<path class="a" style="stroke:none" d="{fluid}"/>'                                    # the fluid: the accent colour
            f'<ellipse class="p" style="stroke:none;opacity:0.55" cx="{cx - 1.0:.2f}" cy="{bulb_cy - 0.5:.2f}" rx="0.85" ry="0.65" transform="rotate(-35 {cx - 1.0:.2f} {bulb_cy - 0.5:.2f})"/>'
            f'<path class="l" {LW} d="{outer}"/>')


beam = light2.lit2(KEY4, fit=16.5, center=(7.0, 12.8))[0]
icon_kit.register({"t_beam": (beam, "ana"), "t_th_ana": (thermometer(), "ana"), "t_th_ref": (thermometer(), "ref"), "t_th_asm": (thermometer(), "asm")})


def comp(th_key, size, ratio):
    a = icon_kit.image("t_beam", size, ratio); b = icon_kit.image(th_key, size, ratio)
    out = QImage(a)
    p = QPainter(out); p.drawImage(0, 0, b); p.end()
    px = QPixmap.fromImage(out); px.setDevicePixelRatio(ratio); return px


if __name__ == "__main__":
    items = [("purple (the icon's own accent)", "t_th_ana"), ("amber (the family's measurement colour)", "t_th_ref"), ("teal", "t_th_asm")]
    cw, ch = 330, 215
    img = QImage(cw * 4, ch, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
    ref = QImage("/mnt/user-data/uploads/100973ac-image.png")
    import numpy as _np
    arr = _np.frombuffer(ref.convertToFormat(QImage.Format.Format_RGB888).constBits().asarray(ref.width() * ref.height() * 3), _np.uint8).reshape(ref.height(), ref.width(), 3)
    ys, xs = _np.where(arr.min(2) < 200)
    box = QRect(int(xs.min()) - 20, int(ys.min()) - 20, int(xs.max() - xs.min()) + 40, int(ys.max() - ys.min()) + 40)
    r = ref.copy(box).scaled(300, 186, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    p.drawImage(10 + (310 - r.width()) // 2, 4, r)
    p.setPen(QColor("#10204d")); p.drawText(QRect(4, 192, cw - 8, 20), Qt.AlignmentFlag.AlignHCenter, "your picture")
    for i, (t, k) in enumerate(items, 1):
        x = i * cw
        p.drawPixmap(x + 6, 6, 170, 170, comp(k, 170, 2))
        p.drawPixmap(x + 200, 14, 72, 72, comp(k, 72, 2)); p.drawPixmap(x + 200, 104, 40, 40, comp(k, 40, 2))
        p.drawPixmap(x + 250, 104, 24, 24, comp(k, 24, 2)); p.drawPixmap(x + 286, 104, 16, 16, comp(k, 16, 2))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x + 4, 188, cw - 8, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b2_thermal3d_b.png"); print("ok", ref.size().width(), ref.size().height())
