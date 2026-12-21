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
W, L, H, TF, TW = 24.5, 87.7, 89.7, 6.2, 6.8       # the exact beam (picture pixels)
LU, LV, LZ = -0.5, -0.45, 0.75                      # toward the light, in (u, v, z): upper left and front


def view(psi, theta, line="0.8", web_shade=0.10, side_shade=0.20, cast_shade=0.30, fit=21.0):
    """The same beam seen by an orthographic camera turned psi degrees (45 = the old view) and raised theta degrees (35.26 = the old view)."""
    cp, sp, ct, tt = np.cos(np.radians(psi)), np.sin(np.radians(psi)), np.cos(np.radians(theta)), np.tan(np.radians(theta))
    w, l, h, tf, tw = W, L, H, TF, TW
    a, b = (w - tw) / 2, (w + tw) / 2
    S = lambda u, v, z: ((u * cp + v * sp) / ct, -z + (u * sp - v * cp) * tt)
    web = [S(b, 0, tf), S(b, l, tf), S(b, l, h - tf), S(b, 0, h - tf)]
    bot_top = [S(b, 0, tf), S(w, 0, tf), S(w, l, tf), S(b, l, tf)]
    bot_side = [S(w, 0, 0), S(w, l, 0), S(w, l, tf), S(w, 0, tf)]
    top_side = [S(w, 0, h - tf), S(w, l, h - tf), S(w, l, h), S(w, 0, h)]
    top_face = [S(0, 0, h), S(w, 0, h), S(w, l, h), S(0, l, h)]
    front = [S(u, 0, z) for u, z in [(0, 0), (w, 0), (w, tf), (b, tf), (b, h - tf), (w, h - tf), (w, h), (0, h), (0, h - tf), (a, h - tf), (a, tf), (0, tf)]]
    r = abs(LV) / abs(LU)
    wedge = [S(b, 0, tf), S(w, 0, tf), S(w, r * (w - b), tf)]
    allp = np.array([q for f in (web, bot_top, bot_side, top_side, top_face, front) for q in f])
    lo, hi = allp.min(0), allp.max(0)
    sc = fit / max(hi[0] - lo[0], hi[1] - lo[1]); cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    D = lambda f: "M" + "L".join(f"{12 + (x - cx) * sc:.2f} {12 + (y - cy) * sc:.2f}" for x, y in f) + "z"
    attr = f'stroke-width="{line}" stroke-linejoin="round" stroke-linecap="round"'
    def face(cls, f, shade=0.0, outline=True):
        s = f'<path class="{cls}" style="stroke:none" d="{D(f)}"/>'
        if shade: s += f'<path class="k" style="opacity:{shade}" d="{D(f)}"/>'
        if outline: s += f'<path class="l" {attr} d="{D(f)}"/>'
        return s
    el = [face("a", web, web_shade), face("b", bot_top, cast_shade, outline=False), face("p", wedge, 0.0, outline=False),
          f'<path class="l" {attr} d="{D(bot_top)}"/>', face("b", bot_side, side_shade), face("b", top_side, side_shade),
          face("p", top_face), face("b", front)]
    return "".join(el)


def sheet(path, keys, labels, cw=300):
    ch = 215
    img = QImage(cw * len(keys), ch, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 9))
    for i, (k, t) in enumerate(zip(keys, labels)):
        x = i * cw
        p.drawPixmap(x + 6, 6, 160, 160, icon_kit.pixmap(k, 160, ratio=2))
        p.drawPixmap(x + 190, 14, 64, 64, icon_kit.pixmap(k, 64, ratio=2))
        p.drawPixmap(x + 190, 100, 40, 40, icon_kit.pixmap(k, 40, ratio=2))
        p.drawPixmap(x + 238, 100, 24, 24, icon_kit.pixmap(k, 24, ratio=2))
        p.drawPixmap(x + 270, 100, 16, 16, icon_kit.pixmap(k, 16, ratio=2))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x + 4, 178, cw - 8, 34), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, t)
    p.end(); img.save(path)


if __name__ == "__main__":
    ISO = (45.0, 35.264)
    V = {"v_now": ISO, "v_turn": (30.0, 35.264), "v_high": (45.0, 52.0), "v_both": (30.0, 52.0)}
    icon_kit.register({k: (view(*a), "ana") for k, a in V.items()})
    sheet("/tmp/wear_rec/icons/b1_ibeam_angles.png", list(V),
          ["now", "turned toward the I end", "camera higher", "turned and higher"])
    print("ok")
