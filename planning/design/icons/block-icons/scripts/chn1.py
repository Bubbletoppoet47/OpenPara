import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons", "/home/claude/openpara", "/home/claude/openpara/dev_addons/workbench"]
from fen1 import *
import numpy as np
from shapely import affinity
from shapely.geometry import LineString as LSc, Point as Pc

def stadium(L, Wd):
    return LSc([(-(L - Wd) / 2, 0), ((L - Wd) / 2, 0)]).buffer(Wd / 2, cap_style=1, resolution=24)
def ring_poly(L, Wd, t): return stadium(L, Wd).difference(stadium(L - 2 * t, Wd - 2 * t))
def place(g, c, ang): return affinity.translate(affinity.rotate(g, math.degrees(ang), origin=(0, 0)), c[0], c[1])

def chain(points_angles, Lo=4.9, Wo=2.9, t=0.85, bar_w=1.5, first_ring=True, outline=0.53, body=None, extra_front="", extra_back=""):
    """points_angles: [(centre, angle)] along the chain. Alternate face-on rings and edge-on bars (bars drawn first, rings over them)."""
    body = body or BODY
    rings, bars = [], []
    for i, (c, a) in enumerate(points_angles):
        is_ring = (i % 2 == 0) == first_ring
        (rings if is_ring else bars).append(place(ring_poly(Lo, Wo, t) if is_ring else stadium(Lo, bar_w), c, a))
    s = extra_back
    for g in bars + rings:
        s += f'<path d="{pof(g)}" fill="{body}" fill-rule="evenodd" stroke="{INK}" stroke-width="{outline}" stroke-linejoin="round"/>'
    return s + extra_front, UU(rings + bars)

def recentre(points_angles, ctr=(12.0, 12.0), Lo=4.9, Wo=2.9, extra=()):
    pts = [place(stadium(Lo, Wo), c, a) for c, a in points_angles] + list(extra)
    b = UU(pts).bounds; dx, dy = ctr[0] - (b[0] + b[2]) / 2, ctr[1] - (b[1] + b[3]) / 2
    return [((c[0] + dx, c[1] + dy), a) for c, a in points_angles], (dx, dy)

def catenary_points(n, half_w=8.0, a=5.5, pitch_scale=1.0):
    xs = np.linspace(-half_w, half_w, 4000); ys = -a * (np.cosh(xs / a) - 1)
    seg = np.hypot(np.diff(xs), np.diff(ys)); s = np.concatenate([[0], np.cumsum(seg)]); Ltot = s[-1]
    out = []
    for i in range(n):
        si = (i + 0.5) * Ltot / n
        x = np.interp(si, s, xs); y = np.interp(si, s, ys); dydx = -math.sinh(x / a)
        out.append(((float(x), float(y)), math.atan(dydx)))
    return out, Ltot, (float(xs[0]), float(ys[0])), (float(xs[-1]), float(ys[-1]))

def pin(c, r=1.0): return f'<circle cx="{c[0]:.2f}" cy="{c[1]:.2f}" r="{r}" fill="{FEAT}" stroke="{INK}" stroke-width="0.53"/>'

# A  a chain hanging between two pins
n = 7
n = 8
pa, Lt, e0, e1 = catenary_points(n, half_w=8.4, a=5.0)
pitch = Lt / n; Lo = pitch * 1.57; print('A pitch', round(pitch, 2), 'Lo', round(Lo, 2))
pa, (dx, dy) = recentre(pa, Lo=Lo, extra=[Pc(e0).buffer(1.0), Pc(e1).buffer(1.0)])
body_A, _ = chain(pa, Lo=Lo, Wo=2.9, t=0.85)
A_ = svg(body_A + pin((e0[0] + dx, e0[1] + dy)) + pin((e1[0] + dx, e1[1] + dy)))
# B a taut diagonal chain, larger links, a pin at each end
pb = [((5.2 + 3.45 * i * math.cos(math.radians(-45)) * 1, 18.8 + 3.45 * i * math.sin(math.radians(-45))), math.radians(-45)) for i in range(5)]
pb = [((4.2 + 3.7 * i, 19.8 - 3.7 * i), math.radians(-45)) for i in range(5)]
body_B, _ = chain(pb, Lo=5.2, Wo=3.1, t=0.9, bar_w=1.6)
B_ = svg(body_B)
# C a hanging chain with a floor line under it
pc, Lt2, f0, f1 = catenary_points(7, half_w=7.6, a=5.5)
pitch2 = Lt2 / 7; Lo2 = pitch2 * 1.57
_b = UU([place(stadium(Lo2, 2.7), c, a) for c, a in pc] + [Pc(f0).buffer(1.0), Pc(f1).buffer(1.0)]).bounds
dx2, dy2 = 12.0 - (_b[0] + _b[2]) / 2, (19.0 - _b[3])
pc = [((c[0] + dx2, c[1] + dy2), a) for c, a in pc]
body_C, _ = chain(pc, Lo=Lo2, Wo=2.7, t=0.8, bar_w=1.4)
floor = f'<path d="M2 20.8H22" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linecap="round"/>'
C_ = svg(body_C + pin((f0[0] + dx2, f0[1] + dy2), 0.9) + pin((f1[0] + dx2, f1[1] + dy2), 0.9) + floor)
# D a chain hanging straight down from one pin
pd = [((12.0, 6.7 + 3.15 * i), math.radians(90)) for i in range(5)]
body_D, _ = chain(pd, Lo=4.6, Wo=2.8, t=0.8, bar_w=1.4)
ceil = f'<path d="M6 3.0H18" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linecap="round"/>'
D_ = svg(ceil + body_D + pin((12.0, 3.0), 0.9))
OPT = [("original", None), ("A  hanging between two pins", A_), ("B  taut chain, diagonal", B_), ("C  hanging above a floor", C_), ("D  hanging from one pin", D_)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import icon_kit, wb_kit; wb_kit.ready()
    cols, cw, rh = 3, 330, 380
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, (t_, s) in enumerate(OPT):
        x = (k % cols) * cw; y = (k // cols) * rh
        if s is None:
            p.drawPixmap(x + 15, y + 5, 300, 300, icon_kit.pixmap("wb_chain", 300, 1)); p.drawPixmap(x + 115, y + 315, 24, 24, icon_kit.pixmap("wb_chain", 24, 1)); p.drawPixmap(x + 160, y + 323, 16, 16, icon_kit.pixmap("wb_chain", 16, 1))
        else:
            open(f"/tmp/wear_rec/icons/chain_{k}.svg", "w").write(s)
            p.drawImage(x + 15, y + 5, px(s, 300, 1)); p.drawImage(x + 115, y + 315, px(s, 24, 1)); p.drawImage(x + 160, y + 323, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 350, cw, 24), Qt.AlignmentFlag.AlignHCenter, t_)
    p.end(); img.save("/tmp/wear_rec/icons/b20_chain_b.png"); print("ok")
