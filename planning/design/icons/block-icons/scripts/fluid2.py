import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from fluid1 import *
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtCore import QByteArray

BLUE = icon_kit._tone("feat")["acc"]       # the family's blue as the kit draws it
INK = icon_kit.LOOK["ink"]
print("family blue", BLUE, "ink", INK)


def waves_svg(x0, x1, ys, amp, wl, sw, halo=0.0, c0=BLUE, c1=INK, ph=0.0, n=90):
    g = (f'<defs><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="{x0}" y1="0" x2="{x1}" y2="0">'
         f'<stop offset="0" stop-color="{c0}"/><stop offset="1" stop-color="{c1}"/></linearGradient></defs>')
    paths = []
    for y in ys:
        pts = [(x0 + (x1 - x0) * i / n, y + amp * math.sin(2 * math.pi * (x0 + (x1 - x0) * i / n - x0) / wl + ph)) for i in range(n + 1)]
        paths.append("M" + "L".join(f"{x:.3f} {yy:.3f}" for x, yy in pts))
    out = g
    if halo:
        for d in paths:
            out += f'<path d="{d}" fill="none" stroke="#ffffff" stroke-opacity="0.9" stroke-width="{sw + 2 * halo}" stroke-linecap="round" stroke-linejoin="round"/>'
    for d in paths:
        out += f'<path d="{d}" fill="none" stroke="url(#g)" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"/>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">{out}</svg>'


def layer(svg, size, ratio):
    n = int(size * ratio)
    img = QImage(n, n, QImage.Format.Format_ARGB32_Premultiplied); img.fill(0)
    p = QPainter(img); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p); p.end()
    return img


def compw(key, svg, size, ratio):
    a = icon_kit.image(key + "_beam", size, ratio)
    out = QImage(a); p = QPainter(out); p.drawImage(0, 0, layer(svg, size, ratio)); p.end()
    px = QPixmap.fromImage(out); px.setDevicePixelRatio(ratio); return px


OPT = {
 "1": ("1  as the reference, lower right", waves_svg(11.0, 22.0, (12.6, 16.0, 19.4), 0.9, 5.5, 1.7)),
 "2": ("2  same, white edge", waves_svg(11.0, 22.0, (12.6, 16.0, 19.4), 0.9, 5.5, 1.7, halo=0.55)),
 "3": ("3  bigger, centred, white edge", waves_svg(6.5, 21.5, (8.4, 12.4, 16.4), 1.15, 7.5, 2.0, halo=0.6)),
}
for k_ in OPT:
    icon_kit.register({"f2" + k_ + "_beam": (BEAM, "ana")})

if __name__ == "__main__":
    cw = 300
    img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (k_, (t, svg)) in enumerate(OPT.items()):
        key = "f2" + k_; x = i * cw
        p.drawPixmap(x + 20, 10, 260, 260, compw(key, svg, 260, 2))
        p.drawPixmap(x + 90, 276, 24, 24, compw(key, svg, 24, 2)); p.drawPixmap(x + 130, 284, 16, 16, compw(key, svg, 16, 2))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b3_fluid3d_b.png"); print("ok")
