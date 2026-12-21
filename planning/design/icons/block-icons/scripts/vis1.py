import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from mot3 import *
PUR2 = icon_kit._tone("ana")["acc"]          # #7352b2
PUR_L = "#a58bd8"

def cube(cam, base, outline=0.53, top_white=False):
    faces = {"top": ([(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)], (0, 0, 1)),
             "left": ([(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)], (0, -1, 0)),
             "right": ([(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)], (1, 0, 0))}
    s = ""
    for k, (vs, n) in faces.items():
        col = shade(base, bright(n))
        s += poly([cam(*v) for v in vs], col, INK, outline)
    return s

def cam_for(pts, fit, center):
    c = Cam(pts, fit, center); return CamR(c.s, c.ox, c.oy)

cube_pts = [(a, b, c) for a in (0, 1) for b in (0, 1) for c in (0, 1)]

# 1  the eye, redrawn
V1 = svg(
    f'<path d="M1.8 12C5 6.6 8.4 4.8 12 4.8S19 6.6 22.2 12C19 17.4 15.6 19.2 12 19.2S5 17.4 1.8 12z" fill="#ffffff" {O}/>'
    + f'<circle cx="12" cy="12" r="4.6" fill="{PUR2}" {O}/><circle cx="12" cy="12" r="2.0" fill="{INK}"/><circle cx="13.5" cy="10.5" r="0.95" fill="#ffffff"/>'
)
# 2  a lit ball with a floor shadow (render preview)
V2 = svg(
    '<defs><radialGradient id="ball" cx="0.36" cy="0.3" r="0.8"><stop offset="0" stop-color="#efe9fa"/><stop offset="0.35" stop-color="#a58bd8"/><stop offset="1" stop-color="#3b2a73"/></radialGradient></defs>'
    + f'<ellipse cx="12.8" cy="20.4" rx="7.2" ry="1.7" fill="{INK}" fill-opacity="0.25"/>'
    + f'<circle cx="12" cy="11.4" r="8.4" fill="url(#ball)" {O}/>'
    + '<ellipse cx="8.9" cy="7.9" rx="1.9" ry="1.2" transform="rotate(-35 8.9 7.9)" fill="#ffffff" fill-opacity="0.85"/>'
)
# 3  a shaded cube with the sun
cm = cam_for(cube_pts, 12.4, (14.2, 14.2))
sx, sy = 5.4, 5.4
rays = "".join(f"M{sx + 2.3 * math.cos(math.radians(a)):.2f} {sy + 2.3 * math.sin(math.radians(a)):.2f}L{sx + 3.6 * math.cos(math.radians(a)):.2f} {sy + 3.6 * math.sin(math.radians(a)):.2f}" for a in range(0, 360, 45))
V3 = svg(cube(cm, PUR_L) + f'<circle cx="{sx}" cy="{sy}" r="1.55" fill="#ffffff" {O}/>' + line(rays, 0.5))
# 4  a camera
V4 = svg(
    f'<rect x="7.2" y="4.6" width="5.2" height="3" rx="0.8" fill="{BODY}" {O}/>'
    + f'<rect x="2.2" y="6.8" width="19.6" height="12.6" rx="1.8" fill="{BODY}" {O}/>'
    + f'<rect x="17.2" y="8.6" width="2.6" height="1.7" rx="0.4" fill="#ffffff" stroke="{INK}" stroke-width="0.4"/>'
    + f'<circle cx="12" cy="13.2" r="4.9" fill="#ffffff" {O}/><circle cx="12" cy="13.2" r="3.2" fill="{PUR2}" {O}/><circle cx="12" cy="13.2" r="1.3" fill="{INK}"/><circle cx="13" cy="12.2" r="0.55" fill="#ffffff"/>'
)
# 5  a result view: a cube coloured by a field and its colour bar
VIR = [(0, "#440154"), (0.25, "#3b528b"), (0.5, "#21908d"), (0.75, "#5dc863"), (1, "#fde725")]
stops = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in VIR)
cm5 = cam_for(cube_pts, 15.0, (9.6, 12.4))
def cube_field(cam, gid, outline=0.53):
    faces = [([(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)], (0, 0, 1)), ([(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)], (0, -1, 0)), ([(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)], (1, 0, 0))]
    s = ""
    for vs, n in faces:
        pts = [cam(*v) for v in vs]
        s += poly(pts, f"url(#{gid})", None)
        kind, op = f_tone(bright(n), 0.5)
        col = "#ffffff" if kind == "p" else INK
        s += f'<path d="M{"L".join(f"{x:.2f} {y:.2f}" for x, y in pts)}z" fill="{col}" fill-opacity="{op * 0.8:.3f}" stroke="{INK}" stroke-width="{outline}" stroke-linejoin="round"/>'
    return s
(x_lo, _), (x_hi, _) = cm5(0, 1, 0), cm5(1, 0, 1)
V5 = svg(
    f'<defs><linearGradient id="f5" gradientUnits="userSpaceOnUse" x1="2" y1="19" x2="17" y2="5">{stops}</linearGradient>'
    + f'<linearGradient id="b5" x1="0" y1="1" x2="0" y2="0">{stops}</linearGradient></defs>'
    + cube_field(cm5, "f5") + f'<rect x="19.2" y="4.2" width="2.8" height="15.6" fill="url(#b5)" {O}/>'
)
# 6  a cube on a turntable: a rotation arrow round the base
cm6 = cam_for(cube_pts, 11.0, (12.0, 9.6))
arc = []
for t in np.linspace(math.radians(190), math.radians(352), 50):
    arc.append((12 + 9.8 * math.cos(t), 14.6 + 4.6 * -math.sin(t)))     # the lower half of an ellipse round the cube's base
d = "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in arc)
tx, ty = arc[-1]; px_, py_ = arc[-3]
ang = math.degrees(math.atan2(ty - py_, tx - px_))
V6 = svg(cube(cm6, PUR_L) + line(d, 0.7) + head(tx + 0.25, ty - 0.05, ang, 1.5))
OPT = [("original", None), ("V1  the eye, redrawn", V1), ("V2  a lit ball on a floor", V2), ("V3  a shaded cube and the sun", V3),
       ("V4  a camera", V4), ("V5  a result field and its colour bar", V5), ("V6  a cube on a turntable", V6)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    print("ready", wb_kit.ready()) if False else None
    import wb_kit; wb_kit.ready()
    cols, cw, rh = 4, 300, 340
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i, (t, s) in enumerate(OPT):
        x = (i % cols) * cw; y = (i // cols) * rh
        if s is None:
            p.drawPixmap(x + 20, y + 10, 260, 260, icon_kit.pixmap("wb_visualize", 260, 1))
            p.drawPixmap(x + 90, y + 280, 24, 24, icon_kit.pixmap("wb_visualize", 24, 1)); p.drawPixmap(x + 130, y + 288, 16, 16, icon_kit.pixmap("wb_visualize", 16, 1))
        else:
            p.drawImage(x + 20, y + 10, px(s, 260, 1)); p.drawImage(x + 90, y + 280, px(s, 24, 1)); p.drawImage(x + 130, y + 288, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 312, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b17_visualize_a.png"); print("ok")
