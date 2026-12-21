import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from sheets2 import *
from shapely.geometry import Polygon, box, LineString
FLAP = "#cfe7da"


def poly_d(g):
    if g.is_empty: return ""
    geoms = list(g.geoms) if hasattr(g, "geoms") else [g]
    return "".join("M" + "L".join(f"{x:.3f} {y:.3f}" for x, y in gg.exterior.coords[:-1]) + "z" for gg in geoms if gg.geom_type == "Polygon")


def sheet2(x0, w, y0, h, f, ramp_wash, inner=0.3, flap=FLAP, header=True):
    x1, y1 = x0 + w, y0 + h
    cw, rh = w / 4, h / 4
    body = Polygon([(x0, y0), (x1 - f, y0), (x1, y0 + f), (x1, y1), (x0, y1)])
    s = f'<path d="{poly_d(body)}" fill="#ffffff" stroke="none"/>'
    for (c, r, col) in ramp_wash:
        g = body.intersection(box(x0 + c * cw, y0 + r * rh, x0 + (c + 1) * cw, y0 + (r + 1) * rh))
        s += f'<path d="{poly_d(g)}" fill="{col}" stroke="none"/>'
    if header:
        s += f'<path d="{poly_d(body.intersection(box(x0, y0, x1, y0 + rh)))}" fill="{GREEN}" stroke="none"/>'
    lines = [LineString([(x0 + i * cw, y0), (x0 + i * cw, y1)]) for i in range(1, 4)] + [LineString([(x0, y0 + j * rh), (x1, y0 + j * rh)]) for j in range(1, 4)]
    d = ""
    for ln in lines:
        g = ln.intersection(body)
        for gg in (list(g.geoms) if hasattr(g, "geoms") else [g]):
            if gg.geom_type == "LineString" and gg.length > 1e-6:
                (ax, ay), (bx, by) = gg.coords[0], gg.coords[-1]
                d += f"M{ax:.3f} {ay:.3f}L{bx:.3f} {by:.3f}"
    s += f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="{inner}" stroke-linecap="round"/>'
    fl = f"M{x1 - f} {y0}V{y0 + f}H{x1}z"
    s += f'<path d="{fl}" fill="{flap}" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
    s += f'<path d="{poly_d(body)}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
    return svg(s)


def wash_for(ncols=4):
    return wash


OPT = [("A  as before (cells 4.5 x 4), fold 6", sheet2(3.0, 18.0, 4.0, 16.0, 6.0, wash)),
       ("B  square cells (4 x 4), fold 6 = 1.5 blocks", sheet2(4.0, 16.0, 4.0, 16.0, 6.0, wash))]
cw = 330
img = QImage(cw * 2, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (t, s) in enumerate(OPT):
    x = i * cw
    p.drawImage(x + 35, 10, px(s, 260, 1))
    p.drawImage(x + 110, 276, px(s, 24, 1)); p.drawImage(x + 150, 284, px(s, 16, 1))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 306, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b12_sheets_e.png"); print("ok")
import pickle; pickle.dump(OPT, open("/tmp/wear_rec/icons/sheets_e_res.pkl", "wb"))
