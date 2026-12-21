import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from vis1 import *
TINT = "#ddd3f2"
BALL = lambda i, hi="#f1ecfb", mid="#a58bd8", lo="#3b2a73", cx=0.36, cy=0.3: f'<radialGradient id="{i}" cx="{cx}" cy="{cy}" r="0.8"><stop offset="0" stop-color="{hi}"/><stop offset="0.35" stop-color="{mid}"/><stop offset="1" stop-color="{lo}"/></radialGradient>'
def P2(pts): return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "z"
def tile(cam, u0, v0, du, dv, fill, sw=0.25, col=None):
    pts = [cam(u0, v0, 0), cam(u0 + du, v0, 0), cam(u0 + du, v0 + dv, 0), cam(u0, v0 + dv, 0)]
    return f'<path d="{P2(pts)}" fill="{fill}" stroke="{col or INK}" stroke-width="{sw}" stroke-linejoin="round"/>'

# A  checker floor with a glossy ball (the classic render test scene)
fl = [(0, 0, 0), (4, 0, 0), (4, 4, 0), (0, 4, 0), (2, 2, 2.0)]
cA = cam_for(fl, 21.5, (12, 12.2))
sA = ""
for i in range(4):
    for j in range(4):
        sA += tile(cA, i, j, 1, 1, "#ffffff" if (i + j) % 2 == 0 else TINT, 0.2)
sA += f'<path d="{P2([cA(0,0,0), cA(4,0,0), cA(4,4,0), cA(0,4,0)])}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
rA = 1.0
sh = [cA(2.45 + rA * math.cos(t), 2.6 + rA * math.sin(t), 0) for t in np.linspace(0, 2 * math.pi, 40)]
cx_, cy_ = cA(2, 2, rA)
A_ = svg(f"<defs>{BALL('bA')}</defs>" + sA + f'<path d="{P2(sh)}" fill="{INK}" fill-opacity="0.3"/>'
         + f'<circle cx="{cx_:.2f}" cy="{cy_:.2f}" r="{1.2247 * rA * cA.s:.2f}" fill="url(#bA)" stroke="{INK}" stroke-width="0.53"/>'
         + f'<ellipse cx="{cx_ - 1.6:.2f}" cy="{cy_ - 1.9:.2f}" rx="1.1" ry="0.7" transform="rotate(-35 {cx_ - 1.6:.2f} {cy_ - 1.9:.2f})" fill="#fff" fill-opacity="0.85"/>')

# B  a stage light and its beam on a cube
cB = cam_for(cube_pts, 10.0, (16.0, 15.8))
lamp = (f'<g transform="translate(4.4 4.6) rotate(40)">'
        f'<path d="M4.4 -3.0L14 -7.2V7.2L4.4 3.0z" fill="{PUR_L}" fill-opacity="0.32"/>'
        f'<path d="M0 -1.3L3.4 -2.5V2.5L0 1.3z" fill="{BODY}" {O}/><rect x="3.4" y="-3.0" width="1.2" height="6.0" rx="0.3" fill="#ffffff" {O}/></g>')
B_ = svg(lamp + cube(cB, PUR_L))

# C  a monitor showing the part, with a play mark
cC = cam_for(cube_pts, 7.6, (10.6, 10.0))
C_ = svg(
    f'<rect x="2.2" y="3.6" width="19.6" height="14" rx="1.6" fill="{BODY}" {O}/>'
    + f'<rect x="4.0" y="5.4" width="16" height="10.4" rx="0.6" fill="#ffffff" stroke="{INK}" stroke-width="0.4"/>'
    + cube(cC, PUR_L, 0.45)
    + f'<circle cx="17.2" cy="12.6" r="2.6" fill="{PUR2}" {O}/><path d="M16.3 11.2L18.9 12.6L16.3 14z" fill="#fff"/>'
    + line("M12 17.6V20.4M7.6 20.6H16.4", 0.7)
)
# D  a film strip of the turning part (the animation export)
def hexcube(cx, cy, r, tones, ow=0.4):
    pts = [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in (-90, -30, 30, 90, 150, 210)]
    c = (cx, cy)
    top = [pts[0], pts[1], c, pts[5]]; right = [pts[1], pts[2], pts[3], c]; left = [c, pts[3], pts[4], pts[5]]
    out = ""
    for poly_, t in zip((top, left, right), tones):
        out += f'<path d="{P2(poly_)}" fill="{t}" stroke="{INK}" stroke-width="{ow}" stroke-linejoin="round"/>'
    return out
T3 = ["#e4dcf5", "#b9a4e0", "#7352b2"]
perf = ""
for k in range(5):
    x = 3.0 + k * 4.0
    perf += f'<rect x="{x}" y="5.4" width="1.6" height="1.2" fill="{INK}"/><rect x="{x}" y="17.4" width="1.6" height="1.2" fill="{INK}"/>'
D_ = svg(
    f'<rect x="1.4" y="4.2" width="21.2" height="15.6" rx="1.2" fill="{BODY}" {O}/>' + perf
    + "".join(f'<rect x="{2.6 + k * 6.8}" y="8" width="5.8" height="8" fill="#ffffff" stroke="{INK}" stroke-width="0.4"/>' for k in range(3))
    + hexcube(5.5, 12, 2.3, T3) + hexcube(12.3, 12, 2.3, [T3[1], T3[2], T3[0]]) + hexcube(19.1, 12, 2.3, [T3[2], T3[0], T3[1]])
)
# E  three materials: matte, glossy, metal
def sphere(cx, cy, r, gid, hi=True):
    s = f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="url(#{gid})" stroke="{INK}" stroke-width="0.5"/>'
    if hi: s += f'<ellipse cx="{cx - r * 0.38}" cy="{cy - r * 0.42}" rx="{r * 0.26}" ry="{r * 0.17}" transform="rotate(-35 {cx - r * 0.38} {cy - r * 0.42})" fill="#fff" fill-opacity="0.9"/>'
    return s
