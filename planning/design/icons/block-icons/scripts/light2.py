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
from acc4 import W, L, H, TF, TW
from light import f_tone

FILL = (0.6, -0.3, 0.74)          # a soft fill from the right, so the faces turned away from the main light are not black
unit = lambda v: np.array(v, float) / np.linalg.norm(v)


def lit2(key, wk=0.75, wf=0.15, amb=0.15, psi=45.0, theta=35.264, line="0.8", fit=21.0, center=(12.0, 12.0)):
    """Main light from the left (LU <= 0, LV < 0) plus the soft fill.  Returns the drawing and (top, side, front, shadow) brightness."""
    k, f = unit(key), unit(FILL)
    LU, LV, LZ = k
    cp, sp, ct, tt = np.cos(np.radians(psi)), np.sin(np.radians(psi)), np.cos(np.radians(theta)), np.tan(np.radians(theta))
    w, l, h, tf, tw = W, L, H, TF, TW
    a, b = (w - tw) / 2, (w + tw) / 2
    S = lambda u, v, z: ((u * cp + v * sp) / ct, -z + (u * sp - v * cp) * tt)
    br = lambda n: amb + wk * max(0, float(np.dot(n, k))) + wf * max(0, float(np.dot(n, f)))
    b_top, b_side, b_front = br((0, 0, 1)), br((1, 0, 0)), br((0, -1, 0))
    b_shadow = amb + wf * max(0, float(np.dot((0, 0, 1), f)))              # the bottom flange's upper face where the web shades it from the main light
    web = [S(b, 0, tf), S(b, l, tf), S(b, l, h - tf), S(b, 0, h - tf)]
    bot_top = [S(b, 0, tf), S(w, 0, tf), S(w, l, tf), S(b, l, tf)]
    bot_side = [S(w, 0, 0), S(w, l, 0), S(w, l, tf), S(w, 0, tf)]
    top_side = [S(w, 0, h - tf), S(w, l, h - tf), S(w, l, h), S(w, 0, h)]
    top_face = [S(0, 0, h), S(w, 0, h), S(w, l, h), S(0, l, h)]
    front = [S(u, 0, z) for u, z in [(0, 0), (w, 0), (w, tf), (b, tf), (b, h - tf), (w, h - tf), (w, h), (0, h), (0, h - tf), (a, h - tf), (a, tf), (0, tf)]]
    # lit part of the bottom flange's upper face: a point (u, v) is lit when v < r (u - b), r = |LV| / |LU|
    if abs(LU) < 1e-9:                                  # light straight along the beam: only the top flange's overhang shades it, far from the front end
        vs = min(l, abs(LV) * (h - 2 * tf) / LZ)
        lit_poly = [S(b, 0, tf), S(w, 0, tf), S(w, vs, tf), S(b, vs, tf)]
    else:
        r = abs(LV) / abs(LU)
        if r * (w - b) <= l:
            lit_poly = [S(b, 0, tf), S(w, 0, tf), S(w, r * (w - b), tf)]
        else:
            lit_poly = [S(b, 0, tf), S(w, 0, tf), S(w, l, tf), S(b + l / r, l, tf)]
    allp = np.array([q for fc in (web, bot_top, bot_side, top_side, top_face, front) for q in fc])
    lo, hi = allp.min(0), allp.max(0)
    sc = fit / max(hi[0] - lo[0], hi[1] - lo[1]); cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    D = lambda fc: "M" + "L".join(f"{center[0] + (x - cx) * sc:.2f} {center[1] + (y - cy) * sc:.2f}" for x, y in fc) + "z"
    attr = f'stroke-width="{line}" stroke-linejoin="round" stroke-linecap="round"'

    def face(cls, fc, brightness, b0, outline=True):
        s = f'<path class="{cls}" style="stroke:none" d="{D(fc)}"/>'
        kind, op = f_tone(brightness, b0)
        if op > 0.004:
            s += f'<path class="{kind}" style="stroke:none;opacity:{op}" d="{D(fc)}"/>'
        if outline:
            s += f'<path class="l" {attr} d="{D(fc)}"/>'
        return s
    B0 = 0.50
    el = [f'<path class="a" style="stroke:none" d="{D(web)}"/><path class="k" style="stroke:none;opacity:0.10" d="{D(web)}"/>',
          f'<path class="l" {attr} d="{D(web)}"/>',
          face("b", bot_top, b_shadow, B0, outline=False), face("b", lit_poly, b_top, B0, outline=False),
          f'<path class="l" {attr} d="{D(bot_top)}"/>',
          face("b", bot_side, b_side, B0), face("b", top_side, b_side, B0),
          face("p", top_face, b_top, b_top), face("b", front, b_front, B0)]
    return "".join(el), tuple(round(float(x), 2) for x in (b_top, b_side, b_front, b_shadow))


