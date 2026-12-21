import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from vis2 import *
from shapely.geometry import Point, LineString, Polygon as Pg
from shapely.ops import polygonize, unary_union

def aperture_parts(R, rh, cx=12.0, cy=12.0, rot=0.0):
    hexv = [(cx + rh * math.cos(math.radians(30 + 60 * k + rot)), cy + rh * math.sin(math.radians(30 + 60 * k + rot))) for k in range(6)]
    segs = []
    for k in range(6):
        (x0, y0), (x1, y1) = hexv[k], hexv[(k + 1) % 6]
        dx, dy = x1 - x0, y1 - y0
        qa = dx * dx + dy * dy; qb = 2 * ((x0 - cx) * dx + (y0 - cy) * dy); qc = (x0 - cx) ** 2 + (y0 - cy) ** 2 - R * R
        t = (-qb + math.sqrt(qb * qb - 4 * qa * qc)) / (2 * qa)
        segs.append(LineString([(x0, y0), (x0 + t * dx, y0 + t * dy)]))
    circ = Point(cx, cy).buffer(R, 64).exterior
    regions = [g for g in polygonize(unary_union([circ] + segs + [Pg(hexv).exterior])) if g.area > 0.2]
    hexpoly = Pg(hexv)
    blades = [g for g in regions if not (g.representative_point().within(hexpoly))]
    return hexv, segs, blades, hexpoly

def path_of(g):
    if g.geom_type == "MultiPolygon": return "".join(path_of(h) for h in g.geoms)
    return P2(list(g.exterior.coords))

R0, RH = 9.6, 3.7
hexv, segs, blades, hexpoly = aperture_parts(R0, RH)
print("blade regions:", len(blades))
def lines_d(segs): return "".join(f"M{s.coords[0][0]:.2f} {s.coords[0][1]:.2f}L{s.coords[1][0]:.2f} {s.coords[1][1]:.2f}" for s in segs)
LD = lines_d(segs)

def shaded_blades(base, light_deg=-135, spread=0.30, mid=0.55, cx=12.0, cy=12.0):
    out = ""
    for g in blades:
        c = g.representative_point(); ang = math.degrees(math.atan2(c.y - cy, c.x - cx))
        b = mid + spread * math.cos(math.radians(ang - light_deg))
        col = shade(base, b)
        out += f'<path d="{path_of(g)}" fill="{col}" stroke="none"/>'
    return out

# 1  a lens barrel round the blades
ring = (f'<circle cx="12" cy="12" r="10.9" fill="{BODY}" {O}/><circle cx="12" cy="12" r="9.0" fill="{PUR2}" {O}/>')
F1 = svg(ring + f'<path d="{P2(hexv)}" fill="#ffffff" {O}/>' + line(LD.replace("", ""), 0.53)) if False else None
def scaled_aperture(R, rh):
    hv, sg, bl, hp = aperture_parts(R, rh)
    return hv, sg, bl, hp
hv9, sg9, bl9, hp9 = aperture_parts(8.2, 3.3)
bl_backup = blades
F1 = svg(f'<circle cx="12" cy="12" r="10.9" fill="{BODY}" {O}/>' + f'<circle cx="12" cy="12" r="8.2" fill="{PUR2}" {O}/>'
         + f'<path d="{P2(hv9)}" fill="#ffffff" {O}/>' + line(lines_d(sg9), 0.53))
# 2  every blade lit differently (the same light as the other icons)
F2 = svg(f'<circle cx="12" cy="12" r="{R0}" fill="{PUR2}" stroke="none"/>' + shaded_blades("#7352b2", -125, 0.34, 0.5)
         + f'<path d="{P2(hexv)}" fill="#ffffff" stroke="none"/>' + line(LD, 0.53) + f'<path d="{P2(hexv)}" fill="none" {O}/>' + f'<circle cx="12" cy="12" r="{R0}" fill="none" {O}/>')
# 3  a gradient across the blades and a glow in the opening
F3 = svg('<defs><linearGradient id="gb" x1="0.15" y1="0.1" x2="0.85" y2="0.95"><stop offset="0" stop-color="#b6a1e4"/><stop offset="0.5" stop-color="#7352b2"/><stop offset="1" stop-color="#1c1a52"/></linearGradient>'
         '<radialGradient id="go" cx="0.5" cy="0.5" r="0.6"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#d8cdf2"/></radialGradient></defs>'
         + f'<circle cx="12" cy="12" r="{R0}" fill="url(#gb)" stroke="none"/>' + f'<path d="{P2(hexv)}" fill="url(#go)" stroke="none"/>'
         + line(LD, 0.53) + f'<path d="{P2(hexv)}" fill="none" {O}/>' + f'<circle cx="12" cy="12" r="{R0}" fill="none" {O}/>')
