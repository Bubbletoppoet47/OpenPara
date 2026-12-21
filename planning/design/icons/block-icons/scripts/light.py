import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/home/claude/openpara", "/tmp/wear_rec/icons"]
import numpy as np
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import icon_kit
icon_kit._ensure()
import acc4
from acc4 import W, L, H, TF, TW, sheet

AMB = 0.30


def f_tone(br, b0):
    """brightness -> an overlay on the face's own colour: ('p', opacity) lightens, ('k', opacity) darkens."""
    if br >= b0:
        return "p", round(min(0.9, (br - b0) / (1 - b0) * 0.85), 3)
    return "k", round((b0 - br) / b0 * 0.5, 3)


def lit(LU, LV, LZ, psi=45.0, theta=35.264, line="0.8"):
    """Same beam, same camera; the light is given as the direction toward it in (u, v, z), with LU > 0 (from the flange side) and LV < 0 (from the front)."""
    n = np.linalg.norm([LU, LV, LZ]); LU, LV, LZ = LU / n, LV / n, LZ / n
    cp, sp, ct, tt = np.cos(np.radians(psi)), np.sin(np.radians(psi)), np.cos(np.radians(theta)), np.tan(np.radians(theta))
    w, l, h, tf, tw = W, L, H, TF, TW
    a, b = (w - tw) / 2, (w + tw) / 2
    S = lambda u, v, z: ((u * cp + v * sp) / ct, -z + (u * sp - v * cp) * tt)
    br_top = AMB + (1 - AMB) * max(0, LZ)
    br_side = AMB + (1 - AMB) * max(0, LU)            # web and outer sides: normal +u
    br_front = AMB + (1 - AMB) * max(0, -LV)          # the I: normal -v
    web = [S(b, 0, tf), S(b, l, tf), S(b, l, h - tf), S(b, 0, h - tf)]
    bot_top = [S(b, 0, tf), S(w, 0, tf), S(w, l, tf), S(b, l, tf)]
    bot_side = [S(w, 0, 0), S(w, l, 0), S(w, l, tf), S(w, 0, tf)]
    top_side = [S(w, 0, h - tf), S(w, l, h - tf), S(w, l, h), S(w, 0, h)]
    top_face = [S(0, 0, h), S(w, 0, h), S(w, l, h), S(0, l, h)]
    front = [S(u, 0, z) for u, z in [(0, 0), (w, 0), (w, tf), (b, tf), (b, h - tf), (w, h - tf), (w, h), (0, h), (0, h - tf), (a, h - tf), (a, tf), (0, tf)]]
    # the top flange's overhang throws a shadow on the web: a point (v, z) of the web is shaded when the ray to the light meets the flange
    zs = (w - b) * LZ / LU                            # how far down the shadow reaches, away from the front end
    kv = LZ / abs(LV)                                 # ... and how fast it grows from the front end
    vc = zs / kv
    zt = h - tf
    shadow = [S(b, 0, zt), S(b, l, zt), S(b, l, zt - zs)] + ([S(b, vc, zt - zs)] if vc < l else [S(b, l, zt - zs)])
    allp = np.array([q for f in (web, bot_top, bot_side, top_side, top_face, front) for q in f])
    lo, hi = allp.min(0), allp.max(0)
    sc = 21.0 / max(hi[0] - lo[0], hi[1] - lo[1]); cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    D = lambda f: "M" + "L".join(f"{12 + (x - cx) * sc:.2f} {12 + (y - cy) * sc:.2f}" for x, y in f) + "z"
    attr = f'stroke-width="{line}" stroke-linejoin="round" stroke-linecap="round"'

    def face(cls, f, br, b0, outline=True):
        s = f'<path class="{cls}" style="stroke:none" d="{D(f)}"/>'
        kind, op = f_tone(br, b0)
        if op > 0.004:
            s += f'<path class="{kind}" style="stroke:none;opacity:{op}" d="{D(f)}"/>'
        if outline:
            s += f'<path class="l" {attr} d="{D(f)}"/>'
        return s
    el = [face("a", web, br_side, br_side, outline=False)]
    # shadow on the web: its own fill again, tone of an unlit face
    el.append(face("a", shadow, AMB, br_side, outline=False))
    el.append(f'<path class="l" {attr} d="{D(web)}"/>')
    el.append(face("b", bot_top, br_top, br_side))
    el.append(face("b", bot_side, br_side, br_side))
    el.append(face("b", top_side, br_side, br_side))
    el.append(face("p", top_face, br_top, br_top))
    el.append(face("b", front, br_front, br_side))
    return "".join(el), (round(br_top, 2), round(br_side, 2), round(br_front, 2))


if __name__ == "__main__":
    import acc3
    opts = {"l_a": (0.55, -0.25, 0.80), "l_b": (0.50, -0.45, 0.74), "l_c": (0.80, -0.20, 0.58)}
    shapes = {"l_now": (acc3.build(), "ana")}
    for k, v in opts.items():
        s, br = lit(*v); shapes[k] = (s, "ana"); print(k, "top / side / front brightness", br)
    icon_kit.register(shapes)
    sheet("/tmp/wear_rec/icons/b1_ibeam_light.png", list(shapes),
          ["now: light from upper left", "A: from the right, high", "B: from the front right", "C: from the right, low"])
    print("ok")
