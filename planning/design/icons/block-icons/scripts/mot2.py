import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from mot1 import *
import numpy as np
from light import f_tone
from light2 import unit, FILL
from thermal3 import KEY4
from shapely.geometry import MultiPoint

k_, f_ = unit(KEY4), unit(FILL)
bright = lambda n: 0.15 + 0.75 * max(0, float(np.dot(n, k_))) + 0.15 * max(0, float(np.dot(n, f_)))

def hex2rgb(h): h = h.lstrip("#"); return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], float)
def rgb2hex(c): return "#%02x%02x%02x" % tuple(int(round(max(0, min(255, v)))) for v in c)
def shade(base, br, b0=0.5):
    kind, op = f_tone(br, b0)
    c = hex2rgb(base)
    return rgb2hex(c + ((np.array([255, 255, 255.]) if kind == "p" else hex2rgb(INK)) - c) * op)

def S0(u, v, z):                       # the same projection as the beam icons
    return (u + v) / 1.1547, -z + (u - v) / 2

class Cam:
    def __init__(self, pts_world, fit=21.0, center=(12.0, 12.0)):
        xs, ys = zip(*[S0(*p) for p in pts_world])
        self.s = fit / max(max(xs) - min(xs), max(ys) - min(ys))
        self.ox = center[0] - self.s * (max(xs) + min(xs)) / 2
        self.oy = center[1] - self.s * (max(ys) + min(ys)) / 2
    def __call__(self, u, v, z):
        x, y = S0(u, v, z); return self.s * x + self.ox, self.s * y + self.oy

def poly(pts, fill, stroke=None, sw=0.53):
    d = "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "z"
    st = f'stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round"' if stroke else 'stroke="none"'
    return f'<path d="{d}" fill="{fill}" {st}/>'

def cyl(cam, r, v0, v1, base, n_bands=16, axis_ring=True):
    """cylinder along v from v0 to v1 (v1 > v0, v0 nearer the viewer). Returns (side bands, hull points, front ellipse points)"""
    th = [math.radians(a) for a in np.linspace(-45, 135, n_bands + 1)]
    front = lambda t: cam(r * math.cos(t), v0, r * math.sin(t))
    back = lambda t: cam(r * math.cos(t), v1, r * math.sin(t))
    s = ""
    for a, b in zip(th[:-1], th[1:]):
        m = (a + b) / 2; n = (math.cos(m), 0, math.sin(m))
        col = shade(base, bright(n))
        sub = [front(a + (b - a) * i / 3) for i in range(4)] + [back(b - (b - a) * i / 3) for i in range(4)]
        s += poly(sub, col, col, 0.08)
    ring = [front(math.radians(a)) for a in np.linspace(0, 360, 73)]
    allp = ring + [back(math.radians(a)) for a in np.linspace(0, 360, 73)]
    hull = MultiPoint(allp).convex_hull
    return s, list(hull.exterior.coords), ring

def motor(body, shaft="#e6ebf3", r=6.0, L=8.0, dot=BLUE if False else "#3369d3", fit=21.0):
    ls, rs = 4.0, 1.15
    # camera fitted on everything
    world = []
    for a in np.linspace(0, 360, 37):
        t = math.radians(a)
        for v in (0, L): world.append((r * math.cos(t), v, r * math.sin(t)))
        for v in (-ls, 0): world.append((rs * math.cos(t), v, rs * math.sin(t)))
    cam = Cam(world, fit)
    out = ""
    sides, hull, face_ring = cyl(cam, r, 0, L, body)
    out += sides
    out += poly(hull, "none", INK, 0.53)
    # the front face, a little recessed ring inside
    nf = (0, -1, 0)
    out += poly(face_ring, shade(body, bright(nf)), INK, 0.53)
    inner = [cam(0.66 * r * math.cos(math.radians(a)), 0, 0.66 * r * math.sin(math.radians(a))) for a in np.linspace(0, 360, 73)]
    out += poly(inner, shade(body, bright(nf) - 0.10), INK, 0.3)
    # the blue marker on the side, near the back
    th0, v0 = math.radians(62), 0.72 * L
    P = np.array([r * math.cos(th0), v0, r * math.sin(th0)]); ev = np.array([0, 1, 0.]); tg = np.array([-math.sin(th0), 0, math.cos(th0)])
    dpts = [cam(*(P + 0.7 * (math.cos(p) * ev * 0.85 + math.sin(p) * tg))) for p in np.linspace(0, 2 * math.pi, 25)]
    out += poly(dpts, dot, None)
    # the shaft: a short cylinder toward the viewer with a flat on top (a D shaft)
    sides_s, hull_s, ring_s = cyl(cam, rs, -ls, 0, shaft, 10)
    out += sides_s + poly(hull_s, "none", INK, 0.45)
    zf = 0.62 * rs; wf = math.sqrt(rs * rs - zf * zf)
    flat = [cam(-wf, -ls, zf), cam(wf, -ls, zf), cam(wf, 0, zf), cam(-wf, 0, zf)]
    out += poly(flat, shade(shaft, bright((0, 0, 1)) + 0.05), INK, 0.35)
    tipd = [cam(rs * math.cos(a), -ls, rs * math.sin(a)) for a in [math.radians(x) for x in np.linspace(0, 360, 73)] if rs * math.sin(a) <= zf + 1e-9]
    ang = [a for a in [math.radians(x) for x in np.linspace(0, 360, 145)] if rs * math.sin(a) <= zf + 1e-9]
    # D outline: the arc below the flat, then the chord back
    a0 = math.asin(zf / rs); arc = [math.pi - a0 + (2 * math.pi - (math.pi - a0) + a0 - (math.pi - a0) * 0) * 0]
    th = np.linspace(math.pi - a0, 2 * math.pi + a0, 61)
    tip = [cam(rs * math.cos(t), -ls, rs * math.sin(t)) for t in th]
    out += poly(tip, shade(shaft, bright((0, -1, 0)) + 0.05), INK, 0.45)
    return svg(out)

DARK, MID = "#39445f", CFG
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    OPT = [("a  dark body, like the photo", motor(DARK)), ("b  light body, like the beam", motor(BODY)), ("c  mid grey-blue body", motor(MID))]
    cw = 330
    img = QImage(cw * 3, 350, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (t, s) in enumerate(OPT):
        x = i * cw
        p.drawImage(x + 25, 10, px(s, 280, 1))
        p.drawImage(x + 110, 296, px(s, 24, 1)); p.drawImage(x + 160, 304, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 324, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b16_motor_c.png"); print("ok")