metal = ('<linearGradient id="mE" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f3effb"/><stop offset="0.48" stop-color="#8f78c8"/><stop offset="0.5" stop-color="#2d2160"/>'
         '<stop offset="0.56" stop-color="#6f56ad"/><stop offset="1" stop-color="#d8cdf0"/></linearGradient>')
E_ = svg(f"<defs>{BALL('mt', '#cdbfeb', '#9a80d4', '#6a4fb0', 0.4, 0.35)}{BALL('gl')}{metal}</defs>"
         + sphere(6.6, 16.2, 5.0, "mt", False) + sphere(17.4, 16.2, 5.0, "gl") + sphere(12, 7.4, 5.0, "mE", False))
# F  a camera aperture
R_ = 9.6
hexv = [(12 + 3.7 * math.cos(math.radians(30 + 60 * k)), 12 + 3.7 * math.sin(math.radians(30 + 60 * k))) for k in range(6)]
lines_ = ""
for k in range(6):
    (x0, y0), (x1, y1) = hexv[k], hexv[(k + 1) % 6]
    dx, dy = x1 - x0, y1 - y0
    # extend the hexagon edge backwards from its start until it meets the circle
    a_ = dx * dx + dy * dy; b_ = 2 * ((x0 - 12) * -dx + (y0 - 12) * -dy)
    # solve |P0 - t d - C| = R
    qa = a_; qb = 2 * ((x0 - 12) * dx + (y0 - 12) * dy); qc = (x0 - 12) ** 2 + (y0 - 12) ** 2 - R_ ** 2
    t = (-qb + math.sqrt(qb * qb - 4 * qa * qc)) / (2 * qa)
    lines_ += f"M{x0 - t * dx * -1:.2f} {y0 + t * dy * -1:.2f}"[:0]
    ex, ey = x0 + t * dx, y0 + t * dy
    lines_ += f"M{x0:.2f} {y0:.2f}L{ex:.2f} {ey:.2f}"
F_ = svg(f'<circle cx="12" cy="12" r="{R_}" fill="{PUR2}" {O}/>' + f'<path d="{P2(hexv)}" fill="#ffffff" {O}/>' + line(lines_, 0.53))
# G  a clapperboard
stripes = "".join(f'<path d="M{3.2 + k * 4.4:.1f} 6.2h2.4l-2 3.4h-2.4z" fill="{PUR2}" stroke="{INK}" stroke-width="0.3" stroke-linejoin="round"/>' for k in range(4))
G_ = svg(
    f'<rect x="3" y="10.6" width="18" height="9.4" rx="0.8" fill="#ffffff" {O}/>' + line("M3 14.2H21M7.6 10.6L10.4 14.2M13 10.6L15.8 14.2", 0.45)
    + line("M6 17H12M6 18.4H9.5", 0.4)
    + f'<g transform="rotate(-14 3 10.4)"><rect x="3" y="6.0" width="18" height="3.6" rx="0.5" fill="#ffffff" {O}/>{stripes}</g>'
)
# H  a cube on a floor with its shadow
fl2 = [(0, 0, 0), (3.2, 0, 0), (3.2, 3.2, 0), (0, 3.2, 0), (1, 1, 1.5)]
cH = cam_for(fl2, 21.5, (12, 12.6))
cube_h = lambda: ""
def cube_at(cam, u0, v0, s, base):
    faces = {"top": ([(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)], (0, 0, 1)), "left": ([(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)], (0, -1, 0)), "right": ([(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)], (1, 0, 0))}
    out = ""
    for k, (vs, n) in faces.items():
        out += poly([cam(u0 + s * a, v0 + s * b, s * c) for a, b, c in vs], shade(base, bright(n)), INK, 0.53)
    return out
base_c = [(0.9, 0.9), (2.1, 0.9), (2.1, 2.1), (0.9, 2.1)]
top_c = [(u + 1.2 * 0.25 / 0.55 * 1.0, v + 1.2 * 0.8 / 0.55) for u, v in base_c]
from shapely.geometry import Polygon as _Pg
shadow = MultiPoint([cH(u, v, 0) for u, v in base_c + top_c]).convex_hull.intersection(_Pg([cH(0,0,0), cH(3.2,0,0), cH(3.2,3.2,0), cH(0,3.2,0)]))
H_ = svg(tile(cH, 0, 0, 3.2, 3.2, TINT, 0.53) + f'<path d="{P2(list(shadow.exterior.coords))}" fill="{INK}" fill-opacity="0.28"/>' + cube_at(cH, 0.9, 0.9, 1.2, PUR_L))
OPT = [("A  checker floor and a glossy ball", A_), ("B  a stage light on a cube", B_), ("C  a monitor, with play", C_), ("D  a film strip of the turning part", D_),
       ("E  three materials", E_), ("F  a camera aperture", F_), ("G  a clapperboard", G_), ("H  a cube on a floor with its shadow", H_)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 4, 300, 340
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i, (t, s) in enumerate(OPT):
        x = (i % cols) * cw; y = (i // cols) * rh
        p.drawImage(x + 20, y + 10, px(s, 260, 1)); p.drawImage(x + 90, y + 280, px(s, 24, 1)); p.drawImage(x + 130, y + 288, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 312, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b17_visualize_c.png"); print("ok")