def check(key):
    """ray cast from the main light over the bottom flange's upper face: does the drawn lit polygon agree?"""
    k = unit(key); LU, LV, LZ = k
    w, l, h, tf, tw = W, L, H, TF, TW
    a, b = (w - tw) / 2, (w + tw) / 2
    boxes = [((0, w), (0, l), (h - tf, h)), ((a, b), (0, l), (tf, h - tf)), ((0, w), (0, l), (0, tf))]
    def hit(o, d):
        for (u0, u1), (v0, v1), (z0, z1) in boxes:
            t0, t1 = 0.0, 1e9
            for ax, (lo, hi) in enumerate(((u0, u1), (v0, v1), (z0, z1))):
                if abs(d[ax]) < 1e-12:
                    if o[ax] < lo or o[ax] > hi: t0, t1 = 1, 0; break
                else:
                    ta, tb = (lo - o[ax]) / d[ax], (hi - o[ax]) / d[ax]
                    t0, t1 = max(t0, min(ta, tb)), min(t1, max(ta, tb))
            if t0 < t1 and t1 > 1e-6: return True
        return False
    bad = tot = 0
    r = abs(LV) / abs(LU) if abs(LU) > 1e-9 else None
    vs = abs(LV) * (h - 2 * tf) / LZ
    for u in np.linspace(b + 0.05, w - 0.05, 40):
        for v in np.linspace(0.05, l - 0.05, 200):
            rule_lit = (v < vs) if r is None else v < r * (u - b)
            ray_lit = not hit(np.array([u, v, tf + 1e-3]), k)
            tot += 1; bad += rule_lit != ray_lit
    return tot, bad


if __name__ == "__main__":
    import acc3
    OPT = [("1  upper left, high", (-0.45, -0.35, 0.82)), ("2  upper left, low", (-0.80, -0.30, 0.52)),
           ("3  front left, high", (-0.20, -0.50, 0.84)), ("4  front left, low", (-0.25, -0.80, 0.55)),
           ("5  straight from the front", (0.0, -0.55, 0.84)), ("6  far left, nearly level", (-0.90, -0.20, 0.38))]
    shapes = {}
    for i, (t, v) in enumerate(OPT):
        s, brs = lit2(v); shapes[f"o{i + 1}"] = (s, "ana")
        print(t, "top/side/front/shadow", brs, "ray check (points, wrong):", check(v))
    icon_kit.register(shapes)
    cw, ch = 400, 330
    img = QImage(cw * 3, ch * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (k, (t, v)) in enumerate(zip(shapes, OPT)):
        x, y = (i % 3) * cw, (i // 3) * ch
        p.drawPixmap(x + 20, y + 10, 260, 260, icon_kit.pixmap(k, 260, ratio=1))
        p.drawPixmap(x + 300, y + 30, 64, 64, icon_kit.pixmap(k, 64, ratio=1)); p.drawPixmap(x + 300, y + 110, 40, 40, icon_kit.pixmap(k, 40, ratio=1))
        p.drawPixmap(x + 350, y + 110, 24, 24, icon_kit.pixmap(k, 24, ratio=1)); p.drawPixmap(x + 350, y + 150, 16, 16, icon_kit.pixmap(k, 16, ratio=1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 282, cw, 30), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b1_ibeam_left_lights.png"); print("ok")
