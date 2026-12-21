import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/home/claude/openpara", "/tmp/wear_rec/icons"]
import numpy as np
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit
icon_kit._ensure()
import acc1
from acc1 import W, L, H, TF, TW, C30, S30

OX, OY, K = np.load("/tmp/wear_rec/icons/acc_place.npy")
# one light, from the upper left and the front (the same side the kit's raised edges are lit from): toward the light = (-0.5, -0.45, 0.75) in (u, v, z)
LU, LV, LZ = -0.5, -0.45, 0.75


def build(line="0.8", web_shade=0.10, side_shade=0.20, cast_shade=0.30):
    w, l, h, tf, tw = W * K, L * K, H * K, TF * K, TW * K
    a, b = (w - tw) / 2, (w + tw) / 2
    S = lambda u, v, z: (OX + C30 * (u + v), OY + S30 * (u - v) - z)
    # faces, far to near
    web = [S(b, 0, tf), S(b, l, tf), S(b, l, h - tf), S(b, 0, h - tf)]
    bot_top = [S(b, 0, tf), S(w, 0, tf), S(w, l, tf), S(b, l, tf)]
    bot_side = [S(w, 0, 0), S(w, l, 0), S(w, l, tf), S(w, 0, tf)]
    top_side = [S(w, 0, h - tf), S(w, l, h - tf), S(w, l, h), S(w, 0, h)]
    top_face = [S(0, 0, h), S(w, 0, h), S(w, l, h), S(0, l, h)]
    front = [S(u, 0, z) for u, z in [(0, 0), (w, 0), (w, tf), (b, tf), (b, h - tf), (w, h - tf), (w, h), (0, h), (0, h - tf), (a, h - tf), (a, tf), (0, tf)]]
    # the web (and the top flange above it) shades the bottom flange's upper face from this light; only a wedge at the near end is lit:
    # a point (u, v) there is lit when v < (|LV| / |LU|) (u - b)
    r = abs(LV) / abs(LU)
    wedge = [S(b, 0, tf), S(w, 0, tf), S(w, r * (w - b), tf)]
    allp = np.array([q for f in (web, bot_top, bot_side, top_side, top_face, front) for q in f])
    lo, hi = allp.min(0), allp.max(0)
    sc = 21.0 / (hi[1] - lo[1]); cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    D = lambda f: "M" + "L".join(f"{12 + (x - cx) * sc:.2f} {12 + (y - cy) * sc:.2f}" for x, y in f) + "z"
    attr = f'stroke-width="{line}" stroke-linejoin="round" stroke-linecap="round"'
    def face(cls, f, shade=0.0, outline=True):
        s = f'<path class="{cls}" style="stroke:none" d="{D(f)}"/>'          # flat fill: no raised edge, the light is in the tones
        if shade:
            s += f'<path class="k" style="opacity:{shade}" d="{D(f)}"/>'
        if outline:
            s += f'<path class="l" {attr} d="{D(f)}"/>'
        return s
    el = []
    el.append(face("a", web, web_shade))                      # the web: the analysed face, in the family's purple, turned away from the light
    el.append(face("b", bot_top, cast_shade, outline=False))  # bottom flange, upper face: in the web's shadow ...
    el.append(face("p", wedge, 0.0, outline=False))           # ... except the lit wedge at the near end (lit like the top face)
    el.append(f'<path class="l" {attr} d="{D(bot_top)}"/>')
    el.append(face("b", bot_side, side_shade))                # outer sides turn away from the light
    el.append(face("b", top_side, side_shade))
    el.append(face("p", top_face))                            # the top faces the light
    el.append(face("b", front))                               # the I faces the light from the front
    return "".join(el)


def sheet(path, shapes, labels):
    cw, ch = 330, 215
    img = QImage(cw * len(shapes), ch, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
    for i, (k, t) in enumerate(zip(shapes, labels)):
        x = i * cw
        p.drawPixmap(x + 6, 6, 170, 170, icon_kit.pixmap(k, 170, ratio=2))
        p.drawPixmap(x + 200, 14, 72, 72, icon_kit.pixmap(k, 72, ratio=2))
        p.drawPixmap(x + 200, 104, 40, 40, icon_kit.pixmap(k, 40, ratio=2))
        p.drawPixmap(x + 250, 104, 24, 24, icon_kit.pixmap(k, 24, ratio=2))
        p.drawPixmap(x + 286, 104, 16, 16, icon_kit.pixmap(k, 16, ratio=2))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x + 4, 192, cw - 8, 20), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save(path)


if __name__ == "__main__":
    import acc2
    icon_kit.register({"x_ib_exact": (acc2.shape(), "ana"), "x_ib_lit": (build(), "ana")})
    sheet("/tmp/wear_rec/icons/b1_ibeam_lit.png", ["x_ib_exact", "x_ib_lit"], ["exact I-beam (before)", "with colour, shading and shadow"])
    print("ok")
