import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from tru2 import *

def pof(g):
    if g.geom_type == "MultiPolygon": return "".join(pof(h) for h in g.geoms)
    return P2(list(g.exterior.coords)) + "".join(P2(list(h.coords)) for h in g.interiors)

def build(layers, outline=0.53):
    s = ""
    for g, col in layers:
        s += f'<path d="{pof(g)}" fill="{col}" fill-rule="evenodd" stroke="none"/>'
    u = UU([g for g, _ in layers])
    geoms = u.geoms if u.geom_type == "MultiPolygon" else [u]
    for g in geoms:
        s += f'<path d="{pof(g)}" fill="none" fill-rule="evenodd" stroke="{INK}" stroke-width="{outline}" stroke-linejoin="round"/>'
    return s

def roof_truss(pitch, t_frame=1.6, t_web=0.95, x0=1.5, x1=22.5, style="P", ycen=12.0):
    cx = (x0 + x1) / 2; Wo = (x1 - x0) / 2
    h = pitch * Wo
    outer = Pg2([(x0, ycen + h / 2), (x1, ycen + h / 2), (cx, ycen - h / 2)])
    frm = frame(outer, t_frame)
    cl = outer.buffer(-t_frame / 2, join_style=2, mitre_limit=10)           # centre-line triangle
    P = list(cl.exterior.coords)[:3]
    P.sort(key=lambda p: (p[1], p[0]))                                      # apex first, then the two base corners
    C = P[0]; A, B = sorted(P[1:], key=lambda p: p[0])
    yb = A[1]; W = (B[0] - A[0]) / 2; cxl = (A[0] + B[0]) / 2
    def rafter_y(d): return C[1] + (yb - C[1]) * abs(d) / W
    mem = []
    for k in (1, 2):                                                          # posts at 1/3 and 2/3 of the half-span, both sides
        for sgn in (-1, 1):
            x = cxl + sgn * W * k / 3
            mem.append(((x, rafter_y(x - cxl)), (x, yb)))
    mem.append((C, (cxl, yb)))                                                # king post
    for sgn in (-1, 1):                                                       # inner diagonal: top of the inner post to the centre foot
        x1_ = cxl + sgn * W / 3
        mem.append(((x1_, rafter_y(x1_ - cxl)), (cxl, yb)))
        x2_ = cxl + sgn * 2 * W / 3                                           # outer diagonal: top of the outer post to the foot of the inner post
        mem.append(((x2_, rafter_y(x2_ - cxl)), (x1_, yb)))
    wb = [(bar(a, b, t_web).intersection(outer), FEAT) for a, b in mem]
    if style == "R":
        out = f'<path d="{pof(frm)}" fill="{BODY}" fill-rule="evenodd" stroke="none"/>'
        out += "".join(f'<path d="{pof(g)}" fill="{c}" stroke="none"/>' for g, c in wb)
        for g in ([frm] if frm.geom_type == "Polygon" else list(frm.geoms)):
            out += f'<path d="{P2(list(g.exterior.coords))}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
            for hh in g.interiors:
                out += f'<path d="{P2(list(hh.coords))}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
        return svg(out)
    if style == "P":
        s = "".join(f'<path d="{pof(g)}" fill="{c}" stroke="none"/>' for g, c in wb)
        s += f'<path d="{pof(frm)}" fill="{BODY}" fill-rule="evenodd" stroke="none"/>'
        for g in ([frm] if frm.geom_type == "Polygon" else list(frm.geoms)):
            s += f'<path d="{P2(list(g.exterior.coords))}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
            for hh in g.interiors:
                s += f'<path d="{P2(list(hh.coords))}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
        return svg(s)
    # style Q: webs drawn under the frame, one outline round the union of everything
    layers = wb + [(frm, BODY)]
    return svg(build(layers))

if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    pitches = [(0.57, "same pitch as your photo"), (0.75, "pitch 0.75"), (1.0, "pitch 1.0")]
    cols, cw, rh = 3, 300, 330
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    n = 0
    for row, (style, tw, tf) in enumerate([("R", 0.9, 1.3), ("R", 1.1, 1.6)]):
        for i, (pr, lab) in enumerate(pitches):
            s = roof_truss(pr, t_frame=tf, t_web=tw, style=style)
            open(f"/tmp/wear_rec/icons/truss_{style}_{row}_{int(pr*100)}.svg", "w").write(s)
            x = i * cw; y = row * rh
            p.drawImage(x + 20, y + 5, px(s, 260, 1)); p.drawImage(x + 90, y + 270, px(s, 24, 1)); p.drawImage(x + 130, y + 278, px(s, 16, 1))
            n += 1
            p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 300, cw, 24), Qt.AlignmentFlag.AlignHCenter, f"{n}  {lab}" + ("  (members 1.3 / webs 0.9)" if row == 0 else "  (members 1.6 / webs 1.1)"))
    p.end(); img.save("/tmp/wear_rec/icons/b18_truss_f.png"); print("ok")