# 4  the opening shows a cube (the thing being visualized): the hexagon is the cube's outline
c0 = (12.0, 12.0)
rr = RH
pts = [(12 + rr * math.cos(math.radians(a)), 12 + rr * math.sin(math.radians(a))) for a in (-90, -30, 30, 90, 150, 210)]
top = [pts[0], pts[1], c0, pts[5]]; right = [pts[1], pts[2], pts[3], c0]; left = [c0, pts[3], pts[4], pts[5]]
cube_in = "".join(f'<path d="{P2(pg)}" fill="{t}" stroke="{INK}" stroke-width="0.35" stroke-linejoin="round"/>' for pg, t in zip((top, left, right), ("#efe9fb", "#c9b9ea", "#9a80d4")))
F4 = svg(f'<circle cx="12" cy="12" r="{R0}" fill="{PUR2}" stroke="none"/>' + shaded_blades("#7352b2", -125, 0.30, 0.5) + cube_in + line(LD, 0.53) + f'<path d="{P2(hexv)}" fill="none" {O}/>' + f'<circle cx="12" cy="12" r="{R0}" fill="none" {O}/>')
# 5  barrel + shaded blades + a glint on the glass
glint = f'<path d="M5.2 8.4A7.6 7.6 0 0 1 9.6 5.0" fill="none" stroke="#ffffff" stroke-width="0.7" stroke-linecap="round" stroke-opacity="0.85"/>'
def shaded_in(bl, base, light=-125, spread=0.3, mid=0.5):
    out = ""
    for g in bl:
        c = g.representative_point(); ang = math.degrees(math.atan2(c.y - 12, c.x - 12))
        out += f'<path d="{path_of(g)}" fill="{shade(base, mid + spread * math.cos(math.radians(ang - light)))}" stroke="none"/>'
    return out
F5 = svg(f'<circle cx="12" cy="12" r="10.9" fill="{BODY}" {O}/>' + f'<circle cx="12" cy="12" r="8.2" fill="{PUR2}" stroke="none"/>' + shaded_in(bl9, "#7352b2")
         + f'<path d="{P2(hv9)}" fill="#ffffff" stroke="none"/>' + line(lines_d(sg9), 0.53) + f'<path d="{P2(hv9)}" fill="none" {O}/>' + f'<circle cx="12" cy="12" r="8.2" fill="none" {O}/>' + glint)
# 6  a dark opening with a glint: the aperture as a lens / eye
F6 = svg(f'<circle cx="12" cy="12" r="{R0}" fill="{PUR2}" stroke="none"/>' + shaded_blades("#7352b2", -125, 0.30, 0.5)
         + f'<path d="{P2(hexv)}" fill="{INK}" stroke="none"/>' + f'<path d="M{pts[5][0]+0.2:.2f} {pts[5][1]+0.2:.2f}" fill="none"/>'
         + line(LD, 0.53) + f'<path d="{P2(hexv)}" fill="none" {O}/>' + f'<circle cx="12" cy="12" r="{R0}" fill="none" {O}/>'
         + '<ellipse cx="10.7" cy="10.5" rx="1.0" ry="0.62" transform="rotate(-35 10.7 10.5)" fill="#ffffff" fill-opacity="0.9"/>')
OPT = [("1  a lens barrel round the blades", F1), ("2  every blade lit differently", F2), ("3  gradient blades, glowing opening", F3),
       ("4  the opening shows a cube", F4), ("5  barrel, lit blades and a glint", F5), ("6  dark opening with a glint", F6)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 3, 330, 340
    img = QImage(cw * cols + 330, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    # the one you liked, for reference
    p.drawImage(cw * cols + 30, 10, px(F_, 260, 1)); p.drawImage(cw * cols + 100, 280, px(F_, 24, 1)); p.drawImage(cw * cols + 140, 288, px(F_, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(cw * cols, 312, 330, 24), Qt.AlignmentFlag.AlignHCenter, "F  as it is now")
    for i, (t, s) in enumerate(OPT):
        x = (i % cols) * cw; y = (i // cols) * rh
        p.drawImage(x + 35, y + 10, px(s, 260, 1)); p.drawImage(x + 100, y + 280, px(s, 24, 1)); p.drawImage(x + 140, y + 288, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 312, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b17_visualize_d.png"); print("ok")
